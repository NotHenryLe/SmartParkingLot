"""The photos in progress at each gate, and the card taps that wait for them - plan 5b.

A tap that comes while a photo is uploaded or read is set aside here and handled when the photo is
done. The MQTT handler never waits itself: it handles one message at a time for the whole lot.

In memory: the backend runs as one process, and what a restart loses is seconds old.
"""

import asyncio
import contextlib
import logging
from collections import defaultdict, deque
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass

from sp_schemas.mqtt import CardEvent

log = logging.getLogger(__name__)

#: The longest any tap waits, from its own arrival. Then it is handled with what there is.
TAP_WAIT_MAX_S = 20.0


@dataclass
class _Tap:
    ev: CardEvent
    handle: Callable[[CardEvent], Awaitable[None]]
    grace_s: float
    #: The event loop's clock.
    arrived: float
    #: The gate's `photos_done` when the tap came.
    photos_done: int


class _Gate:
    def __init__(self) -> None:
        #: Blocks entered and not yet left, those that wait their turn included.
        self.photos = 0
        #: Blocks left.
        self.photos_done = 0
        self.turn = asyncio.Lock()
        #: In the order they came. The first one stays until it has been handled.
        self.taps: deque[_Tap] = deque()
        #: Handles the taps. It lives while there are any.
        self.worker: asyncio.Task[None] | None = None
        #: Set whenever a photo ends. Only the worker waits for it.
        self.photo_ended = asyncio.Event()


_gates: defaultdict[str, _Gate] = defaultdict(_Gate)
_judging = asyncio.Lock()


@asynccontextmanager
async def capturing(gate_id: str) -> AsyncGenerator[None, None]:
    """A photo of this gate is being handled. Blocks of one gate run one at a time, in the order
    they came, so a photo sent again while it is being read waits for the first one's answer."""
    gate = _gates[gate_id]
    gate.photos += 1
    try:
        async with gate.turn:
            yield
    finally:
        # Also when the task is cancelled, waiting or inside: a gate must not stay busy.
        gate.photos -= 1
        gate.photos_done += 1
        gate.photo_ended.set()


def waiting(gate_id: str) -> bool:
    """Whether a tap that comes now must be set aside: a photo is in progress at this gate, or an
    earlier tap still waits or is being handled."""
    # Not _gates[gate_id]: the id comes from a message, and asking must not make a gate.
    gate = _gates.get(gate_id)
    return gate is not None and (gate.photos > 0 or bool(gate.taps))


def set_aside(
    ev: CardEvent, handle: Callable[[CardEvent], Awaitable[None]], *, grace_s: float = 0.0
) -> None:
    """Handle this tap in the background, after the gate's earlier ones. It waits up to `grace_s`
    for a photo to begin, then until no photo is in progress, and TAP_WAIT_MAX_S at most in all.

    A card that already waits at this gate is dropped: its driver taps again because the barrier
    is slow, and the second tap would find the session closed."""
    gate = _gates[ev.node_id]
    if any(tap.ev.card_uid == ev.card_uid for tap in gate.taps):
        log.info("tap dropped, this card already waits", extra=_ids(ev))
        return
    arrived = asyncio.get_running_loop().time()
    gate.taps.append(_Tap(ev, handle, grace_s, arrived, gate.photos_done))
    if gate.worker is None or gate.worker.done():
        gate.worker = asyncio.create_task(_handle_taps(gate), name=f"gate-taps-{ev.node_id}")


def one_at_a_time() -> asyncio.Lock:
    """Held around the judging of every tap of the lot, waited or not. The engine does not lock
    what it reads first: one card at two entries at once would go in twice. Never held while a tap
    waits for a photo."""
    return _judging


async def stop() -> None:
    """Drop the waiting taps, end the one being handled, and forget every gate. Works again
    afterwards, on another event loop too: an asyncio lock belongs to the loop it was used on."""
    global _judging
    workers = [gate.worker for gate in _gates.values() if gate.worker is not None]
    _gates.clear()
    for worker in workers:
        worker.cancel()
    await asyncio.gather(*workers, return_exceptions=True)
    _judging = asyncio.Lock()


async def _handle_taps(gate: _Gate) -> None:
    """A gate's worker. It is the only one that takes taps out, so while there are taps there is
    a worker. Nothing is awaited between the last look at them and the end."""
    loop = asyncio.get_running_loop()
    try:
        while gate.taps:
            tap = gate.taps[0]
            while (until := _waits_until(gate, tap)) > loop.time():
                await _photo_ends(gate, until)
            waited_ms = round((loop.time() - tap.arrived) * 1000)
            log.info("tap waited", extra={**_ids(tap.ev), "waited_ms": waited_ms})
            try:
                await tap.handle(tap.ev)
            except Exception:
                log.exception("waiting tap failed", extra=_ids(tap.ev))
            gate.taps.popleft()
    finally:
        # However it ended: taps that nobody will handle must not keep the gate busy.
        gate.taps.clear()


def _waits_until(gate: _Gate, tap: _Tap) -> float:
    """Until when this tap waits, as things stand now."""
    if gate.photos > 0:
        return tap.arrived + TAP_WAIT_MAX_S
    if gate.photos_done > tap.photos_done:
        return tap.arrived  # the photo it waited for is done
    return tap.arrived + min(tap.grace_s, TAP_WAIT_MAX_S)


async def _photo_ends(gate: _Gate, until: float) -> None:
    """Wait until a photo of this gate ends, or until that moment. A photo that begins needs no
    signal: the caller sees it when the grace is over. Nothing is awaited between the caller's
    look at the gate and the clear(), so no end is missed."""
    gate.photo_ended.clear()
    with contextlib.suppress(TimeoutError):
        async with asyncio.timeout_at(until):
            await gate.photo_ended.wait()


def _ids(ev: CardEvent) -> dict[str, str]:
    return {"gate_id": ev.node_id, "event_id": str(ev.event_id)}
