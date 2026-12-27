"""Many boxes on one bridge: ten of them are one node to the platform, and a silent one
costs only its own bay."""

import csv
import logging
import threading

import pytest
from fakes import CAR_MM, EMPTY_MM, POLYGON, Box, FakeClock, FakePublisher

from box_bridge.camera import ChangeDetector
from box_bridge.config import BridgeConfig
from box_bridge.pipeline import Pipeline
from box_bridge.store import Store
from tools import scenes

CAR = scenes.jpeg(scenes.car(210))
EMPTY = scenes.jpeg(scenes.empty())
REFERENCES = [scenes.empty(1.0, seed=1)]


def zone(number, boxes, **changes):
    """Finger M<number>, with boxes a, b, c ... on its first bays."""
    return {
        "id": number,
        "class": "motorbike",
        "height_mm": 2600,
        "sonar_node": f"sonar-m{number}",
        "zone_node": "zone-m-1",
        "boxes": [
            {"id": name, "bay": f"M{number}-{index + 1:02}", "sensor_index": index}
            for index, name in enumerate(boxes)
        ],
    } | changes


class Lot:
    """The bridge with its boxes, on one clock."""

    def __init__(self, folder, *zones, blind=(), **settings):
        self.config = BridgeConfig(
            zones=list(zones),
            polygons={"motorbike": POLYGON},
            data_dir=folder,
            **settings,
        )
        self.clock, self.published = FakeClock(), FakePublisher()
        self.stores = {box.box_id: Store(box.data_dir) for box in self.config.boxes}
        self.detectors = {
            box.box_id: ChangeDetector(REFERENCES, box)
            for box in self.config.boxes
            if box.box_id not in blind
        }
        self.pipeline = Pipeline(
            self.config, self.published, self.detectors, self.stores, self.clock, self.clock.now
        )
        self.boxes = {
            box.box_id: Box(self.pipeline, self.published, self.clock, box.box_id)
            for box in self.config.boxes
        }

    def __getitem__(self, box_id):
        return self.boxes[box_id]

    def run(self, seconds, *box_ids, samples=EMPTY_MM, photo=EMPTY, **report):
        """These boxes report every 2 s, and the bridge ticks every second."""
        for second in range(seconds):
            if second % 2 == 0:
                for box_id in box_ids:
                    self[box_id].report(samples, photo=photo, **report)
            self.clock.seconds += 1
            self.pipeline.tick()

    def said(self, kind=None):
        """Every state sent since the last clear(), as (node, bay, state)."""
        found = []
        for sort, node_id, message in self.published.log:
            if sort == "readings":
                found += [(node_id, r.slot_id, r.raw_state.value) for r in message.readings]
            elif sort == "slots":
                found += [(node_id, s.slot_id, s.state.value) for s in message.slots]
        return [item for item in found if kind is None or item[0] == kind]

    def health(self, node_id):
        return [m for sort, node, m in self.published.log if sort == "health" and node == node_id]


@pytest.fixture
def lot(tmp_path):
    return Lot(tmp_path, zone(1, "abc"))


def test_each_box_speaks_for_its_own_bay_under_the_shared_logins(lot):
    lot["a"].settle(CAR_MM, photo=CAR)
    lot["b"].settle(EMPTY_MM, photo=EMPTY)
    assert lot.said() == [
        ("sonar-m1", "M1-01", "occupied"),
        ("zone-m-1", "M1-01", "occupied"),
        ("sonar-m1", "M1-02", "free"),
        ("zone-m-1", "M1-02", "free"),
    ]
    indices = [message.readings[0].sensor_index for message in lot.published.readings_sent]
    assert indices == [0, 1] and lot.published.zones == [1, 1]


def test_two_boxes_do_not_share_votes_or_numbers(lot):
    """One vote each is not two, and box b may send the number box a has just sent."""
    lot["a"].report(CAR_MM, seq=5)
    lot["b"].report(CAR_MM, seq=5)
    assert lot.said() == []
    lot.clock.seconds += 2
    lot["b"].report(CAR_MM, seq=6)
    assert lot.said() == [("sonar-m1", "M1-02", "occupied")]


