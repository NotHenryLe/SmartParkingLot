"""Session-to-slot soft link - doc 01 sections 4.3 item 8 and 5.3.

This is a temporal heuristic, not a measurement, and the report should say so.
When a slot fills, the system asks which car recently drove in and assumes it is
that one. With a 10 m approach and one entry gate that assumption is usually
right; with two cars entering together it is a guess, which is exactly why the
link carries a confidence and an ambiguous case is flagged rather than hidden.

    exactly one candidate  -> link, confidence = high
    more than one          -> link the earliest, confidence = low, raise alert
    none                   -> leave unlinked (a re-park by a car already inside)
"""

import logging
from datetime import datetime, timedelta, timezone

from sp_schemas.enums import (
    AlertKind,
    AlertSeverity,
    LinkConfidence,
    SessionStatus,
    SlotState,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..models import ParkingSession, Slot, SlotStateRow
from .alerts import raise_alert

log = logging.getLogger(__name__)

CLOSED_STATES = (SessionStatus.CLOSED, SessionStatus.FORCE_CLOSED)


async def on_slot_occupied(session: AsyncSession, slot: Slot, at: datetime) -> int | None:
    """A slot went FREE -> OCCUPIED. Attribute it to a session if we can."""
    # Whatever was linked here before is demonstrably not here now: the slot was
    # free a moment ago and has just been filled. on_slot_freed deliberately
    # keeps the link of a session that is still open, because doc 01 section 5.3
    # reads that as "the car merely moved" - but once someone else takes the
    # space, holding both links would put two vehicles in one slot.
    stale = (
        await session.execute(
            select(ParkingSession).where(
                ParkingSession.slot_id == slot.id,
                ParkingSession.status.notin_(CLOSED_STATES),
            )
        )
    ).scalars().all()
    for previous in stale:
        previous.slot_id = None
        previous.link_confidence = None
        log.info(
            "released stale slot link, the space was filled by another vehicle",
            extra={"session_id": previous.id, "slot": slot.code},
        )

    newest = at - timedelta(seconds=settings.link_window_min_s)
    oldest = at - timedelta(seconds=settings.link_window_max_s)

    candidates = (
        await session.execute(
            select(ParkingSession)
            .where(
                ParkingSession.status == SessionStatus.OPEN,
                ParkingSession.slot_id.is_(None),
                ParkingSession.entry_ts <= newest,
                ParkingSession.entry_ts >= oldest,
            )
            .order_by(ParkingSession.entry_ts.asc())
        )
    ).scalars().all()

    if not candidates:
        log.debug("slot occupied with no candidate session", extra={"slot": slot.code})
        return None

    chosen = candidates[0]
    chosen.slot_id = slot.id
    if len(candidates) == 1:
        chosen.link_confidence = LinkConfidence.HIGH
    else:
        chosen.link_confidence = LinkConfidence.LOW
        await raise_alert(
            session,
            AlertKind.LINK_AMBIGUOUS,
            AlertSeverity.INFO,
            f"Slot {slot.code} filled with {len(candidates)} sessions in the "
            f"{settings.link_window_min_s}-{settings.link_window_max_s} s window; "
            f"linked the earliest (session {chosen.id}) with low confidence",
            "slot",
            slot.code,
        )
    log.info(
        "session linked to slot",
        extra={
            "session_id": chosen.id,
            "slot": slot.code,
            "confidence": str(chosen.link_confidence),
            "candidates": len(candidates),
        },
    )
    return chosen.id


async def on_slot_freed(session: AsyncSession, slot: Slot, at: datetime) -> None:
    """A slot went OCCUPIED -> FREE.

    The link is cleared only if the session it points at has already closed. If
    the session is still open the car merely moved within the lot, and dropping
    the link would lose information rather than correct it (doc 01 section 5.3).
    """
    linked = (
        await session.execute(
            select(ParkingSession).where(ParkingSession.slot_id == slot.id)
        )
    ).scalars().all()
    for ps in linked:
        if ps.status in CLOSED_STATES:
            ps.slot_id = None
            ps.link_confidence = None


async def on_session_closed(session: AsyncSession, ps: ParkingSession) -> None:
    """The other half of the rule: a session that closes within the grace window
    of its slot being freed releases the link.
    """
    if ps.slot_id is None:
        return
    state = await session.get(SlotStateRow, ps.slot_id)
    if state is None or state.state != SlotState.FREE:
        return
    updated = state.updated_at
    if updated is not None and updated.tzinfo is None:
        updated = updated.replace(tzinfo=timezone.utc)
    freed_ago = (datetime.now(timezone.utc) - updated).total_seconds() if updated else None
    if freed_ago is not None and freed_ago <= settings.unlink_grace_s:
        ps.slot_id = None
        ps.link_confidence = None
