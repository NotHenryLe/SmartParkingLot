"""Periodic background work.

Everything time-based in the system lives here rather than being scattered
through the request path, so there is one place to look when asking "why did
that change on its own?".
"""

import asyncio
import logging

from ..db import WorkerSessionLocal
from . import availability, health, recognition_retention, session_engine

log = logging.getLogger(__name__)

#: Offline detection lives on this loop, so the tick is part of the FR-5.7
#: budget: worst-case UNKNOWN latency is node_offline_after_s + FAST_TICK_S.
FAST_TICK_S = 5.0   # abandonment, offline detection, stale sources
SLOW_TICK_S = 3600.0  # simulated sessions left open, cards not returned


#: Consecutive failures per job. A job that fails once is noise; a job that
#: fails every tick is a dead safety mechanism, and the difference has to be
#: visible without reading every log line.
_failures: dict[str, int] = {}
ALARM_AFTER_CONSECUTIVE_FAILURES = 3


async def _guarded(name: str, coro_factory) -> None:
    """Run one job. A failing job must never kill the loop that runs the others.

    Swallowing the exception is right - one broken job must not stop node
    offline-detection - but it hid a permanently failing sweep for as long as
    nobody read the logs. The escalation below exists so that "this has failed
    every tick for half a minute" reads differently from "this failed once".
    """
    try:
        async with WorkerSessionLocal() as session:
            await coro_factory(session)
        _failures.pop(name, None)
    except asyncio.CancelledError:
        raise
    except Exception:
        count = _failures[name] = _failures.get(name, 0) + 1
        if count >= ALARM_AFTER_CONSECUTIVE_FAILURES:
            log.critical(
                "scheduled job is failing persistently; a safety mechanism is down",
                extra={"job": name, "consecutive_failures": count},
                exc_info=True,
            )
        else:
            log.exception("scheduled job failed", extra={"job": name})


async def fast_loop() -> None:
    while True:
        await asyncio.sleep(FAST_TICK_S)
        await _guarded("sweep_abandoned", session_engine.sweep_abandoned)
        await _guarded("sweep_offline", health.sweep_offline)
        await _guarded("expire_stale_sources", health.expire_stale_sources)
        # Refresh unconditionally: the board's "updated N s ago" and its stale
        # banner must keep moving even when no slot has changed.
        await _guarded("availability", availability.refresh)


async def slow_loop() -> None:
    while True:
        await asyncio.sleep(SLOW_TICK_S)
        # Simulated sessions first: their cards are released before the next job
        # could block them (spec 2026-09-17 section 3.5).
        await _guarded("sweep_open_sim_sessions", session_engine.sweep_open_sim_sessions)
        await _guarded("sweep_cards_not_returned", session_engine.sweep_cards_not_returned)
        await _guarded("sweep_unlabelled_recognitions", recognition_retention.sweep_unlabelled)


def start(tasks: list[asyncio.Task]) -> None:
    tasks.append(asyncio.create_task(fast_loop(), name="scheduler-fast"))
    tasks.append(asyncio.create_task(slow_loop(), name="scheduler-slow"))
    log.info("scheduler started", extra={"fast_tick_s": FAST_TICK_S, "slow_tick_s": SLOW_TICK_S})