def test_each_box_is_asked_for_photos_until_its_own_camera_has_a_state(lot):
    lot["a"].settle(EMPTY_MM, photo=EMPTY)
    assert lot["a"].report(EMPTY_MM).want_photo is False
    assert lot["b"].report(EMPTY_MM).want_photo is True


def test_the_boxes_of_a_row_get_different_turns(lot):
    waits = [lot[name].report(EMPTY_MM).measure_in_ms for name in "abc"]
    assert waits == [2000, 333, 667]


def test_a_zones_boxes_write_into_their_own_folders(lot, tmp_path):
    lot["a"].settle(CAR_MM, photo=CAR)
    assert (tmp_path / "a" / "events.csv").exists()
    assert len(list(tmp_path.glob("a/*/*/*.jpg"))) == 2
    assert list((tmp_path / "b").iterdir()) == []


# --- one of them goes silent ---------------------------------------------------------


@pytest.mark.parametrize("mode, limit", [("demo", 10), ("saver", 25)])
def test_a_silent_box_makes_only_its_own_bay_unknown(tmp_path, mode, limit):
    lot = Lot(tmp_path, zone(1, "abc"), mode=mode)
    lot.run(10, "a", "b", "c", mode=mode)
    lot["b"].report(EMPTY_MM, photo=EMPTY, mode=mode)  # its last
    lot.published.clear()
    lot.run(limit, "a", "c", mode=mode)
    assert lot.said() == []
    lot.run(1, "a", "c", mode=mode)
    assert lot.said() == [("sonar-m1", "M1-02", "unknown"), ("zone-m-1", "M1-02", "unknown")]
    [reading] = lot.published.readings_sent[-1].readings
    assert (reading.sensor_index, reading.distance_mm) == (1, 0)
    assert all(message.online for message in lot.health("sonar-m1") + lot.health("zone-m-1"))


def test_the_unknown_bay_is_said_every_minute_and_the_others_go_on(lot):
    lot.run(10, "a", "b", "c")
    lot.run(12, "a", "c")
    lot.published.clear()
    lot.run(120, "a", "c")
    sonar = lot.said("sonar-m1")
    assert sorted(sonar) == sorted(
        [("sonar-m1", bay, state) for bay, state in
         (("M1-01", "free"), ("M1-02", "unknown"), ("M1-03", "free"))] * 2
    )  # fmt: skip


def test_a_silent_box_is_an_event_and_a_log_line_once(lot, tmp_path, caplog):
    lot.run(10, "a", "b")
    lot.run(80, "a")
    with (tmp_path / "b" / "events.csv").open(newline="", encoding="utf-8") as file:
        rows = [(row["source"], row["state"]) for row in csv.DictReader(file)]
    assert rows == [("ultrasonic", "free"), ("camera", "free"), ("ultrasonic", "unknown"),
                    ("camera", "unknown")]  # fmt: skip
    [line] = [r.getMessage() for r in caplog.records if "silent" in r.getMessage()]
    assert "b" in line.split() and "M1-02" in line


def test_a_box_that_speaks_again_is_confirmed_from_scratch(lot):
    lot.run(10, "a", "b")
    lot.run(20, "a")
    lot.published.clear()
    lot["b"].report(CAR_MM, photo=CAR)
    assert lot.said() == []
    lot.clock.seconds += 2
    lot["b"].report(CAR_MM, photo=CAR)
    assert lot.said() == [("sonar-m1", "M1-02", "occupied"), ("zone-m-1", "M1-02", "occupied")]


def test_a_box_that_speaks_again_is_asked_for_photos_again(lot):
    lot.run(10, "a", "b")
    lot.run(20, "a")
    assert lot["b"].report(EMPTY_MM).want_photo is True


def test_when_the_last_box_goes_silent_the_logins_go_offline_once(lot):
    lot.run(10, "a", "b")
    lot.run(4, "a")
    lot.published.clear()
    lot.run(200)
    for node_id in ("sonar-m1", "zone-m-1"):
        assert [message.online for message in lot.health(node_id)].count(False) == 1
        assert lot.health(node_id)[-1].online is False
    # b fell silent while a was still heard, and nothing is said of a bay once offline.
    assert {bay for _, bay, _ in lot.said()} == {"M1-02"} and len(lot.said()) == 2


