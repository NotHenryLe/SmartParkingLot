"""Build ml/data/body_type/, the car body-type dataset: five classes from public car photos,
near-duplicates removed, split 70/15/15 by label.

    python -m spl_ml.datasets.body_type

One function per source, each downloading once into its own folder under ml/data/raw/ and
returning (image, the source's class name) pairs:
- `kaggle_body_type`: Kaggle ademboukhris/cars-body-type-cropped (CC0), skipped with an
  instruction when ~/.kaggle/kaggle.json is absent;
- `vtid2`: Mendeley VTID2 (CC BY 4.0), Thai road photos in five folders; its `Other` folder is not
  a body type, and its images go to negatives/, where the trainer measures the `other` rejection;
- `stanford_cars`: Stanford Cars from the Hugging Face mirror tanganke/stanford_cars, which keeps
  the 196 class names ("BMW M3 Coupe 2012"); `map_label` reads the body type from the name.

The sources are pooled in that order and each image's perceptual hash is compared with those of
the images kept before it: within MAX_DISTANCE bits, it is dropped as a near-duplicate (the Kaggle
set is cropped from Stanford Cars, so one photo can come from two sources). The negatives are
pooled too, so no photo is both a negative and a labelled image. Then each (label, source) stratum
is split 70/15/15 by a seeded hash of the image's name (seed 0).

Writes `{train,val,test}/<label>/<name>.jpg`, `negatives/<name>.jpg`, `manifest.csv`
(`path,label,split,source,source_label,source_ref,phash`) and `build.json`, the counts the
trainer's report quotes. A rebuild replaces all of these and keeps `features/` (the trainer's
embedding cache, keyed by file content). The sources are data: they are downloaded and read,
nothing in them is run.
"""

import argparse
import csv
import hashlib
import json
import re
import shutil
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import imagehash
from PIL import Image
from sp_schemas.enums import VehicleType

from spl_ml.paths import DATA, REPO, use_d_drive_caches

OUT = DATA / "body_type"
RAW = DATA / "raw"
#: The five body types the head is trained on, in its class order. `truck` comes from the
#: vehicle detector and `other` from a probability threshold (spec section 4.3).
CLASSES: tuple[str, ...] = tuple(
    t.value
    for t in (
        VehicleType.SEDAN,
        VehicleType.SUV_CROSSOVER,
        VehicleType.HATCHBACK,
        VehicleType.PICKUP,
        VehicleType.VAN_MINIBUS,
    )
)
#: The label of a negative: a vehicle the source says is none of its body types.
NEGATIVE = VehicleType.OTHER.value
SPLITS = (("train", 0.70), ("val", 0.15), ("test", 0.15))
#: Perceptual hashes (64-bit pHash) at most this many bits apart are one photo.
MAX_DISTANCE = 4
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
MANIFEST_COLUMNS = ("path", "label", "split", "source", "source_label", "source_ref", "phash")

#: A keyword in a source's class name, as a pattern, and the body type it means; the first that
#: appears as a whole word (an optional plural allowed) decides, so the most specific come first:
#: "Ford E-Series Wagon Van" is a van, "Dodge Ram Pickup 3500 Crew Cab" a pickup.
_KEYWORDS: tuple[tuple[str, str], ...] = (
    (r"mini[ -]?van", VehicleType.VAN_MINIBUS),
    (r"mini[ -]?bus", VehicleType.VAN_MINIBUS),
    (r"van", VehicleType.VAN_MINIBUS),
    (r"pick[ _-]?up", VehicleType.PICKUP),
    (r"super[ -]?cab", VehicleType.PICKUP),
    (r"cab", VehicleType.PICKUP),
    (r"suv", VehicleType.SUV_CROSSOVER),
    (r"crossover", VehicleType.SUV_CROSSOVER),
    (r"hatchback", VehicleType.HATCHBACK),
    (r"wagon", VehicleType.HATCHBACK),
    (r"sedan", VehicleType.SEDAN),
    (r"coupe", VehicleType.SEDAN),
    (r"convertible", VehicleType.SEDAN),
)
_PATTERNS = tuple(
    (re.compile(rf"(?<![a-z0-9]){keyword}(?:e?s)?(?![a-z0-9])"), label.value)
    for keyword, label in _KEYWORDS
)


