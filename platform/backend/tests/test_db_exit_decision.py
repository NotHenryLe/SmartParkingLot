"""The exit decision end to end (plan 4d Task 5, spec 6.6 and 6.7), against spl_pytest.

Every row of 6.6's table, through capture and tap: unreadable or differing plates hold the
barrier (R4), a missing capture opens it with one outage alert per gate (R9), and a vehicle that
is clearly different holds it too, while one that may be different only warns (spec 2026-12-23
section 5.4).
"""

import struct

import pytest
from sp_schemas import (
    AlertKind,
    AlertSeverity,
    AppearanceVerdict,
    CardStatus,
    ColorName,
    DetectionOrigin,
    Direction,
    ExitHoldReason,
    GateAction,
    PlateIssue,
    SessionStatus,
    UserRole,
    VehicleClass,
    VehicleType,
)
from sp_schemas.plate import format_plate
from sp_schemas.recognition import RecognitionSettings
from sqlalchemy import select

from app.db import WorkerSessionLocal
from app.models import Alert, Card, Detection, ParkingSession, Recognition, User
from app.services import recognition_settings, recognition_store, session_engine

from .db_helpers import MOTO, add_lanes, add_tag, capture, data, open_session, tap
from .recognition_fixtures import analysis, vehicle_analysis

pytestmark = pytest.mark.db

MOTO_IN, MOTO_OUT = "gate-moto-in", "gate-moto-out"
CAR_IN, CAR_OUT = "gate-car-in", "gate-car-out"
PLATE, OTHER = "59X112345", "59X199999"
CAR_PLATE = "51K12345"
TAG_PLATE = "59F123456"

OUTAGE = AlertKind.EXIT_CAMERA_OUTAGE
EXIT_GATES = {MOTO_OUT, CAR_OUT}


def at_exits(commands: list[tuple]) -> list[tuple]:
    return [command for command in commands if command[0] in EXIT_GATES]


def opened(gate: str, session_id: int) -> tuple:
    return (gate, GateAction.OPEN, "session_closed", session_id)


async def session_row(session_id: int) -> ParkingSession:
    async with WorkerSessionLocal() as db:
        return await db.get(ParkingSession, session_id)


async def alerts_of(kind: AlertKind) -> list[Alert]:
    async with WorkerSessionLocal() as db:
        query = select(Alert).where(Alert.kind == kind).order_by(Alert.id)
        return list((await db.execute(query)).scalars())


async def enter(uid: str, plate: str | None, *, gate: str = MOTO_IN, **kw) -> int:
    """A capture then a tap at an entry; the card's open session id."""
    await capture(gate, Direction.ENTRY, plate, **kw)
    await tap(gate, Direction.ENTRY, uid)
    return (await open_session(uid)).id


async def leave(uid: str, plate: str | None, *, gate: str = MOTO_OUT, **kw) -> None:
    """A capture then a tap at an exit."""
    await capture(gate, Direction.EXIT, plate, **kw)
    await tap(gate, Direction.EXIT, uid)


def held_message(session_id: int, side: str, gate: str = MOTO_OUT) -> str:
    return f"Exit held on session {session_id} at {gate}: {side} plate unreadable"


# --- row 1: readable plates that differ hold the barrier ------------------------------------


async def test_db_exit_plate_mismatch_holds(fresh_db, events, commands):
    await add_lanes()
    sid = await enter("GUEST-1", PLATE)
    await leave("GUEST-1", OTHER, image_ref="exit/held.jpg")

    row = await session_row(sid)
    assert row.status is SessionStatus.OPEN
    assert row.image_out_ref == "exit/held.jpg", "the held session keeps its exit image"
    assert row.exit_hold_reason is ExitHoldReason.PLATE_MISMATCH
    assert (row.mismatch_flag, row.needs_review, row.exit_capture_missing) == (True, True, False)
    assert (row.plate_out, row.plate_out_readable, row.exit_gate) == (OTHER, True, MOTO_OUT)
    assert at_exits(commands) == [], "a held exit sends no command"

    [alert] = await alerts_of(AlertKind.PLATE_MISMATCH)
    assert alert.severity is AlertSeverity.CRITICAL
    assert alert.message == (
        f"Plate mismatch on session {sid}: entered as {format_plate(PLATE)}, "
        f"leaving as {format_plate(OTHER)}"
    )
    [held] = data(events, "session_held")
    assert held == {
        "session_id": sid,
        "gate_id": MOTO_OUT,
        "reason": "plate_mismatch",
        "plate_in": format_plate(PLATE),
        "plate_out": format_plate(OTHER),
        "expected_plate": format_plate(PLATE),
        "vehicle_class": "motorbike",
        "card_kind": "guest",
        "ts": held["ts"],
    }
    [mismatch] = data(events, "session_mismatch")
    assert (mismatch["session_id"], mismatch["expected_plate"]) == (sid, format_plate(PLATE))
    assert data(events, "session_closed") == []