def test_the_first_box_back_brings_the_login_online_and_the_others_stay_unknown(lot):
    lot.run(10, "a", "b", "c")
    lot.run(15)
    lot.published.clear()
    lot.run(4, "a")
    assert lot.health("sonar-m1")[0].online is True
    assert lot.said("sonar-m1") == [
        ("sonar-m1", "M1-02", "unknown"),
        ("sonar-m1", "M1-03", "unknown"),
        ("sonar-m1", "M1-01", "free"),
    ]
    assert lot.published.log[0][0] == "health"  # online before any state


# --- one that never spoke -------------------------------------------------------------


def test_a_box_never_heard_is_given_its_time_and_then_its_bay_is_unknown(lot, caplog):
    """Its bay may still show what an earlier run of the bridge left there."""
    lot.run(10, "a", "b")
    assert {bay for _, bay, _ in lot.said()} == {"M1-01", "M1-02"}
    lot.published.clear()
    lot.run(2, "a", "b")
    assert lot.said() == [("sonar-m1", "M1-03", "unknown"), ("zone-m-1", "M1-03", "unknown")]
    [line] = [r.getMessage() for r in caplog.records if "not heard" in r.getMessage()]
    assert "c" in line.split()


def test_nothing_is_said_of_a_login_none_of_whose_boxes_ever_spoke(tmp_path):
    lot = Lot(tmp_path, zone(1, "a"), zone(2, "b", zone_node="zone-m-2"))
    lot.run(60, "a")
    assert lot.published.log and {node for _, node, _ in lot.published.log} == {
        "sonar-m1",
        "zone-m-1",
    }


def test_the_boxes_never_heard_are_named_in_one_line(tmp_path, caplog):
    lot = Lot(tmp_path, zone(1, "abcd"))
    lot.run(120, "a")
    [line] = [r.getMessage() for r in caplog.records if "not heard" in r.getMessage()]
    assert line.endswith("b, c, d")


# --- the login's heartbeat -------------------------------------------------------------


def test_the_heartbeat_speaks_for_all_the_logins_boxes(lot):
    lot["a"].report(EMPTY_MM, rssi=-50, uptime_s=900, fw_version="box-0.2")
    lot["b"].report(EMPTY_MM, rssi=-81, uptime_s=700, fw_version="box-0.1")
    lot["c"].report(EMPTY_MM, rssi=None, uptime_s=800, fw_version="box-0.2")
    lot.clock.seconds += 5
    lot.pipeline.tick()
    beat = lot.health("sonar-m1")[-1]
    assert (beat.rssi, beat.uptime_s, beat.fw_version) == (-81, 700, "box-0.1,box-0.2")


def test_a_silent_box_is_no_longer_in_the_heartbeat(lot):
    lot["b"].report(EMPTY_MM, rssi=-81, fw_version="box-0.1")
    lot.run(16, "a", rssi=-50, fw_version="box-0.2")
    beat = lot.health("sonar-m1")[-1]
    assert (beat.rssi, beat.fw_version) == (-50, "box-0.2")


def test_the_firmware_versions_fit_the_platforms_column(lot):
    """32 characters; the platform would refuse the whole heartbeat."""
    for name in "abc":
        lot[name].report(EMPTY_MM, fw_version=name * 20)
    lot.clock.seconds += 5
    lot.pipeline.tick()
    assert lot.health("sonar-m1")[0].fw_version == "a" * 20
    assert len(lot.health("sonar-m1")[-1].fw_version) == 32


def test_a_login_beats_every_5_s_however_many_boxes_it_has(lot):
    lot.run(61, "a", "b", "c")
    assert len(lot.health("sonar-m1")) == len(lot.health("zone-m-1")) == 13


# --- two zones on one camera login -----------------------------------------------------


@pytest.fixture
def pair(tmp_path):
    return Lot(tmp_path, zone(1, "a"), zone(2, "b"))


def test_a_state_goes_to_its_own_zone_though_the_login_is_shared(pair):
    pair["b"].settle(EMPTY_MM, photo=EMPTY)
    pair["a"].settle(EMPTY_MM, photo=EMPTY)
    assert pair.published.zones == [2, 1]