def map_label(source_label: str) -> str | None:
    """The body type a source's class name means, by keyword (case-insensitive, whole words):
    SUV and crossover are suv_crossover; van, minivan and minibus van_minibus; cab and pickup
    pickup; coupe and convertible sedan; wagon hatchback. None drops the image."""
    text = source_label.lower()
    for pattern, label in _PATTERNS:
        if pattern.search(text):
            return label
    return None


@dataclass(frozen=True)
class Source:
    #: The folder under ml/data/raw/ and the prefix of each image's name.
    name: str
    title: str
    url: str
    licence: str


KAGGLE = Source(
    "kaggle",
    "Cars Body Type Cropped (Kaggle ademboukhris/cars-body-type-cropped)",
    "https://www.kaggle.com/datasets/ademboukhris/cars-body-type-cropped",
    "CC0 1.0 (public domain)",
)
KAGGLE_REF = "ademboukhris/cars-body-type-cropped"
KAGGLE_TOKEN = Path.home() / ".kaggle" / "kaggle.json"

VTID2 = Source(
    "vtid2",
    "Vehicle Type Image Dataset (Version 2): VTID2, version 3, by N. Boonsirisumpun and"
    " O. Surinta (Mendeley Data, doi:10.17632/htsngg9tpc.3)",
    "https://data.mendeley.com/datasets/htsngg9tpc",
    "CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)",
)
VTID2_ID = "htsngg9tpc"
VTID2_VERSION = 3
VTID2_API = f"https://data.mendeley.com/public-api/datasets/{VTID2_ID}"
#: VTID2's folder names that are not spelled as map_label expects.
_VTID2_FOLDERS = {"Seden": "Sedan"}
_VTID2_NEGATIVES = "Other"

STANFORD = Source(
    "stanford_cars",
    "Stanford Cars (J. Krause et al., 3D Object Representations for Fine-Grained Categorization,"
    " 2013), via the Hugging Face mirror tanganke/stanford_cars at revision"
    " 9abf6cf7d6dfa7b95152a0d6e791ea9435b47a40, its train and test splits",
    "https://huggingface.co/datasets/tanganke/stanford_cars",
    "none stated: the mirror's card states no licence or terms, and the original page"
    " (ai.stanford.edu/~jkrause/cars/car_dataset.html) is gone (404, checked 2026-11-24); the"
    " images are photos from the web, their copyright with their owners; used for research,"
    " not redistributed",
)
STANFORD_REPO = "tanganke/stanford_cars"
STANFORD_REVISION = "9abf6cf7d6dfa7b95152a0d6e791ea9435b47a40"
STANFORD_FILES = {
    "train": ("data/train-00000-of-00002.parquet", "data/train-00001-of-00002.parquet"),
    "test": ("data/test-00000-of-00002.parquet", "data/test-00001-of-00002.parquet"),
}
STANFORD_COUNTS = {"train": 8144, "test": 8041}


# --- the sources -----------------------------------------------------------------------------


def _images_under(folder: Path) -> list[tuple[Path, str]]:
    """Every image below `folder`, in path order, with its parent folder's name as its label."""
    return [
        (path, path.parent.name)
        for path in sorted(folder.rglob("*"))
        if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
    ]


