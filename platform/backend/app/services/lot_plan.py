"""The lot plan, read from the database - spec 2026-09-15 section 3.5.

scripts/lot_geometry.py is the single source of every position (D2). The seed
copies those positions into the database, and this module reads only the
database (D3), so a slot an operator added in the dashboard (NFR-10) is drawn
like any other. Everything except load() is pure, and tested without a
database.
"""

import logging
from collections.abc import Callable, Iterable, Sequence

from sp_schemas.api import LotFeature as LotFeatureOut
from sp_schemas.api import (
    LotMap,
    LotMapGate,
    LotMapZone,
    LotPlan,
    LotPlanGate,
    LotPlanSlot,
    LotPlanZone,
    SlotOut,
)
from sp_schemas.enums import NodeKind
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import LotFeature, Node, Slot, SlotStateRow, Zone

log = logging.getLogger(__name__)


def plan_bounds(points: Iterable[Sequence[float]]) -> tuple[float, float, float, float]:
    """(min_x, min_z, max_x, max_z) of the points; all zero for an empty plan."""
    xs: list[float] = []
    zs: list[float] = []
    for x, z in points:
        xs.append(float(x))
        zs.append(float(z))
    if not xs:
        return (0.0, 0.0, 0.0, 0.0)
    return (min(xs), min(zs), max(xs), max(zs))


def feature_box(features) -> tuple[float, float, float, float] | None:
    """(min_x, min_z, max_x, max_z) of every lot feature's points, or None when
    the lot has no features yet: the box a plan position must lie in (spec
    2026-10-01 section 7). The plan's own bounds grow to fit its slots, so they
    cannot be the check."""
    points = [point for feature in features for point in feature.polygon]
    return plan_bounds(points) if points else None


def first_point_outside(
    points: Sequence[Sequence[float]], box: tuple[float, float, float, float]
) -> int | None:
    """The index of the first point outside the box, or None. A point on an
    edge is inside."""
    min_x, min_z, max_x, max_z = box
    for index, (x, z) in enumerate(points):
        if not (min_x <= x <= max_x and min_z <= z <= max_z):
            return index
    return None


def gate_marker(node) -> dict | None:
    """A gate node's position and label, from the nodes.config the seed writes.

    None for a gate that cannot be drawn: it has no position yet, or neither a
    map_label nor a node label. The label never falls back to the node id,
    which must not reach the public plan (FR-9.7). A config that is not an
    object, or a map_xy that is not two numbers, raises ValueError.
    """
    config = node.config or {}
    if not isinstance(config, dict):
        raise ValueError("nodes.config is not an object")
    xy = config.get("map_xy")
    if not isinstance(xy, (list, tuple)) or len(xy) != 2:
        return None
    label = config.get("map_label") or node.label
    if not label:
        return None
    try:
        map_xy = (float(xy[0]), float(xy[1]))
    except (TypeError, ValueError) as error:
        raise ValueError(f"map_xy is not two numbers: {xy!r}") from error
    return {
        "label": label,
        "direction": config.get("direction"),
        "accepts": config.get("accepts"),
        "map_xy": map_xy,
    }


def _gates(gate_nodes, make: Callable[[object, dict], object]) -> list:
    """make(node, marker) for every gate that can be drawn.

    A gate whose config does not validate - a hand-edited "direction": "in",
    say - is skipped with a warning. Every board fetches this plan, so one bad
    row must cost that gate's marker, not every board's plan.
    """
    gates = []
    for node in gate_nodes:
        try:
            marker = gate_marker(node)
            if marker is not None:
                gates.append(make(node, marker))
        except ValueError as error:  # pydantic's ValidationError is a ValueError
            log.warning(
                "gate not drawn: its config does not validate",
                extra={"node_id": node.id, "error": str(error)},
            )
    return gates


def _bounds(slot_polygons, gate_points, features) -> tuple[float, float, float, float]:
    points = [p for polygon in slot_polygons if polygon for p in polygon]
    points += list(gate_points)
    points += [p for feature in features for p in feature.polygon]
    return plan_bounds(points)


def _features(features) -> list[LotFeatureOut]:
    return [LotFeatureOut(kind=f.kind, label=f.label, polygon=f.polygon) for f in features]


def build_lot_plan(zones, slots, gate_nodes, features) -> LotPlan:
    gates = _gates(gate_nodes, lambda node, marker: LotPlanGate(**marker))
    return LotPlan(
        bounds=_bounds([s.map_polygon for s in slots], [g.map_xy for g in gates], features),
        zones=[LotPlanZone(id=z.id, label=z.map_label, accepts=z.accepts) for z in zones],
        slots=[
            LotPlanSlot(
                code=s.code, zone_id=s.zone_id, accepts=s.accepts, map_polygon=s.map_polygon
            )
            for s in slots
        ],
        gates=gates,
        features=_features(features),
    )


def build_lot_map(zones, slot_outs: list[SlotOut], gate_nodes, features) -> LotMap:
    gates = _gates(
        gate_nodes,
        lambda node, marker: LotMapGate(**marker, node_id=node.id, online=bool(node.online)),
    )
    return LotMap(
        bounds=_bounds([s.map_polygon for s in slot_outs], [g.map_xy for g in gates], features),
        zones=[
            LotMapZone(
                id=z.id, label=z.map_label, accepts=z.accepts, name=z.name, node_id=z.node_id
            )
            for z in zones
        ],
        slots=slot_outs,
        gates=gates,
        features=_features(features),
    )


async def load(session: AsyncSession):
    """Everything the plan draws, active slots only:
    (zones, [(slot, state_row | None)], gate nodes, features)."""
    zones = (await session.execute(select(Zone).order_by(Zone.id))).scalars().all()
    rows = (
        await session.execute(
            select(Slot, SlotStateRow)
            .join(SlotStateRow, SlotStateRow.slot_id == Slot.id, isouter=True)
            .where(Slot.is_active.is_(True))
            .order_by(Slot.code)
        )
    ).all()
    # A retired gate is left off both plans (spec 2026-10-01 section 4).
    gate_nodes = (
        await session.execute(
            select(Node)
            .where(Node.kind == NodeKind.GATE, Node.retired_at.is_(None))
            .order_by(Node.id)
        )
    ).scalars().all()
    features = (await session.execute(select(LotFeature).order_by(LotFeature.id))).scalars().all()
    return zones, rows, gate_nodes, features


async def load_lot_plan(session: AsyncSession) -> LotPlan:
    zones, rows, gate_nodes, features = await load(session)
    return build_lot_plan(zones, [slot for slot, _state in rows], gate_nodes, features)
