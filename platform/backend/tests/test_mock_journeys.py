"""The mock's gate journeys - spec 2026-09-17 section 6.

journeys.py is pure, so every case runs on an explicit clock: tick(now) and
on_command(..., now) are called with the times a test chooses.
"""

import itertools
import random
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest
from sp_schemas.colours import colours_compatible
from sp_schemas.enums import (
    VEHICLE_TYPE_CLASS,
    ColorName,
    Direction,
    GateAction,
    VehicleClass,
    VehicleType,
)

SIM_DIR = Path(__file__).resolve().parents[2] / "sim"
if not SIM_DIR.exists():
    # Inside the backend image platform/sim is absent (see test_mock_topology.py).
    pytest.skip("platform/sim is not in this tree", allow_module_level=True)
sys.path.insert(0, str(SIM_DIR))

import journeys  # noqa: E402
from journeys import (  # noqa: E402
    Phase,
    PublishBarrier,
    PublishCardTap,
    PublishGateEvent,
    RequestRelease,
)

#: The mix as shipped, read before plain_mix patches it.
SHIPPED_MIX = (journeys.EXIT_PLATE_MISMATCH, journeys.SWAPPED_VEHICLE, journeys.COPIED_PLATE)

MOTO, CAR = VehicleClass.MOTORBIKE, VehicleClass.CAR
LANES = journeys.Lanes(
    entry={MOTO: "gate-moto-in", CAR: "gate-car-in"},
    exit={MOTO: "gate-moto-out", CAR: "gate-car-out"},
)


@dataclass
class FakeBay:
    code: str
    accepts: VehicleClass
    occupied: bool = False
    obstacle: bool = False
    reserved: bool = False


@dataclass(frozen=True)
class Member:
    tag_uid: str
    plate_norm: str
    vehicle_class: VehicleClass
    vehicle_type: VehicleType = VehicleType.SCOOTER
    color_name: ColorName = ColorName.BLACK


def plate_factory():
    numbers = iter(range(100001, 999999))

    def new_vehicle(vehicle_class, rng):
        return f"59K{next(numbers)}", VehicleType.SCOOTER, ColorName.RED

    return new_vehicle


def traffic(bays=None, fleet=()):
    if bays is None:
        bays = [FakeBay("M1-01", MOTO), FakeBay("M1-02", MOTO), FakeBay("C1-1", CAR)]
    return journeys.Traffic(
        bays, LANES, list(fleet), plate_factory(), rng=random.Random(5), random_arrivals=False
    )


def run(t, start, end):
    """Tick once a second from start to end inclusive; every action, in order."""
    actions = []
    now = start
    while now <= end:
        actions.extend(t.tick(now))
        now += 1.0
    return actions


@pytest.fixture(autouse=True)
def plain_mix(monkeypatch):
    """Guests only, every plate read, no mismatch, swap or copy - unless a test says
    otherwise."""
    monkeypatch.setattr(journeys, "FLEET_SHARE", 0.0)
    monkeypatch.setattr(journeys, "ENTRY_READ_FAILURE", 0.0)
    monkeypatch.setattr(journeys, "TAG_ON_OTHER_VEHICLE", 0.0)
    monkeypatch.setattr(journeys, "EXIT_PLATE_MISMATCH", 0.0)
    monkeypatch.setattr(journeys, "SWAPPED_VEHICLE", 0.0)
    monkeypatch.setattr(journeys, "COPIED_PLATE", 0.0)


def to_exit_wait(t, journey, session_id=7):
    """Drive one motorbike from arrival to waiting at the exit barrier."""
    actions = run(t, 0.0, 8.0)
    actions += t.on_command(
        "gate-moto-in", GateAction.OPEN, session_id, 15, "session_opened", now=8.5
    )
    actions += run(t, 9.0, 40.0)
    assert journey.phase is Phase.PARKED
    journey.due = 41.0  # dwell over
    actions += run(t, 41.0, 100.0)
    assert journey.phase is Phase.EXIT_WAIT
    return actions


def exit_captures(actions):
    """The exit cameras' captures among `actions`."""
    return [
        action
        for action in actions
        if isinstance(action, PublishGateEvent) and action.direction is Direction.EXIT
    ]


