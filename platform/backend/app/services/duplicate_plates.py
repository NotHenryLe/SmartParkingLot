"""A plate that is already inside (plan 5a, spec 2026-12-23 section 5.5).

Two open sessions on one plate make a case. While a case blocks a session its exit is held, until
a person has looked at the vehicle. Every function that changes a case works in the caller's
transaction, on a session row the caller has locked or just created, and commits nothing.

Lock order (decision 3): the caller's own session row, then DUPLICATE_LOCK, then the case rows.
Nothing here locks another session's row, so two gates cannot wait for each other.
"""

from collections.abc import Iterable
from datetime import UTC, datetime

from sp_schemas.api import DuplicateOut, SessionOut
from sp_schemas.enums import (
    AlertKind,
    AlertSeverity,
    Direction,
    DuplicateOutcome,
    SessionStatus,
)
from sp_schemas.plate import format_plate, plates_match
from sp_schemas.recognition import RecognitionSettings
from sqlalchemy import ColumnElement, and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core import bus
from ..models import Alert, DuplicatePlateCase, ParkingSession
from ..models.base import LOT_TZ
from .alerts import raise_alert
from .recognition_rules import entry_facts
from .recognition_store import recognition_of
from .session_rules import case_blocks, expected_exit_plate

#: The key of the transaction advisory lock that every path opening, settling or reopening a case
#: takes. It is the only advisory lock in this database, so any fixed number will do.
DUPLICATE_LOCK = 5_005

_MESSAGE_MAX = Alert.__table__.c.message.type.length


async def _lock(session: AsyncSession) -> None:
    """Held until the caller commits. What the holder before us committed is seen only by a
    statement that starts after this one, so nothing read earlier is trusted."""
    await session.execute(select(func.pg_advisory_xact_lock(DUPLICATE_LOCK)))


async def _cases(session: AsyncSession, session_id: int) -> list[DuplicatePlateCase]:
    """Every case of this session, open or closed."""
    query = (
        select(DuplicatePlateCase)
        .where(
            or_(
                DuplicatePlateCase.earlier_session_id == session_id,
                DuplicatePlateCase.later_session_id == session_id,
            )
        )
        .order_by(DuplicatePlateCase.id)
        .execution_options(populate_existing=True)
    )
    return list((await session.execute(query)).scalars())


def _other(case: DuplicatePlateCase, session_id: int) -> int:
    if case.earlier_session_id == session_id:
        return case.later_session_id
    return case.earlier_session_id


def _mark(case: DuplicatePlateCase, session_id: int) -> str:
    """The name of this session's own checked mark in the case."""
    return "earlier_checked" if case.earlier_session_id == session_id else "later_checked"


def _blocks(case: DuplicatePlateCase, session_id: int) -> bool:
    """Whether the case holds this session at the exit."""
    checked = getattr(case, _mark(case, session_id))
    return case_blocks(checked, case.closed_at is not None, case.outcome)


def _close(
    case: DuplicatePlateCase, outcome: DuplicateOutcome | None, user_id: int | None
) -> None:
    case.outcome, case.closed_by, case.closed_at = outcome, user_id, datetime.now(UTC)


def _reopen(case: DuplicatePlateCase) -> None:
    case.outcome = case.closed_by = case.closed_at = None


def _entered(ps: ParkingSession) -> tuple[datetime, int]:
    return ps.entry_ts or ps.created_at, ps.id


def _expected(ps: ParkingSession, s: RecognitionSettings) -> str | None:
    """The plate a session is compared on: the one its exit must match (spec 5 section 5.4)."""
    return expected_exit_plate(entry_facts(ps, s))


def _inside_message(plate: str, sessions: Iterable[ParkingSession]) -> str:
    """The entry alert, naming the sessions in the order given; the list is cut where the alert's
    column ends."""
    head = f"Plate {format_plate(plate)} is already inside: "
    parts = [
        f"session {ps.id} entered at {ps.entry_gate}, {_entered(ps)[0].astimezone(LOT_TZ):%H:%M}"
        for ps in sessions
    ]
    message, shown = head + "; ".join(parts), len(parts)
    while len(message) > _MESSAGE_MAX:
        shown -= 1
        message = head + "; ".join([*parts[:shown], f"and {len(parts) - shown} more"])
    return message


