"""
QB/TB Navigation Utilities
Core algorithms for quadblock and triblock detection and analysis
"""

from collections import defaultdict


# CORE VALIDATION FUNCTIONS FOR QUADBLOCKS AND TRIBLOCKS


def is_quadblock_center(center_vert):
    """Validate if a vertex is a valid quadblock center"""
    if len(center_vert.link_faces) != 4:
        return False

    for face in center_vert.link_faces:
        if len(face.verts) != 4:
            return False

    all_vertices = set()
    for face in center_vert.link_faces:
        for vert in face.verts:
            all_vertices.add(vert)

    all_vertices.discard(center_vert)

    if len(all_vertices) != 8:
        return False

    direct_connected = set()
    for edge in center_vert.link_edges:
        other_vert = edge.other_vert(center_vert)
        direct_connected.add(other_vert)

    if len(direct_connected) != 4:
        return False

    for vert in direct_connected:
        face_count = 0
        for face in center_vert.link_faces:
            if vert in face.verts:
                face_count += 1
        if face_count != 2:
            return False

    return True


def validate_quadblock_topology(center_vert):
    """Complete validation of quadblock topology"""
    if not is_quadblock_center(center_vert):
        return False, "Not a quadblock center"

    if len(center_vert.link_edges) != 4:
        return False, f"Expected 4 edges, found {len(center_vert.link_edges)}"

    intermediate_vertices = []
    for edge in center_vert.link_edges:
        intermediate = edge.other_vert(center_vert)
        intermediate_vertices.append(intermediate)

        if len(intermediate.link_edges) < 3:
            return False, f"Intermediate vertex has only {len(intermediate.link_edges)} edges"

    face_vertices = set()
    for face in center_vert.link_faces:
        if len(face.verts) != 4:
            return False, "Face is not a quad"

        for vert in face.verts:
            face_vertices.add(vert)

    face_vertices.discard(center_vert)

    if len(face_vertices) != 8:
        return False, f"Expected 8 unique vertices, found {len(face_vertices)}"

    return True, "Valid quadblock topology"


def is_triangle_face(face):
    """Check if face has exactly 3 vertices"""
    return len(face.verts) == 3


def is_quad_face(face):
    """Check if face has exactly 4 vertices"""
    return len(face.verts) == 4


def central_face_has_quad_edge(central_face):
    """Check if triblock center face borders a quad face"""
    for edge in central_face.edges:
        quad_count = 0
        for face in edge.link_faces:
            if face != central_face and is_quad_face(face):
                quad_count += 1

        if quad_count > 0:
            return True

    return False


def find_adjacent_triangular_faces(central_face):
    """Find 3 triangular faces adjacent to central face"""
    if not is_triangle_face(central_face):
        return []

    adjacent_faces = []

    for edge in central_face.edges:
        for face in edge.link_faces:
            if (face != central_face and
                is_triangle_face(face) and
                face not in adjacent_faces):
                adjacent_faces.append(face)

    return adjacent_faces


def is_valid_triblock(central_face, adjacent_faces):
    """Validate if faces form a valid triblock with quad edge restriction"""
    if len(adjacent_faces) != 3:
        return False

    for face in adjacent_faces:
        if not is_triangle_face(face):
            return False

    for adj_face in adjacent_faces:
        shared_edges = 0
        for edge in adj_face.edges:
            if edge in central_face.edges:
                shared_edges += 1
        if shared_edges != 1:
            return False

    if central_face_has_quad_edge(central_face):
        return False

    return True



# FUNCTIONS FOR RETRIEVING QUADBLOCKS AND TRIBLOCKS


def get_quadblock_vertices(center_vert):
    """Get ALL vertices of a quadblock (center + 8 adjacent)"""
    vertices = set([center_vert])
    for face in center_vert.link_faces:
        for vert in face.verts:
            if vert != center_vert:
                vertices.add(vert)
    return vertices


def get_quadblock_faces(center_vert):
    """Get the 4 unique faces forming this quadblock"""
    if not is_quadblock_center(center_vert):
        return set()
    return set(center_vert.link_faces)


def get_triblock_faces(central_face):
    """Get the 4 faces forming this triblock"""
    adjacent_faces = find_adjacent_triangular_faces(central_face)
    return set([central_face] + adjacent_faces)


