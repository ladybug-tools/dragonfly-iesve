# coding: utf-8
"""Write a gem file from a Dragonfly model."""
from __future__ import division

from ladybug_geometry.geometry3d import Polyface3D
from honeybee.units import parse_distance_string
from honeybee.facetype import Floor, RoofCeiling, face_types
from honeybee.room import Room as HBRoom
from dragonfly.room2d import Room2D
from honeybee_iesve.writer import model_to_gem as hb_model_to_gem
from honeybee_iesve.writer import _convert_room_ids


def _has_non_orthogonal_segments(room, tolerance):
    """Check whether a Room2D has any wall segments not orthogonal to XY axes.

    Args:
        room: A dragonfly Room2D object.
        tolerance: The minimum difference between coordinate values at
            which point segments are considered perfectly vertical
            or horizontal.

    Returns:
        True if any wall segment of the Room2D is not orthogonal with the
        XY coordinate system within the angle tolerance; False otherwise.
    """
    for seg in room.floor_segments_2d:
        min_pt, max_pt = seg.min, seg.max
        if max_pt.x - min_pt.x < tolerance or max_pt.y - min_pt.y < tolerance:
            continue
        return True
    return False


def _group_by_vertical_overlap(rooms, room_locs, tolerance):
    """Group Room2Ds according to whether they vertically overlap with one another.

    Two Room2Ds are considered vertically overlapping when the overlap between
    their [floor_elevation, ceiling_elevation] ranges is greater than the
    tolerance. Groups are formed transitively so that a taller room (such as
    a double-height space) bridges all rooms whose vertical ranges it overlaps.

    Args:
        rooms: A list of dragonfly Room2D objects.
        room_locs: A list of (story_index, room_index) tuples corresponding to
            the input rooms.
        tolerance: The minimum vertical overlap distance required for two
            Room2Ds to be considered vertically overlapping.

    Returns:
        A list of (group_rooms, group_locs) tuples, one for each
        vertically-overlapping group of Room2Ds.
    """
    paired = sorted(
        zip(rooms, room_locs),
        key=lambda item: (item[0].floor_elevation, item[0].ceiling_elevation)
    )
    groups = []
    cur_rooms, cur_locs = [], []
    cur_max_ceil = None

    for room, loc in paired:
        if room.ceiling_elevation - room.floor_elevation <= tolerance:
            groups.append(([room], [loc]))
            continue
        if not cur_rooms:
            cur_rooms = [room]
            cur_locs = [loc]
            cur_max_ceil = room.ceiling_elevation
        elif room.floor_elevation < cur_max_ceil - tolerance:
            cur_rooms.append(room)
            cur_locs.append(loc)
            if room.ceiling_elevation > cur_max_ceil:
                cur_max_ceil = room.ceiling_elevation
        else:
            groups.append((cur_rooms, cur_locs))
            cur_rooms = [room]
            cur_locs = [loc]
            cur_max_ceil = room.ceiling_elevation

    if cur_rooms:
        groups.append((cur_rooms, cur_locs))
    return groups


