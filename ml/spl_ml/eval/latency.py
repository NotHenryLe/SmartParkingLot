"""CPU latency of every exported model, the image encoder's fp32-or-int8 file, the export report.

    python -I -m spl_ml.eval.latency

Each ONNX model of platform/recognizer/models/manifest.json, and both encoder files of
ml/runs/export/ (fp32, and its int8 copy), runs on onnxruntime's CPU provider with default session
options. Per synthetic frame (seeded uniform noise, 1920x1080 and 4000x3000): WARMUP untimed runs,
then TIMED_RUNS timed ones, each taking the frame to the model's input by its recorded recipe
(spl_recognizer.preprocess) and running the session; p50 and p95 (NumPy's linear interpolation) of
the whole and of the session alone. The two .npz heads are a few small matrix products: not timed.
On Windows the process first opts out of the OS's power throttling (THROTTLING_NOTE says why).

The encoder file (plan 4b task 9): if five encoder runs at the fp32 file's p95 (the larger of the
two frames', preprocessing included) take more than 1.0 s, the int8 file ships instead, but only if
its cosine against transformers is at least 0.99 on each of the 10 parity images. Shipping int8
rewrites the manifest's image_encoder entry.

Writes ml/reports/<date>-export.{md,json}: the files and their contracts (the manifest), the export
facts (ml/runs/export/export.json), parity (spl_ml.export.parity), the latency table and the
encoder decision.
"""

import json
import os
import platform
import shutil
import time
from pathlib import Path

import numpy as np
from PIL import Image

from spl_ml.datasets import winter2897
from spl_ml.datasets.body_type import STANFORD, VTID2
from spl_ml.eval.report import write_report
from spl_ml.paths import MODELS_OUT, REPO, use_d_drive_caches

FRAMES = {"1920x1080": (1080, 1920), "4000x3000": (3000, 4000)}
WARMUP = 3
TIMED_RUNS = 20
#: The encoder rule: five runs at the fp32 p95 within this many seconds, else int8 if close enough.
FIVE_RUNS_LIMIT_S = 1.0
INT8_MIN_COSINE = 0.99
CHAR_CROPS = 40
ENCODER_IMAGES = 10
PLATE_IMAGES = 40
#: What the first measurement found (2026-11-25), before the opt-out existed.
THROTTLING_NOTE = (
    "Windows 11 throttles the execution speed of a process with no window (power throttling,"
    " EcoQoS: on this hybrid CPU, its threads are kept on the efficiency cores at low clocks)."
    " The first run of this measurement, started from a background shell, did not opt out: after"
    " about a second of sustained work every session slowed about tenfold and stayed slow (the"
    " encoder's session p50 754-765 ms, int8 626-658 ms), and a probe of 8 batches of 10 runs"
    " showed the same step (encoder p50 67-76 ms in the first batch, 740-944 ms in each later one;"
    " the vehicle detector 51 ms, then 547-600 ms). With the process opted out, the same probe"
    " stayed at 67-78 ms and 51-73 ms in every batch. So the figures here are the host CPU's own,"
    " which a windowless process does not get by default on this machine."
)


def choose_encoder(fp32_p95_s: float, int8_min_cosine: float) -> tuple[str, str]:
    """'fp32' or 'int8', and why: int8 only when five fp32 runs at p95 exceed the limit and the
    int8 file's lowest cosine against transformers reaches INT8_MIN_COSINE."""
    five = 5 * fp32_p95_s
    timing = f"five fp32 encoder runs at p95 take {five:.3f} s"
    if five <= FIVE_RUNS_LIMIT_S:
        return "fp32", f"{timing}, not more than {FIVE_RUNS_LIMIT_S} s: the fp32 file ships"
    closeness = f"the int8 file's lowest cosine against transformers is {int8_min_cosine:.4f}"
    if int8_min_cosine >= INT8_MIN_COSINE:
        return "int8", f"{timing}, over {FIVE_RUNS_LIMIT_S} s, and {closeness}: the int8 file ships"
    return "fp32", (
        f"{timing}, over {FIVE_RUNS_LIMIT_S} s, but {closeness}, under {INT8_MIN_COSINE}:"
        " the fp32 file ships"
    )


# --- timing ----------------------------------------------------------------------------------


def synthetic_frame(shape: tuple[int, int], seed: int = 0) -> np.ndarray:
    """A BGR uint8 frame of seeded uniform noise."""
    return np.random.default_rng(seed).integers(0, 256, (*shape, 3), dtype=np.uint8)