# --- row 2: no capture opens the barrier, one outage alert per gate (R9) ---------------------


async def test_db_exit_no_capture_opens_with_one_outage_alert(fresh_db, events, commands):
    await add_lanes()
    first = await enter("GUEST-1", PLATE)
    second = await enter("GUEST-2", OTHER)
    await tap(MOTO_OUT, Direction.EXIT, "GUEST-1")
    await tap(MOTO_OUT, Direction.EXIT, "GUEST-2")

    for sid in (first, second):
        row = await session_row(sid)
        assert row.status is SessionStatus.CLOSED, row
        assert (row.exit_capture_missing, row.needs_review) == (True, True)
        assert (row.exit_hold_reason, row.plate_out_readable) == (None, None)
    assert at_exits(commands) == [opened(MOTO_OUT, first), opened(MOTO_OUT, second)]
    [alert] = await alerts_of(OUTAGE)
    assert (alert.severity, alert.entity, alert.entity_id) == (
        AlertSeverity.CRITICAL, "gate", MOTO_OUT,
    )
    assert alert.acknowledged_at is None

    # Another gate's outage is its own.
    car = await enter("GUEST-3", CAR_PLATE, gate=CAR_IN)
    await tap(CAR_OUT, Direction.EXIT, "GUEST-3")
    assert (await session_row(car)).status is SessionStatus.CLOSED
    assert [a.entity_id for a in await alerts_of(OUTAGE)] == [MOTO_OUT, CAR_OUT]

    # The gate's next real capture ends its outage: the system acknowledges the alert.
    third = await enter("GUEST-4", PLATE)
    await leave("GUEST-4", PLATE)
    row = await session_row(third)
    assert row.status is SessionStatus.CLOSED and not row.exit_capture_missing, row
    moto, car_alert = await alerts_of(OUTAGE)
    assert moto.acknowledged_at is not None and moto.acknowledged_by is None
    assert car_alert.acknowledged_at is None


async def test_db_a_car_with_no_capture_is_not_judged_on_the_previous_cars(
    fresh_db, events, commands
):
    """Car A's capture is still inside the 120 s window after A has left. B taps with none of its
    own: an outage that opens (R9), not a hold on A's plate. A's detection stays A's."""
    await add_lanes()
    first = await enter("GUEST-1", PLATE)
    second = await enter("GUEST-2", OTHER)
    await leave("GUEST-1", PLATE)
    await tap(MOTO_OUT, Direction.EXIT, "GUEST-2")

    a, b = await session_row(first), await session_row(second)
    assert (a.status, a.exit_capture_missing) == (SessionStatus.CLOSED, False)
    assert (b.status, b.exit_capture_missing, b.exit_hold_reason) == (
        SessionStatus.CLOSED, True, None,
    )
    assert b.plate_out is None
    assert at_exits(commands) == [opened(MOTO_OUT, first), opened(MOTO_OUT, second)]
    async with WorkerSessionLocal() as db:
        query = select(Detection).where(Detection.gate_id == MOTO_OUT)
        [detection] = (await db.execute(query)).scalars().all()
    assert detection.session_id == first


