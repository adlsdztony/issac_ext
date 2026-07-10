# Zilong Isaac MCP Bridge

`zilong.isaac_agent` is an Isaac Sim / Omniverse Kit extension that exposes the
live USD stage, physics metadata, selection context, and simulation controls to
an external MCP server. It runs as a background-only bridge: it does not create
an Isaac Sim window, add a toolbar/menu action, or register a Stage context-menu
command.

The MCP server is intentionally not embedded in the extension. The extension
runs a local JSON HTTP bridge on `127.0.0.1:8765` by default; the standalone MCP
process connects to that bridge.

## Enable

1. Add this repository root to Isaac Sim **Extension Search Paths**.
2. Enable `zilong.isaac_agent` from the Extensions window.
3. Start the standalone MCP server from this extension's `mcp_server` directory.

Once enabled, the extension only starts the HTTP bridge and serves the endpoints
below. Scene inspection and edits are initiated by MCP tools through that bridge.

## Bridge Endpoints

- `GET /health`
- `GET /scene`
- `GET /object?path=/World/prim`
- `GET /object/{prim_path}`
- `POST /modify/object`
- `POST /physics/collider`
- `POST /physics/rigidbody`
- `POST /simulation/run`
- `POST /simulation/pause`
- `GET /simulation/state`
- `POST /viewport/capture`
- `POST /python/run`
- `POST /script/run`
- `GET /robot/state`
- `GET /context/current`

The default bridge bind address is local-only. To expose it outside the machine,
override the Kit settings:

```text
/exts/zilong.isaac_agent/rpc/host = "0.0.0.0"
/exts/zilong.isaac_agent/rpc/port = 8765
```

On this machine, a service bound to `0.0.0.0:8765` is reachable over Tailscale at
`http://100.66.66.45:8765`.

## Notes

- USD edits are made through live stage APIs and Omniverse commands.
- `/python/run` executes arbitrary Python inside Isaac Sim. It is intentionally
  powerful and should only be exposed to trusted local MCP clients.
- Collider modes for Mesh prims map to USD Physics mesh approximations.
- Capsule collider mode is supported for native `UsdGeom.Capsule` prims.
- Viewport capture and contact details are runtime-dependent and return an
  explicit unsupported result if Isaac services are unavailable.
