#!/usr/bin/env python3
"""Figures swap-entry.jpg and swap-exit.jpg: one visit of E7 whose swapped car was really held.

    ml/.venv/Scripts/python.exe Report/measurements/swap_figure.py [name of the visit]
"""

import json
import sys

import common
from PIL import Image

FRAMES = common.HERE / ".work" / "e07"
NAME = sys.argv[1] if len(sys.argv) > 1 else "swapped_vehicle-033"

visits = [v for v in json.loads((FRAMES / "plan.json").read_text(encoding="utf-8"))["visits"]
          if v["scenario"] == "swapped_vehicle"]
exits = [r for r in json.loads((common.RESULTS / "e07_gate.json").read_text(encoding="utf-8"))["raw"]
         if r["scenario"] == "swapped_vehicle" and r["step"] == "exit"]
visit, answer = next((v, r) for v, r in zip(visits, exits, strict=True) if v["name"] == NAME)
if answer["answer"] != "held":
    sys.exit(f"{NAME} was not held: {answer}")
for file, name in zip(visit["files"], ("swap-entry", "swap-exit"), strict=True):
    picture = Image.open(FRAMES / file).crop((250, 0, 1670, 1080)).resize((1136, 864), Image.Resampling.LANCZOS)
    picture.save(common.HERE.parent / "figures" / f"{name}.jpg", quality=88)
print(visit["plate"], answer)
