"""The fake box's decisions: which report goes out when, and what is in it."""

from contextlib import nullcontext

import pytest
from fakes import config_text, one_box
from fastapi.testclient import TestClient
from sp_schemas.enums import SlotState

from box_bridge.camera import ChangeDetector, load_references
from box_bridge.pipeline import Reply
from box_bridge.server import create_app
from tools import fake_box, scenes
from tools.fake_box import FakeBox, Policy, next_start

SEND_PHOTO, SEND, NOTHING = (True, True), (True, False), (False, False)
REPLY = {
    "mode": "demo",
    "measure_s": 2.0,
    "report_s": 10.0,
    "threshold_mm": 2100,
    "want_photo": False,
    "measure_in_ms": 1700,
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


@pytest.mark.parametrize(
    "start, turn, now, expected",
    [
        (10.0, None, 10.3, 12.0),
        (10.0, None, 12.001, 14.0),
        (10.0, None, 17.5, 18.0),
        (10.0, 10.9, 10.4, 10.9),
        (10.0, 11.333, 15.4, 17.333),
    ],
)
def test_the_next_start_is_the_firmwares(start, turn, now, expected):
    """The same cases as in firmware/host_test."""
    assert next_start(start, 2.0, turn, now) == pytest.approx(expected)


def test_a_report_is_not_put_off_by_a_turn_a_few_ms_early():
    policy = settled()
    assert steps(policy, "free", [6, 8, 10, 12, 13.996]) == [NOTHING] * 4 + [SEND]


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
        self.tokens = []
        self.urls = []

    def post(self, url, files, headers):
        self.posts.append(dict(files))
        self.tokens.append(headers["X-Box-Token"])
        self.urls.append(url)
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


def test_the_box_measures_next_in_its_turn_counted_from_the_reply():
    seconds = [100.0]

    class SlowClient(FakeClient):
        def post(self, *args, **kwargs):
            seconds[0] += 0.4
            return super().post(*args, **kwargs)

    sender = FakeBox(SlowClient(), "http://bridge", "t" * 32, Policy(), "park",
                     out=lambda line: None, clock=lambda: seconds[0])  # fmt: skip
    assert sender.step(100.0) == pytest.approx(100.4 + 1.7)


def test_a_box_without_an_answer_keeps_its_times():
    class NoBridge(FakeClient):
        def post(self, *args, **kwargs):
            raise fake_box.httpx.ConnectError("no")

    sender = FakeBox(NoBridge(), "http://bridge", "t" * 32, Policy(), "park",
                     out=lambda line: None, clock=lambda: 100.3)  # fmt: skip
    assert sender.step(100.0) == pytest.approx(102.0)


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


def test_the_bridge_accepts_what_the_fake_box_sends():
    """Its own reports, with and without a photo, through the bridge's HTTP side."""
    received = []

    class Pipeline:
        def handle(self, report):
            received.append(report)
            return Reply(**{**REPLY, "mode": "saver"})

    token, lines = "t" * 32, []
    with TestClient(create_app(Pipeline(), {"box-1": token})) as client:
        sender = FakeBox(client, "", token, Policy("saver"), "park", out=lines.append)
        for now in range(0, 16, 2):
            sender.step(now)
    assert [report.photo is not None for report in received] == [True, True, True, False]
    assert all("status=200" in line for line in lines)


def test_the_saved_references_tell_the_scenes_apart(tmp_path):
    config = one_box(tmp_path).box(None)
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


TOKENS = {"box-1": "1" * 32, "box-2": "2" * 32}


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """The bridge's folder, with two boxes in its config."""
    (tmp_path / "config.yaml").write_text(
        config_text(height_mm=3200, boxes=tuple(TOKENS)) + "http_port: 8123\n", encoding="utf-8"
    )
    write_tokens(tmp_path, TOKENS)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def write_tokens(folder, tokens):
    lines = "".join(f"{box_id}: '{token}'\n" for box_id, token in tokens.items())
    (folder / "box-tokens.yaml").write_text(lines, encoding="utf-8")


def played(monkeypatch, *arguments):
    """The client after `main` has sent one report."""
    client = FakeClient()
    monkeypatch.setattr(fake_box, "run", lambda box, seconds: box.step(0))
    monkeypatch.setattr(fake_box.httpx, "Client", lambda **kwargs: nullcontext(client))
    assert fake_box.main([*arguments]) == 0
    return client


def test_the_named_box_is_played_with_its_own_token_and_height(folder, monkeypatch):
    client = played(monkeypatch, "--scenario", "leave", "--box", "box-2")
    (sent,) = client.posts
    assert sent["box_id"] == (None, "box-2") and sent["samples_mm"][1].startswith("[3200,")
    assert client.tokens == [TOKENS["box-2"]]
    assert client.urls == ["http://127.0.0.1:8123/box/v1/report"]


def test_another_address_can_be_given(folder, monkeypatch):
    client = played(monkeypatch, "--scenario", "leave", "--box", "box-1", "--url", "http://pc:9/")
    assert client.urls == ["http://pc:9/box/v1/report"]


def test_references_go_into_the_boxs_own_folder(folder, capsys):
    assert fake_box.main(["--save-references", "--box", "box-2"]) == 0
    assert len(list(folder.glob("data/box-2/references/*.jpg"))) == 3
    assert not (folder / "data" / "box-1").exists()


@pytest.mark.parametrize(
    "spoil, named",
    [
        (lambda folder: (folder / "config.yaml").unlink(), "config.yaml"),
        (lambda folder: (folder / "config.yaml").write_text("zones: ["), "line 1"),
        (lambda folder: (folder / "config.yaml").write_text("zones: []"), "zones"),
        (lambda folder: (folder / "box-tokens.yaml").unlink(), "box-tokens.yaml"),
        (lambda folder: write_tokens(folder, {"box-2": "2" * 32}), "box-1"),
    ],
)
def test_a_setup_that_cannot_be_used_is_refused_shortly(folder, monkeypatch, capsys, spoil, named):
    spoil(folder)
    monkeypatch.setattr(fake_box, "run", lambda box, seconds: pytest.fail("it started"))
    assert fake_box.main(["--scenario", "leave", "--box", "box-1"]) == 2
    error = capsys.readouterr().err
    assert error.startswith("fake_box: ") and named in error and "2" * 32 not in error


def test_with_many_boxes_one_must_be_named(folder, capsys):
    assert fake_box.main(["--scenario", "leave"]) == 2
    assert "--box" in capsys.readouterr().err


def test_ctrl_c_ends_it_cleanly(folder, monkeypatch, capsys):
    def interrupted(box, seconds):
        raise KeyboardInterrupt

    monkeypatch.setattr(fake_box, "run", interrupted)
    assert fake_box.main(["--scenario", "park", "--box", "box-1"]) == 0
    assert capsys.readouterr().out == "stopped\n"