async def test_db_exit_inference_failed_counts_as_no_capture(fresh_db, events, commands):
    await add_lanes()
    sid = await enter("GUEST-1", PLATE)
    await leave("GUEST-1", None, issues=[PlateIssue.INFERENCE_FAILED])

    row = await session_row(sid)
    assert row.status is SessionStatus.CLOSED
    assert (row.exit_capture_missing, row.needs_review, row.exit_hold_reason) == (
        True, True, None,
    )
    assert (row.plate_out_readable, row.plate_out_issues) == (None, ["inference_failed"])
    assert (row.appearance_verdict, row.appearance_reasons) == (AppearanceVerdict.UNKNOWN, [])
    assert at_exits(commands) == [opened(MOTO_OUT, sid)]

    # Another failed inference is no capture either, so the outage stays open.
    await capture(MOTO_OUT, Direction.EXIT, None, issues=[PlateIssue.INFERENCE_FAILED])
    [alert] = await alerts_of(OUTAGE)
    assert alert.acknowledged_at is None


async def test_db_an_upload_does_not_end_an_exit_outage(fresh_db, events, commands):
    """Only the gate's own camera shows that the camera works again; an upload sent to the gate
    is not the camera (as ruling R5 says of the streak)."""
    await add_lanes()
    await enter("GUEST-1", PLATE)
    await tap(MOTO_OUT, Direction.EXIT, "GUEST-1")
    await capture(MOTO_OUT, Direction.EXIT, PLATE, origin=DetectionOrigin.UPLOAD)
    [alert] = await alerts_of(OUTAGE)
    assert alert.acknowledged_at is None


# --- rows 3 and 4: an unreadable plate on either side holds the barrier (R4) ----------------


@pytest.mark.parametrize("how", ["low_confidence", "no_plate", "no_capture"])
async def test_db_unreadable_entry_holds_at_exit(fresh_db, events, commands, how):
    """R4 reverses decision B4 (spec 6.6): a guest whose entry plate was not read has nothing
    to compare the exit with, so the barrier holds even though the exit plate is read."""
    await add_lanes()
    if how == "low_confidence":
        await capture(MOTO_IN, Direction.ENTRY, PLATE, conf=0.5)
    elif how == "no_plate":
        await capture(MOTO_IN, Direction.ENTRY, None)
    await tap(MOTO_IN, Direction.ENTRY, "GUEST-1")
    sid = (await open_session("GUEST-1")).id
    await leave("GUEST-1", PLATE)

    row = await session_row(sid)
    assert row.status is SessionStatus.OPEN
    assert row.exit_hold_reason is ExitHoldReason.PLATE_UNREADABLE
    assert (row.needs_review, row.mismatch_flag, row.plate_out_readable) == (True, False, True)
    assert at_exits(commands) == []
    [alert] = await alerts_of(AlertKind.PLATE_UNREADABLE)
    assert alert.severity is AlertSeverity.CRITICAL
    assert (alert.entity, alert.entity_id) == ("session", str(sid))
    assert alert.message == held_message(sid, "entry")
    [held] = data(events, "session_held")
    assert (held["reason"], held["expected_plate"], held["plate_out"]) == (
        "plate_unreadable", None, format_plate(PLATE),
    )
    assert data(events, "session_mismatch") == []


@pytest.mark.parametrize(
    ("plate", "kw", "issues"),
    [
        (PLATE, {"conf": 0.5}, []),
        (None, {"issues": [PlateIssue.NO_PLATE]}, ["no_plate"]),
        (PLATE, {"issues": [PlateIssue.PLATE_BLURRY]}, ["plate_blurry"]),
    ],
    ids=["low_confidence", "no_plate", "blurry"],
)
async def test_db_unreadable_exit_holds(fresh_db, events, commands, plate, kw, issues):
    await add_lanes()
    sid = await enter("GUEST-1", PLATE)
    await leave("GUEST-1", plate, **kw)

    row = await session_row(sid)
    assert row.status is SessionStatus.OPEN
    assert row.exit_hold_reason is ExitHoldReason.PLATE_UNREADABLE
    assert (row.needs_review, row.exit_capture_missing) == (True, False)
    assert (row.plate_out_readable, row.plate_out_issues) == (False, issues)
    assert at_exits(commands) == []
    [alert] = await alerts_of(AlertKind.PLATE_UNREADABLE)
    assert alert.message == held_message(sid, "exit")
    [held] = data(events, "session_held")
    assert (held["reason"], held["expected_plate"]) == ("plate_unreadable", format_plate(PLATE))
    assert await alerts_of(OUTAGE) == []


