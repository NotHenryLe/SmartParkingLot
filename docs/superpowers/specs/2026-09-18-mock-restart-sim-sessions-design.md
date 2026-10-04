# A mock restart retires its predecessor's sessions (design)

**Date:** 2026-09-18
**Parent spec:** `docs/superpowers/specs/2026-09-17-sessions-rfid-2b-design.md`. This document
amends its §3.5 and §6.4 (§9 below).
**Builds on:** plan 2b, merged to `main` at `3f39495`, and its follow-ups doc
`docs/superpowers/plans/2026-09-17-sessions-rfid-2b-followups.md`
**Status:** design approved in brainstorming on 2026-09-18; implemented by `docs/superpowers/plans/2026-09-18-mock-restart-sim-sessions.md`
**Amended by:** `docs/superpowers/specs/2026-10-04-docs-amendments-2c5-design.md` (§3.3, §4.1)

---

## 1. The problem

The mock keeps its journeys in memory (2b §6.4). A recreated mock container starts with an empty
lot and hands out guest cards from `SIMG0001` again. The previous process's vehicles, though, left
their sessions OPEN. On 2026-09-18 at 16:26Z, 69 open simulated sessions held 54 `SIMG` guest
cards and about 15 registered tags.

Every reused card is refused:
- **Backend.** `gate rejected reason=DUPLICATE_CARD`, plus a `duplicate_card` WARNING alert:
  "Card SIMGxxxx is already bound to open session N".
- **Mock.** "turned away … no OPEN for card …", after which the card rests for 3 h.

So one restart costs up to ~70 warnings and 15–20 minutes with no simulated entries. The orphans
stay OPEN until `sweep_open_sim_sessions` closes them. That sweep runs in the hourly slow loop and
closes sessions older than `sim_open_session_max_h = 2`, so an orphan can stay open for up to about
3 h after its vehicle entered. All that time the dashboard shows phantom sessions.

The ops runbook requires restarting the mock whenever the broker is recreated, so every such
restart hits this. Plan 2b's acceptance missed it because the mock started right after
`seed --reset`, when no session was open.

**Goal.** A mock restart leaves no orphaned simulated sessions and raises no duplicate-card
alerts.

### Decisions taken in brainstorming

| # | Decision | Rejected alternatives |
|---|---|---|
| R1 | On startup, the mock asks the backend to **retire every open simulated session** before it runs any journey | (b) the mock skips cards the backend reports as in use, which leaves the orphans open; (c) the backend infers a restart from the simulator's MQTT connection, which it cannot tell apart from a broker reconnect without a new boot-id message, an MQTT contract change |
| R2 | The mock authenticates with a **dedicated shared token**, `SIM_CONTROL_TOKEN` | A JWT the mock mints itself with `JWT_SECRET`; a `simulator` user that logs in; an MQTT reset message authorised by the broker ACL (a contract change, and no acknowledgement) |
| R3 | The reset retires **every simulated OPEN and PENDING session**, whichever simulator opened it | OPEN only, leaving PENDING to `sweep_abandoned` and its INFO alerts; only the mock's own cards (`SIMG*` and the demo fleet's tags) |
| R4 | **At startup only**, not also on a graceful stop | Startup and shutdown |
| R5 | A failed reset **never blocks the mock**. It logs, and the hourly sweep remains the backstop | Blocking like `wait_until_seeded` does |

On R3: Unity's SimBridge publishes `sim = true` as the same `simulator` MQTT user, and its README
says to stop the mock before running Unity. So only one simulator runs at a time, and every
simulated session open when the mock starts belongs to a simulator that is gone.

---

## 2. Overview

```
mock main()
  build_topology()
  wait_until_seeded()           GET  /api/public/lot-plan            (unchanged)
  retire_previous_run()         POST /api/internal/sim/reset         (new, once per process)
  while not stop:                                                    (unchanged)
      connect to the broker, run the loops, reconnect on failure
```

