"""Lists of photo pairs for measuring the vehicle check at the gates (spec sections 7.2, 7.3).

    python -m spl_ml.datasets.gate_pairs own
    python -m spl_ml.datasets.gate_pairs vtid2

A pair is an entry photo and an exit photo: of one vehicle, or of two vehicles of one class. Each
vehicle gives two photos, and each entry photo is put against every exit photo of its class.

- `own`: the user's photos, one folder per vehicle, under ml/data/raw/gate_pairs/ (ml/README.md);
- `vtid2`: a stand-in from public road photos already on the disk (VTID2, CC BY 4.0). Two photos
  of one folder that look nearly the same are taken to be one car. They are not gate photos, and
  most of these pairs are one camera frame saved twice (another crop, another blur over the
  plate), so the two photos of a car are far more alike than two photos from two gates.

Writes ml/data/gate_pairs/<command>.csv (the pairs) and .json (what the list is, and what it
cannot show); `read_list` reads them back. Both are under ml/data, so git ignores them: photos of
real vehicles hold plates and faces. Nothing is downloaded.
"""

import argparse
import csv
import json
import re
import sys
import unicodedata
from collections import Counter
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path

import imagehash
from PIL import Image, ImageOps
from sp_schemas.enums import VehicleClass

from spl_ml.console import utf8_output
from spl_ml.datasets.body_type import (
    MAX_DISTANCE,
    NEGATIVE,
    VTID2,
    VTID2_VERSION,
    images_under,
    perceptual_hash,
    vtid2_label,
)
from spl_ml.paths import DATA

COLUMNS = ("photo_a", "photo_b", "vehicle_a", "vehicle_b", "vehicle_class", "same_model")
#: What the .json beside a list must say. It may also hold `limits`, a list of sentences: what
#: the list cannot show.
ABOUT = ("source", "licence", "gate_set", "same_by")
#: The photos of the user's own vehicles that the tool opens.
PHOTO_SUFFIXES = {".jpg", ".jpeg", ".png"}
MODEL_COLUMNS = ("vehicle_class", "vehicle", "model")
#: Files that Windows and macOS put into a folder by themselves.
_SYSTEM_FILES = {"desktop.ini", "thumbs.db"}
#: Pairs of VTID2 photos that look alike and show two cars, found by looking at every pair.
TWO_CARS: frozenset[tuple[str, str]] = frozenset(
    {
        ("Pickup/PHOTO_86.jpg", "Pickup/PHOTO_351.jpg"),
        ("Pickup/PHOTO_86.jpg", "Pickup/PHOTO_1055.jpg"),
        ("Seden/PHOTO_7.jpg", "Seden/PHOTO_604.jpg"),
        ("Seden/PHOTO_7.jpg", "Seden/PHOTO_723.jpg"),
        ("Seden/PHOTO_7.jpg", "Seden/PHOTO_1224.jpg"),
        ("Seden/PHOTO_25.jpg", "Seden/PHOTO_1085.jpg"),
    }
)
#: VTID2 photos of a car that the list already has as another vehicle, found by eye. Left in,
#: that car would be compared with itself as two different vehicles.
SAME_CAR: frozenset[str] = frozenset(
    {
        "Hatchback/PHOTO_19.jpg",
        "Hatchback/PHOTO_26.jpg",
        "Hatchback/PHOTO_27.jpg",
        "Hatchback/PHOTO_41.jpg",
        "Hatchback/PHOTO_45.jpg",
        "Hatchback/PHOTO_59.jpg",
        "Hatchback/PHOTO_62.jpg",
        "Hatchback/PHOTO_68.jpg",
        "Hatchback/PHOTO_86.jpg",
        "Hatchback/PHOTO_92.jpg",
        "Hatchback/PHOTO_104.jpg",
        "Hatchback/PHOTO_115.jpg",
        "Hatchback/PHOTO_168.jpg",
        "Hatchback/PHOTO_262.jpg",
        "Hatchback/PHOTO_307.jpg",
        "Hatchback/PHOTO_319.jpg",
        "Hatchback/PHOTO_343.jpg",
        "Hatchback/PHOTO_377.jpg",
        "Hatchback/PHOTO_482.jpg",
        "Hatchback/PHOTO_514.jpg",
        "Pickup/PHOTO_61.jpg",
        "Pickup/PHOTO_122.jpg",
        "SUV/PHOTO_26.jpg",
        "SUV/PHOTO_58.jpg",
        "SUV/PHOTO_61.jpg",
        "SUV/PHOTO_89.jpg",
        "SUV/PHOTO_118.jpg",
        "SUV/PHOTO_138.jpg",
        "SUV/PHOTO_158.jpg",
        "SUV/PHOTO_362.jpg",
        "Seden/PHOTO_49.jpg",
        "Seden/PHOTO_91.jpg",
        "Seden/PHOTO_1005.jpg",
        "Seden/PHOTO_1158.jpg",
    }
)
#: What the VTID2 list cannot show, for the report. (SAME_CAR names both photos of each car.)
VTID2_LIMITS = [
    "The body-type model was trained on part of these photos, so its body types are better here"
    " than at a gate.",
    "The recognizer gives another colour for about one in five of such cars, as the check counts"
    " colours (ml/reports/2026-12-24-colour-roi.md). A misread colour can make two different cars"
    " look alike, and two alike look different, so it works both ways.",
    f"{len(SAME_CAR) // 2} cars were left out because the list already had them. They were found"
    " by eye, among the pairs that the check's own image comparison ranked as most alike. So a"
    " few different cars that look alike may have gone with them, which makes the check look"
    " better, and a few cars may still be in the list twice, which makes it look worse.",
    "The plates are blurred, so these photos say nothing about reading plates.",
]


