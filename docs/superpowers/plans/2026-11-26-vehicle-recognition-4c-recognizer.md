# Plan 4c: the recognizer service and the recognition page (implementation plan)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An admin uploads a photo of a vehicle and the platform shows the plate, car or motorbike, a
car's body type and the colour. Every field carries a confidence, a level and the image-quality checks
behind it. The admin can confirm or correct the result, and the confirmed results are measured per
field with Wilson 95 % intervals.

**Architecture:**
- A new FastAPI service, `recognizer` (`platform/recognizer/`), runs the six ONNX models of plan 4b on
  the CPU and **measures**: model scores and raw image-quality values.
- The backend stores the image (EXIF removed) and calls the recognizer. It then **judges** the result
  under thresholds an admin can edit, stores it in a new `recognitions` table, and serves the history,
  labels, statistics and comparisons.
- The frontend gains `/admin/recognition` (Analyze, Compare and Evaluate tabs) and a "Recognition"
  section in Settings.

**Tech Stack:**
- Recognizer: Python 3.12, FastAPI, onnxruntime (CPU), OpenCV headless, NumPy, Pillow; `sp_schemas`
  for every shape.
- Backend: FastAPI, SQLModel, Alembic and httpx, plus Pillow for re-encoding.
- Frontend: Next.js 15, TanStack Query and Tailwind, with types generated into `api.d.ts`.

**Spec:** `docs/superpowers/specs/2026-11-24-vehicle-recognition-4-design.md`. Plan 4c covers §5,
§6.1–§6.4, §6.8, §6.10, §7.1, §7.2 and §7.5. Clarifications in §16 are recorded while writing this
plan. Inputs from plan 4b: `docs/superpowers/plans/2026-11-24-vehicle-recognition-4b-followups.md`.

## Global Constraints

**Environment**
- Python 3.12 in both containers (recognizer and backend). The host gates run on the Python 3.14 venv
  at `D:/SmartParkingLot/platform/.venv`, so every module must import on 3.12 and 3.14.
- **The recognizer measures and does not judge; the backend judges** (spec §5.2). Every threshold that
  sets a level, a check status or readability lives in `RecognitionSettings`. Two decisions are part of
  the model itself and stay in the recognizer: the body-type head's own `other_threshold`, and the
  truck rule of Task 3.
- Every shape is defined once, in `sp_schemas`. The frontend gets them through the regenerated
  `api.d.ts`. These are HTTP shapes, not MQTT ones: no new JSON Schema and no Unity DTO.
- Nothing about gates changes in 4c. These belong to plan 4d:
  - `GateEvent.plate_issues`, `PlateIssue`, `SendToGateIn`, `ReleaseIn`, `PlateSource`,
    `ExitHoldReason`;
  - the `detections` and `sessions` columns (migration `0007`);
  - send-to-gate, the exit decision and the release.
- No Unity file changes, so the `unity` gate is not run (as in 4b).

**Privacy and data**
- Images never leave the machine. There is no cloud call, and no image goes into git except the
  synthetic fixtures this plan creates.
- Uploaded images are re-encoded as JPEG **without EXIF**. They are served only by the authenticated
  `GET /api/v1/recognitions/{id}/image`. The public `/media` mount refuses every path under
  `recognitions/`.
- Embeddings are stored as bytes and are never sent to the browser. In the JSON of a stored or
  returned `AnalyzeResult`, `embedding_b64` is always `null`.

**UI and tests**
- New screens are in English (spec §7.6). Every new UI is legible in both themes: write `dark:`
  variants as the 4a pages do.
- Uploads accept JPEG, PNG and WebP, up to 15 MB and 50 megapixels. HEIC is not accepted (§16).
- Tests that need the model files are marked `models` and skip when the files are absent. They find
  the files through the `MODELS_DIR` environment variable, which defaults to
  `platform/recognizer/models`. In a worktree, set
  `MODELS_DIR=D:/SmartParkingLot/platform/recognizer/models`.

**Docker**
- Never run a bare `docker compose`. The live project `smartparkinglot` is never touched. A throwaway
  stack uses `-p spl-4c-check` and an absolute `-f`.

**Commits**
- Every commit ends with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Never commit `docs/demo/`.

**Gates.** `python platform/check.py --fast` passes after every task, run with the main checkout's
venv: `D:/SmartParkingLot/platform/.venv/Scripts/python.exe platform/check.py --fast`. Tasks that touch
the database also run `--only db`, and Task 15 runs everything but `unity`. The worktree needs
`npm ci --no-audit --no-fund` in `platform/frontend` once, before the contract and frontend gates.

**Regenerating `api.d.ts`** (every task that changes the OpenAPI document; the contract gate shows the
drift otherwise). From the worktree root:
```
cd platform/backend && PYTHONPATH=".;../shared/sp_schemas" POSTGRES_PASSWORD=ci MEDIA_DIR="$TEMP/spl-openapi-media" JWT_SECRET=ci-only-secret-value-at-least-32-characters-long D:/SmartParkingLot/platform/.venv/Scripts/python.exe -c "import json, pathlib, sys; from app.main import app; pathlib.Path(sys.argv[1]).write_text(json.dumps(app.openapi(), indent=2, sort_keys=True), encoding='utf-8')" "$TEMP/openapi.json" && cd ../frontend && node node_modules/openapi-typescript/bin/cli.js "$TEMP/openapi.json" -o src/types/api.d.ts
```

## Decisions recorded while planning (summarised in spec §16, committed with this plan)

1. **4c and 4d split.**
   - `POST /recognitions/compare` in 4c returns the plate comparison, the class, type and colour
     agreement, the similarity and the appearance verdict (the pure function of §6.7, which 4d reuses).
   - What the exit decision would do with the pair needs §6.6 and is added to `CompareOut` by 4d.
   - Send-to-gate (§6.5) is 4d's.
2. **Two migrations, not one.** `0006` (this plan) creates `recognitions` and `recognition_settings`.
   `0007` (4d) adds the session and detection columns of §6.9.
3. **Thresholds per field.** §6.3's read 0.70 and high 0.85 apply to the plate. Each other field gets
   its own pair, because the scores are not on one scale: a YOLO score of 0.6 is a clear car, and the
   body-type head refuses anything under 0.855. The starting values are in Task 1.
4. **Sharpness and brightness thresholds** come from 1,882 real train and validation plate regions of
   `ml/data/ocr`: the union of the character boxes, grown 8 % across and 12 % down; synthetic plates
   left out. Measured on 2026-11-26:

   | Measure | 1st pct | 5th pct | median | 95th pct | 99th pct |
   |---|---|---|---|---|---|
   | sharpness (variance of the Laplacian at 48 px height) | 487 | 768 | 2679 | — | — |
   | mean V (0–1) | 0.36 | 0.43 | 0.69 | — | — |
   | clipped fraction (V ≥ 250) | — | — | 0.019 | 0.33 | 0.39 |

   Warn thresholds sit near the 5th or 95th percentile. Fail thresholds sit beyond the data's range,
   chosen by judgement:

   | Check | Warn | Fail |
   |---|---|---|
   | sharpness | below 750 | below 300 |
   | dark | below 0.40 | below 0.25 |
   | overexposed | above 0.35 | above 0.60 |

5. **A rolled 2-line plate fails earlier** (4b follow-up 12). The tilt check fails above 15° on a
   2-line plate and above 20° on a 1-line plate, and warns above 10° on both. The OCR is not deskewed in
   4c.
6. **Appearance thresholds**, from SigLIP 2 embeddings of the 1,761 VTID2 images (2026-11-26):

   | Pairs | Count | 5th pct | median | 95th pct |
   |---|---|---|---|---|
   | near-duplicate (pHash within 6 bits; a proxy for the same vehicle) | 156 | 0.735 | 0.953 | — |
   | same body type, different images | 380,971 | — | 0.787 | 0.892 |
   | different body types | 1,168,553 | — | 0.654 | 0.748 |

   The thresholds are low 0.70 and high 0.90.
   - A similarity below 0.70 catches about 75 % of the pairs of different body types and flags about
     2 % of the near-duplicates.
   - 0.90 lies above 95 % of the pairs of the same body type.

   These are web and dataset images, so the values are to be recalibrated on labelled compare pairs.
7. **The truck rule** (§4.3, 4b follow-up 11). The vehicle detector's top label is `truck` unless the
   head says `pickup` or `van_minibus` with p ≥ 0.85. Otherwise the type is `truck`, with the
   detector's score as its confidence. No labelled truck set exists, so the rule is reported through
   the confusion matrix of Task 9, not tuned.
8. **Vehicle boxes are merged across classes** (4b follow-up 13), with IoU above 0.7 among `car`,
   `bus`, `truck` and `motorcycle`, before the five largest are kept. The highest-scoring box wins.
   `also_truck` records that a merged box said `truck`.
9. **OCR is unchanged.** 1-line reads are not guarded against extra edge characters (4b follow-up 2).
   The statistics split 1-line and 2-line, so real uploads show whether a guard is needed.
10. **Colour on close-ups** (4b follow-up 1). The colour level is capped at medium when the vehicle
    fills more than 85 % of the image, as it is for every motorbike (§4.4).
11. **The colour threshold grid search** waits until confirmed uploads exist, as in 4b (§16). It is
    not in 4c, because there is nothing to tune it on yet.
12. **Pseudo-labelled export boxes** (§6.10) use the character boxes stored in the analysis. They come
    from the model version recorded with the recognition, instead of a second detector run.
13. **No HEIC.** Browsers send JPEG from iPhone pickers, and `pillow-heif` would add native libraries
    to the image for little gain.
14. **`model_set`** is the first 12 hex digits of the SHA-256 of the sorted `role=version` lines of
    the manifest. Statistics filter by it, so a retrain shows its before and after.

## Review Focus

1. **A portrait phone photo with EXIF orientation 6.** The stored image, `analysis.image_width` and
   `analysis.image_height` are all rotated, so the boxes drawn on the page line up. Pinned by
   `test_db_upload_applies_exif_orientation` (Task 7).
