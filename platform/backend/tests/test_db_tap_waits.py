"""A card tap waits for the photo of its vehicle (plan 5b), against spl_pytest: the taps come in
over MQTT (ingestor.handle), the photos through their route. The wait itself, without a database,
is in test_gate_taps.py."""

import asyncio
import logging
from datetime import UTC, datetime
from itertools import product

import pytest
from sp_schemas import (
    AlertKind,
    CardEvent,
    Direction,
    ExitHoldReason,
    PlateIssue,
    SessionStatus,
    uuid7,
)
from sqlalchemy import delete, text

from app.api import gate_captures
from app.config import settings
from app.core import bus
from app.db import WorkerSessionLocal
from app.models import Alert, Card, Detection, Node, ParkingSession
from app.services import gate_taps, ingestor, session_engine
from app.services.recognizer_client import RecognizerUnavailable

from .db_helpers import (
    CAR,
    IN,
    OUT,
    ROOMY,
    Recognizer,
    accepted,
    add_tag,
    auth_headers,
    backend_pid,
    bearer,
    capture,
    configure,
    data,
    photo,
    post,
    rows,
    wait_until_blocked_by,
)
from .recognition_fixtures import analysis, plate_analysis, vehicle_analysis
from .test_db_exit_answer import ok, release

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("photo_gates")]

MOTO_IN, MOTO_OUT = "gate-moto-in", "gate-moto-out"
GRACE_S = 0.3


@pytest.fixture(autouse=True)
def mqtt_input(photo_gates, monkeypatch):
    """No redis behind the check for a repeated event, and a short grace."""

    async def never(_event_id):
        return False

    monkeypatch.setattr(bus, "seen_before", never)
    monkeypatch.setattr(settings, "exit_capture_grace_s", GRACE_S)


@pytest.fixture
def no_hurry(mqtt_input, monkeypatch):
    """A grace that does not run out: for a test in which a photo ends every wait."""
    monkeypatch.setattr(settings, "exit_capture_grace_s", 8.0)


def card_event(gate: str, uid: str) -> CardEvent:
    direction = Direction.ENTRY if gate in (IN, MOTO_IN) else Direction.EXIT
    return CardEvent(
        event_id=uuid7(), node_id=gate, ts=datetime.now(UTC), card_uid=uid, direction=direction
    )


async def tap(gate: str, uid: str) -> None:
    """A tap as the gate publishes it. Back when the MQTT handler is, so not always handled."""
    payload = card_event(gate, uid).model_dump_json().encode()
    await ingestor.handle(f"spl/v1/gate/{gate}/card", payload)


async def handled(*gates: str) -> None:
    """Wait until no tap waits at these gates."""
    async with asyncio.timeout(10):
        for gate in gates:
            while gate_taps.waiting(gate):
                await asyncio.sleep(0.01)


def show(recognizer: Recognizer, plate: str, **read) -> None:
    """From now on the photos show a car with this plate; `read` overrides how it was read."""
    plates = [plate_analysis(raw=plate, norm=plate, display=plate, **read)]
    recognizer.result = analysis(vehicles=[vehicle_analysis(plates=plates)])


async def the_session(uid: str) -> ParkingSession:
    [ps] = await rows(ParkingSession, ParkingSession.card_uid == uid)
    return ps


async def enter(recognizer: Recognizer, uid: str = "CARD-1", plate: str = "51K12345") -> None:
    """A vehicle goes in: its photo, then its card, which has nothing to wait for."""
    show(recognizer, plate)
    await accepted(IN)
    await tap(IN, uid)
    assert not gate_taps.waiting(IN)
    ps = await the_session(uid)
    assert (ps.status, ps.plate_in) == (SessionStatus.OPEN, plate)


class Reading:
    """A photo that is with the recognizer until the block ends, and is stored after it."""

    def __init__(self, recognizer: Recognizer, *gates: str) -> None:
        self.recognizer, self.gates = recognizer, gates

    async def __aenter__(self) -> None:
        self.recognizer.may_answer.clear()
        before = len(self.recognizer.limits)
        self.photos = [asyncio.create_task(accepted(gate)) for gate in self.gates]
        await self.recognizer.asked(before + len(self.gates))

    async def __aexit__(self, *_exc) -> None:
        self.recognizer.may_answer.set()
        await asyncio.gather(*self.photos)
        await handled(*self.gates)


