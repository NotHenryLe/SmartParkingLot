"""The camera branch: how much of the bay differs from photos of it empty.

`fill_ratio` here is the share of the bay's tiles that changed. It is not the
vehicle-mask ratio of the zone cameras."""

from collections.abc import Sequence
from pathlib import Path
from typing import NamedTuple

import cv2
import numpy as np
from sp_schemas.enums import SlotState

from .config import BridgeConfig

#: Photos are compared at this size, in square tiles.
WIDTH, HEIGHT = 320, 240
TILE = 16
#: A pair of tiles flatter than this has no texture to correlate.
MIN_TEXTURE = 4.0
#: Textured tiles correlating less than this have changed ...
MIN_CORRELATION = 0.5
#: ... and flat ones when their grey levels are further apart than this.
MAX_FLAT_DIFFERENCE = 25.0
#: Below this texture_share the camera branch cannot be trusted: on a smooth floor
#: a car may read FREE, and the remedy is markings on the floor.
MIN_TEXTURE_SHARE = 0.5
#: Sharpness is measured this small, and blurred by this sigma, so that the
#: sensor's noise does not pass for detail.
SHARPNESS_SIZE = (80, 60)
SHARPNESS_SIGMA = 1.0

_JPEG_START, _JPEG_END = b"\xff\xd8", b"\xff\xd9"


class CameraReading(NamedTuple):
    #: None when the camera abstains.
    vote: SlotState | None
    #: None when the photo could not be judged.
    fill_ratio: float | None
    #: ok, dead_zone, unreadable, too_dark, too_bright or blurred.
    reason: str


class Inspection(NamedTuple):
    """A photo by itself, before it is compared with anything."""

    #: In grey. None, like the two figures, for an unreadable photo.
    image: np.ndarray | None
    #: The mean grey level inside the polygon.
    brightness: float | None
    sharpness: float | None
    #: Why the camera cannot judge the photo; None when it can.
    fault: str | None


def _decode(jpeg: bytes) -> np.ndarray | None:
    """The photo in grey, or None. OpenCV decodes a cut-off JPEG without an
    error, so the end marker is checked first."""
    if not (jpeg.startswith(_JPEG_START) and jpeg.endswith(_JPEG_END)):
        return None
    try:
        return cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_GRAYSCALE)
    except cv2.error:  # e.g. a header claiming more pixels than OpenCV allows
        return None


def _shrink(image: np.ndarray) -> np.ndarray:
    return cv2.resize(image, (WIDTH, HEIGHT), interpolation=cv2.INTER_AREA)


def sharpness(image: np.ndarray) -> float:
    """How much detail a grey photo holds: the variance of the Laplacian after
    shrinking and denoising it. A covered or badly blurred lens gives almost none."""
    small = cv2.resize(image, SHARPNESS_SIZE, interpolation=cv2.INTER_AREA).astype(np.float32)
    small = cv2.GaussianBlur(small, (0, 0), SHARPNESS_SIGMA)
    return float(cv2.Laplacian(small, cv2.CV_32F).var())


