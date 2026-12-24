"""A plate that is already inside (plan 5a, spec 2026-12-23 section 5.5), against spl_pytest.

Two open sessions on one plate make a case: the entry opens, and both vehicles are held at the
exit until a person has looked at them.
"""

import asyncio
import logging
import re
from datetime import UTC, datetime, timedelta

import pytest
from sp_schemas import (
    AlertKind,
    AlertSeverity,
    CardEvent,
    Direction,
    DuplicateOutcome,
    ExitHoldReason,
    GateAction,
    SessionStatus,
    uuid7,
)
from sp_schemas.plate import format_plate
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.config import settings
from app.db import WorkerSessionLocal
from app.models import DuplicatePlateCase, ParkingSession, User
from app.models.base import LOT_TZ
from app.services import duplicate_plates, session_engine

from .db_helpers import (
    MOTO,
    ROOMY,
    add_lanes,
    add_tag,
    api,
    auth_headers,
    capture,
    data,
    open_session,
    tap,
)
from .test_db_exit_decision import (
    CAR_IN,
    CAR_OUT,
    MOTO_IN,
    MOTO_OUT,
    alerts_of,
    at_exits,
    enter,
    leave,
    opened,
    session_row,
)

pytestmark = pytest.mark.db

PLATE, NEAR, ONE_DIGIT_OFF, OTHER = "51K12345", "51KI2345", "51K12346", "30A99999"
SHOWN = "51K-123.45"

DUPLICATE = AlertKind.DUPLICATE_PLATE
STALE, MISREAD, COPIED, BOTH_RIGHT = (
    DuplicateOutcome.STALE_SESSION,
    DuplicateOutcome.MISREAD,
    DuplicateOutcome.COPIED_PLATE,
    DuplicateOutcome.BOTH_RIGHT,
)


async def cases() -> list[DuplicatePlateCase]:
    async with WorkerSessionLocal() as db:
        query = select(DuplicatePlateCase).order_by(DuplicatePlateCase.id)
        return list((await db.execute(query)).scalars())


async def pairs() -> list[tuple[int, int]]:
    return [(case.earlier_session_id, case.later_session_id) for case in await cases()]


def checked(case: DuplicatePlateCase) -> tuple[bool, bool]:
    return case.earlier_checked, case.later_checked


async def two_inside() -> tuple[int, int]:
    """Two guests on one plate, the first through the motorbike lane, the second the car lane."""
    await add_lanes()
    return await enter("GUEST-1", PLATE), await enter("GUEST-2", PLATE, gate=CAR_IN)


async def patch(session_id: int, headers: dict[str, str], **body) -> dict:
    async with api() as client:
        response = await client.patch(
            f"/api/v1/sessions/{session_id}", json=body, headers=headers
        )
    assert response.status_code == 200, response.text
    return response.json()


async def user_id() -> int:
    """The id of the one user a test makes."""
    async with WorkerSessionLocal() as db:
        return (await db.execute(select(User.id))).scalar_one()


async def mark(what, session_id: int, **kw) -> None:
    """One of the guard's marks, in a transaction of its own."""
    async with WorkerSessionLocal() as db:
        await what(db, session_id, **kw)
        await db.commit()


async def blocked_by(session_id: int) -> list[int]:
    async with WorkerSessionLocal() as db:
        return await duplicate_plates.blocking(db, session_id)


async def assert_held(session_id: int) -> ParkingSession:
    row = await session_row(session_id)
    assert row.status is SessionStatus.OPEN, row
    assert row.exit_hold_reason is ExitHoldReason.DUPLICATE_PLATE, row
    return row


async def assert_left(session_id: int) -> None:
    row = await session_row(session_id)
    assert row.status is SessionStatus.CLOSED and row.exit_hold_reason is None, row


# --- the entry opens, and both exits hold -------------------------------------------------------


