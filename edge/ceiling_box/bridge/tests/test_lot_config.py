"""config.lot.yaml against the platform: every bay has its box, under the logins the
broker lets it use."""

import importlib.util
from pathlib import Path

import pytest
import yaml

from box_bridge.config import load_config

REPO = Path(__file__).resolve().parents[4]
CONFIG = Path(__file__).resolve().parents[1] / "config.lot.yaml"


@pytest.fixture(scope="module")
def geometry():
    path = REPO / "platform/backend/scripts/lot_geometry.py"
    spec = importlib.util.spec_from_file_location("lot_geometry", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_bay_of_the_lot_has_its_box(geometry):
    expected = {
        (
            slot.code,
            zone.id,
            zone.accepts,
            zone.node_id,
            slot.sonar_node_id,
            slot.sonar_index,
        )
        for zone in geometry.ZONES
        for slot in geometry.slots_for(zone)
    }
    boxes = load_config(CONFIG).boxes
    found = {
        (
            box.slot_code,
            box.zone_id,
            box.vehicle_class,
            box.zone_node_id,
            box.sonar_node_id,
            box.sonar_index,
        )
        for box in boxes
    }
    assert found == expected and len(boxes) == 60


def test_a_box_is_named_after_its_bay():
    for box in load_config(CONFIG).boxes:
        assert box.box_id == f"box-{box.slot_code.lower()}"


def test_the_logins_are_the_platforms_nodes_and_their_zones():
    nodes = yaml.safe_load((REPO / "platform/nodes.yaml").read_text(encoding="utf-8"))["nodes"]
    kinds = {node["id"]: node for node in nodes}
    config = load_config(CONFIG)
    for box in config.boxes:
        assert kinds[box.sonar_node_id]["kind"] == "sonar"
        assert box.zone_id in kinds[box.zone_node_id]["zones"]
    assert len(config.logins) == 10


def test_neighbours_measure_at_different_times(geometry):
    """Whichever row they stand in. The rows of a finger are 4.7 m apart, and those of two
    fingers that stand back to back 3.7 m."""
    centres = {
        slot.code: (
            sum(x for x, _ in slot.map_polygon) / 4,
            sum(z for _, z in slot.map_polygon) / 4,
        )
        for zone in geometry.ZONES
        for slot in geometry.slots_for(zone)
    }
    boxes = load_config(CONFIG).boxes
    for one in boxes:
        for other in boxes:
            if one is other or one.turn != other.turn:
                continue
            (x1, z1), (x2, z2) = centres[one.slot_code], centres[other.slot_code]
            assert abs(z1 - z2) >= 3 - 1e-9 or abs(x1 - x2) > 5, (one.box_id, other.box_id)
