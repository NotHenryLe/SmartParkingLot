# ml - training workspace for the recognizer's models

A separate Python 3.12 GPU environment (RTX 5060; Blackwell needs CUDA 12.8 or later). It is not
part of the platform: `platform/check.py`'s `ml` gate runs its tests when `ml/.venv` exists and
skips otherwise, and CI does not run it (no GPU environment there). Data, caches, runs and the venv
are git-ignored. The reports in `ml/reports/` are committed; of `platform/recognizer/models/`, only
`manifest.json` (and its README) are: the model files are rebuilt by step 7 below and checked
against the manifest's SHA-256s.

`ml/` is a package, `ml/spl_ml/`, with these parts:

| Part | What it holds |
|---|---|
| `datasets/` | `winter2897`, `ocr_common`, `build_ocr`, `synthetic_plates` (the OCR set), `body_type` (the body-type set) and `gate_pairs` (lists of photo pairs for the gate check) |
| `train/` | `ocr_chars` (YOLO11n character detector) and `body_type` (SigLIP 2 embeddings, logistic-regression head, zero-shot text embeddings) |
| `eval/` | `plate` (trained against baseline), `latency`, `gate_pairs` (how often the vehicle check at the gates is wrong) and `report` (the shared report writer) |
| `export/` | `export_all` (every model file and the manifest), `parity`, and `recipes` (a re-export of `spl_recognizer.preprocess`, the name the export report gives) |
| `paths`, `gpu_check`, `metrics` | the data layout, a one-step GPU proof, and the Wilson interval, F1 and the like |

The inference logic that the service shares with these scripts lives in
`platform/recognizer/spl_recognizer/`: plate text, colour, the manifest, each model's pre- and
post-processing (`preprocess`) and the body-type heads (`heads`).

## Setup

Run from the repository root. The uv and Python caches go inside `ml/data/cache`, so nothing lands
on the C: drive. The commands below are Windows command-prompt (cmd) syntax; in another shell,
set the two variables its own way:

    set UV_CACHE_DIR=%CD%\ml\data\cache\uv
    set UV_PYTHON_INSTALL_DIR=%CD%\ml\data\cache\uv-python
    python -m pip install --user uv
    python -m uv python install 3.12
    python -m uv venv ml/.venv --python 3.12
    python -m uv pip install --python ml/.venv -r ml/requirements.lock --extra-index-url https://download.pytorch.org/whl/cu128 --index-strategy unsafe-best-match
    python -m uv pip install --python ml/.venv -e platform/shared/sp_schemas -e "platform/recognizer[dev,onnx]" -e "ml[roboflow]"

`ml/requirements.lock` pins every package at the version the models were built with: torch
2.11.0+cu128 on Python 3.12.16, transformers 5 (the export and the tests use its PIL image
processor and `Siglip2Tokenizer`), Ultralytics and the rest. Every line is an exact version, so
`unsafe-best-match` only lets uv take torch and torchvision's `+cu128` builds from the PyTorch index
and the rest from PyPI. The editable installs then add the three local packages and change nothing
else. After changing a dependency, write the lock again with
`python -m uv pip freeze --python ml/.venv`, leaving out the `-e` lines (they hold this checkout's
absolute path). A venv is tied to the checkout it was built in (its scripts hold absolute paths),
so a moved or copied checkout needs it rebuilt with the commands above.

Check the GPU: `ml/.venv/Scripts/python.exe -m spl_ml.gpu_check`

Tests: `ml/.venv/Scripts/python.exe -m pytest ml/tests -m "not gpu and not models"`. Tests marked
`models` need the trained files or the downloaded data; `platform/check.py --only ml` runs the first
group.

## Credentials

Two sources need the user's own token. Place them yourself; nothing in the repository or on a
command line holds a value.

| Source | Where | Without it |
|---|---|---|
| Kaggle (Cars Body Type Cropped) | `~/.kaggle/kaggle.json`, as Kaggle's "Create New Token" downloads it | `datasets.body_type` prints that Kaggle was skipped and builds from the other sources |
| Roboflow Universe | the `ROBOFLOW_API_KEY` environment variable | `datasets.build_ocr` prints that Roboflow was skipped; no Roboflow dataset is configured as a source yet either way |

The committed models were built without either (neither was present), so the body-type set is VTID2
plus Stanford Cars and the OCR set is winter2897 plus synthetic plates. Adding a source later means
re-running everything from the step that reads it.

## Rebuilding the models

Every command runs from the repository root, in this order. Python that reads `ml/data` runs with
`-I` (isolated mode), because downloaded data is untrusted. `PY` below is a placeholder for the
venv's Python, `ml/.venv/Scripts/python.exe`, not a variable to set. `<date>` is `YYYYMMDD` in a
run folder (`ml/runs/ocr-chars-20261124`) and `YYYY-MM-DD` in a report name
(`ml/reports/2026-11-24-plate-ocr.md`).

