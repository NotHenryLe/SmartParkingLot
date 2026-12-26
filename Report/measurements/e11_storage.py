#!/usr/bin/env python3
"""E11 - how fast the database grows, read from the running installation without changing anything.

    python Report/measurements/e11_storage.py        # after stack.py up

Every query on the installation runs in a read-only transaction. It is fed by the traffic generator and is
switched off at night, so the growth is counted per hour in which data arrived and scaled to a lot that
runs all year. The size of a row is the size of its table with its indexes, divided by the rows in it.

The platform compresses the bay events that are older than a week (migration 0010). What that saves is
measured on the installation's own rows: they are copied into the throwaway stack, whose own compression
job then runs over them.
"""

import json
import subprocess

import common
import stack

CONTAINER = "smartparkinglot-db-1"
#: table -> its time column and how many days the platform keeps it (doc 06, section 4.2)
TABLES = {"slot_events": ("ts", 365), "detections": ("ts", 365), "sensor_readings": ("ts", 30), "node_health": ("ts", 30)}
DAYS = 14
#: A chunk holds seven days and is compressed once its last row is seven days old, so at most this many days
#: of bay events are not compressed.
UNCOMPRESSED_DAYS = 14


def sql(query: str) -> list[list[str]]:
    out = subprocess.run(
        ["docker", "exec", "-e", "PGOPTIONS=-c default_transaction_read_only=on", CONTAINER, "sh", "-c",
         'exec psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -F "|" -c "$0"', query],
        text=True, capture_output=True, encoding="utf-8", check=False)
    if out.returncode:
        raise RuntimeError(out.stderr)
    return [line.split("|") for line in out.stdout.splitlines()]


def compressed() -> dict:
    """The size of a bay event before and after the platform's compression job, on the installation's own rows
    of the last month."""
    reader = subprocess.Popen(
        ["docker", "exec", "-e", "PGOPTIONS=-c default_transaction_read_only=on", CONTAINER, "sh", "-c",
         'exec psql -q -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "$0"',
         "copy (select * from slot_events where ts >= now() - interval '30 days') to stdout"], stdout=subprocess.PIPE)
    stack.psql("truncate slot_events")
    subprocess.run(["docker", "exec", "-i", f"{stack.PROJECT}-db-1", "psql", "-q", "-U", "spl_rep", "-d", "spl_rep",
                    "-c", "copy slot_events from stdin"], stdin=reader.stdout, check=True)
    if reader.wait():
        raise RuntimeError("the copy out of the installation failed")
    job = stack.psql("select job_id from timescaledb_information.jobs where proc_name = 'policy_compression' "
                     "and hypertable_name = 'slot_events'")[0][0]
    stack.psql(f"call run_job({job})")
    before, after = (int(v) for v in stack.psql(
        "select sum(before_compression_total_bytes), sum(after_compression_total_bytes) "
        "from chunk_compression_stats('slot_events') where compression_status = 'Compressed'")[0])
    rows = sum(int(stack.psql(f"select count(*) from slot_events where ts >= '{a}' and ts < '{b}'")[0][0])
               for a, b in stack.psql("select range_start, range_end from timescaledb_information.chunks "
                                      "where hypertable_name = 'slot_events' and is_compressed"))
    return {"rows": rows, "bytes_before": before, "bytes_after": after, "bytes_per_row_before": before / rows,
            "bytes_per_row": after / rows, "ratio": before / after}


def main() -> int:
    small = compressed()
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
    a_day = tables["slot_events"]["rows_per_hour"] * 24
    events = a_day * (UNCOMPRESSED_DAYS * a_row + (365 - UNCOMPRESSED_DAYS) * small["bytes_per_row"])
    common.save("e11_storage", {
        **common.stamp("Report/measurements/e11_storage.py"),
        "evidence": "the running installation with simulated traffic, read only", "days": DAYS, "tables": tables,
        "database_bytes": int(sql("select pg_database_size(current_database())")[0][0]), "days_since_first_session": float(first),
        "bytes_after_a_year_uncompressed": year, "compression": {**small, "uncompressed_days": UNCOMPRESSED_DAYS},
        "slot_events_after_a_year": events,
        "bytes_after_a_year": year - tables["slot_events"]["bytes_after_a_year"] + events, "slot_events_stored": stored, "slot_events_that_change": changes,
        "repeating_pairs": pairs, "bytes_after_a_year_without_any_vehicle": pairs * 60 * 24 * 365 * a_row, "slot_events_per_day": [[d, int(n), int(h)] for d, n, h in per_day],
    })
    print(json.dumps({k: {a: round(b) if b else b for a, b in v.items()} for k, v in tables.items()}, indent=1))
    print(f"a year: {year / 1e9:.2f} GB; with the bay events compressed "
          f"{(year - tables['slot_events']['bytes_after_a_year'] + events) / 1e9:.2f} GB; {small}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
