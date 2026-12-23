"""Races between the paths that change a session - spec 2026-09-26 sections
4.1 and 7.3.

Each race happens for real, on separate connections. The holder (connection A)
takes the row lock the path under test needs, or makes the competing change
without committing. The path runs as a task on its own connection. A third
connection waits until the path is really blocked by the holder; then the
holder commits, and the test checks what the path did once it got the row. A
path that never waits - its lock is missing - fails the wait, and the test with
it.
"""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sp_schemas import (
    CardKind,
    CardStatus,
    ColorName,
    Direction,
    SessionStatus,
    UserRole,
    VehicleType,
)
from sp_schemas.mqtt import NodeHealth
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.config import settings
from app.db import WorkerSessionLocal
from app.models import Card, Node, ParkingSession, Slot, Vehicle, Zone
from app.services import health, session_engine

from .db_helpers import (
    CAR,
    MOTO,
    add_lanes,
    add_node,
    add_zone,
    alert_count,
    api,
    auth_headers,
    capture,
    card_status,
    data,
    node_row,
    open_session,
    tap,
)

pytestmark = pytest.mark.db

#: How long the path under test may take to reach the holder's lock.
BLOCKED_DEADLINE_S = 10.0


async def backend_pid(db: AsyncSession) -> int:
    return (await db.execute(text("SELECT pg_backend_pid()"))).scalar_one()


async def wait_until_blocked_by(holder_pid: int) -> None:
    """Return once another backend waits for a lock the holder has.

    pg_locks is read live, not from a per-transaction snapshot as
    pg_stat_activity is; the watcher still ends its transaction after each look.
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + BLOCKED_DEADLINE_S
    async with WorkerSessionLocal() as watcher:
        while True:
            waiting = (
                await watcher.execute(
                    text(
                        "SELECT count(*) FROM pg_locks "
                        "WHERE NOT granted AND :holder = ANY(pg_blocking_pids(pid))"
                    ),
                    {"holder": holder_pid},
                )
            ).scalar_one()
            await watcher.rollback()
            if waiting:
                return
            if loop.time() > deadline:
                raise AssertionError("the path under test never waited for the holder's lock")
            await asyncio.sleep(0.02)


async def locked(holder: AsyncSession, session_id: int) -> ParkingSession:
    """The session row, locked by the holder."""
    query = select(ParkingSession).where(ParkingSession.id == session_id).with_for_update()
    return (await holder.execute(query)).scalars().one()


async def add_open(uid: str, *, sim: bool, entered: datetime) -> int:
    """A card in use and its OPEN session; the session's id."""
    async with WorkerSessionLocal() as db:
        db.add(Card(uid=uid, status=CardStatus.IN_USE))
        await db.flush()
        ps = ParkingSession(
            card_uid=uid, status=SessionStatus.OPEN, sim=sim, vehicle_class=MOTO,
            entry_ts=entered, created_at=entered,
        )
        db.add(ps)
        await db.commit()
        return ps.id


async def session_row(session_id: int) -> ParkingSession:
    async with WorkerSessionLocal() as db:
        return await db.get(ParkingSession, session_id)


def minutes_ago(minutes: float) -> datetime:
    return datetime.now(UTC) - timedelta(minutes=minutes)


async def locked_node(holder: AsyncSession, node_id: str) -> Node:
    """The node row, locked by the holder (spec 2026-10-01 section 8)."""
    query = select(Node).where(Node.id == node_id).with_for_update()
    return (await holder.execute(query)).scalars().one()


# --- 1: an exit against the reset's close -------------------------------------


async def test_an_exit_after_the_reset_closed_its_session_finds_no_open_session(
    fresh_db, events
):
    """The reset's close commits first. The exit then finds no open session,
    where it used to close the session a second time, with a fee."""
    session_id = await add_open("SIMG0001", sim=True, entered=minutes_ago(10))
    async with WorkerSessionLocal() as holder:
        row = await locked(holder, session_id)
        row.status, row.exit_ts = SessionStatus.FORCE_CLOSED, datetime.now(UTC)
        await holder.flush()
        holder_pid = await backend_pid(holder)
        exit_tap = asyncio.create_task(tap("gate-moto-out", Direction.EXIT, "SIMG0001"))
        await wait_until_blocked_by(holder_pid)
        await holder.commit()
    await exit_tap

    [reject] = data(events, "gate_reject")
    assert reject["reason"] == "NO_OPEN_SESSION"
    assert data(events, "session_closed") == []
    row = await session_row(session_id)
    assert (row.status, row.fee) == (SessionStatus.FORCE_CLOSED, None)


