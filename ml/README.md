# ml - training workspace for the recognizer's models

A separate Python 3.12 GPU environment (RTX 5060; Blackwell needs CUDA 12.8 or later). It is not
part of the platform: `platform/check.py`'s `ml` gate runs its tests when `ml/.venv` exists and
skips otherwise, and CI does not run it (no GPU environment there). Data, caches, runs and the venv
are git-ignored.

## Setup

From the repository root, with the caches on the repository's drive:

    set UV_CACHE_DIR=<repo>\ml\data\cache\uv
    set UV_PYTHON_INSTALL_DIR=<repo>\ml\data\cache\uv-python
    python -m pip install --user uv
    python -m uv python install 3.12
    python -m uv venv ml/.venv --python 3.12
    python -m uv pip install --python ml/.venv torch torchvision --index-url https://download.pytorch.org/whl/cu128
    python -m uv pip install --python ml/.venv -e platform/shared/sp_schemas -e "platform/recognizer[dev,onnx]" -e "ml[roboflow]"

Check the GPU: `ml/.venv/Scripts/python.exe -m spl_ml.gpu_check`

Tests: `ml/.venv/Scripts/python.exe -m pytest ml/tests -m "not gpu and not models"`
