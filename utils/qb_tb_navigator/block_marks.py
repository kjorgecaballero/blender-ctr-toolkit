"""
Persistent block marks.

Every detected block is stored on the mesh itself, in these attributes:

    ctr_block_id      (face)    persistent block number, 0 = never part of a block
    ctr_block_center  (corner)  1 on the corners that touch the block center
    ctr_block_origin  (face)    1 if the block is a navigation point, chosen by the user
    ctr_block_name    (face)    custom name, only if the user named a block

They behave like material_index (Blender carries them through delete, duplicate,
separate, join, mirror, undo and save), but leave the materials free. Nothing is
stored by vertex/face index, so reindexing the mesh cannot invalidate them.

Navigation only starts from blocks the user chose (origins) or from blocks already found
from them. It never guesses: pieces without an origin are left alone and reported.

Center corners:
    quadblock: in each of the 4 faces, the corner on the center vertex
    triblock:  the 3 corners of the center face, none on the outer faces
"""

from collections import Counter, deque

import bmesh

from .qb_tb_navigation_utils import (
    find_adjacent_quadblock_centers,
    find_adjacent_triangular_faces,
    find_quadblocks_from_triblock_vertices,
    find_triangular_faces_through_vertices,
    find_triblocks_from_quadblock_edges,
    is_quadblock_center,
    is_triangle_face,
    is_valid_triblock,
)

BLOCK_ID_ATTR = "ctr_block_id"
BLOCK_CENTER_ATTR = "ctr_block_center"
BLOCK_ORIGIN_ATTR = "ctr_block_origin"
BLOCK_NAME_ATTR = "ctr_block_name"
NEXT_ID_PROP = "ctr_next_block_id"      # on the mesh, so numbers of deleted blocks are not reused

QUADBLOCK = 'QUADBLOCK'
TRIBLOCK = 'TRIBLOCK'


class Block:
    """A quadblock (center is a BMVert) or a triblock (center is a BMFace)."""
    __slots__ = ("type", "center", "faces", "id", "name", "copy_of", "origin")

    def __init__(self, block_type, center, faces, block_id=0):
        self.type = block_type
        self.center = center
        self.faces = faces
        self.id = block_id
        self.name = ""      # custom name
        self.origin = False # navigation point
        self.copy_of = 0    # id of the block this one was duplicated from


class BlockResolution:
    """Result of resolve_blocks()."""

    def __init__(self):
        self.blocks = []
        self.unassigned_faces = []
        self.loose_pieces = 0       # separate pieces where navigation never started
        self.loose_faces = 0
        self.replaced = 0           # known blocks that changed because of a new navigation point
        self.dropped_origins = 0    # navigation points that overlapped the selected block


class MarkReport:
    """Result of write_marks()."""

    def __init__(self, next_id):
        self.next_id = next_id
        self.duplicated_names = []  # several blocks had the name, only one keeps it
        self.lost_names = []        # the layout changed and no block has the name now


def build_block(center, block_type):
    """Return a Block if the center is valid in the current topology, else None."""
    if block_type == QUADBLOCK:
        if not is_quadblock_center(center):
            return None
        return Block(QUADBLOCK, center, list(center.link_faces))

    if not is_triangle_face(center):
        return None
    adjacent = find_adjacent_triangular_faces(center)
    if not is_valid_triblock(center, adjacent):
        return None
    return Block(TRIBLOCK, center, [center] + adjacent)


# READ / WRITE


def has_marks(mesh):
    """Check if a mesh datablock already stores block marks."""
    return BLOCK_ID_ATTR in mesh.attributes and BLOCK_CENTER_ATTR in mesh.attributes


def ensure_mark_layers(bm):
    """Create the mark layers. Call it before keeping references to mesh elements."""
    for layers, name in ((bm.faces.layers.int, BLOCK_ID_ATTR),
                         (bm.faces.layers.int, BLOCK_ORIGIN_ATTR),
                         (bm.loops.layers.int, BLOCK_CENTER_ATTR)):
        if layers.get(name) is None:
            layers.new(name)


