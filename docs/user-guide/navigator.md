# Navigator Module – User Guide

The **Navigator** module detects, selects and duplicates quadblocks and triblocks.

---

## Access

1. Open the 3D Viewport sidebar (press `N`).
2. Click the **CTR** tab.
3. Select **Navigator** from the mode dropdown.

---

## Detection and Navigation

### Find Blocks (Navigate button)

Finds the quadblocks and triblocks of the active mesh, starting from the **navigation points** you choose. The addon never guesses where a block starts.

**First time, or to start from a specific block:** select a valid block (its 4 faces, a quadblock centre vertex, or a triblock centre face) and click Navigate. The block is saved as a navigation point and the piece of mesh connected to it is laid out from there, replacing what was there. Other pieces are not modified.

**After editing:** click Navigate with nothing selected. Known blocks are kept, with the same number, and navigation continues from them into the new or edited faces.

**Loose pieces:** each piece that is not connected to the rest needs its own navigation point. Navigate tells how many are missing; **Invalid** selects their faces.

**Choosing the points before navigating:** mark each one with **Navigation List -> Constants -> Assign**, then click Navigate with nothing selected.

**Several navigation points in the same piece:** all of them are reserved before starting, so no navigation can run over the block you chose for another one. If their layouts don't match, some faces are left between them: unmark or move one of the points.

Navigation points and blocks are stored on the mesh, not in materials or indices. They survive deleting, duplicating, separating, joining, mirroring, merging, undoing and saving. A repaired block recovers its number, name and navigation point if 3 of its 4 faces are still there. Numbers of deleted blocks are not used again.

The points are shown in **Navigation List -> Constants**, where you can mark or unmark them. Naming a block does not make it a navigation point.

### Reset (Clear Cache)

Deletes the selected addon data on the object: QB/TB vertex groups, the block detection cache, the **block marks** (layout and navigation points), and the **block names**. Marks and names are kept by default: without marks you have to select a block to navigate again, and blocks get new numbers.

> This action cannot be undone.

---

## Selection Tools

| Button        | Action                                                                             |
| ------------- | ---------------------------------------------------------------------------------- |
| **Quadblock** | Selects only the centre vertices of all quadblocks.                                |
| **Triblock**  | Selects only the centre faces of all triblocks.                                    |
| **Invalid**   | Selects faces that are not part of any detected block (useful for finding errors). |

### Group Selection (collapsible)

Blocks are automatically grouped (1 to 8 or more) so that blocks in the same group never share vertices.

- Quadblock groups dropdown + Select button
- Triblock groups dropdown + Select button

---

## Duplication

### Duplicate All Blocks (Duplicate button)

Opens a file dialog to choose an export directory. Then, for the active object (or several with **Multiple Objects**):

1. Detects the blocks on the current geometry. It continues from the known blocks, so after editing there is no need to press Navigate first.
2. Creates one object per block in a collection named `Processed_Blocks`, replacing the previous result. Each face keeps its own material, UVs and vertex colours. The original mesh geometry is not modified.
3. Names each block with its custom name (**Constants -> Assign**) or the ID of its constant material (`Base_ID`, replaced with `Base`). Other blocks are named `<object>_QB_<number>` / `<object>_TB_<number>`. The number does not change between exports, so the presets that the editor stores by quadblock name stay attached.
4. Exports them to `duplicates/duplicates.obj` with their textures.

Faces that are not part of any block are not exported, and a warning tells how many there are.

> The process temporarily disables PS1 Render and vertex snap modifiers, and renames material suffixes (`.001` -> `_001`).

---

## Cursor / Selection Navigation

- **Navigate from cursor** – Press `Ctrl+L` with the mouse over a face that belongs to a quadblock or triblock. The entire block becomes selected. Works in Edit Mode and supports multi block selection.
- **Navigate from selected faces** – Same operator, but uses the current face selection to select whole blocks.

---

## Keyboard Shortcuts (Default)

| Shortcut       | Action                                             |
| -------------- | -------------------------------------------------- |
| `Ctrl+L`       | Select the entire block under the cursor.          |
| `Ctrl+Shift+D` | Duplicate the block under cursor / selected faces. |
| `Ctrl+Shift+S` | Toggle block seams (Edge menu).                    |

You can customise these in Edit > Preferences > Keymap.

---

## Troubleshooting

| Issue                                                            | Solution                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| ---------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **No blocks found** | Select a valid block and navigate again: 4 faces forming a complete quadblock or triblock, **or** a single quadblock centre vertex, **or** a single triblock centre face. |
| **"No navigation points"** | Select one valid block (4 faces or its centre) and navigate. |
| **"Loose pieces without a navigation point"** | Click **Invalid** to find them, select a block on each piece and navigate. |
| **"N faces are not part of any block"** | Click **Invalid** to select them. They need an even number of rows and columns of quads (or complete triblocks) to form blocks. |
| **Blocks not detected from selection**                           | • **Quadblocks:** Select exactly 4 **quad faces** that meet at a single centre vertex.<br>• **Triblocks:** Select exactly 4 **triangle faces** arranged as a central triangle touching the other three.<br>• **Centre start:** Select a single vertex (quadblock) OR a single triangle face (triblock) that is a valid block centre.                                                                                                                                                   |
| **Shortcuts not working**                                        | • Ensure you are in **Edit Mode**.<br>• Check for conflicts in **Edit > Preferences > Keymap**.<br>• Try resetting to factory keymap if conflicts persist.                                                                                                                                                                                                                                                                                                                             |
| **Selection or list tools pick the wrong faces** | Those tools use the last detection. Run **Navigate** again after editing the mesh. |
