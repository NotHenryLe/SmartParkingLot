"""Export every recognition model to platform/recognizer/models/ and write manifest.json.

    python -I -m spl_ml.export.export_all [--char-weights ml/runs/ocr-chars-<date>/weights/best.pt]

One file per ModelRole (spl_recognizer.manifest), each made as plan 4b task 9 says, on the CPU:
- vehicle_detector.onnx: Ultralytics YOLO11s (COCO; yolo11s.pt from the Ultralytics release,
  cached in ml/data/cache/yolo/weights), `export(format="onnx", imgsz=640, opset=17,
  simplify=True, nms=True)` with Ultralytics' default thresholds written out;
- plate_detector.onnx: open-image-models' yolo-v9-t-640-license-plate-end2end, the ONNX file the
  package downloads (cached in ml/data/cache/open-image-models), copied unchanged;
- char_detector.onnx: Task 7's best.pt, exported as the vehicle detector at imgsz=320, with the
  thresholds Task 7's evaluation read it with (spl_ml.eval.plate: conf 0.25, IoU 0.5) in its NMS.
  The weights are the ones the newest plate-ocr report evaluated (its `trained.weights`, or
  `--char-weights`), refused unless their SHA-256 is that report's, so the manifest's "evaluated
  in" names the report that measured them;
- image_encoder.onnx: SigLIP 2's vision tower (`get_image_features`, the pooled output, not
  normalised), torch.onnx.export at opset 17 with a dynamic batch; and an int8 copy
  (onnxruntime.quantization.quantize_dynamic) in ml/runs/export/, for spl_ml.eval.latency to choose
  between;
- body_type_head.npz and zero_shot_text.npz: Task 8's, copied unchanged.

Each entry's `input` records the exact recipe spl_recognizer.preprocess implements (the code the
service runs); `output` says what comes out and how to read it. Ultralytics never installs a package
here (YOLO_AUTOINSTALL=false), so `simplify=True` slims the graph with onnxslim only where onnxslim
is installed; the run records whether it was. The manifest goes through Manifest (so it validates),
is read back and verified. What the export report needs besides (opsets, shapes, sizes, versions,
the encoder's export check) goes to ml/runs/export/export.json.
"""

import argparse
import datetime
import importlib.util
import json
import os
import re
import shutil
import typing
from importlib import metadata
from pathlib import Path

import numpy as np

from spl_ml.datasets import synthetic_plates, winter2897
from spl_ml.datasets.body_type import STANFORD, VTID2
from spl_ml.eval import plate
from spl_ml.paths import DATA, MODELS_OUT, REPO, REPORTS, RUNS, use_d_drive_caches
from spl_ml.train.body_type import ENCODER, ENCODER_REVISION, ENCODER_URL, PROCESSOR_BACKEND
from spl_ml.train.ocr_chars import BASE_WEIGHTS
from spl_recognizer.manifest import (
    Manifest,
    ModelEntry,
    ModelRole,
    load_manifest,
    sha256_file,
    verify,
)
from spl_recognizer.plate_text import CHAR_CLASSES

ROLES: tuple[str, ...] = typing.get_args(ModelRole)
WORK = RUNS / "export"
FACTS = WORK / "export.json"
MANIFEST = MODELS_OUT / "manifest.json"
OPSET = 17

YOLO11S_URL = "https://github.com/ultralytics/assets/releases/download/v8.4.0/yolo11s.pt"
YOLO11S = DATA / "cache" / "yolo" / "weights" / "yolo11s.pt"
#: Where Task 7's base weights (spl_ml.train.ocr_chars.BASE_WEIGHTS) came from: Ultralytics'
#: download of yolo11n.pt (ml/runs/ocr-chars-20261124.log).
YOLO11N_URL = "https://github.com/ultralytics/assets/releases/download/v8.4.0/yolo11n.pt"
#: A drive-letter path ("D:\..." or "D:/..."), not the "s:/" of "https://".
DRIVE_PATH = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]:[\\/]")
PLATE_MODEL = "yolo-v9-t-640-license-plate-end2end"
PLATE_CACHE = DATA / "cache" / "open-image-models"
PLATE_REPO = "https://github.com/ankandrew/open-image-models"
HEAD = RUNS / "body_type" / "body_type_head.npz"
TEXT = RUNS / "body_type" / "zero_shot_text.npz"
ENCODER_FP32 = WORK / "image_encoder.onnx"
ENCODER_INT8 = WORK / "image_encoder_int8.onnx"

