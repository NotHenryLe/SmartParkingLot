"""A card tap waits for the photo of its vehicle (plan 5b), against spl_pytest: the taps come in
over MQTT (ingestor.handle), the photos through their route. The wait itself, without a database,
is in test_gate_taps.py."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from itertools import product

import pytest
from sp_schemas import (
    AlertKind,
    AlertSeverity,
    AppearanceVerdict,
    CardEvent,
    CardStatus,
    ColorName,
    DetectionOrigin,
    Direction,
    ExitHoldReason,
    GateEvent,
    PlateIssue,
    SessionStatus,
    VehicleType,
    uuid7,
)
from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import AsyncConnection

from app.api import gate_captures
from app.config import settings
from app.core import bus
from app.db import WorkerSessionLocal, worker_engine
from app.models import Alert, Card, Detection, Node, ParkingSession, Recognition, Vehicle
from app.services import gate_taps, ingestor, session_engine
from app.services.recognizer_client import RecognizerUnavailable
from app.services.session_rules import PREVIOUS_VEHICLE_S

from .db_helpers import (
    CAR,
    IN,
    OUT,
    ROOMY,
    Recognizer,
    accepted,
    add_tag,
    api,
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
from .test_db_duplicate_plates import patch
from .test_db_exit_answer import ok, release
from .test_db_recognitions_api import unit_vector, upload
from .test_db_send_to_gate import send

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("photo_gates")]

MOTO_IN, MOTO_OUT = "gate-moto-in", "gate-moto-out"
GRACE_S = 0.3
#: The car that goes in, and one that looks different.
THE_CAR = {
    "vehicle_type": VehicleType.SEDAN, "color": ColorName.WHITE, "embedding_b64": unit_vector(0)
}
ANOTHER_CAR = {
    "vehicle_type": VehicleType.SUV_CROSSOVER,
    "color": ColorName.BLACK,
    "embedding_b64": unit_vector(1),
}


@pytest.fixture(autouse=True)
def mqtt_input(photo_gates, monkeypatch):
    """No redis behind the check for a repeated event, and a short grace."""

    async def never(_event_id):
        return False

    monkeypatch.setattr(bus, "seen_before", never)
    monkeypatch.setattr(settings, "gate_capture_grace_s", GRACE_S)


@pytest.fixture
def no_hurry(mqtt_input, monkeypatch):
    """A grace that does not run out: for a test in which a photo ends every wait."""
    monkeypatch.setattr(settings, "gate_capture_grace_s", 8.0)


def card_event(gate: str, uid: str) -> CardEvent:
    direction = Direction.ENTRY if gate in (IN, MOTO_IN) else Direction.EXIT
    return CardEvent(
        event_id=uuid7(), node_id=gate, ts=datetime.now(UTC), card_uid=uid, direction=direction
    )


async def tap(gate: str, uid: str) -> None:
    """A tap as the gate publishes it. Back when the MQTT handler is, so not always handled."""
    await arrives(card_event(gate, uid))


async def arrives(ev: CardEvent) -> None:
    await ingestor.handle(f"spl/v1/gate/{ev.node_id}/card", ev.model_dump_json().encode())


async def handled(*gates: str) -> None:
    """Wait until no tap waits at these gates."""
    async with asyncio.timeout(10):
        for gate in gates:
            while gate_taps.waiting(gate):
                await asyncio.sleep(0.01)


def show(recognizer: Recognizer, plate: str, car: dict = THE_CAR, **read) -> None:
    """From now on the photos show a car with this plate; `read` overrides how it was read."""
    plates = [plate_analysis(raw=plate, norm=plate, display=plate, **read)]
    recognizer.result = analysis(vehicles=[vehicle_analysis(plates=plates, **car)])


async def not_analysed(recognizer: Recognizer, gate: str = OUT) -> dict:
    """A photo for which the recognizer gives no result."""
    recognizer.error = RecognizerUnavailable("down")
    answer = await accepted(gate)
    recognizer.error = None
    return answer


async def the_session(uid: str) -> ParkingSession:
    [ps] = await rows(ParkingSession, ParkingSession.card_uid == uid)
    return ps


async def went_in(uid: str, ago_s: float) -> None:
    """The vehicle of this card went in so long ago."""
    async with WorkerSessionLocal() as db:
        await db.execute(
            update(ParkingSession)
            .where(ParkingSession.card_uid == uid)
            .values(entry_ts=datetime.now(UTC) - timedelta(seconds=ago_s))
        )
        await db.commit()


async def enter(
    recognizer: Recognizer, uid: str = "CARD-1", plate: str = "51K12345", ago_s: float = 10
) -> None:
    """A vehicle goes in: its photo, then its card, which has nothing to wait for. That was
    `ago_s` seconds ago, by default longer than any grace here: a photo that comes sooner after a
    tap may still be of that vehicle."""
    show(recognizer, plate)
    await accepted(IN)
    await tap(IN, uid)
    assert not gate_taps.waiting(IN)
    ps = await the_session(uid)
    assert (ps.status, ps.plate_in) == (SessionStatus.OPEN, plate)
    await went_in(uid, ago_s)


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
    monkeypatch.setattr(settings, "gate_capture_grace_s", 8.0)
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
    monkeypatch.setattr(settings, "gate_capture_grace_s", 8.0)
    await leaves_on_its_own_photo(recognizer, "CARD-2", "51K67890")


async def test_a_second_card_during_a_hold_waits_and_is_refused(recognizer, commands):
    await enter(recognizer, "CARD-1", "51K12345")
    await enter(recognizer, "CARD-2", "51K67890")
    held = await judged_on_its_photo(recognizer, "CARD-1", "51K99999")
    assert held.exit_hold_reason is ExitHoldReason.PLATE_MISMATCH
    commands.clear()
    await tap(OUT, "CARD-2")
    assert gate_taps.waiting(OUT)
    await handled(OUT)
    ps = await the_session("CARD-2")
    assert (ps.status, ps.exit_hold_reason) == (SessionStatus.OPEN, None)
    assert commands == []
    assert len(await rows(Alert, Alert.kind == AlertKind.CARD_WHILE_HELD)) == 1
    assert await rows(Alert, Alert.kind == AlertKind.EXIT_CAMERA_OUTAGE) == []


async def test_the_plate_of_a_tag_is_the_one_waited_for(recognizer, no_hurry):
    """It stands in for a plate the entry could not read."""
    await add_tag("CARD-2", "51K67890", CAR)
    await enter(recognizer, "CARD-1", "51K12345")
    recognizer.result = analysis(vehicles=[vehicle_analysis(plates=[])])
    session_id = (await accepted(IN))["session_id"]
    await arrives(card_event(IN, "CARD-2").model_copy(update={"session_id": session_id}))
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


async def test_photos_that_are_not_analysed_cost_one_wait(recognizer, caplog):
    """The camera works, the model does not: that never keeps a barrier down. The first vehicle
    waits for a better photo, and the alert it leaves spares the next one the wait."""
    await enter(recognizer, "CARD-1", "51K12345")
    await enter(recognizer, "CARD-2", "51K67890")
    with caplog.at_level(logging.INFO, logger="app.services.gate_taps"):
        await not_analysed(recognizer)
        await tap(OUT, "CARD-1")
        assert gate_taps.waiting(OUT)
        await handled(OUT)
        await not_analysed(recognizer)
        await tap(OUT, "CARD-2")
        assert not gate_taps.waiting(OUT)
    for uid in ("CARD-1", "CARD-2"):
        ps = await the_session(uid)
        assert (ps.status, ps.exit_capture_missing) == (SessionStatus.CLOSED, True)
        assert ps.needs_review is True
    assert len(await rows(Alert, Alert.kind == AlertKind.EXIT_CAMERA_OUTAGE)) == 1
    [waited_ms] = waits(caplog)
    assert waited_ms >= GRACE_S * 900


async def test_a_failed_photo_that_nobody_used_does_not_free_the_next_vehicle(
    recognizer, no_hurry
):
    """Its card was refused, so the photo is still there when the next driver taps early."""
    await enter(recognizer)
    await not_analysed(recognizer)
    await tap(OUT, "CARD-9")
    assert len(await rows(Alert, Alert.kind == AlertKind.UNKNOWN_CARD)) == 1
    await leaves_on_its_own_photo(recognizer, "CARD-1", "51K12345")
    assert await rows(Alert, Alert.kind == AlertKind.EXIT_CAMERA_OUTAGE) == []


@pytest.mark.parametrize("tapped", ["after both", "between them"])
@pytest.mark.parametrize("car", [ANOTHER_CAR, THE_CAR], ids=["another car", "the right car"])
async def test_a_failed_photo_does_not_hide_the_one_before_it(recognizer, no_hurry, car, tapped):
    """Two photos of whoever stands there, and only the first one was analysed. It shows the plate
    this card expects, so the exit is judged on it at once. The tap between them is late: it comes
    in when the second photo is already there."""
    await enter(recognizer)
    show(recognizer, "51K12345", car)
    await accepted(OUT)
    between = card_event(OUT, "CARD-1")
    await asyncio.sleep(0.05)
    await not_analysed(recognizer)
    await arrives(between if tapped == "between them" else card_event(OUT, "CARD-1"))
    assert not gate_taps.waiting(OUT)

    ps = await the_session("CARD-1")
    if car is ANOTHER_CAR:
        assert ps.status is SessionStatus.OPEN
        assert ps.exit_hold_reason is ExitHoldReason.APPEARANCE_MISMATCH
    else:
        assert ps.status is SessionStatus.CLOSED
        assert ps.appearance_verdict is AppearanceVerdict.MATCH
    assert (ps.plate_out, ps.exit_capture_missing) == ("51K12345", False)
    assert await rows(Alert, Alert.kind == AlertKind.EXIT_CAMERA_OUTAGE) == []
    photos = await rows(Detection, Detection.gate_id == OUT)
    # The one it was judged on is this session's, the failed one nobody's.
    assert {(d.plate_norm, d.session_id) for d in photos} == {("51K12345", ps.id), (None, None)}


async def test_a_leftover_is_not_waited_out_during_an_outage(recognizer, monkeypatch):
    await enter(recognizer, "CARD-1", "51K12345")
    await enter(recognizer, "CARD-2", "51K67890")
    show(recognizer, "51K99999")
    await accepted(OUT)
    await not_analysed(recognizer)
    await tap(OUT, "CARD-1")
    await handled(OUT)
    # Judged on the failed one. The other is still there for the next.
    assert (await the_session("CARD-1")).exit_capture_missing is True
    monkeypatch.setattr(settings, "gate_capture_grace_s", 8.0)
    await tap(OUT, "CARD-2")
    assert not gate_taps.waiting(OUT)
    ps = await the_session("CARD-2")
    assert (ps.plate_out, ps.exit_hold_reason) == ("51K99999", ExitHoldReason.PLATE_MISMATCH)


@pytest.mark.parametrize("analysed", [True, False], ids=["analysed", "not analysed"])
async def test_an_unknown_card_does_not_wait_when_a_photo_is_there(
    recognizer, no_hurry, analysed
):
    await (accepted(OUT) if analysed else not_analysed(recognizer))
    await tap(OUT, "CARD-1")
    assert not gate_taps.waiting(OUT)
    assert len(await rows(Alert, Alert.kind == AlertKind.UNKNOWN_CARD)) == 1


async def test_a_held_vehicle_does_not_wait_for_its_next_photo(recognizer, monkeypatch):
    await enter(recognizer)
    held = await judged_on_its_photo(recognizer, "CARD-1", "51K67890")
    await accepted(OUT)
    monkeypatch.setattr(settings, "gate_capture_grace_s", 8.0)
    await tap(OUT, "CARD-1")
    assert not gate_taps.waiting(OUT)
    assert (await the_session("CARD-1")).model_dump() == held.model_dump()


async def test_a_release_right_after_the_driver_tapped_again_raises_nothing(
    recognizer, monkeypatch
):
    """The tap must not wait: it would find the session closed, and report an unknown card."""
    await enter(recognizer)
    held = await judged_on_its_photo(recognizer, "CARD-1", "51K67890")
    monkeypatch.setattr(settings, "gate_capture_grace_s", 8.0)
    await tap(OUT, "CARD-1")
    ok(await release(held.id, await auth_headers()))
    await handled(OUT)
    assert (await the_session("CARD-1")).status is SessionStatus.CLOSED
    assert await rows(Alert, Alert.kind == AlertKind.UNKNOWN_CARD) == []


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


RIGHT, WRONG = {"plate_norm": "51K12345"}, {"plate_norm": "51K67890"}
SAME_LOOK = {"vehicle_type": VehicleType.SEDAN, "color_name": ColorName.WHITE}
OTHER_LOOK = {"vehicle_type": VehicleType.SUV_CROSSOVER, "color_name": ColorName.BLACK}
#: What a photo at the exit can be for the vehicle that taps: it shows the right plate on the right
#: car or on another one, or a wrong plate, or none that can be read, or was not analysed.
PHOTOS = {
    "R": {**RIGHT, **SAME_LOOK},
    "X": {**RIGHT, **OTHER_LOOK},
    "W": {**WRONG, **OTHER_LOOK},
    "U": {**RIGHT, **SAME_LOOK, "plate_conf": 0.1},
    "F": {"plate_issues": [PlateIssue.INFERENCE_FAILED]},
}


async def ending(
    connection: AsyncConnection, read: bool, before: str, after: str, late_s: int
) -> str:
    """How the exit ends for a vehicle whose plate the entry did or did not `read`, with these
    photos before its tap, the last of them `late_s` before it, and after it. The wait of
    gate_taps, without the clock: the question is asked first and again after each photo."""
    ev = card_event(OUT, "CARD-1")
    async with WorkerSessionLocal(bind=connection) as db:

        async def comes(kind: str, seconds: int) -> None:
            photo = GateEvent(
                event_id=uuid7(), node_id=OUT, ts=ev.ts + timedelta(seconds=seconds),
                direction=Direction.EXIT, **PHOTOS[kind],
            )
            await session_engine.on_gate_event(db, photo, ROOMY)

        for table in (Detection, Alert, ParkingSession):
            await db.execute(delete(table))
        ps = ParkingSession(
            card_uid="CARD-1", status=SessionStatus.OPEN, vehicle_class=CAR, entry_gate=IN,
            entry_ts=ev.ts, plate_in="51K12345", plate_in_readable=read,
        )
        db.add(ps)
        await db.flush()
        entry = dict(gate_id=IN, direction=Direction.ENTRY.value, session_id=ps.id, **SAME_LOOK)
        db.add(Detection(ts=ev.ts, event_id=uuid7(), **entry))
        await db.commit()

        for i, kind in enumerate(before):
            await comes(kind, i - len(before) + 1 - late_s)
        for i, kind in enumerate(after):
            if not await session_engine.capture_expected(db, ev):
                break
            await comes(kind, i + 1)
        await session_engine.on_card_event(db, ev, ROOMY)
        await db.refresh(ps)
        if session_engine.is_held(ps):
            return "held"
        return "outage" if ps.exit_capture_missing else "leaves"


def ruled(read: bool, before: str, after: str) -> str:
    """How it must end."""
    if read:
        # On the first photo of its plate: the newest one that was analysed when it taps, or one
        # that comes while it waits.
        for kind in before.rstrip("F")[-1:] + after:
            if kind in "RX":
                return "leaves" if kind == "R" else "held"
    # Else on the newest one there is. What failed after the tap counts only when alone.
    newest = after.replace("F", "")[-1:] or before[-1:] or "F"
    return "outage" if newest == "F" else "held"


@pytest.mark.parametrize("late_s", [1, 3 * 3600], ids=["tapped at once", "tapped hours later"])
@pytest.mark.parametrize("read", [True, False], ids=["plate read", "no plate at the entry"])
async def test_how_the_photos_around_a_tap_decide(read, late_s):
    """Every order of up to two photos around one tap, and the orders of three in which a failed
    photo must not bring an older one back: whoever was photographed last is not that vehicle.
    How long the driver looks for the card changes none of them."""
    async with WorkerSessionLocal() as db:
        db.add(Card(uid="CARD-1"))
        await db.commit()
    orders = [
        ("".join(photos[:tapped]), "".join(photos[tapped:]))
        for n in range(3)
        for photos in product(PHOTOS, repeat=n)
        for tapped in range(n + 1)
    ]
    orders += [("RWF", ""), ("RUF", ""), ("RW", "F"), ("RU", "F")]
    # One connection for them all: a new one for every transaction takes most of the time.
    async with worker_engine.connect() as connection:
        ends = {
            f"{b}|{a}": (await ending(connection, read, b, a, late_s), ruled(read, b, a))
            for b, a in orders
        }
    assert {order: end for order, (end, rule) in ends.items() if end != rule} == {}
    if read:
        # Another car with the right plate: only a photo of the right car opens for it.
        freed = [order for order, (end, _) in ends.items() if "X" in order and end != "held"]
        assert [order for order in freed if "R" not in order] == []


# --- a tap long after the photo at the exit ------------------------------------------------------

HOUR_S = 3600


async def taken_ago(monkeypatch, ago_s: float, gate: str = OUT, **fields) -> dict:
    """A photo that arrived so long ago."""
    then = datetime.now(UTC) - timedelta(seconds=ago_s)
    with monkeypatch.context() as patch:
        patch.setattr(gate_captures, "utcnow", lambda: then)
        return await accepted(gate, **fields)


async def left_as_an_outage(uid: str) -> None:
    ps = await the_session(uid)
    assert (ps.status, ps.exit_capture_missing) == (SessionStatus.CLOSED, True)
    assert ps.plate_out is None


@pytest.mark.parametrize("ago_s", [121, 3 * HOUR_S, 40 * 24 * HOUR_S], ids=["2 min", "3 h", "40 d"])
@pytest.mark.parametrize(
    ("seen", "reason"),
    [
        ("another plate", ExitHoldReason.PLATE_MISMATCH),
        ("another car", ExitHoldReason.APPEARANCE_MISMATCH),
        ("no plate", ExitHoldReason.PLATE_UNREADABLE),
    ],
)
async def test_waiting_at_the_arm_does_not_open_it(
    recognizer, monkeypatch, commands, seen, reason, ago_s
):
    """The camera saw what stands there. The driver taps long after."""
    await enter(recognizer)
    commands.clear()
    show(recognizer, "51K12345", ANOTHER_CAR if seen == "another car" else THE_CAR)
    if seen == "another plate":
        show(recognizer, "51K99999")
    if seen == "no plate":
        recognizer.result = analysis(vehicles=[vehicle_analysis(plates=[], **THE_CAR)])
    await taken_ago(monkeypatch, ago_s)
    await tap(OUT, "CARD-1")
    await handled(OUT)
    ps = await the_session("CARD-1")
    assert (ps.status, ps.exit_hold_reason) == (SessionStatus.OPEN, reason)
    assert ps.exit_capture_missing is False
    assert commands == []
    assert await rows(Alert, Alert.kind == AlertKind.EXIT_CAMERA_OUTAGE) == []


async def test_a_driver_who_looks_for_the_card_leaves_without_an_alert(
    recognizer, no_hurry, monkeypatch, commands
):
    await enter(recognizer)
    commands.clear()
    await taken_ago(monkeypatch, 900)
    await tap(OUT, "CARD-1")
    assert not gate_taps.waiting(OUT)
    ps = await the_session("CARD-1")
    assert (ps.status, ps.plate_out) == (SessionStatus.CLOSED, "51K12345")
    assert (ps.exit_capture_missing, ps.needs_review) == (False, False)
    assert [c[3] for c in commands] == [ps.id]
    assert await rows(Alert) == []


async def test_a_photo_that_somebody_left_on_does_not_judge_a_dead_camera(
    recognizer, monkeypatch, caplog
):
    """The camera's newest photo is the first vehicle's. That one was left over just before it
    changes nothing: a dead camera costs one wait and one alert, whatever nobody used."""
    await enter(recognizer, "CARD-1", "51K12345")
    await enter(recognizer, "CARD-2", "51K67890")
    await enter(recognizer, "CARD-3", "51K55555")
    show(recognizer, "51K99999")
    await taken_ago(monkeypatch, 3 * HOUR_S + 60)
    show(recognizer, "51K12345")
    await taken_ago(monkeypatch, 3 * HOUR_S)
    await tap(OUT, "CARD-1")
    assert (await the_session("CARD-1")).exit_capture_missing is False

    with caplog.at_level(logging.INFO, logger="app.services.gate_taps"):
        await tap(OUT, "CARD-2")
        assert gate_taps.waiting(OUT)
        await handled(OUT)
        await tap(OUT, "CARD-3")
        assert not gate_taps.waiting(OUT)
    await left_as_an_outage("CARD-2")
    await left_as_an_outage("CARD-3")
    assert len(await rows(Alert, Alert.kind == AlertKind.EXIT_CAMERA_OUTAGE)) == 1
    [waited_ms] = waits(caplog)
    assert waited_ms >= GRACE_S * 900


@pytest.mark.parametrize("second_shows", ["51K67890", "51K99999"], ids=["right", "wrong"])
async def test_two_late_vehicles_are_each_judged_on_their_own_photo(
    recognizer, monkeypatch, second_shows
):
    """The second one was photographed before the first had left: motorbikes stand close."""
    await enter(recognizer, "CARD-1", "51K12345")
    await enter(recognizer, "CARD-2", "51K67890")
    show(recognizer, "51K12345")
    await taken_ago(monkeypatch, 600)
    await tap(OUT, "CARD-1")
    show(recognizer, second_shows)
    await taken_ago(monkeypatch, 300)
    await tap(OUT, "CARD-2")
    await handled(OUT)
    first, second = await the_session("CARD-1"), await the_session("CARD-2")
    assert (first.status, first.plate_out) == (SessionStatus.CLOSED, "51K12345")
    assert (second.plate_out, second.exit_capture_missing) == (second_shows, False)
    if second_shows == "51K67890":
        assert second.status is SessionStatus.CLOSED
    else:
        assert second.exit_hold_reason is ExitHoldReason.PLATE_MISMATCH


async def test_an_old_leftover_is_not_used_when_the_vehicles_own_photo_comes(
    recognizer, no_hurry, monkeypatch
):
    """Somebody was photographed and backed out, hours ago."""
    await enter(recognizer)
    show(recognizer, "51K99999")
    await taken_ago(monkeypatch, 3 * HOUR_S)
    await leaves_on_its_own_photo(recognizer, "CARD-1", "51K12345")


async def test_an_old_leftover_holds_one_vehicle_and_says_how_old_it_is(recognizer, monkeypatch):
    """The price of the rule: a leftover, and then no photo of the next vehicle."""
    await enter(recognizer, "CARD-1", "51K12345")
    await enter(recognizer, "CARD-2", "51K67890")
    show(recognizer, "51K99999")
    await taken_ago(monkeypatch, 3 * HOUR_S)
    await tap(OUT, "CARD-1")
    await handled(OUT)
    held = await the_session("CARD-1")
    assert held.exit_hold_reason is ExitHoldReason.PLATE_MISMATCH
    [alert] = await rows(Alert, Alert.kind == AlertKind.PLATE_MISMATCH)
    assert alert.message.endswith(
        "The photo was taken 3 h before the tap and may show another vehicle."
    )
    ok(await release(held.id, await auth_headers()))
    await tap(OUT, "CARD-2")
    await handled(OUT)
    await left_as_an_outage("CARD-2")


async def test_a_photo_that_fails_after_a_late_tap_opens_nothing(
    recognizer, no_hurry, monkeypatch, commands
):
    """The vehicle that is there was seen. That the next photo fails does not make it unseen."""
    await enter(recognizer)
    commands.clear()
    monkeypatch.setattr(settings, "gate_capture_grace_s", 1.0)
    show(recognizer, "51K99999")
    await taken_ago(monkeypatch, 121)
    await tap(OUT, "CARD-1")
    assert gate_taps.waiting(OUT)
    await not_analysed(recognizer)
    await handled(OUT)
    ps = await the_session("CARD-1")
    assert (ps.status, ps.exit_hold_reason) == (SessionStatus.OPEN, ExitHoldReason.PLATE_MISMATCH)
    assert commands == []


async def test_a_test_clients_old_photo_does_not_judge_a_real_vehicle(recognizer, monkeypatch):
    await enter(recognizer)
    show(recognizer, "51K99999")
    await taken_ago(monkeypatch, 3 * HOUR_S, sim="true")
    await tap(OUT, "CARD-1")
    await handled(OUT)
    await left_as_an_outage("CARD-1")


@pytest.mark.parametrize("other", ["an upload", "a test client's photo"])
async def test_nothing_older_stands_in_for_the_cameras_photo(recognizer, monkeypatch, other):
    """It shows the right plate, and it is newer than what the camera saw."""
    await enter(recognizer)
    show(recognizer, "51K99999")
    await taken_ago(monkeypatch, 600)
    if other == "an upload":
        await capture(OUT, Direction.EXIT, "51K12345", origin=DetectionOrigin.UPLOAD, ago_s=300)
    else:
        show(recognizer, "51K12345")
        await taken_ago(monkeypatch, 300, sim="true")
    await tap(OUT, "CARD-1")
    await handled(OUT)
    ps = await the_session("CARD-1")
    assert (ps.plate_out, ps.exit_hold_reason) == ("51K99999", ExitHoldReason.PLATE_MISMATCH)


async def test_a_gate_without_photos_looks_back_two_minutes_as_before(recognizer):
    """Its captures come over MQTT, from a simulator."""
    await configure(MOTO_OUT, config={"direction": "exit", "accepts": "motorbike"})
    await enter(recognizer, "CARD-1", "51K12345")
    await enter(recognizer, "CARD-2", "51K67890")
    await capture(MOTO_OUT, Direction.EXIT, "51K99999", sim=False, ago_s=125)
    await tap(MOTO_OUT, "CARD-1")
    await left_as_an_outage("CARD-1")
    await capture(MOTO_OUT, Direction.EXIT, "51K99999", sim=False, ago_s=100)
    await tap(MOTO_OUT, "CARD-2")
    assert (await the_session("CARD-2")).exit_hold_reason is ExitHoldReason.PLATE_MISMATCH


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
        monkeypatch.setattr(settings, "gate_capture_grace_s", 8.0)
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
    # The photo belongs to the first tap, so there is none, and a held vehicle waits for none.
    await tap(OUT, "CARD-1")
    assert not gate_taps.waiting(OUT)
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
        (IN, {"direction": "entry"}, 1),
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


async def test_an_entry_tap_before_the_photo_waits_for_it(recognizer, no_hurry):
    await tap(IN, "CARD-1")
    assert gate_taps.waiting(IN)
    assert await rows(ParkingSession) == []
    show(recognizer, "51K12345")
    await accepted(IN)
    await handled(IN)
    ps = await the_session("CARD-1")
    assert (ps.status, ps.plate_in) == (SessionStatus.OPEN, "51K12345")


async def test_a_dead_entry_camera_costs_one_wait(recognizer, caplog, commands):
    with caplog.at_level(logging.INFO, logger="app.services.gate_taps"):
        await tap(IN, "CARD-1")
        assert gate_taps.waiting(IN)
        await handled(IN)
        await tap(IN, "CARD-2")
        assert not gate_taps.waiting(IN)
    first, second = await the_session("CARD-1"), await the_session("CARD-2")
    assert [(ps.status, ps.plate_in) for ps in (first, second)] == [(SessionStatus.OPEN, None)] * 2
    assert [c[3] for c in commands] == [first.id, second.id]
    [alert] = await rows(Alert, Alert.kind == AlertKind.ENTRY_CAMERA_OUTAGE)
    assert (alert.severity, alert.entity, alert.entity_id) == (AlertSeverity.WARNING, "gate", IN)
    assert alert.message == (
        f"Entry camera outage at {IN}: session {first.id} went in without a photo that could be "
        f"read. Vehicles that go in now will be held at the exit."
    )
    [waited_ms] = waits(caplog)
    assert waited_ms >= GRACE_S * 900

    show(recognizer, "51K12345")
    await accepted(IN)
    [alert] = await rows(Alert, Alert.kind == AlertKind.ENTRY_CAMERA_OUTAGE)
    assert alert.acknowledged_at is not None and alert.acknowledged_by is None


async def test_a_dead_entry_camera_costs_one_wait_for_all_that_wait(
    recognizer, caplog, monkeypatch
):
    with caplog.at_level(logging.INFO, logger="app.services.gate_taps"):
        await tap(IN, "CARD-1")
        # The second one's grace is long, so that nobody can take it for the first one's.
        monkeypatch.setattr(settings, "gate_capture_grace_s", 8.0)
        await tap(IN, "CARD-2")
        await handled(IN)
    for uid in ("CARD-1", "CARD-2"):
        ps = await the_session(uid)
        assert (ps.status, ps.plate_in) == (SessionStatus.OPEN, None)
    assert len(await rows(Alert, Alert.kind == AlertKind.ENTRY_CAMERA_OUTAGE)) == 1
    first, second = waits(caplog)
    assert GRACE_S * 900 <= first and second < 5000


async def photos_grow_old() -> None:
    """The waiting photos are older than a tap looks back for."""
    age = timedelta(seconds=settings.pending_session_timeout_s + 1)
    async with WorkerSessionLocal() as db:
        await db.execute(
            update(ParkingSession)
            .where(ParkingSession.status == SessionStatus.PENDING)
            .values(created_at=datetime.now(UTC) - age)
        )
        await db.commit()


@pytest.mark.parametrize(
    "gone", ["the lot was full", "too old", "swept", "taken for the vehicle before's"]
)
async def test_a_photo_whose_session_is_gone_is_no_outage(recognizer, monkeypatch, gone):
    """The camera works, so nobody is told that it does not, and the next early tap waits. When
    nothing has come for that one either, it is reported."""
    if gone == "the lot was full":
        with monkeypatch.context() as patch:
            patch.setattr(ingestor, "availability_snapshot", no_car_bay)
            await accepted(IN)
    elif gone == "taken for the vehicle before's":
        await enter(recognizer, "CARD-1", "51K12345")
        assert (await accepted(IN))["session_id"] is None
    else:
        await accepted(IN)
        await photos_grow_old()
        if gone == "swept":
            async with WorkerSessionLocal() as db:
                assert await session_engine.sweep_abandoned(db) == 1
    await tap(IN, "CARD-2")
    assert gate_taps.waiting(IN)
    await handled(IN)
    ps = await the_session("CARD-2")
    assert (ps.status, ps.plate_in) == (SessionStatus.OPEN, None)
    assert await rows(Alert, Alert.kind == AlertKind.ENTRY_CAMERA_OUTAGE) == []
    await tap(IN, "CARD-3")
    assert gate_taps.waiting(IN)
    await handled(IN)
    assert len(await rows(Alert, Alert.kind == AlertKind.ENTRY_CAMERA_OUTAGE)) == 1


async def test_only_the_newest_photo_says_that_the_camera_works(recognizer):
    await accepted(IN)
    await not_analysed(recognizer, IN)
    await photos_grow_old()
    await tap(IN, "CARD-1")
    await handled(IN)
    assert (await the_session("CARD-1")).image_in_ref is None
    assert len(await rows(Alert, Alert.kind == AlertKind.ENTRY_CAMERA_OUTAGE)) == 1


async def test_a_test_clients_photo_does_not_say_that_the_camera_works(recognizer):
    await accepted(IN, sim="true")
    await tap(IN, "CARD-1")
    await handled(IN)
    assert (await the_session("CARD-1")).status is SessionStatus.OPEN
    assert len(await rows(Alert, Alert.kind == AlertKind.ENTRY_CAMERA_OUTAGE)) == 1


@pytest.mark.parametrize("tapped", ["after its photo", "before its photo"])
async def test_a_camera_that_dies_is_reported_at_the_next_vehicle(recognizer, tapped):
    """The last photo is the one the vehicle before went in on, also when its driver tapped first
    and the photo is the later of the two."""
    if tapped == "after its photo":
        await enter(recognizer, "CARD-1", "51K12345", ago_s=0)
    else:
        await tap(IN, "CARD-1")
        await accepted(IN)
        await handled(IN)
        assert (await the_session("CARD-1")).plate_in == "51K12345"
    [seen] = await rows(Detection)
    assert (seen.ts < (await the_session("CARD-1")).entry_ts) is (tapped == "after its photo")
    assert await rows(Alert) == []
    await tap(IN, "CARD-2")
    await handled(IN)
    [alert] = await rows(Alert, Alert.kind == AlertKind.ENTRY_CAMERA_OUTAGE)
    assert f"session {(await the_session('CARD-2')).id} " in alert.message


async def test_an_entry_without_photos_opens_at_once(no_hurry):
    """As before plan 5b: no wait, and no camera to report."""
    await configure(MOTO_IN, config={"direction": "entry", "accepts": "motorbike"})
    await tap(MOTO_IN, "CARD-1")
    assert not gate_taps.waiting(MOTO_IN)
    ps = await the_session("CARD-1")
    assert (ps.status, ps.plate_in) == (SessionStatus.OPEN, None)
    assert await rows(Alert) == []


async def test_a_failed_entry_photo_is_an_outage_too(recognizer, no_hurry):
    """It does not make its own vehicle wait for a better one, and it does not end the outage."""
    for uid in ("CARD-1", "CARD-2"):
        await not_analysed(recognizer, IN)
        await tap(IN, uid)
        assert not gate_taps.waiting(IN)
        assert (await the_session(uid)).status is SessionStatus.OPEN
    [alert] = await rows(Alert, Alert.kind == AlertKind.ENTRY_CAMERA_OUTAGE)
    assert alert.acknowledged_at is None


@pytest.mark.parametrize("seen", ["its plate", "a weak read", "no plate"])
async def test_a_leftover_photo_never_gives_its_plate_to_the_next_vehicle(
    recognizer, no_hurry, seen
):
    await enter(recognizer, "CARD-1", "51K12345")
    if seen == "a weak read":
        show(recognizer, "51K12345", conf=0.1)
    if seen == "no plate":
        recognizer.result = analysis(vehicles=[vehicle_analysis(plates=[])])
    await accepted(IN)
    await tap(IN, "CARD-2")
    assert gate_taps.waiting(IN)
    show(recognizer, "51K67890")
    await accepted(IN)
    await handled(IN)
    assert (await the_session("CARD-2")).plate_in == "51K67890"
    assert await rows(ParkingSession, ParkingSession.status == SessionStatus.PENDING) == []


async def test_a_photo_that_comes_after_all_is_not_the_next_vehicles(recognizer):
    """The first one's plate is not known, so nothing says whose photo is there when the second
    one taps: it waits for a newer one."""
    await tap(IN, "CARD-1")
    await handled(IN)
    show(recognizer, "51K12345")
    await accepted(IN)
    await tap(IN, "CARD-2")
    assert gate_taps.waiting(IN)
    show(recognizer, "51K67890")
    await accepted(IN)
    await handled(IN)
    plates = [(await the_session(uid)).plate_in for uid in ("CARD-1", "CARD-2")]
    assert plates == [None, "51K67890"]


@pytest.mark.parametrize("unread", ["the vehicle before's plate", "its own plate"])
async def test_a_photo_that_begins_after_the_tap_ends_the_wait(recognizer, no_hurry, unread):
    """It is of the vehicle that tapped, whatever was read: nobody else stands at the gate."""
    no_plate = analysis(vehicles=[vehicle_analysis(plates=[])])
    own = unread == "its own plate"
    show(recognizer, "51K12345")
    if not own:
        recognizer.result = no_plate
    await accepted(IN)
    await tap(IN, "CARD-1")
    await went_in("CARD-1", ago_s=5)

    await tap(IN, "CARD-2")
    assert gate_taps.waiting(IN)
    show(recognizer, "51K67890")
    if own:
        recognizer.result = no_plate
    session_id = (await accepted(IN))["session_id"]
    async with asyncio.timeout(3):
        await handled(IN)
    ps = await the_session("CARD-2")
    assert (ps.id, ps.status) == (session_id, SessionStatus.OPEN)
    assert ps.plate_in == (None if own else "51K67890")


async def test_a_photo_that_began_before_the_tap_does_not_end_the_wait(recognizer, no_hurry):
    """It is read only after the tap, and may still be of the vehicle before."""
    await enter(recognizer, "CARD-1", "51K12345")
    recognizer.result = analysis(vehicles=[vehicle_analysis(plates=[])])
    recognizer.may_answer.clear()
    sending = asyncio.create_task(accepted(IN))
    await recognizer.asked(2)
    await tap(IN, "CARD-2")
    recognizer.may_answer.set()
    await sending
    await asyncio.sleep(0.3)
    assert gate_taps.waiting(IN)
    show(recognizer, "51K67890")
    await accepted(IN)
    await handled(IN)
    assert (await the_session("CARD-2")).plate_in == "51K67890"


async def test_an_unreadable_vehicle_right_behind_another_goes_in_on_its_own_photo(recognizer):
    """Nobody can tell that it is not the first one again, so it waits. Nothing else comes."""
    await enter(recognizer, "CARD-1", "51K12345")
    recognizer.result = analysis(vehicles=[vehicle_analysis(plates=[])])
    await accepted(IN)
    await tap(IN, "CARD-2")
    assert gate_taps.waiting(IN)
    await handled(IN)
    ps = await the_session("CARD-2")
    assert (ps.status, ps.plate_in) == (SessionStatus.OPEN, None)
    assert ps.image_in_ref is not None
    assert await rows(Alert, Alert.kind == AlertKind.ENTRY_CAMERA_OUTAGE) == []


async def in_on_its_own_photo(recognizer: Recognizer, uid: str, plate: str) -> None:
    """The tap comes just before the photo, and waits for it whatever else is there."""
    await tap(IN, uid)
    assert gate_taps.waiting(IN)
    show(recognizer, plate)
    await accepted(IN)
    await handled(IN)
    ps = await the_session(uid)
    assert (ps.status, ps.plate_in) == (SessionStatus.OPEN, plate)
    assert await rows(ParkingSession, ParkingSession.status == SessionStatus.PENDING) == []


async def test_a_wrong_plate_is_not_handed_down_the_queue(recognizer, no_hurry):
    """The first vehicle is photographed and drives away again. The others tap just before their
    photos. The second one gets its plate: nothing tells that it left (spec section 16)."""
    show(recognizer, "51K11111")
    await accepted(IN)
    await tap(IN, "CARD-2")
    assert not gate_taps.waiting(IN)
    assert (await the_session("CARD-2")).plate_in == "51K11111"
    show(recognizer, "51K22222")
    await accepted(IN)
    await in_on_its_own_photo(recognizer, "CARD-3", "51K33333")
    await in_on_its_own_photo(recognizer, "CARD-4", "51K44444")


async def test_a_misread_second_photo_is_not_the_next_vehicles(recognizer, no_hurry):
    await enter(recognizer, "CARD-1", "51K12345", ago_s=0)
    show(recognizer, "51K12346")
    assert (await accepted(IN))["session_id"] is not None
    await in_on_its_own_photo(recognizer, "CARD-2", "51K67890")


async def test_a_vehicle_that_comes_later_than_the_grace_goes_in_at_once(recognizer, monkeypatch):
    """After the last vehicle's tap. One that is photographed sooner waits, in case the photo is
    that one's own, and then goes in on it."""
    monkeypatch.setattr(settings, "gate_capture_grace_s", 1.0)
    await enter(recognizer, "CARD-1", "51K12345", ago_s=1.1)
    show(recognizer, "51K67890")
    await accepted(IN)
    await tap(IN, "CARD-2")
    assert not gate_taps.waiting(IN)
    assert (await the_session("CARD-2")).plate_in == "51K67890"

    show(recognizer, "51K33333")
    await accepted(IN)
    await tap(IN, "CARD-3")
    assert gate_taps.waiting(IN)
    await handled(IN)
    assert (await the_session("CARD-3")).plate_in == "51K33333"


