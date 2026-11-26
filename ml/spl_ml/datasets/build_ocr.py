"""Build ml/data/ocr/, the character-detection dataset, from every source's real plates.

    python -m spl_ml.datasets.build_ocr

Each image's characters are remapped to CHAR_CLASSES by the source's class names, its plate string
is read from the labels, and an image with an illegal character or an invalid plate is dropped and
counted. The plates are split 70/15/15 (seed 0) by plate string, so no plate is in two splits;
plates one character apart count as one plate here, since they are mostly one plate labelled two
ways.

Writes `images/{train,val,test}/`, `labels/{train,val,test}/`, `data.yaml`, `manifest.csv`
(`path,plate,line_type,source,split`), `build.json` (the counts kept and dropped, by reason, for
a report to quote) and `contact_test.jpg`, 30 random test crops with their strings to check by
eye. A rebuild replaces all of these, synthetic plates included: run
`spl_ml.datasets.synthetic_plates` again after it.
"""

import argparse
import csv
import hashlib
import json
import os
import random
import shutil
from collections import Counter, defaultdict
from collections.abc import Iterable
from pathlib import Path
from types import ModuleType

import cv2
import numpy as np

from spl_ml.datasets import winter2897
from spl_ml.datasets.ocr_common import (
    Dropped,
    YoloRow,
    boxes_of,
    read_truth,
    read_yolo,
    remap_rows,
    write_yolo,
)
from spl_ml.metrics import edit_distance
from spl_ml.paths import DATA
from spl_recognizer.plate_text import CHAR_CLASSES

OUT = DATA / "ocr"
SPLITS = (("train", 0.70), ("val", 0.15), ("test", 0.15))
#: Each source module has SOURCE, SOURCE_URL, LICENCE, NAMES (its class names in id order),
#: ERRATA (image stems found mislabelled by eye, with why), fetch() and samples(folder).
SOURCES: tuple[ModuleType, ...] = (winter2897,)
MANIFEST_COLUMNS = ("path", "plate", "line_type", "source", "split")
CONTACT_COUNT = 30


def _rank(seed: int, key: str) -> str:
    return hashlib.sha256(f"{seed}:{key}".encode()).hexdigest()


def split_by_plate(rows: list[dict], seed: int = 0) -> dict[str, list[dict]]:
    """Train, val and test, 70/15/15 of the plate strings, so every image of one plate lands in
    the same split. Rows that carry a `group` are kept together by it instead (the build groups
    near-duplicate plates). Groups are split per line type (a group's commonest `line_type`, when
    the rows carry one), so 2-line plates are spread 70/15/15 too.

    The groups are put in a random order by a seeded hash of their key, not by shuffling, so a
    group's place does not depend on the others: dropping one plate later moves at most the
    groups at the two cut points. The result depends only on the rows and the seed, not on their
    order."""
    by_group: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        by_group[str(row.get("group") or row["plate"])].append(row)
    strata: dict[str, list[str]] = defaultdict(list)
    for key, group in by_group.items():
        counts = Counter(str(r.get("line_type", "")) for r in group)
        strata[max(sorted(counts), key=counts.__getitem__)].append(key)

    splits: dict[str, list[dict]] = {name: [] for name, _ in SPLITS}
    for stratum in sorted(strata):
        keys = sorted(strata[stratum], key=lambda k: _rank(seed, k))
        n_train = round(SPLITS[0][1] * len(keys))
        n_val = round(SPLITS[1][1] * len(keys))
        for i, key in enumerate(keys):
            name = "train" if i < n_train else "val" if i < n_train + n_val else "test"
            group = sorted(by_group[key], key=lambda r: (str(r.get("path", "")), r["plate"]))
            splits[name].extend(group)
    return splits


