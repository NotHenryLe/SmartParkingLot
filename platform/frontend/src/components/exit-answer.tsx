"use client";

/**
 * The one question about a vehicle at the exit: may it leave with this driver (spec 2026-12-23
 * section 5.6)? It is asked while the vehicle is held, while it is parked with its plate also on
 * another session, and after it left with a warning. lib/exit-answer.ts decides which of these
 * a session is in and which answers are still open. Only the release opens a barrier.
 */

import { useState } from "react";

import { api, can, tokens } from "@/lib/api";
import {
  type AnswerMode,
  type AnswerableSession,
  answerMode,
  markedBy,
  offeredAnswers,
} from "@/lib/exit-answer";
import { releaseBody } from "@/lib/recognition";
import type { ExitVerdict } from "@/lib/recognition-types";
import type { ParkingSession } from "@/lib/types";
import { Badge, Button, inputClass } from "@/components/ui";

const hintClass = "text-xs text-slate-500 dark:text-slate-400";

interface Props {
  session: AnswerableSession;
  /** Called after every attempt, with the failure's text when there was one, and what had the
   * focus when the answer was given. It resolves once the lists have been read again. */
  onDone: (failure: string | null, startedOn: Element | null) => Promise<unknown>;
  /** Called as an answer is sent, with a promise that lasts until onDone has finished. */
  onAnswer?: (work: Promise<void>) => void;
}

/** It renders nothing for viewers, or when there is nothing to ask. */
export function ExitAnswer({ session, ...callbacks }: Props) {
  const mode = answerMode(session);
  if (mode === "none" || !can(tokens.user()?.role, "operator")) return null;
  // Keyed, so that a typed note never carries over to another session, or to another question
  // when a second guard answers: a note is what allows opening for a vehicle marked wrong.
  return <AnswerForm key={`${session.id}-${mode}`} session={session} mode={mode} {...callbacks} />;
}

function AnswerForm({ session, mode, onDone, onAnswer }: Props & { mode: AnswerMode }) {
  const [note, setNote] = useState("");
  const [plateOut, setPlateOut] = useState("");
  const [busy, setBusy] = useState(false);

  async function attempt(action: string, body: object) {
    const startedOn = document.activeElement;
    setBusy(true);
    let failure: string | null = null;
    try {
      await api.post(`/api/v1/sessions/${session.id}/${action}`, body);
      setNote("");
      setPlateOut("");
    } catch (exc) {
      // A 409 means another guard was first: the refetch changes or removes this form, so the
      // parent keeps the reason.
      failure = exc instanceof Error ? exc.message : "The answer was not saved";
    } finally {
      setBusy(false);
      await onDone(failure, startedOn);
    }
  }
  function send(action: string, body: object) {
    const work = attempt(action, body);
    onAnswer?.(work);
  }
  const release = () => send("release", releaseBody(note, plateOut));
  const answer = (verdict: ExitVerdict | null) =>
    send("exit-verdict", { verdict, ...releaseBody(note, "") });
  const checked = () => send("duplicate-checked", releaseBody(note, ""));

  const offered = offeredAnswers(session);
  const marked = markedBy(session);

  const noteInput = (
    <input
      className={inputClass}
      placeholder={mode === "held_wrong" ? "Note (required to open)" : "Note (optional)"}
      aria-label={`Note for session ${session.id}`}
      maxLength={256}
      value={note}
      onChange={(e) => setNote(e.target.value)}
    />
  );
  const wrongVehicle = (label: string) => (
    <Button onClick={() => answer("wrong_vehicle")} disabled={busy}>
      {label}
    </Button>
  );
  const undo = (
    <Button variant="ghost" onClick={() => answer(null)} disabled={busy}>
      Undo
    </Button>
  );

  return (
    <div className="space-y-2 border-t border-slate-200 pt-3 dark:border-slate-800">
      {mode === "held" && (
        <>
          <div className="grid gap-2 sm:grid-cols-2">
            {noteInput}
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
              Right vehicle: open
            </Button>
            {wrongVehicle("Wrong vehicle: keep closed")}
            <span className={hintClass}>Your answer is recorded under your name.</span>
          </div>
        </>
      )}

      {mode === "held_wrong" && (
        <>
          <Standing verdict="wrong_vehicle" text={`${marked} The barrier stays closed.`} />
          {noteInput}
          <div className="flex flex-wrap items-center gap-2">
            <Button onClick={release} disabled={busy || !note.trim()}>
              Open with a note
            </Button>
            {undo}
          </div>
        </>
      )}

      {mode === "parked" && (
        <>
          {!offered.includes("right_vehicle") && (
            <p className="text-sm text-slate-700 dark:text-slate-300">
              Checked: right vehicle. The other vehicle is still to be checked.
            </p>
          )}
          {noteInput}
          <div className="flex flex-wrap items-center gap-2">
            {offered.includes("right_vehicle") && (
              <Button onClick={checked} disabled={busy}>
                Checked: right vehicle
              </Button>
            )}
            {wrongVehicle("Wrong vehicle")}
          </div>
        </>
      )}

      {mode === "parked_wrong" && (
        <>
          <Standing verdict="wrong_vehicle" text={`${marked} It will be held at the exit.`} />
          {undo}
        </>
      )}

      {mode === "left" && (
        <>
          {session.exit_verdict && <Standing verdict={session.exit_verdict} text={marked} />}
          {noteInput}
          <div className="flex flex-wrap items-center gap-2">
            {offered.includes("right_vehicle") && (
              <Button onClick={() => answer("right_vehicle")} disabled={busy}>
                Right vehicle
              </Button>
            )}
            {offered.includes("wrong_vehicle") && wrongVehicle("Wrong vehicle")}
            <span className={hintClass}>The vehicle has left. This only records your answer.</span>
          </div>
        </>
      )}
    </div>
  );
}

/** Why the two vehicles were judged as they were. Nothing for a session without reasons. */
export function WhyLine({ session }: { session: Pick<ParkingSession, "appearance_reasons"> }) {
  const reasons = session.appearance_reasons ?? [];
  if (reasons.length === 0) return null;
  return (
    <p className="text-sm text-slate-700 dark:text-slate-300">
      <span className="font-semibold">Why:</span> {reasons.join(" · ")}
    </p>
  );
}

/** The answer that stands, and who gave it. */
export function Standing({ verdict, text }: { verdict: ExitVerdict; text: string }) {
  return (
    <p className="flex flex-wrap items-center gap-2 text-sm text-slate-700 dark:text-slate-300">
      {verdict === "wrong_vehicle" ? (
        <Badge tone="red">Wrong vehicle</Badge>
      ) : (
        <Badge tone="green">Right vehicle</Badge>
      )}
      {text}
    </p>
  );
}
