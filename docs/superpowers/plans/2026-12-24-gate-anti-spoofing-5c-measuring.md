# Plan 5c: gate anti-spoofing — two holes, the measuring tool, the documents

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close the two holes 5b left before a real camera, measure how often the vehicle check is wrong with a tool
that runs the shipped rules, and make the documents describe what 5a and 5b built.

**Architecture:** Both holes are closed in `session_engine`, with one new pure rule in `session_rules`; the waiting
queue of 5b (`gate_taps`) is reused as it is. The tool lives in `ml/`: one module makes lists of photo pairs, another
runs the recognizer and the backend's own rule functions on them and writes a dated report. No migration.

**Tech Stack:** FastAPI, SQLModel, asyncpg; `sp_schemas` (Pydantic); ONNX Runtime on the CPU; Markdown.

**Spec:** `docs/superpowers/specs/2026-12-23-gate-anti-spoofing-5-design.md` §7.2 to §7.4, §9 item 7, §10 and §11. Its
§16 records what was decided while planning 5c. Plans 5a (`0285482`) and 5b (`f0519be`) are on `main`; 5b's follow-ups
document, §4 to §7, lists what they left.

## Global Constraints

**Rules that must not break**
- **R9 as the user changed it on 2026-12-24.** A missing exit photo opens the barrier, flagged, with an outage alert,
  **except while another vehicle is held at that gate and no guard has answered for it**: then the barrier stays closed
  and the guard is told. Once the guard has answered, the old rule is back.
- **An entry waits for its photo, at most 5 s** (the user, 2026-12-24), and then opens. A dead camera makes one vehicle
  wait, not every one. An entry is never refused because of a photo (**FR-1.5**).
- **A gate that sends no photos behaves as today** at the entry. The R9 change holds at every exit.
- **A wait never runs inside the MQTT handler.**
- **The tool runs the shipped rules, never a copy of them.** It changes no threshold: it reports, and an admin decides.
- **Photos never enter git**, nor do lists of them: they hold plates and faces. Only the reports are committed, and a
  report names no photo and no plate.
- **Figures from public photos are never presented as figures from a gate.**
- No secret in the repository, in logs or in chat.

**Machine rules**
- Never run a bare `docker compose`. The projects `smartparkinglot` (live) and `smart-garden` are not touched, not even
  with a harmless command.
- Work in this worktree only. No push and no merge without the user's word. Do not touch `feat/ceiling-box`.
- Commands over two minutes run in the background; independent gates run side by side.
- Downloaded photos are untrusted data: Python that reads `ml/data` runs with `-I`.

**Commits and gates**
- Every commit ends with `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`.
- `PY` is `D:/SmartParkingLot/platform/.venv/Scripts/python.exe`. Gates run as `PY platform/check.py --only <gates>` from
  the worktree's root. After every task `PY platform/check.py --fast` passes; after Tasks 1 to 3 `--only db` too.
- **The `ml` gate skips itself in a worktree.** `MLPY` is `D:/SmartParkingLot/ml/.venv/Scripts/python.exe`. Its packages
  point at the main checkout, so the worktree's come first. Tests, from the worktree's root:
  ```
  PYTHONPATH="ml;platform/recognizer;platform/shared/sp_schemas" D:/SmartParkingLot/ml/.venv/Scripts/python.exe -m pytest -p no:cacheprovider -q ml/tests/test_gate_pairs.py
  ```
  (It needs about a minute before the first test runs.)
  A module of the worktree in isolated mode (`-I` ignores `PYTHONPATH`), here called `MLRUN <module> <arguments>`:
  ```
  D:/SmartParkingLot/ml/.venv/Scripts/python.exe -I -c "import runpy, sys; W = 'D:/SmartParkingLot/.claude/worktrees/magical-lewin-54f74e/'; sys.path[:0] = [W + p for p in ('ml', 'platform/recognizer', 'platform/shared/sp_schemas')]; sys.argv = sys.argv[1:]; runpy.run_module(sys.argv[0], run_name='__main__')" <module> <arguments>
  ```
- **`api.d.ts`** is regenerated in the tasks that add an enum value (1 and 3), with the two commands in plan 5b's Global
  Constraints, or the `contract` gate fails.

## Decisions made while planning (also in the spec's §16)

1. **The second card is refused, not held.** Holding its session would punish the owner of that card, whose vehicle is
   still parked. The tap changes nothing on that session; the driver taps again once the guard has answered.
2. **"Answered" is `exit_verdict`.** A release or a force-close ends the hold. "Wrong vehicle" keeps the vehicle held but
   is an answer: the guard is there, and the old rule is back for the vehicles behind. Sharpened while building: only an
   answer given after the hold began counts, not "wrong vehicle" marked while the vehicle was still parked.
3. **A photo that was not analysed counts as no photo** here too, as everywhere in R9.
4. **A simulated hold does not refuse a real tap, nor a real hold a simulated one:** no real vehicle stands there.
5. **A second photo of the vehicle that just went in makes no session.** It is that vehicle's when both plates were read
   and match, and the vehicle went in through this gate at most 30 s before. The photo is kept in the history.
6. **When either plate was not read, nobody can tell whose photo it is.** Then the next tap waits up to 5 s for a newer
   photo and takes the newest there is. This costs an honest vehicle that follows one with an unreadable plate up to 5 s.
7. **When a card opens a session, the older photos waiting at that gate are of the same vehicle:** their sessions are
   abandoned without an alert, so none is left for the next one.
8. **A dead entry camera is told to the staff once per gate** (`entry_camera_outage`, a warning). Its vehicles have no
   entry plate, so every one of them will be held at the exit. This alert is also what spares the next ones the wait.
9. **A card that will be refused whatever the photo shows does not wait** (blocked, lost, already inside), so a driver who
   taps twice does not keep the next one waiting.
10. **The tool works on pairs, and a second command makes the pairs** from folders of photos, because nobody should type
    16,770 different-vehicle pairs by hand.
11. **The outcome comes from `exit_decision` itself**, given a plate that matches. So "held" in a report is what the
    barrier would do.

## Review Focus

1. **A dead exit camera behind a held vehicle.** The next drivers are refused with a reason on the guard's screen, and leave
   on their next tap as soon as the guard has answered, right or wrong. (Task 1)
2. **A camera that fires three times for one vehicle**, before and after its tap: one open session, nothing left for the
   next one. (Task 2)
3. **A driver who taps again while the barrier is opening:** refused at once as already inside; the vehicle behind is not
   kept waiting by it. (Task 3)
4. **Photos as they come out of a phone:** an iPhone's `.heic`, a folder with one photo, a name with spaces or Vietnamese
   letters. The tool says what it left out and why, and measures the rest. (Task 4)
5. **A file that is no picture, or a list with no pair of the same vehicle:** a named message or a row that says 0, not a
   traceback. (Task 5)

## Files

