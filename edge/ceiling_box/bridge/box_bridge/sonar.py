"""The sonar branch: one report's raw samples make one vote."""

from collections.abc import Sequence
from statistics import median_low
from typing import NamedTuple

from sp_schemas.enums import SlotState

#: The ultrasonic module's working range; anything outside is not an echo.
MIN_SAMPLE_MM = 50
MAX_SAMPLE_MM = 4000
#: Fewer valid samples than this is "no echo".
MIN_VALID_SAMPLES = 3


class SonarReading(NamedTuple):
    vote: SlotState
    #: 0 when there was no echo.
    distance_mm: int


def valid_samples(samples_mm: Sequence[int | None]) -> list[int]:
    """The samples that are echoes."""
    return [mm for mm in samples_mm if mm is not None and MIN_SAMPLE_MM <= mm <= MAX_SAMPLE_MM]


def sonar_vote(samples_mm: Sequence[int | None], threshold_mm: int) -> SonarReading:
    """The median of the valid samples against the threshold. An empty bay
    echoes off the floor, so silence is UNKNOWN, never FREE."""
    valid = valid_samples(samples_mm)
    if len(valid) < MIN_VALID_SAMPLES:
        return SonarReading(SlotState.UNKNOWN, 0)
    # The low median is a measured value, and a whole number of millimetres.
    distance = median_low(valid)
    state = SlotState.OCCUPIED if distance < threshold_mm else SlotState.FREE
    return SonarReading(state, distance)
