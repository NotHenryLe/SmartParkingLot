/**
 * Pure helpers of the Recognition page.
 *
 * Run from platform/frontend:
 *   node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON --test "tests/*.test.ts"
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import {
  checkTone,
  fieldLabel,
  gateNote,
  heldFor,
  heldLabel,
  holdReasonLabel,
  levelTone,
  mainSubject,
  measuredSentence,
  plateIssueLabel,
  plateLines,
  plateStyle,
  releaseBody,
  subjectOf,
  vehicleTypeLabel,
} from "../src/lib/recognition.ts";

test("the release body trims and leaves out empty fields", () => {
  assert.deepEqual(releaseBody("  ", ""), {});
  assert.deepEqual(releaseBody(" checked papers ", " 59f1 234.56 "), {
    note: "checked papers",
    plate_out: "59f1 234.56",
  });
  assert.deepEqual(releaseBody("", "51K12345"), { plate_out: "51K12345" });
});

test("plateLines splits a double-line plate at the first dash", () => {
  assert.deepEqual(plateLines("59H1-609.19", "double"), ["59H1", "609.19"]);
  assert.deepEqual(plateLines("59-H1-609", "double"), ["59", "H1-609"]);
});

test("plateLines keeps a single-line plate, or one without a dash, whole", () => {
  assert.deepEqual(plateLines("30A-123.45", "single"), ["30A-123.45"]);
  assert.deepEqual(plateLines("30A12345", "double"), ["30A12345"]);
  assert.deepEqual(plateLines("30A12345", null), ["30A12345"]);
});

test("plateLines gives nothing for no text", () => {
  assert.deepEqual(plateLines(null, "double"), []);
  assert.deepEqual(plateLines(undefined, "single"), []);
});

test("levelTone maps the confidence levels", () => {
  assert.equal(levelTone("high"), "green");
  assert.equal(levelTone("medium"), "amber");
  assert.equal(levelTone("low"), "red");
});

test("checkTone maps the check statuses", () => {
  assert.equal(checkTone("pass"), "green");
  assert.equal(checkTone("warn"), "amber");
  assert.equal(checkTone("fail"), "red");
});

test("measuredSentence says so when nothing is confirmed", () => {
  assert.equal(measuredSentence(null), "No confirmed results yet.");
  assert.equal(measuredSentence(undefined), "No confirmed results yet.");
});

test("measuredSentence says how much data is missing", () => {
  assert.equal(
    measuredSentence({
      bucket_low: 0.7,
      bucket_high: 0.85,
      n: 12,
      correct: 10,
      ci_low: null,
      ci_high: null,
      enough: false,
    }),
    "Not enough data yet (12 confirmed at 0.70–0.85; 20 needed).",
  );
});

test("measuredSentence reports the interval as whole percentages", () => {
  assert.equal(
    measuredSentence({
      bucket_low: 0.7,
      bucket_high: 0.85,
      n: 34,
      correct: 29,
      ci_low: 0.7,
      ci_high: 0.94,
      enough: true,
    }),
    "Of 34 confirmed results at 0.70–0.85, 29 were right (95 % CI 70–94 %).",
  );
});

test("vehicleTypeLabel names the body types", () => {
  assert.equal(vehicleTypeLabel("sedan"), "Sedan");
  assert.equal(vehicleTypeLabel("suv_crossover"), "SUV / crossover");
  assert.equal(vehicleTypeLabel("hatchback"), "Hatchback");
  assert.equal(vehicleTypeLabel("pickup"), "Pickup");
  assert.equal(vehicleTypeLabel("van_minibus"), "Van / minibus");
  assert.equal(vehicleTypeLabel("truck"), "Truck");
  assert.equal(vehicleTypeLabel("other"), "Other");
});

test("vehicleTypeLabel title-cases the motorbike types", () => {
  assert.equal(vehicleTypeLabel("scooter"), "Scooter");
  assert.equal(vehicleTypeLabel("manual_moto"), "Manual Moto");
  assert.equal(vehicleTypeLabel("big_bike"), "Big Bike");
});

test("mainSubject is the first vehicle, else the first standalone plate, else nothing", () => {
  const base = { analysis: {}, image_checks: [] };
  assert.equal(mainSubject({ ...base, vehicles: [], standalone: [] } as never), null);
  assert.deepEqual(
    mainSubject({ ...base, vehicles: [{ index: 2 }], standalone: [{}] } as never),
    { kind: "vehicle", index: 2 },
  );
  assert.deepEqual(mainSubject({ ...base, vehicles: [], standalone: [{}, {}] } as never), {
    kind: "plate",
    index: 0,
  });
});

test("plateStyle gives each plate background its classes", () => {
  assert.equal(plateStyle("white"), "bg-white text-black");
  assert.equal(plateStyle("yellow"), "bg-yellow-300 text-black");
  assert.equal(plateStyle("blue"), "bg-blue-700 text-white");
  assert.equal(plateStyle("red"), "bg-red-600 text-white");
  assert.equal(plateStyle("other"), "bg-slate-200 text-black");
});

test("fieldLabel names the four fields", () => {
  assert.equal(fieldLabel("plate"), "Plate");
  assert.equal(fieldLabel("vehicle_class"), "Class");
  assert.equal(fieldLabel("vehicle_type"), "Body type");
  assert.equal(fieldLabel("color"), "Colour");
});

test("holdReasonLabel names why an exit is held", () => {
  assert.equal(holdReasonLabel("plate_mismatch"), "Plates differ");
  assert.equal(holdReasonLabel("plate_unreadable"), "Plate unreadable");
  assert.equal(holdReasonLabel("appearance_mismatch"), "Vehicle looks different");
  assert.equal(holdReasonLabel("duplicate_plate"), "Plate already inside");
});

test("plateIssueLabel names every plate issue", () => {
  assert.equal(plateIssueLabel("no_plate"), "No plate found");
  assert.equal(plateIssueLabel("plate_too_small"), "Plate too small");
  assert.equal(plateIssueLabel("plate_blurry"), "Plate blurred");
  assert.equal(plateIssueLabel("plate_too_dark"), "Plate too dark");
  assert.equal(plateIssueLabel("plate_overexposed"), "Plate overexposed");
  assert.equal(plateIssueLabel("plate_tilted"), "Plate tilted");
  assert.equal(plateIssueLabel("plate_not_on_vehicle"), "Plate not on a vehicle");
  assert.equal(plateIssueLabel("several_plates"), "More than one plate");
  assert.equal(plateIssueLabel("inference_failed"), "Camera or recognizer did not run");
});

test("heldFor says how long a vehicle has waited", () => {
  const now = new Date("2026-11-28T10:00:00Z");
  assert.equal(heldFor("2026-11-28T09:58:00Z", now), "2 min");
  assert.equal(heldFor("2026-11-28T09:59:40Z", now), "under 1 min");
  assert.equal(heldFor("2026-11-28T10:00:30Z", now), "under 1 min");
  assert.equal(heldFor("2026-11-28T08:45:00Z", now), "1 h 15 min");
  assert.equal(heldFor("2026-11-28T08:00:00Z", now), "2 h");
  assert.equal(heldFor("not a time", now), "");
});

test("heldLabel says so when nobody knows since when", () => {
  const now = new Date("2026-11-28T10:00:00Z");
  assert.equal(heldLabel("2026-11-28T09:58:00Z", now), "Held for 2 min");
  assert.equal(heldLabel(null, now), "Held, time unknown");
  assert.equal(heldLabel(undefined, now), "Held, time unknown");
  assert.equal(heldLabel("not a time", now), "Held, time unknown");
});

const plate = (display: string | null) => ({ display, norm: display });
const [p0, p1, loose] = [plate("30A-111.11"), plate("51K-123.45"), plate("59F1-234.56")];
const v0 = { plates: [p0] };
const v1 = { plates: [] as unknown[] };

/** Two vehicles, judged in the other order than listed, and one plate on neither. */
const photo = (over: object) =>
  ({
    origin: "camera",
    gate_id: "gate-car-out",
    model_set: "abc",
    analysis: { vehicles: [v0, v1], standalone_plates: [loose] },
    vehicles: [
      { index: 1, plate: null },
      { index: 0, plate: { index: 0 } },
    ],
    standalone: [{ plate: { index: 0 } }],
    subject_vehicle: null,
    subject_plate: null,
    ...over,
  }) as never;

