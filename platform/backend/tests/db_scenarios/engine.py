"""The session engine against a real PostgreSQL - spec 2026-09-17 sections 3.1-3.5.

Run by tests/test_db_scenarios.py (platform/check.py --only db) on its own
freshly migrated throwaway database, never on `spl`. Gate commands are
recorded instead of published, and the harness points REDIS_URL at a closed
port, so nothing reaches the live stack.
"""

import asyncio
from datetime import UTC, datetime, time, timedelta

from sp_schemas import (
    AlertKind,
    CardEvent,
    CardKind,
    CardStatus,
    Direction,
    ExitHoldReason,
    FeeMode,
    GateAction,
    GateEvent,
    NodeKind,
    SessionStatus,
    VehicleClass,
    uuid7,
)
from sqlalchemy import func, select

from app.db import WorkerSessionLocal
from app.models import Alert, Card, FeePolicy, Node, ParkingSession, Vehicle
from app.services import session_engine

COMMANDS: list[tuple[str, GateAction, str, int | None]] = []


async def record_command(gate_id, action, reason, session_id=None):
    COMMANDS.append((gate_id, action, reason, session_id))


session_engine.send_gate_command = record_command

MOTO, CAR = VehicleClass.MOTORBIKE, VehicleClass.CAR
ROOMY = {
    "free": 20,
    "classes": [{"vehicle_class": "motorbike", "free": 10}, {"vehicle_class": "car", "free": 10}],
}
MOTO_FULL = {
    "free": 10,
    "classes": [{"vehicle_class": "motorbike", "free": 0}, {"vehicle_class": "car", "free": 10}],
}


def now() -> datetime:
    return datetime.now(UTC)


def capture(gate, direction, plate, reported=None) -> GateEvent:
    return GateEvent(
        event_id=uuid7(),
        node_id=gate,
        ts=now(),
        sim=True,
        direction=direction,
        plate_norm=plate,
        plate_text=plate,
        plate_conf=0.95 if plate else None,
        vehicle_class=reported,
    )


def tap(gate, direction, uid) -> CardEvent:
    return CardEvent(
        event_id=uuid7(), node_id=gate, ts=now(), sim=True, card_uid=uid, direction=direction
    )


async def open_session(uid):
    async with WorkerSessionLocal() as db:
        return (
            await db.execute(
                select(ParkingSession).where(
                    ParkingSession.card_uid == uid, ParkingSession.status == SessionStatus.OPEN
                )
            )
        ).scalars().first()


async def by_id(session_id):
    async with WorkerSessionLocal() as db:
        return await db.get(ParkingSession, session_id)


async def alert_count(kind):
    async with WorkerSessionLocal() as db:
        return (
            await db.execute(select(func.count()).select_from(Alert).where(Alert.kind == kind))
        ).scalar_one()


async def enter(gate, plate, uid, snapshot=ROOMY, reported=None):
    """A capture then a tap, as a gate node sends them; the card's open session, if one opened."""
    async with WorkerSessionLocal() as db:
        await session_engine.on_gate_event(
            db, capture(gate, Direction.ENTRY, plate, reported), snapshot
        )
    async with WorkerSessionLocal() as db:
        await session_engine.on_card_event(db, tap(gate, Direction.ENTRY, uid), snapshot)
    return await open_session(uid)


async def leave(gate, plate, uid):
    async with WorkerSessionLocal() as db:
        await session_engine.on_gate_event(db, capture(gate, Direction.EXIT, plate), ROOMY)
    async with WorkerSessionLocal() as db:
        await session_engine.on_card_event(db, tap(gate, Direction.EXIT, uid), ROOMY)


