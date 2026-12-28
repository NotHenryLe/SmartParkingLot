#!/usr/bin/env python3
"""E14 - what the camera upgrade adds to a lot that already has a box over every bay.

    python Report/measurements/e14_upgrade.py        # results/e14_upgrade.json from E8's raw files

It replays the six recorded runs of E8 and asks, for every bay and every moment, what the board would have
shown under the platform's own rule (services/slot_state.py: the primary source while it is fresh, then the
other one, then "unknown"):

  box       the ultrasonic part of the box alone, which is the base system
  behind    the same, with the zone camera standing in while the box is silent
  first     the zone camera first and the box behind it

All are scored on the same bays at the same moments, so the differences are paired. The unit of the interval
is the run (n = 6), because bays of one run share their traffic.

Two things the recording cannot give are added by calculation and marked so in the result:

  * The simulated camera draws its vehicle mask, so it makes no detection errors. `with_real_network` lets the
    camera be wrong in a share 1 - a of the bay-time, with a from published tests on photos of real lots. A
    parked vehicle that is missed stays missed, so the 2-of-3 rule does not remove such an error.
  * How often an object stands in a free bay, and how often a box falls silent, are settings of the
    simulator. The gain follows them, so `object_share` and `box_silent_share` are saved beside it, and
    `by_silent_share` gives the gain for other shares: the runs are cut into the time in which a bay's box
    is silent and the rest, and the two parts are weighed again.

A silent box ends in the recording itself, where the bridge says "unknown" ten seconds after its last word.
A silent node says nothing, and the platform's own rule is applied to it. So the script also reads the runs
from before 2026-12-28, when six nodes of ten sensors stood for the boxes:

    python Report/measurements/e14_upgrade.py --raw before/raw_nodes --name before/e14_upgrade_nodes
"""

import argparse
import itertools
import json
import math
import re
import statistics
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import common
import e08_unity as e08

#: Settings of the platform (config.py): a source older than this is not believed.
FRESH_S = 150.0
#: Two-sided 95 % quantile of Student's t with five degrees of freedom.
T5 = 2.5706
KINDS = ("right", "wrong", "unknown")
SYSTEMS = ("box", "behind", "first")

#: How right the box's own sensor is in a real lot is not known. The simulated one is nearly perfect, so the gain
#: is also given for a sensor that is wrong in a further 2, 5 and 10 % of its bay-time. These shares are assumed.
BOX_ALSO_WRONG = (0.0, 0.02, 0.05, 0.10)

#: How often a real box is silent is not known either. Assumed shares of the time; the runs have about 1.4 %.
BOX_SILENT = (0.001, 0.005, 0.05)

#: Accuracy of a deep network per bay and photo, from papers. `own` says whether the network was trained on
#: photos of the lot (or dataset) it was tested on.
PUBLISHED = {
    "yolo11n_not_trained": {"a": 0.9510, "own": False, "source": "da Luz 2024, Table 3, YOLOv11n, 3,484 images of one lot, "
                            "balanced accuracy"},
    "mobilenetv3_other_lots": {"a": 0.955, "own": False, "source": "Hochuli 2023, Table IV, MobileNetV3 trained on PKLot, "
                               "mean of eleven unseen cameras"},
    "mobilenetv3_same_lot": {"a": 0.9769, "own": True, "source": "Yuldashev 2023, Table 6, modified MobileNetV3, "
                             "CNRPark-EXT, test part"},
    "yolov9e_not_trained": {"a": 0.9968, "own": False, "source": "da Luz 2024, Table 3, YOLOv9e, 16 s a photo on a Raspberry Pi 4"},
}


def said(line: list[tuple[float, str]], silences: list[tuple[float, float]], unknown_after: float):
    """What the platform holds for one source, as (from, state) steps: an event sets the state, a silent node
    turns it to unknown `unknown_after` seconds later, and so does a source older than FRESH_S."""
    steps = []
    for index, (t, state) in enumerate(line):
        steps.append((t, state))
        until = line[index + 1][0] if index + 1 < len(line) else math.inf
        ends = [t + FRESH_S] + [a + unknown_after for a, b in silences if t <= a + unknown_after and a >= t - 1e-6]
        if min(ends) < until:
            steps.append((min(ends), "unknown"))
    return steps


def at(steps: list[tuple[float, str]], t: float) -> str:
    state = "unknown"
    for start, value in steps:
        if start > t:
            break
        state = value
    return state


