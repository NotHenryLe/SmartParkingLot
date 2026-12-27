"""The program around the parts: what it starts with, its timer and its way of refusing."""

import logging
import signal
import socket
import threading

import numpy as np
import pytest
import uvicorn
from fakes import one_box
from fastapi.testclient import TestClient

from box_bridge import __main__ as program
from box_bridge.__main__ import detectors_for, main, run_ticks
from box_bridge.camera import ChangeDetector
from tools import scenes

BOXES = [{"id": f"box-{n}", "bay": f"C1-{n}", "sensor_index": n - 1} for n in (1, 2, 3)]


@pytest.fixture
def config(tmp_path):
    return one_box(tmp_path, zone={"boxes": BOXES})


def save_reference(config, box_id, image):
    folder = config.box(box_id).data_dir / "references"
    folder.mkdir(parents=True)
    (folder / "empty.jpg").write_bytes(scenes.jpeg(image))


def test_boxes_without_references_work_with_the_sonar_alone_and_are_named_in_one_line(
    config, caplog
):
    save_reference(config, "box-2", scenes.empty())
    detectors = detectors_for(config)
    assert list(detectors) == ["box-2"] and isinstance(detectors["box-2"], ChangeDetector)
    (record,) = caplog.records
    assert record.levelname == "WARNING" and "references" in record.message
    assert "box-1, box-3" in record.message


def test_each_box_is_judged_by_its_own_references(config, caplog):
    """The empty bay of one is not that of another."""
    save_reference(config, "box-1", scenes.empty())
    save_reference(config, "box-2", scenes.empty()[::-1, ::-1])
    save_reference(config, "box-3", scenes.empty())
    detectors = detectors_for(config)
    empty = scenes.jpeg(scenes.empty(seed=2))
    votes = [detectors[box_id].observe(empty).vote.value for box_id in ("box-1", "box-2", "box-3")]
    assert votes == ["free", "occupied", "free"] and not caplog.records


def test_a_floor_too_smooth_to_judge_leaves_that_box_with_the_sonar(config, caplog):
    save_reference(config, "box-1", scenes.empty())
    save_reference(config, "box-2", np.full((480, 640), 110, np.uint8))
    save_reference(config, "box-3", scenes.empty())
    assert list(detectors_for(config)) == ["box-1", "box-3"]
    (record,) = caplog.records
    assert record.levelname == "ERROR" and "box-2" in record.message
    assert "markings" in record.message and "reference photos" in record.message


def test_a_zone_with_its_own_camera_computer_needs_no_references(tmp_path, caplog):
    assert detectors_for(one_box(tmp_path, zone={"camera_from": "zone_node"})) == {}
    assert not caplog.records


class Ticked:
    """A pipeline and a store that fail at every call, and stop after a few ticks."""

    def __init__(self, stop, ticks):
        self.stop, self.left = stop, ticks
        self.purges = []
        self.seconds = 0.0

    def tick(self):
        self.seconds += self.step
        self.left -= 1
        if not self.left:
            self.stop.set()
        raise RuntimeError("tick failed")

    def purge(self, at):
        self.purges.append(at)


@pytest.mark.parametrize("step, purges", [(1.0, 1), (86400.0, 3)])
def test_the_timer_survives_faults_and_purges_at_start_and_daily(step, purges, caplog):
    stop = threading.Event()
    ticked = Ticked(stop, ticks=3)
    ticked.step = step
    run_ticks(ticked, [ticked], stop, clock=lambda: ticked.seconds, every_s=0)
    assert ticked.left == 0
    assert len(ticked.purges) == purges
    failures = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(failures) == (1 if step == 1.0 else 3)  # one in ten minutes at most


GOOD_YAML = """\
data_dir: data
polygons: {car: [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9]]}
zones:
  - id: 6
    class: car
    height_mm: 2600
    sonar_node: sonar-c1
    zone_node: zone-c-1
    boxes: [{id: box-1, bay: C1-1, sensor_index: 0}]
"""
GOOD_ENV = "MQTT_USERS=sonar-c1:pw-one,zone-c-1:pw-two\n"
GOOD_TOKENS = "box-1: 0123456789abcdef0123\n"


