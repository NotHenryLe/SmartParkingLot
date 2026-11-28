"""Retiring and restoring a node, and what a retired node may no longer do -
spec 2026-10-01 sections 2 and 4. In-process on spl_pytest (tests/conftest.py)."""

from datetime import UTC, datetime, timedelta

import pytest
from sp_schemas import NodeKind, UserRole
from sqlalchemy import select

from app.db import WorkerSessionLocal
from app.models import AuditLog, GateStatusRow

from .db_helpers import add_node, add_slot, add_zone, api, auth_headers, data, node_row

pytestmark = pytest.mark.db

IN_USE = "Point them at another node or deactivate them first."


async def audit_actions() -> list[str]:
    async with WorkerSessionLocal() as db:
        query = select(AuditLog.action).order_by(AuditLog.id)
        return list((await db.execute(query)).scalars().all())


async def test_an_unused_node_is_retired_and_restored(fresh_db, events):
    admin = await auth_headers(UserRole.ADMIN)
    await add_node("sonar-m9", NodeKind.SONAR, online=True, last_seen=datetime.now(UTC))
    async with api() as client:
        retired = await client.post("/api/v1/nodes/sonar-m9/retire", headers=admin)
        again = await client.post("/api/v1/nodes/sonar-m9/retire", headers=admin)
        restored = await client.post("/api/v1/nodes/sonar-m9/restore", headers=admin)
        twice = await client.post("/api/v1/nodes/sonar-m9/restore", headers=admin)
        missing = await client.post("/api/v1/nodes/nope/retire", headers=admin)

    assert retired.status_code == 200, retired.text
    assert retired.json()["retired_at"] is not None
    assert retired.json()["online"] is False
    assert (again.status_code, again.json()["detail"]) == (409, "Node sonar-m9 is already retired")
    assert restored.status_code == 200, restored.text
    assert (restored.json()["retired_at"], restored.json()["online"]) == (None, False)
    assert (twice.status_code, twice.json()["detail"]) == (409, "Node sonar-m9 is not retired")
    assert (missing.status_code, missing.json()["detail"]) == (404, "Node nope not found")
    assert await audit_actions() == ["node.retire", "node.restore"]
    assert [event["online"] for event in data(events, "node_health")] == [False, False]


async def test_only_an_admin_retires_a_node(fresh_db, events):
    operator = await auth_headers()
    await add_node("sonar-m9", NodeKind.SONAR)
    async with api() as client:
        response = await client.post("/api/v1/nodes/sonar-m9/retire", headers=operator)
    assert response.status_code == 403
    assert (await node_row("sonar-m9")).retired_at is None


async def test_a_node_in_use_is_not_retired(fresh_db, events):
    admin = await auth_headers(UserRole.ADMIN)
    await add_node("zone-m-9")
    await add_node("sonar-m9", NodeKind.SONAR)
    first = await add_zone("Z1", "zone-m-9")
    second = await add_zone("Z2", "zone-m-9")
    for number in range(1, 5):
        await add_slot(first, f"M9-0{number}", "sonar-m9")
    await add_slot(first, "M9-05", "sonar-m9", active=False)
    async with api() as client:
        zones = await client.post("/api/v1/nodes/zone-m-9/retire", headers=admin)
        slots = await client.post("/api/v1/nodes/sonar-m9/retire", headers=admin)

    assert (zones.status_code, zones.json()["detail"]) == (
        409, f"Node zone-m-9 is used by zones {first} and {second}. {IN_USE}"
    )
    assert (slots.status_code, slots.json()["detail"]) == (
        409, f"Node sonar-m9 is used by 4 active slots (M9-01, M9-02, M9-03, …). {IN_USE}"
    )
    assert (await node_row("zone-m-9")).retired_at is None
    assert (await node_row("sonar-m9")).retired_at is None


async def test_the_node_list_hides_retired_nodes_unless_asked(fresh_db, events):
    viewer = await auth_headers(UserRole.VIEWER)
    now = datetime.now(UTC)
    await add_node("a-online", online=True, last_seen=now)
    await add_node("b-unseen")
    await add_node("c-offline", last_seen=now - timedelta(hours=1))
    await add_node("d-retired", last_seen=now, retired_at=now)
    async with api() as client:
        default = await client.get("/api/v1/nodes", headers=viewer)
        everything = await client.get("/api/v1/nodes?include_retired=true", headers=viewer)

    assert [node["id"] for node in default.json()] == ["c-offline", "b-unseen", "a-online"]
    assert [node["id"] for node in everything.json()] == [
        "c-offline", "b-unseen", "a-online", "d-retired",
    ]


