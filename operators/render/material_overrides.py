import bpy
from bpy.types import Operator
from ...utils.render import PS1MaterialFactory


def _apply_to_active_material(operator, context, change, message):
    """Change the active material, refreshing it if CTR Render is on."""
    obj = context.active_object
    material = obj.active_material if obj else None
    if not material:
        operator.report({'ERROR'}, "No active material found")
        return {'CANCELLED'}

    change(material)
    if context.scene.ps1_render_active and material.ps1_blend_mode != 'NONE':
        try:
            PS1MaterialFactory.get_material_setup(material, material.ps1_blend_mode).apply_setup()
        except Exception as e:
            operator.report({'WARNING'}, f"Material '{material.name}': {e}")
            return {'FINISHED'}
    operator.report({'INFO'}, f"{message} for '{material.name}'")
    return {'FINISHED'}


class ResetMaterialOverrides(Operator):
    bl_idname = "psx.reset_material_overrides"
    bl_label = "Default"
    bl_description = "Reset blend method override to automatic (Auto) for the active material"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        def change(material):
            material.ps1_blend_method_override = 'AUTO'

        return _apply_to_active_material(self, context, change, "Reset blend method")


class ResetOverlapDefault(Operator):
    bl_idname = "psx.reset_overlap_default"
    bl_label = "Default"
    bl_description = "Reset transparency overlap to automatic mode for the active material"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        def change(material):
            material.ps1_transparency_overlap_mode = 'DEFAULT'

        return _apply_to_active_material(self, context, change, "Reset overlap")


class ToggleOverlap(Operator):
    bl_idname = "psx.toggle_overlap"
    bl_label = "Overlap"
    bl_description = "Manually enable/disable transparency overlap for the active material"
    bl_options = {'REGISTER', 'UNDO'}

    value: bpy.props.BoolProperty(name="Overlap", default=False)

    def execute(self, context):
        def change(material):
            material.ps1_transparency_overlap_mode = 'MANUAL'
            material.ps1_transparency_overlap_manual = self.value

        return _apply_to_active_material(self, context, change, f"Overlap set to {self.value}")


classes = [
    ResetMaterialOverrides,
    ResetOverlapDefault,
    ToggleOverlap,
]


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)