# --- 2: an operator's force-close against an exit -----------------------------


async def test_a_force_close_after_an_exit_closed_the_session_is_a_409(fresh_db, events):
    headers = await auth_headers()
    session_id = await add_open("GUEST-1", sim=False, entered=minutes_ago(60))
    async with WorkerSessionLocal() as holder:
        row = await locked(holder, session_id)
        row.status, row.exit_ts = SessionStatus.CLOSED, datetime.now(UTC)
        await holder.flush()
        holder_pid = await backend_pid(holder)
        async with api() as client:
            patch = client.patch(
                f"/api/v1/sessions/{session_id}", json={"force_close": True}, headers=headers
            )
            force_close = asyncio.create_task(patch)
            await wait_until_blocked_by(holder_pid)
            await holder.commit()
            response = await force_close

    assert response.status_code == 409, response.text
    assert response.json()["detail"] == "Session is already closed"
    assert (await session_row(session_id)).status is SessionStatus.CLOSED


# --- 3: an entry against sweep_abandoned --------------------------------------


async def test_a_tap_on_a_capture_the_sweep_abandoned_opens_a_session_of_its_own(
    fresh_db, events
):
    """The abandon commits first. The tap then counts as one with no capture
    (FR-1.5), where it used to reopen the abandoned session."""
    await add_lanes()
    await capture("gate-moto-in", Direction.ENTRY, "59K12345")
    async with WorkerSessionLocal() as db:
        [pending_id] = (await db.execute(select(ParkingSession.id))).scalars().all()
    async with WorkerSessionLocal() as holder:
        row = await locked(holder, pending_id)
        row.status = SessionStatus.ABANDONED
        await holder.flush()
        holder_pid = await backend_pid(holder)
        entry_tap = asyncio.create_task(tap("gate-moto-in", Direction.ENTRY, "GUEST-1"))
        await wait_until_blocked_by(holder_pid)
        await holder.commit()
    await entry_tap

    assert (await session_row(pending_id)).status is SessionStatus.ABANDONED
    opened = await open_session("GUEST-1")
    assert opened is not None and opened.id != pending_id
    assert opened.plate_in is None and opened.needs_review


# --- 4: sweep_abandoned against an entry --------------------------------------


async def test_the_abandon_sweep_leaves_a_session_an_entry_just_bound(fresh_db, events):
    async with WorkerSessionLocal() as db:
        db.add(Card(uid="GUEST-1", status=CardStatus.IN_USE))
        pending = ParkingSession(
            status=SessionStatus.PENDING, sim=False, vehicle_class=MOTO,
            entry_gate="gate-moto-in", created_at=minutes_ago(2),
        )
        db.add(pending)
        await db.commit()
        pending_id = pending.id
    async with WorkerSessionLocal() as holder:
        row = await locked(holder, pending_id)
        row.status, row.card_uid, row.entry_ts = SessionStatus.OPEN, "GUEST-1", datetime.now(UTC)
        await holder.flush()
        holder_pid = await backend_pid(holder)
        async with WorkerSessionLocal() as db:
            sweep = asyncio.create_task(session_engine.sweep_abandoned(db))
            await wait_until_blocked_by(holder_pid)
            await holder.commit()
            assert await sweep == 0

    assert (await session_row(pending_id)).status is SessionStatus.OPEN
    assert await alert_count() == 0 and data(events, "alert") == []


# --- 5: the not-returned sweep against an exit --------------------------------


async def test_the_not_returned_sweep_leaves_a_card_an_exit_just_took_back(fresh_db, events):
    session_id = await add_open("GUEST-1", sim=False, entered=minutes_ago(25 * 60))
    async with WorkerSessionLocal() as holder:
        row = await locked(holder, session_id)
        row.status, row.exit_ts = SessionStatus.CLOSED, datetime.now(UTC)
        (await holder.get(Card, "GUEST-1")).status = CardStatus.AVAILABLE
        await holder.flush()
        holder_pid = await backend_pid(holder)
        async with WorkerSessionLocal() as db:
            sweep = asyncio.create_task(session_engine.sweep_cards_not_returned(db))
            await wait_until_blocked_by(holder_pid)
            await holder.commit()
            assert await sweep == 0

    assert await card_status("GUEST-1") is CardStatus.AVAILABLE
    assert await alert_count() == 0


