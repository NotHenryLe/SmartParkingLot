"""Seed 30 days of plausible data - doc 06 rule 10.

    docker compose exec backend python -m scripts.seed [--days 30] [--reset]

Produces a lot that looks like a real one: bimodal weekday arrivals, lighter
weekends, log-normal dwell times, the Vietnamese vehicle-type and colour mix from
doc 02 section 4, and both sensing sources writing to slot_events independently -
including deliberate disagreements, because a comparison study seeded with two
sources that always agree teaches nothing.

Two honest simplifications, so nobody mistakes seeded data for measurements:

  * Keep-alives are emitted every 5 minutes rather than the 60 s a real node
    uses, purely to keep the seed fast. Transitions are exact.
  * Every seeded row has sim = FALSE, because the dashboard and the evaluation
    endpoints filter simulated rows out and a seed that filtered itself away
    would leave the pages empty.
"""

import argparse
import math
import random
import sys
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine, delete, insert, select, text
from sqlalchemy.orm import Session

from app.config import settings
from app.core.security import hash_password
from app.models import (
    Card,
    Detection,
    Node,
    NodeHealthRow,
    ParkingSession,
    SensorReadingRow,
    Slot,
    SlotEvent,
    SlotStateRow,
    User,
    Vehicle,
    Zone,
)
from sp_schemas.ids import uuid7
from sp_schemas.plate import format_plate

rng = random.Random(20260907)

KEEPALIVE_S = 300
GROUND_TRUTH_PER_DAY = 60
#: Probability that the ultrasonic node disagrees with the camera on a given
#: keep-alive. Doc 01 section 7 names the real cause: a non-vehicle obstacle
#: reflects an echo but produces no vehicle mask.
DISAGREE_P = 0.03

VEHICLE_TYPES = [
    ("sedan", 0.40), ("suv_crossover", 0.25), ("hatchback", 0.13),
    ("van_minibus", 0.08), ("pickup", 0.06), ("truck", 0.04), ("other", 0.04),
]
COLORS = [
    ("white", "#F2F4F7", 0.30), ("silver", "#B7BCC0", 0.18), ("black", "#15181D", 0.17),
    ("grey", "#6B7280", 0.10), ("blue", "#2563EB", 0.08), ("red", "#DC2626", 0.07),
    ("brown_beige", "#A47551", 0.04), ("green", "#16A34A", 0.03),
    ("yellow", "#FACC15", 0.02), ("orange", "#F97316", 0.005), ("other", "#94A3B8", 0.005),
]
PROVINCES = ["51", "50", "59", "29", "30", "43", "60", "61", "72", "77", "92"]
SERIES = list("ABCDEFGHKLMNPSTVXZ")

SLOTS = [("A", 5), ("B", 5)]


def weighted(options):
    total = sum(weight for *_rest, weight in options)
    pick = rng.random() * total
    for option in options:
        pick -= option[-1]
        if pick <= 0:
            return option
    return options[-1]


def random_plate() -> str:
    return f"{rng.choice(PROVINCES)}{rng.choice(SERIES)}{rng.randint(10000, 99999)}"


def arrival_hour() -> float:
    """Bimodal: a morning peak around 08:00 and an evening one around 17:30."""
    if rng.random() < 0.55:
        hour = rng.gauss(8.0, 1.2)
    else:
        hour = rng.gauss(17.5, 1.5)
    return min(23.9, max(5.5, hour))


def dwell_seconds() -> int:
    """Log-normal, median about 100 minutes, with a long tail of all-day parkers."""
    return int(min(13 * 3600, max(240, math.exp(rng.gauss(math.log(6000), 0.75)))))


def polygon_for(row: int, index: int) -> list[list[float]]:
    """A plausible 2 x 5 layout in normalised image coordinates."""
    width, gap = 0.16, 0.02
    x0 = 0.06 + index * (width + gap)
    y0 = 0.30 + row * 0.30
    return [
        [round(x0, 4), round(y0, 4)],
        [round(x0 + width, 4), round(y0, 4)],
        [round(x0 + width, 4), round(y0 + 0.22, 4)],
        [round(x0, 4), round(y0 + 0.22, 4)],
    ]


def reset(session: Session) -> None:
    for table in (
        "slot_events", "sensor_readings", "detections", "node_health",
    ):
        session.execute(text(f"TRUNCATE TABLE {table}"))
    session.execute(delete(ParkingSession))
    session.execute(delete(SlotStateRow))
    session.execute(delete(Slot))
    session.execute(delete(Zone))
    session.execute(delete(Vehicle))
    session.execute(delete(Card))
    session.execute(delete(Node))
    session.commit()
    print("existing data cleared")


