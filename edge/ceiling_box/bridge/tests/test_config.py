"""The bridge's configuration file and secrets."""

from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError
from sp_schemas.enums import VehicleClass

from box_bridge.config import (
    BoxConfig,
    BridgeConfig,
    Secrets,
    load_config,
    load_tokens,
)

BRIDGE = Path(__file__).resolve().parents[1]
TRIANGLE = [(0.1, 0.1), (0.9, 0.1), (0.5, 0.9)]
BOX = {"box_id": "box-1", "height_mm": 2600, "polygon": TRIANGLE, "data_dir": "data"}


def zone(number=1, **changes):
    """A finger with two boxes on it."""
    return {
        "id": number,
        "class": "motorbike",
        "height_mm": 2400,
        "sonar_node": f"sonar-m{number}",
        "zone_node": f"zone-{number}",
        "boxes": [
            {"id": f"box-m{number}-01", "bay": f"M{number}-01", "sensor_index": 0},
            {"id": f"box-m{number}-02", "bay": f"M{number}-02", "sensor_index": 1},
        ],
    } | changes


def lot(*zones, **changes):
    return {
        "zones": list(zones) or [zone()],
        "polygons": {"motorbike": TRIANGLE},
        "data_dir": "data",
    } | changes


def refused(values) -> str:
    with pytest.raises(ValidationError) as error:
        BridgeConfig(**values)
    return str(error.value)


# --- one box as the bridge sees it ------------------------------------------------


def test_threshold_is_half_a_metre_above_the_floor():
    assert BoxConfig(**BOX).threshold_mm == 2100


@pytest.mark.parametrize(
    "change",
    [
        {"height_mm": 1999},
        {"height_mm": 4001},
        {"polygon": [(0.1, 0.1), (0.9, 0.9)]},
        {"polygon": [(0.1, 0.1), (1.2, 0.1), (0.5, 0.9)]},
        {"polygon": [(0.1, -0.1), (0.9, 0.1), (0.5, 0.9)]},
        {"sonar_index": 10},  # a sonar login has ten bays
        {"box_id": "../elsewhere"},  # it names a folder
        {"box_id": ""},
        {"box_id": "x" * 33},
    ],
)
def test_a_wrong_box_is_refused(change):
    with pytest.raises(ValidationError):
        BoxConfig(**(BOX | change))


