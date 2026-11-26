"""The six models of plan 4b run on one photo: vehicles, plates, characters, type, view, colour.

``analyze`` follows spec section 5.3. It measures and does not judge: every threshold that sets a
level or a status belongs to the backend. Two decisions are part of the models themselves and stay
here: the body-type head's own ``other_threshold`` and the truck rule.
"""

import base64
import io
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import cv2
import numpy as np
from PIL import Image, ImageOps
from pydantic import ValidationError
from sp_schemas.enums import VehicleClass, VehicleType, VehicleView
from sp_schemas.recognition import (
    AnalyzeResult,
    BodyTypeScore,
    Box,
    CharBoxOut,
    PlateAnalysis,
    VehicleAnalysis,
)

from spl_recognizer.colour import read_colour
from spl_recognizer.heads import head_probabilities
from spl_recognizer.manifest import Manifest, load_manifest, verify
from spl_recognizer.plate_text import CharBox, PlateRead, dedupe, group_rows, read_plate
from spl_recognizer.preprocess import encoder_pixels, letterbox, nms_detections, plate_detections
from spl_recognizer.quality import (
    area_fraction,
    plate_bg_class,
    plate_brightness,
    plate_sharpness,
    plate_tilt_deg,
    vehicle_truncated,
)

if TYPE_CHECKING:
    import onnxruntime as ort

REQUIRED_ROLES = (
    "vehicle_detector",
    "plate_detector",
    "char_detector",
    "image_encoder",
    "body_type_head",
    "zero_shot_text",
)
_ONNX_ROLES = ("vehicle_detector", "plate_detector", "char_detector", "image_encoder")

WORKING_LONG_SIDE = 1920
MAX_VEHICLES = 5
PLATE_SCORE_MIN = 0.25
PLATE_GROW = 0.10
MERGE_IOU = 0.7
TRUCK_KEEP_P = 0.85
VIEW_MIN_P = 0.5
#: Fewer pixels than this on a side is no crop to read.
_MIN_CROP_PX = 4

KEPT_LABELS = {
    "car": VehicleClass.CAR,
    "bus": VehicleClass.CAR,
    "truck": VehicleClass.CAR,
    "motorcycle": VehicleClass.MOTORBIKE,
}


class ModelsError(RuntimeError):
    """The model files are not usable; the message lists every problem."""


class ImageError(ValueError):
    """The bytes are not an image Pillow can decode."""


@dataclass
class Models:
    manifest: Manifest
    sessions: "dict[str, ort.InferenceSession]"
    head: dict[str, Any]
    text: dict[str, Any]
    versions: dict[str, str]

    @classmethod
    def load(cls, models_dir: Path) -> "Models":
        models_dir = Path(models_dir)
        manifest_path = models_dir / "manifest.json"
        if not manifest_path.is_file():
            raise ModelsError(f"manifest.json is missing from {models_dir}")
        try:
            manifest = load_manifest(manifest_path)
        except (ValidationError, ValueError) as error:
            raise ModelsError(f"manifest.json is not valid: {error}") from error
        problems = [
            f"{role}: absent from manifest.json"
            for role in REQUIRED_ROLES
            if role not in manifest.models
        ]
        problems += verify(manifest, models_dir)
        if problems:
            raise ModelsError("Model files do not match manifest.json:\n  " + "\n  ".join(problems))

        import onnxruntime as ort  # lazy: the pure parts of this module need no onnxruntime

        entries = manifest.models
        cpu = ["CPUExecutionProvider"]
        sessions = {
            role: ort.InferenceSession(str(models_dir / entries[role].file), providers=cpu)
            for role in _ONNX_ROLES
        }
        return cls(
            manifest=manifest,
            sessions=sessions,
            head=dict(np.load(models_dir / entries["body_type_head"].file)),
            text=dict(np.load(models_dir / entries["zero_shot_text"].file)),
            versions={role: entries[role].version for role in REQUIRED_ROLES},
        )


