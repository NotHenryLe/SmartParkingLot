"""RFID card inventory - FR-2.3."""

from fastapi import APIRouter, HTTPException, Query, Request, status
from sp_schemas.api import CardCreate, CardOut, CardPatch, Page
from sp_schemas.enums import CardStatus, SessionStatus
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from ...models import Card, ParkingSession
from ..deps import CurrentUser, DbSession, RequireOperator, audit

router = APIRouter(prefix="/api/v1/cards", tags=["cards"])


@router.get("", response_model=Page[CardOut])
async def list_cards(
    session: DbSession,
    user: CurrentUser,
    status_filter: CardStatus | None = Query(default=None, alias="status"),
    q: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=1, le=500),
) -> Page[CardOut]:
    filters = []
    if status_filter:
        filters.append(Card.status == status_filter)
    if q:
        filters.append(Card.uid.ilike(f"%{q.upper()}%"))

    total = (
        await session.execute(select(func.count()).select_from(Card).where(*filters))
    ).scalar_one()
    cards = (
        await session.execute(
            select(Card)
            .where(*filters)
            .order_by(Card.uid)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()

    open_sessions = dict(
        (
            await session.execute(
                select(ParkingSession.card_uid, ParkingSession.id).where(
                    ParkingSession.status == SessionStatus.OPEN,
                    ParkingSession.card_uid.is_not(None),
                )
            )
        ).all()
    )

    items = []
    for card in cards:
        out = CardOut.model_validate(card)
        out.open_session_id = open_sessions.get(card.uid)
        items.append(out)
    return Page[CardOut](items=items, total=total, page=page, page_size=page_size)


@router.post("", response_model=CardOut, status_code=status.HTTP_201_CREATED)
async def create_card(
    body: CardCreate, session: DbSession, user: RequireOperator, request: Request
) -> CardOut:
    card = Card(uid=body.uid.upper(), label=body.label)
    session.add(card)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, f"Card {body.uid} already exists")
    await audit(session, user, "card.create", "card", card.uid, body.model_dump(), request)
    await session.commit()
    return CardOut.model_validate(card)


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
    card = await session.get(Card, uid.upper())
    if card is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Card not found")

    changes = body.model_dump(exclude_unset=True)
    if body.status is not None and body.status is not CardStatus.BLOCKED:
        card.blocked_reason = None
    for key, value in changes.items():
        setattr(card, key, value)

    await audit(session, user, "card.patch", "card", card.uid, changes, request)
    await session.commit()
    return CardOut.model_validate(card)