| Step | Command | Output |
|---|---|---|
| 1. OCR set | `PY -I -m spl_ml.datasets.build_ocr` | `ml/data/ocr/` (crops, labels, the split by plate string, `manifest.csv`, a contact sheet); the download is in `ml/data/raw/` |
| 2. Synthetic plates | `PY -I -m spl_ml.datasets.synthetic_plates --count 6000` | added to the training split of `ml/data/ocr/`; first downloads the font, Barlow Condensed Bold and its `OFL.txt`, from google/fonts at a pinned commit into `ml/data/fonts/` (`--font-only` downloads it and stops; the rendering tests skip without it) |
| 3. Train the character detector | `PY -I -m spl_ml.train.ocr_chars` | `ml/runs/ocr-chars-<date>/` (`weights/best.pt`, `summary.json`); `--batch 32` only after CUDA ran out of memory at 64 |
| 4. Evaluate it | `PY -I -m spl_ml.eval.plate --weights ml/runs/ocr-chars-<date>/weights/best.pt` | `ml/reports/<date>-plate-ocr.md` and `.json` |
| 5. Body-type set | `PY -I -m spl_ml.datasets.body_type` | `ml/data/body_type/` (images, `manifest.csv`, the split) |
| 6. Train and evaluate the head | `PY -I -m spl_ml.train.body_type` | `ml/runs/body_type/` (`body_type_head.npz`, `zero_shot_text.npz`) and `ml/reports/<date>-body-type.md` and `.json` |
| 7. Export | `PY -I -m spl_ml.export.export_all` | the six files and `manifest.json` in `platform/recognizer/models/`; intermediates in `ml/runs/export/`. The character detector is the `best.pt` the newest plate-ocr report evaluated (`--char-weights` names it explicitly); weights that report did not measure, by SHA-256, or outside the repository are refused |
| 8. Parity | `PY -I -m pytest ml/tests -m models -k export_parity` | pass or fail |
| 9. CPU latency | `PY -I -m spl_ml.eval.latency` | `ml/reports/<date>-export.md` and `.json` |

Notes:

- Every download the models were built from is pinned by SHA-256 (`spl_ml.downloads`): the
  winter2897 archive (`winter2897.ARCHIVE_SHA256`), the font and its licence
  (`synthetic_plates.FONT_FILES`, from google/fonts at `FONT_COMMIT`) and the fast-plate-ocr
  baseline (`plate.BASELINE_FILES`). A file that is not the pinned one is refused, with both
  hashes in the message, and never used; a refused download is deleted.
- Reports state their figures per plate and per image, with 95 % Wilson intervals, and label the
  test set. The figures are on public test splits, not on gate images; FR-3.1's 92 % is a target
  about real gate images and no report claims it.
- `export_all` produces every model file and the manifest. The recognizer only verifies them
  (`spl_recognizer.manifest.verify`); nothing downloads a model at service start.
- Export runs on the CPU and the YOLO files change hash on every export (Ultralytics writes the
  date into the file), so commit a new set of files only together with the manifest `export_all`
  wrote next to them.
- Run the latency step from a process that opts out of Windows power throttling (the script does):
  a windowless process is slowed about tenfold on this host.
- The encoder ships as fp32; the int8 copy in `ml/runs/export/` is far from it (lowest cosine
  0.6428) and is not used.

## Measuring the vehicle check at the gates

At the exit, the gate compares the vehicle with the photo taken at its entry. We want to know how
often this check is wrong. For that we need pairs of photos: the same vehicle twice, and two
different vehicles.

### How to photograph

A phone is enough. Before the first photo:

- Photograph a vehicle only **if its owner knows** about it.
- On an iPhone, open Settings, Camera, Formats and choose **Most Compatible**. The tool cannot read
  HEIC photos. It reads `.jpg`, `.jpeg` and `.png`.

Then, for the photos:

- Take **two photos of the rear** of each vehicle.
- Take them **at least an hour apart**, or in clearly different light.
- Get the **whole vehicle** in the picture.
- The **plate must be readable**.
- In about **half** of the vehicles, a rider sits on it. In some of those, the rider in the second
  photo is another person.
- Start with **130 motorbikes**. Then do **130 cars**. With 130 vehicles and no false hold, the
  95 % interval ends at 2.9 %.

You do not have to make pairs of different vehicles. The tool makes them from any two vehicles of
the same class.

### Where the files go

One folder for each vehicle, with its two photos. The folder can have any name, but each vehicle
needs its own.

    ml/data/raw/gate_pairs/
        motorbike/
            <any name>/
                1.jpg      the entry photo (first by name)
                2.jpg      the exit photo
        car/
            <any name>/
                1.jpg
                2.jpg
        models.csv         optional

The first photo by name is the entry photo. The names a phone gives are already in order of time.
A copy of the entry photo, such as a second download or an edited one, is left out, and the next
photo is the exit photo.

