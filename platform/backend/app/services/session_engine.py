"""Session lifecycle - doc 01 sections 4.4, 4.5 and 5.1.

    NONE --create--> PENDING --bind card--> OPEN --exit+card--> CLOSED
                        |                     |
                 60 s timeout          operator force-close
                        v                     v
                    ABANDONED           FORCE_CLOSED

Two rules dominate this file:

  * A model must never gate the barrier (FR-1.5). Every path where inference
    failed still ends with the arm going up and needs_review set. Since plan 4d
    a plate that was captured but cannot be read holds the exit (R4), while no
    capture at all still opens it (R9), unless another vehicle is held at that gate
    and no guard has answered for it (plan 5c); spec 2026-11-24 section 6.6. Since plan
    5a two more things hold it (spec 2026-12-23 section 5.4): a vehicle that is
    clearly different, though never a comparison that could not be made; and a
    plate that is already inside, with a capture or without one.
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
    AppearanceVerdict,
    CardKind,
    CardStatus,
    DetectionOrigin,
    Direction,
    ExitHoldReason,
    ExitVerdict,
    GateAction,
    PlateIssue,
    PlateSource,
    RejectReason,
    SessionStatus,
    VehicleClass,
)
from sp_schemas.ids import uuid7
from sp_schemas.mqtt import CardEvent, GateCommand, GateEvent
from sp_schemas.plate import format_plate, normalise_plate, plates_match
from sp_schemas.recognition import AnalyzeResult, RecognitionSettings
from sqlalchemy import Select, String, and_, case, cast, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..core import bus
from ..core.mqtt import mqtt
from ..models import (
    Alert,
    Card,
    Detection,
    FeePolicy,
    Node,
    ParkingSession,
    Recognition,
    User,
    Vehicle,
)
from . import duplicate_plates, linker, recognition_settings
from .alerts import list_message, raise_alert
from .fee import choose_policy, compute_fee
from .recognition_rules import (
    VehicleComparison,
    compare_attributes,
    compare_vehicles,
    entry_facts,
    event_readable,
)
from .recognition_store import gate_choice
from .session_rules import (
    PREVIOUS_VEHICLE_S,
    ExitDecision,
    ExitFacts,
    class_needs_review,
    exit_decision,
    expected_exit_plate,
    free_for_class,
    lane_class,
    previous_vehicles_photo,
    sends_images,
    tag_mismatch_at_entry,
    typed_plate_readable,
    unreadable_streak,
)

log = logging.getLogger(__name__)

ONE_PHOTO_REASON = "Only one side has a photo; the vehicles were not compared."
BAD_PHOTO_REASON = "A stored photo could not be compared."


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


async def _sends_photos(session: AsyncSession, gate_id: str) -> bool:
    """Whether this gate's camera sends photos to the platform (plan 5b)."""
    node = await session.get(Node, gate_id)
    return node is not None and sends_images(node.config)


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

    Photos of two gates are handled at the same time (plan 5b), so another entry
    can create the same plate after it was looked for: the insert then does
    nothing, and this entry counts as a further visit.
    """
    plate_norm = normalise_plate(ev.plate_norm or ev.plate_text)
    if not plate_norm:
        return None

    now = _utc(ev.ts)
    by_plate = select(Vehicle).where(Vehicle.plate_norm == plate_norm)
    vehicle = (await session.execute(by_plate)).scalars().first()

    if vehicle is None:
        created = await session.execute(
            pg_insert(Vehicle.__table__)
            .values(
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
            .on_conflict_do_nothing(index_elements=["plate_norm"])
            .returning(Vehicle.__table__.c.id)
        )
        vehicle_id = created.scalar_one_or_none()
        if vehicle_id is not None:
            return vehicle_id
        vehicle = (await session.execute(by_plate)).scalars().one()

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
    else None (a duplicate event, an exit, or a second photo of the vehicle that just went in)."""
    fresh = await record_detection(session, ev, origin=origin, recognition_id=recognition_id)
    if not fresh:
        log.info("duplicate gate event dropped", extra={"event_id": str(ev.event_id)})
        return None

    settings_ = await recognition_settings.load(session)
    await _check_unreadable_streak(session, ev.node_id, settings_)
    # A camera capture the node could judge ends the gate's outage (R9); an upload is not
    # the camera.
    if origin is DetectionOrigin.CAMERA and _captured(ev.plate_issues):
        await _end_outage(session, ev.node_id, _OUTAGE_ALERT[ev.direction])

    if ev.direction is Direction.EXIT:
        # The exit flow is driven by the card, not by the plate. The detection is
        # persisted above and looked up when the driver taps.
        await session.commit()
        return None

    return await _create_pending(session, ev, snapshot, settings_, origin, recognition_id)


#: The alert that says a gate's camera gives nothing to judge, by the gate's direction.
_OUTAGE_ALERT = {
    Direction.ENTRY: AlertKind.ENTRY_CAMERA_OUTAGE,
    Direction.EXIT: AlertKind.EXIT_CAMERA_OUTAGE,
}


