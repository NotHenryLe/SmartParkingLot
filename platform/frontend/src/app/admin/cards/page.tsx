"use client";

/**
 * Cards and registered tags - spec 2026-09-17 section 5.1, FR-2.3.
 *
 * A guest card is dispensed at entry and returned at exit. A registered tag is
 * bound to one vehicle and verifies it at both barriers. The API refuses a
 * change that would disturb a session in progress (409); this page says why,
 * in the API's own words.
 */

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useState } from "react";

import { ApiError, api, can, qs, tokens } from "@/lib/api";
import { fmtDateTime, labelise } from "@/lib/format";
import {
  Badge,
  Button,
  Card,
  ErrorNote,
  Field,
  Sheet,
  Spinner,
  Table,
  inputClass,
} from "@/components/ui";
import type {
  Card as RfidCard,
  CardRegistration,
  CardStatus,
  Page,
  VehicleClass,
} from "@/lib/types";

const PAGE_SIZE = 50;

const STATUSES: CardStatus[] = ["available", "in_use", "blocked", "lost"];

const STATUS_TONE: Record<CardStatus, "green" | "sky" | "red" | "amber"> = {
  available: "green",
  in_use: "sky",
  blocked: "red",
  lost: "amber",
};

const NO_REGISTRATION: CardRegistration = {
  plate: "",
  vehicle_class: "motorbike",
  owner_name: null,
  owner_ref: null,
};

/** An API refusal in plain words: the backend's own sentence when it sent one. */
function explain(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 403) return "Your role cannot change cards.";
    if (error.status === 422 && error.message.startsWith("[")) {
      return "Check the form: a card needs a UID, and a registered tag also needs a plate and a vehicle class.";
    }
    return error.message;
  }
  return error instanceof Error ? error.message : String(error);
}

