"""Each exported file against its source on a few frozen samples: what the parity tests assert and
the export report shows.

Parity compares two forms of the same frozen model and selects nothing, so its samples may come
from a test split without making it a second evaluation:
- the character detector reads n crops of the OCR test split, evenly spaced in manifest order,
  with PyTorch (spl_ml.eval.plate.read_trained: Ultralytics on the CPU, as Task 7 read them, from
  the best.pt export.json names) and as ONNX through spl_recognizer.preprocess from the manifest's
  `input`; a read is its `.norm` plate;
- the image encoder embeds n images of the body-type validation split with transformers (the PIL
  image processor and get_image_features on the CPU, as Task 8 embedded them) and as ONNX through
  spl_recognizer.preprocess from the manifest's `input`;
- the plate detector (copied unchanged, so only its recipe is in question) reads n images of the
  same split through open-image-models' own detector and through spl_recognizer.preprocess (the
  report only).
"""

import csv
import json
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from spl_ml.datasets import body_type
from spl_ml.export.export_all import FACTS
from spl_ml.paths import DATA, REPO, use_d_drive_caches
from spl_ml.train.body_type import ENCODER, ENCODER_REVISION, PROCESSOR_BACKEND, load_rgb
from spl_recognizer.manifest import ModelEntry, sha256_file
from spl_recognizer.plate_text import CharBox, read_plate
from spl_recognizer.preprocess import encoder_pixels, letterbox, nms_detections, plate_detections

OCR = DATA / "ocr"
OCR_MANIFEST = OCR / "manifest.csv"
BODY_MANIFEST = body_type.OUT / "manifest.csv"


