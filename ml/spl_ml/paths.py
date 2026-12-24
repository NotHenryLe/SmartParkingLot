"""Where the ml workspace keeps things. Everything derives from this file's own location."""

import os
import re
from pathlib import Path

ML = Path(__file__).resolve().parent.parent
REPO = ML.parent
DATA = ML / "data"
RUNS = ML / "runs"
REPORTS = ML / "reports"
MODELS_OUT = REPO / "platform/recognizer/models"
BACKEND = REPO / "platform/backend"


def repo_relative_text(text: str) -> str:
    """`text` with each path inside the repository (either separator, any case) made relative,
    with forward slashes: what reports and model files record, so they hold no machine's layout."""
    head = re.escape(REPO.anchor.rstrip("\\/"))
    parts = r"[\\/]".join(re.escape(part) for part in REPO.parts[1:])
    pattern = re.compile(head + r"[\\/]" + parts + r"[\\/]([^\s'\",;]+)", re.IGNORECASE)
    return pattern.sub(lambda m: m.group(1).replace("\\", "/"), text)


def use_d_drive_caches() -> None:
    """Point the model and library caches under ml/data/cache (git-ignored, on the
    repository's drive) unless the caller already set them."""
    cache = DATA / "cache"
    os.environ.setdefault("HF_HOME", str(cache / "hf"))
    os.environ.setdefault("TORCH_HOME", str(cache / "torch"))
    os.environ.setdefault("YOLO_CONFIG_DIR", str(cache / "yolo"))
