# Plan 4d: gate integration — send as gate camera, the exit decision, holds and release

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Recognition results flow into sessions. Several pieces work together:
- An uploaded photo can be sent as if a gate camera took it.
- At the exit, the session's entry capture is compared with its exit capture.
- An unreadable plate on either side holds the barrier until someone releases it, and that person is recorded.
- The mock and Unity act as the guard who releases their own held vehicles.

**Architecture:**
- Recognition and gate code:
  - Pure rules decide readability, the expected plate and the exit decision. They live in `recognition_rules.py` and `session_rules.py` and are table-tested.
  - `session_engine` gathers the facts from the database (both detections, the stored recognitions, the settings) and applies those rules.
  - Send-to-gate builds a `GateEvent` from a recognition and feeds it into the same `on_gate_event` and `on_card_event` path that MQTT uses.
- Release and the simulators:
  - One release core serves the operator's `POST /sessions/{id}/release` and the simulators' `POST /api/internal/sim/release`.
  - The mock's journey state machine and Unity's `Traffic` request that release after a random 60–120 s wait.

**Tech Stack:**
- Backend: FastAPI and SQLModel, with Alembic migration `0007`.
- `sp_schemas`, with its JSON Schemas and Unity DTOs regenerated.
- The mock: Python, httpx.
- Unity: C# with EditMode tests.
- The frontend: Next.js 15 and TanStack Query.

**Spec:** `docs/superpowers/specs/2026-11-24-vehicle-recognition-4-design.md` §6.5–§6.7, §6.9, §7.3, §7.4. The decisions R3–R5, R9, R10, R11 and P4 are in §1.1, and the 4c clarifications are in §16. Inputs from 4c: `docs/superpowers/plans/2026-11-26-vehicle-recognition-4c-followups.md` §5.

## Global Constraints

**Main rules**
- **R4.** An unreadable plate on either side holds the exit barrier. That holds even when the other side was read with high confidence. The approver is recorded.
- **R9.** No capture at all at the exit opens the barrier (FR-1.5). This covers no exit detection in the window, and a detection whose `plate_issues` contains `inference_failed`. The session is flagged, and one `exit_camera_outage` alert is raised per gate. It stays unacknowledged until that gate's next real exit capture.
- **R5.** An unreadable entry plate flags the session. A plate typed by staff in the review queue, on a session that is not held, makes the entry readable with `plate_in_source = manual`.
- **P4.** Both plates readable and matching, but the appearance is `mismatch` or `uncertain`: the barrier opens, the session is flagged, and a warning alert is raised. Appearance never holds a barrier.
- **Only a release opens a held barrier.** A release is `POST /api/v1/sessions/{id}/release`, or the simulators' internal release.
  - Typing a plate on a held session does not re-run the decision or open anything.
  - A held session leaves the held state only by release or force-close.
  - The review queue's confirm (PATCH) never clears `exit_hold_reason`, `mismatch_flag` or `needs_review` on a held session.
  - "Held" means `status == OPEN and exit_hold_reason is not None`.

**Recognition and uploads**
- **Readability** follows spec §6.3 through `RecognitionSettings` (loaded with `recognition_settings.load(session)`). Decision 2 covers a node that sends no `plate_conf`.
- **The main-subject rule** (4c): the main vehicle is `analysis.vehicles[0]`, and the main plate is the highest-`det_conf` plate. With no vehicle, the main plate is the highest-`det_conf` standalone plate. Use `recognition_rules.main_subjects`; do not write another copy.
- **Uploads** become `sim = true` sessions with detections `origin = 'upload'`. They skip the vehicle-registry upsert, and their image is served only by the authenticated recognition image endpoint.
- **R10.** Send-to-gate is refused with 409 and exactly "Stop the simulation before sending uploads to this gate" at a gate a simulator is driving (decision 6).

**Simulators**
- **R11.** The mock and Unity release their own held vehicles after a uniform 60–120 s, inside their 180 s hold timeout. The release is recorded as made by the simulator (`released_by_sim = true`, `released_by = null`). `ENTRY_READ_FAILURE` stays 0.05.
- Unreadable simulated entries raise no info alert.

**Contract and stack**
- `GateEvent.plate_issues: list[PlateIssue] | None = None` is optional. The mock and Unity send none and keep validating. The JSON Schemas and Unity DTOs are regenerated, as the contract gate requires.
- Never run a bare `docker compose`. The live project `smartparkinglot` is touched only after merge and with the user's OK.

**Commits and gates**
- Every commit ends with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Never commit `docs/demo/`.
- Gates: `D:/SmartParkingLot/platform/.venv/Scripts/python.exe platform/check.py --fast` after every task, plus `--only db` for backend tasks.
  - Task 10 changes Unity: run `--only unity` too. It needs the user signed in to Unity Hub. If licensing fails, record that and keep the EditMode tests compiling (decision 9).
  - The worktree needs `npm ci --no-audit --no-fund` in `platform/frontend` once.
- **Regenerating `api.d.ts`:** from `platform/backend`:
  ```
  PYTHONPATH=".;../shared/sp_schemas" POSTGRES_PASSWORD=ci MEDIA_DIR="$TEMP/spl-openapi-media" JWT_SECRET=ci-only-secret-value-at-least-32-characters-long D:/SmartParkingLot/platform/.venv/Scripts/python.exe -c "import json, pathlib, sys; from app.main import app; pathlib.Path(sys.argv[1]).write_text(json.dumps(app.openapi(), indent=2, sort_keys=True), encoding='utf-8')" "$TEMP/openapi.json"
  ```
  Then from `platform/frontend`: `node node_modules/openapi-typescript/bin/cli.js "$TEMP/openapi.json" -o src/types/api.d.ts`.