def waits(caplog) -> list[int]:
    """How long each tap that was set aside had waited, in milliseconds."""
    return [r.waited_ms for r in caplog.records if r.getMessage() == "tap waited"]


# --- at the exit ---------------------------------------------------------------------------------


async def test_a_tap_during_the_reading_is_judged_on_the_photo(recognizer, commands):
    await enter(recognizer)
    commands.clear()
    show(recognizer, "51K67890")
    async with Reading(recognizer, OUT):
        await tap(OUT, "CARD-1")
        # The handler is back and the lot's other messages go on; nothing is decided yet.
        assert gate_taps.waiting(OUT)
        assert (await the_session("CARD-1")).exit_gate is None
    ps = await the_session("CARD-1")
    assert (ps.status, ps.exit_hold_reason) == (SessionStatus.OPEN, ExitHoldReason.PLATE_MISMATCH)
    assert (ps.plate_out, ps.exit_capture_missing) == ("51K67890", False)
    assert commands == []


async def test_a_tap_just_before_the_photo_is_judged_on_it(recognizer):
    await enter(recognizer)
    show(recognizer, "51K67890")
    await tap(OUT, "CARD-1")
    assert gate_taps.waiting(OUT)
    await asyncio.sleep(0.1)
    await accepted(OUT)
    await handled(OUT)
    ps = await the_session("CARD-1")
    assert (ps.status, ps.exit_hold_reason) == (SessionStatus.OPEN, ExitHoldReason.PLATE_MISMATCH)
    assert ps.exit_capture_missing is False
    assert await rows(Alert, Alert.kind == AlertKind.EXIT_CAMERA_OUTAGE) == []


async def test_a_tap_after_the_photo_does_not_wait(recognizer, caplog):
    await enter(recognizer)
    await accepted(OUT)
    with caplog.at_level(logging.INFO, logger="app.services.gate_taps"):
        await tap(OUT, "CARD-1")
    assert not gate_taps.waiting(OUT)
    ps = await the_session("CARD-1")
    assert (ps.status, ps.exit_capture_missing) == (SessionStatus.CLOSED, False)
    assert waits(caplog) == []


async def test_a_dead_camera_costs_one_wait(recognizer, caplog, commands):
    await enter(recognizer, "CARD-1", "51K12345")
    await enter(recognizer, "CARD-2", "51K67890")
    commands.clear()
    with caplog.at_level(logging.INFO, logger="app.services.gate_taps"):
        await tap(OUT, "CARD-1")
        assert gate_taps.waiting(OUT)
        await handled(OUT)
        first = await the_session("CARD-1")
        assert (first.status, first.exit_capture_missing) == (SessionStatus.CLOSED, True)

        await tap(OUT, "CARD-2")
        assert not gate_taps.waiting(OUT)
    second = await the_session("CARD-2")
    assert (second.status, second.exit_capture_missing) == (SessionStatus.CLOSED, True)
    assert [c[3] for c in commands] == [first.id, second.id]
    assert len(await rows(Alert, Alert.kind == AlertKind.EXIT_CAMERA_OUTAGE)) == 1
    [waited_ms] = waits(caplog)
    assert waited_ms >= GRACE_S * 900


async def test_two_waiting_vehicles_leave_each_on_its_own_photo(recognizer, no_hurry):
    """The second card is tapped behind the first, before either photo."""
    await enter(recognizer, "CARD-1", "51K12345")
    await enter(recognizer, "CARD-2", "51K67890")
    await tap(OUT, "CARD-1")
    await tap(OUT, "CARD-2")
    show(recognizer, "51K12345")
    await accepted(OUT)
    async with asyncio.timeout(5):
        while (first := await the_session("CARD-1")).status is SessionStatus.OPEN:
            await asyncio.sleep(0.01)
    assert (first.plate_out, first.exit_capture_missing) == ("51K12345", False)
    assert gate_taps.waiting(OUT)
    show(recognizer, "51K67890")
    await accepted(OUT)
    await handled(OUT)
    second = await the_session("CARD-2")
    assert (second.status, second.plate_out) == (SessionStatus.CLOSED, "51K67890")
    assert second.exit_capture_missing is False
    assert await rows(Alert, Alert.kind == AlertKind.EXIT_CAMERA_OUTAGE) == []