def get_name_layer(bm):
    return bm.faces.layers.string.get(BLOCK_NAME_ATTR)


def ensure_name_layer(bm):
    """Like ensure_mark_layers, for the names. Returns the layer."""
    return get_name_layer(bm) or bm.faces.layers.string.new(BLOCK_NAME_ATTR)


def _most_voted(block, layer):
    """Value shared by at least 3 of the 4 faces (one may have been replaced), or None."""
    votes = Counter(f[layer] for f in block.faces if f[layer])
    if votes:
        value, count = votes.most_common(1)[0]
        if count >= 3:
            return value
    return None


def get_next_id(mesh):
    return mesh.get(NEXT_ID_PROP, 1)


def store_next_id(mesh, report):
    mesh[NEXT_ID_PROP] = report.next_id


def read_intact_blocks(bm):
    """Return the marked blocks that are still complete and valid."""
    id_layer = bm.faces.layers.int.get(BLOCK_ID_ATTR)
    center_layer = bm.loops.layers.int.get(BLOCK_CENTER_ATTR)
    origin_layer = bm.faces.layers.int.get(BLOCK_ORIGIN_ATTR)
    name_layer = get_name_layer(bm)
    if id_layer is None or center_layer is None:
        return []

    blocks = []
    claimed = set()

    def accept(block):
        if block is None or claimed.intersection(block.faces):
            return
        ids = {face[id_layer] for face in block.faces}
        if len(ids) != 1 or 0 in ids:
            return
        block.id = ids.pop()
        if origin_layer is not None:
            block.origin = all(face[origin_layer] for face in block.faces)
        if name_layer is not None:
            block.name = (_most_voted(block, name_layer) or b"").decode()
        claimed.update(block.faces)
        blocks.append(block)

    for face in bm.faces:
        if face in claimed or face[id_layer] == 0:
            continue
        flagged = [loop for loop in face.loops if loop[center_layer]]

        if len(face.verts) == 4 and len(flagged) == 1:
            # Subdividing copies the flag to the new corners, so requiring exactly one
            # flag per face discards blocks that were cut into smaller pieces.
            vert = flagged[0].vert
            if all(sum(1 for l in f.loops if l[center_layer]) == 1 for f in vert.link_faces) \
                    and all(l[center_layer] for l in vert.link_loops):
                accept(build_block(vert, QUADBLOCK))

        elif len(face.verts) == 3 and len(flagged) == 3:
            block = build_block(face, TRIBLOCK)
            if block and not any(l[center_layer] for f in block.faces[1:] for l in f.loops):
                accept(block)

    return blocks


def _read_repaired_blocks(bm, claimed):
    """
    Blocks that lost one face and got it back: the other 3 still remember the block and its
    center. The id is left empty, _assign_ids recovers it.
    """
    id_layer = bm.faces.layers.int.get(BLOCK_ID_ATTR)
    center_layer = bm.loops.layers.int.get(BLOCK_CENTER_ATTR)
    origin_layer = bm.faces.layers.int.get(BLOCK_ORIGIN_ATTR)
    blocks = []
    for face in bm.faces:
        if face in claimed or not face[id_layer]:
            continue
        flagged = [loop.vert for loop in face.loops if loop[center_layer]]
        if len(face.verts) == 4 and len(flagged) == 1:
            center = flagged[0]
            block = build_block(center, QUADBLOCK)
            agree = [f for f in center.link_faces if f[id_layer] == face[id_layer]
                     and [l.vert for l in f.loops if l[center_layer]] == [center]]
        elif len(face.verts) == 3 and len(flagged) == 3:
            block = build_block(face, TRIBLOCK)
            agree = [f for f in block.faces if f[id_layer] == face[id_layer]] if block else []
        else:
            continue
        if block is None or len(agree) < 3 or claimed.intersection(block.faces):
            continue
        block.origin = origin_layer is not None and sum(bool(f[origin_layer]) for f in agree) >= 3
        claimed.update(block.faces)
        blocks.append(block)
    return blocks


