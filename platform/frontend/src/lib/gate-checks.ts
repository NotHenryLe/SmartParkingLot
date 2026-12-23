/**
 * The words of the Gate checks card (spec 2026-12-23 section 7.5). Pure, so
 * tests/gate-checks.test.ts runs it under Node's own test runner.
 */

import type {
  DetectionOrigin,
  DuplicateOutcome,
  GateCheck,
  GateCheckRow,
} from "@/lib/recognition-types";

import { fmtInterval, fmtShare, labelise } from "./format.ts";
import { holdReasonLabel } from "./recognition.ts";

export function originLabel(origin: DetectionOrigin): string {
  return { camera: "Gate cameras", upload: "Uploads sent to a gate" }[origin];
}

/** A check has its hold's name. Appearance keeps its own, because its row also counts vehicles
 * that were only warned about. */
export function checkLabel(check: GateCheck): string {
  return check === "appearance" ? labelise(check) : holdReasonLabel(check);
}

/** The share of answered cases that were the right vehicle, with its 95 % interval. */
export function falseAlarms(
  row: Pick<GateCheckRow, "false_share" | "ci_low" | "ci_high">,
): string {
  if (row.false_share === null) return fmtShare(null);
  return `${fmtShare(row.false_share)} (${fmtInterval(row.ci_low, row.ci_high)})`;
}

/** The false alarms first, then the true one. exit-answer.ts's outcomeLabel speaks from one side
 * of a case; a count has none. */
const OUTCOMES: Record<DuplicateOutcome, string> = {
  stale_session: "Session left behind",
  misread: "Plate misread",
  both_right: "Both vehicles right",
  copied_plate: "Copied plate",
};

/** How the duplicate plate cases ended, in one line; "" while none has. */
export function outcomeCounts(outcomes: GateCheckRow["outcomes"]): string {
  return Object.entries(OUTCOMES)
    .filter(([outcome]) => outcomes[outcome])
    .map(([outcome, words]) => `${words}: ${outcomes[outcome]}`)
    .join(" · ");
}