#: What a photo at the entry can be: the plate read, read one character off, not found, or the photo
#: not analysed.
ENTRY_PHOTOS = {
    "R": lambda plate: {"plate_norm": plate},
    "M": lambda plate: {"plate_norm": plate[:-1] + "9"},
    "U": lambda _: {},
    "F": lambda _: {"plate_issues": [PlateIssue.INFERENCE_FAILED]},
}
FIRST, SECOND = "51K12345", "51K67890"
WHOSE = {
    SECOND: "own", "51K67899": "own, misread",
    FIRST: "the first's", "51K12349": "the first's, misread",
    None: "none",
}
#: Two vehicles at one entry, 20 s apart. What happened to the first (a photo and then a tap, its
#: plate read or not; a tap and then its photo; a photo and no tap), a further photo of it, and the
#: second one's photos before its tap and after it. Then the plate that the second one gets, and
#: whether it waits.
SECOND_VEHICLE = {
    # It taps before its own photo. It never gets the plate of a vehicle that went in.
    ("read", "", "", "R"): ("own", True),
    ("read", "R", "", "R"): ("own", True),
    ("read", "M", "", "R"): ("own", True),
    ("read", "U", "", "R"): ("own", True),
    ("read", "F", "", "R"): ("own", True),
    ("unread", "", "", "R"): ("own", True),
    ("unread", "R", "", "R"): ("own", True),
    ("unread", "U", "", "R"): ("own", True),
    ("unread", "F", "", "R"): ("own", True),
    ("late", "", "", "R"): ("own", True),
    ("late", "R", "", "R"): ("own", True),
    ("late", "M", "", "R"): ("own", True),
    ("late", "U", "", "R"): ("own", True),
    ("late", "F", "", "R"): ("own", True),
    # The first photo after the tap is its own, whatever it shows.
    ("read", "M", "", "M"): ("own, misread", True),
    ("read", "M", "", "U"): ("none", True),
    ("read", "M", "", "F"): ("none", True),
    # Nothing of its own comes: the newest there is.
    ("read", "M", "", ""): ("the first's, misread", True),
    # Its photo is there. It waits only when the first one's plate, or its own, was not read.
    ("read", "", "R", ""): ("own", False),
    ("read", "M", "R", ""): ("own", False),
    ("late", "M", "R", ""): ("own", False),
    ("unread", "", "R", ""): ("own", True),
    ("read", "", "U", ""): ("none", True),
    ("read", "", "U", "R"): ("own", True),
    # Two of its photos are there. One that failed does not hide a good one that is surely its own.
    ("read", "", "RF", ""): ("own", False),
    ("read", "M", "RF", ""): ("own", False),
    ("late", "", "RF", ""): ("own", False),
    ("left", "", "RF", ""): ("own", False),
    ("read", "", "MF", ""): ("own, misread", False),
    ("read", "", "FR", ""): ("own", False),
    ("unread", "", "RF", ""): ("none", True),
    ("unread", "", "RF", "R"): ("own", True),
    # One that was analysed does hide it, and nothing older than that one is looked for.
    ("read", "", "RU", ""): ("none", True),
    ("read", "", "RM", ""): ("own, misread", False),
    ("left", "", "RU", ""): ("none", False),
    ("left", "", "RUF", ""): ("none", False),
    # The only photo of its own failed. One that may be the first's does not stand in for it.
    ("read", "", "F", ""): ("none", True),
    ("read", "M", "F", ""): ("none", True),
    # The first one was photographed and left: nothing tells that its photo is not the second's.
    ("left", "", "", "R"): ("the first's", False),
    ("left", "F", "", "R"): ("the first's", False),
    ("left", "", "F", ""): ("the first's", False),
}


