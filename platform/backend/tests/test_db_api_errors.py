"""The zone, slot and card routes answer a bad reference or a taken code before
the database refuses it - spec 2026-09-26 section 5.1."""

import pytest

from .db_helpers import api, auth_headers

pytestmark = pytest.mark.db


async def test_a_zone_naming_no_node_is_a_404(fresh_db, events):
    headers = await auth_headers()
    async with api() as client:
        created = await client.post(
            "/api/v1/zones",
            json={"name": "Z1", "node_id": "nope", "accepts": "car"},
            headers=headers,
        )
        zone = await client.post(
            "/api/v1/zones", json={"name": "Z1", "accepts": "car"}, headers=headers
        )
        patched = await client.patch(
            f"/api/v1/zones/{zone.json()['id']}", json={"node_id": "nope"}, headers=headers
        )
    assert (created.status_code, created.json()["detail"]) == (404, "Node nope not found")
    assert zone.status_code == 201, zone.text
    assert (patched.status_code, patched.json()["detail"]) == (404, "Node nope not found")


async def test_a_slot_is_checked_for_its_zone_its_node_and_its_code(fresh_db, events):
    headers = await auth_headers()
    async with api() as client:
        zone = await client.post(
            "/api/v1/zones", json={"name": "Z1", "accepts": "car"}, headers=headers
        )
        zone_id = zone.json()["id"]

        async def create(**body):
            return await client.post(
                "/api/v1/slots", json={"zone_id": zone_id, **body}, headers=headers
            )

        async def patch(slot_id: int, **body):
            return await client.patch(f"/api/v1/slots/{slot_id}", json=body, headers=headers)

        no_zone = await client.post(
            "/api/v1/slots", json={"zone_id": 999, "code": "Z1-01"}, headers=headers
        )
        no_node = await create(code="Z1-01", sonar_node_id="nope")
        first = await create(code="Z1-01")
        second = await create(code="Z1-02")
        taken = await create(code="Z1-01")
        renamed = await patch(second.json()["id"], code="Z1-01")
        repointed = await patch(second.json()["id"], sonar_node_id="nope")
        kept = await patch(second.json()["id"], code="Z1-02")

    assert (no_zone.status_code, no_zone.json()["detail"]) == (404, "Zone 999 not found")
    assert (no_node.status_code, no_node.json()["detail"]) == (404, "Node nope not found")
    assert (first.status_code, second.status_code) == (201, 201), second.text
    for refused in (taken, renamed):
        assert (refused.status_code, refused.json()["detail"]) == (
            409, "Slot code 'Z1-01' already exists",
        )
    assert (repointed.status_code, repointed.json()["detail"]) == (404, "Node nope not found")
    assert kept.status_code == 200, kept.text
