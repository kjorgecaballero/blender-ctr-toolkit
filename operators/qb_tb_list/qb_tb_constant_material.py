"""
QB/TB Constant Material Operators
Constant materials named blocks in previous versions ("grass_IDstart"). New names are stored in
the faces (see block_names.py); this only removes the old ones, discarding the names.
"""

import bpy
import bmesh

from ...utils.qb_tb_navigator import get_faces_by_material_name
from ...utils.qb_tb_navigator.qb_tb_navigation_utils import detect_block_from_selection


class LIST_OT_ClearConstantMaterial(bpy.types.Operator):
    bl_idname = "list.clear_constant_material"
    bl_label = "Clear Constant Materials"
    bl_description = "Restore the base material and discard the names. Use Convert to keep them"
    bl_options = {'REGISTER', 'UNDO'}

    clear_mode: bpy.props.EnumProperty(
        name="Clear Mode",
        items=[
            ('SELECTED', "Clear Selected", "Clear checked items AND selected blocks"),
            ('ALL', "Clear All", "Clear all constants from this object"),
            ('INVALID_ONLY', "Clear Invalid Only", "Clear any constant material with invalid face count or geometry"),
        ],
        default='SELECTED'
    )
    purge_unused: bpy.props.BoolProperty(
        name="Purge Unused Data",
        description="Remove all orphaned data blocks (materials, images, textures, etc.) after clearing",
        default=False,
    )

    @classmethod
    def poll(cls, context):
        return context.edit_object is not None

    def invoke(self, context, event):
        obj = context.edit_object
        has_const = any(slot.material and slot.material.get("ctr_block_type") is not None for slot in obj.material_slots)
        if has_const:
            return context.window_manager.invoke_props_dialog(self, width=350)
        else:
            self.report({'WARNING'}, "No constant materials found.")
            return {'CANCELLED'}

    def draw(self, context):
        layout = self.layout
        obj = context.edit_object
        const_count = sum(1 for slot in obj.material_slots if slot.material and slot.material.get("ctr_block_type") is not None)
        layout.label(text=f"This object has {const_count} constant materials.")
        layout.prop(self, "purge_unused")
        if self.purge_unused:
            box = layout.box()
            box.label(text="This may take a few seconds on large files.", icon='INFO')

        layout.separator()

        col = layout.column(align=True)
        col.prop(self, "clear_mode", expand=True)

    def execute(self, context):
        obj = context.edit_object
        original_mode = context.mode

        if original_mode == 'EDIT_MESH':
            bpy.ops.object.mode_set(mode='OBJECT')

        try:
            def process_material(mat, obj, fallback_cache, fallback_duplicate=True):
                """Restore original material for a single constant material."""
                # mat is a Material object
                mat_name = mat.name
                face_indices = get_faces_by_material_name(obj, mat_name)
                if not face_indices:
                    return False, "No faces found"

                original_mat_name = mat.get("ctr_original_material", "")
                original_mat = bpy.data.materials.get(original_mat_name) if original_mat_name else None

                if original_mat:
                    if original_mat_name not in obj.data.materials:
                        obj.data.materials.append(original_mat)
                    orig_idx = obj.data.materials.find(original_mat_name)
                    for idx in face_indices:
                        if idx < len(obj.data.polygons):
                            obj.data.polygons[idx].material_index = orig_idx
                    # Remove the constant if it has no users left
                    # But only if it's not used by any other object
                    if mat.users <= 1:
                        bpy.data.materials.remove(mat)
                    return True, "Restored original"
                else:
                    if fallback_duplicate:
                        base_name = mat_name.rsplit('_ID', 1)[0] if '_ID' in mat_name else mat_name
                        if base_name not in fallback_cache:
                            new_mat = mat.copy()
                            new_mat.pop("ctr_block_type", None)
                            new_mat.pop("ctr_block_id", None)
                            new_mat.pop("ctr_original_material", None)
                            new_mat.pop("ctr_is_navigation_point", None)
                            new_mat.name = base_name
                            if new_mat.name not in obj.data.materials:
                                obj.data.materials.append(new_mat)
                            fallback_cache[base_name] = (new_mat.name, obj.data.materials.find(new_mat.name))
                        fb_name, fb_idx = fallback_cache[base_name]
                        for idx in face_indices:
                            if idx < len(obj.data.polygons):
                                obj.data.polygons[idx].material_index = fb_idx
                        if mat.users <= 1:
                            bpy.data.materials.remove(mat)
                        return True, "Fallback created"
                    return False, "No fallback"

            # Determine which materials to clear
            mats_to_clear = []

            if self.clear_mode == 'ALL':
                for slot in obj.material_slots:
                    if slot.material and slot.material.get("ctr_block_type") is not None:
                        mats_to_clear.append(slot.material)

            elif self.clear_mode == 'INVALID_ONLY':
                bm = bmesh.new()
                bm.from_mesh(obj.data)
                bm.faces.ensure_lookup_table()
                for slot in obj.material_slots:
                    mat = slot.material
                    if mat and mat.get("ctr_block_type") is not None:
                        face_indices = get_faces_by_material_name(obj, mat.name)
                        if len(face_indices) != 4:
                            mats_to_clear.append(mat)
                        else:
                            bm_faces = [bm.faces[i] for i in face_indices if i < len(bm.faces)]
                            if len(bm_faces) == 4:
                                center, _ = detect_block_from_selection(bm_faces)
                                if center is None:
                                    mats_to_clear.append(mat)
                bm.free()

            else:  # SELECTED
                checked_names = set()
                if "multi_selected_items" in obj:
                    checked_names = set(dict(obj["multi_selected_items"]).keys())

                selected_polys = [p for p in obj.data.polygons if p.select]
                selected_mats = set()
                for poly in selected_polys:
                    mat_idx = poly.material_index
                    if mat_idx < len(obj.material_slots):
                        mat = obj.material_slots[mat_idx].material
                        if mat and mat.get("ctr_block_type") is not None:
                            selected_mats.add(mat)

                for name in checked_names:
                    mat = bpy.data.materials.get(name)
                    if mat and mat.get("ctr_block_type") is not None:
                        selected_mats.add(mat)

                mats_to_clear = list(selected_mats)

            if not mats_to_clear:
                self.report({'WARNING'}, "No materials to clear.")
                return {'CANCELLED'}

            fallback_cache = {}
            cleared = 0
            restored = 0
            failed = []

            for mat in mats_to_clear:
                # mat is a Material object; ensure it still exists
                if mat is None or mat.name not in bpy.data.materials:
                    continue
                success, msg = process_material(mat, obj, fallback_cache, fallback_duplicate=True)
                if success:
                    if "Restored" in msg:
                        restored += 1
                    else:
                        cleared += 1
                else:
                    failed.append(mat.name)

            try:
                bpy.ops.object.material_slot_remove_unused()
            except Exception:
                pass

            if failed:
                self.report({'WARNING'}, f"Failed to clear: {', '.join(failed)}")
            else:
                msg = f"Cleared {cleared+restored} constants (restored {restored})"
                self.report({'INFO'}, msg)
            if self.purge_unused:
                try:
                    bpy.ops.outliner.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)
                    self.report({'INFO'}, "Purged unused data blocks.")
                except Exception as e:
                    self.report({'WARNING'}, f"Purge failed: {str(e)}")

        except Exception as e:
            self.report({'ERROR'}, f"Error: {str(e)}")
            import traceback
            traceback.print_exc()
            return {'CANCELLED'}
        finally:
            if original_mode == 'EDIT_MESH':
                bpy.ops.object.mode_set(mode='EDIT')

        return {'FINISHED'}


classes = [
    LIST_OT_ClearConstantMaterial,
]