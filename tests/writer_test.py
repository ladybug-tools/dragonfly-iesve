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
    assert '46 2\n' in gem_str


def test_non_orthogonal_room_intersection():
    """Test that non-orthogonal Room2Ds in a Building are intersected before translation."""
    # Single 20x10 room adjacent to two 10x10 rooms splitting its y=10 edge at x=10
    pts_r1 = (Point3D(0, 0, 0), Point3D(20, 0, 0),
              Point3D(20, 10, 0), Point3D(0, 10, 0))
    pts_r2 = (Point3D(0, 10, 0), Point3D(10, 10, 0),
              Point3D(10, 20, 0), Point3D(0, 20, 0))
    pts_r3 = (Point3D(10, 10, 0), Point3D(20, 10, 0),
              Point3D(20, 20, 0), Point3D(10, 20, 0))

    def _make_model(angle_deg, angle_tolerance=1.0):
        r1 = Room2D('R1', Face3D(pts_r1), 3, is_ground_contact=True)
        r2 = Room2D('R2', Face3D(pts_r2), 3, is_ground_contact=True)
        r3 = Room2D('R3', Face3D(pts_r3), 3, is_ground_contact=True)
        s1 = Story('S1', [r1, r2, r3])
        bldg = Building('B1', [s1])
        if angle_deg != 0:
            bldg.rotate_xy(angle_deg, Point3D(0, 0, 0))
        return Model('M1', [bldg], tolerance=0.01, angle_tolerance=angle_tolerance)

    # orthogonal model: R1 is NOT intersected (remains 6 faces: 4 walls + floor + ceiling)
    ortho_model = _make_model(0)
    hb_ortho, id_map_ortho = model_to_hb_iesve(ortho_model)
    r1_ortho = hb_ortho.rooms_by_identifier([id_map_ortho['R1']])[0]
    assert len(r1_ortho.faces) == 6

    # rotated beyond model angle_tolerance (0.5 deg > 0.1 deg): IS intersected (7 faces)
    tight_tol_model = _make_model(0.5, angle_tolerance=0.1)
    hb_tight, id_map_tight = model_to_hb_iesve(tight_tol_model)
    r1_tight = hb_tight.rooms_by_identifier([id_map_tight['R1']])[0]
    assert len(r1_tight.faces) == 7

    # clearly non-orthogonal (30 deg): IS intersected and original model is not mutated
    rot_model = _make_model(30, angle_tolerance=1.0)
    hb_rot, id_map_rot = model_to_hb_iesve(rot_model)
    r1_rot = hb_rot.rooms_by_identifier([id_map_rot['R1']])[0]
    assert len(r1_rot.faces) == 7
    assert len(rot_model.buildings[0].unique_stories[0].room_2ds[0]) == 4


def test_non_orthogonal_mixed_and_separate_buildings():
    """Test mixed orthogonal/non-orthogonal rooms and per-building intersection scope."""
    # Building 1: orthogonal wing + rotated non-orthogonal wing on the same elevation
    ortho_1 = Room2D(
        'Ortho_S1',
        Face3D((Point3D(0, 0, 0), Point3D(20, 0, 0),
                Point3D(20, 10, 0), Point3D(0, 10, 0))), 3)
    ortho_2a = Room2D(
        'Ortho_S2A',
        Face3D((Point3D(0, 10, 0), Point3D(10, 10, 0),
                Point3D(10, 20, 0), Point3D(0, 20, 0))), 3)
    ortho_2b = Room2D(
        'Ortho_S2B',
        Face3D((Point3D(10, 10, 0), Point3D(20, 10, 0),
                Point3D(20, 20, 0), Point3D(10, 20, 0))), 3)

    angled_1 = Room2D(
        'Angled_S1',
        Face3D((Point3D(50, 0, 0), Point3D(60, 10, 0),
                Point3D(50, 20, 0), Point3D(40, 10, 0))), 3)
    angled_2a = Room2D(
        'Angled_S2A',
        Face3D((Point3D(60, 10, 0), Point3D(65, 15, 0),
                Point3D(60, 20, 0), Point3D(55, 15, 0))), 3)
    angled_2b = Room2D(
        'Angled_S2B',
        Face3D((Point3D(55, 15, 0), Point3D(60, 20, 0),
                Point3D(55, 25, 0), Point3D(50, 20, 0))), 3)

    bldg1 = Building(
        'Bldg1',
        [Story('B1_S1', [ortho_1, ortho_2a, ortho_2b, angled_1, angled_2a, angled_2b])]
    )

    # Building 2: rotated room whose edge (45,-5)-(65,15) touches Bldg1's Angled_S1
    bldg2_room = Room2D(
        'B2_Angled',
        Face3D((Point3D(65, 15, 0), Point3D(45, -5, 0),
                Point3D(55, -15, 0), Point3D(75, 5, 0))), 3)
    bldg2 = Building('Bldg2', [Story('B2_S1', [bldg2_room])])

    model = Model('MixedModel', [bldg1, bldg2], tolerance=0.01, angle_tolerance=1.0)
    hb_model, id_map = model_to_hb_iesve(model)

    # Orthogonal room in Bldg1 was NOT intersected (still 6 faces)
    hb_ortho = hb_model.rooms_by_identifier([id_map['Ortho_S1']])[0]
    assert len(hb_ortho.faces) == 6
    # Angled room in Bldg1 WAS intersected with adjacent angled rooms (7 faces)
    hb_angled = hb_model.rooms_by_identifier([id_map['Angled_S1']])[0]
    assert len(hb_angled.faces) == 7
    # Single angled room in Bldg2 was NOT intersected with Bldg1 (still 6 faces)
    hb_b2 = hb_model.rooms_by_identifier([id_map['B2_Angled']])[0]
    assert len(hb_b2.faces) == 6


