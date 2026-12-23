"""The photos in progress at each gate - plan 5b.

In memory: the backend runs as one process, and what a restart loses is seconds old.
"""

import asyncio
from collections import defaultdict
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager


class _Gate:
    def __init__(self) -> None:
        #: Blocks entered and not yet left, those that wait their turn included.
        self.photos = 0
        self.turn = asyncio.Lock()


_gates: defaultdict[str, _Gate] = defaultdict(_Gate)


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


async def stop() -> None:
    """Forget every gate."""
    _gates.clear()
