"""Gate integration: what a session, a detection and a recognition remember.

Plan 4d decision 1:

- sessions: the readability of each plate and why it was unreadable, where the
  entry plate came from, the exit hold, whether the exit had no capture, the
  appearance verdict, and who released a held barrier (a user, or a simulator).
  ix_sessions_held serves the "held" queries on (status, exit_hold_reason).
- detections: origin (camera or upload, default camera), recognition_id (a plain
  integer, no foreign key: the hypertable outlives expired uploads) and the
  capture's plate issues.
- recognitions: where an upload was sent (gate, direction, event, session).

No inspector guards: 0001 is frozen, so no database has these columns before
this migration runs. detections is a hypertable; nullable columns and a NOT
NULL column with a server default add cleanly.

Revision ID: 0007
Revises: 0006
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def _enum(name: str, *values: str) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, length=32)


PLATE_SOURCE = ("ocr", "manual")
EXIT_HOLD_REASON = ("plate_mismatch", "plate_unreadable")
APPEARANCE_VERDICT = ("match", "uncertain", "mismatch", "unknown")
DETECTION_ORIGIN = ("camera", "upload")


def upgrade() -> None:
    op.add_column("sessions", sa.Column("plate_in_readable", sa.Boolean(), nullable=True))
    op.add_column("sessions", sa.Column("plate_in_issues", JSONB(), nullable=True))
    op.add_column(
        "sessions",
        sa.Column("plate_in_source", _enum("platesource", *PLATE_SOURCE), nullable=True),
    )
    op.add_column("sessions", sa.Column("plate_out_readable", sa.Boolean(), nullable=True))
    op.add_column("sessions", sa.Column("plate_out_issues", JSONB(), nullable=True))
    op.add_column(
        "sessions",
        sa.Column(
            "exit_hold_reason", _enum("exitholdreason", *EXIT_HOLD_REASON), nullable=True
        ),
    )
    op.add_column(
        "sessions",
        sa.Column(
            "exit_capture_missing", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    op.add_column(
        "sessions",
        sa.Column(
            "appearance_verdict", _enum("appearanceverdict", *APPEARANCE_VERDICT),
            nullable=True,
        ),
    )
    op.add_column("sessions", sa.Column("appearance_score", sa.Float(), nullable=True))
    op.add_column(
        "sessions",
        sa.Column(
            "released_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "sessions",
        sa.Column("released_by_sim", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "sessions", sa.Column("released_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_index("ix_sessions_held", "sessions", ["status", "exit_hold_reason"])

    # Sessions from before 4d. exit_gate was only ever written by the exit that left a session
    # OPEN on a plate mismatch, so an OPEN session with an exit gate is a vehicle held at the
    # arm: without a reason it would vanish from the held list and /release would refuse it.
    op.execute(
        "UPDATE sessions SET exit_hold_reason = 'plate_mismatch' "
        "WHERE status = 'open' AND exit_gate IS NOT NULL"
    )
    # A plate staff corrected before 4d was typed by a person: R7 must not hold it.
    op.execute(
        "UPDATE sessions SET plate_in_source = 'manual', plate_in_readable = true "
        "WHERE status = 'open' AND plate_in IS NOT NULL "
        "AND plate_in IS DISTINCT FROM plate_in_original"
    )

    op.add_column(
        "detections",
        sa.Column(
            "origin", _enum("detectionorigin", *DETECTION_ORIGIN), nullable=False,
            server_default="camera",
        ),
    )
    op.add_column("detections", sa.Column("recognition_id", sa.Integer(), nullable=True))
    op.add_column("detections", sa.Column("plate_issues", JSONB(), nullable=True))

    op.add_column("recognitions", sa.Column("sent_gate_id", sa.String(64), nullable=True))
    op.add_column("recognitions", sa.Column("sent_direction", sa.String(8), nullable=True))
    op.add_column("recognitions", sa.Column("sent_event_id", sa.Uuid(), nullable=True))
    op.add_column("recognitions", sa.Column("sent_session_id", sa.Integer(), nullable=True))


def downgrade() -> None:
    held = op.get_bind().execute(
        sa.text(
            "SELECT count(*) FROM sessions "
            "WHERE status = 'open' AND exit_hold_reason IS NOT NULL"
        )
    ).scalar_one()
    if held:
        raise RuntimeError(
            f"{held} vehicle(s) are held at an exit barrier. Release the held sessions first "
            "(or force-close them); 0006 has no way to remember a hold."
        )

    op.drop_column("recognitions", "sent_session_id")
    op.drop_column("recognitions", "sent_event_id")
    op.drop_column("recognitions", "sent_direction")
    op.drop_column("recognitions", "sent_gate_id")

    op.drop_column("detections", "plate_issues")
    op.drop_column("detections", "recognition_id")
    op.drop_column("detections", "origin")

    op.drop_index("ix_sessions_held", table_name="sessions")
    op.drop_column("sessions", "released_at")
    op.drop_column("sessions", "released_by_sim")
    op.drop_column("sessions", "released_by")
    op.drop_column("sessions", "appearance_score")
    op.drop_column("sessions", "appearance_verdict")
    op.drop_column("sessions", "exit_capture_missing")
    op.drop_column("sessions", "exit_hold_reason")
    op.drop_column("sessions", "plate_out_issues")
    op.drop_column("sessions", "plate_out_readable")
    op.drop_column("sessions", "plate_in_source")
    op.drop_column("sessions", "plate_in_issues")
    op.drop_column("sessions", "plate_in_readable")