# --- the registered tag's plate (decision 4, ruling R4) --------------------------------------


async def test_db_tag_plate_stands_in_for_unreadable_entry(fresh_db, events, commands):
    await add_lanes()
    await add_tag("REG0001", TAG_PLATE, MOTO)
    sid = await enter("REG0001", TAG_PLATE, conf=0.5)
    assert (await session_row(sid)).plate_in_readable is False
    await leave("REG0001", TAG_PLATE)

    row = await session_row(sid)
    assert row.status is SessionStatus.CLOSED and row.exit_hold_reason is None, row
    assert (row.appearance_verdict, row.appearance_score) == (AppearanceVerdict.UNKNOWN, None)
    assert at_exits(commands) == [opened(MOTO_OUT, sid)]
    assert await alerts_of(AlertKind.PLATE_UNREADABLE) == []


async def test_db_a_tag_holders_unreadable_exit_is_held_on_the_exit_side(
    fresh_db, events, commands
):
    """Controller ruling 1: the side follows the expected plate. The tag supplies one, so it is
    the exit plate that could not be read, although the entry plate was not read either."""
    await add_lanes()
    await add_tag("REG0001", TAG_PLATE, MOTO)
    sid = await enter("REG0001", None)
    await leave("REG0001", TAG_PLATE, conf=0.5)

    row = await session_row(sid)
    assert row.exit_hold_reason is ExitHoldReason.PLATE_UNREADABLE
    [alert] = await alerts_of(AlertKind.PLATE_UNREADABLE)
    assert alert.message == held_message(sid, "exit")
    [held] = data(events, "session_held")
    assert (held["expected_plate"], held["card_kind"]) == (format_plate(TAG_PLATE), "registered")


# --- the appearance: a clear difference holds, a doubt only flags (spec 5 sections 5.3, 5.4) ---


SEDAN, SUV = VehicleType.SEDAN, VehicleType.SUV_CROSSOVER
WHITE, BLACK = ColorName.WHITE, ColorName.BLACK


def unit(index: int) -> list[float]:
    vector = [0.0] * recognition_store.EMBEDDING_DIM
    vector[index] = 1.0
    return vector


async def add_recognition(
    embedding: list[float] | None,
    *,
    analysis_doc: dict | None = None,
    subject_vehicle: int | None = 0,
    **vehicle,
) -> int:
    """A stored photo of one car; `vehicle` overrides its fields. With several vehicles in
    `analysis_doc`, `embedding` holds their vectors one after another."""
    result = analysis(vehicles=[vehicle_analysis(**vehicle)])
    async with WorkerSessionLocal() as db:
        row = Recognition(
            image_ref="recognitions/test.jpg",
            model_set="abc123abc123",
            analysis=analysis_doc if analysis_doc is not None else result.model_dump(mode="json"),
            embeddings=struct.pack(f"<{len(embedding)}f", *embedding) if embedding else None,
            subject_vehicle=subject_vehicle,
            **recognition_store.main_fields(result),
        )
        db.add(row)
        await db.commit()
        return row.id


async def car_trip(uid: str, entry_recognition: int, exit_recognition: int) -> int:
    """A car whose plates are read and match at both gates, each capture carrying a recognition."""
    sid = await enter(uid, CAR_PLATE, gate=CAR_IN, recognition_id=entry_recognition)
    await leave(uid, CAR_PLATE, gate=CAR_OUT, recognition_id=exit_recognition)
    return sid


def looks_message(session_id: int, reasons: list[str]) -> str:
    what = f"Exit held on session {session_id} at {CAR_OUT}: the vehicles look different."
    return " ".join([what, *reasons])


async def white_sedan_and_black_suv() -> tuple[int, int]:
    white_sedan = await add_recognition(
        unit(0), color=ColorName.WHITE, vehicle_type=VehicleType.SEDAN
    )
    black_suv = await add_recognition(
        unit(1), color=ColorName.BLACK, vehicle_type=VehicleType.SUV_CROSSOVER
    )
    return white_sedan, black_suv