def _assign_ids(blocks, id_layer, origin_layer, next_id):
    """Give each block a unique id, keeping the existing ones whenever possible."""
    taken = set()
    pending = []

    # Duplicated or joined geometry repeats ids: the first one (lowest face) keeps it
    for block in sorted(blocks, key=_lowest_face):
        if block.id and block.id not in taken:
            taken.add(block.id)
        else:
            block.copy_of = block.id
            block.id = 0
            pending.append(block)

    # A repaired block recovers its id if most of its faces still carry it
    for block in pending:
        candidate = _most_voted(block, id_layer)
        if candidate and candidate not in taken:
            block.id = candidate
            block.copy_of = 0
            # Only with its own id: the sides of an extrusion also carry a copied origin flag
            block.origin = block.origin or bool(_most_voted(block, origin_layer))
            taken.add(candidate)

    for block in pending:
        if not block.id:
            block.id = next_id
            next_id += 1
    return next_id


def _assign_names(bm, blocks, id_layer, name_layer, report):
    """Give each name to one block only. The block that keeps its id goes first."""
    def priority(block):
        return _most_voted(block, id_layer) != block.id, _lowest_face(block)

    taken = set()
    duplicated = set()
    for block in sorted(blocks, key=priority):
        block.name = ""
        name = _most_voted(block, name_layer)
        if name in taken:
            duplicated.add(name)
        elif name:
            taken.add(name)
            block.name = name.decode()

    assigned = {f for b in blocks for f in b.faces}
    before = {f[name_layer] for f in assigned}
    pending = {f[name_layer] for f in bm.faces if f not in assigned}
    report.duplicated_names = sorted(n.decode() for n in duplicated)
    report.lost_names = sorted(n.decode() for n in before - taken - pending - {b""})


def _lowest_face(block):
    return min(f.index for f in block.faces)


def write_marks(bm, blocks, next_id=1):
    """
    Assign ids and names, and store the marks in the bmesh layers (see ensure_mark_layers).

    Faces outside the blocks keep their old marks: they are ignored while the block is
    broken, and let it recover its number and name when repaired.

    Args:
        next_id: first number never used in this mesh (get_next_id)
    """
    id_layer = bm.faces.layers.int.get(BLOCK_ID_ATTR)
    center_layer = bm.loops.layers.int.get(BLOCK_CENTER_ATTR)
    origin_layer = bm.faces.layers.int.get(BLOCK_ORIGIN_ATTR)
    name_layer = get_name_layer(bm)

    highest = max((f[id_layer] for f in bm.faces), default=0)
    report = MarkReport(_assign_ids(blocks, id_layer, origin_layer, max(next_id, highest + 1)))
    if name_layer is not None:
        _assign_names(bm, blocks, id_layer, name_layer, report)

    for block in blocks:
        for face in block.faces:
            face[id_layer] = block.id
            face[origin_layer] = int(block.origin)
            if name_layer is not None:
                face[name_layer] = block.name.encode()
            for loop in face.loops:
                loop[center_layer] = 0
        center_loops = block.center.link_loops if block.type == QUADBLOCK else block.center.loops
        for loop in center_loops:
            loop[center_layer] = 1
    return report


def store_marks_on_mesh(mesh, bm):
    """
    Copy the mark layers from an unedited bmesh copy of 'mesh' back to the mesh.
    The geometry and the rest of the attributes are left as they were.
    """
    id_layer = bm.faces.layers.int.get(BLOCK_ID_ATTR)
    center_layer = bm.loops.layers.int.get(BLOCK_CENTER_ATTR)
    origin_layer = bm.faces.layers.int.get(BLOCK_ORIGIN_ATTR)
    values = (
        (BLOCK_ID_ATTR, 'FACE', [f[id_layer] for f in bm.faces]),
        (BLOCK_ORIGIN_ATTR, 'FACE', [f[origin_layer] for f in bm.faces]),
        (BLOCK_CENTER_ATTR, 'CORNER', [l[center_layer] for f in bm.faces for l in f.loops]),
    )
    for name, domain, data in values:
        attribute = mesh.attributes.get(name)
        if attribute is None:
            attribute = mesh.attributes.new(name=name, type='INT', domain=domain)
        attribute.data.foreach_set("value", data)

    if get_name_layer(bm) is not None:
        _store_names(mesh, [f[get_name_layer(bm)] for f in bm.faces])


