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

import { api } from "@/lib/api";
import { useAdminEvents } from "@/lib/live";
import { HELD_QUERY_KEY, HeldVehicles, isHeldEvent } from "@/components/held-vehicles";
import { fmtDateTime, labelise } from "@/lib/format";
import { plateIssueLabel } from "@/lib/recognition";
import { reviewBadges } from "@/lib/review-badges";
import { Badge, Button, Card, ErrorNote, Spinner, inputClass } from "@/components/ui";
import type { Page, ParkingSession } from "@/lib/types";

export default function ReviewPage() {
  const queryClient = useQueryClient();
  // A hold or a close changes the held panel; a release also changes the queue below it.
  useAdminEvents(
    useCallback(
      (event) => {
        if (isHeldEvent(event.type)) {
          void queryClient.invalidateQueries({ queryKey: HELD_QUERY_KEY });
          void queryClient.invalidateQueries({ queryKey: ["review"] });
        }
      },
      [queryClient],
    ),
  );
  const queue = useQuery({
    queryKey: ["review"],
    queryFn: () => api.get<Page<ParkingSession>>("/api/v1/sessions/review?page_size=100"),
  });

  const [index, setIndex] = useState(0);
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  const items = queue.data?.items ?? [];
  const current = items[index];

  // Which mismatch badges to show (spec 2026-10-01 section 5.3). The tag badge
  // is the engine's stored verdict, not a compare of two display plates.
  const { barrierHeld, tagOnAnotherVehicle, plainMismatch, entryUnreadable } = reviewBadges(current);

  useEffect(() => {
    setValue(current?.plate_in ?? "");
  }, [current]);

  const advance = useCallback(() => {
    setIndex((i) => Math.min(i + 1, Math.max(0, items.length - 1)));
    setNote(null);
  }, [items.length]);

  const confirm = useCallback(async () => {
    if (!current || busy) return;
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
      setNote(`Session ${current.id} resolved.`);
      await queue.refetch();
      advance();
    } catch (exc) {
      setNote(exc instanceof Error ? exc.message : "Update failed");
    } finally {
      setBusy(false);
    }
  }, [current, value, busy, queue, advance]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Enter") {
        event.preventDefault();
        void confirm();
      } else if (event.key === "ArrowDown") {
        event.preventDefault();
        advance();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [confirm, advance]);

  if (queue.isLoading) return <Spinner />;
  if (queue.error) return <ErrorNote error={queue.error} />;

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

      <HeldVehicles />

      {items.length === 0 ? (
        <Card>
          <p className="py-8 text-center text-sm text-slate-500 dark:text-slate-400">
            Nothing to review. Every plate was read confidently and no exit mismatched.
          </p>
        </Card>
      ) : (
        <div className="grid gap-4 lg:grid-cols-3">
          <Card className="lg:col-span-2" title={`Session ${current?.id} · ${index + 1} of ${items.length}`}>
            {current && (
              <div className="space-y-4">
                <div className="grid gap-3 sm:grid-cols-2">
                  <Crop label="Entry plate crop" src={current.plate_crop_in_ref ?? current.image_in_ref} />
                  <Crop label="Exit plate crop" src={current.plate_crop_out_ref ?? current.image_out_ref} />
                </div>

                <div className="flex flex-wrap gap-2">
                  {current.needs_review && <Badge tone="amber">needs review</Badge>}
                  {barrierHeld && <Badge tone="red">plate mismatch — barrier held</Badge>}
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

                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">
                    Plate (entry) — the OCR guess is pre-filled
                  </label>
                  <input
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
                  <Button variant="primary" onClick={confirm} disabled={busy}>
                    Confirm and next
                  </Button>
                  <Button onClick={advance}>Skip</Button>
                  {note && <span className="text-xs text-slate-500 dark:text-slate-400">{note}</span>}
                </div>
              </div>
            )}
          </Card>

          <Card title="Queue">
            <ul className="max-h-[36rem] space-y-1 overflow-y-auto">
              {items.map((item, position) => (
                <li key={item.id}>
                  <button
                    onClick={() => setIndex(position)}
                    className={[
                      "flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-left text-sm",
                      position === index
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

function Crop({ label, src }: { label: string; src: string | null }) {
  return (
    <figure className="rounded-lg border border-slate-200 p-2 dark:border-slate-800">
      <figcaption className="mb-1 text-xs uppercase text-slate-500 dark:text-slate-400">{label}</figcaption>
      {src ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={src} alt={label} className="max-h-40 w-full rounded object-contain" />
      ) : (
        <div className="flex h-32 items-center justify-center rounded bg-slate-100 text-xs text-slate-400 dark:bg-slate-800">
          No crop stored for this capture
        </div>
      )}
    </figure>
  );
}