@pytest.mark.parametrize(
    "yaml_text, env_text, tokens, expected",
    [
        (None, GOOD_ENV, GOOD_TOKENS, "config.yaml"),
        ("height_mm: [", GOOD_ENV, GOOD_TOKENS, "config.yaml"),
        ("just text", GOOD_ENV, GOOD_TOKENS, "config.yaml"),
        (GOOD_YAML + "mqtt_host: ''\n", GOOD_ENV, GOOD_TOKENS, "mqtt_host"),
        (GOOD_YAML + "tpyo: 1\n", GOOD_ENV, GOOD_TOKENS, "tpyo"),
        (GOOD_YAML, None, GOOD_TOKENS, "mqtt_users"),
        (GOOD_YAML, "MQTT_USERS=sonar-c1:pw-one\n", GOOD_TOKENS, "zone-c-1"),
        (GOOD_YAML, GOOD_ENV.replace("pw-two", "CHANGEME-secret"), GOOD_TOKENS, "zone-c-1"),
        (GOOD_YAML, GOOD_ENV, None, "tools.tokens"),
        (GOOD_YAML, GOOD_ENV, "box-1: short-secret\n", "box-1"),
        (GOOD_YAML, GOOD_ENV, "box-2: 0123456789abcdef0123\n", "box-1"),
    ],
)
def test_a_wrong_setup_ends_with_a_short_message_and_no_secret(
    yaml_text, env_text, tokens, expected, tmp_path, monkeypatch, capsys
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("MQTT_USERS", raising=False)
    if tokens is not None:
        (tmp_path / "box-tokens.yaml").write_text(tokens, encoding="utf-8")
    if yaml_text is not None:
        (tmp_path / "config.yaml").write_text(yaml_text, encoding="utf-8")
    if env_text is not None:
        (tmp_path / ".env").write_text(env_text, encoding="utf-8")
    assert main(["--config", "config.yaml"]) == 2
    error = capsys.readouterr().err
    assert expected in error
    assert "Traceback" not in error and len(error.splitlines()) <= 5
    for secret in ("short-secret", "CHANGEME-secret", "0123456789abcdef", "pw-one"):
        assert secret not in error


def test_an_unreadable_reference_ends_with_its_name(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "config.yaml").write_text(GOOD_YAML, encoding="utf-8")
    (tmp_path / ".env").write_text(GOOD_ENV, encoding="utf-8")
    (tmp_path / "box-tokens.yaml").write_text(GOOD_TOKENS, encoding="utf-8")
    folder = tmp_path / "data" / "box-1" / "references"
    folder.mkdir(parents=True)
    (folder / "bad.jpg").write_bytes(b"not a jpeg")
    assert main(["--config", "config.yaml"]) == 2
    assert "bad.jpg" in capsys.readouterr().err


class FailingPurge:
    """Counts ticks, and fails the first purge."""

    def __init__(self, stop, hours):
        self.stop, self.hours = stop, hours
        self.ticks, self.purges, self.seconds = 0, [], 0.0

    def tick(self):
        self.ticks += 1
        self.seconds += 1800
        if self.ticks >= self.hours * 2:
            self.stop.set()

    def purge(self, at):
        self.purges.append(self.seconds)
        if len(self.purges) == 1:
            raise OSError("folder in use")


def test_a_failed_purge_is_tried_again_in_an_hour_and_the_tick_still_runs(caplog):
    stop = threading.Event()
    fake = FailingPurge(stop, hours=30)
    run_ticks(fake, [fake], stop, clock=lambda: fake.seconds, every_s=0)
    assert fake.ticks == 60
    assert fake.purges == [0.0, 3600.0, 3600.0 + 86400.0]
    assert "purge" in caplog.text


def test_a_box_whose_purge_fails_does_not_keep_the_others_from_theirs():
    stop, purged = threading.Event(), []

    class Store:
        def __init__(self, error):
            self.error = error

        def purge(self, at):
            purged.append(self)
            if self.error:
                raise self.error

    class Pipeline:
        def tick(self):
            stop.set()

    stores = [Store(OSError("folder in use")), Store(None)]
    run_ticks(Pipeline(), stores, stop, clock=lambda: 0.0, every_s=0)
    assert purged == stores


@pytest.fixture
def setup_folder(tmp_path, monkeypatch):
    """A folder the program can start in, with a free HTTP port."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("MQTT_USERS", raising=False)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    (tmp_path / "config.yaml").write_text(GOOD_YAML + f"http_port: {port}\n", encoding="utf-8")
    (tmp_path / ".env").write_text(GOOD_ENV, encoding="utf-8")
    (tmp_path / "box-tokens.yaml").write_text(GOOD_TOKENS, encoding="utf-8")
    names = [name for name in ("SIGTERM", "SIGBREAK") if hasattr(signal, name)]
    handlers = {name: signal.getsignal(getattr(signal, name)) for name in names}
    yield port
    for name, handler in handlers.items():
        signal.signal(getattr(signal, name), handler)


@pytest.mark.parametrize("name", ["SIGTERM", "SIGBREAK", "SIGINT"])
def test_the_program_is_wired_and_shuts_down_in_order(name, setup_folder, monkeypatch):
    if not hasattr(signal, name):
        pytest.skip(f"no {name} here")
    events, published = [], []

    class Publisher:
        def __init__(self, config, passwords, on_reconnect):
            assert passwords == {"sonar-c1": "pw-one", "zone-c-1": "pw-two"}
            self.on_reconnect = on_reconnect

        def start(self):
            events.append("mqtt started")
            publishers.append(self)

        def stop(self):
            events.append("mqtt stopped")

        def health(self, node_id, message):
            published.append(node_id)

        def readings(self, message):
            pass

        def slots(self, zone_id, message):
            pass

    publishers = []
    ticking = threading.Event()

    def ticks(pipeline, stores, stop):
        ticking.set()
        stop.wait(10)
        events.append("timer ended" if stop.is_set() else "timer not told to stop")

    def run(server, sockets=None):
        assert ticking.wait(10)
        assert [sock.getsockname()[1] for sock in sockets] == [setup_folder]
        fields = {
            "box_id": "box-1",
            "seq": "1",
            "mode": "demo",
            "samples_mm": "[2600,2600,2600]",
            "rssi": "-60",
            "uptime_s": "5",
            "fw_version": "box-0.1",
        }
        headers = {"X-Box-Token": "0123456789abcdef0123"}
        with TestClient(server.config.app) as client:
            assert client.post("/box/v1/report", data=fields, headers=headers).status_code == 200
        publishers[0].on_reconnect("sonar-c1")
        events.append("served")
        if name != "SIGINT":  # as uvicorn does after its own shutdown
            number = getattr(signal, name)
            assert signal.getsignal(number) is signal.default_int_handler
            signal.raise_signal(number)
        raise KeyboardInterrupt

    monkeypatch.setattr(program, "MqttPublisher", Publisher)
    monkeypatch.setattr(program, "run_ticks", ticks)
    monkeypatch.setattr(uvicorn.Server, "run", run)
    assert main(["--config", "config.yaml"]) == 0
    assert events == ["mqtt started", "served", "timer ended", "mqtt stopped"]
    assert published == ["sonar-c1", "sonar-c1"]  # on first contact, and on reconnecting


def test_ctrl_c_while_starting_ends_quietly(setup_folder, monkeypatch):
    def interrupted(config):
        raise KeyboardInterrupt

    monkeypatch.setattr(program, "detectors_for", interrupted)
    assert main(["--config", "config.yaml"]) == 0
