"""Shared dependencies: the current user, role gates, the audit helper, and the node check."""

import logging
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sp_schemas.enums import UserRole
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.security import TOKEN_TYPE_ACCESS, decode_token, role_allows
from ..db import get_session
from ..models import AuditLog, Node, User

log = logging.getLogger(__name__)

bearer = HTTPBearer(auto_error=False)

DbSession = Annotated[AsyncSession, Depends(get_session)]


async def current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    session: DbSession,
) -> User:
    if credentials is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    claims = decode_token(credentials.credentials, TOKEN_TYPE_ACCESS)
    if claims is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token")

    user = await session.get(User, int(claims["sub"]))
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User inactive or unknown")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def require_role(required: UserRole):
    """Route guard. FR-8.10: a viewer cannot open a barrier.

    The frontend also hides the control, but hiding a button is decoration -
    this is the check that actually holds.
    """

    async def _guard(user: CurrentUser) -> User:
        if not role_allows(user.role, required):
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                f"Role '{user.role}' is not permitted this action; '{required}' required",
            )
        return user

    return _guard


RequireOperator = Annotated[User, Depends(require_role(UserRole.OPERATOR))]
RequireAdmin = Annotated[User, Depends(require_role(UserRole.ADMIN))]


async def audit(
    session: AsyncSession,
    user: User | None,
    action: str,
    entity: str | None = None,
    entity_id: str | None = None,
    detail: dict | None = None,
    request: Request | None = None,
) -> None:
    """FR-8.11. Called by every privileged handler; the row is committed with the
    change it describes, so an audit entry cannot outlive a rolled-back action.
    """
    ip = None
    if request is not None:
        ip = request.headers.get("x-forwarded-for", "").split(",")[0].strip() or (
            request.client.host if request.client else None
        )
    session.add(
        AuditLog(
            user_id=user.id if user else None,
            action=action,
            entity=entity,
            entity_id=str(entity_id) if entity_id is not None else None,
            detail=detail,
            ip=ip,
        )
    )
    log.info(
        "audit",
        extra={
            "action": action,
            "entity": entity,
            "entity_id": str(entity_id) if entity_id is not None else None,
            "actor": user.username if user else None,
        },
    )


async def require_node(session: AsyncSession, node_id: str | None) -> None:
    """404 unless node_id is None or names a node: a zone or a slot may point
    only at a node that exists (spec 2026-09-26 section 5.1). Checked before the
    write, so the answer names what is missing rather than a constraint."""
    if node_id is not None and await session.get(Node, node_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Node {node_id} not found")
