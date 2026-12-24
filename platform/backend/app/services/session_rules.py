"""The session engine's decisions, as pure functions - spec 2026-09-17 section 3.

No database, no MQTT and no clock, so tests/test_session_rules.py pins every
case. session_engine gathers the facts (the gate's config, the availability
snapshot, the card and its vehicle) and acts on the answers.
"""

from dataclasses import dataclass

from sp_schemas.enums import (
    AlertKind,
    AlertSeverity,
    AppearanceVerdict,
    CardKind,
    DuplicateOutcome,
    ExitHoldReason,
    PlateSource,
    VehicleClass,
)
from sp_schemas.plate import normalise_plate, plates_match


def lane_class(config: dict | None) -> VehicleClass | None:
    """The class a gate lane admits, from nodes.config.accepts (decision B6).

    None when the gate has no config or an invalid one. The session then has no
    class, needs review, and is billed on the class-less default policy.
    """
    if not isinstance(config, dict):
        return None
    try:
        return VehicleClass(config.get("accepts"))
    except (TypeError, ValueError):
        return None


def sends_images(config: dict | None) -> bool:
    """Whether this gate has a camera that sends photos, from nodes.config.sends_images (plan 5b).
    Only the JSON value true switches it on."""
    return isinstance(config, dict) and config.get("sends_images") is True


def class_needs_review(lane: VehicleClass | None, reported: VehicleClass | None) -> bool:
    """A lane with no class, or a node reporting a class other than its lane's,
    needs a human. The lane's class is kept either way: a node's claim is never
    trusted over the lane it is mounted on."""
    return lane is None or (reported is not None and reported is not lane)


def free_for_class(snapshot: dict, vehicle_class: VehicleClass | None) -> int:
    """Free bays for this lane's class, from the availability snapshot.

    A lane with no class is checked against the lot-wide count. A classed lane
    is checked against its own class's count. A class the snapshot does not list
    has no active bays, so none are free and its lanes close (spec 2026-09-26
    section 3.1). Only a snapshot with no per-class counts at all - one cached
    by a backend older than plan 2b - falls back to the lot-wide count. UNKNOWN
    is never free: availability.summarise already left it out of every count.
    """
    classes = snapshot.get("classes")
    if vehicle_class is None or not isinstance(classes, list):
        return int(snapshot.get("free", 0))
    for entry in classes:
        if entry.get("vehicle_class") == vehicle_class.value:
            return int(entry.get("free", 0))
    return 0


def tag_mismatch_at_entry(
    card_kind: CardKind | None, tag_plate: str | None, entry_plate: str | None
) -> bool:
    """A registered tag on a vehicle whose plate was read and is not the tag's.
    Flag it and alert; the barrier still opens (FR-1.5)."""
    return (
        card_kind is CardKind.REGISTERED
        and tag_plate is not None
        and entry_plate is not None
        and not plates_match(entry_plate, tag_plate)
    )


#: Plan 5c: how long after a vehicle went in a photo from its gate can still be of it.
PREVIOUS_VEHICLE_S = 30


def previous_vehicles_photo(
    plate: str | None, readable: bool, last_plate: str | None, last_readable: bool
) -> bool | None:
    """Whether an entry photo shows the vehicle that went in before it: yes or no when both plates
    were read, None when one was not and nobody can tell."""
    if not (plate and readable and last_plate and last_readable):
        return None
    return plates_match(last_plate, plate)


# --- The exit decision (plan 4d, spec section 6.6) ---------------------------------------


@dataclass(frozen=True)
class EntryFacts:
    plate: str | None
    readable: bool
    source: PlateSource | None
    card_kind: CardKind | None
    tag_plate: str | None


@dataclass(frozen=True)
class ExitFacts:
    #: False for no detection in the window, or one whose plate_issues has inference_failed.
    captured: bool
    plate: str | None
    readable: bool


@dataclass(frozen=True)
class ExitDecision:
    open: bool
    hold_reason: ExitHoldReason | None
    needs_review: bool
    capture_missing: bool
    expected: str | None
    alert: tuple[AlertKind, AlertSeverity] | None


def typed_plate_readable(plate: str | None) -> bool:
    """A plate typed by staff counts as read whenever it is not empty, whatever its grammar
    (spec R5: "counts as a read plate"; spec 6.9: an empty plate leaves the side unreadable). The
    review queue's entry plate and the release's exit plate both follow it (plan 4e decision 3)."""
    return bool(normalise_plate(plate)) if plate else False


