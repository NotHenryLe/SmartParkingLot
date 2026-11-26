"""Train the character detector: YOLO11n on ml/data/ocr/, one box per character.

    python -m spl_ml.train.ocr_chars [--batch 32]

The arguments are plan 4b task 7's, fixed before any test result was seen; `--batch` exists only
for the plan's one allowed deviation (halve the batch once if CUDA runs out of memory at 64).
Writes ml/runs/ocr-chars-<YYYYMMDD>/ (the weights in weights/best.pt) and summary.json there:
the arguments, the epochs run, the best epoch, the final validation mAP50 and the time taken, with
paths relative to the repository root. Horizontal flips stay off (doc 03 section 8): a mirrored
plate is not a plate.
"""

import argparse
import datetime
import json
import time
from pathlib import Path

from spl_ml.paths import DATA, REPO, RUNS, use_d_drive_caches

DATA_YAML = DATA / "ocr" / "data.yaml"
#: YOLO11n's COCO weights (AGPL-3.0, Ultralytics), downloaded here on first use rather than into
#: the working directory.
BASE_WEIGHTS = DATA / "cache" / "yolo" / "weights" / "yolo11n.pt"
IMGSZ = 320
BATCH = 64


def _relative(path: Path) -> str:
    return path.resolve().relative_to(REPO).as_posix()


def train_args(date: datetime.date, batch: int = BATCH) -> dict:
    """The keyword arguments of YOLO.train for a run started on `date`, as summary.json and the
    report record them: paths relative to the repository root (yolo_args gives YOLO them
    absolute)."""
    return {
        "data": _relative(DATA_YAML),
        "imgsz": IMGSZ,
        "epochs": 120,
        "patience": 25,
        "batch": batch,
        "fliplr": 0.0,
        "mosaic": 0.5,
        "degrees": 7,
        "perspective": 0.0005,
        "seed": 0,
        "device": 0,
        "project": _relative(RUNS),
        "name": f"ocr-chars-{date:%Y%m%d}",
    }


def yolo_args(args: dict) -> dict:
    """`args` with its paths absolute, so the run reads ml/data and writes ml/runs whatever the
    working directory."""
    return {**args, "data": str(REPO / args["data"]), "project": str(REPO / args["project"])}


def best_weights(save_dir: Path) -> str:
    """A run's best.pt, relative to the repository root."""
    return _relative(save_dir / "weights" / "best.pt")


def load_yolo(weights: Path):
    """A YOLO model, with Ultralytics' usage analytics off for this process."""
    from ultralytics import YOLO
    from ultralytics.utils import events

    events.events.enabled = False
    return YOLO(str(weights))


def main() -> None:
    use_d_drive_caches()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--batch", type=int, default=BATCH, help="64; 32 only after CUDA ran out of memory at 64"
    )
    args = parser.parse_args()

    BASE_WEIGHTS.parent.mkdir(parents=True, exist_ok=True)
    model = load_yolo(BASE_WEIGHTS)
    kwargs = train_args(datetime.date.today(), args.batch)
    started = datetime.datetime.now().astimezone()
    clock = time.perf_counter()
    metrics = model.train(**yolo_args(kwargs))
    seconds = time.perf_counter() - clock

    trainer = model.trainer
    save_dir = Path(trainer.save_dir)
    deviation = None
    if args.batch != BATCH:
        deviation = f"batch {args.batch}: CUDA ran out of memory at {BATCH}"
    summary = {
        "args": kwargs,
        "base_weights": BASE_WEIGHTS.name,
        "batch_deviation": deviation,
        "started": started.isoformat(timespec="seconds"),
        "seconds": round(seconds),
        "epochs_run": trainer.epoch + 1,
        "best_epoch": trainer.stopper.best_epoch,
        "stopped_early": trainer.epoch + 1 < kwargs["epochs"],
        "val_map50": float(metrics.box.map50),
        "val_map50_95": float(metrics.box.map),
        "weights": best_weights(save_dir),
    }
    (save_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"run: {_relative(save_dir)}")
    print(
        f"epochs run: {summary['epochs_run']} (best {summary['best_epoch']}), "
        f"time: {seconds / 60:.1f} min"
    )
    print(f"validation mAP50: {summary['val_map50']:.4f}, mAP50-95: {summary['val_map50_95']:.4f}")


if __name__ == "__main__":
    main()
