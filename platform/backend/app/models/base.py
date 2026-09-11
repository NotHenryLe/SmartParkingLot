"""Shared column helpers for the table models."""

from datetime import datetime, timezone
from enum import StrEnum
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

__all__ = ["enum_column", "JSONB", "utcnow", "TZDateTime", "LOT_TZ"]

#: Every timestamp in the database is timestamptz, stored UTC (doc 06 rule 6).
TZDateTime = sa.DateTime(timezone=True)

#: The other half of doc 06 rule 6: "UTC in the database, Asia/Ho_Chi_Minh in
#: the UI". The lot itself is in Vietnam, and the tariff's boundaries (night
#: rate from 18:00, curfew at 21:00, "crossed midnight") are local wall-clock
#: times, not UTC ones - so anything that evaluates them, not only renders
#: them, must convert to this zone first. Vietnam has no DST, so this is
#: equivalent to a fixed +07:00, but naming the IANA zone documents *why*
#: rather than just encoding the current offset.
LOT_TZ = ZoneInfo("Asia/Ho_Chi_Minh")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def enum_column(enum_cls: type[StrEnum], **kwargs) -> sa.Enum:
    """A VARCHAR(32) column holding the enum's *values*.

    Deliberately not a native PostgreSQL ENUM type: adding a vehicle class or an
    alert kind then becomes an ordinary migration instead of an ALTER TYPE that
    cannot run inside a transaction.

    Note: this does NOT add a CHECK constraint. SQLAlchemy's non-native
    ``Enum`` only emits one when ``create_constraint=True`` is passed
    explicitly - it defaults to ``False`` as of SQLAlchemy 2.0, and this
    helper does not override that default. So every enum column built with
    this function, including migration 0001's, is VARCHAR-only: invalid
    values are rejected by application code, not by the database.
    """
    return sa.Enum(
        enum_cls,
        native_enum=False,
        length=32,
        values_callable=lambda e: [member.value for member in e],
        **kwargs,
    )
