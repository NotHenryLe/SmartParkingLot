"""The rebuilt mock's pure parts - spec 2026-09-15 section 5.

The mock is a script under platform/sim, not a package, so it is loaded by
path. Its topology comes from nodes.yaml and lot_geometry, exactly as it will
in the container.
"""

import asyncio
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts.gen_nodes import load_nodes

MOCK_PATH = Path(__file__).resolve().parents[2] / "sim" / "mock_publisher.py"

if not MOCK_PATH.exists():
    # Inside the backend image the tests sit at /app/tests and platform/sim is
    # absent: the compose file mounts it into the mock container only.
    pytest.skip("platform/sim is not in this tree", allow_module_level=True)

# mock_publisher imports its sibling module journeys, as it does in the container.
sys.path.insert(0, str(MOCK_PATH.parent))


def _load_mock():
    spec = importlib.util.spec_from_file_location("spl_mock_publisher", MOCK_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mock = _load_mock()


class RecordingClient:
    """Stands in for aiomqtt.Client: records what is published and subscribed,
    and hands `messages` to whoever iterates client.messages."""

    def __init__(self, messages=()):
        self.sent = []
        self.qos = {}
        self.subscribed = []
        self._messages = list(messages)

    async def publish(self, topic, payload, qos=1, retain=False):
        self.sent.append((topic, payload, retain))
        self.qos.setdefault(topic, set()).add(qos)

    async def subscribe(self, topic, qos=1):
        self.subscribed.append(topic)

    @property
    def messages(self):
        async def delivered():
            for message in self._messages:
                yield message

        return delivered()


def test_sixty_bays_fifty_motorbike_ten_car():
    topology = mock.build_topology(load_nodes())
    assert len(topology.bays) == 60
    counts = {vc: sum(b.accepts is vc for b in topology.bays) for vc in mock.VehicleClass}
    assert counts == {mock.VehicleClass.MOTORBIKE: 50, mock.VehicleClass.CAR: 10}


def test_every_bay_names_its_zone_and_sonar_node():
    topology = mock.build_topology(load_nodes())
    m1 = next(b for b in topology.bays if b.code == "M1-01")
    c2 = next(b for b in topology.bays if b.code == "C2-5")
    assert (m1.zone_id, m1.zone_node, m1.sonar_node, m1.sonar_index) == (
        1, "zone-m-1", "sonar-m1", 0
    )
    assert (c2.zone_id, c2.zone_node, c2.sonar_node, c2.sonar_index) == (
        7, "zone-c-1", "sonar-c1", 9
    )


def test_every_gate_zone_and_sonar_node_heartbeats_and_the_board_does_not():
    topology = mock.build_topology(load_nodes())
    assert len(topology.heartbeat_nodes) == 14
    assert "board-1" not in topology.heartbeat_nodes


def test_the_broker_keeps_what_either_sensor_says_of_a_bay(monkeypatch):
    """QoS 1 (NFR-5): a change sent while the backend restarts must not be lost, or the bay
    stays wrong until the keep-alive a minute later."""
    monkeypatch.setattr(mock, "TICK_S", 0.0)

    async def scenario():
        client = RecordingClient()
        simulator = mock.Mock(client, mock.build_topology(load_nodes()))
        loops = [simulator.zone_loop(), simulator.sonar_loop()]
        tasks = [asyncio.create_task(loop) for loop in loops]
        await asyncio.sleep(0.05)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        return client.qos

    sent = asyncio.run(scenario())
    assert sent["spl/v1/zone/1/slots"] == {1}
    assert sent["spl/v1/sensor/sonar-m1/readings"] == {1}


def test_a_node_missing_from_nodes_yaml_is_refused():
    nodes = [n for n in load_nodes() if n.id != "sonar-m3"]
    with pytest.raises(ValueError, match="sonar-m3"):
        mock.build_topology(nodes)


def test_the_supervisor_returns_the_first_task_failure():
    async def scenario():
        async def dies():
            raise ConnectionError("broker went away")

        async def runs_forever():
            await asyncio.Event().wait()

        tasks = [asyncio.create_task(runs_forever()), asyncio.create_task(dies())]
        failure = await mock.run_until_first_failure(tasks, asyncio.Event())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        return failure

    assert isinstance(asyncio.run(scenario()), ConnectionError)


def test_the_supervisor_returns_none_when_stopped():
    async def scenario():
        stop = asyncio.Event()

        async def runs_forever():
            await asyncio.Event().wait()

        task = asyncio.create_task(runs_forever())
        stop.set()
        result = await mock.run_until_first_failure([task], stop)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        return result

    assert asyncio.run(scenario()) is None


def test_a_reconnect_clears_an_obstacle_in_place(monkeypatch):
    """A held obstacle must not survive the cancellation a broker restart
    causes: main() cancels every loop task on reconnect, and obstacle_loop's
    hold sleep must clear the flag even when it is cancelled mid-sleep rather
    than completing normally. obstacle_loop never publishes, so client=None
    is safe here."""
    monkeypatch.setattr(mock, "OBSTACLE_EVERY_S", (0.0, 0.0))
    monkeypatch.setattr(mock, "OBSTACLE_FOR_S", (60.0, 60.0))

    async def scenario():
        topology = mock.build_topology(load_nodes())
        instance = mock.Mock(None, topology)
        task = asyncio.create_task(instance.obstacle_loop())
        for _ in range(100):
            if any(bay.obstacle for bay in topology.bays):
                break
            await asyncio.sleep(0.01)
        else:
            raise AssertionError("no obstacle appeared within the bound")
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        assert not any(bay.obstacle for bay in topology.bays)

    asyncio.run(scenario())


def test_each_class_has_one_entry_and_one_exit_lane():
    lanes = mock.build_topology(load_nodes()).traffic.lanes
    assert lanes.entry == {
        mock.VehicleClass.MOTORBIKE: "gate-moto-in", mock.VehicleClass.CAR: "gate-car-in"
    }
    assert lanes.exit == {
        mock.VehicleClass.MOTORBIKE: "gate-moto-out", mock.VehicleClass.CAR: "gate-car-out"
    }


def test_a_gate_missing_from_nodes_yaml_is_refused():
    nodes = [n for n in load_nodes() if n.id != "gate-car-out"]
    with pytest.raises(ValueError, match="gate-car-out"):
        mock.build_topology(nodes)


def test_the_lot_starts_empty():
    topology = mock.build_topology(load_nodes())
    assert not any(bay.occupied or bay.reserved for bay in topology.bays)
    assert topology.traffic.journeys == []


def test_journeys_live_on_the_topology_so_a_reconnect_keeps_them():
    topology = mock.build_topology(load_nodes())
    journey = topology.traffic.arrive(mock.VehicleClass.CAR, now=0.0)
    first, second = mock.Mock(None, topology), mock.Mock(None, topology)
    assert first.traffic is second.traffic and journey in second.traffic.journeys


def test_actions_become_valid_mqtt_messages():
    client = RecordingClient()
    instance = mock.Mock(client, mock.build_topology(load_nodes()))
    journeys = mock.journeys
    actions = [
        journeys.PublishGateEvent(
            "gate-moto-in", mock.Direction.ENTRY, None, mock.VehicleClass.MOTORBIKE,
            mock.VehicleType.SCOOTER, mock.ColorName.RED,
        ),
        journeys.PublishCardTap("gate-moto-out", mock.Direction.EXIT, "SIMG0001", 7),
        journeys.PublishBarrier("gate-car-in", True, mock.GateAction.OPEN, "session_opened"),
    ]

    async def scenario():
        for action in actions:
            await instance.perform(action)

    asyncio.run(scenario())
    (event_topic, event, _), (tap_topic, tap, _), (status_topic, status, retained) = client.sent
    event = mock.GateEvent.model_validate_json(event)
    assert event_topic == "spl/v1/gate/gate-moto-in/event"
    assert event.sim and event.plate_norm is None and event.needs_review
    assert tap_topic == "spl/v1/gate/gate-moto-out/card"
    assert mock.CardEvent.model_validate_json(tap).session_id == 7
    assert status_topic == "spl/v1/gate/gate-car-in/status" and retained
    assert mock.GateStatus.model_validate_json(status).barrier is mock.BarrierState.OPEN


def test_the_supervisor_reports_a_cancelled_task():
    async def scenario():
        async def runs_forever():
            await asyncio.Event().wait()

        task = asyncio.create_task(runs_forever(), name="zone_loop")
        await asyncio.sleep(0)
        task.cancel()
        return await mock.run_until_first_failure([task], asyncio.Event())

    failure = asyncio.run(scenario())
    assert isinstance(failure, asyncio.CancelledError)
    assert str(failure) == "zone_loop was cancelled"


def test_the_supervisor_reports_a_task_that_ended_without_an_error():
    async def scenario():
        async def returns():
            return None

        task = asyncio.create_task(returns(), name="journey_loop")
        return await mock.run_until_first_failure([task], asyncio.Event())

    failure = asyncio.run(scenario())
    assert isinstance(failure, RuntimeError)
    assert str(failure) == "journey_loop ended without an error"


def car_in(payload: bytes) -> SimpleNamespace:
    """A message on gate-car-in's command topic."""
    return SimpleNamespace(topic="spl/v1/gate/gate-car-in/cmd", payload=payload)


def gate_command(action, reason: str) -> bytes:
    """A barrier command as the backend publishes it."""
    command = mock.GateCommand(event_id=mock.uuid7(), ts=mock.now(), action=action, reason=reason)
    return command.model_dump_json().encode("utf-8")


def test_the_command_loop_closes_a_barrier_and_drops_its_auto_close():
    """Every lane first reports its barrier closed. An OPEN then arms the
    auto-close, an unreadable command is skipped, and a CLOSE is published back
    as the gate's closed status, with the command's reason, and disarms it."""
    topology = mock.build_topology(load_nodes())
    client = RecordingClient([
        car_in(gate_command(mock.GateAction.OPEN, "manual: open")),
        car_in(b"not a command"),
        car_in(gate_command(mock.GateAction.CLOSE, "manual: close")),
    ])
    asyncio.run(mock.Mock(client, topology).command_loop())

    assert client.subscribed == ["spl/v1/gate/+/cmd"]
    statuses = [
        mock.GateStatus.model_validate_json(payload)
        for topic, payload, _ in client.sent
        if topic == "spl/v1/gate/gate-car-in/status"
    ]
    assert [(status.barrier, status.last_reason) for status in statuses] == [
        (mock.BarrierState.CLOSED, "simulator connected"),
        (mock.BarrierState.OPEN, "manual: open"),
        (mock.BarrierState.CLOSED, "manual: close"),
    ]
    assert "gate-car-in" not in topology.traffic.barrier_closes_at


def test_a_read_plate_is_published_normalised_and_in_its_display_form():
    client = RecordingClient()
    instance = mock.Mock(client, mock.build_topology(load_nodes()))
    action = mock.journeys.PublishGateEvent(
        "gate-moto-in", mock.Direction.ENTRY, "59F123456", mock.VehicleClass.MOTORBIKE,
        mock.VehicleType.SCOOTER, mock.ColorName.RED,
    )
    asyncio.run(instance.perform(action))
    [(topic, payload, retained)] = client.sent
    event = mock.GateEvent.model_validate_json(payload)
    assert (topic, retained) == ("spl/v1/gate/gate-moto-in/event", False)
    assert (event.plate_norm, event.plate_text) == ("59F123456", "59F1-234.56")
    assert 0.86 <= event.plate_conf <= 0.99 and not event.needs_review
    assert event.color_hex == mock.demo_fleet.COLOR_HEX[mock.ColorName.RED]
