"""Migration 0010 against PostgreSQL: slot_events rows older than a week are compressed, and
everything that reads or writes them goes on working (NFR-7)."""

from datetime import UTC, datetime, timedelta

import pytest
from sp_schemas import SlotState, Source, uuid7

from app.db import WorkerSessionLocal
from app.services.slot_state import record_event

from .db_harness import migrate
from .db_helpers import add_slot, add_zone, api, auth_headers
from .test_db_gate_integration_migration import _connect, _downgrade, _env, _run

pytestmark = pytest.mark.db

ROWS = 300


async def _bay_with_old_rows(old: datetime) -> tuple[int, dict]:
    """A bay whose camera reported once a minute from `old` on, and once just now. Returns the
    slot id and the first old row, to send again."""
    slot_id = await add_slot(await add_zone("M9"), "M9-01")
    first = None
    async with WorkerSessionLocal() as db:
        for at in [old + timedelta(minutes=i) for i in range(ROWS)] + [datetime.now(UTC)]:
            row = {
                "slot_id": slot_id, "ts": at, "source": Source.CAMERA, "state": SlotState.FREE,
                "event_id": uuid7(), "fill_ratio": 0.05, "node_id": "zone-m-9",
            }
            await record_event(db, **row)
            first = first or row
        await db.commit()
    return slot_id, first


def _run_policy(env: dict[str, str]) -> None:
    """The compression job, now instead of at its next hour."""
    jobs = _run(
        env,
        "SELECT job_id FROM timescaledb_information.jobs "
        "WHERE proc_name = 'policy_compression' AND hypertable_name = 'slot_events'",
    )
    assert len(jobs) == 1, "slot_events has no compression policy"
    with _connect(env) as connection:
        connection.autocommit = True
        connection.execute(f"CALL run_job({jobs[0][0]})")


def _chunks(env: dict[str, str]) -> list[bool]:
    """Whether each chunk is compressed, the oldest first."""
    return [
        row[0]
        for row in _run(
            env,
            "SELECT is_compressed FROM timescaledb_information.chunks "
            "WHERE hypertable_name = 'slot_events' ORDER BY range_start",
        )
    ]


async def test_rows_older_than_a_week_are_compressed_and_still_answer(fresh_db):
    env = _env()
    old = datetime.now(UTC) - timedelta(days=20)
    slot_id, first = await _bay_with_old_rows(old)
    before = _run(env, "SELECT hypertable_size('slot_events')")[0][0]

    _run_policy(env)

    chunks = _chunks(env)
    assert chunks[0] and not chunks[-1], "the old rows are compressed and this week's are not"
    assert _run(env, "SELECT hypertable_size('slot_events')")[0][0] < before

    async with api() as client:
        history = await client.get(
            f"/api/v1/slots/{slot_id}/history",
            params={"from": (old - timedelta(hours=1)).isoformat(), "limit": 1000},
            headers=await auth_headers(),
        )
    assert len(history.json()) == ROWS + 1

    # QoS 1 may deliver a row again long after: it is still the row the table has.
    async with WorkerSessionLocal() as db:
        await record_event(db, **first)
        await db.commit()
    assert _run(env, "SELECT count(*) FROM slot_events") == [(ROWS + 1,)]


async def test_a_downgrade_keeps_the_compressed_rows(fresh_db):
    env = _env()
    await _bay_with_old_rows(datetime.now(UTC) - timedelta(days=20))
    _run_policy(env)
    assert any(_chunks(env))
    try:
        _downgrade(env, "0009")
        assert not any(_chunks(env))
        assert _run(env, "SELECT count(*) FROM slot_events") == [(ROWS + 1,)]
    finally:
        # later db tests in this run use spl_pytest: leave it at head
        migrate(env)
