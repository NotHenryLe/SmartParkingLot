"""Send a stored recognition to a gate as if its camera had captured it (plan 4d Task 7, R10).

The capture goes through the engine's own entry points, so an upload is judged exactly as a camera
capture is. The router answers the 404 and 422 cases; this module owns the simulator check, the
event construction and the engine calls.
"""

from datetime import datetime, timedelta
from uuid import UUID

from sp_schemas.enums import (
    DetectionOrigin,
    Direction,
    ExitHoldReason,
    PlateIssue,
    SessionStatus,
)
from sp_schemas.ids import uuid7
from sp_schemas.mqtt import CardEvent, GateEvent
from sp_schemas.recognition import AnalyzeResult, RecognitionSettings, SendToGateOut
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Node, ParkingSession, Recognition
from ..models.timeseries import Detection
from . import session_engine
from .gate_subject import GateSubject, all_plates, capture_zone, gate_subject
from .recognition_rules import check_plate, plate_issues_from
from .recognition_store import PLATE_NORM_MAX, PLATE_TEXT_MAX
from .session_rules import lane_class

#: A simulator's camera capture this recent marks its gate as driven (decision 6).
SIM_WINDOW = timedelta(seconds=300)
SIM_REFUSAL = "Stop the simulation before sending uploads to this gate"
_SIM_FIRMWARE = "2.0-sim"
_UNITY_PREFIX = "unity-sim"


async def simulator_driving(session: AsyncSession, gate_id: str, now: datetime) -> bool:
    """A simulator drives the gate: a recent simulated camera detection reached it, or its node
    is online running simulator firmware. Upload detections never count, and neither do a gate
    camera's photos: a simulator sends no recognition id, and a test client that posts photos
    with ``sim`` would lock itself out."""
    det = Detection.__table__.c
    recent = await session.execute(
        select(det.event_id)
        .where(
            det.gate_id == gate_id,
            det.sim.is_(True),
            det.origin == DetectionOrigin.CAMERA,
            det.recognition_id.is_(None),
            det.ts >= now - SIM_WINDOW,
        )
        .limit(1)
    )
    if recent.first() is not None:
        return True
    node = await session.get(Node, gate_id)
    if node is None or not node.online or node.fw_version is None:
        return False
    return node.fw_version == _SIM_FIRMWARE or node.fw_version.startswith(_UNITY_PREFIX)


def gate_event_from(
    row: Recognition,
    analysis: AnalyzeResult | None,
    s: RecognitionSettings,
    gate: Node,
    direction: Direction,
    now: datetime,
    *,
    event_id: UUID,
    sim: bool,
) -> GateEvent:
    """The event for this photo at this gate, about the vehicle and plate the gate's lane
    chooses (plan 5b); the choice is kept on the row, for the comparison at the exit.
    ``analysis`` is None when the recognizer did not answer."""
    if analysis is None:
        subject, vehicle, plate = GateSubject(None, None), None, None
        issues = [PlateIssue.INFERENCE_FAILED]
    else:
        subject = gate_subject(analysis, lane_class(gate.config), capture_zone(gate.config))
        vehicle = None if subject.vehicle is None else analysis.vehicles[subject.vehicle]
        plate = None if subject.plate is None else all_plates(analysis)[subject.plate]
        checks = check_plate(plate, s) if plate is not None else []
        # The subject's issues come after the plate's own in the enum.
        issues = plate_issues_from(plate, checks, s) + [
            issue
            for issue in subject.issues
            if s.require_plate_on_vehicle or issue is not PlateIssue.PLATE_NOT_ON_VEHICLE
        ]
    row.subject_vehicle, row.subject_plate = subject.vehicle, subject.plate
    read = plate
    if plate is not None and (
        len(plate.norm or plate.display or "") > PLATE_NORM_MAX
        or len(plate.display or "") > PLATE_TEXT_MAX
    ):
        # No plate is this long, and the columns could not hold it: it goes on as unreadable.
        read = None
    return GateEvent(
        event_id=event_id,
        node_id=gate.id,
        ts=now,
        sim=sim,
        direction=direction,
        plate_text=read.display if read else None,
        plate_norm=read.norm if read else None,
        plate_conf=read.conf if read else None,
        plate_line_type=plate.line_type if plate else None,
        plate_bg_class=plate.bg_class if plate else None,
        plate_issues=issues,
        vehicle_class=vehicle.vehicle_class if vehicle else None,
        vehicle_type=vehicle.vehicle_type if vehicle else None,
        type_conf=vehicle.type_conf if vehicle else None,
        color_name=vehicle.color if vehicle else None,
        color_hex=vehicle.color_hex if vehicle else None,
        color_conf=vehicle.color_conf if vehicle else None,
        image_ref=row.image_ref,
        needs_review=False,
    )