def kaggle_body_type(raw: Path = RAW / KAGGLE.name) -> list[tuple[Path, str]] | None:
    """The Kaggle set's images, each with its class folder's name; None (skipped) without a
    Kaggle API token. The archive is unpacked by the kaggle package into `raw`."""
    if not KAGGLE_TOKEN.is_file():
        print(
            f"kaggle: skipped - {KAGGLE_TOKEN} is absent. To add {KAGGLE_REF} ({KAGGLE.licence}),"
            " create an API token on kaggle.com (Settings > API > Create New Token), save it"
            f" there, and run this build again."
        )
        return None
    if not raw.is_dir() or not any(raw.iterdir()):
        # Imported here: the kaggle package authenticates when it is imported.
        from kaggle.api.kaggle_api_extended import KaggleApi

        raw.mkdir(parents=True, exist_ok=True)
        api = KaggleApi()
        api.authenticate()
        api.dataset_download_files(KAGGLE_REF, path=str(raw), unzip=True, quiet=False)
    return _images_under(raw)


def _get(url: str, attempts: int = 4) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "spl-ml-dataset-fetch"})
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read()
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt == attempts - 1:
                raise
            time.sleep(2**attempt)
    raise AssertionError("unreachable")


_SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._()-]*$")


def _safe(name: str) -> str:
    """A folder or file name from a source's metadata, refused if it could leave its folder."""
    if not _SAFE_NAME.match(name) or ".." in name:
        raise ValueError(f"unsafe name in the source's metadata: {name!r}")
    return name


def vtid2(raw: Path = RAW / VTID2.name) -> list[tuple[Path, str]]:
    """VTID2's images, each with its folder's name (Hatchback, Other, Pickup, Seden, SUV). The
    file list and folder names come from Mendeley's public API: the dataset's own record (the
    latest version, with its whole file list; the versioned record leaves the files out and the
    files endpoint stops at 1,000), refused unless it is VTID2_VERSION. Each file is fetched once
    and checked against the SHA-256 the API lists."""
    raw.mkdir(parents=True, exist_ok=True)
    meta_path, folders_path = raw / "dataset.json", raw / "folders.json"
    if not meta_path.is_file():
        meta_path.write_bytes(_get(VTID2_API))
    if not folders_path.is_file():
        folders_path.write_bytes(_get(f"{VTID2_API}/folders/{VTID2_VERSION}"))
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if meta["version"] != VTID2_VERSION or "files" not in meta:
        raise ValueError(
            f"{meta_path}: version {meta['version']} with {len(meta.get('files', []))} files;"
            f" expected version {VTID2_VERSION} with its file list (delete it to fetch it again)"
        )
    folders = {f["id"]: _safe(f["name"]) for f in json.loads(folders_path.read_text("utf-8"))}

    wanted = [
        (raw / folders[f["folder_id"]] / _safe(f["filename"]), f["content_details"])
        for f in meta["files"]
    ]

    def fetch(job: tuple[Path, dict]) -> None:
        path, details = job
        if path.is_file() and path.stat().st_size == details["size"]:
            return
        # Under load the server now and then answers with other bytes for a while; the same
        # request a minute later is right.
        for attempt in range(6):
            data = _get(details["download_url"])
            if hashlib.sha256(data).hexdigest() == details["sha256_hash"]:
                break
            print(f"vtid2: {path.name}: got {len(data)} bytes, not the listed file; retrying")
            time.sleep(min(60, 5 * 2**attempt))
        else:
            raise ValueError(f"{path.name}: SHA-256 mismatch from {details['download_url']}")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    missing = [job for job in wanted if not job[0].is_file()]
    if missing:
        print(f"vtid2: downloading {len(missing)} of {len(wanted)} files")
        with ThreadPoolExecutor(8) as pool:
            for done, _ in enumerate(pool.map(fetch, missing), start=1):
                if done % 500 == 0:
                    print(f"vtid2: {done}/{len(missing)}", flush=True)
    return sorted((path, path.parent.name) for path, _ in wanted)


def vtid2_label(folder: str) -> str | None:
    """The body type of a VTID2 folder, NEGATIVE for its Other folder."""
    if folder == _VTID2_NEGATIVES:
        return NEGATIVE
    return map_label(_VTID2_FOLDERS.get(folder, folder))


