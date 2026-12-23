"""Entry/exit history and the review queue - FR-4.7, FR-8.3, FR-8.8."""

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Query, Request, status
from sp_schemas.api import Page, SessionOut, SessionPatch
from sp_schemas.enums import (
    ColorName,
    Direction,
    PlateSource,
    SessionStatus,
    VehicleClass,
    VehicleType,
)
from sp_schemas.plate import format_plate, normalise_plate
from sp_schemas.recognition import ReleaseIn
from sqlalchemy import Select, and_, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from ...models import Detection, ParkingSession, Slot, User
from ...services import duplicate_plates, linker, recognition_settings, session_engine
from ...services.session_rules import tag_mismatch_at_entry, typed_plate_readable
from ..deps import CurrentUser, DbSession, RequireOperator, audit

router = APIRouter(prefix="/api/v1/sessions", tags=["sessions"])


def _to_out(
    ps: ParkingSession,
    slot_code: str | None,
    released_by: str | None = None,
    recognition_in_id: int | None = None,
    recognition_out_id: int | None = None,
    held_at: datetime | None = None,
) -> SessionOut:
    # released_by is a user id on the row and a username in the contract, so the row's
    # attributes are read by name, not validated whole.
    fields = {name: getattr(ps, name, None) for name in SessionOut.model_fields}
    fields["released_by"] = "simulator" if ps.released_by_sim else released_by
    fields["held"] = session_engine.is_held(ps)
    fields["recognition_in_id"] = recognition_in_id
    fields["recognition_out_id"] = recognition_out_id
    fields["held_at"] = held_at if fields["held"] else None
    fields["slot_code"] = slot_code
    out = SessionOut.model_validate(fields)
    # The stored form is normalised; the display form is reconstructed, because
    # real plates print their separators inconsistently (doc 03 section 2).
    out.plate_in = format_plate(ps.plate_in)
    out.plate_out = format_plate(ps.plate_out)
    out.plate_in_original = format_plate(ps.plate_in_original)
    out.tag_plate = format_plate(ps.tag_plate)
    return out


def _held():
    return and_(
        ParkingSession.status == SessionStatus.OPEN, ParkingSession.exit_hold_reason.is_not(None)
    )


def _recognition_of(direction: Direction):
    """The recognition id of the session's newest detection on one side, if it came from one."""
    return (
        select(Detection.recognition_id)
        .where(
            Detection.session_id == ParkingSession.id,
            Detection.direction == direction.value,
            Detection.recognition_id.is_not(None),
        )
        .order_by(Detection.ts.desc())
        .limit(1)
        .scalar_subquery()
    )


def _held_at():
    """When the session's newest exit capture arrived: the moment a held vehicle was stopped.

    _to_out keeps it only for a held session, so a released one shows none.
    """
    return (
        select(Detection.ts)
        .where(
            Detection.session_id == ParkingSession.id,
            Detection.direction == Direction.EXIT.value,
        )
        .order_by(Detection.ts.desc())
        .limit(1)
        .scalar_subquery()
    )


def session_rows() -> Select:
    """Sessions with their slot code, the releasing user's name, and their recognitions.

    A session's card kind and its tag's plate are its own columns, written when
    the card is read at entry (spec 2026-10-01 section 5.1), so an old session
    shows what its exit was checked against, not the tag's registration now.
    """
    slot = aliased(Slot)
    return (
        select(
            ParkingSession,
            slot.code,
            User.username,
            _recognition_of(Direction.ENTRY),
            _recognition_of(Direction.EXIT),
            _held_at(),
        )
        .join(slot, slot.id == ParkingSession.slot_id, isouter=True)
        .join(User, User.id == ParkingSession.released_by, isouter=True)
    )


def row_out(row) -> SessionOut:
    return _to_out(*row)


async def session_out(session: AsyncSession, session_id: int) -> SessionOut | None:
    row = (await session.execute(session_rows().where(ParkingSession.id == session_id))).first()
    return row_out(row) if row is not None else None


