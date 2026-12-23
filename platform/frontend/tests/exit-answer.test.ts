/**
 * What the guard is asked about a vehicle, and in which words - spec 2026-12-23
 * sections 5.5 and 5.6.
 *
 * Run from platform/frontend:
 *   node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON --test "tests/*.test.ts"
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import {
  type AnswerableSession,
  answerMode,
  bayLabel,
  closeBody,
  insideNotice,
  look,
  markedAt,
  markedBy,
  offeredAnswers,
  offersClose,
  outcomeLabel,
  settledLabel,
  whereaboutsLabel,
} from "../src/lib/exit-answer.ts";
import { fmtDateTime } from "../src/lib/format.ts";
import type { DuplicateOut } from "../src/lib/recognition-types.ts";

/** A case nobody has looked at yet. */
const unsettled: DuplicateOut = {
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
/** This vehicle was checked; the other one is still to be looked at. */
const checkedHere: DuplicateOut = { ...unsettled, this_checked: true, blocks: false };
const settled: DuplicateOut = {
  ...unsettled,
  this_checked: true,
  other_checked: true,
  closed_at: "2026-12-23T02:00:00Z",
  outcome: "both_right",
  blocks: false,
};
/** Seen from the vehicle that was marked wrong: the closed case still holds it. */
const markedWrong: DuplicateOut = {
  ...settled,
  this_checked: false,
  outcome: "copied_plate",
  blocks: true,
};

const parked: AnswerableSession = { id: 10, status: "open", held: false, duplicates: [unsettled] };
const held: AnswerableSession = {
  id: 10,
  status: "open",
  held: true,
  exit_hold_reason: "appearance_mismatch",
};
const left: AnswerableSession = { id: 10, status: "closed", appearance_verdict: "uncertain" };

test("a held vehicle asks for an answer until it is marked wrong", () => {
  assert.equal(answerMode(held), "held");
  assert.equal(answerMode({ ...held, exit_verdict: "wrong_vehicle" }), "held_wrong");
});

test("a held session in a case is answered at the barrier, not as a parked one", () => {
  const inCase = { ...held, exit_hold_reason: "duplicate_plate" } as const;
  assert.equal(answerMode({ ...inCase, duplicates: [unsettled] }), "held");
  assert.equal(
    answerMode({ ...inCase, exit_verdict: "wrong_vehicle", duplicates: [markedWrong] }),
    "held_wrong",
  );
});

test("a parked vehicle is in question while its case is unsettled", () => {
  assert.equal(answerMode(parked), "parked");
  assert.equal(answerMode({ ...parked, duplicates: [settled, checkedHere] }), "parked");
});

test("a parked vehicle marked wrong stays so by its closed case, also beside a new one", () => {
  const wrong = { ...parked, exit_verdict: "wrong_vehicle" } as const;
  assert.equal(answerMode({ ...wrong, duplicates: [markedWrong] }), "parked_wrong");
  assert.equal(answerMode({ ...wrong, duplicates: [markedWrong, unsettled] }), "parked_wrong");
});

test("a parked vehicle with no case, or one settled without blocking it, asks nothing", () => {
  assert.equal(answerMode({ ...parked, duplicates: [settled] }), "none");
  assert.equal(answerMode({ ...parked, duplicates: [] }), "none");
  assert.equal(answerMode({ id: 10, status: "open" }), "none");
});

test("a vehicle that left with a warning is answered afterwards", () => {
  assert.equal(answerMode(left), "left");
  assert.equal(answerMode({ ...left, appearance_verdict: "mismatch" }), "left");
  assert.equal(answerMode({ ...left, exit_verdict: "wrong_vehicle" }), "left");
});

test("a vehicle that left without a warning, or was released, asks nothing", () => {
  assert.equal(answerMode({ ...left, appearance_verdict: "match" }), "none");
  assert.equal(answerMode({ ...left, appearance_verdict: "unknown" }), "none");
  assert.equal(answerMode({ ...left, appearance_verdict: null }), "none");
  assert.equal(answerMode({ ...left, exit_hold_reason: "appearance_mismatch" }), "none");
  assert.equal(answerMode({ ...left, status: "force_closed" }), "none");
  // A case left unsettled by the vehicle's departure is the other vehicle's to answer.
  assert.equal(
    answerMode({ ...left, appearance_verdict: "match", duplicates: [checkedHere] }),
    "none",
  );
});

test("both answers are offered while neither is given", () => {
  const both = ["right_vehicle", "wrong_vehicle"];
  assert.deepEqual(offeredAnswers(held), both);
  assert.deepEqual(offeredAnswers(parked), both);
  assert.deepEqual(offeredAnswers(left), both);
});

test("a parked vehicle already checked in every unsettled case can only be marked wrong", () => {
  const only = (duplicates: DuplicateOut[]) => offeredAnswers({ ...parked, duplicates });
  assert.deepEqual(only([checkedHere]), ["wrong_vehicle"]);
  assert.deepEqual(only([checkedHere, settled]), ["wrong_vehicle"]);
  // A third vehicle came in on the plate: this one is to be checked against it too.
  assert.deepEqual(only([checkedHere, unsettled]), ["right_vehicle", "wrong_vehicle"]);
});

test("a vehicle marked wrong is offered no answer: it is undone, or opened for with a note", () => {
  const wrong = { exit_verdict: "wrong_vehicle" } as const;
  assert.deepEqual(offeredAnswers({ ...held, ...wrong }), []);
  assert.deepEqual(offeredAnswers({ ...parked, ...wrong }), []);
});

test("after leaving, only the answer that does not stand is offered", () => {
  assert.deepEqual(offeredAnswers({ ...left, exit_verdict: "right_vehicle" }), ["wrong_vehicle"]);
  assert.deepEqual(offeredAnswers({ ...left, exit_verdict: "wrong_vehicle" }), ["right_vehicle"]);
});

test("nothing is offered where nothing is asked", () => {
  assert.deepEqual(offeredAnswers({ id: 10, status: "open" }), []);
});

test("only a vehicle that should be parked can be said to be gone, checked or not", () => {
  const wrong = { exit_verdict: "wrong_vehicle" } as const;
  assert.equal(offersClose(parked), true);
  assert.equal(offersClose({ ...parked, duplicates: [checkedHere] }), true);
  assert.equal(offersClose({ ...parked, ...wrong, duplicates: [markedWrong] }), true);
  // Held, it stands at the barrier; gone, its session is closed already.
  assert.equal(offersClose(held), false);
  assert.equal(offersClose({ ...held, ...wrong }), false);
  assert.equal(offersClose(left), false);
  assert.equal(offersClose({ ...parked, duplicates: [settled] }), false);
});

test("closing a session clears what would keep it in the review queue", () => {
  assert.deepEqual(closeBody({ mismatch_flag: false }, "  "), {
    force_close: true,
    needs_review: false,
  });
  // A tag that came in on another vehicle raises this flag at the entry.
  assert.deepEqual(closeBody({ mismatch_flag: true }, " not in B2-04 "), {
    force_close: true,
    needs_review: false,
    mismatch_flag: false,
    note: "not in B2-04",
  });
});

test("bayLabel says where to look for a parked vehicle", () => {
  assert.equal(bayLabel({ slot_code: "C1-2" }), "Parked in C1-2");
  assert.equal(bayLabel({ slot_code: null }), "Bay unknown");
});

const COMPARE =
  "Compare with this card's entry photo and check the registration papers.";

test("the notice says whether the other vehicle is still inside", () => {
  assert.equal(
    insideNotice([unsettled]),
    `Another vehicle is inside on this plate. ${COMPARE}`,
  );
  const gone = `Another vehicle came in on this plate and has left. ${COMPARE}`;
  assert.equal(insideNotice([{ ...unsettled, status: "closed" }]), gone);
  assert.equal(insideNotice([{ ...markedWrong, status: "force_closed" }]), gone);
  // One of two is enough, but only if its case is one that blocks.
  const left = { ...unsettled, status: "closed" } as const;
  assert.equal(
    insideNotice([left, unsettled]),
    `Another vehicle is inside on this plate. ${COMPARE}`,
  );
  assert.equal(insideNotice([left, checkedHere]), gone);
});

test("without a case that blocks there is no notice", () => {
  assert.equal(insideNotice([]), null);
  assert.equal(insideNotice([checkedHere, settled]), null);
});

test("whereaboutsLabel says where the other vehicle is", () => {
  assert.equal(whereaboutsLabel("open"), "Still inside");
  assert.equal(whereaboutsLabel("closed"), "Has left");
  assert.equal(whereaboutsLabel("force_closed"), "Closed by staff");
});

test("markedBy names the guard, or only the answer when the name is gone", () => {
  const wrong = { exit_verdict: "wrong_vehicle" } as const;
  assert.equal(markedBy({ ...wrong, exit_verdict_by: "lan" }), "Marked by lan.");
  assert.equal(markedBy({ ...wrong, exit_verdict_by: null }), "Marked wrong.");
  assert.equal(markedBy(wrong), "Marked wrong.");
  assert.equal(markedBy({ exit_verdict: "right_vehicle", exit_verdict_by: null }), "Marked right.");
});

test("markedAt adds the time to markedBy's words", () => {
  const at = "2026-12-23T03:00:00Z";
  const wrong = { exit_verdict: "wrong_vehicle", exit_verdict_at: at } as const;
  assert.equal(markedAt({ ...wrong, exit_verdict_by: "lan" }), `Marked by lan at ${fmtDateTime(at)}`);
  assert.equal(markedAt({ ...wrong, exit_verdict_by: null }), `Marked wrong at ${fmtDateTime(at)}`);
  assert.equal(
    markedAt({ exit_verdict: "right_vehicle", exit_verdict_at: at }),
    `Marked right at ${fmtDateTime(at)}`,
  );
  assert.equal(markedAt({ ...wrong, exit_verdict_by: "lan", exit_verdict_at: null }), "Marked by lan.");
});

test("look puts type and colour in one line, and leaves out what is not known", () => {
  assert.equal(look("sedan", "black"), "Sedan · black");
  assert.equal(look("suv_crossover", "brown_beige"), "SUV / crossover · brown beige");
  assert.equal(look("sedan", null), "Sedan");
  assert.equal(look(undefined, "black"), "black");
  assert.equal(look(null, undefined), "");
});

test("outcomeLabel says how a case ended", () => {
  assert.equal(outcomeLabel("stale_session"), "The other session was closed as left behind");
  assert.equal(outcomeLabel("misread"), "One plate was misread");
  assert.equal(outcomeLabel("copied_plate"), "The other vehicle had a copied plate");
  assert.equal(outcomeLabel("both_right"), "Both vehicles were right");
  assert.equal(outcomeLabel(null), "Settled");
});

test("settledLabel never blames the other vehicle for what happened to this one", () => {
  // Two outcomes say what became of one side, and the same case is listed on both sessions.
  assert.equal(settledLabel(markedWrong, "open"), "This vehicle had a copied plate");
  assert.equal(
    settledLabel({ ...markedWrong, this_checked: true }, "open"),
    "The other vehicle had a copied plate",
  );
  assert.equal(settledLabel(settled, "open"), "Both vehicles were right");
  assert.equal(settledLabel({ ...settled, outcome: null }, "open"), "Settled");
});

test("settledLabel names the session that was left behind, also once both are force-closed", () => {
  const THIS = "This session was closed as left behind";
  const OTHER = "The other session was closed as left behind";
  const neither = { ...settled, outcome: "stale_session", this_checked: false, other_checked: false } as const;
  assert.equal(settledLabel({ ...neither, status: "open" }, "force_closed"), THIS);
  assert.equal(settledLabel({ ...neither, status: "closed" }, "force_closed"), THIS);
  assert.equal(settledLabel({ ...neither, status: "force_closed" }, "open"), OTHER);
  assert.equal(settledLabel({ ...neither, status: "force_closed" }, "closed"), OTHER);

  // Only the close of an unchecked session ends a case, so a checked one was not left behind.
  const both = { ...neither, status: "force_closed" } as const;
  assert.equal(settledLabel({ ...both, other_checked: true }, "force_closed"), THIS);
  assert.equal(settledLabel({ ...both, this_checked: true }, "force_closed"), OTHER);
  // With neither checked nothing says which was closed first.
  assert.equal(settledLabel(both, "force_closed"), "One session was closed as left behind");
});