def model_to_hb_iesve(model, use_multiplier=True, exclude_plenums=False, merge_method='None'):
    """Generate a Honeybee Model ready to be translated to IESVE from a Dragonfly Model.

    This method is distinct from the generic ways of translating a dragonfly
    model to honeybee in that adjacencies are only solved when they are necessary
    for representing air boundaries and other custom boundary conditions in IESVE.

    Args:
        model: A dragonfly Model.
        use_multiplier: Boolean to note whether the multipliers on each Building
            story will be passed along to the Room objects or if full geometry
            objects should be written for each repeated story in the
            building. (Default: True).
        exclude_plenums: Boolean to indicate whether ceiling/floor plenum depths
            assigned to Room2Ds should generate distinct 3D Rooms in the
            translation. (Default: False).
        merge_method: An optional text string to describe how the Room2Ds should
            be merged into individual Rooms during the translation. Specifying a
            value here can be an effective way to reduce the number of Room volumes
            in the resulting Model and, ultimately, yield a faster simulation time
            with less results to manage. Note that Room2Ds will only be merged if they
            form a contiguous volume across their solved adjacencies. Otherwise,
            there will be multiple Rooms per zone or story, each with an integer
            added at the end of their identifiers. Choose from the following options:

            * None - No merging of Room2Ds will occur
            * Zones - Room2Ds in the same zone will be merged
            * PlenumZones - Only plenums in the same zone will be merged
            * Stories - Rooms in the same story will be merged
            * PlenumStories - Only plenums in the same story will be merged

    Returns:
        A Honeybee Model derived from the input Dragonfly Model and a dictionary
        of room identifiers mapped to the new IESVE compatible IDs.
    """
    # gather model properties and make a copy of the model to avoid editing the input
    iesve_tol = parse_distance_string('0.0001m', model.units)
    tol = iesve_tol * int(model.tolerance / iesve_tol)
    tol = iesve_tol if tol < iesve_tol else tol
    p_tol = parse_distance_string('0.01m', model.units)
    model = model.duplicate()

    # intersect any Room2Ds with non-orthogonal wall segments across each building
    for bldg in model.buildings:
        # gather all of the rooms that have non-orthogonal wall segments
        non_ortho_rooms, room_locs = [], []
        for s_i, story in enumerate(bldg.unique_stories):
            for r_i, room in enumerate(story.room_2ds):
                if _has_non_orthogonal_segments(room, tol):
                    non_ortho_rooms.append(room)
                    room_locs.append((s_i, r_i))

        if len(non_ortho_rooms) > 1:
            # group the non-orthogonal rooms by vertical overlap
            room_groups = _group_by_vertical_overlap(non_ortho_rooms, room_locs, tol)
            for grp_rooms, grp_locs in room_groups:
                if len(grp_rooms) < 2:
                    continue
                # intersect the non-orthogonal segments of rooms with one another
                int_rooms = Room2D.intersect_adjacency(
                    grp_rooms, tol, non_ortho_only=True
                )
                # update the rooms of each story after intersection
                story_rooms = {}
                for (s_i, r_i), orig_r, new_r in zip(grp_locs, grp_rooms, int_rooms):
                    if len(new_r) != len(orig_r):
                        if s_i not in story_rooms:
                            story_rooms[s_i] = list(bldg.unique_stories[s_i].room_2ds)
                        story_rooms[s_i][r_i] = new_r
                for s_i, rooms in story_rooms.items():
                    story = bldg.unique_stories[s_i]
                    air_segs = [
                        seg for rm in story.room_2ds if rm._air_boundaries is not None
                        for seg, is_ab in zip(rm.floor_segments_2d, rm._air_boundaries)
                        if is_ab
                    ]
                    story.room_2ds = rooms
                    if len(air_segs) != 0 or str(merge_method).lower() != 'none':
                        story.reset_adjacency()
                        for rm in story.room_2ds:
                            rm._air_boundaries = None
                        story.solve_room_2d_adjacency(tol)
                        if len(air_segs) != 0:
                            story.set_adjacent_air_boundary(
                                guide_lines=air_segs, tolerance=tol)

    # convert the model to meters and snap all Room2D vertices to the nearest 0.1mm
    for room in model.room_2ds:
        room.snap_to_grid(tol)

    # translate the model to honeybee
    hb_model = model.to_honeybee(
        'District', use_multiplier=use_multiplier, exclude_plenums=exclude_plenums,
        solve_ceiling_adjacencies=False, merge_method=merge_method,
        enforce_adj=False, enforce_solid=True
    )[0]

    # check if there are ceiling/floor air boundaries to translate or incorrect skylights
    top_f_ids = set(bldg.unique_stories[-1].identifier for bldg in model.buildings)
    cf_air_rooms, skylight_rooms = [], []
    for room in model.room_2ds:
        if not room.has_floor or not room.has_ceiling:
            cf_air_rooms.append(room)
        if room.skylight_parameters is not None and room.parent.identifier not in top_f_ids:
            skylight_rooms.append(room)

    # if any floor/ceiling rooms were found, solve adjacency between them
    if len(cf_air_rooms) != 0:
        room_ids = [r.identifier for r in cf_air_rooms]
        has_floor_ceil = [(r.has_floor, r.has_ceiling) for r in cf_air_rooms]
        hb_rooms = hb_model.rooms_by_identifier(room_ids)
        # intersect the Rooms with one another for matching adjacencies
        HBRoom.intersect_adjacency(hb_rooms, tol, model.angle_tolerance)
        # solve adjacencies between rooms to yield matching air boundaries
        for i, (room_1, fc_1) in enumerate(zip(hb_rooms, has_floor_ceil)):
            try:
                for room_2, fc_2 in zip(hb_rooms[i + 1:], has_floor_ceil[i + 1:]):
                    r1_geo, r2_geo = room_1.geometry, room_2.geometry
                    if not Polyface3D.overlapping_bounding_boxes(r1_geo, r2_geo, tol):
                        continue  # no overlap in bounding box; adjacency impossible
                    for face_1 in room_1._faces:
                        for face_2 in room_2._faces:
                            if face_1.geometry.is_centered_adjacent(face_2.geometry, tol):
                                face_1.remove_sub_faces()
                                face_2.remove_sub_faces()
                                hf_1, hc_1 = fc_1
                                hf_2, hc_2 = fc_2
                                if not hc_1 and not hf_2:
                                    if isinstance(face_1.type, RoofCeiling) and \
                                            isinstance(face_2.type, Floor):
                                        face_1.type = face_types.air_boundary
                                        face_2.type = face_types.air_boundary
                                if not hf_1 and not hc_2:
                                    if isinstance(face_2.type, RoofCeiling) and \
                                            isinstance(face_1.type, Floor):
                                        face_1.type = face_types.air_boundary
                                        face_2.type = face_types.air_boundary
                                break
            except IndexError:
                pass  # we have reached the end of the list of zones

    # remove any skylights that coincide with a floor of a room above
    if len(skylight_rooms) != 0:
        all_floors = [r.floor_geometry for r in model.room_2ds]
        room_ids = [r.identifier for r in skylight_rooms]
        hb_rooms = hb_model.rooms_by_identifier(room_ids)
        for hb_room in hb_rooms:
            for roof in hb_room.roof_ceilings:
                if roof.has_sub_faces and roof.geometry.is_horizontal(tol):
                    correct_sf, z_val = [], roof.geometry.center.z
                    rel_floors = [f for f in all_floors if z_val - f.min.z < tol]
                    for sf in roof.sub_faces:
                        s_pt = sf.center if sf.geometry.is_convex else \
                            sf.geometry.pole_of_inaccessibility(p_tol)
                        for r_face in rel_floors:
                            if r_face.is_point_on_face(s_pt, tol):
                                break
                        else:
                            correct_sf.append(sf)
                    if len(correct_sf) != len(roof.sub_faces):
                        roof.remove_sub_faces()
                        roof.add_sub_faces(correct_sf)

    # ensure model has identifiers that are acceptable for GEM
    id_mapper = _convert_room_ids(hb_model)

    return hb_model, id_mapper