def get_triblock_vertices(center_face):
    """Get ALL vertices of a triblock (6 vertices from 4 triangles)"""
    vertices = set()
    adjacent_faces = find_adjacent_triangular_faces(center_face)
    if not is_valid_triblock(center_face, adjacent_faces):
        return vertices

    for vert in center_face.verts:
        vertices.add(vert)

    for face in adjacent_faces:
        for vert in face.verts:
            vertices.add(vert)

    return vertices



# DETECT QUADBLOCK OR TRIBLOCK FROM COMPLETE SELECTION


def detect_quadblock_from_faces(selected_faces):
    """
    Detect if 4 selected faces form a complete quadblock
    Returns the center vertex if valid, None otherwise
    """
    if len(selected_faces) != 4:
        return None

    for face in selected_faces:
        if not is_quad_face(face):
            return None

    common_vertices = None
    for face in selected_faces:
        face_vertices = set(face.verts)
        if common_vertices is None:
            common_vertices = face_vertices
        else:
            common_vertices = common_vertices.intersection(face_vertices)

    if len(common_vertices) != 1:
        return None

    center = list(common_vertices)[0]

    if not is_quadblock_center(center):
        return None

    center_faces = set(center.link_faces)
    if center_faces != set(selected_faces):
        return None

    return center


def detect_triblock_from_faces(selected_faces):
    """
    Detect if 4 selected faces form a complete triblock
    Returns the center face if valid, None otherwise
    """
    if len(selected_faces) != 4:
        return None

    for face in selected_faces:
        if not is_triangle_face(face):
            return None

    for candidate_face in selected_faces:
        adjacent_faces = find_adjacent_triangular_faces(candidate_face)

        if set(adjacent_faces).issubset(selected_faces):
            if is_valid_triblock(candidate_face, adjacent_faces):
                triblock_faces = set([candidate_face] + adjacent_faces)
                if triblock_faces == set(selected_faces):
                    return candidate_face

    return None


def detect_block_from_selection(selected_faces):
    """
    Detect if selected faces form a complete quadblock or triblock
    Returns tuple: (center_element, block_type) or (None, None)
    """
    if not selected_faces or len(selected_faces) != 4:
        return None, None

    quad_center = detect_quadblock_from_faces(selected_faces)
    if quad_center:
        return quad_center, 'QUADBLOCK'

    tri_center = detect_triblock_from_faces(selected_faces)
    if tri_center:
        return tri_center, 'TRIBLOCK'

    return None, None



def detect_selected_block(bm):
    """
    Detect the valid block picked by the user: its 4 faces, a quadblock center vertex, or a
    triblock center face. Only looks at the geometry, the block may not be known yet.
    Returns tuple: (center_element, block_type) or (None, None)
    """
    faces = [f for f in bm.faces if f.select]
    verts = [v for v in bm.verts if v.select]

    if len(faces) == 4:
        return detect_block_from_selection(faces)
    if len(verts) == 1 and is_quadblock_center(verts[0]):
        return verts[0], 'QUADBLOCK'
    if len(faces) == 1 and is_triangle_face(faces[0]) \
            and is_valid_triblock(faces[0], find_adjacent_triangular_faces(faces[0])):
        return faces[0], 'TRIBLOCK'
    return None, None



# GRAPH AND GROUPING FUNCTIONS FOR QUADBLOCKS AND TRIBLOCKS


def _build_adjacency_graph(centers, get_vertices):
    """Connect blocks that share at least one vertex"""
    adjacency = defaultdict(set)
    blocks_by_vertex = defaultdict(list)

    for center in centers:
        for vertex in get_vertices(center):
            for other in blocks_by_vertex[vertex]:
                adjacency[center].add(other)
                adjacency[other].add(center)
            blocks_by_vertex[vertex].append(center)

    return adjacency


def build_adjacency_graph_quads(quadblock_centers):
    """Build adjacency graph where quadblocks are connected if they share at least one vertex"""
    return _build_adjacency_graph(quadblock_centers, get_quadblock_vertices)


def build_adjacency_graph_tris(triblock_centers):
    """Build adjacency graph where triblocks are connected if they share at least one vertex"""
    return _build_adjacency_graph(triblock_centers, get_triblock_vertices)