async def second_vehicle(
    connection: AsyncConnection, first: str, again: str, before: str, after: str
) -> tuple[str, bool]:
    """What SECOND_VEHICLE says, for one of its orders. As in ending(): the wait without a clock."""
    start = datetime.now(UTC) - timedelta(seconds=30)
    async with WorkerSessionLocal(bind=connection) as db:

        async def comes(kind: str, plate: str, at_s: float) -> None:
            photo = GateEvent(
                event_id=uuid7(), node_id=IN, ts=start + timedelta(seconds=at_s),
                direction=Direction.ENTRY, **ENTRY_PHOTOS[kind](plate),
            )
            await session_engine.on_gate_event(db, photo, ROOMY, recognition_id=1)

        def tapped(uid: str, at_s: float) -> CardEvent:
            ts = start + timedelta(seconds=at_s)
            return card_event(IN, uid).model_copy(update={"ts": ts})

        for table in (Detection, Alert, ParkingSession, Card):
            await db.execute(delete(table))
        await db.commit()

        await comes("U" if first == "unread" else "R", FIRST, 0.2 if first == "late" else -1)
        if first != "left":
            await session_engine.on_card_event(db, tapped("CARD-1", 0), ROOMY)
        for kind in again:
            await comes(kind, FIRST, 0.5)

        ev = tapped("CARD-2", 20)
        for i, kind in enumerate(before):
            await comes(kind, SECOND, 20 + i - len(before))
        waits = await session_engine.capture_expected(db, ev)
        for i, kind in enumerate(after):
            if not await session_engine.capture_expected(db, ev):
                break
            await comes(kind, SECOND, 20.2 + i)
        await session_engine.on_card_event(db, ev, ROOMY)
        inside = select(ParkingSession.plate_in).where(ParkingSession.card_uid == "CARD-2")
        return WHOSE[(await db.execute(inside)).scalar_one()], waits


