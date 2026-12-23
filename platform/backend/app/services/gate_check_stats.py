"""False alarms at the gates - plan 5a, spec 2026-12-23 section 7.5. How often each check held
or warned about a vehicle, and what people answered. `summarise` is pure; `load` reads the rows."""

from dataclasses import dataclass
from datetime import datetime
from statistics import median

from sp_schemas import (
    AppearanceVerdict,
    DetectionOrigin,
    Direction,
    DuplicateOutcome,
    ExitHoldReason,
    ExitVerdict,
    GateCheck,
    SessionStatus,
    VehicleClass,
)
from sp_schemas.recognition import GateCheckGroup, GateCheckRow, GateCheckStats
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Detection, DuplicatePlateCase, ParkingSession
from .recognition_rules import wilson

_CHECK_OF = {
    ExitHoldReason.PLATE_MISMATCH: GateCheck.PLATE_MISMATCH,
    ExitHoldReason.PLATE_UNREADABLE: GateCheck.PLATE_UNREADABLE,
    ExitHoldReason.APPEARANCE_MISMATCH: GateCheck.APPEARANCE,
    ExitHoldReason.DUPLICATE_PLATE: GateCheck.DUPLICATE_PLATE,
}
#: Camera traffic and uploads are never added together (spec 7.5).
_GROUPS = (DetectionOrigin.CAMERA, DetectionOrigin.UPLOAD)


@dataclass(frozen=True)
class HeldRow:
    """A vehicle held at the exit; with no `hold_reason`, one that was only warned about."""

    origin: DetectionOrigin
    vehicle_class: VehicleClass | None
    hold_reason: ExitHoldReason | None
    verdict: ExitVerdict | None
    held_s: float | None


@dataclass(frozen=True)
class CaseRow:
    """One duplicate plate case, with the class and origin of its later session."""

    origin: DetectionOrigin
    vehicle_class: VehicleClass | None
    outcome: DuplicateOutcome | None


def _row(
    check: GateCheck,
    vehicle_class: VehicleClass | None,
    rows: list[HeldRow],
    cases: list[CaseRow],
) -> GateCheckRow:
    held = [r for r in rows if r.hold_reason is not None]
    outcomes: dict[DuplicateOutcome, int] = {}
    if check is GateCheck.DUPLICATE_PLATE:
        # What was found is the case's outcome; a held session's own answer is not
        # counted a second time.
        warned = len(cases)
        for case in cases:
            if case.outcome is not None:
                outcomes[case.outcome] = outcomes.get(case.outcome, 0) + 1
        wrong = outcomes.get(DuplicateOutcome.COPIED_PLATE, 0)
        right = sum(outcomes.values()) - wrong
        unanswered = warned - right - wrong
    else:
        warned = len(rows) - len(held)
        right = sum(r.verdict is ExitVerdict.RIGHT_VEHICLE for r in rows)
        wrong = sum(r.verdict is ExitVerdict.WRONG_VEHICLE for r in rows)
        unanswered = len(rows) - right - wrong
    interval = wilson(right, right + wrong)
    lengths = [r.held_s for r in held if r.held_s is not None]
    return GateCheckRow(
        check=check,
        vehicle_class=vehicle_class,
        held=len(held),
        warned=warned,
        right=right,
        wrong=wrong,
        unanswered=unanswered,
        false_share=right / (right + wrong) if interval else None,
        ci_low=interval[0] if interval else None,
        ci_high=interval[1] if interval else None,
        median_hold_s=median(lengths) if lengths else None,
        outcomes=outcomes,
    )


def summarise(rows: list[HeldRow], cases: list[CaseRow]) -> GateCheckStats:
    """Both groups, each with one row per check and class that has data, in enum order."""
    groups = []
    for origin in _GROUPS:
        found = []
        for check in GateCheck:
            for vehicle_class in (*VehicleClass, None):
                mine = [
                    r
                    for r in rows
                    if (r.origin, r.vehicle_class) == (origin, vehicle_class)
                    # Only a warning has no hold reason, and only appearance warns.
                    and _CHECK_OF.get(r.hold_reason, GateCheck.APPEARANCE) is check
                ]
                my_cases = [
                    c
                    for c in cases
                    if check is GateCheck.DUPLICATE_PLATE
                    and (c.origin, c.vehicle_class) == (origin, vehicle_class)
                ]
                if mine or my_cases:
                    found.append(_row(check, vehicle_class, mine, my_cases))
        groups.append(GateCheckGroup(origin=origin, rows=found))
    return GateCheckStats(groups=groups)


def _origin(entry: Detection | None, sim: bool) -> DetectionOrigin | None:
    """The group a session belongs to; None for the simulators, for which nobody answers."""
    if entry is not None and entry.origin is DetectionOrigin.UPLOAD:
        return DetectionOrigin.UPLOAD
    return None if sim else DetectionOrigin.CAMERA


async def load(
    session: AsyncSession, date_from: datetime | None, date_to: datetime | None
) -> GateCheckStats:
    """The statistics of the sessions created in the window, in three queries."""
    window = []
    if date_from:
        window.append(ParkingSession.created_at >= date_from)
    if date_to:
        window.append(ParkingSession.created_at <= date_to)
    counted = and_(
        *window,
        or_(
            ParkingSession.exit_hold_reason.is_not(None),
            and_(
                ParkingSession.status == SessionStatus.CLOSED,
                ParkingSession.appearance_verdict.in_(
                    (AppearanceVerdict.UNCERTAIN, AppearanceVerdict.MISMATCH)
                ),
            ),
        ),
    )
    sessions = (await session.execute(select(ParkingSession).where(counted))).scalars().all()
    # A case is in the window, and in a group, when its later session is.
    cases = (
        await session.execute(
            select(DuplicatePlateCase.outcome, ParkingSession)
            .join(ParkingSession, ParkingSession.id == DuplicatePlateCase.later_session_id)
            .where(*window)
        )
    ).all()

    wanted = or_(
        Detection.session_id.in_(select(ParkingSession.id).where(counted)),
        Detection.session_id.in_(
            select(DuplicatePlateCase.later_session_id)
            .join(ParkingSession, ParkingSession.id == DuplicatePlateCase.later_session_id)
            .where(*window)
        ),
    )
    detections = await session.execute(select(Detection).where(wanted).order_by(Detection.ts))
    # Oldest first, so that the newest of each side stays.
    newest = {(d.session_id, d.direction): d for d in detections.scalars()}

    def origin_of(ps: ParkingSession) -> DetectionOrigin | None:
        return _origin(newest.get((ps.id, Direction.ENTRY.value)), ps.sim)

    def held_s(ps: ParkingSession) -> float | None:
        capture = newest.get((ps.id, Direction.EXIT.value))
        if ps.released_at is None or capture is None:
            return None
        return (ps.released_at - capture.ts).total_seconds()

    return summarise(
        [
            HeldRow(origin, ps.vehicle_class, ps.exit_hold_reason, ps.exit_verdict, held_s(ps))
            for ps in sessions
            if (origin := origin_of(ps)) is not None
        ],
        [
            CaseRow(origin, later.vehicle_class, outcome)
            for outcome, later in cases
            if (origin := origin_of(later)) is not None
        ],
    )
