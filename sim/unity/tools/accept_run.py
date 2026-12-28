#!/usr/bin/env python3
"""Plan 3's acceptance run against the throwaway stack - spec
docs/superpowers/specs/2026-10-05-unity-lot-simulation-3-design.md section 9.2; checks 2 and 6 for
single boxes, docs/superpowers/specs/2026-12-28-single-boxes-in-unity-design.md section 6.

    python sim/unity/tools/accept_stack.py up
    python sim/unity/tools/accept_run.py            # about 35 minutes
    python sim/unity/tools/accept_stack.py down

In order:
  1. pushes the calibration (polygons and camera URLs) as the stack's admin;
  2. check 9, second half: starts the mock and, once it publishes, has Unity try
     to start; Unity must refuse. The mock is stopped;
  3. starts verify_simbridge.py (checks 1 and 6) and Unity's run, on the
     acceptance profile, in batch mode with graphics;
  4. while Unity runs: samples slot_state every 5 s, releases each held exit
     through the API, fetches each zone's frame through the backend (check 7),
     and at minute 5 starts the mock, which must wait (check 9, first half);
  5. after Unity stops: the mock must resume on its own; it is then stopped;
  6. scores checks 1-10 against the verifier, the database, the API and Unity's log.

--manual is the fallback for a machine where batch mode cannot render: it writes
sim/unity/UserSettings/SplLocal.json for the throwaway stack, and asks you to
press Play (and Stop) on Assets/SmartParkingSim/Scenes/Lot.unity in the editor;
the same checks run against the editor's log.

--sonar nodes models six nodes of ten sensors, as before 2026-12-28, instead of sixty boxes that
fall silent one by one.

It prints one row per check and exits 0 only when all pass. What it writes stays
under sim/unity/Logs (git-ignored); it prints no secret.
"""

import argparse
import contextlib
import json
import os
import pathlib
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta

REPO = pathlib.Path(__file__).resolve().parents[3]
TOOLS = REPO / "sim" / "unity" / "tools"
PROJECT_DIR = REPO / "sim" / "unity"
LOGS = PROJECT_DIR / "Logs"
LOCAL_SETTINGS = PROJECT_DIR / "UserSettings" / "SplLocal.json"
EDITOR_LOG = pathlib.Path(os.environ.get("LOCALAPPDATA", "")) / "Unity" / "Editor" / "Editor.log"
for _path in (REPO / "platform", REPO / "platform" / "shared" / "sp_schemas", REPO / "platform" / "backend", TOOLS):
    sys.path.insert(0, str(_path))

import accept_stack  # noqa: E402
import box_turns  # noqa: E402
import check  # noqa: E402
import push_calibration  # noqa: E402
from scripts.lot_geometry import ZONES, slots_for  # noqa: E402

RUN_TEST = "SmartParkingSim.Tests.Acceptance.AcceptanceRun.The_lot_runs_against_the_throwaway_stack"
REFUSAL_TEST = "SmartParkingSim.Tests.Acceptance.AcceptanceRun.It_refuses_to_start_while_the_mock_publishes"
SAMPLE_S = 5.0
FRAMES_AT_S = 180.0
MOCK_AT_S = 300.0
GATES = {"gate-moto-in", "gate-car-in", "gate-moto-out", "gate-car-out"}
EXIT_GATE = {"motorbike": "gate-moto-out", "car": "gate-car-out"}
SONAR_NODES = sorted({slot.sonar_node_id for zone in ZONES for slot in slots_for(zone)})
SIMULATED = sorted({zone.node_id for zone in ZONES} | set(SONAR_NODES) | GATES)
MOCK_STARTED = "no other simulator is publishing; starting"
MOCK_WAITING = "another simulator is publishing live as"
MOCK_RESUMED = "no other simulator is publishing any more; starting"
LOCAL_MARKER = "accept_run.py"
#: Check 8 scores each source this long after each ground-truth row. Unity stamps a row at the instant
#: a bay changes (doc 05 section 4), and both sensors take seconds to confirm a change: the camera's
#: 2-of-3 on a 2 s tick up to 6 s; on the 3 s tick of the 2026-12-20 run the slowest took 7.9 s. Scored at
#: the instant, that run gave camera 22.5 % and ultrasonic 22.1 %; 10 s later, 97.8 % and 99.6 %.
SETTLE_S = 10
#: Check 8 fails a source below this accuracy: under the 2026-12-20 run's settled scores by enough to
#: leave room for a run's misses, and far above anything a timing or labelling fault leaves.
ACCURACY_FLOOR = 0.90
#: The bridge gives a box up 10 s after its last report; the platform and the sampling come on top.
BOX_LOST_S = 12
#: From the first word of a box to its second vote, and the same margin.
BOX_BACK_S = 8


