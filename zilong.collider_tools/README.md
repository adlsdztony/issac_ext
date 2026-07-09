# Zilong Collider Tools

`zilong.collider_tools` adds Stage right-click context-menu items for setting collider approximation on USD Mesh prims in Isaac Sim / Omniverse Kit.

## Install

1. Copy or keep the `zilong.collider_tools` folder inside an extension parent folder.
2. In Isaac Sim, open **Window > Extensions**.
3. Open the Extensions settings/options menu and add this repository's root folder to **Extension Search Paths**.
4. Search for **Zilong Collider Tools** or `zilong.collider_tools`.

## Enable

Enable the extension from **Window > Extensions**. It should load without opening a separate UI window.

## Use

Right-click a Mesh or Xform in the Stage tree. If the clicked/selected prim is a Mesh, or contains child Mesh prims, these submenu items are shown:

- `Collider Approximation > Convex Hull`
- `Collider Approximation > Convex Decomposition`
- `Collider Approximation > Mesh Simplification`
- `Collider Approximation > Sphere`
- `Collider Approximation > Triangle Mesh / None`
- `Collider Approximation > SDF`
- `Collider Tools > Select Child Meshes`

The approximation commands recurse under selected or right-clicked Xforms and apply the setting to every nested Mesh. Multiple selected Meshes and multiple selected Xforms are supported.

The extension applies `UsdPhysics.CollisionAPI` and `UsdPhysics.MeshCollisionAPI` to each Mesh if they are missing, then sets `physics:approximation`. For SDF, it also applies `PhysxSchema.PhysxSDFMeshCollisionAPI`. It does not add a rigid body.

`Collider Tools > Select Child Meshes` selects all Mesh prims found under the selected or right-clicked target.

After each operation, the Isaac Sim log reports the number of Mesh prims processed and lists their USD paths.

## Collider Modes

- **Convex Hull** (`convexHull`): A fast single convex shape around the Mesh. Useful for dynamic objects where accuracy can be approximate.
- **Convex Decomposition** (`convexDecomposition`): Splits a complex shape into multiple convex pieces. Useful when a single convex hull is too coarse.
- **Mesh Simplification** (`meshSimplification`): Uses a simplified collision mesh. Useful for balancing collision fidelity and performance.
- **Sphere** (`boundingSphere`): Uses a bounding sphere computed around the Mesh. Useful for simple dynamic collision.
- **Triangle Mesh / None** (`none`): Uses triangle mesh behavior where supported by the simulator. Useful for static environment geometry.
- **SDF** (`sdf`): Uses signed distance field collision. Useful for detailed collision on supported Meshes and workflows.
