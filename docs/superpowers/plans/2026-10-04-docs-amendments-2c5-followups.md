# Plan 2c-5 follow-ups: the docs 01–07 amendments

This file lists what plan 2c-5 deliberately left undone. The plan is
`docs/superpowers/plans/2026-10-04-docs-amendments-2c5.md`, and its spec is
`docs/superpowers/specs/2026-10-04-docs-amendments-2c5-design.md`. The spec's §15 records the plan
and spec statements that execution found wrong and corrected in the docs.

The items come from the eight task reviews, the final whole-branch review, and its fix wave. The
execution ledger that recorded them lived in a git-ignored workspace; this file is where they
survive. 2c-5 was the last plan of the 2c series.

**Acceptance.** All seven `check.py` gates pass on the branch head `c60cb3f`, which `main`
fast-forwarded to: `schemas-tests` 109, `backend-tests` 567 passed and 82 skipped, `db` 82, the
frontend's node tests 36, and `build`. A rerun on the merged `main` on 2026-10-05 passed the other
six gates; `db` could not start, because Docker Desktop was no longer running. The stale-word sweep
leaves 15 hits, each correct as written, about the pilot, in a revision history, or in doc `05`.

## 1. After the merge

Nothing runs differently: the plan changed no application code, so there is no rollout.

- **The backend image.** An in-image `pytest` run now skips nine more tests, the doc-facts tests:
  the image has no `docs/` (the test sits at `/app/tests`, and its guard skips there).
- **Keeping the docs in step.** A change to `VehicleType`, `VEHICLE_TYPE_CLASS` or `ColorName`, or
  to `platform/nodes.yaml` or `scripts/lot_geometry.py`, fails `test_doc_facts.py` until doc `02`
  §4.1/§4.2 or doc `07`'s Quantities table follows. The failure names the doc, the section and both
  values.

## 2. For plan 3 (the Unity simulation)

- **Doc `05`** still describes a 2×5 slot lot with a 10 m approach (its §2 scene and its approach
  distance). Plan 3 rebuilds the scene from `lot_geometry.py`; rewrite doc `05` with it, including
  the driven distances doc `01` §2 now gives (a motorbike about 39–56 m to its finger's aisle, a car
  about 66 m to the car aisle).
- Doc `01` §1 says the simulation assumes the 60-bay lot. That is true of the mock publisher now and
  of the Unity scene only after plan 3.

## 3. For the evaluation, and for doc 02's owner

- **The latency bounds disagree with each other.** NFR-1 asks a p95 under 5 s and a maximum of
  10 s. Doc `04` §6.4 now predicts 3–6 s for the ultrasonic p95 (a change needs two 3.0 s sweeps),
  and the camera's 2-of-3 confirmation at a 3 s tick has the same shape. FR-6.8 and done-item 7 in
  doc `02` still say 30 s, and done-item 3 says 5 s for the same physical event. Decide which bound
  each figure is, then reconcile NFR-1, FR-6.8 and items 3 and 7.
- **The cross-talk angle for a motorbike saddle.** Doc `04` §4.4 now says that at 47°, the top of
  §4.2's large-flat-target range, the saddle and the low scooter would bleed (−0.05 and −0.15 m).
  Measure it on the pilot with the reference targets (doc `07` T9).
- **A scooter's footboard** at 0.55 m would read 1.85 m, 5 cm inside the 1.90 m threshold. Measure
  it on the pilot.

## 4. For Phase 2 (the zone camera node)

- Doc `04` §3.1 says a zone's mask class set follows `zones.accepts`. `ZoneConfig`
  (`sp_schemas/mqtt.py`), the only config a zone node receives, has no `accepts` field. Add it, or
  say how the node learns its class.

## 5. Doc fixes deferred

Each is small, and none is wrong in a way the report would repeat. Grouped by doc.

**Doc 01**
- §4.4's node Y says "to its bay", but the 39–66 m is measured to the aisle mouth; a bay adds up to
  about 5 m in a finger, 12.5 m in the car area. §2 says "aisle".
- §4.4's node V does not say that the entry plate must have been read (`tag_mismatch_at_entry`
  needs one).
- Untouched sections, stale: §3.2 AD-1's "10 m"; §4.3 item 8's "10 m" and "A3"; §4.2 item 5's
  `available_slots > 0`; §4.2 item 6's "a motorbike in front"; §6's "~4 zone cameras".

**Doc 02**
- The traceability row cites `04` §7 and CON-4 cites `04` §5.4; doc `04` has neither (both
  pre-existing).
