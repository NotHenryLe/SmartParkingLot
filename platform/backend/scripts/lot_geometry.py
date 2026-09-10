"""The lot plan, in metres, as the single source for slot codes and map polygons.

Spec: docs/superpowers/specs/2026-09-09-motorbike-lot-design.md section 2.

Origin is the west end of the central road's south edge; +x east, +z north.
A finger is one aisle with a row of bays either side, and it is the unit that
makes everything line up:

    one finger = one aisle = 10 bays = one zone = one camera = one sonar node

Kept out of seed.py because these numbers are asserted by tests, and a test that
must run the whole seed to check one polygon is a test nobody runs.
"""

from dataclasses import dataclass

from sp_schemas import VehicleClass

MOTO_BAY_WIDTH = 1.0     # along the row
MOTO_BAY_DEPTH = 2.2     # away from the aisle
MOTO_AISLE = 2.5
CAR_BAY_WIDTH = 2.5
CAR_BAY_DEPTH = 5.0
CAR_Z0 = -12.5


@dataclass(frozen=True)
class SlotSpec:
    code: str
    sonar_node_id: str
    sonar_index: int
    map_polygon: list[list[float]]


@dataclass(frozen=True)
class ZoneSpec:
    id: int
    name: str
    accepts: VehicleClass
    map_label: str
    node_id: str
    sonar_node_id: str
    #: Motorbike finger: (x of the west row's outer edge, z of the first bay).
    #: Car row pair: (x of C1's outer edge, unused).
    origin: tuple[float, float]


ZONES: list[ZoneSpec] = [
    ZoneSpec(1, "Finger M1", VehicleClass.MOTORBIKE, "M1", "zone-m-1", "sonar-m1", (0.0, -5.0)),
    ZoneSpec(2, "Finger M2", VehicleClass.MOTORBIKE, "M2", "zone-m-1", "sonar-m2", (8.4, -5.0)),
    ZoneSpec(3, "Finger M3", VehicleClass.MOTORBIKE, "M3", "zone-m-2", "sonar-m3", (16.8, -5.0)),
    ZoneSpec(4, "Finger M4", VehicleClass.MOTORBIKE, "M4", "zone-m-2", "sonar-m4", (0.0, 6.0)),
    ZoneSpec(5, "Finger M5", VehicleClass.MOTORBIKE, "M5", "zone-m-3", "sonar-m5", (8.4, 6.0)),
    ZoneSpec(6, "Row C1", VehicleClass.CAR, "C1", "zone-c-1", "sonar-c1", (26.0, CAR_Z0)),
    ZoneSpec(7, "Row C2", VehicleClass.CAR, "C2", "zone-c-1", "sonar-c1", (37.0, CAR_Z0)),
]


def slots_for(zone: ZoneSpec) -> list[SlotSpec]:
    if zone.accepts is VehicleClass.MOTORBIKE:
        return _motorbike_finger(zone)
    return _car_row(zone)


def _motorbike_finger(zone: ZoneSpec) -> list[SlotSpec]:
    """Ten bays: 01-05 on the west row, 06-10 on the east row across the aisle."""
    x0, z0 = zone.origin
    east_x = x0 + MOTO_BAY_DEPTH + MOTO_AISLE
    slots = []
    for index in range(10):
        row_x = x0 if index < 5 else east_x
        z = z0 + MOTO_BAY_WIDTH * (index % 5)
        slots.append(
            SlotSpec(
                code=f"{zone.map_label}-{index + 1:02d}",
                sonar_node_id=zone.sonar_node_id,
                sonar_index=index,
                map_polygon=[
                    [row_x, z],
                    [row_x + MOTO_BAY_DEPTH, z],
                    [row_x + MOTO_BAY_DEPTH, z + MOTO_BAY_WIDTH],
                    [row_x, z + MOTO_BAY_WIDTH],
                ],
            )
        )
    return slots


def _car_row(zone: ZoneSpec) -> list[SlotSpec]:
    """Five bays. Both car rows share sonar-c1, so C1 takes indices 0-4 and C2 5-9."""
    x0, _ = zone.origin
    offset = 0 if zone.map_label == "C1" else 5
    slots = []
    for index in range(5):
        z = CAR_Z0 + CAR_BAY_WIDTH * index
        slots.append(
            SlotSpec(
                code=f"{zone.map_label}-{index + 1}",
                sonar_node_id=zone.sonar_node_id,
                sonar_index=offset + index,
                map_polygon=[
                    [x0, z],
                    [x0 + CAR_BAY_DEPTH, z],
                    [x0 + CAR_BAY_DEPTH, z + CAR_BAY_WIDTH],
                    [x0, z + CAR_BAY_WIDTH],
                ],
            )
        )
    return slots
