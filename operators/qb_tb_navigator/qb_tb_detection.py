"""
QB/TB Detection Operators
Detects the blocks of the mesh and stores them as persistent marks (see block_marks.py)
"""

import bpy
import bmesh

from ...utils import qb_tb_navigator


class NAVIGATOR_OT_FindBlocks(bpy.types.Operator):
    """Find the quadblocks and triblocks connected to the navigation points and mark them.
    Select a block (or its center) to save it as a navigation point and lay out its piece of
    mesh from there. Without selection, the known blocks are kept and only new or edited
    faces are laid out."""
    bl_idname = "navigator.find_blocks"
    bl_label = "Navigate"
    bl_description = "Find the blocks connected to the navigation points. Select a block first to use it as navigation point of its piece of mesh"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return (context.edit_object is not None and context.mode == 'EDIT_MESH')

    def execute(self, context):
        obj = context.edit_object
        bm = bmesh.from_edit_mesh(obj.data)

        # Before taking references to verts/faces
        qb_tb_navigator.ensure_mark_layers(bm)
        bm.verts.index_update()
        bm.faces.index_update()
        bm.verts.ensure_lookup_table()
        bm.faces.ensure_lookup_table()

        # Starting block from the selection (optional)
        start_elements = []
        
        selected_verts = [v for v in bm.verts if v.select]
        selected_faces = [f for f in bm.faces if f.select]
        
        if selected_verts or selected_faces:
            center, block_type = qb_tb_navigator.detect_selected_block(bm)
            if center:
                start_elements.append(center)
                kind = "vertex" if block_type == 'QUADBLOCK' else "face"
                self.report({'INFO'}, f"Starting from the selected {block_type.lower()}. Center: {kind} {center.index}")

            if not start_elements:
                if len(selected_faces) == 4:
                    self.report({'WARNING'}, 
                               "The 4 selected faces do not form a valid quadblock or triblock.\n"
                               "Make sure you selected exactly 4 quads (for quadblock) or 4 triangles (for triblock).")
                elif len(selected_verts) == 1:
                    self.report({'WARNING'}, 
                               "The selected vertex is not a valid quadblock center.\n"
                               "Make sure it's the center vertex of a quadblock (connected to 4 quad faces).")
                elif len(selected_faces) == 1:
                    self.report({'WARNING'}, 
                               "The selected face is not a valid triblock center.\n"
                               "Make sure it's a triangle face at the center of a triblock.")
                else:
                    self.report({'WARNING'}, 
                               "Invalid selection. Please select:\n"
                               "• All 4 faces of a quadblock (4 quads)\n"
                               "• All 4 faces of a triblock (4 triangles)\n"
                               "• One quadblock center vertex\n"
                               "• One triblock center face")
                return {'CANCELLED'}
        
        selected = None
        if start_elements:
            start = start_elements[0]
            selected = (start, 'QUADBLOCK' if isinstance(start, bmesh.types.BMVert) else 'TRIBLOCK')

        resolution = qb_tb_navigator.resolve_blocks(
            bm, selected=selected, legacy_seeds=qb_tb_navigator.get_legacy_seeds(obj, bm)
        )

        if not resolution.blocks:
            self.report({'WARNING'}, "No navigation points. Select one valid block (4 faces or its center) and navigate.")
            return {'CANCELLED'}

        marks = qb_tb_navigator.write_marks(bm, resolution.blocks, qb_tb_navigator.get_next_id(obj.data))
        qb_tb_navigator.store_next_id(obj.data, marks)
        quad_groups, tri_groups = qb_tb_navigator.store_block_cache(obj, resolution)

        for v in bm.verts:
            v.select = False
        for e in bm.edges:
            e.select = False
        for f in bm.faces:
            f.select = False
        bmesh.update_edit_mesh(obj.data)

        if selected:
            self.report({'INFO'}, "The selected block was saved as navigation point")
        if resolution.dropped_origins:
            self.report({'WARNING'}, f"{resolution.dropped_origins} navigation points overlapped the selected block and were removed")
        if resolution.replaced:
            self.report({'WARNING'}, f"{resolution.replaced} known blocks changed to follow the navigation points")
        if marks.duplicated_names:
            self.report({'INFO'}, "Copies of named blocks are left without name: "
                                  + ', '.join(marks.duplicated_names))
        if marks.lost_names:
            self.report({'WARNING'}, "The layout changed and these names have no block now: "
                                     + ', '.join(marks.lost_names))

        # Report statistics
        quad_stats = ', '.join(f"Q{g}: {n}" for g, n in sorted(quad_groups.items()))
        tri_stats = ', '.join(f"T{g}: {n}" for g, n in sorted(tri_groups.items()))
        quad_count = sum(quad_groups.values())
        tri_count = sum(tri_groups.values())
        self.report({'INFO'}, f"Found {quad_count} quadblocks in {len(quad_groups)} groups: {quad_stats}")
        self.report({'INFO'}, f"Found {tri_count} triblocks in {len(tri_groups)} groups: {tri_stats}")

        summary = f"Found {quad_count} quadblocks and {tri_count} triblocks"
        unassigned = len(resolution.unassigned_faces)
        if unassigned:
            message = f"{summary}. {unassigned} faces are not part of any block (use 'Invalid' to select them)"
            if resolution.loose_pieces:
                message += (f". {resolution.loose_faces} of them are in {resolution.loose_pieces} loose pieces "
                            "without a navigation point: select a block on each one and navigate")
            self.report({'WARNING'}, message)
        else:
            self.report({'INFO'}, summary)

        return {'FINISHED'}


classes = [NAVIGATOR_OT_FindBlocks]