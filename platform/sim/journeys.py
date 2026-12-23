"""Gate journeys for the mock - spec 2026-09-17 section 6.

A vehicle's trip through the lot, as a pure state machine: no MQTT and no clock
of its own. mock_publisher calls Traffic.tick(now) once a second and
Traffic.on_command(...) for every barrier command, and publishes the actions
they return. `now` is the event loop's monotonic clock, in seconds.

    ENTRY_QUEUE -> ENTRY_TAP_DUE -> ENTRY_WAIT -> ENTRY_PASSING -> DRIVING_IN
      -> PARKED -> DRIVING_OUT -> EXIT_QUEUE -> EXIT_TAP_DUE -> EXIT_WAIT
      -> EXIT_PASSING -> DONE

A refused entry (no OPEN within 10 s) and a hold nobody releases (3 min) end in
DONE too, with the card resting (spec section 6.3).
"""

from __future__ import annotations

import logging
import random
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from sp_schemas.colours import colours_compatible
from sp_schemas.enums import (
    VEHICLE_TYPE_CLASS,
    ColorName,
    Direction,
    GateAction,
    VehicleClass,
    VehicleType,
)

log = logging.getLogger("mock.journeys")

#: Per-class arrival rates and dwell, unchanged from plan 2a: steady occupancy is
#: about 30 of the 50 motorbike bays and 6 of the 10 car bays.
ARRIVAL_MEAN_S = {VehicleClass.MOTORBIKE: 12.0, VehicleClass.CAR: 90.0}
DWELL_S = {VehicleClass.MOTORBIKE: (120.0, 600.0), VehicleClass.CAR: (240.0, 840.0)}
ENTRY_TAP_AFTER_S = (3.0, 8.0)
EXIT_TAP_AFTER_S = (2.0, 5.0)
#: From an OPEN until the vehicle clears the barrier and the lane takes the next.
PASS_S = 2.0
DRIVE_IN_S = (20.0, 25.0)
DRIVE_OUT_S = (15.0, 25.0)
ENTRY_OPEN_TIMEOUT_S = 10.0
EXIT_HOLD_TIMEOUT_S = 180.0
#: A held vehicle's simulated guard asks for a release after this long (plan 4d,
#: R11), well inside EXIT_HOLD_TIMEOUT_S. Unity mirrors it (LotData.Mix).
GUARD_RELEASE_S = (60.0, 120.0)
DEFAULT_AUTO_CLOSE_S = 15.0
#: Longer than the backend's sim_open_session_max_h (2 h) plus its hourly sweep,
#: so a resting card's session is closed before the card is used again.
CARD_REST_S = 3 * 3600.0
GUEST_CARD_COUNT = 300
#: The demo mix (spec section 6.3). About 340 exits an hour at the rates above, so
#: the three scenarios that hold a vehicle at its exit (a differing plate, a swapped
#: vehicle, a copied plate) together hold one every 15-20 minutes. A copied plate
#: holds two vehicles, so it counts twice (spec 5 section 5.7).
FLEET_SHARE = 0.30
ENTRY_READ_FAILURE = 0.05
TAG_ON_OTHER_VEHICLE = 0.05
EXIT_PLATE_MISMATCH = 0.005
SWAPPED_VEHICLE = 0.002
COPIED_PLATE = 0.0015
#: A parked vehicle's plate is copied only while its dwell lasts this much longer,
#: so the copy comes in while the original is still inside.
COPY_SOURCE_STAYS_S = 60.0


class BayLike(Protocol):
    code: str
    accepts: VehicleClass
    occupied: bool
    obstacle: bool
    reserved: bool


class FleetMember(Protocol):
    tag_uid: str
    plate_norm: str
    vehicle_class: VehicleClass
    vehicle_type: VehicleType
    color_name: ColorName


#: (vehicle_class, rng) -> (plate, type, colour) for a vehicle outside the fleet.
NewVehicle = Callable[[VehicleClass, random.Random], tuple[str, VehicleType, ColorName]]


