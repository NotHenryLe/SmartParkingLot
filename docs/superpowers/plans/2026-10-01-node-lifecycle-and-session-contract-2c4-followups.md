# Plan 2c-4 follow-ups: node lifecycle and the session contract

This file lists what plan 2c-4 deliberately left undone, and what the merge still needs. The plan
is `docs/superpowers/plans/2026-10-01-node-lifecycle-and-session-contract-2c4.md`, and its spec is
`docs/superpowers/specs/2026-10-01-node-lifecycle-and-session-contract-2c4-design.md`.

The items come from the ten task reviews, the final whole-branch review, and its fix wave. The
execution ledger that recorded them lived in a git-ignored workspace; this file is where they
survive.

**Acceptance on the branch.** All seven `check.py` gates pass: `schemas-tests` 109,
`backend-tests` 558 passed and 82 skipped, `db` 82, the frontend's node tests 36, and `build`. The
`db` gate passed three runs in a row before the fix wave. Each of the six new row locks was removed
in turn, and each removal made exactly its own race test fail (cases 11 to 16).

## 1. After the merge

Nothing on the live stack changed during the plan. It runs the old code until step 4.

1. **Merge.** Call `ExitWorktree` with `action: "keep"`, then merge from the main checkout (a
   fast-forward: `main` has not moved since the branch started). Run
   `D:/SmartParkingLot/platform/.venv/Scripts/python.exe D:/SmartParkingLot/platform/check.py` on
   the merged `main`: every gate passes.
2. **Remove the worktree and its branch.** No throwaway database container is left
   (`docker ps -a --filter name=spl-check-db-` prints nothing).

   ```bash
   git -C D:/SmartParkingLot worktree remove D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4
   git -C D:/SmartParkingLot branch -d node-lifecycle-2c4
   ```
3. **Before the rollout, read-only:** the counts to compare against afterwards.

   ```bash
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml exec -T db psql -U spl -d spl -c "SELECT count(*) AS nodes FROM nodes" -c "SELECT count(*) AS sessions FROM sessions" -c "SELECT kind, count(*) FROM alerts GROUP BY 1 ORDER BY 1"
   ```