2. **A photo with no vehicle and no plate (a landscape).**
   - The upload answers 201 with empty lists.
   - The page says "No vehicle or plate found".
   - The label form still allows "unusable image".

   Pinned by:
   - `test_judge_empty_analysis` (Task 6);
   - `test_db_upload_with_nothing_found` (Task 7);
   - `mainSubject` returning `null` (Task 11).
3. **An oversized or decompression-bomb image** answers 413, not 500, and stores no file. Pinned by
   `test_prepare_rejects_more_than_50_megapixels` and `test_db_upload_too_large_leaves_nothing`
   (Task 7).
4. **The recognizer is down or times out.** The upload answers 503 and names the reason, with no row
   and no file left behind. Pinned by `test_db_upload_recognizer_down_leaves_nothing` (Task 7).
5. **A true plate typed in display form or in lower case** ("59h1-609.19") is stored normalised and
   counts as an exact match. Pinned by `test_label_plate_is_normalised` (Task 1) and
   `test_stats_counts_a_typed_display_plate_as_exact` (Task 9).

---

### Task 1: The recognition contract

**Files:**
- Modify: `platform/shared/sp_schemas/sp_schemas/enums.py`, `platform/shared/sp_schemas/sp_schemas/__init__.py`
- Create: `platform/shared/sp_schemas/sp_schemas/recognition.py`
- Test: `platform/shared/sp_schemas/tests/test_recognition.py`

The plan and the spec's §16 entries are committed before Task 1 starts.

**Interfaces:**

Produces these enums in `enums.py`, exported from `sp_schemas` like the others:
- `QualityCheck`: `plate_width_px`, `plate_sharpness`, `plate_brightness`, `plate_tilt_deg`,
  `vehicle_truncated`, `vehicle_area_frac`, `image_short_side_px`.
- `CheckStatus`: `pass`, `warn`, `fail`.
- `ConfidenceLevel`: `high`, `medium`, `low`.
- `VehicleView`: `front`, `rear`, `side`, `unknown`.
- `AppearanceVerdict`: `match`, `uncertain`, `mismatch`, `unknown`.
- `RecognitionField`: `plate`, `vehicle_class`, `vehicle_type`, `color`.

Produces these models in `recognition.py`, all on `sp_schemas.api.APIModel`:
- `Box = tuple[float, float, float, float]`: x1, y1, x2, y2 in pixels.
- Measured by the recognizer:
  - `CharBoxOut(char: str, conf: float, box: Box)`: the box is in plate-crop pixels.
  - `PlateAnalysis`. The box is in full-resolution image pixels; `conf` is `read_plate`'s value, and
    0.0 when no characters are found. Fields:
    - `box: Box`, `det_conf: float`;
    - `raw: str | None`, `norm: str | None`, `display: str | None`, `line_type: PlateLineType | None`;
    - `conf: float`, `valid: bool`, `chars: list[CharBoxOut]`, `bg_class: PlateBgClass`;
    - `width_px: float`, `sharpness: float`, `mean_v: float`, `clipped_frac: float`,
      `tilt_deg: float | None`.
  - `BodyTypeScore(vehicle_type: VehicleType, p: float)`.
  - `VehicleAnalysis`. Fields:
    - `box: Box`, `det_conf: float`, `vehicle_class: VehicleClass`, `detector_label: str`,
      `also_truck: bool`;
    - `vehicle_type: VehicleType | None`, `type_conf: float | None`,
      `type_top3: list[BodyTypeScore]`;
    - `color: ColorName`, `color_hex: str`, `color_conf: float`;
    - `view: VehicleView`, `view_conf: float`;
    - `truncated: bool`, `area_frac: float`;
    - `plates: list[PlateAnalysis]`;
    - `embedding_b64: str | None = None`: base64 of 768 little-endian float32 values,
      L2-normalised.
  - `AnalyzeResult(image_width: int, image_height: int, working_scale: float, vehicles: list[VehicleAnalysis], standalone_plates: list[PlateAnalysis], models: dict[str, str], timings_ms: dict[str, float])`.
  - `RecognizerHealth(status: str, models: dict[str, str])`.
- Judged by the backend:
  - `QualityCheckResult(code: QualityCheck, status: CheckStatus, value: float | None, threshold: float | None, message: str)`.
  - `MeasuredConfidence(bucket_low: float, bucket_high: float, n: int, correct: int, ci_low: float | None, ci_high: float | None, enough: bool)`.
  - `FieldResult(field: RecognitionField, value: str | None, conf: float | None, level: ConfidenceLevel, reasons: list[str], measured: MeasuredConfidence | None = None)`.
  - `PlateJudgement(index: int, checks: list[QualityCheckResult], readable: bool)`.
  - `VehicleJudgement(index: int, checks: list[QualityCheckResult], plate: PlateJudgement | None, fields: list[FieldResult])`.
  - `StandalonePlateJudgement(plate: PlateJudgement, field: FieldResult)`.
- The label:
  - `RecognitionLabelIn(plate: str | None = None, line_type: PlateLineType | None = None, vehicle_class: VehicleClass | None = None, vehicle_type: VehicleType | None = None, color: ColorName | None = None, unusable: bool = False)`.
  - `RecognitionLabel(RecognitionLabelIn)` adds `labelled_by: str | None` and `labelled_at: datetime`.
- Results:
  - `RecognitionOut`. Fields:
    - `id: int`, `created_at: datetime`, `uploaded_by: str | None`, `image_url: str`,
      `original_name: str | None`, `model_set: str`;
    - `analysis: AnalyzeResult`, `image_checks: list[QualityCheckResult]`;
    - `vehicles: list[VehicleJudgement]`, `standalone: list[StandalonePlateJudgement]`;
    - `label: RecognitionLabel | None`.
  - `RecognitionSummary(id: int, created_at: datetime, uploaded_by: str | None, plate_display: str | None, plate_level: ConfidenceLevel | None, vehicle_class: VehicleClass | None, vehicle_type: VehicleType | None, color: ColorName | None, labelled: bool, unusable: bool, model_set: str)`.
- Comparison:
  - `CompareIn(a: int, b: int)`.
  - `CompareOut`. Fields:
    - `a: int`, `b: int`, `plate_a: str | None`, `plate_b: str | None`;
    - `plates_match: bool | None`, `class_agree: bool | None`, `type_agree: bool | None`,
      `color_compatible: bool | None`;
    - `similarity: float | None`, `view_a: VehicleView | None`, `view_b: VehicleView | None`;
    - `appearance: AppearanceVerdict`, `reasons: list[str]`.
- Statistics:
  - `FieldStats(field: RecognitionField, n: int, correct: int, accuracy: float | None, ci_low: float | None, ci_high: float | None)`.
  - `PlateLineStats(line_type: PlateLineType | None, n: int, exact: int, ci_low: float | None, ci_high: float | None, char_accuracy: float | None)`.
  - `BucketStats(field: RecognitionField, bucket_low: float, bucket_high: float, n: int, correct: int, accuracy: float | None, ci_low: float | None, ci_high: float | None)`.
  - `QualityStats(field: RecognitionField, code: QualityCheck, status: CheckStatus, n: int, correct: int, accuracy: float | None, ci_low: float | None, ci_high: float | None)`.
  - `ConfusionMatrix(field: RecognitionField, labels: list[str], counts: list[list[int]])`: rows are
    the truth, columns the prediction.
  - `ModelSetInfo(model_set: str, models: dict[str, str], n: int, first_at: datetime, last_at: datetime)`.
  - `RecognitionStats(n_confirmed: int, n_unusable: int, min_n: int, fields: list[FieldStats], plate: list[PlateLineStats], reliability: list[BucketStats], by_quality: list[QualityStats], confusion: list[ConfusionMatrix], model_sets: list[ModelSetInfo])`.
- `RecognitionSettings`, with these defaults (spec §6.3 and the decisions above):
  - Levels:
    - `plate_read=0.70`, `plate_high=0.85`;
    - `class_read=0.50`, `class_high=0.75`;
    - `type_read=0.85`, `type_high=0.95`;
    - `color_read=0.35`, `color_high=0.60`.
  - Plate quality:
    - `plate_width_warn_px=100`, `plate_width_fail_px=60`;
    - `sharpness_warn=750`, `sharpness_fail=300`;
    - `dark_warn=0.40`, `dark_fail=0.25`;
    - `overexposed_warn=0.35`, `overexposed_fail=0.60`;
    - `tilt_warn_deg=10`, `tilt_fail_deg=20`, `tilt_fail_deg_double=15`.
  - Vehicle and image:
    - `area_frac_warn=0.05`, `area_frac_fail=0.01`, `closeup_frac=0.85`;
    - `short_side_warn_px=480`, `short_side_fail_px=240`.
  - Appearance: `appearance_low=0.70`, `appearance_high=0.90`.
  - The unreadable streak (used by 4d): `streak_consecutive=3`, `streak_window=10`, `streak_share=0.5`.

`RecognitionLabelIn` validators:
- `plate` goes through `normalise_plate`. A non-empty string that normalises to `None` is refused with
  "Not a plate: '<value>'". A valid grammar is **not** required, because the truth may be an unusual
  plate.
- A `vehicle_type` whose `VEHICLE_TYPE_CLASS` names a class other than `vehicle_class` is refused.
- `vehicle_class == motorbike` with a `vehicle_type` other than `None` is refused (R2).

`RecognitionSettings` validators:
- Every `*_read <= *_high`.
- For measures where lower is worse (width, sharpness, dark, area fraction, short side): `*_fail <= *_warn`.
- `overexposed_warn <= overexposed_fail`.
- `tilt_warn_deg <= tilt_fail_deg_double <= tilt_fail_deg`.
- `appearance_low < appearance_high`.
- Probabilities and fractions in [0, 1].
- `1 <= streak_consecutive <= streak_window`.
- Each failure's message names both fields.

