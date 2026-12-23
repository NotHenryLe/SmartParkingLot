/**
 * What the dashboard says and does about an event of the admin WebSocket. Pure, so
 * tests/live-events.test.ts runs it under Node's own test runner.
 */

import type { ExitHoldReason } from "@/lib/recognition-types";
import type { LiveEvent } from "@/lib/types";

import { heldFor, holdReasonLabel } from "./recognition.ts";

const RED = new Set(["session_mismatch", "session_held", "gate_reject", "duplicate_plate"]);

/** The colour of an event's badge in the Activity list. */
export function eventTone(type: string): "red" | "amber" | "sky" {
  if (RED.has(type)) return "red";
  return type === "alert" ? "amber" : "sky";
}

/** " · motorbike, registered tag", from what the event carries. */
function tags(data: Record<string, unknown>): string {
  const parts = [
    typeof data.vehicle_class === "string" ? data.vehicle_class : null,
    data.card_kind === "registered" ? "registered tag" : null,
  ].filter(Boolean);
  return parts.length ? ` · ${parts.join(", ")}` : "";
}

/** An event as one line of the Activity list. */
export function describeEvent(event: LiveEvent): string {
  const data = event.data ?? {};
  switch (event.type) {
    case "session_pending":
      return `Capture at ${data.gate_id}: ${data.plate ?? "UNKNOWN plate"}${tags(data)}`;
    case "session_open":
      return `Session ${data.session_id} opened with card ${data.card_uid}${tags(data)}`;
    case "session_closed":
      return `Session ${data.session_id} closed · fee ${data.fee ?? "—"}${tags(data)}`;
    case "session_mismatch":
      return `Plate mismatch: expected ${data.expected_plate ?? data.plate_in}, out ${data.plate_out} — barrier held${tags(data)}`;
    case "session_held": {
      const reason = holdReasonLabel(data.reason as ExitHoldReason) ?? data.reason;
      const since = typeof data.ts === "string" ? heldFor(data.ts, new Date()) : "";
      return `Exit held at ${data.gate_id} (session ${data.session_id}): ${reason}${since ? ` · held ${since}` : ""}${tags(data)}`;
    }
    case "session_answered": {
      if (data.verdict === null) return `Session ${data.session_id}: answer undone`;
      const answer = data.verdict === "right_vehicle" ? "right vehicle" : "wrong vehicle";
      return `Session ${data.session_id}: marked ${answer}`;
    }
    case "duplicate_plate":
      return `Plate ${data.plate} is already inside (session ${data.session_id})`;
    case "gate_reject":
      return `Rejected at ${data.gate_id}: ${data.reason}`;
    case "alert":
      return String(data.message ?? "");
    default:
      return JSON.stringify(data).slice(0, 120);
  }
}

/** How often a list that live events keep fresh is read again all the same: an event sent while
 * the socket was down is not sent again. */
export const LIST_REFETCH_MS = 15_000;

const QUEUE_EVENTS = new Set(["session_held", "session_answered", "duplicate_plate"]);

/**
 * Whether the review queue is stale after an event. Sessions close all day long, so a close
 * counts only for a session that is in the queue: it was released, or closed by force.
 */
export function changesReviewQueue(event: LiveEvent, queued: readonly number[]): boolean {
  if (QUEUE_EVENTS.has(event.type)) return true;
  return event.type === "session_closed" && queued.includes(event.data?.session_id as number);
}
