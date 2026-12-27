"""A seed re-run keeps what an operator bound - spec 2026-09-24 section 6.4
(decision D4; 2b follow-up T7).

In-process on spl_pytest (tests/conftest.py). The synthetic history is stubbed
out: the fleet step is what a re-run used to trip over, and history would add
a minute to every run.
"""

from datetime import UTC, datetime

import pytest
from sp_schemas import CardKind, NodeKind, PrimarySource, VehicleClass
from sp_schemas.plate import format_plate
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Card, Node, Slot, Vehicle, Zone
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


def fleet_vehicle(db: Session, member) -> Vehicle:
    query = select(Vehicle).where(Vehicle.plate_norm == member.plate_norm)
    return db.execute(query).scalars().one()


def registered_to(db: Session, vehicle_id: int) -> list[str]:
    query = select(Card.uid).where(
        Card.kind == CardKind.REGISTERED, Card.vehicle_id == vehicle_id
    )
    return list(db.execute(query).scalars())


async def test_a_rerun_leaves_two_swapped_fleet_tags_swapped(
    fresh_db, no_history, database, capsys
):
    """Each fleet vehicle now carries the other's tag. Check 1 of spec
    2026-09-26 section 6.1 meets both and prints the D4 line for each. This
    passes before plan 2c-3's seed change too: D4 already covered it."""
    first, second = demo_fleet.FLEET[0], demo_fleet.FLEET[1]
    assert seed.main([]) == 0
    with Session(database) as db:
        first_vehicle, second_vehicle = fleet_vehicle(db, first), fleet_vehicle(db, second)
        first_tag, second_tag = db.get(Card, first.tag_uid), db.get(Card, second.tag_uid)
        for tag in (first_tag, second_tag):
            tag.kind, tag.vehicle_id = CardKind.GUEST, None
        db.flush()
        first_tag.kind, first_tag.vehicle_id = CardKind.REGISTERED, second_vehicle.id
        second_tag.kind, second_tag.vehicle_id = CardKind.REGISTERED, first_vehicle.id
        db.commit()
        first_vehicle_id, second_vehicle_id = first_vehicle.id, second_vehicle.id
    capsys.readouterr()

    assert seed.main([]) == 0

    printed = capsys.readouterr().out
    for member, other in ((first, second), (second, first)):
        assert (
            f"fleet: {format_plate(member.plate_norm)} keeps its operator-bound tag "
            f"{other.tag_uid}; fleet tag {member.tag_uid} not bound"
        ) in printed
    with Session(database) as db:
        assert registered_to(db, first_vehicle_id) == [second.tag_uid]
        assert registered_to(db, second_vehicle_id) == [first.tag_uid]


async def test_a_rerun_leaves_a_fleet_tag_turned_guest_and_its_vehicle_alone(
    fresh_db, no_history, database, capsys
):
    """An operator unregistered the fleet tag, which clears the vehicle's owner,
    and gave the vehicle the other class. A re-run used to register the tag
    again and rewrite the owner and the class."""
    member = demo_fleet.FLEET[0]
    other_class = next(each for each in VehicleClass if each is not member.vehicle_class)
    assert seed.main([]) == 0
    with Session(database) as db:
        vehicle = fleet_vehicle(db, member)
        tag = db.get(Card, member.tag_uid)
        tag.kind, tag.vehicle_id = CardKind.GUEST, None
        vehicle.owner_name = vehicle.owner_ref = None
        vehicle.vehicle_class = other_class
        db.commit()
        vehicle_id = vehicle.id
    capsys.readouterr()

    assert seed.main([]) == 0

    printed = capsys.readouterr().out
    assert (
        f"fleet: {format_plate(member.plate_norm)} left as is: its fleet tag "
        f"{member.tag_uid} is now a guest card"
    ) in printed
    with Session(database) as db:
        tag = db.get(Card, member.tag_uid)
        assert (tag.kind, tag.vehicle_id) == (CardKind.GUEST, None)
        vehicle = db.get(Vehicle, vehicle_id)
        assert (vehicle.owner_name, vehicle.owner_ref, vehicle.vehicle_class) == (
            None, None, other_class,
        )


