"""Helpers the in-process database tests share: lanes, tags, captures, taps,
users, the API client, a gate camera's photos and the wait of a race, against
spl_pytest (tests/conftest.py, whose `events` fixture records the engine's admin
events)."""

import asyncio
import io
from datetime import UTC, datetime
from uuid import UUID

import httpx
from PIL import Image
from sp_schemas import (
    CardEvent,
    CardKind,
    CardStatus,
    ColorName,
    DetectionOrigin,
    Direction,
    GateEvent,
    NodeKind,
    SessionStatus,
    UserRole,
    VehicleClass,
    VehicleType,
    uuid7,
)
from sp_schemas.plate import format_plate
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token
from app.db import WorkerSessionLocal
from app.main import app
from app.models import Alert, Card, Node, ParkingSession, Slot, User, Vehicle, Zone
from app.services import gate_capture, session_engine

from .recognition_fixtures import analysis, plate_analysis, vehicle_analysis

MOTO, CAR = VehicleClass.MOTORBIKE, VehicleClass.CAR
ROOMY = {
    "free": 20,
    "classes": [
        {"vehicle_class": "motorbike", "free": 10},
        {"vehicle_class": "car", "free": 10},
    ],
}
LANES = (
    ("gate-moto-in", "entry", "motorbike"),
    ("gate-moto-out", "exit", "motorbike"),
    ("gate-car-in", "entry", "car"),
    ("gate-car-out", "exit", "car"),
)


def data(events: list[dict], kind: str) -> list[dict]:
    """The payloads of every event of one type."""
    return [event["data"] for event in events if event["type"] == kind]


async def add_lanes(**config) -> None:
    """The four gates. `config` is added to the config of each."""
    async with WorkerSessionLocal() as db:
        for gate, direction, accepts in LANES:
            db.add(
                Node(
                    id=gate, kind=NodeKind.GATE, label=gate,
                    config={"direction": direction, "accepts": accepts, **config},
                )
            )
        await db.commit()


async def add_tag(uid: str, plate: str, vehicle_class: VehicleClass) -> None:
    """A registered tag bound to its vehicle, as the cards API leaves one."""
    async with WorkerSessionLocal() as db:
        vehicle = Vehicle(
            plate_norm=plate, plate_text=format_plate(plate), vehicle_class=vehicle_class
        )
        db.add(vehicle)
        await db.flush()
        db.add(Card(uid=uid, kind=CardKind.REGISTERED, vehicle_id=vehicle.id))
        await db.commit()


async def capture(
    gate: str,
    direction: Direction,
    plate: str | None,
    reported=None,
    *,
    issues=None,
    conf: float | None = ...,
    sim: bool = True,
    origin: DetectionOrigin = DetectionOrigin.CAMERA,
    recognition_id: int | None = None,
    image_ref: str | None = None,
    vehicle_type: VehicleType | None = None,
    color: ColorName | None = None,
) -> int | None:
    """A gate capture; `conf` defaults to 0.95 with a plate. Returns the new session id at an
    entry, else None."""
    if conf is ...:
        conf = 0.95 if plate else None
    event = GateEvent(
        event_id=uuid7(), node_id=gate, ts=datetime.now(UTC), sim=sim,
        direction=direction, plate_norm=plate, plate_text=plate,
        plate_conf=conf, vehicle_class=reported, plate_issues=issues, image_ref=image_ref,
        vehicle_type=vehicle_type, color_name=color,
    )
    async with WorkerSessionLocal() as db:
        return await session_engine.on_gate_event(
            db, event, ROOMY, origin=origin, recognition_id=recognition_id
        )


async def tap(
    gate: str, direction: Direction, uid: str, snapshot: dict | None = None
) -> None:
    """A card tap, its capacity checked against `snapshot` (ROOMY when None)."""
    event = CardEvent(
        event_id=uuid7(), node_id=gate, ts=datetime.now(UTC), sim=True,
        card_uid=uid, direction=direction,
    )
    async with WorkerSessionLocal() as db:
        await session_engine.on_card_event(db, event, ROOMY if snapshot is None else snapshot)


async def open_session(uid: str) -> ParkingSession | None:
    async with WorkerSessionLocal() as db:
        query = select(ParkingSession).where(
            ParkingSession.card_uid == uid, ParkingSession.status == SessionStatus.OPEN
        )
        return (await db.execute(query)).scalars().first()


async def alert_count() -> int:
    async with WorkerSessionLocal() as db:
        return (await db.execute(select(func.count()).select_from(Alert))).scalar_one()


async def card_status(uid: str) -> CardStatus:
    async with WorkerSessionLocal() as db:
        return (await db.get(Card, uid)).status


async def auth_headers(role: UserRole = UserRole.OPERATOR) -> dict[str, str]:
    """A bearer token for a real user row of this role, named after the role:
    current_user looks the row up."""
    async with WorkerSessionLocal() as db:
        user = User(username=role.value, password_hash="x", role=role)
        db.add(user)
        await db.commit()
        token = create_access_token(user.id, user.username, user.role)
    return {"Authorization": f"Bearer {token}"}


