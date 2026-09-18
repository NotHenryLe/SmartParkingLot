# Plan 2b follow-ups: sessions and RFID

What plan 2b (`docs/superpowers/plans/2026-09-17-sessions-rfid-2b.md`, spec
`docs/superpowers/specs/2026-09-17-sessions-rfid-2b-design.md`) deliberately left
undone. The items come from the per-task reviews, the final whole-branch review, and
the final fix wave. The execution ledger that recorded them lived in a git-ignored
workspace; this file is where they survive.

## 1. After the merge, in this order

This is not a task. The controller runs these steps after the final review, once
`superpowers:finishing-a-development-branch` has merged the branch into `main`.

The live stack still builds from the worktree, so it has to move back to `main`
before the worktree goes. As with plan 2a, a second, git-ignored compose file
(`.superpowers/sdd/2026-09-17-sessions-rfid-2b/harness/compose.2b.yml`) points the
backend, frontend and mock builds at the worktree, and the mock bind-mounts the
worktree's `platform/sim`.

1. `ExitWorktree` with `action: "keep"`, then merge from the main checkout, as that
   skill directs.
2. Rebuild the three services from `main`, with only the base compose file:

   ```bash
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml up -d --no-deps --build backend
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml up -d --no-deps --build frontend
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml --profile sim up -d --no-deps --build --force-recreate mock
   docker inspect -f "{{range .Mounts}}{{.Source}} {{end}}" smartparkinglot-mock-1
   ```

   Expected: the mock's mount is `D:\SmartParkingLot\platform\sim`. Check this
   **before** the worktree is removed — once it is gone, a mock restart can no
   longer find what it was mounting. Rebuild the mock last, with `--profile sim`,
   and never recreate the broker.
3. Only then remove the worktree. The mock mounts the worktree's `platform/sim`, so
   removing the worktree first breaks the mock on its next restart.
4. Drop the harness, then remove the worktree and its branch:

   ```bash
   ALL=1 bash D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/.superpowers/sdd/2026-09-17-sessions-rfid-2b/harness/dbx.sh drop
   git -C D:/SmartParkingLot worktree remove D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b
   git -C D:/SmartParkingLot branch -d sessions-rfid-2b
   ```

   `dbx.sh` lives in the worktree's git-ignored workspace, so run this **before**
   removing the worktree, or copy the script out first. It drops the
   `spl_2b_test` database and the `spl_2b_harness` role.

The pre-cutover backup is at `D:\SmartParkingLot-backups\spl-before-2b.dump`, in
case a rollback is ever needed.

## 2. Waiting for a decision (2c)

- **A CI job for the DB scenarios.** Engine/API wiring — `_close_exit` feeding
  `card_kind` and `_tag_plate` into `exit_comparison_plate`, `_bind_entry`'s tag
  check, the `sweep_open_sim_sessions` filter, the PATCH merge and its flush
  ordering, the cards API's 409/422 refusals, and the joins in `session_rows()` —
  is covered only by manual DB scenarios, not CI. Add a CI job with a TimescaleDB
  service that runs `alembic upgrade head` and then each scenario script (they
  already exit non-zero on failure). Not merge-blocking; every scenario plus the
  live acceptance passed at the branch head.
- **`FeePolicyPatch`.** `PATCH /fee_policy` validates the partial body before
  merging (`platform/shared/sp_schemas/sp_schemas/api.py:668`, `:693`). `name` is
  required, and `_complete_for_its_mode` runs on the body alone, so
  `{name, mode:"flat", overnight_fee:60000}` gets a 422 even when the saved policy
  is complete — stricter than spec §4.5. No user impact today: the editor always
  sends whole drafts. Fix: a `FeePolicyPatch` model with every field optional and
  no validator; keep the merge at `admin_misc.py:307`. Changes the contract package
  and the OpenAPI output, so it needs its own gate run.
