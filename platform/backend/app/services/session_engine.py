"""Session lifecycle - doc 01 sections 4.4, 4.5 and 5.1.

    NONE --create--> PENDING --bind card--> OPEN --exit+card--> CLOSED
                        |                     |
                 60 s timeout          operator force-close
                        v                     v
                    ABANDONED           FORCE_CLOSED

Two rules dominate this file:

  * A model must never gate the barrier (FR-1.5). Every path where inference
    failed still ends with the arm going up and needs_review set.
  * The session is created BEFORE the card is read, then bound (AD-8). The card
    UID does not exist at capture time, so a single insert is impossible.
"""

import logging
from datetime import datetime, timedelta, timezone

from sp_schemas.enums import (
    AlertKind,
    AlertSeverity,
    CardStatus,
    Direction,
    GateAction,
    RejectReason,
    SessionStatus,
    VehicleClass,
)
from sp_schemas.ids import uuid7
from sp_schemas.mqtt import CardEvent, GateCommand, GateEvent
from sp_schemas.plate import format_plate, normalise_plate, plates_match
from sp_schemas import topics
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..core import bus
from ..core.mqtt import mqtt
from ..models import Card, Detection, FeePolicy, ParkingSession, Vehicle
from .alerts import raise_alert
from .fee import compute_fee

log = logging.getLogger(__name__)


def _utc(ts: datetime | None) -> datetime:
    if ts is None:
        return datetime.now(timezone.utc)
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


async def send_gate_command(
    gate_id: str, action: GateAction, reason: str, session_id: int | None = None
) -> None:
    cmd = GateCommand(
        event_id=uuid7(),
        ts=datetime.now(timezone.utc),
        action=action,
        reason=reason,
        auto_close_s=settings.barrier_auto_close_s if action is GateAction.OPEN else None,
        session_id=session_id,
    )
    await mqtt.publish(topics.gate_cmd(gate_id), cmd, qos=1)
    log.info(
        "gate command",
        extra={"gate_id": gate_id, "action": action.value, "reason": reason},
    )


async def get_active_policy(
    session: AsyncSession, vehicle_class: VehicleClass | None = None
) -> FeePolicy | None:
    """The active policy for this class, else the class-less default."""
    rows = (
        await session.execute(
            select(FeePolicy).where(FeePolicy.is_active.is_(True)).order_by(FeePolicy.id)
        )
    ).scalars().all()
    for policy in rows:
        if vehicle_class is not None and policy.vehicle_class == vehicle_class:
            return policy
    for policy in rows:
        if policy.vehicle_class is None:
            return policy
    return rows[0] if rows else None


async def _upsert_vehicle(session: AsyncSession, ev: GateEvent) -> int | None:
    """Maintain the vehicle registry (FR-8.4).

    Flags a vehicle whose type or colour has changed between visits. That is a
    data-quality signal for the report, not a fraud alarm: a silver car in
    evening light genuinely reads as grey.
    """
    plate_norm = normalise_plate(ev.plate_norm or ev.plate_text)
    if not plate_norm:
        return None

    now = _utc(ev.ts)
    vehicle = (
        await session.execute(select(Vehicle).where(Vehicle.plate_norm == plate_norm))
    ).scalars().first()

    if vehicle is None:
        vehicle = Vehicle(
            plate_norm=plate_norm,
            plate_text=ev.plate_text or format_plate(plate_norm),
            vehicle_type=ev.vehicle_type,
            color_name=ev.color_name,
            color_hex=ev.color_hex,
            first_seen=now,
            last_seen=now,
            visit_count=1,
        )
        session.add(vehicle)
        await session.flush()
        return vehicle.id

    if ev.direction is Direction.ENTRY:
        vehicle.visit_count += 1
    vehicle.last_seen = now
    if ev.vehicle_type and vehicle.vehicle_type and ev.vehicle_type != vehicle.vehicle_type:
        vehicle.inconsistent = True
    if ev.color_name and vehicle.color_name and ev.color_name != vehicle.color_name:
        vehicle.inconsistent = True
    vehicle.vehicle_type = ev.vehicle_type or vehicle.vehicle_type
    vehicle.color_name = ev.color_name or vehicle.color_name
    vehicle.color_hex = ev.color_hex or vehicle.color_hex
    return vehicle.id


