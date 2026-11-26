"use client";

import type { ReactNode } from "react";

import { Badge } from "@/components/ui";
import { fieldLabel, levelTone, measuredSentence } from "@/lib/recognition";
import type { FieldResult } from "@/lib/recognition-types";

/** One judged field: its value, the model's confidence, the level, the reasons and what the level has measured. */
export function FieldRow({
  field,
  children,
}: {
  field: FieldResult;
  /** The value, drawn richer than text (a plate, a swatch); the plain value when absent. */
  children?: ReactNode;
}) {
  return (
    <div className="space-y-1 border-b border-slate-100 py-3 last:border-b-0 dark:border-slate-800">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <span className="w-20 text-xs font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">
          {fieldLabel(field.field)}
        </span>
        <span className="text-sm font-medium text-slate-900 dark:text-slate-100">
          {children ?? field.value ?? "—"}
        </span>
        <span className="text-xs tabular-nums text-slate-500 dark:text-slate-400">
          {field.conf === null ? "—" : `${(field.conf * 100).toFixed(1)} %`}
        </span>
        <Badge tone={levelTone(field.level)}>{field.level}</Badge>
      </div>
      {field.reasons.length > 0 && (
        <ul className="list-disc pl-5 text-xs text-slate-600 dark:text-slate-300">
          {field.reasons.map((reason, i) => (
            <li key={i}>{reason}</li>
          ))}
        </ul>
      )}
      <p className="text-xs text-slate-500 dark:text-slate-400">{measuredSentence(field.measured)}</p>
    </div>
  );
}
