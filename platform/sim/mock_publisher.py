#!/usr/bin/env python3
"""Fake nodes for Phase 1 - doc 06 section 9.

Publishes real MQTT on the real topics, using the real sp_schemas models, so the
platform cannot tell the difference between this and hardware. That is the
point: the dashboard, the board, the session engine and the availability
aggregator all get exercised end to end before a single sensor is mounted.

What it simulates:

  * cars arriving and leaving, with the full entry handshake (capture, then card
    a few seconds later) and the exit handshake (capture, then card)
  * both sensing sources, independently, on their own cadence
  * deliberate disagreements between the two sources, including the "non-vehicle
    obstacle" case from doc 01 section 7 that the camera calls free and the
    ultrasonic calls occupied
  * node dropouts, so the UNKNOWN path and the board's stale banner are
    exercised rather than assumed

Everything it publishes carries sim=true. Every evaluation query filters that
out, which is what makes the Phase 6 DoD ("identical metrics with the simulator
running and stopped") true by construction.

    python sim/mock_publisher.py
"""

import asyncio
import json
import logging
import os
import random
import signal
import sys
from datetime import datetime, timezone

import aiomqtt
import httpx
from sp_schemas import topics
from sp_schemas.enums import ColorName, Direction, SlotState, VehicleType
from sp_schemas.ids import uuid7
from sp_schemas.mqtt import (
    CardEvent,
    GateEvent,
    NodeHealth,
    SensorReading,
    SensorReadings,
    SlotObservation,
    ZoneSlots,
)
from sp_schemas.plate import format_plate

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)-5s %(name)s %(message)s",
)
log = logging.getLogger("mock")

MQTT_HOST = os.environ.get("MQTT_HOST", "localhost")
MQTT_PORT = int(os.environ.get("MQTT_PORT", "1883"))
MQTT_USER = os.environ.get("MQTT_USERNAME", "simulator")
MQTT_PASS = os.environ.get("MQTT_PASSWORD", "")
API_URL = os.environ.get("INTERNAL_API_URL", "http://backend:8000")

ENTRY_GATE = "gate-in-01"
EXIT_GATE = "gate-out-01"
ZONE_NODE = "zone-a-node"
SONAR_NODE = "sonar-a"
NODES = [ENTRY_GATE, EXIT_GATE, ZONE_NODE, SONAR_NODE]

TICK_S = 3.0
KEEPALIVE_S = 60.0
#: Real nodes should use the same cadence: node_offline_after_s is sized to
#: tolerate three missed beats at this interval.
HEARTBEAT_S = 5.0
#: Mean seconds between arrivals. Fast enough that a demo shows something within
#: a minute, slow enough that the board is readable.
ARRIVAL_MEAN_S = 45.0
DWELL_MIN_S, DWELL_MAX_S = 90, 480
DISAGREE_P = 0.04
DROPOUT_EVERY_S = (240, 420)
DROPOUT_FOR_S = (40, 70)

rng = random.Random()

PROVINCES = ["51", "50", "59", "29", "30", "43", "60", "61", "72"]
SERIES = list("ABCDEFGHKLMNPSTVXZ")
TYPES = list(VehicleType)
COLORS = [
    (ColorName.WHITE, "#F2F4F7"), (ColorName.SILVER, "#B7BCC0"),
    (ColorName.BLACK, "#15181D"), (ColorName.GREY, "#6B7280"),
    (ColorName.BLUE, "#2563EB"), (ColorName.RED, "#DC2626"),
    (ColorName.BROWN_BEIGE, "#A47551"), (ColorName.GREEN, "#16A34A"),
]
CARDS = [f"04{i:02d}B7C1" for i in range(1, 21)]


def now() -> datetime:
    return datetime.now(timezone.utc)


def random_plate() -> str:
    return f"{rng.choice(PROVINCES)}{rng.choice(SERIES)}{rng.randint(10000, 99999)}"


