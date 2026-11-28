/**
 * Which mismatch badges the Review page shows - spec 2026-10-01 section 5.3.
 *
 * Run from platform/frontend:
 *   node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON --test "tests/*.test.ts"
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import { reviewBadges } from "../src/lib/review-badges.ts";

const quiet = { mismatch_flag: false, tag_mismatch: false } as const;
const none = {
  barrierHeld: false,
  holdReason: null,
  tagOnAnotherVehicle: false,
  plainMismatch: false,
  entryUnreadable: false,
};

test("the tag badge is the engine's stored verdict", () => {
  assert.deepEqual(reviewBadges({ ...quiet, mismatch_flag: true, tag_mismatch: true }), {
    ...none,
    tagOnAnotherVehicle: true,
  });
});

test("a misread the engine accepted shows no badge", () => {
  // The page used to compare plate_in with the tag's plate as strings, and
  // flagged a single confusable character the engine had accepted.
  assert.deepEqual(reviewBadges(quiet), none);
});

test("a held vehicle shows the barrier badge with its reason, and is no plain mismatch too", () => {
  const mismatch = { ...quiet, mismatch_flag: true, held: true, exit_hold_reason: "plate_mismatch" } as const;
  assert.deepEqual(reviewBadges(mismatch), { ...none, barrierHeld: true, holdReason: "plate_mismatch" });
});

test("an unreadable-exit hold is a barrier hold too", () => {
  const unreadable = { ...quiet, held: true, exit_hold_reason: "plate_unreadable" } as const;
  assert.deepEqual(reviewBadges(unreadable), { ...none, barrierHeld: true, holdReason: "plate_unreadable" });
});

test("a mismatch left after a manual release is a plain mismatch", () => {
  const released = { ...quiet, mismatch_flag: true, held: false, exit_hold_reason: null } as const;
  assert.deepEqual(reviewBadges(released), { ...none, plainMismatch: true });
});

test("no session, no badge", () => {
  assert.deepEqual(reviewBadges(undefined), none);
});

test("an entry plate the model could not read gets its own badge", () => {
  assert.deepEqual(reviewBadges({ ...quiet, plate_in_readable: false }), { ...none, entryUnreadable: true });
});

test("a readable, typed or not yet judged entry plate gets none", () => {
  assert.deepEqual(reviewBadges({ ...quiet, plate_in_readable: true }), none);
  assert.deepEqual(reviewBadges({ ...quiet, plate_in_readable: null }), none);
});