async def test_whose_plate_the_second_vehicle_gets(monkeypatch):
    monkeypatch.setattr(settings, "gate_capture_grace_s", 5.0)
    async with worker_engine.connect() as connection:
        got = {order: await second_vehicle(connection, *order) for order in SECOND_VEHICLE}
    assert {order: end for order, end in got.items() if end != SECOND_VEHICLE[order]} == {}


@pytest.mark.parametrize("tapped", ["after both", "while the second is read"])
@pytest.mark.parametrize("behind", [False, True], ids=["alone", "behind another"])
async def test_a_failed_entry_photo_does_not_hide_the_one_before_it(
    recognizer, no_hurry, tapped, behind
):
    """Two photos of the vehicle that taps, and only the first one was analysed. The failed one
    goes with it, so the next driver finds nothing."""
    if behind:
        await enter(recognizer, "CARD-1", "51K12345")
    show(recognizer, "51K67890")
    good = (await accepted(IN))["session_id"]
    if tapped == "after both":
        await not_analysed(recognizer, IN)
        await tap(IN, "CARD-2")
        assert not gate_taps.waiting(IN)
    else:
        recognizer.error = RecognizerUnavailable("down")
        async with Reading(recognizer, IN):
            await tap(IN, "CARD-2")
        recognizer.error = None
    ps = await the_session("CARD-2")
    assert (ps.id, ps.status, ps.plate_in) == (good, SessionStatus.OPEN, "51K67890")
    assert ps.needs_review is False
    assert await rows(Alert, Alert.kind == AlertKind.ENTRY_CAMERA_OUTAGE) == []
    assert await rows(ParkingSession, ParkingSession.status == SessionStatus.PENDING) == []
    await in_on_its_own_photo(recognizer, "CARD-3", "51K33333")


