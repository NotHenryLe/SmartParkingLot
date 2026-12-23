"use client";

/**
 * Entry/exit history - doc 06 section 7.2, FR-8.3.
 *
 * Server-side pagination and filtering; CSV export always exports the filter
 * currently on screen, not the whole table, because the two diverging is a
 * classic way to hand someone the wrong dataset for a report.
 */

import { useQuery } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useState } from "react";

import { api, qs } from "@/lib/api";
import { fmtDateTime, fmtDuration, fmtFee, labelise } from "@/lib/format";
import {
  Badge,
  Button,
  Card,
  ColorSwatch,
  ErrorNote,
  Field,
  Spinner,
  Table,
  inputClass,
} from "@/components/ui";
import { SessionSheet } from "@/components/session-sheet";
import type { Page, ParkingSession } from "@/lib/types";

const STATUSES = ["", "pending", "open", "closed", "abandoned", "force_closed"];
const TYPES = [
  "", "scooter", "underbone", "manual_moto", "big_bike", "electric_moto",
  "sedan", "suv_crossover", "hatchback", "pickup", "van_minibus", "truck", "other",
];
const COLORS = [
  "", "white", "black", "silver", "grey", "red", "blue",
  "green", "yellow", "orange", "brown_beige", "other",
];

export default function SessionsPage() {
  const [filters, setFilters] = useState({
    from: "", to: "", status: "", vehicle_class: "", plate: "", card: "", type: "", color: "", flag: "",
  });
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<ParkingSession | null>(null);
  const [exportError, setExportError] = useState<string | null>(null);
  const [lookupNote, setLookupNote] = useState<string | null>(null);

  /** Opens the sheet on a session that is not a row of the table. */
  const openSession = useCallback((id: number) => {
    setLookupNote(null);
    api.get<ParkingSession>(`/api/v1/sessions/${id}`).then(setSelected, () => {
      // An open sheet covers the note.
      setSelected(null);
      setLookupNote(`Session ${id} not found`);
      const url = new URL(window.location.href);
      url.searchParams.delete("session");
      window.history.replaceState(null, "", url);
    });
  }, []);

  // The Cards page links an open session here as /admin/sessions?card=<uid>.
  useEffect(() => {
    const card = new URLSearchParams(window.location.search).get("card");
    if (card) setFilters((current) => ({ ...current, card }));
    // Send-to-gate links a session here as /admin/sessions?session=<id>, and the sheet opens on it.
    const id = Number(new URLSearchParams(window.location.search).get("session"));
    if (Number.isInteger(id) && id > 0) openSession(id);
  }, [openSession]);

  const query = useMemo(
    () => qs({ ...filters, page, page_size: 50 }),
    [filters, page],
  );

  const sessions = useQuery({
    queryKey: ["sessions", query],
    queryFn: () => api.get<Page<ParkingSession>>(`/api/v1/sessions${query}`),
  });

  const update = (key: keyof typeof filters, value: string) => {
    setFilters((current) => ({ ...current, [key]: value }));
    setPage(1);
  };

  const exportCsv = async () => {
    // The download needs the bearer token, so it is fetched and turned into a
    // blob rather than being a plain link the browser would send unauthenticated.
    setExportError(null);
    try {
      const blob = await api.blob(
        `/api/v1/export/sessions.csv${qs({ from: filters.from, to: filters.to })}`,
      );
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = "sessions.csv";
      anchor.click();
      URL.revokeObjectURL(url);
    } catch (exc) {
      setExportError(`Export failed: ${exc instanceof Error ? exc.message : String(exc)}`);
    }
  };

  const pages = Math.max(1, Math.ceil((sessions.data?.total ?? 0) / 50));

  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900 dark:text-slate-100">Sessions</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            {sessions.data?.total ?? 0} record(s) matching the current filter
          </p>
        </div>
        <Button onClick={exportCsv}>Export CSV</Button>
      </header>

      {exportError && <ErrorNote error={exportError} />}
      {lookupNote && (
        <p role="status" className="text-sm text-amber-700 dark:text-amber-300">
          {lookupNote}
        </p>
      )}

      <Card title="Filters">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="From">
            <input type="datetime-local" className={inputClass}
              value={filters.from} onChange={(e) => update("from", e.target.value)} />
          </Field>
          <Field label="To">
            <input type="datetime-local" className={inputClass}
              value={filters.to} onChange={(e) => update("to", e.target.value)} />
          </Field>
          <Field label="Plate contains">
            <input className={inputClass} placeholder="51K-123.45"
              value={filters.plate} onChange={(e) => update("plate", e.target.value)} />
          </Field>
          <Field label="Card UID">
            <input className={inputClass} placeholder="04A2B7C1"
              value={filters.card} onChange={(e) => update("card", e.target.value)} />
          </Field>
          <Field label="Status">
            <select className={inputClass} value={filters.status}
              onChange={(e) => update("status", e.target.value)}>
              {STATUSES.map((s) => <option key={s} value={s}>{s ? labelise(s) : "Any"}</option>)}
            </select>
          </Field>
          <Field label="Vehicle class">
            <select className={inputClass} value={filters.vehicle_class}
              onChange={(e) => update("vehicle_class", e.target.value)}>
              <option value="">Any</option>
              <option value="motorbike">Motorbike</option>
              <option value="car">Car</option>
            </select>
          </Field>
          <Field label="Vehicle type">
            <select className={inputClass} value={filters.type}
              onChange={(e) => update("type", e.target.value)}>
              {TYPES.map((t) => <option key={t} value={t}>{t ? labelise(t) : "Any"}</option>)}
            </select>
          </Field>
          <Field label="Colour">
            <select className={inputClass} value={filters.color}
              onChange={(e) => update("color", e.target.value)}>
              {COLORS.map((c) => <option key={c} value={c}>{c ? labelise(c) : "Any"}</option>)}
            </select>
          </Field>
          <Field label="Flags only">
            <select className={inputClass} value={filters.flag}
              onChange={(e) => update("flag", e.target.value)}>
              <option value="">Any</option>
              <option value="needs_review">Needs review</option>
              <option value="mismatch">Plate mismatch</option>
              <option value="sim">Simulated</option>
            </select>
          </Field>
        </div>
      </Card>

      <Card>
        {sessions.isLoading ? (
          <Spinner />
        ) : sessions.error ? (
          <ErrorNote error={sessions.error} />
        ) : (
          <>
            <Table
              empty={(sessions.data?.items.length ?? 0) === 0}
              head={["Plate", "Class", "Type", "Colour", "Card", "Entry", "Exit", "Duration", "Fee", "Slot", "Flags"]}
            >
              {(sessions.data?.items ?? []).map((row) => (
                <tr
                  key={row.id}
                  onClick={() => setSelected(row)}
                  className="cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-800/60"
                >
                  <td className="px-3 py-2 font-mono font-medium">
                    {row.plate_in ?? <span className="text-amber-600">UNKNOWN</span>}
                  </td>
                  <td className="px-3 py-2">{labelise(row.vehicle_class)}</td>
                  <td className="px-3 py-2">{labelise(row.vehicle_type)}</td>
                  <td className="px-3 py-2">
                    <ColorSwatch hex={row.color_hex} name={row.color_name} />
                  </td>
                  <td className="px-3 py-2 font-mono text-xs">
                    {row.card_uid ?? "—"}
                    {row.card_kind === "registered" && (
                      <span className="ml-1.5"><Badge tone="violet">tag</Badge></span>
                    )}
                  </td>
                  <td className="px-3 py-2 whitespace-nowrap">{fmtDateTime(row.entry_ts)}</td>
                  <td className="px-3 py-2 whitespace-nowrap">{fmtDateTime(row.exit_ts)}</td>
                  <td className="px-3 py-2">{fmtDuration(row.duration_s)}</td>
                  <td className="px-3 py-2 tabular-nums">{fmtFee(row.fee)}</td>
                  <td className="px-3 py-2">{row.slot_code ?? "—"}</td>
                  <td className="px-3 py-2">
                    <div className="flex flex-wrap gap-1">
                      <Badge tone={
                        row.status === "open" ? "sky"
                        : row.status === "closed" ? "green"
                        : row.status === "pending" ? "amber" : "slate"
                      }>
                        {row.status}
                      </Badge>
                      {row.needs_review && <Badge tone="amber">review</Badge>}
                      {row.mismatch_flag && <Badge tone="red">mismatch</Badge>}
                      {row.sim && <Badge tone="violet">sim</Badge>}
                    </div>
                  </td>
                </tr>
              ))}
            </Table>

            <div className="mt-3 flex items-center justify-between text-sm">
              <span className="text-slate-500 dark:text-slate-400">Page {page} of {pages}</span>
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

      <SessionSheet session={selected} onClose={() => setSelected(null)} onOpen={openSession} />
    </div>
  );
}
