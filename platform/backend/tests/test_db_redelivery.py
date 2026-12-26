"""An event the broker delivers again (NFR-5). The backend acknowledges a message once it has
handled it, so one it was handling when it stopped comes a second time. It must then be handled,
and an event that was handled must not be handled twice. While the database is away nothing can be
handled, so the event goes back to the broker instead of into the log."""

from datetime import UTC, datetime

import pytest
from sp_schemas import GateEvent, SlotState, Source, uuid7
from sp_schemas.mqtt import SensorReading, SensorReadings, SlotObservation, ZoneSlots
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core import bus
from app.core.mqtt import TryAgainLater
from app.db import WorkerSessionLocal
from app.models import ParkingSession, SlotEvent
from app.services import availability, ingestor, session_engine, slot_state

from .db_helpers import ROOMY, add_lanes, add_slot, add_zone

pytestmark = pytest.mark.db

BAY = "M9-01"


class Redis:
    """The two commands the duplicate check uses. Everything else fails, as with no Redis."""

    def __init__(self) -> None:
        self.keys: set[str] = set()

    async def set(self, key, _value, nx=False, ex=None):
        if nx and key in self.keys:
            return None
        self.keys.add(key)
        return True

    async def exists(self, key):
        return int(key in self.keys)


class PowerCut(BaseException):
    """The process ends here: nothing after this line runs."""


@pytest.fixture(autouse=True)
def redis(monkeypatch) -> None:
    store = Redis()
    monkeypatch.setattr(bus, "get_redis", lambda: store)


def camera() -> tuple[str, bytes]:
    message = ZoneSlots(
        event_id=uuid7(), node_id="zone-m-9", ts=datetime.now(UTC), source=Source.CAMERA,
        slots=[SlotObservation(slot_id=BAY, state=SlotState.OCCUPIED, fill_ratio=0.8)],
    )
    return "spl/v1/zone/9/slots", message.model_dump_json().encode()


def ultrasound() -> tuple[str, bytes]:
    message = SensorReadings(
        event_id=uuid7(), node_id="sonar-m9", ts=datetime.now(UTC),
        readings=[
            SensorReading(
                slot_id=BAY, sensor_index=0, distance_mm=900, raw_state=SlotState.OCCUPIED
            )
        ],
    )
    return "spl/v1/sensor/sonar-m9/readings", message.model_dump_json().encode()


async def stored(table) -> int:
    async with WorkerSessionLocal() as db:
        return (await db.execute(select(func.count()).select_from(table))).scalar_one()


@pytest.mark.parametrize("message", [camera, ultrasound])
async def test_a_reading_cut_short_is_handled_when_it_comes_again(fresh_db, monkeypatch, message):
    await add_slot(await add_zone("M9"), BAY)
    topic, payload = message()
    with monkeypatch.context() as cut:
        async def power_cut(*_args, **_kwargs):
            raise PowerCut

        cut.setattr(slot_state, "apply_observation", power_cut)
        with pytest.raises(PowerCut):
            await ingestor.handle(topic, payload)
    assert await stored(SlotEvent) == 0

    await ingestor.handle(topic, payload)
    assert await stored(SlotEvent) == 1


@pytest.mark.parametrize("message", [camera, ultrasound])
async def test_a_handled_reading_is_not_handled_twice(fresh_db, monkeypatch, message):
    await add_slot(await add_zone("M9"), BAY)
    topic, payload = message()
    await ingestor.handle(topic, payload)

    refreshed = []

    async def refresh(*_args, **_kwargs):
        refreshed.append(1)

    monkeypatch.setattr(availability, "refresh", refresh)
    await ingestor.handle(topic, payload)
    assert refreshed == []


@pytest.mark.parametrize("message", [camera, ultrasound])
async def test_a_reading_waits_for_a_database_that_is_away(fresh_db, monkeypatch, message):
    await add_slot(await add_zone("M9"), BAY)
    topic, payload = message()
    nobody_there = create_async_engine(
        "postgresql+asyncpg://nobody:nothing@127.0.0.1:1/nowhere", poolclass=NullPool
    )
    with monkeypatch.context() as away:
        away.setattr(ingestor, "WorkerSessionLocal", async_sessionmaker(nobody_there))
        with pytest.raises(TryAgainLater):
            await ingestor.handle(topic, payload)

    await ingestor.handle(topic, payload)
    assert await stored(SlotEvent) == 1


async def test_a_reading_waits_for_a_database_that_stops_while_it_is_stored(fresh_db, monkeypatch):
    await add_slot(await add_zone("M9"), BAY)
    topic, payload = camera()
    with monkeypatch.context() as cut:
        async def database_stops(session, *_args, **_kwargs):
            pid = await session.scalar(select(func.pg_backend_pid()))
            async with WorkerSessionLocal() as other:
                await other.execute(select(func.pg_terminate_backend(pid)))
            await session.execute(select(1))

        cut.setattr(slot_state, "apply_observation", database_stops)
        with pytest.raises(TryAgainLater):
            await ingestor.handle(topic, payload)
    assert await stored(SlotEvent) == 0

    await ingestor.handle(topic, payload)
    assert await stored(SlotEvent) == 1


async def test_a_reading_with_another_fault_is_logged_and_left(fresh_db, monkeypatch, caplog):
    await add_slot(await add_zone("M9"), BAY)
    topic, payload = camera()

    async def broken(*_args, **_kwargs):
        raise ValueError("a fault of our own")

    monkeypatch.setattr(slot_state, "apply_observation", broken)
    await ingestor.handle(topic, payload)
    assert "ingest failed" in [r.getMessage() for r in caplog.records]


async def test_a_vehicle_cut_short_at_the_gate_gets_its_session_when_it_comes_again(
    fresh_db, monkeypatch
):
    await add_lanes()

    async def roomy(_session):
        return ROOMY

    monkeypatch.setattr(ingestor, "availability_snapshot", roomy)
    event = GateEvent(
        event_id=uuid7(), node_id="gate-moto-in", ts=datetime.now(UTC), direction="entry",
        plate_text="59-X1 123.45", plate_norm="59X112345", plate_conf=0.97,
    )
    topic, payload = "spl/v1/gate/gate-moto-in/event", event.model_dump_json().encode()
    with monkeypatch.context() as cut:
        async def power_cut(*_args, **_kwargs):
            raise PowerCut

        cut.setattr(session_engine, "on_gate_event", power_cut)
        with pytest.raises(PowerCut):
            await ingestor.handle(topic, payload)
    assert await stored(ParkingSession) == 0

    for _ in range(2):
        await ingestor.handle(topic, payload)
    assert await stored(ParkingSession) == 1