@router.get("", response_model=Page[SessionOut])
async def list_sessions(
    session: DbSession,
    user: CurrentUser,
    from_: datetime | None = Query(default=None, alias="from"),
    to: datetime | None = None,
    status_filter: SessionStatus | None = Query(default=None, alias="status"),
    vehicle_class: VehicleClass | None = None,
    plate: str | None = Query(default=None, description="Substring match on the normalised plate"),
    card: str | None = None,
    type_: VehicleType | None = Query(default=None, alias="type"),
    color: ColorName | None = None,
    flag: str | None = Query(default=None, description="needs_review | mismatch | sim"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=500),
) -> Page[SessionOut]:
    filters = []
    if from_:
        filters.append(ParkingSession.created_at >= from_)
    if to:
        filters.append(ParkingSession.created_at <= to)
    if status_filter:
        filters.append(ParkingSession.status == status_filter)
    if vehicle_class:
        filters.append(ParkingSession.vehicle_class == vehicle_class)
    if plate:
        needle = normalise_plate(plate) or plate.upper()
        filters.append(ParkingSession.plate_in.ilike(f"%{needle}%"))
    if card:
        filters.append(ParkingSession.card_uid == card)
    if type_:
        filters.append(ParkingSession.vehicle_type == type_)
    if color:
        filters.append(ParkingSession.color_name == color)
    if flag == "needs_review":
        filters.append(ParkingSession.needs_review.is_(True))
    elif flag == "mismatch":
        filters.append(ParkingSession.mismatch_flag.is_(True))
    elif flag == "sim":
        filters.append(ParkingSession.sim.is_(True))

    stmt = session_rows()
    if filters:
        stmt = stmt.where(*filters)

    total = (
        await session.execute(
            select(func.count()).select_from(ParkingSession).where(*filters)
            if filters
            else select(func.count()).select_from(ParkingSession)
        )
    ).scalar_one()

    rows = (
        await session.execute(
            stmt.order_by(ParkingSession.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()

    return Page[SessionOut](
        items=[row_out(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/review", response_model=Page[SessionOut])
async def review_queue(
    session: DbSession,
    user: CurrentUser,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=500),
) -> Page[SessionOut]:
    """FR-8.8: only sessions a human still has to look at."""
    condition = (
        ParkingSession.needs_review.is_(True)
        | ParkingSession.mismatch_flag.is_(True)
        | _held()
    )
    total = (
        await session.execute(
            select(func.count()).select_from(ParkingSession).where(condition)
        )
    ).scalar_one()
    rows = (
        await session.execute(
            session_rows()
            .where(condition)
            .order_by(
                _held().desc(),
                case((_held(), _held_at()), else_=None).asc().nulls_last(),
                ParkingSession.created_at.asc(),
            )
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    return Page[SessionOut](
        items=[row_out(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/held", response_model=list[SessionOut])
async def held_sessions(session: DbSession, user: CurrentUser) -> list[SessionOut]:
    """Vehicles waiting at an exit barrier for a release, oldest first (spec 6.6)."""
    rows = (
        await session.execute(
            session_rows()
            .where(_held())
            .order_by(_held_at().asc().nulls_last(), ParkingSession.id.asc())
        )
    ).all()
    return [row_out(row) for row in rows]


@router.get("/{session_id}", response_model=SessionOut)
async def get_session_detail(session_id: int, session: DbSession, user: CurrentUser) -> SessionOut:
    out = await session_out(session, session_id)
    if out is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")
    return out


@router.patch("/{session_id}", response_model=SessionOut)
async def patch_session(
    session_id: int,
    body: SessionPatch,
    session: DbSession,
    user: RequireOperator,
    request: Request,
) -> SessionOut:
    """Correct a plate, resolve a review, or force-close (FR-3.9, FR-8.8).

    A plate correction keeps the model's original answer in plate_in_original,
    so "how often was the OCR wrong" stays answerable after the humans have
    tidied up (doc 06 section 7.3).
    """
    # Locked before anything changes (spec 2026-09-26 section 4.1), so a
    # force-close and an exit cannot both close the session: whichever comes
    # second finds it closed, and here answers 409.
    ps = (
        await session.execute(
            select(ParkingSession)
            .where(ParkingSession.id == session_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalars().first()
    if ps is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")

    held = session_engine.is_held(ps)
    if (
        held
        and not body.force_close
        and (body.needs_review is False or body.mismatch_flag is False)
    ):
        # Only a release or a force-close leaves the held state (spec 6.6).
        raise HTTPException(status.HTTP_409_CONFLICT, "Release the vehicle first")

    changes: dict[str, list] = {}

    if body.plate_in is not None:
        corrected = normalise_plate(body.plate_in)
        if ps.plate_in_original is None:
            ps.plate_in_original = ps.plate_in
        changes["plate_in"] = [ps.plate_in, corrected]
        ps.plate_in = corrected
        # A plate typed by staff is the staff's and counts as read (R5, plan 4e decision 3),
        # held or not. On a held session it moves nothing else: no decision is re-run and
        # nothing opens, since only a release opens a held barrier (spec 6.6, decision 4).
        before = [ps.plate_in_source, ps.plate_in_readable]
        if typed_plate_readable(corrected):
            ps.plate_in_source, ps.plate_in_readable = PlateSource.MANUAL, True
        else:
            ps.plate_in_readable = False
        after = [ps.plate_in_source, ps.plate_in_readable]
        if after != before:
            changes["plate_in_source"] = [
                str(before[0]) if before[0] else None,
                str(after[0]) if after[0] else None,
            ]
            changes["plate_in_readable"] = [before[1], after[1]]
        # The tag check follows the corrected plate (spec 2026-10-01 section
        # 5.2): a corrected OCR misread stops claiming the tag was on another
        # vehicle. mismatch_flag, the review flag, is the operator's to clear.
        flagged = tag_mismatch_at_entry(ps.card_kind, ps.tag_plate, corrected)
        if flagged != ps.tag_mismatch:
            changes["tag_mismatch"] = [ps.tag_mismatch, flagged]
            ps.tag_mismatch = flagged
    if body.plate_out is not None:
        corrected = normalise_plate(body.plate_out)
        changes["plate_out"] = [ps.plate_out, corrected]
        ps.plate_out = corrected
    if body.vehicle_type is not None:
        changes["vehicle_type"] = [str(ps.vehicle_type), body.vehicle_type.value]
        ps.vehicle_type = body.vehicle_type
    if body.color_name is not None:
        changes["color_name"] = [str(ps.color_name), body.color_name.value]
        ps.color_name = body.color_name
    if body.needs_review is not None:
        changes["needs_review"] = [ps.needs_review, body.needs_review]
        ps.needs_review = body.needs_review
    if body.mismatch_flag is not None:
        changes["mismatch_flag"] = [ps.mismatch_flag, body.mismatch_flag]
        ps.mismatch_flag = body.mismatch_flag

    # A typed plate is compared with the others inside, also when its text is unchanged:
    # confirming one the model could not read makes it known (spec 2026-12-23 section 14).
    # After the flags above, so that a new case keeps the session in the review queue.
    others: list[int] = []
    if body.plate_in is not None and ps.status is SessionStatus.OPEN and not body.force_close:
        s = await recognition_settings.load(session)
        others = await duplicate_plates.check(session, ps, s, user.id)

    if body.force_close:
        if ps.status not in (SessionStatus.PENDING, SessionStatus.OPEN):
            raise HTTPException(
                status.HTTP_409_CONFLICT, f"Session is already {ps.status}"
            )
        changes["status"] = [str(ps.status), SessionStatus.FORCE_CLOSED.value]
        await linker.on_session_closed(session, ps)
        await duplicate_plates.on_force_closed(session, ps.id, user_id=user.id)
        await session_engine.finalise(
            session, ps, datetime.now(UTC), SessionStatus.FORCE_CLOSED
        )

    await audit(
        session,
        user,
        "session.patch",
        "session",
        session_id,
        {"changes": changes, "note": body.note},
        request,
    )
    await session.commit()
    if others:
        await duplicate_plates.announce(ps, s, others, datetime.now(UTC))
    out = await session_out(session, session_id)
    if out is None:
        # There is no delete endpoint, so this cannot happen today (2b follow-up T4).
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")
    return out


@router.post("/{session_id}/release", response_model=SessionOut)
async def release_session(
    session_id: int,
    body: ReleaseIn,
    session: DbSession,
    user: RequireOperator,
    request: Request,
) -> SessionOut:
    """Open a held exit barrier and close the session (spec 6.6, R4). The operator may type the
    plate the vehicle is leaving with."""
    ps = (
        await session.execute(
            select(ParkingSession)
            .where(ParkingSession.id == session_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalars().first()
    if ps is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")
    if not session_engine.is_held(ps):
        raise HTTPException(status.HTTP_409_CONFLICT, "Session is not held")
    # Added first so it commits with the release, not after the barrier opens.
    await audit(
        session,
        user,
        "session.release",
        "session",
        session_id,
        {"note": body.note, "plate_out": body.plate_out},
        request,
    )
    await session_engine.release(
        session,
        ps,
        user=user,
        by_sim=False,
        note=body.note,
        plate_out=body.plate_out,
        at=datetime.now(UTC),
    )
    out = await session_out(session, session_id)
    if out is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")
    return out