async def _open_session_id(session: AsyncSession, card_uid: str) -> int | None:
    query = select(ParkingSession.id).where(
        ParkingSession.card_uid == card_uid, ParkingSession.status == SessionStatus.OPEN
    )
    return (await session.execute(query)).scalars().first()


async def _fresh(session: AsyncSession, session_id: int) -> ParkingSession:
    query = (
        select(ParkingSession)
        .where(ParkingSession.id == session_id)
        .execution_options(populate_existing=True)
    )
    return (await session.execute(query)).scalar_one()


def _reason_text(reason: ExitHoldReason) -> str:
    if reason is ExitHoldReason.APPEARANCE_MISMATCH:
        return "the vehicles look different"
    if reason is ExitHoldReason.DUPLICATE_PLATE:
        return "another vehicle is inside on this plate"
    return reason.value.replace("_", " ")


def _message(ps: ParkingSession | None, direction: Direction, card_uid: str | None) -> str:
    if card_uid is None and ps is not None and ps.status is SessionStatus.ABANDONED:
        lane = ps.vehicle_class.value if ps.vehicle_class else "this"
        return f"Entry refused: the {lane} lane is full; session {ps.id} is abandoned."
    if card_uid is None:
        return (
            "Entry recorded; the session waits for a card."
            if direction is Direction.ENTRY
            else "Exit recorded; waiting for a card tap."
        )
    if ps is None:
        return f"No open session for card {card_uid}."
    if session_engine.is_held(ps):
        return f"Barrier held: {_reason_text(ps.exit_hold_reason)}."
    if ps.status is SessionStatus.OPEN:
        return f"Session {ps.id} is open."
    if ps.status is SessionStatus.CLOSED:
        return f"Session {ps.id} closed."
    return f"Card {card_uid} was not accepted; session {ps.id} is {ps.status.value}."


async def send(
    session: AsyncSession,
    *,
    row: Recognition,
    analysis: AnalyzeResult,
    s: RecognitionSettings,
    gate: Node,
    direction: Direction,
    card_uid: str | None,
    snapshot: dict,
    now: datetime,
) -> SendToGateOut:
    """Record the capture (and the card tap, when a UID is given) and describe the outcome.

    The caller audits and makes the final commit. The recognition's `sent_*` and `subject_*`
    marks are set before the engine runs, so they commit with the detection."""
    event = gate_event_from(row, analysis, s, gate, direction, now, event_id=uuid7(), sim=True)
    row.sent_gate_id = gate.id
    row.sent_direction = direction.value
    row.sent_event_id = event.event_id
    session_id = await session_engine.on_gate_event(
        session, event, snapshot, origin=DetectionOrigin.UPLOAD, recognition_id=row.id
    )

    if card_uid is not None:
        if direction is Direction.EXIT:
            session_id = await _open_session_id(session, card_uid)
        tap = CardEvent(
            event_id=uuid7(),
            node_id=gate.id,
            ts=now,
            sim=True,
            card_uid=card_uid,
            direction=direction,
            session_id=session_id if direction is Direction.ENTRY else None,
        )
        await session_engine.on_card_event(session, tap, snapshot)

    ps = await _fresh(session, session_id) if session_id is not None else None
    message = _message(ps, direction, card_uid)
    held = ps is not None and session_engine.is_held(ps)
    row.sent_session_id = ps.id if ps else None
    await session.flush()
    return SendToGateOut(
        event_id=event.event_id,
        direction=direction,
        session_id=ps.id if ps else None,
        status=ps.status if ps else None,
        held=held,
        hold_reason=ps.exit_hold_reason if held else None,
        message=message,
    )
