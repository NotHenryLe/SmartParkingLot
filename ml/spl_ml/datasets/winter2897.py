"""The winter2897 recognition set: plate crops with a YOLO box per character.

The archive (`yolo_plate_ocr_dataset.zip`, 124 MB) is one flat folder of 3,188 `.jpg`/`.txt`
pairs and carries no class list. Its 36 class ids are `0`-`9` then `A`-`Z`: the order of the
project's `networks/az_ocr/labels.txt` (after its BACKGROUND entry, which YOLO has no id for), and
of the archive's own class chart `0.jpg`, a font table labelled one box per class.

Besides the Vietnamese plates (`*CarLongPlate*`, 1-line car plates; `*xemay*`, 2-line motorbike
plates, upscaled), it holds Croatian (`*PlateBaza*`) and other European (`iwt*`) plates. None of
those spells a valid Vietnamese plate, so `ocr_common.ground_truth` drops them.

The archive is data: it is unpacked and read, nothing in it is run.
"""

import zipfile
from collections.abc import Iterator
from pathlib import Path

from spl_ml.downloads import download_pinned
from spl_ml.paths import DATA

SOURCE = "winter2897"
SOURCE_URL = (
    "https://github.com/winter2897/Real-time-Auto-License-Plate-Recognition-with-Jetson-Nano"
    "/blob/main/doc/dataset.md"
)
LICENCE = "none stated; used for research, not redistributed"
#: The class names come from here (BACKGROUND first, then the 36 YOLO classes in id order).
NAMES_URL = (
    "https://github.com/winter2897/Real-time-Auto-License-Plate-Recognition-with-Jetson-Nano"
    "/blob/main/networks/az_ocr/labels.txt"
)
#: The recognition set in YOLO format, a Google Drive file.
DRIVE_ID = "1Mdtfn39Jt53u9Y81jhoM-7pdQT7B_dF6"
ARCHIVE = "yolo_plate_ocr_dataset.zip"
#: The archive the OCR set was built from (downloaded 2026-11-24, 124,409,107 bytes).
ARCHIVE_SHA256 = "2a5d9a48816a677f712da1b1a7b233b3713936de0afd22eff90aa33891d9836e"
#: The source's class names, in source class-id order.
NAMES = tuple("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ")
#: Images whose labels spell a valid plate that is not the one in the picture, found by eye in
#: plan 4b task 5: on the test contact sheets, in the test split's near-duplicate groups (two
#: strings one edit apart, here always one plate labelled two ways; the frame that shows the
#: plate clearly decides), and in the task review. Most sit in test; a few belong to plates in
#: train (the task 5 report lists which). Train and val were not reviewed as a whole.
ERRATA = {
    "5CarLongPlate766": "51G-251.81 labelled 51G2181: the second 5 has no box",
    "5CarLongPlate879": "51F-155.85 labelled 51F1555: the 8 has no box",
    "3CarLongPlate874": "51F-155.85 labelled 51F1555: the 8 has no box",
    "5xemay140": "59-K1 406.50 labelled 99K140650: the 5 is labelled 9",
    "5CarLongPlate491": "51F-042.75 labelled 51F04225: the 7 is labelled 2",
    "2xemay2412": "76-G1 116.49 labelled 16G111649: the 7 is labelled 1",
    "1xemay1943": "53-V9 7976 labelled 53Y97976: the V is labelled Y",
    "4xemay2067": "59-N1 000.18 labelled 56N100018: the 9 is labelled 6",
    "4xemay2269": "59-K1 642.27 labelled 59K154227: the 6 is labelled 5",
    "12xemay408": "59-M1 760.54 labelled 59M116054: the 7 is labelled 1",
    "1xemay2172": "59-Y1 648.31 labelled 59T164831: the Y is labelled T",
    "4xemay2111": "59-M1 217.04 labelled 59H121704: the M is labelled H",
    "6xemay377": "59-M1 217.04 labelled 59H121704: the M is labelled H",
    "6xemay432": "59-M1 217.04 labelled 59H121704: the M is labelled H",
    "5xemay186": "60-F1 404.94 labelled 60F110494: the first 4 is labelled 1",
    "6xemay364": "62-M1 361.69 labelled 62H136169: the M is labelled H",
    "9xemay285": "63-B1 387.86 labelled 63B138776: the second 8 is labelled 7",
    "5xemay580": "63-H3 1295 labelled 63HH1295: the 3 is labelled H",
    "2xemay1932": "95-DB 011.79 labelled 95D801179: the B is labelled 8",
    "9xemay298": "59-X2 039.54 labelled 59X20354: the 9 under the glare has no box",
    "6xemay286": "59-C2 ?59.20 labelled 59C25920: the half-hidden first digit has no box",
    "3xemay2296": "59-H1 057.1? labelled 59H10571: the worn last digit has no box",
    "3xemay128": "48-F? 1856 labelled 48F1856: the damaged series digit has no box",
}

RAW = DATA / "raw" / SOURCE


def _from_drive(part: Path) -> None:
    import gdown

    gdown.download(id=DRIVE_ID, output=str(part), quiet=False)


def fetch(raw: Path = RAW) -> Path:
    """Download the archive with gdown and unpack it, each only once; the folder of pairs. The
    archive is refused, and nothing unpacked, unless its SHA-256 is ARCHIVE_SHA256."""
    folder = raw / ARCHIVE.removesuffix(".zip")
    if folder.is_dir():
        return folder
    raw.mkdir(parents=True, exist_ok=True)
    archive = download_pinned(raw / ARCHIVE, ARCHIVE_SHA256, _from_drive)
    with zipfile.ZipFile(archive) as z:
        for member in z.namelist():
            # zipfile already strips absolute and ".." parts; refuse such an archive anyway.
            if member.startswith(("/", "\\")) or ".." in Path(member).parts:
                raise ValueError(f"{archive}: unsafe member {member!r}")
        z.extractall(raw)
    return folder


def samples(folder: Path) -> Iterator[tuple[Path, Path]]:
    """Each label file with the image it labels, in name order."""
    for label in sorted(folder.glob("*.txt")):
        yield label.with_suffix(".jpg"), label
