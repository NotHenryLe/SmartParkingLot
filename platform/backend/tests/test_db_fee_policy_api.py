"""PATCH /api/v1/settings/fee_policy/{id} with a partial body - spec 2026-09-26
section 3.3 (decision D5): the fields sent are merged onto the saved policy,
and the whole is validated."""

import pytest
from sp_schemas import UserRole

from .db_helpers import api, auth_headers

pytestmark = pytest.mark.db

MOTORBIKE_FLAT = {
    "name": "Motorbike", "vehicle_class": "motorbike", "mode": "flat", "flat_fee": 2000,
    "night_flat_fee": 3000, "night_from": "18:00:00", "curfew_at": "21:00:00",
    "overtime_block_fee": 10000, "overnight_fee": 50000,
}


async def created_policy(client, headers: dict[str, str]) -> int:
    response = await client.post(
        "/api/v1/settings/fee_policy", json=MOTORBIKE_FLAT, headers=headers
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def test_a_partial_patch_keeps_the_saved_fields(fresh_db, events):
    headers = await auth_headers(UserRole.ADMIN)
    async with api() as client:
        policy_id = await created_policy(client, headers)
        response = await client.patch(
            f"/api/v1/settings/fee_policy/{policy_id}", json={"is_active": False},
            headers=headers,
        )

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["name"], body["mode"], body["flat_fee"], body["overnight_fee"]) == (
        "Motorbike", "flat", 2000, 50000,
    )
    assert body["is_active"] is False


async def test_a_patch_that_leaves_the_policy_invalid_answers_422_at_the_field(
    fresh_db, events
):
    headers = await auth_headers(UserRole.ADMIN)
    async with api() as client:
        policy_id = await created_policy(client, headers)
        url = f"/api/v1/settings/fee_policy/{policy_id}"
        no_night_from = await client.patch(url, json={"night_from": None}, headers=headers)
        no_name = await client.patch(url, json={"name": None}, headers=headers)

    assert no_night_from.status_code == 422, no_night_from.text
    [error] = no_night_from.json()["detail"]
    assert error["loc"] == ["body"]
    assert error["msg"].split("Value error, ")[-1].startswith("night_from: ")
    assert no_name.status_code == 422, no_name.text
    assert [error["loc"] for error in no_name.json()["detail"]] == [["body", "name"]]
