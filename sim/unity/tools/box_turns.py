"""Do the boxes of one sonar login keep their turns? For accept_run.py and verify_simbridge.py."""

from datetime import datetime, timedelta

#: As in edge/ceiling_box/bridge/box_bridge/turns.py; a test compares them.
BAYS_IN_ROW, TURNS = 5, 6
#: Longer than the 0.24 s from a box's first pulse to its last, shorter than a turn (0.33 s).
MEASUREMENT = timedelta(seconds=0.25)


def turn_of(sensor_index: int) -> int:
    row, place = divmod(sensor_index, BAYS_IN_ROW)
    return (place + 3 * row) % TURNS


def turns_check(rows: list[tuple[str, int, datetime]]) -> list[tuple[str, int, int]]:
    """The pairs of boxes of one login that measured at the same time without sharing a turn, which
    puts them three bays apart. A row is a login, a sensor index and when the box's last pulse was."""
    clashes = []
    by_login: dict[str, list[tuple[datetime, int]]] = {}
    for node_id, index, stamp in rows:
        by_login.setdefault(node_id, []).append((stamp, index))
    for node_id, readings in by_login.items():
        readings.sort()
        for k, (stamp, index) in enumerate(readings):
            for later, other in readings[k + 1:]:
                if later - stamp >= MEASUREMENT:
                    break
                if turn_of(index) != turn_of(other):
                    clashes.append((node_id, index, other))
    return clashes
