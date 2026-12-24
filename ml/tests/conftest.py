import os

from spl_ml.paths import use_d_drive_caches


def pytest_configure(config):
    # Ultralytics runs `pip install` for a package it misses, and would change ml/.venv in the
    # middle of a test run. It reads this once, when it is imported.
    os.environ.setdefault("YOLO_AUTOINSTALL", "false")
    config.addinivalue_line("markers", "gpu: needs the CUDA GPU")
    config.addinivalue_line("markers", "models: needs trained model files or downloaded data")
    # Before any test imports huggingface_hub, which reads HF_HOME once, at import: a test that
    # loads from an explicit cache_dir first would otherwise leave the encoder's parity test
    # looking in the default cache, and skipping.
    use_d_drive_caches()
