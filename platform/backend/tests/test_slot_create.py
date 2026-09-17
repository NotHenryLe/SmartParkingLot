"""A slot added from the dashboard counts in its zone's vehicle class - spec
2026-09-15 sections 3.4 and 3.5.

Pure, like the repo's other tests: create_slot only loads the zone and builds
the row from new_slot_fields, so the rule is tested there, without a database.
"""

from types import SimpleNamespace as Row

from sp_schemas.api import SlotCreate
from sp_schemas.enums import VehicleClass

from app.api.v1.slots import new_slot_fields
from app.models import Slot


def test_a_slot_added_to_a_motorbike_finger_is_a_motorbike_bay():
    fields = new_slot_fields(SlotCreate(zone_id=1, code="M1-11"), Row(accepts="motorbike"))
    assert Slot(**fields).accepts == VehicleClass.MOTORBIKE


def test_a_slot_added_to_a_car_row_is_a_car_bay():
    fields = new_slot_fields(SlotCreate(zone_id=6, code="C1-6"), Row(accepts=VehicleClass.CAR))
    assert Slot(**fields).accepts == VehicleClass.CAR


def test_without_a_declared_class_the_model_default_stands():
    body = SlotCreate(zone_id=99, code="X-1")
    for zone in (None, Row(accepts=None)):
        fields = new_slot_fields(body, zone)
        assert "accepts" not in fields
        assert Slot(**fields).accepts == Slot().accepts == VehicleClass.CAR


def test_the_request_is_kept_as_sent():
    body = SlotCreate(zone_id=1, code="M1-11", sonar_node_id="sonar-m1", sonar_index=10)
    fields = new_slot_fields(body, Row(accepts="motorbike"))
    assert {key: value for key, value in fields.items() if key != "accepts"} == body.model_dump()