async def check(
    session: AsyncSession, ps: ParkingSession, s: RecognitionSettings, user_id: int | None = None
) -> list[int]:
    """Compare this session's plate with the others inside, and bring its cases up to date: open
    ones whose plates no longer match close as misread, misread ones that match again reopen
    while the other vehicle is still inside, and every other open session on the plate gets a
    case.

    Returns the other sessions of the cases it opened or reopened, in entry order. For those it
    flags this session and raises one alert. The other sessions' flags are left alone, because
    their rows may not be locked here; a case itself holds both.
    """
    plate = _expected(ps, s)
    if plate is None:
        return []  # nothing to compare, which settles nothing either
    await _lock(session)
    cases = {_other(case, ps.id): case for case in await _cases(session, ps.id)}
    query = (
        select(ParkingSession)
        .where(
            ParkingSession.id != ps.id,
            or_(
                ParkingSession.id.in_(list(cases)),
                and_(ParkingSession.status == SessionStatus.OPEN, ParkingSession.sim.is_(ps.sim)),
            ),
        )
        .execution_options(populate_existing=True)
    )
    found: list[ParkingSession] = []
    for other in (await session.execute(query)).scalars():
        other_plate = _expected(other, s)
        if other_plate is None:
            continue
        same, case = plates_match(plate, other_plate), cases.get(other.id)
        if case is None:
            if same:
                earlier, later = sorted((ps, other), key=_entered)
                session.add(
                    DuplicatePlateCase(
                        earlier_session_id=earlier.id, later_session_id=later.id, plate=plate
                    )
                )
                found.append(other)
        elif case.closed_at is None:
            if not same:
                _close(case, DuplicateOutcome.MISREAD, user_id)
        elif (
            same
            and case.outcome is DuplicateOutcome.MISREAD
            and other.status is SessionStatus.OPEN
        ):
            _reopen(case)
            found.append(other)
    if not found:
        return []

    ps.needs_review = True
    # The alert is published at once, so the database takes the cases first.
    await session.flush()
    involved = sorted([ps, *found], key=_entered)
    await raise_alert(
        session,
        AlertKind.DUPLICATE_PLATE,
        AlertSeverity.WARNING,
        _inside_message(plate, involved),
        "session",
        str(involved[-1].id),
    )
    return [other.id for other in involved if other is not ps]


async def announce(
    ps: ParkingSession, s: RecognitionSettings, others: list[int], at: datetime
) -> None:
    """Tell the dashboard what `check` found, once the caller has committed it."""
    await bus.publish(
        bus.CH_ADMIN,
        {
            "type": "duplicate_plate",
            "data": {
                "session_id": ps.id,
                "other_session_ids": others,
                "plate": format_plate(_expected(ps, s)),
                "gate_id": ps.entry_gate,
                "ts": at.isoformat(),
            },
        },
    )


async def blocking(session: AsyncSession, session_id: int) -> list[int]:
    """The other sessions of the cases that hold this one at the exit."""
    return [
        _other(case, session_id)
        for case in await _cases(session, session_id)
        if _blocks(case, session_id)
    ]


def blocked_clause() -> ColumnElement[bool]:
    """case_blocks in SQL, for a query on ParkingSession: a case holds this open session."""
    case = DuplicatePlateCase
    unchecked = or_(
        and_(case.earlier_session_id == ParkingSession.id, case.earlier_checked.is_(False)),
        and_(case.later_session_id == ParkingSession.id, case.later_checked.is_(False)),
    )
    unsettled = or_(case.closed_at.is_(None), case.outcome == DuplicateOutcome.COPIED_PLATE)
    return and_(
        ParkingSession.status == SessionStatus.OPEN,
        exists().where(unchecked, unsettled),
    )


