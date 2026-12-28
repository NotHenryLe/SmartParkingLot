"""E8's silences and E14's replay on a made-up run of the lot, where the right answer can be counted.

    platform/.venv/Scripts/python.exe -m pytest -p no:cacheprovider Report/measurements/test_replay.py
"""

import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import e08_unity as e08
import e14_upgrade as e14

NODES, OWNER = e08.lot()
BAYS = sorted({bay for bay, _ in OWNER})
END = 1000.0
#: M1-03's box: silent from 500 to 550 s, given up at 509 s, two votes later at 553 s.
SILENCE = (500.0, 50.0)


def when(second: float) -> str:
    return datetime.fromtimestamp(second, UTC).isoformat()


def run(sonar: str = "boxes", leaves_at: float | None = None, lost: bool = True):
    """Sixty bays, free but for M1-01, which fills at 100 s. M1-03 is occupied from 200 s until `leaves_at`.
    No zone node falls silent. Every source repeats its states each minute and follows a change 3 s later."""
    changes = {"M1-01": [(100.0, "occupied")], "M1-03": [(200.0, "occupied")]}
    if leaves_at is not None:
        changes["M1-03"].append((leaves_at, "free"))
    rows = [(0.0, bay, "ground_truth", "free") for bay in BAYS]
    for bay in BAYS:
        rows += [(t, bay, "ground_truth", state) for t, state in changes.get(bay, [])]
        for source in e08.SOURCES:
            seen = [(1.0, "free")] + [(t + 3, state) for t, state in changes.get(bay, [])]
            seen += [(t, [s for a, s in seen if a <= t][-1]) for t in range(60, int(END), 60)]
            if bay == "M1-03" and source == "ultrasonic" and lost:
                seen = [(t, s) for t, s in seen if not SILENCE[0] < t < SILENCE[0] + SILENCE[1] + 3]
                now = "free" if leaves_at is not None and leaves_at < 553 else "occupied"
                seen += [(509.0, "unknown"), (553.0, now)]
            rows += [(t, bay, source, state) for t, state in seen]
    rows.append((END, BAYS[0], "camera", "free"))
    # The real rows come first, as in a run: Unity states all sixty bays before anything else.
    rows.sort(key=lambda r: (r[0], r[2] != "ground_truth"))
    events = [{"epoch": t, "bay": bay, "source": source, "state": state} for t, bay, source, state in rows]
    meta = {"seed": SEED, "report": {"t0": when(-1), "t1": when(END), "checks": {"5 an obstacle": {"detail": "[]"}}},
            "box_silences": [["M1-03", when(SILENCE[0]), SILENCE[1]]] if lost else []}
    if sonar == "boxes":
        meta["sonar"] = "boxes"
    return meta, events


#: A seed whose first zone node falls silent after the made-up run is over.
SEED = next(s for s in range(100_000) if all(node.startswith("sonar") for node, _, _ in e08.dropouts(s, 0.0, END, NODES)))


def seconds(result: dict, *key) -> float:
    return result["seconds"].get(key, 0.0)


def replay(**how) -> dict:
    return e14.replay(*run(**how), NODES, OWNER, 18.5)


def test_only_the_silent_box_has_a_silence():
    meta, events = run()
    quiet = e08.silences(meta, 0.0, END, NODES, OWNER)
    assert {key for key, spans in quiet.items() if spans} == {("M1-03", "ultrasonic")}
    e08.check_silences(meta, quiet, events, 0.0, END, NODES)


def test_a_silence_during_which_the_box_speaks_is_an_error():
    meta, events = run()
    events.append({"epoch": 520.0, "bay": "M1-03", "source": "ultrasonic", "state": "free"})
    with pytest.raises(AssertionError):
        e08.check_silences(meta, e08.silences(meta, 0.0, END, NODES, OWNER), events, 0.0, END, NODES)


def test_the_bay_is_unknown_from_the_bridge_s_word_to_the_second_vote_and_the_camera_fills_it():
    result = replay()
    assert seconds(result, "box", "all", "unknown") == pytest.approx(553 - 509)
    assert seconds(result, "behind", "all", "unknown") == 0
    # M1-01 and M1-03 each show the old state for the 3 s that a sensor needs.
    assert seconds(result, "box", "all", "wrong") == pytest.approx(3 + 3)
    assert seconds(result, "box silent") == pytest.approx(50)


def test_a_change_before_the_box_is_given_up_shows_the_old_state():
    result = replay(leaves_at=503.0)
    assert seconds(result, "box", "all", "wrong") - seconds(replay(), "box", "all", "wrong") == pytest.approx(509 - 503)


def test_without_the_bridge_a_box_is_given_up_as_late_as_a_node():
    meta, events = run()
    result = e14.replay(meta, events, NODES, OWNER, 18.5, bridge=False)
    assert seconds(result, "box", "all", "unknown") == pytest.approx(553 - 500 - 18.5)
    assert seconds(result, "behind", "all", "unknown") == 0


def test_half_the_silence_is_half_the_gain():
    runs = [replay()]
    share = seconds(runs[0], "box silent") / sum(seconds(runs[0], "box", "all", k) for k in e14.KINDS)

    def gain(at: float) -> float:
        return e14.at_silent_share(runs, "behind", at) - e14.at_silent_share(runs, "box", at)

    whole = sum(seconds(runs[0], "box", "all", k) for k in e14.KINDS)
    assert gain(share) == pytest.approx((553 - 509) / whole)
    assert gain(share / 2) == pytest.approx(gain(share) / 2)
    assert gain(0) == pytest.approx(0)


def test_a_file_from_before_the_boxes_takes_its_silences_from_the_schedule():
    meta, _ = run(sonar="nodes", lost=False)
    drawn = e08.dropouts(SEED, 0.0, END, NODES)
    quiet = e08.silences(meta, 0.0, END, NODES, OWNER)
    assert drawn and sum(len(spans) for spans in quiet.values()) == 10 * len(drawn)
