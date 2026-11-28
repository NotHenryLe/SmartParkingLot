"use client";

/**
 * Vehicles held at the exit (spec 2026-11-24 section 7.3): the barrier stays down until an
 * operator releases the vehicle. Both captures sit side by side so the operator can judge
 * them, and a release can carry a note and a typed exit plate.
 */

import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { api, can, tokens } from "@/lib/api";
import { heldFor, holdReasonLabel, plateIssueLabel, releaseBody } from "@/lib/recognition";
import type { AppearanceVerdict, PlateIssue, SessionOut } from "@/lib/recognition-types";
import { CaptureImage } from "@/components/capture-image";
import { Badge, Button, Card, ErrorNote, inputClass } from "@/components/ui";

export const HELD_QUERY_KEY = ["held-sessions"] as const;

/** How long a failed-release notice stays up. */
const NOTICE_TTL_MS = 20_000;

/** Live events after which the held list is stale. */
export function isHeldEvent(type: string): boolean {
  return type === "session_held" || type === "session_closed";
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

function ReleaseForm({
  session,
  onDone,
}: {
  session: SessionOut;
  /** Called after every attempt, with the failure's text when there was one. */
  onDone: (failure: string | null) => void;
}) {
  const [note, setNote] = useState("");
  const [plateOut, setPlateOut] = useState("");
  const [busy, setBusy] = useState(false);

  async function release() {
    setBusy(true);
    let failure: string | null = null;
    try {
      await api.post(`/api/v1/sessions/${session.id}/release`, releaseBody(note, plateOut));
    } catch (exc) {
      // A 409 means someone released first: the card goes away on the refetch, so the
      // panel keeps the reason.
      failure = exc instanceof Error ? exc.message : "Release failed";
    } finally {
      setBusy(false);
      onDone(failure);
    }
  }

  return (
    <div className="space-y-2 border-t border-slate-200 pt-3 dark:border-slate-800">
      <div className="grid gap-2 sm:grid-cols-2">
        <input
          className={inputClass}
          placeholder="Note (optional)"
          aria-label={`Release note for session ${session.id}`}
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
        <input
          className={`${inputClass} font-mono tracking-widest`}
          placeholder="Exit plate, if typed (optional)"
          aria-label={`Exit plate for session ${session.id}`}
          value={plateOut}
          onChange={(e) => setPlateOut(e.target.value.toUpperCase())}
        />
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="primary" onClick={release} disabled={busy}>
          Release
        </Button>
        <span className="text-xs text-slate-500 dark:text-slate-400">
          Opens the barrier. Recorded under your name.
        </span>
      </div>
    </div>
  );
}

function HeldCard({
  session,
  canRelease,
  now,
  onDone,
}: {
  session: SessionOut;
  canRelease: boolean;
  now: Date;
  onDone: (failure: string | null) => void;
}) {
  const verdict = VERDICT[session.appearance_verdict ?? "unknown"];
  return (
    <li className="space-y-3 rounded-xl border border-rose-200 bg-rose-50/50 p-3 dark:border-rose-900 dark:bg-rose-950/20">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-semibold text-slate-900 dark:text-slate-100">Session {session.id}</span>
        {session.exit_hold_reason && <Badge tone="red">{holdReasonLabel(session.exit_hold_reason)}</Badge>}
        <Badge tone={verdict.tone}>{verdict.label}</Badge>
        {session.exit_gate && <Badge>{session.exit_gate}</Badge>}
        {session.held_at && <Badge tone="amber">Held for {heldFor(session.held_at, now)}</Badge>}
        {session.sim && <Badge tone="violet">simulated</Badge>}
      </div>

      <div className="grid gap-3 sm:grid-cols-2">
        <div className="space-y-2">
          <CaptureImage
            label="Entry capture"
            recognitionId={session.recognition_in_id}
            imageRef={session.image_in_ref}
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
          />
          <PlateLine
            side="Exit plate"
            plate={session.plate_out}
            readable={session.plate_out_readable}
            issues={session.plate_out_issues}
          />
        </div>
      </div>

      {canRelease && <ReleaseForm session={session} onDone={onDone} />}
    </li>
  );
}

/** The "Held at exit" panel. It renders nothing while no vehicle is held. */
export function HeldVehicles() {
  // A session_held or session_closed event invalidates HELD_QUERY_KEY (see isHeldEvent).
  const held = useQuery({
    queryKey: HELD_QUERY_KEY,
    queryFn: ({ signal }) => api.get<SessionOut[]>("/api/v1/sessions/held", signal),
    refetchInterval: 15_000,
  });
  const [notice, setNotice] = useState<string | null>(null);
  const [noticeSession, setNoticeSession] = useState<number | null>(null);
  const canRelease = can(tokens.user()?.role, "operator");
  // The "held for" durations tick without a refetch.
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 30_000);
    return () => clearInterval(timer);
  }, []);
  const items = held.data ?? [];
  // A notice names a session; once that session has left the held list the notice is stale.
  const noticeId = noticeSession !== null && items.some((s) => s.id === noticeSession) ? noticeSession : null;
  useEffect(() => {
    if (noticeSession !== null && held.data && noticeId === null) {
      setNotice(null);
      setNoticeSession(null);
    }
  }, [noticeSession, noticeId, held.data]);
  // It also expires, so it cannot outlive a held list that never loads (plan 4e decision 7). A
  // newer notice restarts the clock.
  useEffect(() => {
    if (notice === null) return;
    const timer = setTimeout(() => {
      setNotice(null);
      setNoticeSession(null);
    }, NOTICE_TTL_MS);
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
            canRelease={canRelease}
            now={now}
            onDone={(failure) => {
              setNotice(failure ? `Session ${session.id}: ${failure}` : null);
              setNoticeSession(failure ? session.id : null);
              void held.refetch();
            }}
          />
        ))}
      </ul>
    </Card>
  );
}
