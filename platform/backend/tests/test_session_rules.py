"""The session engine's pure decisions - spec 2026-09-17 sections 3.1-3.3 and 3.5."""

import inspect

import pytest
from sp_schemas import CardKind, FeeMode, VehicleClass

from app.models import FeePolicy
from app.services import scheduler
from app.services.fee import choose_policy
from app.services.session_rules import (
    class_needs_review,
    free_for_class,
    lane_class,
    previous_vehicles_photo,
    sends_images,
    tag_mismatch_at_entry,
    typed_plate_readable,
)

MOTO, CAR = VehicleClass.MOTORBIKE, VehicleClass.CAR
TAG, GUEST = CardKind.REGISTERED, CardKind.GUEST


@pytest.mark.parametrize(
    ("config", "expected"),
    [
        ({"accepts": "motorbike", "direction": "entry"}, MOTO),
        ({"accepts": "car"}, CAR),
        ({"direction": "entry"}, None),
        ({"accepts": "bicycle"}, None),
        ({"accepts": 3}, None),
        ({"accepts": ["car"]}, None),
        (None, None),
        (["accepts", "motorbike"], None),
        ("not a dict", None),
    ],
)
def test_the_lane_class_comes_from_the_gate_config(config, expected):
    assert lane_class(config) is expected


@pytest.mark.parametrize(
    ("config", "expected"),
    [
        ({"sends_images": True, "direction": "entry"}, True),
        ({"sends_images": False}, False),
        ({"direction": "entry"}, False),
        ({"sends_images": "true"}, False),
        ({"sends_images": 1}, False),
        (None, False),
        (["sends_images"], False),
    ],
)
def test_a_gate_sends_photos_only_when_switched_on(config, expected):
    assert sends_images(config) is expected


def test_an_agreeing_or_silent_node_needs_no_review():
    assert not class_needs_review(MOTO, MOTO)
    assert not class_needs_review(MOTO, None)


def test_a_disagreeing_node_or_a_lane_without_a_class_needs_review():
    assert class_needs_review(MOTO, CAR)
    assert class_needs_review(None, None)
    assert class_needs_review(None, MOTO)


SNAPSHOT = {
    "free": 7,
    "classes": [
        {"vehicle_class": "motorbike", "total": 50, "free": 0, "occupied": 48, "unknown": 2},
        {"vehicle_class": "car", "total": 10, "free": 7, "occupied": 3, "unknown": 0},
    ],
}


def test_capacity_is_the_free_count_of_the_lanes_own_class():
    assert free_for_class(SNAPSHOT, MOTO) == 0
    assert free_for_class(SNAPSHOT, CAR) == 7


def test_capacity_falls_back_to_the_whole_lot():
    """For a lane with no class, and for a snapshot with no per-class counts at
    all: one a backend older than plan 2b cached."""
    assert free_for_class(SNAPSHOT, None) == 7
    assert free_for_class({"free": 4}, CAR) == 4


def test_a_class_the_snapshot_does_not_list_has_no_free_bay():
    """Spec 2026-09-26 section 3.1 (decision D3): every bay of the class was
    deleted or deactivated, so summarise left it out. Its lane closes rather
    than admitting against the other class's bays."""
    only_cars = {"free": 7, "classes": [{"vehicle_class": "car", "free": 7}]}
    assert free_for_class(only_cars, MOTO) == 0
    assert free_for_class({"free": 4, "classes": []}, MOTO) == 0
    assert free_for_class(only_cars, CAR) == 7


@pytest.mark.parametrize(
    ("kind", "tag_plate", "entry_plate", "flagged"),
    [
        (GUEST, None, "59F123456", False),
        (GUEST, None, None, False),
        (None, None, "59F123456", False),
        (TAG, "59F123456", "59F123456", False),
        (TAG, "59F123456", "59K765432", True),
        (TAG, "59F123456", None, False),
    ],
)
def test_a_tag_on_another_vehicle_is_flagged_at_entry(kind, tag_plate, entry_plate, flagged):
    assert tag_mismatch_at_entry(kind, tag_plate, entry_plate) is flagged


def _policy(id: int, vehicle_class: VehicleClass | None) -> FeePolicy:
    return FeePolicy(
        id=id, name=f"policy-{id}", vehicle_class=vehicle_class, mode=FeeMode.FLAT,
        flat_fee=0, currency="VND", is_active=True,
    )


def test_a_class_is_billed_on_its_own_policy_first():
    default, moto, car = _policy(1, None), _policy(2, MOTO), _policy(3, CAR)
    assert choose_policy([car, default, moto], MOTO) is moto


def test_a_class_without_a_policy_falls_back_to_the_class_less_default():
    default, moto = _policy(1, None), _policy(2, MOTO)
    assert choose_policy([moto, default], CAR) is default


def test_a_class_is_never_billed_on_another_class_policy():
    assert choose_policy([_policy(2, MOTO)], CAR) is None


def test_a_session_without_a_class_uses_only_the_default():
    moto, default = _policy(2, MOTO), _policy(5, None)
    assert choose_policy([moto, default], None) is default
    assert choose_policy([moto], None) is None


def test_the_lowest_id_wins_between_two_policies_of_one_class():
    """Migration 0004 leaves one active policy per class; were there ever two,
    the choice must not depend on the order the query returned them in."""
    older, newer = _policy(4, MOTO), _policy(9, MOTO)
    assert choose_policy([newer, older], MOTO) is older
    assert choose_policy([older, newer], MOTO) is older
    first_default, second_default = _policy(3, None), _policy(8, None)
    assert choose_policy([second_default, first_default], CAR) is first_default


def test_the_simulated_session_sweep_runs_before_the_card_sweep():
    """Section 3.5: a simulated card is released before sweep_cards_not_returned
    could block it, so the order inside the slow loop matters."""
    source = inspect.getsource(scheduler.slow_loop)
    assert source.index("sweep_open_sim_sessions") < source.index("sweep_cards_not_returned")


@pytest.mark.parametrize(
    ("typed", "readable"),
    [("59F123456", True), ("ZZ123", True), ("59f1-234.56", True), ("", False), (None, False)],
)
def test_typed_plate_readable_is_any_nonempty_plate(typed, readable):
    """Plan 4e decision 3: R5's "counts as a read plate"; an empty plate stays unreadable."""
    assert typed_plate_readable(typed) is readable


@pytest.mark.parametrize(
    ("plate", "readable", "last_plate", "last_readable", "answer"),
    [
        ("51K12345", True, "51K12345", True, True),
        ("51K67890", True, "51K12345", True, False),
        ("51K12345", False, "51K12345", True, None),
        (None, False, "51K12345", True, None),
        ("51K67890", True, None, False, None),
        ("51K67890", True, "51K12345", False, None),
    ],
)
def test_previous_vehicles_photo(plate, readable, last_plate, last_readable, answer):
    assert previous_vehicles_photo(plate, readable, last_plate, last_readable) is answer
