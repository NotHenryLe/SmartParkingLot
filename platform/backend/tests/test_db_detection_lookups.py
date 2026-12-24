"""Finding a session's detections must not read the other sessions' - 2026-12-24.

detections is split into weeks. While the newest week was almost empty, every Thursday, the
planner took a walk back through all the weeks for the cheapest way to a session's newest
detection. A session without one made it read the whole table: the session lists took 3 s, and
a page far down the list never came. So these tests have a full old week and an almost empty new
one, take the queries that the backend sends, and count the rows of the old week they read.
"""

import json
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from sp_schemas import Direction
from sqlalchemy import event, text

from app.db import WorkerSessionLocal, engine, worker_engine

from .db_helpers import CAR, add_lanes, api, auth_headers, capture, open_session, tap

pytestmark = pytest.mark.db

OLD_WEEK_ROWS = 20_000


async def run_sql(*statements: str) -> None:
    async with WorkerSessionLocal() as db:
        for statement in statements:
            await db.execute(text(statement))
        await db.commit()


async def two_weeks(new_rows: int) -> None:
    """A full week that has ended, with an entry and an exit of each session, and `new_rows`
    detections in the week that has just begun. The sessions 90001 to 90060 have none."""
    await run_sql(
        "INSERT INTO detections (ts, event_id, gate_id, session_id, direction, sim) "
        "SELECT date_trunc('hour', now()) - interval '15 days' + n * interval '1 second', "
        "gen_random_uuid(), 'gate-moto-in', 500000 + n / 2, "
        "CASE n % 2 WHEN 0 THEN 'entry' ELSE 'exit' END, true "
        f"FROM generate_series(0, {OLD_WEEK_ROWS - 1}) n",
        "INSERT INTO detections (ts, event_id, gate_id, direction, sim) "
        "SELECT now() - n * interval '1 millisecond', gen_random_uuid(), 'gate-moto-in', "
        f"'entry', true FROM generate_series(1, {new_rows}) n",
        "INSERT INTO vehicles (id, plate_norm, first_seen, last_seen) "
        "VALUES (1, '59K12345', now(), now())",
        # Every third one is held at the exit: its place in the lists is its photo's time.
        "INSERT INTO sessions (id, status, vehicle_id, exit_hold_reason, needs_review, "
        "mismatch_flag, tag_mismatch, sim, created_at) "
        "SELECT 90000 + n, 'open', 1, CASE n % 3 WHEN 0 THEN 'plate_mismatch' END, true, false, "
        "false, true, now() FROM generate_series(1, 60) n",
        "INSERT INTO duplicate_plate_cases (earlier_session_id, later_session_id, plate, "
        "earlier_checked, later_checked, opened_at) "
        "VALUES (90060, 90059, '59K12345', false, false, now())",
        "ANALYZE detections",
    )


@contextmanager
def lookups() -> Iterator[list[tuple]]:
    """The backend's SELECTs on detections, with their parameters."""
    seen: list[tuple] = []

    def note(connection, cursor, statement, parameters, context, executemany) -> None:
        if statement.startswith("SELECT") and "FROM detections" in statement:
            seen.append((statement, parameters))

    for each in (engine, worker_engine):
        event.listen(each.sync_engine, "before_cursor_execute", note)
    try:
        yield seen
    finally:
        for each in (engine, worker_engine):
            event.remove(each.sync_engine, "before_cursor_execute", note)


def _scans(node: dict) -> Iterator[dict]:
    if "Relation Name" in node:
        yield node
    for child in node.get("Plans", []):
        yield from _scans(child)


async def old_rows_read(statement: str, parameters: tuple) -> int:
    """How many rows of the week that has ended this query looks at."""
    async with WorkerSessionLocal() as db:
        old = set(
            (
                await db.execute(
                    text(
                        "SELECT chunk_name FROM timescaledb_information.chunks "
                        "WHERE hypertable_name = 'detections' AND range_end < now()"
                    )
                )
            ).scalars()
        )
        connection = await db.connection()
        answer = await connection.exec_driver_sql(
            f"EXPLAIN (ANALYZE, FORMAT JSON) {statement}", parameters
        )
        plan = answer.scalar_one()
    [root] = json.loads(plan) if isinstance(plan, str) else plan
    assert old, "the full week has not ended"
    return sum(
        (scan["Actual Rows"] + scan.get("Rows Removed by Filter", 0)) * scan["Actual Loops"]
        for scan in _scans(root["Plan"])
        if scan["Relation Name"] in old
    )


@pytest.mark.parametrize("new_rows", [1, 3, 40, 400])
async def test_the_session_lists_read_only_their_own_detections(fresh_db, new_rows):
    await two_weeks(new_rows)
    headers = await auth_headers()
    for path, count in {
        "/api/v1/sessions": 50,
        "/api/v1/sessions/review": 50,
        "/api/v1/sessions/held": 20,
        "/api/v1/vehicles/1/sessions": 50,
    }.items():
        with lookups() as seen:
            async with api() as client:
                response = await client.get(path, headers=headers)
        assert response.status_code == 200, response.text
        body = response.json()
        assert len(body if isinstance(body, list) else body["items"]) == count
        # The list itself, and the plates that are on two sessions.
        assert len(seen) == 2
        assert [await old_rows_read(*query) for query in seen] == [0, 0], path


async def test_an_exit_tap_reads_only_its_own_detections(fresh_db, events, commands):
    """It looks for the photo of the entry, which a vehicle let in without one does not have."""
    await add_lanes()
    await two_weeks(3)
    await tap("gate-car-in", Direction.ENTRY, "GUEST-1")
    ps = await open_session("GUEST-1")
    assert ps is not None and ps.vehicle_class is CAR
    await capture("gate-car-out", Direction.EXIT, "59K12345")
    with lookups() as seen:
        await tap("gate-car-out", Direction.EXIT, "GUEST-1")
    assert any("session_id = " in statement for statement, _ in seen)
    assert [await old_rows_read(*query) for query in seen] == [0] * len(seen)
