"""RFID cards and registered tags - FR-2.3, spec 2026-09-17 section 4.2."""

from fastapi import APIRouter, HTTPException, Query, Request, status
from sp_schemas.api import CardCreate, CardOut, CardPatch, CardRegistration, Page
from sp_schemas.enums import CardKind, CardStatus
from sp_schemas.plate import normalise_plate
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from ...models import Card, Vehicle
from ...services import cards as card_rules
from ..deps import CurrentUser, DbSession, RequireOperator, audit

router = APIRouter(prefix="/api/v1/cards", tags=["cards"])


async def _card_or_404(session: DbSession, uid: str) -> Card:
    card = await session.get(Card, uid.upper())
    if card is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Card not found")
    return card


@router.get("", response_model=Page[CardOut])
async def list_cards(
    session: DbSession,
    user: CurrentUser,
    status_filter: CardStatus | None = Query(default=None, alias="status"),
    kind: CardKind | None = None,
    q: str | None = Query(default=None, description="A UID, plate or owner substring"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=1, le=500),
) -> Page[CardOut]:
    filters = []
    if status_filter:
        filters.append(Card.status == status_filter)
    if kind:
        filters.append(Card.kind == kind)
    if q:
        needle = q.strip()
        # Plates are stored normalised, so "59F1-234.56" and "59f123456" match alike.
        plate = normalise_plate(needle) or needle.upper()
        filters.append(
            or_(
                Card.uid.ilike(f"%{needle}%"),
                Vehicle.plate_norm.ilike(f"%{plate}%"),
                Vehicle.owner_name.ilike(f"%{needle}%"),
                Vehicle.owner_ref.ilike(f"%{needle}%"),
            )
        )

    matching = (
        select(Card).join(Vehicle, Vehicle.id == Card.vehicle_id, isouter=True).where(*filters)
    )
    total = (
        await session.execute(select(func.count()).select_from(matching.subquery()))
    ).scalar_one()
    cards = (
        await session.execute(
            # Registered tags first: there are few, and they are the ones managed.
            matching.order_by(Card.kind.desc(), Card.uid)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()
    items = await card_rules.card_outs(session, list(cards))
    return Page[CardOut](items=items, total=total, page=page, page_size=page_size)


@router.post("", response_model=CardOut, status_code=status.HTTP_201_CREATED)
async def create_card(
    body: CardCreate, session: DbSession, user: RequireOperator, request: Request
) -> CardOut:
    """Issue a guest card, or a registered tag when the body has a registration."""
    uid = body.uid.upper()
    card = Card(uid=uid, label=body.label)
    session.add(card)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, f"Card {uid} already exists") from None
    if body.registration is not None:
        try:
            await card_rules.register(session, card, body.registration)
        except card_rules.CardRuleError as exc:
            await session.rollback()
            raise HTTPException(exc.status_code, exc.message) from exc
    await audit(session, user, "card.create", "card", uid, body.model_dump(mode="json"), request)
    await session.commit()
    return (await card_rules.card_outs(session, [card]))[0]


@router.patch("/{uid}", response_model=CardOut)
async def patch_card(
    uid: str,
    body: CardPatch,
    session: DbSession,
    user: RequireOperator,
    request: Request,
) -> CardOut:
    """Block, unblock or mark a card lost.

    A blocked card is refused at entry by the session engine, so this is the
    control that actually takes a lost card out of circulation (FR-2.3).
    """
    card = await _card_or_404(session, uid)
    changes = body.model_dump(exclude_unset=True)
    if body.status is not None and body.status is not CardStatus.BLOCKED:
        card.blocked_reason = None
    for key, value in changes.items():
        setattr(card, key, value)

    await audit(session, user, "card.patch", "card", card.uid, changes, request)
    await session.commit()
    return (await card_rules.card_outs(session, [card]))[0]


@router.put("/{uid}/registration", response_model=CardOut)
async def register_card(
    uid: str,
    body: CardRegistration,
    session: DbSession,
    user: RequireOperator,
    request: Request,
) -> CardOut:
    """Bind a tag to a vehicle, or move it to another one. A guest card becomes a
    registered tag."""
    card = await _card_or_404(session, uid)
    try:
        await card_rules.register(session, card, body)
    except card_rules.CardRuleError as exc:
        await session.rollback()
        raise HTTPException(exc.status_code, exc.message) from exc
    await audit(
        session, user, "card.register", "card", card.uid, body.model_dump(mode="json"), request
    )
    await session.commit()
    return (await card_rules.card_outs(session, [card]))[0]


@router.delete("/{uid}/registration", response_model=CardOut)
async def unregister_card(
    uid: str,
    session: DbSession,
    user: RequireOperator,
    request: Request,
) -> CardOut:
    """Turn a registered tag back into a guest card. The vehicle keeps its class
    and loses its owner fields."""
    card = await _card_or_404(session, uid)
    try:
        await card_rules.unregister(session, card)
    except card_rules.CardRuleError as exc:
        await session.rollback()
        raise HTTPException(exc.status_code, exc.message) from exc
    await audit(session, user, "card.unregister", "card", card.uid, None, request)
    await session.commit()
    return (await card_rules.card_outs(session, [card]))[0]