@pytest.mark.parametrize(
    "why", ["the plate before was not read", "right after its tap", "too old", "an upload"]
)
async def test_a_good_photo_that_may_be_anothers_stands_in_for_nothing(
    recognizer, monkeypatch, why
):
    """The vehicle goes in on the photo that failed, after a wait when another went in before."""
    monkeypatch.setattr(settings, "gate_capture_grace_s", 1.0)
    if why == "the plate before was not read":
        recognizer.result = analysis(vehicles=[vehicle_analysis(plates=[])])
        await accepted(IN)
        await tap(IN, "CARD-1")
        await went_in("CARD-1", ago_s=10)
    elif why == "right after its tap":
        await enter(recognizer, "CARD-1", "51K12345", ago_s=0)
    if why == "an upload":
        good = (await upload_to_in(recognizer, "51K67890"))["session_id"]
    else:
        show(recognizer, "51K67890")
        good = (await accepted(IN))["session_id"]
    if why == "too old":
        await photos_grow_old()
    await not_analysed(recognizer, IN)
    await tap(IN, "CARD-2")
    assert gate_taps.waiting(IN) is (why not in ("too old", "an upload"))
    await handled(IN)
    ps = await the_session("CARD-2")
    assert (ps.status, ps.plate_in) == (SessionStatus.OPEN, None)
    assert ps.plate_in_issues == [PlateIssue.INFERENCE_FAILED]
    [older] = await rows(ParkingSession, ParkingSession.id == good)
    waits_on = why == "an upload"
    assert older.status is (SessionStatus.PENDING if waits_on else SessionStatus.ABANDONED)
    assert len(await rows(Alert, Alert.kind == AlertKind.ENTRY_CAMERA_OUTAGE)) == 1