def near_duplicate_groups(plates: Iterable[str]) -> dict[str, str]:
    """Each plate's group, named by its alphabetically first plate. Plates one edit apart share
    a group, joined transitively: one character substituted, or one inserted or deleted. In
    winter2897 such pairs are mostly one plate labelled two ways: 37-M1 079.18 is labelled
    37H107918 on one frame and 37M107918 on another, and 9xemay298 leaves out a digit hidden by
    glare (59X20354) that the next frame labels (59X203954). Splitting by the exact string alone
    would put one plate in two splits."""
    parent = {plate: plate for plate in plates}

    def root(plate: str) -> str:
        while parent[plate] != plate:
            parent[plate] = parent[parent[plate]]
            plate = parent[plate]
        return plate

    def join(a: str, b: str) -> None:
        a, b = root(a), root(b)
        parent[max(a, b)] = min(a, b)

    buckets: dict[str, list[str]] = defaultdict(list)
    for plate in sorted(parent):
        for i in range(len(plate)):
            buckets[f"{plate[:i]}?{plate[i + 1 :]}"].append(plate)  # a substitution at i
            shorter = plate[:i] + plate[i + 1 :]  # a deletion at i
            if shorter in parent:
                join(plate, shorter)
    for bucket in buckets.values():
        for other in bucket[1:]:
            join(bucket[0], other)
    return {plate: root(plate) for plate in parent}


def crossings(splits: dict[str, list[dict]]) -> list[tuple[str, str, str, str]]:
    """Every pair of plates in different splits that are the same or one edit apart, as
    (plate, split, plate, split). The leakage check, worked out apart from near_duplicate_groups:
    two strings one edit apart share a string after at most one deletion from each, and each
    candidate pair is confirmed with edit_distance."""
    where = sorted({(row["plate"], split) for split, rows in splits.items() for row in rows})
    buckets: dict[str, set[tuple[str, str]]] = defaultdict(set)
    for plate, split in where:
        buckets[plate].add((plate, split))
        for i in range(len(plate)):
            buckets[plate[:i] + plate[i + 1 :]].add((plate, split))
    pairs: set[tuple[str, str, str, str]] = set()
    for members in buckets.values():
        for a in members:
            for b in members:
                if a < b and a[1] != b[1] and edit_distance(a[0], b[0]) <= 1:
                    pairs.add((*a, *b))
    return sorted(pairs)


def _clip(rows: list[YoloRow]) -> list[YoloRow]:
    """Boxes cut to the image; a box wholly outside it drops the image."""
    clipped: list[YoloRow] = []
    for c, cx, cy, w, h in rows:
        x1, x2 = max(0.0, cx - w / 2), min(1.0, cx + w / 2)
        y1, y2 = max(0.0, cy - h / 2), min(1.0, cy + h / 2)
        if x2 <= x1 or y2 <= y1:
            raise Dropped("box outside the image")
        clipped.append((c, (x1 + x2) / 2, (y1 + y2) / 2, x2 - x1, y2 - y1))
    return clipped


def collect(source: ModuleType) -> tuple[list[dict], Counter]:
    """A source's usable images as manifest rows, and the count of each reason for a drop. An
    image in the source's ERRATA is still returned, with the reason in `erratum`:
    group_and_drop_errata drops it."""
    rows: list[dict] = []
    dropped: Counter = Counter()
    for image, label in source.samples(source.fetch()):
        try:
            if not image.is_file():
                raise Dropped("missing image")
            labels = _clip(remap_rows(read_yolo(label), source.NAMES))
            if not labels:
                raise Dropped("empty label")
            truth = read_truth(boxes_of(labels))
            if cv2.imread(str(image)) is None:
                raise Dropped("unreadable image")
        except Dropped as reason:
            dropped[f"{source.SOURCE}: {reason}"] += 1
            continue
        plate, line_type = truth
        rows.append(
            {
                "path": f"{source.SOURCE}_{image.stem}{image.suffix.lower()}",
                "plate": plate,
                "line_type": line_type.value,
                "source": source.SOURCE,
                "image": image,
                "labels": labels,
                "erratum": source.ERRATA.get(image.stem),
            }
        )
    return rows, dropped


def group_and_drop_errata(rows: list[dict]) -> tuple[list[dict], Counter]:
    """The rows that are not errata, each with its near-duplicate `group`, and the count of
    errata dropped. The groups are formed with the errata still in: a mislabelled frame is
    usually the near-duplicate that names its group, and renaming the group would move the
    plate to another split, undoing the check by eye of the split it was in."""
    groups = near_duplicate_groups({row["plate"] for row in rows})
    kept: list[dict] = []
    dropped: Counter = Counter()
    for row in rows:
        if row.get("erratum"):
            dropped[f"{row['source']}: listed as mislabelled"] += 1
        else:
            kept.append({**row, "group": groups[row["plate"]]})
    return kept, dropped


