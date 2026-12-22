"""The box's side: one POST per report, over the LAN.

The token and the declared length are judged before the body is read, so a
stranger cannot make the PC take a large upload. Nothing that was sent is echoed
back or logged."""

import hmac
import json
import logging
import re
import time

from fastapi import FastAPI, Request
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import FormData, UploadFile
from starlette.responses import JSONResponse

from .config import BridgeConfig
from .pipeline import Occasionally, Pipeline, Report

log = logging.getLogger(__name__)

PATH = "/box/v1/report"
MAX_PHOTO_BYTES = 300_000
#: The photo, and room for the fields and the multipart boundaries.
MAX_BODY_BYTES = MAX_PHOTO_BYTES + 20_000
MAX_SAMPLES = 20
MAX_SAMPLES_TEXT = 500
MAX_FW_VERSION = 64

#: A whole number, short enough to convert. No sign for counts.
_COUNT = re.compile(r"[0-9]{1,10}")
_SIGNED = re.compile(r"-?[0-9]{1,10}")


class _Rejections:
    """A wrong box would be refused every few seconds: each status is logged once
    in a while."""

    def __init__(self) -> None:
        self._limits: dict[int, Occasionally] = {}

    def response(self, status: int, detail: str, headers: dict | None = None) -> JSONResponse:
        if self._limits.setdefault(status, Occasionally(time.monotonic)).due():
            log.warning("rejected a report with %d: %s", status, detail)
        return JSONResponse({"detail": detail}, status, headers=headers)


class _Doorman:
    """ASGI middleware: what can be refused from the headers alone."""

    def __init__(self, app, token: str, rejections: _Rejections) -> None:
        self._app = app
        self._token = token.encode()
        self._rejections = rejections

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http" and scope["path"] == PATH:
            refusal = self._refusal(scope["headers"])
            if refusal is not None:
                # The body stays unread, so the connection cannot be used again.
                response = self._rejections.response(*refusal, headers={"connection": "close"})
                await response(scope, receive, send)
                return
        await self._app(scope, receive, send)

    def _refusal(self, headers: list[tuple[bytes, bytes]]) -> tuple[int, str] | None:
        named = dict(headers)
        if not hmac.compare_digest(named.get(b"x-box-token", b""), self._token):
            return 401, "wrong or missing X-Box-Token"
        length = named.get(b"content-length", b"")
        if (
            b"transfer-encoding" in named
            or not re.fullmatch(rb"[0-9]{1,9}", length)
            or int(length) > MAX_BODY_BYTES
        ):
            return 413, f"a Content-Length of at most {MAX_BODY_BYTES} is required"
        return None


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


def create_app(pipeline: Pipeline, config: BridgeConfig, token: str) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    rejections = _Rejections()
    app.add_middleware(_Doorman, token=token, rejections=rejections)

    # The form is taken apart by hand: FastAPI's own validation errors repeat
    # what was sent.
    @app.post(PATH)
    async def report(request: Request):
        async with request.form() as form:
            try:
                box_id = _text(form, "box_id")
                if box_id != config.box_id:
                    return rejections.response(404, "unknown box_id")
                received = await _report(form, box_id)
            except _BadField as bad:
                return rejections.response(422, f"bad or missing field: {bad}")
        if received.photo is not None and len(received.photo) > MAX_PHOTO_BYTES:
            return rejections.response(413, f"a photo has at most {MAX_PHOTO_BYTES} bytes")
        try:
            # It runs the detector and writes files under a lock.
            return await run_in_threadpool(pipeline.handle, received)
        except Exception:
            log.exception("could not handle a report")
            return JSONResponse({"detail": "the bridge failed on this report"}, 500)

    return app
