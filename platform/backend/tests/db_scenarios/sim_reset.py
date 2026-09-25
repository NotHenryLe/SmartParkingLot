"""The simulated-session reset against a real PostgreSQL - spec 2026-09-18
sections 3.1-3.4: the close loop, the reset, and the route that runs it.

Run by tests/test_db_scenarios.py (platform/check.py --only db) on its own
freshly migrated throwaway database, never on `spl`. The harness points
REDIS_URL at a closed port, so finalise's admin events fail open and nothing
reaches the live dashboard; no MQTT client is started.
"""

import asyncio
from datetime import UTC, datetime, timedelta

import httpx
from sp_schemas import CardStatus, SessionStatus, VehicleClass
from sqlalchemy import func, select

from app.config import settings
from app.db import WorkerSessionLocal, dispose_engines
from app.main import app
from app.models import Alert, AuditLog, Card, ParkingSession
from app.services import linker, session_engine

MOTO = VehicleClass.MOTORBIKE
OPEN, PENDING, CLOSED = SessionStatus.OPEN, SessionStatus.PENDING, SessionStatus.CLOSED
TOKEN = "scenario-sim-control-token-" + "x" * 32

#: Session ids whose close raises, standing in for a row that cannot be closed.
POISONED: set[int] = set()
_real_on_session_closed = linker.on_session_closed


async def poisonable_on_session_closed(session, ps):
    if ps.id in POISONED:
        raise RuntimeError(f"poisoned session {ps.id}")
    await _real_on_session_closed(session, ps)


# session_engine calls linker.on_session_closed through the module, so this reaches it.
linker.on_session_closed = poisonable_on_session_closed


def now() -> datetime:
    return datetime.now(UTC)


async def add_sessions() -> dict[str, int]:
    """One session of each kind the reset must tell apart. Flushed one by one,
    so ids ascend down the dict: the poisoned session comes before one the
    reset must still close."""
    three_hours_ago = now() - timedelta(hours=3)
    ten_minutes_ago = now() - timedelta(minutes=10)
    async with WorkerSessionLocal() as db:
        db.add_all([
            Card(uid=uid, status=CardStatus.IN_USE)
            for uid in ("SIMG0001", "SIMG0002", "SIMG0003", "REAL-0001")
        ])
        await db.flush()
        rows = {
            "sim_old": ParkingSession(
                card_uid="SIMG0001", status=OPEN, sim=True, vehicle_class=MOTO,
                entry_ts=three_hours_ago, created_at=three_hours_ago,
            ),
            "sim_poisoned": ParkingSession(
                card_uid="SIMG0002", status=OPEN, sim=True, vehicle_class=MOTO,
                entry_ts=ten_minutes_ago, created_at=ten_minutes_ago,
            ),
            "sim_fresh": ParkingSession(
                card_uid="SIMG0003", status=OPEN, sim=True, vehicle_class=MOTO,
                entry_ts=ten_minutes_ago, created_at=ten_minutes_ago,
            ),
            "real_open": ParkingSession(
                card_uid="REAL-0001", status=OPEN, sim=False, vehicle_class=MOTO,
                entry_ts=three_hours_ago, created_at=three_hours_ago,
            ),
            "sim_pending": ParkingSession(
                status=PENDING, sim=True, vehicle_class=MOTO, created_at=now()
            ),
            "real_pending": ParkingSession(
                status=PENDING, sim=False, vehicle_class=MOTO, created_at=now()
            ),
            "sim_closed": ParkingSession(
                status=CLOSED, sim=True, vehicle_class=MOTO, fee=2_000,
                entry_ts=three_hours_ago, exit_ts=ten_minutes_ago, created_at=three_hours_ago,
            ),
        }
        for ps in rows.values():
            db.add(ps)
            await db.flush()
        await db.commit()
        return {name: ps.id for name, ps in rows.items()}


async def by_id(session_id: int) -> ParkingSession:
    async with WorkerSessionLocal() as db:
        return await db.get(ParkingSession, session_id)


async def card_status(uid: str) -> CardStatus:
    async with WorkerSessionLocal() as db:
        return (await db.get(Card, uid)).status


async def alert_count() -> int:
    async with WorkerSessionLocal() as db:
        return (await db.execute(select(func.count()).select_from(Alert))).scalar_one()


