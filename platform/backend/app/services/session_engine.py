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

Plan 2b (spec 2026-09-17 section 3): a session takes its class from its gate
lane, entry is checked against that class's free bays, and a registered tag
verifies the vehicle at both barriers. The decisions are pure functions in
session_rules; this module gathers the facts and acts on the answers.
"""

import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import NamedTuple

from sp_schemas import topics
from sp_schemas.enums import (
    AlertKind,
    AlertSeverity,
    CardKind,
    CardStatus,
    DetectionOrigin,
    Direction,
    GateAction,
    PlateSource,
    RejectReason,
    SessionStatus,
    VehicleClass,
)
from sp_schemas.ids import uuid7
from sp_schemas.mqtt import CardEvent, GateCommand, GateEvent
from sp_schemas.plate import format_plate, normalise_plate
from sp_schemas.recognition import RecognitionSettings
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..core import bus
from ..core.mqtt import mqtt
from ..models import Alert, Card, Detection, FeePolicy, Node, ParkingSession, Vehicle
from . import linker, recognition_settings
from .alerts import raise_alert
from .fee import choose_policy, compute_fee
from .recognition_rules import event_readable
from .session_rules import (
    class_needs_review,
    exit_comparison_plate,
    exit_mismatch,
    free_for_class,
    lane_class,
    tag_mismatch_at_entry,
    unreadable_streak,
)

log = logging.getLogger(__name__)


def _utc(ts: datetime | None) -> datetime:
    if ts is None:
        return datetime.now(UTC)
    return ts if ts.tzinfo else ts.replace(tzinfo=UTC)


def _value(member: VehicleClass | CardKind | None) -> str | None:
    """An enum's value for an admin event, or None."""
    return member.value if member is not None else None


