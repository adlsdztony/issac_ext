from __future__ import annotations

from typing import Any


_COLLIDER_MODES = {
    "none",
    "bounding box",
    "bounding_box",
    "box",
    "cube",
    "boundingcube",
    "bounding_cube",
    "sphere",
    "bounding sphere",
    "bounding_sphere",
    "capsule",
    "convex hull",
    "convex_hull",
    "convex decomposition",
    "convex_decomposition",
    "triangle mesh",
    "triangle_mesh",
    "mesh simplification",
    "mesh_simplification",
}


def register_physics_tools(mcp: Any, client: Any) -> None:
    @mcp.tool()
    def isaac_add_rigidbody(path: str, kinematic: bool = False) -> dict[str, Any]:
        """Apply USD Physics RigidBodyAPI to a prim."""
        _require_path(path)
        return client.post("/physics/rigidbody", json={"path": path, "kinematic": kinematic})

    @mcp.tool()
    def isaac_set_collider(path: str, mode: str) -> dict[str, Any]:
        """Change collider type of an object."""
        _require_path(path)
        _validate_collider_mode(mode)
        return client.post("/physics/collider", json={"path": path, "mode": mode})


def _require_path(path: str) -> None:
    if not path or not path.startswith("/"):
        raise ValueError("path must be an absolute USD prim path, for example /World/cube")


def _validate_collider_mode(mode: str) -> None:
    normalized = mode.strip().replace("-", "_").lower()
    if normalized not in _COLLIDER_MODES:
        allowed = ", ".join(sorted(_COLLIDER_MODES))
        raise ValueError(f"mode must be one of: {allowed}")
