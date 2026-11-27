"""Entry captures record their issues and origin, and an unreadable entry plate flags the session
(plan 4d Task 4, R5), against spl_pytest."""

import pytest
from sp_schemas import (
    AlertKind,
    AlertSeverity,
    DetectionOrigin,
    Direction,
    PlateIssue,
    PlateSource,
)
from sqlalchemy import func, select

from app.db import WorkerSessionLocal
from app.models import Alert, Detection, ParkingSession, Vehicle

from .db_helpers import add_lanes, capture

pytestmark = pytest.mark.db

GATE = "gate-moto-in"
PLATE = "59X112345"


async def session_row(session_id: int) -> ParkingSession:
    async with WorkerSessionLocal() as db:
        return await db.get(ParkingSession, session_id)


async def alerts_of(kind: AlertKind) -> list[Alert]:
    async with WorkerSessionLocal() as db:
        return list((await db.execute(select(Alert).where(Alert.kind == kind))).scalars())


async def vehicle_count() -> int:
    async with WorkerSessionLocal() as db:
        return (await db.execute(select(func.count()).select_from(Vehicle))).scalar_one()


async def test_db_unreadable_entry_flags_and_alerts(fresh_db, events):
    await add_lanes()
    sid = await capture(GATE, Direction.ENTRY, PLATE, conf=0.5, sim=False)
    row = await session_row(sid)
    assert row.needs_review is True
    assert row.plate_in_readable is False
    alerts = await alerts_of(AlertKind.ENTRY_PLATE_UNREADABLE)
    assert len(alerts) == 1
    assert alerts[0].severity is AlertSeverity.INFO
    assert f"session {sid}" in alerts[0].message
    assert GATE in alerts[0].message
    assert "low confidence" in alerts[0].message


async def test_db_unreadable_entry_message_names_the_issues(fresh_db, events):
    await add_lanes()
    await capture(GATE, Direction.ENTRY, PLATE, issues=[PlateIssue.PLATE_BLURRY], sim=False)
    (alert,) = await alerts_of(AlertKind.ENTRY_PLATE_UNREADABLE)
    assert "plate_blurry" in alert.message


async def test_db_unreadable_sim_entry_raises_no_alert(fresh_db, events):
    await add_lanes()
    sid = await capture(GATE, Direction.ENTRY, PLATE, conf=0.5, sim=True)
    row = await session_row(sid)
    assert row.plate_in_readable is False
    assert row.needs_review is True
    assert await alerts_of(AlertKind.ENTRY_PLATE_UNREADABLE) == []


async def test_db_readable_entry_records_source(fresh_db, events):
    await add_lanes()
    sid = await capture(GATE, Direction.ENTRY, PLATE)
    row = await session_row(sid)
    assert row.plate_in_source is PlateSource.OCR
    assert row.plate_in_readable is True
    assert row.plate_in_issues == []
    assert row.needs_review is False


async def test_db_upload_entry_skips_vehicle_registry(fresh_db, events):
    await add_lanes()
    sid = await capture(GATE, Direction.ENTRY, PLATE, origin=DetectionOrigin.UPLOAD)
    row = await session_row(sid)
    assert row.vehicle_id is None
    assert await vehicle_count() == 0


async def test_db_detection_stores_issues_and_origin(fresh_db, events):
    await add_lanes()
    await capture(
        GATE, Direction.ENTRY, PLATE, issues=[PlateIssue.PLATE_BLURRY],
        origin=DetectionOrigin.UPLOAD, recognition_id=7,
    )
    async with WorkerSessionLocal() as db:
        det = (await db.execute(select(Detection))).scalars().one()
    assert det.plate_issues == ["plate_blurry"]
    assert det.origin is DetectionOrigin.UPLOAD
    assert det.recognition_id == 7


async def test_db_streak_alert_once(fresh_db, events):
    await add_lanes()
    for _ in range(4):
        await capture(GATE, Direction.ENTRY, PLATE, conf=0.5)
    alerts = await alerts_of(AlertKind.GATE_UNREADABLE_STREAK)
    assert len(alerts) == 1
    assert alerts[0].severity is AlertSeverity.WARNING
    assert alerts[0].entity == "gate"
    assert alerts[0].entity_id == GATE


async def test_db_unreadable_uploads_do_not_trip_the_streak(fresh_db, events):
    """Ruling R5: the streak is a camera-health signal, and an upload is not the camera.
    Simulated camera captures still count."""
    await add_lanes()
    for _ in range(4):
        await capture(GATE, Direction.ENTRY, PLATE, conf=0.5, origin=DetectionOrigin.UPLOAD)
    assert await alerts_of(AlertKind.GATE_UNREADABLE_STREAK) == []
    for _ in range(3):
        await capture(GATE, Direction.ENTRY, PLATE, conf=0.5, sim=True)
    assert len(await alerts_of(AlertKind.GATE_UNREADABLE_STREAK)) == 1


async def test_db_streak_needs_the_threshold_and_is_per_gate(fresh_db, events):
    await add_lanes()
    await capture(GATE, Direction.ENTRY, PLATE, conf=0.5)
    await capture(GATE, Direction.ENTRY, PLATE, conf=0.5)
    await capture("gate-car-in", Direction.ENTRY, PLATE, conf=0.5)
    assert await alerts_of(AlertKind.GATE_UNREADABLE_STREAK) == []
