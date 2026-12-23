/**
 * The recognition settings form: from the document to text and back - plan 5a.
 *
 * Run from platform/frontend:
 *   node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON --test "tests/*.test.ts"
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import { settingsBody, toDraft } from "../src/lib/recognition-settings.ts";
import type { RecognitionSettings } from "../src/lib/recognition-types.ts";

/** The backend's defaults. tsc rejects this when the document gains a setting. */
const settings: RecognitionSettings = {
  plate_read: 0.85,
  plate_high: 0.95,
  class_read: 0.85,
  class_high: 0.95,
  type_read: 0.85,
  type_high: 0.95,
  color_read: 0.85,
  color_high: 0.95,
  plate_width_warn_px: 100,
  plate_width_fail_px: 60,
  sharpness_warn: 750,
  sharpness_fail: 300,
  dark_warn: 0.4,
  dark_fail: 0.25,
  overexposed_warn: 0.35,
  overexposed_fail: 0.6,
  tilt_warn_deg: 10,
  tilt_fail_deg: 20,
  tilt_fail_deg_double: 15,
  area_frac_warn: 0.05,
  area_frac_fail: 0.01,
  closeup_frac: 0.85,
  short_side_warn_px: 480,
  short_side_fail_px: 240,
  appearance_low: 0.7,
  appearance_high: 0.9,
  motorbike_similarity_hold: false,
  require_plate_on_vehicle: true,
  streak_consecutive: 3,
  streak_window: 10,
  streak_share: 0.5,
};

const defaults = { motorbike_similarity_hold: false, require_plate_on_vehicle: true };

test("an unedited form saves the whole document as it was read", () => {
  // The PUT replaces the document, and a setting left out would fall back to its default.
  assert.deepEqual(settingsBody(toDraft(settings), defaults), { body: settings });
});

test("settingsBody keeps both switches when a number changes", () => {
  const switches = { motorbike_similarity_hold: true, require_plate_on_vehicle: false };
  const draft = { ...toDraft({ ...settings, ...switches }), plate_high: "0.97" };
  assert.deepEqual(settingsBody(draft, switches), { body: { ...settings, plate_high: 0.97, ...switches } });
});

test("a blank or half-typed number is named, and nothing is saved", () => {
  const draft = toDraft(settings);
  assert.deepEqual(settingsBody({ ...draft, plate_high: "" }, defaults), {
    error: "plate_high: enter a number",
  });
  assert.deepEqual(settingsBody({ ...draft, plate_high: "  " }, defaults), {
    error: "plate_high: enter a number",
  });
  assert.deepEqual(settingsBody({ ...draft, tilt_warn_deg: "1o" }, defaults), {
    error: "tilt_warn_deg: enter a number",
  });
});
