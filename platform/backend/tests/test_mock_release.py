"""The mock's simulated guard asks the backend to release a held vehicle (plan 4d, R11).

request_release() runs against httpx's MockTransport, so no backend is needed.
Whatever the backend answers, nothing is raised: the vehicle's 180 s hold
timeout is the fallback.
"""

import asyncio
import importlib.util
import json
import logging
import sys
from pathlib import Path

import httpx
import pytest

MOCK_PATH = Path(__file__).resolve().parents[2] / "sim" / "mock_publisher.py"

if not MOCK_PATH.exists():
    # Inside the backend image platform/sim is absent (see test_mock_topology.py).
    pytest.skip("platform/sim is not in this tree", allow_module_level=True)

# mock_publisher imports its sibling module journeys, as it does in the container.
sys.path.insert(0, str(MOCK_PATH.parent))


def _load_mock():
    spec = importlib.util.spec_from_file_location("spl_mock_publisher_release", MOCK_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mock = _load_mock()

TOKEN = "t" * 64


def release(reply, token: str = TOKEN) -> tuple[str, list[httpx.Request]]:
    requests: list[httpx.Request] = []

    def backend(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if isinstance(reply, Exception):
            raise reply
        return reply

    result = asyncio.run(
        mock.request_release(
            "gate-car-out", "SIMG0007", token=token, transport=httpx.MockTransport(backend)
        )
    )
    return result, requests


def test_a_release_sends_the_gate_and_card_with_the_token():
    result, [request] = release(httpx.Response(200, json={"session_id": 41}))
    assert result == "released"
    assert request.method == "POST"
    assert str(request.url) == f"{mock.API_URL}/api/internal/sim/release"
    assert request.headers["authorization"] == f"Bearer {TOKEN}"
    assert json.loads(request.content) == {"gate_id": "gate-car-out", "card_uid": "SIMG0007"}


@pytest.mark.parametrize(
    "detail", ["Session is not held", "An operator marked this as the wrong vehicle"]
)
def test_a_refused_release_is_info_and_gives_the_backends_reason(caplog, detail):
    with caplog.at_level(logging.INFO, logger="mock"):
        result, _ = release(httpx.Response(409, json={"detail": detail}))
    assert result == "already"
    [record] = [r for r in caplog.records if r.name.startswith("mock")]
    assert record.levelno == logging.INFO
    assert record.getMessage() == f"card SIMG0007 at gate-car-out was not released: {detail}"


def test_a_refusal_without_json_is_logged_not_raised(caplog):
    with caplog.at_level(logging.INFO, logger="mock"):
        result, _ = release(httpx.Response(409, text="Conflict"))
    assert result == "already"
    assert "was not released: Conflict" in caplog.text


@pytest.mark.parametrize(
    "reply",
    [
        httpx.Response(503),
        httpx.Response(404),
        httpx.Response(401),
        httpx.ConnectError("refused"),
        RuntimeError("unexpected"),
    ],
)
def test_release_request_errors_are_logged_not_raised(caplog, reply):
    with caplog.at_level(logging.INFO, logger="mock"):
        result, _ = release(reply)
    assert result == "failed"
    assert any(r.levelno == logging.WARNING for r in caplog.records)


def test_without_a_token_nothing_is_sent(caplog):
    with caplog.at_level(logging.INFO, logger="mock"):
        result, requests = release(httpx.Response(200), token="")
    assert result == "failed" and requests == []
    assert any(r.levelno == logging.WARNING for r in caplog.records)


def test_perform_asks_the_backend_to_release(monkeypatch):
    seen = []

    async def fake(gate_id, card_uid, **kwargs):
        seen.append((gate_id, card_uid))
        return "released"

    monkeypatch.setattr(mock, "request_release", fake)
    publisher = mock.Mock.__new__(mock.Mock)
    asyncio.run(publisher.perform(mock.journeys.RequestRelease("gate-car-out", "SIMG0007")))
    assert seen == [("gate-car-out", "SIMG0007")]
