"""The boxes' side: one POST per report, over the LAN. A box's token is its name: it
opens the door for that box alone.

The declared length is judged before the body is read, so nobody can make the PC
take a large upload. A body within the cap is then read here, under a time limit,
before anything is answered: an answer sent while the box is still sending reaches
it as a connection reset. A stranger's body is thrown away as it arrives, never
parsed. Nothing that was sent is echoed back or logged."""

import asyncio
import hmac
import json
import logging
import re
import time
from collections.abc import Mapping

from fastapi import FastAPI, Request
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import FormData, UploadFile
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

from .pipeline import Occasionally, Pipeline, Report

log = logging.getLogger(__name__)

PATH = "/box/v1/report"
#: Where the doorman leaves the box's id for the app.
BOX = "box_id"
MAX_PHOTO_BYTES = 300_000
#: The photo, and room for the fields and the multipart boundaries.
MAX_BODY_BYTES = MAX_PHOTO_BYTES + 20_000
MAX_SAMPLES = 20
MAX_SAMPLES_TEXT = 500
MAX_FW_VERSION = 64
#: The longest a body may take to arrive. The box starts no write later than 3 s after
#: its headers (firmware/main/net.c), so as a rule it gives up on a slow upload first.
#: What it has by then handed to its own send buffer can still arrive later than this,
#: over a slow link or after a last write that stalls.
BODY_TIMEOUT_S = 4.0

#: A whole number, short enough to convert. No sign for counts.
_COUNT = re.compile(r"[0-9]{1,10}")
_SIGNED = re.compile(r"-?[0-9]{1,10}")


class _Log:
    """A wrong box would be refused every few seconds: each kind of trouble is
    logged once in a while."""

    def __init__(self) -> None:
        self._limits: dict[object, Occasionally] = {}

    def warning(self, kind: object, message: str, *args: object) -> None:
        if self._limits.setdefault(kind, Occasionally(time.monotonic)).due():
            log.warning(message, *args)

    def rejection(
        self, status: int, detail: str, sender: str, headers: dict | None = None
    ) -> JSONResponse:
        """`sender` is the box whose token it was, or the address it came from."""
        self.warning(
            (status, sender), "rejected a report of %s with %d: %s", sender, status, detail
        )
        return JSONResponse({"detail": detail}, status, headers=headers)


class _Dropped(Exception):
    """The sender went away in the middle of its body."""


async def _read(receive, keep: bool) -> bytes:
    """The whole body, or nothing of it unless `keep`."""
    body = bytearray()
    while True:
        message = await receive()
        if message["type"] == "http.disconnect":
            raise _Dropped
        if keep:
            body += message.get("body", b"")
        if not message.get("more_body", False):
            return bytes(body)


class _Doorman:
    """ASGI middleware: refuses what the headers give away, and hands the app a
    body that has already arrived, with the box it is from in scope[BOX]."""

    def __init__(self, app, tokens: Mapping[str, str], rejections: _Log) -> None:
        self._app = app
        self._tokens = [(box_id, token.encode()) for box_id, token in tokens.items()]
        self._log = rejections

    def _owner(self, token: bytes) -> str | None:
        """The box this token belongs to. Every token is compared, so that the time it
        takes says nothing."""
        owner = None
        for box_id, known in self._tokens:
            if hmac.compare_digest(token, known):
                owner = box_id
        return owner

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http" or scope["path"] != PATH:
            await self._app(scope, receive, send)
            return
        headers = dict(scope["headers"])
        length = headers.get(b"content-length", b"")
        if (
            b"transfer-encoding" in headers
            or not re.fullmatch(rb"[0-9]{1,9}", length)
            or int(length) > MAX_BODY_BYTES
        ):
            detail = f"a Content-Length of at most {MAX_BODY_BYTES} is required"
            await self._refuse(413, detail, scope, receive, send)
            return
        box_id = self._owner(headers.get(b"x-box-token", b""))
        known = box_id is not None
        try:
            body = await asyncio.wait_for(_read(receive, keep=known), BODY_TIMEOUT_S)
        except _Dropped:
            self._log.warning("dropped", "a sender dropped the connection during an upload")
            return
        except TimeoutError:
            body = None
        if not known:
            await self._refuse(401, "wrong or missing X-Box-Token", scope, receive, send)
        elif body is None:
            detail = f"the body did not arrive within {BODY_TIMEOUT_S:g} s"
            await self._refuse(408, detail, scope, receive, send, sender=box_id)
        else:
            await self._app(scope | {BOX: box_id}, _replay(body, receive), send)

    async def _refuse(
        self, status: int, detail: str, scope, receive, send, sender: str | None = None
    ) -> None:
        sender = sender or (scope.get("client") or ("an unknown address",))[0]
        # Some of the body may be unread, so the connection cannot be used again.
        response = self._log.rejection(status, detail, sender, headers={"connection": "close"})
        await response(scope, receive, send)