def _captured(issues: list | None) -> bool:
    """A capture that can be judged: the node's inference ran (spec 6.6, R9). Stored issues are
    strings, which compare equal to their PlateIssue."""
    return PlateIssue.INFERENCE_FAILED not in (issues or [])


async def _gate_alert_open(session: AsyncSession, kind: AlertKind, gate_id: str) -> bool:
    """Whether this gate already has an unacknowledged alert of this kind."""
    query = select(Alert.id).where(
        Alert.kind == kind,
        Alert.entity == "gate",
        Alert.entity_id == gate_id,
        Alert.acknowledged_at.is_(None),
    )
    return (await session.execute(query.limit(1))).first() is not None


async def _check_unreadable_streak(
    session: AsyncSession, gate_id: str, s: RecognitionSettings
) -> None:
    """Raise gate_unreadable_streak when the gate's newest camera captures trip the rule
    (decision 7), unless one is still unacknowledged for this gate. Uploads are left out
    (ruling R5): the streak tells staff to check a camera, and an upload is not the camera."""
    det = Detection.__table__.c
    rows = (
        await session.execute(
            select(det.plate_norm, det.plate_conf, det.plate_issues)
            .where(det.gate_id == gate_id, det.origin == DetectionOrigin.CAMERA)
            .order_by(det.ts.desc())
            .limit(s.streak_window)
        )
    ).all()
    unreadable = [not event_readable(r.plate_norm, r.plate_conf, r.plate_issues, s) for r in rows]
    if not unreadable_streak(unreadable, s.streak_consecutive, s.streak_window, s.streak_share):
        return
    if await _gate_alert_open(session, AlertKind.GATE_UNREADABLE_STREAK, gate_id):
        return
    await raise_alert(
        session,
        AlertKind.GATE_UNREADABLE_STREAK,
        AlertSeverity.WARNING,
        f"Gate {gate_id} is failing to read plates: its recent captures were unreadable",
        entity="gate",
        entity_id=gate_id,
    )


async def _last_in(
    session: AsyncSession, gate_id: str, at: datetime, sim: bool
) -> ParkingSession | None:
    """The newest vehicle that went in through this gate, is still inside and did so no longer
    than PREVIOUS_VEHICLE_S before `at`. Real or simulated as `sim` says: an upload is not the
    vehicle that stood at the gate."""
    query = (
        select(ParkingSession)
        .where(
            ParkingSession.status == SessionStatus.OPEN,
            ParkingSession.entry_gate == gate_id,
            ParkingSession.sim == sim,
            ParkingSession.entry_ts >= at - timedelta(seconds=PREVIOUS_VEHICLE_S),
        )
        .order_by(ParkingSession.entry_ts.desc())
        .limit(1)
    )
    return (await session.execute(query)).scalars().first()


async def _may_be_the_last_ones(session: AsyncSession, photo: ParkingSession) -> bool:
    """Whether the photo of this waiting session may be of the vehicle that went in before (plan
    5c). It may when it began no later than the grace after that one's tap, whatever plate it
    shows: it can be that one's own late photo, or a misread second one. A later photo may when the
    two plates were not both read, or are the same."""
    last = await _last_in(session, photo.entry_gate, photo.created_at, photo.sim)
    if last is None:
        return False
    if photo.created_at <= last.entry_ts + timedelta(seconds=settings.gate_capture_grace_s):
        return True
    same = previous_vehicles_photo(
        photo.plate_in, photo.plate_in_readable, last.plate_in, last.plate_in_readable
    )
    return same is not False


async def _create_pending(
    session: AsyncSession,
    ev: GateEvent,
    snapshot: dict,
    s: RecognitionSettings,
    origin: DetectionOrigin,
    recognition_id: int | None,
) -> int | None:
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

    # Plan 5c: a camera that fires again for the vehicle that just went in makes no session, or
    # its plate would go to the next one. The photo itself stays in the history.
    if origin is DetectionOrigin.CAMERA and recognition_id is not None:
        last = await _last_in(session, ev.node_id, _utc(ev.ts), ev.sim)
        if last is not None and previous_vehicles_photo(
            plate_norm, readable, last.plate_in, last.plate_in_readable
        ):
            await session.commit()
            log.info(
                "second photo of the vehicle that went in",
                extra={"gate_id": ev.node_id, "session_id": last.id},
            )
            return None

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


#: A card with one of these marks opens no entry.
_REFUSED_CARDS = (CardStatus.BLOCKED, CardStatus.LOST)


async def _inside_on(session: AsyncSession, card_uid: str) -> int | None:
    """The id of the open session this card is bound to."""
    query = select(ParkingSession.id).where(
        ParkingSession.card_uid == card_uid, ParkingSession.status == SessionStatus.OPEN
    )
    return (await session.execute(query)).scalars().first()