def ensure_topology(session: Session) -> list[Slot]:
    """Nodes, zones, slots and cards. Idempotent."""
    nodes = [
        ("gate-in-01", "gate", "Entry gate"),
        ("gate-out-01", "gate", "Exit gate"),
        ("zone-a-node", "zone", "Zone camera node"),
        ("sonar-a", "sonar", "Ultrasonic node"),
        ("board-1", "board", "Entrance board"),
    ]
    for node_id, kind, label in nodes:
        if session.get(Node, node_id) is None:
            session.add(
                Node(id=node_id, kind=kind, label=label, online=True,
                     fw_version="1.2.0", last_seen=datetime.now(timezone.utc))
            )

    slots: list[Slot] = []
    for row_index, (prefix, count) in enumerate(SLOTS):
        name = f"Khu {prefix}"
        zone = session.execute(select(Zone).where(Zone.name == name)).scalars().first()
        if zone is None:
            zone = Zone(name=name, node_id="zone-a-node", camera_url=None)
            session.add(zone)
            session.flush()
        for index in range(count):
            code = f"{prefix}{index + 1}"
            slot = session.execute(select(Slot).where(Slot.code == code)).scalars().first()
            if slot is None:
                slot = Slot(
                    zone_id=zone.id,
                    code=code,
                    polygon=polygon_for(row_index, index),
                    sonar_node_id="sonar-a",
                    sonar_index=row_index * count + index,
                    primary_source="camera",
                )
                session.add(slot)
                session.flush()
                session.add(SlotStateRow(slot_id=slot.id, state="free"))
            slots.append(slot)

    for i in range(1, 21):
        uid = f"04{i:02d}B7C1"
        if session.get(Card, uid) is None:
            session.add(Card(uid=uid, label=f"Card {i:02d}", status="available"))

    if session.execute(select(User).where(User.username == "viewer")).scalars().first() is None:
        # A viewer account so the FR-8.10 check ("a viewer cannot open a
        # barrier") can be run without creating one by hand first.
        session.add(
            User(username="viewer", password_hash=hash_password("viewer-demo-2026"),
                 role="viewer", is_active=True)
        )

    session.commit()
    print(f"topology ready: {len(slots)} slots")
    return slots


