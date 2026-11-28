# Plan 4e: docs, and the fixes a guard or operator would hit — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close plan 4 in two parts.
- Docs `02`, `03`, `06` and `platform/README.md` describe what plans 4a–4d built (spec §11).
- The 4d leftovers that a guard or an operator would actually hit are fixed.

**Architecture:**
- **Code.** Three small backend changes: one rule for a typed plate, held vehicles listed by hold time, and the `inference_failed` contract wording. Two frontend fixes and their pure helpers: Enter in the review queue, and the release payload. Tests the 4d reviews asked for. Two Unity EditMode tests, now that the `unity` gate runs.
- **Docs.** The doc tasks change prose only. `test_doc_facts.py` and a new cross-reference check keep them honest.

**Tech Stack:**
- Backend: FastAPI and SQLAlchemy.
- Contract: pydantic `sp_schemas`.
- Frontend: Next.js and TypeScript with node:test.
- Simulation: Unity 6 EditMode tests (NUnit).
- Docs: Markdown.

**Spec:** `docs/superpowers/specs/2026-11-24-vehicle-recognition-4-design.md` (§11 Docs, §12 Rollout, §13 plan shape). The 4d follow-ups are the input for the fixes: `docs/superpowers/plans/2026-11-27-vehicle-recognition-4d-followups.md` §5. Read both.

## Decisions recorded while planning

1. **Scope (the user, 2026-11-28).** Plan 4e covers the docs of spec §11 plus the 4d follow-ups that a guard or operator would hit. The rest of 4d follow-ups §5 stays parked:
   - the `session_engine.py` split;
   - the appearance lookup's query count;
   - the post-commit audit gap in send-to-gate;
   - the streak dedupe index;
   - out-of-order captures across two cars;
   - the cost of the recognition-id subqueries;
   - the mock's release stall;
   - Unity's in-flight release on Play stop;
   - the hand-written `ParkingSession` type.
2. **Rollout (§12) is done.**
   - 4c went live on 2026-11-26 at migration `0006`.
   - 4d went live on 2026-11-28 at `0007`. Its backup is `D:/spl-backups/spl-0006-before-4d-2026-11-28.dump`.
   - 4e has no migration. Its rollout, after the merge and with the user's OK, rebuilds the backend and the frontend. The mock and Unity change only in tests.
3. **One rule for a typed plate.**
   - A plate typed by staff counts as read whenever it is non-empty after `normalise_plate`, whatever its grammar. Spec R5 says the typed plate "counts as a read plate", and §6.9 says "an empty plate leaves the session unreadable". The label normaliser already accepts unusual plates.
   - The rule is `typed_plate_readable`. The review queue's entry plate and the release's exit plate both use it.
   - Today release requires `is_valid_plate`, and that is the inconsistency the 4d final review found.
4. **A plate typed on a held session.**
   - It is recorded as the staff's (`plate_in_source = manual`, readable) and changes nothing else. The session stays held, the decision is not re-run, and no gate command is sent. This follows spec §6.6: only Release opens a held barrier.
   - Today the plate is stored but still marked `ocr`, so the session sheet's "Typed by staff" badge is missing.
5. **Held order.**
   - The oldest hold comes first. A hold's time is its `held_at`, the timestamp of the session's newest linked exit capture, as `_held_at()` computes it. Ties go by session id.
   - The review queue keeps held sessions first and orders them the same way.
6. **Enter in the review queue.** After an operator picks a queue item, presses Skip or presses Confirm, focus moves to the plate input, so the next Enter confirms the item on screen. Today focus stays on the clicked button, and Enter re-presses it.
7. **The release notice.** A notice about a failed release clears 20 s after it appears, as well as when its session leaves the held list.
8. **New requirement IDs in doc `02`.**
   - New: FR-3.11 to FR-3.13, FR-4.10 to FR-4.13, and FR-8.12.
   - Rewritten: FR-4.5 and NFR-9.
   - Nothing is renumbered, and FR-1.5 is unchanged (spec §11).

## Global Constraints