def _store_names(mesh, names):
    """
    Only bmesh handles text attributes correctly in every version: up to Blender 4.0,
    mesh.attributes ignores the text length (it reads deleted names and writes invisible ones).
    """
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        layer = ensure_name_layer(bm)
        if [f[layer] for f in bm.faces] != names:
            for face, name in zip(bm.faces, names):
                face[layer] = name
            bm.to_mesh(mesh)
    finally:
        bm.free()


def remove_marks(mesh):
    """
    Delete the layout, navigation points and numbering of a mesh datablock (object mode). Names are kept.
    Returns True if any existed.
    """
    if NEXT_ID_PROP in mesh:
        del mesh[NEXT_ID_PROP]
    return _remove_attributes(mesh, (BLOCK_ID_ATTR, BLOCK_CENTER_ATTR, BLOCK_ORIGIN_ATTR))


def remove_names(mesh):
    """Delete the custom names of a mesh datablock (object mode)."""
    return _remove_attributes(mesh, (BLOCK_NAME_ATTR,))


def _remove_attributes(mesh, names):
    removed = False
    for name in names:
        attribute = mesh.attributes.get(name)
        if attribute is not None:
            mesh.attributes.remove(attribute)
            removed = True
    return removed


# RESOLUTION


def _flood(blocks, used_faces, bm):
    """Propagate from the given blocks to every reachable block. Extends both arguments."""
    quads = deque(b for b in blocks if b.type == QUADBLOCK)
    tris = deque(b for b in blocks if b.type == TRIBLOCK)

    def claim(center, block_type):
        block = build_block(center, block_type)
        if block is None or used_faces.intersection(block.faces):
            return
        used_faces.update(block.faces)
        blocks.append(block)
        (quads if block_type == QUADBLOCK else tris).append(block)

    while quads or tris:
        if quads:
            center = quads.popleft().center
            for vert in find_adjacent_quadblock_centers(center, used_faces):
                claim(vert, QUADBLOCK)
            for face in find_triblocks_from_quadblock_edges(center, used_faces, bm):
                claim(face, TRIBLOCK)
        else:
            center = tris.popleft().center
            for face in find_triangular_faces_through_vertices(center, used_faces):
                claim(face, TRIBLOCK)
            for vert in find_quadblocks_from_triblock_vertices(center, used_faces, bm):
                claim(vert, QUADBLOCK)


def _connected_faces(faces):
    """All the faces reachable from the given ones through shared vertices."""
    found = set(faces)
    stack = list(faces)
    while stack:
        for vert in stack.pop().verts:
            for face in vert.link_faces:
                if face not in found:
                    found.add(face)
                    stack.append(face)
    return found


def forget_layout(bm, faces):
    """
    Undo the navigation of the pieces connected to the given faces, except their navigation
    points. The faces keep their number and name, so they come back if the same block is found.
    Returns the blocks forgotten.
    """
    center_layer = bm.loops.layers.int.get(BLOCK_CENTER_ATTR)
    origin_layer = bm.faces.layers.int.get(BLOCK_ORIGIN_ATTR)
    if center_layer is None or origin_layer is None:
        return []
    region = _connected_faces(faces)
    forgotten = [b for b in read_intact_blocks(bm) if not b.origin and b.faces[0] in region]
    for face in region:
        if not face[origin_layer]:
            for loop in face.loops:
                loop[center_layer] = 0
    return forgotten


def ensure_origins(blocks):
    """Make sure each separate piece formed by these blocks has a navigation point."""
    owners = {face: block for block in blocks for face in block.faces}
    while owners:
        piece = {owners[f] for f in _connected_faces([next(iter(owners))]) if f in owners}
        if not any(block.origin for block in piece):
            min(piece, key=_lowest_face).origin = True
        for block in piece:
            for face in block.faces:
                del owners[face]


