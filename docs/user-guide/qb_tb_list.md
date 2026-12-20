# Item List Module – User Guide

The **Item List** module displays all detected quadblocks and triblocks in a sortable, filterable list.  
It allows you to select, group, duplicate, name blocks, and manage their vertex groups.

---

## Access

1. Open the 3D Viewport sidebar (press `N`).
2. Click the **CTR** tab.
3. Expand the **Navigation List** panel (it is collapsed by default).

> **Requirement:** You must be in **Edit Mode** on a mesh that has block detection data (run **Navigate** from the Navigator panel first).

---

## Display Modes

The panel can show blocks in two different ways. Switch between them using the two buttons at the top of the panel.

| Mode              | Description                                                                                                                                      |
| ----------------- | ------------------------------------------------------------------------------------------------------------------------------------------------ |
| **Vertex Groups** | Displays each block as a vertex group (`QB_` for quadblocks, `TB_` for triblocks). Use this mode to generate, clear, and validate vertex groups. |
| **Constants**     | Displays the named blocks and the navigation points. Use this mode to name, mark, and group blocks.                                              |

---

## Vertex Groups Mode

### Prerequisites

- Blocks must be detected (`Navigate` button in Navigator panel).
- Vertex groups are **not** automatically created. You must generate them explicitly.

### Main Controls

| Button       | Action                                                                                                                                                     |
| ------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Generate** | Creates a vertex group for every detected quadblock and triblock. Existing block groups are **removed** first to ensure a clean state.                     |
| **Clear**    | Removes vertex groups. A dialog lets you choose: **Clear All** (all groups) or **Clear only selected blocks** (based on face/vertex selection in 3D view). |
| **Groups**   | Dropdown menu that lets you select a vertex group by name and immediately select its vertices/faces in the 3D view.                                        |
| **Check**    | Adds the currently selected blocks (by faces/vertices) to the multi‑selection checklist (see below).                                                       |

### Filters and Sorting

- **QB / TB icons** – Toggle display of quadblocks / triblocks.
- **Check All** – Checks all visible items in the list (respects filters and search).
- **Uncheck All** – Unchecks all visible items.
- **Sort by type** – Toggle between QB‑first / TB‑first sorting.
- **Sort alphabetically** – Toggle A‑Z / Z‑A sorting.
- **Material filter** – Dropdown to show only blocks that use a specific material.
- **Issue filter** – Dropdown to show blocks with specific validation issues (Invalid UVs, Out of Range, Degenerated UVs, etc.). Issues are stored by the **Validate Groups** operator (see below).
- **Search box** – Filters block names, IDs, or material names.

### Multi‑Selection and 3D Selection

- Each item in the list has a **checkbox** on the left.
- Checking/unchecking an item automatically **selects/deselects** the corresponding geometry in the 3D view.
- Use the **Select Multi Checked** operator (available from the **Check** button’s dropdown) to select all checked items in 3D.
- Use the **Add to Checklist** button (next to the list) to add the currently selected 3D blocks to the checklist.

### Validation

| Button                            | Action                                                                                                                                                                                                       |
| --------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| **Validate Groups**               | Analyses every vertex group (or constant material) and stores issues (invalid geometry, UV problems, out of range, etc.) in the object. These issues then become available in the **Issue filter** dropdown. |
| **Warning icon** (on a list item) | Opens a popup with detailed issues for that block.                                                                                                                                                           |

---

## Constants Mode

A block name is the name of the quadblock in Crash Team Editor. Blocks without a custom name are exported as `<object>_QB_<number>` / `<object>_TB_<number>`.

The name is stored in the faces of the block, not in a material. It survives edits, works with any number of materials per block and does not create duplicated materials.

### Main Controls

