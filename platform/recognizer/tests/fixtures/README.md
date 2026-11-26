# Fixtures

`synthetic_plate_2line.png` (59F123456, 2-line motorbike layout, plate 291 x 237 at 40,40) and
`synthetic_plate_1line.png` (51K12345, 1-line layout, plate 451 x 104 at 40,40) are **synthetic**:
plates drawn by the ml workspace's renderer, pasted on a white 640 x 480 canvas with a 40 px margin.
They hold no real plate and no photo.

Regenerate from the worktree root (the font lives in the main checkout's git-ignored `ml/data`):

```
PYTHONPATH=D:/SmartParkingLot/ml D:/SmartParkingLot/ml/.venv/Scripts/python.exe platform/recognizer/tests/fixtures/make_fixtures.py
```

It calls `spl_ml.datasets.synthetic_plates.render_plate(norm, layout, random.Random(7))` once per
plate, in that order (59F123456 with `two_line_moto`, then 51K12345 with `one_line`).