- FR-4.8 names "the motorbike-lot design" without its path; cite
  `docs/superpowers/specs/2026-09-09-motorbike-lot-design.md` §5.1.
- FR-10.4's "per lot" does not say lot or pilot.
- NFR-7 is dated "2026-10-04"; doc `06` §4.3 says "the day up to 2026-10-04 05:20 UTC". Use one form.

**Doc 03**
- §2.1 opens "Index 3 is a free position" with no length; at length 7 it is a determined digit
  (the later clause now says "at length 8 or 9").
- Stage 2 still describes `ml/assets/vn_plate_rules.json` and a series whitelist; the shipped
  Stage 2 is `is_valid_plate` with `VALID_PROVINCE_CODES` (spec §5 kept Stage 2 unchanged).
- Untouched sections, stale: §1, §3.4, §4, §4.1 and §8 give a COCO set without `motorcycle` and
  "7 classes" where `VehicleType` has 12.

**Doc 04**
- §4.4's car-bay footprint table labels 40° "worst case, large flat target", while the motorbike
  paragraph calls 47° the top of that case. The car-bay conclusion holds at 47° (D = 2.09 m, inside
  2.5 m).
- §3.5's Lens row says the footprint needs about 91° × 60°; a 2.8 mm lens gives about 90° × 58.7°,
  and the finger itself needs only about 75° × 59°.
- §4.5's "Use that headroom for filtering" lost its antecedent when the "~16× faster" sentence went.
- §4.4's "with no margin (0.004 m)" uses the `0.50 m − D/2` boundary formula, which the doc does not
  state; the 0.55 m low scooter is a bleed height, not one of the "every case" readings.
- §4.4's Options 2 and 3 are car-bay geometry, but the summary table extends them to the lot's 60
  bays.
- "130° to see 5 m of row each way" means both 5 m rows seen from the aisle mouth; mid-finger a
  camera sees 2.5 m each way. The wording follows parent spec §3.1.

**Doc 06**
- §4.1's gate `config` comment names `accepts` and `map_xy`; the seed also writes `direction` and
  `map_label`.
- §7.10 leaves out adding a card and "make available".
- §8.2's contrast cell keeps a trailing full stop.
- Untouched sections, stale: §2's layout; §4.2's omitted columns; §5.2's ACL wording; §6's service
  table (no `LOT_FULL`, availability per zone only); the §7 intro; §7.2's missing class filter;
  §8.2's "service worker" (there is none).

**Doc 07**
- N1's "about 14 ports" leaves out the four G1 cameras the lot prices (about 18 if they are
  bought); a third switch would move the total by USD 18.
- N3 has one gate rail for two plazas, while N4 is per plaza.
- N10's pilot quantity of 4 is not explained (the lot's rule gives 3).
- §1's "~2× headroom" for a zone node is carried over; with two cameras on a Pi 5 at about 1.2 s a
  frame, it is nearer 1.25×.
- §2.1's heading says "one per gate lane", but G5 and G13 are not.

**The earlier specs**
- The parent spec's §2.1 note says the ≈ 20 m holds "only from the motorbike barrier"; the car
  barrier is 18 m from M4, so "only" is wrong.
- The parent spec's §11 note's "§3–§8" also spans §7 (doc `06`), which §11's table does not list.

**The test**
- `test_doc_facts.py` overwrites a type listed under two classes in §4.1 without saying so, and a
  malformed Quantities cell raises a bare `ValueError` that names no doc or row.

**`platform/README.md`** says that time conversion happens only in `format.ts` (the foundation
follow-ups).

**`docs/README.md`**'s OD-1 row says "Raspberry Pi 5 8GB × 2" (the lot has five) and points to
`07` §3 for a comparison that is in §1.

## 6. The plan and the spec

- Spec §1–§14 and the plan keep their original wording ("seven fingers", FR-5.1's "one finger of 10
  bays", "≈ 25 m driven", FR-1.9's `LOT_FULL` at capture, FR-2.7's "one confusable character", the
  30 s sizing, "the box of its finger or row"). Spec §15 records each correction, and the docs carry
  the corrected statements.

## 7. Accepted as is

- Doc `06` §5.1's motorbike gate-event example uses `plate_line_type: "single"`; doc `03` §2 allows
  the one-line form.
- Doc `07` §3's rounded pilot VND figures re-add to 38.6 M against the stated 38.5 M; 38.5 M is
  1 481 × 26 000.
- `test_doc_facts.py`'s §4.2 check scans the whole section, prose included; a stray backticked word
  there fails loudly, with a clear message.
