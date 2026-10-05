"""The shared demo fleet - spec 2026-09-17 section 6.3."""

import random

import pytest
from sp_schemas import VEHICLE_TYPE_CLASS, VehicleClass, VehicleType
from sp_schemas.plate import format_plate, is_valid_plate

from scripts.demo_fleet import FLEET, TYPE_WEIGHTS, build_fleet, random_plate


def test_the_fleet_is_forty_motorbikes_and_five_cars():
    counts = {
        vehicle_class: sum(v.vehicle_class is vehicle_class for v in FLEET)
        for vehicle_class in VehicleClass
    }
    assert counts == {VehicleClass.MOTORBIKE: 40, VehicleClass.CAR: 5}


def test_tags_are_numbered_and_every_plate_is_unique_and_valid():
    assert [v.tag_uid for v in FLEET] == [f"REG{n:04d}" for n in range(1, 46)]
    assert len({v.plate_norm for v in FLEET}) == 45
    assert all(is_valid_plate(v.plate_norm) for v in FLEET)


def test_every_member_has_an_owner():
    assert all(v.owner_name and len(v.owner_ref) == 7 and v.owner_ref.isdigit() for v in FLEET)


def test_a_vehicle_type_never_contradicts_its_class():
    for vehicle in FLEET:
        assert VEHICLE_TYPE_CLASS[vehicle.vehicle_type] in (vehicle.vehicle_class, None), vehicle


def test_the_fleet_is_the_same_wherever_it_is_built():
    assert build_fleet() == build_fleet() == FLEET


def test_plates_follow_their_class_format():
    rng = random.Random(1)
    moto = random_plate(VehicleClass.MOTORBIKE, rng)
    car = random_plate(VehicleClass.CAR, rng)
    # 59F1-234.56 and 51K-123.45 (doc 03 section 2).
    assert len(moto) == 9 and moto[3].isdigit() and format_plate(moto)[4] == "-"
    assert len(car) == 8 and car[2].isalpha() and format_plate(car)[3] == "-"
    assert is_valid_plate(moto) and is_valid_plate(car)


def test_the_car_mix_is_light_vehicles_only():
    """Car bays are one size, 2.5 x 5.0 m, for light vehicles (plan 3)."""
    car_mix = dict(TYPE_WEIGHTS[VehicleClass.CAR])
    assert VehicleType.TRUCK not in car_mix
    assert car_mix[VehicleType.PICKUP] == pytest.approx(0.10)
    assert sum(car_mix.values()) == pytest.approx(1.0)


def test_moving_the_truck_weight_to_the_pickup_keeps_the_fleet():
    cars = [(v.tag_uid, v.plate_norm, v.vehicle_type.value) for v in FLEET
            if v.vehicle_class is VehicleClass.CAR]
    assert cars == [
        ("REG0041", "51S56119", "sedan"),
        ("REG0042", "51X90403", "sedan"),
        ("REG0043", "59M65231", "sedan"),
        ("REG0044", "59H57390", "hatchback"),
        ("REG0045", "59H96292", "hatchback"),
    ]
