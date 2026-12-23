# Plan 5b: gate anti-spoofing — the gate's photo

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A gate camera sends its photo to the platform, the platform reads it with its own recognizer, and a card
tap is judged on that photo, never before it is ready.

**Architecture:** A new internal route takes one photo with the gate's own token, stores it as a recognition with
`origin = camera`, and hands the engine the same `GateEvent` an MQTT gate sends today. One pure function chooses the
vehicle and the plate by the gate's lane. An in-memory watch per gate keeps photos one at a time and sets taps aside
while a photo is being handled. The mock and Unity do not change.

**Tech Stack:** FastAPI, SQLModel, asyncpg, Alembic; `sp_schemas` (Pydantic); Next.js 15 and TanStack Query.

**Spec:** `docs/superpowers/specs/2026-12-23-gate-anti-spoofing-5-design.md` §5.1, §5.2, the rest of §5.8, and §9
items 1 to 4 and 6. Its §15 records the clarifications made while planning, and its Appendix C the recognizer's
times. Plan 5a is on `main` (`0285482`); its follow-ups document §4 lists what it left for 5b. Plan 5c (measuring,
docs, rollout) follows.

## Global Constraints

**Rules that must not break**
- **U3** and **FR-1.5** as in 5a: a clearly different vehicle is held; a failed model, comparison or photo never keeps
  a barrier down.
- **One vehicle never makes two sessions**, however often its photo is sent.
- **A wait never runs inside the MQTT handler.** Messages are handled one at a time for the whole lot.
- **A gate that sends no photos behaves exactly as today**, so the mock and Unity see no difference.
- **No secret in the repository, in logs or in chat.** `GATE_CAPTURE_SECRET` is empty in `.env.example`; tests use the
  made-up value in Task 5.
- Dashboard text is English and is given exactly in the tasks.

**Machine rules**
- Never run a bare `docker compose`. The projects `smartparkinglot` (live) and `smart-garden` are not touched.
- Work in this worktree only. No push and no merge without the user's word.
- Do not touch the branch or worktree `feat/ceiling-box`.
- Commands over two minutes run in the background; independent gates run side by side.

**Commits and gates**
- Every commit ends with `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`.
- `PY` below is `D:/SmartParkingLot/platform/.venv/Scripts/python.exe`. Gates run as
  `PY platform/check.py --only <gates>` from the worktree's root.
- After every task `PY platform/check.py --fast` passes; after Tasks 2 and 4 to 9 `--only db` passes too, and after
  Task 1 `--only unity`. A Unity run leaves `ProjectAuditorSettings.asset` modified: `git checkout` it.
- **`api.d.ts`** is regenerated in the task that changes an API model, or the `contract` gate fails. From
  `platform/backend`:
  ```
  PYTHONPATH=".;../shared/sp_schemas" POSTGRES_PASSWORD=ci MEDIA_DIR="$TEMP/spl-openapi-media" JWT_SECRET=ci-only-secret-value-at-least-32-characters-long D:/SmartParkingLot/platform/.venv/Scripts/python.exe -c "import json, pathlib, sys; from app.main import app; pathlib.Path(sys.argv[1]).write_text(json.dumps(app.openapi(), indent=2, sort_keys=True), encoding='utf-8')" "$TEMP/openapi.json"
  ```
  then from `platform/frontend`: `node node_modules/openapi-typescript/bin/cli.js "$TEMP/openapi.json" -o src/types/api.d.ts`.

## Decisions made while planning (also in the spec's §15)

1. **The recognizer was measured first, as §5.1 asks, and 5b goes on.** In its container, 100 pictures of 1920 × 1080
   one after another took 1.17 s at the median and 1.67 s at p95, under the 3 s stop. It handles one picture at a
   time: 2 at once took 2.7 s at p95, 3 took 4.3 s, 4 took 5.7 s. **So when all four gates take a photo in the same
   second, the last can pass the 5 s limit and is treated as a camera outage: the exit opens.** The limit stays 5 s
   and is an environment setting. Task 11 measures it again end to end.
2. **A car against a motorbike is always held** (the question 5a left open). The vehicle is now chosen by the lane, so
   the two classes differ only when a card enters by one lane and leaves by the other, which an honest driver cannot do.
3. **The same number twice in one picture is one plate.** Trucks and pickups carry their number painted on the body too.
   `several_plates` counts different numbers.
4. **A gate must be switched on to send photos** (`sends_images`). A photo from another gate is refused, because that
   gate's MQTT events still make sessions. A small script switches a gate on and off and prints its token.
5. **Photos of one gate are handled one at a time.** A node that sends the same photo again while the first is still
   being read waits for it and gets its answer.
6. **The body is read inside the watched block, after the token is checked.** So a tap also waits while the photo is
   still being uploaded, and a caller without a token is refused before its photo is read. An upload that takes over
   10 s is dropped, and no tap waits longer than 20 s in all.
7. **The same card tapped again while it waits is dropped.** Otherwise the second tap would find the session closed and
   raise an unknown-card alert.
8. **The photo's time is its arrival at the platform**, not the end of the reading, so the 60 s and 120 s windows of the
   tap keep their meaning.
