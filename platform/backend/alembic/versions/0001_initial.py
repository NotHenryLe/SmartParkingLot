"""Initial schema: relational tables, hypertables, indexes, retention.

Revision ID: 0001
Revises:
Create Date: 2026-09-07

Frozen in plan 2a (spec docs/superpowers/specs/2026-09-15-lot-map-2a-design.md
section 6). Until then upgrade() built the tables with
SQLModel.metadata.create_all() from the LIVE models, so every later model change
also reached a fresh database through this migration, and migration 0002
needed inspector guards to survive that. The tables now come from
0001_initial_schema.sql: the exact DDL create_all() produced from the models at
commit a721d07, captured with pg_dump. A schema change is always a new
migration; neither this file nor the SQL file is edited for one.
"""

import re
from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCHEMA_SQL = Path(__file__).with_name("0001_initial_schema.sql")

#: models.HYPERTABLES and models.RETENTION_DAYS as they stood at 0001, frozen for
#: the same reason as the DDL.
HYPERTABLES: dict[str, str] = {
    "slot_events": "ts",
    "sensor_readings": "ts",
    "detections": "ts",
    "node_health": "ts",
}
RETENTION_DAYS: dict[str, int] = {
    "sensor_readings": 30,
    "node_health": 30,
    "slot_events": 365,
    "detections": 365,
}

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


def _statements(sql: str) -> list[str]:
    """Split pg_dump output into statements: each one ends with ';' at the end
    of a line. Refuses dollar-quoted bodies, which that rule cannot split."""
    if "$$" in sql:
        raise ValueError("0001_initial_schema.sql contains a dollar-quoted body")
    statements: list[str] = []
    current: list[str] = []
    for line in sql.splitlines():
        if not line.strip() or line.lstrip().startswith("--"):
            continue
        current.append(line)
        if line.rstrip().endswith(";"):
            statements.append("\n".join(current))
            current = []
    if current:
        raise ValueError("0001_initial_schema.sql ends in the middle of a statement")
    return statements


def _tables(sql: str) -> list[str]:
    return re.findall(r"^CREATE TABLE public\.(\w+) \(", sql, flags=re.MULTILINE)


def upgrade() -> None:
    connection = op.get_bind()

    connection.execute(sa.text("CREATE EXTENSION IF NOT EXISTS timescaledb CASCADE"))
    for statement in _statements(SCHEMA_SQL.read_text(encoding="utf-8")):
        connection.exec_driver_sql(statement)

    for table, column in HYPERTABLES.items():
        connection.execute(
            sa.text(
                f"SELECT create_hypertable('{table}', '{column}', "
                "if_not_exists => TRUE, migrate_data => TRUE)"
            )
        )

    for statement in HYPERTABLE_INDEXES:
        connection.execute(sa.text(statement))

    # FR-7.9 / NFR-7. Sessions are never expired and are deliberately absent.
    for table, days in RETENTION_DAYS.items():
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
    for table in RETENTION_DAYS:
        connection.execute(
            sa.text(f"SELECT remove_retention_policy('{table}', if_exists => TRUE)")
        )
    for table in reversed(_tables(SCHEMA_SQL.read_text(encoding="utf-8"))):
        connection.execute(sa.text(f"DROP TABLE IF EXISTS public.{table} CASCADE"))
