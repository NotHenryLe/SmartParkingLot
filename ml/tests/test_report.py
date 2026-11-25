import datetime
import json
from types import SimpleNamespace

import pytest
from sp_schemas.enums import PlateLineType

from spl_ml.eval import report
from spl_ml.eval.plate import (
    align,
    build_report,
    char_confusions,
    score_plates,
    score_plates_by_plate,
)
from spl_ml.metrics import wilson_interval
from spl_ml.paths import REPO

SINGLE, DOUBLE = PlateLineType.SINGLE, PlateLineType.DOUBLE


def test_score_plates_splits_by_line_type():
    pairs = [
        ("51K12345", "51K12345", SINGLE),
        (None, "59F123456", DOUBLE),
        ("59F123456", "59F123456", DOUBLE),
    ]
    s = score_plates(pairs)
    assert s["all"]["exact"] == pytest.approx(2 / 3)
    assert s["double"]["exact"] == pytest.approx(1 / 2) and s["double"]["n"] == 2
    assert s["single"]["char_accuracy"] == 1.0
    assert s["all"]["exact_ci"] == pytest.approx(wilson_interval(2, 3), abs=1e-9)


def test_score_plates_holds_the_four_keys_and_an_empty_group_scores_nothing():
    s = score_plates([("51K12345", "51K12345", SINGLE)])
    assert set(s) == {"all", "single", "double"}
    assert all(set(group) == {"n", "exact", "exact_ci", "char_accuracy"} for group in s.values())
    assert s["double"] == {"n": 0, "exact": None, "exact_ci": (0.0, 1.0), "char_accuracy": None}


def test_score_plates_by_plate_takes_the_majority_of_each_plates_frames():
    pairs = [
        # 2 of 3 frames read exactly: the plate counts as exact
        ("51K12345", "51K12345", SINGLE),
        ("51K12345", "51K12345", SINGLE),
        ("51K1234", "51K12345", SINGLE),
        # 1 of 2: a tie counts as wrong
        ("59F123456", "59F123456", DOUBLE),
        (None, "59F123456", DOUBLE),
        # 1 of 1
        ("59X203954", "59X203954", DOUBLE),
    ]
    s = score_plates_by_plate(pairs)
    assert (s["all"]["n"], s["single"]["n"], s["double"]["n"]) == (3, 1, 2)
    assert s["all"]["exact"] == pytest.approx(2 / 3)
    assert s["all"]["exact_ci"] == pytest.approx(wilson_interval(2, 3), abs=1e-9)
    assert s["double"]["exact"] == pytest.approx(1 / 2)
    assert s["double"]["exact_ci"] == pytest.approx(wilson_interval(1, 2), abs=1e-9)
    # a plate's character accuracy is the mean over its frames; the group's, the mean over plates
    assert s["single"]["char_accuracy"] == pytest.approx((1 + 1 + 7 / 8) / 3)
    assert s["double"]["char_accuracy"] == pytest.approx(((1 + 0) / 2 + 1) / 2)
    assert s["all"]["char_accuracy"] == pytest.approx(((1 + 1 + 7 / 8) / 3 + 0.5 + 1) / 3)


def test_score_plates_by_plate_refuses_a_plate_with_two_line_types():
    with pytest.raises(ValueError, match="51K12345"):
        score_plates_by_plate([("51K12345", "51K12345", SINGLE), (None, "51K12345", DOUBLE)])


def test_align_pairs_characters_by_edit_distance_not_by_position():
    # a missing 3 shifts every later character; the alignment still pairs them right
    assert align("59F12456", "59F123456") == [
        ("5", "5"), ("9", "9"), ("F", "F"), ("1", "1"), ("2", "2"),
        ("3", None), ("4", "4"), ("5", "5"), ("6", "6"),
    ]
    # a substitution and an extra character
    assert align("S9F1234567", "59F123456") == [
        ("5", "S"), ("9", "9"), ("F", "F"), ("1", "1"), ("2", "2"),
        ("3", "3"), ("4", "4"), ("5", "5"), ("6", "6"), (None, "7"),
    ]
    assert align(None, "51") == [("5", None), ("1", None)]


def test_char_confusions_count_truth_against_prediction():
    counts = char_confusions([("51K1234", "51K12345"), (None, "59"), ("B1", "81")])
    assert counts[("5", "5")] == 1
    assert counts[("5", None)] == 2  # the last 5 of 51K12345, and the 5 of an unread plate
    assert counts[("9", None)] == 1
    assert counts[("8", "B")] == 1
    assert counts[("1", "1")] == 3
    assert sum(counts.values()) == 8 + 2 + 2


