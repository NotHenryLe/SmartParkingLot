"use client";

/**
 * Review queue - doc 06 section 7.3, FR-8.8.
 *
 * Keyboard-first, because this is a job someone does forty times in a row:
 * Enter confirms and advances, ArrowDown skips. Every correction is audited and
 * the original OCR value is preserved, so "how often was the model wrong" stays
 * answerable after the humans have tidied up.
 */

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useState } from "react";

import { api, can, tokens } from "@/lib/api";
import { useAdminEvents } from "@/lib/live";
import { LIST_REFETCH_MS, changesReviewQueue } from "@/lib/live-events";
import { HELD_QUERY_KEY, HeldVehicles, isHeldEvent } from "@/components/held-vehicles";
import { fmtDateTime, labelise } from "@/lib/format";
import { CaptureImage } from "@/components/capture-image";
import { DuplicatePlates } from "@/components/duplicate-plates";
import { ExitAnswer, WhyLine } from "@/components/exit-answer";
import { look } from "@/lib/exit-answer";
import { holdReasonLabel, plateIssueLabel } from "@/lib/recognition";
import { reviewBadges } from "@/lib/review-badges";
import {
  confirmNote,
  mayConfirm,
  mayRefocus,
  nextId,
  queueKey,
  selectCurrent,
  shortcutApplies,
} from "@/lib/review-selection";
import { Badge, Button, Card, ErrorNote, Spinner, inputClass } from "@/components/ui";
import type { Page, ParkingSession } from "@/lib/types";

const PLATE_INPUT_ID = "review-plate";

