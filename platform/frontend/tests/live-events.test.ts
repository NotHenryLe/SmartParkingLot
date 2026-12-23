/**
 * What the dashboard says and does about a live event.
 *
 * Run from platform/frontend:
 *   node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON --test "tests/*.test.ts"
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import { changesReviewQueue, describeEvent, eventTone } from "../src/lib/live-events.ts";

const duplicate = {
  type: "duplicate_plate",
  data: {
    session_id: 12,
    other_session_ids: [9],
    plate: "51K-123.45",
    gate_id: "gate-car-in",
    ts: "2026-12-23T01:00:00Z",
  },
};
const answered = (verdict: string | null) => ({
  type: "session_answered",
  data: { session_id: 12, verdict },
});

test("a plate that is already inside is named with its session, in red", () => {
  assert.equal(describeEvent(duplicate), "Plate 51K-123.45 is already inside (session 12)");
  assert.equal(eventTone("duplicate_plate"), "red");
});

test("an answer says which, and a null verdict is an undo", () => {
  assert.equal(describeEvent(answered("right_vehicle")), "Session 12: marked right vehicle");
  assert.equal(describeEvent(answered("wrong_vehicle")), "Session 12: marked wrong vehicle");
  assert.equal(describeEvent(answered(null)), "Session 12: answer undone");
  assert.equal(eventTone("session_answered"), "sky");
});

test("the lines there were before still read the same", () => {
  assert.equal(
    describeEvent({
      type: "session_open",
      data: { session_id: 3, card_uid: "04A2", vehicle_class: "motorbike", card_kind: "registered" },
    }),
    "Session 3 opened with card 04A2 · motorbike, registered tag",
  );
  assert.equal(
    describeEvent({
      type: "session_held",
      data: { session_id: 3, gate_id: "gate-car-out", reason: "duplicate_plate" },
    }),
    "Exit held at gate-car-out (session 3): Plate already inside",
  );
  assert.equal(eventTone("session_held"), "red");
  assert.equal(eventTone("session_mismatch"), "red");
  assert.equal(eventTone("gate_reject"), "red");
  assert.equal(eventTone("alert"), "amber");
  assert.equal(eventTone("session_open"), "sky");
});

test("a hold, a duplicate plate or an answer changes the review queue", () => {
  assert.equal(changesReviewQueue({ type: "session_held", data: { session_id: 5 } }, []), true);
  assert.equal(changesReviewQueue(duplicate, []), true);
  assert.equal(changesReviewQueue(answered(null), []), true);
});

test("a close changes the queue only for a session that is in it", () => {
  // The lot closes sessions all day; a release or a force-close of one on screen is different.
  const closed = { type: "session_closed", data: { session_id: 5 } };
  assert.equal(changesReviewQueue(closed, [4, 5]), true);
  assert.equal(changesReviewQueue(closed, [4]), false);
  assert.equal(changesReviewQueue({ type: "session_closed" }, [4]), false);
  assert.equal(changesReviewQueue({ type: "session_open", data: { session_id: 5 } }, [5]), false);
});