@pytest.mark.parametrize("then", ["", "one more photo fails", "the tap names the older session"])
async def test_a_plate_typed_on_a_failed_photo_counts_as_read(recognizer, no_hurry, then):
    """Another vehicle was photographed and left. Then the photo failed, and staff typed the plate
    before the driver tapped: he gets that one, and a tap that names the older session leaves it."""
    named = then == "the tap names the older session"
    show(recognizer, "51K11111")
    left = (await accepted(IN))["session_id"]
    typed = (await not_analysed(recognizer, IN))["session_id"]
    await patch(typed, await auth_headers(), plate_in="51K22222")
    if then == "one more photo fails":
        await not_analysed(recognizer, IN)
    ev = card_event(IN, "CARD-2")
    await arrives(ev.model_copy(update={"session_id": left}) if named else ev)
    assert not gate_taps.waiting(IN)
    ps = await the_session("CARD-2")
    status = {ps.id: ps.status for ps in await rows(ParkingSession)}
    if named:
        assert (ps.id, ps.plate_in) == (left, "51K11111")
        assert status[typed] is SessionStatus.PENDING
    else:
        assert (ps.id, ps.plate_in) == (typed, "51K22222")
        assert SessionStatus.PENDING not in status.values()


async def test_a_failed_photo_with_nothing_said_about_its_plate_is_a_failed_one(recognizer):
    """plate_in_readable can be empty in the database, which is neither yes nor no."""
    show(recognizer, "51K12345")
    await accepted(IN)
    failed = (await not_analysed(recognizer, IN))["session_id"]
    async with WorkerSessionLocal() as db:
        await db.execute(
            update(ParkingSession)
            .where(ParkingSession.id == failed)
            .values(plate_in_readable=None)
        )
        await db.commit()
    await tap(IN, "CARD-1")
    assert (await the_session("CARD-1")).plate_in == "51K12345"
    assert await rows(ParkingSession, ParkingSession.status == SessionStatus.PENDING) == []


