"use client";

/**
 * The lot plan - spec 2026-09-15 section 4.1, redesigned by spec 2026-09-19
 * section 3.
 *
 * One SVG in lot-plan metres, north up: SVG x = x, SVG y = -z. Every position
 * comes from the API, which reads what the seed copied from lot_geometry.py;
 * this component knows no coordinate of its own. What it derives from those
 * positions (which side a label goes, where the arrows stand, what a gate
 * reads) lives in lot-plan-geometry.ts, where it is unit-tested.
 *
 * Bays are labelled by zone, with the zone's free count ("M2 · 7/10"), because
 * a 1.0 m x 2.2 m motorbike bay is too small to carry a readable code
 * (decision D7). A bay's code is in its SVG <title>, so hovering shows it.
 * Each zone's label stands at its outer end, away from the road, so no label
 * covers a road or its markings.
 *
 * Labels are sized in metres as well, so they scale with the drawing. The
 * board enlarges them with labelScale for reading at kiosk distance. A scaled
 * label is set on two lines: a zone over its free count, a gate's direction in
 * Vietnamese over English. Even so, the two lanes of a plaza sit too close for
 * their labels to share baselines, so one of the pair is raised by a line
 * (gateLabelBaselines).
 */

import { type FocusEvent, type KeyboardEvent, useId, useMemo, useState } from "react";

import type { LotFeature, LotGeometry, Point, SlotState, VehicleClass } from "@/lib/types";

import {
  ARROW_SIZE_M,
  ARROW_STROKE_M,
  GATE_CAP_M,
  LANE_DASH_M,
  LANE_GAP_M,
  LANE_LINE_M,
  LINE_EM,
  MARGIN_M,
  PICTOGRAM_WIDTH_M,
  boxOf,
  chevronPoints,
  extraBottom,
  extraTop,
  gateCaption,
  gateLabelBaselines,
  labelBottom,
  labelTop,
  laneChevrons,
  pictogramCentre,
  zoneLabelBaseline,
  zoneLabelSide,
} from "./lot-plan-geometry";

/** Label font sizes at labelScale 1 (the /admin sizes), in metres. */
const ZONE_LABEL_M = 1.1;
const GATE_LABEL_M = 0.9;
/** Half a barrier arm's length, and how far an unscaled gate label stands above it. */
const ARM_M = 2;
const GATE_LABEL_RISE_M = 0.9;
/** The width of the amber disagreement outline and of the focus outline. */
const OUTLINE_M = 0.22;
const DISAGREE_COLOUR = "#F59E0B";
/** Keyboard focus is sky blue, never the amber that marks a disagreement (section 3.5). */
const FOCUS_COLOUR = "#0EA5E9";
/** Plazas and roads are outlined in their own fill, so shared edges show no seam. */
const SEAM_M = 0.06;

type AreaKind = "plaza" | "road" | "aisle";
type AreaFeature = LotFeature & { kind: AreaKind };
const AREA_KINDS: readonly string[] = ["plaza", "road", "aisle"];

/** A feature the component can fill. Any other kind is skipped, not drawn black. */
function isArea(feature: LotFeature): feature is AreaFeature {
  return AREA_KINDS.includes(feature.kind);
}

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
    laneLine: "#64748B",
    laneArrow: "#64748B",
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
    laneLine: "#CBD5E1",
    laneArrow: "#94A3B8",
  },
} as const;

