"""Comparison of the two sensing solutions - FR-10.

This is lecturer requirement #5, and it is a set of SQL queries rather than a
separate experiment because of AD-3: both sources write to slot_events and
neither overwrites the other, so "what did the camera say when the operator saw
an empty slot" is answerable from data that was already being collected.

Ground truth is stored in the same table with source='ground_truth'. Comparing a
source against truth is therefore a self-join on one table.

Three definitions worth stating plainly in the report, because all are choices:

  * A source's state "at" a ground-truth observation is its most recent event at
    or before that instant plus settle_s, within MATCH_WINDOW. Older than that
    and the source is treated as having no opinion rather than being scored on
    a stale one.
  * settle_s defaults to 0: the observation is taken to have been recorded once
    the change had settled, as an operator records what they see in a bay. Truth
    stamped at the instant a bay changes - the Unity simulation's (doc 05
    section 4), or a tap as a car parks - needs settle_s longer than both
    sensors' confirmation lag, or each sensor is scored on what it said before
    the change reached it. Scored at their own instant, the 2026-12-20
    acceptance run's 267 rows gave camera 22.5 % and ultrasonic 22.1 %; 10 s
    later, 97.8 % and 99.6 %. The delay is a query parameter rather than a
    property of the stored row so that one row serves both this and the latency
    below, which needs the instant.
  * Latency is measured from the ground-truth row's own time to the source's
    first event carrying the asserted state; settle_s does not move it. For truth
    stamped at the change it is the sensor's lag. For an operator's, it includes
    their reaction time and is an upper bound, not a sensor figure.
"""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException, Query, Request, status
from sp_schemas.api import (
    ConfusionMatrix,
    Disagreement,
    EvaluationMetrics,
    GroundTruthIn,
    LatencyStats,
    Message,
    SourceMetrics,
    ThresholdSweepPoint,
)
from sp_schemas.enums import SlotState, Source
from sp_schemas.ids import uuid7
from sqlalchemy import select, text

from ...models import Slot
from ...services.slot_state import record_event
from ..deps import CurrentUser, DbSession, RequireOperator, audit

router = APIRouter(prefix="/api/v1/evaluation", tags=["evaluation"])

#: How far back a source's last event may be and still count as its opinion.
MATCH_WINDOW = "10 minutes"
#: The longest settle_s accepted: far past either sensor's lag, and short of a dwell.
MAX_SETTLE_S = 300
SETTLE_DESCRIPTION = (
    "Score each source as it stood this many seconds after each ground-truth "
    "row instead of at the row's own time. 0, the default, is for truth recorded "
    "once a change had settled, as an operator records it. Truth stamped at the "
    "instant a bay changed - the Unity simulation's, or a tap as a car parks - "
    "needs about 10 s, longer than either sensor's confirmation lag. Latency is "
    "still measured from the row's own time."
)
#: Local hours counted as daytime for the day/night split (FR-3.10, FR-5.9).
DAY_START, DAY_END = 6, 18
COMPARED_SOURCES = ("camera", "ultrasonic")


def _range(from_: datetime | None, to: datetime | None, default_days: int = 30):
    to = to or datetime.now(UTC)
    from_ = from_ or (to - timedelta(days=default_days))
    if from_ >= to:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "'from' must be before 'to'")
    return from_, to


PAIRED_SQL = text(
    f"""
    WITH gt AS (
        SELECT ts, slot_id, state
        FROM slot_events
        WHERE source = 'ground_truth' AND ts >= :from_ts AND ts <= :to_ts
          AND (CAST(:include_sim AS boolean) OR sim = FALSE)
    )
    SELECT gt.slot_id,
           gt.ts AS gt_ts,
           gt.state AS truth,
           s.source,
           s.state AS predicted,
           s.fill_ratio,
           s.distance_mm,
           EXTRACT(HOUR FROM gt.ts AT TIME ZONE 'Asia/Ho_Chi_Minh')::int AS local_hour
    FROM gt
    JOIN LATERAL (
        SELECT DISTINCT ON (e.source)
               e.source, e.state, e.fill_ratio, e.distance_mm, e.ts
        FROM slot_events e
        WHERE e.slot_id = gt.slot_id
          AND e.source IN ('camera', 'ultrasonic')
          AND (CAST(:include_sim AS boolean) OR e.sim = FALSE)
          AND e.ts <= gt.ts + make_interval(secs => CAST(:settle_s AS double precision))
          AND e.ts >= gt.ts + make_interval(secs => CAST(:settle_s AS double precision))
                    - INTERVAL '{MATCH_WINDOW}'
        ORDER BY e.source, e.ts DESC
    ) s ON TRUE
    """
)


