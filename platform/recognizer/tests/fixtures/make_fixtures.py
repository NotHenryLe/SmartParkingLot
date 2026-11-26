"""Render the two synthetic plate fixtures (see README.md). Run from the worktree root with the
ml/.venv Python and PYTHONPATH=ml."""

import random
from pathlib import Path

from PIL import Image
from spl_ml.datasets.synthetic_plates import render_plate

OUT = Path("platform/recognizer/tests/fixtures")
MARGIN = 40

rng = random.Random(7)
for norm, layout, name in (
    ("59F123456", "two_line_moto", "synthetic_plate_2line.png"),
    ("51K12345", "one_line", "synthetic_plate_1line.png"),
):
    plate, _ = render_plate(norm, layout, rng)
    canvas = Image.new("RGB", (640, 480), (255, 255, 255))
    canvas.paste(plate, (MARGIN, MARGIN))
    canvas.save(OUT / name)
    print(name, plate.size)
