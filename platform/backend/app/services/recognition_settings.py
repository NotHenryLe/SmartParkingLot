"""The editable judging thresholds: the stored row, or the defaults (plan 4c, Task 8)."""

from sp_schemas.recognition import RecognitionSettings
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import RecognitionSettingsRow, User
from ..models.base import utcnow


async def load(session: AsyncSession) -> RecognitionSettings:
    row = await session.get(RecognitionSettingsRow, 1)
    if row is None:
        return RecognitionSettings()
    return RecognitionSettings.model_validate(row.values)


async def save(
    session: AsyncSession, values: RecognitionSettings, user: User
) -> RecognitionSettings:
    """Upsert row 1. The caller commits, together with its audit entry."""
    row = await session.get(RecognitionSettingsRow, 1)
    document = values.model_dump(mode="json")
    if row is None:
        session.add(RecognitionSettingsRow(id=1, values=document, updated_by=user.id))
    else:
        row.values = document
        row.updated_at = utcnow()
        row.updated_by = user.id
    return values