async def test_a_good_photo_that_was_just_retired_is_not_used(recognizer):
    """The sweep holds it when the driver taps. Then the vehicle goes in on the one that failed."""
    show(recognizer, "51K12345")
    good = (await accepted(IN))["session_id"]
    await not_analysed(recognizer, IN)
    async with WorkerSessionLocal() as holder:
        await holder.execute(
            update(ParkingSession)
            .where(ParkingSession.id == good)
            .values(status=SessionStatus.ABANDONED)
        )
        tapping = asyncio.create_task(tap(IN, "CARD-1"))
        await wait_until_blocked_by(await backend_pid(holder))
        await holder.commit()
    await tapping
    ps = await the_session("CARD-1")
    assert (ps.status, ps.plate_in) == (SessionStatus.OPEN, None)
    assert ps.plate_in_issues == [PlateIssue.INFERENCE_FAILED]


async def test_a_tap_does_not_wait_for_a_locked_photo_that_failed(recognizer):
    """It is looked at and never locked: the sweep locks several, in another order."""
    show(recognizer, "51K12345")
    await accepted(IN)
    await not_analysed(recognizer, IN)
    async with WorkerSessionLocal() as holder:
        failed = select(ParkingSession).where(ParkingSession.plate_in.is_(None))
        assert (await holder.execute(failed.with_for_update())).scalars().one()
        async with asyncio.timeout(3):
            await tap(IN, "CARD-1")
        assert (await the_session("CARD-1")).plate_in == "51K12345"


async def test_a_failed_event_of_a_gate_without_photos_counts_as_before(recognizer):
    await configure(MOTO_IN, config={"direction": "entry", "accepts": "motorbike"})
    await capture(MOTO_IN, Direction.ENTRY, "59X112345", sim=False)
    failed = await capture(
        MOTO_IN, Direction.ENTRY, None, issues=[PlateIssue.INFERENCE_FAILED], sim=False
    )
    await tap(MOTO_IN, "CARD-1")
    assert not gate_taps.waiting(MOTO_IN)
    ps = await the_session("CARD-1")
    assert (ps.id, ps.plate_in) == (failed, None)


@pytest.mark.parametrize("card", ["already inside", "blocked", "lost"])
async def test_a_card_that_will_be_refused_does_not_wait(recognizer, no_hurry, events, card):
    if card == "already inside":
        await enter(recognizer)
    else:
        async with WorkerSessionLocal() as db:
            db.add(Card(uid="CARD-1", status=CardStatus(card)))
            await db.commit()
    await tap(IN, "CARD-1")
    assert not gate_taps.waiting(IN)
    assert len(data(events, "gate_reject")) == 1


async def no_car_bay(_session) -> dict:
    """A snapshot in which only the cars' lane is full."""
    free = {"motorbike": 10, "car": 0}
    return {"free": 10, "classes": [{"vehicle_class": c, "free": n} for c, n in free.items()]}


@pytest.mark.parametrize("photo_first", [False, True], ids=["before", "after"])
async def test_a_tap_at_a_full_lot_does_not_wait(
    no_hurry, events, commands, monkeypatch, photo_first
):
    """A full lot's photo leaves no session that waits for a card, so after it too the tap finds
    none."""
    monkeypatch.setattr(ingestor, "availability_snapshot", no_car_bay)
    if photo_first:
        await accepted(IN)
    await tap(IN, "CARD-1")
    assert not gate_taps.waiting(IN)
    [refused] = data(events, "gate_reject")
    assert refused["reason"] == "LOT_FULL"
    assert commands == []


async def test_a_tap_with_its_photo_there_asks_for_the_free_bays_once(recognizer, monkeypatch):
    """To be judged. Whether to wait for a photo is settled without them."""
    asked = []

    async def snapshot(_session):
        asked.append(True)
        return ROOMY

    show(recognizer, "51K12345")
    await accepted(IN)
    monkeypatch.setattr(ingestor, "availability_snapshot", snapshot)
    await tap(IN, "CARD-1")
    assert (await the_session("CARD-1")).status is SessionStatus.OPEN
    assert len(asked) == 1