- **Language.** Docs are in English. The dashboard stays English (spec §7.6).
- **Facts.** Copy every number from the spec, the 4b/4c/4d follow-ups or `ml/reports/`, and keep its unit.
- **Public test splits.** Every model figure is measured on a public test split and says so. FR-3.1's 92 % is neither claimed nor measured (spec §2, anti-goals).
- **Requirement IDs are stable.** No existing ID is renumbered or reused. New rows go at the end of their table.
- **`platform/backend/tests/test_doc_facts.py` keeps passing.** Doc `02` §4.1 and §4.2, the taxonomies, do not change (spec §11).
- **Revision history.** Each amended doc gains one row in its existing table, in that table's format: `| 2026-11-28 | 4e (`docs/superpowers/specs/2026-11-24-vehicle-recognition-4-design.md` §11) | <sections changed> | <what changed and why> |`.
- **Never commit** `docs/demo/`, anything under `.superpowers/`, images, or credentials.
- **Commit trailer**, exactly: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`
- **Gates.**
  - Run them with `D:/SmartParkingLot/platform/.venv/Scripts/python.exe platform/check.py`, from the worktree root.
  - `--fast` runs per task. `--only db` is for database work and needs Docker Desktop running; never start it yourself.
  - `--only unity` needs the user signed in to Unity Hub and no editor open on `sim/unity`.
  - Never touch the live compose project `smartparkinglot`.
- **Worktree frontend.** A worktree has no `node_modules`. Run `npm ci` in `platform/frontend` once before the frontend gates.

## Review Focus

1. **A requirement ID cited where doc `02` does not define it.** Doc `03`, doc `06` or the README might cite an FR ID that doc `02` lacks or defines differently. Task 8's cross-reference check fails on any such ID.
2. **A doc sentence that reads as "FR-3.1 is met".** That would come from the public-split figures. Task 6 greps doc `03` for `92` and for "FR-3.1", and each hit must say the figure is not measured on gate images.
3. **Two vehicles held in the opposite order to their entry.** The one waiting longer at the arm is listed first, in the held panel and in the review queue. Task 1 tests it.
4. **An operator clicks a queue item and presses Enter.** That item is confirmed, not the button pressed again. Task 2 pins it with `shortcutApplies` and the focus move; the browser check at rollout (Task 9) covers it.
5. **A guard types an unusual exit plate at release.** It is recorded as a read plate, exactly as an entry plate typed in the review queue is. Task 1 tests it.

---

### Task 1: Backend: one typed-plate rule, held by hold time, the `inference_failed` wording

**Files:**
- Modify: `platform/backend/app/services/session_rules.py` (add `typed_plate_readable`)
- Modify: `platform/backend/app/api/v1/sessions.py` (the PATCH plate branch, about :288-308; `/held` ordering, about :234; the review queue's `order_by`, about :216)
- Modify: `platform/backend/app/services/session_engine.py` (`release`, about :898-901)
- Modify: `platform/shared/sp_schemas/sp_schemas/mqtt.py:79-82` (the description of `GateEvent.plate_issues`)
- Regenerate: `platform/shared/schemas/gate_event.json`
- Test: `platform/backend/tests/test_session_rules.py`, `platform/backend/tests/test_db_release.py`, `platform/shared/sp_schemas/tests/test_gate_integration_contract.py`

**Interfaces:**
- Produces: `typed_plate_readable(plate: str | None) -> bool` in `session_rules.py`.

- [ ] **Step 1: Write the failing tests**

```python
# test_session_rules.py
@pytest.mark.parametrize("typed, readable", [
    ("59F123456", True), ("ZZ123", True), ("", False), (None, False),
])
def test_typed_plate_readable_is_any_nonempty_plate(typed, readable):
    assert typed_plate_readable(typed) is readable
```

Add these db tests to `test_db_release.py`. They reuse that file's helpers for making a held session and for capturing gate commands.

- `test_db_release_typed_exit_plate_counts_as_read_whatever_its_grammar`
  - Release a held session with `plate_out="ZZ123"`.
  - Assert `plate_out == "ZZ123"` and `plate_out_readable is True`.
- `test_db_typing_a_plate_on_a_held_session_records_it_as_staffs_and_keeps_the_hold`
  - Send `PATCH {"plate_in": "59F123456"}` to a held session.
  - Assert status 200, `plate_in_source == "manual"`, `plate_in_readable is True`, `held is True`, and `exit_hold_reason` unchanged.
  - Assert no gate command was sent.
  - Assert the audit row's `changes` holds `plate_in_source` and `plate_in_readable` before/after pairs.
- `test_db_held_list_is_oldest_hold_first`
  - Session A enters first and is held second. Session B enters second and is held first; their exit captures are 10 s apart.
  - `GET /sessions/held` returns ids `[B, A]`.
  - The first two items of `GET /sessions/review` are `[B, A]`.

```python
# test_gate_integration_contract.py
def test_gate_event_plate_issues_says_what_a_node_without_inference_sends():
    text = GateEvent.model_fields["plate_issues"].description
    assert "inference_failed" in text and "FR-1.5" in text
