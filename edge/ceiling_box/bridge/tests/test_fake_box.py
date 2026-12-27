"""The fake box's decisions: which report goes out when, and what is in it."""

from contextlib import nullcontext

import pytest
from fastapi.testclient import TestClient
from sp_schemas.enums import SlotState

from box_bridge.camera import ChangeDetector, load_references
from box_bridge.config import BridgeConfig
from box_bridge.pipeline import Reply
from box_bridge.server import create_app
from tools import fake_box, scenes
from tools.fake_box import FakeBox, Policy

SEND_PHOTO, SEND, NOTHING = (True, True), (True, False), (False, False)
REPLY = {
    "mode": "demo",
    "measure_s": 2.0,
    "report_s": 10.0,
    "threshold_mm": 2100,
    "want_photo": False,
}


def steps(policy, raw, times, reply=None):
    """What the box does at each time, with every send answered."""
    done = []
    for now in times:
        action = policy.step(now, raw)
        if action[0]:
            policy.sent(reply or {**REPLY, "mode": policy.mode}, now)
        done.append(action)
    return done


def settled(mode="saver"):
    """A box past its start-up burst, whose last report went out at 4 s."""
    policy = Policy(mode)
    steps(policy, "free", [0, 2, 4])
    return policy


def test_demo_sends_a_photo_with_every_report():
    assert steps(Policy(), "free", range(0, 20, 2)) == [SEND_PHOTO] * 10


def test_saver_starts_with_three_photos():
    assert steps(Policy("saver"), "free", [0, 2, 4, 6]) == [SEND_PHOTO] * 3 + [NOTHING]


def test_saver_reports_every_report_s_without_a_photo():
    done = steps(settled(), "free", range(6, 26, 2))
    assert [t for t, action in zip(range(6, 26, 2), done, strict=True) if action[0]] == [14, 24]
    assert not any(photo for _, photo in done)


def test_saver_sends_a_photo_every_ten_minutes():
    done = steps(settled(), "free", range(6, 700, 2))
    assert [t for t, (_, photo) in zip(range(6, 700, 2), done, strict=True) if photo] == [604]


def test_saver_sends_three_photos_when_the_raw_state_changes():
    policy = settled()
    assert steps(policy, "occupied", [6, 8, 10, 12]) == [SEND_PHOTO] * 3 + [NOTHING]


def test_want_photo_brings_three_and_is_not_extended():
    policy = settled()
    assert policy.step(14, "free") == SEND
    wanting = {**REPLY, "mode": "saver", "want_photo": True}
    policy.sent(wanting, 14)
    assert steps(policy, "free", [16, 18], reply=wanting) == [SEND_PHOTO] * 2
    assert steps(policy, "free", [20, 22]) == [SEND_PHOTO, NOTHING]


def test_want_photo_in_the_reply_to_a_bursts_last_photo_starts_another():
    policy = settled()
    wanting = {**REPLY, "mode": "saver", "want_photo": True}
    assert steps(policy, "occupied", [6, 8]) == [SEND_PHOTO] * 2
    assert steps(policy, "occupied", [10], reply=wanting) == [SEND_PHOTO]
    assert steps(policy, "occupied", [12, 14, 16, 18]) == [SEND_PHOTO] * 3 + [NOTHING]


def test_a_failed_send_backs_off_and_then_sends_photos_again():
    policy, tried = settled("demo"), []
    for now in range(6, 100):
        if policy.step(now, "free")[0]:
            tried.append(now)
            policy.sent(None, now)
    assert [b - a for a, b in zip(tried, tried[1:], strict=False)] == [1, 2, 4, 8, 16, 30, 30]
    saver = settled()
    assert saver.step(14, "free") == SEND
    saver.sent(None, 14)
    assert steps(saver, "free", [16, 18, 20, 22]) == [SEND_PHOTO] * 3 + [NOTHING]


def test_the_reply_sets_the_mode_and_the_intervals():
    policy = Policy()
    policy.sent({**REPLY, "mode": "saver", "measure_s": 3.0, "report_s": 7.0}, 0)
    assert (policy.mode, policy.measure_s, policy.report_s) == ("saver", 3.0, 7.0)


def test_a_mode_given_on_the_command_line_stays():
    policy = Policy("saver")
    policy.sent(REPLY, 0)
    assert policy.mode == "saver"


class FakeResponse:
    status_code = 200

    def json(self):
        return dict(REPLY)


class FakeClient:
    def __init__(self):
        self.posts = []

    def post(self, url, files, headers):
        self.posts.append(dict(files))
        return FakeResponse()


def box(client, scene, mode=None, out=lambda line: None):
    return FakeBox(client, "http://bridge", "t" * 32, Policy(mode), scene, out=out)


@pytest.mark.parametrize("scene, distance", [("park", 1150), ("leave", 2600), ("dark", 1150)])
def test_a_scene_decides_the_samples(scene, distance):
    client, lines = FakeClient(), []
    box(client, scene, out=lines.append).step(0)
    (sent,) = client.posts
    assert sent["samples_mm"] == (None, f"[{', '.join([str(distance)] * 5)}]")
    assert f"distance={distance}" in lines[0]
    assert "photo=yes" in lines[0] and "status=200" in lines[0]
    assert "t" * 32 not in lines[0]