@dataclass(frozen=True)
class Detection:
    box: Box
    score: float
    label: str


@dataclass(frozen=True)
class VehicleBox:
    box: Box
    score: float
    label: str
    also_truck: bool


def _iou(a: Box, b: Box) -> float:
    width = min(a[2], b[2]) - max(a[0], b[0])
    height = min(a[3], b[3]) - max(a[1], b[1])
    if width <= 0 or height <= 0:
        return 0.0
    inter = width * height
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def merge_vehicles(dets: list[Detection]) -> list[VehicleBox]:
    """One box per vehicle across car, bus, truck and motorcycle, the five largest first."""
    kept: list[list] = []  # [Detection, also_truck]
    for det in sorted((d for d in dets if d.label in KEPT_LABELS), key=lambda d: -d.score):
        for entry in kept:
            if _iou(det.box, entry[0].box) > MERGE_IOU:
                entry[1] = entry[1] or det.label == "truck"
                break
        else:
            kept.append([det, det.label == "truck"])

    def weight(entry: list) -> float:
        x1, y1, x2, y2 = entry[0].box
        return (x2 - x1) * (y2 - y1) * entry[0].score

    kept.sort(key=weight, reverse=True)
    return [VehicleBox(d.box, d.score, d.label, truck) for d, truck in kept[:MAX_VEHICLES]]


def owner_of(plate_box: Box, vehicles: list[VehicleBox], grow: float = PLATE_GROW) -> int | None:
    """The first vehicle whose box, grown by ``grow`` (half on each side), holds the whole plate."""
    for i, vehicle in enumerate(vehicles):
        x1, y1, x2, y2 = vehicle.box
        dx, dy = (x2 - x1) * grow / 2, (y2 - y1) * grow / 2
        if (
            plate_box[0] >= x1 - dx
            and plate_box[1] >= y1 - dy
            and plate_box[2] <= x2 + dx
            and plate_box[3] <= y2 + dy
        ):
            return i
    return None


def body_type(
    probs: np.ndarray,
    classes: list[str],
    other_threshold: float,
    label: str,
    det_score: float,
) -> tuple[VehicleType, float, list[BodyTypeScore]]:
    order = np.argsort(probs)[::-1]
    top3 = [
        BodyTypeScore(vehicle_type=VehicleType(classes[i]), p=float(probs[i])) for i in order[:3]
    ]
    top, p = top3[0].vehicle_type, top3[0].p
    if label == "truck":
        # COCO's truck often fires on pickups and vans: the head overrules it only when sure.
        if top in (VehicleType.PICKUP, VehicleType.VAN_MINIBUS) and p >= TRUCK_KEEP_P:
            return top, p, top3
        return VehicleType.TRUCK, det_score, top3
    if p < other_threshold:
        return VehicleType.OTHER, p, top3
    return top, p, top3


def view_of(logits: np.ndarray, labels: list[str]) -> tuple[VehicleView, float]:
    z = np.exp(logits - logits.max())
    p = z / z.sum()
    best = int(p.argmax())
    if p[best] < VIEW_MIN_P:
        return VehicleView.UNKNOWN, float(p[best])
    return VehicleView(str(labels[best])), float(p[best])


def _detect(models: Models, role: str, bgr: np.ndarray) -> tuple[np.ndarray, Any]:
    entry = models.manifest.models[role]
    boxed = letterbox(bgr, entry.input)
    output = models.sessions[role].run(None, {entry.input["name"]: boxed.tensor})[0]
    return output, boxed


def read_crop(
    models: Models, crop_bgr: np.ndarray
) -> tuple[PlateRead | None, list[CharBox], list[list[CharBox]]]:
    """The characters of a plate crop, deduplicated, their rows, and the plate they spell."""
    output, boxed = _detect(models, "char_detector", crop_bgr)
    names = models.manifest.models["char_detector"].classes
    found = [
        CharBox(names[int(c)], float(s), float(x1), float(y1), float(x2), float(y2))
        for x1, y1, x2, y2, s, c in nms_detections(output, boxed, crop_bgr.shape)
    ]
    chars = dedupe(found)
    return read_plate(chars), chars, group_rows(chars)


