"""Export the labelled recognitions as training data - plan 4c, Task 10.

    docker compose -p smartparkinglot -f D:/SmartParkingLot/platform/docker-compose.yml \\
        exec backend python -m scripts.export_recognitions --out /tmp/recognitions [--model-set X]
    docker compose -p smartparkinglot -f D:/SmartParkingLot/platform/docker-compose.yml \\
        cp backend:/tmp/recognitions D:/SmartParkingLot/ml/data/collected

(Use the absolute path of the compose file the live stack was started from, and never a bare
`docker compose` from a worktree.) The images are private: the export stays on this machine,
under ml/data/collected/, which git ignores.

A crop is of the vehicle and plate the photo is about: an upload's main ones, or the ones a gate
camera's photo was judged on. The ``source`` column says which of the two a photo is, ``upload``
or ``camera``.

Only rows that were labelled, were not marked unusable and still have their image are
exported. The folders are:

  body_type/<type>/<id>-v0.jpg   the vehicle's crop, for cars with a labelled type
  body_type/manifest.csv         path,label,split,source,recognition_id
  colour/<id>-v0.jpg             the vehicle's crop, for a labelled colour
  colour/manifest.csv            path,color,vehicle_class,view,recognition_id
  ocr/images/<id>.jpg            the plate's crop, at the box the analysis used
  ocr/labels/<id>.txt            YOLO lines from the stored character boxes, only when the
                                 stored read equals the label (needs_boxes = false)
  ocr/manifest.csv              path,plate,line_type,source,split,needs_boxes
  export.json                    the counts per folder and per needs_boxes, and the model sets

A plate whose stored read differs from the label has no label file: its characters need
boxes drawn by hand (needs_boxes = true).
"""

import argparse
import csv
import json
import sys
from pathlib import Path

from PIL import Image
from sp_schemas import VehicleClass
from sp_schemas.plate import CHAR_CLASSES
from sp_schemas.recognition import AnalyzeResult, Box, CharBoxOut
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Recognition
from app.services import recognition_images
from app.services.recognition_store import subjects_of

SPLIT = "collected"


def yolo_lines(chars: list[CharBoxOut], crop_w: int, crop_h: int) -> list[str]:
    """``<class> <cx> <cy> <w> <h>`` per character, normalised to the plate crop. A
    character outside ``CHAR_CLASSES`` has no class and is left out."""
    lines = []
    for item in chars:
        if item.char not in CHAR_CLASSES:
            continue
        x1, y1, x2, y2 = item.box
        cx, cy = (x1 + x2) / 2 / crop_w, (y1 + y2) / 2 / crop_h
        lines.append(
            f"{CHAR_CLASSES.index(item.char)} {cx:.6f} {cy:.6f} "
            f"{(x2 - x1) / crop_w:.6f} {(y2 - y1) / crop_h:.6f}"
        )
    return lines


def crop(image: Image.Image, box: Box) -> Image.Image:
    """The box cut out of the image, rounded the way ``spl_recognizer.pipeline`` rounds
    (floor the top-left, round the bottom-right) and clipped to the image, so the crop is
    the one the stored character boxes refer to."""
    left = max(0, int(box[0]))
    top = max(0, int(box[1]))
    right = min(image.width, int(round(box[2])))
    bottom = min(image.height, int(round(box[3])))
    return image.crop((left, top, right, bottom))


def _write_jpeg(image: Image.Image, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    image.convert("RGB").save(path, "JPEG", quality=95)


def _write_csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def export(
    session: Session, media_dir: Path, out: Path, model_set: str | None = None
) -> dict:
    """Write the three sets under ``out`` and return the counts (also written as
    ``export.json``)."""
    query = (
        select(Recognition)
        .where(Recognition.labelled_at.is_not(None), Recognition.label_unusable.is_(False))
        .order_by(Recognition.id)
    )
    if model_set:
        query = query.where(Recognition.model_set == model_set)

    body_rows: list[list[str]] = []
    colour_rows: list[list[str]] = []
    ocr_rows: list[list[str]] = []
    needs_boxes = {"false": 0, "true": 0}
    model_sets: set[str] = set()

    for row in session.execute(query).scalars():
        try:
            source_path = recognition_images.path_of(row.image_ref, media_dir)
        except ValueError:
            continue
        if not source_path.is_file():
            continue
        analysis = AnalyzeResult.model_validate(row.analysis)
        vehicle, plate = subjects_of(row, analysis)
        exported = False
        with Image.open(source_path) as opened:
            image = opened.convert("RGB")

        if vehicle is not None:
            vehicle_crop = crop(image, vehicle.box)
            if row.label_class == VehicleClass.CAR and row.label_type is not None:
                path = f"body_type/{row.label_type.value}/{row.id}-v0.jpg"
                _write_jpeg(vehicle_crop, out / path)
                body_rows.append(
                    [path, row.label_type.value, SPLIT, row.origin.value, str(row.id)]
                )
                exported = True
            if row.label_color is not None:
                path = f"colour/{row.id}-v0.jpg"
                _write_jpeg(vehicle_crop, out / path)
                colour_rows.append(
                    [
                        path,
                        row.label_color.value,
                        (row.label_class or vehicle.vehicle_class).value,
                        vehicle.view.value,
                        str(row.id),
                    ]
                )
                exported = True

        if plate is not None and row.label_plate:
            plate_crop = crop(image, plate.box)
            _write_jpeg(plate_crop, out / f"ocr/images/{row.id}.jpg")
            matches = plate.norm == row.label_plate and bool(plate.chars)
            if matches:
                lines = yolo_lines(plate.chars, plate_crop.width, plate_crop.height)
                labels = out / f"ocr/labels/{row.id}.txt"
                labels.parent.mkdir(parents=True, exist_ok=True)
                labels.write_text("\n".join(lines) + "\n", encoding="utf-8")
            needs_boxes["false" if matches else "true"] += 1
            line_type = row.label_line_type.value if row.label_line_type else ""
            ocr_rows.append(
                [
                    f"images/{row.id}.jpg",
                    row.label_plate,
                    line_type,
                    row.origin.value,
                    SPLIT,
                    "false" if matches else "true",
                ]
            )
            exported = True

        if exported:
            model_sets.add(row.model_set)

    _write_csv(
        out / "body_type/manifest.csv",
        ["path", "label", "split", "source", "recognition_id"],
        body_rows,
    )
    _write_csv(
        out / "colour/manifest.csv",
        ["path", "color", "vehicle_class", "view", "recognition_id"],
        colour_rows,
    )
    _write_csv(
        out / "ocr/manifest.csv",
        ["path", "plate", "line_type", "source", "split", "needs_boxes"],
        ocr_rows,
    )
    counts = {
        "body_type": len(body_rows),
        "colour": len(colour_rows),
        "ocr": len(ocr_rows),
        "needs_boxes": needs_boxes,
        "model_sets": sorted(model_sets),
    }
    (out / "export.json").write_text(json.dumps(counts, indent=2) + "\n", encoding="utf-8")
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=Path, required=True, help="Folder to write into")
    parser.add_argument("--model-set", help="Export only the rows analysed by this model set")
    args = parser.parse_args(argv)

    engine = create_engine(settings.sync_database_url)
    with Session(engine) as session:
        counts = export(session, Path(settings.media_dir), args.out, args.model_set)
    print(json.dumps(counts))
    return 0


if __name__ == "__main__":
    sys.exit(main())
