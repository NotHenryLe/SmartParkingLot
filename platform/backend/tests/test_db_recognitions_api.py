"""The recognition upload, history, result and image endpoints against PostgreSQL
- plan 4c, Task 7. The recognizer itself is stubbed: only the HTTP call is replaced."""

import base64
import io
import shutil
import struct
from datetime import UTC, datetime
from pathlib import Path

import pytest
from PIL import Image
from sp_schemas import UserRole, VehicleClass
from sp_schemas.recognition import AnalyzeResult
from sqlalchemy import func, select

from app.config import settings
from app.db import WorkerSessionLocal
from app.models import Recognition
from app.services import recognizer_client

from .db_helpers import IN, accepted, api, auth_headers, configure, png_bytes
from .recognition_fixtures import analysis, empty_analysis, plate_analysis, vehicle_analysis
from .test_recognition_images import jpeg_with_exif

pytestmark = pytest.mark.db


def stored_files() -> list[Path]:
    root = Path(settings.media_dir) / "recognitions"
    return [p for p in root.rglob("*") if p.is_file()] if root.exists() else []


@pytest.fixture(autouse=True)
def no_stored_files():
    shutil.rmtree(Path(settings.media_dir) / "recognitions", ignore_errors=True)
    yield
    shutil.rmtree(Path(settings.media_dir) / "recognitions", ignore_errors=True)


def stub_analyze(monkeypatch, result=None, error: Exception | None = None) -> list[bytes]:
    """Replace the recognizer call. The list collects the JPEGs it was given."""
    seen: list[bytes] = []

    async def fake(jpeg: bytes, filename: str, timeout_s: float | None = None):
        seen.append(jpeg)
        if error is not None:
            raise error
        return result if result is not None else analysis()

    monkeypatch.setattr(recognizer_client, "analyze", fake)
    return seen


async def upload(client, headers, data: bytes | None = None, name="car.jpg"):
    return await client.post(
        "/api/v1/recognitions",
        files={"image": (name, data if data is not None else png_bytes(), "image/jpeg")},
        headers=headers,
    )


async def row_count() -> int:
    async with WorkerSessionLocal() as db:
        return (await db.execute(select(func.count()).select_from(Recognition))).scalar_one()


async def test_db_upload_stores_and_judges(fresh_db, monkeypatch):
    vector = base64.b64encode(struct.pack("<768f", *([0.5] * 768))).decode()
    stub_analyze(monkeypatch, analysis(vehicles=[vehicle_analysis(embedding_b64=vector)]))
    headers = await auth_headers()
    async with api() as client:
        response = await upload(client, headers)
    assert response.status_code == 201, response.text
    body = response.json()
    plate_field = next(f for f in body["vehicles"][0]["fields"] if f["field"] == "plate")
    assert plate_field["level"] == "high"
    assert [v["embedding_b64"] for v in body["analysis"]["vehicles"]] == [None]
    assert body["original_name"] == "car.jpg"
    assert body["uploaded_by"] == "operator"
    assert body["image_url"] == f"/api/v1/recognitions/{body['id']}/image"
    assert body["label"] is None
    files = stored_files()
    assert len(files) == 1
    assert files[0].suffix == ".jpg"
    async with WorkerSessionLocal() as db:
        row = await db.get(Recognition, body["id"])
    assert row.plate_norm == "51K12345"
    assert row.vehicle_class.value == "car"
    assert row.image_ref.startswith("recognitions/")
    assert [v["embedding_b64"] for v in row.analysis["vehicles"]] == [None]
    assert len(row.embeddings) == 3072


async def test_db_upload_applies_exif_orientation(fresh_db, monkeypatch):
    seen = stub_analyze(monkeypatch)
    headers = await auth_headers()
    async with api() as client:
        response = await upload(client, headers, jpeg_with_exif())
    assert response.status_code == 201, response.text
    assert Image.open(io.BytesIO(seen[0])).size == (20, 40)
    assert len(Image.open(io.BytesIO(seen[0])).getexif()) == 0
    assert Image.open(stored_files()[0]).size == (20, 40)


async def test_db_upload_with_nothing_found(fresh_db, monkeypatch):
    stub_analyze(monkeypatch, empty_analysis())
    headers = await auth_headers()
    async with api() as client:
        response = await upload(client, headers)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["vehicles"] == []
    assert body["standalone"] == []


