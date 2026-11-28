"""Manual barrier override - FR-1.4, FR-8.10.

Both handlers require the operator role. A viewer gets a 403 here even though
the dashboard also hides the button, because hiding a control is presentation
and this is the check that holds.
"""

from datetime import UTC, datetime

from fastapi import APIRouter, Request
from sp_schemas.api import GateActionRequest, GateActionResult
from sp_schemas.enums import Direction, GateAction
from sqlalchemy import select

from ...models import GateStatusRow, Node
from ...services.session_engine import send_gate_command
from ..deps import CurrentUser, DbSession, RequireOperator, audit

router = APIRouter(prefix="/api/v1/gates", tags=["gates"])


def _direction(config: dict | None) -> str | None:
    try:
        return Direction((config or {}).get("direction")).value
    except ValueError:
        return None


@router.get("", response_model=list[dict])
async def list_gates(session: DbSession, user: CurrentUser) -> list[dict]:
    # A retired gate leaves the gate strip (spec 2026-10-01 section 4). A row
    # whose gate has no node at all stays: nothing retired it.
    rows = (
        await session.execute(
            select(GateStatusRow, Node.config)
            .outerjoin(Node, Node.id == GateStatusRow.gate_id)
            .where(Node.retired_at.is_(None))
            .order_by(GateStatusRow.gate_id)
        )
    ).all()
    return [
        {
            "gate_id": row.gate_id,
            # From the node's config, as send-to-gate reads it; null when none is configured.
            "direction": _direction(config),
            "online": row.online,
            "barrier": str(row.barrier) if row.barrier else None,
            "last_action": row.last_action,
            "last_reason": row.last_reason,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        }
        for row, config in rows
    ]


@router.post("/{gate_id}/open", response_model=GateActionResult)
async def open_gate(
    gate_id: str,
    body: GateActionRequest,
    session: DbSession,
    user: RequireOperator,
    request: Request,
) -> GateActionResult:
    published = await send_gate_command(gate_id, GateAction.OPEN, f"manual: {body.reason}")
    await audit(
        session, user, "gate.open", "gate", gate_id,
        {"reason": body.reason, "auto_close_s": body.auto_close_s}, request,
    )
    await session.commit()
    return GateActionResult(
        gate_id=gate_id,
        action="open",
        published=published is not False,
        ts=datetime.now(UTC),
    )


@router.post("/{gate_id}/close", response_model=GateActionResult)
async def close_gate(
    gate_id: str,
    body: GateActionRequest,
    session: DbSession,
    user: RequireOperator,
    request: Request,
) -> GateActionResult:
    published = await send_gate_command(gate_id, GateAction.CLOSE, f"manual: {body.reason}")
    await audit(session, user, "gate.close", "gate", gate_id, {"reason": body.reason}, request)
    await session.commit()
    return GateActionResult(
        gate_id=gate_id,
        action="close",
        published=published is not False,
        ts=datetime.now(UTC),
    )