async def test_a_retired_id_cannot_be_created_again(fresh_db, events):
    operator = await auth_headers()
    await add_node("sonar-m9", NodeKind.SONAR, retired_at=datetime.now(UTC))
    await add_node("sonar-m8", NodeKind.SONAR)
    async with api() as client:
        retired = await client.post(
            "/api/v1/nodes", json={"id": "sonar-m9", "kind": "sonar"}, headers=operator
        )
        active = await client.post(
            "/api/v1/nodes", json={"id": "sonar-m8", "kind": "sonar"}, headers=operator
        )

    assert (retired.status_code, retired.json()["detail"]) == (
        409, "Node sonar-m9 exists and is retired. Restore it instead."
    )
    assert (active.status_code, active.json()["detail"]) == (409, "Node sonar-m8 already exists")


async def test_zones_and_slots_cannot_point_at_a_retired_node(fresh_db, events):
    operator = await auth_headers()
    now = datetime.now(UTC)
    await add_node("zone-m-9", retired_at=now)
    await add_node("sonar-m9", NodeKind.SONAR, retired_at=now)
    zone_id = await add_zone("Z1")
    idle = await add_slot(zone_id, "M9-01", "sonar-m9", active=False)
    async with api() as client:
        zone = await client.post(
            "/api/v1/zones",
            json={"name": "Z2", "node_id": "zone-m-9", "accepts": "motorbike"},
            headers=operator,
        )
        rewired = await client.patch(
            f"/api/v1/zones/{zone_id}", json={"node_id": "zone-m-9"}, headers=operator
        )
        slot = await client.post(
            "/api/v1/slots",
            json={"zone_id": zone_id, "code": "M9-02", "sonar_node_id": "sonar-m9"},
            headers=operator,
        )
        repointed = await client.patch(
            f"/api/v1/slots/{idle}", json={"sonar_node_id": "sonar-m9"}, headers=operator
        )
        reactivated = await client.patch(
            f"/api/v1/slots/{idle}", json={"is_active": True}, headers=operator
        )
        unhooked = await client.patch(
            f"/api/v1/slots/{idle}",
            json={"is_active": True, "sonar_node_id": None},
            headers=operator,
        )

    for refused, node_id in (
        (zone, "zone-m-9"),
        (rewired, "zone-m-9"),
        (slot, "sonar-m9"),
        (repointed, "sonar-m9"),
        (reactivated, "sonar-m9"),
    ):
        assert (refused.status_code, refused.json()["detail"]) == (
            422, f"Node {node_id} is retired"
        )
    assert unhooked.status_code == 200, unhooked.text
    assert unhooked.json()["is_active"] is True


async def test_retired_gates_leave_the_gate_strip_and_both_plans(fresh_db, events):
    viewer = await auth_headers(UserRole.VIEWER)
    config = {
        "map_xy": [0.0, 0.0], "direction": "entry", "accepts": "motorbike", "map_label": "Vào",
    }
    await add_node("gate-a", NodeKind.GATE, config=config)
    await add_node("gate-b", NodeKind.GATE, config=config, retired_at=datetime.now(UTC))
    async with WorkerSessionLocal() as db:
        db.add_all([GateStatusRow(gate_id=gate) for gate in ("gate-a", "gate-b", "gate-c")])
        await db.commit()
    async with api() as client:
        gates = await client.get("/api/v1/gates", headers=viewer)
        admin_plan = await client.get("/api/v1/lot-map", headers=viewer)
        public_plan = await client.get("/api/public/lot-plan")

    # gate-c has no node row at all, so nothing retired it.
    assert [gate["gate_id"] for gate in gates.json()] == ["gate-a", "gate-c"]
    # The direction is the node's configured one; a gate with no node has none.
    assert [gate["direction"] for gate in gates.json()] == ["entry", None]
    assert [gate["node_id"] for gate in admin_plan.json()["gates"]] == ["gate-a"]
    assert len(public_plan.json()["gates"]) == 1