async def test_db_a_second_vehicle_on_a_plate_enters_and_both_are_held(
    fresh_db, events, commands
):
    await add_lanes()
    first = await enter("GUEST-1", PLATE)
    async with WorkerSessionLocal() as db:
        morning = datetime(2026, 12, 1, 1, 12, tzinfo=UTC)
        await db.execute(
            update(ParkingSession).where(ParkingSession.id == first).values(entry_ts=morning)
        )
        await db.commit()
    second = await enter("GUEST-2", PLATE, gate=CAR_IN)

    assert commands == [
        (MOTO_IN, GateAction.OPEN, "session_opened", first),
        (CAR_IN, GateAction.OPEN, "session_opened", second),
    ], "an entry is never blocked by a plate that is already inside"
    [case] = await cases()
    assert (case.earlier_session_id, case.later_session_id, case.plate) == (first, second, PLATE)
    assert (checked(case), case.outcome, case.closed_at) == ((False, False), None, None)

    row = await session_row(second)
    assert row.needs_review is True
    [alert] = await alerts_of(DUPLICATE)
    assert alert.severity is AlertSeverity.WARNING
    assert (alert.entity, alert.entity_id) == ("session", str(second))
    assert alert.message == (
        f"Plate {SHOWN} is already inside: session {first} entered at {MOTO_IN}, 08:12; "
        f"session {second} entered at {CAR_IN}, {row.entry_ts.astimezone(LOT_TZ):%H:%M}"
    )
    assert data(events, "session_open")[1]["needs_review"] is True
    assert data(events, "duplicate_plate") == [
        {
            "session_id": second,
            "other_session_ids": [first],
            "plate": SHOWN,
            "gate_id": CAR_IN,
            "ts": row.entry_ts.isoformat(),
        }
    ]

    await leave("GUEST-1", PLATE)
    await leave("GUEST-2", PLATE, gate=CAR_OUT)
    for session_id in (first, second):
        assert (await assert_held(session_id)).needs_review is True
    assert at_exits(commands) == [], "a held exit sends no command"
    holds = (await alerts_of(DUPLICATE))[1:]
    assert [(a.severity, a.entity_id, a.message) for a in holds] == [
        (
            AlertSeverity.CRITICAL,
            str(here),
            f"Exit held on session {here} at {gate}: plate {SHOWN} is also on session {other}",
        )
        for here, gate, other in ((first, MOTO_OUT, second), (second, CAR_OUT, first))
    ]
    assert [held["reason"] for held in data(events, "session_held")] == ["duplicate_plate"] * 2


# --- what is compared ---------------------------------------------------------------------------


async def test_db_a_near_match_counts(fresh_db, events, commands):
    """The exit's own rule (plates_match): a confusable character is the same plate, another
    digit is another plate."""
    await add_lanes()
    first = await enter("GUEST-1", PLATE)
    await enter("GUEST-2", ONE_DIGIT_OFF)
    assert await cases() == []
    near = await enter("GUEST-3", NEAR)
    assert await pairs() == [(first, near)]


async def test_db_an_unread_plate_is_not_compared(fresh_db, events, commands):
    await add_lanes()
    await enter("GUEST-1", PLATE, conf=0.5)
    await enter("GUEST-2", PLATE)
    await enter("GUEST-3", PLATE, conf=0.5)
    await enter("GUEST-4", None)
    assert await cases() == []
    assert await alerts_of(DUPLICATE) == [] and data(events, "duplicate_plate") == []


async def test_db_a_tag_supplies_the_plate(fresh_db, events, commands):
    """The expected plate is the exit's (spec 5.4): a tag stands in for an unread entry."""
    await add_lanes()
    await add_tag("REG0001", PLATE, MOTO)
    guest = await enter("GUEST-1", PLATE)
    tagged = await enter("REG0001", None)
    assert await pairs() == [(guest, tagged)]
    [event] = data(events, "duplicate_plate")
    assert (event["session_id"], event["plate"]) == (tagged, SHOWN)


async def test_db_real_and_simulated_sessions_are_not_compared(fresh_db, events, commands):
    await add_lanes()
    real = await enter("GUEST-1", PLATE, sim=False)
    simulated = await enter("GUEST-2", PLATE)
    assert await cases() == []
    second_real = await enter("GUEST-3", PLATE, sim=False)
    second_simulated = await enter("GUEST-4", PLATE)
    assert await pairs() == [(real, second_real), (simulated, second_simulated)]


async def test_db_three_vehicles_make_three_cases(fresh_db, events, commands):
    first, second = await two_inside()
    third = await enter("GUEST-3", PLATE)

    assert sorted(await pairs()) == [(first, second), (first, third), (second, third)]
    _, alert = await alerts_of(DUPLICATE)
    assert alert.entity_id == str(third)
    named = re.findall(r"session (\d+) entered", alert.message)
    assert named == [str(first), str(second), str(third)], "in entry order"
    assert data(events, "duplicate_plate")[-1]["other_session_ids"] == [first, second]
    assert await blocked_by(second) == [first, third]


