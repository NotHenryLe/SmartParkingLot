"""The macros of E1, E8, E11 and E14; called by make_numbers.py."""

CHECKS = [
    ("lint", "Style and common mistakes in the Python code"),
    ("schemas-tests", "Message definitions and the grammar of plates"),
    ("backend-tests", "Rules of the backend, without a database"),
    ("db", "Backend with a real PostgreSQL database"),
    ("recognizer-tests", "Recogniser service"),
    ("contract", "Generated files equal their source (messages, access rights, lot plan)"),
    ("frontend", "Dashboard: types, style, logic"),
    ("build", "Dashboard can be built for operation"),
    ("unity", "Simulator: vehicles, sensors, filters"),
    ("ml", "Training and evaluation code"),
]
SOURCES = {"camera": "Cam", "ultrasonic": "Son"}
TABLES = {"slot_events": ("Bay events", "1 year"), "detections": ("Vehicles read at the gates", "1 year"),
          "sessions": ("Sessions", "no limit"), "sensor_readings": ("Raw distances", "30 days"),
          "node_health": ("Heartbeats", "30 days")}


def fill(load, put, rows, prop, count, pct) -> None:
    if d := load("e01_checks"):
        gates = d["gates"]
        tests = sum(g.get("passed", 0) for g in gates.values())
        put("CkTests", count(tests))
        put("CkFailed", str(sum(g["result"] != "pass" for g in gates.values()) or "none"))
        put("CkDb", count(gates["db"]["passed"]))
        put("CkUnity", count(gates["unity"]["passed"]))
        put("CkMinutes", str(round(sum(g["seconds"] for g in gates.values()) / 60)))
        rows("CheckRows", [rf"\texttt{{{g}}} & {what} & {count(gates[g]['passed']) if 'passed' in gates[g] else '--'} & "
                           rf"{'passed' if gates[g]['result'] == 'pass' else 'failed'}" for g, what in CHECKS])
    if d := load("before/e08_unity"):
        for source, name in SOURCES.items():
            put(f"Un{name}BeforePfn", f"{d['latency_s'][source]['p95']:.1f}")
            put(f"Un{name}BeforeMed", f"{d['latency_s'][source]['median']:.1f}")
            put(f"Un{name}BeforePct", pct(d["total"][source]["accuracy"]["value"]))
        put("UnBeforeChanges", count(d["changes"]))
    if d := load("e08_unity"):
        runs = d["runs"]
        put("UnRuns", {4: "four", 5: "five", 6: "six"}[len(runs)])
        put("UnChanges", count(d["changes"]))
        checks = [c for r in runs for c in r["checks"].values()]
        put("UnChecks", str(len(checks)))
        put("UnChecksPassed", str(sum(c["passed"] for c in checks)))
        put("UnVisits", count(sum(int(r["counts"]["sessions_by_status"]["closed"]) for r in runs)))
        put("UnRows", count(d["total_with_first_states"]["camera"]["n"]))
        stuck = d["wrong_for_longer_than_15_s"]
        for cause, source, name in (("other", "camera", "Lean"), ("obstacle", "ultrasonic", "Bin")):
            found = [e for e in stuck if e["cause"] == cause]
            assert found and all(e["source"] == source and e["said"] == "occupied" for e in found), found
            put(f"Un{name}N", {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six"}.get(len(found), str(len(found))))
            put(f"Un{name}Min", f"{min(e['seconds'] for e in found):.0f}")
            put(f"Un{name}Max", f"{max(e['seconds'] for e in found):.0f}")
        lean = {v for e in stuck if e["cause"] == "other" for v in e["values"]}
        assert len(lean) == 1, lean
        put("UnLeanPct", f"{100 * float(lean.pop()):.0f}")
        for source, name in SOURCES.items():
            t, s = d["total"][source], d["latency_s"][source]
            prop(f"Un{name}", t["accuracy"])
            put(f"Un{name}Precision", pct(t["precision"]))
            put(f"Un{name}Recall", pct(t["recall"]))
            for key, short in (("tp", "Tp"), ("fp", "Fp"), ("tn", "Tn"), ("fn", "Fn")):
                put(f"Un{name}{short}", count(t[key]))
            for key, short in (("median", "Med"), ("p95", "Pfn"), ("max", "Max")):
                put(f"Un{name}{short}", f"{s[key]:.1f}")
            put(f"Un{name}CalmPfn", f"{d['latency_without_silence_s'][source]['p95']:.1f}")
            put(f"Un{name}Never", count(d["changes_never_reported"][source]))
            put(f"Un{name}AllPct", pct(d["total_with_first_states"][source]["accuracy"]["value"]))
            put(f"Un{name}Wrong", count(t["fp"] + t["fn"]))
            for cause, short in (("silent", "Silent"), ("run_ended", "Ended")):
                put(f"Un{name}{short}", count(d["wrong_because"][source][cause]))
            put(f"Un{name}Rest", count(d["wrong_because"][source]["late"] + d["wrong_because"][source]["other"]))
            put(f"Un{name}CalmMax", f"{d['latency_without_silence_s'][source]['max']:.1f}")
        # What the simulation leaves out: half a second until the truth is looked at, on average, and the
        # analysis of a picture on a Raspberry Pi 5, estimated at 0.35 to 1.2 s (docs/01, section 6).
        # A box measures every 2 s, the simulated node every 1.8 s; the second reading confirms, and the
        # simulator notices a change half a second late.
        put("UnBoxReal", f"{d['latency_s']['ultrasonic']['p95'] + 1.95 * 0.2 + 0.5:.1f}")
        for estimate, short in ((0.35, "Min"), (1.2, "Max")):
            put(f"UnCamReal{short}", f"{d['latency_s']['camera']['p95'] + 0.5 + estimate:.1f}")
        rows("UnityRows", [
            f"{r['seed']} & {r['changes']} & "
            + " & ".join(str(sum(node.startswith(kind) for node, _, _ in r["silences"])) for kind in ("zone", "sonar"))
            + "".join(f" & {pct(r[s]['accuracy']['value'])}" for s in SOURCES)
            + f" & {sum(c['passed'] for c in r['checks'].values())} of {len(r['checks'])}" for r in runs])
    if d := load("e13_silent"):
        put("SiN", str(d["seconds"]["n"]))
        put("SiNodes", {10: "ten"}[d["nodes"]])
        for key, short in (("min", "Min"), ("median", "Med"), ("max", "Max")):
            put(f"Si{short}", f"{d['seconds'][key]:.0f}")
        assert d["never"] == 0
    if d := load("e11_storage"):
        put("DbYear", f"{d['bytes_after_a_year'] / 1e9:.1f}")
        put("DbNow", f"{d['database_bytes'] / 1e9:.2f}")
        put("DbDays", str(round(d["days_since_first_session"])))
        after = {t: d["slot_events_after_a_year"] if t == "slot_events" else d["tables"][t]["bytes_after_a_year"]
                 for t in TABLES}
        rows("StorageRows", [
            f"{what} & {kept} & {count(round(d['tables'][t]['rows_per_hour'] * 24))} & "
            f"{round(d['tables'][t]['bytes_per_row'])} & {d['tables'][t]['bytes_after_a_year'] / 1e9:.2f} & "
            f"{after[t] / 1e9:.2f}" for t, (what, kept) in TABLES.items()])
        stored, changes = d["slot_events_stored"], d["slot_events_that_change"]
        put("DbStored", count(stored))
        put("DbRepeatPct", f"{100 * (stored - changes) / stored:.0f}")
        uncompressed = d["bytes_after_a_year_uncompressed"]
        repeats = d["tables"]["slot_events"]["bytes_after_a_year"] * (stored - changes) / stored
        put("DbOnlyChanges", f"{(uncompressed - repeats) / 1e9:.1f}")
        put("DbBeforeYear", f"{uncompressed / 1e9:.1f}")
        small = d["compression"]
        put("DbZipRows", count(small["rows"]))
        put("DbZipBefore", f"{small['bytes_per_row_before']:.0f}")
        put("DbZipAfter", f"{small['bytes_per_row']:.0f}")
        put("DbZipRatio", f"{small['ratio']:.0f}")
        put("DbZipDays", str(small["uncompressed_days"]))
        events = d["tables"]["slot_events"]
        more = small["bytes_per_row_before"] - events["bytes_per_row"]
        put("DbZipMore", f"{more * events['rows_per_hour'] * 24 * small['uncompressed_days'] / 1e9:.1f}")
        put("DbEventsZipYear", f"{after['slot_events'] / 1e9:.1f}")
        put("DbSessionsHour", str(round(d["tables"]["sessions"]["rows_per_hour"])))
        put("DbHours", str(d["tables"]["slot_events"]["hours_with_data"]))
        put("DbEventsDay", count(round(d["tables"]["slot_events"]["rows_per_hour"] * 24)))
        put("DbEventsYear", f"{d['tables']['slot_events']['bytes_after_a_year'] / 1e9:.1f}")
    if d := load("e14_upgrade"):
        def signed(value: float) -> str:
            return f"${100 * value:+.1f}$"

        def gain(name: str, s: dict) -> None:
            put(f"Up{name}Gain", pct(s["mean"]))
            put(f"Up{name}GainCI", f"{pct(s['low'])} to {pct(s['high'])}")

        whole, running = d["all"], d["running"]
        put("UpBayHours", count(whole["box"]["bay_hours"]))
        for system, name in (("box", "Box"), ("behind", "Behind"), ("first", "First")):
            put(f"Up{name}Right", pct(whole[system]["right"]))
            put(f"Up{name}Bad", pct(1 - whole[system]["right"]))
            put(f"Up{name}Unknown", pct(whole[system]["unknown"]))
            put(f"Up{name}Wrong", pct(whole[system]["wrong"]))
            put(f"Up{name}RunRight", pct(running[system]["right"]))
            if system != "box":
                gain(name, whole[system]["gain"])
        gain("FirstRun", running["first"]["gain"])
        put("UpSilent", pct(d["silent_share"]))
        put("UpObject", pct(d["object_share"]))
        put("UpChange", pct(d["wrong_because"]["box"]["change"]))
        put("UpNeeds", pct(d["camera_first_needs"]["all"]))
        nets = ("yolo11n_not_trained", "mobilenetv3_same_lot", "yolov9e_not_trained")
        for net, name in zip(nets, ("Small", "Own", "Heavy"), strict=True):
            entry = d["with_real_network"][net]
            put(f"Up{name}Acc", pct(entry["a"]))
            put(f"Up{name}First", signed(entry["gain"]["first"]["all"]))
            put(f"Up{name}Change", pct(abs(entry["gain"]["first"]["all"])))
            put(f"Up{name}FirstRight", pct(whole["box"]["right"] + entry["gain"]["first"]["all"]))
        table = []
        for line in d["with_real_box"]:
            behind = {signed(line["gain"][n]["behind"]) for n in nets}
            assert len(behind) == 1, behind
            needs = line["camera_first_beats_behind_from"]
            table.append(f"{100 * line['also_wrong']:.0f}\\,\\% & {pct(line['box'])} & {behind.pop()} & "
                         + " & ".join(signed(line["gain"][n]["first"]) for n in nets) + f" & {pct(needs)}")
        rows("UpgradeRows", table)
        put("UpOneInTwentyBox", pct(d["with_real_box"][2]["box"]))
        put("UpOneInTwentyOwn", pct(d["with_real_box"][2]["gain"]["mobilenetv3_same_lot"]["first"]))
