/**
 * A node's state as the dashboard shows it - spec 2026-10-01 section 4.
 *
 * Run from platform/frontend:
 *   node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON --test "tests/*.test.ts"
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import { countStatuses, nodeStatus, nodeSummary } from "../src/lib/node-status.ts";

const seen = "2026-10-01T08:00:00Z";

test("a node that has never sent a heartbeat is not seen yet, not offline", () => {
  assert.equal(nodeStatus({ online: false, last_seen: null, retired_at: null }), "not_seen");
  assert.equal(nodeStatus({ online: false, last_seen: seen, retired_at: null }), "offline");
  assert.equal(nodeStatus({ online: true, last_seen: seen, retired_at: null }), "online");
});

test("retired wins over every other state", () => {
  assert.equal(nodeStatus({ online: true, last_seen: seen, retired_at: seen }), "retired");
  assert.equal(nodeStatus({ online: false, last_seen: null, retired_at: seen }), "retired");
});

test("the summary counts offline and not-seen nodes apart, and never retired ones", () => {
  const nodes = [
    { online: false, last_seen: seen, retired_at: null },
    { online: false, last_seen: null, retired_at: null },
    { online: true, last_seen: seen, retired_at: null },
    { online: false, last_seen: seen, retired_at: seen },
  ];
  assert.equal(nodeSummary(countStatuses(nodes)), "1 offline · 1 not seen yet");
  assert.equal(nodeSummary(countStatuses(nodes.slice(1))), "1 not seen yet");
  assert.equal(nodeSummary(countStatuses(nodes.slice(2))), "all online");
});