def _normalised(image: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Small, denoised and scaled to the same median in the bay, so that a change
    of light does not look like a change of scene."""
    small = cv2.GaussianBlur(_shrink(image), (5, 5), 0).astype(np.float32)
    return small * (128 / max(float(np.median(small[mask])), 1.0))


def _tiles(image: np.ndarray) -> np.ndarray:
    """(rows, columns, TILE, TILE)"""
    return image.reshape(HEIGHT // TILE, TILE, WIDTH // TILE, TILE).swapaxes(1, 2)


def _changed(photo: np.ndarray, reference: np.ndarray) -> np.ndarray:
    """Which of the tiles (n, TILE, TILE) differ. Correlation ignores a tile's own
    brightness and contrast, so a shadow does not count."""
    axes = (1, 2)
    mean_a, mean_b = photo.mean(axes), reference.mean(axes)
    std_a, std_b = photo.std(axes), reference.std(axes)
    covariance = ((photo - mean_a[:, None, None]) * (reference - mean_b[:, None, None])).mean(axes)
    correlation = covariance / np.maximum(std_a * std_b, 1e-6)
    return np.where(
        np.maximum(std_a, std_b) >= MIN_TEXTURE,
        correlation < MIN_CORRELATION,
        np.abs(mean_a - mean_b) > MAX_FLAT_DIFFERENCE,
    )


class Bay:
    """Where the polygon lies on a photo shrunk to WIDTH x HEIGHT."""

    def __init__(self, config: BridgeConfig) -> None:
        polygon = np.rint(np.array(config.polygon) * (WIDTH, HEIGHT)).astype(np.int32)
        mask = np.zeros((HEIGHT, WIDTH), np.uint8)
        cv2.fillPoly(mask, [polygon], 1)
        #: The pixels inside the polygon.
        self.mask = mask.astype(bool)
        #: The tiles (rows, columns) at least half inside it.
        self.tiles = _tiles(self.mask).mean((2, 3)) >= 0.5
        if not self.tiles.any():
            raise ValueError("the polygon is too small: it covers half of no tile")


def inspect(jpeg: bytes, bay: Bay, config: BridgeConfig) -> Inspection:
    """Whether the photo is good enough to be judged, or to be a reference."""
    image = _decode(jpeg)
    if image is None:
        return Inspection(None, None, None, "unreadable")
    brightness = float(_shrink(image)[bay.mask].mean())
    detail = sharpness(image)
    fault = None
    # Brightness before sharpness, so that lights off reads too_dark.
    if brightness < config.min_brightness:
        fault = "too_dark"
    elif brightness > config.max_brightness:
        fault = "too_bright"
    elif detail < config.min_sharpness:
        fault = "blurred"
    return Inspection(image, brightness, detail, fault)


class ChangeDetector:
    """One bay, judged against photos of it empty in different light. The
    reference that explains the photo best wins."""

    def __init__(self, references: Sequence[np.ndarray], config: BridgeConfig) -> None:
        if not references:
            raise ValueError("at least one reference photo of the empty bay is needed")
        self._config = config
        self._bay = Bay(config)
        self._references = [self._bay_tiles(reference) for reference in references]
        self._texture_share = float(
            min((tiles.std((1, 2)) >= MIN_TEXTURE).mean() for tiles in self._references)
        )

    @property
    def texture_share(self) -> float:
        """The share of the bay's tiles textured enough to correlate, in the worst
        reference. A car as smooth as a bare floor cannot be told from it, so
        below MIN_TEXTURE_SHARE a car may read FREE; paint markings on the floor."""
        return self._texture_share

    def observe(self, jpeg: bytes) -> CameraReading:
        photo = inspect(jpeg, self._bay, self._config)
        if photo.fault is not None:
            return CameraReading(SlotState.UNKNOWN, None, photo.fault)
        ratio = self._fill_ratio(photo.image)
        if ratio <= self._config.t_free:
            return CameraReading(SlotState.FREE, ratio, "ok")
        if ratio >= self._config.t_occupied:
            return CameraReading(SlotState.OCCUPIED, ratio, "ok")
        return CameraReading(None, ratio, "dead_zone")

    def changed_tiles(self, image: np.ndarray) -> np.ndarray:
        """The tiles (rows, columns) of a grey photo that differ from the reference
        that explains it best."""
        tiles = self._bay_tiles(image)
        changed = np.zeros_like(self._bay.tiles)
        changed[self._bay.tiles] = min(
            (_changed(tiles, reference) for reference in self._references), key=np.mean
        )
        return changed

    def _bay_tiles(self, image: np.ndarray) -> np.ndarray:
        return _tiles(_normalised(image, self._bay.mask))[self._bay.tiles]

    def _fill_ratio(self, image: np.ndarray) -> float:
        return float(self.changed_tiles(image)[self._bay.tiles].mean())


def load_references(folder: Path) -> list[np.ndarray]:
    """The folder's *.jpg files in grey, by name; none if there is no folder."""
    references = []
    for path in sorted(folder.glob("*.jpg")):
        # Read here: cv2.imread cannot open a non-ASCII path on Windows.
        image = _decode(path.read_bytes())
        if image is None:
            raise ValueError(f"unreadable reference photo: {path}")
        references.append(image)
    return references
