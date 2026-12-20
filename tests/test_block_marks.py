import os
import tempfile
import unittest

import bmesh
import bpy
from mathutils import Matrix

ADDON_NAME = "blender_ctr_toolkit"
EPSILON = 1 / 256


# HELPERS


def reset_scene():
    bpy.ops.wm.read_homefile(use_empty=True)
    # read_homefile can drop the addon when running with factory settings
    if not hasattr(bpy.types.Scene, "ps1_render_active"):
        bpy.ops.preferences.addon_enable(module=ADDON_NAME)


def activate(obj):
    for other in bpy.context.view_layer.objects:
        other.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def new_object(name, verts, faces, uvs=None, materials=("grass", "road", "sand", "dirt")):
    """UVs default to the XY position scaled to 0-1."""
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    layer = mesh.uv_layers.new(name="UVMap")
    size = max(max(abs(v[0]), abs(v[1])) for v in verts) or 1
    for loop in mesh.loops:
        x, y, _ = verts[loop.vertex_index]
        layer.data[loop.index].uv = uvs(loop.index, x, y) if uvs else (x / size / 2 + 0.5, y / size / 2 + 0.5)
    for material in materials:
        mesh.materials.append(bpy.data.materials.get(material) or bpy.data.materials.new(material))
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    activate(obj)
    return obj


def grid(name="Track", columns=4, rows=4, offset=(0, 0, 0)):
    ox, oy, oz = offset
    verts = [(x + ox, y + oy, oz) for y in range(rows + 1) for x in range(columns + 1)]
    w = columns + 1
    faces = [(y * w + x, y * w + x + 1, (y + 1) * w + x + 1, (y + 1) * w + x)
             for y in range(rows) for x in range(columns)]
    return new_object(name, verts, faces)


