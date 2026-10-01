/**
 * The Zones page's plan-position form - spec 2026-10-01 section 7.
 *
 * Run from platform/frontend:
 *   node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON --test "tests/*.test.ts"
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import {
  parsePosition,
  previewViewBox,
  rowsFrom,
  svgPoints,
} from "../src/lib/plan-position.ts";
import type { Point } from "../src/lib/types.ts";

test("four filled rows become the polygon the API takes", () => {
  const rows = [
    { x: "1", z: "2" },
    { x: " 3.2 ", z: "2" },
    { x: "3.2", z: "3" },
    { x: "1", z: "-3.5" },
  ];
  assert.deepEqual(parsePosition(rows), {
    ok: true,
    polygon: [[1, 2], [3.2, 2], [3.2, 3], [1, -3.5]],
  });
});

test("an empty or non-numeric cell names its point", () => {
  const rows = rowsFrom([[1, 2], [3, 2], [3, 3], [1, 3]]);
  const emptyX = rows.map((row, index) => (index === 1 ? { ...row, x: "" } : row));
  const wordZ = rows.map((row, index) => (index === 3 ? { ...row, z: "abc" } : row));
  assert.deepEqual(parsePosition(emptyX), { ok: false, error: "Point 2: x is not a number." });
  assert.deepEqual(parsePosition(wordZ), { ok: false, error: "Point 4: z is not a number." });
  assert.deepEqual(parsePosition(rows.slice(0, 3)), { ok: false, error: "A bay has 4 corners." });
});

test("rows round-trip from a saved polygon, and start empty without one", () => {
  const polygon: Point[] = [[1, 2], [3.2, 2], [3.2, 3], [1, 3]];
  assert.deepEqual(parsePosition(rowsFrom(polygon)), { ok: true, polygon });
  assert.deepEqual(
    rowsFrom(null),
    Array.from({ length: 4 }, () => ({ x: "", z: "" })),
  );
});

test("the preview fits every polygon, with north up", () => {
  assert.equal(previewViewBox([[[0, 0], [2, 0], [2, 1], [0, 1]]]), "-1 -2 4 3");
  assert.equal(svgPoints([[0, 0], [2, 1]]), "0,0 2,-1");
  assert.equal(previewViewBox([]), null);
});
