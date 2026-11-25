# Plan 4b follow-ups: the recognizer's models

This file lists what plan 4b delivered, with the caveats its numbers carry, and what plan 4c must
carry forward. The plan is `docs/superpowers/plans/2026-11-24-vehicle-recognition-4b-models.md`, and
its spec is `docs/superpowers/specs/2026-11-24-vehicle-recognition-4-design.md`, whose §16 records
the clarifications made while planning.

Plan 4b changes no Unity file, and this worktree's Unity project has never been imported, so the
`unity` gate was not run for it.

## 1. What plan 4b delivered

The three reports are in `ml/reports/`; every figure is on a public test split, not on gate
images. FR-3.1's 92 % is about real gate images and is neither claimed nor measured.

- **Plate OCR** (`2026-11-24-plate-ocr.md`). The trained character detector reads 172 of 183 test
  plates exactly (94.0 %, 95 % CI 89.6-96.6 %) against the global baseline's 169 (92.3 %,
  87.6-95.4 %). The acceptance (spec §10.2) is read per plate on 2-line plates: trained 157 of 165
  (95.2 %, 90.7-97.5 %), baseline 151 of 165 (91.5 %, 86.3-94.9 %); met. The intervals overlap. On
  1-line plates the trained model reads 15 of 18 and the baseline 18 of 18; only 18 plates.
- **Body type** (`2026-11-24-body-type.md`). The trained SigLIP 2 head's five-class top-1 is 98.2 %
  (2394 of 2438; CI 97.6-98.7 %), against the 85 % required; the zero-shot baseline's is 90.2 %
  (2198 of 2438; CI 88.9-91.3 %), after a lowercasing fix to its prompts (74.7 % before it).
  Acceptance met, with the caveats in item 4 below. The head rejects 478 of 486 negatives
  (98.4 %) as `other`, and 5.8 % of in-class test images.
- **Export and CPU latency** (`2026-11-25-export.md`). Six files in `platform/recognizer/models/`,
  each pinned by SHA-256 in `manifest.json`; `verify` finds 0 problems. NMS is inside both YOLO11
  files. The character detector's ONNX file gives the same plate string as PyTorch on 40 of 40
  crops; the fp32 encoder's lowest cosine with transformers is 1.000000 on 10 images. The encoder
  ships as fp32 (five runs at p95 take 0.867 s, not more than 1.0 s); the int8 copy's lowest cosine
  is 0.6428, so it could not ship. Worst p95 per model over both synthetic frames: vehicle detector
  57 ms, plate detector 29 ms, character detector 8 ms, encoder 173 ms (fp32) and 126 ms (int8).
- **Code.** `platform/recognizer/spl_recognizer/` (plate text, colour, manifest, the models' pre-
  and post-processing, the body-type heads) with the `recognizer-tests` gate, and `ml/spl_ml/`
  with the `ml` gate (skipped without `ml/.venv`, not in CI). `ml/README.md` has the rebuild
  commands in order, and `ml/requirements.lock` pins the environment they ran in.

## 2. What plan 4c must carry forward

