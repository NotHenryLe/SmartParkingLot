import random
from dataclasses import replace

import pytest
from sp_schemas.enums import PlateLineType

from spl_recognizer.plate_text import CharBox, dedupe, group_rows, read_plate


def row(text, y, x0=0, w=10, h=20, conf=0.9):
    return [
        CharBox(c, conf, x0 + i * w, y, x0 + i * w + w - 1, y + h) for i, c in enumerate(text)
    ]


def test_one_line_car_plate():
    r = read_plate(row("51K12345", y=0))
    assert (r.raw, r.norm, r.display, r.line_type, r.valid) == (
        "51K12345", "51K12345", "51K-123.45", PlateLineType.SINGLE, True)


def test_two_line_motorbike_plate_in_any_order():
    boxes = row("59F1", y=0) + row("23456", y=40)
    random.Random(0).shuffle(boxes)
    r = read_plate(boxes)
    assert (r.norm, r.display, r.line_type) == ("59F123456", "59F1-234.56", PlateLineType.DOUBLE)


def test_tilted_one_line_plate_stays_one_row():
    boxes = [
        CharBox(c, 0.9, i * 10, i * 3, i * 10 + 9, i * 3 + 20) for i, c in enumerate("51K12345")
    ]
    assert len(group_rows(boxes)) == 1


def test_corrector_runs_on_the_assembled_string():
    assert read_plate(row("S1K12345", y=0)).norm == "51K12345"


def test_dedupe_keeps_the_more_confident_overlap():
    a, b = CharBox("8", 0.9, 0, 0, 10, 20), CharBox("B", 0.6, 1, 0, 11, 20)
    assert dedupe([a, b]) == [a]


def test_confidence_is_the_weakest_character_times_validity():
    good = row("51K12345", y=0)
    good[3] = replace(good[3], conf=0.8)
    assert read_plate(good).conf == pytest.approx(0.8)
    bad = row("13K12345", y=0, conf=0.9)  # 13 is not a province code
    r = read_plate(bad)
    assert (r.valid, r.conf) == (False, pytest.approx(0.27))


def test_no_boxes_reads_nothing():
    assert read_plate([]) is None