- **JSON Schemas and Unity DTOs:**
  - `python -m sp_schemas.export_jsonschema platform/shared/schemas`, run from the repository root with `PYTHONPATH=platform/shared/sp_schemas`.
  - Then `python sim/unity/tools/generate_csharp_dtos.py` (without `--check`).
  - Then `python sim/unity/tools/generate_lot_data.py` after any change to a `journeys.py` constant it reads.

## Decisions recorded while planning (summarised in spec §16, committed with this plan)

1. **The schema's new places.**
   - `sessions` gains:
     - `plate_in_readable`, `plate_in_issues` (JSONB list), `plate_in_source`;
     - `plate_out_readable`, `plate_out_issues`;
     - `exit_hold_reason`, `exit_capture_missing`;
     - `appearance_verdict`, `appearance_score`;
     - `released_by` (FK users, `SET NULL`), `released_by_sim`, `released_at`.
   - `detections` gains `origin` (`camera` | `upload`, default `camera`), `recognition_id` (a plain integer, no FK, because the hypertable outlives expired uploads), and `plate_issues` (JSONB). R9 needs the issues on the detection.
   - `recognitions` gains `sent_gate_id`, `sent_direction`, `sent_event_id` and `sent_session_id`: spec §6.2, "where it went".
   - All of this is in one migration, `0007`.
2. **A node that sends no `plate_conf`** with a valid plate counts as readable. Every node today sends a confidence (the mock sends 0.86–0.99), the db test helpers send 0.95, and a missing number is not evidence of a bad read.
3. **Plate issues of an upload** come from the main plate's failed checks:
   - width → `plate_too_small`; sharpness → `plate_blurry`; tilt → `plate_tilted`;
   - `mean_v < dark_fail` → `plate_too_dark`; `clipped_frac > overexposed_fail` → `plate_overexposed`. These two read the raw values, not the merged brightness check (4c final-review handoff);
   - no main plate → `[no_plate]`.
4. **The expected plate** at the exit is:
   - the entry plate when it is readable or `plate_in_source == manual`;
   - else a registered tag's `tag_plate`;
   - else none, which makes the entry side unreadable.
5. **Appearance** at the exit uses `compare_results` on the two recognitions. It applies only when both the entry and the exit detections carry a `recognition_id` and both recognitions still exist; otherwise it is `unknown`.
6. **A simulator is driving a gate** when either holds:
   - a detection with `sim = true` and `origin = 'camera'` reached that gate in the last 300 s;
   - the gate's node is online and its `fw_version` is `2.0-sim` (the mock) or starts with `unity-sim` (Unity).

   Upload detections are `sim` too but `origin = 'upload'`, so they never count.
7. **The streak alert** `gate_unreadable_streak` is evaluated on every capture a gate records. It fires when the gate's 3 newest captures were all unreadable, or when at least 5 of its last 10 were. It is not raised again while an unacknowledged one exists for that gate. Simulated captures count too: at the mock's 5 % failure rate a streak is about a 1-in-8,000 event.
8. **Alert kinds and severities.**
   - `plate_unreadable` is CRITICAL, like `plate_mismatch`: a car is held.
   - `entry_plate_unreadable` is INFO.
   - `appearance_mismatch` is WARNING.
   - `exit_camera_outage` is CRITICAL.
   - `gate_unreadable_streak` is WARNING.
   - Alerts are non-native enums, so no migration is needed.
9. **Unity.** The guard is mirrored in C# (`Traffic.cs`, `TrafficDirector.cs`, `PlatformApi.cs`) with EditMode tests.
   - The `unity` gate needs the user's Unity licence. If it cannot run, the task records that and the follow-ups say so. Unity is not run on the live stack.
10. **The compare sentence** (4c decision 1, deferred to 4d): `CompareOut.exit_outcome` is the exit decision with A as the entry and B as the exit:
    - "Barrier would open."
    - "Barrier would hold: entry plate unreadable."
    - "Barrier would hold: exit plate unreadable."
    - "Barrier would hold: plates differ."
    - "Barrier would open; flagged for review: the vehicles look different."

## Review Focus

1. **A held simulated vehicle and an operator release at the same moment.** Exactly one succeeds. The other answers 409 and the mock ignores it. There is no double close or double fee. Pinned by `test_db_release_race_one_wins` (Task 6).
2. **A backend restart while a vehicle is held.** The hold survives, because `exit_hold_reason` is in the database. Release still works. The mock's request after the restart gets 200 or 409, never a crash. Pinned by `test_db_held_survives_new_engine_session` (Task 5), plus the mock's 5xx and connect-error handling in `test_release_request_errors_are_logged_not_raised` (Task 9).
3. **Send-to-gate on an exit with no OPEN session for the card.** It answers 200 and says no session matched. It must not 500, and the detection is still recorded. Pinned by `test_db_send_exit_without_open_session` (Task 7).
4. **The old B4 behaviour in existing tests.** A missing entry plate at the exit used to be an unknown. Under R4 it holds. The db scenarios that encode B4 (`tests/db_scenarios/engine.py`, around lines 185–200, and `tests/test_db_engine.py`) are updated to R4 deliberately, not deleted. Pinned by keeping their names and changing the expectation in Task 5.
5. **A release on a session that is not held.** This covers OPEN not held, CLOSED and PENDING. Each gets 409 with no state change and no audit row. Pinned by `test_db_release_refuses_not_held` (Task 6).

---

### Task 1: The contract for gate integration

**Files:**
- Modify:
  - `platform/shared/sp_schemas/sp_schemas/enums.py`
  - `platform/shared/sp_schemas/sp_schemas/__init__.py`
  - `platform/shared/sp_schemas/sp_schemas/mqtt.py` (`GateEvent.plate_issues`)
  - `platform/shared/sp_schemas/sp_schemas/api.py` (`SessionOut`)
  - `platform/shared/sp_schemas/sp_schemas/recognition.py`
