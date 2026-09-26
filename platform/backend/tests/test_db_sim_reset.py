"""The reset's order against PostgreSQL - spec 2026-09-26 sections 4.2 and 4.3:
what its first commit holds, and the close loop's log."""

import logging
from datetime import UTC, datetime, timedelta

import pytest
from sp_schemas import CardStatus, SessionStatus
from sqlalchemy import select

from app.api.deps import audit
from app.db import WorkerSessionLocal
from app.models import AuditLog, Card, ParkingSession
from app.services import session_engine

from .db_helpers import MOTO

pytestmark = pytest.mark.db


async def add_sim(uid: str | None, status: SessionStatus) -> int:
    """A simulated session, on a card in use when it has one; its id."""
    ten_minutes_ago = datetime.now(UTC) - timedelta(minutes=10)
    async with WorkerSessionLocal() as db:
        if uid is not None:
            db.add(Card(uid=uid, status=CardStatus.IN_USE))
            await db.flush()
        ps = ParkingSession(
            card_uid=uid, status=status, sim=True, vehicle_class=MOTO,
            entry_ts=ten_minutes_ago if status is SessionStatus.OPEN else None,
            created_at=ten_minutes_ago,
        )
        db.add(ps)
        await db.commit()
        return ps.id


async def status_of(session_id: int) -> SessionStatus:
    async with WorkerSessionLocal() as db:
        return (await db.get(ParkingSession, session_id)).status


async def failing_finalise(*args, **kwargs) -> None:
    raise RuntimeError("the close step fails")


async def test_the_first_commit_holds_the_abandonments_and_the_audit_row(
    fresh_db, events, monkeypatch
):
    """Every close fails here, and still the abandonment and the audit row stand:
    they committed before any session was closed."""
    pending_id = await add_sim(None, SessionStatus.PENDING)
    open_id = await add_sim("SIMG0001", SessionStatus.OPEN)
    monkeypatch.setattr(session_engine, "finalise", failing_finalise)
    async with WorkerSessionLocal() as db:

        async def audit_step(detail: dict) -> None:
            await audit(db, None, "sim.reset", "session", None, detail)

        counts = await session_engine.retire_sim_sessions(db, audit_step)

    assert counts == session_engine.SimRetirement(closed=0, abandoned=1, failed=1)
    assert await status_of(pending_id) is SessionStatus.ABANDONED
    assert await status_of(open_id) is SessionStatus.OPEN
    async with WorkerSessionLocal() as db:
        query = select(AuditLog).where(AuditLog.action == "sim.reset")
        rows = (await db.execute(query)).scalars().all()
    assert [row.detail for row in rows] == [{"abandoned": 1, "to_close": 1}]


async def test_a_session_opened_after_the_reset_listed_its_sessions_is_left_open(
    fresh_db, events
):
    """The reset closes only what its first transaction listed. A session a new
    mock run opens meanwhile - here, from the audit step, on another connection
    - stays open."""
    old_id = await add_sim("SIMG0001", SessionStatus.OPEN)
    new_ids: list[int] = []

    async def audit_step(detail: dict) -> None:
        new_ids.append(await add_sim("SIMG0002", SessionStatus.OPEN))

    async with WorkerSessionLocal() as db:
        counts = await session_engine.retire_sim_sessions(db, audit_step)

    assert counts == session_engine.SimRetirement(closed=1, abandoned=0, failed=0)
    assert await status_of(old_id) is SessionStatus.FORCE_CLOSED
    assert await status_of(new_ids[0]) is SessionStatus.OPEN


async def test_a_failed_close_is_logged_before_its_rollback(
    fresh_db, events, monkeypatch, caplog
):
    """Spec 2026-09-26 section 4.3: even a rollback that raises cannot lose the
    failing session's id."""
    open_id = await add_sim("SIMG0001", SessionStatus.OPEN)

    async def failing_rollback() -> None:
        raise RuntimeError("the rollback fails too")

    monkeypatch.setattr(session_engine, "finalise", failing_finalise)
    async with WorkerSessionLocal() as db:
        monkeypatch.setattr(db, "rollback", failing_rollback)
        with caplog.at_level(logging.ERROR, logger=session_engine.log.name):
            with pytest.raises(RuntimeError, match="the rollback fails too"):
                await session_engine.retire_sim_sessions(db)

    logged = [
        record for record in caplog.records
        if record.getMessage() == "could not close a simulated session"
    ]
    assert [record.session_id for record in logged] == [open_id]