def test_a_vehicle_is_captured_taps_waits_for_open_and_parks():
    t = traffic()
    journey = t.arrive(MOTO, now=0.0)
    assert journey.bay.reserved
    assert t.tick(0.0) == [
        PublishGateEvent(
            "gate-moto-in",
            Direction.ENTRY,
            journey.entry_plate,
            MOTO,
            VehicleType.SCOOTER,
            ColorName.RED,
        )
    ]
    assert run(t, 1.0, 8.0) == [PublishCardTap("gate-moto-in", Direction.ENTRY, "SIMG0001", None)]
    assert t.on_command("gate-moto-in", GateAction.OPEN, 41, 15, "session_opened", now=9.0) == [
        PublishBarrier("gate-moto-in", True, GateAction.OPEN, "session_opened")
    ]
    assert journey.session_id == 41
    run(t, 10.0, 11.0)
    assert journey.phase is Phase.DRIVING_IN and not t.queues["gate-moto-in"]
    run(t, 12.0, 40.0)
    assert journey.phase is Phase.PARKED and journey.bay.occupied and not journey.bay.reserved


def test_no_open_within_ten_seconds_turns_the_vehicle_away_and_rests_its_card():
    t = traffic()
    journey = t.arrive(MOTO, now=0.0)
    run(t, 0.0, 30.0)
    assert journey.phase is Phase.DONE and journey not in t.journeys
    assert not journey.bay.reserved and not t.queues["gate-moto-in"]
    assert "SIMG0001" in t.guest_cards.resting_until
    assert t.guest_cards.take(now=31.0) == "SIMG0002"


def test_one_vehicle_at_a_time_at_each_barrier():
    t = traffic()
    t.arrive(MOTO, 0.0)
    second = t.arrive(MOTO, 0.0)
    events = [a for a in run(t, 0.0, 9.0) if isinstance(a, PublishGateEvent)]
    assert len(events) == 1, "the second vehicle waits behind the first"
    t.on_command("gate-moto-in", GateAction.OPEN, 1, 15, "session_opened", now=9.5)
    events = [a for a in run(t, 10.0, 13.0) if isinstance(a, PublishGateEvent)]
    assert [event.plate for event in events] == [second.entry_plate]


def test_no_arrival_when_every_bay_of_the_class_is_taken_or_promised():
    t = traffic(
        bays=[
            FakeBay("M1-01", MOTO, occupied=True),
            FakeBay("M1-02", MOTO, reserved=True),
            FakeBay("C1-1", CAR),
        ]
    )
    assert t.arrive(MOTO, 0.0) is None
    assert t.arrive(CAR, 0.0) is not None


def test_an_open_for_its_session_lets_it_out_and_frees_its_card():
    t = traffic()
    journey = t.arrive(MOTO, 0.0)
    actions = to_exit_wait(t, journey, session_id=7)
    assert PublishCardTap("gate-moto-out", Direction.EXIT, "SIMG0001", 7) in actions
    assert not journey.bay.occupied
    t.on_command("gate-moto-out", GateAction.OPEN, 7, 15, "session_closed", now=101.0)
    run(t, 102.0, 104.0)
    assert journey.phase is Phase.DONE
    assert t.guest_cards.take(now=105.0) == "SIMG0001"


def test_an_open_for_another_session_leaves_it_waiting():
    t = traffic()
    journey = t.arrive(MOTO, 0.0)
    to_exit_wait(t, journey, session_id=7)
    t.on_command("gate-moto-out", GateAction.OPEN, 99, 15, "session_closed", now=101.0)
    run(t, 102.0, 110.0)
    assert journey.phase is Phase.EXIT_WAIT


def test_a_manual_open_releases_a_held_vehicle_and_rests_its_card():
    t = traffic()
    journey = t.arrive(MOTO, 0.0)
    to_exit_wait(t, journey)
    t.on_command("gate-moto-out", GateAction.OPEN, None, 15, "manual: release", now=101.0)
    run(t, 102.0, 104.0)
    assert journey.phase is Phase.DONE
    assert "SIMG0001" in t.guest_cards.resting_until


def test_a_held_vehicle_leaves_after_three_minutes_and_rests_its_card(caplog):
    t = traffic()
    journey = t.arrive(MOTO, 0.0)
    to_exit_wait(t, journey)
    run(t, 101.0, 100.0 + journeys.EXIT_HOLD_TIMEOUT_S + 5)
    assert journey.phase is Phase.DONE and not t.queues["gate-moto-out"]
    assert "leaving anyway" in caplog.text
    assert "SIMG0001" in t.guest_cards.resting_until


