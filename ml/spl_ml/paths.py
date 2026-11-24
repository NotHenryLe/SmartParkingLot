"""Where the ml workspace keeps things. Everything derives from this file's own location."""

import os
from pathlib import Path

ML = Path(__file__).resolve().parent.parent
REPO = ML.parent
DATA = ML / "data"
RUNS = ML / "runs"
REPORTS = ML / "reports"
MODELS_OUT = REPO / "platform/recognizer/models"


def use_d_drive_caches() -> None:
    """Point the model and library caches under ml/data/cache (git-ignored, on the
    repository's drive) unless the caller already set them."""
    cache = DATA / "cache"
    os.environ.setdefault("HF_HOME", str(cache / "hf"))
    os.environ.setdefault("TORCH_HOME", str(cache / "torch"))
    os.environ.setdefault("YOLO_CONFIG_DIR", str(cache / "yolo"))
