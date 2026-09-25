"""Migration 0004 against a real PostgreSQL - spec 2026-09-17 section 4.7.

Run by tests/test_db_scenarios.py (platform/check.py --only db) on its own
EMPTY throwaway database (no upgrade): it walks the revisions itself. Never
run it against `spl`. Not collected by pytest: the file name has no test_
prefix.
"""

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from app.config import settings

alembic_cfg = Config("alembic.ini")
engine = create_engine(settings.sync_database_url)


def scalar(sql: str):
    with engine.connect() as db:
        return db.execute(text(sql)).scalar()


def refused(sql: str) -> bool:
    """True when the database rejects the statement with an integrity error."""
    try:
        with engine.begin() as db:
            db.execute(text(sql))
    except IntegrityError:
        return True
    return False


def schema_objects() -> tuple[int, int]:
    indexes = scalar(
        "SELECT count(*) FROM pg_indexes "
        "WHERE indexname IN ('uq_cards_registered_vehicle', 'uq_fee_policy_active_class')"
    )
    checks = scalar(
        "SELECT count(*) FROM pg_constraint WHERE conname = 'ck_cards_registered_has_vehicle'"
    )
    return indexes, checks


# A database from before plan 1's rule can hold two active policies for a class.
command.upgrade(alembic_cfg, "0003")
with engine.begin() as db:
    db.execute(text(
        "INSERT INTO fee_policy (name, vehicle_class, mode, is_active) "
        "VALUES ('Moto A', 'motorbike', 'flat', TRUE), ('Moto B', 'motorbike', 'flat', TRUE)"
    ))

command.upgrade(alembic_cfg, "0004")
with engine.connect() as db:
    active = (
        db.execute(text("SELECT name FROM fee_policy WHERE is_active ORDER BY id"))
        .scalars()
        .all()
    )
# The lowest id of each class stays active: 0001's "Default hourly", and Moto A.
assert active == ["Default hourly", "Moto A"], active
assert schema_objects() == (2, 1), schema_objects()

with engine.begin() as db:
    db.execute(text(
        "INSERT INTO vehicles (plate_norm, first_seen, last_seen) "
        "VALUES ('59F123456', now(), now()), ('51K12345', now(), now())"
    ))
moto = scalar("SELECT id FROM vehicles WHERE plate_norm = '59F123456'")
car = scalar("SELECT id FROM vehicles WHERE plate_norm = '51K12345'")

# A registered tag needs a vehicle.
assert refused("INSERT INTO cards (uid, kind, issued_at) VALUES ('REG9001', 'registered', now())")
# A vehicle has at most one registered tag; guest cards do not count.
assert not refused(
    f"INSERT INTO cards (uid, kind, vehicle_id, issued_at) "
    f"VALUES ('REG9002', 'registered', {moto}, now())"
)
assert refused(
    f"INSERT INTO cards (uid, kind, vehicle_id, issued_at) "
    f"VALUES ('REG9003', 'registered', {moto}, now())"
)
assert not refused(
    f"INSERT INTO cards (uid, kind, vehicle_id, issued_at) "
    f"VALUES ('GST9004', 'guest', {moto}, now())"
)
assert not refused(
    f"INSERT INTO cards (uid, kind, vehicle_id, issued_at) "
    f"VALUES ('REG9005', 'registered', {car}, now())"
)
# One active policy per class, the class-less default included.
assert refused(
    "INSERT INTO fee_policy (name, vehicle_class, mode, is_active) "
    "VALUES ('Moto C', 'motorbike', 'flat', TRUE)"
)
assert refused("INSERT INTO fee_policy (name, is_active) VALUES ('Default 2', TRUE)")
assert not refused(
    "INSERT INTO fee_policy (name, vehicle_class, mode, is_active) "
    "VALUES ('Car', 'car', 'flat', TRUE)"
)
assert not refused(
    "INSERT INTO fee_policy (name, vehicle_class, mode, is_active) "
    "VALUES ('Moto D', 'motorbike', 'flat', FALSE)"
)

command.downgrade(alembic_cfg, "0003")
assert schema_objects() == (0, 0), schema_objects()
command.upgrade(alembic_cfg, "head")
assert schema_objects() == (2, 1), schema_objects()

print("MIGRATION 0004 OK")
