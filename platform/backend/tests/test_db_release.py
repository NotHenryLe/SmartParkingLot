"""Releasing a held vehicle, the held list and the review rules on held sessions (plan 4d Task 6,
spec 6.6), against spl_pytest.

A hold comes from a real exit (an entry, then an exit with another plate), so the rows are the ones
the engine writes. The operators' release and the simulators' go through the ASGI app.
"""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sp_schemas import (
    CardStatus,
    Direction,
    ExitHoldReason,
    GateAction,
    SessionStatus,
    UserRole,
)
from sp_schemas.plate import format_plate
from sqlalchemy import select, update

from app.config import settings
from app.db import WorkerSessionLocal
from app.models import AuditLog, Detection, FeePolicy, ParkingSession
from app.services import session_engine

from .db_helpers import (
    add_lanes,
    api,
    auth_headers,
    capture,
    card_status,
    data,
    open_session,
    tap,
)
from .test_db_races import backend_pid, locked, wait_until_blocked_by

pytestmark = pytest.mark.db

IN, OUT = "gate-moto-in", "gate-moto-out"
PLATE, OTHER = "59X112345", "59X199999"
TOKEN = "release-test-token-0123456789abcdef"
SIM_HEADERS = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def commands(events, monkeypatch) -> list[tuple]:
    """The gate commands the engine sends, recorded."""
    sent: list[tuple] = []

    async def record(gate_id, action, reason, session_id=None) -> None:
        if gate_id == OUT:  # the entry's own open is not under test
            sent.append((gate_id, action, reason, session_id))

    monkeypatch.setattr(session_engine, "send_gate_command", record)
    return sent


@pytest.fixture(autouse=True)
def sim_token(monkeypatch) -> None:
    monkeypatch.setattr(settings, "sim_control_token", TOKEN)


async def session_row(session_id: int) -> ParkingSession:
    async with WorkerSessionLocal() as db:
        return await db.get(ParkingSession, session_id)


async def audits(action: str) -> list[AuditLog]:
    async with WorkerSessionLocal() as db:
        query = select(AuditLog).where(AuditLog.action == action).order_by(AuditLog.id)
        return list((await db.execute(query)).scalars())


async def hold(uid: str, *, entered_ago_min: int = 120) -> int:
    """A vehicle that entered as PLATE and is held at the exit for leaving as OTHER."""
    await capture(IN, Direction.ENTRY, PLATE)
    await tap(IN, Direction.ENTRY, uid)
    sid = (await open_session(uid)).id
    async with WorkerSessionLocal() as db:
        then = datetime.now(UTC) - timedelta(minutes=entered_ago_min)
        await db.execute(
            update(ParkingSession).where(ParkingSession.id == sid).values(entry_ts=then)
        )
        await db.commit()
    await capture(OUT, Direction.EXIT, OTHER)
    await tap(OUT, Direction.EXIT, uid)
    assert (await session_row(sid)).exit_hold_reason is ExitHoldReason.PLATE_MISMATCH
    return sid


async def add_policy() -> None:
    async with WorkerSessionLocal() as db:
        db.add(FeePolicy(name="test", is_active=True))
        await db.commit()


def release_url(session_id: int) -> str:
    return f"/api/v1/sessions/{session_id}/release"


async def operator_release(
    session_id: int, body: dict | None = None, role=UserRole.OPERATOR, headers=None
):
    if headers is None:
        headers = await auth_headers(role)
    async with api() as client:
        return await client.post(release_url(session_id), json=body or {}, headers=headers)


async def sim_release(gate: str, uid: str, headers: dict | None = None):
    async with api() as client:
        return await client.post(
            "/api/internal/sim/release",
            json={"gate_id": gate, "card_uid": uid},
            headers=SIM_HEADERS if headers is None else headers,
        )


# --- the operators' release -----------------------------------------------------------------