def _decode(data: bytes) -> np.ndarray:
    """The upright image as BGR uint8."""
    try:
        with Image.open(io.BytesIO(data)) as opened:
            rgb = ImageOps.exif_transpose(opened).convert("RGB")
    except Exception as error:  # Pillow raises several types for a bad file or a decompression bomb
        raise ImageError(f"Not an image: {error}") from error
    return np.ascontiguousarray(np.asarray(rgb)[..., ::-1])


def _scaled(box: Box, factor: float) -> Box:
    return (box[0] * factor, box[1] * factor, box[2] * factor, box[3] * factor)


def _pixel_box(box: Box, width: int, height: int) -> tuple[int, int, int, int]:
    return (
        max(0, int(box[0])),
        max(0, int(box[1])),
        min(width, int(round(box[2]))),
        min(height, int(round(box[3]))),
    )


def _analyze_plate(models: Models, full: np.ndarray, box: Box, score: float) -> PlateAnalysis:
    x1, y1, x2, y2 = _pixel_box(box, full.shape[1], full.shape[0])
    crop = full[y1:y2, x1:x2]
    read, _, rows = read_crop(models, crop)
    mean_v, clipped = plate_brightness(crop)
    return PlateAnalysis(
        box=(float(x1), float(y1), float(x2), float(y2)),
        det_conf=score,
        raw=read.raw if read else None,
        norm=read.norm if read else None,
        display=read.display if read else None,
        line_type=read.line_type if read else None,
        conf=read.conf if read else 0.0,
        valid=read.valid if read else False,
        chars=[
            CharBoxOut(char=c.char, conf=c.conf, box=(c.x1, c.y1, c.x2, c.y2))
            for row in rows
            for c in row
        ],
        bg_class=plate_bg_class(crop),
        width_px=float(x2 - x1),
        sharpness=plate_sharpness(crop),
        mean_v=mean_v,
        clipped_frac=clipped,
        tilt_deg=plate_tilt_deg(rows),
    )


def _embed(models: Models, full: np.ndarray, box: Box) -> np.ndarray:
    x1, y1, x2, y2 = _pixel_box(box, full.shape[1], full.shape[0])
    crop = full[y1:y2, x1:x2]
    entry = models.manifest.models["image_encoder"]
    pixels = encoder_pixels(Image.fromarray(crop[..., ::-1].copy()), entry.input)
    raw = models.sessions["image_encoder"].run(None, {entry.input["name"]: pixels[None]})[0][0]
    return (raw / max(float(np.linalg.norm(raw)), 1e-12)).astype(np.float32)


def _ms(start: float, end: float) -> float:
    return round((end - start) * 1000.0, 1)


