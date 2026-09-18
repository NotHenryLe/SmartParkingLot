"""The session engine's decisions, as pure functions - spec 2026-09-17 section 3.

No database, no MQTT and no clock, so tests/test_session_rules.py pins every
case. session_engine gathers the facts (the gate's config, the availability
snapshot, the card and its vehicle) and acts on the answers.
"""

from sp_schemas.enums import CardKind, VehicleClass
from sp_schemas.plate import plates_match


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


def class_needs_review(lane: VehicleClass | None, reported: VehicleClass | None) -> bool:
    """A lane with no class, or a node reporting a class other than its lane's,
    needs a human. The lane's class is kept either way: a node's claim is never
    trusted over the lane it is mounted on."""
    return lane is None or (reported is not None and reported is not lane)


def free_for_class(snapshot: dict, vehicle_class: VehicleClass | None) -> int:
    """Free bays for this lane's class, from the availability snapshot.

    The lot-wide count is used when the lane has no class or the snapshot has no
    entry for it. UNKNOWN is never free: availability.summarise already left it
    out of both counts.
    """
    if vehicle_class is not None:
        for entry in snapshot.get("classes") or []:
            if entry.get("vehicle_class") == vehicle_class.value:
                return int(entry.get("free", 0))
    return int(snapshot.get("free", 0))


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


def exit_comparison_plate(
    entry_plate: str | None, card_kind: CardKind | None, tag_plate: str | None
) -> str | None:
    """What the exit plate must match (decision B4): the entry plate when one was
    read, otherwise a registered tag's plate, otherwise nothing."""
    if entry_plate:
        return entry_plate
    if card_kind is CardKind.REGISTERED:
        return tag_plate
    return None


def exit_mismatch(expected: str | None, exit_plate: str | None) -> bool:
    """FR-4.5: hold the barrier only when both plates were read and differ. A
    missing plate is an unknown, never a mismatch."""
    return bool(expected and exit_plate and not plates_match(expected, exit_plate))
