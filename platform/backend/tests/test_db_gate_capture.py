"""The route a gate camera sends its photo to (plan 5b), against spl_pytest. The recognizer is
stubbed: only the HTTP call to it is replaced."""

import asyncio
import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import httpx
import pytest
from sp_schemas import (
    AlertKind,
    DetectionOrigin,
    Direction,
    ExitHoldReason,
    GateEvent,
    NodeKind,
    SessionStatus,
    UserRole,
    uuid7,
)
from sqlalchemy import event

from app import db as app_db
from app.api import gate_captures
from app.config import settings
from app.core import bus
from app.db import WorkerSessionLocal
from app.main import app
from app.models import Alert, ParkingSession, Recognition, Vehicle
from app.models.timeseries import Detection
from app.services import (
    gate_capture,
    ingestor,
    recognition_images,
    recognizer_client,
    session_engine,
)
from app.services.recognition_store import NOT_ANALYSED

from .db_helpers import (
    CAR,
    IN,
    OUT,
    Recognizer,
    accepted,
    add_node,
    add_tag,
    api,
    auth_headers,
    bearer,
    capture,
    configure,
    open_session,
    photo,
    png_bytes,
    post,
    rows,
    show,
    tap,
)
from .recognition_fixtures import analysis, plate_analysis, vehicle_analysis
from .test_db_recognitions_api import stored_files
from .test_gate_token import SECRET

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("photo_gates")]

UNUSABLE_FORM = "Send one image and an event_id"


def answer(response: httpx.Response) -> tuple[int, str]:
    return response.status_code, response.json()["detail"]


async def nothing_happened(recognizer: Recognizer) -> None:
    assert recognizer.limits == []
    assert stored_files() == []
    assert await rows(Recognition) == []


# --- who may send, and from where ---------------------------------------------------------------


class UnreadBody:
    """An upload that notes when the server starts to read it."""

    def __init__(self) -> None:
        self.read = False

    async def __aiter__(self):
        self.read = True
        yield b"x" * 1024


async def refused(recognizer: Recognizer, gate: str = IN, headers=None) -> httpx.Response:
    """The answer to an upload that must be refused before any of it is read."""
    body = UnreadBody()
    headers = bearer(gate) if headers is None else headers
    response = await post(
        gate, {**headers, "Content-Type": "multipart/form-data; boundary=b"}, content=body
    )
    assert body.read is False
    await nothing_happened(recognizer)
    return response


async def test_without_a_secret_the_route_does_not_exist(recognizer, monkeypatch):
    headers = bearer(IN)
    for unset in (None, ""):
        monkeypatch.setattr(settings, "gate_capture_secret", unset)
        assert answer(await refused(recognizer, headers=headers)) == (404, "Not Found")


async def test_only_the_gates_own_token_is_accepted(recognizer):
    token = gate_capture.gate_token(IN)
    for headers in (
        {},
        {"Authorization": "Bearer wrong"},
        {"Authorization": "Bearer "},
        {"Authorization": f"Basic {token}"},
        {"Authorization": token},
        {"Authorization": f"Bearer {token[:-1]}"},
        {"Authorization": f"Bearer {SECRET}"},
        {"Authorization": "Bearer café".encode()},
        bearer(OUT),
        await auth_headers(UserRole.ADMIN),
    ):
        response = await refused(recognizer, headers=headers)
        assert answer(response) == (401, "Invalid gate token")
        assert response.headers["www-authenticate"] == "Bearer"


async def test_only_a_gate_in_service_may_send(recognizer):
    await add_node("zone-x", NodeKind.ZONE, config={"direction": "entry", "sends_images": True})
    await configure(OUT, retired_at=datetime.now(UTC))
    for gate in ("no-such-gate", "zone-x", OUT):
        assert answer(await refused(recognizer, gate)) == (404, "Gate not found")


async def test_a_gate_that_was_not_switched_on_is_refused(recognizer):
    for config in (
        {"direction": "entry", "accepts": "car"},
        {"direction": "entry", "accepts": "car", "sends_images": False},
        {"direction": "entry", "accepts": "car", "sends_images": "true"},
        None,
    ):
        await configure(IN, config=config)
        assert answer(await refused(recognizer)) == (
            409,
            "This gate is not set up to send photos",
        )


