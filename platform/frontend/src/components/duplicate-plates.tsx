"use client";

/**
 * The other sessions on this session's plate (spec 2026-12-23 sections 5.5 and 5.6): what a guard
 * needs to tell the two vehicles apart, and how each case ended. A copied plate agrees with the
 * vehicle that carries it, so only this card's own entry photo gives a thief away.
 */

import Link from "next/link";

import { insideNotice, look, settledLabel, whereaboutsLabel } from "@/lib/exit-answer";
import { fmtDateTime } from "@/lib/format";
import { isPlainClick } from "@/lib/plain-click";
import type { DuplicateOut } from "@/lib/recognition-types";
import type { ParkingSession, SessionStatus } from "@/lib/types";
import { CaptureImage } from "@/components/capture-image";
import { Badge } from "@/components/ui";

interface Props {
  session: Pick<ParkingSession, "id" | "duplicates" | "status">;
  /** Opens another session in place of following its link; a new tab still uses the link. */
  onOpen?: (sessionId: number) => void;
}

/** It renders nothing for a session whose plate was never on another one. */
export function DuplicatePlates({ session, onOpen }: Props) {
  const duplicates = session.duplicates ?? [];
  if (duplicates.length === 0) return null;
  const notice = insideNotice(duplicates);
  return (
    <div className="space-y-2">
      {notice && (
        <p className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-sm font-medium text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200">
          {notice}
        </p>
      )}
      <ul className="space-y-2">
        {duplicates.map((d) => (
          <Duplicate
            key={d.case_id}
            duplicate={d}
            sessionId={session.id}
            status={session.status}
            onOpen={onOpen}
          />
        ))}
      </ul>
    </div>
  );
}

function Duplicate({
  duplicate: d,
  sessionId,
  status,
  onOpen,
}: Pick<Props, "onOpen"> & {
  duplicate: DuplicateOut;
  /** These two are of the session the case is shown on; the duplicate has the other one's. */
  sessionId: number;
  status: SessionStatus;
}) {
  const vehicle = look(d.vehicle_type, d.color_name);
  return (
    <li className="grid gap-3 rounded-lg border border-slate-200 bg-white p-2 sm:grid-cols-2 dark:border-slate-800 dark:bg-slate-900">
      <CaptureImage
        label={`Session ${d.session_id}: entry capture`}
        recognitionId={d.recognition_in_id}
        imageRef={d.image_in_ref}
      />
      <div className="space-y-1 text-sm text-slate-700 dark:text-slate-300">
        <p className="font-mono text-lg tracking-widest text-slate-900 dark:text-slate-100">
          {d.plate ?? "UNKNOWN"}
        </p>
        <p>
          Entered {fmtDateTime(d.entry_ts)}
          {d.entry_gate && ` at ${d.entry_gate}`}
        </p>
        {vehicle && <p>{vehicle}</p>}
        <p className="flex flex-wrap gap-2">
          <Badge>{whereaboutsLabel(d.status)}</Badge>
          {d.closed_at !== null && <Badge>{settledLabel(d, sessionId, status)}</Badge>}
        </p>
        <p>
          <Link
            className="font-medium text-sky-700 underline dark:text-sky-400"
            href={`/admin/sessions?session=${d.session_id}`}
            onClick={(e) => {
              if (!onOpen || !isPlainClick(e)) return;
              e.preventDefault();
              onOpen(d.session_id);
            }}
          >
            Open session {d.session_id}
          </Link>
        </p>
      </div>
    </li>
  );
}
