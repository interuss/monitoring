from collections.abc import Iterator
from datetime import datetime, timedelta
from itertools import pairwise

from s2sphere import LatLng
from shapely.geometry import LineString
from shapely.geometry.base import BaseGeometry

from monitoring.monitorlib.geotemporal import Volume4DCollection
from monitoring.monitorlib.prism import Coordinates, Prism

type Waypoint = tuple[datetime, Coordinates]


def project_volumes(volumes: Volume4DCollection) -> tuple[LatLng, list[Prism]]:
    reference = volumes[0].volume.outline_circle
    polygon = volumes[0].volume.outline_polygon
    if reference:
        origin = reference.center.as_s2sphere()
    elif polygon and polygon.vertices:
        origin = polygon.vertices[0].as_s2sphere()
    else:
        raise ValueError("Volume has no horizontal outline")

    prisms = volumes.to_prisms(origin)
    return origin, sorted(prisms, key=lambda prism: (prism.start, prism.end))


def _center(footprint: BaseGeometry, lower: float, upper: float) -> Coordinates:
    point = footprint.centroid
    if not footprint.covers(point):
        point = footprint.representative_point()
    return point.x, point.y, (lower + upper) / 2


def nominal_waypoints(prisms: list[Prism]) -> list[Waypoint]:
    """Place waypoints in successive 4D overlaps and join them within each prism."""
    first, last = prisms[0], prisms[-1]
    waypoints = [(first.start, _center(first.footprint, first.lower, first.upper))]
    for previous, following in pairwise(prisms):
        start, end = following.start, min(previous.end, following.end)
        footprint = previous.footprint.intersection(following.footprint)
        lower = max(previous.lower, following.lower)
        upper = min(previous.upper, following.upper)
        if end < start or footprint.is_empty or upper < lower:
            raise ValueError("Successive volumes have no 4D overlap")
        time = start + (end - start) / 2
        waypoints.append((time, _center(footprint, lower, upper)))
    waypoints.append((last.end, _center(last.footprint, last.lower, last.upper)))

    for prism, ((start, a), (end, b)) in zip(prisms, pairwise(waypoints), strict=True):
        if start >= end:
            raise ValueError("Overlaps do not yield strictly increasing waypoint times")
        if a[:2] != b[:2] and not prism.footprint.covers(LineString([a[:2], b[:2]])):
            raise ValueError("A straight segment leaves its volume's footprint")
    return waypoints


def sample_trajectory(
    waypoints: list[Waypoint], interval: timedelta
) -> Iterator[Waypoint]:
    time = waypoints[0][0]
    for (start, (x0, y0, z0)), (end, (x1, y1, z1)) in pairwise(waypoints):
        while time <= end:
            fraction = (time - start) / (end - start)
            yield (
                time,
                (
                    x0 + fraction * (x1 - x0),
                    y0 + fraction * (y1 - y0),
                    z0 + fraction * (z1 - z0),
                ),
            )
            time += interval
