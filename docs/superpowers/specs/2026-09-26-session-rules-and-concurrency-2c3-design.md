# Plan 2c-3: session and card rules, and concurrency (design)

**Date:** 2026-09-26
**Series:** plan 2c. 2c-2 (the lot-plan redesign) merged on 2026-09-24 as `bbbcfe9`, and 2c-1 (one
command for every check) on 2026-09-25 as `ed93d3c`. After 2c-3 come 2c-4 (node lifecycle and
migration 0005) and 2c-5 (docs), in that order.
**Status:** design approved in brainstorming on 2026-09-26. The implementation plan is
`docs/superpowers/plans/2026-09-26-session-rules-and-concurrency-2c3.md`; §12 records the
clarifications made while writing it.
**Amended by:** `docs/superpowers/specs/2026-10-04-docs-amendments-2c5-design.md` (§4.1, §4.4, §10)

---

## 1. Goal and scope

The reviews of plans 2a and 2b left three kinds of work open:
- **Session and card rules** that were each waiting on a product decision.
- **Concurrency holes** in the session engine, the mock's startup reset and the mock's shutdown.
  Two paths can change the same session at once, and a stuck row lock or a hung Redis can hang the
  backend.
- **API routes that answer a constraint failure with a 500.**

2c-1 put gates around this code. 2c-3 makes the decisions and the fixes.

What changes:
- four rules (§2, §3.1, §3.2)
- one PATCH body (§3.3)
- a locking rule and a reordered reset (§4.1 to §4.3)
- timeouts, so a stuck row lock or a hung Redis cannot hang the backend (§4.4)
- the mock's retry rule and its shutdown (§4.5)
- API error answers (§5)
- the seed, and one settings check (§6)

What does not change:
- There is no migration and no new enum value.
- There is one new contract model, `FeePolicyPatch`. Only `api.d.ts` regenerates.
- No hand-written frontend code changes.

### Decisions taken in brainstorming

The scope is the rules plus concurrency. The mock's traffic robustness stays out (§11).

| # | Decision |
|---|---|
| D1 | **A lost card is refused at entry** exactly as a blocked card is. It reuses the `CARD_BLOCKED` reject reason and the `card_blocked` alert kind, so the contract does not change. The message says "Lost card". The card stays lost. |
| D2 | **A registered tag inside for more than 24 h** gets one `card_not_returned` warning per session and is never blocked. Guest cards keep the alert and the automatic block. |
| D3 | **A class with no active bays closes its lanes.** A class missing from a per-class snapshot counts as 0 free. |
| D4 | **The overnight guard is exact:** it also tries an exit at `night_from`. A night rate below the base rate stays allowed. |
| D5 | **A patch model:** `FeePolicyPatch`, every field optional, no mode validator. The route merges it onto the saved policy and validates the whole. |
| D6 | **The seed extends D4 to both open cases.** It never rebinds a fleet tag an operator has changed. |
| D7 | **A stuck backend fails fast:** a database lock timeout and Redis timeouts. The mock retries the reset only while the backend is unreachable. |
| D8 | **Race tests use real lock contention** on separate database connections. |

### Sources

The backlog map of 2026-09-19 (groups C and D, plus the error items) and the follow-ups docs:

| Item | Where it comes from | Section |
|---|---|---|
| Reject cards marked lost at entry | spec 2026-09-17 §11 | §2.1 |
| The not-returned sweep blocks registered tags | 2b follow-ups §2 | §2.2 |
| A classed lane with no bays falls back to the lot-wide count | 2b follow-ups §2 | §3.1 |
| The overnight guard with a night rate below the base | 2b follow-ups §2 | §3.2 |
| PATCH validates the partial body before merging | 2b follow-ups §2 | §3.3 |
| `_close_exit` and the force-close take no row lock | 2b follow-ups §3 | §4.1 |
| The reset's PENDING step is read-then-write, as is `sweep_abandoned` | 2b follow-ups §3 | §4.1, §4.2 |
| The `sim.reset` audit row commits after the sessions | 2b follow-ups §3 | §4.2 |
| The close loop rolls back before it logs | 2b follow-ups §3 | §4.3 |
| A stuck backend keeps a restarting mock waiting forever | 2b follow-ups §3 | §4.4, §4.5 |
| The mock installs its signal handlers late; the reconnect sleep ignores stop | 2a follow-ups §4 (T7) | §4.5 |
| Constraint failures answered with 500, or with the wrong 409 | foundation follow-ups §6, 2a follow-ups §5, 2b follow-ups §3 (T3) | §5.1, §5.2 |
| The deprecated 422 name, and the undocumented model-level 422 `loc` | 2b follow-ups §3 (T1), 2c-1 follow-ups | §5.3 |
| `patch_session`'s return type; `internal.py`'s "does not exist" | 2b follow-ups §3 (T4, Types and UX) | §5.3 |
| Two operator cases a seed re-run still overwrites | 2c-1 follow-ups (D4) | §6.1 |
| `sim_open_session_max_h` is not validated | 2b follow-ups §3 (Config) | §6.2 |