- **The overnight guard is a spec §4.5 flaw.** `platform/backend/app/services/fee.py:47`
  assumes the fee never falls as the exit moves later, which is false when the
  night fee is below the base fee. Example: base 5,000, night 1,000 from 18:00,
  curfew 21:00 at 1,000/h. The maximum is computed at an exit of 23:59:59 and
  comes to 4,000, so an overnight fee of 4,500 passes, yet an 08:00→17:59 stay
  costs 5,000. Fix needs a spec amendment: also try exits just before `night_from`
  and `curfew_at`, or refuse a night fee below the base fee.
- **Whether registered tags can be swept as "not returned".** A registered vehicle
  parked over 24 h has its permanent tag blocked by `sweep_cards_not_returned`
  (`platform/backend/app/services/session_engine.py:672-691`, cutoff at
  `card_not_returned_after_h`), and its next entry is refused. FR-2.4 was written
  for guest cards, and the spec is silent on registered ones.
- **Storing the compared plate on the session.** `card_kind` and the tag's plate
  are read at request time (`session_rows()`,
  `platform/backend/app/api/v1/sessions.py:38-57`), so an old session shows the
  *current* registration, not what the exit was actually compared against. On a
  closed session whose tag was later moved to another vehicle, the drawer's "Tag
  registered to X" (`platform/frontend/src/components/session-sheet.tsx:43`) shows
  a plate the exit never saw. Consider storing the compared plate on the session
  at exit time.
- **`free_for_class` falls back to the lot-wide count for a class with no bays**
  (`platform/backend/app/services/session_rules.py:31-42`). A class absent from
  the availability snapshot's `classes` list is checked against the whole lot's
  free count instead of being treated as having none free. This is spec-mandated
  behaviour today (Task 2); revisit whether that is still right once a class can
  legitimately have zero bays.

## 3. Robustness, tests and polish

### Tests
- **T1:** a `policy_row` unit test — block-mode `flat_fee` coercion
  (`platform/backend/app/services/fee.py:40`) is covered only by the `fee_policies`
  DB scenario, not a pytest unit test.
