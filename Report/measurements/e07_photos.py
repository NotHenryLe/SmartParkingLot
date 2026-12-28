#!/usr/bin/env python3
"""The photos of E7: public car photos with an invented plate drawn on them.

    ml/.venv/Scripts/python.exe Report/measurements/e07_photos.py

Every plate is made up (spl_ml.datasets.synthetic_plates). A photo of VTID2 is put on a Full HD
frame, the plate is drawn on the car the recogniser finds, and the frame is kept only when the
recogniser reads that plate on that car: E7 measures what the platform decides and how fast, never how
well it reads. How many frames were left out is recorded. The frames go to .work/e07 (git-ignored) with
plan.json, the list of visits that e07_gate.py plays.
"""

import json
import multiprocessing
import random
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
# The gate's own rules; appended here so that the worker processes find them too.
sys.path.append(str(HERE.parents[1] / "platform" / "backend"))

import e02_e05_recogniser as recogniser

OUT = HERE / ".work" / "e07"
SEED = 20261226
W, H = 1920, 1080
COUNTS = {"honest": 40, "swapped_vehicle": 40, "other_plate": 40, "covered_plate": 20, "bare_plate": 20,
          "two_plates": 20, "duplicate_plate": 10}


def frame_of(photo: str):
    """The photo at full height on a grey Full HD frame."""
    import cv2
    import numpy as np

    image = cv2.imread(str(recogniser.DATA / photo))
    scale = min(W / image.shape[1], H / image.shape[0])
    image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    frame = np.full((H, W, 3), 128, np.uint8)
    y, x = (H - image.shape[0]) // 2, (W - image.shape[1]) // 2
    frame[y:y + image.shape[0], x:x + image.shape[1]] = image
    return frame


def car_box(photo: str) -> tuple[str, list[int] | None]:
    from spl_recognizer.pipeline import analyze

    seen = analyze(recogniser.MODELS_HERE, encoded(frame_of(photo))).vehicles
    cars = [v for v in seen if v.vehicle_class.value == "car"]
    return photo, list(cars[0].box) if cars else None


def encoded(frame) -> bytes:
    import cv2

    return cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes()


def drawn(plate: str, width: int, seed: int):
    import cv2
    import numpy as np
    from spl_ml.datasets.synthetic_plates import render_plate

    image, _ = render_plate(plate, "two_line_car", random.Random(seed))
    out = cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)
    return cv2.resize(out, (width, round(width * out.shape[0] / out.shape[1])), interpolation=cv2.INTER_AREA)


def paste(frame, box, picture, across: float = 0.5) -> None:
    x1, y1, x2, y2 = box
    h, w = picture.shape[:2]
    left = int(max(0, min(W - w, x1 + across * (x2 - x1) - w / 2)))
    top = int(max(0, min(H - h, y1 + 0.74 * (y2 - y1) - h / 2)))
    frame[top:top + h, left:left + w] = picture


def readable(photo: bytes, job: dict) -> bool:
    """Whether the platform's own rules call the drawn plate readable, or both plates of the car are seen."""
    from app.services.gate_subject import all_plates, gate_subject
    from app.services.recognition_rules import check_plate, plate_readable
    from sp_schemas.enums import VehicleClass
    from sp_schemas.recognition import RecognitionSettings
    from spl_recognizer.pipeline import analyze

    analysis = analyze(recogniser.MODELS_HERE, photo)
    found = [p.norm for v in analysis.vehicles for p in v.plates]
    if job["kind"] == "two":
        return {job["plate"], job["other"]} <= set(found)
    subject, s = gate_subject(analysis, VehicleClass.CAR, None), RecognitionSettings()
    if found != [job["plate"]] or subject.plate is None or subject.issues:
        return False
    plate = all_plates(analysis)[subject.plate]
    return plate_readable(plate, check_plate(plate, s), s)


