#!/usr/bin/env python3
"""E11 - how fast the database grows, read from the running installation without changing anything.

    python Report/measurements/e11_storage.py

Every query runs in a read-only transaction. The installation is fed by the traffic generator and is
switched off at night, so the growth is counted per hour in which data arrived and scaled to a lot that
runs all year. The size of a row is the size of its table with its indexes, divided by the rows in it.
"""

import json
import subprocess

import common

CONTAINER = "smartparkinglot-db-1"
#: table -> its time column and how many days the platform keeps it (doc 06, section 4.2)
TABLES = {"slot_events": ("ts", 365), "detections": ("ts", 365), "sensor_readings": ("ts", 30), "node_health": ("ts", 30)}
DAYS = 14


def sql(query: str) -> list[list[str]]:
    out = subprocess.run(
        ["docker", "exec", "-e", "PGOPTIONS=-c default_transaction_read_only=on", CONTAINER, "sh", "-c",
         'exec psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -F "|" -c "$0"', query],
        text=True, capture_output=True, encoding="utf-8", check=False)
    if out.returncode:
        raise RuntimeError(out.stderr)
    return [line.split("|") for line in out.stdout.splitlines()]


def main() -> int:
    tables, year = {}, 0.0
    recent = f"date_trunc('day', now()) - interval '{DAYS} days'"
    for table, (ts, keep) in TABLES.items():
        rows, size = (int(v) for v in sql(
            f"select (select count(*) from {table}), hypertable_size('{table}')")[0])
        busy, hours = (int(v) for v in sql(
            f"select count(*), count(distinct date_trunc('hour', {ts})) from {table} "
            f"where {ts} >= {recent} and {ts} < date_trunc('day', now())")[0])
        an_hour, a_row = busy / hours, size / rows
        kept = an_hour * 24 * keep * a_row
        year += kept
        tables[table] = {"rows": rows, "bytes": size, "bytes_per_row": a_row, "rows_per_hour": an_hour,
                         "hours_with_data": hours, "keep_days": keep, "bytes_after_a_year": kept}
    count, size, first = sql("select count(*), pg_total_relation_size('sessions'), "
                             "extract(epoch from now() - min(created_at)) / 86400 from sessions")[0]
    busy, hours = (int(v) for v in sql(
        f"select count(*), count(distinct date_trunc('hour', created_at)) from sessions "
        f"where created_at >= {recent} and created_at < date_trunc('day', now())")[0])
    a_row = int(size) / int(count)
    kept = busy / hours * 24 * 365 * a_row
    tables["sessions"] = {"rows": int(count), "bytes": int(size), "bytes_per_row": a_row, "rows_per_hour": busy / hours,
                          "hours_with_data": hours, "keep_days": None, "bytes_after_a_year": kept}
    year += kept
    per_day = sql(f"select ts::date, count(*), count(distinct date_trunc('hour', ts)) from slot_events "
                  f"where ts >= {recent} group by 1 order by 1")
    # Bays x sources that repeat their state every minute, and how many stored rows only repeat the row before.
    pairs = int(sql("select count(*) * 2 from slots where is_active")[0][0])
    stored, changes = (int(v) for v in sql(
        f"with e as (select state, ts, lag(state) over (partition by slot_id, source order by ts) as before from slot_events "
        f"where ts >= {recent} and ts < date_trunc('day', now())) "
        f"select count(*), count(*) filter (where state is distinct from before) from e")[0])
    a_row = tables["slot_events"]["bytes_per_row"]
    common.save("e11_storage", {
        **common.stamp("Report/measurements/e11_storage.py"),
        "evidence": "the running installation with simulated traffic, read only", "days": DAYS, "tables": tables,
        "database_bytes": int(sql("select pg_database_size(current_database())")[0][0]), "days_since_first_session": float(first),
        "bytes_after_a_year": year, "slot_events_stored": stored, "slot_events_that_change": changes,
        "repeating_pairs": pairs, "bytes_after_a_year_without_any_vehicle": pairs * 60 * 24 * 365 * a_row, "slot_events_per_day": [[d, int(n), int(h)] for d, n, h in per_day],
    })
    print(json.dumps({k: {a: round(b) if b else b for a, b in v.items()} for k, v in tables.items()}, indent=1))
    print(f"a year: {year / 1e9:.2f} GB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