async def test_a_refused_photo_leaves_time_for_the_next(recognizer, no_hurry):
    await enter(recognizer)
    await tap(OUT, "CARD-1")
    assert (await photo(OUT, data=b"not a picture")).status_code == 415
    await accepted(OUT)
    await handled(OUT)
    ps = await the_session("CARD-1")
    assert (ps.status, ps.plate_out) == (SessionStatus.CLOSED, "51K12345")
    assert ps.exit_capture_missing is False


async def test_the_last_vehicles_photo_sent_again_is_not_this_ones(recognizer, no_hurry):
    """The camera got no answer the first time, and sends it when the next vehicle is there."""
    await enter(recognizer, "CARD-1", "51K12345")
    await enter(recognizer, "CARD-2", "51K67890")
    show(recognizer, "51K12345")
    event_id = uuid7()
    await accepted(OUT, event_id)
    await tap(OUT, "CARD-1")
    assert (await the_session("CARD-1")).status is SessionStatus.CLOSED
    await tap(OUT, "CARD-2")
    await accepted(OUT, event_id)
    show(recognizer, "51K67890")
    await accepted(OUT)
    await handled(OUT)
    ps = await the_session("CARD-2")
    assert (ps.status, ps.plate_out) == (SessionStatus.CLOSED, "51K67890")
    assert ps.exit_capture_missing is False


async def leaves_on_its_own_photo(recognizer: Recognizer, uid: str, plate: str) -> None:
    """The tap comes just before the photo, with nothing of its own at the exit yet."""
    await tap(OUT, uid)
    assert gate_taps.waiting(OUT)
    show(recognizer, plate)
    await accepted(OUT)
    await handled(OUT)
    ps = await the_session(uid)
    assert (ps.status, ps.plate_out) == (SessionStatus.CLOSED, plate)
    assert ps.exit_capture_missing is False


async def judged_on_its_photo(recognizer: Recognizer, uid: str, plate: str) -> ParkingSession:
    """The usual order: the photo, then the tap. Never an outage, whatever is decided."""
    show(recognizer, plate)
    await accepted(OUT)
    await tap(OUT, uid)
    await handled(OUT)
    ps = await the_session(uid)
    assert (ps.plate_out, ps.exit_capture_missing) == (plate, False)
    return ps


async def test_a_photo_that_comes_after_all_costs_the_next_vehicle_a_wait(recognizer, monkeypatch):
    """The first one left as an outage. Its photo arrives, and the next driver taps early."""
    await enter(recognizer, "CARD-1", "51K12345")
    await enter(recognizer, "CARD-2", "51K67890")
    await tap(OUT, "CARD-1")
    await handled(OUT)
    first = await the_session("CARD-1")
    assert (first.status, first.exit_capture_missing) == (SessionStatus.CLOSED, True)
    show(recognizer, "51K12345")
    await accepted(OUT)
    monkeypatch.setattr(settings, "exit_capture_grace_s", 8.0)
    await leaves_on_its_own_photo(recognizer, "CARD-2", "51K67890")


@pytest.mark.parametrize("seen", ["its plate", "a weak read", "no plate"])
async def test_a_second_photo_of_a_car_that_drives_off_costs_a_wait(recognizer, no_hurry, seen):
    await enter(recognizer, "CARD-1", "51K12345")
    await enter(recognizer, "CARD-2", "51K67890")
    assert (await judged_on_its_photo(recognizer, "CARD-1", "51K12345")).exit_ts is not None
    if seen == "a weak read":
        # Of the next one's plate even: the exit would not trust it either.
        show(recognizer, "51K67890", conf=0.1)
    if seen == "no plate":
        recognizer.result = analysis(vehicles=[vehicle_analysis(plates=[])])
    await accepted(OUT)
    await leaves_on_its_own_photo(recognizer, "CARD-2", "51K67890")