---

## 2. Card rules

### 2.1 A lost card at entry (D1)

- **`_bind_entry` treats `CardStatus.LOST` as it treats `BLOCKED`.** The check sits where the
  blocked check is, before anti-passback and the capacity check. For a lost card:
  - the barrier stays shut
  - `gate_reject` is published with reason `CARD_BLOCKED`
  - a WARNING alert of kind `card_blocked` is raised, with entity `card` and the message
    `Lost card <uid> presented at <gate>`
  - no session is opened, and the card is not changed

  A blocked card keeps its message, `Blocked card <uid> presented at <gate>`.
- **The exit does not change.** A lost card that closes an open session at the exit closes it
  normally. `finalise` releases only `IN_USE` cards, so the card stays lost until an operator
  clears it.
- **Operators** mark a card lost, and clear it, with the existing `PATCH /api/v1/cards/{uid}`.

### 2.2 Cards not returned (D2)

`sweep_cards_not_returned` looks at each OPEN session whose entry is older than
`card_not_returned_after_h`. What it does depends on the session's card:

| The session's card | Today | 2c-3 |
|---|---|---|
| none, or not in `cards` | skipped | skipped |
| `BLOCKED` | skipped | skipped |
| `LOST` | blocked, with an alert | skipped: an operator has already taken it out of service |
| a registered tag, any other status | blocked, with an alert | one alert per session; never blocked |
| a guest card, any other status | blocked, with an alert | blocked, with an alert (unchanged) |

- **One alert per session.** A registered tag's session is skipped when a `card_not_returned` alert
  with entity `card` and that tag's uid already exists, dated at or after the session's entry. The
  alerts table is the marker, so there is no new column and no migration.
- **The alert** is a WARNING of kind `card_not_returned` with entity `card`, so the dashboard's
  "View card" link works. The message is
  `Registered tag <uid> has been inside for more than <h> h (session <id>); the tag stays active`.
- **Why a tag is not blocked.** A tag is permanent, and `finalise` never unblocks a card. So a
  blocked tag would refuse its own vehicle at the next entry until an operator acted. A blocked guest
  card is only kept out of circulation, which is what FR-2.4 is for.
- The function returns the number of alerts it raised.
- The sweep locks the rows it reads (§4.1).

---

## 3. Entry capacity and fees

### 3.1 A class with no active bays (D3)

`free_for_class(snapshot, lane)` answers:

| The lane | The snapshot | The free count used |
|---|---|---|
| has no class | any | the lot-wide `free` |
| has a class | a `classes` list that names the class | that class's `free` |
| has a class | a `classes` list without the class, or an empty one | **0**: the lane closes |
| has a class | no `classes` list at all | the lot-wide `free` |

- `availability.summarise` leaves a class out of the snapshot when the class has no bays, for
  example after an operator deletes or deactivates all of them. Today that lane then admits cars
  against free motorbike bays.
- The refusal is the existing one: reason `LOT_FULL`, alert `rejected_full`, message
  `Entry refused at <gate>: no free <class> bay`.
- The last row only covers a snapshot cached by a backend older than plan 2b. `summarise` always
  writes the list.

### 3.2 The overnight guard (D4)

- **`same_day_max_fee(policy)` tries two exits** for every entry minute of the reference day:
  23:59:59, and exactly `night_from` when the policy has one.
