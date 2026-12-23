"""Analytics - FR-8.7.

Occupancy over time is computed by taking each slot's last known state in each
bucket (DISTINCT ON) and carrying it forward across buckets where that slot said
nothing. Nodes only emit on change plus a 60 s keep-alive (doc 06 section 4.3),
so gaps are normal and a bucket with no event means "unchanged", not "unknown".

The carry-forward is done in Python rather than with time_bucket_gapfill/locf: at
10 slots over 30 days it is a few thousand rows, and it keeps these queries
readable and portable for whoever reproduces the report.
"""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException, Query, status
from sp_schemas.api import (
    DistributionItem,
    DwellBucket,
    DwellStats,
    HeatmapCell,
    OccupancyPoint,
    RevenueToday,
    SlotTurnover,
    StatsSummary,
    TrafficPoint,
)
from sp_schemas.enums import SessionStatus, Source
from sqlalchemy import func, select, text

from ...models import ParkingSession, Slot
from ...models.base import LOT_TZ
from ...services import duplicate_plates
from ..deps import CurrentUser, DbSession

router = APIRouter(prefix="/api/v1/stats", tags=["stats"])

#: Allowlist. The bucket string is interpolated into SQL, so it can never come
#: straight from the query string.
BUCKETS: dict[str, str] = {
    "5m": "5 minutes",
    "15m": "15 minutes",
    "1h": "1 hour",
    "6h": "6 hours",
    "1d": "1 day",
}

BUCKET_SECONDS: dict[str, int] = {
    "5m": 300, "15m": 900, "1h": 3600, "6h": 21600, "1d": 86400,
}

#: Doc 02 section 4.2 taxonomy, with representative swatches so the colour
#: distribution chart can be drawn in the colours it describes.
COLOR_SWATCH: dict[str, str] = {
    "white": "#F8FAFC", "black": "#111827", "silver": "#C0C4C8", "grey": "#6B7280",
    "red": "#DC2626", "blue": "#2563EB", "green": "#16A34A", "yellow": "#FACC15",
    "orange": "#F97316", "brown_beige": "#A47551", "other": "#94A3B8",
}


def _range(from_: datetime | None, to: datetime | None, default_hours: int = 24):
    to = to or datetime.now(UTC)
    from_ = from_ or (to - timedelta(hours=default_hours))
    if from_ >= to:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "'from' must be before 'to'")
    return from_, to


async def _occupancy_series(
    session,
    from_: datetime,
    to: datetime,
    bucket: str,
    zone_id: int | None,
    source: Source | None,
) -> list[OccupancyPoint]:
    interval = BUCKETS[bucket]
    source_clause = (
        "e.source = :source" if source is not None else "e.source = s.primary_source::text"
    )
    zone_clause = "AND s.zone_id = :zone_id" if zone_id is not None else ""

    sql = text(
        f"""
        SELECT DISTINCT ON (bucket, e.slot_id)
               time_bucket(INTERVAL '{interval}', e.ts) AS bucket,
               e.slot_id,
               e.state,
               s.zone_id
        FROM slot_events e
        JOIN slots s ON s.id = e.slot_id
        WHERE e.ts >= :from_ts AND e.ts < :to_ts
          AND e.sim = FALSE
          AND s.is_active = TRUE
          AND {source_clause}
          {zone_clause}
        ORDER BY bucket, e.slot_id, e.ts DESC
        """
    )
    params = {"from_ts": from_, "to_ts": to}
    if source is not None:
        params["source"] = source.value
    if zone_id is not None:
        params["zone_id"] = zone_id
    rows = (await session.execute(sql, params)).all()

    # How many slots are in scope. Occupancy is a fraction of the lot, so the
    # denominator must be the lot, not "slots that happened to report".
    total_stmt = select(func.count()).select_from(Slot).where(Slot.is_active.is_(True))
    if zone_id is not None:
        total_stmt = total_stmt.where(Slot.zone_id == zone_id)
    total_slots = (await session.execute(total_stmt)).scalar_one()

    by_bucket: dict[datetime, dict[int, str]] = {}
    for bucket_ts, slot_id, state, _zone in rows:
        by_bucket.setdefault(bucket_ts, {})[slot_id] = state

    step = timedelta(seconds=BUCKET_SECONDS[bucket])
    cursor = min(by_bucket) if by_bucket else from_
    carried: dict[int, str] = {}
    points: list[OccupancyPoint] = []

    while cursor < to:
        carried.update(by_bucket.get(cursor, {}))
        occupied = sum(1 for state in carried.values() if state == "occupied")
        points.append(
            OccupancyPoint(
                bucket=cursor,
                zone_id=zone_id,
                avg_occupied=float(occupied),
                avg_total=float(total_slots),
                occupancy_pct=round(100.0 * occupied / total_slots, 2) if total_slots else 0.0,
            )
        )
        cursor += step
    return points