async def test_a_second_photo_of_a_vehicle_held_for_its_plate_costs_a_wait(
    recognizer, monkeypatch
):
    await enter(recognizer, "CARD-1", "51K12345")
    await enter(recognizer, "CARD-2", "51K67890")
    held = await judged_on_its_photo(recognizer, "CARD-1", "51K99999")
    assert held.exit_hold_reason is ExitHoldReason.PLATE_MISMATCH
    await accepted(OUT)
    ok(await release(held.id, await auth_headers()))
    monkeypatch.setattr(settings, "exit_capture_grace_s", 8.0)
    await leaves_on_its_own_photo(recognizer, "CARD-2", "51K67890")


async def test_the_plate_of_a_tag_is_the_one_waited_for(recognizer, no_hurry):
    """It stands in for a plate the entry could not read."""
    await add_tag("CARD-2", "51K67890", CAR)
    await enter(recognizer, "CARD-1", "51K12345")
    recognizer.result = analysis(vehicles=[vehicle_analysis(plates=[])])
    await accepted(IN)
    await tap(IN, "CARD-2")
    await judged_on_its_photo(recognizer, "CARD-1", "51K12345")
    await accepted(OUT)
    await leaves_on_its_own_photo(recognizer, "CARD-2", "51K67890")


async def test_a_leftover_photo_never_opens_the_barrier(recognizer, caplog):
    """Nothing else comes: the vehicle waits its moment, and is held as it would have been."""
    await enter(recognizer, "CARD-1", "51K12345")
    await enter(recognizer, "CARD-2", "51K67890")
    await judged_on_its_photo(recognizer, "CARD-1", "51K12345")
    await accepted(OUT)
    with caplog.at_level(logging.INFO, logger="app.services.gate_taps"):
        await tap(OUT, "CARD-2")
        assert gate_taps.waiting(OUT)
        await handled(OUT)
    ps = await the_session("CARD-2")
    assert (ps.status, ps.exit_hold_reason) == (SessionStatus.OPEN, ExitHoldReason.PLATE_MISMATCH)
    assert (ps.plate_out, ps.exit_capture_missing) == ("51K12345", False)
    [waited_ms] = waits(caplog)
    assert waited_ms >= GRACE_S * 900


@pytest.mark.parametrize(
    ("first_shows", "second_shows", "second_leaves"),
    [
        ("51K67890", "51K67890", True),
        ("51K67890", "51K12345", False),
        ("51K12345", "51K12345", False),
    ],
    ids=["owner of the copied plate", "swapped cards", "plate of the one that just left"],
)
async def test_a_photo_is_never_taken_for_another_vehicles(
    recognizer, first_shows, second_shows, second_leaves
):
    """Each vehicle's photo shows a plate that belongs to the other session too. Whoever stands
    there is judged on it."""
    await enter(recognizer, "CARD-1", "51K12345")
    await enter(recognizer, "CARD-2", "51K67890")
    await judged_on_its_photo(recognizer, "CARD-1", first_shows)
    second = await judged_on_its_photo(recognizer, "CARD-2", second_shows)
    if second_leaves:
        assert second.status is SessionStatus.CLOSED
    else:
        assert second.exit_hold_reason is ExitHoldReason.PLATE_MISMATCH


async def test_a_photo_that_was_not_analysed_is_not_waited_out(recognizer, no_hurry):
    """The camera works, the model does not: that never keeps a barrier down."""
    await enter(recognizer)
    recognizer.error = RecognizerUnavailable("down")
    await accepted(OUT)
    await tap(OUT, "CARD-1")
    assert not gate_taps.waiting(OUT)
    ps = await the_session("CARD-1")
    assert (ps.status, ps.exit_capture_missing) == (SessionStatus.CLOSED, True)


