"""The bridge's configuration file and secrets."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from box_bridge.config import BridgeConfig, Secrets, load_config

BRIDGE = Path(__file__).resolve().parents[1]
VALID = {
    "height_mm": 2600,
    "polygon": [(0.1, 0.1), (0.9, 0.1), (0.5, 0.9)],
    "data_dir": "data",
}
SECRETS = {
    "box_token": "t" * 16,
    "mqtt_password_sonar": "sonar-password",
    "mqtt_password_zone": "zone-password",
}


def test_threshold_is_half_a_metre_above_the_floor():
    assert BridgeConfig(**VALID).threshold_mm == 2100


@pytest.mark.parametrize(
    "change",
    [
        {"heigth_mm": 2600},  # unknown key
        {"height_mm": 1999},
        {"height_mm": 4001},
        {"polygon": [(0.1, 0.1), (0.9, 0.9)]},
        {"polygon": [(0.1, 0.1), (1.2, 0.1), (0.5, 0.9)]},
        {"polygon": [(0.1, -0.1), (0.9, 0.1), (0.5, 0.9)]},
        {"t_free": 0.45},  # not below t_occupied
        {"min_brightness": 235.0},  # not below max_brightness
        {"mode": "turbo"},
        {"t_free": -0.1},  # a fill ratio is 0 to 1
        {"t_occupied": 1.1},
        {"measure_s": 0},  # the box would never sleep
        {"report_s": -1},
        {"mqtt_port": 0},
        {"mqtt_port": 65536},
        {"http_port": 0},
        {"http_port": 65536},
    ],
)
def test_a_wrong_config_is_refused(change):
    with pytest.raises(ValidationError):
        BridgeConfig(**(VALID | change))


def test_the_example_config_loads():
    config = load_config(BRIDGE / "config.example.yaml")
    assert (config.slot_code, config.threshold_mm, config.mqtt_port) == ("C1-1", 2100, 1893)


def test_secrets_are_read_from_dot_env(tmp_path, monkeypatch):
    for name in SECRETS:
        monkeypatch.delenv(name.upper(), raising=False)
    lines = [f"{name.upper()}={value}" for name, value in SECRETS.items()]
    (tmp_path / ".env").write_text("\n".join(lines), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert Secrets().model_dump() == SECRETS


def test_a_short_token_is_refused_without_being_printed():
    with pytest.raises(ValidationError) as error:
        Secrets(_env_file=None, **(SECRETS | {"box_token": "abcd1234"}))
    assert "box_token" in str(error.value) and "abcd1234" not in str(error.value)


@pytest.mark.parametrize("name", ["mqtt_password_sonar", "mqtt_password_zone"])
@pytest.mark.parametrize("value", ["", "CHANGEME", "CHANGEME_mqtt_sonar_c1"])
def test_an_unset_broker_password_is_refused(name, value):
    with pytest.raises(ValidationError, match=name):
        Secrets(_env_file=None, **(SECRETS | {name: value}))


def test_secrets_stay_out_of_repr():
    shown = repr(Secrets(_env_file=None, **SECRETS))
    assert not any(value in shown for value in SECRETS.values())


def test_a_relative_data_dir_starts_at_the_config_file_s_folder(tmp_path, monkeypatch):
    folder = tmp_path / "bridge"
    folder.mkdir()
    text = (BRIDGE / "config.example.yaml").read_text(encoding="utf-8")
    (folder / "config.yaml").write_text(text, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert load_config(Path("bridge/config.yaml")).data_dir.resolve() == tmp_path / "data"


def test_an_absolute_data_dir_is_kept(tmp_path):
    text = (BRIDGE / "config.example.yaml").read_text(encoding="utf-8")
    photos = (tmp_path / "photos").as_posix()
    path = tmp_path / "config.yaml"
    path.write_text(text.replace("data_dir: ../data", f"data_dir: {photos}"), encoding="utf-8")
    assert load_config(path).data_dir == tmp_path / "photos"


@pytest.mark.parametrize(
    "change, limit, lower",
    [
        ({"measure_s": 5}, "10 s", "lower measure_s"),
        ({"mode": "saver", "report_s": 30}, "25 s", "lower report_s or measure_s"),
        ({"mode": "saver", "measure_s": 2.5}, "25 s", "lower report_s or measure_s"),
    ],
)
def test_a_period_with_no_room_for_a_missed_report_is_refused(change, limit, lower):
    with pytest.raises(ValidationError) as error:
        BridgeConfig(**(VALID | change))
    assert limit in str(error.value) and lower in str(error.value)


@pytest.mark.parametrize(
    "change",
    [
        {"measure_s": 4.9},
        {"report_s": 30},  # the demo mode does not wait for report_s
        {"mode": "saver", "report_s": 10, "measure_s": 2.4},
        {"mode": "saver", "measure_s": 5, "report_s": 7},
    ],
)
def test_a_period_within_the_configured_mode_s_limit_is_accepted(change):
    BridgeConfig(**(VALID | change))