- [ ] **Step 1: Write the failing tests** in `test_recognition.py`:
  - `test_label_plate_is_normalised`: `RecognitionLabelIn(plate="59h1-609.19").plate == "59H160919"`.
  - `test_label_refuses_a_non_plate`: `"???"` raises `ValidationError` mentioning "Not a plate".
  - `test_label_refuses_a_type_from_the_other_class`: `vehicle_class="car", vehicle_type="scooter"`.
  - `test_label_refuses_a_motorbike_type`: `vehicle_class="motorbike", vehicle_type="scooter"` is refused (R2).
  - `test_label_unusable_needs_nothing_else`: `RecognitionLabelIn(unusable=True)` is valid.
  - `test_settings_defaults_match_the_spec`: checks the values listed above, for example `plate_read == 0.70`, `tilt_fail_deg_double == 15`.
  - `test_settings_refuse_read_above_high`, `test_settings_refuse_fail_above_warn_for_width`,
    `test_settings_refuse_tilt_order`: each `ValidationError` message names both fields.
  - `test_analyze_result_round_trips_json`: a hand-built `AnalyzeResult` with one vehicle, one plate
    and two `CharBoxOut` survives `model_validate_json(model_dump_json())`.
  - `test_new_enums_are_exported`: `from sp_schemas import QualityCheck, CheckStatus, ConfidenceLevel, VehicleView, AppearanceVerdict, RecognitionField`.
- [ ] **Step 2: Run:** `D:/SmartParkingLot/platform/.venv/Scripts/python.exe platform/check.py --only schemas-tests`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement** the enums and `recognition.py` as listed.
- [ ] **Step 4: Run** `--only schemas-tests,lint,contract`. Expected: PASS. Nothing in OpenAPI uses
  the shapes yet, so the contract gate shows no drift.
- [ ] **Step 5: Commit** `feat: the recognition contract (sp_schemas.recognition)`.

### Task 2: Quality measurements and the plate background

**Files:**
- Create: `platform/recognizer/spl_recognizer/quality.py`
- Test: `platform/recognizer/tests/test_quality.py`

**Interfaces:**
- Consumes: `spl_recognizer.colour.dominant_colour` and `plate_text.CharBox`.
- Produces:
  - `SHARPNESS_HEIGHT = 48`, `CLIPPED_V = 250`.
  - `plate_sharpness(crop_bgr: np.ndarray) -> float`: grey, resized with `INTER_AREA` to a height of
    48 px with the aspect kept, then the variance of `cv2.Laplacian(…, cv2.CV_64F)`. This is exactly
    how decision 4's numbers were measured.
  - `plate_brightness(crop_bgr: np.ndarray) -> tuple[float, float]`: (mean of HSV V / 255, fraction of
    pixels with V ≥ 250).
  - `plate_tilt_deg(rows: list[list[CharBox]]) -> float | None`:
    - a least-squares line through the character centres of every row with at least 3 characters;
    - the slope's angle in degrees, positive when the row descends to the right (image y points down);
    - the mean over those rows, weighted by their character counts;
    - `None` when no row has 3 characters.
  - `plate_bg_class(crop_bgr: np.ndarray) -> PlateBgClass`: the largest cluster of `dominant_colour`
    over the whole crop, named from its HSV with the hue in degrees:
    - `s < 0.25`: `white` when `v >= 0.55`, else `other`;
    - otherwise `red` when `h < 15` or `h >= 340`;
    - `yellow` when `35 <= h < 70`;
    - `blue` when `190 <= h < 260`;
    - `other` otherwise, and `other` when `dominant_colour` returns `None`.
  - `vehicle_truncated(box: Box, width: int, height: int, margin_px: float = 2.0) -> bool`.
  - `area_fraction(box: Box, width: int, height: int) -> float`.

- [ ] **Step 1: Write the failing tests:**
  - `test_sharpness_drops_with_blur`: a synthetic crop of black text on white, drawn with
    `cv2.putText`, against the same crop after `GaussianBlur((9, 9), 0)`. The blurred value is under
    a quarter of the sharp one.
  - `test_sharpness_is_scale_invariant_enough`: the same crop at 2× and 1× gives values within a
    factor of 1.5.
  - `test_brightness_of_a_dark_and_a_glared_crop`: all-30 gives mean_v ≈ 0.118 and clipped 0.0; with
    half the pixels at 255, clipped ≈ 0.5.
  - `test_tilt_of_a_level_and_a_rolled_row`: 5 boxes on a level row give 0.0. The same boxes, rolled
    15° about their centre, give 15 ± 0.5.
  - `test_tilt_needs_three_characters`: two boxes give `None`.
  - `test_plate_background_classes`: synthetic 200×60 plates with text in the contrasting colour:
    - white background, black text → `white`;
    - yellow (BGR 0, 210, 240) → `yellow`;
    - blue (BGR 160, 60, 0) with white text → `blue`;
    - red (BGR 30, 30, 200) with white text → `red`;
    - mid-grey → `other`.
  - `test_truncated_and_area_fraction`:
    - a box touching x = 0 is truncated, while one 5 px inside is not;
    - a box of half the width and half the height has an area fraction of 0.25.
- [ ] **Step 2: Run** `--only recognizer-tests`. Expected: FAIL.
- [ ] **Step 3: Implement** `quality.py`.
- [ ] **Step 4: Run** `--only recognizer-tests,lint`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: plate and vehicle quality measurements, and the plate background class`.

### Task 3: The pipeline for one image

**Files:**
- Create: `platform/recognizer/spl_recognizer/pipeline.py`
- Create: `platform/recognizer/tests/fixtures/synthetic_plate_2line.png` and
  `synthetic_plate_1line.png`, rendered once with `ml/spl_ml/datasets/synthetic_plates.render_plate`
  in `ml/.venv`:
  - norms `59F123456` (2-line motorbike layout) and `51K12345` (1-line);
  - `random.Random(7)`;
  - pasted on a white 640×480 canvas with a 40 px margin.

  A `fixtures/README.md` says how they were made and that they are synthetic.
- Modify: `platform/recognizer/pyproject.toml`: register the `models` pytest marker.
- Create: `platform/recognizer/tests/conftest.py`: `models_dir()` reads `MODELS_DIR`, defaulting to
  `<package>/models`. The fixture `models` loads `Models` once per session and skips with "model files
  absent: set MODELS_DIR" when any file is missing.
- Test: `platform/recognizer/tests/test_pipeline.py`

**Interfaces:**
- Consumes:
  - `spl_recognizer.manifest` (`load_manifest`, `verify`);
  - `preprocess` (`letterbox`, `nms_detections`, `plate_detections`, `encoder_pixels`);
  - `heads` (`head_probabilities`, `zero_shot_logits`);
  - `plate_text` (`CharBox`, `dedupe`, `group_rows`, `read_plate`);
  - `colour.read_colour`;
  - Task 2's `quality`;
  - Task 1's shapes.
- Produces:
  - Constants:
    - `REQUIRED_ROLES` (the six roles of 4b follow-up 5);
    - `WORKING_LONG_SIDE = 1920`, `MAX_VEHICLES = 5`;
    - `PLATE_SCORE_MIN = 0.25`, `PLATE_GROW = 0.10`;
    - `MERGE_IOU = 0.7`, `TRUCK_KEEP_P = 0.85`, `VIEW_MIN_P = 0.5`;
    - `KEPT_LABELS = {"car": CAR, "bus": CAR, "truck": CAR, "motorcycle": MOTORBIKE}`.
  - `class ModelsError(RuntimeError)`, whose message lists every problem, and `class ImageError(ValueError)`.
  - `@dataclass class Models(manifest, sessions: dict[str, ort.InferenceSession], head: dict, text: dict, versions: dict[str, str])`
    with `@classmethod load(cls, models_dir: Path) -> Models`. It refuses:
    - a missing `manifest.json`;
    - any of `REQUIRED_ROLES` absent from the manifest;
    - any `verify()` problem.
  - `@dataclass(frozen=True) class Detection(box: Box, score: float, label: str)`.
  - `@dataclass(frozen=True) class VehicleBox(box: Box, score: float, label: str, also_truck: bool)`.
  - `merge_vehicles(dets: list[Detection]) -> list[VehicleBox]`:
    - keeps only `KEPT_LABELS`;
    - runs class-agnostic greedy suppression by score at IoU > `MERGE_IOU`, setting `also_truck` when a
      suppressed or kept box is `truck`;
    - then keeps the `MAX_VEHICLES` largest by area × score, largest first.
  - `owner_of(plate_box: Box, vehicles: list[VehicleBox], grow: float = PLATE_GROW) -> int | None`:
    the first vehicle, in order, whose box grown by `grow` of its width and height (half on each side)
    contains the whole plate box.
  - `body_type(probs: np.ndarray, classes: list[str], other_threshold: float, label: str, det_score: float) -> tuple[VehicleType, float, list[BodyTypeScore]]`:
    - the top three are always the head's;
    - the truck rule is decision 7;
    - otherwise `other` when the top p is below `other_threshold`, else the top class, with the top p
      as the confidence.
  - `view_of(logits: np.ndarray, labels: list[str]) -> tuple[VehicleView, float]`: the softmax's top
    label, or `unknown` when its p is below `VIEW_MIN_P`.
  - `read_crop(models: Models, crop_bgr: np.ndarray) -> tuple[PlateRead | None, list[CharBox], list[list[CharBox]]]`:
    the character detector, then `dedupe`, `group_rows` and `read_plate`.
  - `analyze(models: Models, data: bytes) -> AnalyzeResult`, following spec §5.3:
    1. Decode with Pillow and apply `ImageOps.exif_transpose`. Anything that is not an image raises
       `ImageError`.
    2. Make a working copy at most 1920 px on the long side.
    3. Run the vehicle and plate detectors on the working copy and scale their boxes to full
       resolution.
    4. Run OCR and the plate measurements on the full-resolution plate crop. Tilt comes from
       `group_rows`.
    5. Run the encoder on the full-resolution vehicle crop. The L2-normalised embedding feeds the head,
       the view logits and `embedding_b64`.
    6. Run `read_colour` on the working copy, with the main plate's box scaled into it.
    7. Record `timings_ms` with keys `decode`, `vehicles`, `plates`, `ocr`, `encoder`, `colour` and
       `total`, and set `models = versions`.

- [ ] **Step 1: Write the failing tests:**
  - `test_models_load_refuses_a_missing_role`: a temporary manifest copied from the committed one with
    `zero_shot_text` deleted. The `ModelsError` names `zero_shot_text`.
  - `test_models_load_refuses_an_empty_manifest`: `{"schema_version": 1, "models": {}}`. The error
    names all six roles.
  - `test_merge_vehicles_keeps_one_box_per_vehicle`: `car` 0.8 and `truck` 0.6 at IoU 0.9 give one
    `car` box with `also_truck=True`.
  - `test_merge_vehicles_drops_other_labels_and_keeps_five_largest`: seven separated cars plus a
    `person`.
  - `test_owner_of_uses_the_grown_box`: a plate sticking 4 % out of the bottom edge belongs to the
    vehicle. One 20 % out belongs to none.
  - `test_truck_rule`:
    - `truck` with head `pickup` 0.90 gives `pickup`;
    - `truck` with `pickup` 0.80 gives `truck`, whose confidence is the detector score;
    - `car` with `sedan` 0.80 and an `other_threshold` of 0.855 gives `other`.
  - `test_view_of_unknown_below_half`.
  - `@pytest.mark.models test_read_crop_reads_the_synthetic_plates`: both fixtures, cropped to their
    plate rectangle, read `59F123456` and `51K12345`.
  - `@pytest.mark.models test_analyze_returns_a_complete_result`: a 2-line fixture image gives an
    `AnalyzeResult` with all seven timing keys, the six model versions, and `image_width == 640`.
  - `@pytest.mark.models test_analyze_applies_exif_orientation`: the fixture saved as a JPEG with
    EXIF Orientation 6 gives `image_width == 480` and `image_height == 640`.
  - `test_analyze_refuses_bytes_that_are_not_an_image` raises `ImageError`. It needs no models: the
    image is decoded before any model runs.
- [ ] **Step 2: Run** `--only recognizer-tests`, then the model tests in `ml/.venv`:
  `MODELS_DIR=D:/SmartParkingLot/platform/recognizer/models PYTHONPATH="platform/recognizer;platform/shared/sp_schemas" D:/SmartParkingLot/ml/.venv/Scripts/python.exe -m pytest platform/recognizer/tests -q -p no:cacheprovider`.
  Expected: FAIL.
- [ ] **Step 3: Implement** `pipeline.py`. Install onnxruntime in the host venv:
  `D:/SmartParkingLot/platform/.venv/Scripts/python.exe -m pip install "onnxruntime>=1.20"`.
- [ ] **Step 4: Run** both commands of Step 2. Expected: PASS, with no model test skipped in
  `ml/.venv`.
- [ ] **Step 5: Commit** `feat: the recognizer pipeline for one image`.

### Task 4: The recognizer service, its image and its gate

**Files:**
- Create: `platform/recognizer/spl_recognizer/service.py`, `platform/recognizer/Dockerfile`, `platform/recognizer/README.md`
- Modify: `platform/recognizer/pyproject.toml`:
  - extra `service = ["fastapi>=0.115", "uvicorn[standard]>=0.32", "python-multipart>=0.0.17"]`;
  - `httpx>=0.28` in `dev`.
- Modify: `platform/docker-compose.yml`:
  - service `recognizer`: build context `.`, dockerfile `recognizer/Dockerfile`, `restart: unless-stopped`;
  - volume `./recognizer/models:/models:ro`, environment `MODELS_DIR: /models`, no `ports`;
  - healthcheck on `/health`;
  - backend `environment` gains `RECOGNIZER_URL: http://recognizer:8000`;
  - **no** `depends_on` from the backend, because the platform works without the recognizer (§6.2).
