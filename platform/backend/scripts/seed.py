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
from collections.abc import Iterable
from datetime import datetime, time, timedelta, timezone

from sqlalchemy import create_engine, delete, insert, select, text
from sqlalchemy.orm import Session

from app.config import settings
from app.core.security import hash_password
from app.models import (
    Card,
    Detection,
    FeePolicy,
    LotFeature,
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
from app.services.fee import compute_fee
from scripts.gen_nodes import load_nodes
from scripts.lot_geometry import FEATURES, GATES, ZONES, slots_for
from sp_schemas import FeeMode, NightBasis, NodeKind, PrimarySource, VehicleClass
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

#: generate()'s vehicle-type mix below is car body types only (doc 02 section
#: 4), so the 30-day synthetic session generator only ever touches the ten
#: Row C1/C2 car slots. Both car zones share one camera node (nodes.yaml:
#: zone-c-1), so a single id - derived from lot_geometry.ZONES rather than
#: retyped - covers every synthetic camera event.
CAR_CAMERA_NODE_ID = next(z.node_id for z in ZONES if z.accepts is VehicleClass.CAR)
CAR_ENTRY_GATE = "gate-car-in"
CAR_EXIT_GATE = "gate-car-out"

#: The ten slots the pre-plan-1 seed created (two rows of five). A re-seed
#: retires these and nothing else: a slot an operator added in the dashboard
#: (NFR-10) is not the seed's to retire (follow-ups section 1).
RETIRED_SLOT_CODES = frozenset(f"{row}{n}" for row in "AB" for n in range(1, 6))


def slots_to_retire(existing_codes: Iterable[str], declared_codes: set[str]) -> set[str]:
    """The existing codes a re-seed deactivates: old-seed codes that
    lot_geometry does not (again) declare."""
    return {code for code in existing_codes if code in RETIRED_SLOT_CODES and code not in declared_codes}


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


def reset(session: Session) -> None:
    for table in (
        "slot_events", "sensor_readings", "detections", "node_health",
    ):
        session.execute(text(f"TRUNCATE TABLE {table}"))
    session.execute(delete(ParkingSession))
    session.execute(delete(SlotStateRow))
    session.execute(delete(Slot))
    session.execute(delete(Zone))
    # Cards first: deleting a vehicle nulls its tag's vehicle_id, which migration
    # 0004's CHECK refuses for a registered tag.
    session.execute(delete(Card))
    session.execute(delete(Vehicle))
    session.execute(delete(LotFeature))
    session.execute(delete(Node))
    session.commit()
    print("existing data cleared")


def seed_lot(session: Session) -> None:
    """Nodes, zones, slots and cards. Idempotent, and converges an
    OLD-seeded database - one populated before this branch's 7-zone/60-slot
    layout, e.g. the user's original dev database - onto the CURRENT
    lot_geometry, not only a fresh one:

      - Every zone field (name, node_id, accepts, map_label) is rewritten
        unconditionally, not only set when a zone row is first created. An
        old zone 1/2 ("Khu A"/"Khu B", node_id zone-a-node) is renamed and
        rewired to the current M1/M2 (zone-m-1) - otherwise the board keeps
        counting the old 70-slot topology, and health._slots_fed_by keeps
        watching the retired zone-a-node instead of zone-m-1/zone-m-2 for
        FR-5.7's offline sweep (review finding I5).
      - The slots the pre-plan-1 seed created (A1-A5, B1-B5, RETIRED_SLOT_CODES)
        are deactivated (`is_active = False`), never deleted: sessions and
        slot_events reference slots by id, and every consumer of slot state
        honours Slot.is_active. Any other slot lot_geometry does not declare -
        for example one an operator added in the dashboard (NFR-10) - is left
        alone.
      - Retired Node rows (e.g. zone-a-node itself) are left alone - Node has
        no is_active column, and adding one is out of scope here. Once the
        zone rewiring above runs, nothing in the current topology points at
        them any more.

    Run with `--reset` for a clean topology built from scratch, rather than
    an old one converged in place.
    """
    for spec in load_nodes():
        if session.get(Node, spec.id) is None:
            session.add(Node(id=spec.id, kind=NodeKind(spec.kind), label=spec.label))
    session.flush()

    expected_slot_codes: set[str] = set()

    for zone_spec in ZONES:
        zone = session.get(Zone, zone_spec.id)
        if zone is None:
            zone = Zone(id=zone_spec.id, name=zone_spec.name, node_id=zone_spec.node_id)
            session.add(zone)
        zone.name = zone_spec.name
        zone.node_id = zone_spec.node_id
        zone.accepts = zone_spec.accepts
        zone.map_label = zone_spec.map_label
        session.flush()

        for slot_spec in slots_for(zone_spec):
            expected_slot_codes.add(slot_spec.code)
            slot = session.execute(
                select(Slot).where(Slot.code == slot_spec.code)
            ).scalars().first()
            if slot is None:
                slot = Slot(zone_id=zone.id, code=slot_spec.code)
                session.add(slot)
            slot.accepts = zone_spec.accepts
            slot.map_polygon = slot_spec.map_polygon
            slot.sonar_node_id = slot_spec.sonar_node_id
            slot.sonar_index = slot_spec.sonar_index
            # Doc 04: the camera is the primary source; ultrasonic is the
            # comparison arm that FR-10 measures against it.
            slot.primary_source = PrimarySource.CAMERA
    session.flush()

    # Retire (never delete) the pre-plan-1 seed's slots - see the docstring.
    existing_codes = session.execute(select(Slot.code)).scalars().all()
    retire = slots_to_retire(existing_codes, expected_slot_codes)
    if retire:
        for slot in session.execute(select(Slot).where(Slot.code.in_(retire))).scalars():
            slot.is_active = False
    session.flush()

    # zones.id is SERIAL, but the loop above pins explicit ids (1-7, matching
    # nodes.yaml's own `zones:` lists) rather than letting the sequence
    # assign them, and an explicit insert never advances a SERIAL sequence.
    # Without this, the first zone created afterward through the API
    # (POST /api/v1/zones, whose ZoneCreate has no id field) takes its id
    # from the sequence and collides with an existing pinned zone id at
    # flush() (review finding I3). Ids stay pinned - nodes.yaml names them -
    # so the sequence is advanced to match instead.
    session.execute(
        text(
            "SELECT setval(pg_get_serial_sequence('zones', 'id'), "
            "(SELECT MAX(id) FROM zones))"
        )
    )


def seed_site(session: Session) -> None:
    """Gate positions and circulation for the lot plan (spec 2026-09-15
    section 3.3). Every position comes from lot_geometry; the lot-map endpoints
    read these rows and never lot_geometry itself (D3).

    lot_features is static, so it is rewritten whole on every run. A gate's
    position is merged into its node's config, keeping any other keys.
    """
    session.execute(delete(LotFeature))
    for feature in FEATURES:
        session.add(LotFeature(kind=feature.kind, label=feature.label, polygon=feature.polygon))
    for gate in GATES:
        node = session.get(Node, gate.node_id)
        if node is None:
            raise RuntimeError(f"{gate.node_id} is in lot_geometry.GATES but not in nodes - run seed_lot() first")
        node.config = {
            **(node.config or {}),
            "map_xy": gate.map_xy,
            "direction": gate.direction.value,
            "accepts": gate.accepts.value,
            "map_label": gate.label,
        }
    session.flush()


def seed_fee_policies(session: Session) -> None:
    """One active policy per class. The car policy is an explicit zero, not an
    absent one: fee == 0 means free by policy, fee IS NULL means could not be
    computed, and the revenue report has to tell them apart."""
    wanted = [
        dict(
            name="Motorbike", vehicle_class=VehicleClass.MOTORBIKE, mode=FeeMode.FLAT,
            flat_fee=2_000, night_flat_fee=3_000, night_from=time(18, 0),
            night_basis=NightBasis.OVERLAP, curfew_at=time(21, 0),
            overtime_block_minutes=60, overtime_block_fee=10_000, overnight_fee=50_000,
        ),
        dict(
            name="Car (not charged yet)", vehicle_class=VehicleClass.CAR,
            mode=FeeMode.FLAT, flat_fee=0,
        ),
    ]
    for fields in wanted:
        existing = session.execute(
            select(FeePolicy).where(FeePolicy.vehicle_class == fields["vehicle_class"])
        ).scalars().first()
        policy = existing or FeePolicy()
        for key, value in fields.items():
            setattr(policy, key, value)
        policy.is_active = True
        policy.currency = "VND"
        if existing is None:
            session.add(policy)


def active_policy_for(session: Session, vehicle_class: VehicleClass) -> FeePolicy | None:
    """Sync mirror of app.services.session_engine.get_active_policy's exact
    selection rule - "the active policy for this class, else the class-less
    default" - kept as a separate, small function rather than imported,
    because that one is async and this script's Session is sync. If its
    selection rule ever changes, mirror the change here too.
    """
    policies = session.execute(
        select(FeePolicy).where(FeePolicy.is_active.is_(True)).order_by(FeePolicy.id)
    ).scalars().all()
    for policy in policies:
        if policy.vehicle_class == vehicle_class:
            return policy
    for policy in policies:
        if policy.vehicle_class is None:
            return policy
    return policies[0] if policies else None


def ensure_topology(session: Session) -> list[Slot]:
    """Cards and the demo viewer account, plus the slot pool the 30-day
    synthetic session generator below draws from.

    seed_lot() (called from main(), before this) creates the full 60-slot lot.
    generate()'s vehicle-type mix (VEHICLE_TYPES below) is car body types only,
    so only the ten Row C1/C2 car slots get synthetic sessions/events here -
    the fifty motorbike bays get real topology (node, zone, polygon) from
    seed_lot() but no synthetic traffic. Modelling motorbike arrival volume
    needs numbers this task's brief does not supply, so it is left for later
    rather than invented here.
    """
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

    slots = list(
        session.execute(
            select(Slot)
            .where(Slot.accepts == VehicleClass.CAR, Slot.is_active.is_(True))
            .order_by(Slot.code)
        ).scalars().all()
    )
    print(f"topology ready: 60 slots (50 motorbike, 10 car); "
          f"{len(slots)} car slots get synthetic demo sessions")
    return slots


def generate(session: Session, slots: list[Slot], days: int) -> None:
    # Idempotent, like the rest of main(): rng is seeded with a fixed constant
    # (module scope, above), so a second bare run of this same process entry
    # point redraws the identical plate/day/hour sequence and would collide
    # with the vehicles it inserted last time on vehicles.plate_norm. Rather
    # than reseed rng from the clock - which would make the "plausible data"
    # non-reproducible between runs - skip regeneration outright once any
    # session exists, matching the "second run changes nothing" contract the
    # rest of main() already follows.
    if session.execute(select(ParkingSession.id).limit(1)).first() is not None:
        print("sessions already present, skipping synthetic data generation")
        return

    # The same policy get_active_policy would select for CAR at billing time
    # (session_engine.finalise) - the seeded explicit zero (spec section
    # 5.2: cars are not charged yet). seed_fee_policies() runs, and commits,
    # before generate() is ever called (see main()), so this is never None.
    car_policy = active_policy_for(session, VehicleClass.CAR)
    if car_policy is None:
        raise RuntimeError("no active CAR fee policy - seed_fee_policies() must run before generate()")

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
                    "vehicle_class": VehicleClass.CAR,
                    "vehicle_type": vtype,
                    "color_name": color_name,
                    "color_hex": color_hex,
                    "entry_gate": CAR_ENTRY_GATE,
                    "exit_gate": None if still_inside else CAR_EXIT_GATE,
                    "entry_ts": entry,
                    "exit_ts": None if still_inside else exit_ts,
                    "duration_s": None if still_inside else duration,
                    # Same tariff finalise() would apply at real billing time:
                    # compute_fee against the CAR class's own active policy
                    # (the seeded explicit 0 - cars are not charged yet, spec
                    # section 5.2). entry/exit_ts are both tz-aware (derived
                    # from `now = datetime.now(timezone.utc)` above), which
                    # compute_fee requires.
                    "fee": None if still_inside else compute_fee(entry, exit_ts, car_policy).fee,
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
                        "vehicle_class": VehicleClass.CAR,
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
                    "ts": entry, "event_id": uuid7(), "gate_id": CAR_ENTRY_GATE,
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
                    "node_id": CAR_CAMERA_NODE_ID, "sim": False, "note": None,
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
                    "node_id": slot.sonar_node_id, "sim": False, "note": None,
                }
            )
            readings.append(
                {
                    "ts": cursor, "node_id": slot.sonar_node_id, "sensor_index": slot.sonar_index,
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
    """Telemetry for every real node (doc 06 section 3.4), not only the ones
    the car-only synthetic sessions above touch - the node_health page should
    show all fifteen, motorbike side included."""
    rows = []
    for node in load_nodes():
        cursor = now - timedelta(days=2)
        while cursor < now:
            rows.append(
                {
                    "ts": cursor, "node_id": node.id, "online": True,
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
        seed_lot(session)
        seed_site(session)
        seed_fee_policies(session)
        session.commit()
        slots = ensure_topology(session)
        generate(session, slots, args.days)
    print("seed complete")
    return 0


if __name__ == "__main__":
    sys.exit(main())
