"""Collapsing two sources into one displayed state - AD-3, FR-7.5, FR-5.7.

This is the platform's half of the dual-source design. The other half - the
hysteresis and N-of-M filter of FR-5.4 - belongs to the zone node in edge/, not
here: the node decides what it saw, the platform decides which source is shown.

recompute_canonical is a pure function of (slot, state row, now), so these tests
need no database.
"""

from datetime import datetime, timedelta, timezone

import pytest
from sp_schemas.enums import PrimarySource, SlotState, Source

from app.config import settings
from app.models import Slot, SlotStateRow
from app.services.slot_state import recompute_canonical

NOW = datetime(2026, 9, 7, 8, 0, 0, tzinfo=timezone.utc)
FRESH = NOW - timedelta(seconds=5)
STALE = NOW - timedelta(seconds=settings.source_silence_after_s + 10)


def make_slot(primary: PrimarySource = PrimarySource.CAMERA) -> Slot:
    return Slot(id=1, zone_id=1, code="A1", primary_source=primary, is_active=True)


def make_row(**kwargs) -> SlotStateRow:
    defaults = dict(
        slot_id=1,
        state=SlotState.UNKNOWN,
        camera_state=None,
        camera_updated_at=None,
        camera_fill_ratio=None,
        ultrasonic_state=None,
        ultrasonic_updated_at=None,
        ultrasonic_distance_mm=None,
        updated_at=NOW,
    )
    defaults.update(kwargs)
    return SlotStateRow(**defaults)


def test_primary_source_decides_when_both_are_fresh():
    """FR-7.5. The camera says free, the sonar says occupied; camera is primary,
    so free is what the board shows - and the disagreement is still visible
    because both per-source columns are kept."""
    slot = make_slot(PrimarySource.CAMERA)
    row = make_row(
        camera_state=SlotState.FREE, camera_updated_at=FRESH, camera_fill_ratio=0.05,
        ultrasonic_state=SlotState.OCCUPIED, ultrasonic_updated_at=FRESH,
        ultrasonic_distance_mm=900,
    )
    recompute_canonical(slot, row, NOW)
    assert row.state is SlotState.FREE
    assert row.source is Source.CAMERA
    assert row.camera_state is SlotState.FREE
    assert row.ultrasonic_state is SlotState.OCCUPIED


def test_switching_primary_source_switches_the_shown_state():
    """The same row, read with ultrasonic as primary, shows the other answer.
    This is what makes the dashboard's runtime switch meaningful."""
    row = make_row(
        camera_state=SlotState.FREE, camera_updated_at=FRESH, camera_fill_ratio=0.05,
        ultrasonic_state=SlotState.OCCUPIED, ultrasonic_updated_at=FRESH,
        ultrasonic_distance_mm=900,
    )
    recompute_canonical(make_slot(PrimarySource.ULTRASONIC), row, NOW)
    assert row.state is SlotState.OCCUPIED
    assert row.source is Source.ULTRASONIC
    assert row.distance_mm == 900


def test_falls_back_to_the_healthy_source_when_the_primary_is_stale():
    """Doc 01 section 7: when the zone camera is offline the board shows the
    ultrasonic count instead. row.source records the fallback, so the
    substitution is visible rather than silent."""
    slot = make_slot(PrimarySource.CAMERA)
    row = make_row(
        camera_state=SlotState.FREE, camera_updated_at=STALE,
        ultrasonic_state=SlotState.OCCUPIED, ultrasonic_updated_at=FRESH,
        ultrasonic_distance_mm=880,
    )
    recompute_canonical(slot, row, NOW)
    assert row.state is SlotState.OCCUPIED
    assert row.source is Source.ULTRASONIC


def test_unknown_when_nothing_is_fresh():
    """FR-5.7 and doc 06 rule 3: never hold a stale value and present it as
    current. Both sources silent means UNKNOWN, not 'whatever it said last'."""
    slot = make_slot()
    row = make_row(
        camera_state=SlotState.OCCUPIED, camera_updated_at=STALE,
        ultrasonic_state=SlotState.OCCUPIED, ultrasonic_updated_at=STALE,
    )
    recompute_canonical(slot, row, NOW)
    assert row.state is SlotState.UNKNOWN
    assert row.source is None
    assert row.fill_ratio is None and row.distance_mm is None