async def test_db_upload_too_large_leaves_nothing(fresh_db, monkeypatch):
    stub_analyze(monkeypatch)
    headers = await auth_headers()
    async with api() as client:
        response = await upload(client, headers, b"\0" * (15 * 1024 * 1024 + 1))
    assert response.status_code == 413
    assert response.json()["detail"] == "Image is larger than 15 MB"
    assert await row_count() == 0
    assert stored_files() == []


async def test_db_upload_recognizer_down_leaves_nothing(fresh_db, monkeypatch):
    down = recognizer_client.RecognizerUnavailable("Recognizer is not reachable: x")
    stub_analyze(monkeypatch, error=down)
    headers = await auth_headers()
    async with api() as client:
        response = await upload(client, headers)
    assert response.status_code == 503
    assert response.json()["detail"] == "Recognizer is not reachable: x"
    assert await row_count() == 0
    assert stored_files() == []


async def test_db_viewer_cannot_upload(fresh_db, monkeypatch):
    stub_analyze(monkeypatch)
    headers = await auth_headers(UserRole.VIEWER)
    async with api() as client:
        response = await upload(client, headers)
    assert response.status_code == 403
    assert stored_files() == []


async def test_db_history_filters_and_pages(fresh_db, monkeypatch):
    low = analysis(vehicles=[vehicle_analysis(plates=[plate_analysis(conf=0.3)])])
    headers = await auth_headers()
    async with api() as client:
        ids = []
        for result in (analysis(), low, empty_analysis()):
            stub_analyze(monkeypatch, result)
            ids.append((await upload(client, headers)).json()["id"])
        async with WorkerSessionLocal() as db:
            row = await db.get(Recognition, ids[0])
            row.labelled_at = datetime.now(UTC)
            await db.commit()

        everything = (await client.get("/api/v1/recognitions", headers=headers)).json()
        assert everything["total"] == 3
        assert [i["id"] for i in everything["items"]] == ids[::-1]  # newest first

        unlabelled = (
            await client.get("/api/v1/recognitions?labelled=false", headers=headers)
        ).json()
        assert sorted(i["id"] for i in unlabelled["items"]) == sorted(ids[1:])

        lows = (await client.get("/api/v1/recognitions?level=low", headers=headers)).json()
        assert [i["id"] for i in lows["items"]] == [ids[1]]
        assert lows["total"] == 1
        assert lows["items"][0]["plate_level"] == "low"

        both = (
            await client.get("/api/v1/recognitions?level=low&labelled=false", headers=headers)
        ).json()
        assert [i["id"] for i in both["items"]] == [ids[1]]

        paged = (
            await client.get("/api/v1/recognitions?page=2&page_size=2", headers=headers)
        ).json()
        assert paged["total"] == 3
        assert [i["id"] for i in paged["items"]] == [ids[0]]
        assert paged["items"][0]["labelled"] is True
        assert paged["items"][0]["plate_display"] == "51K-123.45"

        one = await client.get(f"/api/v1/recognitions/{ids[1]}", headers=headers)
        assert one.status_code == 200
        assert one.json()["id"] == ids[1]
        assert (await client.get("/api/v1/recognitions/9999", headers=headers)).status_code == 404


async def test_db_image_needs_auth(fresh_db, monkeypatch):
    stub_analyze(monkeypatch)
    headers = await auth_headers()
    async with api() as client:
        created = (await upload(client, headers)).json()
        url = created["image_url"]
        assert (await client.get(url)).status_code == 401
        response = await client.get(url, headers=headers)
        assert response.status_code == 200
        assert response.headers["content-type"] == "image/jpeg"
        assert response.content[:2] == b"\xff\xd8"
        missing = await client.get("/api/v1/recognitions/9999/image", headers=headers)
        assert missing.status_code == 404
        # The public mount never serves it.
        ref = stored_files()[0].relative_to(settings.media_dir).as_posix()
        assert (await client.get(f"/media/{ref}")).status_code == 404


