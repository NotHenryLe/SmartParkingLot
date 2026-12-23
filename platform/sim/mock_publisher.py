#!/usr/bin/env python3
"""Fake nodes for the 60-bay lot - plan 2a (spec 2026-09-15 section 5), with plan
2b's gate journeys (spec 2026-09-17 section 6).

Publishes real MQTT on the real topics, with the real sp_schemas models and the
15 real node ids, so the platform cannot tell the difference between this and
hardware:

  * vehicles on journeys through the four lanes: a capture, a card tap, the
    barrier command the backend answers with, a bay, and the way out. The
    decisions are journeys.py's, which is pure; this file publishes them
  * both sensing sources, independently: each zone camera node publishes its
    zones' slots, each sonar node its ten readings
  * deliberate disagreements, non-vehicle obstacles and node dropouts, so the
    UNKNOWN path is exercised rather than assumed
  * retained heartbeats for every gate, zone and sonar node, and a retained
    barrier status for every gate, as the MQTT contract specifies for real nodes

Nothing here types a node id, a slot code or a plate: the topology comes from
nodes.yaml (scripts.gen_nodes) and lot_geometry.py (scripts.lot_geometry), and
the registered fleet from scripts.demo_fleet, which is why the compose service
runs this with PYTHONPATH=/app. Every heartbeat, observation, capture, tap and
barrier status carries sim=true, so every evaluation query filters it out; a
dropout publishes the bare LWT payload {"online": false}, exactly what the
broker would send.

The lot starts empty: only journeys park vehicles, so open sessions, occupied
bays and "vehicles inside" agree. Journeys live on the Topology, not on the
connection, so a broker reconnect keeps them; a process restart does not
(spec section 6.4). A new process therefore first asks the backend to retire
the sessions its predecessor left open (retire_previous_run, spec 2026-09-18).
Before that it waits while another simulator - the Unity simulation - is live
as its nodes (sim_guard.py, spec 2026-10-05 section 7), and starts on its own
once that one stops.

    python sim/mock_publisher.py
"""

import asyncio
import contextlib
import logging
import os
import random
import signal
from dataclasses import dataclass, field
from datetime import UTC, datetime

import aiomqtt
import httpx
from sp_schemas import topics
from sp_schemas.enums import (
    BarrierState,
    ColorName,
    Direction,
    GateAction,
    SlotState,
    VehicleClass,
    VehicleType,
)
from sp_schemas.ids import uuid7
from sp_schemas.mqtt import (
    CardEvent,
    GateCommand,
    GateEvent,
    GateStatus,
    NodeHealth,
    SensorReading,
    SensorReadings,
    SlotObservation,
    ZoneSlots,
)
from sp_schemas.plate import format_plate

import journeys
import sim_guard
from scripts import demo_fleet
from scripts.gen_nodes import NodeSpec, load_nodes
from scripts.lot_geometry import GATES, ZONES, GateSpec, ZoneSpec, slots_for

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
#: Shared with the backend through .env (spec 2026-09-18 section 3.2).
SIM_CONTROL_TOKEN = os.environ.get("SIM_CONTROL_TOKEN", "")

TICK_S = 3.0
KEEPALIVE_S = 60.0
#: Real nodes use the same cadence; node_offline_after_s tolerates three misses.
HEARTBEAT_S = 5.0
RECONNECT_S = 5.0
SEED_CHECK_S = 10.0
#: The reset commits about 70 sessions one by one: well under this.
RESET_TIMEOUT_S = 30.0
#: Short, because the journey loop awaits it.
RELEASE_TIMEOUT_S = 5.0
JOURNEY_TICK_S = 1.0
DISAGREE_P = 0.04
DROPOUT_EVERY_S = (240.0, 420.0)
DROPOUT_FOR_S = (40.0, 70.0)
OBSTACLE_EVERY_S = (300.0, 600.0)
OBSTACLE_FOR_S = (120.0, 300.0)

rng = random.Random()


def now() -> datetime:
    return datetime.now(UTC)


