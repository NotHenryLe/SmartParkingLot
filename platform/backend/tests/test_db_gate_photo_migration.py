"""Migration 0009 against PostgreSQL: where a recognition's photo came from and which vehicle
and plate it is about go away on a downgrade to 0008 and come back on the upgrade to head
(plan 5b task 2)."""

from uuid import UUID, uuid4

import psycopg
import pytest

from .db_harness import migrate
from .test_db_gate_integration_migration import (
    _columns,
    _downgrade,
    _env,
    _insert_session,
    _run,
)

pytestmark = pytest.mark.db

COLUMNS = {"origin", "subject_vehicle", "subject_plate"}
INDEX = "uq_recognitions_camera_event"


def _indexes(env: dict[str, str]) -> set[str]:
    rows = _run(env, "SELECT indexname FROM pg_indexes WHERE tablename = 'recognitions'")
    return {row[0] for row in rows}


def _insert_recognition(env, event: UUID | None = None, vehicles: int = 1, **more) -> int:
    values = {
        "image_ref": "recognitions/x.jpg",
        "model_set": "v1",
        "analysis": '{"vehicles": [' + ", ".join(["{}"] * vehicles) + "]}",
        "sent_event_id": event,
        **more,
    }
    [(rid,)] = _run(
        env,
        f"INSERT INTO recognitions (created_at, {', '.join(values)}) "
        f"VALUES (now(), {', '.join(['%s'] * len(values))}) RETURNING id",
        tuple(values.values()),
    )
    return rid


async def test_migration_0009_round_trip(fresh_db):
    env = _env()
    columns = _columns(env, "recognitions")
    assert COLUMNS <= columns
    assert INDEX in _indexes(env)
    try:
        _downgrade(env, "0008")
        assert _columns(env, "recognitions") == columns - COLUMNS
        assert INDEX not in _indexes(env)
    finally:
        # later db tests in this run use spl_pytest: leave it at head
        migrate(env)
    assert _columns(env, "recognitions") == columns
    assert INDEX in _indexes(env)


async def test_an_upload_already_sent_keeps_its_vehicle(fresh_db):
    """Decision 9: an empty subject_vehicle means no vehicle was chosen, so an upload that
    a gate already has must get its main vehicle, or a parked car loses its comparison."""
    env = _env()
    try:
        _downgrade(env, "0008")
        sent = _insert_recognition(env, uuid4())
        empty = _insert_recognition(env, uuid4(), vehicles=0)
        unsent = _insert_recognition(env)
    finally:
        migrate(env)
    rows = {
        row[0]: row[1:]
        for row in _run(env, "SELECT id, subject_vehicle, origin FROM recognitions")
    }
    assert rows == {sent: (0, "upload"), empty: (None, "upload"), unsent: (None, "upload")}


async def test_downgrade_leaves_no_issue_the_old_code_cannot_read(fresh_db):
    env = _env()
    # The two that stay are neither in the enum's order nor in the alphabet's.
    both = '["plate_too_small", "several_plates", "no_plate"]'
    new = '["plate_not_on_vehicle"]'
    held = _insert_session(env, "closed", "59X112345", "59X112345", "gate-car-out")
    bare = _insert_session(env, "closed", "59X112345", "59X112345", "gate-car-out")
    null = _insert_session(env, "closed", "59X112345", "59X112345", "gate-car-out")
    _run(
        env,
        "UPDATE sessions SET plate_in_issues = %s, plate_out_issues = %s WHERE id = %s",
        (both, new, held),
    )
    # a JSON null, which is not the SQL NULL of `bare` and has nothing to remove from
    _run(env, "UPDATE sessions SET plate_in_issues = 'null' WHERE id = %s", (null,))
    for gate, issues in (("a", both), ("b", new), ("c", None), ("d", "null")):
        _run(
            env,
            "INSERT INTO detections (ts, event_id, gate_id, plate_issues) "
            "VALUES (now(), %s, %s, %s)",
            (uuid4(), gate, issues),
        )
    try:
        _downgrade(env, "0008")
        sessions = {
            row[0]: row[1:]
            for row in _run(
                env,
                "SELECT id, plate_in_issues, plate_out_issues, "
                "plate_in_issues IS NULL FROM sessions",
            )
        }
        detections = {
            row[0]: row[1:]
            for row in _run(
                env, "SELECT gate_id, plate_issues, plate_issues IS NULL FROM detections"
            )
        }
    finally:
        migrate(env)
    assert sessions[held] == (["plate_too_small", "no_plate"], [], False)
    assert sessions[bare] == (None, None, True)
    assert sessions[null] == (None, None, False)
    assert detections == {
        "a": (["plate_too_small", "no_plate"], False),
        "b": ([], False),
        "c": (None, True),
        "d": (None, False),
    }


async def test_one_event_makes_one_camera_photo(fresh_db):
    env = _env()
    event = uuid4()
    _insert_recognition(env, event, origin="camera")
    with pytest.raises(psycopg.IntegrityError, match=INDEX):
        _insert_recognition(env, event, origin="camera")
    # an upload may share it: the index is over camera photos only
    _insert_recognition(env, event)
    _insert_recognition(env, event)
    assert _run(env, "SELECT count(*) FROM recognitions") == [(3,)]
