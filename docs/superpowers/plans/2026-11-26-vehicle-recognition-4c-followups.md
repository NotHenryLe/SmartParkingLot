# Plan 4c follow-ups: the recognizer service and the recognition page

This file lists what plan 4c delivered, what its acceptance on a throwaway stack found, what is the
user's step, what is parked, and what plan 4d builds on. The plan is
`docs/superpowers/plans/2026-11-26-vehicle-recognition-4c-recognizer.md`; the 4b follow-ups it
carries forward are in `docs/superpowers/plans/2026-11-24-vehicle-recognition-4b-followups.md`.

Plan 4c changes no Unity file, so the `unity` gate was not run for it.

## 1. What plan 4c delivered

- **The recognizer service** (`platform/recognizer`, compose service `recognizer`, nothing publishes
  its port). One `POST /v1/analyze` runs the six models and returns measurements only; the backend
  judges. The models are mounted read-only from `platform/recognizer/models` and checked against
  `manifest.json` at start.
- **The contract** in `sp_schemas.recognition`, and migration `0006` (the `recognitions` and
  recognition-settings tables).
- **Backend endpoints**: upload (JPEG, PNG, WebP; stored as JPEG without EXIF), list, get, the
  authenticated image, label, statistics, compare, settings; unlabelled uploads expire; labelled
  ones export as training data (`scripts/export_recognitions.py`).
- **The recognition page** (`/admin/recognition`): Analyze, Compare, Evaluate, and Settings ->
  Recognition. The platform works without the recognizer.

## 2. Acceptance on a throwaway stack (2026-11-26)

Project `spl-4c-check`, ports 18000/13000/15432/11883, models mounted read-only, a test admin
created with `scripts/create_user.py`. Torn down afterwards (containers, volumes, images).

**Gates** (all but `unity`): lint, schemas-tests, backend-tests, recognizer-tests, contract,
frontend, build and db pass. The `ml` gate skips in a worktree; its tests were run with the main
checkout's `ml/.venv` against this worktree's code (130 passed, 5 skipped). The recognizer tests
with `MODELS_DIR` set: 87 passed, none skipped.

**API.** Nine uploads (two synthetic plates, three VTID2, two OCR test images, a gradient with no
vehicle, a sedan with injected EXIF) all returned 201 with levels and checks; `embedding_b64` was
null everywhere. The no-vehicle image returned empty lists. A `.txt` upload returned 415. The stored
files have no EXIF (checked in the backend container). The image endpoint returns 200 with a token
and 401 without; `/media/recognitions/...` returns 404. Labelling two images moved `n_confirmed`
from 0 to 2. Comparing an image with itself gave `match` (1.00); sedan against pickup gave
`mismatch` (0.65).

**Container latency** (spec §5.4), 20 timed runs after a warm-up, `timings_ms.total`, inside the
recognizer container (16 CPUs visible, no limit). This closes 4b follow-up 7.

| image | p50 | p95 | max | budget | verdict |
|---|---|---|---|---|---|
| 1920x1080 | 688 ms | 950 ms | 1023 ms | 1.5 s | within |
| 4000x3000 | 968 ms | 1116 ms | 1122 ms | 3 s | within |

The images are crops of one upscaled 494x340 VTID2 photo. Stages on 12 MP: decode 176 ms, vehicles
178, plates 106, ocr 50, encoder 478, colour 135. A container with fewer CPUs will be slower;
re-measure if the host changes.

**Browser** (built-in browser, both themes, signed in as the test user):
- Analyze: a 2-line plate shows as two lines with its box aligned; a sedan shows vehicle and plate
  boxes aligned, class car 87 % high, body type sedan 99.8 % high with the top 3, colour silver
  62.8 % medium, capped by the close-up rule with its reason shown. Every field shows confidence,
  level, reasons and the measured line; the quality checklist shows values and thresholds; the label
  form shows the saved label; history filters and badges work.
- Compare: sedan (rear) against SUV (side) shows both images, "Not comparable" plates, the class
  tick, similarity 0.48 and verdict `uncertain`, as §6.7 requires when the views differ.
- Evaluate: the FR-3.1 note shows above everything; the per-field table shows 2 confirmed; plate is
  1 of 2 because the run labelled #1 with a wrong plate on purpose.
- Settings, Recognition: all groups render; `plate_read` above `plate_high` shows the 422 message.
- `/board`: unchanged (it shows "-" because the throwaway database has no lot data).
- Not checked in the browser: drag and drop, paste, the file picker (uploads went through the API),
  and the viewer's read-only views.

**Observations.** Small VTID2 images (494x340, 640x480) give warn or fail on `image_short_side_px`
and warn on `vehicle_truncated` and `vehicle_area_frac`, as intended. One SUV image was typed
`truck` at low confidence (see the truck rule below).

## 3. The user's step

**Spec §10.5: 30 of your own phone photos.** Upload 30 real photos on the live stack, label them,
and read Evaluate. Nothing in this plan measured FR-3.1's 92 % or the colour and body-type figures on
real gate or phone images; every number above is on public test images. Start the live recognizer
(the live compose project needs the new image) before this; that is the user's call, not part of
4c.

## 4. Parked

1. **The colour grid search** (4b follow-up 11, spec §16): waits for confirmed uploads to tune on.
2. **The 1-line OCR guard** (4b follow-up 2): the trained model misreads some 1-line plates with
   extra edge characters; decide with real uploads.
3. **Deskew** (4b follow-up 12): a rolled plate splits into the wrong rows before the tilt check
   fails it; deskew by the fitted row angle, or fail the tilt check earlier for 2-line plates.
4. **The truck rule** needs a labelled truck set; the SUV above was typed `truck` at low confidence.
5. **Quality-check display names.** The page titles the codes ("Image Short Side Px", "Vehicle Area
   Frac"); a map to readable names is a small frontend change.
6. Drag and drop, paste and the file picker were not exercised in a browser (see above).

## 5. What plan 4d builds on

- **The main-subject rule**: `vehicles[0]` of the recognizer's result is the main vehicle, and
  labels, history, compare and export all describe it (commits 4bc3d07, 28c83a0). Gates must use
  the same rule.
- **`appearance_verdict`** (`match`, `uncertain`, `mismatch`) from `compare_results`: it ignores the
  similarity when the views differ (§6.7). The entry/exit comparison reuses it.
- **`RecognitionSettings`' streak numbers** (`streak_consecutive` 3, `streak_window` 10,
  `streak_share` 0.5) are in the schema and editable, but nothing reads them yet; the unreadable
  streak is 4d's.
- **Migration `0007`** is 4d's (the `detections` and `sessions` columns), after `0006`.
  `GateEvent.plate_issues`, `PlateIssue`, `SendToGateIn`, `ReleaseIn`, `PlateSource` and
  `ExitHoldReason` are 4d's too.