@dataclass
class Bay:
    """One bay's physical truth, plus what each source last published for it."""

    code: str
    zone_id: int
    accepts: VehicleClass
    zone_node: str
    sonar_node: str
    sonar_index: int
    occupied: bool = False
    #: Promised to a vehicle on its way in (journeys.Traffic.arrive).
    reserved: bool = False
    #: A bin or a stray trolley: an echo for the sonar, no vehicle mask for the
    #: camera - neither source is malfunctioning (doc 01 section 7).
    obstacle: bool = False
    last_published: dict[str, SlotState] = field(default_factory=dict)
    last_published_at: dict[str, float] = field(default_factory=dict)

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


@dataclass
class Topology:
    bays: list[Bay]
    #: Every gate, zone and sonar node. board-1 is a screen, not simulated here.
    heartbeat_nodes: list[str]
    gates: list[str]
    #: Here, not on the MQTT connection, so a reconnect keeps every journey.
    traffic: journeys.Traffic


def new_vehicle(
    vehicle_class: VehicleClass, generator: random.Random
) -> tuple[str, VehicleType, ColorName]:
    """A vehicle outside the registered fleet, in the demo mix."""
    return (
        demo_fleet.random_plate(vehicle_class, generator),
        demo_fleet.weighted(demo_fleet.TYPE_WEIGHTS[vehicle_class], generator),
        demo_fleet.weighted(demo_fleet.COLOR_WEIGHTS, generator),
    )


def build_topology(
    nodes: list[NodeSpec],
    zones: list[ZoneSpec] = ZONES,
    gates: list[GateSpec] = GATES,
    fleet: list[demo_fleet.FleetVehicle] = demo_fleet.FLEET,
) -> Topology:
    """The mock's whole world, derived from the single sources."""
    bays = [
        Bay(
            code=spec.code, zone_id=zone.id, accepts=zone.accepts, zone_node=zone.node_id,
            sonar_node=spec.sonar_node_id, sonar_index=spec.sonar_index,
        )
        for zone in zones
        for spec in slots_for(zone)
    ]
    referenced = (
        {bay.zone_node for bay in bays}
        | {bay.sonar_node for bay in bays}
        | {gate.node_id for gate in gates}
    )
    missing = referenced - {node.id for node in nodes}
    if missing:
        raise ValueError(f"lot_geometry names nodes that nodes.yaml does not: {sorted(missing)}")
    heartbeat = [node.id for node in nodes if node.kind in ("gate", "zone", "sonar")]
    lanes = journeys.Lanes(
        entry={gate.accepts: gate.node_id for gate in gates if gate.direction is Direction.ENTRY},
        exit={gate.accepts: gate.node_id for gate in gates if gate.direction is Direction.EXIT},
    )
    return Topology(
        bays=bays,
        heartbeat_nodes=heartbeat,
        gates=[gate.node_id for gate in gates],
        traffic=journeys.Traffic(bays, lanes, fleet, new_vehicle, rng=rng),
    )


async def run_until_first_failure(
    tasks: list[asyncio.Task], stop: asyncio.Event
) -> BaseException | None:
    """Wait for the stop signal or for ANY task to end, whichever comes first.

    The old mock awaited only stop.wait(). When the broker restarted, each loop
    died inside its own task, nothing noticed, and the mock never reconnected
    (2026-09-13). A loop never ends on its own, so an ending task always means
    trouble: its exception is returned, and the caller reconnects.
    """
    stopper = asyncio.create_task(stop.wait(), name="stop")
    try:
        done, _pending = await asyncio.wait([*tasks, stopper], return_when=asyncio.FIRST_COMPLETED)
    finally:
        stopper.cancel()
    for task in done:
        if task is stopper:
            continue
        if task.cancelled():
            return asyncio.CancelledError(f"{task.get_name()} was cancelled")
        return task.exception() or RuntimeError(f"{task.get_name()} ended without an error")
    return None


