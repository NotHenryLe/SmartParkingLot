"""The public board endpoint - FR-9.1, FR-9.7.

Unauthenticated, and deliberately unable to leak. It reads the availability
snapshot and the static lot plan, and nothing else: there is no code path from
here to sessions, vehicles, plates or cards, which is a stronger guarantee than
remembering to strip fields on the way out.
"""

from fastapi import APIRouter
from sp_schemas.api import LotPlan, PublicAvailability

from ..services import availability, lot_plan
from .deps import DbSession

router = APIRouter(prefix="/api/public", tags=["public"])


@router.get("/availability", response_model=PublicAvailability)
async def get_availability(session: DbSession) -> dict:
    """Counts and slot states. Never a plate, a card or a session id.

    UNKNOWN slots are reported separately and are not folded into free - the
    board must not invite a driver into a space the system cannot see.
    """
    return await availability.current(session)


@router.get("/lot-plan", response_model=LotPlan)
async def get_lot_plan(session: DbSession) -> LotPlan:
    """Static geometry for the board: bays, zone labels, gates and roads.

    No slot state - the board joins that from the public WebSocket by slot
    code - and nothing that identifies a vehicle, a card or a node.
    """
    return await lot_plan.load_lot_plan(session)
