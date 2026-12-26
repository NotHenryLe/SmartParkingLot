#!/usr/bin/env python3
"""E2 to E5 - the accuracy of the shipped recogniser on public photos.

    ml/.venv/Scripts/python.exe Report/measurements/e02_e05_recogniser.py plates|types|colours|pairs

Runs with the ml environment of the main checkout (the photos and the model files are git-ignored and
live there). What is measured is what ships: the ONNX files that platform/recognizer/models/manifest.json
names, checked against its SHA-256 at load, through spl_recognizer, on the CPU provider.

None of these photos is a gate photo.
"""

import argparse
import csv
import json
import multiprocessing
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import common

MAIN = Path(common.git("rev-parse", "--path-format=absolute", "--git-common-dir")).parent
DATA = MAIN / "ml" / "data"
MODELS = MAIN / "platform" / "recognizer" / "models"


def models():
    from spl_recognizer.pipeline import Models

    return Models.load(MODELS)


WORKERS, THREADS = 4, 4


def start_worker() -> None:
    """One of WORKERS processes with THREADS threads each: the same files, options and answers as the
    service, only without the runtimes of several sessions fighting over the processor."""
    import functools

    import onnxruntime as ort
    from spl_ml.eval.latency import opt_out_of_power_throttling

    global MODELS_HERE
    opt_out_of_power_throttling()
    options = ort.SessionOptions()
    options.intra_op_num_threads = THREADS
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    ort.InferenceSession = functools.partial(ort.InferenceSession, sess_options=options)
    MODELS_HERE = models()


def in_parallel(work, items: list) -> list:
    clock, out = time.perf_counter(), []
    with multiprocessing.Pool(WORKERS, start_worker) as pool:
        for i, answer in enumerate(pool.imap(work, items, chunksize=4), 1):
            out.append(answer)
            progress(i, len(items), clock)
    return out


def rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def progress(done: int, n: int, clock: float) -> None:
    if done % 200 == 0 or done == n:
        print(f"{done} of {n}, {time.perf_counter() - clock:.0f} s", flush=True)


# --- E2 plates --------------------------------------------------------------------------------


def plates() -> None:
    """Exact plates on the test split, per image and per plate (a plate counts as read when more than
    half of its images are)."""
    import cv2
    from spl_ml.eval.plate import read_baseline
    from spl_recognizer.pipeline import read_crop

    test = [r for r in rows(DATA / "ocr" / "manifest.csv") if r["split"] == "test"]
    shipped, m, clock = [], models(), time.perf_counter()
    for i, row in enumerate(test, 1):
        crop = cv2.imread(str(DATA / "ocr" / row["path"]))
        read, _, _ = read_crop(m, crop)
        shipped.append(read.norm if read else None)
        progress(i, len(test), clock)
    generic, _ = read_baseline(test)

    def scored(reads: list[str | None]) -> dict:
        out = {}
        for group in ("all", "single", "double"):
            chosen = [(r["plate"], p) for r, p in zip(test, reads, strict=True) if group in ("all", r["line_type"])]
            by_plate = defaultdict(list)
            for truth, read in chosen:
                by_plate[truth].append(read == truth)
            out[group] = {
                "image": common.share(sum(t == p for t, p in chosen), len(chosen)),
                "plate": common.share(sum(sum(v) * 2 > len(v) for v in by_plate.values()), len(by_plate)),
            }
        return out

    wrong = [(t["plate"], p) for t, p in zip(test, shipped, strict=True) if p != t["plate"]]
    kinds = Counter("unread" if p is None else "same length" if len(p) == len(t) else "missing or extra character"
                    for t, p in wrong)
    split = Counter(r["split"] for r in rows(DATA / "ocr" / "manifest.csv"))
    common.save("e02_plates", {
        **common.stamp("e02_e05_recogniser.py plates"), "evidence": "public test split",
        "data": "winter2897 plate crops, test split by plate string", "split_images": dict(split),
        "models": {"char_detector": m.versions["char_detector"], "baseline": "fast-plate-ocr cct-s-v2-global-model"},
        "shipped": scored(shipped), "baseline": scored(generic), "wrong_images": dict(kinds),
    })


# --- E3 body types ----------------------------------------------------------------------------


def type_answers(row: dict) -> tuple[str, str, str | None]:
    """The head alone, the zero-shot answer, and the whole service's answer for one photo."""
    import cv2
    import numpy as np
    from spl_recognizer.heads import head_probabilities, zero_shot_logits
    from spl_recognizer.pipeline import _embed, analyze

    m, path = MODELS_HERE, DATA / "body_type" / row["path"]
    image = cv2.imread(str(path))
    e = _embed(m, image, (0.0, 0.0, float(image.shape[1]), float(image.shape[0])))[None]
    found = [v for v in analyze(m, path.read_bytes()).vehicles if v.vehicle_type is not None]
    return (
        str(m.head["classes"][int(head_probabilities(m.head, e)[0].argmax())]),
        str(m.text["body_labels"][int(np.asarray(zero_shot_logits(m.text, e))[0].argmax())]),
        found[0].vehicle_type.value if found else None,
    )


