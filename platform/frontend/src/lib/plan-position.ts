/**
 * The Zones page's "Plan position" form - spec 2026-10-01 section 7.
 *
 * A bay on the lot plan is four [x, z] corners in metres: x grows east, z grows
 * north. The form has four rows of x and z inputs; these helpers turn them into
 * the polygon the API takes and back, and fit the small preview. The API checks
 * that the corners lie inside the lot; this only checks that they are numbers.
 * Pure, so tests/plan-position.test.ts runs it under Node's own test runner.
 */

import type { Point } from "@/lib/types";

/** One corner as the user typed it. */
export interface PositionRow {
  x: string;
  z: string;
}

export type ParsedPosition = { ok: true; polygon: Point[] } | { ok: false; error: string };

/** A bay's corners, as the API requires. */
export const CORNERS = 4;

/** The form's rows for a saved polygon, or four empty rows without one. */
export function rowsFrom(polygon: Point[] | null): PositionRow[] {
  return Array.from({ length: CORNERS }, (_, index) => {
    const point = polygon?.[index];
    return point ? { x: String(point[0]), z: String(point[1]) } : { x: "", z: "" };
  });
}

function coordinate(text: string): number | null {
  const trimmed = text.trim();
  if (trimmed === "") return null;
  const value = Number(trimmed);
  return Number.isFinite(value) ? value : null;
}

/** The polygon the rows describe, or the first cell that is not a number. */
export function parsePosition(rows: PositionRow[]): ParsedPosition {
  if (rows.length !== CORNERS) return { ok: false, error: `A bay has ${CORNERS} corners.` };
  const polygon: Point[] = [];
  for (const [index, row] of rows.entries()) {
    const x = coordinate(row.x);
    if (x === null) return { ok: false, error: `Point ${index + 1}: x is not a number.` };
    const z = coordinate(row.z);
    if (z === null) return { ok: false, error: `Point ${index + 1}: z is not a number.` };
    polygon.push([x, z]);
  }
  return { ok: true, polygon };
}

/**
 * The SVG viewBox ("x y width height") that fits every polygon with `margin`
 * metres to spare, in svgPoints' space; null when there is nothing to draw.
 */
export function previewViewBox(polygons: Point[][], margin = 1): string | null {
  const points = polygons.flat();
  if (points.length === 0) return null;
  const xs = points.map(([x]) => x);
  const ys = points.map(([, z]) => -z);
  const minX = Math.min(...xs) - margin;
  const minY = Math.min(...ys) - margin;
  const width = Math.max(...xs) + margin - minX;
  const height = Math.max(...ys) + margin - minY;
  return `${minX} ${minY} ${width} ${height}`;
}

/**
 * A polygon's SVG points: x as is and z negated, because SVG's y grows
 * downward while the plan's z grows north.
 */
export function svgPoints(polygon: Point[]): string {
  return polygon.map(([x, z]) => `${x},${-z}`).join(" ");
}
