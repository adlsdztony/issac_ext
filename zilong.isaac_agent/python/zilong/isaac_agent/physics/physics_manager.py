from __future__ import annotations

from typing import Any

from pxr import Usd, UsdGeom, UsdPhysics

try:
    from pxr import PhysxSchema
except Exception:  # pragma: no cover - depends on Isaac Physics schemas.
    PhysxSchema = None

from ..usd.scene_manager import SceneManager


class PhysicsManager:
    """Physics schema inspection and live collision/rigid-body edits."""

    _MODE_TO_APPROXIMATION = {
        "none": None,
        "bounding_box": "boundingCube",
        "bounding box": "boundingCube",
        "box": "boundingCube",
        "cube": "boundingCube",
        "boundingcube": "boundingCube",
        "bounding_cube": "boundingCube",
        "sphere": "boundingSphere",
        "bounding_sphere": "boundingSphere",
        "bounding sphere": "boundingSphere",
        "convex_hull": "convexHull",
        "convex hull": "convexHull",
        "convexhull": "convexHull",
        "convex_decomposition": "convexDecomposition",
        "convex decomposition": "convexDecomposition",
        "convexdecomposition": "convexDecomposition",
        "triangle_mesh": "none",
        "triangle mesh": "none",
        "trianglemesh": "none",
        "mesh_simplification": "meshSimplification",
        "mesh simplification": "meshSimplification",
    }

    def __init__(self, scene_manager: SceneManager) -> None:
        self._scene = scene_manager

    def get_rigidbody_info(self, path: str) -> dict[str, Any]:
        prim = self._require_prim(path)
        has_rigid_body = self._has_api(prim, UsdPhysics.RigidBodyAPI)
        info: dict[str, Any] = {"path": prim.GetPath().pathString, "rigid_body": has_rigid_body}
        if not has_rigid_body:
            return info

        api = UsdPhysics.RigidBodyAPI(prim)
        info.update(
            {
                "enabled": self._get_attr(api.GetRigidBodyEnabledAttr()),
                "kinematic_enabled": self._get_attr(api.GetKinematicEnabledAttr()),
                "starts_asleep": self._get_attr(api.GetStartsAsleepAttr()),
                "velocity": self._get_attr(api.GetVelocityAttr()),
                "angular_velocity": self._get_attr(api.GetAngularVelocityAttr()),
            }
        )
        return info

    def add_rigidbody(self, path: str, kinematic: bool = False) -> dict[str, Any]:
        prim = self._require_prim(path)
        api = UsdPhysics.RigidBodyAPI.Apply(prim)
        api.CreateRigidBodyEnabledAttr(True)
        api.CreateKinematicEnabledAttr(bool(kinematic))
        return self.get_rigidbody_info(path)

    def remove_rigidbody(self, path: str) -> dict[str, Any]:
        prim = self._require_prim(path)
        if self._has_api(prim, UsdPhysics.RigidBodyAPI):
            prim.RemoveAPI(UsdPhysics.RigidBodyAPI)
        return self.get_rigidbody_info(path)

    def get_collider_info(self, path: str) -> dict[str, Any]:
        prim = self._require_prim(path)
        collider_prims = self._target_collider_prims(prim)
        return {
            "path": prim.GetPath().pathString,
            "collider_count": len(collider_prims),
            "colliders": [self._collider_summary(collider_prim) for collider_prim in collider_prims],
        }

    def set_collider_type(self, path: str, mode: str) -> dict[str, Any]:
        prim = self._require_prim(path)
        canonical_mode = self._normalize_mode(mode)

        if canonical_mode == "capsule":
            return self._set_capsule_collider(prim)

        approximation = self._MODE_TO_APPROXIMATION.get(canonical_mode)
        if canonical_mode != "none" and approximation is None:
            allowed = sorted(set(self._MODE_TO_APPROXIMATION) | {"capsule"})
            raise ValueError(f"unsupported collider mode {mode!r}; allowed modes: {allowed}")

        collider_prims = self._target_collider_prims(prim)
        if not collider_prims and prim.IsA(UsdGeom.Xformable):
            collider_prims = [prim]

        changed = []
        for collider_prim in collider_prims:
            if canonical_mode == "none":
                self._remove_collision_api(collider_prim)
            else:
                self._apply_collision_api(collider_prim, approximation)
            changed.append(collider_prim.GetPath().pathString)

        return {"path": prim.GetPath().pathString, "mode": canonical_mode, "changed": changed, "physics_info": self.get_collider_info(path)}

    def get_physics_info(self, path: str) -> dict[str, Any]:
        return {
            "rigidbody": self.get_rigidbody_info(path),
            "collider": self.get_collider_info(path),
            "articulation": self._scene.get_articulation_info(path),
        }

    def _target_collider_prims(self, prim: Usd.Prim) -> list[Usd.Prim]:
        if prim.IsA(UsdGeom.Mesh) or prim.IsA(UsdGeom.Gprim):
            return [prim]
        return list(self._scene.iter_mesh_prims(prim, include_descendants=True))

    def _apply_collision_api(self, prim: Usd.Prim, approximation: str | None) -> None:
        if not self._has_api(prim, UsdPhysics.CollisionAPI):
            UsdPhysics.CollisionAPI.Apply(prim)

        if prim.IsA(UsdGeom.Mesh):
            if not self._has_api(prim, UsdPhysics.MeshCollisionAPI):
                UsdPhysics.MeshCollisionAPI.Apply(prim)
            mesh_collision_api = UsdPhysics.MeshCollisionAPI(prim)
            attr = mesh_collision_api.GetApproximationAttr()
            if not attr:
                attr = mesh_collision_api.CreateApproximationAttr()
            attr.Set(approximation or "none")
        elif approximation not in (None, "boundingSphere", "boundingCube"):
            raise ValueError(f"collider approximation {approximation!r} requires a Mesh prim: {prim.GetPath()}")

        if PhysxSchema is not None:
            try:
                if not self._has_api(prim, PhysxSchema.PhysxCollisionAPI):
                    PhysxSchema.PhysxCollisionAPI.Apply(prim)
            except Exception:
                pass

    def _remove_collision_api(self, prim: Usd.Prim) -> None:
        for api_schema in (UsdPhysics.MeshCollisionAPI, UsdPhysics.CollisionAPI):
            try:
                if self._has_api(prim, api_schema):
                    prim.RemoveAPI(api_schema)
            except Exception:
                pass

    def _set_capsule_collider(self, prim: Usd.Prim) -> dict[str, Any]:
        if not prim.IsA(UsdGeom.Capsule):
            raise ValueError(
                "capsule mode is supported for native UsdGeom.Capsule prims. "
                "Use bounding_box, sphere, convex_hull, convex_decomposition, or triangle_mesh for Mesh/Xform targets."
            )
        self._apply_collision_api(prim, approximation=None)
        return {"path": prim.GetPath().pathString, "mode": "capsule", "changed": [prim.GetPath().pathString]}

    def _collider_summary(self, prim: Usd.Prim) -> dict[str, Any]:
        mesh_collision = self._has_api(prim, UsdPhysics.MeshCollisionAPI)
        approximation = None
        if mesh_collision:
            approximation = self._get_attr(UsdPhysics.MeshCollisionAPI(prim).GetApproximationAttr())
        return {
            "path": prim.GetPath().pathString,
            "type": prim.GetTypeName(),
            "collision_api": self._has_api(prim, UsdPhysics.CollisionAPI),
            "mesh_collision_api": mesh_collision,
            "approximation": approximation,
            "physx_collision_api": self._has_physx_collision_api(prim),
        }

    def _has_physx_collision_api(self, prim: Usd.Prim) -> bool:
        if PhysxSchema is None:
            return False
        try:
            return self._has_api(prim, PhysxSchema.PhysxCollisionAPI)
        except Exception:
            return False

    def _require_prim(self, path: str) -> Usd.Prim:
        prim = self._scene.get_prim(path)
        if prim is None:
            raise ValueError(f"prim does not exist: {path}")
        return prim

    def _normalize_mode(self, mode: str) -> str:
        if not mode:
            raise ValueError("collider mode is required")
        return mode.strip().replace("-", "_").lower()

    def _has_api(self, prim: Usd.Prim, api_schema: Any) -> bool:
        try:
            return prim.HasAPI(api_schema)
        except Exception:
            return False

    def _get_attr(self, attr: Any) -> Any:
        if not attr:
            return None
        try:
            value = attr.Get()
        except Exception:
            return None
        return self._to_jsonable(value)

    def _to_jsonable(self, value: Any) -> Any:
        if value is None or isinstance(value, (str, int, float, bool)):
            return value
        if isinstance(value, (list, tuple)):
            return [self._to_jsonable(item) for item in value]
        try:
            return [self._to_jsonable(item) for item in value]
        except Exception:
            return str(value)
