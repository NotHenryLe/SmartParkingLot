"""The CSV exports against PostgreSQL: what is in the files, and that reading one stops nothing
else. Until 2026-12-24 an export read its whole table and wrote the file in one go: for 21 s no
card tap at any gate was answered, and the backend took 2 GB.
"""

import asyncio
import tracemalloc
from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit

import pytest
from sqlalchemy import event, text

from app.api.v1 import export
from app.db import WorkerSessionLocal, engine
from app.main import app

from .db_helpers import add_slot, add_zone, api, auth_headers

pytestmark = pytest.mark.db

WINDOW = "from=2026-12-01T00:00:00Z&to=2026-12-02T00:00:00Z"
#: The rows of one table, from the start of WINDOW on; `:same` of them share each time.
FILL = {
    "slot_events": (
        "INSERT INTO slot_events (ts, slot_id, source, event_id, state, node_id, sim) "
        "SELECT '2026-12-01Z'::timestamptz + (n / :same) * interval '1 second', n, 'camera', "
        "gen_random_uuid(), 'free', 'zone-m-1', true FROM generate_series(0, :rows - 1) n"
    ),
    "sensor_readings": (
        "INSERT INTO sensor_readings (ts, node_id, sensor_index, distance_mm, raw_state, sim) "
        "SELECT '2026-12-01Z'::timestamptz + (n / :same) * interval '1 second', 'sonar-m1', n, "
        "1200, 'free', true FROM generate_series(0, :rows - 1) n"
    ),
    "sessions": (
        "INSERT INTO sessions (status, sim, needs_review, mismatch_flag, tag_mismatch, "
        "created_at, entry_gate) "
        "SELECT 'closed', true, false, false, false, "
        "'2026-12-01Z'::timestamptz + (n / :same) * interval '1 second', 'gate-moto-in' "
        "FROM generate_series(0, :rows - 1) n"
    ),
}
EXPORTS = pytest.mark.parametrize("table", list(FILL))


async def fill(table: str, rows: int, same: int = 1) -> None:
    async with WorkerSessionLocal() as db:
        await db.execute(text(FILL[table]), {"rows": rows, "same": same})
        await db.commit()


async def run_sql(*statements: str) -> None:
    async with WorkerSessionLocal() as db:
        for statement in statements:
            await db.execute(text(statement))
        await db.commit()


async def csv_of(table: str, query: str = WINDOW) -> str:
    headers = await auth_headers()
    async with api() as client:
        response = await client.get(f"/api/v1/export/{table}.csv?{query}", headers=headers)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "text/csv; charset=utf-8"
    return response.content.decode()


async def download(path: str, got: Callable[[bytes], Awaitable[None]]) -> None:
    """GET `path` as a client that takes the file piece by piece: the next piece is made once
    `got` has returned. httpx's ASGI transport hands over whole files only."""
    url = urlsplit(path)
    token = (await auth_headers())["Authorization"].encode()
    scope = {
        "type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"}, "http_version": "1.1",
        "method": "GET", "scheme": "http", "path": url.path, "raw_path": url.path.encode(),
        "query_string": url.query.encode(), "root_path": "", "client": ("test", 1),
        "server": ("test", 80), "headers": [(b"authorization", token)],
    }
    request = iter([{"type": "http.request", "body": b"", "more_body": False}])

    async def receive() -> dict:
        for message in request:
            return message
        await asyncio.Event().wait()  # the client never hangs up

    async def send(message: dict) -> None:
        if message["type"] == "http.response.start":
            assert message["status"] == 200
        elif message["body"]:
            await got(message["body"])

    await app(scope, receive, send)


# --- what is in the files -------------------------------------------------------------------------


async def test_the_slot_events_file(fresh_db):
    zone = await add_zone("Z1")
    assert await add_slot(zone, "M-01") == 1
    await run_sql(
        "INSERT INTO slot_events (ts, slot_id, source, event_id, state, fill_ratio, distance_mm, "
        "confidence, node_id, sim, note) VALUES "
        "('2026-12-01T10:00:00.5Z', 9, 'ground_truth', '00000000-0000-0000-0000-000000000003', "
        " 'free', NULL, NULL, NULL, NULL, false, 'xe đậu lệch, \"hơi\" chéo'), "
        "('2026-12-01T00:00:00Z', 1, 'camera', '00000000-0000-0000-0000-000000000001', "
        " 'occupied', 1.0, NULL, 0.00001, 'zone-m-1', true, NULL), "
        "('2026-12-02T00:00:00Z', 1, 'ultrasonic', '00000000-0000-0000-0000-000000000002', "
        " 'unknown', NULL, 412, 0.75, 'sonar-m1', true, NULL), "
        "('2026-12-02T00:00:00.000001Z', 1, 'camera', '00000000-0000-0000-0000-000000000004', "
        " 'free', NULL, NULL, NULL, NULL, true, NULL)"
    )
    assert await csv_of("slot_events") == (
        "\ufeffts,slot_id,slot_code,source,state,fill_ratio,distance_mm,confidence,node_id,sim,"
        "event_id,note\n"
        "2026-12-01T00:00:00+00:00,1,M-01,camera,occupied,1.0,,1e-05,zone-m-1,True,"
        "00000000-0000-0000-0000-000000000001,\n"
        "2026-12-01T10:00:00.500000+00:00,9,,ground_truth,free,,,,,False,"
        '00000000-0000-0000-0000-000000000003,"xe đậu lệch, ""hơi"" chéo"\n'
        "2026-12-02T00:00:00+00:00,1,M-01,ultrasonic,unknown,,412,0.75,sonar-m1,True,"
        "00000000-0000-0000-0000-000000000002,\n"
    )


