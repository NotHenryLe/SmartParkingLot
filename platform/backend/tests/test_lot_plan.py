"""The lot-plan builders - spec 2026-09-15 section 3.5.

Pure functions over row-shaped objects, like the repo's other tests: the two
endpoints only load rows and hand them to these.
"""

import logging
from datetime import UTC, datetime
from types import SimpleNamespace as Row

import pytest
from sp_schemas import LotFeatureKind
from sp_schemas.api import LotPlanSlot, SlotOut

from app.services.lot_plan import (
    build_lot_map,
    build_lot_plan,
    feature_box,
    first_point_outside,
    gate_marker,
    plan_bounds,
)

ZONE = Row(id=1, name="Finger M1", map_label="M1", accepts="motorbike", node_id="zone-m-1")
SLOT = Row(code="M1-01", zone_id=1, accepts="motorbike",
           map_polygon=[[0.0, -5.0], [2.2, -5.0], [2.2, -4.0], [0.0, -4.0]])
UNPLACED_SLOT = Row(code="M1-02", zone_id=1, accepts="motorbike", map_polygon=None)
GATE = Row(id="gate-moto-in", label="Motorbike entry lane", online=True,
           config={"map_xy": [-8.5, 29.0], "direction": "entry", "accepts": "motorbike",
                   "map_label": "Vào · xe máy"})
UNPLACED_GATE = Row(id="gate-car-in", label="Car entry lane", online=False, config=None)
ROAD = Row(
    kind="road",
    label="Central road",
    polygon=[[-6.0, 0.0], [42.0, 0.0], [42.0, 6.0], [-6.0, 6.0]],
)
LANE = Row(kind="lane", label="Traffic lane",
           polygon=[[-3.0, 26.0], [-3.0, 3.0], [45.0, 3.0], [45.0, 26.0]])


def test_bounds_cover_every_drawn_element():
    plan = build_lot_plan([ZONE], [SLOT], [GATE], [ROAD])
    assert plan.bounds == (-8.5, -5.0, 42.0, 29.0)


def test_bounds_of_nothing_are_zero():
    assert plan_bounds([]) == (0.0, 0.0, 0.0, 0.0)


def test_a_gate_without_a_position_is_not_drawn():
    plan = build_lot_plan([ZONE], [SLOT], [GATE, UNPLACED_GATE], [ROAD])
    assert [g.label for g in plan.gates] == ["Vào · xe máy"]


def test_gate_marker_falls_back_to_the_node_label():
    node = Row(id="gate-x", label="Lane X", online=True, config={"map_xy": [1, 2]})
    assert gate_marker(node)["label"] == "Lane X"
    assert gate_marker(node)["map_xy"] == (1.0, 2.0)


def test_a_gate_label_never_falls_back_to_the_node_id():
    """Node ids are forbidden on the public surface (FR-9.7): a placed gate
    with neither a map_label nor a node label is not drawn at all."""
    nameless = Row(id="gate-car-out", label=None, online=True,
                   config={"map_xy": [44.5, 29.0], "direction": "exit", "accepts": "car"})
    assert gate_marker(nameless) is None
    plan = build_lot_plan([ZONE], [SLOT], [GATE, nameless], [ROAD])
    assert [g.label for g in plan.gates] == ["Vào · xe máy"]
    assert "gate-car-out" not in plan.model_dump_json()
    assert [g.node_id for g in build_lot_map([ZONE], [], [GATE, nameless], [ROAD]).gates] == [
        "gate-moto-in"
    ]


