"""Slots, their calibration, and their per-source history - FR-5.2, FR-7.5, FR-8.2."""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException, Query, Request, status
from sp_schemas.api import SlotCreate, SlotHistoryPoint, SlotOut, SlotPatch
from sp_schemas.enums import SlotState, Source, VehicleClass
from sqlalchemy import select

from ...models import LotFeature, Slot, SlotEvent, SlotStateRow, Zone
from ...services import availability, lot_plan
from ...services.config_push import publish_zone_config
from ..deps import CurrentUser, DbSession, RequireOperator, audit, require_node
from ..errors import UNPROCESSABLE

router = APIRouter(prefix="/api/v1/slots", tags=["slots"])


def new_slot_fields(body: SlotCreate, zone: Zone) -> dict:
    """The columns a slot added from the dashboard is created with: the
    request, plus its zone's vehicle class. A slot's class is always its
    zone's (spec 2026-10-01 section 6), so SlotCreate has none of its own.
    Before plan 2a every such slot took the model default, car, and the
    board's per-class counts put a new M1 bay among the cars (spec 2026-09-15
    sections 3.4 and 3.5)."""
    return {**body.model_dump(), "accepts": VehicleClass(zone.accepts)}


async def _refuse_a_taken_code(session: DbSession, code: str, slot_id: int | None = None) -> None:
    """409 when another slot already has this code (spec 2026-09-26 section 5.1)."""
    query = select(Slot.id).where(Slot.code == code)
    if slot_id is not None:
        query = query.where(Slot.id != slot_id)
    if (await session.execute(query)).first() is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Slot code '{code}' already exists")


async def _refuse_a_point_off_the_lot(session: DbSession, map_polygon) -> None:
    """422 naming the first corner outside the lot: outside the bounding box of
    the lot's features (spec 2026-10-01 section 7). The plan's own bounds grow
    to fit its slots, so a typo would otherwise shrink the whole drawing rather
    than be refused. With no features yet, only the model's shape check
    applies."""
    if not map_polygon:
        return
    features = (await session.execute(select(LotFeature))).scalars().all()
    box = lot_plan.feature_box(features)
    if box is None:
        return
    index = lot_plan.first_point_outside(map_polygon, box)
    if index is None:
        return
    x, z = map_polygon[index]
    min_x, min_z, max_x, max_z = box
    raise HTTPException(
        UNPROCESSABLE,
        f"Point {index + 1} ({x:.1f}, {z:.1f}) is outside the lot "
        f"(x {min_x:.1f} to {max_x:.1f}, z {min_z:.1f} to {max_z:.1f})",
    )


def _to_out(slot: Slot, state: SlotStateRow | None) -> SlotOut:
    out = SlotOut.model_validate(slot)
    if state is None:
        return out
    out.state = SlotState(state.state)
    out.fill_ratio = state.fill_ratio
    out.distance_mm = state.distance_mm
    out.source = Source(state.source) if state.source else None
    out.confidence = state.confidence
    out.updated_at = state.updated_at
    out.camera_state = SlotState(state.camera_state) if state.camera_state else None
    out.ultrasonic_state = (
        SlotState(state.ultrasonic_state) if state.ultrasonic_state else None
    )
    # The amber outline in the dashboard's "Both" mode. Two sources that both
    # say UNKNOWN are not disagreeing - they are both blind.
    out.disagree = bool(
        out.camera_state
        and out.ultrasonic_state
        and out.camera_state != out.ultrasonic_state
        and SlotState.UNKNOWN not in (out.camera_state, out.ultrasonic_state)
    )
    return out


@router.get("", response_model=list[SlotOut])
async def list_slots(
    session: DbSession,
    user: CurrentUser,
    zone_id: int | None = None,
) -> list[SlotOut]:
    stmt = (
        select(Slot, SlotStateRow)
        .join(SlotStateRow, SlotStateRow.slot_id == Slot.id, isouter=True)
        .order_by(Slot.code)
    )
    if zone_id is not None:
        stmt = stmt.where(Slot.zone_id == zone_id)
    rows = (await session.execute(stmt)).all()
    return [_to_out(slot, state) for slot, state in rows]


