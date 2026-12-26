"""The macros of E1, E8 and E11; called by make_numbers.py."""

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
    if d := load("e08_unity"):
        runs = d["runs"]
        put("UnRuns", {1: "one", 2: "two", 3: "three", 4: "four"}[len(runs)])
        put("UnChanges", count(d["changes"]))
        checks = [c for r in runs for c in r["checks"].values()]
        put("UnChecks", str(len(checks)))
        put("UnChecksPassed", str(sum(c["passed"] for c in checks)))
        put("UnDisagreements", count(sum(r["disagreements"] for r in runs)))
        for source, name in SOURCES.items():
            t, s = d["total"][source], d["latency_s"][source]
            prop(f"Un{name}", t["accuracy"])
            put(f"Un{name}Precision", pct(t["precision"]))
            put(f"Un{name}Recall", pct(t["recall"]))
            for key, short in (("tp", "Tp"), ("fp", "Fp"), ("tn", "Tn"), ("fn", "Fn")):
                put(f"Un{name}{short}", count(t[key]))
            for key, short in (("median", "Med"), ("p95", "Pfn"), ("max", "Max")):
                put(f"Un{name}{short}", f"{s[key]:.1f}")
            put(f"Un{name}Never", count(d["changes_never_reported"][source]))
        rows("UnityRows", [
            f"{r['seed']} & {r['changes']} & " + " & ".join(
                f"{pct(r[s]['accuracy']['value'])}" for s in SOURCES) + f" & {r['disagreements']} & "
            f"{sum(c['passed'] for c in r['checks'].values())} of {len(r['checks'])}" for r in runs])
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
        rows("StorageRows", [
            f"{what} & {kept} & {count(round(d['tables'][t]['rows_per_hour'] * 24))} & "
            f"{round(d['tables'][t]['bytes_per_row'])} & {d['tables'][t]['bytes_after_a_year'] / 1e9:.2f}"
            for t, (what, kept) in TABLES.items()])
        stored, changes = d["slot_events_stored"], d["slot_events_that_change"]
        put("DbStored", count(stored))
        put("DbRepeatPct", f"{100 * (stored - changes) / stored:.0f}")
        put("DbEmpty", f"{d['bytes_after_a_year_without_any_vehicle'] / 1e9:.1f}")
        repeats = d["tables"]["slot_events"]["bytes_after_a_year"] * (stored - changes) / stored
        put("DbOnlyChanges", f"{(d['bytes_after_a_year'] - repeats) / 1e9:.1f}")
        put("DbSessionsHour", str(round(d["tables"]["sessions"]["rows_per_hour"])))
        put("DbHours", str(d["tables"]["slot_events"]["hours_with_data"]))
        put("DbEventsDay", count(round(d["tables"]["slot_events"]["rows_per_hour"] * 24)))
        put("DbEventsYear", f"{d['tables']['slot_events']['bytes_after_a_year'] / 1e9:.1f}")