def _metrics_from_counts(source: Source, tp: int, fp: int, tn: int, fn: int, period: str):
    n = tp + fp + tn + fn
    accuracy = (tp + tn) / n if n else None
    precision = tp / (tp + fp) if (tp + fp) else None
    recall = tp / (tp + fn) if (tp + fn) else None
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision is not None and recall is not None and (precision + recall) > 0
        else None
    )
    return SourceMetrics(
        source=source,
        n=n,
        accuracy=round(accuracy, 4) if accuracy is not None else None,
        precision=round(precision, 4) if precision is not None else None,
        recall=round(recall, 4) if recall is not None else None,
        f1=round(f1, 4) if f1 is not None else None,
        confusion=ConfusionMatrix(
            source=source, true_positive=tp, false_positive=fp,
            true_negative=tn, false_negative=fn,
        ),
        period=period,
    )


@router.get("/metrics", response_model=EvaluationMetrics)
async def metrics(
    session: DbSession,
    user: CurrentUser,
    from_: datetime | None = Query(default=None, alias="from"),
    to: datetime | None = None,
    include_sim: bool = Query(
        default=False,
        description=(
            "Include simulated rows. Doc 05 section 4 is explicit that simulated "
            "events must stay out of the comparison study, so the default is off "
            "and the report's headline numbers are unaffected. Turn it on to "
            "validate the whole FR-10 pipeline against the Unity simulation "
            "before any hardware exists."
        ),
    ),
    settle_s: float = Query(default=0, ge=0, le=MAX_SETTLE_S, description=SETTLE_DESCRIPTION),
) -> EvaluationMetrics:
    """Accuracy, precision, recall, F1 and the confusion matrix per source
    (FR-10.2), overall and split day/night, plus latency (FR-10.3).

    Simulated rows are excluded by default, which is what makes the Phase 6 DoD
    hold: this endpoint returns the same numbers whether or not the simulator is
    running. include_sim=true opts in deliberately, and applies to the ground
    truth as well as to the sensors - scoring real hardware against a
    simulation's assertions would be worse than either alone. The simulation's
    ground truth marks the instant a bay changed, so it is scored with
    settle_s=10 (the module docstring says why).
    """
    from_, to = _range(from_, to)
    params = {
        "from_ts": from_, "to_ts": to, "include_sim": include_sim, "settle_s": float(settle_s),
    }
    rows = (await session.execute(PAIRED_SQL, params)).all()

    # counts[source][period] = [tp, fp, tn, fn]; occupied is the positive class.
    counts: dict[str, dict[str, list[int]]] = {
        src: {"all": [0, 0, 0, 0], "day": [0, 0, 0, 0], "night": [0, 0, 0, 0]}
        for src in COMPARED_SOURCES
    }

    for _slot_id, _gt_ts, truth, source, predicted, _fill, _dist, local_hour in rows:
        if source not in counts:
            continue
        # An UNKNOWN prediction is not a wrong answer, it is an absent one, and
        # scoring it as a miss would punish the design decision that makes the
        # system honest. Availability is reported separately (FR-10.6).
        if predicted == SlotState.UNKNOWN.value or truth == SlotState.UNKNOWN.value:
            continue
        truth_occupied = truth == SlotState.OCCUPIED.value
        pred_occupied = predicted == SlotState.OCCUPIED.value
        index = 0 if (truth_occupied and pred_occupied) else (
            1 if (not truth_occupied and pred_occupied) else (
                2 if (not truth_occupied and not pred_occupied) else 3
            )
        )
        period = "day" if DAY_START <= local_hour < DAY_END else "night"
        counts[source]["all"][index] += 1
        counts[source][period][index] += 1

    results = [
        _metrics_from_counts(Source(src), *counts[src][period], period)
        for src in COMPARED_SOURCES
        for period in ("all", "day", "night")
        if sum(counts[src][period]) > 0
    ]
    return EvaluationMetrics(
        from_ts=from_, to_ts=to, metrics=results,
        latency=await _latency(session, from_, to, include_sim),
    )


