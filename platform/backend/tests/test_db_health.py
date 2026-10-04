"""Heartbeats and LWTs against PostgreSQL - spec 2026-10-01 section 3.

In-process on spl_pytest (tests/conftest.py). The events fixture records the
admin events instead of sending them."""

from datetime import UTC, datetime, timedelta

import pytest
from sp_schemas import AlertKind, NodeKind
from sp_schemas.mqtt import NodeHealth
from sqlalchemy import func, select

from app.db import WorkerSessionLocal
from app.models import Alert, NodeHealthRow
from app.services import health
from app.services.health import HealthOutcome

from .db_helpers import add_node, data, node_row

pytestmark = pytest.mark.db


class _Log:
    """Stands in for health.log, keeping only the warnings."""

    def __init__(self) -> None:
        self.warnings: list[str] = []

    def warning(self, message, *args, **kwargs) -> None:
        self.warnings.append(message)

    def info(self, *args, **kwargs) -> None:
        pass

    def debug(self, *args, **kwargs) -> None:
        pass


@pytest.fixture
def log(monkeypatch) -> _Log:
    """A fresh record of warnings, and no retired node already warned about."""
    recorder = _Log()
    monkeypatch.setattr(health, "log", recorder)
    monkeypatch.setattr(health, "_warned_retired", set())
    return recorder


def ago(minutes: float) -> datetime:
    return datetime.now(UTC) - timedelta(minutes=minutes)


async def beat(node_id: str, message: NodeHealth, *, retained: bool = False) -> HealthOutcome:
    async with WorkerSessionLocal() as db:
        outcome = await health.record_health(db, node_id, message, retained=retained)
        await db.commit()
        return outcome


async def history(node_id: str) -> int:
    async with WorkerSessionLocal() as db:
        query = select(func.count()).select_from(NodeHealthRow).where(
            NodeHealthRow.node_id == node_id
        )
        return (await db.execute(query)).scalar_one()


async def offline_alerts() -> int:
    async with WorkerSessionLocal() as db:
        query = select(func.count()).select_from(Alert).where(
            Alert.kind == AlertKind.NODE_OFFLINE
        )
        return (await db.execute(query)).scalar_one()


async def test_a_replayed_online_heartbeat_brings_no_node_online(fresh_db, events, log):
    """M5 (2a follow-ups section 2): after seed --reset or the 30-day retention
    the replayed heartbeat's row is gone, so the idempotent insert no longer
    catches it. The retain flag does."""
    seen = ago(60)
    await add_node("zone-m-1", online=False, last_seen=seen)
    outcome = await beat("zone-m-1", NodeHealth(online=True, ts=ago(1)), retained=True)
    node = await node_row("zone-m-1")
    assert outcome is HealthOutcome.IGNORED
    assert (node.online, node.last_seen) == (False, seen)
    assert await history("zone-m-1") == 0
    assert events == []


async def test_a_replayed_message_never_registers_a_node(fresh_db, events, log):
    for message in (NodeHealth(online=True, ts=ago(1)), NodeHealth(online=False)):
        assert await beat("zone-x-9", message, retained=True) is HealthOutcome.IGNORED
    assert await node_row("zone-x-9") is None


async def test_a_replayed_lwt_takes_an_online_node_offline(fresh_db, events, log):
    """An LWT the backend missed while it was down still counts, without
    moving last_seen or writing history."""
    seen = ago(0.2)
    await add_node("zone-m-1", online=True, last_seen=seen)
    outcome = await beat("zone-m-1", NodeHealth(online=False), retained=True)
    node = await node_row("zone-m-1")
    assert outcome is HealthOutcome.CHANGED
    assert (node.online, node.last_seen) == (False, seen)
    assert await history("zone-m-1") == 0
    assert await offline_alerts() == 1
    assert [event["online"] for event in data(events, "node_health")] == [False]


async def test_a_replayed_lwt_for_an_offline_node_changes_nothing(fresh_db, events, log):
    """The not-online guard in _apply_replayed: without it every backend restart
    would raise a node_offline alert again for each dead node whose LWT is still
    retained on the broker."""
    seen = ago(60)
    await add_node("zone-m-1", online=False, last_seen=seen)
    outcome = await beat("zone-m-1", NodeHealth(online=False), retained=True)
    node = await node_row("zone-m-1")
    assert outcome is HealthOutcome.IGNORED
    assert (node.online, node.last_seen) == (False, seen)
    assert await history("zone-m-1") == 0
    assert await offline_alerts() == 0
    assert events == []


async def test_a_live_heartbeat_from_a_retired_node_is_history_only(fresh_db, events, log):
    seen = ago(60)
    await add_node(
        "zone-m-1", online=False, last_seen=seen, retired_at=ago(30), fw_version="1.0"
    )
    first = await beat("zone-m-1", NodeHealth(online=True, ts=ago(2), fw_version="2.0"))
    second = await beat("zone-m-1", NodeHealth(online=True, ts=ago(1), fw_version="2.0"))
    node = await node_row("zone-m-1")
    assert (first, second) == (HealthOutcome.RECORDED, HealthOutcome.RECORDED)
    assert (node.online, node.last_seen, node.fw_version) == (False, seen, "1.0")
    assert await history("zone-m-1") == 2
    assert log.warnings == ["heartbeat from retired node"]
    assert events == []


async def test_an_older_live_heartbeat_leaves_the_node_alone(fresh_db, events, log):
    seen = ago(0.1)
    await add_node("zone-m-1", online=True, last_seen=seen)
    outcome = await beat("zone-m-1", NodeHealth(online=False, ts=ago(5)))
    node = await node_row("zone-m-1")
    assert outcome is HealthOutcome.RECORDED
    assert (node.online, node.last_seen) == (True, seen)
    assert await history("zone-m-1") == 1
    assert await offline_alerts() == 0


async def test_a_live_lwt_takes_a_node_offline_whatever_its_clock_says(fresh_db, events, log):
    """Spec 2026-10-01 section 3.3 and decision E4: only a heartbeat whose own ts
    is older than last_seen is history only. An LWT carries no ts, so it is
    stamped with the server's clock; a node whose clock runs ahead has a
    last_seen in the future, and the LWT must still take it offline. It is not a
    sighting, so last_seen stays where it was."""
    seen = datetime.now(UTC) + timedelta(minutes=5)
    await add_node("zone-m-1", online=True, last_seen=seen)
    outcome = await beat("zone-m-1", NodeHealth(online=False))
    node = await node_row("zone-m-1")
    assert outcome is HealthOutcome.CHANGED
    assert (node.online, node.last_seen) == (False, seen)
    assert await offline_alerts() == 1
    assert await history("zone-m-1") == 1
    assert [event["online"] for event in data(events, "node_health")] == [False]


async def test_a_live_heartbeat_registers_an_unknown_node(fresh_db, events, log):
    outcome = await beat("sonar-x9", NodeHealth(online=True, ts=ago(0.1)))
    node = await node_row("sonar-x9")
    assert outcome is HealthOutcome.CHANGED
    assert (node.kind, node.online) == (NodeKind.SONAR, True)


async def test_the_sweep_skips_a_retired_node(fresh_db, events, log):
    await add_node("zone-m-1", online=True, last_seen=ago(60), retired_at=ago(1))
    async with WorkerSessionLocal() as db:
        assert await health.sweep_offline(db) == 0
    assert (await node_row("zone-m-1")).online is True
    assert await offline_alerts() == 0