```

- [ ] **Step 2: Run them to see them fail**

Run: `D:/SmartParkingLot/platform/.venv/Scripts/python.exe platform/check.py --only schemas-tests,backend-tests`, then `--only db`.

Expected:
- `typed_plate_readable` is not defined.
- The release test fails on `plate_out_readable` (it is False today).
- The PATCH test fails on `plate_in_source`.
- The order test fails on `[A, B]`.
- The description test fails.

- [ ] **Step 3: Implement**

- **`typed_plate_readable`** is `bool(plate)` after `normalise_plate`. Its docstring cites R5 and §6.9.
- **PATCH.**
  - When `body.plate_in` is not None, apply `typed_plate_readable(corrected)` whether the session is held or not:
    - a typed plate sets `plate_in_source` to `manual` and `plate_in_readable` to True;
    - an empty one sets `plate_in_readable` to False and leaves the source as it was, as today.
  - A held session still changes nothing else: no decision and no gate command.
  - Keep the audit's before/after pairs.
  - Replace the comment "a typed plate on a held session is only stored" with decision 4.
- **`release`** sets `ps.plate_out_readable = typed_plate_readable(plate_out)`.
- **`/held`** orders by `_held_at().asc()`, then `ParkingSession.id.asc()`.
- **The review queue** orders by `_held().desc()`, then `_held_at().asc().nulls_last()`, then `ParkingSession.created_at.asc()`.
- **`GateEvent.plate_issues` description**, exactly:
  > Why the plate is unreadable. A node that captured an image but could not run its inference sends ["inference_failed"]: at the exit that counts as no capture, so the card opens the barrier (FR-1.5, R9) instead of holding it. Without it, a capture with no plate is an unreadable plate and holds the exit (R4). Optional: the mock and Unity send none.
- **Regenerate** the JSON Schemas: from `platform/`, run `python -m sp_schemas.export_jsonschema shared/schemas`, using the host venv's python.

- [ ] **Step 4: Run the gates**

Run: `--fast`, then `--only db`.

Expected: all pass. The `contract` gate shows no drift. If the Unity DTO generator emits descriptions, it reports the drift by name; regenerate with `sim/unity/tools/generate_csharp_dtos.py` as its `--help` says.

- [ ] **Step 5: Commit**

```bash
git add platform/backend platform/shared
git commit -m "fix: one rule for a typed plate, held vehicles by hold time, and what a node without inference sends"
```

### Task 2: Frontend: Enter in the review queue, the release payload, the stale notice

**Files:**
- Modify: `platform/frontend/src/lib/review-selection.ts` (add `shortcutApplies`)
- Modify: `platform/frontend/src/app/admin/review/page.tsx` (the keydown guard, about :115-135; the queue item `onClick`, about :249; Skip and Confirm, about :229-232)
- Modify: `platform/frontend/src/lib/recognition.ts` (add `releaseBody`)
- Modify: `platform/frontend/src/components/held-vehicles.tsx` (`release()`, about :75-90; the notice, about :188-236)
- Test: `platform/frontend/tests/review-selection.test.ts`, `platform/frontend/tests/recognition.test.ts`

**Interfaces:**
- Produces: `shortcutApplies(target: { id: string; tagName: string; isContentEditable: boolean } | null, plateInputId: string): boolean`.
- Produces: `releaseBody(note: string, plateOut: string): { note?: string; plate_out?: string }`.

- [ ] **Step 1: Write the failing tests**

```ts
// review-selection.test.ts
test("the queue's shortcuts apply on the plate input and outside any control", () => {
  const el = (tagName: string, id = "", isContentEditable = false) => ({ tagName, id, isContentEditable });
  assert.equal(shortcutApplies(el("INPUT", "review-plate"), "review-plate"), true);
  assert.equal(shortcutApplies(el("BODY"), "review-plate"), true);
  assert.equal(shortcutApplies(null, "review-plate"), true);
  assert.equal(shortcutApplies(el("BUTTON"), "review-plate"), false);
  assert.equal(shortcutApplies(el("INPUT", "release-note"), "review-plate"), false);
  assert.equal(shortcutApplies(el("TEXTAREA"), "review-plate"), false);
  assert.equal(shortcutApplies(el("SELECT"), "review-plate"), false);
  assert.equal(shortcutApplies(el("DIV", "", true), "review-plate"), false);
});

