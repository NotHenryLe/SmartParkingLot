# Plan 4: vehicle recognition from uploaded images, exit matching, and a theme toggle (design)

**Date:** 2026-11-24
**Series:** plan 4, after plan 3 (the Unity simulation, merged 2026-10-08 as `1769fc2`, follow-ups
`37327d2`).
**Builds on:** doc `03` (the recognition pipeline, the plate grammar and the corrector), doc `02`
FR-3.x and FR-4.x, doc `08` §7 (one shared inference node).
**Status:** design approved by the user on 2026-11-24, after brainstorming and a builder check (§15). The implementation plans will be
`docs/superpowers/plans/2026-11-24-vehicle-recognition-4*.md` (§13).

---

## 1. Intent

There is no gate camera yet, but the recognition half of the platform has to exist, be shown, and be
measured. An admin uploads any photo of a vehicle (taken today with a phone or a laptop) and the
platform reads the plate, says whether it is a car or a motorbike, names a car's body type, and names
the colour. Every answer carries a confidence analysis, because the uploaded photos will not match
the training images in camera angle or resolution, and the user wants that gap visible instead of
hidden behind a single number.

The same results serve two purposes, and the user asked for both:

1. **Demonstration and evaluation.** The admin confirms or corrects each result. Confirmed results
   are labelled data, and from them the platform reports how accurate each model really is, per
   confidence level, with a 95 % confidence interval: the numbers the progress report needs
   (FR-3.1, FR-3.2, FR-3.5, FR-3.6).
2. **Into the system.** A result can be sent as if a gate camera had captured it, through the exact
   path a real camera's event takes, so sessions, the review queue and the exit check all run on
   real recognition output. When the camera arrives, only the source of the image changes.

At the exit, the platform now also compares the exit capture with the entry capture of the same
session, and a plate that could not be read on either side holds the barrier until a person checks
the vehicle and approves its release.

Separately, the admin dashboard gets a light/dark toggle.

The labelled uploads are also the start of the dataset the user expects to matter most: once the
camera is mounted at a fixed angle, its captures replace the phone photos, and the models are
retrained on them (doc `03` §3.3: domain shift costs more than any architecture choice).

### 1.1 Decisions taken in brainstorming

"User" rows are the user's decisions. "Proposed" rows are Claude's proposals that the user saw and did
not object to; they are open to correction at approval.

| # | Source | Decision |
|---|---|---|
| R1 | User | Both purposes: demonstration/evaluation **and** results that flow into the system |
| R2 | User | Cars are classified into the six car body types of doc `02` §4.1 (plus `other`); a motorbike is only "motorbike", with no subtype |
| R3 | User | The exit capture is compared with the entry capture of the same session |
| R4 | User | If the plate is unreadable on **either** side (entry or exit), the exit barrier is held until an operator or admin checks the vehicle and approves; the approver carries the responsibility, and the approval is recorded. This holds even when the other side was read with high confidence |
| R5 | User | An entry plate that cannot be read (low confidence, blur, poor image) flags the session. The flagged session goes to the review queue, where staff can read the entry photo and type the plate; the typed plate is assigned to the session and counts as a read plate at the exit, so a matching exit read does not hold the barrier |
| R6 | User | No real lot photos yet; testing uses phone and laptop photos. Later the models are retrained on fixed-angle camera images |
| R7 | User | Approach B (§3): pretrained models as the base, own training where they are weakest |
| R8 | User | A light/dark toggle in the UI |
| R9 | User | A complete camera or recognizer outage at the exit (no capture at all) does not hold vehicles: the card opens the barrier as FR-1.5 requires, the session is flagged, and an outage alert is raised. R4 applies when a capture exists but its plate cannot be read |
| R10 | User | "Send as gate camera" is refused at a gate a simulator (the mock or Unity) is driving, with a message to stop the simulation first. No dedicated demo gates |
| R11 | User | The mock and Unity act as the guard: a vehicle held at the exit is released through the release path after about one to two minutes, recorded as released by the simulator. `ENTRY_READ_FAILURE` stays 0.05 |
| P1 | Proposed | Confidence analysis on two levels: per image (model score plus image-quality checks, with a plain reason for every failed check) and per model (measured accuracy by confidence bucket, with a Wilson 95 % interval, from confirmed uploads) |
| P2 | Proposed | "Send as gate camera": a result becomes a `GateEvent` at a chosen gate; an optional card UID binds or closes the session at once |
| P3 | Proposed | A "compare two images" mode on the recognition page, for demonstration |
| P4 | Proposed | Both plates read and matching, but the vehicles look different: the barrier opens, and the session is flagged for review (the plate is the stronger evidence; a different look can be the camera angle) |
| P5 | Proposed | Recognition thresholds are editable by an admin in Settings |

### 1.2 What changes, and what does not

Changes:
- a new service, `platform/recognizer/`, that runs the models (§5);
- a new training workspace, `ml/` at the repository root (§4);
- the contract gains the recognition shapes and one optional field on `GateEvent` (§6.1);
- the backend gains recognitions, recognition settings, the send-to-gate path, the readability rule,
  the exit decision, appearance matching and the release action (§6); one migration, `0006`;
- the frontend gains the recognition page, the evaluation view, held-vehicle panels, the settings
  section and the theme toggle (§7, §8);
- the mock and Unity release their own held vehicles through a new internal endpoint (§6.9, R11);
- docs `02`, `03`, `06`, `platform/README.md` (§11).

Does not change: the plate grammar and the corrector of doc `03` §2–§2.1 (reused as they are in
`sp_schemas/plate.py`), the vehicle-type and colour taxonomies of doc `02` §4.1–§4.2, the public board
(always dark, doc `06` §8.2), fees, slot monitoring, and the comparison study (FR-10).

---

## 2. Goals, non-goals, anti-goals

**Goals**
- G1. Upload a photo; get plate (display form, 1- or 2-line, background class), class (car or
  motorbike), car body type, colour name and swatch, each with a confidence and a level
  (high / medium / low), and the image-quality checks that explain the level.
- G2. Read Vietnamese 2-line square plates as well as 1-line plates, which is where off-the-shelf OCR
  is weakest (doc `03` §4).
