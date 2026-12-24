"""The session engine against PostgreSQL: what db_scenarios/engine.py leaves
unpinned - spec 2026-09-24 section 6.1 (2b follow-up T2).

In-process on spl_pytest (tests/conftest.py), emptied before each test by
fresh_db. The admin events are recorded instead of published and the gate
commands dropped, so nothing reaches redis or the broker, and the run logs no
"publish failed" noise.
"""

from datetime import UTC, datetime, timedelta

import pytest
from sp_schemas import CardKind, CardStatus, Direction, SessionStatus, VehicleClass
from sqlalchemy import select

from app.db import WorkerSessionLocal
from app.models import Card, ParkingSession, Vehicle
from app.services import session_engine

from .db_helpers import (
    CAR,
    MOTO,
    add_lanes,
    add_tag,
    alert_count,
    capture,
    card_status,
    data,
    open_session,
    tap,
)

pytestmark = pytest.mark.db


async def vehicle_class_of(plate: str) -> VehicleClass | None:
    async with WorkerSessionLocal() as db:
        query = select(Vehicle).where(Vehicle.plate_norm == plate)
        return (await db.execute(query)).scalars().one().vehicle_class


# --- the admin events (spec 2026-09-17 section 3.4) ---------------------------------


async def test_a_held_exit_names_the_plate_it_expected_from_the_tag(fresh_db, events):
    """No entry plate was read, so the exit is compared with the registered
    tag's plate (plan 4d decision 4, as B4 had it), and the held-exit event says
    which plate that was."""
    await add_lanes()
    await add_tag("REG0001", "59F123456", MOTO)
    await capture("gate-moto-in", Direction.ENTRY, None)
    await tap("gate-moto-in", Direction.ENTRY, "REG0001")
    await capture("gate-moto-out", Direction.EXIT, "51K12345")
    await tap("gate-moto-out", Direction.EXIT, "REG0001")

    [pending] = data(events, "session_pending")
    assert (pending["vehicle_class"], pending["card_kind"]) == ("motorbike", None)
    [opened] = data(events, "session_open")
    assert (opened["vehicle_class"], opened["card_kind"]) == ("motorbike", "registered")
    [held] = data(events, "session_mismatch")
    assert held["expected_plate"] == "59F1-234.56"
    assert (held["plate_in"], held["plate_out"]) == (None, "51K-123.45")
    assert (held["vehicle_class"], held["card_kind"]) == ("motorbike", "registered")


async def test_a_closed_session_event_carries_its_class_and_card_kind(fresh_db, events):
    await add_lanes()
    await capture("gate-car-in", Direction.ENTRY, "51K12345")
    await tap("gate-car-in", Direction.ENTRY, "GUEST-1")
    await capture("gate-car-out", Direction.EXIT, "51K12345")
    await tap("gate-car-out", Direction.EXIT, "GUEST-1")

    [closed] = data(events, "session_closed")
    assert (closed["vehicle_class"], closed["card_kind"], closed["status"]) == (
        "car", "guest", "closed",
    )


# --- the engine's rules (spec 2026-09-17 sections 3.1, 3.3 and 3.5) -----------------


async def test_a_known_vehicle_without_a_class_takes_its_lanes(fresh_db, events):
    """A vehicle with no class gains the lane's; one with a class keeps it."""
    await add_lanes()
    async with WorkerSessionLocal() as db:
        db.add_all([
            Vehicle(plate_norm="59K12345", plate_text="59K-123.45"),
            Vehicle(plate_norm="51K12345", plate_text="51K-123.45", vehicle_class=CAR),
        ])
        await db.commit()
    await capture("gate-moto-in", Direction.ENTRY, "59K12345")
    await capture("gate-moto-in", Direction.ENTRY, "51K12345")
    assert await vehicle_class_of("59K12345") is MOTO
    assert await vehicle_class_of("51K12345") is CAR


async def test_a_node_reporting_its_lanes_class_raises_no_review(fresh_db, events):
    await add_lanes()
    await capture("gate-moto-in", Direction.ENTRY, "59K12345", reported=MOTO)
    await tap("gate-moto-in", Direction.ENTRY, "GUEST-1")
    session = await open_session("GUEST-1")
    assert session.vehicle_class is MOTO and not session.needs_review


