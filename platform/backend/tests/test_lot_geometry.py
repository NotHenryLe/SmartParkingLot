"""The lot plan is arithmetic, so it is asserted rather than eyeballed."""

import math

import pytest
from sp_schemas import VehicleClass

from scripts.lot_geometry import ZONES, slots_for

ALL = [slot for zone in ZONES for slot in slots_for(zone)]


def test_sixty_slots():
    assert len(ALL) == 60


def test_fifty_motorbike_and_ten_car():
    by_class = {vc: 0 for vc in VehicleClass}
    for zone in ZONES:
        by_class[zone.accepts] += len(slots_for(zone))
    assert by_class[VehicleClass.MOTORBIKE] == 50
    assert by_class[VehicleClass.CAR] == 10


def test_codes_are_unique():
    codes = [slot.code for slot in ALL]
    assert len(set(codes)) == len(codes)


def test_code_format():
    assert "M1-01" in {s.code for s in ALL}
    assert "M5-10" in {s.code for s in ALL}
    assert "C1-1" in {s.code for s in ALL}
    assert "C2-5" in {s.code for s in ALL}


def test_six_sonar_nodes_of_exactly_ten():
    counts: dict[str, int] = {}
    for slot in ALL:
        counts[slot.sonar_node_id] = counts.get(slot.sonar_node_id, 0) + 1
    assert len(counts) == 6
    assert set(counts.values()) == {10}, "10 per node is what keeps the sweep at 3.0 s"


def test_sonar_indices_are_zero_to_nine_within_each_node():
    per_node: dict[str, list[int]] = {}
    for slot in ALL:
        per_node.setdefault(slot.sonar_node_id, []).append(slot.sonar_index)
    for node, indices in per_node.items():
        assert sorted(indices) == list(range(10)), node


@pytest.mark.parametrize("slot", ALL, ids=lambda s: s.code)
def test_polygon_is_four_xz_points(slot):
    assert len(slot.map_polygon) == 4
    assert all(len(point) == 2 for point in slot.map_polygon)


@pytest.mark.parametrize("slot", ALL, ids=lambda s: s.code)
def test_bay_dimensions_match_the_spec(slot):
    """Every slot, not just the first of each class - a defect confined to a
    later zone's geometry (e.g. a bad merge leaving M3 or C2 with stale
    dimensions) must fail here instead of hiding behind M1-01/C1-1 always
    being correct."""
    xs = [p[0] for p in slot.map_polygon]
    zs = [p[1] for p in slot.map_polygon]
    size = (round(max(xs) - min(xs), 3), round(max(zs) - min(zs), 3))
    if slot.code.startswith("M"):
        assert size == (2.2, 1.0), "motorbike bay is 1.0 wide x 2.2 deep"
    else:
        assert size == (5.0, 2.5), "car bay is 2.5 wide x 5.0 deep"


def test_no_two_bays_overlap():
    """A polygon typo would otherwise show up as two cars in one bay on the map."""
    boxes = [
        (min(p[0] for p in s.map_polygon), max(p[0] for p in s.map_polygon),
         min(p[1] for p in s.map_polygon), max(p[1] for p in s.map_polygon), s.code)
        for s in ALL
    ]
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            overlap = not (a[1] <= b[0] or b[1] <= a[0] or a[3] <= b[2] or b[3] <= a[2])
            assert not overlap, f"{a[4]} overlaps {b[4]}"


def test_moto_aisle_is_the_gap_between_facing_rows():
    """MOTO_AISLE (2.5 m) pinned through its geometric consequence - the clear
    gap between a finger's west and east bay rows - computed from the slot
    polygons' own coordinates, not by reading the constant. Neither
    test_no_two_bays_overlap (any positive gap passes) nor
    test_bay_dimensions_match_the_spec (checks each bay's own size, not row
    spacing) would catch a wrong aisle width."""
    for zone in ZONES:
        if zone.accepts is not VehicleClass.MOTORBIKE:
            continue
        extents = [
            (min(p[0] for p in s.map_polygon), max(p[0] for p in s.map_polygon))
            for s in slots_for(zone)
        ]
        west_x, east_x = sorted({e[0] for e in extents})
        west_max_x = max(e[1] for e in extents if e[0] == west_x)
        gap = round(east_x - west_max_x, 3)
        assert gap == 2.5, f"{zone.map_label}: facing-row gap is {gap}, expected 2.5"


