"""The ACL is security-critical, so its generator is tested, not trusted."""

import pytest

from scripts.gen_nodes import load_nodes, render_acl


@pytest.fixture(scope="module")
def acl() -> str:
    return render_acl(load_nodes())


def test_fifteen_nodes_are_declared():
    assert len(load_nodes()) == 15


def test_every_node_has_its_own_block(acl):
    for node in load_nodes():
        assert f"user {node.id}\n" in acl, node.id


def test_no_node_gets_a_wildcard_topic(acl):
    """FR-7.2: a gate node's credentials must not reach a slot topic. A rule like
    'topic write spl/v1/#' would look tidy and make that claim false.

    Only `backend` may hold a tree-wide rule. Every other named node is walked
    here, and `+` is tolerated only in a read (the board reads slot/+/state).
    """
    node_ids = {node.id for node in load_nodes()}
    current = None
    for raw in acl.splitlines():
        line = raw.strip()
        if line.startswith("user "):
            current = line.removeprefix("user ").strip()
        elif line.startswith("topic ") and current in node_ids:
            topic = line.split(None, 2)[-1]
            assert "#" not in topic, f"{current}: tree wildcard in {line!r}"
            if line.startswith("topic write"):
                assert "+" not in topic, f"{current}: wildcard in a write rule: {line!r}"


def test_a_gate_cannot_write_a_sensor_topic(acl):
    block = acl.split("user gate-moto-in\n")[1].split("\nuser ")[0]
    assert "sensor/" not in block
    assert "zone/" not in block


def test_a_sonar_cannot_write_a_zone_topic(acl):
    block = acl.split("user sonar-m1\n")[1].split("\nuser ")[0]
    assert "zone/" not in block
    assert "spl/v1/sensor/sonar-m1/readings" in block


def test_the_board_writes_nothing(acl):
    block = acl.split("user board-1\n")[1].split("\nuser ")[0]
    assert "topic write" not in block


def test_zone_node_reaches_only_its_own_zones(acl):
    block = acl.split("user zone-m-1\n")[1].split("\nuser ")[0]
    assert "spl/v1/zone/1/slots" in block
    assert "spl/v1/zone/2/slots" in block
    assert "spl/v1/zone/3/slots" not in block


def test_the_simulator_reads_node_health_for_its_guard_and_writes_no_wildcard(acl):
    """Plan 3: a simulator listens on spl/v1/node/+/health before it starts, so
    the mock and Unity never run at once. A '+' is fine in a read; the simulator
    still has no wildcard write (FR-7.2)."""
    rules = [
        line for line in acl.split("user simulator\n")[1].splitlines() if line.startswith("topic ")
    ]
    assert "topic read spl/v1/node/+/health" in rules
    for rule in rules:
        assert "#" not in rule, rule
        if rule.startswith("topic write"):
            assert "+" not in rule, rule


def test_committed_acl_matches_the_generator():
    """The CI gate, run locally.

    Skips where there is no mosquitto/ at all, as in the backend image (it ships
    nodes.yaml, not the broker config). Keyed on the directory, not the file: a
    checkout that has lost its acl must still fail.
    """
    from pathlib import Path

    committed = Path(__file__).resolve().parents[2] / "mosquitto" / "acl"
    if not committed.parent.is_dir():
        pytest.skip(f"no {committed.parent}: not a source checkout; CI runs this gate on the host")
    assert committed.read_text(encoding="utf-8") == render_acl(load_nodes())
