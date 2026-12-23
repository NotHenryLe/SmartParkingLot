"""The guard's answer (plan 5a, spec 2026-12-23 section 5.6), against spl_pytest.

Right or wrong vehicle, for a vehicle held at the exit, one still parked on a plate that is also on
another session, and one that was only warned about and has left. And what the API shows of those
cases, on every route that returns a session.
"""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sp_schemas import (
    AppearanceVerdict,
    ColorName,
    Direction,
    DuplicateOutcome,
    ExitHoldReason,
    ExitVerdict,
    GateAction,
    SessionStatus,
    UserRole,
    VehicleType,
)
from sp_schemas.api import DuplicateOut
from sqlalchemy import event, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.api.v1.sessions import session_rows, sessions_out
from app.config import settings
from app.db import WorkerSessionLocal, get_session, worker_engine
from app.main import app
from app.models import AuditLog, DuplicatePlateCase, ParkingSession
from app.services import duplicate_plates, session_engine
from app.services.session_rules import case_blocks

from .db_helpers import CAR, add_lanes, add_tag, api, auth_headers, capture, data, tap
from .test_db_duplicate_plates import (
    BOTH_RIGHT,
    COPIED,
    MISREAD,
    OTHER,
    PLATE,
    SHOWN,
    assert_held,
    assert_left,
    blocked_by,
    cases,
    checked,
    patch,
    two_inside,
)
from .test_db_exit_decision import (
    CAR_IN,
    CAR_OUT,
    MOTO_IN,
    MOTO_OUT,
    at_exits,
    enter,
    leave,
    opened,
    session_row,
)
from .test_db_races import backend_pid, locked, wait_until_blocked_by

pytestmark = pytest.mark.db

RIGHT, WRONG = ExitVerdict.RIGHT_VEHICLE, ExitVerdict.WRONG_VEHICLE
SEDAN, SUV = VehicleType.SEDAN, VehicleType.SUV_CROSSOVER
WHITE, BLACK, RED = ColorName.WHITE, ColorName.BLACK, ColorName.RED

RELEASE_INSTEAD = "Release the vehicle instead"
CHECK_INSTEAD = "Mark the vehicle as checked instead"
RELEASED = "The vehicle was already released"
CLOSED_BY_STAFF = "This session was closed by staff"
NOTHING = "There is nothing to answer for this session"
NO_PLATE = "This session has no plate to check"
UNDO_FIRST = "This vehicle is marked wrong. Undo that first."
NOTE_NEEDED = "A note is required to open for a vehicle marked wrong"
SIM_REFUSED = "An operator marked this as the wrong vehicle"

TOKEN = "exit-answer-test-token-0123456789abcdef"


@pytest.fixture(autouse=True)
def sim_token(monkeypatch) -> None:
    monkeypatch.setattr(settings, "sim_control_token", TOKEN)


async def post(session_id: int, what: str, headers: dict[str, str], body: dict) -> httpx.Response:
    async with api() as client:
        return await client.post(
            f"/api/v1/sessions/{session_id}/{what}", json=body, headers=headers
        )


async def answer(
    session_id: int, headers: dict[str, str], verdict: ExitVerdict | None, **body
) -> httpx.Response:
    return await post(session_id, "exit-verdict", headers, {"verdict": verdict, **body})


async def check_off(session_id: int, headers: dict[str, str], **body) -> httpx.Response:
    return await post(session_id, "duplicate-checked", headers, body)


async def release(session_id: int, headers: dict[str, str], **body) -> httpx.Response:
    return await post(session_id, "release", headers, body)


async def sim_release(gate: str, uid: str) -> httpx.Response:
    async with api() as client:
        return await client.post(
            "/api/internal/sim/release",
            json={"gate_id": gate, "card_uid": uid},
            headers={"Authorization": f"Bearer {TOKEN}"},
        )


def ok(response: httpx.Response) -> dict:
    assert response.status_code == 200, response.text
    return response.json()


def assert_refused(response: httpx.Response, status: int, detail: str) -> None:
    assert (response.status_code, response.json()["detail"]) == (status, detail)


async def read(path: str, headers: dict[str, str]):
    async with api() as client:
        return ok(await client.get(f"/api/v1/{path}", headers=headers))


async def queue(headers: dict[str, str]) -> list[int]:
    """The sessions in the review queue. Its total and the overview's number count the same ones."""
    page = await read("sessions/review", headers)
    ids = [item["id"] for item in page["items"]]
    overview = await read("stats/summary", headers)
    assert (page["total"], overview["needs_review"]) == (len(ids), len(ids))
    return ids


