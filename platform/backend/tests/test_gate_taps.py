"""The photos in progress at each gate and the taps that wait for them - plan 5b. No database."""

import asyncio
import contextlib
import logging
from datetime import UTC, datetime

import pytest
from sp_schemas import CardEvent, Direction, uuid7

from app import main
from app.api import gate_captures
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


# --- the taps that wait --------------------------------------------------------------------------


def tap(uid: str = "CARD-1", gate_id: str = GATE) -> CardEvent:
    return CardEvent(
        event_id=uuid7(), node_id=gate_id, ts=datetime.now(UTC), sim=True,
        card_uid=uid, direction=Direction.EXIT,
    )


class Engine:
    """Stands in for the session engine: the cards it was given, in order. Until `may_end` is
    set, it is still busy with the one it got last."""

    def __init__(self) -> None:
        self.cards: list[str] = []
        self.may_end = asyncio.Event()
        self.may_end.set()

    async def handle(self, ev: CardEvent) -> None:
        self.cards.append(ev.card_uid)
        await self.may_end.wait()


class Records:
    """Stands in for what the ingestor asks the database: whether the photo of a tap's vehicle is
    still to come. The answer waits until `may_answer` is set."""

    def __init__(self) -> None:
        self.photo_missing = True
        self.asked = 0
        self.may_answer = asyncio.Event()
        self.may_answer.set()

    async def expects(self, _ev: CardEvent) -> bool:
        self.asked += 1
        await self.may_answer.wait()
        return self.photo_missing


async def all_handled(gate_id: str = GATE) -> None:
    async with asyncio.timeout(5):
        while gate_taps.waiting(gate_id):
            await asyncio.sleep(0.01)


async def test_a_tap_waits_for_the_photo_in_progress():
    engine, photo = Engine(), Block(GATE)
    await settle()
    assert gate_taps.waiting(GATE)
    gate_taps.set_aside(tap(), engine.handle)
    await asyncio.sleep(0.1)
    assert engine.cards == []
    photo.end.set()
    await settle()
    assert engine.cards == ["CARD-1"]
    assert not gate_taps.waiting(GATE)


async def test_a_tap_waits_for_every_photo_in_progress():
    """A second one that came meanwhile is of the same vehicle: only one can stand there."""
    engine, first, second = Engine(), Block(GATE), Block(GATE)
    await settle()
    gate_taps.set_aside(tap(), engine.handle)
    first.end.set()
    await asyncio.sleep(0.05)
    assert engine.cards == []
    second.end.set()
    await settle()
    assert engine.cards == ["CARD-1"]


async def test_without_a_photo_the_tap_is_handled_after_its_grace():
    engine = Engine()
    gate_taps.set_aside(tap(), engine.handle, expects=Records().expects, grace_s=0.15)
    await asyncio.sleep(0.05)
    assert engine.cards == [] and gate_taps.waiting(GATE)
    await asyncio.sleep(0.2)
    assert engine.cards == ["CARD-1"] and not gate_taps.waiting(GATE)


async def test_a_photo_that_starts_within_the_grace_is_waited_for():
    engine = Engine()
    gate_taps.set_aside(tap(), engine.handle, expects=Records().expects, grace_s=0.1)
    await settle()
    photo = Block(GATE)
    await asyncio.sleep(0.2)
    assert engine.cards == []
    photo.end.set()
    await settle()
    assert engine.cards == ["CARD-1"]


async def test_its_photo_ends_the_grace():
    """Nothing is left to wait for."""
    engine, records = Engine(), Records()
    gate_taps.set_aside(tap(), engine.handle, expects=records.expects, grace_s=10)
    await settle()
    async with gate_taps.capturing(GATE):
        records.photo_missing = False
    await settle()
    assert engine.cards == ["CARD-1"]


async def test_a_photo_that_was_no_use_does_not_end_the_grace():
    """It was refused, or it was the last vehicle's again."""
    engine, records = Engine(), Records()
    gate_taps.set_aside(tap(), engine.handle, expects=records.expects, grace_s=0.15)
    await settle()
    for _ in range(2):
        async with gate_taps.capturing(GATE):
            pass
        await settle()
        assert engine.cards == []
    assert records.asked == 3
    # Nor does it start the grace again.
    await asyncio.sleep(0.2)
    assert engine.cards == ["CARD-1"]


async def test_after_a_photo_that_was_no_use_the_grace_may_be_over():
    engine, records, photo = Engine(), Records(), Block(GATE)
    await settle()
    gate_taps.set_aside(tap(), engine.handle, expects=records.expects, grace_s=0.05)
    await asyncio.sleep(0.1)
    # While a photo is in progress there is nothing to ask.
    assert engine.cards == [] and records.asked == 0
    photo.end.set()
    await settle()
    assert engine.cards == ["CARD-1"]


