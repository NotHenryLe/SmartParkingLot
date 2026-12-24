"use client";

/**
 * Session detail drawer - doc 06 section 7.2.
 *
 * Lives here rather than in the sessions page because a Next.js `page.tsx` may
 * only export a default; a shared component exported alongside it fails the
 * build. It is also used from the vehicle and review views.
 */

import { fmtDateTime, fmtDuration, fmtFee, labelise } from "@/lib/format";
import { CaptureImage } from "@/components/capture-image";
import { DuplicatePlates } from "@/components/duplicate-plates";
import { Standing, WhyLine } from "@/components/exit-answer";
import { Badge, Sheet } from "@/components/ui";
import { markedAt } from "@/lib/exit-answer";
import { holdReasonLabel, plateIssueLabel } from "@/lib/recognition";
import type { AppearanceVerdict, PlateIssue } from "@/lib/recognition-types";
import type { ParkingSession } from "@/lib/types";

const APPEARANCE: Record<AppearanceVerdict, { label: string; tone: "green" | "amber" | "red" | "slate" }> = {
  match: { label: "Vehicles look alike", tone: "green" },
  uncertain: { label: "Vehicles uncertain", tone: "amber" },
  mismatch: { label: "Vehicles look different", tone: "red" },
  unknown: { label: "Appearance unknown", tone: "slate" },
};

export function SessionSheet({
  session,
  onClose,
  onOpen,
}: {
  session: ParkingSession | null;
  onClose: () => void;
  /** Loads another session into this sheet, for a page that can. */
  onOpen?: (sessionId: number) => void;
}) {
  return (
    // Keyed, so that another session opened from this one starts at the top.
    <Sheet key={session?.id} open={Boolean(session)} onClose={onClose} title={`Session ${session?.id ?? ""}`}>
      {session && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3">
            <ImagePanel
              label="Entry"
              recognitionId={session.recognition_in_id}
              imageRef={session.image_in_ref}
              cropRef={session.plate_crop_in_ref}
              plate={session.plate_in}
              readable={session.plate_in_readable}
              issues={session.plate_in_issues}
              typed={session.plate_in_source === "manual"}
            />
            <ImagePanel
              label="Exit"
              recognitionId={session.recognition_out_id}
              imageRef={session.image_out_ref}
              cropRef={session.plate_crop_out_ref}
              plate={session.plate_out}
              readable={session.plate_out_readable}
              issues={session.plate_out_issues}
            />
          </div>

          <Outcome session={session} />
          {session.exit_verdict && <Standing verdict={session.exit_verdict} text={markedAt(session)} />}
          <WhyLine session={session} />
          <DuplicatePlates session={session} onOpen={onOpen} />

          {session.tag_plate && (
            <p className="text-center text-xs text-slate-500 dark:text-slate-400">
              Tag registered to <span className="font-mono">{session.tag_plate}</span> at entry
            </p>
          )}

          <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
            <Detail term="Status" value={labelise(session.status)} />
            <Detail term="Class" value={labelise(session.vehicle_class)} />
            <Detail
              term="Card kind"
              value={session.card_kind === "registered" ? "Registered tag" : labelise(session.card_kind)}
            />
            <Detail term="Card" value={session.card_uid ?? "—"} />
            <Detail term="Entry gate" value={session.entry_gate ?? "—"} />
            <Detail term="Exit gate" value={session.exit_gate ?? "—"} />
            <Detail term="Entry" value={fmtDateTime(session.entry_ts)} />
            <Detail term="Exit" value={fmtDateTime(session.exit_ts)} />
            <Detail term="Duration" value={fmtDuration(session.duration_s)} />
            <Detail term="Fee" value={fmtFee(session.fee)} />
            <Detail term="Slot" value={session.slot_code ?? "—"} />
            <Detail term="Link confidence" value={session.link_confidence ?? "—"} />
            <Detail term="Type" value={labelise(session.vehicle_type)} />
            <Detail term="Colour" value={labelise(session.color_name)} />
            <Detail term="Plate confidence" value={session.plate_in_conf?.toFixed(3) ?? "—"} />
            <Detail term="Original OCR" value={session.plate_in_original ?? "—"} />
          </dl>

          {session.plate_in_original && session.plate_in !== session.plate_in_original && (
            <p className="rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:bg-amber-950/30 dark:text-amber-300">
              An operator corrected this plate. The model originally read{" "}
              <strong>{session.plate_in_original}</strong>; the original is kept so the
              OCR error rate stays measurable.
            </p>
          )}
        </div>
      )}
    </Sheet>
  );
}

function Detail({ term, value }: { term: string; value: React.ReactNode }) {
  return (
    <div>
      <dt className="text-xs uppercase tracking-wide text-slate-500 dark:text-slate-400">{term}</dt>
      <dd className="font-medium text-slate-800 dark:text-slate-100">{value}</dd>
    </div>
  );
}

/** What the exit decided: the hold, the release, and how the two vehicles compared. */
function Outcome({ session }: { session: ParkingSession }) {
  const appearance = session.appearance_verdict ? APPEARANCE[session.appearance_verdict] : null;
  const released =
    session.released_by && session.released_at
      ? `Released by ${session.released_by} at ${fmtDateTime(session.released_at)}`
      : null;
  if (!appearance && !released && !session.held) return null;
  return (
    <div className="flex flex-wrap items-center gap-2">
      {session.held && session.exit_hold_reason && (
        <Badge tone="red">Held: {holdReasonLabel(session.exit_hold_reason)}</Badge>
      )}
      {appearance && (
        <Badge tone={appearance.tone}>
          {appearance.label}
          {session.appearance_score != null && ` (${session.appearance_score.toFixed(2)})`}
        </Badge>
      )}
      {released && <span className="text-xs text-slate-600 dark:text-slate-300">{released}</span>}
    </div>
  );
}

function ImagePanel({
  label,
  recognitionId,
  imageRef,
  cropRef,
  plate,
  readable,
  issues,
  typed = false,
}: {
  label: string;
  recognitionId?: number | null;
  imageRef: string | null;
  cropRef: string | null;
  plate: string | null;
  readable?: boolean | null;
  issues?: PlateIssue[];
  typed?: boolean;
}) {
  return (
    <div className="space-y-1 rounded-lg border border-slate-200 p-2 dark:border-slate-800">
      <CaptureImage label={label} recognitionId={recognitionId} imageRef={imageRef ?? cropRef} />
      <p className="text-center font-mono text-sm">{plate ?? "—"}</p>
      <div className="flex flex-wrap justify-center gap-1">
        {readable === false && <Badge tone="red">unreadable</Badge>}
        {readable === true && <Badge tone="green">readable</Badge>}
        {typed && <Badge tone="sky">Typed by staff</Badge>}
      </div>
      {issues && issues.length > 0 && (
        <p className="text-center text-xs text-slate-500 dark:text-slate-400">
          {issues.map(plateIssueLabel).join(" · ")}
        </p>
      )}
    </div>
  );
}