| File | Responsibility | Task |
|---|---|---|
| `platform/shared/sp_schemas/sp_schemas/enums.py` | `RejectReason.VEHICLE_HELD`, `AlertKind.CARD_WHILE_HELD`, `AlertKind.ENTRY_CAMERA_OUTAGE` | 1, 3 |
| `platform/backend/app/services/session_engine.py` | The refusal at the exit; whose photo, retiring, waiting and the outage at the entry | 1, 2, 3 |
| `platform/backend/app/services/session_rules.py` | `previous_vehicles_photo`, `PREVIOUS_VEHICLE_S` | 2 |
| `platform/backend/app/config.py`, `services/ingestor.py` | `exit_capture_grace_s` becomes `gate_capture_grace_s` | 3 |
| `platform/backend/app/services/gate_capture.py`, `app/main.py` | A warning at start when the secret is missing | 3 |
| `ml/spl_ml/datasets/gate_pairs.py` | Lists of photo pairs: from the user's folders, and from VTID2 | 4 |
| `ml/spl_ml/eval/gate_pairs.py`, `ml/spl_ml/paths.py` | Running the recognizer and the rules on a list; the report | 5 |
| `platform/backend/app/services/recognition_rules.py` | Importable without a database | 5 |
| `ml/reports/<date>-gate-pairs-vtid2.md`, `.json` | The first report | 5 |
| `docs/01`, `02`, `03`, `06`, `08`, `platform/README.md`, `README.md`, `ml/README.md`, the spec | What 5a, 5b and 5c built | 4, 5, 6 |

---

### Task 1: A second card does not open for a held vehicle

**Files:**
- Modify: `platform/shared/sp_schemas/sp_schemas/enums.py`, `platform/backend/app/services/session_engine.py` (`_close_exit`),
  `platform/frontend/src/types/api.d.ts` (regenerated)
- Create: `platform/backend/tests/test_db_second_card.py` (it needs the helpers of both `test_db_exit_decision.py` and
  `test_db_exit_answer.py`, and the second imports the first)
- Test: `platform/shared/sp_schemas/tests/test_gate_guard_contract.py`, `platform/backend/tests/test_db_tap_waits.py`

**Interfaces:**
- Produces: `AlertKind.CARD_WHILE_HELD = "card_while_held"`, `RejectReason.VEHICLE_HELD = "VEHICLE_HELD"`,
  `async def _unanswered_hold(session: AsyncSession, gate_id: str, *, sim: bool) -> int | None` in `session_engine`.

- [ ] **Step 1: Write the failing tests** in `test_db_second_card.py`, with `enter`, `leave`, `alerts_of`, `at_exits`, `opened`,
  `session_row` and the constants of `test_db_exit_decision.py`, and `answer`, `release`, `ok` of `test_db_exit_answer.py`:

```python
async def held_and_another() -> tuple[int, int]:
    """GUEST-1 is held for its plate at the motorbike exit; GUEST-2 is still inside."""
    await add_lanes()
    held, other = await enter("GUEST-1", PLATE), await enter("GUEST-2", OTHER)
    await leave("GUEST-1", "59X188888")
    assert (await session_row(held)).exit_hold_reason is ExitHoldReason.PLATE_MISMATCH
    return held, other


@pytest.mark.parametrize("photo", ["none", "not analysed"])
async def test_db_a_second_card_does_not_open_for_a_held_vehicle(fresh_db, events, commands, photo):
    held, other = await held_and_another()
    before = (await session_row(other)).model_dump()
    if photo == "not analysed":
        await capture(MOTO_OUT, Direction.EXIT, None, issues=[PlateIssue.INFERENCE_FAILED])
    await tap(MOTO_OUT, Direction.EXIT, "GUEST-2")

    assert (await session_row(other)).model_dump() == before, "the refusal changes nothing on it"
    assert at_exits(commands) == []
    [refused] = data(events, "gate_reject")
    assert (refused["gate_id"], refused["reason"]) == (MOTO_OUT, "VEHICLE_HELD")
    [alert] = await alerts_of(AlertKind.CARD_WHILE_HELD)
    assert (alert.severity, alert.entity, alert.entity_id) == (AlertSeverity.WARNING, "card", "GUEST-2")
    assert alert.message == (
        f"Card GUEST-2 (session {other}) was tapped at {MOTO_OUT} without a photo while session {held} "
        f"is held there. The barrier stays closed until a guard answers for session {held}."
    )
    assert await alerts_of(OUTAGE) == []


@pytest.mark.parametrize("verdict", [ExitVerdict.RIGHT_VEHICLE, ExitVerdict.WRONG_VEHICLE])
async def test_db_after_the_guards_answer_a_missing_photo_opens_again(fresh_db, events, commands, verdict):
    held, other = await held_and_another()
    headers = await auth_headers()
    if verdict is ExitVerdict.RIGHT_VEHICLE:
        ok(await release(held, headers))
    else:
        ok(await answer(held, headers, verdict))
    commands.clear()
    await tap(MOTO_OUT, Direction.EXIT, "GUEST-2")
    row = await session_row(other)
    assert (row.status, row.exit_capture_missing) == (SessionStatus.CLOSED, True)
    assert at_exits(commands) == [opened(MOTO_OUT, other)]
    assert len(await alerts_of(OUTAGE)) == 1


async def test_db_a_vehicle_with_its_own_photo_leaves_past_a_held_one(fresh_db, events, commands):
    _held, other = await held_and_another()
    await leave("GUEST-2", OTHER)
    assert (await session_row(other)).status is SessionStatus.CLOSED
    assert at_exits(commands) == [opened(MOTO_OUT, other)]
```

  and three more with the same shape, each asserting that the second vehicle's session closes and its barrier opens as an
  outage: `test_db_a_hold_at_another_gate_refuses_nobody` (a car at `CAR_OUT`),
  `test_db_a_simulated_hold_does_not_refuse_a_real_tap` (GUEST-2 entered with `sim=False`), and
  `test_db_a_force_closed_hold_refuses_nobody` (`PATCH /sessions/{id}` as `test_db_exit_answer.py` does it).
  In `test_db_tap_waits.py`, `test_a_second_card_during_a_hold_waits_and_is_refused(recognizer, commands)`: with photos, CARD-1
  held through `judged_on_its_photo(recognizer, "CARD-1", "51K99999")`, then `tap(OUT, "CARD-2")` waits, and after `handled(OUT)`
  CARD-2 is `OPEN`, no command was sent for it and no outage alert exists.
  In `test_gate_guard_contract.py`: `assert AlertKind.CARD_WHILE_HELD == "card_while_held"` and
  `assert RejectReason.VEHICLE_HELD == "VEHICLE_HELD"`.
- [ ] **Step 2: Run them.** `PY platform/check.py --only schemas-tests,db`. Expected: FAIL, the enum members do not exist.
- [ ] **Step 3: Add the two enum members** (comment: `Plan 5c: a card tapped without a photo while another vehicle is held.`),
  regenerate `api.d.ts`.
