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


def _run(env: dict[str, str], sql: str, params=()) -> list:
    with _connect(env) as connection:
        cursor = connection.execute(sql, params)
        return cursor.fetchall() if cursor.description else []


def _insert_session(env, status, plate_in, original, exit_gate) -> int:
    [(sid,)] = _run(
        env,
        "INSERT INTO sessions (status, plate_in, plate_in_original, exit_gate, created_at) "
        "VALUES (%s, %s, %s, %s, now()) RETURNING id",
        (status, plate_in, original, exit_gate),
    )
    return sid


async def test_migration_0007_backfills_sessions_from_before_4d(fresh_db):
    """I3: an OPEN session with an exit gate was held at the arm by the pre-4d engine, and a
    plate staff corrected was typed by a person; 0007 gives both what 4d reads."""
    env = _env()
    try:
        _downgrade(env, "0006")
        held = _insert_session(env, "open", "59X112345", "59X112345", "gate-car-out")
        fixed = _insert_session(env, "open", "59X199999", "59X112345", None)
        plain = _insert_session(env, "open", "59X155555", "59X155555", None)
        done = _insert_session(env, "closed", "59X177777", "59X111111", "gate-car-out")
    finally:
        migrate(env)

    rows = {
        row[0]: row[1:]
        for row in _run(
            env,
            "SELECT id, exit_hold_reason, plate_in_source, plate_in_readable FROM sessions",
        )
    }
    assert rows[held] == ("plate_mismatch", None, None)
    assert rows[fixed] == (None, "manual", True)
    assert rows[plain] == (None, None, None)
    assert rows[done] == (None, None, None), "a closed session is history, left alone"

    from .db_helpers import api, auth_headers

    headers = await auth_headers()
    async with api() as client:
        listed = await client.get("/api/v1/sessions/held", headers=headers)
    assert [item["id"] for item in listed.json()] == [held]
    assert listed.json()[0]["held"] is True
    _run(env, "DELETE FROM sessions")  # nothing held is left for a later migration test


async def test_migration_0007_refuses_a_downgrade_while_a_vehicle_is_held(fresh_db):
    """M10: 0006 cannot remember a hold, so the downgrade stops until the vehicles are released."""
    env = _env()
    sid = _insert_session(env, "open", "59X112345", "59X112345", "gate-car-out")
    _run(env, "UPDATE sessions SET exit_hold_reason = 'plate_unreadable' WHERE id = %s", (sid,))
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "0006"],
        cwd=BACKEND, env=env, capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=300,
    )
    assert result.returncode != 0
    assert "Release the held sessions first" in result.stderr + result.stdout
    assert "exit_hold_reason" in _columns(env, "sessions"), "nothing was dropped"
    _run(env, "UPDATE sessions SET exit_hold_reason = NULL WHERE id = %s", (sid,))
    try:
        _downgrade(env, "0006")
    finally:
        migrate(env)


async def test_migration_0007_round_trip(fresh_db):
    # fresh_db: an earlier test's held session would make the downgrade refuse (M10).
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
