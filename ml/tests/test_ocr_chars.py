import datetime

from spl_ml.paths import DATA, REPO, RUNS, repo_relative_text
from spl_ml.train.ocr_chars import best_weights, train_args, yolo_args


def test_the_trainer_uses_the_plans_arguments_and_never_flips_a_plate():
    args = train_args(datetime.date(2026, 11, 24))
    assert args["fliplr"] == 0.0  # a mirrored plate is not a plate (doc 03 section 8)
    assert args == {
        "data": "ml/data/ocr/data.yaml",
        "imgsz": 320,
        "epochs": 120,
        "patience": 25,
        "batch": 64,
        "fliplr": 0.0,
        "mosaic": 0.5,
        "degrees": 7,
        "perspective": 0.0005,
        "seed": 0,
        "device": 0,
        "project": "ml/runs",
        "name": "ocr-chars-20261124",
    }
    assert train_args(datetime.date(2026, 11, 24), batch=32)["batch"] == 32


def test_yolo_gets_absolute_paths_and_the_summary_records_relative_ones():
    # The summary and the report show repository-relative paths; YOLO is given absolute ones, so
    # the run lands in ml/runs whatever the working directory.
    args = train_args(datetime.date(2026, 11, 24))
    given = yolo_args(args)
    assert given == {**args, "data": str(DATA / "ocr" / "data.yaml"), "project": str(RUNS)}
    run = RUNS / "ocr-chars-20261124"
    assert best_weights(run) == "ml/runs/ocr-chars-20261124/weights/best.pt"


def test_paths_inside_the_repository_become_relative_in_any_text():
    inside = str(REPO / "ml" / "runs")
    assert repo_relative_text(inside) == "ml/runs"
    shouted = f"trained on {inside.upper()}, 2 runs"
    assert repo_relative_text(shouted) == "trained on ML/RUNS, 2 runs"
    assert repo_relative_text(r"C:\elsewhere\x.pt") == r"C:\elsewhere\x.pt"