@router.get("/occupancy", response_model=list[OccupancyPoint])
async def occupancy(
    session: DbSession,
    user: CurrentUser,
    bucket: str = Query(default="1h"),
    from_: datetime | None = Query(default=None, alias="from"),
    to: datetime | None = None,
    zone: int | None = None,
    source: Source | None = Query(
        default=None, description="Defaults to each slot's primary_source."
    ),
) -> list[OccupancyPoint]:
    if bucket not in BUCKETS:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"bucket must be one of {sorted(BUCKETS)}"
        )
    from_, to = _range(from_, to, default_hours=24)
    return await _occupancy_series(session, from_, to, bucket, zone, source)


@router.get("/traffic", response_model=list[TrafficPoint])
async def traffic(
    session: DbSession,
    user: CurrentUser,
    bucket: str = Query(default="1h"),
    from_: datetime | None = Query(default=None, alias="from"),
    to: datetime | None = None,
) -> list[TrafficPoint]:
    if bucket not in BUCKETS:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"bucket must be one of {sorted(BUCKETS)}"
        )
    from_, to = _range(from_, to, default_hours=24)
    interval = BUCKETS[bucket]

    sql = text(
        f"""
        WITH entries AS (
            SELECT time_bucket(INTERVAL '{interval}', entry_ts) AS bucket, COUNT(*) AS n
            FROM sessions
            WHERE entry_ts >= :from_ts AND entry_ts < :to_ts AND sim = FALSE
            GROUP BY 1
        ), exits AS (
            SELECT time_bucket(INTERVAL '{interval}', exit_ts) AS bucket, COUNT(*) AS n
            FROM sessions
            WHERE exit_ts >= :from_ts AND exit_ts < :to_ts AND sim = FALSE
            GROUP BY 1
        )
        SELECT COALESCE(entries.bucket, exits.bucket) AS bucket,
               COALESCE(entries.n, 0) AS entries,
               COALESCE(exits.n, 0) AS exits
        FROM entries FULL OUTER JOIN exits ON entries.bucket = exits.bucket
        ORDER BY 1
        """
    )
    rows = (await session.execute(sql, {"from_ts": from_, "to_ts": to})).all()
    return [TrafficPoint(bucket=b, entries=e, exits=x) for b, e, x in rows]