@dataclass(frozen=True)
class Vehicle:
    name: str  # unique within its class
    vehicle_class: VehicleClass
    entry: str  # both photos relative to the data folder, with forward slashes
    exit: str
    model: str | None = None


@dataclass(frozen=True)
class Pair:
    """One row of a list, as `read_list` gives it."""

    vehicle_class: VehicleClass
    entry: str
    exit: str
    vehicle_a: str
    vehicle_b: str
    same_model: bool  # two vehicles that are known to be of one model

    @property
    def same(self) -> bool:
        return self.vehicle_a == self.vehicle_b


def pairs_of(vehicles: Sequence[Vehicle]) -> list[dict[str, str]]:
    """Every entry photo against every exit photo of its class, as rows with COLUMNS. `same_model`
    is "1" or "0" for two vehicles whose models are both known, else empty."""
    classes = dict.fromkeys(v.vehicle_class for v in vehicles)
    rows = []
    for vehicle_class in classes:
        same_class = [v for v in vehicles if v.vehicle_class == vehicle_class]
        for a in same_class:
            for b in same_class:
                same_model = ""
                if a.name != b.name and a.model and b.model:
                    same = a.model.strip().casefold() == b.model.strip().casefold()
                    same_model = "1" if same else "0"
                values = (a.entry, b.exit, a.name, b.name, vehicle_class.value, same_model)
                rows.append(dict(zip(COLUMNS, values, strict=True)))
    return rows


def _upright_hash(path: Path) -> int:
    """perceptual_hash() of the picture as it is shown: a phone often saves it lying down and
    says in the EXIF data how to turn it."""
    with Image.open(path) as image:
        image.draft("RGB", (256, 256))
        return int(str(imagehash.phash(ImageOps.exif_transpose(image))), 16)


def _hash_or_none(path: Path, *, upright: bool = False) -> int | None:
    """None for a file that cannot be opened. ImportError too: once Ultralytics is imported, its
    own Image.open asks for a HEIC package when it does not know the file."""
    try:
        return _upright_hash(path) if upright else perceptual_hash(path)
    except (OSError, SyntaxError, ValueError, ImportError, Image.DecompressionBombError):
        return None


def _near(a: int, b: int) -> bool:
    """Whether two photos with these hashes are nearly the same picture."""
    return (a ^ b).bit_count() <= MAX_DISTANCE


# --- the user's own photos -------------------------------------------------------------------


def _listed(folder: Path) -> list[Path]:
    """What is in a folder, in name order, without the files the system put there."""
    return sorted(
        (
            path
            for path in folder.iterdir()
            if not path.name.startswith(".") and path.name.casefold() not in _SYSTEM_FILES
        ),
        key=lambda path: path.name.casefold(),
    )


def _is_copy(photo: Path, first: Path) -> bool:
    """Whether this is the first photo again: a second download, or a phone's edited copy. A file
    that cannot be opened is none: it stays in the list, and the measuring tool names it."""
    hashes = [_hash_or_none(path, upright=True) for path in (photo, first)]
    return None not in hashes and _near(*hashes)


