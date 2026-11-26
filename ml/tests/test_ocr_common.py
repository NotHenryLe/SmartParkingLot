import json
from collections import Counter
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from sp_schemas.enums import PlateLineType

from spl_ml.datasets import winter2897
from spl_ml.datasets.build_ocr import (
    SOURCES,
    build_record,
    collect,
    crossings,
    group_and_drop_errata,
    near_duplicate_groups,
    split_by_plate,
)
from spl_ml.datasets.ocr_common import (
    Dropped,
    ground_truth,
    read_truth,
    read_yolo,
    remap_char,
    remap_rows,
    write_yolo,
)
from spl_recognizer.plate_text import CHAR_CLASSES, CharBox

#: Row centres and the character height, in normalised image coordinates.
_ROW_CY = (0.28, 0.72)
_CHAR_H = 0.36


def yolo_boxes_for(text: str, row: int) -> list[CharBox]:
    """Ground-truth boxes spelling `text` left to right on row 0 (top) or row 1 (bottom) of a
    plate crop, in normalised coordinates as a YOLO label gives them."""
    cy = _ROW_CY[row]
    return [
        CharBox(char, 1.0, 0.05 + 0.1 * i, cy - _CHAR_H / 2, 0.13 + 0.1 * i, cy + _CHAR_H / 2)
        for i, char in enumerate(text)
    ]


def test_remap_drops_illegal_characters_and_maps_d_stroke():
    assert remap_char("Đ") == "D"
    assert remap_char("O") is None


def test_remap_keeps_every_class_and_drops_the_six_unused_letters():
    assert [remap_char(c) for c in CHAR_CLASSES] == list(CHAR_CLASSES)
    assert [remap_char(c) for c in "IJOQRW"] == [None] * 6
    assert remap_char("đ") == "D"
    assert remap_char("") is None and remap_char("AB") is None


def test_winter2897_ids_are_remapped_by_name():
    # The source's ids are 0-9 then A-Z; ours skip I, J, O, Q, R and W.
    rows = [(13, 0.1, 0.2, 0.05, 0.3), (20, 0.2, 0.2, 0.05, 0.3), (35, 0.3, 0.2, 0.05, 0.3)]
    remapped = remap_rows(rows, winter2897.NAMES)
    assert [CHAR_CLASSES[r[0]] for r in remapped] == ["D", "K", "Z"]
    assert [r[1:] for r in remapped] == [r[1:] for r in rows]
    with pytest.raises(Dropped, match="illegal character R"):
        remap_rows([(27, 0.1, 0.2, 0.05, 0.3)], winter2897.NAMES)
    with pytest.raises(Dropped, match="unknown source class id 36"):
        remap_rows([(36, 0.1, 0.2, 0.05, 0.3)], winter2897.NAMES)


def test_yolo_labels_round_trip(tmp_path):
    rows = [(0, 0.5, 0.25, 0.1, 0.4), (29, 0.123456, 0.75, 0.05, 0.3)]
    write_yolo(tmp_path / "a.txt", rows)
    assert read_yolo(tmp_path / "a.txt") == rows
    (tmp_path / "bad.txt").write_text("3 0.5 0.5 0.1\n")
    with pytest.raises(Dropped, match="malformed label"):
        read_yolo(tmp_path / "bad.txt")


def test_ground_truth_string_comes_from_two_rows():
    boxes = yolo_boxes_for("59F1", row=0) + yolo_boxes_for("23456", row=1)
    assert ground_truth(boxes) == ("59F123456", PlateLineType.DOUBLE)


def test_ground_truth_of_a_one_line_plate_and_of_an_invalid_one():
    assert ground_truth(yolo_boxes_for("51K12345", row=0)) == ("51K12345", PlateLineType.SINGLE)
    assert ground_truth(yolo_boxes_for("ZG5670", row=0)) is None  # a Croatian plate
    assert ground_truth(yolo_boxes_for("1234", row=0) + yolo_boxes_for("51K1", row=1)) is None
    assert ground_truth([]) is None


def test_a_two_line_plate_needs_a_plate_layout_not_just_a_valid_string():
    # 54S1459 is a valid string, but a bottom row of three characters means a box is missing.
    assert ground_truth(yolo_boxes_for("54S1", row=0) + yolo_boxes_for("459", row=1)) is None
    assert ground_truth(yolo_boxes_for("51K", row=0) + yolo_boxes_for("12345", row=1)) == (
        "51K12345",
        PlateLineType.DOUBLE,
    )
    assert ground_truth(yolo_boxes_for("59F", row=0) + yolo_boxes_for("1A234", row=1)) is None


def _yolo_text(text: str) -> str:
    """A label file spelling `text` on one line, in the winter2897 class ids."""
    names = "".join(winter2897.NAMES)
    return "".join(
        f"{names.index(c)} {0.1 + 0.1 * i:.3f} 0.5 0.08 0.6\n" for i, c in enumerate(text)
    )


