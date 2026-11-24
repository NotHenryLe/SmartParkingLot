# Plan 4b: the recognition models — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Trained and baseline models for plate OCR (1-line and 2-line Vietnamese plates) and car body
type, the colour rules, all exported to ONNX with a committed manifest, plus evaluation reports with
before and after numbers.

**Architecture:** The inference-time logic that both training evaluation and the future service need
(assembling characters into a plate, naming a colour, checking the model manifest) goes in a new
package, `platform/recognizer/spl_recognizer/`. That way the evaluation measures exactly the code the
service will run (plan 4c builds the service around it). Training, data preparation, evaluation and
export live in `ml/`, a separate GPU environment on the host.

**Tech Stack:**
- Python 3.12 for `ml/` (uv-managed), with PyTorch CUDA 12.8+ builds for the RTX 5060;
- Ultralytics YOLO11, Hugging Face `transformers` (SigLIP 2), scikit-learn;
- onnx and onnxruntime, OpenCV (headless), NumPy, Pillow, imagehash, gdown;
- fast-plate-ocr and open-image-models for the baselines and the plate detector.

**Spec:** `docs/superpowers/specs/2026-11-24-vehicle-recognition-4-design.md` §3, §4, §10 item 2, §13 (plan 4b).

## Global Constraints

- Every model ships as ONNX (NFR-11). Model files are never committed;
  `platform/recognizer/models/manifest.json` is.
- No images, datasets or crops in git. `ml/data/`, `ml/runs/` and `platform/recognizer/models/*`
  (except `manifest.json` and `README.md`) are git-ignored.
- **Test splits are real images only.** Synthetic plates go into the training split, never into
  validation or test.
- Splits are 70/15/15 with seed 0. OCR splits are grouped by plate string; body-type splits are
  stratified by label after near-duplicate removal.
- No horizontal flips anywhere in OCR training (doc `03` §8): `fliplr=0.0`.
- The OCR character classes, in class-id order: `0123456789ABCDEFGHKLMNPSTUVXYZ` (30 classes). A
  source image labelled with any other character (`I`, `J`, `O`, `Q`, `R`, `W`) is dropped; `Đ` maps
  to `D`.
- The car body-type classifier has five classes: `sedan`, `suv_crossover`, `hatchback`, `pickup`,
  `van_minibus`. `truck` is not trained (spec §4.3). The source mapping: SUV/crossover →
  `suv_crossover`; van/minivan → `van_minibus`; cab/pickup → `pickup`; coupe/convertible → `sedan`;
  wagon → `hatchback`; anything else is dropped.
- `spl_recognizer` runs on Python 3.12 (the future Docker image) and 3.14 (the host's
  `platform/.venv`). Plate normalisation, correction and validation come from
  `sp_schemas.plate`, never a copy.
- Credentials never appear in the repo or on a command line. Kaggle reads `~/.kaggle/kaggle.json`,
  and Roboflow reads `ROBOFLOW_API_KEY`, both placed by the user.
- Caches and data go on drive D: (C: has about 41 GB free). `HF_HOME`, `TORCH_HOME`,
  `YOLO_CONFIG_DIR` and `UV_CACHE_DIR` point under `ml/data/cache/`.
- Every source's URL and licence is recorded in its dataset module and in the manifest. Public
  test-split figures are labelled as such. FR-3.1's 92 % is never claimed (spec §2 anti-goals).
- Every commit, including a subagent implementer's, ends with
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

- **A tilted 1-line plate** (a phone photo taken at an angle) must not be split into two rows. Test
  `test_tilted_one_line_plate_stays_one_row` in Task 1.
- **Two detections of different characters on the same spot** (`8` and `B`): one survives, the more
  confident. Test `test_dedupe_keeps_the_more_confident_overlap` in Task 1.
- **A very dark car**, whose paint is almost all below L* 10: the colour is `black`, not `other`. Test
  `test_near_black_paint_is_black` in Task 2.
- **A grayscale or 4-channel image** reaching the colour code: accepted, not a crash. Test
  `test_grayscale_and_bgra_inputs_are_accepted` in Task 2.
- **One car photo in two body-type sources** (the Kaggle set is Stanford-derived): it must not land in
  both train and test. Test `test_near_duplicates_across_sources_are_removed` in Task 8.

---

### Task 1: The recognizer package and plate assembly

**Files:**
- Create: `platform/recognizer/pyproject.toml`: name `spl-recognizer`, `requires-python = ">=3.12"`,
  dependencies `numpy>=2`, `opencv-python-headless>=4.10`, `pydantic>=2.9,<3`, `sp-schemas`; extras
  `dev = ["pytest>=8.3", "ruff>=0.16,<0.17"]` and `onnx = ["onnxruntime>=1.20"]`; `[tool.ruff]` with
  the backend's rules (line length 100, `py312`, `E F I UP B`)
- Create: `platform/recognizer/spl_recognizer/__init__.py`, `platform/recognizer/spl_recognizer/plate_text.py`
- Create: `platform/recognizer/tests/test_plate_text.py`
- Modify: `platform/check.py`: a gate `recognizer-tests` (pytest on `platform/recognizer/tests` with
  `PYTHONPATH` = recognizer and `sp_schemas`, as `gate_schemas_tests` does), added to `GATES` after
  `backend-tests` and to `PYTHON_GATES`. `gate_lint` also checks `platform/recognizer`. The preflight
  check of `PYTHON_MODULES` adds `numpy` and `cv2` when this gate is selected
- Modify: `.github/workflows/contract.yml`: a job mirroring `recognizer-tests`
- Modify: `.gitignore`: `ml/data/`, `ml/runs/`, `platform/recognizer/models/*`,
  `!platform/recognizer/models/manifest.json`, `!platform/recognizer/models/README.md`

**Interfaces:**
- Consumes: `sp_schemas.plate.normalise_plate`, `correct_positional`, `is_valid_plate`, `format_plate`;
  `sp_schemas.enums.PlateLineType`.
