#!/usr/bin/env python3
"""E8 - the platform against the Unity simulation, once per random seed.

    python Report/measurements/e08_unity.py run            # about 40 minutes per seed
    python Report/measurements/e08_unity.py summarise      # results/e08_unity.json from the raw files

The third round, since 2026-12-28, has sixty single boxes over the bays (sim/unity, SonarModel.Boxes). The
second one had six nodes of ten sensors. Its files are under results/before, and this script still reads them:

    python Report/measurements/e08_unity.py summarise --raw before/raw_nodes --name before/e08_unity_nodes

For each seed: a fresh throwaway stack (sim/unity/tools/accept_stack.py), the repository's own
acceptance run with that seed (accept_run.py --seed), then, before the stack goes, what the report needs:

  results/raw/e08-<seed>.json       the ten checks, the API's FR-10 answers, counts of sessions and alerts
  results/raw/e08-<seed>.csv.gz     every slot event of the run and of the ten minutes before it

`summarise` scores the raw events itself and asserts that its matrices equal the API's, so the figures
of the report do not rest on one implementation. The API also scores the rows with which Unity states
every bay's first state (all free, the easy part); the figures of the report count real changes only.

The first round (results/before) planned four seeds. They gave 752 changes, fewer than the 1,000 that
criterion A6 asks for, so two more were added. The second round, on the corrected platform, fixed the
same six before it began. Its first seed was run twice: the first time the traffic generator, which the
acceptance run starts on purpose to test the guard, began 2.7 s before Unity's process was gone, and its
sixty readings were counted as Unity's. accept_run.py now ends the run where the generator begins.

Every wrong state gets a cause. The simulator silences one node at a time for 40 to 70 s; the schedule
follows from the seed (Dropouts in Heartbeats.cs), so `dropouts` computes it again and `summarise`
asserts that the node really was silent then, and that a schedule saved from the log says the same.
Single boxes fall silent one by one, each for 1/70 of the time (BoxSilences.cs, an assumption). Their
silences are read from Unity's log; the drawn sonar nodes are then passed over, so that the zone nodes fall
silent at the same seconds in both rounds.
"""

import argparse
import csv
import gzip
import json
import re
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

SEEDS = [20261226, 20261227, 20261228, 20261229, 20261230, 20261231]
SETTLE_S = 10
#: The bridge calls a bay unknown this long after the last report of its box, and a box reports every 2 s.
BOX_LOST_S = 10
BOX_EVERY_S = 2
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
        "seed": seed, "sonar": report["sonar"], "report": report, "unity": done[:1], "counts": counts,
        "dropouts": [[node, start.isoformat(), seconds]
                     for node, start, seconds in accept_run.windows(log, "dropout of")],
        "box_silences": [[bay, start.isoformat(), seconds]
                         for bay, start, seconds in accept_run.windows(log, "silence of")],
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


def run(seeds: list[int], seconds: int, sonar: str) -> int:
    failed = []
    for seed in seeds:
        print(f"== seed {seed}: {datetime.now(UTC).isoformat(timespec='seconds')}", flush=True)
        py = sys.executable
        try:
            subprocess.run([py, str(TOOLS / "accept_stack.py"), "up"], check=True)
            code = subprocess.run([py, str(TOOLS / "accept_run.py"), "--seed", str(seed),
                                   "--seconds", str(seconds), "--sonar", sonar], check=False).returncode
            print(f"== seed {seed}: accept_run exit {code}", flush=True)
            if code:
                failed.append(seed)
            collect(seed)
        finally:
            subprocess.run([py, str(TOOLS / "accept_stack.py"), "down"], check=False)
    print(f"== done; seeds with a failed check: {failed or 'none'}", flush=True)
    return 0


# --- summarise --------------------------------------------------------------------------------


def load(seed: int, raw: Path = RAW) -> tuple[dict, list[dict]]:
    meta = json.loads((raw / f"e08-{seed}.json").read_text(encoding="utf-8"))
    with gzip.open(raw / f"e08-{seed}.csv.gz", "rt", encoding="utf-8", newline="") as file:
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