def test_car_aisle_is_the_gap_between_the_two_rows():
    """The car aisle (6.0 m) has no constant of its own - it exists only as the
    distance between Row C1's and Row C2's origins - so it is pinned through
    its geometric consequence, measured from the bay polygons. Shrinking it to
    2.5 m passed the entire suite before this test existed."""
    extents = sorted(
        (
            min(p[0] for s in slots_for(zone) for p in s.map_polygon),
            max(p[0] for s in slots_for(zone) for p in s.map_polygon),
        )
        for zone in ZONES
        if zone.accepts is VehicleClass.CAR
    )
    assert len(extents) == 2, "exactly two car rows, C1 and C2"
    (_, c1_max_x), (c2_min_x, _) = extents
    gap = round(c2_min_x - c1_max_x, 3)
    assert gap == 6.0, f"car aisle is {gap}, expected 6.0"


def test_adjacent_fingers_are_one_inter_finger_gap_apart():
    """The 1.5 m inter-finger gap is also implicit in the zone origins
    (8.4 = 2.2 + 2.5 + 2.2 + 1.5). Fingers that sit side by side share a z
    band; within each band, the facing edges of consecutive fingers must be
    exactly one gap apart."""
    bands: dict[tuple[float, float], list[tuple[float, float]]] = {}
    for zone in ZONES:
        if zone.accepts is not VehicleClass.MOTORBIKE:
            continue
        points = [p for s in slots_for(zone) for p in s.map_polygon]
        z_band = (min(p[1] for p in points), max(p[1] for p in points))
        x_extent = (min(p[0] for p in points), max(p[0] for p in points))
        bands.setdefault(z_band, []).append(x_extent)

    gaps = []
    for extents in bands.values():
        extents.sort()
        for (_, left_max_x), (right_min_x, _) in zip(extents, extents[1:], strict=False):
            gaps.append(round(right_min_x - left_max_x, 3))
    # M1|M2 and M2|M3 on the south band, M4|M5 on the north. Counting them keeps
    # this from passing vacuously if the banding ever stops matching.
    assert gaps == [1.5, 1.5, 1.5], f"inter-finger gaps are {gaps}, expected three of 1.5"


def test_zone_ids_are_pinned():
    """The controller fixed these ids (M1=1 ... M5=5, C1=6, C2=7) because
    nodes.yaml's own `zones:` lists name them directly (e.g. zone-m-2:
    zones: [3, 4]). A transposed id would silently misattribute a zone's
    data to the wrong camera/MQTT topic without failing any other test in
    this file."""
    expected = {"M1": 1, "M2": 2, "M3": 3, "M4": 4, "M5": 5, "C1": 6, "C2": 7}
    assert {zone.map_label: zone.id for zone in ZONES} == expected


def test_zone_to_node_assignment_matches_nodes_yaml():
    """Cross-checks lot_geometry's zone -> node_id wiring against nodes.yaml's
    own `zones:` lists - the single source, loaded via load_nodes() rather
    than copied into this test - in both directions. A zone pointed at the
    wrong camera node (e.g. M5 given "zone-m-2" instead of "zone-m-3") fails
    here even though slots_for() never reads zone.id at all, so no other
    test could catch it."""
    from scripts.gen_nodes import load_nodes

    nodes_by_id = {node.id: node for node in load_nodes()}
    zones_by_id = {zone.id: zone for zone in ZONES}

    for zone in ZONES:
        node = nodes_by_id[zone.node_id]
        assert zone.id in node.zones, (
            f"{zone.map_label}: node_id={zone.node_id}, but its zones list "
            f"{node.zones} does not include zone {zone.id}"
        )

    for node in nodes_by_id.values():
        for zone_id in node.zones:
            assert zone_id in zones_by_id, f"{node.id} claims unknown zone {zone_id}"
            assert zones_by_id[zone_id].node_id == node.id, (
                f"zone {zone_id} has node_id={zones_by_id[zone_id].node_id}, "
                f"but {node.id}.zones includes {zone_id}"
            )


