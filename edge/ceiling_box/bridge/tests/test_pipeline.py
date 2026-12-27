"""The pipeline: two branches that never look at each other, and an honest offline."""

import csv
import logging
import threading
from datetime import UTC, datetime
from unittest.mock import ANY

import pytest
from fakes import CAR_MM, EMPTY_MM, Box, FakeClock, FakePublisher, one_box
from sp_schemas.enums import Source

from box_bridge.camera import ChangeDetector
from box_bridge.pipeline import Pipeline
from box_bridge.store import Store
from tools import scenes

CAR = scenes.jpeg(scenes.car(210))
EMPTY = scenes.jpeg(scenes.empty())


@pytest.fixture
def lot(tmp_path):
    return one_box(tmp_path)


@pytest.fixture
def config(lot):
    """The box's own part of it."""
    return lot.box(None)


def make_box(lot, detector):
    clock, published = FakeClock(), FakePublisher()
    stores = {"box-1": Store(lot.box(None).data_dir)}
    detectors = {"box-1": detector} if detector else {}
    pipeline = Pipeline(lot, published, detectors, stores, clock, clock.now)
    return Box(pipeline, published, clock)


@pytest.fixture
def box(lot, config):
    references = [scenes.empty(gain, seed=1) for gain in (1.0, 0.6, 1.4)]
    return make_box(lot, ChangeDetector(references, config))


@pytest.fixture
def box_without_detector(lot):
    return make_box(lot, None)