#: The NMS inside the two YOLO11 files. The vehicle detector's are Ultralytics' defaults; the
#: character detector's are the thresholds Task 7's evaluation read it with.
VEHICLE_NMS = {"conf": 0.25, "iou": 0.7, "max_det": 300}
CHAR_NMS = {"conf": plate.CONF, "iou": plate.IOU, "max_det": 300}
#: The COCO classes the recognizer keeps from the vehicle detector.
VEHICLE_CLASSES = ("car", "motorcycle", "bus", "truck")

FILES = {
    "vehicle_detector": "vehicle_detector.onnx",
    "plate_detector": "plate_detector.onnx",
    "char_detector": "char_detector.onnx",
    "image_encoder": "image_encoder.onnx",
    "body_type_head": "body_type_head.npz",
    "zero_shot_text": "zero_shot_text.npz",
}
#: The brief's table, with ruling R10: the character detector's and the body-type head's name the
#: data actually used (no Roboflow set; no Kaggle set), the head's as Task 8's report states it.
LICENCES = {
    "vehicle_detector": "AGPL-3.0 (Ultralytics)",
    "plate_detector": "MIT (open-image-models)",
    "char_detector": (
        "AGPL-3.0 (trained with Ultralytics); data: winter2897 (no licence stated),"
        " synthetic (Barlow Condensed, OFL 1.1)"
    ),
    "image_encoder": "Apache-2.0",
    "body_type_head": (
        f"data: VTID2 ({VTID2.url}): {VTID2.licence}; Stanford Cars via the Hugging Face mirror"
        f" tanganke/stanford_cars ({STANFORD.url}): {STANFORD.licence}"
    ),
    "zero_shot_text": "Apache-2.0",
}


# --- the recorded contracts ------------------------------------------------------------------


def letterbox_input(name: str, size: int) -> dict:
    """A YOLO detector's recorded `input`: the letterbox both Ultralytics (for an ONNX model) and
    open-image-models apply, as spl_recognizer.preprocess.letterbox implements it."""
    return {
        "name": name,
        "shape": [1, 3, size, size],
        "dtype": "float32",
        "layout": "NCHW",
        "colour": "RGB",
        "letterbox": {
            "height": size,
            "width": size,
            "pad_value": 114,
            "interpolation": "cv2.INTER_LINEAR",
            "scaleup": True,
        },
        "divide_by": 255.0,
        "recipe": (
            f"From a BGR uint8 image (h, w): r = min({size} / h, {size} / w), scaling up as well"
            " as down; new_w = max(round(w * r), 1), new_h = max(round(h * r), 1) (Python's"
            " round, half to even); cv2.resize to (new_w, new_h) with INTER_LINEAR unless that"
            f" is the image's own size; dw = ({size} - new_w) / 2, dh = ({size} - new_h) / 2;"
            " cv2.copyMakeBorder with (114, 114, 114): top = round(dh - 0.1), bottom ="
            " round(dh + 0.1), left = round(dw - 0.1), right = round(dw + 0.1); BGR to RGB; HWC"
            " to CHW; float32 divided by 255; a batch axis of 1."
        ),
        "made_with": (
            "ultralytics.data.augment.LetterBox(auto=False), as Ultralytics' predictor feeds an"
            " ONNX model, then BGR to RGB, CHW, float32 / 255"
        ),
    }


def encoder_input(processor: dict) -> dict:
    """The image encoder's recorded `input`, from its image processor's configuration (the PIL
    backend's); refuses a configuration whose steps the recipe does not describe."""
    expected = {"do_resize": True, "do_rescale": True, "do_normalize": True, "resample": 2}
    for key, value in expected.items():
        if processor.get(key) != value:
            raise ValueError(
                f"the image processor's {key} is {processor.get(key)!r}, not {value!r}: the"
                " recorded recipe would not be the processor's"
            )
    for key in ("do_center_crop", "do_pad"):
        if processor.get(key):
            raise ValueError(f"the image processor sets {key}, which the recipe does not do")
    size = processor["size"]
    height, width = size["height"], size["width"]
    return {
        "name": "pixel_values",
        "shape": ["N", 3, height, width],
        "dtype": "float32",
        "layout": "NCHW",
        "colour": "RGB",
        "orientation": (
            "upright: a decoded file's EXIF orientation applied (ImageOps.exif_transpose)"
        ),
        "resize": {
            "height": height,
            "width": width,
            "library": "Pillow",
            "resample": "BILINEAR",
            "keep_aspect": False,
        },
        "rescale_factor": processor["rescale_factor"],
        "mean": list(processor["image_mean"]),
        "std": list(processor["image_std"]),
        "recipe": (
            "From an upright RGB Pillow image (a BGR frame crop: Image.fromarray(crop[..., ::-1])):"
            f" image.resize(({width}, {height}), Image.BILINEAR), the aspect ratio not kept"
            " (Pillow's bilinear filter widens as it shrinks, so cv2.INTER_LINEAR is not the same);"
            " uint8 to float64, times rescale_factor, to float32; (x - mean) / std per channel;"
            " HWC to CHW; images stacked on a batch axis. The embeddings of Task 8's head and"
            " zero-shot text were made this way."
        ),
        "made_with": (
            f"transformers {metadata.version('transformers')} SiglipImageProcessorPil (backend"
            f" '{PROCESSOR_BACKEND}') of {ENCODER} at {ENCODER_REVISION}, resizing with Pillow"
            f" {metadata.version('pillow')}"
        ),
    }