- [ ] **Step 4: Implement `_unanswered_hold`**: the id of the oldest session with `exit_gate == gate_id`, status `OPEN`,
  `exit_hold_reason` set, `exit_verdict` empty and the same `sim`; else None.
- [ ] **Step 5: Use it in `_close_exit`**, after `_judged_detection` and before anything is written to `ps` or to the
  detection: when `_exit_facts(detection, s).captured` is false and `_unanswered_hold(session, ev.node_id, sim=ps.sim)`
  gives an id, `_reject(...)` with `VEHICLE_HELD`, `CARD_WHILE_HELD` and the message of Step 1, and return. This also comes
  before the duplicate-plate row: an innocent session is not held for the vehicle in front of the arm. Update
  `exit_decision`'s docstring only if it now says something untrue.
- [ ] **Step 6: Run** `PY platform/check.py --fast` and `--only db`. Expected: PASS.
- [ ] **Step 7: Commit** `fix: a second card does not open the barrier for a held vehicle`.

---

### Task 2: An entry photo belongs to one vehicle

**Files:**
- Modify: `platform/backend/app/services/session_rules.py`, `platform/backend/app/services/session_engine.py` (`_create_pending`,
  `_bind_entry`)
- Test: `platform/backend/tests/test_session_rules.py`, `platform/backend/tests/test_db_tap_waits.py`

**Interfaces:**
- Produces, in `session_rules`:
```python
#: Plan 5c: how long after a vehicle went in a photo from its gate can still be of it.
PREVIOUS_VEHICLE_S = 30

def previous_vehicles_photo(
    plate: str | None, readable: bool, last_plate: str | None, last_readable: bool
) -> bool | None:
    """Whether an entry photo shows the vehicle that went in before it: yes or no when both plates
    were read, None when one was not and nobody can tell."""
```
- Produces, in `session_engine`: `async def _last_in(session: AsyncSession, gate_id: str, at: datetime) -> ParkingSession | None`,
  the newest OPEN session with this `entry_gate` whose `entry_ts` is not older than `PREVIOUS_VEHICLE_S` before `at`.

- [ ] **Step 1: Write the failing tests.** In `test_session_rules.py`:

```python
@pytest.mark.parametrize(
    ("plate", "readable", "last_plate", "last_readable", "answer"),
    [
        ("51K12345", True, "51K12345", True, True),
        ("51K67890", True, "51K12345", True, False),
        ("51K12345", False, "51K12345", True, None),
        (None, False, "51K12345", True, None),
        ("51K67890", True, None, False, None),
        ("51K67890", True, "51K12345", False, None),
    ],
)
def test_previous_vehicles_photo(plate, readable, last_plate, last_readable, answer):
    assert previous_vehicles_photo(plate, readable, last_plate, last_readable) is answer
```

  In `test_db_tap_waits.py`, section "at the entry":

```python
async def test_a_second_photo_of_a_vehicle_that_went_in_makes_no_session(recognizer, caplog):
    await enter(recognizer, "CARD-1", "51K12345")
    [vehicle] = await rows(Vehicle)
    event_id = uuid7()
    for _ in range(2):  # the camera sends it again too
        assert (await accepted(IN, event_id))["session_id"] is None
    assert len(await rows(ParkingSession)) == 1
    [after] = await rows(Vehicle)
    assert after.visit_count == vehicle.visit_count
    assert len(await rows(Recognition)) == 2, "both photos stay in the history"
    [second] = await rows(Detection, Detection.session_id.is_(None))
    assert second.plate_norm == "51K12345"


async def test_three_photos_of_one_vehicle_leave_one_session(recognizer):
    show(recognizer, "51K12345")
    first, second = (await accepted(IN))["session_id"], (await accepted(IN))["session_id"]
    await tap(IN, "CARD-1")
    await handled(IN)
    assert (await accepted(IN))["session_id"] is None
    status = {ps.id: ps.status for ps in await rows(ParkingSession)}
    assert status == {first: SessionStatus.ABANDONED, second: SessionStatus.OPEN}
    assert await rows(Alert, Alert.kind == AlertKind.SESSION_ABANDONED) == []


@pytest.mark.parametrize("change", ["long ago", "left again", "another gate"])
async def test_a_photo_of_a_vehicle_that_did_not_just_go_in_makes_a_session(recognizer, change):
    await enter(recognizer, "CARD-1", "51K12345")
    values = {
        "long ago": {"entry_ts": datetime.now(UTC) - timedelta(seconds=PREVIOUS_VEHICLE_S + 1)},
        "left again": {"status": SessionStatus.CLOSED},
        "another gate": {"entry_gate": MOTO_IN},
    }[change]
    async with WorkerSessionLocal() as db:
        await db.execute(update(ParkingSession).values(**values))
        await db.commit()
    assert (await accepted(IN))["session_id"] is not None
```

  and `test_a_tap_that_names_its_session_leaves_a_newer_one` (two photos with different plates, a tap with the older one's
  `session_id`: the older is `OPEN`, the newer stays `PENDING`), and in `test_db_engine.py`
  `test_a_gate_without_photos_keeps_its_older_captures` (`add_lanes()`, two `capture(MOTO_IN, ENTRY, ...)` with different
  plates, one tap: the newer is `OPEN`, the older stays `PENDING`, as on `main`).
- [ ] **Step 2: Run them.** `PY platform/check.py --only backend-tests,db`. Expected: FAIL, `previous_vehicles_photo` is missing.
- [ ] **Step 3: Implement the rule and `_last_in`.** `last_readable` is the session's `plate_in_readable`, which is also true
  for a plate typed by staff.
- [ ] **Step 4: `_create_pending`**, before the vehicle registry is touched: for a gate's photo (`origin` is `CAMERA` and there is a
  `recognition_id`, which the function now takes) when `previous_vehicles_photo(...)` is True against `_last_in(session,
  ev.node_id, _utc(ev.ts))`: commit, log `second photo of the vehicle that went in` with `gate_id` and `session_id`, return
  None. Its return type becomes `int | None`; `on_gate_event`'s docstring says when an entry returns None.
- [ ] **Step 5: `_bind_entry`**, at a gate whose node `sends_images`: once `ps` is chosen or created, every other `PENDING` session of
  this gate with `created_at <= ps.created_at` becomes `ABANDONED`, in one UPDATE, without an alert.
- [ ] **Step 6: Run** `PY platform/check.py --fast` and `--only db`. Expected: PASS.
- [ ] **Step 7: Commit** `fix: a second photo of one vehicle never gives its plate to the next one`.

---

### Task 3: An entry waits for its photo

**Files:**
- Modify: `platform/shared/sp_schemas/sp_schemas/enums.py`, `platform/backend/app/services/session_engine.py` (`capture_expected`,
  `_find_pending`, `_bind_entry`, `_end_outage`, `on_gate_event`), `platform/backend/app/config.py`,
  `platform/backend/app/services/ingestor.py`, `platform/backend/app/services/gate_capture.py`, `platform/backend/app/main.py`,
  `platform/frontend/src/types/api.d.ts` (regenerated)