def test_build_report_judges_acceptance_per_plate_not_per_image(tmp_path):
    # plate A: 5 frames, the trained model reads 3 (a majority), the baseline all 5;
    # plate B: 1 frame, only the trained model reads it. Per image the baseline leads (5/6 to
    # 4/6); per plate the trained model does (2/2 to 1/2), and per plate is what counts.
    a, b = "59F123456", "59X203954"
    rows = [
        {"path": f"images/test/{i}.jpg", "plate": plate, "line_type": "double",
         "source": "winter2897", "split": "test"}
        for i, plate in enumerate([a] * 5 + [b])
    ]
    trained = [a, a, a, "59F12345", None, b]
    baseline = [a, a, a, a, a, "59X20395"]
    reads = [SimpleNamespace(norm=p, line_type=DOUBLE) if p else None for p in trained]
    weights = tmp_path / "best.pt"
    weights.write_bytes(b"weights")

    sections, data = build_report(weights, "cpu", rows, reads, [0.01] * 6, baseline, [0.02] * 6,
                                  None)

    assert data["trained"]["per_image"]["double"]["exact"] == pytest.approx(4 / 6)
    assert data["baseline"]["per_image"]["double"]["exact"] == pytest.approx(5 / 6)
    assert data["acceptance"] == {
        "rule": "trained per-plate 2-line exact match > baseline's (spec 10.2, ruling R8)",
        "trained": 1.0,
        "baseline": 0.5,
        "met": True,
    }
    markdown = "\n".join(body for _, body in sections)
    assert "public test split" in markdown
    assert "92 %" not in markdown and "92%" not in markdown  # FR-3.1 is never claimed
    missed = {"5": 2, "9": 1, "F": 1, "1": 1, "2": 1, "3": 1, "4": 1, "6": 2}
    assert data["trained"]["confusions"]["missed"] == missed


def test_build_report_shows_the_training_paths_relative_to_the_repository(tmp_path):
    # summary.json from before the fix holds absolute paths (ml/runs/ocr-chars-20261124's does).
    rows = [{"path": "images/test/0.jpg", "plate": "59F123456", "line_type": "double",
             "source": "winter2897", "split": "test"}]  # fmt: skip
    weights = tmp_path / "best.pt"
    weights.write_bytes(b"weights")
    training = {
        "args": {"data": str(REPO / "ml/data/ocr/data.yaml"), "epochs": 120, "patience": 25,
                 "project": str(REPO / "ml" / "runs"), "name": "ocr-chars-20261124"},
        "base_weights": "yolo11n.pt", "batch_deviation": None, "started": "2026-11-24T18:58",
        "seconds": 60, "epochs_run": 109, "best_epoch": 84, "stopped_early": True,
        "val_map50": 0.99, "val_map50_95": 0.75,
        "weights": str(REPO / "ml/runs/ocr-chars-20261124/weights/best.pt"),
    }  # fmt: skip
    read = SimpleNamespace(norm="59F123456", line_type=DOUBLE)
    sections, data = build_report(
        weights, "cpu", rows, [read], [0.01], ["59F12345"], [0.02], training
    )
    markdown = "\n".join(body for _, body in sections)
    assert "data=ml/data/ocr/data.yaml" in markdown and "project=ml/runs" in markdown
    assert data["training"]["args"]["project"] == "ml/runs"
    assert data["training"]["weights"] == "ml/runs/ocr-chars-20261124/weights/best.pt"
    assert REPO.name not in json.dumps(data) + markdown  # no absolute path into the repository


def test_write_report_heads_the_markdown_with_date_commit_and_test_sets(tmp_path, monkeypatch):
    monkeypatch.setattr(report, "REPORTS", tmp_path)
    monkeypatch.setattr(report, "_today", lambda: datetime.date(2026, 11, 24))
    monkeypatch.setattr(report, "_commit", lambda: "abc1234")
    data = {"test_sets": ["winter2897, public test split: 305 images"], "score": (0.5, 1)}
    path = report.write_report("plate-ocr", "Plate OCR", [("Results", "| a |\n|---|\n| 1 |")], data)

    assert path == tmp_path / "2026-11-24-plate-ocr.md"
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    assert lines[0] == "# Plate OCR"
    head = "\n".join(lines[:8])
    assert "2026-11-24" in head and "abc1234" in head
    assert "winter2897, public test split: 305 images" in head
    assert "## Results\n\n| a |\n|---|\n| 1 |\n" in text

    saved = json.loads((tmp_path / "2026-11-24-plate-ocr.json").read_text(encoding="utf-8"))
    assert saved["date"] == "2026-11-24" and saved["commit"] == "abc1234"
    assert saved["title"] == "Plate OCR" and saved["score"] == [0.5, 1]


def test_write_report_refuses_a_report_without_its_test_sets(tmp_path, monkeypatch):
    monkeypatch.setattr(report, "REPORTS", tmp_path)
    with pytest.raises(ValueError, match="test_sets"):
        report.write_report("plate-ocr", "Plate OCR", [], {})
    assert list(tmp_path.iterdir()) == []