# --- 6: the reset against a lock that is never released -----------------------


async def test_a_reset_that_cannot_lock_a_row_counts_it_failed_and_answers(fresh_db, events):
    """A stuck transaction holds the row for the whole reset. With a lock
    timeout the reset gives up on that row, counts it, and still answers (spec
    2026-09-26 section 4.4); the row stays OPEN for the hourly sweep. The close
    loop already worked this way: this pins what section 4.4 relies on.

    The reset runs on an engine whose every connection has a 500 ms lock
    timeout, set the way DB_LOCK_TIMEOUT_MS sets the app's. A SET on one
    connection would not survive the reset's first commit, which hands its
    NullPool connection back."""
    session_id = await add_open("SIMG0001", sim=True, entered=minutes_ago(10))
    impatient = create_async_engine(
        settings.database_url,
        poolclass=NullPool,
        connect_args={"server_settings": {"lock_timeout": "500"}},
    )
    loop = asyncio.get_running_loop()
    try:
        async with WorkerSessionLocal() as holder:
            await locked(holder, session_id)
            async with AsyncSession(impatient, expire_on_commit=False) as db:
                started = loop.time()
                counts = await session_engine.retire_sim_sessions(db)
                elapsed = loop.time() - started
            await holder.rollback()
    finally:
        await impatient.dispose()

    assert counts == session_engine.SimRetirement(closed=0, abandoned=0, failed=1)
    assert elapsed < 3.0
    assert (await session_row(session_id)).status is SessionStatus.OPEN


# --- 9: the reset's PENDING step against an entry -----------------------------


async def test_the_reset_closes_a_pending_session_an_entry_just_bound(fresh_db, events):
    """The entry's bind commits first. The reset's abandon step then skips the
    session, and the reset closes it as the OPEN session it now is, releasing
    its card; the select-then-set it replaced abandoned it with the card still
    in use."""
    async with WorkerSessionLocal() as db:
        db.add(Card(uid="SIMG0001"))
        pending = ParkingSession(
            status=SessionStatus.PENDING, sim=True, vehicle_class=MOTO,
            entry_gate="gate-moto-in", created_at=datetime.now(UTC),
        )
        db.add(pending)
        await db.commit()
        pending_id = pending.id
    async with WorkerSessionLocal() as holder:
        row = await locked(holder, pending_id)
        row.status, row.card_uid, row.entry_ts = SessionStatus.OPEN, "SIMG0001", datetime.now(UTC)
        (await holder.get(Card, "SIMG0001")).status = CardStatus.IN_USE
        await holder.flush()
        holder_pid = await backend_pid(holder)
        async with WorkerSessionLocal() as db:
            reset = asyncio.create_task(session_engine.retire_sim_sessions(db))
            await wait_until_blocked_by(holder_pid)
            await holder.commit()
            counts = await reset

    assert counts == session_engine.SimRetirement(closed=1, abandoned=0, failed=0)
    assert (await session_row(pending_id)).status is SessionStatus.FORCE_CLOSED
    assert await card_status("SIMG0001") is CardStatus.AVAILABLE


# --- 7: two registrations binding one vehicle ---------------------------------