async def test_a_rerun_leaves_a_fleet_tag_moved_to_another_vehicle_where_it_is(
    fresh_db, no_history, database, capsys
):
    """An operator unregistered the second fleet vehicle's tag, then moved the
    first fleet tag onto that vehicle. A re-run used to move the tag back and
    register the second vehicle's own tag again."""
    first, second = demo_fleet.FLEET[0], demo_fleet.FLEET[1]
    assert seed.main([]) == 0
    with Session(database) as db:
        first_vehicle, second_vehicle = fleet_vehicle(db, first), fleet_vehicle(db, second)
        first_tag, second_tag = db.get(Card, first.tag_uid), db.get(Card, second.tag_uid)
        second_tag.kind, second_tag.vehicle_id = CardKind.GUEST, None
        db.flush()
        first_tag.vehicle_id = second_vehicle.id
        db.commit()
        first_vehicle_id, second_vehicle_id = first_vehicle.id, second_vehicle.id
    capsys.readouterr()

    assert seed.main([]) == 0

    printed = capsys.readouterr().out
    assert (
        f"fleet: {format_plate(first.plate_norm)} left as is: its fleet tag {first.tag_uid} "
        f"is now bound to {format_plate(second.plate_norm)}"
    ) in printed
    assert (
        f"fleet: {format_plate(second.plate_norm)} keeps its operator-bound tag "
        f"{first.tag_uid}; fleet tag {second.tag_uid} not bound"
    ) in printed
    with Session(database) as db:
        assert registered_to(db, first_vehicle_id) == []
        assert registered_to(db, second_vehicle_id) == [first.tag_uid]
        second_tag = db.get(Card, second.tag_uid)
        assert (second_tag.kind, second_tag.vehicle_id) == (CardKind.GUEST, None)


async def test_a_rerun_retires_the_nodes_nodes_yaml_does_not_list(
    fresh_db, no_history, database, capsys
):
    """Spec 2026-10-01 section 2.3. A node nodes.yaml does not list has no broker
    credentials. It is retired, unless something still uses it: here an
    operator's zone, which the seed does not rewire."""
    with Session(database) as db:
        db.add_all([
            Node(id="zone-a-node", kind=NodeKind.ZONE, online=True),
            Node(id="cam-x", kind=NodeKind.ZONE),
        ])
        db.flush()
        db.add(Zone(id=99, name="Operator zone", node_id="cam-x"))
        db.commit()

    assert seed.main([]) == 0

    printed = capsys.readouterr().out
    assert "nodes: retired zone-a-node (not in nodes.yaml)" in printed
    assert "nodes: kept cam-x (not in nodes.yaml), used by zone 99" in printed
    with Session(database) as db:
        leftover = db.get(Node, "zone-a-node")
        assert leftover.retired_at is not None
        assert leftover.online is False
        assert db.get(Node, "cam-x").retired_at is None
        retired = select(func.count()).select_from(Node).where(Node.retired_at.is_not(None))
        assert db.execute(retired).scalar_one() == 1


async def test_a_rerun_leaves_an_operator_retirement_alone(
    fresh_db, no_history, database, capsys
):
    """nodes.yaml lists board-1, but an operator retired it: it stays retired."""
    assert seed.main([]) == 0
    with Session(database) as db:
        db.get(Node, "board-1").retired_at = datetime.now(UTC)
        db.commit()
    capsys.readouterr()

    assert seed.main([]) == 0

    assert "nodes: board-1 left retired by an operator" in capsys.readouterr().out
    with Session(database) as db:
        assert db.get(Node, "board-1").retired_at is not None


async def test_a_rerun_keeps_a_leftover_node_an_active_slot_uses(
    fresh_db, no_history, database, capsys
):
    """A leftover sonar node used by an active slot in an operator zone is kept."""
    with Session(database) as db:
        db.add(Node(id="sonar-x9", kind=NodeKind.SONAR))
        db.add(Zone(id=98, name="Operator zone", node_id=None, accepts=VehicleClass.CAR))
        db.flush()
        db.add(Slot(
            zone_id=98, code="X9-01", sonar_node_id="sonar-x9", is_active=True,
            accepts=VehicleClass.CAR, primary_source=PrimarySource.CAMERA
        ))
        db.commit()

    assert seed.main([]) == 0

    printed = capsys.readouterr().out
    assert "nodes: kept sonar-x9 (not in nodes.yaml), used by 1 active slot (X9-01)" in printed
    with Session(database) as db:
        assert db.get(Node, "sonar-x9").retired_at is None


async def test_the_lot_shows_every_bay_by_its_box_first(fresh_db, no_history, database):
    """The box is the base system, the zone camera an optional upgrade behind it."""
    assert seed.main([]) == 0
    with Session(database) as db:
        shown = db.execute(select(Slot.primary_source, func.count()).group_by(Slot.primary_source))
        assert {source: bays for source, bays in shown} == {PrimarySource.ULTRASONIC: 60}