async def many_inside(count: int) -> None:
    """Sessions that came in on the plate an hour ago."""
    await add_lanes()
    earlier = datetime.now(UTC) - timedelta(hours=1)
    async with WorkerSessionLocal() as db:
        db.add_all(
            ParkingSession(
                status=SessionStatus.OPEN, sim=True, entry_gate=MOTO_IN, entry_ts=earlier,
                created_at=earlier, plate_in=PLATE, plate_in_readable=True,
            )
            for _ in range(count)
        )
        await db.commit()


async def test_db_a_long_list_of_sessions_is_cut_to_fit_the_alert(fresh_db, events, commands):
    """An alert holds 512 characters. An overflow would lose the cases with the alert."""
    await many_inside(14)
    await enter("GUEST-1", PLATE)

    assert len(await cases()) == 14
    [alert] = await alerts_of(DUPLICATE)
    assert len(alert.message) <= 512
    [rest] = re.findall(r"; and (\d+) more$", alert.message)
    assert alert.message.count(" entered at ") + int(rest) == 15


async def test_db_a_long_list_of_sessions_is_cut_to_fit_the_hold_alert(
    fresh_db, events, commands
):
    """An overflow would leave the vehicle at a closed barrier with no alert and no hold."""
    await many_inside(150)
    last = await enter("GUEST-1", PLATE)
    await leave("GUEST-1", PLATE)

    await assert_held(last)
    alert = (await alerts_of(DUPLICATE))[-1]
    assert (alert.severity, alert.entity_id) == (AlertSeverity.CRITICAL, str(last))
    assert len(alert.message) <= 512
    head = f"Exit held on session {last} at {MOTO_OUT}: plate {SHOWN} is also on session 1, 2, "
    assert alert.message.startswith(head)
    [listed, rest] = re.findall(r"on session ([\d, ]+); and (\d+) more$", alert.message)[0]
    assert len(listed.split(", ")) + int(rest) == 150


# --- how a case ends: a correction --------------------------------------------------------------


async def test_db_correcting_the_misread_plate_frees_both(fresh_db, events, commands):
    first, second = await two_inside()
    headers = await auth_headers()
    await patch(second, headers, plate_in=OTHER)

    [case] = await cases()
    assert (case.outcome, case.closed_by) == (MISREAD, await user_id())
    assert case.closed_at is not None
    assert (await blocked_by(first), await blocked_by(second)) == ([], [])

    await leave("GUEST-1", PLATE)
    await leave("GUEST-2", OTHER, gate=CAR_OUT)
    await assert_left(first)
    await assert_left(second)
    assert at_exits(commands) == [opened(MOTO_OUT, first), opened(CAR_OUT, second)]


async def test_db_changing_the_plate_back_reopens_the_case(fresh_db, events, commands):
    """Decision 6: the same case, open again, with what the guard had already checked. Its
    review flag wins over a Confirm in the same request."""
    first, second = await two_inside()
    headers = await auth_headers()
    await mark(duplicate_plates.mark_right, first, user_id=await user_id())
    await patch(second, headers, plate_in=OTHER)
    out = await patch(second, headers, plate_in=PLATE, needs_review=False)

    [case] = await cases()
    assert (case.outcome, case.closed_by, case.closed_at) == (None, None, None)
    assert checked(case) == (True, False), "a mark says a person looked at that vehicle"
    assert (await blocked_by(first), await blocked_by(second)) == ([], [first])
    assert out["needs_review"] is True
    assert len(await alerts_of(DUPLICATE)) == 2
    event = data(events, "duplicate_plate")[-1]
    assert event == {
        "session_id": second,
        "other_session_ids": [first],
        "plate": SHOWN,
        "gate_id": CAR_IN,
        "ts": event["ts"],
    }