async def test_db_release_closes_charges_opens_and_audits(fresh_db, events, commands):
    await add_lanes()
    await add_policy()
    sid = await hold("GUEST-1")
    assert commands == []

    typed = "59x1-123.45"
    response = await operator_release(sid, {"note": "owner showed the papers", "plate_out": typed})
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["status"], body["held"], body["released_by"]) == ("closed", False, "operator")
    assert body["plate_out"] == format_plate(PLATE)

    row = await session_row(sid)
    assert row.status is SessionStatus.CLOSED
    assert row.fee is not None and row.fee > 0
    assert (row.plate_out, row.plate_out_readable) == ("59X112345", True)
    assert (row.released_by_sim, row.released_by is not None, row.released_at is not None) == (
        False, True, True,
    )
    assert row.exit_ts is not None and row.exit_gate == OUT
    assert await card_status("GUEST-1") is CardStatus.AVAILABLE
    assert commands == [(OUT, GateAction.OPEN, "released", sid)]
    assert len(data(events, "session_closed")) == 1
    [entry] = await audits("session.release")
    assert entry.entity_id == str(sid)
    assert entry.detail == {"note": "owner showed the papers", "plate_out": "59X112345"}
    assert entry.user_id == row.released_by


async def test_db_release_refuses_not_held(fresh_db, events, commands):
    await add_lanes()
    await capture(IN, Direction.ENTRY, PLATE)
    await tap(IN, Direction.ENTRY, "GUEST-1")
    open_id = (await open_session("GUEST-1")).id
    await capture(IN, Direction.ENTRY, OTHER)
    await tap(IN, Direction.ENTRY, "GUEST-2")
    closed_id = (await open_session("GUEST-2")).id
    await capture(OUT, Direction.EXIT, OTHER)
    await tap(OUT, Direction.EXIT, "GUEST-2")
    await capture(IN, Direction.ENTRY, PLATE)
    async with WorkerSessionLocal() as db:
        query = select(ParkingSession.id).where(ParkingSession.status == SessionStatus.PENDING)
        pending_id = (await db.execute(query)).scalar_one()
    commands.clear()

    ids = {
        open_id: SessionStatus.OPEN,
        closed_id: SessionStatus.CLOSED,
        pending_id: SessionStatus.PENDING,
    }
    headers = await auth_headers()
    for sid, expected in ids.items():
        response = await operator_release(sid, headers=headers)
        assert response.status_code == 409, response.text
        assert response.json()["detail"] == "Session is not held"
        row = await session_row(sid)
        assert (row.status, row.released_at, row.released_by_sim) == (expected, None, False)
    assert await audits("session.release") == []
    assert commands == []


async def test_db_release_unknown_session_and_viewer(fresh_db, events, commands):
    await add_lanes()
    assert (await operator_release(999)).status_code == 404
    sid = await hold("GUEST-1")
    assert (await operator_release(sid, role=UserRole.VIEWER)).status_code == 403
    assert (await session_row(sid)).exit_hold_reason is ExitHoldReason.PLATE_MISMATCH


async def close_uncommitted(holder, session_id: int) -> int:
    """The holder locks the held row and closes it, without committing; its backend pid."""
    row = await locked(holder, session_id)
    row.status, row.exit_ts = SessionStatus.CLOSED, datetime.now(UTC)
    await holder.flush()
    return await backend_pid(holder)


async def test_db_a_sim_release_behind_an_uncommitted_close_is_409_not_404(
    fresh_db, events, commands
):
    """The close commits first; the sim release, which waited for the row, finds it closed. An
    OPEN-only lookup would re-run its WHERE after the wait and answer 404."""
    await add_lanes()
    sid = await hold("SIMG0001")
    async with WorkerSessionLocal() as holder:
        holder_pid = await close_uncommitted(holder, sid)
        attempt = asyncio.create_task(sim_release(OUT, "SIMG0001"))
        await wait_until_blocked_by(holder_pid)
        await holder.commit()
    response = await attempt

    assert response.status_code == 409, response.text
    assert response.json()["detail"] == "Session is not held"
    assert (await session_row(sid)).released_by_sim is False
    assert commands == []
    assert await audits("sim.release") == []
    assert data(events, "session_closed") == []


