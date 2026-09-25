"""Cards and registered tags against a real PostgreSQL - spec 2026-09-17
sections 3.3, 4.2, 4.3 and 4.7.

Run by tests/test_db_scenarios.py (platform/check.py --only db) on its own
freshly migrated throwaway database, never on `spl`. Each route call gets its
own session, as each request does: a refused call rolls its session back,
which expires everything loaded in it.
"""

import asyncio
from datetime import UTC, datetime

from fastapi import HTTPException
from sp_schemas import CardKind, SessionStatus, UserRole, VehicleClass
from sp_schemas.api import CardCreate, CardRegistration
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.v1 import cards, vehicles
from app.db import WorkerSessionLocal
from app.models import Card, ParkingSession, User, Vehicle

OPERATOR_ID = 0


def registration(plate: str, **extra) -> CardRegistration:
    return CardRegistration(plate=plate, vehicle_class=VehicleClass.MOTORBIKE, **extra)


async def as_operator(route, *args):
    async with WorkerSessionLocal() as db:
        operator = await db.get(User, OPERATOR_ID)
        return await route(*args, db, operator, None)


async def refused(status_code: int, route, *args) -> str:
    try:
        await as_operator(route, *args)
    except HTTPException as exc:
        assert exc.status_code == status_code, (exc.status_code, exc.detail)
        return exc.detail
    raise AssertionError(f"expected {status_code} from {route.__name__}")


async def listed(**filters) -> list[str]:
    async with WorkerSessionLocal() as db:
        operator = await db.get(User, OPERATOR_ID)
        page = await cards.list_cards(
            db, operator, status_filter=None, kind=filters.get("kind"), q=filters.get("q"),
            page=1, page_size=100,
        )
        return sorted(item.uid for item in page.items)


async def vehicle(plate: str) -> Vehicle:
    async with WorkerSessionLocal() as db:
        return (
            await db.execute(select(Vehicle).where(Vehicle.plate_norm == plate))
        ).scalars().one()


async def main() -> None:
    global OPERATOR_ID
    async with WorkerSessionLocal() as db:
        operator = User(username="harness-operator", password_hash="x", role=UserRole.OPERATOR)
        db.add(operator)
        await db.commit()
        OPERATOR_ID = operator.id

    # A registered tag creates its vehicle, with class and owner.
    tag = await as_operator(
        cards.create_card,
        CardCreate(
            uid="reg0001",
            registration=registration(
                "59F1-234.56", owner_name="Nguyễn Văn An", owner_ref="2213456"
            ),
        ),
    )
    assert tag.uid == "REG0001" and tag.kind is CardKind.REGISTERED, tag
    assert (tag.vehicle.plate_text, tag.vehicle.vehicle_class, tag.vehicle.owner_ref) == (
        "59F1-234.56", VehicleClass.MOTORBIKE, "2213456"
    ), tag.vehicle

    # An existing vehicle is reused, found by its normalised plate.
    async with WorkerSessionLocal() as db:
        db.add(Vehicle(plate_norm="59K765432", plate_text="59K7-654.32"))
        await db.commit()
    second = await as_operator(
        cards.create_card, CardCreate(uid="REG0002", registration=registration("59K7 654 32"))
    )
    async with WorkerSessionLocal() as db:
        found = (
            await db.execute(select(Vehicle).where(Vehicle.plate_norm == "59K765432"))
        ).scalars().all()
    assert len(found) == 1 and second.vehicle.plate_text == "59K7-654.32", (found, second)

    # 409: a vehicle has at most one registered tag; the refused card is not kept.
    detail = await refused(
        409, cards.create_card, CardCreate(uid="REG0003", registration=registration("59F123456"))
    )
    assert "REG0001" in detail, detail
    # 422: not a Vietnamese plate.
    await refused(
        422, cards.create_card, CardCreate(uid="REG0004", registration=registration("HELLO"))
    )
    async with WorkerSessionLocal() as db:
        assert await db.get(Card, "REG0003") is None and await db.get(Card, "REG0004") is None

    # 409: no registration change while the tag is inside the lot.
    async with WorkerSessionLocal() as db:
        db.add(
            ParkingSession(
                card_uid="REG0001",
                status=SessionStatus.OPEN,
                sim=True,
                entry_ts=datetime.now(UTC),
            )
        )
        await db.commit()
    await refused(409, cards.register_card, "REG0001", registration("59F888888"))
    await refused(409, cards.unregister_card, "REG0001")
    async with WorkerSessionLocal() as db:
        inside = (
            await db.execute(select(ParkingSession).where(ParkingSession.card_uid == "REG0001"))
        ).scalars().one()
        inside.status = SessionStatus.CLOSED
        await db.commit()

    # Unregistering clears the owner and keeps the class.
    guest = await as_operator(cards.unregister_card, "REG0001")
    assert guest.kind is CardKind.GUEST and guest.vehicle is None, guest
    first_vehicle = await vehicle("59F123456")
    assert (first_vehicle.owner_name, first_vehicle.owner_ref, first_vehicle.vehicle_class) == (
        None, None, VehicleClass.MOTORBIKE
    ), first_vehicle

    # A guest card can be registered in place; moving a tag clears the old owner.
    again = await as_operator(
        cards.register_card, "REG0001", registration("59F123456", owner_name="Trần Thị Bình")
    )
    assert again.vehicle.owner_name == "Trần Thị Bình", again
    await as_operator(
        cards.register_card, "REG0001", registration("59F555555", owner_name="Lê Minh Châu")
    )
    assert (await vehicle("59F123456")).owner_name is None

    # Filters: kind, and q over UID, plate and owner.
    async with WorkerSessionLocal() as db:
        db.add(Card(uid="0401B7C1"))
        await db.commit()
    assert await listed(kind=CardKind.REGISTERED) == ["REG0001", "REG0002"]
    assert await listed(kind=CardKind.GUEST) == ["0401B7C1"]
    assert await listed(q="Minh Châu") == ["REG0001"]
    assert await listed(q="59K7-654") == ["REG0002"]
    assert await listed(q="0401") == ["0401B7C1"]

    # The vehicle registry shows the owner and the tag.
    async with WorkerSessionLocal() as db:
        operator = await db.get(User, OPERATOR_ID)
        page = await vehicles.list_vehicles(db, operator, q="59F555555", page=1, page_size=50)
    assert (page.items[0].registered_card_uid, page.items[0].owner_name) == (
        "REG0001", "Lê Minh Châu"
    ), page.items

    # The database refuses what the rules refuse, without the API in the way.
    for bad in (
        Card(uid="BAD0001", kind=CardKind.REGISTERED),
        Card(uid="BAD0002", kind=CardKind.REGISTERED, vehicle_id=second.vehicle.id),
    ):
        async with WorkerSessionLocal() as db:
            db.add(bad)
            try:
                await db.commit()
            except IntegrityError:
                await db.rollback()
            else:
                raise AssertionError(f"{bad.uid} was stored")

    print("CARDS OK")


asyncio.run(main())