| Button                  | Action                                                                                                                                                     |
| ----------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Assign**              | Sets the selected block, navigated or not (if it is new, select its 4 faces or its centre): an optional **Name** and whether it is a **Navigation Point**. With several blocks selected, the name is numbered (`turbo_1`, `turbo_2`...) or kept if you leave it empty. With one block, an empty name goes back to the automatic one. |
| **Pencil** (list item)  | Renames that block.                                                                                                                                        |
| **Nav icon** (list item) | Marks or unmarks the block as navigation point. The layout does not change. An unmarked block stays in the list, with a random name if it had none. |
| **Groups** (dropdown)   | Manages groups of named blocks (see below).                                                                                                                |
| **Check**               | Adds the selected blocks to the checklist.                                                                                                                 |
| **Clear**               | Removes the name and the navigation point of the checked and selected blocks, or of all of them. Removing a navigation point also undoes the blocks found from it. If that piece of mesh has other points, it is laid out again from them. To fix a wrong point: clear it, select the correct block and click **Navigate**.|

Spaces are replaced with `_`, since the editor cuts names at the first space. A name can't be repeated, match an object of the file, or end like an automatic name (`_QB_4`).

A navigation point without name is listed by its number (`QB #12`). Names and navigation points are independent: naming a block of the main mesh does not affect navigation.

### What happens to the name when editing

- **Delete a face and fill it again:** the block recovers its name and number.
- **Duplicate with Blender (`Shift+D`):** the original keeps the name, the copy has none.
- **Subdivide:** only one of the new blocks keeps the name.
- **Join objects:** each block keeps its name. If both objects had the same name, only one keeps it.
- **Mirror and other modifiers:** the copies are exported as `<name>_001`.

Navigate and the export tell you when a copy is left without name or a name is lost.

### Filters and Sorting

- **QB / TB icons** – Toggle display of quadblocks / triblocks.
- **Check All / Uncheck All**, **Sort by type / alphabetically** – Same as vertex groups mode.
- **Material filter** – Shows only the blocks with that material (the first one if it has several).
- **Navigation filter** – All, only navigation points, or only named blocks that are not navigation points.
- **Search box** – Filters names, materials, numbers, or block types.

### Groups

- **Groups dropdown** (labelled with the current active group name) opens the **Manage Groups** dialog, where you can create or delete groups and add or remove the checked items.
- When a group is active, the list **only shows the blocks of that group**.

### Duplicate Block

**Duplicate Block** (**Mesh** menu or `Ctrl+Shift+D`) copies the selected blocks in place and leaves the copy selected, ready to move. Copies of named blocks get a suffix (`start` -> `start_001`). Each copied piece keeps its navigation points, or gets one if it had none, and the rest of the mesh is not navigated again.

### Constant materials from development versions

Old test files stored the name in a duplicated material (`grass_IDstart`). They still work: the block is exported as `start` with the material `grass`.

With **Edit -> Preferences -> Add-ons -> Blender CTR Toolkit -> Developer Tools** enabled, objects with constant materials show a **Developer Tools: Constant Materials** box with two buttons (and **Reset** shows the option to clear them):

- **Convert** turns them into block names, gives the faces the base material back and deletes the duplicated materials that nothing else uses. The exported names don't change.
- **Discard** removes the constants **and their names**.

---

## Troubleshooting

| Issue                                                  | Solution                                                                                                                                                                                                                                    |
| ------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **No items appear in the list**                        | • Make sure you have run **Navigate** in the Navigator panel.<br>• For Vertex Groups mode, click **Generate** after detection.<br>• Check that the QB/TB filter icons are enabled.<br>• Clear any active material, group, or search filter. |
| **Assign asks to select a block**                    | Any face or the centre is enough if the block was navigated. If it is new, select its 4 faces, the centre vertex (quadblock) or the centre face (triblock). |
| **A name is not accepted**                             | It is used by another block or by an object of the file, or it looks like an automatic name. |
| **The list shows a block that no longer exists**       | The list shows the last detection. Run **Navigate** to update it. |
| **Group management dialog does not show my groups**    | Groups are saved per **scene** (not per object). If you switch scenes, groups are not transferred.                                                                                                                                          |

---

## Keyboard Shortcuts (Contextual)

| Shortcut       | Action                                                                    |
| -------------- | ------------------------------------------------------------------------- |
| `Ctrl+Shift+D` | Duplicate the selected block(s).                                          |
| `Ctrl+Shift+S` | Toggle block seams (marks/unmarks external edges of all detected blocks). |
| `Ctrl+Shift+A` | Mark the selected block(s) as navigation points, with a random name if they have none. |

These shortcuts are active in **Edit Mode** when a mesh with block data is selected.
