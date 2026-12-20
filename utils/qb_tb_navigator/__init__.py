"""
QB/TB Navigation Utilities
"""

from .qb_tb_navigation_utils import (
    is_quadblock_center,
    validate_quadblock_topology,
    is_triangle_face,
    is_quad_face,
    central_face_has_quad_edge,
    get_quadblock_vertices,
    get_quadblock_faces,
    find_adjacent_triangular_faces,
    is_valid_triblock,
    get_triblock_faces,
    get_triblock_vertices,
    assign_groups_with_vertex_separation_quads,
    assign_groups_with_vertex_separation_tris,
    detect_quadblock_from_faces,
    detect_triblock_from_faces,
    detect_block_from_selection,
    detect_selected_block,
)

from .constant_material_utils import (
    get_faces_by_material_name,
    is_valid_navigation_point,
    get_all_navigation_points,
)

from .block_marks import (
    ensure_mark_layers,
    ensure_name_layer,
    get_legacy_seeds,
    get_next_id,
    has_marks,
    remove_marks,
    remove_names,
    resolve_blocks,
    store_next_id,
    write_marks,
)

from .block_cache import store_block_cache


__all__ = [
    'is_quadblock_center',
    'validate_quadblock_topology',
    'is_triangle_face',
    'is_quad_face',
    'central_face_has_quad_edge',
    'get_quadblock_vertices',
    'get_quadblock_faces',
    'find_adjacent_triangular_faces',
    'is_valid_triblock',
    'get_triblock_faces',
    'get_triblock_vertices',
    'assign_groups_with_vertex_separation_quads',
    'assign_groups_with_vertex_separation_tris',
    'detect_quadblock_from_faces',
    'detect_triblock_from_faces',
    'detect_block_from_selection',
    'detect_selected_block',
    'get_faces_by_material_name',
    'is_valid_navigation_point',
    'get_all_navigation_points',
    'ensure_mark_layers',
    'ensure_name_layer',
    'get_legacy_seeds',
    'get_next_id',
    'has_marks',
    'remove_marks',
    'remove_names',
    'resolve_blocks',
    'store_next_id',
    'write_marks',
    'store_block_cache',
]