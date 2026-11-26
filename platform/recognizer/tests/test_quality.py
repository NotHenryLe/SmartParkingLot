import math

import cv2
import numpy as np
import pytest
from sp_schemas.enums import PlateBgClass

from spl_recognizer.plate_text import CharBox
from spl_recognizer.quality import (
    area_fraction,
    plate_bg_class,
    plate_brightness,
    plate_sharpness,
    plate_tilt_deg,
    vehicle_truncated,
)


def _text_crop(scale: float = 1.0) -> np.ndarray:
    crop = np.full((60, 200, 3), 255, np.uint8)
    cv2.putText(crop, "59A1 123", (8, 42), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (0, 0, 0), 3)
    if scale != 1.0:
        crop = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_LINEAR)
    return crop


def test_sharpness_drops_with_blur():
    sharp = _text_crop()
    blurred = cv2.GaussianBlur(sharp, (9, 9), 0)
    assert plate_sharpness(blurred) < plate_sharpness(sharp) / 4


def test_sharpness_is_scale_invariant_enough():
    one, two = plate_sharpness(_text_crop(1.0)), plate_sharpness(_text_crop(2.0))
    assert max(one, two) / min(one, two) < 1.5


def test_brightness_of_a_dark_and_a_glared_crop():
    dark = np.full((40, 100, 3), 30, np.uint8)
    mean_v, clipped = plate_brightness(dark)
    assert mean_v == pytest.approx(30 / 255, abs=1e-3)
    assert clipped == 0.0

    glared = dark.copy()
    glared[:, :50] = 255
    _, clipped = plate_brightness(glared)
    assert clipped == pytest.approx(0.5, abs=1e-6)


def _row(n: int = 5, roll_deg: float = 0.0) -> list[CharBox]:
    cx0, cy0 = 100.0, 50.0
    theta = math.radians(roll_deg)
    boxes = []
    for i in range(n):
        dx = (i - (n - 1) / 2) * 20.0
        cx, cy = cx0 + dx * math.cos(theta), cy0 + dx * math.sin(theta)
        boxes.append(CharBox("A", 0.9, cx - 8, cy - 12, cx + 8, cy + 12))
    return boxes


def test_tilt_of_a_level_and_a_rolled_row():
    assert plate_tilt_deg([_row()]) == pytest.approx(0.0, abs=1e-6)
    assert plate_tilt_deg([_row(roll_deg=15.0)]) == pytest.approx(15.0, abs=0.5)
    assert plate_tilt_deg([_row(roll_deg=-15.0)]) == pytest.approx(-15.0, abs=0.5)


def test_tilt_is_weighted_by_character_count():
    got = plate_tilt_deg([_row(5, 10.0), _row(3, 0.0)])
    assert got == pytest.approx(10.0 * 5 / 8, abs=0.1)


def test_tilt_needs_three_characters():
    assert plate_tilt_deg([_row(2)]) is None
    assert plate_tilt_deg([]) is None


def _plate(bg: tuple[int, int, int], fg: tuple[int, int, int]) -> np.ndarray:
    crop = np.full((60, 200, 3), bg, np.uint8)
    cv2.putText(crop, "59A1", (30, 42), cv2.FONT_HERSHEY_SIMPLEX, 1.4, fg, 3)
    return crop


@pytest.mark.parametrize(
    "bg, fg, expected",
    [
        ((255, 255, 255), (0, 0, 0), PlateBgClass.WHITE),
        ((0, 210, 240), (0, 0, 0), PlateBgClass.YELLOW),
        ((160, 60, 0), (255, 255, 255), PlateBgClass.BLUE),
        ((30, 30, 200), (255, 255, 255), PlateBgClass.RED),
        ((128, 128, 128), (0, 0, 0), PlateBgClass.OTHER),
    ],
)
def test_plate_background_classes(bg, fg, expected):
    assert plate_bg_class(_plate(bg, fg)) == expected


def test_plate_background_blown_out_white():
    crop = _plate((255, 255, 255), (0, 0, 0))
    crop[5:25, 150:195] = (200, 255, 255)
    assert plate_bg_class(crop) == PlateBgClass.WHITE


def test_truncated_and_area_fraction():
    assert vehicle_truncated((0.0, 10.0, 50.0, 60.0), 100, 100)
    assert not vehicle_truncated((5.0, 10.0, 50.0, 60.0), 100, 100)
    assert vehicle_truncated((10.0, 10.0, 99.0, 60.0), 100, 100)
    assert vehicle_truncated((10.0, 10.0, 50.0, 99.5), 100, 100)
    assert area_fraction((0.0, 0.0, 50.0, 50.0), 100, 100) == pytest.approx(0.25)
