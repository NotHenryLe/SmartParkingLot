"""Writing slot observations, and collapsing two sources into one shown state.

AD-3 in one file:

  * slot_events gets a row from EVERY source. Nothing here ever updates or
    deletes a slot_events row, so the camera and the ultrasonic node can never
    overwrite each other and requirement #5 stays a plain SQL query.
  * slot_state is the only place the sources collapse, and it collapses them
    according to slots.primary_source - with the fallback that doc 01 section 7
    requires when the primary source's node is down.
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sp_schemas.enums import PrimarySource, SlotState, Source
from sp_schemas.mqtt import SlotStateMsg
from sp_schemas import topics
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..core import bus
from ..core.mqtt import mqtt
from ..models import Slot, SlotEvent, SlotStateRow

log = logging.getLogger(__name__)


@dataclass
class Transition:
    slot: Slot
    old_state: SlotState
    new_state: SlotState
    at: datetime

    @property
    def changed(self) -> bool:
        return self.old_state != self.new_state

    @property
    def became_occupied(self) -> bool:
        return self.new_state is SlotState.OCCUPIED and self.old_state is not SlotState.OCCUPIED

    @property
    def became_free(self) -> bool:
        return self.new_state is SlotState.FREE and self.old_state is not SlotState.FREE


def _aware(ts: datetime | None) -> datetime | None:
    if ts is None:
        return None
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def _is_fresh(ts: datetime | None, now: datetime) -> bool:
    """Has this source said anything about the slot recently enough to be believed?

    Measured against source_silence_after_s, NOT node_offline_after_s. Nodes emit
    only on state change plus a 60 s keep-alive (doc 06 section 4.3), so an
    unchanged slot is legitimately silent for a full minute; timing a source out
    after 30 s makes every quiet camera look dead, hands the display to the other
    source, and manufactures a state transition nothing physical caused.

    Node death is detected by heartbeat and LWT in services/health.py, which
    writes UNKNOWN into the per-source columns directly. That is the mechanism
    FR-5.7's "within 30 s" refers to; this threshold is only the backstop for a
    node that is still heartbeating while its pipeline has stalled.
    """
    ts = _aware(ts)
    if ts is None:
        return False
    return (now - ts).total_seconds() <= settings.source_silence_after_s


def recompute_canonical(slot: Slot, row: SlotStateRow, now: datetime) -> None:
    """Decide the one state the dashboard and the board show.

    Order: the slot's primary source if its reading is fresh; otherwise the other
    source if *its* reading is fresh; otherwise UNKNOWN. row.source records which
    source actually produced the displayed value, so a fallback is visible in the
    UI rather than being a silent substitution.
    """
    primary_is_camera = PrimarySource(slot.primary_source) is PrimarySource.CAMERA
    ordered = (
        [(Source.CAMERA, row.camera_state, row.camera_updated_at),
         (Source.ULTRASONIC, row.ultrasonic_state, row.ultrasonic_updated_at)]
        if primary_is_camera
        else [(Source.ULTRASONIC, row.ultrasonic_state, row.ultrasonic_updated_at),
              (Source.CAMERA, row.camera_state, row.camera_updated_at)]
    )

    for source, state, updated in ordered:
        if state is None or SlotState(state) is SlotState.UNKNOWN:
            continue
        if not _is_fresh(updated, now):
            continue
        row.state = SlotState(state)
        row.source = source
        row.fill_ratio = row.camera_fill_ratio if source is Source.CAMERA else None
        row.distance_mm = row.ultrasonic_distance_mm if source is Source.ULTRASONIC else None
        row.updated_at = _aware(updated) or now
        return

    # Nothing fresh and usable. Say so rather than holding the last value:
    # doc 06 rule 3, and the difference between a board that degrades and a
    # board that lies.
    row.state = SlotState.UNKNOWN
    row.source = None
    row.fill_ratio = None
    row.distance_mm = None
    row.updated_at = now


async def record_event(
    session: AsyncSession,
    *,
    slot_id: int,
    ts: datetime,
    source: Source,
    state: SlotState,
    event_id,
    fill_ratio: float | None = None,
    distance_mm: int | None = None,
    confidence: float | None = None,
    node_id: str | None = None,
    sim: bool = False,
    note: str | None = None,
) -> None:
    """Append to the hypertable. Insert-only, ON CONFLICT DO NOTHING.

    The conflict clause is the database-level half of the idempotency rule: a
    QoS 1 redelivery lands on the same (ts, slot_id, source, event_id) key and is
    silently discarded instead of double-counting in the evaluation.
    """
    await session.execute(
        pg_insert(SlotEvent.__table__)
        .values(
            ts=ts,
            slot_id=slot_id,
            source=source.value,
            event_id=event_id,
            state=state.value,
            fill_ratio=fill_ratio,
            distance_mm=distance_mm,
            confidence=confidence,
            node_id=node_id,
            sim=sim,
            note=note,
        )
        .on_conflict_do_nothing(index_elements=["ts", "slot_id", "source", "event_id"])
    )


async def apply_observation(
    session: AsyncSession,
    slot: Slot,
    *,
    source: Source,
    state: SlotState,
    ts: datetime,
    event_id,
    fill_ratio: float | None = None,
    distance_mm: int | None = None,
    confidence: float | None = None,
    node_id: str | None = None,
    sim: bool = False,
    note: str | None = None,
) -> Transition:
    """Record one source's opinion about one slot, then recompute what is shown."""
    await record_event(
        session,
        slot_id=slot.id,
        ts=ts,
        source=source,
        state=state,
        event_id=event_id,
        fill_ratio=fill_ratio,
        distance_mm=distance_mm,
        confidence=confidence,
        node_id=node_id,
        sim=sim,
        note=note,
    )

    row = await session.get(SlotStateRow, slot.id)
    if row is None:
        row = SlotStateRow(slot_id=slot.id, state=SlotState.UNKNOWN, updated_at=ts)
        session.add(row)
        await session.flush()

    old_state = SlotState(row.state)

    if source is Source.CAMERA:
        row.camera_state = state
        row.camera_updated_at = ts
        row.camera_fill_ratio = fill_ratio
    elif source is Source.ULTRASONIC:
        row.ultrasonic_state = state
        row.ultrasonic_updated_at = ts
        row.ultrasonic_distance_mm = distance_mm
    else:
        # manual and ground_truth are recorded in slot_events for the evaluation
        # but never drive the display: an operator's annotation is evidence about
        # the sensors, not a replacement for them.
        return Transition(slot, old_state, old_state, ts)

    row.confidence = confidence
    recompute_canonical(slot, row, datetime.now(timezone.utc))
    return Transition(slot, old_state, SlotState(row.state), ts)