test("subjectOf takes an upload's first vehicle and its judged plate", () => {
  const out = photo({ origin: "upload", vehicles: [{ index: 0, plate: { index: 0 } }] });
  assert.deepEqual(subjectOf(out), { position: 0, vehicle: v0, plate: p0 });
});

test("subjectOf gives an upload's first vehicle no plate when it has none", () => {
  // Another vehicle has one, and one is on neither: they are not this vehicle's.
  const out = photo({ origin: "upload" });
  assert.deepEqual(subjectOf(out), { position: 0, vehicle: v1, plate: null });
});

test("subjectOf takes an upload's standalone plate when there is no vehicle", () => {
  const out = photo({
    origin: "upload",
    analysis: { vehicles: [], standalone_plates: [p0, loose] },
    vehicles: [],
    standalone: [{ plate: { index: 1 } }],
  });
  assert.deepEqual(subjectOf(out), { position: null, vehicle: null, plate: loose });
  const empty = photo({ origin: "upload", vehicles: [], standalone: [] });
  assert.deepEqual(subjectOf(empty), { position: null, vehicle: null, plate: null });
});

test("subjectOf takes what the gate chose, though the plate is listed under another vehicle", () => {
  const out = photo({ subject_vehicle: 1, subject_plate: 0 });
  // Vehicle 1 of the analysis is first in the judged list.
  assert.deepEqual(subjectOf(out), { position: 0, vehicle: v1, plate: p0 });
  const second = photo({ subject_vehicle: 0, subject_plate: 1 });
  // Plate 1 counts on past the vehicles' plates, to the standalone one.
  assert.deepEqual(subjectOf(second), { position: 1, vehicle: v0, plate: loose });
});