def test_collect_keeps_valid_plates_and_counts_every_drop(tmp_path):
    plate_image = np.full((40, 160, 3), 255, np.uint8)
    for stem, text in [("a", "51K12345"), ("b", "51R12345"), ("c", "51G2181"), ("e", "ZG5670")]:
        cv2.imwrite(str(tmp_path / f"{stem}.jpg"), plate_image)
        (tmp_path / f"{stem}.txt").write_text(_yolo_text(text))
    (tmp_path / "d.jpg").write_bytes(b"not a jpeg")
    (tmp_path / "d.txt").write_text(_yolo_text("59F123456"))
    (tmp_path / "f.txt").write_text(_yolo_text("30V3993"))  # no image
    source = SimpleNamespace(
        SOURCE="fake",
        NAMES=winter2897.NAMES,
        ERRATA={"c": "the second 5 has no box"},
        fetch=lambda: tmp_path,
        samples=winter2897.samples,
    )
    rows, dropped = collect(source)
    assert [(r["path"], r["plate"], r["line_type"], r["erratum"]) for r in rows] == [
        ("fake_a.jpg", "51K12345", "single", None),
        ("fake_c.jpg", "51G2181", "single", "the second 5 has no box"),
    ]
    assert rows[0]["labels"][2][0] == CHAR_CLASSES.index("K")
    assert dropped == {
        "fake: illegal character R": 1,
        "fake: unreadable image": 1,
        "fake: not a valid plate": 1,
        "fake: missing image": 1,
    }


def test_a_two_row_layout_that_is_not_a_plates_is_counted_apart_from_an_invalid_string(tmp_path):
    # 54S1 over 459 spells the valid 54S1459, but a 3-character bottom row means a missing box.
    names = "".join(winter2897.NAMES)
    rows = [("54S1", 0.28), ("459", 0.72)]
    text = "".join(
        f"{names.index(c)} {0.1 + 0.1 * i:.3f} {cy} 0.08 0.36\n"
        for chars, cy in rows
        for i, c in enumerate(chars)
    )
    cv2.imwrite(str(tmp_path / "g.jpg"), np.full((80, 160, 3), 255, np.uint8))
    (tmp_path / "g.txt").write_text(text)
    cv2.imwrite(str(tmp_path / "h.jpg"), np.full((40, 160, 3), 255, np.uint8))
    (tmp_path / "h.txt").write_text(_yolo_text("ZG5670"))
    source = SimpleNamespace(
        SOURCE="fake", NAMES=winter2897.NAMES, ERRATA={}, fetch=lambda: tmp_path,
        samples=winter2897.samples,
    )  # fmt: skip
    rows, dropped = collect(source)
    assert rows == []
    assert dropped == {"fake: rows do not split as a plate does": 1, "fake: not a valid plate": 1}
    with pytest.raises(Dropped, match="rows do not split as a plate does"):
        read_truth(yolo_boxes_for("54S1", row=0) + yolo_boxes_for("459", row=1))


def test_the_build_record_counts_what_was_kept_and_why_the_rest_was_dropped():
    splits = {
        "train": [
            {"plate": "51K12345", "line_type": "single", "source": "fake", "group": "51K12345"},
            {"plate": "51K12345", "line_type": "single", "source": "fake", "group": "51K12345"},
            {"plate": "37H107918", "line_type": "double", "source": "fake", "group": "37H107918"},
            {"plate": "37M107918", "line_type": "double", "source": "fake", "group": "37H107918"},
        ],
        "val": [{"plate": "59F123456", "line_type": "double", "source": "fake", "group": "a"}],
        "test": [],
    }
    dropped = Counter({"fake: not a valid plate": 3, "fake: rows do not split as a plate does": 1})
    record = build_record(splits, dropped, seed=0)
    assert record["seed"] == 0
    assert record["kept"] == {"images": 5, "plates": 4}
    assert record["splits"]["train"] == {
        "single": {"images": 2, "plates": 1},
        "double": {"images": 2, "plates": 2},
    }
    assert record["splits"]["test"] == {
        "single": {"images": 0, "plates": 0},
        "double": {"images": 0, "plates": 0},
    }
    assert record["dropped"] == {
        "fake: not a valid plate": 3,
        "fake: rows do not split as a plate does": 1,
    }
    assert record["dropped_total"] == 4
    assert record["near_duplicate_groups"] == 1  # 37H107918 and 37M107918
    assert record["crossings"] == 0
    assert [s["source"] for s in record["sources"]] == [s.SOURCE for s in SOURCES]
    json.dumps(record)  # written as build.json


