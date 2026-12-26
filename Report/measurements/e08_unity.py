#!/usr/bin/env python3
"""E8 - the platform against the Unity simulation, once per random seed.

    python Report/measurements/e08_unity.py run            # about 40 minutes per seed
    python Report/measurements/e08_unity.py summarise      # results/e08_unity.json from the raw files

For each seed: a fresh throwaway stack (sim/unity/tools/accept_stack.py), the repository's own
acceptance run with that seed (accept_run.py --seed), then, before the stack goes, what the report needs:

  results/raw/e08-<seed>.json       the ten checks, the API's FR-10 answers, counts of sessions and alerts
  results/raw/e08-<seed>.csv.gz     every slot event of the run and of the ten minutes before it

`summarise` scores the raw events itself and asserts that its matrices equal the API's, so the figures
of the report do not rest on one implementation. The latency of a sensor is counted on real changes
only: the rows with which Unity states every bay's first state are left out.
"""

import argparse
import csv
import gzip
import json
import subprocess
import sys
import urllib.parse
from datetime import UTC, datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
RAW = HERE / "results" / "raw"
TOOLS = REPO / "sim" / "unity" / "tools"
sys.path[:0] = [str(HERE), str(TOOLS)]

import common

SEEDS = [20261226, 20261227, 20261228, 20261229]
SETTLE_S = 10
WINDOW = timedelta(minutes=10)
SOURCES = ("camera", "ultrasonic")


