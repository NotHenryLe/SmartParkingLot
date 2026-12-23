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


def M():
    return V(vehicle_class=VehicleClass.MOTORBIKE, vehicle_type=None, type_conf=None)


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
        pytest.param(
            V(), V(color=RED, vehicle_type=OTHER), 0.95, S, UNCERTAIN, id="other-is-no-evidence"
        ),
        pytest.param(
            V(), V(view=VehicleView.REAR), 0.10, S, MATCH, id="views-differ-ignores-similarity"
        ),
        pytest.param(V(), M(), 0.50, S, MISMATCH, id="car-and-motorbike"),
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
    assert got.reasons == ("No vehicle was found in one of the photos.",)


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
