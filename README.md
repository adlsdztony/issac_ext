# Isaac Sim Extensions

This repository contains shared Isaac Sim / Omniverse Kit Python extensions.

## Clone

Clone the repository to any local workspace:

```bash
git clone https://github.com/adlsdztony/isaac_ext.git
cd isaac_ext
pwd
```
It will print the path you need to add to Isaac Sim Extension.

## Install In Isaac Sim

1. Open Isaac Sim.
2. Open **Window > Extensions**.
3. Open the Extensions settings menu.
4. Add this repository's root folder to **Extension Search Paths**.
5. Refresh the extension list if Isaac Sim does not refresh automatically.
6. You should now see the available extensions in THIRD PARTY tab. Enable the extension you want to use.

Do not add an individual extension folder such as `zilong.collider_tools`; add the parent repository folder that contains extension folders.

## Enable An Extension

1. In **Window > Extensions**, search for the extension name.
2. Enable the extension with the toggle.
3. Check the Isaac Sim console/log for startup messages if the extension does not appear to work.

Available extensions:

- `zilong.collider_tools`: Stage right-click tools for setting Mesh collider approximation modes.
- `zilong.isaac_agent`: Isaac Sim bridge extension with its companion MCP server in
  `zilong.isaac_agent/mcp_server`.

Each extension may also include its own README with usage details.

Standalone services:

- `zilong.isaac_agent/mcp_server`: MCP server named `isaac-codex`; run it as a
  separate process after enabling `zilong.isaac_agent`.

## Develop

Use the standard Isaac Sim extension layout:

```text
extension.name/
  config/
    extension.toml
  package/
    module/
      __init__.py
      extension.py
  README.md
```

## Contribute

1. Create a branch for your change.
2. Keep each change focused on one extension or one shared concern.
3. Update the relevant extension README when behavior or installation steps change.
4. Run lightweight validation before committing.
5. Review `git status --short` before committing so unrelated local files are not included.
6. Open a pull request with a short summary, test notes, and any Isaac Sim version assumptions.

When adding a new extension, include:

- `config/extension.toml`
- Python module files
- An extension-level `README.md`
- Clear startup/shutdown behavior
- Notes for any required Isaac Sim or Kit dependencies
