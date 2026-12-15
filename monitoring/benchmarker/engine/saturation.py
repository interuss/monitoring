from collections import deque

SATURATION_DELAY_S = 1.0
"""A benchmarker-side delay longer than this counts as late."""

SATURATION_LATE_FRACTION = 0.1
"""The benchmarker is saturated when at least this fraction of recent delays are late."""

SATURATION_MIN_SAMPLES = 50
"""Minimum number of recent delays before saturation can be declared."""

SATURATION_WINDOW_SIZE = 1000
"""Number of most recent delays considered when detecting saturation."""


class SaturationDetector:
    def __init__(
        self,
        max_delay_s: float = SATURATION_DELAY_S,
        min_samples: int = SATURATION_MIN_SAMPLES,
        window_size: int = SATURATION_WINDOW_SIZE,
        late_fraction: float = SATURATION_LATE_FRACTION,
    ):
        self.max_delay_s = max_delay_s
        self.min_samples = min_samples
        self.window_size = window_size
        self.late_fraction = late_fraction

        self._recent_samples: deque[bool] = deque(maxlen=window_size)
        self._late = 0

    def reset(self) -> None:
        self._recent_samples.clear()
        self._late = 0

    def record_delay(self, delay_s: float) -> None:
        """Record how late the benchmarker was in starting some work; must be called from the event loop thread."""
        late = delay_s > self.max_delay_s
        if (
            len(self._recent_samples) == self.window_size
            and self._recent_samples.popleft()
        ):
            self._late -= 1
        self._recent_samples.append(late)
        if late:
            self._late += 1

    @property
    def saturated(self) -> bool:
        total = len(self._recent_samples)
        if total < self.min_samples:
            return False
        return self._late / total >= self.late_fraction
