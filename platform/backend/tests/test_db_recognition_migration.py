"""Migration 0006 against PostgreSQL: the recognition tables go away on a
downgrade to 0005 and come back on the upgrade to head (plan 4c task 5)."""

import os
import subprocess
import sys
from pathlib import Path

import psycopg
import pytest

from .db_harness import BACKEND, database_env, migrate, subprocess_env

pytestmark = pytest.mark.db

TABLES = {"recognitions", "recognition_settings"}


def _env() -> dict[str, str]:
    return subprocess_env(database_env("spl_pytest", Path(os.environ["MEDIA_DIR"])))


def _tables(env: dict[str, str]) -> set[str]:
    with psycopg.connect(
        host=env["POSTGRES_HOST"], port=env["POSTGRES_PORT"], user=env["POSTGRES_USER"],
        password=env["POSTGRES_PASSWORD"], dbname=env["POSTGRES_DB"],
    ) as connection:
        rows = connection.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
        ).fetchall()
    return {row[0] for row in rows}


def _downgrade(env: dict[str, str], revision: str) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", revision],
        cwd=BACKEND, env=env, capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=300,
    )
    assert result.returncode == 0, f"{result.stdout}\n{result.stderr}"


async def test_migration_0006_round_trip(fresh_db):
    # fresh_db: the downgrade passes through 0007, which refuses while a session is held.
    env = _env()
    assert TABLES <= _tables(env)
    try:
        _downgrade(env, "0005")
        assert not TABLES & _tables(env)
    finally:
        # later db tests in this run use spl_pytest: leave it at head
        migrate(env)
    assert TABLES <= _tables(env)
