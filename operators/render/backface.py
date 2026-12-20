import bpy
import bmesh
from bpy.types import Operator
from bpy.props import BoolProperty


class SetBackfaceVisibility(Operator):
    """Set backface visibility on materials."""
    bl_idname = "psx.set_backface"
    bl_label = "Set Backface Visibility"
    bl_description = "Show or hide backfaces on selected materials"
    bl_options = {'REGISTER', 'UNDO'}

    show: BoolProperty(
        name="Show Backfaces",
        default=True,
        description="When True, show backfaces; when False, hide them"
    )

    def execute(self, context):
        processed_materials = set()

        if context.mode == 'EDIT_MESH' and context.tool_settings.mesh_select_mode[2]:
            has_selected = False
            for edit_obj in context.objects_in_mode:
                if edit_obj.type != 'MESH':
                    continue
                bm = bmesh.from_edit_mesh(edit_obj.data)
                selected_faces = [f for f in bm.faces if f.select]
                if selected_faces:
                    has_selected = True
                    material_indices = set(f.material_index for f in selected_faces)
                    for idx in material_indices:
                        if idx < len(edit_obj.material_slots):
                            mat = edit_obj.material_slots[idx].material
                            if mat:
                                processed_materials.add(mat)
            if not has_selected:
                self.report({'INFO'}, "No faces selected in edit mode")
                return {'CANCELLED'}
        else:
            for sel_obj in context.selected_objects:
                if sel_obj.type != 'MESH':
                    continue
                for slot in sel_obj.material_slots:
                    if slot.material:
                        processed_materials.add(slot.material)

        for mat in processed_materials:
            mat.ps1_show_backface = self.show
            mat.use_backface_culling = not self.show

        context.view_layer.update()
        count = len(processed_materials)
        self.report({'INFO'}, f"Backfaces {'visible' if self.show else 'hidden'} on {count} material(s)")
        return {'FINISHED'}


classes = [SetBackfaceVisibility]


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)