async def test_the_slot_events_of_one_source(fresh_db):
    await fill("slot_events", 3)
    await run_sql("UPDATE slot_events SET source = 'ultrasonic' WHERE slot_id = 1")
    lines = (await csv_of("slot_events", f"{WINDOW}&source=camera")).splitlines()
    assert [line.split(",")[1:4] for line in lines[1:]] == [
        ["0", "", "camera"], ["2", "", "camera"],
    ]


async def test_the_sensor_readings_file(fresh_db):
    zone = await add_zone("Z1")
    assert await add_slot(zone, "M-01") == 1
    await run_sql(
        "INSERT INTO sensor_readings (ts, node_id, sensor_index, slot_id, distance_mm, raw_state, "
        "sim) VALUES ('2026-12-01T10:00:00Z', 'sonar-m1', 1, NULL, 2100, 'free', false), "
        "('2026-12-01T09:00:00Z', 'sonar-m1', 0, 1, 412, 'occupied', true)"
    )
    assert await csv_of("sensor_readings") == (
        "\ufeffts,node_id,sensor_index,slot_id,slot_code,distance_mm,raw_state,sim\n"
        "2026-12-01T09:00:00+00:00,sonar-m1,0,1,M-01,412,occupied,True\n"
        "2026-12-01T10:00:00+00:00,sonar-m1,1,,,2100,free,False\n"
    )


async def test_the_sessions_file(fresh_db):
    zone = await add_zone("Z1")
    assert await add_slot(zone, "M-01") == 1
    await run_sql(
        "INSERT INTO cards (uid, status, kind, issued_at) "
        "VALUES ('GUEST-1', 'available', 'guest', now())",
        "INSERT INTO sessions (status, card_uid, slot_id, link_confidence, plate_in, "
        "plate_in_conf, plate_out, plate_in_original, vehicle_class, vehicle_type, color_name, "
        "color_hex, entry_gate, exit_gate, entry_ts, exit_ts, duration_s, fee, needs_review, "
        "mismatch_flag, tag_mismatch, sim, created_at) VALUES "
        "('pending', NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, "
        " 'gate-car-in', NULL, NULL, NULL, NULL, NULL, true, false, false, true, "
        " '2026-12-01T11:00:00Z'), "
        "('closed', 'GUEST-1', 1, 'high', '59K12345', 0.9, '59K12345', '59K12346', 'motorbike', "
        " 'scooter', 'blue', '#0000ff', 'gate-moto-in', 'gate-moto-out', "
        " '2026-12-01T10:00:00Z', '2026-12-01T10:30:00Z', 1800, 3000, false, true, false, false, "
        " '2026-12-01T10:00:00Z')",
    )
    assert await csv_of("sessions") == (
        "\ufeffid,status,card_uid,plate_in,plate_in_conf,plate_out,plate_in_original,vehicle_type,"
        "color_name,color_hex,entry_gate,exit_gate,entry_ts,exit_ts,duration_s,fee,slot_code,"
        "link_confidence,needs_review,mismatch_flag,sim,vehicle_class\n"
        "2,closed,GUEST-1,59K-123.45,0.9,59K-123.45,59K-123.46,scooter,blue,#0000ff,"
        "gate-moto-in,gate-moto-out,2026-12-01T10:00:00+00:00,2026-12-01T10:30:00+00:00,1800,3000,"
        "M-01,high,False,True,False,motorbike\n"
        "1,pending,,,,,,,,,gate-car-in,,,,,,,,True,False,True,\n"
    )


@EXPORTS
async def test_an_export_of_nothing_is_its_header(fresh_db, table):
    content = await csv_of(table)
    assert content.startswith("\ufeff") and content.count("\n") == 1