// recognition.test.ts
test("the release body trims and leaves out empty fields", () => {
  assert.deepEqual(releaseBody("  ", ""), {});
  assert.deepEqual(releaseBody(" checked papers ", " 59f1 234.56 "), { note: "checked papers", plate_out: "59f1 234.56" });
  assert.deepEqual(releaseBody("", "51K12345"), { plate_out: "51K12345" });
});
```

- [ ] **Step 2: Run them to see them fail**

Run: `--only frontend`. Expected: both helpers are not exported.

- [ ] **Step 3: Implement**

- **`shortcutApplies`** returns false for `INPUT`, `TEXTAREA`, `SELECT` and `BUTTON` unless the element's `id` is `plateInputId`, and false for contentEditable. Otherwise, including null, it returns true.
- **The page's keydown handler** calls `shortcutApplies(event.target instanceof HTMLElement ? event.target : null, PLATE_INPUT_ID)`.
- **Focus.** After a queue item click, Skip, or a finished Confirm, the plate input gets focus (decision 6). Use a ref or `document.getElementById(PLATE_INPUT_ID)`, after the selection has rendered.
- **`release()`** posts `releaseBody(note, plateOut)`.
- **The notice** also clears 20 s after it is set (`NOTICE_TTL_MS = 20_000`, decision 7). Clear the timer on unmount and when a newer notice replaces it.

- [ ] **Step 4: Run the gates**

Run: `--only frontend,build`. Expected: pass.

- [ ] **Step 5: Commit**

```bash
git add platform/frontend
git commit -m "fix: Enter in the review queue confirms the item on screen; the release notice expires"
```

### Task 3: The tests the 4d reviews asked for

**Files:**
- Test: `platform/backend/tests/test_recognition_rules.py`, `platform/backend/tests/test_db_exit_decision.py`, `platform/backend/tests/test_db_recognition_stats.py`, `platform/backend/tests/test_db_engine.py`, `platform/backend/tests/test_mock_journeys.py`, `platform/shared/sp_schemas/tests/test_gate_integration_contract.py`

These are tests of behaviour that already ships. If one fails, the code is wrong: fix the code in this task, and say so in the report with the failing assertion.

- [ ] **Step 1: Write the tests**

- **`test_readability_agrees_between_a_recognition_and_its_gate_event`** (in test_recognition_rules.py)
  - Build a grid over:
    - `conf` in `{plate_read - 0.01, plate_read, 0.99}`;
    - each plate check pass, warn and fail: width, sharpness, tilt, dark through `mean_v`, overexposed through `clipped_frac`;
    - plate norm valid (`59F123456`) and invalid (`59F1234S6`);
    - plus no plate at all.
  - For each case, run `checks = check_plate(plate, s)` and assert `plate_readable(plate, checks, s) == event_readable(plate.norm, plate.conf, plate_issues_from(plate, checks, s), s)`.
  - Use the default `RecognitionSettings()`.
- **`test_db_tag_holder_with_a_different_look_opens_and_is_flagged`** and **`test_db_uncertain_appearance_opens_and_is_flagged`** (in test_db_exit_decision.py)
  - The P4 row, end to end.
  - The first test: a registered tag whose entry read is unreadable, an exit read that matches the tag's plate, and two recognitions whose embeddings give `mismatch`.
  - The second test: readable matching plates whose embeddings give `uncertain`.
  - Both: the barrier opens, `needs_review` is true, `appearance_verdict` is as given, and one `appearance_mismatch` warning alert is raised. Use that file's helpers for uploads with embeddings.
- **`test_db_compare_a_vehicle_without_a_plate`** (in test_db_recognition_stats.py)
  - One side has a vehicle but no plate.
  - The plate comparison is "not comparable", and `exit_outcome` is the R4 hold sentence for an unreadable exit plate.
  - `test_db_compare_no_vehicle_and_unreadable_plate` already covers the no-vehicle case.
- **`test_a_tag_read_with_a_valid_confusable_is_the_tag_and_unflagged`** (in test_db_engine.py)
  - Restore the proof that 4d's change lost.
  - Pick, from `plates_match`'s own confusable table in `sp_schemas/plate.py`, a character pair where both readings make a valid plate. Use it to build a tag plate and a read that differ only there.
  - Assert no `mismatch_flag`, no `tag_mismatch`, `plate_in_readable is True`, `needs_review` false, and no alert.
  - Keep the existing invalid-grammar test as it is.
- **`test_release_in_plate_out_bounds`** (in test_gate_integration_contract.py)
  - Plates of 12 and 13 normalised characters: the 12-character plate is kept and the 13-character one is refused.
  - `""` and `None` become `None`.
  - `"!!!"` is refused.
  - `" 59f1-234.56 "` normalises to `"59F123456"`.
- **`test_a_normal_exit_emits_no_release_request`** (in test_mock_journeys.py)
  - An exit tap answered by an OPEN within the wait leaves the vehicle.
  - No `RequestRelease` appears in any tick's actions up to `GUARD_RELEASE_S[1] + 1` s later.

- [ ] **Step 2: Run them**

Run: `--fast`, then `--only db`. Expected: pass. A failure is a bug to fix here (see above).

- [ ] **Step 3: Commit**

```bash
git add platform/backend/tests platform/shared/sp_schemas/tests
git commit -m "test: readability agreement, appearance flags end to end, a valid confusable tag, release bounds, and no guard on a normal exit"
```

### Task 4: Unity: the released-exit test and the release status mapping

**Files:**
- Modify: `sim/unity/Assets/SmartParkingSim/Runtime/Bridge/PlatformApi.cs` (about :97-109)
- Test: `sim/unity/Assets/SmartParkingSim/Tests/EditMode/TrafficTests.cs:201-213`, `sim/unity/Assets/SmartParkingSim/Tests/EditMode/BridgeTests.cs`

**Interfaces:**
- Produces: `public static string ReleaseOutcome(int status)` in `PlatformApi`. It returns `"released"` for 200, `"already"` for 409, and `"failed"` otherwise.

- [ ] **Step 1: Write the failing tests**

- **`ReleasedExitFinishesAsLeft`.** Send the OPEN at `journey.ReleaseDue.Value + 1.0` and clear the barrier at `+ 3.0`. Today the OPEN goes at `tapped + 100`, which can come before the release tick.
  - Then assert `Outcome.Left`.
  - Also assert that the journey's card is free again, the same check `test_released_exit_leaves_with_card_freed` makes in Python. Find Traffic's card-pool accessor that the other card tests in TrafficTests.cs use.
- **`ReleaseOutcomeMapsTheBackendsAnswers`** (in BridgeTests.cs):

```csharp
Assert.AreEqual("released", PlatformApi.ReleaseOutcome(200));
Assert.AreEqual("already", PlatformApi.ReleaseOutcome(409));
Assert.AreEqual("failed", PlatformApi.ReleaseOutcome(401));
Assert.AreEqual("failed", PlatformApi.ReleaseOutcome(503));
```

- [ ] **Step 2: Run them to see them fail**

Run: `--only unity`. Expected: a compile error, because `ReleaseOutcome` does not exist. If the Unity licence is unavailable, stop and report NEEDS_CONTEXT with the gate's output.

- [ ] **Step 3: Implement `ReleaseOutcome`**

Extract `ReleaseOutcome` and call it from the release request. Keep the two log lines (released, and already released) and the warning for other statuses.

- [ ] **Step 4: Run the gate**

Run: `--only unity`. Expected: all EditMode tests pass, 97 of 97 (96 before this task, plus `ReleaseOutcomeMapsTheBackendsAnswers`).

- [ ] **Step 5: Commit**

```bash
git add sim/unity/Assets/SmartParkingSim
git commit -m "test(unity): a released exit frees its card, and the release status mapping"
```

### Task 5: Doc `02`: requirements for plan 4

**Files:**
- Modify: `docs/02-requirements.md`

- [ ] **Step 1: Rewrite FR-4.5 (spec §6.6, R4, R9, P4)**

The requirement keeps its ID and its M priority. It now says:
- The exit plate is compared with the expected plate: the entry plate if it is readable or was typed by staff, or else a registered tag's plate.
- A differing plate holds the barrier.
- An unreadable plate on either side holds the barrier.
- With no exit capture (an outage, or `inference_failed`), the card opens the barrier, the session is flagged, and one outage alert is raised per gate.
- Matching plates on vehicles that look different open the barrier, and the session is flagged for review.
- The acceptance criterion names the six rows of spec §6.6. It names `exit_hold_reason` (`plate_mismatch`, `plate_unreadable`), `exit_capture_missing`, the alerts `exit_camera_outage` and `gate_unreadable_streak`, and the streak rule: 3 consecutive captures, or 5 of the last 10.
- Add one sentence under the table, as FR-9.2 has: this reverses decision B4 of plan 2b, under which a missing plate was "an unknown, never a mismatch", except during an outage (R9). FR-1.5 keeps holding.

- [ ] **Step 2: Append the new rows**

FR-3.x rows, after FR-3.10:

| ID | Requirement | Pri | Acceptance criterion |
|---|---|---|---|
| FR-3.11 | Upload analysis (G1) | M | Plate in display form with its line type, class, a car's body type with its top three, colour name and swatch; each with confidence, a level (high, medium, low) and the quality checks with measured values, thresholds and a plain reason. JPEG, PNG and WebP up to 15 MB and 50 MP; EXIF removed; images never leave the machine |
| FR-3.12 | Measured confidence (P1) | M | From confirmed, usable uploads: per field n, accuracy and Wilson 95 % interval; plate exact match and character accuracy split 1-line and 2-line; the reliability table by the five confidence buckets; accuracy by quality status; confusion matrices; a model-version filter; fewer than 20 results says "not enough data yet" |
| FR-3.13 | Confirmed uploads export as training data (G6) | S | `scripts/export_recognitions.py` writes crops and labels for `ml/`, with pseudo-labelled character boxes where the detector's reading equals the confirmed plate |

FR-4.x rows, after FR-4.9:

| ID | Requirement | Pri | Acceptance criterion |
|---|---|---|---|
| FR-4.10 | Send as gate camera (P2) | S | An upload becomes a `GateEvent` through the same ingest path; an optional card UID binds or closes the session at once; upload sessions are `sim = true` and skip the vehicle registry; refused with 409 at a gate a simulator drives (R10) |
| FR-4.11 | Appearance matching (R3) | M | Two captures that came through the recognizer give `match`, `uncertain`, `mismatch` or `unknown` from similarity, colour and car type; different views ignore the similarity; it flags (P4) and never holds a barrier |
| FR-4.12 | Unreadable entry plates are flagged, and a plate typed by staff counts as read (R5) | M | An unreadable entry sets `needs_review`, stores its issues and raises an info alert (none for simulated entries); the barrier still opens (FR-1.5); a non-empty plate typed in the review queue sets `plate_in_source = manual` and makes the entry readable; the original read stays in `plate_in_original` (FR-3.9) |
| FR-4.13 | A held barrier opens only by Release, which records the approver (R4, R11) | M | `POST /api/v1/sessions/{id}/release` closes a held session with its fee, opens the exit barrier, and records who released it and when; 409 for a session that is not held; the mock and Unity release their own held vehicles after 60–120 s, recorded as the simulator; the held panel is on the live overview and at the top of the review queue |

FR-8.x row, after FR-8.11:

| ID | Requirement | Pri | Acceptance criterion |
|---|---|---|---|
| FR-8.12 | Light and dark themes for the admin dashboard and the login page (R8, G7) | S | The first visit follows the system preference; a stored choice wins; no flash on load; every admin page legible in both; the board stays dark |

- [ ] **Step 3: Update NFR-9 and the traceability table**

- **NFR-9's target** adds: uploaded recognition images follow `MEDIA_RETENTION_DAYS` while unlabelled, and labelled ones are kept as the dataset; uploads are stored without EXIF; upload images are served only to signed-in users.
- **§1's traceability table** adds FR-3.11 to FR-3.13 and FR-4.10 to FR-4.13 to the recognition row's "Covered by".

- [ ] **Step 4: Add the revision-history row**

The row lists FR-3.11–3.13, FR-4.5, FR-4.10–4.13, FR-8.12, NFR-9 and §1. It says that 8 requirements are new, 2 are rewritten, and none is renumbered.

- [ ] **Step 5: Verify**

Run: `--only backend-tests`. Expected: `test_doc_facts.py` passes.

Then confirm by eye that every new table row has four cells.

- [ ] **Step 6: Commit**

```bash
git add docs/02-requirements.md
git commit -m "docs(02): plan 4's requirements: the exit decision, uploads, measured confidence, release, and the theme"
```

### Task 6: Doc `03`: what plan 4 built

**Files:**
- Modify: `docs/03-vehicle-recognition.md`

- [ ] **Step 1: Add `## 9. What plan 4 built` after §8, before "Sources"**