async def call_reset(token: str | None) -> httpx.Response:
    """The route as the mock calls it, through the whole app, on this database."""
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.post("/api/internal/sim/reset", headers=headers)


async def main() -> None:
    ids = await add_sessions()

    # The sweep keeps its sim_open_session_max_h cutoff: only the old one closes.
    async with WorkerSessionLocal() as db:
        assert await session_engine.sweep_open_sim_sessions(db) == 1
    swept = await by_id(ids["sim_old"])
    assert (
        swept.status is SessionStatus.FORCE_CLOSED
        and swept.fee is None
        and swept.exit_ts is not None
    ), swept
    assert await card_status("SIMG0001") is CardStatus.AVAILABLE
    for name in ("sim_poisoned", "sim_fresh", "real_open"):
        assert (await by_id(ids[name])).status is OPEN, name

    # The reset closes every simulated OPEN session whenever it entered, and a
    # session that fails does not stop the ones after it.
    POISONED.add(ids["sim_poisoned"])
    async with WorkerSessionLocal() as db:
        counts = await session_engine.retire_sim_sessions(db)
    assert counts == session_engine.SimRetirement(closed=1, abandoned=1, failed=1), counts
    fresh = await by_id(ids["sim_fresh"])
    assert (
        fresh.status is SessionStatus.FORCE_CLOSED
        and fresh.fee is None
        and fresh.exit_ts is not None
    ), fresh
    assert await card_status("SIMG0003") is CardStatus.AVAILABLE
    assert (await by_id(ids["sim_poisoned"])).status is OPEN
    assert await card_status("SIMG0002") is CardStatus.IN_USE
    assert (await by_id(ids["sim_pending"])).status is SessionStatus.ABANDONED

    # Real sessions and closed ones are never touched.
    assert (await by_id(ids["real_open"])).status is OPEN
    assert await card_status("REAL-0001") is CardStatus.IN_USE
    assert (await by_id(ids["real_pending"])).status is PENDING
    closed = await by_id(ids["sim_closed"])
    assert closed.status is CLOSED and closed.fee == 2_000, closed

    # Once the row can be closed, the next reset closes it. After that nothing
    # is left, and a reset returns zeros.
    POISONED.clear()
    async with WorkerSessionLocal() as db:
        assert await session_engine.retire_sim_sessions(db) == session_engine.SimRetirement(1, 0, 0)
    assert (await by_id(ids["sim_poisoned"])).status is SessionStatus.FORCE_CLOSED
    assert await card_status("SIMG0002") is CardStatus.AVAILABLE
    async with WorkerSessionLocal() as db:
        assert await session_engine.retire_sim_sessions(db) == session_engine.SimRetirement(0, 0, 0)

    # The route (spec 2026-09-18 section 3.1): refused without the token; with
    # it, the counts and exactly one audit row.
    settings.sim_control_token = TOKEN
    async with WorkerSessionLocal() as db:
        db.add(Card(uid="SIMG0004", status=CardStatus.IN_USE))
        await db.flush()
        db.add(ParkingSession(card_uid="SIMG0004", status=OPEN, sim=True, vehicle_class=MOTO,
                              entry_ts=now(), created_at=now()))
        await db.commit()
    refused = await call_reset(None)
    assert refused.status_code == 401, refused.text
    assert await card_status("SIMG0004") is CardStatus.IN_USE
    response = await call_reset(TOKEN)
    assert response.status_code == 200, response.text
    assert response.json() == {"closed": 1, "abandoned": 0, "failed": 0}, response.json()
    assert await card_status("SIMG0004") is CardStatus.AVAILABLE
    async with WorkerSessionLocal() as db:
        audits = (
            await db.execute(select(AuditLog).where(AuditLog.action == "sim.reset"))
        ).scalars().all()
    assert len(audits) == 1, audits
    [audit_row] = audits
    assert (
        audit_row.user_id is None
        and audit_row.entity == "session"
        and audit_row.entity_id is None
    ), audit_row
    assert audit_row.detail == {"closed": 1, "abandoned": 0, "failed": 0}, audit_row.detail

    # Neither the sweep nor the reset raises an alert.
    assert await alert_count() == 0

    await dispose_engines()
    print("SIM RESET OK")


asyncio.run(main())
