"""The seed against a real PostgreSQL - spec 2026-09-17 section 7.

Run by tests/test_db_scenarios.py (platform/check.py --only db) on its own
freshly migrated throwaway database, never on `spl`. Two days keep it quick;
the timing step runs --days 30 on its own.
"""

import sys

from sqlalchemy import create_engine, text

from app.config import settings
from scripts import seed

sys.argv = ["seed", "--reset", "--days", "2"]
assert seed.main() == 0

engine = create_engine(settings.sync_database_url)


def rows(sql: str) -> list:
    with engine.connect() as db:
        return db.execute(text(sql)).all()


def one(sql: str):
    return rows(sql)[0][0]


# The registered fleet: 45 tags, each bound to a vehicle with an owner.
assert one(
    "SELECT count(*) FROM cards c JOIN vehicles v ON v.id = c.vehicle_id "
    "WHERE c.kind = 'registered' AND v.owner_name IS NOT NULL AND v.owner_ref IS NOT NULL"
) == 45
assert one("SELECT count(*) FROM cards WHERE kind = 'guest'") == 20
assert rows(
    "SELECT v.vehicle_class, count(*) FROM vehicles v JOIN cards c ON c.vehicle_id = v.id "
    "WHERE c.kind = 'registered' GROUP BY 1 ORDER BY 1"
) == [("car", 5), ("motorbike", 40)]

# Nothing is left open, and every stay was billed on its class's tariff.
assert one("SELECT count(*) FROM sessions WHERE status <> 'closed'") == 0
total, billed, cheapest = rows(
    "SELECT count(*), count(fee), min(fee) FROM sessions WHERE vehicle_class = 'motorbike'"
)[0]
assert total > 0 and billed == total and cheapest >= 2000, (total, billed, cheapest)
assert one("SELECT count(*) FROM sessions WHERE vehicle_class = 'car' AND fee <> 0") == 0
assert one(
    "SELECT count(*) FROM sessions WHERE vehicle_class = 'motorbike' AND entry_gate <> "
    "'gate-moto-in'"
) == 0
fleet_share = float(one(
    "SELECT avg(CASE WHEN card_uid LIKE 'REG%' THEN 1 ELSE 0 END) FROM sessions "
    "WHERE vehicle_class = 'motorbike'"
))
assert 0.1 <= fleet_share <= 0.5, fleet_share

# What each stay remembers about its card (spec 2026-10-01 section 5.1): fleet
# stays are on their member's registered tag, the rest on guest cards, and the
# synthetic history has no tag on another vehicle.
assert one(
    "SELECT count(*) FROM sessions "
    "WHERE (card_uid LIKE 'REG%') <> (card_kind = 'registered')"
) == 0
assert one(
    "SELECT count(*) FROM sessions s JOIN cards c ON c.uid = s.card_uid "
    "JOIN vehicles v ON v.id = c.vehicle_id "
    "WHERE c.kind = 'registered' AND s.tag_plate IS DISTINCT FROM v.plate_norm"
) == 0
assert one("SELECT count(*) FROM sessions WHERE card_kind = 'guest' AND tag_plate IS NOT NULL") == 0
assert one("SELECT count(*) FROM sessions WHERE tag_mismatch") == 0

# One active policy per class.
assert one("SELECT count(*) FROM fee_policy WHERE is_active") == one(
    "SELECT count(DISTINCT COALESCE(vehicle_class, '')) FROM fee_policy WHERE is_active"
)

# Every motorbike bay has camera history from its own zone's node, and the fleet has visits.
assert one(
    "SELECT count(DISTINCT e.slot_id) FROM slot_events e JOIN slots s ON s.id = e.slot_id "
    "WHERE s.accepts = 'motorbike' AND e.source = 'camera'"
) == 50
assert [row[0] for row in rows(
    "SELECT DISTINCT e.node_id FROM slot_events e JOIN slots s ON s.id = e.slot_id "
    "WHERE s.code = 'M1-01' AND e.source = 'camera'"
)] == ["zone-m-1"]
assert one(
    "SELECT count(*) FROM vehicles v JOIN cards c ON c.vehicle_id = v.id "
    "WHERE c.kind = 'registered' AND v.visit_count > 0"
) > 0

print("SEED OK")