def _stanford_extract(raw: Path, labels_csv: Path) -> None:
    """Unpack the mirror's parquet shards into images/<split>_<index>.<ext>, with labels.csv
    (`file,split,index,label_id,label_name`). The class names come from the shards' own
    Hugging Face features metadata."""
    import pyarrow.parquet as pq

    (raw / "images").mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []
    names: list[str] | None = None
    for split, files in STANFORD_FILES.items():
        index = 0
        for file in files:
            shard = pq.ParquetFile(raw / file)
            features = json.loads(shard.schema_arrow.metadata[b"huggingface"])
            shard_names = features["info"]["features"]["label"]["names"]
            if names is None:
                names = shard_names
            elif shard_names != names:
                raise ValueError(f"{file}: its class names differ from the first shard's")
            for batch in shard.iter_batches(batch_size=256, columns=["image", "label"]):
                for record in batch.to_pylist():
                    data = record["image"]["bytes"]
                    ext = ".png" if data.startswith(b"\x89PNG") else ".jpg"
                    name = f"images/{split}_{index:05d}{ext}"
                    (raw / name).write_bytes(data)
                    label_id = record["label"]
                    rows.append(
                        {
                            "file": name,
                            "split": split,
                            "index": index,
                            "label_id": label_id,
                            "label_name": names[label_id],
                        }
                    )
                    index += 1
        if index != STANFORD_COUNTS[split]:
            raise ValueError(f"stanford_cars {split}: {index} images, not {STANFORD_COUNTS[split]}")
    with labels_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, ("file", "split", "index", "label_id", "label_name"))
        writer.writeheader()
        writer.writerows(rows)


def stanford_cars(raw: Path = RAW / STANFORD.name) -> list[tuple[Path, str]]:
    """Stanford Cars' train and test images (both labelled), each with its class name. The
    mirror's parquet shards are downloaded at STANFORD_REVISION and unpacked once."""
    labels_csv = raw / "labels.csv"
    if not labels_csv.is_file():
        from huggingface_hub import hf_hub_download

        for files in STANFORD_FILES.values():
            for file in files:
                hf_hub_download(
                    STANFORD_REPO,
                    file,
                    repo_type="dataset",
                    revision=STANFORD_REVISION,
                    local_dir=raw,
                )
        _stanford_extract(raw, labels_csv)
    with labels_csv.open(newline="", encoding="utf-8") as f:
        return [(raw / row["file"], row["label_name"]) for row in csv.DictReader(f)]


#: Each source with the function that fetches it and the one that labels its class names, in
#: the order they are pooled (the first copy of a photo is the one kept).
SOURCES: tuple[
    tuple[Source, Callable[[], list[tuple[Path, str]] | None], Callable[[str], str | None]], ...
] = (
    (KAGGLE, kaggle_body_type, map_label),
    (VTID2, vtid2, vtid2_label),
    (STANFORD, stanford_cars, map_label),
)


# --- near-duplicates -------------------------------------------------------------------------


def perceptual_hash(path: Path) -> int:
    """The image's 64-bit pHash. A large JPEG is decoded at reduced size first (the hash looks
    at a 32x32 thumbnail anyway)."""
    with Image.open(path) as image:
        image.draft("RGB", (256, 256))
        return int(str(imagehash.phash(image)), 16)


