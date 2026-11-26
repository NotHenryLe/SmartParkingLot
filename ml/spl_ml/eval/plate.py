"""Plate OCR on the public test split: the trained character detector against the global baseline.

    python -m spl_ml.eval.plate --weights ml/runs/ocr-chars-<YYYYMMDD>/weights/best.pt

Each model reads every test crop once:
- the trained detector predicts character boxes (conf 0.25, IoU 0.5) and `read_plate` assembles
  them; the prediction is the read's `.norm`;
- the baseline is fast-plate-ocr's `cct-s-v2-global-model`, its text passed through
  `normalise_plate` and `correct_positional`. For a 2-line crop it also reads the top and bottom
  halves and joins them, and takes the first of the two readings that is a valid plate (the whole
  crop's when neither is). It is told the true line type, which only helps it.

The truth is manifest.csv's plate. The report (spl_ml.eval.report) scores both models per image and
per plate, since the test split holds several frames of most plates: per plate, a plate is read
exactly when most of its frames are (a tie counts as wrong). Acceptance (spec section 10.2, read
per plate): the trained model's 2-line exact match is higher than the baseline's.
"""

import argparse
import csv
import hashlib
import json
import platform
import statistics
import time
from collections import Counter, defaultdict
from collections.abc import Iterable
from importlib import metadata
from pathlib import Path

from sp_schemas.enums import PlateLineType
from sp_schemas.plate import correct_positional, is_valid_plate, normalise_plate

from spl_ml.downloads import check_pinned
from spl_ml.eval.report import write_report
from spl_ml.metrics import char_accuracy, wilson_interval
from spl_ml.paths import DATA, REPO, repo_relative_text, use_d_drive_caches

OCR = DATA / "ocr"
MANIFEST = OCR / "manifest.csv"
CONF = 0.25
IOU = 0.5
#: Predictions on the first crop before the clock starts.
WARMUP = 3
GROUPS = ("all", "single", "double")
LINES = {"all": "all", "single": "1-line", "double": "2-line"}

BASELINE = "cct-s-v2-global-model"
BASELINE_CACHE = DATA / "cache" / "fast-plate-ocr"
BASELINE_REPO = "https://github.com/ankandrew/fast-plate-ocr"
#: The baseline's files as the package downloaded them on 2026-11-24, which the report measured.
BASELINE_FILES = {
    "cct_s_v2_global.onnx": "384bbbd2cea3ef54761d3df70822ef3a349ee1a112aeafddbe0e3ba06bc6e47b",
    "cct_s_v2_global_plate_config.yaml": (
        "0335c74a305173bb6f393efed0fde03cadeaa0b649ed8e19f431016d8232d0a6"
    ),
}
BASELINE_LICENCE = (
    "the package's code is MIT; its model zoo page, README and `arg-plates` release state no"
    " licence for the weights or their training data (checked 2026-11-24); the spec (sections 3"
    " and 14) records the training data as CC BY-NC-ND, acceptable for an academic pilot that"
    " redistributes nothing"
)

Pair = tuple[str | None, str, PlateLineType]


# --- scoring ---------------------------------------------------------------------------------


def _summary(results: list[tuple[bool, float, PlateLineType]]) -> dict:
    """Per group: the count, the exact-match rate with its Wilson interval, the mean character
    accuracy. A group with nothing in it has no rates."""
    out = {}
    for group in GROUPS:
        chosen = [(exact, acc) for exact, acc, line_type in results if group in ("all", line_type)]
        n = len(chosen)
        k = sum(exact for exact, _ in chosen)
        out[group] = {
            "n": n,
            "exact": k / n if n else None,
            "exact_ci": wilson_interval(k, n),
            "char_accuracy": sum(acc for _, acc in chosen) / n if n else None,
        }
    return out


def score_plates(pairs: list[Pair]) -> dict:
    """Score (prediction, truth, line type) triples, one per image, keyed all/single/double."""
    return _summary([(pred == truth, char_accuracy(pred, truth), lt) for pred, truth, lt in pairs])


