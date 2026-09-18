"""CSV export - FR-7.10, FR-4.7.

Every response starts with a UTF-8 BOM. Without it Excel on Windows opens the
file in the system code page and "Bãi đỗ xe" becomes mojibake, which is the
single most common way a correct export still fails its user (doc 06 rule 7).
"""

import csv
import io
from collections.abc import AsyncGenerator
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sp_schemas.enums import Source
from sp_schemas.plate import format_plate
from sqlalchemy import select

from ...models import ParkingSession, SensorReadingRow, Slot, SlotEvent
from ..deps import CurrentUser, DbSession

router = APIRouter(prefix="/api/v1/export", tags=["export"])

UTF8_BOM = "﻿"
CHUNK_ROWS = 500


def _range(from_: datetime | None, to: datetime | None, default_days: int = 30):
    to = to or datetime.now(timezone.utc)
    from_ = from_ or (to - timedelta(days=default_days))
    if from_ >= to:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "'from' must be before 'to'")
    return from_, to


def _csv_response(rows: AsyncGenerator[str, None], filename: str) -> StreamingResponse:
    return StreamingResponse(
        rows,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


async def _stream(header: list[str], records) -> AsyncGenerator[str, None]:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    yield UTF8_BOM + buffer.getvalue()

    pending = 0
    buffer.seek(0)
    buffer.truncate(0)
    for record in records:
        writer.writerow(record)
        pending += 1
        if pending >= CHUNK_ROWS:
            yield buffer.getvalue()
            buffer.seek(0)
            buffer.truncate(0)
            pending = 0
    if pending:
        yield buffer.getvalue()


@router.get("/sessions.csv")
async def export_sessions(
    session: DbSession,
    user: CurrentUser,
    from_: datetime | None = Query(default=None, alias="from"),
    to: datetime | None = None,
) -> StreamingResponse:
    from_, to = _range(from_, to)
    rows = (
        await session.execute(
            select(ParkingSession, Slot.code)
            .join(Slot, Slot.id == ParkingSession.slot_id, isouter=True)
            .where(ParkingSession.created_at >= from_, ParkingSession.created_at <= to)
            .order_by(ParkingSession.created_at.asc())
        )
    ).all()

    header = [
        "id", "status", "card_uid", "plate_in", "plate_in_conf", "plate_out",
        "plate_in_original", "vehicle_type", "color_name", "color_hex",
        "entry_gate", "exit_gate", "entry_ts", "exit_ts", "duration_s", "fee",
        "slot_code", "link_confidence", "needs_review", "mismatch_flag", "sim", "vehicle_class",
    ]
    records = (
        [
            ps.id, str(ps.status), ps.card_uid, format_plate(ps.plate_in), ps.plate_in_conf,
            format_plate(ps.plate_out), format_plate(ps.plate_in_original),
            str(ps.vehicle_type or ""), str(ps.color_name or ""), ps.color_hex or "",
            ps.entry_gate, ps.exit_gate,
            ps.entry_ts.isoformat() if ps.entry_ts else "",
            ps.exit_ts.isoformat() if ps.exit_ts else "",
            ps.duration_s, ps.fee, code or "", str(ps.link_confidence or ""),
            ps.needs_review, ps.mismatch_flag, ps.sim, str(ps.vehicle_class or ""),
        ]
        for ps, code in rows
    )
    return _csv_response(_stream(header, records), "sessions.csv")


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
    stmt = (
        select(SlotEvent, Slot.code)
        .join(Slot, Slot.id == SlotEvent.slot_id, isouter=True)
        .where(SlotEvent.ts >= from_, SlotEvent.ts <= to)
        .order_by(SlotEvent.ts.asc())
    )
    if source is not None:
        stmt = stmt.where(SlotEvent.source == source)
    rows = (await session.execute(stmt)).all()

    header = [
        "ts", "slot_id", "slot_code", "source", "state", "fill_ratio",
        "distance_mm", "confidence", "node_id", "sim", "event_id", "note",
    ]
    records = (
        [
            ev.ts.isoformat(), ev.slot_id, code or "", str(ev.source), str(ev.state),
            ev.fill_ratio, ev.distance_mm, ev.confidence, ev.node_id or "",
            ev.sim, str(ev.event_id), ev.note or "",
        ]
        for ev, code in rows
    )
    return _csv_response(_stream(header, records), "slot_events.csv")


@router.get("/sensor_readings.csv")
async def export_sensor_readings(
    session: DbSession,
    user: CurrentUser,
    from_: datetime | None = Query(default=None, alias="from"),
    to: datetime | None = None,
) -> StreamingResponse:
    from_, to = _range(from_, to, default_days=7)
    rows = (
        await session.execute(
            select(SensorReadingRow, Slot.code)
            .join(Slot, Slot.id == SensorReadingRow.slot_id, isouter=True)
            .where(SensorReadingRow.ts >= from_, SensorReadingRow.ts <= to)
            .order_by(SensorReadingRow.ts.asc())
        )
    ).all()

    header = ["ts", "node_id", "sensor_index", "slot_id", "slot_code",
              "distance_mm", "raw_state", "sim"]
    records = (
        [
            row.ts.isoformat(), row.node_id, row.sensor_index, row.slot_id,
            code or "", row.distance_mm, str(row.raw_state), row.sim,
        ]
        for row, code in rows
    )
    return _csv_response(_stream(header, records), "sensor_readings.csv")