async def audits(action: str) -> list[AuditLog]:
    async with WorkerSessionLocal() as db:
        query = select(AuditLog).where(AuditLog.action == action).order_by(AuditLog.id)
        return list((await db.execute(query)).scalars())


async def both_at_the_exit() -> tuple[int, int]:
    """Two vehicles on one plate, both held."""
    first, second = await two_inside()
    await leave("GUEST-1", PLATE)
    await leave("GUEST-2", PLATE, gate=CAR_OUT)
    await assert_held(first)
    await assert_held(second)
    return first, second


async def different_vehicle(uid: str = "GUEST-1", plate: str = PLATE) -> int:
    """A white sedan came in and a black SUV wants to leave on its card: held."""
    session_id = await enter(uid, plate, gate=CAR_IN, vehicle_type=SEDAN, color=WHITE)
    await leave(uid, plate, gate=CAR_OUT, vehicle_type=SUV, color=BLACK)
    row = await session_row(session_id)
    assert row.exit_hold_reason is ExitHoldReason.APPEARANCE_MISMATCH
    return session_id


async def warned_and_left() -> int:
    """A white sedan came in and a black one left: only warned about."""
    await add_lanes()
    session_id = await enter("GUEST-1", PLATE, gate=CAR_IN, vehicle_type=SEDAN, color=WHITE)
    await leave("GUEST-1", PLATE, gate=CAR_OUT, vehicle_type=SEDAN, color=BLACK)
    row = await session_row(session_id)
    assert (row.status, row.appearance_verdict, row.needs_review) == (
        SessionStatus.CLOSED, AppearanceVerdict.UNCERTAIN, True,
    )
    return session_id


# --- the release records the answer ---------------------------------------------------------------


async def test_db_release_records_right_vehicle(fresh_db, events, commands):
    first, second = await both_at_the_exit()
    headers = await auth_headers()
    body = ok(await release(first, headers))

    row = await session_row(first)
    assert (row.exit_verdict, row.exit_verdict_by, row.exit_verdict_at) == (
        RIGHT, row.released_by, row.released_at,
    )
    assert row.exit_verdict_at is not None
    assert (body["exit_verdict"], body["exit_verdict_by"]) == ("right_vehicle", "operator")
    assert body["needs_review"] is True, "a release keeps the flags"
    [case] = await cases()
    assert (checked(case), case.closed_at) == ((True, False), None), "the other is still held"

    ok(await release(second, headers))
    [case] = await cases()
    assert (case.outcome, case.closed_by) == (BOTH_RIGHT, row.released_by)


async def test_db_a_simulators_release_records_no_answer(fresh_db, events, commands):
    first, second = await both_at_the_exit()
    ok(await sim_release(MOTO_OUT, "GUEST-1"))
    ok(await sim_release(CAR_OUT, "GUEST-2"))

    for session_id in (first, second):
        row = await session_row(session_id)
        assert row.status is SessionStatus.CLOSED and row.released_by_sim is True
        assert (row.exit_verdict, row.exit_verdict_by, row.exit_verdict_at) == (None, None, None)
    [case] = await cases()
    assert checked(case) == (True, True) and case.closed_at is not None
    assert (case.outcome, case.closed_by) == (None, None), "no person decided"


async def cannot_mark(session, session_id, *, user_id) -> bool:
    """mark_right, failing after it has changed the session and written that."""
    (await session.get(ParkingSession, session_id)).mismatch_flag = True
    await session.flush()
    raise RuntimeError("the case broke")


@pytest.fixture
async def impatient_requests():
    """The API's requests give up on a lock after 500 ms, as they do after 5 s in real use."""
    engine = create_async_engine(
        settings.database_url,
        poolclass=NullPool,
        connect_args={"server_settings": {"lock_timeout": "500"}},
    )

    async def session():
        async with AsyncSession(engine, expire_on_commit=False) as db:
            yield db

    app.dependency_overrides[get_session] = session
    yield
    app.dependency_overrides.pop(get_session)
    await engine.dispose()