def test_held_exit_requests_release_between_60_and_120_s():
    t = traffic()
    journey = t.arrive(MOTO, 0.0)
    to_exit_wait(t, journey)
    waited_from = journey.waiting_since
    assert 60.0 <= journey.release_due - waited_from <= 120.0
    due = journey.release_due
    before = run(t, waited_from + 1.0, due - 1.0)
    assert not [a for a in before if isinstance(a, RequestRelease)]
    after = run(t, due, due + 30.0)
    assert [a for a in after if isinstance(a, RequestRelease)] == [
        RequestRelease("gate-moto-out", journey.card_uid)
    ]


def test_released_exit_leaves_with_card_freed():
    t = traffic()
    journey = t.arrive(MOTO, 0.0)
    to_exit_wait(t, journey, session_id=7)
    run(t, 101.0, journey.release_due)
    t.on_command("gate-moto-out", GateAction.OPEN, 7, 15, "session_closed", now=journey.release_due)
    run(t, journey.release_due + 1.0, journey.release_due + 4.0)
    assert journey.phase is Phase.DONE
    assert t.guest_cards.take(now=journey.release_due + 5.0) == "SIMG0001"


def test_a_normal_exit_emits_no_release_request():
    """The simulated guard (R11) acts only on a held vehicle: one let out at once never asks."""
    t = traffic()
    journey = t.arrive(MOTO, 0.0)
    actions = to_exit_wait(t, journey, session_id=7)
    # A few seconds at the arm, as for any exit, before the backend's OPEN.
    actions += run(t, journey.waiting_since + 1.0, journey.waiting_since + 3.0)
    opened_at = journey.waiting_since + 3.5
    t.on_command("gate-moto-out", GateAction.OPEN, 7, 15, "session_closed", now=opened_at)
    actions += run(t, opened_at + 0.5, opened_at + journeys.GUARD_RELEASE_S[1] + 1.0)
    assert journey.phase is Phase.DONE
    assert not [a for a in actions if isinstance(a, RequestRelease)]


def test_unreleased_hold_still_times_out_at_180_s():
    assert journeys.GUARD_RELEASE_S[1] < journeys.EXIT_HOLD_TIMEOUT_S
    t = traffic()
    journey = t.arrive(MOTO, 0.0)
    to_exit_wait(t, journey)
    start = journey.waiting_since
    run(t, start + 1.0, start + journeys.EXIT_HOLD_TIMEOUT_S - 1.0)
    assert journey.phase is Phase.EXIT_WAIT
    run(t, start + journeys.EXIT_HOLD_TIMEOUT_S, start + journeys.EXIT_HOLD_TIMEOUT_S + 2.0)
    assert journey.phase is Phase.DONE


def test_guest_cards_are_the_lowest_free_uid_and_rest_for_three_hours():
    cards = journeys.GuestCards(count=3)
    assert [cards.take(0.0), cards.take(0.0)] == ["SIMG0001", "SIMG0002"]
    cards.rest("SIMG0001", now=10.0)
    cards.release("SIMG0002")
    assert [cards.take(20.0), cards.take(20.0), cards.take(20.0)] == ["SIMG0002", "SIMG0003", None]
    assert cards.take(10.0 + journeys.CARD_REST_S) == "SIMG0001"


def test_a_fleet_vehicle_uses_its_tag_and_sits_out_while_the_tag_rests(monkeypatch):
    monkeypatch.setattr(journeys, "FLEET_SHARE", 1.0)
    t = traffic(fleet=[Member("REG0001", "59F123456", MOTO)])
    journey = t.arrive(MOTO, 0.0)
    assert (journey.card_uid, journey.entry_plate, journey.fleet_tag) == (
        "REG0001", "59F123456", True
    )
    run(t, 0.0, 30.0)  # no OPEN: turned away, and the tag rests
    again = t.arrive(MOTO, 31.0)
    assert (again.card_uid, again.fleet_tag) == ("SIMG0001", False)


def test_a_tag_on_another_vehicle_keeps_the_tag_and_leaves_on_its_own_plate(monkeypatch):
    monkeypatch.setattr(journeys, "FLEET_SHARE", 1.0)
    monkeypatch.setattr(journeys, "TAG_ON_OTHER_VEHICLE", 1.0)
    t = traffic(fleet=[Member("REG0001", "59F123456", MOTO)])
    journey = t.arrive(MOTO, 0.0)
    assert journey.card_uid == "REG0001" and journey.entry_plate != "59F123456"
    assert journey.exit_plate == journey.entry_plate