async def _bind_entry(session: AsyncSession, ev: CardEvent, snapshot: dict) -> None:
    lane = await _lane(session, ev.node_id)
    card = (
        await session.execute(select(Card).where(Card.uid == ev.card_uid))
    ).scalars().first()

    if card is not None and card.status in _REFUSED_CARDS:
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
    duplicate = await _inside_on(session, ev.card_uid)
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
    # An upload is not the camera's photo of a real vehicle.
    photographed = ps is not None and ps.sim == ev.sim and _captured(ps.plate_in_issues)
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

    if await _sends_photos(session, ev.node_id):
        await _retire_older_captures(session, ev, ps)
        if not photographed:
            await _entry_outage(session, ev, ps.id)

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

    # A plate that is already inside is reported and never keeps the entry closed (spec
    # 2026-12-23 section 5.5). The savepoint keeps a database error in the check, a lock
    # timeout included, from undoing the entry itself, which is flushed before it.
    await session.flush()
    session_id = ps.id
    try:
        async with session.begin_nested():
            s = await recognition_settings.load(session)
            others = await duplicate_plates.check(session, ps, s)
    except Exception:
        log.exception("could not check for a duplicate plate", extra={"session_id": session_id})
        others = []
        # The rollback expired what the check had touched: ps cannot be read before this.
        await session.refresh(ps)
        await session.refresh(card)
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
    if others:
        await duplicate_plates.announce(ps, s, others, _utc(ev.ts))
    log.info("session open", extra={"session_id": ps.id, "card_uid": ev.card_uid})


async def _find_pending(
    session: AsyncSession, ev: CardEvent, *, lock: bool = True
) -> ParkingSession | None:
    """Resolve which capture this tap belongs to, and lock it. Without `lock` it is only looked
    at: the question whether to wait for a photo is asked about the one that would be bound.

    The gate node cannot know the id the server minted, so session_id is honoured
    when present and otherwise the newest PENDING session at this gate inside the
    abandonment window is used. The row is locked, and once the lock is held it
    must still be PENDING (spec 2026-09-26 section 4.1): a capture sweep_abandoned
    or the reset retired a moment before is not bound. The newest-at-gate
    lookup then takes the next-newest PENDING capture at that gate inside the
    window, if one is left; otherwise the tap is treated as one with no capture.
    A capture real or simulated as the tap is comes before a newer one that is not (plan 5c).
    One that was not analysed gives way to the good one before it (_good_photo_before).
    """

    async def first(query: Select[tuple[ParkingSession]]) -> ParkingSession | None:
        if lock:
            query = query.with_for_update()
        query = query.execution_options(populate_existing=True)
        return (await session.execute(query)).scalars().first()

    waiting = select(ParkingSession).where(ParkingSession.status == SessionStatus.PENDING)
    if ev.session_id is not None:
        ps = await first(waiting.where(ParkingSession.id == ev.session_id))
        if ps is not None:
            return ps

    cutoff = _utc(ev.ts) - timedelta(seconds=settings.pending_session_timeout_s)
    newest = (
        waiting.where(ParkingSession.entry_gate == ev.node_id, ParkingSession.created_at >= cutoff)
        .order_by((ParkingSession.sim == ev.sim).desc(), ParkingSession.created_at.desc())
        .limit(1)
    )
    good = await _good_photo_before(session, ev, newest)
    if good is not None:
        ps = await first(waiting.where(ParkingSession.id == good))
        if ps is not None:
            return ps
    return await first(newest)


#: In a query: the photo of this session was not analysed, and no plate was typed for it. Staff can
#: type one before the tap, and it then counts as read (NULL: nothing is known, so not read).
_ENTRY_FAILED = and_(
    ParkingSession.plate_in_issues.contains([PlateIssue.INFERENCE_FAILED.value]),
    ParkingSession.plate_in_readable.is_not(True),
)


async def _good_photo_before(
    session: AsyncSession, ev: CardEvent, newest: Select[tuple[ParkingSession]]
) -> int | None:
    """Plan 5c: a photo that was not analysed does not hide the good one taken before it, as at the
    exit. When the `newest` that waits is such a one, this is the session of the newest that was
    analysed, if that is certainly not of the vehicle that went in before; else None. A plate that
    staff typed for such a photo makes it a good one (_ENTRY_FAILED).

    Nothing is locked here. Locking the one and then the other could deadlock with
    sweep_abandoned, which locks several in another order."""
    if not await _sends_photos(session, ev.node_id):
        return None
    latest = (await session.execute(newest)).scalars().first()
    if latest is None or _captured(latest.plate_in_issues):
        return None
    analysed = newest.where(ParkingSession.sim == ev.sim, _ENTRY_FAILED.is_not(True))
    good = (await session.execute(analysed)).scalars().first()
    if good is None or await _may_be_the_last_ones(session, good):
        return None
    return good.id


