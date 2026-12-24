/**
 * Pure helpers of the Recognition page. Only type imports from aliased paths, so
 * `node --test` can load this file.
 */

import type {
  CheckStatus,
  ConfidenceLevel,
  ExitHoldReason,
  MeasuredConfidence,
  PlateAnalysis,
  PlateBgClass,
  PlateIssue,
  PlateLineType,
  RecognitionField,
  RecognitionOut,
  VehicleAnalysis,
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

/**
 * The vehicle and plate a photo is about: a gate camera's by the gate's choice, an upload's
 * by its main ones. `position` counts in the judged list, as the page's tabs do.
 */
export function subjectOf(out: RecognitionOut): {
  position: number | null;
  vehicle: VehicleAnalysis | null;
  plate: PlateAnalysis | null;
} {
  const { vehicles, standalone_plates } = out.analysis;
  if (out.origin === "camera") {
    const chosen = out.subject_vehicle;
    const position = out.vehicles.findIndex((v) => v.index === chosen);
    // The plate counts through every vehicle's plates, then those on none.
    const plates = [...vehicles.flatMap((v) => v.plates), ...standalone_plates];
    return {
      position: position < 0 ? null : position,
      vehicle: chosen === null ? null : (vehicles[chosen] ?? null),
      plate: out.subject_plate === null ? null : (plates[out.subject_plate] ?? null),
    };
  }
  const first = out.vehicles[0];
  if (first) {
    const vehicle = vehicles[first.index];
    return { position: 0, vehicle, plate: first.plate ? vehicle.plates[first.plate.index] : null };
  }
  const alone = out.standalone[0];
  return { position: null, vehicle: null, plate: alone ? standalone_plates[alone.plate.index] : null };
}

/** What a gate made of its camera's photo; nothing to say about an upload. */
export function gateNote(out: RecognitionOut): string | null {
  if (out.origin !== "camera") return null;
  const say = (text: string) => `${out.gate_id}. ${text}`;
  if (out.model_set === "none") return say("Not analysed: the recognizer did not answer in time.");
  const { position, plate } = subjectOf(out);
  const number = plate && (plate.display ?? plate.norm ?? "(unreadable)");
  if (position !== null) {
    const vehicle = `Judged on vehicle ${position + 1}`;
    return say(plate ? `${vehicle} and plate ${number}.` : `${vehicle}; no plate was found.`);
  }
  if (plate) return say(`Judged on plate ${number}, which is not on a vehicle of this lane.`);
  return say("No plate and no vehicle of this lane were found.");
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

export function holdReasonLabel(reason: ExitHoldReason): string {
  return {
    plate_mismatch: "Plates differ",
    plate_unreadable: "Plate unreadable",
    appearance_mismatch: "Vehicle looks different",
    duplicate_plate: "Plate already inside",
  }[reason];
}

export function plateIssueLabel(issue: PlateIssue): string {
  return {
    no_plate: "No plate found",
    plate_too_small: "Plate too small",
    plate_blurry: "Plate blurred",
    plate_too_dark: "Plate too dark",
    plate_overexposed: "Plate overexposed",
    plate_tilted: "Plate tilted",
    plate_not_on_vehicle: "Plate not on a vehicle",
    several_plates: "More than one plate",
    inference_failed: "Camera or recognizer did not run",
  }[issue];
}

/** The body of POST /sessions/{id}/release: trimmed, with empty fields left out. */
export function releaseBody(note: string, plateOut: string): { note?: string; plate_out?: string } {
  const body: { note?: string; plate_out?: string } = {};
  if (note.trim()) body.note = note.trim();
  if (plateOut.trim()) body.plate_out = plateOut.trim();
  return body;
}

/** How long a vehicle has been held, from an ISO timestamp: "2 min", "1 h 15 min". "" if unparsable. */
export function heldFor(since: string, now: Date): string {
  const start = Date.parse(since);
  if (Number.isNaN(start)) return "";
  const minutes = Math.max(0, Math.floor((now.getTime() - start) / 60_000));
  if (minutes < 1) return "under 1 min";
  if (minutes < 60) return `${minutes} min`;
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return m ? `${h} h ${m} min` : `${h} h`;
}

/** A held vehicle's badge. One held while the exit camera is down has no capture to count from. */
export function heldLabel(since: string | null | undefined, now: Date): string {
  const waited = since ? heldFor(since, now) : "";
  return waited ? `Held for ${waited}` : "Held, time unknown";
}

export function fieldLabel(field: RecognitionField): string {
  return {
    plate: "Plate",
    vehicle_class: "Class",
    vehicle_type: "Body type",
    color: "Colour",
  }[field];
}