def _clear(out: Path) -> None:
    """Remove what an earlier build (and synthetic_plates) wrote, nothing else."""
    for sub in ("images", "labels"):
        if (out / sub).is_dir():
            shutil.rmtree(out / sub)
    written = ("manifest.csv", "data.yaml", "build.json", "contact_test.jpg", "contact_synth.jpg")
    for name in written:
        (out / name).unlink(missing_ok=True)


def write(out: Path, splits: dict[str, list[dict]]) -> None:
    """The images, labels, data.yaml and manifest.csv. Each row's `path` becomes its path under
    `out`, `images/<split>/<file>`."""
    _clear(out)
    with open(out / "manifest.csv", "w", newline="", encoding="utf-8") as f:
        manifest = csv.DictWriter(f, MANIFEST_COLUMNS, extrasaction="ignore")
        manifest.writeheader()
        for split, rows in splits.items():
            (out / "images" / split).mkdir(parents=True)
            (out / "labels" / split).mkdir(parents=True)
            for row in rows:
                name = row["path"]
                shutil.copyfile(row["image"], out / "images" / split / name)
                write_yolo(out / "labels" / split / f"{Path(name).stem}.txt", row["labels"])
                row["path"] = f"images/{split}/{name}"
                row["split"] = split
                manifest.writerow(row)
    (out / "data.yaml").write_text(
        "# Written by spl_ml.datasets.build_ocr. No `path`: Ultralytics then takes the dataset\n"
        "# root to be this file's folder.\n"
        "train: images/train\nval: images/val\ntest: images/test\n"
        f"nc: {len(CHAR_CLASSES)}\nnames: {json.dumps(list(CHAR_CLASSES))}\n",
        encoding="utf-8",
    )


