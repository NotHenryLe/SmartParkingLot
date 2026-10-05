"""The simulators' guard - plan 3, spec 2026-10-05 sections 6.3 and 7.

sim_guard.py is a script module under platform/sim, loaded by path as the mock
loads it. Inside the backend image platform/sim is absent, so it skips there."""

import asyncio
import json
import sys
from pathlib import Path

import pytest

SIM_DIR = Path(__file__).resolve().parents[2] / "sim"
if not SIM_DIR.exists():
    pytest.skip("platform/sim is not in this tree", allow_module_level=True)
sys.path.insert(0, str(SIM_DIR))

import sim_guard  # noqa: E402

OWN = {"zone-m-1", "sonar-m1"}
ONLINE = json.dumps({"node_id": "zone-m-1", "online": True}).encode()


def test_a_live_heartbeat_from_one_of_its_nodes_means_wait():
    heard = [("spl/v1/node/zone-m-1/health", False, ONLINE)]
    assert sim_guard.live_impostor(heard, OWN) == "zone-m-1"


def test_a_retained_heartbeat_is_a_replay_not_a_publisher():
    assert sim_guard.live_impostor([("spl/v1/node/zone-m-1/health", True, ONLINE)], OWN) is None


def test_another_nodes_heartbeat_an_offline_will_or_garbage_does_not_count():
    heard = [
        ("spl/v1/node/board-1/health", False, b'{"online": true}'),
        ("spl/v1/node/sonar-m1/health", False, b'{"online": false}'),
        ("spl/v1/node/zone-m-1/health", False, b"not json"),
    ]
    assert sim_guard.live_impostor(heard, OWN) is None


def test_the_mock_waits_and_probes_again_until_the_other_simulator_stops():
    answers = iter(["zone-m-1", "zone-m-1", None])
    probes: list[int] = []

    async def probe_once():
        probes.append(1)
        return next(answers)

    started = asyncio.run(
        sim_guard.wait_while_another_simulator_runs(probe_once, asyncio.Event(), reprobe_s=0.01)
    )
    assert started is True
    assert len(probes) == 3


def test_a_stop_while_waiting_means_do_not_start():
    async def scenario() -> bool:
        stop = asyncio.Event()

        async def probe_once():
            stop.set()
            return "zone-m-1"

        return await sim_guard.wait_while_another_simulator_runs(probe_once, stop, reprobe_s=5.0)

    assert asyncio.run(scenario()) is False
