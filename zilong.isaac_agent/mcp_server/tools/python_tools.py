from __future__ import annotations

from typing import Any


def register_python_tools(mcp: Any, client: Any) -> None:
    @mcp.tool()
    def isaac_run_python_script(
        code: str | None = None,
        script_path: str | None = None,
        argv: list[str] | None = None,
    ) -> dict[str, Any]:
        """Run arbitrary Python code or a Python script file inside the Isaac Sim extension process."""
        if not code and not script_path:
            raise ValueError("provide code or script_path")
        payload: dict[str, Any] = {}
        if code:
            payload["code"] = code
        if script_path:
            payload["script_path"] = script_path
        if argv:
            payload["argv"] = argv
        return client.post("/python/run", json=payload)
