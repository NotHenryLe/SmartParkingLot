"""A seed re-run keeps what an operator bound - spec 2026-09-24 section 6.4
(decision D4; 2b follow-up T7).

In-process on spl_pytest (tests/conftest.py). The synthetic history is stubbed
out: the fleet step is what a re-run used to trip over, and history would add
a minute to every run.
"""

import pytest
from sp_schemas import CardKind
from sp_schemas.plate import format_plate
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Card, Vehicle
from scripts import demo_fleet, seed

pytestmark = pytest.mark.db


@pytest.fixture
def no_history(monkeypatch):
    monkeypatch.setattr(seed, "ensure_topology", lambda session: [])
    monkeypatch.setattr(seed, "generate", lambda session, slots, days: None)


@pytest.fixture
def database():
    engine = create_engine(settings.sync_database_url)
    yield engine
    engine.dispose()


async def test_a_rerun_keeps_an_operator_bound_tag_and_says_so(
    fresh_db, no_history, database, capsys
):
    member = demo_fleet.FLEET[0]
    assert seed.main([]) == 0

    # An operator moves this vehicle to a tag of their own, as the cards API
    # does: the fleet tag becomes a guest card first, then the new tag is bound.
    with Session(database) as db:
        query = select(Vehicle).where(Vehicle.plate_norm == member.plate_norm)
        vehicle = db.execute(query).scalars().one()
        fleet_tag = db.get(Card, member.tag_uid)
        fleet_tag.kind, fleet_tag.vehicle_id = CardKind.GUEST, None
        db.flush()
        db.add(Card(uid="OPER-0001", kind=CardKind.REGISTERED, vehicle_id=vehicle.id))
        vehicle.owner_name, vehicle.owner_ref = "An operator's owner", "OP-1"
        db.commit()
        vehicle_id = vehicle.id
    capsys.readouterr()

    assert seed.main([]) == 0

    printed = capsys.readouterr().out
    assert (
        f"fleet: {format_plate(member.plate_norm)} keeps its operator-bound tag OPER-0001; "
        f"fleet tag {member.tag_uid} not bound"
    ) in printed
    assert f"fleet: {len(demo_fleet.FLEET) - 1} registered vehicles and tags" in printed
    with Session(database) as db:
        assert db.get(Card, "OPER-0001").vehicle_id == vehicle_id
        fleet_tag = db.get(Card, member.tag_uid)
        assert (fleet_tag.kind, fleet_tag.vehicle_id) == (CardKind.GUEST, None)
        vehicle = db.get(Vehicle, vehicle_id)
        assert (vehicle.owner_name, vehicle.owner_ref) == ("An operator's owner", "OP-1")
        fleet_tags_bound = db.execute(
            select(func.count())
            .select_from(Card)
            .where(Card.kind == CardKind.REGISTERED, Card.uid.startswith("REG"))
        ).scalar_one()
        assert fleet_tags_bound == len(demo_fleet.FLEET) - 1
