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
    expects: Callable[[CardEvent], Awaitable[bool]] | None
    grace_s: float
    #: By the event loop's clock.
    arrived: float


class _Gate:
    def __init__(self) -> None:
        #: Blocks entered and not yet left, those that wait their turn included.
        self.photos = 0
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
        gate.photo_ended.set()


def waiting(gate_id: str) -> bool:
    """Whether a tap that comes now must be set aside: a photo is in progress at this gate, or an
    earlier tap still waits or is being handled."""
    # Not _gates[gate_id]: the id comes from a message, and asking must not make a gate.
    gate = _gates.get(gate_id)
    return gate is not None and (gate.photos > 0 or bool(gate.taps))


def set_aside(
    ev: CardEvent,
    handle: Callable[[CardEvent], Awaitable[None]],
    *,
    expects: Callable[[CardEvent], Awaitable[bool]] | None = None,
    grace_s: float = 0.0,
) -> None:
    """Handle this tap in the background, after the gate's earlier ones and when no photo is in
    progress. `expects` answers whether the photo of the tap's vehicle is still to come; then the
    tap waits for it too, up to `grace_s` from its turn. After TAP_WAIT_MAX_S in all it is handled
    with what there is.

    A card that already waits at this gate is dropped: its driver taps again because the barrier
    is slow, and the second tap would find the session closed."""
    gate = _gates[ev.node_id]
    if any(tap.ev.card_uid == ev.card_uid for tap in gate.taps):
        log.info("tap dropped, this card already waits", extra=_ids(ev))
        return
    arrived = asyncio.get_running_loop().time()
    gate.taps.append(_Tap(ev, handle, expects, grace_s, arrived))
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
    gates = list(_gates.values())
    _gates.clear()
    workers = [gate.worker for gate in gates if gate.worker is not None]
    for worker in workers:
        worker.cancel()
    await asyncio.gather(*workers, return_exceptions=True)
    # A worker that had not started yet leaves its taps behind.
    for gate in gates:
        _drop_taps(gate)
    _judging = asyncio.Lock()


async def _handle_taps(gate: _Gate) -> None:
    """A gate's worker. It is the only one that takes taps out, so while there are taps there is
    a worker. Nothing is awaited between the last look at them and the end."""
    loop = asyncio.get_running_loop()
    try:
        while gate.taps:
            tap = gate.taps[0]
            await _wait_for_its_photo(gate, tap)
            waited_ms = round((loop.time() - tap.arrived) * 1000)
            log.info("tap waited", extra={**_ids(tap.ev), "waited_ms": waited_ms})
            try:
                await tap.handle(tap.ev)
            except Exception:
                log.exception("waiting tap failed", extra=_ids(tap.ev))
            gate.taps.popleft()
    finally:
        # However it ended: taps that nobody will handle must not keep the gate busy.
        _drop_taps(gate)


def _drop_taps(gate: _Gate) -> None:
    """Give up the taps that are left, the one being handled included. Their drivers see nothing
    happen, so the log says why."""
    for tap in gate.taps:
        log.warning("tap dropped before it was handled", extra=_ids(tap.ev))
    gate.taps.clear()


async def _wait_for_its_photo(gate: _Gate, tap: _Tap) -> None:
    """It is this tap's turn: the ones before it have been handled. A photo that ends need not be
    the one it waits for (it was refused, or is the last vehicle's again), so each time one ends
    this looks again from the start."""
    now = asyncio.get_running_loop().time
    limit = tap.arrived + TAP_WAIT_MAX_S
    grace_over = min(now() + tap.grace_s, limit)
    while True:
        # Before the question: a photo that ends while it is being asked ends the wait below.
        gate.photo_ended.clear()
        expected = (
            gate.photos == 0 and now() < grace_over and await _expects_photo(tap, grace_over)
        )
        # After the question, with nothing awaited in between: one may have begun meanwhile.
        if gate.photos > 0 and now() < limit:
            until = limit
        elif expected:
            until = grace_over
        else:
            return
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout_at(until):
                await gate.photo_ended.wait()


async def _expects_photo(tap: _Tap, until: float) -> bool:
    """The tap's question. When it cannot be answered, or not by `until`, the tap is handled now:
    an error must not keep a barrier down (FR-1.5)."""
    if tap.expects is None:
        return False
    try:
        async with asyncio.timeout_at(until):
            return await tap.expects(tap.ev)
    except Exception:
        log.exception("could not tell whether a photo is still to come", extra=_ids(tap.ev))
        return False


def _ids(ev: CardEvent) -> dict[str, str]:
    return {"gate_id": ev.node_id, "event_id": str(ev.event_id)}
