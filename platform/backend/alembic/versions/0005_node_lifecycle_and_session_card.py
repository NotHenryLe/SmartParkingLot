"""Node retirement, what a session remembers about its card, and the exit_ts index.

Spec: docs/superpowers/specs/2026-10-01-node-lifecycle-and-session-contract-2c4-design.md
sections 2.1, 5.4 and 9.1

- nodes.retired_at: set when an admin retires a node.
- sessions.card_kind, tag_plate and tag_mismatch: written at entry from now on.
  Existing rows are backfilled from today's join, and tag_mismatch from the
  engine's own tag_vehicle_mismatch alerts, which are never expired - so the
  backfill replays what the engine decided, not a strict plate compare. A
  closed session from before this migration gets its tag's registration as of
  now, which is what the API showed for it until now.
- ix_sessions_exit_ts: the revenue and time-bucket stats range on exit_ts.

No inspector guards: 0001 is frozen, so no database has these columns before
this migration runs.

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

CARD_KIND = sa.Enum("guest", "registered", name="cardkind", native_enum=False, length=32)


def upgrade() -> None:
    op.add_column("nodes", sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("sessions", sa.Column("card_kind", CARD_KIND, nullable=True))
    op.add_column("sessions", sa.Column("tag_plate", sa.String(16), nullable=True))
    op.add_column(
        "sessions",
        sa.Column("tag_mismatch", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.execute(
        "UPDATE sessions s SET card_kind = c.kind FROM cards c WHERE c.uid = s.card_uid"
    )
    op.execute(
        "UPDATE sessions s SET tag_plate = v.plate_norm "
        "FROM cards c JOIN vehicles v ON v.id = c.vehicle_id "
        "WHERE c.uid = s.card_uid AND c.kind = 'registered'"
    )
    op.execute(
        "UPDATE sessions s SET tag_mismatch = TRUE WHERE EXISTS ("
        "SELECT 1 FROM alerts a WHERE a.kind = 'tag_vehicle_mismatch' "
        "AND a.entity = 'session' AND a.entity_id = s.id::text)"
    )
    op.create_index("ix_sessions_exit_ts", "sessions", ["exit_ts"])


def downgrade() -> None:
    op.drop_index("ix_sessions_exit_ts", table_name="sessions")
    op.drop_column("sessions", "tag_mismatch")
    op.drop_column("sessions", "tag_plate")
    op.drop_column("sessions", "card_kind")
    op.drop_column("nodes", "retired_at")