def score_plates_by_plate(pairs: list[Pair]) -> dict:
    """Score the same triples once per plate string: a plate is exact when more than half of its
    frames are (a tie is wrong), and its character accuracy is the mean over its frames."""
    frames: dict[str, list[tuple[bool, float]]] = defaultdict(list)
    line_types: dict[str, set[PlateLineType]] = defaultdict(set)
    for pred, truth, line_type in pairs:
        frames[truth].append((pred == truth, char_accuracy(pred, truth)))
        line_types[truth].add(line_type)
    results = []
    for plate, reads in frames.items():
        if len(line_types[plate]) != 1:
            raise ValueError(f"plate {plate} has frames of two line types")
        exact = sum(ok for ok, _ in reads) > len(reads) / 2
        results.append((exact, statistics.fmean(acc for _, acc in reads), *line_types[plate]))
    return _summary(results)


def align(pred: str | None, truth: str) -> list[tuple[str | None, str | None]]:
    """The edit-distance alignment as (truth char, predicted char) pairs: a truth char paired with
    None was missed, None paired with a predicted char is extra. No prediction misses everything."""
    pred = pred or ""
    rows, cols = len(truth), len(pred)
    cost = [[0] * (cols + 1) for _ in range(rows + 1)]
    for i in range(rows + 1):
        cost[i][0] = i
    for j in range(cols + 1):
        cost[0][j] = j
    for i in range(1, rows + 1):
        for j in range(1, cols + 1):
            cost[i][j] = min(
                cost[i - 1][j] + 1,
                cost[i][j - 1] + 1,
                cost[i - 1][j - 1] + (truth[i - 1] != pred[j - 1]),
            )
    pairs: list[tuple[str | None, str | None]] = []
    i, j = rows, cols
    while i or j:
        if i and j and cost[i][j] == cost[i - 1][j - 1] + (truth[i - 1] != pred[j - 1]):
            pairs.append((truth[i - 1], pred[j - 1]))
            i, j = i - 1, j - 1
        elif i and cost[i][j] == cost[i - 1][j] + 1:
            pairs.append((truth[i - 1], None))
            i -= 1
        else:
            pairs.append((None, pred[j - 1]))
            j -= 1
    return pairs[::-1]


def char_confusions(pairs: Iterable[tuple[str | None, str]]) -> Counter:
    """(truth char, predicted char) counts over (prediction, truth) pairs, by `align`."""
    counts: Counter = Counter()
    for pred, truth in pairs:
        counts.update(align(pred, truth))
    return counts


# --- reading the test split ------------------------------------------------------------------


def load_test_rows() -> list[dict]:
    with MANIFEST.open(newline="", encoding="utf-8") as f:
        return [row for row in csv.DictReader(f) if row["split"] == "test"]


def _crop(row: dict):
    """The row's crop as OpenCV reads it (BGR)."""
    import cv2

    image = cv2.imread(str(OCR / row["path"]))
    if image is None:
        raise FileNotFoundError(f"cannot read {OCR / row['path']}")
    return image


def _clean(text: str | None) -> str | None:
    norm = normalise_plate(text)
    return correct_positional(norm) if norm else None


def read_trained(weights: Path, rows: list[dict], device: str) -> tuple[list, list[float]]:
    """Each crop's PlateRead (or None) and the seconds it took, prediction to plate."""
    from spl_ml.train.ocr_chars import IMGSZ, load_yolo
    from spl_recognizer.plate_text import CHAR_CLASSES, CharBox, read_plate

    model = load_yolo(weights)
    names = "".join(model.names[i] for i in range(len(model.names)))
    if names != CHAR_CLASSES:
        raise ValueError(f"{weights} has classes {names!r}, not {CHAR_CLASSES!r}")
    options = {"imgsz": IMGSZ, "conf": CONF, "iou": IOU, "device": device, "verbose": False}
    images = [_crop(row) for row in rows]
    for _ in range(WARMUP):
        model.predict(images[0], **options)
    reads, seconds = [], []
    for image in images:
        clock = time.perf_counter()
        boxes = model.predict(image, **options)[0].boxes
        found = zip(boxes.xyxy.tolist(), boxes.cls.tolist(), boxes.conf.tolist(), strict=True)
        chars = [
            CharBox(CHAR_CLASSES[int(c)], float(p), *(float(v) for v in xyxy))
            for xyxy, c, p in found
        ]
        reads.append(read_plate(chars))
        seconds.append(time.perf_counter() - clock)
    return reads, seconds


