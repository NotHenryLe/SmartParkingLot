"""Whose turn it is to measure.

A box hears its neighbour's pings as its own echoes. So the period is cut into six
turns, and the bridge tells each box in its reply how long to wait for its own. All
turns are counted on the bridge's clock; the boxes need none in common."""

#: A finger is two rows of five bays that face each other across the aisle.
BAYS_IN_ROW = 5
TURNS = 6
#: Five pings 60 ms apart, and the last one's time-out (firmware, main/sonar.c).
MEASUREMENT_S = 0.265
#: The least a turn may last: a measurement, and what the replies differ by on the way.
MIN_TURN_S = 0.3
MIN_PERIOD_S = TURNS * MIN_TURN_S
#: A turn nearer than this would begin before the box has read the reply.
REACH_S = 0.05


def turn_of(sensor_index: int) -> int:
    """0 to TURNS - 1. Indices 0-4 are one row and 5-9 the other, bay opposite bay. The
    second row is three turns ahead: boxes that share a turn are then three bays apart,
    the most that six turns allow."""
    row, place = divmod(sensor_index, BAYS_IN_ROW)
    return (place + 3 * row) % TURNS


def until_turn(now_s: float, turn: int, period_s: float) -> float:
    """Seconds from now to the next start of the turn that can still be reached."""
    wait_s = (turn * period_s / TURNS - now_s) % period_s
    return wait_s if wait_s >= REACH_S else wait_s + period_s
