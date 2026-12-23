"""Shared test setup: the db marker, the throwaway database and the recorded admin events - spec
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

import contextlib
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

# app.main creates settings.media_dir when it is imported, and the default is the
# container's /app/media: a CI runner cannot create it, and on Windows it lands in
# D:\app\media. Every run gets a throwaway folder instead, removed at the end.
_media = Path(tempfile.mkdtemp(prefix="spl-pytest-media-"))
os.environ["MEDIA_DIR"] = str(_media)

if ADMIN_URL:
    _variables = database_env(TEST_DATABASE, _media)
    try:
        recreate_database(TEST_DATABASE)
        migrate(subprocess_env(_variables))
    except Exception:
        shutil.rmtree(_media, ignore_errors=True)
        with contextlib.suppress(Exception):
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
    if config.getoption("markexpr") == "db":
        raise pytest.UsageError(SKIP_REASON)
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
    loop; the redis client and the gates' photos and waiting taps go too, for the
    same reason. Refuses to run - and
    refuses to touch app.db.engine's database - unless it names spl_pytest, so
    a forgotten db marker or a misconfigured environment cannot empty a real
    database.
    """
    if not ADMIN_URL:
        pytest.fail(
            "fresh_db needs the throwaway test database: mark the test db "
            "(platform/check.py --only db)"
        )

    from sqlalchemy import text

    from app import db as app_db
    from app.core import bus
    from app.services import gate_taps

    if app_db.engine.url.database != TEST_DATABASE:
        pytest.fail(
            f"fresh_db refuses to empty {app_db.engine.url.database!r}: only "
            f"{TEST_DATABASE!r} may be emptied"
        )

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
    await gate_taps.stop()
    await bus.close_redis()
    await app_db.dispose_engines()


@pytest.fixture
def events(monkeypatch) -> list[dict]:
    """Every admin event the app publishes, in order, recorded instead of sent;
    the session engine's gate commands are dropped. So what the engine decided
    shows in the database and in these, and nothing reaches redis or the
    broker (spec 2026-09-24 section 6.1)."""
    from app.core import bus
    from app.services import session_engine

    published: list[dict] = []

    async def record(channel: str, payload: dict) -> None:
        published.append(payload)

    async def no_command(gate_id, action, reason, session_id=None) -> None:
        return None

    monkeypatch.setattr(bus, "publish", record)
    monkeypatch.setattr(session_engine, "send_gate_command", no_command)
    return published


@pytest.fixture
def commands(events, monkeypatch) -> list[tuple]:
    """The gate commands the engine sends, recorded (after `events` has dropped them)."""
    from app.services import session_engine

    sent: list[tuple] = []

    async def record(gate_id, action, reason, session_id=None) -> None:
        sent.append((gate_id, action, reason, session_id))

    monkeypatch.setattr(session_engine, "send_gate_command", record)
    return sent


@pytest.fixture
def recognizer(monkeypatch):
    """The recognizer's stand-in (db_helpers.Recognizer), in place of the HTTP call to it."""
    from app.services import recognizer_client

    from .db_helpers import Recognizer

    stub = Recognizer()
    monkeypatch.setattr(recognizer_client, "analyze", stub.analyze)
    return stub


@pytest.fixture
async def photo_gates(fresh_db, commands, recognizer, monkeypatch):
    """The four lanes switched on to send photos, an empty lot, and nothing published or
    stored."""
    from app.config import settings
    from app.services import ingestor

    from .db_helpers import ROOMY, add_lanes
    from .test_gate_token import SECRET

    async def snapshot(_session):
        return ROOMY

    monkeypatch.setattr(ingestor, "availability_snapshot", snapshot)
    monkeypatch.setattr(settings, "gate_capture_secret", SECRET)
    folder = _media / "recognitions"
    shutil.rmtree(folder, ignore_errors=True)
    await add_lanes(sends_images=True)
    yield
    shutil.rmtree(folder, ignore_errors=True)
