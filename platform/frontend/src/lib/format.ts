/**
 * Formatting helpers.
 *
 * Doc 06 rule 6: UTC in the database, Asia/Ho_Chi_Minh in the UI. This module is
 * the edge of the system where that conversion happens, and it is the only place
 * a timezone is named.
 */

export const TZ = "Asia/Ho_Chi_Minh";

const dateTime = new Intl.DateTimeFormat("vi-VN", {
  timeZone: TZ,
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hour12: false,
});

const timeOnly = new Intl.DateTimeFormat("vi-VN", {
  timeZone: TZ,
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hour12: false,
});

const dayHour = new Intl.DateTimeFormat("vi-VN", {
  timeZone: TZ,
  day: "2-digit",
  month: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
});

export function fmtDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  return dateTime.format(new Date(iso));
}

export function fmtTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  return timeOnly.format(new Date(iso));
}

export function fmtDayHour(iso: string | null | undefined): string {
  if (!iso) return "—";
  return dayHour.format(new Date(iso));
}

/** "2 h 14 m" - readable at a glance, which a raw second count is not. */
export function fmtDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return "—";
  if (seconds < 60) return `${Math.round(seconds)} s`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes} m`;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  if (hours < 24) return rest ? `${hours} h ${rest} m` : `${hours} h`;
  const days = Math.floor(hours / 24);
  return `${days} d ${hours % 24} h`;
}

/** Seconds since an ISO timestamp, for the board's freshness stamp. */
export function ageSeconds(iso: string | null | undefined): number {
  if (!iso) return Number.POSITIVE_INFINITY;
  return (Date.now() - new Date(iso).getTime()) / 1000;
}

export function fmtAge(seconds: number): string {
  if (!Number.isFinite(seconds)) return "—";
  if (seconds < 60) return `${Math.max(0, Math.round(seconds))} s`;
  if (seconds < 3600) return `${Math.round(seconds / 60)} m`;
  return `${Math.round(seconds / 3600)} h`;
}

const vnd = new Intl.NumberFormat("vi-VN");

export function fmtFee(amount: number | null | undefined, currency = "VND"): string {
  if (amount === null || amount === undefined) return "—";
  return `${vnd.format(amount)} ${currency}`;
}

/** Money on the KPI row: "26.000 ₫". */
export function fmtDong(amount: number | null | undefined): string {
  if (amount === null || amount === undefined) return "—";
  return `${vnd.format(amount)} ₫`;
}

export function fmtPercent(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined) return "—";
  return `${value.toFixed(digits)} %`;
}

/** A share between 0 and 1 as a percentage: 0.925 is "92.5 %". */
export function fmtShare(share: number | null | undefined): string {
  return fmtPercent(share === null || share === undefined ? null : share * 100);
}

/** The two ends of a share's interval: "20.8–93.9 %". */
export function fmtInterval(low: number | null, high: number | null): string {
  if (low === null || high === null) return "—";
  return `${(low * 100).toFixed(1)}–${(high * 100).toFixed(1)} %`;
}

export function fmtRatio(value: number | null | undefined, digits = 3): string {
  if (value === null || value === undefined) return "—";
  return value.toFixed(digits);
}

/** snake_case taxonomy value to a readable label. */
export function labelise(value: string | null | undefined): string {
  if (!value) return "—";
  return value.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export const DOW = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export const SLOT_COLOR: Record<string, string> = {
  free: "#22C55E",
  occupied: "#EF4444",
  unknown: "#64748B",
};
