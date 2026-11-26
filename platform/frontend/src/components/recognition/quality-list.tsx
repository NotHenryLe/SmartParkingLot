"use client";

import { Badge } from "@/components/ui";
import { labelise } from "@/lib/format";
import { checkTone } from "@/lib/recognition";
import type { QualityCheckResult } from "@/lib/recognition-types";

function num(x: number | null): string {
  return x === null ? "—" : String(Math.round(x * 1000) / 1000);
}

/** The quality checklist: the image's checks, then the vehicle's, then the plate's. */
export function QualityList({
  imageChecks,
  vehicleChecks,
  plateChecks,
}: {
  imageChecks: QualityCheckResult[];
  vehicleChecks: QualityCheckResult[];
  plateChecks: QualityCheckResult[];
}) {
  const groups: [string, QualityCheckResult[]][] = [
    ["Image", imageChecks],
    ["Vehicle", vehicleChecks],
    ["Plate", plateChecks],
  ];
  if (groups.every(([, checks]) => checks.length === 0)) {
    return <p className="text-sm text-slate-500 dark:text-slate-400">No quality checks for this result.</p>;
  }
  return (
    <div className="space-y-3">
      {groups.map(
        ([name, checks]) =>
          checks.length > 0 && (
            <div key={name}>
              <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
                {name}
              </p>
              <ul className="space-y-1.5">
                {checks.map((check) => (
                  <li key={check.code} className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-sm">
                    <Badge tone={checkTone(check.status)}>{check.status}</Badge>
                    <span className="font-medium text-slate-800 dark:text-slate-200">
                      {labelise(check.code)}
                    </span>
                    <span className="text-slate-600 dark:text-slate-300">{check.message}</span>
                    <span className="text-xs tabular-nums text-slate-500 dark:text-slate-400">
                      value {num(check.value)} · threshold {num(check.threshold)}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          ),
      )}
    </div>
  );
}
