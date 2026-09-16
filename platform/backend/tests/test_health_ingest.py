"""Retained heartbeats are replayed on every backend restart - the MQTT
contract keeps node health retained - so the same (ts, node_id) row arrives
again and must be ignored, not raised as a duplicate key."""

from datetime import datetime, timezone

from sp_schemas.mqtt import NodeHealth
from sqlalchemy.dialects import postgresql

from app.services.health import node_health_insert


def test_a_replayed_heartbeat_is_ignored_not_an_error():
    ts = datetime(2026, 9, 8, 12, 52, 31, tzinfo=timezone.utc)
    statement = node_health_insert("zone-m-1", ts, NodeHealth(online=True, cpu_pct=12.5))
    sql = str(statement.compile(dialect=postgresql.dialect()))
    assert "INSERT INTO node_health" in sql
    assert "ON CONFLICT (ts, node_id) DO NOTHING" in sql
