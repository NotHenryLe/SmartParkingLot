"use client";

import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { useState } from "react";

import { api, qs } from "@/lib/api";
import { fmtDateTime, fmtInterval, fmtShare } from "@/lib/format";
import { checkTone, fieldLabel } from "@/lib/recognition";
import type { RecognitionConfusion, RecognitionStats } from "@/lib/recognition-types";
import { GateChecks } from "@/components/recognition/gate-checks";
import { Badge, Card, ErrorNote, Spinner, Table, inputClass } from "@/components/ui";

/** "YYYY-MM-DD" to the next calendar day, or "" when there is no date. */
function dayAfter(day: string): string {
  if (!day) return "";
  const next = new Date(`${day}T00:00:00Z`);
  next.setUTCDate(next.getUTCDate() + 1);
  return next.toISOString().slice(0, 10);
}

function Confusion({ matrix }: { matrix: RecognitionConfusion }) {
  const max = Math.max(1, ...matrix.counts.flat());
  return (
    <Card title={`Confusion: ${fieldLabel(matrix.field)}`}>
      <p className="mb-2 text-xs text-slate-500 dark:text-slate-400">Rows are the truth, columns the prediction.</p>
      <div className="overflow-x-auto">
        <table className="text-sm">
          <thead>
            <tr>
              <th />
              {matrix.labels.map((label) => (
                <th key={label} className="px-2 py-1 text-xs font-semibold text-slate-500 dark:text-slate-400">
                  {label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {matrix.counts.map((row, i) => (
              <tr key={matrix.labels[i]}>
                <th className="whitespace-nowrap px-2 py-1 text-left text-xs font-semibold text-slate-500 dark:text-slate-400">
                  {matrix.labels[i]}
                </th>
                {row.map((count, j) => (
                  <td
                    key={j}
                    style={
                      count > 0
                        ? { backgroundColor: `rgba(14,165,233,${(0.15 + 0.6 * (count / max)).toFixed(2)})` }
                        : undefined
                    }
                    className={clsx(
                      "px-3 py-1 text-center tabular-nums",
                      count === 0 ? "text-slate-400 dark:text-slate-600" : "text-slate-900 dark:text-slate-100",
                      i === j && "font-bold",
                    )}
                  >
                    {count}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

export function EvaluateView() {
  const [filters, setFilters] = useState({ origin: "upload", model_set: "", date_from: "", date_to: "" });
  // A date filter is a day; the end day is included, so the upper bound is the start of the next one.
  const dates = { date_from: filters.date_from, date_to: dayAfter(filters.date_to) };
  const query = qs({ origin: filters.origin, model_set: filters.model_set, ...dates });
  const stats = useQuery({
    queryKey: ["recognition-stats", query],
    queryFn: ({ signal }) => api.get<RecognitionStats>(`/api/v1/recognitions/stats${query}`, signal),
  });
  const set = (key: keyof typeof filters, value: string) => setFilters((f) => ({ ...f, [key]: value }));
  const data = stats.data;

  return (
    <div className="space-y-4">
      <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800 dark:bg-amber-950/40 dark:text-amber-300">
        {filters.origin === "camera" ? (
          "These figures come from photos taken by the gate cameras."
        ) : (
          <>
            The accuracy figures come from uploaded photos (phones and laptops), not from gate cameras. FR-3.1&apos;s
            92 % target is about gate images and is not measured here.
          </>
        )}
      </p>

      <Card title="Filters">
        <div className="flex flex-wrap items-end gap-3">
          <label className="block">
            <span className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">Photos from</span>
            <select
              aria-label="Photos from"
              className={clsx(inputClass, "w-auto")}
              value={filters.origin}
              // Model sets differ between the two, so a chosen one does not carry over.
              onChange={(e) => setFilters((f) => ({ ...f, origin: e.target.value, model_set: "" }))}
            >
              <option value="upload">Uploads</option>
              <option value="camera">Gate cameras</option>
            </select>
          </label>
          <label className="block">
            <span className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">Model set</span>
            <select
              aria-label="Model set"
              className={clsx(inputClass, "w-auto")}
              value={filters.model_set}
              onChange={(e) => set("model_set", e.target.value)}
            >
              <option value="">All model sets</option>
              {(data?.model_sets ?? []).map((m) => (
                <option
                  key={m.model_set}
                  value={m.model_set}
                  title={Object.entries(m.models)
                    .map(([name, version]) => `${name} ${version}`)
                    .join(", ")}
                >
                  {m.model_set.slice(0, 8)} · {fmtDateTime(m.first_at)} – {fmtDateTime(m.last_at)} · n={m.n}
                </option>
              ))}
            </select>
          </label>
          <label className="block">
            <span className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">From</span>
            <input
              type="date"
              className={clsx(inputClass, "w-auto")}
              value={filters.date_from}
              onChange={(e) => set("date_from", e.target.value)}
            />
          </label>
          <label className="block">
            <span className="mb-1 block text-xs font-medium text-slate-600 dark:text-slate-300">To</span>
            <input
              type="date"
              className={clsx(inputClass, "w-auto")}
              value={filters.date_to}
              onChange={(e) => set("date_to", e.target.value)}
            />
          </label>
        </div>
      </Card>

      {stats.isLoading && <Spinner />}
      {stats.error && <ErrorNote error={stats.error} />}

      {data && (
        <>
          <p className="text-sm text-slate-600 dark:text-slate-300">
            {data.n_confirmed} confirmed result(s), {data.n_unusable} marked unusable.
          </p>

          <Card title="Accuracy per field">
            <Table head={["Field", "n", "Correct", "Accuracy", "95 % CI"]} empty={data.fields.length === 0}>
              {data.fields.map((f) => (
                <tr key={f.field}>
                  <td className="px-3 py-2">{fieldLabel(f.field)}</td>
                  <td className="px-3 py-2 tabular-nums">{f.n}</td>
                  <td className="px-3 py-2 tabular-nums">{f.correct}</td>
                  <td className="px-3 py-2 tabular-nums">{fmtShare(f.accuracy)}</td>
                  <td className="px-3 py-2 tabular-nums">{fmtInterval(f.ci_low, f.ci_high)}</td>
                </tr>
              ))}
            </Table>
          </Card>

          <Card title="Plate, per line type">
            <Table
              head={["Line type", "n", "Exact", "95 % CI", "Character accuracy"]}
              empty={data.plate.length === 0}
            >
              {data.plate.map((p, i) => (
                <tr key={p.line_type ?? `all-${i}`}>
                  <td className="px-3 py-2">{p.line_type ? `${p.line_type} line` : "No plate (labelled)"}</td>
                  <td className="px-3 py-2 tabular-nums">{p.n}</td>
                  <td className="px-3 py-2 tabular-nums">{p.exact}</td>
                  <td className="px-3 py-2 tabular-nums">{fmtInterval(p.ci_low, p.ci_high)}</td>
                  <td className="px-3 py-2 tabular-nums">{fmtShare(p.char_accuracy)}</td>
                </tr>
              ))}
            </Table>
          </Card>

          <Card title="Reliability by confidence">
            <Table
              head={["Field", "Confidence", "n", "Correct", "Accuracy", "95 % CI", ""]}
              empty={data.reliability.length === 0}
            >
              {data.reliability.map((r) => {
                const few = r.n < data.min_n;
                return (
                  <tr key={`${r.field}-${r.bucket_low}`} className={clsx(few && "text-slate-400 dark:text-slate-500")}>
                    <td className="px-3 py-2">{fieldLabel(r.field)}</td>
                    <td className="px-3 py-2 tabular-nums">
                      {r.bucket_low.toFixed(2)}–{r.bucket_high.toFixed(2)}
                    </td>
                    <td className="px-3 py-2 tabular-nums">{r.n}</td>
                    <td className="px-3 py-2 tabular-nums">{r.correct}</td>
                    <td className="px-3 py-2 tabular-nums">{fmtShare(r.accuracy)}</td>
                    <td className="px-3 py-2 tabular-nums">{fmtInterval(r.ci_low, r.ci_high)}</td>
                    <td className="px-3 py-2">
                      {few && (
                        <Badge tone="slate" title={`Fewer than ${data.min_n} results`}>
                          few
                        </Badge>
                      )}
                    </td>
                  </tr>
                );
              })}
            </Table>
          </Card>

          <Card title="Effect of image quality">
            <Table
              head={["Check", "Field", "Status", "n", "Correct", "Accuracy", "95 % CI"]}
              empty={data.by_quality.length === 0}
            >
              {data.by_quality.map((q) => (
                <tr key={`${q.code}-${q.field}-${q.status}`}>
                  <td className="px-3 py-2">{q.code.replace(/_/g, " ")}</td>
                  <td className="px-3 py-2">{fieldLabel(q.field)}</td>
                  <td className="px-3 py-2">
                    <Badge tone={checkTone(q.status)}>{q.status}</Badge>
                  </td>
                  <td className="px-3 py-2 tabular-nums">{q.n}</td>
                  <td className="px-3 py-2 tabular-nums">{q.correct}</td>
                  <td className="px-3 py-2 tabular-nums">{fmtShare(q.accuracy)}</td>
                  <td className="px-3 py-2 tabular-nums">{fmtInterval(q.ci_low, q.ci_high)}</td>
                </tr>
              ))}
            </Table>
          </Card>

          <div className="grid gap-4 lg:grid-cols-2">
            {data.confusion.map((m) => (
              <Confusion key={m.field} matrix={m} />
            ))}
          </div>
        </>
      )}

      <GateChecks query={qs(dates)} />
    </div>
  );
}
