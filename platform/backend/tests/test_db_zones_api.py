"""A zone owns its vehicle class, and a dashboard slot can be placed on the lot
plan - spec 2026-10-01 sections 6 and 7. In-process on spl_pytest
(tests/conftest.py)."""

import pytest
from sp_schemas import LotFeatureKind, VehicleClass
from sqlalchemy import select

from app.db import WorkerSessionLocal
from app.models import LotFeature, Slot

from .db_helpers import CAR, MOTO, add_slot, add_zone, api, auth_headers

pytestmark = pytest.mark.db

QUAD = [[1.0, 1.0], [3.2, 1.0], [3.2, 2.0], [1.0, 2.0]]
OFF_THE_LOT = [[1.0, 1.0], [3.2, 1.0], [512.0, 10.0], [1.0, 2.0]]


async def slot_classes(zone_id: int) -> list[VehicleClass]:
    async with WorkerSessionLocal() as db:
        query = select(Slot.accepts).where(Slot.zone_id == zone_id).order_by(Slot.code)
        return list((await db.execute(query)).scalars().all())


async def add_road() -> None:
    """One lot feature, so the box a plan position must lie in is x 0 to 40,
    z 0 to 20."""
    async with WorkerSessionLocal() as db:
        db.add(
            LotFeature(
                kind=LotFeatureKind.ROAD,
                label="Road",
                polygon=[[0.0, 0.0], [40.0, 0.0], [40.0, 20.0], [0.0, 20.0]],
            )
        )
        await db.commit()


async def test_a_zone_is_created_with_its_class(fresh_db, events):
    headers = await auth_headers()
    async with api() as client:
        created = await client.post(
            "/api/v1/zones", json={"name": "M9", "accepts": "motorbike"}, headers=headers
        )
        unclassed = await client.post("/api/v1/zones", json={"name": "M8"}, headers=headers)
        listed = await client.get("/api/v1/zones", headers=headers)

    assert created.status_code == 201, created.text
    assert created.json()["accepts"] == "motorbike"
    assert unclassed.status_code == 422
    assert [zone["accepts"] for zone in listed.json()] == ["motorbike"]


async def test_a_zone_with_active_slots_keeps_its_class(fresh_db, events):
    headers = await auth_headers()
    zone_id = await add_zone("M9", accepts=MOTO)
    await add_slot(zone_id, "M9-01")
    await add_slot(zone_id, "M9-02")
    async with api() as client:
        reclassed = await client.patch(
            f"/api/v1/zones/{zone_id}", json={"accepts": "car"}, headers=headers
        )
        nulled = await client.patch(
            f"/api/v1/zones/{zone_id}", json={"accepts": None}, headers=headers
        )
        renamed = await client.patch(
            f"/api/v1/zones/{zone_id}",
            json={"accepts": "motorbike", "name": "M9b"},
            headers=headers,
        )

    assert (reclassed.status_code, reclassed.json()["detail"]) == (
        409, "Zone M9 has 2 active slots; deactivate them first"
    )
    assert nulled.status_code == 422
    assert renamed.status_code == 200, renamed.text
    assert await slot_classes(zone_id) == [MOTO, MOTO]


async def test_a_class_change_reclasses_the_zones_inactive_slots(fresh_db, events):
    headers = await auth_headers()
    zone_id = await add_zone("M9", accepts=MOTO)
    await add_slot(zone_id, "M9-01", active=False)
    await add_slot(zone_id, "M9-02", active=False)
    async with api() as client:
        reclassed = await client.patch(
            f"/api/v1/zones/{zone_id}", json={"accepts": "car"}, headers=headers
        )
        created = await client.post(
            "/api/v1/slots", json={"zone_id": zone_id, "code": "M9-03"}, headers=headers
        )
        back = await client.patch(
            f"/api/v1/zones/{zone_id}", json={"accepts": "motorbike"}, headers=headers
        )

    assert reclassed.status_code == 200, reclassed.text
    assert reclassed.json()["accepts"] == "car"
    assert created.json()["accepts"] == "car"
    assert (back.status_code, back.json()["detail"]) == (
        409, "Zone M9 has 1 active slot; deactivate it first"
    )
    assert await slot_classes(zone_id) == [CAR, CAR, CAR]


async def test_a_plan_position_inside_the_lot_is_saved_and_can_be_cleared(fresh_db, events):
    headers = await auth_headers()
    await add_road()
    zone_id = await add_zone("M9")
    async with api() as client:
        created = await client.post(
            "/api/v1/slots",
            json={"zone_id": zone_id, "code": "M9-01", "map_polygon": QUAD},
            headers=headers,
        )
        slot_id = created.json()["id"]
        cleared = await client.patch(
            f"/api/v1/slots/{slot_id}", json={"map_polygon": None}, headers=headers
        )
        moved = await client.patch(
            f"/api/v1/slots/{slot_id}", json={"map_polygon": OFF_THE_LOT}, headers=headers
        )
        refused = await client.post(
            "/api/v1/slots",
            json={"zone_id": zone_id, "code": "M9-02", "map_polygon": OFF_THE_LOT},
            headers=headers,
        )
        three = await client.patch(
            f"/api/v1/slots/{slot_id}", json={"map_polygon": QUAD[:3]}, headers=headers
        )

    assert created.status_code == 201, created.text
    assert created.json()["map_polygon"] == QUAD
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["map_polygon"] is None
    off = "Point 3 (512.0, 10.0) is outside the lot (x 0.0 to 40.0, z 0.0 to 20.0)"
    assert (moved.status_code, moved.json()["detail"]) == (422, off)
    assert (refused.status_code, refused.json()["detail"]) == (422, off)
    assert three.status_code == 422


async def test_without_lot_features_only_the_shape_is_checked(fresh_db, events):
    headers = await auth_headers()
    zone_id = await add_zone("M9")
    far = [[500.0, 500.0], [502.2, 500.0], [502.2, 501.0], [500.0, 501.0]]
    async with api() as client:
        created = await client.post(
            "/api/v1/slots",
            json={"zone_id": zone_id, "code": "M9-01", "map_polygon": far},
            headers=headers,
        )
    assert created.status_code == 201, created.text