The reset runs before the mock connects to the broker, so no journey of the new run exists yet
and the reset cannot close one of its sessions. It sits outside the reconnect loop, so a broker
reconnect never repeats it, and the journeys that live on the `Topology` are safe.

---

## 3. Backend

### 3.1 The route

- `POST /api/internal/sim/reset`, in a new router module `platform/backend/app/api/internal.py`
  with prefix `/api/internal`, registered in `main.py` with the other routers.
- **Not in the OpenAPI schema** (`include_in_schema=False`). No browser calls it, so `api.d.ts`
  and its CI gate stay unchanged.
- **Response:** `200 {"closed": <int>, "abandoned": <int>, "failed": <int>}`. The response model
  lives in the router module. It is not part of `sp_schemas`, because nothing outside the backend
  image reads it.
- **Idempotent.** A second call, or a retry after a timeout, finds nothing left and returns zeros.

### 3.2 Authentication

A dependency, `require_sim_token`, guards the route:

| Request | Response |
|---|---|
| `SIM_CONTROL_TOKEN` is not set on the backend | **404**, as if the route did not exist |
| No `Authorization` header, not `Bearer`, or the wrong token | **401**, with `WWW-Authenticate: Bearer` |
| `Authorization: Bearer <the token>` | The handler runs |

- The token is compared with `hmac.compare_digest`.
- **User JWTs are not accepted, an admin's included.** The route does one thing, and operators
  already have the per-session force-close (`PATCH /api/v1/sessions/{id}`).

**The setting.** `sim_control_token: str | None` in `platform/backend/app/config.py`, env
`SIM_CONTROL_TOKEN`.
- Empty or absent means unset, which turns the endpoint off.
- A value shorter than 32 characters stops the backend at startup, with the same hint
  `JWT_SECRET` gives (`openssl rand -hex 32`).

### 3.3 What the reset does

`session_engine.retire_sim_sessions(session)` returns the three counts:

- **Every OPEN session with `sim = true`** is closed exactly as `sweep_open_sim_sessions` closes
  one (2b §3.5):
  - `linker.on_session_closed`, then `finalise(…, FORCE_CLOSED, charge=False)`
  - status `force_closed`, `exit_ts` now, fee null, and the card back to `available`
  - `finalise`'s usual `session_closed` admin event, so the dashboard updates live
  - **no alert**
- **Every PENDING session with `sim = true`** becomes `abandoned`, with **no alert**. There is at
  most one per lane: a capture published just before the old process died. `sweep_abandoned`
  would otherwise abandon it within 60 s with an INFO `session_abandoned` alert.
- **A session with `sim = false` is never selected.**

The route then writes one `audit_log` row and commits it:
- `user_id` null
- action `sim.reset`
- entity `session`
- the three counts as detail
- the caller's IP

It also logs one INFO line with the counts.

*Amended 2026-10-04 (plan 2c-5): the reset commits its abandonments, the ids of the sessions it will close and its audit row, with the detail `{abandoned, to_close}`, before it closes any of them; then each session closes on its own (spec 2026-09-26 §4.2).*

### 3.4 One close loop for the reset and the sweep

The reset and `sweep_open_sim_sessions` share a single close loop. The sweep keeps its
`sim_open_session_max_h` cutoff; the reset has none. The loop:

1. Selects the matching session ids, `ORDER BY id`.
2. For each id, loads the row with `FOR UPDATE` (and `populate_existing`), and skips it unless it
   is still OPEN.
3. Closes it as §3.3 says. `finalise` commits each session on its own.
4. On an exception, rolls back that one session, logs it with its id, counts it as `failed`, and
   carries on with the next.

This is the 2b follow-up "T2: `sweep_open_sim_sessions` has no per-session isolation and no
`ORDER BY`, and there is no row lock against a concurrent real exit". The reset needs it: it closes
about 70 sessions in one request, and one bad row must not leave the rest open.

`sweep_open_sim_sessions` still returns the number it closed.