async def test_a_tap_that_names_its_session_does_not_wait(recognizer, no_hurry):
    await enter(recognizer, "CARD-1", "51K12345")
    recognizer.result = analysis(vehicles=[vehicle_analysis(plates=[])])
    session_id = (await accepted(IN))["session_id"]
    await arrives(card_event(IN, "CARD-2").model_copy(update={"session_id": session_id}))
    assert not gate_taps.waiting(IN)
    ps = await the_session("CARD-2")
    assert (ps.id, ps.status) == (session_id, SessionStatus.OPEN)


async def test_a_waiting_upload_does_not_keep_a_driver_from_waiting(recognizer, no_hurry):
    """An upload is not the vehicle at the gate, whose photo may still come."""
    uploaded = (await upload_to_in(recognizer, "51K67890"))["session_id"]
    await tap(IN, "CARD-1")
    assert gate_taps.waiting(IN)
    show(recognizer, "51K12345")
    await accepted(IN)
    await handled(IN)
    ps = await the_session("CARD-1")
    assert (ps.plate_in, ps.sim) == ("51K12345", False)
    [waits_on] = await rows(ParkingSession, ParkingSession.status == SessionStatus.PENDING)
    assert waits_on.id == uploaded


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


async def test_a_second_photo_of_a_vehicle_that_went_in_makes_no_session(recognizer, caplog):
    await enter(recognizer, "CARD-1", "51K12345")
    [vehicle] = await rows(Vehicle)
    event_id = uuid7()
    with caplog.at_level(logging.INFO, logger="app.services.session_engine"):
        for _ in range(2):  # the camera sends it again too
            assert (await accepted(IN, event_id))["session_id"] is None
    assert len(await rows(ParkingSession)) == 1
    [after] = await rows(Vehicle)
    assert after.visit_count == vehicle.visit_count
    assert len(await rows(Recognition)) == 2, "both photos stay in the history"
    [second] = await rows(Detection, Detection.session_id.is_(None))
    assert second.plate_norm == "51K12345"
    [logged] = [
        r for r in caplog.records if r.getMessage() == "second photo of the vehicle that went in"
    ]
    assert (logged.gate_id, logged.session_id) == (IN, (await the_session("CARD-1")).id)


async def test_three_photos_of_one_vehicle_leave_one_session(recognizer):
    show(recognizer, "51K12345")
    first, second = (await accepted(IN))["session_id"], (await accepted(IN))["session_id"]
    await tap(IN, "CARD-1")
    await handled(IN)
    assert (await accepted(IN))["session_id"] is None
    status = {ps.id: ps.status for ps in await rows(ParkingSession)}
    assert status == {first: SessionStatus.ABANDONED, second: SessionStatus.OPEN}
    assert await rows(Alert, Alert.kind == AlertKind.SESSION_ABANDONED) == []


@pytest.mark.parametrize("change", ["long ago", "left again", "another gate"])
async def test_a_photo_of_a_vehicle_that_did_not_just_go_in_makes_a_session(recognizer, change):
    await enter(recognizer, "CARD-1", "51K12345")
    values = {
        "long ago": {"entry_ts": datetime.now(UTC) - timedelta(seconds=PREVIOUS_VEHICLE_S + 1)},
        "left again": {"status": SessionStatus.CLOSED},
        "another gate": {"entry_gate": MOTO_IN},
    }[change]
    async with WorkerSessionLocal() as db:
        await db.execute(update(ParkingSession).values(**values))
        await db.commit()
    assert (await accepted(IN))["session_id"] is not None


async def test_a_tap_that_names_its_session_leaves_a_newer_one(recognizer):
    """The older photos are retired with the session that opens, never a newer one."""
    show(recognizer, "51K12345")
    older = (await accepted(IN))["session_id"]
    show(recognizer, "51K67890")
    newer = (await accepted(IN))["session_id"]
    await arrives(card_event(IN, "CARD-1").model_copy(update={"session_id": older}))
    await handled(IN)
    status = {ps.id: ps.status for ps in await rows(ParkingSession)}
    assert status == {older: SessionStatus.OPEN, newer: SessionStatus.PENDING}


async def upload_to_in(recognizer: Recognizer, plate: str, card_uid: str | None = None) -> dict:
    """An admin's upload of a car with this plate, sent to the entry."""
    headers = await auth_headers()
    show(recognizer, plate)
    async with api() as client:
        stored = await upload(client, headers)
    assert stored.status_code == 201, stored.text
    sent = await send(stored.json()["id"], IN, card_uid, headers=headers)
    assert sent.status_code == 200, sent.text
    return sent.json()


async def test_an_upload_with_a_card_leaves_the_real_photo_waiting(recognizer):
    show(recognizer, "51K12345")
    await accepted(IN)
    assert (await upload_to_in(recognizer, "51K67890", "UP-1"))["status"] == "open"
    await tap(IN, "CARD-1")
    await handled(IN)
    ps = await the_session("CARD-1")
    assert (ps.status, ps.plate_in) == (SessionStatus.OPEN, "51K12345")


async def test_an_upload_is_not_the_vehicle_that_just_went_in(recognizer):
    await enter(recognizer, "CARD-1", "51K12345")
    assert (await upload_to_in(recognizer, "51K67890", "UP-1"))["status"] == "open"
    show(recognizer, "51K12345")
    assert (await accepted(IN))["session_id"] is None


async def test_a_tap_that_names_an_older_session_retires_the_same_plates_newer_one(recognizer):
    show(recognizer, "51K12345")
    first, second = (await accepted(IN))["session_id"], (await accepted(IN))["session_id"]
    await arrives(card_event(IN, "CARD-1").model_copy(update={"session_id": first}))
    await handled(IN)
    status = {ps.id: ps.status for ps in await rows(ParkingSession)}
    assert status == {first: SessionStatus.OPEN, second: SessionStatus.ABANDONED}


async def test_a_tap_does_not_wait_for_a_locked_older_session(recognizer):
    """Staff's edit or the sweep holds it: it is left as it is."""
    show(recognizer, "51K12345")
    older = (await accepted(IN))["session_id"]
    show(recognizer, "51K67890")
    newer = (await accepted(IN))["session_id"]
    async with WorkerSessionLocal() as holder:
        query = select(ParkingSession).where(ParkingSession.id == older)
        await holder.execute(query.with_for_update())
        async with asyncio.timeout(3):
            await tap(IN, "CARD-1")
            await handled(IN)
        status = {ps.id: ps.status for ps in await rows(ParkingSession)}
        assert status == {older: SessionStatus.PENDING, newer: SessionStatus.OPEN}


async def test_a_real_tap_takes_the_real_photo_before_a_newer_upload(recognizer):
    show(recognizer, "51K12345")
    real = (await accepted(IN))["session_id"]
    uploaded = (await upload_to_in(recognizer, "51K67890"))["session_id"]
    await tap(IN, "CARD-1")
    await handled(IN)
    ps = await the_session("CARD-1")
    assert (ps.id, ps.plate_in, ps.sim) == (real, "51K12345", False)
    status = {ps.id: ps.status for ps in await rows(ParkingSession)}
    assert status == {real: SessionStatus.OPEN, uploaded: SessionStatus.PENDING}


async def test_an_upload_that_waits_alone_is_bound_by_a_real_tap(recognizer):
    """After the wait for a photo of the camera's, which is reported: an upload is not one."""
    uploaded = (await upload_to_in(recognizer, "51K67890"))["session_id"]
    await tap(IN, "CARD-1")
    await handled(IN)
    ps = await the_session("CARD-1")
    assert (ps.id, ps.status, ps.plate_in) == (uploaded, SessionStatus.OPEN, "51K67890")
    assert len(await rows(Alert, Alert.kind == AlertKind.ENTRY_CAMERA_OUTAGE)) == 1