async def test_a_gate_without_a_direction_is_refused(recognizer):
    for direction in ({}, {"direction": "sideways"}):
        await configure(IN, config={"accepts": "car", "sends_images": True, **direction})
        assert answer(await refused(recognizer)) == (422, "The gate has no direction configured")


async def test_a_gate_a_simulator_drives_is_refused(recognizer):
    refusal = (409, "Stop the simulation before this gate sends photos")
    await capture(IN, Direction.ENTRY, "59X112345", sim=True)
    assert answer(await refused(recognizer)) == refusal
    await configure(OUT, online=True, fw_version="unity-sim-1")
    assert answer(await refused(recognizer, OUT)) == refusal


async def test_a_test_client_does_not_lock_itself_out():
    for _ in range(2):
        body = await accepted(sim="true")
        [ps] = await rows(ParkingSession, ParkingSession.id == body["session_id"])
        assert ps.sim is True
    assert [d.sim for d in await rows(Detection)] == [True, True]


# --- the body ------------------------------------------------------------------------------------


TOO_LARGE = (413, "Image is larger than 15 MB")
#: The largest body whose length is not refused: a picture at its limit and the form around it.
LARGEST_BODY = recognition_images.MAX_UPLOAD_BYTES + 64 * 1024


def declared(length: str, gate: str = IN) -> dict[str, str]:
    return {**bearer(gate), "Content-Length": length}


async def test_a_body_declared_far_too_large_is_not_read(recognizer):
    response = await refused(recognizer, headers=declared(str(LARGEST_BODY + 1)))
    assert answer(response) == TOO_LARGE
    # Whoever may not send at all is told that, whatever the size.
    wrong = {**declared(str(LARGEST_BODY + 1)), "Authorization": "Bearer wrong"}
    assert (await refused(recognizer, headers=wrong)).status_code == 401
    await capture(IN, Direction.ENTRY, "59X112345", sim=True)
    response = await refused(recognizer, headers=declared(str(LARGEST_BODY + 1)))
    assert answer(response) == (409, "Stop the simulation before this gate sends photos")


@pytest.mark.parametrize("length", [str(LARGEST_BODY), "", "many", "9" * 5000])
async def test_any_other_declared_length_changes_nothing(recognizer, length):
    body = UnreadBody()
    headers = {**declared(length), "Content-Type": "multipart/form-data; boundary=b"}
    response = await post(headers=headers, content=body)
    assert body.read is True
    assert answer(response) == (422, UNUSABLE_FORM)


async def test_a_body_far_too_large_does_not_wait_for_its_turn(recognizer):
    recognizer.may_answer.clear()
    first = asyncio.create_task(accepted())
    await recognizer.asked()
    async with asyncio.timeout(2):
        response = await post(headers=declared(str(LARGEST_BODY + 1)), content=UnreadBody())
    assert answer(response) == TOO_LARGE
    recognizer.may_answer.set()
    await first


async def test_a_slow_photo_is_dropped_and_the_next_is_taken(recognizer, monkeypatch):
    monkeypatch.setattr(gate_captures, "BODY_LIMIT_S", 0.1)

    async def stops_sending():
        yield b'--b\r\nContent-Disposition: form-data; name="image"; filename="photo.jpg"\r\n\r\n'
        yield png_bytes()[:200]
        await asyncio.sleep(60)

    async with asyncio.timeout(5):
        response = await post(
            headers={**bearer(IN), "Content-Type": "multipart/form-data; boundary=b"},
            content=stops_sending(),
        )
    assert answer(response) == (408, "The photo took too long to arrive")
    await nothing_happened(recognizer)
    monkeypatch.setattr(gate_captures, "BODY_LIMIT_S", 10.0)
    async with asyncio.timeout(5):
        await accepted()


async def test_a_camera_that_goes_away_mid_upload_leaves_the_gate_free(recognizer):
    """The connection breaks: the server is told, and nobody reads the answer."""
    messages = [
        {"type": "http.request", "body": b"--b\r\nContent-Disp", "more_body": True},
        {"type": "http.disconnect"},
    ]
    sent = []

    async def receive():
        return messages.pop(0)

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": f"/api/internal/gates/{IN}/captures",
        "raw_path": f"/api/internal/gates/{IN}/captures".encode(),
        "query_string": b"",
        "root_path": "",
        "headers": [
            (b"authorization", bearer(IN)["Authorization"].encode()),
            (b"content-type", b"multipart/form-data; boundary=b"),
        ],
        "client": ("127.0.0.1", 1),
        "server": ("test", 80),
    }
    await app(scope, receive, send)
    assert sent[0]["status"] == 422
    await nothing_happened(recognizer)
    async with asyncio.timeout(5):
        await accepted()


