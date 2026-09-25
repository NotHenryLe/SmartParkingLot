/**
 * The lot plan's derived layout - spec 2026-09-19 sections 3.2 to 3.4.
 *
 * Pure functions over the plan payload, kept out of lot-plan.tsx so they can be
 * unit-tested without React (tests/lot-plan-geometry.test.ts, run with
 * `node --test`). Like the component, they hold no coordinate of their own:
 * every position comes from the payload, and the constants are drawing sizes
 * in metres.
 *
 * Only type imports: `node --test` strips them, so this module needs nothing
 * at run time.
 */

import type { Bounds, LotFeature, LotPlanGate, Point, VehicleClass } from "@/lib/types";

/** The margin around the drawing, in metres. */
export const MARGIN_M = 1.5;
/**
 * Two-line labels, in units of the label's own font size: the spacing between
 * baselines, the room kept under the bottom line for descenders ("y", "/"),
 * and the room kept over the top line for Vietnamese diacritics.
 */
export const LINE_EM = 1.05;
export const DESCENT_EM = 0.25;
export const ASCENT_EM = 0.8;
/** The gap a label keeps from the bays, the barrier or the drawing's edge. */
export const LABEL_CLEAR_M = 0.3;
/** Radius of the round cap drawn at one end of each barrier. */
export const GATE_CAP_M = 0.45;
/**
 * Two gates' two-line labels are crowded when their barriers stand on one line
 * closer than this many label-font sizes apart, as a plaza's two lanes do:
 * their widest lines would touch, or read across as one phrase.
 */
export const CROWDED_EM = 4;

/** Lane markings (section 3.2). */
export const LANE_DASH_M = 1.6;
export const LANE_GAP_M = 1.4;
export const LANE_LINE_M = 0.18;
export const ARROW_SPACING_M = 8;
export const ARROW_CORNER_CLEAR_M = 3;
export const ARROW_LANE_OFFSET_M = 1.5;
export const ARROW_SIZE_M = 1.4;
export const ARROW_STROKE_M = 0.3;

/** Gate pictograms (section 3.4). */
export const PICTOGRAM_WIDTH_M = 2.6;
export const PICTOGRAM_OFFSET_M = 1.55;

/** An axis-aligned box, in metres. */
export interface Box {
  minX: number;
  maxX: number;
  minZ: number;
  maxZ: number;
}

export function boxOf(points: Point[]): Box {
  const xs = points.map((point) => point[0]);
  const zs = points.map((point) => point[1]);
  return { minX: Math.min(...xs), maxX: Math.max(...xs), minZ: Math.min(...zs), maxZ: Math.max(...zs) };
}

/** The kinds the plan fills as areas. A lane is drawn as markings instead. */
export type AreaKind = "plaza" | "road" | "aisle";
export type AreaFeature = LotFeature & { kind: AreaKind };
const AREA_KINDS: readonly string[] = ["plaza", "road", "aisle"];

/**
 * A feature the plan fills (spec 2026-09-19 section 3.1). Any other kind - the
 * lane, or one a newer backend adds - is skipped, not drawn black.
 */
export function isArea(feature: LotFeature): feature is AreaFeature {
  return AREA_KINDS.includes(feature.kind);
}

export type Side = "above" | "below";

/**
 * The side of a zone its label stands on (section 3.3): the side farther from
 * a road. Only roads that overlap the zone's x-range count, and a shared
 * boundary point is not overlap. With no road on either side, or a tie, the
 * label stays above, where it always stood.
 */
export function zoneLabelSide(zone: Box, roads: Box[]): Side {
  let above = Number.POSITIVE_INFINITY;
  let below = Number.POSITIVE_INFINITY;
  for (const road of roads) {
    if (road.maxX <= zone.minX || road.minX >= zone.maxX) continue;
    if (road.minZ >= zone.maxZ) above = Math.min(above, road.minZ - zone.maxZ);
    if (road.maxZ <= zone.minZ) below = Math.min(below, zone.minZ - road.maxZ);
  }
  return above < below ? "below" : "above";
}

/**
 * The baseline of a zone label's last line, in metres (z), for a label of
 * `lines` lines set at `font` metres. Earlier lines stand LINE_EM above the one
 * after them. Above the bays, the last line's descent clears them by
 * LABEL_CLEAR_M; below them, the first line's top does.
 */
export function zoneLabelBaseline(side: Side, zone: Box, lines: number, font: number): number {
  if (side === "above") return zone.maxZ + LABEL_CLEAR_M + DESCENT_EM * font;
  return zone.minZ - LABEL_CLEAR_M - ((lines - 1) * LINE_EM + ASCENT_EM) * font;
}

/** The top of a label's first line, from its last line's baseline. */
export function labelTop(baseline: number, lines: number, font: number): number {
  return baseline + ((lines - 1) * LINE_EM + ASCENT_EM) * font;
}

/** The bottom of a label's last line, below its baseline. */
export function labelBottom(baseline: number, font: number): number {
  return baseline - DESCENT_EM * font;
}

/**
 * How far the drawing grows past its top margin so the highest label, and its
 * clearance, fit inside it (0 when they already fit).
 */