def test_silent_reports_three_times_and_then_nothing():
    client = FakeClient()
    silent = box(client, "silent")
    for now in range(0, 60, 2):
        silent.step(now)
    assert len(client.posts) == 3


def test_every_report_has_a_higher_seq():
    client = FakeClient()
    sender = box(client, "park")
    sender.step(0)
    sender.step(2)
    first, second = (int(post["seq"][1]) for post in client.posts)
    assert second > first


def test_the_bridge_accepts_what_the_fake_box_sends(tmp_path):
    """Its own reports, with and without a photo, through the bridge's HTTP side."""
    received = []

    class Pipeline:
        def handle(self, report):
            received.append(report)
            return Reply(**{**REPLY, "mode": "saver"})

    config = BridgeConfig(height_mm=2600, polygon=[(0, 0), (1, 0), (1, 1)], data_dir=tmp_path)
    token, lines = "t" * 32, []
    with TestClient(create_app(Pipeline(), config, token)) as client:
        sender = FakeBox(client, "", token, Policy("saver"), "park", out=lines.append)
        for now in range(0, 16, 2):
            sender.step(now)
    assert [report.photo is not None for report in received] == [True, True, True, False]
    assert all("status=200" in line for line in lines)


def test_the_saved_references_tell_the_scenes_apart(tmp_path):
    config = BridgeConfig(
        height_mm=2600,
        polygon=[(0.1, 0.15), (0.9, 0.15), (0.9, 0.95), (0.1, 0.95)],
        data_dir=tmp_path,
    )
    assert len(fake_box.save_references(tmp_path / "references")) == 3
    detector = ChangeDetector(load_references(tmp_path / "references"), config)
    for scene, expected in (
        ("park", SlotState.OCCUPIED),
        ("leave", SlotState.FREE),
        ("dark", SlotState.UNKNOWN),
    ):
        for seed in range(5):
            image = fake_box.SCENES[scene].photo(seed=seed)
            assert detector.observe(scenes.jpeg(image)).vote is expected, scene


def test_references_already_there_are_left_alone(tmp_path):
    (tmp_path / "real.jpg").write_bytes(b"the user's own")
    with pytest.raises(ValueError):
        fake_box.save_references(tmp_path)
    assert [path.name for path in tmp_path.iterdir()] == ["real.jpg"]


def config_file(folder, height_mm, name="config.yaml"):
    path = folder / name
    path.write_text(
        f"height_mm: {height_mm}\npolygon: [[0, 0], [1, 0], [1, 1]]\ndata_dir: .\n",
        encoding="utf-8",
    )
    return path


def first_distances(monkeypatch, tmp_path, *arguments):
    """What `main` run in tmp_path reports first, for the empty bay and a car."""
    client, found = FakeClient(), []

    def once(box, seconds):
        for scene in ("leave", "park"):
            box.scene = scene
            box.step(len(client.posts) * 2)
        found.extend(int(post["samples_mm"][1][1:5]) for post in client.posts)

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("BOX_TOKEN", "t" * 32)
    monkeypatch.setattr(fake_box, "run", once)
    monkeypatch.setattr(fake_box.httpx, "Client", lambda **kwargs: nullcontext(client))
    assert fake_box.main(["--scenario", "leave", *arguments]) == 0
    return found


def test_the_floor_is_the_height_of_the_named_config(monkeypatch, tmp_path):
    config_file(tmp_path, 3200)
    named = config_file(tmp_path, 3100, "other.yaml")
    assert first_distances(monkeypatch, tmp_path, "--config", str(named)) == [3100, 1150]


def test_the_floor_is_the_height_of_config_yaml_if_there_is_one(monkeypatch, tmp_path):
    config_file(tmp_path, 3200)
    assert first_distances(monkeypatch, tmp_path) == [3200, 1150]


def test_without_a_config_the_floor_is_at_2600(monkeypatch, tmp_path):
    assert first_distances(monkeypatch, tmp_path) == [2600, 1150]


@pytest.mark.parametrize("text", [None, "height_mm: [", "height_mm: 9"])
def test_a_named_config_that_cannot_be_used_is_refused(monkeypatch, capsys, tmp_path, text):
    path = tmp_path / "wrong.yaml"
    if text is not None:
        path.write_text(text, encoding="utf-8")
    monkeypatch.setenv("BOX_TOKEN", "t" * 32)
    monkeypatch.setattr(fake_box, "run", lambda box, seconds: pytest.fail("it started"))
    assert fake_box.main(["--scenario", "leave", "--config", str(path)]) == 2
    assert capsys.readouterr().err.startswith("fake_box: ")


def test_ctrl_c_ends_it_cleanly(monkeypatch, capsys, tmp_path):
    monkeypatch.chdir(tmp_path)
    def interrupted(box, seconds):
        raise KeyboardInterrupt

    monkeypatch.setenv("BOX_TOKEN", "t" * 32)
    monkeypatch.setattr(fake_box, "run", interrupted)
    assert fake_box.main(["--scenario", "park"]) == 0
    assert capsys.readouterr().out == "stopped\n"


def test_without_a_token_it_says_what_is_missing(monkeypatch, capsys, tmp_path):
    monkeypatch.delenv("BOX_TOKEN", raising=False)
    assert fake_box.main(["--scenario", "park", "--env-file", str(tmp_path / "none")]) == 2
    assert capsys.readouterr().err == "fake_box: wrong or missing: box_token\n"
