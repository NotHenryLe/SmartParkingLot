"""The exported files behave like their sources (plan 4b task 9).

Each test skips while the manifest, a file it lists or a test's samples are absent. Parity compares
two forms of the same frozen model and selects nothing, so its samples may come from a test split
without making this a second evaluation. The ONNX side runs through spl_recognizer.preprocess, from
the manifest's recorded `input` alone: what the recognizer service (plan 4c) does, so these tests
prove the recipe as well as the export. The imports sit inside the tests: they need the trained
models, and collecting this file stays cheap where they are absent.
"""

import pytest

from spl_ml.paths import MODELS_OUT
from spl_recognizer.manifest import Manifest, load_manifest, verify

pytestmark = pytest.mark.models

MANIFEST = MODELS_OUT / "manifest.json"


def manifest_with_files() -> Manifest:
    """The manifest, or a skip when it or any file it lists is absent."""
    if not MANIFEST.is_file():
        pytest.skip(f"no {MANIFEST.name}: run python -m spl_ml.export.export_all")
    manifest = load_manifest(MANIFEST)
    missing = [m.file for m in manifest.models.values() if not (MODELS_OUT / m.file).is_file()]
    if missing:
        pytest.skip(f"model files absent: {', '.join(missing)}")
    return manifest


def skip_if_missing(missing: list[str]) -> None:
    if missing:
        pytest.skip(f"absent: {', '.join(missing)}")


def test_char_detector_onnx_reads_like_the_pytorch_model():
    manifest = manifest_with_files()
    from spl_ml.export import parity

    skip_if_missing(parity.char_samples_missing())
    entry = manifest.models["char_detector"]
    crops = parity.ocr_test_crops(n=40)
    ours = parity.onnx_char_reads(MODELS_OUT / entry.file, entry, crops)
    theirs = parity.torch_char_reads(crops)
    agree = sum(a == b for a, b in zip(ours, theirs, strict=True))
    assert agree >= 38  # >= 95 % identical plate strings


def test_image_encoder_onnx_matches_transformers():
    manifest = manifest_with_files()
    from spl_ml.export import parity

    skip_if_missing(parity.encoder_samples_missing())
    entry = manifest.models["image_encoder"]
    images = parity.body_type_val_images(n=10)
    ours = parity.onnx_embeds(MODELS_OUT / entry.file, entry, images)
    theirs = parity.hf_embeds(images)
    assert (parity.cosines(ours, theirs) >= 0.999).all()


def test_manifest_verifies():
    manifest = manifest_with_files()
    assert set(manifest.models) == {
        "vehicle_detector", "plate_detector", "char_detector",
        "image_encoder", "body_type_head", "zero_shot_text",
    }  # fmt: skip
    assert verify(manifest, MODELS_OUT) == []