def _vehicle(
    folder: Path, vehicle_class: VehicleClass, data: Path, left_out: list[str]
) -> Vehicle | None:
    """The vehicle of one folder: its first two photos by name, the entry photo first. A copy of
    the first one is not the second."""
    where = f"{vehicle_class.value}/{folder.name}"
    photos: list[Path] = []
    for path in _listed(folder):
        name = f"{where}/{path.name}"
        if path.is_dir():
            left_out.append(f"{name}: a folder; put the photos directly in the vehicle's folder")
        elif path.suffix.lower() not in PHOTO_SUFFIXES:
            left_out.append(f"{name}: not a .jpg, .jpeg or .png; save it as JPEG")
        elif len(photos) == 2:
            left_out.append(f"{name}: only the first two photos of a vehicle are used")
        elif photos and _is_copy(path, photos[0]):
            left_out.append(f"{name}: nearly the same picture as {photos[0].name}")
        else:
            photos.append(path)
    if len(photos) < 2:
        left_out.append(f"{where}: needs two photos, has {len(photos)}")
        return None
    entry, exit_ = (path.relative_to(data).as_posix() for path in photos)
    return Vehicle(folder.name, vehicle_class, entry, exit_)


def _models(path: Path) -> dict[tuple[str, str], str]:
    """models.csv as {(class, vehicle): model}. Excel's UTF-8 marker is allowed."""
    try:
        with path.open(newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            if not set(MODEL_COLUMNS) <= set(reader.fieldnames or ()):
                raise ValueError(
                    f"{path}: the first line must be {','.join(MODEL_COLUMNS)} (with commas)"
                )
            rows = [[(row[column] or "").strip() for column in MODEL_COLUMNS] for row in reader]
            # Excel leaves rows of commas behind.
            rows = [row for row in rows if row[1] or row[2]]
    except UnicodeDecodeError as error:
        raise ValueError(f"{path}: not UTF-8; save it as 'CSV UTF-8'") from error
    # One letter with its marks can be written in two ways; a folder name and a typed one differ.
    return {(c.casefold(), unicodedata.normalize("NFC", name)): model for c, name, model in rows}


def own_vehicles(data: Path) -> tuple[list[Vehicle], list[str]]:
    """The vehicles under <data>/raw/gate_pairs/<class>/<vehicle>/, and one line for each thing
    left out."""
    root = data / "raw" / "gate_pairs"
    vehicles: list[Vehicle] = []
    left_out: list[str] = []
    if not root.is_dir():
        return vehicles, left_out
    misplaced = "put it in a folder of its vehicle, inside car or motorbike"
    classes = {c.value: c for c in VehicleClass}
    models_file = None
    for folder in _listed(root):
        if not folder.is_dir():
            if folder.name.casefold() == "models.csv":
                models_file = folder
            else:
                left_out.append(f"{folder.name}: {misplaced}")
            continue
        vehicle_class = classes.get(folder.name.casefold())
        if vehicle_class is None:
            expected = " or ".join(sorted(classes))
            left_out.append(f"{folder.name}: not a vehicle class, expected {expected}")
            continue
        for path in _listed(folder):
            if not path.is_dir():
                left_out.append(f"{folder.name}/{path.name}: {misplaced}")
            elif vehicle := _vehicle(path, vehicle_class, data, left_out):
                vehicles.append(vehicle)
    if models_file:
        models = _models(models_file)
        for i, v in enumerate(vehicles):
            key = (v.vehicle_class.value, unicodedata.normalize("NFC", v.name))
            if model := models.pop(key, None):
                vehicles[i] = replace(v, model=model)
        found = {
            (v.vehicle_class.value, unicodedata.normalize("NFC", v.name)) for v in vehicles
        }
        left_out += [
            f"models.csv: {vehicle_class}/{name}: there is no such vehicle"
            for vehicle_class, name in models
            if (vehicle_class, name) not in found
        ]
    return vehicles, left_out


# --- VTID2 -----------------------------------------------------------------------------------


def _number(path: Path) -> tuple[list[int], str, str]:
    """PHOTO_2 before PHOTO_10; the folders are taken side by side."""
    return [int(n) for n in re.findall(r"\d+", path.stem)], path.parent.name, path.name


def vtid2_vehicles(data: Path, limit: int = 130) -> list[Vehicle]:
    """At most `limit` cars, each two VTID2 photos of one folder whose perceptual hashes are 1 to
    MAX_DISTANCE bits apart: nearly the same picture, but not a copy of the file. The photos are
    taken in the order of their numbers. A photo within MAX_DISTANCE bits of a chosen one is not
    used again, so that one car is not two vehicles. Only what is on the disk is read."""
    raw = data / "raw" / VTID2.name
    photos = sorted(
        (path for path, folder in images_under(raw) if vtid2_label(folder) not in (None, NEGATIVE)),
        key=_number,
    )
    if not photos:
        raise FileNotFoundError(
            f"{raw}: no VTID2 photos here; step 5 of ml/README.md (the body-type set)"
            " downloads them"
        )
    with ThreadPoolExecutor(8) as pool:
        hashed = [
            (path, h)
            for path, h in zip(photos, pool.map(_hash_or_none, photos), strict=True)
            if h is not None
        ]
    if len(hashed) < len(photos):
        print(f"vtid2: {len(photos) - len(hashed)} photos could not be read", file=sys.stderr)

    # The hashes of the photos in use, from the start those of the cars that must not come again.
    chosen = [h for path, h in hashed if path.relative_to(raw).as_posix() in SAME_CAR]

    def used(h: int) -> bool:
        return any(_near(h, other) for other in chosen)

    vehicles: list[Vehicle] = []
    for i, (first, h) in enumerate(hashed):
        if len(vehicles) == limit:
            break
        if used(h):
            continue
        entry = first.relative_to(raw).as_posix()
        for second, other in hashed[i + 1 :]:
            exit_ = second.relative_to(raw).as_posix()
            if (
                second.parent == first.parent
                and h != other
                and _near(h, other)
                and (entry, exit_) not in TWO_CARS
                and not used(other)
            ):
                chosen += [h, other]
                prefix = raw.relative_to(data).as_posix()
                vehicles.append(
                    Vehicle(
                        entry.rsplit(".", 1)[0],
                        VehicleClass.CAR,
                        f"{prefix}/{entry}",
                        f"{prefix}/{exit_}",
                    )
                )
                break
    return vehicles


# --- the list --------------------------------------------------------------------------------


def write(out: Path, rows: list[dict[str, str]], about: dict) -> None:
    """The pairs as <out>.csv and what the list is as <out>.json."""
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.with_suffix(".csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    text = json.dumps(about, indent=2, ensure_ascii=False) + "\n"
    out.with_suffix(".json").write_text(text, encoding="utf-8")


def read_list(path: Path) -> tuple[list[Pair], dict]:
    """The pairs of <path>.csv, and what the .json beside it says the list is."""
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if not set(COLUMNS) <= set(reader.fieldnames or ()):
            raise ValueError(f"{path}: the first line must be {','.join(COLUMNS)} (with commas)")
        pairs = [
            Pair(
                VehicleClass(row["vehicle_class"]),
                row["photo_a"],
                row["photo_b"],
                row["vehicle_a"],
                row["vehicle_b"],
                row["same_model"] == "1",
            )
            for row in reader
        ]
    if not pairs:
        raise ValueError(f"{path}: no pairs in it")
    beside = path.with_suffix(".json")
    try:
        said = json.loads(beside.read_text(encoding="utf-8"))
    except ValueError as error:
        raise ValueError(f"{beside}: {error}") from error
    if missing := [key for key in ABOUT if key not in said]:
        raise ValueError(f"{beside}: does not say {', '.join(missing)}")
    about = {key: said[key] for key in ABOUT}
    # Only a plain true makes the figures count for a gate.
    about["gate_set"] = said["gate_set"] is True
    about["limits"] = said.get("limits", [])
    return pairs, about


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("own", "vtid2"))
    parser.add_argument("--data", type=Path, default=DATA)
    args = parser.parse_args(argv)
    utf8_output()

    try:
        if args.command == "own":
            vehicles, left_out = own_vehicles(args.data)
            for line in left_out:
                print(f"left out: {line}")
            if not vehicles:
                print(
                    f"no vehicle with two photos under {args.data.as_posix()}/raw/gate_pairs;"
                    " ml/README.md says where the photos go",
                    file=sys.stderr,
                )
                return 2
            about = {
                "source": "photos of vehicles taken for this measurement",
                "licence": "private: taken with the owners' knowledge, not to be shared",
                "gate_set": True,
                "same_by": "one folder for each vehicle, filled by the person who took the photos",
                "limits": [],
            }
        else:
            vehicles = vtid2_vehicles(args.data)
            about = {
                "source": f"{VTID2.title}, {VTID2.url}",
                "licence": VTID2.licence,
                "gate_set": False,
                "same_by": f"two photos of one folder whose perceptual hashes are 1 to"
                f" {MAX_DISTANCE} bits apart; the pairs that VTID2 version {VTID2_VERSION} gives"
                " with all its photos readable were looked at by eye, and those showing two cars,"
                " or a car already listed, are left out by name; most pairs are one camera frame"
                " saved twice, so the same vehicle looks far more alike than at a gate, and the"
                " plates are blurred",
                "limits": VTID2_LIMITS,
            }
        about["vehicles"] = dict(Counter(v.vehicle_class.value for v in vehicles))
        rows = pairs_of(vehicles)
        out = args.data / "gate_pairs" / args.command
        write(out, rows, about)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2
    print(f"vehicles: {about['vehicles']}; pairs: {len(rows)}; written: {out.as_posix()}.csv")
    return 0


if __name__ == "__main__":
    sys.exit(main())
