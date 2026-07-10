# Isaac Codex MCP Server

This is the standalone MCP server for `zilong.isaac_agent`. It connects to the
Isaac Sim extension over the local bridge at `http://127.0.0.1:8765` by default.

## Run

Start Isaac Sim, enable `zilong.isaac_agent`, then run:

```bash
cd zilong.isaac_agent/mcp_server
uv sync
uv run isaac-codex
```

Run the MCP server as a separate process with `uv`; its dependencies must not be
installed into or imported by Isaac Sim's Python environment.

`uv` creates `mcp_server/.venv` for local development. Git ignores that
environment; remove it before packaging the parent Kit extension directory.

Override the bridge URL when the MCP server is not on the same host:

```bash
ISAAC_AGENT_BRIDGE_URL=http://100.66.66.45:8765 uv run isaac-codex
```

## Tools

- `isaac_get_scene()`
- `isaac_get_object(path)`
- `isaac_move_object(path, x, y, z, rotation_x, rotation_y, rotation_z, scale)`
- `isaac_rename_object(path, new_name)`
- `isaac_create_xform(parent, name)`
- `isaac_add_rigidbody(path, kinematic)`
- `isaac_set_collider(path, mode)`
- `isaac_run_simulation(seconds)`
- `isaac_get_state()`
- `isaac_run_python_script(code, script_path, argv)`

The server uses the official MCP Python SDK stable v1 API (`mcp>=1.27,<2`).
