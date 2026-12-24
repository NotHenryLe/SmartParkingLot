"""Recognition uploads, their history and their images - plan 4c, Task 7."""

from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from sp_schemas.api import Page
from sp_schemas.enums import (
    ConfidenceLevel,
    DetectionOrigin,
    Direction,
    NodeKind,
    VehicleClass,
)
from sp_schemas.recognition import (
    AnalyzeResult,
    CompareIn,
    CompareOut,
    GateCheckStats,
    ModelSetInfo,
    RecognitionLabelIn,
    RecognitionOut,
    RecognitionSettings,
    RecognitionStats,
    RecognitionSummary,
    SendToGateIn,
    SendToGateOut,
)
from sqlalchemy import func, select

from ...config import settings
from ...models import Node, Recognition, User
from ...models.base import utcnow
from ...services import (
    gate_check_stats,
    ingestor,
    recognition_images,
    recognition_settings,
    recognition_stats,
    recognition_store,
    recognizer_client,
    send_to_gate,
)
from ...services.recognition_images import MAX_UPLOAD_BYTES, UploadRejected
from ...services.recognition_rules import compare_results
from ..deps import CurrentUser, DbSession, RequireAdmin, RequireOperator, audit
from ..errors import UNPROCESSABLE

router = APIRouter(prefix="/api/v1", tags=["recognition"])


async def _names(session: DbSession, ids: set[int | None]) -> dict[int, str]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = await session.execute(select(User.id, User.username).where(User.id.in_(wanted)))
    return {user_id: name for user_id, name in rows}


@router.post("/recognitions", response_model=RecognitionOut, status_code=status.HTTP_201_CREATED)
async def upload_recognition(
    session: DbSession,
    user: RequireOperator,
    image: UploadFile = File(...),
) -> RecognitionOut:
    # Read one byte past the limit so an oversized file is refused after at most 15 MB + 1 byte
    # is held in memory (Starlette has already spooled the multipart body to disk).
    data = await image.read(MAX_UPLOAD_BYTES + 1)
    try:
        prepared = await run_in_threadpool(recognition_images.prepare, data)
    except UploadRejected as exc:
        raise HTTPException(exc.status, exc.detail) from None

    media_dir = Path(settings.media_dir)
    now = utcnow()
    ref = await run_in_threadpool(recognition_images.store, prepared.jpeg, media_dir, now)
    try:
        try:
            result = await recognizer_client.analyze(prepared.jpeg, image.filename or "upload.jpg")
        except recognizer_client.RecognizerUnavailable as exc:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from None
        except UploadRejected as exc:
            raise HTTPException(exc.status, exc.detail) from None

        stripped, embeddings = recognition_store.split_embeddings(result)
        row = Recognition(
            created_at=now,
            uploaded_by=user.id,
            image_ref=ref,
            original_name=image.filename[:255] if image.filename else None,
            model_set=recognition_store.model_set_of(stripped.models),
            analysis=stripped.model_dump(mode="json"),
            embeddings=embeddings,
            **recognition_store.main_fields(stripped),
        )
        session.add(row)
        # An upload is not a privileged change: no audit entry.
        await session.commit()
    except BaseException:
        await run_in_threadpool(recognition_images.discard, ref, media_dir)
        raise
    await session.refresh(row)
    return recognition_store.to_out(
        row,
        await recognition_settings.load(session),
        await _measured_for_row(session, row),
        uploader=user.username,
    )


@router.get("/recognitions", response_model=Page[RecognitionSummary])
async def list_recognitions(
    session: DbSession,
    user: CurrentUser,
    labelled: bool | None = None,
    level: ConfidenceLevel | None = None,
    vehicle_class: VehicleClass | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    model_set: str | None = None,
    origin: DetectionOrigin = DetectionOrigin.UPLOAD,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=500),
) -> Page[RecognitionSummary]:
    filters = [Recognition.origin == origin]
    if labelled is True:
        filters.append(Recognition.labelled_at.is_not(None))
    elif labelled is False:
        filters.append(Recognition.labelled_at.is_(None))
    if vehicle_class:
        filters.append(Recognition.vehicle_class == vehicle_class)
    if date_from:
        filters.append(Recognition.created_at >= date_from)
    if date_to:
        filters.append(Recognition.created_at <= date_to)
    if model_set:
        filters.append(Recognition.model_set == model_set)

    s = await recognition_settings.load(session)
    newest_first = (Recognition.created_at.desc(), Recognition.id.desc())
    stmt = select(Recognition).where(*filters).order_by(*newest_first)

    if level is None:
        total = (
            await session.execute(select(func.count()).select_from(Recognition).where(*filters))
        ).scalar_one()
        rows = (
            (await session.execute(stmt.offset((page - 1) * page_size).limit(page_size)))
            .scalars()
            .all()
        )
        names = await _names(session, {r.uploaded_by for r in rows})
        items = [
            recognition_store.to_summary(r, s, uploader=names.get(r.uploaded_by)) for r in rows
        ]
    else:
        # A level depends on the current settings, so it is judged here, and the
        # page is cut after it.
        everything = (await session.execute(stmt)).scalars().all()
        names = await _names(session, {r.uploaded_by for r in everything})
        summaries = [
            recognition_store.to_summary(r, s, uploader=names.get(r.uploaded_by))
            for r in everything
        ]
        matching = [summary for summary in summaries if summary.plate_level == level]
        total = len(matching)
        items = matching[(page - 1) * page_size : page * page_size]
    return Page[RecognitionSummary](items=items, total=total, page=page, page_size=page_size)


