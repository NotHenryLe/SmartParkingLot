"""What every OCR source shares: YOLO label files, the remap of a source's character names to
the 30 OCR classes, and a plate's ground-truth string."""

from collections.abc import Sequence
from pathlib import Path

from sp_schemas.enums import PlateLineType
from sp_schemas.plate import is_valid_plate

from spl_recognizer.plate_text import CHAR_CLASSES, CharBox, group_rows

#: One YOLO label row: class id, then the box's centre x, centre y, width and height, each a
#: fraction of the image's width or height.
YoloRow = tuple[int, float, float, float, float]

#: Source names that mean one of our classes.
_ALIASES = {"Đ": "D"}


class Dropped(Exception):
    """An image the dataset leaves out. The message is the reason, as counted in the build."""


def read_yolo(path: Path) -> list[YoloRow]:
    """The rows of a YOLO label file. Raises Dropped on a line that is not five numbers."""
    rows: list[YoloRow] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        parts = line.split()
        try:
            if len(parts) != 5:
                raise ValueError(line)
            rows.append((int(parts[0]), *(float(p) for p in parts[1:])))
        except ValueError as e:
            raise Dropped("malformed label") from e
    return rows


def write_yolo(path: Path, rows: list[YoloRow]) -> None:
    path.write_text(
        "".join(f"{c} {cx:.6f} {cy:.6f} {w:.6f} {h:.6f}\n" for c, cx, cy, w, h in rows),
        encoding="utf-8",
    )


def remap_char(name: str) -> str | None:
    """The OCR class a source's character name means, or None for a character the OCR does not
    read (I, J, O, Q, R and W are not used on Vietnamese plates)."""
    char = name.strip().upper()
    char = _ALIASES.get(char, char)
    return char if len(char) == 1 and char in CHAR_CLASSES else None


def remap_rows(rows: list[YoloRow], names: Sequence[str]) -> list[YoloRow]:
    """The rows with the source's class ids replaced by ours, matched by the source's class name
    (`names[id]`), never by id. Raises Dropped when a row names an id the source does not have or
    a character outside CHAR_CLASSES: one unreadable character makes the whole plate unusable."""
    remapped: list[YoloRow] = []
    for cls, cx, cy, w, h in rows:
        if not 0 <= cls < len(names):
            raise Dropped(f"unknown source class id {cls}")
        char = remap_char(names[cls])
        if char is None:
            raise Dropped(f"illegal character {names[cls]}")
        remapped.append((CHAR_CLASSES.index(char), cx, cy, w, h))
    return remapped


def boxes_of(rows: list[YoloRow]) -> list[CharBox]:
    """Rows in our class ids as CharBoxes, in normalised image coordinates, confidence 1. Row
    grouping compares heights with heights and orders by x, so the normalisation is harmless."""
    return [
        CharBox(CHAR_CLASSES[c], 1.0, cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)
        for c, cx, cy, w, h in rows
    ]


def read_truth(boxes: list[CharBox]) -> tuple[str, PlateLineType]:
    """The plate the ground-truth boxes spell, read the way the recognizer reads (group_rows:
    top row first, each left to right), and whether it is one line or two. Raises Dropped("not a
    valid plate") when the string is not a valid Vietnamese plate (a foreign plate, a partly
    labelled one, a labelling slip, or boxes group_rows did not split into a plate's rows), and
    Dropped("rows do not split as a plate does") when two rows are not province and series on
    top (3 or 4 characters) over 4 or 5 digits: a valid string can still hide a missing box,
    `54S1` over `459` reads 54S1459. The two are counted apart because the truth itself comes
    through group_rows, so an image it misgroups is dropped, never charged to the model. No
    confusion correction: the labels are the truth."""
    rows = group_rows(boxes)
    plate = "".join(box.char for row in rows for box in row)
    if not is_valid_plate(plate):
        raise Dropped("not a valid plate")
    if len(rows) == 2:
        top, bottom = ("".join(box.char for box in row) for row in rows)
        if len(top) not in (3, 4) or len(bottom) not in (4, 5) or not bottom.isdigit():
            raise Dropped("rows do not split as a plate does")
        return plate, PlateLineType.DOUBLE
    return plate, PlateLineType.SINGLE


def ground_truth(boxes: list[CharBox]) -> tuple[str, PlateLineType] | None:
    """read_truth's plate and line type, or None where it drops the image."""
    try:
        return read_truth(boxes)
    except Dropped:
        return None