9. **`subject_plate` counts through all plates of the picture** (each vehicle's in order, then those on no vehicle),
   because a plate chosen for a motorbike can be listed under the car behind it. `subject_vehicle` empty means "no
   vehicle was chosen"; migration `0009` fills in 0 for uploads already sent to a gate, so parked vehicles keep
   their comparison.
10. **A photo that was not analysed** has `model_set = "none"` and an empty analysis. It is kept for the guard and left
    out of every figure.
11. **A gate camera's photo cannot be sent to a gate again from the Recognition page**: that would overwrite the event
    id that makes repeats harmless.

## Review Focus

1. **A node on slow Wi-Fi gives up and sends the same photo again while the first is still being read** → one
   recognition, one session, the same answer twice (Task 5).
2. **A driver taps twice because the barrier is slow** → the vehicle leaves once and no unknown-card alert is raised
   (Task 6).
3. **A camera loses power in the middle of an upload** → that gate's taps are free again within the limits above, and
   other gates never wait (Tasks 5 and 6).
4. **Someone runs the site seed again after a camera was set up** → the gate still sends photos and keeps its zone
   (Task 7).
5. **An administrator changes another setting on the settings page** → `require_plate_on_vehicle` keeps its value (Task 1).

## Files

| New file | Job |
|---|---|
| `app/services/gate_subject.py` | pure: the zone, and which vehicle and plate a photo is about |
| `app/services/gate_taps.py` | in memory: photos in progress and taps set aside, per gate |
| `app/services/gate_capture.py` | one photo from bytes to the engine; the gate's token |
| `app/api/gate_captures.py` | the route: token, checks, body, status codes |
| `scripts/gate_camera.py` | switch a gate's photos on or off, print its token |
| `alembic/versions/0009_gate_photo.py` | the three columns and one unique index |

Paths are under `platform/backend/`. Everything else changes in place.

---

### Task 1: The contract — two plate issues and one setting

**Files:**
- Modify: `platform/shared/sp_schemas/sp_schemas/enums.py` (`PlateIssue`), `recognition.py` (`RecognitionSettings`),
  `platform/shared/schemas/gate_event.json`, `SplSchemas.generated.cs` under `sim/unity` and
  `platform/frontend/src/types/api.d.ts` (all three generated)
- Modify: `platform/frontend/src/lib/recognition.ts`, `src/lib/recognition-settings.ts`,
  `src/components/recognition-settings.tsx`
- Test: `platform/shared/sp_schemas/tests/test_gate_guard_contract.py`, `platform/frontend/tests/recognition.test.ts`,
  `tests/recognition-settings.test.ts`

**Interfaces (produces):**
- `PlateIssue.PLATE_NOT_ON_VEHICLE = "plate_not_on_vehicle"`, `PlateIssue.SEVERAL_PLATES = "several_plates"`, both after
  `PLATE_TILTED` and before `INFERENCE_FAILED`.
- `RecognitionSettings.require_plate_on_vehicle: bool = True`.
- `plateIssueLabel`: `Plate not on a vehicle`, `More than one plate`.
- `settingsBody(draft: Draft, switches: Switches)` with
  `type Switches = Pick<RecognitionSettings, "motorbike_similarity_hold" | "require_plate_on_vehicle">`; `Key` leaves
  out both.
- A checkbox in the group "Vehicle and image": `Require the plate to be on a vehicle`, with the note
  `At a gate, a plate held in the hand is then not accepted. Turn off only if the camera often misses the vehicle.`

- [ ] **Step 1: Write the failing tests.**
  ```python
  def test_the_plate_must_be_on_a_vehicle_by_default_and_for_a_stored_row_without_it():
      stored = RecognitionSettings().model_dump()
      del stored["require_plate_on_vehicle"]
      assert RecognitionSettings.model_validate(stored).require_plate_on_vehicle is True

  def test_the_two_gate_issues_come_before_inference_failed():
      assert [i.value for i in PlateIssue][-3:] == ["plate_not_on_vehicle", "several_plates", "inference_failed"]
  ```
  ```ts
  test("settingsBody keeps both switches when a number changes", () => {
    const switches = { motorbike_similarity_hold: true, require_plate_on_vehicle: false };
    const draft = { ...toDraft({ ...settings, ...switches }), plate_high: "0.97" };
    assert.deepEqual(settingsBody(draft, switches), { body: { ...settings, plate_high: 0.97, ...switches } });
  });
  ```
  In `recognition.test.ts`, both labels above.
- [ ] **Step 2: Run** `--only schemas-tests,frontend`. Expected: FAIL.
- [ ] **Step 3: Implement**, then regenerate: `PY -m sp_schemas.export_jsonschema platform/shared/schemas`,
  `PY sim/unity/tools/generate_csharp_dtos.py`, and `api.d.ts`.
- [ ] **Step 4: Run** `--fast` and `--only unity`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: the contract for a gate's photo, two plate issues and one setting`.

### Task 2: Migration 0009

**Files:**
- Create: `platform/backend/alembic/versions/0009_gate_photo.py`
- Modify: `app/models/recognition.py`, `tests/test_migration_matches_models.py` (`LATER_ADD_COLUMN_MIGRATIONS`)
- Test: `tests/test_db_gate_photo_migration.py`

**Interfaces (produces):** on `Recognition`:
- `origin: DetectionOrigin`, not null, server default `upload`, default `DetectionOrigin.UPLOAD`; non-native enum of
  length 32 as in `0007`.
- `subject_vehicle: int | None`, `subject_plate: int | None` (decision 9, said in the model's comments).
- The partial unique index `uq_recognitions_camera_event` on `sent_event_id` where `origin = 'camera'`, also declared in
  `__table_args__`.
- The comment over `sent_*` says that for a camera's photo they name the gate that took it and the event it made.

**Upgrade:** add the columns; set `subject_vehicle = 0` where `sent_event_id` is not null and
`jsonb_array_length(analysis->'vehicles') > 0`; add the index.
**Downgrade:** remove the two new issue values from `sessions.plate_in_issues`, `sessions.plate_out_issues` and
`detections.plate_issues` (the old code answers 500 on a value it does not know), then drop the index and the columns.
The docstring says that camera photos then look like uploads.

- [ ] **Step 1: Write the failing tests** (`db`, in the style of `test_db_gate_guard_migration.py`, head restored in a
  `finally`):
  - `test_migration_0009_round_trip`: the three columns and the index go on a downgrade to `0008` and return.
  - `test_an_upload_already_sent_keeps_its_vehicle`: at `0008`, one row sent with a vehicle, one sent with none, one never
    sent; after the upgrade `subject_vehicle` is `0`, NULL, NULL and `origin` is `upload` for all.
  - `test_downgrade_leaves_no_issue_the_old_code_cannot_read`: a session with
    `plate_in_issues = ["plate_blurry", "several_plates"]` and `plate_out_issues = ["plate_not_on_vehicle"]`, and a
    detection with the same, end as `["plate_blurry"]` and `[]`; a row with NULL issues stays NULL.
  - `test_one_event_makes_one_camera_photo`: two camera rows with one `sent_event_id` raise `IntegrityError`; two uploads
    with one do not.
- [ ] **Step 2: Run** `--only db`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `--fast` and `--only db`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: migration 0009, where a photo came from and what it is about`.

### Task 3: Which vehicle, and which plate

**Files:**
- Create: `platform/backend/app/services/gate_subject.py`
- Test: `tests/test_gate_subject.py`

**Interfaces (produces):**
```python
Zone = tuple[float, float, float, float]          # x0, y0, x1, y1 as fractions of the picture

@dataclass(frozen=True)
class GateSubject:
    vehicle: int | None                           # index into analysis.vehicles
    plate: int | None                             # index into all_plates(analysis)
    issues: tuple[PlateIssue, ...] = ()           # PLATE_NOT_ON_VEHICLE and SEVERAL_PLATES only, in enum order

def capture_zone(config: dict | None) -> Zone | None
def all_plates(analysis: AnalyzeResult) -> list[PlateAnalysis]     # each vehicle's in order, then the standalone ones
def gate_subject(analysis: AnalyzeResult, lane_class: VehicleClass | None, zone: Zone | None) -> GateSubject
```
`capture_zone` reads `config["capture_zone"]`: four numbers from 0 to 1 with `x0 < x1` and `y0 < y1`; anything else is
None with one warning in the log. Booleans are not numbers.

**`gate_subject`, in this order:**
1. The candidates are the plates whose centre is in the zone (all plates without one). With none: the first vehicle of
   the lane's class, no plate, no issue (`plate_issues_from` adds `no_plate` later).
2. The numbers are the different `norm` values among the candidates that pass `is_valid_plate`.
3. Two numbers or more: the plate is the valid candidate with the largest `width_px`, with `SEVERAL_PLATES`.
4. Otherwise the pool is the candidates with a valid number, or all candidates when none is valid. From the pool, a plate
   that is on a vehicle of the lane's class comes first, then the highest `det_conf`.
5. The vehicle is the first one of the lane's class whose box, grown by 10 % (5 % of its width and height on each side),
   holds the whole plate, as `owner_of` in `recognizer/spl_recognizer/pipeline.py`. None: `PLATE_NOT_ON_VEHICLE`.

"Of the lane's class" is every vehicle when `lane_class` is None.

- [ ] **Step 1: Write the failing tests.** The picture is 1280 × 720. `CAR` has the box (100, 100, 700, 600); `BIKE`, a
  motorbike, (300, 300, 500, 650). Plates, as box / number / `width_px` / `det_conf`: `P1` (350, 500, 450, 540) /
  `51K12345` / 100 / 0.9; `P2` (900, 400, 1000, 440) / `59X112345` / 60 / 0.9; `P3` (200, 500, 300, 540) / `ABC` / 100 /
  0.95; `P4` (500, 500, 600, 540) / `30A55501` / 120 / 0.9. `vehicles` is written `CAR[P1]`, standalone plates after `+`.

  `test_gate_subject_rows`:

  | id | picture | lane | zone | vehicle | plate | issues |
  |---|---|---|---|---|---|---|
  | one-plate-on-the-car | `CAR[P1]` | car | — | 0 | 0 | — |
  | bike-in-front-of-a-car | `CAR[P1], BIKE[]` | motorbike | — | 1 | 0 | — |
  | same-picture-at-the-car-lane | `CAR[P1], BIKE[]` | car | — | 0 | 0 | — |
  | a-lane-without-a-class | `BIKE[P1]` | None | — | 0 | 0 | — |
  | plate-on-the-other-class | `BIKE[P1]` | car | — | None | 0 | not on vehicle |
  | a-bare-plate | `+ P2` | car | — | None | 0 | not on vehicle |
  | a-plate-beside-the-car | `CAR[] + P2` | car | — | None | 0 | not on vehicle |
  | at-the-edge-of-the-grown-box | `CAR[] +` P1 at x 70 to 170 | car | — | 0 | 0 | — |
  | past-the-edge-of-the-grown-box | `CAR[] +` P1 at x 69 to 169 | car | — | None | 0 | not on vehicle |
  | no-plate | `BIKE[], CAR[]` | car | — | 1 | None | — |
  | no-plate-and-no-such-class | `BIKE[]` | car | — | None | None | — |
  | two-numbers-the-car-wider | `CAR[P1] + P2` | car | — | 0 | 0 | several |
  | two-numbers-the-bare-one-wider | `CAR[P1] +` P2 with width 140 | car | — | None | 1 | not on vehicle, several |
  | two-numbers-on-one-car | `CAR[P1, P4]` | car | — | 0 | 1 | several |
  | the-number-painted-on-the-body-too | `CAR[P1,` P4 reading `51K12345` with `det_conf` 0.95`]` | car | — | 0 | 1 | — |
  | the-same-number-held-beside-it | `CAR[`P1 with `det_conf` 0.6`] +` P2 reading `51K12345` | car | — | 0 | 0 | — |
  | a-sticker-does-not-count | `CAR[P3,` P1 with `det_conf` 0.6`]` | car | — | 0 | 1 | — |
  | only-an-unreadable-plate | `CAR[P3]` | car | — | 0 | 0 | — |
  | the-zone-leaves-out-the-next-vehicle | `CAR[P1] + P2` | car | (0, 0, 0.6, 1) | 0 | 0 | — |
  | no-plate-in-the-zone | `CAR[P1]` | car | (0.8, 0, 1, 1) | 0 | None | — |

  `test_capture_zone`: `{"capture_zone": [0.2, 0.3, 0.8, 1]}` gives `(0.2, 0.3, 0.8, 1.0)`; None for a None config, no key,
  `"x"`, three numbers, `[0.8, 0, 0.2, 1]`, `[0, 0, 1.2, 1]`, `[True, 0, 1, 1]` and `[0, 0, float("nan"), 1]`.
- [ ] **Step 2: Run** `--only backend-tests`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `--fast`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: a gate photo is about the vehicle in its lane and the plate on it`.

### Task 4: Uploads sent to a gate, and comparing the chosen vehicles

**Files:**
- Modify: `app/services/send_to_gate.py`, `recognition_store.py`, `recognition_rules.py` (`compare_vehicles`,
  `compare_attributes`), `session_engine.py` (`_appearance`), `app/api/v1/recognitions.py` (the call of `send`)
- Test: `tests/test_db_send_to_gate.py`, `tests/test_vehicle_comparison.py`, `tests/test_db_exit_decision.py`
  (`add_recognition` gains `subject_vehicle: int | None = 0`)

**Interfaces:**
- Consumes: `gate_subject`, `capture_zone`, `all_plates` (Task 3); `session_rules.lane_class`.
- `send_to_gate.gate_event_from(row: Recognition, analysis: AnalyzeResult | None, s, gate: Node, direction: Direction,
  now: datetime, *, event_id: UUID, sim: bool) -> GateEvent`, for both callers. It writes `row.subject_vehicle` and
  `row.subject_plate`. `plate_issues` is `plate_issues_from(...)` with the subject's issues added, in enum order, and
  without `plate_not_on_vehicle` when `s.require_plate_on_vehicle` is false; the vehicle then stays empty and is not
  compared. `analysis=None` means the recognizer did not answer: `plate_issues == [INFERENCE_FAILED]`, no plate, no
  vehicle, both subjects NULL.
- `send_to_gate.send(..., gate: Node, ...)` in place of `gate_id: str`.
- In `recognition_store`:
  - `NOT_ANALYSED = "none"`;
  - `gate_choice(row, analysis) -> tuple[VehicleAnalysis | None, list[float] | None]`: the vehicle at
    `row.subject_vehicle` with its own vector, or `(None, None)`;
  - `subjects_of(row, analysis) -> tuple[VehicleAnalysis | None, PlateAnalysis | None]`: a camera's photo by its stored
    subjects, an upload by `main_subjects`;
  - `main_fields(result, subjects=None)`: `subjects` defaults to `main_subjects(result)`.
- `_appearance` compares `gate_choice` of both rows. An index that no longer fits is a bad photo, as any other error there.
- **Decision 2:** `compare_vehicles` and `compare_attributes` return `MISMATCH` whenever the two classes differ, whatever
  the similarity, the views or the colours. The reasons do not change. A missing colour or type still gives `UNKNOWN` in
  `compare_attributes`.

- [ ] **Step 1: Write the failing tests.**
  - `test_vehicle_comparison.py`: new rows `V()` against `M()` at similarity 0.95 → mismatch; `V()` against
    `M(view=REAR)` → mismatch; without vectors → mismatch. `(SEDAN, WHITE, SCOOTER, WHITE)` becomes mismatch in
    `test_a_class_disagreement_is_told_from_the_types_without_photos` and joins the attribute rows; `(SEDAN, None, SCOOTER,
    WHITE)` stays unknown.
  - `test_db_exit_decision.py`:
    - `test_db_the_chosen_vehicle_is_compared`: the entry's picture has a black SUV first and the white sedan second with
      `subject_vehicle=1` and its own vector; the exit shows the white sedan → closed, `match`.
    - `test_db_a_photo_with_no_chosen_vehicle_is_not_compared`: `subject_vehicle=None` → closed, `unknown`,
      `appearance_reasons == ["No vehicle was found in one of the photos."]`.
    - `test_db_a_car_on_a_motorbikes_card_is_held`: in by `gate-moto-in`, out by `gate-car-out`, one plate, both white,
      similarity 0.95 → open, held for `appearance_mismatch`, first reason `One is a motorbike, the other a car.`
  - `test_db_send_to_gate.py`:
    - `test_an_upload_is_judged_on_the_lanes_vehicle`: a car with the plate and a motorbike in front, sent to
      `gate-moto-in` → the row has `subject_vehicle == 1`, `subject_plate == 0`; the session has the motorbike's colour
      and a readable plate.
    - `test_a_plate_beside_the_car_is_not_accepted`: → `plate_in_readable is False`,
      `plate_in_issues == ["plate_not_on_vehicle"]`; after saving `require_plate_on_vehicle=False` the same upload gives
      `True` and `[]`.
    - `test_two_plates_hold_the_exit`: a plate in, then the same car beside a second, narrower plate out → held for
      `plate_unreadable`, `plate_out_issues == ["several_plates"]`.
- [ ] **Step 2: Run** `--only backend-tests,db`. Expected: FAIL.
- [ ] **Step 3: Implement.** Existing tests that send a standalone plate now see `plate_not_on_vehicle`; change them to a
  plate on a vehicle unless the standalone plate is what they test.
- [ ] **Step 4: Run** `--fast` and `--only db`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: the vehicle chosen by the lane is judged and compared`.

### Task 5: The route a gate sends its photo to

**Files:**
- Create: `app/services/gate_taps.py`, `app/services/gate_capture.py`, `app/api/gate_captures.py`
- Modify: `app/config.py`, `platform/.env.example`, `app/main.py` (the router), `app/services/recognizer_client.py`,
  `recognition_images.py`, `send_to_gate.py` (`simulator_driving`), `session_rules.py`, `ingestor.py` (`_on_gate_event`),
  `app/api/v1/recognitions.py` (uses `discard`), `tests/conftest.py`,
  `tests/test_db_recognitions_api.py` (`stub_analyze` accepts `timeout_s`)
- Test: `tests/test_gate_token.py`, `tests/test_db_gate_capture.py`

**Interfaces (produces):**
- `Settings.gate_capture_secret: str | None = None`, with `sim_control_token`'s validator (blank is unset, under 32
  characters is refused, the message names `GATE_CAPTURE_SECRET`); `gate_analysis_timeout_s: float = 5.0`;
  `exit_capture_grace_s: float = 5.0`.
- `.env.example`, after `SIM_CONTROL_TOKEN`:
  ```
  # The secret behind the gate cameras' tokens. Each gate's token is made from it and the gate's id:
  # python -m scripts.gate_camera token <gate>. Generate one with: openssl rand -hex 32
  # Leave it empty until a gate has a camera; the route then answers 404.
  GATE_CAPTURE_SECRET=
  ```
- `gate_taps.capturing(gate_id: str)`, an async context manager: a photo of this gate is being handled. Blocks of one gate
  run one at a time; every block counts as in progress from the moment it is entered, also while it waits its turn.
- `gate_taps.stop()`, async: forgets every gate. `fresh_db` calls it after each test.
- `gate_capture.gate_token(gate_id: str) -> str | None`: hex HMAC-SHA256 of the gate id under the secret; None without one.
- `gate_capture.take(session, *, gate: Node, direction: Direction, data: bytes, event_id: UUID, sim: bool,
  now: datetime) -> int | None`: the session id. Raises `UploadRejected` or `EventIdTaken`.
- `recognizer_client.analyze(jpeg, filename, timeout_s: float | None = None)`; None is `recognizer_timeout_s`, and the
  message states the limit used.
- `recognition_images.discard(ref: str, media_dir: Path) -> None`, today's `_unlink` of the recognitions route.
- `session_rules.sends_images(config: dict | None) -> bool`: true only for the JSON value `true`.
- `simulator_driving` leaves out detections with a `recognition_id`.

**The route** `POST /api/internal/gates/{gate_id}/captures`, `include_in_schema=False`, answers 200
`{"event_id": …, "session_id": int | null}`. In this order:

| Case | Answer |
|---|---|
| no secret set | 404 `Not Found` |
| not this gate's token, compared with `hmac.compare_digest` | 401 `Invalid gate token`, `WWW-Authenticate: Bearer` |
| no such gate, not a gate, or retired | 404 `Gate not found` |
| `sends_images` is not on | 409 `This gate is not set up to send photos` |
| no direction in its config | 422 `The gate has no direction configured` |
| a simulator drives it | 409 `Stop the simulation before this gate sends photos` |
| the body takes over `BODY_LIMIT_S = 10.0` | 408 `The photo took too long to arrive` |
| no `image`, or an `event_id` that is not a UUID | 422 `Send one image and an event_id` |
| the `event_id` was used at another gate | 409 `This event_id was used at another gate` |
| not a picture, or too large | what `prepare` says (413, 415, 422) |

The form's fields are `image`, `event_id` and `sim` (`true` or `false`, false when left out).
The route takes the `Request`, not `File(...)`, so nothing of the body is read before the first six rows pass. Arrival time
is taken on entering `capturing`; the body is read inside it with `request.form(max_files=1, max_fields=4)` under
`asyncio.wait_for`.

**No database transaction is open during a slow step.** The route commits before it reads the body, and `take` commits
before `analyze`. (A rollback would expire the loaded gate; a commit does not, because of `expire_on_commit=False`.)

**`take`, in this order:** a camera row with this `event_id` answers with its `sent_session_id` → `prepare` and `store` →
`analyze` with `gate_analysis_timeout_s`; `RecognizerUnavailable` or `UploadRejected` there means not analysed → add the row (`origin=CAMERA`, no uploader,
`model_set` or `NOT_ANALYSED`, `sent_gate_id`, `sent_direction`, `sent_event_id`), build the event with
`gate_event_from`, fill `main_fields` from `subjects_of` → `ingestor.availability_snapshot` and
`session_engine.on_gate_event(origin=CAMERA, recognition_id=row.id)`, whose first commit stores the row with the
detection → set `sent_session_id` and commit. A failure from `store` up to and including the engine discards the file; the
last step is outside that, because the row is stored by then. An analysis that failed is
stored as an `AnalyzeResult` with the photo's size, no vehicles, no plates and `working_scale=1.0`.
One log line per photo, `gate photo`, with `gate_id`, `event_id`, `analysed`, `analysis_ms` and `total_ms`.

**MQTT:** `_on_gate_event` drops an event from a gate whose node has `sends_images`, with the warning
`gate event dropped, this gate sends photos`.

- [ ] **Step 1: Write the failing tests.** `SECRET = "test-only-gate-capture-secret-0123456789"`.
  - `test_gate_token.py`: the token of `gate-car-in` is
    `bee9e4ad741d68ed3e3e6d730d50f7c8a2fef084dea6e16810a90dc28734b969`; another gate's differs; no secret gives None; a
    31-character secret is refused by `Settings`.
  - `test_db_gate_capture.py`, with the four lanes switched on and `availability_snapshot` patched to `ROOMY`:
    - one test per row of the table above. For the wrong token and for another gate's token, the recognizer stub was
      never called and no file was stored. For the slow body, `BODY_LIMIT_S` is 0.1 and the body is a generator that stops
      sending; a good photo right after it is accepted (Review Focus 3).
    - `test_a_photo_at_an_entry_makes_a_session`: the answer names the PENDING session, whose plate is `51K12345`; the
      recognition has `origin` camera, no uploader and the gate's id; the detection has `recognition_id`, `origin`
      camera, and `ts` equal to the recognition's `created_at`.
    - `test_a_photo_at_an_exit_answers_no_session`, and the tap after it closes the session with the photo's plate.
    - `test_the_same_event_id_again_changes_nothing`: the same answer, one recognition, one session, one analysis.
    - `test_the_same_photo_sent_again_while_it_is_read`: two posts with `asyncio.gather` and a recognizer stub that waits on an
      event → both answers equal, one recognition, one session, one analysis (Review Focus 1).
    - `test_two_photos_of_two_vehicles_are_two_sessions`: different event ids.
    - `test_the_recognizer_does_not_answer`: 200; `model_set == "none"`; `plate_in_issues == ["inference_failed"]`; the file
      is there. At an exit the tap opens the barrier with one `exit_camera_outage` alert. The stub saw `timeout_s == 5.0`.
    - `test_a_test_client_does_not_lock_itself_out`: two photos with `sim=true` in a row are both accepted.
    - `test_a_failed_engine_leaves_no_file_and_no_row`.
    - `test_mqtt_events_of_a_photo_gate_are_dropped`: `ingestor.handle` makes no session there, and one at a gate without
      the flag.
- [ ] **Step 2: Run** `--only backend-tests,db`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `--fast` and `--only db`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: a gate camera sends its photo to the platform`.

### Task 6: The tap waits for the photo

**Files:**
- Modify: `app/services/gate_taps.py`, `ingestor.py` (`_on_card_event`), `session_engine.py`, `app/main.py` (shutdown)
- Test: `tests/test_gate_taps.py`, `tests/test_db_tap_waits.py`

**Interfaces:**
- `gate_taps.waiting(gate_id: str) -> bool`: a photo is in progress there, or an earlier tap still waits or is being handled.
- `gate_taps.set_aside(ev: CardEvent, handle: Callable[[CardEvent], Awaitable[None]], *, grace_s: float = 0.0) -> None`:
  handles the tap in the background, in the order the gate's taps came. It waits up to `grace_s` from the tap's arrival for
  a photo to start, then until no photo is in progress, and never longer than `TAP_WAIT_MAX_S = 20.0` in all. A tap whose
  card already waits at that gate is dropped with a log line. An error in `handle` is logged and the next tap goes on.
- `gate_taps.stop()` also cancels the waiting taps. The lifespan calls it right after `mqtt.stop()`.
- `session_engine.capture_expected(session, ev: CardEvent) -> bool`: an exit tap at a gate with `sends_images`, with no
  unlinked exit capture (`_latest_exit_detection`) and no open `exit_camera_outage` alert there.
- `_on_card_event`, after `seen_before`, in this order, so a photo that ends in between is never missed:
  1. `waiting(gate)` → `set_aside(ev, handle)`;
  2. else `capture_expected` → `set_aside(ev, handle, grace_s=settings.exit_capture_grace_s)`;
  3. else as today.

  `handle` opens its own `WorkerSessionLocal` and takes a fresh `availability_snapshot`.

- [ ] **Step 1: Write the failing tests.**
  - `test_gate_taps.py` (no database; waits of 0.05 to 0.2 s): a tap waits for the photo in progress; with a grace and no
    photo it is handled after the grace; a photo that starts within the grace is waited for to its end; the same card twice
    is handled once; two cards keep their order; another gate's `waiting` is False; with `TAP_WAIT_MAX_S` at 0.1 a photo that
    never ends does not hold the tap; an error in one tap does not stop the next; after `stop()` nothing is handled.
  - `test_db_tap_waits.py`, taps through `ingestor.handle`, photos through the route, `bus.seen_before` patched to False,
    the grace at 0.3 s; each test waits with `while gate_taps.waiting(gate): await asyncio.sleep(0.01)`:
    - `test_a_tap_during_the_reading_is_judged_on_the_photo`: the exit's photo shows another plate → held for
      `plate_mismatch`, `exit_capture_missing is False`.
    - `test_a_tap_just_before_the_photo_is_judged_on_it`: the same, with the photo posted 0.1 s after the tap.
    - `test_a_tap_after_the_photo_does_not_wait`: the session is closed when `handle` returns.
    - `test_a_dead_camera_costs_one_wait`: the first tap waits, opens and raises one outage alert; the second vehicle's tap is
      done when `handle` returns.
    - `test_an_entry_tap_during_the_reading_gets_the_plate`: the OPEN session has the photo's plate, and there is one session.
    - `test_a_driver_who_taps_twice_leaves_once`: one `session_closed` event and no `unknown_card` alert (Review Focus 2).
    - `test_a_gate_without_photos_never_waits`: with a photo in progress at `gate-car-out`, a tap at `gate-moto-out` is done
      when `handle` returns (Review Focus 3).
- [ ] **Step 2: Run** `--only backend-tests,db`. Expected: FAIL.
- [ ] **Step 3: Implement.** One worker task per gate that has taps, ended when its queue is empty.
- [ ] **Step 4: Run** `--fast` and `--only db`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: a card tap waits for the photo of its vehicle`.

### Task 7: Switching a gate's camera on

**Files:**
- Create: `platform/backend/scripts/gate_camera.py`
- Test: `tests/test_db_gate_camera_script.py`

**Interfaces:** `main(argv: list[str]) -> int`, 0 when done and 2 with one plain line when refused:
- `on <gate> [--zone X0 Y0 X1 Y1]`: `sends_images = true`, and `capture_zone` as given, or removed for the whole picture.
  Prints `<gate> now sends photos. Its MQTT gate events are dropped from now on. Stop the simulation first if it drives this gate.`
- `off <gate>`: `sends_images = false`; the zone stays.
- `token <gate>`: prints the gate's token alone on one line.

Refused: an unknown, retired or non-gate node; `on` for a gate with no direction; a zone `capture_zone` does not accept;
`token` with no `GATE_CAPTURE_SECRET`. Other keys of the node's config are kept. The docstring shows the call through
`docker compose exec backend`, as `create_user.py` does.

- [ ] **Step 1: Write the failing tests** (`db`): `on` with a zone, then `on` without, then `off`, with the exact config after
  each and `direction` and `accepts` untouched; every refusal gives 2 and changes nothing; the token equals `gate_token`;
  `test_seeding_the_site_again_keeps_the_camera`: after `on` with a zone and `seed_site`, both keys are still there (Review
  Focus 4).
- [ ] **Step 2: Run** `--only db`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `--fast` and `--only db`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: a script switches a gate's camera on and prints its token`.

### Task 8: Photos kept while the vehicle is inside, and the training export

**Files:**
- Modify: `app/services/recognition_retention.py`, `scripts/export_recognitions.py`
- Test: `tests/test_db_recognition_retention.py`

**Interfaces:** `sweep_unlabelled` leaves out a recognition that a detection of an OPEN session names (NOT EXISTS on
`detections` joined to `sessions`). The export crops the subjects of `subjects_of(row, analysis)`, and its `source` column is
`row.origin.value`; the constant `SOURCE` goes.

- [ ] **Step 1: Write the failing tests.**
  - `test_the_photo_of_a_vehicle_still_inside_is_kept`: a row 31 days old named by the entry detection of an OPEN session
    stays with its file; after the session is CLOSED the next sweep removes both. An old upload with no detection goes the
    first time.
  - `test_the_export_takes_the_vehicle_the_gate_chose`: a labelled camera row with `subject_vehicle=1` and a plate listed
    under vehicle 0 → the crop has the size of the second vehicle's box and the `source` columns say `camera`.
- [ ] **Step 2: Run** `--only db`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `--fast` and `--only db`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: a parked vehicle keeps its entry photo`.

### Task 9: Uploads and gate photos kept apart in the API

**Files:**
- Modify: `platform/shared/sp_schemas/sp_schemas/recognition.py`, `app/api/v1/recognitions.py`,
  `app/services/recognition_store.py` (`to_out`, `to_summary`), `recognition_stats.py` (`outcomes`),
  `recognition_rules.py` (`compare_results`, `plate_field`), `app/services/gate_check_stats.py` (a comment),
  `platform/frontend/src/types/api.d.ts`
- Test: `tests/test_db_recognitions_api.py`, `tests/test_db_recognition_stats.py`, `tests/test_recognition_stats.py`

**Interfaces (produces):**
- `RecognitionSummary` and `RecognitionOut` gain `origin: DetectionOrigin` and `gate_id: str | None` (the gate that took the
  photo; None for an upload, also one sent to a gate). `RecognitionOut` gains `subject_vehicle: int | None` and
  `subject_plate: int | None`, both None for an upload.
- `GET /recognitions` and `GET /recognitions/stats` gain `origin: DetectionOrigin = upload`. The list of model sets follows it.
  Rows with `model_set = "none"` are in the list and in no statistic and no model set.
- `_measured_for_row` measures against rows of the same origin.
- `recognition_stats.outcomes(analysis, label, s, subjects=None)` and `recognition_rules.compare_results(..., s, *,
  subjects_a=None, subjects_b=None)`: None is `main_subjects`. The callers pass `subjects_of`; the vector for a camera row is
  its chosen vehicle's.
- `recognition_rules.plate_field(plate: PlateAnalysis | None, s) -> FieldResult`, used by `to_summary` for the subject's plate.
- `POST /recognitions/{id}/send-to-gate` on a camera row: 409 `A gate camera's photo cannot be sent to a gate`.

- [ ] **Step 1: Write the failing tests.**
  - `test_the_list_shows_uploads_unless_asked`: one of each origin; the default list has the upload, `?origin=camera` the
    gate's photo with its `gate_id`; an upload that was sent to a gate has `gate_id` null and null subjects.
  - `test_statistics_never_mix_the_origins`: a wrong camera label changes nothing in the uploads' figures or their model sets.
  - `test_a_photo_that_was_not_analysed_is_in_no_statistic`: labelled, with `model_set` `none`, and counted nowhere.
  - `test_a_gate_photo_is_measured_on_the_vehicle_the_gate_chose`: vehicle 1 was chosen and labelled right → correct.
  - `test_the_summary_shows_the_plate_the_gate_chose`.
  - `test_a_gate_photo_cannot_be_sent_to_a_gate`: 409, and `sent_event_id` is unchanged.
- [ ] **Step 2: Run** `--only backend-tests,db`. Expected: FAIL.
- [ ] **Step 3: Implement**, then regenerate `api.d.ts`.
- [ ] **Step 4: Run** `--fast` and `--only db`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: gate photos and uploads are listed and measured apart`.

### Task 10: The dashboard

**Files:**
- Modify: `platform/frontend/src/lib/recognition.ts`, `src/components/recognition/history.tsx`, `result-view.tsx`,
  `label-form.tsx`, `evaluate-view.tsx`, `src/app/admin/review/page.tsx`, `src/components/session-sheet.tsx`
- Test: `platform/frontend/tests/recognition.test.ts`

**Interfaces:**
- `subjectOf(out: RecognitionOut): { position: number | null; vehicle: VehicleAnalysis | null; plate: PlateAnalysis | null }`:
  for a camera's photo by `subject_vehicle` and `subject_plate` (which counts through every vehicle's plates, then the
  standalone ones); for an upload the first vehicle and its judged plate, else the first standalone plate.
- `gateNote(out: RecognitionOut): string | null`, null for an upload:
  - `gate-car-out. Not analysed: the recognizer did not answer in time.` (`model_set` is `none`)
  - `gate-car-out. Judged on vehicle 2 and plate 51K-123.45.`
  - `gate-car-out. Judged on vehicle 2; no plate was found.`
  - `gate-car-out. Judged on plate 51K-123.45, which is not on a vehicle of this lane.`
  - `gate-car-out. No plate and no vehicle of this lane were found.`
- History: a first select, `Photos from`, with `Uploads` (the default) and `Gate cameras`. For gate cameras the table has a
  column `Gate` after `Time`, and a photo that was not analysed shows the badge `not analysed` under Level.
- Result view: starts at `subjectOf(out).position ?? 0`, shows `gateNote` under the title, and hides `SendToGate` for a
  camera's photo. The label form starts from `subjectOf(out)`.
- Evaluate: the same select in Filters. The amber note is for uploads only; for gate cameras it says
  `These figures come from photos taken by the gate cameras.` The model set is cleared when the origin changes.
- The guard sees the whole photo: the review page and the session sheet use `image ?? crop` instead of `crop ?? image`.

- [ ] **Step 1: Write the failing tests:** `subjectOf` for an upload with a vehicle, an upload with only a standalone plate, a
  camera photo whose plate is listed under another vehicle (position 1, the plate of vehicle 0), and one with no vehicle; every
  line of `gateNote`.
- [ ] **Step 2: Run** `--only frontend`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `--fast`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: gate photos on the recognition page and in the review queue`.

### Task 11: Acceptance on a throwaway stack

**Files:**
- Create: `docs/superpowers/plans/2026-12-23-gate-anti-spoofing-5b-followups.md`

- [ ] **Step 1: Run every gate** with `PY platform/check.py` in the background. Expected: all pass. If Docker Desktop is off,
  ask the user before starting it: it also starts the two live stacks.
- [ ] **Step 2: Start a throwaway stack** with its own project name (`spl-5b`), its own ports, an absolute `-f` and a
  `GATE_CAPTURE_SECRET` made for it. The recognizer's code does not change in 5b, so it runs the image the live stack
  has, with `D:/SmartParkingLot/platform/recognizer/models` mounted read-only. Confirm with `docker compose ls` that
  `smartparkinglot` and `smart-garden` are as they were. Switch the four gates on with `scripts.gate_camera`.
- [ ] **Step 3: Photos as a gate**, from a small client in the scratch folder (HTTP for the photo, MQTT for the tap), each step
  with its session's state:
  1. the same car in and out → leaves, verdict `match`;
  2. another car whose entry plate was typed to match → held, `Vehicle looks different`;
  3. a bare plate → held, `Plate not on a vehicle`; a photo with two plates → held, `More than one plate`;
  4. a tap sent 0.2 s after the photo's upload began → judged on the photo;
  5. a tap with no photo → opens after 5 s with one outage alert; the next opens at once;
  6. the same photo sent twice at once → one session;
  7. the recognizer stopped → the exit opens and is flagged, and the photo is in the history as `not analysed`.
- [ ] **Step 4: Time it.** 50 vehicles in and out, one after another, which gives 100 photos: from the start of the upload to
  the barrier command on `spl/v1/gate/<gate>/cmd`, median and p95, against NFR-2's 1.5 s. The `gate photo` log lines give
  the recognizer's share. **A p95 of `analysis_ms` above 3 s stops the merge**; missing 1.5 s is reported only. Then ten
  rounds with all four gates at once: how many photos were not analysed in time.
- [ ] **Step 5: The mock for 10 minutes** with every gate switched off again: no error in the backend's log and no tap that
  waited.
- [ ] **Step 6: The browser**, in both themes: the held panel with the two new reasons, the review queue with whole photos,
  the history with `Gate cameras`, a gate photo's result, Evaluate with both choices, the new checkbox. Screenshots go to the
  user, not into git.
- [ ] **Step 7: Write the follow-ups document**: what was run with its numbers, what was not run and why, the rollback (switch
  the gates off, release every held vehicle, downgrade to `0008`), and what 5c needs.
- [ ] **Step 8: Remove the throwaway stack** and its volumes by its project name. Commit
  `docs: plan 5b's acceptance and follow-ups`.

The merge and the live rollout are the user's to decide. On the live system nothing changes until a gate is switched on.
