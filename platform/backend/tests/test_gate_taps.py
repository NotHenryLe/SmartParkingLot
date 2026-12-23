"""The photos in progress at each gate - plan 5b. No database."""

import asyncio
import contextlib

import pytest

from app.services import gate_taps

GATE, OTHER = "gate-car-in", "gate-car-out"


@pytest.fixture(autouse=True)
async def forget_the_gates():
    yield
    await gate_taps.stop()


def photos(gate_id: str) -> int:
    """How many blocks of this gate count as in progress."""
    gate = gate_taps._gates.get(gate_id)
    return gate.photos if gate else 0


async def settle() -> None:
    """Let every task run until it waits."""
    for _ in range(5):
        await asyncio.sleep(0)


class Block:
    """One `capturing` block in its own task: it notes that it is inside, then waits to end."""

    def __init__(self, gate_id: str) -> None:
        self.inside = False
        self.end = asyncio.Event()
        self.task = asyncio.create_task(self._run(gate_id))

    async def _run(self, gate_id: str) -> None:
        async with gate_taps.capturing(gate_id):
            self.inside = True
            await self.end.wait()


async def test_blocks_of_one_gate_run_one_at_a_time():
    first, second, third = Block(GATE), Block(GATE), Block(GATE)
    await settle()
    assert [b.inside for b in (first, second, third)] == [True, False, False]
    # A block counts from the moment it is entered, also while it waits its turn.
    assert photos(GATE) == 3
    first.end.set()
    await settle()
    assert [b.inside for b in (second, third)] == [True, False]
    second.end.set()
    third.end.set()
    await asyncio.gather(first.task, second.task, third.task)
    assert third.inside
    assert photos(GATE) == 0


async def test_another_gate_does_not_wait():
    here, there = Block(GATE), Block(OTHER)
    await settle()
    assert here.inside and there.inside
    assert (photos(GATE), photos(OTHER)) == (1, 1)
    here.end.set()
    there.end.set()
    await asyncio.gather(here.task, there.task)


async def test_a_block_cancelled_inside_gives_up_its_place():
    first, second = Block(GATE), Block(GATE)
    await settle()
    first.task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await first.task
    await settle()
    assert second.inside
    assert photos(GATE) == 1
    second.end.set()
    await second.task
    assert photos(GATE) == 0


async def test_a_block_cancelled_while_it_waits_gives_up_its_place():
    first, second, third = Block(GATE), Block(GATE), Block(GATE)
    await settle()
    second.task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await second.task
    assert photos(GATE) == 2
    first.end.set()
    await settle()
    assert third.inside and not second.inside
    third.end.set()
    await asyncio.gather(first.task, third.task)
    assert photos(GATE) == 0


async def test_an_error_inside_gives_up_the_place():
    with pytest.raises(RuntimeError):
        async with gate_taps.capturing(GATE):
            raise RuntimeError("a photo that could not be handled")
    assert photos(GATE) == 0
    async with asyncio.timeout(1), gate_taps.capturing(GATE):
        assert photos(GATE) == 1


async def test_stop_forgets_every_gate():
    block = Block(GATE)
    await settle()
    await gate_taps.stop()
    assert photos(GATE) == 0
    # A block that was inside still ends cleanly, and does not count against a newer one.
    async with asyncio.timeout(1), gate_taps.capturing(GATE):
        block.end.set()
        await block.task
        assert photos(GATE) == 1