async def record_detection(session: AsyncSession, ev: GateEvent) -> bool:
    """Persist the capture. Returns False if this event_id was already stored.

    The (ts, event_id) primary key makes this the database-level idempotency
    guard: even with Redis down, replaying a gate event cannot create a second
    session (Phase 3 DoD).
    """
    stmt = (
        pg_insert(Detection.__table__)
        .values(
            ts=_utc(ev.ts),
            event_id=ev.event_id,
            gate_id=ev.node_id,
            direction=ev.direction.value,
            plate_text=ev.plate_text,
            plate_norm=normalise_plate(ev.plate_norm or ev.plate_text),
            plate_conf=ev.plate_conf,
            vehicle_type=ev.vehicle_type.value if ev.vehicle_type else None,
            type_conf=ev.type_conf,
            color_name=ev.color_name.value if ev.color_name else None,
            color_hex=ev.color_hex,
            image_ref=ev.image_ref,
            sim=ev.sim,
        )
        .on_conflict_do_nothing(index_elements=["ts", "event_id"])
        .returning(Detection.__table__.c.event_id)
    )
    return (await session.execute(stmt)).first() is not None


async def on_gate_event(session: AsyncSession, ev: GateEvent, free_slots: int) -> None:
    """A capture burst finished at a gate."""
    fresh = await record_detection(session, ev)
    if not fresh:
        log.info("duplicate gate event dropped", extra={"event_id": str(ev.event_id)})
        return

    if ev.direction is Direction.EXIT:
        # The exit flow is driven by the card, not by the plate. The detection is
        # persisted above and looked up when the driver taps.
        await session.commit()
        return

    await _create_pending(session, ev, free_slots)


async def _create_pending(session: AsyncSession, ev: GateEvent, free_slots: int) -> None:
    plate_norm = normalise_plate(ev.plate_norm or ev.plate_text)
    needs_review = ev.needs_review or plate_norm is None

    vehicle_id = await _upsert_vehicle(session, ev)
    ps = ParkingSession(
        vehicle_id=vehicle_id,
        plate_in=plate_norm,
        plate_in_conf=ev.plate_conf,
        plate_in_original=plate_norm,
        vehicle_type=ev.vehicle_type,
        color_name=ev.color_name,
        color_hex=ev.color_hex,
        entry_gate=ev.node_id,
        status=SessionStatus.PENDING,
        needs_review=needs_review,
        sim=ev.sim,
        image_in_ref=ev.image_ref,
        plate_crop_in_ref=ev.plate_crop_ref,
        created_at=_utc(ev.ts),
    )
    session.add(ps)
    await session.flush()

    await session.execute(
        update(Detection.__table__)
        .where(Detection.__table__.c.event_id == ev.event_id)
        .values(session_id=ps.id)
    )

    # Capacity gate (doc 01 section 4.2 item 5): refuse entry rather than admit a
    # car that then circles the lot forever.
    if free_slots <= 0:
        ps.status = SessionStatus.ABANDONED
        await raise_alert(
            session,
            AlertKind.REJECTED_FULL,
            AlertSeverity.WARNING,
            f"Entry refused at {ev.node_id}: lot full",
            entity="session",
            entity_id=str(ps.id),
        )
        await session.commit()
        log.info("entry rejected, lot full", extra={"gate_id": ev.node_id})
        return

    await session.commit()
    log.info(
        "session pending",
        extra={
            "session_id": ps.id,
            "plate": plate_norm,
            "needs_review": needs_review,
            "gate_id": ev.node_id,
        },
    )
    await bus.publish(
        bus.CH_ADMIN,
        {
            "type": "session_pending",
            "data": {
                "session_id": ps.id,
                "gate_id": ev.node_id,
                "plate": format_plate(plate_norm),
                "vehicle_type": ev.vehicle_type.value if ev.vehicle_type else None,
                "color_name": ev.color_name.value if ev.color_name else None,
                "color_hex": ev.color_hex,
                "image_ref": ev.image_ref,
                "needs_review": needs_review,
                "ts": _utc(ev.ts).isoformat(),
            },
        },
    )


async def on_card_event(session: AsyncSession, ev: CardEvent, free_slots: int) -> None:
    if ev.direction is Direction.ENTRY:
        await _bind_entry(session, ev, free_slots)
    else:
        await _close_exit(session, ev)


async def _reject(
    session: AsyncSession, ev: CardEvent, reason: RejectReason, kind: AlertKind, message: str
) -> None:
    await raise_alert(session, kind, AlertSeverity.WARNING, message, "card", ev.card_uid)
    await session.commit()
    await bus.publish(
        bus.CH_ADMIN,
        {
            "type": "gate_reject",
            "data": {
                "gate_id": ev.node_id,
                "card_uid": ev.card_uid,
                "reason": reason.value,
                "ts": _utc(ev.ts).isoformat(),
            },
        },
    )
    log.info("gate rejected", extra={"reason": reason.value, "card_uid": ev.card_uid})