@pytest.mark.parametrize("who", ["operator", "simulator"])
@pytest.mark.parametrize("how", ["raises", "stuck_lock"])
async def test_db_a_release_opens_even_if_the_duplicate_case_cannot_be_settled(
    fresh_db, events, commands, impatient_requests, monkeypatch, caplog, how, who
):
    """FR-1.5: the bookkeeping never keeps a barrier down. The case just stays open."""
    first, second = await both_at_the_exit()
    headers = await auth_headers()
    if how == "raises":
        monkeypatch.setattr(duplicate_plates, "mark_right", cannot_mark)
    async with WorkerSessionLocal() as holder:
        if how == "stuck_lock":
            lock = func.pg_advisory_xact_lock(duplicate_plates.DUPLICATE_LOCK)
            await holder.execute(select(lock))
        with caplog.at_level(logging.ERROR, logger=session_engine.log.name):
            if who == "operator":
                response = await release(first, headers, plate_out=OTHER)
            else:
                response = await sim_release(MOTO_OUT, "GUEST-1")
        await holder.rollback()

    ok(response)
    row = await session_row(first)
    assert row.status is SessionStatus.CLOSED and row.released_at is not None
    assert row.mismatch_flag is False, "what the failed bookkeeping wrote is rolled back"
    if who == "operator":
        assert (row.exit_verdict, row.exit_verdict_by, row.exit_verdict_at, row.plate_out) == (
            RIGHT, row.released_by, row.released_at, OTHER,
        )
    else:
        assert (row.exit_verdict, row.released_by_sim) == (None, True)
    assert at_exits(commands) == [(MOTO_OUT, GateAction.OPEN, "released", first)]
    [case] = await cases()
    assert (checked(case), case.closed_at) == ((False, False), None)
    await assert_held(second)
    errors = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    assert errors == ["could not settle the duplicate plate"]


# --- a held vehicle -------------------------------------------------------------------------------


async def test_db_wrong_vehicle_keeps_the_barrier_closed(fresh_db, events, commands):
    await add_lanes()
    session_id = await different_vehicle()
    headers = await auth_headers()
    before = datetime.now(UTC)
    body = ok(await answer(session_id, headers, WRONG))

    assert at_exits(commands) == []
    assert (body["status"], body["held"], body["needs_review"]) == ("open", True, True)
    assert (body["exit_verdict"], body["exit_verdict_by"]) == ("wrong_vehicle", "operator")
    assert before <= datetime.fromisoformat(body["exit_verdict_at"]) <= datetime.now(UTC)
    assert (body["vehicle_type_out"], body["color_name_out"]) == (SUV, BLACK)
    assert (body["vehicle_type"], body["color_name"]) == (SEDAN, WHITE)
    assert [item["id"] for item in await read("sessions/held", headers)] == [session_id]


async def test_db_wrong_vehicle_settles_its_cases_and_frees_the_other(fresh_db, events, commands):
    first, second = await two_inside()
    await leave("GUEST-1", PLATE)
    await assert_held(first)
    ok(await answer(first, await auth_headers(), WRONG))

    [case] = await cases()
    assert (case.outcome, checked(case)) == (COPIED, (False, True))
    assert case.closed_by == (await session_row(first)).exit_verdict_by
    await assert_held(first)
    await leave("GUEST-2", PLATE, gate=CAR_OUT)
    await assert_left(second)
    assert at_exits(commands) == [opened(CAR_OUT, second)]


async def test_db_right_vehicle_on_a_held_one_is_the_release(fresh_db, events, commands):
    first, _ = await both_at_the_exit()
    headers = await auth_headers()
    assert_refused(await answer(first, headers, RIGHT), 409, RELEASE_INSTEAD)
    assert_refused(await check_off(first, headers), 409, RELEASE_INSTEAD)
    assert (await assert_held(first)).exit_verdict is None
    [case] = await cases()
    assert checked(case) == (False, False)


async def test_db_opening_after_wrong_vehicle_needs_a_note_and_keeps_the_answer(
    fresh_db, events, commands
):
    first, _ = await both_at_the_exit()
    ok(await answer(first, await auth_headers(), WRONG))
    admin = await auth_headers(UserRole.ADMIN)
    for body in ({}, {"note": None}, {"note": ""}, {"note": "  \t "}):
        assert_refused(await release(first, admin, **body), 422, NOTE_NEEDED)
    assert (await assert_held(first)).released_at is None
    assert at_exits(commands) == [] and await audits("session.release") == []

    body = ok(await release(first, admin, note="the owner came with the papers"))
    assert (body["status"], body["released_by"]) == ("closed", "admin")
    assert (body["exit_verdict"], body["exit_verdict_by"]) == ("wrong_vehicle", "operator")
    assert at_exits(commands) == [(MOTO_OUT, GateAction.OPEN, "released", first)]
    [case] = await cases()
    assert (case.outcome, checked(case)) == (COPIED, (False, True)), "a true alarm stays one"