def test_non_orthogonal_preserves_air_boundary_and_merge():
    """Test that intersecting non-orthogonal rooms preserves wall air boundaries and merging."""
    # Story 1 ([0, 3]): two adjacent rooms with an air boundary between them, same zone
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

    # Story 2 ([1.5, 4.5], vertically overlapping Story 1): splits R1 and R2 along y=10
    r3 = Room2D(
        'R3',
        Face3D((Point3D(5, 10, 1.5), Point3D(15, 10, 1.5),
                Point3D(15, 20, 1.5), Point3D(5, 20, 1.5))), 3)
    s2 = Story('S2', [r3])
    bldg = Building('B1', [s1, s2])
    bldg.rotate_xy(30, Point3D(0, 0, 0))
    model = Model('M_AirMerge', [bldg], tolerance=0.01, angle_tolerance=1.0)

    # Without merging: air boundaries between R1 and R2 should be preserved, and R1/R2 split
    hb_model, id_map = model_to_hb_iesve(model, merge_method='None')
    hb_r1 = hb_model.rooms_by_identifier([id_map['R1']])[0]
    hb_r2 = hb_model.rooms_by_identifier([id_map['R2']])[0]
    assert len(hb_r1.faces) == 7
    assert len(hb_r2.faces) == 7
    air_faces = [f for r in (hb_r1, hb_r2) for f in r.faces if f.type.name == 'AirBoundary']
    assert len(air_faces) == 2

    # With merge_method='Zones': R1 and R2 should merge into 1 room (+ R3 = 2 rooms total)
    hb_merged, _ = model_to_hb_iesve(model, merge_method='Zones')
    assert len(hb_merged.rooms) == 2


