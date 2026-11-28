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

import type { ParkingSession } from "@/lib/types";

type Facts = Pick<ParkingSession, "mismatch_flag" | "status" | "plate_out" | "tag_mismatch"> &
  Partial<Pick<ParkingSession, "plate_in_readable">>;

export interface ReviewBadges {
  /** An exit plate mismatched: the barrier is held until a manual release. */
  barrierHeld: boolean;
  /** The registered tag entered on a vehicle that is not its own. */
  tagOnAnotherVehicle: boolean;
  /** Any other mismatch_flag, e.g. one left after a manual release. */
  plainMismatch: boolean;
  /** The entry plate could not be read (plan 4d): an operator types it. */
  entryUnreadable: boolean;
}

export function reviewBadges(session: Facts | undefined): ReviewBadges {
  if (!session) return { barrierHeld: false, tagOnAnotherVehicle: false, plainMismatch: false, entryUnreadable: false };
  const barrierHeld =
    session.mismatch_flag && session.status === "open" && Boolean(session.plate_out);
  const tagOnAnotherVehicle = session.tag_mismatch;
  return {
    barrierHeld,
    tagOnAnotherVehicle,
    plainMismatch: session.mismatch_flag && !barrierHeld && !tagOnAnotherVehicle,
    entryUnreadable: session.plate_in_readable === false,
  };
}
