/**
 * The recognition settings form as text, and back to the document the API takes. Pure, so
 * tests/recognition-settings.test.ts runs it under Node's own test runner.
 */

import type { RecognitionSettings } from "@/lib/recognition-types";

/** The on/off settings; each is a checkbox, not text. */
export type Switches = Pick<
  RecognitionSettings,
  "motorbike_similarity_hold" | "require_plate_on_vehicle"
>;
/** The numeric thresholds. */
type Key = Exclude<keyof RecognitionSettings, keyof Switches>;
/** The numbers as they are typed. */
export type Draft = Record<Key, string>;

/** The form, group by group. */
export const GROUPS: { title: string; note?: string; fields: { key: Key; label: string }[] }[] = [
  {
    title: "Levels",
    fields: [
      { key: "plate_read", label: "Plate read" },
      { key: "plate_high", label: "Plate high" },
      { key: "class_read", label: "Class read" },
      { key: "class_high", label: "Class high" },
      { key: "type_read", label: "Type read" },
      { key: "type_high", label: "Type high" },
      { key: "color_read", label: "Color read" },
      { key: "color_high", label: "Color high" },
    ],
  },
  {
    title: "Plate quality",
    fields: [
      { key: "plate_width_warn_px", label: "Plate width warn (px)" },
      { key: "plate_width_fail_px", label: "Plate width fail (px)" },
      { key: "sharpness_warn", label: "Sharpness warn" },
      { key: "sharpness_fail", label: "Sharpness fail" },
      { key: "dark_warn", label: "Dark warn" },
      { key: "dark_fail", label: "Dark fail" },
      { key: "overexposed_warn", label: "Overexposed warn" },
      { key: "overexposed_fail", label: "Overexposed fail" },
      { key: "tilt_warn_deg", label: "Tilt warn (deg)" },
      { key: "tilt_fail_deg", label: "Tilt fail (deg)" },
      { key: "tilt_fail_deg_double", label: "Tilt fail, two-line plate (deg)" },
    ],
  },
  {
    title: "Vehicle and image",
    fields: [
      { key: "area_frac_warn", label: "Vehicle area warn" },
      { key: "area_frac_fail", label: "Vehicle area fail" },
      { key: "closeup_frac", label: "Close-up share" },
      { key: "short_side_warn_px", label: "Short side warn (px)" },
      { key: "short_side_fail_px", label: "Short side fail (px)" },
    ],
  },
  {
    title: "Appearance",
    fields: [
      { key: "appearance_low", label: "Appearance low" },
      { key: "appearance_high", label: "Appearance high" },
    ],
  },
  {
    title: "Unreadable streak",
    note: "used by gate checks from plan 4d",
    fields: [
      { key: "streak_consecutive", label: "Streak consecutive" },
      { key: "streak_window", label: "Streak window" },
      { key: "streak_share", label: "Streak share" },
    ],
  },
];

const KEYS = GROUPS.flatMap((group) => group.fields.map((field) => field.key));

export function toDraft(settings: RecognitionSettings): Draft {
  return Object.fromEntries(KEYS.map((key) => [key, String(settings[key])])) as Draft;
}

/** The body of the PUT, or which number is not one. It replaces the whole document, so it always
 * carries the switches too. */
export function settingsBody(
  draft: Draft,
  switches: Switches,
): { body: RecognitionSettings } | { error: string } {
  const numbers = {} as Record<Key, number>;
  for (const key of KEYS) {
    const text = draft[key].trim();
    const value = Number(text);
    if (text === "" || !Number.isFinite(value)) return { error: `${key}: enter a number` };
    numbers[key] = value;
  }
  return { body: { ...numbers, ...switches } };
}