- Modify: `platform/check.py`: `RECOGNIZER_MODULES` adds `"onnxruntime", "fastapi", "multipart", "httpx"`.
- Modify: `.github/workflows/contract.yml`: the recognizer job installs `"./platform/recognizer[dev,onnx,service]"`.
- Test: `platform/recognizer/tests/test_service.py`

**Interfaces:**
- Consumes: Task 3's `Models`, `analyze`, `ImageError` and `ModelsError`.
- Produces:
  - `MAX_UPLOAD_BYTES = 25 * 1024 * 1024`.
  - `create_app(models_dir: Path | None = None, analyze_fn: Callable[[bytes], AnalyzeResult] | None = None) -> FastAPI`:
    - with `analyze_fn`, models are not loaded, which is how the tests run;
    - otherwise the lifespan runs `Models.load(models_dir or Path(os.environ.get("MODELS_DIR", "/models")))`,
      and a `ModelsError` is logged and re-raised, so the container exits and names the missing files;
    - run with `uvicorn spl_recognizer.service:create_app --factory --host 0.0.0.0 --port 8000`.
  - `POST /v1/analyze`, multipart field `image`:
    - more than `MAX_UPLOAD_BYTES` → 413 "Image is larger than 25 MB";
    - `ImageError` → 422 "Not a readable JPEG, PNG or WebP image";
    - otherwise `AnalyzeResult`.

    It runs in a worker thread under an `anyio.CapacityLimiter(1)`, so one image is analysed at a time
    and memory stays bounded.
  - `GET /health` → `RecognizerHealth(status="ok", models=versions)`.
  - Dockerfile:
    - `python:3.12-slim`, context `platform/`;
    - installs `shared/sp_schemas`, then `recognizer[onnx,service]`;
    - `HEALTHCHECK` with `python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"`;
    - `CMD` as above;
    - no model files baked in.
  - README: what the service does, the models it needs (rebuilt by `ml/`, step 7 of `ml/README.md`),
    the API, and how to run its tests with and without models.

- [ ] **Step 1: Write the failing tests** with `fastapi.testclient.TestClient(create_app(analyze_fn=stub))`:
  - `test_analyze_returns_the_result`;
  - `test_analyze_refuses_more_than_25_mb` (413);
  - `test_analyze_refuses_a_non_image` (422; the stub raises `ImageError`);
  - `test_health_lists_model_versions`, where the stub app's versions are `{}`;
  - `test_startup_fails_without_models`: `TestClient(create_app(models_dir=tmp_path))` raises
    `ModelsError` on enter.
- [ ] **Step 2: Run** `--only recognizer-tests`. Expected: FAIL.
- [ ] **Step 3: Implement** the service, the Dockerfile, the README, the compose service and the
  gate and CI changes.
- [ ] **Step 4: Run:**
  - `--only recognizer-tests,lint`;
  - `docker build -f D:/SmartParkingLot/.claude/worktrees/vehicle-recognition-4c/platform/recognizer/Dockerfile -t spl-4c-recognizer D:/SmartParkingLot/.claude/worktrees/vehicle-recognition-4c/platform`;
  - `docker run --rm -v D:/SmartParkingLot/platform/recognizer/models:/models:ro spl-4c-recognizer python -c "from pathlib import Path; from spl_recognizer.pipeline import Models; print(sorted(Models.load(Path('/models')).versions))"`.

  Expected: PASS, then the six role names. Remove the image afterwards with `docker image rm spl-4c-recognizer`.
- [ ] **Step 5: Commit** `feat: the recognizer service, its image and compose entry`.

### Task 5: Migration 0006 and the recognition tables

**Files:**
- Create: `platform/backend/alembic/versions/0006_recognitions.py`, `platform/backend/app/models/recognition.py`
- Modify: `platform/backend/app/models/__init__.py` (exports), `platform/backend/app/config.py`
- Modify: `platform/backend/tests/test_migration_matches_models.py`
- Test: `platform/backend/tests/test_db_recognition_migration.py`

**Interfaces:**
- `config.Settings` gains `recognizer_url: str = "http://recognizer:8000"` and `recognizer_timeout_s: float = 30.0`.
- `Recognition` (table `recognitions`), using `enum_column` and `TZDateTime` like `core.py`:
  - `id` is an integer primary key.
  - What was uploaded:
    - `created_at`, not null, indexed;
    - `uploaded_by`, FK `users.id`, `ON DELETE SET NULL`;
    - `image_ref` String(512), not null;
    - `original_name` String(255);
    - `model_set` String(16), not null, indexed;
    - `analysis` JSONB, not null;
    - `embeddings` LargeBinary: the vehicles' float32 vectors in order, 3,072 bytes each.
  - The main vehicle, denormalised: `plate_norm` String(16), `plate_conf` Float,
    `vehicle_class` VehicleClass, `vehicle_type` VehicleType, `color` ColorName.
  - The label:
    - `label_plate` String(16), `label_line_type` PlateLineType, `label_class` VehicleClass,
      `label_type` VehicleType, `label_color` ColorName;
    - `label_unusable` Boolean, not null, server default false;
    - `labelled_by`, FK `users.id`, `ON DELETE SET NULL`;
    - `labelled_at`, indexed.
- `RecognitionSettingsRow` (table `recognition_settings`):
  - `id` Integer primary key, with `CHECK (id = 1)`;
  - `values` JSONB, not null;
  - `updated_at`, not null;
  - `updated_by`, FK `users.id`, `ON DELETE SET NULL`.

  No row means the defaults.
- Migration `0006` (revises `0005`): two `op.create_table` calls and their indexes. `downgrade` drops
  them.

- [ ] **Step 1: Write the failing tests:**
  - In `test_migration_matches_models.py`, add `0006_recognitions.py` to `LATER_CREATE_TABLE_MIGRATIONS`
    and add `test_migration_0006_creates_the_recognition_tables`: exactly the two tables, with the
    columns above.
  - `@pytest.mark.db test_migration_0006_round_trip`: `alembic downgrade 0005`, then `upgrade head`, on
    `spl_pytest` through `db_harness`'s environment. The tables are gone after the downgrade and back
    after the upgrade.
