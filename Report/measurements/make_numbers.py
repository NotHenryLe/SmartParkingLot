#!/usr/bin/env python3
"""Turn the result files into LaTeX: Report/numbers.tex, one macro for each measured number.

    python Report/measurements/make_numbers.py

A measured number appears in the report only through one of these macros. A result that is not there yet
becomes a visible \\todo, so that a missing measurement cannot pass for a number.
"""

import json
import re

import common

OUT = common.HERE.parent / "numbers.tex"
macros: dict[str, str] = {}
sources: dict[str, str] = {}
current = ""


def load(name: str) -> dict | None:
    global current
    current = name
    path = common.RESULTS / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def put(name: str, value) -> None:
    assert re.fullmatch(r"[A-Za-z]+", name), name
    assert name not in macros, name
    macros[name], sources[name] = str(value), current


def count(n: float) -> str:
    """12345 -> 12{,}345"""
    return f"{round(n):,}".replace(",", "{,}")


def pct(value: float, digits: int = 1) -> str:
    return f"{100 * value:.{digits}f}"


def prop(prefix: str, s: dict) -> None:
    put(prefix + "Good", count(s["good"]))
    put(prefix + "N", count(s["n"]))
    put(prefix + "Pct", pct(s["value"]))
    put(prefix + "CI", f"{pct(s['low'])}--{pct(s['high'])}")


def cell(s: dict) -> str:
    return f"{count(s['good'])}/{count(s['n'])} & {pct(s['value'])} & {pct(s['low'])}--{pct(s['high'])}"


def rows(name: str, lines: list[str]) -> None:
    put(name, " \\\\\n    ".join(lines) + " \\\\")


def words(text: str) -> str:
    return text.replace("_", " ")


def facts() -> None:
    if d := load("e00_facts"):
        rows("CodeRows", [rf"\path{{{p['folder']}}} & {p['language']} & {p['files']} & {count(p['lines'])} & {p['task']}"
                          for p in d["code"]])
        put("CodeLines", count(sum(p["lines"] for p in d["code"])))
        put("TestLines", count(d["tests"]["lines"]))
        put("TyTrain", count(d["body_type_photos"]["train"]))


def plates() -> None:
    if d := load("e02_plates"):
        for who, key in (("Pl", "shipped"), ("Bs", "baseline")):
            for part, name in (("all", ""), ("single", "One"), ("double", "Two")):
                prop(f"{who}{name}Img", d[key][part]["image"])
                prop(f"{who}{name or 'All'}", d[key][part]["plate"])
        put("PlTrain", count(d["split_images"]["train"]))
        put("PlVal", count(d["split_images"]["val"]))
        put("PlWrongSame", d["wrong_images"]["same length"])
        put("PlWrongOther", d["wrong_images"]["missing or extra character"])
        put("PlWrongTotal", sum(d["wrong_images"].values()))


NAMES = {"sedan": "Sedan", "suv_crossover": "SUV or crossover", "hatchback": "Hatchback", "pickup": "Pickup",
         "van_minibus": "Van or minibus"}


def types() -> None:
    if d := load("e03_types"):
        prop("TyHead", d["head"]["top1"])
        prop("TyZero", d["zero_shot"]["top1"])
        prop("TyAll", d["service"]["top1"])
        prop("TyVtid", d["service"]["by_source"]["vtid2"])
        prop("TyCars", d["service"]["by_source"]["stanford_cars"])
        lines = []
        for c in d["classes"]:
            head, whole, said = d["head"]["per_class"][c], d["service"]["per_class"][c], d["service"]["confusion"][c]
            lines.append(f"{NAMES[c]} & {count(head['n'])} & {pct(head['recall'])} & {pct(whole['recall'])} & "
                         f"{said.get('truck', 0)} & {said.get('other', 0)} & "
                         f"{head['n'] - said.get(c, 0) - said.get('truck', 0) - said.get('other', 0)}")
        rows("TypeRows", lines)
        said = d["service"]["confusion"]
        put("TyTruck", sum(c.get("truck", 0) for c in said.values()))
        put("TyOther", sum(c.get("other", 0) for c in said.values()))
        put("TySuvTruck", said["suv_crossover"].get("truck", 0))
        put("TySuvN", d["service"]["per_class"]["suv_crossover"]["n"])
        wrong = d["service"]["top1"]["n"] - d["service"]["top1"]["good"]
        put("TyWrong", wrong)
        put("TyElse", wrong - sum(c.get("truck", 0) + c.get("other", 0) for c in said.values()))