def replay(meta: dict, events: list[dict], nodes: list[str], owner: dict, unknown_after: float,
           bridge: bool = True) -> dict:
    """How long each system showed what, in one run. Without the `bridge` nobody says "unknown" for a silent
    box, and it is given up as late as a silent node."""
    if not bridge:
        events = [e for e in events if e["state"] != "unknown"]
    t0, t1 = (datetime.fromisoformat(meta["report"][k]).timestamp() for k in ("t0", "t1"))
    lines = e08.timelines(events)
    truth = [(e["epoch"], e["bay"], e["state"]) for e in events if e["source"] == "ground_truth" and t0 <= e["epoch"] <= t1]
    stopped = max(e["epoch"] for e in events if e["source"] in e08.SOURCES)
    silences = e08.silences(meta, truth[0][0], stopped, nodes, owner)
    begin = min(t for t, _, _ in truth[60:])
    check = next(v for k, v in meta["report"]["checks"].items() if k.startswith("5 "))["detail"]
    objects = set(re.findall(r"'([\w-]+)'", check))
    seconds = {}

    def add(*key, amount: float) -> None:
        seconds[key] = seconds.get(key, 0.0) + amount

    for bay in {b for _, b, _ in truth}:
        real = [(t, s) for t, b, s in truth if b == bay]
        steps, quiet = {}, {}
        for source in e08.SOURCES:
            down = silences[bay, source]
            spoken_for = bridge and e08.boxed(meta) and source == "ultrasonic"
            steps[source] = said(lines[bay, source], [] if spoken_for else down, unknown_after)
            quiet[source] = [(a, next((t for t, s in lines[bay, source] if t >= b - 1 and s != "unknown"), stopped))
                             for a, b in down]
        for a, b in silences[bay, "ultrasonic"]:
            add("box silent", amount=max(0.0, min(b, stopped) - max(a, begin)))
        edges = sorted({begin, stopped, *(t for t, _ in real), *(t for s in steps.values() for t, _ in s),
                        *(t for pairs in quiet.values() for pair in pairs for t in pair)})
        edges = [t for t in edges if begin <= t <= stopped]
        for start, end in itertools.pairwise(edges):
            middle, amount = (start + end) / 2, end - start
            now = at(real, middle)
            view = {s: at(steps[s], middle) for s in e08.SOURCES}
            box, camera = (view["ultrasonic"], "ultrasonic"), (view["camera"], "camera")
            shown = {"box": box, "behind": box if box[0] != "unknown" else camera,
                     "first": camera if camera[0] != "unknown" else box}
            running = not any(a <= middle <= b for pairs in quiet.values() for a, b in pairs)
            heard = not any(a <= middle <= b for a, b in quiet["ultrasonic"])
            since = middle - max((t for t, _ in real if t <= middle), default=begin)
            object_here = bay in objects and now == "free" and view["ultrasonic"] == "occupied" and since > 15
            for system, (state, by) in shown.items():
                kind = "unknown" if state == "unknown" else "right" if state == now else "wrong"
                add(system, "all", kind, amount=amount)
                add(system, "all", by, kind, amount=amount)
                add(system, "box heard" if heard else "box lost", kind, amount=amount)
                if running:
                    add(system, "running", kind, amount=amount)
                    add(system, "running", by, kind, amount=amount)
                    if kind == "wrong":
                        add(system, "cause", "object" if object_here and by == "ultrasonic" else
                            "change" if since <= 15 else "other", amount=amount)
            if running and object_here:
                add("object", amount=amount)
            if not running:
                add("silent", amount=amount)
    return {"seed": meta["seed"], "seconds": seconds}


def at_silent_share(runs: list[dict], system: str, share: float) -> float:
    """The share of right bay-time if the boxes were silent for `share` of the time instead of the runs'.
    A box counts as lost from its last word to its first state after it, a little longer than its silence."""
    def time(*key) -> float:
        return sum(run["seconds"].get(key, 0.0) for run in runs)

    lost, heard = (sum(time(system, when, k) for k in KINDS) for when in ("box lost", "box heard"))
    weight = lost / (lost + heard) * share / (time("box silent") / (lost + heard))
    return ((1 - weight) * time(system, "box heard", "right") / heard
            + weight * time(system, "box lost", "right") / lost)