export default function ReviewPage() {
  const queryClient = useQueryClient();
  // A hold, a close or an answer changes the held panel. Which of them change the queue is
  // changesReviewQueue's to say; this page's own actions also refetch it themselves.
  useAdminEvents(
    useCallback(
      (event) => {
        if (isHeldEvent(event.type)) {
          void queryClient.invalidateQueries({ queryKey: HELD_QUERY_KEY });
        }
        const queued = queryClient.getQueryData<Page<ParkingSession>>(["review"])?.items ?? [];
        if (changesReviewQueue(event, queued.map((item) => item.id))) {
          void queryClient.invalidateQueries({ queryKey: ["review"] });
        }
      },
      [queryClient],
    ),
  );
  const queue = useQuery({
    queryKey: ["review"],
    queryFn: () => api.get<Page<ParkingSession>>("/api/v1/sessions/review?page_size=100"),
    // As the held list: without it, a hold missed while the socket was down leaves a vehicle
    // shown as parked, with the button that closes its session.
    refetchInterval: LIST_REFETCH_MS,
  });

  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  // The answers on their way, from the card below and from the held panel.
  const [answers, setAnswers] = useState(0);
  const [note, setNote] = useState<string | null>(null);

  const items = queue.data?.items ?? [];
  const ids = items.map((item) => item.id);

  // The current session is tracked by id (see lib/review-selection.ts): a refetch that adds or
  // drops other sessions must not turn it into a different one. Derived during render, from
  // the list the selection last saw.
  const [selection, setSelection] = useState<{ ids: number[]; id: number | null }>({
    ids: [],
    id: null,
  });
  if (ids.join(",") !== selection.ids.join(",")) {
    setSelection({ ids, id: selectCurrent(selection.ids, ids, selection.id) });
  }
  const currentId = selection.id;
  const current = items.find((item) => item.id === currentId);
  const index = current ? ids.indexOf(current.id) : 0;
  const isHeld = current?.held === true;
  const canConfirm = mayConfirm(current, { saving: busy, answers });
  const canAnswer = can(tokens.user()?.role, "operator");

  // Which mismatch badges to show (spec 2026-10-01 section 5.3). The tag badge
  // is the engine's stored verdict, not a compare of two display plates.
  const {
    barrierHeld,
    holdReason,
    tagOnAnotherVehicle,
    plainMismatch,
    entryUnreadable,
    plateAlreadyInside,
  } = reviewBadges(current);

  // The plate box starts from the OCR guess when the current session changes, and only then:
  // a refetch must not wipe what the operator is typing. The note below stays: it names its own
  // session, which the refetch after it has often just taken off the list.
  const [valueFor, setValueFor] = useState<number | null>(null);
  if ((current?.id ?? null) !== valueFor) {
    setValueFor(current?.id ?? null);
    setValue(current?.plate_in ?? "");
  }

  // After a queue item, Skip or Confirm is clicked, focus returns to the plate input, so the next
  // Enter confirms the session on screen instead of pressing that button again (plan 4e
  // decision 6). After the next paint, when the selection has rendered, and only if the operator
  // has not moved focus elsewhere since the action started (a slow Confirm, then a release note).
  const focusPlate = useCallback((atStart: Element | null) => {
    requestAnimationFrame(() => {
      const now = document.activeElement;
      const asTarget = (el: Element | null) => (el instanceof HTMLElement ? el : null);
      if (mayRefocus(asTarget(atStart), asTarget(now))) {
        document.getElementById(PLATE_INPUT_ID)?.focus();
      }
    });
  }, []);

  const advance = useCallback(() => {
    setSelection((s) => ({ ...s, id: nextId(s.ids, s.id) }));
    setNote(null);
  }, []);

  const confirm = useCallback(async () => {
    if (!current || !canConfirm) return;
    const startedOn = document.activeElement;
    setBusy(true);
    try {
      await api.patch(`/api/v1/sessions/${current.id}`, {
        plate_in: value.trim() || null,
        needs_review: false,
        // Correcting the plate resolves the mismatch it caused; a genuine
        // different-car mismatch is cleared by the operator separately.
        mismatch_flag: current.mismatch_flag ? false : undefined,
        note: "resolved from review queue",
      });
      // The refetch drops this session, and the selection moves to the one after it. A plate that
      // is also on another session keeps it here, and on screen.
      const { data, isSuccess } = await queue.refetch();
      setNote(confirmNote(current.id, isSuccess ? data.items.map((item) => item.id) : null));
    } catch (exc) {
      setNote(`Session ${current.id}: ${exc instanceof Error ? exc.message : "Update failed"}`);
    } finally {
      setBusy(false);
      focusPlate(startedOn);
    }
  }, [current, value, canConfirm, queue, focusPlate]);

  const waitForAnswer = (work: Promise<void>) => {
    setAnswers((n) => n + 1);
    void work.finally(() => setAnswers((n) => n - 1));
  };

  const answered = async (id: number, failure: string | null, startedOn: Element | null) => {
    setNote(failure && `Session ${id}: ${failure}`);
    await queue.refetch();
    focusPlate(startedOn);
  };

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      // Enter in another field (a release note, say) or on a button is that control's own.
      const target = event.target instanceof HTMLElement ? event.target : null;
      if (!shortcutApplies(target, PLATE_INPUT_ID)) return;
      const action = queueKey(event);
      if (action === null) return;
      event.preventDefault();
      if (action === "confirm") void confirm();
      else advance();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [confirm, advance]);

  if (queue.isLoading) return <Spinner />;
  // TanStack keeps the last data when a refresh fails: show the error above it, never instead, so
  // that nothing typed is lost.
  if (queue.error && !queue.data) return <ErrorNote error={queue.error} />;

  const noteLine = note && (
    <span role="status" className="text-xs text-slate-500 dark:text-slate-400">
      {note}
    </span>
  );

  return (
    <div className="space-y-4">
      <header>
        <h1 className="text-xl font-bold text-slate-900 dark:text-slate-100">Review queue</h1>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          {items.length} session(s) awaiting admin ·{" "}
          <kbd className="rounded border border-slate-200 px-1 dark:border-slate-700">Enter</kbd> confirm ·{" "}
          <kbd className="rounded border border-slate-200 px-1 dark:border-slate-700">↓</kbd> next
        </p>
      </header>

      {queue.error && <ErrorNote error={queue.error} />}
      <HeldVehicles onAnswer={waitForAnswer} />

      {items.length === 0 ? (
        <Card>
          <p className="py-8 text-center text-sm text-slate-500 dark:text-slate-400">
            Nothing to review. Every plate was read confidently and no exit mismatched.
          </p>
          {noteLine}
        </Card>
      ) : (
        <div className="grid gap-4 lg:grid-cols-3">
          <Card className="lg:col-span-2" title={`Session ${current?.id} · ${index + 1} of ${items.length}`}>
            {current && (
              <div className="space-y-4">
                <div className="grid gap-3 sm:grid-cols-2">
                  <CaptureImage
                    label="Entry capture"
                    recognitionId={current.recognition_in_id}
                    imageRef={current.plate_crop_in_ref ?? current.image_in_ref}
                    fallback={look(current.vehicle_type, current.color_name)}
                  />
                  <CaptureImage
                    label="Exit capture"
                    recognitionId={current.recognition_out_id}
                    imageRef={current.plate_crop_out_ref ?? current.image_out_ref}
                    fallback={look(current.vehicle_type_out, current.color_name_out)}
                  />
                </div>

                <div className="flex flex-wrap gap-2">
                  {current.needs_review && <Badge tone="amber">needs review</Badge>}
                  {barrierHeld && (
                    <Badge tone="red">
                      {holdReason ? `${holdReasonLabel(holdReason)} — barrier held` : "barrier held"}
                    </Badge>
                  )}
                  {/* The hold's own badge already says it. */}
                  {plateAlreadyInside && holdReason !== "duplicate_plate" && (
                    <Badge tone="red">{holdReasonLabel("duplicate_plate")}</Badge>
                  )}
                  {/* ExitAnswer says it to those who can answer, and shows viewers nothing. */}
                  {!canAnswer && current.exit_verdict === "wrong_vehicle" && (
                    <Badge tone="red">Wrong vehicle</Badge>
                  )}
                  {entryUnreadable && (
                    <Badge
                      tone="amber"
                      title={(current.plate_in_issues ?? []).map(plateIssueLabel).join(" · ") || undefined}
                    >
                      Entry plate unreadable
                    </Badge>
                  )}
                  {tagOnAnotherVehicle && <Badge tone="amber">tag on another vehicle</Badge>}
                  {plainMismatch && <Badge tone="red">plate mismatch</Badge>}
                  {current.sim && <Badge tone="violet">simulated</Badge>}
                  {current.vehicle_class && <Badge tone="sky">{labelise(current.vehicle_class)}</Badge>}
                  {current.card_kind === "registered" && <Badge tone="violet">registered tag</Badge>}
                  <Badge>{labelise(current.status)}</Badge>
                </div>

                {/* A held vehicle has all of this in the panel above. */}
                {!isHeld && (
                  <>
                    <WhyLine session={current} />
                    <DuplicatePlates session={current} />
                    <ExitAnswer
                      session={current}
                      onDone={(failure, startedOn) => answered(current.id, failure, startedOn)}
                      onAnswer={waitForAnswer}
                    />
                  </>
                )}

                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">
                    Plate (entry) — the OCR guess is pre-filled
                  </label>
                  <input
                    id={PLATE_INPUT_ID}
                    className={`${inputClass} font-mono text-2xl tracking-widest`}
                    value={value}
                    onChange={(e) => setValue(e.target.value.toUpperCase())}
                    autoFocus
                  />
                  <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                    Model read:{" "}
                    <span className="font-mono">
                      {current.plate_in_original ?? current.plate_in ?? "UNKNOWN"}
                    </span>{" "}
                    (confidence {current.plate_in_conf?.toFixed(3) ?? "—"}). Exit read:{" "}
                    <span className="font-mono">{current.plate_out ?? "—"}</span>
                    {current.tag_plate && (
                      <>
                        . Tag registered at entry to:{" "}
                        <span className="font-mono">{current.tag_plate}</span>
                      </>
                    )}
                  </p>
                </div>

                <div className="flex items-center gap-2">
                  <Button variant="primary" onClick={confirm} disabled={!canConfirm}>
                    Confirm and next
                  </Button>
                  <Button
                    onClick={() => {
                      advance();
                      focusPlate(document.activeElement);
                    }}
                  >
                    Skip
                  </Button>
                  {isHeld && (
                    <span className="text-xs text-rose-700 dark:text-rose-300">
                      The vehicle is held at the barrier: answer in the Held at exit panel above.
                    </span>
                  )}
                  {noteLine}
                </div>
              </div>
            )}
          </Card>

          <Card title="Queue">
            <ul className="max-h-[36rem] space-y-1 overflow-y-auto">
              {items.map((item) => (
                <li key={item.id}>
                  <button
                    onClick={() => {
                      setSelection((s) => ({ ...s, id: item.id }));
                      setNote(null);
                      focusPlate(document.activeElement);
                    }}
                    className={[
                      "flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-left text-sm",
                      item.id === currentId
                        ? "bg-sky-50 text-sky-800 dark:bg-sky-950/50 dark:text-sky-200"
                        : "hover:bg-slate-100 dark:hover:bg-slate-800",
                    ].join(" ")}
                  >
                    <span className="font-mono">{item.plate_in ?? "UNKNOWN"}</span>
                    <span className="text-xs text-slate-500 dark:text-slate-400">{fmtDateTime(item.created_at)}</span>
                  </button>
                </li>
              ))}
            </ul>
          </Card>
        </div>
      )}
    </div>
  );
}
