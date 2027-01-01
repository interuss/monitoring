from dataclasses import dataclass
from datetime import datetime

from shapely.geometry import Point, Polygon

type Coordinates = tuple[float, float, float]
"""East and north in local meters, followed by altitude in WGS84 meters."""


@dataclass
class Prism:
    """A 4D volume projected once for performance."""

    footprint: Polygon
    """Horizontal outline in local east and north meters from the projection origin."""

    lower: float
    """Inclusive lower altitude in WGS84 meters."""

    upper: float
    """Inclusive upper altitude in WGS84 meters."""

    start: datetime
    """Inclusive start time of the volume."""

    end: datetime
    """Inclusive end time of the volume."""

    def covers(self, time: datetime, coordinates: Coordinates) -> bool:
        """Test a point in the prism's coordinate frame at a timezone-aware timestamp."""
        x, y, z = coordinates
        return (
            self.start <= time <= self.end
            and self.lower <= z <= self.upper
            and self.footprint.covers(Point(x, y))
        )
