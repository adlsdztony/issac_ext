from __future__ import annotations

from collections.abc import Iterable
from functools import partial
from typing import Any

import carb
import omni.ext
import omni.kit.context_menu
import omni.usd
from pxr import PhysxSchema, Usd, UsdGeom, UsdPhysics


_LOG_PREFIX = "[zilong.collider_tools]"


class Extension(omni.ext.IExt):
    """Isaac Sim extension that edits Mesh collider approximation settings."""

    _APPROXIMATION_MODES = (
        ("Convex Hull", "convexHull"),
        ("Convex Decomposition", "convexDecomposition"),
        ("Mesh Simplification", "meshSimplification"),
        ("Sphere", "boundingSphere"),
        ("Triangle Mesh / None", "none"),
        ("SDF", "sdf"),
    )

    _CONTEXT_PATH_KEYS = (
        "prim_paths",
        "selected_prim_paths",
        "selection",
        "selected_paths",
        "paths",
        "prim_path",
        "path",
        "hovered_prim_path",
        "target_path",
    )

    # Kit commonly uses these keys for Stage/viewport context menus.
    _CONTEXT_PRIM_KEYS = (
        "prim",
        "prim_list",
        "prims",
        "selected_prims",
        "hovered_prim",
        "target_prim",
    )

    def on_startup(self, ext_id: str) -> None:
        self._ext_id = ext_id
        self._menu_subscriptions = []
        self._register_stage_context_menu()
        carb.log_info(f"{_LOG_PREFIX} startup complete")

    def on_shutdown(self) -> None:
        self._release_stage_context_menu()
        carb.log_info(f"{_LOG_PREFIX} shutdown complete")

    def _register_stage_context_menu(self) -> None:
        self._release_stage_context_menu()

        approximation_menu = {
            "name": {
                "Collider Approximation": [
                    {
                        "name": label,
                        "show_fn": self._has_mesh_targets,
                        "onclick_fn": partial(self._set_approximation_from_menu, approximation, label),
                    }
                    for label, approximation in self._APPROXIMATION_MODES
                ]
            }
        }
        tools_menu = {
            "name": {
                "Collider Tools": [
                    {
                        "name": "Select Child Meshes",
                        "show_fn": self._has_mesh_targets,
                        "onclick_fn": self._select_child_meshes_from_menu,
                    }
                ]
            }
        }

        self._menu_subscriptions.append(
            omni.kit.context_menu.add_menu(approximation_menu, "MENU", "omni.kit.widget.stage")
        )
        self._menu_subscriptions.append(
            omni.kit.context_menu.add_menu(tools_menu, "MENU", "omni.kit.widget.stage")
        )

    def _release_stage_context_menu(self) -> None:
        for subscription in getattr(self, "_menu_subscriptions", []):
            if subscription is None:
                continue
            try:
                subscription.release()
            except Exception as exc:
                carb.log_warn(f"{_LOG_PREFIX} failed to release context-menu subscription: {exc}")
        self._menu_subscriptions = []

    def _set_approximation_from_menu(self, approximation: str, label: str, objects: dict[str, Any]) -> None:
        stage = self._get_stage(objects)
        if stage is None:
            carb.log_warn(f"{_LOG_PREFIX} no current USD stage; collider approximation was not changed")
            return

        mesh_prims = self._get_target_mesh_prims(stage, objects)
        if not mesh_prims:
            carb.log_warn(f"{_LOG_PREFIX} no Mesh prims found; collider approximation was not changed")
            return

        changed_paths = []
        for mesh_prim in mesh_prims:
            try:
                self._apply_collider_approximation(mesh_prim, approximation)
            except Exception as exc:
                carb.log_error(f"{_LOG_PREFIX} failed to set {mesh_prim.GetPath()}: {exc}")
                continue
            changed_paths.append(mesh_prim.GetPath().pathString)

        if not changed_paths:
            carb.log_warn(f"{_LOG_PREFIX} no Mesh prims were changed")
            return

        self._log_paths(
            f"changed {len(changed_paths)} Mesh prim(s) to {label} ({approximation})",
            changed_paths,
        )

    def _select_child_meshes_from_menu(self, objects: dict[str, Any]) -> None:
        stage = self._get_stage(objects)
        if stage is None:
            carb.log_warn(f"{_LOG_PREFIX} no current USD stage; Mesh selection was not changed")
            return

        mesh_prims = self._get_target_mesh_prims(stage, objects)
        mesh_paths = [mesh_prim.GetPath().pathString for mesh_prim in mesh_prims]

        if not mesh_paths:
            carb.log_warn(f"{_LOG_PREFIX} no Mesh prims found; Mesh selection was not changed")
            return

        try:
            omni.usd.get_context().get_selection().set_selected_prim_paths(mesh_paths, True)
        except Exception as exc:
            carb.log_error(f"{_LOG_PREFIX} failed to select Mesh prims: {exc}")
            return

        self._log_paths(f"selected {len(mesh_paths)} child Mesh prim(s)", mesh_paths)

    def _apply_collider_approximation(self, mesh_prim: Usd.Prim, approximation: str) -> None:
        if not mesh_prim.IsA(UsdGeom.Mesh):
            raise ValueError(f"prim is not a Mesh: {mesh_prim.GetPath()}")

        self._apply_api_if_missing(mesh_prim, UsdPhysics.CollisionAPI)
        self._apply_api_if_missing(mesh_prim, UsdPhysics.MeshCollisionAPI)

        mesh_collision_api = UsdPhysics.MeshCollisionAPI(mesh_prim)
        approximation_attr = mesh_collision_api.GetApproximationAttr()
        if not approximation_attr:
            approximation_attr = mesh_collision_api.CreateApproximationAttr()
        approximation_attr.Set(approximation)

        if approximation == "sdf":
            self._apply_api_if_missing(mesh_prim, PhysxSchema.PhysxSDFMeshCollisionAPI)

    def _apply_api_if_missing(self, prim: Usd.Prim, api_schema: Any) -> None:
        try:
            has_api = prim.HasAPI(api_schema)
        except Exception:
            has_api = False

        if not has_api:
            api_schema.Apply(prim)

    def _has_mesh_targets(self, objects: dict[str, Any]) -> bool:
        stage = self._get_stage(objects)
        if stage is None:
            return False
        return bool(self._get_target_mesh_prims(stage, objects))

    def _get_target_mesh_prims(self, stage: Usd.Stage, objects: dict[str, Any] | None) -> list[Usd.Prim]:
        paths = self._get_context_prim_paths(objects)
        if not paths:
            return []
        return self._find_mesh_prims(stage, paths)

    def _find_mesh_prims(self, stage: Usd.Stage, root_paths: Iterable[str]) -> list[Usd.Prim]:
        mesh_prims = []
        seen_paths = set()

        for root_path in root_paths:
            try:
                root_prim = stage.GetPrimAtPath(root_path)
            except Exception:
                continue

            if not root_prim or not root_prim.IsValid():
                continue

            for mesh_prim in self._iter_mesh_prims(root_prim):
                mesh_path = mesh_prim.GetPath().pathString
                if mesh_path in seen_paths:
                    continue
                seen_paths.add(mesh_path)
                mesh_prims.append(mesh_prim)

        return mesh_prims

    def _iter_mesh_prims(self, root_prim: Usd.Prim) -> Iterable[Usd.Prim]:
        if not root_prim or not root_prim.IsValid():
            return

        for prim in Usd.PrimRange(root_prim):
            if prim and prim.IsValid() and prim.IsA(UsdGeom.Mesh):
                yield prim

    def _get_context_prim_paths(self, objects: dict[str, Any] | None) -> list[str]:
        paths = []
        if isinstance(objects, dict):
            for key in self._CONTEXT_PATH_KEYS:
                if key in objects:
                    paths.extend(self._coerce_prim_paths(objects[key]))
            for key in self._CONTEXT_PRIM_KEYS:
                if key in objects:
                    paths.extend(self._coerce_prim_paths(objects[key]))

        paths = self._dedupe_paths(paths)
        if paths:
            return paths

        return self._get_selected_prim_paths()

    def _coerce_prim_paths(self, value: Any) -> list[str]:
        if value is None:
            return []

        if isinstance(value, str):
            return [value.strip()] if self._is_usd_path_string(value.strip()) else []

        if isinstance(value, dict):
            paths = []
            for key in self._CONTEXT_PATH_KEYS:
                if key in value:
                    paths.extend(self._coerce_prim_paths(value[key]))
            for key in self._CONTEXT_PRIM_KEYS:
                if key in value:
                    paths.extend(self._coerce_prim_paths(value[key]))
            return paths

        if hasattr(value, "get_selected_prim_paths"):
            try:
                return self._coerce_prim_paths(value.get_selected_prim_paths())
            except Exception:
                return []

        if hasattr(value, "GetPath"):
            try:
                return self._coerce_prim_paths(value.GetPath())
            except Exception:
                return []

        if hasattr(value, "pathString"):
            try:
                path_string = value.pathString
            except Exception:
                return []
            return [path_string] if self._is_usd_path_string(path_string) else []

        if isinstance(value, Iterable):
            paths = []
            for item in value:
                paths.extend(self._coerce_prim_paths(item))
            return paths

        return []

    def _get_selected_prim_paths(self) -> list[str]:
        try:
            selection = omni.usd.get_context().get_selection()
            return self._dedupe_paths(selection.get_selected_prim_paths() or [])
        except Exception:
            return []

    def _get_stage(self, objects: dict[str, Any] | None = None) -> Usd.Stage | None:
        try:
            stage = omni.usd.get_context().get_stage()
            if stage is not None:
                return stage
        except Exception:
            pass

        if isinstance(objects, dict):
            stage = objects.get("stage")
            if stage is not None:
                return stage

        return None

    def _dedupe_paths(self, paths: Iterable[Any]) -> list[str]:
        deduped = []
        seen = set()
        for path in paths:
            if path is None:
                continue
            path_string = str(path).strip()
            if not self._is_usd_path_string(path_string) or path_string in seen:
                continue
            seen.add(path_string)
            deduped.append(path_string)
        return deduped

    def _is_usd_path_string(self, path: str) -> bool:
        return bool(path) and path.startswith("/")

    def _log_paths(self, summary: str, paths: Iterable[str]) -> None:
        formatted_paths = "\n".join(f"  {path}" for path in paths)
        carb.log_info(f"{_LOG_PREFIX} {summary}:\n{formatted_paths}")