def generate(session: Session, slots: list[Slot], days: int) -> None:
    now = datetime.now(timezone.utc)
    start = (now - timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)

    vehicles: dict[str, int] = {}
    for vehicle in session.execute(select(Vehicle)).scalars().all():
        vehicles[vehicle.plate_norm] = vehicle.id

    # A pool of regulars, so the vehicle registry has repeat visitors to show.
    regulars = [random_plate() for _ in range(40)]

    session_rows: list[dict] = []
    detection_rows: list[dict] = []
    vehicle_rows: dict[str, dict] = {}
    #: slot code -> list of (occupied_from, occupied_to, session index)
    occupancy: dict[str, list[tuple[datetime, datetime, int]]] = {s.code: [] for s in slots}

    cards = [f"04{i:02d}B7C1" for i in range(1, 21)]

    for day in range(days):
        day_start = start + timedelta(days=day)
        weekend = day_start.weekday() >= 5
        count = rng.randint(18, 32) if weekend else rng.randint(38, 66)

        for _ in range(count):
            entry = day_start + timedelta(hours=arrival_hour())
            if entry > now:
                continue
            duration = dwell_seconds()
            exit_ts = entry + timedelta(seconds=duration)

            plate = rng.choice(regulars) if rng.random() < 0.45 else random_plate()
            vtype = weighted(VEHICLE_TYPES)[0]
            color_name, color_hex, _ = weighted(COLORS)

            # A slot that is free for the whole stay, if there is one.
            free = [
                s.code for s in slots
                if all(not (entry < end and start_ < exit_ts) for start_, end, _ in occupancy[s.code])
            ]
            slot_code = rng.choice(free) if free else None

            index = len(session_rows)
            still_inside = exit_ts > now
            # ~4 % of reads fail badly enough to need a human (FR-1.5, FR-3.9).
            failed_ocr = rng.random() < 0.04
            plate_conf = round(rng.uniform(0.55, 0.79), 3) if failed_ocr else round(
                rng.uniform(0.84, 0.995), 3
            )
            # A rare genuine exit mismatch, which is the case FR-4.5 exists for.
            mismatch = (not still_inside) and rng.random() < 0.015

            session_rows.append(
                {
                    "card_uid": rng.choice(cards),
                    "plate_in": None if failed_ocr else plate,
                    "plate_in_conf": plate_conf,
                    "plate_in_original": None if failed_ocr else plate,
                    "plate_out": None if still_inside else (random_plate() if mismatch else plate),
                    "plate_out_conf": None if still_inside else round(rng.uniform(0.8, 0.99), 3),
                    "vehicle_type": vtype,
                    "color_name": color_name,
                    "color_hex": color_hex,
                    "entry_gate": "gate-in-01",
                    "exit_gate": None if still_inside else "gate-out-01",
                    "entry_ts": entry,
                    "exit_ts": None if still_inside else exit_ts,
                    "duration_s": None if still_inside else duration,
                    "fee": None if still_inside else fee_for(duration),
                    "status": "open" if still_inside else "closed",
                    "needs_review": failed_ocr or mismatch,
                    "mismatch_flag": mismatch,
                    "sim": False,
                    "created_at": entry - timedelta(seconds=rng.randint(4, 20)),
                    "link_confidence": "high" if slot_code else None,
                    "_slot_code": slot_code,
                }
            )
            if slot_code:
                occupancy[slot_code].append((entry, min(exit_ts, now), index))

            if not failed_ocr:
                vehicle_rows.setdefault(
                    plate,
                    {
                        "plate_norm": plate,
                        "plate_text": format_plate(plate),
                        "vehicle_type": vtype,
                        "color_name": color_name,
                        "color_hex": color_hex,
                        "first_seen": entry,
                        "last_seen": entry,
                        "visit_count": 0,
                        "inconsistent": False,
                    },
                )
                record = vehicle_rows[plate]
                record["visit_count"] += 1
                record["first_seen"] = min(record["first_seen"], entry)
                record["last_seen"] = max(record["last_seen"], entry)

            detection_rows.append(
                {
                    "ts": entry, "event_id": uuid7(), "gate_id": "gate-in-01",
                    "direction": "entry",
                    "plate_text": None if failed_ocr else format_plate(plate),
                    "plate_norm": None if failed_ocr else plate,
                    "plate_conf": plate_conf, "vehicle_type": vtype, "type_conf":
                    round(rng.uniform(0.7, 0.99), 3), "color_name": color_name,
                    "color_hex": color_hex, "image_ref": None, "sim": False,
                }
            )

    # --- persist sessions, then use their ids for the slot links -----------
    if vehicle_rows:
        session.execute(insert(Vehicle.__table__), list(vehicle_rows.values()))
        session.commit()
        for vehicle in session.execute(select(Vehicle)).scalars().all():
            vehicles[vehicle.plate_norm] = vehicle.id

    slot_ids = {s.code: s.id for s in slots}
    payload = []
    for row in session_rows:
        record = {k: v for k, v in row.items() if not k.startswith("_")}
        record["slot_id"] = slot_ids.get(row["_slot_code"])
        record["vehicle_id"] = vehicles.get(row["plate_in"]) if row["plate_in"] else None
        payload.append(record)

    if payload:
        session.execute(insert(ParkingSession.__table__), payload)
    if detection_rows:
        session.execute(insert(Detection.__table__), detection_rows)
    session.commit()
    print(f"sessions: {len(payload)}, detections: {len(detection_rows)}")

    _generate_slot_events(session, slots, occupancy, start, now)
    _generate_node_health(session, start, now)


def fee_for(duration_s: int) -> int:
    """Mirrors the default policy created in migration 0001."""
    minutes = math.ceil(duration_s / 60)
    if minutes <= 15:
        return 0
    chargeable = minutes - 15
    fee = 10000
    remaining = chargeable - 60
    if remaining > 0:
        fee += math.ceil(remaining / 60) * 10000
    return min(fee, 100000 * math.ceil(duration_s / 86400))


def _truth_at(intervals: list[tuple[datetime, datetime, int]], at: datetime) -> str:
    return "occupied" if any(a <= at < b for a, b, _ in intervals) else "free"