async def test_db_a_misread_case_stays_settled_once_the_other_vehicle_has_left(
    fresh_db, events, commands
):
    """No second vehicle is inside on the plate any more, so nothing is left to hold for."""
    first, second = await two_inside()
    headers = await auth_headers()
    await patch(second, headers, plate_in=OTHER)
    [settled] = await cases()
    await leave("GUEST-1", PLATE)
    await assert_left(first)
    out = await patch(second, headers, plate_in=PLATE, needs_review=False)

    [case] = await cases()
    assert (case.outcome, case.closed_by, case.closed_at) == (
        MISREAD, await user_id(), settled.closed_at,
    )
    assert out["needs_review"] is False
    assert len(await alerts_of(DUPLICATE)) == 1
    assert len(data(events, "duplicate_plate")) == 1
    await leave("GUEST-2", PLATE, gate=CAR_OUT)
    await assert_left(second)
    assert at_exits(commands) == [opened(MOTO_OUT, first), opened(CAR_OUT, second)]


async def test_db_confirming_a_settled_plate_opens_nothing_new(fresh_db, events, commands):
    first, second = await two_inside()
    headers = await auth_headers()
    for session_id in (first, second):
        await mark(duplicate_plates.mark_right, session_id, user_id=await user_id())
    await patch(second, headers, plate_in=PLATE)

    [case] = await cases()
    assert case.outcome is BOTH_RIGHT
    assert len(await alerts_of(DUPLICATE)) == 1
    assert len(data(events, "duplicate_plate")) == 1


async def test_db_confirming_an_unread_plate_checks_it(fresh_db, events, commands):
    """The plate is known only from the moment staff confirm it, so it is compared then."""
    await add_lanes()
    first = await enter("GUEST-1", PLATE)
    second = await enter("GUEST-2", PLATE, conf=0.5)
    assert await cases() == []
    await patch(second, await auth_headers(), plate_in=PLATE)
    assert await pairs() == [(first, second)]


async def test_db_clearing_a_plate_settles_nothing(fresh_db, events, commands):
    """With no plate to compare, the case stays and still holds the vehicle."""
    first, second = await two_inside()
    await patch(second, await auth_headers(), plate_in="")
    [case] = await cases()
    assert case.closed_at is None

    await leave("GUEST-2", PLATE, gate=CAR_OUT)
    await assert_held(second)
    assert (await alerts_of(DUPLICATE))[-1].message == (
        f"Exit held on session {second} at {CAR_OUT}: its plate is also on session {first}"
    )


async def test_db_a_corrected_plate_of_a_departed_vehicle_is_not_checked(
    fresh_db, events, commands
):
    await add_lanes()
    left = await enter("GUEST-1", OTHER)
    await leave("GUEST-1", OTHER)
    await enter("GUEST-2", PLATE)
    await patch(left, await auth_headers(), plate_in=PLATE)
    assert await cases() == []


# --- how a case ends: a force-close -------------------------------------------------------------


async def test_db_closing_the_stale_session_frees_the_other(fresh_db, events, commands):
    first, second = await two_inside()
    await patch(first, await auth_headers(), force_close=True)

    [case] = await cases()
    assert (case.outcome, case.closed_by) == (STALE, await user_id())
    assert case.closed_at is not None
    await leave("GUEST-2", PLATE, gate=CAR_OUT)
    await assert_left(second)
    assert at_exits(commands) == [opened(CAR_OUT, second)], "the force-close sent no command"


async def test_db_a_plate_typed_with_a_force_close_opens_no_case(fresh_db, events, commands):
    """The session is leaving, so its plate is not compared; its open case is a stale session."""
    first, second = await two_inside()
    third = await enter("GUEST-3", OTHER)
    await patch(first, await auth_headers(), plate_in=OTHER, force_close=True)
    [case] = await cases()
    assert case.outcome is STALE
    assert (await blocked_by(second), await blocked_by(third)) == ([], [])


async def test_db_force_closing_a_checked_session_keeps_the_other_held(
    fresh_db, events, commands
):
    """Decision 7: the closed vehicle was the right one, so the other is still to be looked at."""
    first, second = await two_inside()
    headers = await auth_headers()
    await mark(duplicate_plates.mark_right, first, user_id=await user_id())
    await patch(first, headers, force_close=True)

    [case] = await cases()
    assert (case.outcome, case.closed_at) == (None, None)
    await leave("GUEST-2", PLATE, gate=CAR_OUT)
    await assert_held(second)


async def test_db_the_mocks_reset_closes_cases_without_an_outcome(fresh_db, events, commands):
    await two_inside()
    async with WorkerSessionLocal() as db:
        counts = await session_engine.retire_sim_sessions(db)
    assert counts == session_engine.SimRetirement(closed=2, abandoned=0, failed=0)
    [case] = await cases()
    assert case.closed_at is not None
    assert (case.outcome, case.closed_by) == (None, None), "no person decided"