def analyze(models: Models, data: bytes) -> AnalyzeResult:
    t0 = time.perf_counter()
    full = _decode(data)
    height, width = full.shape[:2]
    scale = min(1.0, WORKING_LONG_SIDE / max(width, height))
    if scale < 1.0:
        work = cv2.resize(
            full, (round(width * scale), round(height * scale)), interpolation=cv2.INTER_AREA
        )
    else:
        work = full
    t1 = time.perf_counter()

    # Vehicles, on the working copy; boxes back at full resolution.
    output, boxed = _detect(models, "vehicle_detector", work)
    names = models.manifest.models["vehicle_detector"].classes
    detections = []
    for x1, y1, x2, y2, score, c in nms_detections(output, boxed, work.shape):
        box = _scaled((float(x1), float(y1), float(x2), float(y2)), 1.0 / scale)
        box = (box[0], box[1], min(box[2], float(width)), min(box[3], float(height)))
        detections.append(Detection(box, float(score), names[int(c)]))
    vehicles = [
        v
        for v in merge_vehicles(detections)
        if v.box[2] - v.box[0] >= _MIN_CROP_PX and v.box[3] - v.box[1] >= _MIN_CROP_PX
    ]
    t2 = time.perf_counter()

    # Plates, on the working copy.
    output, boxed = _detect(models, "plate_detector", work)
    plates: list[tuple[Box, float]] = []
    for x1, y1, x2, y2, score, _ in plate_detections(output, boxed, PLATE_SCORE_MIN):
        box = _scaled((float(x1), float(y1), float(x2), float(y2)), 1.0 / scale)
        px1, py1, px2, py2 = _pixel_box(box, width, height)
        if px2 - px1 >= _MIN_CROP_PX and py2 - py1 >= _MIN_CROP_PX:
            plates.append(((float(px1), float(py1), float(px2), float(py2)), float(score)))
    plates.sort(key=lambda p: -p[1])
    t3 = time.perf_counter()

    # OCR and the plate measurements, on full-resolution crops.
    owned: list[list[PlateAnalysis]] = [[] for _ in vehicles]
    standalone: list[PlateAnalysis] = []
    for box, score in plates:
        analysis = _analyze_plate(models, full, box, score)
        owner = owner_of(box, vehicles)
        (standalone if owner is None else owned[owner]).append(analysis)
    t4 = time.perf_counter()

    # The encoder, on full-resolution vehicle crops.
    embeddings = [_embed(models, full, v.box) for v in vehicles]
    text = models.text
    view_labels = [str(label) for label in text["view_labels"]]
    views = [
        view_of(np.exp(text["logit_scale"]) * e @ text["view_embeds"].T + text["logit_bias"],
                view_labels)
        for e in embeddings
    ]
    t5 = time.perf_counter()

    # Colour and the rest, on the working copy.
    results = []
    classes = [str(c) for c in models.head["classes"]]
    other_threshold = float(models.head["other_threshold"])
    for v, e, (view, view_conf), vehicle_plates in zip(
        vehicles, embeddings, views, owned, strict=True
    ):
        vehicle_class = KEPT_LABELS[v.label]
        plate_box = _scaled(vehicle_plates[0].box, scale) if vehicle_plates else None
        colour = read_colour(work, _scaled(v.box, scale), view.value, vehicle_class, plate_box)
        kind: VehicleType | None = None
        kind_conf: float | None = None
        top3: list[BodyTypeScore] = []
        if vehicle_class == VehicleClass.CAR:
            probs = head_probabilities(models.head, e[None])[0]
            kind, kind_conf, top3 = body_type(probs, classes, other_threshold, v.label, v.score)
        results.append(
            VehicleAnalysis(
                box=v.box,
                det_conf=v.score,
                vehicle_class=vehicle_class,
                detector_label=v.label,
                also_truck=v.also_truck,
                vehicle_type=kind,
                type_conf=kind_conf,
                type_top3=top3,
                color=colour.name,
                color_hex=colour.hex,
                color_conf=colour.conf,
                view=view,
                view_conf=view_conf,
                truncated=vehicle_truncated(v.box, width, height),
                area_frac=area_fraction(v.box, width, height),
                plates=vehicle_plates,
                embedding_b64=base64.b64encode(e.astype("<f4").tobytes()).decode("ascii"),
            )
        )
    t6 = time.perf_counter()

    return AnalyzeResult(
        image_width=width,
        image_height=height,
        working_scale=scale,
        vehicles=results,
        standalone_plates=standalone,
        models=dict(models.versions),
        timings_ms={
            "decode": _ms(t0, t1),
            "vehicles": _ms(t1, t2),
            "plates": _ms(t2, t3),
            "ocr": _ms(t3, t4),
            "encoder": _ms(t4, t5),
            "colour": _ms(t5, t6),
            "total": _ms(t0, t6),
        },
    )