def colours() -> None:
    if d := load("e04_colours"):
        for prefix, key in (("CoHeld", "cars_held_out"), ("CoAll", "cars_all"), ("CoMoto", "motorbikes")):
            prop(prefix, d[key]["right"])
            prop(prefix + "Fit", d[key]["fits"])
        put("CoBlueHeld", d["cars_held_out"]["wrongly_blue"])
        put("CoBlueAll", d["cars_all"]["wrongly_blue"])
        by = sorted(d["by_colour_all_cars"].items(), key=lambda kv: -kv[1]["right"]["n"])
        rows("ColourRows", [f"{words(c).capitalize()} & {v['right']['n']} & {v['right']['good']} & "
                            f"{pct(v['right']['value'], 0)} & {v['fits']['good']} & {pct(v['fits']['value'], 0)}"
                            for c, v in by])


def pairs() -> None:
    if d := load("e05_pairs"):
        put("PrPhotos", d["photos"])
        put("PrN", count(d["outcomes"]["different"]["n"]))
        put("PsN", d["outcomes"]["same"]["n"])
        for prefix, key in (("Pr", "different"), ("Ps", "same")):
            for name, outcome in (("Held", "held"), ("Warned", "warned"), ("Passed", "passed"), ("None", "not_compared")):
                prop(prefix + name, d["outcomes"][key][outcome])
        o = d["outcomes"]["different"]
        put("PrCaughtPct", pct((o["held"]["good"] + o["warned"]["good"]) / o["n"]))


def recogniser_time() -> None:
    if d := load("e06_recogniser_time"):
        for prefix, size in (("RcFhd", "1920x1080"), ("RcBig", "4000x2250")):
            s = d["sizes"][size]
            put(prefix + "N", s["seconds"]["n"])
            for name, key in (("Med", "median"), ("Pfn", "p95"), ("Max", "max")):
                put(prefix + name, f"{s['seconds'][key]:.2f}")
                put(prefix + "Four" + name, f"{s['four_at_once_seconds'][key]:.2f}")
        labels = {"decode": "Decode the photo", "vehicles": "Find vehicles", "plates": "Find plates",
                  "ocr": "Read characters", "encoder": "Describe the vehicles", "colour": "Colour", "total": "Total"}
        rows("StepRows", [f"{label} & " + " & ".join(
            f"{d['sizes'][size]['steps_ms'][key][q]:.0f}" for size in ("1920x1080", "4000x2250") for q in ("median", "p95"))
            for key, label in labels.items()])


SCENARIOS = {
    "honest": ("Same vehicle, own card", "opens", "opens"),
    "swapped_vehicle": ("Plate moved to another car (S5)", "opens", "holds or warns"),
    "other_plate": ("Card used for another car (S4)", "opens", "holds"),
    "covered_plate": ("Plate covered at the exit (S6)", "opens", "holds"),
    "bare_plate": ("Loose plate shown to the camera (S6)", "opens", "holds"),
    "two_plates": ("Two plates in the picture (S6)", "opens", "holds"),
    "duplicate_plate": ("Two cars with one plate, both leave (S7)", "opens", "holds"),
    "card_used_twice": ("Card tapped twice at the entry", "refuses", "refuses"),
    "card_without_entry": ("Card without an open session", "refuses", "refuses"),
    "exit_camera_silent": ("Exit camera dead (S8)", "opens", "opens, flags"),
    "recogniser_stopped": ("Recogniser stopped (S8)", "opens", "opens, flags"),
}