def test_a_failed_read_and_an_exit_mismatch_change_only_what_the_cameras_see(monkeypatch):
    monkeypatch.setattr(journeys, "ENTRY_READ_FAILURE", 1.0)
    monkeypatch.setattr(journeys, "EXIT_PLATE_MISMATCH", 1.0)
    journey = traffic().arrive(MOTO, 0.0)
    # plate_factory numbers plates in order: the vehicle's own is 59K100001, and
    # the exit camera reads another vehicle's, 59K100002.
    assert (journey.entry_plate, journey.exit_plate) == (None, "59K100002")


def test_an_exit_mismatch_reads_another_vehicles_plate(monkeypatch):
    monkeypatch.setattr(journeys, "EXIT_PLATE_MISMATCH", 1.0)
    journey = traffic().arrive(MOTO, 0.0)
    assert (journey.entry_plate, journey.exit_plate) == ("59K100001", "59K100002")


def test_the_barrier_closes_after_auto_close_and_a_later_open_restarts_the_timer():
    t = traffic()
    t.on_command("gate-car-in", GateAction.OPEN, None, 15, "manual: test", now=0.0)
    t.on_command("gate-car-in", GateAction.OPEN, None, 15, "manual: test", now=10.0)
    assert not [a for a in run(t, 0.0, 24.0) if isinstance(a, PublishBarrier)]
    assert [a for a in run(t, 25.0, 30.0) if isinstance(a, PublishBarrier)] == [
        PublishBarrier("gate-car-in", False, GateAction.CLOSE, "auto_close")
    ]


def test_a_command_for_a_gate_that_is_not_a_lane_is_ignored():
    assert traffic().on_command("board-1", GateAction.OPEN, None, 15, "manual", now=0.0) == []


def test_a_fleet_vehicle_that_leaves_normally_frees_its_tag_at_once(monkeypatch):
    """The _free_card fleet branch: no rest, so the tag can arrive again."""
    monkeypatch.setattr(journeys, "FLEET_SHARE", 1.0)
    t = traffic(fleet=[Member("REG0001", "59F123456", MOTO)])
    journey = t.arrive(MOTO, 0.0)
    to_exit_wait(t, journey, session_id=7)
    t.on_command("gate-moto-out", GateAction.OPEN, 7, 15, "session_closed", now=101.0)
    run(t, 102.0, 104.0)
    assert journey.phase is Phase.DONE
    assert "REG0001" not in t.fleet_in_journey and "REG0001" not in t.tag_resting_until
    again = t.arrive(MOTO, 105.0)
    assert (again.card_uid, again.fleet_tag) == ("REG0001", True)


def test_a_vehicle_queues_behind_a_held_exit_until_it_clears():
    t = traffic()
    held = t.arrive(MOTO, 0.0)
    to_exit_wait(t, held, session_id=7)  # at the exit barrier from here on: no OPEN comes
    behind = t.arrive(MOTO, 100.0)
    actions = run(t, 101.0, 109.0)
    assert behind.phase is Phase.ENTRY_WAIT
    t.on_command("gate-moto-in", GateAction.OPEN, 8, 15, "session_opened", now=109.5)
    actions += run(t, 110.0, 140.0)
    assert behind.phase is Phase.PARKED
    behind.due = 141.0  # dwell over
    actions += run(t, 141.0, 170.0)
    assert behind.phase is Phase.EXIT_QUEUE
    assert list(t.queues["gate-moto-out"]) == [held, behind]
    assert exit_captures(actions) == []
    t.on_command("gate-moto-out", GateAction.OPEN, None, 15, "manual: release", now=170.5)
    captures = exit_captures(run(t, 171.0, 174.0))
    assert [capture.plate for capture in captures] == [behind.exit_plate]
    assert held.phase is Phase.DONE and behind.phase is Phase.EXIT_TAP_DUE


def test_with_no_guest_card_free_an_arrival_is_refused_and_promises_no_bay():
    """arrive() answers None, as it does for a full class, and leaves no trace:
    no journey, no place in a queue, no promised bay. Logging the refusal is 2b
    follow-up T8's robustness item."""
    t = traffic()
    t.guest_cards = journeys.GuestCards(count=1)
    first = t.arrive(MOTO, 0.0)
    assert t.arrive(MOTO, 0.0) is None
    assert t.journeys == [first] and list(t.queues["gate-moto-in"]) == [first]
    assert sum(bay.reserved for bay in t.bays) == 1


