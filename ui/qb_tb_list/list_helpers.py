"""
Helper Functions for Quadblock/Triblock List
Utility functions used by the block list UI
"""

import bpy

from ...utils.qb_tb_navigator.block_names import get_cached_names


def get_material_image_icon(material_name):
    """Get the actual image icon from a material's texture if it exists (Blender 3.3+ compatible)."""
    if not material_name or material_name not in bpy.data.materials:
        return 'MATERIAL_DATA'

    material = bpy.data.materials[material_name]

    # Only use node trees (texture slots are deprecated and removed in Blender 3.0+)
    if material.use_nodes and material.node_tree:
        for node in material.node_tree.nodes:
            if node.type == 'TEX_IMAGE' and node.image:
                image = node.image
                # Ensure preview is generated
                if not hasattr(image, 'preview') or not image.preview:
                    image.preview_ensure()
                if image.preview:
                    return image.preview.icon_id

    # Fallback to generic material icon
    return 'MATERIAL_DATA'


def get_block_material_name(obj, block_type, block_id):
    """Get the actual material name for a quadblock or triblock"""
    material_name = ""

    try:
        if block_type == "quadblock" and "quadblock_faces_map" in obj:
            if str(block_id) in obj["quadblock_faces_map"]:
                face_indices = obj["quadblock_faces_map"][str(block_id)]
                if face_indices and len(face_indices) > 0:
                    first_face_idx = face_indices[0]
                    if first_face_idx < len(obj.data.polygons):
                        face = obj.data.polygons[first_face_idx]
                        mat_index = face.material_index
                        if 0 <= mat_index < len(obj.material_slots):
                            material = obj.material_slots[mat_index].material
                            if material:
                                material_name = material.name

        elif block_type == "triblock" and "triblock_faces_map" in obj:
            if str(block_id) in obj["triblock_faces_map"]:
                face_indices = obj["triblock_faces_map"][str(block_id)]
                if face_indices and len(face_indices) > 0:
                    first_face_idx = face_indices[0]
                    if first_face_idx < len(obj.data.polygons):
                        face = obj.data.polygons[first_face_idx]
                        mat_index = face.material_index
                        if 0 <= mat_index < len(obj.material_slots):
                            material = obj.material_slots[mat_index].material
                            if material:
                                material_name = material.name
    except Exception:
        pass

    return material_name


def get_list_sort_key(item, scene):
    """
    Return a sort key for consistent list ordering across the addon.
    Ensures scroll-to-item functions find the correct index.
    """
    reverse_type = (scene.list_sort_type_direction == 'DESC')
    type_order = 0 if item['block_type'] == 'quadblock' else 1
    if reverse_type:
        type_order = 1 - type_order

    # Sort by type, name, then ID
    return (type_order, item['name'].lower(), item['block_id'])


def has_constant_materials(obj):
    return any(slot.material and slot.material.get("ctr_block_type") is not None for slot in obj.material_slots)


def get_named_items(obj, scene):
    """Items of the Constants list: named blocks, navigation points, and old constant materials."""
    items = []
    for name, info in get_cached_names(obj).items():
        items.append({
            'type': 'block_name',
            'name': name,
            'block_type': info["type"],
            'block_id': info["id"],
            'material': info["material"],
            'is_nav_point': info["origin"],
        })
    for slot in obj.material_slots:
        mat = slot.material
        if mat and mat.get("ctr_block_type") is not None:
            items.append({
                'type': 'constant_material',
                'name': mat.name,
                'block_type': mat["ctr_block_type"],
                'block_id': mat.get("ctr_block_id", 0),
                'material': mat.get("ctr_original_material", ""),
                'is_nav_point': mat.get("ctr_is_navigation_point", False),
            })
    shown = {'quadblock': scene.list_filter_cm_qb, 'triblock': scene.list_filter_cm_tb}
    return [item for item in items if shown.get(item['block_type'])]