export function extraTop(highest: number, maxZ: number): number {
  return Math.max(0, highest + LABEL_CLEAR_M - (maxZ + MARGIN_M));
}

/** The same at the bottom, for the lowest label. */
export function extraBottom(lowest: number, minZ: number): number {
  return Math.max(0, minZ - MARGIN_M - (lowest - LABEL_CLEAR_M));
}

/**
 * The last-line baseline of each gate's two-line label, in metres: clear of the
 * barrier's cap, with room for descenders. In each crowded pair of gates, the
 * label whose last line is shorter is raised by one line (the second of a tie),
 * so the pair shares at most one baseline, and on it a short line stands
 * beside a short line.
 */
export function gateLabelBaselines(
  gates: Array<Pick<LotPlanGate, "map_xy">>,
  captions: string[][],
  font: number,
): number[] {
  const baselines = gates.map((gate) => gate.map_xy[1] + GATE_CAP_M + LABEL_CLEAR_M + DESCENT_EM * font);
  const lastLineLength = (index: number) => captions[index].at(-1)?.length ?? 0;
  const byX = gates.map((_, index) => index).sort((a, b) => gates[a].map_xy[0] - gates[b].map_xy[0]);
  for (let k = 0; k + 1 < byX.length; k += 1) {
    const [a, b] = [byX[k], byX[k + 1]];
    const sameLine = Math.abs(gates[a].map_xy[1] - gates[b].map_xy[1]) < 1e-6;
    if (!sameLine || gates[b].map_xy[0] - gates[a].map_xy[0] >= CROWDED_EM * font) continue;
    baselines[lastLineLength(a) < lastLineLength(b) ? a : b] += LINE_EM * font;
    k += 1; // a gate belongs to one pair at most
  }
  return baselines;
}

export interface GateCaption {
  /** Vietnamese first, English second (doc 06 section 8.2). */
  lines: string[];
  /** The class drawn as a pictogram, or null for a gate with a caption only. */
  pictogram: VehicleClass | null;
}

const DIRECTION_WORDS: Record<"entry" | "exit", [string, string]> = {
  entry: ["Vào", "In"],
  exit: ["Ra", "Out"],
};

/**
 * A gate's caption (section 3.4): its direction in both languages, and its
 * class as a pictogram. A gate missing either field keeps its stored label,
 * split at " · ", with no pictogram.
 */
export function gateCaption(gate: Pick<LotPlanGate, "label" | "direction" | "accepts">): GateCaption {
  if (gate.direction && gate.accepts) {
    return { lines: [...DIRECTION_WORDS[gate.direction]], pictogram: gate.accepts };
  }
  return { lines: gate.label.split(" · "), pictogram: null };
}

/**
 * Where a gate's pictogram stands (section 3.4): PICTOGRAM_OFFSET_M from the
 * barrier, on the lot's side of it, the side facing the middle of the plan.
 */
export function pictogramCentre(barrier: Point, bounds: Bounds): Point {
  const [x, z] = barrier;
  const middleZ = (bounds[1] + bounds[3]) / 2;
  return [x, z > middleZ ? z - PICTOGRAM_OFFSET_M : z + PICTOGRAM_OFFSET_M];
}

/** One direction arrow: its centre, and a unit vector along the traffic. */
export interface Chevron {
  x: number;
  z: number;
  dx: number;
  dz: number;
}

/**
 * The direction arrows along a lane path (section 3.2). On each segment, as
 * many positions as fit about ARROW_SPACING_M apart, spread evenly between
 * ARROW_CORNER_CLEAR_M from its start and from its end; at each position, one
 * chevron per lane, ARROW_LANE_OFFSET_M either side of the centre line. A
 * segment too short for its clearances gets none.
 */
export function laneChevrons(path: Point[]): Chevron[] {
  const chevrons: Chevron[] = [];
  for (let i = 0; i + 1 < path.length; i += 1) {
    const [x0, z0] = path[i];
    const [x1, z1] = path[i + 1];
    const length = Math.hypot(x1 - x0, z1 - z0);
    const usable = length - 2 * ARROW_CORNER_CLEAR_M;
    if (usable < 0) continue;
    const dx = (x1 - x0) / length;
    const dz = (z1 - z0) / length;
    const count = Math.floor(usable / ARROW_SPACING_M) + 1;
    for (let k = 0; k < count; k += 1) {
      const along = ARROW_CORNER_CLEAR_M + (count === 1 ? usable / 2 : (usable * k) / (count - 1));
      for (const side of [-1, 1]) {
        chevrons.push({
          x: x0 + dx * along - dz * ARROW_LANE_OFFSET_M * side,
          z: z0 + dz * along + dx * ARROW_LANE_OFFSET_M * side,
          dx,
          dz,
        });
      }
    }
  }
  return chevrons;
}

/** A chevron's three points, the tip in the middle, `size` metres long. */
export function chevronPoints(chevron: Chevron, size: number): Point[] {
  const { x, z, dx, dz } = chevron;
  const half = size / 2;
  const wing = size * 0.55;
  return [
    [x - dx * half - dz * wing, z - dz * half + dx * wing],
    [x + dx * half, z + dz * half],
    [x - dx * half + dz * wing, z - dz * half - dx * wing],
  ];
}