async def test_a_leftover_is_not_waited_out_during_an_outage(recognizer, no_hurry):
    await enter(recognizer, "CARD-1", "51K12345")
    await enter(recognizer, "CARD-2", "51K67890")
    show(recognizer, "51K99999")
    await accepted(OUT)
    recognizer.error = RecognizerUnavailable("down")
    await accepted(OUT)
    await tap(OUT, "CARD-1")
    assert (await the_session("CARD-1")).exit_capture_missing is True
    await tap(OUT, "CARD-2")
    assert not gate_taps.waiting(OUT)
    ps = await the_session("CARD-2")
    assert (ps.plate_out, ps.exit_hold_reason) == ("51K99999", ExitHoldReason.PLATE_MISMATCH)


async def test_an_unknown_card_does_not_wait_when_a_photo_is_there(recognizer, no_hurry):
    await accepted(OUT)
    await tap(OUT, "CARD-1")
    assert not gate_taps.waiting(OUT)
    assert len(await rows(Alert, Alert.kind == AlertKind.UNKNOWN_CARD)) == 1


async def test_a_held_vehicle_does_not_wait_for_its_next_photo(recognizer, monkeypatch):
    await enter(recognizer)
    held = await judged_on_its_photo(recognizer, "CARD-1", "51K67890")
    await accepted(OUT)
    monkeypatch.setattr(settings, "exit_capture_grace_s", 8.0)
    await tap(OUT, "CARD-1")
    assert not gate_taps.waiting(OUT)
    assert (await the_session("CARD-1")).model_dump() == held.model_dump()


async def test_a_vehicle_that_came_in_without_a_plate_is_held_at_once(recognizer, no_hurry):
    """No photo at the exit can match what the entry did not read."""
    show(recognizer, "51K12345", conf=0.1)
    await accepted(IN)
    await tap(IN, "CARD-1")
    show(recognizer, "51K67890")
    await accepted(OUT)
    await tap(OUT, "CARD-1")
    assert not gate_taps.waiting(OUT)
    ps = await the_session("CARD-1")
    assert ps.exit_hold_reason is ExitHoldReason.PLATE_UNREADABLE


#: What a photo at the exit can be for the vehicle that taps: it shows the plate, or another one,
#: or none that can be read, or was not analysed.
PHOTOS = {
    "R": {"plate": "51K12345"},
    "W": {"plate": "51K67890"},
    "U": {"plate": "51K12345", "conf": 0.1},
    "F": {"plate": None, "issues": [PlateIssue.INFERENCE_FAILED]},
}


async def ends_held(read: bool, before: str, after: str) -> bool:
    """Whether the barrier stays down for a vehicle whose plate the entry did or did not `read`,
    with these photos before its tap and after it. The wait of gate_taps, without the clock: the
    question is asked first and again after each photo."""
    async with WorkerSessionLocal() as db:
        for table in (Detection, Alert, ParkingSession):
            await db.execute(delete(table))
        ps = ParkingSession(
            card_uid="CARD-1", status=SessionStatus.OPEN, vehicle_class=CAR, entry_gate=IN,
            entry_ts=datetime.now(UTC), plate_in="51K12345", plate_in_readable=read,
        )
        db.add(ps)
        await db.commit()
    for kind in before:
        await capture(OUT, Direction.EXIT, **PHOTOS[kind])
    ev = card_event(OUT, "CARD-1")
    for kind in after:
        async with WorkerSessionLocal() as db:
            if not await session_engine.capture_expected(db, ev):
                break
        await capture(OUT, Direction.EXIT, **PHOTOS[kind])
    async with WorkerSessionLocal() as db:
        await session_engine.on_card_event(db, ev, ROOMY)
    return session_engine.is_held(await the_session("CARD-1"))


@pytest.mark.parametrize("read", [True, False], ids=["plate read", "no plate at the entry"])
async def test_waiting_opens_only_on_a_photo_of_the_right_plate(read):
    """Every order of up to two photos around one tap. Without the wait for a better photo the
    exit was judged on the newest one there, or else on the first that came. What that held stays
    held, unless the expected plate is seen after the tap."""
    async with WorkerSessionLocal() as db:
        db.add(Card(uid="CARD-1"))
        await db.commit()
    wrong = []
    for photos in (order for n in range(3) for order in product(PHOTOS, repeat=n)):
        for tapped in range(len(photos) + 1):
            before, after = "".join(photos[:tapped]), "".join(photos[tapped:])
            judged_on = before[-1:] or after[:1] or "F"
            held = judged_on in ("WU" if read else "RWU")
            if read and "R" in after:
                held = False
            if await ends_held(read, before, after) is not held:
                wrong.append(f"{before}|{after}")
    assert wrong == []


