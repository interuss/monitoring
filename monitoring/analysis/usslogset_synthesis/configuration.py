"""Configuration for generating synthetic position reports in a USSLogSet."""

from implicitdict import ImplicitDict


class PositionReports(ImplicitDict):
    """Sampling settings for the generated position reports."""

    interval_s: float = 1.0
    """Time in seconds between consecutive reports for an intent. Must be positive."""


class MeasurementNoise(ImplicitDict):
    """Independent Gaussian noise added to each reported position."""

    horizontal_stddev_m: float = 0.5
    """Standard deviation in meters for each of the east and north noise components."""

    vertical_stddev_m: float = 0.3
    """Standard deviation in meters for the altitude noise component."""


class ControlError(ImplicitDict):
    """Time-correlated deviations of the aircraft from its nominal trajectory."""

    horizontal_stddev_m: float = 4.5
    """Long-run standard deviation in meters for each of the east and north offsets."""

    vertical_stddev_m: float = 3.0
    """Long-run standard deviation in meters for the altitude offset."""

    correlation_time_s: float = 8.0
    """Time in seconds for the error correlation to decay by a factor of 1/e."""


class Gusts(ImplicitDict):
    """Occasional smooth pulses that displace the aircraft in random directions."""

    mean_interval_s: float = 70.0
    """Mean wait in seconds before the first gust or between the end and start of successive gusts."""

    duration_s: float = 12.0
    """Time in seconds from the start of a gust until its displacement returns to zero."""

    horizontal_peak_m: float = 35.0
    """Peak horizontal displacement in meters for each gust, in a random direction."""

    vertical_peak_m: float = 9.0
    """Upper bound in meters on the magnitude of each gust's peak altitude displacement."""


class SynthesisConfiguration(ImplicitDict):
    """Settings for generating position reports from operational intent volumes."""

    seed: int = 0
    """Seed for reproducing the same random deviations with the same input and settings."""

    position_reports: PositionReports | None
    """Report sampling settings. Omit to use the default sampling interval."""

    measurement_noise: MeasurementNoise | None
    """Noise added to reported positions. Omit to use the default noise levels."""

    control_error: ControlError | None
    """Correlated aircraft tracking error. Omit to use the default control error settings."""

    gusts: Gusts | None
    """Intermittent aircraft displacement. Omit to use the default gust settings."""