def now() -> datetime:
    return datetime.now(UTC)


def parse_utc(text: str) -> datetime:
    """A .NET round-trip UTC stamp (seven fractional digits and a Z)."""
    match = re.match(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d+))?Z", text)
    stamp = datetime.fromisoformat(match.group(1)).replace(tzinfo=UTC)
    return stamp + timedelta(microseconds=int((match.group(2) or "0")[:6].ljust(6, "0")))


# --- the stack ------------------------------------------------------------------------


def request(state: dict, path: str, method: str = "GET", body=None, token: str | None = None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(state["api"] + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=20) as response:
        return response.status, response.headers.get("Content-Type", ""), response.read()


def login(state: dict) -> str:
    return push_calibration.login(state["api"], state["admin_username"], state["admin_password"])


def psql(state: dict, sql: str) -> list[list[str]]:
    out = accept_stack.compose(
        "exec", "-T", "db", "psql", "-U", state["postgres_user"], "-d", state["postgres_db"],
        "-At", "-F", "|", "-c", sql, capture=True,
    ).stdout
    return [line.split("|") for line in out.splitlines() if line]


def ts(moment: datetime) -> str:
    return f"'{moment.isoformat()}'"


def mock(*args: str, capture: bool = False) -> subprocess.CompletedProcess:
    return accept_stack.compose("--profile", "sim", *args, capture=capture)


def mock_log(*options: str) -> str:
    return mock("logs", "--no-color", *options, "mock", capture=True).stdout


def run_end(log: str, seen_gone: datetime) -> datetime:
    """When Unity's run ended. The mock resumes 8 to 38 s after Unity's last message, which can be
    before Unity's process is seen gone; from then on the readings are the mock's. `log` is its log
    with timestamps."""
    resumed = re.findall(rf"(\S+Z) .*{re.escape(MOCK_RESUMED)}", log)
    return min(seen_gone, parse_utc(resumed[-1])) if resumed else seen_gone


def wait_for(read, text: str, seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if text in read():
            return True
        time.sleep(2.0)
    return False


def slot_states(state: dict) -> dict[str, tuple[str, str]]:
    rows = psql(state, "select s.code, coalesce(ss.camera_state::text, ''), "
                       "coalesce(ss.ultrasonic_state::text, '') "
                       "from slots s left join slot_state ss on ss.slot_id = s.id")
    return {code: (camera, ultrasonic) for code, camera, ultrasonic in rows}


# --- Unity ----------------------------------------------------------------------------


def unity_env(state: dict, seconds: int, seed: int | None = None, sonar: str = "boxes",
              silent_share: float | None = None) -> dict[str, str]:
    return {
        **os.environ,
        **({} if seed is None else {"SPL_RANDOM_SEED": str(seed)}),
        "SPL_SONAR": sonar,
        **({} if silent_share is None else {"SPL_BOX_SILENT_SHARE": str(silent_share)}),
        "SPL_ACCEPTANCE": "1",
        "SPL_PROFILE": "acceptance",
        "SPL_RUN_SECONDS": str(seconds),
        "SPL_MQTT_HOST": "localhost",
        "SPL_MQTT_PORT": str(state["mqtt_port"]),
        "SPL_API_URL": state["api"],
        "SPL_MQTT_PASSWORD": state["mqtt_password_simulator"],
        "SPL_SIM_CONTROL_TOKEN": state["sim_control_token"],
    }


def unity_test(state: dict, test: str, name: str, seconds: int, seed: int | None = None, sonar: str = "boxes",
               silent_share: float | None = None) -> subprocess.Popen:
    editor = check.find_unity_editor(check.unity_version())
    if editor is None:
        sys.exit("no Unity editor found: set UNITY_EDITOR to its Unity.exe")
    for suffix in (".xml", ".log"):
        (LOGS / f"{name}{suffix}").unlink(missing_ok=True)
    argv = [
        str(editor), "-batchmode", "-projectPath", str(PROJECT_DIR),
        "-runTests", "-testPlatform", "PlayMode", "-testFilter", test,
        "-testResults", str(LOGS / f"{name}.xml"), "-logFile", str(LOGS / f"{name}.log"),
    ]
    return subprocess.Popen(argv, env=unity_env(state, seconds, seed, sonar, silent_share))


def write_local_settings(state: dict, sonar: str) -> None:
    """--manual: the editor's Play reads SplLocal.json (git-ignored)."""
    if LOCAL_SETTINGS.exists() and LOCAL_MARKER not in LOCAL_SETTINGS.read_text(encoding="utf-8"):
        sys.exit(f"{LOCAL_SETTINGS} exists and was not written by this tool; move it aside first")
    LOCAL_SETTINGS.write_text(json.dumps({
        "written_by": LOCAL_MARKER,
        "profile": "acceptance",
        "sonar": sonar,
        "mqtt_host": "localhost",
        "mqtt_port": state["mqtt_port"],
        "api_url": state["api"],
        "mqtt_password": state["mqtt_password_simulator"],
        "sim_control_token": state["sim_control_token"],
    }, indent=2), encoding="utf-8")


def remove_local_settings() -> None:
    """Only a file this tool wrote: anything else in that place is the user's."""
    if LOCAL_SETTINGS.exists() and LOCAL_MARKER in LOCAL_SETTINGS.read_text(encoding="utf-8"):
        LOCAL_SETTINGS.unlink()


def kill(process: subprocess.Popen | None) -> None:
    """Stop a child that is still running; one that has finished is left alone."""
    if process is not None and process.poll() is None:
        process.kill()
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.wait(timeout=30)


def wait_or_kill(process: subprocess.Popen, seconds: float) -> bool:
    """Wait for a child to exit on its own; one that does not in time is killed. True if it did."""
    try:
        process.wait(timeout=seconds)
    except subprocess.TimeoutExpired:
        kill(process)
        return False
    return True


def online_nodes(state: dict) -> set[str]:
    return {row[0] for row in psql(state, "select id from nodes where online")}


# --- during the run -------------------------------------------------------------------


def release_held_exits(state: dict, since: datetime, seen: set[str], released: list) -> None:
    rows = psql(state, f"select a.id, s.vehicle_class from alerts a join sessions s on s.id::text = a.entity_id "
                       f"where a.kind = 'plate_mismatch' and a.entity = 'session' and a.ts >= {ts(since)}")
    for alert_id, vehicle_class in rows:
        if alert_id in seen:
            continue
        gate = EXIT_GATE.get(vehicle_class)
        if gate is None:
            seen.add(alert_id)  # no exit lane to open for it: nothing to retry
            continue
        # An alert counts as released only once the API has answered; a failure is retried
        # at the next sample, and does not cost the rest of this one.
        try:
            status, _, body = request(state, f"/api/v1/gates/{gate}/open", "POST",
                                      {"reason": "acceptance: release a held exit", "auto_close_s": 15},
                                      login(state))
            published = status == 200 and json.loads(body)["published"]
        except (urllib.error.URLError, OSError, ValueError, KeyError) as exc:
            print(f"(releasing alert {alert_id} at {gate} failed, to be retried: {exc})", flush=True)
            continue
        seen.add(alert_id)
        released.append({"alert": alert_id, "gate": gate, "published": published})


def check_frames(state: dict) -> tuple[bool, str]:
    """Check 7: each zone's frame through the backend is a JPEG Unity's snapshot server served."""
    token = login(state)
    failures = []
    for zone in ZONES:
        before = json.loads(urllib.request.urlopen("http://localhost:8099/stats", timeout=5).read())["served"]
        status, content_type, body = request(state, f"/api/v1/zones/{zone.id}/frame", token=token)
        after = json.loads(urllib.request.urlopen("http://localhost:8099/stats", timeout=5).read())["served"]
        served = after.get(str(zone.id), 0) > before.get(str(zone.id), 0)
        if not (status == 200 and content_type.startswith("image/jpeg") and body[:2] == b"\xff\xd8" and served):
            failures.append(zone.id)
    return (not failures, "all 7 zones" if not failures else f"zones {failures} did not come from Unity")


# --- the checks -----------------------------------------------------------------------


def bays_of(node_id: str) -> list[str]:
    return [slot.code for zone in ZONES for slot in slots_for(zone)
            if zone.node_id == node_id or slot.sonar_node_id == node_id]


def windows(log: str, what: str) -> list[tuple[str, datetime, float]]:
    pattern = rf"\[sim\] {what} (\S+) from (\S+) for (\d+) s"
    return [(name, parse_utc(start), float(seconds)) for name, start, seconds in re.findall(pattern, log)]


def box_silence_check(silences: list[tuple[str, datetime, float]], samples: list) -> tuple[int, int]:
    """How many of the silent boxes showed as they should, and how many the run was long enough to
    show: the box's own bay unknown while it is silent and known again after it, and none of the
    other nine of its login unknown with it, unless their boxes are silent too."""
    def unknown(bay: str, states: dict) -> bool:
        return states[bay][1] == "unknown"

    login = {slot.code: slot.sonar_node_id for zone in ZONES for slot in slots_for(zone)}
    # From its last word on, a box can look lost; until its second vote after it, too.
    lost = [(bay, start, start + timedelta(seconds=seconds + BOX_BACK_S)) for bay, start, seconds in silences]
    seen = scored = 0
    for bay, start, seconds in silences:
        stop = start + timedelta(seconds=seconds)
        during = [(at, states) for at, states in samples
                  if start + timedelta(seconds=BOX_LOST_S) <= at <= stop - timedelta(seconds=1)]
        after = [states for at, states in samples
                 if stop + timedelta(seconds=BOX_BACK_S) <= at <= stop + timedelta(seconds=30)]
        if not during or not after:
            continue
        scored += 1
        others = [b for b in during[0][1] if login[b] == login[bay] and b != bay]
        alone = not any(unknown(b, states) and not any(b == o and a <= at <= z for o, a, z in lost)
                        for at, states in during for b in others)
        seen += alone and all(unknown(bay, states) for _, states in during) and any(
            not unknown(bay, states) for states in after)
    return seen, scored


def metrics_path(t0: datetime, t1: datetime) -> str:
    """Check 8's request: the run's window, simulated rows included, scored SETTLE_S after each row."""
    query = urllib.parse.urlencode({"include_sim": "true", "settle_s": SETTLE_S,
                                    "from": t0.isoformat(), "to": t1.isoformat()})
    return f"/api/v1/evaluation/metrics?{query}"


def fr10_check(metrics: dict[str, dict], truth_sim: int, truth_real: int) -> tuple[bool, str]:
    """Check 8 from the metrics' per-source "all" rows and the run's ground-truth rows, simulated or not.

    Every ground-truth row of the run must be simulated (the simulator's route marks it so), and each
    source's matrix must add up to its n and reach ACCURACY_FLOOR.
    """
    def source_ok(source: str) -> bool:
        m = metrics.get(source)
        if not m or not m["n"] or m["accuracy"] is None:
            return False
        c = m["confusion"]
        cells = c["true_positive"] + c["false_positive"] + c["true_negative"] + c["false_negative"]
        return cells == m["n"] and m["accuracy"] >= ACCURACY_FLOOR

    def described(source: str) -> str:
        m = metrics.get(source)
        if not m or m["accuracy"] is None:
            return f"{source} none"
        return f"{source} {m['accuracy'] * 100:.1f} % of {m['n']}"

    passed = truth_sim > 0 and truth_real == 0 and source_ok("camera") and source_ok("ultrasonic")
    return passed, (
        f"{truth_sim} simulated ground-truth rows, {truth_real} not simulated; "
        f"accuracy {described('camera')}, {described('ultrasonic')} "
        f"(floor {ACCURACY_FLOOR * 100:.0f} %, scored {SETTLE_S} s after each row)"
    )


def sweep_check(state: dict, t0: datetime, t1: datetime) -> tuple[bool, str]:
    """Check 6 for nodes of ten sensors: no two of a node ever fire together."""
    stamps: dict[str, list[float]] = {}
    for node_id, epoch in psql(state, f"select node_id, extract(epoch from ts) from sensor_readings "
                                      f"where sim and ts between {ts(t0)} and {ts(t1)} order by node_id, ts"):
        stamps.setdefault(node_id, []).append(float(epoch))
    close = sum(1 for values in stamps.values() for a, b in zip(values, values[1:]) if b - a < 0.059)
    return (
        sorted(stamps) == SONAR_NODES and close == 0,
        f"{sum(len(v) for v in stamps.values())} readings from {len(stamps)} nodes; {close} too close",
    )


def score(state: dict, t0: datetime, t1: datetime, log: str, samples: list, extra: dict, sonar: str) -> dict:
    checks: dict[str, tuple[bool, str]] = {}
    checks["1 payloads conform"] = extra["verify"]

    seen = {row[0] for row in psql(state, f"select distinct node_id from node_health "
                                          f"where online and ts between {ts(t0)} and {ts(t1)}")}
    missing = sorted(set(SIMULATED) - seen)
    drops = windows(log, "dropout of")
    drop_ok = []
    for node_id, start, seconds in drops:
        index = 0 if any(zone.node_id == node_id for zone in ZONES) else 1
        bays = bays_of(node_id)
        went = any(start + timedelta(seconds=5) <= at <= start + timedelta(seconds=seconds - 2)
                   and all(states[bay][index] == "unknown" for bay in bays) for at, states in samples)
        back = any(start + timedelta(seconds=seconds + 15) <= at <= start + timedelta(seconds=seconds + 90)
                   and all(states[bay][index] != "unknown" for bay in bays) for at, states in samples)
        drop_ok.append(went and back)
    detail = f"missing {missing}; {sum(drop_ok)} of {len(drops)} dropouts went UNKNOWN and came back"
    if sonar == "nodes":
        checks["2 nodes online; dropouts to UNKNOWN and back"] = (
            not missing and bool(drops) and all(drop_ok), detail)
    else:
        alone, scored = box_silence_check(windows(log, "silence of"), samples)
        checks["2 nodes online; a silent box takes its own bay only"] = (
            not missing and all(drop_ok) and scored > 0 and alone == scored,
            f"{detail}; {alone} of {scored} silent boxes took their own bay only")

    used = {gate for row in psql(state, f"select entry_gate, exit_gate from sessions where status = 'closed' "
                                        f"and created_at between {ts(t0)} and {ts(t1)} "
                                        f"and card_uid not like 'SIMG%'") for gate in row}
    def alerts(kind: str) -> int:
        return int(psql(state, f"select count(*) from alerts where kind = '{kind}' "
                               f"and ts between {ts(t0)} and {ts(t1)}")[0][0])
    full, tagged = alerts("rejected_full"), alerts("tag_vehicle_mismatch")
    released = any(r["published"] for r in extra["released"]) and "[sim] manual release at" in log
    checks["3 four lanes, LOT_FULL, tag mismatch, a released hold"] = (
        GATES <= used and full > 0 and tagged > 0 and released,
        f"lanes {sorted(used & GATES)}; {full} LOT_FULL; {tagged} tag mismatches; "
        f"{len(extra['released'])} releases",
    )

    reported: dict[str, set[str]] = {"camera": set(), "ultrasonic": set()}
    occupied: dict[str, set[str]] = {"camera": set(), "ultrasonic": set()}
    for code, source, any_occupied in psql(
        state, f"select s.code, e.source::text, bool_or(e.state::text = 'occupied') from slot_events e "
               f"join slots s on s.id = e.slot_id where e.sim and e.ts between {ts(t0)} and {ts(t1)} "
               f"and e.source::text in ('camera', 'ultrasonic') group by s.code, e.source"):
        reported[source].add(code)
        if any_occupied == "t":
            occupied[source].add(code)
    both = occupied["camera"] & occupied["ultrasonic"]
    checks["4 every bay from both sources; 40 seen occupied by both"] = (
        len(reported["camera"]) == 60 and len(reported["ultrasonic"]) == 60 and len(both) >= 40,
        f"camera {len(reported['camera'])}, ultrasonic {len(reported['ultrasonic'])}, both occupied {len(both)}",
    )

    bins = windows(log, "obstacle in")
    disagreed = [code for code, start, seconds in bins if any(
        start + timedelta(seconds=15) <= at <= start + timedelta(seconds=seconds)
        and states[code] == ("free", "occupied") for at, states in samples)]
    checks["5 an obstacle: sonar occupied, camera free"] = (
        bool(disagreed), f"{len(disagreed)} of {len(bins)} obstacles: {disagreed}")

    if sonar == "nodes":
        checks["6 sonar timestamps distinct, 60 ms apart"] = sweep_check(state, t0, t1)
    else:
        # Unknown is the bridge's word on a box that says nothing, not a measurement.
        rows = [(node_id, int(index), datetime.fromtimestamp(float(epoch), UTC)) for node_id, index, epoch in psql(
            state, f"select node_id, sensor_index, extract(epoch from ts) from sensor_readings "
                   f"where sim and raw_state::text <> 'unknown' and ts between {ts(t0)} and {ts(t1)}")]
        clashes = box_turns.turns_check(rows)
        logins = {node_id for node_id, _, _ in rows}
        checks["6 neighbouring boxes never measure at once"] = (
            sorted(logins) == SONAR_NODES and not clashes,
            f"{len(rows)} readings from {len(logins)} logins; {len(clashes)} out of turn")

    checks["7 each zone's frame comes from Unity"] = extra["frames"]

    _, _, body = request(state, metrics_path(t0, t1), token=login(state))
    metrics = {m["source"]: m for m in json.loads(body)["metrics"] if m["period"] == "all"}
    truth = dict(psql(state, f"select sim::text, count(*) from slot_events where source::text = 'ground_truth' "
                             f"and ts between {ts(t0)} and {ts(t1)} group by sim"))
    checks["8 confusion matrices on Unity's ground truth"] = fr10_check(
        metrics, truth_sim=int(truth.get("true", 0)), truth_real=int(truth.get("false", 0)))

    checks["9 the guards: Unity refuses, the mock waits and resumes"] = extra["guards"]

    worst = re.findall(r"worst one-second window so far (\d+)", log)
    fps = float(worst[-1]) if worst else 0.0
    checks["10 at least 30 frames a second"] = (fps >= 30 and extra["unity_passed"], f"worst {fps:.0f} fps")
    return checks


# --- the run --------------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seconds", type=int, default=1200, help="How long Unity runs (spec: 20 minutes).")
    parser.add_argument("--manual", action="store_true", help="Press Play in the editor instead of batch mode.")
    parser.add_argument("--seed", type=int, help="Another random seed than SimConfig's, for a run with other traffic.")
    parser.add_argument("--sonar", choices=["boxes", "nodes"], default="boxes",
                        help="Sixty single boxes, or six nodes of ten sensors as before 2026-12-28.")
    parser.add_argument("--box-silent-share", type=float,
                        help="Another share of the time in which each box is silent than SimConfig's 1/70.")
    args = parser.parse_args()
    if not accept_stack.STATE.exists():
        sys.exit("no throwaway stack: run python sim/unity/tools/accept_stack.py up first")
    state = json.loads(accept_stack.STATE.read_text(encoding="utf-8"))
    LOGS.mkdir(parents=True, exist_ok=True)
    extra: dict = {"released": []}

    push_calibration.push(state["api"], login(state), push_calibration.DEFAULT_CAMERA_BASE)
    if args.manual:
        write_local_settings(state, args.sonar)

    # Whatever happens from here on, the children are stopped and the mock is left stopped.
    refusal = run = verify = verify_out = None
    try:
        # Check 9, second half: Unity refuses while the mock publishes.
        mock("up", "-d", "--no-deps", "mock")
        mock_up = wait_for(mock_log, MOCK_STARTED, 240)
        time.sleep(15)
        if args.manual:
            mark = EDITOR_LOG.stat().st_size if EDITOR_LOG.exists() else 0
            print("\n>>> Press Play on Assets/SmartParkingSim/Scenes/Lot.unity now: Unity must refuse.", flush=True)
            refused = wait_for(lambda: EDITOR_LOG.read_text(encoding="utf-8", errors="replace")[mark:],
                               "[sim] refusing to start: another publisher is live as", 300)
            print(">>> Press Stop.", flush=True)
            time.sleep(20)
        else:
            refusal = unity_test(state, REFUSAL_TEST, "accept-refusal", 0)
            if wait_or_kill(refusal, 1200):
                refused, _ = check.nunit_summary(LOGS / "accept-refusal.xml")
            else:
                refused = False
                print("(Unity's refusal test did not finish within 20 minutes and was killed)", flush=True)
        mock("stop", "mock")
        # The mock left without a will: wait for the backend's offline sweep before Unity starts.
        wait_for(lambda: "" if online_nodes(state) & set(SIMULATED) else "clear", "clear", 120)

        # Checks 1 and 6 listen for the whole run.
        stop_file = LOGS / "accept-verify.stop"
        stop_file.unlink(missing_ok=True)
        verify_out = (LOGS / "accept-verify.txt").open("w", encoding="utf-8")
        verify = subprocess.Popen(
            [sys.executable, str(TOOLS / "verify_simbridge.py"), "--port", str(state["mqtt_port"]),
             "--seconds", str(args.seconds + 3600), "--stop-file", str(stop_file), "--sonar", args.sonar],
            env={**os.environ, "MQTT_PASSWORD": state["mqtt_password_backend"]},
            stdout=verify_out, stderr=subprocess.STDOUT,
        )

        if args.manual:
            mark = EDITOR_LOG.stat().st_size if EDITOR_LOG.exists() else 0
            print(f"\n>>> Press Play now. Leave it running; you will be asked to press Stop in "
                  f"{args.seconds // 60} minutes.", flush=True)
            if not wait_for(lambda: "up" if set(SIMULATED) <= online_nodes(state) else "", "up", 600):
                sys.exit("Unity's 14 nodes did not come online within 10 minutes")
        else:
            run = unity_test(state, RUN_TEST, "accept-run", args.seconds, args.seed,
                             args.sonar, args.box_silent_share)
        t0 = now()
        samples: list = []
        seen_alerts: set[str] = set()
        mock_started_at = None
        mock_waited = False
        extra["frames"] = (False, "not reached")
        while (run.poll() is None) if run else (now() - t0).total_seconds() < args.seconds + 60:
            elapsed = (now() - t0).total_seconds()
            try:
                samples.append((now(), slot_states(state)))
                release_held_exits(state, t0, seen_alerts, extra["released"])
                if extra["frames"][1] == "not reached" and elapsed >= FRAMES_AT_S:
                    extra["frames"] = check_frames(state)
            except (subprocess.CalledProcessError, urllib.error.URLError, OSError, ValueError, KeyError) as exc:
                print(f"(a sample failed: {exc})", flush=True)
            try:
                if mock_started_at is None and elapsed >= MOCK_AT_S:
                    mock("up", "-d", "--no-deps", "mock")
                    mock_started_at = now()
                if mock_started_at is not None and not mock_waited:
                    mock_waited = MOCK_WAITING in mock_log()
            except (subprocess.CalledProcessError, OSError) as exc:
                print(f"(a mock call failed, to be retried: {exc})", flush=True)
            if run is not None and elapsed > args.seconds + 1800:
                kill(run)
                break
            time.sleep(SAMPLE_S)
        if run is None:
            print("\n>>> Press Stop now.", flush=True)
            wait_for(lambda: "gone" if not online_nodes(state) & set(SIMULATED) else "", "gone", 600)
        t1 = now()
        stop_file.touch()
        verifier_stopped = wait_or_kill(verify, 120)
        verify_out.close()
        verify_text = (LOGS / "accept-verify.txt").read_text(encoding="utf-8", errors="replace")
        last_line = verify_text.strip().splitlines()[-1] if verify_text.strip() else "no output"
        if verify.returncode:
            print(verify_text)  # the next run overwrites the file
        extra["verify"] = (
            verifier_stopped and verify.returncode == 0,
            last_line if verifier_stopped else f"the verifier did not stop within 120 s and was killed; {last_line}",
        )

        resumed = wait_for(mock_log, MOCK_RESUMED, 150)
        t1 = run_end(mock_log("--timestamps"), t1)
        mock("stop", "mock")
        extra["guards"] = (refused and mock_up and mock_waited and resumed,
                           f"unity refused {refused}; mock waited {mock_waited}; resumed {resumed}")

        if run is not None:
            log = (LOGS / "accept-run.log").read_text(encoding="utf-8", errors="replace")
            extra["unity_passed"], unity_summary = check.nunit_summary(LOGS / "accept-run.xml")
            print(f"Unity's run: {unity_summary}")
        else:
            log = EDITOR_LOG.read_text(encoding="utf-8", errors="replace")[mark:]
            extra["unity_passed"] = True

        checks = score(state, t0, t1, log, samples, extra, args.sonar)
        print("\ncheck                                                    result  detail")
        for name, (passed, detail) in checks.items():
            print(f"{name:<56} {'pass' if passed else 'FAIL':<7} {detail}")
        report = {"t0": t0.isoformat(), "t1": t1.isoformat(), "sonar": args.sonar,
                  "checks": {name: {"passed": passed, "detail": detail} for name, (passed, detail) in checks.items()}}
        (LOGS / "accept-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        return 0 if all(passed for passed, _ in checks.values()) else 1
    finally:
        for child in (refusal, run, verify):
            kill(child)
        if verify_out is not None:
            verify_out.close()
        if args.manual:
            remove_local_settings()
        with contextlib.suppress(OSError):
            accept_stack.compose("--profile", "sim", "stop", "mock", check=False, capture=True)


if __name__ == "__main__":
    raise SystemExit(main())
