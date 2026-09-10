"""The lot plan is arithmetic, so it is asserted rather than eyeballed."""

import pytest

from scripts.lot_geometry import ZONES, slots_for
from sp_schemas import VehicleClass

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


def test_bay_dimensions_match_the_spec():
    def size(slot):
        xs = [p[0] for p in slot.map_polygon]
        zs = [p[1] for p in slot.map_polygon]
        return round(max(xs) - min(xs), 3), round(max(zs) - min(zs), 3)

    moto = next(s for s in ALL if s.code.startswith("M"))
    car = next(s for s in ALL if s.code.startswith("C"))
    assert size(moto) == (2.2, 1.0), "motorbike bay is 1.0 wide x 2.2 deep"
    assert size(car) == (5.0, 2.5), "car bay is 2.5 wide x 5.0 deep"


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


def test_zone_node_ids_exist_in_nodes_yaml():
    from scripts.gen_nodes import load_nodes

    known = {node.id for node in load_nodes()}
    for zone in ZONES:
        assert zone.node_id in known, zone.node_id
    for slot in ALL:
        assert slot.sonar_node_id in known, slot.sonar_node_id