def _replay(body: bytes, receive):
    """A receive() that gives the body once, then whatever comes after it."""
    messages = [{"type": "http.request", "body": body, "more_body": False}]

    async def replay():
        return messages.pop() if messages else await receive()

    return replay


class _BadField(Exception):
    """Carries the field's name, never its value."""


def _text(form: FormData, name: str) -> str:
    value = form.get(name)
    if not isinstance(value, str):
        raise _BadField(name)
    return value


def _number(form: FormData, name: str, pattern: re.Pattern = _COUNT) -> int:
    value = _text(form, name)
    if not pattern.fullmatch(value):
        raise _BadField(name)
    return int(value)


def _samples(form: FormData) -> tuple[int | None, ...]:
    """A JSON list of 1 to MAX_SAMPLES whole millimetres, null for no echo."""
    text = _text(form, "samples_mm")
    try:
        samples = json.loads(text) if len(text) <= MAX_SAMPLES_TEXT else None
    except (ValueError, RecursionError):
        samples = None
    if (
        not isinstance(samples, list)
        or not 1 <= len(samples) <= MAX_SAMPLES
        # type(), because a bool is an int to isinstance().
        or not all(mm is None or type(mm) is int for mm in samples)
    ):
        raise _BadField("samples_mm")
    return tuple(samples)


async def _report(form: FormData, box_id: str) -> Report:
    mode = _text(form, "mode")
    if mode not in ("demo", "saver"):
        raise _BadField("mode")
    fw_version = _text(form, "fw_version")
    if not (0 < len(fw_version) <= MAX_FW_VERSION and fw_version.isprintable()):
        raise _BadField("fw_version")
    photo = form.get("photo")
    if photo is not None and not isinstance(photo, UploadFile):
        raise _BadField("photo")
    return Report(
        box_id=box_id,
        seq=_number(form, "seq"),
        mode=mode,
        samples_mm=_samples(form),
        battery_mv=_number(form, "battery_mv") if "battery_mv" in form else None,
        rssi=_number(form, "rssi", _SIGNED),
        uptime_s=_number(form, "uptime_s"),
        fw_version=fw_version,
        photo=None if photo is None else await photo.read(),
    )


def create_app(pipeline: Pipeline, tokens: Mapping[str, str]) -> FastAPI:
    """`tokens` has every box's, by its id."""
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    rejections = _Log()
    app.add_middleware(_Doorman, tokens=tokens, rejections=rejections)

    # The form is taken apart by hand: FastAPI's own validation errors repeat
    # what was sent.
    @app.post(PATH)
    async def report(request: Request):
        box_id = request.scope[BOX]
        try:
            async with request.form() as form:
                if _text(form, "box_id") != box_id:
                    return rejections.rejection(404, "its box_id is not this token's", box_id)
                received = await _report(form, box_id)
        except _BadField as bad:
            return rejections.rejection(422, f"bad or missing field: {bad}", box_id)
        except HTTPException:  # the parser's message is not passed on
            return rejections.rejection(400, "malformed multipart body", box_id)
        if received.photo is not None and len(received.photo) > MAX_PHOTO_BYTES:
            detail = f"a photo has at most {MAX_PHOTO_BYTES} bytes"
            return rejections.rejection(413, detail, box_id)
        try:
            # It runs the detector and writes files.
            return await run_in_threadpool(pipeline.handle, received)
        except Exception:
            log.exception("could not handle a report")
            return JSONResponse({"detail": "the bridge failed on this report"}, 500)

    return app