async def _retire_older_captures(
    session: AsyncSession, ev: CardEvent, ps: ParkingSession
) -> None:
    """Plan 5c: the photos that waited at this gate before the one that opens are of the same
    vehicle, and so is a newer one with the same plate, both read: a tap can name an older
    session. So is a newer one from before the tap that was not analysed (_good_photo_before).
    Their sessions are abandoned without an alert, so none is left for the next one.
    Only those real or simulated as the tap is: a simulated tap or an upload is not the vehicle
    at the gate.

    A row that is locked is skipped, not waited for: sweep_abandoned or an edit by staff holds
    it. Waiting could deadlock with the sweep, which holds several in another order, and lose
    this tap. A skipped one stays PENDING until the sweep or the next tap."""
    same_vehicle = or_(
        ParkingSession.created_at <= ps.created_at,
        and_(_ENTRY_FAILED, ParkingSession.created_at < _utc(ev.ts)),
    )
    if ps.plate_in and ps.plate_in_readable:
        same_vehicle = or_(
            same_vehicle,
            and_(ParkingSession.plate_in_readable, ParkingSession.plate_in == ps.plate_in),
        )
    others = (
        select(ParkingSession.id)
        .where(
            ParkingSession.status == SessionStatus.PENDING,
            ParkingSession.entry_gate == ev.node_id,
            ParkingSession.sim == ev.sim,
            same_vehicle,
            ParkingSession.id != ps.id,
        )
        .with_for_update(skip_locked=True)
    )
    await session.execute(
        update(ParkingSession)
        .where(ParkingSession.id.in_(others))
        .values(status=SessionStatus.ABANDONED)
        .execution_options(synchronize_session=False)
    )


#: How long before the tap a capture can be of the car at the exit arm.
EXIT_LOOKBACK = timedelta(seconds=120)

#: In a query: the capture was not analysed, the opposite of _captured().
_FAILED = Detection.plate_issues.contains([PlateIssue.INFERENCE_FAILED.value])


async def _exit_detections(session: AsyncSession, ev: CardEvent) -> Select[tuple[Detection]]:
    """The captures that can be of the car currently at the exit arm, the latest first. But one
    that came after the tap and was not analysed is the last choice: a vehicle held on what was
    seen must not leave as an outage because the next photo failed.

    At a gate whose camera sends photos, the newest one that belongs to nobody is of that car
    however old it is (spec 2026-12-23 section 17): its driver looks for the card, or waits for
    the photo to be forgotten. EXIT_LOOKBACK then counts from that photo, not from the tap. Only
    the newest: once a vehicle has left on it, the next one has none, and what lies behind it is
    left over.

    Looked up from the detections hypertable rather than held in memory, so a
    backend restart between the capture and the card tap does not lose it.
    """
    at = since = _utc(ev.ts)
    here = (Detection.gate_id == ev.node_id, Detection.direction == Direction.EXIT.value)
    cameras = and_(Detection.origin == DetectionOrigin.CAMERA, Detection.sim == ev.sim)
    failed_later = and_(Detection.ts > at, _FAILED)
    if await _sends_photos(session, ev.node_id):
        photos = select(Detection.ts, Detection.session_id).where(
            *here, cameras, failed_later.is_not(True)
        )
        newest = (await session.execute(photos.order_by(Detection.ts.desc()).limit(1))).first()
        if newest is not None and newest.session_id is None:
            since = min(at, newest.ts)
    return (
        select(Detection)
        .where(
            *here,
            # A capture already linked belongs to an earlier car: a car with no capture of
            # its own is an outage (R9), not judged on the previous car's.
            Detection.session_id.is_(None),
            Detection.ts >= since - EXIT_LOOKBACK,
            # An upload or a simulated photo does not stand in for the camera's for longer.
            or_(cameras, Detection.ts >= at - EXIT_LOOKBACK),
            Detection.ts <= at + timedelta(seconds=30),
        )
        .order_by(case((failed_later, 1), else_=0), Detection.ts.desc())
    )


async def _judged_detection(
    session: AsyncSession, ps: ParkingSession, ev: CardEvent, s: RecognitionSettings
) -> Detection | None:
    """The capture this session's exit is judged on, None with none there. The question whether
    a better one is still to come is asked about the same one.

    It is the latest. When that was not analysed, the newest that was stands in for it if it
    shows the plate this card expects: a failed photo must not hide the car that was seen just
    before it. One with another plate or none stands in for nothing, for it may be of the vehicle
    before. Nor is an older one looked for behind it: the car that was seen last is not that one.
    """
    captures = await _exit_detections(session, ev)
    latest = (await session.execute(captures.limit(1))).scalars().first()
    if latest is None or _captured(latest.plate_issues):
        return latest
    query = captures.where(_FAILED.is_not(True)).limit(1)
    analysed = (await session.execute(query)).scalars().first()
    if analysed is not None and _shows_plate(analysed, expected_exit_plate(entry_facts(ps, s)), s):
        return analysed
    return latest


def _shows_plate(detection: Detection, expected: str | None, s: RecognitionSettings) -> bool:
    """Whether this capture shows the expected plate, read well enough to trust."""
    seen = _exit_facts(detection, s)
    return expected is not None and seen.readable and plates_match(expected, seen.plate)


