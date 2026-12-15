"""Test the translators for geometry to Gem."""
from ladybug_geometry.geometry3d import Point3D, Face3D
from dragonfly.model import Model
from dragonfly.building import Building
from dragonfly.story import Story
from dragonfly.room2d import Room2D
from dragonfly.roof import RoofSpecification
from dragonfly.windowparameter import SimpleWindowRatio

from dragonfly_iesve.writer import model_to_hb_iesve, model_to_gem


def test_model_to_inp():
    """Test translating a Dragonfly Model to an inp file."""
    # Crate an input Model
    pts1 = (Point3D(0, 0, 0), Point3D(10, 0, 0),
            Point3D(10, 10, 0), Point3D(0, 10, 0))
    pts2 = (Point3D(10, 0, 0), Point3D(20, 0, 0),
            Point3D(20, 10, 0), Point3D(10, 10, 0))
    pts3 = (Point3D(0, 0, 3.25), Point3D(20, 0, 3.25),
            Point3D(20, 5, 5), Point3D(0, 5, 5))
    pts4 = (Point3D(0, 5, 5), Point3D(20, 5, 5),
            Point3D(20, 10, 3.25), Point3D(0, 10, 3.25))
    room2d_full = Room2D(
        'R1-full', floor_geometry=Face3D(pts1), floor_to_ceiling_height=4,
        is_ground_contact=True, is_top_exposed=True)
    room2d_plenum = Room2D(
        'R2-plenum', floor_geometry=Face3D(pts2), floor_to_ceiling_height=4,
        is_ground_contact=True, is_top_exposed=True)
    room2d_plenum.ceiling_plenum_depth = 1.0
    roof = RoofSpecification([Face3D(pts3), Face3D(pts4)])
    story = Story('S1', [room2d_full, room2d_plenum])
    story.roof = roof
    story.solve_room_2d_adjacency(0.01)
    story.set_outdoor_window_parameters(SimpleWindowRatio(0.4))
    building = Building('Office_Building_1234', [story])
    model = Model('NewDevelopment1', [building])

    # create the INP string for the model
    gem_str = model_to_gem(model)
    assert len(gem_str) > 1000


def test_vertical_air_boundary():
    """Test the translation of a Model to GEM with a vertical air boundary."""
    input_df_model = './tests/assets/vertical_connection.dfjson'
    model = Model.from_file(input_df_model)
    gem_str = model_to_gem(model)
    print(gem_str)

    assert '48 2\n' in gem_str


def test_non_orthogonal_room_intersection():
    """Test that non-orthogonal Room2Ds in a Building are intersected before translation."""
    # Story 1: single 20x10 room; Story 2: two 10x10 rooms splitting the 20m edges
    pts_s1 = (Point3D(0, 0, 0), Point3D(20, 0, 0),
              Point3D(20, 10, 0), Point3D(0, 10, 0))
    pts_s2_a = (Point3D(0, 0, 3), Point3D(10, 0, 3),
                Point3D(10, 10, 3), Point3D(0, 10, 3))
    pts_s2_b = (Point3D(10, 0, 3), Point3D(20, 0, 3),
                Point3D(20, 10, 3), Point3D(10, 10, 3))

    def _make_model(angle_deg, angle_tolerance=1.0):
        r1 = Room2D('R1', Face3D(pts_s1), 3, is_ground_contact=True)
        r2 = Room2D('R2', Face3D(pts_s2_a), 3, is_top_exposed=True)
        r3 = Room2D('R3', Face3D(pts_s2_b), 3, is_top_exposed=True)
        s1 = Story('S1', [r1])
        s2 = Story('S2', [r2, r3])
        s2.solve_room_2d_adjacency(0.01)
        bldg = Building('B1', [s1, s2])
        if angle_deg != 0:
            bldg.rotate_xy(angle_deg, Point3D(0, 0, 0))
        return Model('M1', [bldg], tolerance=0.01, angle_tolerance=angle_tolerance)

    # orthogonal model: R1 is NOT intersected (remains 6 faces: 4 walls + floor + ceiling)
    ortho_model = _make_model(0)
    hb_ortho, id_map_ortho = model_to_hb_iesve(ortho_model)
    r1_ortho = hb_ortho.rooms_by_identifier([id_map_ortho['R1']])[0]
    assert len(r1_ortho.faces) == 6

    # rotated beyond model angle_tolerance (0.5 deg > 0.1 deg): IS intersected (8 faces)
    tight_tol_model = _make_model(0.5, angle_tolerance=0.1)
    hb_tight, id_map_tight = model_to_hb_iesve(tight_tol_model)
    r1_tight = hb_tight.rooms_by_identifier([id_map_tight['R1']])[0]
    assert len(r1_tight.faces) == 8

    # clearly non-orthogonal (30 deg): IS intersected and original model is not mutated
    rot_model = _make_model(30, angle_tolerance=1.0)
    hb_rot, id_map_rot = model_to_hb_iesve(rot_model)
    r1_rot = hb_rot.rooms_by_identifier([id_map_rot['R1']])[0]
    assert len(r1_rot.faces) == 8
    assert len(rot_model.buildings[0].unique_stories[0].room_2ds[0]) == 4