- Test: `platform/backend/tests/test_db_tap_waits.py`, `platform/backend/tests/test_db_gate_capture.py`,
  `platform/backend/tests/test_gate_token.py`, `platform/shared/sp_schemas/tests/test_gate_guard_contract.py`

**Interfaces:**
- Consumes: `previous_vehicles_photo`, `_last_in` (Task 2); `gate_taps.set_aside` (5b, unchanged).
- Produces: `AlertKind.ENTRY_CAMERA_OUTAGE = "entry_camera_outage"`; `settings.gate_capture_grace_s: float = 5.0`, replacing
  `exit_capture_grace_s` everywhere, tests included; `async def gates_without_secret(session: AsyncSession) -> list[str]` in
  `gate_capture`; `_find_pending(session, ev, *, lock: bool = True)`; `_end_outage(session, gate_id, kind: AlertKind)`.

- [ ] **Step 1: Write the failing tests** in `test_db_tap_waits.py`. `test_an_entry_tap_before_the_photo_opens_at_once` is replaced:

```python
async def test_an_entry_tap_before_the_photo_waits_for_it(recognizer, no_hurry):
    await tap(IN, "CARD-1")
    assert gate_taps.waiting(IN)
    assert await rows(ParkingSession) == []
    show(recognizer, "51K12345")
    await accepted(IN)
    await handled(IN)
    ps = await the_session("CARD-1")
    assert (ps.status, ps.plate_in) == (SessionStatus.OPEN, "51K12345")


async def test_a_dead_entry_camera_costs_one_wait(recognizer, caplog, commands):
    with caplog.at_level(logging.INFO, logger="app.services.gate_taps"):
        await tap(IN, "CARD-1")
        assert gate_taps.waiting(IN)
        await handled(IN)
        await tap(IN, "CARD-2")
        assert not gate_taps.waiting(IN)
    first, second = await the_session("CARD-1"), await the_session("CARD-2")
    assert [(ps.status, ps.plate_in) for ps in (first, second)] == [(SessionStatus.OPEN, None)] * 2
    assert [c[3] for c in commands] == [first.id, second.id]
    [alert] = await rows(Alert, Alert.kind == AlertKind.ENTRY_CAMERA_OUTAGE)
    assert (alert.severity, alert.entity, alert.entity_id) == (AlertSeverity.WARNING, "gate", IN)
    assert alert.message == (
        f"Entry camera outage at {IN}: session {first.id} went in without a photo that could be read. "
        f"Vehicles that go in now will be held at the exit."
    )
    [waited_ms] = waits(caplog)
    assert waited_ms >= GRACE_S * 900

    show(recognizer, "51K12345")
    await accepted(IN)
    [alert] = await rows(Alert, Alert.kind == AlertKind.ENTRY_CAMERA_OUTAGE)
    assert alert.acknowledged_at is not None and alert.acknowledged_by is None


@pytest.mark.parametrize("seen", ["its plate", "a weak read", "no plate"])
async def test_a_leftover_photo_never_gives_its_plate_to_the_next_vehicle(recognizer, no_hurry, seen):
    await enter(recognizer, "CARD-1", "51K12345")
    if seen == "a weak read":
        show(recognizer, "51K12345", conf=0.1)
    if seen == "no plate":
        recognizer.result = analysis(vehicles=[vehicle_analysis(plates=[])])
    await accepted(IN)
    await tap(IN, "CARD-2")
    assert gate_taps.waiting(IN)
    show(recognizer, "51K67890")
    await accepted(IN)
    await handled(IN)
    assert (await the_session("CARD-2")).plate_in == "51K67890"
    assert await rows(ParkingSession, ParkingSession.status == SessionStatus.PENDING) == []
```

  and, with the same helpers:
  - `test_a_photo_that_comes_after_all_is_not_the_next_vehicles`: CARD-1 goes in without a photo, its photo (`51K12345`) arrives
    late, CARD-2 taps early, waits and gets its own `51K67890`.
  - `test_an_unreadable_vehicle_right_behind_another_goes_in_on_its_own_photo`: CARD-1 in, a photo without a plate, CARD-2 taps;
    after the short grace CARD-2 is `OPEN` with `image_in_ref` set and `plate_in` None, and no outage alert exists.
  - `test_a_failed_entry_photo_is_an_outage_too`: a photo that is not analysed, then its tap: `OPEN`, one `entry_camera_outage`.
  - `test_a_card_that_will_be_refused_does_not_wait`, for a card already inside, a blocked and a lost one: after `tap(IN, ...)`
    `gate_taps.waiting(IN)` is False and one `gate_reject` was published.
  - `test_a_tap_that_names_its_session_does_not_wait`: a photo without a plate right after CARD-1, then a tap with that photo's
    `session_id`: not waiting, `OPEN`.
  - In `test_what_a_tap_costs_when_there_is_nothing_to_wait_for`, the row `(IN, {"sends_images": True}, 0)` becomes
    `(IN, {"direction": "entry"}, 1)`: a gate without photos costs one read by key, at the entry too.
  - In `test_db_gate_capture.py`, `test_the_gates_that_need_the_secret_are_named_when_it_is_missing`: with the secret set, `[]`;
    with `settings.gate_capture_secret` None, the four gates' ids in order; a retired gate and one switched off are not named.
- [ ] **Step 2: Run them.** `PY platform/check.py --only db`. Expected: FAIL, the entry opens at once.
- [ ] **Step 3: Rename the setting** and its uses; its comment becomes `how long a tap waits for a photo that has not started to
  arrive`. It has never been on the live system, so no alias is kept.
- [ ] **Step 4: `capture_expected`** answers for both directions, still False without `sends_images` and while this gate has an open
  outage alert of its direction. For an entry it is True when a newer photo could change what the tap leads to:
  - never for a card that is blocked, lost or already in an `OPEN` session, nor for a tap that names a `PENDING` session;
  - always when `_find_pending(session, ev, lock=False)` finds nothing;
  - otherwise when `_last_in(session, ev.node_id, pending.created_at)` exists and `previous_vehicles_photo(...)` is not False.
- [ ] **Step 5: The outage.** In `_bind_entry`, at a gate that sends photos, a session with no capture, or with one whose
  `plate_in_issues` say `inference_failed`, raises `ENTRY_CAMERA_OUTAGE` with the text of Step 1 unless one is open for the gate.
  In `on_gate_event`, an entry's camera capture that was analysed ends it, as an exit's ends the exit's.
- [ ] **Step 6: The warning at start.** In `main.lifespan`, after the availability snapshot and inside its own `try`, log a warning
  `gates are set to send photos, but GATE_CAPTURE_SECRET is not set: their photos are refused` with the ids in `extra`,
  when `gates_without_secret` names any.
- [ ] **Step 7: Run** `PY platform/check.py --fast` and `--only db`. Expected: PASS. Entry tests elsewhere that tapped before
  their photo at a gate with `sends_images` now wait; change their order of photo and tap, not their assertions.