class DotNetRandom:
    """System.Random as Mono and the .NET Framework have it, which SimRandom.cs uses."""

    BIG = 2**31 - 1

    def __init__(self, seed: int) -> None:
        self.table, last, following = [0] * 56, 161803398 - abs(seed), 1
        self.table[55] = last
        for i in range(1, 55):
            self.table[21 * i % 55] = following
            following = (last - following) % self.BIG
            last = self.table[21 * i % 55]
        for _ in range(4):
            for i in range(1, 56):
                self.table[i] = (self.table[i] - self.table[1 + (i + 30) % 55]) % self.BIG
        self.one, self.two = 0, 21

    def uniform(self, low: float, high: float) -> float:
        self.one, self.two = self.one % 55 + 1, self.two % 55 + 1
        self.table[self.one] = (self.table[self.one] - self.table[self.two]) % self.BIG
        return low + self.table[self.one] / self.BIG * (high - low)


def lot() -> tuple[list[str], dict[tuple[str, str], str]]:
    """The nodes that can drop out, in the simulator's order, and the node of each (bay, source)."""
    text = (REPO / "sim/unity/Assets/SmartParkingSim/Runtime/Generated/LotData.generated.cs").read_text("utf-8")
    nodes = [node for node, kind in re.findall(r'new NodeData\("([\w-]+)", "(\w+)"', text) if kind in ("zone", "sonar")]
    zones = dict(re.findall(r'new ZoneData\((\d+), "[^"]+", "\w+", "\w+", "([\w-]+)"', text))
    owner = {}
    for bay, zone, sonar in re.findall(r'new BayData\("([\w-]+)", (\d+), "\w+", "([\w-]+)"', text):
        owner[bay, "camera"], owner[bay, "ultrasonic"] = zones[zone], sonar
    assert (len(nodes), len(owner)) == (10, 120)
    return nodes, owner


def dropouts(seed: int, begin: float, end: float, nodes: list[str]) -> list[tuple[str, float, float]]:
    """Heartbeats.cs: wait 240 to 420 s, pick a node, silence it for 40 to 70 s, and again."""
    rng, found = DotNetRandom(seed + 5), []
    start = begin + rng.uniform(240, 420)
    while start < end:
        node = nodes[int(rng.uniform(0, len(nodes)))]
        stop = start + rng.uniform(40, 70)
        found.append((node, start, stop))
        start = stop + rng.uniform(240, 420)
    return found


def boxed(meta: dict) -> bool:
    """Whether single boxes hung over the bays; a file without a word on it is from before them."""
    return meta.get("sonar", "nodes") == "boxes"


def silences(meta: dict, begin: float, end: float, nodes: list[str], owner: dict) -> dict[tuple[str, str], list]:
    """When each (bay, source) had nobody to speak for it, as (from, to)."""
    fallen = [(node, a, b) for node, a, b in dropouts(meta["seed"], begin, end, nodes)
              if not (boxed(meta) and node.startswith("sonar"))]
    quiet = {key: [(a, b) for node, a, b in fallen if node == owner[key]] for key in owner}
    for bay, start, seconds in meta.get("box_silences", []):
        a = datetime.fromisoformat(start).timestamp()
        if a < end:
            quiet[bay, "ultrasonic"].append((a, a + seconds))
    return quiet


def check_silences(meta: dict, quiet: dict, events: list[dict], begin: float, end: float, nodes: list[str]) -> None:
    for (bay, source), spans in quiet.items():
        own = [e for e in events if (e["bay"], e["source"]) == (bay, source)]
        for start, stop in spans:
            # The clock of the schedule starts up to 3 s before the first ground truth is written.
            said = [e for e in own if start + 3 < e["epoch"] < stop - 3]
            if boxed(meta) and source == "ultrasonic":
                # The bridge speaks for the silent box, once: unknown.
                lost = [e["epoch"] - start for e in said if e["state"] == "unknown"]
                assert len(lost) == len(said) and (lost or stop > end), (meta["seed"], bay, start, stop, said[:3])
                assert all(BOX_LOST_S - BOX_EVERY_S - 1 < t < BOX_LOST_S + 1 for t in lost), (bay, lost)
            else:
                assert not said, (meta["seed"], bay, source, start, stop, said[:3])
    logged = [(node, datetime.fromisoformat(at).timestamp(), seconds) for node, at, seconds in meta.get("dropouts", [])]
    fallen = [d for d in dropouts(meta["seed"], begin, end, nodes) if not (boxed(meta) and d[0].startswith("sonar"))]
    for (node, start, stop), (name, at, seconds) in zip(fallen, logged, strict=False):
        assert node == name and abs(at - start) < 3, (node, name)
        assert abs(stop - start - seconds) < 1


