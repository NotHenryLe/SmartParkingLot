"use client";

import clsx from "clsx";

import { plateLines, plateStyle } from "@/lib/recognition";
import type { PlateBgClass, PlateLineType } from "@/lib/recognition-types";

/** A plate as it is printed: its lines, in its background colour, in a monospace font. */
export function PlateDisplay({
  display,
  lineType,
  bg,
}: {
  display: string | null | undefined;
  lineType: PlateLineType | null | undefined;
  bg: PlateBgClass;
}) {
  const lines = plateLines(display, lineType);
  if (lines.length === 0) {
    return <span className="text-slate-400">no plate read</span>;
  }
  return (
    <span
      className={clsx(
        "inline-flex flex-col items-center rounded-md border border-slate-400 px-3 py-1",
        "font-mono text-xl font-bold leading-tight tracking-widest",
        plateStyle(bg),
      )}
    >
      {lines.map((line, i) => (
        <span key={i}>{line}</span>
      ))}
    </span>
  );
}
