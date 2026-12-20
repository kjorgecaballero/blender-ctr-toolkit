"""
QB/TB Duplication Operator
Builds one object per block and exports them to OBJ
"""

import bpy
import os
import re

from ...utils.compat import (
    execute_obj_export,
    ensure_objects_in_view_layer,
    cleanup_temporarily_linked_objects
)
from ..qb_tb_export.export_settings import ExportSettings
from ..qb_tb_export.texture_handler import TextureHandler
from ...utils.export_helpers import (
    temporary_disable_ps1_render,
    restore_ps1_render,
    get_vertex_snap_modifiers,
    disable_vertex_snap_modifiers,
    restore_vertex_snap_modifiers
)
from ...utils.qb_tb_navigator.block_extractor import extract_blocks, PROCESSED_COLLECTION


def export_duplicated_objects_to_path(context, objects, obj_filepath, texture_dir, settings):
    if not objects:
        return False

    previous_mode = context.mode
    if previous_mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')

    original_active = context.view_layer.objects.active
    original_selection = context.selected_objects[:]

    # Ensure all objects are in the view layer (Blender 5.0)
    temporarily_linked = ensure_objects_in_view_layer(objects, context)

    try:
        for ob in bpy.data.objects:
            ob.select_set(False)
        for obj in objects:
            obj.select_set(True)
        if objects:
            context.view_layer.objects.active = objects[0]

        class TempExportProps:
            def __init__(self):
                self.filepath = obj_filepath
                self.use_selection = True
                self.export_colors = settings.export_colors
                self.export_textures = settings.include_textures
                self.path_mode = settings.path_mode
                self.global_scale = settings.global_scale
                self.export_quadblocks = True
                self.export_triblocks = True
                self.export_invalid_uvs = True
                self.export_degenerated_uvs = True
                self.apply_modifiers = False
                self.separate_loose_parts = False

        temp_props = TempExportProps()

        if settings.include_textures and texture_dir:
            try:
                os.makedirs(texture_dir, exist_ok=True)
                texture_handler = TextureHandler()
                texture_handler.copy_textures_to_folder(texture_dir, objects)
            except Exception as e:
                print(f"Error copying textures: {e}")

        result = execute_obj_export(temp_props, objects)

    finally:
        # Clean up temporary view-layer links
        cleanup_temporarily_linked_objects(temporarily_linked, context)

        # Restore selection and active object
        for ob in bpy.data.objects:
            ob.select_set(False)
        for obj in original_selection:
            if obj.name in bpy.data.objects:
                obj.select_set(True)
        if original_active and original_active.name in bpy.data.objects:
            context.view_layer.objects.active = original_active

        if previous_mode != 'OBJECT' and previous_mode is not None:
            try:
                bpy.ops.object.mode_set(mode=previous_mode)
            except:
                pass

    return 'FINISHED' in result


def sanitize_material_suffixes(obj, report):
    """Rename materials ending in .001 to _001, keeping their constants in sync."""
    from ...utils.material_utils import rename_base_material_family
    renamed_count = 0
    for slot in obj.material_slots:
        mat = slot.material
        if not mat:
            continue
        old_name = mat.name
        match = re.search(r'\.(\d{1,3})$', old_name)
        if match:
            new_name = re.sub(r'\.(\d{1,3})$', r'_\1', old_name)
            original_new = new_name
            counter = 1
            while new_name in bpy.data.materials and new_name != old_name:
                new_name = f"{original_new}_{counter:03d}"
                counter += 1
            if new_name != old_name:
                success, msg, updated = rename_base_material_family(obj, old_name, new_name)
                if success:
                    report({'INFO'}, msg)
                    renamed_count += 1
                else:
                    report({'WARNING'}, f"Could not rename material '{old_name}': {msg}")
    if renamed_count:
        report({'INFO'}, f"Renamed {renamed_count} material family(s) in {obj.name}")


