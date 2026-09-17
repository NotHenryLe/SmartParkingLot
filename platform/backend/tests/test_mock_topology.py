"""The rebuilt mock's pure parts - spec 2026-09-15 section 5.

The mock is a script under platform/sim, not a package, so it is loaded by
path. Its topology comes from nodes.yaml and lot_geometry, exactly as it will
in the container.
"""

import asyncio
import importlib.util
from pathlib import Path

import pytest

from scripts.gen_nodes import load_nodes

MOCK_PATH = Path(__file__).resolve().parents[2] / "sim" / "mock_publisher.py"

if not MOCK_PATH.exists():
    # Inside the backend image the tests sit at /app/tests and platform/sim is
    # absent: the compose file mounts it into the mock container only.
    pytest.skip("platform/sim is not in this tree", allow_module_level=True)


def _load_mock():
    spec = importlib.util.spec_from_file_location("spl_mock_publisher", MOCK_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mock = _load_mock()


def test_sixty_bays_fifty_motorbike_ten_car():
    topology = mock.build_topology(load_nodes())
    assert len(topology.bays) == 60
    counts = {vc: sum(b.accepts is vc for b in topology.bays) for vc in mock.VehicleClass}
    assert counts == {mock.VehicleClass.MOTORBIKE: 50, mock.VehicleClass.CAR: 10}


def test_every_bay_names_its_zone_and_sonar_node():
    topology = mock.build_topology(load_nodes())
    m1 = next(b for b in topology.bays if b.code == "M1-01")
    c2 = next(b for b in topology.bays if b.code == "C2-5")
    assert (m1.zone_id, m1.zone_node, m1.sonar_node, m1.sonar_index) == (1, "zone-m-1", "sonar-m1", 0)
    assert (c2.zone_id, c2.zone_node, c2.sonar_node, c2.sonar_index) == (7, "zone-c-1", "sonar-c1", 9)


def test_every_gate_zone_and_sonar_node_heartbeats_and_the_board_does_not():
    topology = mock.build_topology(load_nodes())
    assert len(topology.heartbeat_nodes) == 14
    assert "board-1" not in topology.heartbeat_nodes


def test_a_node_missing_from_nodes_yaml_is_refused():
    nodes = [n for n in load_nodes() if n.id != "sonar-m3"]
    with pytest.raises(ValueError, match="sonar-m3"):
        mock.build_topology(nodes)


def test_initial_occupancy_leaves_at_a_future_time():
    topology = mock.build_topology(load_nodes())
    mock.occupy_initially(topology.bays, clock=100.0)
    occupied = [b for b in topology.bays if b.occupied]
    assert occupied, "about 60 % of bays start occupied"
    assert all(b.leaves_at is not None and b.leaves_at > 100.0 for b in occupied)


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
