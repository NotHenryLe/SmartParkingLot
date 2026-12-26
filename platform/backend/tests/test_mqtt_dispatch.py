"""The MQTT loop hands each message's retain flag to the handler - spec
2026-10-01 section 3.1. Under MQTT 3.1.1 the broker sets it only on a retained
message replayed to a new subscription, so it is how ingest tells a message
from before this connection apart. No broker: _dispatch takes one message."""

import asyncio
from types import SimpleNamespace as Message

from app.core.mqtt import MqttService

TOPIC = "spl/v1/node/zone-m-1/health"


def test_the_retain_flag_reaches_the_handler():
    seen = []

    async def handler(topic, payload, *, retained):
        seen.append((topic, payload, retained))

    service = MqttService()
    service.configure({"spl/v1/#": 1}, handler)
    asyncio.run(service._dispatch(Message(topic=TOPIC, payload=b"{}", retain=True)))
    asyncio.run(service._dispatch(Message(topic=TOPIC, payload=b"{}", retain=False)))
    assert seen == [(TOPIC, b"{}", True), (TOPIC, b"{}", False)]


def test_a_handler_error_never_escapes_the_loop():
    async def handler(topic, payload, *, retained):
        raise RuntimeError("a malformed payload")

    service = MqttService()
    service.configure({"spl/v1/#": 1}, handler)
    asyncio.run(service._dispatch(Message(topic=TOPIC, payload=b"{}", retain=False)))