- Regenerate: `platform/shared/schemas/gate_event.json`, `sim/unity/Assets/SmartParkingSim/Runtime/Generated/SplSchemas.generated.cs`
- Test: `platform/shared/sp_schemas/tests/test_gate_integration_contract.py`

**Interfaces (produces):**
- Enums:
  - `PlateIssue`: `no_plate`, `plate_too_small`, `plate_blurry`, `plate_too_dark`, `plate_overexposed`, `plate_tilted`, `inference_failed`.
  - `PlateSource`: `ocr`, `manual`.
  - `ExitHoldReason`: `plate_mismatch`, `plate_unreadable`.
  - `DetectionOrigin`: `camera`, `upload`.
  - `AlertKind` adds `PLATE_UNREADABLE = "plate_unreadable"`, `ENTRY_PLATE_UNREADABLE = "entry_plate_unreadable"`, `APPEARANCE_MISMATCH = "appearance_mismatch"`, `EXIT_CAMERA_OUTAGE = "exit_camera_outage"` and `GATE_UNREADABLE_STREAK = "gate_unreadable_streak"`. Each value is at most 32 characters, because the column is VARCHAR(32).
- `GateEvent.plate_issues: list[PlateIssue] | None = None`.
- `SessionOut` adds, all defaulted so old callers still validate:
  - entry side: `plate_in_readable: bool | None = None`, `plate_in_issues: list[PlateIssue] = []`, `plate_in_source: PlateSource | None = None`;
  - exit side: `plate_out_readable: bool | None = None`, `plate_out_issues: list[PlateIssue] = []`;
  - the hold: `exit_hold_reason: ExitHoldReason | None = None`, `exit_capture_missing: bool = False`, `held: bool = False`;
  - appearance: `appearance_verdict: AppearanceVerdict | None = None`, `appearance_score: float | None = None`;
  - the release: `released_by: str | None = None` (a username, or `"simulator"`), `released_at: datetime | None = None`;
  - the captures: `recognition_in_id: int | None = None`, `recognition_out_id: int | None = None`.
- `recognition.py` adds:
  - `SendToGateIn(gate_id: str, card_uid: str | None = None)`, where `card_uid` is 1–32 characters when given;
  - `SendToGateOut(event_id: UUID, direction: Direction, session_id: int | None, status: SessionStatus | None, held: bool, hold_reason: ExitHoldReason | None, message: str)`;
  - `ReleaseIn(note: str | None = None, plate_out: str | None = None)`, where `plate_out` is normalised and refused like `RecognitionLabelIn.plate`, at 12 characters at most;
  - `SimReleaseIn(gate_id: str, card_uid: str)`;
  - `CompareOut` adds `exit_outcome: str | None = None`.

- [ ] **Step 1: Write the failing tests:**
  - `test_gate_event_without_issues_still_validates`: the mock's exact payload shape, with no `plate_issues`.
  - `test_gate_event_carries_plate_issues`: a round trip through JSON.
  - `test_new_alert_kinds_fit_the_column`: every `AlertKind` value has `len <= 32`.
  - `test_session_out_defaults`: a `SessionOut` built from the old fields only has `held is False` and `plate_in_issues == []`.
  - `test_release_in_normalises_plate`: `ReleaseIn(plate_out="51k-123.45").plate_out == "51K12345"`. A 13-character plate is refused.
  - `test_send_to_gate_in_card_length`: `card_uid=""` and a 33-character UID are refused.
- [ ] **Step 2: Run** `--only schemas-tests`. Expected: FAIL.
- [ ] **Step 3: Implement**, then regenerate the JSON Schemas and Unity DTOs (Global Constraints).
- [ ] **Step 4: Run** `--only schemas-tests,lint,contract`. Expected: PASS. The contract gate's JSON Schema and Unity DTO checks match the regenerated files.
- [ ] **Step 5: Commit** `feat: the gate-integration contract (plate issues, holds, release, send to gate)`. The plan and the spec's §16 entries were committed before Task 1.

### Task 2: Migration 0007

**Files:**
- Create: `platform/backend/alembic/versions/0007_gate_integration.py`
- Modify:
  - `platform/backend/app/models/core.py` (`ParkingSession`)
  - `platform/backend/app/models/timeseries.py` (`Detection`)
  - `platform/backend/app/models/recognition.py` (`Recognition`)
  - `platform/backend/tests/test_migration_matches_models.py`
- Test: `platform/backend/tests/test_db_gate_integration_migration.py`

**Interfaces:** the columns of decision 1.
- Sessions:
  - `plate_in_readable` Boolean null, `plate_in_issues` JSONB null, `plate_in_source` enum(PlateSource) null;
  - `plate_out_readable` Boolean null, `plate_out_issues` JSONB null;
  - `exit_hold_reason` enum(ExitHoldReason) null, `exit_capture_missing` Boolean not null, server default false;
  - `appearance_verdict` enum(AppearanceVerdict) null, `appearance_score` Float null;
  - `released_by` Integer FK `users.id` `ON DELETE SET NULL`, `released_by_sim` Boolean not null, server default false, `released_at` TZ datetime null;
  - plus `ix_sessions_held` on `(status, exit_hold_reason)`.
- Detections: `origin` enum(DetectionOrigin) not null, server default `'camera'`; `recognition_id` Integer null; `plate_issues` JSONB null.
- Recognitions: `sent_gate_id` String(64), `sent_direction` String(8), `sent_event_id` Uuid, `sent_session_id` Integer, all null.
- Enums are non-native with length 32, as in `0005` and `0006`.

- [ ] **Step 1: Write the failing tests:**
  - Add `0007` to `LATER_ADD_COLUMN_MIGRATIONS` in the drift test.
  - `test_migration_0007_adds_exactly_the_4d_columns`: the exact `{table: {columns}}` set above.
  - `@db test_migration_0007_round_trip`: downgrade to 0006, then upgrade to head. Head is restored in a `finally`, as Task 5 of 4c did.