def test_non_orthogonal_vertical_overlap_grouping():
    """Test that non-orthogonal rooms are intersected separately by vertical overlap group."""
    # Case 1: Stacked stories touching at floor/ceiling (not vertically overlapping)
    # Story 1 ([0, 3]) splits S1_Main at x=5; Story 2 ([3, 6]) splits S2_Main at x=15;
    # Story 3 ([8, 11]) has a vertical gap and a single room.
    s1_main = Room2D(
        'S1_Main',
        Face3D((Point3D(0, 0, 0), Point3D(20, 0, 0),
                Point3D(20, 10, 0), Point3D(0, 10, 0))), 3)
    s1_a = Room2D(
        'S1_A',
        Face3D((Point3D(0, 10, 0), Point3D(5, 10, 0),
                Point3D(5, 20, 0), Point3D(0, 20, 0))), 3)
    s1_b = Room2D(
        'S1_B',
        Face3D((Point3D(5, 10, 0), Point3D(20, 10, 0),
                Point3D(20, 20, 0), Point3D(5, 20, 0))), 3)

    s2_main = Room2D(
        'S2_Main',
        Face3D((Point3D(0, 0, 3), Point3D(20, 0, 3),
                Point3D(20, 10, 3), Point3D(0, 10, 3))), 3)
    s2_a = Room2D(
        'S2_A',
        Face3D((Point3D(0, 10, 3), Point3D(15, 10, 3),
                Point3D(15, 20, 3), Point3D(0, 20, 3))), 3)
    s2_b = Room2D(
        'S2_B',
        Face3D((Point3D(15, 10, 3), Point3D(20, 10, 3),
                Point3D(20, 20, 3), Point3D(15, 20, 3))), 3)

    s3_main = Room2D(
        'S3_Main',
        Face3D((Point3D(0, 0, 8), Point3D(20, 0, 8),
                Point3D(20, 10, 8), Point3D(0, 10, 8))), 3)

    bldg = Building(
        'StackedBldg',
        [Story('S1', [s1_main, s1_a, s1_b]),
         Story('S2', [s2_main, s2_a, s2_b]),
         Story('S3', [s3_main])]
    )
    bldg.rotate_xy(30, Point3D(0, 0, 0))
    model = Model('StackedModel', [bldg], tolerance=0.0001, angle_tolerance=1.0)
    hb_model, id_map = model_to_hb_iesve(model)

    # S1_Main is split ONLY by S1_A/S1_B (7 faces, not 8 from S2_A/S2_B)
    assert len(hb_model.rooms_by_identifier([id_map['S1_Main']])[0].faces) == 7
    # S2_Main is split ONLY by S2_A/S2_B (7 faces, not 8 from S1_A/S1_B)
    assert len(hb_model.rooms_by_identifier([id_map['S2_Main']])[0].faces) == 7
    # S3_Main is in its own group and NOT split (6 faces)
    assert len(hb_model.rooms_by_identifier([id_map['S3_Main']])[0].faces) == 6

    # Case 2: Double-height atrium ([0, 6]) bridges Story 1 ([0, 3]) and Story 2 ([3, 6]),
    # while Story 3 ([6, 9]) remains a separate group.
    atrium = Room2D(
        'Atrium',
        Face3D((Point3D(0, 0, 0), Point3D(20, 0, 0),
                Point3D(20, 10, 0), Point3D(0, 10, 0))), 6)
    s1_long = Room2D(
        'S1_Long',
        Face3D((Point3D(0, 10, 0), Point3D(20, 10, 0),
                Point3D(20, 20, 0), Point3D(0, 20, 0))), 3)
    s2_left = Room2D(
        'S2_Left',
        Face3D((Point3D(0, 10, 3), Point3D(10, 10, 3),
                Point3D(10, 20, 3), Point3D(0, 20, 3))), 3)
    s2_right = Room2D(
        'S2_Right',
        Face3D((Point3D(10, 10, 3), Point3D(20, 10, 3),
                Point3D(20, 20, 3), Point3D(10, 20, 3))), 3)
    s3_top = Room2D(
        'S3_Top',
        Face3D((Point3D(0, 0, 6), Point3D(20, 0, 6),
                Point3D(20, 10, 6), Point3D(0, 10, 6))), 3)

    bldg_bridge = Building(
        'BridgeBldg',
        [Story('BS1', [atrium, s1_long]),
         Story('BS2', [s2_left, s2_right]),
         Story('BS3', [s3_top])]
    )
    bldg_bridge.rotate_xy(30, Point3D(0, 0, 0))
    model_bridge = Model('BridgeModel', [bldg_bridge], tolerance=0.0001, angle_tolerance=1.0)
    hb_bridge, id_map_bridge = model_to_hb_iesve(model_bridge)

    # Atrium is split at (10, 10) by S2_Left/S2_Right (7 faces)
    assert len(hb_bridge.rooms_by_identifier([id_map_bridge['Atrium']])[0].faces) == 7
    # S1_Long is transitively grouped with S2_Left/S2_Right via Atrium (8 faces)
    assert len(hb_bridge.rooms_by_identifier([id_map_bridge['S1_Long']])[0].faces) == 8
    # S3_Top touches Atrium at z=6 without vertical overlap (6 faces)
    assert len(hb_bridge.rooms_by_identifier([id_map_bridge['S3_Top']])[0].faces) == 6

    # Case 3: Tolerance boundary (tol = 0.0001m in meters)
    def _make_overlap_model(ceiling_height):
        lower = Room2D(
            'Lower',
            Face3D((Point3D(0, 0, 0), Point3D(20, 0, 0),
                    Point3D(20, 10, 0), Point3D(0, 10, 0))), ceiling_height)
        upper_a = Room2D(
            'Upper_A',
            Face3D((Point3D(0, 10, 3), Point3D(10, 10, 3),
                    Point3D(10, 20, 3), Point3D(0, 20, 3))), 3)
        upper_b = Room2D(
            'Upper_B',
            Face3D((Point3D(10, 10, 3), Point3D(20, 10, 3),
                    Point3D(20, 20, 3), Point3D(10, 20, 3))), 3)
        b = Building('TolBldg', [Story('TS1', [lower]), Story('TS2', [upper_a, upper_b])])
        b.rotate_xy(30, Point3D(0, 0, 0))
        return Model('TolModel', [b], tolerance=0.0001, angle_tolerance=1.0)

    # Overlap of 0.00005m <= tol (0.0001m): NOT vertically overlapping
    hb_within, id_map_within = model_to_hb_iesve(_make_overlap_model(3.00005))
    assert len(hb_within.rooms_by_identifier([id_map_within['Lower']])[0].faces) == 6

    # Overlap of 0.0005m > tol (0.0001m): vertically overlapping
    hb_beyond, id_map_beyond = model_to_hb_iesve(_make_overlap_model(3.0005))
    assert len(hb_beyond.rooms_by_identifier([id_map_beyond['Lower']])[0].faces) == 7
