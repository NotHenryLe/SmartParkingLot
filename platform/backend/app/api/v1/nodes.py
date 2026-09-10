"""Device inventory and health - FR-7.6, FR-8.6."""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Query, Request, status
from sp_schemas.api import Message, NodeCreate, NodeHealthPoint, NodeOut
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ...models import Node, NodeHealthRow
from ...services.config_push import send_node_command
from ..deps import CurrentUser, DbSession, RequireOperator, audit

router = APIRouter(prefix="/api/v1/nodes", tags=["nodes"])


def _to_out(node: Node, latest: NodeHealthRow | None) -> NodeOut:
    out = NodeOut.model_validate(node)
    if node.last_seen:
        seen = node.last_seen
        if seen.tzinfo is None:
            seen = seen.replace(tzinfo=timezone.utc)
        out.age_s = (datetime.now(timezone.utc) - seen).total_seconds()
    if latest is not None:
        out.cpu_pct = latest.cpu_pct
        out.mem_pct = latest.mem_pct
        out.temp_c = latest.temp_c
        out.rssi = latest.rssi
    return out


@router.get("", response_model=list[NodeOut])
async def list_nodes(session: DbSession, user: CurrentUser) -> list[NodeOut]:
    """Offline nodes first - they are the ones needing attention (doc 06 s7.6)."""
    nodes = (await session.execute(select(Node).order_by(Node.id))).scalars().all()

    latest: dict[str, NodeHealthRow] = {}
    if nodes:
        recent = (
            await session.execute(
                select(NodeHealthRow)
                .where(NodeHealthRow.ts >= datetime.now(timezone.utc) - timedelta(minutes=10))
                .order_by(NodeHealthRow.ts.desc())
            )
        ).scalars().all()
        for row in recent:
            latest.setdefault(row.node_id, row)

    out = [_to_out(node, latest.get(node.id)) for node in nodes]
    out.sort(key=lambda n: (n.online, n.id))
    return out


@router.post("", response_model=NodeOut, status_code=status.HTTP_201_CREATED)
async def create_node(
    body: NodeCreate, session: DbSession, user: RequireOperator, request: Request
) -> NodeOut:
    node = Node(id=body.id, kind=body.kind, label=body.label)
    session.add(node)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, f"Node {body.id} already exists")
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
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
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