- Produces (`spl_recognizer.plate_text`):
  - `CHAR_CLASSES: str = "0123456789ABCDEFGHKLMNPSTUVXYZ"`: the class id is the index
  - `@dataclass(frozen=True) class CharBox: char: str; conf: float; x1: float; y1: float; x2: float; y2: float`,
    with properties `cx`, `cy` and `h`
  - `@dataclass(frozen=True) class PlateRead: raw: str; norm: str | None; display: str | None; line_type: PlateLineType; conf: float; valid: bool; char_confs: tuple[float, ...]`
  - `def dedupe(boxes: list[CharBox], iou: float = 0.7) -> list[CharBox]`
  - `def group_rows(boxes: list[CharBox]) -> list[list[CharBox]]`: one or two rows, top first, each
    left to right
  - `def read_plate(boxes: list[CharBox]) -> PlateRead | None`: `None` for no boxes

- [ ] **Step 1: Write the failing tests** (a helper `row(text, y, x0=0, w=10, h=20, conf=0.9)` builds `CharBox`es left to right)

```python
def test_one_line_car_plate():
    r = read_plate(row("51K12345", y=0))
    assert (r.raw, r.norm, r.display, r.line_type, r.valid) == (
        "51K12345", "51K12345", "51K-123.45", PlateLineType.SINGLE, True)

def test_two_line_motorbike_plate_in_any_order():
    boxes = row("59F1", y=0) + row("23456", y=40)
    random.Random(0).shuffle(boxes)
    r = read_plate(boxes)
    assert (r.norm, r.display, r.line_type) == ("59F123456", "59F1-234.56", PlateLineType.DOUBLE)

def test_tilted_one_line_plate_stays_one_row():
    boxes = [CharBox(c, 0.9, i * 10, i * 3, i * 10 + 9, i * 3 + 20) for i, c in enumerate("51K12345")]
    assert len(group_rows(boxes)) == 1

def test_corrector_runs_on_the_assembled_string():
    assert read_plate(row("S1K12345", y=0)).norm == "51K12345"

def test_dedupe_keeps_the_more_confident_overlap():
    a, b = CharBox("8", 0.9, 0, 0, 10, 20), CharBox("B", 0.6, 1, 0, 11, 20)
    assert dedupe([a, b]) == [a]

def test_confidence_is_the_weakest_character_times_validity():
    good = row("51K12345", y=0)
    good[3] = replace(good[3], conf=0.8)
    assert read_plate(good).conf == pytest.approx(0.8)
    bad = row("13K12345", y=0, conf=0.9)          # 13 is not a province code
    r = read_plate(bad)
    assert (r.valid, r.conf) == (False, pytest.approx(0.27))

def test_no_boxes_reads_nothing():
    assert read_plate([]) is None
```

- [ ] **Step 2: Run them and see them fail**

Run (from `platform/`): `.venv/Scripts/python.exe -m pip install -e recognizer[dev]` and then `.venv/Scripts/python.exe -m pytest recognizer/tests -q`
Expected: FAIL, `spl_recognizer.plate_text` does not exist.

- [ ] **Step 3: Implement `plate_text.py`**

`group_rows`:
1. Sort the boxes by `cy` and take the median height `h_med`.
2. Find the largest gap between consecutive `cy` values. If it is greater than `0.5 * h_med`, split
   into two rows there; otherwise there is one row.
3. Sort each row by `cx`.

`read_plate`:
1. `dedupe`, then `group_rows`. `raw` is the rows concatenated, top row first.
2. `norm = correct_positional(normalise_plate(raw))`; `valid = is_valid_plate(norm)`;
   `display = format_plate(norm)`.
3. `conf = min(char confs) × (1.0 if valid else 0.3)`.
4. `line_type` is `DOUBLE` for two rows, otherwise `SINGLE`.

`dedupe` is greedy by confidence with box IoU.

- [ ] **Step 4: Run the tests and the gates**

Run: `.venv/Scripts/python.exe -m pytest recognizer/tests -q`, then `.venv/Scripts/python.exe check.py --only lint,recognizer-tests`
Expected: 7 passed; both gates `passed`.

- [ ] **Step 5: Commit**

```bash
git add platform/recognizer platform/check.py .github/workflows/contract.yml .gitignore
git commit -m "feat: the recognizer package assembles detected characters into a 1- or 2-line plate"
```

---

### Task 2: The colour rules

**Files:**
- Create: `platform/recognizer/spl_recognizer/colour.py`
- Test: `platform/recognizer/tests/test_colour.py`

**Interfaces:**
- Consumes: `sp_schemas.enums.ColorName`, `VehicleClass`.
- Produces (`spl_recognizer.colour`):
  - `View = Literal["front", "rear", "side", "unknown"]` (plan 4c swaps in the `VehicleView` enum with the same values)
  - `@dataclass(frozen=True) class ColourRead: name: ColorName; hex: str; conf: float`
  - `def colour_roi(box: tuple[int, int, int, int], view: View, vehicle_class: VehicleClass) -> tuple[int, int, int, int]`
  - `def white_balance(bgr: np.ndarray, p: int = 6) -> np.ndarray` (Shades of Gray; `p=1` is gray world)
  - `def name_colour(h_deg: float, s: float, v: float) -> ColorName`
  - `def dominant_colour(bgr: np.ndarray, mask: np.ndarray | None = None, k: int = 3) -> tuple[tuple[int, int, int], float] | None`: the BGR centre and its share
  - `def read_colour(image: np.ndarray, box: tuple[int, int, int, int], view: View, vehicle_class: VehicleClass, plate_box: tuple[int, int, int, int] | None = None) -> ColourRead`