async def test_two_tags_registered_to_one_vehicle_at_once_answer_409(fresh_db, events):
    """Both pass the one-tag-per-vehicle check before either commits. The second
    then meets uq_cards_registered_vehicle, and the error net answers 409
    instead of a 500 (spec 2026-09-26 section 5.2)."""
    headers = await auth_headers()
    async with WorkerSessionLocal() as db:
        vehicle = Vehicle(plate_norm="59F123456", plate_text="59F1-234.56", vehicle_class=MOTO)
        db.add_all([vehicle, Card(uid="GUEST-1"), Card(uid="GUEST-2")])
        await db.commit()
        vehicle_id = vehicle.id
    async with WorkerSessionLocal() as holder:
        tag = await holder.get(Card, "GUEST-1")
        tag.kind, tag.vehicle_id = CardKind.REGISTERED, vehicle_id
        await holder.flush()
        holder_pid = await backend_pid(holder)
        async with api() as client:
            put = client.put(
                "/api/v1/cards/GUEST-2/registration",
                json={"plate": "59F1-234.56", "vehicle_class": "motorbike"},
                headers=headers,
            )
            register = asyncio.create_task(put)
            await wait_until_blocked_by(holder_pid)
            await holder.commit()
            response = await register

    assert response.status_code == 409, response.text
    assert response.json()["detail"] == (
        "This conflicts with a change saved at the same time. Reload and try again."
    )
    async with WorkerSessionLocal() as db:
        assert (await db.get(Card, "GUEST-2")).kind is CardKind.GUEST


# --- 8: two registrations of one new plate ------------------------------------


async def test_a_registration_naming_a_plate_being_created_shares_its_vehicle(
    fresh_db, events
):
    """The vehicle row is an INSERT ... ON CONFLICT DO NOTHING, then a read. The
    registration waits for the other insert, then binds its vehicle, where a
    read-then-insert answered 500 (spec 2026-09-26 section 5.1)."""
    headers = await auth_headers()
    async with WorkerSessionLocal() as db:
        db.add(Card(uid="GUEST-1"))
        await db.commit()
    async with WorkerSessionLocal() as holder:
        vehicle = Vehicle(plate_norm="59F123456", plate_text="59F1-234.56")
        holder.add(vehicle)
        await holder.flush()
        vehicle_id = vehicle.id
        holder_pid = await backend_pid(holder)
        async with api() as client:
            put = client.put(
                "/api/v1/cards/GUEST-1/registration",
                json={"plate": "59F1-234.56", "vehicle_class": "motorbike"},
                headers=headers,
            )
            register = asyncio.create_task(put)
            await wait_until_blocked_by(holder_pid)
            await holder.commit()
            response = await register

    assert response.status_code == 200, response.text
    assert response.json()["vehicle"]["id"] == vehicle_id


# --- 10: the close loop against an exit -----------------------------------------


async def test_the_reset_leaves_a_simulated_session_an_exit_just_closed(fresh_db, events):
    """The exit's close commits while the reset's close loop waits on the row.
    The loop's check then skips it: counted neither closed nor failed, left
    CLOSED with its fee, and no second session_closed (2b follow-ups section 2,
    the two-session lock test)."""
    session_id = await add_open("SIMG0001", sim=True, entered=minutes_ago(10))
    async with WorkerSessionLocal() as holder:
        row = await locked(holder, session_id)
        row.status, row.exit_ts, row.fee = SessionStatus.CLOSED, datetime.now(UTC), 2_000
        (await holder.get(Card, "SIMG0001")).status = CardStatus.AVAILABLE
        await holder.flush()
        holder_pid = await backend_pid(holder)
        async with WorkerSessionLocal() as db:
            reset = asyncio.create_task(session_engine.retire_sim_sessions(db))
            await wait_until_blocked_by(holder_pid)
            await holder.commit()
            counts = await reset

    assert counts == session_engine.SimRetirement(closed=0, abandoned=0, failed=0)
    row = await session_row(session_id)
    assert (row.status, row.fee) == (SessionStatus.CLOSED, 2_000)
    assert data(events, "session_closed") == []
    assert await card_status("SIMG0001") is CardStatus.AVAILABLE


# --- 11: a heartbeat against a retire -----------------------------------------


async def test_a_heartbeat_waits_for_a_retire_and_leaves_the_node_retired(fresh_db, events):
    """record_health locks the node row before it writes. A retire committing
    meanwhile is then seen, and the heartbeat is history only, where it used to
    write online = true onto the node just retired (spec 2026-10-01 section 8)."""
    await add_node("zone-m-1", online=False, last_seen=minutes_ago(10))
    async with WorkerSessionLocal() as holder:
        node = await locked_node(holder, "zone-m-1")
        node.retired_at = datetime.now(UTC)
        await holder.flush()
        holder_pid = await backend_pid(holder)
        async with WorkerSessionLocal() as db:
            message = NodeHealth(online=True, ts=datetime.now(UTC))
            beat = asyncio.create_task(health.record_health(db, "zone-m-1", message))
            await wait_until_blocked_by(holder_pid)
            await holder.commit()
            outcome = await beat
            await db.commit()

    assert outcome is health.HealthOutcome.RECORDED
    node = await node_row("zone-m-1")
    assert node.retired_at is not None
    assert node.online is False


