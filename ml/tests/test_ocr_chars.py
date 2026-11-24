import datetime

from spl_ml.paths import DATA, RUNS
from spl_ml.train.ocr_chars import train_args


def test_the_trainer_uses_the_plans_arguments_and_never_flips_a_plate():
    args = train_args(datetime.date(2026, 11, 24))
    assert args["fliplr"] == 0.0  # a mirrored plate is not a plate (doc 03 section 8)
    assert args == {
        "data": str(DATA / "ocr" / "data.yaml"),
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
        "project": str(RUNS),
        "name": "ocr-chars-20261124",
    }
    assert train_args(datetime.date(2026, 11, 24), batch=32)["batch"] == 32