# --- the file ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "change",
    [
        {"mqtt_hots": "x"},  # unknown key
        {"zones": []},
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
    BridgeConfig(**lot())
    refused(lot(**change))


def test_every_box_gets_its_zones_settings_and_its_own_folder():
    config = BridgeConfig(**lot(zone(1), zone(2), t_free=0.2, mode="saver"))
    assert [box.box_id for box in config.boxes] == [
        "box-m1-01", "box-m1-02", "box-m2-01", "box-m2-02",
    ]  # fmt: skip
    box = config.boxes[3]
    assert (box.slot_code, box.zone_id, box.sonar_index) == ("M2-02", 2, 1)
    assert (box.sonar_node_id, box.zone_node_id) == ("sonar-m2", "zone-2")
    assert (box.vehicle_class, box.height_mm) == (VehicleClass.MOTORBIKE, 2400)
    assert (box.camera_from, box.keep_all_photos) == ("bridge", False)
    assert (box.t_free, box.mode) == (0.2, "saver")
    assert box.polygon == TRIANGLE
    assert box.data_dir == Path("data") / "box-m2-02"


def test_a_box_can_differ_from_its_zone():
    own = [(0, 0), (1, 0), (1, 1)]
    boxes = [
        {"id": "a", "bay": "M1-01", "sensor_index": 0},
        {"id": "b", "bay": "M1-02", "sensor_index": 1, "height_mm": 2385, "polygon": own,
         "keep_all_photos": True},
    ]  # fmt: skip
    first, second = BridgeConfig(**lot(zone(boxes=boxes))).boxes
    assert (first.height_mm, first.keep_all_photos) == (2400, False)
    assert (second.height_mm, second.polygon, second.keep_all_photos) == (2385, own, True)


def test_a_bay_of_a_class_without_a_polygon_needs_its_own():
    assert "box-m1-01" in refused(lot(polygons={"car": TRIANGLE}))


@pytest.mark.parametrize(
    "second, named",
    [
        ({"id": "BOX-M1-01", "bay": "M1-02", "sensor_index": 1}, "box-m1-01"),  # one folder
        ({"id": "b", "bay": "M1-01", "sensor_index": 1}, "M1-01"),
        ({"id": "b", "bay": "M1-02", "sensor_index": 0}, "sonar-m1"),
    ],
    ids=["the same id", "the same bay", "the same index"],
)
def test_two_boxes_that_would_be_taken_for_one_are_refused(second, named):
    boxes = [{"id": "box-m1-01", "bay": "M1-01", "sensor_index": 0}, second]
    assert named.lower() in refused(lot(zone(boxes=boxes))).lower()


def test_two_zones_may_share_a_sonar_login_but_not_an_index():
    """The two car rows do: C1 has 0-4 and C2 5-9."""
    shared = {"sonar_node": "sonar-c1"}
    far = [{"id": "far", "bay": "C2-1", "sensor_index": 5}]
    BridgeConfig(**lot(zone(1, **shared), zone(2, **shared, boxes=far)))
    assert "sonar-c1" in refused(lot(zone(1, **shared), zone(2, **shared)))


def test_a_zone_is_listed_once():
    again = zone(1, boxes=[{"id": "far", "bay": "M1-09", "sensor_index": 8}])
    assert "zone 1" in refused(lot(zone(1), again))


def test_zones_that_share_a_camera_login_agree_on_who_sends():
    """The heartbeat and the last will belong to the login: two senders would take
    each other's zone offline."""
    shared = {"zone_node": "zone-m-1"}
    mixed = lot(zone(1, **shared), zone(2, **shared, camera_from="zone_node"))
    message = refused(mixed)
    assert "zone-m-1" in message and "camera_from" in message
    both = {**shared, "camera_from": "zone_node"}
    assert BridgeConfig(**lot(zone(1, **both), zone(2, **both))).logins == ("sonar-m1", "sonar-m2")


def test_the_bridge_logs_in_only_as_the_nodes_it_speaks_for():
    config = BridgeConfig(**lot(zone(1), zone(2, camera_from="zone_node")))
    assert config.logins == ("sonar-m1", "sonar-m2", "zone-1")


@pytest.mark.parametrize("sender", ["both", "", "pi"])
def test_the_camera_has_one_of_two_senders(sender):
    refused(lot(zone(camera_from=sender)))


def test_with_neighbours_the_period_must_hold_six_turns():
    message = refused(lot(measure_s=1.7))
    assert "1.8" in message and "measure_s" in message
    BridgeConfig(**lot(measure_s=1.8))
    alone = zone(boxes=[{"id": "a", "bay": "M1-01", "sensor_index": 0}])
    BridgeConfig(**lot(alone, measure_s=1.0))


def test_one_box_is_found_without_a_name_and_one_of_many_by_its_name():
    alone = BridgeConfig(**lot(zone(boxes=[{"id": "a", "bay": "M1-01", "sensor_index": 0}])))
    assert alone.box(None).box_id == "a"
    many = BridgeConfig(**lot())
    assert many.box("box-m1-02").slot_code == "M1-02"
    with pytest.raises(ValueError, match="--box"):
        many.box(None)
    with pytest.raises(ValueError, match="box-m9-01"):
        many.box("box-m9-01")


def test_the_example_config_is_one_car_bay():
    config = load_config(BRIDGE / "config.example.yaml")
    box = config.box(None)
    assert (box.box_id, box.slot_code, box.threshold_mm) == ("box-1", "C1-1", 2100)
    assert (config.mqtt_port, config.logins) == (1893, ("sonar-c1", "zone-c-1"))


def config_file(folder, **changes):
    folder.mkdir(exist_ok=True)
    values = lot(**changes) | {"polygons": {"motorbike": [list(p) for p in TRIANGLE]}}
    path = folder / "config.yaml"
    path.write_text(yaml.safe_dump(values), encoding="utf-8")
    return path


def test_a_relative_data_dir_starts_at_the_config_file_s_folder(tmp_path, monkeypatch):
    config_file(tmp_path / "bridge", data_dir="../data")
    monkeypatch.chdir(tmp_path)
    config = load_config(Path("bridge/config.yaml"))
    assert config.data_dir.resolve() == tmp_path / "data"
    assert config.boxes[0].data_dir.resolve() == tmp_path / "data" / "box-m1-01"


def test_an_absolute_data_dir_is_kept(tmp_path):
    path = config_file(tmp_path / "bridge", data_dir=(tmp_path / "photos").as_posix())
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
    message = refused(lot(**change))
    assert limit in message and lower in message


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
    BridgeConfig(**lot(**change))


# --- the broker's passwords ----------------------------------------------------------

USERS = "sonar-m1:first-secret,zone-m-1:second:secret,sonar-m2:CHANGEME_mqtt_sonar_m2"


def test_passwords_are_read_from_dot_env_in_the_platforms_format(tmp_path, monkeypatch):
    monkeypatch.delenv("MQTT_USERS", raising=False)
    (tmp_path / ".env").write_text(f"MQTT_USERS={USERS}", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert Secrets().passwords(["sonar-m1", "zone-m-1"]) == {
        "sonar-m1": "first-secret",
        "zone-m-1": "second:secret",  # split at the first colon, as the broker does
    }


@pytest.mark.parametrize("login", ["sonar-m2", "sonar-m3"], ids=["a placeholder", "not there"])
def test_a_login_without_a_password_is_named_and_no_password_is_shown(login):
    with pytest.raises(ValueError, match=login) as error:
        Secrets(_env_file=None, mqtt_users=USERS).passwords(["sonar-m1", login])
    assert "secret" not in str(error.value) and "CHANGEME_" not in str(error.value)


def test_no_passwords_at_all_is_refused(monkeypatch):
    monkeypatch.delenv("MQTT_USERS", raising=False)
    with pytest.raises(ValidationError, match="mqtt_users"):
        Secrets(_env_file=None)


def test_secrets_stay_out_of_repr():
    assert "secret" not in repr(Secrets(_env_file=None, mqtt_users=USERS))


# --- the boxes' tokens ------------------------------------------------------------------

GOOD = {"box-1": "a" * 16, "box-2": "b" * 32}


def tokens_file(folder, text):
    path = folder / "box-tokens.yaml"
    path.write_text(text if isinstance(text, str) else yaml.safe_dump(text), encoding="utf-8")
    return path


def test_every_box_has_its_own_token(tmp_path):
    path = tokens_file(tmp_path, GOOD | {"box-gone": "c" * 16})
    assert load_tokens(path, ["box-1", "box-2"]) == GOOD  # one taken down opens nothing


@pytest.mark.parametrize(
    "tokens, named",
    [
        ({"box-1": "a" * 16}, "box-2"),
        (GOOD | {"box-2": "a" * 15}, "box-2"),
        (GOOD | {"box-2": "a" * 65}, "box-2"),
        (GOOD | {"box-2": 'quote"' + "b" * 16}, "box-2"),  # it goes into a C string
        (GOOD | {"box-2": 1234567890123456}, "box-2"),
        (GOOD | {"box-2": "a" * 16}, "box-2"),  # the same as box-1's
        ("just text", "box-tokens.yaml"),
        ("", "box-1"),
    ],
)
def test_a_wrong_token_is_named_by_its_box_and_not_shown(tmp_path, tokens, named):
    path = tokens_file(tmp_path, tokens)
    with pytest.raises(ValueError, match=named) as error:
        load_tokens(path, ["box-1", "box-2"])
    for secret in ("a" * 15, "b" * 16, "1234567890", "just text"):
        assert secret not in str(error.value)
