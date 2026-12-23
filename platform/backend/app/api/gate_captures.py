"""The route a gate camera sends its photo to - plan 5b, spec 2026-12-23 section 5.1.

Internal, like the simulator's routes (api/internal.py): not in the OpenAPI document, and the
caller is a camera with its gate's own token, never a user.
"""

import asyncio
import hmac
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel
from sp_schemas.enums import Direction, NodeKind
from starlette.datastructures import FormData, UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import ClientDisconnect

from ..models import Node
from ..models.base import utcnow
from ..services import gate_capture, gate_taps, send_to_gate
from ..services.recognition_images import MAX_UPLOAD_BYTES, TOO_MANY_BYTES, UploadRejected
from ..services.session_rules import sends_images
from .deps import DbSession, bearer
from .errors import UNPROCESSABLE

router = APIRouter(prefix="/api/internal", tags=["internal"], include_in_schema=False)

#: An upload that takes longer is dropped, so a camera that loses its power halfway does not
#: hold its gate's photos and taps.
BODY_LIMIT_S = 10.0

#: What the form may add around the picture, before a body is refused by its declared length.
FORM_BYTES = 64 * 1024

UNUSABLE_FORM = "Send one image and an event_id"


def require_gate_token(
    gate_id: str,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> None:
    """The gate's own token, and nothing else: not another gate's, not a user's JWT. Without a
    GATE_CAPTURE_SECRET the route answers 404. Compared in constant time."""
    expected = gate_capture.gate_token(gate_id)
    if expected is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    given = credentials.credentials if credentials is not None else ""
    if not hmac.compare_digest(given.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Invalid gate token",
            headers={"WWW-Authenticate": "Bearer"},
        )


class GateCaptureOut(BaseModel):
    event_id: UUID
    session_id: int | None


@router.post(
    "/gates/{gate_id}/captures",
    response_model=GateCaptureOut,
    dependencies=[Depends(require_gate_token)],
)
async def take_gate_photo(gate_id: str, request: Request, session: DbSession) -> GateCaptureOut:
    """One photo, as multipart: ``image``, ``event_id`` and ``sim``. It takes the Request, not a
    File: FastAPI would read the whole body before the checks here."""
    gate = await session.get(Node, gate_id)
    if gate is None or gate.kind is not NodeKind.GATE or gate.retired_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Gate not found")
    if not sends_images(gate.config):
        # Its MQTT events still make sessions, so a photo would make a second one.
        raise HTTPException(status.HTTP_409_CONFLICT, "This gate is not set up to send photos")
    try:
        direction = Direction(gate.config.get("direction"))
    except ValueError:
        raise HTTPException(UNPROCESSABLE, "The gate has no direction configured") from None
    if await send_to_gate.simulator_driving(session, gate_id, utcnow()):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Stop the simulation before this gate sends photos"
        )
    if _declared_length(request) > MAX_UPLOAD_BYTES + FORM_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, TOO_MANY_BYTES)
    # Ends the transaction before the upload is waited for. The gate stays usable: a commit does
    # not expire it (db.SessionLocal), a rollback would.
    await session.commit()

    now = utcnow()
    async with gate_taps.capturing(gate_id):
        data, event_id, sim = await _read_photo(request)
        try:
            session_id = await gate_capture.take(
                session,
                gate=gate,
                direction=direction,
                data=data,
                event_id=event_id,
                sim=sim,
                now=now,
            )
        except UploadRejected as exc:
            raise HTTPException(exc.status, exc.detail) from None
        except gate_capture.EventIdTaken:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "This event_id was used at another gate"
            ) from None
    return GateCaptureOut(event_id=event_id, session_id=session_id)


def _declared_length(request: Request) -> int:
    """The body's Content-Length; 0 when there is none, or none that can be read."""
    try:
        return int(request.headers.get("content-length", ""))
    except ValueError:
        return 0


async def _read_photo(request: Request) -> tuple[bytes, UUID, bool]:
    """The picture, its event_id and its sim flag."""
    try:
        form = await asyncio.wait_for(request.form(max_files=1, max_fields=4), BODY_LIMIT_S)
    except TimeoutError:
        raise HTTPException(
            status.HTTP_408_REQUEST_TIMEOUT, "The photo took too long to arrive"
        ) from None
    except (StarletteHTTPException, ClientDisconnect, ValueError):
        # Starlette's 400 for a malformed form, a camera that went away (nobody reads the
        # answer), and text that its declared charset cannot decode.
        raise HTTPException(UNPROCESSABLE, UNUSABLE_FORM) from None
    try:
        return await _fields(form)
    finally:
        await form.close()


async def _fields(form: FormData) -> tuple[bytes, UUID, bool]:
    image, event_id, sim = form.get("image"), form.get("event_id"), form.get("sim", "false")
    if not isinstance(image, UploadFile) or not isinstance(event_id, str):
        raise HTTPException(UNPROCESSABLE, UNUSABLE_FORM)
    try:
        event_uuid = UUID(event_id)
    except ValueError:
        raise HTTPException(UNPROCESSABLE, UNUSABLE_FORM) from None
    if sim not in ("true", "false"):
        # A test client that misspells it must not make a real vehicle.
        raise HTTPException(UNPROCESSABLE, "sim must be true or false")
    # One byte past the limit is enough for `prepare` to refuse a larger file.
    return await image.read(MAX_UPLOAD_BYTES + 1), event_uuid, sim == "true"
