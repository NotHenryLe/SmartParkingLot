"""Redis: the idempotency guard, the live availability snapshot, and the
pub/sub channel that fans events out to WebSocket clients.
"""

import json
import logging
from collections.abc import AsyncGenerator
from typing import Any

import redis.asyncio as redis

from ..config import settings

log = logging.getLogger(__name__)

# --- Redis keys ------------------------------------------------------------
KEY_AVAILABILITY = "spl:availability"
KEY_SLOT_STATE = "spl:slot:{code}"
KEY_DEDUPE = "spl:seen:{event_id}"

# --- Pub/sub channels ------------------------------------------------------
CH_ADMIN = "spl:ch:admin"
CH_BOARD = "spl:ch:board"

#: Spec 2026-09-26 section 4.4. Every command below already fails open, but a
#: Redis that accepts the connection and never answers would hang it for good.
REDIS_TIMEOUT_S = 2.0

_client: redis.Redis | None = None
_subscriber: redis.Redis | None = None


def get_redis() -> redis.Redis:
    """The client for commands: connecting, and each reply, time out."""
    global _client
    if _client is None:
        _client = redis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=REDIS_TIMEOUT_S,
            socket_timeout=REDIS_TIMEOUT_S,
        )
    return _client


def get_subscriber() -> redis.Redis:
    """The client for subscriptions. Connecting times out and reading does not,
    so an idle subscription waits for its next message however long that takes,
    whatever the installed redis-py (the pin is redis>=5.2) does with a
    blocking read."""
    global _subscriber
    if _subscriber is None:
        _subscriber = redis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=REDIS_TIMEOUT_S,
        )
    return _subscriber


async def close_redis() -> None:
    global _client, _subscriber
    for client in (_client, _subscriber):
        if client is not None:
            await client.aclose()
    _client = _subscriber = None


async def seen_before(event_id: str) -> bool:
    """Idempotency guard - doc 06 rule 5.

    QoS 1 is at-least-once, so the same event_id *will* arrive twice: on a broker
    restart, on a node reconnect, on a redelivery. SETNX returns False the second
    time and the handler drops the message.

    Fails open: if Redis is unreachable, we process the event rather than lose
    it. A duplicate slot_event is a cosmetic problem; a dropped one is a hole in
    the evaluation dataset.

    For a card tap, which may wait aside and must not be judged twice meanwhile. An
    event the broker delivers again after a crash (NFR-5) needs handled_before and
    mark_handled instead: seen is not yet stored.
    """
    try:
        client = get_redis()
        stored = await client.set(
            KEY_DEDUPE.format(event_id=event_id), "1", nx=True, ex=settings.dedupe_ttl_s
        )
        return stored is None
    except Exception:
        log.warning("dedupe check failed, processing anyway", extra={"event_id": event_id})
        return False


async def handled_before(event_id: str) -> bool:
    """Whether mark_handled was called for this event. Fails open, as seen_before does."""
    try:
        return bool(await get_redis().exists(KEY_DEDUPE.format(event_id=event_id)))
    except Exception:
        log.warning("dedupe check failed, processing anyway", extra={"event_id": event_id})
        return False


async def mark_handled(event_id: str) -> None:
    """Call it once the event is stored: a backend that stops before that gets the event again,
    and must not take it for one it has. Messages are handled one at a time, so no second copy
    slips in between the check and the mark."""
    try:
        await get_redis().set(
            KEY_DEDUPE.format(event_id=event_id), "1", ex=settings.dedupe_ttl_s
        )
    except Exception:
        log.warning("could not mark the event as handled", extra={"event_id": event_id})


async def publish(channel: str, payload: dict[str, Any]) -> None:
    try:
        await get_redis().publish(channel, json.dumps(payload, default=str))
    except Exception:
        log.warning("redis publish failed", extra={"channel": channel})


async def subscribe(channel: str) -> AsyncGenerator[dict[str, Any], None]:
    """Yield decoded messages from a channel until the consumer stops iterating."""
    pubsub = get_subscriber().pubsub()
    await pubsub.subscribe(channel)
    try:
        async for message in pubsub.listen():
            if message.get("type") != "message":
                continue
            try:
                yield json.loads(message["data"])
            except json.JSONDecodeError:
                log.warning("undecodable pubsub payload", extra={"channel": channel})
    finally:
        await pubsub.unsubscribe(channel)
        await pubsub.aclose()


async def set_snapshot(payload: dict[str, Any]) -> None:
    """Cache the availability snapshot so a page load answers from Redis, not a
    fan of SQL queries, and so a board connecting during a DB blip still renders.
    """
    try:
        await get_redis().set(KEY_AVAILABILITY, json.dumps(payload, default=str))
    except Exception:
        log.warning("snapshot write failed")


async def get_snapshot() -> dict[str, Any] | None:
    try:
        raw = await get_redis().get(KEY_AVAILABILITY)
        return json.loads(raw) if raw else None
    except Exception:
        return None


async def ping() -> bool:
    try:
        return bool(await get_redis().ping())
    except Exception:
        return False
