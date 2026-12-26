"""accept_run.py's check 8, FR-10 on Unity's ground truth, and where its run ends - spec
2026-10-05 section 9.2. Without sim/unity - the backend image ships none - it skips.

The 2026-12-20 acceptance run passed check 8 with matrices that meant nothing:
Unity's ground truth was scored at the instant each bay changed, before either
sensor had caught up (camera 22.5 %, ultrasonic 22.1 %), and it was stored as a
real operator's assertion. The numbers below are that run's.
"""

import importlib.util
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

_PARENTS = Path(__file__).resolve().parents
TOOL = _PARENTS[3] / "sim" / "unity" / "tools" / "accept_run.py" if len(_PARENTS) > 3 else None
if TOOL is None or not TOOL.exists():
    pytest.skip("sim/unity is not in this tree", allow_module_level=True)


def _load():
    spec = importlib.util.spec_from_file_location("spl_accept_run", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


tool = _load()


def row(source: str, tp: int, fp: int, tn: int, fn: int) -> dict:
    """One per-source 'all' row of GET /api/v1/evaluation/metrics."""
    n = tp + fp + tn + fn
    return {
        "source": source, "period": "all", "n": n,
        "accuracy": round((tp + tn) / n, 4) if n else None,
        "confusion": {"source": source, "true_positive": tp, "false_positive": fp,
                      "true_negative": tn, "false_negative": fn},
    }


#: The run scored at each change's instant: what the API returned.
AT_THE_CHANGE = {"camera": row("camera", 0, 80, 60, 127),
                 "ultrasonic": row("ultrasonic", 0, 81, 59, 127)}
#: The same run scored 10 s after each change.
SETTLED = {"camera": row("camera", 122, 1, 139, 5),
           "ultrasonic": row("ultrasonic", 126, 0, 140, 1)}


def test_settled_matrices_on_simulated_ground_truth_pass():
    passed, detail = tool.fr10_check(SETTLED, truth_sim=267, truth_real=0)
    assert passed, detail
    assert "camera 97.8 %" in detail and "ultrasonic 99.6 %" in detail


def test_matrices_scored_before_the_sensors_caught_up_fail():
    passed, detail = tool.fr10_check(AT_THE_CHANGE, truth_sim=267, truth_real=0)
    assert not passed
    assert "camera 22.5 %" in detail and "ultrasonic 22.1 %" in detail


def test_one_source_below_the_floor_fails_the_check():
    weak_camera = {**SETTLED, "camera": row("camera", 100, 20, 120, 27)}  # 82.4 %
    passed, _ = tool.fr10_check(weak_camera, truth_sim=267, truth_real=0)
    assert not passed


def test_ground_truth_stored_as_an_operators_fails_the_check():
    """The run's 267 rows were stored sim=false: on the live stack they would
    have joined the real comparison study."""
    passed, detail = tool.fr10_check(SETTLED, truth_sim=0, truth_real=267)
    assert not passed
    assert "267 not simulated" in detail


def test_no_ground_truth_fails_the_check():
    passed, _ = tool.fr10_check({}, truth_sim=0, truth_real=0)
    assert not passed


def test_a_missing_source_fails_the_check():
    passed, detail = tool.fr10_check({"camera": SETTLED["camera"]}, truth_sim=267, truth_real=0)
    assert not passed
    assert "ultrasonic none" in detail


def test_a_matrix_that_does_not_add_up_to_n_fails_the_check():
    broken = {**SETTLED, "camera": {**SETTLED["camera"], "n": 300}}
    passed, _ = tool.fr10_check(broken, truth_sim=267, truth_real=0)
    assert not passed


def test_the_metrics_are_fetched_simulated_and_settled():
    t0, t1 = datetime(2026, 12, 20, 3, 34, tzinfo=UTC), datetime(2026, 12, 20, 3, 55, tzinfo=UTC)
    url = urlparse(tool.metrics_path(t0, t1))
    assert url.path == "/api/v1/evaluation/metrics"
    query = parse_qs(url.query)
    assert query["include_sim"] == ["true"]
    assert query["settle_s"] == [str(tool.SETTLE_S)]
    assert query["from"] == [t0.isoformat()] and query["to"] == [t1.isoformat()]


def test_the_settle_delay_outlasts_both_sensors_lag():
    """The run's slowest confirmation was 7.9 s; the camera's 2-of-3 on a 3 s
    tick can take up to 9 s."""
    assert tool.SETTLE_S >= 9


def test_unity_gets_the_simulators_token_and_no_user_login():
    state = {"mqtt_port": 41883, "api": "http://localhost:48000",
             "mqtt_password_simulator": "m" * 16, "sim_control_token": "s" * 64,
             "admin_username": "admin", "admin_password": "a" * 24}
    env = tool.unity_env(state, 60)
    assert env["SPL_SIM_CONTROL_TOKEN"] == "s" * 64
    assert not [key for key in env if key.startswith("SPL_OPERATOR")]
    assert "a" * 24 not in env.values()


# --- where the run ends ---

MOCK_LOG = """\
mock-1  | 2026-12-26T13:50:20.100000000Z INFO another simulator is publishing live as zone-m-1
mock-1  | 2026-12-26T14:05:51.350123456Z INFO no other simulator is publishing any more; starting
mock-1  | 2026-12-26T14:05:51.360000000Z INFO connected
"""


def at(second: float) -> datetime:
    return datetime(2026, 12, 26, 14, 5, tzinfo=UTC) + timedelta(seconds=second)


def test_the_run_ends_before_the_mock_that_resumes_first():
    """2026-12-26: the mock was back 2.7 s before Unity's process was gone, and its readings, sixty
    with one timestamp, failed check 6."""
    assert tool.run_end(MOCK_LOG, seen_gone=at(54.086)) == at(51.350123)


def test_the_run_ends_with_unity_when_the_mock_resumes_later_or_never():
    assert tool.run_end(MOCK_LOG, seen_gone=at(45)) == at(45)
    assert tool.run_end(MOCK_LOG.splitlines()[0], seen_gone=at(54)) == at(54)