async def test_a_tap_whose_photo_is_already_there_does_not_wait():
    engine, records = Engine(), Records()
    records.photo_missing = False
    gate_taps.set_aside(tap(), engine.handle, expects=records.expects, grace_s=10)
    await settle()
    assert engine.cards == ["CARD-1"]


async def test_a_photo_that_ended_before_the_tap_does_not_end_its_grace():
    engine = Engine()
    async with gate_taps.capturing(GATE):
        pass
    gate_taps.set_aside(tap(), engine.handle, expects=Records().expects, grace_s=0.1)
    await settle()
    assert engine.cards == []
    await all_handled()
    assert engine.cards == ["CARD-1"]


async def test_the_grace_starts_when_the_taps_turn_comes():
    engine, records = Engine(), Records()
    engine.may_end.clear()
    gate_taps.set_aside(tap("CARD-1"), engine.handle)
    gate_taps.set_aside(tap("CARD-2"), engine.handle, expects=records.expects, grace_s=0.1)
    await asyncio.sleep(0.15)
    assert engine.cards == ["CARD-1"] and records.asked == 0
    engine.may_end.set()
    await settle()
    # It came longer ago than its grace, and waits all the same: its vehicle is next only now.
    assert engine.cards == ["CARD-1"] and records.asked == 1
    await asyncio.sleep(0.15)
    assert engine.cards == ["CARD-1", "CARD-2"]


async def test_a_photo_that_begins_and_ends_during_the_question_is_not_missed():
    """The answer is from before it."""
    engine, records = Engine(), Records()
    records.may_answer.clear()
    gate_taps.set_aside(tap(), engine.handle, expects=records.expects, grace_s=10)
    await settle()
    assert records.asked == 1
    async with gate_taps.capturing(GATE):
        pass
    records.may_answer.set()
    await records.may_answer.wait()
    await settle()
    # Asked again at once, not when the grace is over.
    assert records.asked == 2 and engine.cards == []
    async with gate_taps.capturing(GATE):
        records.photo_missing = False
    await settle()
    assert engine.cards == ["CARD-1"]


async def test_a_photo_that_begins_during_the_question_is_waited_for():
    """Whatever the answer is: the camera is back, although its outage alert was still open."""
    engine, records = Engine(), Records()
    records.photo_missing = False
    records.may_answer.clear()
    gate_taps.set_aside(tap(), engine.handle, expects=records.expects, grace_s=0.1)
    await settle()
    photo = Block(GATE)
    await settle()
    records.may_answer.set()
    await asyncio.sleep(0.15)
    assert engine.cards == []
    photo.end.set()
    await settle()
    assert engine.cards == ["CARD-1"]


async def test_a_question_that_fails_does_not_hold_the_tap(caplog):
    engine, asked = Engine(), tap()

    async def fails(_ev):
        raise RuntimeError("the database is gone")

    with caplog.at_level(logging.ERROR, logger="app.services.gate_taps"):
        gate_taps.set_aside(asked, engine.handle, expects=fails, grace_s=10)
        await settle()
    assert engine.cards == ["CARD-1"]
    [line] = caplog.records
    assert line.getMessage() == "could not tell whether a photo is still to come"
    assert (line.gate_id, line.event_id) == (GATE, str(asked.event_id))
    assert "the database is gone" in line.exc_text


def test_the_limits_are_the_ones_the_design_gives():
    """Spec 2026-12-23 section 15. The other tests set shorter ones."""
    assert gate_taps.TAP_WAIT_MAX_S == 20.0
    assert gate_captures.BODY_LIMIT_S == 10.0


async def test_a_question_without_an_answer_does_not_hold_the_tap(monkeypatch, caplog):
    """A database that is there and does not answer. The tap's 20 s hold for the question too."""
    monkeypatch.setattr(gate_taps, "TAP_WAIT_MAX_S", 0.1)
    engine, records = Engine(), Records()
    records.may_answer.clear()
    with caplog.at_level(logging.ERROR, logger="app.services.gate_taps"):
        gate_taps.set_aside(tap(), engine.handle, expects=records.expects, grace_s=10)
        await asyncio.sleep(0.05)
        assert engine.cards == []
        await asyncio.sleep(0.15)
    assert engine.cards == ["CARD-1"]
    [line] = caplog.records
    assert line.getMessage() == "could not tell whether a photo is still to come"


