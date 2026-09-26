"""Endpoints for the platform's own services, not for browsers - spec 2026-09-18.

Kept out of the OpenAPI document (include_in_schema=False): the frontend's
api.d.ts is generated from it, and nothing here is part of that contract. A
route here authenticates its caller with a service token, never a user's JWT.
"""

import hmac
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel

from ..config import settings
from ..services import session_engine
from .deps import DbSession, audit, bearer

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/internal", tags=["internal"], include_in_schema=False)


def require_sim_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> None:
    """Spec 2026-09-18 section 3.2: the simulator's shared token, and nothing else.

    With no SIM_CONTROL_TOKEN on this backend the route answers 404 (it is still
    registered, so a GET gets 405).
    Otherwise anything but that exact bearer token is a 401 - a user's JWT
    included, an admin's too: operators close a session with
    PATCH /api/v1/sessions/{id}. Compared in constant time.
    """
    expected = settings.sim_control_token
    if not expected:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    given = credentials.credentials if credentials is not None else ""
    if not hmac.compare_digest(given.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Invalid simulator token",
            headers={"WWW-Authenticate": "Bearer"},
        )


class SimResetOut(BaseModel):
    closed: int
    abandoned: int
    failed: int


@router.post(
    "/sim/reset", response_model=SimResetOut, dependencies=[Depends(require_sim_token)]
)
async def reset_sim_sessions(session: DbSession, request: Request) -> SimResetOut:
    """Retire every simulated session a previous simulator run left behind (spec
    2026-09-18 section 3.3). The mock calls this once at startup, before its
    first journey; a second call finds nothing and returns zeros.

    The sim.reset audit row goes into the reset's first commit, before any
    session closes, so it cannot go missing (spec 2026-09-26 section 4.2).
    """

    async def audit_step(detail: dict) -> None:
        await audit(session, None, "sim.reset", "session", None, detail, request)

    counts = await session_engine.retire_sim_sessions(session, audit_step)
    detail = counts._asdict()
    log.info("simulated sessions retired", extra=detail)
    return SimResetOut(**detail)