def _generate_slot_events(session, slots, occupancy, start, now) -> None:
    """Both sources, independently, into one table.

    The camera's fill_ratio is sampled around the thresholds of FR-5.4 so the
    threshold sweep in the comparison page has a real curve to plot, rather than
    two clusters at 0 and 1.
    """
    events: list[dict] = []
    readings: list[dict] = []
    truths: list[dict] = []

    for slot in slots:
        intervals = occupancy[slot.code]
        cursor = start
        while cursor < now:
            truth = _truth_at(intervals, cursor)

            # --- camera ---------------------------------------------------
            if truth == "occupied":
                fill = round(min(0.98, max(0.46, rng.gauss(0.74, 0.10))), 3)
            else:
                fill = round(min(0.24, max(0.0, rng.gauss(0.06, 0.05))), 3)
            camera_state = "occupied" if fill >= 0.45 else "free"
            events.append(
                {
                    "ts": cursor, "slot_id": slot.id, "source": "camera",
                    "event_id": uuid7(), "state": camera_state, "fill_ratio": fill,
                    "distance_mm": None, "confidence": round(rng.uniform(0.82, 0.99), 3),
                    "node_id": "zone-a-node", "sim": False, "note": None,
                }
            )

            # --- ultrasonic ------------------------------------------------
            disagrees = rng.random() < DISAGREE_P
            sonar_state = ("occupied" if truth == "free" else "free") if disagrees else truth
            distance = (
                rng.randint(700, 1400) if sonar_state == "occupied" else rng.randint(2100, 2600)
            )
            events.append(
                {
                    "ts": cursor, "slot_id": slot.id, "source": "ultrasonic",
                    "event_id": uuid7(), "state": sonar_state, "fill_ratio": None,
                    "distance_mm": distance, "confidence": None,
                    "node_id": "sonar-a", "sim": False, "note": None,
                }
            )
            readings.append(
                {
                    "ts": cursor, "node_id": "sonar-a", "sensor_index": slot.sonar_index,
                    "slot_id": slot.id, "distance_mm": distance,
                    "raw_state": sonar_state, "sim": False,
                }
            )
            cursor += timedelta(seconds=KEEPALIVE_S)

    # --- ground truth: an operator sampling slots through the period -------
    days = max(1, int((now - start).total_seconds() // 86400))
    for _ in range(GROUND_TRUTH_PER_DAY * days):
        slot = rng.choice(slots)
        at = start + timedelta(seconds=rng.random() * (now - start).total_seconds())
        truths.append(
            {
                "ts": at, "slot_id": slot.id, "source": "ground_truth",
                "event_id": uuid7(), "state": _truth_at(occupancy[slot.code], at),
                "fill_ratio": None, "distance_mm": None, "confidence": None,
                "node_id": "user:seed", "sim": False, "note": "seeded observation",
            }
        )

    for chunk in _chunks(events + truths, 5000):
        session.execute(insert(SlotEvent.__table__), chunk)
    for chunk in _chunks(readings, 5000):
        session.execute(insert(SensorReadingRow.__table__), chunk)
    session.commit()
    print(f"slot_events: {len(events) + len(truths)} (ground truth: {len(truths)})")
    print(f"sensor_readings: {len(readings)}")

    # Current state, so the dashboard is populated the moment it loads.
    for slot in slots:
        row = session.get(SlotStateRow, slot.id)
        state = _truth_at(occupancy[slot.code], now - timedelta(seconds=1))
        if row is None:
            row = SlotStateRow(slot_id=slot.id)
            session.add(row)
        row.state = state
        row.source = "camera"
        row.camera_state = state
        row.camera_updated_at = now
        row.camera_fill_ratio = 0.72 if state == "occupied" else 0.05
        row.ultrasonic_state = state
        row.ultrasonic_updated_at = now
        row.ultrasonic_distance_mm = 950 if state == "occupied" else 2400
        row.fill_ratio = row.camera_fill_ratio
        row.updated_at = now
    session.commit()


def _generate_node_health(session, start, now) -> None:
    rows = []
    for node_id in ("zone-a-node", "sonar-a", "gate-in-01", "gate-out-01"):
        cursor = now - timedelta(days=2)
        while cursor < now:
            rows.append(
                {
                    "ts": cursor, "node_id": node_id, "online": True,
                    "cpu_pct": round(rng.uniform(18, 62), 1),
                    "mem_pct": round(rng.uniform(35, 71), 1),
                    "temp_c": round(rng.uniform(42, 63), 1),
                    "rssi": rng.randint(-72, -44), "fw_version": "1.2.0",
                }
            )
            cursor += timedelta(minutes=5)
    for chunk in _chunks(rows, 5000):
        session.execute(insert(NodeHealthRow.__table__), chunk)
    session.commit()
    print(f"node_health: {len(rows)}")


def _chunks(items, size):
    for i in range(0, len(items), size):
        yield items[i : i + size]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--reset", action="store_true", help="Delete existing data first")
    args = parser.parse_args()

    engine = create_engine(settings.sync_database_url)
    with Session(engine) as session:
        if args.reset:
            reset(session)
        slots = ensure_topology(session)
        generate(session, slots, args.days)
    print("seed complete")
    return 0


if __name__ == "__main__":
    sys.exit(main())
