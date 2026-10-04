# Plan 2c-3 follow-ups: session and card rules, and concurrency

This file lists what plan 2c-3 deliberately left undone, and what the merge still needs. The plan
is `docs/superpowers/plans/2026-09-26-session-rules-and-concurrency-2c3.md`, and its spec is
`docs/superpowers/specs/2026-09-26-session-rules-and-concurrency-2c3-design.md`.

The items come from the ten task reviews, the final whole-branch review, and its fix wave. The
execution ledger that recorded them lived in a git-ignored workspace; this file is where they
survive.

## 1. After the merge

Nothing on the live stack changed during the plan. It runs the old code until step 3.

1. **Merge.** Call `ExitWorktree` with `action: "keep"`, then merge from the main checkout (a
   fast-forward: `main` has not moved since the branch started). Run
   `D:/SmartParkingLot/platform/.venv/Scripts/python.exe D:/SmartParkingLot/platform/check.py` on
   the merged `main`: every gate passes.
2. **Remove the worktree and its branch.** No throwaway database container is left
   (`docker ps -a --filter name=spl-check-db-` prints nothing).

   ```bash
   git -C D:/SmartParkingLot worktree remove D:/SmartParkingLot/.claude/worktrees/session-rules-2c3
   git -C D:/SmartParkingLot branch -d session-rules-2c3
   ```
3. **The live stack, only with the user's OK.** Rebuild and recreate the backend, wait for
   `/health`, then restart the mock, so that its startup reset retires whatever the backend's
   restart stranded. Read both logs. The broker, redis and the database are not touched; there is
   no migration and no seed.

   ```bash
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml up -d --no-deps --build backend
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml restart mock
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml logs --tail 40 backend
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml logs --tail 20 mock
   ```

   - The new settings check passes on the live `.env`: `CARD_NOT_RETURNED_AFTER_H` is 24, and
     `SIM_OPEN_SESSION_MAX_H` and `DB_LOCK_TIMEOUT_MS` are unset, so their defaults (2 and 5000)
     apply.
   - After the rebuild, compare the image's library versions with the host venv's: redis 8.1.0,
     fastapi 0.141.1, starlette 1.6.0, SQLAlchemy 2.0.52, asyncpg 0.31.0. The branch relies on
     behaviour in each (§3, "Redis versions").
4. **Registered tags the old sweep blocked.** The new sweep never blocks a tag, and it never
   unblocks one either. List them, read-only:

   ```bash
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml exec -T db psql -U spl -d spl -c "SELECT uid, blocked_reason FROM cards WHERE kind = 'registered' AND blocked_reason LIKE 'Not returned;%'"
   ```

   Unblocking one is a write to `spl`, and the user makes it from `/admin/cards`.
5. **Memory.**
   - The mock-restart note: the mock now retries its reset only after a connect error. After a
     read timeout or an error reply it starts at once, and the backend's hourly sweep retires the
     old sessions.
   - A new note: the backend has had a 5 s `lock_timeout` since 2c-3. A 503 `The record is busy`,
     or `ingest failed` with a lock-timeout error, means a lock is stuck. Around the daily retention
     run, that points to a table lock rather than a row. The not-returned sweep no longer blocks a
     registered tag.

## 2. For 2c-5 (the docs 01–07 amendments)

*Resolved 2026-10-04 by plan 2c-5 (`docs/superpowers/specs/2026-10-04-docs-amendments-2c5-design.md`): the docs items in §3, §4 and §7 of that spec, the spec notes in its §9.*

- **FR-2.4.** Its acceptance ("the card is auto-blocked") holds for guest cards only; a registered
  tag gets the alert and stays active. Doc 01's "Card not returned" row changes the same way.
- **FR-2.3:** a lost card is refused at entry, as a blocked card is.
- **Spec 2026-09-17 §3.2:** a class the snapshot does not list counts as 0 free, so its lanes close
  (D3).
- **Spec 2026-09-09 §5.1:** the overnight guard tries two exits, 23:59:59 and exactly `night_from`
  (D4).
- **Spec 2026-09-18 §3.3 and §4:** the reset's order, its audit detail `{abandoned, to_close}`, and
  the mock's retry rule.
- **This plan's own spec:**
  - The §4.1 row for `_find_pending` should say what the code's docstring now says: the tap binds
    the next-newest PENDING capture at that gate, and only when none is left does it count as one
    with no capture.
  - §4.4's "a hung Redis blocks forever" holds only for redis-py older than 8.
  - §4.4's table and §10's risk row consider only row locks (§3 below).

## 3. Deferred

Out of scope by design (spec §11):
- The mock's traffic robustness (backlog group H). Persisting mock journeys stays dropped.
- The Review page's plate comparison and review badge, which go to 2c-4. **Resolved in plan 2c-4**
  (spec 2026-10-01 §5.3).
