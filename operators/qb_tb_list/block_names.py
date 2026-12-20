"""
Block Name Operators
Name blocks and convert the old constant materials. See utils/qb_tb_navigator/block_names.py
"""

import bmesh
import bpy
from bpy.app.handlers import persistent

from ...utils.qb_tb_navigator.block_cache import get_block_label
from ...utils.qb_tb_navigator.block_marks import (
    ensure_mark_layers,
    ensure_name_layer,
    get_next_id,
    read_intact_blocks,
    store_next_id,
    write_marks,
)
from ...utils.qb_tb_navigator.block_names import (
    clean_block_name,
    clear_blocks,
    convert_constant_materials,
    get_blocks_to_assign,
    get_cached_names,
    get_name_error,
    get_selected_blocks,
    get_selected_names,
    make_random_name,
    refresh_name_cache,
    rename_list_references,
    set_block_names,
    set_origins,
)


@persistent
def update_list_after_undo(*_):
    """In edit mode Blender only undoes the mesh, and the list is stored in the object."""
    context = bpy.context
    for obj in context.view_layer.objects:
        if obj.type == 'MESH' and obj.mode == 'EDIT':
            refresh_name_cache(context.scene, obj, bmesh.from_edit_mesh(obj.data))


def _find_blocks_to_assign(obj, bm):
    bm.verts.index_update()
    bm.faces.index_update()
    bm.verts.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    return get_blocks_to_assign(obj, bm)


def _number_new_blocks(obj, bm, blocks, known):
    """Give a number to the blocks that were never navigated."""
    is_new = blocks[0] not in known
    if is_new or not blocks[0].id:
        marks = write_marks(bm, known + blocks if is_new else known, get_next_id(obj.data))
        store_next_id(obj.data, marks)


def _update_blocks(context, obj, bm, blocks, names, origin=None):
    """Set the names and, if 'origin' is given, the navigation points. Keeps groups and checks."""
    labels = {block: get_block_label(block) for block in blocks}
    if names:
        set_block_names(obj, bm, names)
    if origin is not None:
        set_origins(obj, bm, blocks, origin)
    rename_list_references(context.scene, obj, {
        label: get_block_label(block) if block.name or block.origin else ""
        for block, label in labels.items()})
    bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)


def _get_random_names(bm, blocks):
    """Return {block: name} for the blocks without name."""
    taken = {b.name for b in read_intact_blocks(bm)}
    names = {}
    for block in blocks:
        if not block.name:
            names[block] = make_random_name(taken)
            taken.add(names[block])
    return names