def test_a_shared_camera_login_stays_online_while_one_zone_has_a_box(pair):
    pair.run(10, "a", "b")
    pair.published.clear()
    pair.run(12, "a")
    assert pair.health("sonar-m2")[-1].online is False
    assert all(message.online for message in pair.health("zone-m-1"))
    # The sonar login has said it all by going offline; the camera login has not.
    assert pair.said() == [("zone-m-1", "M2-01", "unknown")]


def test_a_reconnect_sends_all_the_states_of_the_login(pair):
    pair.run(10, "a", "b")
    pair.published.clear()
    pair.pipeline.reconnected("zone-m-1")
    assert pair.said() == [("zone-m-1", "M1-01", "free"), ("zone-m-1", "M2-01", "free")]
    assert len(pair.health("zone-m-1")) == 1 and pair.health("sonar-m1") == []


def test_a_reconnect_says_unknown_of_a_silent_box_and_nothing_of_one_not_yet_missed(lot):
    lot.run(10, "a", "b", "c")
    lot.run(14, "a", "c")  # b is given up
    lot.clock.seconds += 7
    lot["a"].report(EMPTY_MM, photo=EMPTY)
    lot.clock.seconds += 2  # c is silent, but no tick has noticed
    lot.published.clear()
    lot.pipeline.reconnected("sonar-m1")
    assert lot.said() == [("sonar-m1", "M1-01", "free"), ("sonar-m1", "M1-02", "unknown")]


# --- who sends the camera's states -------------------------------------------------------


def test_a_zone_with_its_own_camera_computer_gets_no_camera_state_from_the_bridge(tmp_path):
    lot = Lot(tmp_path, zone(1, "ab", camera_from="zone_node"))
    lot.run(10, "a", "b", samples=CAR_MM, photo=CAR)
    assert lot["a"].report(CAR_MM).want_photo is False
    lot.run(30, "a")
    lot.run(30)
    lot.pipeline.reconnected("zone-m-1")
    assert {node for _, node, _ in lot.published.log} == {"sonar-m1"}
    assert list(tmp_path.glob("a/photos/*/*.jpg"))  # still there to look at


def test_a_box_without_references_has_no_camera_and_the_others_do(tmp_path):
    lot = Lot(tmp_path, zone(1, "ab"), blind="b")
    lot.run(30, "a", "b")
    lot.run(30, "a")
    assert {bay for _, bay, _ in lot.said("zone-m-1")} == {"M1-01"}
    assert {bay for _, bay, _ in lot.said("sonar-m1")} == {"M1-01", "M1-02"}


def test_the_camera_login_is_silent_while_only_a_box_without_references_speaks(tmp_path):
    lot = Lot(tmp_path, zone(1, "ab"), blind="b")
    lot.run(30, "b")
    assert lot.health("zone-m-1") == []


# --- they do not wait for each other -------------------------------------------------------


@pytest.mark.parametrize("slow", ["detector", "disk"])
def test_a_box_whose_photo_takes_long_does_not_hold_up_the_others(lot, monkeypatch, slow):
    inside, release = threading.Event(), threading.Event()
    owner, name = (
        (lot.detectors["a"], "observe") if slow == "detector" else (lot.stores["a"], "photo")
    )
    original = getattr(owner, name)

    def waiting(*args, **kwargs):
        inside.set()
        assert release.wait(5)
        return original(*args, **kwargs)

    monkeypatch.setattr(owner, name, waiting)
    holder = threading.Thread(target=lot["a"].report, args=(CAR_MM,), kwargs={"photo": CAR})
    holder.start()
    try:
        assert inside.wait(5)
        done = threading.Event()

        def others():
            lot["b"].settle(EMPTY_MM, photo=EMPTY)
            lot.pipeline.tick()
            done.set()

        threading.Thread(target=others, daemon=True).start()
        assert done.wait(5)
    finally:
        release.set()
    holder.join(5)
    assert not holder.is_alive()
    assert ("sonar-m1", "M1-02", "free") in lot.said()


def test_each_low_battery_is_warned_of(lot, caplog):
    caplog.set_level(logging.WARNING, logger="box_bridge.pipeline")
    for _ in range(2):
        for name in "ab":
            lot[name].report(EMPTY_MM, battery_mv=3300)
    assert [r.getMessage().split()[0] for r in caplog.records if "battery" in r.getMessage()] == [
        "a",
        "b",
    ]