- G3. Confirm or correct any result; measure accuracy per field from confirmed results, by confidence
  bucket and by image quality, with Wilson 95 % intervals; split by model version so a retrain shows
  its before and after.
- G4. Send a result into the system as a gate capture; sessions, review and exit checks behave as for
  a camera.
- G5. The exit decision of §6.6 (R3–R5, P4), with an approval action that records who released the
  barrier.
- G6. Export confirmed uploads as training data for the next retrain.
- G7. A theme toggle across the admin dashboard and the login page, with every page legible in both
  themes.

**Non-goals**
- A real camera: capture bursts, presence triggers, the 5-frame vote of doc `03` §1.
- Motorbike subtypes (R2). `scooter`, `underbone`, `manual_moto`, `big_bike` and `electric_moto` stay
  in the taxonomy, unused.
- A colour CNN (doc `03`'s "v2"), night-specific models, TensorRT or Jetson builds.
- Retraining on fixed-angle images: the data path is built (G6), the retrain is a later plan.
- A Vietnamese-language dashboard (§7.6).

**Anti-goals** (failures even if everything technically works)
- A low-confidence guess that looks certain. Every displayed result shows its level and why.
- An accuracy figure that cannot be traced to labelled images, or one quoted as meeting FR-3.1's 92 %
  when it was measured on phone photos or a public test split instead of real gate images.
- Images leaving the machine. Photos contain plates and faces: no cloud inference, nothing uploaded to
  a third party, no images in git.
- The live simulation stalled by holds nobody releases (§6.9).
- Breaking the camera-less paths: the mock and Unity send no images and no embeddings, and must keep
  working.

---

## 3. Approaches

Three ways to build it were considered.

| | A. Pretrained only | **B. Pretrained base, own training where weakest (chosen)** | C. Train everything |
|---|---|---|---|
| Vehicle detection | YOLO11 COCO | YOLO11 COCO | YOLO trained on public data |
| Plate detection | fast-alpr detector | fast-alpr detector | YOLO trained on Roboflow VN plates |
| Plate OCR | fast-plate-ocr global model, 2-line plates cut into two crops | **Own character detector** (YOLO11n), characters grouped into one or two lines, then the corrector | Own OCR |
| Car body type | SigLIP zero-shot ("a photo of a sedan") | **SigLIP image features + own small classifier** | CNN trained from ImageNet weights |
| Colour | Rules of doc `03` §5 | Rules of doc `03` §5 | Colour CNN |
| Appearance match | SigLIP embedding | SigLIP embedding (the same features as the body type) | Trained ReID model |
| Strength | Fastest | Effort goes where off-the-shelf fails (2-line plates); before/after numbers for the report; features robust to angle and resolution | Most own work |
| Weakness | 2-line plates read poorly; sedan/hatchback confusions; nothing of its own to report; the global OCR's training data is CC-BY-NC-ND | Slower than A; character datasets come from several sources and formats | Trained on public data it must be retrained when the camera arrives anyway; small models from scratch generalise poorly to phone photos; most effort |

The user chose **B**. Approach A's components remain useful as the **baseline**: the evaluation
(§4.5) reports A's numbers next to B's, which is the comparison doc `03` §4 asks for.

---

## 4. The models and the training workspace (`ml/`)

### 4.1 Layout

```
ml/
  README.md            how to get the data, train, evaluate and export
  pyproject.toml       its own environment (torch with CUDA 12.8+, ultralytics, transformers or
                       open_clip, onnx, onnxruntime, scikit-learn, kaggle, roboflow)
  assets/vn_plate_rules.json   doc 03 §2.1 stage 2: province codes and series letters
  datasets/            one module per source: download, convert, split (no data committed)
  train/               ocr_chars.py, body_type.py
  eval/                plate.py, body_type.py, colour.py, report.py
  export/              to ONNX and into platform/recognizer/models/
  reports/             evaluation reports (markdown and JSON; committed, no images)
  data/                git-ignored: downloaded and collected data
```

`ml/` runs on the host with the RTX 5060. Blackwell needs a PyTorch build for CUDA 12.8 or later; the
host's Python is 3.14, so `ml/` gets its own virtual environment on whichever Python the CUDA wheels
support (builder's call, recorded in `ml/README.md`).

**Credentials.** Kaggle and Roboflow downloads need the user's own API token and key. The user places
them (`~/.kaggle/kaggle.json`, a `ROBOFLOW_API_KEY` environment variable); nothing in the repo or in a
command line contains them.

### 4.2 Plate OCR: a character detector

The trained model detects each character on a plate crop as an object (doc `03` §3.2's approach,
reimplemented on YOLO11n):

1. YOLO11n, one class per character (digits and the letters legal on Vietnamese plates), input about
   320 px.
2. Group the detected characters into rows by their vertical centres: one row means a 1-line plate,
   two rows a 2-line plate (`PlateLineType`). Order each row left to right, top row first.
3. The raw string goes through `normalise_plate`, then `correct_positional` (doc `03` §2.1 stage 1,
   already in `sp_schemas/plate.py`), then the stage-2 whitelist of `vn_plate_rules.json`, then
   `is_valid_plate` and `format_plate`.
4. Confidence: the lowest character confidence, multiplied by a validity factor (valid plate 1.0;
   a province code outside the whitelist or an invalid grammar lowers it). The exact formula is the
   builder's, chosen so it is monotone and documented.

**Data.** Character-annotated Vietnamese plate sets: the recognition set described by winter2897's
Jetson project, Roboflow Universe character datasets, and others found while planning. Each source's
licence is recorded in the dataset module and in the model manifest. Public 2-line coverage is thin,
so the builder may add **synthetic plates** (rendered 1-line and 2-line plates of all five printed
forms, with blur, perspective, noise and lighting augmentations; no horizontal flips, doc `03` §8).
Splits are 70/15/15, by plate, not by image.

### 4.3 Car body type: SigLIP features and a small classifier

1. SigLIP 2 base (Apache-2.0) image encoder, frozen, on the vehicle crop. The same embedding serves
   appearance matching (§6.7).
2. A small classifier on the embedding (logistic regression or a one-layer MLP) for **five** car
   types: `sedan`, `suv_crossover`, `hatchback`, `pickup`, `van_minibus`. `other` is returned when the
   top probability is below a threshold calibrated on the validation set, not trained as a class.
3. **`truck` comes from the vehicle detector**, not the classifier (Claude's call): none of the
   sources below has a truck class, and the lot admits light vehicles only (plan 3's §14). A vehicle
   that YOLO labels `truck` gets the type `truck` unless the classifier says `pickup` or `van_minibus`
   with high confidence (COCO's `truck` often fires on pickups); the builder tunes that rule and
   reports it separately from the five-class numbers.
4. A zero-shot head (text prompts per type) is kept as the baseline.
5. Data: Kaggle "Cars Body Type Cropped" (CC0), Mendeley VTID2 (CC BY 4.0) and Stanford Cars mapped to
   body types by class name. Mapping (Claude's call): SUV and crossover → `suv_crossover`; van and
   minivan → `van_minibus`; cab and pickup → `pickup`; coupe and convertible → `sedan`; wagon →
   `hatchback`; anything else is dropped.
6. Only cars get a body type. A motorbike's `vehicle_type` is `None`, so `GateEvent`'s class/type
   validator never fires on it.

If SigLIP 2 base is too slow on the host CPU (§5.4), the builder may fall back to a smaller encoder
(for example CLIP ViT-B/32) or an int8-quantised export. Either way the choice and its latency go in
the evaluation report.

### 4.4 Colour: the rules of doc `03` §5

The ROI, gray-world white balance, CIELAB k-means (k = 3) and naming thresholds of doc `03` §5, as
written. For a motorbike the ROI is the lower part of the box, below the rider, and the colour's level
is capped at medium until labelled data calibrates it (Claude's call: the rider's clothing is the
usual wrong answer). `color_hex` is the cluster centre. The threshold grid search of doc `03` §5 step 5
runs later on exported labelled data (G6); its script is in `ml/eval/colour.py`.

### 4.5 Evaluation and reports

`ml/eval/` writes a dated report to `ml/reports/` for each trained model:
- plate: plate-level exact match and character-level accuracy, split 1-line / 2-line, for the trained
  OCR and for the baseline (fast-plate-ocr's global model, 2-line plates cut into two crops);
- body type: top-1 and per-class F1 over the five classifier types, with the confusion matrix, for
  the trained classifier and the zero-shot baseline; the `truck` rule (§4.3) on its own;
- latency on the host CPU (onnxruntime) per stage, at 1080p and at a 12 MP phone photo;
- the test sets used, their sizes and licences.

Public test splits are labelled as such. FR-3.1's target is about real gate images and is neither
claimed nor measured here (anti-goal).

### 4.6 Export and the model manifest

Every model is exported to ONNX (NFR-11) into `platform/recognizer/models/`, which is git-ignored.
`platform/recognizer/models/manifest.json` is committed: per model its file name, version, SHA-256,
source, licence and input size. `platform/recognizer/fetch_models.py` downloads or exports the
pretrained models (YOLO11 COCO, the fast-alpr plate detector, SigLIP 2) and verifies the hashes; the
trained models arrive from `ml/export/`. The recognizer refuses to start with a model missing or a
hash mismatch, and says which.

---

## 5. The recognizer service (`platform/recognizer/`)

### 5.1 Shape

A small FastAPI service with onnxruntime on the CPU, OpenCV (headless), NumPy and Pillow, in a
`python:3.12-slim` image built from `platform/` like the backend's (it installs `sp_schemas`). It sits
on the compose network only, with no published port, and mounts `models/` read-only. The backend
reaches it at `RECOGNIZER_URL`. This is the "one shared inference node" of doc `08` §7: when cameras
exist, their frames come here too.

### 5.2 API

- `POST /v1/analyze`: one image (multipart) → `AnalyzeResult`, the measurements of §5.3.
- `GET /health`: ready, and the model versions from the manifest.

The recognizer **measures**; it does not judge. It returns model scores and raw quality measurements,
and the backend applies the thresholds (§6.3). Changing a threshold therefore needs no restart, and old
results can be judged again under new settings.

### 5.3 The pipeline for one image

1. Decode; apply the EXIF orientation (phone photos); downscale a working copy to at most 1920 px on
   the long side.
2. Vehicles: YOLO11 COCO, classes `car`, `bus`, `truck` (all class `car`) and `motorcycle` (class
   `motorbike`). Keep the five largest by area × confidence, largest first.
3. Plates: the fast-alpr detector on the full image. A plate belongs to the vehicle whose box, grown
   10 %, contains it. A plate in no vehicle is reported as a standalone plate, so a close-up photo of a
   plate still gets read.
4. Per plate: the OCR of §4.2, and the background class from an HSV rule on the crop
   (`PlateBgClass`, doc `03` §2).
5. Per vehicle: the SigLIP embedding (L2-normalised); for a car, the body type with its top three
   probabilities; the colour of §4.4; the view (front, rear, side or unknown) from zero-shot prompts on
   the same embedding, used by appearance matching (§6.7).
6. Quality measurements, per image and per vehicle:

   | Code | Measured | On |
   |---|---|---|
   | `plate_width_px` | plate box width in pixels at full resolution | plate |
   | `plate_sharpness` | variance of the Laplacian, normalised to plate height | plate |
   | `plate_brightness` | mean V and the clipped fraction | plate |
   | `plate_tilt_deg` | angle of the character rows | plate |
   | `vehicle_truncated` | the box touches the image edge | vehicle |
   | `vehicle_area_frac` | box area over image area | vehicle |
   | `image_short_side_px` | the image's short side | image |

7. Timings per stage, and the model versions.

### 5.4 Latency

Budget on the host CPU: under 3 s at p95 for a 12 MP phone photo through the whole pipeline, and under
1.5 s for a 1080p image (FR-3.8's figure, measured here as a guide; FR-3.8 itself is about the gate).
Both are measured and reported (§4.5). Over budget, the builder shrinks the encoder (§4.3) before
anything else.

---

## 6. Platform changes

### 6.1 Contract (`sp_schemas`)

All shapes are defined once, in `sp_schemas`, and reach the frontend through `api.d.ts` as today:
- `AnalyzeResult` and its parts (vehicle, plate, body type, colour, view, quality measurements, model
  versions, timings), shared by the recognizer and the backend;
- `RecognitionOut`, `RecognitionLabelIn`, `SendToGateIn`, `CompareOut`, `RecognitionStats`,
  `RecognitionSettings`, `ReleaseIn`;
- enums: `QualityCheck` codes, `CheckStatus` (`pass`, `warn`, `fail`), `ConfidenceLevel` (`high`,
  `medium`, `low`), `VehicleView`, `AppearanceVerdict` (`match`, `uncertain`, `mismatch`, `unknown`),
  `PlateSource` (`ocr`, `manual`), `ExitHoldReason` (`plate_mismatch`, `plate_unreadable`);
- **`GateEvent.plate_issues: list[PlateIssue] | None`**, optional. A node that knows why its plate read
  is poor says so (`no_plate`, `plate_too_small`, `plate_blurry`, `plate_too_dark`,
  `plate_overexposed`, `plate_tilted`), and a node whose inference did not run says
  `inference_failed` (R9, §6.6). The mock and Unity send nothing, and keep validating. The JSON
  Schemas and Unity DTOs are regenerated, as the contract gate requires.

### 6.2 Recognitions

A relational table `recognitions` (not a hypertable):
- who uploaded it and when, the stored image reference, the full `AnalyzeResult` (JSONB), the main
  vehicle's fields denormalised for filtering, each vehicle's embedding (as bytes; it is never sent to
  the browser), and the model versions;
- the label: confirmed by and when, the true plate, class, body type and colour, and an "unusable
  image" flag;
- where it went: the gate, direction, event id and session id when it was sent to a gate (§6.5).

**Images.** Stored under the media volume as `recognitions/YYYY/MM/<uuid7>.jpg`, re-encoded after the
EXIF orientation is applied and **with EXIF removed** (phone photos carry GPS). JPEG, PNG and WebP are
accepted, up to 15 MB; HEIC is accepted if `pillow-heif` installs cleanly in the image (builder's
call). Unlabelled uploads follow `MEDIA_RETENTION_DAYS`; labelled ones are kept, since they are the
dataset (Claude's call).

**Endpoints** (`/api/v1/recognitions`; viewers read, operators write, as elsewhere):

| Method and path | Does |
|---|---|
| `POST /` | Store the image, call the recognizer, judge (§6.3), store, return `RecognitionOut` |
| `GET /`, `GET /{id}` | History with filters (labelled, level, class, date), and one result |
| `PATCH /{id}/label` | Confirm or correct; audited |
| `POST /{id}/send-to-gate` | §6.5 |
| `POST /compare` | Two recognition ids → `CompareOut`: the plate comparison (`plates_match`), class, type and colour agreement, appearance (§6.7), and what the exit decision (§6.6) would do with them |
| `GET /stats` | §6.4 |

The recognizer being down answers 503 with a plain reason; nothing else in the platform depends on it.

### 6.3 Judging a result: levels and readability

Pure functions in a new `services/recognition_rules.py`, driven by the settings (§6.8):
- each quality measurement → `pass`, `warn` or `fail` against its thresholds, with the measured value;
- each field's level: **high** when its score is at or above the high threshold and no relevant check
  failed; **low** when the score is below the read threshold, the plate grammar is invalid, or a
  relevant check failed; **medium** otherwise;
- **readable plate** (the term R4 and R5 use): a plate was found, it is a valid plate after
  correction, its confidence is at or above the read threshold, and no plate check failed. For a
  `GateEvent` from a node, the same rule applies to `plate_norm`, `plate_conf` and `plate_issues`.

Starting thresholds (Claude's call; to be calibrated with labelled data): read 0.70, high 0.85; plate
width warn below 100 px and fail below 60 px (doc `03` §7); tilt warn above 10° and fail above 20°;
sharpness and brightness thresholds set by the builder from the training data's distribution and
documented.

### 6.4 Measured confidence: the evaluation

From confirmed, usable recognitions, optionally filtered by model version and date:
- per field: n, accuracy and its Wilson 95 % interval;
- plate: exact match and character accuracy (one minus the edit distance over the true length),
  split 1-line / 2-line; a missing read against a labelled plate counts as wrong;
- per confidence bucket (0–0.5, 0.5–0.7, 0.7–0.85, 0.85–0.95, 0.95–1): n, correct, accuracy, Wilson
  interval: the reliability table;
- per quality status (for example plate width pass / warn / fail): accuracy, so the effect of
  resolution and angle is visible;
- confusion matrices for class, body type and colour.

Each single result also shows its field's bucket: "of N confirmed results at a similar confidence,
K were right (95 % CI a–b %)", or "not enough data yet (N < 20)". This is the result-level confidence
interval the user asked for.

### 6.5 Send as gate camera

`POST /{id}/send-to-gate` with a gate and, optionally, a card UID (operators):
0. **Refused (409) at a gate a simulator is driving** (R10), with the message "Stop the simulation
   before sending uploads to this gate". A gate is simulator-driven when a simulated event reached it
   in the last five minutes, or when its node's live heartbeat comes from the mock or Unity
   (`nodes.fw_version`); the builder picks the signal and tests it. Otherwise the mock would hand an
   entry OPEN to the vehicle at the head of its queue, and the exit check would compare a simulated
   vehicle with the uploaded photo.
1. The main vehicle's result becomes a `GateEvent`: direction from the gate's role, the image
   reference, the plate fields, `plate_issues` from the failed plate checks, class, type and colour,
   and a fresh `event_id`.
2. It enters **the same ingest path as an MQTT event** (idempotency, the detections row,
   `session_engine.on_gate_event`). Nothing about sessions is reimplemented. A class that disagrees
   with the lane is flagged by the existing rule.
3. The detections row records `origin = 'upload'` and the recognition id, so the exit check can find
   the embedding (§6.7) and demo sessions can be told apart from camera ones.
   **Upload sessions are marked `sim = true`** (Claude's call): they are not real traffic, so they
   stay out of revenue, analytics and the FR-10 evaluation, and the simulated-session sweeps close
   them like any other. Upload events also **skip the vehicle-registry upsert**, so the plate of a
   stranger's car photographed in the street never becomes a registered vehicle; the session keeps its
   plate.
4. With a card UID, a `CardEvent` follows through the same path, so an entry opens and an exit closes
   (or holds) at once. Without one, the session waits for a card as after a camera capture.
5. The response says what happened: the session id and its status, or why the barrier is held.

### 6.6 The exit decision

A pure function in `session_rules.py`, `exit_decision(entry, exit, appearance)`, replaces the use of
`exit_mismatch` in `_close_exit`. "Readable" is §6.3's rule. The **expected plate** at the exit is
(Claude's call, generalising today's `exit_comparison_plate` from "no plate read" to "no readable
plate"):
1. the entry plate, if it is readable or was typed by staff (`plate_in_source = manual`, R5);
2. otherwise, for a registered tag, the tag's plate, a registered fact;
3. otherwise none, and the entry side is unreadable.

So a tag holder whose entry read was weak is compared with the tag's plate, not held.

| Entry plate | Exit plate | Appearance (§6.7) | Barrier | Recorded |
|---|---|---|---|---|
| readable | readable, **differs** (`plates_match` false) | any | **Hold** | `plate_mismatch`; critical alert, as today |
| any | **no capture** (outage, below) | — | Open | `needs_review`, `exit_capture_missing`; outage alert (R9, FR-1.5) |
| unreadable | any capture | any | **Hold** | `plate_unreadable`; alert (R4) |
| any | capture, plate unreadable | any | **Hold** | `plate_unreadable`; alert (R4) |
| readable | readable, matches | `mismatch` or `uncertain` | Open | `needs_review`, appearance noted; warning alert (P4) |
| readable | readable, matches | `match` or `unknown` | Open | nothing new |

Rows are checked top to bottom; every row is a test. A held session stays OPEN with
`exit_hold_reason` set; the held-vehicle panel (§7.3) shows both captures side by side.

**Unreadable versus no capture (R9).** A capture whose plate cannot be read, including one where the
recognizer ran and found no plate (`no_plate`), holds the barrier. **No capture** means the exit has
nothing to judge: no exit detection at that gate in `_latest_exit_detection`'s window, or a detection
whose `plate_issues` carries the new `inference_failed` (the node captured but its inference did not
run). Then the card opens the barrier as FR-1.5 requires, the session is flagged, and an
`exit_camera_outage` alert is raised; the alert is raised once per gate and stays open until that gate
next produces a capture, so an outage does not flood the alert list. The entry side has no such
exception: a vehicle that entered during an entry-camera outage has no readable entry plate, so it is
checked at the exit (unless its registered tag supplies the expected plate).

**This reverses part of decision B4 of plan 2b** (`docs/superpowers/specs/2026-09-17-sessions-rfid-2b-design.md`,
carried into FR-4.5 by 2c-5), under which a missing plate was "an unknown, never a mismatch", because
"treating it as one would strand every driver whenever a camera is dirty". The user's rule R4 now
holds instead, except during an outage (R9), so FR-1.5 (a Must: with the ANPR service stopped, a
card tap still opens the barrier) keeps holding. Against the risk B4 named, Claude adds an alert,
`gate_unreadable_streak`: three consecutive unreadable captures at one gate, or half of its last ten,
tells staff to check that camera (Claude's call).

**Release.** `POST /api/v1/sessions/{id}/release` (operators), with an optional note and an optional
exit plate typed by the guard:
- refuses a session that is not held (409);
- closes it as CLOSED with its fee, as a normal exit would;
- opens the exit barrier (`send_gate_command`, reason `released`);
- records the approver and the time on the session and in the audit log (R4).

It releases plate-mismatch holds too, so the two kinds of hold have one path. The manual gate open of
`gates.py` stays as the hardware override it is today.

**Only Release opens a held barrier** (Claude's call, from R4's "the approver carries the
responsibility"). Typing a plate for a session that is already held does not re-run the decision or
open anything; the held panel's Release form takes the typed plate instead. A held session leaves the
held state only by Release or by an operator's force-close. The review queue's confirm does not clear
`exit_hold_reason`, `mismatch_flag` or `needs_review` on a held session, so it cannot drop out of view
while the vehicle is still at the arm.

### 6.7 Appearance matching

When both the entry and the exit capture came through the recognizer (their detections carry a
recognition id), the backend compares them:
- **similarity:** the cosine of the two vehicles' embeddings;
- **colour compatibility:** the same colour, or neighbours among the achromatic colours (white–silver,
  silver–grey, grey–black);
- **type agreement** for cars.

Verdict: `mismatch` when the similarity is below the low threshold, or when both the colour and the
type disagree; `match` when the similarity is at or above the high threshold and the colours are
compatible; `uncertain` otherwise. When the two views differ (front at the entry, rear at the exit),
the similarity is ignored and the verdict comes from colour and type alone, at most `match`. Without
two embeddings the verdict is `unknown`; the mock and Unity always land here, so the simulation is
unaffected.

Frozen embeddings of this kind tell clearly different vehicles apart but see two white sedans as alike,
so the verdict is supporting evidence only. In §6.6 it never holds a barrier; it flags. Starting
similarity thresholds are set by the builder from sample pairs and documented, then calibrated with
labelled compare pairs.

### 6.8 Recognition settings

A single-row table, `GET` for operators and `PUT` for admins at `/api/v1/settings/recognition`,
audited: the read and high thresholds, the quality thresholds, the appearance thresholds, and the
streak alert's numbers. Defaults are §6.3's.

### 6.9 Sessions, the review queue, and the simulation

**Session facts** (migration `0006`): `plate_in_readable`, `plate_in_issues`, `plate_in_source`;
`plate_out_readable`, `plate_out_issues`; `exit_hold_reason`; `appearance_verdict` and
`appearance_score`; `released_by` and `released_at`. On detections: `origin` and `recognition_id`.

**At entry** (R5): an unreadable plate sets `needs_review`, stores the issues, and raises an info alert
naming them. The barrier still opens (FR-1.5). The session appears in the review queue with its entry
photo and the reasons.

**In the review queue**: confirming a session that is not held, with a plate typed or kept by staff,
sets `plate_in_source = manual` and makes the entry side readable. The original read stays in
`plate_in_original` (FR-3.9). An empty plate leaves the session unreadable. Held sessions follow §6.6's
release rule.

**The simulation.** The mock's `ENTRY_READ_FAILURE` is 0.05, and Unity's journeys copy it. About 30 %
of simulated vehicles carry registered tags (`FLEET_SHARE`), whose entry side §6.6 makes readable, so
under R4 roughly 12 vehicles an hour would be held at the exit. In the simulation nobody releases
them: each blocks its lane for the mock's 3-minute hold timeout, and stays OPEN and in the held panel
until the 2-hour simulated-session sweep. `EXIT_PLATE_MISMATCH` already adds about 3.4 such holds an
hour today, and R5 adds an info alert for every unreadable simulated entry.

**The simulated guard (R11).** The mock and Unity release their own held vehicles:
- A vehicle waiting at an exit arm with no OPEN draws a delay of 60–120 s, inside the mock's 180 s hold
  timeout. When the delay runs out, the simulator calls a new internal endpoint,
  `POST /api/internal/sim/release`, with the gate and the card UID, authorised by `SIM_CONTROL_TOKEN`
  like the existing `/api/internal/sim/reset`.
- The endpoint applies §6.6's release to the OPEN, held, **simulated** session with that card, and
  refuses anything else. The release is recorded as made by the simulator, not by a user.
- If an operator released the vehicle first, the endpoint answers 409 and the simulator ignores it.
- Both kinds of hold are released this way. The OPEN that follows lets the vehicle leave normally.
- Unity's journeys do the same in C#, under EditMode tests.
- `ENTRY_READ_FAILURE` stays 0.05, so a demo shows holds arriving and being released, and the held
  panel never fills with abandoned holds.

Unreadable simulated entries are flagged and listed in the review queue like real ones. They raise no
info alert (Claude's call: about twelve an hour would bury the real alerts).

### 6.10 Exporting confirmed uploads (G6)

`platform/backend/scripts/export_recognitions.py` (plan 4c) writes confirmed, usable recognitions to a
folder that `ml/` reads (`ml/data/collected/`, git-ignored), in the training formats:
- **body type and colour:** the vehicle crop and its label;
- **plate OCR:** the plate crop and its true string. The OCR is a character detector and needs
  character boxes, so the export **pseudo-labels** them: the current detector runs on the crop, and
  when its corrected reading equals the confirmed string, its boxes are written as the annotation.
  Crops it misread are exported with the string only and listed as needing boxes. Drawing those boxes
  by hand is out of scope (Claude's call).

The script runs inside the backend container, where the media volume is, and writes through a bind
mount or `docker cp` (builder's call).

---

## 7. The frontend

### 7.1 The recognition page (`/admin/recognition`, "Recognition" in the navigation)

- **Upload:** drag and drop, paste, or pick a file.
- **Result:** the image with the vehicle and plate boxes drawn on it; the main vehicle's panel:
  - the plate in its display form, laid out on one or two lines like the real plate, with its
    background class;
  - car or motorbike, and a car's body type with its top three as bars;
  - the colour name with a swatch of `color_hex`;
  - for every field, the confidence, the level badge, and the measured-confidence line of §6.4.
- **Quality checklist:** each check with pass, warn or fail, the measured value, the threshold, and a
  plain sentence ("Plate is 62 px wide; at least 100 px reads reliably").
- Other detected vehicles as tabs.
- **Actions:**
  - *Confirm / correct*: a prefilled form; Enter confirms, as in the review queue; "unusable image" is
    one of the options;
  - *Send as gate camera*: a gate picker and an optional card UID, then a link to the resulting session
    or the reason it is held;
  - *Compare with another image*.
- **History:** recent recognitions, filterable, with labelled and unlabelled marked.

### 7.2 Compare and evaluate

- **Compare:** two images side by side, the plate comparison, the class, type and colour agreement,
  the similarity and the verdict, and the sentence the exit decision would produce ("Barrier would
  hold: entry plate unreadable").
- **Evaluate:** a tab with the statistics of §6.4: the tables, the reliability table with its
  intervals, the effect of quality, the confusion matrices, and a model-version filter for the before
  and after of a retrain.

### 7.3 Held vehicles

A "Held at exit" panel on the live overview and at the top of the review queue: entry and exit
captures side by side, both plates and their readability with reasons, the appearance verdict, the
hold reason, and **Release** (operators) with an optional note. The admin WebSocket gains a
`session_held` event carrying the reason, alongside the existing `session_mismatch`.

### 7.4 Sessions and the review queue

The session sheet shows both captures side by side, the readability and issues of each, the
plate-source badge ("typed by staff"), the appearance verdict, and who released a held session. The
review queue gains an "entry plate unreadable" badge with the reasons, next to the existing ones.

### 7.5 Settings

A "Recognition" section with the thresholds of §6.8: editable by admins, read-only for others.

### 7.6 Language

New screens use English, like the rest of the dashboard (Claude's call). A Vietnamese dashboard would
be a pass over every page, not part of this plan.

---

## 8. The theme toggle

Tailwind already uses `darkMode: "class"`, and most pages carry `dark:` styles, but nothing ever adds
`dark` to `<html>`, so the dashboard never turns dark. The board sets its own `dark` wrapper and is
unaffected.

- **Choice:** light or dark. The first visit follows the operating system's preference; an explicit
  choice is stored in `localStorage` and wins thereafter (wrapped in try/catch: a blocked storage
  falls back to the system preference).
- **No flash:** a small inline script in the root layout's `<head>` sets the class before the first
  paint; `suppressHydrationWarning` is already on `<html>`.
- **Where:** the toggle sits in the sidebar footer beside "Sign out", in the mobile header, and on the
  login page.
- **Coverage:** every admin page and shared component is checked in both themes, and missing `dark:`
  styles are added: tables, inputs, sheets, badges, the Recharts colours (axes, grid, tooltips), and
  the lot plan, whose existing `theme` prop follows the current theme.
- **Tests:** the theme resolution (stored choice, system preference, blocked storage) is a pure
  function under the node tests in `frontend/tests/`.

This part depends on nothing else in the plan and can ship first.

---

## 9. Testing

- **Pure functions, by table:** every row of §6.6; readability and levels (§6.3); Wilson intervals
  against known values; the appearance verdict, including the view rule; character grouping into one
  or two rows; the colour naming of doc `03` §5; theme resolution.
- **Recognizer:** unit tests on small committed fixture images (synthetic plates and simple shapes,
  nothing real); tests that need the models are marked and skip when `models/` is empty, as the `db`
  tests skip without a server.
- **Backend `db` tests:** upload with a stubbed recognizer; send-to-gate at an entry with and without a
  card, and refused at a simulator-driven gate; the internal simulated release (held simulated session
  released, a real or already-released session refused); R5 end to end (unreadable entry → review → typed plate → matching exit opens); R4 (unreadable
  entry not fixed → exit held → release records the approver and closes with a fee); R9 (no exit
  capture, or `inference_failed` → the card opens, flagged, one outage alert per gate); the streak alert;
  the release refusing a session that is not held.
- **Frontend:** node tests for the badge logic and theme resolution; `tsc` and `next build` as today.
- **`check.py`:** `lint` covers `platform/recognizer/` and `ml/`; a new gate, `recognizer-tests`; the
  `contract` gate covers the new shapes, the JSON Schemas and the Unity DTOs. The GitHub workflow
  mirrors it.

---

## 10. Acceptance

1. `check.py` passes every gate.
2. The `ml/reports/` reports exist for the OCR and the body type, with baseline and trained numbers.
   The trained OCR beats the baseline on 2-line plates on the public test split; the body-type
   classifier reaches at least 85 % top-1 over its five types on its held-out split (FR-3.5's figure),
   and the `truck` rule is reported on its own.
3. On a throwaway stack (its own compose project and ports, never the live one): the user's phone
   photos upload and show results with levels and checks within the §5.4 budget; confirm and correct
   work; the statistics update; send-to-gate drives the R4, R5 and P4 rows of §6.6 end to end; a held
   vehicle is released from the panel and the approver is recorded.
4. Both themes are checked on every admin page and the login page, with screenshots; there is no flash
   on load; the choice survives a reload; the board is unchanged.
5. A first measured-confidence figure: at least 30 of the user's phone photos confirmed, and the
   evaluation tab shows their numbers, marked as phone photos (§2's anti-goal).
6. The live stack is updated only with the user's OK, after the merge (§12).

---

## 11. Docs

- **Doc `02`**: FR-4.5 rewritten for §6.6, with the reversal of B4 stated and R9's outage exception
  (FR-1.5 unchanged); new requirements for
  upload analysis (G1), the confidence analysis (P1), send-as-camera (P2), appearance matching (R3),
  the entry flag and typed plates (R5), the release with its recorded approver (R4), and the theme
  toggle. Revision-history row.
- **Doc `03`**: what was built against what §4 recommended (the character-detector OCR, SigLIP for
  body type, the motorbike colour cap), the quality checks, measured confidence, and the motorbike
  type decision (R2). Revision-history row.
- **Doc `06`**: the recognizer in the services list and §9's phases.
- **`platform/README.md`**: the service, the models and their fetch, `ml/`, the new gate.
- `test_doc_facts.py` keeps passing: the taxonomies do not change.

---

## 12. Rollout

After the merge, with the user's OK: build and start the recognizer, run migration `0006`, rebuild the
backend and frontend, and restart the mock with its simulated guard (R11). Rollback is the reverse: stop the
recognizer, downgrade to `0005`, and redeploy the previous images. The sessions held under R4 at
rollback time are released first. The demo script in `docs/demo/` is the user's and is not committed.

---

## 13. Plan shape

Five plans, in this order. 4a can run at any time.

| Plan | Contents | Depends on |
|---|---|---|
| **4a** Theme toggle | §8 | nothing |
| **4b** Models | `ml/`: datasets, the OCR, the body-type classifier, the colour rules, the baselines, the reports, the export and the manifest (§4) | nothing |
| **4c** Recognizer and recognition page | §5, §6.1–§6.4, §6.8, §6.10, §7.1, §7.2, §7.5 | 4b's manifest format; it can start on the baseline models (approach A's), which sit in the same model slots, and switch to 4b's when they land |
| **4d** Gate integration | §6.5–§6.7, §6.9 (including the simulated guard in the mock and Unity), §7.3, §7.4 | 4c |
| **4e** Docs and rollout | §11, §12 | 4d |

---

## 14. Risks

| Risk | Mitigation |
|---|---|
| Public 2-line character data is too thin | Synthetic plates (§4.2); the report states the split's composition |
| The CUDA build does not support the RTX 5060 or the host's Python | `ml/` has its own environment; 4b's first task proves a GPU training step |
| SigLIP is too slow on CPU | A smaller encoder or int8 export (§4.3), measured (§5.4) |
| Phone photos differ from everything trained on | That is what §6.3–§6.4 expose; the labelled uploads become the next training set (G6) |
| Dataset and model licences | Recorded per source in the manifest. Ultralytics is AGPL-3.0 and the fast-plate-ocr global model's data is CC-BY-NC-ND: acceptable for an academic pilot that redistributes nothing, and stated in doc `03` |
| A dirty camera holds every vehicle (B4's warning) | The streak alert (§6.6); the review queue lets staff fix entry plates while the vehicle is parked |
| Holds stall the simulation | The simulated guard (R11) |
| An upload and a simulated vehicle share a gate | Refused at simulator-driven gates (R10) |
| The throwaway stack collides with the live one | Its own compose project name and an absolute `-f`, as the `db` gate does |

---

## 15. Open questions for the user

All answered on 2026-11-24:
- **Q-A**, a complete exit outage → R9.
- **Q-B**, uploads at a gate the simulator drives → R10.
- **Q-C**, the simulation's unreleased holds → R11.

---

## 16. Clarifications made while planning

Recorded while writing plan 4b (2026-11-24 to 2026-11-25); each amends the section named.

- **Stage-2 whitelist (§4.1, §4.2).** There is no `ml/assets/vn_plate_rules.json`. The stage-2
  whitelist is `sp_schemas.plate.VALID_PROVINCE_CODES` plus the 30-class alphabet of the character
  detector, so the rules have one source, the one the backend already uses.
- **Layout of `ml/` (§4.1).** `ml/` is a package, `ml/spl_ml/`, with the folders of §4.1 inside it
  (`datasets/`, `train/`, `eval/`, `export/`); `reports/`, `data/` and `runs/` sit beside it.
- **No `fetch_models.py` (§4.3, §5).** `ml/spl_ml/export/export_all.py` produces every model file in
  `platform/recognizer/models/` and the manifest; the recognizer only verifies them against the
  manifest and downloads nothing.
- **The `truck` rule (§4.3).** No training source has a truck class, so the rule is measured, and
  its thresholds set, in plan 4c.
- **The colour threshold grid search (§4.4)** waits until confirmed uploads exist to tune on, so it
  is not in plan 4b.
- **Shared inference logic (§5).** It lives in `platform/recognizer/spl_recognizer/` from plan 4b
  on, and the evaluation scripts in `ml/` import it, so the service and the reports run the same
  code: `plate_text` (character boxes to a plate string), `colour` (the colour rules), `manifest`
  (the model manifest and its check), `preprocess` (each model's input recipe from the manifest's
  recorded `input`, and the detectors' output decoding) and `heads` (the body-type head's
  probabilities and the zero-shot logits). `ml/spl_ml/export/recipes.py` only re-exports
  `preprocess`, under the name the committed export report gives.

Recorded while writing plan 4c (2026-11-26). The values and how they were measured are in
`docs/superpowers/plans/2026-11-26-vehicle-recognition-4c-recognizer.md`, "Decisions recorded while
planning".

- **4c and 4d (§6.2, §7.2, §13).**
  - In 4c, `POST /recognitions/compare` returns the plate comparison, the agreements, the similarity
    and the appearance verdict.
  - What the exit decision would do with the pair is added by 4d, with §6.6.
  - Send-to-gate is 4d's.
- **Two migrations (§1.2, §6.9).** `0006` (4c) creates `recognitions` and `recognition_settings`.
  `0007` (4d) adds the session and detection columns.
- **Thresholds per field (§6.3, §6.8).** Read 0.70 and high 0.85 apply to the plate. The class, body
  type and colour each get their own read and high pair, because their scores are on different scales.
- **Sharpness and brightness thresholds (§6.3)** come from the 1,882 real train and validation plate
  regions of `ml/data/ocr`:
  - sharpness: warn below 750, fail below 300;
  - mean brightness: warn below 0.40, fail below 0.25;
  - glare (the fraction of the plate that is blown out): warn above 0.35, fail above 0.60.
- **Tilt (§6.3).** A 2-line plate fails above 15°, a 1-line plate above 20°. Both warn above 10°
  (4b follow-up 12). No deskew in 4c.
- **Appearance thresholds (§6.7)**: low 0.70 and high 0.90, from SigLIP 2 cosines of VTID2 pairs. To
  be recalibrated on labelled compare pairs.
- **The truck rule (§4.3).** COCO `truck` stands unless the head says `pickup` or `van_minibus` with
  p ≥ 0.85. Overlapping vehicle boxes are merged across classes before the five largest are kept.
- **Colour (§4.4).**
  - The level is capped at medium when the vehicle fills more than 85 % of the image, as it is for a
    motorbike (4b follow-up 1).
  - The threshold grid search still waits for confirmed uploads.
- **Export (§6.10).** Pseudo-labelled character boxes come from the boxes stored with the analysis,
  under the model version recorded with it.
- **Uploads (§6.2).**
  - HEIC is not accepted, and the limit is 50 megapixels.
  - Images are served only by an authenticated endpoint, and the public `/media` mount refuses
    `recognitions/`.

Recorded while writing plan 4d (2026-11-27). Details are in
`docs/superpowers/plans/2026-11-27-vehicle-recognition-4d-gate-integration.md`, "Decisions recorded
while planning".

- **Columns (§6.9).** Migration `0007` adds the session facts of §6.9 plus three more:
  `exit_capture_missing`, `released_by_sim`, and `appearance_score`. Detections gain `origin`,
  `recognition_id` (a plain integer, with no foreign key) and `plate_issues`, which R9 needs.
  Recognitions gain `sent_gate_id`, `sent_direction`, `sent_event_id` and `sent_session_id` (§6.2).
- **Readability of a node's event (§6.3).** A valid plate with no `plate_conf` counts as readable,
  because every current node sends a confidence. An upload's `plate_issues` come from its main plate's
  failed checks. Too dark and overexposed are read from the raw values, not from the merged brightness
  check.
- **Simulator-driven gates (R10).** A gate counts as simulator-driven when either:
  - a simulated camera detection (`origin = camera`) reached it in the last 300 s; or
  - its node is online with `fw_version` `2.0-sim` (the mock) or `unity-sim*` (Unity).
- **The streak alert (§6.6)** fires when a gate's three newest captures were all unreadable, or when
  at least 5 of its last 10 were. It is raised once per gate until someone acknowledges it, and
  simulated captures count. The outage alert is acknowledged by the system at that gate's next real
  exit capture.
- **The new alert kinds** and their severities:

  | Kind | Severity |
  |---|---|
  | `plate_unreadable` | critical |
  | `entry_plate_unreadable` | info |
  | `appearance_mismatch` | warning |
  | `exit_camera_outage` | critical |
  | `gate_unreadable_streak` | warning |

- **Compare (§7.2)** says what the exit decision would do, with image A as the entry and image B as
  the exit.
- **Unity's guard (R11)** is mirrored in C# under EditMode tests. The `unity` gate needs the user's
  Unity licence.

Recorded while writing and running plan 4e (2026-11-28 and 2026-11-29). Details are in
`docs/superpowers/plans/2026-11-28-vehicle-recognition-4e-docs-and-fixes.md`, "Decisions recorded
while planning".

- **Scope of 4e (§13).** The docs of §11, plus the 4d follow-ups that a guard or an operator would
  hit (the user's choice). The rollout of §12 had already happened: 4c went live on 2026-11-26 at
  `0006`, and 4d on 2026-11-28 at `0007`.
- **A typed plate (§6.6, §6.9).** A plate typed by staff counts as read whenever it is not empty,
  whatever its grammar, in the review queue and at release alike.
- **A plate typed on a held session** is recorded as typed by staff and changes nothing else: the
  session stays held, the decision is not re-run, and nothing opens.
- **Held order (§7.3).** The longest held first, by the time of the exit capture that held it, in the
  held panel and at the top of the review queue.
- **The `unity` gate** ran on 2026-11-28 with the user's licence: 96 EditMode tests, 97 after 4e.