async def test_db_undo(fresh_db, events, commands):
    first, second = await both_at_the_exit()
    headers = await auth_headers()
    ok(await answer(first, headers, WRONG))
    assert await blocked_by(second) == []
    body = ok(await answer(first, headers, None))

    assert (body["exit_verdict"], body["exit_verdict_by"], body["exit_verdict_at"]) == (
        None, None, None,
    )
    assert body["held"] is True
    [case] = await cases()
    assert (case.outcome, case.closed_at, checked(case)) == (None, None, (False, False))
    assert (await blocked_by(first), await blocked_by(second)) == ([second], [first])
    ok(await release(first, headers))
    assert (await session_row(first)).exit_verdict is RIGHT, "with no answer left, none is kept"


async def test_db_undo_after_the_other_vehicle_left_does_not_block_a_closed_session(
    fresh_db, events, commands
):
    first, second = await two_inside()
    headers = await auth_headers()
    ok(await answer(first, headers, WRONG))
    await leave("GUEST-2", PLATE, gate=CAR_OUT)
    await assert_left(second)
    await patch(second, headers, needs_review=False)
    body = ok(await answer(first, headers, None))

    assert [duplicate["blocks"] for duplicate in body["duplicates"]] == [True]
    [seen_from_second] = (await read(f"sessions/{second}", headers))["duplicates"]
    assert (seen_from_second["this_checked"], seen_from_second["blocks"]) == (True, False)
    assert await queue(headers) == [first]


async def test_db_the_simulated_guard_cannot_open_a_vehicle_marked_wrong(
    fresh_db, events, commands
):
    first, _ = await both_at_the_exit()
    ok(await answer(first, await auth_headers(), WRONG))
    refused = await sim_release(MOTO_OUT, "GUEST-1")
    assert_refused(refused, 409, SIM_REFUSED)
    assert (await assert_held(first)).released_by_sim is False
    assert at_exits(commands) == [] and await audits("sim.release") == []


@pytest.mark.parametrize("who", ["operator", "simulator"])
async def test_db_a_release_waiting_behind_wrong_vehicle_does_not_open(
    fresh_db, events, commands, who
):
    """The answer commits first; the release, which waited for the row, finds it."""
    await add_lanes()
    session_id = await different_vehicle()
    headers = await auth_headers()
    async with WorkerSessionLocal() as guard:
        row = await locked(guard, session_id)
        row.exit_verdict, row.exit_verdict_at = WRONG, datetime.now(UTC)
        await guard.flush()
        attempt = asyncio.create_task(
            release(session_id, headers) if who == "operator" else sim_release(CAR_OUT, "GUEST-1")
        )
        await wait_until_blocked_by(await backend_pid(guard))
        await guard.commit()
    refused = (422, NOTE_NEEDED) if who == "operator" else (409, SIM_REFUSED)
    assert_refused(await attempt, *refused)
    row = await session_row(session_id)
    assert (row.status, row.exit_verdict, row.released_at) == (SessionStatus.OPEN, WRONG, None)
    assert at_exits(commands) == []


async def test_db_a_hold_of_unknown_length_comes_first(fresh_db, events, commands):
    """With the exit camera down there is no capture to count from, so it may have waited the
    longest. Both lists agree."""
    first, second = await two_inside()
    third = await enter("GUEST-3", PLATE)
    await leave("GUEST-1", PLATE)
    await tap(CAR_OUT, Direction.EXIT, "GUEST-2")
    await assert_held(first)
    await assert_held(second)

    headers = await auth_headers()
    held = await read("sessions/held", headers)
    assert [(item["id"], item["held_at"] is None) for item in held] == [
        (second, True), (first, False),
    ]
    assert await queue(headers) == [second, first, third], "the parked one after both"


# --- a parked vehicle whose plate is on another session too ---------------------------------------


async def test_db_wrong_vehicle_while_parked_is_held_at_the_exit(fresh_db, events, commands):
    first, second = await two_inside()
    headers = await auth_headers()
    assert_refused(await answer(first, headers, RIGHT), 409, CHECK_INSTEAD)
    body = ok(await answer(first, headers, WRONG))
    assert (body["held"], body["exit_verdict"]) == (False, "wrong_vehicle")

    await leave("GUEST-2", PLATE, gate=CAR_OUT)
    await assert_left(second)
    await leave("GUEST-1", PLATE)
    assert (await assert_held(first)).exit_verdict is WRONG
    assert at_exits(commands) == [opened(CAR_OUT, second)]
    assert_refused(await release(first, headers), 422, NOTE_NEEDED)