async def send_gate_command(
    gate_id: str, action: GateAction, reason: str, session_id: int | None = None
) -> None:
    cmd = GateCommand(
        event_id=uuid7(),
        ts=datetime.now(UTC),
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
    """The active policy for this class, else the class-less default, else none.

    Never another class's policy: with the car policy switched off, a car used to
    be billed on the motorbike tariff (spec 2026-09-17 section 3.1).
    """
    rows = (
        await session.execute(select(FeePolicy).where(FeePolicy.is_active.is_(True)))
    ).scalars().all()
    return choose_policy(rows, vehicle_class)


async def _lane(session: AsyncSession, gate_id: str) -> VehicleClass | None:
    """The class this gate lane admits (decision B6). The seed copies it into
    nodes.config from lot_geometry.GATES."""
    node = await session.get(Node, gate_id)
    return lane_class(node.config if node is not None else None)


async def _tag_plate(session: AsyncSession, card: Card | None) -> str | None:
    """A registered tag's plate, or None for a guest card or no card."""
    if card is None or card.kind is not CardKind.REGISTERED or card.vehicle_id is None:
        return None
    vehicle = await session.get(Vehicle, card.vehicle_id)
    return vehicle.plate_norm if vehicle is not None else None


def _full_message(gate_id: str, lane: VehicleClass | None) -> str:
    what = f"no free {lane.value} bay" if lane is not None else "lot full"
    return f"Entry refused at {gate_id}: {what}"


async def _upsert_vehicle(
    session: AsyncSession, ev: GateEvent, lane: VehicleClass | None
) -> int | None:
    """Maintain the vehicle registry (FR-8.4).

    Flags a vehicle whose type or colour has changed between visits. That is a
    data-quality signal for the report, not a fraud alarm: a silver car in
    evening light genuinely reads as grey. A vehicle with no class takes its
    lane's (spec 2026-09-17 section 3.1).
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
            vehicle_class=lane,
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
    if vehicle.vehicle_class is None:
        vehicle.vehicle_class = lane
    if ev.vehicle_type and vehicle.vehicle_type and ev.vehicle_type != vehicle.vehicle_type:
        vehicle.inconsistent = True
    if ev.color_name and vehicle.color_name and ev.color_name != vehicle.color_name:
        vehicle.inconsistent = True
    vehicle.vehicle_type = ev.vehicle_type or vehicle.vehicle_type
    vehicle.color_name = ev.color_name or vehicle.color_name
    vehicle.color_hex = ev.color_hex or vehicle.color_hex
    return vehicle.id


async def record_detection(
    session: AsyncSession,
    ev: GateEvent,
    *,
    origin: DetectionOrigin = DetectionOrigin.CAMERA,
    recognition_id: int | None = None,
) -> bool:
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
            plate_issues=[i.value for i in ev.plate_issues or []],
            origin=origin.value,
            recognition_id=recognition_id,
        )
        .on_conflict_do_nothing(index_elements=["ts", "event_id"])
        .returning(Detection.__table__.c.event_id)
    )
    return (await session.execute(stmt)).first() is not None


async def on_gate_event(
    session: AsyncSession,
    ev: GateEvent,
    snapshot: dict,
    *,
    origin: DetectionOrigin = DetectionOrigin.CAMERA,
    recognition_id: int | None = None,
) -> int | None:
    """A capture burst finished at a gate. `snapshot` is the availability
    snapshot the capacity check reads. Returns the new session's id at an entry,
    else None (a duplicate event, or an exit)."""
    fresh = await record_detection(session, ev, origin=origin, recognition_id=recognition_id)
    if not fresh:
        log.info("duplicate gate event dropped", extra={"event_id": str(ev.event_id)})
        return None

    settings_ = await recognition_settings.load(session)
    await _check_unreadable_streak(session, ev.node_id, settings_)

    if ev.direction is Direction.EXIT:
        # The exit flow is driven by the card, not by the plate. The detection is
        # persisted above and looked up when the driver taps.
        await session.commit()
        return None

    return await _create_pending(session, ev, snapshot, settings_, origin)


async def _check_unreadable_streak(
    session: AsyncSession, gate_id: str, s: RecognitionSettings
) -> None:
    """Raise gate_unreadable_streak when the gate's newest captures trip the rule (decision 7),
    unless one is still unacknowledged for this gate."""
    det = Detection.__table__.c
    rows = (
        await session.execute(
            select(det.plate_norm, det.plate_conf, det.plate_issues)
            .where(det.gate_id == gate_id)
            .order_by(det.ts.desc())
            .limit(s.streak_window)
        )
    ).all()
    unreadable = [not event_readable(r.plate_norm, r.plate_conf, r.plate_issues, s) for r in rows]
    if not unreadable_streak(unreadable, s.streak_consecutive, s.streak_window, s.streak_share):
        return
    open_alert = (
        await session.execute(
            select(Alert.id).where(
                Alert.kind == AlertKind.GATE_UNREADABLE_STREAK,
                Alert.entity == "gate",
                Alert.entity_id == gate_id,
                Alert.acknowledged_at.is_(None),
            )
        )
    ).first()
    if open_alert is not None:
        return
    await raise_alert(
        session,
        AlertKind.GATE_UNREADABLE_STREAK,
        AlertSeverity.WARNING,
        f"Gate {gate_id} is failing to read plates: its recent captures were unreadable",
        entity="gate",
        entity_id=gate_id,
    )


async def _create_pending(
    session: AsyncSession,
    ev: GateEvent,
    snapshot: dict,
    s: RecognitionSettings,
    origin: DetectionOrigin,
) -> int:
    lane = await _lane(session, ev.node_id)
    plate_norm = normalise_plate(ev.plate_norm or ev.plate_text)
    issues = [i.value for i in ev.plate_issues or []]
    readable = event_readable(plate_norm, ev.plate_conf, ev.plate_issues, s)
    needs_review = (
        ev.needs_review
        or plate_norm is None
        or not readable
        or class_needs_review(lane, ev.vehicle_class)
    )

    # An upload is not a vehicle the lot has seen: it stays out of the registry.
    vehicle_id = (
        None if origin is DetectionOrigin.UPLOAD else await _upsert_vehicle(session, ev, lane)
    )
    ps = ParkingSession(
        vehicle_id=vehicle_id,
        plate_in=plate_norm,
        plate_in_conf=ev.plate_conf,
        plate_in_original=plate_norm,
        plate_in_readable=readable,
        plate_in_issues=issues,
        plate_in_source=PlateSource.OCR if plate_norm else None,
        vehicle_class=lane,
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

    if not readable and not ev.sim:
        await raise_alert(
            session,
            AlertKind.ENTRY_PLATE_UNREADABLE,
            AlertSeverity.INFO,
            f"Entry plate unreadable on session {ps.id} at {ev.node_id}: "
            f"{', '.join(issues) or 'low confidence'}",
            entity="session",
            entity_id=str(ps.id),
        )

    # Capacity gate (doc 01 section 4.2 item 5), per class since plan 2b: refuse
    # entry rather than admit a vehicle that then circles the lot forever.
    if free_for_class(snapshot, lane) <= 0:
        ps.status = SessionStatus.ABANDONED
        await raise_alert(
            session,
            AlertKind.REJECTED_FULL,
            AlertSeverity.WARNING,
            _full_message(ev.node_id, lane),
            entity="session",
            entity_id=str(ps.id),
        )
        await session.commit()
        log.info("entry rejected, full", extra={"gate_id": ev.node_id})
        return ps.id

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
                "vehicle_class": _value(lane),
                "card_kind": None,
                "vehicle_type": ev.vehicle_type.value if ev.vehicle_type else None,
                "color_name": ev.color_name.value if ev.color_name else None,
                "color_hex": ev.color_hex,
                "image_ref": ev.image_ref,
                "needs_review": needs_review,
                "ts": _utc(ev.ts).isoformat(),
            },
        },
    )
    return ps.id


async def on_card_event(session: AsyncSession, ev: CardEvent, snapshot: dict) -> None:
    if ev.direction is Direction.ENTRY:
        await _bind_entry(session, ev, snapshot)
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


async def _bind_entry(session: AsyncSession, ev: CardEvent, snapshot: dict) -> None:
    lane = await _lane(session, ev.node_id)
    card = (
        await session.execute(select(Card).where(Card.uid == ev.card_uid))
    ).scalars().first()

    if card is not None and card.status in (CardStatus.BLOCKED, CardStatus.LOST):
        # A lost card is refused exactly as a blocked one, under the same reason
        # and alert kind, and keeps its lost mark (spec 2026-09-26 section 2.1).
        what = "Lost" if card.status is CardStatus.LOST else "Blocked"
        await _reject(
            session, ev, RejectReason.CARD_BLOCKED, AlertKind.CARD_BLOCKED,
            f"{what} card {ev.card_uid} presented at {ev.node_id}",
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

    if free_for_class(snapshot, lane) <= 0:
        await _reject(
            session, ev, RejectReason.LOT_FULL, AlertKind.REJECTED_FULL,
            _full_message(ev.node_id, lane),
        )
        return

    ps = await _find_pending(session, ev)
    if ps is None:
        # No capture matched - the plate pipeline may be down entirely. FR-1.5
        # still requires the driver to get in, so open a session with no plate.
        # The lane still gives it a class: a card event carries none.
        ps = ParkingSession(
            entry_gate=ev.node_id,
            vehicle_class=lane,
            status=SessionStatus.PENDING,
            needs_review=True,
            plate_in_readable=False,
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
        # An unknown UID is a guest card; registered tags come only from the
        # admin API (spec 2026-09-17 section 3.3).
        card = Card(uid=ev.card_uid, status=CardStatus.AVAILABLE)
        session.add(card)

    ps.card_uid = ev.card_uid
    ps.status = SessionStatus.OPEN
    ps.entry_ts = _utc(ev.ts)
    card.status = CardStatus.IN_USE

    # What the session remembers about its card (spec 2026-10-01 section 5.1).
    # The exit, the Review page and the history read these, never the card's
    # registration at that later moment.
    tag_plate = await _tag_plate(session, card)
    ps.card_kind = card.kind
    ps.tag_plate = tag_plate
    ps.tag_mismatch = tag_mismatch_at_entry(card.kind, tag_plate, ps.plate_in)
    if ps.tag_mismatch:
        # Flagged for review, and the barrier still opens (FR-1.5).
        ps.mismatch_flag = True
        ps.needs_review = True
        await raise_alert(
            session,
            AlertKind.TAG_VEHICLE_MISMATCH,
            AlertSeverity.WARNING,
            f"Registered tag {card.uid} belongs to {format_plate(tag_plate)} "
            f"but entered on {format_plate(ps.plate_in)} (session {ps.id})",
            "session",
            str(ps.id),
        )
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
                "vehicle_class": _value(ps.vehicle_class),
                "card_kind": _value(card.kind),
                "needs_review": ps.needs_review,
                "ts": _utc(ev.ts).isoformat(),
            },
        },
    )
    log.info("session open", extra={"session_id": ps.id, "card_uid": ev.card_uid})


async def _find_pending(session: AsyncSession, ev: CardEvent) -> ParkingSession | None:
    """Resolve which capture this tap belongs to, and lock it.

    The gate node cannot know the id the server minted, so session_id is honoured
    when present and otherwise the newest PENDING session at this gate inside the
    abandonment window is used. The row is locked, and once the lock is held it
    must still be PENDING (spec 2026-09-26 section 4.1): a capture sweep_abandoned
    or the reset retired a moment before is not bound. The newest-at-gate
    lookup then takes the next-newest PENDING capture at that gate inside the
    window, if one is left; otherwise the tap is treated as one with no capture.
    """
    if ev.session_id is not None:
        ps = (
            await session.execute(
                select(ParkingSession)
                .where(
                    ParkingSession.id == ev.session_id,
                    ParkingSession.status == SessionStatus.PENDING,
                )
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).scalars().first()
        if ps is not None:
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
            .with_for_update()
            .execution_options(populate_existing=True)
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
    # Locked, and checked again once the lock is held (spec 2026-09-26 section
    # 4.1): a session the sim sweep, the reset or an operator closed a moment
    # before is not returned, so it is never finalised twice.
    ps = (
        await session.execute(
            select(ParkingSession)
            .where(
                ParkingSession.card_uid == ev.card_uid,
                ParkingSession.status == SessionStatus.OPEN,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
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

    # The card facts the entry stored (spec 2026-10-01 section 5.1), not the
    # card's registration now.
    expected = exit_comparison_plate(ps.plate_in, ps.card_kind, ps.tag_plate)

    # FR-4.5 with decision B4: an exit plate that differs from the entry plate -
    # or, when no entry plate was read, from a registered tag's plate - holds the
    # barrier for a manual release. A missing plate on either side is an unknown,
    # not a mismatch: treating it as one would strand every driver whenever a
    # camera is dirty.
    if exit_mismatch(expected, ps.plate_out):
        ps.mismatch_flag = True
        ps.needs_review = True
        source = "entered as" if ps.plate_in else "its tag is registered to"
        await raise_alert(
            session,
            AlertKind.PLATE_MISMATCH,
            AlertSeverity.CRITICAL,
            f"Plate mismatch on session {ps.id}: {source} {format_plate(expected)}, "
            f"leaving as {format_plate(ps.plate_out)}",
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
                    "expected_plate": format_plate(expected),
                    "plate_out": format_plate(ps.plate_out),
                    "vehicle_class": _value(ps.vehicle_class),
                    "card_kind": _value(ps.card_kind),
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
    *,
    charge: bool = True,
) -> None:
    """Close a session: duration, fee, card released. Shared by the normal exit
    path, the operator's manual release and force-close, and the sweep for
    simulated sessions left open, which charges nothing (charge=False)."""
    entry = _utc(ps.entry_ts or ps.created_at)
    duration = max(0, int((at - entry).total_seconds()))
    ps.exit_ts = at
    ps.duration_s = duration
    ps.status = status

    if charge:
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
                "vehicle_class": _value(ps.vehicle_class),
                "card_kind": _value(ps.card_kind),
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
    One UPDATE, which checks the status itself (spec 2026-09-26 section 4.1): a
    session an entry bound a moment before is left alone.
    """
    cutoff = datetime.now(UTC) - timedelta(seconds=settings.pending_session_timeout_s)
    stale = (
        await session.execute(
            update(ParkingSession)
            .where(
                ParkingSession.status == SessionStatus.PENDING,
                ParkingSession.created_at < cutoff,
            )
            .values(status=SessionStatus.ABANDONED)
            .returning(ParkingSession.id)
            .execution_options(synchronize_session=False)
        )
    ).scalars().all()
    for session_id in stale:
        await raise_alert(
            session,
            AlertKind.SESSION_ABANDONED,
            AlertSeverity.INFO,
            f"Session {session_id} abandoned: no card presented within "
            f"{settings.pending_session_timeout_s} s",
            "session",
            str(session_id),
        )
    await session.commit()
    if stale:
        log.info("abandoned sessions swept", extra={"count": len(stale)})
    return len(stale)


class SimRetirement(NamedTuple):
    """What retire_sim_sessions did. `failed` sessions are left OPEN for the
    hourly sweep."""

    closed: int
    abandoned: int
    failed: int


#: What the reset's route hands retire_sim_sessions: it adds the sim.reset audit
#: row, given its detail, to the session's current transaction.
AuditStep = Callable[[dict], Awaitable[None]]


async def _open_sim_ids(session: AsyncSession, entered_before: datetime | None) -> list[int]:
    """The OPEN simulated sessions' ids, in id order; with entered_before, only
    those that entered before it."""
    query = select(ParkingSession.id).where(
        ParkingSession.status == SessionStatus.OPEN,
        ParkingSession.sim.is_(True),
    )
    if entered_before is not None:
        query = query.where(ParkingSession.entry_ts < entered_before)
    return list((await session.execute(query.order_by(ParkingSession.id))).scalars().all())


async def _close_sim_sessions(session: AsyncSession, ids: list[int]) -> tuple[int, int]:
    """Close these simulated sessions the way an operator's force-close does,
    with no fee: nobody knows when the vehicle left (spec 2026-09-17 section
    3.5). Shared by the hourly sweep and the mock's startup reset (spec
    2026-09-18 section 3.4).

    One session at a time, in id order: each row is locked and checked again,
    and finalise commits it on its own. A row another transaction holds fails
    after the lock timeout (DB_LOCK_TIMEOUT_MS) instead of hanging the loop. A
    session that fails is counted and logged, then rolled back - logged first,
    so its id survives a rollback that fails too (spec 2026-09-26 section 4.3)
    - and the rest still close. Returns (closed, failed).
    """
    now = datetime.now(UTC)
    closed = failed = 0
    for session_id in ids:
        try:
            ps = (
                await session.execute(
                    select(ParkingSession)
                    .where(
                        ParkingSession.id == session_id,
                        ParkingSession.status == SessionStatus.OPEN,
                    )
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
            ).scalars().first()
            if ps is None:
                continue  # a real exit closed it after the ids were read
            await linker.on_session_closed(session, ps)
            await finalise(session, ps, now, SessionStatus.FORCE_CLOSED, charge=False)
            closed += 1
        except Exception:
            failed += 1
            log.exception(
                "could not close a simulated session", extra={"session_id": session_id}
            )
            await session.rollback()
    return closed, failed


async def _close_open_sim_sessions(
    session: AsyncSession, entered_before: datetime | None
) -> tuple[int, int]:
    """Close the OPEN simulated sessions that entered before entered_before,
    every one when it is None. Returns (closed, failed)."""
    return await _close_sim_sessions(session, await _open_sim_ids(session, entered_before))


async def sweep_open_sim_sessions(session: AsyncSession) -> int:
    """Spec 2026-09-17 section 3.5: close simulated sessions whose vehicle is gone.

    A held exit released from the Gates card, a mock that gave up on a hold, or a
    mock restart whose startup reset was off or failed (spec 2026-09-18) leaves
    the session OPEN. Unattended, sweep_cards_not_returned would then block each
    of those cards a day later. Only sessions older than sim_open_session_max_h
    close here; real sessions (sim = false) are never touched.
    """
    cutoff = datetime.now(UTC) - timedelta(hours=settings.sim_open_session_max_h)
    closed, failed = await _close_open_sim_sessions(session, entered_before=cutoff)
    if failed:
        # The job itself succeeds, so scheduler._guarded never escalates: say it here.
        log.warning("open simulated sessions closed", extra={"count": closed, "failed": failed})
    elif closed:
        log.info("open simulated sessions closed", extra={"count": closed, "failed": failed})
    return closed


async def retire_sim_sessions(
    session: AsyncSession, audit_step: AuditStep | None = None
) -> SimRetirement:
    """Spec 2026-09-18 section 3.3, in the order of spec 2026-09-26 section 4.2:
    retire every simulated session a simulator left behind. The mock asks for
    this at startup, before its first journey.

    First, one transaction: the PENDING simulated sessions become abandoned
    (without the alert sweep_abandoned would raise), the OPEN ones are listed,
    and audit_step - the route's sim.reset audit row - is given
    {"abandoned", "to_close"}. It commits before any session is closed, so the
    audit row cannot go missing, and a session created after it - by a new mock
    run, if this reset answers late - is never touched. Then each listed
    session closes as the sweep closes it: force_closed, no fee, card released,
    no alert. Real sessions (sim = false) are never touched.
    """
    abandoned = (
        await session.execute(
            update(ParkingSession)
            .where(
                ParkingSession.status == SessionStatus.PENDING,
                ParkingSession.sim.is_(True),
            )
            .values(status=SessionStatus.ABANDONED)
            .returning(ParkingSession.id)
            .execution_options(synchronize_session=False)
        )
    ).scalars().all()
    ids = await _open_sim_ids(session, entered_before=None)
    if audit_step is not None:
        await audit_step({"abandoned": len(abandoned), "to_close": len(ids)})
    await session.commit()
    closed, failed = await _close_sim_sessions(session, ids)
    return SimRetirement(closed=closed, abandoned=len(abandoned), failed=failed)


async def sweep_cards_not_returned(session: AsyncSession) -> int:
    """FR-2.4: an OPEN session older than 24 h means the card never came back.

    Spec 2026-09-26 section 2.2 (decision D2):
      * a guest card is blocked, with a warning
      * a registered tag is permanent, and is never blocked - finalise never
        unblocks a card, so blocking one would refuse its own vehicle at the
        next entry - but gets one warning per session
      * a card an operator has already taken out of service (blocked or lost)
        is left as they left it

    The overdue sessions are locked, so a session an exit closed a moment
    before is not returned, and its card is left alone (section 4.1). Returns
    the number of alerts raised.
    """
    cutoff = datetime.now(UTC) - timedelta(hours=settings.card_not_returned_after_h)
    overdue = (
        await session.execute(
            select(ParkingSession)
            .where(
                ParkingSession.status == SessionStatus.OPEN,
                ParkingSession.entry_ts < cutoff,
            )
            .order_by(ParkingSession.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalars().all()

    hours = settings.card_not_returned_after_h
    count = 0
    for ps in overdue:
        if not ps.card_uid:
            continue
        card = await session.get(Card, ps.card_uid)
        if card is None or card.status in (CardStatus.BLOCKED, CardStatus.LOST):
            continue
        if card.kind is CardKind.REGISTERED:
            if await _not_returned_alert_raised(session, card.uid, ps.entry_ts):
                continue
            message = (
                f"Registered tag {card.uid} has been inside for more than {hours} h "
                f"(session {ps.id}); the tag stays active"
            )
        else:
            card.status = CardStatus.BLOCKED
            card.blocked_reason = f"Not returned; session {ps.id} open since {ps.entry_ts}"
            message = f"Card {card.uid} not returned after {hours} h (session {ps.id})"
        await raise_alert(
            session, AlertKind.CARD_NOT_RETURNED, AlertSeverity.WARNING,
            message, "card", card.uid,
        )
        count += 1
    # Always: the commit also releases the rows' locks.
    await session.commit()
    return count


async def _not_returned_alert_raised(session: AsyncSession, uid: str, since: datetime) -> bool:
    """Whether this card already has a not-returned alert dated at or after
    `since`, the entry of its open session. The alerts table is the marker that
    keeps a registered tag to one warning per session (spec 2026-09-26 section
    2.2), so no column is needed."""
    query = (
        select(Alert.id)
        .where(
            Alert.kind == AlertKind.CARD_NOT_RETURNED,
            Alert.entity == "card",
            Alert.entity_id == uid,
            Alert.ts >= since,
        )
        .limit(1)
    )
    return (await session.execute(query)).first() is not None