def near_duplicate_of(hashes: Sequence[int], max_distance: int = MAX_DISTANCE) -> list[int | None]:
    """For each 64-bit hash in order, the index of the first earlier kept hash at most
    `max_distance` bits away (it is then a near-duplicate, not kept), or None (kept).

    Kept hashes are indexed by `max_distance + 1` bands of their bits: two hashes that differ in
    at most `max_distance` bits agree on at least one band, so only the hashes sharing a band
    are compared."""
    bands = max_distance + 1
    edges = [round(i * 64 / bands) for i in range(bands + 1)]
    masks = [((1 << (hi - lo)) - 1) << lo for lo, hi in zip(edges, edges[1:], strict=False)]
    index: dict[tuple[int, int], list[int]] = defaultdict(list)
    out: list[int | None] = []
    for i, h in enumerate(hashes):
        candidates = {j for band, mask in enumerate(masks) for j in index.get((band, h & mask), ())}
        match = min(
            (j for j in candidates if (h ^ hashes[j]).bit_count() <= max_distance), default=None
        )
        out.append(match)
        if match is None:
            for band, mask in enumerate(masks):
                index[(band, h & mask)].append(i)
    return out


def dedupe_near_duplicates(
    items: list[tuple[Path, str]], max_distance: int = MAX_DISTANCE
) -> list[tuple[Path, str]]:
    """The items without near-duplicates: an image whose perceptual hash is within
    `max_distance` bits of an earlier kept image's is dropped, so the first of each group stays."""
    matches = near_duplicate_of([perceptual_hash(path) for path, _ in items], max_distance)
    return [item for item, match in zip(items, matches, strict=True) if match is None]


# --- the split -------------------------------------------------------------------------------


def _rank(seed: int, key: str) -> str:
    return hashlib.sha256(f"{seed}:{key}".encode()).hexdigest()


def split_stratified(rows: list[dict], seed: int = 0) -> dict[str, list[dict]]:
    """Train, val and test: 70/15/15 of each (label, source) stratum, so each body type, and each
    source within it, is split in the same proportions. Within a stratum the rows are ordered
    by a seeded hash of their `name`, not shuffled, so the result depends only on the rows and
    the seed, not on their order."""
    strata: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for row in rows:
        strata[(row["label"], row["source"])].append(row)
    splits: dict[str, list[dict]] = {name: [] for name, _ in SPLITS}
    for key in sorted(strata):
        group = sorted(strata[key], key=lambda r: _rank(seed, r["name"]))
        n_train = round(SPLITS[0][1] * len(group))
        n_val = round(SPLITS[1][1] * len(group))
        for i, row in enumerate(group):
            name = "train" if i < n_train else "val" if i < n_train + n_val else "test"
            splits[name].append(row)
    return splits


# --- the build -------------------------------------------------------------------------------


def _name(source: Source, path: Path, raw: Path) -> str:
    """The image's file stem in the dataset: the source, then its path in the source's folder."""
    stem = "_".join(path.relative_to(raw).with_suffix("").parts)
    return f"{source.name}_{re.sub(r'[^A-Za-z0-9_-]+', '-', stem)}"


def collect() -> tuple[list[dict], list[dict]]:
    """Every source's images as rows (name, label, source, source_label, image), negatives
    included and unmapped classes left out, and one summary per source with its counts."""
    rows: list[dict] = []
    summaries: list[dict] = []
    for source, fetch, labeller in SOURCES:
        print(f"{source.name}: {source.url} (licence: {source.licence})", flush=True)
        items = fetch()
        summary = {
            "source": source.name,
            "title": source.title,
            "url": source.url,
            "licence": source.licence,
            "used": items is not None,
        }
        summaries.append(summary)
        if items is None:
            continue
        raw = RAW / source.name
        by_class: Counter = Counter()
        mapped: Counter = Counter()
        unmapped: Counter = Counter()
        for path, source_label in items:
            by_class[source_label] += 1
            label = labeller(source_label)
            if label is None:
                unmapped[source_label] += 1
                continue
            mapped[label] += 1
            rows.append(
                {
                    "name": _name(source, path, raw),
                    "label": label,
                    "source": source.name,
                    "source_label": source_label,
                    "image": path,
                    "source_ref": path.relative_to(RAW).as_posix(),
                }
            )
        summary.update(
            images=len(items),
            classes=len(by_class),
            mapped={label: mapped[label] for label in (*CLASSES, NEGATIVE) if mapped[label]},
            unmapped_images=sum(unmapped.values()),
            unmapped_classes=len(unmapped),
        )
    names = Counter(row["name"] for row in rows)
    clashes = [name for name, n in names.items() if n > 1]
    if clashes:
        raise ValueError(f"two images share a dataset name: {clashes[:5]}")
    return rows, summaries


