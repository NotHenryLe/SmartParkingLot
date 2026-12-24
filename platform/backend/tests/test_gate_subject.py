"""Which vehicle and which plate a gate's photo is about - plan 5b."""

import logging

import pytest
from sp_schemas import PlateIssue, VehicleClass

from app.services.gate_subject import GateSubject, all_plates, capture_zone, gate_subject
from tests.recognition_fixtures import analysis, plate_analysis, vehicle_analysis

CAR, MOTORBIKE = VehicleClass.CAR, VehicleClass.MOTORBIKE
OFF_VEHICLE, SEVERAL = PlateIssue.PLATE_NOT_ON_VEHICLE, PlateIssue.SEVERAL_PLATES


def plate(box, norm, width, det_conf):
    return plate_analysis(box=box, raw=norm, norm=norm, width_px=width, det_conf=det_conf)


def p1(**overrides):
    return plate((350, 500, 450, 540), "51K12345", 100, 0.9).model_copy(update=overrides)


def p2(**overrides):
    return plate((900, 400, 1000, 440), "59X112345", 60, 0.9).model_copy(update=overrides)


P3 = plate((200, 500, 300, 540), "ABC", 100, 0.95)
P4 = plate((500, 500, 600, 540), "30A55501", 120, 0.9)


def car(*plates):
    return vehicle_analysis(box=(100, 100, 700, 600), plates=list(plates))


def bike(*plates):
    return vehicle_analysis(box=(300, 300, 500, 650), vehicle_class=MOTORBIKE, plates=list(plates))


def picture(vehicles, standalone=()):
    return analysis(vehicles=vehicles, standalone_plates=list(standalone))


def row(row_id, vehicles, standalone, lane, zone, vehicle, chosen, *issues):
    return pytest.param(
        picture(vehicles, standalone),
        lane,
        zone,
        GateSubject(vehicle, chosen, issues),
        id=row_id,
    )


ROWS = [
    row("one-plate-on-the-car", [car(p1())], [], CAR, None, 0, 0),
    row("bike-in-front-of-a-car", [car(p1()), bike()], [], MOTORBIKE, None, 1, 0),
    row("same-picture-at-the-car-lane", [car(p1()), bike()], [], CAR, None, 0, 0),
    row("a-lane-without-a-class", [bike(p1())], [], None, None, 0, 0),
    row("plate-on-the-other-class", [bike(p1())], [], CAR, None, None, 0, OFF_VEHICLE),
    row("a-bare-plate", [], [p2()], CAR, None, None, 0, OFF_VEHICLE),
    row("a-plate-beside-the-car", [car()], [p2()], CAR, None, None, 0, OFF_VEHICLE),
    row("at-the-edge-of-the-grown-box", [car()], [p1(box=(70, 500, 170, 540))], CAR, None, 0, 0),
    row(
        "past-the-edge-of-the-grown-box",
        [car()],
        [p1(box=(69, 500, 169, 540))],
        CAR,
        None,
        None,
        0,
        OFF_VEHICLE,
    ),
    row("no-plate", [bike(), car()], [], CAR, None, 1, None),
    row("no-plate-and-no-such-class", [bike()], [], CAR, None, None, None),
    row("two-numbers-the-car-wider", [car(p1())], [p2()], CAR, None, 0, 0, SEVERAL),
    row(
        "two-numbers-the-bare-one-wider",
        [car(p1())],
        [p2(width_px=140)],
        CAR,
        None,
        None,
        1,
        OFF_VEHICLE,
        SEVERAL,
    ),
    row("two-numbers-on-one-car", [car(p1(), P4)], [], CAR, None, 0, 1, SEVERAL),
    row(
        "the-number-painted-on-the-body-too",
        [car(p1(), P4.model_copy(update={"norm": "51K12345", "det_conf": 0.95}))],
        [],
        CAR,
        None,
        0,
        1,
    ),
    row(
        "the-same-number-held-beside-it",
        [car(p1(det_conf=0.6))],
        [p2(norm="51K12345")],
        CAR,
        None,
        0,
        0,
    ),
    row("a-sticker-does-not-count", [car(P3, p1(det_conf=0.6))], [], CAR, None, 0, 1),
    row("only-an-unreadable-plate", [car(P3)], [], CAR, None, 0, 0),
    row(
        "the-zone-leaves-out-the-next-vehicle", [car(p1())], [p2()], CAR, (0.0, 0.0, 0.6, 1.0), 0, 0
    ),
    row("no-plate-in-the-zone", [car(p1())], [], CAR, (0.8, 0.0, 1.0, 1.0), 0, None),
    # p1 lies at 0.72 of the height and p2 at 0.58.
    row("a-plate-above-the-zone", [car(p1())], [p2()], CAR, (0.0, 0.65, 1.0, 1.0), 0, 0),
    row(
        "a-plate-below-the-zone",
        [car(p1())],
        [p2()],
        CAR,
        (0.0, 0.0, 1.0, 0.65),
        None,
        1,
        OFF_VEHICLE,
    ),
    # p1 goes from 0.27 to 0.35 of the width, its centre lies at 0.31.
    row("across-the-zones-edge", [car(p1())], [], CAR, (0.3, 0.0, 1.0, 1.0), 0, 0),
    row(
        "a-valid-plate-beside-the-car-with-an-unreadable-one",
        [car(P3)],
        [p2()],
        CAR,
        None,
        None,
        1,
        OFF_VEHICLE,
    ),
]


@pytest.mark.parametrize(("seen", "lane", "zone", "expected"), ROWS)
def test_gate_subject_rows(seen, lane, zone, expected):
    assert gate_subject(seen, lane, zone) == expected


def test_all_plates_lists_each_vehicles_then_the_standalone_ones():
    seen = picture([car(p1()), bike(P3)], [p2()])
    assert all_plates(seen) == [p1(), P3, p2()]


def test_capture_zone():
    assert capture_zone({"capture_zone": [0.2, 0.3, 0.8, 1]}) == (0.2, 0.3, 0.8, 1.0)


@pytest.mark.parametrize("config", [None, {}])
def test_capture_zone_not_set_is_not_worth_a_warning(config, caplog):
    caplog.set_level(logging.WARNING, logger="app.services.gate_subject")
    assert capture_zone(config) is None
    assert caplog.records == []


@pytest.mark.parametrize(
    "value",
    ["x", [0, 0, 1], [0.8, 0, 0.2, 1], [0, 0, 1.2, 1], [True, 0, 1, 1], [0, 0, float("nan"), 1]],
)
def test_capture_zone_that_is_wrong_is_ignored_with_one_warning(value, caplog):
    caplog.set_level(logging.WARNING, logger="app.services.gate_subject")
    assert capture_zone({"capture_zone": value}) is None
    assert [r.levelno for r in caplog.records] == [logging.WARNING]