It has six subsections. Every figure is copied from the files named here.

**9.1 Built against §4.** A table with the columns component, what §4 recommended, what was built, and why:
- **Plate OCR:** the YOLO11n character detector, with characters grouped into one or two rows, then the corrector.
- **Body type:** a frozen SigLIP 2 base encoder plus a small head over five types. `truck` comes from the vehicle detector's rule, and `other` from a threshold.
- **Colour:** the §5 rules, capped at medium when the vehicle fills more than 85 % of the image, which is the motorbike rider case.
- **Plate detection:** the fast-alpr detector, not fine-tuned (there are no gate images yet).
- **Vehicle detection:** YOLO11 COCO.

Take the details from spec §4.2–§4.4 and §16.

**9.2 Results on public test splits.** Use 4b follow-ups §1, and the reports `ml/reports/2026-11-24-plate-ocr.md`, `2026-11-24-body-type.md` and `2026-11-25-export.md`:
- OCR: 172 of 183 plates exactly against the baseline's 169; 2-line 157/165 against 151/165; 1-line 15/18 against 18/18.
- Body type: 98.2 % against the zero-shot baseline's 90.2 %, with the test split's composition caveat (4b follow-ups item 4).
- Container latency: p95 950 ms at 1080p and 1116 ms at 12 MP (4c follow-ups §2).
- One sentence that FR-3.1's 92 % is about real gate images and is not measured here.

