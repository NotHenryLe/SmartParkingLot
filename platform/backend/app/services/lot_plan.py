"""The lot plan, read from the database - spec 2026-09-15 section 3.5.

scripts/lot_geometry.py is the single source of every position (D2). The seed
copies those positions into the database, and this module reads only the
database (D3), so a slot an operator added in the dashboard (NFR-10) is drawn
like any other. Everything except load() is pure, and tested without a
database.
"""

from collections.abc import Iterable, Sequence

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


def gate_marker(node) -> dict | None:
    """A gate node's position, from the nodes.config the seed writes. None for
    a gate that has no position yet: it is simply not drawn."""
    config = node.config or {}
    xy = config.get("map_xy")
    if not isinstance(xy, (list, tuple)) or len(xy) != 2:
        return None
    return {
        "label": config.get("map_label") or node.label or node.id,
        "direction": config.get("direction"),
        "accepts": config.get("accepts"),
        "map_xy": (float(xy[0]), float(xy[1])),
    }


def _bounds(slot_polygons, gate_points, features) -> tuple[float, float, float, float]:
    points = [p for polygon in slot_polygons if polygon for p in polygon]
    points += list(gate_points)
    points += [p for feature in features for p in feature.polygon]
    return plan_bounds(points)


def _features(features) -> list[LotFeatureOut]:
    return [LotFeatureOut(kind=f.kind, label=f.label, polygon=f.polygon) for f in features]


def build_lot_plan(zones, slots, gate_nodes, features) -> LotPlan:
    markers = [m for m in (gate_marker(node) for node in gate_nodes) if m is not None]
    return LotPlan(
        bounds=_bounds([s.map_polygon for s in slots], [m["map_xy"] for m in markers], features),
        zones=[LotPlanZone(id=z.id, label=z.map_label, accepts=z.accepts) for z in zones],
        slots=[
            LotPlanSlot(code=s.code, zone_id=s.zone_id, accepts=s.accepts, map_polygon=s.map_polygon)
            for s in slots
        ],
        gates=[LotPlanGate(**m) for m in markers],
        features=_features(features),
    )


def build_lot_map(zones, slot_outs: list[SlotOut], gate_nodes, features) -> LotMap:
    gates = [
        LotMapGate(**marker, node_id=node.id, online=bool(node.online))
        for node in gate_nodes
        if (marker := gate_marker(node)) is not None
    ]
    return LotMap(
        bounds=_bounds([s.map_polygon for s in slot_outs], [g.map_xy for g in gates], features),
        zones=[
            LotMapZone(id=z.id, label=z.map_label, accepts=z.accepts, name=z.name, node_id=z.node_id)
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
    gate_nodes = (
        await session.execute(select(Node).where(Node.kind == NodeKind.GATE).order_by(Node.id))
    ).scalars().all()
    features = (await session.execute(select(LotFeature).order_by(LotFeature.id))).scalars().all()
    return zones, rows, gate_nodes, features


async def load_lot_plan(session: AsyncSession) -> LotPlan:
    zones, rows, gate_nodes, features = await load(session)
    return build_lot_plan(zones, [slot for slot, _state in rows], gate_nodes, features)