def types() -> None:
    """The five body types, twice: the head alone on the prepared crops, and the whole service, which has
    to find the vehicle first and may answer `truck`, `other` or nothing."""
    test = [r for r in rows(DATA / "body_type" / "manifest.csv") if r["split"] == "test"]
    head, zero, service = map(list, zip(*in_parallel(type_answers, test), strict=True))
    m = models()
    classes = [str(c) for c in m.head["classes"]]
    truth = [r["label"] for r in test]

    def scored(answers: list[str | None]) -> dict:
        per_class, confusion = {}, {}
        for c in classes:
            tp = sum(a == c == t for a, t in zip(answers, truth, strict=True))
            said, real = sum(a == c for a in answers), truth.count(c)
            precision, recall = tp / said if said else 0.0, tp / real
            f1 = 2 * precision * recall / (precision + recall) if tp else 0.0
            per_class[c] = {"n": real, "precision": precision, "recall": recall, "f1": f1}
            confusion[c] = Counter(str(a) for a, t in zip(answers, truth, strict=True) if t == c)
        return {
            "top1": common.share(sum(a == t for a, t in zip(answers, truth, strict=True)), len(truth)),
            "macro_f1": sum(v["f1"] for v in per_class.values()) / len(classes),
            "per_class": per_class, "confusion": confusion,
            "by_source": {
                s: common.share(sum(a == t for a, t, r in zip(answers, truth, test, strict=True) if r["source"] == s),
                                sum(r["source"] == s for r in test))
                for s in sorted({r["source"] for r in test})},
        }

    common.save("e03_types", {
        **common.stamp("e02_e05_recogniser.py types"), "evidence": "public test split",
        "data": "VTID2 and Stanford Cars, test split by image", "classes": classes,
        "models": {k: m.versions[k] for k in ("vehicle_detector", "image_encoder", "body_type_head")},
        "head": scored(head), "zero_shot": scored(zero), "service": scored(service),
    })


# --- E4 colours -------------------------------------------------------------------------------


def colour_answer(row: dict) -> str | None:
    from spl_recognizer.pipeline import analyze

    found = [v for v in analyze(MODELS_HERE, (DATA / row["path"]).read_bytes()).vehicles
             if v.vehicle_class.value == row["vehicle_class"]]
    return found[0].color.value if found else None


def colours() -> None:
    """The colour name against labels made by eye (by Claude, 2026-12-24, before it saw the answers)."""
    from sp_schemas.colours import colours_compatible
    from sp_schemas.enums import ColorName

    labelled = [r for r in rows(DATA / "colour_labels" / "labels.csv") if r["colours_accepted"]]
    answers = list(zip(labelled, in_parallel(colour_answer, labelled), strict=True))

    def scored(chosen: list[tuple[dict, str | None]]) -> dict:
        right = fits = blue = 0
        for row, said in chosen:
            accepted = row["colours_accepted"].split("/")
            right += said in accepted
            fits += said is not None and any(colours_compatible(ColorName(said), ColorName(c)) for c in accepted)
            blue += said == "blue" and "blue" not in accepted
        return {"right": common.share(right, len(chosen)), "fits": common.share(fits, len(chosen)),
                "wrongly_blue": blue, "no_vehicle": sum(said is None for _, said in chosen)}

    cars = [a for a in answers if a[0]["vehicle_class"] == "car"]
    held_out = [a for a in cars if a[0]["set"] == "held_out"]
    common.save("e04_colours", {
        **common.stamp("e02_e05_recogniser.py colours"), "evidence": "public photos, labelled by an AI model",
        "data": "VTID2 and Stanford Cars",
        "cars_held_out": scored(held_out),
        "cars_held_out_by_view": {v: scored([a for a in held_out if a[0]["view"] == v])
                                  for v in sorted({a[0]["view"] for a in held_out})},
        "cars_all": scored(cars), "motorbikes": scored([a for a in answers if a[0]["vehicle_class"] == "motorbike"]),
        "by_colour_all_cars": {
            c: scored([a for a in cars if a[0]["colours_accepted"].split("/")[0] == c])
            for c in sorted({a[0]["colours_accepted"].split("/")[0] for a in cars})},
    })


# --- E5 the exit's vehicle check --------------------------------------------------------------


def look(photo: tuple):
    from sp_schemas.recognition import RecognitionSettings
    from spl_ml.eval import gate_pairs as tool

    return tool.look(MODELS_HERE, (DATA / photo[1]).read_bytes(), photo[0], RecognitionSettings())


def pairs() -> None:
    """Two different cars with one plate, judged by the platform's own exit rules."""
    from sp_schemas.recognition import RecognitionSettings
    from spl_ml.datasets.gate_pairs import read_list
    from spl_ml.eval import gate_pairs as tool

    listed, _ = read_list(DATA / "gate_pairs" / "vtid2.csv")
    s = RecognitionSettings()
    photos = sorted({(p.vehicle_class, photo) for p in listed for photo in (p.entry, p.exit)})
    looks = dict(zip(photos, in_parallel(look, photos), strict=True))
    result = {"photos": len(photos), "outcomes": {}}
    for kind, chosen in {"different": [p for p in listed if not p.same], "same": [p for p in listed if p.same]}.items():
        counts = Counter(tool.outcome(looks[p.vehicle_class, p.entry], looks[p.vehicle_class, p.exit], s).value
                         for p in chosen)
        result["outcomes"][kind] = {"n": len(chosen), **{o.value: common.share(counts[o.value], len(chosen))
                                                         for o in tool.Outcome}}
    common.save("e05_pairs", {
        **common.stamp("e02_e05_recogniser.py pairs"), "evidence": "public roadside photos of cars",
        "data": "VTID2, every pair of two different vehicles of the list",
        "settings": {k: getattr(s, k) for k in ("appearance_low", "appearance_high", "color_read", "type_read",
                                                "motorbike_similarity_hold")},
        **result,
    })


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=["plates", "types", "colours", "pairs"], nargs="+")
    args = parser.parse_args()
    from spl_ml.eval.latency import opt_out_of_power_throttling

    # Windows slows a process without a window about tenfold; the answers are the same either way.
    print(json.dumps({"main": str(MAIN), "power_throttling": opt_out_of_power_throttling()}), flush=True)
    for what in args.what:
        {"plates": plates, "types": types, "colours": colours, "pairs": pairs}[what]()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