async def _bind_entry(session: AsyncSession, ev: CardEvent, free_slots: int) -> None:
    card = (
        await session.execute(select(Card).where(Card.uid == ev.card_uid))
    ).scalars().first()

    if card is not None and card.status is CardStatus.BLOCKED:
        await _reject(
            session, ev, RejectReason.CARD_BLOCKED, AlertKind.CARD_BLOCKED,
            f"Blocked card {ev.card_uid} presented at {ev.node_id}",
        )
        return

    # Anti-passback (FR-2.2): a UID already inside an OPEN session was never
    # returned, and accepting it would corrupt the session table.
    duplicate = (
        await session.execute(
            select(ParkingSession.id).where(
                ParkingSession.card_uid == ev.card_uid,
                ParkingSession.status == SessionStatus.OPEN,
            )
        )
    ).scalars().first()
    if duplicate is not None:
        await _reject(
            session, ev, RejectReason.DUPLICATE_CARD, AlertKind.DUPLICATE_CARD,
            f"Card {ev.card_uid} is already bound to open session {duplicate}",
        )
        return

    if free_slots <= 0:
        await _reject(
            session, ev, RejectReason.LOT_FULL, AlertKind.REJECTED_FULL,
            f"Entry refused at {ev.node_id}: lot full",
        )
        return

    ps = await _find_pending(session, ev)
    if ps is None:
        # No capture matched - the plate pipeline may be down entirely. FR-1.5
        # still requires the driver to get in, so open a session with no plate.
        ps = ParkingSession(
            entry_gate=ev.node_id,
            status=SessionStatus.PENDING,
            needs_review=True,
            sim=ev.sim,
            created_at=_utc(ev.ts),
        )
        session.add(ps)
        await session.flush()
        log.warning(
            "card with no pending session, opening with UNKNOWN plate",
            extra={"gate_id": ev.node_id, "card_uid": ev.card_uid},
        )

    if card is None:
        card = Card(uid=ev.card_uid, status=CardStatus.AVAILABLE)
        session.add(card)

    ps.card_uid = ev.card_uid
    ps.status = SessionStatus.OPEN
    ps.entry_ts = _utc(ev.ts)
    card.status = CardStatus.IN_USE
    await session.commit()

    await send_gate_command(ev.node_id, GateAction.OPEN, "session_opened", ps.id)
    await bus.publish(
        bus.CH_ADMIN,
        {
            "type": "session_open",
            "data": {
                "session_id": ps.id,
                "card_uid": ev.card_uid,
                "gate_id": ev.node_id,
                "plate": format_plate(ps.plate_in),
                "needs_review": ps.needs_review,
                "ts": _utc(ev.ts).isoformat(),
            },
        },
    )
    log.info("session open", extra={"session_id": ps.id, "card_uid": ev.card_uid})


async def _find_pending(session: AsyncSession, ev: CardEvent) -> ParkingSession | None:
    """Resolve which capture this tap belongs to.

    The gate node cannot know the id the server minted, so session_id is honoured
    when present and otherwise the newest PENDING session at this gate inside the
    abandonment window is used.
    """
    if ev.session_id is not None:
        ps = await session.get(ParkingSession, ev.session_id)
        if ps is not None and ps.status is SessionStatus.PENDING:
            return ps

    cutoff = _utc(ev.ts) - timedelta(seconds=settings.pending_session_timeout_s)
    return (
        await session.execute(
            select(ParkingSession)
            .where(
                ParkingSession.status == SessionStatus.PENDING,
                ParkingSession.entry_gate == ev.node_id,
                ParkingSession.created_at >= cutoff,
            )
            .order_by(ParkingSession.created_at.desc())
            .limit(1)
        )
    ).scalars().first()


async def _latest_exit_detection(
    session: AsyncSession, gate_id: str, at: datetime
) -> Detection | None:
    """The plate read for the car currently at the exit arm.

    Looked up from the detections hypertable rather than held in memory, so a
    backend restart between the capture and the card tap does not lose it.
    """
    window = at - timedelta(seconds=120)
    return (
        await session.execute(
            select(Detection)
            .where(
                Detection.gate_id == gate_id,
                Detection.direction == Direction.EXIT.value,
                Detection.ts >= window,
                Detection.ts <= at + timedelta(seconds=30),
            )
            .order_by(Detection.ts.desc())
            .limit(1)
        )
    ).scalars().first()


