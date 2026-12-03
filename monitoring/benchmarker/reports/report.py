from enum import StrEnum
from typing import Optional

from implicitdict import ImplicitDict, StringBasedDateTime

from monitoring.benchmarker.configurations.configuration import BenchmarkConfiguration
from monitoring.benchmarker.configurations.loads import OperationType
from monitoring.monitorlib.fetch import Query


class BenchmarkOperation(ImplicitDict):
    """Record of an operation of a known type, origin, and outcome executed during a benchmark."""

    t0: StringBasedDateTime
    """Time this operation was started/initiated."""

    t1: StringBasedDateTime
    """Time this operation completed, either successsfully or in failure."""

    query: Optional[Query]
    """The query details for this operation, if this was a query operation and query details are being recorded."""


class OperationsByOutcome(ImplicitDict):
    """Record of operations grouped by whether they were successful."""

    successful: Optional[list[BenchmarkOperation]]
    """Operations that were successful (yielded successful user journeys)."""

    unsuccessful: Optional[list[BenchmarkOperation]]
    """Operations that were unsuccessful (did not yield successful user journeys due to errors, timeouts, aborts, etc)"""


class OperationsByOrigin(ImplicitDict):
    """Record of operations from a particular origin."""

    origin: str
    """Source/originator of the operations in this record; e.g., the user that initiated these operations."""

    outcomes: list[OperationsByOutcome]
    """Operations originating from this origin."""


class OperationsByType(ImplicitDict):
    """Record of operations of a particular type."""

    type: OperationType
    """The type of the operations in this record."""

    origins: list[OperationsByOrigin]
    """Operations of this particular type."""


class StepTerminationReason(StrEnum):
    StabilityNotAchieved = "StabilityNotAchieved"
    """The step did not achieve throughput stability, so therefore did not attempt its sampling phase."""

    Completed = "Completed"
    """The step successfully met its completion criteria."""

    Unstable = "Unstable"
    """The step successfully achieved throughput stability, but then became unstable during its sampling phase."""


class BenchmarkScenarioStepReport(ImplicitDict):
    load_factor: float
    """Load factor (e.g., number of users) present during this step."""

    start_time: StringBasedDateTime
    """Time this step started."""

    throughput_stability_time: StringBasedDateTime | None = None
    """Time during this step at which activity became sufficiently stable for throughput measurement."""

    end_time: StringBasedDateTime
    """Time this step ended."""

    termination_reason: StepTerminationReason
    """The reason this step terminated."""


class CleanupReport(ImplicitDict):
    start_time: StringBasedDateTime
    """Time cleanup started."""

    end_time: StringBasedDateTime
    """Time cleanup ended."""


class ContainerResourceSample(ImplicitDict):
    container: str
    """Docker Compose service of the container."""

    memory_usage_bytes: int

    memory_anon_bytes: int

    memory_file_bytes: int

    cpu_usage_ns: int
    """Cumulative CPU time consumed by the container."""

    io_read_bytes: int
    """Cumulative bytes read from block devices."""

    io_write_bytes: int
    """Cumulative bytes written to block devices."""

    disk_bytes: Optional[dict[str, int]]
    """Allocated disk space per path, when measured."""


class ResourceSample(ImplicitDict):
    time: StringBasedDateTime

    operations: int
    """Number of successful operations when this sample was taken."""

    stored: int
    """Number of entities stored in the system under test when this sample was taken."""

    at_rest: bool
    """True if no operation was in progress when this sample was taken."""

    containers: list[ContainerResourceSample]


class BenchmarkScenarioReport(ImplicitDict):
    operations: list[OperationsByType]
    """All operations that occurred during the benchmark run."""

    steps: list[BenchmarkScenarioStepReport]
    """Boundaries of steps within this scenario."""

    cleanup: CleanupReport | None
    """Information about cleanup activities for this scenario."""

    resource_samples: Optional[list[ResourceSample]]
    """Container resources sampled during this scenario."""

    metadata: Optional[dict]
    """Arbitrary metadata copied from the scenario specification."""


class BenchmarkReport(ImplicitDict):
    scenarios: list[BenchmarkScenarioReport]
    """Results of scenarios, corresponding to the scenarios defined in the configuration."""


class BenchmarkRunReport(ImplicitDict):
    codebase_version: str
    """Version of codebase used to run benchmarker."""

    commit_hash: str
    """Full commit hash of codebase used to run benchmarker."""

    configuration: BenchmarkConfiguration
    """Configuration used to run benchmarker."""

    report: BenchmarkReport
    """Report produced by benchmarker during this run."""
