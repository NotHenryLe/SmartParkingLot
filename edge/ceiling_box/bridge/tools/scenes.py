"""Synthetic photos of the bay, 640x480 grey, for the tests and the fake box.

The floor is the same in every photo. Each photo gets its own sensor noise, seeded
by the order of the calls, so a run is repeatable."""

from itertools import count

import cv2
import numpy as np

WIDTH, HEIGHT = 640, 480
FLOOR_LEVEL = 110

_noise_seeds = count(1)


def _floor() -> np.ndarray:
    """Mottled concrete with one painted line down it."""
    speckle = np.random.default_rng(0).standard_normal((HEIGHT, WIDTH)).astype(np.float32)
    speckle = cv2.GaussianBlur(speckle, (0, 0), 6)
    floor = FLOOR_LEVEL + speckle * (8 / speckle.std())
    floor[:, 80:92] = 180
    return floor


def _photo(scene: np.ndarray, noise_sigma: float = 3) -> np.ndarray:
    """The scene through the sensor: its noise, then 8 bits."""
    noise = np.random.default_rng(next(_noise_seeds)).normal(0, noise_sigma, scene.shape)
    return np.clip(np.rint(scene + noise), 0, 255).astype(np.uint8)


def empty(gain: float = 1.0, shadow: bool = False) -> np.ndarray:
    """The empty bay under `gain` times the usual light; `shadow` dims its left part."""
    scene = _floor() * gain
    if shadow:
        light = np.ones_like(scene)
        light[:, : WIDTH * 45 // 100] = 0.55
        scene *= cv2.GaussianBlur(light, (0, 0), 8)
    return _photo(scene)


def car(level: int) -> np.ndarray:
    """A flat car body of grey `level` over most of the bay, with its windscreen line."""
    scene = _floor()
    left, right, top = WIDTH * 10 // 100, WIDTH * 94 // 100, HEIGHT * 17 // 100
    scene[top:, left:right] = level
    windscreen = top + (HEIGHT - top) // 3
    scene[windscreen : windscreen + 6, left:right] = level + 40 if level < 128 else level - 40
    return _photo(scene)


def person() -> np.ndarray:
    """Someone walking across the bay, seen from above."""
    scene = _floor()
    cv2.ellipse(scene, (WIDTH // 2, HEIGHT // 2), (64, 52), 0, 0, 360, 40, cv2.FILLED)
    return _photo(scene)


def dark() -> np.ndarray:
    """The bay with the lights off."""
    return empty(0.1)


def covered(level: int, noise: float) -> np.ndarray:
    """Something flat of grey `level` over the lens, with sensor noise of sigma `noise`."""
    return _photo(np.full((HEIGHT, WIDTH), float(level)), noise)


def jpeg(image: np.ndarray) -> bytes:
    ok, data = cv2.imencode(".jpg", image)
    if not ok:
        raise ValueError("the image could not be encoded")
    return data.tobytes()
