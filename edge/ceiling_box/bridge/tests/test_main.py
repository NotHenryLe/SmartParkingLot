"""The program around the parts: what it starts with, its timer and its way of refusing."""

import logging
import threading

import numpy as np
import pytest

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