- **T2:** the engine scenario does not stub `bus.publish` (noisy "redis publish
  failed" warnings), and no test asserts the new `vehicle_class`/`card_kind`/
  `expected_plate` event fields (spec §3.4). Also the coverage gaps: class fill
  for an existing class-less vehicle, agreeing reported class, `choose_policy`
  tie-break, a confusable-plate tag match, and a sweep asserting no alert / the
  real card untouched.
- **T4:** a `sessions.csv` test (the new `vehicle_class` column is untested too),
  and a scenario that calls `patch_session` — today the sessions scenario never
  exercises its `session_out`-based return path.
- **T7:** a seed re-run without `--reset`, to prove `seed_fee_policies` and
  `seed_fleet` stay constraint-safe. The final review sharpened this: a re-run can
  abort on `uq_cards_registered_vehicle` if an operator has since bound another
  tag to a fleet vehicle (`platform/backend/scripts/seed.py:329-354`).
- **T8:** the journey test gaps — the exit-mismatch test asserts only that
  `exit_plate` is not `None`; there is no fleet normal-close test (the
  `_free_card` fleet branch); `command_loop`, `CLOSE`, queue-behind-hold, an empty
  guest pool, `perform` with a read plate, and a manual entry `OPEN` are all
  untested.

These are the same gap as the CI-job item in §2: none of this engine/API/mock
wiring runs in CI today.

### Robustness
- **T2:** `sweep_open_sim_sessions` (`platform/backend/app/services/session_engine.py:644`)
  has no per-session isolation and no `ORDER BY`, so one failing session stops the
  batch, and there is no row lock against a concurrent real exit. Each `finalise`
  commits individually, so a failure only defers the rest by an hour (the next
  sweep). The scenario exercises only one stale session.
- **T3:** a concurrent registration of the same new plate or vehicle passes the
  app-level checks and hits the DB constraint unhandled, returning 500 instead of
  409/422 (`platform/backend/app/services/cards.py`, `register`, plus the route's
  commit). Data stays intact. Same pattern as `slots.py`.
- **T8:** an outbox, so a publish is not lost after the journey advances. A lost
  exit capture lets the backend's 120 s detection window pick up the previous
  vehicle's plate, which makes a false hold. Drain the outbox on reconnect.
- **T8:** log dropped arrivals and an empty guest pool. Arrivals refused for a
  full class or an empty guest pool are currently dropped silently (2a already
  logged this for its own case); a long backend outage rests every card for 3 h
  with nothing in the log.
- **T8:** the arrival rate assumes a 1 s tick (`arrival chance 1/mean_s`), but
  `JOURNEY_TICK_S` lives in `mock_publisher.py`; and `auto_close_s or DEFAULT`
  turns a legal `auto_close_s=0` into 15 s.
- **Mock session-id handoff.** The mock credits an entry `OPEN` to whoever is at
  the head of the lane (`platform/sim/journeys.py:384-385`). If the backend
  answers after the 10 s turn-away, the next vehicle takes the old session id,
  waits 3 minutes at the exit, and the first session stays open until the sweep.
  Needs backend lag over 10 s to trigger. Fix: log when an exit `OPEN`'s session
  id does not match the vehicle actually at the barrier.
- **Revenue query index.** `stats.py:411` filters on the unindexed
  `sessions.exit_ts`, and the mock adds about 8,000 sessions a day. Fine for now;
  add an index on `(status, exit_ts)` once that stops being true.

### Config
- **T2:** validate `sim_open_session_max_h` (`platform/backend/app/config.py:83`):
  greater than zero, and below `card_not_returned_after_h`.
- **Audit log retention.** Owner details stay in `audit_log` after an unregister
  (the `card.create` and `card.register` entries, `platform/backend/app/services/cards.py:100`).
  That is normal for an audit trail, but note a retention rule when the docs are
  amended in 2c.

### Types and UX
- **T1:** the two new `status.HTTP_422_UNPROCESSABLE_ENTITY` call sites widen
  Starlette's existing deprecation warning (same pattern already in
  `admin_misc.py`); consider a shared constant. Also document the model-level
  422s' `loc ["body"]` contract — clients must read the `"field: "` message
  prefix (Task 6's `fieldErrors` already does).
- **T4:** `patch_session` is annotated `-> SessionOut` but returns
  `session_out(...)` typed `SessionOut | None` (unreachable `None` today: there is
  no delete endpoint).
- **T5:** `IssueSheet` keeps an abandoned draft — fields reset only on success,
  and the sheet stays mounted. Also, the generic 422 message on the Cards page
  does not describe length violations (`uid` ≤32, `blocked_reason` ≤256 are not
  enforced client-side).
- **T6:** `Setter`/`FieldErrors` types in `fee-policy-editor.tsx` do not correlate
  key and value types. The draft-quote query refires on every keystroke in any
  form field (its query key includes the whole draft) — consider a debounce.
  "Select a policy, or create one." also shows to non-admins, who cannot create.
- **Review's "tag on another vehicle" badge compares plates strictly**
  (`platform/frontend/src/app/admin/review/page.tsx:39-46`, `plate_in !==
  registered_plate`), while the engine's `tag_mismatch_at_entry` uses
  `plates_match`, which tolerates one confusable OCR character (`1`/`I`, `B`/`8`).
  A misread the engine accepted can still show the amber badge. Fix: let the
  backend say whether the entry tag check failed, instead of re-deriving it in
  the page.

### Accepted as is

- **T7: the 7-day history fallback.** The `MOTORBIKE_HISTORY_DAYS < days`
  truncation path (spec §7) is dead code at the seed's current 30-day run and is
  verified by inspection only.
- **T7: the duplicated type and colour weights.** `demo_fleet`'s
  `COLOR_WEIGHTS`/`TYPE_WEIGHTS`/`weighted` duplicate `seed.py`'s car-only
  `COLORS`/`VEHICLE_TYPES`/`weighted` — car generation was left as plan 1 wrote
  it.
- **T8: the exit tap's `session_id`.** Plan-mandated; the backend ignores it and
  looks the session up by card uid instead, so it is harmless.
- **T9: the report's abbreviated commands.** Several compose commands in the
  cutover report use `...` instead of the full literal `-f`/`-f` paths.

## 4. Pointer to later work

Plan 2b's spec already defers a scope of work to 2c, in its own out-of-scope
section: see `docs/superpowers/specs/2026-09-17-sessions-rfid-2b-design.md`
§11.