async def test_a_tag_read_with_one_confusable_character_is_its_own_vehicle(
    fresh_db, events
):
    """59F1234S6 is 59F123456 with the second 5 read as S. plates_match accepts
    it, so the tag is no mismatch and nothing is alerted. The read itself is not a valid plate
    (S is no digit), so since plan 4d the entry is unreadable and still flagged for review."""
    await add_lanes()
    await add_tag("REG0001", "59F123456", MOTO)
    await capture("gate-moto-in", Direction.ENTRY, "59F1234S6")
    await tap("gate-moto-in", Direction.ENTRY, "REG0001")
    session = await open_session("REG0001")
    assert not session.mismatch_flag and not session.tag_mismatch
    assert session.plate_in_readable is False and session.needs_review
    assert await alert_count() == 0 and not data(events, "alert")


async def test_a_tag_read_with_a_valid_confusable_is_the_tag_and_unflagged(fresh_db, events):
    """59FI23456 is 59F123456 with the series digit read as I. Both are valid plates and
    plates_match takes the pair as one vehicle, so the entry is readable and nothing is flagged
    or alerted (the proof 4d's readability rule took from the test above)."""
    await add_lanes()
    await add_tag("REG0001", "59F123456", MOTO)
    await capture("gate-moto-in", Direction.ENTRY, "59FI23456")
    await tap("gate-moto-in", Direction.ENTRY, "REG0001")
    session = await open_session("REG0001")
    assert not session.mismatch_flag and not session.tag_mismatch
    assert session.plate_in_readable is True and not session.needs_review
    assert await alert_count() == 0 and not data(events, "alert")


async def test_the_sim_sweep_raises_no_alert_and_leaves_real_cards_alone(
    fresh_db, events
):
    """An old simulated session closes quietly and frees its card; a real one
    as old stays open, its card still in use."""
    three_hours_ago = datetime.now(UTC) - timedelta(hours=3)
    async with WorkerSessionLocal() as db:
        db.add_all([
            Card(uid="SIMG0001", status=CardStatus.IN_USE),
            Card(uid="REAL-0001", status=CardStatus.IN_USE),
        ])
        await db.flush()
        for uid, sim in (("SIMG0001", True), ("REAL-0001", False)):
            db.add(
                ParkingSession(
                    card_uid=uid, status=SessionStatus.OPEN, sim=sim,
                    vehicle_class=MOTO, entry_ts=three_hours_ago,
                    created_at=three_hours_ago,
                )
            )
        await db.commit()
    async with WorkerSessionLocal() as db:
        assert await session_engine.sweep_open_sim_sessions(db) == 1
    assert await alert_count() == 0 and not data(events, "alert")
    assert await card_status("SIMG0001") is CardStatus.AVAILABLE
    assert await card_status("REAL-0001") is CardStatus.IN_USE
    assert await open_session("REAL-0001") is not None


async def test_the_abandon_sweep_abandons_only_a_stale_capture_and_alerts_once(
    fresh_db, events
):
    """FR-4.3, one UPDATE ... RETURNING since plan 2c-3: a PENDING session older
    than the timeout is abandoned, with one INFO alert; a fresh one stays PENDING."""
    now = datetime.now(UTC)
    async with WorkerSessionLocal() as db:
        stale = ParkingSession(
            status=SessionStatus.PENDING, sim=False, vehicle_class=MOTO,
            entry_gate="gate-moto-in", created_at=now - timedelta(minutes=2),
        )
        fresh = ParkingSession(
            status=SessionStatus.PENDING, sim=False, vehicle_class=MOTO,
            entry_gate="gate-moto-in", created_at=now,
        )
        db.add_all([stale, fresh])
        await db.commit()
        stale_id, fresh_id = stale.id, fresh.id

    async with WorkerSessionLocal() as db:
        assert await session_engine.sweep_abandoned(db) == 1

    async with WorkerSessionLocal() as db:
        assert (await db.get(ParkingSession, stale_id)).status is SessionStatus.ABANDONED
        assert (await db.get(ParkingSession, fresh_id)).status is SessionStatus.PENDING
    assert await alert_count() == 1
    [alert] = data(events, "alert")
    assert (alert["kind"], alert["severity"], alert["entity_id"]) == (
        "session_abandoned", "info", str(stale_id),
    )
    assert alert["message"] == f"Session {stale_id} abandoned: no card presented within 60 s"


