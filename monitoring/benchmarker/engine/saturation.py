SATURATION_DELAY_S = 1.0
"""A benchmarker-side delay longer than this counts as late."""

SATURATION_LATE_FRACTION = 0.1
"""The benchmarker is saturated when more than this fraction of recent delays are late."""

SATURATION_MIN_SAMPLES = 50
"""Minimum number of recent delays before saturation can be declared."""

_total = 0
_late = 0


def record_delay(delay_s: float) -> None:
    """Record how late the benchmarker was in starting some work; must be called from the event loop thread."""
    global _total, _late
    _total += 1
    if delay_s > SATURATION_DELAY_S:
        _late += 1


def take_delay_counts() -> tuple[int, int]:
    """Return (total, late) delays recorded since the previous call."""
    global _total, _late
    counts = (_total, _late)
    _total = 0
    _late = 0
    return counts
