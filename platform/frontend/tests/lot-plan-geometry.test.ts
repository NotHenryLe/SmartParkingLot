/**
 * The lot plan's derived layout - spec 2026-09-19 sections 3.2 to 3.4.
 *
 * Run from platform/frontend with Node's built-in runner, which strips the types:
 *   node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON --test "tests/*.test.ts"
 * Every expected number is copied from parent spec section 2.1 (the lot) or from
 * spec 2026-09-19, not from the module under test.
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import {
  ARROW_CORNER_CLEAR_M,
  ARROW_LANE_OFFSET_M,
  CROWDED_EM,
  LABEL_CLEAR_M,
  LINE_EM,
  boxOf,
  chevronPoints,
  extraBottom,
  extraTop,
  gateCaption,
  gateLabelBaselines,
  isArea,
  labelBottom,
  labelTop,
  laneChevrons,
  pictogramCentre,
  zoneLabelBaseline,
  zoneLabelSide,
  type Box,
} from "../src/components/lot-plan-geometry.ts";
import type { Bounds, LotFeature, Point } from "../src/lib/types.ts";

function near(actual: number, expected: number, tolerance = 1e-9): void {
  assert.ok(Math.abs(actual - expected) <= tolerance, `${actual} is not ${expected}`);
}

// Parent spec section 2.1, with the central road running on to x = 48.
const ENTRY_ROAD = boxOf([[-6, 6], [0, 6], [0, 26], [-6, 26]]);
const CENTRAL_ROAD = boxOf([[-6, 0], [48, 0], [48, 6], [-6, 6]]);
const EXIT_ROAD = boxOf([[42, 6], [48, 6], [48, 26], [42, 26]]);
const ROADS = [ENTRY_ROAD, CENTRAL_ROAD, EXIT_ROAD];
const LANE: Point[] = [[-3, 26], [-3, 3], [45, 3], [45, 26]];
const BOUNDS: Bounds = [-11, -12.5, 53, 32];
const M1: Box = { minX: 0, maxX: 6.9, minZ: -5, maxZ: 0 };
const M4: Box = { minX: 0, maxX: 6.9, minZ: 6, maxZ: 11 };
const C1: Box = { minX: 26, maxX: 31, minZ: -12.5, maxZ: 0 };
/** The board's label sizes: 1.1 m (zone) and 0.9 m (gate) at labelScale 2.4. */
const BOARD_ZONE_FONT = 1.1 * 2.4;
const BOARD_GATE_FONT = 0.9 * 2.4;

test("fingers and car rows under the central road are labelled below", () => {
  const M2: Box = { minX: 8.4, maxX: 15.3, minZ: -5, maxZ: 0 };
  const M3: Box = { minX: 16.8, maxX: 23.7, minZ: -5, maxZ: 0 };
  const C2: Box = { minX: 37, maxX: 42, minZ: -12.5, maxZ: 0 };
  for (const zone of [M1, M2, M3, C1, C2]) assert.equal(zoneLabelSide(zone, ROADS), "below");
});

test("fingers over the central road keep their labels above", () => {
  // M4 meets the entry road only along x = 0, which is not overlap.
  const M5: Box = { minX: 8.4, maxX: 15.3, minZ: 6, maxZ: 11 };
  for (const zone of [M4, M5]) assert.equal(zoneLabelSide(zone, ROADS), "above");
});

test("with no road on either side, or a tie, the label stays above", () => {
  assert.equal(zoneLabelSide({ minX: 100, maxX: 110, minZ: 0, maxZ: 5 }, ROADS), "above");
  const roadAbove = boxOf([[0, 10], [10, 10], [10, 12], [0, 12]]);
  const roadBelow = boxOf([[0, -4], [10, -4], [10, -2], [0, -2]]);
  const between: Box = { minX: 2, maxX: 8, minZ: 0, maxZ: 8 };
  assert.equal(zoneLabelSide(between, [roadAbove, roadBelow]), "above");
});

test("a label below the bays clears them by LABEL_CLEAR_M at its top", () => {
  const baseline = zoneLabelBaseline("below", M1, 2, BOARD_ZONE_FONT);
  near(labelTop(baseline, 2, BOARD_ZONE_FONT), M1.minZ - LABEL_CLEAR_M);
});

test("a label above the bays clears them by LABEL_CLEAR_M under its descent", () => {
  const baseline = zoneLabelBaseline("above", M4, 2, BOARD_ZONE_FONT);
  near(labelBottom(baseline, BOARD_ZONE_FONT), M4.maxZ + LABEL_CLEAR_M);
});

test("the drawing grows only as far as a label passes its margin", () => {
  // The margin is 1.5 m, and a label keeps LABEL_CLEAR_M (0.3 m) from the edge.
  near(extraBottom(-12.5 - 1.5 + 0.3, -12.5), 0);
  near(extraBottom(-12.5 - 1.5 + 0.3 - 2, -12.5), 2);
  near(extraTop(32 + 1.5 - 0.3, 32), 0);
  near(extraTop(32 + 1.5 - 0.3 + 2, 32), 2);
});

test("on the board, the car rows' labels grow the drawing by 4.644 m", () => {
  const baseline = zoneLabelBaseline("below", C1, 2, BOARD_ZONE_FONT);
  near(extraBottom(labelBottom(baseline, BOARD_ZONE_FONT), C1.minZ), 4.644, 1e-6);
});

