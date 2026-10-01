"""Retiring a node - spec 2026-10-01 sections 2 and 4.

The words for what still uses a node, and the order nodes are listed in, are
pure and shared with the seed, which is synchronous. The queries and the admin
event below are the API's.
"""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core import bus
from ..models import Slot, Zone

#: How many slot codes a refusal names before it says "…".
SLOT_CODES_NAMED = 3


def _series(items: Sequence[str]) -> str:
    """'a', 'a and b', 'a, b and c'."""
    if len(items) <= 1:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"


def describe_users(zone_ids: Sequence[int], slot_codes: Sequence[str]) -> str | None:
    """What still uses a node, in words, or None when nothing does: 'zone 1',
    'zones 1 and 2', '1 active slot (M1-01)', '10 active slots (M1-01, M1-02,
    M1-03, …)', or a zone part and a slot part joined by ' and '."""
    parts = []
    if zone_ids:
        noun = "zone" if len(zone_ids) == 1 else "zones"
        parts.append(f"{noun} {_series([str(zone_id) for zone_id in zone_ids])}")
    if slot_codes:
        named = list(slot_codes[:SLOT_CODES_NAMED])
        if len(slot_codes) > SLOT_CODES_NAMED:
            named.append("…")
        noun = "active slot" if len(slot_codes) == 1 else "active slots"
        parts.append(f"{len(slot_codes)} {noun} ({', '.join(named)})")
    return " and ".join(parts) or None


def in_use_message(node_id: str, users: str) -> str:
    """The 409 a retire answers while something still uses the node."""
    return (
        f"Node {node_id} is used by {users}. "
        "Point them at another node or deactivate them first."
    )


def sort_key(node) -> tuple[bool, int, str]:
    """Active nodes before retired ones; then offline, not seen yet, online -
    the ones needing attention first (doc 06 section 7.6); then by id."""
    if node.online:
        rank = 2
    elif node.last_seen is None:
        rank = 1
    else:
        rank = 0
    return (node.retired_at is not None, rank, node.id)


def zone_ids_using(node_id: str) -> Select:
    """The API's retire and the seed both use this, so "in use" means the same
    in both (spec 2026-10-01 sections 2.1 and 2.3)."""
    return select(Zone.id).where(Zone.node_id == node_id).order_by(Zone.id)


def active_slot_codes_using(node_id: str) -> Select:
    """The API's retire and the seed both use this, so "in use" means the same
    in both (spec 2026-10-01 sections 2.1 and 2.3)."""
    return select(Slot.code).where(
        Slot.sonar_node_id == node_id, Slot.is_active.is_(True)
    ).order_by(Slot.code)


async def users_of(session: AsyncSession, node_id: str) -> tuple[list[int], list[str]]:
    """The ids of the zones that use the node, and the codes of the active slots
    wired to it as their sonar."""
    zone_ids = (
        await session.execute(zone_ids_using(node_id))
    ).scalars().all()
    slot_codes = (
        await session.execute(active_slot_codes_using(node_id))
    ).scalars().all()
    return list(zone_ids), list(slot_codes)


async def announce(node_id: str, at: datetime) -> None:
    """One admin node_health event after a retire or a restore, so open
    dashboards refetch the node list. A retired or restored node is offline."""
    await bus.publish(
        bus.CH_ADMIN,
        {"type": "node_health", "data": {"node_id": node_id, "online": False,
                                         "ts": at.isoformat()}},
    )
