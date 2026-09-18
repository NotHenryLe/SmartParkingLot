"""Admin live event stream - FR-8.1, NFR-3.

Every ingested event that a dashboard cares about, fanned out from Redis. The
token arrives as a query parameter because the browser WebSocket API cannot set
an Authorization header; it is verified before the socket is accepted, so an
unauthenticated client never reaches the pump.

uvicorn logs the handshake with its query string, so core.logging.RedactTokens
blanks the value before it is written. Anything else that logs request URLs,
such as a reverse proxy put in front later, needs the same treatment.
"""

import asyncio
import logging

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect, status

from ..core import bus
from ..core.security import TOKEN_TYPE_ACCESS, decode_token
from ..db import WorkerSessionLocal
from ..models import User
from ..services import availability

log = logging.getLogger(__name__)

router = APIRouter()

HEARTBEAT_S = 25.0


@router.websocket("/ws/admin")
async def admin_socket(websocket: WebSocket, token: str = Query(...)) -> None:
    claims = decode_token(token, TOKEN_TYPE_ACCESS)
    if claims is None:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Invalid token")
        return

    async with WorkerSessionLocal() as session:
        user = await session.get(User, int(claims["sub"]))
        if user is None or not user.is_active:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Unknown user")
            return
        await websocket.accept()
        await websocket.send_json(
            {"type": "availability", "data": await availability.current(session)}
        )

    async def pump() -> None:
        async for payload in bus.subscribe(bus.CH_ADMIN):
            await websocket.send_json(payload)

    async def heartbeat() -> None:
        while True:
            await asyncio.sleep(HEARTBEAT_S)
            await websocket.send_json({"type": "ping"})

    tasks = [asyncio.create_task(pump()), asyncio.create_task(heartbeat())]
    try:
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_EXCEPTION)
        for task in pending:
            task.cancel()
        for task in done:
            task.result()
    except WebSocketDisconnect:
        pass
    except Exception:
        log.debug("admin socket closed", exc_info=True)
    finally:
        for task in tasks:
            task.cancel()
