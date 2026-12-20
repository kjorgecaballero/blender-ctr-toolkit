"""
Material utilities.
"""

import bpy


def rename_base_material_family(obj, old_base_name, new_base_name):
    """
    Rename a base material and all its constant materials.
    Works entirely by renaming materials and updating their properties.
    """
    if not obj or obj.type != 'MESH':
        return False, "Object is not a valid mesh", 0
    if old_base_name == new_base_name:
        return True, "No change needed", 0

    base_mat = bpy.data.materials.get(old_base_name)
    if not base_mat:
        return False, f"Base material '{old_base_name}' not found", 0

    if new_base_name in bpy.data.materials and new_base_name != old_base_name:
        return False, f"Name '{new_base_name}' already exists.", 0

    # Collect constants that reference this base
    const_mats = []
    for mat in bpy.data.materials:
        if mat.get("ctr_original_material") == old_base_name:
            const_mats.append(mat)

    # Check ID conflicts on the same object
    for mat in const_mats:
        if "_ID" in mat.name:
            suffix = mat.name.split('_ID', 1)[1]
            for other_slot in obj.material_slots:
                other = other_slot.material
                if other and other != mat and "_ID" in other.name:
                    other_id = other.name.split('_ID', 1)[1]
                    if other_id == suffix:
                        return False, f"ID '{suffix}' is used by another constant on this object."

    # Rename base
    base_mat.name = new_base_name

    # Rename constants
    updated = 0
    for mat in const_mats:
        if "_ID" in mat.name:
            suffix = mat.name.split('_ID', 1)[1]
            desired = f"{new_base_name}_ID{suffix}"
            if desired in bpy.data.materials and desired != mat.name:
                return False, f"Constant name '{desired}' already exists."
            mat.name = desired
            updated += 1
            # Ensure the block_id property is updated to match the new suffix
            mat["ctr_block_id"] = suffix
        else:
            desired = new_base_name
            if desired in bpy.data.materials and desired != mat.name:
                return False, f"Name '{desired}' already exists."
            mat.name = desired
            updated += 1
        # Update its original_material reference
        mat["ctr_original_material"] = new_base_name

    return True, f"Renamed base '{old_base_name}' -> '{new_base_name}' and updated {updated} constant(s)", updated