def expected_exit_plate(entry: EntryFacts) -> str | None:
    """What the exit plate must match (decision 4): the entry plate when it is readable or was
    typed by staff, else a registered tag's plate, else nothing (the entry side is unreadable)."""
    if entry.plate and (entry.readable or entry.source is PlateSource.MANUAL):
        return entry.plate
    if entry.card_kind is CardKind.REGISTERED:
        return entry.tag_plate
    return None


def case_blocks(checked: bool, closed: bool, outcome: DuplicateOutcome | None) -> bool:
    """Whether a duplicate plate case holds one of its two sessions (plan 5a decision 4): that
    vehicle is not checked, and the case is open or was closed because this vehicle is the wrong
    one."""
    return not checked and (not closed or outcome is DuplicateOutcome.COPIED_PLATE)


_UNREADABLE = (AlertKind.PLATE_UNREADABLE, AlertSeverity.CRITICAL)


def exit_decision(
    entry: EntryFacts, exit: ExitFacts, appearance: AppearanceVerdict, duplicate: bool = False
) -> ExitDecision:
    """Spec 6.6's table, rows checked top to bottom. The plates hold the barrier, and so does a
    clearly different vehicle behind a matching plate (spec 2026-12-23 section 5.4, U3); a
    doubt about the appearance only flags. A missing capture opens it (FR-1.5), unless another
    vehicle is inside on this plate (``duplicate``): that was seen at the entry, and switching
    off the exit camera must not get round it."""
    expected = expected_exit_plate(entry)

    def decide(
        open: bool,
        hold_reason: ExitHoldReason | None = None,
        needs_review: bool = False,
        capture_missing: bool = False,
        alert: tuple[AlertKind, AlertSeverity] | None = None,
    ) -> ExitDecision:
        return ExitDecision(open, hold_reason, needs_review, capture_missing, expected, alert)

    if (
        expected is not None
        and exit.captured
        and exit.readable
        and not plates_match(expected, exit.plate)
    ):
        return decide(
            False,
            ExitHoldReason.PLATE_MISMATCH,
            alert=(AlertKind.PLATE_MISMATCH, AlertSeverity.CRITICAL),
        )
    if duplicate:
        return decide(
            False,
            ExitHoldReason.DUPLICATE_PLATE,
            capture_missing=not exit.captured,
            alert=(AlertKind.DUPLICATE_PLATE, AlertSeverity.CRITICAL),
        )
    if not exit.captured:
        return decide(
            True,
            needs_review=True,
            capture_missing=True,
            alert=(AlertKind.EXIT_CAMERA_OUTAGE, AlertSeverity.CRITICAL),
        )
    if expected is None or not exit.readable:
        return decide(False, ExitHoldReason.PLATE_UNREADABLE, alert=_UNREADABLE)
    if appearance is AppearanceVerdict.MISMATCH:
        return decide(
            False,
            ExitHoldReason.APPEARANCE_MISMATCH,
            alert=(AlertKind.APPEARANCE_MISMATCH, AlertSeverity.CRITICAL),
        )
    if appearance is AppearanceVerdict.UNCERTAIN:
        return decide(
            True,
            needs_review=True,
            alert=(AlertKind.APPEARANCE_MISMATCH, AlertSeverity.WARNING),
        )
    return decide(True)


def outcome_sentence(decision: ExitDecision) -> str:
    """The compare page's sentence for an exit decision (decision 10). A hold with no expected
    plate is the entry side's fault; any other unreadable hold is the exit's."""
    if decision.capture_missing:
        raise ValueError("outcome_sentence has no sentence for a missing capture")
    if decision.hold_reason is ExitHoldReason.PLATE_MISMATCH:
        return "Barrier would hold: plates differ."
    if decision.hold_reason is ExitHoldReason.PLATE_UNREADABLE:
        side = "entry" if decision.expected is None else "exit"
        return f"Barrier would hold: {side} plate unreadable."
    if decision.hold_reason is ExitHoldReason.APPEARANCE_MISMATCH:
        return "Barrier would hold: the vehicles look different."
    if decision.hold_reason is ExitHoldReason.DUPLICATE_PLATE:
        return "Barrier would hold: another vehicle is inside on this plate."
    if decision.alert is not None and decision.alert[0] is AlertKind.APPEARANCE_MISMATCH:
        return "Barrier would open; flagged for review: the vehicles may be different."
    return "Barrier would open."


def unreadable_streak(
    newest_first: list[bool], consecutive: int, window: int, share: float
) -> bool:
    """The gate_unreadable_streak rule (decision 7); True in the list means unreadable. Fires on
    ``consecutive`` newest in a row, or, once ``window`` captures exist, on ``share`` of them."""
    if len(newest_first) >= consecutive and all(newest_first[:consecutive]):
        return True
    if len(newest_first) >= window:
        return sum(newest_first[:window]) >= share * window - 1e-9
    return False
