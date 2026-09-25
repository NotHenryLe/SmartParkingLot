"""The session engine against PostgreSQL: what db_scenarios/engine.py leaves
unpinned - spec 2026-09-24 section 6.1 (2b follow-up T2).

In-process on spl_pytest (tests/conftest.py), emptied before each test by
fresh_db. The admin events are recorded instead of published and the gate
commands dropped, so nothing reaches redis or the broker, and the run logs no
"publish failed" noise.
"""

from datetime import UTC, datetime, timedelta

import pytest
from sp_schemas import (
    CardEvent,
    CardKind,
    CardStatus,
    Direction,
    GateEvent,
    NodeKind,
    SessionStatus,
    VehicleClass,
    uuid7,
)
from sp_schemas.plate import format_plate
from sqlalchemy import func, select

from app.core import bus
from app.db import WorkerSessionLocal
from app.models import Alert, Card, Node, ParkingSession, Vehicle
from app.services import session_engine

pytestmark = pytest.mark.db

MOTO, CAR = VehicleClass.MOTORBIKE, VehicleClass.CAR
ROOMY = {
    "free": 20,
    "classes": [
        {"vehicle_class": "motorbike", "free": 10},
        {"vehicle_class": "car", "free": 10},
    ],
}
LANES = (
    ("gate-moto-in", "entry", "motorbike"),
    ("gate-moto-out", "exit", "motorbike"),
    ("gate-car-in", "entry", "car"),
    ("gate-car-out", "exit", "car"),
)


@pytest.fixture
def events(monkeypatch) -> list[dict]:
    """Every admin event the engine publishes, in order. Gate commands are
    dropped: what the engine decided shows in the database and in these."""
    published: list[dict] = []

    async def record(channel: str, payload: dict) -> None:
        published.append(payload)

    async def no_command(gate_id, action, reason, session_id=None) -> None:
        return None

    monkeypatch.setattr(bus, "publish", record)
    monkeypatch.setattr(session_engine, "send_gate_command", no_command)
    return published


def data(events: list[dict], kind: str) -> list[dict]:
    """The payloads of every event of one type."""
    return [event["data"] for event in events if event["type"] == kind]


async def add_lanes() -> None:
    async with WorkerSessionLocal() as db:
        for gate, direction, accepts in LANES:
            db.add(
                Node(
                    id=gate, kind=NodeKind.GATE, label=gate,
                    config={"direction": direction, "accepts": accepts},
                )
            )
        await db.commit()


async def add_tag(uid: str, plate: str, vehicle_class: VehicleClass) -> None:
    """A registered tag bound to its vehicle, as the cards API leaves one."""
    async with WorkerSessionLocal() as db:
        vehicle = Vehicle(
            plate_norm=plate, plate_text=format_plate(plate), vehicle_class=vehicle_class
        )
        db.add(vehicle)
        await db.flush()
        db.add(Card(uid=uid, kind=CardKind.REGISTERED, vehicle_id=vehicle.id))
        await db.commit()


async def capture(
    gate: str, direction: Direction, plate: str | None, reported=None
) -> None:
    event = GateEvent(
        event_id=uuid7(), node_id=gate, ts=datetime.now(UTC), sim=True,
        direction=direction, plate_norm=plate, plate_text=plate,
        plate_conf=0.95 if plate else None, vehicle_class=reported,
    )
    async with WorkerSessionLocal() as db:
        await session_engine.on_gate_event(db, event, ROOMY)


async def tap(gate: str, direction: Direction, uid: str) -> None:
    event = CardEvent(
        event_id=uuid7(), node_id=gate, ts=datetime.now(UTC), sim=True,
        card_uid=uid, direction=direction,
    )
    async with WorkerSessionLocal() as db:
        await session_engine.on_card_event(db, event, ROOMY)


async def open_session(uid: str) -> ParkingSession | None:
    async with WorkerSessionLocal() as db:
        query = select(ParkingSession).where(
            ParkingSession.card_uid == uid, ParkingSession.status == SessionStatus.OPEN
        )
        return (await db.execute(query)).scalars().first()


async def vehicle_class_of(plate: str) -> VehicleClass | None:
    async with WorkerSessionLocal() as db:
        query = select(Vehicle).where(Vehicle.plate_norm == plate)
        return (await db.execute(query)).scalars().one().vehicle_class


async def alert_count() -> int:
    async with WorkerSessionLocal() as db:
        return (await db.execute(select(func.count()).select_from(Alert))).scalar_one()


async def card_status(uid: str) -> CardStatus:
    async with WorkerSessionLocal() as db:
        return (await db.get(Card, uid)).status


# --- the admin events (spec 2026-09-17 section 3.4) ---------------------------------


async def test_a_held_exit_names_the_plate_it_expected_from_the_tag(fresh_db, events):
    """No entry plate was read, so the exit is compared with the registered
    tag's plate (decision B4), and the held-exit event says which plate that was."""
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
    it, so the entry is neither flagged nor alerted."""
    await add_lanes()
    await add_tag("REG0001", "59F123456", MOTO)
    await capture("gate-moto-in", Direction.ENTRY, "59F1234S6")
    await tap("gate-moto-in", Direction.ENTRY, "REG0001")
    session = await open_session("REG0001")
    assert not session.mismatch_flag and not session.needs_review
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
