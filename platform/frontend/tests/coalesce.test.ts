/**
 * The admin overview's refetch coalescer - spec 2026-09-19 section 5.2.
 *
 * Run from platform/frontend:
 *   node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON --test "tests/*.test.ts"
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import { coalesce } from "../src/lib/coalesce.ts";

test("a burst of triggers flushes once, a delay after the first", (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  let flushed = 0;
  const refetch = coalesce(() => {
    flushed += 1;
  }, 1000);
  refetch.trigger();
  t.mock.timers.tick(400);
  refetch.trigger();
  refetch.trigger();
  t.mock.timers.tick(599);
  assert.equal(flushed, 0);
  t.mock.timers.tick(1);
  assert.equal(flushed, 1);
  t.mock.timers.tick(10_000);
  assert.equal(flushed, 1);
});

test("a trigger after a flush opens a new window", (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  let flushed = 0;
  const refetch = coalesce(() => {
    flushed += 1;
  }, 1000);
  refetch.trigger();
  t.mock.timers.tick(1000);
  refetch.trigger();
  t.mock.timers.tick(1000);
  assert.equal(flushed, 2);
});

test("cancel drops a pending flush, and the coalescer still works after it", (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  let flushed = 0;
  const refetch = coalesce(() => {
    flushed += 1;
  }, 1000);
  refetch.trigger();
  refetch.cancel();
  t.mock.timers.tick(5000);
  assert.equal(flushed, 0);
  refetch.trigger();
  t.mock.timers.tick(1000);
  assert.equal(flushed, 1);
});

test("cancel with nothing pending does nothing, and the coalescer still works", (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  let flushed = 0;
  const refetch = coalesce(() => {
    flushed += 1;
  }, 1000);
  refetch.cancel();
  refetch.cancel();
  t.mock.timers.tick(5000);
  assert.equal(flushed, 0);
  refetch.trigger();
  t.mock.timers.tick(1000);
  assert.equal(flushed, 1);
});
