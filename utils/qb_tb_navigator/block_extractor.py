"""
Block extraction: builds one separate object per block, ready for OBJ export.

Meshes are built directly from the source data. The source geometry is only read, and
each face keeps its own material, so blocks with several materials stay intact.
"""

import bmesh
import bpy

from .block_cache import store_block_cache
from .block_marks import (
    QUADBLOCK,
    ensure_mark_layers,
    get_legacy_seeds,
    get_next_id,
    resolve_blocks,
    store_marks_on_mesh,
    store_next_id,
    write_marks,
)
from .constant_material_utils import get_base_material

PROCESSED_COLLECTION = "Processed_Blocks"

# The editor merges the center triangle with a neighbour if their UVs differ less than this
EDITOR_UV_EPSILON = 1 / 256


class ExtractionReport:
    """What was extracted and what could not be."""

    def __init__(self):
        self.objects = []
        self.quadblocks = 0
        self.triblocks = 0
        self.unassigned = {}    # {object name: faces outside any block}
        self.loose = {}         # {object name: (pieces, faces) without a navigation point}
        self.renamed = []       # (wanted name, final name) of named blocks whose name was in use
        self.duplicated_names = {}  # {object name: names that several blocks had}
        self.lost_names = {}        # {object name: names that no block has any more}
        self.material_loss = []     # triblock names where the editor will drop a face material


def clear_processed_collection():
    """Remove the result of the previous extraction, including its meshes."""
    collection = bpy.data.collections.get(PROCESSED_COLLECTION)
    if collection is None:
        return
    objects = list(collection.objects)
    meshes = {obj.data for obj in objects if obj.type == 'MESH'}
    bpy.data.batch_remove(objects)
    bpy.data.batch_remove([mesh for mesh in meshes if mesh.users == 0])
    bpy.data.collections.remove(collection)


def extract_blocks(context, sources):
    """
    Build one object per block of each source mesh object, inside "Processed_Blocks".

    Detection always runs again on the current geometry, so the result does not depend on
    when the user last pressed Navigate. Requires object mode. Returns an ExtractionReport.
    """
    clear_processed_collection()

    report = ExtractionReport()
    # Linked to the scene at the end: linking objects one by one to a visible collection
    # makes Blender sync the view layers every time
    collection = bpy.data.collections.new(PROCESSED_COLLECTION)

    for obj in sources:
        _update_source(obj, report)
    context.view_layer.update()
    depsgraph = context.evaluated_depsgraph_get()

    for obj in sources:
        _extract_from_object(obj, depsgraph, collection, report)

    context.scene.collection.children.link(collection)
    context.view_layer.update()
    return report


def _update_source(obj, report):
    """Refresh the marks and the index cache of the source object."""
    bm = bmesh.new()
    try:
        bm.from_mesh(obj.data)
        resolution, marks = _resolve(obj, bm)
        if marks.duplicated_names:
            report.duplicated_names[obj.name] = marks.duplicated_names
        if marks.lost_names:
            report.lost_names[obj.name] = marks.lost_names
        if resolution.blocks and obj.library is None and obj.data.library is None:
            store_marks_on_mesh(obj.data, bm)
            store_next_id(obj.data, marks)
            obj.data.update_tag()   # the modifiers have to see the new marks
            store_block_cache(obj, resolution)
    finally:
        bm.free()


def _resolve(obj, bm):
    ensure_mark_layers(bm)
    bm.verts.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    resolution = resolve_blocks(bm, legacy_seeds=get_legacy_seeds(obj, bm))
    marks = write_marks(bm, resolution.blocks, get_next_id(obj.data))
    return resolution, marks


def _extract_from_object(obj, depsgraph, collection, report):
    # Modifiers carry the marks along (a mirror produces marked blocks on both sides)
    evaluated = None
    mesh = obj.data
    if obj.modifiers or mesh.shape_keys:
        evaluated = obj.evaluated_get(depsgraph)
        mesh = evaluated.to_mesh()

    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        resolution, _ = _resolve(obj, bm)
        if resolution.unassigned_faces:
            report.unassigned[obj.name] = len(resolution.unassigned_faces)
        if resolution.loose_pieces:
            report.loose[obj.name] = (resolution.loose_pieces, resolution.loose_faces)

        builder = _BlockBuilder(obj, mesh, report)
        for block in sorted(resolution.blocks, key=lambda b: b.id):
            new_obj, loses_material = builder.build(block)
            if loses_material:
                report.material_loss.append(new_obj.name)
            collection.objects.link(new_obj)
            report.objects.append(new_obj)
            if block.type == QUADBLOCK:
                report.quadblocks += 1
            else:
                report.triblocks += 1
    finally:
        bm.free()
        if evaluated is not None:
            evaluated.to_mesh_clear()


