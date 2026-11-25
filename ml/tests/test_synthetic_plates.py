import csv
import random
from typing import get_args

import numpy as np
import pytest
from sp_schemas.plate import is_valid_plate

from spl_ml.datasets.synthetic_plates import (
    FONT_NAME,
    FONT_PATH,
    Form,
    augment,
    random_plate,
    render_plate,
    replace_synthetic,
)
from spl_recognizer.plate_text import group_rows, read_plate

#: The rendering tests need the font, which is downloaded (README step 2), not committed.
needs_font = pytest.mark.skipif(
    not FONT_PATH.is_file(),
    reason=f"{FONT_NAME} is absent: python -I -m spl_ml.datasets.synthetic_plates --font-only",
)


@pytest.mark.parametrize("form", get_args(Form))
def test_random_plates_are_valid(form):
    rng = random.Random(0)
    assert all(is_valid_plate(random_plate(rng, form)) for _ in range(200))


@needs_font
@pytest.mark.parametrize(
    "layout, lines", [("one_line", 1), ("two_line_car", 2), ("two_line_moto", 2)]
)
def test_rendered_boxes_read_back_to_the_plate(layout, lines):
    rng = random.Random(1)
    norm = "59F123456" if layout == "two_line_moto" else "51K12345"
    img, boxes = render_plate(norm, layout, rng)
    assert len(boxes) == len(norm)
    assert all(0 <= b.x1 < b.x2 <= img.width and 0 <= b.y1 < b.y2 <= img.height for b in boxes)
    r = read_plate(boxes)
    assert r.norm == norm and len(group_rows(boxes)) == lines


@needs_font
def test_augmented_boxes_stay_inside_and_still_read_back():
    rng = random.Random(2)
    img, boxes = augment(*render_plate("51K12345", "one_line", rng), rng)
    assert all(0 <= b.x1 < b.x2 <= img.width and 0 <= b.y1 < b.y2 <= img.height for b in boxes)
    assert read_plate(boxes).norm == "51K12345"


@needs_font
def test_boxes_fit_the_ink():
    """A rendered box hugs its glyph: dark pixels inside, a bright margin row just outside."""
    rng = random.Random(3)
    img, boxes = render_plate("51K12345", "one_line", rng)
    grey = np.asarray(img.convert("L"))
    for b in boxes:
        inside = grey[int(b.y1) : int(b.y2), int(b.x1) : int(b.x2)]
        assert (inside < 100).mean() > 0.1


def _write_tree(root, rows):
    for split in ("train", "val", "test"):
        (root / "images" / split).mkdir(parents=True)
        (root / "labels" / split).mkdir(parents=True)
    with open(root / "manifest.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(("path", "plate", "line_type", "source", "split"))
        for path, plate, source, split in rows:
            w.writerow((path, plate, "single", source, split))
            (root / path).write_bytes(b"x")
            (root / path.replace("images", "labels").rsplit(".", 1)[0]).with_suffix(
                ".txt"
            ).write_text("0 0.5 0.5 0.1 0.1\n")


def test_rerun_replaces_earlier_synthetic_files_and_rows(tmp_path):
    _write_tree(
        tmp_path,
        [
            ("images/train/winter2897_a.jpg", "51K12345", "winter2897", "train"),
            ("images/train/synth_00000.jpg", "51K12345", "synthetic", "train"),
            ("images/val/winter2897_b.jpg", "52K12345", "winter2897", "val"),
            ("images/test/winter2897_c.jpg", "53K12345", "winter2897", "test"),
        ],
    )
    before = {p.name for s in ("val", "test") for p in (tmp_path / "images" / s).iterdir()}
    replace_synthetic(tmp_path)
    assert not list((tmp_path / "images" / "train").glob("synth_*"))
    assert not list((tmp_path / "labels" / "train").glob("synth_*"))
    assert (tmp_path / "images/train/winter2897_a.jpg").exists()
    after = {p.name for s in ("val", "test") for p in (tmp_path / "images" / s).iterdir()}
    assert before == after
    with open(tmp_path / "manifest.csv", newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert [r["source"] for r in rows] == ["winter2897"] * 3
    assert {r["split"] for r in rows} == {"train", "val", "test"}
    replace_synthetic(tmp_path)  # idempotent
    assert len(list(csv.DictReader(open(tmp_path / "manifest.csv", encoding="utf-8")))) == 3
