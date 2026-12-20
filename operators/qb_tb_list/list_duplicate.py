"""
Duplicate Operator for Quadblocks/Triblocks
"""

import re

import bmesh
from bpy.types import Operator

from ...utils.qb_tb_navigator import (
    ensure_mark_layers,
    ensure_name_layer,
    get_next_id,
    store_block_cache,
    store_next_id,
    write_marks,
)
from ...utils.qb_tb_navigator.block_cache import append_block_cache
from ...utils.qb_tb_navigator.block_marks import (
    BLOCK_ID_ATTR,
    QUADBLOCK,
    BlockResolution,
    build_block,
    ensure_origins,
    read_intact_blocks,
)
from ...utils.qb_tb_navigator.block_names import clean_block_name, make_unique_name
from ...utils.qb_tb_navigator.constant_material_utils import get_base_material, is_constant_material


class LIST_OT_DuplicateSelection(Operator):
    bl_idname = "list.duplicate_selection"
    bl_label = "Duplicate Block(s)"
    bl_description = ("Duplicate the selected blocks in place. Copies of named blocks get a numeric suffix. "
                      "Each copied piece has a navigation point")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return (context.edit_object is not None and context.mode == 'EDIT_MESH')

    def execute(self, context):
        obj = context.edit_object
        bm = bmesh.from_edit_mesh(obj.data)
        ensure_mark_layers(bm)
        name_layer = ensure_name_layer(bm)

        known = read_intact_blocks(bm)
        blocks = [b for b in known if b.center.select or any(f.select for f in b.faces)]
        if not blocks:
            self.report({'WARNING'}, "No blocks found in selection. Run 'Navigate' first.")
            return {'CANCELLED'}

        # Name of each block: its own or the one given by a constant material
        constants = {i: get_base_material(slot.material) for i, slot in enumerate(obj.material_slots)
                     if is_constant_material(slot.material)}
        names = {}
        for block in blocks:
            constant = next((constants[f.material_index] for f in block.faces
                             if f.material_index in constants), None)
            names[block] = block.name or (clean_block_name(constant[1]) if constant else "")

        # A single call, so neighbour blocks stay joined
        faces = [face for block in blocks for face in block.faces]
        owners = {face: block for block in blocks for face in block.faces}
        result = bmesh.ops.duplicate(bm, geom=faces)
        face_map, vert_map = result["face_map"], result["vert_map"]
        copies = {face: face_map[face] for face in faces}

        taken = {f[name_layer].decode() for f in bm.faces if f[name_layer]}
        taken.update(clean_block_name(constant_id) for _, constant_id in constants.values())
        copy_names = {}
        for block, name in names.items():
            if name:
                # start_001 -> start_002. The plain name counts as used even if nobody has it now
                base = re.sub(r'_\d{3}$', '', name)
                copy_names[block] = make_unique_name(base, taken | {base})
                taken.add(copy_names[block])

        id_layer = bm.faces.layers.int.get(BLOCK_ID_ATTR)
        for face, copy in copies.items():
            copy[id_layer] = 0      # the copy gets its own number
            copy[name_layer] = copy_names.get(owners[face], "").encode()
            if copy.material_index in constants:
                copy.material_index = self._get_slot(obj, constants[copy.material_index][0])

        bm.verts.index_update()
        bm.faces.index_update()

        # The copies have the same layout as the originals, so there is nothing to navigate
        new_blocks = []
        for block in blocks:
            copy = build_block((vert_map if block.type == QUADBLOCK else face_map)[block.center], block.type)
            copy.origin = block.origin
            new_blocks.append(copy)
        ensure_origins(new_blocks)
        store_next_id(obj.data, write_marks(bm, new_blocks, get_next_id(obj.data)))
        if not append_block_cache(obj, known, new_blocks):
            resolution = BlockResolution()
            resolution.blocks = known + new_blocks
            store_block_cache(obj, resolution)

        context.tool_settings.mesh_select_mode = (False, False, True)
        for elements in (bm.verts, bm.edges, bm.faces):
            for element in elements:
                element.select = False
        for face in copies.values():
            face.select_set(True)
        bmesh.update_edit_mesh(obj.data)

        self.report({'INFO'}, f"Duplicated {len(blocks)} blocks")
        return {'FINISHED'}

    @staticmethod
    def _get_slot(obj, material):
        index = obj.data.materials.find(material.name)
        if index == -1:
            obj.data.materials.append(material)
            index = len(obj.data.materials) - 1
        return index


classes = [LIST_OT_DuplicateSelection]
