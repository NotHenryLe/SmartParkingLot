/**
 * Which mismatch badges the Review page shows for a session - spec 2026-10-01
 * section 5.3.
 *
 * "Tag on another vehicle" is the engine's own verdict, stored on the session
 * at entry (tag_mismatch, from plates_match). The page used to compare two
 * display plates as strings, which flagged a misread the engine had accepted
 * (2b follow-ups section 3). Pure, so tests/review-badges.test.ts runs it under
 * Node's own test runner.
 */

import type { ExitHoldReason } from "@/lib/recognition-types";
import type { ParkingSession } from "@/lib/types";

type Facts = Pick<ParkingSession, "mismatch_flag" | "tag_mismatch"> &
  Partial<Pick<ParkingSession, "held" | "exit_hold_reason" | "plate_in_readable" | "duplicates">>;

export interface ReviewBadges {
  /** A vehicle is held at the exit barrier until a release (either hold reason). */
  barrierHeld: boolean;
  /** Why it is held; null when it is not. */
  holdReason: ExitHoldReason | null;
  /** The registered tag entered on a vehicle that is not its own. */
  tagOnAnotherVehicle: boolean;
  /** Any other mismatch_flag, e.g. one left after a manual release. */
  plainMismatch: boolean;
  /** The entry plate could not be read (plan 4d): an operator types it. */
  entryUnreadable: boolean;
  /** The plate is also on another session, and that holds this one at the exit (plan 5a). */
  plateAlreadyInside: boolean;
}

/** Whether the held panel shows what was said about the look next to why the vehicle is held: a
 * hold for its look has said it already. */
export function showsVerdict(holdReason: ExitHoldReason | null | undefined): boolean {
  return holdReason !== "appearance_mismatch";
}

export function reviewBadges(session: Facts | undefined): ReviewBadges {
  if (!session) {
    return {
      barrierHeld: false,
      holdReason: null,
      tagOnAnotherVehicle: false,
      plainMismatch: false,
      entryUnreadable: false,
      plateAlreadyInside: false,
    };
  }
  const barrierHeld = session.held === true;
  const tagOnAnotherVehicle = session.tag_mismatch;
  return {
    barrierHeld,
    holdReason: barrierHeld ? (session.exit_hold_reason ?? null) : null,
    tagOnAnotherVehicle,
    plainMismatch: session.mismatch_flag && !barrierHeld && !tagOnAnotherVehicle,
    entryUnreadable: session.plate_in_readable === false,
    plateAlreadyInside: session.duplicates?.some((d) => d.blocks) ?? false,
  };
}