async def test_db_checked_while_parked_leaves_without_a_hold(fresh_db, events, commands):
    first, second = await two_inside()
    headers = await auth_headers()
    assert (await session_row(second)).needs_review is True
    body = ok(await check_off(second, headers))

    assert body["needs_review"] is False
    assert body["exit_verdict"] is None, "a check while parked is not an answer at the exit"
    [case] = await cases()
    assert (checked(case), case.closed_at) == ((False, True), None)
    await leave("GUEST-2", PLATE, gate=CAR_OUT)
    await assert_left(second)
    await leave("GUEST-1", PLATE)
    await assert_held(first)
    assert at_exits(commands) == [opened(CAR_OUT, second)]


async def test_db_checking_both_while_parked_settles_the_case(fresh_db, events, commands):
    first, second = await two_inside()
    headers = await auth_headers()
    ok(await check_off(first, headers))
    ok(await check_off(second, headers))
    [case] = await cases()
    [check, _] = await audits("session.duplicate_checked")
    assert (case.outcome, case.closed_by) == (BOTH_RIGHT, check.user_id)
    assert await queue(headers) == []


async def test_db_a_checked_vehicle_may_still_be_marked_wrong(fresh_db, events, commands):
    """While the other vehicle is undecided the case is open, so the answer may change."""
    first, second = await two_inside()
    headers = await auth_headers()
    ok(await check_off(first, headers))
    ok(await answer(first, headers, WRONG))
    [case] = await cases()
    assert (case.outcome, checked(case)) == (COPIED, (False, True))
    assert (await blocked_by(first), await blocked_by(second)) == ([second], [])


async def test_db_a_vehicle_marked_wrong_cannot_be_checked_right(fresh_db, events, commands):
    """A third vehicle on the plate opens a new case, in which the wrong one is unchecked."""
    first, second = await two_inside()
    headers = await auth_headers()
    ok(await answer(first, headers, WRONG))
    assert_refused(await check_off(first, headers), 409, UNDO_FIRST)
    third = await enter("GUEST-3", PLATE)
    async with WorkerSessionLocal() as db:
        (await db.get(ParkingSession, first)).needs_review = True
        await db.commit()
    assert_refused(await check_off(first, headers), 409, UNDO_FIRST)

    row = await session_row(first)
    assert (row.exit_verdict, row.needs_review) == (WRONG, True)
    by_pair = {(c.earlier_session_id, c.later_session_id): c for c in await cases()}
    assert checked(by_pair[first, third]) == (False, False)
    assert await blocked_by(first) == [second, third]
    assert await audits("session.duplicate_checked") == []
    assert data(events, "session_answered") == [{"session_id": first, "verdict": "wrong_vehicle"}]


async def test_db_a_checked_vehicle_with_an_unread_plate_stays_flagged(fresh_db, events, commands):
    """Its plate is still to be typed (decision 10); the tag's stood in for it."""
    await add_lanes()
    await add_tag("REG0001", PLATE, CAR)
    await enter("GUEST-1", PLATE)
    tagged = await enter("REG0001", None, gate=CAR_IN)
    assert ok(await check_off(tagged, await auth_headers()))["needs_review"] is True


async def test_db_the_earlier_vehicle_is_in_the_review_queue_too(fresh_db, events, commands):
    """Only the session whose check found the pair is flagged, because the other row may not be
    locked there. The case itself puts the earlier one in the queue."""
    first, second = await two_inside()
    headers = await auth_headers()
    assert (await session_row(first)).needs_review is False
    assert await queue(headers) == [first, second]
    ok(await check_off(first, headers))
    assert await queue(headers) == [second]


async def test_db_a_confirm_does_not_hide_an_unsettled_plate(fresh_db, events, commands):
    first, second = await two_inside()
    headers = await auth_headers()
    assert (await patch(second, headers, needs_review=False))["needs_review"] is False
    assert await queue(headers) == [first, second]


# --- a vehicle that has left ----------------------------------------------------------------------


