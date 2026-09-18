"""The mock's startup reset - spec 2026-09-18 section 4.

retire_previous_run() runs against httpx's MockTransport, so no backend is
needed. main() runs with the seed check, the reset and the broker faked, to pin
its order: the reset runs once, after the seed check and before the first
connection, and a reconnect never repeats it.
"""

import asyncio
import importlib.util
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
    spec = importlib.util.spec_from_file_location("spl_mock_publisher_reset", MOCK_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mock = _load_mock()

TOKEN = "t" * 64
RESET_URL = f"{mock.API_URL}/api/internal/sim/reset"


class Backend:
    """A scripted backend: each request takes the next reply, which is either
    returned or, for an exception, raised as the transport would."""

    def __init__(self, *replies) -> None:
        self.replies = list(replies)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def retire(backend: Backend, token: str = TOKEN) -> None:
    asyncio.run(mock.retire_previous_run(token=token, transport=httpx.MockTransport(backend)))


def messages(caplog, level: int) -> list[str]:
    return [record.getMessage() for record in caplog.records if record.levelno == level]


def test_without_a_token_nothing_is_sent(caplog):
    backend = Backend()
    with caplog.at_level(logging.INFO, logger="mock"):
        retire(backend, token="")
    assert backend.requests == []
    assert any("SIM_CONTROL_TOKEN" in message for message in messages(caplog, logging.WARNING))


def test_a_reset_sends_the_token_and_logs_the_counts(caplog):
    backend = Backend(httpx.Response(200, json={"closed": 69, "abandoned": 1, "failed": 0}))
    with caplog.at_level(logging.INFO, logger="mock"):
        retire(backend)
    [request] = backend.requests
    assert request.method == "POST"
    assert str(request.url) == RESET_URL
    assert request.headers["authorization"] == f"Bearer {TOKEN}"
    assert any("69 closed, 1 abandoned" in message for message in messages(caplog, logging.INFO))
    assert messages(caplog, logging.WARNING) == []


def test_sessions_the_backend_could_not_close_are_a_warning(caplog):
    backend = Backend(httpx.Response(200, json={"closed": 67, "abandoned": 0, "failed": 2}))
    with caplog.at_level(logging.INFO, logger="mock"):
        retire(backend)
    assert any("2 failed" in message for message in messages(caplog, logging.WARNING))


@pytest.mark.parametrize(
    ("status", "phrase"),
    [(401, "does not match"), (404, "has no SIM_CONTROL_TOKEN"), (500, "HTTP 500")],
)
def test_a_refusal_is_logged_and_the_mock_starts_anyway(caplog, status, phrase):
    backend = Backend(httpx.Response(status))
    with caplog.at_level(logging.INFO, logger="mock"):
        retire(backend)  # returns: nothing here may stop the mock
    assert len(backend.requests) == 1
    errors = messages(caplog, logging.ERROR)
    assert len(errors) == 1 and phrase in errors[0], errors


def test_an_unreadable_reply_is_logged_and_the_mock_starts_anyway(caplog):
    backend = Backend(httpx.Response(200, text="not json"))
    with caplog.at_level(logging.INFO, logger="mock"):
        retire(backend)
    assert len(messages(caplog, logging.ERROR)) == 1


def test_an_unexpected_error_is_logged_and_the_mock_starts_anyway(caplog):
    backend = Backend(RuntimeError("unexpected"))
    with caplog.at_level(logging.INFO, logger="mock"):
        retire(backend)  # returns: nothing here may stop the mock
    assert len(backend.requests) == 1
    errors = messages(caplog, logging.ERROR)
    assert len(errors) == 1 and "unexpected" in errors[0], errors


def test_a_connection_error_is_retried(monkeypatch):
    monkeypatch.setattr(mock, "SEED_CHECK_S", 0.0)
    backend = Backend(
        httpx.ConnectError("connection refused"),
        httpx.Response(200, json={"closed": 0, "abandoned": 0, "failed": 0}),
    )
    retire(backend)
    assert len(backend.requests) == 2


def test_main_resets_once_after_the_seed_check_and_before_the_broker(monkeypatch):
    calls: list[str] = []

    class Stop(Exception):
        pass

    async def seeded(topology):
        calls.append("seeded")

    async def retired():
        calls.append("retired")

    class FakeClient:
        """Fails the first connection, as a restarting broker does, then ends
        the test on the second."""

        def __init__(self, **kwargs) -> None:
            pass

        async def __aenter__(self):
            calls.append("connect")
            if calls.count("connect") == 1:
                raise mock.aiomqtt.MqttError("broker restarting")
            raise Stop

        async def __aexit__(self, *exc_info) -> bool:
            return False

    monkeypatch.setattr(mock, "wait_until_seeded", seeded)
    monkeypatch.setattr(mock, "retire_previous_run", retired)
    monkeypatch.setattr(mock.aiomqtt, "Client", FakeClient)
    monkeypatch.setattr(mock, "RECONNECT_S", 0.0)
    with pytest.raises(Stop):
        asyncio.run(mock.main())
    assert calls == ["seeded", "retired", "connect", "connect"]
