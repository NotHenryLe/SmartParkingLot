"""Name a vehicle's colour from an image region (doc 03 section 5).

White balance runs on the whole image, the region of interest is cut from a
fixed band of the detector's box, the plate is masked out, and the largest
k-means cluster in CIELAB is named from its HSV. Boxes are (x1, y1, x2, y2)
pixel corners everywhere.
"""

import colorsys
from dataclasses import dataclass
from typing import Literal

import cv2
import numpy as np
from sp_schemas.enums import ColorName, VehicleClass

#: plan 4c swaps in the VehicleView enum with the same values.
View = Literal["front", "rear", "side", "unknown"]

#: Vertical band of the box (top, bottom fractions) per view. From the front and the rear it starts
#: below the windscreen or rear window: glass shows the sky, and many cars then read as blue.
_BANDS: dict[str, tuple[float, float]] = {
    "front": (0.45, 0.70),
    "rear": (0.45, 0.70),
    "side": (0.25, 0.55),
    "unknown": (0.25, 0.55),
}
_MOTORBIKE_BAND = (0.55, 0.85)
#: The ROI is the central part of the box horizontally.
_H_BAND = (0.2, 0.8)
#: Pixels outside these L* bounds (specular glare, deep shadow) are dropped.
_L_MAX = 95.0
_L_MIN = 10.0
#: On a vehicle, pixels beyond a bound are glare or shadow only while they are a smaller part of the
#: region than this. A larger part is the paint: white in the sun, or black.
_EXTREME_SHARE = 0.15
#: Below this many usable pixels the L* filter is skipped.
_MIN_PIXELS = 50
#: k-means works on at most this many pixels (a strided sample).
_MAX_SAMPLES = 20000


@dataclass(frozen=True)
class ColourRead:
    name: ColorName
    hex: str
    conf: float


_OTHER = ColourRead(ColorName.OTHER, "#808080", 0.0)


def colour_roi(
    box: tuple[float, float, float, float], view: View, vehicle_class: VehicleClass
) -> tuple[int, int, int, int]:
    x1, y1, x2, y2 = box
    w, h = x2 - x1, y2 - y1
    top, bottom = _MOTORBIKE_BAND if vehicle_class == VehicleClass.MOTORBIKE else _BANDS[view]
    return (
        round(x1 + _H_BAND[0] * w),
        round(y1 + top * h),
        round(x1 + _H_BAND[1] * w),
        round(y1 + bottom * h),
    )


def white_balance(bgr: np.ndarray, p: int = 6) -> np.ndarray:
    """Shades of Gray: scale each channel so its Minkowski p-norm matches the mean."""
    if bgr.size == 0:
        return bgr.copy()
    levels = np.arange(256, dtype=np.float64)
    n = bgr.shape[0] * bgr.shape[1]
    norms = np.zeros(3)
    for c in range(3):
        hist = np.bincount(bgr[:, :, c].reshape(-1), minlength=256)
        norms[c] = (float(hist @ levels**p) / n) ** (1.0 / p)
    if not np.all(norms > 0):
        return bgr.copy()
    gains = norms.mean() / norms
    out = np.empty_like(bgr)
    for c in range(3):
        lut = np.clip(levels * gains[c], 0, 255).round().astype(np.uint8)
        out[:, :, c] = cv2.LUT(np.ascontiguousarray(bgr[:, :, c]), lut)
    return out


def name_colour(h_deg: float, s: float, v: float) -> ColorName:
    if v < 0.22:
        return ColorName.BLACK
    if s < 0.18:
        if v > 0.80:
            return ColorName.WHITE
        return ColorName.SILVER if v > 0.55 else ColorName.GREY
    if h_deg < 15 or h_deg >= 345:
        return ColorName.RED
    if h_deg < 45:
        return ColorName.BROWN_BEIGE if (v < 0.55 or s < 0.35) else ColorName.ORANGE
    if h_deg < 70:
        return ColorName.YELLOW
    if h_deg < 165:
        return ColorName.GREEN
    if h_deg < 260:
        return ColorName.BLUE
    return ColorName.RED