- [ ] **Step 2: Run** `--only backend-tests` and `--only db`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `--fast` and `--only db`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: migration 0007, the session, detection and recognition columns for gate integration`.

### Task 3: Pure rules — readability, plate issues, the exit decision, the streak

**Files:**
- Modify:
  - `platform/backend/app/services/recognition_rules.py`
  - `platform/backend/app/services/session_rules.py`
- Test:
  - `platform/backend/tests/test_exit_decision.py`
  - `platform/backend/tests/test_recognition_rules.py` (new rows)

**Interfaces (produces):**
- In `recognition_rules`:
  - `plate_issues_from(plate: PlateAnalysis | None, checks: list[QualityCheckResult], s: RecognitionSettings) -> list[PlateIssue]` (decision 3). Issues come out in enum order with no duplicates.
  - `event_readable(plate_norm: str | None, plate_conf: float | None, issues: list[PlateIssue] | None, s) -> bool`: true when `is_valid_plate(plate_norm)`, `plate_conf is None or plate_conf >= s.plate_read` (decision 2), and there are no issues.
- In `session_rules`:
  - `@dataclass(frozen=True) EntryFacts(plate: str | None, readable: bool, source: PlateSource | None, card_kind: CardKind | None, tag_plate: str | None)`.
  - `@dataclass(frozen=True) ExitFacts(captured: bool, plate: str | None, readable: bool)`. `captured` is false for no detection, or for one with `inference_failed`.
  - `@dataclass(frozen=True) ExitDecision(open: bool, hold_reason: ExitHoldReason | None, needs_review: bool, capture_missing: bool, expected: str | None, alert: tuple[AlertKind, AlertSeverity] | None)`.
  - `expected_exit_plate(entry: EntryFacts) -> str | None` (decision 4).
  - `exit_decision(entry: EntryFacts, exit: ExitFacts, appearance: AppearanceVerdict) -> ExitDecision`: spec §6.6's table, rows checked top to bottom:

    | Entry | Exit | Appearance | Result |
    |---|---|---|---|
    | expected plate known | captured, readable, `not plates_match` | any | hold `plate_mismatch`, `(PLATE_MISMATCH, CRITICAL)` |
    | any | not captured | any | open, `needs_review`, `capture_missing`, `(EXIT_CAMERA_OUTAGE, CRITICAL)` |
    | expected plate is `None` | captured | any | hold `plate_unreadable`, `(PLATE_UNREADABLE, CRITICAL)` |
    | any | captured, unreadable | any | hold `plate_unreadable`, `(PLATE_UNREADABLE, CRITICAL)` |
    | readable | readable, match | `mismatch` or `uncertain` | open, `needs_review`, `(APPEARANCE_MISMATCH, WARNING)` |
    | otherwise | | | open, no alert, no review |

    The outage row's alert is deduplicated by the engine (Task 5), not here.
  - `outcome_sentence(decision: ExitDecision) -> str`: the five sentences of decision 10. A `plate_unreadable` hold names the entry when `decision.expected is None`, and the exit otherwise (ruling R1). It raises `ValueError` for a decision with `capture_missing`.
  - `unreadable_streak(newest_first: list[bool], consecutive: int, window: int, share: float) -> bool` (decision 7). `True` in the list means unreadable. The share rule applies only when `len >= window`.

- [ ] **Step 1: Write the failing tests:**
  - `test_exit_decision_rows`: a parametrized table with one row per spec §6.6 row, plus:
    - a typed (`manual`) entry plate that matches the exit;
    - a registered tag with an unreadable entry and an exit that matches the tag;
    - a guest with an unreadable entry and a readable exit, which holds;
    - no capture with a readable entry, which opens with the outage alert;
    - a readable entry, a readable matching exit and `unknown` appearance, which opens with nothing.
  - `test_outcome_sentences`: all five strings, exactly.
  - `test_unreadable_streak_rows`:
    - `[T,T,T]` → True;
    - `[T,T,F]` → False;
    - 10 items with 5 `True` → True;
    - 9 items with 5 `True` → False (the window is not full);
    - `[]` → False.
  - `test_plate_issues_from_rows`: each failed check maps to its issue; dark and overexposed come from the raw values; no plate gives `[no_plate]`; all checks passing gives `[]`.
  - `test_event_readable_rows`:
    - a valid plate at 0.95 → True;
    - 0.69 → False;
    - `None` conf → True (decision 2);
    - an invalid grammar → False;
    - `issues=[plate_blurry]` → False;
    - `plate_norm=None` → False.
- [ ] **Step 2: Run** `--only backend-tests`. Expected: FAIL.
- [ ] **Step 3: Implement** them as pure functions with no database.
- [ ] **Step 4: Run** `--only backend-tests,lint`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: the exit decision, plate readability and the unreadable streak as pure rules`.

### Task 4: Entry — detections carry issues and origin; unreadable entries are flagged (R5)

**Files:**
- Modify:
  - `platform/backend/app/services/session_engine.py` (`record_detection`, `on_gate_event`, `_create_pending`, `_bind_entry`)
  - `platform/backend/tests/db_helpers.py` (`capture(..., issues=None)`)
- Test: `platform/backend/tests/test_db_entry_readability.py`

**Interfaces:**
- `on_gate_event(session, ev, snapshot, *, origin: DetectionOrigin = DetectionOrigin.CAMERA, recognition_id: int | None = None) -> int | None` returns the new session id at an entry, or `None`. `record_detection` stores `plate_issues`, `origin` and `recognition_id`.
- `_create_pending` computes `readable = event_readable(...)` under `recognition_settings.load(session)`, then sets:
  - `plate_in_readable = readable`, `plate_in_issues = ev.plate_issues or []`;
  - `plate_in_source = PlateSource.OCR` when a plate was read;
  - `needs_review` also when not readable.
