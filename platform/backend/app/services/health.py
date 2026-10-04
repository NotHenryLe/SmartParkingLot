"""Node health: heartbeat and LWT to nodes.online, and the consequences.

The consequence is the point. A camera that dies without this service leaves
every slot frozen at its last value and the board confidently lying about them
(doc 01 section 4.3 item 9). Here, an offline node flips its slots to UNKNOWN
within node_offline_after_s and raises an alert.
"""

import logging
from datetime import UTC, datetime, timedelta
from enum import StrEnum

from sp_schemas.enums import AlertKind, AlertSeverity, NodeKind, Source
from sp_schemas.mqtt import NodeHealth
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..core import bus
from ..models import Node, NodeHealthRow, Slot, SlotStateRow, Zone
from .alerts import raise_alert
from .slot_state import mark_source_unknown, publish_state

log = logging.getLogger(__name__)

#: The retired nodes a live heartbeat has already been logged for in this
#: process (spec 2026-10-01 section 3.2): one warning per node, not one per
#: heartbeat.
_warned_retired: set[str] = set()


class HealthOutcome(StrEnum):
    """What record_health did with one message - spec 2026-10-01 section 3.3."""

    #: Nothing was written: a replay of a stored row, or a replayed message
    #: that changes nothing.
    IGNORED = "ignored"
    #: Written, and the node's online state did not change.
    RECORDED = "recorded"
    #: The node went online or offline.
    CHANGED = "changed"


def _infer_kind(node_id: str) -> NodeKind:
    """Best-effort kind for a node that heartbeats before anyone registered it.

    Naming convention only; an operator can correct it on the devices page.
    """
    lowered = node_id.lower()
    if "gate" in lowered:
        return NodeKind.GATE
    if "sonar" in lowered or "ultra" in lowered:
        return NodeKind.SONAR
    if "board" in lowered:
        return NodeKind.BOARD
    return NodeKind.ZONE


def node_health_insert(node_id: str, ts: datetime, health: NodeHealth):
    """The node_health row for one heartbeat, ignored if it is already stored -
    and RETURNING the row so the caller can tell which happened.

    Node health is published retained (doc 06 section 5), so the broker replays
    each node's last heartbeat to every new subscriber: every backend restart
    delivers rows the table already has. They are the same facts, so they are
    skipped rather than raised as a duplicate (ts, node_id) key. RETURNING
    yields no row on the skip path (Postgres never returns a row for one
    ON CONFLICT DO NOTHING discarded), which is how record_health makes a
    replayed heartbeat change nothing at all, not merely avoid an error.
    """
    return (
        pg_insert(NodeHealthRow.__table__)
        .values(
            ts=ts,
            node_id=node_id,
            online=health.online,
            cpu_pct=health.cpu_pct,
            mem_pct=health.mem_pct,
            temp_c=health.temp_c,
            rssi=health.rssi,
            fw_version=health.fw_version,
        )
        .on_conflict_do_nothing(index_elements=["ts", "node_id"])
        .returning(NodeHealthRow.__table__.c.ts)
    )