class SlotSim:
    """One slot's physical truth, plus what each source currently believes."""

    def __init__(self, code: str, zone_id: int, sensor_index: int) -> None:
        self.code = code
        self.zone_id = zone_id
        self.sensor_index = sensor_index
        self.occupied = False
        #: Claimed by a car that is on its way but has not arrived yet. Without
        #: this, two cars entering within the same drive-in window are both
        #: assigned the same empty slot, which is not something a real lot does.
        self.reserved = False
        self.card_uid: str | None = None
        self.free_at: float | None = None
        #: A rubbish bin or a motorbike: reflects an echo, produces no vehicle
        #: mask. The camera says free, the ultrasonic says occupied, and neither
        #: is malfunctioning (doc 01 section 7).
        self.obstacle = False
        self.last_published: dict[str, SlotState] = {}
        self.last_published_at: dict[str, float] = {}

    def camera_reading(self) -> tuple[SlotState, float, float]:
        if self.occupied:
            fill = min(0.98, max(0.46, rng.gauss(0.75, 0.09)))
        else:
            fill = min(0.24, max(0.0, rng.gauss(0.05, 0.04)))
        state = SlotState.OCCUPIED if fill >= 0.45 else SlotState.FREE
        return state, round(fill, 3), round(rng.uniform(0.84, 0.99), 3)

    def sonar_reading(self) -> tuple[SlotState, int]:
        occupied = self.occupied or self.obstacle
        if rng.random() < DISAGREE_P:
            occupied = not occupied
        distance = rng.randint(700, 1400) if occupied else rng.randint(2100, 2600)
        return (SlotState.OCCUPIED if occupied else SlotState.FREE), distance


