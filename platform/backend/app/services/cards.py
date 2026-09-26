"""Issuing cards and registering tags - spec 2026-09-17 sections 3.3 and 4.2.

The rules live here, not in the routes, so a scenario script can run them against
a real database. Every refusal is a CardRuleError carrying the HTTP status the
API answers with. Nothing is committed here: the route commits, and a refused
change rolls back with its request.
"""

from datetime import UTC, datetime

from sp_schemas.api import CardOut, CardRegistration, CardVehicle
from sp_schemas.enums import CardKind, SessionStatus
from sp_schemas.plate import format_plate, is_valid_plate, normalise_plate
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Card, ParkingSession, Vehicle


class CardRuleError(Exception):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


async def open_session_id(session: AsyncSession, uid: str) -> int | None:
    return (
        await session.execute(
            select(ParkingSession.id).where(
                ParkingSession.card_uid == uid, ParkingSession.status == SessionStatus.OPEN
            )
        )
    ).scalars().first()


async def _refuse_while_inside(session: AsyncSession, card: Card) -> None:
    """A tag's binding cannot change mid-session, so the exit check never compares
    against a vehicle bound after the entry (spec section 3.3)."""
    session_id = await open_session_id(session, card.uid)
    if session_id is not None:
        raise CardRuleError(
            409,
            f"Card {card.uid} is inside the lot on session {session_id}. "
            "Change its registration after that session closes.",
        )


async def _clear_owner(session: AsyncSession, vehicle_id: int) -> None:
    vehicle = await session.get(Vehicle, vehicle_id)
    if vehicle is not None:
        vehicle.owner_name = None
        vehicle.owner_ref = None


async def registered_vehicle(session: AsyncSession, registration: CardRegistration) -> Vehicle:
    """The vehicle a registration names, found by normalised plate or created.
    Its class and owner fields are set from the registration.

    The row is made with INSERT ... ON CONFLICT DO NOTHING and then read, so two
    registrations naming one new plate at the same moment end on the same row
    (spec 2026-09-26 section 5.1), where a read-then-insert raced them to a 500.
    """
    plate = normalise_plate(registration.plate)
    if not is_valid_plate(plate):
        raise CardRuleError(422, f"{registration.plate} is not a valid Vietnamese plate.")
    now = datetime.now(UTC)
    await session.execute(
        pg_insert(Vehicle.__table__)
        .values(plate_norm=plate, plate_text=format_plate(plate), first_seen=now, last_seen=now)
        .on_conflict_do_nothing(index_elements=["plate_norm"])
    )
    vehicle = (
        await session.execute(select(Vehicle).where(Vehicle.plate_norm == plate))
    ).scalars().one()
    vehicle.vehicle_class = registration.vehicle_class
    vehicle.owner_name = registration.owner_name
    vehicle.owner_ref = registration.owner_ref
    return vehicle


async def register(session: AsyncSession, card: Card, registration: CardRegistration) -> Vehicle:
    """Bind a card to a vehicle as a registered tag, or move a tag to another
    vehicle. A vehicle has at most one registered tag."""
    await _refuse_while_inside(session, card)
    previous = card.vehicle_id if card.kind is CardKind.REGISTERED else None
    vehicle = await registered_vehicle(session, registration)
    other = (
        await session.execute(
            select(Card.uid).where(
                Card.kind == CardKind.REGISTERED,
                Card.vehicle_id == vehicle.id,
                Card.uid != card.uid,
            )
        )
    ).scalars().first()
    if other is not None:
        raise CardRuleError(
            409,
            f"{format_plate(vehicle.plate_norm)} already has registered tag {other}. "
            "Unregister that tag first.",
        )
    if previous is not None and previous != vehicle.id:
        # The owner belonged to the registration, which has moved.
        await _clear_owner(session, previous)
    card.kind = CardKind.REGISTERED
    card.vehicle_id = vehicle.id
    return vehicle


async def unregister(session: AsyncSession, card: Card) -> None:
    """Turn a registered tag back into a guest card. The vehicle keeps its class
    and loses its owner fields."""
    await _refuse_while_inside(session, card)
    if card.kind is CardKind.REGISTERED and card.vehicle_id is not None:
        await _clear_owner(session, card.vehicle_id)
    card.kind = CardKind.GUEST
    card.vehicle_id = None


async def card_outs(session: AsyncSession, cards: list[Card]) -> list[CardOut]:
    """CardOut for each card: its open session, and a registered tag's vehicle."""
    uids = [card.uid for card in cards]
    open_sessions: dict[str, int] = {}
    if uids:
        rows = await session.execute(
            select(ParkingSession.card_uid, ParkingSession.id).where(
                ParkingSession.status == SessionStatus.OPEN, ParkingSession.card_uid.in_(uids)
            )
        )
        open_sessions = dict(rows.all())
    vehicle_ids = {card.vehicle_id for card in cards if card.vehicle_id is not None}
    vehicles: dict[int, Vehicle] = {}
    if vehicle_ids:
        rows = await session.execute(select(Vehicle).where(Vehicle.id.in_(vehicle_ids)))
        vehicles = {vehicle.id: vehicle for vehicle in rows.scalars()}

    outs = []
    for card in cards:
        out = CardOut.model_validate(card)
        out.open_session_id = open_sessions.get(card.uid)
        vehicle = vehicles.get(card.vehicle_id)
        if card.kind is CardKind.REGISTERED and vehicle is not None:
            out.vehicle = CardVehicle(
                id=vehicle.id,
                plate_text=format_plate(vehicle.plate_norm) or vehicle.plate_text,
                vehicle_class=vehicle.vehicle_class,
                owner_name=vehicle.owner_name,
                owner_ref=vehicle.owner_ref,
            )
        outs.append(out)
    return outs
