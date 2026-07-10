from __future__ import annotations

from typing import Any


def register_scene_tools(mcp: Any, client: Any) -> None:
    @mcp.tool()
    def isaac_get_scene() -> dict[str, Any]:
        """Return the current Isaac Sim stage, selected objects, hierarchy, and current agent context."""
        return client.get("/scene")

    @mcp.tool()
    def isaac_get_object(path: str) -> dict[str, Any]:
        """Return detailed USD, transform, mesh, physics, and articulation info for one prim."""
        _require_path(path)
        return client.get("/object", params={"path": path})


def _require_path(path: str) -> None:
    if not path or not path.startswith("/"):
        raise ValueError("path must be an absolute USD prim path, for example /World/cube")