async def test_a_card_that_already_waits_is_dropped(caplog):
    engine, photo = Engine(), Block(GATE)
    await settle()
    first, again = tap(), tap()
    with caplog.at_level(logging.INFO, logger="app.services.gate_taps"):
        gate_taps.set_aside(first, engine.handle)
        gate_taps.set_aside(again, engine.handle)
    [line] = caplog.records
    assert line.getMessage() == "tap dropped, this card already waits"
    assert (line.gate_id, line.event_id) == (GATE, str(again.event_id))
    photo.end.set()
    await all_handled()
    assert engine.cards == ["CARD-1"]


async def test_a_card_whose_tap_is_being_handled_is_dropped_too():
    engine = Engine()
    engine.may_end.clear()
    gate_taps.set_aside(tap(), engine.handle)
    await settle()
    assert engine.cards == ["CARD-1"] and gate_taps.waiting(GATE)
    gate_taps.set_aside(tap(), engine.handle)
    engine.may_end.set()
    await all_handled()
    assert engine.cards == ["CARD-1"]
    # Handled, it no longer waits: the next tap of this card is a new one.
    gate_taps.set_aside(tap(), engine.handle)
    await all_handled()
    assert engine.cards == ["CARD-1", "CARD-1"]


async def test_two_cards_keep_their_order():
    engine, photo = Engine(), Block(GATE)
    engine.may_end.clear()
    await settle()
    gate_taps.set_aside(tap("CARD-1"), engine.handle)
    gate_taps.set_aside(tap("CARD-2"), engine.handle)
    photo.end.set()
    await settle()
    # One after the other, not both at once.
    assert engine.cards == ["CARD-1"]
    engine.may_end.set()
    await all_handled()
    assert engine.cards == ["CARD-1", "CARD-2"]


async def test_another_gate_waits_for_nothing():
    engine, photo = Engine(), Block(GATE)
    await settle()
    gate_taps.set_aside(tap("CARD-1"), engine.handle)
    assert gate_taps.waiting(GATE)
    assert not gate_taps.waiting(OTHER)
    gate_taps.set_aside(tap("CARD-2", OTHER), engine.handle)
    await settle()
    assert engine.cards == ["CARD-2"]
    photo.end.set()
    await all_handled()


async def test_asking_about_a_gate_does_not_remember_it():
    """The id comes from an MQTT message, so anything can be in it."""
    assert not gate_taps.waiting("no-such-gate")
    assert "no-such-gate" not in gate_taps._gates


async def test_a_photo_that_never_ends_does_not_hold_the_tap(monkeypatch):
    monkeypatch.setattr(gate_taps, "TAP_WAIT_MAX_S", 0.1)
    engine, _photo = Engine(), Block(GATE)
    await settle()
    gate_taps.set_aside(tap("CARD-1"), engine.handle)
    await asyncio.sleep(0.05)
    assert engine.cards == []
    await asyncio.sleep(0.15)
    assert engine.cards == ["CARD-1"]
    # The grace counts towards the same limit.
    gate_taps.set_aside(tap("CARD-2", OTHER), engine.handle, expects=Records().expects, grace_s=10)
    await asyncio.sleep(0.2)
    assert engine.cards == ["CARD-1", "CARD-2"]


async def test_a_tap_behind_another_waits_from_its_own_arrival(monkeypatch):
    monkeypatch.setattr(gate_taps, "TAP_WAIT_MAX_S", 0.1)
    engine, _photo = Engine(), Block(GATE)
    engine.may_end.clear()
    await settle()
    gate_taps.set_aside(tap("CARD-1"), engine.handle)
    gate_taps.set_aside(tap("CARD-2"), engine.handle, expects=Records().expects, grace_s=10)
    await asyncio.sleep(0.2)
    assert engine.cards == ["CARD-1"]
    engine.may_end.set()
    await settle()
    # Its time ran out behind the first one: it does not start to wait now.
    assert engine.cards == ["CARD-1", "CARD-2"]


async def test_an_error_in_one_tap_does_not_stop_the_next(caplog):
    engine, photo = Engine(), Block(GATE)
    await settle()
    broken = tap("CARD-1")

    async def fails(_ev):
        raise RuntimeError("the engine failed")

    gate_taps.set_aside(broken, fails)
    gate_taps.set_aside(tap("CARD-2"), engine.handle)
    photo.end.set()
    with caplog.at_level(logging.ERROR, logger="app.services.gate_taps"):
        await all_handled()
    assert engine.cards == ["CARD-2"]
    [line] = caplog.records
    assert line.getMessage() == "waiting tap failed"
    assert (line.gate_id, line.event_id) == (GATE, str(broken.event_id))
    assert "the engine failed" in line.exc_text


def dropped(caplog) -> list[tuple[str, str]]:
    """The gate and the event of each tap that was given up, one line for each."""
    message = "tap dropped before it was handled"
    return [(r.gate_id, r.event_id) for r in caplog.records if r.getMessage() == message]