@pytest.mark.parametrize(
    "config",
    [
        {
            "map_xy": [50.0, 29.0],
            "direction": "in",
            "accepts": "motorbike",
            "map_label": "Ra · xe máy",
        },
        {
            "map_xy": [50.0, 29.0],
            "direction": "exit",
            "accepts": "truck",
            "map_label": "Ra · xe máy",
        },
        {"map_xy": ["east", 29.0], "direction": "exit", "map_label": "Ra · xe máy"},
        ["not", "an", "object"],
    ],
    ids=["bad-direction", "bad-class", "bad-map-xy", "not-an-object"],
)
def test_a_gate_whose_config_does_not_validate_is_skipped_not_a_500(config, caplog):
    """One hand-edited gate row must cost that gate's marker, not every
    board's plan: both builders skip it, log it, and draw the rest."""
    bad = Row(id="gate-moto-out", label="Motorbike exit lane", online=True, config=config)
    with caplog.at_level(logging.WARNING, logger="app.services.lot_plan"):
        plan = build_lot_plan([ZONE], [SLOT], [GATE, bad], [ROAD])
        lot_map = build_lot_map([ZONE], [], [GATE, bad], [ROAD])
    assert [g.label for g in plan.gates] == ["Vào · xe máy"]
    assert plan.bounds == (-8.5, -5.0, 42.0, 29.0), "a skipped gate must not stretch the bounds"
    assert [g.node_id for g in lot_map.gates] == ["gate-moto-in"]
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert [getattr(r, "node_id", None) for r in warnings] == ["gate-moto-out", "gate-moto-out"]


def test_a_slot_without_a_map_polygon_is_kept():
    plan = build_lot_plan([ZONE], [SLOT, UNPLACED_SLOT], [GATE], [ROAD])
    assert [s.code for s in plan.slots] == ["M1-01", "M1-02"]
    assert plan.slots[1].map_polygon is None


def test_the_public_plan_carries_no_state():
    assert "state" not in LotPlanSlot.model_fields
    assert "state" not in build_lot_plan([ZONE], [SLOT], [GATE], [ROAD]).model_dump_json()


def test_zones_keep_their_label_and_class():
    zone = build_lot_plan([ZONE], [SLOT], [GATE], [ROAD]).zones[0]
    assert (zone.id, zone.label, zone.accepts) == (1, "M1", "motorbike")


def test_the_admin_map_keeps_per_source_state_and_gate_status():
    out = SlotOut(
        id=1, zone_id=1, code="M1-01", polygon=None, sonar_node_id="sonar-m1", sonar_index=0,
        primary_source="camera", is_active=True, created_at=datetime(2026, 9, 15, tzinfo=UTC),
        accepts="motorbike", map_polygon=SLOT.map_polygon,
        state="occupied", camera_state="occupied", ultrasonic_state="free", disagree=True,
    )
    lot_map = build_lot_map([ZONE], [out], [GATE], [ROAD])
    assert lot_map.slots[0].disagree is True
    assert (lot_map.gates[0].node_id, lot_map.gates[0].online) == ("gate-moto-in", True)
    assert lot_map.zones[0].node_id == "zone-m-1"
    assert lot_map.bounds == (-8.5, -5.0, 42.0, 29.0)


def test_a_lane_passes_through_as_an_open_path_in_driving_order():
    """Spec 2026-09-19 section 2.2: the builders copy a lane's points as they
    are, in order and unclosed, like any other feature's."""
    features = build_lot_plan([ZONE], [SLOT], [GATE], [ROAD, LANE]).features
    assert [f.kind for f in features] == [LotFeatureKind.ROAD, LotFeatureKind.LANE]
    assert [list(point) for point in features[1].polygon] == LANE.polygon


def test_the_feature_box_covers_every_feature_and_is_none_without_any():
    """Spec 2026-10-01 section 7: the box a plan position must lie in."""
    assert feature_box([ROAD, LANE]) == (-6.0, 0.0, 45.0, 26.0)
    assert feature_box([]) is None


def test_the_first_corner_outside_the_box_is_found():
    box = (0.0, 0.0, 40.0, 20.0)
    on_the_edges = [(0.0, 0.0), (40.0, 0.0), (40.0, 20.0), (0.0, 20.0)]
    assert first_point_outside(on_the_edges, box) is None
    assert first_point_outside([(1.0, 1.0), (2.0, 1.0), (512.0, 10.0), (1.0, 2.0)], box) == 2
