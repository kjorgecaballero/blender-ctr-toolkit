"""
Custom block names.

The name lives in the 4 faces of the block (attribute "ctr_block_name", see block_marks),
so materials are free and it survives edits like the rest of the marks. It becomes the
object name in the exported OBJ, which is how the editor identifies a quadblock.

The list also shows the navigation points, with or without name. It draws the snapshot in
obj["ctr_block_names"]: {label: {type, id, material, origin, named}}.
"""

import json
import random
import re
import string

import bmesh
import bpy

from .block_cache import get_block_label, store_block_cache, store_name_cache
from .block_marks import (
    BLOCK_CENTER_ATTR,
    BLOCK_ID_ATTR,
    BLOCK_ORIGIN_ATTR,
    build_block,
    ensure_mark_layers,
    ensure_name_layer,
    forget_layout,
    get_cached_seeds,
    get_legacy_seeds,
    get_name_layer,
    has_mark_layers,
    read_intact_blocks,
    resolve_blocks,
    store_marks_on_mesh,
    store_next_id,
    write_marks,
    get_next_id,
)
from .constant_material_utils import get_base_material, is_constant_material
from .qb_tb_navigation_utils import detect_selected_block

MAX_NAME_BYTES = 59     # Blender allows 63, leaves room for a "_001" suffix
GROUPS_PROP = "constant_material_groups"


def clean_block_name(name):
    """The editor cuts names at whitespace, so it is replaced with underscores."""
    name = re.sub(r'\s+', '_', name.strip())
    return name.encode()[:MAX_NAME_BYTES].decode(errors='ignore')


def get_name_error(name):
    """Return why a (clean) name can't be used for a block, or ''."""
    from .block_extractor import PROCESSED_COLLECTION

    if re.search(r'_(QB|TB)_\d+$', name):
        return f"'{name}' looks like an automatic name"
    obj = bpy.data.objects.get(name)
    processed = bpy.data.collections.get(PROCESSED_COLLECTION)
    if obj is not None and not (processed and name in processed.objects):
        return f"'{name}' is the name of an object in this file"
    return ""


def make_unique_name(name, taken):
    candidate = name
    counter = 1
    while candidate in taken:
        candidate = f"{name}_{counter:03d}"
        counter += 1
    return candidate


def make_random_name(taken):
    while True:
        name = "block_" + "".join(random.choices(string.ascii_lowercase + string.digits, k=4))
        if name not in taken and not get_name_error(name):
            return name


def get_selected_blocks(bm):
    """Marked blocks with a selected face, or whose center vertex is selected."""
    return sorted(
        (b for b in read_intact_blocks(bm) if b.center.select or any(f.select for f in b.faces)),
        key=lambda b: b.id)


def get_selected_names(bm):
    """Labels of the selected blocks that appear in the list."""
    return sorted({get_block_label(b) for b in get_selected_blocks(bm) if b.name or b.origin})


def select_named_faces(bm, names, state=True):
    """
    Select the 4 faces of each named block. Reads the mesh, never cached indices.

    Until the next Navigate, new geometry can carry a copied name (e.g. the sides of an
    extrusion), so only the block itself is selected. If it is broken, its remaining faces are.
    """
    layer = get_name_layer(bm)
    bm.faces.index_update()
    faces_by_name = {}
    # Same rule as Navigate: among copies, the name belongs to the one with the lowest face
    for block in sorted(read_intact_blocks(bm), key=lambda b: min(f.index for f in b.faces)):
        faces_by_name.setdefault(get_block_label(block), block.faces)

    faces = []
    for name in names:
        if name in faces_by_name:
            faces += faces_by_name[name]
        elif layer is not None:
            faces += [f for f in bm.faces if f[layer] == name.encode()]
    for face in faces:
        face.select_set(state)
    return len(faces)


