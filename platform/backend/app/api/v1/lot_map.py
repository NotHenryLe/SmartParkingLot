"""The admin lot plan - spec 2026-09-15 section 3.5."""

from fastapi import APIRouter
from sp_schemas.api import LotMap

from ...services import lot_plan
from ..deps import CurrentUser, DbSession
from .slots import _to_out

router = APIRouter(prefix="/api/v1/lot-map", tags=["lot-map"])


@router.get("", response_model=LotMap)
async def get_lot_map(session: DbSession, user: CurrentUser) -> LotMap:
    """Every active slot with its lot-plan polygon and per-source state, plus
    zones, gates and circulation: one request draws the whole admin plan."""
    zones, rows, gate_nodes, features = await lot_plan.load(session)
    return lot_plan.build_lot_map(
        zones, [_to_out(slot, state) for slot, state in rows], gate_nodes, features
    )