class Mock:
    def __init__(self, client: aiomqtt.Client, topology: Topology) -> None:
        self.client = client
        self.bays = topology.bays
        self.heartbeat_nodes = topology.heartbeat_nodes
        self.gates = topology.gates
        self.traffic = topology.traffic
        self.offline: set[str] = set()

    def start(self) -> list[asyncio.Task]:
        loops = [self.heartbeats, self.zone_loop, self.sonar_loop, self.journey_loop,
                 self.command_loop, self.dropout_loop, self.obstacle_loop]
        return [asyncio.create_task(loop(), name=loop.__name__) for loop in loops]

    async def publish(self, topic: str, model, qos: int = 1, retain: bool = False) -> None:
        await self.client.publish(
            topic, model.model_dump_json().encode("utf-8"), qos=qos, retain=retain
        )

    # --- heartbeats ----------------------------------------------------------
    async def heartbeats(self) -> None:
        while True:
            for node_id in self.heartbeat_nodes:
                if node_id in self.offline:
                    continue
                await self.publish(
                    topics.node_health(node_id),
                    NodeHealth(
                        node_id=node_id, ts=now(), online=True, sim=True, fw_version="2.0-sim",
                        cpu_pct=round(rng.uniform(18, 64), 1),
                        mem_pct=round(rng.uniform(35, 72), 1),
                        temp_c=round(rng.uniform(42, 63), 1), rssi=rng.randint(-72, -44),
                        uptime_s=int(asyncio.get_running_loop().time()),
                    ),
                    retain=True,
                )
            await asyncio.sleep(HEARTBEAT_S)

    # --- slot sources ----------------------------------------------------------
    @staticmethod
    def _due(bay: Bay, source: str, state: SlotState, clock: float) -> bool:
        """Publish on change plus a keep-alive, never every tick (doc 06 4.3)."""
        fresh = clock - bay.last_published_at.get(source, float("-inf")) < KEEPALIVE_S
        if bay.last_published.get(source) == state and fresh:
            return False
        bay.last_published[source] = state
        bay.last_published_at[source] = clock
        return True

    async def zone_loop(self) -> None:
        while True:
            await asyncio.sleep(TICK_S)
            clock = asyncio.get_running_loop().time()
            batches: dict[tuple[str, int], list[SlotObservation]] = {}
            for bay in self.bays:
                if bay.zone_node in self.offline:
                    continue
                state, fill, confidence = bay.camera_reading()
                if self._due(bay, "camera", state, clock):
                    batches.setdefault((bay.zone_node, bay.zone_id), []).append(
                        SlotObservation(
                            slot_id=bay.code, state=state, fill_ratio=fill, confidence=confidence
                        )
                    )
            for (node_id, zone_id), observations in batches.items():
                await self.publish(
                    topics.zone_slots(zone_id),
                    ZoneSlots(event_id=uuid7(), node_id=node_id, ts=now(), sim=True,
                              inference_ms=rng.randint(950, 1400), slots=observations),
                )

    async def sonar_loop(self) -> None:
        while True:
            await asyncio.sleep(TICK_S)
            clock = asyncio.get_running_loop().time()
            batches: dict[str, list[SensorReading]] = {}
            for bay in self.bays:
                if bay.sonar_node in self.offline:
                    continue
                state, distance = bay.sonar_reading()
                if self._due(bay, "ultrasonic", state, clock):
                    batches.setdefault(bay.sonar_node, []).append(
                        SensorReading(slot_id=bay.code, sensor_index=bay.sonar_index,
                                      distance_mm=distance, raw_state=state)
                    )
            for node_id, readings in batches.items():
                await self.publish(
                    topics.sensor_readings(node_id),
                    SensorReadings(
                        event_id=uuid7(), node_id=node_id, ts=now(), sim=True, readings=readings
                    ),
                    qos=0,
                )

    # --- gate journeys (spec 2026-09-17 section 6) -------------------------------
    async def perform(self, action: journeys.Action) -> None:
        """Publish what a journey did, as the gate node that saw it would."""
        if isinstance(action, journeys.PublishGateEvent):
            await self.publish(
                topics.gate_event(action.gate_id),
                GateEvent(
                    event_id=uuid7(), node_id=action.gate_id, ts=now(), sim=True,
                    direction=action.direction,
                    plate_text=format_plate(action.plate), plate_norm=action.plate,
                    plate_conf=round(rng.uniform(0.86, 0.99), 3) if action.plate else None,
                    vehicle_type=action.vehicle_type, vehicle_class=action.vehicle_class,
                    color_name=action.color_name, color_hex=demo_fleet.COLOR_HEX[action.color_name],
                    needs_review=action.plate is None,
                ),
            )
        elif isinstance(action, journeys.PublishCardTap):
            await self.publish(
                topics.gate_card(action.gate_id),
                CardEvent(
                    event_id=uuid7(), node_id=action.gate_id, ts=now(), sim=True,
                    card_uid=action.card_uid,
                    direction=action.direction,
                    session_id=action.session_id,
                ),
            )
        elif isinstance(action, journeys.PublishBarrier):
            await self.publish(
                topics.gate_status(action.gate_id),
                GateStatus(
                    event_id=uuid7(), node_id=action.gate_id, ts=now(), sim=True, online=True,
                    barrier=BarrierState.OPEN if action.is_open else BarrierState.CLOSED,
                    last_action=action.action, last_reason=action.reason,
                ),
                retain=True,
            )
        elif isinstance(action, journeys.RequestRelease):
            # The backend answers with an OPEN command, which on_command handles.
            await request_release(action.gate_id, action.card_uid)

    async def journey_loop(self) -> None:
        """Advance every journey once a second (spec section 6.1)."""
        loop = asyncio.get_running_loop()
        while True:
            await asyncio.sleep(JOURNEY_TICK_S)
            for action in self.traffic.tick(loop.time()):
                await self.perform(action)

    async def command_loop(self) -> None:
        """Barrier commands for the four lanes. The simulator's ACL may read
        spl/v1/gate/+/cmd; every gate first reports its barrier closed."""
        loop = asyncio.get_running_loop()
        for gate_id in self.gates:
            await self.perform(
                journeys.PublishBarrier(gate_id, False, GateAction.CLOSE, "simulator connected")
            )
        await self.client.subscribe(topics.gate_cmd("+"), qos=1)
        async for message in self.client.messages:
            gate_id = topics.parse_node_id(str(message.topic))
            try:
                command = GateCommand.model_validate_json(message.payload)
            except ValueError as exc:
                log.warning("unreadable gate command on %s (%s)", message.topic, exc)
                continue
            for action in self.traffic.on_command(
                gate_id, command.action, command.session_id, command.auto_close_s,
                command.reason, loop.time(),
            ):
                await self.perform(action)

    # --- fault injection ---------------------------------------------------------
    async def dropout_loop(self) -> None:
        """Take a zone or sonar node offline now and then, with the retained
        offline heartbeat its LWT would produce."""
        candidates = sorted({b.zone_node for b in self.bays} | {b.sonar_node for b in self.bays})
        while True:
            await asyncio.sleep(rng.uniform(*DROPOUT_EVERY_S))
            node_id = rng.choice(candidates)
            duration = rng.uniform(*DROPOUT_FOR_S)
            log.warning("simulating dropout of %s for %.0f s", node_id, duration)
            self.offline.add(node_id)
            await self.publish(topics.node_health(node_id), NodeHealth(online=False), retain=True)
            await asyncio.sleep(duration)
            self.offline.discard(node_id)
            for bay in self.bays:
                if node_id in (bay.zone_node, bay.sonar_node):
                    bay.last_published.clear()
            log.info("node %s back online", node_id)

    async def obstacle_loop(self) -> None:
        while True:
            await asyncio.sleep(rng.uniform(*OBSTACLE_EVERY_S))
            # Never a bay a vehicle is heading for.
            free = [b for b in self.bays if not (b.occupied or b.reserved or b.obstacle)]
            if not free:
                continue
            bay = rng.choice(free)
            bay.obstacle = True
            log.warning("obstacle placed in %s (camera: free, sonar: occupied)", bay.code)
            try:
                await asyncio.sleep(rng.uniform(*OBSTACLE_FOR_S))
            finally:
                # Also on cancellation: main() cancels every loop task on a
                # reconnect, and bays carry over to the next connection, so a
                # hold that only cleared on normal completion left that bay
                # permanently obstacle=True (review finding on 3e0e0b5).
                bay.obstacle = False