async def test_db_an_operator_release_behind_an_uncommitted_close_is_409(
    fresh_db, events, commands
):
    await add_lanes()
    sid = await hold("GUEST-1")
    headers = await auth_headers()
    async with WorkerSessionLocal() as holder:
        holder_pid = await close_uncommitted(holder, sid)
        attempt = asyncio.create_task(operator_release(sid, headers=headers))
        await wait_until_blocked_by(holder_pid)
        await holder.commit()
    response = await attempt

    assert response.status_code == 409, response.text
    assert response.json()["detail"] == "Session is not held"
    assert (await session_row(sid)).released_by is None
    assert commands == []
    assert await audits("session.release") == []
    assert data(events, "session_closed") == []


async def test_db_concurrent_release_smoke(fresh_db, events, commands):
    """An operator and a simulator release at once: one opens the barrier, one fee, one event.
    (The lock contention itself is proved by the two tests above.)"""
    await add_lanes()
    await add_policy()
    sid = await hold("SIMG0001")
    headers = await auth_headers()
    first, second = await asyncio.gather(
        operator_release(sid, headers=headers), sim_release(OUT, "SIMG0001")
    )
    assert sorted([first.status_code, second.status_code]) == [200, 409], (
        first.text, second.text,
    )
    row = await session_row(sid)
    assert row.status is SessionStatus.CLOSED and row.fee is not None
    assert commands == [(OUT, GateAction.OPEN, "released", sid)], "one barrier command"
    assert len(data(events, "session_closed")) == 1
    assert len(await audits("session.release")) + len(await audits("sim.release")) == 1
    assert row.released_by_sim is (second.status_code == 200)


# --- the held list and the review queue -------------------------------------------------------


async def test_db_held_list_and_review_order(fresh_db, events, commands):
    await add_lanes()
    flagged = await hold("GUEST-1")
    # An older, flagged-only session: released, so it is no longer held but still needs review.
    assert (await operator_release(flagged)).status_code == 200
    first = await hold("GUEST-2")
    second = await hold("GUEST-3")
    headers = await auth_headers(UserRole.VIEWER)
    async with api() as client:
        held = await client.get("/api/v1/sessions/held", headers=headers)
        review = await client.get("/api/v1/sessions/review", headers=headers)
        anonymous = await client.get("/api/v1/sessions/held")

    assert held.status_code == 200, held.text
    assert [item["id"] for item in held.json()] == [first, second]
    assert all(
        item["held"] and item["exit_hold_reason"] == "plate_mismatch" for item in held.json()
    )
    assert anonymous.status_code == 401
    # Held first, then the rest oldest first: the released one was created earliest.
    assert [item["id"] for item in review.json()["items"]] == [first, second, flagged]
    assert review.json()["total"] == 3


# --- PATCH on a held session ------------------------------------------------------------------


async def test_db_patch_cannot_clear_flags_on_held(fresh_db, events, commands):
    await add_lanes()
    sid = await hold("GUEST-1")
    headers = await auth_headers()
    async with api() as client:
        for body in ({"needs_review": False}, {"mismatch_flag": False}):
            response = await client.patch(f"/api/v1/sessions/{sid}", json=body, headers=headers)
            assert response.status_code == 409, response.text
            assert response.json()["detail"] == "Release the vehicle first"
        typed = await client.patch(
            f"/api/v1/sessions/{sid}", json={"plate_in": OTHER}, headers=headers
        )
    assert typed.status_code == 200, typed.text

    row = await session_row(sid)
    assert row.status is SessionStatus.OPEN
    assert row.exit_hold_reason is ExitHoldReason.PLATE_MISMATCH
    assert (row.needs_review, row.mismatch_flag) == (True, True)
    assert row.plate_in == OTHER
    assert commands == []

    # A force-close is still allowed.
    async with api() as client:
        closed = await client.patch(
            f"/api/v1/sessions/{sid}", json={"force_close": True}, headers=headers
        )
    assert closed.status_code == 200, closed.text
    assert closed.json()["status"] == "force_closed" and closed.json()["held"] is False