def test_a_manual_open_at_the_entry_admits_the_waiting_vehicle_with_no_session():
    t = traffic()
    journey = t.arrive(MOTO, 0.0)
    run(t, 0.0, 8.0)
    assert journey.phase is Phase.ENTRY_WAIT
    assert t.on_command("gate-moto-in", GateAction.OPEN, None, 15, "manual: open", now=8.5) == [
        PublishBarrier("gate-moto-in", True, GateAction.OPEN, "manual: open")
    ]
    run(t, 9.0, 40.0)
    assert journey.phase is Phase.PARKED and journey.session_id is None


def parked(t, vehicle_class=MOTO, stays=600.0):
    """A vehicle already in its bay at now=0, with `stays` seconds of dwell left."""
    journey = t.arrive(vehicle_class, 0.0)
    t.queues[LANES.entry[vehicle_class]].remove(journey)
    journey.phase, journey.due = Phase.PARKED, stays
    return journey


def test_a_swapped_vehicle_keeps_its_plate_and_changes_type_and_colour(monkeypatch):
    monkeypatch.setattr(journeys, "SWAPPED_VEHICLE", 1.0)
    t = traffic()
    journey = t.arrive(MOTO, 0.0)
    actions = to_exit_wait(t, journey)
    entry = next(a for a in actions if isinstance(a, PublishGateEvent))
    [leaving] = exit_captures(actions)
    assert (entry.plate, entry.vehicle_type, entry.color_name) == (
        "59K100001", VehicleType.SCOOTER, ColorName.RED
    )
    assert leaving.plate == entry.plate
    assert leaving.vehicle_type is not VehicleType.SCOOTER
    assert VEHICLE_TYPE_CLASS[leaving.vehicle_type] is MOTO
    assert not colours_compatible(leaving.color_name, ColorName.RED)


def test_other_look_always_differs_on_both():
    looks = itertools.cycle(
        (vehicle_class, vehicle_type, color)
        for (vehicle_type, vehicle_class), color in itertools.product(
            VEHICLE_TYPE_CLASS.items(), ColorName
        )
        if vehicle_class is not None
    )
    rng = random.Random(1)
    for vehicle_class, vehicle_type, color in itertools.islice(looks, 500):
        other_type, other_color = journeys.other_look(vehicle_class, vehicle_type, color, rng)
        assert other_type not in (vehicle_type, VehicleType.OTHER, VehicleType.TRUCK)
        assert VEHICLE_TYPE_CLASS[other_type] is vehicle_class
        assert other_color is not ColorName.OTHER
        assert not colours_compatible(color, other_color)


def test_a_vehicle_of_type_other_is_not_swapped(monkeypatch):
    monkeypatch.setattr(journeys, "SWAPPED_VEHICLE", 1.0)
    t = traffic()
    t.new_vehicle = lambda vehicle_class, rng: ("51A12345", VehicleType.OTHER, ColorName.RED)
    journey = t.arrive(CAR, 0.0)
    assert (journey.exit_type, journey.exit_color) == (VehicleType.OTHER, ColorName.RED)


def test_a_trip_with_an_exit_mismatch_is_not_also_swapped(monkeypatch):
    monkeypatch.setattr(journeys, "EXIT_PLATE_MISMATCH", 1.0)
    monkeypatch.setattr(journeys, "SWAPPED_VEHICLE", 1.0)
    journey = traffic().arrive(MOTO, 0.0)
    assert journey.exit_plate != journey.entry_plate
    assert (journey.exit_type, journey.exit_color) == (journey.vehicle_type, journey.color_name)


def test_a_trip_whose_entry_read_failed_is_not_swapped(monkeypatch):
    monkeypatch.setattr(journeys, "ENTRY_READ_FAILURE", 1.0)
    monkeypatch.setattr(journeys, "SWAPPED_VEHICLE", 1.0)
    journey = traffic().arrive(MOTO, 0.0)
    assert (journey.exit_type, journey.exit_color) == (journey.vehicle_type, journey.color_name)