def write_manifest(entries: dict[str, ModelEntry], path: Path) -> Manifest:
    """Write the manifest through Manifest, in the roles' order, and read it back. The recognizer
    refuses a manifest without all six roles, so this does too."""
    missing = [role for role in ROLES if role not in entries]
    if missing:
        raise ValueError(f"the manifest needs every role; missing: {', '.join(missing)}")
    manifest = Manifest(schema_version=1, models={role: entries[role] for role in ROLES})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(manifest.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return load_manifest(path)


# --- the exports -----------------------------------------------------------------------------


def _relative(path: Path) -> str:
    """`path` relative to the repository root, with forward slashes. A path outside the repository
    is refused: the manifest and export.json name files the next checkout must find."""
    try:
        return path.resolve().relative_to(REPO).as_posix()
    except ValueError:
        raise ValueError(f"{path} is outside the repository ({REPO})") from None


def _latest_report(name: str) -> str:
    reports = sorted(REPORTS.glob(f"*-{name}.md"))
    return _relative(reports[-1]) if reports else f"(no ml/reports/*-{name}.md)"


def evaluated_char_weights(given: Path | None = None) -> tuple[Path, Path]:
    """The character detector's weights and the plate-ocr report (its markdown) that evaluated
    them: `given` (relative to the repository root, or absolute), else the newest plate-ocr
    report's `trained.weights`. Refused outside the repository, and unless the file's SHA-256 is
    the one the newest report measured: after a retrain, export only what was evaluated."""
    reports = sorted(REPORTS.glob("*-plate-ocr.json"))
    if not reports:
        raise ValueError(
            "no ml/reports/*-plate-ocr.json: evaluate the character detector"
            " (ml/README.md, step 4) before exporting it"
        )
    report = reports[-1]
    trained = json.loads(report.read_text(encoding="utf-8"))["trained"]
    path = Path(given) if given is not None else Path(trained["weights"])
    path = path if path.is_absolute() else REPO / path
    shown = _relative(path)
    if not path.is_file():
        raise ValueError(f"{shown} does not exist")
    found = sha256_file(path)
    if found != trained["sha256"]:
        raise ValueError(
            f"{shown} (SHA-256 {found}) is not the model {_relative(report)} evaluated"
            f" ({trained['weights']}, SHA-256 {trained['sha256']}): evaluate it first"
            " (ml/README.md, step 4), then export"
        )
    return path, report.with_suffix(".md")


def onnx_facts(path: Path) -> dict:
    """An ONNX file's size, opset, IR version, producer and its inputs and outputs as
    onnxruntime's CPU provider sees them."""
    import onnx
    import onnxruntime as ort

    model = onnx.load(str(path))
    opset = next(o.version for o in model.opset_import if o.domain in ("", "ai.onnx"))
    session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])

    def tensors(items) -> list[dict]:
        return [{"name": t.name, "shape": list(t.shape), "type": t.type} for t in items]

    return {
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "opset": opset,
        "ir_version": model.ir_version,
        "producer": f"{model.producer_name} {model.producer_version}".strip(),
        "inputs": tensors(session.get_inputs()),
        "outputs": tensors(session.get_outputs()),
    }


def nms_constants(path: Path) -> dict:
    """The thresholds of the file's one NonMaxSuppression node, from the Constant nodes or
    initializers that feed it: max_output_boxes_per_class, iou_threshold and, when given,
    score_threshold."""
    import onnx
    from onnx import numpy_helper

    graph = onnx.load(str(path), load_external_data=False).graph
    nodes = [n for n in graph.node if n.op_type == "NonMaxSuppression"]
    if len(nodes) != 1:
        raise ValueError(f"{path.name} has {len(nodes)} NonMaxSuppression nodes, not one")
    known = {t.name: numpy_helper.to_array(t) for t in graph.initializer}
    for node in graph.node:
        if node.op_type == "Constant":
            value = next(a for a in node.attribute if a.name == "value")
            known[node.output[0]] = numpy_helper.to_array(value.t)
    names = ("max_output_boxes_per_class", "iou_threshold", "score_threshold")
    found = {}
    for name, tensor in zip(names, nodes[0].input[2:], strict=False):
        if tensor not in known:
            raise ValueError(f"{path.name}: the NMS {name} ({tensor}) is not a constant")
        value = known[tensor].reshape(-1)[0]
        found[name] = int(value) if name.startswith("max") else round(float(value), 6)
    return found


