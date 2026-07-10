from __future__ import annotations

from typing import Any


def register_object_tools(mcp: Any, client: Any) -> None:
    @mcp.tool()
    def isaac_move_object(
        path: str,
        x: float | None = None,
        y: float | None = None,
        z: float | None = None,
        rotation_x: float | None = None,
        rotation_y: float | None = None,
        rotation_z: float | None = None,
        scale: float | None = None,
    ) -> dict[str, Any]:
        """Move, rotate, or uniformly scale an object on the live USD stage."""
        _require_path(path)
        value: dict[str, Any] = {}
        if x is not None or y is not None or z is not None:
            translation = {}
            if x is not None:
                translation["x"] = x
            if y is not None:
                translation["y"] = y
            if z is not None:
                translation["z"] = z
            value["translation"] = translation
        if rotation_x is not None or rotation_y is not None or rotation_z is not None:
            if rotation_x is None or rotation_y is None or rotation_z is None:
                raise ValueError("rotation_x, rotation_y, and rotation_z must be provided together")
            value["rotation"] = {"x": rotation_x or 0.0, "y": rotation_y or 0.0, "z": rotation_z or 0.0}
        if scale is not None:
            if scale <= 0:
                raise ValueError("scale must be greater than 0")
            value["scale"] = scale
        if not value:
            raise ValueError("provide at least one transform value")
        return client.post("/modify/object", json={"path": path, "operation": "set_transform", "value": value})

    @mcp.tool()
    def isaac_rename_object(path: str, new_name: str) -> dict[str, Any]:
        """Rename a USD prim through the live Omniverse stage command system."""
        _require_path(path)
        if not new_name or "/" in new_name:
            raise ValueError("new_name must be a single USD prim name")
        return client.post("/modify/object", json={"path": path, "operation": "rename", "value": {"new_name": new_name}})

    @mcp.tool()
    def isaac_create_xform(parent: str, name: str) -> dict[str, Any]:
        """Create an Xform prim under parent on the live USD stage."""
        _require_path(parent)
        if not name or "/" in name:
            raise ValueError("name must be a single USD prim name")
        return client.post("/modify/object", json={"operation": "create_xform", "value": {"parent": parent, "name": name}})


def _require_path(path: str) -> None:
    if not path or not path.startswith("/"):
        raise ValueError("path must be an absolute USD prim path, for example /World/cube")
