"""The payload examples printed in doc 06 section 5.1, parsed against the models.

If the spec and the code ever disagree, this file is where it surfaces - which
is the whole point of having one contract.
"""

import json

import pytest
from pydantic import ValidationError

from sp_schemas import (
    BoardDisplay,
    CardEvent,
    Direction,
    GateCommand,
    GateEvent,
    NodeHealth,
    SensorReadings,
    SlotState,
    Source,
    VehicleType,
    ZoneSlots,
)
from sp_schemas import topics

EVENT_ID = "0192f0c1-0000-7000-8000-000000000001"


def test_gate_event_example_from_spec():
    payload = {
        "event_id": EVENT_ID,
        "schema_version": 1,
        "node_id": "gate-in-01",
        "ts": "2026-09-07T08:14:22.310Z",
        "sim": False,
        "direction": "entry",
        "plate_text": "51K-123.45",
        "plate_norm": "51K12345",
        "plate_conf": 0.94,
        "plate_line_type": "single",
        "plate_bg_class": "white",
        "vehicle_type": "sedan",
        "type_conf": 0.88,
        "color_name": "silver",
        "color_hex": "#B7BCC0",
        "color_conf": 0.81,
        "image_ref": "s3://spl/2026/09/07/gate-in-01/0192f0c1.jpg",
        "plate_crop_ref": "s3://spl/2026/09/07/gate-in-01/0192f0c1_plate.jpg",
        "needs_review": False,
    }
    ev = GateEvent.model_validate(payload)
    assert ev.direction is Direction.ENTRY
    assert ev.vehicle_type is VehicleType.SEDAN
    assert ev.plate_norm == "51K12345"


def test_card_event_example_from_spec():
    ev = CardEvent.model_validate(
        {
            "event_id": EVENT_ID,
            "node_id": "gate-in-01",
            "ts": "2026-09-07T08:14:30Z",
            "sim": False,
            "session_id": 4821,
            "card_uid": "04A2B7C1",
            "direction": "entry",
        }
    )
    assert ev.card_uid == "04A2B7C1"


def test_card_event_without_session_id():
    """The gate node cannot know an id the server just minted (assumption #2)."""
    ev = CardEvent.model_validate(
        {
            "event_id": EVENT_ID,
            "node_id": "gate-in-01",
            "ts": "2026-09-07T08:14:30Z",
            "card_uid": "04A2B7C1",
            "direction": "entry",
        }
    )
    assert ev.session_id is None


def test_gate_command_example_from_spec():
    cmd = GateCommand.model_validate(
        {
            "event_id": EVENT_ID,
            "ts": "2026-09-07T08:14:31Z",
            "action": "open",
            "reason": "session_opened",
            "auto_close_s": 15,
            "session_id": 4821,
        }
    )
    assert cmd.action.value == "open"


def test_zone_slots_example_from_spec():
    msg = ZoneSlots.model_validate(
        {
            "event_id": EVENT_ID,
            "node_id": "zone-a-node",
            "ts": "2026-09-07T08:14:22Z",
            "sim": False,
            "source": "camera",
            "inference_ms": 1180,
            "slots": [
                {"slot_id": "A1", "state": "occupied", "fill_ratio": 0.72, "confidence": 0.91},
                {"slot_id": "A2", "state": "free", "fill_ratio": 0.04, "confidence": 0.95},
            ],
        }
    )
    assert msg.source is Source.CAMERA
    assert msg.slots[0].state is SlotState.OCCUPIED


def test_sensor_readings_example_from_spec():
    msg = SensorReadings.model_validate(
        {
            "event_id": EVENT_ID,
            "node_id": "sonar-a",
            "ts": "2026-09-07T08:14:22Z",
            "sim": False,
            "readings": [
                {"slot_id": "A1", "sensor_index": 0, "distance_mm": 952, "raw_state": "occupied"},
                {"slot_id": "A2", "sensor_index": 1, "distance_mm": 2398, "raw_state": "free"},
            ],
        }
    )
    assert msg.readings[1].distance_mm == 2398


def test_node_health_example_from_spec():
    h = NodeHealth.model_validate(
        {
            "node_id": "zone-a-node",
            "ts": "2026-09-07T08:14:22Z",
            "online": True,
            "fw_version": "1.2.0",
            "cpu_pct": 41.2,
            "mem_pct": 58.0,
            "temp_c": 56.1,
            "rssi": -58,
            "uptime_s": 83421,
        }
    )
    assert h.online is True


def test_lwt_payload_is_the_bare_minimum():
    """Doc 06 section 5: the LWT is literally {"online": false}.

    The broker publishes it on behalf of a node that is already gone, so it can
    carry neither a node id nor a timestamp. If this model ever requires them,
    every offline detection in the system breaks silently.
    """
    h = NodeHealth.model_validate({"online": False})
    assert h.online is False
    assert h.node_id is None and h.ts is None


