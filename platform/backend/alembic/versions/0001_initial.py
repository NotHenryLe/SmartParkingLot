"""Initial schema: relational tables, hypertables, indexes, retention.

Revision ID: 0001
Revises:
Create Date: 2026-09-07

The tables themselves are created from SQLModel.metadata rather than being
retyped here. Doc 06 rule 1 says a shape is defined exactly once; a hand-copied
DDL block would be a second definition of every column, free to drift from the
models the code actually uses. Everything Alembic cannot derive - the TimescaleDB
hypertables, the composite indexes and the retention policies - is explicit.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlmodel import SQLModel

from app import models  # noqa: F401  - registers the tables

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

HYPERTABLE_INDEXES = [
    # Doc 06 section 4.2 names the first two explicitly; the rest follow the
    # access patterns the dashboard and the evaluation queries actually use.
    "CREATE INDEX IF NOT EXISTS ix_slot_events_slot_ts ON slot_events (slot_id, ts DESC)",
    "CREATE INDEX IF NOT EXISTS ix_slot_events_source_ts ON slot_events (source, ts DESC)",
    "CREATE INDEX IF NOT EXISTS ix_slot_events_state_ts ON slot_events (state, ts DESC)",
    "CREATE INDEX IF NOT EXISTS ix_sensor_readings_slot_ts ON sensor_readings (slot_id, ts DESC)",
    "CREATE INDEX IF NOT EXISTS ix_sensor_readings_node_ts ON sensor_readings (node_id, ts DESC)",
    "CREATE INDEX IF NOT EXISTS ix_detections_gate_ts ON detections (gate_id, ts DESC)",
    "CREATE INDEX IF NOT EXISTS ix_detections_session ON detections (session_id)",
    "CREATE INDEX IF NOT EXISTS ix_node_health_node_ts ON node_health (node_id, ts DESC)",
]


def upgrade() -> None:
    connection = op.get_bind()

    connection.execute(sa.text("CREATE EXTENSION IF NOT EXISTS timescaledb CASCADE"))
    SQLModel.metadata.create_all(connection)

    for table, column in models.HYPERTABLES.items():
        connection.execute(
            sa.text(
                f"SELECT create_hypertable('{table}', '{column}', "
                "if_not_exists => TRUE, migrate_data => TRUE)"
            )
        )

    for statement in HYPERTABLE_INDEXES:
        connection.execute(sa.text(statement))

    # FR-7.9 / NFR-7. Sessions are never expired and are deliberately absent.
    for table, days in models.RETENTION_DAYS.items():
        connection.execute(
            sa.text(
                f"SELECT add_retention_policy('{table}', INTERVAL '{days} days', "
                "if_not_exists => TRUE)"
            )
        )

    # One active fee policy so a session can be closed on a fresh install.
    # Defaults express OD-4's "time-based, VND/hour": 15 minutes free, then
    # 10 000 VND for each started hour, capped at 100 000 VND per day.
    connection.execute(
        sa.text(
            """
            INSERT INTO fee_policy (name, free_minutes, first_block_minutes,
                first_block_fee, additional_block_minutes, additional_block_fee,
                daily_cap, currency, is_active)
            SELECT 'Default hourly', 15, 60, 10000, 60, 10000, 100000, 'VND', TRUE
            WHERE NOT EXISTS (SELECT 1 FROM fee_policy)
            """
        )
    )


def downgrade() -> None:
    connection = op.get_bind()
    for table in models.RETENTION_DAYS:
        connection.execute(
            sa.text(f"SELECT remove_retention_policy('{table}', if_exists => TRUE)")
        )
    SQLModel.metadata.drop_all(connection)
