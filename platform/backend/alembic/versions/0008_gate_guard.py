"""The guard's answer and duplicate plate cases.

Plan 5a decision 1:

- sessions: why the appearance verdict is what it is, and the guard's answer
  about the vehicle at the exit (which, who, when).
- duplicate_plate_cases: two sessions that carry one plate, and what a person
  found. No foreign key on the session columns (decision 2): an insert would
  lock both session rows, and two gates could block each other.

The downgrade leaves nothing 0007 cannot read: the old code fails on an enum
value it does not know.

Revision ID: 0008
Revises: 0007
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def _enum(name: str, *values: str) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, length=32)


EXIT_VERDICT = ("right_vehicle", "wrong_vehicle")
DUPLICATE_OUTCOME = ("stale_session", "misread", "copied_plate", "both_right")


def upgrade() -> None:
    op.add_column("sessions", sa.Column("appearance_reasons", JSONB(), nullable=True))
    op.add_column(
        "sessions",
        sa.Column("exit_verdict", _enum("exitverdict", *EXIT_VERDICT), nullable=True),
    )
    op.add_column(
        "sessions",
        sa.Column(
            "exit_verdict_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "sessions", sa.Column("exit_verdict_at", sa.DateTime(timezone=True), nullable=True)
    )

    op.create_table(
        "duplicate_plate_cases",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("earlier_session_id", sa.Integer(), nullable=False),
        sa.Column("later_session_id", sa.Integer(), nullable=False),
        sa.Column("plate", sa.String(16), nullable=False),
        sa.Column("earlier_checked", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("later_checked", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("outcome", _enum("duplicateoutcome", *DUPLICATE_OUTCOME), nullable=True),
        sa.Column(
            "closed_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint(
            "earlier_session_id", "later_session_id", name="uq_duplicate_plate_cases_pair"
        ),
    )
    for column in ("earlier_session_id", "later_session_id"):
        op.create_index(
            f"ix_duplicate_plate_cases_{column}", "duplicate_plate_cases", [column]
        )


def downgrade() -> None:
    bind = op.get_bind()
    held = bind.execute(
        sa.text(
            "SELECT count(*) FROM sessions WHERE status = 'open' "
            "AND exit_hold_reason IN ('appearance_mismatch', 'duplicate_plate')"
        )
    ).scalar_one()
    if held:
        raise RuntimeError(
            f"{held} vehicle(s) are held at an exit barrier for a reason 0007 does not know. "
            "Release the held sessions first (or force-close them)."
        )

    # Nothing is held for these now; what is left is history the old code would fail to load.
    op.execute(
        "UPDATE sessions SET exit_hold_reason = NULL "
        "WHERE exit_hold_reason IN ('appearance_mismatch', 'duplicate_plate')"
    )
    op.execute("DELETE FROM alerts WHERE kind = 'duplicate_plate'")

    op.drop_table("duplicate_plate_cases")
    op.drop_column("sessions", "exit_verdict_at")
    op.drop_column("sessions", "exit_verdict_by")
    op.drop_column("sessions", "exit_verdict")
    op.drop_column("sessions", "appearance_reasons")