def test_errata_are_grouped_before_they_are_dropped():
    # 16G111649 is a mislabelled frame of 76G111649. Dropping it must not rename the group,
    # or the plate would move to another split.
    rows = [
        {"plate": "16G111649", "source": "fake", "erratum": "the 7 is labelled 1"},
        {"plate": "76G111649", "source": "fake", "erratum": None},
        {"plate": "51K12345", "source": "fake", "erratum": None},
    ]
    kept, dropped = group_and_drop_errata(rows)
    assert [(r["plate"], r["group"]) for r in kept] == [
        ("76G111649", "16G111649"),
        ("51K12345", "51K12345"),
    ]
    assert dropped == {"fake: listed as mislabelled": 1}


def test_the_same_plate_never_spans_two_splits():
    rows = [{"plate": f"51K1234{i % 20}", "path": f"{i}.jpg"} for i in range(200)]
    splits = split_by_plate(rows)
    seen = [{r["plate"] for r in splits[s]} for s in ("train", "val", "test")]
    assert not (seen[0] & seen[1] or seen[0] & seen[2] or seen[1] & seen[2])


def test_splits_are_70_15_15_within_each_line_type_and_repeatable():
    rows = [
        {"plate": f"51K{i:05d}", "path": f"s{i}.jpg", "line_type": "single"} for i in range(100)
    ] + [{"plate": f"59F1{i:05d}", "path": f"d{i}.jpg", "line_type": "double"} for i in range(40)]
    splits = split_by_plate(rows)
    counts = {s: Counter(r["line_type"] for r in splits[s]) for s in splits}
    assert counts["train"] == {"single": 70, "double": 28}
    assert counts["val"] == {"single": 15, "double": 6}
    assert counts["test"] == {"single": 15, "double": 6}
    assert split_by_plate(list(reversed(rows))) == splits
    assert split_by_plate(rows, seed=1) != splits


def test_dropping_one_plate_leaves_the_other_plates_where_they_were():
    # A plate found mislabelled is dropped later; that must not reshuffle the test split.
    rows = [{"plate": f"51K{i:05d}", "path": f"{i}.jpg"} for i in range(200)]
    before = {r["plate"]: s for s, rs in split_by_plate(rows).items() for r in rs}
    after = {r["plate"]: s for s, rs in split_by_plate(rows[:57] + rows[58:]).items() for r in rs}
    moved = [plate for plate in after if after[plate] != before[plate]]
    assert len(moved) <= 2  # at most one plate at each of the two cut points


def test_plates_one_character_apart_are_one_group():
    # 37H107918 and 37M107918 are one motorbike plate labelled two ways in winter2897.
    plates = ["37H107918", "37M107918", "71B239897", "71B289897", "71B289837", "51K12345"]
    groups = near_duplicate_groups(plates)
    assert groups["37H107918"] == groups["37M107918"]
    assert groups["71B239897"] == groups["71B289897"] == groups["71B289837"]  # a chain
    assert len({groups[p] for p in plates}) == 3


def test_plates_one_insertion_or_deletion_apart_are_one_group():
    # A box missing from one frame: 9xemay298 reads 59X20354, the glare-hidden 9 unlabelled,
    # while the next frame reads 59X203954.
    plates = ["59X20354", "59X203954", "51G25181", "51G2181", "51K12345", "51K12354", "51K1234"]
    groups = near_duplicate_groups(plates)
    assert groups["59X20354"] == groups["59X203954"]
    assert groups["51G2181"] == groups["51G25181"]
    assert groups["51K12345"] == groups["51K12354"] == groups["51K1234"]  # each one deletion
    assert len({groups[p] for p in plates}) == 3
    # Two edits apart stay apart: a swap, or a deletion plus a substitution.
    assert near_duplicate_groups(["51K12345", "51K21345"]) == {
        "51K12345": "51K12345",
        "51K21345": "51K21345",
    }
    assert near_duplicate_groups(["51K12345", "51K1236"]) == {
        "51K12345": "51K12345",
        "51K1236": "51K1236",
    }


def test_crossings_finds_plates_one_edit_apart_in_different_splits():
    splits = {
        "train": [{"plate": "59X203954"}, {"plate": "37M107918"}, {"plate": "51K12345"}],
        "val": [{"plate": "51K21345"}],  # a swap: two edits
        "test": [{"plate": "59X20354"}, {"plate": "37H107918"}, {"plate": "51K12345"}],
    }
    assert crossings(splits) == [
        ("37H107918", "test", "37M107918", "train"),
        ("51K12345", "test", "51K12345", "train"),
        ("59X20354", "test", "59X203954", "train"),
    ]
    assert crossings({"train": [{"plate": "51K12345"}], "val": [], "test": []}) == []


def test_rows_sharing_a_group_share_a_split():
    rows = [{"plate": f"59F1{i:05d}", "path": f"{i}.jpg", "group": str(i // 2)} for i in range(60)]
    splits = split_by_plate(rows)
    where = {r["plate"]: s for s in splits for r in splits[s]}
    assert all(where[f"59F1{i:05d}"] == where[f"59F1{i + 1:05d}"] for i in range(0, 60, 2))
    assert len(splits["test"]) == 10  # 15 % of the 30 groups, two rows each
