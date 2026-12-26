#!/usr/bin/env python3
"""Draw the lot plan of Chapter 3 from the platform's own coordinates.

    platform/.venv/Scripts/python.exe Report/measurements/draw_lot.py

Reads scripts/lot_geometry.py and scripts/sensor_geometry.py, writes Report/figures/lot-plan.tex.
Nothing is typed by hand, so the figure cannot drift from the lot the software runs.
"""

import sys

import common

sys.path[:0] = [str(common.REPO / "platform/backend"), str(common.REPO / "platform/shared/sp_schemas")]

from scripts import lot_geometry as lot
from scripts import sensor_geometry as sensors
from sp_schemas import LotFeatureKind, VehicleClass

SCALE = 0.243  # cm on paper for one metre
FILL = {LotFeatureKind.PLAZA: "gray!22", LotFeatureKind.ROAD: "gray!14", LotFeatureKind.AISLE: "gray!8"}


def box(polygon: list, style: str) -> str:
    (x0, z0), _, (x1, z1), _ = polygon
    return rf"\path[{style}] ({x0},{z0}) rectangle ({x1},{z1});"


def main() -> int:
    out = ["% Written by measurements/draw_lot.py from platform/backend/scripts/lot_geometry.py. Do not edit.",
           rf"\begin{{tikzpicture}}[x={SCALE}cm, y={SCALE}cm, font=\scriptsize\sffamily, >=Stealth]"]
    for feature in lot.FEATURES:
        if feature.kind in FILL:
            out.append(box(feature.polygon, f"fill={FILL[feature.kind]}"))
    for zone in lot.ZONES:
        moto = zone.accepts is VehicleClass.MOTORBIKE
        tint = "hcmutcyan!45" if zone.map_label == "M1" else ("hcmutcyan!12" if moto else "orange!18")
        slots = lot.slots_for(zone)
        for slot in slots:
            out.append(box(slot.map_polygon, f"draw=black!70, line width=0.3pt, fill={tint}"))
        xs = [p[0] for s in slots for p in s.map_polygon]
        zs = [p[1] for s in slots for p in s.map_polygon]
        middle = (min(xs) + max(xs)) / 2
        # Labels stand at the finger's outer end, away from the road.
        z, anchor = (max(zs), "south") if min(zs) > 0 else (min(zs), "north")
        out.append(rf"\node[anchor={anchor}, font=\small\sffamily\bfseries] at ({middle},{z}) {{{zone.map_label}}};")
    for rig in sensors.camera_rigs():
        x, _, z = rig.position
        out.append(rf"\fill[red!75!black] ({x},{z}) circle[radius=0.55];")
        fx, _, fz = rig.forward
        if abs(fx) + abs(fz) > 0.01:
            out.append(rf"\draw[red!75!black, ->, line width=0.7pt] ({x},{z}) -- ++({3.2 * fx},{3.2 * fz});")
    lane = next(f.polygon for f in lot.FEATURES if f.kind is LotFeatureKind.LANE)
    path = " -- ".join(f"({x},{z})" for x, z in lane)
    out.append(rf"\draw[hcmutblue, line width=1.1pt, ->, dashed] {path};")
    out.append(r"\node[hcmutblue, fill=gray!14, inner sep=1.5pt] at (20,3) {central road, one way};")
    for gate in lot.GATES:
        x0, x1 = gate.lane_x
        moto = gate.accepts is VehicleClass.MOTORBIKE
        entry = gate.direction.value == "entry"
        out.append(rf"\draw[line width=2pt, {'green!50!black' if entry else 'red!70!black'}] "
                   rf"({x0 + 0.4},{lot.BARRIER_Z}) -- ({x1 - 0.4},{lot.BARRIER_Z});")
        out.append(rf"\node[anchor=south, align=center, font=\tiny\sffamily, inner sep=1pt] at "
                   rf"({(x0 + x1) / 2},{lot.BARRIER_Z + 0.35}) {{{'moto' if moto else 'car'}\\{'in' if entry else 'out'}}};")
    x0, z0, x1, z1 = lot.site_bounds()
    out += [
        r"\node[anchor=north west, align=left, font=\scriptsize\sffamily] at (6,31.8) {%",
        r"  \tikz[baseline=-0.6ex]\fill[red!75!black] (0,0) circle[radius=0.12cm];~zone camera\\[1pt]",
        r"  \tikz[baseline=-0.6ex]\draw[line width=2pt, green!50!black] (0,0) -- (0.5,0);~entry barrier\quad",
        r"  \tikz[baseline=-0.6ex]\draw[line width=2pt, red!70!black] (0,0) -- (0.5,0);~exit barrier\\[1pt]",
        r"  one ultrasonic sensor hangs over every bay (not drawn)};",
        rf"\draw[|-|, line width=0.5pt] (0,{z0 - 3.4}) -- node[below, font=\tiny\sffamily] {{10 m}} (10,{z0 - 3.4});",
        r"\draw[->, line width=0.8pt] (30,20) -- node[right, font=\tiny\sffamily] {N} (30,24);",
        r"\end{tikzpicture}"]
    path = common.HERE.parent / "figures" / "lot-plan.tex"
    path.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {path.name}: site {x0}..{x1} by {z0}..{z1} m")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