**9.3 Quality checks and levels.**
- The seven measurements of spec §5.3.
- The thresholds of spec §16 (4c): read 0.70 and high 0.85; sharpness, brightness and glare; tilt.
- The level rule of spec §6.3.
- The rule that the recognizer measures and the backend judges.

**9.4 Measured confidence.** The Wilson 95 % interval, the five buckets, and the N < 20 rule (spec §6.4). Then the user's step: 30 own phone photos labelled (spec §10.5), marked as phone photos.

**9.5 Motorbikes.** A motorbike is "motorbike", with no subtype (R2). The five motorbike types stay in the taxonomy unused, so doc `02` §4.1 is unchanged.

**9.6 Licences.** Ultralytics is AGPL-3.0, and the fast-plate-ocr global model's data is CC-BY-NC-ND. Both are acceptable for an academic pilot that redistributes nothing (spec §14).

- [ ] **Step 2: Add pointers**

Under the §4 table and under §4.1, add one line: "What plan 4 built differs from this recommendation; see §9."

- [ ] **Step 3: Add the revision-history row**

The row lists §4, §4.1 and §9.

- [ ] **Step 4: Verify Review Focus 2**

Run: `grep -n "92\|FR-3.1" docs/03-vehicle-recognition.md`.

Expected: every hit is either the original §8 target or §9's sentence saying it is not measured on gate images.

