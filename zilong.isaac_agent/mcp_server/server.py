from __future__ import annotations

import os
from typing import Any

import httpx
from mcp.server.fastmcp import FastMCP

from tools.object_tools import register_object_tools
from tools.physics_tools import register_physics_tools
from tools.python_tools import register_python_tools
from tools.scene_tools import register_scene_tools
from tools.simulation_tools import register_simulation_tools


DEFAULT_BRIDGE_URL = "http://127.0.0.1:8765"


class IsaacRpcClient:
    def __init__(self, base_url: str | None = None, timeout: float = 60.0) -> None:
        self.base_url = (base_url or os.getenv("ISAAC_AGENT_BRIDGE_URL") or DEFAULT_BRIDGE_URL).rstrip("/")
        self.timeout = timeout

    def get(self, path: str, **kwargs: Any) -> dict[str, Any]:
        with httpx.Client(base_url=self.base_url, timeout=self.timeout) as client:
            response = client.get(path, **kwargs)
            return self._handle_response(response)

    def post(self, path: str, json: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
        with httpx.Client(base_url=self.base_url, timeout=self.timeout) as client:
            response = client.post(path, json=json or {}, **kwargs)
            return self._handle_response(response)

    def delete(self, path: str, json: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
        with httpx.Client(base_url=self.base_url, timeout=self.timeout) as client:
            response = client.request("DELETE", path, json=json or {}, **kwargs)
            return self._handle_response(response)

    def _handle_response(self, response: httpx.Response) -> dict[str, Any]:
        try:
            payload = response.json()
        except Exception:
            payload = {"text": response.text}
        if response.is_error:
            detail = payload.get("detail", payload)
            raise RuntimeError(f"Isaac bridge returned HTTP {response.status_code}: {detail}")
        if isinstance(payload, dict):
            return payload
        return {"result": payload}


mcp = FastMCP("isaac-codex", json_response=True)
client = IsaacRpcClient()

register_scene_tools(mcp, client)
register_object_tools(mcp, client)
register_physics_tools(mcp, client)
register_python_tools(mcp, client)
register_simulation_tools(mcp, client)


def main() -> None:
    transport = os.getenv("ISAAC_MCP_TRANSPORT", "stdio")
    if transport == "stdio":
        mcp.run()
    else:
        mcp.run(transport=transport)


if __name__ == "__main__":
    main()