test("subjectOf leaves a camera photo without a chosen vehicle without one", () => {
  const out = photo({ subject_plate: 1 });
  assert.deepEqual(subjectOf(out), { position: null, vehicle: null, plate: loose });
  assert.deepEqual(subjectOf(photo({})), { position: null, vehicle: null, plate: null });
});

test("gateNote says nothing for an upload", () => {
  assert.equal(gateNote(photo({ origin: "upload", gate_id: null })), null);
});

test("gateNote says when the photo was not analysed", () => {
  assert.equal(
    gateNote(photo({ model_set: "none" })),
    "gate-car-out. Not analysed: the recognizer gave no result.",
  );
});

test("gateNote says what the gate judged the photo on", () => {
  const two = { subject_vehicle: 0, analysis: { vehicles: [v0, v1], standalone_plates: [p1] } };
  assert.equal(
    gateNote(photo({ ...two, subject_plate: 1 })),
    "gate-car-out. Judged on vehicle 2 and plate 51K-123.45.",
  );
  assert.equal(gateNote(photo(two)), "gate-car-out. Judged on vehicle 2; no plate was found.");
  assert.equal(
    gateNote(photo({ ...two, subject_vehicle: null, subject_plate: 1 })),
    "gate-car-out. Judged on plate 51K-123.45, which is not on a vehicle of this lane.",
  );
  assert.equal(gateNote(photo({})), "gate-car-out. No plate and no vehicle of this lane were found.");
});

test("gateNote names a plate with no text read as unreadable", () => {
  const out = photo({
    subject_plate: 0,
    analysis: { vehicles: [], standalone_plates: [plate(null)] },
  });
  assert.equal(
    gateNote(out),
    "gate-car-out. Judged on plate (unreadable), which is not on a vehicle of this lane.",
  );
});
