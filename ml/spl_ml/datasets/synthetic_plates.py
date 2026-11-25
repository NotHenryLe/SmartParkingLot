"""Synthetic Vietnamese plates for the OCR training split.

    python -m spl_ml.datasets.synthetic_plates --count 6000

The real data is short on 1-line plates and comes from one source, so this renders plates in all
five printed forms of doc 03 section 2 and adds them to the TRAIN split only (validation and test
are real images, never synthetic). Boxes come from the rendered ink of each character, so they are
exact before augmentation, and are carried through the augmentation by their transformed corners.
Writing `synth_*.jpg` plus labels into `ml/data/ocr/images|labels/train/` and `source=synthetic`
rows into `manifest.csv`; a re-run first removes its earlier files and rows, then writes anew.
`build_ocr` clears the whole folder, so run this again after it.

Font: Barlow Condensed Bold, a condensed sans like the embossed plate face, licence SIL Open Font
License 1.1. The CLI first downloads BarlowCondensed-Bold.ttf and OFL.txt from google/fonts at
FONT_COMMIT (`fetch_font`; `--font-only` stops there), each refused unless its SHA-256 is the
pinned one, into `ml/data/fonts/` (git-ignored; the font is data and is never executed). No
horizontal flips anywhere: a flipped plate reads backwards.
"""

import argparse
import csv
import io
import math
import random
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Literal

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from sp_schemas.enums import PlateLineType
from sp_schemas.plate import VALID_PROVINCE_CODES, format_plate, is_valid_plate

from spl_ml.datasets.build_ocr import MANIFEST_COLUMNS, contact_sheet
from spl_ml.datasets.ocr_common import write_yolo
from spl_ml.downloads import download_pinned, url_fetcher
from spl_ml.paths import DATA
from spl_recognizer.plate_text import CHAR_CLASSES, CharBox

FONT_NAME = "Barlow Condensed Bold"
#: The google/fonts commit the font is taken from: the newest to touch ofl/barlowcondensed/ when
#: the synthetic plates were made (2026-11-24); its two files are byte for byte the ones used.
FONT_COMMIT = "60824dce48f7dd28fe7d65559f2da1f6e04e585b"
FONT_BASE_URL = f"https://raw.githubusercontent.com/google/fonts/{FONT_COMMIT}/ofl/barlowcondensed/"
FONT_URL = FONT_BASE_URL + "BarlowCondensed-Bold.ttf"
#: Each file fetch_font downloads, with its SHA-256.
FONT_FILES = {
    "BarlowCondensed-Bold.ttf": "e476562ec9c1e16cf16475895b511f08c804f438cc9a9f80a44ea50a0eeb5b65",
    "OFL.txt": "186d750eb496a4c17a76385f82be6aea2ac1cf2de074a811d63786cf374ea73f",
}
FONT_LICENCE = "SIL Open Font License 1.1"
FONT_PATH = DATA / "fonts" / "BarlowCondensed-Bold.ttf"

Form = Literal["NN-AA/NNN.NN", "NN-A/NNN.NN", "NN-AA/NNNN", "NN-A/NNNN", "NN-AN/NNN.NN"]
Layout = Literal["one_line", "two_line_car", "two_line_moto"]

OUT = DATA / "ocr"
LAYOUT_SHARE = (("one_line", 0.4), ("two_line_car", 0.3), ("two_line_moto", 0.3))
#: How often each printed form is drawn, per layout. Motorbikes mostly carry the NN-AN series.
FORM_WEIGHTS: dict[str, dict[str, float]] = {
    "one_line": {
        "NN-A/NNN.NN": 0.35,
        "NN-AA/NNN.NN": 0.25,
        "NN-A/NNNN": 0.15,
        "NN-AA/NNNN": 0.10,
        "NN-AN/NNN.NN": 0.15,
    },
    "two_line_car": {
        "NN-A/NNN.NN": 0.40,
        "NN-AA/NNN.NN": 0.25,
        "NN-A/NNNN": 0.15,
        "NN-AA/NNNN": 0.10,
        "NN-AN/NNN.NN": 0.10,
    },
    "two_line_moto": {
        "NN-AN/NNN.NN": 0.55,
        "NN-A/NNN.NN": 0.15,
        "NN-AA/NNN.NN": 0.15,
        "NN-A/NNNN": 0.10,
        "NN-AA/NNNN": 0.05,
    },
}
LETTERS = "".join(c for c in CHAR_CLASSES if c.isalpha())
PROVINCES = sorted(VALID_PROVINCE_CODES)
YELLOW_SHARE = 0.10
SYNTH_PREFIX = "synth_"
SOURCE = "synthetic"