async def test_db_typing_a_plate_on_a_held_session_records_it_as_staffs_and_keeps_the_hold(
    fresh_db, events, commands
):
    """Plan 4e decision 4: the plate is the staff's (the sheet's "Typed by staff" badge), and
    nothing else moves: still held, no decision re-run, no gate command (spec 6.6)."""
    await add_lanes()
    sid = await hold("GUEST-1")
    headers = await auth_headers()
    async with api() as client:
        typed = await client.patch(
            f"/api/v1/sessions/{sid}", json={"plate_in": "59F123456"}, headers=headers
        )
    assert typed.status_code == 200, typed.text
    body = typed.json()
    assert (body["plate_in_source"], body["plate_in_readable"]) == ("manual", True)
    assert body["held"] is True
    row = await session_row(sid)
    assert row.status is SessionStatus.OPEN
    assert row.exit_hold_reason is ExitHoldReason.PLATE_MISMATCH
    assert commands == []
    changes = (await audits("session.patch"))[-1].detail["changes"]
    assert changes["plate_in_source"] == ["ocr", "manual"]


async def test_db_held_list_is_oldest_hold_first(fresh_db, events, commands):
    """Review Focus 3: A entered first but was held second, so B, waiting longer, comes first in
    the held list and at the top of the review queue."""
    await add_lanes()
    ids = {}
    for uid in ("GUEST-A", "GUEST-B"):
        await capture(IN, Direction.ENTRY, PLATE)
        await tap(IN, Direction.ENTRY, uid)
        ids[uid] = (await open_session(uid)).id
    for uid in ("GUEST-B", "GUEST-A"):
        await capture(OUT, Direction.EXIT, OTHER)
        await tap(OUT, Direction.EXIT, uid)
        assert (await session_row(ids[uid])).exit_hold_reason is ExitHoldReason.PLATE_MISMATCH
    headers = await auth_headers(UserRole.VIEWER)
    async with api() as client:
        held = await client.get("/api/v1/sessions/held", headers=headers)
        review = await client.get("/api/v1/sessions/review", headers=headers)
    expected = [ids["GUEST-B"], ids["GUEST-A"]]
    assert [item["id"] for item in held.json()] == expected
    assert [item["id"] for item in review.json()["items"]][:2] == expected


async def test_db_force_close_with_a_flag_clear_on_held_is_allowed(fresh_db, events, commands):
    """M7: a force-close leaves the held state, so it may clear the flags in the same call."""
    await add_lanes()
    sid = await hold("GUEST-1")
    headers = await auth_headers()
    async with api() as client:
        closed = await client.patch(
            f"/api/v1/sessions/{sid}",
            json={"force_close": True, "needs_review": False, "mismatch_flag": False},
            headers=headers,
        )
    assert closed.status_code == 200, closed.text
    body = closed.json()
    assert body["status"] == "force_closed" and body["held"] is False
    assert (body["needs_review"], body["mismatch_flag"]) == (False, False)


async def test_db_typed_plate_makes_entry_readable(fresh_db, events, commands):
    """R5 end to end: an unreadable entry, a plate typed in the review queue, and a matching exit
    that opens the barrier instead of holding it."""
    await add_lanes()
    await capture(IN, Direction.ENTRY, PLATE, conf=0.5)
    await tap(IN, Direction.ENTRY, "GUEST-1")
    sid = (await open_session("GUEST-1")).id
    row = await session_row(sid)
    assert (row.plate_in_readable, row.needs_review) == (False, True)

    headers = await auth_headers()
    async with api() as client:
        empty = await client.patch(
            f"/api/v1/sessions/{sid}", json={"plate_in": ""}, headers=headers
        )
        assert empty.status_code == 200, empty.text
        assert (await session_row(sid)).plate_in_readable is False
        typed = await client.patch(
            f"/api/v1/sessions/{sid}", json={"plate_in": PLATE}, headers=headers
        )
    assert typed.status_code == 200, typed.text
    body = typed.json()
    assert (body["plate_in_source"], body["plate_in_readable"]) == ("manual", True)
    row = await session_row(sid)
    assert (row.plate_in, row.plate_in_original) == (PLATE, PLATE)
    # The audit row records the source and readability flip next to the plate (M12).
    patches = await audits("session.patch")
    assert patches[-1].detail["changes"]["plate_in_source"] == ["ocr", "manual"]
    assert patches[-1].detail["changes"]["plate_in_readable"] == [False, True]

    await capture(OUT, Direction.EXIT, PLATE)
    await tap(OUT, Direction.EXIT, "GUEST-1")
    row = await session_row(sid)
    assert row.status is SessionStatus.CLOSED and row.exit_hold_reason is None
    assert commands == [(OUT, GateAction.OPEN, "session_closed", sid)]