def model_to_gem(
    model, project_info=None,
    use_multiplier=True, exclude_plenums=False, merge_method='None'
):
    """Generate an IES GEM string from a Dragonfly Model.

    Args:
        model: A dragonfly Model.
        project_info: An optional ladybug ProjectInfo object that describes criteria
            about the project site. When specified, this will result in the location
            and north_angle written into the GEM. (Default: None).
        use_multiplier: Boolean to note whether the multipliers on each Building
            story will be passed along to the Room objects or if full geometry
            objects should be written for each repeated story in the
            building. (Default: True).
        exclude_plenums: Boolean to indicate whether ceiling/floor plenum depths
            assigned to Room2Ds should generate distinct 3D Rooms in the
            translation. (Default: False).
        merge_method: An optional text string to describe how the Room2Ds should
            be merged into individual Rooms during the translation. Specifying a
            value here can be an effective way to reduce the number of Room volumes
            in the resulting Model and, ultimately, yield a faster simulation time
            with less results to manage. Note that Room2Ds will only be merged if they
            form a contiguous volume across their solved adjacencies. Otherwise,
            there will be multiple Rooms per zone or story, each with an integer
            added at the end of their identifiers. Choose from the following options:

            * None - No merging of Room2Ds will occur
            * Zones - Room2Ds in the same zone will be merged
            * PlenumZones - Only plenums in the same zone will be merged
            * Stories - Rooms in the same story will be merged
            * PlenumStories - Only plenums in the same story will be merged

    Returns:
        Text string for the file contents of a GEM file.
    """
    # translate the model to honeybee
    hb_model, _ = model_to_hb_iesve(
        model, use_multiplier=use_multiplier, exclude_plenums=exclude_plenums,
        merge_method=merge_method
    )

    # return the honeybee model translated to GEM
    return hb_model_to_gem(hb_model, project_info=project_info, convert_room_ids=False)
