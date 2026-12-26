"""What the backend and the broker owe each other when one of them restarts (NFR-5), against a
broker that speaks just enough MQTT 3.1.1 to see it: the session is a lasting one, a message is
acknowledged only once it is handled, one that cannot be handled yet stays with the broker, and a
publish the broker never answers does not hold up the messages behind it."""

import asyncio
import contextlib
import time

import pytest

from app.config import settings
from app.core.mqtt import MqttService, TryAgainLater
from app.services import ingestor

TOPIC = "spl/v1/zone/1/slots"
WAIT_S = 5.0


class Broker:
    """One client at a time. It delivers `deliver` once the client has subscribed, and what was not
    acknowledged again to the next one."""

    def __init__(self, deliver: tuple[bytes, ...] = (), answers: bool = True) -> None:
        self.deliver, self.answers = deliver, answers
        self.clean_session: bool | None = None
        self.subscribed: dict[str, int] = {}
        self.acknowledged: list[int] = []
        self.received = 0
        self.gone = asyncio.Event()

    async def __aenter__(self) -> "Broker":
        self._server = await asyncio.start_server(self._client, "127.0.0.1", 0)
        self.port = self._server.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *_exc) -> None:
        self._server.close()

    async def _client(self, reader, writer) -> None:
        with contextlib.suppress(asyncio.IncompleteReadError, ConnectionError):
            while True:
                kind = (await reader.readexactly(1))[0]
                length = shift = 0
                while True:
                    byte = (await reader.readexactly(1))[0]
                    length |= (byte & 0x7F) << shift
                    shift += 7
                    if not byte & 0x80:
                        break
                self._answer(writer, kind, await reader.readexactly(length))
        self.gone.set()
        writer.close()

    def _answer(self, writer, kind: int, body: bytes) -> None:
        match kind >> 4:
            case 1:  # CONNECT: "MQTT", the level, then the flags
                self.clean_session = bool(body[7] & 0b10)
                writer.write(b"\x20\x02\x00\x00")
            case 8:  # SUBSCRIBE
                size = int.from_bytes(body[2:4])
                self.subscribed[body[4 : 4 + size].decode()] = body[4 + size]
                writer.write(b"\x90\x03" + body[:2] + body[-1:])
                for mid, payload in enumerate(self.deliver, start=1):
                    if mid in self.acknowledged:
                        continue
                    topic = TOPIC.encode()
                    packet = len(topic).to_bytes(2) + topic + mid.to_bytes(2) + payload
                    writer.write(b"\x32" + bytes([len(packet)]) + packet)
            case 4:  # PUBACK
                self.acknowledged.append(int.from_bytes(body[:2]))
            case 3:  # PUBLISH at QoS 1
                self.received += 1
                if self.answers:
                    size = int.from_bytes(body[:2])
                    writer.write(b"\x40\x02" + body[2 + size : 4 + size])


def run(scenario) -> None:
    """aiomqtt needs a loop that watches sockets, which Windows' default one does not."""
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(asyncio.wait_for(scenario(), 20))


async def until(condition) -> None:
    async with asyncio.timeout(WAIT_S):
        while not condition():
            await asyncio.sleep(0.01)


@contextlib.asynccontextmanager
async def connected(monkeypatch, broker: Broker, handler, subscriptions=None):
    monkeypatch.setattr(settings, "mqtt_host", "127.0.0.1")
    monkeypatch.setattr(settings, "mqtt_port", broker.port)
    service = MqttService()
    service.configure(subscriptions or {TOPIC: 1}, handler)
    await service.start()
    try:
        await until(lambda: len(broker.subscribed) == len(subscriptions or {TOPIC: 1}))
        yield service
    finally:
        await service.stop()


async def ignore(topic, payload, *, retained) -> None:
    return


def test_the_broker_is_asked_to_keep_the_session(monkeypatch):
    async def scenario():
        async with Broker() as broker, connected(monkeypatch, broker, ignore):
            assert broker.clean_session is False

    run(scenario)


def test_each_topic_is_subscribed_at_its_own_qos(monkeypatch):
    wanted = {"spl/v1/zone/+/slots": 1, "spl/v1/gate/+/card": 0}

    async def scenario():
        async with Broker() as broker, connected(monkeypatch, broker, ignore, wanted):
            assert broker.subscribed == wanted

    run(scenario)


def test_a_message_is_acknowledged_once_it_is_handled(monkeypatch):
    async def scenario():
        started, finish = asyncio.Event(), asyncio.Event()

        async def handler(topic, payload, *, retained):
            started.set()
            await finish.wait()

        async with Broker(deliver=(b"{}",)) as broker, connected(monkeypatch, broker, handler):
            await asyncio.wait_for(started.wait(), WAIT_S)
            await asyncio.sleep(0.1)
            assert broker.acknowledged == []
            finish.set()
            await until(lambda: broker.acknowledged == [1])

    run(scenario)


def test_a_stop_lets_the_message_in_hand_finish_and_leaves_the_next_to_the_broker(monkeypatch):
    async def scenario():
        started, handled = asyncio.Event(), []

        async def handler(topic, payload, *, retained):
            started.set()
            await asyncio.sleep(0.2)
            handled.append(payload)

        async with Broker(deliver=(b"1", b"2")) as broker:
            async with connected(monkeypatch, broker, handler):
                await asyncio.wait_for(started.wait(), WAIT_S)
            await asyncio.wait_for(broker.gone.wait(), WAIT_S)
            assert handled == [b"1"]
            assert broker.acknowledged == [1]

    run(scenario)


def test_a_message_that_cannot_be_handled_yet_comes_again(monkeypatch):
    async def scenario():
        handled, away = [], [True]

        async def handler(topic, payload, *, retained):
            if away:
                away.pop()
                raise TryAgainLater("the database is away")
            handled.append(payload)

        async with (
            Broker(deliver=(b"1", b"2")) as broker,
            connected(monkeypatch, broker, handler),
        ):
            await until(lambda: broker.acknowledged == [1, 2])
            assert handled == [b"1", b"2"]

    run(scenario)


def test_a_publish_the_broker_never_answers_gives_up(monkeypatch):
    async def scenario():
        async with (
            Broker(answers=False) as broker,
            connected(monkeypatch, broker, ignore) as service,
        ):
            began = time.monotonic()
            assert await service.publish("spl/v1/board/board-1/display", "{}") is False
            assert broker.received == 1
            assert time.monotonic() - began < 3

    run(scenario)


@pytest.mark.parametrize(
    ("topic", "qos"),
    [
        ("spl/v1/zone/+/slots", 1),
        ("spl/v1/sensor/+/readings", 1),
        ("spl/v1/gate/+/event", 1),
        # The driver taps again; a barrier that opens minutes later opens for nobody.
        ("spl/v1/gate/+/card", 0),
        # Retained: the latest is replayed on subscribing, and an old one is worth nothing.
        ("spl/v1/gate/+/status", 0),
        ("spl/v1/node/+/health", 0),
    ],
)
def test_what_the_broker_keeps_for_a_backend_that_is_away(topic, qos):
    assert ingestor.SUBSCRIPTIONS[topic] == qos