async def setup() -> None:
    async with WorkerSessionLocal() as db:
        for gate, direction, accepts in (
            ("gate-moto-in", "entry", "motorbike"), ("gate-moto-out", "exit", "motorbike"),
            ("gate-car-in", "entry", "car"), ("gate-car-out", "exit", "car"),
        ):
            db.add(
                Node(
                    id=gate,
                    kind=NodeKind.GATE,
                    label=gate,
                    config={"direction": direction, "accepts": accepts},
                )
            )
        db.add(Node(id="gate-unconfigured", kind=NodeKind.GATE, label="A gate with no class"))
        # Migration 0001's class-less default is switched off, so a car - which
        # has no policy here - can show that nothing else bills it.
        default = (
            await db.execute(select(FeePolicy).where(FeePolicy.vehicle_class.is_(None)))
        ).scalars().one()
        default.is_active = False
        db.add(FeePolicy(
            name="Motorbike",
            vehicle_class=MOTO,
            mode=FeeMode.FLAT,
            flat_fee=2_000,
            night_flat_fee=3_000,
            night_from=time(18, 0),
            curfew_at=time(21, 0),
            overtime_block_fee=10_000,
            overnight_fee=50_000,
            currency="VND",
        ))
        vehicle = Vehicle(plate_norm="59F123456", plate_text="59F1-234.56", vehicle_class=MOTO)
        db.add(vehicle)
        await db.flush()
        db.add(
            Card(
                uid="REG0001",
                kind=CardKind.REGISTERED,
                vehicle_id=vehicle.id,
                status=CardStatus.AVAILABLE,
            )
        )
        await db.commit()


