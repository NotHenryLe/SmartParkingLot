"""Shared column helpers for the table models."""

from datetime import datetime, timezone
from enum import StrEnum

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

__all__ = ["enum_column", "JSONB", "utcnow", "TZDateTime"]

#: Every timestamp in the database is timestamptz, stored UTC (doc 06 rule 6).
TZDateTime = sa.DateTime(timezone=True)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def enum_column(enum_cls: type[StrEnum], **kwargs) -> sa.Enum:
    """A VARCHAR + CHECK constraint holding the enum's *values*.

    Deliberately not a native PostgreSQL ENUM type: adding a vehicle class or an
    alert kind then becomes an ordinary migration instead of an ALTER TYPE that
    cannot run inside a transaction.
    """
    return sa.Enum(
        enum_cls,
        native_enum=False,
        length=32,
        values_callable=lambda e: [member.value for member in e],
        **kwargs,
    )
