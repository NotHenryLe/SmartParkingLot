/**
 * Which mismatch badges the Review page shows - spec 2026-10-01 section 5.3.
 *
 * Run from platform/frontend:
 *   node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON --test "tests/*.test.ts"
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import type { DuplicateOut } from "../src/lib/recognition-types.ts";
import { reviewBadges, showsVerdict } from "../src/lib/review-badges.ts";

const quiet = { mismatch_flag: false, tag_mismatch: false } as const;
const none = {
  barrierHeld: false,
  holdReason: null,
  tagOnAnotherVehicle: false,
  plainMismatch: false,
  entryUnreadable: false,
  plateAlreadyInside: false,
};
/** A case that holds this session at the exit. */
const blocking: DuplicateOut = {
  case_id: 1,
  session_id: 20,
  plate: "51K-123.45",
  status: "open",
  entry_gate: "gate-car-in",
  entry_ts: "2026-12-23T01:00:00Z",
  vehicle_type: "sedan",
  color_name: "black",
  recognition_in_id: null,
  image_in_ref: null,
  this_checked: false,
  other_checked: false,
  opened_at: "2026-12-23T01:00:00Z",
  closed_at: null,
  outcome: null,
  blocks: true,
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

test("a plate also on another session is marked while the case blocks this one", () => {
  const settled = { ...blocking, closed_at: "2026-12-23T02:00:00Z", outcome: "misread", blocks: false } as const;
  assert.deepEqual(reviewBadges({ ...quiet, duplicates: [blocking] }), { ...none, plateAlreadyInside: true });
  assert.deepEqual(reviewBadges({ ...quiet, duplicates: [settled, blocking] }), { ...none, plateAlreadyInside: true });
  assert.deepEqual(reviewBadges({ ...quiet, duplicates: [settled] }), none);
  assert.deepEqual(reviewBadges({ ...quiet, duplicates: [] }), none);
});

test("a vehicle held for its plate keeps both facts; the page shows one badge", () => {
  const held = { ...quiet, held: true, exit_hold_reason: "duplicate_plate" } as const;
  assert.deepEqual(reviewBadges({ ...held, duplicates: [blocking] }), {
    ...none,
    barrierHeld: true,
    holdReason: "duplicate_plate",
    plateAlreadyInside: true,
  });
});

test("a vehicle held for its look shows no second badge for the verdict", () => {
  assert.equal(showsVerdict("appearance_mismatch"), false);
  for (const reason of ["plate_mismatch", "plate_unreadable", "duplicate_plate", null] as const) {
    assert.equal(showsVerdict(reason), true, String(reason));
  }
});