- When not readable and `not ev.sim`, it raises `(ENTRY_PLATE_UNREADABLE, INFO)` with the message `Entry plate unreadable on session {id} at {gate}: {issues or "low confidence"}`.
- An `origin = upload` event skips `_upsert_vehicle`; its `vehicle_id` is `None`.
- In `_bind_entry`, a tap with no matching capture creates the session with `plate_in_readable = False`.
- After every recorded capture, evaluate the streak for that gate (Task 3's `unreadable_streak` over that gate's newest 10 detections, judged with `event_readable`). Raise `(GATE_UNREADABLE_STREAK, WARNING)` with entity `gate` and the gate's id, unless an unacknowledged one exists for that gate.

- [ ] **Step 1: Write the failing `db` tests:**
  - `test_db_unreadable_entry_flags_and_alerts`: a non-sim capture with `plate_conf` 0.5 makes the session `needs_review` with `plate_in_readable False` and one INFO alert.
  - `test_db_unreadable_sim_entry_raises_no_alert`.
  - `test_db_readable_entry_records_source`: `plate_in_source == ocr` and `plate_in_readable True`.
  - `test_db_upload_entry_skips_vehicle_registry`: `origin=upload` gives no new `vehicles` row and `vehicle_id is None`.
  - `test_db_detection_stores_issues_and_origin`.
  - `test_db_streak_alert_once`: four unreadable captures in a row at one gate give exactly one streak alert.
- [ ] **Step 2: Run** `--only db`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `--fast` and `--only db`. Existing scenarios must still pass, because their captures carry `plate_conf` 0.95. Expected: PASS.
- [ ] **Step 5: Commit** `feat: entry captures record their issues, and an unreadable entry is flagged (R5)`.

### Task 5: Exit — the decision, holds, outage, appearance (R3, R4, R9, P4)

**Files:**
- Modify:
  - `platform/backend/app/services/session_engine.py` (`_close_exit`, plus a new `_exit_facts`, `_appearance` and `_outage`)
  - `platform/backend/tests/db_scenarios/engine.py` and `platform/backend/tests/test_db_engine.py` (B4 expectations to R4, Review Focus 4)
- Test: `platform/backend/tests/test_db_exit_decision.py`

**Interfaces:**
- `_close_exit` builds `EntryFacts` from the session and `ExitFacts` from `_latest_exit_detection`:
  - `captured = detection is not None and PlateIssue.INFERENCE_FAILED not in (detection.plate_issues or [])`;
  - `readable` comes from `event_readable` on the detection's stored fields.
- The appearance comes from `_appearance(session, ps, detection) -> tuple[AppearanceVerdict, float | None]` (decision 5).
- It applies `exit_decision` and stores `plate_out_readable`, `plate_out_issues`, `exit_capture_missing`, `appearance_verdict` and `appearance_score`.
- **On a hold:**
  - It sets `exit_hold_reason` and `needs_review`; `mismatch_flag` too for `plate_mismatch`.
  - It raises the decision's alert, keeping today's message for `plate_mismatch`. For `plate_unreadable` the message is `Exit held on session {id} at {gate}: {entry|exit} plate unreadable`.
  - It commits and publishes `{"type": "session_held", "data": {session_id, gate_id, reason, plate_in, plate_out, expected_plate, vehicle_class, card_kind, ts}}`, and keeps publishing `session_mismatch` for `plate_mismatch` as today.
  - It sends no gate command.
- **On open:** it raises the decision's alert, if any:
  - The outage alert is skipped when an unacknowledged `EXIT_CAMERA_OUTAGE` exists with entity `gate` and that gate's id.
  - It is acknowledged by the system (`acknowledged_at = now`, `acknowledged_by = None`) the next time that gate records an exit capture with `captured` true. That happens in `record_detection`'s exit branch.
  - It then finalises CLOSED and opens the barrier as today.

- [ ] **Step 1: Write the failing `db` tests** (`fresh_db`, the `events` fixture, `capture`/`tap` helpers). Each row of the §6.6 table end to end:
  - `test_db_exit_plate_mismatch_holds`;
  - `test_db_exit_no_capture_opens_with_one_outage_alert`: two exits with no capture at the same gate give one alert. A later captured exit acknowledges it;
  - `test_db_exit_inference_failed_counts_as_no_capture`;
  - `test_db_unreadable_entry_holds_at_exit` (R4);
  - `test_db_unreadable_exit_holds`;
  - `test_db_tag_plate_stands_in_for_unreadable_entry`;
  - `test_db_appearance_mismatch_opens_and_flags`: two stored recognitions whose embeddings differ and whose colour and type differ give the P4 warning, and the barrier opens;
  - `test_db_held_survives_new_engine_session`: after a hold, a fresh database session reads `held` and the release in Task 6 can find it;
  - the updated B4 scenarios, renamed only where the name now lies.
