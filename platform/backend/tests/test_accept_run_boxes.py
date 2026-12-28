"""accept_run.py's checks 2 and 6 with sixty single boxes - spec 2026-12-28, single boxes in Unity.
Without sim/unity - the backend image ships none - it skips."""

import importlib.util
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest

_PARENTS = Path(__file__).resolve().parents
TOOL = _PARENTS[3] / "sim" / "unity" / "tools" / "accept_run.py" if len(_PARENTS) > 3 else None
if TOOL is None or not TOOL.exists():
    pytest.skip("sim/unity is not in this tree", allow_module_level=True)


def _load():
    spec = importlib.util.spec_from_file_location("spl_accept_run_boxes", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


tool = _load()
M1 = [f"M1-{n:02d}" for n in range(1, 11)]


def at(second: float) -> datetime:
    return datetime(2026, 12, 28, 3, 0, tzinfo=UTC) + timedelta(seconds=second)


def samples(until: float, unknown: dict[str, tuple[float, float]]) -> list:
    """slot_state every 5 s: each bay (camera, ultrasonic), the latter unknown in the given span."""
    def state(bay: str, second: float) -> str:
        start, stop = unknown.get(bay, (1, 0))
        return "unknown" if start <= second <= stop else "free"

    return [(at(s), {bay: ("free", state(bay, s)) for bay in M1}) for s in range(0, int(until), 5)]


# --- check 2 ---

SILENCE = ("M1-03", at(100), 55.0)


def test_a_silence_that_shows_on_its_own_bay_alone_passes():
    seen = samples(300, {"M1-03": (109, 158)})
    assert tool.box_silence_check([SILENCE], seen) == (1, 1)


def test_a_bay_that_never_goes_unknown_or_never_comes_back_fails():
    assert tool.box_silence_check([SILENCE], samples(300, {})) == (0, 1)
    assert tool.box_silence_check([SILENCE], samples(300, {"M1-03": (109, 299)})) == (0, 1)


def test_a_neighbour_that_goes_unknown_with_it_fails_unless_it_is_silent_too():
    both = samples(300, {"M1-03": (109, 158), "M1-04": (109, 158)})
    assert tool.box_silence_check([SILENCE], both) == (0, 1)
    assert tool.box_silence_check([SILENCE, ("M1-04", at(99), 56.0)], both) == (2, 2)


def test_a_silence_too_close_to_the_end_of_the_run_is_not_scored():
    seen = samples(150, {"M1-03": (109, 158)})
    assert tool.box_silence_check([SILENCE], seen) == (0, 0)


# --- check 6 ---


def test_only_boxes_that_share_a_turn_may_measure_at_the_same_time():
    rows = [("sonar-m1", 0, at(2.24)), ("sonar-m1", 8, at(2.24)), ("sonar-m1", 1, at(2.573)),
            ("sonar-m2", 1, at(2.24))]
    assert tool.box_turns.turns_check(rows) == []
    clash = tool.box_turns.turns_check([*rows, ("sonar-m1", 2, at(2.30))])
    assert {(a, b) for _, a, b in clash} == {(0, 2), (8, 2)}


def test_the_turns_are_the_bridge_s():
    turns = _PARENTS[3] / "edge" / "ceiling_box" / "bridge" / "box_bridge" / "turns.py"
    spec = importlib.util.spec_from_file_location("spl_box_turns", turns)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert [tool.box_turns.turn_of(i) for i in range(10)] == [module.turn_of(i) for i in range(10)]


# --- the settings that reach Unity, and what it says about them ---

STATE = {"mqtt_port": 41883, "api": "http://localhost:48000", "mqtt_password_simulator": "m" * 16,
         "sim_control_token": "s" * 64}


def test_the_model_of_the_sonars_reaches_unity():
    assert tool.unity_env(STATE, 60, sonar="nodes")["SPL_SONAR"] == "nodes"
    env = tool.unity_env(STATE, 60, sonar="boxes", silent_share=0.005)
    assert (env["SPL_SONAR"], env["SPL_BOX_SILENT_SHARE"]) == ("boxes", "0.005")
    assert "SPL_BOX_SILENT_SHARE" not in tool.unity_env(STATE, 60, sonar="boxes")


def test_the_silences_are_read_from_unity_s_log():
    log = "[sim] silence of M1-03 from 2026-12-28T03:01:40.0000000Z for 55 s\n"
    assert tool.windows(log, "silence of") == [SILENCE]


# --- check 1: whose readings verify_simbridge.py judges ---


def heard(readings: list[tuple[float, int]], unity_until: float):
    """The verifier after Unity's heartbeats until then, and these readings (second, sensor)."""
    import verify_simbridge as verifier
    from sp_schemas.mqtt import NodeHealth, SensorReadings

    report = verifier.Report("boxes")
    for second in range(0, int(unity_until) + 1, 5):
        beat = NodeHealth(node_id="sonar-m1", ts=at(second), online=True, sim=True,
                          fw_version=verifier.UNITY_FIRMWARE)
        report.record("spl/v1/node/sonar-m1/health", beat.model_dump_json().encode(), False)
    for second, index in readings:
        reading = {"slot_id": M1[index], "sensor_index": index, "distance_mm": 2400,
                   "raw_state": "free"}
        body = SensorReadings.model_validate(
            {"event_id": str(uuid4()), "node_id": "sonar-m1", "ts": at(second), "sim": True,
             "readings": [reading]})
        report.record("spl/v1/sensor/sonar-m1/readings", body.model_dump_json().encode(), False)
    assert not report.invalid
    return report


def test_two_boxes_of_the_run_out_of_turn_are_a_violation():
    assert heard([(20.0, 0), (20.1, 1)], unity_until=60).timestamp_violations()


def test_the_mock_that_is_back_before_unity_is_gone_is_not_judged():
    report = heard([(20.0, 0), (20.4, 1), (69.0, 0), (69.0, 1)], unity_until=60)
    assert report.timestamp_violations() == []


def test_without_a_word_from_unity_every_reading_is_judged():
    assert heard([(20.0, 0), (20.1, 1)], unity_until=-1).timestamp_violations()


def test_the_verifier_knows_unity_by_its_firmware():
    import verify_simbridge as verifier

    source = TOOL.parents[1] / "Assets/SmartParkingSim/Runtime/Bridge/Heartbeats.cs"
    assert f'Firmware = "{verifier.UNITY_FIRMWARE}"' in source.read_text(encoding="utf-8")
