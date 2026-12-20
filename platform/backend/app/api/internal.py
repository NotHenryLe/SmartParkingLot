"""Endpoints for the platform's own services, not for browsers - spec 2026-09-18.

Kept out of the OpenAPI document (include_in_schema=False): the frontend's
api.d.ts is generated from it, and nothing here is part of that contract. A
route here authenticates its caller with a service token, never a user's JWT.
"""

import hmac
import logging
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel
from sp_schemas.api import GroundTruthIn, Message
from sp_schemas.enums import ExitVerdict
from sp_schemas.recognition import SimReleaseIn
from sqlalchemy import select

from ..config import settings
from ..models import ParkingSession
from ..services import session_engine
from .deps import DbSession, audit, bearer
from .v1.evaluation import record_ground_truth

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/internal", tags=["internal"], include_in_schema=False)

#: slot_events.node_id of a simulator's ground truth; an operator's is user:<name>.
SIM_GROUND_TRUTH_NODE = "simulator"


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


class SimReleaseOut(BaseModel):
    session_id: int


@router.post(
    "/sim/release", response_model=SimReleaseOut, dependencies=[Depends(require_sim_token)]
)
async def release_sim_session(body: SimReleaseIn, session: DbSession) -> SimReleaseOut:
    """A simulator releases its own held vehicle (R11): the simulated session this card has at
    this exit gate. The newest one is locked whatever its status, so a release that lost a race
    with an operator's finds it closed and answers 409, not 404. It cannot open for a vehicle an
    operator marked wrong (spec 2026-12-23 section 14)."""
    ps = (
        await session.execute(
            select(ParkingSession)
            .where(
                ParkingSession.card_uid == body.card_uid,
                ParkingSession.sim.is_(True),
                ParkingSession.exit_gate == body.gate_id,
            )
            .order_by(ParkingSession.id.desc())
            .limit(1)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalars().first()
    if ps is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No simulated session at that gate")
    if not session_engine.is_held(ps):
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Session is not held")
    if ps.exit_verdict is ExitVerdict.WRONG_VEHICLE:
        await session.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "An operator marked this as the wrong vehicle"
        )
    # Added first so it commits with the release, as sim/reset's audit row does.
    await audit(
        session, None, "sim.release", "session", ps.id,
        {"gate_id": body.gate_id, "card_uid": body.card_uid},
    )
    await session_engine.release(
        session, ps, user=None, by_sim=True, note=None, plate_out=None, at=datetime.now(UTC)
    )
    return SimReleaseOut(session_id=ps.id)


@router.post(
    "/sim/ground_truth",
    response_model=Message,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_sim_token)],
)
async def post_sim_ground_truth(body: GroundTruthIn, session: DbSession) -> Message:
    """A simulator asserting what is really in a bay (FR-10.1, doc 05 section 4).

    Stored like an operator's ground truth, with sim=true: the flag comes from
    the token, so the simulator's truth stays out of the comparison study unless
    include_sim=true asks for it, and no operator's annotation can be marked
    simulated (their route is POST /api/v1/evaluation/ground_truth, which never
    does). Not audited, unlike sim/reset and sim/release: it changes no session,
    it arrives at one row per bay change like a sensor's, and its row names its
    writer in node_id.
    """
    slot, ts = await record_ground_truth(
        session, body, node_id=SIM_GROUND_TRUTH_NODE, sim=True
    )
    await session.commit()
    return Message(detail=f"Simulated ground truth recorded for {slot.code} at {ts.isoformat()}")