IMAGE = ("photo.jpg", png_bytes(), "image/jpeg")
EVENT = {"event_id": "0199e2a0-0000-7000-8000-000000000001"}


def multipart(body: bytes, content_type: str = "multipart/form-data; boundary=b") -> dict:
    return {"content": body, "content_type": content_type}


@pytest.mark.parametrize(
    "body",
    [
        {"data": EVENT},
        {"data": {**EVENT, "image": "photo.jpg"}},
        {"data": EVENT, "files": {"picture": IMAGE}},
        {"data": EVENT, "files": [("image", IMAGE), ("image", IMAGE)]},
        {"files": {"image": IMAGE}},
        {"data": {"event_id": "17"}, "files": {"image": IMAGE}},
        {"data": {"event_id": ""}, "files": {"image": IMAGE}},
        {"data": {**EVENT, **{f"extra{i}": "x" for i in range(4)}}, "files": {"image": IMAGE}},
        {"data": {**EVENT, "note": "x" * (1024 * 1024 + 1)}, "files": {"image": IMAGE}},
        {"json": EVENT},
        {},
        multipart(b"not multipart at all"),
        multipart(b"--b\r\nContent-Disposition: form-data\r\n\r\nx\r\n--b--\r\n"),
        multipart(b"--b\r\n", "multipart/form-data"),
        multipart(
            b'--b\r\nContent-Disposition: form-data; name="event_id"\r\n\r\nxn--\xff\r\n--b--\r\n',
            "multipart/form-data; boundary=b; charset=idna",
        ),
    ],
    ids=[
        "no image", "image is text", "another name", "two images", "no event_id",
        "event_id is no UUID", "event_id is empty", "too many fields", "a huge field", "json",
        "no body", "not multipart", "a part without a name", "no boundary", "an odd charset",
    ],
)
async def test_a_form_without_an_image_and_an_event_id(recognizer, body):
    headers = bearer(IN)
    body = dict(body)
    if "content_type" in body:
        headers["Content-Type"] = body.pop("content_type")
    assert answer(await post(headers=headers, **body)) == (422, UNUSABLE_FORM)
    await nothing_happened(recognizer)


async def test_sim_is_true_or_false(recognizer):
    """A test client that misspells it must not make a real vehicle."""
    assert answer(await photo(sim="True")) == (422, "sim must be true or false")
    await nothing_happened(recognizer)
    body = await accepted(sim="false")
    [ps] = await rows(ParkingSession, ParkingSession.id == body["session_id"])
    assert ps.sim is False


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (b"not an image", (415, recognition_images.NOT_AN_IMAGE)),
        (b"", (422, "The file is empty")),
        (b"\0" * (recognition_images.MAX_UPLOAD_BYTES + 1), TOO_LARGE),
    ],
    ids=["not a picture", "empty", "too large"],
)
async def test_what_is_not_a_picture_is_refused(recognizer, data, expected):
    assert answer(await photo(data=data)) == expected
    await nothing_happened(recognizer)


# --- a photo and what comes of it ----------------------------------------------------------------


async def test_a_photo_at_an_entry_makes_a_session(caplog):
    event_id = uuid7()
    with caplog.at_level(logging.INFO, logger="app.services.gate_capture"):
        body = await accepted(event_id=event_id)
    [ps] = await rows(ParkingSession)
    assert body == {"event_id": str(event_id), "session_id": ps.id}
    assert (ps.status, ps.plate_in, ps.sim) == (SessionStatus.PENDING, "51K12345", False)
    [row] = await rows(Recognition)
    assert (row.origin, row.uploaded_by) == (DetectionOrigin.CAMERA, None)
    assert (row.sent_gate_id, row.sent_direction) == (IN, "entry")
    assert (row.sent_event_id, row.sent_session_id) == (event_id, ps.id)
    assert (row.subject_vehicle, row.subject_plate) == (0, 0)
    assert (row.plate_norm, row.vehicle_class.value) == ("51K12345", "car")
    assert row.model_set not in ("", NOT_ANALYSED)
    [det] = await rows(Detection)
    assert (det.recognition_id, det.origin) == (row.id, DetectionOrigin.CAMERA)
    assert (det.event_id, det.ts, det.session_id) == (event_id, row.created_at, ps.id)
    [file] = stored_files()
    assert file.resolve() == recognition_images.path_of(row.image_ref, Path(settings.media_dir))
    # A camera's vehicle is one the lot has seen.
    assert [v.plate_norm for v in await rows(Vehicle)] == ["51K12345"]

    [line] = [r for r in caplog.records if r.name == "app.services.gate_capture"]
    assert line.getMessage() == "gate photo"
    assert (line.gate_id, line.event_id, line.analysed) == (IN, str(event_id), True)
    assert 0 <= line.analysis_ms <= line.total_ms