- [ ] **Step 2: Run** `--only backend-tests` and `--only db`. Expected: FAIL.
- [ ] **Step 3: Implement** the models, the migration and the config fields.
- [ ] **Step 4: Run** `--only backend-tests,lint` and `--only db`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: migration 0006, the recognitions and recognition settings tables`.

### Task 6: Judging a result

**Files:**
- Create: `platform/backend/app/services/recognition_rules.py`
- Test: `platform/backend/tests/test_recognition_rules.py`

**Interfaces:**
- Consumes: Task 1's shapes, and `sp_schemas.plate` (`is_valid_plate`, `plates_match`).
- Produces (all pure):
  - `check_plate(plate: PlateAnalysis, s: RecognitionSettings) -> list[QualityCheckResult]`: width,
    sharpness, brightness and (when `tilt_deg` is not `None`) tilt, in that order. Brightness is one
    check:
    - its status is the worse of dark (`mean_v` against `dark_*`, lower is worse) and overexposed
      (`clipped_frac` against `overexposed_*`, higher is worse);
    - on a tie dark wins, and its `value` and `threshold` are the losing side's.

    Tilt compares `abs(tilt_deg)` with `tilt_warn_deg`, and with `tilt_fail_deg_double` on a `double`
    plate or `tilt_fail_deg` otherwise.
  - `check_vehicle(v: VehicleAnalysis, s) -> list[QualityCheckResult]`:
    - `vehicle_truncated`: `warn` when truncated, never `fail`; the value is 1.0 or 0.0;
    - `vehicle_area_frac`: `fail` below `area_frac_fail`; `warn` below `area_frac_warn` or above
      `closeup_frac`.
  - `check_image(width: int, height: int, s) -> list[QualityCheckResult]`: `image_short_side_px`.
  - The messages are exact, with `{v}` the value and `{t}` the threshold:

    | Check | Status | Message |
    |---|---|---|
    | width | warn or fail | `Plate is {v:.0f} px wide; at least {warn:.0f} px reads reliably.` |
    | width | pass | `Plate is {v:.0f} px wide.` |
    | sharpness | warn or fail | `Plate looks blurred (sharpness {v:.0f}; {warn:.0f} or more is sharp).` |
    | sharpness | pass | `Plate is sharp (sharpness {v:.0f}).` |
    | brightness | dark | `Plate is too dark (brightness {v:.2f}; {dark_warn:.2f} or more reads well).` |
    | brightness | overexposed | `{v:.0%} of the plate is blown out by glare ({overexposed_warn:.0%} or less reads well).` |
    | brightness | pass | `Plate brightness is fine ({mean_v:.2f}).` |
    | tilt | warn or fail | `Plate rows are tilted {abs:.0f}°; up to {tilt_warn_deg:.0f}° reads reliably.` |
    | tilt | pass | `Plate rows are level ({abs:.0f}°).` |
    | truncated | warn | `The vehicle is cut off by the image edge.` |
    | truncated | pass | `The whole vehicle is in the picture.` |
    | area | small | `The vehicle fills {v:.0%} of the image; {area_frac_warn:.0%} or more is reliable.` |
    | area | close-up | `The vehicle fills {v:.0%} of the image; colour is less reliable on close-ups.` |
    | area | pass | `The vehicle fills {v:.0%} of the image.` |
    | short side | warn or fail | `The image is {v:.0f} px on its short side; {short_side_warn_px:.0f} px or more is reliable.` |
    | short side | pass | `The image is {v:.0f} px on its short side.` |
  - `plate_readable(plate: PlateAnalysis | None, checks: list[QualityCheckResult], s) -> bool` (§6.3):
    - a plate exists;
    - `is_valid_plate(plate.norm)` holds;
    - `conf >= plate_read`;
    - no plate check is `fail`.
  - `field_level(conf: float | None, read: float, high: float, failed: list[QualityCheckResult], invalid_reason: str | None = None, cap_reason: str | None = None) -> tuple[ConfidenceLevel, list[str]]`:
    - **low**: `conf is None`, `conf < read`, an `invalid_reason`, or any failed check;
    - **high**: `conf >= high`, with no failed check and no cap;
    - **medium** otherwise.

    The reasons are the failed checks' messages and the given reasons. For a low or medium level they
    also include `Confidence {conf:.2f} is below {read|high:.2f}.`.
  - `judge(analysis: AnalyzeResult, s) -> tuple[list[QualityCheckResult], list[VehicleJudgement], list[StandalonePlateJudgement]]`:
    - The main plate of a vehicle or of the standalone list is its highest `det_conf` plate.
    - Each vehicle's fields, in this order:
      - `vehicle_class`, judged on `det_conf` with the vehicle and image failures;
      - `vehicle_type`, for cars only, with value `other` →
        `invalid_reason="No body type reached the classifier's threshold."`;
      - `color`, capped:
        - for a motorbike, with `"Motorbike colour is capped at medium until labelled data calibrates it."`;
        - when `area_frac > closeup_frac`, with `"The vehicle fills the frame; white balance can grey a close-up."`;
      - `plate`:
        - with no plate, value `None` and level low with `"No plate found."`;
        - an invalid grammar gives `"Plate does not follow the Vietnamese plate grammar."`;
        - the failures are the plate checks.
    - The value of the plate field is `display`. The others are the enum values.
  - `wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float] | None`: `None` when `n == 0`.
  - `BUCKETS = ((0.0, 0.5), (0.5, 0.7), (0.7, 0.85), (0.85, 0.95), (0.95, 1.0))`.
    `bucket_of(conf: float) -> tuple[float, float]` is lower-inclusive, and the last bucket includes
    1.0.
  - `char_accuracy(pred: str | None, truth: str) -> float`: `max(0, 1 - levenshtein(pred or "", truth) / len(truth))`.
  - `colours_compatible(a: ColorName, b: ColorName) -> bool`: equal, or one of white–silver,
    silver–grey or grey–black, in either order.
  - `appearance_verdict(similarity: float | None, view_a: VehicleView, view_b: VehicleView, colour_ok: bool, type_agree: bool | None, s) -> AppearanceVerdict` (§6.7), checked in order:
    1. `similarity is None` → `unknown`.
    2. Not `colour_ok` and `type_agree is False` → `mismatch`.
    3. Both views known and different: `match` when `colour_ok` and `type_agree is not False`,
       otherwise `uncertain`.
    4. `similarity < appearance_low` → `mismatch`.
    5. `similarity >= appearance_high` and `colour_ok` → `match`.
    6. Otherwise `uncertain`.

- [ ] **Step 1: Write the failing tests** as tables, one row per case:
  - `test_plate_width_check`: 120 → pass, 80 → warn, 50 → fail.
  - `test_tilt_fails_earlier_on_two_lines`: 17° on `double` → fail, 17° on `single` → warn.
  - `test_brightness_takes_the_worse_side`.
  - `test_brightness_messages`: the exact sentences above for one dark and one glared plate.
  - `test_area_fraction_close_up_warns`.
  - `test_field_level_rows`: every branch of `field_level`.
  - `test_plate_readable_rows`: valid with conf 0.71 → readable; 0.69 → not; invalid grammar → not;
    a failed check → not; `None` → not.
  - `test_judge_caps_motorbike_colour`.
  - `test_judge_caps_close_up_colour`.
  - `test_judge_other_body_type_is_low`.
  - `test_judge_empty_analysis`: no vehicles and no plates give an image check and empty lists.
  - `test_wilson_known_values`:
    - `wilson(157, 165)` rounds to (0.907, 0.975), the numbers of the 4b report;
    - `wilson(0, 0) is None`;
    - `wilson(20, 20)[1] == 1.0`.
  - `test_bucket_edges`: 0.5 → (0.5, 0.7), 1.0 → (0.95, 1.0), 0.0 → (0.0, 0.5).
  - `test_char_accuracy`: `("51K12345", "51K12345")` → 1.0; `(None, "51K12345")` → 0.0;
    `("51K1234", "51K12345")` → 0.875.
  - `test_colours_compatible_rows`.
  - `test_appearance_verdict_rows`: every row of §6.7, including the view rule.
- [ ] **Step 2: Run** `--only backend-tests`. Expected: FAIL.
- [ ] **Step 3: Implement** `recognition_rules.py`.
- [ ] **Step 4: Run** `--only backend-tests,lint`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: judging a recognition - quality checks, levels, readability, Wilson`.

### Task 7: Upload, history, one result and its image

**Files:**
- Create:
  - `platform/backend/app/services/recognizer_client.py`
  - `platform/backend/app/services/recognition_images.py`
  - `platform/backend/app/services/recognition_store.py`
  - `platform/backend/app/api/v1/recognitions.py`
- Modify: `platform/backend/app/main.py`:
  - include the router;
  - replace the `/media` mount with `MediaFiles(StaticFiles)`, whose `get_response` answers 404 for any
    path whose first segment is `recognitions`.
- Create: `platform/backend/tests/recognition_fixtures.py`: `analysis(**overrides) -> AnalyzeResult`
  builds a valid car with one valid plate, plus `empty_analysis()`.
- Test:
  - `platform/backend/tests/test_recognition_images.py`
  - `platform/backend/tests/test_db_recognitions_api.py`
- Modify: `platform/frontend/src/types/api.d.ts` (regenerated).

**Interfaces:**
- `recognizer_client`:
  - `class RecognizerUnavailable(Exception)`, whose message is the plain reason;
  - `async def analyze(jpeg: bytes, filename: str) -> AnalyzeResult`: posts multipart `image` to
    `{recognizer_url}/v1/analyze` with `recognizer_timeout_s`.

  A connection error, a timeout, a 5xx or a body that does not validate raises
  `RecognizerUnavailable("Recognizer is not reachable: …")` or `"Recognizer failed: …"`. A 413 or 422
  from the recognizer becomes `UploadRejected` with the same status and detail.