async def test_db_a_clearly_different_vehicle_is_held(fresh_db, events, commands):
    await add_lanes()
    sid = await car_trip("GUEST-1", *await white_sedan_and_black_suv())

    row = await session_row(sid)
    assert row.status is SessionStatus.OPEN
    assert row.exit_hold_reason is ExitHoldReason.APPEARANCE_MISMATCH
    assert row.appearance_verdict is AppearanceVerdict.MISMATCH
    assert row.appearance_score == pytest.approx(0.0)
    assert "Colours differ (white, black)." in row.appearance_reasons
    assert row.needs_review is True and row.mismatch_flag is False
    assert at_exits(commands) == [], "a held exit sends no command"
    [alert] = await alerts_of(AlertKind.APPEARANCE_MISMATCH)
    assert alert.severity is AlertSeverity.CRITICAL
    assert (alert.entity, alert.entity_id) == ("session", str(sid))
    assert alert.message == looks_message(sid, row.appearance_reasons)
    [held] = data(events, "session_held")
    assert held["reason"] == "appearance_mismatch"
    assert data(events, "session_mismatch") == []


async def test_db_matching_appearance_opens_with_nothing_new(fresh_db, events, commands):
    await add_lanes()
    entry_view = await add_recognition(unit(0))
    exit_view = await add_recognition(unit(0))
    sid = await car_trip("GUEST-1", entry_view, exit_view)

    row = await session_row(sid)
    assert row.status is SessionStatus.CLOSED
    assert row.appearance_verdict is AppearanceVerdict.MATCH
    assert row.appearance_score == pytest.approx(1.0)
    assert row.needs_review is False
    assert at_exits(commands) == [opened(CAR_OUT, sid)]
    assert await alerts_of(AlertKind.APPEARANCE_MISMATCH) == []


def tilted(cosine: float) -> list[float]:
    """A unit vector whose cosine with unit(0) is `cosine`."""
    vector = [0.0] * recognition_store.EMBEDDING_DIM
    vector[0], vector[1] = cosine, (1.0 - cosine**2) ** 0.5
    return vector


async def test_db_tag_holder_with_a_different_look_is_held(
    fresh_db, events, commands
):
    """Through a registered tag (ruling R4): the entry read was weak, the tag supplies the
    expected plate, the exit read matches it, and the vehicles look different."""
    await add_lanes()
    await add_tag("REG0001", CAR_PLATE, VehicleClass.CAR)
    white_sedan, black_suv = await white_sedan_and_black_suv()
    sid = await enter("REG0001", CAR_PLATE, gate=CAR_IN, conf=0.5, recognition_id=white_sedan)
    assert (await session_row(sid)).plate_in_readable is False
    await leave("REG0001", CAR_PLATE, gate=CAR_OUT, recognition_id=black_suv)

    row = await session_row(sid)
    assert row.status is SessionStatus.OPEN, row
    assert row.exit_hold_reason is ExitHoldReason.APPEARANCE_MISMATCH
    assert row.appearance_verdict is AppearanceVerdict.MISMATCH and row.needs_review is True
    assert at_exits(commands) == []
    [alert] = await alerts_of(AlertKind.APPEARANCE_MISMATCH)
    assert alert.severity is AlertSeverity.CRITICAL


async def test_db_uncertain_appearance_opens_and_is_flagged(fresh_db, events, commands):
    """A similarity between the low and high thresholds is uncertain, which flags the session
    and opens the barrier."""
    await add_lanes()
    entry_view = await add_recognition(unit(0))
    exit_view = await add_recognition(tilted(0.8))
    sid = await car_trip("GUEST-1", entry_view, exit_view)

    row = await session_row(sid)
    assert row.status is SessionStatus.CLOSED and row.exit_hold_reason is None, row
    assert row.appearance_verdict is AppearanceVerdict.UNCERTAIN
    assert row.appearance_score == pytest.approx(0.8)
    assert row.needs_review is True
    assert at_exits(commands) == [opened(CAR_OUT, sid)]
    [alert] = await alerts_of(AlertKind.APPEARANCE_MISMATCH)
    assert alert.severity is AlertSeverity.WARNING
    assert alert.message == " ".join(
        [
            f"Exit opened on session {sid} at {CAR_OUT}: the vehicles may be different.",
            *row.appearance_reasons,
        ]
    )
    assert "Similarity 0.80." in row.appearance_reasons