async def test_a_photo_that_begins_while_the_handler_looks_is_waited_for(recognizer, monkeypatch):
    """The camera is back, and its outage alert is still open: that is why the answer is no."""
    await enter(recognizer, "CARD-1", "51K12345")
    await enter(recognizer, "CARD-2", "51K67890")
    await tap(OUT, "CARD-1")
    await handled(OUT)
    show(recognizer, "51K67890")
    reading = Reading(recognizer, OUT)
    answers = []

    async def a_photo_begins(session, ev):
        await reading.__aenter__()
        answers.append(await capture_expected(session, ev))
        return answers[-1]

    capture_expected = session_engine.capture_expected
    with monkeypatch.context() as patch:
        patch.setattr(session_engine, "capture_expected", a_photo_begins)
        await tap(OUT, "CARD-2")
    assert answers == [False]
    waited = gate_taps.waiting(OUT)
    before = await the_session("CARD-2")
    await reading.__aexit__()
    assert waited and before.exit_gate is None
    ps = await the_session("CARD-2")
    assert (ps.status, ps.plate_out) == (SessionStatus.CLOSED, "51K67890")
    assert ps.exit_capture_missing is False


async def test_a_dead_camera_costs_one_wait_for_all_that_wait(recognizer, caplog, monkeypatch):
    await enter(recognizer, "CARD-1", "51K12345")
    await enter(recognizer, "CARD-2", "51K67890")
    with caplog.at_level(logging.INFO, logger="app.services.gate_taps"):
        await tap(OUT, "CARD-1")
        # The second one's grace is long, so that nobody can take it for the first one's.
        monkeypatch.setattr(settings, "exit_capture_grace_s", 8.0)
        await tap(OUT, "CARD-2")
        await handled(OUT)
    for uid in ("CARD-1", "CARD-2"):
        ps = await the_session(uid)
        assert (ps.status, ps.exit_capture_missing) == (SessionStatus.CLOSED, True)
    assert len(await rows(Alert, Alert.kind == AlertKind.EXIT_CAMERA_OUTAGE)) == 1
    first, second = waits(caplog)
    assert GRACE_S * 900 <= first and second < 5000


async def test_a_photo_that_breaks_off_frees_the_tap(recognizer, monkeypatch):
    """Review Focus 3: the camera loses its power in the middle of an upload."""
    await enter(recognizer)
    monkeypatch.setattr(gate_captures, "BODY_LIMIT_S", 0.3)
    being_read = asyncio.Event()

    async def stops_sending():
        yield b"--b\r\nContent-Disp"
        being_read.set()
        await asyncio.sleep(60)

    headers = {**bearer(OUT), "Content-Type": "multipart/form-data; boundary=b"}
    upload = asyncio.create_task(post(OUT, headers, content=stops_sending()))
    await being_read.wait()
    await tap(OUT, "CARD-1")
    assert gate_taps.waiting(OUT)
    assert (await upload).status_code == 408
    await handled(OUT)
    ps = await the_session("CARD-1")
    assert (ps.status, ps.exit_capture_missing) == (SessionStatus.CLOSED, True)


async def test_a_driver_who_taps_twice_leaves_once(recognizer, events):
    """Review Focus 2. Without the drop the second tap finds the session closed."""
    await enter(recognizer)
    async with Reading(recognizer, OUT):
        await tap(OUT, "CARD-1")
        await tap(OUT, "CARD-1")
    assert (await the_session("CARD-1")).status is SessionStatus.CLOSED
    assert len(data(events, "session_closed")) == 1
    assert await rows(Alert, Alert.kind == AlertKind.UNKNOWN_CARD) == []