- [ ] **Step 8: Commit** `feat: an entry waits for the photo of its vehicle`.

---

### Task 4: Lists of photo pairs

**Files:**
- Create: `ml/spl_ml/datasets/gate_pairs.py`, `ml/tests/test_gate_pairs.py`
- Modify: `ml/README.md` (a section "Measuring the vehicle check at the gates")

**Interfaces:**
- Consumes: `body_type._images_under(folder) -> list[tuple[Path, str]]`, `body_type.vtid2_label`, `body_type.perceptual_hash`.
- Produces:
```python
COLUMNS = ("photo_a", "photo_b", "vehicle_a", "vehicle_b", "vehicle_class", "same_model")

@dataclass(frozen=True)
class Vehicle:
    name: str            # unique within its class
    vehicle_class: VehicleClass
    entry: str           # both photos relative to the data folder, with forward slashes
    exit: str
    model: str | None = None

def pairs_of(vehicles: Sequence[Vehicle]) -> list[dict[str, str]]
def own_vehicles(data: Path) -> tuple[list[Vehicle], list[str]]        # and one line for each thing left out
def vtid2_vehicles(data: Path, limit: int = 130) -> list[Vehicle]
def write(out: Path, rows: list[dict[str, str]], about: dict) -> None  # out.csv (UTF-8) and out.json
def main(argv: Sequence[str] | None = None) -> int                     # "own" | "vtid2", --data (default paths.DATA)
```
- `about` holds `source`, `licence`, `gate_set` (bool), `same_by` and `vehicles` (count per class). The lists go to
  `<data>/gate_pairs/own.csv` and `<data>/gate_pairs/vtid2.csv`, which git ignores.

- [ ] **Step 1: Write the failing tests:**

```python
CAR, MOTO = VehicleClass.CAR, VehicleClass.MOTORBIKE


def vehicle(name: str, model: str | None = None, vehicle_class=CAR) -> Vehicle:
    return Vehicle(name, vehicle_class, f"{name}/1.jpg", f"{name}/2.jpg", model)


def test_pairs_put_each_entry_photo_against_every_exit_photo_of_its_class():
    rows = pairs_of([vehicle("a"), vehicle("b"), vehicle("m", vehicle_class=MOTO)])
    cars = [r for r in rows if r["vehicle_class"] == "car"]
    assert [(r["photo_a"], r["photo_b"]) for r in cars] == [
        ("a/1.jpg", "a/2.jpg"), ("a/1.jpg", "b/2.jpg"), ("b/1.jpg", "a/2.jpg"), ("b/1.jpg", "b/2.jpg"),
    ]
    assert [r["vehicle_a"] == r["vehicle_b"] for r in cars] == [True, False, False, True]
    assert len(rows) == 5 and set(rows[0]) == set(COLUMNS)


def test_same_model_is_marked_only_when_both_are_known():
    rows = pairs_of([vehicle("a", "vision red"), vehicle("b", "Vision Red "), vehicle("c", "wave"), vehicle("d")])
    marked = {(r["vehicle_a"], r["vehicle_b"]): r["same_model"] for r in rows}
    assert (marked["a", "b"], marked["a", "c"], marked["a", "d"], marked["a", "a"]) == ("1", "0", "", "")


def test_own_vehicles_says_what_it_left_out(tmp_path):
    root = tmp_path / "raw" / "gate_pairs"
    for name in ("motorbike/xe đỏ 01/b.jpg", "motorbike/xe đỏ 01/a.JPG", "motorbike/one/1.jpg",
                 "motorbike/iphone/1.heic", "motorbike/iphone/2.heic", "truck/x/1.jpg",
                 "car/three/1.jpg", "car/three/2.jpg", "car/three/3.jpg"):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(b"")
    vehicles, left_out = own_vehicles(tmp_path)
    assert {(v.vehicle_class, v.name, v.entry) for v in vehicles} == {
        (MOTO, "xe đỏ 01", "raw/gate_pairs/motorbike/xe đỏ 01/a.JPG"),
        (CAR, "three", "raw/gate_pairs/car/three/1.jpg"),
    }
    assert left_out == [
        "car/three/3.jpg: only the first two photos of a vehicle are used",
        "motorbike/iphone/1.heic: not a .jpg, .jpeg or .png; save it as JPEG",
        "motorbike/iphone/2.heic: not a .jpg, .jpeg or .png; save it as JPEG",
        "motorbike/iphone: needs two photos, has 0",
        "motorbike/one: needs two photos, has 1",
        "truck: not a vehicle class, expected car or motorbike",
    ]


def test_an_empty_folder_is_a_message_and_not_an_empty_list(tmp_path, capsys):
    assert main(["own", "--data", str(tmp_path)]) == 2
    assert "raw/gate_pairs" in capsys.readouterr().err
    assert not (tmp_path / "gate_pairs").exists()
```

  plus `test_models_csv_names_the_models` (a `raw/gate_pairs/models.csv` with the columns `vehicle_class,vehicle,model`; a row for
  a vehicle that does not exist is named in `left_out`), and `test_vtid2_pairs_are_near_pictures_of_one_folder`: small generated
  JPEGs in two folders, with `perceptual_hash` patched to given numbers; a pair is 1 to 4 bits apart and in one folder, no photo is
  used twice, `Other` is left out, `limit` holds, and two runs give the same list.
- [ ] **Step 2: Run them** with the `ml` test command. Expected: FAIL, no module `spl_ml.datasets.gate_pairs`.
- [ ] **Step 3: Implement.** `vtid2_vehicles` reads only what is on the disk (never `body_type.vtid2()`, which downloads) and raises a
  message naming step 5 of `ml/README.md` when the folder is missing. It walks the photos in the order of their numbers, not at
  random. Pairs that look alike but show two cars go into a constant
  `TWO_CARS: frozenset[tuple[str, str]]` (file names, found by eye in Step 5) and are skipped.
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Look at the pairs.** `MLRUN spl_ml.datasets.gate_pairs vtid2 --data D:/SmartParkingLot/ml/data` in the background.
  With a throwaway script in the scratch folder, put the 130 pairs side by side on sheets of 20 and look at every one. Plan 4b
  found one pair in 16 to be two cars. Fill `TWO_CARS`, run again, look at the new pairs only. The report's "same car" rests on
  this step: write into the task's report how many were wrong.