def test_a_source_reporting_unknown_is_skipped_not_shown():
    slot = make_slot(PrimarySource.CAMERA)
    row = make_row(
        camera_state=SlotState.UNKNOWN, camera_updated_at=FRESH,
        ultrasonic_state=SlotState.FREE, ultrasonic_updated_at=FRESH,
        ultrasonic_distance_mm=2400,
    )
    recompute_canonical(slot, row, NOW)
    assert row.state is SlotState.FREE
    assert row.source is Source.ULTRASONIC


def test_no_readings_at_all_is_unknown():
    row = make_row()
    recompute_canonical(make_slot(), row, NOW)
    assert row.state is SlotState.UNKNOWN


@pytest.mark.parametrize("primary", [PrimarySource.CAMERA, PrimarySource.ULTRASONIC])
def test_single_healthy_source_is_used_whichever_is_primary(primary):
    row = make_row(
        camera_state=SlotState.OCCUPIED, camera_updated_at=FRESH, camera_fill_ratio=0.8
    )
    recompute_canonical(make_slot(primary), row, NOW)
    assert row.state is SlotState.OCCUPIED
    assert row.source is Source.CAMERA
    assert row.fill_ratio == 0.8


# ---------------------------------------------------------------------------
# Regression: doc 06 section 4.3 mandates that nodes emit only on state change
# plus a 60 s keep-alive. Judging a source's liveness by how long ago it last
# spoke therefore contradicts the emission policy the spec requires, and made a
# healthy camera look dead after 30 s of (correct) silence. The display then
# fell back to the ultrasonic, flipped the shown state, and fired the linker -
# attributing a newly-arrived car to a slot nothing had happened in.
#
# Liveness belongs to the health service (heartbeat + LWT), which is what
# FR-5.7's "within 30 s" actually measures.
# ---------------------------------------------------------------------------
QUIET = NOW - timedelta(seconds=70)   # one keep-alive interval, entirely normal
SILENT = NOW - timedelta(seconds=settings.source_silence_after_s + 10)


def test_a_quiet_primary_source_still_wins():
    """70 s of silence is what an unchanged slot looks like, not a fault."""
    slot = make_slot(PrimarySource.CAMERA)
    row = make_row(
        camera_state=SlotState.FREE, camera_updated_at=QUIET, camera_fill_ratio=0.04,
        ultrasonic_state=SlotState.OCCUPIED, ultrasonic_updated_at=FRESH,
        ultrasonic_distance_mm=1310,
    )
    recompute_canonical(slot, row, NOW)
    assert row.state is SlotState.FREE, "a quiet camera must not be treated as dead"
    assert row.source is Source.CAMERA


def test_a_quiet_source_does_not_produce_a_spurious_transition():
    """The bug's actual damage: the fallback changed the canonical state, which
    the ingestor reads as FREE -> OCCUPIED and hands to the linker."""
    slot = make_slot(PrimarySource.CAMERA)
    row = make_row(
        state=SlotState.FREE,
        camera_state=SlotState.FREE, camera_updated_at=QUIET, camera_fill_ratio=0.04,
        ultrasonic_state=SlotState.OCCUPIED, ultrasonic_updated_at=FRESH,
    )
    before = SlotState(row.state)
    recompute_canonical(slot, row, NOW)
    assert SlotState(row.state) == before, "no source said anything new about this slot"


def test_a_genuinely_silent_source_is_still_given_up_on():
    """Fail safe is preserved: past source_silence_after_s the source is dropped,
    so a node that is heartbeating but whose pipeline has stalled cannot keep a
    stale value on the board indefinitely."""
    slot = make_slot(PrimarySource.CAMERA)
    row = make_row(
        camera_state=SlotState.FREE, camera_updated_at=SILENT,
        ultrasonic_state=SlotState.OCCUPIED, ultrasonic_updated_at=FRESH,
        ultrasonic_distance_mm=900,
    )
    recompute_canonical(slot, row, NOW)
    assert row.state is SlotState.OCCUPIED
    assert row.source is Source.ULTRASONIC


def test_silence_threshold_tolerates_at_least_two_keep_alives():
    """Guards the relationship rather than the number: whatever the threshold is
    set to, it must survive a missed keep-alive or this bug returns."""
    assert settings.source_silence_after_s >= 120, (
        "source_silence_after_s must exceed two 60 s keep-alive intervals"
    )
    assert settings.source_silence_after_s > settings.node_offline_after_s, (
        "source silence is a slower, different signal from node death"
    )
