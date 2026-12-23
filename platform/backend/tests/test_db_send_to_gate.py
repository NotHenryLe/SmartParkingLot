"""Sending a stored recognition to a gate as a camera capture (plan 4d Task 7, R10), against
spl_pytest. The recognizer is stubbed; recognitions are stored through the upload endpoint."""

import base64
import shutil
import struct
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sp_schemas import (
    ColorName,
    Direction,
    ExitHoldReason,
    GateAction,
    NodeKind,
    SessionStatus,
    UserRole,
    VehicleType,
)
from sp_schemas.enums import AppearanceVerdict, DetectionOrigin
from sqlalchemy import select, update

from app.config import settings
from app.db import WorkerSessionLocal
from app.models import AuditLog, Node, ParkingSession, Recognition
from app.models.timeseries import Detection
from app.services import ingestor, session_engine

from .db_helpers import ROOMY, add_lanes, add_node, api, auth_headers, capture
from .recognition_fixtures import analysis, vehicle_analysis
from .test_db_recognitions_api import stub_analyze, upload

pytestmark = pytest.mark.db

IN, OUT = "gate-car-in", "gate-car-out"
REFUSAL = "Stop the simulation before sending uploads to this gate"


@pytest.fixture(autouse=True)
def no_stored_files():
    shutil.rmtree(Path(settings.media_dir) / "recognitions", ignore_errors=True)
    yield
    shutil.rmtree(Path(settings.media_dir) / "recognitions", ignore_errors=True)


@pytest.fixture(autouse=True)
def roomy_lot(monkeypatch):
    """An empty test database has no bays, which the capacity check reads as a full lot."""

    async def snapshot(_session):
        return ROOMY

    monkeypatch.setattr(ingestor, "availability_snapshot", snapshot)


@pytest.fixture
def commands(events, monkeypatch) -> list[tuple]:
    """The gate commands the engine sends, recorded (`events` drops them otherwise)."""
    sent: list[tuple] = []

    async def record(gate_id, action, reason, session_id=None) -> None:
        sent.append((gate_id, action, reason, session_id))

    monkeypatch.setattr(session_engine, "send_gate_command", record)
    return sent


async def audits() -> list[AuditLog]:
    async with WorkerSessionLocal() as db:
        query = select(AuditLog).where(AuditLog.action == "recognition.send_to_gate")
        return list((await db.execute(query.order_by(AuditLog.id))).scalars())


def vector() -> str:
    return base64.b64encode(struct.pack("<768f", *([0.5] * 768))).decode()


async def stored(monkeypatch, result=None, headers=None) -> int:
    """Store one recognition through the upload endpoint; its id."""
    stub_analyze(monkeypatch, result)
    async with api() as client:
        response = await upload(client, headers or await auth_headers())
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def send(recognition_id: int, gate: str, card_uid: str | None = None, headers=None):
    body = {"gate_id": gate, **({"card_uid": card_uid} if card_uid else {})}
    async with api() as client:
        return await client.post(
            f"/api/v1/recognitions/{recognition_id}/send-to-gate",
            json=body,
            headers=headers or await auth_headers(),
        )


async def detections_of(gate: str) -> list:
    async with WorkerSessionLocal() as db:
        query = select(Detection).where(Detection.gate_id == gate).order_by(Detection.ts)
        return list((await db.execute(query)).scalars())


async def session_row(session_id: int) -> ParkingSession:
    async with WorkerSessionLocal() as db:
        return await db.get(ParkingSession, session_id)