def get_blocks_to_assign(obj, bm):
    """
    Blocks the user is pointing at, known or not: a new one only has to be valid geometry.
    Requires valid indices. Returns (blocks, known, error). New blocks have no id until
    write_marks() receives them with the known ones.
    """
    known = read_intact_blocks(bm)
    if not known and not has_mark_layers(bm):
        # File navigated before marks existed
        known = [build_block(*seed) for seed in get_cached_seeds(obj, bm)]
    touched = [b for b in known if b.center.select or any(f.select for f in b.faces)]

    center, block_type = detect_selected_block(bm)
    if center is None:
        error = "" if touched else ("The selection is not a valid block. Select the 4 faces of a quadblock or "
                                    "triblock, a quadblock center vertex, or a triblock center face.")
        return touched, known, error

    block = build_block(center, block_type)
    faces = set(block.faces)
    for other in known:
        if faces == set(other.faces):
            return [other], known, ""
    if not any(faces.intersection(other.faces) for other in known):
        return [block], known, ""
    if touched and sum(f.select for f in bm.faces) == 1:
        return touched, known, ""       # one face is enough to point at a known block
    return [], known, ("The selected block is valid, but it overlaps other blocks of the current layout. "
                       "Click Navigate to lay out the mesh again from it.")


def set_origins(obj, bm, blocks, state):
    """Mark or unmark navigation points. Blocks come from read_intact_blocks(bm)."""
    layer = bm.faces.layers.int.get(BLOCK_ORIGIN_ATTR)
    for block in blocks:
        block.origin = state
        for face in block.faces:
            face[layer] = int(state)
    if not state:
        _forget_lone_blocks(bm, blocks)
    store_name_cache(obj, read_intact_blocks(bm))


def _forget_lone_blocks(bm, blocks):
    """
    Forget the blocks that were assigned but never navigated, once they have no name and are
    not navigation points. Otherwise the next Navigate would still start from them.
    """
    id_layer = bm.faces.layers.int.get(BLOCK_ID_ATTR)
    center_layer = bm.loops.layers.int.get(BLOCK_CENTER_ATTR)
    for block in blocks:
        if block.name or block.origin:
            continue
        around = {f for face in block.faces for v in face.verts for f in v.link_faces} - set(block.faces)
        if around and not any(f[id_layer] for f in around):
            for face in block.faces:
                face[id_layer] = 0
                for loop in face.loops:
                    loop[center_layer] = 0


def clear_blocks(obj, bm, labels=None):
    """
    Remove the name and the navigation point of the blocks with the given list labels (all of
    them by default). Without its point, the piece is laid out again from the other points it
    has, or forgotten if there are none. Requires valid indices.
    Returns (list items removed, True if the layout changed).
    """
    id_layer = bm.faces.layers.int.get(BLOCK_ID_ATTR)
    origin_layer = bm.faces.layers.int.get(BLOCK_ORIGIN_ATTR)
    name_layer = get_name_layer(bm)

    # By face and not by block, so broken blocks are cleared too
    removed = set()
    cleared = set()
    unmarked = []
    for face in bm.faces:
        name = face[name_layer] if name_layer is not None else b""
        origin = origin_layer is not None and face[origin_layer]
        if not name and not origin:
            continue
        kind = "QB" if len(face.verts) == 4 else "TB"
        label = name.decode() or f"{kind} #{face[id_layer]}"
        if labels is not None and label not in labels:
            continue
        removed.add(label)
        cleared.add(face)
        if name:
            face[name_layer] = b""
        if origin:
            face[origin_layer] = 0
            unmarked.append(face)

    blocks = read_intact_blocks(bm)
    _forget_lone_blocks(bm, [b for b in blocks if b.faces[0] in cleared])
    forgotten = forget_layout(bm, bm.faces if labels is None else unmarked)
    if forgotten:
        resolution = resolve_blocks(bm)
        store_next_id(obj.data, write_marks(bm, resolution.blocks, get_next_id(obj.data)))
        store_block_cache(obj, resolution)
    else:
        store_name_cache(obj, read_intact_blocks(bm))
    return len(removed), bool(forgotten)


def set_block_names(obj, bm, names):
    """
    Args:
        names: {block: new name, '' to remove it}. Blocks come from read_intact_blocks(bm),
            called after ensure_name_layer(bm).
    """
    layer = get_name_layer(bm)
    changed = {name.encode() for name in names.values() if name}
    for face in bm.faces:
        if face[layer] in changed:      # leftovers of a broken block with that name
            face[layer] = b""
    for block, name in names.items():
        block.name = name
        for face in block.faces:
            face[layer] = name.encode()
    store_name_cache(obj, read_intact_blocks(bm))


# LIST DATA


def get_cached_names(obj):
    try:
        return json.loads(obj.get("ctr_block_names", "{}"))
    except (TypeError, ValueError):
        return {}


