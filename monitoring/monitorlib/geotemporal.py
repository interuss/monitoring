from __future__ import annotations

import math
from datetime import datetime, timedelta

import s2sphere as s2sphere
from implicitdict import ImplicitDict, Optional, StringBasedTimeDelta
from shapely import geometry
from uas_standards.astm.f3548.v21 import api as f3548v21
from uas_standards.interuss.automated_testing.flight_planning.v1 import api as fp_api
from uas_standards.interuss.automated_testing.geospatial_map.v1 import (
    api as geospatial_map_api,
)
from uas_standards.interuss.automated_testing.scd.v1 import api as interuss_scd_api

from monitoring.monitorlib import geo
from monitoring.monitorlib.geo import (
    Altitude,
    AltitudeDatum,
    Circle,
    DistanceUnits,
    LatLngPoint,
    Polygon,
    Transformation,
    Volume3D,
)
from monitoring.monitorlib.prism import Prism
from monitoring.monitorlib.temporal import (
    TestTime,
    TestTimeContext,
    Time,
)

TIME_TOLERANCE = timedelta(milliseconds=10)


class Volume4DTemplate(ImplicitDict):
    outline_polygon: Optional[Polygon] = None
    """Polygonal 2D outline/footprint of the specified area.  May not be defined if outline_circle is defined."""

    outline_circle: Optional[Circle] = None
    """Circular outline/footprint of the specified area.  May not be defined if outline_polygon is defined."""

    start_time: Optional[TestTime] = None
    """The time at which the virtual user may start using the specified geospatial area for their flight.  May not be defined if duration and end_time are defined."""

    end_time: Optional[TestTime] = None
    """The time at which the virtual user will be finished using the specified geospatial area for their flight.  May not be defined if duration and start_time are defined."""

    duration: Optional[StringBasedTimeDelta] = None
    """If only one of start_time and end_time is specified, then the other time should be separated from the specified time by this amount.  May not be defined in both start_time and end_time are defined."""

    altitude_lower: Optional[Altitude] = None
    """The minimum altitude at which the virtual user will fly while using this volume for their flight."""

    altitude_upper: Optional[Altitude] = None
    """The maximum altitude at which the virtual user will fly while using this volume for their flight."""

    transformations: Optional[list[Transformation]] = None
    """If specified, transform this volume according to these transformations in order."""

    def _get_volume(self) -> Volume3D:
        kwargs = {}
        if self.outline_circle is not None:
            kwargs["outline_circle"] = self.outline_circle
        if self.outline_polygon is not None:
            kwargs["outline_polygon"] = self.outline_polygon
        if self.altitude_lower is not None:
            kwargs["altitude_lower"] = self.altitude_lower
        if self.altitude_upper is not None:
            kwargs["altitude_upper"] = self.altitude_upper
        return Volume3D(**kwargs)

    def resolve_3d(self) -> Volume3D:
        """Resolve Volume4DTemplate into concrete Volume3D."""
        result = self._get_volume()
        if self.transformations:
            for xform in self.transformations:
                result = result.transform(xform)
        return result

    def resolve_times(
        self, context: TestTimeContext
    ) -> tuple[Time | None, Time | None]:
        """Resolve Volume4DTemplate into concrete temporal bounds (start, end)"""
        if self.start_time is not None:
            time_start = self.start_time.resolve(context)
        else:
            time_start = None

        if self.end_time is not None:
            time_end = self.end_time.resolve(context)
        else:
            time_end = None

        if self.duration is not None:
            if time_start is not None and time_end is not None:
                raise ValueError(
                    "A Volume4DTemplate may not specify time_start, time_end, and duration as this over-determines the time span"
                )
            if time_start is None and time_end is None:
                raise ValueError(
                    "A Volume4DTemplate may not specify duration without either time_start or time_end as this under-determines the time span"
                )
            if time_start is None:
                time_start = Time(time_end.datetime - self.duration.timedelta)
            if time_end is None:
                time_end = Time(time_start.datetime + self.duration.timedelta)

        return time_start, time_end

    def resolve(self, context: TestTimeContext) -> Volume4D:
        """Resolve Volume4DTemplate into concrete Volume4D."""
        volume = self.resolve_3d()

        # Make 4D volume
        kwargs = {"volume": volume}

        time_start, time_end = self.resolve_times(context)

        if time_start is not None:
            kwargs["time_start"] = time_start
        if time_end is not None:
            kwargs["time_end"] = time_end

        return Volume4D(**kwargs)