@pytest.mark.parametrize("side", ["entry", "exit"])
@pytest.mark.parametrize("fault", ["expired", "unreadable", "no-such-vehicle"])
async def test_db_appearance_is_unknown_without_two_usable_recognitions(
    fresh_db, events, commands, fault, side
):
    """Decision 5: an expired recognition gives unknown. So does a stored analysis that no longer
    validates or lacks the chosen vehicle: the appearance never blocks an exit (FR-1.5). The
    other side's photo, of another car, would hold it."""
    await add_lanes()
    if fault == "expired":
        faulty = 999_999
    elif fault == "no-such-vehicle":
        faulty = await add_recognition(unit(0), subject_vehicle=1)
    else:
        faulty = await add_recognition(unit(0), analysis_doc={"not": "an analysis"})
    good = await add_recognition(unit(1), color=BLACK, vehicle_type=SUV)
    sid = await car_trip("GUEST-1", *((faulty, good) if side == "entry" else (good, faulty)))

    row = await session_row(sid)
    assert row.status is SessionStatus.CLOSED
    assert (row.appearance_verdict, row.appearance_score) == (AppearanceVerdict.UNKNOWN, None)
    assert row.appearance_reasons == ["A stored photo could not be compared."]
    assert at_exits(commands) == [opened(CAR_OUT, sid)]


async def test_db_a_failing_comparison_never_keeps_the_barrier_down(
    fresh_db, events, commands, monkeypatch
):
    """FR-1.5: whatever goes wrong while comparing, the verdict is unknown."""

    def broken(*args, **kw):
        raise RuntimeError("comparison broke")

    monkeypatch.setattr(session_engine, "compare_vehicles", broken)
    await add_lanes()
    sid = await car_trip("GUEST-1", *await white_sedan_and_black_suv())

    row = await session_row(sid)
    assert row.status is SessionStatus.CLOSED
    assert row.appearance_verdict is AppearanceVerdict.UNKNOWN
    assert row.appearance_reasons == ["A stored photo could not be compared."]
    assert at_exits(commands) == [opened(CAR_OUT, sid)]


@pytest.mark.parametrize(
    ("exit_type", "exit_color", "verdict", "held"),
    [
        (SEDAN, WHITE, AppearanceVerdict.MATCH, False),
        (SUV, BLACK, AppearanceVerdict.MISMATCH, True),
        (SEDAN, BLACK, AppearanceVerdict.UNCERTAIN, False),
        (None, BLACK, AppearanceVerdict.UNKNOWN, False),
    ],
    ids=["same", "both-differ", "one-differs", "exit-type-missing"],
)
async def test_db_without_photos_type_and_colour_decide(
    fresh_db, events, commands, exit_type, exit_color, verdict, held
):
    await add_lanes()
    sid = await enter("GUEST-1", CAR_PLATE, gate=CAR_IN, vehicle_type=SEDAN, color=WHITE)
    # The entry's detection is compared, not the session's fields, which staff can correct.
    async with WorkerSessionLocal() as db:
        (await db.get(ParkingSession, sid)).color_name = ColorName.RED
        await db.commit()
    await leave("GUEST-1", CAR_PLATE, gate=CAR_OUT, vehicle_type=exit_type, color=exit_color)

    row = await session_row(sid)
    assert row.appearance_verdict is verdict
    assert row.appearance_score is None
    assert row.appearance_reasons
    assert row.status is (SessionStatus.OPEN if held else SessionStatus.CLOSED)
    assert row.exit_hold_reason is (ExitHoldReason.APPEARANCE_MISMATCH if held else None)
    flagged = verdict in (AppearanceVerdict.MISMATCH, AppearanceVerdict.UNCERTAIN)
    assert row.needs_review is flagged
    assert at_exits(commands) == ([] if held else [opened(CAR_OUT, sid)])


