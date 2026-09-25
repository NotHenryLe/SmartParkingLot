"""Shared test setup: the db marker and the throwaway database - spec
2026-09-24 section 3.3.

A test marked db needs PostgreSQL. It runs only when SPL_TEST_PG_ADMIN_URL
names a throwaway server - platform/check.py --only db starts one, and the
GitHub workflow's db job runs one - and is skipped otherwise, so a plain pytest
stays database-free.

With that URL set, importing this module creates the database spl_pytest,
migrates it, and points the POSTGRES_* variables at it. It has to happen here:
pytest imports conftest.py before any test module, and the app builds its
engines from settings the first time `app` is imported.
"""

import os
import shutil
import tempfile
from pathlib import Path

import pytest

from .db_harness import (
    ADMIN_URL,
    database_env,
    drop_database,
    migrate,
    recreate_database,
    subprocess_env,
)

TEST_DATABASE = "spl_pytest"
SKIP_REASON = "no test database: run platform/check.py --only db"

if ADMIN_URL:
    _media = Path(tempfile.mkdtemp(prefix="spl-pytest-media-"))
    _variables = database_env(TEST_DATABASE, _media)
    try:
        recreate_database(TEST_DATABASE)
        migrate(subprocess_env(_variables))
    except Exception:
        shutil.rmtree(_media, ignore_errors=True)
        drop_database(TEST_DATABASE)
        raise
    os.environ.update(_variables)


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers", "db: needs a throwaway PostgreSQL (platform/check.py --only db)"
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if ADMIN_URL:
        return
    skip = pytest.mark.skip(reason=SKIP_REASON)
    for item in items:
        if item.get_closest_marker("db") is not None:
            item.add_marker(skip)


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    if ADMIN_URL:
        drop_database(TEST_DATABASE)
        shutil.rmtree(_media, ignore_errors=True)


@pytest.fixture
async def fresh_db():
    """spl_pytest, emptied, for one in-process test.

    Before the test every table but alembic_version is truncated. After it the
    app's engines are disposed, because asyncpg connections belong to the
    event loop that opened them and pytest-asyncio gives every test a new
    loop; the redis client goes too, for the same reason.
    """
    from sqlalchemy import text

    from app import db as app_db
    from app.core import bus

    async with app_db.engine.begin() as connection:
        tables = (
            await connection.execute(
                text(
                    "SELECT tablename FROM pg_tables "
                    "WHERE schemaname = 'public' AND tablename <> 'alembic_version'"
                )
            )
        ).scalars().all()
        await connection.execute(text(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE"))
    yield
    await bus.close_redis()
    await app_db.dispose_engines()