def hash_and_dedupe(rows: list[dict]) -> tuple[list[dict], dict]:
    """The rows that are readable and not near-duplicates, each with its `phash`, and what was
    dropped: unreadable images, and near-duplicates by source, by the source of the image kept
    in their place, and whether that image has another label."""

    def safe_hash(row: dict) -> int | None:
        try:
            return perceptual_hash(row["image"])
        except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
            return None

    with ThreadPoolExecutor(8) as pool:
        hashes = list(pool.map(safe_hash, rows))
    unreadable = Counter(row["source"] for row, h in zip(rows, hashes, strict=True) if h is None)
    readable = [(row, h) for row, h in zip(rows, hashes, strict=True) if h is not None]
    matches = near_duplicate_of([h for _, h in readable])

    kept: list[dict] = []
    removed: Counter = Counter()
    pairs: Counter = Counter()
    other_label: Counter = Counter()
    examples: list[dict] = []
    for (row, h), match in zip(readable, matches, strict=True):
        if match is None:
            kept.append({**row, "phash": f"{h:016x}"})
            continue
        first = readable[match][0]
        removed[row["source"]] += 1
        pairs[f"{row['source']} -> {first['source']}"] += 1
        if row["label"] != first["label"]:
            other_label[f"{row['label']} (kept: {first['label']})"] += 1
        notable = row["source"] != first["source"] or row["label"] != first["label"]
        if notable and len(examples) < 20:
            examples.append({"dropped": row["source_ref"], "kept": first["source_ref"]})
    cross = sum(n for pair, n in pairs.items() if pair.split(" -> ")[0] != pair.split(" -> ")[1])
    dedupe = {
        "method": f"64-bit pHash (imagehash), Hamming distance <= {MAX_DISTANCE} to an image kept"
        " earlier, sources pooled in the order kaggle, vtid2, stanford_cars, negatives included",
        "max_distance": MAX_DISTANCE,
        "unreadable": dict(unreadable),
        "removed": sum(removed.values()),
        "removed_by_source": dict(removed),
        "removed_by_pair": dict(sorted(pairs.items())),
        "cross_source": cross,
        "label_disagreements": dict(other_label),
        "examples": examples,
    }
    return kept, dedupe


def _clear(out: Path) -> None:
    """Remove what an earlier build wrote, nothing else (features/ stays)."""
    for sub in (*(name for name, _ in SPLITS), "negatives"):
        if (out / sub).is_dir():
            shutil.rmtree(out / sub)
    for name in ("manifest.csv", "build.json"):
        (out / name).unlink(missing_ok=True)


