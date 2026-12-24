"""A gate camera's photo - plan 5b: who may send one, and what becomes of it. The photo is stored
and read by the platform's own recognizer, and the session engine gets the event an MQTT gate
sends, so it is judged by the same rules.
"""

import hashlib
import hmac
import logging
import time
from datetime import datetime
from pathlib import Path
from uuid import UUID

from fastapi.concurrency import run_in_threadpool
from sp_schemas.enums import DetectionOrigin, Direction, NodeKind
from sp_schemas.recognition import AnalyzeResult
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..db import constraint_name
from ..models import Detection, Node, Recognition
from ..models.base import utcnow
from . import (
    ingestor,
    recognition_images,
    recognition_settings,
    recognition_store,
    recognizer_client,
    session_engine,
)
from .recognition_images import UploadRejected
from .send_to_gate import gate_event_from
from .session_rules import sends_images

log = logging.getLogger(__name__)


class EventIdTaken(Exception):
    """This event_id belongs to a photo of another gate."""


def gate_token(gate_id: str) -> str | None:
    """The token this gate's camera presents; None while no secret is set. Made from the secret
    and the id, so nothing is stored and one gate's token cannot post as another gate."""
    secret = settings.gate_capture_secret
    if not secret:
        return None
    return hmac.new(secret.encode(), gate_id.encode(), hashlib.sha256).hexdigest()


async def gates_without_secret(session: AsyncSession) -> list[str]:
    """The gates in service that are set to send photos while no secret is set, so that all their
    photos are refused."""
    if settings.gate_capture_secret:
        return []
    gates = select(Node).where(Node.kind == NodeKind.GATE, Node.retired_at.is_(None))
    found = (await session.execute(gates.order_by(Node.id))).scalars()
    return [gate.id for gate in found if sends_images(gate.config)]


async def take(
    session: AsyncSession,
    *,
    gate: Node,
    direction: Direction,
    data: bytes,
    event_id: UUID,
    sim: bool,
    now: datetime,
) -> int | None:
    """Store and judge one photo that arrived at ``now``; the new session's id at an entry, else
    None. A repeated ``event_id`` gets the first one's answer and changes nothing.

    Raises UploadRejected for what is not a usable picture, and EventIdTaken. Called inside
    ``gate_taps.capturing``: that is what makes the check for a repeat hold."""
    earlier = (
        await session.execute(
            select(
                Recognition.id,
                Recognition.created_at,
                Recognition.sent_gate_id,
                Recognition.sent_direction,
                Recognition.sent_session_id,
            ).where(
                Recognition.origin == DetectionOrigin.CAMERA,
                Recognition.sent_event_id == event_id,
            )
        )
    ).first()
    if earlier is not None:
        if earlier.sent_gate_id != gate.id:
            raise EventIdTaken
        if earlier.sent_session_id is None and earlier.sent_direction == Direction.ENTRY.value:
            # Ordinarily a second photo of the vehicle that just went in, which made no session.
            # Else the first try ended between its two commits, and the first one stored the
            # detection with its session: that one is answered. Not so at an exit, where the tap
            # gives the detection a session.
            entry = select(Detection.session_id).where(
                Detection.ts == earlier.created_at, Detection.recognition_id == earlier.id
            )
            return (await session.execute(entry)).scalar_one_or_none()
        return earlier.sent_session_id
    # The steps below take seconds: no transaction waits for them.
    await session.commit()

    photo = await run_in_threadpool(recognition_images.prepare, data)
    media_dir = Path(settings.media_dir)
    ref = await run_in_threadpool(recognition_images.store, photo.jpeg, media_dir, now)
    try:
        started = time.perf_counter()
        analysis, embeddings, failure = await _analyse(photo.jpeg)
        analysis_ms = round((time.perf_counter() - started) * 1000)

        # A photo that was not analysed is kept with an empty analysis, for the guard to look at.
        seen = analysis or AnalyzeResult(
            image_width=photo.width,
            image_height=photo.height,
            working_scale=1.0,
            vehicles=[],
            standalone_plates=[],
            models={},
            timings_ms={},
        )
        row = Recognition(
            origin=DetectionOrigin.CAMERA,
            created_at=now,
            image_ref=ref,
            model_set=(
                recognition_store.model_set_of(analysis.models)
                if analysis
                else recognition_store.NOT_ANALYSED
            ),
            analysis=seen.model_dump(mode="json"),
            embeddings=embeddings,
            sent_gate_id=gate.id,
            sent_direction=direction.value,
            sent_event_id=event_id,
        )
        event = gate_event_from(
            row,
            analysis,
            await recognition_settings.load(session),
            gate,
            direction,
            now,
            event_id=event_id,
            sim=sim,
        )
        fields = recognition_store.main_fields(seen, recognition_store.subjects_of(row, seen))
        for name, value in fields.items():
            setattr(row, name, value)
        session.add(row)
        try:
            await session.flush()
        except IntegrityError as exc:
            if constraint_name(exc) != "uq_recognitions_camera_event":
                raise
            # Photos of one gate take turns, so another gate stored it since the check above.
            raise EventIdTaken from None

        snapshot = await ingestor.availability_snapshot(session)
    except BaseException:
        await run_in_threadpool(recognition_images.discard, ref, media_dir)
        raise
    try:
        # Its first commit stores the row together with the detection.
        session_id = await session_engine.on_gate_event(
            session, event, snapshot, origin=DetectionOrigin.CAMERA, recognition_id=row.id
        )
    except Exception:
        # Not on a cancellation: it can come during that commit or after it, and a file without
        # a row is a lesser harm than a row without its file.
        await run_in_threadpool(recognition_images.discard, ref, media_dir)
        raise

    row.sent_session_id = session_id
    await session.commit()
    log.info(
        "gate photo",
        extra={
            "gate_id": gate.id,
            "event_id": str(event_id),
            "analysed": analysis is not None,
            "analysis_ms": analysis_ms,
            # From its arrival, so the upload and the wait for its turn count too.
            "total_ms": round((utcnow() - now).total_seconds() * 1000),
            **({"reason": failure} if failure else {}),
        },
    )
    return session_id


async def _analyse(jpeg: bytes) -> tuple[AnalyzeResult | None, bytes | None, str | None]:
    """What the recognizer saw and the vehicles' vectors, or why there is no answer to use: a
    failed model must not keep a barrier down (FR-1.5), so that is no error here."""
    try:
        result = await recognizer_client.analyze(
            jpeg, "photo.jpg", settings.gate_analysis_timeout_s
        )
    except (recognizer_client.RecognizerUnavailable, UploadRejected) as exc:
        return None, None, str(exc)
    try:
        return *recognition_store.split_embeddings(result), None
    except ValueError as exc:
        return None, None, f"Recognizer failed: its vectors were not understood ({exc})"
