"use client";

/**
 * False alarms at the gates (spec 2026-12-23 section 7.5): how often each check held or warned
 * about a vehicle, and what the guards answered. It loads and fails on its own, so that it never
 * takes the accuracy tables with it.
 */

import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api";
import { fmtDuration, labelise } from "@/lib/format";
import { checkLabel, falseAlarms, originLabel, outcomeCounts } from "@/lib/gate-checks";
import type { GateCheckRow, GateCheckStats } from "@/lib/recognition-types";
import { Card, ErrorNote, Spinner, Table } from "@/components/ui";

const HEAD = [
  "Check",
  "Class",
  "Held",
  "Warned",
  "Right vehicle",
  "Wrong vehicle",
  "Unanswered",
  "False alarms (95 % CI)",
  "Median hold",
];

/** `query` carries only the two dates. */
export function GateChecks({ query }: { query: string }) {
  const stats = useQuery({
    queryKey: ["gate-checks", query],
    queryFn: ({ signal }) => api.get<GateCheckStats>(`/api/v1/recognitions/gate-checks${query}`, signal),
  });
  return (
    <Card title="Gate checks">
      <div className="space-y-4">
        <p className="text-xs text-slate-500 dark:text-slate-400">
          Counted from the guards&apos; answers. The model set filter does not apply here.
        </p>
        {stats.isLoading && <Spinner />}
        {stats.error && <ErrorNote error={stats.error} />}
        {stats.data?.groups.map((group) => (
          <section key={group.origin}>
            <h3 className="mb-2 text-xs font-semibold uppercase text-slate-500 dark:text-slate-400">
              {originLabel(group.origin)}
            </h3>
            {group.rows.length === 0 ? (
              <p className="text-sm text-slate-500 dark:text-slate-400">No answers yet.</p>
            ) : (
              <Table head={HEAD}>
                {group.rows.map((row) => (
                  <Row key={`${row.check}-${row.vehicle_class}`} row={row} />
                ))}
              </Table>
            )}
          </section>
        ))}
      </div>
    </Card>
  );
}

function Row({ row }: { row: GateCheckRow }) {
  const outcomes = outcomeCounts(row.outcomes);
  return (
    <tr>
      <td className="px-3 py-2">
        {checkLabel(row.check)}
        {outcomes && <p className="text-xs text-slate-500 dark:text-slate-400">{outcomes}</p>}
      </td>
      <td className="px-3 py-2">{labelise(row.vehicle_class)}</td>
      <td className="px-3 py-2 tabular-nums">{row.held}</td>
      <td className="px-3 py-2 tabular-nums">{row.warned}</td>
      <td className="px-3 py-2 tabular-nums">{row.right}</td>
      <td className="px-3 py-2 tabular-nums">{row.wrong}</td>
      <td className="px-3 py-2 tabular-nums">{row.unanswered}</td>
      <td className="whitespace-nowrap px-3 py-2 tabular-nums">{falseAlarms(row)}</td>
      <td className="px-3 py-2 tabular-nums">{fmtDuration(row.median_hold_s)}</td>
    </tr>
  );
}
