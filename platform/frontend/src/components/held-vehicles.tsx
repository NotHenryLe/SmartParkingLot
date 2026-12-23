"use client";

/**
 * Vehicles held at the exit (specs 2026-11-24 section 7.3 and 2026-12-23 section 5.6): the barrier
 * stays down until an operator opens it. Both captures sit side by side, with why the vehicle is
 * held, and every hold asks the same question: is this the right vehicle?
 */

import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { api, can, tokens } from "@/lib/api";
import { look } from "@/lib/exit-answer";
import { LIST_REFETCH_MS } from "@/lib/live-events";
import { heldLabel, holdReasonLabel, plateIssueLabel } from "@/lib/recognition";
import type { AppearanceVerdict, PlateIssue, SessionOut } from "@/lib/recognition-types";
import { showsVerdict } from "@/lib/review-badges";
import { CaptureImage } from "@/components/capture-image";
import { DuplicatePlates } from "@/components/duplicate-plates";
import { ExitAnswer, WhyLine } from "@/components/exit-answer";
import { Badge, Card, ErrorNote } from "@/components/ui";

export const HELD_QUERY_KEY = ["held-sessions"] as const;

/** How long the notice of a refused answer stays up. */
const NOTICE_TTL_MS = 20_000;

/** Live events after which the held list is stale. */
export function isHeldEvent(type: string): boolean {
  return ["session_held", "session_closed", "session_answered", "duplicate_plate"].includes(type);
}

const VERDICT: Record<AppearanceVerdict, { label: string; tone: "green" | "amber" | "red" | "slate" }> = {
  match: { label: "Vehicles look alike", tone: "green" },
  uncertain: { label: "Vehicles uncertain", tone: "amber" },
  mismatch: { label: "Vehicles look different", tone: "red" },
  unknown: { label: "Appearance unknown", tone: "slate" },
};

function PlateLine({
  side,
  plate,
  readable,
  issues,
}: {
  side: string;
  plate: string | null;
  readable: boolean | null | undefined;
  issues: PlateIssue[];
}) {
  return (
    <div className="space-y-1">
      <p className="text-xs uppercase text-slate-500 dark:text-slate-400">{side}</p>
      <p className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-lg tracking-widest text-slate-900 dark:text-slate-100">
          {plate ?? "UNKNOWN"}
        </span>
        {readable === false ? (
          <Badge tone="red">unreadable</Badge>
        ) : readable === true ? (
          <Badge tone="green">readable</Badge>
        ) : null}
      </p>
      {issues.length > 0 && (
        <p className="text-xs text-slate-500 dark:text-slate-400">{issues.map(plateIssueLabel).join(" · ")}</p>
      )}
    </div>
  );
}

function HeldCard({
  session,
  canAnswer,
  now,
  onDone,
  onAnswer,
}: {
  session: SessionOut;
  canAnswer: boolean;
  now: Date;
  onDone: (failure: string | null) => Promise<unknown>;
  onAnswer?: (work: Promise<void>) => void;
}) {
  const verdict = VERDICT[session.appearance_verdict ?? "unknown"];
  return (
    <li className="space-y-3 rounded-xl border border-rose-200 bg-rose-50/50 p-3 dark:border-rose-900 dark:bg-rose-950/20">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-semibold text-slate-900 dark:text-slate-100">Session {session.id}</span>
        {session.exit_hold_reason && <Badge tone="red">{holdReasonLabel(session.exit_hold_reason)}</Badge>}
        {showsVerdict(session.exit_hold_reason) && <Badge tone={verdict.tone}>{verdict.label}</Badge>}
        {session.exit_gate && <Badge>{session.exit_gate}</Badge>}
        <Badge tone="amber">{heldLabel(session.held_at, now)}</Badge>
        {session.sim && <Badge tone="violet">simulated</Badge>}
        {/* ExitAnswer says it to those who can answer, and shows viewers nothing. */}
        {!canAnswer && session.exit_verdict === "wrong_vehicle" && <Badge tone="red">Wrong vehicle</Badge>}
      </div>

      <div className="grid gap-3 sm:grid-cols-2">
        <div className="space-y-2">
          <CaptureImage
            label="Entry capture"
            recognitionId={session.recognition_in_id}
            imageRef={session.image_in_ref}
            fallback={look(session.vehicle_type, session.color_name)}
          />
          <PlateLine
            side="Entry plate"
            plate={session.plate_in}
            readable={session.plate_in_readable}
            issues={session.plate_in_issues}
          />
        </div>
        <div className="space-y-2">
          <CaptureImage
            label="Exit capture"
            recognitionId={session.recognition_out_id}
            imageRef={session.image_out_ref}
            fallback={look(session.vehicle_type_out, session.color_name_out)}
          />
          <PlateLine
            side="Exit plate"
            plate={session.plate_out}
            readable={session.plate_out_readable}
            issues={session.plate_out_issues}
          />
        </div>
      </div>

      <WhyLine session={session} />
      <DuplicatePlates session={session} />
      <ExitAnswer session={session} onDone={onDone} onAnswer={onAnswer} />
    </li>
  );
}

/** The "Held at exit" panel. It renders nothing while no vehicle is held. `onAnswer` is
 * ExitAnswer's, for a page that has to wait for the answers given here. */
export function HeldVehicles({ onAnswer }: { onAnswer?: (work: Promise<void>) => void }) {
  // The live events of isHeldEvent invalidate HELD_QUERY_KEY.
  const held = useQuery({
    queryKey: HELD_QUERY_KEY,
    queryFn: ({ signal }) => api.get<SessionOut[]>("/api/v1/sessions/held", signal),
    refetchInterval: LIST_REFETCH_MS,
  });
  const [notice, setNotice] = useState<string | null>(null);
  const canAnswer = can(tokens.user()?.role, "operator");
  // The "held for" durations tick without a refetch.
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 30_000);
    return () => clearInterval(timer);
  }, []);
  const items = held.data ?? [];
  // The notice expires (plan 4e decision 7), and stays until then also when its session leaves the
  // list: "already released" is the answer to a guard who wanted the barrier kept closed. A newer
  // notice restarts the clock.
  useEffect(() => {
    if (notice === null) return;
    const timer = setTimeout(() => setNotice(null), NOTICE_TTL_MS);
    return () => clearTimeout(timer);
  }, [notice]);

  // TanStack keeps the last data when a refresh fails: show the error above it, never instead.
  if (held.error && !held.data) return <ErrorNote error={held.error} />;
  if (items.length === 0 && !notice) return null;

  return (
    <Card
      title="Held at exit"
      action={<Badge tone="red">{items.length} held</Badge>}
      className="border-rose-300 dark:border-rose-800"
    >
      {held.error && <ErrorNote error={held.error} />}
      {notice && (
        <p
          role="alert"
          className="mb-3 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800 dark:bg-amber-950/40 dark:text-amber-300"
        >
          {notice}
        </p>
      )}
      <ul className="space-y-3">
        {items.map((session) => (
          <HeldCard
            key={session.id}
            session={session}
            canAnswer={canAnswer}
            now={now}
            onDone={(failure) => {
              setNotice(failure ? `Session ${session.id}: ${failure}` : null);
              return held.refetch();
            }}
            onAnswer={onAnswer}
          />
        ))}
      </ul>
    </Card>
  );
}