def other_look(
    vehicle_class: VehicleClass,
    vehicle_type: VehicleType,
    color_name: ColorName,
    rng: random.Random,
) -> tuple[VehicleType, ColorName]:
    """What the exit camera sees of a swapped vehicle: another type of the same
    class and a colour the backend calls incompatible (colours_compatible),
    neither of them `other`. The type is drawn first, then the colour. Never a
    truck: the simulators run light vehicles only (spec 3 section 14)."""
    types = [
        t for t, of_class in VEHICLE_TYPE_CLASS.items()
        if of_class is vehicle_class and t not in (vehicle_type, VehicleType.TRUCK)
    ]
    colors = [
        c for c in ColorName
        if c is not ColorName.OTHER and not colours_compatible(color_name, c)
    ]
    return rng.choice(types), rng.choice(colors)


class Phase(StrEnum):
    ENTRY_QUEUE = "entry_queue"
    ENTRY_TAP_DUE = "entry_tap_due"
    ENTRY_WAIT = "entry_wait"
    ENTRY_PASSING = "entry_passing"
    DRIVING_IN = "driving_in"
    PARKED = "parked"
    DRIVING_OUT = "driving_out"
    EXIT_QUEUE = "exit_queue"
    EXIT_TAP_DUE = "exit_tap_due"
    EXIT_WAIT = "exit_wait"
    EXIT_PASSING = "exit_passing"
    DONE = "done"


@dataclass(frozen=True)
class PublishGateEvent:
    gate_id: str
    direction: Direction
    #: None is a failed read.
    plate: str | None
    vehicle_class: VehicleClass
    vehicle_type: VehicleType
    color_name: ColorName


@dataclass(frozen=True)
class PublishCardTap:
    gate_id: str
    direction: Direction
    card_uid: str
    session_id: int | None


@dataclass(frozen=True)
class PublishBarrier:
    gate_id: str
    is_open: bool
    action: GateAction
    reason: str


@dataclass(frozen=True)
class RequestRelease:
    """The simulated guard asks the backend to release the vehicle held at this gate."""

    gate_id: str
    card_uid: str


Action = PublishGateEvent | PublishCardTap | PublishBarrier | RequestRelease


@dataclass(frozen=True)
class Lanes:
    """The entry and exit gate of each class, from lot_geometry.GATES."""

    entry: dict[VehicleClass, str]
    exit: dict[VehicleClass, str]


@dataclass
class Journey:
    vehicle_class: VehicleClass
    #: What the entry camera reads; None is a failed read.
    entry_plate: str | None
    #: What the exit camera reads. Not the entry plate on a mismatch trip.
    exit_plate: str
    vehicle_type: VehicleType
    color_name: ColorName
    #: What the exit camera sees. Not the two above on a swapped trip.
    exit_type: VehicleType
    exit_color: ColorName
    card_uid: str
    #: The card is the registered tag of a fleet member.
    fleet_tag: bool
    bay: BayLike
    dwell_s: float
    phase: Phase = Phase.ENTRY_QUEUE
    due: float = 0.0
    waiting_since: float = 0.0
    #: From the entry OPEN; the exit waits for an OPEN carrying it.
    session_id: int | None = None
    #: Let out by an operator's OPEN with no session id: its session is still open.
    released_manually: bool = False
    #: When the guard asks for a release; drawn on entering EXIT_WAIT, None once asked.
    release_due: float | None = None
    #: Came in on the plate of a vehicle that was parked then.
    copied_plate: bool = False


class GuestCards:
    """The mock's own guest cards, SIMG0001-SIMG0300 (spec section 6.3)."""

    def __init__(self, count: int = GUEST_CARD_COUNT) -> None:
        self.uids = [f"SIMG{n:04d}" for n in range(1, count + 1)]
        self.in_use: set[str] = set()
        self.resting_until: dict[str, float] = {}

    def take(self, now: float) -> str | None:
        """The lowest-numbered card neither in a journey nor resting."""
        for uid in self.uids:
            if uid not in self.in_use and self.resting_until.get(uid, 0.0) <= now:
                self.in_use.add(uid)
                return uid
        return None

    def release(self, uid: str) -> None:
        self.in_use.discard(uid)

    def rest(self, uid: str, now: float) -> None:
        """A card that may still be inside an open session sits out until the
        backend's sweep has closed that session (spec section 3.5)."""
        self.in_use.discard(uid)
        self.resting_until[uid] = now + CARD_REST_S