async def capture_expected(session: AsyncSession, ev: CardEvent) -> bool:
    """Whether the photo of the vehicle at this gate is still to come (plan 5b, at an entry since
    plan 5c): the gate has a camera that sends photos, and a newer one could still change what the
    tap leads to. At an exit that is the decision, at an entry the photo and the plate the session
    keeps. Not while the gate has an open outage alert of its direction: a dead camera makes one
    vehicle wait, not every one. During an unanswered hold a tap at the exit without a photo is
    refused and raises no such alert, so each waits.

    A full lot is not looked for here: at an entry the caller asks about it when this says yes."""
    if not await _sends_photos(session, ev.node_id):
        return False
    entry = ev.direction is Direction.ENTRY
    could_change = _entry_photo_could_change if entry else _exit_photo_could_change
    if not await could_change(session, ev):
        return False
    return not await _gate_alert_open(session, _OUTAGE_ALERT[ev.direction], ev.node_id)


async def no_free_bay(session: AsyncSession, gate_id: str, snapshot: dict) -> bool:
    """Whether this entry refuses every vehicle now: its lane's class has no free bay."""
    return free_for_class(snapshot, await _lane(session, gate_id)) <= 0


async def _entry_photo_could_change(session: AsyncSession, ev: CardEvent) -> bool:
    """Whether a newer photo could change what this tap at an entry leads to. Never for a card that
    is refused whatever the photo shows, nor for a tap that names its photo's session. For any
    other, always while no photo waits there. One that is not real or simulated as the tap is does
    not count: it is an upload, say, and the tap takes it only when its own photo does not come.

    With one there, it could when that one may be of the vehicle that went in before. That it was
    not analysed is no reason by itself. One that began after the tap is of the vehicle that
    tapped."""
    marked = select(Card.uid).where(Card.uid == ev.card_uid, Card.status.in_(_REFUSED_CARDS))
    if (await session.execute(marked)).first() is not None:
        return False
    if await _inside_on(session, ev.card_uid) is not None:
        return False
    pending = await _find_pending(session, ev, lock=False)
    if pending is None:
        return True
    if pending.id == ev.session_id:
        return False
    if pending.sim != ev.sim:
        return True
    if pending.created_at >= _utc(ev.ts):
        return False
    return await _may_be_the_last_ones(session, pending)


async def _exit_photo_could_change(session: AsyncSession, ev: CardEvent) -> bool:
    """The same at an exit. Never for a held vehicle, which only a release lets out. For any other
    card, always while there is none.

    With one there, it could when that one was not analysed, or may be of the vehicle before: it
    does not show the plate this card's exit expects. Nothing tells that from the wrong vehicle,
    so it is never put aside: it only gives a newer photo time to come. A card with no open
    session is refused whatever the photo shows."""
    query = select(ParkingSession).where(
        ParkingSession.card_uid == ev.card_uid, ParkingSession.status == SessionStatus.OPEN
    )
    ps = (await session.execute(query)).scalars().first()
    if ps is None:
        captures = await _exit_detections(session, ev)
        return (await session.execute(captures.limit(1))).first() is None
    if is_held(ps):
        return False
    s = await recognition_settings.load(session)
    detection = await _judged_detection(session, ps, ev, s)
    if detection is None or not _captured(detection.plate_issues):
        return True
    expected = expected_exit_plate(entry_facts(ps, s))
    return expected is not None and not _shows_plate(detection, expected, s)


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

    if ps.exit_hold_reason is not None:
        # Only a release opens a held barrier (spec 2026-11-24 section 6.6): another
        # tap does not decide again, even after a capture that would now pass.
        await session.commit()  # releases the row lock
        log.info("exit tap on a held session, still held", extra={"session_id": ps.id})
        return

    now = _utc(ev.ts)
    s = await recognition_settings.load(session)
    detection = await _judged_detection(session, ps, ev, s)
    exit_facts = _exit_facts(detection, s)
    # Plan 5c: with no photo, nobody can tell that this card is not opening for the vehicle held
    # at the arm. Refused before anything is written to the session or to the capture.
    if not exit_facts.captured:
        held = await _unanswered_hold(session, ev.node_id, sim=ps.sim)
        if held is not None:
            await _reject(
                session, ev, RejectReason.VEHICLE_HELD, AlertKind.CARD_WHILE_HELD,
                f"Card {ev.card_uid} (session {ps.id}) was tapped at {ev.node_id} without a "
                f"photo while session {held} is held there. The barrier stays closed until a "
                f"guard answers for session {held}.",
            )
            return
    if detection is not None:
        ps.plate_out = detection.plate_norm
        ps.plate_out_conf = detection.plate_conf
        ps.plate_out_issues = list(detection.plate_issues or [])
        ps.image_out_ref = detection.image_ref
        detection.session_id = ps.id

    ps.exit_gate = ev.node_id

    # Spec 6.6's table (exit_decision): the plates, a plate that is already inside
    # and a clearly different vehicle hold the barrier, and a missing capture opens
    # it (FR-1.5). The entry side is what the entry stored, card facts included
    # (spec 2026-10-01 section 5.1), not the card's registration now.
    looks = await _appearance(session, ps, detection, s)
    others = await duplicate_plates.blocking(session, ps.id)
    decision = exit_decision(
        entry_facts(ps, s), exit_facts, looks.verdict, duplicate=bool(others)
    )
    ps.plate_out_readable = exit_facts.readable if exit_facts.captured else None
    ps.exit_capture_missing = decision.capture_missing
    # Stored whichever row decides, so the guard sees everything found (spec 5 section 5.4).
    ps.appearance_verdict, ps.appearance_score = looks.verdict, looks.similarity
    ps.appearance_reasons = list(looks.reasons)

    if not decision.open:
        await _hold(session, ps, decision, now, others, detection)
        return

    if decision.needs_review:
        ps.needs_review = True
    if decision.capture_missing:
        await _outage(session, ps, decision)
    elif decision.alert is not None:
        kind, severity = decision.alert
        if kind is AlertKind.APPEARANCE_MISMATCH:
            opened = (
                f"Exit opened on session {ps.id} at {ps.exit_gate}: the vehicles may be different."
            )
            message = " ".join([opened, *ps.appearance_reasons])
        else:
            message = f"Exit opened on session {ps.id} at {ps.exit_gate} ({kind.value})"
        await raise_alert(session, kind, severity, message, "session", str(ps.id))
    await finalise(session, ps, now, SessionStatus.CLOSED)
    await send_gate_command(ev.node_id, GateAction.OPEN, "session_closed", ps.id)