async def test_a_worker_that_is_cancelled_leaves_its_gate_free(caplog):
    """Nothing but stop() does it. Whatever does: a gate must not stay busy."""
    engine = Engine()
    engine.may_end.clear()
    taps = [tap("CARD-1"), tap("CARD-2")]
    for waiting in taps:
        gate_taps.set_aside(waiting, engine.handle)
    await settle()
    worker = gate_taps._gates[GATE].worker
    worker.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await worker
    assert not gate_taps.waiting(GATE)
    assert dropped(caplog) == [(GATE, str(ev.event_id)) for ev in taps]
    engine.may_end.set()
    gate_taps.set_aside(tap("CARD-1"), engine.handle)
    await all_handled()
    assert engine.cards == ["CARD-1", "CARD-1"]


async def test_a_tap_that_waited_says_how_long(caplog):
    engine = Engine()
    waited = tap()
    with caplog.at_level(logging.INFO, logger="app.services.gate_taps"):
        gate_taps.set_aside(waited, engine.handle, expects=Records().expects, grace_s=0.1)
        await all_handled()
    [line] = caplog.records
    assert line.getMessage() == "tap waited"
    assert (line.gate_id, line.event_id) == (GATE, str(waited.event_id))
    assert 80 <= line.waited_ms < 1000


async def test_after_stop_nothing_is_handled(caplog):
    engine, photo = Engine(), Block(GATE)
    await settle()
    taps = [tap("CARD-1"), tap("CARD-2", OTHER), tap("CARD-3", "gate-moto-out")]
    gate_taps.set_aside(taps[0], engine.handle)
    gate_taps.set_aside(taps[1], engine.handle, expects=Records().expects, grace_s=0.05)
    await settle()
    # Its worker has not even started when the server stops.
    gate_taps.set_aside(taps[2], engine.handle)
    await gate_taps.stop()
    assert sorted(dropped(caplog)) == sorted((ev.node_id, str(ev.event_id)) for ev in taps)
    photo.end.set()
    await asyncio.sleep(0.1)
    assert engine.cards == []
    assert not any(gate_taps.waiting(g) for g in (GATE, OTHER, "gate-moto-out"))


async def test_stop_waits_for_the_tap_being_handled_to_end():
    """Its database session closes before the lifespan closes the database."""
    ended = []

    async def handle(_ev):
        try:
            await asyncio.sleep(60)
        finally:
            await settle()
            ended.append(True)

    gate_taps.set_aside(tap(), handle)
    await settle()
    async with asyncio.timeout(1):
        await gate_taps.stop()
    assert ended == [True]


def test_the_module_works_again_on_another_event_loop():
    """What asyncio locks do not: they belong to the loop that first had to wait on them."""

    async def one_run() -> list[str]:
        engine, photo = Engine(), Block(GATE)

        async def handle(ev):
            async with gate_taps.one_at_a_time():
                await engine.handle(ev)

        engine.may_end.clear()
        await settle()
        gate_taps.set_aside(tap("CARD-1"), handle)
        gate_taps.set_aside(tap("CARD-2", OTHER), handle)
        await settle()
        photo.end.set()
        await settle()
        # Both taps are due, and one waits for the other.
        assert engine.cards == ["CARD-2"]
        engine.may_end.set()
        await all_handled()
        engine.may_end.clear()
        gate_taps.set_aside(tap("CARD-3"), handle)
        gate_taps.set_aside(tap("CARD-4", OTHER), handle)
        await settle()
        await gate_taps.stop()
        return engine.cards

    for _ in range(2):
        assert asyncio.run(one_run()) == ["CARD-2", "CARD-1", "CARD-3"]


async def test_the_server_stops_the_taps_between_mqtt_and_the_database(monkeypatch):
    order: list[str] = []

    def noted(name: str):
        async def step(*_args, **_kwargs) -> None:
            order.append(name)

        return step

    monkeypatch.setattr(main.mqtt, "start", noted("mqtt starts"))
    monkeypatch.setattr(main.mqtt, "stop", noted("mqtt stops"))
    monkeypatch.setattr(main.scheduler, "start", lambda _tasks: None)
    monkeypatch.setattr(main.availability, "refresh", noted("refresh"))
    monkeypatch.setattr(main.gate_capture, "gates_without_secret", noted("gates"))
    monkeypatch.setattr(gate_taps, "stop", noted("taps stop"))
    monkeypatch.setattr(main.bus, "close_redis", noted("redis closes"))
    monkeypatch.setattr(main, "dispose_engines", noted("database closes"))
    async with main.lifespan(main.app):
        order.clear()
    assert order == ["mqtt stops", "taps stop", "redis closes", "database closes"]