@pytest.mark.parametrize("scenario", ["EXIT_PLATE_MISMATCH", "SWAPPED_VEHICLE"])
def test_a_vehicle_with_a_scenario_of_its_own_is_not_copied(monkeypatch, scenario):
    t = traffic()
    monkeypatch.setattr(journeys, scenario, 1.0)
    original = parked(t)
    monkeypatch.setattr(journeys, scenario, 0.0)
    monkeypatch.setattr(journeys, "COPIED_PLATE", 1.0)
    journey = t.arrive(MOTO, 0.0)
    assert not journey.copied_plate and journey.entry_plate != original.entry_plate


def test_the_vehicle_to_copy_is_chosen_at_random():
    t = traffic()
    sources = [parked(t), parked(t)]
    chosen = {t._copy_source(MOTO, 0.0).entry_plate for _ in range(50)}
    assert chosen == {source.entry_plate for source in sources}


def test_a_copied_plate_comes_from_a_parked_vehicle_of_the_class(monkeypatch):
    monkeypatch.setattr(journeys, "FLEET_SHARE", 1.0)
    t = traffic(fleet=[Member("REG0001", "59F123456", MOTO)])
    original = parked(t)
    # None of the other scenarios may touch the copy, and it is never on a tag.
    monkeypatch.setattr(journeys, "COPIED_PLATE", 1.0)
    monkeypatch.setattr(journeys, "ENTRY_READ_FAILURE", 1.0)
    monkeypatch.setattr(journeys, "EXIT_PLATE_MISMATCH", 1.0)
    monkeypatch.setattr(journeys, "SWAPPED_VEHICLE", 1.0)
    t.fleet.append(Member("REG0002", "59F999999", MOTO))
    copy = t.arrive(MOTO, 0.0)
    assert (copy.entry_plate, copy.exit_plate) == ("59F123456", "59F123456")
    assert (copy.card_uid, copy.fleet_tag) == ("SIMG0001", False)
    # Its own look, from new_vehicle, not the original's.
    assert (original.color_name, copy.color_name) == (ColorName.BLACK, ColorName.RED)
    assert (copy.exit_type, copy.exit_color) == (copy.vehicle_type, copy.color_name)


def test_a_plate_already_copied_is_not_copied_again(monkeypatch):
    t = traffic(bays=[FakeBay(f"M1-{n:02d}", MOTO) for n in range(1, 6)])
    original = parked(t)
    monkeypatch.setattr(journeys, "COPIED_PLATE", 1.0)
    copy = parked(t)
    assert copy.entry_plate == original.entry_plate
    assert t.arrive(MOTO, 0.0).entry_plate != original.entry_plate
    # The original leaves; the copy still in the lot is not copied in its turn.
    t.journeys.remove(original)
    assert t.arrive(MOTO, 0.0).entry_plate != copy.entry_plate


@pytest.mark.parametrize("lot", ["empty", "cars only", "unread", "leaving"])
def test_with_nothing_to_copy_the_vehicle_is_ordinary(monkeypatch, lot):
    t = traffic()
    if lot == "cars only":
        parked(t, CAR)
    elif lot == "unread":
        parked(t).entry_plate = None
    elif lot == "leaving":
        parked(t, stays=59.0)
    before = [journey.entry_plate for journey in t.journeys]
    monkeypatch.setattr(journeys, "COPIED_PLATE", 1.0)
    monkeypatch.setattr(journeys, "EXIT_PLATE_MISMATCH", 1.0)
    journey = t.arrive(MOTO, 0.0)
    assert journey.entry_plate is not None and journey.entry_plate not in before
    # Ordinary, so the other scenarios still apply to it.
    assert journey.exit_plate != journey.entry_plate


def test_with_no_card_free_for_a_copy_a_fleet_vehicle_still_arrives(monkeypatch):
    t = traffic(fleet=[Member("REG0001", "59F123456", MOTO)])
    t.guest_cards = journeys.GuestCards(count=1)
    parked(t)
    monkeypatch.setattr(journeys, "COPIED_PLATE", 1.0)
    monkeypatch.setattr(journeys, "FLEET_SHARE", 1.0)
    journey = t.arrive(MOTO, 0.0)
    assert (journey.card_uid, journey.entry_plate) == ("REG0001", "59F123456")


def test_a_share_of_zero_draws_nothing():
    t = traffic()
    state = t.rng.getstate()
    assert not t._chance(0.0)
    assert t.rng.getstate() == state


def test_the_mix_holds_no_more_vehicles_than_before():
    mismatch, swapped, copied = SHIPPED_MIX
    # A copied plate holds two vehicles.
    assert mismatch + swapped + 2 * copied <= 0.010 + 1e-9