def _feeds(role: str, spec: dict, frame: np.ndarray) -> dict[str, np.ndarray]:
    from spl_recognizer.preprocess import encoder_pixels, letterbox

    if role == "image_encoder":
        pixels = encoder_pixels(Image.fromarray(frame[..., ::-1]), spec)[None]
    else:
        pixels = letterbox(frame, spec).tensor
    return {spec["name"]: pixels}


def _stats(seconds: list[float]) -> dict:
    ms = np.array(seconds) * 1000
    return {
        "p50_ms": round(float(np.percentile(ms, 50)), 2),
        "p95_ms": round(float(np.percentile(ms, 95)), 2),
        "samples_ms": [round(float(x), 2) for x in ms],
    }


def time_model(path: Path, role: str, spec: dict, frame: np.ndarray) -> dict:
    """Preprocessing + session and the session alone, over TIMED_RUNS runs after WARMUP."""
    import onnxruntime as ort

    session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    for _ in range(WARMUP):
        session.run(None, _feeds(role, spec, frame))
    total, alone = [], []
    for _ in range(TIMED_RUNS):
        start = time.perf_counter()
        feeds = _feeds(role, spec, frame)
        ready = time.perf_counter()
        session.run(None, feeds)
        end = time.perf_counter()
        total.append(end - start)
        alone.append(end - ready)
    return {"total": _stats(total), "session": _stats(alone)}


def opt_out_of_power_throttling() -> str:
    """On Windows, ask the OS not to throttle this process's execution speed (EcoQoS), a hint for
    this process alone that changes no setting; how it went, as a phrase for the report."""
    if os.name != "nt":
        return "not on Windows: no power throttling to opt out of"
    import ctypes
    from ctypes import wintypes

    class ThrottlingState(ctypes.Structure):
        _fields_ = [
            ("Version", wintypes.ULONG),
            ("ControlMask", wintypes.ULONG),
            ("StateMask", wintypes.ULONG),
        ]

    process_power_throttling, execution_speed = 4, 0x1
    state = ThrottlingState(1, execution_speed, 0)  # control execution speed: not throttled
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.SetProcessInformation.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
    ]  # fmt: skip
    kernel32.SetProcessInformation.restype = wintypes.BOOL
    done = kernel32.SetProcessInformation(
        kernel32.GetCurrentProcess(),
        process_power_throttling,
        ctypes.byref(state),
        ctypes.sizeof(state),
    )
    if not done:
        return f"the opt-out failed (Windows error {ctypes.get_last_error()}): figures throttled"
    return "opted out (SetProcessInformation, ProcessPowerThrottling, execution speed)"


def cpu_name() -> str:
    if os.name == "nt":
        import winreg

        try:
            key = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as handle:
                return str(winreg.QueryValueEx(handle, "ProcessorNameString")[0]).strip()
        except OSError:
            pass
    return platform.processor() or platform.machine()


# --- the encoder file ------------------------------------------------------------------------


def ship_int8(manifest_path: Path):
    """Put the int8 encoder in the models folder and point the manifest's image_encoder at it."""
    from spl_ml.export.export_all import ENCODER_INT8, write_manifest
    from spl_recognizer.manifest import load_manifest, sha256_file

    manifest = load_manifest(manifest_path)
    entry = manifest.models["image_encoder"]
    target = MODELS_OUT / ENCODER_INT8.name
    shutil.copyfile(ENCODER_INT8, target)
    int8 = entry.model_copy(
        update={
            "file": target.name,
            "sha256": sha256_file(target),
            "version": entry.version.replace("image_encoder-", "image_encoder-int8-"),
            "source": entry.source + "; quantised with onnxruntime.quantization.quantize_dynamic"
            " (QInt8 weights)",
        }
    )
    return write_manifest({**manifest.models, "image_encoder": int8}, manifest_path)


# --- the report ------------------------------------------------------------------------------


def _relative(path: Path) -> str:
    return path.resolve().relative_to(REPO).as_posix()


def human_size(n: int) -> str:
    """A file size in MB, or in KB under a megabyte (so a small file does not read 0.0 MB)."""
    return f"{n / 1e6:.1f} MB" if n >= 1e6 else f"{n / 1e3:.1f} KB"


