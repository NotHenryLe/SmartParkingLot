"use client";

/**
 * The lot plan - spec 2026-09-15 section 4.1.
 *
 * One SVG in lot-plan metres, north up: SVG x = x, SVG y = -z. Every position
 * comes from the API, which reads what the seed copied from lot_geometry.py;
 * this component knows no coordinate of its own.
 *
 * Bays are labelled by finger, with the finger's free count ("M2 · 7/10"),
 * because a 1.0 m x 2.2 m motorbike bay is too small to carry a readable code
 * (decision D7). A bay's code is in its SVG <title>, so hovering shows it.
 */

import { useId, useMemo } from "react";

import type { LotGeometry, Point, SlotState } from "@/lib/types";

const MARGIN_M = 1.5;

const PALETTE = {
  light: {
    background: "#F8FAFC",
    plaza: "#E2E8F0",
    road: "#E2E8F0",
    aisle: "#F1F5F9",
    free: "rgba(34,197,94,0.45)",
    occupied: "rgba(239,68,68,0.5)",
    hatchBack: "#E2E8F0",
    hatchLine: "#94A3B8",
    stroke: "rgba(100,116,139,0.6)",
    label: "#0F172A",
    gate: "#B45309",
  },
  dark: {
    background: "#0A0E14",
    plaza: "#1E293B",
    road: "#1F2937",
    aisle: "#111827",
    free: "#16A34A",
    occupied: "#DC2626",
    hatchBack: "#1F2937",
    hatchLine: "#64748B",
    stroke: "rgba(2,6,23,0.9)",
    label: "#E5E7EB",
    gate: "#FBBF24",
  },
} as const;

export interface LotPlanProps {
  plan: LotGeometry;
  /** Shown state per slot code. A code with no entry is drawn as unknown. */
  states: Record<string, SlotState>;
  /** Slot codes to outline in amber: the admin's "Both" disagreements. */
  highlight?: ReadonlySet<string>;
  /** When given, bays are clickable and report their code. */
  onSelect?: (code: string) => void;
  theme?: "light" | "dark";
  className?: string;
}

function toPoints(polygon: Point[]): string {
  return polygon.map(([x, z]) => `${x},${-z}`).join(" ");
}

export function LotPlan({
  plan,
  states,
  highlight,
  onSelect,
  theme = "light",
  className,
}: LotPlanProps) {
  const colours = PALETTE[theme];
  // useId() returns ":r0:"-style ids; a colon is not valid inside url(#...).
  const hatchId = `lotplan-hatch-${useId().replace(/:/g, "")}`;
  const [minX, minZ, maxX, maxZ] = plan.bounds;
  const viewBox = [
    minX - MARGIN_M,
    -(maxZ + MARGIN_M),
    maxX - minX + 2 * MARGIN_M,
    maxZ - minZ + 2 * MARGIN_M,
  ].join(" ");

  // One label per zone, just north of its bays: on the central road for the
  // fingers south of it and for the car rows, in open ground above M4 and M5.
  const zoneLabels = useMemo(
    () =>
      plan.zones.flatMap((zone) => {
        const polygons = plan.slots
          .filter((slot) => slot.zone_id === zone.id && slot.map_polygon)
          .map((slot) => slot.map_polygon as Point[]);
        if (polygons.length === 0) return [];
        const xs = polygons.flat().map((p) => p[0]);
        const zs = polygons.flat().map((p) => p[1]);
        const codes = plan.slots.filter((slot) => slot.zone_id === zone.id).map((slot) => slot.code);
        const free = codes.filter((code) => states[code] === "free").length;
        return [
          {
            id: zone.id,
            text: `${zone.label ?? zone.id} · ${free}/${codes.length}`,
            x: (Math.min(...xs) + Math.max(...xs)) / 2,
            z: Math.max(...zs) + 1.2,
          },
        ];
      }),
    [plan.zones, plan.slots, states],
  );

  const fill = (code: string) => {
    const state = states[code] ?? "unknown";
    if (state === "free") return colours.free;
    if (state === "occupied") return colours.occupied;
    return `url(#${hatchId})`;
  };

  return (
    <svg
      viewBox={viewBox}
      className={className}
      role="img"
      aria-label="Parking lot plan"
      preserveAspectRatio="xMidYMid meet"
      style={{ backgroundColor: colours.background }}
    >
      <defs>
        <pattern
          id={hatchId}
          width="0.6"
          height="0.6"
          patternTransform="rotate(45)"
          patternUnits="userSpaceOnUse"
        >
          <rect width="0.6" height="0.6" fill={colours.hatchBack} />
          <line x1="0" y1="0" x2="0" y2="0.6" stroke={colours.hatchLine} strokeWidth="0.25" />
        </pattern>
      </defs>

      {/* Layers, bottom to top (spec section 4.1): features, bays, gates, zone labels. */}
      {plan.features.map((feature, index) => (
        <polygon key={`feature-${index}`} points={toPoints(feature.polygon)} fill={colours[feature.kind]}>
          {feature.label && <title>{feature.label}</title>}
        </polygon>
      ))}

      {plan.slots.map((slot) =>
        slot.map_polygon ? (
          <polygon
            key={slot.code}
            points={toPoints(slot.map_polygon)}
            fill={fill(slot.code)}
            stroke={highlight?.has(slot.code) ? "#F59E0B" : colours.stroke}
            strokeWidth={highlight?.has(slot.code) ? 0.22 : 0.05}
            onClick={onSelect ? () => onSelect(slot.code) : undefined}
            className={onSelect ? "cursor-pointer" : undefined}
          >
            <title>{`${slot.code} · ${states[slot.code] ?? "unknown"}`}</title>
          </polygon>
        ) : null,
      )}

      {plan.gates.map((gate) => {
        const [x, z] = gate.map_xy;
        return (
          <g key={gate.label}>
            <line x1={x - 2} y1={-z} x2={x + 2} y2={-z} stroke={colours.gate} strokeWidth={0.35} strokeLinecap="round" />
            <circle cx={x - 2} cy={-z} r={0.45} fill={colours.gate} />
            <text x={x} y={-z - 0.9} textAnchor="middle" fontSize={0.9} fill={colours.gate}>
              {gate.label}
            </text>
          </g>
        );
      })}

      {zoneLabels.map((label) => (
        <text
          key={`zone-${label.id}`}
          x={label.x}
          y={-label.z}
          textAnchor="middle"
          fontSize={1.1}
          fontWeight={700}
          fill={colours.label}
        >
          {label.text}
        </text>
      ))}
    </svg>
  );
}