def paired(differences: list[float]) -> dict:
    mean, half = statistics.mean(differences), T5 * statistics.stdev(differences) / math.sqrt(len(differences))
    return {"mean": mean, "low": mean - half, "high": mean + half, "runs": differences}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--raw", default="raw", help="the folder of E8's raw files, under results/")
    parser.add_argument("--name", default="e14_upgrade", help="the result file, under results/")
    args = parser.parse_args()
    nodes, owner = e08.lot()
    silent = json.loads((common.RESULTS / "e13_silent.json").read_text(encoding="utf-8"))
    # E13 counts from the last heartbeat, which is on average half an interval before the silence.
    unknown_after = silent["seconds"]["median"] - silent["heartbeat_s"] / 2
    recorded = [e08.load(seed, common.RESULTS / args.raw) for seed in e08.SEEDS]
    runs = [replay(meta, events, nodes, owner, unknown_after) for meta, events in recorded]

    def of(run: dict, *key) -> float:
        return run["seconds"].get(key, 0.0)

    def part(run: dict, system: str, when: str, kind: str) -> float:
        return of(run, system, when, kind) / sum(of(run, system, when, k) for k in KINDS)

    def over(system: str, when: str) -> dict:
        whole = sum(of(r, system, when, k) for r in runs for k in KINDS)
        return {"bay_hours": whole / 3600, **{k: sum(of(r, system, when, k) for r in runs) / whole for k in KINDS}}

    out = {**common.stamp("Report/measurements/e14_upgrade.py"),
           "evidence": "replay of E8's simulated runs under the platform's display rule", "seeds": e08.SEEDS,
           "sonar": sorted({"boxes" if e08.boxed(meta) else "nodes" for meta, _ in recorded}),
           "unknown_after_s": unknown_after, "fresh_s": FRESH_S}
    for when in ("running", "all"):
        out[when] = {system: over(system, when) for system in SYSTEMS}
        for system in SYSTEMS[1:]:
            out[when][system]["gain"] = paired([part(r, system, when, "right") - part(r, "box", when, "right") for r in runs])
    running, whole = (sum(of(r, "box", when, k) for r in runs for k in KINDS) for when in ("running", "all"))
    out["wrong_because"] = {system: {cause: sum(of(r, system, "cause", cause) for r in runs) / running
                                     for cause in ("object", "change", "other")} for system in SYSTEMS}
    out["object_share"] = sum(of(r, "object") for r in runs) / running
    out["silent_share"] = sum(of(r, "silent") for r in runs) / whole
    out["box_silent_share"] = sum(of(r, "box silent") for r in runs) / whole
    out["box_silences"] = sum(len(meta.get("box_silences", [])) for meta, _ in recorded)
    if out["sonar"] == ["boxes"]:
        late = [replay(meta, events, nodes, owner, unknown_after, bridge=False) for meta, events in recorded]
        out["gain_if_given_up_like_a_node"] = paired(
            [part(r, "behind", "all", "right") - part(r, "box", "all", "right") for r in late])
    out["by_silent_share"] = []
    for share in sorted((*BOX_SILENT, out["box_silent_share"])):
        right_at = {system: at_silent_share(runs, system, share) for system in SYSTEMS}
        out["by_silent_share"].append({"silent": share, "measured": share == out["box_silent_share"], **right_at,
                                       "gain": {s: right_at[s] - right_at["box"] for s in SYSTEMS[1:]}})

    def right(system: str, when: str, a: float = 1.0, b: float = 1.0) -> float:
        """The share of right bay-time when the camera is right in a share `a` and the box in a share `b` of the
        time in which the simulated one is; each error turns a right state into a wrong one and back."""
        time = {(by, k): sum(of(r, system, when, by, k) for r in runs) for by in e08.SOURCES for k in KINDS}
        total = sum(share * time[by, "right"] + (1 - share) * time[by, "wrong"]
                    for by, share in (("camera", a), ("ultrasonic", b)))
        return total / (running if when == "running" else whole)

    out["with_real_network"] = {
        name: {**entry, "gain": {system: {when: right(system, when, entry["a"]) - out[when]["box"]["right"]
                                          for when in ("running", "all")} for system in SYSTEMS[1:]}}
        for name, entry in PUBLISHED.items()}
    steps = [a / 10000 for a in range(8000, 10001)]
    out["camera_first_needs"] = {when: next(a for a in steps if right("first", when, a) >= out[when]["box"]["right"])
                                 for when in ("running", "all")}
    out["with_real_box"] = []
    for error in BOX_ALSO_WRONG:
        base = right("box", "all", b=1 - error)
        needs = next((a for a in steps if right("first", "all", a, 1 - error) >= right("behind", "all", a, 1 - error)), None)
        out["with_real_box"].append({
            "also_wrong": error, "box": base, "camera_first_beats_behind_from": needs,
            "gain": {name: {system: right(system, "all", entry["a"], 1 - error) - base for system in SYSTEMS[1:]}
                     for name, entry in PUBLISHED.items()}})
    common.save(args.name, out)
    print(json.dumps({k: v for k, v in out.items() if k not in ("machine", "command")}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
