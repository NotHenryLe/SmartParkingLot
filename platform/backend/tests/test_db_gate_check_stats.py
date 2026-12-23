"""False alarms at the gates (plan 5a, spec 2026-12-23 section 7.5), against spl_pytest."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sp_schemas import (
    AppearanceVerdict,
    DetectionOrigin,
    Direction,
    DuplicateOutcome,
    ExitHoldReason,
    ExitVerdict,
    SessionStatus,
    UserRole,
    VehicleClass,
)
from sqlalchemy import event

from app.db import WorkerSessionLocal, worker_engine
from app.models import Detection, DuplicatePlateCase, ParkingSession
from app.services import gate_check_stats

from .db_helpers import CAR, add_lanes, api, auth_headers
from .test_db_exit_decision import CAR_IN, CAR_OUT, enter, leave

pytestmark = pytest.mark.db

URL = "/api/v1/recognitions/gate-checks"
DAY = datetime(2026, 12, 20, 8, tzinfo=UTC)


async def stats(headers: dict[str, str], **params) -> dict[str, list[dict]]:
    """The rows of each group, by origin."""
    async with api() as client:
        response = await client.get(URL, params=params, headers=headers)
    assert response.status_code == 200, response.text
    return {group["origin"]: group["rows"] for group in response.json()["groups"]}


def counts(row: dict) -> tuple:
    return tuple(row[k] for k in ("held", "warned", "right", "wrong", "unanswered"))


async def add_session(
    *,
    created_at: datetime = DAY,
    origin: DetectionOrigin | None = DetectionOrigin.CAMERA,
    captured_at: datetime | None = None,
    seen_again_at: datetime | None = None,
    **fields,
) -> int:
    """A stored session, with its entry detection (none when `origin` is None) and, with
    `captured_at`, its exit detection. A photo at `seen_again_at` was linked to it later."""
    fields = {"status": SessionStatus.CLOSED, "vehicle_class": CAR, "sim": False, **fields}
    judged_on = "recognitions/judged.jpg" if captured_at else None
    async with WorkerSessionLocal() as db:
        ps = ParkingSession(created_at=created_at, image_out_ref=judged_on, **fields)
        db.add(ps)
        await db.flush()
        camera = DetectionOrigin.CAMERA
        captures = [(Direction.ENTRY, created_at, origin, "recognitions/in.jpg")] if origin else []
        if captured_at:
            captures.append((Direction.EXIT, captured_at, camera, judged_on))
        if seen_again_at:
            captures.append((Direction.EXIT, seen_again_at, camera, "recognitions/later.jpg"))
        for direction, ts, seen_by, image_ref in captures:
            db.add(
                Detection(
                    ts=ts, event_id=uuid4(), gate_id=CAR_IN, session_id=ps.id,
                    direction=direction.value, origin=seen_by, image_ref=image_ref,
                )
            )
        await db.commit()
        return ps.id


async def test_db_simulated_sessions_are_left_out_and_uploads_are_their_own_group(fresh_db):
    await add_lanes()
    headers = await auth_headers()
    kinds = (
        ("A1", "51K11111", {"sim": False}),
        ("A2", "51K22222", {"sim": True}),
        ("A3", "51K33333", {"sim": False, "origin": DetectionOrigin.UPLOAD}),
    )
    held = []
    for uid, plate, kind in kinds:
        held.append(await enter(uid, plate, gate=CAR_IN, **kind))
        await leave(uid, "30A99999", gate=CAR_OUT, **kind)
    async with api() as client:
        released = await client.post(
            f"/api/v1/sessions/{held[0]}/release", json={"note": "right car"}, headers=headers
        )
    assert released.status_code == 200, released.text

    groups = await stats(headers)
    [camera], [upload] = groups["camera"], groups["upload"]
    assert (camera["check"], camera["vehicle_class"]) == ("plate_mismatch", "car")
    assert counts(camera) == (1, 0, 1, 0, 0)
    assert camera["false_share"] == 1.0
    assert 0 <= camera["median_hold_s"] < 60
    assert counts(upload) == (1, 0, 0, 0, 1)
    assert upload["median_hold_s"] is None


async def test_db_what_counts_and_how_long(fresh_db):
    headers = await auth_headers(UserRole.VIEWER)
    looks = {"exit_hold_reason": ExitHoldReason.APPEARANCE_MISMATCH}
    # Released 120 s after the exit capture, whatever its appearance verdict was.
    await add_session(
        exit_hold_reason=ExitHoldReason.PLATE_UNREADABLE,
        appearance_verdict=AppearanceVerdict.MISMATCH,
        exit_verdict=ExitVerdict.RIGHT_VEHICLE,
        captured_at=DAY + timedelta(hours=1),
        released_at=DAY + timedelta(hours=1, seconds=120),
    )
    # Still held, and force-closed: held, but no length.
    await add_session(status=SessionStatus.OPEN, captured_at=DAY, **looks)
    await add_session(status=SessionStatus.FORCE_CLOSED, captured_at=DAY, **looks)
    # Warned, without and with an answer; a session from before detections had a row.
    await add_session(appearance_verdict=AppearanceVerdict.UNCERTAIN, origin=None)
    await add_session(
        appearance_verdict=AppearanceVerdict.MISMATCH, exit_verdict=ExitVerdict.WRONG_VEHICLE
    )
    # Nothing to count.
    await add_session(appearance_verdict=AppearanceVerdict.MATCH)
    await add_session(appearance_verdict=AppearanceVerdict.MISMATCH, status=SessionStatus.OPEN)
    await add_session(appearance_verdict=AppearanceVerdict.MISMATCH, origin=None, sim=True)

    groups = await stats(headers)
    assert groups["upload"] == []
    unreadable, appearance = groups["camera"]
    assert (unreadable["check"], counts(unreadable)) == ("plate_unreadable", (1, 0, 1, 0, 0))
    assert unreadable["median_hold_s"] == 120
    assert (appearance["check"], counts(appearance)) == ("appearance", (2, 2, 0, 1, 3))
    assert appearance["median_hold_s"] is None


@pytest.mark.parametrize(("captured", "median"), [(True, 120), (False, None)])
async def test_db_a_later_photo_does_not_shorten_the_hold(fresh_db, captured, median):
    """Counted from the capture the vehicle was stopped on. Without one it is not known."""
    stopped = DAY + timedelta(hours=1)
    await add_session(
        exit_hold_reason=ExitHoldReason.DUPLICATE_PLATE,
        captured_at=stopped if captured else None,
        seen_again_at=stopped + timedelta(seconds=100),
        released_at=stopped + timedelta(seconds=120),
    )
    [row] = (await stats(await auth_headers(UserRole.VIEWER)))["camera"]
    assert (row["held"], row["median_hold_s"]) == (1, median)


async def test_db_a_case_follows_its_later_session(fresh_db):
    headers = await auth_headers()
    real = await add_session(created_at=DAY - timedelta(days=30))
    uploaded = await add_session(
        origin=DetectionOrigin.UPLOAD, vehicle_class=VehicleClass.MOTORBIKE
    )
    simulated = await add_session(sim=True)
    async with WorkerSessionLocal() as db:
        for earlier, later, outcome in (
            (real, uploaded, DuplicateOutcome.COPIED_PLATE),
            (uploaded, simulated, DuplicateOutcome.MISREAD),
        ):
            db.add(
                DuplicatePlateCase(
                    earlier_session_id=earlier, later_session_id=later, plate="51K12345",
                    outcome=outcome,
                )
            )
        await db.commit()

    # The window is the later session's: the earlier one is from a month before.
    groups = await stats(headers, date_from=DAY.isoformat())
    assert groups["camera"] == []
    [row] = groups["upload"]
    assert (row["check"], row["vehicle_class"]) == ("duplicate_plate", "motorbike")
    assert counts(row) == (0, 1, 0, 1, 0)
    assert row["outcomes"] == {"copied_plate": 1}


async def test_db_simulated_camera_sessions_are_not_read_at_all(fresh_db):
    """Nearly every row is theirs where the simulators run, and the page would load them all only
    to drop them."""
    simulated = [
        await add_session(
            sim=True, exit_hold_reason=ExitHoldReason.APPEARANCE_MISMATCH, captured_at=DAY,
        ),
        await add_session(sim=True, appearance_verdict=AppearanceVerdict.MISMATCH, origin=None),
    ]
    async with WorkerSessionLocal() as db:
        db.add(
            DuplicatePlateCase(
                earlier_session_id=simulated[0], later_session_id=simulated[1], plate="51K12345"
            )
        )
        await db.commit()
    read: list[int] = []

    def record(connection, cursor, *_) -> None:
        read.append(cursor.rowcount)

    async def rows_read() -> list[int]:
        read.clear()
        async with WorkerSessionLocal() as db:
            await gate_check_stats.load(db, None, None)
        return list(read)

    event.listen(worker_engine.sync_engine, "after_cursor_execute", record)
    try:
        assert sum(await rows_read()) == 0
        # A simulated session that came in by an upload is a person's test, and is read.
        await add_session(
            sim=True, exit_hold_reason=ExitHoldReason.PLATE_MISMATCH, origin=DetectionOrigin.UPLOAD,
        )
        assert sum(await rows_read()) == 2, "the session and its entry"
    finally:
        event.remove(worker_engine.sync_engine, "after_cursor_execute", record)


async def test_db_dates_are_inclusive_and_signing_in_is_required(fresh_db):
    headers = await auth_headers()
    await add_session(exit_hold_reason=ExitHoldReason.PLATE_MISMATCH)

    for params in ({"date_from": DAY.isoformat()}, {"date_to": DAY.isoformat()}):
        assert len((await stats(headers, **params))["camera"]) == 1
    second = timedelta(seconds=1)
    for params in (
        {"date_from": (DAY + second).isoformat()},
        {"date_to": (DAY - second).isoformat()},
    ):
        assert (await stats(headers, **params))["camera"] == []
    async with api() as client:
        assert (await client.get(URL)).status_code == 401
