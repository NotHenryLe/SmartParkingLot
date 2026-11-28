"""The gate-integration contract (plan 4d, Task 1)."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from sp_schemas import AlertKind, GateEvent, PlateIssue
from sp_schemas.api import SessionOut
from sp_schemas.recognition import ReleaseIn, SendToGateIn, SimReleaseIn


def _gate_event(**over):
    base = {
        "event_id": str(uuid4()),
        "node_id": "gate-in-1",
        "ts": datetime.now(UTC).isoformat(),
        "sim": True,
        "direction": "entry",
        "plate_text": "51K-123.45",
        "plate_norm": "51K12345",
        "plate_conf": 0.93,
    }
    base.update(over)
    return base


def _session_fields():
    return {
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


def test_gate_event_without_issues_still_validates():
    assert GateEvent(**_gate_event()).plate_issues is None


def test_gate_event_carries_plate_issues():
    ev = GateEvent(**_gate_event(plate_issues=["plate_blurry", "no_plate"]))
    back = GateEvent.model_validate_json(ev.model_dump_json())
    assert back.plate_issues == [PlateIssue.PLATE_BLURRY, PlateIssue.NO_PLATE]


def test_new_alert_kinds_fit_the_column():
    assert all(len(k.value) <= 32 for k in AlertKind)
    assert AlertKind.GATE_UNREADABLE_STREAK == "gate_unreadable_streak"


def test_session_out_defaults():
    s = SessionOut(**_session_fields())
    assert s.held is False
    assert s.plate_in_issues == []
    assert s.plate_out_issues == []
    assert s.exit_hold_reason is None
    assert s.released_by is None


def test_release_in_normalises_plate():
    assert ReleaseIn(plate_out="51k-123.45").plate_out == "51K12345"
    with pytest.raises(ValidationError, match="Not a plate"):
        ReleaseIn(plate_out="51K1234567890")


def test_send_to_gate_in_card_length():
    assert SendToGateIn(gate_id="g", card_uid="A").card_uid == "A"
    with pytest.raises(ValidationError):
        SendToGateIn(gate_id="g", card_uid="")
    with pytest.raises(ValidationError):
        SendToGateIn(gate_id="g", card_uid="x" * 33)


def test_input_lengths_are_bounded():
    assert ReleaseIn(note="n" * 256).note == "n" * 256
    with pytest.raises(ValidationError):
        ReleaseIn(note="n" * 257)
    assert SendToGateIn(gate_id="g" * 64).gate_id == "g" * 64
    with pytest.raises(ValidationError):
        SendToGateIn(gate_id="g" * 65)
    assert SimReleaseIn(gate_id="g" * 64, card_uid="u" * 32).card_uid == "u" * 32
    with pytest.raises(ValidationError):
        SimReleaseIn(gate_id="g" * 65, card_uid="u")
    with pytest.raises(ValidationError):
        SimReleaseIn(gate_id="g", card_uid="u" * 33)
    with pytest.raises(ValidationError):
        SimReleaseIn(gate_id="g", card_uid="")


def test_gate_event_plate_issues_says_what_a_node_without_inference_sends():
    """4d final review M11: FR-1.5 at the exit depends on a node sending inference_failed."""
    text = GateEvent.model_fields["plate_issues"].description
    assert "inference_failed" in text and "FR-1.5" in text


def test_release_in_plate_out_bounds():
    """4d deferred minor: the release's typed plate shares the label normaliser and its limit."""
    assert ReleaseIn(plate_out="51K123456789").plate_out == "51K123456789"
    with pytest.raises(ValidationError):
        ReleaseIn(plate_out="51K1234567890")
    assert ReleaseIn(plate_out="").plate_out is None
    assert ReleaseIn(plate_out=None).plate_out is None
    with pytest.raises(ValidationError):
        ReleaseIn(plate_out="!!!")
    assert ReleaseIn(plate_out=" 59f1-234.56 ").plate_out == "59F123456"