def contact_sheet(
    out: Path, rows: list[dict], seed: int = 0, name: str = "contact_test.jpg"
) -> Path:
    """CONTACT_COUNT random rows, each crop with its boxes and its plate string, in a grid."""
    cell_w, cell_h, text_h, columns = 256, 200, 48, 5
    chosen = random.Random(seed).sample(rows, min(CONTACT_COUNT, len(rows)))
    n_rows = -(-len(chosen) // columns)
    sheet = np.full((n_rows * cell_h, columns * cell_w, 3), 255, np.uint8)
    for i, row in enumerate(chosen):
        img = cv2.imread(str(out / row["path"]))
        h, w = img.shape[:2]
        scale = min((cell_w - 8) / w, (cell_h - text_h - 8) / h)
        img = cv2.resize(img, (max(1, round(w * scale)), max(1, round(h * scale))))
        for _, cx, cy, bw, bh in row["labels"]:
            p1 = (round((cx - bw / 2) * img.shape[1]), round((cy - bh / 2) * img.shape[0]))
            p2 = (round((cx + bw / 2) * img.shape[1]), round((cy + bh / 2) * img.shape[0]))
            cv2.rectangle(img, p1, p2, (0, 170, 0), 1)
        top, left = (i // columns) * cell_h + 4, (i % columns) * cell_w + 4
        sheet[top : top + img.shape[0], left : left + img.shape[1]] = img
        text = f"{row['plate']}  {'2-line' if row['line_type'] == 'double' else '1-line'}"
        bottom = (i // columns + 1) * cell_h
        font = cv2.FONT_HERSHEY_SIMPLEX
        cv2.putText(sheet, text, (left, bottom - 24), font, 0.65, (0, 0, 200), 2)
        cv2.putText(sheet, Path(row["path"]).stem, (left, bottom - 8), font, 0.4, (90, 90, 90), 1)
    path = out / name
    cv2.imwrite(str(path), sheet)
    return path


def build_record(splits: dict[str, list[dict]], dropped: Counter, seed: int) -> dict:
    """What build.json records, for a report to quote: the sources, the images and plates kept
    per split and line type, every drop by its reason (the 2-row layout check apart from an
    invalid string), the near-duplicate groups and the leakage check. The synthetic plates are
    added afterwards (manifest.csv's `source=synthetic` rows), so they are not in it."""
    real = [row for rows in splits.values() for row in rows]
    groups: dict[str, set[str]] = defaultdict(set)
    for row in real:
        groups[row["group"]].add(row["plate"])

    def count(rows: list[dict]) -> dict:
        return {"images": len(rows), "plates": len({row["plate"] for row in rows})}

    return {
        "seed": seed,
        "splits_rule": (
            "70/15/15 of the near-duplicate groups (plates one edit apart) within each line type,"
            " ordered by sha256(seed:group)"
        ),
        "sources": [
            {"source": s.SOURCE, "url": s.SOURCE_URL, "licence": s.LICENCE} for s in SOURCES
        ],
        "kept": count(real),
        "splits": {
            split: {
                line_type: count([row for row in rows if row["line_type"] == line_type])
                for line_type in ("single", "double")
            }
            for split, rows in splits.items()
        },
        "dropped": dict(sorted(dropped.items(), key=lambda kv: (-kv[1], kv[0]))),
        "dropped_total": sum(dropped.values()),
        "near_duplicate_groups": sum(1 for plates in groups.values() if len(plates) > 1),
        "crossings": len(crossings(splits)),
    }


def report(splits: dict[str, list[dict]], dropped: Counter) -> None:
    print(f"{'split':6} {'lines':7} {'source':12} {'images':>7} {'plates':>7}")
    for split, rows in splits.items():
        for line_type in ("single", "double"):
            for source in SOURCES:
                group = [
                    r for r in rows if r["line_type"] == line_type and r["source"] == source.SOURCE
                ]
                plates = len({r["plate"] for r in group})
                print(f"{split:6} {line_type:7} {source.SOURCE:12} {len(group):7} {plates:7}")
    real = [r for rows in splits.values() for r in rows]
    for line_type in ("all", "single", "double"):
        group = [r for r in real if line_type in ("all", r["line_type"])]
        plates = len({r["plate"] for r in group})
        print(f"total {line_type:7}: {len(group)} images, {plates} plates")
    print("dropped:")
    for reason, n in sorted(dropped.items(), key=lambda kv: (-kv[1], kv[0])):
        print(f"  {reason:40} {n:6}")
    print(f"  {'total':40} {sum(dropped.values()):6}")

    members: dict[str, set[str]] = defaultdict(set)
    split_of: dict[str, set[str]] = defaultdict(set)
    for split, rows in splits.items():
        for r in rows:
            members[r["group"]].add(r["plate"])
            split_of[r["group"]].add(split)
    joined = {g: sorted(p) for g, p in members.items() if len(p) > 1}
    print(f"near-duplicate groups (plates one edit apart, kept in one split): {len(joined)}")
    for group, plates in sorted(joined.items()):
        print(f"  {'/'.join(sorted(split_of[group]))}: {' '.join(plates)}")
    crossing = crossings(splits)
    print(f"plates in different splits that are the same or one edit apart: {len(crossing)}")
    for a, split_a, b, split_b in crossing:
        print(f"  {a} ({split_a}) {b} ({split_b})")

    test_double = len({r["plate"] for r in splits["test"] if r["line_type"] == "double"})
    plates = len({r["plate"] for r in real})
    double = len({r["plate"] for r in real if r["line_type"] == "double"})
    if test_double < 100:
        print(f"STOP: {test_double} real 2-line test plates, fewer than 100 - too few to judge")
    if plates < 1500 or double < 300:
        print(
            f"note: {plates} real plates, {double} of them 2-line (the plan hopes for 1,500 and"
            " 300): the synthetic plates of synthetic_plates carry the training"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    rows: list[dict] = []
    dropped: Counter = Counter()
    for source in SOURCES:
        print(f"{source.SOURCE}: {source.SOURCE_URL} (licence: {source.LICENCE})")
        source_rows, source_dropped = collect(source)
        rows += source_rows
        dropped += source_dropped
    if not os.environ.get("ROBOFLOW_API_KEY"):
        print("roboflow: skipped, ROBOFLOW_API_KEY is not set")
    else:
        print("roboflow: no Universe dataset is configured as a source yet")

    rows, errata = group_and_drop_errata(rows)
    dropped += errata
    args.out.mkdir(parents=True, exist_ok=True)
    splits = split_by_plate(rows, args.seed)
    write(args.out, splits)
    report(splits, dropped)
    record = build_record(splits, dropped, args.seed)
    (args.out / "build.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(f"contact sheet: {contact_sheet(args.out, splits['test'], args.seed)}")
    print(f"written: {args.out}")


if __name__ == "__main__":
    main()
