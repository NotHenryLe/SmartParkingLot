"""False alarms at the gates, pure - plan 5a, spec 2026-12-23 section 7.5."""

import pytest
from sp_schemas import (
    DetectionOrigin,
    DuplicateOutcome,
    ExitHoldReason,
    ExitVerdict,
    GateCheck,
    VehicleClass,
)
from sp_schemas.recognition import GateCheckRow

from app.services import gate_check_stats
from app.services.gate_check_stats import CaseRow, HeldRow, summarise
from app.services.recognition_rules import wilson

CAMERA, UPLOAD = DetectionOrigin.CAMERA, DetectionOrigin.UPLOAD
MOTO, CAR = VehicleClass.MOTORBIKE, VehicleClass.CAR
RIGHT, WRONG = ExitVerdict.RIGHT_VEHICLE, ExitVerdict.WRONG_VEHICLE
LOOKS = ExitHoldReason.APPEARANCE_MISMATCH


def held(
    verdict: ExitVerdict | None = None,
    held_s: float | None = None,
    *,
    reason: ExitHoldReason | None = LOOKS,
    origin: DetectionOrigin = CAMERA,
    vehicle_class: VehicleClass | None = CAR,
) -> HeldRow:
    return HeldRow(origin, vehicle_class, reason, verdict, held_s)


def only_row(rows: list[HeldRow], cases: tuple = ()) -> GateCheckRow:
    camera, upload = summarise(rows, list(cases)).groups
    assert upload.rows == []
    [row] = camera.rows
    return row


def test_summarise_counts_and_intervals():
    row = only_row(
        [held(RIGHT, 60), held(RIGHT, 90), held(WRONG, 300), held(reason=None)]
    )
    assert (row.check, row.vehicle_class) == (GateCheck.APPEARANCE, CAR)
    assert (row.held, row.warned, row.right, row.wrong, row.unanswered) == (3, 1, 2, 1, 1)
    assert row.median_hold_s == 90
    assert row.false_share == pytest.approx(2 / 3)
    assert (row.ci_low, row.ci_high) == wilson(2, 3)
    assert row.outcomes == {}


def test_summarise_a_warned_vehicle_answered_wrong_and_one_still_held():
    row = only_row([held(WRONG, reason=None), held()])
    assert (row.held, row.warned, row.right, row.wrong, row.unanswered) == (1, 1, 0, 1, 1)
    assert row.false_share == 0.0
    assert row.median_hold_s is None


def test_summarise_duplicate_outcomes():
    cases = [CaseRow(CAMERA, CAR, outcome) for outcome in (*DuplicateOutcome, None)]
    # The two held sessions' own answers are not counted a second time.
    sessions = [
        held(RIGHT, 40, reason=ExitHoldReason.DUPLICATE_PLATE),
        held(WRONG, reason=ExitHoldReason.DUPLICATE_PLATE),
    ]
    row = only_row(sessions, cases)
    assert row.check == GateCheck.DUPLICATE_PLATE
    assert (row.held, row.warned, row.right, row.wrong, row.unanswered) == (2, 5, 3, 1, 1)
    assert row.median_hold_s == 40
    assert row.false_share == 0.75
    assert row.outcomes == {outcome: 1 for outcome in DuplicateOutcome}


def test_summarise_rows_follow_the_enums_in_each_group():
    rows = [
        held(reason=LOOKS, vehicle_class=CAR),
        held(reason=LOOKS, vehicle_class=MOTO),
        held(reason=ExitHoldReason.PLATE_UNREADABLE),
        held(reason=ExitHoldReason.PLATE_MISMATCH),
        held(reason=ExitHoldReason.PLATE_MISMATCH, origin=UPLOAD),
    ]
    camera, upload = summarise(rows, [CaseRow(CAMERA, MOTO, None)]).groups
    assert [(r.check, r.vehicle_class) for r in camera.rows] == [
        (GateCheck.PLATE_MISMATCH, CAR),
        (GateCheck.PLATE_UNREADABLE, CAR),
        (GateCheck.APPEARANCE, MOTO),
        (GateCheck.APPEARANCE, CAR),
        (GateCheck.DUPLICATE_PLATE, MOTO),
    ]
    # A case nobody has decided gives no share.
    assert (camera.rows[-1].false_share, camera.rows[-1].ci_low) == (None, None)
    assert [(r.check, r.held) for r in upload.rows] == [(GateCheck.PLATE_MISMATCH, 1)]


@pytest.mark.parametrize("reason", ExitHoldReason)
def test_summarise_every_hold_reason_has_its_own_check(reason):
    row = only_row([held(reason=reason)])
    assert (row.check, row.held) == (gate_check_stats._CHECK_OF[reason], 1)
    assert len(set(gate_check_stats._CHECK_OF.values())) == len(ExitHoldReason)


def test_summarise_a_hold_reason_without_a_check_is_an_error(monkeypatch):
    """Not a hold counted under appearance, which would raise that check's false alarms."""
    monkeypatch.delitem(gate_check_stats._CHECK_OF, ExitHoldReason.PLATE_UNREADABLE)
    with pytest.raises(KeyError):
        summarise([held(reason=ExitHoldReason.PLATE_UNREADABLE)], [])


def test_summarise_empty_has_both_groups():
    stats = summarise([], [])
    assert [(g.origin, g.rows) for g in stats.groups] == [(CAMERA, []), (UPLOAD, [])]
