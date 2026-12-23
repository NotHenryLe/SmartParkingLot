/**
 * The words of the Gate checks card - spec 2026-12-23 section 7.5.
 *
 * Run from platform/frontend:
 *   node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON --test "tests/*.test.ts"
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import { checkLabel, falseAlarms, originLabel, outcomeCounts } from "../src/lib/gate-checks.ts";

test("the two origins are named apart, because they are never added together", () => {
  assert.equal(originLabel("camera"), "Gate cameras");
  assert.equal(originLabel("upload"), "Uploads sent to a gate");
});

test("a check is called what its hold is called, except appearance, which also only warns", () => {
  assert.equal(checkLabel("plate_mismatch"), "Plates differ");
  assert.equal(checkLabel("plate_unreadable"), "Plate unreadable");
  assert.equal(checkLabel("duplicate_plate"), "Plate already inside");
  assert.equal(checkLabel("appearance"), "Appearance");
});

test("false alarms come with their interval, or as a dash while nobody has answered", () => {
  assert.equal(
    falseAlarms({ false_share: 2 / 3, ci_low: 0.208, ci_high: 0.939 }),
    "66.7 % (20.8–93.9 %)",
  );
  assert.equal(falseAlarms({ false_share: null, ci_low: null, ci_high: null }), "—");
});

test("outcomeCounts names no side, and keeps one order whatever the API sends", () => {
  assert.equal(
    outcomeCounts({ copied_plate: 1, both_right: 4, misread: 2, stale_session: 3 }),
    "Session left behind: 3 · Plate misread: 2 · Both vehicles right: 4 · Copied plate: 1",
  );
  assert.equal(outcomeCounts({ misread: 1 }), "Plate misread: 1");
  assert.equal(outcomeCounts({}), "");
});