@EXPORTS
@pytest.mark.parametrize("same", [1, 2, 5], ids=["own times", "pairs", "more than a page"])
async def test_every_row_is_in_the_file_once_wherever_a_page_ends(
    fresh_db, monkeypatch, table, same
):
    """One message writes a row for each of its bays, all with the same time, so a page can end
    among rows that share one."""
    monkeypatch.setattr(export, "PAGE_ROWS", 3)
    await fill(table, 20, same)
    rows = [line.split(",") for line in (await csv_of(table)).splitlines()[1:]]
    number = {"slot_events": 1, "sensor_readings": 2, "sessions": 0}[table]
    first = 1 if table == "sessions" else 0
    assert sorted(int(row[number]) - first for row in rows) == list(range(20))
    in_order = [(int(row[number]) - first) // same for row in rows]
    assert in_order == sorted(in_order)


# --- what else goes on meanwhile ------------------------------------------------------------------


@EXPORTS
async def test_other_requests_get_a_turn_between_the_pieces_of_a_file(fresh_db, table):
    await fill(table, 3500)
    turns = 0

    async def others() -> None:
        nonlocal turns
        while True:
            turns += 1
            await asyncio.sleep(0)

    pieces: list[tuple[int, int]] = []

    async def got(piece: bytes) -> None:
        pieces.append((turns, piece.count(b"\n")))

    running = asyncio.create_task(others())
    try:
        await download(f"/api/v1/export/{table}.csv?{WINDOW}", got)
    finally:
        running.cancel()
    assert sum(lines for _, lines in pieces) == 3501
    assert max(lines for _, lines in pieces) <= 1001
    at = [turn for turn, _ in pieces]
    assert all(before < after for before, after in zip(at, at[1:], strict=False)), at


@EXPORTS
async def test_a_client_that_stops_reading_holds_no_connection(fresh_db, table):
    """The pool has 30 for the whole site, and an open transaction makes the daily deletion of
    old rows wait, and behind it every write."""
    await fill(table, 2500)
    held: list[int] = []

    async def got(piece: bytes) -> None:
        held.append(engine.pool.checkedout())

    await download(f"/api/v1/export/{table}.csv?{WINDOW}", got)
    assert len(held) >= 3 and set(held) == {0}


async def test_exports_at_the_same_time_read_one_page_at_a_time(fresh_db, monkeypatch):
    """Together they then take no more of each turn than one does: a tap waits as long for ten
    exports as for one."""
    # A lock belongs to the event loop it was waited for on, and each test has its own.
    monkeypatch.setattr(export, "_reading", asyncio.Lock())
    await fill("slot_events", 2500)
    headers = await auth_headers()
    reading = most = 0

    def begins(connection, cursor, statement, parameters, context, executemany) -> None:
        nonlocal reading, most
        if "FROM slot_events" in statement:
            reading += 1
            most = max(most, reading)

    def ends(connection, cursor, statement, parameters, context, executemany) -> None:
        nonlocal reading
        if "FROM slot_events" in statement:
            reading -= 1

    event.listen(engine.sync_engine, "before_cursor_execute", begins)
    event.listen(engine.sync_engine, "after_cursor_execute", ends)
    try:
        async with api() as client:
            path = f"/api/v1/export/slot_events.csv?{WINDOW}"
            answers = await asyncio.gather(
                *(client.get(path, headers=headers) for _ in range(4))
            )
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", begins)
        event.remove(engine.sync_engine, "after_cursor_execute", ends)
    assert [answer.text.count("\n") for answer in answers] == [2501] * 4
    assert most == 1


async def test_an_export_that_waits_for_its_turn_holds_no_connection(fresh_db, monkeypatch):
    """Not even the one its sign-in was checked on: the export that is reading needs one, and 30
    waiting ones would leave it none."""
    turn = asyncio.Lock()
    monkeypatch.setattr(export, "_reading", turn)
    await fill("slot_events", 1)
    headers = await auth_headers()
    async with api() as client:
        async with turn:
            waiting = asyncio.create_task(
                client.get(f"/api/v1/export/slot_events.csv?{WINDOW}", headers=headers)
            )
            await asyncio.sleep(0.5)
            assert not waiting.done()
            assert engine.pool.checkedout() == 0
        assert (await waiting).text.count("\n") == 2


async def test_a_bigger_table_takes_no_more_memory(fresh_db):
    await fill("slot_events", 12_000)

    async def got(piece: bytes) -> None:
        return None

    tracemalloc.start()
    try:
        await download(f"/api/v1/export/slot_events.csv?{WINDOW}", got)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    # A row takes about 1.5 kB while it is held: 1,000 of them, not 12,000.
    assert peak < 8_000_000, f"{peak / 1e6:.1f} MB"


async def test_a_locked_table_answers_503_and_not_a_file_that_ends_early(fresh_db):
    await fill("slot_events", 1)
    headers = await auth_headers()

    def give_up_sooner(connection) -> None:
        connection.exec_driver_sql("SET LOCAL lock_timeout = '100ms'")

    event.listen(engine.sync_engine, "begin", give_up_sooner)
    try:
        async with WorkerSessionLocal() as holder:
            await holder.execute(text("LOCK TABLE slot_events IN ACCESS EXCLUSIVE MODE"))
            async with api() as client:
                response = await client.get(
                    f"/api/v1/export/slot_events.csv?{WINDOW}", headers=headers
                )
    finally:
        event.remove(engine.sync_engine, "begin", give_up_sooner)
    assert response.status_code == 503, response.text
