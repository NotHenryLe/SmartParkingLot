"""The mock's startup reset - spec 2026-09-18 section 4, and spec 2026-09-26 section 4.5.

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
from types import SimpleNamespace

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


@pytest.fixture(autouse=True)
def no_other_simulator(monkeypatch):
    """The guard's broker probe (plan 3) is test_mock_guard.py's; here nobody else is live."""

    async def clear(topology, stop):
        return True

    monkeypatch.setattr(mock, "wait_for_other_simulators", clear)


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


@pytest.mark.parametrize(
    "unreachable",
    [httpx.ConnectError("connection refused"), httpx.ConnectTimeout("connect timed out")],
    ids=["refused", "timed out"],
)
def test_a_backend_that_cannot_be_reached_is_retried(monkeypatch, unreachable):
    """The request never reached the backend, so repeating it is safe."""
    monkeypatch.setattr(mock, "SEED_CHECK_S", 0.0)
    backend = Backend(
        unreachable, httpx.Response(200, json={"closed": 0, "abandoned": 0, "failed": 0})
    )
    retire(backend)
    assert len(backend.requests) == 2


@pytest.mark.parametrize(
    "failure",
    [httpx.ReadTimeout("no reply"), httpx.RemoteProtocolError("server disconnected")],
    ids=["read timeout", "disconnected"],
)
def test_a_request_the_backend_may_have_run_is_not_repeated(monkeypatch, caplog, failure):
    """Spec 2026-09-26 section 4.5: repeating it would pile a second reset onto
    a backend that is already slow."""
    monkeypatch.setattr(mock, "SEED_CHECK_S", 0.0)
    backend = Backend(
        failure, httpx.Response(200, json={"closed": 0, "abandoned": 0, "failed": 0})
    )
    with caplog.at_level(logging.INFO, logger="mock"):
        retire(backend)  # returns: the mock starts
    assert len(backend.requests) == 1
    [error] = messages(caplog, logging.ERROR)
    assert error.endswith("left to the backend's hourly sweep")


def test_stop_ends_the_seed_check_at_once():
    """The backend is down and the next check is SEED_CHECK_S away; a SIGTERM
    must not wait for it."""

    async def scenario() -> tuple[bool, float]:
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        backend = Backend(*[httpx.ConnectError("connection refused")] * 5)
        loop.call_later(0.2, stop.set)
        started = loop.time()
        seeded = await mock.wait_until_seeded(
            SimpleNamespace(bays=[]), stop, transport=httpx.MockTransport(backend)
        )
        return seeded, loop.time() - started

    seeded, elapsed = asyncio.run(scenario())
    assert seeded is False and elapsed < 2.0


def test_stop_ends_a_reset_request_in_flight():
    async def scenario() -> float:
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()

        async def slow_backend(request: httpx.Request) -> httpx.Response:
            await asyncio.sleep(5)
            return httpx.Response(200, json={"closed": 0, "abandoned": 0, "failed": 0})

        loop.call_later(0.2, stop.set)
        started = loop.time()
        await mock.retire_previous_run(
            token=TOKEN, transport=httpx.MockTransport(slow_backend), stop=stop
        )
        return loop.time() - started

    assert asyncio.run(scenario()) < 2.0


def test_stop_ends_the_wait_before_a_retry_at_once():
    async def scenario() -> tuple[float, int]:
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        backend = Backend(httpx.ConnectError("connection refused"))
        loop.call_later(0.2, stop.set)
        started = loop.time()
        await mock.retire_previous_run(
            token=TOKEN, transport=httpx.MockTransport(backend), stop=stop
        )
        return loop.time() - started, len(backend.requests)

    elapsed, requests = asyncio.run(scenario())
    assert elapsed < 2.0 and requests == 1


def test_main_resets_once_after_the_seed_check_and_before_the_broker(monkeypatch):
    calls: list[str] = []

    class Stop(Exception):
        pass

    async def seeded(topology, stop):
        calls.append("seeded")
        return True

    async def retired(stop=None):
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


def test_main_installs_the_signal_handlers_before_it_waits(monkeypatch):
    """Spec 2026-09-26 section 4.5: a SIGTERM during the seed check must reach
    the stop event, not Python's default handler."""
    calls: list[str] = []

    async def seeded(topology, stop):
        calls.append("seeded")
        return False  # stopped while waiting

    monkeypatch.setattr(mock, "install_signal_handlers", lambda stop: calls.append("signals"))
    monkeypatch.setattr(mock, "wait_until_seeded", seeded)
    assert asyncio.run(mock.main()) == 0
    assert calls == ["signals", "seeded"]


def test_a_stop_during_the_reset_ends_the_mock_before_it_connects(monkeypatch):
    async def seeded(topology, stop):
        return True

    async def retired(stop=None):
        stop.set()  # a SIGTERM while the reset runs

    class NoClient:
        def __init__(self, **kwargs) -> None:
            raise AssertionError("connected after stop")

    monkeypatch.setattr(mock, "wait_until_seeded", seeded)
    monkeypatch.setattr(mock, "retire_previous_run", retired)
    monkeypatch.setattr(mock.aiomqtt, "Client", NoClient)
    assert asyncio.run(mock.main()) == 0


def test_stop_ends_the_wait_before_a_reconnect_at_once(monkeypatch):
    async def seeded(topology, stop):
        return True

    async def retired(stop=None):
        asyncio.get_running_loop().call_later(0.2, stop.set)

    class DownBroker:
        def __init__(self, **kwargs) -> None:
            pass

        async def __aenter__(self):
            raise mock.aiomqtt.MqttError("broker down")

        async def __aexit__(self, *exc_info) -> bool:
            return False

    monkeypatch.setattr(mock, "wait_until_seeded", seeded)
    monkeypatch.setattr(mock, "retire_previous_run", retired)
    monkeypatch.setattr(mock.aiomqtt, "Client", DownBroker)

    async def scenario() -> float:
        loop = asyncio.get_running_loop()
        started = loop.time()
        assert await mock.main() == 0
        return loop.time() - started

    assert asyncio.run(scenario()) < 2.0


def test_the_mock_waits_for_any_other_simulator_after_the_seed_check_and_before_the_reset(
    monkeypatch,
):
    """Plan 3 (spec 2026-10-05 section 7): the guard runs once the lot is seeded,
    and a stop while it waits ends the mock before the reset or a connection."""
    calls: list[str] = []

    async def seeded(topology, stop):
        calls.append("seeded")
        return True

    async def guard(topology, stop):
        calls.append("guard")
        stop.set()
        return False

    async def retired(stop=None):
        calls.append("retired")

    monkeypatch.setattr(mock, "wait_until_seeded", seeded)
    monkeypatch.setattr(mock, "wait_for_other_simulators", guard)
    monkeypatch.setattr(mock, "retire_previous_run", retired)
    assert asyncio.run(mock.main()) == 0
    assert calls == ["seeded", "guard"]