async def stopped_within(stop: asyncio.Event, seconds: float) -> bool:
    """Wait up to `seconds`, ending early when stop is set; True when it was."""
    try:
        await asyncio.wait_for(stop.wait(), timeout=seconds)
    except TimeoutError:
        return False
    return True


async def until_stopped(awaitable, stop: asyncio.Event):
    """The awaitable's result, or None when stop is set first, which cancels it.
    Spec 2026-09-26 section 4.5: nothing at startup may keep a SIGTERM waiting
    for Docker's SIGKILL."""
    task = asyncio.ensure_future(awaitable)
    stopper = asyncio.create_task(stop.wait(), name="stop")
    try:
        await asyncio.wait([task, stopper], return_when=asyncio.FIRST_COMPLETED)
    finally:
        stopper.cancel()
    if task.done():
        return task.result()
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
    return None


def install_signal_handlers(stop: asyncio.Event) -> None:
    """SIGINT and SIGTERM set stop. Installed before anything that waits (spec
    2026-09-26 section 4.5)."""
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:
            pass  # Windows


async def wait_until_seeded(
    topology: Topology,
    stop: asyncio.Event,
    transport: httpx.AsyncBaseTransport | None = None,
) -> bool:
    """Refuse to publish for bays the database does not know. The database is
    seeded from the same lot_geometry, so a missing bay means it was not seeded.
    Extra slots are fine: one an operator added in the dashboard (NFR-10) is
    simply not simulated. True once the lot plan has every simulated bay; False
    when stop is set first."""
    expected = {bay.code for bay in topology.bays}
    async with httpx.AsyncClient(timeout=5.0, transport=transport) as client:
        while not stop.is_set():
            try:
                request = client.get(f"{API_URL}/api/public/lot-plan")
                response = await until_stopped(request, stop)
                if response is None:
                    return False
                response.raise_for_status()
                missing = expected - {slot["code"] for slot in response.json().get("slots", [])}
                if not missing:
                    log.info("lot plan has all %d simulated bays", len(expected))
                    return True
                # A plain seed converges the lot in place. --reset would also
                # wipe sessions and cards, which a missing bay never calls for.
                log.error(
                    "the database is not seeded with the current lot (%d of %d bays missing); "
                    "run: docker compose exec backend python -m scripts.seed",
                    len(missing), len(expected),
                )
            except Exception as exc:  # the backend may still be starting
                log.info("waiting for backend (%s)", exc)
            if await stopped_within(stop, SEED_CHECK_S):
                return False
    return False