- [ ] **Step 2: Run** `--only db`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `--fast` and `--only db`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: the exit decision holds unreadable and mismatched plates, and tolerates an outage (R4, R9, P4)`.

### Task 6: Release, the held list, the review rules and the simulators' release

**Files:**
- Modify:
  - `platform/backend/app/services/session_engine.py` (new `release`)
  - `platform/backend/app/api/v1/sessions.py`
  - `platform/backend/app/api/internal.py`
- Test: `platform/backend/tests/test_db_release.py`

**Interfaces:**
- `release(session, ps, *, user: User | None, by_sim: bool, note: str | None, plate_out: str | None, at: datetime) -> None`. The session is locked `FOR UPDATE` by the caller. It requires held, else raises `NotHeld`. It then:
  - sets the typed `plate_out` (`plate_out_readable = True` when it is valid) and `released_by`, `released_by_sim`, `released_at`;
  - finalises `CLOSED` with its fee;
  - runs `send_gate_command(ps.exit_gate, GateAction.OPEN, "released", ps.id)`.
- `POST /api/v1/sessions/{id}/release` (operators), with body `ReleaseIn`, returns `SessionOut`:
  - 404 for an unknown session;
  - 409 `"Session is not held"`;
  - audit `session.release` with `{note, plate_out}`.
- `GET /api/v1/sessions/held` (viewers) returns `list[SessionOut]`: held sessions, oldest first. Declare it above `/{session_id}`.
- `review_queue` orders held sessions first, then as today.
- `SessionOut` and `row_out` fill the new fields:
  - `released_by` is the username, or `"simulator"` when `released_by_sim`.
  - `held` is computed.
  - `recognition_in_id` and `recognition_out_id` come from the session's entry and exit detections.
- `PATCH /api/v1/sessions/{id}`:
  - On a held session it answers 409 `"Release the vehicle first"` if the body sets `needs_review` or `mismatch_flag` to false. A typed `plate_in` is stored but does not open or clear anything.
  - On a session that is not held, a typed non-empty `plate_in` sets `plate_in_source = manual` and `plate_in_readable = True`, keeping `plate_in_original`. An empty one leaves the session unreadable.
  - Force-close of a held session is allowed, as today.
- `POST /api/internal/sim/release` (the `SIM_CONTROL_TOKEN` bearer token, like `sim/reset`), with body `SimReleaseIn`:
  - It finds the `OPEN`, `sim = true` session with that `card_uid` whose `exit_gate == gate_id`, and calls `release(..., by_sim=True)`.
  - It answers 200 `{session_id}`; 409 when that session exists but is not held (someone released it first); 404 when there is none; 404 when no token is configured, as today.

- [ ] **Step 1: Write the failing `db` tests:**
  - `test_db_release_closes_charges_opens_and_audits`;
  - `test_db_release_refuses_not_held`, for OPEN not held, CLOSED and PENDING: 409, no change, no audit;
  - `test_db_release_race_one_wins`: two concurrent releases (operator and sim) give exactly one 200 and one 409; one `CLOSED` and one fee;
  - `test_db_held_list_and_review_order`;
  - `test_db_patch_cannot_clear_flags_on_held` and `test_db_typed_plate_makes_entry_readable`, the latter followed by a matching exit that opens (R5 end to end);
  - `test_db_sim_release_*`: OK, operator first gives 409, a non-sim session gives 404, a bad token gives 401 like `sim/reset`;
  - `test_db_released_by_shows_simulator`.
- [ ] **Step 2: Run** `--only db`. Expected: FAIL.
- [ ] **Step 3: Implement.** Regenerate `api.d.ts`.
- [ ] **Step 4: Run** `--fast` and `--only db`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: release a held vehicle (operators and simulators), and the held list`.

### Task 7: Send as gate camera (R10, §6.5)

**Files:**
- Create: `platform/backend/app/services/send_to_gate.py`
- Modify: `platform/backend/app/api/v1/recognitions.py`
- Test: `platform/backend/tests/test_db_send_to_gate.py`

**Interfaces:**
- `async simulator_driving(session, gate_id: str, now: datetime) -> bool` (decision 6).
- `gate_event_from(row: Recognition, analysis: AnalyzeResult, s: RecognitionSettings, gate_id: str, direction: Direction, now: datetime) -> GateEvent`. It builds the event from the main subject (`main_subjects`):
  - `plate_text` is `display`, `plate_norm` is `norm`, and `plate_conf`, `plate_line_type`, `plate_bg_class` come from the plate;
  - `plate_issues` is `plate_issues_from(...)` (decision 3);
  - `vehicle_class`, `vehicle_type` and colour come from the main vehicle; with no vehicle, the class is `None`;
  - `image_ref = row.image_ref`, `event_id = uuid7()`, `sim = True`, `needs_review = False`.
- `POST /api/v1/recognitions/{id}/send-to-gate` (operators), with body `SendToGateIn`, returns `SendToGateOut`:
  - 404 for an unknown recognition or gate, and 422 when the gate's config has no `direction`;
  - 409 at a simulator-driven gate, with the exact R10 message;
  - otherwise it calls `on_gate_event(..., origin=UPLOAD, recognition_id=id)` with the availability snapshot, which the ingestor already uses;
  - with a `card_uid`, it then sends a `CardEvent` (same gate, direction, `sim = True`, and `session_id` for an entry) through `on_card_event`;
  - it stores `sent_*` on the recognition and answers with the session's id and status, `held`, `hold_reason`, and a message.
- The messages:
  - "Entry recorded; the session waits for a card."
  - "Session {id} is open."
  - "Exit recorded; waiting for a card tap."
  - "Session {id} closed."
  - "Barrier held: {reason}."
  - "No open session for card {uid}."