- `recognition_images`:
  - `MAX_UPLOAD_BYTES = 15 * 1024 * 1024`, `MAX_PIXELS = 50_000_000`, `FORMATS = {"JPEG", "PNG", "WEBP"}`.
  - `class UploadRejected(Exception)`, with `status: int` and `detail: str`.
  - `@dataclass PreparedImage(jpeg: bytes, width: int, height: int)`.
  - `prepare(data: bytes) -> PreparedImage`. It refuses, in order:
    - empty → 422 "The file is empty";
    - over `MAX_UPLOAD_BYTES` → 413 "Image is larger than 15 MB";
    - not decodable, or a format outside `FORMATS` → 415 "Only JPEG, PNG and WebP images are accepted";
    - `Image.DecompressionBombError`, or width × height over `MAX_PIXELS` → 413 "Image is larger
      than 50 megapixels".

    Then it applies `exif_transpose`, converts to RGB and saves a JPEG at quality 92 with no `exif`
    argument.
  - `store(jpeg: bytes, media_dir: Path, now: datetime) -> str`: writes
    `recognitions/YYYY/MM/<uuid7>.jpg` and returns that relative reference.
  - `path_of(ref: str, media_dir: Path) -> Path`: refuses a reference outside `recognitions/` with
    `ValueError`.
- `recognition_store`:
  - `model_set_of(models: dict[str, str]) -> str` (decision 14).
  - `split_embeddings(result: AnalyzeResult) -> tuple[AnalyzeResult, bytes | None]`: a copy with every
    `embedding_b64 = None`, and the decoded vectors concatenated.
  - `embedding_at(blob: bytes | None, index: int) -> list[float] | None`, using `struct.unpack('<768f', …)`.
    No NumPy in the backend.
  - `main_fields(result) -> dict`: the denormalised main-vehicle columns.
  - `to_out(row: Recognition, s: RecognitionSettings, measured: Callable | None = None) -> RecognitionOut`:
    judges under `s`; `image_url = f"/api/v1/recognitions/{row.id}/image"`.
  - `to_summary(row, s) -> RecognitionSummary`.