async def test_db_one_photo_is_not_compared(fresh_db, events, commands):
    await add_lanes()
    photo = await add_recognition(unit(0))
    sid = await enter("GUEST-1", CAR_PLATE, gate=CAR_IN, recognition_id=photo)
    await leave("GUEST-1", CAR_PLATE, gate=CAR_OUT, vehicle_type=SUV, color=BLACK)

    row = await session_row(sid)
    assert row.status is SessionStatus.CLOSED
    assert row.appearance_verdict is AppearanceVerdict.UNKNOWN
    assert row.appearance_reasons == [
        "Only one side has a photo; the vehicles were not compared."
    ]


async def test_db_the_chosen_vehicle_is_compared(fresh_db, events, commands):
    """The entry's picture also shows a larger car: it is not the one that came in."""
    await add_lanes()
    seen = analysis(
        vehicles=[
            vehicle_analysis(color=BLACK, vehicle_type=SUV),
            vehicle_analysis(color=WHITE, vehicle_type=SEDAN),
        ]
    )
    entry_view = await add_recognition(
        unit(1) + unit(0), analysis_doc=seen.model_dump(mode="json"), subject_vehicle=1
    )
    exit_view = await add_recognition(unit(0), color=WHITE, vehicle_type=SEDAN)
    sid = await car_trip("GUEST-1", entry_view, exit_view)

    row = await session_row(sid)
    assert row.status is SessionStatus.CLOSED, row
    assert row.appearance_verdict is AppearanceVerdict.MATCH
    assert row.appearance_score == pytest.approx(1.0)


@pytest.mark.parametrize("side", ["entry", "exit"])
async def test_db_a_photo_with_no_chosen_vehicle_is_not_compared(
    fresh_db, events, commands, side
):
    await add_lanes()
    bare = await add_recognition(unit(0), subject_vehicle=None)
    other = await add_recognition(unit(1), color=BLACK, vehicle_type=SUV)
    sid = await car_trip("GUEST-1", *((bare, other) if side == "entry" else (other, bare)))

    row = await session_row(sid)
    assert row.status is SessionStatus.CLOSED, row
    assert row.appearance_verdict is AppearanceVerdict.UNKNOWN
    assert row.appearance_reasons == ["No vehicle could be chosen in one of the photos."]


async def test_db_a_car_on_a_motorbikes_card_is_held(fresh_db, events, commands):
    """Each vehicle is its lane's, so an honest driver cannot get here (plan 5b decision 2)."""
    await add_lanes()
    entry_view = await add_recognition(
        unit(0), vehicle_class=VehicleClass.MOTORBIKE, vehicle_type=None
    )
    exit_view = await add_recognition(tilted(0.95))
    sid = await enter("GUEST-1", PLATE, recognition_id=entry_view)
    await leave("GUEST-1", PLATE, gate=CAR_OUT, recognition_id=exit_view)

    row = await session_row(sid)
    assert row.status is SessionStatus.OPEN, row
    assert row.exit_hold_reason is ExitHoldReason.APPEARANCE_MISMATCH
    assert row.appearance_reasons[0] == "One is a motorbike, the other a car."
    assert row.appearance_score == pytest.approx(0.95)
    assert at_exits(commands) == []


async def test_db_a_motorbike_is_only_warned_about_until_the_setting_is_on(
    fresh_db, events, commands
):
    await add_lanes()
    bike = dict(vehicle_class=VehicleClass.MOTORBIKE, vehicle_type=None)
    entry_view = await add_recognition(unit(0), **bike)
    exit_view = await add_recognition(unit(1), **bike)

    async def trip(uid: str, plate: str) -> ParkingSession:
        sid = await enter(uid, plate, recognition_id=entry_view)
        await leave(uid, plate, recognition_id=exit_view)
        return await session_row(sid)

    warned = await trip("GUEST-1", PLATE)
    assert warned.status is SessionStatus.CLOSED and warned.needs_review is True, warned
    assert warned.appearance_verdict is AppearanceVerdict.UNCERTAIN

    async with WorkerSessionLocal() as db:
        admin = User(username="admin", password_hash="x", role=UserRole.ADMIN)
        db.add(admin)
        await db.flush()
        await recognition_settings.save(
            db, RecognitionSettings(motorbike_similarity_hold=True), admin
        )
        await db.commit()

    held = await trip("GUEST-2", OTHER)
    assert held.exit_hold_reason is ExitHoldReason.APPEARANCE_MISMATCH, held


