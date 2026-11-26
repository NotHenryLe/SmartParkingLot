/**
 * Pure helpers of the Recognition page. Only type imports from aliased paths, so
 * `node --test` can load this file.
 */

import type {
  CheckStatus,
  ConfidenceLevel,
  MeasuredConfidence,
  PlateBgClass,
  PlateLineType,
  RecognitionField,
  RecognitionOut,
  VehicleType,
} from "@/lib/recognition-types";

type Tone = "slate" | "green" | "red" | "amber" | "sky" | "violet";

/** A plate's text as the lines it is printed on: a double-line plate breaks at its first dash. */
export function plateLines(
  display: string | null | undefined,
  lineType: PlateLineType | null | undefined,
): string[] {
  if (!display) return [];
  const dash = display.indexOf("-");
  if (lineType === "double" && dash >= 0) {
    return [display.slice(0, dash), display.slice(dash + 1)];
  }
  return [display];
}

export function levelTone(level: ConfidenceLevel): Tone {
  return { high: "green", medium: "amber", low: "red" }[level] as Tone;
}

export function checkTone(status: CheckStatus): Tone {
  return { pass: "green", warn: "amber", fail: "red" }[status] as Tone;
}

/** What a confidence bucket's confirmed results say about how often it is right. */
export function measuredSentence(m: MeasuredConfidence | null | undefined): string {
  if (!m) return "No confirmed results yet.";
  const range = `${m.bucket_low.toFixed(2)}–${m.bucket_high.toFixed(2)}`;
  if (!m.enough) {
    return `Not enough data yet (${m.n} confirmed at ${range}; 20 needed).`;
  }
  const percent = (x: number | null) => Math.round((x ?? 0) * 100);
  return `Of ${m.n} confirmed results at ${range}, ${m.correct} were right (95 % CI ${percent(m.ci_low)}–${percent(m.ci_high)} %).`;
}

const TYPE_LABELS: Partial<Record<VehicleType, string>> = {
  sedan: "Sedan",
  suv_crossover: "SUV / crossover",
  hatchback: "Hatchback",
  pickup: "Pickup",
  van_minibus: "Van / minibus",
  truck: "Truck",
  other: "Other",
};

export function vehicleTypeLabel(t: VehicleType): string {
  return (
    TYPE_LABELS[t] ??
    t
      .split("_")
      .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
      .join(" ")
  );
}

/** What the page puts first: the main vehicle, else the main standalone plate. */
export function mainSubject(
  out: RecognitionOut,
): { kind: "vehicle" | "plate"; index: number } | null {
  if (out.vehicles.length > 0) return { kind: "vehicle", index: out.vehicles[0].index };
  if (out.standalone.length > 0) return { kind: "plate", index: 0 };
  return null;
}

export function plateStyle(bg: PlateBgClass): string {
  return {
    white: "bg-white text-black",
    yellow: "bg-yellow-300 text-black",
    blue: "bg-blue-700 text-white",
    red: "bg-red-600 text-white",
    other: "bg-slate-200 text-black",
  }[bg];
}

export function fieldLabel(field: RecognitionField): string {
  return {
    plate: "Plate",
    vehicle_class: "Class",
    vehicle_type: "Body type",
    color: "Colour",
  }[field];
}
