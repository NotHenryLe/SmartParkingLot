/**
 * What the guard is asked about a vehicle, and in which words (spec 2026-12-23 sections 5.5 and
 * 5.6). The modes and the answers offered follow what POST /sessions/{id}/release, /exit-verdict
 * and /duplicate-checked accept, so no button is shown that the API would refuse. Pure, so
 * tests/exit-answer.test.ts runs it under Node's own test runner.
 */

import type { DuplicateOut, DuplicateOutcome, ExitVerdict } from "@/lib/recognition-types";
import type { ColorName, ParkingSession, VehicleType } from "@/lib/types";

import { fmtDateTime, labelise } from "./format.ts";
import { vehicleTypeLabel } from "./recognition.ts";

/**
 * Where the vehicle is, and whether it is marked wrong: held at the exit, parked with its plate
 * also on another session, or gone after a warning. "none" when there is nothing to ask.
 */
export type AnswerMode = "held" | "held_wrong" | "parked" | "parked_wrong" | "left" | "none";

/** The part of a session an answer depends on; SessionOut and ParkingSession both have it. */
export type AnswerableSession = Pick<
  ParkingSession,
  | "id"
  | "status"
  | "held"
  | "exit_hold_reason"
  | "appearance_verdict"
  | "exit_verdict"
  | "exit_verdict_by"
  | "duplicates"
>;

export function answerMode(s: AnswerableSession): AnswerMode {
  const wrong = s.exit_verdict === "wrong_vehicle";
  if (s.held) return wrong ? "held_wrong" : "held";
  // A case closed as a copied plate still blocks the vehicle that was marked wrong.
  if (s.status === "open" && s.duplicates?.some((d) => d.blocks || d.closed_at === null)) {
    return wrong ? "parked_wrong" : "parked";
  }
  const warned = s.appearance_verdict === "uncertain" || s.appearance_verdict === "mismatch";
  // A vehicle that was held got its answer with the release.
  if (s.status === "closed" && !s.exit_hold_reason && warned) return "left";
  return "none";
}

/** The answers the guard can still choose. One marked wrong is undone instead. */
export function offeredAnswers(s: AnswerableSession): ExitVerdict[] {
  switch (answerMode(s)) {
    case "held":
      return ["right_vehicle", "wrong_vehicle"];
    case "parked": {
      // Checked in every case that is still open: the other vehicle is the one to look at now.
      const open = (s.duplicates ?? []).filter((d) => d.closed_at === null);
      const checked = open.length > 0 && open.every((d) => d.this_checked);
      return checked ? ["wrong_vehicle"] : ["right_vehicle", "wrong_vehicle"];
    }
    case "left":
      return (["right_vehicle", "wrong_vehicle"] as const).filter((v) => v !== s.exit_verdict);
    default:
      return [];
  }
}

type Answer = Pick<ParkingSession, "exit_verdict" | "exit_verdict_by" | "exit_verdict_at">;

/** The name is gone once the user's account is deleted. */
function marked(s: Answer): string {
  if (s.exit_verdict_by) return `Marked by ${s.exit_verdict_by}`;
  return s.exit_verdict === "right_vehicle" ? "Marked right" : "Marked wrong";
}

/** Who gave the answer that stands. */
export function markedBy(s: Answer): string {
  return `${marked(s)}.`;
}

/** Who gave the answer that stands, and when. */
export function markedAt(s: Answer): string {
  return s.exit_verdict_at ? `${marked(s)} at ${fmtDateTime(s.exit_verdict_at)}` : markedBy(s);
}

/** A vehicle in words, for a side without a photo: "Sedan · black". "" when nothing is known. */
export function look(
  type: VehicleType | null | undefined,
  color: ColorName | null | undefined,
): string {
  return [type && vehicleTypeLabel(type), color && labelise(color).toLowerCase()]
    .filter(Boolean)
    .join(" · ");
}

/** How a case of two sessions on one plate ended, seen from the session that was right. */
export function outcomeLabel(outcome: DuplicateOutcome | null): string {
  if (outcome === null) return "Settled";
  return {
    stale_session: "The other session was closed as left behind",
    misread: "One plate was misread",
    copied_plate: "The other vehicle had a copied plate",
    both_right: "Both vehicles were right",
  }[outcome];
}

/**
 * outcomeLabel for the session the case is listed on. Two of the outcomes are about one side
 * only, and a case is listed on both, so on that side "the other" would name the wrong one.
 */
export function settledLabel(
  d: Pick<DuplicateOut, "outcome" | "status" | "this_checked">,
): string {
  if (d.outcome === "copied_plate" && !d.this_checked) return "This vehicle had a copied plate";
  if (d.outcome === "stale_session" && d.status !== "force_closed") {
    return "This session was closed as left behind";
  }
  return outcomeLabel(d.outcome);
}
