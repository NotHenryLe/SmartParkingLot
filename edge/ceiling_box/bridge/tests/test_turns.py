"""Who measures when: neighbours never at the same time."""

import itertools

import pytest

from box_bridge.turns import MEASUREMENT_S, MIN_PERIOD_S, TURNS, turn_of, until_turn

#: The bays of one sonar login: 0-4 in one row, 5-9 opposite them across the aisle.
WEST, EAST = range(5), range(5, 10)


@pytest.mark.parametrize("row", [WEST, EAST])
def test_the_boxes_of_a_row_have_different_turns(row):
    assert len({turn_of(index) for index in row}) == 5
    assert all(0 <= turn_of(index) < TURNS for index in row)


def test_boxes_with_the_same_turn_are_three_bays_apart():
    """Facing boxes differ, and so do those one or two bays along. The rows that stand
    back to back in the next finger are an east row and a west row too."""
    for west, east in itertools.product(WEST, EAST):
        if turn_of(west) == turn_of(east):
            assert abs(west - (east - 5)) == 3


def test_a_turn_holds_a_measurement_with_room_to_spare():
    assert MIN_PERIOD_S == pytest.approx(1.8)
    assert MIN_PERIOD_S / TURNS > MEASUREMENT_S


@pytest.mark.parametrize("now", [0.0, 0.3, 1.99, 12345.678])
@pytest.mark.parametrize("turn", range(TURNS))
def test_the_wait_ends_at_the_start_of_the_turn(now, turn):
    wait = until_turn(now, turn, 2.0)
    assert 0 < wait <= 2.0 + 0.05
    phase = (now + wait) % 2.0
    assert min(abs(phase - turn / 3), abs(phase - turn / 3 - 2.0)) < 1e-6


def test_a_turn_too_close_to_reach_is_left_for_the_next_period():
    """The reply is still on its way when it would start."""
    assert until_turn(1.99, 0, 2.0) == pytest.approx(2.01)
    assert until_turn(1.90, 0, 2.0) == pytest.approx(0.10)