- [ ] **Step 6: Write the README section:** how to photograph (spec §7.2, in full: two photos of the rear, an hour apart or in
  clearly different light, the whole vehicle, the plate readable, about half with a rider and some with another rider, 130
  motorbikes first, then 130 cars, with the owners' knowledge), where the files go
  (`ml/data/raw/gate_pairs/motorbike/<any name>/`, two files, the entry photo first by name), `models.csv`, the iPhone's
  "Most Compatible" setting, that none of it enters git, and the command.
- [ ] **Step 7: Run** the whole `ml/tests` with `-m "not gpu and not models"` and `PY platform/check.py --only lint`. Expected: PASS.
- [ ] **Step 8: Commit** `feat: lists of photo pairs for measuring the vehicle check`.

---

### Task 5: The measuring tool and its first report

**Files:**
- Create: `ml/spl_ml/eval/gate_pairs.py`, `ml/reports/<date>-gate-pairs-vtid2.md` and `.json`
- Modify: `ml/spl_ml/paths.py` (`BACKEND = REPO / "platform/backend"`), `platform/backend/app/services/recognition_rules.py`,
  `ml/README.md` (parts, command, reports table)
- Test: `ml/tests/test_gate_pairs.py`, `platform/backend/tests/test_recognition_rules.py`

**Interfaces:**
- Consumes: the lists of Task 4; `spl_recognizer.pipeline.Models.load(folder)`, `analyze(models, bytes) -> AnalyzeResult`, `ImageError`;
  `app.services.gate_subject.gate_subject(analysis, lane_class, None)`, `all_plates`;
  `app.services.recognition_rules.compare_vehicles`, `check_plate`, `plate_readable`; `app.services.session_rules.exit_decision`,
  `EntryFacts`, `ExitFacts`; `spl_ml.metrics.wilson_interval`; `spl_ml.eval.report.write_report`.
- Produces:
```python
ENOUGH, LIMIT = 130, 0.03     # spec §7.4
LOWS = (0.50, 0.55, 0.60, 0.65, 0.70, 0.75, 0.80, 0.85)

class Outcome(StrEnum):
    HELD, WARNED, PASSED, NOT_COMPARED = "held", "warned", "passed", "not_compared"

@dataclass(frozen=True)
class Look:
    vehicle: VehicleAnalysis | None
    vector: list[float] | None
    plate_read: bool          # a readable plate was chosen
    plate_off_vehicle: bool   # and no vehicle of the class is around it

def look(models: Models, photo: bytes, vehicle_class: VehicleClass, s: RecognitionSettings) -> Look
def outcome(entry: Look, exit: Look, s: RecognitionSettings) -> Outcome
def tally(outcomes: Iterable[Outcome]) -> dict   # {"n": n, "held": {"k", "share", "ci"}, ... one per Outcome}
def half(vehicle: str) -> int                    # 0 or 1, from the name's SHA-256
def choose(rows: list[dict]) -> float | None     # the highest low whose false-hold share is <= LIMIT
def may_hold(
    wrong: int, n: int, gate_set: bool, what: str = "pairs of the same vehicle"
) -> tuple[bool, str]
def main(argv: Sequence[str] | None = None) -> int
    # --pairs <list.csv> --name <report name> [--data] [--models], both defaulting to paths.py's
```

- [ ] **Step 1: Write the failing backend test** in `test_recognition_rules.py`:

```python
def test_the_rules_need_no_database():
    """ml/ measures with these very functions, in an environment that has no database packages."""
    code = (
        "import sys\n"
        "for name in ('sqlmodel', 'sqlalchemy', 'pydantic_settings', 'fastapi'): sys.modules[name] = None\n"
        "import app.services.gate_subject, app.services.recognition_rules, app.services.session_rules\n"
    )
    done = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
```
  (`BACKEND = Path(__file__).resolve().parents[1]`.) Run it: FAIL on `sqlmodel`. Then import `ParkingSession` in
  `recognition_rules.py` under `TYPE_CHECKING` only. It is used in one annotation. Expected: PASS.
- [ ] **Step 2: Write the failing `ml` tests**, with vehicles built from `VehicleAnalysis` (white sedan and black SUV, unit vectors, as
  `test_db_exit_decision.py` does):

```python
def test_outcome_is_what_the_barrier_would_do():
    s = RecognitionSettings()
    assert outcome(WHITE_SEDAN, WHITE_SEDAN, s) is Outcome.PASSED
    assert outcome(WHITE_SEDAN, BLACK_SUV, s) is Outcome.HELD
    assert outcome(WHITE_SEDAN, HALF_LIKE_IT, s) is Outcome.WARNED       # same colour and type, similarity 0.80
    assert outcome(WHITE_SEDAN, NO_VEHICLE, s) is Outcome.NOT_COMPARED


def test_a_motorbike_is_held_for_its_look_only_with_the_setting_on():
    off, on = RecognitionSettings(), RecognitionSettings(motorbike_similarity_hold=True)
    assert outcome(MOTO, UNLIKE_MOTO, off) is Outcome.WARNED
    assert outcome(MOTO, UNLIKE_MOTO, on) is Outcome.HELD


def test_tally_counts_every_outcome_with_its_interval():
    t = tally([Outcome.HELD] + [Outcome.PASSED] * 9)
    assert (t["n"], t["held"]["k"], t["held"]["share"]) == (10, 1, 0.1)
    assert t["held"]["ci"] == pytest.approx(wilson_interval(1, 10))
    assert tally([]) == {"n": 0, **{o.value: {"k": 0, "share": None, "ci": (0.0, 1.0)} for o in Outcome}}


@pytest.mark.parametrize(
    ("n", "held", "gate_set", "may", "why"),
    [
        (130, 0, True, True, "0 of 130 held wrongly; the interval ends at 2.9 %."),
        (130, 1, True, False, "1 of 130 held wrongly; the interval ends at 4.2 %, above 3 %."),
        (129, 0, True, False, "129 pairs of the same vehicle; 130 are needed."),
        (500, 0, False, False, "These are not gate photos, so they decide nothing."),
    ],
)
def test_may_hold_follows_the_designs_line(n, held, gate_set, may, why):
    assert may_hold(held, n, gate_set) == (may, why)


def test_the_threshold_is_the_highest_that_keeps_false_holds_low():
    rows = [{"low": low, "false_holds": {"share": share}} for low, share in ((0.6, 0.0), (0.7, 0.03), (0.8, 0.10))]
    assert choose(rows) == 0.7
    assert choose([{"low": 0.5, "false_holds": {"share": 0.2}}]) is None
```

  plus tests of `main` with `Models.load` and `look` patched:
  - a list of four vehicles gives a report whose tables hold the expected counts;
  - the thresholds are chosen on pairs whose vehicles are all in half 0 and reported on pairs all in half 1, and pairs across the
    halves are in neither;
  - `ImageError` on one photo: its pairs are left out, the report says `1 photo could not be opened`, the exit code is 0;
  - a list with no same-vehicle pair, or a half with none: rows with `n = 0` and "not enough pairs", no error;
  - a photo that is missing on the disk: exit code 2, the message names the file, no report is written;
  - no report text and no JSON contains a photo's path or a vehicle's name.
- [ ] **Step 3: Run them.** Expected: FAIL, no module `spl_ml.eval.gate_pairs`.
- [ ] **Step 4: Implement.** The module appends `paths.BACKEND` to `sys.path` before importing the rules, with the comment
  `The rules the platform ships, from this same checkout: a copy here would drift.` The vector of a vehicle is its
  `embedding_b64` (`<f4`). `outcome` gives `exit_decision` one readable plate on both sides and the verdict of
  `compare_vehicles`: unknown is `NOT_COMPARED`, not open is `HELD`, open with `needs_review` is `WARNED`, else `PASSED`.
  Each photo is analysed once; one line of progress every 20 photos.
- [ ] **Step 5: The report's sections, in this order:**
  1. **Read this first** — where the photos come from, how "the same vehicle" is known, and for a list that is not a gate set:
     `These are not gate photos. The figures show that the tool works and roughly how the rules behave; they decide nothing at a gate.`
  2. **What the barrier would do** — per class: same vehicle, different vehicles, different vehicles of the same model (only when
     marked); n, held, warned, passed, not compared, each with its share and 95 % interval, under the shipped settings. For
     motorbikes a second table with `motorbike_similarity_hold` on.
  3. **A plate without a vehicle** — of the photos with a readable plate, on how many no vehicle was found around it, with the interval.
  4. **Other values of `appearance_low`** — one row per `LOWS`, from half 0: false holds and catches. Then the chosen value and its
     figures on half 1. Motorbikes are counted with the setting on.
  5. **May the check hold?** — `may_hold` per class: for the look, false holds among the pairs of the same vehicle (motorbikes with the
     setting on); for the plate on a vehicle, section 3's count, with `what="photos with a readable plate"`.
  6. **Limits** — different pairs share photos, so their interval is narrower than the truth; photos that could not be opened;
     for VTID2, that the body-type model was trained on part of these photos, so its body types are better here than at a gate.
- [ ] **Step 6: Run the tests** (both environments). Expected: PASS.
- [ ] **Step 7: The first report**, in the background: about 260 photos at 1.2 s each on this PC.
  `MLRUN spl_ml.eval.gate_pairs --pairs D:/SmartParkingLot/ml/data/gate_pairs/vtid2.csv --data D:/SmartParkingLot/ml/data --models D:/SmartParkingLot/platform/recognizer/models --name gate-pairs-vtid2`.
  Commit the code first, so that the report names a clean commit. Compare with the spec's Appendix A (different cars: 49.8 % held,
  43.3 % warned): the same order of size is expected, not the same number, because the vehicle is now found by the detector. A
  figure far from it is explained in the task's report before the report is committed.
