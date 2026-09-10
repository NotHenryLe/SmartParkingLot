"""The live availability snapshot.

Derived from slot_state and nothing else. In particular it is NOT incremented by
entry events or decremented by exit events: doc 01 section 4.5 is explicit that
deriving the counter from two places is how these systems drift out of sync by
lunchtime.
"""

import logging
from datetime import datetime, timezone

from sp_schemas.enums import SlotState
from sp_schemas.mqtt import BoardDisplay, BoardSlot, BoardZone
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sp_schemas import topics

from ..config import settings
from ..core import bus
from ..core.mqtt import mqtt
from ..models import Slot, SlotStateRow, Zone

log = logging.getLogger(__name__)


async def build_snapshot(session: AsyncSession) -> dict:
    """Recompute the whole snapshot. Ten slots make this a trivial query; at a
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

    zones: dict[int, dict] = {}
    slots: list[BoardSlot] = []
    total = free = occupied = unknown = 0

    for slot, state_row, zone in rows:
        state = SlotState(state_row.state) if state_row else SlotState.UNKNOWN

        bucket = zones.setdefault(
            zone.id,
            {"id": zone.id, "name": zone.name, "total": 0, "free": 0, "occupied": 0, "unknown": 0},
        )
        bucket["total"] += 1
        total += 1
        if state is SlotState.FREE:
            bucket["free"] += 1
            free += 1
        elif state is SlotState.OCCUPIED:
            bucket["occupied"] += 1
            occupied += 1
        else:
            # An UNKNOWN slot is never counted as free (doc 06 section 8.2). The
            # board would otherwise invite a driver into a space it cannot see.
            bucket["unknown"] += 1
            unknown += 1
        slots.append(BoardSlot(code=slot.code, state=state))

    now = datetime.now(timezone.utc)

    # updated_at is when the platform last CONFIRMED this picture, not when a
    # slot last changed. Nodes emit only on change plus a 60 s keep-alive
    # (doc 06 section 4.3), so a lot where nothing has happened for a minute is
    # working perfectly; stamping the snapshot with the last change would grey
    # the board out for most of a quiet afternoon and teach the operator to
    # ignore the one signal that is supposed to mean something.
    #
    # The snapshot is recomputed on every ingest batch and on every scheduler
    # tick, so "now" is an honest confirmation time. A slot the platform cannot
    # see is already reported as UNKNOWN, which is a separate and louder signal.
    updated_at = now

    # Staleness now means one thing only: this snapshot itself has stopped being
    # refreshed, i.e. the backend or its scheduler has stopped. Recomputed on
    # read in _is_stale, because a snapshot that was fresh when written becomes
    # stale simply by sitting in Redis.
    stale = False

    payload = {
        "total": total,
        "free": free,
        "occupied": occupied,
        "unknown": unknown,
        "zones": [BoardZone(**z).model_dump() for z in zones.values()],
        "slots": [s.model_dump() for s in slots],
        "updated_at": updated_at.isoformat(),
        "stale": stale,
    }
    return payload


async def refresh(session: AsyncSession, *, publish_board: bool = True) -> dict:
    """Recompute, cache in Redis, fan out to WebSocket clients and the board."""
    payload = await build_snapshot(session)
    await bus.set_snapshot(payload)
    await bus.publish(bus.CH_BOARD, payload)
    await bus.publish(bus.CH_ADMIN, {"type": "availability", "data": payload})

    if publish_board:
        display = BoardDisplay.model_validate(payload)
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
        ts = ts.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - ts).total_seconds() > settings.board_stale_after_s
