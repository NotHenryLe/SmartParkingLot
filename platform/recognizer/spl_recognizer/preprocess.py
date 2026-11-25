"""The models' input recipes and output decoding, from the manifest's recorded `input` alone.

NumPy, OpenCV and Pillow only, no Ultralytics, open-image-models or transformers, so the recognizer
service runs these as they are. The ml workspace's tests pin each recipe to the library the model
was made with (ml/tests/test_export.py), and its parity tests run the exported files through them,
so they prove the recipe as well as the export.
"""

from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image

#: The resampling filters a recorded recipe may name.
_PIL_RESAMPLE = {"BILINEAR": Image.Resampling.BILINEAR}
_CV2_INTERPOLATION = {"cv2.INTER_LINEAR": cv2.INTER_LINEAR}


@dataclass(frozen=True)
class Letterboxed:
    """A frame letterboxed for a detector: the input tensor and how to map a box back."""

    tensor: np.ndarray  # [1, 3, height, width] float32
    ratio: float  # the frame's scale factor
    left: int  # pixels of padding to the left, and above
    top: int
    dw: float  # half of the horizontal padding, and of the vertical, unrounded
    dh: float


def letterbox(bgr: np.ndarray, spec: dict) -> Letterboxed:
    """A BGR uint8 frame as `spec` (a detector's recorded `input`) says: scaled to fit (up or
    down), centred on a padded square, RGB, CHW, divided by `divide_by`, with a batch axis."""
    box = spec["letterbox"]
    height, width = box["height"], box["width"]
    h, w = bgr.shape[:2]
    r = min(height / h, width / w)
    if not box["scaleup"]:
        r = min(r, 1.0)
    new_w, new_h = max(round(w * r), 1), max(round(h * r), 1)
    image = bgr
    if (new_w, new_h) != (w, h):
        interpolation = _CV2_INTERPOLATION[box["interpolation"]]
        image = cv2.resize(bgr, (new_w, new_h), interpolation=interpolation)
    dw, dh = (width - new_w) / 2, (height - new_h) / 2
    top, bottom = round(dh - 0.1), round(dh + 0.1)
    left, right = round(dw - 0.1), round(dw + 0.1)
    pad = (box["pad_value"],) * 3
    image = cv2.copyMakeBorder(image, top, bottom, left, right, cv2.BORDER_CONSTANT, value=pad)
    chw = np.ascontiguousarray(image[..., ::-1].transpose(2, 0, 1))  # BGR to RGB, HWC to CHW
    tensor = chw[None].astype(np.float32) / spec["divide_by"]
    return Letterboxed(tensor, r, left, top, dw, dh)


def nms_detections(output: np.ndarray, box: Letterboxed, frame_shape: tuple) -> np.ndarray:
    """An Ultralytics nms=True output ([1, max_det, 6]: x1, y1, x2, y2, score, class) as
    [K, 6] in the frame's pixels: the all-zero padding rows dropped, each box moved by the
    padding, divided by the ratio and clipped to the frame (Ultralytics' ops.scale_boxes)."""
    rows = output[0]
    rows = rows[rows[:, 4] > 0].astype(np.float32)
    h, w = frame_shape[:2]
    rows[:, [0, 2]] = ((rows[:, [0, 2]] - box.left) / box.ratio).clip(0, w)
    rows[:, [1, 3]] = ((rows[:, [1, 3]] - box.top) / box.ratio).clip(0, h)
    return rows


def plate_detections(output: np.ndarray, box: Letterboxed, score_min: float) -> np.ndarray:
    """The plate detector's end-to-end output ([N, 7]: batch index, x1, y1, x2, y2, class,
    score) as [K, 6] (x1, y1, x2, y2, score, class) in the frame's pixels, as open-image-models
    reads it: rows scoring under `score_min` dropped, each box moved by the unrounded half padding
    and divided by the ratio (not clipped)."""
    rows = output[output[:, 6] >= score_min]
    found = np.empty((len(rows), 6), np.float32)
    found[:, [0, 2]] = (rows[:, [1, 3]] - box.dw) / box.ratio
    found[:, [1, 3]] = (rows[:, [2, 4]] - box.dh) / box.ratio
    found[:, 4] = rows[:, 6]
    found[:, 5] = rows[:, 5]
    return found


def encoder_pixels(image: Image.Image, spec: dict) -> np.ndarray:
    """An upright RGB image as the image encoder's recorded `input` says, [3, height, width]
    float32: Pillow resize to the fixed size (aspect not kept), times `rescale_factor` in float64
    then float32, minus `mean` over `std` per channel. A BGR frame crop becomes such an image with
    Image.fromarray(crop[..., ::-1])."""
    resize = spec["resize"]
    size = (resize["width"], resize["height"])
    resized = image.resize(size, resample=_PIL_RESAMPLE[resize["resample"]])
    x = (np.asarray(resized, dtype=np.uint8).astype(np.float64) * spec["rescale_factor"]).astype(
        np.float32
    )
    mean = np.array(spec["mean"], dtype=np.float32)
    std = np.array(spec["std"], dtype=np.float32)
    return np.ascontiguousarray(((x - mean) / std).transpose(2, 0, 1))