def _repo_relative_text(text: str) -> str:
    """`text` with each path inside the repository (either separator, any case) made relative,
    with forward slashes."""
    head = re.escape(REPO.anchor.rstrip("\\/"))
    parts = r"[\\/]".join(re.escape(part) for part in REPO.parts[1:])
    pattern = re.compile(head + r"[\\/]" + parts + r"[\\/]([^\s'\",;]+)", re.IGNORECASE)
    return pattern.sub(lambda m: m.group(1).replace("\\", "/"), text)


def drive_letter_paths(path: Path) -> dict[str, str]:
    """The ONNX file's metadata properties whose value holds a drive-letter path."""
    import onnx

    model = onnx.load(str(path), load_external_data=False)
    return {p.key: p.value for p in model.metadata_props if DRIVE_PATH.search(p.value)}


def scrub_metadata(path: Path) -> list[str]:
    """Make the paths inside the repository in the file's metadata repository-relative (Ultralytics
    writes "trained on <absolute data.yaml>" into `description`), rewriting the file; the keys
    changed. Refuses a file still holding a drive-letter path: it would ship in the service's
    image."""
    import onnx

    model = onnx.load(str(path), load_external_data=False)
    changed = []
    for prop in model.metadata_props:
        relative = _repo_relative_text(prop.value)
        if relative != prop.value:
            prop.value = relative
            changed.append(prop.key)
    left = [p.key for p in model.metadata_props if DRIVE_PATH.search(p.value)]
    if left:
        raise ValueError(f"{path.name}: metadata {', '.join(left)} still holds a drive-letter path")
    if changed:
        onnx.save(model, str(path))
    return changed


def check_nms_supported() -> None:
    """Ultralytics embeds NMS in an ONNX export only from 8.3.x on; the brief's fallback (a raw
    output, NMS left to plan 4c) is not built, so an Ultralytics without it stops the export."""
    from ultralytics.engine.exporter import export_formats

    formats = export_formats()
    arguments = formats["Arguments"][list(formats["Argument"]).index("onnx")]
    if "nms" not in arguments:
        raise SystemExit(
            f"ultralytics {metadata.version('ultralytics')} cannot embed NMS in an ONNX export:"
            " export without it, record output 'raw' and its layout (plan 4b task 9's fallback)"
        )


def export_yolo(weights: Path, role: str, imgsz: int, nms: dict) -> tuple[list[str], list[str]]:
    """`weights` exported to ONNX with NMS inside (staged in ml/runs/export/ so nothing is
    written beside the source), its metadata's paths made relative, its NMS IoU checked against
    `nms`, copied to the models folder; the model's class names in order, the metadata changed."""
    from spl_ml.train.ocr_chars import load_yolo

    staged = WORK / f"{role}.pt"
    shutil.copyfile(weights, staged)
    model = load_yolo(staged)
    exported = Path(
        model.export(
            format="onnx", imgsz=imgsz, opset=OPSET, simplify=True, nms=True, device="cpu", **nms
        )
    )
    scrubbed = scrub_metadata(exported)
    iou = nms_constants(exported)["iou_threshold"]
    if abs(iou - nms["iou"]) > 1e-6:
        raise ValueError(f"{role}'s graph has NMS IoU {iou}, not {nms['iou']}")
    shutil.copyfile(exported, MODELS_OUT / FILES[role])
    return [model.names[i] for i in range(len(model.names))], scrubbed


def fetch_plate_detector():
    """The package's own download of the plate detector, copied unchanged; its registry entry."""
    from open_image_models.detection.core.hub import DETECTION_MODELS, download_model

    path = download_model(PLATE_MODEL, save_directory=PLATE_CACHE / PLATE_MODEL)
    shutil.copyfile(path, MODELS_OUT / FILES["plate_detector"])
    return Path(path), DETECTION_MODELS[PLATE_MODEL]


