"""The live availability snapshot.

Derived from slot_state and nothing else. In particular it is NOT incremented by
entry events or decremented by exit events: doc 01 section 4.5 is explicit that
deriving the counter from two places is how these systems drift out of sync by
lunchtime.
"""

import logging
from collections.abc import Iterable
from datetime import UTC, datetime

from sp_schemas import topics
from sp_schemas.api import AvailabilityClass, AvailabilityZone
from sp_schemas.enums import SlotState, VehicleClass
from sp_schemas.mqtt import BoardDisplay, BoardSlot, BoardZone
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..core import bus
from ..core.mqtt import mqtt
from ..models import Slot, SlotStateRow, Zone

log = logging.getLogger(__name__)


async def build_snapshot(session: AsyncSession) -> dict:
    """Recompute the whole snapshot. Sixty slots make this a trivial query; at a
    scale where it is not, it becomes a materialised view, not a running total.
    """
    rows = (
        await session.execute(
            select(Slot, SlotStateRow, Zone)
            .join(SlotStateRow, SlotStateRow.slot_id == Slot.id, isouter=True)
            .join(Zone, Zone.id == Slot.zone_id)
            .where(Slot.is_active.is_(True))
            .order_by(Slot.code)
        )
    ).all()
    return summarise(rows, datetime.now(UTC))


def _tally() -> dict[str, int]:
    return {"total": 0, "free": 0, "occupied": 0, "unknown": 0}


def summarise(rows: Iterable, now: datetime) -> dict:
    """The snapshot payload from (Slot, SlotStateRow | None, Zone) rows.

    Counts are kept three ways - the whole lot, each zone, each vehicle class
    (spec 2026-09-15 section 3.4) - under one rule: a slot that is UNKNOWN, or
    has no state row at all, is never counted as free (doc 06 section 8.2). The
    board would otherwise invite a driver into a space it cannot see.
    """
    lot = _tally()
    zones: dict[int, dict] = {}
    classes: dict[VehicleClass, dict[str, int]] = {}
    slots: list[BoardSlot] = []

    for slot, state_row, zone in rows:
        state = SlotState(state_row.state) if state_row else SlotState.UNKNOWN
        key = {SlotState.FREE: "free", SlotState.OCCUPIED: "occupied"}.get(state, "unknown")
        zone_tally = zones.setdefault(zone.id, {
            "id": zone.id,
            "name": zone.name,
            "label": zone.map_label,
            "accepts": VehicleClass(zone.accepts) if zone.accepts else None,
            **_tally(),
        })
        class_tally = classes.setdefault(VehicleClass(slot.accepts), _tally())
        for tally in (lot, zone_tally, class_tally):
            tally["total"] += 1
            tally[key] += 1
        slots.append(BoardSlot(code=slot.code, state=state))

    # updated_at is when the platform last CONFIRMED this picture, not when a
    # slot last changed. Nodes emit only on change plus a 60 s keep-alive
    # (doc 06 section 4.3), so a lot where nothing has happened for a minute is
    # working perfectly; stamping the snapshot with the last change would grey
    # the board out for most of a quiet afternoon. The snapshot is recomputed
    # on every ingest batch and scheduler tick, so "now" is an honest
    # confirmation time. Staleness means one thing only - this snapshot has
    # stopped being refreshed - and is recomputed on read in _is_stale.
    return {
        **lot,
        "zones": [AvailabilityZone(**z).model_dump(mode="json") for z in zones.values()],
        "classes": [
            AvailabilityClass(vehicle_class=vc, **classes[vc]).model_dump(mode="json")
            for vc in VehicleClass
            if vc in classes
        ],
        "slots": [s.model_dump(mode="json") for s in slots],
        "updated_at": now.isoformat(),
        "stale": False,
    }


def board_display(payload: dict) -> BoardDisplay:
    """The retained MQTT board topic, in its original shape.

    The snapshot's per-class totals and zone labels are API-only (spec
    2026-09-15 section 3.4). BoardDisplay forbids unknown fields, so they are
    projected away here instead of growing an MQTT payload.
    """
    zone_fields = set(BoardZone.model_fields)
    return BoardDisplay.model_validate({
        **{key: value for key, value in payload.items() if key in BoardDisplay.model_fields},
        "zones": [
            {k: v for k, v in zone.items() if k in zone_fields}
            for zone in payload.get("zones", [])
        ],
    })


async def refresh(session: AsyncSession, *, publish_board: bool = True) -> dict:
    """Recompute, cache in Redis, fan out to WebSocket clients and the board."""
    payload = await build_snapshot(session)
    await bus.set_snapshot(payload)
    await bus.publish(bus.CH_BOARD, payload)
    await bus.publish(bus.CH_ADMIN, {"type": "availability", "data": payload})

    if publish_board:
        display = board_display(payload)
        await mqtt.publish(
            topics.board_display(settings.board_id), display, qos=1, retain=True
        )
    return payload


async def current(session: AsyncSession) -> dict:
    """Read path for GET /api/public/availability.

    Serves the Redis snapshot when one exists, recomputing only on a cold cache,
    so a wall of board clients does not turn into a wall of SQL.
    """
    cached = await bus.get_snapshot()
    if cached is not None:
        cached["stale"] = _is_stale(cached.get("updated_at"))
        return cached
    return await refresh(session, publish_board=False)


def _is_stale(updated_at: str | None) -> bool:
    """Staleness is recomputed on every read, not frozen into the cache.

    A snapshot that was fresh when written becomes stale simply by sitting
    there, and the board must never present an old number as current.
    """
    if not updated_at:
        return True
    try:
        ts = datetime.fromisoformat(updated_at)
    except ValueError:
        return True
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=UTC)
    return (datetime.now(UTC) - ts).total_seconds() > settings.board_stale_after_s
