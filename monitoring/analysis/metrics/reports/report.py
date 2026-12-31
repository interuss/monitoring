from implicitdict import ImplicitDict

from monitoring.analysis.metrics.configurations.configuration import (
    FlightsSubsetName,
    MetricName,
    MetricsConfiguration,
)
from monitoring.monitorlib.metrics.definitions.metrics import ComputedMetric


class MetricReport(ImplicitDict):
    name: MetricName
    """Name of the metric computed."""

    metric: ComputedMetric
    """Result of computing the metric."""


class ApplicabilityReport(ImplicitDict):
    applicability: FlightsSubsetName
    """Name of the applicability criteria that selected this subset of flights."""

    metrics: list[MetricReport]
    """Metrics computed for this subset of flights."""


class MetricsResults(ImplicitDict):
    flight_subsets: list[ApplicabilityReport]
    """For each applicable subset of flights from the input data, the metrics computed for that subset."""


class InputSignature(ImplicitDict):
    filename: str
    """Name of input file."""

    signature: str
    """Signature of the input file contents."""


class FlightMetricsReport(ImplicitDict):
    codebase_version: str
    """Version of codebase used to run flight_metrics"""

    commit_hash: str
    """Full commit hash of codebase used to run flight_metrics"""

    configuration: MetricsConfiguration
    """Configuration for how to compute the metrics."""

    baseline_signature: str
    """Signature of the metrics computation invocation including codebase version and configuration.

    This field can be used to identify that a particular expected metrics baseline was run.
    """

    input_signatures: list[InputSignature]
    """Signatures of all provided inputs."""

    results: MetricsResults
    """Results of computing the configured metrics on the configured subsets."""