def greedy_coloring_with_adjacency(centers, adjacency, max_colors=8):
    """Greedy coloring algorithm that always picks the smallest positive integer not used by neighbors."""
    sorted_centers = sorted(centers,
                           key=lambda c: len(adjacency[c]),
                           reverse=True)

    colors = {}
    available_colors = set(range(1, max_colors + 1))

    for center in sorted_centers:
        used_colors = set()
        for neighbor in adjacency[center]:
            if neighbor in colors:
                used_colors.add(colors[neighbor])

        assigned = False
        # Try colors from 1 to max_colors
        for color in available_colors:
            if color not in used_colors:
                colors[center] = color
                assigned = True
                break

        if not assigned:
            # No color in 1..max_colors available -> pick smallest positive integer not used by neighbors
            color = 1
            while color in used_colors:
                color += 1
            colors[center] = color

    return colors


def assign_groups_with_vertex_separation_quads(quadblock_centers):
    """Assign groups ensuring no quadblocks in same group share any vertices"""
    adjacency = build_adjacency_graph_quads(quadblock_centers)
    colors = greedy_coloring_with_adjacency(quadblock_centers, adjacency, max_colors=8)

    result_groups = {}
    group_members = defaultdict(list)

    for center, color in colors.items():
        result_groups[center] = color
        group_members[color].append(center)

    return result_groups, group_members


def assign_groups_with_vertex_separation_tris(triblock_centers):
    """Assign groups ensuring no triblocks in same group share any vertices"""
    adjacency = build_adjacency_graph_tris(triblock_centers)
    colors = greedy_coloring_with_adjacency(triblock_centers, adjacency, max_colors=8)

    result_groups = {}
    group_members = defaultdict(list)

    for center, color in colors.items():
        result_groups[center] = color
        group_members[color].append(center)

    return result_groups, group_members



# NEIGHBOUR SEARCH FOR QUADBLOCKS AND TRIBLOCKS


def find_adjacent_quadblock_centers(center_vert, used_faces):
    """Find all adjacent quadblock centers with isolation handling"""
    if not is_quadblock_center(center_vert):
        return []

    adjacent_centers = []

    for edge in center_vert.link_edges:
        intermediate = edge.other_vert(center_vert)

        for next_edge in intermediate.link_edges:
            if next_edge == edge:
                continue

            candidate = next_edge.other_vert(intermediate)

            if (is_quadblock_center(candidate) and
                candidate not in adjacent_centers and
                candidate != center_vert):

                candidate_faces = set(candidate.link_faces)
                if not candidate_faces.intersection(used_faces):
                    adjacent_centers.append(candidate)

    return adjacent_centers


def get_all_vertices_from_edges(face):
    """
    Get all vertices from face edges, in a fixed order: the order of a set changes between
    runs, and with it the blocks found where several layouts compete.
    """
    return list(dict.fromkeys(vert for edge in face.edges for vert in edge.verts))


def find_triangular_faces_through_vertices(central_face, used_faces):
    """Find triangular faces connected through vertices for new triblocks"""
    potential_centers = []

    all_vertices = get_all_vertices_from_edges(central_face)

    for vertex in all_vertices:
        for face in vertex.link_faces:
            if (is_triangle_face(face) and
                face != central_face and
                face not in used_faces):

                adjacent_faces = find_adjacent_triangular_faces(face)
                if is_valid_triblock(face, adjacent_faces):
                    triblock_faces = set([face] + adjacent_faces)
                    if not triblock_faces.intersection(used_faces):
                        potential_centers.append(face)

    return potential_centers


def find_triblocks_from_quadblock_edges(quad_center, used_faces, bm):
    """Find triblocks connected to quadblock edge vertices"""
    potential_triblocks = []

    if not is_quadblock_center(quad_center):
        return potential_triblocks

    for edge in quad_center.link_edges:
        edge_vertex = edge.other_vert(quad_center)

        for face in edge_vertex.link_faces:
            if not is_triangle_face(face) or face in used_faces:
                continue

            adjacent_faces = find_adjacent_triangular_faces(face)
            if is_valid_triblock(face, adjacent_faces):
                triblock_faces = set([face] + adjacent_faces)

                if not triblock_faces.intersection(used_faces):
                    potential_triblocks.append(face)

    return potential_triblocks


def find_quadblocks_from_triblock_vertices(tri_center, used_faces, bm):
    """Find quadblocks connected to triblock vertices"""
    potential_quadblocks = []

    for vertex in tri_center.verts:
        for edge in vertex.link_edges:
            other_vertex = edge.other_vert(vertex)

            if is_quadblock_center(other_vertex):
                quad_faces = get_quadblock_faces(other_vertex)

                if not quad_faces.intersection(used_faces):
                    potential_quadblocks.append(other_vertex)

    return potential_quadblocks
