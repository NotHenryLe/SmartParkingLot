"use client";

/**
 * "Send as gate camera" (spec 2026-11-24 section 7.4): an analysed upload is handed to a gate as
 * that gate's capture, so the exit decision, holds and appearance check can be tried without a
 * simulator. Operators only. A gate a simulator is driving answers 409, and its message is shown
 * as the backend wrote it.
 */

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { api } from "@/lib/api";
import { holdReasonLabel } from "@/lib/recognition";
import type { SendToGateOut } from "@/lib/recognition-types";
import type { GateStatus } from "@/lib/types";
import { Badge, Button, Card, ErrorNote, inputClass } from "@/components/ui";

export function SendToGate({ recognitionId }: { recognitionId: number }) {
  // The overview's own query, so both share one cache entry.
  const gates = useQuery({
    queryKey: ["gates"],
    queryFn: ({ signal }) => api.get<GateStatus[]>("/api/v1/gates", signal),
  });
  // A gate with no direction is refused by the backend (422), so it is not offered.
  const choices = (gates.data ?? []).filter((gate) => gate.direction !== null);
  const [gateId, setGateId] = useState("");
  const [cardUid, setCardUid] = useState("");
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState<SendToGateOut | null>(null);
  const [failure, setFailure] = useState<string | null>(null);

  async function send() {
    setBusy(true);
    setFailure(null);
    setSent(null);
    try {
      setSent(
        await api.post<SendToGateOut>(`/api/v1/recognitions/${recognitionId}/send-to-gate`, {
          gate_id: gateId,
          card_uid: cardUid.trim() || undefined,
        }),
      );
    } catch (exc) {
      setFailure(exc instanceof Error ? exc.message : "Sending failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title="Send as gate camera">
      <div className="space-y-3">
        <div className="grid gap-2 sm:grid-cols-2">
          <select
            aria-label="Gate"
            className={inputClass}
            value={gateId}
            onChange={(e) => setGateId(e.target.value)}
          >
            <option value="">Choose a gate</option>
            {choices.map((gate) => (
              <option key={gate.gate_id} value={gate.gate_id}>
                {gate.gate_id} · {gate.direction}
                {gate.online ? "" : " (offline)"}
              </option>
            ))}
          </select>
          <input
            className={`${inputClass} font-mono`}
            placeholder="Card UID (optional)"
            aria-label="Card UID"
            value={cardUid}
            onChange={(e) => setCardUid(e.target.value)}
          />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="primary" onClick={send} disabled={busy || !gateId}>
            Send
          </Button>
          <span className="text-xs text-slate-500 dark:text-slate-400">
            The upload becomes this gate&apos;s capture, as a simulated session.
          </span>
        </div>
        {gates.error && <ErrorNote error={gates.error} />}
        {gates.data && choices.length === 0 && (
          <p className="text-sm text-slate-500 dark:text-slate-400">No gates registered</p>
        )}
        {failure && (
          <p
            role="alert"
            className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800 dark:bg-amber-950/40 dark:text-amber-300"
          >
            {failure}
          </p>
        )}
        {sent && (
          <div role="status" className="space-y-1 text-sm text-slate-700 dark:text-slate-300">
            <p>{sent.message}</p>
            {sent.held && sent.hold_reason && (
              <Badge tone="red">Held: {holdReasonLabel(sent.hold_reason)}</Badge>
            )}
            {sent.session_id !== null && (
              <p>
                <Link
                  className="font-medium text-sky-700 underline dark:text-sky-400"
                  href={`/admin/sessions?session=${sent.session_id}`}
                >
                  Open session {sent.session_id}
                </Link>
              </p>
            )}
          </div>
        )}
      </div>
    </Card>
  );
}
