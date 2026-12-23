"use client";

/**
 * The one question about a vehicle at the exit: may it leave with this driver (spec 2026-12-23
 * section 5.6)? It is asked while the vehicle is held, while it is parked with its plate also on
 * another session, and after it left with a warning. lib/exit-answer.ts decides which of these
 * a session is in and which answers are still open. Only the release opens a barrier. A parked
 * vehicle may also turn out to have left long ago: its session is then closed by force.
 */

import { useState } from "react";

import { api, can, tokens } from "@/lib/api";
import {
  type AnswerMode,
  type AnswerableSession,
  answerMode,
  bayLabel,
  closeBody,
  markedBy,
  offeredAnswers,
  offersClose,
} from "@/lib/exit-answer";
import { releaseBody } from "@/lib/recognition";
import type { ExitVerdict } from "@/lib/recognition-types";
import type { ParkingSession } from "@/lib/types";
import { Badge, Button, inputClass } from "@/components/ui";

const hintClass = "text-xs text-slate-500 dark:text-slate-400";
const textClass = "text-sm text-slate-700 dark:text-slate-300";

interface Props {
  session: AnswerableSession & Pick<ParkingSession, "mismatch_flag"> & Partial<Pick<ParkingSession, "slot_code">>;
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

  async function attempt(request: () => Promise<unknown>) {
    const startedOn = document.activeElement;
    setBusy(true);
    let failure: string | null = null;
    try {
      await request();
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
  function send(request: () => Promise<unknown>) {
    const work = attempt(request);
    onAnswer?.(work);
  }
  const path = `/api/v1/sessions/${session.id}`;
  const post = (action: string, body: object) => send(() => api.post(`${path}/${action}`, body));
  const release = () => post("release", releaseBody(note, plateOut));
  const answer = (verdict: ExitVerdict | null) =>
    post("exit-verdict", { verdict, ...releaseBody(note, "") });
  const checked = () => post("duplicate-checked", releaseBody(note, ""));
  const close = () => send(() => api.patch(path, closeBody(session, note)));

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

  const bay = <p className={textClass}>{bayLabel(session)}</p>;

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
          {bay}
          {!offered.includes("right_vehicle") && (
            <p className={textClass}>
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
          {bay}
          {noteInput}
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

      {offersClose(session) && <CloseSession id={session.id} busy={busy} onClose={close} />}
    </div>
  );
}

/**
 * Closes the session of a vehicle that is not in the lot (spec section 5.5). It cannot be undone,
 * so it asks once more. The focus then goes to Cancel, and from there back to the first button:
 * neither Enter pressed twice nor one held down closes a session.
 */
function CloseSession({ id, busy, onClose }: { id: number; busy: boolean; onClose: () => void }) {
  const [step, setStep] = useState<"start" | "asking" | "cancelled">("start");
  if (step !== "asking") {
    return (
      <Button onClick={() => setStep("asking")} disabled={busy} autoFocus={step === "cancelled"}>
        Not in the lot: close this session
      </Button>
    );
  }
  return (
    <div className="space-y-2 rounded-lg border border-rose-300 p-3 dark:border-rose-800">
      <p className={textClass}>
        This ends session {id}, charges its fee and cannot be undone. No barrier opens.
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="danger" onClick={onClose} disabled={busy}>
          Close session {id}
        </Button>
        <Button onClick={() => setStep("cancelled")} disabled={busy} autoFocus>
          Cancel
        </Button>
      </div>
    </div>
  );
}

/** Why the two vehicles were judged as they were. Nothing for a session without reasons. */
export function WhyLine({ session }: { session: Pick<ParkingSession, "appearance_reasons"> }) {
  const reasons = session.appearance_reasons ?? [];
  if (reasons.length === 0) return null;
  return (
    <p className={textClass}>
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