class LIST_OT_AssignBlock(bpy.types.Operator):
    bl_idname = "list.assign_block"
    bl_label = "Assign"
    bl_description = ("Set the name and the navigation point of the selected block(s). A new block only has to be valid: "
                      "select its 4 faces or its center, there is no need to navigate first")
    bl_options = {'REGISTER', 'UNDO'}

    name: bpy.props.StringProperty(
        name="Name",
        description="Optional. It is the name of the quadblock in the editor",
        default="",
        options={'SKIP_SAVE'},
    )
    nav_point: bpy.props.BoolProperty(
        name="Navigation Point",
        description="Navigation starts from this block, and the navigation of other blocks never replaces it",
        default=False,
        options={'SKIP_SAVE'},
    )
    target: bpy.props.StringProperty(
        description="Edit the block with this name instead of the selected ones",
        default="",
        options={'HIDDEN', 'SKIP_SAVE'},
    )
    # draw() runs on every key press, so it must not read the mesh
    block_count: bpy.props.IntProperty(default=0, options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return context.edit_object is not None and context.mode == 'EDIT_MESH'

    def _get_blocks(self, obj, bm):
        """Return (blocks, known blocks), reporting why if there are none."""
        if self.target:
            known = read_intact_blocks(bm)
            blocks = [b for b in known if get_block_label(b) == self.target][:1]
            error = f"No complete block is named '{self.target}'. Run Navigate to update the list."
        else:
            blocks, known, error = _find_blocks_to_assign(obj, bm)
        if not blocks:
            self.report({'WARNING'}, error)
        return blocks, known

    def invoke(self, context, event):
        obj = context.edit_object
        blocks, known = self._get_blocks(obj, bmesh.from_edit_mesh(obj.data))
        if not blocks:
            return {'CANCELLED'}
        self.block_count = len(blocks)
        self.name = blocks[0].name if len(blocks) == 1 else ""
        # The usual reason to assign a block before navigating is to start from it
        self.nav_point = blocks[0] not in known or all(block.origin for block in blocks)
        return context.window_manager.invoke_props_dialog(self, width=350)

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "name")
        layout.prop(self, "nav_point")
        name = clean_block_name(self.name)
        if self.block_count > 1:
            text = f"{name}_1, {name}_2..." if name else "names are kept"
            layout.label(text=f"{self.block_count} blocks: {text}", icon='INFO')

    def execute(self, context):
        obj = context.edit_object
        bm = bmesh.from_edit_mesh(obj.data)
        ensure_mark_layers(bm)
        ensure_name_layer(bm)
        blocks, known = self._get_blocks(obj, bm)
        if not blocks:
            return {'CANCELLED'}
        self.block_count = len(blocks)

        names = self._get_new_names(bm, blocks)
        if names is None:
            return {'CANCELLED'}
        # Compared with the current state, so a mix of points and normal blocks is kept as it is
        origin = all(block.origin for block in blocks)
        new_origin = self.nav_point if self.properties.is_property_set("nav_point") else origin

        is_new = blocks[0] not in known
        if is_new:      # an empty name must not delete the one a repaired block recovers
            names = {block: name for block, name in names.items() if name}
        if is_new and not new_origin and not names:
            self.report({'WARNING'}, "Nothing to assign: write a name or enable Navigation Point.")
            return {'CANCELLED'}
        _number_new_blocks(obj, bm, blocks, known)
        _update_blocks(context, obj, bm, blocks, names, new_origin if new_origin != origin else None)

        text = f"'{get_block_label(blocks[0])}'" if len(blocks) == 1 else f"{len(blocks)} blocks"
        self.report({'INFO'}, f"Assigned {text}{' as navigation point' if new_origin else ''}")
        return {'FINISHED'}

    def _get_new_names(self, bm, blocks):
        """Return {block: name} with the names to change, or None if the name is not valid."""
        if not self.properties.is_property_set("name"):
            return {}
        name = clean_block_name(self.name)
        if not name:
            # With several blocks the field starts empty, it must not delete their names
            return {blocks[0]: ""} if len(blocks) == 1 else {}
        if len(blocks) == 1 and name == blocks[0].name:
            return {}

        chosen = {block.id for block in blocks}
        taken = {b.name for b in read_intact_blocks(bm) if b.name and b.id not in chosen}
        if len(blocks) == 1:
            error = f"'{name}' is already used by another block" if name in taken else get_name_error(name)
            if error:
                self.report({'ERROR'}, f"{error}. Choose another name.")
                return None
            return {blocks[0]: name}

        names = {}
        number = 1
        for block in blocks:
            while f"{name}_{number}" in taken or get_name_error(f"{name}_{number}"):
                number += 1
                if number > 100000:     # every candidate is invalid, e.g. "x_QB"
                    self.report({'ERROR'}, f"'{name}' can't be used as a base name. Choose another name.")
                    return None
            names[block] = f"{name}_{number}"
            number += 1
        return names


class LIST_OT_AddNavigationPoint(bpy.types.Operator):
    bl_idname = "list.add_navigation_point"
    bl_label = "Add Navigation Point"
    bl_description = ("Mark the selected block(s) as navigation points, with a random name if they have none. "
                      "There is no need to navigate first")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.edit_object is not None and context.mode == 'EDIT_MESH'

    def execute(self, context):
        obj = context.edit_object
        bm = bmesh.from_edit_mesh(obj.data)
        ensure_mark_layers(bm)
        ensure_name_layer(bm)
        blocks, known, error = _find_blocks_to_assign(obj, bm)
        if not blocks:
            self.report({'WARNING'}, error)
            return {'CANCELLED'}

        _number_new_blocks(obj, bm, blocks, known)
        _update_blocks(context, obj, bm, blocks, _get_random_names(bm, blocks), True)
        text = f"'{blocks[0].name}'" if len(blocks) == 1 else f"{len(blocks)} blocks"
        self.report({'INFO'}, f"Assigned {text} as navigation point")
        return {'FINISHED'}