def dominant_colour(
    bgr: np.ndarray, mask: np.ndarray | None = None, k: int = 3, extreme_share: float = 1.0
) -> tuple[tuple[int, int, int], float] | None:
    """The BGR centre of the largest cluster and its share of the usable pixels.

    The pixels above ``_L_MAX``, and those below ``_L_MIN``, are left out unless they are more than
    ``extreme_share`` of the region.
    """
    pixels = bgr.reshape(-1, 3)
    if mask is not None:
        pixels = pixels[mask.reshape(-1).astype(bool)]
    if len(pixels) == 0:
        return None
    lab = cv2.cvtColor(pixels.reshape(-1, 1, 3), cv2.COLOR_BGR2LAB).reshape(-1, 3)
    l_star = lab[:, 0].astype(np.float32) * 100.0 / 255.0
    keep = np.ones(len(pixels), bool)
    for extreme in (l_star > _L_MAX, l_star < _L_MIN):
        if extreme.mean() <= extreme_share:
            keep &= ~extreme
    if keep.sum() >= _MIN_PIXELS:
        pixels, lab = pixels[keep], lab[keep]
    if len(pixels) > _MAX_SAMPLES:
        step = -(-len(pixels) // _MAX_SAMPLES)
        pixels, lab = pixels[::step], lab[::step]

    k = max(1, min(k, len(pixels)))
    cv2.setRNGSeed(0)
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0)
    _, labels, _ = cv2.kmeans(
        np.ascontiguousarray(lab, dtype=np.float32), k, None, criteria, 3, cv2.KMEANS_PP_CENTERS
    )
    # cv2.kmeans pads the labels when fewer samples than clusters are given
    labels = labels.reshape(-1)[: len(pixels)]
    counts = np.bincount(labels, minlength=k)
    best = int(np.argmax(counts))
    centre = pixels[labels == best].mean(axis=0)
    b, g, r = (int(round(c)) for c in centre)
    return (b, g, r), float(counts[best]) / len(pixels)


def _to_bgr(image: np.ndarray) -> np.ndarray:
    if image.ndim == 2:
        return cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
    if image.shape[2] == 4:
        return cv2.cvtColor(image, cv2.COLOR_BGRA2BGR)
    if image.shape[2] == 1:
        return cv2.cvtColor(image[:, :, 0], cv2.COLOR_GRAY2BGR)
    return image


def read_colour(
    image: np.ndarray,
    box: tuple[float, float, float, float],
    view: View,
    vehicle_class: VehicleClass,
    plate_box: tuple[float, float, float, float] | None = None,
) -> ColourRead:
    bgr = _to_bgr(image)
    ih, iw = bgr.shape[:2]
    rx1, ry1, rx2, ry2 = colour_roi(box, view, vehicle_class)
    rx1, rx2 = max(0, rx1), min(iw, rx2)
    ry1, ry2 = max(0, ry1), min(ih, ry2)
    if rx2 <= rx1 or ry2 <= ry1:
        return _OTHER

    roi = white_balance(bgr)[ry1:ry2, rx1:rx2]
    mask = np.ones(roi.shape[:2], np.uint8)
    if plate_box is not None:
        # Rounded as colour_roi rounds the vehicle box: the detectors give float32 boxes.
        px1, py1, px2, py2 = (round(float(v)) for v in plate_box)
        mask[
            max(0, py1 - ry1) : max(0, py2 - ry1),
            max(0, px1 - rx1) : max(0, px2 - rx1),
        ] = 0

    found = dominant_colour(roi, mask, extreme_share=_EXTREME_SHARE)
    if found is None:
        return _OTHER
    (b, g, r), share = found
    h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
    return ColourRead(name_colour(h * 360.0, s, v), f"#{r:02X}{g:02X}{b:02X}", share)