@router.post("", response_model=SlotOut, status_code=status.HTTP_201_CREATED)
async def create_slot(
    body: SlotCreate, session: DbSession, user: RequireOperator, request: Request
) -> SlotOut:
    """Adding slot 11 is this call plus a polygon - never a code change (NFR-10).

    The node, the zone, the code and the plan position are checked first, so
    each refusal names what is wrong (spec 2026-09-26 section 5.1); a change
    saved at the same moment is the error net's 409 (section 5.2). The node is
    locked before the zone - the one lock order (spec 2026-10-01 section 8) -
    and the zone is read FOR SHARE, so a class change either waits for this
    slot or this slot takes the new class.
    """
    await require_node(session, body.sonar_node_id)
    zone = (
        await session.execute(
            select(Zone)
            .where(Zone.id == body.zone_id)
            .with_for_update(read=True)
            .execution_options(populate_existing=True)
        )
    ).scalars().first()
    if zone is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Zone {body.zone_id} not found")
    await _refuse_a_taken_code(session, body.code)
    await _refuse_a_point_off_the_lot(session, body.map_polygon)
    slot = Slot(**new_slot_fields(body, zone))
    session.add(slot)
    await session.flush()

    session.add(SlotStateRow(slot_id=slot.id, state=SlotState.UNKNOWN))
    await audit(session, user, "slot.create", "slot", slot.id, body.model_dump(), request)
    await session.commit()
    await publish_zone_config(session, slot.zone_id)
    await availability.refresh(session)
    return _to_out(slot, await session.get(SlotStateRow, slot.id))


@router.patch("/{slot_id}", response_model=SlotOut)
async def patch_slot(
    slot_id: int,
    body: SlotPatch,
    session: DbSession,
    user: RequireOperator,
    request: Request,
) -> SlotOut:
    """Save calibration. Publishes the zone config so the node reloads polygons
    without restarting (FR-5.2)."""
    slot = await session.get(Slot, slot_id)
    if slot is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Slot not found")

    changes = body.model_dump(exclude_unset=True)
    if changes.get("code") is not None:
        await _refuse_a_taken_code(session, changes["code"], slot_id)
    # A slot may not be pointed at a retired sonar node, nor reactivated onto
    # one (spec 2026-10-01 section 2.1).
    node_id = changes["sonar_node_id"] if "sonar_node_id" in changes else slot.sonar_node_id
    reactivating = changes.get("is_active") is True and not slot.is_active
    if "sonar_node_id" in changes or reactivating:
        await require_node(session, node_id)
    if "map_polygon" in changes:
        await _refuse_a_point_off_the_lot(session, changes["map_polygon"])
    for key, value in changes.items():
        setattr(slot, key, value)
    await audit(session, user, "slot.patch", "slot", slot_id, changes, request)
    await session.commit()

    await publish_zone_config(session, slot.zone_id)
    if "primary_source" in changes or "is_active" in changes:
        # Which source is displayed just changed, so the shown state may differ
        # from a moment ago even though no sensor said anything new.
        await availability.refresh(session)
    return _to_out(slot, await session.get(SlotStateRow, slot_id))


@router.delete("/{slot_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_slot(
    slot_id: int, session: DbSession, user: RequireOperator, request: Request
) -> None:
    slot = await session.get(Slot, slot_id)
    if slot is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Slot not found")
    zone_id = slot.zone_id
    await audit(session, user, "slot.delete", "slot", slot_id, {"code": slot.code}, request)
    await session.delete(slot)
    await session.commit()
    await publish_zone_config(session, zone_id)
    await availability.refresh(session)


@router.get("/{slot_id}/history", response_model=list[SlotHistoryPoint])
async def slot_history(
    slot_id: int,
    session: DbSession,
    user: CurrentUser,
    from_: datetime | None = Query(default=None, alias="from"),
    to: datetime | None = None,
    source: Source | None = None,
    limit: int = Query(default=500, ge=1, le=5000),
) -> list[SlotHistoryPoint]:
    """Both sources, side by side, unmerged.

    This endpoint is what the comparison study reads. Filtering by source is
    offered but never applied by default: the whole value of slot_events is that
    both opinions are still there.
    """
    to = to or datetime.now(UTC)
    from_ = from_ or (to - timedelta(hours=24))

    stmt = (
        select(SlotEvent)
        .where(SlotEvent.slot_id == slot_id, SlotEvent.ts >= from_, SlotEvent.ts <= to)
        .order_by(SlotEvent.ts.desc())
        .limit(limit)
    )
    if source is not None:
        stmt = stmt.where(SlotEvent.source == source)

    rows = (await session.execute(stmt)).scalars().all()
    return [SlotHistoryPoint.model_validate(row) for row in rows]
