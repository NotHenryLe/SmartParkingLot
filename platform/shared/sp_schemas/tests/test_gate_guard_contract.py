"""The contract for vehicle holds, duplicate plates and the guard's answer (plan 5a, Task 1)."""

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from sp_schemas import (
    AlertKind,
    ColorName,
    DuplicateOutcome,
    ExitHoldReason,
    ExitVerdict,
    GateCheck,
    PlateIssue,
    RejectReason,
    colours_compatible,
)
from sp_schemas.api import DuplicateOut, SessionOut
from sp_schemas.recognition import (
    DuplicateCheckedIn,
    ExitVerdictIn,
    GateCheckRow,
    RecognitionSettings,
)

OLD_FIELDS = {
    "id": 1,
    "card_uid": "A1",
    "vehicle_id": None,
    "slot_id": None,
    "link_confidence": None,
    "plate_in": None,
    "plate_in_conf": None,
    "plate_out": None,
    "plate_out_conf": None,
    "vehicle_type": None,
    "color_name": None,
    "color_hex": None,
    "entry_gate": None,
    "exit_gate": None,
    "entry_ts": None,
    "exit_ts": None,
    "duration_s": None,
    "fee": None,
    "status": "open",
    "needs_review": False,
    "mismatch_flag": False,
    "sim": False,
    "image_in_ref": None,
    "image_out_ref": None,
    "plate_crop_in_ref": None,
    "plate_crop_out_ref": None,
    "created_at": datetime.now(UTC),
}


def test_new_values_fit_the_column():
    for enum in (ExitHoldReason, AlertKind, ExitVerdict, DuplicateOutcome):
        assert all(len(member.value) <= 32 for member in enum)


def test_the_new_values():
    assert ExitHoldReason("appearance_mismatch") is ExitHoldReason.APPEARANCE_MISMATCH
    assert ExitHoldReason("duplicate_plate") is ExitHoldReason.DUPLICATE_PLATE
    assert AlertKind("duplicate_plate") is AlertKind.DUPLICATE_PLATE
    assert [v.value for v in ExitVerdict] == ["right_vehicle", "wrong_vehicle"]
    assert [o.value for o in DuplicateOutcome] == [
        "stale_session", "misread", "copied_plate", "both_right",
    ]
    assert [c.value for c in GateCheck] == [
        "plate_mismatch", "plate_unreadable", "appearance", "duplicate_plate",
    ]


def test_the_values_of_a_second_card_while_a_vehicle_is_held():
    assert AlertKind.CARD_WHILE_HELD == "card_while_held"
    assert RejectReason.VEHICLE_HELD == "VEHICLE_HELD"


def test_the_alert_of_an_entry_without_photos():
    assert AlertKind.ENTRY_CAMERA_OUTAGE == "entry_camera_outage"


def test_session_out_fills_the_new_lists():
    out = SessionOut.model_validate(
        {**OLD_FIELDS, "appearance_reasons": None, "duplicates": None}
    )
    assert (out.appearance_reasons, out.duplicates, out.exit_verdict) == ([], [], None)


def test_session_out_still_accepts_the_old_fields_alone():
    out = SessionOut.model_validate(OLD_FIELDS)
    assert (out.appearance_reasons, out.duplicates) == ([], [])
    assert (out.exit_verdict_by, out.exit_verdict_at) == (None, None)
    assert (out.vehicle_type_out, out.color_name_out) == (None, None)


def test_a_duplicate_case_is_carried_on_its_session():
    case = {
        "case_id": 3,
        "session_id": 2,
        "plate": "51K-123.45",
        "status": "open",
        "entry_gate": "gate-in-1",
        "entry_ts": datetime.now(UTC),
        "vehicle_type": None,
        "color_name": "white",
        "recognition_in_id": None,
        "image_in_ref": None,
        "this_checked": False,
        "other_checked": True,
        "opened_at": datetime.now(UTC),
        "closed_at": None,
        "outcome": None,
        "blocks": True,
    }
    out = SessionOut.model_validate({**OLD_FIELDS, "duplicates": [case]})
    assert out.duplicates == [DuplicateOut.model_validate(case)]


def test_the_motorbike_hold_is_off_by_default_and_for_a_stored_row_without_it():
    stored = RecognitionSettings().model_dump()
    del stored["motorbike_similarity_hold"]
    assert RecognitionSettings.model_validate(stored).motorbike_similarity_hold is False


def test_the_plate_must_be_on_a_vehicle_by_default_and_for_a_stored_row_without_it():
    stored = RecognitionSettings().model_dump()
    del stored["require_plate_on_vehicle"]
    assert RecognitionSettings.model_validate(stored).require_plate_on_vehicle is True


def test_the_two_gate_issues_come_before_inference_failed():
    assert [i.value for i in PlateIssue][-3:] == [
        "plate_not_on_vehicle", "several_plates", "inference_failed",
    ]


def test_a_verdict_must_be_stated_even_when_it_is_null():
    assert ExitVerdictIn.model_validate({"verdict": None}).verdict is None
    with pytest.raises(ValidationError):
        ExitVerdictIn.model_validate({"note": "x"})


@pytest.mark.parametrize(
    "model,fields", [(ExitVerdictIn, {"verdict": None}), (DuplicateCheckedIn, {})]
)
def test_a_note_is_at_most_256_characters(model, fields):
    assert model(**fields, note="x" * 256).note == "x" * 256
    with pytest.raises(ValidationError):
        model(**fields, note="x" * 257)


def test_a_stats_row_without_outcomes_has_none():
    row = GateCheckRow(
        check=GateCheck.APPEARANCE, vehicle_class=None, held=0, warned=0, right=0, wrong=0,
        unanswered=0, false_share=None, ci_low=None, ci_high=None, median_hold_s=None,
    )
    assert row.outcomes == {}


@pytest.mark.parametrize(
    "a,b,ok",
    [
        ("white", "silver", True),
        ("grey", "silver", True),
        ("black", "grey", True),
        ("white", "grey", False),
        ("red", "red", True),
        ("red", "blue", False),
    ],
)
def test_colours_compatible(a, b, ok):
    assert colours_compatible(ColorName(a), ColorName(b)) is ok