class Volume4D(ImplicitDict):
    """Generic representation of a 4D volume, usable across multiple standards and formats."""

    volume: Volume3D
    time_start: Optional[Time] = None
    time_end: Optional[Time] = None

    def to_prism(self, origin: s2sphere.LatLng) -> Prism:
        """Project this bounded volume into local meters from the given origin.

        Circular footprints are approximated by polygons. Altitudes must be
        specified in WGS84 meters.
        """
        volume = self.volume
        if volume.outline_circle:
            circle = volume.outline_circle
            center = geo.flatten(origin, circle.center.as_s2sphere())
            footprint = geometry.Point(*center).buffer(
                circle.radius.in_meters(), quad_segs=32
            )
        elif volume.outline_polygon:
            footprint = geometry.Polygon(
                [
                    geo.flatten(origin, vertex.as_s2sphere())
                    for vertex in volume.outline_polygon.vertices
                ]
            )
        else:
            raise ValueError("Volume has no horizontal outline")

        lower = volume.altitude_lower_wgs84_m()
        upper = volume.altitude_upper_wgs84_m()
        if footprint.is_empty or not footprint.is_valid or lower > upper:
            raise ValueError("Volume has invalid spatial bounds")
        if not self.time_start or not self.time_end:
            raise ValueError("Volume must be bounded in time")
        start, end = self.time_start.datetime, self.time_end.datetime
        if start >= end:
            raise ValueError("Volume must have positive duration")
        return Prism(
            footprint=footprint, lower=lower, upper=upper, start=start, end=end
        )

    def is_equivalent(
        self,
        other: Volume4D,
        *,
        time_tolerance: timedelta = TIME_TOLERANCE,
    ) -> bool:
        if not self.volume.is_equivalent(other.volume):
            return False

        if (self.time_start is None) != (other.time_start is None):
            return False
        if self.time_start and other.time_start:
            if (
                abs(self.time_start.datetime - other.time_start.datetime)
                > time_tolerance
            ):
                return False

        if (self.time_end is None) != (other.time_end is None):
            return False
        if self.time_end and other.time_end:
            if abs(self.time_end.datetime - other.time_end.datetime) > time_tolerance:
                return False

        return True

    def offset_time(self, dt: timedelta) -> Volume4D:
        kwargs = {"volume": self.volume}
        if self.time_start:
            kwargs["time_start"] = self.time_start.offset(dt)
        if self.time_end:
            kwargs["time_end"] = self.time_end.offset(dt)
        return Volume4D(**kwargs)

    def transform(self, transformation: Transformation) -> Volume4D:
        kwargs = {k: v for k, v in self.items() if v is not None}
        kwargs["volume"] = self.volume.transform(transformation)
        return Volume4D(**kwargs)

    def intersects_vol4(self, vol4_2: Volume4D) -> bool:
        vol4_1 = self
        if vol4_1.time_end.datetime < vol4_2.time_start.datetime:
            return False
        if vol4_1.time_start.datetime > vol4_2.time_end.datetime:
            return False
        return self.volume.intersects_vol3(vol4_2.volume)

    @property
    def rect_bounds(self) -> s2sphere.LatLngRect:
        lat_min = 90
        lat_max = -90
        lng_min = 360
        lng_max = -360
        if self.volume.outline_polygon:
            for v in self.volume.outline_polygon.vertices:
                lat_min = min(lat_min, v.lat)
                lat_max = max(lat_max, v.lat)
                lng_min = min(lng_min, v.lng)
                lng_max = max(lng_max, v.lng)
        if self.volume.outline_circle:
            circle = self.volume.outline_circle
            if circle.radius.units != "M":
                raise NotImplementedError(
                    f"Unsupported circle radius units: {circle.radius.units}"
                )
            lat_radius = 360 * circle.radius.value / geo.EARTH_CIRCUMFERENCE_M
            lng_radius = (
                360
                * circle.radius.value
                / (geo.EARTH_CIRCUMFERENCE_M * math.cos(math.radians(lat_radius)))
            )
            lat_min = min(lat_min, circle.center.lat - lat_radius)
            lat_max = max(lat_max, circle.center.lat + lat_radius)
            lng_min = min(lng_min, circle.center.lng - lng_radius)
            lng_max = max(lng_max, circle.center.lng + lng_radius)
        p1 = s2sphere.LatLng.from_degrees(lat_min, lng_min)
        p2 = s2sphere.LatLng.from_degrees(lat_max, lng_max)
        return s2sphere.LatLngRect.from_point_pair(p1, p2)

    @staticmethod
    def from_values(
        t0: datetime | None = None,
        t1: datetime | None = None,
        alt0: float | None = None,
        alt1: float | None = None,
        circle: Circle | None = None,
        polygon: Polygon | None = None,
    ) -> Volume4D:
        kwargs = dict()
        if circle is not None:
            kwargs["outline_circle"] = circle
        if polygon is not None:
            kwargs["outline_polygon"] = polygon
        if alt0 is not None:
            kwargs["altitude_lower"] = Altitude.w84m(alt0)
        if alt1 is not None:
            kwargs["altitude_upper"] = Altitude.w84m(alt1)
        vol3 = Volume3D(**kwargs)
        kwargs = {"volume": vol3}
        if t0 is not None:
            kwargs["time_start"] = Time(t0)
        if t1 is not None:
            kwargs["time_end"] = Time(t1)
        return Volume4D(**kwargs)

    @staticmethod
    def from_f3548v21(vol: f3548v21.Volume4D) -> Volume4D:
        if not isinstance(vol, f3548v21.Volume4D) and isinstance(vol, dict):
            vol = ImplicitDict.parse(vol, f3548v21.Volume4D)
        kwargs = {"volume": Volume3D.from_f3548v21(vol.volume)}
        if vol.time_start:
            kwargs["time_start"] = Time(vol.time_start.value)
        if vol.time_end:
            kwargs["time_end"] = Time(vol.time_end.value)
        return Volume4D(**kwargs)

    @staticmethod
    def from_interuss_scd_api(vol: interuss_scd_api.Volume4D) -> Volume4D:
        # InterUSS SCD API is field-compatible with ASTM F3548-21
        return Volume4D.from_f3548v21(vol)

    def to_f3548v21(self) -> f3548v21.Volume4D:
        kwargs = {"volume": self.volume.to_f3548v21()}
        if self.time_start:
            kwargs["time_start"] = self.time_start.to_f3548v21()
        if self.time_end:
            kwargs["time_end"] = self.time_end.to_f3548v21()
        return f3548v21.Volume4D(**kwargs)

    def to_interuss_scd_api(self) -> interuss_scd_api.Volume4D:
        # InterUSS SCD API is field-compatible with ASTM F3548-21
        return ImplicitDict.parse(self.to_f3548v21(), interuss_scd_api.Volume4D)

    @staticmethod
    def from_flight_planning_api(vol: fp_api.Volume4D):
        if vol.time_start:
            t_start = Time(vol.time_start.value)
        else:
            t_start = None
        if vol.time_end:
            t_end = Time(vol.time_end.value)
        else:
            t_end = None
        return Volume4D(
            volume=Volume3D.from_flight_planning_api(vol.volume),
            time_start=t_start,
            time_end=t_end,
        )

    def to_flight_planning_api(self) -> fp_api.Volume4D:
        kwargs = {"volume": self.volume.to_flight_planning_api()}
        if self.time_start:
            kwargs["time_start"] = fp_api.Time(value=self.time_start)
        if self.time_end:
            kwargs["time_end"] = fp_api.Time(value=self.time_end)
        return fp_api.Volume4D(**kwargs)

    def to_geospatial_map_api(self) -> geospatial_map_api.Volume4D:
        kwargs = {"volume": self.volume.to_geospatial_map_api()}
        if self.time_start:
            kwargs["time_start"] = geospatial_map_api.Time(value=self.time_start)
        if self.time_end:
            kwargs["time_end"] = geospatial_map_api.Time(value=self.time_end)
        return geospatial_map_api.Volume4D(**kwargs)