@router.get("/dwell", response_model=DwellStats)
async def dwell(
    session: DbSession,
    user: CurrentUser,
    from_: datetime | None = Query(default=None, alias="from"),
    to: datetime | None = None,
) -> DwellStats:
    from_, to = _range(from_, to, default_hours=24 * 7)
    rows = (
        await session.execute(
            select(ParkingSession.duration_s).where(
                ParkingSession.duration_s.is_not(None),
                ParkingSession.exit_ts >= from_,
                ParkingSession.exit_ts <= to,
                ParkingSession.sim.is_(False),
            )
        )
    ).scalars().all()

    durations = sorted(int(d) for d in rows if d is not None)
    if not durations:
        return DwellStats(count=0, median_s=None, p95_s=None, mean_s=None, histogram=[])

    def percentile(p: float) -> float:
        index = min(len(durations) - 1, int(round((len(durations) - 1) * p)))
        return float(durations[index])

    edges = [0, 900, 1800, 3600, 7200, 14400, 28800, 86400, 10**9]
    histogram = []
    for lower, upper in zip(edges, edges[1:], strict=False):
        count = sum(1 for d in durations if lower <= d < upper)
        if count or upper <= 86400:
            histogram.append(DwellBucket(lower_s=lower, upper_s=upper, count=count))

    return DwellStats(
        count=len(durations),
        median_s=percentile(0.5),
        p95_s=percentile(0.95),
        mean_s=round(sum(durations) / len(durations), 1),
        histogram=histogram,
    )


@router.get("/distribution", response_model=list[DistributionItem])
async def distribution(
    session: DbSession,
    user: CurrentUser,
    dim: str = Query(default="type", pattern="^(type|color)$"),
    from_: datetime | None = Query(default=None, alias="from"),
    to: datetime | None = None,
) -> list[DistributionItem]:
    from_, to = _range(from_, to, default_hours=24 * 30)
    column = ParkingSession.vehicle_type if dim == "type" else ParkingSession.color_name
    rows = (
        await session.execute(
            select(column, func.count())
            .where(
                column.is_not(None),
                ParkingSession.created_at >= from_,
                ParkingSession.created_at <= to,
                ParkingSession.sim.is_(False),
            )
            .group_by(column)
            .order_by(func.count().desc())
        )
    ).all()

    items = []
    for key, count in rows:
        key = str(key)
        items.append(
            DistributionItem(
                key=key,
                label=key.replace("_", " ").title(),
                count=count,
                # Drawing the colour bars in their own colour is a small touch
                # that makes the chart read instantly (doc 06 section 7.7).
                hex=COLOR_SWATCH.get(key) if dim == "color" else None,
            )
        )
    return items


@router.get("/heatmap", response_model=list[HeatmapCell])
async def heatmap(
    session: DbSession,
    user: CurrentUser,
    from_: datetime | None = Query(default=None, alias="from"),
    to: datetime | None = None,
    zone: int | None = None,
) -> list[HeatmapCell]:
    """Peak-hour heatmap: day-of-week by hour-of-day, cell = mean occupancy.

    Bucketed in Asia/Ho_Chi_Minh, not UTC - a heatmap of local driving habits
    read in UTC is shifted by seven hours and says nothing true.
    """
    from_, to = _range(from_, to, default_hours=24 * 30)
    series = await _occupancy_series(session, from_, to, "1h", zone, None)

    local = LOT_TZ
    grid: dict[tuple[int, int], list[float]] = {}
    for point in series:
        stamp = point.bucket.astimezone(local)
        grid.setdefault((stamp.weekday(), stamp.hour), []).append(point.occupancy_pct)

    return [
        HeatmapCell(
            dow=dow,
            hour=hour,
            occupancy_pct=round(sum(values) / len(values), 2),
            samples=len(values),
        )
        for (dow, hour), values in sorted(grid.items())
    ]