- [ ] **Step 8: `ml/README.md`:** the parts table, the command for the user's own list (`--name gate-pairs-own`), how to read the
  report, and a row in the reports table. Where a report leads to a change: Settings, by an admin.
- [ ] **Step 9: Run** `PY platform/check.py --fast`. **Commit** `feat: measure the vehicle check with the shipped rules` and
  `docs: the first report on the vehicle check, on public car photos`.

---

### Task 6: The documents

**Files:**
- Modify: `docs/01-system-overview.md`, `docs/02-requirements.md`, `docs/03-vehicle-recognition.md`,
  `docs/06-iot-platform-claude-code-guide.md`, `docs/08-gate-camera-options.md`, `platform/README.md`, `README.md`,
  `docs/superpowers/specs/2026-12-23-gate-anti-spoofing-5-design.md`
- Test: `platform/backend/tests/test_doc_facts.py`, `platform/backend/tests/test_doc_crossrefs.py`

The documents describe the code, so the code is read for each line and wins over this table.

- [ ] **Step 1: Write the failing test** in `test_doc_facts.py`. The reasons for a hold and the plate issues are what the text got wrong
  after 5a and 5b, so doc `06` is tied to the code:

```python
@pytest.mark.parametrize("values", [ExitHoldReason, ExitVerdict, DuplicateOutcome, PlateIssue])
def test_doc_06_names_every_value_of_the_gate_checks(values):
    text = "\n".join(section(DOC_06, "## 4. Data model"))
    missing = [v.value for v in values if f"'{v.value}'" not in text]
    assert not missing, f"doc 06 section 4 does not name {missing} of {values.__name__}"
```
  (`section` stops at the next heading of the same level; check that it does for a `## ` prefix, and use what it needs.) Expected:
  FAIL, naming `appearance_mismatch` first.
- [ ] **Step 2: Doc `02`.** These rows, word for word; the other cells of an amended row keep what is still true:

| ID | Requirement |
|---|---|
| FR-4.5 | …"Matching plates on vehicles that look different shall open the barrier and flag the session (FR-4.11)" becomes: "Matching plates on clearly different vehicles shall hold the barrier; on vehicles that may differ they shall open it and flag the session (FR-4.11). A plate that another vehicle inside carries too shall hold it (FR-4.14)." "With no exit capture at all…" gains: "unless another vehicle is held at that gate and no operator has answered for it; the tap is then refused and the operator is told." The criterion lists the eight rows of the spec's §5.4 |
| FR-4.11 | "…a verdict flags a session and never holds a barrier" becomes: "`mismatch` holds the barrier (`appearance_mismatch`) and `uncertain` flags the session. A low similarity between two motorbikes only flags, until an admin turns `motorbike_similarity_hold` on. The vehicle compared is the one its gate chose (FR-4.16)" |
| FR-4.13 | Adds: "The operator answers whether it is the right vehicle (FR-4.17); 'wrong vehicle' keeps the barrier closed" |
| FR-4.14 (M) | "A plate that enters while a session with the same plate is still inside shall be reported at the entry, and shall hold both vehicles at their exits until an operator has checked them." Criterion: the entry opens; both sessions need review and one `duplicate_plate` alert names them; an exit before the check holds with `duplicate_plate`, also without a photo; the case ends by checking a vehicle off, by a release, by a corrected plate or by closing the session that is not in the lot, and records which |
| FR-4.15 (M) | "A gate's camera shall be able to send its photo to the platform, which reads it with its own recognizer, and a card tap shall be judged on that photo." Criterion: `POST /api/internal/gates/{id}/captures` with the gate's own token; the same `event_id` twice changes nothing; a photo not analysed within 5 s counts as `inference_failed`; a tap waits for a photo in progress and up to 5 s for one that has not begun, 20 s in all, then goes on without it; a gate without a photo costs one wait, then an alert; a second photo of a vehicle that went in makes no second session |
| FR-4.16 (M) | "At a gate, the vehicle and the plate shall be chosen by the lane's class and the gate's zone; a plate that is not on a vehicle, or two different numbers in the picture, shall count as unreadable." Criterion: `plate_not_on_vehicle` and `several_plates` in the plate's issues; the same number twice is one plate; an admin can turn the first check off (`require_plate_on_vehicle`) |
| FR-4.17 (M) | "An operator's answer about a held or flagged vehicle shall be recorded and counted." Criterion: `right_vehicle` or `wrong_vehicle` with who and when; `GET /api/v1/recognitions/gate-checks` gives, per class and per check, how many were held or flagged, how many of the answered ones were the right vehicle, with a Wilson 95 % interval, and how long a hold lasted |
| FR-4.18 (S) | "How often the vehicle check is wrong shall be measured on photos of the same and of different vehicles before the check may hold motorbikes." Criterion: `ml/` writes a report with the shipped rules; the check may hold a class only when at least 130 pairs of the same vehicle give a 95 % interval of false holds that ends at or below 3 % |
| FR-3.13 | "Confirmed uploads **and gate photos**…"; the export says which is which (`origin`) |
| NFR-9 | Adds: a gate's photo follows the same retention, and the photos of a vehicle that is still inside are kept until its session ends |

  Also line 19's range (`FR-4.10–4.18`), the paragraph after the table (the outage safeguard now has its exception), and doc `02`'s
  own mentions of R9 or P4.
