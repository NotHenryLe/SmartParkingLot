"""A second card does not open for a held vehicle (plan 5c), against spl_pytest.

While a vehicle is held at an exit and no guard has answered for it, a card tapped there without
a photo is refused: nobody can tell that it is not the held vehicle leaving.
"""

import pytest
from sp_schemas import (
    AlertKind,
    AlertSeverity,
    Direction,
    ExitHoldReason,
    ExitVerdict,
    PlateIssue,
    SessionStatus,
)
from sqlalchemy import select

from app.db import WorkerSessionLocal
from app.models import Detection

from .db_helpers import add_lanes, auth_headers, capture, data, tap
from .test_db_duplicate_plates import PLATE as SHARED
from .test_db_duplicate_plates import patch, two_inside
from .test_db_exit_answer import answer, ok, release
from .test_db_exit_decision import (
    CAR_IN,
    CAR_OUT,
    CAR_PLATE,
    MOTO_OUT,
    OTHER,
    OUTAGE,
    PLATE,
    alerts_of,
    at_exits,
    enter,
    leave,
    opened,
    session_row,
)

pytestmark = pytest.mark.db


async def held_and_another(held_sim: bool = True, other_sim: bool = True) -> tuple[int, int]:
    """GUEST-1 is held for its plate at the motorbike exit; GUEST-2 is still inside."""
    await add_lanes()
    held = await enter("GUEST-1", PLATE, sim=held_sim)
    other = await enter("GUEST-2", OTHER, sim=other_sim)
    await leave("GUEST-1", "59X188888")
    assert (await session_row(held)).exit_hold_reason is ExitHoldReason.PLATE_MISMATCH
    return held, other


async def left_as_an_outage(session_id: int, commands: list[tuple]) -> None:
    """GUEST-2 taps at the motorbike exit with no photo, and leaves as before."""
    await tap(MOTO_OUT, Direction.EXIT, "GUEST-2")
    row = await session_row(session_id)
    assert (row.status, row.exit_capture_missing) == (SessionStatus.CLOSED, True)
    assert at_exits(commands) == [opened(MOTO_OUT, session_id)]
    assert len(await alerts_of(OUTAGE)) == 1
    assert await alerts_of(AlertKind.CARD_WHILE_HELD) == []


@pytest.mark.parametrize("photo", ["none", "not analysed"])
async def test_db_a_second_card_does_not_open_for_a_held_vehicle(fresh_db, events, commands, photo):
    held, other = await held_and_another()
    before = (await session_row(other)).model_dump()
    if photo == "not analysed":
        await capture(MOTO_OUT, Direction.EXIT, None, issues=[PlateIssue.INFERENCE_FAILED])
    await tap(MOTO_OUT, Direction.EXIT, "GUEST-2")

    assert (await session_row(other)).model_dump() == before, "the refusal changes nothing on it"
    assert at_exits(commands) == []
    [refused] = data(events, "gate_reject")
    assert (refused["gate_id"], refused["reason"]) == (MOTO_OUT, "VEHICLE_HELD")
    [alert] = await alerts_of(AlertKind.CARD_WHILE_HELD)
    assert (alert.severity, alert.entity, alert.entity_id) == (
        AlertSeverity.WARNING, "card", "GUEST-2",
    )
    assert alert.message == (
        f"Card GUEST-2 (session {other}) was tapped at {MOTO_OUT} without a photo while session "
        f"{held} is held there. The barrier stays closed until a guard answers for session {held}."
    )
    assert await alerts_of(OUTAGE) == []
    if photo == "not analysed":
        async with WorkerSessionLocal() as db:
            query = select(Detection.session_id).where(
                Detection.gate_id == MOTO_OUT,
                Detection.plate_issues.contains([PlateIssue.INFERENCE_FAILED.value]),
            )
            assert (await db.execute(query)).scalars().all() == [None]


@pytest.mark.parametrize("verdict", [ExitVerdict.RIGHT_VEHICLE, ExitVerdict.WRONG_VEHICLE])
async def test_db_after_the_guards_answer_a_missing_photo_opens_again(
    fresh_db, events, commands, verdict
):
    held, other = await held_and_another()
    headers = await auth_headers()
    if verdict is ExitVerdict.RIGHT_VEHICLE:
        ok(await release(held, headers))
    else:
        ok(await answer(held, headers, verdict))
    commands.clear()
    await left_as_an_outage(other, commands)


async def test_db_a_vehicle_with_its_own_photo_leaves_past_a_held_one(fresh_db, events, commands):
    _held, other = await held_and_another()
    await leave("GUEST-2", OTHER)
    assert (await session_row(other)).status is SessionStatus.CLOSED
    assert at_exits(commands) == [opened(MOTO_OUT, other)]


async def test_db_a_hold_at_another_gate_refuses_nobody(fresh_db, events, commands):
    await add_lanes()
    held = await enter("GUEST-1", CAR_PLATE, gate=CAR_IN)
    other = await enter("GUEST-2", OTHER)
    await leave("GUEST-1", "51K99999", gate=CAR_OUT)
    assert (await session_row(held)).exit_hold_reason is ExitHoldReason.PLATE_MISMATCH
    await left_as_an_outage(other, commands)


@pytest.mark.parametrize(
    ("held_sim", "other_sim"),
    [(True, False), (False, True)],
    ids=["simulated hold, real tap", "real hold, simulated tap"],
)
async def test_db_a_hold_and_a_tap_of_different_worlds_do_not_meet(
    fresh_db, events, commands, held_sim, other_sim
):
    _held, other = await held_and_another(held_sim, other_sim)
    await left_as_an_outage(other, commands)


async def test_db_a_force_closed_hold_refuses_nobody(fresh_db, events, commands):
    held, other = await held_and_another()
    await patch(held, await auth_headers(), force_close=True)
    commands.clear()
    await left_as_an_outage(other, commands)


async def test_db_a_mark_from_before_the_hold_is_not_an_answer_to_it(fresh_db, events, commands):
    """Marked wrong while parked, then held at the exit: no guard has seen it there yet."""
    first, _second = await two_inside()
    third = await enter("GUEST-3", OTHER)
    headers = await auth_headers()
    ok(await answer(first, headers, ExitVerdict.WRONG_VEHICLE))
    await leave("GUEST-1", SHARED)
    row = await session_row(first)
    assert (row.exit_hold_reason, row.exit_verdict) == (
        ExitHoldReason.DUPLICATE_PLATE, ExitVerdict.WRONG_VEHICLE,
    )

    await tap(MOTO_OUT, Direction.EXIT, "GUEST-3")
    assert (await session_row(third)).status is SessionStatus.OPEN
    assert at_exits(commands) == []
    [refused] = data(events, "gate_reject")
    assert (refused["card_uid"], refused["reason"]) == ("GUEST-3", "VEHICLE_HELD")

    ok(await answer(first, headers, None))
    ok(await answer(first, headers, ExitVerdict.WRONG_VEHICLE))
    await tap(MOTO_OUT, Direction.EXIT, "GUEST-3")
    row = await session_row(third)
    assert (row.status, row.exit_capture_missing) == (SessionStatus.CLOSED, True)
    assert at_exits(commands) == [opened(MOTO_OUT, third)]
    assert len(await alerts_of(OUTAGE)) == 1