def gate() -> None:
    first = load("e07_gate")
    if d := load("after/e07_gate"):
        for name, scenario in d["scenarios"].items():
            assert all(scenario[k] == first["scenarios"][name][k] for k in ("answers", "opened_with_a_warning")), name
        put("GtAgainInPfn", f"{d['photo_to_open_s']['entry']['p95']:.2f}")
        put("GtAgainOutPfn", f"{d['photo_to_open_s']['exit']['p95']:.2f}")
    if d := load("e07_gate"):
        for prefix, step in (("GtIn", "entry"), ("GtOut", "exit")):
            s = d["photo_to_open_s"][step]
            put(prefix + "N", s["n"])
            for name, key in (("Med", "median"), ("Pfn", "p95"), ("Max", "max")):
                put(prefix + name, f"{s[key]:.2f}")
        put("GtAnMed", f"{d['analysis_ms']['median'] / 1000:.2f}")
        put("GtAnPfn", f"{d['analysis_ms']['p95'] / 1000:.2f}")
        lines = []
        for key, (label, card, wanted) in SCENARIOS.items():
            s = d["scenarios"][key]
            opened = s["answers"].get("open", 0)
            warned = s["opened_with_a_warning"]
            stopped = s["n"] - opened
            lines.append(f"{label} & {s['n']} & {card} & {wanted} & {stopped} & {warned} & {opened - warned} & "
                         f"{s['seconds']['median']:.2f}")
        rows("GateRows", lines)
        s = d["scenarios"]["swapped_vehicle"]
        opened = s["answers"].get("open", 0)
        put("GtSwapN", s["n"])
        put("GtSwapHeld", s["n"] - opened)
        put("GtSwapWarned", s["opened_with_a_warning"])
        put("GtSwapPassed", opened - s["opened_with_a_warning"])
        h = d["scenarios"]["honest"]
        put("GtHonestN", h["n"])
        put("GtHonestHeld", h["n"] - h["answers"].get("open", 0))
        put("GtHonestWarned", h["opened_with_a_warning"])
        put("GtDupN", d["scenarios"]["duplicate_plate"]["n"])
        put("GtScenarios", len(SCENARIOS))
        times = [t for ts in common.opening_times(d["raw"]).values() for t in ts]
        put("GtSlow", sum(t > 1.5 for t in times))
        put("GtOpened", len(times))
        close = [r["seconds"] for r in d["raw"] if r["step"] == "entry" and r["scenario"] in ("duplicate_plate", "duplicate_second_out")
                 and r["seconds"] > 5]
        put("GtCloseN", len(close))
        put("GtCloseMed", f"{common.spread(close)['median']:.1f}")
        put("GtDeadMed", f"{d['scenarios']['exit_camera_silent']['seconds']['median']:.1f}")
        put("GtOffMed", f"{d['scenarios']['recogniser_stopped']['seconds']['median']:.1f}")
        put("GtHoldMed", f"{d['scenarios']['other_plate']['seconds']['median']:.1f}")
        put("GtAtOnceN", d["scenarios"]["duplicate_first_out"]["n"])
        put("GtAtOnceFirstOpen", d["scenarios"]["duplicate_first_out"]["answers"].get("open", 0))
        second = d["scenarios"]["duplicate_second_out"]
        put("GtAtOnceSecondHeld", second["n"] - second["answers"].get("open", 0))
        others = ("other_plate", "covered_plate", "bare_plate", "two_plates", "duplicate_plate")
        prop("GtPlate", common.share(sum(d["scenarios"][k]["n"] - d["scenarios"][k]["answers"].get("open", 0)
                                         for k in others), sum(d["scenarios"][k]["n"] for k in others)))


