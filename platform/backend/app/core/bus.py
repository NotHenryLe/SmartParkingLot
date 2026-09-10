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

_client: redis.Redis | None = None


def get_redis() -> redis.Redis:
    global _client
    if _client is None:
        _client = redis.from_url(
            settings.redis_url, encoding="utf-8", decode_responses=True
        )
    return _client


async def close_redis() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


async def seen_before(event_id: str) -> bool:
    """Idempotency guard - doc 06 rule 5.

    QoS 1 is at-least-once, so the same event_id *will* arrive twice: on a broker
    restart, on a node reconnect, on a redelivery. SETNX returns False the second
    time and the handler drops the message.

    Fails open: if Redis is unreachable, we process the event rather than lose
    it. A duplicate slot_event is a cosmetic problem; a dropped one is a hole in
    the evaluation dataset.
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


async def publish(channel: str, payload: dict[str, Any]) -> None:
    try:
        await get_redis().publish(channel, json.dumps(payload, default=str))
    except Exception:
        log.warning("redis publish failed", extra={"channel": channel})


async def subscribe(channel: str) -> AsyncGenerator[dict[str, Any], None]:
    """Yield decoded messages from a channel until the consumer stops iterating."""
    pubsub = get_redis().pubsub()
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