def test_unknown_field_is_rejected():
    """extra='forbid': a field nobody agreed on must not reach the database."""
    with pytest.raises(ValidationError):
        NodeHealth.model_validate({"online": True, "battery_pct": 90})


def test_ratio_bounds_are_enforced():
    with pytest.raises(ValidationError):
        ZoneSlots.model_validate(
            {
                "event_id": EVENT_ID,
                "node_id": "zone-a-node",
                "ts": "2026-09-07T08:14:22Z",
                "slots": [{"slot_id": "A1", "state": "occupied", "fill_ratio": 1.4}],
            }
        )


def test_board_display_carries_no_identifying_field():
    """FR-9.7 enforced at the type level, not only at the endpoint."""
    forbidden = {"plate", "plate_text", "plate_norm", "card_uid", "session_id", "vehicle_id"}
    assert forbidden.isdisjoint(BoardDisplay.model_fields)


def test_topic_tree_matches_spec():
    assert topics.gate_event("gate-in-01") == "spl/v1/gate/gate-in-01/event"
    assert topics.gate_card("gate-in-01") == "spl/v1/gate/gate-in-01/card"
    assert topics.gate_cmd("gate-in-01") == "spl/v1/gate/gate-in-01/cmd"
    assert topics.gate_status("gate-in-01") == "spl/v1/gate/gate-in-01/status"
    assert topics.zone_slots("zone-a") == "spl/v1/zone/zone-a/slots"
    assert topics.slot_state("A1") == "spl/v1/slot/A1/state"
    assert topics.sensor_readings("sonar-a") == "spl/v1/sensor/sonar-a/readings"
    assert topics.node_health("zone-a-node") == "spl/v1/node/zone-a-node/health"
    assert topics.board_display("board-1") == "spl/v1/board/board-1/display"


def test_node_id_recoverable_from_topic():
    """The only place an LWT says which node died."""
    assert topics.parse_node_id("spl/v1/node/sonar-a/health") == "sonar-a"
    assert topics.parse_node_id("spl/v1/gate/gate-in-01/event") == "gate-in-01"
    assert topics.parse_node_id("nonsense") is None


def test_exported_schemas_are_valid_json_schema_documents():
    from sp_schemas.export_jsonschema import EXPORTED

    for name, model in EXPORTED.items():
        doc = json.loads(json.dumps(model.model_json_schema(mode="serialization")))
        assert doc["type"] == "object", name
        assert "properties" in doc, name


import pytest
from pydantic import ValidationError

from sp_schemas import VEHICLE_TYPE_CLASS, VehicleClass, VehicleType
from sp_schemas.mqtt import GateEvent


def test_every_vehicle_type_has_a_class_entry():
    """A new type without a mapping would silently become unclassifiable."""
    assert set(VEHICLE_TYPE_CLASS) == set(VehicleType)


def test_other_is_deliberately_unclassed():
    """OTHER exists in both taxonomies, so it cannot name one class."""
    assert VEHICLE_TYPE_CLASS[VehicleType.OTHER] is None


@pytest.mark.parametrize(
    "vtype,vclass",
    [
        (VehicleType.SEDAN, VehicleClass.CAR),
        (VehicleType.TRUCK, VehicleClass.CAR),
        (VehicleType.SCOOTER, VehicleClass.MOTORBIKE),
        (VehicleType.BIG_BIKE, VehicleClass.MOTORBIKE),
    ],
)
def test_type_maps_to_expected_class(vtype, vclass):
    assert VEHICLE_TYPE_CLASS[vtype] is vclass


def _gate_event(**extra):
    return dict(
        event_id="01923456-789a-7bcd-8ef0-123456789abc",
        node_id="gate-moto-in",
        ts="2026-09-10T08:00:00Z",
        direction="entry",
        **extra,
    )


def test_gate_event_accepts_a_vehicle_class():
    ev = GateEvent(**_gate_event(vehicle_class="motorbike"))
    assert ev.vehicle_class is VehicleClass.MOTORBIKE


def test_gate_event_class_defaults_to_none():
    """FR-1.5: a failed inference must still admit the vehicle."""
    assert GateEvent(**_gate_event()).vehicle_class is None


def test_gate_event_rejects_an_inconsistent_pair():
    with pytest.raises(ValidationError, match="vehicle_class"):
        GateEvent(**_gate_event(vehicle_class="car", vehicle_type="scooter"))


def test_gate_event_allows_other_with_any_class():
    """OTHER has no class, so it can never contradict one."""
    ev = GateEvent(**_gate_event(vehicle_class="motorbike", vehicle_type="other"))
    assert ev.vehicle_type is VehicleType.OTHER
