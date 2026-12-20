# Limitations

This document outlines known technical limitations of the CTR Toolkit, particularly those related to Blender’s APIs and the addon’s design.

## General Limitations

- **Edit Mode required** – Detection, selection, and duplication of blocks only work when the mesh is in **Edit Mode**.
- **No Ngons** – Faces with more than 4 vertices are ignored by block detection and flagged as `invalid_geometry` by the Validator.
- **Constant materials** are only supported for files from previous versions. They are read, but no longer created.

## Navigator Module

- Quadblock detection expects exactly **4 quad faces** around a single central vertex.
- The editor also accepts incomplete quadblocks (1 to 3 faces, or quads mixed with triangles). The addon does not detect those yet.
- Triblock detection expects exactly **4 triangular faces** (one central triangle + three adjacent triangles) with correct edge sharing.
- Block marks are stored in mesh attributes: `ctr_block_id` (face, integer), `ctr_block_origin` (face, integer, 1 = navigation point), `ctr_block_center` (face corner, integer) and `ctr_block_name` (face, text). Deleting them loses the stored layout or names. The next free number is in the mesh property `ctr_next_block_id`.
- `ctr_block_name` must be read and written with **bmesh**: up to Blender 4.0, `mesh.attributes` ignores the text length and returns deleted names.
- Operations that rebuild the mesh (remesh, some booleans) can lose the marks and names.
- Blender 5.0 prints "Code marked as unreachable has been executed" in the console when joining objects that have names. The names are kept.
- The selection, list and vertex group tools use the result of the last Navigate or export. Navigate again after editing. The export itself always detects the blocks again.

## Item List Module

- Vertex groups are **static** – they are not automatically updated when the mesh changes. You must re‑run `Generate` after editing.
- Block groups are stored **per scene**, not per object. Groups do not survive copying objects to another scene.

## Validator Module

- **Out‑of‑range detection** uses a **hardcoded** 1000‑unit box from `(-500,-500,-500)` to `(500,500,500)`. The optional `Range` empty is purely visual and does **not** affect validation.
- The **Remove** button deletes objects or faces irreversibly (undo is available only within the current Blender session).
- Vertex group validation requires **vertex groups** to exist. Run `Item List → Generate` first.

## Render Module

- Vertex snap modifier (`VX_WorldSnap`) requires **Blender 4.0 or newer**.
- PS1 Resolution effect uses the **Compositor**. If compositing is disabled, the effect will not be visible.
- Split Screen only works when there is an existing **Properties** area (e.g., the default right‑side panel in the 3D Viewport).
- The render effect expects a **single Color Attribute** named exactly `VertexColor`. Extra or renamed attributes break the effect.

## Export Module

- Texture remapping modifies material nodes **inside Blender** and may affect other objects sharing the same material. Use with caution.
- Massive duplication (Export Duplicates + Processed) can be slow on meshes with thousands of blocks.
- The duplicate export process temporarily disables PS1 Render and vertex snap modifiers – this is normal.

## Updater Module

- Works only with **public GitHub repositories**. Private forks are not supported.
- On some corporate networks, SSL certificate verification may fail – use the manual download option.
- After updating, Blender **must be restarted** for changes to take full effect.

## Testing Environment

- Tests run in **background mode** (`--background`). Operators that open file dialogs must be called with `'EXEC_DEFAULT'`, not `'INVOKE_DEFAULT'`.
- Keymap registration and timers are automatically skipped in background mode to prevent errors.