async def record_health(
    session: AsyncSession, node_id: str, health: NodeHealth, *, retained: bool = False
) -> HealthOutcome:
    """Apply a heartbeat or an LWT - spec 2026-10-01 section 3.

    `retained` is the broker's retain flag. Under MQTT 3.1.1 it is set only on a
    retained message replayed to a new subscription, so it marks a message from
    before this backend connected (section 3.1), handled by _apply_replayed.

    A live message is inserted first, idempotently. When its (ts, node_id) row
    is already stored, nothing else happens - before any node is registered or
    touched, any slot taken UNKNOWN, any alert raised. Then the node row is
    locked (section 8), so a retire committing meanwhile is seen: a retired
    node, or a heartbeat whose own ts is older than the node's last_seen
    (section 3.3), is history only.

    Two rules rest on whether the message carries a ts of its own, which only a
    heartbeat does (decision E4: the stale check assumes nothing about any
    clock):
    - Only a heartbeat can be stale. An LWT has no ts and is stamped with the
      server's clock, so comparing it with a last_seen written from the node's
      clock would drop a real LWT whenever that clock runs ahead.
    - Only a heartbeat is a sighting. An LWT takes the node offline but does not
      move last_seen, as a replayed one does not, so a node whose clock is
      behind is not held offline after it reconnects.
    """
    now = datetime.now(UTC)
    if retained:
        return await _apply_replayed(session, node_id, health, now)

    ts = _aware(health.ts) if health.ts is not None else now

    inserted = (await session.execute(node_health_insert(node_id, ts, health))).first()
    if inserted is None:
        log.debug(
            "replayed heartbeat ignored", extra={"node_id": node_id, "ts": ts.isoformat()}
        )
        return HealthOutcome.IGNORED

    node = await _locked_node(session, node_id)
    if node is None:
        node = Node(id=node_id, kind=_infer_kind(node_id), created_at=now)
        session.add(node)
        await session.flush()
        log.info("node auto-registered", extra={"node_id": node_id, "kind": node.kind})

    if node.retired_at is not None:
        if node_id not in _warned_retired:
            _warned_retired.add(node_id)
            log.warning("heartbeat from retired node", extra={"node_id": node_id})
        return HealthOutcome.RECORDED
    if (
        health.ts is not None
        and node.last_seen is not None
        and ts < _aware(node.last_seen)
    ):
        return HealthOutcome.RECORDED

    was_online = node.online
    node.online = health.online
    if health.ts is not None:
        node.last_seen = ts
    if health.fw_version:
        node.fw_version = health.fw_version
    if health.ip:
        node.ip = health.ip

    if was_online == health.online:
        return HealthOutcome.RECORDED
    await _announce(session, node_id, health.online, ts, now)
    return HealthOutcome.CHANGED


def _aware(ts: datetime) -> datetime:
    return ts if ts.tzinfo else ts.replace(tzinfo=UTC)


async def _locked_node(session: AsyncSession, node_id: str) -> Node | None:
    """The node row, locked until the caller commits (spec 2026-10-01 section
    8), and read fresh rather than from the session's identity map."""
    return await session.get(Node, node_id, with_for_update=True, populate_existing=True)


async def _apply_replayed(
    session: AsyncSession, node_id: str, health: NodeHealth, now: datetime
) -> HealthOutcome:
    """A retained message the broker replayed on subscribe (spec 2026-10-01
    section 3.1). It is never written to history and never moves last_seen. An
    online one changes nothing, so after seed --reset or the 30-day retention a
    restart no longer brings stopped nodes online. An offline one is an LWT the
    backend missed while it was down, so it still takes the node offline."""
    if health.online:
        log.debug("replayed heartbeat ignored", extra={"node_id": node_id})
        return HealthOutcome.IGNORED
    node = await _locked_node(session, node_id)
    if node is None or node.retired_at is not None or not node.online:
        return HealthOutcome.IGNORED
    node.online = False
    await _announce(session, node_id, False, now, now)
    return HealthOutcome.CHANGED


async def _announce(
    session: AsyncSession, node_id: str, online: bool, ts: datetime, now: datetime
) -> None:
    """A node's online state changed. An offline node's slots go UNKNOWN and a
    CRITICAL alert is raised; either way the admin dashboards hear of it."""
    if not online:
        await _take_slots_unknown(session, node_id, now)
        await raise_alert(
            session,
            AlertKind.NODE_OFFLINE,
            AlertSeverity.CRITICAL,
            f"Node {node_id} went offline",
            "node",
            node_id,
        )
    await bus.publish(
        bus.CH_ADMIN,
        {
            "type": "node_health",
            "data": {"node_id": node_id, "online": online, "ts": ts.isoformat()},
        },
    )
    log.info("node state changed", extra={"node_id": node_id, "online": online})


