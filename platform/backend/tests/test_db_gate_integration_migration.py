"""Migration 0007 against PostgreSQL: the gate-integration columns go away on a
downgrade to 0006 and come back on the upgrade to head (plan 4d task 2)."""

import os
import subprocess
import sys
from pathlib import Path

import psycopg
import pytest

from .db_harness import BACKEND, database_env, migrate, subprocess_env

pytestmark = pytest.mark.db

COLUMNS = {
    "sessions": {
        "plate_in_readable", "plate_in_issues", "plate_in_source",
        "plate_out_readable", "plate_out_issues",
        "exit_hold_reason", "exit_capture_missing",
        "appearance_verdict", "appearance_score",
        "released_by", "released_by_sim", "released_at",
    },
    "detections": {"origin", "recognition_id", "plate_issues"},
    "recognitions": {"sent_gate_id", "sent_direction", "sent_event_id", "sent_session_id"},
}


def _env() -> dict[str, str]:
    return subprocess_env(database_env("spl_pytest", Path(os.environ["MEDIA_DIR"])))


def _connect(env: dict[str, str]) -> psycopg.Connection:
    return psycopg.connect(
        host=env["POSTGRES_HOST"], port=env["POSTGRES_PORT"], user=env["POSTGRES_USER"],
        password=env["POSTGRES_PASSWORD"], dbname=env["POSTGRES_DB"],
    )


def _columns(env: dict[str, str], table: str) -> set[str]:
    with _connect(env) as connection:
        rows = connection.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = %s",
            (table,),
        ).fetchall()
    return {row[0] for row in rows}


def _session_indexes(env: dict[str, str]) -> set[str]:
    with _connect(env) as connection:
        rows = connection.execute(
            "SELECT indexname FROM pg_indexes WHERE tablename = 'sessions'"
        ).fetchall()
    return {row[0] for row in rows}


def _downgrade(env: dict[str, str], revision: str) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", revision],
        cwd=BACKEND, env=env, capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=300,
    )
    assert result.returncode == 0, f"{result.stdout}\n{result.stderr}"


def test_migration_0007_round_trip():
    env = _env()
    for table, columns in COLUMNS.items():
        assert columns <= _columns(env, table)
    assert "ix_sessions_held" in _session_indexes(env)
    try:
        _downgrade(env, "0006")
        for table, columns in COLUMNS.items():
            assert not columns & _columns(env, table)
        assert "ix_sessions_held" not in _session_indexes(env)
    finally:
        # later db tests in this run use spl_pytest: leave it at head
        migrate(env)
    for table, columns in COLUMNS.items():
        assert columns <= _columns(env, table)