# --- 12: the offline sweep against a heartbeat --------------------------------


async def test_the_offline_sweep_leaves_a_node_a_heartbeat_just_refreshed(fresh_db, events):
    """The sweep selects its stale nodes FOR UPDATE, so Postgres checks the
    condition again on a row a heartbeat has just changed. The node stays
    online, with no CRITICAL alert, where the sweep used to overwrite it."""
    await add_node("zone-m-1", online=True, last_seen=minutes_ago(10))
    async with WorkerSessionLocal() as holder:
        node = await locked_node(holder, "zone-m-1")
        node.last_seen = datetime.now(UTC)
        await holder.flush()
        holder_pid = await backend_pid(holder)
        async with WorkerSessionLocal() as db:
            sweep = asyncio.create_task(health.sweep_offline(db))
            await wait_until_blocked_by(holder_pid)
            await holder.commit()
            swept = await sweep

    assert swept == 0
    assert (await node_row("zone-m-1")).online is True
    assert await alert_count() == 0


# --- 13: a zone patch naming a node being retired -----------------------------


async def test_a_zone_patch_naming_a_node_being_retired_is_refused(fresh_db, events):
    """require_node reads the node FOR SHARE, so it waits for the retire and
    then sees it: 422, where the zone used to end up on a retired node
    (spec 2026-10-01 section 8)."""
    headers = await auth_headers()
    await add_node("zone-m-9")
    zone_id = await add_zone("Z9")
    async with WorkerSessionLocal() as holder:
        node = await locked_node(holder, "zone-m-9")
        node.retired_at, node.online = datetime.now(UTC), False
        await holder.flush()
        holder_pid = await backend_pid(holder)
        async with api() as client:
            patch = client.patch(
                f"/api/v1/zones/{zone_id}", json={"node_id": "zone-m-9"}, headers=headers
            )
            rewire = asyncio.create_task(patch)
            await wait_until_blocked_by(holder_pid)
            await holder.commit()
            response = await rewire

    assert (response.status_code, response.json()["detail"]) == (
        422, "Node zone-m-9 is retired"
    )


# --- 14: a retire against a zone patch naming its node ------------------------


async def test_a_retire_waits_for_a_zone_patch_naming_its_node(fresh_db, events):
    """The retire locks the node FOR UPDATE before it counts the node's users,
    so it waits for a zone route holding the node FOR SHARE, then counts that
    zone: 409, where the node used to be retired under the zone."""
    headers = await auth_headers(UserRole.ADMIN)
    await add_node("zone-m-9")
    zone_id = await add_zone("Z9")
    async with WorkerSessionLocal() as holder:
        await holder.execute(
            select(Node).where(Node.id == "zone-m-9").with_for_update(read=True)
        )
        (await holder.get(Zone, zone_id)).node_id = "zone-m-9"
        await holder.flush()
        holder_pid = await backend_pid(holder)
        async with api() as client:
            retire = asyncio.create_task(
                client.post("/api/v1/nodes/zone-m-9/retire", headers=headers)
            )
            await wait_until_blocked_by(holder_pid)
            await holder.commit()
            response = await retire

    assert (response.status_code, response.json()["detail"]) == (
        409,
        f"Node zone-m-9 is used by zone {zone_id}. "
        "Point them at another node or deactivate them first.",
    )
    assert (await node_row("zone-m-9")).retired_at is None


# --- 15: a slot created in a zone being re-classed ----------------------------