- [ ] **Step 3: Doc `01`:** §4.5, the diagram: the vehicle check and "the plate is already inside" beside the plate check, "clearly
  different → hold", "right vehicle? yes → open, no → stays closed"; the sentence "A plate missing on either side is an unknown,
  never a mismatch" is wrong since plan 4 and is replaced by the rule of FR-4.5. §4.4's diagram: the tap waits for the photo. §7: the
  rows "ANPR fails" and "Plate mismatch at exit" corrected; new rows for a dead entry camera, a dead exit camera, a clearly different
  vehicle, a plate already inside, and a second card while a vehicle is held.
- [ ] **Step 4: Doc `03`:** §6.2: the photo route beside the MQTT event, the tap that waits, whose photo it is (Task 2's rule), and that
  the route's answer gives the node the session id. §9: a new §9.6 "What plan 5 built": the vehicle check with its thresholds, the
  choice of vehicle and plate, and the first report's figures with its warning; §9.4 says that gate photos are counted apart from
  uploads.
- [ ] **Step 5: Doc `06`:** §4.1: the new columns of `sessions` (`appearance_reasons`, `exit_verdict`, `_by`, `_at`) with every
  value of `ExitHoldReason` and `ExitVerdict`; `recognitions` (`origin`, `subject_vehicle`, `subject_plate`, `uploaded_by` empty for a
  camera); the table `duplicate_plate_cases` with `DuplicateOutcome`; `nodes.config` on a gate (`sends_images`, `capture_zone`).
  §4.2: every `PlateIssue`; `recognition_id` also from a camera. §5: a gate with `sends_images` posts its photo instead of
  `…/event`, and its MQTT events are dropped. §6.1: `exit-verdict`, `duplicate-checked`, `gate-checks`, the `origin` parameter of the
  two lists that have it, and the internal photo route with its token and answers. §7.1, §7.3, §7.9, §7.11: the held card's reasons and
  buttons ("Right vehicle: open", "Wrong vehicle: keep closed"), the duplicate badge and its actions, the new settings, the origin
  filter and "Gate checks". §9: the DoD line that cites P4 says what replaced it.
- [ ] **Step 6: Doc `08` §7:** the platform's recognizer is that shared node and reads one photo at a time. On this PC: p95 1.26 s at an entry and
  1.24 s at an exit from the start of the upload to the barrier command, 3.77 s when all four gates take a photo in the same second
  (5b's acceptance, 2026-12-24, photos sent by a script on the same PC). §9: a row for measuring this with a camera.
- [ ] **Step 7: The two READMEs.** `platform/README.md`: a section "A gate's camera": the secret, `scripts.gate_camera on|off|token`,
  `--zone`, NTP on the gate's node, both gates of a lane, the 5 minutes after a simulator, and what each outage alert means; the
  "never strands a driver" note; line 212's button name; the rollback of `0008` and `0009`. `README.md`: `GATE_CAPTURE_SECRET` in the
  table of `.env` values, empty until a gate has a camera.
- [ ] **Step 8: The spec:** the status line (5c is built), and §7.3 names the two modules and the first report. What was decided while
  planning is in it already (§3, §5.1, §5.4, §16); add to §16 what was settled while building.
- [ ] **Step 9: A revision row** in docs `01`, `02`, `03`, `06` and `08`: date, `5c (<spec path>)`, sections, change.
- [ ] **Step 10: Run** `PY platform/check.py --only lint,backend-tests`, then look for what is left of the old rule:
  `grep -rn "never holds\|exit_capture_grace_s\|Release button\|P4" docs/0*.md platform/README.md README.md`. Every hit is right or in a
  revision row.
- [ ] **Step 11: Commit** `docs: what plans 5a to 5c built`.

---

### Task 7: Acceptance on a throwaway stack

**Files:**
- Create: `docs/superpowers/plans/2026-12-24-gate-anti-spoofing-5c-followups.md`

- [ ] **Step 1: Every gate** with `PY platform/check.py` in the background, and the `ml` tests with `MLPY`. Expected: all pass. A Unity run leaves
  `ProjectAuditorSettings.asset` modified: `git checkout` it.
- [ ] **Step 2: A throwaway stack** as in plan 5b's Task 11: project `spl-5c`, its own ports, an absolute `-f`, a made-up secret, the
  live recognizer image with the models mounted read-only, bays marked free, the four gates switched on. `docker compose ls`
  before and after shows `smartparkinglot` and `smart-garden` unchanged.
- [ ] **Step 3: Photos and taps as a gate sends them**, each step with its session's state, the alert and the time:
  1. a vehicle held at the exit, a second card without a photo → refused, the barrier stays closed, the alert in the Activity list;
  2. the guard answers "wrong vehicle" → the second card, tapped again, opens as an outage; then the same with a release;
  3. three photos of one vehicle at the entry, two before its tap and one after, the next driver taps before the photo → each
     session has its own plate;
  4. a tap at the entry 1 s before the photo → opens with the plate; without any photo → opens after 5 s with one alert, the next
     one at once; the next photo ends the alert;
  5. the driver taps again while the barrier opens → refused at once, the vehicle behind waits for its own photo only;
  6. 5b's eleven scenarios again, shortened to one vehicle each.
- [ ] **Step 4: Time it.** 25 vehicles in, photo first and then the tap: the start of the upload to the barrier command, median and
  p95, against 5b's 1.26 s. 25 more with the tap first. Nothing may be slower than 5b by more than the spread of its runs.
- [ ] **Step 5: The mock for 10 minutes** with the gates switched off: no error in the backend's log, no tap that waited, no `card_while_held`.
- [ ] **Step 6: The follow-ups document:** what was run with its numbers, what was not and why, what the user must collect and how, what
  is left before the first real camera (from 5b's §4: the clocks, the zone, both gates of a lane, two plates on one car), and the
  rollout of 5b and 5c together: backup, migration `0009` (5c has none), rebuild the backend, the frontend and the mock,
  `GATE_CAPTURE_SECRET` stays empty until there is a camera; rollback as 5b's §5.
- [ ] **Step 7: Remove the throwaway stack** by its project name. Commit `docs: plan 5c's acceptance and follow-ups`.

The merge and the live rollout are the user's to decide.