async def test_db_send_entry_without_card_waits(fresh_db, monkeypatch):
    await add_lanes()
    headers = await auth_headers()
    rid = await stored(monkeypatch, headers=headers)
    response = await send(rid, IN, headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["direction"] == "entry"
    assert body["status"] == "pending"
    assert body["held"] is False and body["hold_reason"] is None
    assert body["message"] == "Entry recorded; the session waits for a card."
    async with WorkerSessionLocal() as db:
        row = await db.get(Recognition, rid)
        assert (row.sent_gate_id, row.sent_direction) == (IN, "entry")
        assert str(row.sent_event_id) == body["event_id"]
        assert row.sent_session_id == body["session_id"]


async def test_db_send_entry_with_card_opens(fresh_db, commands, monkeypatch):
    await add_lanes()
    headers = await auth_headers()
    rid = await stored(monkeypatch, headers=headers)
    response = await send(rid, IN, "UP-1", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "open"
    assert body["message"] == f"Session {body['session_id']} is open."
    ps = await session_row(body["session_id"])
    assert ps.sim is True and ps.plate_in == "51K12345"
    [det] = await detections_of(IN)
    assert det.origin is DetectionOrigin.UPLOAD and det.recognition_id == rid
    assert det.sim is True
    sid = body["session_id"]
    assert commands == [(IN, GateAction.OPEN, "session_opened", sid)]
    # The session API links the upload (I1): the review queue and the sheet fetch its image.
    async with api() as client:
        detail = await client.get(f"/api/v1/sessions/{sid}", headers=headers)
    assert detail.status_code == 200, detail.text
    assert (detail.json()["recognition_in_id"], detail.json()["recognition_out_id"]) == (rid, None)
    [entry] = await audits()
    assert entry.detail == {
        "gate_id": IN,
        "direction": "entry",
        "card_uid": "UP-1",
        "event_id": body["event_id"],
        "session_id": sid,
    }


async def test_db_send_exit_with_card_closes_and_compares_appearance(
    fresh_db, commands, monkeypatch
):
    await add_lanes()
    headers = await auth_headers()
    result = analysis(vehicles=[vehicle_analysis(embedding_b64=vector())])
    rid = await stored(monkeypatch, result, headers)
    opened = (await send(rid, IN, "UP-2", headers)).json()
    closed = await send(rid, OUT, "UP-2", headers)
    assert closed.status_code == 200, closed.text
    body = closed.json()
    assert body["session_id"] == opened["session_id"]
    assert body["status"] == "closed" and body["held"] is False
    assert body["message"] == f"Session {body['session_id']} closed."
    ps = await session_row(body["session_id"])
    assert ps.appearance_verdict is AppearanceVerdict.MATCH
    sid = body["session_id"]
    assert commands == [
        (IN, GateAction.OPEN, "session_opened", sid),
        (OUT, GateAction.OPEN, "session_closed", sid),
    ]
    async with api() as client:
        detail = await client.get(f"/api/v1/sessions/{sid}", headers=headers)
    assert (detail.json()["recognition_in_id"], detail.json()["recognition_out_id"]) == (rid, rid)


async def test_db_send_a_different_vehicle_at_the_exit_holds(fresh_db, commands, monkeypatch):
    await add_lanes()
    headers = await auth_headers()
    white = analysis(vehicles=[vehicle_analysis()])
    other = analysis(
        vehicles=[vehicle_analysis(color=ColorName.BLACK, vehicle_type=VehicleType.PICKUP)]
    )
    # Both reach the recognizer with a vector: without one there is no similarity to judge.
    for result in (white, other):
        result.vehicles[0].embedding_b64 = vector()
    entry = await stored(monkeypatch, white, headers)
    leaving = await stored(monkeypatch, other, headers)
    await send(entry, IN, "UP-4", headers)
    held = await send(leaving, OUT, "UP-4", headers)
    assert held.status_code == 200, held.text
    body = held.json()
    assert body["held"] is True and body["hold_reason"] == "appearance_mismatch"
    assert body["message"] == "Barrier held: the vehicles look different."


async def test_db_send_a_plate_already_inside_holds(fresh_db, commands, monkeypatch):
    await add_lanes()
    headers = await auth_headers()
    rid = await stored(monkeypatch, None, headers)
    for uid in ("UP-5", "UP-6"):
        await send(rid, IN, uid, headers)
    held = await send(rid, OUT, "UP-5", headers)
    assert held.status_code == 200, held.text
    body = held.json()
    assert body["held"] is True and body["hold_reason"] == "duplicate_plate"
    assert body["message"] == "Barrier held: another vehicle is inside on this plate."


async def test_db_send_unreadable_entry_then_exit_holds(fresh_db, commands, monkeypatch):
    await add_lanes()
    headers = await auth_headers()
    no_plate = analysis(vehicles=[vehicle_analysis(plates=[])])
    unreadable = await stored(monkeypatch, no_plate, headers)
    readable = await stored(monkeypatch, None, headers)
    opened = (await send(unreadable, IN, "UP-3", headers)).json()
    assert opened["status"] == "open"
    [entry_det] = await detections_of(IN)
    assert entry_det.plate_issues == ["no_plate"]
    held = await send(readable, OUT, "UP-3", headers)
    assert held.status_code == 200, held.text
    body = held.json()
    assert body["held"] is True and body["hold_reason"] == "plate_unreadable"
    assert body["status"] == "open"
    assert body["message"] == "Barrier held: plate unreadable."
    ps = await session_row(opened["session_id"])
    assert ps.exit_hold_reason is ExitHoldReason.PLATE_UNREADABLE
    assert ps.status is SessionStatus.OPEN
    assert [c for c in commands if c[0] == OUT] == []  # the barrier stayed shut


async def test_db_send_refused_at_simulator_gate(fresh_db, commands, monkeypatch):
    await add_lanes()
    headers = await auth_headers()
    rid = await stored(monkeypatch, headers=headers)

    # An upload's own detection never makes a gate simulator-driven.
    assert (await send(rid, IN, headers=headers)).status_code == 200
    assert (await send(rid, IN, headers=headers)).status_code == 200

    # A recent simulated camera detection does.
    await capture(OUT, Direction.EXIT, "59X112345")
    refused = await send(rid, OUT, headers=headers)
    assert refused.status_code == 409
    assert refused.json()["detail"] == REFUSAL
    assert len(await detections_of(OUT)) == 1

    # So does an online node running simulator firmware.
    async with WorkerSessionLocal() as db:
        await db.execute(
            update(Node).where(Node.id == "gate-moto-in").values(online=True, fw_version="2.0-sim")
        )
        await db.execute(
            update(Node)
            .where(Node.id == "gate-moto-out")
            .values(online=True, fw_version="unity-sim-1")
        )
        await db.commit()
    for gate in ("gate-moto-in", "gate-moto-out"):
        response = await send(rid, gate, headers=headers)
        assert (response.status_code, response.json()["detail"]) == (409, REFUSAL)
    async with WorkerSessionLocal() as db:
        await db.execute(update(Node).where(Node.id == "gate-moto-in").values(online=False))
        await db.commit()
    assert (await send(rid, "gate-moto-in", headers=headers)).status_code == 200
    assert commands == []  # no send had a card, and no 409 sent a command
    assert len(await audits()) == 3  # the three sends that went through; no 409 is audited


async def test_db_send_exit_without_open_session(fresh_db, commands, monkeypatch):
    await add_lanes()
    headers = await auth_headers()
    rid = await stored(monkeypatch, headers=headers)
    response = await send(rid, OUT, "NOBODY", headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["session_id"] is None and body["status"] is None
    assert body["held"] is False
    assert body["message"] == "No open session for card NOBODY."
    [det] = await detections_of(OUT)  # the capture is recorded all the same
    assert det.origin is DetectionOrigin.UPLOAD
    assert det.recognition_id == rid and det.session_id is None
    assert commands == []

    plain = await send(rid, OUT, headers=headers)
    assert plain.json()["message"] == "Exit recorded; waiting for a card tap."


async def test_db_send_unknown_recognition_gate_and_direction(fresh_db, monkeypatch):
    await add_lanes()
    headers = await auth_headers()
    rid = await stored(monkeypatch, headers=headers)
    assert (await send(rid + 99, IN, headers=headers)).status_code == 404
    assert (await send(rid, "no-such-gate", headers=headers)).status_code == 404
    async with WorkerSessionLocal() as db:
        await db.execute(update(Node).where(Node.id == IN).values(config={"accepts": "car"}))
        await db.commit()
    assert (await send(rid, IN, headers=headers)).status_code == 422


async def test_db_send_to_retired_or_non_gate_node_is_404(fresh_db, monkeypatch):
    await add_lanes()
    await add_node("zone-x", NodeKind.ZONE, config={"direction": "entry"})
    headers = await auth_headers()
    rid = await stored(monkeypatch, headers=headers)
    assert (await send(rid, "zone-x", headers=headers)).status_code == 404
    async with WorkerSessionLocal() as db:
        await db.execute(update(Node).where(Node.id == IN).values(retired_at=datetime.now(UTC)))
        await db.commit()
    assert (await send(rid, IN, headers=headers)).status_code == 404


async def test_db_send_entry_at_full_lane_says_so(fresh_db, commands, monkeypatch):
    await add_lanes()
    headers = await auth_headers()
    rid = await stored(monkeypatch, headers=headers)

    async def car_lane_full(_session):
        return {
            "free": 10,
            "classes": [
                {"vehicle_class": "motorbike", "free": 10},
                {"vehicle_class": "car", "free": 0},
            ],
        }

    monkeypatch.setattr(ingestor, "availability_snapshot", car_lane_full)
    response = await send(rid, IN, headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "abandoned"
    assert body["message"] == (
        f"Entry refused: the car lane is full; session {body['session_id']} is abandoned."
    )
    assert commands == []


async def test_db_send_duplicate_card_is_not_accepted(fresh_db, commands, monkeypatch):
    await add_lanes()
    headers = await auth_headers()
    rid = await stored(monkeypatch, headers=headers)
    first = (await send(rid, IN, "UP-D", headers)).json()
    assert first["status"] == "open"
    second = (await send(rid, IN, "UP-D", headers)).json()
    assert second["session_id"] != first["session_id"]
    assert second["message"] == (
        f"Card UP-D was not accepted; session {second['session_id']} is pending."
    )
    assert commands == [(IN, GateAction.OPEN, "session_opened", first["session_id"])]


async def test_db_viewer_cannot_send(fresh_db, monkeypatch):
    await add_lanes()
    rid = await stored(monkeypatch)
    viewer = await auth_headers(UserRole.VIEWER)
    assert (await send(rid, IN, headers=viewer)).status_code == 403
