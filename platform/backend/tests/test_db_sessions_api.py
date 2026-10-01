"""The sessions API against PostgreSQL - spec 2026-09-24 section 6.1 (2b
follow-up T4): the CSV export's vehicle_class column, and what patch_session
returns, force-close included.

In-process on spl_pytest (tests/conftest.py), through the ASGI app with a real
operator's token. httpx's ASGI transport sends no lifespan events, so MQTT and
the scheduler never start.
"""

import csv
import io
from datetime import UTC, datetime, timedelta

import pytest
from sp_schemas import CardKind, CardStatus, SessionStatus
from sqlalchemy import select

from app.db import WorkerSessionLocal
from app.models import AuditLog, Card, ParkingSession

from .db_helpers import CAR, MOTO, api, auth_headers

pytestmark = pytest.mark.db

UTF8_BOM = "\ufeff"


async def add_session(uid: str, card_status=CardStatus.AVAILABLE, **fields) -> int:
    """A card and one session on it. The session's id."""
    async with WorkerSessionLocal() as db:
        db.add(Card(uid=uid, status=card_status))
        await db.flush()
        session = ParkingSession(card_uid=uid, **fields)
        db.add(session)
        await db.commit()
        return session.id


async def card_status_of(uid: str) -> CardStatus:
    async with WorkerSessionLocal() as db:
        return (await db.get(Card, uid)).status


async def test_the_sessions_csv_carries_each_sessions_class(fresh_db):
    headers = await auth_headers()
    hour_ago = datetime.now(UTC) - timedelta(hours=1)
    for minute, (uid, vehicle_class) in enumerate(
        [("GUEST-1", MOTO), ("GUEST-2", CAR), ("GUEST-3", None)]
    ):
        created = hour_ago + timedelta(minutes=minute)
        await add_session(
            uid, status=SessionStatus.CLOSED, vehicle_class=vehicle_class,
            entry_ts=created, exit_ts=created + timedelta(minutes=30),
            created_at=created,
        )
    async with api() as client:
        response = await client.get("/api/v1/export/sessions.csv", headers=headers)
    assert response.status_code == 200, response.text
    assert response.text.startswith(UTF8_BOM)
    rows = list(csv.DictReader(
        io.StringIO(response.text.removeprefix(UTF8_BOM))
    ))
    assert [(row["card_uid"], row["vehicle_class"]) for row in rows] == [
        ("GUEST-1", "motorbike"), ("GUEST-2", "car"), ("GUEST-3", ""),
    ]


async def test_a_force_close_returns_the_closed_session_and_frees_its_card(fresh_db):
    headers = await auth_headers()
    entry = datetime.now(UTC) - timedelta(hours=1)
    session_id = await add_session(
        "GUEST-1", card_status=CardStatus.IN_USE, status=SessionStatus.OPEN,
        card_kind=CardKind.GUEST, vehicle_class=MOTO, plate_in="59K12345",
        entry_ts=entry, created_at=entry,
    )
    async with api() as client:
        response = await client.patch(
            f"/api/v1/sessions/{session_id}",
            json={"force_close": True, "note": "left without tapping"},
            headers=headers,
        )
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["id"], body["status"], body["plate_in"]) == (
        session_id, "force_closed", "59K-123.45",
    )
    assert body["exit_ts"] is not None and body["duration_s"] >= 3600
    assert (body["vehicle_class"], body["card_kind"]) == ("motorbike", "guest")
    assert await card_status_of("GUEST-1") is CardStatus.AVAILABLE
    async with WorkerSessionLocal() as db:
        query = select(AuditLog).where(AuditLog.action == "session.patch")
        [row] = (await db.execute(query)).scalars().all()
    assert row.detail == {
        "changes": {"status": ["open", "force_closed"]}, "note": "left without tapping",
    }


async def test_a_plate_correction_returns_the_display_form_and_keeps_the_ocrs(fresh_db):
    """The correction answers in display form and keeps the OCR's answer; a
    closed session cannot be force-closed."""
    headers = await auth_headers()
    entry = datetime.now(UTC) - timedelta(hours=2)
    session_id = await add_session(
        "GUEST-1", status=SessionStatus.CLOSED, vehicle_class=MOTO,
        plate_in="59K12345", entry_ts=entry, exit_ts=entry + timedelta(hours=1),
        created_at=entry,
    )
    async with api() as client:
        corrected = await client.patch(
            f"/api/v1/sessions/{session_id}", json={"plate_in": "59K-123.46"},
            headers=headers
        )
        again = await client.patch(
            f"/api/v1/sessions/{session_id}", json={"force_close": True},
            headers=headers
        )
    assert corrected.status_code == 200, corrected.text
    body = corrected.json()
    assert (body["plate_in"], body["plate_in_original"]) == ("59K-123.46", "59K-123.45")
    assert again.status_code == 409, again.text
    assert again.json()["detail"] == "Session is already closed"


async def test_a_plate_correction_recomputes_the_tag_mismatch(fresh_db, events):
    """Spec 2026-10-01 section 5.2: the corrected plate is the tag's own, so the
    tag was not on another vehicle. mismatch_flag stays the operator's to clear."""
    headers = await auth_headers()
    async with WorkerSessionLocal() as db:
        ps = ParkingSession(
            status=SessionStatus.OPEN, card_kind=CardKind.REGISTERED, tag_plate="59F123456",
            plate_in="59F199999", tag_mismatch=True, mismatch_flag=True, needs_review=True,
            created_at=datetime.now(UTC),
        )
        db.add(ps)
        await db.commit()
        session_id = ps.id
    async with api() as client:
        response = await client.patch(
            f"/api/v1/sessions/{session_id}", json={"plate_in": "59F1-234.56"}, headers=headers
        )

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["tag_mismatch"], body["mismatch_flag"], body["tag_plate"]) == (
        False, True, "59F1-234.56"
    )
    async with WorkerSessionLocal() as db:
        query = select(AuditLog).where(AuditLog.action == "session.patch")
        entry = (await db.execute(query)).scalars().one()
    assert entry.detail["changes"]["tag_mismatch"] == [True, False]