async def test_db_answering_a_warned_vehicle_that_left(fresh_db, events, commands):
    session_id = await warned_and_left()
    headers = await auth_headers()
    commands.clear()
    # Wrong first, then every change between the two answers, with and without an undo between.
    for verdict, needs_review in (
        (WRONG, True), (RIGHT, False), (WRONG, True), (RIGHT, False), (None, True), (RIGHT, False),
    ):
        body = ok(await answer(session_id, headers, verdict))
        assert (body["exit_verdict"], body["needs_review"]) == (verdict, needs_review)
        assert (body["exit_verdict_by"], body["exit_verdict_at"] is None) == (
            ("operator", False) if verdict else (None, True)
        )
    assert await queue(headers) == []
    assert commands == [], "the vehicle has left"
    entries = await audits("session.exit_verdict")
    assert [(entry.detail["before"], entry.detail["verdict"]) for entry in entries] == [
        (None, WRONG), (WRONG, RIGHT), (RIGHT, WRONG), (WRONG, RIGHT), (RIGHT, None), (None, RIGHT),
    ]


async def test_db_wrong_vehicle_after_a_release_is_409(fresh_db, events, commands):
    """The barrier has already opened, so the guard is told instead of recorded."""
    await add_lanes()
    session_id = await different_vehicle()
    headers = await auth_headers()
    ok(await release(session_id, headers))
    for verdict in (WRONG, RIGHT, None):
        assert_refused(await answer(session_id, headers, verdict), 409, RELEASED)
    assert (await session_row(session_id)).exit_verdict is RIGHT
    assert await audits("session.exit_verdict") == []


async def test_db_an_answer_after_a_force_close_says_so(fresh_db, events, commands):
    """Nobody opened the barrier for it, so it was not released."""
    await add_lanes()
    session_id = await different_vehicle()
    headers = await auth_headers()
    await patch(session_id, headers, force_close=True)
    for verdict in (WRONG, RIGHT, None):
        assert_refused(await answer(session_id, headers, verdict), 409, CLOSED_BY_STAFF)
    assert await audits("session.exit_verdict") == []


async def test_db_an_answer_waits_for_a_release_that_is_not_committed_yet(
    fresh_db, events, commands
):
    await add_lanes()
    session_id = await different_vehicle()
    headers = await auth_headers()
    async with WorkerSessionLocal() as guard:
        row = await locked(guard, session_id)
        row.status, row.exit_ts = SessionStatus.CLOSED, datetime.now(UTC)
        await guard.flush()
        attempt = asyncio.create_task(answer(session_id, headers, WRONG))
        await wait_until_blocked_by(await backend_pid(guard))
        await guard.commit()
    assert_refused(await attempt, 409, RELEASED)
    assert (await session_row(session_id)).exit_verdict is None


# --- nothing to answer, repeats, roles ------------------------------------------------------------


async def test_db_sessions_with_nothing_to_answer(fresh_db, events, commands):
    await add_lanes()
    headers = await auth_headers()
    parked = await enter("GUEST-1", PLATE)
    left = await enter("GUEST-2", OTHER, vehicle_type=SEDAN, color=WHITE)
    await leave("GUEST-2", OTHER, vehicle_type=SEDAN, color=WHITE)
    assert (await session_row(left)).appearance_verdict is AppearanceVerdict.MATCH
    pending = await capture(MOTO_IN, Direction.ENTRY, PLATE)
    abandoned = await capture(MOTO_IN, Direction.ENTRY, PLATE)
    async with WorkerSessionLocal() as db:
        (await db.get(ParkingSession, abandoned)).status = SessionStatus.ABANDONED
        await db.commit()

    for session_id in (parked, left, pending, abandoned):
        for verdict in (RIGHT, WRONG, None):
            assert_refused(await answer(session_id, headers, verdict), 409, NOTHING)
        assert_refused(await check_off(session_id, headers), 409, NO_PLATE)
    assert_refused(await answer(999, headers, WRONG), 404, "Session not found")
    assert_refused(await check_off(999, headers), 404, "Session not found")
    assert data(events, "session_answered") == []


async def test_db_a_plate_is_checked_once(fresh_db, events, commands):
    """Checked already, settled, and left: there is no plate to check."""
    first, second = await two_inside()
    headers = await auth_headers()
    ok(await check_off(first, headers))
    assert_refused(await check_off(first, headers), 409, NO_PLATE)
    ok(await check_off(second, headers))
    assert_refused(await check_off(second, headers), 409, NO_PLATE)
    assert_refused(await answer(second, headers, WRONG), 409, NOTHING)
    await leave("GUEST-1", PLATE)
    assert_refused(await check_off(first, headers), 409, NO_PLATE)
    assert len(await audits("session.duplicate_checked")) == 2