# --- how a case ends: the guard's marks ---------------------------------------------------------


async def test_db_a_checked_vehicle_leaves_and_the_other_is_held(fresh_db, events, commands):
    first, second = await two_inside()
    await auth_headers()
    await mark(duplicate_plates.mark_right, first, user_id=await user_id())
    await leave("GUEST-1", PLATE)
    await leave("GUEST-2", PLATE, gate=CAR_OUT)
    await assert_left(first)
    await assert_held(second)

    await mark(duplicate_plates.mark_right, second, user_id=await user_id())
    [case] = await cases()
    assert (case.outcome, case.closed_by, checked(case)) == (
        BOTH_RIGHT, await user_id(), (True, True),
    )
    assert case.closed_at is not None


async def test_db_a_case_no_person_settled_has_no_outcome(fresh_db, events, commands):
    for session_id in await two_inside():
        await mark(duplicate_plates.mark_right, session_id, user_id=None)
    [case] = await cases()
    assert (case.outcome, case.closed_by, checked(case)) == (None, None, (True, True))
    assert case.closed_at is not None


async def test_db_the_wrong_vehicle_stays_held_and_the_other_leaves(fresh_db, events, commands):
    first, second = await two_inside()
    third = await enter("GUEST-3", PLATE)
    await auth_headers()
    # A guard may change a "right vehicle" into a wrong one while its case is open.
    await mark(duplicate_plates.mark_right, first, user_id=await user_id())
    await mark(duplicate_plates.mark_wrong, first, user_id=await user_id())

    by_pair = {(c.earlier_session_id, c.later_session_id): c for c in await cases()}
    for other in (second, third):
        case = by_pair[first, other]
        assert (case.outcome, checked(case)) == (COPIED, (False, True))
        assert (case.closed_by, case.closed_at is None) == (await user_id(), False)
    assert by_pair[second, third].closed_at is None, "a case it is no part of"
    assert await blocked_by(first) == [second, third]
    assert (await blocked_by(second), await blocked_by(third)) == ([third], [second])


async def test_db_undoing_a_wrong_vehicle_reopens_its_cases(fresh_db, events, commands):
    """The other vehicle is to be checked again, unless it has already left."""
    first, second = await two_inside()
    third = await enter("GUEST-3", PLATE)
    await auth_headers()
    await mark(duplicate_plates.mark_wrong, first, user_id=await user_id())
    await mark(duplicate_plates.mark_wrong, third, user_id=await user_id())
    await leave("GUEST-2", PLATE, gate=CAR_OUT)
    await assert_left(second)

    await mark(duplicate_plates.undo_wrong, first)
    by_pair = {(c.earlier_session_id, c.later_session_id): c for c in await cases()}
    case = by_pair[first, second]
    assert (case.outcome, case.closed_by, case.closed_at) == (None, None, None)
    assert checked(case) == (False, True), "the second vehicle has left"
    case = by_pair[first, third]
    assert (case.outcome, checked(case)) == (None, (False, False))
    assert by_pair[second, third].outcome is COPIED, "another vehicle's answer"
    assert await blocked_by(third) == [first, second]


# --- no capture, races and failures -------------------------------------------------------------


async def test_db_a_duplicate_without_a_capture_is_held_and_reports_the_outage(
    fresh_db, events, commands
):
    """Switching off the exit camera does not get round a case, and the dead camera is still
    reported (R9). The second card at that gate is refused (plan 5c): its session is not held for
    the vehicle in front of the arm."""
    first, second = await two_inside()
    await tap(MOTO_OUT, Direction.EXIT, "GUEST-1")
    await tap(MOTO_OUT, Direction.EXIT, "GUEST-2")

    assert (await assert_held(first)).exit_capture_missing is True
    other = await session_row(second)
    assert (other.status, other.exit_hold_reason) == (SessionStatus.OPEN, None)
    [refused] = data(events, "gate_reject")
    assert refused["reason"] == "VEHICLE_HELD"
    assert at_exits(commands) == []
    [outage] = await alerts_of(AlertKind.EXIT_CAMERA_OUTAGE)
    assert (outage.severity, outage.entity, outage.entity_id) == (
        AlertSeverity.CRITICAL, "gate", MOTO_OUT,
    )
    assert outage.message == (
        f"Exit camera outage at {MOTO_OUT}: session {first} had no capture to check"
    )
    assert len(await alerts_of(DUPLICATE)) == 2, "the entry's and the first hold's"


