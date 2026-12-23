"""Duplicate plate cases (plan 5a)."""

from datetime import datetime

import sqlalchemy as sa
from sp_schemas.enums import DuplicateOutcome
from sqlmodel import Field, SQLModel

from .base import TZDateTime, enum_column, utcnow


class DuplicatePlateCase(SQLModel, table=True):
    """Two sessions that carry one plate, and what a person found.

    The session columns have no foreign key on purpose (plan 5a decision 2): an
    insert would lock both session rows, and two gates could block each other.
    """

    __tablename__ = "duplicate_plate_cases"
    __table_args__ = (
        sa.UniqueConstraint(
            "earlier_session_id", "later_session_id", name="uq_duplicate_plate_cases_pair"
        ),
    )

    id: int | None = Field(default=None, primary_key=True)
    earlier_session_id: int = Field(sa_column=sa.Column(sa.Integer, nullable=False, index=True))
    later_session_id: int = Field(sa_column=sa.Column(sa.Integer, nullable=False, index=True))
    plate: str = Field(sa_column=sa.Column(sa.String(16), nullable=False))
    #: Whether a person has looked at each of the two vehicles.
    earlier_checked: bool = Field(
        default=False, sa_column=sa.Column(sa.Boolean, nullable=False, server_default=sa.false())
    )
    later_checked: bool = Field(
        default=False, sa_column=sa.Column(sa.Boolean, nullable=False, server_default=sa.false())
    )
    opened_at: datetime = Field(
        default_factory=utcnow, sa_column=sa.Column(TZDateTime, nullable=False)
    )
    #: Empty while the case is open, and when no person decided it.
    outcome: DuplicateOutcome | None = Field(
        default=None, sa_column=sa.Column(enum_column(DuplicateOutcome))
    )
    closed_by: int | None = Field(
        default=None,
        sa_column=sa.Column(sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL")),
    )
    closed_at: datetime | None = Field(default=None, sa_column=sa.Column(TZDateTime))