export default function CardsPage() {
  const queryClient = useQueryClient();
  const editable = can(tokens.user()?.role, "operator");
  const [filters, setFilters] = useState({ kind: "", status: "", q: "" });
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<RfidCard | null>(null);
  const [issuing, setIssuing] = useState(false);

  // An overview alert links here as /admin/cards?q=<uid>. Read once on mount:
  // useSearchParams would need a Suspense boundary to build.
  useEffect(() => {
    const q = new URLSearchParams(window.location.search).get("q");
    if (q) setFilters((current) => ({ ...current, q }));
  }, []);

  const query = qs({ ...filters, page, page_size: PAGE_SIZE });
  const cards = useQuery({
    queryKey: ["cards", query],
    queryFn: () => api.get<Page<RfidCard>>(`/api/v1/cards${query}`),
  });

  const changed = async (card: RfidCard | null) => {
    setSelected(card);
    await queryClient.invalidateQueries({ queryKey: ["cards"] });
  };

  const update = (key: keyof typeof filters, value: string) => {
    setFilters((current) => ({ ...current, [key]: value }));
    setPage(1);
  };

  const pages = Math.max(1, Math.ceil((cards.data?.total ?? 0) / PAGE_SIZE));

  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900 dark:text-slate-100">Cards</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            {cards.data?.total ?? 0} card(s). Guest cards are dispensed at entry; a registered
            tag is bound to one vehicle and checked at both barriers.
          </p>
        </div>
        {editable && (
          <Button variant="primary" onClick={() => setIssuing(true)}>
            Issue card
          </Button>
        )}
      </header>

      <Card title="Filters">
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Kind">
            <select
              className={inputClass}
              value={filters.kind}
              onChange={(e) => update("kind", e.target.value)}
            >
              <option value="">Any</option>
              <option value="registered">Registered tag</option>
              <option value="guest">Guest card</option>
            </select>
          </Field>
          <Field label="Status">
            <select
              className={inputClass}
              value={filters.status}
              onChange={(e) => update("status", e.target.value)}
            >
              <option value="">Any</option>
              {STATUSES.map((status) => (
                <option key={status} value={status}>
                  {labelise(status)}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Search">
            <input
              className={inputClass}
              placeholder="UID, plate or owner"
              value={filters.q}
              onChange={(e) => update("q", e.target.value)}
            />
          </Field>
        </div>
      </Card>

      <Card>
        {cards.isLoading ? (
          <Spinner />
        ) : cards.error ? (
          <ErrorNote error={cards.error} />
        ) : (
          <>
            <Table
              empty={(cards.data?.items.length ?? 0) === 0}
              head={["UID", "Kind", "Status", "Inside on", "Vehicle", "Owner", "Issued", "Block reason"]}
            >
              {(cards.data?.items ?? []).map((card) => (
                <tr
                  key={card.uid}
                  onClick={() => setSelected(card)}
                  className="cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-800/60"
                >
                  <td className="px-3 py-2 font-mono text-xs">{card.uid}</td>
                  <td className="px-3 py-2">
                    <Badge tone={card.kind === "registered" ? "violet" : "slate"}>
                      {card.kind === "registered" ? "registered" : "guest"}
                    </Badge>
                  </td>
                  <td className="px-3 py-2">
                    <Badge tone={STATUS_TONE[card.status]}>{labelise(card.status)}</Badge>
                  </td>
                  <td className="px-3 py-2">
                    {card.open_session_id ? (
                      <Link
                        href={`/admin/sessions?card=${encodeURIComponent(card.uid)}`}
                        onClick={(e) => e.stopPropagation()}
                        className="text-sky-600 hover:underline dark:text-sky-400"
                      >
                        Session {card.open_session_id}
                      </Link>
                    ) : (
                      "—"
                    )}
                  </td>
                  <td className="px-3 py-2 whitespace-nowrap">
                    {card.vehicle ? (
                      <>
                        <span className="font-mono">{card.vehicle.plate_text}</span>
                        <span className="ml-1.5 text-xs text-slate-500 dark:text-slate-400">
                          {labelise(card.vehicle.vehicle_class)}
                        </span>
                      </>
                    ) : (
                      "—"
                    )}
                  </td>
                  <td className="px-3 py-2">
                    {card.vehicle?.owner_name ?? "—"}
                    {card.vehicle?.owner_ref && (
                      <span className="ml-1.5 text-xs text-slate-500 dark:text-slate-400">{card.vehicle.owner_ref}</span>
                    )}
                  </td>
                  <td className="px-3 py-2 whitespace-nowrap">{fmtDateTime(card.issued_at)}</td>
                  <td className="px-3 py-2 text-xs text-slate-500 dark:text-slate-400">{card.blocked_reason ?? "—"}</td>
                </tr>
              ))}
            </Table>

            <div className="mt-3 flex items-center justify-between text-sm">
              <span className="text-slate-500 dark:text-slate-400">
                Page {page} of {pages}
              </span>
              <div className="flex gap-2">
                <Button size="sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
                  Previous
                </Button>
                <Button size="sm" disabled={page >= pages} onClick={() => setPage((p) => p + 1)}>
                  Next
                </Button>
              </div>
            </div>
          </>
        )}
      </Card>

      <IssueSheet
        open={issuing}
        onClose={() => setIssuing(false)}
        onIssued={async (card) => {
          setIssuing(false);
          await changed(card);
        }}
      />
      <CardSheet
        card={selected}
        editable={editable}
        onClose={() => setSelected(null)}
        onChanged={changed}
      />
    </div>
  );
}

function RegistrationFields({
  value,
  onChange,
}: {
  value: CardRegistration;
  onChange: (next: CardRegistration) => void;
}) {
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <Field label="Plate" hint="Any format, for example 59F1-234.56">
        <input
          className={`${inputClass} font-mono`}
          value={value.plate}
          onChange={(e) => onChange({ ...value, plate: e.target.value })}
        />
      </Field>
      <Field label="Vehicle class">
        <select
          className={inputClass}
          value={value.vehicle_class}
          onChange={(e) => onChange({ ...value, vehicle_class: e.target.value as VehicleClass })}
        >
          <option value="motorbike">Motorbike</option>
          <option value="car">Car</option>
        </select>
      </Field>
      <Field label="Owner name">
        <input
          className={inputClass}
          value={value.owner_name ?? ""}
          onChange={(e) => onChange({ ...value, owner_name: e.target.value || null })}
        />
      </Field>
      <Field label="Owner ref" hint="For example a student ID">
        <input
          className={inputClass}
          value={value.owner_ref ?? ""}
          onChange={(e) => onChange({ ...value, owner_ref: e.target.value || null })}
        />
      </Field>
    </div>
  );
}

function Refusal({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <p className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700 dark:bg-rose-950/40 dark:text-rose-300">
      {message}
    </p>
  );
}

function IssueSheet({
  open,
  onClose,
  onIssued,
}: {
  open: boolean;
  onClose: () => void;
  onIssued: (card: RfidCard) => Promise<void>;
}) {
  const [uid, setUid] = useState("");
  const [label, setLabel] = useState("");
  const [registered, setRegistered] = useState(false);
  const [registration, setRegistration] = useState<CardRegistration>(NO_REGISTRATION);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      const card = await api.post<RfidCard>("/api/v1/cards", {
        uid: uid.trim(),
        label: label.trim() || null,
        registration: registered ? registration : null,
      });
      setUid("");
      setLabel("");
      setRegistered(false);
      setRegistration(NO_REGISTRATION);
      await onIssued(card);
    } catch (exc) {
      setError(explain(exc));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Sheet open={open} onClose={onClose} title="Issue a card" width="max-w-lg">
      <div className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="UID">
            <input
              className={`${inputClass} font-mono`}
              value={uid}
              onChange={(e) => setUid(e.target.value.toUpperCase())}
            />
          </Field>
          <Field label="Label" hint="Optional">
            <input className={inputClass} value={label} onChange={(e) => setLabel(e.target.value)} />
          </Field>
        </div>
        <label className="flex items-center gap-2 text-sm text-slate-700 dark:text-slate-200">
          <input
            type="checkbox"
            checked={registered}
            onChange={(e) => setRegistered(e.target.checked)}
          />
          Registered tag, bound to one vehicle
        </label>
        {registered && <RegistrationFields value={registration} onChange={setRegistration} />}
        <Refusal message={error} />
        <Button variant="primary" onClick={submit} disabled={busy || !uid.trim()}>
          Issue
        </Button>
      </div>
    </Sheet>
  );
}

