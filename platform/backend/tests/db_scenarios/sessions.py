"""Sessions and the KPI row against a real PostgreSQL - spec 2026-09-17
sections 4.4 and 4.6.

Run by tests/test_db_scenarios.py (platform/check.py --only db) on its own
freshly migrated throwaway database, never on `spl`.
"""

import asyncio
from datetime import UTC, datetime, timedelta

from sp_schemas import CardKind, SessionStatus, UserRole, VehicleClass

from app.api.v1 import sessions, stats, vehicles
from app.api.v1.stats import local_day_start
from app.db import WorkerSessionLocal
from app.models import Card, ParkingSession, User, Vehicle

MOTO, CAR = VehicleClass.MOTORBIKE, VehicleClass.CAR


def stay(card, vehicle_class, status, fee, exit_ts, **extra) -> ParkingSession:
    entry = exit_ts - timedelta(hours=1)
    # The card's kind as the engine stores it at entry (spec 2026-10-01
    # section 5.1); a tag's plate is passed in.
    kind = CardKind.REGISTERED if card.startswith("REG") else CardKind.GUEST
    extra.setdefault("card_kind", kind)
    return ParkingSession(
        card_uid=card, vehicle_class=vehicle_class, status=status, fee=fee,
        entry_ts=entry, exit_ts=exit_ts, created_at=entry, **extra,
    )


def listing(db, viewer, **filters):
    arguments = dict(
        from_=None, to=None, status_filter=None, vehicle_class=None, plate=None,
        card=None, type_=None, color=None, flag=None, page=1, page_size=50,
    )
    arguments.update(filters)
    return sessions.list_sessions(db, viewer, **arguments)


async def main() -> None:
    today = local_day_start(datetime.now(UTC))
    async with WorkerSessionLocal() as db:
        viewer = User(username="harness-viewer", password_hash="x", role=UserRole.VIEWER)
        tagged = Vehicle(plate_norm="59F123456", plate_text="59F1-234.56", vehicle_class=MOTO)
        db.add_all([viewer, tagged])
        await db.flush()
        db.add_all([
            Card(uid="REG0001", kind=CardKind.REGISTERED, vehicle_id=tagged.id),
            Card(uid="GUEST-1"),
        ])
        await db.flush()
        rows = [
            # Closed today, lot time: counted as revenue.
            stay(
                "REG0001", MOTO, SessionStatus.CLOSED, 2_000, today + timedelta(hours=9),
                vehicle_id=tagged.id, tag_plate="59F123456",
            ),
            stay("GUEST-1", MOTO, SessionStatus.FORCE_CLOSED, 13_000, today + timedelta(hours=22)),
            stay("GUEST-1", CAR, SessionStatus.CLOSED, 0, today + timedelta(hours=10)),
            # Closed a minute before the lot's midnight: yesterday.
            stay("GUEST-1", MOTO, SessionStatus.CLOSED, 3_000, today - timedelta(minutes=1)),
            # Not revenue: no fee computed, or never closed.
            stay("GUEST-1", MOTO, SessionStatus.CLOSED, None, today + timedelta(hours=11)),
            stay("GUEST-1", MOTO, SessionStatus.ABANDONED, 5_000, today + timedelta(hours=12)),
        ]
        db.add_all(rows)
        await db.commit()
        viewer_id, tagged_id, tag_session_id = viewer.id, tagged.id, rows[0].id

    async with WorkerSessionLocal() as db:
        viewer = await db.get(User, viewer_id)

        summary = await stats.summary(db, viewer)
        assert (summary.revenue_today.motorbike, summary.revenue_today.car) == (15_000, 0), summary
        # Entries on the lot's day: every stay above but yesterday's.
        assert summary.entries_today == 5, summary

        cars = await listing(db, viewer, vehicle_class=CAR)
        assert [item.vehicle_class for item in cars.items] == [CAR], cars.items

        detail = await sessions.get_session_detail(tag_session_id, db, viewer)
        assert (detail.card_kind, detail.tag_plate) == (
            CardKind.REGISTERED, "59F1-234.56"
        ), detail

        history = await vehicles.vehicle_sessions(tagged_id, db, viewer, page=1, page_size=50)
        assert [item.tag_plate for item in history.items] == ["59F1-234.56"], history.items

        guests = await listing(db, viewer, card="GUEST-1")
        assert len(guests.items) == 5, guests.items
        assert {item.card_kind for item in guests.items} == {CardKind.GUEST}, guests.items
        assert all(item.tag_plate is None for item in guests.items), guests.items

    # The tag moves to another vehicle. The session still shows the plate its
    # exit was checked against, not the tag's registration now.
    async with WorkerSessionLocal() as db:
        other = Vehicle(plate_norm="59F177777", plate_text="59F1-777.77", vehicle_class=MOTO)
        db.add(other)
        await db.flush()
        (await db.get(Card, "REG0001")).vehicle_id = other.id
        await db.commit()
    async with WorkerSessionLocal() as db:
        viewer = await db.get(User, viewer_id)
        detail = await sessions.get_session_detail(tag_session_id, db, viewer)
        assert detail.tag_plate == "59F1-234.56", detail

    print("SESSIONS OK")


asyncio.run(main())