# --- the simulators' release ------------------------------------------------------------------


async def test_db_sim_release_ok(fresh_db, events, commands):
    await add_lanes()
    sid = await hold("SIMG0001")
    response = await sim_release(OUT, "SIMG0001")
    assert response.status_code == 200, response.text
    assert response.json() == {"session_id": sid}

    row = await session_row(sid)
    assert row.status is SessionStatus.CLOSED
    assert (row.released_by, row.released_by_sim, row.released_at is not None) == (None, True, True)
    assert commands == [(OUT, GateAction.OPEN, "released", sid)]
    assert len(data(events, "session_closed")) == 1
    [entry] = await audits("sim.release")
    assert (entry.user_id, entry.entity, entry.entity_id) == (None, "session", str(sid))
    assert entry.detail == {"gate_id": OUT, "card_uid": "SIMG0001"}
    assert await card_status("SIMG0001") is CardStatus.AVAILABLE


async def test_db_sim_release_after_an_operator_is_409(fresh_db, events, commands):
    await add_lanes()
    sid = await hold("SIMG0001")
    assert (await operator_release(sid)).status_code == 200
    response = await sim_release(OUT, "SIMG0001")
    assert response.status_code == 409, response.text
    assert response.json()["detail"] == "Session is not held"
    assert len(commands) == 1
    assert (await session_row(sid)).released_by_sim is False


async def test_db_sim_release_of_a_non_sim_session_or_other_gate_is_404(
    fresh_db, events, commands
):
    await add_lanes()
    sid = await hold("GUEST-1")
    async with WorkerSessionLocal() as db:
        await db.execute(update(ParkingSession).where(ParkingSession.id == sid).values(sim=False))
        await db.commit()
    assert (await sim_release(OUT, "GUEST-1")).status_code == 404
    assert (await sim_release(OUT, "NO-SUCH-CARD")).status_code == 404
    async with WorkerSessionLocal() as db:
        await db.execute(update(ParkingSession).where(ParkingSession.id == sid).values(sim=True))
        await db.commit()
    assert (await sim_release("gate-car-out", "GUEST-1")).status_code == 404
    assert (await session_row(sid)).exit_hold_reason is ExitHoldReason.PLATE_MISMATCH
    assert commands == []


@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": "Bearer wrong-token"}],
    ids=["no token", "wrong token"],
)
async def test_db_sim_release_bad_token_is_401(fresh_db, events, commands, headers):
    await add_lanes()
    sid = await hold("SIMG0001")
    response = await sim_release(OUT, "SIMG0001", headers=headers)
    assert response.status_code == 401, response.text
    assert (await session_row(sid)).exit_hold_reason is ExitHoldReason.PLATE_MISMATCH
    assert commands == []


async def test_db_sim_release_without_a_configured_token_is_404(
    fresh_db, events, commands, monkeypatch
):
    await add_lanes()
    sid = await hold("SIMG0001")
    monkeypatch.setattr(settings, "sim_control_token", None)
    response = await sim_release(OUT, "SIMG0001")
    assert response.status_code == 404, response.text
    assert response.json()["detail"] == "Not Found"
    assert (await session_row(sid)).exit_hold_reason is ExitHoldReason.PLATE_MISMATCH
    assert commands == []


# --- the plate readability on release -------------------------------------------------------