class Mock:
    def __init__(self, client: aiomqtt.Client, slots: list[SlotSim]) -> None:
        self.client = client
        self.slots = slots
        self.offline: set[str] = set()
        self.running = True
        #: One task per car currently driving through its journey. Held so a
        #: reconnect can cancel them; an orphaned one_car task keeps a slot
        #: reserved for a dwell time nobody is waiting out.
        self.in_flight: set[asyncio.Task] = set()

    async def publish(self, topic: str, model, qos: int = 1, retain: bool = False) -> None:
        await self.client.publish(
            topic, model.model_dump_json().encode("utf-8"), qos=qos, retain=retain
        )

    # --- heartbeats --------------------------------------------------------
    async def heartbeats(self) -> None:
        while self.running:
            for node_id in NODES:
                if node_id in self.offline:
                    continue
                await self.publish(
                    topics.node_health(node_id),
                    NodeHealth(
                        node_id=node_id, ts=now(), online=True, sim=True,
                        fw_version="1.2.0-sim",
                        cpu_pct=round(rng.uniform(18, 64), 1),
                        mem_pct=round(rng.uniform(35, 72), 1),
                        temp_c=round(rng.uniform(42, 63), 1),
                        rssi=rng.randint(-72, -44),
                        uptime_s=int(asyncio.get_running_loop().time()),
                    ),
                    retain=True,
                )
            await asyncio.sleep(HEARTBEAT_S)

    # --- slot sources ------------------------------------------------------
    async def zone_loop(self) -> None:
        """Camera source. Emits on change plus a keep-alive, never every tick -
        doc 06 section 4.3 is explicit that emitting every tick is the fastest
        way to make the database unmanageable."""
        while self.running:
            await asyncio.sleep(TICK_S)
            if ZONE_NODE in self.offline:
                continue
            clock = asyncio.get_running_loop().time()
            by_zone: dict[int, list[SlotObservation]] = {}

            for slot in self.slots:
                state, fill, confidence = slot.camera_reading()
                previous = slot.last_published.get("camera")
                age = clock - slot.last_published_at.get("camera", 0.0)
                if previous == state and age < KEEPALIVE_S:
                    continue
                slot.last_published["camera"] = state
                slot.last_published_at["camera"] = clock
                by_zone.setdefault(slot.zone_id, []).append(
                    SlotObservation(
                        slot_id=slot.code, state=state, fill_ratio=fill, confidence=confidence
                    )
                )

            for zone_id, observations in by_zone.items():
                await self.publish(
                    topics.zone_slots(zone_id),
                    ZoneSlots(
                        event_id=uuid7(), node_id=ZONE_NODE, ts=now(), sim=True,
                        inference_ms=rng.randint(950, 1400), slots=observations,
                    ),
                )

    async def sonar_loop(self) -> None:
        while self.running:
            await asyncio.sleep(TICK_S)
            if SONAR_NODE in self.offline:
                continue
            clock = asyncio.get_running_loop().time()
            readings: list[SensorReading] = []

            for slot in self.slots:
                state, distance = slot.sonar_reading()
                previous = slot.last_published.get("ultrasonic")
                age = clock - slot.last_published_at.get("ultrasonic", 0.0)
                if previous == state and age < KEEPALIVE_S:
                    continue
                slot.last_published["ultrasonic"] = state
                slot.last_published_at["ultrasonic"] = clock
                readings.append(
                    SensorReading(
                        slot_id=slot.code, sensor_index=slot.sensor_index,
                        distance_mm=distance, raw_state=state,
                    )
                )

            if readings:
                await self.publish(
                    topics.sensor_readings(SONAR_NODE),
                    SensorReadings(
                        event_id=uuid7(), node_id=SONAR_NODE, ts=now(),
                        sim=True, readings=readings,
                    ),
                    qos=0,
                )

    # --- traffic -----------------------------------------------------------
    async def traffic_loop(self) -> None:
        while self.running:
            await asyncio.sleep(rng.expovariate(1 / ARRIVAL_MEAN_S))
            if ENTRY_GATE in self.offline:
                continue
            free = [
                s for s in self.slots
                if not s.occupied and not s.obstacle and not s.reserved
            ]
            if not free:
                # A full lot is worth simulating: the capacity gate refuses entry
                # and the board turns red, which is a path that otherwise never
                # runs in a demo.
                log.info("lot full, skipping arrival")
                continue
            chosen = rng.choice(free)
            chosen.reserved = True
            task = asyncio.create_task(self.one_car(chosen))
            self.in_flight.add(task)
            task.add_done_callback(self.in_flight.discard)

    async def one_car(self, slot: SlotSim) -> None:
        plate = random_plate()
        vehicle_type = rng.choice(TYPES)
        color_name, color_hex = rng.choice(COLORS)
        card_uid = rng.choice(CARDS)
        # ~5 % of reads fail, and FR-1.5 says the barrier must still open.
        failed = rng.random() < 0.05

        await self.publish(
            topics.gate_event(ENTRY_GATE),
            GateEvent(
                event_id=uuid7(), node_id=ENTRY_GATE, ts=now(), sim=True,
                direction=Direction.ENTRY,
                plate_text=None if failed else format_plate(plate),
                plate_norm=None if failed else plate,
                plate_conf=round(rng.uniform(0.5, 0.78), 3) if failed
                else round(rng.uniform(0.85, 0.99), 3),
                plate_line_type="single",
                plate_bg_class="white",
                vehicle_type=vehicle_type,
                type_conf=round(rng.uniform(0.72, 0.98), 3),
                color_name=color_name, color_hex=color_hex,
                color_conf=round(rng.uniform(0.7, 0.95), 3),
                needs_review=failed,
            ),
        )
        log.info("entry capture %s plate=%s", slot.code, "UNKNOWN" if failed else plate)

        # The driver takes a few seconds to reach the card reader. This gap is
        # exactly why the session is created first and bound afterwards (AD-8).
        await asyncio.sleep(rng.uniform(3.0, 8.0))
        await self.publish(
            topics.gate_card(ENTRY_GATE),
            CardEvent(
                event_id=uuid7(), node_id=ENTRY_GATE, ts=now(), sim=True,
                card_uid=card_uid, direction=Direction.ENTRY,
            ),
        )

        # Then the drive to the slot: 10 m, plus manoeuvring.
        await asyncio.sleep(rng.uniform(8.0, 25.0))
        slot.occupied = True
        slot.reserved = False
        slot.card_uid = card_uid
        log.info("parked in %s", slot.code)

        await asyncio.sleep(rng.uniform(DWELL_MIN_S, DWELL_MAX_S))
        slot.occupied = False
        log.info("left %s", slot.code)

        await asyncio.sleep(rng.uniform(8.0, 20.0))
        if EXIT_GATE in self.offline:
            slot.card_uid = None
            return

        # A rare mismatch, so the review queue and the held barrier are visible.
        exit_plate = random_plate() if rng.random() < 0.03 else plate
        await self.publish(
            topics.gate_event(EXIT_GATE),
            GateEvent(
                event_id=uuid7(), node_id=EXIT_GATE, ts=now(), sim=True,
                direction=Direction.EXIT,
                plate_text=format_plate(exit_plate), plate_norm=exit_plate,
                plate_conf=round(rng.uniform(0.82, 0.99), 3),
                vehicle_type=vehicle_type, color_name=color_name, color_hex=color_hex,
            ),
        )
        await asyncio.sleep(rng.uniform(2.0, 5.0))
        await self.publish(
            topics.gate_card(EXIT_GATE),
            CardEvent(
                event_id=uuid7(), node_id=EXIT_GATE, ts=now(), sim=True,
                card_uid=card_uid, direction=Direction.EXIT,
            ),
        )
        slot.card_uid = None

    def reset_lot(self) -> None:
        """Drop every reservation after a reconnect.

        The cars that held them were cancelled mid-journey, so nothing will ever
        park in or vacate those slots. Physical truth stays as it was - the
        sensors keep reporting whatever is actually in each bay - but the
        arrival scheduler can use the lot again.
        """
        released = 0
        for slot in self.slots:
            if slot.reserved and not slot.occupied:
                slot.reserved = False
                released += 1
        if released:
            log.info("released %d stale slot reservations after reconnect", released)

    # --- fault injection ---------------------------------------------------
    async def dropout_loop(self) -> None:
        """Take a node offline now and then, via a genuine LWT-shaped message.

        Without this the UNKNOWN path is never exercised, and "the board degrades
        honestly" stays an untested claim.
        """
        while self.running:
            await asyncio.sleep(rng.uniform(*DROPOUT_EVERY_S))
            node_id = rng.choice([ZONE_NODE, SONAR_NODE])
            duration = rng.uniform(*DROPOUT_FOR_S)
            log.warning("simulating dropout of %s for %.0f s", node_id, duration)
            self.offline.add(node_id)
            await self.publish(
                topics.node_health(node_id), NodeHealth(online=False), retain=True
            )
            await asyncio.sleep(duration)
            self.offline.discard(node_id)
            for slot in self.slots:
                slot.last_published.clear()
            log.info("node %s back online", node_id)

    async def obstacle_loop(self) -> None:
        """Put a non-vehicle obstacle in an empty slot occasionally."""
        while self.running:
            await asyncio.sleep(rng.uniform(300, 600))
            free = [
                s for s in self.slots
                if not s.occupied and not s.obstacle and not s.reserved
            ]
            if not free:
                continue
            slot = rng.choice(free)
            slot.obstacle = True
            log.warning("obstacle placed in %s (camera: free, sonar: occupied)", slot.code)
            await asyncio.sleep(rng.uniform(120, 300))
            slot.obstacle = False


