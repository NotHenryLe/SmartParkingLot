"""Comparing two vehicles - plan 5a, spec section 5.3."""

import math

import pytest
from sp_schemas import AppearanceVerdict, ColorName, VehicleClass, VehicleType, VehicleView
from sp_schemas.recognition import RecognitionSettings

from app.services.recognition_rules import compare_attributes, compare_vehicles
from tests.recognition_fixtures import vehicle_analysis as V

S = RecognitionSettings()
HOLD = RecognitionSettings(motorbike_similarity_hold=True)

MATCH = AppearanceVerdict.MATCH
UNCERTAIN = AppearanceVerdict.UNCERTAIN
MISMATCH = AppearanceVerdict.MISMATCH
UNKNOWN = AppearanceVerdict.UNKNOWN

SEDAN, PICKUP, OTHER = VehicleType.SEDAN, VehicleType.PICKUP, VehicleType.OTHER
SCOOTER, UNDERBONE = VehicleType.SCOOTER, VehicleType.UNDERBONE
WHITE, SILVER, RED, BLUE = ColorName.WHITE, ColorName.SILVER, ColorName.RED, ColorName.BLUE


def M(**overrides):
    base = dict(vehicle_class=VehicleClass.MOTORBIKE, vehicle_type=None, type_conf=None)
    return V(**base, **overrides)


def sim(x: float) -> tuple[list[float], list[float]]:
    """Two vectors whose cosine is x."""
    return [1.0, 0.0], [x, math.sqrt(1 - x * x)]


def compared(a, b, similarity: float, s: RecognitionSettings = S):
    embedding_a, embedding_b = sim(similarity)
    return compare_vehicles(a, embedding_a, b, embedding_b, s)


@pytest.mark.parametrize(
    "a, b, similarity, s, expected",
    [
        pytest.param(V(), V(), 0.95, S, MATCH, id="same"),
        pytest.param(V(), V(), 0.69, S, MISMATCH, id="low-similarity"),
        pytest.param(V(), V(), 0.71, S, UNCERTAIN, id="above-the-low-line"),
        pytest.param(V(), V(), 0.91, S, MATCH, id="above-the-high-line"),
        pytest.param(V(), V(color=RED), 0.95, S, UNCERTAIN, id="colour-only-differs"),
        pytest.param(
            V(), V(color=RED, vehicle_type=PICKUP), 0.95, S, MISMATCH, id="colour-and-type-differ"
        ),
        pytest.param(
            V(),
            V(color=RED, color_conf=0.34, vehicle_type=PICKUP),
            0.95,
            S,
            MATCH,
            id="weak-colour-is-no-evidence",
        ),
        pytest.param(
            V(),
            V(color=RED, vehicle_type=PICKUP, type_conf=0.84),
            0.95,
            S,
            UNCERTAIN,
            id="weak-type-is-no-evidence",
        ),
        # Both lines themselves count as read, on either side.
        pytest.param(
            V(color_conf=0.35, type_conf=0.85),
            V(color=RED, vehicle_type=PICKUP),
            0.95,
            S,
            MISMATCH,
            id="exactly-read-on-one-side",
        ),
        pytest.param(
            V(),
            V(color=RED, color_conf=0.35, vehicle_type=PICKUP, type_conf=0.85),
            0.95,
            S,
            MISMATCH,
            id="exactly-read-on-the-other",
        ),
        pytest.param(
            V(), V(color=RED, vehicle_type=OTHER), 0.95, S, UNCERTAIN, id="other-is-no-evidence"
        ),
        pytest.param(
            V(), V(view=VehicleView.REAR), 0.10, S, MATCH, id="views-differ-ignores-similarity"
        ),
        # Views that differ leave the similarity out, so a match needs something else to stand on.
        pytest.param(
            M(color=RED, color_conf=0.30),
            M(color=BLUE, color_conf=0.90, view=VehicleView.REAR),
            0.0,
            S,
            UNCERTAIN,
            id="views-differ-motorbikes-on-a-weak-colour",
        ),
        pytest.param(
            V(color=RED, color_conf=0.30, type_conf=0.84),
            V(color=BLUE, vehicle_type=PICKUP, view=VehicleView.REAR),
            0.0,
            S,
            UNCERTAIN,
            id="views-differ-weak-colour-and-weak-type",
        ),
        pytest.param(
            V(color=RED, color_conf=0.30, type_conf=0.84),
            V(color=BLUE, view=VehicleView.REAR),
            0.0,
            S,
            UNCERTAIN,
            id="views-differ-weak-types-that-agree",
        ),
        pytest.param(
            V(color=RED, color_conf=0.30, type_conf=0.85),
            V(color=BLUE, view=VehicleView.REAR),
            0.0,
            S,
            MATCH,
            id="views-differ-types-that-agree",
        ),
        pytest.param(
            M(color_conf=0.10),
            M(color=SILVER, color_conf=0.10, view=VehicleView.REAR),
            0.0,
            S,
            MATCH,
            id="views-differ-compatible-colours",
        ),
        pytest.param(V(), M(), 0.50, S, MISMATCH, id="car-and-motorbike"),
        pytest.param(V(), M(), 0.95, S, MISMATCH, id="car-and-motorbike-that-look-alike"),
        pytest.param(
            V(), M(view=VehicleView.REAR), 0.95, S, MISMATCH, id="car-and-motorbike-views-differ"
        ),
        pytest.param(M(), M(), 0.50, S, UNCERTAIN, id="motorbikes-low-similarity"),
        pytest.param(M(), M(), 0.50, HOLD, MISMATCH, id="motorbikes-with-the-hold-on"),
    ],
)
def test_compare_vehicles_rows(a, b, similarity, s, expected):
    assert compared(a, b, similarity, s).verdict == expected