async def test_the_photo_is_about_the_vehicle_of_the_lane(recognizer):
    """The largest vehicle is a car, and the lane is the motorbikes'."""
    bike = vehicle_analysis(
        box=(500, 300, 700, 650),
        vehicle_class="motorbike",
        vehicle_type=None,
        color="red",
        plates=[plate_analysis(box=(550, 600, 620, 640), norm="59X112345", display="59X1-123.45")],
    )
    recognizer.result = analysis(vehicles=[vehicle_analysis(plates=[]), bike])
    await accepted("gate-moto-in")
    [row] = await rows(Recognition)
    assert (row.subject_vehicle, row.subject_plate) == (1, 0)
    assert (row.plate_norm, row.vehicle_class.value, row.color.value) == (
        "59X112345", "motorbike", "red",
    )


async def test_a_photo_at_an_exit_answers_no_session():
    entered = await accepted()
    await tap(IN, Direction.ENTRY, "CARD-1")
    event_id = uuid7()
    assert await accepted(OUT, event_id) == {"event_id": str(event_id), "session_id": None}
    assert (await open_session("CARD-1")).id == entered["session_id"]
    await tap(OUT, Direction.EXIT, "CARD-1")
    [ps] = await rows(ParkingSession)
    assert (ps.status, ps.plate_out) == (SessionStatus.CLOSED, "51K12345")
    assert ps.exit_capture_missing is False


async def test_the_same_event_id_again_changes_nothing(recognizer, monkeypatch):
    event_id = uuid7()
    first = await accepted(event_id=event_id)

    def no_decoding(_data):
        raise AssertionError("a repeat is answered without looking at the picture")

    monkeypatch.setattr(recognition_images, "prepare", no_decoding)
    assert await accepted(event_id=event_id) == first
    assert len(await rows(Recognition)) == len(await rows(ParkingSession)) == 1
    assert len(recognizer.limits) == len(stored_files()) == 1


async def test_the_same_photo_sent_again_while_it_is_read(recognizer):
    """Review Focus 1: a node on slow Wi-Fi gave up on the first and sends the photo again."""
    recognizer.may_answer.clear()
    event_id = uuid7()
    both = asyncio.gather(accepted(event_id=event_id), accepted(event_id=event_id))
    await recognizer.asked()
    await asyncio.sleep(0.1)  # the second one is in by now, and waits
    recognizer.may_answer.set()
    first, second = await both
    assert first == second and first["session_id"] is not None
    assert len(await rows(Recognition)) == len(await rows(ParkingSession)) == 1
    assert len(recognizer.limits) == len(stored_files()) == 1


async def test_two_photos_of_two_vehicles_are_two_sessions(recognizer):
    first, second = await asyncio.gather(accepted(), accepted())
    assert first["session_id"] != second["session_id"]
    assert len(await rows(ParkingSession)) == len(await rows(Recognition)) == 2


async def test_an_event_id_of_another_gate_is_refused(recognizer):
    event_id = uuid7()
    await accepted(event_id=event_id)
    refusal = (409, "This event_id was used at another gate")
    assert answer(await photo("gate-moto-in", event_id)) == refusal
    assert len(recognizer.limits) == len(await rows(Recognition)) == len(stored_files()) == 1


async def test_two_gates_with_one_event_id_at_the_same_moment(recognizer):
    """Neither has stored its photo when the other looks for it: the index decides."""
    recognizer.may_answer.clear()
    event_id = uuid7()
    both = asyncio.gather(photo(IN, event_id), photo("gate-moto-in", event_id))
    await recognizer.asked(2)
    recognizer.may_answer.set()
    taken, late = sorted(await both, key=lambda r: r.status_code)
    assert taken.status_code == 200
    assert answer(late) == (409, "This event_id was used at another gate")
    assert len(await rows(Recognition)) == len(await rows(ParkingSession)) == 1
    assert len(await rows(Detection)) == len(stored_files()) == 1