#: The alerts a hold raises (exit_decision), one for each ExitHoldReason.
_HOLD_ALERTS = (
    AlertKind.PLATE_MISMATCH,
    AlertKind.PLATE_UNREADABLE,
    AlertKind.APPEARANCE_MISMATCH,
    AlertKind.DUPLICATE_PLATE,
)


async def _unanswered_hold(session: AsyncSession, gate_id: str, *, sim: bool) -> int | None:
    """The oldest session held at this exit that no guard has answered for, None with none. An
    answer counts only when it was given after the hold began: a vehicle marked wrong while it was
    still parked has its verdict before any guard saw it at the arm. A hold began with its alert,
    the only critical one on a session. A simulated hold counts for simulated taps only, and a
    real one for real taps: no real vehicle stands behind a simulated one."""
    held_after_the_answer = (
        select(Alert.id)
        .where(
            Alert.entity == "session",
            Alert.entity_id == cast(ParkingSession.id, String),
            Alert.severity == AlertSeverity.CRITICAL,
            Alert.kind.in_(_HOLD_ALERTS),
            Alert.ts > ParkingSession.exit_verdict_at,
        )
        .exists()
    )
    query = select(ParkingSession.id).where(
        ParkingSession.exit_gate == gate_id,
        ParkingSession.status == SessionStatus.OPEN,
        ParkingSession.exit_hold_reason.is_not(None),
        or_(ParkingSession.exit_verdict.is_(None), held_after_the_answer),
        ParkingSession.sim.is_(sim),
    )
    return (await session.execute(query.order_by(ParkingSession.id).limit(1))).scalar_one_or_none()


def _exit_facts(detection: Detection | None, s: RecognitionSettings) -> ExitFacts:
    """The exit side: no detection in the window, or one whose inference failed, is no
    capture (R9); otherwise the stored read, judged by spec 6.3's rule."""
    if detection is None:
        return ExitFacts(captured=False, plate=None, readable=False)
    return ExitFacts(
        captured=_captured(detection.plate_issues),
        plate=detection.plate_norm,
        readable=event_readable(
            detection.plate_norm, detection.plate_conf, detection.plate_issues, s
        ),
    )


async def _appearance(
    session: AsyncSession, ps: ParkingSession, detection: Detection | None, s: RecognitionSettings
) -> VehicleComparison:
    """Whether the vehicle leaving is the one that entered (spec 2026-12-23 section 5.3): by the
    vehicle each gate chose in its photo, or with a photo on neither side by the types and
    colours in the two events.

    Unknown opens the barrier, so a stored photo that cannot be compared gives unknown instead of
    an error that would leave the arm down (FR-1.5). A database error is not absorbed here: it has
    broken the transaction the rest of the exit needs.
    """
    if detection is None or not _captured(detection.plate_issues):
        return VehicleComparison(AppearanceVerdict.UNKNOWN)
    entry = (
        await session.execute(
            select(Detection)
            .where(
                Detection.session_id == ps.id,
                Detection.direction == Direction.ENTRY.value,
            )
            .order_by(Detection.ts.desc())
            # No LIMIT 1, which can make this read the whole table: see newest_detection.
        )
    ).scalars().first()
    ids = (entry.recognition_id if entry else None, detection.recognition_id)
    if ids == (None, None):
        # The detections, not the session's fields, which staff can correct.
        return compare_attributes(
            entry.vehicle_type if entry else None,
            entry.color_name if entry else None,
            detection.vehicle_type,
            detection.color_name,
        )
    if None in ids:
        return VehicleComparison(AppearanceVerdict.UNKNOWN, reasons=(ONE_PHOTO_REASON,))

    bad_photo = VehicleComparison(AppearanceVerdict.UNKNOWN, reasons=(BAD_PHOTO_REASON,))
    try:
        sides = []
        for recognition_id in ids:
            row = await session.get(Recognition, recognition_id)
            if row is None:
                return bad_photo
            sides += gate_choice(row, AnalyzeResult.model_validate(row.analysis))
        return compare_vehicles(*sides, s)
    except Exception:
        log.exception(
            "could not compare the entry and exit recognitions",
            extra={"session_id": ps.id, "recognitions": list(ids)},
        )
        return bad_photo


