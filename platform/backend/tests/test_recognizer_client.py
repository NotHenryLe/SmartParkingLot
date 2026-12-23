"""How long the recognizer may take to answer - plan 5b. A local server stands in for it."""

import asyncio
from contextlib import asynccontextmanager

import pytest

from app.config import settings
from app.services import recognizer_client


@asynccontextmanager
async def recognizer(monkeypatch, answer):
    """A server on a free port that hands every connection's writer to `answer`."""
    calls: list[asyncio.Task] = []

    async def serve(_reader, writer) -> None:
        calls.append(asyncio.current_task())
        try:
            await answer(writer)
        except (asyncio.CancelledError, ConnectionError):
            pass
        finally:
            writer.close()

    server = await asyncio.start_server(serve, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    monkeypatch.setattr(settings, "recognizer_url", f"http://127.0.0.1:{port}")
    try:
        yield
    finally:
        server.close()
        for call in calls:
            call.cancel()
        await asyncio.gather(*calls, return_exceptions=True)


async def silent(_writer) -> None:
    await asyncio.sleep(60)


async def trickling(writer) -> None:
    """Something arrives all the time, but never a whole answer."""
    writer.write(b"HTTP/1.1 200 OK\r\n")
    while True:
        writer.write(b"X-Wait: 1\r\n")
        await writer.drain()
        await asyncio.sleep(0.02)


@pytest.mark.parametrize("answer", [silent, trickling])
async def test_the_callers_limit_covers_the_whole_call(monkeypatch, answer):
    async with recognizer(monkeypatch, answer), asyncio.timeout(5):
        with pytest.raises(recognizer_client.RecognizerUnavailable) as caught:
            await recognizer_client.analyze(b"jpeg", "photo.jpg", timeout_s=0.3)
    assert str(caught.value) == "Recognizer is not reachable: no answer within 0.3 s"


async def test_without_a_limit_the_setting_is_used(monkeypatch):
    monkeypatch.setattr(settings, "recognizer_timeout_s", 0.2)
    async with recognizer(monkeypatch, silent), asyncio.timeout(5):
        with pytest.raises(recognizer_client.RecognizerUnavailable, match=r"within 0\.2 s$"):
            await recognizer_client.analyze(b"jpeg", "photo.jpg")