async def retire_previous_run(
    token: str | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    stop: asyncio.Event | None = None,
) -> None:
    """Retire the sessions the previous mock process left open - spec 2026-09-18
    section 4, with the retry rule of spec 2026-09-26 section 4.5.

    Journeys live in memory, so a new process starts on an empty lot and hands
    out guest cards from SIMG0001 again; their old OPEN sessions would refuse
    every one as DUPLICATE_CARD. Called once, before the first broker
    connection: no journey of this run exists yet, and a reconnect never
    repeats it. Retried only while the backend cannot be reached - a connect
    error or timeout means the request never arrived - and never after a
    request the backend may have run, so a slow backend gets no second reset
    piled on. Nothing here stops the mock from starting: a failed reset leaves
    those sessions to the backend's hourly sweep, as before.
    """
    token = SIM_CONTROL_TOKEN if token is None else token
    stop = asyncio.Event() if stop is None else stop
    left_to_sweep = "the previous run's sessions are left to the backend's hourly sweep"
    if not token:
        log.warning("no SIM_CONTROL_TOKEN: %s", left_to_sweep)
        return
    async with httpx.AsyncClient(timeout=RESET_TIMEOUT_S, transport=transport) as client:
        while True:
            request = client.post(
                f"{API_URL}/api/internal/sim/reset",
                headers={"Authorization": f"Bearer {token}"},
            )
            try:
                response = await until_stopped(request, stop)
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                # The request never reached the backend, so repeating it is safe.
                log.info("waiting for backend to retire the previous run's sessions (%s)", exc)
                if await stopped_within(stop, SEED_CHECK_S):
                    return
                continue
            except Exception as exc:  # the backend may have run it: never repeated
                log.error(
                    "retiring the previous run's sessions failed (%r): %s", exc, left_to_sweep
                )
                return
            if response is None:  # stopped while waiting for the reply
                return
            break
    if response.status_code == 401:
        log.error("SIM_CONTROL_TOKEN does not match the backend's: %s", left_to_sweep)
    elif response.status_code == 404:
        log.error(
            "the backend has no SIM_CONTROL_TOKEN, or predates /api/internal/sim/reset: %s",
            left_to_sweep,
        )
    elif response.status_code != 200:
        log.error(
            "retiring the previous run's sessions failed with HTTP %d: %s",
            response.status_code, left_to_sweep,
        )
    else:
        try:
            counts = response.json()
            closed, abandoned, failed = counts["closed"], counts["abandoned"], counts["failed"]
        except (ValueError, KeyError, TypeError):
            log.error("unreadable reply from the session reset: %s", left_to_sweep)
            return
        if failed:
            log.warning(
                "retired the previous run's sessions: %d closed, %d abandoned, %d failed "
                "(the backend's hourly sweep retries those)",
                closed, abandoned, failed,
            )
        else:
            log.info(
                "retired the previous run's sessions: %d closed, %d abandoned", closed, abandoned
            )


