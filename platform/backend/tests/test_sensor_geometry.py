"""Camera rigs and sonar mounts - plan 3, spec 2026-10-05 section 3.1.

The figures are doc 04's: a nadir footprint covers its whole finger, a bay's
short side is at least 120 px in its camera's image, the car rows are seen at no
less than 20 degrees, and every sonar hangs 2.4 m over its own bay."""

import math

from sp_schemas.enums import VehicleClass

from scripts import sensor_geometry as sg
from scripts.lot_geometry import ZONES, slots_for


def _short_side_px(rig, slot) -> float:
    corners = [
        (u * sg.IMAGE_WIDTH, v * sg.IMAGE_HEIGHT) for u, v in sg.bay_polygon(rig, slot)
    ]
    return min(math.dist(corners[i], corners[(i + 1) % 4]) for i in range(4))


def test_every_zone_has_one_camera_on_its_own_node():
    rigs = sg.camera_rigs()
    assert [rig.zone_id for rig in rigs] == [zone.id for zone in ZONES]
    assert all(rig.node_id == zone.node_id for rig, zone in zip(rigs, ZONES, strict=True))


def test_a_motorbike_camera_looks_straight_down_from_4_5_m_over_the_aisle():
    for zone in ZONES:
        if zone.accepts is not VehicleClass.MOTORBIKE:
            continue
        rig = sg.camera_rig(zone)
        assert rig.position == (sg.aisle_x(zone), 4.5, zone.origin[1] + 2.5)
        assert rig.forward == (0.0, -1.0, 0.0)
        assert rig.up == (0.0, 0.0, 1.0)


def test_every_bay_lies_whole_in_its_camera_image():
    for zone in ZONES:
        rig = sg.camera_rig(zone)
        for slot in slots_for(zone):
            assert sg.bay_polygon(rig, slot) is not None, slot.code


def test_a_bay_short_side_is_at_least_120_px():
    shortest = {VehicleClass.MOTORBIKE: math.inf, VehicleClass.CAR: math.inf}
    for zone in ZONES:
        rig = sg.camera_rig(zone)
        for slot in slots_for(zone):
            shortest[zone.accepts] = min(shortest[zone.accepts], _short_side_px(rig, slot))
    assert round(shortest[VehicleClass.MOTORBIKE]) == 139
    assert round(shortest[VehicleClass.CAR]) == 138
    assert min(shortest.values()) >= 120


def test_the_car_rows_are_seen_at_25_degrees_at_worst():
    worst = min(
        sg.elevation_deg(sg.camera_rig(zone), (x, 0.0, z))
        for zone in ZONES if zone.accepts is VehicleClass.CAR
        for slot in slots_for(zone)
        for x, z in slot.map_polygon
    )
    assert round(worst, 1) == 25.0


def test_every_bay_has_one_sonar_2_4_m_over_it_behind_its_front_line():
    mounts = {mount.slot_code: mount for mount in sg.sonar_mounts()}
    assert len(mounts) == 60
    for zone in ZONES:
        setback = 1.0 if zone.accepts is VehicleClass.MOTORBIKE else 2.25
        for slot in slots_for(zone):
            mount = mounts[slot.code]
            xs = [p[0] for p in slot.map_polygon]
            zs = [p[1] for p in slot.map_polygon]
            x, y, z = mount.position
            assert (mount.node_id, mount.index) == (slot.sonar_node_id, slot.sonar_index)
            assert y == 2.4
            assert min(xs) < x < max(xs) and min(zs) < z < max(zs), slot.code
            front = min(xs, key=lambda edge: abs(edge - sg.aisle_x(zone)))
            assert math.isclose(abs(x - front), setback), slot.code
