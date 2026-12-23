"""Migration 0008 against PostgreSQL: the guard's answer and the duplicate plate cases go away
on a downgrade to 0007 and come back on the upgrade to head (plan 5a task 2)."""

import subprocess
import sys

import psycopg
import pytest

from .db_harness import BACKEND, migrate
from .test_db_gate_integration_migration import (
    _columns,
    _downgrade,
    _env,
    _insert_session,
    _run,
)

pytestmark = pytest.mark.db

SESSION_COLUMNS = {"appearance_reasons", "exit_verdict", "exit_verdict_by", "exit_verdict_at"}
CASE_COLUMNS = {
    "id", "earlier_session_id", "later_session_id", "plate", "earlier_checked",
    "later_checked", "opened_at", "outcome", "closed_by", "closed_at",
}


def _hold(env: dict[str, str], status: str, reason: str) -> int:
    sid = _insert_session(env, status, "59X112345", "59X112345", "gate-car-out")
    _run(env, "UPDATE sessions SET exit_hold_reason = %s WHERE id = %s", (reason, sid))
    return sid


def _add_case(env: dict[str, str], earlier: int, later: int) -> None:
    _run(
        env,
        "INSERT INTO duplicate_plate_cases "
        "(earlier_session_id, later_session_id, plate, opened_at) "
        "VALUES (%s, %s, '59X112345', now())",
        (earlier, later),
    )


async def test_migration_0008_round_trip(fresh_db):
    env = _env()
    sessions = _columns(env, "sessions")
    assert SESSION_COLUMNS <= sessions
    assert _columns(env, "duplicate_plate_cases") == CASE_COLUMNS
    try:
        _downgrade(env, "0007")
        assert _columns(env, "sessions") == sessions - SESSION_COLUMNS
        assert not _columns(env, "duplicate_plate_cases")
    finally:
        # later db tests in this run use spl_pytest: leave it at head
        migrate(env)
    assert _columns(env, "sessions") == sessions
    assert _columns(env, "duplicate_plate_cases") == CASE_COLUMNS


async def test_a_case_names_a_pair_once_and_locks_no_session(fresh_db):
    """Decision 2: no foreign key on the session columns, so ids of no session are accepted."""
    env = _env()
    _add_case(env, 901, 902)
    with pytest.raises(psycopg.errors.UniqueViolation, match="uq_duplicate_plate_cases_pair"):
        _add_case(env, 901, 902)
    assert _run(
        env, "SELECT earlier_checked, later_checked, outcome FROM duplicate_plate_cases"
    ) == [(False, False, None)]


@pytest.mark.parametrize("reason", ["duplicate_plate", "appearance_mismatch"])
async def test_downgrade_refuses_while_a_vehicle_is_held_for_a_new_reason(fresh_db, reason):
    env = _env()
    sid = _hold(env, "open", reason)
    try:
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "downgrade", "0007"],
            cwd=BACKEND, env=env, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=300,
        )
        assert result.returncode != 0
        assert "Release the held sessions first" in result.stderr + result.stdout
        assert SESSION_COLUMNS <= _columns(env, "sessions"), "nothing was dropped"
        assert _run(env, "SELECT exit_hold_reason FROM sessions") == [(reason,)]
        # 0007 knows this reason, so the vehicle held for it does not stop the downgrade
        _run(env, "UPDATE sessions SET exit_hold_reason = 'plate_mismatch' WHERE id = %s", (sid,))
        _downgrade(env, "0007")
    finally:
        migrate(env)


async def test_downgrade_leaves_nothing_the_old_code_cannot_read(fresh_db):
    """The old code fails on an enum value it does not know: its alerts page would answer 500."""
    env = _env()
    appearance = _hold(env, "closed", "appearance_mismatch")
    duplicate = _hold(env, "closed", "duplicate_plate")
    plate = _hold(env, "closed", "plate_mismatch")
    for kind in ("duplicate_plate", "plate_mismatch"):
        _run(
            env,
            "INSERT INTO alerts (ts, severity, kind, message) VALUES (now(), 'warning', %s, 'x')",
            (kind,),
        )
    try:
        _downgrade(env, "0007")
        assert dict(_run(env, "SELECT id, exit_hold_reason FROM sessions")) == {
            appearance: None, duplicate: None, plate: "plate_mismatch",
        }
        assert _run(env, "SELECT kind FROM alerts") == [("plate_mismatch",)]
    finally:
        migrate(env)