async def test_a_read_longer_than_the_columns_is_an_unreadable_plate(recognizer):
    sticker = plate_analysis(norm="5" * 25, display="5" * 25, valid=False)
    recognizer.result = analysis(vehicles=[vehicle_analysis(plates=[sticker])])
    body = await accepted()
    [ps] = await rows(ParkingSession, ParkingSession.id == body["session_id"])
    assert (ps.plate_in, ps.plate_in_readable, ps.needs_review) == (None, False, True)


# --- a photo of a vehicle the exit has already judged --------------------------------------------


async def goes_in(recognizer: Recognizer, uid: str, plate: str = "51K12345", **read) -> int:
    """The session of a car that enters on its photo and its card."""
    show(recognizer, plate, **read)
    body = await accepted()
    await tap(IN, Direction.ENTRY, uid)
    return body["session_id"]


async def session_of(session_id: int) -> ParkingSession:
    [ps] = await rows(ParkingSession, ParkingSession.id == session_id)
    return ps


async def exit_photos() -> list[Detection]:
    """What was seen at the exits, oldest first."""
    seen = await rows(Detection, Detection.direction == Direction.EXIT.value)
    return sorted(seen, key=lambda det: det.ts)


async def dashboard(session_id: int, headers: dict[str, str]) -> dict:
    async with api() as client:
        response = await client.get(f"/api/v1/sessions/{session_id}", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


async def test_a_photo_after_an_outage_belongs_to_the_vehicle_that_left(recognizer, events):
    session_id = await goes_in(recognizer, "CARD-1")
    await tap(OUT, Direction.EXIT, "CARD-1")
    left = await session_of(session_id)
    assert (left.status, left.exit_capture_missing) == (SessionStatus.CLOSED, True)
    events.clear()
    await accepted(OUT)
    [late] = await exit_photos()
    assert late.session_id == session_id
    # The dashboard can show it. Nothing else changes, and nothing is decided again.
    shown = await dashboard(session_id, await auth_headers())
    assert shown["recognition_out_id"] == late.recognition_id
    assert (await session_of(session_id)).model_dump() == left.model_dump()
    assert events == []


async def test_a_later_photo_does_not_replace_the_one_the_exit_was_judged_on(recognizer):
    """A held vehicle stands in front of the camera for minutes."""
    headers = await auth_headers()
    session_id = await goes_in(recognizer, "CARD-1")
    show(recognizer, "51K12345", conf=0.1)
    await accepted(OUT)
    await tap(OUT, Direction.EXIT, "CARD-1")
    held, before = await session_of(session_id), await dashboard(session_id, headers)
    assert held.exit_hold_reason is ExitHoldReason.PLATE_UNREADABLE
    recognizer.result = analysis(vehicles=[vehicle_analysis(color="red", vehicle_type="hatchback")])
    await accepted(OUT)
    judged_on, later = await exit_photos()
    assert judged_on.session_id == later.session_id == session_id
    assert (await session_of(session_id)).model_dump() == held.model_dump()
    assert before["recognition_out_id"] == judged_on.recognition_id
    assert datetime.fromisoformat(before["held_at"]) == judged_on.ts
    assert await dashboard(session_id, headers) == before


async def test_a_vehicle_held_without_a_capture_has_waited_for_an_unknown_time(recognizer):
    """Its plate is inside twice and the camera was down. A photo that comes minutes later does
    not say when it was stopped."""
    headers = await auth_headers()
    session_id = await goes_in(recognizer, "CARD-1")
    other = await goes_in(recognizer, "CARD-2")
    await tap(OUT, Direction.EXIT, "CARD-2")
    await tap(OUT, Direction.EXIT, "CARD-1")
    for held in (session_id, other):
        assert (await session_of(held)).exit_hold_reason is ExitHoldReason.DUPLICATE_PLATE
    await accepted(OUT)
    [late] = await exit_photos()
    assert late.session_id is not None
    shown = await dashboard(late.session_id, headers)
    assert (shown["recognition_out_id"], shown["held_at"]) == (late.recognition_id, None)


async def goes_to_the_exit(recognizer: Recognizer, uid: str, plate: str, **read) -> None:
    show(recognizer, plate, **read)
    await accepted(OUT)
    await tap(OUT, Direction.EXIT, uid)


async def test_the_last_vehicle_is_the_last_one_judged(recognizer):
    """Not the last one that came in. A held vehicle that turned back is held for good."""
    leaves = await goes_in(recognizer, "CARD-1")
    turned_back = await goes_in(recognizer, "CARD-2", "51K67890")
    await goes_to_the_exit(recognizer, "CARD-2", "51K67890", conf=0.1)
    await goes_to_the_exit(recognizer, "CARD-1", "51K12345")
    assert (await session_of(turned_back)).exit_hold_reason is ExitHoldReason.PLATE_UNREADABLE
    assert (await session_of(leaves)).status is SessionStatus.CLOSED
    await accepted(OUT)
    assert [det.session_id for det in await exit_photos()] == [turned_back, leaves, leaves]


@pytest.mark.parametrize("captured", [True, False])
async def test_a_vehicle_held_after_another_left_is_the_last_one(recognizer, captured):
    """Also when nothing says since when it stands there."""
    held = await goes_in(recognizer, "CARD-1")
    await goes_in(recognizer, "CARD-2")  # on the same plate, which is what holds the first
    left = await goes_in(recognizer, "CARD-3", "51K67890")
    await goes_to_the_exit(recognizer, "CARD-3", "51K67890")
    show(recognizer, "51K12345")
    if captured:
        await accepted(OUT)
    await tap(OUT, Direction.EXIT, "CARD-1")
    assert (await session_of(held)).exit_hold_reason is ExitHoldReason.DUPLICATE_PLATE
    await accepted(OUT)
    linked = [det.session_id for det in await exit_photos()]
    assert linked == [left, held, held] if captured else linked == [left, held]


@pytest.mark.parametrize("how", ["read", "tag"])
async def test_a_vehicle_that_comes_back_is_judged_on_its_own_photo(recognizer, how):
    """Out, in and out again within two minutes. The second time its photo comes before its tap,
    as it should, and there is nothing to tell it from a late one of the first time."""
    if how == "tag":
        await add_tag("CARD-1", "51K12345", CAR)
    first = await goes_in(recognizer, "CARD-1")
    await accepted(OUT)
    await tap(OUT, Direction.EXIT, "CARD-1")
    # With a tag the plate need not be read at the entry: the exit compares with the tag's.
    second = await goes_in(recognizer, "CARD-1", **({"conf": 0.1} if how == "tag" else {}))
    show(recognizer, "51K12345")
    await accepted(OUT)
    of_the_first, own = await exit_photos()
    assert (of_the_first.session_id, own.session_id) == (first, None)
    await tap(OUT, Direction.EXIT, "CARD-1")
    ps = await session_of(second)
    assert (ps.status, ps.exit_capture_missing) == (SessionStatus.CLOSED, False)
    assert (await exit_photos())[1].session_id == second


async def test_a_tag_holders_late_photo_is_known_by_the_tag(recognizer):
    await add_tag("CARD-1", "51K12345", CAR)
    session_id = await goes_in(recognizer, "CARD-1", plate="51K1", valid=False)
    await tap(OUT, Direction.EXIT, "CARD-1")
    show(recognizer, "51K12345")
    await accepted(OUT)
    [late] = await exit_photos()
    assert late.session_id == session_id


@pytest.mark.parametrize("case", ["another plate", "no plate", "another gate", "long ago"])
async def test_a_photo_of_anyone_else_waits_for_its_tap(recognizer, case):
    session_id = await goes_in(recognizer, "CARD-1")
    gate = "gate-moto-out" if case == "another gate" else OUT
    await tap(gate, Direction.EXIT, "CARD-1")
    if case == "long ago":
        async with WorkerSessionLocal() as db:
            ps = await db.get(ParkingSession, session_id)
            ps.exit_ts -= timedelta(seconds=125)
            await db.commit()
    if case == "another plate":
        show(recognizer, "51K67890")
    if case == "no plate":
        recognizer.result = analysis(vehicles=[vehicle_analysis(plates=[])])
    await accepted(OUT)
    [det] = await exit_photos()
    assert det.session_id is None


@pytest.mark.parametrize(
    "kind", [{}, {"origin": DetectionOrigin.UPLOAD, "recognition_id": 7}], ids=["mqtt", "upload"]
)
async def test_only_a_cameras_photo_is_looked_up(recognizer, kind):
    """An MQTT gate, which is what the simulators are, and an upload cost what they did."""
    await goes_in(recognizer, "CARD-1")
    await tap(OUT, Direction.EXIT, "CARD-1")
    asked: list[str] = []

    def note(_conn, _cursor, statement, *_rest) -> None:
        asked.append(statement)

    event.listen(app_db.worker_engine.sync_engine, "before_cursor_execute", note)
    try:
        await capture(OUT, Direction.EXIT, "51K12345", **kind)
    finally:
        event.remove(app_db.worker_engine.sync_engine, "before_cursor_execute", note)
    assert asked and not [s for s in asked if "parking_sessions" in s]
    [det] = await exit_photos()
    assert det.session_id is None


# --- when something does not work ----------------------------------------------------------------


@pytest.mark.parametrize(
    "error",
    [
        recognizer_client.RecognizerUnavailable("Recognizer is not reachable: no answer"),
        recognition_images.UploadRejected(422, "could not decode"),
    ],
    ids=["no answer", "refused"],
)
async def test_the_recognizer_does_not_answer(recognizer, caplog, error):
    recognizer.error = error
    with caplog.at_level(logging.INFO, logger="app.services.gate_capture"):
        body = await accepted()
    assert recognizer.limits == [5.0]
    [ps] = await rows(ParkingSession, ParkingSession.id == body["session_id"])
    assert ps.plate_in_issues == ["inference_failed"]
    assert ps.needs_review is True
    [row] = await rows(Recognition)
    assert row.model_set == "none"
    assert (row.subject_vehicle, row.subject_plate, row.plate_norm) == (None, None, None)
    assert row.analysis == {
        "image_width": 64, "image_height": 48, "working_scale": 1.0,
        "vehicles": [], "standalone_plates": [], "models": {}, "timings_ms": {},
    }
    assert len(stored_files()) == 1
    [line] = [r for r in caplog.records if r.getMessage() == "gate photo"]
    assert (line.analysed, line.reason) == (False, str(error))

    # At the exit the tap opens the barrier, as with a dead camera.
    await tap(IN, Direction.ENTRY, "CARD-2")
    await accepted(OUT)
    await tap(OUT, Direction.EXIT, "CARD-2")
    [ps] = await rows(ParkingSession)
    assert (ps.status, ps.exit_capture_missing) == (SessionStatus.CLOSED, True)
    assert len(await rows(Alert, Alert.kind == AlertKind.EXIT_CAMERA_OUTAGE)) == 1


@pytest.mark.parametrize("vectors", ["AAAA", "AAAAA"], ids=["too short", "not base64"])
async def test_vectors_that_cannot_be_read_are_no_analysis(recognizer, caplog, vectors):
    recognizer.result = analysis(vehicles=[vehicle_analysis(embedding_b64=vectors)])
    with caplog.at_level(logging.INFO, logger="app.services.gate_capture"):
        body = await accepted()
    [ps] = await rows(ParkingSession, ParkingSession.id == body["session_id"])
    assert (ps.plate_in, ps.plate_in_issues) == (None, ["inference_failed"])
    [row] = await rows(Recognition)
    assert (row.model_set, row.embeddings, row.analysis["vehicles"]) == ("none", None, [])
    [line] = [r for r in caplog.records if r.getMessage() == "gate photo"]
    assert line.analysed is False
    assert line.reason.startswith("Recognizer failed: its vectors were not understood")


async def test_a_failed_engine_leaves_no_file_and_no_row(monkeypatch):
    async def broken(*_args):
        raise RuntimeError("the engine failed")

    event_id = uuid7()
    with monkeypatch.context() as patch:
        patch.setattr(session_engine, "_create_pending", broken)
        with pytest.raises(RuntimeError, match="the engine failed"):
            await photo(event_id=event_id)
    assert stored_files() == []
    assert await rows(Recognition) == [] and await rows(Detection) == []
    # The node sends it again, and nothing of the first try is in the way.
    assert (await accepted(event_id=event_id))["session_id"] is not None


async def cancelled(event_id: UUID) -> None:
    """Send a photo whose handling is cancelled, by the stub the test has put in its way."""
    sending = asyncio.create_task(photo(event_id=event_id))
    with pytest.raises(asyncio.CancelledError):
        await sending


async def cancel_here(*_args, **_kwargs) -> None:
    """Cancels the task that calls it, as a server that stops does, at this very point."""
    asyncio.current_task().cancel()
    await asyncio.sleep(0)


async def test_a_photo_cancelled_before_it_is_judged_leaves_nothing(monkeypatch):
    event_id = uuid7()
    with monkeypatch.context() as patch:
        patch.setattr(recognizer_client, "analyze", cancel_here)
        await cancelled(event_id)
    assert stored_files() == [] and await rows(Recognition) == []
    assert (await accepted(event_id=event_id))["session_id"] is not None


async def test_a_photo_cancelled_after_the_engines_commit_keeps_its_file(recognizer, monkeypatch):
    """The engine commits, then tells the dashboard. The gate's camera got no answer and sends
    the photo again: the session made for it is the answer."""
    event_id = uuid7()
    with monkeypatch.context() as patch:
        patch.setattr(bus, "publish", cancel_here)
        await cancelled(event_id)
    [ps] = await rows(ParkingSession)
    [row] = await rows(Recognition)
    assert row.sent_session_id is None
    [file] = stored_files()
    assert file.resolve() == recognition_images.path_of(row.image_ref, Path(settings.media_dir))
    again = await accepted(event_id=event_id)
    assert again == {"event_id": str(event_id), "session_id": ps.id}
    assert len(recognizer.limits) == len(await rows(ParkingSession)) == len(stored_files()) == 1


async def test_a_repeat_at_an_exit_answers_no_session_after_the_tap():
    """The tap gives the exit's detection its session. That is not what the photo made."""
    await accepted()
    await tap(IN, Direction.ENTRY, "CARD-3")
    event_id = uuid7()
    first = await accepted(OUT, event_id)
    await tap(OUT, Direction.EXIT, "CARD-3")
    [det] = await rows(Detection, Detection.gate_id == OUT)
    assert det.session_id is not None
    assert await accepted(OUT, event_id) == first == {
        "event_id": str(event_id), "session_id": None,
    }


async def test_no_transaction_is_open_during_a_slow_step(recognizer, monkeypatch):
    """A connection of the API's pool is out for as long as its transaction lasts."""
    held: dict[str, int] = {}

    def noted(step: str, call):
        def spy(*args):
            held[step] = app_db.engine.pool.checkedout()
            return call(*args)

        return spy

    form = httpx.Request("POST", "http://test", data=EVENT, files={"image": IMAGE})
    whole = form.read()

    async def body():
        held["body"] = app_db.engine.pool.checkedout()
        yield whole

    for name in ("prepare", "store"):
        step = noted(name, getattr(recognition_images, name))
        monkeypatch.setattr(recognition_images, name, step)
    monkeypatch.setattr(recognizer_client, "analyze", noted("analyze", recognizer.analyze))

    headers = {**bearer(IN), "Content-Type": form.headers["content-type"]}
    response = await post(headers=headers, content=body())
    assert response.status_code == 200, response.text
    assert held == {"body": 0, "prepare": 0, "store": 0, "analyze": 0}


async def test_neither_the_token_nor_the_secret_is_logged(caplog):
    with caplog.at_level(logging.DEBUG):
        await accepted()
        await post(headers=bearer(OUT))
    for record in caplog.records:
        told = json.dumps(record.__dict__, default=str)
        assert SECRET not in told
        assert gate_capture.gate_token(IN) not in told
        assert gate_capture.gate_token(OUT) not in told


# --- the same gate over MQTT ---------------------------------------------------------------------


async def test_mqtt_events_of_a_photo_gate_are_dropped(monkeypatch, caplog):
    async def never(_event_id):
        return False

    monkeypatch.setattr(bus, "seen_before", never)
    await configure("gate-moto-in", config={"direction": "entry", "accepts": "motorbike"})

    async def publish(gate: str) -> None:
        event = GateEvent(
            event_id=uuid7(), node_id=gate, ts=datetime.now(UTC),
            direction=Direction.ENTRY, plate_norm="59X112345", plate_conf=0.95,
        )
        await ingestor.handle(f"spl/v1/gate/{gate}/event", event.model_dump_json().encode())

    with caplog.at_level(logging.WARNING, logger="app.services.ingestor"):
        await publish(IN)
    assert [r.getMessage() for r in caplog.records] == [
        "gate event dropped, this gate sends photos"
    ]
    assert await rows(ParkingSession) == [] and await rows(Detection) == []
    await publish("gate-moto-in")
    assert [ps.entry_gate for ps in await rows(ParkingSession)] == ["gate-moto-in"]
