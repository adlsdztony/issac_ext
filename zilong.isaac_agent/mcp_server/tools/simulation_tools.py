from __future__ import annotations

from typing import Any


def register_simulation_tools(mcp: Any, client: Any) -> None:
    @mcp.tool()
    def isaac_run_simulation(seconds: float) -> dict[str, Any]:
        """Run the Isaac Sim timeline for a fixed number of seconds, then pause and return state."""
        if seconds <= 0:
            raise ValueError("seconds must be greater than 0")
        if seconds > 300:
            raise ValueError("seconds must be 300 or less")
        return client.post("/simulation/run", json={"seconds": seconds})

    @mcp.tool()
    def isaac_get_state() -> dict[str, Any]:
        """Return simulation time, FPS, selected transforms, rigid body velocities, contacts, and robot state."""
        state = client.get("/simulation/state")
        state["robot_state"] = client.get("/robot/state")
        return state