def test_non_orthogonal_mixed_and_separate_buildings():
    """Test mixed orthogonal/non-orthogonal rooms and per-building intersection scope."""
    # Building 1: orthogonal wing + rotated non-orthogonal wing across 2 stories
    ortho_s1 = Room2D(
        'Ortho_S1',
        Face3D((Point3D(0, 0, 0), Point3D(20, 0, 0),
                Point3D(20, 10, 0), Point3D(0, 10, 0))), 3)
    ortho_s2_a = Room2D(
        'Ortho_S2A',
        Face3D((Point3D(0, 0, 3), Point3D(10, 0, 3),
                Point3D(10, 10, 3), Point3D(0, 10, 3))), 3)
    ortho_s2_b = Room2D(
        'Ortho_S2B',
        Face3D((Point3D(10, 0, 3), Point3D(20, 0, 3),
                Point3D(20, 10, 3), Point3D(10, 10, 3))), 3)

    angled_s1 = Room2D(
        'Angled_S1',
        Face3D((Point3D(50, 0, 0), Point3D(60, 10, 0),
                Point3D(50, 20, 0), Point3D(40, 10, 0))), 3)
    angled_s2_a = Room2D(
        'Angled_S2A',
        Face3D((Point3D(50, 0, 3), Point3D(55, 5, 3),
                Point3D(45, 15, 3), Point3D(40, 10, 3))), 3)
    angled_s2_b = Room2D(
        'Angled_S2B',
        Face3D((Point3D(55, 5, 3), Point3D(60, 10, 3),
                Point3D(50, 20, 3), Point3D(45, 15, 3))), 3)

    bldg1 = Building(
        'Bldg1',
        [Story('B1_S1', [ortho_s1, angled_s1]),
         Story('B1_S2', [ortho_s2_a, ortho_s2_b, angled_s2_a, angled_s2_b])]
    )

    # Building 2: single rotated room touching Bldg1's Angled_S1 edge at z=0
    bldg2_room = Room2D(
        'B2_Angled',
        Face3D((Point3D(60, 10, 0), Point3D(50, 0, 0),
                Point3D(60, -10, 0), Point3D(70, 0, 0))), 3)
    bldg2 = Building('Bldg2', [Story('B2_S1', [bldg2_room])])

    model = Model('MixedModel', [bldg1, bldg2], tolerance=0.01, angle_tolerance=1.0)
    hb_model, id_map = model_to_hb_iesve(model)

    # Orthogonal room in Bldg1 was NOT intersected (still 6 faces)
    hb_ortho = hb_model.rooms_by_identifier([id_map['Ortho_S1']])[0]
    assert len(hb_ortho.faces) == 6
    # Angled room in Bldg1 WAS intersected with Story 2 angled rooms (8 faces)
    hb_angled = hb_model.rooms_by_identifier([id_map['Angled_S1']])[0]
    assert len(hb_angled.faces) == 8
    # Single angled room in Bldg2 was NOT intersected with Bldg1 (still 6 faces)
    hb_b2 = hb_model.rooms_by_identifier([id_map['B2_Angled']])[0]
    assert len(hb_b2.faces) == 6


def test_non_orthogonal_preserves_air_boundary_and_merge():
    """Test that intersecting non-orthogonal rooms preserves wall air boundaries and merging."""
    # Story 1: two adjacent rooms with an air boundary between them, same zone
    r1 = Room2D(
        'R1',
        Face3D((Point3D(0, 0, 0), Point3D(10, 0, 0),
                Point3D(10, 10, 0), Point3D(0, 10, 0))), 3)
    r2 = Room2D(
        'R2',
        Face3D((Point3D(10, 0, 0), Point3D(20, 0, 0),
                Point3D(20, 10, 0), Point3D(10, 10, 0))), 3)
    r1.zone = 'Z1'
    r2.zone = 'Z1'
    s1 = Story('S1', [r1, r2])
    s1.solve_room_2d_adjacency(0.01)
    s1.set_adjacent_air_boundary(tolerance=0.01)

    # Story 2: room whose vertices split R1 and R2 along their y=0 and y=10 edges
    r3 = Room2D(
        'R3',
        Face3D((Point3D(5, 0, 3), Point3D(15, 0, 3),
                Point3D(15, 10, 3), Point3D(5, 10, 3))), 3)
    s2 = Story('S2', [r3])
    bldg = Building('B1', [s1, s2])
    bldg.rotate_xy(30, Point3D(0, 0, 0))
    model = Model('M_AirMerge', [bldg], tolerance=0.01, angle_tolerance=1.0)

    # Without merging: air boundaries between R1 and R2 should be preserved, and R1/R2 split
    hb_model, id_map = model_to_hb_iesve(model, merge_method='None')
    hb_r1 = hb_model.rooms_by_identifier([id_map['R1']])[0]
    hb_r2 = hb_model.rooms_by_identifier([id_map['R2']])[0]
    assert len(hb_r1.faces) == 8
    assert len(hb_r2.faces) == 8
    air_faces = [f for r in (hb_r1, hb_r2) for f in r.faces if f.type.name == 'AirBoundary']
    assert len(air_faces) == 2

    # With merge_method='Zones': R1 and R2 should merge into 1 room (+ R3 = 2 rooms total)
    hb_merged, _ = model_to_hb_iesve(model, merge_method='Zones')
    assert len(hb_merged.rooms) == 2
