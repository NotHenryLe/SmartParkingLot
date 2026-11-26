import os
from pathlib import Path

import pytest


def models_dir() -> Path:
    default = Path(__file__).resolve().parents[1] / "models"
    return Path(os.environ.get("MODELS_DIR") or default)


@pytest.fixture(scope="session")
def models():
    from spl_recognizer.pipeline import Models, ModelsError

    try:
        return Models.load(models_dir())
    except ModelsError as error:
        if "is missing" not in str(error):  # a hash mismatch is a failure, not an absence
            raise
        pytest.skip(f"model files absent: set MODELS_DIR ({error})")
