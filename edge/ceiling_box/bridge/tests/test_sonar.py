"""Five raw samples make one sonar vote."""

import pytest
from sp_schemas.enums import SlotState

from box_bridge.sonar import SonarReading, sonar_vote

THRESHOLD_MM = 2100


@pytest.mark.parametrize(
    "samples, vote, mm",
    [
        ([2600, 2598, 2601, 2599, 2600], SlotState.FREE, 2600),
        ([1150, 1148, 1152, 1150, 1149], SlotState.OCCUPIED, 1150),
        ([1150, None, 1152, None, 1149], SlotState.OCCUPIED, 1150),  # three samples are enough
        ([1150, None, 1152, None, None], SlotState.UNKNOWN, 0),  # two are not
        ([None] * 5, SlotState.UNKNOWN, 0),  # silence is not an empty bay
        ([10, 4500, 2600, 2600, 2600], SlotState.FREE, 2600),  # outside 50-4000 is dropped
        ([2100] * 5, SlotState.FREE, 2100),  # exactly the threshold is free
        ([50, 50, 50], SlotState.OCCUPIED, 50),  # both limits are valid samples
        ([4000, 4000, 4000], SlotState.FREE, 4000),
        ([49, 4001, 2600, 2600], SlotState.UNKNOWN, 0),
        ([2000, 2099, 2101, 2200], SlotState.OCCUPIED, 2099),  # even count: the lower middle
    ],
)
def test_sonar_vote(samples, vote, mm):
    assert sonar_vote(samples, THRESHOLD_MM) == SonarReading(vote, mm)