def random_plate(rng: random.Random, form: Form) -> str:
    """A normalised plate of the given printed form, e.g. `51K12345` for NN-A/NNN.NN."""
    digits = 5 if form.endswith("NNN.NN") else 4
    series = {
        "NN-AA/NNN.NN": lambda: rng.choice(LETTERS) + rng.choice(LETTERS),
        "NN-A/NNN.NN": lambda: rng.choice(LETTERS),
        "NN-AA/NNNN": lambda: rng.choice(LETTERS) + rng.choice(LETTERS),
        "NN-A/NNNN": lambda: rng.choice(LETTERS),
        "NN-AN/NNN.NN": lambda: rng.choice(LETTERS) + str(rng.randint(1, 9)),
    }[form]()
    number = "".join(str(rng.randint(0, 9)) for _ in range(digits))
    return rng.choice(PROVINCES) + series + number


def fetch_font(
    folder: Path = FONT_PATH.parent, base_url: str = FONT_BASE_URL, files: dict | None = None
) -> Path:
    """The font and its licence in `folder`, each downloaded from `base_url` unless already there
    and refused unless its SHA-256 is the pinned one (FONT_FILES); the folder."""
    folder.mkdir(parents=True, exist_ok=True)
    for name, sha256 in (files or FONT_FILES).items():
        download_pinned(folder / name, sha256, url_fetcher(base_url + name))
    return folder


@lru_cache(maxsize=64)
def _font(size: int) -> ImageFont.FreeTypeFont:
    if not FONT_PATH.is_file():
        raise FileNotFoundError(
            f"{FONT_PATH} is missing: python -I -m spl_ml.datasets.synthetic_plates --font-only"
            f" downloads it ({FONT_URL}, {FONT_LICENCE})"
        )
    return ImageFont.truetype(str(FONT_PATH), size)


def _cap_ratio() -> float:
    """Cap height of a digit as a fraction of the font size."""
    font = _font(200)
    left, top, right, bottom = font.getbbox("0", anchor="ls")
    return (bottom - top) / 200


def _lines(norm: str, layout: Layout) -> list[str]:
    """The printed text rows: `51K-123.45`; `51K` over `123.45`; `59-F1` over `234.56`."""
    shown = format_plate(norm)
    assert shown is not None and is_valid_plate(norm)
    head, tail = shown.split("-", 1)
    if layout == "one_line":
        return [shown]
    if layout == "two_line_moto":
        return [f"{head[:2]}-{head[2:]}", tail]
    return [head, tail]


def _draw_line(
    draw: ImageDraw.ImageDraw,
    text: str,
    box: tuple[float, float, float, float],
    ink: tuple[int, int, int],
    rng: random.Random,
    chars: list[CharBox],
) -> None:
    """Draw `text` centred in `box` (x0, y0, x1, y1), the caps filling the box's height, shrunk
    to fit its width. Appends one CharBox per alphanumeric, from the glyph's real ink."""
    x0, y0, x1, y1 = box
    height = y1 - y0
    size = max(8, round(height / _cap_ratio()))
    tracking = rng.uniform(0.04, 0.16) * height
    while True:
        font = _font(size)
        advances = [font.getlength(c) + tracking for c in text]
        width = sum(advances) - tracking
        if width <= x1 - x0 or size <= 8:
            break
        size -= 1
    base = y1
    x = (x0 + x1) / 2 - width / 2
    for ch, advance in zip(text, advances, strict=True):
        draw.text((x, base), ch, font=font, fill=ink, anchor="ls")
        if ch.isalnum():
            chars.append(_ink_box(ch, font, x, base))
        x += advance