def build_report(ctx: dict) -> tuple[list[tuple[str, str]], dict]:
    manifest, facts, parity, latency = ctx["manifest"], ctx["facts"], ctx["parity"], ctx["latency"]
    choice, why = ctx["choice"]
    files = facts["files"]
    char, enc, plate = parity["char"], parity["encoder"], parity["plate"]
    val_sources = ", ".join(f"{name} {n}" for name, n in enc["sources"].items())
    test_sets = [
        f"Parity, character detector: {char['n']} crops of the OCR public test split"
        f" ({winter2897.SOURCE}, {winter2897.SOURCE_URL}; licence: {winter2897.LICENCE}), evenly"
        " spaced in ml/data/ocr/manifest.csv order. Parity compares two forms of the same frozen"
        " model and selects nothing: this is not a second evaluation of the test split",
        f"Parity, image encoder: {enc['n']} images of the body-type validation split"
        f" (ml/data/body_type/manifest.csv, evenly spaced; {val_sources}; VTID2 {VTID2.url},"
        f" licence: {VTID2.licence}; Stanford Cars {STANFORD.url}, licence: none stated)",
        f"Parity, plate detector's recipe: {plate['n']} images of the same validation split,"
        " evenly spaced",
        "Latency: two synthetic frames of seeded uniform noise, 1920x1080 and 4000x3000; no real"
        " image",
    ]

    worst = {
        role: max(r["total"]["p95_ms"] for r in rows.values())
        for role, rows in latency["models"].items()
    }
    summary = "\n".join(
        [
            f"- Six files in `{_relative(MODELS_OUT)}`, one per role, each pinned by SHA-256 in"
            f" `manifest.json`; `verify` finds {len(ctx['problems'])} problems.",
            "- NMS is inside both YOLO11 files (`nms=True` works with ultralytics"
            f" {facts['versions']['ultralytics']}); the plate detector is end to end already.",
            f"- Character detector, ONNX against PyTorch: {char['agree']}/{char['n']} identical"
            f" plate strings (the test needs 38).",
            f"- Image encoder, ONNX (fp32) against transformers: lowest cosine"
            f" {min(enc['fp32']):.6f} on {enc['n']} images (the test needs 0.999); int8:"
            f" lowest {min(enc['int8']):.4f}.",
            f"- Encoder file: **{choice}**. {why[0].upper()}{why[1:]}.",
            "- Worst p95 per model (preprocessing included, over both frames): "
            + ", ".join(f"{role} {ms:.0f} ms" for role, ms in worst.items())
            + ".",
        ]
    )

    file_rows = [
        "| Role | File | Size | SHA-256 | Opset | Version |",
        "|---|---|---:|---|---:|---|",
    ]
    for role, model in manifest.models.items():
        f = files[role]
        opset = f.get("opset", "-")
        file_rows.append(
            f"| {role} | `{model.file}` | {human_size(f['bytes'])} | `{model.sha256[:16]}...` |"
            f" {opset} | {model.version} |"
        )
    int8 = facts["int8"]
    file_rows += [
        "",
        f"Not in the manifest: the int8 copy of the encoder, `{int8['file']}`"
        f" ({human_size(int8['bytes'])}, `{int8['sha256'][:16]}...`, opset {int8['opset']}),"
        " made with `onnxruntime.quantization.quantize_dynamic(weight_type=QInt8)`"
        + (" and shipped as `image_encoder_int8.onnx`" if choice == "int8" else "")
        + ".",
    ]

    contract_lines = []
    for role, model in manifest.models.items():
        spec = model.input
        if "name" in spec:
            tensor = [f"`{spec['name']}`", str(spec["shape"]), spec["dtype"], spec["layout"]]
            described = f"{' '.join([*tensor, spec['colour']])}. {spec['recipe']}"
        else:
            described = f"{spec['embedding']}."
        contract_lines += [
            f"**{role}**",
            "",
            f"- Input: {described}",
            f"- Output: {model.output}",
            "",
        ]
    contracts = "\n".join(
        [
            "As recorded in `manifest.json` (its `input` also holds each recipe's parameters as"
            " fields, which spl_recognizer.preprocess reads):",
            "",
            *contract_lines,
        ]
    )

    check = facts["encoder_check"]
    simplified = (
        "slimmed with onnxslim"
        if facts["onnxslim_installed"]
        else "**not slimmed**: onnxslim is not installed in ml/.venv and Ultralytics' auto-install"
        " is off for the export (YOLO_AUTOINSTALL=false), so `simplify=True` logged a simplifier"
        " failure and kept the graph as traced; onnxruntime applies its own graph optimisations"
        " when it loads a file"
    )
    nms = facts["nms"]
    plate_nms = nms["plate_detector_graph"]
    relative_note = [
        f"{role}: {', '.join(keys)}"
        for role, keys in facts["metadata_made_relative"].items()
        if keys
    ]
    export_notes = "\n".join(
        [
            f"- Versions: {', '.join(f'{k} {v}' for k, v in facts['versions'].items())}.",
            "- `nms=True`: supported for ONNX by this Ultralytics and used for both YOLO11 files;"
            " the output is `[1, 300, 6]` rows (x1, y1, x2, y2, score, class), zero-padded."
            f" Vehicle detector: score > {nms['vehicle_detector']['conf']}, IoU"
            f" {nms['vehicle_detector']['iou']} (Ultralytics' defaults). Character detector:"
            f" score > {nms['char_detector']['conf']}, IoU {nms['char_detector']['iou']}, the"
            " thresholds Task 7's evaluation read it with (each file's NonMaxSuppression IoU"
            " constant is checked against them). The thresholds are inside the files: a lower"
            " one needs a new export. The plate detector's own NonMaxSuppression constants: IoU"
            f" {plate_nms['iou_threshold']}, score threshold {plate_nms['score_threshold']}, at"
            f" most {plate_nms['max_output_boxes_per_class']} boxes per class.",
            f"- `simplify=True`: the YOLO11 graphs are {simplified}.",
            "- Metadata: Ultralytics writes the training data's absolute path into a trained"
            " model's `description`; the export makes paths inside the repository relative"
            f" ({', '.join(relative_note) or 'none needed'}) and refuses any file whose"
            " metadata still holds a drive-letter path, since the files ship in the service's"
            " image.",
            "- Every export ran on the CPU. The YOLO11 files have a fixed batch of 1; the"
            " encoder's batch is dynamic.",
            f"- Encoder export check: on {check['inputs']}, the ONNX output is off PyTorch by at"
            f" most {check['max_abs_diff']:.2e} (largest output magnitude"
            f" {check['embed_max_abs']:.2f}).",
        ]
    )

    disagreements = [
        f"`{row['path']}` (truth {row['plate']}): PyTorch {row['torch']}, ONNX {row['onnx']}"
        for row in char["rows"]
        if row["torch"] != row["onnx"]
    ]
    parity_body = "\n".join(
        [
            "| Check | Samples | Result | Test needs |",
            "|---|---:|---|---|",
            f"| Character detector: ONNX plate string = PyTorch's | {char['n']} |"
            f" {char['agree']} identical | >= 38 |",
            f"| Image encoder fp32: cosine with transformers | {enc['n']} | lowest"
            f" {min(enc['fp32']):.6f}, mean {np.mean(enc['fp32']):.6f} | each >= 0.999 |",
            f"| Image encoder int8: cosine with transformers | {enc['n']} | lowest"
            f" {min(enc['int8']):.4f}, mean {np.mean(enc['int8']):.4f} | each >= 0.99 to ship |",
            f"| Plate detector: recipe's boxes and scores = open-image-models' | {plate['n']} |"
            f" {plate['identical']} identical ({plate['with_plate']} with a plate) | (report"
            " only) |",
            f"| `verify(manifest)` | 6 files | {len(ctx['problems'])} problems | none |",
            "",
            "Every ONNX side reads only the manifest's `input` (spl_recognizer.preprocess: NumPy,"
            " OpenCV, Pillow), so these checks prove the recorded recipe as well as the files."
            " The plate detector is the package's file unchanged, so its row checks only the"
            f" recipe, on {plate['n']} images of the body-type validation split"
            f" ({', '.join(f'{k} {v}' for k, v in plate['sources'].items())}): boxes to the pixel"
            " (the package truncates them), scores to 1e-5."
            " The PyTorch side reads each crop as Task 7's evaluation did (Ultralytics' predictor,"
            " which letterboxes to the smallest stride-32 rectangle; the ONNX file always takes"
            " the full square), so a box can shift slightly between the two.",
            f"Plate strings that differ: {'; '.join(disagreements) or 'none'}.",
            f"Character detector, both models against the truth on these {char['n']} crops (not an"
            f" evaluation, only a sanity check): PyTorch {char['torch_right']}, ONNX"
            f" {char['onnx_right']}.",
        ]
    )

    table = [
        f"onnxruntime {facts['versions']['onnxruntime']}, CPUExecutionProvider, default session"
        f" options; {ctx['cpu']} ({os.cpu_count()} logical processors). Per frame, {WARMUP}"
        f" untimed runs, then {TIMED_RUNS} timed. *Whole* = the frame to the model's input by its"
        " recorded recipe, then the session; *session* = the session alone. Windows power"
        f" throttling: {ctx['throttling']}. The host was in ordinary use (a browser, the display),"
        " so a run can catch a busy moment: p95 shows those, p50 the steady cost.",
        "",
        "| Model | File | Frame | Whole p50 | Whole p95 | Session p50 | Session p95 |",
        "|---|---|---|---:|---:|---:|---:|",
    ]
    for role, rows in latency["models"].items():
        for frame, r in rows.items():
            table.append(
                f"| {role} | `{latency['files'][role]}` | {frame} | {r['total']['p50_ms']} ms |"
                f" {r['total']['p95_ms']} ms | {r['session']['p50_ms']} ms |"
                f" {r['session']['p95_ms']} ms |"
            )
    table += [
        "",
        "The 4000x3000 rows include shrinking a 12 MP frame (and for the encoder, Pillow's"
        " bilinear filter over all of it); in the service the plate, character and encoder"
        " models take crops, so their 1920x1080 rows are the nearer guide. The service runs in a"
        " container on this host (plan 4c), whose CPU share may differ.",
        "",
        f"**Power throttling.** {THROTTLING_NOTE} Plan 4c should measure the service in its"
        " container on this host rather than assume these figures.",
    ]

    decision = ctx["decision"]
    int8_note = []
    if min(enc["int8"]) < INT8_MIN_COSINE:
        int8_note = [
            "",
            "The int8 file as made (`quantize_dynamic`, QInt8 weights, no calibration, no node"
            f" excluded) is far from the fp32 embeddings: cosines {min(enc['int8']):.4f} to"
            f" {max(enc['int8']):.4f} over the {enc['n']} images, so it could not ship whatever"
            " the timing. A better int8 file (static calibration, per-channel weights, excluded"
            " layers) was not tried.",
        ]
    encoder_body = "\n".join(
        [
            "The rule (plan 4b task 9): if five encoder runs at p95 take more than"
            f" {FIVE_RUNS_LIMIT_S} s in total, ship the int8 file instead of the fp32 one, but only"
            f" if its cosine against transformers is at least {INT8_MIN_COSINE} on the"
            f" {enc['n']} parity images. The p95 used is the fp32 file's larger whole-run p95 of"
            " the two frames.",
            "",
            "| File | p95 1920x1080 | p95 4000x3000 | Five runs at the larger p95"
            " | Lowest cosine |",
            "|---|---:|---:|---:|---:|",
            *(
                f"| {name} | {d['p95_ms']['1920x1080']} ms | {d['p95_ms']['4000x3000']} ms |"
                f" {d['five_runs_s']:.3f} s | {d['min_cosine']:.6f} |"
                for name, d in decision["files"].items()
            ),
            "",
            f"**Decision: {choice}.** {why[0].upper()}{why[1:]}.",
            *int8_note,
        ]
    )

    licence_body = "\n".join(
        f"- **{role}**: {model.source}. Licence: {model.licence}."
        for role, model in manifest.models.items()
    )

    sections = [
        ("Summary", summary),
        ("Files", "\n".join(file_rows)),
        ("Contracts", contracts),
        ("Export", export_notes),
        ("Parity", parity_body),
        ("CPU latency", "\n".join(table)),
        ("The encoder file", encoder_body),
        ("Sources and licences", licence_body),
    ]
    data = {
        "test_sets": test_sets,
        "manifest": json.loads(manifest.model_dump_json()),
        "verify": ctx["problems"],
        "export": facts,
        "parity": parity,
        "latency": {
            **latency,
            "cpu": ctx["cpu"],
            "warmup": WARMUP,
            "timed_runs": TIMED_RUNS,
            "power_throttling": ctx["throttling"],
            "throttling_note": THROTTLING_NOTE,
        },
        "encoder_decision": {**decision, "choice": choice, "why": why},
    }
    return sections, data


