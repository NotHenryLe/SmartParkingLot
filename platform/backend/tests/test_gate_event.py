"""The event made of a gate's photo, and the vehicle and plate kept for it - plan 5b. No
database: the rows here are never stored."""

import struct
from datetime import UTC, datetime

import pytest
from sp_schemas import (
    ColorName,
    DetectionOrigin,
    Direction,
    NodeKind,
    PlateIssue,
    VehicleClass,
    uuid7,
)
from sp_schemas.recognition import RecognitionSettings

from app.models import Node, Recognition
from app.services.recognition_store import (
    EMBEDDING_DIM,
    NOT_ANALYSED,
    gate_choice,
    main_fields,
    model_set_of,
    subjects_of,
    vector_of,
)
from app.services.send_to_gate import gate_event_from

from .recognition_fixtures import analysis, empty_analysis, plate_analysis, vehicle_analysis

S = RecognitionSettings()
NOW = datetime(2026, 12, 23, 8, 0, tzinfo=UTC)
MOTORBIKE = VehicleClass.MOTORBIKE

CAR_PLATE = plate_analysis(box=(350, 500, 450, 540))
OTHER_PLATE = plate_analysis(
    box=(900, 400, 1000, 440), norm="59X112345", display="59X1-123.45", width_px=250.0
)
CAR = vehicle_analysis(box=(100, 100, 700, 600), plates=[CAR_PLATE])
BIKE = vehicle_analysis(
    box=(300, 300, 500, 650),
    vehicle_class=MOTORBIKE,
    vehicle_type=None,
    color=ColorName.RED,
    plates=[],
)


def photo(**overrides) -> Recognition:
    base = dict(image_ref="recognitions/photo.jpg", model_set="abc123abc123", analysis={})
    return Recognition(**{**base, **overrides})


def event_of(seen, row=None, s=S, accepts="car", **config):
    """The event a photo makes at a gate whose lane takes `accepts`."""
    gate = Node(
        id="gate-in",
        kind=NodeKind.GATE,
        label="gate-in",
        config={"direction": "entry", "accepts": accepts, **config},
    )
    row = row or photo()
    return gate_event_from(row, seen, s, gate, Direction.ENTRY, NOW, event_id=uuid7(), sim=False)


# --- the event ----------------------------------------------------------------------------------


def test_the_event_carries_what_the_caller_gives():
    gate = Node(id="gate-out", kind=NodeKind.GATE, label="gate-out", config=None)
    for sim in (True, False):
        event_id = uuid7()
        event = gate_event_from(
            photo(), analysis(), S, gate, Direction.EXIT, NOW, event_id=event_id, sim=sim
        )
        assert (event.event_id, event.sim) == (event_id, sim)
        assert (event.node_id, event.direction, event.ts) == ("gate-out", Direction.EXIT, NOW)
        assert event.image_ref == "recognitions/photo.jpg"


def test_the_event_describes_the_vehicle_of_the_lane():
    seen = analysis(vehicles=[CAR, BIKE])
    row = photo()
    event = event_of(seen, row, accepts="motorbike")
    assert (event.vehicle_class, event.color_name) == (MOTORBIKE, ColorName.RED)
    assert (event.plate_norm, event.plate_issues) == ("51K12345", [])
    assert (row.subject_vehicle, row.subject_plate) == (1, 0)
    event = event_of(seen, row, accepts="car")
    assert (event.vehicle_class, event.color_name) == (VehicleClass.CAR, ColorName.WHITE)
    assert (row.subject_vehicle, row.subject_plate) == (0, 0)


def test_a_photo_that_was_not_analysed_is_a_failed_inference():
    row = photo(subject_vehicle=1, subject_plate=1)
    event = event_of(None, row)
    assert event.plate_issues == [PlateIssue.INFERENCE_FAILED]
    assert event.image_ref == "recognitions/photo.jpg"
    told = event.model_dump(include={
        "plate_text", "plate_norm", "plate_conf", "plate_line_type", "plate_bg_class",
        "vehicle_class", "vehicle_type", "type_conf", "color_name", "color_hex", "color_conf",
    })
    assert len(told) == 11 and set(told.values()) == {None}
    assert (row.subject_vehicle, row.subject_plate) == (None, None)


def test_the_plates_own_issues_come_before_the_photos():
    blurry = OTHER_PLATE.model_copy(update={"sharpness": 0.0})
    event = event_of(analysis(vehicles=[CAR], standalone_plates=[blurry]))
    assert event.plate_norm == "59X112345"
    assert event.plate_issues == [
        PlateIssue.PLATE_BLURRY,
        PlateIssue.PLATE_NOT_ON_VEHICLE,
        PlateIssue.SEVERAL_PLATES,
    ]
    assert event.plate_issues == [i for i in PlateIssue if i in event.plate_issues]


def test_a_plate_off_the_vehicle_can_be_allowed_but_not_two_plates():
    off = RecognitionSettings(require_plate_on_vehicle=False)
    row = photo()
    event = event_of(analysis(vehicles=[CAR], standalone_plates=[OTHER_PLATE]), row, off)
    assert event.plate_issues == [PlateIssue.SEVERAL_PLATES]
    # The vehicle stays empty, so it is not compared.
    assert (event.vehicle_class, row.subject_vehicle, row.subject_plate) == (None, None, 1)