- Routes, all on `APIRouter(prefix="/api/v1", tags=["recognition"])`. Declare `stats` and `compare`,
  which arrive in Task 9, **before** `/{recognition_id}`.
  - `POST /recognitions`, operators, multipart `image: UploadFile`, answers 201 `RecognitionOut`:
    1. `prepare`.
    2. `store`.
    3. `analyze`. On any exception the stored file is deleted before re-raising, and
       `RecognizerUnavailable` → 503 with its message.
    4. Insert the row, committed with no audit entry: an upload is not a privileged change.
  - `GET /recognitions`, viewers, answers `Page[RecognitionSummary]`. Filters:
    `labelled: bool | None`, `level: ConfidenceLevel | None` (the main plate field's level),
    `vehicle_class`, `date_from`, `date_to`, `model_set`, plus `page` and `page_size` as in
    `sessions.py`.
    - Newest first.
    - `level` is filtered in Python after the SQL filters, because a level depends on the current
      settings. The page is cut after that filter.
  - `GET /recognitions/{recognition_id}`, viewers: `RecognitionOut`, or 404.
  - `GET /recognitions/{recognition_id}/image`, viewers: a `FileResponse` of type `image/jpeg`, or 404.
  - Until Task 8 exists, settings come from `RecognitionSettings()`. Task 8 swaps in the stored row.

- [ ] **Step 1: Write the failing tests.**

  `test_recognition_images.py` (no database):
  - `test_prepare_strips_exif_and_applies_orientation`: a 40×20 JPEG with Orientation 6 and a GPS tag
    becomes 20×40 with no EXIF.
  - `test_prepare_refuses_gif` (415).
  - `test_prepare_refuses_more_than_15_mb` (413).
  - `test_prepare_rejects_more_than_50_megapixels`: an 8000×7000 one-colour PNG gives 413.
  - `test_store_and_path_of`: `path_of("../x.jpg", …)` raises.
  - `test_split_embeddings_round_trip`.
  - `test_media_files_refuse_recognitions`: `TestClient` on a tiny app with `MediaFiles` gives 404
    for `/media/recognitions/2026/11/x.jpg`, and 200 for another file.

  `test_db_recognitions_api.py`, `db`-marked, with `recognizer_client.analyze` monkeypatched to an
  async stub:
  - `test_db_upload_stores_and_judges`: 201; the file exists under `MEDIA_DIR`; the plate field's
    level is `high`; every `embedding_b64` in the response is `null`.
  - `test_db_upload_applies_exif_orientation`: the file sent to the stub is 20×40.
  - `test_db_upload_with_nothing_found`: the stub returns `empty_analysis()`, giving 201 with empty
    `vehicles` and `standalone`.
  - `test_db_upload_too_large_leaves_nothing` (413; no row, no file).
  - `test_db_upload_recognizer_down_leaves_nothing`: the stub raises `RecognizerUnavailable`, giving
    503 with the reason, and no row or file.
  - `test_db_viewer_cannot_upload` (403).
  - `test_db_history_filters_and_pages`: three rows, filtered by `labelled=false` and `level=low`.
  - `test_db_image_needs_auth` (401 without a token, 200 with one).
- [ ] **Step 2: Run** `--only backend-tests` and `--only db`. Expected: FAIL.
- [ ] **Step 3: Implement.** Regenerate `api.d.ts`.
- [ ] **Step 4: Run** `--fast` and `--only db`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: upload a photo - stored without EXIF, analysed, judged, listed`.

### Task 8: Labels and recognition settings

**Files:**
- Create: `platform/backend/app/services/recognition_settings.py`
- Modify: `platform/backend/app/api/v1/recognitions.py`
- Test: `platform/backend/tests/test_db_recognition_labels.py`
- Modify: `platform/frontend/src/types/api.d.ts` (regenerated).

**Interfaces:**
- `async load(session) -> RecognitionSettings`: the stored row validated, or the defaults.
- `async save(session, values: RecognitionSettings, user: User) -> RecognitionSettings`: an upsert of
  row 1.
- Every route that judges uses `load`.
- Routes:
  - `PATCH /recognitions/{id}/label`, operators, body `RecognitionLabelIn`, answers `RecognitionOut`.
    - It writes the label columns, `labelled_by` and `labelled_at = now`.
    - It records `audit(session, user, "recognition.label", "recognition", id, detail={"before": <old label or None>, "after": <new label>}, request=request)`.
    - Labelling again replaces the label, and the audit entry keeps the history.
  - `GET /settings/recognition`, operators, answers `RecognitionSettings`.
  - `PUT /settings/recognition`, admins: the body is `RecognitionSettings`, and an invalid body
    answers 422 with the validator's message.
    - It saves and records `audit(…, "settings.recognition", "recognition_settings", "1", detail={"changed": {field: [old, new], …}})`.
    - It answers the saved settings.

- [ ] **Step 1: Write the failing `db` tests:**
  - `test_db_label_confirms_and_audits`: the audit row has `before` null and an `after` with
    `plate == "59H160919"` when `"59h1-609.19"` was sent.
  - `test_db_relabel_keeps_history`: two audit rows.
  - `test_db_viewer_cannot_label` (403).
  - `test_db_label_unknown_recognition` (404).
  - `test_db_settings_default_then_saved`: GET gives the defaults; an admin PUT with `plate_read=0.6`;
    GET gives 0.6; the audit detail is `{"changed": {"plate_read": [0.7, 0.6]}}`.
  - `test_db_operator_cannot_put_settings` (403).
  - `test_db_put_refuses_read_above_high` (422).
  - `test_db_new_settings_rejudge_old_results`: a stored result with plate conf 0.80 is `medium` under
    the defaults and `high` after `plate_high=0.79`.
- [ ] **Step 2: Run** `--only db`. Expected: FAIL.
- [ ] **Step 3: Implement.** Regenerate `api.d.ts`.
- [ ] **Step 4: Run** `--fast` and `--only db`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: confirm or correct a recognition, and its editable thresholds`.

### Task 9: Measured confidence, statistics and compare

**Files:**
- Create: `platform/backend/app/services/recognition_stats.py`
- Modify: `platform/backend/app/api/v1/recognitions.py`, `platform/backend/app/services/recognition_store.py`
- Test:
  - `platform/backend/tests/test_recognition_stats.py` (pure)
  - `platform/backend/tests/test_db_recognition_stats.py`
- Modify: `platform/frontend/src/types/api.d.ts` (regenerated).

**Interfaces:**
- `@dataclass(frozen=True) Outcome(field: RecognitionField, predicted: str | None, truth: str | None, correct: bool, conf: float, statuses: dict[QualityCheck, CheckStatus], line_type: PlateLineType | None, char_accuracy: float | None)`.
- `outcomes(analysis: AnalyzeResult, label: RecognitionLabel, s) -> list[Outcome]`. It covers usable
  labels only, with one outcome per field the label states. The rules for each field:
  - **plate**:
    - `predicted` is the main plate's `norm`, from the main vehicle or else the first standalone plate;
    - `truth = label.plate`, where `None` means the label says no plate is visible;
    - `correct` is exact equality;
    - `conf` is the plate's `conf`, or 0.0 when no plate was predicted;
    - `line_type` and `char_accuracy` come from the label's `line_type` and `char_accuracy` (Task 6),
      when the truth exists;
    - `statuses` are the main plate's checks.
  - **vehicle_class**: the main vehicle's class, or `None`; `conf` is `det_conf` or 0.0; `statuses`
    are the vehicle and image checks.
  - **vehicle_type**: only when `label.vehicle_class == car` and `label.vehicle_type` is set; `conf`
    is `type_conf` or 0.0.
  - **color**: `conf` is `color_conf` or 0.0.
- `aggregate(rows: list[list[Outcome]], n_unusable: int, model_sets: list[ModelSetInfo]) -> RecognitionStats`:
  - `fields`: per field, with `wilson`;
  - `plate`: per truth line type (single, double, `None` for no plate), with `exact` and the mean
    `char_accuracy`;
  - `reliability`: every field × every `BUCKETS` entry, including empty ones with n = 0;
  - `by_quality`: per field × code × status that occurs;
  - `confusion`:
    - for `vehicle_class`, `vehicle_type` and `color`;
    - the labels are the enum values in enum order plus `"none"`; `vehicle_type` lists the six car
      types and `other`;
    - only labels that occur in the truth or the prediction are kept.
  - `min_n = 20`.
- `measured_for(stats: RecognitionStats, field: RecognitionField, conf: float | None) -> MeasuredConfidence | None`:
  the reliability row of `bucket_of(conf)`, with `enough = n >= stats.min_n`.
- Routes:
  - `GET /recognitions/stats`, viewers, with filters `model_set`, `date_from` and `date_to`
    (`created_at`): answers `RecognitionStats` from the labelled rows.
  - `GET /recognitions/{id}` and `POST /recognitions` fill each field's `measured` from the stats of
    the row's own `model_set`.
  - `POST /recognitions/compare`, viewers, body `CompareIn`, answers `CompareOut` (404 when either id
    is unknown). From each side's main vehicle and main plate:
    - `plates_match` is `sp_schemas.plate.plates_match` when both norms are valid, otherwise `None`;
    - the agreements are `None` when either side lacks the field;
    - `similarity` is the cosine of `embedding_at(…, 0)` from each side, or `None`;
    - `appearance = appearance_verdict(...)`.

    The exact `reasons` sentences:
    - `Plates match ({a}).`
    - `Plates differ ({a} vs {b}).`
    - `A plate could not be read on one side.`
    - `Colours are compatible ({a}, {b}).`
    - `Colours differ ({a}, {b}).`
    - `Body types agree ({a}).`
    - `Body types differ ({a}, {b}).`
    - `Views differ ({a}, {b}); similarity ignored.`
    - `Similarity {x:.2f}.`

- [ ] **Step 1: Write the failing tests.**

  Pure:
  - `test_outcomes_missing_read_counts_wrong`.
  - `test_outcomes_motorbike_has_no_type_outcome`.
  - `test_outcomes_no_plate_label_and_no_read_is_right`.
  - `test_aggregate_reliability_has_every_bucket`.
  - `test_aggregate_split_by_line_type`.
  - `test_confusion_counts`: two cars read right, one car read as a motorbike, giving
    `labels == ["motorbike", "car"]` (enum order) and `counts == [[0, 0], [1, 2]]`: rows are the
    truth, columns the prediction.
  - `test_measured_for_not_enough`: n = 12 gives `enough=False`.

  `db`:
  - `test_db_stats_counts_only_labelled_usable`.
  - `test_stats_counts_a_typed_display_plate_as_exact`.
  - `test_db_stats_filter_by_model_set`.
  - `test_db_result_carries_its_measured_line`.
  - `test_db_compare_same_vehicle`: identical embeddings give similarity 1.0 and `match`.
  - `test_db_compare_different_plates`: `plates_match` is false.
  - `test_db_compare_unknown_id` (404).
- [ ] **Step 2: Run** `--only backend-tests` and `--only db`. Expected: FAIL.
- [ ] **Step 3: Implement.** Regenerate `api.d.ts`.
- [ ] **Step 4: Run** `--fast` and `--only db`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: measured confidence, the recognition statistics and compare`.

### Task 10: Retention and the training export

**Files:**
- Create:
  - `platform/backend/app/services/recognition_retention.py`
  - `platform/backend/scripts/export_recognitions.py`
- Modify: `platform/backend/app/services/scheduler.py`: `slow_loop` adds
  `_guarded("sweep_unlabelled_recognitions", recognition_retention.sweep_unlabelled)`.
- Test:
  - `platform/backend/tests/test_export_recognitions.py`
  - `platform/backend/tests/test_db_recognition_retention.py`

**Interfaces:**
- `async sweep_unlabelled(now: datetime | None = None) -> int`: deletes the rows with
  `labelled_at IS NULL` and `created_at < now - media_retention_days`, then their files (a missing
  file is ignored). It returns the count and logs it when the count is non-zero.
- `scripts/export_recognitions.py`, run as
  `python -m scripts.export_recognitions --out DIR [--model-set X]` inside the backend container. Its
  docstring gives the `docker compose -p smartparkinglot -f <abs> exec backend …` and `docker cp`
  commands into `ml/data/collected/`.
  - It exports labelled, usable rows whose image exists.
  - Pure helpers:
    - `yolo_lines(chars: list[CharBoxOut], crop_w: int, crop_h: int) -> list[str]`: `"<class> <cx> <cy> <w> <h>"`
      with six decimals, where the class is the index in `CHAR_CLASSES`;
    - `crop(image: Image.Image, box: Box) -> Image.Image`: the box rounded outward and clipped.
  - `body_type/<label_type>/<id>-v0.jpg`, for cars whose label has a type, with
    `body_type/manifest.csv` holding `path,label,split,source,recognition_id`; split `collected`,
    source `upload`.
  - `colour/<id>-v0.jpg` with `colour/manifest.csv` holding `path,color,vehicle_class,view,recognition_id`.
  - `ocr/images/<id>.jpg`: the main plate crop, at the same box the analysis used.
    - When the stored `norm` equals `label_plate`, it writes `ocr/labels/<id>.txt` from the stored
      `chars` and `needs_boxes=false`.
    - Otherwise no label file is written, and `needs_boxes=true`.

    `ocr/manifest.csv` holds `path,plate,line_type,source,split,needs_boxes`.
  - `export.json` holds the counts per folder and per `needs_boxes`, and the model sets.
  - The plate crop needs the backend to import `CHAR_CLASSES` without OpenCV, so `CHAR_CLASSES` moves
    from `spl_recognizer.plate_text` to `sp_schemas.plate`. `plate_text` re-exports it, and the 4b
    tests keep passing.

- [ ] **Step 1: Write the failing tests:**
  - `test_yolo_lines`: a box (10, 5, 30, 45) on a 100×50 crop gives `"<i> 0.200000 0.500000 0.200000 0.800000"`.
  - `test_crop_rounds_outward_and_clips`.
  - `@db test_db_export_writes_the_three_sets` (a fixture JPEG written under `MEDIA_DIR`):
    one labelled car whose read matches, and one whose read does not. The second gets
    `needs_boxes=true` and no label file.
  - `@db test_db_sweep_removes_only_old_unlabelled`.
- [ ] **Step 2: Run** `--only backend-tests,recognizer-tests,schemas-tests` and `--only db`.
  Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `--fast` and `--only db`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: unlabelled uploads expire, labelled ones export as training data`.

### Task 11: Frontend helpers, types, upload and navigation

**Files:**
- Create: `platform/frontend/src/lib/recognition-types.ts`, `platform/frontend/src/lib/recognition.ts`
- Modify:
  - `platform/frontend/src/lib/api.ts`: `api.upload`.
  - `platform/frontend/src/app/admin/layout.tsx`: the nav entry `{ href: "/admin/recognition", label: "Recognition", icon: ScanLine }`
    after "Review queue".
- Test: `platform/frontend/tests/recognition.test.ts`

**Interfaces:**
- `recognition-types.ts`: `import type { components } from "@/types/api"`, then one
  `export type X = components["schemas"]["X"]` for every Task 1 shape the pages use.
- `recognition.ts` uses only `import type` from aliased paths, so `node --test` can load it. It
  exports:
  - `plateLines(display: string | null | undefined, lineType: PlateLineType | null | undefined): string[]`:
    - `double` → split at the first `-`;
    - `single` → `[display]`;
    - no `-` → `[display]`;
    - null → `[]`.
  - `levelTone(level)`: `high → "green"`, `medium → "amber"`, `low → "red"`.
  - `checkTone(status)`: `pass → "green"`, `warn → "amber"`, `fail → "red"`.
  - `measuredSentence(m: MeasuredConfidence | null | undefined): string`:
    - `null` → `"No confirmed results yet."`;
    - `!m.enough` → `` `Not enough data yet (${m.n} confirmed at ${lo}–${hi}; 20 needed).` ``;
    - otherwise `` `Of ${m.n} confirmed results at ${lo}–${hi}, ${m.correct} were right (95 % CI ${a}–${b} %).` ``

    The bucket bounds are formatted with 2 decimals, and the CI bounds as whole percentages.
  - `vehicleTypeLabel(t)`:
    - `sedan` → "Sedan", `suv_crossover` → "SUV / crossover", `hatchback` → "Hatchback";
    - `pickup` → "Pickup", `van_minibus` → "Van / minibus", `truck` → "Truck";
    - `other` → "Other", and motorbike types title-cased.
  - `mainSubject(out: RecognitionOut): { kind: "vehicle" | "plate"; index: number } | null`.
  - `plateStyle(bg: PlateBgClass): string`, Tailwind classes:
    - `white` → `"bg-white text-black"`;
    - `yellow` → `"bg-yellow-300 text-black"`;
    - `blue` → `"bg-blue-700 text-white"`;
    - `red` → `"bg-red-600 text-white"`;
    - `other` → `"bg-slate-200 text-black"`.
  - `fieldLabel(field: RecognitionField)`: "Plate", "Class", "Body type", "Colour".
- `api.upload<T>(path: string, form: FormData): Promise<T>`: a POST that sets no `Content-Type`, so
  the browser sets the multipart boundary. It sends the same bearer token, does the same single 401
  refresh and retry, and raises `ApiError` like `request`.

- [ ] **Step 1: Write the failing node tests,** one `test` per helper, with the exact outputs above,
  for example:
  - `plateLines("59H1-609.19","double")` gives `["59H1","609.19"]`.
  - `measuredSentence({bucket_low:0.7,bucket_high:0.85,n:34,correct:29,ci_low:0.70,ci_high:0.94,enough:true})`
    gives `"Of 34 confirmed results at 0.70–0.85, 29 were right (95 % CI 70–94 %)."`.
  - `mainSubject` on empty lists gives `null`.
- [ ] **Step 2: Run** `--only frontend`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `--only frontend,contract`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: recognition helpers, the multipart upload and the nav entry`.

### Task 12: The recognition page, the Analyze tab

**Files:**
- Create:
  - `platform/frontend/src/app/admin/recognition/page.tsx`: tabs Analyze, Compare and Evaluate,
    selected by `?tab=`, with Analyze the default. Compare and Evaluate are placeholders until Task 13.
  - Components in `platform/frontend/src/components/recognition/`:
    - `upload-drop.tsx`: drag and drop, paste (a document `paste` listener while the tab is open) and
      a file picker. It accepts `image/jpeg,image/png,image/webp`, and refuses anything else, or a
      file over 15 MB, before any request.
    - `result-view.tsx`:
      - the image is fetched with `api.blob(out.image_url)` as an object URL, which is revoked on
        change;
      - an SVG overlay with `viewBox="0 0 {image_width} {image_height}"`, with vehicle boxes in sky and
        plate boxes in emerald; the selected vehicle's box is thicker;
      - vehicle tabs when there is more than one;
      - the panels.
    - `plate-display.tsx`: the plate in its `plateLines`, with `plateStyle`, in a monospace font.
    - `field-row.tsx`: value, confidence, level badge, reasons, and the `measuredSentence` line.
    - `quality-list.tsx`: the image check, then the vehicle checks, then the plate checks. Each shows
      a status badge, the message, the value and the threshold.
    - `label-form.tsx`:
      - prefilled from the prediction: plate display, line type, class, type and colour;
      - type choices filtered by class, and none for a motorbike;
      - a "Unusable image" checkbox;
      - Enter submits, as in the review queue;
      - operators only; viewers see the label read-only.
    - `history.tsx`:
      - the `GET /api/v1/recognitions` list, with filters labelled, level and class;
      - each row shows the time, plate, class or type, colour, plate level and a "labelled" or
        "unusable" badge;
      - a click opens that result;
      - 20 per page.

**Behaviour:**
- After an upload, the result shows and the history query is invalidated.
- With no subject, the result says "No vehicle or plate found" over the image.
- Errors show through `ErrorNote`:
  - 503: the recognizer's reason;
  - 413 and 415: the API's detail.
- The vehicle panel shows, in order:
  - the plate (`plate-display`) with its background class;
  - "Car" or "Motorbike" with its confidence;
  - for a car, the body type with its top three as horizontal bars of `p`;
  - the colour name with `ColorSwatch` of `color_hex`;
  - the view.

  Each field has a `field-row`.

- [ ] **Step 1: No test file of its own.** The logic is in Task 11's helpers. Run `--only frontend`
  before and after to confirm nothing regressed.
- [ ] **Step 2: Implement** the page and the components.
- [ ] **Step 3: Run** `--only frontend,build,contract`. Expected: PASS.
- [ ] **Step 4: Check in a browser** against a backend from this worktree. Task 15 does the full
  stack. Here, `next dev` pointed at an API with stubbed data is enough, or skip it and record that
  Task 15 covers it.
- [ ] **Step 5: Commit** `feat: the recognition page - upload, result, quality checks, label, history`.

### Task 13: Compare and Evaluate

**Files:**
- Create:
  - `platform/frontend/src/components/recognition/compare-view.tsx`
  - `platform/frontend/src/components/recognition/evaluate-view.tsx`
- Modify: `platform/frontend/src/app/admin/recognition/page.tsx`

**Behaviour:**
- **Compare:**
  - Two pickers fed by the history: recent recognitions, with an upload button in each slot that
    uploads and selects the result.
  - With both chosen, it posts to `POST /api/v1/recognitions/compare` and shows:
    - the two images side by side;
    - both plates as `plate-display`;
    - the plate verdict, "Match" or "Different", or "Not comparable" when the answer is `null`;
    - the class, type and colour agreement with ticks or crosses;
    - the similarity to two decimals;
    - the appearance verdict badge: `match` green, `uncertain` amber, `mismatch` red, `unknown` slate;
    - the `reasons` as a list.
- **Evaluate:**
  - A model-set select from `model_sets`, showing each set's short id and its date range, with the
    versions in a tooltip. Date filters too.
  - Then the following, as `Table`s:
    - the per-field table: n, accuracy, 95 % CI;
    - the plate table per line type: n, exact, CI, character accuracy;
    - the reliability table: field × bucket, with n, correct, accuracy and CI; rows with n below
      `min_n` dimmed and marked "few";
    - the quality-effect table;
    - one confusion matrix per field.
  - Above everything, this exact note: "These figures come from uploaded photos (phones and laptops),
    not from gate cameras. FR-3.1's 92 % target is about gate images and is not measured here."

- [ ] **Step 1:** Run `--only frontend` before you start.
- [ ] **Step 2: Implement.**
- [ ] **Step 3: Run** `--only frontend,build`. Expected: PASS.
- [ ] **Step 4: Commit** `feat: compare two recognitions, and the measured-accuracy tab`.

### Task 14: The Recognition section in Settings

**Files:**
- Create: `platform/frontend/src/components/recognition-settings.tsx`
- Modify: `platform/frontend/src/app/admin/settings/page.tsx`: render it after `ThresholdsSection`.

**Behaviour:**
- `GET /api/v1/settings/recognition` fills a form of number inputs in five groups:
  - Levels: the eight read and high values;
  - Plate quality;
  - Vehicle and image;
  - Appearance;
  - Unreadable streak, with the note "used by gate checks from plan 4d".
- Admins see a "Save" button that PUTs the whole object.
  - A 422 detail shows through `ErrorNote`.
  - On success, the query is invalidated and "Saved" shows.
- Operators and viewers see the same values read-only, with the line "Editable by administrators."
  Viewers get 403 from GET, so they see "Visible to operators and administrators."

- [ ] **Step 1:** Run `--only frontend`.
- [ ] **Step 2: Implement.**
- [ ] **Step 3: Run** `--only frontend,build`. Expected: PASS.
- [ ] **Step 4: Commit** `feat: recognition thresholds in Settings`.

### Task 15: Acceptance on a throwaway stack

**Files:**
- Create: `docs/superpowers/plans/2026-11-26-vehicle-recognition-4c-followups.md`
- Modify: `platform/README.md`: one short "Recognizer" section, covering the service, its models,
  `RECOGNIZER_URL`, and that it is optional. Doc 02, 03 and 06 changes belong to 4e.

**Steps:**
- [ ] **Step 1: All gates but `unity`:** `--only lint,schemas-tests,backend-tests,recognizer-tests,contract,frontend,build,db,ml`. Expected: PASS.
- [ ] **Step 2: Start the throwaway stack.**
  1. Pick free ports with `netsh int ipv4 show excludedportrange protocol=tcp`. The starting
     candidates are backend 18000, frontend 13000, db 15432 and MQTT 11883.
  2. Write `spl-4c.override.yml` in the scratchpad. It:
     - mounts `D:/SmartParkingLot/platform/recognizer/models` read-only into `recognizer`;
     - sets the backend's `CORS_ORIGINS` to the frontend port;
     - sets the frontend's build args to the backend port.
  3. Run `docker compose -p spl-4c-check -f D:/SmartParkingLot/.claude/worktrees/vehicle-recognition-4c/platform/docker-compose.yml -f <override> up -d --build db redis mosquitto recognizer backend frontend`.
     Never start `mock`.
- [ ] **Step 3: End to end through the API**, with a test user created in this stack by
  `scripts/create_user.py`. Upload:
  - the two synthetic fixtures;
  - five public test images: three VTID2 `test` images and two OCR `test` images from `ml/data`,
    which stay outside git;
  - a landscape with no vehicle.

  Check for each:
  - the levels and checks are present;
  - the stored file has no EXIF;
  - labelling two images updates `GET /stats`;
  - compare of an image with itself gives `match`.
- [ ] **Step 4: Container latency** (4b follow-up 7). Twenty runs each of a 1920×1080 and a
  4000×3000 image (a VTID2 image upscaled), timed inside the recognizer container with
  `timings_ms.total`. Record p50 and p95 against §5.4's budget: 1.5 s and 3 s.
- [ ] **Step 5: The page in the built-in browser**, at the throwaway frontend port, signed in as the
  test user. Take screenshots of Analyze (with a result), Compare, Evaluate and Settings → Recognition,
  in light and in dark. Check that `/board` is unchanged.
- [ ] **Step 6: Tear down** with `docker compose -p spl-4c-check -f <same files> down -v` and delete
  the override file.
- [ ] **Step 7: Write the follow-ups** for plan 4d and for the user:
  - the measured latency;
  - anything the acceptance found;
  - that spec §10.5 (30 of the user's phone photos) is the user's step;
  - the parked items: the colour grid search, the 1-line guard, and deskew.

  Commit `docs: plan 4c acceptance and follow-ups`.

---

## Self-review notes

- **Spec coverage:**
  - §5.1–§5.4: Tasks 3, 4 and 15.
  - §6.1: Task 1. The 4d shapes are excluded on purpose.
  - §6.2: Tasks 5, 7 and 8.
  - §6.3: Task 6.
  - §6.4: Task 9.
  - §6.8: Tasks 1 and 8.
  - §6.10: Task 10.
  - §7.1: Tasks 11 and 12.
  - §7.2: Task 13.
  - §7.5: Task 14.
  - §9: Tasks 2–14 for the recognizer, rules and frontend tests, and Task 4 for the gate.
  - §10.1, §10.3 and §10.4, as far as 4c's scope goes: Task 15.
  - §10.5 and §10.6 are the user's steps.
- **4b follow-ups carried:**
  - 1: decision 10;
  - 2: decision 9;
  - 5: Task 3;
  - 6: Tasks 2 and 3, which import rather than rewrite;
  - 7: Task 15;
  - 11: decisions 7 and 11;
  - 12: decision 5;
  - 13: decision 8;
  - 15: Task 9 keeps every confirmed plate, with no grouping filter.