def evenly_spaced(items: Sequence, n: int) -> list:
    """n items spread across the sequence (the first always), or all of them if there are no
    more than n."""
    if n >= len(items):
        return list(items)
    return [items[i * len(items) // n] for i in range(n)]


def _relative(path: Path) -> str:
    return path.resolve().relative_to(REPO).as_posix()


def _rows(path: Path, split: str) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as f:
        return [row for row in csv.DictReader(f) if row["split"] == split]


# --- the character detector ------------------------------------------------------------------


def exported_char_weights() -> Path | None:
    """The best.pt the character detector was exported from, as export.json records it; None
    while there is no export.json. Refused outside the repository, and when export.json records
    a SHA-256 the file no longer has (retrained since the export)."""
    if not FACTS.is_file():
        return None
    recorded = json.loads(FACTS.read_text(encoding="utf-8"))["sources"]["char_detector"]
    path = (REPO / recorded["weights"]).resolve()
    if not path.is_relative_to(REPO):
        raise ValueError(f"export.json names {recorded['weights']}, outside the repository")
    if "sha256" in recorded and path.is_file() and sha256_file(path) != recorded["sha256"]:
        raise ValueError(
            f"{recorded['weights']} is not the weights exported (SHA-256 {recorded['sha256']}):"
            " export again (python -I -m spl_ml.export.export_all)"
        )
    return path


def char_samples_missing() -> list[str]:
    weights = exported_char_weights()
    if weights is None:
        return [_relative(FACTS)]
    return [_relative(p) for p in (weights, OCR_MANIFEST) if not p.is_file()]


def ocr_test_crops(n: int) -> list[dict]:
    """n rows of the OCR test split (manifest.csv: path, plate, line_type, source, split)."""
    return evenly_spaced(_rows(OCR_MANIFEST, "test"), n)


def torch_char_reads(rows: list[dict]) -> list[str | None]:
    """Each crop's plate as Task 7's evaluation read it: best.pt through Ultralytics on the CPU."""
    use_d_drive_caches()
    from spl_ml.eval.plate import read_trained

    reads, _ = read_trained(exported_char_weights(), rows, "cpu")
    return [read.norm if read else None for read in reads]


def onnx_char_reads(path: Path, entry: ModelEntry, rows: list[dict]) -> list[str | None]:
    """Each crop's plate from the ONNX file, by the manifest's recorded recipe alone."""
    import cv2
    import onnxruntime as ort

    session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    plates = []
    for row in rows:
        bgr = cv2.imread(str(OCR / row["path"]))
        if bgr is None:
            raise FileNotFoundError(f"cannot read {OCR / row['path']}")
        box = letterbox(bgr, entry.input)
        output = session.run(None, {entry.input["name"]: box.tensor})[0]
        chars = [
            CharBox(entry.classes[int(c)], float(score), float(x1), float(y1), float(x2), float(y2))
            for x1, y1, x2, y2, score, c in nms_detections(output, box, bgr.shape)
        ]
        read = read_plate(chars)
        plates.append(read.norm if read else None)
    return plates


# --- the image encoder -----------------------------------------------------------------------


def encoder_samples_missing() -> list[str]:
    """What the encoder's parity needs and is absent: the body-type manifest, the cached
    SigLIP 2 checkpoint."""
    use_d_drive_caches()
    from huggingface_hub import try_to_load_from_cache

    missing = [] if BODY_MANIFEST.is_file() else [_relative(BODY_MANIFEST)]
    cached = try_to_load_from_cache(ENCODER, "model.safetensors", revision=ENCODER_REVISION)
    if not isinstance(cached, str):
        missing.append(f"{ENCODER}@{ENCODER_REVISION} in the Hugging Face cache")
    return missing


def body_type_val_images(n: int) -> list[Path]:
    return [body_type.OUT / row["path"] for row in evenly_spaced(_rows(BODY_MANIFEST, "val"), n)]


def body_type_val_sources(paths: list[Path]) -> dict[str, int]:
    """How many of `paths` each source gave, by the manifest."""
    wanted = {path.relative_to(body_type.OUT).as_posix() for path in paths}
    counts: dict[str, int] = {}
    for row in _rows(BODY_MANIFEST, "val"):
        if row["path"] in wanted:
            counts[row["source"]] = counts.get(row["source"], 0) + 1
    return counts


def hf_embeds(paths: list[Path]) -> np.ndarray:
    """get_image_features (pooled, not normalised) of each image with transformers on the CPU,
    through the PIL image processor, as Task 8 embedded them."""
    use_d_drive_caches()
    import torch
    from transformers import AutoImageProcessor, AutoModel

    options = {"revision": ENCODER_REVISION, "local_files_only": True}
    model = AutoModel.from_pretrained(ENCODER, dtype=torch.float32, use_safetensors=True, **options)
    processor = AutoImageProcessor.from_pretrained(ENCODER, backend=PROCESSOR_BACKEND, **options)
    pixels = processor(images=[load_rgb(p) for p in paths], return_tensors="pt")["pixel_values"]
    with torch.inference_mode():
        features = model.eval().get_image_features(pixel_values=pixels)
    return getattr(features, "pooler_output", features).float().numpy()


def onnx_embeds(path: Path, entry: ModelEntry, paths: list[Path]) -> np.ndarray:
    """image_embeds of each image from the ONNX file, preprocessed by the manifest's recorded
    recipe alone (no transformers)."""
    import onnxruntime as ort

    session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    pixels = np.stack([encoder_pixels(load_rgb(p), entry.input) for p in paths])
    return session.run(None, {entry.input["name"]: pixels})[0]


def package_plate_matches(path: Path, entry: ModelEntry, paths: list[Path]) -> dict:
    """The plate detector on each image through open-image-models' own detector and through the
    recorded recipe: how many images have a plate, and on how many the two give the same boxes
    (to the pixel, as the package truncates them) and scores (to 1e-5)."""
    import cv2
    import onnxruntime as ort
    from open_image_models.detection.core.yolo_v9.inference import YoloV9Detector

    score_min = 0.25
    package = YoloV9Detector(
        path, entry.classes, conf_thresh=score_min, providers=["CPUExecutionProvider"]
    )
    session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    with_plate = identical = 0
    for image_path in paths:
        bgr = cv2.imread(str(image_path))
        theirs = sorted(
            (r.bounding_box.x1, r.bounding_box.y1, r.bounding_box.x2, r.bounding_box.y2)
            + (round(r.confidence, 5),)
            for r in package.predict(bgr)
        )
        box = letterbox(bgr, entry.input)
        output = session.run(None, {entry.input["name"]: box.tensor})[0]
        ours = sorted(
            (int(x1), int(y1), int(x2), int(y2), round(float(score), 5))
            for x1, y1, x2, y2, score, _ in plate_detections(output, box, score_min)
        )
        with_plate += bool(theirs)
        identical += ours == theirs
    return {"n": len(paths), "with_plate": with_plate, "identical": identical}


def cosines(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """The cosine of each row of a with the same row of b."""
    return (a * b).sum(axis=1) / (np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1))
