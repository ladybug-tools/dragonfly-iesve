# coding=utf-8
"""Model IES-VE Properties."""
from honeybee.units import parse_distance_string


class ModelIesveProperties(object):
    """IES-VE Properties for Dragonfly Model.

    Args:
        host: A dragonfly_core Model object that hosts these properties.

    Properties:
        * host
    """

    def __init__(self, host):
        """Initialize ModelIesveProperties."""
        self._host = host

    @property
    def host(self):
        """Get the Model object hosting these properties."""
        return self._host

    def check_for_extension(self, raise_exception=True, detailed=False):
        """Check that the Model is valid for IES-VE simulation.

        This process includes all relevant dragonfly-core checks as well as checks
        that apply only for IES-VE.

        Args:
            raise_exception: Boolean to note whether a ValueError should be raised
                if any errors are found. If False, this method will simply
                return a text string with all errors that were found. (Default: True).
            detailed: Boolean for whether the returned object is a detailed list of
                dicts with error info or a string with a message. (Default: False).

        Returns:
            A text string with all errors that were found or a list if detailed is True.
            This string (or list) will be empty if no errors were found.
        """
        # set up defaults to ensure the method runs correctly
        detailed = False if raise_exception else detailed
        msgs = []
        tol = self.host.tolerance
        ang_tol = self.host.angle_tolerance
        i_tol = parse_distance_string('0.1mm', self.host.units)

        # perform checks for duplicate identifiers, which might mess with other checks
        msgs.append(self.host.check_all_duplicate_identifiers(False, detailed))

        # perform checks for key dragonfly model schema rules
        msgs.append(self.host.check_degenerate_room_2ds(tol, False, detailed))
        msgs.append(self.check_degenerate_wall_segments(tol, False, detailed))
        msgs.append(self.host.check_self_intersecting_room_2ds(tol, False, detailed))
        msgs.append(self.host.check_plenum_depths(tol, False, detailed))
        msgs.append(self.host.check_window_parameters_valid(tol, False, detailed))
        msgs.append(self.host.check_no_room2d_overlaps(i_tol, False, detailed))
        msgs.append(self.host.check_collisions_between_stories(tol, False, detailed))
        msgs.append(self.host.check_roofs_above_rooms(tol, False, detailed))
        msgs.append(self.host.check_room2d_floor_heights_valid(False, detailed))
        msgs.append(self.host.check_all_room3d(tol, ang_tol, False, detailed))

        # output a final report of errors or raise an exception
        full_msgs = [msg for msg in msgs if msg]
        if detailed:
            return [m for msg in full_msgs for m in msg]
        full_msg = '\n'.join(full_msgs)
        if raise_exception and len(full_msgs) != 0:
            raise ValueError(full_msg)
        return full_msg

    def check_degenerate_wall_segments(
        self, tolerance=None, raise_exception=True, detailed=False
    ):
        """Check that Room2Ds do not have walls between model tolerance and 1mm in length.

        Args:
            tolerance: The minimum difference between the coordinate values of two
                vertices at which they can be considered equivalent. If None, the
                Model tolerance will be used. (Default: None).
            raise_exception: Boolean to note whether a ValueError should be raised
                if there are degenerate wall segments. (Default: True).
            detailed: Boolean for whether the returned object is a detailed list of
                dicts with error info or a string with a message. (Default: False).

        Returns:
            A string with the message or a list with a dictionary if detailed is True.
        """
        tolerance = self.host.tolerance if tolerance is None else tolerance
        detailed = False if raise_exception else detailed
        msgs = []
        iesve_tol = parse_distance_string('1cm', self.host.units)
        if tolerance < iesve_tol:
            for room in self.host.room_2ds:
                msg = self._check_degenerate_walls(room, tolerance, False, detailed)
                if detailed:
                    msgs.extend(msg)
                elif msg != '':
                    msgs.append(msg)
        if detailed:
            return msgs
        full_msg = '\n'.join(msgs)
        if raise_exception and len(msgs) != 0:
            raise ValueError(full_msg)
        return full_msg

    def _check_degenerate_walls(
        self, room, tolerance=0.0001, raise_exception=True, detailed=False
    ):
        """Check whether the Room2D has degenerate walls.

        Args:
            tolerance: The minimum difference between the coordinate values of two
                vertices at which they can be considered equivalent. (Default: 0.0001,
                suitable for objects in meters).
            raise_exception: Boolean to note whether a ValueError should be raised
                if there are degenerate wall segments. (Default: True).
            detailed: Boolean for whether the returned object is a detailed list of
                dicts with error info or a string with a message. (Default: False).

        Returns:
            A string with the message or a list with a dictionary if detailed is True.
        """
        # count the number of degenerate walls
        iesve_tol = parse_distance_string('1cm', self.host.units)
        degenerate_walls = []
        for seg in room.floor_segments:
            if tolerance < seg.length < iesve_tol:
                degenerate_walls.append(seg)
        # report the error if any were found
        if len(degenerate_walls) != 0:
            if len(degenerate_walls) > 1:
                plural, p_verb = 's', 'are'
            else:
                plural, p_verb = '', 'is'
            msg = 'Room "{}" has {} wall{} that {} smaller than the IESVE adjacency ' \
                'tolerance (10 mm).\nThis is may cause cases of intersecting rooms ' \
                'during adjacency solving.'.format(
                    room.display_name, len(degenerate_walls), plural, p_verb
                )
            if raise_exception:
                raise ValueError(msg)
            full_msg = room._validation_message_child(
                msg, room, detailed, '040101',
                error_type='Tiny Wall Geometry'
            )
            if detailed:
                full_msg['helper_geometry'] = [seg.to_dict() for seg in degenerate_walls]
                return [full_msg]
            if raise_exception:
                raise ValueError(full_msg)
            return full_msg
        return [] if detailed else ''

    def to_dict(self):
        """Return Model IES-VE properties as a dictionary."""
        return {'iesve': {'type': 'ModelIesveProperties'}}

    def apply_properties_from_dict(self, data):
        """Apply the IES-VE properties of a dictionary to the host Model of this object.

        Args:
            data: A dictionary representation of an entire dragonfly-core Model.
                Note that this dictionary must have ModelIesveProperties in order
                for this method to successfully apply the IESVE properties.
        """
        assert 'iesve' in data['properties'], \
            'Dictionary possesses no ModelIesveProperties.'

    def ToString(self):
        return self.__repr__()

    def __repr__(self):
        return 'Model IESVE Properties: [host: {}]'.format(self.host.display_name)