def triblock(name="Tri"):
    verts = [(0, 0, 0), (2, 0, 0), (0, 2, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]
    faces = [(3, 4, 5), (0, 3, 5), (3, 1, 4), (5, 4, 2)]    # center first
    return new_object(name, verts, faces)


def mode(value):
    bpy.ops.object.mode_set(mode=value)


def select_faces(obj, test):
    bpy.context.tool_settings.mesh_select_mode = (False, False, True)
    bpy.ops.mesh.select_all(action='DESELECT')
    bm = bmesh.from_edit_mesh(obj.data)
    bm.faces.ensure_lookup_table()
    for face in bm.faces:
        face.select_set(bool(test(face)))
    bmesh.update_edit_mesh(obj.data)


def first_block(obj):
    """Selects the block of the first face, with its center towards the middle of the mesh."""
    face = obj.data.polygons[0]
    if len(face.vertices) == 3:
        return lambda f: f.index == 0
    corner = max((obj.data.vertices[i].co for i in face.vertices), key=lambda co: co.x + co.y)
    x, y = corner.x, corner.y
    return lambda f: any(abs(v.co.x - x) < 1e-4 and abs(v.co.y - y) < 1e-4 for v in f.verts)


def navigate(obj, select=None):
    """Like a user: the first time a block has to be selected."""
    if select is None and "ctr_block_id" not in obj.data.attributes \
            and not any(m and m.get("ctr_is_navigation_point") for m in obj.data.materials):
        select = first_block(obj)
    activate(obj)
    mode('EDIT')
    if select:
        select_faces(obj, select)
    else:
        bpy.ops.mesh.select_all(action='DESELECT')
    result = bpy.ops.navigator.find_blocks()
    mode('OBJECT')
    return result


def layout(obj):
    """{rounded block center (x, y): id} from the stored marks, without broken blocks"""
    blocks = {}
    ids = [item.value for item in obj.data.attributes["ctr_block_id"].data]
    for block_id in set(ids) - {0}:
        faces = [p for p in obj.data.polygons if ids[p.index] == block_id]
        assert len(faces) <= 4, f"block {block_id} has {len(faces)} faces"
        if len(faces) < 4:      # the rest of a broken block remembers its number
            continue
        x = sum(p.center.x for p in faces) / 4
        y = sum(p.center.y for p in faces) / 4
        blocks[(round(x, 2), round(y, 2))] = block_id
    return blocks


def export(**options):
    if bpy.context.mode == 'OBJECT':
        active = bpy.context.view_layer.objects.active
        selected = bpy.context.selected_objects[:]
        for obj in [o for o in bpy.context.scene.collection.objects if o.type == 'MESH']:
            if "ctr_block_id" not in obj.data.attributes:
                navigate(obj)
        activate(active)
        for obj in selected:
            obj.select_set(True)
    folder = tempfile.mkdtemp()
    result = bpy.ops.export_scene.qb_tb_obj(
        filepath=os.path.join(folder, "level.obj"),
        export_duplicates=True, export_processed_duplicates=True, **options)
    path = os.path.join(folder, "export", "level.obj")
    return result, (load_like_editor(path) if os.path.exists(path) else {})


def load_like_editor(path):
    """
    Port of the checks in CrashTeamEditor Level::LoadOBJ and the Quadblock constructor.
    Returns {name: [(material, [vertex positions])] as the editor stores them}.
    """
    points, uvs, objects = [], [], {}
    current, material = None, ""
    with open(path) as file:
        for line in file:
            tokens = line.split()
            if not tokens:
                continue
            if tokens[0] == "v":
                points.append(tuple(round(float(t), 4) for t in tokens[1:4]))
            elif tokens[0] == "vt":
                uvs.append(tuple(float(t) for t in tokens[1:3]))
            elif tokens[0] == "o":
                current, material = tokens[1], ""
                assert current not in objects, f"Duplicated mesh name: {current}"
                objects[current] = []
            elif tokens[0] == "usemtl":
                material = tokens[1]
            elif tokens[0] == "f":
                corners = [t.split("/") for t in tokens[1:]]
                assert all(len(c) == 3 and c[1] for c in corners), "Missing UVs or normals"
                objects[current].append(
                    (material, [int(c[0]) for c in corners], [uvs[int(c[1]) - 1] for c in corners]))

    result = {}
    for name, faces in objects.items():
        assert len(faces) == 4, f"{name}: {len(faces)} faces"
        shared = set.intersection(*(set(f[1]) for f in faces))
        if shared:
            assert len({v for f in faces for v in f[1]}) == 9, f"{name}: not 9 vertices"
        else:
            faces = _merge_triblock(name, faces)
        result[name] = [(f[0], [points[v - 1] for v in f[1]]) for f in faces]
    return result


def _merge_triblock(name, faces):
    """The editor joins the center triangle with the first neighbour with matching UVs."""
    uses = [v for f in faces for v in f[1]]
    center = next(f for f in faces if all(uses.count(v) == 3 for v in f[1]))
    for i in range(3):
        a, b = center[1][i], center[1][(i + 1) % 3]
        for face in faces:
            if face is center or a not in face[1] or b not in face[1]:
                continue
            ia, ib = face[1].index(a), face[1].index(b)
            assert ia == (ib + 1) % 3, f"{name}: inconsistent winding"
            pairs = ((center[2][i], face[2][ia]), (center[2][(i + 1) % 3], face[2][ib]))
            if all(abs(p[k] - q[k]) < EPSILON for p, q in pairs for k in (0, 1)):
                merged = (center[0], center[1] + [v for v in face[1] if v not in center[1]], None)
                return [f for f in faces if f is not center and f is not face] + [merged]
    raise AssertionError(f"{name}: Wrong triblock UVs")


def material_counts(level):
    counts = {}
    for faces in level.values():
        for material, _ in faces:
            counts[material] = counts.get(material, 0) + 1
    return counts


class BlockTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        bpy.ops.preferences.addon_enable(module=ADDON_NAME)

    def setUp(self):
        reset_scene()


# MARKS


def export_without_navigating():
    folder = tempfile.mkdtemp()
    result = bpy.ops.export_scene.qb_tb_obj(
        filepath=os.path.join(folder, "level.obj"), export_duplicates=True, export_processed_duplicates=False)
    return result, {}


def origins(obj):
    """Ids of the navigation points"""
    attributes = obj.data.attributes
    return {attributes["ctr_block_id"].data[p.index].value for p in obj.data.polygons
            if attributes["ctr_block_origin"].data[p.index].value}


class BlockMarksTest(BlockTestCase):
    """Marks must keep the layout through any edit."""

    ORIGINAL = {(1, 1), (3, 1), (1, 3), (3, 3)}

    def edit(self, obj, operation):
        mode('EDIT')
        bpy.ops.mesh.select_all(action='SELECT')
        operation()
        mode('OBJECT')

    def test_nothing_is_guessed(self):
        """Even if only one layout is possible, the user chooses where to start."""
        obj = grid()
        self.assertEqual(navigate(obj, select=lambda f: False), {'CANCELLED'})
        result, level = export_without_navigating()
        self.assertEqual((result, level), ({'CANCELLED'}, {}))

        navigate(obj, near(1, 1))
        grid("Loose", offset=(10, 0, 0)).select_set(True)
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.join()
        navigate(obj)
        self.assertEqual(set(layout(obj)), self.ORIGINAL)
        navigate(obj, near(11, 1))
        self.assertEqual(len(layout(obj)), 8)

    def test_navigation_points_are_never_overrun(self):
        """Two points whose layouts don't match: each one keeps its block, whatever the order."""
        for order in ((1, 6), (6, 1)):
            with self.subTest(order=order):
                reset_scene()
                obj = grid(columns=7, rows=2)
                for x in order:
                    navigate(obj, near(x, 1))
                self.assertTrue({(1, 1), (6, 1)} <= set(layout(obj)))
                self.assertEqual(len(layout(obj)), 3)
                navigate(obj)
                self.assertTrue({(1, 1), (6, 1)} <= set(layout(obj)))

    def test_new_point_replaces_a_wrong_layout(self):
        """A wrong layout must not stay just because it was marked before."""
        obj = grid(columns=7, rows=2)
        navigate(obj, near(1, 1))
        self.assertEqual(set(layout(obj)), {(1, 1), (3, 1), (5, 1)})
        edit(obj, lambda: bpy.ops.list.toggle_block_origin(), near(1, 1))
        navigate(obj, near(6, 1))
        self.assertEqual(set(layout(obj)), {(2, 1), (4, 1), (6, 1)})

    def test_other_pieces_are_not_modified(self):
        obj = grid(columns=7, rows=2)
        navigate(obj, near(2, 1))
        grid("B", columns=7, rows=2, offset=(20, 0, 0)).select_set(True)
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.join()
        navigate(obj, near(21, 1))
        navigate(obj, near(26, 1))
        self.assertTrue({(2, 1), (4, 1), (6, 1), (21, 1), (26, 1)} <= set(layout(obj)))

    def test_extrusion_does_not_create_navigation_points(self):
        obj = grid(columns=2, rows=2)
        navigate(obj)
        for height in (1, 2):
            edit(obj, lambda: bpy.ops.mesh.extrude_region_move(TRANSFORM_OT_translate={"value": (0, 0, 1)}),
                 lambda f: all(abs(v.co.z - height + 1) < 1e-4 for v in f.verts) and near(1, 1)(f))
        navigate(obj)
        self.assertGreater(len(set(layout(obj).values())), 1)
        # Only the block and the copy that Blender leaves at the bottom, never the sides
        marks = obj.data.attributes["ctr_block_origin"].data
        self.assertTrue(all(abs(p.normal.z) > 0.5 for p in obj.data.polygons if marks[p.index].value))

    def test_layout_and_ids_survive_reindexing(self):
        obj = grid()
        navigate(obj)
        before = layout(obj)
        self.edit(obj, lambda: bpy.ops.mesh.sort_elements(
            type='RANDOMIZE', elements={'VERT', 'EDGE', 'FACE'}, seed=7))
        navigate(obj)
        self.assertEqual(layout(obj), before)

    def test_remaining_blocks_keep_ids_after_delete(self):
        obj = grid()
        navigate(obj)
        before = layout(obj)
        mode('EDIT')
        select_faces(obj, lambda f: f.calc_center_median().x < 1 and f.calc_center_median().y < 1)
        bpy.ops.mesh.delete(type='FACE')
        mode('OBJECT')
        navigate(obj)
        before.pop((1, 1))
        self.assertEqual(layout(obj), before)

    def test_deleted_seed_does_not_lose_navigation(self):
        """With a single navigation material this left the mesh without starting point."""
        obj = grid(columns=6, rows=5)    # odd rows: no full layout, needs the marks
        navigate(obj, select=lambda f: f.calc_center_median().x < 2 and f.calc_center_median().y < 2)
        before = layout(obj)
        self.assertEqual(len(before), 6)
        mode('EDIT')
        select_faces(obj, lambda f: f.calc_center_median().x < 2 and f.calc_center_median().y < 2)
        bpy.ops.mesh.delete(type='FACE')
        mode('OBJECT')
        navigate(obj)
        before.pop((1, 1))
        self.assertEqual(layout(obj), before)

    def test_refilled_face_recovers_the_block(self):
        obj = grid(columns=2, rows=2)
        navigate(obj)
        before = layout(obj)
        mode('EDIT')
        bm = bmesh.from_edit_mesh(obj.data)
        bm.faces.ensure_lookup_table()
        verts = list(bm.faces[0].verts)
        bmesh.ops.delete(bm, geom=[bm.faces[0]], context='FACES_ONLY')
        bm.faces.new(verts)
        bmesh.update_edit_mesh(obj.data)
        mode('OBJECT')
        navigate(obj)
        self.assertEqual(layout(obj), before)

    def test_duplicates_get_their_own_ids(self):
        obj = grid()
        navigate(obj)
        before = layout(obj)

        def duplicate():
            bpy.ops.mesh.duplicate()
            bpy.ops.transform.translate(value=(4, 0, 0))
            bpy.ops.mesh.select_all(action='SELECT')
            bpy.ops.mesh.remove_doubles()

        self.edit(obj, duplicate)
        navigate(obj)
        after = layout(obj)
        self.assertEqual(len(after), 8)
        self.assertEqual(len(set(after.values())), 8)
        for center, block_id in before.items():
            self.assertEqual(after[center], block_id)

    def test_subdivision_is_laid_out_again(self):
        """No block is left as it was, so the user has to choose the start again."""
        obj = grid()
        navigate(obj)
        self.edit(obj, lambda: bpy.ops.mesh.subdivide())
        self.assertEqual(navigate(obj), {'CANCELLED'})
        navigate(obj, lambda f: max(f.calc_center_median().xy) < 1)
        expected = {(x + 0.5, y + 0.5) for x in range(0, 4) for y in range(0, 4)}
        self.assertEqual(set(layout(obj)), expected)

    def test_material_changes_do_not_matter(self):
        obj = grid()
        navigate(obj)
        before = layout(obj)
        for polygon in obj.data.polygons:
            polygon.material_index = polygon.index % 4
        navigate(obj)
        self.assertEqual(layout(obj), before)

    def test_join_keeps_both_layouts(self):
        a, b = grid("A"), grid("B", offset=(10, 0, 0))
        navigate(a)
        navigate(b)
        a.select_set(True)
        bpy.context.view_layer.objects.active = a
        b.select_set(True)
        bpy.ops.object.join()
        navigate(a)
        after = layout(a)
        self.assertEqual(len(after), 8)
        self.assertEqual(len(set(after.values())), 8)

    def test_triblock_is_marked(self):
        obj = triblock()
        self.assertEqual(navigate(obj), {'FINISHED'})
        self.assertEqual(len(layout(obj)), 1)
        self.edit(obj, lambda: bpy.ops.mesh.sort_elements(type='RANDOMIZE', elements={'FACE', 'VERT'}, seed=2))
        navigate(obj)
        self.assertEqual(len(layout(obj)), 1)

    def test_ring_needs_a_selection(self):
        """A closed ring can be split in two ways, the addon must not guess."""
        obj = self.ring()
        self.assertEqual(navigate(obj, select=lambda f: False), {'CANCELLED'})

    def test_selection_overrides_previous_layout(self):
        obj = self.ring()
        navigate(obj, select=lambda f: f.index in (0, 1, 8, 9))
        first = {p.index for p in obj.data.polygons
                 if obj.data.attributes["ctr_block_id"].data[p.index].value
                 == obj.data.attributes["ctr_block_id"].data[0].value}
        self.assertEqual(first, {0, 1, 8, 9})
        navigate(obj, select=lambda f: f.index in (1, 2, 9, 10))
        ids = [d.value for d in obj.data.attributes["ctr_block_id"].data]
        self.assertEqual(ids[1], ids[2])
        self.assertNotEqual(ids[0], ids[1])

    def ring(self):
        from math import cos, sin, pi
        n = 8
        verts = [(cos(2 * pi * i / n) * 5, sin(2 * pi * i / n) * 5, z) for z in range(3) for i in range(n)]
        faces = [(z * n + i, z * n + (i + 1) % n, (z + 1) * n + (i + 1) % n, (z + 1) * n + i)
                 for z in range(2) for i in range(n)]
        return new_object("Ring", verts, faces)

    def test_legacy_navigation_material(self):
        """Files from previous versions: the navigation material seeds the marks."""
        obj = self.ring()
        constant = bpy.data.materials.new("grass_ID5")
        constant["ctr_block_type"] = "quadblock"
        constant["ctr_original_material"] = "grass"
        constant["ctr_is_navigation_point"] = True
        obj.data.materials.append(constant)
        for index in (1, 2, 9, 10):
            obj.data.polygons[index].material_index = 4
        self.assertEqual(navigate(obj), {'FINISHED'})
        ids = [d.value for d in obj.data.attributes["ctr_block_id"].data]
        self.assertEqual(len({ids[i] for i in (1, 2, 9, 10)}), 1)
        self.assertEqual(len(set(ids)), 4)


# EXPORT


class BlockExportTest(BlockTestCase):
    """The OBJ must load in the editor with the original geometry and materials."""

    def test_quadblock_with_four_materials(self):
        obj = grid(columns=2, rows=2)
        expected = {}
        for polygon in obj.data.polygons:
            polygon.material_index = polygon.index
            name = obj.material_slots[polygon.index].name
            expected[name] = {(round(v[0], 4), round(v[2], 4), round(-v[1], 4))
                              for v in (obj.data.vertices[i].co for i in polygon.vertices)}
        result, level = export()
        self.assertEqual(result, {'FINISHED'})
        self.assertEqual(len(level), 1)
        faces = {material: set(points) for material, points in next(iter(level.values()))}
        self.assertEqual(faces, expected)

    def test_triblock_keeps_every_material(self):
        """Whatever neighbour shares the center material, no material may be lost."""
        for neighbour in (1, 2, 3):
            for rotation in range(3):
                with self.subTest(neighbour=neighbour, rotation=rotation):
                    reset_scene()
                    verts = [(0, 0, 0), (2, 0, 0), (0, 2, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]
                    center = [3, 4, 5]
                    faces = [center[rotation:] + center[:rotation], (0, 3, 5), (3, 1, 4), (5, 4, 2)]
                    obj = new_object("Tri", verts, faces)
                    for polygon in obj.data.polygons:
                        polygon.material_index = polygon.index
                    obj.data.polygons[neighbour].material_index = 0
                    result, level = export()
                    self.assertEqual(result, {'FINISHED'})
                    self.assertEqual(sorted(m for m, _ in next(iter(level.values()))),
                                     sorted({slot.name for i, slot in enumerate(obj.material_slots) if i != neighbour}))

    def test_export_after_editing_without_navigating(self):
        """The index cache is stale after an edit; the export must not depend on it."""
        obj = grid()
        for polygon in obj.data.polygons:
            polygon.material_index = polygon.index % 4
        navigate(obj)
        mode('EDIT')
        bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.mesh.sort_elements(type='RANDOMIZE', elements={'VERT', 'FACE'}, seed=3)
        select_faces(obj, lambda f: f.calc_center_median().x < 2 and f.calc_center_median().y < 2)
        bpy.ops.mesh.delete(type='FACE')
        mode('OBJECT')
        expected = {}
        for polygon in obj.data.polygons:
            name = obj.material_slots[polygon.material_index].name
            expected[name] = expected.get(name, 0) + 1
        result, level = export()
        self.assertEqual(result, {'FINISHED'})
        self.assertEqual(len(level), 3)
        self.assertEqual(material_counts(level), expected)

    def test_export_from_edit_mode(self):
        obj = grid()
        navigate(obj)
        activate(obj)
        mode('EDIT')
        result, level = export()
        self.assertEqual(result, {'FINISHED'})
        self.assertEqual(len(level), 4)
        self.assertEqual(bpy.context.mode, 'EDIT_MESH')
        self.assertEqual(bpy.context.edit_object, obj)
        mode('OBJECT')

    def test_names_are_stable_between_exports(self):
        """The editor stores presets by quadblock name."""
        obj = grid()
        _, first = export()
        mode('EDIT')
        bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.mesh.sort_elements(type='RANDOMIZE', elements={'VERT', 'FACE'}, seed=5)
        mode('OBJECT')
        _, second = export()
        self.assertEqual({n: {p for _, f in q for p in f} for n, q in first.items()},
                         {n: {p for _, f in q for p in f} for n, q in second.items()})

    def test_source_is_untouched(self):
        obj = grid()
        for polygon in obj.data.polygons:
            polygon.material_index = polygon.index % 4
        snapshot = ([tuple(v.co) for v in obj.data.vertices],
                    [(tuple(p.vertices), p.material_index) for p in obj.data.polygons],
                    [c.name for c in obj.users_collection], obj.name)
        unused = bpy.data.materials.new("unused_by_anything")
        export()
        export()
        self.assertEqual(snapshot, ([tuple(v.co) for v in obj.data.vertices],
                                    [(tuple(p.vertices), p.material_index) for p in obj.data.polygons],
                                    [c.name for c in obj.users_collection], obj.name))
        self.assertIn("unused_by_anything", bpy.data.materials)
        self.assertEqual(len(bpy.data.collections["Processed_Blocks"].objects), 4)

    def test_constant_material_names_the_block(self):
        obj = grid()
        constant = bpy.data.materials.new("grass_IDstart")
        constant["ctr_block_type"] = "quadblock"
        constant["ctr_original_material"] = "grass"
        constant["ctr_is_navigation_point"] = False
        obj.data.materials.append(constant)
        for index in (0, 1, 4, 5):
            obj.data.polygons[index].material_index = 4
        _, level = export()
        self.assertEqual(len(level), 4)
        self.assertEqual([m for m, _ in level["start"]], ["grass"] * 4)

    def test_multiple_objects(self):
        a = grid("A")
        b = grid("B", offset=(10, 0, 0))
        b.data.polygons[0].material_index = 2
        triblock("Tri With Spaces")
        result, level = export(export_multi_object=True)
        self.assertEqual(result, {'FINISHED'})
        self.assertEqual(len(level), 9)
        self.assertEqual({a.name, b.name}, {"A", "B"})

    def test_transform_and_negative_scale(self):
        obj = triblock()
        for polygon in obj.data.polygons:
            polygon.material_index = polygon.index
        obj.data.polygons[2].material_index = 0
        obj.matrix_world = Matrix.Translation((5, 0, 0)) @ Matrix.Scale(-1, 4, (1, 0, 0))
        bpy.context.view_layer.update()
        result, level = export()
        self.assertEqual(result, {'FINISHED'})
        faces = next(iter(level.values()))
        self.assertEqual(sorted(m for m, _ in faces), ["dirt", "grass", "road"])
        self.assertTrue(all(3 <= p[0] <= 5 for _, points in faces for p in points))

    def test_mirror_modifier(self):
        obj = grid(offset=(1, 0, 0))
        obj.modifiers.new("Mirror", 'MIRROR')
        _, level = export()
        self.assertEqual(len(level), 8)

    def test_vertex_colors(self):
        obj = grid(columns=2, rows=2)
        colors = obj.data.color_attributes.new(name="VertexColor", type='FLOAT_COLOR', domain='CORNER')
        for i, item in enumerate(colors.data):
            item.color = (i / 16, 0.5, 0.25, 1)
        obj.data.color_attributes.active_color = colors
        export()
        block = bpy.data.collections["Processed_Blocks"].objects[0]
        copied = block.data.color_attributes["VertexColor"]
        self.assertEqual(copied.domain, 'CORNER')
        self.assertEqual(sorted(round(c.color[0], 4) for c in copied.data),
                         sorted(round(i / 16, 4) for i in range(16)))


# VALIDATOR


class MultiMaterialValidationTest(BlockTestCase):

    def test_multiple_materials_is_not_an_issue(self):
        from blender_ctr_toolkit.utils.qb_tb_validator.qb_tb_analyzer import get_object_issues
        from blender_ctr_toolkit.utils.qb_tb_validator.qb_tb_validation import (
            analyze_faces_for_block, get_real_issues)
        obj = grid(columns=2, rows=2)
        for polygon in obj.data.polygons:
            polygon.material_index = polygon.index
        self.assertEqual(get_object_issues(obj), [])
        labels = analyze_faces_for_block(obj, [0, 1, 2, 3])
        self.assertEqual(labels, ["quadblock"])
        # Stored by older versions
        self.assertEqual(get_real_issues(["quadblock", "multiple_materials"]), [])

    def test_triblock_uv_tolerance_matches_the_editor(self):
        from blender_ctr_toolkit.utils.qb_tb_validator.qb_tb_validation import analyze_faces_for_block
        for shift, issues in ((1 / 300, ["triblock"]), (1 / 200, ["triblock", "invalid_triblock_uvs"])):
            obj = triblock()
            uvs = obj.data.uv_layers[0].data
            for i in range(3):      # corners of the center face
                uvs[i].uv.x += shift
            self.assertEqual(analyze_faces_for_block(obj, range(4)), issues)

    def test_uv_range_uses_the_precision_of_the_obj(self):
        from blender_ctr_toolkit.utils.qb_tb_validator.qb_tb_analyzer import get_object_issues
        for value, issues in ((1.0000002, []), (-7.5e-9, []), (1.00001, ["invalid_uvs"]), (-0.00001, ["invalid_uvs"])):
            with self.subTest(value=value):
                obj = grid(columns=2, rows=2)
                obj.data.uv_layers[0].data[0].uv.x = value
                self.assertEqual(get_object_issues(obj), issues)
                path = os.path.join(tempfile.mkdtemp(), "uv.obj")
                activate(obj)
                bpy.ops.wm.obj_export(filepath=path, export_selected_objects=True)
                with open(path) as file:
                    uvs = [float(v) for line in file if line.startswith("vt ") for v in line.split()[1:3]]
                self.assertEqual(any(v < 0 or v > 1 for v in uvs), bool(issues))

    def test_triblock_material_loss_is_reported(self):
        from blender_ctr_toolkit.utils.qb_tb_validator.qb_tb_analyzer import get_object_issues
        obj = triblock()
        for polygon in obj.data.polygons:
            polygon.material_index = polygon.index
        self.assertEqual(get_object_issues(obj), ["triblock_material_loss"])


# NAMES


def near(x, y):
    """Faces of the 2x2 block centered at (x, y)."""
    return lambda f: abs(f.calc_center_median().x - x) < 1 and abs(f.calc_center_median().y - y) < 1


def names(obj):
    """{name: rounded center of its block} from the stored marks"""
    if "ctr_block_name" not in obj.data.attributes:
        return {}
    bm = bmesh.new()    # mesh.attributes reads texts wrong up to Blender 4.0
    bm.from_mesh(obj.data)
    values = [f[bm.faces.layers.string["ctr_block_name"]].decode() for f in bm.faces]
    bm.free()
    result = {}
    for value in set(values):
        if value:
            faces = [p for p in obj.data.polygons if values[p.index] == value]
            assert len(faces) == 4, f"{value}: {len(faces)} faces"
            result[value] = tuple(round(sum(p.center[a] for p in faces) / 4, 2) for a in (0, 1))
    return result


def set_name(obj, test, name):
    activate(obj)
    mode('EDIT')
    select_faces(obj, test)
    try:
        return bpy.ops.list.assign_block(name=name)
    except RuntimeError:    # reported errors
        return {'CANCELLED'}
    finally:
        mode('OBJECT')


def edit(obj, operation, select=None):
    activate(obj)
    mode('EDIT')
    if select:
        select_faces(obj, select)
    else:
        bpy.ops.mesh.select_all(action='SELECT')
    result = operation()
    mode('OBJECT')
    return result


def constant_material(obj, name, base, faces, nav=False):
    material = bpy.data.materials[base].copy()
    material.name = name
    material["ctr_block_type"] = "quadblock"
    material["ctr_block_id"] = 1
    material["ctr_original_material"] = base
    material["ctr_is_navigation_point"] = nav
    obj.data.materials.append(material)
    for index in faces:
        obj.data.polygons[index].material_index = len(obj.data.materials) - 1
    return material


class BlockNamesTest(BlockTestCase):

    def named_grid(self):
        obj = grid()
        for polygon in obj.data.polygons:
            polygon.material_index = polygon.index % 4
        navigate(obj)
        self.assertEqual(set_name(obj, near(1, 1), "start"), {'FINISHED'})
        return obj

    def test_name_is_exported_and_materials_are_untouched(self):
        obj = self.named_grid()
        materials = len(bpy.data.materials)
        indices = [p.material_index for p in obj.data.polygons]
        result, level = export()
        self.assertEqual(result, {'FINISHED'})
        self.assertEqual(len(level), 4)
        self.assertEqual(len({m for m, _ in level["start"]}), 2)
        self.assertEqual(len(bpy.data.materials), materials)
        self.assertEqual([p.material_index for p in obj.data.polygons], indices)

    def test_name_survives_edits(self):
        obj = self.named_grid()
        edit(obj, lambda: bpy.ops.mesh.sort_elements(type='RANDOMIZE', elements={'VERT', 'FACE'}, seed=4))
        edit(obj, lambda: bpy.ops.mesh.delete(type='FACE'), near(3, 3))
        for polygon in obj.data.polygons:
            polygon.material_index = 0
        navigate(obj)
        self.assertEqual(names(obj), {"start": (1, 1)})
        _, level = export()
        self.assertIn("start", level)

    def test_copy_has_no_name(self):
        obj = self.named_grid()
        edit(obj, lambda: (bpy.ops.mesh.duplicate(), bpy.ops.transform.translate(value=(9, 0, 0))))
        navigate(obj)
        self.assertEqual(names(obj), {"start": (1, 1)})
        self.assertEqual(len(export()[1]), 8)

    def test_broken_block_recovers_name_and_number(self):
        """Even if the user navigates while the block is broken."""
        obj = self.named_grid()
        number = layout(obj)[(1, 1)]
        edit(obj, lambda: bpy.ops.mesh.delete(type='ONLY_FACE'), lambda f: f.index == 0)
        navigate(obj)
        _, level = export()
        self.assertEqual(len(level), 3)
        self.assertNotIn("start", level)

        bm = bmesh.new()
        bm.from_mesh(obj.data)
        corners = [next(v for v in bm.verts if v.co.x == x and v.co.y == y) for x, y in ((0, 0), (1, 0), (1, 1), (0, 1))]
        bm.faces.new(corners)
        bm.to_mesh(obj.data)
        bm.free()
        navigate(obj)
        self.assertEqual(names(obj), {"start": (1, 1)})
        self.assertEqual(layout(obj)[(1, 1)], number)

    def test_subdivision_leaves_one_name(self):
        obj = self.named_grid()
        edit(obj, lambda: bpy.ops.mesh.subdivide())
        navigate(obj, lambda f: max(f.calc_center_median().xy) < 1)
        self.assertEqual(list(names(obj)), ["start"])

    def test_join_keeps_different_names(self):
        a, b = grid("A"), grid("B", offset=(10, 0, 0))
        navigate(a)
        navigate(b)
        set_name(a, near(1, 1), "left")
        set_name(b, near(11, 1), "right")
        activate(a)
        b.select_set(True)
        bpy.ops.object.join()
        navigate(a)
        self.assertEqual(names(a), {"left": (1, 1), "right": (11, 1)})

    def test_join_into_object_without_names(self):
        a, b = grid("A"), grid("B", offset=(10, 0, 0))
        navigate(b)
        set_name(b, near(11, 1), "right")
        activate(a)
        b.select_set(True)
        bpy.ops.object.join()
        navigate(a)
        self.assertEqual(names(a), {"right": (11, 1)})
        self.assertEqual(len(layout(a)), 4)
        navigate(a, near(1, 1))
        self.assertEqual(names(a), {"right": (11, 1)})
        self.assertEqual(len(layout(a)), 8)

    def test_save_and_load(self):
        self.named_grid()
        path = os.path.join(tempfile.mkdtemp(), "test.blend")
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        if not hasattr(bpy.types.Scene, "ps1_render_active"):
            bpy.ops.preferences.addon_enable(module=ADDON_NAME)
        self.assertEqual(names(bpy.data.objects["Track"]), {"start": (1, 1)})

    def test_invalid_names(self):
        obj = self.named_grid()
        for name in ("start", "Track", "Track_QB_9"):
            with self.subTest(name=name):
                self.assertEqual(set_name(obj, near(3, 3), name), {'CANCELLED'})
        self.assertEqual(names(obj), {"start": (1, 1)})
        self.assertEqual(set_name(obj, near(3, 3), " finish  line "), {'FINISHED'})
        self.assertEqual(names(obj)["finish_line"], (3, 3))

    def test_several_blocks_and_clear(self):
        obj = self.named_grid()
        self.assertEqual(set_name(obj, lambda f: True, "turbo"), {'FINISHED'})
        self.assertEqual(set(names(obj)), {"turbo_1", "turbo_2", "turbo_3", "turbo_4"})
        # An empty name only clears a single block, Clear is the way to remove several
        self.assertEqual(set_name(obj, lambda f: True, ""), {'FINISHED'})
        self.assertEqual(len(names(obj)), 4)
        edit(obj, lambda: bpy.ops.list.clear_block_names(clear_mode='SELECTED'))
        self.assertEqual(names(obj), {})

    def test_navigation_points_in_the_list(self):
        obj = grid()
        navigate(obj, near(1, 1))
        bpy.context.scene.list_display_type = 'CONSTANT_MATERIALS'
        label = f"QB #{layout(obj)[(1, 1)]}"
        self.assertIn(label, obj["ctr_block_names"])
        edit(obj, lambda: bpy.ops.list.toggle_multi_selection(item_name=label), lambda f: False)
        self.assertEqual({tuple(p.center[:2]) for p in obj.data.polygons if p.select},
                         {(0.5, 0.5), (1.5, 0.5), (0.5, 1.5), (1.5, 1.5)})
        # Naming a block doesn't make it a navigation point, and it keeps the references
        set_name(obj, near(3, 3), "finish")
        self.assertEqual(origins(obj), {layout(obj)[(1, 1)]})
        edit(obj, lambda: bpy.ops.list.assign_block(target=label, name="start"))
        self.assertEqual(list(obj["multi_selected_items"].keys()), ["start"])
        edit(obj, lambda: bpy.ops.list.toggle_block_origin(target="start"))
        self.assertEqual(origins(obj), set())
        self.assertEqual(len(layout(obj)), 4)

    def test_unmarked_point_stays_in_the_list(self):
        obj = grid()
        navigate(obj, near(1, 1))
        label = f"QB #{layout(obj)[(1, 1)]}"
        edit(obj, lambda: bpy.ops.list.toggle_multi_selection(item_name=label))
        edit(obj, lambda: bpy.ops.list.toggle_block_origin(target=label))
        self.assertEqual(origins(obj), set())
        (name, center), = names(obj).items()
        self.assertEqual(center, (1, 1))
        self.assertIn(name, obj["ctr_block_names"])
        self.assertEqual(list(obj["multi_selected_items"].keys()), [name])
        edit(obj, lambda: bpy.ops.list.toggle_block_origin(target=name))
        self.assertEqual(origins(obj), {layout(obj)[(1, 1)]})
        self.assertEqual(names(obj), {name: (1, 1)})

    def test_list_is_updated_after_undo(self):
        from blender_ctr_toolkit.operators.qb_tb_list.block_names import update_list_after_undo
        self.assertIn(update_list_after_undo, bpy.app.handlers.undo_post)
        self.assertIn(update_list_after_undo, bpy.app.handlers.redo_post)
        obj = self.named_grid()
        before = obj["ctr_block_names"]
        obj["multi_selected_items"] = {"start": True}
        edit(obj, lambda: bpy.ops.list.assign_block(target="start", name="finish"))
        after = obj["ctr_block_names"]
        # Like an undo in edit mode: the mesh changes and the object doesn't
        edit(obj, lambda: bpy.ops.list.assign_block(target="finish", name="start"))
        obj["ctr_block_names"] = after
        obj["multi_selected_items"] = {"finish": True}
        edit(obj, lambda: update_list_after_undo(bpy.context.scene))
        self.assertEqual(obj["ctr_block_names"], before)
        self.assertEqual(list(obj["multi_selected_items"].keys()), ["start"])

    def test_add_navigation_point(self):
        obj = grid(columns=8, rows=4)
        add = bpy.ops.list.add_navigation_point
        self.assertEqual(edit(obj, lambda: add(), near(1, 1)), {'FINISHED'})
        self.assertEqual(edit(obj, lambda: add(), near(7, 3)), {'FINISHED'})
        self.assertEqual(set(names(obj).values()), {(1, 1), (7, 3)})
        self.assertEqual(len(origins(obj)), 2)
        navigate(obj)
        self.assertEqual(len(layout(obj)), 8)
        # Existing names are kept
        set_name(obj, near(3, 1), "start")
        edit(obj, lambda: add())
        self.assertEqual(len(names(obj)), 8)
        self.assertEqual(names(obj)["start"], (3, 1))
        self.assertEqual(origins(obj), set(layout(obj).values()))
        self.assertEqual(edit(obj, lambda: add(), lambda f: False), {'CANCELLED'})

    def test_assign_name_and_navigation_point(self):
        obj = grid()
        navigate(obj, near(1, 1))
        ids = layout(obj)
        assign = bpy.ops.list.assign_block
        edit(obj, lambda: assign(name="start", nav_point=True), near(3, 3))
        self.assertEqual(names(obj), {"start": (3, 3)})
        self.assertEqual(origins(obj), {ids[(1, 1)], ids[(3, 3)]})

        # Several blocks, some of them points: nothing is lost by leaving the dialog as it opens
        edit(obj, lambda: assign(name="", nav_point=False))
        self.assertEqual(names(obj), {"start": (3, 3)})
        self.assertEqual(origins(obj), {ids[(1, 1)], ids[(3, 3)]})

        edit(obj, lambda: assign(name="", nav_point=True))
        self.assertEqual(origins(obj), set(ids.values()))
        edit(obj, lambda: assign(name="", nav_point=False))
        self.assertEqual(origins(obj), set())
        edit(obj, lambda: assign(name="", nav_point=False), near(3, 3))
        self.assertEqual(names(obj), {})

    def test_assign_without_navigating(self):
        """Points can be chosen first on every piece, and Navigate uses all of them."""
        obj = grid(columns=8, rows=4)
        assign = bpy.ops.list.assign_block
        self.assertEqual(edit(obj, lambda: assign(nav_point=True), near(1, 1)), {'FINISHED'})
        edit(obj, lambda: assign(name="far", nav_point=True), near(7, 3))
        self.assertEqual(set(layout(obj)), {(1, 1), (7, 3)})
        self.assertEqual(len(origins(obj)), 2)
        self.assertIn("far", obj["ctr_block_names"])
        chosen = layout(obj)
        navigate(obj)
        self.assertEqual(len(layout(obj)), 8)
        self.assertEqual({c: i for c, i in layout(obj).items() if c in chosen}, chosen)

    def test_assign_from_the_center(self):
        obj = grid()
        activate(obj)
        mode('EDIT')
        bpy.context.tool_settings.mesh_select_mode = (True, False, False)
        bpy.ops.mesh.select_all(action='DESELECT')
        bm = bmesh.from_edit_mesh(obj.data)
        next(v for v in bm.verts if tuple(v.co[:2]) == (1, 1)).select_set(True)
        self.assertEqual(bpy.ops.list.assign_block(nav_point=True), {'FINISHED'})
        mode('OBJECT')
        self.assertEqual(set(layout(obj)), {(1, 1)})

        tri = triblock()
        self.assertEqual(edit(tri, lambda: bpy.ops.list.assign_block(nav_point=True), lambda f: f.index == 0), {'FINISHED'})
        self.assertEqual(len(origins(tri)), 1)

    def test_assign_rejects_invalid_or_overlapping(self):
        obj = grid()
        assign = bpy.ops.list.assign_block
        self.assertEqual(edit(obj, lambda: assign(nav_point=True), lambda f: f.index in (0, 1, 2, 3)), {'CANCELLED'})
        self.assertEqual(edit(obj, lambda: assign(nav_point=True), lambda f: f.index == 0), {'CANCELLED'})
        self.assertEqual(edit(obj, lambda: assign(nav_point=False), near(1, 1)), {'CANCELLED'})
        navigate(obj, near(1, 1))
        before = layout(obj)
        self.assertEqual(edit(obj, lambda: assign(name="x"), near(2, 2)), {'CANCELLED'})
        self.assertEqual(edit(obj, lambda: assign(name="x"), near(2, 1)), {'CANCELLED'})
        self.assertEqual(layout(obj), before)
        self.assertEqual(names(obj), {})

    def test_assign_keeps_the_layout_of_old_files(self):
        obj = grid(columns=8, rows=2)
        navigate(obj, near(1, 1))
        centers = set(layout(obj))
        for name in ("ctr_block_id", "ctr_block_center", "ctr_block_origin"):
            obj.data.attributes.remove(obj.data.attributes[name])
        edit(obj, lambda: bpy.ops.list.assign_block(name="start"), near(3, 1))
        self.assertEqual(set(layout(obj)), centers)
        self.assertEqual(names(obj), {"start": (3, 1)})

    def test_clear_navigation_points(self):
        clear = bpy.ops.list.clear_block_names
        obj = grid()
        navigate(obj, near(1, 1))
        before = layout(obj)
        set_name(obj, near(3, 3), "finish")
        edit(obj, lambda: clear(clear_mode='SELECTED'), near(1, 1))
        self.assertEqual(origins(obj), set())
        self.assertEqual(obj["ctr_block_names"], "{}")
        self.assertFalse(any(p.select for p in obj.data.polygons))
        self.assertEqual(len(obj["quadblock_centers"]), 0)
        self.assertEqual(navigate(obj), {'CANCELLED'})
        # The same point finds the same blocks, with their number and name
        navigate(obj, near(1, 1))
        self.assertEqual(layout(obj), before)
        self.assertEqual(names(obj), {"finish": (3, 3)})

        # A point that was never navigated is forgotten completely
        other = grid("Other")
        edit(other, lambda: bpy.ops.list.assign_block(nav_point=True), near(1, 1))
        edit(other, lambda: clear(clear_mode='ALL'), lambda f: False)
        self.assertEqual(layout(other), {})
        activate(other)
        mode('EDIT')
        bpy.ops.mesh.select_all(action='DESELECT')
        self.assertEqual(bpy.ops.navigator.find_blocks(), {'CANCELLED'})
        mode('OBJECT')

    def test_clear_wrong_point(self):
        clear = bpy.ops.list.clear_block_names
        obj = grid(columns=7, rows=2)
        navigate(obj, near(1, 1))
        edit(obj, lambda: clear(clear_mode='SELECTED'), near(1, 1))
        navigate(obj, near(6, 1))
        self.assertEqual(set(layout(obj)), {(2, 1), (4, 1), (6, 1)})

        # The other points of the piece stay, and take the place of the wrong one
        navigate(obj, near(1, 1))
        self.assertEqual(len(origins(obj)), 2)
        edit(obj, lambda: clear(clear_mode='SELECTED'), near(1, 1))
        self.assertEqual(len(origins(obj)), 1)
        self.assertEqual(set(layout(obj)), {(2, 1), (4, 1), (6, 1)})
        self.assertEqual(len(obj["quadblock_centers"]), 3)

    def test_clear_only_affects_its_piece(self):
        clear = bpy.ops.list.clear_block_names
        obj = grid()
        navigate(obj, near(1, 1))
        other = grid("Other", offset=(20, 0, 0))
        navigate(other, near(21, 1))
        other.select_set(True)
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.join()
        navigate(obj)
        self.assertEqual(len(obj["quadblock_centers"]), 8)
        before = layout(obj)
        # Removing only a name keeps the layout
        set_name(obj, near(23, 3), "finish")
        edit(obj, lambda: clear(clear_mode='SELECTED'), near(23, 3))
        self.assertEqual(len(obj["quadblock_centers"]), 8)
        edit(obj, lambda: clear(clear_mode='SELECTED'), near(21, 1))
        self.assertEqual(len(obj["quadblock_centers"]), 4)
        navigate(obj)
        self.assertEqual(len(obj["quadblock_centers"]), 4)
        navigate(obj, near(21, 1))
        self.assertEqual(layout(obj), before)

        # Clear All also forgets a layout left without points
        edit(obj, lambda: bpy.ops.list.toggle_block_origin(), near(1, 1))
        edit(obj, lambda: clear(clear_mode='ALL'), lambda f: False)
        self.assertEqual(navigate(obj), {'CANCELLED'})

    def test_rename_from_the_list(self):
        obj = self.named_grid()
        obj["multi_selected_items"] = {"start": True}
        bpy.context.scene["constant_material_groups"] = '{"g": ["start"]}'
        mode('EDIT')
        bpy.ops.list.assign_block(target="start", name="begin")
        mode('OBJECT')
        self.assertEqual(names(obj), {"begin": (1, 1)})
        self.assertEqual(list(obj["multi_selected_items"].keys()), ["begin"])
        self.assertEqual(bpy.context.scene["constant_material_groups"], '{"g": ["begin"]}')

    def test_list_selection(self):
        obj = self.named_grid()
        set_name(obj, near(3, 3), "finish")
        bpy.context.scene.list_display_type = 'CONSTANT_MATERIALS'

        def selected():
            mode('OBJECT')
            faces = {tuple(round(c, 1) for c in p.center[:2]) for p in obj.data.polygons if p.select}
            mode('EDIT')
            return faces

        start = {(0.5, 0.5), (1.5, 0.5), (0.5, 1.5), (1.5, 1.5)}
        finish = {(x + 2, y + 2) for x, y in start}
        # Reordering makes every index stale
        edit(obj, lambda: bpy.ops.mesh.sort_elements(type='RANDOMIZE', elements={'VERT', 'FACE'}, seed=9))
        mode('EDIT')
        bpy.ops.mesh.select_all(action='DESELECT')
        bpy.ops.list.toggle_multi_selection(item_name="finish")
        self.assertEqual(selected(), finish)
        bpy.ops.list.toggle_multi_selection(item_name="finish")
        self.assertEqual(selected(), set())
        bpy.ops.list.check_all()
        self.assertEqual(selected(), start | finish)
        bpy.ops.list.clear_checks_in_current_list()
        self.assertEqual(selected(), set())
        select_faces(obj, near(1, 1))
        bpy.ops.list.select_list_from_block()
        self.assertEqual(list(obj["multi_selected_items"].keys()), ["start"])
        bpy.context.scene["constant_material_groups"] = '{"g": []}'
        bpy.ops.list.add_to_single_group(group_name="g")
        self.assertEqual(bpy.context.scene["constant_material_groups"], '{"g": ["start"]}')
        mode('OBJECT')

    def test_list_does_not_select_extruded_geometry(self):
        """Blender copies the name to the new faces, the list must select only the block."""
        obj = self.named_grid()
        bpy.context.scene.list_display_type = 'CONSTANT_MATERIALS'
        edit(obj, lambda: bpy.ops.mesh.extrude_region_move(TRANSFORM_OT_translate={"value": (0, 0, 1)}), near(1, 1))
        for check in (lambda: bpy.ops.list.check_all(),
                      lambda: bpy.ops.list.toggle_multi_selection(item_name="start")):
            obj["multi_selected_items"] = {}
            edit(obj, check, lambda f: False)
            selected = [p for p in obj.data.polygons if p.select]
            self.assertEqual(len(selected), 4)
            self.assertTrue(all(p.center.z == 1 for p in selected))

    def test_clear_names(self):
        obj = self.named_grid()
        set_name(obj, near(3, 3), "finish")
        set_name(obj, near(3, 1), "turbo")
        before = layout(obj)
        obj["multi_selected_items"] = {"finish": True}
        edit(obj, lambda: bpy.ops.list.clear_block_names(), near(1, 1))
        self.assertEqual(list(names(obj)), ["turbo"])
        self.assertEqual(len(obj["multi_selected_items"]), 0)
        edit(obj, lambda: bpy.ops.list.clear_block_names(clear_mode='ALL'))
        self.assertEqual(names(obj), {})
        navigate(obj, near(1, 1))
        self.assertEqual(layout(obj), before)

    def test_deleted_numbers_are_not_reused(self):
        """A new block must not inherit the presets that the editor stores by name."""
        obj = grid(columns=4, rows=2)
        navigate(obj)
        last = max(layout(obj).values())
        center = next(c for c, i in layout(obj).items() if i == last)
        edit(obj, lambda: bpy.ops.mesh.delete(type='FACE'), near(*center))
        navigate(obj)
        edit(obj, lambda: (bpy.ops.mesh.duplicate(), bpy.ops.transform.translate(value=(9, 0, 0))))
        navigate(obj)
        self.assertNotIn(last, layout(obj).values())

    def test_mirror_copies_are_named_after_their_source(self):
        obj = grid(offset=(1, 0, 0))
        obj.modifiers.new("Mirror", 'MIRROR')
        navigate(obj)
        set_name(obj, near(2, 1), "start")
        _, level = export()
        self.assertEqual(len(level), 8)
        self.assertTrue(all(p[0] < 0 for _, points in level["start_001"] for p in points))
        for name in level:
            if not name.endswith("_001"):
                self.assertIn(f"{name}_001", level)

    def test_duplicate_operator(self):
        obj = self.named_grid()
        materials = len(bpy.data.materials)
        for _ in range(2):
            result = edit(obj, lambda: (bpy.ops.list.duplicate_selection(),
                                        bpy.ops.transform.translate(value=(0, 9, 0)))[0],
                          lambda f: near(1, 1)(f) or near(3, 1)(f))
            self.assertEqual(result, {'FINISHED'})
            edit(obj, lambda: bpy.ops.transform.translate(value=(9, 0, 0)), lambda f: f.calc_center_median().y > 5)
        self.assertEqual(len(layout(obj)), 8)
        self.assertEqual(set(names(obj)), {"start", "start_001", "start_002"})
        self.assertEqual(len(bpy.data.materials), materials)


    def test_duplicate_only_touches_the_copies(self):
        def cache(obj):
            data = {k: obj[k] for k in ("quadblock_centers", "triblock_faces", "used_face_indices")}
            data = {k: sorted(v) for k, v in data.items()}
            for key in ("quadblock_faces_map", "triblock_faces_map"):
                data[key] = {k: sorted(v) for k, v in obj[key].items()}
            data["grouped"] = sorted(i for m in obj["quad_group_members"].values() for i in m)
            return data

        duplicate = bpy.ops.list.duplicate_selection
        for stale in (False, True):
            for make, select in ((grid, near(3, 3)), (triblock, lambda f: True)):
                obj = make()
                navigate(obj)
                before, points = layout(obj), origins(obj)
                if stale:
                    obj["used_face_indices"] = [0]
                edit(obj, lambda: (duplicate(), bpy.ops.transform.translate(value=(9, 0, 0))), select)
                after = layout(obj)
                self.assertEqual({c: i for c, i in after.items() if i in before.values()}, before)
                self.assertEqual(len(after), len(before) + 1)
                # The copy is a navigation point even if the original was not
                new = set(after.values()) - set(before.values())
                self.assertEqual(origins(obj), points | new)

                incremental = cache(obj)
                navigate(obj)
                self.assertEqual(layout(obj), after)
                self.assertEqual(cache(obj), incremental)

    def test_selection_tools_find_the_block_of_a_face(self):
        bpy.context.scene.list_display_type = 'VERTEX_GROUPS'
        for make in (grid, triblock):
            obj = make()
            navigate(obj)
            activate(obj)
            mode('EDIT')
            select_faces(obj, lambda f: f.index == 1)
            bpy.ops.navigator.cursor_select_block('EXEC_DEFAULT')
            self.assertEqual(sum(f.select for f in bmesh.from_edit_mesh(obj.data).faces), 4)

            bpy.ops.list.create_block_vertex_groups()
            count = len(obj.vertex_groups)
            select_faces(obj, lambda f: f.index == 1)
            bpy.ops.list.select_list_from_block()
            self.assertEqual(len(obj["multi_selected_items"]), 1)
            obj["multi_selected_items"] = {}
            select_faces(obj, lambda f: f.index == 1)
            bpy.ops.list.clear_block_vertex_groups()
            self.assertEqual(len(obj.vertex_groups), count - 1)
            mode('OBJECT')

    def test_duplicated_piece_has_one_point(self):
        obj = grid()
        navigate(obj, near(1, 1))
        edit(obj, lambda: bpy.ops.list.toggle_block_origin(), near(1, 1))
        edit(obj, lambda: (bpy.ops.list.duplicate_selection(), bpy.ops.transform.translate(value=(9, 0, 0))))
        self.assertEqual(len(layout(obj)), 8)
        self.assertEqual(len(origins(obj)), 1)

    def test_duplicate_after_deleting(self):
        """New elements can fill the gaps of the deleted ones, which moves the indices."""
        obj = grid(columns=6, rows=2)
        navigate(obj)
        activate(obj)
        mode('EDIT')
        select_faces(obj, near(1, 1))
        bpy.ops.mesh.delete(type='FACE')
        select_faces(obj, near(5, 1))
        bpy.ops.list.duplicate_selection()
        bpy.ops.transform.translate(value=(9, 0, 0))
        mode('OBJECT')
        self.assertEqual(set(layout(obj)), {(3, 1), (5, 1), (14, 1)})
        for center, faces in obj["quadblock_faces_map"].items():
            for face in faces:
                self.assertIn(int(center), obj.data.polygons[face].vertices[:])


class ConvertConstantsTest(BlockTestCase):

    def test_convert_keeps_names_and_layout(self):
        obj = BlockMarksTest.ring(self)     # ambiguous: needs its navigation point
        constant_material(obj, "grass_IDstart", "grass", (1, 2, 9, 10), nav=True)
        constant_material(obj, "road_IDfinish", "road", (5, 6, 13, 14))
        bpy.context.scene["constant_material_groups"] = '{"g": ["grass_IDstart", "road_IDfinish"]}'
        _, before = export()
        self.assertTrue({"start", "finish"} <= set(before))

        for attribute in ("ctr_block_id", "ctr_block_center"):     # as in an old file
            obj.data.attributes.remove(obj.data.attributes[attribute])
        del obj.data["ctr_next_block_id"]
        self.assertEqual(edit(obj, lambda: bpy.ops.list.convert_constant_materials()), {'FINISHED'})

        self.assertEqual(set(names(obj)), {"start", "finish"})
        self.assertEqual(len(origins(obj)), 1)
        self.assertEqual([m.name for m in obj.data.materials], ["grass", "road", "sand", "dirt"])
        self.assertNotIn("grass_IDstart", bpy.data.materials)
        self.assertEqual(bpy.context.scene["constant_material_groups"], '{"g": ["start", "finish"]}')
        _, after = export()
        self.assertEqual({n: sorted(m for m, _ in f) for n, f in before.items()},
                         {n: sorted(m for m, _ in f) for n, f in after.items()})

    def test_convert_with_constants_in_the_first_slots(self):
        """Removing slots must not shift the materials of the other faces."""
        obj = grid()
        for polygon in obj.data.polygons:
            polygon.material_index = polygon.index % 4
        constant_material(obj, "sand_ID7", "sand", (0, 1, 4, 5))
        obj.active_material_index = 4
        for _ in range(4):
            bpy.ops.object.material_slot_move(direction='UP')
        expected = [obj.material_slots[p.material_index].name for p in obj.data.polygons]
        expected = [name.replace("_ID7", "") for name in expected]
        edit(obj, lambda: bpy.ops.list.convert_constant_materials())
        self.assertEqual([obj.material_slots[p.material_index].name for p in obj.data.polygons], expected)
        self.assertEqual(names(obj), {"7": (1, 1)})

    def test_convert_keeps_constants_used_by_other_objects(self):
        obj = grid()
        material = constant_material(obj, "grass_ID1", "grass", (0, 1, 4, 5))
        other = grid("Other", offset=(10, 0, 0))
        other.data.materials.append(material)
        activate(obj)
        edit(obj, lambda: bpy.ops.list.convert_constant_materials())
        self.assertIn("grass_ID1", bpy.data.materials)

    def test_convert_creates_missing_base(self):
        obj = grid()
        constant_material(obj, "ice_ID1", "grass", (0, 1, 4, 5))["ctr_original_material"] = "ice"
        edit(obj, lambda: bpy.ops.list.convert_constant_materials())
        self.assertIn("ice", obj.data.materials)
        self.assertIsNone(bpy.data.materials["ice"].get("ctr_block_type"))

    def test_duplicate_block_with_constant_creates_no_materials(self):
        obj = grid()
        constant_material(obj, "grass_ID5", "grass", (0, 1, 4, 5))
        navigate(obj)
        count = len(bpy.data.materials)
        edit(obj, lambda: (bpy.ops.list.duplicate_selection(),
                           bpy.ops.transform.translate(value=(9, 0, 0))), near(1, 1))
        self.assertEqual(len(bpy.data.materials), count)
        _, level = export()
        self.assertEqual(len(level), 5)
        self.assertTrue({"5", "5_001"} <= set(level))


if __name__ == "__main__":
    unittest.main(exit=False)
