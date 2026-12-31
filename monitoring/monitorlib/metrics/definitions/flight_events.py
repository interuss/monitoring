from typing import Optional

from implicitdict import ImplicitDict


class FractionOfVolume(ImplicitDict):
    exclusive: Optional[bool]
    """If false or omitted, consider the full time range of the relevant volume.
    If true, consider only the time range of the relevant volume not overlapping in time with any other volumes.
    """

    fraction: float
    """The fraction between the start and end of the relevant portion of the relevant volume at which to determine an event to have occurred."""


class FirstClimb(ImplicitDict):
    max_ground_altitude_gain_m: float
    """Determine takeoff to have occurred when telemetry first indicates an altitude this far above the lowest altitude previously recorded during an Activated volume's time bounds."""


class TakeoffDetermination(ImplicitDict):
    """How takeoff time is determined for the purpose of identifying flight time.

    Exactly one field must be specified.
    """

    earliest_of: Optional[list[TakeoffDetermination]]
    """Determine takeoff to be the earliest takeoff computed from any of the specified determination methods."""

    latest_of: Optional[list[TakeoffDetermination]]
    """Determine takeoff to be the latest takeoff computed from any of the specified determination methods."""

    first_of: Optional[list[TakeoffDetermination]]
    """Determine takeoff to be the first takeoff that can be successfully computed from the specified determination methods."""

    fraction_of_first_volume: Optional[FractionOfVolume]
    """Determine takeoff to be some fraction of the way between the start of the first volume and the end of its applicable period."""

    first_climb: Optional[FirstClimb]
    """Determine takeoff to be when telemetry indicates the first climb."""


class LastDescent(ImplicitDict):
    max_ground_altitude_loss_m: float
    """Determine landing to have occurred when the telemetry last indicates an altitude this far above the lowest altitude later recorded during an Activated volume's time bounds."""


class LandingDetermination(ImplicitDict):
    """How landing time is determined for the purpose of identifying flight time.

    Exactly one field must be specified.
    """

    earliest_of: Optional[list[LandingDetermination]]
    """Determine landing to be the earliest landing computed from any of the specified determination methods."""

    latest_of: Optional[list[LandingDetermination]]
    """Determine landing to be the latest landing computed from any of the specified determination methods."""

    first_of: Optional[list[LandingDetermination]]
    """Determine landing to be the first landing that can be successfully computed from the specified determination methods."""

    fraction_of_last_volume: Optional[FractionOfVolume]
    """Determine landing to be some fraction of the way between the start of the applicable period of the last volume and the end of that volume."""

    last_descent: Optional[LastDescent]
    """Determine landing to be when telemetry indicates completion of the final descent."""


class FlightDurationMetric(ImplicitDict):
    """Estimate the flight duration, from takeoff to landing."""

    takeoff_determination: TakeoffDetermination

    landing_determination: LandingDetermination
