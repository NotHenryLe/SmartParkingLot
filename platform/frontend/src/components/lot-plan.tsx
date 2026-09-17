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
 *
 * Labels are sized in metres as well, so they scale with the drawing. The
 * board enlarges them with labelScale for reading at kiosk distance. A scaled
 * label is set on two lines, split at its " · " (finger over free count,
 * direction over vehicle class): on one line it would run into the next
 * finger's label 8.4 m away, or the next lane's 5.5 m away. Even on two lines
 * the two lanes of a plaza sit too close for their labels to share baselines,
 * so one of the pair is raised by a line (gateLabelBaselines).
 */

import { useId, useMemo } from "react";

import type { LotGeometry, Point, SlotState } from "@/lib/types";

const MARGIN_M = 1.5;
/** Label font sizes at labelScale 1 (the /admin sizes), in metres. */
const ZONE_LABEL_M = 1.1;
const GATE_LABEL_M = 0.9;
/** Radius of the round cap drawn at one end of each barrier. */
const GATE_CAP_M = 0.45;
/**
 * Two-line labels, in units of the label's own font size: the spacing between
 * baselines, the room kept under the bottom line for descenders ("y", "/"),
 * and the room kept over the top line for Vietnamese diacritics.
 */
const LINE_EM = 1.05;
const DESCENT_EM = 0.25;
const ASCENT_EM = 0.8;
/** The gap a two-line label keeps from the bays, the barrier or the plan's edge. */
const LABEL_CLEAR_M = 0.3;
/**
 * Two gates' two-line labels are crowded when their barriers stand on one line
 * closer than this many label-font sizes apart, as a plaza's two lanes do:
 * their widest lines would touch, or read across as one phrase.
 */
const CROWDED_EM = 4;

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
  /**
   * Multiplies every label's size; 1, the default, is what /admin draws.
   * Above 1 each label is set on two lines (see the module comment) and the
   * top margin grows until the gate labels, which stand above their barriers
   * near the top of the plan, fit inside the drawing.
   */
  labelScale?: number;
  className?: string;
}

function toPoints(polygon: Point[]): string {
  return polygon.map(([x, z]) => `${x},${-z}`).join(" ");
}

/** A two-line label's lines as tspans: the last line's baseline at `baselineZ`
 *  metres, each earlier line LINE_EM above the one after it. */
function stackedLines(lines: string[], x: number, baselineZ: number, fontSize: number) {
  return lines.map((line, index) => (
    <tspan key={index} x={x} y={-(baselineZ + (lines.length - 1 - index) * LINE_EM * fontSize)}>
      {line}
    </tspan>
  ));
}

/**
 * The last-line baseline of each gate's two-line label, in metres: clear of the
 * barrier's cap, with room for descenders. In each crowded pair of gates, the
 * label whose last line is shorter is raised by one line, so the pair shares
 * at most one baseline, and on it a short line stands beside a short line.
 */
function gateLabelBaselines(gates: LotGeometry["gates"], fontSize: number): number[] {
  const baselines = gates.map(
    (gate) => gate.map_xy[1] + GATE_CAP_M + LABEL_CLEAR_M + DESCENT_EM * fontSize,
  );
  const lastLineLength = (index: number) => gates[index].label.split(" · ").at(-1)?.length ?? 0;
  const byX = gates.map((_, index) => index).sort((a, b) => gates[a].map_xy[0] - gates[b].map_xy[0]);
  for (let k = 0; k + 1 < byX.length; k += 1) {
    const [a, b] = [byX[k], byX[k + 1]];
    const sameLine = Math.abs(gates[a].map_xy[1] - gates[b].map_xy[1]) < 1e-6;
    if (!sameLine || gates[b].map_xy[0] - gates[a].map_xy[0] >= CROWDED_EM * fontSize) continue;
    baselines[lastLineLength(a) < lastLineLength(b) ? a : b] += LINE_EM * fontSize;
    k += 1; // a gate belongs to one pair at most
  }
  return baselines;
}

export function LotPlan({
  plan,
  states,
  highlight,
  onSelect,
  theme = "light",
  labelScale = 1,
  className,
}: LotPlanProps) {
  const colours = PALETTE[theme];
  // useId() returns ":r0:"-style ids; a colon is not valid inside url(#...).
  const hatchId = `lotplan-hatch-${useId().replace(/:/g, "")}`;
  const stacked = labelScale > 1;
  const zoneFont = ZONE_LABEL_M * labelScale;
  const gateFont = GATE_LABEL_M * labelScale;
  const [minX, minZ, maxX, maxZ] = plan.bounds;
  const gateBaselines = stacked ? gateLabelBaselines(plan.gates, gateFont) : [];
  // How far the tallest two-line gate label would reach past the top margin.
  const extraTop = stacked
    ? Math.max(
        0,
        ...plan.gates.map((gate, index) => {
          const lines = gate.label.split(" · ").length;
          const labelTop = gateBaselines[index] + ((lines - 1) * LINE_EM + ASCENT_EM) * gateFont;
          return labelTop + LABEL_CLEAR_M - (maxZ + MARGIN_M);
        }),
      )
    : 0;
  const viewBox = [
    minX - MARGIN_M,
    -(maxZ + MARGIN_M + extraTop),
    maxX - minX + 2 * MARGIN_M,
    maxZ - minZ + 2 * MARGIN_M + extraTop,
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
            lines: [`${zone.label ?? zone.id}`, `${free}/${codes.length}`],
            x: (Math.min(...xs) + Math.max(...xs)) / 2,
            /** The northern edge of the zone's bays. */
            top: Math.max(...zs),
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

      {plan.gates.map((gate, index) => {
        const [x, z] = gate.map_xy;
        return (
          <g key={gate.label}>
            <line x1={x - 2} y1={-z} x2={x + 2} y2={-z} stroke={colours.gate} strokeWidth={0.35} strokeLinecap="round" />
            <circle cx={x - 2} cy={-z} r={GATE_CAP_M} fill={colours.gate} />
            <text
              x={x}
              y={stacked ? undefined : -z - 0.9}
              textAnchor="middle"
              fontSize={gateFont}
              fill={colours.gate}
            >
              {stacked ? stackedLines(gate.label.split(" · "), x, gateBaselines[index], gateFont) : gate.label}
            </text>
          </g>
        );
      })}

      {zoneLabels.map((label) => (
        <text
          key={`zone-${label.id}`}
          x={label.x}
          y={stacked ? undefined : -(label.top + 1.2)}
          textAnchor="middle"
          fontSize={zoneFont}
          fontWeight={700}
          fill={colours.label}
        >
          {stacked
            ? stackedLines(label.lines, label.x, label.top + LABEL_CLEAR_M + DESCENT_EM * zoneFont, zoneFont)
            : label.lines.join(" · ")}
        </text>
      ))}
    </svg>
  );
}
