/**
 * When a link may be handled in place.
 *
 * Run from platform/frontend:
 *   node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON --test "tests/*.test.ts"
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import { isPlainClick } from "../src/lib/plain-click.ts";

const plain = { button: 0, altKey: false, ctrlKey: false, metaKey: false, shiftKey: false };

test("only a left click without a modifier is handled in place", () => {
  assert.equal(isPlainClick(plain), true);
  assert.equal(isPlainClick({ ...plain, button: 1 }), false, "the middle button opens a tab");
  for (const key of ["altKey", "ctrlKey", "metaKey", "shiftKey"] as const) {
    assert.equal(isPlainClick({ ...plain, [key]: true }), false, key);
  }
});