async def request_release(
    gate_id: str,
    card_uid: str,
    *,
    token: str | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> str:
    """The simulated guard asks the backend to release the vehicle held at an exit
    (plan 4d, R11). Returns "released", "already" (the backend refused with 409:
    someone released it first, or a guard marked the vehicle wrong) or "failed";
    never raises, because the journey's own hold timeout is the fallback.
    """
    token = SIM_CONTROL_TOKEN if token is None else token
    if not token:
        log.warning("no SIM_CONTROL_TOKEN: cannot release card %s at %s", card_uid, gate_id)
        return "failed"
    try:
        async with httpx.AsyncClient(timeout=RELEASE_TIMEOUT_S, transport=transport) as client:
            response = await client.post(
                f"{API_URL}/api/internal/sim/release",
                headers={"Authorization": f"Bearer {token}"},
                json={"gate_id": gate_id, "card_uid": card_uid},
            )
    except Exception as exc:  # the vehicle leaves on its hold timeout instead
        log.warning("release of card %s at %s failed (%r)", card_uid, gate_id, exc)
        return "failed"
    if response.status_code == 200:
        log.info("released card %s at %s", card_uid, gate_id)
        return "released"
    if response.status_code == 409:
        try:
            detail = response.json()["detail"]
        except (ValueError, KeyError, TypeError):
            detail = response.text
        log.info("card %s at %s was not released: %s", card_uid, gate_id, detail)
        return "already"
    log.warning(
        "release of card %s at %s failed with HTTP %d", card_uid, gate_id, response.status_code
    )
    return "failed"


async def wait_for_other_simulators(topology: Topology, stop: asyncio.Event) -> bool:
    """Spec 2026-10-05 section 7: never alongside the Unity simulation. True to
    start; False when stop was set while waiting."""
    own = set(topology.heartbeat_nodes)
    return await sim_guard.wait_while_another_simulator_runs(
        lambda: sim_guard.probe(MQTT_HOST, MQTT_PORT, MQTT_USER, MQTT_PASS, own), stop
    )


async def main() -> int:
    # Signal handlers first (spec 2026-09-26 section 4.5): a SIGTERM during the
    # seed check or the reset used to wait out Docker's grace period.
    stop = asyncio.Event()
    install_signal_handlers(stop)
    topology = build_topology(load_nodes())
    if await wait_until_seeded(topology, stop) and await wait_for_other_simulators(topology, stop):
        # Once per process, before the first connection: never on a reconnect.
        await retire_previous_run(stop=stop)
    else:
        # False only when stop fired first (both waits' contract): make that
        # explicit here too, so main never opens a broker connection after.
        stop.set()

    while not stop.is_set():
        tasks: list[asyncio.Task] = []
        try:
            async with aiomqtt.Client(
                hostname=MQTT_HOST, port=MQTT_PORT,
                username=MQTT_USER or None, password=MQTT_PASS or None,
                identifier="spl-mock-publisher",
            ) as client:
                log.info("connected to %s:%s as %s", MQTT_HOST, MQTT_PORT, MQTT_USER)
                # A fresh connection republishes every bay on the first tick.
                for bay in topology.bays:
                    bay.last_published.clear()
                tasks = Mock(client, topology).start()
                failure = await run_until_first_failure(tasks, stop)
                if failure is not None:
                    log.warning(
                        "a mock loop ended (%r); reconnecting in %.0f s", failure, RECONNECT_S
                    )
        except aiomqtt.MqttError as exc:
            log.warning("broker connection failed (%s); retrying in %.0f s", exc, RECONNECT_S)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        if not stop.is_set():
            await stopped_within(stop, RECONNECT_S)

    log.info("mock publisher stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
