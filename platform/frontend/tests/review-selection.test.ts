/**
 * Which review-queue session stays current while the list refetches.
 *
 * Run from platform/frontend:
 *   node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON --test "tests/*.test.ts"
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import {
  confirmNote,
  mayConfirm,
  mayRefocus,
  nextId,
  queueKey,
  selectCurrent,
  shortcutApplies,
} from "../src/lib/review-selection.ts";

test("a session inserted before the current one leaves it current", () => {
  assert.equal(selectCurrent([1, 2, 3], [9, 1, 2, 3], 2), 2);
});

test("a session released from the top, or one removed after the current, leaves it current", () => {
  assert.equal(selectCurrent([9, 1, 2, 3], [1, 2, 3], 2), 2);
  assert.equal(selectCurrent([1, 2, 3], [1, 2], 2), 2);
});

test("the current session removed lands on the one that followed it", () => {
  assert.equal(selectCurrent([1, 2, 3, 4], [1, 3, 4], 2), 3);
  assert.equal(selectCurrent([1, 2, 3, 4], [1, 4], 2), 4, "its successor is gone too");
});

test("the last session removed lands on the new last one", () => {
  assert.equal(selectCurrent([1, 2, 3], [1, 2], 3), 2);
  assert.equal(selectCurrent([1, 2, 3], [5], 3), 5, "nothing it knew is left: the first");
});

test("an empty list has no current session, and a first list selects its first", () => {
  assert.equal(selectCurrent([1, 2], [], 1), null);
  assert.equal(selectCurrent([], [7, 8], null), 7);
  assert.equal(selectCurrent([], [7, 8], 99), 7, "an id the previous list never had");
});

test("nextId steps down the list and stays on the last", () => {
  assert.equal(nextId([1, 2, 3], 1), 2);
  assert.equal(nextId([1, 2, 3], 3), 3);
  assert.equal(nextId([1, 2, 3], null), 1);
  assert.equal(nextId([], 1), null);
});

test("the queue's shortcuts apply on the plate input and outside any control", () => {
  // Plan 4e decision 6: Enter on a clicked button or in the release note is that control's own.
  const el = (tagName: string, id = "", isContentEditable = false) => ({
    tagName,
    id,
    isContentEditable,
  });
  assert.equal(shortcutApplies(el("INPUT", "review-plate"), "review-plate"), true);
  assert.equal(shortcutApplies(el("BODY"), "review-plate"), true);
  assert.equal(shortcutApplies(null, "review-plate"), true);
  assert.equal(shortcutApplies(el("BUTTON"), "review-plate"), false);
  assert.equal(shortcutApplies(el("INPUT", "release-note"), "review-plate"), false);
  assert.equal(shortcutApplies(el("TEXTAREA"), "review-plate"), false);
  assert.equal(shortcutApplies(el("SELECT"), "review-plate"), false);
  assert.equal(shortcutApplies(el("DIV", "", true), "review-plate"), false);
  // Final review: Enter on a focused link (the sidebar), or anything else that is not the page
  // itself, is that element's own.
  assert.equal(shortcutApplies(el("A"), "review-plate"), false);
  assert.equal(shortcutApplies(el("SUMMARY"), "review-plate"), false);
  assert.equal(shortcutApplies(el("DIV"), "review-plate"), false);
});

test("focus returns to the plate field only if the operator has not moved it meanwhile", () => {
  // Final review: a slow Confirm must not pull focus out of the release note being typed in.
  const body = { tagName: "BODY", id: "", isContentEditable: false };
  const button = { tagName: "BUTTON", id: "", isContentEditable: false };
  const note = { tagName: "INPUT", id: "", isContentEditable: false };
  assert.equal(mayRefocus(button, button), true, "still on the clicked button");
  assert.equal(mayRefocus(button, body), true, "the button went away with its row");
  assert.equal(mayRefocus(button, null), true);
  assert.equal(mayRefocus(button, note), false, "the operator moved on to a release note");
});

test("Confirm says resolved only when the session has left the queue", () => {
  assert.equal(confirmNote(7, [8, 9]), "Session 7 resolved.");
  assert.equal(confirmNote(7, []), "Session 7 resolved.");
  assert.equal(
    confirmNote(7, [7, 8]),
    "Session 7 saved. It stays here until the vehicle is checked.",
  );
  assert.equal(confirmNote(7, null), "Session 7 saved.", "the queue could not be read again");
});

test("Confirm waits for an answer that is on its way", () => {
  // The pressed answer button is disabled, so the next Enter lands on the page itself: it must
  // not clear the flags of a vehicle that is just being marked wrong.
  const idle = { saving: false, answers: 0 };
  assert.equal(mayConfirm({ held: false }, idle), true);
  assert.equal(mayConfirm({}, idle), true);
  assert.equal(mayConfirm({ held: false }, { ...idle, answers: 1 }), false);
  assert.equal(mayConfirm({ held: false }, { ...idle, answers: 2 }), false, "one here, one in the panel");
  assert.equal(mayConfirm({ held: false }, { ...idle, saving: true }), false);
});

test("Confirm is not for a held vehicle, nor for an empty queue", () => {
  const idle = { saving: false, answers: 0 };
  assert.equal(mayConfirm({ held: true }, idle), false);
  assert.equal(mayConfirm(undefined, idle), false);
});

test("Enter confirms once however long it is held down, and ArrowDown repeats", () => {
  assert.equal(queueKey({ key: "Enter", repeat: false }), "confirm");
  assert.equal(queueKey({ key: "Enter", repeat: true }), null);
  assert.equal(queueKey({ key: "ArrowDown", repeat: false }), "next");
  assert.equal(queueKey({ key: "ArrowDown", repeat: true }), "next");
  assert.equal(queueKey({ key: "a", repeat: false }), null);
});