async def _slots_fed_by(session: AsyncSession, node_id: str) -> list[tuple[Slot, Source]]:
    """Which slots lose which source when this node dies.

    A zone node feeds the camera source for every slot in its zone; a sonar node
    feeds the ultrasonic source for the slots wired to it.
    """
    pairs: list[tuple[Slot, Source]] = []

    camera_slots = (
        await session.execute(
            select(Slot).join(Zone, Zone.id == Slot.zone_id).where(Zone.node_id == node_id)
        )
    ).scalars().all()
    pairs.extend((slot, Source.CAMERA) for slot in camera_slots)

    sonar_slots = (
        await session.execute(select(Slot).where(Slot.sonar_node_id == node_id))
    ).scalars().all()
    pairs.extend((slot, Source.ULTRASONIC) for slot in sonar_slots)
    return pairs


async def _take_slots_unknown(session: AsyncSession, node_id: str, at: datetime) -> int:
    affected = await _slots_fed_by(session, node_id)
    for slot, source in affected:
        await mark_source_unknown(session, slot, source, at)
    await session.flush()
    for slot, _ in affected:
        row = await session.get(SlotStateRow, slot.id)
        if row is not None:
            await publish_state(slot, row)
    if affected:
        log.info(
            "slots taken to UNKNOWN",
            extra={"node_id": node_id, "count": len(affected)},
        )
    return len(affected)


async def sweep_offline(session: AsyncSession) -> int:
    """Catch nodes that stopped without an LWT.

    An LWT only fires on an ungraceful disconnect the broker notices. A node that
    is powered but wedged keeps its TCP session and never triggers one, so the
    heartbeat age is the backstop.

    A retired node is never swept (spec 2026-10-01 section 3.2).
    """
    now = datetime.now(UTC)
    cutoff = now - timedelta(seconds=settings.node_offline_after_s)
    # Locked (spec 2026-10-01 section 8): Postgres checks the condition again on
    # a row a heartbeat or a retire has just changed, so neither is overwritten.
    stale = (
        await session.execute(
            select(Node)
            .where(
                Node.online.is_(True),
                Node.last_seen < cutoff,
                Node.retired_at.is_(None),
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalars().all()

    for node in stale:
        node.online = False
        await _take_slots_unknown(session, node.id, now)
        await raise_alert(
            session,
            AlertKind.NODE_OFFLINE,
            AlertSeverity.CRITICAL,
            f"Node {node.id} missed heartbeats for more than "
            f"{settings.node_offline_after_s} s",
            "node",
            node.id,
        )
        await bus.publish(
            bus.CH_ADMIN,
            {"type": "node_health", "data": {"node_id": node.id, "online": False,
                                             "ts": now.isoformat()}},
        )
    if stale:
        await session.commit()
        log.warning("nodes marked offline by sweep", extra={"count": len(stale)})
    return len(stale)


async def expire_stale_sources(session: AsyncSession) -> int:
    """Take individual sources to UNKNOWN when their readings dry up.

    Distinct from sweep_offline: a zone node can be online and heartbeating while
    its camera pipeline has stalled. The slot has no fresh reading either way, so
    it must not keep displaying the last one.

    Uses source_silence_after_s rather than node_offline_after_s for the reason
    given in slot_state._is_fresh: nodes emit only on change plus a 60 s
    keep-alive, so a 30 s cutoff here would take every unchanged slot to UNKNOWN
    once a minute.
    """
    now = datetime.now(UTC)
    cutoff = now - timedelta(seconds=settings.source_silence_after_s)
    rows = (
        await session.execute(
            select(Slot, SlotStateRow)
            .join(SlotStateRow, SlotStateRow.slot_id == Slot.id)
            .where(Slot.is_active.is_(True))
        )
    ).all()

    changed = 0
    for slot, row in rows:
        for source, updated, state in (
            (Source.CAMERA, row.camera_updated_at, row.camera_state),
            (Source.ULTRASONIC, row.ultrasonic_updated_at, row.ultrasonic_state),
        ):
            if state is None or str(state) == "unknown":
                continue
            stamp = updated
            if stamp is not None and stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=UTC)
            if stamp is None or stamp < cutoff:
                await mark_source_unknown(session, slot, source, now)
                changed += 1
    if changed:
        await session.commit()
        for slot, _ in rows:
            refreshed = await session.get(SlotStateRow, slot.id)
            if refreshed is not None:
                await publish_state(slot, refreshed)
        log.info("stale sources taken to UNKNOWN", extra={"count": changed})
    return changed