async def test_db_two_entries_at_once_open_one_case(fresh_db, events, commands):
    """Neither entry sees the other's uncommitted session, so without DUPLICATE_LOCK both would
    find nothing. The time limit is the lock timeout: a deadlock would meet it."""
    await add_lanes()
    loop = asyncio.get_running_loop()
    for round_ in range(10):
        plate = f"51K{20000 + round_}"
        await capture(MOTO_IN, Direction.ENTRY, plate)
        await capture(CAR_IN, Direction.ENTRY, plate)
        started = loop.time()
        await asyncio.gather(
            tap(MOTO_IN, Direction.ENTRY, f"MOTO-{round_}"),
            tap(CAR_IN, Direction.ENTRY, f"CAR-{round_}"),
        )
        assert loop.time() - started < 5.0
        both = {(await open_session(f"{lane}-{round_}")).id for lane in ("MOTO", "CAR")}
        [case] = [case for case in await cases() if case.plate == plate]
        assert {case.earlier_session_id, case.later_session_id} == both
        earlier = await session_row(case.earlier_session_id)
        later = await session_row(case.later_session_id)
        assert earlier.entry_ts <= later.entry_ts


@pytest.mark.parametrize("how", ["raises", "cannot_be_saved"])
async def test_db_a_failing_duplicate_check_does_not_keep_the_entry_closed(
    fresh_db, events, commands, monkeypatch, caplog, how
):
    """FR-1.5. The check fails after it has already changed the session, or only when its rows
    are written, so what it did is rolled back and the rest of the entry is kept."""

    async def broken(session, ps, s, user_id=None):
        ps.needs_review = True
        await session.flush()
        if how == "raises":
            raise RuntimeError("the check broke")
        session.add(DuplicatePlateCase(earlier_session_id=1, later_session_id=2, plate="X" * 99))
        return [1]

    monkeypatch.setattr(duplicate_plates, "check", broken)
    await add_lanes()
    with caplog.at_level(logging.ERROR, logger=session_engine.log.name):
        session_id = await enter("GUEST-1", PLATE)

    row = await session_row(session_id)
    assert (row.status, row.card_uid, row.needs_review) == (SessionStatus.OPEN, "GUEST-1", False)
    assert commands == [(MOTO_IN, GateAction.OPEN, "session_opened", session_id)]
    [opened_event] = data(events, "session_open")
    assert (opened_event["session_id"], opened_event["plate"], opened_event["card_kind"]) == (
        session_id, format_plate(PLATE), "guest",
    )
    assert [record.getMessage() for record in caplog.records] == [
        "could not check for a duplicate plate"
    ]
    assert data(events, "duplicate_plate") == []


async def test_db_a_stuck_duplicate_lock_does_not_keep_the_entry_closed(
    fresh_db, events, commands
):
    """Another connection never lets go of the lock. The entry gives up after its lock timeout
    and opens, with no case (test_db_races has the same engine)."""
    await add_lanes()
    await enter("GUEST-1", PLATE)
    await capture(CAR_IN, Direction.ENTRY, PLATE)
    event = CardEvent(
        event_id=uuid7(), node_id=CAR_IN, ts=datetime.now(UTC), sim=True,
        card_uid="GUEST-2", direction=Direction.ENTRY,
    )
    impatient = create_async_engine(
        settings.database_url,
        poolclass=NullPool,
        connect_args={"server_settings": {"lock_timeout": "500"}},
    )
    try:
        async with WorkerSessionLocal() as holder:
            lock = func.pg_advisory_xact_lock(duplicate_plates.DUPLICATE_LOCK)
            await holder.execute(select(lock))
            async with AsyncSession(impatient, expire_on_commit=False) as db:
                await session_engine.on_card_event(db, event, ROOMY)
            await holder.rollback()
    finally:
        await impatient.dispose()

    entered = await open_session("GUEST-2")
    assert entered is not None and entered.entry_gate == CAR_IN
    assert commands[-1] == (CAR_IN, GateAction.OPEN, "session_opened", entered.id)
    assert await cases() == [] and data(events, "duplicate_plate") == []
