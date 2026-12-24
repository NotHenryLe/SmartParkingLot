"""Expiring uploads - plan 4c, Task 10. A usable labelled recognition is training
data and is kept; an unlabelled one, or one labelled unusable, is deleted, row and
image, after ``media_retention_days``. The photo of a vehicle that is still inside waits
until its session ends: the guard compares it at the exit (plan 5b)."""

import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sp_schemas.enums import SessionStatus
from sqlalchemy import delete, exists, or_
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..models import Detection, ParkingSession, Recognition
from . import recognition_images

log = logging.getLogger(__name__)


async def sweep_unlabelled(session: AsyncSession, now: datetime | None = None) -> int:
    """Delete the unlabelled or unusable rows older than the retention, then their files, except
    those a detection of an open session names. A file that is already gone is ignored. Returns
    the number of rows deleted."""
    cutoff = (now or datetime.now(UTC)) - timedelta(days=settings.media_retention_days)
    still_inside = exists().where(
        Detection.recognition_id == Recognition.id,
        Detection.session_id == ParkingSession.id,
        ParkingSession.status == SessionStatus.OPEN,
    )
    result = await session.execute(
        delete(Recognition)
        .where(
            or_(Recognition.labelled_at.is_(None), Recognition.label_unusable.is_(True)),
            Recognition.created_at < cutoff,
            ~still_inside,
        )
        .returning(Recognition.image_ref)
    )
    refs = list(result.scalars())
    await session.commit()
    # Files go after the commit: a row that outlives its file shows a broken image,
    # but a file that outlives its row is only disk, and the next sweep cannot find it.
    for ref in refs:
        try:
            recognition_images.path_of(ref, Path(settings.media_dir)).unlink(missing_ok=True)
        except ValueError:
            log.warning("recognition image reference outside its folder", extra={"ref": ref})
    if refs:
        log.info("unlabelled recognitions expired", extra={"count": len(refs)})
    return len(refs)