class LIST_OT_ToggleBlockOrigin(bpy.types.Operator):
    bl_idname = "list.toggle_block_origin"
    bl_label = "Toggle Navigation Point"
    bl_description = ("Mark/unmark the selected block(s) as navigation points. They are never replaced by the "
                      "navigation started from another block. Unmarked blocks stay in the list, use Clear to remove them")
    bl_options = {'REGISTER', 'UNDO'}

    target: bpy.props.StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return context.edit_object is not None and context.mode == 'EDIT_MESH'

    def execute(self, context):
        obj = context.edit_object
        bm = bmesh.from_edit_mesh(obj.data)
        ensure_mark_layers(bm)
        ensure_name_layer(bm)
        if self.target:
            blocks = [b for b in read_intact_blocks(bm) if get_block_label(b) == self.target][:1]
        else:
            blocks = get_selected_blocks(bm)
        if not blocks:
            self.report({'WARNING'}, "No known block selected. To start from a new block, select it and click Navigate.")
            return {'CANCELLED'}

        state = not all(block.origin for block in blocks)
        # The list only shows blocks with a name or a point, so without a name they would disappear
        names = {} if state else _get_random_names(bm, [b for b in blocks if b.origin])
        _update_blocks(context, obj, bm, blocks, names, state)
        self.report({'INFO'}, f"{'Marked' if state else 'Unmarked'} {len(blocks)} navigation points")
        return {'FINISHED'}


class LIST_OT_ClearBlockNames(bpy.types.Operator):
    bl_idname = "list.clear_block_names"
    bl_label = "Clear Names and Navigation Points"
    bl_description = ("Remove blocks from this list: their name and their navigation point, with the blocks found from it. "
                      "Geometry and materials are not modified")
    bl_options = {'REGISTER', 'UNDO'}

    clear_mode: bpy.props.EnumProperty(
        name="Clear Mode",
        items=[
            ('SELECTED', "Clear Selected", "Clear the checked items AND the selected blocks"),
            ('ALL', "Clear All", "Clear all the names and navigation points of this object"),
        ],
        default='SELECTED'
    )

    @classmethod
    def poll(cls, context):
        return context.edit_object is not None and context.mode == 'EDIT_MESH'

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=300)

    def draw(self, context):
        self.layout.column(align=True).prop(self, "clear_mode", expand=True)

    def execute(self, context):
        obj = context.edit_object
        bm = bmesh.from_edit_mesh(obj.data)
        cached = get_cached_names(obj)
        if self.clear_mode == 'ALL':
            labels = None
        else:
            checked = dict(obj.get("multi_selected_items", {}))
            labels = {label for label in checked if label in cached}.union(get_selected_names(bm))

        bm.verts.index_update()
        bm.faces.index_update()
        bm.verts.ensure_lookup_table()
        bm.faces.ensure_lookup_table()
        removed, layout_changed = clear_blocks(obj, bm, labels)
        if not removed and not layout_changed:
            self.report({'WARNING'}, "No items of the list checked or selected." if labels is not None else "Nothing to clear.")
            return {'CANCELLED'}
        rename_list_references(context.scene, obj, {label: "" for label in (cached if labels is None else labels)})
        message = f"Cleared {removed} blocks"
        if layout_changed:
            # A block left selected would be a navigation point again with the next Navigate
            for elements in (bm.verts, bm.edges, bm.faces):
                for element in elements:
                    element.select = False
            message += ". To navigate that piece again, select the correct block and click Navigate"
        bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)
        self.report({'INFO'}, message)
        return {'FINISHED'}


class LIST_OT_ConvertConstantMaterials(bpy.types.Operator):
    bl_idname = "list.convert_constant_materials"
    bl_label = "Convert to Block Names"
    bl_description = ("Turn the constant materials of this object into block names: 'grass_IDstart' becomes "
                      "the name 'start' with the material 'grass'. The exported names don't change")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.edit_object is not None and context.mode == 'EDIT_MESH'

    def execute(self, context):
        obj = context.edit_object
        bpy.ops.object.mode_set(mode='OBJECT')
        try:
            renamed, materials = convert_constant_materials(obj)
        finally:
            bpy.ops.object.mode_set(mode='EDIT')
        if not materials:
            self.report({'WARNING'}, "No constant materials found.")
            return {'CANCELLED'}
        rename_list_references(context.scene, obj, renamed)

        message = f"Replaced {materials} constant materials, {len(renamed)} of them are block names now"
        if len(renamed) < materials:
            self.report({'WARNING'}, f"{message}. The rest had no ID or no complete block")
        else:
            self.report({'INFO'}, message)
        return {'FINISHED'}


classes = [
    LIST_OT_AssignBlock,
    LIST_OT_AddNavigationPoint,
    LIST_OT_ToggleBlockOrigin,
    LIST_OT_ClearBlockNames,
    LIST_OT_ConvertConstantMaterials,
]