def rows(path):
    with path.open(newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def test_two_reports_confirm_and_publish_both_sources(box):
    box.report(CAR_MM, photo=CAR)
    assert box.states() == []
    box.advance(2)
    box.report(CAR_MM, photo=CAR)
    assert box.states() == [("sonar-c1", "occupied", 1150), ("zone-c-1", "occupied", ANY)]
    sensor, zone = box.published.readings_sent[-1], box.published.slots_sent[-1]
    assert (sensor.sim, sensor.readings[0].slot_id, sensor.readings[0].sensor_index) == (
        False,
        "C1-1",
        0,
    )
    assert (zone.source, zone.slots[0].slot_id, zone.sim) == (Source.CAMERA, "C1-1", False)
    assert sensor.ts == zone.ts == box.clock.now() and sensor.event_id != zone.event_id
    assert zone.slots[0].fill_ratio >= 0.45
    assert box.published.zones == [6]


def test_the_branches_do_not_copy_each_other(box):
    box.settle(CAR_MM, photo=EMPTY)
    assert box.last("sonar-c1") == "occupied" and box.last("zone-c-1") == "free"


def test_a_confirmed_state_is_repeated_every_60_s_and_not_before(box):
    box.settle(EMPTY_MM, photo=EMPTY)
    n = len(box.states())
    box.keep_reporting(58)
    assert len(box.states()) == n
    box.keep_reporting(4)
    assert len(box.states()) == n + 2


def test_the_repeat_comes_from_tick_alone(box):
    box.settle(EMPTY_MM, mode="saver")
    box.published.clear()
    for _ in range(6):  # a report every 10 s, a tick every second
        box.report(EMPTY_MM, mode="saver")
        for _ in range(10):
            box.advance(1)
            box.tick()
    assert box.states() == [("sonar-c1", "free", 2600)]


def test_a_repeat_carries_the_measurement_that_agrees_with_its_state(box):
    box.settle(CAR_MM)
    box.advance(2)
    box.report(EMPTY_MM)  # one stray vote: the state stays occupied
    box.published.clear()
    box.pipeline.reconnected("sonar-c1")
    assert box.states() == [("sonar-c1", "occupied", 1150)]


def test_heartbeats_every_5_s_only_while_the_box_is_heard(box):
    box.tick()
    assert box.health() == []  # a node is not online before the box is heard
    box.settle(EMPTY_MM)
    box.keep_reporting(20)
    assert 4 <= box.count_online("sonar-c1") <= 5
    assert box.count_online("zone-c-1") == box.count_online("sonar-c1")


def test_reports_alone_keep_the_heartbeat_and_the_repeat_going(box):
    box.settle(EMPTY_MM)
    for _ in range(35):  # 70 s of reports and not one tick
        box.advance(2)
        box.report(EMPTY_MM)
    assert box.count_online("sonar-c1") >= 12
    assert box.states() == [("sonar-c1", "free", 2600)] * 2


def test_in_the_saver_mode_tick_keeps_the_heartbeat_going(box):
    box.report(EMPTY_MM, mode="saver")
    for _ in range(10):
        box.advance(1)
        box.tick()
    assert box.count_online("sonar-c1") == 3  # at 0, 5 and 10 s


def test_the_first_heartbeat_describes_the_box_and_goes_before_the_states(box):
    box.settle(EMPTY_MM)
    assert [kind for kind, _, _ in box.published.log][:3] == ["health", "health", "readings"]
    first = box.health("sonar-c1")[0]
    assert (first.node_id, first.online, first.sim, first.ts) == (
        "sonar-c1",
        True,
        False,
        datetime(2026, 12, 22, 8, 0, tzinfo=UTC),  # when it was first heard
    )
    assert (first.rssi, first.uptime_s, first.fw_version) == (-60, 100, "box-0.1")


@pytest.mark.parametrize("mode, limit", [("demo", 10), ("saver", 25)])
def test_a_silent_box_takes_both_nodes_offline_once(box, mode, limit):
    box.settle(EMPTY_MM, mode=mode, photo=EMPTY)
    box.advance(limit - 1)
    box.tick()
    assert box.count_offline() == 0
    box.advance(2)
    box.tick()
    box.tick()
    assert box.count_offline("sonar-c1") == box.count_offline("zone-c-1") == 1
    offline = box.last_health("sonar-c1")
    assert offline.ts is None and offline.node_id is None  # as the mock and the LWT
    box.report(EMPTY_MM, photo=EMPTY)
    box.advance(2)
    box.report(EMPTY_MM, photo=EMPTY)
    assert box.last_health("sonar-c1").online and box.states()[-2:] == [
        ("sonar-c1", "free", 2600),
        ("zone-c-1", "free", ANY),
    ]  # confirmed again from scratch


def test_a_box_that_only_repeats_a_report_is_not_heard(box):
    box.report(EMPTY_MM, seq=1, uptime_s=100)
    for _ in range(5):  # the same report again, up to 10 s
        box.advance(2)
        box.report(EMPTY_MM, seq=1, uptime_s=100)
        box.tick()
    assert box.count_offline() == 0
    box.advance(1)
    box.tick()
    assert box.count_offline("sonar-c1") == 1


def test_a_publisher_that_raises_leaves_no_state_of_the_lost_box(box, monkeypatch):
    box.settle(CAR_MM, photo=CAR)
    box.advance(11)

    def broken(node_id, message):
        raise RuntimeError("broker gone")

    with monkeypatch.context() as patch:
        patch.setattr(box.published, "health", broken)
        with pytest.raises(RuntimeError):
            box.tick()
    box.published.clear()
    box.report(CAR_MM)
    box.pipeline.reconnected("sonar-c1")
    box.pipeline.reconnected("zone-c-1")
    assert box.states() == []  # both branches confirm again from scratch


@pytest.mark.parametrize("entry", ["handle", "tick", "reconnected"])
def test_one_thread_at_a_time_is_inside_the_pipeline(box, monkeypatch, entry):
    inside, release, done = threading.Event(), threading.Event(), threading.Event()
    publish = box.published.health

    def blocking(node_id, message):
        if not inside.is_set():  # only the first caller is held
            inside.set()
            release.wait(5)
        publish(node_id, message)

    monkeypatch.setattr(box.published, "health", blocking)
    calls = {
        "handle": lambda: box.report(EMPTY_MM),
        "tick": box.tick,
        "reconnected": lambda: box.pipeline.reconnected("sonar-c1"),
    }

    def second():
        calls[entry]()
        done.set()

    holder = threading.Thread(target=calls["handle"], daemon=True)
    intruder = threading.Thread(target=second, daemon=True)
    holder.start()
    try:
        assert inside.wait(5)
        intruder.start()
        assert not done.wait(0.5)  # it waits for the first to leave
    finally:
        release.set()
    assert done.wait(5)
    holder.join(5)
    assert not holder.is_alive()


def test_a_report_after_a_silence_nobody_ticked_through_starts_afresh(box):
    box.settle(CAR_MM)
    box.published.clear()
    box.advance(30)
    box.report(CAR_MM)
    assert box.states() == [] and box.count_offline("sonar-c1") == 1
    assert box.last_health("sonar-c1").online


def test_reconnecting_to_the_broker_republishes_at_once(box):
    box.settle(CAR_MM, photo=CAR)
    box.published.clear()
    box.pipeline.reconnected("sonar-c1")
    assert box.last_health("sonar-c1").online and box.states() == [("sonar-c1", "occupied", 1150)]
    box.published.clear()
    box.pipeline.reconnected("zone-c-1")
    assert box.nodes_heard() == {"zone-c-1"} and box.last("zone-c-1") == "occupied"


def sent_for(box, node_id):
    """The kinds of message published for one node, in order."""
    return [kind for kind, node, _ in box.published.log if node == node_id]


@pytest.mark.parametrize("node_id, other", [("sonar-c1", "zone-c-1"), ("zone-c-1", "sonar-c1")])
def test_after_a_reconnect_the_state_goes_again_with_the_nodes_next_heartbeat(
    box, config, node_id, other
):
    # The backend may subscribe after the bridge is back and miss the first send.
    box.settle(CAR_MM, photo=CAR)
    box.keep_reporting(9)  # the shared 5 s beat is due in a second
    events = rows(config.data_dir / "events.csv")
    box.published.clear()
    box.pipeline.reconnected(node_id)
    kind = "readings" if node_id == "sonar-c1" else "slots"
    assert sent_for(box, node_id) == ["health", kind]
    box.keep_reporting(4)
    assert sent_for(box, node_id) == ["health", kind]
    box.keep_reporting(1)
    assert sent_for(box, node_id) == ["health", kind] * 2
    assert kind not in sent_for(box, other) and "readings" not in sent_for(box, other)
    assert rows(config.data_dir / "events.csv") == events
    box.published.clear()
    box.keep_reporting(59)
    assert kind not in sent_for(box, node_id)  # then the 60 s rhythm
    box.keep_reporting(1)
    assert sent_for(box, node_id).count(kind) == 1


def test_a_box_lost_before_that_heartbeat_has_nothing_sent_again(box):
    box.settle(CAR_MM, photo=CAR)
    box.advance(8)
    box.pipeline.reconnected("sonar-c1")
    box.published.clear()
    for _ in range(20):
        box.advance(1)
        box.tick()
    assert box.states() == [] and box.count_online("sonar-c1") == 0


@pytest.mark.parametrize("silence", [None, 11], ids=["never heard", "lost, not yet ticked"])
def test_reconnecting_publishes_nothing_for_a_box_that_is_not_there(box, silence):
    if silence:
        box.settle(CAR_MM, photo=CAR)
        box.advance(silence)
        box.published.clear()
    box.pipeline.reconnected("sonar-c1")
    box.pipeline.reconnected("zone-c-1")
    assert box.published.log == []


def test_a_repeated_seq_is_dropped_but_a_restarted_box_is_heard(box):
    box.report(CAR_MM, seq=7, uptime_s=70)
    box.report(CAR_MM, seq=7, uptime_s=70)
    assert box.states() == []  # one vote, not two
    box.report(CAR_MM, seq=0, uptime_s=1)
    box.report(CAR_MM, seq=1, uptime_s=3)
    assert box.last("sonar-c1") == "occupied"


def test_a_restarted_box_votes_anew_but_keeps_its_states(box):
    box.report(CAR_MM, seq=7, uptime_s=70)
    box.report(CAR_MM, seq=0, uptime_s=1)
    assert box.states() == []  # the vote from before the restart is gone
    box.report(CAR_MM, seq=1, uptime_s=3)
    box.published.clear()
    box.report(EMPTY_MM, seq=0, uptime_s=2)
    box.pipeline.reconnected("sonar-c1")
    assert box.states() == [("sonar-c1", "occupied", 1150)]


def test_the_reply_carries_the_config(box):
    reply = box.report(EMPTY_MM, mode="saver")
    assert reply.model_dump() == {
        "mode": "demo",  # the config's, not the box's
        "measure_s": 2.0,
        "report_s": 10.0,
        "threshold_mm": 2100,
        "want_photo": True,
        "measure_in_ms": 2000,  # it measures first in the period, which starts now
    }


def test_the_wait_for_its_turn_is_counted_from_the_reply_and_not_from_the_report(
    lot, config, monkeypatch
):
    """Judging a photo and writing it down take time."""
    clock, published = FakeClock(), FakePublisher()
    detector = ChangeDetector([scenes.empty(1.0, seed=1)], config)
    stores = {"box-1": Store(config.data_dir)}
    box = Box(Pipeline(lot, published, {"box-1": detector}, stores, clock, clock.now), published,
              clock)  # fmt: skip
    observe, photo = detector.observe, stores["box-1"].photo

    def slow_observe(jpeg):
        box.advance(0.3)
        return observe(jpeg)

    def slow_photo(*args, **kwargs):
        box.advance(0.2)
        return photo(*args, **kwargs)

    monkeypatch.setattr(detector, "observe", slow_observe)
    monkeypatch.setattr(stores["box-1"], "photo", slow_photo)
    assert box.report(EMPTY_MM, photo=EMPTY).measure_in_ms == 1500


def test_a_photo_of_a_change_is_kept_whichever_source_saw_it(box, config):
    """Kept photos are the ones worth another look; the rest go after ten minutes."""
    box.settle(EMPTY_MM, photo=EMPTY)  # confirmed by the second photo
    box.advance(2)
    box.report(EMPTY_MM, photo=EMPTY)
    for _ in range(2):
        box.advance(2)
        box.report(CAR_MM, photo=EMPTY)  # the sonar changes, the camera does not
    kept = [path.name for path in sorted(config.data_dir.glob("photos/*/*.jpg"))]
    assert kept == ["080000-1.jpg", "080002-1.jpg", "080008-1.jpg"]  # the first ever, and two
    assert len(list(config.data_dir.glob("recent/*/*.jpg"))) == 2


def test_the_reply_asks_for_photos_until_the_camera_has_a_state(box):
    assert box.report(EMPTY_MM, photo=None).want_photo is True
    box.settle(EMPTY_MM, photo=EMPTY)
    assert box.report(EMPTY_MM, photo=None).want_photo is False


def wanted(box, seconds, photo=None):
    """The seconds, of the next `seconds`, whose reply asks for a photo."""
    found = []
    for second in range(0, seconds, 2):
        if box.report(EMPTY_MM, photo=photo).want_photo:
            found.append(second)
        box.advance(2)
    return found


@pytest.mark.parametrize(
    "photo",
    [None, scenes.jpeg(scenes.car(210))],
    ids=["no photos", "dead zone"],
)
def test_a_camera_without_a_state_does_not_drain_the_box(box, monkeypatch, photo):
    monkeypatch.setattr(ChangeDetector, "_fill_ratio", lambda self, image: 0.35)
    assert wanted(box, 130, photo) == [0, 2, 4, 64, 124]


def test_a_lost_box_is_asked_for_photos_afresh(box):
    wanted(box, 10)
    box.advance(30)
    assert wanted(box, 10) == [0, 2, 4]


def test_a_restarted_box_is_asked_for_photos_afresh(box):
    wanted(box, 10)
    replies = [box.report(EMPTY_MM, uptime_s=uptime).want_photo for uptime in (1, 3, 5, 7)]
    assert replies == [True, True, True, False]


def test_a_broken_photo_does_not_stop_the_sonar(box):
    box.settle(CAR_MM, photo=b"\xff\xd8broken")
    assert box.last("sonar-c1") == "occupied" and box.last("zone-c-1") == "unknown"
    assert box.published.slots_sent[-1].slots[0].fill_ratio is None


def test_no_echo_is_published_as_unknown_with_zero_distance(box):
    for _ in range(3):
        box.report([None] * 5)
        box.advance(2)
    assert box.states() == [("sonar-c1", "unknown", 0)]


def test_without_references_the_zone_node_stays_silent(box_without_detector):
    box = box_without_detector
    box.settle(CAR_MM, photo=CAR)
    assert box.nodes_heard() == {"sonar-c1"}
    assert box.report(CAR_MM).want_photo is False
    box.advance(11)
    box.tick()
    box.pipeline.reconnected("zone-c-1")
    assert box.nodes_heard() == {"sonar-c1"}


def test_without_references_photos_are_still_kept(box_without_detector, config):
    box_without_detector.report(EMPTY_MM, photo=EMPTY)  # where references come from
    [photo] = config.data_dir.glob("photos/2026-12-22/*.jpg")
    assert photo.read_bytes() == EMPTY


def test_events_record_changes_and_losses_not_repeats(box, config):
    box.settle(CAR_MM, photo=CAR)
    box.keep_reporting(62)
    box.advance(11)
    box.tick()
    events = rows(config.data_dir / "events.csv")
    assert [(row["source"], row["state"], row["value"] != "") for row in events] == [
        ("ultrasonic", "occupied", True),
        ("camera", "occupied", True),
        ("ultrasonic", "unknown", False),
        ("camera", "unknown", False),
    ]


def test_every_accepted_report_is_written_down(box, config):
    box.report(CAR_MM, photo=CAR, seq=4, uptime_s=50)
    box.report(CAR_MM, photo=CAR, seq=4, uptime_s=50)  # a duplicate
    box.advance(2)
    box.report([None, None, 1150, None, None], mode="saver", battery_mv=None)
    first, second = rows(config.data_dir / "reports-2026-12-22.csv")
    assert first == {
        "ts": "2026-12-22T08:00:00+00:00",
        "seq": "4",
        "mode": "demo",
        "median_mm": "1150",
        "valid_samples": "5",
        "battery_mv": "3900",
        "rssi": "-60",
        "uptime_s": "50",
        "fill_ratio": first["fill_ratio"],
        "camera_reason": "ok",
    }
    assert float(first["fill_ratio"]) >= 0.45
    assert [second[name] for name in ("median_mm", "valid_samples", "battery_mv")] == ["", "1", ""]
    assert (second["fill_ratio"], second["camera_reason"], second["mode"]) == ("", "", "saver")
    assert len(list(config.data_dir.glob("photos/*/*.jpg"))) == 1


def test_a_full_disk_stops_neither_voting_nor_publishing(box, monkeypatch, caplog):
    def full(*args, **kwargs):
        raise OSError(28, "No space left on device")

    for name in ("photo", "event", "report"):
        monkeypatch.setattr(Store, name, full)
    box.settle(CAR_MM, photo=CAR)
    assert box.states() == [("sonar-c1", "occupied", 1150), ("zone-c-1", "occupied", ANY)]
    box.advance(11)
    box.tick()
    assert box.count_offline() == 2
    assert "No space left on device" in caplog.text


def test_disk_errors_are_logged_every_10_minutes_at_most(box, monkeypatch, caplog):
    def full(*args, **kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(Store, "report", full)
    for _ in range(301):  # 602 s
        box.report(EMPTY_MM)
        box.advance(2)
    assert caplog.text.count("No space left on device") == 2


def test_no_echo_is_an_empty_value_in_events(box, config):
    for _ in range(3):
        box.report([None] * 5)
        box.advance(2)
    [event] = rows(config.data_dir / "events.csv")
    assert (event["state"], event["value"]) == ("unknown", "")
    assert box.published.readings_sent[-1].readings[0].distance_mm == 0


def test_a_low_battery_is_warned_of_every_10_minutes_at_most(box, caplog):
    caplog.set_level(logging.WARNING, logger="box_bridge.pipeline")
    for _ in range(301):  # 602 s
        box.report(EMPTY_MM, battery_mv=3399)
        box.advance(2)
    assert caplog.text.count("battery") == 2
    caplog.clear()
    box.advance(600)
    box.report(EMPTY_MM, battery_mv=3400)
    assert "battery" not in caplog.text


# --- the camera's evidence expires -------------------------------------------


def zone_states(box):
    return [state for node, state, _ in box.states() if node == "zone-c-1"]


def camera_events(config):
    events = rows(config.data_dir / "events.csv")
    return [(row["state"], row["value"] != "") for row in events if row["source"] == "camera"]


def photos_stop(box, mode="demo"):
    """A confirmed car, with the last photo at 2 s; then a report without one at 3 s."""
    box.settle(CAR_MM, photo=CAR, mode=mode)
    box.advance(1)
    box.report(CAR_MM, mode=mode)


def test_the_camera_state_expires_30_s_after_the_last_photo(box, config, caplog):
    photos_stop(box)
    box.keep_reporting(29)  # to 32 s: exactly the limit
    assert set(zone_states(box)) == {"occupied"}
    box.published.clear()
    box.advance(1)
    box.tick()
    assert [s for s in box.states() if s[0] == "zone-c-1"] == [("zone-c-1", "unknown", None)]
    assert box.count_offline() == 0
    assert camera_events(config) == [("occupied", True), ("unknown", False)]
    assert caplog.text.count("check the camera") == 1


def test_an_expired_camera_is_repeated_but_not_announced_again(box, config, caplog):
    photos_stop(box)
    box.keep_reporting(30)  # expired at 33 s
    box.published.clear()
    box.keep_reporting(125)
    assert zone_states(box) == ["unknown", "unknown"]  # the usual 60 s repeat
    assert box.count_online("zone-c-1") >= 20 and box.count_offline() == 0
    assert [s for node, s, _ in box.states() if node == "sonar-c1"] == ["occupied"] * 2
    assert camera_events(config) == [("occupied", True), ("unknown", False)]
    assert caplog.text.count("check the camera") == 1
    assert box.report(CAR_MM).want_photo is False


def test_photos_coming_back_confirm_the_camera_again(box):
    photos_stop(box)
    box.keep_reporting(40)
    box.published.clear()
    box.report(CAR_MM, photo=CAR)
    assert zone_states(box) == []  # one vote is not enough
    box.advance(2)
    box.report(CAR_MM, photo=CAR)
    assert zone_states(box) == ["occupied"]


def test_the_saver_mode_waits_for_two_missed_photos(box):
    box.settle(CAR_MM, photo=CAR, mode="saver")
    box.report(CAR_MM, mode="saver")
    box.keep_reporting(600)
    box.report(CAR_MM, photo=CAR, mode="saver")  # the next regular photo, at 602 s
    box.report(CAR_MM, mode="saver")
    box.keep_reporting(1260)
    assert set(zone_states(box)) == {"occupied"}
    box.advance(1)
    box.tick()
    assert zone_states(box)[-1] == "unknown"


def test_a_switch_of_the_box_s_mode_uses_the_new_limit(box):
    photos_stop(box, mode="saver")
    box.keep_reporting(100)
    assert set(zone_states(box)) == {"occupied"}
    box.report(CAR_MM, mode="demo")  # no tick: the report alone expires it
    assert zone_states(box)[-1] == "unknown"


def test_a_photo_the_camera_abstains_on_keeps_its_state_alive(box, monkeypatch):
    box.settle(CAR_MM, photo=CAR)
    monkeypatch.setattr(ChangeDetector, "_fill_ratio", lambda self, image: 0.35)
    for _ in range(10):  # 200 s, a dead-zone photo every 20 s
        box.report(CAR_MM, photo=CAR)
        for _ in range(4):
            box.advance(5)
            box.report(CAR_MM)
    assert set(zone_states(box)) == {"occupied"}


def test_a_reconnect_repeat_does_not_send_an_expired_state(box):
    photos_stop(box)
    box.keep_reporting(25)  # to 28 s
    box.pipeline.reconnected("zone-c-1")
    box.published.clear()
    box.keep_reporting(5)  # the repeat is due at 33 s, as the state expires
    assert set(zone_states(box)) == {"unknown"}


def test_an_expired_camera_is_still_lost_with_the_box(box, config):
    photos_stop(box)
    box.keep_reporting(40)
    box.advance(11)
    box.tick()
    assert box.count_offline("zone-c-1") == box.count_offline("sonar-c1") == 1
    assert camera_events(config)[-2:] == [("unknown", False)] * 2
    box.published.clear()
    box.settle(CAR_MM)
    assert zone_states(box) == []  # a lost box's camera starts with no state


def test_without_a_detector_nothing_expires(box_without_detector, config, caplog):
    photos_stop(box_without_detector)
    box_without_detector.keep_reporting(100)
    assert box_without_detector.nodes_heard() == {"sonar-c1"}
    assert camera_events(config) == [] and "check the camera" not in caplog.text