def websocket() -> None:
    if d := load("e09_websocket"):
        rows("WsRows", [f"{r['clients']} & {count(r['received'])} of {count(r['expected'])} & {r['ms']['median']:.0f} & "
                        f"{r['ms']['p95']:.0f} & {r['ms']['max']:.0f}" for r in d["runs"]])
        for name, r in zip(("One", "Ten", "Fifty"), d["runs"], strict=True):
            put(f"Ws{name}Med", f"{r['ms']['median']:.0f}")
            put(f"Ws{name}Pfn", f"{r['ms']['p95']:.0f}")
            put(f"Ws{name}Max", f"{r['ms']['max']:.0f}")


PARTS = {"backend": "Backend", "mosquitto": "Broker", "redis": "Redis", "db": "Database", "recognizer": "Recogniser"}
RESTARTS = {"backend": ("Backend", "Backend"), "backend killed": ("Backend, killed without warning", "Killed"),
            "mosquitto": ("Broker", "Broker"), "redis": ("Redis", "Redis"), "db": ("Database", "Database")}


def restarts() -> None:
    if first := load("before/e10_first_trial"):
        broker = next(r for r in first["restarts"] if r["part"] == "mosquitto")
        put("RsTrialLost", broker["lost"])
        put("RsTrialSent", broker["sent"])
    before, after = load("before/e10_restarts"), load("e10_restarts")
    if before and after:
        table = []
        for part, (label, name) in RESTARTS.items():
            cells = []
            for when, d in (("Before", before), ("", after)):
                runs = [r for r in d["restarts"] if r["part"] == part]
                assert len(runs) == d["runs"] and all(r["health_after"] == 200 for r in runs), (part, when)
                sent, lost = sum(r["sent"] for r in runs), sum(r["lost"] for r in runs)
                put(f"Rs{name}{when}Sent", count(sent))
                put(f"Rs{name}{when}Lost", count(lost))
                put(f"Rs{name}{when}Gap", f"{max(r['gap_s'] for r in runs):.0f}")
                cells += [f"{count(lost)} of {count(sent)}"]
            table.append(f"{label} & " + " & ".join(cells))
        rows("RestartRows", table)
        put("RsRuns", {5: "five"}[after["runs"]])
        put("RsRate", f"{1 / after['every_s']:.0f}")
        put("RsBeforeLost", count(sum(r["lost"] for r in before["restarts"])))
        put("RsLost", count(sum(r["lost"] for r in after["restarts"])))
        put("RsSent", count(sum(r["sent"] for r in after["restarts"])))
    if d := load("e12_start_and_memory"):
        put("StMed", f"{common.percentile(d['start_s'], 0.5):.0f}")
        put("StMin", f"{min(d['start_s']):.1f}")
        put("StMax", f"{max(d['start_s']):.1f}")
        put("StN", len(d["start_s"]))
        rows("MemoryRows", [f"{PARTS[k]} & {v:.0f}" for k, v in sorted(d["memory_mib"].items(), key=lambda kv: -kv[1])])
        put("MemTotal", f"{d['memory_total_mib'] / 1024:.1f}")
        put("MemRecogniser", f"{d['memory_mib']['recognizer']:.0f}")


def money(vnd: float) -> str:
    return count(vnd)


SECTIONS = {"gate": "Four gate lanes", "box": "Boxes for 60 bays, frame, supplies", "server": "Computers for the gate and the platform",
            "display": "Public board", "network": "Network and power"}