def _ink_box(ch: str, font: ImageFont.FreeTypeFont, x: float, base: float) -> CharBox:
    """The box of the glyph's ink when drawn at origin (x, base), measured on a scratch mask."""
    pad = font.size
    mask = Image.new("L", (pad * 3, pad * 3), 0)
    ImageDraw.Draw(mask).text((pad, pad * 2), ch, font=font, fill=255, anchor="ls")
    left, top, right, bottom = mask.point(lambda v: 255 if v > 96 else 0).getbbox()
    return CharBox(
        ch, 1.0, x + left - pad, base + top - pad * 2, x + right - pad, base + bottom - pad * 2
    )


def render_plate(
    norm: str, layout: Layout, rng: random.Random
) -> tuple[Image.Image, list[CharBox]]:
    """A flat plate image and one pixel-coordinate CharBox per alphanumeric (never the `-` or
    `.`), each fitted to its glyph's ink."""
    if layout == "one_line":
        width = rng.randint(440, 540)
        height = round(width * rng.uniform(0.21, 0.26))
        row_fractions = [(0.18, 0.82)]
    else:
        width = rng.randint(250, 340)
        height = round(width * rng.uniform(0.72, 0.82))
        row_fractions = [(0.10, 0.45), (0.55, 0.90)]
    yellow = rng.random() < YELLOW_SHARE
    shade = rng.randint(238, 255)
    paper = (
        (255, rng.randint(195, 225), rng.randint(0, 40))
        if yellow
        else (shade, shade, shade - rng.randint(0, 6))
    )
    ink = tuple(rng.randint(0, 40) for _ in range(3))
    img = Image.new("RGB", (width, height), paper)
    draw = ImageDraw.Draw(img)
    border = max(2, round(height * rng.uniform(0.03, 0.05)))
    inset = round(height * 0.02)
    draw.rounded_rectangle(
        (inset, inset, width - 1 - inset, height - 1 - inset),
        radius=round(height * 0.07),
        outline=ink,
        width=border,
    )
    pad_x = border + inset + round(width * 0.05)
    boxes: list[CharBox] = []
    for text, (top, bottom) in zip(_lines(norm, layout), row_fractions, strict=True):
        if layout == "one_line":
            top, bottom = 0.5 - rng.uniform(0.26, 0.32), 0.5 + rng.uniform(0.26, 0.32)
        _draw_line(
            draw, text, (pad_x, top * height, width - pad_x, bottom * height), ink, rng, boxes
        )
    boxes = [
        CharBox(
            b.char,
            b.conf,
            max(0.0, b.x1),
            max(0.0, b.y1),
            min(float(width), b.x2),
            min(float(height), b.y2),
        )
        for b in boxes
    ]
    return img, boxes


def _homography(width: int, height: int, rng: random.Random) -> np.ndarray:
    """A viewing change as one 3x3 matrix: the plate turned by up to 20 degrees about each of its
    two axes (perspective) and by up to 7 degrees in its own plane, about its centre."""
    yaw, pitch = (math.radians(rng.uniform(-20, 20)) for _ in range(2))
    roll = math.radians(rng.uniform(-7, 7))
    focal = 1.6 * max(width, height)
    cy_, sy = math.cos(yaw), math.sin(yaw)
    cp, sp = math.cos(pitch), math.sin(pitch)
    cr, sr = math.cos(roll), math.sin(roll)
    r_yaw = np.array([[cy_, 0, sy], [0, 1, 0], [-sy, 0, cy_]])
    r_pitch = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]])
    r_roll = np.array([[cr, -sr, 0], [sr, cr, 0], [0, 0, 1]])
    rot = r_roll @ r_pitch @ r_yaw
    centre = np.array([[1, 0, -width / 2], [0, 1, -height / 2], [0, 0, 1]], float)
    # Plate points (x, y, 0): rotated, pushed `focal` away, projected with focal length `focal`.
    pose = np.column_stack([rot[:, 0], rot[:, 1], [0.0, 0.0, focal]])
    camera = np.array([[focal, 0, 0], [0, focal, 0], [0, 0, 1]], float)
    return camera @ pose @ centre


