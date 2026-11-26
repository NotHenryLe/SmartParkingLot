"""Quality measurements of a plate crop and a vehicle box (plan 4c).

These only measure. The backend turns the numbers into levels and statuses
from its own settings. Boxes are (x1, y1, x2, y2) pixel corners.
"""

import math

import cv2
import numpy as np
from sp_schemas.enums import PlateBgClass
from sp_schemas.recognition import Box

from spl_recognizer.colour import dominant_colour
from spl_recognizer.plate_text import CharBox

#: Plates are scaled to this height before the Laplacian, so sharpness is comparable across sizes.
SHARPNESS_HEIGHT = 48
#: HSV V at or above this counts as a clipped (glared) pixel.
CLIPPED_V = 250
#: A row needs this many characters before a line is fitted through it.
_MIN_TILT_CHARS = 3

#: Background naming: below this saturation the plate is white or unnamed.
_GREY_S = 0.25
_WHITE_MIN_V = 0.55
#: dominant_colour drops L* > 95, so a blown-out background would lose to the text's edges.
NEAR_WHITE_S = 0.25
NEAR_WHITE_V = 0.85
NEAR_WHITE_SHARE = 0.40


def plate_sharpness(crop_bgr: np.ndarray) -> float:
    """Variance of the Laplacian of the grey crop resized to SHARPNESS_HEIGHT rows."""
    grey = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2GRAY)
    h, w = grey.shape
    new_w = max(1, round(w * SHARPNESS_HEIGHT / h))
    small = cv2.resize(grey, (new_w, SHARPNESS_HEIGHT), interpolation=cv2.INTER_AREA)
    return float(cv2.Laplacian(small, cv2.CV_64F).var())


def plate_brightness(crop_bgr: np.ndarray) -> tuple[float, float]:
    """(mean HSV V / 255, fraction of pixels with V >= CLIPPED_V)."""
    v = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2HSV)[:, :, 2]
    return float(v.mean()) / 255.0, float((v >= CLIPPED_V).mean())


def plate_tilt_deg(rows: list[list[CharBox]]) -> float | None:
    """Mean angle of the character rows, positive when a row descends to the right."""
    total, weight = 0.0, 0
    for row in rows:
        if len(row) < _MIN_TILT_CHARS:
            continue
        xs = np.array([c.cx for c in row])
        ys = np.array([c.cy for c in row])
        dx = xs - xs.mean()
        cov, var = float((dx * (ys - ys.mean())).sum()), float((dx * dx).sum())
        angle = math.degrees(math.atan2(cov, var))
        total += angle * len(row)
        weight += len(row)
    return total / weight if weight else None


def plate_bg_class(crop_bgr: np.ndarray) -> PlateBgClass:
    """Name the largest colour cluster of the crop."""
    hsv = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2HSV)
    near_white = (hsv[:, :, 1] < NEAR_WHITE_S * 255) & (hsv[:, :, 2] >= NEAR_WHITE_V * 255)
    if near_white.mean() >= NEAR_WHITE_SHARE:
        return PlateBgClass.WHITE
    found = dominant_colour(crop_bgr)
    if found is None:
        return PlateBgClass.OTHER
    b, g, r = found[0]
    (h, s, v) = cv2.cvtColor(np.uint8([[[b, g, r]]]), cv2.COLOR_BGR2HSV_FULL)[0, 0]
    hue, sat, val = float(h) * 360.0 / 256.0, float(s) / 255.0, float(v) / 255.0
    if sat < _GREY_S:
        return PlateBgClass.WHITE if val >= _WHITE_MIN_V else PlateBgClass.OTHER
    if hue < 15 or hue >= 340:
        return PlateBgClass.RED
    if 35 <= hue < 70:
        return PlateBgClass.YELLOW
    if 190 <= hue < 260:
        return PlateBgClass.BLUE
    return PlateBgClass.OTHER


def vehicle_truncated(box: Box, width: int, height: int, margin_px: float = 2.0) -> bool:
    """True when the box touches (or comes within margin_px of) an image edge."""
    x1, y1, x2, y2 = box
    return x1 <= margin_px or y1 <= margin_px or x2 >= width - margin_px or y2 >= height - margin_px


def area_fraction(box: Box, width: int, height: int) -> float:
    x1, y1, x2, y2 = box
    return max(0.0, x2 - x1) * max(0.0, y2 - y1) / (width * height)
