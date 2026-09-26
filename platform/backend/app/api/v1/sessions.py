"""Entry/exit history and the review queue - FR-4.7, FR-8.3, FR-8.8."""

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Query, Request, status
from sp_schemas.api import Page, SessionOut, SessionPatch
from sp_schemas.enums import CardKind, ColorName, SessionStatus, VehicleClass, VehicleType
from sp_schemas.plate import format_plate, normalise_plate
from sqlalchemy import Select, and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from ...models import Card, ParkingSession, Slot, Vehicle
from ...services import linker, session_engine
from ..deps import CurrentUser, DbSession, RequireOperator, audit

router = APIRouter(prefix="/api/v1/sessions", tags=["sessions"])


def _to_out(
    ps: ParkingSession,
    slot_code: str | None,
    card_kind: CardKind | None = None,
    registered_plate: str | None = None,
) -> SessionOut:
    out = SessionOut.model_validate(ps)
    out.slot_code = slot_code
    # The stored form is normalised; the display form is reconstructed, because
    # real plates print their separators inconsistently (doc 03 section 2).
    out.plate_in = format_plate(ps.plate_in)
    out.plate_out = format_plate(ps.plate_out)
    out.plate_in_original = format_plate(ps.plate_in_original)
    out.card_kind = card_kind
    out.registered_plate = format_plate(registered_plate)
    return out


def session_rows() -> Select:
    """Sessions with their slot code, card kind and a registered tag's plate.

    The tag's plate is read at request time, not stored on the session. A tag
    cannot be re-registered while its session is open (spec 2026-09-17 section
    3.3), so for an open session - the kind a reviewer acts on - it is the plate
    the exit was checked against.
    """
    slot = aliased(Slot)
    tag_vehicle = aliased(Vehicle)
    return (
        select(ParkingSession, slot.code, Card.kind, tag_vehicle.plate_norm)
        .join(slot, slot.id == ParkingSession.slot_id, isouter=True)
        .join(Card, Card.uid == ParkingSession.card_uid, isouter=True)
        .join(
            tag_vehicle,
            and_(tag_vehicle.id == Card.vehicle_id, Card.kind == CardKind.REGISTERED),
            isouter=True,
        )
    )


def row_out(row) -> SessionOut:
    ps, slot_code, card_kind, registered_plate = row
    return _to_out(ps, slot_code, card_kind, registered_plate)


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
    condition = ParkingSession.needs_review.is_(True) | ParkingSession.mismatch_flag.is_(True)
    total = (
        await session.execute(
            select(func.count()).select_from(ParkingSession).where(condition)
        )
    ).scalar_one()
    rows = (
        await session.execute(
            session_rows()
            .where(condition)
            .order_by(ParkingSession.created_at.asc())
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

    changes: dict[str, list] = {}

    if body.plate_in is not None:
        corrected = normalise_plate(body.plate_in)
        if ps.plate_in_original is None:
            ps.plate_in_original = ps.plate_in
        changes["plate_in"] = [ps.plate_in, corrected]
        ps.plate_in = corrected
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

    if body.force_close:
        if ps.status not in (SessionStatus.PENDING, SessionStatus.OPEN):
            raise HTTPException(
                status.HTTP_409_CONFLICT, f"Session is already {ps.status}"
            )
        changes["status"] = [str(ps.status), SessionStatus.FORCE_CLOSED.value]
        await linker.on_session_closed(session, ps)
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
    out = await session_out(session, session_id)
    if out is None:
        # There is no delete endpoint, so this cannot happen today (2b follow-up T4).
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")
    return out