`models.csv` is for vehicles that look alike. Write the model and the colour of each vehicle you
know. The pairs of two vehicles with the same text are then reported on their own. The file has
these columns, and `vehicle` is the folder's name:

    vehicle_class,vehicle,model
    motorbike,<any name>,honda vision red

In Excel, save it as "CSV UTF-8", with commas.

**None of this goes into git.** The photos hold plates and faces. Everything under `ml/data/` is
ignored, so keep the photos there and nowhere else in the repository.

### Make the list

From the repository root, with `PY` as under "Rebuilding the models" above:

    PY -I -m spl_ml.datasets.gate_pairs own

It writes `ml/data/gate_pairs/own.csv` (the pairs) and `own.json` (what the list is). Read the
lines that start with `left out:`. Each one names a file or folder that is not in the list, and
why.

Until you have your own photos, there is a stand-in from public road photos (VTID2, downloaded by
step 5 above):

    PY -I -m spl_ml.datasets.gate_pairs vtid2

It takes two photos that look nearly the same to be one car. They are not gate photos: figures
from them show that the tool works, and decide nothing at a gate. Most of its pairs are one camera
frame saved twice, so they say almost nothing about how often the right vehicle is held. Its
plates are blurred, so they say nothing about reading plates.

### Measure

    PY -I -m spl_ml.eval.gate_pairs --pairs ml/data/gate_pairs/own.csv --name gate-pairs-own

It reads each photo once with the recognizer (one to two seconds a photo) and gives every pair to
the rules that the platform itself uses, with the settings it ships. It writes
`ml/reports/<date>-gate-pairs-own.md` and `.json`. Read the lines that start with `left out:`: each
one names a photo that could not be opened, and why. The tool refuses what a gate refuses, such as
a photo of more than 15 MB or 50 megapixels. The report itself names no photo, no plate and no
vehicle, so it can go into git.

How to read the report:

- **Read this first** says where the photos come from, and the main figures.
- **What the barrier would do**: for the same vehicle, "held" is a false hold: an honest driver has
  to wait for the guard. For different vehicles, "held" is a catch, "warned" opens the barrier and
  tells the guard, and "passed" is a swap that nobody notices.
- **A plate without a vehicle**: how often the plate was read but no vehicle was found around it. A
  gate holds such a vehicle too. This table counts photos.
- **Other values of `appearance_low`**: a higher value catches more and also holds more honest
  drivers. A value is chosen on one half of your vehicles and checked on the other half. Under it
  stands whether the check may hold with that value. This needs 130 vehicles in the second half
  alone, so with 130 vehicles in all the answer is no; with about 260 it can be yes.
- **May the check hold?** says yes when at least 130 pairs of the same vehicle give an interval that
  ends at or below 3 %. The answer for the look is for the shipped `appearance_low` only. A pair in
  which no vehicle was found does not count there. For the plate, a vehicle counts when its plate
  was readable in both photos, and it is a false hold when one of the two shows no vehicle around
  the plate. So a few vehicles more than 130 are useful.

The tool changes nothing. If the report leads to a change, an admin makes it on the Settings page,
under "Appearance":

- the switch "Hold motorbikes on low similarity" (`motorbike_similarity_hold`), when the look of
  motorbikes has a yes under "May the check hold?";
- the value "Appearance low" (`appearance_low`), when the chosen value has a yes of its own, under
  the table of values. One value serves cars and motorbikes.

## Retraining on collected images (G6, plan 4c)

Plan 4c's confirmed uploads and, since plan 5b, confirmed gate photos, exported by the platform
(spec section 6.10), become the next training data; the `source` column of the body-type and OCR
manifests says `upload` or `camera`. The path is: put the exported images and their confirmed labels
where the dataset modules read, add a source module for them to `datasets/` (as `winter2897` and
`body_type` do), then run the steps above from the one that reads it. Keep the public test split
unchanged so that old and new reports stay comparable, and report the uploads' own split separately,
per plate. Before adding a source, save the current test split's plate list
(`ml/data/ocr/manifest.csv`, the `split=test` rows) and compare it after the rebuild: a new source's
plate can join a near-duplicate group and rename it, which moves that group, test plates included,
to another split.

## Reports

| Report | Subject |
|---|---|
| `reports/2026-11-24-plate-ocr.md` | trained character detector against the global baseline, by line type |
| `reports/2026-12-24-colour-roi.md` | the colour rules before and after the front and rear bands moved below the glass, on hand-labelled cars |
| `reports/2026-11-24-body-type.md` | trained SigLIP 2 head against zero-shot, and the `other` rejection |
| `reports/2026-11-25-export.md` | each model file, its contract, parity and CPU latency |
| `reports/2026-12-24-gate-pairs-vtid2.md` | the vehicle check on public car photos: what it does with two different cars. Not gate photos, so it decides nothing. Measured before the colour fix |
| `reports/2026-12-24-gate-pairs-vtid2-new-colours.md` | the same pairs after the colour fix |
