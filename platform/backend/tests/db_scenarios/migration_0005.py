"""Migration 0005 against a real PostgreSQL - spec 2026-10-01 sections 5.4 and 9.1.

Run by tests/test_db_scenarios.py (platform/check.py --only db) on its own
EMPTY throwaway database (no upgrade): it walks the revisions itself. Never
run it against `spl`. Not collected by pytest: the file name has no test_
prefix.
"""

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from app.config import settings

alembic_cfg = Config("alembic.ini")
engine = create_engine(settings.sync_database_url)


def rows(sql: str) -> list:
    with engine.connect() as db:
        return db.execute(text(sql)).all()


def scalar(sql: str):
    return rows(sql)[0][0]


def schema_objects() -> tuple[int, int]:
    """(how many of the four new columns exist, how many ix_sessions_exit_ts)"""
    columns = scalar(
        "SELECT count(*) FROM information_schema.columns WHERE "
        "(table_name = 'nodes' AND column_name = 'retired_at') OR "
        "(table_name = 'sessions' "
        "AND column_name IN ('card_kind', 'tag_plate', 'tag_mismatch'))"
    )
    index = scalar("SELECT count(*) FROM pg_indexes WHERE indexname = 'ix_sessions_exit_ts'")
    return columns, index


command.upgrade(alembic_cfg, "0004")
with engine.begin() as db:
    db.execute(text(
        "INSERT INTO vehicles (plate_norm, first_seen, last_seen) "
        "VALUES ('59F123456', now(), now())"
    ))
    vehicle = db.execute(text("SELECT id FROM vehicles WHERE plate_norm = '59F123456'")).scalar()
    db.execute(text(
        "INSERT INTO cards (uid, kind, vehicle_id, issued_at) VALUES "
        f"('REG0001', 'registered', {vehicle}, now()), ('GUEST-1', 'guest', NULL, now())"
    ))
    # Each session's plate_in tells its case apart.
    db.execute(text(
        "INSERT INTO sessions (card_uid, plate_in, status, created_at) VALUES "
        "('REG0001', '59F123456', 'closed', now()), "
        "('REG0001', '59F199999', 'closed', now()), "
        "('REG0001', '59F199998', 'closed', now()), "
        "('GUEST-1', '51K12345', 'closed', now()), "
        "(NULL, '51K54321', 'abandoned', now())"
    ))
    # The engine flagged the second session; the third differs from the tag's
    # plate as strictly as the second, but the engine let it through.
    flagged = db.execute(text("SELECT id FROM sessions WHERE plate_in = '59F199999'")).scalar()
    db.execute(text(
        "INSERT INTO alerts (ts, severity, kind, entity, entity_id, message) VALUES "
        f"(now(), 'warning', 'tag_vehicle_mismatch', 'session', '{flagged}', 'flagged')"
    ))

command.upgrade(alembic_cfg, "0005")
backfilled = [
    tuple(row)
    for row in rows("SELECT plate_in, card_kind, tag_plate, tag_mismatch FROM sessions ORDER BY id")
]
assert backfilled == [
    ("59F123456", "registered", "59F123456", False),
    ("59F199999", "registered", "59F123456", True),
    ("59F199998", "registered", "59F123456", False),
    ("51K12345", "guest", None, False),
    ("51K54321", None, None, False),
], backfilled
assert schema_objects() == (4, 1), schema_objects()

command.downgrade(alembic_cfg, "0004")
assert schema_objects() == (0, 0), schema_objects()
command.upgrade(alembic_cfg, "head")
assert schema_objects() == (4, 1), schema_objects()

print("MIGRATION 0005 OK")