1. **Colour on close-ups.** Whole-image Shades-of-Gray white balance greys a frame that is
   uniformly one colour: a synthetic full-frame red image reads grey #575757
   (`read_colour(np.full((400, 600, 3), (30, 30, 200), np.uint8), (0, 0, 600, 400), "front",
   VehicleClass.CAR)` in `ml/.venv`, run again on 2026-11-25; found while reviewing plan 4b's colour
   rules). Close-up phone photos that fill the
   frame with paint will lose their colour. Measure on real uploads before trusting colour on
   close-ups. (The white balance is in `spl_recognizer`'s colour module.)
2. **OCR by line type.** The trained detector wins on 2-line plates (per plate 157 of 165 against
   151 of 165; CIs overlap; paired per plate, both right 150, trained only 7, baseline only 1, neither 7;
   exact McNemar p = 0.07, computed from the per-image predictions in
   `ml/reports/2026-11-24-plate-ocr.json`, a plate counting as right when most of its frames are) and loses on 1-line
   plates (15 of 18 against 18 of 18; only 18 plates). In that file's per-image predictions the trained
   model misreads 5 of the 50 1-line images, and 4 of the 5 carry extra characters (18GA06844 for
   86A06844, 15LG49160 for 51G49160, 51G014406 for 51G01440, 51A721100 for 51A72110); the fifth
   reads D as 0 (60L04379 for 60LD4379). The baseline misreads none of them.
   Measure both on real uploads, and consider guarding 1-line reads, for example against extra edge
   characters, before choosing. (`ml/reports/2026-11-24-plate-ocr.md`, Summary.)
3. **Three test labels look wrong.** 59NZ43756, 59C245633 and 59X149553: both models agree against
   them. They were left unchanged. Train and validation label noise was not cleaned; it was estimated by eye at about 3-5 %
   while building the dataset, not measured.
   (`ml/reports/2026-11-24-plate-ocr.md`.)
4. **The body-type figure is optimistic.** 98.2 % rests on a test split that is 92 % Stanford Cars,
   which shares make, model and year with its training images (the split is by image) and is web
   photos, not gate crops. A review of the 189 VTID2 test images found 60 within 8 bits of pHash
   of a train image, and about half of a 20-pair sample was the same vehicle: an estimate, not in
   the committed report (which says only that frames of one vehicle can land in different splits). The `other` negatives are motorcycles, not unusual cars. Measure on gate crops.
   (`ml/reports/2026-11-24-body-type.md`: Summary, Data, The `other` rejection.)
5. **`verify` accepts an empty manifest.** `spl_recognizer.manifest.verify` returns `[]` for a
   manifest with no models. 4c's startup must require all six roles
   (`vehicle_detector`, `plate_detector`, `char_detector`, `image_encoder`, `body_type_head`,
   `zero_shot_text`).
6. **The recipes are in the service's package.** Moved in the final fix wave:
   `spl_recognizer.preprocess` (letterbox, the detectors' output decoding, the encoder's pixels)
   and `spl_recognizer.heads` (the body-type head and the zero-shot logits), with Pillow now a
   dependency of `spl_recognizer`. The parity tests run the moved code; `ml/spl_ml/export/recipes.py`
   only re-exports it, for the name the committed export report gives. 4c imports these rather
   than writing its own.
7. **Re-measure latency in the container.** Windows power-throttles windowless processes about ten
   times on this host; the report's latency figures come from a process that opted out. The service
   runs in a container on the same host, whose CPU share may differ.
   (`ml/reports/2026-11-25-export.md`, Power throttling.)
8. **Unslimmed YOLO graphs, unstable hashes.** `onnxslim` was absent, so the YOLO graphs are
   unslimmed. YOLO exports change hash on every export (date metadata), so a re-export is a new
   set of files with a new manifest, not a no-op.
9. **The workspace lives in the worktree.** `ml/.venv`, `ml/data` (about 5 GB and more, with its
   caches) and `ml/runs` are in the worktree that built them and are git-ignored. At merge time
   they must be moved to the main checkout or rebuilt there; a moved venv needs rebuilding, since
   its scripts hold absolute paths (`ml/README.md`, Setup, which installs `ml/requirements.lock`:
   the 112 packages the models were built with, torch 2.11.0+cu128 among them).
10. **Kaggle and Roboflow were not used.** `~/.kaggle/kaggle.json` and `ROBOFLOW_API_KEY` were both
    absent. Adding either later means re-running the steps from the one that reads it: for OCR,
    steps 1 to 9 of `ml/README.md`'s table; for body type, steps 5 to 9.
11. **The colour threshold search and the `truck` rule** are not done (spec §16): the first waits
    for confirmed uploads to tune on, the second needs a labelled truck set. Both are plan 4c's.
12. **A rolled plate splits into the wrong rows before §6.3 fails it.** `plate_text.group_rows`
    splits rows at the largest gap between character centre heights; on a plate rolled in the
    image plane the characters of one row climb, and the split goes wrong. Measured in the final
    review and again on 2026-11-25: `synthetic_plates.render_plate` boxes for 20 seeds per layout
    (51K12345 1-line, 51K12345 2-line car, 59F123456 2-line motorbike), each box's corners rotated
    about the plate's centre and the box replaced by their axis-aligned bounds, both directions,
    in 0.5° steps; `read_plate(...).norm` first differs from the plate at 18° (median 20.5°) for
    the 2-line motorbike plate, 21.5° (median 24.5°) for the 2-line car plate and 26° (median
    27.75°) for the 1-line plate. Spec §6.3 only warns between 10° and 20°, so an 18-20°
    motorbike plate is misread under a "warn". 4c: measure the roll on uploads; consider
    deskewing by the fitted row angle before the split, or failing the tilt check earlier for
    2-line plates.
13. **The vehicle detector's NMS is class-wise.** Ultralytics' `nms=True` suppresses overlaps only
    within a class, so on 11 of 150 body-type validation images (final review, 2026-11-25) the
    ONNX vehicle detector returned two boxes of kept classes overlapping by IoU > 0.7 on one
    vehicle. 4c: merge class-agnostically over car, motorcycle, bus and truck before "keep the
    five largest", keeping a "YOLO also said truck" flag for the truck rule. In the same review
    the character detector's `dedupe` IoU proved insensitive: 0.7, 0.5 and 0.3 give identical
    reads on the 309 validation crops (287 of 309 exact), so 0.7 stays.
14. **The plate-ocr report does not state its training composition.** From the Task 5 build
    output (`.superpowers/sdd/2026-11-24-vehicle-recognition-4b-models/task-5-report.md`, the
    rebuild after fix round 1) and `ml/data/ocr/manifest.csv`, recounted on 2026-11-25: 2,187 real
    images of 1,269 real plates kept (below the plan's hoped-for 1,500; 1,139 of them 2-line);
    6,000 synthetic plates, all in train, 79.2 % of its 7,573 images; 1,001 of the archive's
    3,188 images dropped, 904 of them European plates (iwt 643, PlateBaza 261: 797 as not a
    valid plate, 107 for a letter the OCR does not read), 23 listed as mislabelled. From now on
    `build_ocr` writes these counts to `ml/data/ocr/build.json`; the next plate-ocr report should
    quote it (the synthetic count is `manifest.csv`'s `source=synthetic` rows).
15. **Which plates the test split can hold depends on the code under test.**
    `ocr_common.read_truth` derives the truth through `group_rows` and a 2-row layout check, so a
    real plate whose ground-truth boxes do not group as rows is dropped from every split and the
    grouping is never charged for it. The recount on 2026-11-25 of the current archive: 839
    images dropped as not a valid plate (797 European, the rest partial labels or boxes grouped
    into an invalid string) and 3 by the layout check (`4xemay2032`, `4xemay2031`,
    `12xemay976`). `build.json` now counts the layout check apart from the invalid strings, so a
    report can state the figure; 4c's upload evaluation should keep every confirmed plate in its
    split whether or not the boxes group.

## 3. Rulings made during execution

1. The gates ran without `unity` (R11): plan 4b changes no Unity file. Cost: none for this plan.
2. The documentation commands are written relative to the repository root, so they work in the main
   checkout once the environment is rebuilt there. Cost: a rebuild.