async def test_a_slot_created_in_a_zone_being_reclassed_takes_the_new_class(fresh_db, events):
    """create_slot reads its zone FOR SHARE, so it waits for the class change
    and then takes the zone's new class, where it used to take the old one and
    leave a motorbike bay in a car zone (spec 2026-10-01 section 8)."""
    headers = await auth_headers()
    zone_id = await add_zone("Z9", accepts=MOTO)
    async with WorkerSessionLocal() as holder:
        query = select(Zone).where(Zone.id == zone_id).with_for_update()
        (await holder.execute(query)).scalars().one().accepts = CAR
        await holder.flush()
        holder_pid = await backend_pid(holder)
        async with api() as client:
            post = client.post(
                "/api/v1/slots", json={"zone_id": zone_id, "code": "Z9-01"}, headers=headers
            )
            create = asyncio.create_task(post)
            await wait_until_blocked_by(holder_pid)
            await holder.commit()
            response = await create

    assert response.status_code == 201, response.text
    assert response.json()["accepts"] == "car"


# --- 16: a class change against a slot being created -------------------------


async def test_a_class_change_waits_for_a_slot_being_created_in_the_zone(fresh_db, events):
    """patch_zone locks the zone FOR UPDATE before it counts the active slots,
    so it waits for a slot create holding the zone FOR SHARE, then counts that
    slot: 409, where the zone used to change class under an active slot."""
    headers = await auth_headers()
    zone_id = await add_zone("Z9", accepts=MOTO)
    async with WorkerSessionLocal() as holder:
        await holder.execute(select(Zone).where(Zone.id == zone_id).with_for_update(read=True))
        holder.add(Slot(zone_id=zone_id, code="Z9-01", accepts=MOTO))
        await holder.flush()
        holder_pid = await backend_pid(holder)
        async with api() as client:
            patch = client.patch(
                f"/api/v1/zones/{zone_id}", json={"accepts": "car"}, headers=headers
            )
            reclass = asyncio.create_task(patch)
            await wait_until_blocked_by(holder_pid)
            await holder.commit()
            response = await reclass

    assert (response.status_code, response.json()["detail"]) == (
        409, "Zone Z9 has 1 active slot; deactivate it first"
    )


# --- two entry gates reading one new plate ------------------------------------


async def test_two_entries_with_one_new_plate_share_its_vehicle(fresh_db, events):
    """Photos of two gates are handled at the same time (plan 5b). Both find no vehicle on the
    plate; the second insert waits for the first, then counts a visit of that vehicle, where a
    read-then-insert lost its session to a unique violation."""
    await add_lanes()
    async with WorkerSessionLocal() as holder:
        vehicle = Vehicle(plate_norm="59F123456", plate_text="59F1-234.56", visit_count=1)
        holder.add(vehicle)
        await holder.flush()
        vehicle_id = vehicle.id
        holder_pid = await backend_pid(holder)
        entry = asyncio.create_task(
            capture("gate-moto-in", Direction.ENTRY, "59F123456", color=ColorName.RED)
        )
        await wait_until_blocked_by(holder_pid)
        await holder.commit()
    session_id = await entry

    ps = await session_row(session_id)
    assert (ps.status, ps.plate_in, ps.vehicle_id) == (
        SessionStatus.PENDING, "59F123456", vehicle_id,
    )
    async with WorkerSessionLocal() as db:
        [vehicle] = (await db.execute(select(Vehicle))).scalars().all()
    assert (vehicle.visit_count, vehicle.vehicle_class) == (2, MOTO)
    assert vehicle.color_name is ColorName.RED


async def test_a_new_plate_still_makes_the_vehicle_it_made(fresh_db, events):
    """What the first entry of a plate writes, field by field."""
    await add_lanes()
    session_id = await capture(
        "gate-car-in", Direction.ENTRY, "51K12345", CAR,
        vehicle_type=VehicleType.SEDAN, color=ColorName.WHITE,
    )
    ps = await session_row(session_id)
    async with WorkerSessionLocal() as db:
        [vehicle] = (await db.execute(select(Vehicle))).scalars().all()
    assert ps.vehicle_id == vehicle.id
    assert vehicle.first_seen == vehicle.last_seen == ps.created_at
    assert vehicle.model_dump(exclude={"id", "first_seen", "last_seen"}) == {
        "plate_norm": "51K12345",
        "plate_text": "51K12345",
        "vehicle_type": VehicleType.SEDAN,
        "vehicle_class": CAR,
        "color_name": ColorName.WHITE,
        "color_hex": None,
        "owner_name": None,
        "owner_ref": None,
        "visit_count": 1,
        "inconsistent": False,
    }