class Traffic:
    def __init__(
        self,
        bays: Iterable[BayLike],
        lanes: Lanes,
        fleet: Iterable[FleetMember],
        new_vehicle: NewVehicle,
        rng: random.Random | None = None,
        random_arrivals: bool = True,
    ) -> None:
        self.bays = list(bays)
        self.lanes = lanes
        self.fleet = list(fleet)
        self.new_vehicle = new_vehicle
        self.rng = rng or random.Random()
        self.random_arrivals = random_arrivals
        self.guest_cards = GuestCards()
        self.journeys: list[Journey] = []
        self.queues: dict[str, deque[Journey]] = {
            gate: deque() for gate in [*lanes.entry.values(), *lanes.exit.values()]
        }
        self.fleet_in_journey: set[str] = set()
        self.tag_resting_until: dict[str, float] = {}
        self.barrier_closes_at: dict[str, float] = {}

    # --- arrivals -----------------------------------------------------------
    def arrive(self, vehicle_class: VehicleClass, now: float) -> Journey | None:
        """A vehicle of this class reaches its entry lane, if a bay can take it.
        The bay is promised now, so two vehicles never head for the same one.

        A trip shows at most one scenario of spec 5 section 5.7. A copied plate is
        drawn first: a guest with its own look on a parked vehicle's plate, read at
        both gates; with nothing to copy or no free card the arrival is ordinary.
        Any other trip may get a differing exit plate. It may be swapped only when
        the exit plate is the one read at entry, so neither with a differing plate
        nor after a failed entry read. A vehicle of type `other` is never swapped."""
        free = [
            bay for bay in self.bays
            if bay.accepts is vehicle_class and not (bay.occupied or bay.reserved or bay.obstacle)
        ]
        if not free:
            return None
        source = self._copy_source(vehicle_class, now) if self._chance(COPIED_PLATE) else None
        copy_card = self.guest_cards.take(now) if source is not None else None
        member = None
        if copy_card is None and self.rng.random() < FLEET_SHARE:
            member = self._fleet_member(vehicle_class, now)
        if copy_card is not None:
            card_uid = copy_card
            _, vehicle_type, color = self.new_vehicle(vehicle_class, self.rng)
            plate = source.entry_plate
        elif member is not None:
            card_uid = member.tag_uid
            if self.rng.random() < TAG_ON_OTHER_VEHICLE:
                # Somebody else's vehicle on this member's tag: flagged at entry,
                # and it leaves on the plate it came in with (decision B4).
                plate, vehicle_type, color = self.new_vehicle(vehicle_class, self.rng)
            else:
                plate, vehicle_type, color = (
                    member.plate_norm, member.vehicle_type, member.color_name
                )
            self.fleet_in_journey.add(card_uid)
        else:
            card_uid = self.guest_cards.take(now)
            if card_uid is None:
                return None
            plate, vehicle_type, color = self.new_vehicle(vehicle_class, self.rng)
        bay = self.rng.choice(free)
        bay.reserved = True
        entry_plate = exit_plate = plate
        exit_type, exit_color = vehicle_type, color
        if copy_card is None:
            if self.rng.random() < ENTRY_READ_FAILURE:
                entry_plate = None
            if self.rng.random() < EXIT_PLATE_MISMATCH:
                exit_plate = self.new_vehicle(vehicle_class, self.rng)[0]
            if (
                exit_plate == entry_plate
                and vehicle_type is not VehicleType.OTHER
                and self._chance(SWAPPED_VEHICLE)
            ):
                exit_type, exit_color = other_look(vehicle_class, vehicle_type, color, self.rng)
        journey = Journey(
            vehicle_class=vehicle_class,
            entry_plate=entry_plate,
            exit_plate=exit_plate,
            vehicle_type=vehicle_type,
            color_name=color,
            exit_type=exit_type,
            exit_color=exit_color,
            card_uid=card_uid,
            copied_plate=copy_card is not None,
            fleet_tag=member is not None,
            bay=bay,
            dwell_s=self.rng.uniform(*DWELL_S[vehicle_class]),
            due=now,
        )
        self.journeys.append(journey)
        self.queues[self.lanes.entry[vehicle_class]].append(journey)
        return journey

    def _chance(self, p: float) -> bool:
        """True with probability p. A share of 0 draws nothing, so it leaves a
        seeded run's sequence as it was."""
        return p > 0 and self.rng.random() < p

    def _copy_source(self, vehicle_class: VehicleClass, now: float) -> Journey | None:
        """One of the parked vehicles whose plate can be copied, at random: its
        entry plate was read, it stays COPY_SOURCE_STAYS_S or more, no vehicle in
        the lot copies that plate already, and its own trip has no scenario: it
        leaves on that plate, looking as it came in."""
        copied = {journey.entry_plate for journey in self.journeys if journey.copied_plate}
        candidates = [
            journey for journey in self.journeys
            if journey.vehicle_class is vehicle_class
            and journey.phase is Phase.PARKED
            and journey.due - now >= COPY_SOURCE_STAYS_S
            and journey.entry_plate is not None
            and journey.entry_plate not in copied
            and journey.exit_plate == journey.entry_plate
            and (journey.exit_type, journey.exit_color)
            == (journey.vehicle_type, journey.color_name)
        ]
        return self.rng.choice(candidates) if candidates else None

    def _fleet_member(self, vehicle_class: VehicleClass, now: float) -> FleetMember | None:
        candidates = [
            member for member in self.fleet
            if member.vehicle_class is vehicle_class
            and member.tag_uid not in self.fleet_in_journey
            and self.tag_resting_until.get(member.tag_uid, 0.0) <= now
        ]
        return self.rng.choice(candidates) if candidates else None

    # --- time ---------------------------------------------------------------
    def tick(self, now: float) -> list[Action]:
        """Advance every journey that is due, and close barriers whose time is up."""
        actions: list[Action] = []
        if self.random_arrivals:
            for vehicle_class, mean_s in ARRIVAL_MEAN_S.items():
                if self.rng.random() < 1.0 / mean_s:
                    self.arrive(vehicle_class, now)
        for journey in list(self.journeys):
            self._advance(journey, now, actions)
        for gate_id, closes_at in list(self.barrier_closes_at.items()):
            if now >= closes_at:
                del self.barrier_closes_at[gate_id]
                actions.append(PublishBarrier(gate_id, False, GateAction.CLOSE, "auto_close"))
        self.journeys = [journey for journey in self.journeys if journey.phase is not Phase.DONE]
        return actions

    def _at_barrier(self, journey: Journey, gate_id: str) -> bool:
        queue = self.queues[gate_id]
        return bool(queue) and queue[0] is journey

    def _advance(self, journey: Journey, now: float, actions: list[Action]) -> None:
        entry_gate = self.lanes.entry[journey.vehicle_class]
        exit_gate = self.lanes.exit[journey.vehicle_class]
        phase = journey.phase
        if phase is Phase.ENTRY_QUEUE and self._at_barrier(journey, entry_gate):
            actions.append(self._capture(entry_gate, Direction.ENTRY, journey))
            journey.phase, journey.due = (
                Phase.ENTRY_TAP_DUE, now + self.rng.uniform(*ENTRY_TAP_AFTER_S)
            )
        elif phase is Phase.ENTRY_TAP_DUE and now >= journey.due:
            actions.append(PublishCardTap(entry_gate, Direction.ENTRY, journey.card_uid, None))
            journey.phase, journey.waiting_since = Phase.ENTRY_WAIT, now
        elif phase is Phase.ENTRY_WAIT and now - journey.waiting_since >= ENTRY_OPEN_TIMEOUT_S:
            # A refusal sends no command (lot full, blocked card, card already
            # inside), so silence is how a refusal looks from here.
            log.info("turned away at %s: no OPEN for card %s", entry_gate, journey.card_uid)
            self.queues[entry_gate].popleft()
            journey.bay.reserved = False
            self._rest_card(journey, now)
            journey.phase = Phase.DONE
        elif phase is Phase.ENTRY_PASSING and now >= journey.due:
            self.queues[entry_gate].popleft()
            journey.phase, journey.due = Phase.DRIVING_IN, now + self.rng.uniform(*DRIVE_IN_S)
        elif phase is Phase.DRIVING_IN and now >= journey.due:
            journey.bay.reserved = False
            journey.bay.occupied = True
            log.info("parked in %s", journey.bay.code)
            journey.phase, journey.due = Phase.PARKED, now + journey.dwell_s
        elif phase is Phase.PARKED and now >= journey.due:
            journey.bay.occupied = False
            log.info("left %s", journey.bay.code)
            journey.phase, journey.due = Phase.DRIVING_OUT, now + self.rng.uniform(*DRIVE_OUT_S)
        elif phase is Phase.DRIVING_OUT and now >= journey.due:
            self.queues[exit_gate].append(journey)
            journey.phase = Phase.EXIT_QUEUE
        elif phase is Phase.EXIT_QUEUE and self._at_barrier(journey, exit_gate):
            actions.append(self._capture(exit_gate, Direction.EXIT, journey))
            journey.phase, journey.due = (
                Phase.EXIT_TAP_DUE, now + self.rng.uniform(*EXIT_TAP_AFTER_S)
            )
        elif phase is Phase.EXIT_TAP_DUE and now >= journey.due:
            actions.append(
                PublishCardTap(exit_gate, Direction.EXIT, journey.card_uid, journey.session_id)
            )
            journey.phase, journey.waiting_since = Phase.EXIT_WAIT, now
            journey.release_due = now + self.rng.uniform(*GUARD_RELEASE_S)
        elif phase is Phase.EXIT_WAIT and now - journey.waiting_since >= EXIT_HOLD_TIMEOUT_S:
            log.warning(
                "held at %s for %.0f s with no release; leaving anyway (card %s)",
                exit_gate, EXIT_HOLD_TIMEOUT_S, journey.card_uid,
            )
            self._leave(journey, exit_gate, now, closed=False)
        elif (
            phase is Phase.EXIT_WAIT
            and journey.release_due is not None
            and now >= journey.release_due
        ):
            journey.release_due = None
            actions.append(RequestRelease(exit_gate, journey.card_uid))
        elif phase is Phase.EXIT_PASSING and now >= journey.due:
            self._leave(journey, exit_gate, now, closed=not journey.released_manually)

    def _capture(self, gate_id: str, direction: Direction, journey: Journey) -> PublishGateEvent:
        leaving = direction is Direction.EXIT
        return PublishGateEvent(
            gate_id,
            direction,
            journey.exit_plate if leaving else journey.entry_plate,
            journey.vehicle_class,
            journey.exit_type if leaving else journey.vehicle_type,
            journey.exit_color if leaving else journey.color_name,
        )

    def _leave(self, journey: Journey, exit_gate: str, now: float, closed: bool) -> None:
        self.queues[exit_gate].popleft()
        if closed:
            self._free_card(journey)
        else:
            self._rest_card(journey, now)
        journey.phase = Phase.DONE

    def _free_card(self, journey: Journey) -> None:
        if journey.fleet_tag:
            self.fleet_in_journey.discard(journey.card_uid)
        else:
            self.guest_cards.release(journey.card_uid)

    def _rest_card(self, journey: Journey, now: float) -> None:
        if journey.fleet_tag:
            self.fleet_in_journey.discard(journey.card_uid)
            self.tag_resting_until[journey.card_uid] = now + CARD_REST_S
        else:
            self.guest_cards.rest(journey.card_uid, now)

    # --- commands ------------------------------------------------------------
    def on_command(
        self,
        gate_id: str,
        action: GateAction,
        session_id: int | None,
        auto_close_s: int | None,
        reason: str,
        now: float,
    ) -> list[Action]:
        """A barrier command for one of the lanes. Only OPEN moves a vehicle.

        At an entry, OPEN admits the vehicle waiting at the barrier and names its
        session. At an exit, OPEN with that vehicle's session id means the session
        closed; OPEN with no session id is an operator's manual release of a held
        exit, whose session stays open. OPEN for any other session is not this
        vehicle's.
        """
        if gate_id not in self.queues:
            return []
        if action is GateAction.CLOSE:
            self.barrier_closes_at.pop(gate_id, None)
            return [PublishBarrier(gate_id, False, GateAction.CLOSE, reason)]
        if action is not GateAction.OPEN:
            return []
        actions: list[Action] = [PublishBarrier(gate_id, True, GateAction.OPEN, reason)]
        self.barrier_closes_at[gate_id] = now + (auto_close_s or DEFAULT_AUTO_CLOSE_S)
        queue = self.queues[gate_id]
        head = queue[0] if queue else None
        if head is None:
            return actions
        if head.phase is Phase.ENTRY_WAIT:
            head.session_id = session_id
            head.phase, head.due = Phase.ENTRY_PASSING, now + PASS_S
        elif head.phase is Phase.EXIT_WAIT:
            if session_id is None:
                log.info("manual release at %s for card %s", gate_id, head.card_uid)
                head.released_manually = True
            elif session_id != head.session_id:
                return actions
            head.phase, head.due = Phase.EXIT_PASSING, now + PASS_S
        return actions
