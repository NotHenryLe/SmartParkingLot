"""Retained heartbeats are replayed on every backend restart - the MQTT
contract keeps node health retained - so the same (ts, node_id) row arrives
again and must be ignored, not raised as a duplicate key."""

import asyncio
from datetime import UTC, datetime

from sp_schemas.mqtt import NodeHealth
from sqlalchemy.dialects import postgresql

from app.services import health as health_service
from app.services import ingestor
from app.services.health import HealthOutcome, node_health_insert, record_health


def test_a_replayed_heartbeat_is_ignored_not_an_error():
    ts = datetime(2026, 9, 8, 12, 52, 31, tzinfo=UTC)
    statement = node_health_insert("zone-m-1", ts, NodeHealth(online=True, cpu_pct=12.5))
    sql = str(statement.compile(dialect=postgresql.dialect()))
    assert "INSERT INTO node_health" in sql
    assert "ON CONFLICT (ts, node_id) DO NOTHING" in sql
    # record_health calls .first() on the result to tell a new row from a
    # replay. Without RETURNING that raises ResourceClosedError, so every
    # heartbeat would fail - and the fake-session test below cannot see it.
    assert "RETURNING" in sql


class _NoRowResult:
    """What `await session.execute(...)` returns for a RETURNING insert that
    hit the conflict: no row came back, because nothing was inserted."""

    def first(self):
        return None


class _RefusesEverythingElseSession:
    """A replayed heartbeat must be recognised from execute()'s result alone,
    before the node is touched at all. get/add/flush would only be reached by
    code that still registers or updates the node unconditionally - exactly
    the bug this test guards against - so each one fails the test if called."""

    async def execute(self, statement):
        return _NoRowResult()

    async def get(self, *args, **kwargs):
        raise AssertionError("record_health touched the node for a replayed heartbeat")

    def add(self, *args, **kwargs):
        raise AssertionError("record_health touched the node for a replayed heartbeat")

    async def flush(self, *args, **kwargs):
        raise AssertionError("record_health touched the node for a replayed heartbeat")


def test_a_replayed_heartbeat_changes_nothing():
    """This must fail if the idempotent insert is ever reverted to a plain
    session.add(NodeHealthRow(...)): that call cannot report back whether it
    inserted a row, so record_health would have no way to stop before
    touching the node."""

    async def scenario():
        ts = datetime(2026, 9, 8, 12, 52, 31, tzinfo=UTC)
        return await record_health(
            _RefusesEverythingElseSession(), "zone-m-1", NodeHealth(online=True, ts=ts)
        )

    assert asyncio.run(scenario()) is HealthOutcome.IGNORED


class _NoDatabaseSession:
    """A replayed online heartbeat must be dropped before any SQL at all: no
    history row and no node read (spec 2026-10-01 section 3.1)."""

    async def execute(self, statement):
        raise AssertionError("a replayed online heartbeat reached the database")

    async def get(self, *args, **kwargs):
        raise AssertionError("a replayed online heartbeat read the node")


def test_a_replayed_online_heartbeat_touches_nothing():
    async def scenario():
        return await record_health(
            _NoDatabaseSession(), "zone-m-1", NodeHealth(online=True), retained=True
        )

    assert asyncio.run(scenario()) is HealthOutcome.IGNORED


class _NoCommitSession:
    async def commit(self):
        raise AssertionError("_on_node_health committed a message that wrote nothing")


def test_an_ignored_message_is_not_committed(monkeypatch):
    """2a follow-ups section 4: nothing written, nothing to commit."""
    seen = {}

    async def ignored(session, node_id, health, *, retained=False):
        seen.update(node_id=node_id, retained=retained)
        return HealthOutcome.IGNORED

    monkeypatch.setattr(health_service, "record_health", ignored)
    asyncio.run(
        ingestor._on_node_health(
            _NoCommitSession(), "zone-m-1", b'{"online": true}', retained=True
        )
    )
    assert seen == {"node_id": "zone-m-1", "retained": True}


def test_handle_passes_the_retain_flag_to_node_health(monkeypatch):
    calls = []

    async def on_node_health(session, node_id, payload, *, retained=False):
        calls.append((node_id, payload, retained))

    class _Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

    monkeypatch.setattr(ingestor, "_on_node_health", on_node_health)
    monkeypatch.setattr(ingestor, "WorkerSessionLocal", _Session)
    asyncio.run(ingestor.handle("spl/v1/node/zone-m-1/health", b"{}", retained=True))
    asyncio.run(ingestor.handle("spl/v1/node/zone-m-1/health", b"{}"))
    assert calls == [("zone-m-1", b"{}", True), ("zone-m-1", b"{}", False)]
