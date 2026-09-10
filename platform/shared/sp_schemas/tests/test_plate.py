"""Plate normalisation and the positional confusion corrector - doc 03 section 2.1.

Table-driven, because the value of the corrector is precisely that it behaves
predictably per character position.
"""

import pytest

from sp_schemas.plate import (
    correct_positional,
    format_plate,
    is_valid_plate,
    normalise_plate,
    plates_match,
)


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("51K-123.45", "51K12345"),
        ("51k 123 45", "51K12345"),
        ("  51K.123-45  ", "51K12345"),
        ("29A-999.99", "29A99999"),
        ("30F-1234", "30F1234"),
        ("", None),
        ("---", None),
        (None, None),
    ],
)
def test_normalise(raw, expected):
    assert normalise_plate(raw) == expected


@pytest.mark.parametrize(
    "ocr,expected",
    [
        # Letters read at the two leading digit positions.
        ("S1K12345", "51K12345"),
        ("5IK12345", "51K12345"),
        # Digits read at the series-letter position.
        ("510123 45".replace(" ", ""), "51D12345"),
        ("511 12345".replace(" ", ""), "51L12345"),
        # Letters read inside the trailing digit block.
        ("51KI2345", "51K12345"),
        ("51KOZ345", "51K02345"),
        ("51K1234S", "51K12345"),
        # Two-letter series (older plates still circulating).
        ("29AB12345", "29AB12345"),
        ("Z9AB12345", "29AB12345"),
        # Already correct input is left alone.
        ("51K12345", "51K12345"),
    ],
)
def test_positional_corrector(ocr, expected):
    assert correct_positional(ocr) == expected


def test_corrector_never_changes_length():
    for s in ["51K12345", "29AB12345", "30F1234", "ABCDEFGH"]:
        assert len(correct_positional(s)) == len(s)


def test_corrector_leaves_unparseable_length_alone():
    """Better to hand an odd string to the review queue than to mangle it."""
    assert correct_positional("51K1") == "51K1"
    assert correct_positional("51K1234567890") == "51K1234567890"


@pytest.mark.parametrize(
    "plate,valid",
    [
        ("51K12345", True),
        ("29A99999", True),
        ("30F1234", True),
        ("29AB12345", True),
        ("13K12345", False),   # 13 is not an issued province code
        ("00K12345", False),
        ("51K123", False),     # too short
        ("51112345", False),   # no series letter
        (None, False),
        ("", False),
    ],
)
def test_validation(plate, valid):
    assert is_valid_plate(plate) is valid


@pytest.mark.parametrize(
    "norm,display",
    [
        ("51K12345", "51K-123.45"),
        ("30F1234", "30F-1234"),
        ("29AB12345", "29AB-123.45"),
        (None, None),
    ],
)
def test_display_form(norm, display):
    assert format_plate(norm) == display


def test_round_trip():
    assert normalise_plate(format_plate("51K12345")) == "51K12345"


def test_exit_match_is_tolerant_of_one_confusable_character():
    """FR-4.5. Holding the barrier over an I/1 confusion, with a driver waiting,
    would be a false alarm - so the comparison runs after correction too."""
    assert plates_match("51K-123.45", "5IK12345") is True
    assert plates_match("51K-123.45", "51K-123.45") is True


def test_exit_match_still_catches_a_genuinely_different_car():
    assert plates_match("51K-123.45", "51K-123.46") is False
    assert plates_match("51K-123.45", "29A-999.99") is False


def test_missing_plate_never_counts_as_a_match():
    """A failed OCR (FR-1.5) must not silently pass the exit check."""
    assert plates_match(None, "51K12345") is False
    assert plates_match("51K12345", None) is False
    assert plates_match(None, None) is False
