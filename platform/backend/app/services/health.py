"""Node health: heartbeat and LWT to nodes.online, and the consequences.

The consequence is the point. A camera that dies without this service leaves
every slot frozen at its last value and the board confidently lying about them
(doc 01 section 4.3 item 9). Here, an offline node flips its slots to UNKNOWN
within node_offline_after_s and raises an alert.
"""

import logging
from datetime import datetime, timedelta, timezone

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


async def record_health(session: AsyncSession, node_id: str, health: NodeHealth) -> bool:
    """Apply a heartbeat or an LWT. Returns True if the node changed state.

    A replayed retained heartbeat changes nothing here: the idempotent insert
    runs first, and its RETURNING result says whether this (ts, node_id) row
    is new. When it is not, this function returns False immediately, before
    the node is registered or touched, before any slot is taken UNKNOWN, and
    before any alert or admin event - otherwise a node the sweep already took
    offline gets flipped back online by its own stale retained heartbeat on
    every backend restart, then taken offline again by the next sweep, each
    time raising a fresh CRITICAL alert.
    """
    now = datetime.now(timezone.utc)
    ts = health.ts or now
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)

    inserted = (await session.execute(node_health_insert(node_id, ts, health))).first()
    if inserted is None:
        log.debug(
            "replayed heartbeat ignored", extra={"node_id": node_id, "ts": ts.isoformat()}
        )
        return False

    node = await session.get(Node, node_id)
    if node is None:
        node = Node(id=node_id, kind=_infer_kind(node_id), created_at=now)
        session.add(node)
        await session.flush()
        log.info("node auto-registered", extra={"node_id": node_id, "kind": node.kind})

    was_online = node.online
    node.online = health.online
    node.last_seen = ts
    if health.fw_version:
        node.fw_version = health.fw_version
    if health.ip:
        node.ip = health.ip

    changed = was_online != health.online
    if changed and not health.online:
        await _take_slots_unknown(session, node_id, now)
        await raise_alert(
            session,
            AlertKind.NODE_OFFLINE,
            AlertSeverity.CRITICAL,
            f"Node {node_id} went offline",
            "node",
            node_id,
        )
    if changed:
        await bus.publish(
            bus.CH_ADMIN,
            {
                "type": "node_health",
                "data": {"node_id": node_id, "online": health.online, "ts": ts.isoformat()},
            },
        )
        log.info("node state changed", extra={"node_id": node_id, "online": health.online})
    return changed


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
    """
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(seconds=settings.node_offline_after_s)
    stale = (
        await session.execute(
            select(Node).where(Node.online.is_(True), Node.last_seen < cutoff)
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
    now = datetime.now(timezone.utc)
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
                stamp = stamp.replace(tzinfo=timezone.utc)
            if stamp is None or stamp < cutoff:
                await mark_source_unknown(session, slot, source, now)
                changed += 1
    if changed:
        await session.commit()
        for slot, row in rows:
            refreshed = await session.get(SlotStateRow, slot.id)
            if refreshed is not None:
                await publish_state(slot, refreshed)
        log.info("stale sources taken to UNKNOWN", extra={"count": changed})
    return changed
