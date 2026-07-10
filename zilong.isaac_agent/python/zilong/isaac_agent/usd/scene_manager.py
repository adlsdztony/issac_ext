from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import omni.usd
from pxr import Gf, Sdf, Usd, UsdGeom, UsdPhysics, Vt


class SceneManager:
    """Live USD stage operations used by the Isaac Agent bridge."""

    def get_stage(self) -> Usd.Stage | None:
        try:
            return omni.usd.get_context().get_stage()
        except Exception:
            return None

    def get_stage_summary(self) -> dict[str, Any]:
        stage = self.get_stage()
        if stage is None:
            return {"open": False, "identifier": None, "default_prim": None, "meters_per_unit": None, "up_axis": None}

        root_layer = stage.GetRootLayer()
        default_prim = stage.GetDefaultPrim()
        return {
            "open": True,
            "identifier": getattr(root_layer, "identifier", None),
            "default_prim": default_prim.GetPath().pathString if default_prim and default_prim.IsValid() else None,
            "meters_per_unit": UsdGeom.GetStageMetersPerUnit(stage),
            "up_axis": UsdGeom.GetStageUpAxis(stage),
        }

    def get_selected_prim_paths(self) -> list[str]:
        try:
            selection = omni.usd.get_context().get_selection()
            return self._dedupe_paths(selection.get_selected_prim_paths() or [])
        except Exception:
            return []

    def get_selected_prims(self) -> list[dict[str, Any]]:
        prims = []
        for path in self.get_selected_prim_paths():
            try:
                prims.append(self.get_prim_info(path, include_descendants=False))
            except Exception as exc:
                prims.append({"path": path, "error": str(exc)})
        return prims

    def get_scene_hierarchy(self, max_depth: int = 4, max_children: int = 256) -> dict[str, Any] | None:
        stage = self.get_stage()
        if stage is None:
            return None

        pseudo_root = stage.GetPseudoRoot()
        return {
            "path": "/",
            "type": "PseudoRoot",
            "children": [
                self._hierarchy_node(child, max_depth=max_depth, max_children=max_children, depth=1)
                for child in pseudo_root.GetChildren()
            ][:max_children],
        }

    def get_prim_info(self, path: str, include_descendants: bool = True) -> dict[str, Any]:
        prim = self.get_prim(path)
        if prim is None:
            raise ValueError(f"prim does not exist: {path}")

        info = {
            "path": prim.GetPath().pathString,
            "name": prim.GetName(),
            "type": prim.GetTypeName(),
            "active": prim.IsActive(),
            "loaded": prim.IsLoaded(),
            "instance": prim.IsInstance(),
            "schemas": list(prim.GetAppliedSchemas()),
            "transform": self.get_transform(path),
            "children": self.get_children(path),
            "mesh_info": self.get_mesh_info(path, include_descendants=include_descendants),
            "articulation_info": self.get_articulation_info(path),
        }
        return info

    def get_children(self, path: str) -> list[dict[str, Any]]:
        prim = self.get_prim(path)
        if prim is None:
            raise ValueError(f"prim does not exist: {path}")
        return [
            {
                "path": child.GetPath().pathString,
                "name": child.GetName(),
                "type": child.GetTypeName(),
                "active": child.IsActive(),
            }
            for child in prim.GetChildren()
        ]

    def get_transform(self, path: str) -> dict[str, Any] | None:
        prim = self.get_prim(path)
        if prim is None:
            raise ValueError(f"prim does not exist: {path}")
        if not prim.IsA(UsdGeom.Xformable):
            return None

        xformable = UsdGeom.Xformable(prim)
        time = Usd.TimeCode.Default()
        matrix = xformable.ComputeLocalToWorldTransform(time)
        local_matrix = xformable.GetLocalTransformation(time)
        return {
            "world": self._matrix_summary(matrix),
            "local": self._matrix_summary(local_matrix),
            "ops": [
                {
                    "name": op.GetName(),
                    "type": str(op.GetOpType()),
                    "value": self._to_jsonable(op.Get(time)),
                }
                for op in xformable.GetOrderedXformOps()
            ],
        }

    def set_transform(self, path: str, value: dict[str, Any]) -> dict[str, Any]:
        prim = self.get_prim(path)
        if prim is None:
            raise ValueError(f"prim does not exist: {path}")
        if not prim.IsA(UsdGeom.Xformable):
            raise ValueError(f"prim is not Xformable: {path}")

        api = UsdGeom.XformCommonAPI(prim)
        if any(key in value for key in ("x", "y", "z", "translation", "translate")):
            current_translation = xformable_local_translation(prim)
            translation = self._vec3_from_value(value, default_key="translation", current=current_translation)
            api.SetTranslate(Gf.Vec3d(*translation))

        rotation_value = value.get("rotation", value.get("rotate"))
        if rotation_value is not None:
            rotation = self._coerce_vec3(rotation_value, "rotation")
            api.SetRotate(Gf.Vec3f(*rotation), UsdGeom.XformCommonAPI.RotationOrderXYZ)

        scale_value = value.get("scale")
        if scale_value is not None:
            if isinstance(scale_value, (int, float)):
                scale = (float(scale_value), float(scale_value), float(scale_value))
            else:
                scale = self._coerce_vec3(scale_value, "scale")
            api.SetScale(Gf.Vec3f(*scale))

        return {"path": path, "transform": self.get_transform(path)}

    def rename_prim(self, path: str, new_name: str) -> dict[str, Any]:
        prim = self.get_prim(path)
        if prim is None:
            raise ValueError(f"prim does not exist: {path}")
        self._validate_prim_name(new_name)

        parent_path = prim.GetParent().GetPath()
        new_path = parent_path.AppendChild(new_name)
        if self.get_prim(new_path.pathString) is not None:
            raise ValueError(f"destination already exists: {new_path}")

        import omni.kit.commands

        ok, _ = omni.kit.commands.execute("MovePrim", path_from=path, path_to=new_path.pathString)
        if ok is False:
            raise RuntimeError(f"MovePrim failed: {path} -> {new_path}")
        return {"old_path": path, "path": new_path.pathString}

    def create_xform(self, parent: str, name: str) -> dict[str, Any]:
        stage = self.get_stage()
        if stage is None:
            raise RuntimeError("no USD stage is open")
        parent_prim = self.get_prim(parent)
        if parent_prim is None:
            raise ValueError(f"parent prim does not exist: {parent}")
        self._validate_prim_name(name)

        new_path = Sdf.Path(parent).AppendChild(name)
        if self.get_prim(new_path.pathString) is not None:
            raise ValueError(f"destination already exists: {new_path}")

        prim = UsdGeom.Xform.Define(stage, new_path).GetPrim()
        return self.get_prim_info(prim.GetPath().pathString, include_descendants=False)

    def duplicate_prim(self, path: str) -> dict[str, Any]:
        prim = self.get_prim(path)
        if prim is None:
            raise ValueError(f"prim does not exist: {path}")

        destination = self._next_available_sibling_path(prim)
        import omni.kit.commands

        ok, _ = omni.kit.commands.execute("CopyPrim", path_from=path, path_to=destination.pathString)
        if ok is False:
            raise RuntimeError(f"CopyPrim failed: {path} -> {destination}")
        return {"source_path": path, "path": destination.pathString}

    def get_mesh_info(self, path: str, include_descendants: bool = True) -> dict[str, Any]:
        prim = self.get_prim(path)
        if prim is None:
            raise ValueError(f"prim does not exist: {path}")

        mesh_prims = list(self.iter_mesh_prims(prim if include_descendants else prim, include_descendants))
        mesh_entries = [self._mesh_summary(mesh_prim) for mesh_prim in mesh_prims]
        return {
            "mesh_count": len(mesh_entries),
            "points": sum(entry["points"] for entry in mesh_entries),
            "faces": sum(entry["faces"] for entry in mesh_entries),
            "triangles_estimate": sum(entry["triangles_estimate"] for entry in mesh_entries),
            "meshes": mesh_entries,
        }

    def get_articulation_info(self, path: str) -> dict[str, Any]:
        prim = self.get_prim(path)
        if prim is None:
            raise ValueError(f"prim does not exist: {path}")

        articulation_roots = []
        joint_count = 0
        for candidate in Usd.PrimRange(prim):
            if self._has_api(candidate, UsdPhysics.ArticulationRootAPI):
                articulation_roots.append(candidate.GetPath().pathString)
            if candidate.IsA(UsdPhysics.Joint):
                joint_count += 1

        ancestor_root = None
        parent = prim
        while parent and parent.IsValid() and parent.GetPath() != Sdf.Path.absoluteRootPath:
            if self._has_api(parent, UsdPhysics.ArticulationRootAPI):
                ancestor_root = parent.GetPath().pathString
                break
            parent = parent.GetParent()

        return {
            "articulation_roots": articulation_roots,
            "ancestor_articulation_root": ancestor_root,
            "joint_count": joint_count,
            "summary": "none" if not articulation_roots and ancestor_root is None and joint_count == 0 else "present",
        }

    def get_prim(self, path: str | Sdf.Path) -> Usd.Prim | None:
        stage = self.get_stage()
        if stage is None:
            return None
        path_string = self._normalize_path(path)
        try:
            prim = stage.GetPrimAtPath(path_string)
        except Exception:
            return None
        if not prim or not prim.IsValid():
            return None
        return prim

    def iter_mesh_prims(self, root_prim: Usd.Prim, include_descendants: bool = True) -> Iterable[Usd.Prim]:
        if not root_prim or not root_prim.IsValid():
            return
        if include_descendants:
            for prim in Usd.PrimRange(root_prim):
                if prim and prim.IsValid() and prim.IsA(UsdGeom.Mesh):
                    yield prim
            return
        if root_prim.IsA(UsdGeom.Mesh):
            yield root_prim

    def _hierarchy_node(self, prim: Usd.Prim, max_depth: int, max_children: int, depth: int) -> dict[str, Any]:
        node = {
            "path": prim.GetPath().pathString,
            "name": prim.GetName(),
            "type": prim.GetTypeName(),
            "active": prim.IsActive(),
            "children": [],
        }
        if depth >= max_depth:
            return node
        node["children"] = [
            self._hierarchy_node(child, max_depth=max_depth, max_children=max_children, depth=depth + 1)
            for child in prim.GetChildren()
        ][:max_children]
        return node

    def _mesh_summary(self, prim: Usd.Prim) -> dict[str, Any]:
        mesh = UsdGeom.Mesh(prim)
        points = mesh.GetPointsAttr().Get() or []
        face_vertex_counts = mesh.GetFaceVertexCountsAttr().Get() or []
        face_count = len(face_vertex_counts)
        triangles = 0
        for count in face_vertex_counts:
            try:
                count_int = int(count)
            except Exception:
                continue
            triangles += max(0, count_int - 2)

        extent = mesh.GetExtentAttr().Get() or []
        return {
            "path": prim.GetPath().pathString,
            "points": len(points),
            "faces": face_count,
            "triangles_estimate": triangles,
            "extent": self._to_jsonable(extent),
        }

    def _matrix_summary(self, matrix: Gf.Matrix4d) -> dict[str, Any]:
        translation = matrix.ExtractTranslation()
        summary = {
            "translation": self._to_jsonable(translation),
            "matrix": [[float(matrix[row][col]) for col in range(4)] for row in range(4)],
        }
        try:
            quat = matrix.ExtractRotationQuat()
            imaginary = quat.GetImaginary()
            summary["rotation_quat"] = {
                "real": float(quat.GetReal()),
                "imaginary": self._to_jsonable(imaginary),
            }
        except Exception:
            summary["rotation_quat"] = None
        return summary

    def _vec3_from_value(
        self,
        value: dict[str, Any],
        default_key: str,
        current: tuple[float, float, float] = (0.0, 0.0, 0.0),
    ) -> tuple[float, float, float]:
        if default_key in value:
            return self._coerce_vec3(value[default_key], default_key, current=current)
        if "translate" in value:
            return self._coerce_vec3(value["translate"], "translate", current=current)
        return (
            float(value.get("x", current[0])),
            float(value.get("y", current[1])),
            float(value.get("z", current[2])),
        )

    def _coerce_vec3(
        self,
        value: Any,
        label: str,
        current: tuple[float, float, float] = (0.0, 0.0, 0.0),
    ) -> tuple[float, float, float]:
        if isinstance(value, dict):
            return (
                float(value.get("x", current[0])),
                float(value.get("y", current[1])),
                float(value.get("z", current[2])),
            )
        if isinstance(value, Iterable) and not isinstance(value, (str, bytes)):
            items = list(value)
            if len(items) != 3:
                raise ValueError(f"{label} must contain exactly three values")
            return (float(items[0]), float(items[1]), float(items[2]))
        raise ValueError(f"{label} must be an object or a 3-item list")

    def _next_available_sibling_path(self, prim: Usd.Prim) -> Sdf.Path:
        parent_path = prim.GetParent().GetPath()
        base_name = prim.GetName()
        index = 1
        while True:
            candidate = parent_path.AppendChild(f"{base_name}_copy" if index == 1 else f"{base_name}_copy_{index:02d}")
            if self.get_prim(candidate.pathString) is None:
                return candidate
            index += 1

    def _validate_prim_name(self, name: str) -> None:
        if not name:
            raise ValueError("prim name cannot be empty")
        if not Sdf.Path.IsValidIdentifier(name):
            raise ValueError(f"invalid USD prim name: {name}")

    def _normalize_path(self, path: str | Sdf.Path) -> str:
        path_string = str(path).strip()
        if not path_string.startswith("/"):
            path_string = "/" + path_string
        return path_string

    def _dedupe_paths(self, paths: Iterable[Any]) -> list[str]:
        deduped = []
        seen = set()
        for path in paths:
            if path is None:
                continue
            path_string = self._normalize_path(path)
            if path_string in seen:
                continue
            seen.add(path_string)
            deduped.append(path_string)
        return deduped

    def _has_api(self, prim: Usd.Prim, api_schema: Any) -> bool:
        try:
            return prim.HasAPI(api_schema)
        except Exception:
            return False

    def _to_jsonable(self, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, (str, int, float, bool)):
            return value
        if isinstance(value, Sdf.Path):
            return value.pathString
        if isinstance(value, (Gf.Vec2d, Gf.Vec2f, Gf.Vec2i)):
            return [float(value[0]), float(value[1])]
        if isinstance(value, (Gf.Vec3d, Gf.Vec3f, Gf.Vec3i)):
            return [float(value[0]), float(value[1]), float(value[2])]
        if isinstance(value, (Gf.Vec4d, Gf.Vec4f, Gf.Vec4i)):
            return [float(value[0]), float(value[1]), float(value[2]), float(value[3])]
        if isinstance(value, (list, tuple, Vt.Vec3fArray, Vt.Vec3dArray, Vt.IntArray, Vt.FloatArray, Vt.DoubleArray)):
            return [self._to_jsonable(item) for item in value]
        try:
            return list(value)
        except Exception:
            return str(value)


def xformable_local_translation(prim: Usd.Prim) -> tuple[float, float, float]:
    try:
        matrix = UsdGeom.Xformable(prim).GetLocalTransformation(Usd.TimeCode.Default())
        translation = matrix.ExtractTranslation()
        return (float(translation[0]), float(translation[1]), float(translation[2]))
    except Exception:
        return (0.0, 0.0, 0.0)