def _hold_message(ps: ParkingSession, decision: ExitDecision, others: list[int]) -> str:
    """The alert's text for each reason a barrier is held. `others` are the sessions on the
    same plate."""
    held = f"Exit held on session {ps.id} at {ps.exit_gate}:"
    match decision.hold_reason:
        case ExitHoldReason.PLATE_MISMATCH:
            # The expected plate is the entry plate unless the entry was unreadable and a
            # registered tag supplied it (decision 4).
            source = (
                "entered as" if decision.expected == ps.plate_in else "its tag is registered to"
            )
            return (
                f"Plate mismatch on session {ps.id}: {source} {format_plate(decision.expected)}, "
                f"leaving as {format_plate(ps.plate_out)}"
            )
        case ExitHoldReason.PLATE_UNREADABLE:
            # The side follows the expected plate, as in outcome_sentence: with none, the
            # entry could not be read; with one, the exit could not.
            side = "entry" if decision.expected is None else "exit"
            return f"{held} {side} plate unreadable"
        case ExitHoldReason.APPEARANCE_MISMATCH:
            return " ".join([f"{held} the vehicles look different.", *ps.appearance_reasons])
        case ExitHoldReason.DUPLICATE_PLATE:
            # Staff may have cleared the plate since the case was opened.
            shown = format_plate(decision.expected)
            what = f"plate {shown}" if shown else "its plate"
            return list_message(
                f"{held} {what} is also on session ", [str(other) for other in others], ", "
            )
        case reason:
            raise ValueError(f"No alert message for the hold reason {reason}")