def prices() -> None:
    if d := load("prices"):
        totals, items = d["section_totals_vnd"], {i["key"]: i for i in d["items"]}

        def group(key: str, label: str) -> str:
            return (f"{label} & {sum(i['section'] == key for i in d['items'])} & {money(totals[key])} & "
                    f"{', '.join(d['unpriced'][key]) or '---'}")

        def million(n: float) -> str:
            return f"{n / 1e6:.1f}"

        def bay(n: float) -> str:
            return count(n / 60 / 1000) + "{,}000"

        rows("PriceRows", [group(key, label) for key, label in SECTIONS.items()])
        rows("PriceUpgradeRows", [group("upgrade", "Seven zone cameras, four computers")])
        put("PriceTotal", money(d["total_vnd"]))
        put("PriceMillion", million(d["total_vnd"]))
        put("PriceBaseItems", sum(i["section"] != "upgrade" for i in d["items"]))
        put("PriceItems", len(d["items"]))
        put("PriceBothTotal", money(d["total_vnd"] + totals["upgrade"]))
        put("PriceBothMillion", million(d["total_vnd"] + totals["upgrade"]))
        frame = items["B7"]["total_vnd"]
        put("PriceFrame", million(frame))
        put("PriceOneBox", money(sum(items[k]["unit_vnd"] for k in ("B1", "B2", "B3", "B4"))))
        put("PriceCamModule", money(items["B1"]["unit_vnd"]))
        put("CostBox", million(totals["box"]))
        put("CostBoxBay", bay(totals["box"]))
        put("CostBoxNoFrame", million(totals["box"] - frame))
        put("CostBoxBayNoFrame", bay(totals["box"] - frame))
        put("CostUpgrade", million(totals["upgrade"]))
        put("CostUpgradeBay", bay(totals["upgrade"]))
        put("CostUpgradePct", count(100 * totals["upgrade"] / d["total_vnd"]))
        put("PricePi", million(sum(items[k]["unit_vnd"] for k in ("C3", "C4", "C5", "C6a", "C6b"))))
        rows("PriceItemRows", [rf"{i['key']} & {i['what']} & {i['quantity']} & {money(i['unit_vnd'])} & "
                               rf"{money(i['total_vnd'])} & \href{{{i['url']}}}{{{i['url'].split('/')[2].removeprefix('www.')}}}"
                               + ("" if i["in_stock"] else r"\textsuperscript{*}") for i in d["items"]])


def earlier_prices() -> None:
    """Plain sensors, ten to a node: the design before the boxes, with the prices of 26 December 2026."""
    if d := load("before/prices_sensor_nodes"):
        items = {i["key"]: i for i in d["items"]}
        # Six of the seven 5 V supplies in the network group belonged to the six sensor nodes.
        plain, frame = d["section_totals_vnd"]["ultrasonic"] + 6 * items["N3"]["unit_vnd"], items["U7"]["total_vnd"]
        put("CostPlain", f"{plain / 1e6:.1f}")
        put("CostPlainNoFrame", f"{(plain - frame) / 1e6:.1f}")


def main() -> int:
    for part in (facts, plates, types, colours, pairs, recogniser_time, gate, websocket, restarts, prices, earlier_prices):
        part()
    try:
        import numbers_late  # E1, E8 and E11, whose files have their own shapes

        numbers_late.fill(load, put, rows, prop, count, pct)
    except ImportError:
        pass
    used = set()
    for chapter in [*(common.HERE.parent / "chapters").glob("*.tex"), *(common.HERE.parent / "figures").glob("*.tex")]:
        used |= set(re.findall(r"\\([A-Z][A-Za-z]*)", chapter.read_text(encoding="utf-8")))
    prefixes = ("Pl", "Bs", "Ty", "Co", "Pr", "Ps", "Rc", "Gt", "Ws", "Rs", "St", "Mem", "Un", "Up", "Db", "Ck", "Si", "Cost", "Price")
    known = {"PrimitiveError", "SimVideoURL", "StudentNamesOnly", "StudentList"}
    missing = sorted(u for u in used - macros.keys() - known if u.startswith(prefixes) or u.endswith("Rows"))
    lines = ["% Written by measurements/make_numbers.py from measurements/results. Do not edit."]
    lines += [rf"\newcommand{{\{name}}}{{{value}}}% {sources[name]}" for name, value in macros.items()]
    lines += [rf"\newcommand{{\{name}}}{{\todo{{{name}}}" + (r" \\}" if name.endswith("Rows") else "}") for name in missing]
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(macros)} numbers; missing: {', '.join(missing) or 'none'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
