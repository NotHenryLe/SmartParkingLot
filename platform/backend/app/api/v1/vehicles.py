"""Vehicle registry - FR-8.4."""

from fastapi import APIRouter, HTTPException, Query, status
from sp_schemas.api import Page, SessionOut, VehicleOut
from sp_schemas.enums import CardKind
from sp_schemas.plate import format_plate, normalise_plate
from sqlalchemy import func, or_, select
from sqlalchemy.orm import aliased

from ...models import Card, ParkingSession, Slot, Vehicle
from ..deps import CurrentUser, DbSession
from .sessions import _to_out

router = APIRouter(prefix="/api/v1/vehicles", tags=["vehicles"])


async def _registered_tags(session: DbSession, vehicle_ids: list[int]) -> dict[int, str]:
    """vehicle id -> the UID of its registered tag (at most one, migration 0004)."""
    if not vehicle_ids:
        return {}
    rows = await session.execute(
        select(Card.vehicle_id, Card.uid).where(
            Card.kind == CardKind.REGISTERED, Card.vehicle_id.in_(vehicle_ids)
        )
    )
    return dict(rows.all())


@router.get("", response_model=Page[VehicleOut])
async def list_vehicles(
    session: DbSession,
    user: CurrentUser,
    q: str | None = Query(default=None, description="Plate search, any format"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=500),
) -> Page[VehicleOut]:
    filters = []
    if q:
        # Search the normalised form as well as the raw text, so both "51K-123.45"
        # and "51k12345" find the same car.
        needle = normalise_plate(q) or q.upper()
        filters.append(
            or_(
                Vehicle.plate_norm.ilike(f"%{needle}%"),
                Vehicle.plate_text.ilike(f"%{q}%"),
            )
        )

    total = (
        await session.execute(select(func.count()).select_from(Vehicle).where(*filters))
    ).scalar_one()
    rows = (
        await session.execute(
            select(Vehicle)
            .where(*filters)
            .order_by(Vehicle.last_seen.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()

    tags = await _registered_tags(session, [vehicle.id for vehicle in rows])
    items = []
    for vehicle in rows:
        out = VehicleOut.model_validate(vehicle)
        out.plate_text = format_plate(vehicle.plate_norm) or vehicle.plate_text
        out.registered_card_uid = tags.get(vehicle.id)
        items.append(out)
    return Page[VehicleOut](items=items, total=total, page=page, page_size=page_size)


@router.get("/{vehicle_id}", response_model=VehicleOut)
async def get_vehicle(vehicle_id: int, session: DbSession, user: CurrentUser) -> VehicleOut:
    vehicle = await session.get(Vehicle, vehicle_id)
    if vehicle is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vehicle not found")
    out = VehicleOut.model_validate(vehicle)
    out.plate_text = format_plate(vehicle.plate_norm) or vehicle.plate_text
    out.registered_card_uid = (await _registered_tags(session, [vehicle.id])).get(vehicle.id)
    return out


@router.get("/{vehicle_id}/sessions", response_model=Page[SessionOut])
async def vehicle_sessions(
    vehicle_id: int,
    session: DbSession,
    user: CurrentUser,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=500),
) -> Page[SessionOut]:
    slot = aliased(Slot)
    total = (
        await session.execute(
            select(func.count())
            .select_from(ParkingSession)
            .where(ParkingSession.vehicle_id == vehicle_id)
        )
    ).scalar_one()
    rows = (
        await session.execute(
            select(ParkingSession, slot.code)
            .join(slot, slot.id == ParkingSession.slot_id, isouter=True)
            .where(ParkingSession.vehicle_id == vehicle_id)
            .order_by(ParkingSession.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    return Page[SessionOut](
        items=[_to_out(ps, code) for ps, code in rows],
        total=total,
        page=page,
        page_size=page_size,
    )