def duplicate_blocks(context, sources, directory, report):
    """
    Extract every block of the source objects into the "Processed_Blocks" collection and
    export them to <directory>/duplicates/duplicates.obj. The source geometry is not modified.

    Args:
        sources: list of mesh objects
        report: function(type_set, message), e.g. Operator.report

    Returns:
        ExtractionReport, or None if there was nothing to export
    """
    original_mode = context.object.mode if context.object else 'OBJECT'
    if original_mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')

    ps1_was_active = temporary_disable_ps1_render(context)
    snap_states = disable_vertex_snap_modifiers(get_vertex_snap_modifiers(sources))

    # Blender skips the modifiers of hidden objects
    temporarily_linked = ensure_objects_in_view_layer(sources, context)
    visibility = [(obj, obj.hide_viewport, obj.hide_get()) for obj in sources]
    for obj in sources:
        obj.hide_viewport = False
        obj.hide_set(False)
    try:
        for obj in sources:
            sanitize_material_suffixes(obj, report)

        result = extract_blocks(context, sources)

        for name, count in result.unassigned.items():
            report({'WARNING'}, f"'{name}': {count} faces are not part of any block and were NOT exported. "
                                "Navigate, then use 'Invalid' to select them")
        for name, (pieces, count) in result.loose.items():
            report({'WARNING'}, f"'{name}': {pieces} loose pieces ({count} faces) have no navigation point. "
                                "Select a block on each one and navigate")
        for name, names in result.duplicated_names.items():
            report({'INFO'}, f"'{name}': copies of named blocks are left without name: {', '.join(names)}")
        for name, names in result.lost_names.items():
            report({'WARNING'}, f"'{name}': the layout changed and these names have no block now: {', '.join(names)}")
        if result.renamed:
            report({'WARNING'}, "Names already in use, exported with a suffix: "
                                + ', '.join(f"{wanted} -> {final}" for wanted, final in result.renamed[:5]))
        if result.material_loss:
            report({'WARNING'}, f"{len(result.material_loss)} triblocks will lose one face material in the editor: "
                                "the center face needs the material of a neighbour with matching UVs "
                                f"({', '.join(result.material_loss[:5])})")
        if not result.objects:
            report({'WARNING'}, "No blocks found to duplicate")
            return None

        settings = ExportSettings.from_scene_props(context)
        settings.include_textures = True
        duplicates_dir = os.path.join(directory, "duplicates")
        os.makedirs(duplicates_dir, exist_ok=True)
        obj_filepath = os.path.join(duplicates_dir, "duplicates.obj")
        if not export_duplicated_objects_to_path(
                context, result.objects, obj_filepath,
                os.path.join(duplicates_dir, "textures"), settings):
            report({'ERROR'}, "Export failed")
            return None

        report({'INFO'}, f"Extracted {result.quadblocks} quadblocks and {result.triblocks} triblocks "
                         f"to collection '{PROCESSED_COLLECTION}' and {obj_filepath}")
        return result
    finally:
        for obj, hide_viewport, hidden in visibility:
            obj.hide_set(hidden)
            obj.hide_viewport = hide_viewport
        cleanup_temporarily_linked_objects(temporarily_linked, context)
        restore_vertex_snap_modifiers(snap_states)
        restore_ps1_render(context, ps1_was_active)
        if original_mode != 'OBJECT' and context.object and context.object.mode != original_mode:
            bpy.ops.object.mode_set(mode=original_mode)


class NAVIGATOR_OT_DuplicateAllBlocksByGroup(bpy.types.Operator):
    bl_idname = "navigator.duplicate_all_blocks_by_group"
    bl_label = "Duplicate ALL Blocks"
    bl_description = "Create a separate object for every quadblock and triblock and export them to OBJ"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        if context.mode == 'EDIT_MESH' and context.edit_object:
            return True
        if context.mode == 'OBJECT' and context.selected_objects:
            return any(obj.type == 'MESH' for obj in context.selected_objects)
        return False

    directory: bpy.props.StringProperty(
        name="Export Directory",
        description="Choose a directory to export duplicated blocks",
        subtype='DIR_PATH',
        default=""
    )

    multiple_objects: bpy.props.BoolProperty(
        name="Multiple Objects",
        description="Process all selected mesh objects (all visible ones from Edit Mode) instead of only the active one",
        default=False,
    )

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        if not self.multiple_objects:
            candidates = [context.edit_object or context.active_object]
        elif context.mode == 'EDIT_MESH':
            candidates = [obj for obj in context.view_layer.objects if obj.visible_get()]
        else:
            candidates = context.selected_objects

        # A previous result is replaced, never used as a source
        previous = bpy.data.collections.get(PROCESSED_COLLECTION)
        sources = [
            obj for obj in candidates
            if obj and obj.type == 'MESH' and not (previous and obj.name in previous.objects)
        ]
        if not sources:
            self.report({'ERROR'}, "No mesh objects to duplicate.")
            return {'CANCELLED'}

        result = duplicate_blocks(context, sources, self.directory, self.report)
        return {'FINISHED'} if result else {'CANCELLED'}


classes = [
    NAVIGATOR_OT_DuplicateAllBlocksByGroup,
]
