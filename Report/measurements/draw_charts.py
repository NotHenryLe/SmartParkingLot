#!/usr/bin/env python3
"""The charts of the report, as vector PDFs drawn from the result files.

    ml/.venv/Scripts/python.exe Report/measurements/draw_charts.py [plates pairs delay storage ...]
"""

import json
import sys

import common
import matplotlib

matplotlib.use("pdf")
import matplotlib.pyplot as plt

FIGURES = common.HERE.parent / "figures"
INK, SOFT, GRID = "#191919", "#666666", "#e3e3e3"
BLUE, ORANGE, AQUA, GREY = "#257de0", "#f47230", "#00b894", "#b8b8b8"
plt.rcParams.update({
    "font.family": "sans-serif", "font.sans-serif": ["Arial", "DejaVu Sans"], "font.size": 9, "text.color": INK,
    "axes.labelcolor": SOFT, "axes.edgecolor": GREY, "xtick.color": SOFT, "ytick.color": INK, "axes.linewidth": 0.6,
    "axes.spines.top": False, "axes.spines.right": False, "pdf.fonttype": 42, "legend.frameon": False,
})


def load(name: str) -> dict:
    return json.loads((common.RESULTS / f"{name}.json").read_text(encoding="utf-8"))


def save(figure, name: str) -> None:
    figure.savefig(FIGURES / f"{name}.pdf", bbox_inches="tight", pad_inches=0.03, metadata={"CreationDate": None})
    plt.close(figure)
    print(f"figures/{name}.pdf")


def plates() -> None:
    d = load("e02_plates")
    figure, axis = plt.subplots(figsize=(6.2, 2.3))
    groups = [("all", "All plates"), ("double", "Two lines"), ("single", "One line")]
    for row, (key, label) in enumerate(groups):
        for shift, who, colour, marker, name in ((-0.15, "shipped", BLUE, "o", "Our reader"),
                                                 (0.15, "baseline", ORANGE, "s", "Published reader")):
            s = d[who][key]["plate"]
            y = row + shift
            axis.plot([100 * s["low"], 100 * s["high"]], [y, y], color=colour, lw=2, solid_capstyle="round")
            axis.plot(100 * s["value"], y, marker, color=colour, ms=7, mec="white", mew=1.2,
                      label=name if row == 0 else None)
            axis.text(101.6, y, f"{100 * s['value']:.1f} %  ({s['good']}/{s['n']})", va="center", color=INK, fontsize=8)
    axis.set_yticks(range(len(groups)), [label for _, label in groups])
    axis.invert_yaxis()
    axis.set_xlim(55, 101)
    axis.set_xlabel("Plates read without error, %")
    axis.grid(axis="x", color=GRID, lw=0.6)
    axis.set_axisbelow(True)
    axis.tick_params(length=0)
    axis.legend(loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=2, handletextpad=0.4)
    save(figure, "plates")


def pairs() -> None:
    o = load("e05_pairs")["outcomes"]
    parts = [("held", "Barrier stays closed", BLUE, "white"), ("warned", "Opens with a warning", AQUA, INK),
             ("passed", "Passes unnoticed", ORANGE, INK), ("not_compared", "Not compared", GREY, INK)]
    rows = [("different", f"Different cars\n{o['different']['n']:,} pairs"), ("same", f"Same car\n{o['same']['n']} pairs")]
    figure, axis = plt.subplots(figsize=(6.6, 1.75))
    for y, (key, _) in enumerate(rows):
        left = 0.0
        for part, name, colour, ink in parts:
            value = 100 * o[key][part]["value"]
            axis.barh(y, max(0, value - 0.3), left=left + 0.15, height=0.5, color=colour, label=name if y == 0 else None)
            if value >= 6:
                axis.text(left + value / 2, y, f"{value:.1f} %", ha="center", va="center", color=ink, fontsize=8.5)
            left += value
    axis.set_yticks(range(len(rows)), [label for _, label in rows])
    axis.invert_yaxis()
    axis.set_xlim(0, 100)
    axis.set_xticks([])
    axis.tick_params(length=0)
    for side in ("bottom", "left"):
        axis.spines[side].set_visible(False)
    axis.legend(loc="lower center", bbox_to_anchor=(0.45, 0.98), ncol=4, handlelength=0.9, handletextpad=0.4,
                columnspacing=1.3, fontsize=8.5)
    save(figure, "pairs")


def settle() -> None:
    d, before = load("e08_unity"), load("before/e08_unity")
    figure, axis = plt.subplots(figsize=(6.2, 2.7))
    for source, name, colour in (("camera", "Camera", BLUE), ("ultrasonic", "Ultrasound", ORANGE)):
        now = {"camera": "2.0", "ultrasonic": "1.8"}[source]
        for run, style, label in ((d, "-", f"{name}, every {now} s"), (before, (0, (2, 2)), f"{name}, every 3.0 s")):
            curve = run["accuracy_by_delay"][source]
            x = sorted(int(k) for k in curve)
            axis.plot(x, [100 * curve[str(k)] for k in x], color=colour, lw=2 if style == "-" else 1.2, ls=style,
                      label=label)
    axis.axvline(d["settle_s"], color=GREY, lw=0.8, ls=(0, (4, 3)))
    axis.text(d["settle_s"] + 0.4, 6, "scored here", color=SOFT, fontsize=8)
    axis.set_xlabel("Seconds after the true state of the bay changed")
    axis.set_ylabel("States that are right, %")
    axis.set_ylim(0, 102)
    axis.set_xlim(0, max(x))
    axis.grid(axis="y", color=GRID, lw=0.6)
    axis.set_axisbelow(True)
    axis.legend(loc="center right")
    save(figure, "settle")


def storage() -> None:
    d = load("e11_storage")
    names = {"slot_events": "Bay events, 1 year", "detections": "Vehicles at gates, 1 year", "sessions": "Sessions, 1 year",
             "sensor_readings": "Raw distances, 30 days", "node_health": "Heartbeats, 30 days"}
    size = {names[k]: v["bytes_after_a_year"] / 1e9 for k, v in d["tables"].items()}
    plain, small = names["slot_events"] + ",\nnot compressed", names["slot_events"] + ",\ncompressed after a week"
    size = {plain: size.pop(names["slot_events"]), small: d["slot_events_after_a_year"] / 1e9,
            **dict(sorted(size.items(), key=lambda r: -r[1]))}
    figure, axis = plt.subplots(figsize=(5.6, 2.5))
    axis.barh(list(size), list(size.values()), height=0.55, color=[GREY, *[BLUE] * (len(size) - 1)])
    for y, value in enumerate(size.values()):
        axis.text(value + 0.02 * size[plain], y, f"{value:.2f} GB", va="center", fontsize=8.5)
    axis.invert_yaxis()
    axis.set_xlim(0, size[plain] * 1.2)
    axis.set_xticks([])
    axis.spines["bottom"].set_visible(False)
    axis.tick_params(length=0)
    save(figure, "storage")


CHARTS = {"plates": plates, "pairs": pairs, "settle": settle, "storage": storage}

if __name__ == "__main__":
    for chart in sys.argv[1:] or CHARTS:
        CHARTS[chart]()
