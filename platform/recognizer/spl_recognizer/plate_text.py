"""Detected character boxes to a 1- or 2-line plate string.

Used by training evaluation and by the recognizer service alike, so both read
a plate the same way. Normalising, correcting and validating the string is
sp_schemas.plate's job; this module only orders the characters.
"""

from dataclasses import dataclass
from statistics import median

from sp_schemas.enums import PlateLineType
from sp_schemas.plate import correct_positional, format_plate, is_valid_plate, normalise_plate

#: The OCR classes; a class id is the index into this string.
CHAR_CLASSES = "0123456789ABCDEFGHKLMNPSTUVXYZ"

#: A gap between rows must exceed this fraction of the median character height.
ROW_GAP = 0.5
#: What an invalid plate's confidence is scaled by.
INVALID_FACTOR = 0.3


@dataclass(frozen=True)
class CharBox:
    char: str
    conf: float
    x1: float
    y1: float
    x2: float
    y2: float

    @property
    def cx(self) -> float:
        return (self.x1 + self.x2) / 2

    @property
    def cy(self) -> float:
        return (self.y1 + self.y2) / 2

    @property
    def h(self) -> float:
        return self.y2 - self.y1


@dataclass(frozen=True)
class PlateRead:
    raw: str
    norm: str | None
    display: str | None
    line_type: PlateLineType
    conf: float
    valid: bool
    char_confs: tuple[float, ...]


def _iou(a: CharBox, b: CharBox) -> float:
    width = min(a.x2, b.x2) - max(a.x1, b.x1)
    height = min(a.y2, b.y2) - max(a.y1, b.y1)
    if width <= 0 or height <= 0:
        return 0.0
    inter = width * height
    union = (a.x2 - a.x1) * (a.y2 - a.y1) + (b.x2 - b.x1) * (b.y2 - b.y1) - inter
    return inter / union if union > 0 else 0.0


def dedupe(boxes: list[CharBox], iou: float = 0.7) -> list[CharBox]:
    """Greedy by confidence: of two boxes overlapping by more than `iou`, the
    more confident one stays."""
    kept: list[CharBox] = []
    for box in sorted(boxes, key=lambda b: b.conf, reverse=True):
        if all(_iou(box, other) <= iou for other in kept):
            kept.append(box)
    return kept


def group_rows(boxes: list[CharBox]) -> list[list[CharBox]]:
    """One or two rows, top first, each left to right. The rows split at the
    largest gap between consecutive centre heights when it exceeds half the
    median character height, so a tilted single line stays one row."""
    if not boxes:
        return []
    by_height = sorted(boxes, key=lambda b: b.cy)
    h_med = median(b.h for b in by_height)
    rows = [by_height]
    if len(by_height) > 1:
        gaps = [(by_height[i + 1].cy - by_height[i].cy, i) for i in range(len(by_height) - 1)]
        gap, at = max(gaps)
        if gap > ROW_GAP * h_med:
            rows = [by_height[: at + 1], by_height[at + 1 :]]
    return [sorted(r, key=lambda b: b.cx) for r in rows]


def read_plate(boxes: list[CharBox]) -> PlateRead | None:
    """The plate the boxes spell, or None when there are no boxes."""
    rows = group_rows(dedupe(boxes))
    if not rows:
        return None
    ordered = [box for r in rows for box in r]
    raw = "".join(box.char for box in ordered)
    norm = normalise_plate(raw)
    if norm is not None:
        norm = correct_positional(norm)
    valid = is_valid_plate(norm)
    confs = tuple(box.conf for box in ordered)
    return PlateRead(
        raw=raw,
        norm=norm,
        display=format_plate(norm),
        line_type=PlateLineType.DOUBLE if len(rows) == 2 else PlateLineType.SINGLE,
        conf=min(confs) * (1.0 if valid else INVALID_FACTOR),
        valid=valid,
        char_confs=confs,
    )
