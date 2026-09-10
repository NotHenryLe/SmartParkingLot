"""Public availability WebSocket - FR-9.5.

Same payload as GET /api/public/availability, pushed on change. No auth, and
no path from here to anything identifying: the socket forwards the snapshot the
availability service publishes and cannot reach the session tables at all.
"""

import asyncio
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from ..core import bus
from ..db import WorkerSessionLocal
from ..services import availability

log = logging.getLogger(__name__)

router = APIRouter()

#: A keep-alive that also refreshes the freshness stamp, so a board left running
#: overnight greys out on its own rather than displaying a confident old number.
HEARTBEAT_S = 10.0


@router.websocket("/ws/public/availability")
async def availability_socket(websocket: WebSocket) -> None:
    await websocket.accept()

    # Send the current state immediately: a board that has just been switched on
    # must not show an empty screen until something happens to change.
    async with WorkerSessionLocal() as session:
        await websocket.send_json(await availability.current(session))

    async def pump() -> None:
        async for payload in bus.subscribe(bus.CH_BOARD):
            await websocket.send_json(payload)

    async def heartbeat() -> None:
        while True:
            await asyncio.sleep(HEARTBEAT_S)
            snapshot = await bus.get_snapshot()
            if snapshot is not None:
                snapshot["stale"] = availability._is_stale(snapshot.get("updated_at"))
                await websocket.send_json(snapshot)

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
        log.debug("board socket closed", exc_info=True)
    finally:
        for task in tasks:
            task.cancel()