def test_no_vehicle_is_unknown():
    embedding_a, embedding_b = sim(0.95)
    got = compare_vehicles(None, embedding_a, V(), embedding_b, S)
    assert got.verdict == UNKNOWN
    assert got.reasons == ("No vehicle could be chosen in one of the photos.",)


def test_reasons_say_what_was_not_counted():
    weak_colour = compared(V(), V(color=RED, color_conf=0.34, vehicle_type=PICKUP), 0.95)
    # The raw facts stay; only the verdict and the reason take the weak read into account.
    assert weak_colour.color_compatible is False
    assert "Colours differ (white, red), but a read was weak; not counted." in weak_colour.reasons

    weak_type = compared(V(), V(vehicle_type=PICKUP, type_conf=None), 0.95)
    assert weak_type.type_agree is False
    assert "Body types differ (sedan, pickup), but a read was weak; not counted." in (
        weak_type.reasons
    )

    bikes = compared(M(), M(), 0.50)
    assert bikes.reasons == (
        "Colours are compatible (white, white).",
        "Similarity 0.50 (below 0.70).",
        "Motorbikes only warn on similarity.",
    )
    assert "Motorbikes only warn on similarity." not in compared(M(), M(), 0.95).reasons


CAR_THEN_BIKE = "One is a car, the other a motorbike."
BIKE_THEN_CAR = "One is a motorbike, the other a car."


def test_a_class_disagreement_is_the_first_reason():
    # A motorbike has no body type, so nothing else would say why these are different.
    assert compared(V(), M(), 0.50).reasons == (
        CAR_THEN_BIKE,
        "Colours are compatible (white, white).",
        "Similarity 0.50 (below 0.70).",
    )
    assert compared(M(), V(), 0.50).reasons[0] == BIKE_THEN_CAR


def test_a_class_disagreement_needs_no_vectors():
    got = compare_vehicles(V(), None, M(), None, S)
    assert got.verdict == MISMATCH
    assert got.reasons == (CAR_THEN_BIKE, "Colours are compatible (white, white).")


def test_a_class_disagreement_is_told_from_the_types_without_photos():
    """A card that came in by the motorbike lane can be tapped at the car exit."""
    got = compare_attributes(SEDAN, WHITE, SCOOTER, WHITE)
    assert got.verdict == MISMATCH
    assert got.reasons == (
        CAR_THEN_BIKE,
        "Colours are compatible (white, white).",
        "Body types differ (sedan, scooter).",
    )
    assert compare_attributes(SCOOTER, WHITE, SEDAN, RED).reasons[0] == BIKE_THEN_CAR


def test_weak_reads_that_agree_are_reported_as_agreeing():
    weak = V(color_conf=0.1, type_conf=0.1)
    assert compared(weak, weak, 0.95).reasons == (
        "Colours are compatible (white, white).",
        "Body types agree (sedan).",
        "Similarity 0.95.",
    )


@pytest.mark.parametrize(
    "type_a, color_a, type_b, color_b, expected",
    [
        (SEDAN, WHITE, SEDAN, SILVER, MATCH),
        (SEDAN, WHITE, PICKUP, RED, MISMATCH),
        (SEDAN, WHITE, SEDAN, RED, UNCERTAIN),
        (SEDAN, WHITE, PICKUP, WHITE, UNCERTAIN),
        (None, WHITE, SEDAN, WHITE, UNKNOWN),
        (SEDAN, None, SEDAN, WHITE, UNKNOWN),
        (SEDAN, WHITE, None, WHITE, UNKNOWN),
        (SEDAN, WHITE, SEDAN, None, UNKNOWN),
        (OTHER, WHITE, PICKUP, RED, UNKNOWN),
        (SEDAN, WHITE, OTHER, RED, UNKNOWN),
        (SCOOTER, RED, UNDERBONE, BLUE, MISMATCH),
        (SEDAN, WHITE, SCOOTER, WHITE, MISMATCH),
        (SEDAN, None, SCOOTER, WHITE, UNKNOWN),
    ],
)
def test_compare_attributes_rows(type_a, color_a, type_b, color_b, expected):
    got = compare_attributes(type_a, color_a, type_b, color_b)
    assert got.verdict == expected
    missing = "Colour or body type is missing; the vehicles were not compared."
    assert (missing in got.reasons) is (expected == UNKNOWN)


def test_compare_attributes_keeps_the_facts():
    got = compare_attributes(SEDAN, WHITE, PICKUP, RED)
    assert (got.color_compatible, got.type_agree, got.similarity) == (False, False, None)
    assert got.reasons == ("Colours differ (white, red).", "Body types differ (sedan, pickup).")