- [ ] **Step 5: Commit**

```bash
git add docs/03-vehicle-recognition.md
git commit -m "docs(03): what plan 4 built against the recommendation, with its public-split results"
```

### Task 7: Doc `06`: the recognizer, the routes, the tables and the phase

**Files:**
- Modify: `docs/06-iot-platform-claude-code-guide.md`

- [ ] **Step 1: Amend the sections**

The facts come from spec §5, §6 and §7 and the 4c/4d plans' "Decisions recorded while planning".
- **§2, repository layout:**
  - `platform/recognizer/`, with `spl_recognizer/` and `models/` (git-ignored except `manifest.json`);
  - `ml/` at the root;
  - in the backend: `api/v1/recognitions.py`, `api/internal.py`, `services/recognition_rules.py`, `services/session_rules.py` and `services/send_to_gate.py`.
- **§4.1, tables:**
  - `recognitions` and `recognition_settings`;
  - the session columns of `0007`;
  - the detection columns `origin`, `recognition_id` and `plate_issues`.
- **§6, the services table:**
  - a `recognizer` row: it measures, the backend judges, it has no published port, and its models are pinned by the manifest;
  - `session_engine`'s row gains the exit decision, holds, release and the alerts;
  - a `send_to_gate` row.
- **§6.1, the admin API:**
  - the `/api/v1/recognitions` routes of spec §6.2;
  - `/api/v1/recognitions/{id}/send-to-gate`;
  - `GET|PUT /api/v1/settings/recognition`;
  - `GET /api/v1/sessions/held`;
  - `POST /api/v1/sessions/{id}/release`;
  - a short "Internal (`SIM_CONTROL_TOKEN`)" block with `POST /api/internal/sim/reset` and `POST /api/internal/sim/release`.
- **§7:**
  - §7.1 gains the "Held at exit" panel;
  - §7.3 gains the held vehicles at the top and the readability badges;
  - §7.9 gains the Recognition section;
  - a new `### 7.11 /admin/recognition`, with Analyze, Compare, Evaluate and History, as built.
- **§9:** a new `### Phase 8 — Recognition from uploads (plan 4)`.
  - Its "Build:" line names the recognizer, `ml/`, the recognition page, send-to-gate, the exit decision and the simulated guard.
  - Its DoD has these ticked items, with the run dates from the 4c and 4d follow-ups §2:
    - the uploads analyse within the latency budget;
    - send-to-gate drives R4, R5 and P4;
    - a held vehicle is released from the panel with the approver recorded;
    - the simulated guard releases holds in 60–120 s.
  - It has these unticked items:
    - 30 phone photos labelled (spec §10.5);
    - FR-3.1 measured on real gate images.
- **§11, the compose skeleton:** the `recognizer` service, with a read-only models mount and no ports.

- [ ] **Step 2: Add the revision-history row**

The row lists §2, §4.1, §6, §6.1, §7.1, §7.3, §7.9, §7.11, §9 and §11.