def augment(
    img: Image.Image, boxes: list[CharBox], rng: random.Random
) -> tuple[Image.Image, list[CharBox]]:
    """Perspective (up to 20 degrees), rotation (up to 7), blur, noise, brightness, contrast and
    JPEG (quality 30-90). Each box follows its four corners through the warp and becomes their
    axis-aligned bounding box, clipped to the image. Never flips."""
    src = np.asarray(img.convert("RGB"))
    h, w = src.shape[:2]
    matrix = _homography(w, h, rng)
    corners = np.array([[0, 0], [w, 0], [w, h], [0, h]], np.float32).reshape(-1, 1, 2)
    warped = cv2.perspectiveTransform(corners, matrix).reshape(-1, 2)
    margin = rng.uniform(0.0, 0.08) * max(w, h)
    lo = warped.min(axis=0) - margin
    hi = warped.max(axis=0) + margin
    shift = np.array([[1, 0, -lo[0]], [0, 1, -lo[1]], [0, 0, 1]], float)
    matrix = shift @ matrix
    out_w, out_h = (max(2, round(v)) for v in (hi - lo))
    # A dull surround (bumper, paint, shadow), not a saturated colour: real crops are mostly plate.
    grey = rng.randint(30, 190)
    background = tuple(min(255, max(0, grey + rng.randint(-25, 25))) for _ in range(3))
    out = cv2.warpPerspective(
        src,
        matrix,
        (out_w, out_h),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=background,
    )

    moved: list[CharBox] = []
    for b in boxes:
        quad = np.array([[b.x1, b.y1], [b.x2, b.y1], [b.x2, b.y2], [b.x1, b.y2]], np.float32)
        q = cv2.perspectiveTransform(quad.reshape(-1, 1, 2), matrix).reshape(-1, 2)
        x1, y1 = np.clip(q.min(axis=0), 0, [out_w, out_h])
        x2, y2 = np.clip(q.max(axis=0), 0, [out_w, out_h])
        moved.append(CharBox(b.char, b.conf, float(x1), float(y1), float(x2), float(y2)))

    gen = np.random.default_rng(rng.getrandbits(32))
    scale = rng.choice(
        [1.0, 1.0, rng.uniform(0.4, 0.9)]
    )  # some plates are far away: low resolution
    if scale < 1.0:
        small = cv2.resize(
            out,
            (max(2, round(out_w * scale)), max(2, round(out_h * scale))),
            interpolation=cv2.INTER_AREA,
        )
        out = cv2.resize(small, (out_w, out_h), interpolation=cv2.INTER_LINEAR)
    sigma = rng.choice([0.0, rng.uniform(0.3, 1.6)])
    if sigma > 0:
        out = cv2.GaussianBlur(out, (0, 0), sigma)
    contrast = rng.uniform(0.6, 1.25)
    brightness = rng.uniform(-45, 45)
    out = out.astype(np.float32) * contrast + brightness + (1 - contrast) * 110
    out = out + gen.normal(0, rng.uniform(0, 9), out.shape)
    out = np.clip(out, 0, 255).astype(np.uint8)

    buf = io.BytesIO()
    Image.fromarray(out).save(buf, "JPEG", quality=rng.randint(30, 90))
    buf.seek(0)
    return Image.open(buf).convert("RGB"), moved


