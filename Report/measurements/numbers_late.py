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
    if d := load("before/e08_unity_nodes"):
        put("UnSonNodesPfn", f"{d['latency_s']['ultrasonic']['p95']:.1f}")
        put("UnSonNodesPct", pct(d["total"]["ultrasonic"]["accuracy"]["value"]))
        put("UnCamNodesPct", pct(d["total"]["camera"]["accuracy"]["value"]))
        put("UnNodesSilences", str(sum(node.startswith("sonar") for r in d["runs"] for node, _, _ in r["silences"])))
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
        # Lean: the neighbour's car hides part of an empty bay. Short: a car covers too little of its own.
        assert all(e["source"] == ("camera" if e["cause"] == "other" else "ultrasonic") for e in stuck
                   if e["cause"] != "silent"), stuck
        assert all(e["said"] == "occupied" for e in stuck if e["cause"] == "obstacle"), stuck
        for cause, said, name in (("other", "occupied", "Lean"), ("other", "free", "Short"),
                                  ("obstacle", "occupied", "Bin")):
            found = [e for e in stuck if (e["cause"], e["said"]) == (cause, said)]
            put(f"Un{name}N", {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six"}.get(len(found), str(len(found))))
            put(f"Un{name}Min", f"{min(e['seconds'] for e in found):.0f}")
            put(f"Un{name}Max", f"{max(e['seconds'] for e in found):.0f}")
        for said, name in (("occupied", "Lean"), ("free", "Short")):
            # The last value can already be the next car's.
            covered = {e["values"][0] for e in stuck if (e["cause"], e["said"]) == ("other", said)}
            assert len(covered) == 1, covered
            put(f"Un{name}Pct", f"{100 * float(covered.pop()):.0f}")
        # The text tells these two apart: a box that had just fallen silent, and an object (C2-3 in 20261230).
        assert d["wrong_because"]["ultrasonic"] == {"silent": 1, "late": 1, "run_ended": 0, "other": 0}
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
            put(f"Un{name}Unknown", count(t["unknown"]))
            put(f"Un{name}StrictPct", pct(t["accuracy"]["good"] / d["changes"]))
            for cause, short in (("silent", "Silent"), ("run_ended", "Ended")):
                put(f"Un{name}{short}", count(d["wrong_because"][source][cause]))
            put(f"Un{name}Rest", count(d["wrong_because"][source]["late"] + d["wrong_because"][source]["other"]))
            put(f"Un{name}CalmMax", f"{d['latency_without_silence_s'][source]['max']:.1f}")
        # What the simulation leaves out: half a second until the truth is looked at, on average, and the
        # analysis of a picture on a Raspberry Pi 5, estimated at 0.35 to 1.2 s (docs/01, section 6).
        put("UnBoxReal", f"{d['latency_s']['ultrasonic']['p95'] + 0.5:.1f}")
        for estimate, short in ((0.35, "Min"), (1.2, "Max")):
            put(f"UnCamReal{short}", f"{d['latency_s']['camera']['p95'] + 0.5 + estimate:.1f}")
        rows("UnityRows", [
            f"{r['seed']} & {r['changes']} & "
            + f"{len(r['silences'])} & {len(r['box_silences'])}"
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
    if d := load("before/e14_upgrade_nodes"):
        put("UpNodesBoxRight", pct(d["all"]["box"]["right"]))
        put("UpNodesBehindRight", pct(d["all"]["behind"]["right"]))
        old = d["all"]["behind"]["gain"]
        put("UpNodesGain", pct(old["mean"]))
        put("UpNodesGainCI", f"{pct(old['low'])} to {pct(old['high'])}")
    if d := load("before/e14_upgrade_nodes_by_share"):
        put("UpNodesSilent", pct(d["box_silent_share"]))
    if d := load("e14_upgrade"):
        assert d["sonar"] == ["boxes"], d["sonar"]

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
        put("UpSilent", pct(d["box_silent_share"]))
        put("UpSilences", count(d["box_silences"]))
        put("UpLateGain", pct(d["gain_if_given_up_like_a_node"]["mean"]))
        rows("SilentRows", [
            f"{100 * line['silent']:.1f}\\,\\%{' (these runs)' if line['measured'] else ''} & {pct(line['box'])} & "
            f"{pct(line['behind'])} & $+{pct(line['gain']['behind'])}$" for line in d["by_silent_share"]])
        for line, name in zip(d["by_silent_share"], ("Tiny", "Low", None, "High"), strict=True):
            assert line["measured"] == (name is None)
            if name:
                put(f"UpGain{name}", pct(line["gain"]["behind"]))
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
            behind = sorted({signed(line["gain"][n]["behind"]) for n in nets})
            needs = line["camera_first_beats_behind_from"]
            table.append(f"{100 * line['also_wrong']:.0f}\\,\\% & {pct(line['box'])} & {' to '.join(behind)} & "
                         + " & ".join(signed(line["gain"][n]["first"]) for n in nets) + f" & {pct(needs)}")
        rows("UpgradeRows", table)
        put("UpOneInTwentyBox", pct(d["with_real_box"][2]["box"]))
        put("UpOneInTwentyOwn", pct(d["with_real_box"][2]["gain"]["mobilenetv3_same_lot"]["first"]))
