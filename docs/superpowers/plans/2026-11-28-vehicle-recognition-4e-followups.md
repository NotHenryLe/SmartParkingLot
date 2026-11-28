# Plan 4e follow-ups: docs, and the fixes a guard or operator would hit

Plan: `docs/superpowers/plans/2026-11-28-vehicle-recognition-4e-docs-and-fixes.md`. Spec:
`docs/superpowers/specs/2026-11-24-vehicle-recognition-4-design.md` (§11, §12; §16 has the 4e
entry). Plan 4e is the last of plans 4a–4e.

## 1. What plan 4e delivered

| Task | Commit | What |
|---|---|---|
| 1 | `51b6fe9` | A plate typed by staff counts as read whatever its grammar, in the review queue and at release. A plate typed on a held session is recorded as the staff's and moves nothing else. Held vehicles are listed longest held first, in the held panel and in the review queue. `GateEvent.plate_issues` says that a node without inference sends `inference_failed`. |
| 2 | `9500489` | In the review queue, Enter confirms the session on screen: focus returns to the plate field after a click on a queue item, Skip or Confirm. A failed-release notice clears after 20 s. |
| 3 | `aec1abf` | Tests the 4d reviews asked for: readability agreement between an upload and its gate event (a grid over every check), the appearance rows end to end (a tag holder, and `uncertain`), compare with a plateless vehicle, a valid confusable tag, release plate bounds, and no guard request on a normal exit. |
| 4 | `4bff0e7` | Unity: a released exit frees its card, and `PlatformApi.ReleaseOutcome` maps the backend's answer. |
| 5 | `27847b6` | Doc `02`: FR-4.5 is rewritten for the exit decision, reversing part of B4. FR-3.11–3.13, FR-4.10–4.13 and FR-8.12 are new, and NFR-9 is amended. |
| 6 | `70924b3` | Doc `03` §9: what plan 4 built against §4, the public-split results, the quality checks, measured confidence and the licences. |
| 7 | `6c7873a` | Doc `06`: the recognizer, the `ml/` workspace, the tables and columns, the routes, the pages and Phase 8. |
| 8 | `aa7fc1f` | The README: holds, the simulated guard, and the `0007` rollback. `test_doc_crossrefs.py` checks that every requirement ID docs `03` and `06` and the README cite exists in doc `02`. |

## 2. The rollout record (spec §12)

- **4c:** live on 2026-11-26. The recognizer was built and started, and migration `0006` ran.
- **4d:** live on 2026-11-28, at `0007`. The backup taken before it is
  `D:/spl-backups/spl-0006-before-4d-2026-11-28.dump`.
  - The migration's backfill turned the 6 holds from before 4d into `plate_mismatch`, and the mock's
    `sim/reset` then closed them.
  - In the first 30 minutes: 148 sessions, no backend error, and holds released by the simulator.
- **4e:** no migration. After the merge, and with the user's OK, rebuild and restart the `backend` and
  `frontend`. The mock and Unity changed only in tests. Then check in the live review queue:
  - after clicking a queue item, focus is in the plate field;
  - after a failed release, the notice clears within 20 s.

  Pressing Enter confirms a real session, so press it only on one the user agrees to confirm.

## 3. The user's step

Spec §10.5: confirm at least 30 of your own phone photos on `/admin/recognition`, and read the
Evaluate tab. That is the first measured-confidence figure on photos that are not a public split. It
is marked as phone photos, and it is not FR-3.1's figure, which needs gate images.

## 4. Parked

From the 4d follow-ups §5, by the user's choice of scope:
- the split of `session_engine.py`;
- the appearance lookup's three queries;
- send-to-gate's audit gap after the engine's internal commit;
- the streak dedupe index;
- out-of-order captures across two cars;
- the cost of the recognition-id subqueries;
- the mock's release request stalling its loop for up to 5 s;
- Unity's in-flight release on Play stop;
- the hand-written `ParkingSession` type.

Still open from 4b and 4c:
- the colour threshold grid search, which waits for confirmed uploads;
- the 1-line OCR guard;
- deskew;
- a labelled truck set;
- display names for the quality checks;
- drag and drop, paste and the file picker, never exercised in a browser.