- 2c-1's tooling follow-ups.
- A `statement_timeout`, and locking card rows for operator edits.
- An alert when a lost card comes back at an exit.
- The force-close PATCH's audit row, which still commits after `finalise` has committed the close.
- Deriving the mock's `CARD_REST_S` from `SIM_OPEN_SESSION_MAX_H`.

Found by the reviews:
- **A flat PATCH on a block policy.** `{"mode": "flat"}` on a block policy saves a flat policy that
  charges 0, where the old strict body answered 422 `flat_fee: required`. A block policy stores
  `flat_fee` as 0 because the column is NOT NULL, and the merge picks that 0 up. Only a hand-written
  API call can do this. Fix: in `patch_fee_policy`, take the saved `flat_fee` as None unless the
  saved mode is FLAT.
- **Redis versions.**
  - redis-py 8.1 gives every connection a 5 s default socket timeout. The subscription client's
    blocking `listen()` never times out only because 8.x special-cases it.
    `tests/test_redis_clients.py` checks only that no timeout was passed.
  - The command client's 2 s bound relies on `from_url` leaving 8.x's default retries off.
  - `platform/backend/Dockerfile` installs the newest versions at build time. Pin a tested range.
- **The lock timeout covers every lock wait, not only row locks.**
  - The daily TimescaleDB retention job, queued behind a long export, can make other reads of old
    data answer 503. The seed's `--reset` can too.
  - A gate capture whose insert times out during ingest is lost: its event_id is already marked
    seen. The tap then opens a session with no plate, which needs review.
- **Row locks are held across `raise_alert`'s inline Redis publish**, in `sweep_abandoned` and the
  24-hour sweep. With a hung Redis, three or more alerts in one run outlast a concurrent writer's
  5 s lock timeout. Fix: publish alerts after the commit. That touches every `raise_alert` caller.
- **A hung Redis still slows ingest.** Each message can pay several 2 s timeouts. A short circuit
  breaker in `bus.py` would keep ingest flowing.
- **Two bulk UPDATEs lock their rows in scan order, not id order:** `sweep_abandoned` and the
  reset's PENDING step. A deadlock between them is possible in theory. It would be a 500 that the
  mock logs, after which the mock starts.
- **An explicit `null` on a PATCH field that cannot be null still answers 500.** This is
  pre-existing, and affects a slot's `code`, `is_active` and `primary_source`, a zone's `name`, and
  a card's `status`.
- **Test gaps, each low risk:**
  - Race case 1's fee assertion proves nothing, because `fresh_db` empties `fee_policy`. The other
    assertions catch the regression.
  - `wait_until_blocked_by` does not watch the path's task. A path that fails before reaching the
    lock costs the full 10 s, and its exception is lost.
  - The lock on `_find_pending`'s `session_id` lookup is untested. The mock never sends a
    `session_id`.
  - The not-returned sweep's skip of an already-blocked card is not re-tested.
  - Race case 6 cannot tell a lock timeout from another fast failure. Fix: assert that the logged
    exception's SQLSTATE is 55P03.
  - The error net's logged constraint name is untested. Fix: add a caplog check to race case 7.
  - The seed's `bound to no vehicle` message is untested; no API can reach it.
  - There is no database test of `DB_LOCK_TIMEOUT_MS=0`, which Postgres defines as no limit.
- **One red intermediate commit.** The contract gate is red at `e08c9c2` alone. Task 6 changed
  `create_slot`'s docstring, which is an OpenAPI description, and its steps did not run the
  contract gate. `e432187` regenerated `api.d.ts`. A plan step that edits a route's docstring
  should run the contract gate.

## 4. Accepted as is

- **`populate_existing` is not pinned by a test.** Every locked read runs in a fresh session or
  after a rollback.
- **The overnight guard now runs `compute_fee` up to 2,880 times,** only when an admin saves a
  policy.
- **Race case 6 writes its `connect_args` by hand**, and `FakeSession`'s docstring wraps
  differently from the plan's text.
- **`_operator_change` assumes the card's vehicle exists.** The `fk_cards_vehicle_id` foreign key
  guarantees it.
- **The mock's `until_stopped` cancels the losing task without awaiting it.** The callers' next
  `await`, or `asyncio.run`'s shutdown, finishes it.
- **The mock's `main` sets `stop` when the seed check fails**, so it never connects after one.
  That was a ruling during Task 9. An early `return 0` would read more plainly.
- **Task 5's two commits were squashed into `f6fa9a7`,** with an identical tree. Every commit on
  the branch passes its gates, except `e08c9c2`'s contract gate (§3).
- **`tests/test_db_races.py` holds its cases in the order the tasks added them:** 1 to 6, 9, 7, 8
  and 10. Each section's heading names its case number.