@router.get("/turnover", response_model=list[SlotTurnover])
async def turnover(
    session: DbSession,
    user: CurrentUser,
    from_: datetime | None = Query(default=None, alias="from"),
    to: datetime | None = None,
) -> list[SlotTurnover]:
    """Which slots actually get used. Counts FREE -> OCCUPIED transitions and
    sums the time spent occupied, both from the slot's primary source."""
    from_, to = _range(from_, to, default_hours=24 * 30)
    sql = text(
        """
        WITH ordered AS (
            SELECT e.slot_id, e.ts, e.state,
                   LAG(e.state) OVER (PARTITION BY e.slot_id ORDER BY e.ts) AS prev_state,
                   LEAD(e.ts) OVER (PARTITION BY e.slot_id ORDER BY e.ts) AS next_ts
            FROM slot_events e
            JOIN slots s ON s.id = e.slot_id
            WHERE e.ts >= :from_ts AND e.ts < :to_ts
              AND e.sim = FALSE
              AND e.source = s.primary_source::text
        )
        SELECT o.slot_id,
               s.code,
               COUNT(*) FILTER (
                   WHERE o.state = 'occupied' AND o.prev_state IS DISTINCT FROM 'occupied'
               ) AS occupations,
               COALESCE(SUM(
                   CASE WHEN o.state = 'occupied'
                        THEN EXTRACT(EPOCH FROM (LEAST(COALESCE(o.next_ts, :to_ts), :to_ts) - o.ts))
                        ELSE 0 END
               ), 0)::bigint AS occupied_s
        FROM ordered o
        JOIN slots s ON s.id = o.slot_id
        GROUP BY o.slot_id, s.code
        ORDER BY occupations DESC, s.code
        """
    )
    rows = (await session.execute(sql, {"from_ts": from_, "to_ts": to})).all()
    return [
        SlotTurnover(slot_id=sid, code=code, occupations=n, total_occupied_s=int(secs))
        for sid, code, n, secs in rows
    ]


def local_day_start(now: datetime) -> datetime:
    """Midnight at the start of the lot's current day, as a UTC instant. UTC
    midnight is 07:00 in Ho Chi Minh City, so a UTC day would count half the
    morning into yesterday."""
    local = now.astimezone(LOT_TZ)
    return local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(UTC)


def revenue_by_class(rows) -> RevenueToday:
    """(vehicle_class, fee total) rows to the KPI's per-class totals. A session
    with no class counts in neither."""
    totals = {
        vehicle_class.value: int(total or 0)
        for vehicle_class, total in rows
        if vehicle_class is not None
    }
    return RevenueToday(motorbike=totals.get("motorbike", 0), car=totals.get("car", 0))


@router.get("/summary", response_model=StatsSummary)
async def summary(session: DbSession, user: CurrentUser) -> StatsSummary:
    """The KPI row's session numbers: vehicles inside right now (FR-8.1),
    sessions that still need a human, and today's entries and revenue. "Today"
    is the lot's local day, and simulated sessions count, as they always have
    here (spec 2026-09-17 section 4.6)."""
    inside = (
        await session.execute(
            select(func.count()).select_from(ParkingSession).where(
                ParkingSession.status == SessionStatus.OPEN
            )
        )
    ).scalar_one()
    review = (
        await session.execute(
            select(func.count()).select_from(ParkingSession).where(
                # The review queue's condition: a held session always has needs_review.
                ParkingSession.needs_review.is_(True)
                | ParkingSession.mismatch_flag.is_(True)
                | duplicate_plates.blocked_clause()
            )
        )
    ).scalar_one()
    day_start = local_day_start(datetime.now(UTC))
    day_end = day_start + timedelta(days=1)
    entries_today = (
        await session.execute(
            select(func.count()).select_from(ParkingSession).where(
                ParkingSession.entry_ts >= day_start, ParkingSession.entry_ts < day_end
            )
        )
    ).scalar_one()
    revenue_rows = (
        await session.execute(
            select(ParkingSession.vehicle_class, func.sum(ParkingSession.fee))
            .where(
                ParkingSession.status.in_([SessionStatus.CLOSED, SessionStatus.FORCE_CLOSED]),
                ParkingSession.fee.is_not(None),
                ParkingSession.exit_ts >= day_start,
                ParkingSession.exit_ts < day_end,
            )
            .group_by(ParkingSession.vehicle_class)
        )
    ).all()
    return StatsSummary(
        vehicles_inside=inside,
        needs_review=review,
        entries_today=entries_today,
        revenue_today=revenue_by_class(revenue_rows),
    )