def collect(seed: int) -> None:
    import accept_run
    import accept_stack

    state = json.loads(accept_stack.STATE.read_text(encoding="utf-8"))
    report = json.loads((accept_run.LOGS / "accept-report.json").read_text(encoding="utf-8"))
    t0, t1 = (datetime.fromisoformat(report[k]) for k in ("t0", "t1"))
    span = {"from": t0.isoformat(), "to": t1.isoformat(), "include_sim": "true"}
    token = accept_run.login(state)

    def api(path: str, **extra):
        query = urllib.parse.urlencode({**span, **extra})
        _, _, body = accept_run.request(state, f"/api/v1/evaluation/{path}?{query}", token=token)
        return json.loads(body)

    between = f"between '{t0.isoformat()}' and '{t1.isoformat()}'"
    counts = {
        "alerts": dict(accept_run.psql(state, f"select kind::text, count(*) from alerts where ts {between} group by 1")),
        "sessions_by_status": dict(accept_run.psql(
            state, f"select status::text, count(*) from sessions where created_at {between} "
                   f"and card_uid not like 'SIMG%' group by 1")),
        "slot_events": dict(accept_run.psql(
            state, f"select source::text, count(*) from slot_events where ts {between} group by 1")),
        "sensor_readings": accept_run.psql(
            state, f"select count(*) from sensor_readings where ts {between}")[0][0],
    }
    log = (accept_run.LOGS / "accept-run.log").read_text(encoding="utf-8", errors="replace")
    done = [line for line in log.splitlines() if "[accept] done" in line]
    RAW.mkdir(parents=True, exist_ok=True)
    (RAW / f"e08-{seed}.json").write_text(json.dumps({
        **common.stamp("Report/measurements/e08_unity.py run"),
        "seed": seed, "report": report, "unity": done[:1], "counts": counts,
        "api_settle_0": api("metrics", settle_s=0), "api_settle_10": api("metrics", settle_s=SETTLE_S),
        "disagreements": api("disagreements", limit=5000),
    }, indent=1), encoding="utf-8")

    rows = accept_run.psql(
        state, f"select extract(epoch from e.ts), s.code, e.source::text, e.state::text, "
               f"coalesce(e.fill_ratio::text, ''), coalesce(e.distance_mm::text, '') "
               f"from slot_events e join slots s on s.id = e.slot_id "
               f"where e.sim and e.ts between '{(t0 - WINDOW).isoformat()}' and '{t1.isoformat()}' order by e.ts")
    with gzip.open(RAW / f"e08-{seed}.csv.gz", "wt", encoding="utf-8", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(["epoch", "bay", "source", "state", "fill_ratio", "distance_mm"])
        writer.writerows(rows)


def run(seeds: list[int], seconds: int) -> int:
    failed = []
    for seed in seeds:
        print(f"== seed {seed}: {datetime.now(UTC).isoformat(timespec='seconds')}", flush=True)
        py = sys.executable
        try:
            subprocess.run([py, str(TOOLS / "accept_stack.py"), "up"], check=True)
            code = subprocess.run([py, str(TOOLS / "accept_run.py"), "--seed", str(seed),
                                   "--seconds", str(seconds)], check=False).returncode
            print(f"== seed {seed}: accept_run exit {code}", flush=True)
            if code:
                failed.append(seed)
            collect(seed)
        finally:
            subprocess.run([py, str(TOOLS / "accept_stack.py"), "down"], check=False)
    print(f"== done; seeds with a failed check: {failed or 'none'}", flush=True)
    return 0


# --- summarise --------------------------------------------------------------------------------


def load(seed: int) -> tuple[dict, list[dict]]:
    meta = json.loads((RAW / f"e08-{seed}.json").read_text(encoding="utf-8"))
    with gzip.open(RAW / f"e08-{seed}.csv.gz", "rt", encoding="utf-8", newline="") as file:
        events = [{**row, "epoch": float(row["epoch"])} for row in csv.DictReader(file)]
    return meta, events


def timelines(events: list[dict]) -> dict[tuple[str, str], list[tuple[float, str]]]:
    lines: dict[tuple[str, str], list[tuple[float, str]]] = {}
    for event in events:
        lines.setdefault((event["bay"], event["source"]), []).append((event["epoch"], event["state"]))
    return lines


def matrix(truth: list[tuple[float, str, str]], lines: dict, source: str, settle: float) -> dict[str, int]:
    cells = {"tp": 0, "fp": 0, "tn": 0, "fn": 0, "unknown": 0, "no_opinion": 0}
    for epoch, bay, state in truth:
        at = epoch + settle
        before = [s for t, s in lines.get((bay, source), []) if at - WINDOW.total_seconds() <= t <= at]
        if not before:
            cells["no_opinion"] += 1
        elif before[-1] == "unknown":
            cells["unknown"] += 1
        else:
            occupied, said = state == "occupied", before[-1] == "occupied"
            cells["tp" if occupied and said else "fp" if said else "fn" if occupied else "tn"] += 1
    return cells


def scores(cells: dict[str, int]) -> dict:
    tp, fp, tn, fn = (cells[k] for k in ("tp", "fp", "tn", "fn"))
    n = tp + fp + tn + fn
    precision, recall = tp / (tp + fp) if tp + fp else None, tp / (tp + fn) if tp + fn else None
    f1 = 2 * precision * recall / (precision + recall) if precision and recall else None
    return {**cells, "n": n, "accuracy": common.share(tp + tn, n), "precision": precision, "recall": recall, "f1": f1}


def summarise(seeds: list[int]) -> int:
    runs, total, latencies = [], {s: {} for s in SOURCES}, {s: [] for s in SOURCES}
    curve = {s: {d: [0, 0] for d in range(31)} for s in SOURCES}
    changes_total = 0
    never_by = dict.fromkeys(SOURCES, 0)
    for seed in seeds:
        meta, events = load(seed)
        t0, t1 = (datetime.fromisoformat(meta["report"][k]).timestamp() for k in ("t0", "t1"))
        lines = timelines(events)
        truth = [(e["epoch"], e["bay"], e["state"]) for e in events
                 if e["source"] == "ground_truth" and t0 <= e["epoch"] <= t1]
        first_seen: set[str] = set()
        changes = []
        for epoch, bay, state in truth:
            if bay in first_seen:
                changes.append((epoch, bay, state))
            first_seen.add(bay)
        changes_total += len(changes)
        entry = {"seed": seed, "checks": meta["report"]["checks"], "truth_rows": len(truth), "changes": len(changes),
                 "counts": meta["counts"], "unity": meta["unity"], "disagreements": len(meta["disagreements"])}
        for source in SOURCES:
            cells = matrix(truth, lines, source, SETTLE_S)
            api = next(m for m in meta["api_settle_10"]["metrics"] if m["source"] == source and m["period"] == "all")
            same = {"tp": "true_positive", "fp": "false_positive", "tn": "true_negative", "fn": "false_negative"}
            assert all(cells[k] == api["confusion"][v] for k, v in same.items()), (seed, source, cells, api["confusion"])
            entry[source] = scores(cells)
            for key, value in cells.items():
                total[source][key] = total[source].get(key, 0) + value
            for delay in curve[source]:
                at = matrix(truth, lines, source, delay)
                curve[source][delay][0] += at["tp"] + at["tn"]
                curve[source][delay][1] += at["tp"] + at["tn"] + at["fp"] + at["fn"]
            for index, (epoch, bay, state) in enumerate(changes):
                following = [t for t, b, _ in changes[index + 1:] if b == bay]
                until = min(following[0] if following else t1, epoch + WINDOW.total_seconds())
                seen = [t for t, s in lines.get((bay, source), []) if epoch <= t <= until and s == state]
                if seen:
                    latencies[source].append(seen[0] - epoch)
                else:
                    never_by[source] += 1
        runs.append(entry)
    out = {
        **common.stamp("Report/measurements/e08_unity.py summarise"),
        "evidence": "simulation", "seeds": seeds, "settle_s": SETTLE_S, "runs": runs, "changes": changes_total,
        "changes_never_reported": never_by,
        "total": {s: scores(total[s]) for s in SOURCES},
        "latency_s": {s: common.spread(latencies[s]) for s in SOURCES},
        "accuracy_by_delay": {s: {str(d): c / n for d, (c, n) in curve[s].items()} for s in SOURCES},
    }
    common.save("e08_unity", out)
    print(json.dumps({k: out[k] for k in ("changes", "changes_never_reported", "total", "latency_s")}, indent=1))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["run", "summarise"])
    parser.add_argument("--seeds", type=int, nargs="+", default=SEEDS)
    parser.add_argument("--seconds", type=int, default=1200)
    args = parser.parse_args()
    return run(args.seeds, args.seconds) if args.action == "run" else summarise(args.seeds)


if __name__ == "__main__":
    raise SystemExit(main())