def fetch_baseline() -> tuple[Path, Path]:
    """The baseline's ONNX file and plate config, as the package downloads them (once, into
    ml/data/cache), each refused unless its SHA-256 is the one in BASELINE_FILES."""
    from fast_plate_ocr.inference import hub

    files = hub.download_model(BASELINE, save_directory=BASELINE_CACHE / BASELINE)
    for path in files:
        check_pinned(Path(path), BASELINE_FILES[Path(path).name])
    onnx_path, config_path = files
    return Path(onnx_path), Path(config_path)


def read_baseline(rows: list[dict]) -> tuple[list[str | None], list[float]]:
    """Each crop's baseline plate (or None) and the seconds it took, all of its reads included."""
    import cv2
    from fast_plate_ocr import LicensePlateRecognizer

    onnx_path, config_path = fetch_baseline()
    recognizer = LicensePlateRecognizer(
        onnx_model_path=onnx_path, plate_config_path=config_path, device="cpu"
    )
    rgb = recognizer.config.image_color_mode == "rgb"

    def text(image) -> str:
        return recognizer.run_one(image).plate

    colour = cv2.COLOR_BGR2RGB if rgb else cv2.COLOR_BGR2GRAY
    images = [cv2.cvtColor(_crop(row), colour) for row in rows]
    for _ in range(WARMUP):
        text(images[0])
    plates, seconds = [], []
    for row, image in zip(rows, images, strict=True):
        clock = time.perf_counter()
        whole = _clean(text(image))
        plate = whole
        if row["line_type"] == PlateLineType.DOUBLE:
            half = image.shape[0] // 2
            joined = _clean(text(image[:half]) + text(image[half:]))
            plate = next((p for p in (whole, joined) if is_valid_plate(p)), whole)
        plates.append(plate)
        seconds.append(time.perf_counter() - clock)
    return plates, seconds


# --- the report ------------------------------------------------------------------------------


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{100 * x:.1f} %"


def _ci(ci) -> str:
    return f"{100 * ci[0]:.1f}-{100 * ci[1]:.1f} %"


def score_table(rows: list[tuple[str, str, dict]]) -> str:
    """A markdown table of (model, unit, score) rows, one line per group."""
    lines = [
        "| Model | Scored per | Lines | n | Exact | Exact, 95 % Wilson CI | Char accuracy |",
        "|---|---|---|---:|---:|---|---:|",
    ]
    for model, unit, score in rows:
        for group in GROUPS:
            s = score[group]
            k = round(s["exact"] * s["n"]) if s["n"] else 0
            lines.append(
                f"| {model} | {unit} | {LINES[group]} | {s['n']} | {k} ({_pct(s['exact'])}) |"
                f" {_ci(s['exact_ci'])} | {_pct(s['char_accuracy'])} |"
            )
    return "\n".join(lines)


def _confusion_section(counts: Counter) -> tuple[str, dict]:
    truth_chars = sorted({t for t, _ in counts if t is not None})
    pred_chars = sorted({p for _, p in counts if p is not None})
    matrix = {t: {p: counts[(t, p)] for p in pred_chars if counts[(t, p)]} for t in truth_chars}
    missed = {t: counts[(t, None)] for t in truth_chars if counts[(t, None)]}
    extra = {p: counts[(None, p)] for p in pred_chars if counts[(None, p)]}

    lines = [
        "Over every test image's prediction (after `correct_positional`), aligned to the truth by",
        "edit distance: a substitution is a confusion, a truth character with no partner is",
        "missed, a predicted character with no partner is extra. An unread crop misses all of its",
        "characters.",
        "",
        "| Truth | Count | Read right | Missed | Read as (count) |",
        "|---|---:|---:|---:|---|",
    ]
    for t in truth_chars:
        total = sum(matrix[t].values()) + missed.get(t, 0)
        wrong = sorted(((n, p) for p, n in matrix[t].items() if p != t), reverse=True)
        read_as = ", ".join(f"{p} ({n})" for n, p in wrong) or "-"
        right = matrix[t].get(t, 0)
        lines.append(
            f"| {t} | {total} | {right} ({_pct(right / total)}) | {missed.get(t, 0)} | {read_as} |"
        )
    extra_text = ", ".join(f"{p} ({n})" for p, n in sorted(extra.items())) or "none"
    lines += ["", f"Extra characters (predicted, matching nothing): {extra_text}.", ""]
    columns = pred_chars + ["missed"]
    lines.append("Full matrix (rows: truth; columns: prediction; blank: 0):")
    lines.append("")
    lines.append("| | " + " | ".join(columns) + " |")
    lines.append("|---|" + "---:|" * len(columns))
    for t in truth_chars:
        cells = [str(matrix[t].get(p, "")) for p in pred_chars] + [str(missed.get(t, ""))]
        lines.append(f"| **{t}** | " + " | ".join(cells) + " |")
    extra_cells = [str(extra.get(p, "")) for p in pred_chars] + [""]
    lines.append("| **extra** | " + " | ".join(extra_cells) + " |")
    return "\n".join(lines), {"matrix": matrix, "missed": missed, "extra": extra}