def refresh_name_cache(scene, obj, bm):
    """Update the list if it doesn't match the mesh. Returns True if it changed."""
    name_layer = get_name_layer(bm)
    origin_layer = bm.faces.layers.int.get(BLOCK_ORIGIN_ATTR)
    id_layer = bm.faces.layers.int.get(BLOCK_ID_ATTR)
    cached = get_cached_names(obj)
    if id_layer is None:
        if cached:
            store_name_cache(obj, [])
        return bool(cached)

    # Finding the blocks is slow in big meshes, so compare the faces first
    stored = set()
    for face in bm.faces:
        name = face[name_layer] if name_layer is not None else b""
        origin = bool(face[origin_layer]) if origin_layer is not None else False
        if name or origin:
            stored.add((name.decode(), face[id_layer], origin))
    if stored == {(label if info["named"] else "", info["id"], info["origin"]) for label, info in cached.items()}:
        return False

    store_name_cache(obj, read_intact_blocks(bm))
    labels = {info["id"]: label for label, info in get_cached_names(obj).items()}
    rename_list_references(scene, obj, {
        label: labels[info["id"]] for label, info in cached.items()
        if labels.get(info["id"], label) != label})
    return True


def rename_list_references(scene, obj, renamed):
    """Update the list groups and checks after renaming. renamed: {old: new, '' if removed}"""
    if GROUPS_PROP in scene:
        try:
            groups = json.loads(scene[GROUPS_PROP])
        except ValueError:
            groups = {}
        for group, items in groups.items():
            updated = [renamed.get(item, item) for item in items]
            groups[group] = [item for item in dict.fromkeys(updated) if item]
        scene[GROUPS_PROP] = json.dumps(groups)

    checked = dict(obj.get("multi_selected_items", {}))
    if any(name in checked for name in renamed):
        names = [renamed.get(name, name) for name in checked]
        obj["multi_selected_items"] = {name: True for name in names if name}


# CONVERSION OF CONSTANT MATERIALS


def convert_constant_materials(obj):
    """
    Turn the constant materials of an object into block names ("grass_IDstart" becomes the
    name "start" with the material "grass"). Requires object mode.

    Returns (renamed, materials): {old material name: block name} and how many were replaced.
    """
    mesh = obj.data
    for slot in obj.material_slots:
        if slot.link == 'OBJECT' and is_constant_material(slot.material):
            material = slot.material
            slot.link = 'DATA'
            slot.material = material

    constants = {i: slot.material for i, slot in enumerate(obj.material_slots)
                 if is_constant_material(slot.material)}
    if not constants:
        return {}, 0

    renamed = {}
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        ensure_mark_layers(bm)
        layer = ensure_name_layer(bm)
        bm.verts.ensure_lookup_table()
        bm.faces.ensure_lookup_table()

        # Navigation points are used one last time, the marks replace them
        resolution = resolve_blocks(bm, legacy_seeds=get_legacy_seeds(obj, bm))
        store_next_id(mesh, write_marks(bm, resolution.blocks, get_next_id(mesh)))

        bases = {}
        ids = {}
        for index, material in constants.items():
            bases[index], constant_id = get_base_material(material)
            ids[index] = clean_block_name(constant_id)

        taken = {b.name for b in resolution.blocks if b.name}
        for block in sorted(resolution.blocks, key=lambda b: b.id):
            index = next((f.material_index for f in block.faces if ids.get(f.material_index)), None)
            if index is None:
                continue
            if not block.name:
                block.name = make_unique_name(ids[index], taken)
                taken.add(block.name)
                for face in block.faces:
                    face[layer] = block.name.encode()
            renamed.setdefault(constants[index].name, block.name)

        # Incomplete blocks remember the name, they recover it when repaired
        for face in resolution.unassigned_faces:
            name = ids.get(face.material_index)
            if name and name not in taken and not face[layer]:
                face[layer] = name.encode()

        targets = {}
        for index, base in bases.items():
            target = mesh.materials.find(base.name)
            if target == -1:
                mesh.materials.append(base)
                target = len(mesh.materials) - 1
            targets[index] = target
        for face in bm.faces:
            face.material_index = targets.get(face.material_index, face.material_index)

        store_marks_on_mesh(mesh, bm)
        mesh.polygons.foreach_set("material_index", [f.material_index for f in bm.faces])
        store_block_cache(obj, resolution)
    finally:
        bm.free()

    for index in sorted(constants, reverse=True):
        mesh.materials.pop(index=index)
    mesh.update()
    for material in set(constants.values()):
        if material.users == 0:
            bpy.data.materials.remove(material)
    return renamed, len(constants)
