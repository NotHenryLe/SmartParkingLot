"""The HTTP client for the recognizer service - plan 4c, Task 7."""

import asyncio

import httpx
from pydantic import ValidationError
from sp_schemas.recognition import AnalyzeResult

from ..config import settings
from .recognition_images import UploadRejected


class RecognizerUnavailable(Exception):
    """The recognizer could not answer; the message is the plain reason."""


def _detail_of(response: httpx.Response) -> str:
    try:
        detail = response.json().get("detail")
    except (ValueError, AttributeError):
        detail = None
    return detail if isinstance(detail, str) else response.text[:200]


async def analyze(jpeg: bytes, filename: str, timeout_s: float | None = None) -> AnalyzeResult:
    """Send one JPEG to the recognizer and return what it measured. ``timeout_s`` limits the whole
    call; left out, it is ``recognizer_timeout_s``."""
    limit = settings.recognizer_timeout_s if timeout_s is None else timeout_s
    url = f"{settings.recognizer_url.rstrip('/')}/v1/analyze"
    try:
        # httpx's own limit is for each step, connecting or one read, and starts again every time.
        async with asyncio.timeout(limit), httpx.AsyncClient(timeout=limit) as client:
            response = await client.post(url, files={"image": (filename, jpeg, "image/jpeg")})
    except (TimeoutError, httpx.TimeoutException) as exc:
        raise RecognizerUnavailable(
            f"Recognizer is not reachable: no answer within {limit:g} s"
        ) from exc
    except httpx.HTTPError as exc:
        raise RecognizerUnavailable(
            f"Recognizer is not reachable: {exc or type(exc).__name__}"
        ) from exc

    if response.status_code in (413, 422):
        raise UploadRejected(response.status_code, _detail_of(response))
    if response.status_code >= 400:
        raise RecognizerUnavailable(
            f"Recognizer failed: HTTP {response.status_code} {_detail_of(response)}".rstrip()
        )
    try:
        return AnalyzeResult.model_validate_json(response.content)
    except ValidationError as exc:
        raise RecognizerUnavailable(
            f"Recognizer failed: its answer was not understood ({exc.error_count()} errors)"
        ) from exc
