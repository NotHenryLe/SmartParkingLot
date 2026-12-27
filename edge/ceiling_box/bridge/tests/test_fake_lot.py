"""The whole lot of fake boxes, and whether their turns keep neighbours apart."""

import heapq
import random
from itertools import count
from pathlib import Path

import pytest
from fakes import FakeClock, FakePublisher, config_text

from box_bridge.config import load_config
from box_bridge.pipeline import Pipeline, Report
from box_bridge.turns import MEASUREMENT_S
from tools import fake_lot
from tools.fake_box import Policy, next_start
from tools.fake_lot import neighbours, together

LOT = Path(__file__).resolve().parents[1] / "config.lot.yaml"


class NoStore:
    """Sixty boxes for a minute, without a disk."""

    def photo(self, *args, **kwargs):
        pass

    report = event = photo


def simulate(seconds, delay_s, mode="demo", lost=0.0, seed=1):
    """Every box of the lot against the real pipeline, on a virtual clock: when each
    started to measure, from its first turn on. They start at random; a reply takes up to
    `delay_s`, and a share `lost` of the reports never gets one."""
    config = load_config(LOT).model_copy(update={"mode": mode})
    clock, chance = FakeClock(), random.Random(seed)
    stores = {box.box_id: NoStore() for box in config.boxes}
    pipeline = Pipeline(config, FakePublisher(), {}, stores, clock, clock.now)
    starts = {box.box_id: [] for box in config.boxes}
    events, order = [], count()

    def at(when, action):
        heapq.heappush(events, (when, next(order), action))

    answered = set()

    def measure(box_id, policy, sequence, start):
        if box_id in answered:
            starts[box_id].append(start)
        send, _ = policy.step(start, "free")
        done = start + MEASUREMENT_S
        if not send:
            at(done, lambda: go_on(box_id, policy, sequence, start, None))
        elif chance.random() < lost:
            policy.sent(None, start)
            at(done + 0.5, lambda: go_on(box_id, policy, sequence, start, None))
        else:
            at(done + 0.05, lambda: arrive(box_id, policy, sequence, start))

    def arrive(box_id, policy, sequence, start):
        reply = pipeline.handle(
            Report(
                box_id=box_id, seq=next(sequence), mode=policy.mode, samples_mm=(2400,) * 5,
                battery_mv=None, rssi=-50, uptime_s=int(clock()), fw_version="f", photo=None,
            )
        ).model_dump()  # fmt: skip
        policy.sent(reply, start)
        way = chance.uniform(0, delay_s)
        turn = clock() + way + reply["measure_in_ms"] / 1000
        answered.add(box_id)
        at(clock() + way, lambda: go_on(box_id, policy, sequence, start, turn))

    def go_on(box_id, policy, sequence, start, turn):
        following = next_start(start, policy.measure_s, turn, clock())
        at(following, lambda: measure(box_id, policy, sequence, following))

    for box in config.boxes:
        first = chance.uniform(0, 2)
        policy = Policy(mode)
        at(first, lambda b=box.box_id, p=policy, f=first: measure(b, p, count(1), f))
    while events and events[0][0] < seconds:
        clock.seconds, _, action = heapq.heappop(events)
        action()
    return config, starts


@pytest.mark.parametrize("mode", ["demo", "saver"])
def test_no_neighbours_measure_together_once_each_has_had_a_reply(mode):
    config, starts = simulate(60, delay_s=0.06, mode=mode)
    assert min(len(times) for times in starts.values()) >= 28
    assert together(starts, neighbours(config.boxes)) == 0


def test_the_boxes_would_measure_together_without_their_turns(monkeypatch):
    """Or the test above would prove nothing."""
    monkeypatch.setattr("box_bridge.pipeline.until_turn", lambda now, turn, period: 1.6)
    config, starts = simulate(30, delay_s=0.06)
    assert together(starts, neighbours(config.boxes)) > 100


def test_lost_replies_do_not_take_a_box_out_of_its_turn():
    config, starts = simulate(60, delay_s=0.06, lost=0.3)
    assert sum(map(len, starts.values())) > 1000
    assert together(starts, neighbours(config.boxes)) == 0


def test_neighbours_are_up_to_two_bays_away_in_either_row():
    config = load_config(LOT)
    pairs = {frozenset(pair) for pair in neighbours(config.boxes)}
    assert frozenset(("box-m1-01", "box-m1-03")) in pairs
    assert frozenset(("box-m1-01", "box-m1-06")) in pairs  # facing
    assert frozenset(("box-m1-01", "box-m1-08")) in pairs
    assert frozenset(("box-m1-01", "box-m1-04")) not in pairs
    assert frozenset(("box-m1-01", "box-m2-01")) not in pairs


def test_measurements_that_touch_are_counted_for_each_pair():
    starts = {"a": [0.0, 2.0, 4.0], "b": [0.2, 2.3, 3.8], "c": [0.0]}
    assert together(starts, [("a", "b")]) == 2


@pytest.fixture
def folder(tmp_path, monkeypatch):
    (tmp_path / "config.yaml").write_text(config_text(boxes=("a", "b")), encoding="utf-8")
    (tmp_path / "box-tokens.yaml").write_text(
        f"a: '{'1' * 32}'\nb: '{'2' * 32}'\n", encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_references_are_saved_for_every_box(folder, capsys):
    assert fake_lot.main(["--save-references"]) == 0
    assert len(list(folder.glob("data/*/references/*.jpg"))) == 6
    assert fake_lot.main(["--save-references"]) == 2  # they may be real ones by now
    assert "references" in capsys.readouterr().err


@pytest.mark.parametrize("args", [("--stop", "z"), ("--config", "none.yaml")])
def test_a_wrong_command_is_refused_shortly(folder, capsys, args):
    assert fake_lot.main([*args, "--seconds", "1"]) == 2
    assert capsys.readouterr().err.startswith("fake_lot: ")


def test_a_stopped_box_reports_no_more_and_the_others_do(folder, monkeypatch, capsys):
    """Half the boxes over a vehicle, and the one named silent after a second. They share
    a client: sixty of them take ten seconds to make."""
    posts, clients = [], []

    class Client:
        def __init__(self, **kwargs):
            clients.append(self)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def post(self, url, files, headers):
            fields = dict(files)
            posts.append((fields["box_id"][1], fields["samples_mm"][1][1:5]))

            class Response:
                status_code = 200

                def json(self):
                    return {
                        "mode": "demo", "measure_s": 0.2, "report_s": 10.0,
                        "threshold_mm": 2100, "want_photo": False, "measure_in_ms": 150,
                    }  # fmt: skip

            return Response()

    monkeypatch.setattr(fake_lot.httpx, "Client", Client)
    monkeypatch.setattr(fake_lot, "START_WITHIN_S", 0.1)
    assert fake_lot.main(["--stop", "b", "--stop-after", "1", "--seconds", "3"]) == 0
    sent = {box_id: [d for b, d in posts if b == box_id] for box_id in "ab"}
    assert 2 <= len(sent["b"]) < len(sent["a"]) / 1.5
    assert set(sent["a"]) == {"1150"} and set(sent["b"]) == {"2600"}
    assert len(clients) == 1
    out = capsys.readouterr().out
    assert "b stopped" in out and "together" in out and "1" * 32 not in out