@pytest.mark.parametrize("where", ["held", "parked", "left"])
async def test_db_repeating_an_answer_changes_nothing(fresh_db, events, commands, where):
    """Two guards may press the same button."""
    if where == "left":
        session_id = await warned_and_left()
    else:
        session_id, _ = await (both_at_the_exit() if where == "held" else two_inside())
    first_guard = await auth_headers()
    second_guard = await auth_headers(UserRole.ADMIN)

    assert ok(await answer(session_id, first_guard, None))["exit_verdict"] is None
    assert await audits("session.exit_verdict") == []
    once = ok(await answer(session_id, first_guard, WRONG))
    assert ok(await answer(session_id, second_guard, WRONG, note="me too")) == once
    ok(await answer(session_id, first_guard, None))
    ok(await answer(session_id, second_guard, None))
    assert len(await audits("session.exit_verdict")) == 2
    assert [sent["verdict"] for sent in data(events, "session_answered")] == [WRONG, None]


async def test_db_viewers_cannot_answer(fresh_db, events, commands):
    first, second = await two_inside()
    await leave("GUEST-1", PLATE)
    viewer = await auth_headers(UserRole.VIEWER)
    assert (await answer(first, viewer, WRONG)).status_code == 403
    assert (await check_off(second, viewer)).status_code == 403
    assert (await session_row(first)).exit_verdict is None
    [case] = await cases()
    assert checked(case) == (False, False)


async def test_db_answers_are_audited(fresh_db, events, commands):
    first, second = await two_inside()
    headers = await auth_headers()
    ok(await check_off(second, headers, note="papers are fine"))
    ok(await answer(first, headers, WRONG, note="other engine number"))
    ok(await answer(first, headers, None))

    [check] = await audits("session.duplicate_checked")
    wrong, undone = await audits("session.exit_verdict")
    assert check.detail == {"note": "papers are fine"}
    assert wrong.detail == {
        "verdict": "wrong_vehicle", "before": None, "note": "other engine number",
    }
    assert undone.detail == {"verdict": None, "before": "wrong_vehicle", "note": None}
    assert [(row.entity, row.entity_id) for row in (check, wrong, undone)] == [
        ("session", str(second)), ("session", str(first)), ("session", str(first)),
    ]
    assert len({row.user_id for row in (check, wrong, undone)} - {None}) == 1
    assert data(events, "session_answered") == [
        {"session_id": second, "verdict": "right_vehicle"},
        {"session_id": first, "verdict": "wrong_vehicle"},
        {"session_id": first, "verdict": None},
    ]


# --- what the API shows of the cases --------------------------------------------------------------


async def test_db_duplicates_are_shown_on_both_sessions(fresh_db, events, commands):
    """Each session shows the other one: its own entry photo, look, gate and time."""
    await add_lanes()
    await add_tag("REG0001", PLATE, CAR)
    first = await enter(
        "GUEST-1", PLATE, vehicle_type=SEDAN, color=WHITE, recognition_id=41,
        image_ref="entry/first.jpg",
    )
    # A weak read of another plate: the tag's is the one that matched, so it is the one shown.
    second = await enter("REG0001", OTHER, gate=CAR_IN, conf=0.5, color=RED)
    headers = await auth_headers()
    ok(await check_off(first, headers))

    [case] = await cases()
    entered = [(await session_row(session_id)).entry_ts for session_id in (first, second)]
    shared = dict(case_id=case.id, opened_at=case.opened_at, closed_at=None, outcome=None)
    from_first = DuplicateOut(
        **shared, session_id=second, plate=SHOWN, status=SessionStatus.OPEN, entry_gate=CAR_IN,
        entry_ts=entered[1], vehicle_type=None, color_name=RED, recognition_in_id=None,
        image_in_ref=None, this_checked=True, other_checked=False, blocks=False,
    )
    from_second = DuplicateOut(
        **shared, session_id=first, plate=SHOWN, status=SessionStatus.OPEN, entry_gate=MOTO_IN,
        entry_ts=entered[0], vehicle_type=SEDAN, color_name=WHITE, recognition_in_id=41,
        image_in_ref="entry/first.jpg", this_checked=False, other_checked=True, blocks=True,
    )
    for session_id, expected in ((first, from_first), (second, from_second)):
        [shown] = (await read(f"sessions/{session_id}", headers))["duplicates"]
        assert DuplicateOut.model_validate(shown) == expected


