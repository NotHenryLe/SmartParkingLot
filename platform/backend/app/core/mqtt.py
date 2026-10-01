"""MQTT connection management.

One long-lived client, owned by a supervising task that reconnects with backoff.
Publishes from HTTP handlers go through publish(), which is a no-op-with-warning
while disconnected rather than an exception - a barrier command failing to reach
the broker must not turn into a 500 on the operator's screen with no explanation.
"""

import asyncio
import logging
from collections.abc import Awaitable
from typing import Any, Protocol

import aiomqtt
from pydantic import BaseModel

from ..config import settings

log = logging.getLogger(__name__)


class MessageHandler(Protocol):
    """What the service hands each message to: its topic, its payload, and the
    broker's retain flag (spec 2026-10-01 section 3.1)."""

    def __call__(self, topic: str, payload: bytes, *, retained: bool) -> Awaitable[None]: ...


class MqttService:
    def __init__(self) -> None:
        self._client: aiomqtt.Client | None = None
        self._handler: MessageHandler | None = None
        self._subscriptions: tuple[str, ...] = ()
        self._task: asyncio.Task | None = None
        self._connected = asyncio.Event()
        self._stopping = False

    # --- lifecycle ---------------------------------------------------------
    def configure(self, subscriptions: tuple[str, ...], handler: MessageHandler) -> None:
        self._subscriptions = subscriptions
        self._handler = handler

    async def start(self) -> None:
        self._stopping = False
        self._task = asyncio.create_task(self._run(), name="mqtt-supervisor")

    async def stop(self) -> None:
        self._stopping = True
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    @property
    def connected(self) -> bool:
        return self._connected.is_set()

    async def wait_connected(self, timeout: float = 10.0) -> bool:
        try:
            await asyncio.wait_for(self._connected.wait(), timeout)
            return True
        except TimeoutError:
            return False

    # --- publishing --------------------------------------------------------
    async def publish(
        self,
        topic: str,
        payload: BaseModel | dict[str, Any] | str,
        qos: int = 1,
        retain: bool = False,
    ) -> bool:
        if isinstance(payload, BaseModel):
            body = payload.model_dump_json()
        elif isinstance(payload, str):
            body = payload
        else:
            import json

            body = json.dumps(payload, default=str)

        client = self._client
        if client is None or not self._connected.is_set():
            log.warning("mqtt publish skipped, not connected", extra={"topic": topic})
            return False
        try:
            await client.publish(topic, body.encode("utf-8"), qos=qos, retain=retain)
            return True
        except Exception as exc:
            log.warning("mqtt publish failed", extra={"topic": topic, "error": str(exc)})
            return False

    # --- one message -------------------------------------------------------
    async def _dispatch(self, message: aiomqtt.Message) -> None:
        """Hand one message to the handler. The client connects as MQTT 3.1.1,
        aiomqtt's default, under which the broker sets the retain flag only on
        a retained message replayed to a new subscription, never on one
        forwarded live - so `retained` marks a message from before this
        connection (spec 2026-10-01 section 3.1)."""
        if self._handler is None:
            return
        try:
            await self._handler(
                str(message.topic), bytes(message.payload), retained=bool(message.retain)
            )
        except Exception:
            # One malformed payload must never end the loop and
            # take every other node's events down with it.
            log.exception("message handler raised", extra={"topic": str(message.topic)})

    # --- supervisor --------------------------------------------------------
    async def _run(self) -> None:
        backoff = 1.0
        while not self._stopping:
            try:
                async with aiomqtt.Client(
                    hostname=settings.mqtt_host,
                    port=settings.mqtt_port,
                    username=settings.mqtt_username or None,
                    password=settings.mqtt_password or None,
                    identifier=settings.mqtt_client_id,
                    keepalive=settings.mqtt_keepalive,
                ) as client:
                    self._client = client
                    self._connected.set()
                    backoff = 1.0
                    log.info(
                        "mqtt connected",
                        extra={"host": settings.mqtt_host, "port": settings.mqtt_port},
                    )
                    for topic in self._subscriptions:
                        await client.subscribe(topic, qos=1)
                        log.info("mqtt subscribed", extra={"topic": topic})

                    async for message in client.messages:
                        await self._dispatch(message)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning(
                    "mqtt disconnected, retrying",
                    extra={"error": str(exc), "backoff_s": backoff},
                )
            finally:
                self._connected.clear()
                self._client = None
            if self._stopping:
                break
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 30.0)


mqtt = MqttService()