- [ ] **Step 1: Write the failing `db` tests** (stub the recognizer as in 4c's tests, and store recognitions through the upload endpoint):
  - `test_db_send_entry_without_card_waits`;
  - `test_db_send_entry_with_card_opens`: the session is `sim` and its detection has `origin == upload` and `recognition_id`;
  - `test_db_send_exit_with_card_closes_and_compares_appearance`: the same photo sent in and out gives appearance `match` and the session closes;
  - `test_db_send_unreadable_entry_then_exit_holds`: R4 end to end through uploads;
  - `test_db_send_refused_at_simulator_gate`: a recent sim camera detection, or the gate node online with `fw_version` `2.0-sim`, gives 409 with the exact message;
  - `test_db_send_exit_without_open_session` (Review Focus 3);
  - `test_db_viewer_cannot_send` (403).
- [ ] **Step 2: Run** `--only db`. Expected: FAIL.
- [ ] **Step 3: Implement.** Regenerate `api.d.ts`.
- [ ] **Step 4: Run** `--fast` and `--only db`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: send an upload as a gate camera capture (refused at simulator gates)`.

### Task 8: The compare sentence

**Files:**
- Modify: `platform/backend/app/services/recognition_rules.py` (`compare_results`)
- Test: `platform/backend/tests/test_recognition_stats.py` (or wherever the `compare_results` tests live)

**Interfaces:** `compare_results` fills `CompareOut.exit_outcome` with `outcome_sentence(exit_decision(EntryFacts(...A, guest card...), ExitFacts(captured=True, ...B), appearance))`. Readability is A's and B's main-plate readability under the settings passed in; add a settings parameter if `compare_results` does not take one yet.

- [ ] **Step 1: Write the failing tests** `test_compare_outcome_*`, one for each of the five sentences.
- [ ] **Step 2–4:** Run, implement, run `--fast`. Regenerate `api.d.ts` if the schema changed. It did not, since Task 1 added the field.
- [ ] **Step 5: Commit** `feat: compare says what the exit decision would do`.

### Task 9: The mock's simulated guard (R11)

**Files:**
- Modify:
  - `platform/sim/journeys.py`
  - `platform/sim/mock_publisher.py`
  - `sim/unity/tools/generate_lot_data.py` (export the two new constants)
- Regenerate: `sim/unity/Assets/SmartParkingSim/Runtime/Generated/LotData.generated.cs`
- Test:
  - `platform/backend/tests/test_mock_journeys.py`
  - `platform/backend/tests/test_mock_release.py`

**Interfaces:**
- `journeys.GUARD_RELEASE_S = (60.0, 120.0)`.
- `Journey.release_due: float | None`, drawn uniformly when the journey enters `EXIT_WAIT`.
- A new action `RequestRelease(gate_id: str, card_uid: str)`, emitted once when `now >= release_due` and still `EXIT_WAIT`.
- `mock_publisher.request_release(gate_id, card_uid, *, token=None, transport=None) -> str` posts to `/api/internal/sim/release` and returns `"released" | "already" | "failed"`:
  - 200 → `released`; 409 → `already`, logged at INFO;
  - a 4xx/5xx or connect error → `failed`, logged at WARNING, never raised.
- After the backend's OPEN arrives with the session id, the journey leaves as `closed=True` through the existing `on_command`.
- `generate_lot_data` exports `guardReleaseMinS` and `guardReleaseMaxS` into `LotData.Mix`.

- [ ] **Step 1: Write the failing tests:**
  - `test_held_exit_requests_release_between_60_and_120_s`: a journey held in `EXIT_WAIT` emits exactly one `RequestRelease` with `release_due` in [60, 120] (seeded rng), and none before that.
  - `test_released_exit_leaves_with_card_freed`: after `on_command(OPEN, session_id)`, the journey frees its card.
  - `test_unreleased_hold_still_times_out_at_180_s`.
  - `test_release_request_errors_are_logged_not_raised`: an `httpx.MockTransport` answering 200, 409, 503 and a connect error gives `released`, `already`, `failed` and `failed`.
- [ ] **Step 2: Run** `--only backend-tests`. Expected: FAIL.
- [ ] **Step 3: Implement**, and regenerate `LotData.generated.cs`.
- [ ] **Step 4: Run** `--fast`. The contract gate checks the lot data. Expected: PASS.
- [ ] **Step 5: Commit** `feat: the mock releases its own held vehicles after 60-120 s (R11)`.

### Task 10: Unity's simulated guard (R11)

**Files:**
- Modify:
  - `sim/unity/Assets/SmartParkingSim/Runtime/Vehicles/Journeys.cs`
  - `sim/unity/Assets/SmartParkingSim/Runtime/Vehicles/Traffic.cs`
  - `sim/unity/Assets/SmartParkingSim/Runtime/Vehicles/TrafficDirector.cs`
  - `sim/unity/Assets/SmartParkingSim/Runtime/Bridge/PlatformApi.cs`
- Test: `sim/unity/Assets/SmartParkingSim/Tests/EditMode/TrafficTests.cs`

**Interfaces:**
- `Journey.ReleaseDue` (double?), drawn in `[LotData.Mix.GuardReleaseMinS, GuardReleaseMaxS]` on entering `ExitWait`.
- `ReleaseRequestAction(string gateId, string cardUid) : SimAction`.
- `PlatformApi.RequestReleaseAsync(string simControlToken, string gateId, string cardUid, CancellationToken) -> Task<string>` returns `"released"`, `"already"` or `"failed"` with the same mapping as the mock.
- `TrafficDirector` performs the action without blocking the frame: fire and forget, logging the outcome.

- [ ] **Step 1: Write the failing EditMode tests** `HeldExitRequestsReleaseInWindow`, `ReleasedExitFinishesAsLeft` and `UnreleasedHoldExpiresAt180`, mirroring Task 9.
- [ ] **Step 2: Run** `--only unity` (needs the Unity licence; decision 9). Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `--only unity,contract`. Expected: PASS, or, if licensing fails, record that in the report and confirm the scripts compile by a batch-mode compile if one is available.
- [ ] **Step 5: Commit** `feat: Unity releases its own held vehicles after 60-120 s (R11)`.

### Task 11: Frontend — held vehicles and release (§7.3)

**Files:**
- Create:
  - `platform/frontend/src/components/held-vehicles.tsx`
  - `platform/frontend/src/components/capture-image.tsx`, which shows a capture from a recognition id (`api.blob(/api/v1/recognitions/{id}/image)`) or from an `image_ref` URL, or "No image"
- Modify:
  - `platform/frontend/src/app/admin/page.tsx` (the panel near the top, plus the `session_held` event)
  - `platform/frontend/src/app/admin/review/page.tsx` (the panel at the top)
  - `platform/frontend/src/lib/recognition.ts` (helpers)
- Test: `platform/frontend/tests/recognition.test.ts` (new helper tests)

**Behaviour:**
- `GET /api/v1/sessions/held` drives the list. It refetches on `session_held`, `session_closed` and every 15 s.
- Each card shows:
  - the entry and exit captures side by side;
  - both plates with their readability (a badge) and issue reasons;
  - the appearance verdict badge;
  - the hold reason ("Plates differ" or "Plate unreadable") and how long the vehicle has been held.
- **Release** (operators): an optional note and an optional typed exit plate. It posts `/release`, shows the 409 detail when someone released first, and refetches.
- The live overview's event feed shows `session_held` like `session_mismatch`.
- New helpers in `lib/recognition.ts`:
  - `holdReasonLabel(reason)`;
  - `plateIssueLabel(issue)`: "No plate found", "Plate too small", "Plate blurred", "Plate too dark", "Plate overexposed", "Plate tilted", "Camera or recognizer did not run";
  - `heldFor(since: string, now: Date) -> string` ("2 min").

- [ ] **Step 1: Write the failing node tests** for the three helpers.
- [ ] **Step 2–4:** Run `--only frontend`, implement, then run `--only frontend,build`.
- [ ] **Step 5: Commit** `feat: held vehicles on the overview and the review queue, with release`.

### Task 12: Frontend — session sheet, review badge, send as gate camera, compare sentence (§7.1, §7.2, §7.4)

**Files:**
- Modify:
  - `platform/frontend/src/components/session-sheet.tsx`
  - `platform/frontend/src/lib/review-badges.ts` (+ its test)
  - `platform/frontend/src/components/recognition/result-view.tsx` (a "Send as gate camera" panel)
  - `platform/frontend/src/components/recognition/compare-view.tsx` (the `exit_outcome` sentence)
- Create: `platform/frontend/src/components/recognition/send-to-gate.tsx`

**Behaviour:**
- **The session sheet** shows:
  - both captures through `capture-image`;
  - each side's readability and issues;
  - a "Typed by staff" badge when `plate_in_source == manual`;
  - the appearance verdict and score;
  - for a held session the hold reason; after a release, "Released by {name} at {time}".
- **The review queue** gets an "Entry plate unreadable" badge (`reviewBadges` adds `entryUnreadable` when `plate_in_readable === false`), with the issue reasons in its title.
- **Send as gate camera** (operators):
  - A gate select from the lot plan's gates (`/api/public/lot-plan` or the existing admin lot-map data; reuse whichever the overview already queries) and an optional card UID.
  - It posts `/send-to-gate`, then shows the message with a link that opens the session sheet, or the hold reason.
  - The R10 409 message is shown verbatim.
- **Compare** shows `exit_outcome` under the verdict.

- [ ] **Step 1: Write the failing node test** for `reviewBadges` entryUnreadable.
- [ ] **Step 2–4:** Run, implement, then run `--only frontend,build,contract`.
- [ ] **Step 5: Commit** `feat: captures and holds on the session sheet, send as gate camera, and the compare sentence`.

### Task 13: Acceptance on a throwaway stack, follow-ups

Use the 4c recipe (memory `vehicle-recognition-4c`):
- `-p spl-4d-check` with an absolute `-f` and an override;
- `--env-file D:/SmartParkingLot/platform/.env`;
- ports set as shell environment variables;
- the models mounted read-only.

- [ ] **Step 1: All gates but `unity`**, plus `unity` if licensed. Expected: PASS.
- [ ] **Step 2: Without the mock.**
  - Seed the throwaway database: `scripts/seed.py`, as the live stack was seeded.
  - Through the API with a test admin, drive with send-to-gate:
    - R5: an unreadable entry, a typed plate, then a matching exit opens;
    - R4: an unreadable entry not fixed holds at the exit; a release records the approver and the fee;
    - P4: different cars with the same typed plate open and get flagged;
    - R9: an exit tap with no capture opens and raises one outage alert.
  - Check the held panel and the session sheet in the built-in browser, in both themes.
- [ ] **Step 3: With the mock** (`--profile sim`), for 20 minutes:
  - Holds appear: the 5 % entry failures on guest cards, plus the mismatches.
  - Each is released by the simulator within 60–120 s, with `released_by == "simulator"`. No hold reaches the 180 s timeout.
  - Send-to-gate answers the R10 409.
  - Count the holds and releases from the logs.
- [ ] **Step 4: Tear down** (`down -v`) and remove the built images.
- [ ] **Step 5: Write** `docs/superpowers/plans/2026-11-27-vehicle-recognition-4d-followups.md`, covering:
  - what was delivered;
  - the acceptance numbers;
  - the Unity gate status;
  - the rollout steps for 4e (§12): migration `0007`; rebuild the backend, frontend and mock. Rollback releases the held sessions first, then downgrades to `0006`.

  Commit `docs: plan 4d acceptance and follow-ups`.

---

## Self-review notes

- **Spec coverage:**
  - §6.5: Task 7.
  - §6.6: Tasks 3 and 5.
  - §6.7: Task 5 for the exit, and Task 8 for compare.
  - §6.9 session facts: Task 2.
  - §6.9 entry: Task 4.
  - §6.9 review queue: Task 6.
  - §6.9 simulated guard: Tasks 9 and 10.
  - §7.3: Task 11.
  - §7.4: Tasks 11 and 12.
  - §6.1's 4d shapes: Task 1.
  - §6.2 "where it went": Tasks 2 and 7.
  - §7.1's send-to-gate action and §7.2's exit sentence (both deferred from 4c): Tasks 8 and 12.
  - The B4 reversal against FR-1.5: R9 keeps the outage exception (Task 5), and the streak alert (Task 4) answers B4's warning.
- **Not in 4d:** docs 02, 03 and 06, and the rollout itself (§11, §12), are plan 4e.