async def _close_exit(session: AsyncSession, ev: CardEvent) -> None:
    ps = (
        await session.execute(
            select(ParkingSession).where(
                ParkingSession.card_uid == ev.card_uid,
                ParkingSession.status == SessionStatus.OPEN,
            )
        )
    ).scalars().first()

    if ps is None:
        await _reject(
            session, ev, RejectReason.NO_OPEN_SESSION, AlertKind.UNKNOWN_CARD,
            f"Card {ev.card_uid} presented at exit with no open session",
        )
        return

    now = _utc(ev.ts)
    detection = await _latest_exit_detection(session, ev.node_id, now)
    if detection is not None:
        ps.plate_out = detection.plate_norm
        ps.plate_out_conf = detection.plate_conf
        ps.image_out_ref = detection.image_ref
        detection.session_id = ps.id

    ps.exit_gate = ev.node_id

    # FR-4.5: a mismatch holds the barrier and requires a manual release. A
    # missing exit plate is not a mismatch - it is an unknown, and treating it as
    # a mismatch would strand every driver whenever the exit camera is dirty.
    if ps.plate_in and ps.plate_out and not plates_match(ps.plate_in, ps.plate_out):
        ps.mismatch_flag = True
        ps.needs_review = True
        await raise_alert(
            session,
            AlertKind.PLATE_MISMATCH,
            AlertSeverity.CRITICAL,
            f"Plate mismatch on session {ps.id}: entered as "
            f"{format_plate(ps.plate_in)}, leaving as {format_plate(ps.plate_out)}",
            "session",
            str(ps.id),
        )
        await session.commit()
        await bus.publish(
            bus.CH_ADMIN,
            {
                "type": "session_mismatch",
                "data": {
                    "session_id": ps.id,
                    "gate_id": ev.node_id,
                    "plate_in": format_plate(ps.plate_in),
                    "plate_out": format_plate(ps.plate_out),
                    "ts": now.isoformat(),
                },
            },
        )
        log.warning("plate mismatch, barrier held", extra={"session_id": ps.id})
        return

    await finalise(session, ps, now, SessionStatus.CLOSED)
    await send_gate_command(ev.node_id, GateAction.OPEN, "session_closed", ps.id)


async def finalise(
    session: AsyncSession,
    ps: ParkingSession,
    at: datetime,
    status: SessionStatus,
) -> None:
    """Close a session: duration, fee, card released. Shared by the normal exit
    path, the operator's manual release and force-close."""
    entry = _utc(ps.entry_ts or ps.created_at)
    duration = max(0, int((at - entry).total_seconds()))
    ps.exit_ts = at
    ps.duration_s = duration
    ps.status = status

    policy = await get_active_policy(session, ps.vehicle_class)
    if policy is not None:
        ps.fee = compute_fee(entry, at, policy).fee

    if ps.card_uid:
        card = await session.get(Card, ps.card_uid)
        if card is not None and card.status is CardStatus.IN_USE:
            card.status = CardStatus.AVAILABLE

    await session.commit()
    await bus.publish(
        bus.CH_ADMIN,
        {
            "type": "session_closed",
            "data": {
                "session_id": ps.id,
                "card_uid": ps.card_uid,
                "plate": format_plate(ps.plate_in),
                "duration_s": duration,
                "fee": ps.fee,
                "status": status.value,
                "ts": at.isoformat(),
            },
        },
    )
    log.info(
        "session closed",
        extra={"session_id": ps.id, "duration_s": duration, "fee": ps.fee, "status": status.value},
    )


async def sweep_abandoned(session: AsyncSession) -> int:
    """FR-4.3: a PENDING session with no card within 60 s becomes ABANDONED.

    This is also how a car that approached the gate and drove off is detected.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=settings.pending_session_timeout_s)
    stale = (
        await session.execute(
            select(ParkingSession).where(
                ParkingSession.status == SessionStatus.PENDING,
                ParkingSession.created_at < cutoff,
            )
        )
    ).scalars().all()
    for ps in stale:
        ps.status = SessionStatus.ABANDONED
        await raise_alert(
            session,
            AlertKind.SESSION_ABANDONED,
            AlertSeverity.INFO,
            f"Session {ps.id} abandoned: no card presented within "
            f"{settings.pending_session_timeout_s} s",
            "session",
            str(ps.id),
        )
    if stale:
        await session.commit()
        log.info("abandoned sessions swept", extra={"count": len(stale)})
    return len(stale)


async def sweep_cards_not_returned(session: AsyncSession) -> int:
    """FR-2.4: an OPEN session older than 24 h means the card never came back."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=settings.card_not_returned_after_h)
    overdue = (
        await session.execute(
            select(ParkingSession).where(
                ParkingSession.status == SessionStatus.OPEN,
                ParkingSession.entry_ts < cutoff,
            )
        )
    ).scalars().all()

    count = 0
    for ps in overdue:
        if not ps.card_uid:
            continue
        card = await session.get(Card, ps.card_uid)
        if card is None or card.status is CardStatus.BLOCKED:
            continue
        card.status = CardStatus.BLOCKED
        card.blocked_reason = f"Not returned; session {ps.id} open since {ps.entry_ts}"
        await raise_alert(
            session,
            AlertKind.CARD_NOT_RETURNED,
            AlertSeverity.WARNING,
            f"Card {ps.card_uid} not returned after "
            f"{settings.card_not_returned_after_h} h (session {ps.id})",
            "card",
            ps.card_uid,
        )
        count += 1
    if count:
        await session.commit()
    return count