test("a gate reads its direction in Vietnamese over English, with its class as a pictogram", () => {
  assert.deepEqual(gateCaption({ label: "Vào · xe máy", direction: "entry", accepts: "motorbike" }), {
    lines: ["Vào", "In"],
    pictogram: "motorbike",
  });
  assert.deepEqual(gateCaption({ label: "Ra · ô tô", direction: "exit", accepts: "car" }), {
    lines: ["Ra", "Out"],
    pictogram: "car",
  });
});

test("a gate missing its direction or class keeps its label, with no pictogram", () => {
  assert.deepEqual(gateCaption({ label: "Vào · xe máy", direction: null, accepts: "motorbike" }), {
    lines: ["Vào", "xe máy"],
    pictogram: null,
  });
  assert.deepEqual(gateCaption({ label: "Lane 3", direction: "exit", accepts: null }), {
    lines: ["Lane 3"],
    pictogram: null,
  });
});

test("one label of each crowded plaza pair is raised by a line", () => {
  // The four barriers of parent spec section 2.1, all on z = 29.
  const gates = [[-8.5, 29], [-3, 29], [44.5, 29], [50, 29]].map((xy) => ({ map_xy: xy as Point }));
  const captions = [["Vào", "In"], ["Vào", "In"], ["Ra", "Out"], ["Ra", "Out"]];
  const baselines = gateLabelBaselines(gates, captions, BOARD_GATE_FONT);
  const low = 29 + 0.45 + LABEL_CLEAR_M + 0.25 * BOARD_GATE_FONT;
  const high = low + LINE_EM * BOARD_GATE_FONT;
  [low, high, low, high].forEach((expected, index) => near(baselines[index], expected));
});

test("gates further apart than CROWDED_EM label sizes share one baseline", () => {
  const font = 0.9;
  const gates = [{ map_xy: [0, 29] as Point }, { map_xy: [CROWDED_EM * font + 1, 29] as Point }];
  const [first, second] = gateLabelBaselines(gates, [["Vào", "In"], ["Ra", "Out"]], font);
  assert.equal(first, second);
});

test("a pictogram stands 1.55 m from its barrier, on the lot's side", () => {
  const [x, z] = pictogramCentre([-8.5, 29], BOUNDS);
  near(x, -8.5);
  near(z, 27.45);
  // A barrier south of the plan's middle would put its pictogram to the north.
  near(pictogramCentre([0, -20], BOUNDS)[1], -18.45);
});

test("the loop gets 24 arrows: 3, 6 and 3 positions, one arrow per lane at each", () => {
  assert.equal(laneChevrons(LANE).length, 24);
});

test("the arrows point down the entry road, then east, then up the exit road", () => {
  const directions = laneChevrons(LANE).map((c) => `${Math.round(c.dx)},${Math.round(c.dz)}`);
  assert.deepEqual(directions, [
    ...Array(6).fill("0,-1"),
    ...Array(12).fill("1,0"),
    ...Array(6).fill("0,1"),
  ]);
});

function distanceToSegment([px, pz]: Point, [ax, az]: Point, [bx, bz]: Point): number {
  const [dx, dz] = [bx - ax, bz - az];
  const t = Math.max(0, Math.min(1, ((px - ax) * dx + (pz - az) * dz) / (dx * dx + dz * dz)));
  return Math.hypot(px - (ax + t * dx), pz - (az + t * dz));
}

test("every arrow stands one lane offset from the centre line, clear of every corner", () => {
  for (const c of laneChevrons(LANE)) {
    const distances = LANE.slice(1).map((end, i) => distanceToSegment([c.x, c.z], LANE[i], end));
    near(Math.min(...distances), ARROW_LANE_OFFSET_M);
    for (const corner of LANE.slice(1, -1)) {
      const clear = Math.hypot(c.x - corner[0], c.z - corner[1]);
      assert.ok(clear >= ARROW_CORNER_CLEAR_M, `${c.x},${c.z}`);
    }
  }
});

test("a segment too short for its clearances gets no arrow", () => {
  assert.deepEqual(laneChevrons([[0, 0], [5, 0]]), []);
});

test("a chevron's tip points the way the traffic goes", () => {
  const [wingA, tip, wingB] = chevronPoints({ x: 10, z: 3, dx: 1, dz: 0 }, 1.4);
  assert.ok(tip[0] > wingA[0] && tip[0] > wingB[0]);
  near(wingA[0], wingB[0]);
  near(wingA[1] - 3, 3 - wingB[1]);
});

test("boxOf spans every point, and one point is a box of no size", () => {
  assert.deepEqual(boxOf([[1, 2], [-3, 5], [4, -1]]), { minX: -3, maxX: 4, minZ: -1, maxZ: 5 });
  assert.deepEqual(boxOf([[7, 8]]), { minX: 7, maxX: 7, minZ: 8, maxZ: 8 });
});

test("a 6 m segment, just its two corner clearances, gets one arrow per lane at its middle", () => {
  // Spec 2026-09-19 section 3.2: no arrow within 3 m of a corner, 1.5 m either side of the line.
  const chevrons = laneChevrons([[0, 0], [6, 0]]);
  assert.equal(chevrons.length, 2);
  for (const chevron of chevrons) {
    near(chevron.x, 3);
    near(Math.abs(chevron.z), 1.5);
    assert.deepEqual([chevron.dx, chevron.dz], [1, 0]);
  }
  assert.notEqual(chevrons[0].z, chevrons[1].z);
});

test("only plazas, roads and aisles are filled; a lane or an unknown kind is skipped", () => {
  const feature = (kind: string) => ({ kind, label: null, polygon: [] }) as unknown as LotFeature;
  assert.deepEqual(
    ["plaza", "road", "aisle", "lane", "fountain"].map((kind) => isArea(feature(kind))),
    [true, true, true, false, false],
  );
});