- **Why these two.** For a fixed entry, a same-day fee is the base or night rate plus the overtime
  blocks after the curfew.
  - Overtime never falls as the exit gets later.
  - The rate changes once, when the night rate starts. Under the EXIT and OVERLAP bases that is an
    exit after `night_from`.
  - So the fee never falls on either side of that step. Its maximum is either the last exit before
    the step (exactly `night_from`, which is not yet night) or the last exit of the day.
  - Under the ENTRY basis the night rule depends only on the entry, so 23:59:59 alone would do.
    Trying `night_from` as well is harmless.
- **A night rate below the base rate stays allowed.** Only the ceiling that `overnight_fee` must
  exceed becomes exact.
- The existing tests keep their values. Their motorbike fixture's night rate (3 000) is above its
  base (2 000), so its ceiling stays 33 000.

### 3.3 `PATCH /api/v1/settings/fee_policy/{id}` (D5)

- **A new `FeePolicyPatch`** in `sp_schemas/api.py` has every `FeePolicyIn` field. Each one is
  optional with the default `None` and keeps the same per-field limits (lengths, `ge`, `le`). There
  is no model validator.
- **The route takes `FeePolicyPatch`.** It merges `model_dump(exclude_unset=True)` onto the saved
  policy and validates the merged whole as a `FeePolicyIn`, as it does today. Spec 2026-09-17 §4.5
  always said so; the body model was simply stricter.
- **A field sent as `null`** clears a nullable field. For a field that cannot be null (`name`,
  `mode` and the like), the merged validation answers 422 at `["body", "<field>"]`.
- Errors keep today's shape (§5.3).
- `api.d.ts` regenerates, and the `contract` gate checks it. The fee editor still sends the whole
  policy, which the new body accepts, so its code does not change.

---

## 4. Concurrency

### 4.1 The locking rule

A change to a session's status reads the row with `SELECT … FOR UPDATE` (with
`populate_existing`), checks again that the row has the status it expects, and writes the change in
the same transaction. The two bulk steps are single `UPDATE` statements instead, which check the
status themselves.