async def mark_source_unknown(
    session: AsyncSession, slot: Slot, source: Source, at: datetime
) -> Transition:
    """A node feeding this source went offline (FR-5.7, FR-6.5)."""
    row = await session.get(SlotStateRow, slot.id)
    if row is None:
        row = SlotStateRow(slot_id=slot.id, state=SlotState.UNKNOWN, updated_at=at)
        session.add(row)
        await session.flush()

    old_state = SlotState(row.state)
    if source is Source.CAMERA:
        row.camera_state = SlotState.UNKNOWN
        row.camera_updated_at = at
        row.camera_fill_ratio = None
    else:
        row.ultrasonic_state = SlotState.UNKNOWN
        row.ultrasonic_updated_at = at
        row.ultrasonic_distance_mm = None

    recompute_canonical(slot, row, at)
    return Transition(slot, old_state, SlotState(row.state), at)


async def publish_state(slot: Slot, row: SlotStateRow) -> None:
    """Retained publish, so a board or node that connects later immediately
    learns the current state without waiting for the next change."""
    msg = SlotStateMsg(
        slot_id=slot.code,
        zone_id=slot.zone_id,
        state=SlotState(row.state),
        source=Source(row.source) if row.source else Source.MANUAL,
        fill_ratio=row.fill_ratio,
        distance_mm=row.distance_mm,
        confidence=row.confidence,
        updated_at=_aware(row.updated_at) or datetime.now(timezone.utc),
    )
    await mqtt.publish(topics.slot_state(slot.code), msg, qos=1, retain=True)
    await bus.publish(
        bus.CH_ADMIN,
        {
            "type": "slot_state",
            "data": {
                "slot_id": slot.id,
                "code": slot.code,
                "zone_id": slot.zone_id,
                "state": str(row.state),
                "source": str(row.source) if row.source else None,
                "fill_ratio": row.fill_ratio,
                "distance_mm": row.distance_mm,
                "camera_state": str(row.camera_state) if row.camera_state else None,
                "ultrasonic_state": str(row.ultrasonic_state) if row.ultrasonic_state else None,
                "updated_at": (_aware(row.updated_at) or datetime.now(timezone.utc)).isoformat(),
            },
        },
    )
