"""The session and card rules against PostgreSQL - spec 2026-09-26 sections 2
and 3.1."""

from datetime import UTC, datetime, timedelta

import pytest
from sp_schemas import AlertKind, AlertSeverity, CardStatus, Direction, SessionStatus

from app.db import WorkerSessionLocal
from app.models import Alert, Card, ParkingSession
from app.services import session_engine

from .db_helpers import MOTO, add_lanes, add_tag, capture, card_status, data, open_session, tap

pytestmark = pytest.mark.db


async def test_a_lane_whose_class_has_no_active_bays_is_refused_as_full(fresh_db, events):
    """Every motorbike bay deleted or deactivated: summarise leaves the class
    out of the snapshot, and the motorbike lane closes instead of admitting
    against the car bays (decision D3)."""
    await add_lanes()
    only_cars = {"free": 7, "classes": [{"vehicle_class": "car", "free": 7}]}
    await tap("gate-moto-in", Direction.ENTRY, "GUEST-1", snapshot=only_cars)

    [reject] = data(events, "gate_reject")
    assert reject["reason"] == "LOT_FULL"
    [alert] = data(events, "alert")
    assert (alert["kind"], alert["message"]) == (
        "rejected_full", "Entry refused at gate-moto-in: no free motorbike bay",
    )
    assert await open_session("GUEST-1") is None


# --- a lost card at entry (spec 2026-09-26 section 2.1, decision D1) -----------


async def test_a_lost_card_is_refused_at_entry_and_stays_lost(fresh_db, events):
    """Refused exactly as a blocked card is, under the same reason and alert
    kind; the lost mark is kept."""
    await add_lanes()
    async with WorkerSessionLocal() as db:
        db.add(Card(uid="GUEST-1", status=CardStatus.LOST))
        await db.commit()
    await capture("gate-moto-in", Direction.ENTRY, "59K12345")
    await tap("gate-moto-in", Direction.ENTRY, "GUEST-1")

    [reject] = data(events, "gate_reject")
    assert reject["reason"] == "CARD_BLOCKED"
    [alert] = data(events, "alert")
    assert (alert["kind"], alert["severity"], alert["entity"]) == (
        "card_blocked", "warning", "card",
    )
    assert alert["message"] == "Lost card GUEST-1 presented at gate-moto-in"
    assert await card_status("GUEST-1") is CardStatus.LOST
    assert await open_session("GUEST-1") is None


async def test_a_blocked_card_keeps_its_message(fresh_db, events):
    await add_lanes()
    async with WorkerSessionLocal() as db:
        db.add(Card(uid="GUEST-1", status=CardStatus.BLOCKED))
        await db.commit()
    await tap("gate-moto-in", Direction.ENTRY, "GUEST-1")

    [alert] = data(events, "alert")
    assert alert["message"] == "Blocked card GUEST-1 presented at gate-moto-in"


# --- cards not returned (spec 2026-09-26 section 2.2, decision D2) -------------


def hours_ago(hours: float) -> datetime:
    return datetime.now(UTC) - timedelta(hours=hours)


async def add_overdue(uid: str) -> int:
    """An OPEN session that entered 25 hours ago, on an existing card; its id."""
    entered = hours_ago(25)
    async with WorkerSessionLocal() as db:
        ps = ParkingSession(
            card_uid=uid, status=SessionStatus.OPEN, sim=False, vehicle_class=MOTO,
            entry_ts=entered, created_at=entered,
        )
        db.add(ps)
        await db.commit()
        return ps.id


async def test_the_sweep_blocks_a_guest_card_alerts_a_tag_once_and_skips_a_lost_card(
    fresh_db, events
):
    """A registered tag is never blocked, and gets one warning per session; a
    guest card is blocked; a lost card is left as the operator marked it."""
    await add_tag("REG0001", "59F123456", MOTO)
    async with WorkerSessionLocal() as db:
        db.add_all([
            Card(uid="GUEST-1", status=CardStatus.IN_USE),
            Card(uid="GUEST-2", status=CardStatus.LOST),
        ])
        (await db.get(Card, "REG0001")).status = CardStatus.IN_USE
        await db.commit()
    tag_session = await add_overdue("REG0001")
    guest_session = await add_overdue("GUEST-1")
    await add_overdue("GUEST-2")

    for expected in (2, 0):
        async with WorkerSessionLocal() as db:
            assert await session_engine.sweep_cards_not_returned(db) == expected

    assert await card_status("REG0001") is CardStatus.IN_USE
    assert await card_status("GUEST-1") is CardStatus.BLOCKED
    assert await card_status("GUEST-2") is CardStatus.LOST
    alerts = data(events, "alert")
    assert [(alert["kind"], alert["entity_id"]) for alert in alerts] == [
        ("card_not_returned", "REG0001"), ("card_not_returned", "GUEST-1"),
    ]
    assert alerts[0]["message"] == (
        f"Registered tag REG0001 has been inside for more than 24 h (session {tag_session}); "
        "the tag stays active"
    )
    assert alerts[1]["message"] == (
        f"Card GUEST-1 not returned after 24 h (session {guest_session})"
    )


async def test_a_tags_alert_from_an_earlier_session_does_not_count_for_this_one(
    fresh_db, events
):
    await add_tag("REG0001", "59F123456", MOTO)
    async with WorkerSessionLocal() as db:
        (await db.get(Card, "REG0001")).status = CardStatus.IN_USE
        db.add(
            Alert(
                ts=hours_ago(30), kind=AlertKind.CARD_NOT_RETURNED,
                severity=AlertSeverity.WARNING, message="an earlier session's alert",
                entity="card", entity_id="REG0001",
            )
        )
        await db.commit()
    await add_overdue("REG0001")

    async with WorkerSessionLocal() as db:
        assert await session_engine.sweep_cards_not_returned(db) == 1
    assert await card_status("REG0001") is CardStatus.IN_USE