| Path | Change | How | When the check fails |
|---|---|---|---|
| entry (`_find_pending`) | PENDING → OPEN | the PENDING row `FOR UPDATE`, on both lookups: by `session_id`, and the newest at the gate | as when no capture matched: the existing FR-1.5 path opens a session with no plate, which needs review |
| exit (`_close_exit`) | OPEN → CLOSED, or held on a mismatch | the card's OPEN row `FOR UPDATE` | `NO_OPEN_SESSION`, as for any card with no open session |
| operator (`PATCH /api/v1/sessions/{id}`) | PENDING or OPEN → FORCE_CLOSED, and the other edits | the row `FOR UPDATE`, before anything changes | 409 `Session is already <status>` (today's answer) |
| the 24-hour sweep | blocks a guest card, or alerts | the overdue OPEN rows `FOR UPDATE`, in id order | the row is not returned, so nothing is done |
| `sweep_abandoned` | PENDING → ABANDONED | `UPDATE … WHERE status = 'pending' AND created_at < <cutoff> RETURNING id`, then one alert per returned id | the row is not updated, and there is no alert |
| the reset's PENDING step | PENDING → ABANDONED, simulated only | `UPDATE … WHERE status = 'pending' AND sim RETURNING id` | the row is not updated |
| the simulated close (hourly sweep and reset) | OPEN → FORCE_CLOSED | per row, `FOR UPDATE` and check (already so) | skipped (already so) |

- **What it fixes:**
  - An exit that read a simulated session before the sweep or the reset locked it can finalise it a
    second time. That overwrites FORCE_CLOSED with CLOSED plus a fee, and sends a second
    `session_closed`. A force-close can race an exit the same way.
  - The 24-hour sweep can block a card whose session closed a moment before.
  - `sweep_abandoned` or the reset can overwrite an entry that bound the session a moment before.
- **Lock order.** The session row comes first, then the card row. No path takes them the other way
  round. Postgres breaks any other deadlock by failing one transaction, and its caller logs it
  (§4.4).
- **Not locked:**
  - Operator edits to a card (`PATCH /api/v1/cards/{uid}`). The last write wins, as today.
  - The linker's slot updates. They change other columns.

*Amended 2026-10-04 (plan 2c-5): when the PENDING capture `_find_pending` chose is no longer PENDING once its lock is held, the tap binds the next-newest PENDING capture at that gate inside the window; only when none is left does it count as a tap with no capture (the 2c-3 follow-ups §2).*

### 4.2 The reset, reordered

`POST /api/internal/sim/reset` (spec 2026-09-18 §3.3) becomes three steps:
1. **One transaction, committed before any session is closed.** It holds:
   - the PENDING step (§4.1)
   - the ids of every OPEN simulated session, in id order
   - the `sim.reset` audit row, with the detail `{"abandoned": <n>, "to_close": <m>}`
2. **Each listed session then closes on its own,** as today: locked, checked, finalised as
   FORCE_CLOSED with no fee, and committed.
3. **The reply is unchanged:** `{closed, abandoned, failed}`, and so is the log line.

What the order buys:
- **The audit row cannot go missing.** It commits first, with the abandonments. Today it commits
  last, after the sessions.
- **A late reset cannot retire the new run's sessions.** Only sessions that existed at the first
  commit are touched, and the mock starts its first journey only after the reset has answered or
  failed (§4.5).

The route hands its audit step to the engine, so the engine's first commit carries the audit row
and the engine still never imports the API's audit helper. Callers other than the route, such as the
database scenarios, pass no audit step. The hourly simulated sweep uses the same close step, with
its `entered_before` cutoff.

### 4.3 The close loop

The loop that closes simulated sessions logs a failed session before it rolls back. Today a rollback
that raises loses the failing id and ends the loop without a word.

### 4.4 Failing fast (D7)

**The database lock timeout.** A new setting, `DB_LOCK_TIMEOUT_MS`, is passed to both backend
engines as each connection's `lock_timeout`. It is an int ≥ 0, with the default 5000; 0 means no
limit, as in Postgres. A statement that waits longer than that for a lock fails with SQLSTATE
`55P03`.
- Row locks in this backend last milliseconds, so a 5 s wait means something is stuck.
- Alembic and the seed use their own synchronous engines and are not affected.
- There is no `statement_timeout`: exports and statistics can legitimately run long.

What a lock timeout does to each caller:

| Caller | Outcome |
|---|---|
| an HTTP request | 503 (§5.2) |
| MQTT ingest | The handler raises. `ingest failed` is logged with the traceback, and that message is dropped. A card tap can be repeated, and the next slot reading replaces a lost one. The ingest loop handles one message at a time, so this is also what stops one stuck lock stalling all of ingest. |
| a scheduler job | logged by `_guarded`; three failures in a row escalate, as today |
| the reset, for one session | that session counts as failed and stays OPEN for the hourly sweep; the reset still answers |
| the reset's first transaction | the reset answers 503 and retires nothing |

**The Redis timeouts.**
- The command client gets a `socket_connect_timeout` and a `socket_timeout` of 2 s. Every command
  already carries on when Redis fails (publish, the snapshot, the dedupe check, ping), but today a
  Redis that hangs blocks them forever.
- Subscriptions (`bus.subscribe`, which feeds the WebSockets) get a separate client with the connect
  timeout and no read timeout. So an idle subscription is never cut off, whichever redis-py version
  is installed (the pin is `redis>=5.2`).
- `close_redis` closes both clients.

*Amended 2026-10-04 (plan 2c-5): "a Redis that hangs blocks them forever" holds only for redis-py before 8; from 8 on, every connection has a default socket timeout. The lock timeout covers every lock wait, not only row locks: the daily retention job queued behind a long export, or the seed's `--reset`, can make other statements fail on it too (a 503 for a request) (the 2c-3 follow-ups §2, §3).*

### 4.5 The mock

- **The reset is retried only while the backend is unreachable.** `retire_previous_run` retries on
  `httpx.ConnectError` and `httpx.ConnectTimeout`, and on nothing else. Those errors mean the request
  never reached the backend, so repeating it is safe.
  - Any other failure, a read timeout included, is logged once
    (`… left to the backend's hourly sweep`), and the mock starts. Repeating a request that the
    backend may still be running would pile work onto a backend that is already slow.
  - Replies are handled as today: 401, 404, any other status, and the counts.
- **Signal handlers go in first.** `main` creates the stop event and installs the SIGINT and SIGTERM
  handlers before it does anything else.
  - `wait_until_seeded` and `retire_previous_run` take the event. Their waits end at once on stop,
    and an HTTP request in flight is abandoned when stop fires.
  - If stop fires before the first broker connection, `main` returns 0 without connecting.
  - The pause before a reconnect waits on stop for `RECONNECT_S` instead of sleeping.

  Today a SIGTERM during the seeding wait or the reset waits out Docker's grace period and ends in a
  SIGKILL, and the reconnect sleep ignores stop.

---

## 5. API errors

### 5.1 Check first

| Route | Check | Answer |
|---|---|---|
| `POST /api/v1/zones`, `PATCH /api/v1/zones/{id}` | `node_id` is not null and names no node | 404 `Node <id> not found` |
| `POST /api/v1/slots` | `zone_id` names no zone | 404 `Zone <id> not found` |
| | `sonar_node_id` is not null and names no node | 404 `Node <id> not found` |
| | the code is taken | 409 `Slot code '<code>' already exists` (today's message) |
| `PATCH /api/v1/slots/{id}` | the code changes to one that is taken | 409, the same message |
| | `sonar_node_id` is not null and names no node | 404 `Node <id> not found` |
| `POST /api/v1/cards` with a registration, `PUT /api/v1/cards/{uid}/registration` | the plate is new | the vehicle row is made with `INSERT … ON CONFLICT (plate_norm) DO NOTHING`, then read |

- **Today:**
  - an unknown `node_id` on a zone is a 500
  - `create_slot` calls every constraint failure a duplicate code, a missing zone included
  - `patch_slot` handles none, so a duplicate code is a 500
  - two registrations of one new plate race to a 500
- **404 for a body that names a missing record** follows `evaluation.py`'s `No slot with code …`.

### 5.2 One net for the race windows

`app/api/errors.py` registers two exception handlers on the app:
- **A unique or foreign-key violation** (an `IntegrityError` with SQLSTATE `23505` or `23503`)
  answers 409 `This conflicts with a change saved at the same time. Reload and try again.` It logs a
  warning that names the constraint, not the values.
- **A lock timeout** (a database error with SQLSTATE `55P03`) answers 503
  `The record is busy. Try again in a moment.`
- **Anything else** stays a 500, with its traceback logged, as today.

The checks in §5.1 give the precise answers. The net catches what slips between a check and the
commit, for example two registrations binding different tags to one vehicle at the same moment
(`uq_cards_registered_vehicle`).

### 5.3 Small fixes

- **The 422 constant.** `UNPROCESSABLE = 422` and the `unprocessable(errors)` helper, moved from
  `admin_misc.py`, live in `app/api/errors.py`. They replace the three uses of
  `status.HTTP_422_UNPROCESSABLE_ENTITY`. Starlette deprecates that name, and its replacement,
  `HTTP_422_UNPROCESSABLE_CONTENT`, is missing from the Starlette versions `fastapi>=0.115` allows,
  so neither name is used.
- **The 422 `loc` contract.** The docstrings of `FeePolicyIn` and `FeePolicyPatch` say that a
  model-level error has `loc ["body"]` and a message that starts with the field's name. That is how
  the settings page places it.
- **`patch_session`** returns `SessionOut`. If the final read finds no row, which cannot happen
  today because there is no delete endpoint, it answers 404 instead of returning `None`.
- **`internal.py`.** `require_sim_token`'s docstring says the route answers 404 when
  `SIM_CONTROL_TOKEN` is unset, instead of saying that it does not exist (a GET gets 405).

---

## 6. The seed and the settings

### 6.1 The seed (D6)

`seed_fleet` checks each member of the demo fleet in this order:

| # | Check | The seed |
|---|---|---|
| 1 | the fleet vehicle has a registered tag other than the fleet tag | leaves both alone and prints the D4 line (as since 2c-1) |
| 2 | the fleet tag is a guest card | leaves the card and the fleet vehicle alone |
| 3 | the fleet tag is registered to another vehicle, or to none | leaves the card and the fleet vehicle alone |
| 4 | otherwise: the fleet tag does not exist yet, or is registered to its own fleet vehicle | creates or updates the tag and the vehicle (as today) |

- **Rows 2 and 3 print one line each:**
  `fleet: <plate> left as is: its fleet tag <uid> is now <what>`. `<what>` is `a guest card`,
  `bound to <other plate>` or `bound to no vehicle`.
- **Row 1 comes first** (§12), so the D4 line and its 2c-1 test stand. Two fleet tags swapped
  between two fleet vehicles meet row 1 twice.
- The summary line still counts the members bound.
- The docstring loses its "not covered yet" paragraph.
- `--reset` empties cards and sessions first, so it still rebuilds everything.

### 6.2 The settings

- **A model validator on `Settings`** refuses to start the backend unless
  0 < `sim_open_session_max_h` < `card_not_returned_after_h`. The message names both settings.
  Today nothing stops a 0, or a value that lets `sweep_cards_not_returned` block a simulated card
  before the simulated sweep has closed its session.
- **`DB_LOCK_TIMEOUT_MS`** (§4.4) must be ≥ 0. It goes in the Postgres section of `.env.example`,
  with its default and a one-line comment.
- **The mock's `CARD_REST_S`** (3 h) still assumes the 2 h default; `journeys.py` already says so.

---

## 7. Testing (D8)

Every new test runs under `check.py`: unit tests in the fast gates, database tests in
`--only db`.

### 7.1 Unit tests

- **`free_for_class`:** the four rows of §3.1.
- **`same_day_max_fee`:** a policy with a base of 5 000, a night rate of 3 000 from 18:00 (EXIT
  basis) and no curfew has a ceiling of 5 000, so an overnight fee of 4 000 is refused. The old
  guard's ceiling was 3 000, and it let that fee through. The ENTRY basis keeps its ceiling.
- **`FeePolicyPatch`:** an empty body is valid. A partial flat policy (mode `flat` without
  `flat_fee`) is valid as a patch. The per-field limits still apply. It has exactly
  `FeePolicyIn`'s fields.
- **`Settings`:** a `sim_open_session_max_h` of 0, one equal to `card_not_returned_after_h` and one
  above it are all refused, and so is a `DB_LOCK_TIMEOUT_MS` below 0.
- **The Redis clients:** the command client carries both timeouts, and the subscription client has
  no read timeout.
- **The error net:** synthetic unique, foreign-key, not-null and lock-timeout errors answer 409, 409,
  500 and 503.
- **The mock** (`tests/test_mock_reset.py`):
  - a connect error and a connect timeout are retried until the backend answers
  - a read timeout and a remote protocol error are logged once, and the mock starts
  - stop set during the seeding wait, during the reset request or during the retry pause returns at
    once
  - `main` installs the handlers before it waits

### 7.2 Database tests

- **A lost card** is refused at entry with reason `CARD_BLOCKED` and a `Lost card` alert. No session
  is opened and the card stays lost. A blocked card's message is unchanged.
- **The 24-hour sweep:**
  - a guest card is blocked, with an alert
  - a registered tag gets an alert on the first run and none on the second, and stays in use
  - a lost card is left alone, with no alert
- **A lane whose class has no active bays** is refused as full.
- **A partial fee-policy PATCH** works through the API: it keeps the saved fields, and a merge that
  ends invalid answers 422 at the field.
- **The 404s and 409s** of §5.1, for zones, slots and cards.
- **The seed's two operator cases.** A swapped pair of fleet tags, and a fleet tag turned back into a
  guest card, both survive a re-run without `--reset`, each with its warning line.
- **The reset:**
  - its first commit holds the abandonments and the audit row, which the test shows by making the
    close step fail
  - a simulated session created after the reset has listed its sessions is left OPEN
- **The lock timeout:** `SHOW lock_timeout` on a backend connection answers `5s`.

### 7.3 Race tests

The race tests go in `tests/test_db_races.py`, marked `db`. Each test:
1. **Connection A**, the holder, takes the row lock the path under test needs, or makes the competing
   change without committing.
2. **The path under test** runs as an asyncio task on connection B, or through the API.
3. **A third connection** polls `pg_locks` with `pg_blocking_pids` until some backend is blocked by
   A's pid, ending its transaction after each look. The poll has a 10 s deadline and never sleeps
   for a fixed time. If nothing ever waits, the test fails; that is how a missing lock shows.
4. **A commits or rolls back.** B's task is awaited, and the outcome is checked.

| # | A holds, then commits | B runs | Expected |
|---|---|---|---|
| 1 | an OPEN simulated session, set to FORCE_CLOSED (as the reset would) | an exit tap for its card | rejected with `NO_OPEN_SESSION`; the session stays FORCE_CLOSED with no fee; B sends no `session_closed` |
| 2 | an OPEN session, set to CLOSED (as an exit would) | a force-close PATCH through the API | 409, and only one close |
| 3 | a PENDING session, set to ABANDONED (as `sweep_abandoned` would) | an entry tap at that gate | the tap opens a session with no plate, which needs review; the abandoned row stays abandoned |
| 4 | a PENDING session older than the timeout, set to OPEN (as an entry would) | `sweep_abandoned` | returns 0; no `session_abandoned` alert; the session stays OPEN |
| 5 | an overdue OPEN session, set to CLOSED with its card AVAILABLE (as an exit would) | `sweep_cards_not_returned` | the card stays available, with no alert |
| 6 | an OPEN simulated session, locked and not committed while B runs | the reset, after `SET lock_timeout = '500ms'` on B | `closed` 0 and `failed` 1, within about a second; once A rolls back, the session is still OPEN |
| 7 | a registered tag bound to vehicle V, inserted and not committed | a registration binding another tag to V | 409 from the net (`uq_cards_registered_vehicle`) |
| 8 | a vehicle with plate P, inserted and not committed | a registration of an existing guest card naming P | succeeds once A commits, bound to A's vehicle |
| 9 | a PENDING simulated session, set to OPEN with its card in use (as an entry would) | the reset | `abandoned` 0 and `closed` 1: the reset closes the session it now finds OPEN, and releases its card |

### 7.4 Tests that change

These pin today's behaviour, so they change with it:
- **`test_session_rules.py`,** `test_capacity_falls_back_to_the_whole_lot`: `{"free": 4, "classes": []}`
  with a motorbike lane now answers 0.
- **`test_availability.py`,** `test_a_class_with_no_bays_is_absent_rather_than_zero`: only its
  docstring, which describes the old fallback.
- **`test_sim_reset_route.py`:** the audit detail becomes `{abandoned, to_close}`, written before the
  closes.
- **`test_mock_reset.py`:** the connect-error retry test stays. The read-timeout test is new (§7.1).
- **`test_db_seed.py`:** the D4 test stays, and the new cases join it.
- **`db_scenarios/sim_reset.py`** keeps its calls, because the audit step is optional (§4.2). Its
  audit-detail check becomes `{abandoned, to_close}`.
- **`db_scenarios/fee_policies.py`:** its PATCH bodies become `FeePolicyPatch`.

---

## 8. Rollout and acceptance

- **Acceptance:**
  - `check.py` passes all seven gates on the finished branch.
  - The `db` gate passes three runs in a row. That is the race tests' flakiness check.
  - **A mutation check.** On a scratch copy, never committed, each `FOR UPDATE` of §4.1 is removed in
    turn, and each single `UPDATE` is turned back into select-then-set. Each change makes its race
    test fail.
- **The live stack, after the merge and with the user's OK:**
  - Rebuild the backend image and recreate the backend, with
    `-f D:/SmartParkingLot/platform/docker-compose.yml` and `--no-deps`. Then restart the mock, so
    that its startup reset retires anything the backend's restart stranded. The broker is not
    touched.
  - Check the backend's log for startup errors, and the mock's log for its `retired …` line.
  - List the registered tags the old sweep blocked, read-only: `kind = 'registered'` and
    `blocked_reason` starting `Not returned;`. Unblocking them is a write to `spl`, and waits for the
    user's OK.
  - There is no migration and no seed.

---

## 9. Documentation

- **Made by this plan:**
  - The follow-ups docs mark their items resolved, with the commit: 2b follow-ups §2 and §3, 2a
    follow-ups §4 (T7) and §5, the foundation follow-ups §6, and the 2c-1 follow-ups (the D4 open
    cases and `HTTP_422`).
  - `.env.example` (§6.2).
  - A 2c-3 follow-ups doc at the end, as usual.
- **Handed to 2c-5,** because they amend the requirements or earlier designs:
  - FR-2.4's acceptance ("the card is auto-blocked") holds for guest cards; a registered tag gets
    the alert only. The same goes for doc 01's "Card not returned" row.
  - FR-2.3: a lost card is refused at entry, as a blocked card is.
  - Spec 2026-09-17 §3.2: a class missing from the snapshot counts as 0 free (D3).
  - Spec 2026-09-09 §5.1: the guard's two exits (D4).
  - Spec 2026-09-18 §3.3 and §4: the reset's order, its audit detail, and the mock's retry rule.
- **Memory:** the mock-restart memory gets the retry rule, and the live-stack notes get
  `DB_LOCK_TIMEOUT_MS`.

---

## 10. Risks

| Risk | Mitigation |
|---|---|
| The lock timeout fails a statement that would have succeeded | 5 s is about a thousand times a normal row-lock hold here. Each caller's outcome is defined (§4.4) and logged, and 0 turns the timeout off. |
| The new `FOR UPDATE` locks deadlock | One lock order, session then card (§4.1). Postgres fails one side of any deadlock, and its caller logs it. |
| The race tests are flaky | They wait for a backend that is really blocked (`pg_blocking_pids`), with a deadline, and never for a fixed time. Three `db` gate runs in a row are part of acceptance. |
| A Redis read timeout cuts the WebSocket subscriptions | Subscriptions use a separate client without one (§4.4). |
| A registered tag the old sweep blocked stays blocked | The rollout lists them, and unblocking waits for the user (§8). |
| The mock starts after a read timeout while the backend is still resetting | The reset touches only sessions that existed at its first commit (§4.2). |

*Amended 2026-10-04 (plan 2c-5): the first row's "row-lock hold" understates the case; the lock timeout also covers waits on table locks (§4.4's note).*

---

## 11. Out of scope

- **The mock's traffic robustness** (backlog group H): an outbox for publishes, logging dropped
  arrivals, the tick and `auto_close_s` assumptions, the session-id handoff, cancelling tasks after
  the client exits, and loop tracebacks. Also persisting mock journeys across a restart, which the
  startup reset makes unnecessary.
- **The contract-wave items,** which go to 2c-4: the Review page's plate comparison and its review
  badge.
- **2c-1's tooling follow-ups:** `check.py`'s lint coverage, the schemas job's untracked files, and
  the Ctrl+C window in `start_database`.
- **A `statement_timeout`, and locking card rows for operator edits.**
- **An alert when a lost card comes back at an exit.**
- **The force-close PATCH's audit row.** It still commits after `finalise` has committed the close:
  the same gap §4.2 closes for the reset. Closing it would mean `finalise` not committing for that
  caller, and it is left for a later plan.
- **Deriving the mock's `CARD_REST_S`** from `SIM_OPEN_SESSION_MAX_H`.

---

## 12. Clarifications made while planning (2026-09-26)

- **The seed's order (§6.1).** The D4 check comes first: a fleet vehicle with another registered tag
  prints the D4 line whether or not its fleet tag still exists. So 2c-1's line and test stand, and
  the new line covers a fleet tag that is a guest card, or bound elsewhere, while its own vehicle
  has no other tag.
- **The ninth race case (§7.3).** The reset's PENDING step gets a race test of its own, so §8's
  mutation check has a test for every single `UPDATE`.
- **The watcher (§7.3)** reads `pg_locks`, which is live. `pg_stat_activity` is a snapshot taken
  once per transaction.
- **The fee PATCH merge (§7.1, §7.2)** is tested through the API against the database. The route
  loads, switches off and flushes policies, so a stubbed session would have to re-implement
  SQLAlchemy.
- **The reset's lock-timeout case (§7.3, case 6)** passes on arrival: the close loop already locks
  each row and counts a failure. It pins the behaviour §4.4 relies on.
- **Test helpers.** The engine's recorded admin events become the `events` fixture in
  `tests/conftest.py`. The lanes, tags, captures, taps, users and API client that the database
  tests share move to `tests/db_helpers.py`.
- **§5.1's node check** is `require_node` in `app/api/deps.py`, shared by the zone and slot routes.
  `create_slot` drops its `IntegrityError` handler: the check answers a taken code, and a race is
  the net's (§5.2).