class _BlockBuilder:
    """Creates block objects from one source mesh. Coordinates are baked to world space."""

    def __init__(self, obj, mesh, report):
        self.name = obj.name
        self.report = report
        self.names = {}     # {block id: exported name}
        self.matrix = obj.matrix_world.copy()
        self.mirrored = self.matrix.determinant() < 0
        if mesh == obj.data:
            self.slots = [slot.material for slot in obj.material_slots]
        else:
            # Evaluated mesh: modifiers may have added materials
            self.slots = [material.original if material else None for material in mesh.materials]

        self.uv_name = None
        self.uvs = []
        if mesh.uv_layers.active:
            self.uv_name = mesh.uv_layers.active.name
            self.uvs = [0.0] * (len(mesh.loops) * 2)
            mesh.uv_layers.active.data.foreach_get("uv", self.uvs)

        self.colors = []
        active = mesh.color_attributes.active_color
        self.active_color = active.name if active else None
        for attribute in mesh.color_attributes:
            values = [0.0] * (len(attribute.data) * 4)
            attribute.data.foreach_get("color", values)
            self.colors.append((attribute.name, attribute.data_type, attribute.domain, values))

    def build(self, block):
        """Return (object, loses_material)."""
        faces = [list(face.loops) for face in block.faces]
        loses_material = False
        if block.type != QUADBLOCK:
            faces[0], loses_material = self._order_center_face(block)
        if self.mirrored:
            # Keep the first edge first: the triblock merge depends on it
            faces = [[loops[1], loops[0]] + loops[:1:-1] for loops in faces]

        vert_map = {}
        for loops in faces:
            for loop in loops:
                vert_map.setdefault(loop.vert.index, len(vert_map))
        coords = [None] * len(vert_map)
        for loops in faces:
            for loop in loops:
                coords[vert_map[loop.vert.index]] = self.matrix @ loop.vert.co

        loop_indices = [loop.index for loops in faces for loop in loops]
        materials, material_indices, constant_id = self._resolve_materials(block)

        mesh = bpy.data.meshes.new("block")
        mesh.from_pydata(coords, [], [[vert_map[l.vert.index] for l in loops] for loops in faces])

        for material in materials:
            mesh.materials.append(material)
        mesh.polygons.foreach_set("material_index", material_indices)
        mesh.polygons.foreach_set("use_smooth", [face.smooth for face in block.faces])

        if self.uv_name is not None:
            layer = mesh.uv_layers.new(name=self.uv_name)
            layer.data.foreach_set("uv", _pick(self.uvs, loop_indices, 2))
        for name, data_type, domain, values in self.colors:
            attribute = mesh.color_attributes.new(name=name, type=data_type, domain=domain)
            attribute.data.foreach_set(
                "color", _pick(values, loop_indices if domain == 'CORNER' else list(vert_map), 4))
        if self.active_color:
            mesh.color_attributes.active_color = mesh.color_attributes[self.active_color]
        mesh.update()

        block_name = self._get_block_name(block, constant_id)
        mesh.name = block_name
        obj = bpy.data.objects.new(block_name, mesh)
        obj["ctr_source_object"] = self.name
        obj["ctr_block_id"] = block.id
        return obj, loses_material

    def _get_block_name(self, block, constant_id):
        """Custom name > constant material id > automatic name."""
        if block.copy_of in self.names:
            # Copy made by a modifier (e.g. Mirror). Named after its source, since its own
            # number is not stored and would change when adding blocks
            name = _unique_object_name(self.names[block.copy_of])
        else:
            wanted = block.name or constant_id
            if wanted:
                name = _unique_object_name(wanted)
                if name != wanted:
                    self.report.renamed.append((wanted, name))
            else:
                prefix = "QB" if block.type == QUADBLOCK else "TB"
                name = _unique_object_name(f"{self.name}_{prefix}_{block.id}")
        self.names[block.id] = name
        return name

    def _resolve_materials(self, block):
        """Map each face to its exportable material. Returns (materials, indices, constant id)."""
        materials = []
        indices = []
        first_id = ""
        for face in block.faces:
            slot = face.material_index
            material, constant_id = get_base_material(
                self.slots[slot] if slot < len(self.slots) else None)
            first_id = first_id or constant_id
            if material not in materials:
                materials.append(material)
            indices.append(materials.index(material))
        if materials == [None]:
            materials = []
        return materials, indices, first_id

    def _order_center_face(self, block):
        """
        The editor joins the center triangle with the first neighbour whose UVs match,
        and the joined face takes the center material. Start the loop at an edge whose
        neighbour has that same material, so no face loses its own.
        Returns (loops, loses_material).
        """
        center = block.faces[0]
        loops = list(center.loops)
        fallback = None
        for i, loop in enumerate(loops):
            neighbour = self._neighbour_with_matching_uvs(loop, block.faces)
            if neighbour is None:
                continue
            if neighbour.material_index == center.material_index:
                return loops[i:] + loops[:i], False
            if fallback is None:
                fallback = i
        start = fallback or 0
        return loops[start:] + loops[:start], fallback is not None

    def _neighbour_with_matching_uvs(self, loop, faces):
        other = next((l for l in loop.link_loops if l.face in faces), None)
        if other is None or other.vert == loop.vert or not self.uvs:
            return None
        pairs = ((loop, other.link_loop_next), (loop.link_loop_next, other))
        for a, b in pairs:
            for axis in (0, 1):
                if abs(self.uvs[a.index * 2 + axis] - self.uvs[b.index * 2 + axis]) >= EDITOR_UV_EPSILON:
                    return None
        return other.face


def _pick(values, indices, size):
    return [values[i * size + k] for i in indices for k in range(size)]


def _unique_object_name(name):
    candidate = name
    counter = 1
    while candidate in bpy.data.objects:
        candidate = f"{name}_{counter:03d}"
        counter += 1
    return candidate