async def hold_unreadable_exit(uid: str) -> int:
    """Entered as PLATE, leaving with a low-confidence read: held for an unreadable exit plate."""
    await capture(IN, Direction.ENTRY, PLATE)
    await tap(IN, Direction.ENTRY, uid)
    sid = (await open_session(uid)).id
    await capture(OUT, Direction.EXIT, PLATE, conf=0.5)
    await tap(OUT, Direction.EXIT, uid)
    row = await session_row(sid)
    assert row.exit_hold_reason is ExitHoldReason.PLATE_UNREADABLE
    assert row.plate_out_readable is False
    return sid


async def test_db_release_of_an_unreadable_exit_without_a_plate_leaves_it_unreadable(
    fresh_db, events, commands
):
    await add_lanes()
    sid = await hold_unreadable_exit("GUEST-1")
    response = await operator_release(sid)
    assert response.status_code == 200, response.text
    row = await session_row(sid)
    assert row.status is SessionStatus.CLOSED
    assert row.plate_out_readable is False
    assert commands == [(OUT, GateAction.OPEN, "released", sid)]


async def test_db_release_with_a_typed_plate_makes_the_exit_readable(
    fresh_db, events, commands
):
    await add_lanes()
    sid = await hold_unreadable_exit("GUEST-1")
    response = await operator_release(sid, {"plate_out": PLATE})
    assert response.status_code == 200, response.text
    row = await session_row(sid)
    assert (row.status, row.plate_out, row.plate_out_readable) == (
        SessionStatus.CLOSED, PLATE, True,
    )
    assert response.json()["plate_out_readable"] is True


async def test_db_release_typed_exit_plate_counts_as_read_whatever_its_grammar(
    fresh_db, events, commands
):
    """Plan 4e decision 3: a plate the guard types counts as read, as one typed in the review
    queue does, even when its grammar is unusual (Review Focus 5)."""
    await add_lanes()
    sid = await hold_unreadable_exit("GUEST-1")
    response = await operator_release(sid, {"plate_out": "ZZ123"})
    assert response.status_code == 200, response.text
    row = await session_row(sid)
    assert (row.plate_out, row.plate_out_readable) == ("ZZ123", True)


# --- the released_by field ----------------------------------------------------------------


async def test_db_released_by_shows_simulator(fresh_db, events, commands):
    await add_lanes()
    by_sim = await hold("SIMG0001")
    by_user = await hold("GUEST-2")
    assert (await sim_release(OUT, "SIMG0001")).status_code == 200
    assert (await operator_release(by_user)).status_code == 200

    headers = await auth_headers(UserRole.VIEWER)
    async with api() as client:
        sim_out = await client.get(f"/api/v1/sessions/{by_sim}", headers=headers)
        user_out = await client.get(f"/api/v1/sessions/{by_user}", headers=headers)
    assert sim_out.json()["released_by"] == "simulator"
    assert user_out.json()["released_by"] == "operator"
    assert sim_out.json()["released_at"] is not None


# --- held_at ----------------------------------------------------------------------------------


async def test_db_held_at_is_the_exit_capture_time_and_clears_on_release(
    fresh_db, events, commands
):
    await add_lanes()
    sid = await hold("GUEST-1")
    headers = await auth_headers(UserRole.VIEWER)
    async with WorkerSessionLocal() as db:
        exit_ts = (
            await db.execute(
                select(Detection.ts).where(
                    Detection.session_id == sid, Detection.direction == Direction.EXIT.value
                )
            )
        ).scalar_one()
    async with api() as client:
        held = await client.get(f"/api/v1/sessions/{sid}", headers=headers)
        listed = await client.get("/api/v1/sessions/held", headers=headers)
    assert datetime.fromisoformat(held.json()["held_at"]) == exit_ts
    assert datetime.fromisoformat(listed.json()[0]["held_at"]) == exit_ts

    assert (await operator_release(sid)).status_code == 200
    async with api() as client:
        released = await client.get(f"/api/v1/sessions/{sid}", headers=headers)
    assert released.json()["held"] is False
    assert released.json()["held_at"] is None