async def discover_slots() -> list[SlotSim]:
    """Ask the platform which slots exist.

    Slot codes are operator-assigned, so the simulator reads them rather than
    inventing them - publishing an observation for a slot nobody created would
    just fill the log with warnings.
    """
    async with httpx.AsyncClient(timeout=5.0) as client:
        for attempt in range(60):
            try:
                response = await client.get(f"{API_URL}/api/public/availability")
                response.raise_for_status()
                codes = [s["code"] for s in response.json().get("slots", [])]
                if codes:
                    log.info("discovered %d slots: %s", len(codes), ", ".join(codes))
                    return [
                        # Zone 1 holds the A row, zone 2 the B row, matching
                        # scripts/seed.py and the topic ACL.
                        SlotSim(code, 1 if code.startswith("A") else 2, index)
                        for index, code in enumerate(sorted(codes))
                    ]
                log.info("no slots yet (attempt %d); is the seed script run?", attempt + 1)
            except Exception as exc:
                log.info("waiting for backend (%s)", exc)
            await asyncio.sleep(2)
    log.error("no slots found; run: docker compose exec backend python -m scripts.seed")
    return []


async def main() -> int:
    slots = await discover_slots()
    if not slots:
        return 1

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:
            pass  # Windows

    # A real LWT for the simulator's own connection, so an abrupt kill of this
    # process looks to the platform exactly like a node losing power.
    will = aiomqtt.Will(
        topic=topics.node_health(ZONE_NODE),
        payload=json.dumps({"online": False}).encode(),
        qos=1,
        retain=True,
    )

    while not stop.is_set():
        mock = None
        tasks: list[asyncio.Task] = []
        try:
            async with aiomqtt.Client(
                hostname=MQTT_HOST, port=MQTT_PORT,
                username=MQTT_USER or None, password=MQTT_PASS or None,
                identifier="spl-mock-publisher", will=will,
            ) as client:
                log.info("connected to %s:%s as %s", MQTT_HOST, MQTT_PORT, MQTT_USER)
                mock = Mock(client, slots)
                tasks = [
                    asyncio.create_task(mock.heartbeats()),
                    asyncio.create_task(mock.zone_loop()),
                    asyncio.create_task(mock.sonar_loop()),
                    asyncio.create_task(mock.traffic_loop()),
                    asyncio.create_task(mock.dropout_loop()),
                    asyncio.create_task(mock.obstacle_loop()),
                ]
                await stop.wait()
        except aiomqtt.MqttError as exc:
            log.warning("broker connection lost (%s), retrying in 5 s", exc)
        finally:
            # In the finally, not after stop.wait(): a broker restart raises
            # MqttError and used to skip the cleanup entirely, leaving the loops
            # and every in-flight one_car task running against a dead client.
            # Each of those still held a slot reservation, so after a few
            # reconnects every slot looked taken and the simulator sat there
            # reporting "lot full" forever.
            if mock is not None:
                mock.running = False
                tasks.extend(mock.in_flight)
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                mock.reset_lot()

        if not stop.is_set():
            await asyncio.sleep(5)

    log.info("mock publisher stopped")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
