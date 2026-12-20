"""
Index cache used by the list, selection and vertex group tools.

It is a snapshot of the last detection and goes stale when the mesh is edited. The
persistent data is in block_marks; export never reads this cache.
"""

import json

from .block_marks import QUADBLOCK, TRIBLOCK
from .qb_tb_navigation_utils import (
    assign_groups_with_vertex_separation_quads,
    assign_groups_with_vertex_separation_tris,
)

# Written by previous versions, now deduced from the rest
OLD_KEYS = ("quadblock_groups", "triblock_groups", "face_to_quadblock", "face_to_triblock")


def store_block_cache(obj, resolution):
    """Write a BlockResolution to the object. Returns (quad_counts, tri_counts) per group."""
    quads = [b for b in resolution.blocks if b.type == QUADBLOCK]
    tris = [b for b in resolution.blocks if b.type == TRIBLOCK]

    _, quad_members = assign_groups_with_vertex_separation_quads([b.center for b in quads])
    _, tri_members = assign_groups_with_vertex_separation_tris([b.center for b in tris])

    obj["quadblock_centers"] = [b.center.index for b in quads]
    obj["triblock_faces"] = [b.center.index for b in tris]
    obj["used_face_indices"] = [f.index for b in resolution.blocks for f in b.faces]
    obj["block_type"] = "COMBINED"

    obj["quad_group_members"] = {str(g): [c.index for c in m] for g, m in quad_members.items()}
    obj["tri_group_members"] = {str(g): [c.index for c in m] for g, m in tri_members.items()}

    # One entry per block. Never one per face: Blender gets very slow writing big dictionaries
    obj["quadblock_faces_map"] = {str(b.center.index): [f.index for f in b.faces] for b in quads}
    obj["triblock_faces_map"] = {str(b.center.index): [f.index for f in b.faces] for b in tris}
    for key in OLD_KEYS:
        if key in obj:
            del obj[key]

    store_name_cache(obj, resolution.blocks)

    return (
        {g: len(m) for g, m in quad_members.items()},
        {g: len(m) for g, m in tri_members.items()},
    )


def append_block_cache(obj, known, added):
    """
    Add blocks to the cache without writing it all again. 'added' must not touch the known
    blocks. Returns False, without changes, if the cache doesn't match the known blocks.
    """
    if not has_block_cache(obj):
        return False
    for key, block_type in (("quadblock_centers", QUADBLOCK), ("triblock_faces", TRIBLOCK)):
        if set(obj.get(key, ())) != {b.center.index for b in known if b.type == block_type}:
            return False
    if set(obj.get("used_face_indices", ())) != {f.index for b in known for f in b.faces}:
        return False

    for block_type, centers_key, members_key, map_key, assign_groups in (
        (QUADBLOCK, "quadblock_centers", "quad_group_members", "quadblock_faces_map",
         assign_groups_with_vertex_separation_quads),
        (TRIBLOCK, "triblock_faces", "tri_group_members", "triblock_faces_map",
         assign_groups_with_vertex_separation_tris),
    ):
        blocks = [b for b in added if b.type == block_type]
        if not blocks:
            continue
        obj[centers_key] = [*obj[centers_key], *(b.center.index for b in blocks)]
        for block in blocks:
            obj[map_key][str(block.center.index)] = [f.index for f in block.faces]
        if members_key not in obj:
            obj[members_key] = {}
        for group, members in assign_groups([b.center for b in blocks])[1].items():
            obj[members_key][str(group)] = [*obj[members_key].get(str(group), ()), *(m.index for m in members)]
    obj["used_face_indices"] = [*obj["used_face_indices"], *(f.index for b in added for f in b.faces)]

    store_name_cache(obj, known + added)
    return True


def has_block_cache(obj):
    return "quadblock_faces_map" in obj and "triblock_faces_map" in obj


def get_face_owners(obj):
    """Return ({face index: quadblock center index}, {face index: triblock center index})."""
    return tuple(
        {face: int(center) for center, faces in obj.get(key, {}).items() for face in faces}
        for key in ("quadblock_faces_map", "triblock_faces_map"))


def get_block_label(block):
    """Text that identifies a block in the list. Numbers are persistent, so it is too."""
    if block.name:
        return block.name
    return f"{'QB' if block.type == QUADBLOCK else 'TB'} #{block.id}"


def store_name_cache(obj, blocks):
    """Snapshot of the named blocks and navigation points for drawing the list (see block_names)."""
    slots = [slot.material.name if slot.material else "" for slot in obj.material_slots]
    items = {}
    for block in sorted(blocks, key=lambda b: min(f.index for f in b.faces), reverse=True):
        if block.name or block.origin:
            index = block.faces[0].material_index
            items[get_block_label(block)] = {
                "type": block.type.lower(),
                "id": block.id,
                "material": slots[index] if index < len(slots) else "",
                "origin": block.origin,
                "named": bool(block.name),
            }
    obj["ctr_block_names"] = json.dumps(items)