async def _row_or_404(session: DbSession, recognition_id: int) -> Recognition:
    row = await session.get(Recognition, recognition_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Recognition not found")
    return row


async def _stats(
    session: DbSession,
    s: RecognitionSettings,
    origin: DetectionOrigin,
    model_set: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
) -> RecognitionStats:
    """The statistics of one origin's labelled rows; the model-set list ignores
    ``model_set``. A photo the recognizer did not analyse has nothing to count."""
    window = [
        Recognition.origin == origin,
        Recognition.model_set != recognition_store.NOT_ANALYSED,
    ]
    if date_from:
        window.append(Recognition.created_at >= date_from)
    if date_to:
        window.append(Recognition.created_at <= date_to)
    labelled = [Recognition.labelled_at.is_not(None), *window]
    if model_set:
        labelled.append(Recognition.model_set == model_set)
    rows = (await session.execute(select(Recognition).where(*labelled))).scalars().all()
    usable = [r for r in rows if not r.label_unusable]
    per_row = []
    for r in usable:
        analysis = AnalyzeResult.model_validate(r.analysis)
        per_row.append(
            recognition_stats.outcomes(
                analysis,
                recognition_store.label_of(r, None),
                s,
                recognition_store.subjects_of(r, analysis),
            )
        )

    sets = await session.execute(
        select(
            Recognition.model_set,
            func.count(),
            func.min(Recognition.created_at),
            func.max(Recognition.created_at),
        )
        .where(*window)
        .group_by(Recognition.model_set)
        .order_by(func.min(Recognition.created_at))
    )
    infos = []
    for name, n, first_at, last_at in sets.all():
        analysis = (
            await session.execute(
                select(Recognition.analysis).where(Recognition.model_set == name).limit(1)
            )
        ).scalar_one()
        infos.append(
            ModelSetInfo(
                model_set=name,
                models=analysis.get("models", {}),
                n=n,
                first_at=first_at,
                last_at=last_at,
            )
        )
    return recognition_stats.aggregate(per_row, len(rows) - len(usable), infos)


async def _measured_for_row(session: DbSession, row: Recognition) -> recognition_store.Measured:
    """The lookup of measured accuracy under the row's own origin and model set."""
    s = await recognition_settings.load(session)
    stats = await _stats(session, s, row.origin, row.model_set)

    def measured(field, conf):
        return recognition_stats.measured_for(stats, field, conf)

    return measured


@router.get("/recognitions/stats", response_model=RecognitionStats)
async def recognition_statistics(
    session: DbSession,
    user: CurrentUser,
    model_set: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    origin: DetectionOrigin = DetectionOrigin.UPLOAD,
) -> RecognitionStats:
    s = await recognition_settings.load(session)
    return await _stats(session, s, origin, model_set, date_from, date_to)


@router.get("/recognitions/gate-checks", response_model=GateCheckStats)
async def gate_check_statistics(
    session: DbSession,
    user: CurrentUser,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
) -> GateCheckStats:
    """What the guards answered about each gate check (spec 2026-12-23 section 7.5)."""
    return await gate_check_stats.load(session, date_from, date_to)


@router.post("/recognitions/compare", response_model=CompareOut)
async def compare_recognitions(
    body: CompareIn, session: DbSession, user: CurrentUser
) -> CompareOut:
    row_a = await _row_or_404(session, body.a)
    row_b = await _row_or_404(session, body.b)
    analysis_a, subjects_a, vector_a = _compared(row_a)
    analysis_b, subjects_b, vector_b = _compared(row_b)
    return compare_results(
        body.a,
        analysis_a,
        vector_a,
        body.b,
        analysis_b,
        vector_b,
        await recognition_settings.load(session),
        subjects_a=subjects_a,
        subjects_b=subjects_b,
    )


def _compared(row: Recognition) -> tuple:
    """One side of a comparison: the analysis, the vehicle and plate the photo is about and
    that vehicle's vector. An upload's is the main vehicle's, the first one stored."""
    analysis = AnalyzeResult.model_validate(row.analysis)
    if row.origin is DetectionOrigin.CAMERA:
        vector = recognition_store.gate_choice(row, analysis)[1]
    else:
        vector = recognition_store.embedding_at(row.embeddings, 0)
    return analysis, recognition_store.subjects_of(row, analysis), vector


@router.get("/recognitions/{recognition_id}", response_model=RecognitionOut)
async def get_recognition(
    recognition_id: int, session: DbSession, user: CurrentUser
) -> RecognitionOut:
    row = await _row_or_404(session, recognition_id)
    names = await _names(session, {row.uploaded_by, row.labelled_by})
    return recognition_store.to_out(
        row,
        await recognition_settings.load(session),
        await _measured_for_row(session, row),
        uploader=names.get(row.uploaded_by),
        labeller=names.get(row.labelled_by),
    )


@router.post("/recognitions/{recognition_id}/send-to-gate", response_model=SendToGateOut)
async def send_recognition_to_gate(
    recognition_id: int,
    body: SendToGateIn,
    request: Request,
    session: DbSession,
    user: RequireOperator,
) -> SendToGateOut:
    row = await _row_or_404(session, recognition_id)
    if row.origin is DetectionOrigin.CAMERA:
        # Sending it would overwrite the event id that makes the camera's repeats harmless.
        raise HTTPException(
            status.HTTP_409_CONFLICT, "A gate camera's photo cannot be sent to a gate"
        )
    node = await session.get(Node, body.gate_id)
    if node is None or node.kind is not NodeKind.GATE or node.retired_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Gate not found")
    try:
        direction = Direction((node.config or {}).get("direction"))
    except ValueError:
        raise HTTPException(UNPROCESSABLE, "The gate has no direction configured") from None
    now = utcnow()
    if await send_to_gate.simulator_driving(session, body.gate_id, now):
        raise HTTPException(status.HTTP_409_CONFLICT, send_to_gate.SIM_REFUSAL)
    out = await send_to_gate.send(
        session,
        row=row,
        analysis=AnalyzeResult.model_validate(row.analysis),
        s=await recognition_settings.load(session),
        gate=node,
        direction=direction,
        card_uid=body.card_uid,
        snapshot=await ingestor.availability_snapshot(session),
        now=now,
    )
    await audit(
        session,
        user,
        "recognition.send_to_gate",
        "recognition",
        recognition_id,
        detail={
            "gate_id": body.gate_id,
            "direction": direction.value,
            "card_uid": body.card_uid,
            "event_id": str(out.event_id),
            "session_id": out.session_id,
        },
        request=request,
    )
    await session.commit()
    return out


@router.get("/recognitions/{recognition_id}/image")
async def get_recognition_image(
    recognition_id: int, session: DbSession, user: CurrentUser
) -> FileResponse:
    row = await _row_or_404(session, recognition_id)
    try:
        path = recognition_images.path_of(row.image_ref, Path(settings.media_dir))
    except ValueError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Image not found") from None
    if not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Image not found")
    return FileResponse(path, media_type="image/jpeg")


def _label_snapshot(row: Recognition) -> dict | None:
    """The row's label as it is audited; None while nothing has been confirmed."""
    if row.labelled_at is None:
        return None
    return {
        "plate": row.label_plate,
        "line_type": row.label_line_type.value if row.label_line_type else None,
        "vehicle_class": row.label_class.value if row.label_class else None,
        "vehicle_type": row.label_type.value if row.label_type else None,
        "color": row.label_color.value if row.label_color else None,
        "unusable": row.label_unusable,
    }


@router.patch("/recognitions/{recognition_id}/label", response_model=RecognitionOut)
async def label_recognition(
    recognition_id: int,
    body: RecognitionLabelIn,
    request: Request,
    session: DbSession,
    user: RequireOperator,
) -> RecognitionOut:
    row = await _row_or_404(session, recognition_id)
    before = _label_snapshot(row)
    row.label_plate = body.plate
    row.label_line_type = body.line_type
    row.label_class = body.vehicle_class
    row.label_type = body.vehicle_type
    row.label_color = body.color
    row.label_unusable = body.unusable
    row.labelled_by = user.id
    row.labelled_at = utcnow()
    await audit(
        session,
        user,
        "recognition.label",
        "recognition",
        recognition_id,
        detail={"before": before, "after": _label_snapshot(row)},
        request=request,
    )
    await session.commit()
    await session.refresh(row)
    names = await _names(session, {row.uploaded_by})
    return recognition_store.to_out(
        row,
        await recognition_settings.load(session),
        await _measured_for_row(session, row),
        uploader=names.get(row.uploaded_by),
        labeller=user.username,
    )


@router.get("/settings/recognition", response_model=RecognitionSettings)
async def get_recognition_settings(
    session: DbSession, user: RequireOperator
) -> RecognitionSettings:
    return await recognition_settings.load(session)


@router.put("/settings/recognition", response_model=RecognitionSettings)
async def put_recognition_settings(
    body: RecognitionSettings,
    request: Request,
    session: DbSession,
    user: RequireAdmin,
) -> RecognitionSettings:
    old = (await recognition_settings.load(session)).model_dump(mode="json")
    saved = await recognition_settings.save(session, body, user)
    new = saved.model_dump(mode="json")
    changed = {field: [old[field], new[field]] for field in new if old[field] != new[field]}
    await audit(
        session,
        user,
        "settings.recognition",
        "recognition_settings",
        "1",
        detail={"changed": changed},
        request=request,
    )
    await session.commit()
    return saved