def resolve_blocks(bm, selected=None, legacy_seeds=((), ())):
    """
    Find every quadblock and triblock reachable from the navigation points.

    Without a selection, the known blocks are kept and navigation continues from them, so an
    edit only affects the faces it touched.

    A selected block becomes a navigation point and the piece of mesh connected to it is laid
    out again. The other navigation points of that piece are reserved before starting and all
    advance at the same pace, so no navigation can run over the block chosen for another one.

    Args:
        bm: BMesh with valid indices
        selected: optional (center, block_type) picked by the user
        legacy_seeds: see get_legacy_seeds
    """
    result = BlockResolution()
    blocks = result.blocks
    used_faces = set()

    def reserve(block):
        if block is not None and not used_faces.intersection(block.faces):
            used_faces.update(block.faces)
            blocks.append(block)

    intact = read_intact_blocks(bm)
    intact += _read_repaired_blocks(bm, {face for block in intact for face in block.faces})
    known = {block.center: block for block in intact}
    legacy_origins, cached_seeds = legacy_seeds

    def as_origin(center, block_type):
        block = known.get(center) or build_block(center, block_type)
        if block is not None:
            block.origin = True
        return block

    chosen = as_origin(*selected) if selected is not None else None
    new_origins = [as_origin(*seed) for seed in legacy_origins if seed[0] not in known]
    new_origins = [block for block in new_origins if block is not None]
    origins = [block for block in intact if block.origin]

    changed = ([chosen] if chosen is not None else []) + new_origins
    if changed:
        region = _connected_faces([face for block in changed for face in block.faces])
        reserve(chosen)
        for block in origins:
            if block.faces[0] in region:
                reserve(block)
        for block in new_origins:
            reserve(block)
        _flood(blocks, used_faces, bm)

    for block in intact:
        reserve(block)
    for seed in cached_seeds:
        reserve(build_block(*seed))
    _flood(blocks, used_faces, bm)

    final = {frozenset(block.faces) for block in blocks}
    result.replaced = sum(frozenset(block.faces) not in final for block in intact)
    result.dropped_origins = sum(frozenset(block.faces) not in final for block in origins)

    pending = {face for face in bm.faces if face not in used_faces}
    result.unassigned_faces = sorted(pending, key=lambda f: f.index)
    while pending:
        piece = _connected_faces([next(iter(pending))])
        if not piece.intersection(used_faces):
            result.loose_pieces += 1
            result.loose_faces += len(piece)
        pending -= piece
    return result


# LEGACY DATA


def get_cached_seeds(obj, bm):
    """
    Seeds from the index cache of files saved before marks existed. Indices go stale
    silently, so the cache is used only if every block in it still matches the mesh.
    """
    seeds = []
    for elements, key, map_key, block_type in (
        (bm.verts, "quadblock_centers", "quadblock_faces_map", QUADBLOCK),
        (bm.faces, "triblock_faces", "triblock_faces_map", TRIBLOCK),
    ):
        faces_map = obj.get(map_key, {})
        for index in obj.get(key, []):
            if index >= len(elements):
                return []
            block = build_block(elements[index], block_type)
            cached = set(faces_map.get(str(index), []))
            if block is None or {f.index for f in block.faces} != cached:
                return []
            seeds.append((block.center, block_type))
    return seeds


def get_legacy_seeds(obj, bm):
    """
    Starting blocks from files saved before marks existed, as (center, block_type) pairs.
    Returns (origins, cached): navigation-point materials, which are a choice of the user, and
    the blocks of the last navigation, used only if there is nothing else.
    """
    from .constant_material_utils import get_all_navigation_points
    origins = [(center, block_type) for _, center, block_type in get_all_navigation_points(obj, bm)]
    if origins or has_mark_layers(bm):
        return origins, []
    return [], get_cached_seeds(obj, bm)


def has_mark_layers(bm):
    """Check if the bmesh holds at least one marked face."""
    layer = bm.faces.layers.int.get(BLOCK_ID_ATTR)
    return layer is not None and any(face[layer] for face in bm.faces)