def _timing(seconds: list[float]) -> dict:
    ms = sorted(1000 * s for s in seconds)
    return {
        "crops": len(ms),
        "median_ms": round(statistics.median(ms), 2),
        "mean_ms": round(statistics.fmean(ms), 2),
        "p95_ms": round(ms[min(len(ms) - 1, int(0.95 * len(ms)))], 2),
    }


def _composition(rows: list[dict]) -> list[dict]:
    keys = sorted(
        {(row["source"], row["line_type"]) for row in rows},
        key=lambda key: (key[0], key[1] != PlateLineType.SINGLE),
    )
    return [
        {
            "source": source,
            "line_type": line_type,
            "images": sum(1 for r in rows if (r["source"], r["line_type"]) == (source, line_type)),
            "plates": len(
                {r["plate"] for r in rows if (r["source"], r["line_type"]) == (source, line_type)}
            ),
        }
        for source, line_type in keys
    ]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _relative(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPO).as_posix()
    except ValueError:
        return str(path)


def _recorded(value):
    """summary.json's training facts with every path inside the repository made relative: a
    summary written before spl_ml.train.ocr_chars recorded relative paths holds absolute ones."""
    if isinstance(value, str):
        return repo_relative_text(value)
    if isinstance(value, dict):
        return {key: _recorded(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_recorded(item) for item in value]
    return value


def build_report(
    weights: Path,
    device: str,
    rows: list[dict],
    trained_reads: list,
    trained_seconds: list[float],
    baseline: list[str | None],
    baseline_seconds: list[float],
    training: dict | None,
) -> tuple[list[tuple[str, str]], dict]:
    import torch
    from fast_plate_ocr.inference.hub import AVAILABLE_ONNX_MODELS

    from spl_ml.datasets import synthetic_plates, winter2897
    from spl_ml.train.ocr_chars import BASE_WEIGHTS, IMGSZ

    package = f"fast-plate-ocr {metadata.version('fast-plate-ocr')}, {BASELINE_REPO}"
    weights_url = AVAILABLE_ONNX_MODELS[BASELINE][0]
    training = _recorded(training) if training else training

    truths = [(row["plate"], PlateLineType(row["line_type"])) for row in rows]
    trained = [read.norm if read else None for read in trained_reads]
    trained_pairs = [(p, t, lt) for p, (t, lt) in zip(trained, truths, strict=True)]
    baseline_pairs = [(p, t, lt) for p, (t, lt) in zip(baseline, truths, strict=True)]
    scores = {
        "trained": {
            "per_image": score_plates(trained_pairs),
            "per_plate": score_plates_by_plate(trained_pairs),
        },
        "baseline": {
            "per_image": score_plates(baseline_pairs),
            "per_plate": score_plates_by_plate(baseline_pairs),
        },
    }
    ours = scores["trained"]["per_plate"]["double"]
    theirs = scores["baseline"]["per_plate"]["double"]
    passed = ours["exact"] > theirs["exact"]
    verdict = (
        f"**Acceptance (spec section 10.2, read per plate): {'met' if passed else 'NOT met'}.** "
        f"The trained model reads {_pct(ours['exact'])} of the {ours['n']} 2-line test plates"
        f" exactly (95 % CI {_ci(ours['exact_ci'])}), the baseline {_pct(theirs['exact'])}"
        f" ({_ci(theirs['exact_ci'])})."
    )

    n_plates = len({t for t, _ in truths})
    single_plates = scores["trained"]["per_plate"]["single"]["n"]
    composition = _composition(rows)
    test_set = (
        f"{winter2897.SOURCE} recognition set, public test split ({winter2897.SOURCE_URL};"
        f" licence: {winter2897.LICENCE}): {len(rows)} real images of {n_plates} plates"
    )
    line_agreement = sum(
        1
        for read, (_, lt) in zip(trained_reads, truths, strict=True)
        if read and read.line_type == lt
    )

    headline = score_table(
        [
            ("trained", "plate", scores["trained"]["per_plate"]),
            ("baseline", "plate", scores["baseline"]["per_plate"]),
            ("trained", "image", scores["trained"]["per_image"]),
            ("baseline", "image", scores["baseline"]["per_image"]),
        ]
    )
    summary_body = "\n".join(
        [
            verdict,
            "",
            f"Figures on a public test split ({winter2897.SOURCE}, licence: {winter2897.LICENCE}),",
            "not on gate images: FR-3.1's target is about real gate images and is neither claimed",
            "nor measured here. Per plate, each plate counts once; per image, every frame counts,",
            "so the per-image intervals are narrower than the evidence.",
            "",
            headline,
            "",
            f"The 1-line rows rest on {single_plates} plates: a weak comparison, to be read as",
            "indicative only.",
        ]
    )

    comp_lines = [
        "| Source | Lines | Images | Plates |",
        "|---|---|---:|---:|",
        *(
            f"| {c['source']} | {LINES[c['line_type']]} | {c['images']} | {c['plates']} |"
            for c in composition
        ),
        f"| all | all | {len(rows)} | {n_plates} |",
    ]
    test_body = "\n".join(
        [
            f"The public test split of the {winter2897.SOURCE} recognition set: real images only",
            "(the synthetic plates are in the training split alone), split by plate string, so no",
            "plate, and no plate one edit away, is in two splits. Most plates appear in several",
            "frames, so per-image intervals are narrower than the evidence: the per-plate scores",
            "count each plate once (exact when most of its frames are; a tie is wrong).",
            "",
            *comp_lines,
        ]
    )

    reading_body = "\n".join(
        [
            f"- **Trained**: `{_relative(weights)}` (SHA-256 `{_sha256(weights)[:16]}...`),"
            f" imgsz {IMGSZ}, conf {CONF}, IoU {IOU}, on `{device}`; the boxes go to"
            " `spl_recognizer.plate_text.read_plate` and the prediction is its `.norm`. Its"
            f" line type matched the truth on {line_agreement} of {len(rows)} crops.",
            f"- **Baseline**: `{BASELINE}` ({package}) on onnxruntime's CPU provider,"
            " its text through `normalise_plate` and `correct_positional`. A 2-line crop is also"
            " read as its top and bottom halves joined, and the first valid of (whole, halves)"
            " wins, the whole crop's reading when neither is valid. The baseline is told the"
            " true line type; the trained model is not.",
        ]
    )

    conf_body, confusions = _confusion_section(
        char_confusions(zip(trained, (t for t, _ in truths), strict=True))
    )

    t_trained, t_baseline = _timing(trained_seconds), _timing(baseline_seconds)
    timing_body = "\n".join(
        [
            "Wall clock per test crop, batch 1, after "
            f"{WARMUP} warm-up reads; {platform.processor() or platform.machine()},"
            f" torch {torch.get_num_threads()} threads.",
            "",
            "| Model | Device | Includes | Median | Mean | p95 |",
            "|---|---|---|---:|---:|---:|",
            f"| trained (PyTorch, Ultralytics) | {device} | preprocessing, NMS, `read_plate` |"
            f" {t_trained['median_ms']} ms | {t_trained['mean_ms']} ms |"
            f" {t_trained['p95_ms']} ms |",
            f"| baseline (onnxruntime) | cpu | 1 read per 1-line crop, 3 per 2-line crop |"
            f" {t_baseline['median_ms']} ms | {t_baseline['mean_ms']} ms |"
            f" {t_baseline['p95_ms']} ms |",
            "",
            "The service's latency (ONNX on the host CPU, per stage) is measured at export.",
        ]
    )

    if training:
        args = training["args"]
        if training["stopped_early"]:
            ran = f"early stop, patience {args['patience']}"
        else:
            ran = "all of them"
        training_body = "\n".join(
            [
                f'`YOLO("{training["base_weights"]}").train(...)` with the plan\'s arguments, fixed'
                " before any test result was seen:",
                "",
                "```",
                *(f"{key}={value}" for key, value in args.items()),
                "```",
                "",
                f"- Epochs run: {training['epochs_run']} of {args['epochs']}"
                f" ({ran});"
                f" best epoch {training['best_epoch']} (fitness = validation mAP50-95).",
                f"- Final validation (best.pt): mAP50 {training['val_map50']:.4f},"
                f" mAP50-95 {training['val_map50_95']:.4f}.",
                f"- Time: {training['seconds'] / 60:.1f} min, started {training['started']}.",
                f"- Deviation: {training['batch_deviation'] or 'none'}.",
            ]
        )
    else:
        training_body = (
            f"No summary.json beside {_relative(weights)}: the training facts are missing."
        )

    licence_body = "\n".join(
        [
            f"- Test and training images: {winter2897.SOURCE}, {winter2897.SOURCE_URL}; licence:"
            f" {winter2897.LICENCE}.",
            "- Synthetic training plates (train split only): rendered with"
            f" {synthetic_plates.FONT_NAME}, {synthetic_plates.FONT_URL};"
            f" {synthetic_plates.FONT_LICENCE}.",
            f"- Trained model: fine-tuned from Ultralytics YOLO11n ({BASE_WEIGHTS.name}, COCO),"
            " AGPL-3.0. The weights stay in ml/runs/ (not committed).",
            f"- Baseline: {BASELINE} from {package}; weights from {weights_url};"
            f" {BASELINE_LICENCE}.",
        ]
    )

    sections = [
        ("Summary", summary_body),
        ("Test set", test_body),
        ("How each model reads a crop", reading_body),
        ("Trained model: character confusions", conf_body),
        ("Inference time per crop", timing_body),
        ("Training", training_body),
        ("Sources and licences", licence_body),
    ]
    data = {
        "test_sets": [test_set],
        "test_set": {"manifest": _relative(MANIFEST), "composition": composition},
        "acceptance": {
            "rule": "trained per-plate 2-line exact match > baseline's (spec 10.2, ruling R8)",
            "trained": ours["exact"],
            "baseline": theirs["exact"],
            "met": passed,
        },
        "trained": {
            "weights": _relative(weights),
            "sha256": _sha256(weights),
            "imgsz": IMGSZ,
            "conf": CONF,
            "iou": IOU,
            "device": device,
            **scores["trained"],
            "line_type_agreement": {"matched": line_agreement, "crops": len(rows)},
            "time": t_trained,
            "confusions": confusions,
        },
        "baseline": {
            "model": BASELINE,
            "package": package,
            "weights_url": weights_url,
            "licence": BASELINE_LICENCE,
            **scores["baseline"],
            "time": t_baseline,
        },
        "training": training,
        "predictions": [
            {
                "path": row["path"],
                "plate": row["plate"],
                "line_type": row["line_type"],
                "trained": t,
                "baseline": b,
            }
            for row, t, b in zip(rows, trained, baseline, strict=True)
        ],
    }
    return sections, data


def main() -> None:
    use_d_drive_caches()

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--weights", type=Path, required=True, help="the trained best.pt")
    parser.add_argument("--device", default="cpu", help="where the trained model runs (cpu)")
    args = parser.parse_args()
    weights = args.weights if args.weights.is_absolute() else REPO / args.weights

    rows = load_test_rows()
    summary = weights.parent.parent / "summary.json"
    training = json.loads(summary.read_text(encoding="utf-8")) if summary.is_file() else None
    trained_reads, trained_seconds = read_trained(weights, rows, args.device)
    baseline, baseline_seconds = read_baseline(rows)
    sections, data = build_report(
        weights,
        args.device,
        rows,
        trained_reads,
        trained_seconds,
        baseline,
        baseline_seconds,
        training,
    )
    path = write_report(
        "plate-ocr", "Plate OCR: trained character detector vs global baseline", sections, data
    )
    print(sections[0][1])
    print(f"report: {path}")


if __name__ == "__main__":
    main()
