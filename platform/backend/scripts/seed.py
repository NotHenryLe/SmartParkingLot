"""Seed 30 days of plausible data - doc 06 rule 10.

    docker compose exec backend python -m scripts.seed [--days 30] [--reset]
    docker compose exec backend python -m scripts.seed --site-only

--site-only rewrites only the lot plan's circulation and gate positions
(seed_site) and stops: the live rollout of a geometry change, which must not
run the fleet or fee-policy steps (spec 2026-09-19 section 2.4).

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

Plan 2b (spec 2026-09-17 section 7) adds the registered demo fleet, a
university's motorbike traffic billed on the motorbike tariff, and slot history
for all sixty bays. Every seeded stay is closed, because the mock starts on an
empty lot.
"""

import argparse
import math
import random
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta

from sp_schemas import (
    CardKind,
    Direction,
    FeeMode,
    NightBasis,
    NodeKind,
    PrimarySource,
    VehicleClass,
)
from sp_schemas.ids import uuid7
from sp_schemas.plate import format_plate
from sqlalchemy import create_engine, delete, insert, select, text
from sqlalchemy.orm import Session

from app.config import settings
from app.core.security import hash_password
from app.models import (
    Card,
    Detection,
    DuplicatePlateCase,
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
from app.models.base import LOT_TZ
from app.services.fee import choose_policy, compute_fee
from app.services.node_lifecycle import (
    active_slot_codes_using,
    describe_users,
    zone_ids_using,
)
from scripts import demo_fleet
from scripts.gen_nodes import load_nodes
from scripts.lot_geometry import FEATURES, GATES, ZONES, slots_for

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

def _gate(direction: Direction, accepts: VehicleClass) -> str:
    """A lane's node id, from lot_geometry.GATES rather than retyped."""
    return next(
        gate.node_id for gate in GATES if gate.direction is direction and gate.accepts is accepts
    )


CAR_ENTRY_GATE = _gate(Direction.ENTRY, VehicleClass.CAR)
CAR_EXIT_GATE = _gate(Direction.EXIT, VehicleClass.CAR)
MOTO_ENTRY_GATE = _gate(Direction.ENTRY, VehicleClass.MOTORBIKE)
MOTO_EXIT_GATE = _gate(Direction.EXIT, VehicleClass.MOTORBIKE)
#: Each zone's camera node, from lot_geometry.ZONES.
CAMERA_NODE_BY_ZONE = {zone.id: zone.node_id for zone in ZONES}
GUEST_CARDS = [f"04{i:02d}B7C1" for i in range(1, 21)]

#: Spec 2026-09-17 section 7: motorbike stays per lot-local day.
MOTO_WEEKDAY = (120, 170)
MOTO_WEEKEND = (30, 60)
#: About this share of motorbike stays is the registered fleet on its own tags.
FLEET_SHARE = 0.30
#: How many days of slot history the fifty motorbike bays get. The seed's
#: budget is 5 minutes for --days 30; if it is over, this becomes 7 while the
#: motorbike sessions still cover every day (spec section 7).
MOTORBIKE_HISTORY_DAYS = 30

#: The ten slots the pre-plan-1 seed created (two rows of five). A re-seed
#: retires these and nothing else: a slot an operator added in the dashboard
#: (NFR-10) is not the seed's to retire (follow-ups section 1).
RETIRED_SLOT_CODES = frozenset(f"{row}{n}" for row in "AB" for n in range(1, 6))


def slots_to_retire(existing_codes: Iterable[str], declared_codes: set[str]) -> set[str]:
    """The existing codes a re-seed deactivates: old-seed codes that
    lot_geometry does not (again) declare."""
    return {
        code
        for code in existing_codes
        if code in RETIRED_SLOT_CODES and code not in declared_codes
    }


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
    # Its rows name sessions without a foreign key, so nothing else would remove them.
    session.execute(delete(DuplicatePlateCase))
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
      - Every node nodes.yaml does not list (e.g. zone-a-node itself) is
        retired (`retired_at`), never deleted, once the zone rewiring above
        has run - unless a zone or an active slot still uses it, which the
        seed prints. A node an operator retired stays retired, even when
        nodes.yaml lists it (spec 2026-10-01 section 2.3).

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
            # Doc 04 section 1: the box over the bay is the base system. A zone
            # camera is an optional upgrade that stands in when the box is silent.
            slot.primary_source = PrimarySource.ULTRASONIC
    session.flush()

    # Retire (never delete) the pre-plan-1 seed's slots - see the docstring.
    existing_codes = session.execute(select(Slot.code)).scalars().all()
    retire = slots_to_retire(existing_codes, expected_slot_codes)
    if retire:
        for slot in session.execute(select(Slot).where(Slot.code.in_(retire))).scalars():
            slot.is_active = False
    session.flush()

    # nodes.yaml is the roster. Last, once the zones are rewired and the old
    # slots retired, so a node only they used is no longer in use.
    retire_leftover_nodes(session)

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


def retire_leftover_nodes(session: Session) -> None:
    """nodes.yaml is the roster (spec 2026-10-01 section 2.3). A node it does
    not list has no broker credentials, so it can never publish again: it is
    retired, unless a zone or an active slot still uses it. A node an operator
    retired stays retired, even when nodes.yaml lists it. Nodes added through
    POST /api/v1/nodes count as leftovers too."""
    declared = {spec.id for spec in load_nodes()}
    now = datetime.now(UTC)
    for node in session.execute(select(Node).order_by(Node.id)).scalars().all():
        if node.retired_at is not None:
            if node.id in declared:
                print(f"nodes: {node.id} left retired by an operator")
            continue
        if node.id in declared:
            continue
        zone_ids = session.execute(zone_ids_using(node.id)).scalars().all()
        slot_codes = session.execute(active_slot_codes_using(node.id)).scalars().all()
        users = describe_users(zone_ids, slot_codes)
        if users is not None:
            print(f"nodes: kept {node.id} (not in nodes.yaml), used by {users}")
            continue
        node.retired_at, node.online = now, False
        print(f"nodes: retired {node.id} (not in nodes.yaml)")
    session.flush()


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
            raise RuntimeError(
                f"{gate.node_id} is in lot_geometry.GATES but not in nodes - run seed_lot() first"
            )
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
        # Another active policy of this class, saved from the settings page, is
        # switched off first and flushed: migration 0004's unique index allows
        # one active policy per class at every statement.
        others = session.execute(
            select(FeePolicy).where(
                FeePolicy.is_active.is_(True), FeePolicy.vehicle_class == fields["vehicle_class"]
            )
        ).scalars().all()
        for other in others:
            if other is not policy:
                other.is_active = False
        session.flush()
        policy.is_active = True
        policy.currency = "VND"
        if existing is None:
            session.add(policy)
    session.flush()


def active_policy_for(session: Session, vehicle_class: VehicleClass) -> FeePolicy | None:
    """get_active_policy's rule (app.services.fee.choose_policy), over the sync
    session this script uses."""
    policies = session.execute(
        select(FeePolicy).where(FeePolicy.is_active.is_(True))
    ).scalars().all()
    return choose_policy(policies, vehicle_class)


def seed_fleet(session: Session) -> None:
    """The registered demo fleet and its tags (spec 2026-09-17 section 7). The
    mock drives the same vehicles (scripts.demo_fleet). Idempotent: an existing
    vehicle or card is updated in place.

    A seed never overrides an operator's data (decision D4, spec 2026-09-24
    section 6.4, extended by spec 2026-09-26 section 6.1). Each fleet member is
    checked in order:
      1. its vehicle has a registered tag other than the fleet tag: both stay
         as the operator left them, and the fleet tag stays unbound
      2. its fleet tag is a guest card, or
      3. registered to another vehicle, or to none: the tag and the fleet
         vehicle, whose class and owner may be the operator's too, are left
         alone
      4. otherwise - the tag does not exist yet, or is still registered to its
         own vehicle - both are created or updated
    Checks 1 to 3 print one line each. --reset empties cards first, so it
    rebuilds everything.
    """
    now = datetime.now(UTC)
    bound = 0
    for member in demo_fleet.FLEET:
        plate = format_plate(member.plate_norm)
        vehicle = session.execute(
            select(Vehicle).where(Vehicle.plate_norm == member.plate_norm)
        ).scalars().first()
        operator_tag = _operator_bound_tag(session, vehicle, member.tag_uid)
        if operator_tag is not None:
            print(
                f"fleet: {plate} keeps its operator-bound tag {operator_tag}; "
                f"fleet tag {member.tag_uid} not bound"
            )
            continue
        card = session.get(Card, member.tag_uid)
        changed = _operator_change(session, card, vehicle)
        if changed is not None:
            print(f"fleet: {plate} left as is: its fleet tag {member.tag_uid} is now {changed}")
            continue
        if vehicle is None:
            vehicle = Vehicle(
                plate_norm=member.plate_norm, first_seen=now, last_seen=now, visit_count=0
            )
            session.add(vehicle)
        vehicle.plate_text = plate
        vehicle.vehicle_class = member.vehicle_class
        vehicle.vehicle_type = member.vehicle_type
        vehicle.color_name = member.color_name
        vehicle.color_hex = demo_fleet.COLOR_HEX[member.color_name]
        vehicle.owner_name = member.owner_name
        vehicle.owner_ref = member.owner_ref
        session.flush()
        if card is None:
            card = Card(uid=member.tag_uid)
            session.add(card)
        card.label = f"Tag · {member.owner_name}"
        card.kind = CardKind.REGISTERED
        card.vehicle_id = vehicle.id
        bound += 1
    session.flush()
    print(f"fleet: {bound} registered vehicles and tags")


def _operator_bound_tag(session: Session, vehicle: Vehicle | None, fleet_tag: str) -> str | None:
    """The registered tag other than the fleet's own bound to `vehicle`, if any."""
    if vehicle is None:
        return None
    return session.execute(
        select(Card.uid).where(
            Card.kind == CardKind.REGISTERED,
            Card.vehicle_id == vehicle.id,
            Card.uid != fleet_tag,
        )
    ).scalars().first()


def _operator_change(session: Session, card: Card | None, vehicle: Vehicle | None) -> str | None:
    """What an operator has made of an existing fleet tag, or None when there is
    no tag yet, or it is still registered to its own fleet vehicle."""
    if card is None:
        return None
    if card.kind is not CardKind.REGISTERED:
        return "a guest card"
    if vehicle is not None and card.vehicle_id == vehicle.id:
        return None
    if card.vehicle_id is None:
        return "bound to no vehicle"
    other = session.get(Vehicle, card.vehicle_id)
    return f"bound to {format_plate(other.plate_norm)}"


def ensure_topology(session: Session) -> list[Slot]:
    """Guest cards and the demo viewer account, plus the slots the synthetic
    history covers: every seeded bay, which is every active slot with a sonar
    node."""
    for i, uid in enumerate(GUEST_CARDS, start=1):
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

    # A slot added from the dashboard has no sonar node, and a sensor reading
    # needs one: synthetic history covers the seeded bays only.
    slots = list(
        session.execute(
            select(Slot)
            .where(Slot.is_active.is_(True), Slot.sonar_node_id.is_not(None))
            .order_by(Slot.code)
        ).scalars().all()
    )
    motorbike = sum(slot.accepts is VehicleClass.MOTORBIKE for slot in slots)
    print(
        f"topology ready: {len(slots)} slots ({motorbike} motorbike, {len(slots) - motorbike} car)"
    )
    return slots


@dataclass
class History:
    """The rows the generators build before anything is written."""

    sessions: list[dict] = field(default_factory=list)
    detections: list[dict] = field(default_factory=list)
    vehicles: dict[str, dict] = field(default_factory=dict)
    #: slot code -> (occupied_from, occupied_to, session index); a bay's stays never overlap
    occupancy: dict[str, list[tuple[datetime, datetime, int]]] = field(default_factory=dict)


def moto_arrival_hour() -> float:
    """A university's motorbikes: the morning shift, midday, the afternoon shift."""
    roll = rng.random()
    if roll < 0.50:
        hour = rng.gauss(7.4, 0.5)
    elif roll < 0.72:
        hour = rng.gauss(12.3, 0.8)
    else:
        hour = rng.gauss(14.6, 1.1)
    return min(20.5, max(6.0, hour))


def moto_exit(entry: datetime) -> datetime:
    """When a motorbike leaves, in the spec 2026-09-09 section 5.1 tiers' rough
    demo proportions: most by 18:00, a few after the 21:00 curfew, and very
    rarely overnight, collected the next morning."""
    local = entry.astimezone(LOT_TZ)
    roll = rng.random()
    if roll < 0.003:
        leave = (local + timedelta(days=1)).replace(hour=7, minute=rng.randint(0, 59))
    elif roll < 0.025:
        leave = local.replace(hour=21, minute=rng.randint(5, 59))
    else:
        dwell = min(9.5 * 3600, max(20 * 60, math.exp(rng.gauss(math.log(3.2 * 3600), 0.55))))
        leave = local + timedelta(seconds=dwell)
    return max(leave, local + timedelta(minutes=20)).astimezone(UTC)


def take_free(free_at: dict[str, datetime], entry: datetime, exit_ts: datetime) -> str | None:
    """A key (a bay, or a fleet plate) free from `entry`, chosen at random, then
    busy until `exit_ts`. Stays must be offered in entry order."""
    candidates = [key for key, until in free_at.items() if until <= entry]
    if not candidates:
        return None
    key = rng.choice(candidates)
    free_at[key] = exit_ts
    return key


def _add_stay(
    history: History,
    known: dict[str, int],
    *,
    slot_code: str | None,
    vehicle_class: VehicleClass,
    plate: str,
    vehicle_type: str,
    color_name: str,
    color_hex: str,
    card_uid: str,
    entry: datetime,
    exit_ts: datetime,
    fee: int,
    failed_ocr: bool,
    exit_plate: str,
    mismatch: bool,
    entry_gate: str,
    exit_gate: str,
    tag_plate: str | None = None,
) -> None:
    """One closed stay: its session row, entry detection, vehicle and bay."""
    index = len(history.sessions)
    plate_conf = (
        round(rng.uniform(0.55, 0.79), 3) if failed_ocr else round(rng.uniform(0.84, 0.995), 3)
    )
    history.sessions.append(
        {
            "card_uid": card_uid,
            "plate_in": None if failed_ocr else plate,
            "plate_in_conf": plate_conf,
            "plate_in_original": None if failed_ocr else plate,
            "plate_out": exit_plate,
            "plate_out_conf": round(rng.uniform(0.8, 0.99), 3),
            "vehicle_class": vehicle_class,
            "vehicle_type": vehicle_type,
            "color_name": color_name,
            "color_hex": color_hex,
            "entry_gate": entry_gate,
            "exit_gate": exit_gate,
            "entry_ts": entry,
            "exit_ts": exit_ts,
            "duration_s": int((exit_ts - entry).total_seconds()),
            # What finalise() would charge: compute_fee against the class's own
            # active policy, on tz-aware instants.
            "fee": fee,
            "status": "closed",
            "needs_review": failed_ocr or mismatch,
            "mismatch_flag": mismatch,
            # What the engine stores at entry (spec 2026-10-01 section 5.1): a
            # fleet stay is on its member's registered tag, any other on a guest
            # card, and the synthetic history has no tag on another vehicle.
            "card_kind": CardKind.REGISTERED if tag_plate else CardKind.GUEST,
            "tag_plate": tag_plate,
            "tag_mismatch": False,
            "sim": False,
            "created_at": entry - timedelta(seconds=rng.randint(4, 20)),
            "link_confidence": "high" if slot_code else None,
            "_slot_code": slot_code,
        }
    )
    if slot_code:
        history.occupancy[slot_code].append((entry, exit_ts, index))
    if not failed_ocr and plate not in known:
        history.vehicles.setdefault(
            plate,
            {
                "plate_norm": plate,
                "plate_text": format_plate(plate),
                "vehicle_class": vehicle_class,
                "vehicle_type": vehicle_type,
                "color_name": color_name,
                "color_hex": color_hex,
                # Visits and first/last seen are set from the sessions once written.
                "first_seen": entry,
                "last_seen": entry,
                "visit_count": 0,
                "inconsistent": False,
            },
        )
    history.detections.append(
        {
            "ts": entry, "event_id": uuid7(), "gate_id": entry_gate, "direction": "entry",
            "plate_text": None if failed_ocr else format_plate(plate),
            "plate_norm": None if failed_ocr else plate,
            "plate_conf": plate_conf, "vehicle_type": vehicle_type,
            "type_conf": round(rng.uniform(0.7, 0.99), 3), "color_name": color_name,
            "color_hex": color_hex, "image_ref": None, "sim": False,
        }
    )


def _generate_cars(history: History, slots: list[Slot], days: int, start: datetime, now: datetime,
                   policy: FeePolicy, known: dict[str, int]) -> None:
    """Car traffic, as the seed has written it since plan 1, every stay closed."""
    # A pool of regulars, so the vehicle registry has repeat visitors to show.
    regulars = [random_plate() for _ in range(40)]
    for day in range(days):
        day_start = start + timedelta(days=day)
        weekend = day_start.weekday() >= 5
        for _ in range(rng.randint(18, 32) if weekend else rng.randint(38, 66)):
            entry = day_start + timedelta(hours=arrival_hour())
            exit_ts = entry + timedelta(seconds=dwell_seconds())
            if exit_ts > now:
                # Still inside at the end. The seed leaves nothing open: the
                # mock starts on an empty lot (spec 2026-09-17 section 7).
                continue
            plate = rng.choice(regulars) if rng.random() < 0.45 else random_plate()
            vehicle_type = weighted(VEHICLE_TYPES)[0]
            color_name, color_hex, _ = weighted(COLORS)
            # A slot that is free for the whole stay, if there is one.
            free = [
                slot.code
                for slot in slots
                if all(
                    not (entry < end and begin < exit_ts)
                    for begin, end, _ in history.occupancy[slot.code]
                )
            ]
            # ~4 % of reads fail badly enough to need a human (FR-1.5, FR-3.9),
            # and a rare genuine exit mismatch is the case FR-4.5 exists for.
            failed_ocr = rng.random() < 0.04
            mismatch = rng.random() < 0.015
            _add_stay(
                history, known,
                slot_code=rng.choice(free) if free else None,
                vehicle_class=VehicleClass.CAR, plate=plate, vehicle_type=vehicle_type,
                color_name=color_name, color_hex=color_hex, card_uid=rng.choice(GUEST_CARDS),
                entry=entry, exit_ts=exit_ts, fee=compute_fee(entry, exit_ts, policy).fee,
                failed_ocr=failed_ocr, exit_plate=random_plate() if mismatch else plate,
                mismatch=mismatch, entry_gate=CAR_ENTRY_GATE, exit_gate=CAR_EXIT_GATE,
            )


def _generate_motorbikes(history: History, slots: list[Slot], days: int, now: datetime,
                         policy: FeePolicy, known: dict[str, int]) -> None:
    """Spec 2026-09-17 section 7: a university's motorbike traffic on lot-local
    days, about FLEET_SHARE of it the registered fleet on its own tags. A stay no
    bay can take is dropped, because the barrier would have refused it."""
    fleet = {m.plate_norm: m for m in demo_fleet.FLEET if m.vehicle_class is VehicleClass.MOTORBIKE}
    long_ago = datetime.min.replace(tzinfo=UTC)
    fleet_free_at = {plate: long_ago for plate in fleet}
    bay_free_at = {slot.code: long_ago for slot in slots}
    first_day = (now.astimezone(LOT_TZ) - timedelta(days=days)).date()

    for offset in range(days + 1):
        day = first_day + timedelta(days=offset)
        midnight = datetime.combine(day, time(0, 0), tzinfo=LOT_TZ)
        low, high = MOTO_WEEKEND if day.weekday() >= 5 else MOTO_WEEKDAY
        stays = []
        for _ in range(rng.randint(low, high)):
            entry = midnight + timedelta(hours=moto_arrival_hour())
            exit_ts = moto_exit(entry)
            if exit_ts <= now:
                stays.append((entry.astimezone(UTC), exit_ts))
        for entry, exit_ts in sorted(stays):
            slot_code = take_free(bay_free_at, entry, exit_ts)
            if slot_code is None:
                continue
            member = None
            if rng.random() < FLEET_SHARE:
                plate = take_free(fleet_free_at, entry, exit_ts)
                member = fleet[plate] if plate else None
            if member is not None:
                plate, vehicle_type, color, card_uid = (
                    member.plate_norm, member.vehicle_type, member.color_name, member.tag_uid
                )
            else:
                plate = demo_fleet.random_plate(VehicleClass.MOTORBIKE, rng)
                vehicle_type = demo_fleet.weighted(
                    demo_fleet.TYPE_WEIGHTS[VehicleClass.MOTORBIKE], rng
                )
                color = demo_fleet.weighted(demo_fleet.COLOR_WEIGHTS, rng)
                card_uid = rng.choice(GUEST_CARDS)
            failed_ocr = rng.random() < 0.04
            mismatch = rng.random() < 0.015
            _add_stay(
                history,
                known,
                slot_code=slot_code,
                vehicle_class=VehicleClass.MOTORBIKE,
                plate=plate,
                vehicle_type=vehicle_type.value,
                color_name=color.value,
                color_hex=demo_fleet.COLOR_HEX[color],
                card_uid=card_uid,
                entry=entry,
                exit_ts=exit_ts,
                fee=compute_fee(entry, exit_ts, policy).fee,
                failed_ocr=failed_ocr,
                exit_plate=(
                    demo_fleet.random_plate(VehicleClass.MOTORBIKE, rng) if mismatch else plate
                ),
                mismatch=mismatch,
                entry_gate=MOTO_ENTRY_GATE,
                exit_gate=MOTO_EXIT_GATE,
                tag_plate=member.plate_norm if member is not None else None,
            )


def _persist(session: Session, history: History, slots: list[Slot], known: dict[str, int]) -> None:
    if history.vehicles:
        session.execute(insert(Vehicle.__table__), list(history.vehicles.values()))
        session.commit()
        known.update(
            {
                vehicle.plate_norm: vehicle.id
                for vehicle in session.execute(select(Vehicle)).scalars()
            }
        )

    slot_ids = {slot.code: slot.id for slot in slots}
    payload = []
    for row in history.sessions:
        record = {key: value for key, value in row.items() if not key.startswith("_")}
        record["slot_id"] = slot_ids.get(row["_slot_code"])
        record["vehicle_id"] = known.get(row["plate_in"]) if row["plate_in"] else None
        payload.append(record)
    for chunk in _chunks(payload, 5000):
        session.execute(insert(ParkingSession.__table__), chunk)
    for chunk in _chunks(history.detections, 5000):
        session.execute(insert(Detection.__table__), chunk)
    # Visits and first/last seen for every vehicle, the fleet's included.
    session.execute(
        text(
            "UPDATE vehicles v SET visit_count = s.visits, first_seen = s.first_entry, "
            "last_seen = s.last_entry FROM (SELECT vehicle_id, count(*) AS visits, "
            "min(entry_ts) AS first_entry, max(entry_ts) AS last_entry FROM sessions "
            "WHERE vehicle_id IS NOT NULL GROUP BY vehicle_id) s WHERE v.id = s.vehicle_id"
        )
    )
    session.commit()
    print(f"sessions: {len(payload)}, detections: {len(history.detections)}")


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

    # The policies get_active_policy bills each class with (session_engine.finalise).
    # seed_fee_policies() runs, and commits, before generate() is called.
    car_policy = active_policy_for(session, VehicleClass.CAR)
    moto_policy = active_policy_for(session, VehicleClass.MOTORBIKE)
    if car_policy is None or moto_policy is None:
        raise RuntimeError(
            "no active car or motorbike fee policy - seed_fee_policies() must run before "
            "generate()"
        )

    now = datetime.now(UTC)
    start = (now - timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)
    known = {
        vehicle.plate_norm: vehicle.id for vehicle in session.execute(select(Vehicle)).scalars()
    }

    history = History(occupancy={slot.code: [] for slot in slots})
    _generate_cars(
        history,
        [s for s in slots if s.accepts is VehicleClass.CAR],
        days,
        start,
        now,
        car_policy,
        known,
    )
    _generate_motorbikes(
        history,
        [s for s in slots if s.accepts is VehicleClass.MOTORBIKE],
        days,
        now,
        moto_policy,
        known,
    )
    _persist(session, history, slots, known)
    _generate_slot_events(session, slots, history.occupancy, start, now)
    _generate_node_health(session, start, now)


def _truth_at(intervals: list[tuple[datetime, datetime, int]], at: datetime) -> str:
    return "occupied" if any(a <= at < b for a, b, _ in intervals) else "free"


def occupied_series(
    stays: Iterable[tuple[datetime, datetime, int]], times: list[datetime]
) -> Iterator[bool]:
    """Whether a bay is occupied at each of `times`, which must be ascending.

    A bay's stays never overlap, so one walk over them replaces scanning every
    stay at every step. With fifty more bays, that scan would have been the
    seed's slowest part.
    """
    ordered = sorted(stays)
    index = 0
    for at in times:
        while index < len(ordered) and ordered[index][1] <= at:
            index += 1
        yield index < len(ordered) and ordered[index][0] <= at


def _generate_slot_events(session, slots, occupancy, start, now) -> None:
    """Both sources, independently, into one table.

    The camera's fill_ratio is sampled around the thresholds of FR-5.4 so the
    threshold sweep in the comparison page has a real curve to plot, rather than
    two clusters at 0 and 1. Rows are written in batches as they are made, so a
    month of sixty bays never sits in memory at once.
    """
    motorbike_from = max(start, now - timedelta(days=MOTORBIKE_HISTORY_DAYS))
    events: list[dict] = []
    readings: list[dict] = []
    written = {"events": 0, "readings": 0}

    def flush() -> None:
        if events:
            session.execute(insert(SlotEvent.__table__), events)
            written["events"] += len(events)
            events.clear()
        if readings:
            session.execute(insert(SensorReadingRow.__table__), readings)
            written["readings"] += len(readings)
            readings.clear()

    for slot in slots:
        times = []
        cursor = motorbike_from if slot.accepts is VehicleClass.MOTORBIKE else start
        while cursor < now:
            times.append(cursor)
            cursor += timedelta(seconds=KEEPALIVE_S)
        camera_node = CAMERA_NODE_BY_ZONE.get(slot.zone_id)
        for at, occupied in zip(
            times, occupied_series(occupancy[slot.code], times), strict=True
        ):
            truth = "occupied" if occupied else "free"

            # --- camera ---------------------------------------------------
            if occupied:
                fill = round(min(0.98, max(0.46, rng.gauss(0.74, 0.10))), 3)
            else:
                fill = round(min(0.24, max(0.0, rng.gauss(0.06, 0.05))), 3)
            events.append(
                {
                    "ts": at, "slot_id": slot.id, "source": "camera",
                    "event_id": uuid7(), "state": "occupied" if fill >= 0.45 else "free",
                    "fill_ratio": fill, "distance_mm": None,
                    "confidence": round(rng.uniform(0.82, 0.99), 3),
                    "node_id": camera_node, "sim": False, "note": None,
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
                    "ts": at, "slot_id": slot.id, "source": "ultrasonic",
                    "event_id": uuid7(), "state": sonar_state, "fill_ratio": None,
                    "distance_mm": distance, "confidence": None,
                    "node_id": slot.sonar_node_id, "sim": False, "note": None,
                }
            )
            readings.append(
                {
                    "ts": at, "node_id": slot.sonar_node_id, "sensor_index": slot.sonar_index,
                    "slot_id": slot.id, "distance_mm": distance,
                    "raw_state": sonar_state, "sim": False,
                }
            )
        if len(events) >= 20_000:
            flush()
    flush()

    # --- ground truth: an operator sampling slots through the period -------
    truths: list[dict] = []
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
    for chunk in _chunks(truths, 5000):
        session.execute(insert(SlotEvent.__table__), chunk)
    session.commit()
    print(f"slot_events: {written['events'] + len(truths)} (ground truth: {len(truths)})")
    print(f"sensor_readings: {written['readings']}")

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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--reset", action="store_true", help="Delete existing data first")
    parser.add_argument(
        "--site-only",
        action="store_true",
        help="Rewrite only the lot plan's circulation and gate positions, then stop",
    )
    args = parser.parse_args(argv)
    if args.site_only and args.reset:
        parser.error("--site-only cannot be combined with --reset")

    engine = create_engine(settings.sync_database_url)
    with Session(engine) as session:
        if args.site_only:
            seed_site(session)
            session.commit()
            print("site seeded: lot features and gate positions only")
            return 0
        if args.reset:
            reset(session)
        seed_lot(session)
        seed_site(session)
        seed_fee_policies(session)
        seed_fleet(session)
        session.commit()
        slots = ensure_topology(session)
        generate(session, slots, args.days)
    print("seed complete")
    return 0


if __name__ == "__main__":
    sys.exit(main())