The lock covers the sweep's side only. `_close_exit` does not take it, so a real exit that reads
a session just before the sweep locks it can still close it a second time. That race predates this
work (§10).

---

## 4. The mock

### 4.1 `retire_previous_run()`

A new coroutine in `platform/sim/mock_publisher.py`. `main()` awaits it right after
`wait_until_seeded()`.

- It reads the token from `SIM_CONTROL_TOKEN`. The mock service's `env_file: .env` already
  delivers the backend's `.env`, so `docker-compose.yml` does not change.
- It sends one `POST {INTERNAL_API_URL}/api/internal/sim/reset` with `Authorization: Bearer <token>`
  and a 30 s timeout. Closing about 70 sessions takes well under that.
- It takes an optional `httpx` transport, so tests can run it without a backend.

*Amended 2026-10-04 (plan 2c-5): `retire_previous_run` retries the reset only while the backend is unreachable (`httpx.ConnectError`, `httpx.ConnectTimeout`). Any other failure is logged once and the mock starts (spec 2026-09-26 §4.5).*

### 4.2 Outcomes

A failed reset only brings back today's behaviour, and the hourly sweep still cleans up. So no
outcome stops the mock from starting (R5):

| Outcome | The mock logs | Then |
|---|---|---|
| No token in its environment | WARNING: no `SIM_CONTROL_TOKEN`, so the previous run's sessions are left to the backend's hourly sweep. No request is sent | starts |
| 200 | INFO with the counts, e.g. "retired the previous run's sessions: 69 closed, 1 abandoned". A WARNING instead when `failed > 0` | starts |
| 401 | ERROR: `SIM_CONTROL_TOKEN` does not match the backend's | starts |
| 404 | ERROR: the backend has no `SIM_CONTROL_TOKEN`, or predates this endpoint | starts |
| Any other status | ERROR with the status | starts |
| Connection error or timeout | INFO, then retries every 10 s, as `wait_until_seeded` does | retries |

The backend has just answered `wait_until_seeded`, so a connection error here is a blip, not an
outage. A retry after a timeout is safe because the reset is idempotent (§3.1).

### 4.3 Unchanged

- `journeys.py`. Guest cards still start at `SIMG0001`, which is now safe because their old
  sessions are closed.
- Resting cards (3 h) after a refusal or a held exit within a run. Those in-run leftovers still
  rely on the sweep.
- The module docstring says a process restart does not keep journeys. It gains one sentence: the
  restart retires the previous run's sessions (§4.1).

---

## 5. Configuration

- **`platform/.env.example`** gains `SIM_CONTROL_TOKEN=` in its Auth block, **empty**, with a
  comment:
  - the backend and the mock share it
  - generate it with `openssl rand -hex 32`
  - leave it empty to turn the endpoint off

  An empty value keeps a fresh install working, with today's restart behaviour and the mock's
  WARNING. A `CHANGEME` placeholder would stop the backend at startup (§3.2).
- **`platform/docker-compose.yml`** does not change (§4.1).
- **`platform/README.md`** gains a line about the token beside `docker compose --profile sim up -d mock`.

---

## 6. Testing

### 6.1 In CI (pytest, host venv)

- **The auth dependency**, through FastAPI's `TestClient`, with the database dependency and the
  service stubbed:
  - token unset → 404
  - no header → 401
  - wrong token → 401
  - a user's JWT → 401
  - the right token → 200 with the stubbed counts
- **The setting's validator:** empty → `None`; shorter than 32 characters → error; 32 or more →
  kept.
- **`retire_previous_run`**, through `httpx.MockTransport`, with `asyncio.sleep` patched:
  - no token → no request is sent
  - 200, 401, 404 and 500 → returns and logs at the right level
  - a connection error, then 200 → retried once, then returns

### 6.2 DB scenario (manual, throwaway database)

`platform/backend/tests/db_scenarios/sim_reset.py`, in the style of the 2b scenarios. It runs on a
freshly migrated throwaway database, **never on `spl`**. The plan recreates the 2b harness
(`dbx.sh`), which was dropped after 2b.