From 4d, never checked in a browser: an upload session's captures in the review queue (send-to-gate
answers 409 while the mock drives the gates, so the mock must be stopped for more than 300 s), and
the send-to-gate panel itself (its API was exercised). From the 4d acceptance: 98 `link_ambiguous`
alerts in 20 minutes from the simulator's slot linking.

From the final review of 4e, deferred:
- **The failed-release notice timer.** It is keyed on the notice text, so two identical failures
  within 20 s leave the second notice up for less than 20 s.
- **`test_doc_crossrefs.py` and ranges.** It checks only the first ID of a range such as
  FR-3.11–3.13.
- **Tie-breaks for held sessions.** Ties break by `created_at` in `/review` but by id in `/held`, and
  `/review` has no unique last sort key.
- **The held-PATCH test** checks the `plate_in_source` audit pair but not `plate_in_readable`.

## 5. Rulings made during execution

Every `Ruling:` line of the run's ledger, in order, each with what it costs if wrong:

1. **Two existing tests followed decisions 3 and 4.** `test_db_patch_cannot_clear_flags_on_held`
   lost its "stored, not manual" assertion, and the old invalid-plate release test became the grammar
   test. Cost: none.
2. **The review queue orders held rows by `case((held, held_at))`.** Closed sessions have exit
   captures too, so ordering by `held_at` alone would sort them by exit time. Cost: none.
3. **The JSON Schema was regenerated with the worktree's `sp_schemas` on `PYTHONPATH`, with LF
   endings.** The venv's editable install points at the main checkout. Cost: none.
4. **The normal-exit test ticks through a 3 s wait before the OPEN.** Without that wait, no
   mutation of the guard could fail it. Cost: none.
5. **The confusable pair is `59F123456` / `59FI23456`.** Cost: none.
6. **The revision rows are dated 2026-11-29**, the day the docs changed. Cost: one date per row.
7. **Doc `03` §9.1 names the shipped models as the manifest records them**, and two unsupported
   reasons were softened. Cost: none.
8. **Doc `06` §4.2 was amended as well**, for the detections columns. Cost: none.
9. **`test_doc_crossrefs.py` does not import `section`.** Cost: none.
10. **The README's "A model never gates the barrier" note gained the exit's two cases.** Cost: none.

**From the final whole-branch review (opus):** "with fixes", with no Critical findings. The fix pass:
- **Code, test first.** In the review queue, Enter on a focused link or other control no longer
  confirms the session on screen (`shortcutApplies`). A slow Confirm no longer pulls focus out of a
  release note the operator has moved to (`mayRefocus`).
- **Docs.** The wording below was corrected:
  - doc `03`'s colour caps: every motorbike, and any close-up over 85 %;
  - doc `06` Phase 8's ticked item, which named an unreadable-exit acceptance run that never ran;
  - the migration that adds the `sent_*` columns;
  - the recognition page's three tabs;
  - who sees the Recognition settings;
  - FR-3.13's pseudo-labels;
  - NFR-9's retention of uploads labelled unusable;
  - "a model failure never strands a driver" in the README and in doc `06` §10.

Rulings from the review:

11. **Two Minors were graded up to fixes:** Enter on a link confirming a session, and focus pulled
    after a slow Confirm. Either can make an operator confirm the wrong session.
12. **The other doc Minors were graded up:** they are wrong facts in docs a report author repeats.
13. **The reviewer's declined-to-judge list stays out of 4e's scope.** It covers:
    - PATCH `plate_in` bounds;
    - PATCH `plate_out` readability;
    - an empty queue plate sending null;
    - the 409 notice clearing with its session;
    - no refetch of the review list after a release from its panel;
    - clock skew between exit nodes;
    - Enter during IME composition;
    - the series grammar;
    - the README's "Six ONNX files";
    - scroll on focus;
    - decision 4 widening spec §6.9, which spec §16 records.
14. **The plan's Task 6 text keeps the colour wording it was executed with.** Only the doc is fixed.
