"""The program around the parts: what it starts with, its timer and its way of refusing."""

import logging
import signal
import socket
import threading

import numpy as np
import pytest
import uvicorn
from fastapi.testclient import TestClient

from box_bridge import __main__ as program
from box_bridge.__main__ import detector_for, main, run_ticks
from box_bridge.camera import ChangeDetector
from box_bridge.config import BridgeConfig
from tools import scenes

POLYGON = [(0.1, 0.15), (0.9, 0.15), (0.9, 0.95), (0.1, 0.95)]


@pytest.fixture
def config(tmp_path):
    return BridgeConfig(height_mm=2600, polygon=POLYGON, data_dir=tmp_path)


def save_reference(config, image):
    folder = config.data_dir / "references"
    folder.mkdir()
    (folder / "empty.jpg").write_bytes(scenes.jpeg(image))


def test_without_references_the_sonar_works_alone(config, caplog):
    assert detector_for(config) is None
    (record,) = caplog.records
    assert record.levelname == "WARNING" and "references" in record.message


def test_textured_references_start_the_camera(config, caplog):
    save_reference(config, scenes.empty())
    assert isinstance(detector_for(config), ChangeDetector)
    assert not caplog.records


def test_a_floor_too_smooth_to_judge_leaves_the_sonar_alone(config, caplog):
    save_reference(config, np.full((480, 640), 110, np.uint8))
    assert detector_for(config) is None
    (record,) = caplog.records
    assert record.levelname == "ERROR"
    assert "markings" in record.message and "reference photos" in record.message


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
    run_ticks(ticked, ticked, stop, clock=lambda: ticked.seconds, every_s=0)
    assert ticked.left == 0
    assert len(ticked.purges) == purges
    failures = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(failures) == (1 if step == 1.0 else 3)  # one in ten minutes at most


GOOD_YAML = "height_mm: 2600\npolygon: [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9]]\ndata_dir: data\n"
GOOD_ENV = "BOX_TOKEN=0123456789abcdef0123\nMQTT_PASSWORD_SONAR=pw-one\nMQTT_PASSWORD_ZONE=pw-two\n"


@pytest.mark.parametrize(
    "yaml_text, env_text, expected",
    [
        (None, GOOD_ENV, "config.yaml"),
        ("height_mm: [", GOOD_ENV, "config.yaml"),
        ("just text", GOOD_ENV, "config.yaml"),
        (GOOD_YAML + "mqtt_host: ''\n", GOOD_ENV, "mqtt_host"),
        (GOOD_YAML + "tpyo: 1\n", GOOD_ENV, "tpyo"),
        (GOOD_YAML, None, "box_token"),
        (GOOD_YAML, "BOX_TOKEN=short-secret\n", "box_token"),
        (GOOD_YAML, GOOD_ENV.replace("pw-two", "CHANGEME-secret"), "mqtt_password_zone"),
    ],
)
def test_a_wrong_setup_ends_with_a_short_message_and_no_secret(
    yaml_text, env_text, expected, tmp_path, monkeypatch, capsys
):
    monkeypatch.chdir(tmp_path)
    for name in ("BOX_TOKEN", "MQTT_PASSWORD_SONAR", "MQTT_PASSWORD_ZONE"):
        monkeypatch.delenv(name, raising=False)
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
    folder = tmp_path / "data" / "references"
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
    run_ticks(fake, fake, stop, clock=lambda: fake.seconds, every_s=0)
    assert fake.ticks == 60
    assert fake.purges == [0.0, 3600.0, 3600.0 + 86400.0]
    assert "purge" in caplog.text


@pytest.fixture
def setup_folder(tmp_path, monkeypatch):
    """A folder the program can start in, with a free HTTP port."""
    monkeypatch.chdir(tmp_path)
    for name in ("BOX_TOKEN", "MQTT_PASSWORD_SONAR", "MQTT_PASSWORD_ZONE"):
        monkeypatch.delenv(name, raising=False)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    (tmp_path / "config.yaml").write_text(GOOD_YAML + f"http_port: {port}\n", encoding="utf-8")
    (tmp_path / ".env").write_text(GOOD_ENV, encoding="utf-8")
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
        def __init__(self, config, secrets, on_reconnect):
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

        def slots(self, message):
            pass

    publishers = []
    ticking = threading.Event()

    def ticks(pipeline, store, stop):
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

    monkeypatch.setattr(program, "detector_for", interrupted)
    assert main(["--config", "config.yaml"]) == 0