# --- what a session remembers about its card (spec 2026-10-01 section 5.1) ----


async def stored_card_facts(session_id: int) -> tuple:
    async with WorkerSessionLocal() as db:
        ps = await db.get(ParkingSession, session_id)
        return ps.card_kind, ps.tag_plate, ps.tag_mismatch


async def test_an_entry_stores_its_card_facts(fresh_db, events):
    await add_lanes()
    await add_tag("REG0001", "59F123456", MOTO)
    await capture("gate-moto-in", Direction.ENTRY, "59F123456")
    await tap("gate-moto-in", Direction.ENTRY, "REG0001")
    await capture("gate-moto-in", Direction.ENTRY, "59F199999")
    await tap("gate-moto-in", Direction.ENTRY, "GUEST-1")

    tagged = await open_session("REG0001")
    guest = await open_session("GUEST-1")
    assert await stored_card_facts(tagged.id) == (CardKind.REGISTERED, "59F123456", False)
    assert await stored_card_facts(guest.id) == (CardKind.GUEST, None, False)


async def test_a_tag_on_another_vehicle_is_stored_as_a_tag_mismatch(fresh_db, events):
    await add_lanes()
    await add_tag("REG0001", "59F123456", MOTO)
    await capture("gate-moto-in", Direction.ENTRY, "59F199999")
    await tap("gate-moto-in", Direction.ENTRY, "REG0001")

    ps = await open_session("REG0001")
    assert await stored_card_facts(ps.id) == (CardKind.REGISTERED, "59F123456", True)
    assert (ps.mismatch_flag, ps.needs_review) == (True, True)


async def test_a_misread_plates_match_accepts_is_no_tag_mismatch(fresh_db, events):
    """One confusable character (plates_match's own example, 1 read as I). The
    Review page's strict string compare used to flag it (2b follow-ups
    section 3); the stored verdict does not."""
    await add_lanes()
    await add_tag("REG0002", "51K12345", CAR)
    await capture("gate-car-in", Direction.ENTRY, "51KI2345")
    await tap("gate-car-in", Direction.ENTRY, "REG0002")

    ps = await open_session("REG0002")
    assert await stored_card_facts(ps.id) == (CardKind.REGISTERED, "51K12345", False)
    assert ps.mismatch_flag is False


async def test_a_tap_with_no_capture_stores_its_card_facts(fresh_db, events):
    await add_lanes()
    await add_tag("REG0001", "59F123456", MOTO)
    await tap("gate-moto-in", Direction.ENTRY, "REG0001")

    ps = await open_session("REG0001")
    assert await stored_card_facts(ps.id) == (CardKind.REGISTERED, "59F123456", False)


async def test_the_exit_compares_against_the_stored_tag_plate(fresh_db, events):
    """No entry plate was read, so the exit checks the tag's plate: the one stored
    at entry, even after the vehicle row has changed (spec 2026-10-01 section
    5.1). The engine used to look the plate up again, and held this barrier."""
    await add_lanes()
    await add_tag("REG0001", "59F123456", MOTO)
    await tap("gate-moto-in", Direction.ENTRY, "REG0001")
    async with WorkerSessionLocal() as db:
        query = select(Vehicle).where(Vehicle.plate_norm == "59F123456")
        (await db.execute(query)).scalars().one().plate_norm = "59F177777"
        await db.commit()

    await capture("gate-moto-out", Direction.EXIT, "59F123456")
    await tap("gate-moto-out", Direction.EXIT, "REG0001")

    assert await open_session("REG0001") is None
    assert data(events, "session_mismatch") == []


async def test_a_gate_without_photos_keeps_its_older_captures(fresh_db, events):
    """Its captures come over MQTT, one per vehicle: an older one is not this vehicle's."""
    await add_lanes()
    older = await capture("gate-moto-in", Direction.ENTRY, "59K12345")
    newer = await capture("gate-moto-in", Direction.ENTRY, "59K67890")
    await tap("gate-moto-in", Direction.ENTRY, "GUEST-1")
    async with WorkerSessionLocal() as db:
        assert (await db.get(ParkingSession, newer)).status is SessionStatus.OPEN
        assert (await db.get(ParkingSession, older)).status is SessionStatus.PENDING
