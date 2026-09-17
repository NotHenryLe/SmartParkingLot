"""Retained heartbeats are replayed on every backend restart - the MQTT
contract keeps node health retained - so the same (ts, node_id) row arrives
again and must be ignored, not raised as a duplicate key."""

import asyncio
from datetime import datetime, timezone

from sp_schemas.mqtt import NodeHealth
from sqlalchemy.dialects import postgresql

from app.services.health import node_health_insert, record_health


def test_a_replayed_heartbeat_is_ignored_not_an_error():
    ts = datetime(2026, 9, 8, 12, 52, 31, tzinfo=timezone.utc)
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
        ts = datetime(2026, 9, 8, 12, 52, 31, tzinfo=timezone.utc)
        return await record_health(
            _RefusesEverythingElseSession(), "zone-m-1", NodeHealth(online=True, ts=ts)
        )

    assert asyncio.run(scenario()) is False