def scores(cells: dict[str, int]) -> dict:
    tp, fp, tn, fn = (cells[k] for k in ("tp", "fp", "tn", "fn"))
    n = tp + fp + tn + fn
    precision, recall = tp / (tp + fp) if tp + fp else None, tp / (tp + fn) if tp + fn else None
    f1 = 2 * precision * recall / (precision + recall) if precision and recall else None
    return {**cells, "n": n, "accuracy": common.share(tp + tn, n), "precision": precision, "recall": recall, "f1": f1}


def long_errors(truth: list, lines: dict, source: str, stopped: float, longer_than: float) -> list[tuple]:
    """Every stretch in which a source's last word on a bay is wrong for longer: bay, state said, from, to.
    "Unknown" is not wrong: it claims nothing."""
    real: dict[str, list[tuple[float, str]]] = {}
    for epoch, bay, state in truth:
        real.setdefault(bay, []).append((epoch, state))
    found = []
    for bay, changes in real.items():
        said = [(t, s) for t, s in lines.get((bay, source), []) if t >= changes[0][0]]
        now = {"real": changes[0][1], "said": None}
        since = None
        steps = [(t, "real", s) for t, s in changes] + [(t, "said", s) for t, s in said]
        for epoch, who, state in [*sorted(steps), (stopped, "end", "")]:
            now[who] = state
            wrong = now["said"] not in (None, "unknown") and now["said"] != now["real"]
            if since and (not wrong or who == "end" or now["said"] != since[1]):
                if epoch - since[0] > longer_than:
                    found.append((bay, since[1], since[0], epoch))
                since = None
            if wrong and since is None:
                since = (epoch, now["said"])
    return found