def replace_synthetic(out: Path) -> int:
    """Remove an earlier run: `synth_*` images and labels of the train split and every
    `source=synthetic` row of manifest.csv. Validation and test are never touched. Returns the
    number of files removed."""
    removed = 0
    for sub in ("images", "labels"):
        for path in (out / sub / "train").glob(f"{SYNTH_PREFIX}*"):
            path.unlink()
            removed += 1
    manifest = out / "manifest.csv"
    if manifest.is_file():
        with open(manifest, newline="", encoding="utf-8") as f:
            rows = [r for r in csv.DictReader(f) if r["source"] != SOURCE]
        with open(manifest, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, MANIFEST_COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
    return removed


def _held_out_plates(out: Path) -> set[str]:
    """Plate strings of the real validation and test rows: a synthetic plate never repeats one."""
    with open(out / "manifest.csv", newline="", encoding="utf-8") as f:
        return {r["plate"] for r in csv.DictReader(f) if r["split"] in ("val", "test")}


def generate(out: Path, count: int, seed: int) -> Counter:
    """Write `count` synthetic plates into the train split of `out`; returns counts per
    (layout, form)."""
    replace_synthetic(out)
    held_out = _held_out_plates(out)
    rng = random.Random(seed)
    n_one = round(count * LAYOUT_SHARE[0][1])
    n_car = round(count * LAYOUT_SHARE[1][1])
    plan: list[Layout] = ["one_line"] * n_one + ["two_line_car"] * n_car  # type: ignore[list-item]
    plan += ["two_line_moto"] * (count - n_one - n_car)  # type: ignore[list-item]
    rng.shuffle(plan)

    counts: Counter = Counter()
    rows: list[dict] = []
    for i, layout in enumerate(plan):
        weights = FORM_WEIGHTS[layout]
        form = rng.choices(list(weights), list(weights.values()))[0]
        norm = random_plate(rng, form)  # type: ignore[arg-type]
        while norm in held_out:
            norm = random_plate(rng, form)  # type: ignore[arg-type]
        img, boxes = augment(*render_plate(norm, layout, rng), rng)
        stem = f"{SYNTH_PREFIX}{i:05d}"
        img.save(out / "images" / "train" / f"{stem}.jpg", quality=95)
        labels = [
            (
                CHAR_CLASSES.index(b.char),
                (b.x1 + b.x2) / 2 / img.width,
                (b.y1 + b.y2) / 2 / img.height,
                (b.x2 - b.x1) / img.width,
                (b.y2 - b.y1) / img.height,
            )
            for b in boxes
        ]
        write_yolo(out / "labels" / "train" / f"{stem}.txt", labels)
        line_type = PlateLineType.SINGLE if layout == "one_line" else PlateLineType.DOUBLE
        rows.append(
            {
                "path": f"images/train/{stem}.jpg",
                "plate": norm,
                "line_type": line_type.value,
                "source": SOURCE,
                "split": "train",
                "labels": labels,
            }
        )
        counts[(layout, form)] += 1
    with open(out / "manifest.csv", "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, MANIFEST_COLUMNS, extrasaction="ignore")
        writer.writerows(rows)
    sample = random.Random(seed).sample(rows, min(30, len(rows)))
    contact_sheet(out, sample, seed, name="contact_synth.jpg")
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--count", type=int, default=6000)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument(
        "--font-only", action="store_true", help="download the pinned font, then stop"
    )
    args = parser.parse_args()
    print(f"font: {FONT_NAME}, {FONT_URL} ({FONT_LICENCE})")
    print(f"font files: {fetch_font()} (SHA-256 checked)")
    if args.font_only:
        return
    counts = generate(args.out, args.count, args.seed)
    for layout, _ in LAYOUT_SHARE:
        total = sum(n for (lay, _), n in counts.items() if lay == layout)
        print(f"{layout}: {total}")
        for (lay, form), n in sorted(counts.items()):
            if lay == layout:
                print(f"  {form:14} {n}")
    print(f"written: {args.out} ({sum(counts.values())} synthetic plates)")


if __name__ == "__main__":
    main()