async def test_a_held_vehicle_stays_held_when_its_driver_taps_again(recognizer, events):
    await enter(recognizer)
    show(recognizer, "51K67890")
    await accepted(OUT)
    await tap(OUT, "CARD-1")
    await handled(OUT)
    held = await the_session("CARD-1")
    assert held.exit_hold_reason is ExitHoldReason.PLATE_MISMATCH
    events.clear()
    # The photo belongs to the first tap, so the camera gets its moment. Then nothing changes.
    await tap(OUT, "CARD-1")
    assert gate_taps.waiting(OUT)
    await handled(OUT)
    assert (await the_session("CARD-1")).model_dump() == held.model_dump()
    assert events == []


async def test_a_gate_without_photos_never_waits(recognizer):
    """Review Focus 3: whatever another gate waits for."""
    await configure(MOTO_OUT, config={"direction": "exit", "accepts": "motorbike"})
    await enter(recognizer)
    async with Reading(recognizer, OUT):
        await tap(MOTO_OUT, "CARD-1")
        assert not gate_taps.waiting(MOTO_OUT)
        ps = await the_session("CARD-1")
        assert (ps.status, ps.exit_gate) == (SessionStatus.CLOSED, MOTO_OUT)


async def test_what_a_tap_costs_when_there_is_nothing_to_wait_for():
    class NodesOnly:
        """A database that answers one question: a gate's node. Anything else is an error."""

        def __init__(self, config: dict | None) -> None:
            self.config, self.asked = config, 0

        async def get(self, model, node_id: str):
            assert model is Node
            self.asked += 1
            return self.config and Node(id=node_id, config=self.config)

    for gate, config, reads in (
        (IN, {"sends_images": True}, 0),
        (OUT, {"direction": "exit"}, 1),
        (OUT, None, 1),
    ):
        db = NodesOnly(config)
        assert await session_engine.capture_expected(db, card_event(gate, "CARD-1")) is False
        assert db.asked == reads


# --- at the entry --------------------------------------------------------------------------------


async def test_an_entry_tap_during_the_reading_gets_the_plate(recognizer):
    async with Reading(recognizer, IN):
        await tap(IN, "CARD-1")
        assert gate_taps.waiting(IN)
        assert await rows(ParkingSession) == []
    [ps] = await rows(ParkingSession)
    assert (ps.card_uid, ps.status, ps.plate_in) == ("CARD-1", SessionStatus.OPEN, "51K12345")


async def test_an_entry_tap_before_the_photo_opens_at_once(recognizer):
    """Only an exit has something to check. The driver gets in without a plate, as before."""
    await tap(IN, "CARD-1")
    assert not gate_taps.waiting(IN)
    ps = await the_session("CARD-1")
    assert (ps.status, ps.plate_in) == (SessionStatus.OPEN, None)


@pytest.mark.parametrize("known", [True, False], ids=["known card", "new card"])
async def test_one_card_at_two_entries_at_once_goes_in_once(recognizer, events, known):
    """A copied card. Whether it is already inside is a plain read, so two taps judged side by
    side would both find it outside. The holder keeps the first one from writing the card: a
    second one judged beside it would be past that read by then."""
    if known:
        async with WorkerSessionLocal() as db:
            db.add(Card(uid="CARD-1"))
            await db.commit()
    async with WorkerSessionLocal() as holder:
        async with Reading(recognizer, IN, MOTO_IN):
            await tap(IN, "CARD-1")
            await tap(MOTO_IN, "CARD-1")
            assert gate_taps.waiting(IN) and gate_taps.waiting(MOTO_IN)
            await holder.execute(text("LOCK TABLE cards IN SHARE MODE"))
            holder_pid = await backend_pid(holder)
            recognizer.may_answer.set()
            await wait_until_blocked_by(holder_pid)
            await asyncio.sleep(0.2)
            await holder.commit()
    inside = await rows(ParkingSession, ParkingSession.status == SessionStatus.OPEN)
    assert [ps.card_uid for ps in inside] == ["CARD-1"]
    [refused] = data(events, "gate_reject")
    assert refused["reason"] == "DUPLICATE_CARD"