async def main() -> None:
    await setup()

    # 3.1: the lane gives the class, and the barrier opens.
    ps = await enter("gate-moto-in", "59K100001", "GUEST-A")
    assert ps is not None and ps.vehicle_class is MOTO and not ps.needs_review, ps
    assert COMMANDS[-1] == ("gate-moto-in", GateAction.OPEN, "session_opened", ps.id), COMMANDS[-1]

    # 3.1: a node reporting another class keeps the lane's class, and needs review.
    ps = await enter("gate-moto-in", "59K100002", "GUEST-B", reported=CAR)
    assert ps.vehicle_class is MOTO and ps.needs_review, ps

    # 3.1: a gate with no class gives none, and needs review.
    ps = await enter("gate-unconfigured", "51K10003", "GUEST-C")
    assert ps.vehicle_class is None and ps.needs_review, ps

    # 3.2: a full motorbike side refuses a motorbike and admits a car.
    before = len(COMMANDS)
    assert await enter("gate-moto-in", "59K100004", "GUEST-D", snapshot=MOTO_FULL) is None
    assert await enter("gate-car-in", "51K10004", "GUEST-E", snapshot=MOTO_FULL) is not None
    assert [command[0] for command in COMMANDS[before:]] == ["gate-car-in"], COMMANDS[before:]

    # 3.3: a tag on another vehicle is flagged, and the barrier still opens.
    ps = await enter("gate-moto-in", "59K100005", "REG0001")
    assert ps.mismatch_flag and ps.needs_review, ps
    assert COMMANDS[-1][:2] == ("gate-moto-in", GateAction.OPEN)
    assert await alert_count(AlertKind.TAG_VEHICLE_MISMATCH) == 1
    # Its entry plate was read, so that plate is the one expected at the exit, even
    # over the tag's (decision 4, as B4 had it): it leaves on it, so the exit opens.
    await leave("gate-moto-out", "59K100005", "REG0001")
    assert (await by_id(ps.id)).status is SessionStatus.CLOSED

    # No entry plate on a tag: the tag's plate is the expected plate (decision 4, as
    # B4 had it), and the exit opens on it.
    ps = await enter("gate-moto-in", None, "REG0001")
    assert not ps.mismatch_flag and ps.needs_review, ps
    await leave("gate-moto-out", "59F123456", "REG0001")
    matched = await by_id(ps.id)
    assert matched.status is SessionStatus.CLOSED and matched.fee is not None, matched

    ps = await enter("gate-moto-in", None, "REG0001")
    before = len(COMMANDS)
    await leave("gate-moto-out", "59K999999", "REG0001")
    held = await by_id(ps.id)
    assert held.status is SessionStatus.OPEN and held.mismatch_flag, held
    assert held.exit_hold_reason is ExitHoldReason.PLATE_MISMATCH, held
    assert len(COMMANDS) == before, "a held exit sends no command"
    assert await alert_count(AlertKind.PLATE_MISMATCH) == 1

    # R4 reverses B4 (spec 2026-11-24 section 6.6): a guest with no entry plate has
    # nothing the exit plate could be compared with, and that now holds the barrier
    # where B4 opened it.
    ps = await enter("gate-car-in", None, "GUEST-H")
    before = len(COMMANDS)
    await leave("gate-car-out", "51K77777", "GUEST-H")
    blind = await by_id(ps.id)
    assert blind.status is SessionStatus.OPEN, blind
    assert blind.exit_hold_reason is ExitHoldReason.PLATE_UNREADABLE, blind
    assert len(COMMANDS) == before, "a held exit sends no command"
    assert await alert_count(AlertKind.PLATE_UNREADABLE) == 1

    # With no car policy and the default switched off, a car is billed nothing.
    ps = await enter("gate-car-in", "51K77777", "GUEST-J")
    await leave("gate-car-out", "51K77777", "GUEST-J")
    car_closed = await by_id(ps.id)
    assert car_closed.status is SessionStatus.CLOSED and car_closed.fee is None, car_closed

    # A card with no capture still takes the lane's class.
    async with WorkerSessionLocal() as db:
        await session_engine.on_card_event(
            db, tap("gate-car-in", Direction.ENTRY, "GUEST-I"), ROOMY
        )
    ps = await open_session("GUEST-I")
    assert ps.vehicle_class is CAR and ps.needs_review and ps.plate_in is None, ps

    # The vehicle registry takes the lane's class.
    async with WorkerSessionLocal() as db:
        vehicle = (
            await db.execute(select(Vehicle).where(Vehicle.plate_norm == "59K100001"))
        ).scalars().one()
        assert vehicle.vehicle_class is MOTO, vehicle

    # 3.5: an old simulated session is closed with no fee and its card released;
    # a real one and a recent one are left alone.
    async with WorkerSessionLocal() as db:
        three_hours_ago = now() - timedelta(hours=3)
        db.add_all([
            Card(uid="GUEST-OLD", status=CardStatus.IN_USE),
            Card(uid="GUEST-REAL", status=CardStatus.IN_USE),
            Card(uid="GUEST-NEW", status=CardStatus.IN_USE),
        ])
        await db.flush()
        old = ParkingSession(
            card_uid="GUEST-OLD",
            status=SessionStatus.OPEN,
            sim=True,
            vehicle_class=MOTO,
            entry_ts=three_hours_ago,
            created_at=three_hours_ago,
        )
        real = ParkingSession(
            card_uid="GUEST-REAL",
            status=SessionStatus.OPEN,
            sim=False,
            vehicle_class=MOTO,
            entry_ts=three_hours_ago,
            created_at=three_hours_ago,
        )
        recent = ParkingSession(
            card_uid="GUEST-NEW",
            status=SessionStatus.OPEN,
            sim=True,
            vehicle_class=MOTO,
            entry_ts=now() - timedelta(minutes=30),
            created_at=now() - timedelta(minutes=30),
        )
        db.add_all([old, real, recent])
        await db.commit()
        ids = (old.id, real.id, recent.id)
    async with WorkerSessionLocal() as db:
        assert await session_engine.sweep_open_sim_sessions(db) == 1
    swept, kept_real, kept_recent = [await by_id(session_id) for session_id in ids]
    assert (
        swept.status is SessionStatus.FORCE_CLOSED
        and swept.fee is None
        and swept.exit_ts is not None
    ), swept
    assert kept_real.status is SessionStatus.OPEN and kept_recent.status is SessionStatus.OPEN
    async with WorkerSessionLocal() as db:
        assert (await db.get(Card, "GUEST-OLD")).status is CardStatus.AVAILABLE

    print("ENGINE OK")


asyncio.run(main())
