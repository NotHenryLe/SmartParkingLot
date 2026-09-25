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
        # Index 3 is ambiguous at length 8: it's the first trailing digit in
        # the 1-letter-series reading, but the 2nd series character (letter or
        # digit) in the 2-letter-series reading - and "51KI2345"/"51KO2345"
        # are already legal 2-letter-series plates (KI+2345, KO+2345), so it
        # is left alone. Only the determined digits (from index 4) are fixed.
        ("51KI2345", "51KI2345"),
        ("51KOZ345", "51KO2345"),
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


# Doc 03 section 2 plus the 2026-09-09 design note. Two-line plates normalise to
# the same string as one-line plates, so the grammar is:
#     NN  series(1-2 chars, 2nd may be a letter OR a digit)  4-5 digits
PRINTED_FORMS = [
    ("51K-123.45", "51K12345", "NN-A / NNN.NN, car, 5 digits"),
    ("51AB-123.45", "51AB12345", "NN-AA / NNN.NN, two series letters"),
    ("51K-1234", "51K1234", "NN-A / NNNN, older 4-digit"),
    ("51AB-1234", "51AB1234", "NN-AA / NNNN"),
    ("59-F1 234.56", "59F123456", "motorbike: series is a letter AND a digit"),
]


@pytest.mark.parametrize("raw,expected,why", PRINTED_FORMS)
def test_every_printed_form_normalises(raw, expected, why):
    assert normalise_plate(raw) == expected, why


@pytest.mark.parametrize("raw,norm,why", PRINTED_FORMS)
def test_correction_never_damages_a_valid_plate(raw, norm, why):
    assert correct_positional(norm) == norm, why
    assert is_valid_plate(norm), why


def test_motorbike_series_digit_survives():
    """The regression. 59F123456 used to become 59FL23456 and still validate."""
    assert correct_positional("59F123456") == "59F123456"
    assert correct_positional("29X123456") == "29X123456"


def test_two_letter_car_plate_survives():
    """The bug is NOT motorbike-only, and this is the case that proves it.

    51AB-1234 is an ordinary car plate: two series letters, four digits. The
    pre-fix code read it as one series letter plus five digits, so the B at
    index 3 was force-mapped to 8 and the plate became 51A81234 - which still
    passes is_valid_plate. This has been mangling car plates all along; the
    motorbike work only exposed it.
    """
    assert correct_positional("51AB1234") == "51AB1234"


@pytest.mark.parametrize(
    "misread,expected,why",
    [
        ("5IK12345", "51K12345", "I -> 1 in the province code"),
        ("59F1Z3456", "59F123456", "Z -> 2 inside the digit block"),
        ("29X1234S6", "29X123456", "S -> 5 inside the digit block"),
        ("510123456", "51D123456", "0 -> D in the series slot, index 3 left alone"),
    ],
)
def test_determined_positions_are_still_corrected(misread, expected, why):
    assert correct_positional(misread) == expected, why


def test_index_three_is_never_rewritten():
    """Index 3 is a digit in one legal reading and a letter in another, at both
    length 8 and length 9, for BOTH vehicle classes, so any correction there is a
    coin flip.

    Every case below is corrupted by the pre-fix code, which is what makes them
    worth asserting:
        51AB1234  -> 51A81234   car,       B at index 3 forced to a digit
        59F123456 -> 59FL23456  motorbike, 1 at index 3 forced to a letter
        59F1L3456 -> 59FL13456  index 3 rewritten AND the real error at index 4 missed
    """
    assert correct_positional("51AB1234")[3] == "B"
    assert correct_positional("59F123456")[3] == "1"
    assert correct_positional("59F1L3456") == "59F113456"


# Fix round 1: correct_positional now rightly refuses index 3, but that means
# plates_match - which reconciles two independent reads, not one - must pick
# the tolerance back up itself, or a single OCR flip at index 3 holds a real
# driver at the barrier (FR-4.5). See plates_match's docstring for why this
# lives here and not in correct_positional.


def test_index_three_confusion_still_reconciles_at_exit():
    """FR-4.5. correct_positional cannot resolve index 3 from one string, but
    plates_match has two reads, and holding the barrier over one confusable
    character is a false alarm at a real driver's expense."""
    assert plates_match("51K12345", "51KI2345") is True
    assert plates_match("51KI2345", "51K12345") is True
    assert plates_match("59F123456", "59FL23456") is True


def test_index_three_tolerance_does_not_merge_different_cars():
    """1 and 9 are not a confusion pair, so these are two cars."""
    assert plates_match("51K12345", "51K92345") is False
    assert plates_match("51K12345", "51K12346") is False
    assert plates_match("51AB1234", "51AB9234") is False


def test_index_three_confusion_covers_the_briefs_original_example():
    """51AB-1234 -> 51A81234 (B force-mapped to 8) was this task's headline
    bug: a valid car plate corrupted by correct_positional's old blind guess.
    Now that correct_positional refuses to guess, the same B/8 confusion
    must still reconcile when it shows up as a genuine difference between an
    entry read and an exit read of the same car."""
    assert plates_match("51AB1234", "51A81234") is True
    assert plates_match("51A81234", "51AB1234") is True


def test_index_three_confusion_handles_multi_letter_digit_mapping():
    """O, Q and D are all misread as 0, so any of them must reconcile against
    a '0' read at index 3 - but they are not confusable with EACH OTHER: O
    and Q are simply two different letters that happen to both resemble 0,
    so a plate whose series is genuinely "AO" is not the same car as one
    whose series is genuinely "AQ"."""
    assert plates_match("51AO12345", "51A012345") is True
    assert plates_match("51AQ12345", "51A012345") is True
    assert plates_match("51AO12345", "51AQ12345") is False


def test_index_three_tolerance_never_crosses_length():
    """A length-8 read and a length-9 read are never the same plate, no
    matter what OCR confusion might be found at index 3."""
    assert plates_match("51K12345", "51KI23456") is False


def test_the_index_3_tolerance_is_for_lengths_8_and_9_only():
    """At length 9 a B read as 8 at index 3 is one misread. No plate has 10
    characters, so the same difference there is two different strings
    (foundation follow-up: no test failed when the length guard was removed)."""
    assert plates_match("51AB12345", "51A812345") is True
    assert plates_match("51AB123456", "51A8123456") is False
