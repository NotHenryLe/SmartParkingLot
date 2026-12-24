"""CSV export - FR-7.10, FR-4.7.

Every response starts with a UTF-8 BOM. Without it Excel on Windows opens the
file in the system code page and "Bãi đỗ xe" becomes mojibake, which is the
single most common way a correct export still fails its user (doc 06 rule 7).

A file is read and written a page at a time. Read in one go, a month of slot
events stopped the whole backend for 21 s and took 2 GB (measured 2026-12-24):
no card tap was answered, and every node was marked offline.
"""

import asyncio
import csv
import io
from collections.abc import AsyncGenerator, Callable, Iterable, Sequence
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sp_schemas.enums import Source
from sp_schemas.plate import format_plate
from sqlalchemy import Row, Select, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from ...models import ParkingSession, SensorReadingRow, Slot, SlotEvent
from ..deps import CurrentUser, DbSession

router = APIRouter(prefix="/api/v1/export", tags=["export"])

UTF8_BOM = "﻿"
#: How many rows are read and written before everything else gets a turn: about 10 ms of work.
PAGE_ROWS = 1000
#: Held while a page is read, so that exports at the same time take turns with each other, and
#: all of them together leave as much to everything else as one does.
_reading = asyncio.Lock()


def _range(from_: datetime | None, to: datetime | None, default_days: int = 30):
    to = to or datetime.now(UTC)
    from_ = from_ or (to - timedelta(days=default_days))
    if from_ >= to:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "'from' must be before 'to'")
    return from_, to


async def _pages(
    session: AsyncSession, stmt: Select, at: InstrumentedAttribute, from_: datetime, to: datetime
) -> AsyncGenerator[Sequence[Row], None]:
    """The rows of `stmt` between the two times, in the order of `at`, a column of its first
    entity.

    Each page is a query and a transaction of its own, not a part of one long read: a client that
    takes the file slowly, or stops, then holds no connection of the pool and no lock. Behind a
    lock held that long the daily deletion of old rows would wait, and behind that every write.
    """
    # The sign-in was checked on this session: its connection goes back before the wait for a turn.
    await session.commit()
    limit = PAGE_ROWS
    while True:
        page = stmt.where(at >= from_, at <= to).order_by(at.asc()).limit(limit)
        async with _reading:
            rows = (await session.execute(page)).all()
            await session.commit()
        if len(rows) < limit:
            yield rows
            return
        # One message writes many rows with the same time, and nothing says in which order they
        # come. So those of the last time, which may go on after this page, wait for the next one.
        last = getattr(rows[-1][0], at.key)
        whole = [row for row in rows if getattr(row[0], at.key) != last]
        if whole:
            yield whole
            from_, limit = last, PAGE_ROWS
        else:
            limit *= 2


def _csv_text(records: Iterable[list]) -> str:
    buffer = io.StringIO()
    csv.writer(buffer, lineterminator="\n").writerows(records)
    return buffer.getvalue()


async def _csv_response(
    header: list[str],
    pages: AsyncGenerator[Sequence[Row], None],
    record: Callable[[Row], list],
    filename: str,
) -> StreamingResponse:
    # Read before the answer begins, so that an error is answered as one, not with a file that
    # ends early.
    first = await anext(pages)

    async def content() -> AsyncGenerator[str, None]:
        yield UTF8_BOM + _csv_text([header, *map(record, first)])
        async for rows in pages:
            yield _csv_text(map(record, rows))

    return StreamingResponse(
        content(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/sessions.csv")
async def export_sessions(
    session: DbSession,
    user: CurrentUser,
    from_: datetime | None = Query(default=None, alias="from"),
    to: datetime | None = None,
) -> StreamingResponse:
    from_, to = _range(from_, to)
    stmt = select(ParkingSession, Slot.code).join(
        Slot, Slot.id == ParkingSession.slot_id, isouter=True
    )

    header = [
        "id", "status", "card_uid", "plate_in", "plate_in_conf", "plate_out",
        "plate_in_original", "vehicle_type", "color_name", "color_hex",
        "entry_gate", "exit_gate", "entry_ts", "exit_ts", "duration_s", "fee",
        "slot_code", "link_confidence", "needs_review", "mismatch_flag", "sim", "vehicle_class",
    ]

    def record(row: Row) -> list:
        ps, code = row
        return [
            ps.id, str(ps.status), ps.card_uid, format_plate(ps.plate_in), ps.plate_in_conf,
            format_plate(ps.plate_out), format_plate(ps.plate_in_original),
            str(ps.vehicle_type or ""), str(ps.color_name or ""), ps.color_hex or "",
            ps.entry_gate, ps.exit_gate,
            ps.entry_ts.isoformat() if ps.entry_ts else "",
            ps.exit_ts.isoformat() if ps.exit_ts else "",
            ps.duration_s, ps.fee, code or "", str(ps.link_confidence or ""),
            ps.needs_review, ps.mismatch_flag, ps.sim, str(ps.vehicle_class or ""),
        ]

    pages = _pages(session, stmt, ParkingSession.created_at, from_, to)
    return await _csv_response(header, pages, record, "sessions.csv")


@router.get("/slot_events.csv")
async def export_slot_events(
    session: DbSession,
    user: CurrentUser,
    from_: datetime | None = Query(default=None, alias="from"),
    to: datetime | None = None,
    source: Source | None = None,
) -> StreamingResponse:
    """The comparison dataset. Exporting without a source filter is the point:
    both sources come out side by side, which is what makes the study
    reproducible from a fresh clone plus a DB dump (FR-10.8)."""
    from_, to = _range(from_, to)
    stmt = select(SlotEvent, Slot.code).join(Slot, Slot.id == SlotEvent.slot_id, isouter=True)
    if source is not None:
        stmt = stmt.where(SlotEvent.source == source)

    header = [
        "ts", "slot_id", "slot_code", "source", "state", "fill_ratio",
        "distance_mm", "confidence", "node_id", "sim", "event_id", "note",
    ]

    def record(row: Row) -> list:
        ev, code = row
        return [
            ev.ts.isoformat(), ev.slot_id, code or "", str(ev.source), str(ev.state),
            ev.fill_ratio, ev.distance_mm, ev.confidence, ev.node_id or "",
            ev.sim, str(ev.event_id), ev.note or "",
        ]

    pages = _pages(session, stmt, SlotEvent.ts, from_, to)
    return await _csv_response(header, pages, record, "slot_events.csv")


@router.get("/sensor_readings.csv")
async def export_sensor_readings(
    session: DbSession,
    user: CurrentUser,
    from_: datetime | None = Query(default=None, alias="from"),
    to: datetime | None = None,
) -> StreamingResponse:
    from_, to = _range(from_, to, default_days=7)
    stmt = select(SensorReadingRow, Slot.code).join(
        Slot, Slot.id == SensorReadingRow.slot_id, isouter=True
    )

    header = ["ts", "node_id", "sensor_index", "slot_id", "slot_code",
              "distance_mm", "raw_state", "sim"]

    def record(row: Row) -> list:
        reading, code = row
        return [
            reading.ts.isoformat(), reading.node_id, reading.sensor_index, reading.slot_id,
            code or "", reading.distance_mm, str(reading.raw_state), reading.sim,
        ]

    pages = _pages(session, stmt, SensorReadingRow.ts, from_, to)
    return await _csv_response(header, pages, record, "sensor_readings.csv")