def export_encoder() -> dict:
    """SigLIP 2's vision tower to ONNX (fp32, dynamic batch) and its int8 copy; the fp32 file is
    checked against PyTorch on seeded random inputs (a batch of 3, not the traced 2)."""
    import onnxruntime as ort
    import torch
    from onnxruntime.quantization import QuantType, quantize_dynamic
    from transformers import AutoImageProcessor, AutoModel

    class ImageEncoder(torch.nn.Module):
        def __init__(self, model):
            super().__init__()
            self.model = model

        def forward(self, pixel_values):
            features = self.model.get_image_features(pixel_values=pixel_values)
            return getattr(features, "pooler_output", features)

    options = {"revision": ENCODER_REVISION, "local_files_only": True}
    model = AutoModel.from_pretrained(
        ENCODER, dtype=torch.float32, use_safetensors=True, attn_implementation="eager", **options
    )
    processor = AutoImageProcessor.from_pretrained(ENCODER, backend=PROCESSOR_BACKEND, **options)
    config = json.loads(json.dumps(processor.to_dict(), default=str))
    spec = encoder_input(processor.to_dict())
    height, width = spec["resize"]["height"], spec["resize"]["width"]
    encoder = ImageEncoder(model).eval()
    generator = torch.Generator().manual_seed(0)
    traced = torch.randn(2, 3, height, width, generator=generator)
    check = torch.randn(3, 3, height, width, generator=generator)
    with torch.no_grad():
        torch.onnx.export(
            encoder,
            (traced,),
            str(ENCODER_FP32),
            opset_version=OPSET,
            input_names=["pixel_values"],
            output_names=["image_embeds"],
            dynamic_axes={"pixel_values": {0: "batch"}, "image_embeds": {0: "batch"}},
            dynamo=False,
        )
        expected = encoder(check).numpy()
    session = ort.InferenceSession(str(ENCODER_FP32), providers=["CPUExecutionProvider"])
    got = session.run(None, {"pixel_values": check.numpy()})[0]
    diff = float(np.abs(got - expected).max())
    if got.shape != expected.shape or diff > 1e-3:
        raise ValueError(f"the ONNX encoder is off PyTorch by {diff} (shape {got.shape})")
    shutil.copyfile(ENCODER_FP32, MODELS_OUT / FILES["image_encoder"])
    quantize_dynamic(ENCODER_FP32, ENCODER_INT8, weight_type=QuantType.QInt8)
    return {
        "spec": spec,
        "processor": config,
        "dim": int(got.shape[1]),
        "check": {
            "inputs": "3 seeded N(0, 1) tensors (a batch of 3; traced with 2)",
            "max_abs_diff": diff,
            "embed_max_abs": float(np.abs(expected).max()),
        },
    }


def load_npz(path: Path, dim: int) -> dict:
    """A Task 8 npz, refused unless it was made with the exported encoder at its width."""
    with np.load(path, allow_pickle=False) as z:
        arrays = dict(z)
    made_with = (str(arrays["encoder"]), str(arrays["encoder_revision"]))
    if made_with != (ENCODER, ENCODER_REVISION):
        raise ValueError(f"{path.name} was made with {made_with}, not the exported encoder")
    widths = {arrays[k].shape[-1] for k in ("coef", "body_embeds", "view_embeds") if k in arrays}
    if widths != {dim}:
        raise ValueError(f"{path.name} has width {widths}, the encoder {dim}")
    return arrays


# --- the manifest ----------------------------------------------------------------------------


def yolo_output(size: int, nms: dict, classes: str, extra: str) -> str:
    return (
        f"output0 [1, {nms['max_det']}, 6] float32, one row per detection: x1, y1, x2, y2 in the"
        f" {size} x {size} letterboxed input's pixels, score, class id ({classes}). NMS is inside"
        f" the model (Ultralytics nms=True: class-wise, IoU {nms['iou']}, score > {nms['conf']},"
        f" at most {nms['max_det']}); the rows after the last detection are all zero. Back to the"
        " image: subtract (left, top), divide by r, clip to the image (Ultralytics'"
        f" scale_boxes). {extra}"
    )


def export_call(imgsz: int, nms: dict, slimmed: bool) -> str:
    """How a YOLO11 file was exported, and whether onnxslim slimmed it as simplify=True asks."""
    thresholds = ", ".join(f"{k}={v}" for k, v in nms.items())
    slimming = "" if slimmed else " (onnxslim absent: not slimmed)"
    return (
        f"export(format='onnx', imgsz={imgsz}, opset={OPSET}, simplify=True{slimming}, nms=True,"
        f" {thresholds}, device='cpu') with ultralytics {metadata.version('ultralytics')}"
    )


def char_detector_source(
    weights: str, weights_sha256: str, base_sha256: str, export: str, report: str
) -> str:
    """The character detector's source: its weights, what they were trained from (the base
    weights, the real and the synthetic plates, each with its URL) and how they were exported."""
    return (
        "YOLO11n fine-tuned on plate characters by spl_ml.train.ocr_chars (plan 4b task 7):"
        f" {weights} (SHA-256 {weights_sha256}), from Ultralytics' yolo11n.pt"
        f" (COCO), {YOLO11N_URL} (SHA-256 {base_sha256}), on {winter2897.SOURCE}'s Vietnamese"
        f" plates ({winter2897.SOURCE_URL}) and synthetic plates rendered in"
        f" {synthetic_plates.FONT_NAME} ({synthetic_plates.FONT_URL}); {export}; evaluated in"
        f" {report}"
    )