function CardSheet({
  card,
  editable,
  onClose,
  onChanged,
}: {
  card: RfidCard | null;
  editable: boolean;
  onClose: () => void;
  onChanged: (card: RfidCard | null) => Promise<void>;
}) {
  const [registration, setRegistration] = useState<CardRegistration>(NO_REGISTRATION);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // Opening a card fills the form with its current vehicle.
  useEffect(() => {
    setError(null);
    setReason("");
    setRegistration(
      card?.vehicle
        ? {
            plate: card.vehicle.plate_text ?? "",
            vehicle_class: card.vehicle.vehicle_class ?? "motorbike",
            owner_name: card.vehicle.owner_name,
            owner_ref: card.vehicle.owner_ref,
          }
        : NO_REGISTRATION,
    );
  }, [card]);

  const act = async (request: () => Promise<RfidCard>) => {
    setBusy(true);
    setError(null);
    try {
      await onChanged(await request());
    } catch (exc) {
      setError(explain(exc));
    } finally {
      setBusy(false);
    }
  };

  if (!card) return null;
  const path = `/api/v1/cards/${encodeURIComponent(card.uid)}`;
  const registered = card.kind === "registered";
  const outOfService = card.status === "blocked" || card.status === "lost";

  return (
    <Sheet open onClose={onClose} title={`Card ${card.uid}`} width="max-w-lg">
      <div className="space-y-5">
        <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
          <Detail term="Kind" value={registered ? "Registered tag" : "Guest card"} />
          <Detail term="Status" value={labelise(card.status)} />
          <Detail term="Label" value={card.label ?? "—"} />
          <Detail term="Issued" value={fmtDateTime(card.issued_at)} />
          <Detail term="Inside on" value={card.open_session_id ? `Session ${card.open_session_id}` : "—"} />
          <Detail term="Block reason" value={card.blocked_reason ?? "—"} />
        </dl>

        {editable ? (
          <>
            <section className="space-y-3 border-t border-slate-200 pt-4 dark:border-slate-800">
              <h3 className="text-sm font-semibold text-slate-800 dark:text-slate-100">
                {registered ? "Registered vehicle" : "Register to a vehicle"}
              </h3>
              <RegistrationFields value={registration} onChange={setRegistration} />
              <div className="flex flex-wrap gap-2">
                <Button
                  variant="primary"
                  disabled={busy || !registration.plate.trim()}
                  onClick={() => act(() => api.put<RfidCard>(`${path}/registration`, registration))}
                >
                  {registered ? "Save vehicle" : "Register"}
                </Button>
                {registered && (
                  <Button
                    disabled={busy}
                    onClick={() => act(() => api.delete<RfidCard>(`${path}/registration`))}
                  >
                    Unregister
                  </Button>
                )}
              </div>
            </section>

            <section className="space-y-3 border-t border-slate-200 pt-4 dark:border-slate-800">
              <h3 className="text-sm font-semibold text-slate-800 dark:text-slate-100">Status</h3>
              {outOfService ? (
                <Button
                  disabled={busy}
                  onClick={() => act(() => api.patch<RfidCard>(path, { status: "available" }))}
                >
                  Return to service
                </Button>
              ) : (
                <div className="flex flex-wrap items-end gap-2">
                  <Field label="Reason for blocking">
                    <input
                      className={inputClass}
                      value={reason}
                      onChange={(e) => setReason(e.target.value)}
                    />
                  </Field>
                  <Button
                    variant="danger"
                    disabled={busy || !reason.trim()}
                    onClick={() =>
                      act(() =>
                        api.patch<RfidCard>(path, { status: "blocked", blocked_reason: reason.trim() }),
                      )
                    }
                  >
                    Block
                  </Button>
                  <Button
                    disabled={busy}
                    onClick={() => act(() => api.patch<RfidCard>(path, { status: "lost" }))}
                  >
                    Mark lost
                  </Button>
                </div>
              )}
            </section>
          </>
        ) : (
          <p className="text-sm text-slate-500 dark:text-slate-400">Changing a card needs the operator role.</p>
        )}

        <Refusal message={error} />
      </div>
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