- [ ] **Step 3: Verify**

Run: `--only backend-tests`. Expected: pass.

Then confirm by eye that every route listed exists in `platform/backend/app/api/`; grep each path.

- [ ] **Step 4: Commit**

```bash
git add docs/06-iot-platform-claude-code-guide.md
git commit -m "docs(06): the recognizer, the recognition and release routes, the new tables and phase 8"
```

### Task 8: `platform/README.md`, and the cross-reference check

**Files:**
- Modify: `platform/README.md` (the "Recognizer" section, about :189-204; the gates table, about :125-140)
- Create: `platform/backend/tests/test_doc_crossrefs.py`

**Interfaces:**
- Consumes: `section` from `test_doc_facts.py`. Import it rather than copying it.

- [ ] **Step 1: Write the failing test**

```python
def test_every_requirement_id_the_docs_cite_is_defined_in_doc_02():
    defined = set(re.findall(r"^\| (FR-\d+\.\d+|NFR-\d+|CON-\d+) \|", (DOCS / "02-requirements.md").read_text(encoding="utf-8"), re.M))
    for path in (DOCS / "03-vehicle-recognition.md", DOCS / "06-iot-platform-claude-code-guide.md", DOCS.parent / "platform" / "README.md"):
        cited = set(re.findall(r"\b(FR-\d+\.\d+|NFR-\d+|CON-\d+)\b", path.read_text(encoding="utf-8")))
        assert cited <= defined, f"{path.name} cites {sorted(cited - defined)}, which doc 02 does not define"
```

It skips without `docs/`, exactly as `test_doc_facts.py` does (the same `pytestmark`).

- [ ] **Step 2: Run it**

Run: `--only backend-tests`.

Expected: it passes if Tasks 5 to 7 cite only defined IDs. A failure names the doc and the ID; fix that doc in this task.

- [ ] **Step 3: Update the README's "Recognizer" section**

Add 4d's operational facts:
- The mock and Unity use `SIM_CONTROL_TOKEN` for `/api/internal/sim/release` as well as for `sim/reset`. Without the token they do not release their held vehicles, and the holds time out at 180 s.
- Send-to-gate answers 409 at a gate a simulator drives, and for 300 s after the mock stops.
- Migration `0007`'s downgrade refuses while any session is held. Release or force-close those sessions first, then run `alembic downgrade 0006`.

In the gates table, the `unity` row says it needs the user's Unity Hub sign-in and no editor open on `sim/unity`.

- [ ] **Step 4: Commit**

```bash
git add platform/README.md platform/backend/tests/test_doc_crossrefs.py
git commit -m "docs(readme): holds, the simulated guard and rollback; test that cited requirement ids exist"
```

### Task 9: Acceptance, the spec's §16 entry and the 4e follow-ups

**Files:**
- Modify: `docs/superpowers/specs/2026-11-24-vehicle-recognition-4-design.md` §16 (append a "Recorded while writing plan 4e" entry)
- Create: `docs/superpowers/plans/2026-11-28-vehicle-recognition-4e-followups.md`

- [ ] **Step 1: Run every gate**

Run: `check.py` with no options, then `--only unity`.

Expected: every gate passes. `ml` may be skipped in a worktree with no `ml/.venv`; say so.

- [ ] **Step 2: Append to spec §16**

Add an entry "Recorded while writing plan 4e (2026-11-28)" holding decisions 1, 3, 4 and 5 of this plan, one bullet each, in the style of the 4c and 4d entries.

- [ ] **Step 3: Write the 4e follow-ups**

The doc has five sections:
1. **What 4e delivered.** One line per task, with its commit.
2. **The rollout record.**
   - 4c went live on 2026-11-26 at `0006`.
   - 4d went live on 2026-11-28 at `0007`, with the backup path.
   - 4e's own rollout: rebuild the backend and frontend after the merge, with the user's OK.
   - Then the browser check in the live review queue: pick an item, press Enter, and that item is confirmed. Use a session the user agrees can be confirmed, or check focus only, without pressing Enter.
3. **The user's step.** 30 phone photos (spec §10.5).
4. **Parked.** Decision 1's list, and the 4b and 4c parked items still open: the colour grid search, the 1-line OCR guard, deskew, and the truck set.
5. **Rulings.** Whatever execution decided.

- [ ] **Step 4: Commit**

```bash
git add docs/superpowers/specs/2026-11-24-vehicle-recognition-4-design.md docs/superpowers/plans/2026-11-28-vehicle-recognition-4e-followups.md
git commit -m "docs: plan 4e acceptance, the spec's 4e entry, and the follow-ups"
```