def test_the_gates_zone_leaves_out_the_next_vehicles_plate():
    seen = analysis(vehicles=[CAR], standalone_plates=[OTHER_PLATE])
    event = event_of(seen, capture_zone=[0.0, 0.0, 0.6, 1.0])
    assert (event.plate_norm, event.plate_issues) == ("51K12345", [])


def test_no_plate_is_still_no_plate():
    event = event_of(analysis(vehicles=[BIKE]), accepts="motorbike")
    assert event.plate_issues == [PlateIssue.NO_PLATE]
    assert event.vehicle_class == MOTORBIKE


@pytest.mark.parametrize(
    ("norm", "display"),
    [("5" * 17, "5" * 17), ("5" * 16, "5" * 25), (None, "5" * 17)],
    ids=["normalised", "display", "display only"],
)
def test_a_read_longer_than_the_columns_is_no_read(norm, display):
    """A sticker or a phone number read as one plate: the insert would fail on it."""
    long = plate_analysis(box=CAR_PLATE.box, norm=norm, display=display, valid=False, sharpness=0.0)
    row = photo()
    event = event_of(analysis(vehicles=[vehicle_analysis(box=CAR.box, plates=[long])]), row)
    assert (event.plate_text, event.plate_norm, event.plate_conf) == (None, None, None)
    assert event.plate_issues == [PlateIssue.PLATE_BLURRY]
    # The photo is still about that vehicle and that plate.
    assert (event.vehicle_class, row.subject_vehicle, row.subject_plate) == (VehicleClass.CAR, 0, 0)


def test_a_read_as_long_as_the_columns_is_kept():
    longest = plate_analysis(box=CAR_PLATE.box, norm="5" * 16, display="5" * 24, valid=False)
    event = event_of(analysis(vehicles=[vehicle_analysis(box=CAR.box, plates=[longest])]))
    assert (event.plate_text, event.plate_norm) == ("5" * 24, "5" * 16)
    assert event.plate_conf == longest.conf


# --- the stored choice --------------------------------------------------------------------------


def vectors(*firsts: float) -> bytes:
    """One vector per number, told apart by its first value."""
    return b"".join(struct.pack(f"<{EMBEDDING_DIM}f", x, *[0.0] * 767) for x in firsts)


def test_gate_choice_is_the_chosen_vehicle_with_its_own_vector():
    seen = analysis(vehicles=[CAR, BIKE])
    vehicle, embedding = gate_choice(photo(subject_vehicle=1, embeddings=vectors(1.0, 2.0)), seen)
    assert vehicle == BIKE and embedding[0] == 2.0
    assert gate_choice(photo(subject_vehicle=1), seen) == (BIKE, None)


def test_gate_choice_without_a_chosen_vehicle_is_empty():
    row = photo(embeddings=vectors(1.0))
    assert gate_choice(row, analysis(vehicles=[CAR])) == (None, None)


def test_gate_choice_refuses_an_index_that_no_longer_fits():
    with pytest.raises(IndexError):
        gate_choice(photo(subject_vehicle=1), analysis(vehicles=[CAR]))


def test_subjects_of_a_cameras_photo_are_the_stored_ones():
    seen = analysis(vehicles=[CAR, BIKE], standalone_plates=[OTHER_PLATE])
    chosen = dict(subject_vehicle=1, subject_plate=1)
    assert subjects_of(photo(origin=DetectionOrigin.CAMERA, **chosen), seen) == (BIKE, OTHER_PLATE)
    # An upload is still summed up by its largest vehicle, also after it went to a gate.
    assert subjects_of(photo(**chosen), seen) == (CAR, CAR_PLATE)


def test_vector_of_is_the_vector_of_the_vehicle_the_photo_is_about():
    seen = analysis(vehicles=[CAR, BIKE])
    row = dict(subject_vehicle=1, embeddings=vectors(1.0, 2.0))
    assert vector_of(photo(origin=DetectionOrigin.CAMERA, **row), seen)[0] == 2.0
    assert vector_of(photo(**row), seen)[0] == 1.0
    nothing_chosen = photo(origin=DetectionOrigin.CAMERA, embeddings=vectors(1.0))
    assert vector_of(nothing_chosen, seen) is None


def test_subjects_of_a_cameras_photo_with_nothing_chosen_are_empty():
    row = photo(origin=DetectionOrigin.CAMERA)
    assert subjects_of(row, analysis(vehicles=[CAR])) == (None, None)
    not_analysed = photo(origin=DetectionOrigin.CAMERA, model_set=NOT_ANALYSED)
    assert subjects_of(not_analysed, empty_analysis()) == (None, None)


def test_not_analysed_is_no_model_set():
    assert NOT_ANALYSED == "none"
    assert model_set_of({}) != NOT_ANALYSED


def test_main_fields_follow_the_given_subjects():
    seen = analysis(vehicles=[CAR, BIKE], standalone_plates=[OTHER_PLATE])
    fields = main_fields(seen, (BIKE, OTHER_PLATE))
    assert (fields["vehicle_class"], fields["color"]) == (MOTORBIKE, ColorName.RED)
    assert (fields["plate_norm"], fields["plate_conf"]) == ("59X112345", OTHER_PLATE.conf)
    # Nothing chosen is not the same as no choice given.
    assert set(main_fields(seen, (None, None)).values()) == {None}
    assert main_fields(seen) == main_fields(seen, (CAR, CAR_PLATE))
