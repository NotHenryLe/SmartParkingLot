/**
 * Shares and their intervals, as the Evaluate tab prints them.
 *
 * Run from platform/frontend:
 *   node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON --test "tests/*.test.ts"
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import { fmtInterval, fmtShare } from "../src/lib/format.ts";

test("fmtShare turns a share into a percentage, or a dash when there is none", () => {
  assert.equal(fmtShare(2 / 3), "66.7 %");
  assert.equal(fmtShare(0), "0.0 %");
  assert.equal(fmtShare(null), "—");
  assert.equal(fmtShare(undefined), "—");
});

test("fmtInterval needs both ends", () => {
  assert.equal(fmtInterval(0.208, 0.939), "20.8–93.9 %");
  assert.equal(fmtInterval(0, 0.5), "0.0–50.0 %");
  assert.equal(fmtInterval(null, 0.5), "—");
  assert.equal(fmtInterval(0.5, null), "—");
});