Rows:
- simulated OPEN sessions, one older than 2 h and one fresh, each with a card
- a real OPEN session with a card
- a simulated PENDING session and a real one
- a simulated CLOSED session

It asserts:
- **Closed.** Every simulated OPEN session ends `force_closed`, with fee null, `exit_ts` set and
  its card `available`.
- **Abandoned.** The simulated PENDING session ends `abandoned`.
- **Untouched.** Both real sessions, and the closed one.
- **Quiet.** No new alert rows.
- **Traced.** One `sim.reset` audit row, with the counts.
- **Idempotent.** A second call returns zeros.
- **Isolated.** A poisoned row yields `failed = 1` while the others close.
- **The sweep still honours its cutoff.** It closes the old simulated session and leaves the
  fresh one open.

---

## 7. Rollout

**After the merge to `main`, and the user is asked first.** Both the `.env` edit and the reset
itself write to the live stack, and the reset writes to `spl`.

1. **Before.** A read-only count of open simulated sessions in `spl`.
2. **The token.** Generate it into the live `platform/.env` in place with `openssl rand -hex 32`.
   It is never printed.
3. **The backend.** Rebuild it from `main`:
   `docker compose -f D:/SmartParkingLot/platform/docker-compose.yml up -d --no-deps --build backend`.
4. **The mock, last:**
   `docker compose -f D:/SmartParkingLot/platform/docker-compose.yml --profile sim up -d --no-deps --build --force-recreate mock`.
   The broker is never recreated.

Plan 2b's rule still holds: the mock bind-mounts `platform/sim` from the checkout it was built
from, so it must point at `main` before any worktree is removed.

---

## 8. Acceptance

- The mock logs "N closed", and N matches the count from step 1.
- No simulated session from the previous run is left open.
- Entries flow from `SIMG0001` within the first minute.
- For the next 10 minutes:
  - no `duplicate_card` alerts
  - no "turned away … no OPEN" for a `SIMG` card, apart from genuine refusals such as a full class
- The contract CI gates pass unchanged, and so do the `sp_schemas` and backend test suites:
  - JSON Schemas and C# DTOs
  - `gen_nodes --check`
  - `api.d.ts`

---

## 9. Amendments made with this document

- **2b spec §3.5, "How a simulated session outlives its vehicle".** "The mock process restarted"
  now applies only when the startup reset is off or has failed. The sweep stays the backstop for
  that case and for held exits.
- **2b spec §6.4, "Known limit".** A restart still begins with an empty lot, but it retires the
  previous run's sessions first. Their cards are no longer refused, and "vehicles inside" no
  longer counts them.
- **The 2b follow-ups doc.** The T2 robustness item on `sweep_open_sim_sessions` is done (§3.4)
  and is removed.

---

## 10. Risks

| Risk | Mitigation |
|---|---|
| The mock starts while Unity's SimBridge is running, and its reset closes Unity's live sessions | The Unity README already says to stop the mock first; the two cannot share the same nodes anyway |
| The token leaks | It can only close simulated sessions, with no fee and no alert, and never touches a real one |
| The backend and the mock are at different versions | An old backend returns 404, and the mock logs an ERROR and behaves as today. An old mock never calls the endpoint |
| The reset times out halfway | Each session commits on its own, and the retry is idempotent |
| A real exit and the sweep close the same session at once | Pre-existing, and not made worse: the sweep now locks the row and re-checks its status, but `_close_exit` takes no lock |

---

## 11. Out of scope

- A reset on a graceful stop (R4). A stopped mock that is not restarted leaves its sessions to the
  hourly sweep, as today.
- The same startup reset for Unity's SimBridge.
- Persisting the mock's journeys across a restart (2b §11).
- The other mock robustness follow-ups: an outbox, logging dropped arrivals, and the session-id
  handoff.
- A row lock on the real exit path (`_close_exit`).
