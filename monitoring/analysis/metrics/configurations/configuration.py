from typing import Optional

from implicitdict import ImplicitDict

from monitoring.monitorlib.expressions.types import ASTExpression
from monitoring.monitorlib.metrics.definitions.applicability import (
    FlightApplicabilityExpression,
)
from monitoring.monitorlib.metrics.definitions.metrics import MetricDefinition


class MetricName(str):
    """Name of an analyzed metric."""


class NamedMetric(ImplicitDict):
    name: MetricName
    """Name of this metric."""

    definition: MetricDefinition
    """Definition of this metric."""


class FlightsSubsetName(str):
    """Name of a subset of flights.  Must be unique within configuration."""

    pass


class NamedFlightsSubset(ImplicitDict):
    name: FlightsSubsetName
    """Name of this subset of flights."""

    applicability_expr: FlightApplicabilityExpression
    """Expression determining whether a flight belongs to this subset of flights."""


class FlightsSubsetsGenerator(ImplicitDict):
    """Generates a set of flights subsets based on the content of the data source.

    Available symbols for ASTExpressions in this object:
     * op_intent_ids: List of operational intent IDs in the source dataset.
     * op_intent_managers: List of operational intent managers (USSs) in the source dataset.

    Available symbols for ASTExpressions in this object other than applicability_elements_expr:
     * i: Index of current applicability element.
     * e: Current applicability element.
    """

    applicability_elements_expr: ASTExpression
    """Expression that evaluates to a list of elements which will each map to a NamedFlightsSubset."""

    name_expr: ASTExpression
    """Expression that evaluates to a string suitable for NamedFlightsSubset.name."""

    applicability_expr_expr: ASTExpression
    """Expression that evaluates to an expression string suitable for NamedFlightsSubset.applicability_expr."""


class MetricsConfiguration(ImplicitDict):
    """Configuration describing which metrics should be computed for which subsets of flights.

    If neither subsets nor subsets_generation is specified, the metrics will be computed for all flights included in the
    input data.
    """

    metrics: list[NamedMetric]
    """List of metrics to compute for each applicable set of flights."""

    subsets: Optional[list[NamedFlightsSubset]]
    """Each element defines a subset of flights for which the metrics should be computed."""

    subsets_generation: Optional[list[FlightsSubsetsGenerator]]
    """Each element generates a set of flight subsets for which the metrics should be computed."""