4. **The live stack, only with the user's OK.** This runs migration 0005 against `spl` when the
   rebuilt backend starts, then rebuilds the frontend and restarts the mock. The broker, redis and
   the database container are not recreated, and no seed runs.

   ```bash
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml up -d --no-deps --build backend
   ```

   Wait until `curl -s http://localhost:8000/health` reports `database`, `redis` and `mqtt` as
   true. Then:

   ```bash
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml logs --tail 60 backend
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml up -d --no-deps --build frontend
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml restart mock
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml logs --tail 20 mock
   ```

   Expected: `Running upgrade 0004 -> 0005` and no startup error in the backend's log, and the
   mock's `retired the previous run's sessions: …` line.
5. **Checks, read-only.**

   ```bash
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml exec -T db psql -U spl -d spl -c "SELECT count(*) FILTER (WHERE retired_at IS NOT NULL) AS retired, count(*) AS nodes FROM nodes" -c "SELECT count(*) FILTER (WHERE tag_mismatch) AS tag_mismatch, count(*) FILTER (WHERE card_kind IS NULL AND card_uid IS NOT NULL) AS kind_missing FROM sessions" -c "SELECT count(*) AS alerted FROM alerts WHERE kind = 'tag_vehicle_mismatch' AND entity = 'session'" -c "SELECT indexname FROM pg_indexes WHERE indexname = 'ix_sessions_exit_ts'"
   ```

   Expected: 0 retired of 15 nodes; `tag_mismatch` equals `alerted` (192 on 2026-10-01, plus any
   since); `kind_missing` is 0; the index is listed.
6. **The M5 acceptance, with the user's OK.** Note the time, restart only the backend with the mock
   running, wait two minutes, then read the backend's log and the `node_offline` alerts of the last
   three minutes. Expected: none caused by a replayed heartbeat. `NODE_OFFLINE_AFTER_S` is 18 s, so
   a slow restart can still raise one on the first sweep (the startup race, spec §14), and the mock
   takes a node offline now and then on purpose. Read each alert's timestamp against the backend's
   start time and the mock's log before blaming M5.

   ```bash
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml restart backend
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml logs --since 3m backend
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml exec -T db psql -U spl -d spl -c "SELECT ts, entity_id, message FROM alerts WHERE kind = 'node_offline' AND ts > now() - interval '3 minutes'"
   ```
7. **The user checks `/admin`.** Devices shows board-1 as `not seen yet` and does not count it
   offline; Review and the session drawer show the tag's plate as it was at entry; Zones shows each
   zone's class, and a selected slot's Plan position card.
8. **Rollback, if it is ever needed, and only with the user's OK.** The pre-2c-4 backend's
   entrypoint runs `alembic upgrade head`, and its head is 0004, so it cannot start on a database
   stamped 0005. Downgrade first, while the 2c-4 backend is still running, then rebuild the backend
   and the frontend from the pre-2c-4 commit, `c4ac174`. The downgrade drops `nodes.retired_at` and
   the three session columns: every retirement, and every card snapshot written since 0005, is
   lost.

   ```bash
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml exec -T backend alembic downgrade 0004
   ```
9. **Memory.** A project note: since 2c-4 the live database has migration 0005. A replayed retained
   heartbeat never brings a node online (the MQTT retain flag decides), an LWT always takes a node
   offline and never moves `last_seen`, a retired node stays retired whatever it publishes, and the
   seed retires every node `nodes.yaml` does not list.

## 2. For 2c-5 (the docs 01–07 amendments)

*Resolved 2026-10-04 by plan 2c-5 (`docs/superpowers/specs/2026-10-04-docs-amendments-2c5-design.md`): the docs items in §3, §4 and §7 of that spec, the spec notes in its §9.*

- **Doc 06 §5.**
  - A replayed retained heartbeat never brings a node online, and a replayed LWT is applied.
  - A heartbeat's `ts` must be UTC with an offset, from a synchronised clock. `last_seen` comes from
    the node's own clock, so a node whose clock runs behind by more than `NODE_OFFLINE_AFTER_S` is
    swept offline while it is alive. That was already true before 2c-4.
  - An LWT carries no `ts`. It is never compared with `last_seen` and never moves it.
- **Doc 06 §7.6 and FR-8.6:** the Devices page's `not seen yet` and retired states, and retire and
  restore for admins.
- **Spec 2026-09-17 §4.4:** a session's `card_kind` and its tag's plate are stored at entry, not
  read when a request comes in. `SessionOut.registered_plate` is now `tag_plate`, and
  `tag_mismatch` is added.
- **Spec 2026-09-15 §3.4 and §3.5:** a zone owns the vehicle class (required when a zone is
  created), and a slot added from the dashboard can carry a `map_polygon`.
- **This plan's own spec:**
  - §3.3 should say that the older-than-`last_seen` rule covers only a message that carries its
    own `ts`, and that an LWT does not move `last_seen`. The final fix wave made the code say so.
  - §6's "one-line reason" for the locked class select is a statement of fact (`This zone has N
    active slots, so its class cannot change.`), because no screen can deactivate a slot (§3).
  - §10's three race cases became six (§15 records why).

## 3. Deferred

Out of scope by design (spec §14):
- Clearing a retired node's retained topics.
- Click-to-place on the lot plan, and an overlap check between bays.
- A `tag_mismatch` filter on the sessions list.
- The startup race: a backend that was down for longer than the offline window can sweep live
  nodes offline before their next heartbeat arrives.
- A slot class that differs from its zone's.
- The LED board's per-class `BoardDisplay` payload (backlog group I).

Found by the reviews:
- **No screen can deactivate a slot.** Only the API can, so a zone that has slots cannot change
  class from the dashboard. An Active toggle on the Zones page's slot rows would fix it.
- **A future-dated heartbeat pins `last_seen`.** `last_seen` only moves forward and has no upper
  bound, so one heartbeat with a far-future `ts` blocks the offline sweep until real time catches
  up. Fix: cap the stored `last_seen` at the server's time plus a tolerance.
- **The Zones page's sonar node select lists only nodes that are not retired.** An inactive slot
  still wired to a retired node shows no matching option.
- **A reactivation reads the slot unlocked.** `patch_slot` takes `is_active` and `sonar_node_id`
  from a plain `get`, so three concurrent actors (deactivate, retire, then a stale reactivate) could
  bring a slot back onto a retired node.
- **`node_lifecycle` mixes pure helpers with async database and Redis code,** so the seed's import
  of `describe_users` pulls in `app.core.bus`. Split the pure part out if it ever matters.
- **The seed cannot tell who retired a node.** A node the seed retired, which `nodes.yaml` later
  lists again, prints `left retired by an operator`.
- **`api.d.ts` types `ZonePatch.accepts` as nullable,** while the API answers 422 for `null`. The
  page never sends `null`.
- **`platform/backend/openapi.json` is not git-ignored,** although the plan said it was. Every
  `REGEN` leaves it untracked, and each task deleted it by hand. Add it to `.gitignore`.
- **The Devices page has no in-flight guard** on Retire and Restore. A double click sends a second
  POST, whose 409 overwrites the success note.
- **The Zones page:**
  - the class select is enabled for a moment while the slots load (the API's 409 still guards it);
  - the Plan position card's save messages go to the status bar at the top of the page;
  - a failed lot-map fetch leaves the preview showing only the edited quad;
  - the page grew by about 230 lines and is worth splitting into components;
  - it was checked with `tsc`, the node tests and `next build`, never in a browser.
- **Test gaps, each low risk:**
  - 0005's scenario has no registered card without a vehicle, and no alert that fails one
    predicate (wrong `entity` or `kind`).
  - The replayed-LWT test has no slots, so "slots go UNKNOWN" is covered only through `_announce`.
  - Race case 11 does not assert that the history row was written.
  - A refused retire is not checked for side effects, and the retire event's `node_id` is not
    asserted.
  - No test PATCHes a valid plan position onto an existing slot, or checks that a PATCH without
    `map_polygon` leaves it alone.
  - The plate correction is tested only for a `tag_mismatch` that flips from true to false.
  - Race case 16 builds the slot create's lock by hand, so no test shows `create_slot` holds the
    zone lock through its insert (case 15 covers its `FOR SHARE`).
  - Race cases 13, 14 and 16 read `response.json()["detail"]` before comparing, so a lock
    regression shows as `KeyError: 'detail'` rather than a status mismatch.
  - The node tests do not assert `STATUS_LABEL` or `STATUS_TONE`, and one review-badges test feeds
    the all-false baseline.
  - The seed's leftover used only by an inactive slot, its combined zone-and-slot wording, and its
    second-run silence are untested.
  - No test pins that the model's `index=True` name equals the migration's `ix_sessions_exit_ts`.
- **Cosmetic:** the migration-vs-models test still says "0001 or 0002" in its messages; two helpers
  have untyped parameters; `sort_key`'s ranks are bare numbers; a comment in `node-status.ts` is
  cryptic; the Zones page duplicates its class select and coordinate inputs, and keeps its own
  `Point` type.

## 4. Accepted as is

- **0005's backfill makes three passes over `sessions`.** It takes well under a second at 20 096
  rows.
- **A slot create naming an unknown zone and an unknown node answers the node's 404 first,**
  because the node is checked before the zone is locked.
- **A node first heard of through an LWT keeps `last_seen` null,** so Devices shows it as
  `not seen yet` until its first heartbeat.
- **A correction that empties `plate_in` clears `tag_mismatch`:** with no plate there is no
  mismatch to claim.
- **`NODE_CHIP.retired` on the overview is unreachable,** since the default node list leaves
  retired nodes out. The exhaustive `Record` needs it.
- **An open browser tab from before the rollout** loses only the tag line and the tag badge until
  it reloads. The old Zones page had no zone form, so it cannot post a zone without a class.
- **The test counts grew past the plan's** by one backend test (`tests/test_logging.py` covers
  every app module, and Task 3 added one) and three `db` tests (Task 4's review and the fix wave).