def api() -> httpx.AsyncClient:
    """The whole app, in process. httpx's ASGI transport sends no lifespan
    events, so MQTT and the scheduler never start."""
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def add_node(node_id: str, kind: NodeKind = NodeKind.ZONE, **fields) -> None:
    """A node row, labelled with its id; `fields` sets any other column."""
    async with WorkerSessionLocal() as db:
        db.add(Node(id=node_id, kind=kind, label=node_id, **fields))
        await db.commit()


async def node_row(node_id: str) -> Node | None:
    async with WorkerSessionLocal() as db:
        return await db.get(Node, node_id)


async def add_zone(name: str, node_id: str | None = None, accepts: VehicleClass = MOTO) -> int:
    """A zone row; its id."""
    async with WorkerSessionLocal() as db:
        zone = Zone(name=name, node_id=node_id, accepts=accepts)
        db.add(zone)
        await db.commit()
        return zone.id


async def add_slot(
    zone_id: int,
    code: str,
    sonar_node_id: str | None = None,
    *,
    active: bool = True,
    accepts: VehicleClass = MOTO,
) -> int:
    """A slot row; its id."""
    async with WorkerSessionLocal() as db:
        slot = Slot(
            zone_id=zone_id, code=code, sonar_node_id=sonar_node_id, is_active=active,
            accepts=accepts,
        )
        db.add(slot)
        await db.commit()
        return slot.id


# --- a gate camera's photo (plan 5b) ------------------------------------------------------------


#: The two gates of the cars.
IN, OUT = "gate-car-in", "gate-car-out"


def png_bytes() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (64, 48), (10, 120, 200)).save(buffer, "JPEG")
    return buffer.getvalue()


class Recognizer:
    """Stands in for the recognizer: what it was asked, and what it answers when it may."""

    def __init__(self) -> None:
        self.limits: list[float | None] = []
        self.result = analysis()
        self.error: Exception | None = None
        self.may_answer = asyncio.Event()
        self.may_answer.set()

    async def analyze(self, jpeg: bytes, filename: str, timeout_s: float | None = None):
        self.limits.append(timeout_s)
        await self.may_answer.wait()
        if self.error is not None:
            raise self.error
        return self.result

    async def asked(self, times: int = 1) -> None:
        """Wait until this many photos are with the recognizer."""
        async with asyncio.timeout(5):
            while len(self.limits) < times:
                await asyncio.sleep(0.01)


def show(recognizer: Recognizer, plate: str, **read) -> None:
    """From now on the photos show a car with this plate; `read` overrides how it was read."""
    plates = [plate_analysis(raw=plate, norm=plate, display=plate, **read)]
    recognizer.result = analysis(vehicles=[vehicle_analysis(plates=plates)])


def bearer(gate: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {gate_capture.gate_token(gate)}"}


async def post(gate: str = IN, headers: dict[str, str] | None = None, **body) -> httpx.Response:
    """Any request to the route, with the gate's own token unless `headers` are given."""
    async with api() as client:
        return await client.post(
            f"/api/internal/gates/{gate}/captures",
            headers=bearer(gate) if headers is None else headers,
            **body,
        )


async def photo(
    gate: str = IN, event_id: UUID | None = None, data: bytes | None = None, **fields
) -> httpx.Response:
    """A photo as a gate sends it; `fields` are further form fields."""
    return await post(
        gate,
        data={"event_id": str(event_id or uuid7()), **fields},
        files={"image": ("photo.jpg", png_bytes() if data is None else data, "image/jpeg")},
    )


async def accepted(gate: str = IN, event_id: UUID | None = None, **fields) -> dict:
    response = await photo(gate, event_id, **fields)
    assert response.status_code == 200, response.text
    return response.json()


async def rows(model, *where) -> list:
    async with WorkerSessionLocal() as db:
        return list((await db.execute(select(model).where(*where))).scalars())


async def configure(gate: str, **values) -> None:
    async with WorkerSessionLocal() as db:
        await db.execute(update(Node).where(Node.id == gate).values(**values))
        await db.commit()


# --- races on separate connections --------------------------------------------------------------

#: How long the path under test may take to reach the holder's lock.
BLOCKED_DEADLINE_S = 10.0


async def backend_pid(db: AsyncSession) -> int:
    return (await db.execute(text("SELECT pg_backend_pid()"))).scalar_one()


async def wait_until_blocked_by(holder_pid: int) -> None:
    """Return once another backend waits for a lock the holder has.

    pg_locks is read live, not from a per-transaction snapshot as
    pg_stat_activity is; the watcher still ends its transaction after each look.
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + BLOCKED_DEADLINE_S
    async with WorkerSessionLocal() as watcher:
        while True:
            waiting = (
                await watcher.execute(
                    text(
                        "SELECT count(*) FROM pg_locks "
                        "WHERE NOT granted AND :holder = ANY(pg_blocking_pids(pid))"
                    ),
                    {"holder": holder_pid},
                )
            ).scalar_one()
            await watcher.rollback()
            if waiting:
                return
            if loop.time() > deadline:
                raise AssertionError("the path under test never waited for the holder's lock")
            await asyncio.sleep(0.02)