def entries(date: datetime.date, ctx: dict) -> dict[str, ModelEntry]:
    stamp = f"{date:%Y%m%d}"
    vehicle_names = ctx["vehicle_names"]
    kept = ", ".join(f"{name} ({vehicle_names.index(name)})" for name in VEHICLE_CLASSES)
    plate_facts = ctx["facts"]["plate_detector"]
    plate_in, plate_out = plate_facts["inputs"][0], plate_facts["outputs"][0]
    plate_size = plate_in["shape"][2]
    if plate_out["shape"][-1] != 7 or plate_in["shape"][2] != plate_in["shape"][3]:
        raise ValueError(f"the plate detector's tensors are not the package's: {plate_facts}")
    plate_spec = ctx["plate_spec"]
    head, text = ctx["head"], ctx["text"]
    threshold = float(head["other_threshold"])

    plate_nms = ctx["plate_nms"]
    slimmed = ctx["slimmed"]

    def sha(role: str) -> str:
        return sha256_file(MODELS_OUT / FILES[role])

    embedding = "the image encoder's image_embeds row e, L2-normalised: e / ||e||"
    return {
        "vehicle_detector": ModelEntry(
            file=FILES["vehicle_detector"],
            version=f"vehicle_detector-{stamp}",
            sha256=sha("vehicle_detector"),
            source=(
                f"Ultralytics YOLO11s (COCO), {YOLO11S_URL} (SHA-256 {ctx['yolo11s_sha256']}),"
                f" {export_call(640, VEHICLE_NMS, slimmed)}"
            ),
            licence=LICENCES["vehicle_detector"],
            input=letterbox_input("images", 640),
            output=yolo_output(
                640, VEHICLE_NMS, "an index into `classes`, the 80 COCO names",
                f"The recognizer keeps {kept}.",
            ),
            classes=vehicle_names,
        ),
        "plate_detector": ModelEntry(
            file=FILES["plate_detector"],
            version=f"open-image-models-{metadata.version('open-image-models')}:{PLATE_MODEL}",
            sha256=sha("plate_detector"),
            source=(
                f"open-image-models {metadata.version('open-image-models')} ({PLATE_REPO}), model"
                f" {PLATE_MODEL}: {plate_spec.url}, the file the package downloads, copied"
                " unchanged"
            ),
            licence=LICENCES["plate_detector"],
            input={
                **letterbox_input(plate_in["name"], plate_size),
                "shape": plate_in["shape"],
                "made_with": (
                    "open_image_models.detection.core.yolo_v9.preprocess (letterbox, BGR to RGB,"
                    " / 255.0, float32), the same letterbox as Ultralytics'"
                ),
            },
            output=(
                f"{plate_out['name']} [N, 7] float32 (the file names its first axis"
                f" '{plate_out['shape'][0]}'; it is one row per detection over the whole batch),"
                " end to end: batch index, x1, y1, x2, y2 in the"
                f" {plate_size} x {plate_size} letterboxed input's pixels, class id (an index"
                " into `classes`), score. NMS is inside the model (its NonMaxSuppression"
                f" constants: IoU {plate_nms['iou_threshold']}, score threshold"
                f" {plate_nms['score_threshold']}, at most"
                f" {plate_nms['max_output_boxes_per_class']} boxes per class), so rows under the"
                " package's threshold come out too: open-image-models keeps the rows scoring at"
                " least"
                f" {plate_spec.default_conf_thresh} (its default_conf_thresh) and maps a box back"
                " with the unrounded half paddings: (x - dw) / r, (y - dh) / r, not clipped, then"
                " truncated to int."
            ),
            classes=list(plate_spec.class_labels),
        ),
        "char_detector": ModelEntry(
            file=FILES["char_detector"],
            version=f"char_detector-{stamp}",
            sha256=sha("char_detector"),
            source=char_detector_source(
                _relative(ctx["char_weights"]),
                sha256_file(ctx["char_weights"]),
                sha256_file(BASE_WEIGHTS),
                export_call(320, CHAR_NMS, slimmed),
                _relative(ctx["char_report"]),
            ),
            licence=LICENCES["char_detector"],
            input=letterbox_input("images", 320),
            output=yolo_output(
                320, CHAR_NMS, "an index into `classes`, CHAR_CLASSES' characters in order",
                "Each row becomes CharBox(classes[id], score, x1, y1, x2, y2) and the boxes go to"
                " spl_recognizer.plate_text.read_plate.",
            ),
            classes=list(CHAR_CLASSES),
        ),
        "image_encoder": ModelEntry(
            file=FILES["image_encoder"],
            version=f"image_encoder-{stamp}",
            sha256=sha("image_encoder"),
            source=(
                f"SigLIP 2 {ENCODER_URL} at revision {ENCODER_REVISION}: the vision tower"
                " (get_image_features, its pooled output), fp32, eager attention,"
                f" torch.onnx.export(opset_version={OPSET}, dynamo=False, dynamic batch) with"
                f" torch {metadata.version('torch')}"
            ),
            licence=LICENCES["image_encoder"],
            input=ctx["encoder"]["spec"],
            output=(
                f"image_embeds [N, {ctx['encoder']['dim']}] float32: SigLIP 2's pooled image"
                " features (get_image_features), not normalised; body_type_head and"
                " zero_shot_text take each row L2-normalised."
            ),
        ),
        "body_type_head": ModelEntry(
            file=FILES["body_type_head"],
            version=f"body_type_head-{stamp}",
            sha256=sha("body_type_head"),
            source=(
                f"{_relative(HEAD)} (SHA-256 {sha256_file(HEAD)}): a logistic regression on"
                " SigLIP 2 image embeddings by spl_ml.train.body_type (plan 4b task 8), trained"
                f" on VTID2 ({VTID2.url}) and Stanford Cars ({STANFORD.url}); evaluated in"
                f" {_latest_report('body-type')}"
            ),
            licence=LICENCES["body_type_head"],
            input={
                "embedding": embedding,
                "arrays": {
                    "coef": f"{list(head['coef'].shape)} float32",
                    "intercept": f"{list(head['intercept'].shape)} float32",
                    "classes": "the class names, in `classes` order",
                    "other_threshold": "float32 scalar",
                    "encoder": ENCODER,
                    "encoder_revision": ENCODER_REVISION,
                },
                "other_threshold": threshold,
            },
            output=(
                "p = softmax(coef @ e + intercept) over `classes`; the body type is"
                f" classes[argmax p], or `other` when max p < other_threshold ({threshold:.4f})."
            ),
            classes=[str(c) for c in head["classes"]],
        ),
        "zero_shot_text": ModelEntry(
            file=FILES["zero_shot_text"],
            version=f"zero_shot_text-{stamp}",
            sha256=sha("zero_shot_text"),
            source=(
                f"{_relative(TEXT)} (SHA-256 {sha256_file(TEXT)}): SigLIP 2 text-tower embeddings"
                f" ({ENCODER_URL} at {ENCODER_REVISION}) of the body-type and view prompts,"
                " lowercased and padded as SigLIP 2 was trained, by spl_ml.train.body_type (plan"
                " 4b task 8)"
            ),
            licence=LICENCES["zero_shot_text"],
            input={
                "embedding": embedding,
                "arrays": {
                    "body_labels": [str(x) for x in text["body_labels"]],
                    "body_prompts": [str(x) for x in text["body_prompts"]],
                    "body_embeds": f"{list(text['body_embeds'].shape)} float32, L2-normalised",
                    "view_labels": [str(x) for x in text["view_labels"]],
                    "view_prompts": [str(x) for x in text["view_prompts"]],
                    "view_embeds": f"{list(text['view_embeds'].shape)} float32, L2-normalised",
                    "logit_scale": float(text["logit_scale"]),
                    "logit_bias": float(text["logit_bias"]),
                    "text_lowercase": bool(text["text_lowercase"]),
                    "text_padding": str(text["text_padding"]),
                },
            },
            output=(
                "logits = exp(logit_scale) * e @ body_embeds.T + logit_bias, one per"
                " body_labels entry (`classes`), and the same with view_embeds per view_labels;"
                " the zero-shot answer is the argmax."
            ),
            classes=[str(x) for x in text["body_labels"]],
        ),
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--char-weights",
        type=Path,
        help="the character detector's best.pt (default: the newest plate-ocr report's)",
    )
    args = parser.parse_args(argv)
    try:
        char_weights, char_report = evaluated_char_weights(args.char_weights)
    except ValueError as refusal:
        raise SystemExit(f"export refused: {refusal}") from None
    os.environ["YOLO_AUTOINSTALL"] = "false"  # Ultralytics installs no package here
    use_d_drive_caches()
    date = datetime.date.today()
    check_nms_supported()
    WORK.mkdir(parents=True, exist_ok=True)
    MODELS_OUT.mkdir(parents=True, exist_ok=True)

    from ultralytics.utils.downloads import safe_download

    if not YOLO11S.is_file():
        YOLO11S.parent.mkdir(parents=True, exist_ok=True)
        safe_download(url=YOLO11S_URL, file=YOLO11S, min_bytes=1e5)
    vehicle_names, vehicle_scrubbed = export_yolo(YOLO11S, "vehicle_detector", 640, VEHICLE_NMS)
    char_names, char_scrubbed = export_yolo(char_weights, "char_detector", 320, CHAR_NMS)
    if "".join(char_names) != CHAR_CLASSES:
        raise ValueError(f"the character detector's classes are {char_names}, not CHAR_CLASSES")
    plate_path, plate_spec = fetch_plate_detector()
    encoder = export_encoder()
    head = load_npz(HEAD, encoder["dim"])
    text = load_npz(TEXT, encoder["dim"])
    if [str(c) for c in head["classes"]] != [str(c) for c in text["body_labels"]]:
        raise ValueError("the head's classes and the zero-shot body labels differ")
    shutil.copyfile(HEAD, MODELS_OUT / FILES["body_type_head"])
    shutil.copyfile(TEXT, MODELS_OUT / FILES["zero_shot_text"])

    onnx_files = {role: MODELS_OUT / f for role, f in FILES.items() if f.endswith(".onnx")}
    facts = {role: onnx_facts(path) for role, path in onnx_files.items()}
    for role in ("vehicle_detector", "char_detector"):
        nms = VEHICLE_NMS if role == "vehicle_detector" else CHAR_NMS
        if facts[role]["outputs"][0]["shape"] != [1, nms["max_det"], 6]:
            raise ValueError(f"{role}'s output is {facts[role]['outputs']}, not NMS rows")
    paths_left = {role: found for role, p in onnx_files.items() if (found := drive_letter_paths(p))}
    if paths_left:
        raise SystemExit(f"drive-letter paths in the files' metadata: {paths_left}")
    slimmed = importlib.util.find_spec("onnxslim") is not None
    plate_nms = nms_constants(onnx_files["plate_detector"])
    ctx = {
        "vehicle_names": vehicle_names,
        "facts": facts,
        "plate_spec": plate_spec,
        "plate_nms": plate_nms,
        "slimmed": slimmed,
        "head": head,
        "text": text,
        "encoder": encoder,
        "yolo11s_sha256": sha256_file(YOLO11S),
        "char_weights": char_weights,
        "char_report": char_report,
    }
    manifest = write_manifest(entries(date, ctx), MANIFEST)
    problems = verify(manifest, MODELS_OUT)
    if problems:
        raise SystemExit("the manifest does not verify: " + "; ".join(problems))

    record = {
        "date": date.isoformat(),
        "versions": {
            name: metadata.version(name)
            for name in (
                "ultralytics", "torch", "onnx", "onnxruntime", "transformers",
                "open-image-models",
            )
        },  # fmt: skip
        "onnxslim_installed": slimmed,
        "yolo_autoinstall": os.environ["YOLO_AUTOINSTALL"],
        "nms": {
            "supported": True,
            "vehicle_detector": VEHICLE_NMS,
            "char_detector": CHAR_NMS,
            "plate_detector_graph": plate_nms,
        },
        "metadata_made_relative": {
            "vehicle_detector": vehicle_scrubbed,
            "char_detector": char_scrubbed,
        },
        "files": {
            role: {
                "file": FILES[role],
                "bytes": (MODELS_OUT / FILES[role]).stat().st_size,
                **facts.get(role, {}),
            }
            for role in ROLES
        },
        "int8": {"file": _relative(ENCODER_INT8), **onnx_facts(ENCODER_INT8)},
        "encoder_check": encoder["check"],
        "encoder_processor": encoder["processor"],
        "sources": {
            "yolo11s": {"url": YOLO11S_URL, "sha256": sha256_file(YOLO11S)},
            "plate_detector": {"url": plate_spec.url, "cached": _relative(plate_path)},
            "char_detector": {
                "weights": _relative(char_weights),
                "sha256": sha256_file(char_weights),
                "evaluated_in": _relative(char_report),
                "base": {"url": YOLO11N_URL, "sha256": sha256_file(BASE_WEIGHTS)},
                "data": [winter2897.SOURCE_URL, synthetic_plates.FONT_URL],
            },
            "body_type_head": {"npz": _relative(HEAD)},
            "zero_shot_text": {"npz": _relative(TEXT)},
        },
    }
    FACTS.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    for role, model in manifest.models.items():
        size = (MODELS_OUT / model.file).stat().st_size / 1e6
        print(f"{role}: {model.file} ({size:.1f} MB, {model.sha256[:16]}...)")
    print(f"manifest: {_relative(MANIFEST)} ({len(manifest.models)} entries, verified)")
    print(f"int8 encoder: {_relative(ENCODER_INT8)}; facts: {_relative(FACTS)}")


if __name__ == "__main__":
    main()