# --- the run ---------------------------------------------------------------------------------


def main() -> None:
    throttling = opt_out_of_power_throttling()
    print(f"power throttling: {throttling}", flush=True)
    use_d_drive_caches()
    from spl_ml.export import parity
    from spl_ml.export.export_all import ENCODER_FP32, ENCODER_INT8, FACTS, MANIFEST
    from spl_recognizer.manifest import load_manifest, sha256_file, verify

    manifest = load_manifest(MANIFEST)
    facts = json.loads(FACTS.read_text(encoding="utf-8"))
    encoder = manifest.models["image_encoder"]
    if encoder.file == "image_encoder.onnx" and sha256_file(ENCODER_FP32) != encoder.sha256:
        raise SystemExit(f"{_relative(ENCODER_FP32)} is not the encoder the manifest lists")

    # --- parity ---
    crops = parity.ocr_test_crops(CHAR_CROPS)
    char_entry = manifest.models["char_detector"]
    onnx_reads = parity.onnx_char_reads(MODELS_OUT / char_entry.file, char_entry, crops)
    torch_reads = parity.torch_char_reads(crops)
    images = parity.body_type_val_images(ENCODER_IMAGES)
    reference = parity.hf_embeds(images)
    cos = {
        name: parity.cosines(parity.onnx_embeds(path, encoder, images), reference).tolist()
        for name, path in (("fp32", ENCODER_FP32), ("int8", ENCODER_INT8))
    }
    parity_data = {
        "char": {
            "n": len(crops),
            "agree": sum(a == b for a, b in zip(onnx_reads, torch_reads, strict=True)),
            "torch_right": sum(t == c["plate"] for t, c in zip(torch_reads, crops, strict=True)),
            "onnx_right": sum(o == c["plate"] for o, c in zip(onnx_reads, crops, strict=True)),
            "rows": [
                {"path": c["path"], "plate": c["plate"], "torch": t, "onnx": o}
                for c, t, o in zip(crops, torch_reads, onnx_reads, strict=True)
            ],
        },
        "encoder": {
            "n": len(images),
            "images": [_relative(p) for p in images],
            "sources": parity.body_type_val_sources(images),
            **cos,
        },
    }
    plate_images = parity.body_type_val_images(PLATE_IMAGES)
    plate_entry = manifest.models["plate_detector"]
    parity_data["plate"] = {
        **parity.package_plate_matches(MODELS_OUT / plate_entry.file, plate_entry, plate_images),
        "sources": parity.body_type_val_sources(plate_images),
    }

    # --- latency ---
    frames = {name: synthetic_frame(shape) for name, shape in FRAMES.items()}
    targets = {
        role: MODELS_OUT / model.file
        for role, model in manifest.models.items()
        if model.file.endswith(".onnx") and role != "image_encoder"
    }
    targets |= {"image_encoder (fp32)": ENCODER_FP32, "image_encoder (int8)": ENCODER_INT8}
    timings: dict[str, dict] = {}
    for name, path in targets.items():
        role = name.split(" ")[0]
        spec = manifest.models[role].input
        timings[name] = {
            frame: time_model(path, role, spec, image) for frame, image in frames.items()
        }
        for frame, r in timings[name].items():
            whole = r["total"]
            print(f"{name} {frame}: p50 {whole['p50_ms']} ms, p95 {whole['p95_ms']} ms", flush=True)
    latency = {
        "models": timings,
        "files": {name: _relative(path) for name, path in targets.items()},
    }

    # --- the encoder file ---
    decision = {"files": {}}
    for name in ("fp32", "int8"):
        rows = timings[f"image_encoder ({name})"]
        p95 = {frame: r["total"]["p95_ms"] for frame, r in rows.items()}
        decision["files"][name] = {
            "p95_ms": p95,
            "five_runs_s": 5 * max(p95.values()) / 1000,
            "min_cosine": min(cos[name]),
        }
    fp32_p95_s = max(decision["files"]["fp32"]["p95_ms"].values()) / 1000
    choice = choose_encoder(fp32_p95_s, min(cos["int8"]))
    if choice[0] == "int8" and encoder.file != ENCODER_INT8.name:
        manifest = ship_int8(MANIFEST)
    elif choice[0] == "fp32" and encoder.file != "image_encoder.onnx":
        raise SystemExit("the manifest lists the int8 encoder but fp32 is chosen: rerun export_all")
    problems = verify(manifest, MODELS_OUT)

    ctx = {
        "manifest": manifest,
        "facts": facts,
        "parity": parity_data,
        "latency": latency,
        "choice": choice,
        "decision": decision,
        "problems": problems,
        "cpu": cpu_name(),
        "throttling": throttling,
    }
    sections, data = build_report(ctx)
    title = "Model export: ONNX files, parity and CPU latency"
    path = write_report("export", title, sections, data)
    print(sections[0][1])
    print(f"report: {_relative(path)}")
    if problems:
        raise SystemExit("the manifest does not verify: " + "; ".join(problems))


if __name__ == "__main__":
    main()