def test_zone_node_ids_exist_in_nodes_yaml():
    from scripts.gen_nodes import load_nodes

    known = {node.id for node in load_nodes()}
    for zone in ZONES:
        assert zone.node_id in known, zone.node_id
    for slot in ALL:
        assert slot.sonar_node_id in known, slot.sonar_node_id


def test_seed_car_gate_ids_exist_in_nodes_yaml():
    """seed.py's CAR_ENTRY_GATE/CAR_EXIT_GATE (seed.py:90-91) are derived from
    lot_geometry.GATES via _gate(), not nodes.yaml directly. This cross-checks
    that derivation against nodes.yaml's own gate nodes, so a drift between
    GATES and nodes.yaml would silently attribute every synthetic car
    detection to a non-existent gate, with nothing to catch it (M4)."""
    from scripts.gen_nodes import load_nodes
    from scripts.seed import CAR_ENTRY_GATE, CAR_EXIT_GATE

    known = {node.id for node in load_nodes()}
    assert CAR_ENTRY_GATE in known, CAR_ENTRY_GATE
    assert CAR_EXIT_GATE in known, CAR_EXIT_GATE


# ---------------------------------------------------------------------------
# Plan 2a: gates and circulation (spec 2026-09-15 section 3.1). Every expected
# number below is copied from parent spec section 2.1, not from lot_geometry.
# ---------------------------------------------------------------------------
from sp_schemas import Direction, LotFeatureKind  # noqa: E402

from scripts.lot_geometry import BARRIER_Z, FEATURES, GATES, site_bounds  # noqa: E402

SPEC_LANES = {
    "gate-moto-in": (-11.0, -6.0),
    "gate-car-in": (-6.0, 0.0),
    "gate-car-out": (42.0, 47.0),
    "gate-moto-out": (47.0, 53.0),
}


def _extent(polygon):
    xs = [p[0] for p in polygon]
    zs = [p[1] for p in polygon]
    return (min(xs), max(xs), min(zs), max(zs))


def test_one_gate_per_gate_node():
    from scripts.gen_nodes import load_nodes

    gate_nodes = {node.id for node in load_nodes() if node.kind == "gate"}
    assert {gate.node_id for gate in GATES} == gate_nodes
    assert len(GATES) == 4


def test_gate_lanes_match_the_spec():
    assert {gate.node_id: gate.lane_x for gate in GATES} == SPEC_LANES


@pytest.mark.parametrize("gate", GATES, ids=lambda g: g.node_id)
def test_gate_sits_on_the_barrier_line_inside_its_lane(gate):
    x, z = gate.map_xy
    assert z == BARRIER_Z == 29.0
    assert gate.lane_x[0] < x < gate.lane_x[1]


@pytest.mark.parametrize("gate", GATES, ids=lambda g: g.node_id)
def test_gate_direction_and_class_follow_its_node_id(gate):
    assert gate.direction is (Direction.ENTRY if gate.node_id.endswith("-in") else Direction.EXIT)
    assert gate.accepts is (
        VehicleClass.MOTORBIKE if "-moto-" in gate.node_id else VehicleClass.CAR
    )


def test_fixed_circulation_matches_spec_section_2_1():
    areas = (LotFeatureKind.PLAZA, LotFeatureKind.ROAD)
    fixed = {f.label: _extent(f.polygon) for f in FEATURES if f.kind in areas}
    assert fixed == {
        "Entry plaza": (-11.0, 0.0, 26.0, 32.0),
        "Exit plaza": (42.0, 53.0, 26.0, 32.0),
        "Shared entry road": (-6.0, 0.0, 6.0, 26.0),
        "Central road": (-6.0, 48.0, 0.0, 6.0),
        "Shared exit road": (42.0, 48.0, 6.0, 26.0),
    }


def test_every_finger_has_one_aisle_of_the_moto_aisle_width():
    aisles = {f.label: _extent(f.polygon) for f in FEATURES if f.kind is LotFeatureKind.AISLE}
    for zone in ZONES:
        if zone.accepts is not VehicleClass.MOTORBIKE:
            continue
        x0, x1, z0, z1 = aisles[f"{zone.map_label} aisle"]
        assert round(x1 - x0, 3) == 2.5 and round(z1 - z0, 3) == 5.0, zone.map_label