async def test_db_main_vehicle_is_the_first_one(fresh_db, monkeypatch):
    first = vehicle_analysis(area_frac=0.1, color="red", plates=[plate_analysis(conf=0.3)])
    larger = vehicle_analysis(
        area_frac=0.6, color="blue", plates=[plate_analysis(norm="29A12345", display="29A-123.45")]
    )
    stub_analyze(monkeypatch, analysis(vehicles=[first, larger]))
    headers = await auth_headers()
    async with api() as client:
        created = (await upload(client, headers)).json()
        listed = (await client.get("/api/v1/recognitions", headers=headers)).json()
    async with WorkerSessionLocal() as db:
        row = await db.get(Recognition, created["id"])
    assert (row.plate_norm, row.color.value) == ("51K12345", "red")
    item = listed["items"][0]
    assert (item["plate_display"], item["plate_level"], item["color"]) == (
        "51K-123.45",
        "low",
        "red",
    )


# --- gate photos beside uploads (plan 5b) -----------------------------------------------------


def two_vehicles() -> AnalyzeResult:
    """A motorbike nearest to the camera and a car behind it: a car lane chooses the car,
    vehicle 1, and its plate, plate 1."""
    bike = vehicle_analysis(
        vehicle_class=VehicleClass.MOTORBIKE,
        vehicle_type=None,
        color="red",
        box=(600.0, 0.0, 900.0, 300.0),
        plates=[
            plate_analysis(
                box=(610.0, 10.0, 710.0, 60.0),
                det_conf=0.95,
                norm="29A11111",
                raw="29A11111",
                display="29A-111.11",
                width_px=100.0,
            )
        ],
        embedding_b64=unit_vector(1),
    )
    car = vehicle_analysis(embedding_b64=unit_vector(0))
    return analysis(vehicles=[bike, car])


def unit_vector(axis: int) -> str:
    values = [0.0] * 768
    values[axis] = 1.0
    return base64.b64encode(struct.pack("<768f", *values)).decode()


async def newest_id() -> int:
    async with WorkerSessionLocal() as db:
        return (await db.execute(select(func.max(Recognition.id)))).scalar_one()


async def gate_photo(recognizer, result=None, error: Exception | None = None) -> int:
    """A photo from the car entry gate; its recognition id."""
    recognizer.result = result if result is not None else analysis()
    recognizer.error = error
    await accepted(IN)
    return await newest_id()


async def test_the_list_shows_uploads_unless_asked(photo_gates, recognizer):
    headers = await auth_headers()
    camera = await gate_photo(recognizer, two_vehicles())
    recognizer.result = analysis()
    async with api() as client:
        plain = (await upload(client, headers)).json()["id"]
        sent = (await upload(client, headers)).json()["id"]
        response = await client.post(
            f"/api/v1/recognitions/{sent}/send-to-gate", json={"gate_id": IN}, headers=headers
        )
        assert response.status_code == 200, response.text

        uploads = (await client.get("/api/v1/recognitions", headers=headers)).json()
        assert [i["id"] for i in uploads["items"]] == [sent, plain]
        assert uploads["total"] == 2
        assert [(i["origin"], i["gate_id"]) for i in uploads["items"]] == [("upload", None)] * 2
        gates = (await client.get("/api/v1/recognitions?origin=camera", headers=headers)).json()
        assert [(i["id"], i["origin"], i["gate_id"]) for i in gates["items"]] == [
            (camera, "camera", IN)
        ]
        assert gates["total"] == 1

        for rid, origin, gate, subjects in (
            (sent, "upload", None, (None, None)),
            (camera, "camera", IN, (1, 1)),
        ):
            body = (await client.get(f"/api/v1/recognitions/{rid}", headers=headers)).json()
            assert (body["origin"], body["gate_id"]) == (origin, gate)
            assert (body["subject_vehicle"], body["subject_plate"]) == subjects
            # Every vehicle of the picture is still judged.
            assert len(body["vehicles"]) == len(body["analysis"]["vehicles"])


async def test_the_summary_shows_the_plate_the_gate_chose(photo_gates, recognizer):
    headers = await auth_headers()
    rid = await gate_photo(recognizer, two_vehicles())
    async with api() as client:
        listed = (await client.get("/api/v1/recognitions?origin=camera", headers=headers)).json()
        low = (
            await client.get("/api/v1/recognitions?origin=camera&level=low", headers=headers)
        ).json()
    [item] = listed["items"]
    assert (item["id"], item["plate_display"], item["plate_level"]) == (rid, "51K-123.45", "high")
    assert item["vehicle_class"] == "car"
    assert low["total"] == 0


