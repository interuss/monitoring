from typing import Optional

from implicitdict import ImplicitDict

from monitoring.monitorlib.metrics.definitions.flight_events import (
    LandingDetermination,
    TakeoffDetermination,
)


class SpacetimeBubbleWeightingByFractionOfNotice(ImplicitDict):
    pass


class SpacetimeBubbleTemporalAggregation(ImplicitDict):
    """How to aggregate the multiple spacetime sizes of an operational intent due to version changes over time into a
    single spacetime size for that operational intent.
    """

    by_fraction_of_entire_lifecycle: Optional[
        SpacetimeBubbleWeightingByFractionOfNotice
    ]
    """Weight each spacetime size of the operational intent by how long that size was valid for.

    Determine the total time an operational intent was relevant as the span between the first time the operational
    intent was shared and the latest end time of the last volume.  Weight each spacetime size of the operational intent
    by the ratio of the time that size was valid to the total time the operational intent was relevant.  The spacetime
    size of an operational intent as of a particular time is the size of the actual operational intent before the
    particular time plus the size of the operational intent as shared after the particular time.

    Example 1 (nominal flight with mid-flight extension):
      Op intent change events:
        t1: Op intent declared from t2 to t4
        t3: Op intent updated to t3 to t6
        t5: Op intent Ended
      Aggregation:
        t1-t3: Op intent duration of (t4-t2) weighted by (t3-t1)/(t6-t1)
        t3-t5: Op intent duration of (t3-t2) [historical] + (t6-t3) [future] weighted by (t5-t3)/(t6-t1)
        t5-t6: Op intent duration of (t5-t2) [historical] + 0 [future] weighted by (t6-t5)/(t6-t1)

    Example 2 (flight never started):
      Op intent change events:
        t1: Op intent declared from t3 to t4
        t2: Op intent canceled/Ended
      Aggregation:
        t1-t2: Op intent duration of (t4-t3) weighted by (t2-t1)/(t4-t1)
        t2-t4: Op intent duration of 0 [historical] + 0 [future] weighted by (t4-t2)/(t4-t1)
    """


class SpacetimeBubbleMetric(ImplicitDict):
    """Estimate the average size of the spacetime bubble of op intent volumes surrounding an aircraft during flight by
    dividing the total spacetime occupied by op intent volumes by the total flight time of aircraft associated with
    those volumes.

    The total flight time is the sum of each determined takeoff-landing span across all relevant operational intents.
    A given operational intent has a maximum of one takeoff-landing span, though may not have any flight time if no such
    span can be determined.

    The total spacetime occupied by op intent volumes is the spacetime occupied by each operational intent, summed over
    all relevant operational intents.  The spacetime occupied by a particular operational intent is aggregated according
    to temporal_aggregation.  That is, if the same operational intent is size X at time t1, size Y at time t2, and size
    Z at time t3, temporal_aggregation combines that information into an aggregate amount of spacetime occupied.
    """

    takeoff_determination: TakeoffDetermination

    landing_determination: LandingDetermination

    temporal_aggregation: SpacetimeBubbleTemporalAggregation


class SpacetimeVolumeMetric(ImplicitDict):
    """Estimate the aggregated size of the op intent volumes for applicable flights.

    The total spacetime occupied by op intent volumes is the spacetime occupied by each operational intent, summed over
    all relevant operational intents.  The spacetime occupied by a particular operational intent is aggregated according
    to temporal_aggregation.  That is, if the same operational intent is size X at time t1, size Y at time t2, and size
    Z at time t3, temporal_aggregation combines that information into an aggregate amount of spacetime occupied.
    """

    temporal_aggregation: SpacetimeBubbleTemporalAggregation