def _place(row: dict, dest: Path) -> None:
    """Copy a JPEG as it is; anything else is converted to one."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    with row["image"].open("rb") as f:
        is_jpeg = f.read(3) == b"\xff\xd8\xff"
    if is_jpeg:
        shutil.copyfile(row["image"], dest)
    else:
        with Image.open(row["image"]) as image:
            image.convert("RGB").save(dest, quality=95)


def write(out: Path, splits: dict[str, list[dict]], negatives: list[dict]) -> None:
    _clear(out)
    out.mkdir(parents=True, exist_ok=True)
    placed = [(split, row) for split, rows in splits.items() for row in rows]
    placed += [("negatives", row) for row in negatives]
    with open(out / "manifest.csv", "w", newline="", encoding="utf-8") as f:
        manifest = csv.DictWriter(f, MANIFEST_COLUMNS, extrasaction="ignore")
        manifest.writeheader()
        for split, row in placed:
            if split == "negatives":
                path = f"negatives/{row['name']}.jpg"
            else:
                path = f"{split}/{row['label']}/{row['name']}.jpg"
            _place(row, out / path)
            manifest.writerow({**row, "path": path, "split": split})


def counts(splits: dict[str, list[dict]], negatives: list[dict]) -> dict:
    sources = sorted({row["source"] for rows in splits.values() for row in rows})
    return {
        "splits": {
            split: {label: sum(1 for r in rows if r["label"] == label) for label in CLASSES}
            for split, rows in splits.items()
        },
        "by_source": {
            split: {
                source: {
                    label: sum(1 for r in rows if (r["label"], r["source"]) == (label, source))
                    for label in CLASSES
                }
                for source in sources
            }
            for split, rows in splits.items()
        },
        "negatives": dict(Counter(row["source"] for row in negatives)),
    }


def report(summaries: list[dict], dedupe: dict, table: dict) -> list[str]:
    """Print the counts; return the reasons to stop (too little test data), if any."""
    for s in summaries:
        if not s["used"]:
            print(f"{s['source']}: skipped")
            continue
        mapped = ", ".join(f"{label} {n}" for label, n in s["mapped"].items())
        print(
            f"{s['source']}: {s['images']} images in {s['classes']} classes; kept {mapped};"
            f" dropped {s['unmapped_images']} images of {s['unmapped_classes']} unmapped classes"
        )
    print(f"unreadable: {dedupe['unreadable'] or 'none'}")
    print(
        f"near-duplicates removed: {dedupe['removed']} ({dedupe['cross_source']} across sources);"
        f" by pair (dropped -> kept): {dedupe['removed_by_pair'] or 'none'};"
        f" with another label: {dedupe['label_disagreements'] or 'none'}"
    )
    header = f"{'split':6} {'source':14} " + " ".join(f"{c:>13}" for c in CLASSES) + f" {'all':>6}"
    print(header)
    for split, by_source in table["by_source"].items():
        for source, per_label in by_source.items():
            cells = " ".join(f"{per_label[c]:13}" for c in CLASSES)
            print(f"{split:6} {source:14} {cells} {sum(per_label.values()):6}")
        per_label = table["splits"][split]
        cells = " ".join(f"{per_label[c]:13}" for c in CLASSES)
        print(f"{split:6} {'all':14} {cells} {sum(per_label.values()):6}")
    print(f"negatives: {table['negatives']}")

    test = table["splits"]["test"]
    stops = []
    if sum(test.values()) < 100:
        stops.append(f"{sum(test.values())} test images, fewer than 100")
    stops += [f"{label}: {n} test images, fewer than 15" for label, n in test.items() if n < 15]
    for stop in stops:
        print(f"STOP: {stop}")
    return stops


def main() -> None:
    use_d_drive_caches()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    rows, summaries = collect()
    print(f"hashing {len(rows)} images", flush=True)
    rows, dedupe = hash_and_dedupe(rows)
    labelled = [row for row in rows if row["label"] != NEGATIVE]
    negatives = [row for row in rows if row["label"] == NEGATIVE]
    splits = split_stratified(labelled, args.seed)
    print(f"writing {args.out}", flush=True)
    write(args.out, splits, negatives)
    table = counts(splits, negatives)
    stops = report(summaries, dedupe, table)
    build = {
        "seed": args.seed,
        "splits_rule": "70/15/15 of each (label, source) stratum, ordered by sha256(seed:name)",
        "classes": list(CLASSES),
        "sources": summaries,
        "dedupe": dedupe,
        **table,
        "stops": stops,
    }
    (args.out / "build.json").write_text(json.dumps(build, indent=2) + "\n", encoding="utf-8")
    try:
        shown = args.out.resolve().relative_to(REPO).as_posix()
    except ValueError:
        shown = str(args.out)
    print(f"written: {shown}")
    if stops:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
