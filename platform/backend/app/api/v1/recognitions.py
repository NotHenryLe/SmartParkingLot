"""Recognition uploads, their history and their images - plan 4c, Task 7."""

import logging
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, Query, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from sp_schemas.api import Page
from sp_schemas.enums import ConfidenceLevel, VehicleClass
from sp_schemas.recognition import RecognitionOut, RecognitionSettings, RecognitionSummary
from sqlalchemy import func, select

from ...config import settings
from ...models import Recognition, User
from ...models.base import utcnow
from ...services import recognition_images, recognition_store, recognizer_client
from ...services.recognition_images import MAX_UPLOAD_BYTES, UploadRejected
from ..deps import CurrentUser, DbSession, RequireOperator

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["recognition"])

# `stats` and `compare` (Task 9) are declared above /recognitions/{recognition_id},
# so that the path parameter never swallows them.


async def _current_settings(session: DbSession) -> RecognitionSettings:
    # Task 8 swaps in the stored row.
    return RecognitionSettings()


async def _names(session: DbSession, ids: set[int | None]) -> dict[int, str]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = await session.execute(select(User.id, User.username).where(User.id.in_(wanted)))
    return {user_id: name for user_id, name in rows}


def _unlink(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        log.warning("could not remove a stored recognition image", extra={"path": str(path)})


@router.post("/recognitions", response_model=RecognitionOut, status_code=status.HTTP_201_CREATED)
async def upload_recognition(
    session: DbSession,
    user: RequireOperator,
    image: UploadFile = File(...),
) -> RecognitionOut:
    # Read one byte past the limit: enough to refuse it without holding a huge body.
    data = await image.read(MAX_UPLOAD_BYTES + 1)
    try:
        prepared = await run_in_threadpool(recognition_images.prepare, data)
    except UploadRejected as exc:
        raise HTTPException(exc.status, exc.detail) from None

    media_dir = Path(settings.media_dir)
    now = utcnow()
    ref = await run_in_threadpool(recognition_images.store, prepared.jpeg, media_dir, now)
    stored = recognition_images.path_of(ref, media_dir)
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
        await run_in_threadpool(_unlink, stored)
        raise
    await session.refresh(row)
    return recognition_store.to_out(
        row, await _current_settings(session), uploader=user.username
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
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=500),
) -> Page[RecognitionSummary]:
    filters = []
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

    s = await _current_settings(session)
    newest_first = (Recognition.created_at.desc(), Recognition.id.desc())
    stmt = select(Recognition).where(*filters).order_by(*newest_first)

    if level is None:
        total = (
            await session.execute(select(func.count()).select_from(Recognition).where(*filters))
        ).scalar_one()
        rows = (
            await session.execute(stmt.offset((page - 1) * page_size).limit(page_size))
        ).scalars().all()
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


@router.get("/recognitions/{recognition_id}", response_model=RecognitionOut)
async def get_recognition(
    recognition_id: int, session: DbSession, user: CurrentUser
) -> RecognitionOut:
    row = await _row_or_404(session, recognition_id)
    names = await _names(session, {row.uploaded_by, row.labelled_by})
    return recognition_store.to_out(
        row,
        await _current_settings(session),
        uploader=names.get(row.uploaded_by),
        labeller=names.get(row.labelled_by),
    )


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