LATENCY_SQL = text(
    """
    WITH gt AS (
        SELECT ts, slot_id, state
        FROM slot_events
        WHERE source = 'ground_truth' AND ts >= :from_ts AND ts <= :to_ts
          AND (CAST(:include_sim AS boolean) OR sim = FALSE)
    )
    SELECT s.source,
           EXTRACT(EPOCH FROM (s.ts - gt.ts)) * 1000 AS latency_ms
    FROM gt
    JOIN LATERAL (
        SELECT DISTINCT ON (e.source) e.source, e.ts
        FROM slot_events e
        WHERE e.slot_id = gt.slot_id
          AND e.source IN ('camera', 'ultrasonic')
          AND (CAST(:include_sim AS boolean) OR e.sim = FALSE)
          AND e.state = gt.state
          AND e.ts >= gt.ts
          AND e.ts <= gt.ts + INTERVAL '10 minutes'
        ORDER BY e.source, e.ts ASC
    ) s ON TRUE
    """
)


async def _latency(
    session, from_: datetime, to: datetime, include_sim: bool = False
) -> list[LatencyStats]:
    rows = (
        await session.execute(
            LATENCY_SQL, {"from_ts": from_, "to_ts": to, "include_sim": include_sim}
        )
    ).all()
    by_source: dict[str, list[float]] = {}
    for source, latency_ms in rows:
        if latency_ms is None or latency_ms < 0:
            continue
        by_source.setdefault(source, []).append(float(latency_ms))

    stats = []
    for source in COMPARED_SOURCES:
        values = sorted(by_source.get(source, []))
        if not values:
            stats.append(
                LatencyStats(source=Source(source), n=0, median_ms=None,
                             p95_ms=None, min_ms=None, max_ms=None)
            )
            continue
        stats.append(
            LatencyStats(
                source=Source(source),
                n=len(values),
                median_ms=round(values[len(values) // 2], 1),
                p95_ms=round(values[min(len(values) - 1, int(0.95 * (len(values) - 1)))], 1),
                min_ms=round(values[0], 1),
                max_ms=round(values[-1], 1),
            )
        )
    return stats


@router.get("/disagreements", response_model=list[Disagreement])
async def disagreements(
    session: DbSession,
    user: CurrentUser,
    from_: datetime | None = Query(default=None, alias="from"),
    to: datetime | None = None,
    limit: int = Query(default=500, ge=1, le=5000),
    include_sim: bool = Query(
        default=False,
        description=(
            "Include simulated rows. Doc 05 section 4 is explicit that simulated "
            "events must stay out of the comparison study, so the default is off "
            "and the report's headline numbers are unaffected. Turn it on to "
            "validate the whole FR-10 pipeline against the Unity simulation "
            "before any hardware exists."
        ),
    ),
) -> list[Disagreement]:
    """Every window where the two sources contradicted each other (FR-10.7).

    Includes the ground truth at that moment when one exists, which is what turns
    a disagreement from a curiosity into a categorised failure mode - the rubbish
    bin in an empty slot that the camera calls free and the sonar calls occupied
    (doc 01 section 7) is exactly what shows up here.
    """
    from_, to = _range(from_, to, default_days=7)
    sql = text(
        f"""
        WITH cam AS (
            SELECT ts, slot_id, state, fill_ratio
            FROM slot_events
            WHERE source = 'camera' AND (CAST(:include_sim AS boolean) OR sim = FALSE)
              AND ts >= :from_ts AND ts <= :to_ts
        )
        SELECT cam.ts, cam.slot_id, s.code, cam.state, u.state,
               cam.fill_ratio, u.distance_mm, g.state
        FROM cam
        JOIN slots s ON s.id = cam.slot_id
        JOIN LATERAL (
            SELECT e.state, e.distance_mm FROM slot_events e
            WHERE e.slot_id = cam.slot_id AND e.source = 'ultrasonic'
              AND (CAST(:include_sim AS boolean) OR e.sim = FALSE)
              AND e.ts <= cam.ts AND e.ts >= cam.ts - INTERVAL '{MATCH_WINDOW}'
            ORDER BY e.ts DESC LIMIT 1
        ) u ON TRUE
        LEFT JOIN LATERAL (
            SELECT e.state FROM slot_events e
            WHERE e.slot_id = cam.slot_id AND e.source = 'ground_truth'
              AND (CAST(:include_sim AS boolean) OR e.sim = FALSE)
              AND e.ts <= cam.ts + INTERVAL '{MATCH_WINDOW}'
              AND e.ts >= cam.ts - INTERVAL '{MATCH_WINDOW}'
            ORDER BY ABS(EXTRACT(EPOCH FROM (e.ts - cam.ts))) ASC LIMIT 1
        ) g ON TRUE
        WHERE cam.state <> u.state
          AND cam.state <> 'unknown' AND u.state <> 'unknown'
        ORDER BY cam.ts DESC
        LIMIT :lim
        """
    )
    rows = (
        await session.execute(
            sql,
            {"from_ts": from_, "to_ts": to, "lim": limit, "include_sim": include_sim},
        )
    ).all()
    return [
        Disagreement(
            ts=ts,
            slot_id=slot_id,
            slot_code=code,
            camera_state=SlotState(cam_state),
            ultrasonic_state=SlotState(us_state),
            camera_fill_ratio=fill,
            ultrasonic_distance_mm=dist,
            ground_truth=SlotState(truth) if truth else None,
        )
        for ts, slot_id, code, cam_state, us_state, fill, dist, truth in rows
    ]


@router.get("/threshold_sweep", response_model=list[ThresholdSweepPoint])
async def threshold_sweep(
    session: DbSession,
    user: CurrentUser,
    from_: datetime | None = Query(default=None, alias="from"),
    to: datetime | None = None,
    steps: int = Query(default=19, ge=3, le=99),
    include_sim: bool = Query(
        default=False,
        description=(
            "Include simulated rows. Doc 05 section 4 is explicit that simulated "
            "events must stay out of the comparison study, so the default is off "
            "and the report's headline numbers are unaffected. Turn it on to "
            "validate the whole FR-10 pipeline against the Unity simulation "
            "before any hardware exists."
        ),
    ),
    settle_s: float = Query(default=0, ge=0, le=MAX_SETTLE_S, description=SETTLE_DESCRIPTION),
) -> list[ThresholdSweepPoint]:
    """Accuracy of the camera solution as a function of T_occupied.

    Runs entirely on stored fill_ratio values - because the ratio was persisted
    on every event rather than only the thresholded verdict, the whole sweep
    needs no re-inference and no stored video (doc 06 section 7.8).
    """
    from_, to = _range(from_, to)
    rows = (
        await session.execute(
            PAIRED_SQL,
            {"from_ts": from_, "to_ts": to, "include_sim": include_sim,
             "settle_s": float(settle_s)},
        )
    ).all()

    samples = [
        (truth == SlotState.OCCUPIED.value, float(fill))
        for _sid, _ts, truth, source, _pred, fill, _dist, _hour in rows
        if source == "camera" and fill is not None and truth != SlotState.UNKNOWN.value
    ]
    if not samples:
        return []

    points = []
    for step in range(1, steps + 1):
        threshold = round(step / (steps + 1), 4)
        tp = fp = tn = fn = 0
        for truth_occupied, fill in samples:
            predicted = fill >= threshold
            if truth_occupied and predicted:
                tp += 1
            elif not truth_occupied and predicted:
                fp += 1
            elif not truth_occupied and not predicted:
                tn += 1
            else:
                fn += 1
        n = tp + fp + tn + fn
        precision = tp / (tp + fp) if (tp + fp) else None
        recall = tp / (tp + fn) if (tp + fn) else None
        f1 = (
            2 * precision * recall / (precision + recall)
            if precision and recall and (precision + recall) > 0
            else None
        )
        points.append(
            ThresholdSweepPoint(
                threshold=threshold,
                accuracy=round((tp + tn) / n, 4) if n else 0.0,
                precision=round(precision, 4) if precision is not None else None,
                recall=round(recall, 4) if recall is not None else None,
                f1=round(f1, 4) if f1 is not None else None,
                n=n,
            )
        )
    return points


async def record_ground_truth(
    session, body: GroundTruthIn, *, node_id: str, sim: bool
) -> tuple[Slot, datetime]:
    """Write one ground-truth row; the slot and the time it was stamped with.

    Written to slot_events with source='ground_truth', so it lands in the same
    table as the sensor opinions it will be compared against and never touches
    slot_state - an annotation is evidence about the sensors, not a substitute
    for them. sim comes from the route, never from the body: an operator's
    route always passes False, the simulator's (api/internal.py) always True.
    """
    slot = (
        await session.execute(select(Slot).where(Slot.code == body.slot_code))
    ).scalars().first()
    if slot is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No slot with code {body.slot_code}")

    ts = body.ts or datetime.now(UTC)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=UTC)

    await record_event(
        session,
        slot_id=slot.id,
        ts=ts,
        source=Source.GROUND_TRUTH,
        state=body.state,
        event_id=uuid7(),
        node_id=node_id,
        sim=sim,
        note=body.note,
    )
    return slot, ts


@router.post("/ground_truth", response_model=Message, status_code=status.HTTP_201_CREATED)
async def post_ground_truth(
    body: GroundTruthIn,
    session: DbSession,
    user: RequireOperator,
    request: Request,
) -> Message:
    """An operator asserting what is really in a slot (FR-10.1).

    Never simulated, whoever the operator is: GroundTruthIn has no sim field, so
    one sent in the body is dropped. A simulator posts its own ground truth to
    POST /api/internal/sim/ground_truth with its token, and that route marks it
    simulated (doc 05 section 4).
    """
    slot, ts = await record_ground_truth(
        session, body, node_id=f"user:{user.username}", sim=False
    )
    await audit(
        session, user, "evaluation.ground_truth", "slot", slot.id,
        {"state": body.state.value, "ts": ts.isoformat(), "note": body.note}, request,
    )
    await session.commit()
    return Message(detail=f"Ground truth recorded for {body.slot_code} at {ts.isoformat()}")


@router.get("/coverage", response_model=dict)
async def coverage(
    session: DbSession,
    user: CurrentUser,
    from_: datetime | None = Query(default=None, alias="from"),
    to: datetime | None = None,
    include_sim: bool = Query(
        default=False,
        description=(
            "Include simulated rows. Doc 05 section 4 is explicit that simulated "
            "events must stay out of the comparison study, so the default is off "
            "and the report's headline numbers are unaffected. Turn it on to "
            "validate the whole FR-10 pipeline against the Unity simulation "
            "before any hardware exists."
        ),
    ),
    settle_s: float = Query(default=0, ge=0, le=MAX_SETTLE_S, description=SETTLE_DESCRIPTION),
) -> dict:
    """How much evidence the study currently has.

    FR-10.2 asks for at least 1 000 observations per source; this endpoint is how
    the report author knows whether that bar has been cleared yet.
    """
    from_, to = _range(from_, to)
    rows = (
        await session.execute(
            text(
                """
                SELECT source, COUNT(*) FROM slot_events
                WHERE ts >= :from_ts AND ts <= :to_ts
                  AND (CAST(:include_sim AS boolean) OR sim = FALSE)
                GROUP BY source
                """
            ),
            {"from_ts": from_, "to_ts": to, "include_sim": include_sim},
        )
    ).all()
    paired = (
        await session.execute(
            PAIRED_SQL,
            {"from_ts": from_, "to_ts": to, "include_sim": include_sim,
             "settle_s": float(settle_s)},
        )
    ).all()
    matched: dict[str, int] = {}
    for _sid, _ts, _truth, source, _pred, _fill, _dist, _hour in paired:
        matched[source] = matched.get(source, 0) + 1
    return {
        "from": from_.isoformat(),
        "to": to.isoformat(),
        "events_by_source": {str(src): int(n) for src, n in rows},
        "paired_observations": matched,
        "target_per_source": 1000,
    }