def test_car_aisle_is_six_metres_between_the_rows():
    aisles = {f.label: _extent(f.polygon) for f in FEATURES if f.kind is LotFeatureKind.AISLE}
    assert aisles["Car aisle"] == (31.0, 37.0, -12.5, 0.0)


def test_twelve_features_in_draw_order():
    kinds = [f.kind for f in FEATURES]
    order = [LotFeatureKind.PLAZA, LotFeatureKind.ROAD, LotFeatureKind.LANE, LotFeatureKind.AISLE]
    assert len(FEATURES) == 12
    assert kinds == sorted(kinds, key=order.index)


def test_every_coordinate_is_rounded_to_three_places():
    values = [v for s in ALL for p in s.map_polygon for v in p]
    values += [v for f in FEATURES for p in f.polygon for v in p]
    values += [v for g in GATES for v in g.map_xy]
    assert all(round(v, 3) == v for v in values)


def test_site_is_64_by_44_5_metres():
    assert site_bounds() == (-11.0, -12.5, 53.0, 32.0)


# ---------------------------------------------------------------------------
# Plan 2c-2: the roads join, and a lane runs along them (spec 2026-09-19
# section 2). Every expected number is copied from that spec or from parent
# spec section 2.1, not from lot_geometry.
# ---------------------------------------------------------------------------


def _touch_along_an_edge(a, b):
    """Two axis-aligned rectangles, as (min_x, max_x, min_z, max_z), overlap or
    share a boundary segment of positive length. Meeting at one corner does not
    count: that is how the exit road used to meet the central road (P1)."""
    x_overlap = min(a[1], b[1]) - max(a[0], b[0])
    z_overlap = min(a[3], b[3]) - max(a[2], b[2])
    return (x_overlap > 0 and z_overlap >= 0) or (z_overlap > 0 and x_overlap >= 0)


def test_plazas_and_roads_form_one_connected_network():
    areas = [
        (f.label, _extent(f.polygon))
        for f in FEATURES
        if f.kind in (LotFeatureKind.PLAZA, LotFeatureKind.ROAD)
    ]
    reached = {areas[0][0]}
    frontier = [areas[0]]
    while frontier:
        _, box = frontier.pop()
        for label, other in areas:
            if label not in reached and _touch_along_an_edge(box, other):
                reached.add(label)
                frontier.append((label, other))
    assert reached == {label for label, _ in areas}


def _lane():
    lanes = [f for f in FEATURES if f.kind is LotFeatureKind.LANE]
    assert len(lanes) == 1
    return lanes[0]


def test_the_lane_is_the_loop_centre_line_in_driving_order():
    lane = _lane()
    assert lane.label == "Traffic lane"
    assert lane.polygon == [[-3.0, 26.0], [-3.0, 3.0], [45.0, 3.0], [45.0, 26.0]]


def test_every_point_of_the_lane_lies_on_a_road():
    roads = [_extent(f.polygon) for f in FEATURES if f.kind is LotFeatureKind.ROAD]
    path = _lane().polygon
    for (x0, z0), (x1, z1) in zip(path, path[1:], strict=False):
        steps = max(1, int(math.hypot(x1 - x0, z1 - z0) / 0.5))
        for i in range(steps + 1):
            x = x0 + (x1 - x0) * i / steps
            z = z0 + (z1 - z0) * i / steps
            on_road = any(rx0 <= x <= rx1 and rz0 <= z <= rz1 for rx0, rx1, rz0, rz1 in roads)
            assert on_road, (x, z)


def test_the_lane_starts_and_ends_on_a_plaza_edge():
    plazas = [_extent(f.polygon) for f in FEATURES if f.kind is LotFeatureKind.PLAZA]
    path = _lane().polygon
    for x, z in (path[0], path[-1]):
        on_edge = any(px0 <= x <= px1 and z in (pz0, pz1) for px0, px1, pz0, pz1 in plazas)
        assert on_edge, (x, z)