async def test_db_the_comparison_is_stored_when_another_row_decides(fresh_db, events, commands):
    await add_lanes()
    white_sedan, black_suv = await white_sedan_and_black_suv()
    sid = await enter("GUEST-1", CAR_PLATE, gate=CAR_IN, recognition_id=white_sedan)
    await leave("GUEST-1", "30A99999", gate=CAR_OUT, recognition_id=black_suv)

    row = await session_row(sid)
    assert row.exit_hold_reason is ExitHoldReason.PLATE_MISMATCH
    assert row.appearance_verdict is AppearanceVerdict.MISMATCH
    assert "Colours differ (white, black)." in row.appearance_reasons


# --- what a hold leaves behind -----------------------------------------------------------------


async def test_db_held_survives_new_engine_session(fresh_db, events, commands):
    """Review Focus 2: the hold is in the database, so a restarted backend still finds it, the
    way the release of Task 6 looks for it (status, card, simulated, exit gate)."""
    await add_lanes()
    sid = await enter("SIMG0001", PLATE)
    await leave("SIMG0001", OTHER)

    async with WorkerSessionLocal() as db:
        query = select(ParkingSession).where(
            ParkingSession.card_uid == "SIMG0001",
            ParkingSession.status == SessionStatus.OPEN,
            ParkingSession.sim.is_(True),
            ParkingSession.exit_gate == MOTO_OUT,
        )
        [row] = (await db.execute(query)).scalars().all()
    assert row.id == sid
    assert row.exit_hold_reason is ExitHoldReason.PLATE_MISMATCH
    async with WorkerSessionLocal() as db:
        assert (await db.get(Card, "SIMG0001")).status is CardStatus.IN_USE


async def test_db_a_second_tap_does_not_decide_a_held_exit_again(fresh_db, events, commands):
    """Only a release opens a held barrier: another tap, even after a capture that matches, leaves
    the session held, sends no command and raises nothing new."""
    await add_lanes()
    sid = await enter("GUEST-1", PLATE)
    await leave("GUEST-1", OTHER)
    await leave("GUEST-1", PLATE)

    row = await session_row(sid)
    assert row.status is SessionStatus.OPEN
    assert (row.exit_hold_reason, row.plate_out) == (ExitHoldReason.PLATE_MISMATCH, OTHER)
    assert at_exits(commands) == []
    assert len(await alerts_of(AlertKind.PLATE_MISMATCH)) == 1
    assert len(data(events, "session_held")) == 1


async def test_db_a_session_from_before_4d_is_judged_on_its_stored_plate(
    fresh_db, events, commands
):
    """Migration 0007 left plate_in_readable NULL on the sessions already open. Their entry plate
    is judged by 6.3's rule on what they stored, so a vehicle parked across the upgrade is held
    only when its entry read was weak, not for the upgrade."""
    await add_lanes()
    async with WorkerSessionLocal() as db:
        for uid, conf in (("GUEST-1", 0.95), ("GUEST-2", 0.5)):
            db.add(Card(uid=uid, status=CardStatus.IN_USE))
            await db.flush()
            db.add(
                ParkingSession(
                    card_uid=uid, status=SessionStatus.OPEN, vehicle_class=MOTO,
                    entry_gate=MOTO_IN, plate_in=PLATE, plate_in_conf=conf,
                    plate_in_original=PLATE,
                )
            )
        await db.commit()
    read, weak = (await open_session("GUEST-1")).id, (await open_session("GUEST-2")).id
    assert (await session_row(read)).plate_in_readable is None
    await leave("GUEST-1", PLATE)
    await leave("GUEST-2", PLATE)

    assert (await session_row(read)).status is SessionStatus.CLOSED
    held = await session_row(weak)
    assert held.exit_hold_reason is ExitHoldReason.PLATE_UNREADABLE
    assert at_exits(commands) == [opened(MOTO_OUT, read)]
    [alert] = await alerts_of(AlertKind.PLATE_UNREADABLE)
    assert alert.message == held_message(weak, "entry")