def summarise(seeds: list[int], raw: Path = RAW, name: str = "e08_unity") -> int:
    runs, total, everything = [], {s: {} for s in SOURCES}, {s: {} for s in SOURCES}
    latencies, undisturbed = {s: [] for s in SOURCES}, {s: [] for s in SOURCES}
    curve = {s: {d: [0, 0] for d in range(31)} for s in SOURCES}
    causes = {s: {"silent": 0, "late": 0, "run_ended": 0, "other": 0} for s in SOURCES}
    never_by = dict.fromkeys(SOURCES, 0)
    stuck: list[dict] = []
    nodes, owner = lot()
    for seed in seeds:
        meta, events = load(seed, raw)
        t0, t1 = (datetime.fromisoformat(meta["report"][k]).timestamp() for k in ("t0", "t1"))
        lines = timelines(events)
        truth = [(e["epoch"], e["bay"], e["state"]) for e in events
                 if e["source"] == "ground_truth" and t0 <= e["epoch"] <= t1]
        stopped = max(e["epoch"] for e in events if e["source"] in SOURCES)
        quiet = silences(meta, truth[0][0], stopped, nodes, owner)
        check_silences(meta, quiet, events, truth[0][0], stopped, nodes)
        first_seen: set[str] = set()
        changes = []
        for row in truth:
            if row[1] in first_seen:
                changes.append(row)
            first_seen.add(row[1])
        assert len(first_seen) == 60 and all(state == "free" for _, _, state in truth[:60])
        entry = {"seed": seed, "checks": meta["report"]["checks"], "truth_rows": len(truth), "changes": len(changes),
                 "counts": meta["counts"], "unity": meta["unity"], "disagreements": len(meta["disagreements"]),
                 "sonar": "boxes" if boxed(meta) else "nodes",
                 "silences": [[node, round(a - truth[0][0]), round(b - a)]
                              for node, a, b in dropouts(seed, truth[0][0], stopped, nodes)
                              if not (boxed(meta) and node.startswith("sonar"))],
                 "box_silences": [[bay, round(a - truth[0][0]), round(b - a)] for (bay, source), spans in quiet.items()
                                  if boxed(meta) and source == "ultrasonic" for a, b in spans]}
        obstacles = re.findall(r"'([\w-]+)'", next(v for k, v in entry["checks"].items() if k.startswith("5 "))["detail"])
        for source in SOURCES:
            for bay, said, a, b in long_errors(truth, lines, source, stopped, 15):
                silent = any(start <= b and a <= stop for start, stop in quiet[bay, source])
                values = [e["fill_ratio"] or e["distance_mm"] for e in events
                          if e["bay"] == bay and e["source"] == source and a <= e["epoch"] < b]
                # Without a reading of its own the stretch is only an old state, not the object.
                on_object = source == "ultrasonic" and said == "occupied" and bay in obstacles and values
                cause = "obstacle" if on_object else "silent" if silent else "other"
                stuck.append({"seed": seed, "source": source, "bay": bay, "said": said, "cause": cause,
                              "seconds": round(b - a, 1), "values": values})
            cells = matrix(truth, lines, source, SETTLE_S)
            api = next(m for m in meta["api_settle_10"]["metrics"] if m["source"] == source and m["period"] == "all")
            same = {"tp": "true_positive", "fp": "false_positive", "tn": "true_negative", "fn": "false_negative"}
            assert all(cells[k] == api["confusion"][v] for k, v in same.items()), (seed, source, cells, api["confusion"])
            for key, value in cells.items():
                everything[source][key] = everything[source].get(key, 0) + value
            cells = matrix(changes, lines, source, SETTLE_S)
            entry[source] = scores(cells)
            for key, value in cells.items():
                total[source][key] = total[source].get(key, 0) + value
            for delay in curve[source]:
                at = matrix(changes, lines, source, delay)
                curve[source][delay][0] += at["tp"] + at["tn"]
                curve[source][delay][1] += at["tp"] + at["tn"] + at["fp"] + at["fn"]
            for index, (epoch, bay, state) in enumerate(changes):
                following = [t for t, b, _ in changes[index + 1:] if b == bay]
                until = min(following[0] if following else t1, epoch + WINDOW.total_seconds())
                seen = [t for t, s in lines.get((bay, source), []) if epoch <= t <= until and s == state]
                one = matrix([(epoch, bay, state)], lines, source, SETTLE_S)
                silent = any(a <= epoch + SETTLE_S and epoch <= b for a, b in quiet[bay, source])
                ended = epoch + SETTLE_S > stopped
                if one["fp"] or one["fn"]:
                    cause = "silent" if silent else "run_ended" if ended else "late" if seen else "other"
                    causes[source][cause] += 1
                if not seen:
                    never_by[source] += 1
                    continue
                latencies[source].append(seen[0] - epoch)
                if not silent:
                    undisturbed[source].append(seen[0] - epoch)
        # A silence of its box in the middle of it can cut an object's stretch in two.
        assert {e["bay"] for e in stuck if e["seed"] == seed and e["cause"] == "obstacle"} == set(obstacles), (seed, obstacles)
        runs.append(entry)
    out = {
        **common.stamp("Report/measurements/e08_unity.py summarise"),
        "sonar": sorted({r["sonar"] for r in runs}), "evidence": "simulation", "seeds": seeds, "settle_s": SETTLE_S, "runs": runs,
        "changes": sum(r["changes"] for r in runs), "changes_never_reported": never_by,
        "total": {s: scores(total[s]) for s in SOURCES}, "wrong_because": causes, "wrong_for_longer_than_15_s": stuck,
        "total_with_first_states": {s: scores(everything[s]) for s in SOURCES},
        "latency_s": {s: common.spread(latencies[s]) for s in SOURCES},
        "latency_without_silence_s": {s: common.spread(undisturbed[s]) for s in SOURCES},
        "accuracy_by_delay": {s: {str(d): c / n for d, (c, n) in curve[s].items()} for s in SOURCES},
    }
    common.save(name, out)
    shown = ("changes", "changes_never_reported", "total", "wrong_because", "total_with_first_states", "latency_s",
             "latency_without_silence_s")
    print(json.dumps({k: out[k] for k in shown}, indent=1))
    for row in stuck:
        if row["cause"] != "silent":
            print(*row.values())
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["run", "summarise"])
    parser.add_argument("--seeds", type=int, nargs="+", default=SEEDS)
    parser.add_argument("--seconds", type=int, default=1200)
    parser.add_argument("--sonar", choices=["boxes", "nodes"], default="boxes", help="run: what hangs over the bays")
    parser.add_argument("--raw", default="raw", help="summarise: the folder of the raw files, under results/")
    parser.add_argument("--name", default="e08_unity", help="summarise: the result file, under results/")
    args = parser.parse_args()
    if args.action == "run":
        return run(args.seeds, args.seconds, args.sonar)
    return summarise(args.seeds, common.RESULTS / args.raw, args.name)


if __name__ == "__main__":
    raise SystemExit(main())
