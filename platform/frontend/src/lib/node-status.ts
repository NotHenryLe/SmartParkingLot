/**
 * A node's state as the dashboard shows it - spec 2026-10-01 section 4.
 *
 * A node that has never sent a heartbeat (last_seen null) is neither online
 * nor offline: it is "not seen yet", and is not counted as offline - the entrance
 * LED board was, for good, before this. A retired node is shown only on request.
 * Pure, so tests/node-status.test.ts runs it under Node's own test runner.
 */

import type { Node } from "@/lib/types";

export type NodeStatus = "online" | "offline" | "not_seen" | "retired";

type NodeFacts = Pick<Node, "online" | "last_seen" | "retired_at">;

export function nodeStatus(node: NodeFacts): NodeStatus {
  if (node.retired_at) return "retired";
  if (node.online) return "online";
  return node.last_seen === null ? "not_seen" : "offline";
}

export const STATUS_LABEL: Record<NodeStatus, string> = {
  online: "online",
  offline: "offline",
  not_seen: "not seen yet",
  retired: "retired",
};

export const STATUS_TONE: Record<NodeStatus, "green" | "red" | "slate"> = {
  online: "green",
  offline: "red",
  not_seen: "slate",
  retired: "slate",
};

export function countStatuses(nodes: NodeFacts[]): Record<NodeStatus, number> {
  const counts: Record<NodeStatus, number> = { online: 0, offline: 0, not_seen: 0, retired: 0 };
  for (const node of nodes) counts[nodeStatus(node)] += 1;
  return counts;
}

/** The Devices header: "1 offline · 1 not seen yet", either part alone, or "all online". */
export function nodeSummary(counts: Record<NodeStatus, number>): string {
  const parts: string[] = [];
  if (counts.offline > 0) parts.push(`${counts.offline} offline`);
  if (counts.not_seen > 0) parts.push(`${counts.not_seen} not seen yet`);
  return parts.length > 0 ? parts.join(" · ") : "all online";
}
