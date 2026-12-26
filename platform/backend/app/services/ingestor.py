"""MQTT to database - doc 06 section 6.

Subscribe to every edge topic, validate against sp_schemas, deduplicate on
event_id, write, then fan out over Redis. A payload that does not validate is
logged and dropped: nothing unvalidated reaches the database, because the
evaluation dataset is only worth what its worst row is worth.
"""

import logging
from datetime import UTC, datetime

from pydantic import ValidationError
from sp_schemas import topics
from sp_schemas.enums import BarrierState, Direction, Source
from sp_schemas.mqtt import (
    CardEvent,
    GateEvent,
    GateStatus,
    NodeHealth,
    SensorReadings,
    ZoneSlots,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..core import bus
from ..core.mqtt import TryAgainLater
from ..db import WorkerSessionLocal, is_away
from ..models import GateStatusRow, Node, SensorReadingRow, Slot, SlotStateRow
from . import availability, gate_taps, health, linker, session_engine, slot_state
from .session_rules import sends_images

log = logging.getLogger(__name__)


def _utc(ts: datetime | None) -> datetime:
    if ts is None:
        return datetime.now(UTC)
    return ts if ts.tzinfo else ts.replace(tzinfo=UTC)


async def _slots_by_code(session: AsyncSession, codes: list[str]) -> dict[str, Slot]:
    if not codes:
        return {}
    rows = (
        await session.execute(select(Slot).where(Slot.code.in_(codes)))
    ).scalars().all()
    return {slot.code: slot for slot in rows}


async def availability_snapshot(session: AsyncSession) -> dict:
    """The availability snapshot the entry capacity check reads. Per class since
    plan 2b (spec 2026-09-17 section 3.2), so the whole snapshot is passed, not
    one count."""
    snapshot = await bus.get_snapshot()
    if snapshot is not None:
        return snapshot
    return await availability.build_snapshot(session)


async def handle(topic: str, payload: bytes, *, retained: bool = False) -> None:
    """Entry point wired into MqttService. `retained` is the broker's retain
    flag; only node health reads it (spec 2026-10-01 section 3.1). Raises
    TryAgainLater while the database is away: a restart of it loses no event (NFR-5)."""
    parts = topic.split("/")
    if len(parts) < 5 or parts[0] != "spl" or parts[1] != "v1":
        return
    kind, device_id, leaf = parts[2], parts[3], parts[4]

    try:
        async with WorkerSessionLocal() as session:
            if kind == "gate" and leaf == "event":
                await _on_gate_event(session, payload)
            elif kind == "gate" and leaf == "card":
                await _on_card_event(session, payload)
            elif kind == "gate" and leaf == "status":
                await _on_gate_status(session, device_id, payload)
            elif kind == "zone" and leaf == "slots":
                await _on_zone_slots(session, payload)
            elif kind == "sensor" and leaf == "readings":
                await _on_sensor_readings(session, payload)
            elif kind == "node" and leaf == "health":
                await _on_node_health(session, device_id, payload, retained=retained)
    except ValidationError as exc:
        log.warning(
            "invalid payload dropped",
            extra={"topic": topic, "errors": exc.error_count()},
        )
    except Exception as exc:
        if is_away(exc):
            raise TryAgainLater("the database is away") from exc
        log.exception("ingest failed", extra={"topic": topic})


# ---------------------------------------------------------------------------
# Gate
# ---------------------------------------------------------------------------
async def _on_gate_event(session: AsyncSession, payload: bytes) -> None:
    ev = GateEvent.model_validate_json(payload)
    if await bus.handled_before(str(ev.event_id)):
        return
    node = await session.get(Node, ev.node_id)
    if node is not None and sends_images(node.config):
        # Its photos come to the platform (plan 5b): one vehicle would make two sessions.
        log.warning(
            "gate event dropped, this gate sends photos",
            extra={"gate_id": ev.node_id, "event_id": str(ev.event_id)},
        )
        return
    snapshot = await availability_snapshot(session)
    await session_engine.on_gate_event(session, ev, snapshot)
    await bus.mark_handled(str(ev.event_id))


async def _on_card_event(session: AsyncSession, payload: bytes) -> None:
    """Judge the tap, now or once its vehicle's photo is done (plan 5b). This never waits for a
    photo: the messages of the whole lot come through here one at a time."""
    ev = CardEvent.model_validate_json(payload)
    if await bus.seen_before(str(ev.event_id)):
        return
    # In this order: a photo that is no longer in progress has been stored, so the second look
    # finds it. The third is for one that began during the second.
    if (
        gate_taps.waiting(ev.node_id)
        or await _photo_expected(session, ev)
        or gate_taps.waiting(ev.node_id)
    ):
        gate_taps.set_aside(
            ev, _judge_later, expects=_expects_photo, grace_s=settings.gate_capture_grace_s
        )
    else:
        await _judge(session, ev)


async def _judge(session: AsyncSession, ev: CardEvent) -> None:
    async with gate_taps.one_at_a_time():
        snapshot = await availability_snapshot(session)
        await session_engine.on_card_event(session, ev, snapshot)


async def _photo_expected(session: AsyncSession, ev: CardEvent) -> bool:
    """Whether this tap waits for a photo. Not at an entry with no free bay: it is refused
    whatever the photo shows, and that photo leaves no session to find, so the tap would wait after
    it too. The free bays are asked for last, only for a tap that would wait."""
    if not await session_engine.capture_expected(session, ev):
        return False
    if ev.direction is Direction.EXIT:
        return True
    snapshot = await availability_snapshot(session)
    return not await session_engine.no_free_bay(session, ev.node_id, snapshot)


async def _expects_photo(ev: CardEvent) -> bool:
    """Asked when a waiting tap's turn comes and again after each photo. In a session of its own,
    so that no transaction is open while the tap waits."""
    async with WorkerSessionLocal() as session:
        return await _photo_expected(session, ev)


async def _judge_later(ev: CardEvent) -> None:
    """For a tap that waited: the session it came in with is closed by now."""
    async with WorkerSessionLocal() as session:
        await _judge(session, ev)


async def _on_gate_status(session: AsyncSession, gate_id: str, payload: bytes) -> None:
    status = GateStatus.model_validate_json(payload)
    row = await session.get(GateStatusRow, gate_id)
    if row is None:
        row = GateStatusRow(gate_id=gate_id)
        session.add(row)
    row.online = status.online
    if status.barrier is not None:
        row.barrier = BarrierState(status.barrier)
    if status.last_action is not None:
        row.last_action = str(status.last_action)
    if status.last_reason is not None:
        row.last_reason = status.last_reason
    row.updated_at = _utc(status.ts)
    await session.commit()
    await bus.publish(
        bus.CH_ADMIN,
        {
            "type": "gate_status",
            "data": {
                "gate_id": gate_id,
                "online": row.online,
                "barrier": str(row.barrier) if row.barrier else None,
                "ts": row.updated_at.isoformat(),
            },
        },
    )


# ---------------------------------------------------------------------------
# Slot sources
# ---------------------------------------------------------------------------
async def _on_zone_slots(session: AsyncSession, payload: bytes) -> None:
    msg = ZoneSlots.model_validate_json(payload)
    if await bus.handled_before(str(msg.event_id)):
        return

    ts = _utc(msg.ts)
    slots = await _slots_by_code(session, [obs.slot_id for obs in msg.slots])
    transitions: list[slot_state.Transition] = []

    for obs in msg.slots:
        slot = slots.get(obs.slot_id)
        if slot is None:
            # A polygon exists on the node for a slot nobody created here. Log it
            # rather than inventing the row: slot codes are operator-assigned.
            log.warning("unknown slot code from zone node", extra={"code": obs.slot_id})
            continue
        transitions.append(
            await slot_state.apply_observation(
                session,
                slot,
                source=Source(msg.source),
                state=obs.state,
                ts=ts,
                event_id=msg.event_id,
                fill_ratio=obs.fill_ratio,
                confidence=obs.confidence,
                node_id=msg.node_id,
                sim=msg.sim,
            )
        )
    await _finish_slot_batch(session, transitions, ts)
    await bus.mark_handled(str(msg.event_id))


async def _on_sensor_readings(session: AsyncSession, payload: bytes) -> None:
    msg = SensorReadings.model_validate_json(payload)
    if await bus.handled_before(str(msg.event_id)):
        return

    ts = _utc(msg.ts)
    slots = await _slots_by_code(session, [r.slot_id for r in msg.readings])
    transitions: list[slot_state.Transition] = []

    for reading in msg.readings:
        slot = slots.get(reading.slot_id)
        session.add(
            SensorReadingRow(
                ts=ts,
                node_id=msg.node_id,
                sensor_index=reading.sensor_index,
                slot_id=slot.id if slot else None,
                distance_mm=reading.distance_mm,
                raw_state=reading.raw_state,
                sim=msg.sim,
            )
        )
        if slot is None:
            continue
        transitions.append(
            await slot_state.apply_observation(
                session,
                slot,
                source=Source.ULTRASONIC,
                state=reading.raw_state,
                ts=ts,
                event_id=msg.event_id,
                distance_mm=reading.distance_mm,
                node_id=msg.node_id,
                sim=msg.sim,
            )
        )
    await _finish_slot_batch(session, transitions, ts)
    await bus.mark_handled(str(msg.event_id))


async def _finish_slot_batch(
    session: AsyncSession, transitions: list[slot_state.Transition], ts: datetime
) -> None:
    """Commit, then run the consequences of any state change."""
    if not transitions:
        await session.commit()
        return

    for transition in transitions:
        if transition.became_occupied:
            await linker.on_slot_occupied(session, transition.slot, ts)
        elif transition.became_free:
            await linker.on_slot_freed(session, transition.slot, ts)
    await session.commit()

    changed = False
    for transition in transitions:
        row = await session.get(SlotStateRow, transition.slot.id)
        if row is not None:
            await slot_state.publish_state(transition.slot, row)
        changed = changed or transition.changed

    # The availability snapshot is recomputed on every batch, not only on a
    # change, because the board's freshness stamp is derived from it.
    await availability.refresh(session)


# ---------------------------------------------------------------------------
# Node health
# ---------------------------------------------------------------------------
async def _on_node_health(
    session: AsyncSession, node_id: str, payload: bytes, *, retained: bool = False
) -> None:
    msg = NodeHealth.model_validate_json(payload)
    # The LWT carries neither node id nor timestamp, so the topic supplies one
    # and the server clock the other.
    resolved = msg.node_id or topics.parse_node_id(f"spl/v1/node/{node_id}/health") or node_id
    outcome = await health.record_health(session, resolved, msg, retained=retained)
    if outcome is health.HealthOutcome.IGNORED:
        # Nothing was written, so there is nothing to commit (2a follow-ups
        # section 4). Closing the session releases any lock taken.
        return
    await session.commit()
    if outcome is health.HealthOutcome.CHANGED:
        await availability.refresh(session)


SUBSCRIPTIONS = topics.INGEST_SUBSCRIPTIONS