async def test_db_settled_duplicates_are_listed_in_entry_order(fresh_db, events, commands):
    """The other session's entry time, then its id; a settled case stays on the session."""
    first, second = await two_inside()
    third = await enter("GUEST-3", PLATE)
    fourth = await enter("GUEST-4", PLATE)
    async with WorkerSessionLocal() as db:
        earliest = datetime.now(UTC) - timedelta(hours=1)
        await db.execute(
            update(ParkingSession)
            .where(ParkingSession.id.in_([third, fourth]))
            .values(entry_ts=earliest)
        )
        await db.commit()
    headers = await auth_headers()
    await patch(second, headers, plate_in=OTHER)

    shown = (await read(f"sessions/{first}", headers))["duplicates"]
    assert [(d["session_id"], d["outcome"], d["blocks"]) for d in shown] == [
        (third, None, True), (fourth, None, True), (second, MISREAD, False),
    ]
    assert shown[-1]["plate"] == "30A-999.99" and shown[-1]["closed_at"] is not None


async def test_db_every_route_that_returns_a_session_carries_its_duplicates(
    fresh_db, events, commands
):
    first, second = await two_inside()
    await leave("GUEST-1", PLATE)
    headers = await auth_headers()
    vehicle_id = (await session_row(first)).vehicle_id
    returned = {
        "single": [await read(f"sessions/{first}", headers)],
        "held": await read("sessions/held", headers),
        "patch": [await patch(first, headers, color_name="red")],
        "wrong": [ok(await answer(first, headers, WRONG))],
        "undone": [ok(await answer(first, headers, None))],
        "checked": [ok(await check_off(second, headers))],
        "released": [ok(await release(first, headers))],
    }
    for path in ("sessions", "sessions/review", f"vehicles/{vehicle_id}/sessions"):
        page = await read(path, headers)
        returned[path] = [item for item in page["items"] if item["id"] in (first, second)]

    others = {first: [second], second: [first]}
    for route, items in returned.items():
        assert items, route
        for item in items:
            shown = [duplicate["session_id"] for duplicate in item["duplicates"]]
            assert shown == others[item["id"]], route


async def test_db_a_page_of_sessions_takes_one_query_for_its_duplicates(
    fresh_db, events, commands
):
    first, second = await two_inside()
    third = await enter("GUEST-3", OTHER)
    statements: list[str] = []

    def record(connection, cursor, statement, *_) -> None:
        statements.append(statement)

    async with WorkerSessionLocal() as db:
        outs = await sessions_out(db, session_rows().order_by(ParkingSession.id))
        for out in outs:
            out.duplicates = []
        event.listen(worker_engine.sync_engine, "before_cursor_execute", record)
        try:
            await duplicate_plates.attach(db, [])
            assert statements == []
            await duplicate_plates.attach(db, outs)
        finally:
            event.remove(worker_engine.sync_engine, "before_cursor_execute", record)
    assert len(statements) == 1
    assert {out.id: [d.session_id for d in out.duplicates] for out in outs} == {
        first: [second], second: [first], third: [],
    }


async def test_db_the_queue_the_exit_and_the_api_agree_on_what_blocks(fresh_db):
    """case_blocks is written once in Python and once in SQL. Every state of a case, seen from
    either side, gives one answer in both; a session that is not open is never blocked."""
    now = datetime.now(UTC)
    states = [(False, None), *((True, outcome) for outcome in (None, *DuplicateOutcome))]
    expected: set[int] = set()
    async with WorkerSessionLocal() as db:
        for is_checked in (False, True):
            for closed, outcome in states:
                for status in (SessionStatus.OPEN, SessionStatus.CLOSED):
                    pair = [ParkingSession(status=status, entry_ts=now) for _ in range(2)]
                    db.add_all(pair)
                    await db.flush()
                    db.add(
                        DuplicatePlateCase(
                            earlier_session_id=pair[0].id, later_session_id=pair[1].id,
                            plate=PLATE, earlier_checked=is_checked, later_checked=not is_checked,
                            outcome=outcome, closed_at=now if closed else None,
                        )
                    )
                    if status is SessionStatus.OPEN:
                        for ps, mark in zip(pair, (is_checked, not is_checked), strict=True):
                            if case_blocks(mark, closed, outcome):
                                expected.add(ps.id)
        await db.commit()

        clause = duplicate_plates.blocked_clause()
        in_sql = (await db.execute(select(ParkingSession.id).where(clause))).scalars().all()
        outs = await sessions_out(db, session_rows())
    assert expected and set(in_sql) == expected
    assert {out.id for out in outs if any(d.blocks for d in out.duplicates)} == expected
