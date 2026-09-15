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

from sp_schemas import Direction, LotFeatureKind, VehicleClass

MOTO_BAY_WIDTH = 1.0     # along the row
MOTO_BAY_DEPTH = 2.2     # away from the aisle
MOTO_AISLE = 2.5
CAR_BAY_WIDTH = 2.5
CAR_BAY_DEPTH = 5.0
CAR_Z0 = -12.5
#: Both plazas' barrier line (spec section 2.1).
BARRIER_Z = 29.0
#: Every coordinate this module emits is rounded here, at the source, so no
#: consumer ever sees float noise such as 10.600000000000001.
ROUND_DP = 3


def _r(value: float) -> float:
    return round(value, ROUND_DP)


def _rect(x0: float, x1: float, z0: float, z1: float) -> list[list[float]]:
    """Four [x, z] corners, counter-clockwise from (x0, z0): the order every bay
    polygon has always used."""
    return [[_r(x0), _r(z0)], [_r(x1), _r(z0)], [_r(x1), _r(z1)], [_r(x0), _r(z1)]]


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
                map_polygon=_rect(row_x, row_x + MOTO_BAY_DEPTH, z, z + MOTO_BAY_WIDTH),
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
                map_polygon=_rect(x0, x0 + CAR_BAY_DEPTH, z, z + CAR_BAY_WIDTH),
            )
        )
    return slots


# ---------------------------------------------------------------------------
# Gates and circulation - spec 2026-09-15 section 3.1. The seed copies these
# into the database (nodes.config and lot_features); the web never reads this
# module directly, and Unity's LotLayout will be generated from it (plan 3).
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GateSpec:
    node_id: str
    direction: Direction
    accepts: VehicleClass
    #: Shown on the lot plan beside the barrier.
    label: str
    #: The lane's x extent on the plaza (spec section 2.1).
    lane_x: tuple[float, float]

    @property
    def map_xy(self) -> list[float]:
        """The barrier, at the middle of its lane on the barrier line."""
        return [_r((self.lane_x[0] + self.lane_x[1]) / 2), BARRIER_Z]


GATES: list[GateSpec] = [
    GateSpec("gate-moto-in", Direction.ENTRY, VehicleClass.MOTORBIKE, "Vào · xe máy", (-11.0, -6.0)),
    GateSpec("gate-car-in", Direction.ENTRY, VehicleClass.CAR, "Vào · ô tô", (-6.0, 0.0)),
    GateSpec("gate-car-out", Direction.EXIT, VehicleClass.CAR, "Ra · ô tô", (42.0, 47.0)),
    GateSpec("gate-moto-out", Direction.EXIT, VehicleClass.MOTORBIKE, "Ra · xe máy", (47.0, 53.0)),
]


@dataclass(frozen=True)
class FeatureSpec:
    kind: LotFeatureKind
    label: str
    polygon: list[list[float]]


def _features() -> list[FeatureSpec]:
    """Plazas, then roads, then aisles: the order they are drawn in. The aisles
    are derived from ZONES and the bay constants rather than typed."""
    fixed = [
        FeatureSpec(LotFeatureKind.PLAZA, "Entry plaza", _rect(-11.0, 0.0, 26.0, 32.0)),
        FeatureSpec(LotFeatureKind.PLAZA, "Exit plaza", _rect(42.0, 53.0, 26.0, 32.0)),
        FeatureSpec(LotFeatureKind.ROAD, "Shared entry road", _rect(-6.0, 0.0, 6.0, 26.0)),
        FeatureSpec(LotFeatureKind.ROAD, "Central road", _rect(-6.0, 42.0, 0.0, 6.0)),
        FeatureSpec(LotFeatureKind.ROAD, "Shared exit road", _rect(42.0, 48.0, 6.0, 26.0)),
    ]
    aisles = []
    for zone in ZONES:
        if zone.accepts is VehicleClass.MOTORBIKE:
            x0, z0 = zone.origin
            aisles.append(FeatureSpec(
                LotFeatureKind.AISLE, f"{zone.map_label} aisle",
                _rect(x0 + MOTO_BAY_DEPTH, x0 + MOTO_BAY_DEPTH + MOTO_AISLE, z0, z0 + 5 * MOTO_BAY_WIDTH),
            ))
    west_row_x, east_row_x = sorted(z.origin[0] for z in ZONES if z.accepts is VehicleClass.CAR)
    aisles.append(FeatureSpec(
        LotFeatureKind.AISLE, "Car aisle",
        _rect(west_row_x + CAR_BAY_DEPTH, east_row_x, CAR_Z0, CAR_Z0 + 5 * CAR_BAY_WIDTH),
    ))
    return fixed + aisles


FEATURES: list[FeatureSpec] = _features()


def site_bounds() -> tuple[float, float, float, float]:
    """(min_x, min_z, max_x, max_z) over every bay, feature and gate."""
    points = [p for zone in ZONES for slot in slots_for(zone) for p in slot.map_polygon]
    points += [p for feature in FEATURES for p in feature.polygon]
    points += [gate.map_xy for gate in GATES]
    xs = [p[0] for p in points]
    zs = [p[1] for p in points]
    return (min(xs), min(zs), max(xs), max(zs))