Pinned values (doc `03` §5, plus Claude's calls):
Boxes are `(x1, y1, x2, y2)` pixel corners everywhere, like `CharBox` and the detectors' output.

- **ROI** within a box with `x = x1`, `y = y1`, `w = x2 - x1` and `h = y2 - y1`. Horizontally it is
  always the central 60 %. Vertically:

  | View | Vertical band |
  |---|---|
  | `front` | `y+0.15h`–`y+0.45h` |
  | `rear` | `y+0.10h`–`y+0.35h` |
  | `side` or `unknown` | `y+0.25h`–`y+0.55h` |
  | motorbike, any view | `y+0.55h`–`y+0.85h`, below the rider |

- **Naming** (`h` in degrees, `s` and `v` in 0–1):

  | Condition | Name |
  |---|---|
  | `v < 0.22` | black |
  | `s < 0.18` and `v > 0.80` | white |
  | `s < 0.18` and `v > 0.55` | silver |
  | `s < 0.18` otherwise | grey |
  | `h < 15` or `h ≥ 345` | red |
  | `15 ≤ h < 45` and (`v < 0.55` or `s < 0.35`) | brown_beige |
  | `15 ≤ h < 45` otherwise | orange |
  | `45 ≤ h < 70` | yellow |
  | `70 ≤ h < 165` | green |
  | `165 ≤ h < 260` | blue |
  | `260 ≤ h < 345` | red |

- **Clustering:**
  1. Convert to CIELAB and drop pixels with L* > 95 or L* < 10. If fewer than 50 pixels remain, use
     them all (so near-black paint stays black).
  2. Run `cv2.kmeans` with k = 3, `KMEANS_PP_CENTERS`, 3 attempts, after `cv2.setRNGSeed(0)`, and
     take the largest cluster.
  3. Convert the cluster centre to HSV with `colorsys`.
- **Output:**
  - `conf` is the cluster's share; no usable pixels at all gives `ColourRead(OTHER, "#808080", 0.0)`;
  - `hex` is `#RRGGBB` of the centre;
  - white balance is applied to the whole image before the ROI is cut, so a large single-colour car
    is not pushed towards grey.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("hsv, name", [
    ((0, 0.0, 0.10), ColorName.BLACK), ((0, 0.05, 0.90), ColorName.WHITE),
    ((0, 0.05, 0.70), ColorName.SILVER), ((0, 0.05, 0.40), ColorName.GREY),
    ((5, 0.8, 0.8), ColorName.RED), ((350, 0.8, 0.8), ColorName.RED), ((300, 0.8, 0.8), ColorName.RED),
    ((30, 0.8, 0.8), ColorName.ORANGE), ((30, 0.8, 0.4), ColorName.BROWN_BEIGE),
    ((30, 0.25, 0.8), ColorName.BROWN_BEIGE), ((60, 0.8, 0.8), ColorName.YELLOW),
    ((120, 0.8, 0.6), ColorName.GREEN), ((220, 0.8, 0.6), ColorName.BLUE),
])
def test_name_colour(hsv, name):
    assert name_colour(*hsv) == name

def test_red_car_on_grey_background_reads_red():
    img = np.full((400, 600, 3), 128, np.uint8)
    img[100:300, 150:450] = (30, 30, 200)                       # BGR red body
    r = read_colour(img, (150, 100, 450, 300), "front", VehicleClass.CAR)
    assert r.name == ColorName.RED and r.conf > 0.8

def test_blue_cast_white_car_reads_white_after_white_balance():
    img = np.full((400, 600, 3), (255, 225, 225), np.uint8)     # bluish everywhere
    assert read_colour(img, (100, 50, 500, 350), "front", VehicleClass.CAR).name == ColorName.WHITE

def test_near_black_paint_is_black():
    img = np.full((300, 300, 3), 8, np.uint8)
    assert read_colour(img, (0, 0, 300, 300), "rear", VehicleClass.CAR).name == ColorName.BLACK

def test_plate_region_is_masked_out():
    img = np.full((400, 600, 3), (30, 30, 200), np.uint8)
    img[130:220, 200:400] = 255                                 # a big white plate in the ROI
    r = read_colour(img, (0, 0, 600, 400), "front", VehicleClass.CAR, plate_box=(200, 130, 400, 220))
    assert r.name == ColorName.RED

def test_motorbike_roi_is_below_the_rider():
    assert colour_roi((0, 0, 100, 200), "rear", VehicleClass.MOTORBIKE) == (20, 110, 80, 170)

def test_grayscale_and_bgra_inputs_are_accepted():
    gray = np.full((200, 200), 240, np.uint8)
    bgra = np.dstack([np.full((200, 200, 3), 240, np.uint8), np.full((200, 200), 255, np.uint8)])
    for img in (gray, bgra):
        assert read_colour(img, (0, 0, 200, 200), "front", VehicleClass.CAR).name == ColorName.WHITE
```

- [ ] **Step 2: Run them and see them fail**

Run: `.venv/Scripts/python.exe -m pytest recognizer/tests/test_colour.py -q`
Expected: FAIL, `spl_recognizer.colour` does not exist.

- [ ] **Step 3: Implement `colour.py`** to the pinned values above.

- [ ] **Step 4: Run the tests**

Run: `.venv/Scripts/python.exe -m pytest recognizer/tests -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add platform/recognizer
git commit -m "feat: the colour rules of doc 03 section 5, with white balance on the whole image"
```

---

### Task 3: The model manifest

**Files:**
- Create: `platform/recognizer/spl_recognizer/manifest.py`
- Create: `platform/recognizer/models/README.md` (what goes here, that only `manifest.json` is
  committed, and that `ml/` produces the files)
- Test: `platform/recognizer/tests/test_manifest.py`

**Interfaces:**
- Produces (`spl_recognizer.manifest`):
  - `ModelRole = Literal["vehicle_detector", "plate_detector", "char_detector", "image_encoder", "body_type_head", "zero_shot_text"]`
  - `class ModelEntry(BaseModel): file: str; version: str; sha256: str; source: str; licence: str; input: dict[str, Any]; output: str; classes: list[str] | None = None`
  - `class Manifest(BaseModel): schema_version: Literal[1]; models: dict[ModelRole, ModelEntry]`
  - `def sha256_file(path: Path) -> str`
  - `def load_manifest(path: Path) -> Manifest`
  - `def verify(manifest: Manifest, models_dir: Path) -> list[str]`: one plain sentence per problem
    ("char_detector: char_detector.onnx is missing", "image_encoder: SHA-256 mismatch"); empty means
    everything is in place

- [ ] **Step 1: Write the failing tests**

```python
def test_verify_accepts_matching_files(tmp_path):
    (tmp_path / "a.onnx").write_bytes(b"model")
    m = Manifest(schema_version=1, models={"char_detector": entry("a.onnx", sha256_file(tmp_path / "a.onnx"))})
    assert verify(m, tmp_path) == []

def test_verify_names_a_missing_file_and_a_hash_mismatch(tmp_path):
    (tmp_path / "b.onnx").write_bytes(b"changed")
    m = Manifest(schema_version=1, models={
        "char_detector": entry("a.onnx", "0" * 64), "image_encoder": entry("b.onnx", "0" * 64)})
    assert verify(m, tmp_path) == [
        "char_detector: a.onnx is missing", "image_encoder: SHA-256 mismatch for b.onnx"]

def test_an_unknown_role_is_refused(tmp_path):
    with pytest.raises(ValidationError):
        Manifest(schema_version=1, models={"mystery": entry("x.onnx", "0" * 64)})
```

- [ ] **Step 2: Run them and see them fail**

Run: `.venv/Scripts/python.exe -m pytest recognizer/tests/test_manifest.py -q`
Expected: FAIL, the module is missing.

- [ ] **Step 3: Implement `manifest.py`**

- [ ] **Step 4: Run the tests**

Run: `.venv/Scripts/python.exe -m pytest recognizer/tests -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add platform/recognizer
git commit -m "feat: a model manifest with a hash check, so the recognizer can refuse a wrong model"
```

---

### Task 4: The `ml/` workspace, its GPU environment, and the metrics

**Files:**
- Create: `ml/pyproject.toml`:
  - name `spl-ml`, `requires-python = ">=3.12,<3.13"`;
  - dependencies `ultralytics`, `transformers`, `onnx`, `onnxruntime`, `scikit-learn`,
    `opencv-python-headless`, `numpy`, `pillow`, `imagehash`, `gdown`, `kaggle`,
    `fast-plate-ocr[onnx]`, `open-image-models[onnx]`, `pytest`, `ruff>=0.16,<0.17`;
  - extra `roboflow`;
  - PyTorch is installed separately from the CUDA index (Step 3).
- Create: `ml/ruff.toml` (the rules of `platform/sim/ruff.toml`, with `known-first-party = ["spl_ml", "spl_recognizer"]`)
- Create: `ml/spl_ml/__init__.py`
- Create: `ml/spl_ml/paths.py`: `REPO`, `ML`, `DATA = ML / "data"`, `RUNS = ML / "runs"`,
  `REPORTS = ML / "reports"`, `MODELS_OUT = REPO / "platform/recognizer/models"`, and `use_d_drive_caches()`, which sets
  `HF_HOME`, `TORCH_HOME`, `YOLO_CONFIG_DIR` under `DATA / "cache"` unless already set
- Create: `ml/spl_ml/gpu_check.py`
- Create: `ml/spl_ml/metrics.py`
- Create: `ml/tests/test_metrics.py`, `ml/tests/conftest.py` (registers the markers `gpu` and `models`)
- Create: `ml/README.md` (setup only for now; Task 10 completes it)
- Modify: `platform/check.py`:
  - a gate `ml` that runs `ml/.venv/Scripts/python.exe -m pytest ml/tests -m "not gpu and not models"`,
    or the POSIX equivalent;
  - it returns `None` (skipped) with the reason when `ml/.venv` does not exist, like `gate_unity`;
  - it goes after `unity` in `GATES`;
  - `gate_lint` also checks `ml/`.

**Interfaces:**
- Produces (`spl_ml.metrics`):
  - `def edit_distance(a: str, b: str) -> int`
  - `def char_accuracy(pred: str | None, truth: str) -> float`: `max(0, 1 - edit_distance / len(truth))`; `None` → `0.0`
  - `def wilson_interval(k: int, n: int, z: float = 1.96) -> tuple[float, float]`: `n == 0` → `(0.0, 1.0)`

- [ ] **Step 1: Write the failing tests**

```python
def test_edit_distance():
    assert edit_distance("51K12345", "51K12346") == 1
    assert edit_distance("", "abc") == 3
    assert edit_distance("59F123456", "59F12345") == 1

def test_char_accuracy():
    assert char_accuracy(None, "51K12345") == 0.0
    assert char_accuracy("51K1234", "51K12345") == pytest.approx(1 - 1 / 8)
    assert char_accuracy("XXXXXXXXXXXX", "51K1234") == 0.0

def test_wilson_interval():
    assert wilson_interval(41, 45) == pytest.approx((0.7927, 0.9649), abs=1e-3)
    assert wilson_interval(0, 10) == pytest.approx((0.0, 0.2775), abs=1e-3)
    assert wilson_interval(0, 0) == (0.0, 1.0)
```

- [ ] **Step 2: Create the environment**

Run from the repo root:
- `python -m pip install --user uv`
- `uv python install 3.12`
- `uv venv ml/.venv --python 3.12`

Install PyTorch from the CUDA index; Blackwell (`sm_120`) needs CUDA 12.8 or later:
`uv pip install --python ml/.venv torch torchvision --index-url https://download.pytorch.org/whl/cu128`

Then install the rest:
`uv pip install --python ml/.venv -e platform/shared/sp_schemas -e "platform/recognizer[dev,onnx]" -e "ml[roboflow]"`

Set `UV_CACHE_DIR=D:\SmartParkingLot\ml\data\cache\uv` first so the downloads land on D:.
Expected: the installs finish without errors.

- [ ] **Step 3: Run the tests and see them fail**

Run: `ml/.venv/Scripts/python.exe -m pytest ml/tests -q`
Expected: FAIL, `spl_ml.metrics` does not exist.

- [ ] **Step 4: Implement `metrics.py` and `gpu_check.py`**

`gpu_check`:
- prints the torch version, `torch.cuda.is_available()`, the device name and its capability;
- runs 20 optimiser steps of a two-layer conv net on random 64×64 batches on `cuda:0`;
- exits 1 with a plain message if CUDA is unavailable.

Mark its test `gpu`.

- [ ] **Step 5: Prove the GPU and pass the gates**

Run: `ml/.venv/Scripts/python.exe -m spl_ml.gpu_check`, then `ml/.venv/Scripts/python.exe -m pytest ml/tests -q`, then (from `platform/`) `.venv/Scripts/python.exe check.py --only lint,ml`
Expected:
- `gpu_check` names the RTX 5060 with capability `(12, 0)` and finishes 20 steps;
- the metrics tests pass;
- both gates are `passed`.

If CUDA is unavailable, stop and report: plan 4b cannot train without it.

- [ ] **Step 6: Commit**

```bash
git add ml platform/check.py
git commit -m "feat: the ml workspace, a GPU environment proven on the RTX 5060, and the evaluation metrics"
```

---

### Task 5: The OCR dataset from real plates

**Files:**
- Create: `ml/spl_ml/datasets/__init__.py`
- Create: `ml/spl_ml/datasets/ocr_common.py`: read and write YOLO labels; remap a source's character
  names to `CHAR_CLASSES` (dropping images with an illegal character, `Đ` → `D`); the ground-truth
  string of a plate is the GT boxes through `group_rows`, concatenated, and must satisfy
  `is_valid_plate`, otherwise the image is dropped and counted
- Create: `ml/spl_ml/datasets/winter2897.py`:
  - `SOURCE_URL` is the dataset page,
    `https://github.com/winter2897/Real-time-Auto-License-Plate-Recognition-with-Jetson-Nano/blob/main/doc/dataset.md`;
  - `LICENCE = "none stated; used for research, not redistributed"`;
  - it downloads the recognition set in YOLO format with gdown, Drive file id
    `1Mdtfn39Jt53u9Y81jhoM-7pdQT7B_dF6`, into `ml/data/raw/winter2897/`.
- Create: `ml/spl_ml/datasets/build_ocr.py` (CLI)
- Test: `ml/tests/test_ocr_common.py`

**Interfaces:**
- Consumes: `spl_recognizer.plate_text.CHAR_CLASSES`, `CharBox`, `group_rows`; `sp_schemas.plate.is_valid_plate`.
- Produces:
  - `ml/data/ocr/` with `images/{train,val,test}/`, `labels/{train,val,test}/` and `data.yaml`
    (`names` = the 30 classes in order);
  - `ml/data/ocr/manifest.csv` with the columns `path,plate,line_type,source,split`;
  - in `ocr_common.py`: `def remap_char(name: str) -> str | None`, and
    `def ground_truth(boxes: list[CharBox]) -> tuple[str, PlateLineType] | None`, which is `None` when
    the joined string is not a valid plate;
  - `def split_by_plate(rows: list[dict], seed: int = 0) -> dict[str, list[dict]]` in `build_ocr.py`,
    keyed `train`, `val`, `test`.

- [ ] **Step 1: Write the failing tests**

```python
def test_remap_drops_illegal_characters_and_maps_d_stroke():
    assert remap_char("Đ") == "D"
    assert remap_char("O") is None

def test_ground_truth_string_comes_from_two_rows():
    boxes = yolo_boxes_for("59F1", row=0) + yolo_boxes_for("23456", row=1)
    assert ground_truth(boxes) == ("59F123456", PlateLineType.DOUBLE)

def test_the_same_plate_never_spans_two_splits():
    rows = [{"plate": f"51K1234{i % 20}", "path": f"{i}.jpg"} for i in range(200)]
    splits = split_by_plate(rows)
    seen = [{r["plate"] for r in splits[s]} for s in ("train", "val", "test")]
    assert not (seen[0] & seen[1] or seen[0] & seen[2] or seen[1] & seen[2])
```

- [ ] **Step 2: Run them and see them fail**

Run: `ml/.venv/Scripts/python.exe -m pytest ml/tests/test_ocr_common.py -q`
Expected: FAIL, the modules are missing.

- [ ] **Step 3: Implement**

Implement the modules. Then survey Roboflow Universe for character-level Vietnamese plate datasets.
A dataset qualifies when it has per-character boxes, a stated licence, and covers 2-line plates.

For each qualifying dataset, add a module like `winter2897.py`: it reads `ROBOFLOW_API_KEY` and
records its URL and licence. Skip Roboflow when the key is not set, saying so.

- [ ] **Step 4: Build and inspect**

Run: `ml/.venv/Scripts/python.exe -m spl_ml.datasets.build_ocr`
Expected: it prints the counts per split, line type and source, and the number dropped with each
reason.

It also writes a contact sheet of 30 random test crops with their strings to
`ml/data/ocr/contact_test.jpg`. Open it and check that the labels match the plates.

- **Below 1,500 real plates in total, or below 300 real 2-line plates:** carry on, since Task 6's
  synthetic plates cover training. Record the counts for the report.
- **Below 100 real 2-line test plates:** the 2-line comparison of Task 7 is too weak to judge. Stop and
  tell the user.

- [ ] **Step 5: Commit** (code only; `ml/data/` is ignored)

```bash
git add ml/spl_ml/datasets ml/tests/test_ocr_common.py
git commit -m "feat: the OCR dataset is built from real Vietnamese plates, split by plate"
```

---

### Task 6: Synthetic plates for training

**Files:**
- Create: `ml/spl_ml/datasets/synthetic_plates.py` (library and CLI)
- Test: `ml/tests/test_synthetic_plates.py`

**Interfaces:**
- Consumes: `CHAR_CLASSES`, `CharBox`, `read_plate` (Task 1); `VALID_PROVINCE_CODES`, `is_valid_plate`.
- Produces:
  - `Form = Literal["NN-AA/NNN.NN", "NN-A/NNN.NN", "NN-AA/NNNN", "NN-A/NNNN", "NN-AN/NNN.NN"]`: the
    five printed forms of doc `03` §2
  - `Layout = Literal["one_line", "two_line_car", "two_line_moto"]`
  - `def random_plate(rng: random.Random, form: Form) -> str`: a normalised plate whose series letters
    come from `CHAR_CLASSES`' letters
  - `def render_plate(norm: str, layout: Layout, rng: random.Random) -> tuple[PIL.Image.Image, list[CharBox]]`:
    boxes for alphanumerics only, never for `-` or `.`
  - `def augment(img, boxes, rng) -> tuple[PIL.Image.Image, list[CharBox]]`: perspective up to ±20°,
    rotation ±7°, blur, noise, brightness and contrast, JPEG quality 30–90; boxes transformed with the
    image
  - CLI: `python -m spl_ml.datasets.synthetic_plates --count 6000`. It writes 40 % `one_line`, 30 %
    `two_line_car` and 30 % `two_line_moto` into the **train** split as `synth_*.jpg` with labels, and
    appends to `manifest.csv` with `source=synthetic`.

Rendering:
- **Font:** an OFL-licensed condensed sans from Google Fonts (for example Oswald or Barlow Condensed),
  downloaded into `ml/data/fonts/`. Its name and licence are recorded in the module.
- **Plate:** a white background (10 % yellow) with a black border.
- **Text layout:**

  | Layout | Text |
  |---|---|
  | `one_line` | `51K-123.45` |
  | `two_line_car` | `51K` over `123.45` |
  | `two_line_moto` | `59-F1` over `234.56` |

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("form", get_args(Form))
def test_random_plates_are_valid(form):
    rng = random.Random(0)
    assert all(is_valid_plate(random_plate(rng, form)) for _ in range(200))

@pytest.mark.parametrize("layout, lines", [("one_line", 1), ("two_line_car", 2), ("two_line_moto", 2)])
def test_rendered_boxes_read_back_to_the_plate(layout, lines):
    rng = random.Random(1)
    norm = "59F123456" if layout == "two_line_moto" else "51K12345"
    img, boxes = render_plate(norm, layout, rng)
    assert len(boxes) == len(norm)
    assert all(0 <= b.x1 < b.x2 <= img.width and 0 <= b.y1 < b.y2 <= img.height for b in boxes)
    r = read_plate(boxes)
    assert r.norm == norm and len(group_rows(boxes)) == lines

def test_augmented_boxes_stay_inside_and_still_read_back():
    rng = random.Random(2)
    img, boxes = augment(*render_plate("51K12345", "one_line", rng), rng)
    assert read_plate(boxes).norm == "51K12345"
```

- [ ] **Step 2: Run them and see them fail**

Run: `ml/.venv/Scripts/python.exe -m pytest ml/tests/test_synthetic_plates.py -q`
Expected: FAIL, the module is missing.

- [ ] **Step 3: Implement `synthetic_plates.py`**

- [ ] **Step 4: Run the tests and generate the plates**

Run: `ml/.venv/Scripts/python.exe -m pytest ml/tests -q -m "not gpu and not models"`, then `ml/.venv/Scripts/python.exe -m spl_ml.datasets.synthetic_plates --count 6000`
Expected: the tests pass. 6,000 images are written to the train split. A contact sheet of 30 synthetic
plates goes to `ml/data/ocr/contact_synth.jpg`; open it and check that the plates look like plates
and the boxes fit the characters.

- [ ] **Step 5: Commit**

```bash
git add ml/spl_ml/datasets/synthetic_plates.py ml/tests/test_synthetic_plates.py
git commit -m "feat: synthetic 1- and 2-line plates in all five printed forms, for training only"
```

---

### Task 7: Train the character detector and compare it with the baseline

**Files:**
- Create: `ml/spl_ml/train/__init__.py`, `ml/spl_ml/train/ocr_chars.py` (CLI)
- Create: `ml/spl_ml/eval/__init__.py`, `ml/spl_ml/eval/report.py`, `ml/spl_ml/eval/plate.py` (CLI)
- Create: `ml/reports/<date>-plate-ocr.md` and `.json` (generated, committed)
- Test: `ml/tests/test_report.py`

**Interfaces:**
- Consumes: `ml/data/ocr/` (Tasks 5 and 6); `read_plate`, `CharBox`, `CHAR_CLASSES`; `edit_distance`,
  `char_accuracy`, `wilson_interval`.
- Produces:
  - the trained weights `ml/runs/ocr-chars-<date>/weights/best.pt`;
  - `def write_report(name: str, title: str, sections: list[tuple[str, str]], data: dict) -> Path` in
    `spl_ml.eval.report`: writes `ml/reports/<date>-<name>.md` and `.json`, and the markdown begins
    with the date, the git commit and the test sets used;
  - `def score_plates(pairs: list[tuple[str | None, str, PlateLineType]]) -> dict` in
    `spl_ml.eval.plate`. Each pair is a prediction, the truth and the line type. The result is keyed
    `"all"`, `"single"` and `"double"`, each holding `{"n", "exact", "exact_ci", "char_accuracy"}`, where
    `char_accuracy` is the mean.

- [ ] **Step 1: Write the failing test** (for the scoring, not the training)

```python
def test_score_plates_splits_by_line_type():
    pairs = [("51K12345", "51K12345", SINGLE), (None, "59F123456", DOUBLE), ("59F123456", "59F123456", DOUBLE)]
    s = score_plates(pairs)
    assert s["all"]["exact"] == pytest.approx(2 / 3)
    assert s["double"]["exact"] == pytest.approx(1 / 2) and s["double"]["n"] == 2
    assert s["single"]["char_accuracy"] == 1.0
    assert s["all"]["exact_ci"] == pytest.approx(wilson_interval(2, 3), abs=1e-9)
```

- [ ] **Step 2: Run it and see it fail**

Run: `ml/.venv/Scripts/python.exe -m pytest ml/tests/test_report.py -q`
Expected: FAIL.

- [ ] **Step 3: Implement `report.py`, `score_plates`, and the trainer**

The trainer calls `YOLO("yolo11n.pt").train(...)` with these arguments:
- `data=ml/data/ocr/data.yaml`, `imgsz=320`, `epochs=120`, `patience=25`, `batch=64`;
- `fliplr=0.0`, `mosaic=0.5`, `degrees=7`, `perspective=0.0005`, `seed=0`, `device=0`;
- `project=ml/runs`, `name=ocr-chars-<date>`.

The evaluator does the following:
- **Trained model:** predict on each test crop (conf 0.25, IoU 0.5), turn the predictions into
  `CharBox`es, and run `read_plate`. The prediction is `.norm`; the truth is `manifest.csv`'s plate.
- **Baseline:** fast-plate-ocr `LicensePlateRecognizer("cct-s-v2-global-model")`, its output passed
  through `normalise_plate` and `correct_positional`. For a 2-line crop it reads both the whole crop and
  the top and bottom halves joined, and takes the first of the two that is a valid plate (the whole
  crop when neither is).
- **Report:** both models' `score_plates`, the per-character confusion matrix of the trained model, its
  inference time per crop, the test set's composition (sources, 1-line and 2-line counts, "public test
  split" wording), and the licences.

- [ ] **Step 4: Train, evaluate, check**

Run: `ml/.venv/Scripts/python.exe -m spl_ml.train.ocr_chars`, then `ml/.venv/Scripts/python.exe -m spl_ml.eval.plate --weights ml/runs/ocr-chars-<date>/weights/best.pt`
Expected: training ends with a validation mAP50 printed; the report is written.

**Acceptance (spec §10.2):** the trained model's 2-line exact match is higher than the baseline's. If
it is not, stop and report both numbers to the user; do not tune on the test split.

- [ ] **Step 5: Commit**

```bash
git add ml/spl_ml/train ml/spl_ml/eval ml/tests/test_report.py ml/reports
git commit -m "feat: a trained character detector reads 2-line plates, measured against the global OCR baseline"
```

---

### Task 8: The car body-type classifier

**Files:**
- Create: `ml/spl_ml/datasets/body_type.py`, with one function per source:
  - Kaggle `ademboukhris/cars-body-type-cropped` (CC0), skipped with a printed instruction when
    `~/.kaggle/kaggle.json` is absent;
  - Mendeley VTID2 (`https://data.mendeley.com/datasets/htsngg9tpc`, CC BY 4.0). Its `other` images go
    to `ml/data/body_type/negatives/`;
  - Stanford Cars from a Hugging Face mirror that keeps the class names (the implementer picks one and
    records its id). Mapping is by keyword in the class name.
- Create: `ml/spl_ml/train/body_type.py` (CLI)
- Create: `ml/reports/<date>-body-type.md` and `.json` (generated, committed)
- Test: `ml/tests/test_body_type.py`

**Interfaces:**
- Consumes: `wilson_interval`, `write_report` (Tasks 4 and 7).
- Produces:
  - `def map_label(source_label: str) -> str | None` (the Global Constraints mapping;
    case-insensitive keyword match; `None` drops the image)
  - `def dedupe_near_duplicates(items: list[tuple[Path, str]], max_distance: int = 4) -> list[tuple[Path, str]]`:
    perceptual hash, keeping the first of each group
  - `ml/data/body_type/{train,val,test}/<label>/*.jpg` and `manifest.csv`
  - `ml/runs/body_type/body_type_head.npz` with the keys:
    - `coef` `[5, D]` and `intercept` `[5]`;
    - `classes` (the five names);
    - `other_threshold`;
    - `encoder` (the Hugging Face id).
  - `ml/runs/body_type/zero_shot_text.npz`: L2-normalised text embeddings for the zero-shot body-type
    prompts (`"a photo of a sedan car"`, `"a photo of an SUV"`, `"a photo of a hatchback car"`,
    `"a photo of a pickup truck"`, `"a photo of a van"`) and the view prompts
    (`"a photo of the front of a vehicle"`, `"a photo of the rear of a vehicle"`,
    `"a photo of the side of a vehicle"`), with their labels

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("src, label", [
    ("Chevrolet Tahoe Hybrid SUV 2012", "suv_crossover"), ("Ford E-Series Wagon Van 2012", "van_minibus"),
    ("Dodge Caravan Minivan 1997", "van_minibus"), ("Dodge Ram Pickup 3500 Crew Cab 2010", "pickup"),
    ("BMW M3 Coupe 2012", "sedan"), ("Audi RS 4 Convertible 2008", "sedan"),
    ("Audi S4 Sedan 2012", "sedan"), ("Dodge Magnum Wagon 2008", "hatchback"),
    ("hatchback", "hatchback"), ("pick-up", "pickup"), ("other", None), ("Bugatti Veyron 16.4", None),
])
def test_map_label(src, label):
    assert map_label(src) == label

def test_near_duplicates_across_sources_are_removed(tmp_path):
    a = tmp_path / "kaggle.jpg"; b = tmp_path / "stanford.jpg"; c = tmp_path / "other.jpg"
    make_image(a, seed=0); make_image(b, seed=0, jpeg_quality=70); make_image(c, seed=5)
    kept = dedupe_near_duplicates([(a, "sedan"), (b, "sedan"), (c, "pickup")])
    assert [p.name for p, _ in kept] == ["kaggle.jpg", "other.jpg"]
```

Order the `map_label` keywords so the most specific wins. A Stanford name such as "Wagon Van"
contains two keywords, and `van` beats `wagon`.

- [ ] **Step 2: Run them and see them fail**

Run: `ml/.venv/Scripts/python.exe -m pytest ml/tests/test_body_type.py -q`
Expected: FAIL.

- [ ] **Step 3: Implement the dataset builder and the trainer**

The trainer:
- embeds every image with SigLIP 2 `google/siglip2-base-patch16-224` (`get_image_features`, then L2
  normalisation), caching the embeddings in `ml/data/body_type/features/`;
- fits `LogisticRegression(class_weight="balanced", max_iter=2000)`, choosing `C` from
  `[0.1, 0.3, 1, 3, 10]` by validation macro-F1;
- sets `other_threshold` to the 5th percentile of the top probability over the correctly classified
  validation images;
- scores the zero-shot baseline as the argmax of the image–text logits over the five body-type
  prompts.

The report carries:
- for both models, the five-class top-1 with its Wilson interval, macro-F1, per-class F1 and the
  confusion matrix;
- the share of in-class test images rejected as `other`, and the share of the negatives rejected;
- the dataset sizes after deduplication, and the licences.

It also states that the `truck` rule is measured in plan 4c, since no truck set exists (spec §16).

- [ ] **Step 4: Build, train, check**

Run: `ml/.venv/Scripts/python.exe -m spl_ml.datasets.body_type`, then `ml/.venv/Scripts/python.exe -m spl_ml.train.body_type`
Expected: the counts per split and label are printed, and the report is written.

**Acceptance (spec §10.2):** the five-class top-1 on the test split is at least 85 %. Below that, stop
and report to the user with the confusion matrix.

- [ ] **Step 5: Commit**

```bash
git add ml/spl_ml ml/tests/test_body_type.py ml/reports
git commit -m "feat: a five-type car body classifier on frozen SigLIP 2 features, with its zero-shot baseline"
```

---

### Task 9: Export every model to ONNX, with the manifest

**Files:**
- Create: `ml/spl_ml/export/__init__.py`, `ml/spl_ml/export/export_all.py` (CLI)
- Create: `ml/spl_ml/eval/latency.py`
- Create: `ml/tests/test_export_parity.py` (marked `models`)
- Create: `platform/recognizer/models/manifest.json` (generated, committed)
- Create: `ml/reports/<date>-export.md` (generated, committed)

**Interfaces:**
- Consumes: `Manifest`, `ModelEntry`, `sha256_file` (Task 3); the outputs of Tasks 7 and 8.
- Produces in `platform/recognizer/models/` (git-ignored except the manifest), one entry per
  `ModelRole`:

| Role | File | Made from | `input` / `output` recorded |
|---|---|---|---|
| `vehicle_detector` | `vehicle_detector.onnx` | `YOLO("yolo11s.pt").export(format="onnx", imgsz=640, opset=17, simplify=True, nms=True)` | 640 letterbox, RGB 0–1; NMS output `[N, 6]` xyxy, conf, class; `classes` = COCO names, of which the recognizer uses `car`, `motorcycle`, `bus` and `truck` |
| `plate_detector` | `plate_detector.onnx` | open-image-models `yolo-v9-t-640-license-plate-end2end` (the ONNX file its package downloads, copied) | its own input and end-to-end output format, read from the package |
| `char_detector` | `char_detector.onnx` | Task 7's `best.pt`, exported as for the vehicle detector at `imgsz=320` | `classes` = `CHAR_CLASSES` in order |
| `image_encoder` | `image_encoder.onnx` | the SigLIP 2 vision tower, `torch.onnx.export`, opset 17, dynamic batch | `pixel_values` `[N,3,224,224]` with the processor's resize, rescale and normalisation recorded exactly; `image_embeds` `[N, D]`, not normalised |
| `body_type_head` | `body_type_head.npz` | Task 8 | `classes`, `other_threshold` |
| `zero_shot_text` | `zero_shot_text.npz` | Task 8 | the prompt labels |

Only if `nms=True` is not supported by the installed Ultralytics: export without it, record
`output = "raw"` and the tensor layout, and say so in the report so plan 4c adds NMS.

- [ ] **Step 1: Write the parity tests** (marked `models`, skipped when the files are absent)

```python
def test_char_detector_onnx_reads_like_the_pytorch_model():
    agree = sum(onnx_read(c) == torch_read(c) for c in test_crops(n=40))
    assert agree >= 38                                   # ≥ 95 % identical plate strings

def test_image_encoder_onnx_matches_transformers():
    for img in sample_images(n=10):
        assert cosine(onnx_embed(img), hf_embed(img)) >= 0.999

def test_manifest_verifies():
    assert verify(load_manifest(MODELS_OUT / "manifest.json"), MODELS_OUT) == []
```

`onnx_embed` does its own NumPy preprocessing from the manifest's recorded `input`. This is the
preprocessing plan 4c will use, so the test proves the recipe as well as the export.

- [ ] **Step 2: Run them and see them skip** (the models do not exist yet)

Run: `ml/.venv/Scripts/python.exe -m pytest ml/tests/test_export_parity.py -q`
Expected: 3 skipped.

- [ ] **Step 3: Implement `export_all.py` and `latency.py`**

`export_all.py` writes each file and then `manifest.json` (through `Manifest`, so it validates). For
each entry:
- `version` is `<role>-<YYYYMMDD>`, or the upstream version for an unmodified model;
- `licence` comes from these values:

  | Model | `licence` |
  |---|---|
  | YOLO11 | `"AGPL-3.0 (Ultralytics)"` |
  | Plate detector | `"MIT (open-image-models)"` |
  | SigLIP 2 | `"Apache-2.0"` |
  | Character detector | `"AGPL-3.0 (trained with Ultralytics); data: winter2897 (no licence stated), Roboflow sets as recorded, synthetic"` |
  | Body-type head | the datasets' licences |

`latency.py` runs each ONNX model 20 times with onnxruntime on the CPU, on a 1920×1080 and a
4000×3000 synthetic image (resized to each model's input), and records p50 and p95.

**Choosing the encoder file.** Also produce an int8 copy with
`onnxruntime.quantization.quantize_dynamic`. If five encoder runs at p95 take more than 1.0 s in
total, ship the int8 file instead of the fp32 one, but only if its cosine against transformers is at
least 0.99 on the 10 samples. Record the decision in the report.

- [ ] **Step 4: Export and check**

Run: `ml/.venv/Scripts/python.exe -m spl_ml.export.export_all`, then `ml/.venv/Scripts/python.exe -m pytest ml/tests/test_export_parity.py -q`, then `ml/.venv/Scripts/python.exe -m spl_ml.eval.latency`
Expected: six entries written, 3 parity tests passed, the latency table in `ml/reports/<date>-export.md`.

- [ ] **Step 5: Commit**

```bash
git add ml/spl_ml/export ml/spl_ml/eval/latency.py ml/tests/test_export_parity.py platform/recognizer/models/manifest.json ml/reports
git commit -m "feat: every recognition model exported to ONNX, hashed in the manifest, with CPU latency"
```

---

### Task 10: Close the plan

**Files:**
- Modify: `ml/README.md`: setup (uv, the Python 3.12 environment, PyTorch from the cu128 index,
  caches on D:), credentials (`~/.kaggle/kaggle.json`, `ROBOFLOW_API_KEY`), the commands of Tasks 5–9
  in order, where every output lands, and how to retrain on collected images later (spec G6, plan 4c)
- Modify: `platform/README.md`:
  - the prerequisites gain `-e recognizer[dev]`;
  - the gate table gains `recognizer-tests` and `ml` (skipped without `ml/.venv`);
  - "eight gates" becomes ten.
- Modify: `docs/superpowers/specs/2026-11-24-vehicle-recognition-4-design.md` §16 gains:
  - the stage-2 whitelist is `sp_schemas.plate.VALID_PROVINCE_CODES` plus the 30-class alphabet, not a
    `vn_plate_rules.json`;
  - `ml/` is a package, `ml/spl_ml/`, with the folders of §4.1 inside it;
  - there is no `fetch_models.py`: `ml/spl_ml/export/export_all.py` produces every model file and the
    manifest, and the recognizer only verifies them;
  - the `truck` rule is measured in plan 4c;
  - the colour threshold grid search (§4.4) waits until confirmed uploads exist to tune on, so it is
    not in plan 4b;
  - the shared inference logic lives in `platform/recognizer/spl_recognizer/` from plan 4b on.

- [ ] **Step 1: Write the docs above.**

- [ ] **Step 2: Run every gate**

Run (from `platform/`): `.venv/Scripts/python.exe check.py`
Expected: every gate `passed`, or `skipped` only where its tool is absent.

- [ ] **Step 3: Commit**

```bash
git add ml/README.md platform/README.md docs/superpowers/specs/2026-11-24-vehicle-recognition-4-design.md
git commit -m "docs: plan 4b's models, how to rebuild them, and what changed from the spec"
```

Then tell the user the headline numbers from the three reports (OCR trained against baseline by line
type, body type trained against zero-shot, CPU latency), with links to the reports.
