"""The session and card rules against PostgreSQL - spec 2026-09-26 sections 2
and 3.1."""

import pytest
from sp_schemas import Direction

from .db_helpers import add_lanes, data, open_session, tap

pytestmark = pytest.mark.db


async def test_a_lane_whose_class_has_no_active_bays_is_refused_as_full(fresh_db, events):
    """Every motorbike bay deleted or deactivated: summarise leaves the class
    out of the snapshot, and the motorbike lane closes instead of admitting
    against the car bays (decision D3)."""
    await add_lanes()
    only_cars = {"free": 7, "classes": [{"vehicle_class": "car", "free": 7}]}
    await tap("gate-moto-in", Direction.ENTRY, "GUEST-1", snapshot=only_cars)

    [reject] = data(events, "gate_reject")
    assert reject["reason"] == "LOT_FULL"
    [alert] = data(events, "alert")
    assert (alert["kind"], alert["message"]) == (
        "rejected_full", "Entry refused at gate-moto-in: no free motorbike bay",
    )
    assert await open_session("GUEST-1") is None
