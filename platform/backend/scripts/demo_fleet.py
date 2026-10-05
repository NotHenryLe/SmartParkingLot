"""The registered demo fleet, and the demo's plates and vehicle mix - spec
2026-09-17 section 6.3.

One module for both writers of demo traffic: the seed stores these vehicles and
their tags, and the mock drives them through the gates. The fleet is built from
a fixed seed, so both processes get the same 45 vehicles without the mock asking
the API who owns which tag.
"""

import random
from dataclasses import dataclass

from sp_schemas.enums import ColorName, VehicleClass, VehicleType

FLEET_SEED = 20260917
FLEET_SIZE: dict[VehicleClass, int] = {VehicleClass.MOTORBIKE: 40, VehicleClass.CAR: 5}

#: Series letters that appear on real plates.
SERIES = "ABCDEFGHKLMNPSTVXZ"
#: Ho Chi Minh City's codes: the lot is there.
PROVINCES = ("59", "51")

#: Doc 02 section 4's mix, per class.
TYPE_WEIGHTS: dict[VehicleClass, list[tuple[VehicleType, float]]] = {
    VehicleClass.MOTORBIKE: [
        (VehicleType.SCOOTER, 0.45), (VehicleType.UNDERBONE, 0.35), (VehicleType.MANUAL_MOTO, 0.10),
        (VehicleType.ELECTRIC_MOTO, 0.08), (VehicleType.BIG_BIKE, 0.02),
    ],
    #: Light vehicles only: the car bays are one size, 2.5 x 5.0 m (plan 3). The
    #: truck's old 0.04 went to the pickup, which leaves the fleet unchanged.
    VehicleClass.CAR: [
        (VehicleType.SEDAN, 0.40), (VehicleType.SUV_CROSSOVER, 0.25), (VehicleType.HATCHBACK, 0.13),
        (VehicleType.VAN_MINIBUS, 0.08), (VehicleType.PICKUP, 0.10), (VehicleType.OTHER, 0.04),
    ],
}

COLOR_WEIGHTS: list[tuple[ColorName, float]] = [
    (ColorName.WHITE, 0.30), (ColorName.SILVER, 0.18), (ColorName.BLACK, 0.17),
    (ColorName.GREY, 0.10), (ColorName.BLUE, 0.08), (ColorName.RED, 0.07),
    (ColorName.BROWN_BEIGE, 0.04), (ColorName.GREEN, 0.03), (ColorName.YELLOW, 0.02),
    (ColorName.ORANGE, 0.005), (ColorName.OTHER, 0.005),
]

COLOR_HEX: dict[ColorName, str] = {
    ColorName.WHITE: "#F2F4F7", ColorName.SILVER: "#B7BCC0", ColorName.BLACK: "#15181D",
    ColorName.GREY: "#6B7280", ColorName.BLUE: "#2563EB", ColorName.RED: "#DC2626",
    ColorName.BROWN_BEIGE: "#A47551", ColorName.GREEN: "#16A34A", ColorName.YELLOW: "#FACC15",
    ColorName.ORANGE: "#F97316", ColorName.OTHER: "#94A3B8",
}

FAMILY = ("Nguyễn", "Trần", "Lê", "Phạm", "Hoàng", "Huỳnh", "Phan", "Võ", "Đặng", "Bùi")
MIDDLE = ("Văn", "Thị", "Minh", "Ngọc", "Quốc", "Thanh", "Gia", "Hữu")
GIVEN = (
    "An", "Bình", "Châu", "Dũng", "Giang", "Hà", "Khoa", "Linh",
    "My", "Nam", "Phúc", "Quân", "Sơn", "Trang", "Vy",
)


@dataclass(frozen=True)
class FleetVehicle:
    tag_uid: str
    plate_norm: str
    vehicle_class: VehicleClass
    vehicle_type: VehicleType
    color_name: ColorName
    owner_name: str
    #: A fake student ID.
    owner_ref: str


def random_plate(vehicle_class: VehicleClass, rng: random.Random) -> str:
    """A normalised plate in its class's format (doc 03 section 2): a car's series
    is one letter (51K12345), a motorbike's a letter and a digit (59F123456)."""
    province = rng.choice(PROVINCES)
    letter = rng.choice(SERIES)
    digits = rng.randint(10000, 99999)
    if vehicle_class is VehicleClass.MOTORBIKE:
        return f"{province}{letter}{rng.randint(1, 9)}{digits}"
    return f"{province}{letter}{digits}"


def weighted(options, rng: random.Random):
    """One value from (value, weight) pairs."""
    pick = rng.random() * sum(weight for _, weight in options)
    for value, weight in options:
        pick -= weight
        if pick <= 0:
            return value
    return options[-1][0]


def build_fleet(seed: int = FLEET_SEED) -> list[FleetVehicle]:
    rng = random.Random(seed)
    fleet: list[FleetVehicle] = []
    plates: set[str] = set()
    for vehicle_class, size in FLEET_SIZE.items():
        for _ in range(size):
            plate = random_plate(vehicle_class, rng)
            while plate in plates:
                plate = random_plate(vehicle_class, rng)
            plates.add(plate)
            fleet.append(
                FleetVehicle(
                    tag_uid=f"REG{len(fleet) + 1:04d}",
                    plate_norm=plate,
                    vehicle_class=vehicle_class,
                    vehicle_type=weighted(TYPE_WEIGHTS[vehicle_class], rng),
                    color_name=weighted(COLOR_WEIGHTS, rng),
                    owner_name=f"{rng.choice(FAMILY)} {rng.choice(MIDDLE)} {rng.choice(GIVEN)}",
                    owner_ref=f"{rng.choice(('22', '23', '24', '25'))}{rng.randint(10000, 99999)}",
                )
            )
    return fleet


FLEET: list[FleetVehicle] = build_fleet()
