# Plan 5a: gate anti-spoofing — rules and guard

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The exit holds a vehicle that clearly differs from the one that entered, the entry notices a plate
that is already inside, and every hold ends with the guard's recorded answer.

**Architecture:** The comparison and the exit decision stay pure functions (`recognition_rules.py`,
`session_rules.py`). `session_engine` gathers the facts and acts. Plates that are already inside get their own
table and their own service, `duplicate_plates.py`. The guard answers through the release route and two new
routes. The mock and Unity each gain two scenarios that show all this without a camera.

**Tech Stack:** FastAPI, SQLModel, asyncpg, Alembic; `sp_schemas` (Pydantic); Next.js 15 and TanStack Query;
Unity C#.

**Spec:** `docs/superpowers/specs/2026-12-23-gate-anti-spoofing-5-design.md` §5.3 to §5.7, their part of §5.8,
and §7.5. Its §14 records the clarifications made while planning. Plans 5b (the gate's photo) and 5c
(measuring, docs, rollout) follow, each with its own plan.

## Global Constraints

**Rules that must not break**
- **U3.** Plates match and the appearance is `mismatch`: the barrier stays closed until the guard decides.
  `uncertain` warns and opens. `unknown` opens with nothing new.
- **Colour alone never holds a vehicle.**
- **FR-1.5.** A failed model, comparison or duplicate check never keeps a barrier down.
- **An entry is never blocked** by a duplicate plate.
- **Nothing added here opens a held barrier except the release** (FR-4.13). A force-close, a typed plate, an
  answer of "wrong vehicle" and a settled duplicate case send no gate command. The operator's manual gate
  command (`/gates/{id}/open`) stays as it is.
- **Motorbikes:** a low similarity gives `uncertain` while `motorbike_similarity_hold` is false (the default).
- **Simulators:** `EXIT_PLATE_MISMATCH` 0.005, `SWAPPED_VEHICLE` 0.002, `COPIED_PLATE` 0.0015.
  `ENTRY_READ_FAILURE` stays 0.05 and the guard's 60 to 120 s stays.
- Dashboard text is English and is given exactly in the tasks.

**Machine rules**
- Never run a bare `docker compose`. The projects `smartparkinglot` (live) and `smart-garden` are not touched.
- Docker Desktop is off at planning time, and starting it also starts those two stacks. **Ask the user before
  starting it.** The `db` and `build` gates and Task 12 need it.
- Work in this worktree only. No push and no merge without the user's word.
- Do not touch the branch or worktree `feat/ceiling-box`.

**Commits and gates**
- Every commit ends with `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`.
- `PY` below is `D:/SmartParkingLot/platform/.venv/Scripts/python.exe`. Gates run as
  `PY platform/check.py --only <gates>` from the worktree's root.
- Once: `npm ci --no-audit --no-fund` in `platform/frontend`.
- After every task `PY platform/check.py --fast` passes; after Tasks 2, 4, 5, 6 and 7 `--only db` passes too.
- **`api.d.ts`** is regenerated in the task that changes an API model, or the `contract` gate fails. From
  `platform/backend`:
  ```
  PYTHONPATH=".;../shared/sp_schemas" POSTGRES_PASSWORD=ci MEDIA_DIR="$TEMP/spl-openapi-media" JWT_SECRET=ci-only-secret-value-at-least-32-characters-long D:/SmartParkingLot/platform/.venv/Scripts/python.exe -c "import json, pathlib, sys; from app.main import app; pathlib.Path(sys.argv[1]).write_text(json.dumps(app.openapi(), indent=2, sort_keys=True), encoding='utf-8')" "$TEMP/openapi.json"
  ```
  then from `platform/frontend`: `node node_modules/openapi-typescript/bin/cli.js "$TEMP/openapi.json" -o src/types/api.d.ts`.

## Decisions made while planning (also in the spec's §14)

1. **Migration `0008` holds only 5a's schema.** `recognitions.origin`, `subject_vehicle` and `subject_plate`,
   and the two new `PlateIssue` values, come with 5b in `0009`.
2. **No foreign keys on `duplicate_plate_cases`' session columns.** An insert would lock both session rows,
   and two gates working at once could then block each other. Sessions are only ever deleted by the seed's
   reset, which clears the cases too.
3. **One lock for duplicate work.** Every path that opens, settles or reopens a case first takes the
   transaction advisory lock `DUPLICATE_LOCK`, after its own session row and before any case row, and locks no
   other session row after it. Two simultaneous entries then see each other, and nothing can deadlock.
4. **What blocks a session at the exit:** a case in which this session is not checked, and which is still open
   or was closed as `copied_plate`. So a vehicle marked wrong while it is still parked is held when it leaves.
5. **The outcome is empty when no person decided**, for example when a simulator released both vehicles or the
   mock's restart retired them.
6. **A `misread` case reopens** if staff change the plate back so that the two match again. Other settled
   cases never reopen, except through *undo*.
7. **A force-close settles only cases in which the closed session is unchecked.** Closing a vehicle already
   found right must not free the other one.
8. **The simulated guard may not open a vehicle an operator marked wrong.** `/sim/release` answers 409. The
   simulator's own 180 s limit then clears the lane, as today.
9. **"Wrong vehicle" after somebody else's release is refused** with 409, so nobody believes a barrier is
   closed that has just opened. Answers on departed vehicles are for warned ones only, never held ones.
10. **"Right vehicle" clears `needs_review`** when the vehicle has left or is parked, unless the entry plate is
    unreadable. "Wrong vehicle" leaves the flag up. A release keeps today's flags.
11. **Without photos the entry's detection is compared with the exit's**, not the session's fields, which staff
    may have corrected: two reads by cameras are comparable, a read and a correction are not.
12. **The motorbike rule applies when both vehicles are motorbikes.** A car against a motorbike is a clear
    difference.
13. **`CompareOut` keeps showing the raw agreement.** Weak reads change only the verdict, and a reason says so.

## Review Focus

1. **Two vehicles on one plate tap at the same moment.** One case is opened, not none, and nothing hangs.
   `test_db_two_entries_at_once_open_one_case` (Task 5).
2. **The duplicate check fails at an entry** (lock timeout, database error). The driver still gets in.
   `test_db_a_failing_duplicate_check_does_not_keep_the_entry_closed` (Task 5).
3. **A regular driver whose earlier session was never closed.** Force-closing the stale session lets the
   driver leave normally. `test_db_closing_the_stale_session_frees_the_other` (Task 5).
4. **Two guards answer at the same time**, one opening and one keeping closed. The second is told, not
   ignored. `test_db_wrong_vehicle_after_a_release_is_409` (Task 6).
5. **An admin saves any other threshold** after turning the motorbike hold on. The hold stays on.
   `settingsBody keeps the motorbike switch` (Task 11).

---

### Task 1: The contract

**Files:**
- Create: `platform/shared/sp_schemas/sp_schemas/colours.py`
- Modify: `platform/shared/sp_schemas/sp_schemas/enums.py`, `__init__.py`, `api.py` (`SessionOut`),
  `recognition.py`; `platform/backend/app/services/recognition_rules.py` (import `colours_compatible`);
  `platform/frontend/src/lib/recognition.ts` (`holdReasonLabel`)
- Regenerate: `platform/frontend/src/types/api.d.ts`
- Test: `platform/shared/sp_schemas/tests/test_gate_guard_contract.py`, `platform/frontend/tests/recognition.test.ts`

**Interfaces (produces):**
- Enums: `ExitHoldReason` adds `APPEARANCE_MISMATCH = "appearance_mismatch"`, `DUPLICATE_PLATE = "duplicate_plate"`.
  `AlertKind` adds `DUPLICATE_PLATE = "duplicate_plate"`. New:
  - `ExitVerdict`: `RIGHT_VEHICLE = "right_vehicle"`, `WRONG_VEHICLE = "wrong_vehicle"`
  - `DuplicateOutcome`: `STALE_SESSION`, `MISREAD`, `COPIED_PLATE`, `BOTH_RIGHT` (values in lower case)
  - `GateCheck`: `PLATE_MISMATCH`, `PLATE_UNREADABLE`, `APPEARANCE`, `DUPLICATE_PLATE` (values in lower case)
- `colours.colours_compatible(a: ColorName, b: ColorName) -> bool` and `COMPATIBLE_COLOURS`, moved unchanged from
  `recognition_rules`, which keeps re-exporting the function.
- `api.DuplicateOut`: `case_id: int`, `session_id: int` (the other one), `plate: str | None`,
  `status: SessionStatus`, `entry_gate: str | None`, `entry_ts: datetime | None`, `vehicle_type`, `color_name`,
  `recognition_in_id: int | None`, `image_in_ref: str | None`, `this_checked: bool`, `other_checked: bool`,
  `opened_at: datetime`, `closed_at: datetime | None`, `outcome: DuplicateOutcome | None`, `blocks: bool`.
- `SessionOut` adds, all defaulted: `appearance_reasons: list[str] = []`, `exit_verdict: ExitVerdict | None`,
  `exit_verdict_by: str | None` (a username), `exit_verdict_at: datetime | None`,
  `vehicle_type_out: VehicleType | None`, `color_name_out: ColorName | None`, `duplicates: list[DuplicateOut] = []`.
  A `None` for either list becomes `[]`, as `plate_in_issues` does.
- `recognition.py`: `RecognitionSettings.motorbike_similarity_hold: bool = False`;
  `ExitVerdictIn(verdict: ExitVerdict | None, note: str | None = None)` with `verdict` required (null undoes);
  `DuplicateCheckedIn(note: str | None = None)`; notes at most 256 characters;
  `GateCheckRow(check: GateCheck, vehicle_class: VehicleClass | None, held: int, warned: int, right: int,
  wrong: int, unanswered: int, false_share: float | None, ci_low: float | None, ci_high: float | None,
  median_hold_s: float | None, outcomes: dict[DuplicateOutcome, int] = {})`;
  `GateCheckGroup(origin: DetectionOrigin, rows: list[GateCheckRow])`; `GateCheckStats(groups: list[GateCheckGroup])`.

- [ ] **Step 1: Write the failing tests**
  ```python
  def test_new_values_fit_the_column():
      for enum in (ExitHoldReason, AlertKind, ExitVerdict, DuplicateOutcome):
          assert all(len(member.value) <= 32 for member in enum)

  def test_session_out_fills_the_new_lists():
      out = SessionOut.model_validate({**OLD_FIELDS, "appearance_reasons": None, "duplicates": None})
      assert (out.appearance_reasons, out.duplicates, out.exit_verdict) == ([], [], None)

  def test_the_motorbike_hold_is_off_by_default_and_for_a_stored_row_without_it():
      stored = RecognitionSettings().model_dump()
      del stored["motorbike_similarity_hold"]
      assert RecognitionSettings.model_validate(stored).motorbike_similarity_hold is False

  def test_a_verdict_must_be_stated_even_when_it_is_null():
      assert ExitVerdictIn.model_validate({"verdict": None}).verdict is None
      with pytest.raises(ValidationError):
          ExitVerdictIn.model_validate({"note": "x"})

  @pytest.mark.parametrize("a,b,ok", [("white", "silver", True), ("grey", "silver", True), ("black", "grey", True),
                                      ("white", "grey", False), ("red", "red", True), ("red", "blue", False)])
  def test_colours_compatible(a, b, ok):
      assert colours_compatible(ColorName(a), ColorName(b)) is ok
  ```
  `OLD_FIELDS` is `SessionOut`'s required fields, as in `test_gate_integration_contract.py`. In
  `recognition.test.ts`: `holdReasonLabel("appearance_mismatch") === "Vehicle looks different"` and
  `holdReasonLabel("duplicate_plate") === "Plate already inside"`.
- [ ] **Step 2: Run** `--only schemas-tests,frontend`. Expected: FAIL (names missing).
- [ ] **Step 3: Implement**, then regenerate `api.d.ts`.
- [ ] **Step 4: Run** `--fast`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: the contract for vehicle holds, duplicate plates and the guard's answer`.

### Task 2: Migration 0008

**Files:**
- Create: `platform/backend/alembic/versions/0008_gate_guard.py`, `platform/backend/app/models/duplicates.py`
- Modify: `platform/backend/app/models/core.py` (`ParkingSession`), `app/models/__init__.py`,
  `scripts/seed.py` (the reset at line 177), `tests/test_migration_matches_models.py` (both `LATER_*` lists)
- Test: `platform/backend/tests/test_db_gate_guard_migration.py`

**Interfaces (produces):**
- `sessions`: `appearance_reasons` JSONB null, `exit_verdict` enum(ExitVerdict) null, `exit_verdict_by` Integer FK
  `users.id` `ON DELETE SET NULL`, `exit_verdict_at` timestamptz null.
- `DuplicatePlateCase`, table `duplicate_plate_cases`: `id` PK; `earlier_session_id`, `later_session_id` Integer not
  null, each indexed, unique together (`uq_duplicate_plate_cases_pair`), **no foreign key** (decision 2, said in the
  model's docstring); `plate` String(16) not null; `earlier_checked`, `later_checked` Boolean not null default false;
  `opened_at` timestamptz not null; `outcome` enum(DuplicateOutcome) null; `closed_by` FK `users.id`
  `ON DELETE SET NULL`; `closed_at` timestamptz null.
- Enums are non-native with length 32, as in `0007`.

- [ ] **Step 1: Write the failing tests** (`db`, in the style of `test_db_gate_integration_migration.py`; head is
  restored in a `finally`):
  - `test_migration_0008_round_trip`: the exact columns and the table go on a downgrade to `0007` and return on the
    upgrade.
  - `test_downgrade_refuses_while_a_vehicle_is_held_for_a_new_reason`: an OPEN session held with `duplicate_plate`,
    then one with `appearance_mismatch`; the error says `Release the held sessions first`. One held with
    `plate_mismatch` does not stop the downgrade.
  - `test_downgrade_leaves_nothing_the_old_code_cannot_read`: a CLOSED session with
    `exit_hold_reason = 'appearance_mismatch'` ends up with NULL there, and an alert of kind `duplicate_plate` is gone.
    The old code fails on an enum value it does not know, and its alerts page would answer 500.
- [ ] **Step 2: Run** `--only db`. Expected: FAIL.
- [ ] **Step 3: Implement.** The downgrade checks first, then cleans, then drops.
- [ ] **Step 4: Run** `--fast` and `--only db`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: migration 0008, the guard's answer and duplicate plate cases`.

### Task 3: Comparing two vehicles

**Files:**
- Modify: `platform/backend/app/services/recognition_rules.py` (the Comparison section)
- Test: `platform/backend/tests/test_vehicle_comparison.py`; `tests/test_db_recognition_stats.py:178` gains the
  "No vehicle" reason; the other pinned reason lists stay as they are

**Interfaces (produces):**
- `@dataclass(frozen=True) VehicleComparison(verdict: AppearanceVerdict, similarity: float | None = None,
  class_agree: bool | None = None, type_agree: bool | None = None, color_compatible: bool | None = None,
  view_a: VehicleView | None = None, view_b: VehicleView | None = None, reasons: tuple[str, ...] = ())`
- `compare_vehicles(a: VehicleAnalysis | None, embedding_a, b: VehicleAnalysis | None, embedding_b, s) -> VehicleComparison`
- `compare_attributes(type_a: VehicleType | None, color_a: ColorName | None, type_b, color_b) -> VehicleComparison`
- `appearance_verdict(..., s, *, motorbikes: bool = False)`; `compare_results` calls `compare_vehicles` and keeps its
  plate reasons first, so its output is unchanged except where a row below says so.

**Reasons, exact:**
- `Colours are compatible (white, white).` / `Colours differ (red, black).` (today's)
- `Colours differ (red, black), but a read was weak; not counted.` (either `color_conf < s.color_read`)
- `Body types agree (sedan).` / `Body types differ (sedan, suv_crossover).` (today's)
- `Body types differ (sedan, other), but a read was weak; not counted.` (either `type_conf` missing or
  `< s.type_read`, or either type is `other`)
- `Similarity 0.58 (below 0.70).` when under `appearance_low`, else today's `Similarity 0.91.`
- `Motorbikes only warn on similarity.` added when decision 12's rule changed the verdict
- `No vehicle was found in one of the photos.` when `a` or `b` is None (verdict `unknown`)
- `Colour or body type is missing; the vehicles were not compared.` from `compare_attributes`

- [ ] **Step 1: Write the failing tests.** `V` is `vehicle_analysis` from `recognition_fixtures` (a white sedan,
  type 0.97, colour 0.8, front); `sim(x)` gives two vectors with that cosine.

  `test_compare_vehicles_rows`:

  | id | a | b | similarity | verdict |
  |---|---|---|---|---|
  | same | `V()` | `V()` | 0.95 | match |
  | low-similarity | `V()` | `V()` | 0.69 | mismatch |
  | above-the-low-line | `V()` | `V()` | 0.71 | uncertain |
  | above-the-high-line | `V()` | `V()` | 0.91 | match |
  | colour-only-differs | `V()` | `V(color=RED)` | 0.95 | uncertain |
  | colour-and-type-differ | `V()` | `V(color=RED, vehicle_type=PICKUP)` | 0.95 | mismatch |
  | weak-colour-is-no-evidence | `V()` | `V(color=RED, color_conf=0.34, vehicle_type=PICKUP)` | 0.95 | match |
  | weak-type-is-no-evidence | `V()` | `V(color=RED, vehicle_type=PICKUP, type_conf=0.84)` | 0.95 | uncertain |
  | other-is-no-evidence | `V()` | `V(color=RED, vehicle_type=OTHER)` | 0.95 | uncertain |
  | views-differ-ignores-similarity | `V()` | `V(view=REAR)` | 0.10 | match |
  | car-and-motorbike | `V()` | `M()` | 0.50 | mismatch |
  | motorbikes-low-similarity | `M()` | `M()` | 0.50 | uncertain |
  | motorbikes-with-the-hold-on | `M()` | `M()` | 0.50, `motorbike_similarity_hold=True` | mismatch |
  | no-vehicle | `None` | `V()` | — | unknown |

  `M()` is `V(vehicle_class=MOTORBIKE, vehicle_type=None, type_conf=None)`.

  `test_compare_attributes_rows`, spec §5.3's table: (sedan, white)/(sedan, silver) → match;
  (sedan, white)/(pickup, red) → mismatch; (sedan, white)/(sedan, red) → uncertain; (sedan, white)/(pickup, white)
  → uncertain; any one of the four None → unknown; type `other` on either side → unknown;
  (scooter, red)/(underbone, blue) → mismatch.

  `test_reasons_say_what_was_not_counted`: `compare_vehicles` on `weak-colour-is-no-evidence` has
  `color_compatible is False` and the exact weak-colour reason; `motorbikes-low-similarity` has both
  `Similarity 0.50 (below 0.70).` and `Motorbikes only warn on similarity.`
- [ ] **Step 2: Run** `--only backend-tests`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `--fast`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: vehicles are compared on evidence only, with or without photos`.

### Task 4: The exit holds a clearly different vehicle

**Files:**
- Modify: `platform/backend/app/services/session_rules.py` (`exit_decision`, `outcome_sentence`),
  `session_engine.py` (`_close_exit`, `_appearance`, `_hold`), `tests/db_helpers.py`
  (`capture(..., vehicle_type=None, color=None)`)
- Test: `tests/test_exit_decision.py`, `tests/test_db_exit_decision.py`

**Interfaces:**
- Consumes: `compare_vehicles`, `compare_attributes`, `VehicleComparison` (Task 3).
- `exit_decision`: `MISMATCH` with matching readable plates →
  `ExitDecision(False, APPEARANCE_MISMATCH, False, False, expected, (APPEARANCE_MISMATCH, CRITICAL))`.
  `UNCERTAIN` is unchanged.
- `outcome_sentence`: the hold is `Barrier would hold: the vehicles look different.`; the warning becomes
  `Barrier would open; flagged for review: the vehicles may be different.`
- `_appearance(session, ps, detection, s) -> VehicleComparison`:
  - no detection, or one with `inference_failed` → `unknown`, no reasons;
  - both captures have a recognition → `compare_vehicles` on each side's `main_subjects` vehicle and vector 0;
  - neither has one → `compare_attributes` on the entry detection's and the exit detection's type and colour;
  - only one has → `unknown`, `Only one side has a photo; the vehicles were not compared.`;
  - a missing row or a stored analysis that no longer validates → `unknown`, `A stored photo could not be compared.`,
    logged as today. It never raises (FR-1.5).
- The verdict, the score and `ps.appearance_reasons` are stored on every exit, whichever row decides.
- `send_to_gate._reason_text(APPEARANCE_MISMATCH)` is `the vehicles look different`.
- Alert messages: hold `Exit held on session {id} at {gate}: the vehicles look different. {reasons joined by a space}`;
  warning `Exit opened on session {id} at {gate}: the vehicles may be different. {reasons joined by a space}`.

- [ ] **Step 1: Write the failing tests.**
  - In `test_exit_decision.py`, with `HOLD_LOOKS = (False, H.APPEARANCE_MISMATCH, False, False, PLATE, (K.APPEARANCE_MISMATCH, SEV.CRITICAL))`:
    the rows `appearance-mismatch`, `tag-unreadable-entry-matching-exit` and `typed-entry-appearance-mismatch` now give
    `HOLD_LOOKS`; `appearance-uncertain` keeps `OPEN_LOOKS`. `test_outcome_sentences` checks both sentences above, and
    `test_compare_outcome_vehicles_look_different` (`test_recognition_stats.py:272`) expects the hold's.
  - In `test_db_exit_decision.py`:
    - `test_db_appearance_mismatch_opens_and_flags` becomes `test_db_a_clearly_different_vehicle_is_held`: status OPEN,
      `exit_hold_reason is APPEARANCE_MISMATCH`, no command at the exit, one CRITICAL alert, one `session_held` event
      with `reason == "appearance_mismatch"`, `mismatch_flag is False`, and `appearance_reasons` containing
      `Colours differ (white, black).`
    - The tag-holder test at line 401 becomes a hold in the same way.
    - `test_db_without_photos_type_and_colour_decide`, parametrized: same → closed, `match`; both differ → held; one
      differs → closed, `uncertain`, flagged; exit type missing → closed, `unknown`, not flagged.
    - `test_db_one_photo_is_not_compared`: the entry with a recognition, the exit without → closed, `unknown`.
    - `test_db_a_motorbike_is_only_warned_about_until_the_setting_is_on`: low similarity gives closed and flagged; after
      `recognition_settings.save(... motorbike_similarity_hold=True ...)` the same trip is held.
    - `test_db_the_comparison_is_stored_when_another_row_decides`: plates differ and vehicles differ →
      `plate_mismatch`, with `appearance_verdict is MISMATCH` and reasons.
- [ ] **Step 2: Run** `--only backend-tests,db`. Expected: FAIL.
- [ ] **Step 3: Implement.** Update the comments that quote ruling P4 of spec 4.
- [ ] **Step 4: Run** `--fast` and `--only db`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: a clearly different vehicle is held at the exit`.

### Task 5: A plate that is already inside

**Files:**
- Create: `platform/backend/app/services/duplicate_plates.py`
- Modify: `session_rules.py` (`case_blocks`, `exit_decision`, `outcome_sentence`), `session_engine.py` (`_bind_entry`,
  `_close_exit`, `_hold`, `_outage`, `_close_sim_sessions`), `api/v1/sessions.py` (`patch_session`)
- Test: `tests/test_exit_decision.py`, `tests/test_db_duplicate_plates.py`

**Interfaces (produces):**
- `session_rules.case_blocks(checked: bool, closed: bool, outcome: DuplicateOutcome | None) -> bool` (decision 4).
- `exit_decision(entry, exit, appearance, duplicate: bool = False)`. The new row sits after "plates differ" and before
  "no capture": `(False, DUPLICATE_PLATE, False, not exit.captured, expected, (DUPLICATE_PLATE, CRITICAL))`.
  `outcome_sentence` for it: `Barrier would hold: another vehicle is inside on this plate.`
- `duplicate_plates`, every function using the caller's transaction and row lock:
  - `check(session, ps, s, user_id: int | None = None) -> list[int]`: takes `DUPLICATE_LOCK`; closes this session's
    open cases as `misread` when both expected plates are known and no longer match; reopens `misread` ones that match
    again; opens a case with every other OPEN session of the same `sim` value whose expected plate `plates_match`es.
    Returns the other sessions of the cases it opened or reopened, and for those raises one alert and sets
    `ps.needs_review`. Earlier means the smaller `(entry_ts, id)`.
  - `blocking(session, session_id: int) -> list[int]`: the other sessions of the cases that block this one.
  - `mark_right(session, session_id, *, user_id: int | None)`: checks this session in all its open cases, and closes a
    case whose two sides are now checked: `both_right`, or no outcome when `user_id` is None.
  - `mark_wrong(session, session_id, *, user_id)`: in every open case this side is unchecked, the other checked, and the
    case closes as `copied_plate`.
  - `undo_wrong(session, session_id)`: its `copied_plate` cases in which it is unchecked reopen. The other side becomes
    unchecked again only if that session is still OPEN.
  - `on_force_closed(session, session_id, *, user_id: int | None)`: decision 7; outcome `stale_session`, or none when
    `user_id` is None.
- The expected plate is `expected_exit_plate(entry_facts(ps, s))`. `_entry_facts` moves out of the engine into
  `recognition_rules` as `entry_facts`, next to `event_readable`, so that both services can import it.
- `_bind_entry` runs `check` inside `session.begin_nested()` just before its commit. Any exception is logged
  (`could not check for a duplicate plate`) and the entry opens. A rolled-back savepoint expires the objects it
  touched, so `ps` and `card` are refreshed before they are read again. Raising the alert is the last thing `check`
  does, because `raise_alert` publishes at once. After the commit the entry publishes
  `{"type": "duplicate_plate", "data": {session_id, other_session_ids, plate, gate_id, ts}}`.
- `patch_session` runs `check` whenever the body carries `plate_in` and the session is OPEN, also when the text is
  unchanged: confirming a plate the model could not read makes it known. It calls `on_force_closed` before `finalise`.
  `_close_sim_sessions` calls `on_force_closed(user_id=None)`.
- `_close_exit` passes `duplicate=bool(await blocking(...))`. A held exit with no capture also raises the gate's
  `EXIT_CAMERA_OUTAGE` alert (CRITICAL, once per gate, as today), whose message for a held session is
  `Exit camera outage at {gate}: session {id} had no capture to check`.
- Alert at the entry (WARNING, entity `session`, the newest session):
  `Plate {display} is already inside: session {id} entered at {gate}, {HH:MM}; session …`, one part per session, in
  entry order, times in `LOT_TZ` (`app/models/base.py`).
- Alert at the hold: `Exit held on session {id} at {gate}: plate {display} is also on session {other ids}`.
  `send_to_gate._reason_text(DUPLICATE_PLATE)` is `another vehicle is inside on this plate`.

- [ ] **Step 1: Write the failing tests.**
  - `test_case_blocks`: `(False, False, None)` → True; `(True, False, None)` → False; `(False, True, COPIED_PLATE)` →
    True; `(False, True, STALE_SESSION)`, `MISREAD`, `BOTH_RIGHT` and `None` → False; `(True, True, COPIED_PLATE)` → False.
  - `test_exit_decision_rows` gains: duplicate with match → hold; duplicate with no capture → hold with
    `capture_missing True`; duplicate with plates differing → `plate_mismatch`; duplicate with an unreadable exit →
    `duplicate_plate`.
  - `test_db_duplicate_plates.py`:
    - `test_db_a_second_vehicle_on_a_plate_enters_and_both_are_held`: two guests, one plate. The second entry's barrier
      opens; one WARNING alert names both sessions; both exits hold with `duplicate_plate`.
    - `test_db_a_near_match_counts`: `51K12345` and `51KI2345` make a case; `51K12346` does not.
    - `test_db_an_unread_plate_is_not_compared`, and `test_db_a_tag_supplies_the_plate` (unreadable entry on a
      registered tag against a guest on the tag's plate: a case).
    - `test_db_real_and_simulated_sessions_are_not_compared`.
    - `test_db_three_vehicles_make_three_cases`.
    - `test_db_correcting_the_misread_plate_frees_both`, then changing it back reopens the case (decision 6), and
      confirming a settled plate opens nothing new.
    - `test_db_confirming_an_unread_plate_checks_it`: entry read weakly as a plate already inside, no case; the operator
      confirms the same text, and the case opens.
    - `test_db_closing_the_stale_session_frees_the_other`: outcome `stale_session`; the other exits normally.
    - `test_db_force_closing_a_checked_session_keeps_the_other_held` (decision 7).
    - `test_db_the_mocks_reset_closes_cases_without_an_outcome`.
    - `test_db_a_duplicate_without_a_capture_is_held_and_reports_the_outage`.
    - `test_db_two_entries_at_once_open_one_case`: two sessions, two connections, `asyncio.gather` on two taps, repeated
      10 times with fresh plates: always one case, each round under 5 s.
    - `test_db_a_failing_duplicate_check_does_not_keep_the_entry_closed`: `check` monkeypatched to raise; the session is
      OPEN and the open command was sent. The same with the advisory lock held by another connection, the tap
      running on an engine with a 500 ms `lock_timeout` as `test_db_races.py` builds one.
- [ ] **Step 2: Run** `--only backend-tests,db`. Expected: FAIL. An older test that opens two sessions on one plate and
  now holds gets a second plate; its assertions do not change.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `--fast` and `--only db`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: a plate that is already inside raises an alert and holds both exits`.

### Task 6: The guard's answer

**Files:**
- Modify: `platform/backend/app/api/v1/sessions.py`, `app/api/v1/vehicles.py` (its session list), `app/api/internal.py`,
  `app/services/session_engine.py` (`release`),
  `duplicate_plates.py` (`attach`, `blocked_clause`), `platform/frontend/src/types/api.d.ts` (regenerated)
- Test: `tests/test_db_exit_answer.py`

**Interfaces:**
- `POST /api/v1/sessions/{id}/exit-verdict` with `ExitVerdictIn`, operators, returns `SessionOut`. The session row is
  locked `FOR UPDATE` first.

  | Session | `right_vehicle` | `wrong_vehicle` | `null` (undo) |
  |---|---|---|---|
  | held | 409 `Release the vehicle instead` | recorded; `mark_wrong`; stays held | cleared; `undo_wrong` |
  | OPEN, not held, in an open or blocking case | 409 `Mark the vehicle as checked instead` | recorded; `mark_wrong` | cleared; `undo_wrong` |
  | CLOSED, never held, verdict `uncertain` or `mismatch` | recorded; decision 10 | recorded | cleared; `needs_review` set |
  | was held and is no longer OPEN | 409 `The vehicle was already released` | same | same |
  | any other | 409 `There is nothing to answer for this session` | same | same |

  Audited as `session.exit_verdict` with `{"verdict", "before", "note"}`.
- `POST /api/v1/sessions/{id}/duplicate-checked` with `DuplicateCheckedIn`, operators, returns `SessionOut`: an OPEN
  session, not held, with an open case in which it is unchecked → `mark_right` and decision 10. Held → 409
  `Release the vehicle instead`. Otherwise 409 `This session has no plate to check`. Audited as
  `session.duplicate_checked`.
- `release` in the engine: an operator's release with no earlier answer records `right_vehicle` with the user and time
  and calls `mark_right`. After `wrong_vehicle` it leaves the answer and the cases alone, and the route first answers 422
  `A note is required to open for a vehicle marked wrong` when the note is blank. A simulator's release records no
  answer and calls `mark_right(user_id=None)`.
- `/api/internal/sim/release`: 409 `An operator marked this as the wrong vehicle` when `exit_verdict` is
  `wrong_vehicle` (decision 8).
- After each commit both new routes publish `{"type": "session_answered", "data": {session_id, verdict}}`.
- `duplicate_plates.attach(session, outs: list[SessionOut]) -> None` fills `duplicates` for a whole page with one query;
  every route that returns a `SessionOut` calls it. `blocked_clause()` is the SQL form of `case_blocks` for an OPEN
  `ParkingSession`; the review queue's condition gains it, so an unsettled case stays listed after a Confirm.
- `session_rows` also selects the exit detection's type and colour (`vehicle_type_out`, `color_name_out`) and the
  answering user's name.

- [ ] **Step 1: Write the failing tests** in `test_db_exit_answer.py`:
  - `test_db_release_records_right_vehicle`; `test_db_a_simulators_release_records_no_answer`.
  - `test_db_wrong_vehicle_keeps_the_barrier_closed`: no command, still held, `exit_verdict_by` is the username.
  - `test_db_opening_after_wrong_vehicle_needs_a_note_and_keeps_the_answer`: blank and spaces → 422; with a note → 200,
    closed, `exit_verdict == "wrong_vehicle"`.
  - `test_db_undo`: the verdict is cleared, the copied-plate case reopens, and the other session is blocked again.
  - `test_db_undo_after_the_other_vehicle_left_does_not_block_a_closed_session`.
  - `test_db_wrong_vehicle_while_parked_is_held_at_the_exit`, and the other vehicle leaves freely.
  - `test_db_checked_while_parked_leaves_without_a_hold`, and the other is still held.
  - `test_db_wrong_vehicle_after_a_release_is_409`.
  - `test_db_answering_a_warned_vehicle_that_left`: right clears `needs_review`, wrong keeps it, null sets it again.
  - `test_db_the_simulated_guard_cannot_open_a_vehicle_marked_wrong`.
  - `test_db_a_confirm_does_not_hide_an_unsettled_plate`: PATCH `needs_review: false`, still in `/review`.
  - `test_db_duplicates_are_shown_on_both_sessions`: the exact `DuplicateOut` of each side.
  - `test_db_viewers_cannot_answer`: 403 on both routes. `test_db_answers_are_audited`.
- [ ] **Step 2: Run** `--only db`. Expected: FAIL.
- [ ] **Step 3: Implement**, then regenerate `api.d.ts`.
- [ ] **Step 4: Run** `--fast` and `--only db`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: the guard answers right or wrong vehicle, and the answer is kept`.

### Task 7: Counting false alarms

**Files:**
- Create: `platform/backend/app/services/gate_check_stats.py`
- Modify: `platform/backend/app/api/v1/recognitions.py` (declare the route above `/recognitions/{id}`), `api.d.ts`
- Test: `tests/test_gate_check_stats.py`, `tests/test_db_gate_check_stats.py`

**Interfaces:**
- `HeldRow(origin, vehicle_class, hold_reason: ExitHoldReason | None, verdict: ExitVerdict | None, held_s: float | None)`
  and `CaseRow(origin, vehicle_class, outcome: DuplicateOutcome | None)`, frozen dataclasses. A `HeldRow` with no
  `hold_reason` is a vehicle that was only warned about.
- `summarise(rows: list[HeldRow], cases: list[CaseRow]) -> GateCheckStats`, pure. Two groups, `camera` then `upload`,
  each with one row per check and class that has data, in enum order:
  - A held session counts under its hold reason. A CLOSED session never held, with verdict `uncertain` or `mismatch`,
    counts as `warned` under `appearance`. `false_share` is right / (right + wrong) with `wilson`; None with no answers.
  - `duplicate_plate`: `held` counts held sessions, `warned` counts cases, `right` is `stale_session` + `misread` +
    `both_right`, `wrong` is `copied_plate`, `outcomes` has each count. The class is the later session's.
  - `median_hold_s` is release time minus the exit capture's time, over released sessions.
- `load(session, date_from, date_to) -> GateCheckStats`, on `sessions.created_at`. A session's origin is `upload` when
  its entry detection's is; otherwise `camera` when `sim` is false; otherwise it is left out (the simulators).
- `GET /api/v1/recognitions/gate-checks?date_from&date_to`, any signed-in user.

- [ ] **Step 1: Write the failing tests.** `test_summarise_counts_and_intervals`: 3 cars held for `appearance_mismatch`
  answered right, right, wrong and held 60, 90 and 300 s, plus one warned and unanswered → `held 3, warned 1, right 2,
  wrong 1, unanswered 1, median_hold_s 90`, `false_share` 2/3 with `wilson(2, 3)`.
  `test_summarise_duplicate_outcomes`: one of each outcome and one open → `right 3, wrong 1, unanswered 1`.
  `test_summarise_empty_has_both_groups`. `test_db_simulated_sessions_are_left_out_and_uploads_are_their_own_group`:
  one held session of each kind.
- [ ] **Step 2: Run** `--only backend-tests,db`. Expected: FAIL.
- [ ] **Step 3: Implement**, then regenerate `api.d.ts`.
- [ ] **Step 4: Run** `--fast` and `--only db`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: false alarms at the gates are counted from the guards' answers`.

### Task 8: The mock's two scenarios

**Files:**
- Modify: `platform/sim/journeys.py`; `exitPlateMismatch: 0.005` in
  `sim/unity/Assets/SmartParkingSim/Scenes/Lot.unity`
- Regenerate: `LotData.generated.cs` (`PY sim/unity/tools/generate_lot_data.py`), because the `contract` gate ties
  Unity's mix to the mock's
- Test: `platform/backend/tests/test_mock_journeys.py`

**Interfaces:**
- Constants: `EXIT_PLATE_MISMATCH = 0.005`, `SWAPPED_VEHICLE = 0.002`, `COPIED_PLATE = 0.0015`.
- `Journey` gains `exit_type: VehicleType` and `exit_color: ColorName`, which the exit capture reports.
- `other_look(vehicle_class, vehicle_type, color_name, rng) -> tuple[VehicleType, ColorName]`: another type of the class,
  never `other`, and a colour that is not `colours_compatible`, never `other`. A vehicle of type `other` is not swapped.
- A copied plate is drawn first in `arrive`, before the fleet. It takes the plate of a PARKED journey of the class whose
  `entry_plate` was read and whose dwell lasts at least 60 s more. The vehicle is a guest with its own look, and its
  plate is read at both gates. With no such journey or no free card, the arrival is an ordinary one.
- `Traffic._chance(p) -> bool` draws nothing when `p` is 0, so seeded tests keep their sequences.

- [ ] **Step 1: Write the failing tests** (`plain_mix` also sets the two new shares to 0):
  - `test_a_swapped_vehicle_keeps_its_plate_and_changes_type_and_colour`: with `SWAPPED_VEHICLE` 1.0 the exit capture has
    the entry's plate, another motorbike type and an incompatible colour; the entry capture is unchanged.
  - `test_other_look_always_differs_on_both`: 500 draws over every type and colour.
  - `test_a_copied_plate_comes_from_a_parked_vehicle_of_the_class`, and
    `test_with_nothing_to_copy_the_vehicle_is_ordinary` (nothing parked; only cars parked; the parked one unread; the
    parked one leaving within 60 s).
  - `test_the_mix_holds_no_more_vehicles_than_before`:
    `assert EXIT_PLATE_MISMATCH + SWAPPED_VEHICLE + 2 * COPIED_PLATE <= 0.010 + 1e-9` on the shipped constants.
- [ ] **Step 2: Run** `--only backend-tests`. Expected: FAIL.
- [ ] **Step 3: Implement**, and correct the comment above the shares (holds "every 15-20 minutes").
- [ ] **Step 4: Run** `--fast`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: the mock swaps vehicles and copies plates`.

### Task 9: Unity's two scenarios

**Files:**
- Modify: `sim/unity/tools/generate_lot_data.py` (`Mix`, `SCENE_MIX`, the colour pairs),
  `Runtime/Core/SimConfig.cs`, `Runtime/Core/LotTypes.cs`, `Runtime/Core/Draws.cs`, `Runtime/Vehicles/Journeys.cs`,
  `Runtime/Vehicles/Traffic.cs`, `Scenes/Lot.unity` (two new lines) under `sim/unity/Assets/SmartParkingSim`
- Regenerate: `Runtime/Generated/LotData.generated.cs` (`PY sim/unity/tools/generate_lot_data.py`)
- Test: `Tests/EditMode/TrafficTests.cs`, `Tests/EditMode/CoreTests.cs`

**Interfaces:**
- `LotData.Mix.SwappedVehicle`, `LotData.Mix.CopiedPlate`; `LotData.CompatibleColours`, an array of
  `ColourPair(string A, string B)` from `sp_schemas.colours.COMPATIBLE_COLOURS`, sorted.
- `SimConfig.swappedVehicle`, `SimConfig.copiedPlate`, defaulting to the mix. The scene serialises
  `swappedVehicle: 0.002` and `copiedPlate: 0.0015`. The `Acceptance()` profile keeps its own numbers.
- `Draws.OtherLook(string vehicleClass, string type, string colour, SimRandom rng) -> (string type, string colour)`.
- `Journey.ExitType`, `Journey.ExitColour`; `Arrive` and `Capture` follow Task 8's rules exactly.

- [ ] **Step 1: Write the failing tests**, the twins of Task 8's: `A_swapped_vehicle_keeps_its_plate_and_changes_its_look`,
  `Other_look_always_differs_on_both`, `A_copied_plate_comes_from_a_parked_vehicle_of_the_class`,
  `With_nothing_to_copy_the_vehicle_is_ordinary`. `Plain()` and the two literal configs set both new shares to 0. In
  `CoreTests`, the two defaults equal the mix.
- [ ] **Step 2: Implement** and regenerate.
- [ ] **Step 3: Run** `--only contract` (generated files and scene match), then `--only unity`. Expected: PASS. If the
  Unity licence is not signed in, record that in the follow-ups and do not claim the tests ran.
- [ ] **Step 4:** `git checkout` any `ProjectAuditorSettings.asset` the batch run rewrote.
- [ ] **Step 5: Commit** `feat: Unity swaps vehicles and copies plates, as the mock does`.

### Task 10: The held panel asks one question

**Files:**
- Create: `platform/frontend/src/lib/exit-answer.ts`, `src/components/exit-answer.tsx`,
  `src/components/duplicate-plates.tsx`
- Modify: `src/components/held-vehicles.tsx` (its `ReleaseForm` moves into `exit-answer.tsx`),
  `src/lib/recognition-types.ts`, `src/lib/types.ts` (`ParkingSession` gains Task 1's fields, optional)
- Test: `platform/frontend/tests/exit-answer.test.ts`

**Interfaces (produces):**
- `answerMode(s) -> "held" | "held_wrong" | "parked" | "parked_wrong" | "left" | "none"`: held, by `exit_verdict`;
  `open` with a duplicate that blocks or has no `closed_at`, by `exit_verdict`; `closed`, no `exit_hold_reason`, verdict
  `uncertain` or `mismatch`; else none.
- `look(type, color) -> string`: `Sedan · black`, one side alone when the other is missing, `""` with neither.
- `outcomeLabel(outcome: DuplicateOutcome | null) -> string`: `The other session was closed as left behind`,
  `One plate was misread`, `The other vehicle had a copied plate`, `Both vehicles were right`, and `Settled` for null.
- `<ExitAnswer session onDone={(failure: string | null) => void} />`; it renders nothing for viewers or mode `none`.

| Mode | Shown |
|---|---|
| `held` | note, typed exit plate; **Right vehicle: open** (primary), **Wrong vehicle: keep closed**; `Your answer is recorded under your name.` |
| `held_wrong` | red badge `Wrong vehicle`; `Marked by {user}. The barrier stays closed.`; note; **Open with a note**, disabled while the note is blank; **Undo** |
| `parked` | note; **Checked: right vehicle**, **Wrong vehicle** |
| `parked_wrong` | red badge `Wrong vehicle`; `Marked by {user}. It will be held at the exit.`; **Undo** |
| `left` | note; **Right vehicle**, **Wrong vehicle**; `The vehicle has left. This only records your answer.` |

- `<DuplicatePlates session />`: for each duplicate, the other session's entry photo, plate, gate, entry time, look and a
  link to its session sheet, and `outcomeLabel` once settled. While one blocks:
  `Another vehicle is inside on this plate. Compare with this card's entry photo and check the registration papers.`
- The held card also shows `Why:` with `appearance_reasons` joined by ` · `, and each side's `look` when it has no photo.
- `isHeldEvent` also accepts `session_answered` and `duplicate_plate`.

- [ ] **Step 1: Write the failing tests** for `answerMode` (one per mode, plus: a settled case that does not block →
  `none`; a held session in a case → `held`; a released session → `none`), `look` and `outcomeLabel`.
- [ ] **Step 2: Run** `--only frontend`. Expected: FAIL.
- [ ] **Step 3: Implement.** Buttons are disabled while a request runs, and a 409 or 422 shows its text in the panel's
  existing notice.
- [ ] **Step 4: Run** `--fast`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: the held panel shows why and asks right or wrong vehicle`.

### Task 11: Review queue, session sheet, settings, counts

**Files:**
- Create: `platform/frontend/src/lib/recognition-settings.ts`, `src/components/recognition/gate-checks.tsx`
- Modify: `src/app/admin/review/page.tsx`, `src/lib/review-badges.ts`, `src/components/session-sheet.tsx`,
  `src/app/admin/page.tsx` (`describe`, the red event types), `src/components/recognition-settings.tsx`,
  `src/components/recognition/evaluate-view.tsx`
- Test: `platform/frontend/tests/review-badges.test.ts`, `tests/recognition-settings.test.ts`

**Interfaces:**
- `reviewBadges` adds `plateAlreadyInside: boolean` (a duplicate blocks), shown as a red badge `Plate already inside`.
- The review page shows `<DuplicatePlates>`, `Why:` and `<ExitAnswer>` for modes `parked`, `parked_wrong` and `left`,
  under the badges. Held sessions keep pointing to the panel above. After an answer the queue refetches. `duplicate_plate`
  and `session_answered` events invalidate `["review"]`. Enter in the note does not confirm (`shortcutApplies` covers it).
- The session sheet shows the answer (`Right vehicle` or `Wrong vehicle`, by whom, when), the reasons and the duplicates.
- Ticker text: `Plate {plate} is already inside (session {id})`, red; `Session {id}: marked right vehicle`,
  `marked wrong vehicle` or `answer undone`.
- `settingsBody(draft: Draft, motorbikeHold: boolean) -> { body } | { error: string }` moves the save conversion out of
  the component and always includes `motorbike_similarity_hold`. The Appearance group gains a checkbox,
  `Hold motorbikes on low similarity`, with the note `Leave off until it has been measured on motorbike photos.`
- `<GateChecks query={query} />` in the Evaluate tab: a card `Gate checks` with a table per group (`Gate cameras`,
  `Uploads sent to a gate`): Check, Class, Held, Warned, Right vehicle, Wrong vehicle, Unanswered, False alarms with its
  95 % interval, Median hold. An empty group says `No answers yet.`

- [ ] **Step 1: Write the failing tests.** `reviewBadges` with a blocking, a settled and no duplicate.
  `settingsBody keeps the motorbike switch`: on stays on when only `plate_high` changes; a blank number gives
  `{ error: "plate_high: enter a number" }`.
- [ ] **Step 2: Run** `--only frontend`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `--fast`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: answers, duplicate plates and false-alarm counts across the dashboard`.

### Task 12: Acceptance on a throwaway stack

**Files:**
- Create: `docs/superpowers/plans/2026-12-23-gate-anti-spoofing-5a-followups.md`

- [ ] **Step 1: Ask the user** before starting Docker Desktop, then run `PY platform/check.py` in the background.
  Expected: every gate passes.
- [ ] **Step 2: Start a throwaway stack** with its own project name (`spl-5a`), its own ports and an absolute `-f`.
  Confirm with `docker compose ls` that `smartparkinglot` and `smart-garden` are as they were.
- [ ] **Step 3: Photos through the Recognition page** at gates no simulator drives, each step with its session's state:
  1. the same car in and out → leaves, verdict `match`;
  2. another car whose entry plate was typed to match → held, `Vehicle looks different`, with reasons;
  3. one photo sent in twice on two cards → `Plate already inside`, both held;
  4. on step 2: *Wrong vehicle: keep closed*, then *Open with a note*; on step 3: settle one while it is parked.
- [ ] **Step 4: The mock for 30 minutes** at the shipped shares, then 15 minutes with `SWAPPED_VEHICLE` and
  `COPIED_PLATE` at 0.05. Record the holds by reason, the longest exit queue, and that every hold ended. A second
  30-minute run on `main`'s image gives the queue to compare with; one run is noisy, so the holds an hour are compared too.
- [ ] **Step 5: The browser**, in both themes: the held panel in `held` and `held_wrong`, the review queue in `parked` and
  `left`, the session sheet, the settings checkbox and the Gate checks card. Screenshots go to the user, not into git.
- [ ] **Step 6: Write the follow-ups document**: what was run with its numbers, what was not run and why, and what 5b and 5c
  need: doc `02` FR-4.5, FR-4.11 and FR-4.13 still describe the old rule until 5c.
- [ ] **Step 7: Remove the throwaway stack** and its volumes by its project name. Commit
  `docs: plan 5a's acceptance and follow-ups`.

The merge and the live rollout are the user's to decide, after 5a or after 5c.