def make(job: dict) -> dict:
    """One frame, and what the recogniser says of it."""
    import cv2
    import numpy as np

    width = 260
    if job["kind"] == "bare":
        frame = np.full((H, W, 3), 150, np.uint8)
        paste(frame, (0, 0, W, H * 0.7), drawn(job["plate"], 700, job["seed"]))
        ok = True
    else:
        frame, box = frame_of(job["photo"]), job["box"]
        if box is None or box[2] - box[0] < 3 * width:
            return {**job, "ok": False}
        if job["kind"] == "covered":
            paste(frame, box, np.full((210, 330, 3), 40, np.uint8))
        elif job["kind"] == "two":
            paste(frame, box, drawn(job["plate"], width, job["seed"]), 0.3)
            paste(frame, box, drawn(job["other"], width, job["seed"] + 1), 0.7)
        else:
            paste(frame, box, drawn(job["plate"], width, job["seed"]))
        frame = cv2.GaussianBlur(frame, (3, 3), 0)
        ok = job["kind"] == "covered" or readable(encoded(frame), job)
    (OUT / job["file"]).write_bytes(encoded(frame))
    return {**job, "ok": bool(ok)}


def main() -> int:
    from spl_ml.datasets.gate_pairs import read_list
    from spl_ml.datasets.synthetic_plates import random_plate

    OUT.mkdir(parents=True, exist_ok=True)
    listed, _ = read_list(recogniser.DATA / "gate_pairs" / "vtid2.csv")
    cars = [(p.entry, p.exit) for p in listed if p.same]
    rng = random.Random(SEED)
    plates: set[str] = set()

    def plate() -> str:
        while (norm := random_plate(rng, "NN-A/NNN.NN")) in plates:
            pass
        plates.add(norm)
        return norm

    visits = []
    for scenario, n in COUNTS.items():
        # More than needed: the ones whose plate cannot be read are left out.
        for i in range(n + n // 2):
            (a, a2), (b, _) = rng.sample(cars, 2)
            own, other, name = plate(), plate(), f"{scenario}-{i:03}"
            entry = {"kind": "plate", "photo": a, "plate": own, "file": f"{name}-in.jpg"}
            leaving = {"photo": a2, "plate": own, "file": f"{name}-out.jpg", "kind": "plate"} | {
                "swapped_vehicle": {"photo": b}, "other_plate": {"photo": b, "plate": other},
                "covered_plate": {"kind": "covered"}, "bare_plate": {"kind": "bare"},
                "two_plates": {"kind": "two", "other": other},
                "duplicate_plate": {"photo": b, "file": f"{name}-in2.jpg"}}.get(scenario, {})
            frames = [entry, leaving]
            if scenario == "duplicate_plate":
                frames.append({"kind": "plate", "photo": a2, "plate": own, "file": f"{name}-out.jpg"})
            visits.append({"scenario": scenario, "name": name, "plate": own, "frames": frames})
    jobs = [{**f, "seed": rng.randrange(2**31)} for v in visits for f in v["frames"]]
    clock = time.perf_counter()
    with multiprocessing.Pool(recogniser.WORKERS, recogniser.start_worker) as pool:
        boxes = dict(pool.imap_unordered(car_box, sorted({j["photo"] for j in jobs})))
        jobs = [{**j, "box": boxes[j["photo"]]} for j in jobs]
        print(f"{len(boxes)} photos looked at, {time.perf_counter() - clock:.0f} s", flush=True)
        made = {}
        for i, job in enumerate(pool.imap_unordered(make, jobs), 1):
            made[job["file"]] = job["ok"]
            recogniser.progress(i, len(jobs), clock)
    chosen, left_out = [], {}
    for scenario, n in COUNTS.items():
        mine = [v for v in visits if v["scenario"] == scenario]
        good = [v for v in mine if all(made[f["file"]] for f in v["frames"])]
        left_out[scenario] = {"made": len(mine), "readable": len(good), "used": min(n, len(good))}
        chosen += [{"scenario": scenario, "name": v["name"], "plate": v["plate"],
                    "files": [f["file"] for f in v["frames"]]} for v in good[:n]]
    keep = {f for v in chosen for f in v["files"]}
    for file in made.keys() - keep:
        (OUT / file).unlink(missing_ok=True)
    (OUT / "plan.json").write_text(json.dumps({"seed": SEED, "prepared": left_out, "visits": chosen}, indent=1),
                                   encoding="utf-8")
    print(json.dumps(left_out, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