class Volume4DCollection(list[Volume4D]):
    def to_prisms(self, origin: s2sphere.LatLng) -> list[Prism]:
        """Project all volumes relative to a shared origin in collection order."""
        return [volume.to_prism(origin) for volume in self]

    def __add__(self, other):
        if isinstance(other, Volume4D):
            full_list = []
            full_list.extend(self)
            full_list.append(other)
            return Volume4DCollection(full_list)
        elif isinstance(other, Volume4DCollection):
            full_list = []
            full_list.extend(self)
            full_list.extend(other)
            return Volume4DCollection(full_list)
        else:
            raise NotImplementedError(
                f"Cannot add {type(other).__name__} to {type(self).__name__}"
            )

    def __iadd__(self, other):
        if isinstance(other, Volume4D):
            self.append(other)
        elif isinstance(other, Volume4DCollection):
            self.extend(other)
        else:
            raise NotImplementedError(
                f"Cannot iadd {type(other).__name__} to {type(self).__name__}"
            )

    def is_equivalent(
        self,
        other: Volume4DCollection,
        *,
        time_tolerance: timedelta = TIME_TOLERANCE,
    ) -> bool:
        if len(self) != len(other):
            return False

        # different order is acceptable
        other_copy = list(other)
        for vol in self:
            found = False
            for i, other_vol in enumerate(other_copy):
                if vol.is_equivalent(other_vol, time_tolerance=time_tolerance):
                    other_copy.pop(i)
                    found = True
                    break
            if not found:
                return False
        return True

    @property
    def time_start(self) -> Time | None:
        return (
            Time(min(v.time_start.datetime for v in self))
            if all(v.time_start for v in self)
            else None
        )

    @property
    def time_start_not_none(self) -> Time:
        t = self.time_start
        if t is None:
            raise ValueError("Start times of all volumes must be defined")
        return t

    @property
    def time_end(self) -> Time | None:
        return (
            Time(max(v.time_end.datetime for v in self))
            if all(v.time_end for v in self)
            else None
        )

    @property
    def time_end_not_none(self) -> Time:
        t = self.time_end
        if t is None:
            raise ValueError("End times of all volumes must be defined")
        return t

    @property
    def altitude_lower(self) -> Altitude | None:
        return Altitude(
            value=min(v.volume.altitude_lower_wgs84_m() for v in self)
            if all(v.volume.altitude_lower_wgs84_m() is not None for v in self)
            else None,
            reference=AltitudeDatum.W84,
            units=DistanceUnits.M,
        )

    @property
    def altitude_lower_not_none(self) -> Altitude:
        alt = self.altitude_lower
        if alt is None:
            raise ValueError("Lower altitudes of all volumes must be defined")
        return alt

    @property
    def altitude_upper(self) -> Altitude | None:
        return Altitude(
            value=min(v.volume.altitude_upper_wgs84_m() for v in self)
            if all(v.volume.altitude_upper_wgs84_m() is not None for v in self)
            else None,
            reference=AltitudeDatum.W84,
            units=DistanceUnits.M,
        )

    @property
    def altitude_upper_not_none(self) -> Altitude:
        alt = self.altitude_upper
        if alt is None:
            raise ValueError("Upper altitudes of all volumes must be defined")
        return alt

    def offset_times(self, dt: timedelta) -> Volume4DCollection:
        return Volume4DCollection([v.offset_time(dt) for v in self])

    @property
    def rect_bounds(self) -> s2sphere.LatLngRect:
        if not self:
            raise ValueError(
                "Cannot compute rectangular bounds when no volumes are present"
            )
        lat_min = math.inf
        lat_max = -math.inf
        lng_min = math.inf
        lng_max = -math.inf
        for vol4 in self:
            if vol4.volume.outline_polygon:
                for v in vol4.volume.outline_polygon.vertices:
                    lat_min = min(lat_min, v.lat)
                    lat_max = max(lat_max, v.lat)
                    lng_min = min(lng_min, v.lng)
                    lng_max = max(lng_max, v.lng)
            if vol4.volume.outline_circle:
                circle = vol4.volume.outline_circle
                if circle.radius.units != "M":
                    raise NotImplementedError(
                        f"Unsupported circle radius units: {circle.radius.units}"
                    )
                lat_radius = 360 * circle.radius.value / geo.EARTH_CIRCUMFERENCE_M
                lng_radius = (
                    360
                    * circle.radius.value
                    / (geo.EARTH_CIRCUMFERENCE_M * math.cos(math.radians(lat_radius)))
                )
                lat_min = min(lat_min, circle.center.lat - lat_radius)
                lat_max = max(lat_max, circle.center.lat + lat_radius)
                lng_min = min(lng_min, circle.center.lng - lng_radius)
                lng_max = max(lng_max, circle.center.lng + lng_radius)
        p1 = s2sphere.LatLng.from_degrees(lat_min, lng_min)
        p2 = s2sphere.LatLng.from_degrees(lat_max, lng_max)
        return s2sphere.LatLngRect.from_point_pair(p1, p2)

    @property
    def bounding_volume(self) -> Volume4D:
        v_min, v_max = self.meter_altitude_bounds
        rect_bound = self.rect_bounds
        lat_lo = rect_bound.lat_lo().degrees
        lng_lo = rect_bound.lng_lo().degrees
        lat_hi = rect_bound.lat_hi().degrees
        lng_hi = rect_bound.lng_hi().degrees
        kwargs = {
            "volume": Volume3D(
                altitude_lower=Altitude.w84m(v_min),
                altitude_upper=Altitude.w84m(v_max),
                outline_polygon=Polygon(
                    vertices=[
                        LatLngPoint(lat=lat_lo, lng=lng_lo),
                        LatLngPoint(lat=lat_hi, lng=lng_lo),
                        LatLngPoint(lat=lat_hi, lng=lng_hi),
                        LatLngPoint(lat=lat_lo, lng=lng_hi),
                    ]
                ),
            )
        }
        if self.time_start is not None:
            kwargs["time_start"] = self.time_start
        if self.time_end is not None:
            kwargs["time_end"] = self.time_end
        return Volume4D(**kwargs)

    @property
    def meter_altitude_bounds(self) -> tuple[float, float]:
        alt_lo = min(
            vol4.volume.altitude_lower.value
            for vol4 in self
            if vol4.volume.altitude_lower
        )
        alt_hi = max(
            vol4.volume.altitude_upper.value
            for vol4 in self
            if vol4.volume.altitude_upper
        )
        units = [
            vol4.volume.altitude_lower.units
            for vol4 in self
            if vol4.volume.altitude_lower and vol4.volume.altitude_lower.units != "M"
        ]
        if units:
            raise NotImplementedError(
                f"altitude_lower units must currently be M; found instead {', '.join(units)}"
            )
        units = [
            vol4.volume.altitude_upper.units
            for vol4 in self
            if vol4.volume.altitude_upper and vol4.volume.altitude_upper.units != "M"
        ]
        if units:
            raise NotImplementedError(
                f"altitude_upper units must currently be M; found instead {', '.join(units)}"
            )
        return alt_lo, alt_hi

    def intersects_vol4s(self, vol4s_2: Volume4DCollection) -> bool:
        for v1 in self:
            for v2 in vol4s_2:
                if v1.intersects_vol4(v2):
                    return True
        return False

    @staticmethod
    def from_f3548v21(vol4s: list[f3548v21.Volume4D]) -> Volume4DCollection:
        volumes = [Volume4D.from_f3548v21(v) for v in vol4s]
        return Volume4DCollection(volumes)

    @staticmethod
    def from_interuss_scd_api(
        vol4s: list[interuss_scd_api.Volume4D],
    ) -> Volume4DCollection:
        volumes = [Volume4D.from_interuss_scd_api(v) for v in vol4s]
        return Volume4DCollection(volumes)

    def to_f3548v21(self) -> list[f3548v21.Volume4D]:
        return [v.to_f3548v21() for v in self]

    def to_interuss_scd_api(self) -> list[interuss_scd_api.Volume4D]:
        return [v.to_interuss_scd_api() for v in self]

    def has_active_volume(self, time_ref: datetime) -> bool:
        return any(
            vol.time_start.datetime <= time_ref <= vol.time_end.datetime for vol in self
        )


class Volume4DTemplateCollection(list[Volume4DTemplate]):
    pass


def end_time_of(
    volume_or_volumes: f3548v21.Volume4D
    | Volume4D
    | list[f3548v21.Volume4D | Volume4D]
    | Volume4DCollection,
) -> Time | None:
    """Retrieve the end time of a volume or list of volumes."""
    if isinstance(volume_or_volumes, f3548v21.Volume4D):
        if volume_or_volumes.time_end:
            return Time(volume_or_volumes.time_end.value)
        else:
            return None
    elif isinstance(volume_or_volumes, Volume4D):
        return volume_or_volumes.time_end
    elif isinstance(volume_or_volumes, Volume4DCollection):
        return volume_or_volumes.time_end
    elif isinstance(volume_or_volumes, list):
        time_ends = [end_time_of(v) for v in volume_or_volumes]
        if not time_ends:
            return None
        elif any(t is None for t in time_ends):
            return None
        else:
            return max(time_ends)
