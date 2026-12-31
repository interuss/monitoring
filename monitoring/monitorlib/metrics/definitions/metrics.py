from typing import Optional

from implicitdict import ImplicitDict

from monitoring.monitorlib.metrics.definitions.flight_events import FlightDurationMetric
from monitoring.monitorlib.metrics.definitions.spacetime_bubble import (
    SpacetimeBubbleMetric,
    SpacetimeVolumeMetric,
)


class MetricDefinition(ImplicitDict):
    """Exactly one of the metrics below must be specified."""

    spacetime_bubble: Optional[SpacetimeBubbleMetric]

    spacetime_volume: Optional[SpacetimeVolumeMetric]

    flight_duration: Optional[FlightDurationMetric]


class ComputedMetric(ImplicitDict):
    """Result of computing a metric for a particular set of flights."""

    value_numeric: Optional[float]
    """Numeric value of the computed metric."""

    units: Optional[str]
    """Units of the computed metric."""

    value_string: Optional[str]
    """String value of the computed metric."""

    error: Optional[str]
    """Reason the metric could not be computed."""