export interface LotPlanProps {
  plan: LotGeometry;
  /** Shown state per slot code. A code with no entry is drawn as unknown. */
  states: Record<string, SlotState>;
  /** Slot codes to outline in amber: the admin's "Both" disagreements. */
  highlight?: ReadonlySet<string>;
  /** When given, bays are clickable and keyboard-operable, and report their code. */
  onSelect?: (code: string) => void;
  theme?: "light" | "dark";
  /**
   * Multiplies every label's size; 1, the default, is what /admin draws.
   * Above 1 each label is set on two lines (see the module comment), and the
   * drawing grows at the top and bottom until the labels fit inside it.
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

/** A side-view car or motorbike (section 3.4), drawn in a unit box and scaled
 *  to PICTOGRAM_WIDTH_M, centred at (x, z). */
function Pictogram({ kind, x, z, colour }: { kind: VehicleClass; x: number; z: number; colour: string }) {
  return (
    <g
      data-role="gate-pictogram"
      transform={`translate(${x} ${-z}) scale(${PICTOGRAM_WIDTH_M})`}
      fill="none"
      stroke={colour}
      strokeWidth={0.09}
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {kind === "car" ? (
        <>
          <path d="M-0.48 0.12 L-0.48 -0.05 L-0.3 -0.08 L-0.16 -0.26 L0.18 -0.26 L0.32 -0.08 L0.48 -0.04 L0.48 0.12 Z" />
          <circle cx={-0.26} cy={0.14} r={0.1} fill={colour} />
          <circle cx={0.26} cy={0.14} r={0.1} fill={colour} />
        </>
      ) : (
        <>
          <circle cx={-0.3} cy={0.12} r={0.16} />
          <circle cx={0.3} cy={0.12} r={0.16} />
          <path d="M-0.3 0.12 L-0.05 -0.02 L0.18 -0.02 L0.3 0.12 M0.18 -0.02 L0.1 -0.24 L0.22 -0.26 M-0.2 -0.1 L0.02 -0.1" />
        </>
      )}
    </g>
  );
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
  const [focused, setFocused] = useState<string | null>(null);
  const stacked = labelScale > 1;
  const zoneFont = ZONE_LABEL_M * labelScale;
  const gateFont = GATE_LABEL_M * labelScale;
  const [minX, minZ, maxX, maxZ] = plan.bounds;

  const areas = plan.features.filter(isArea);
  const lanes = plan.features.filter((feature) => feature.kind === "lane");
  const captions = useMemo(() => plan.gates.map((gate) => gateCaption(gate)), [plan.gates]);
  const gateBaselines = stacked
    ? gateLabelBaselines(plan.gates, captions.map((caption) => caption.lines), gateFont)
    : [];

  // One label per zone, at its outer end: the side away from the nearest road.
  const zoneLabels = useMemo(() => {
    const roads = plan.features
      .filter((feature) => feature.kind === "road")
      .map((feature) => boxOf(feature.polygon));
    return plan.zones.flatMap((zone) => {
      const polygons = plan.slots
        .filter((slot) => slot.zone_id === zone.id && slot.map_polygon)
        .map((slot) => slot.map_polygon as Point[]);
      if (polygons.length === 0) return [];
      const box = boxOf(polygons.flat());
      const codes = plan.slots.filter((slot) => slot.zone_id === zone.id).map((slot) => slot.code);
      const free = codes.filter((code) => states[code] === "free").length;
      const lines = [`${zone.label ?? zone.id}`, `${free}/${codes.length}`];
      const side = zoneLabelSide(box, roads);
      const baseline = zoneLabelBaseline(side, box, stacked ? lines.length : 1, zoneFont);
      return [{ id: zone.id, lines, x: (box.minX + box.maxX) / 2, baseline }];
    });
  }, [plan.features, plan.zones, plan.slots, states, stacked, zoneFont]);

  // The drawing grows past its margins until the gate labels (top) and the zone
  // labels (bottom) fit inside it.
  const top =
    stacked && plan.gates.length > 0
      ? extraTop(
          Math.max(
            ...plan.gates.map((_, index) =>
              labelTop(gateBaselines[index], captions[index].lines.length, gateFont),
            ),
          ),
          maxZ,
        )
      : 0;
  const bottom =
    zoneLabels.length > 0
      ? extraBottom(Math.min(...zoneLabels.map((label) => labelBottom(label.baseline, zoneFont))), minZ)
      : 0;
  const viewBox = [
    minX - MARGIN_M,
    -(maxZ + MARGIN_M + top),
    maxX - minX + 2 * MARGIN_M,
    maxZ - minZ + 2 * MARGIN_M + top + bottom,
  ].join(" ");

  const fill = (code: string) => {
    const state = states[code] ?? "unknown";
    if (state === "free") return colours.free;
    if (state === "occupied") return colours.occupied;
    return `url(#${hatchId})`;
  };
  const focusedPolygon = focused
    ? (plan.slots.find((slot) => slot.code === focused)?.map_polygon ?? null)
    : null;

  return (
    <svg
      viewBox={viewBox}
      className={className}
      role={onSelect ? "group" : "img"}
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

      {/* Layers, bottom to top (spec 2026-09-19 section 3.1): areas, lane
          markings, bays, gates, zone labels. */}
      {areas.map((feature, index) => {
        const colour = colours[feature.kind];
        const seam = feature.kind === "aisle" ? undefined : colour;
        return (
          <polygon
            key={`area-${index}`}
            data-kind={feature.kind}
            points={toPoints(feature.polygon)}
            fill={colour}
            stroke={seam}
            strokeWidth={seam ? SEAM_M : undefined}
          >
            {feature.label && <title>{feature.label}</title>}
          </polygon>
        );
      })}

      {lanes.map((lane, index) => (
        <g key={`lane-${index}`}>
          {lane.label && <title>{lane.label}</title>}
          <polyline
            data-role="lane-line"
            points={toPoints(lane.polygon)}
            fill="none"
            stroke={colours.laneLine}
            strokeWidth={LANE_LINE_M}
            strokeDasharray={`${LANE_DASH_M} ${LANE_GAP_M}`}
            strokeLinejoin="round"
          />
          {laneChevrons(lane.polygon).map((chevron, k) => (
            <polyline
              key={k}
              data-role="lane-arrow"
              points={toPoints(chevronPoints(chevron, ARROW_SIZE_M))}
              fill="none"
              stroke={colours.laneArrow}
              strokeWidth={ARROW_STROKE_M}
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          ))}
        </g>
      ))}

      {plan.slots.map((slot) => {
        if (!slot.map_polygon) return null;
        const state = states[slot.code] ?? "unknown";
        const flagged = highlight?.has(slot.code) ?? false;
        const select = onSelect ? () => onSelect(slot.code) : undefined;
        // Section 3.5: on /admin each bay is a keyboard-operable button. The
        // board passes no onSelect, so nothing on it is focusable.
        const keyboard = select
          ? {
              role: "button",
              tabIndex: 0,
              "aria-label": `${slot.code}, ${state}`,
              onKeyDown: (event: KeyboardEvent<SVGPolygonElement>) => {
                if (event.key === "Enter" || event.key === " ") {
                  event.preventDefault();
                  select();
                }
              },
              // Section 3.5's ring is for keyboard users: a click also focuses the
              // bay, but must not leave a ring behind while the drawer is open.
              onFocus: (event: FocusEvent<SVGPolygonElement>) => {
                if (event.currentTarget.matches(":focus-visible")) setFocused(slot.code);
              },
              onBlur: () => setFocused((current) => (current === slot.code ? null : current)),
              style: { outline: "none" },
            }
          : {};
        return (
          <polygon
            key={slot.code}
            points={toPoints(slot.map_polygon)}
            fill={fill(slot.code)}
            stroke={flagged ? DISAGREE_COLOUR : colours.stroke}
            strokeWidth={flagged ? OUTLINE_M : 0.05}
            onClick={select}
            className={select ? "cursor-pointer" : undefined}
            {...keyboard}
          >
            <title>{`${slot.code} · ${state}`}</title>
          </polygon>
        );
      })}

      {/* The focus outline is drawn over every bay, so no neighbour hides it. */}
      {focusedPolygon && (
        <polygon
          points={toPoints(focusedPolygon)}
          fill="none"
          stroke={FOCUS_COLOUR}
          strokeWidth={OUTLINE_M}
          pointerEvents="none"
        />
      )}

      {plan.gates.map((gate, index) => {
        const [x, z] = gate.map_xy;
        const caption = captions[index];
        const [px, pz] = pictogramCentre(gate.map_xy, plan.bounds);
        return (
          <g key={index}>
            <title>{gate.label}</title>
            <line x1={x - ARM_M} y1={-z} x2={x + ARM_M} y2={-z} stroke={colours.gate} strokeWidth={0.35} strokeLinecap="round" />
            <circle cx={x - ARM_M} cy={-z} r={GATE_CAP_M} fill={colours.gate} />
            <text
              data-role="gate-label"
              x={x}
              y={stacked ? undefined : -(z + GATE_LABEL_RISE_M)}
              textAnchor="middle"
              fontSize={gateFont}
              fill={colours.gate}
            >
              {stacked ? stackedLines(caption.lines, x, gateBaselines[index], gateFont) : caption.lines.join(" · ")}
            </text>
            {caption.pictogram && <Pictogram kind={caption.pictogram} x={px} z={pz} colour={colours.gate} />}
          </g>
        );
      })}

      {zoneLabels.map((label) => (
        <text
          key={`zone-${label.id}`}
          data-role="zone-label"
          x={label.x}
          y={stacked ? undefined : -label.baseline}
          textAnchor="middle"
          fontSize={zoneFont}
          fontWeight={700}
          fill={colours.label}
        >
          {stacked ? stackedLines(label.lines, label.x, label.baseline, zoneFont) : label.lines.join(" · ")}
        </text>
      ))}
    </svg>
  );
}