def _with_photo_age(message: str, age: timedelta) -> str:
    """The alert's text, with the photo's age when that is above EXIT_LOOKBACK: it can be left
    over from a vehicle that has gone, and only the guard can see that."""
    if age <= EXIT_LOOKBACK:
        return message
    minutes = int(age.total_seconds() // 60)
    ago = f"{minutes} min" if minutes < 120 else f"{minutes // 60} h"
    return (
        f"{message.removesuffix('.')}. The photo was taken {ago} before the tap and may show "
        f"another vehicle."
    )


async def _hold(
    session: AsyncSession,
    ps: ParkingSession,
    decision: ExitDecision,
    now: datetime,
    others: list[int],
    detection: Detection | None,
) -> None:
    """Hold the exit barrier (spec 6.6): the session stays OPEN with its hold reason, flagged
    and alerted, until a release or a force-close. No gate command is sent."""
    gate_id = ps.exit_gate
    mismatch = decision.hold_reason is ExitHoldReason.PLATE_MISMATCH
    ps.exit_hold_reason = decision.hold_reason
    ps.needs_review = True
    if mismatch:
        ps.mismatch_flag = True
    kind, severity = decision.alert
    message = _hold_message(ps, decision, others)
    if detection is not None and decision.hold_reason is not ExitHoldReason.DUPLICATE_PLATE:
        message = _with_photo_age(message, now - detection.ts)
    await raise_alert(session, kind, severity, message, "session", str(ps.id))
    if decision.capture_missing:
        await _outage(session, ps, decision)
    await session.commit()

    held = {
        "session_id": ps.id,
        "gate_id": gate_id,
        "plate_in": format_plate(ps.plate_in),
        "plate_out": format_plate(ps.plate_out),
        "expected_plate": format_plate(decision.expected),
        "vehicle_class": _value(ps.vehicle_class),
        "card_kind": _value(ps.card_kind),
        "ts": now.isoformat(),
    }
    await bus.publish(
        bus.CH_ADMIN,
        {"type": "session_held", "data": {**held, "reason": decision.hold_reason.value}},
    )
    if mismatch:
        await bus.publish(bus.CH_ADMIN, {"type": "session_mismatch", "data": held})
    log.warning(
        "exit held",
        extra={"session_id": ps.id, "gate_id": gate_id, "reason": decision.hold_reason.value},
    )


async def _outage(session: AsyncSession, ps: ParkingSession, decision: ExitDecision) -> None:
    """R9: the exit had no capture. The barrier opens, unless another vehicle is inside on this
    plate. One exit_camera_outage alert per gate, open until that gate's next capture
    acknowledges it (_end_outage)."""
    gate_id = ps.exit_gate
    if await _gate_alert_open(session, AlertKind.EXIT_CAMERA_OUTAGE, gate_id):
        return
    what = "left with" if decision.open else "had"
    await raise_alert(
        session, AlertKind.EXIT_CAMERA_OUTAGE, AlertSeverity.CRITICAL,
        f"Exit camera outage at {gate_id}: session {ps.id} {what} no capture to check",
        entity="gate", entity_id=gate_id,
    )


async def _entry_outage(session: AsyncSession, ev: CardEvent, session_id: int) -> None:
    """Plan 5c: a vehicle goes in without a photo of the camera's, or with one that was not
    analysed. One entry_camera_outage alert per gate, open as an exit's is, and none when the
    camera works."""
    gate_id = ev.node_id
    if await _gate_alert_open(session, AlertKind.ENTRY_CAMERA_OUTAGE, gate_id):
        return
    if await _camera_works(session, ev, session_id):
        return
    await raise_alert(
        session, AlertKind.ENTRY_CAMERA_OUTAGE, AlertSeverity.WARNING,
        f"Entry camera outage at {gate_id}: session {session_id} went in without a photo that "
        f"could be read. Vehicles that go in now will be held at the exit.",
        entity="gate", entity_id=gate_id,
    )


async def _camera_works(session: AsyncSession, ev: CardEvent, session_id: int) -> bool:
    """Whether the gate's newest camera photo was analysed and came after the vehicle before this
    one (`session_id`) went in. Then only the photo's session is gone: the lot was full, the driver
    tapped too late, or the photo was taken for the vehicle before's.

    The photo that vehicle went in on is not such a one, though it is the later of the two when its
    driver tapped first. A camera that dies right after such a photo is reported one or two
    vehicles later."""
    before = (
        select(ParkingSession.id, ParkingSession.entry_ts)
        .where(
            ParkingSession.entry_gate == ev.node_id,
            ParkingSession.sim == ev.sim,
            ParkingSession.entry_ts.is_not(None),
            ParkingSession.id != session_id,
        )
        .order_by(ParkingSession.entry_ts.desc())
        .limit(1)
    )
    last = (await session.execute(before)).first()
    photos = select(Detection.session_id, Detection.plate_issues).where(
        Detection.gate_id == ev.node_id,
        Detection.origin == DetectionOrigin.CAMERA,
        Detection.sim == ev.sim,
    )
    if last is not None:
        photos = photos.where(Detection.ts > last.entry_ts)
    newest = (await session.execute(photos.order_by(Detection.ts.desc()).limit(1))).first()
    if newest is None or (last is not None and newest.session_id == last.id):
        return False
    return _captured(newest.plate_issues)


async def _end_outage(session: AsyncSession, gate_id: str, kind: AlertKind) -> None:
    """The gate captured again: its outage alert of this kind is acknowledged by the system (R9),
    so no user is recorded."""
    await session.execute(
        update(Alert)
        .where(
            Alert.kind == kind,
            Alert.entity == "gate",
            Alert.entity_id == gate_id,
            Alert.acknowledged_at.is_(None),
        )
        .values(acknowledged_at=datetime.now(UTC), acknowledged_by=None)
        .execution_options(synchronize_session=False)
    )


class NotHeld(Exception):
    """A release was asked for a session that is not held."""


def is_held(ps: ParkingSession) -> bool:
    return ps.status is SessionStatus.OPEN and ps.exit_hold_reason is not None


async def release(
    session: AsyncSession,
    ps: ParkingSession,
    *,
    user: User | None,
    by_sim: bool,
    note: str | None,
    plate_out: str | None,
    at: datetime,
) -> None:
    """Open a held barrier (spec 6.6): the session closes with its fee and the gate opens. The
    caller holds the row lock FOR UPDATE; a session that is not held raises NotHeld, untouched.
    `note` is for the caller's audit row. Like a normal exit, the slot link is left alone.

    Opening says that this is the right vehicle (spec 2026-12-23 section 5.6), but not after an
    operator said it is the wrong one: that answer and its cases stay as they are, so a true
    alarm is not counted as a false one. A simulator's release is nobody's answer."""
    if not is_held(ps):
        raise NotHeld(ps.id)
    if plate_out:
        # Typed by the person at the barrier: read whatever its grammar (plan 4e decision 3).
        ps.plate_out = plate_out
        ps.plate_out_readable = typed_plate_readable(plate_out)
    ps.released_by = user.id if user is not None else None
    ps.released_by_sim = by_sim
    ps.released_at = at
    if ps.exit_verdict is None:
        if user is not None:
            ps.exit_verdict = ExitVerdict.RIGHT_VEHICLE
            ps.exit_verdict_by, ps.exit_verdict_at = user.id, at
        # Settling its cases never keeps the barrier down (FR-1.5): when that fails they stay
        # open. The savepoint keeps the release itself, which is flushed before it.
        await session.flush()
        session_id = ps.id
        try:
            async with session.begin_nested():
                await duplicate_plates.mark_right(session, session_id, user_id=ps.released_by)
        except Exception:
            log.exception(
                "could not settle the duplicate plate", extra={"session_id": session_id}
            )
            # The rollback expired what it had touched: ps cannot be read before this.
            await session.refresh(ps)
    await finalise(session, ps, at, SessionStatus.CLOSED)
    await send_gate_command(ps.exit_gate, GateAction.OPEN, "released", ps.id)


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
            await duplicate_plates.on_force_closed(session, ps.id, user_id=None)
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