async def attach(session: AsyncSession, outs: list[SessionOut]) -> None:
    """Fill `duplicates` for a page of sessions with one query: every case of each, settled ones
    too, in the order the other vehicles entered."""
    if not outs:
        return
    page = {out.id: out for out in outs}
    earlier, later = DuplicatePlateCase.earlier_session_id, DuplicatePlateCase.later_session_id
    query = (
        # A case with both of its sessions on the page comes back twice, once for each.
        select(DuplicatePlateCase, ParkingSession, recognition_of(Direction.ENTRY))
        .join(
            ParkingSession,
            or_(
                and_(earlier.in_(list(page)), ParkingSession.id == later),
                and_(later.in_(list(page)), ParkingSession.id == earlier),
            ),
        )
        .order_by(
            func.coalesce(ParkingSession.entry_ts, ParkingSession.created_at), ParkingSession.id
        )
        .execution_options(populate_existing=True)
    )
    for case, other, recognition_id in (await session.execute(query)).all():
        this = page[_other(case, other.id)]
        # What was compared: a registered tag's plate stands in for one that was not read.
        by_tag = other.plate_in_readable is False and other.tag_plate
        this.duplicates.append(
            DuplicateOut(
                case_id=case.id,
                session_id=other.id,
                plate=format_plate(other.tag_plate if by_tag else other.plate_in),
                status=other.status,
                entry_gate=other.entry_gate,
                entry_ts=other.entry_ts,
                vehicle_type=other.vehicle_type,
                color_name=other.color_name,
                recognition_in_id=recognition_id,
                image_in_ref=other.image_in_ref,
                this_checked=getattr(case, _mark(case, this.id)),
                other_checked=getattr(case, _mark(case, other.id)),
                opened_at=case.opened_at,
                closed_at=case.closed_at,
                outcome=case.outcome,
                blocks=this.status is SessionStatus.OPEN and _blocks(case, this.id),
            )
        )


async def _open_cases(session: AsyncSession, session_id: int) -> list[DuplicatePlateCase]:
    """This session's open cases, under the lock, to be settled."""
    await _lock(session)
    return [case for case in await _cases(session, session_id) if case.closed_at is None]


async def in_question(session: AsyncSession, session_id: int) -> bool:
    """Whether the session is in a case that is open or that blocks it. Under the lock, so it
    stays true until the caller commits."""
    await _lock(session)
    return any(
        case.closed_at is None or _blocks(case, session_id)
        for case in await _cases(session, session_id)
    )


async def mark_right(session: AsyncSession, session_id: int, *, user_id: int | None) -> bool:
    """This is the right vehicle. A case closes once both of its vehicles are checked, with no
    outcome when no person decided (decision 5). Returns whether there was anything to check: an
    open case in which this vehicle was unchecked."""
    unchecked = False
    for case in await _open_cases(session, session_id):
        unchecked |= not getattr(case, _mark(case, session_id))
        setattr(case, _mark(case, session_id), True)
        if case.earlier_checked and case.later_checked:
            outcome = DuplicateOutcome.BOTH_RIGHT if user_id is not None else None
            _close(case, outcome, user_id)
    return unchecked


async def mark_wrong(session: AsyncSession, session_id: int, *, user_id: int) -> None:
    """This is the wrong vehicle. It stays held, also by the closed case (decision 4), and the
    other one's driver is the honest one."""
    for case in await _open_cases(session, session_id):
        setattr(case, _mark(case, session_id), False)
        setattr(case, _mark(case, _other(case, session_id)), True)
        _close(case, DuplicateOutcome.COPIED_PLATE, user_id)


async def undo_wrong(session: AsyncSession, session_id: int) -> None:
    """Take back mark_wrong: its cases reopen. A vehicle still inside is to be checked again; one
    that has left cannot be."""
    await _lock(session)
    cases = {
        _other(case, session_id): case
        for case in await _cases(session, session_id)
        if case.outcome is DuplicateOutcome.COPIED_PLATE
        and not getattr(case, _mark(case, session_id))
    }
    query = select(ParkingSession.id).where(
        ParkingSession.id.in_(list(cases)), ParkingSession.status == SessionStatus.OPEN
    )
    inside = set((await session.execute(query)).scalars())
    for other, case in cases.items():
        _reopen(case)
        if other in inside:
            setattr(case, _mark(case, other), False)


async def on_force_closed(session: AsyncSession, session_id: int, *, user_id: int | None) -> None:
    """The session is being force-closed, so its vehicle is not inside. A case in which that
    vehicle was checked stays: it was the right one, and the other is still to be looked at
    (decision 7). No outcome when no person decided.

    The lock is taken even when there is no case yet: an entry that is checking right now either
    has committed its case by the time this reads, or finds the session closed."""
    for case in await _open_cases(session, session_id):
        if not getattr(case, _mark(case, session_id)):
            outcome = DuplicateOutcome.STALE_SESSION if user_id is not None else None
            _close(case, outcome, user_id)
