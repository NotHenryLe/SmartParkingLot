"""Device inventory and health - FR-7.6, FR-8.6."""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException, Query, Request, status
from sp_schemas.api import Message, NodeCreate, NodeHealthPoint, NodeOut
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ...models import Node, NodeHealthRow
from ...services import node_lifecycle
from ...services.config_push import send_node_command
from ..deps import CurrentUser, DbSession, RequireAdmin, RequireOperator, audit

router = APIRouter(prefix="/api/v1/nodes", tags=["nodes"])


def _to_out(node: Node, latest: NodeHealthRow | None) -> NodeOut:
    out = NodeOut.model_validate(node)
    if node.last_seen:
        seen = node.last_seen
        if seen.tzinfo is None:
            seen = seen.replace(tzinfo=UTC)
        out.age_s = (datetime.now(UTC) - seen).total_seconds()
    if latest is not None:
        out.cpu_pct = latest.cpu_pct
        out.mem_pct = latest.mem_pct
        out.temp_c = latest.temp_c
        out.rssi = latest.rssi
    return out


@router.get("", response_model=list[NodeOut])
async def list_nodes(
    session: DbSession,
    user: CurrentUser,
    include_retired: bool = Query(default=False, description="Also list retired nodes, last."),
) -> list[NodeOut]:
    """Offline nodes first - they are the ones needing attention (doc 06 s7.6) -
    then the ones not seen yet, then the online ones. Retired nodes only on
    request, after the rest (spec 2026-10-01 sections 2.1 and 4)."""
    query = select(Node).order_by(Node.id)
    if not include_retired:
        query = query.where(Node.retired_at.is_(None))
    nodes = (await session.execute(query)).scalars().all()

    latest: dict[str, NodeHealthRow] = {}
    if nodes:
        recent = (
            await session.execute(
                select(NodeHealthRow)
                .where(NodeHealthRow.ts >= datetime.now(UTC) - timedelta(minutes=10))
                .order_by(NodeHealthRow.ts.desc())
            )
        ).scalars().all()
        for row in recent:
            latest.setdefault(row.node_id, row)

    out = [_to_out(node, latest.get(node.id)) for node in nodes]
    out.sort(key=node_lifecycle.sort_key)
    return out


@router.post("", response_model=NodeOut, status_code=status.HTTP_201_CREATED)
async def create_node(
    body: NodeCreate, session: DbSession, user: RequireOperator, request: Request
) -> NodeOut:
    existing = await session.get(Node, body.id)
    if existing is not None:
        # A retired id is not free: its row and history stay (spec 2026-10-01
        # section 2.1).
        detail = (
            f"Node {body.id} exists and is retired. Restore it instead."
            if existing.retired_at is not None
            else f"Node {body.id} already exists"
        )
        raise HTTPException(status.HTTP_409_CONFLICT, detail)
    node = Node(id=body.id, kind=body.kind, label=body.label)
    session.add(node)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, f"Node {body.id} already exists") from None
    await audit(session, user, "node.create", "node", node.id, body.model_dump(), request)
    await session.commit()
    return _to_out(node, None)


@router.get("/{node_id}/health", response_model=list[NodeHealthPoint])
async def node_health(
    node_id: str,
    session: DbSession,
    user: CurrentUser,
    hours: int = Query(default=24, ge=1, le=720),
) -> list[NodeHealthPoint]:
    since = datetime.now(UTC) - timedelta(hours=hours)
    rows = (
        await session.execute(
            select(NodeHealthRow)
            .where(NodeHealthRow.node_id == node_id, NodeHealthRow.ts >= since)
            .order_by(NodeHealthRow.ts.asc())
        )
    ).scalars().all()
    return [NodeHealthPoint.model_validate(row) for row in rows]


@router.post("/{node_id}/restart", response_model=Message)
async def restart_node(
    node_id: str, session: DbSession, user: RequireOperator, request: Request
) -> Message:
    node = await session.get(Node, node_id)
    if node is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Node not found")

    published = await send_node_command(node_id, "restart", f"requested by {user.username}")
    await audit(session, user, "node.restart", "node", node_id, {"published": published}, request)
    await session.commit()
    if not published:
        # An offline node cannot be restarted over MQTT. Say that, rather than
        # returning success for a command nobody received.
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Command not published: the broker connection is down or the node is offline",
        )
    return Message(detail=f"Restart command sent to {node_id}")


async def _locked_node(session: DbSession, node_id: str) -> Node:
    """The node row FOR UPDATE, or 404 (spec 2026-10-01 section 8)."""
    node = (
        await session.execute(
            select(Node)
            .where(Node.id == node_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalars().first()
    if node is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Node {node_id} not found")
    return node


@router.post("/{node_id}/retire", response_model=NodeOut)
async def retire_node(
    node_id: str, session: DbSession, user: RequireAdmin, request: Request
) -> NodeOut:
    """Retire a node no zone and no active slot uses - spec 2026-10-01 section
    2.1. Its row and history stay; it leaves the node list, the offline counts
    and the sweep. Admin only: retiring silences the node's monitoring.

    The row is locked before its users are counted (section 8). A zone or slot
    route naming the node holds it FOR SHARE, so it either commits first and is
    counted here, or waits and then sees the retirement.
    """
    node = await _locked_node(session, node_id)
    if node.retired_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Node {node_id} is already retired")
    users = node_lifecycle.describe_users(*await node_lifecycle.users_of(session, node_id))
    if users is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, node_lifecycle.in_use_message(node_id, users)
        )
    now = datetime.now(UTC)
    node.retired_at, node.online = now, False
    await audit(session, user, "node.retire", "node", node_id, None, request)
    await session.commit()
    await node_lifecycle.announce(node_id, now)
    return _to_out(node, None)


@router.post("/{node_id}/restore", response_model=NodeOut)
async def restore_node(
    node_id: str, session: DbSession, user: RequireAdmin, request: Request
) -> NodeOut:
    """Bring a retired node back - spec 2026-10-01 section 2.1. It stays
    offline until its next live heartbeat."""
    node = await _locked_node(session, node_id)
    if node.retired_at is None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Node {node_id} is not retired")
    node.retired_at = None
    await audit(session, user, "node.restore", "node", node_id, None, request)
    await session.commit()
    await node_lifecycle.announce(node_id, datetime.now(UTC))
    return _to_out(node, None)