async def test_gate_photos_without_a_vehicle_or_a_plate(photo_gates, recognizer):
    """A gate may choose a plate on no vehicle, or nothing at all."""
    headers = await auth_headers()
    bare = await gate_photo(
        recognizer, analysis(vehicles=[], standalone_plates=[plate_analysis()])
    )
    # The only vehicle is of the other lane's class, and there is no plate to choose.
    nothing = await gate_photo(
        recognizer,
        analysis(
            vehicles=[
                vehicle_analysis(
                    vehicle_class=VehicleClass.MOTORBIKE, vehicle_type=None, plates=[]
                )
            ]
        ),
    )
    async with api() as client:
        listed = (await client.get("/api/v1/recognitions?origin=camera", headers=headers)).json()
        shown = {i["id"]: (i["plate_display"], i["plate_level"]) for i in listed["items"]}
        assert shown == {bare: ("51K-123.45", "high"), nothing: (None, None)}
        for rid, subjects in ((bare, (None, 0)), (nothing, (None, None))):
            body = await client.get(f"/api/v1/recognitions/{rid}", headers=headers)
            assert body.status_code == 200, body.text
            body = body.json()
            assert (body["subject_vehicle"], body["subject_plate"]) == subjects
        compared = await client.post(
            "/api/v1/recognitions/compare", json={"a": bare, "b": nothing}, headers=headers
        )
    assert compared.status_code == 200, compared.text
    got = compared.json()
    assert (got["plate_a"], got["plate_b"]) == ("51K12345", None)
    assert got["class_agree"] is None
    assert got["appearance"] == "unknown"


async def test_a_gate_photo_of_a_vehicle_without_a_plate(photo_gates, recognizer):
    """The gate chose the car. The plate in the picture is the motorbike's in front of it, outside
    the zone, and is not shown as the car's."""
    headers = await auth_headers()
    seen = two_vehicles()
    seen.vehicles[1].plates = []
    await configure(
        IN,
        config={
            "direction": "entry", "accepts": "car", "sends_images": True,
            "capture_zone": [0.0, 0.0, 0.4, 1.0],
        },
    )
    rid = await gate_photo(recognizer, seen)
    async with api() as client:
        body = (await client.get(f"/api/v1/recognitions/{rid}", headers=headers)).json()
        [item] = (
            await client.get("/api/v1/recognitions?origin=camera", headers=headers)
        ).json()["items"]
        compared = await client.post(
            "/api/v1/recognitions/compare", json={"a": rid, "b": rid}, headers=headers
        )
    assert (body["subject_vehicle"], body["subject_plate"]) == (1, None)
    assert (item["vehicle_class"], item["plate_display"], item["plate_level"]) == (
        "car", None, "low"
    )
    assert compared.status_code == 200, compared.text
    got = compared.json()
    assert (got["plate_a"], got["plates_match"], got["class_agree"]) == (None, None, True)
    assert got["similarity"] == pytest.approx(1.0)


async def test_gate_photos_are_compared_on_the_chosen_vehicle(photo_gates, recognizer):
    headers = await auth_headers()
    first = await gate_photo(recognizer, two_vehicles())
    recognizer.result = analysis(vehicles=[vehicle_analysis(embedding_b64=unit_vector(0))])
    async with api() as client:
        second = (await upload(client, headers)).json()["id"]
        got = (
            await client.post(
                "/api/v1/recognitions/compare",
                json={"a": first, "b": second},
                headers=headers,
            )
        ).json()
    assert (got["plate_a"], got["class_agree"]) == ("51K12345", True)
    assert got["similarity"] == pytest.approx(1.0)


async def test_a_gate_photo_cannot_be_sent_to_a_gate(photo_gates, recognizer):
    headers = await auth_headers()
    rid = await gate_photo(recognizer)
    async with WorkerSessionLocal() as db:
        before = (await db.get(Recognition, rid)).sent_event_id
    async with api() as client:
        response = await client.post(
            f"/api/v1/recognitions/{rid}/send-to-gate", json={"gate_id": IN}, headers=headers
        )
    assert response.status_code == 409
    assert response.json()["detail"] == "A gate camera's photo cannot be sent to a gate"
    async with WorkerSessionLocal() as db:
        assert (await db.get(Recognition, rid)).sent_event_id == before
