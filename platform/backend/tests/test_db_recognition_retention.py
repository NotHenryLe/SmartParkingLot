"""The retention sweep and the training export against PostgreSQL - plan 4c, Task 10."""

import csv
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from PIL import Image
from sp_schemas import ColorName, PlateLineType, VehicleClass, VehicleType
from sp_schemas.plate import CHAR_CLASSES
from sp_schemas.recognition import CharBoxOut
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import WorkerSessionLocal
from app.models import Recognition
from app.services import recognition_retention, recognition_store
from scripts.export_recognitions import export

from .recognition_fixtures import analysis, plate_analysis, vehicle_analysis

pytestmark = pytest.mark.db


def write_image(ref: str) -> None:
    path = Path(settings.media_dir) / ref
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (400, 300), (90, 90, 90)).save(path, "JPEG")


def chars_of(text: str) -> list[CharBoxOut]:
    return [
        CharBoxOut(char=c, conf=0.9, box=(5.0 + 10 * i, 5.0, 13.0 + 10 * i, 35.0))
        for i, c in enumerate(text)
    ]


def make_row(ref: str, read: str, **fields) -> Recognition:
    plate = plate_analysis(
        box=(20.0, 20.0, 120.0, 70.0), norm=read, raw=read, chars=chars_of(read)
    )
    result = analysis(vehicles=[vehicle_analysis(box=(0.0, 0.0, 300.0, 250.0), plates=[plate])])
    return Recognition(
        image_ref=ref,
        model_set="abc123abc123",
        analysis=result.model_dump(mode="json"),
        **recognition_store.main_fields(result),
        **fields,
    )


def labelled(**extra) -> dict:
    return dict(
        labelled_at=datetime.now(UTC),
        label_plate="51K12345",
        label_line_type=PlateLineType.SINGLE,
        label_class=VehicleClass.CAR,
        label_type=VehicleType.SEDAN,
        label_color=ColorName.WHITE,
        **extra,
    )


async def test_db_sweep_removes_only_old_unlabelled(fresh_db):
    now = datetime.now(UTC)
    old = now - timedelta(days=settings.media_retention_days + 1)
    recent = now - timedelta(days=1)
    rows = {
        "old_unlabelled": make_row("recognitions/2026/01/a.jpg", "51K12345", created_at=old),
        "old_labelled": make_row(
            "recognitions/2026/01/b.jpg", "51K12345", created_at=old, **labelled()
        ),
        "recent_unlabelled": make_row("recognitions/2026/01/c.jpg", "51K12345", created_at=recent),
        "old_unusable": make_row(
            "recognitions/2026/01/e.jpg",
            "51K12345",
            created_at=old,
            **labelled(label_unusable=True),
        ),
        "missing_file": make_row("recognitions/2026/01/d.jpg", "51K12345", created_at=old),
    }
    for name, row in rows.items():
        if name != "missing_file":
            write_image(row.image_ref)
    async with WorkerSessionLocal() as db:
        db.add_all(rows.values())
        await db.commit()

    async with WorkerSessionLocal() as db:
        removed = await recognition_retention.sweep_unlabelled(db, now)
    assert removed == 3

    async with WorkerSessionLocal() as db:
        left = (await db.execute(select(Recognition.image_ref))).scalars().all()
    assert sorted(left) == ["recognitions/2026/01/b.jpg", "recognitions/2026/01/c.jpg"]
    media = Path(settings.media_dir)
    assert not (media / "recognitions/2026/01/a.jpg").exists()
    assert not (media / "recognitions/2026/01/e.jpg").exists()
    assert (media / "recognitions/2026/01/b.jpg").exists()
    assert (media / "recognitions/2026/01/c.jpg").exists()


async def test_db_export_writes_the_three_sets(fresh_db, tmp_path):
    good = make_row("recognitions/2026/02/good.jpg", "51K12345", **labelled())
    misread = make_row("recognitions/2026/02/misread.jpg", "51K12346", **labelled())
    unusable = make_row(
        "recognitions/2026/02/bad.jpg", "51K12345", **labelled(label_unusable=True)
    )
    unlabelled = make_row("recognitions/2026/02/open.jpg", "51K12345")
    no_file = make_row("recognitions/2026/02/gone.jpg", "51K12345", **labelled())
    for row in (good, misread, unusable, unlabelled):
        write_image(row.image_ref)
    async with WorkerSessionLocal() as db:
        db.add_all([good, misread, unusable, unlabelled, no_file])
        await db.commit()
        gid, mid = good.id, misread.id

    out = tmp_path / "export"
    with Session(create_engine(settings.sync_database_url)) as session:
        counts = export(session, Path(settings.media_dir), out)

    assert (out / f"body_type/sedan/{gid}-v0.jpg").exists()
    assert (out / f"body_type/sedan/{mid}-v0.jpg").exists()
    assert (out / f"colour/{gid}-v0.jpg").exists()
    assert (out / f"ocr/images/{gid}.jpg").exists()
    assert Image.open(out / f"ocr/images/{gid}.jpg").size == (100, 50)

    # The matching read gets a label file from the stored boxes; the misread does not.
    lines = (out / f"ocr/labels/{gid}.txt").read_text().splitlines()
    assert len(lines) == 8
    assert lines[0] == f"{CHAR_CLASSES.index('5')} 0.090000 0.400000 0.080000 0.600000"
    assert not (out / f"ocr/labels/{mid}.txt").exists()

    def read_csv(name: str) -> list[dict]:
        with open(out / name, newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))

    ocr = {r["path"]: r for r in read_csv("ocr/manifest.csv")}
    assert ocr[f"images/{gid}.jpg"]["needs_boxes"] == "false"
    assert ocr[f"images/{mid}.jpg"]["needs_boxes"] == "true"
    assert ocr[f"images/{gid}.jpg"]["plate"] == "51K12345"
    assert ocr[f"images/{gid}.jpg"]["line_type"] == "single"
    assert ocr[f"images/{gid}.jpg"]["source"] == "upload"
    assert ocr[f"images/{gid}.jpg"]["split"] == "collected"

    body = read_csv("body_type/manifest.csv")
    assert len(body) == 2
    assert body[0]["label"] == "sedan"
    assert body[0]["split"] == "collected"
    assert body[0]["source"] == "upload"
    assert {r["recognition_id"] for r in body} == {str(gid), str(mid)}

    colour = read_csv("colour/manifest.csv")
    assert colour[0]["color"] == "white"
    assert colour[0]["vehicle_class"] == "car"
    assert colour[0]["view"] == "front"

    summary = json.loads((out / "export.json").read_text())
    assert summary == counts
    assert summary["body_type"] == 2
    assert summary["colour"] == 2
    assert summary["ocr"] == 2
    assert summary["needs_boxes"] == {"false": 1, "true": 1}
    assert summary["model_sets"] == ["abc123abc123"]


async def test_db_export_filters_by_model_set(fresh_db, tmp_path):
    row = make_row("recognitions/2026/02/one.jpg", "51K12345", **labelled())
    write_image(row.image_ref)
    async with WorkerSessionLocal() as db:
        db.add(row)
        await db.commit()
    with Session(create_engine(settings.sync_database_url)) as session:
        counts = export(session, Path(settings.media_dir), tmp_path / "x", model_set="other")
    assert counts["ocr"] == 0
