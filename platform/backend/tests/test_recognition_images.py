"""Preparing, storing and refusing uploaded images - plan 4c, Task 7. No database."""

import base64
import io
import struct
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from PIL import Image

from app.main import MediaFiles
from app.services import recognition_images as images
from app.services.recognition_store import embedding_at, main_fields, split_embeddings

from .recognition_fixtures import analysis, plate_analysis, vehicle_analysis


def jpeg_with_exif(size=(40, 20)) -> bytes:
    image = Image.new("RGB", size, (200, 30, 30))
    exif = Image.Exif()
    exif[0x0112] = 6  # Orientation: rotate 90 degrees clockwise to display
    exif[0x8825] = {1: "N", 2: (10.0, 46.0, 0.0)}  # a GPS block
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", exif=exif)
    return buffer.getvalue()


def test_prepare_strips_exif_and_applies_orientation():
    source = jpeg_with_exif()
    assert len(Image.open(io.BytesIO(source)).getexif()) > 0
    prepared = images.prepare(source)
    assert (prepared.width, prepared.height) == (20, 40)
    out = Image.open(io.BytesIO(prepared.jpeg))
    assert out.size == (20, 40)
    assert out.format == "JPEG"
    assert len(out.getexif()) == 0


def test_prepare_refuses_gif():
    buffer = io.BytesIO()
    Image.new("RGB", (4, 4)).save(buffer, "GIF")
    with pytest.raises(images.UploadRejected) as caught:
        images.prepare(buffer.getvalue())
    assert caught.value.status == 415
    assert caught.value.detail == "Only JPEG, PNG and WebP images are accepted"


def test_prepare_refuses_empty_and_garbage():
    with pytest.raises(images.UploadRejected) as empty:
        images.prepare(b"")
    assert (empty.value.status, empty.value.detail) == (422, "The file is empty")
    with pytest.raises(images.UploadRejected) as garbage:
        images.prepare(b"not an image")
    assert garbage.value.status == 415


def test_prepare_refuses_more_than_15_mb():
    with pytest.raises(images.UploadRejected) as caught:
        images.prepare(b"\0" * (images.MAX_UPLOAD_BYTES + 1))
    assert (caught.value.status, caught.value.detail) == (413, "Image is larger than 15 MB")


def test_prepare_rejects_more_than_50_megapixels():
    buffer = io.BytesIO()
    Image.new("RGB", (8000, 7000), (255, 255, 255)).save(buffer, "PNG")
    with pytest.raises(images.UploadRejected) as caught:
        images.prepare(buffer.getvalue())
    assert (caught.value.status, caught.value.detail) == (
        413,
        "Image is larger than 50 megapixels",
    )


def test_store_and_path_of(tmp_path: Path):
    ref = images.store(b"jpeg-bytes", tmp_path, datetime(2026, 11, 26, tzinfo=UTC))
    assert ref.startswith("recognitions/2026/11/")
    assert ref.endswith(".jpg")
    assert images.path_of(ref, tmp_path).read_bytes() == b"jpeg-bytes"
    with pytest.raises(ValueError):
        images.path_of("../x.jpg", tmp_path)
    with pytest.raises(ValueError):
        images.path_of("other/x.jpg", tmp_path)
    with pytest.raises(ValueError):
        images.path_of("recognitions/../../x.jpg", tmp_path)


def test_split_embeddings_round_trip():
    first = [float(i) for i in range(768)]
    second = [float(-i) for i in range(768)]

    def b64(vector: list[float]) -> str:
        return base64.b64encode(struct.pack("<768f", *vector)).decode()

    result = analysis(
        vehicles=[
            vehicle_analysis(embedding_b64=b64(first)),
            vehicle_analysis(embedding_b64=None),
            vehicle_analysis(embedding_b64=b64(second)),
        ]
    )
    stripped, blob = split_embeddings(result)
    assert all(v.embedding_b64 is None for v in stripped.vehicles)
    assert result.vehicles[0].embedding_b64 is not None  # the source is untouched
    assert blob is not None and len(blob) == 2 * 3072
    assert embedding_at(blob, 0) == first
    assert embedding_at(blob, 1) == second
    assert embedding_at(blob, 2) is None
    assert embedding_at(None, 0) is None


def test_split_embeddings_with_none():
    stripped, blob = split_embeddings(analysis())
    assert blob is None
    assert len(stripped.vehicles) == 1


async def test_media_files_refuse_recognitions(tmp_path: Path):
    (tmp_path / "recognitions" / "2026" / "11").mkdir(parents=True)
    (tmp_path / "recognitions" / "2026" / "11" / "x.jpg").write_bytes(b"secret")
    (tmp_path / "other.txt").write_text("fine")
    app = FastAPI()
    app.mount("/media", MediaFiles(directory=str(tmp_path)), name="media")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        assert (await client.get("/media/recognitions/2026/11/x.jpg")).status_code == 404
        assert (await client.get("/media/other/../recognitions/2026/11/x.jpg")).status_code == 404
        assert (await client.get("/media/other.txt")).status_code == 200


def test_main_fields_follow_the_first_vehicle():
    first = vehicle_analysis(
        area_frac=0.1, color="red", plates=[plate_analysis(norm="51K12345", det_conf=0.5)]
    )
    larger = vehicle_analysis(
        area_frac=0.6, color="blue", plates=[plate_analysis(norm="29A12345", det_conf=0.9)]
    )
    fields = main_fields(analysis(vehicles=[first, larger]))
    assert fields["plate_norm"] == "51K12345"
    assert fields["color"].value == "red"
