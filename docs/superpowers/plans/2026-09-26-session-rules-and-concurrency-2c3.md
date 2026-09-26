# Plan 2c-3: Session and Card Rules, and Concurrency, Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Decide and build the session and card rules the 2b reviews left open, and stop the
session engine, the mock's startup reset and the API from losing or corrupting data when two paths
meet.

**Architecture:**
- **One locking rule.** A change to a session's status reads its row `FOR UPDATE`, checks the status
  again, and writes in the same transaction. The two bulk PENDING → ABANDONED steps become single
  `UPDATE … RETURNING` statements.
- **The reset** commits its abandonments, its list of open sessions and its audit row before it
  closes anything.
- **Failing fast.** Every backend database connection gets a `lock_timeout` (`DB_LOCK_TIMEOUT_MS`),
  and Redis commands get 2 s timeouts. `app/api/errors.py` answers a race with 409 and a lock
  timeout with 503.
- **The rules** are small edits to `session_rules.py`, `fee.py`, `_bind_entry` and
  `sweep_cards_not_returned`. `FeePolicyPatch` is a new contract model.
- **The mock** installs its signal handlers first, and retries its reset only while the backend is
  unreachable.
- **Tests.** Unit tests run in the fast gates. Database tests, including nine race tests on real
  separate connections, run in `check.py --only db`.

**Tech Stack:**
- Python 3.12 (the host venv runs 3.14), FastAPI, SQLAlchemy 2 async with asyncpg, Pydantic v2,
  pytest 9 with pytest-asyncio in auto mode, httpx's ASGI and mock transports, redis-py, aiomqtt.
- PostgreSQL 16 with TimescaleDB, in `check.py`'s throwaway container.
- Node 24 and openapi-typescript, for `api.d.ts`.

**Spec:** `docs/superpowers/specs/2026-09-26-session-rules-and-concurrency-2c3-design.md`

## Global Constraints

**Where the plan runs**
- **The worktree.** The plan runs in the git worktree
  `D:/SmartParkingLot/.claude/worktrees/session-rules-2c3`, on branch `session-rules-2c3`. It never
  runs in the main checkout.
  - Before Task 1 the controller creates it from local `main`:
    ```bash
    git -C D:/SmartParkingLot worktree add D:/SmartParkingLot/.claude/worktrees/session-rules-2c3 -b session-rules-2c3 main
    ```
  - Then the controller calls `EnterWorktree` with
    `path: D:/SmartParkingLot/.claude/worktrees/session-rules-2c3`. Creating it with `name` would
    branch from `origin/main`, and this repository has no remote.
- **Every command is literal.** In a worktree session, the shell guard refuses a command whose
  operands are computed at runtime: `$VAR`, `$(...)`, a `PYTHONPATH` with two entries, or
  `docker exec … sh -c`. This plan uses no shell variables, and paths are written out in full.
  `check.py` builds its own `PYTHONPATH` in Python.
- **Named commands.** A named command below (`CHECK`, `RUFF`, `LEFTOVERS`) is text to paste with its
  arguments substituted. Never define one as a shell variable or function.
- **Git.** Every git command is `git -C D:/SmartParkingLot/.claude/worktrees/session-rules-2c3 …`.
- **Commit trailer.** Every commit message ends with exactly this line, not your own model's name:
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. The commit commands below pass it as
  the last `-m`.
- **Shell.** Run shell steps in Git Bash.
- **The harness directory** is
  `D:/SmartParkingLot/.claude/worktrees/session-rules-2c3/.superpowers/sdd/2026-09-26-session-rules-and-concurrency-2c3/harness`.
  It is inside the git-ignored SDD workspace and is never committed.
- **One-time setup**, by the controller before Task 1:
  1. `(cd D:/SmartParkingLot/.claude/worktrees/session-rules-2c3/platform/frontend && npm ci --prefer-offline --no-audit --no-fund)`.
     `node_modules` is git-ignored, and the `contract`, `frontend` and `build` gates need it.
  2. Save `emit_openapi.py` from the **Harness** section below into the harness directory.
  3. Confirm Docker answers: `docker info --format "{{.ServerVersion}}"` prints a version.

**The live stack is out of bounds**
- No task runs a `docker compose` command. Nothing is rebuilt, restarted or seeded, and the `spl`
  database, redis, the broker and the mock are never touched. The rollout is the controller's, in
  **After the merge**, with the user's OK.
- Docker is used only through `check.py`, on the `spl-check-db-…` containers it starts.

**Named commands**
- `CHECK <ARGS>` runs the one command:
  ```bash
  D:/SmartParkingLot/platform/.venv/Scripts/python.exe D:/SmartParkingLot/.claude/worktrees/session-rules-2c3/platform/check.py <ARGS>
  ```
  The gates are `lint`, `schemas-tests`, `backend-tests`, `contract`, `frontend`, `build` and `db`.
  `--fast` skips `build` and `db`; `--only a,b` runs just those. It ends with a table: one row per
  gate, `pass`, `FAIL` or `skipped`.
- `RUFF <ARGS>` is the venv's ruff:
  ```bash
  D:/SmartParkingLot/platform/.venv/Scripts/python.exe -m ruff <ARGS>
  ```
- `LEFTOVERS` lists throwaway database containers:
  ```bash
  docker ps -a --filter name=spl-check-db- --format "{{.Names}}"
  ```
  Expected, outside a `--keep-db` run: no output at all.

**Running tests.** Unit tests run in `CHECK --only backend-tests` (or `schemas-tests`). Database
tests run in `CHECK --only db`, which runs every `db` test in about 1.5 minutes; a single database
test cannot be run alone. A failing test's name and assertion are in the gate's output.

**Exact values from the spec**

Every task's requirements include these.

- **A lost card at entry:** reason `CARD_BLOCKED`, a WARNING alert of kind `card_blocked` with entity
  `card` and the message `Lost card <uid> presented at <gate>`. A blocked card keeps
  `Blocked card <uid> presented at <gate>`. The card stays `lost`.
- **The not-returned sweep:**
  - a registered tag gets one alert per session and is never blocked: a WARNING of kind
    `card_not_returned`, entity `card`, message
    `Registered tag <uid> has been inside for more than <h> h (session <id>); the tag stays active`
  - a guest card keeps its block and `Card <uid> not returned after <h> h (session <id>)`
  - a `blocked` or `lost` card is skipped
- **Capacity:** when the snapshot has a `classes` list, a class missing from it has 0 free. The
  refusal is `LOT_FULL` with `Entry refused at <gate>: no free <class> bay`.
- **The overnight guard:** `same_day_max_fee` tries exits at 23:59:59 and exactly at `night_from`.
- **`DB_LOCK_TIMEOUT_MS`:** an int ≥ 0, default 5000, 0 meaning no limit. Both backend engines pass
  it as each connection's `lock_timeout`; `SHOW lock_timeout` answers `5s`.
- **`sim_open_session_max_h`:** the backend refuses to start unless
  `0 < sim_open_session_max_h < card_not_returned_after_h`. The error names `SIM_OPEN_SESSION_MAX_H`.
- **Redis:** the command client has a `socket_connect_timeout` and a `socket_timeout` of 2 s. The
  subscription client has the connect timeout and no read timeout.
- **The net:** SQLSTATE `23505` or `23503` → 409
  `This conflicts with a change saved at the same time. Reload and try again.`; `55P03` → 503
  `The record is busy. Try again in a moment.`; anything else stays a 500.
- **The checks:** 404 `Node <id> not found`, 404 `Zone <id> not found`, 409
  `Slot code '<code>' already exists`.
- **`UNPROCESSABLE = 422`.**
- **The reset:** the audit detail is `{"abandoned": <n>, "to_close": <m>}`, written in the first
  commit. The reply stays `{closed, abandoned, failed}`.
- **The seed:** `fleet: <plate> left as is: its fleet tag <uid> is now <what>`, where `<what>` is
  `a guest card`, `bound to <other plate>` or `bound to no vehicle`. The D4 line,
  `fleet: <plate> keeps its operator-bound tag <uid>; fleet tag <REG…> not bound`, is unchanged.
  Plates are in display form (`59F1-234.56`).
- **The mock** retries its reset only on `httpx.ConnectError` and `httpx.ConnectTimeout`. Any other
  failure logs one line ending `left to the backend's hourly sweep`, and the mock starts.

**New and edited Python must pass the lint gate**
- 100 columns; `from datetime import UTC` and `datetime.now(UTC)`, never `timezone.utc`.
- In the backend, `sp_schemas` sorts as a third-party package, with `pytest` and `sqlalchemy`;
  `app` and `scripts` are first-party; relative imports (`from .db_helpers import …`) come last.
- After editing a file's imports, run `RUFF check --no-cache --fix <FILE>`, then
  `CHECK --only lint`.

**Test counts at the base** (`main` at `7c97a37`, measured while planning): `schemas-tests` 98
passed; `backend-tests` 507 passed, 17 skipped, 3 warnings (the deprecated 422 name); `db` 17
passed; the frontend's node tests 24. Where a step gives a count, the difference is what matters if
the base has moved.

---

## Spec clarifications committed with this plan

These were made while writing this plan and are recorded in spec §6.1, §7 and §12:
- **The seed's order (§6.1).** The D4 check comes first, so a fleet vehicle with another registered
  tag prints the D4 line whether or not its fleet tag still exists. 2c-1's line and test stand; the
  new line covers a fleet tag that is a guest card, or bound elsewhere, while its own vehicle has no
  other tag.
- **A ninth race case (§7.3):** the reset's PENDING step against an entry. Now every single `UPDATE`
  has a race test, which the mutation check (§8) needs.
- **The watcher (§7.3)** reads `pg_locks`, which is live; `pg_stat_activity` is a snapshot taken
  once per transaction.
- **The fee PATCH merge (§7.1, §7.2)** is tested through the API against the database, not with a
  stubbed session.
- **Race case 6** passes on arrival: the close loop already locks each row and counts a failure.
- **Test helpers.** The `events` fixture moves to `tests/conftest.py`, and the shared helpers to
  `tests/db_helpers.py` (Task 2).
- **§5.1's node check** is `require_node` in `app/api/deps.py`. `create_slot` drops its
  `IntegrityError` handler: the check answers a taken code, and a race is the net's.

**Order of work.** The timeouts come first (Task 1), so a race test that goes wrong fails after
5 s instead of hanging. The locking rule and its race tests follow (Task 2), with the test helpers
they share, so every later task builds on both.

---

## File Structure

| File | Responsibility | Task |
|---|---|---|
| `platform/backend/app/config.py` | `db_lock_timeout_ms`; the simulated-session bound | 1 |
| `platform/backend/app/db.py` | `lock_timeout` on both engines | 1 |
| `platform/backend/app/core/bus.py` | Redis timeouts; the subscription client | 1 |
| `platform/.env.example` | `DB_LOCK_TIMEOUT_MS` | 1 |
| `platform/backend/tests/test_settings.py` | The settings' bounds | 1 (create) |
| `platform/backend/tests/test_redis_clients.py` | The Redis clients' timeouts | 1 (create) |
| `platform/backend/tests/test_db_lock_timeout.py` | `SHOW lock_timeout` | 1 (create) |
| `platform/backend/tests/conftest.py` | The `events` fixture | 2 |
| `platform/backend/tests/db_helpers.py` | The helpers the database tests share | 2 (create) |
| `platform/backend/tests/test_db_engine.py` | Imports the moved helpers | 2 |
| `platform/backend/tests/test_db_sessions_api.py` | Imports the moved helpers | 2 |
| `platform/backend/tests/test_db_races.py` | The race tests | 2 (create), 5, 6 |
| `platform/backend/app/services/session_engine.py` | The locks (2); D1 and D2 (4); the reset (5) | 2, 4, 5 |
| `platform/backend/app/api/v1/sessions.py` | `patch_session`'s lock and return type | 2 |
| `platform/backend/app/services/session_rules.py` | `free_for_class` (D3) | 3 |
| `platform/backend/app/services/fee.py` | `same_day_max_fee` (D4) | 3 |
| `platform/backend/tests/test_session_rules.py` | `free_for_class`'s cases | 3 |
| `platform/backend/tests/test_fee.py` | The exact guard | 3 |
| `platform/backend/tests/test_availability.py` | One docstring | 3 |
| `platform/backend/tests/test_db_session_rules.py` | D3 (3), D1 and D2 (4) against PostgreSQL | 3 (create), 4 |
| `platform/backend/app/api/internal.py` | The reset route's audit step; a docstring | 5 |
| `platform/backend/tests/test_sim_reset_route.py` | The new audit detail | 5 |
| `platform/backend/tests/db_scenarios/sim_reset.py` | The new audit detail | 5 |
| `platform/backend/tests/test_db_sim_reset.py` | The reset's first commit; the close loop's log | 5 (create) |
| `platform/backend/app/api/errors.py` | The net, `UNPROCESSABLE`, `unprocessable` | 6 (create) |
| `platform/backend/app/main.py` | Installs the net | 6 |
| `platform/backend/app/api/deps.py` | `require_node` | 6 |
| `platform/backend/app/api/v1/zones.py` | The node check | 6 |
| `platform/backend/app/api/v1/slots.py` | The zone, node and code checks | 6 |
| `platform/backend/app/services/cards.py` | The vehicle upsert | 6 |
| `platform/backend/app/api/v1/admin_misc.py` | `UNPROCESSABLE` (6); `FeePolicyPatch` (7) | 6, 7 |
| `platform/backend/tests/test_api_errors.py` | The net's answers | 6 (create) |
| `platform/backend/tests/test_db_api_errors.py` | The 404s and 409s | 6 (create) |
| `platform/shared/sp_schemas/sp_schemas/api.py` | `FeePolicyPatch`; the `loc` contract | 7 |
| `platform/shared/sp_schemas/tests/test_api_models.py` | `FeePolicyPatch` | 7 |
| `platform/backend/tests/test_db_fee_policy_api.py` | The partial PATCH | 7 (create) |
| `platform/backend/tests/db_scenarios/fee_policies.py` | `FeePolicyPatch` bodies | 7 |
| `platform/frontend/src/types/api.d.ts` | Regenerated | 7 |
| `platform/backend/scripts/seed.py` | `seed_fleet` (D6) | 8 |
| `platform/backend/tests/test_db_seed.py` | The operator cases | 8 |
| `platform/sim/mock_publisher.py` | The retry rule; signals first; waits that end on stop | 9 |
| `platform/backend/tests/test_mock_reset.py` | The mock's new behaviour | 9 |
| Four follow-ups docs under `docs/superpowers/plans/` | What 2c-3 resolves | 10 |

---

## Harness

The controller saves this file in the harness directory. It is never committed.

**`emit_openapi.py`** writes `openapi.json` exactly as CI does, for Task 7's `api.d.ts`. It must
run from `platform/backend`.

```python
"""Write openapi.json exactly as CI does (indent=2, sort_keys=True).

Run from platform/backend: the current directory is put on sys.path so `app` is
the worktree's own package, not whatever the script's directory would give.
"""

import json
import os
import pathlib
import sys

sys.path.insert(0, os.getcwd())

from app.main import app  # noqa: E402

pathlib.Path("openapi.json").write_text(
    json.dumps(app.openapi(), indent=2, sort_keys=True), encoding="utf-8"
)
```

---

### Task 1: The settings, the lock timeout and the Redis timeouts

Spec §4.4 and §6.2.

**Files:**
- Modify: `platform/backend/app/config.py` (the `pydantic` import, the Postgres section, a validator)
- Modify: `platform/backend/app/db.py`
- Modify: `platform/backend/app/core/bus.py` (the clients, `close_redis`, `subscribe`)
- Modify: `platform/.env.example` (the Postgres section)
- Create: `platform/backend/tests/test_settings.py`
- Create: `platform/backend/tests/test_redis_clients.py`
- Create: `platform/backend/tests/test_db_lock_timeout.py`

**Interfaces:**
- Produces:
  - `settings.db_lock_timeout_ms: int` (default 5000)
  - `app.db.CONNECT_ARGS`, passed to both engines
  - `bus.REDIS_TIMEOUT_S = 2.0`
  - `bus.get_subscriber() -> redis.Redis`, the client `bus.subscribe` uses
  - `bus.close_redis()`, which closes both clients

- [ ] **Step 1: Write the failing tests**

Create `platform/backend/tests/test_settings.py`:

```python
"""Settings that must hold together - spec 2026-09-26 sections 4.4 and 6.2."""

import pytest
from pydantic import ValidationError

from app.config import Settings


def test_the_defaults_hold_together():
    settings = Settings()
    assert (
        settings.sim_open_session_max_h,
        settings.card_not_returned_after_h,
        settings.db_lock_timeout_ms,
    ) == (2, 24, 5000)


@pytest.mark.parametrize(
    ("sim_hours", "card_hours"), [(0, 24), (-1, 24), (24, 24), (25, 24), (2, 2)]
)
def test_a_sim_session_must_close_before_its_card_could_be_blocked(sim_hours, card_hours):
    """The hourly sim sweep closes a simulated session after
    sim_open_session_max_h; sweep_cards_not_returned blocks a card after
    card_not_returned_after_h. The first must be a real time, and come first."""
    with pytest.raises(ValidationError, match="SIM_OPEN_SESSION_MAX_H"):
        Settings(sim_open_session_max_h=sim_hours, card_not_returned_after_h=card_hours)


def test_a_negative_lock_timeout_is_refused():
    with pytest.raises(ValidationError, match="db_lock_timeout_ms"):
        Settings(db_lock_timeout_ms=-1)


def test_a_lock_timeout_of_zero_means_no_limit():
    assert Settings(db_lock_timeout_ms=0).db_lock_timeout_ms == 0
```

Create `platform/backend/tests/test_redis_clients.py`:

```python
"""The Redis clients' timeouts - spec 2026-09-26 section 4.4. Making a client
connects nothing, so no Redis is needed."""

from app.core import bus


def test_commands_give_up_after_two_seconds(monkeypatch):
    monkeypatch.setattr(bus, "_client", None)
    options = bus.get_redis().connection_pool.connection_kwargs
    assert (options["socket_connect_timeout"], options["socket_timeout"]) == (2.0, 2.0)


def test_a_subscription_waits_for_its_next_message_however_long_it_takes(monkeypatch):
    monkeypatch.setattr(bus, "_subscriber", None)
    options = bus.get_subscriber().connection_pool.connection_kwargs
    assert options["socket_connect_timeout"] == 2.0
    assert options.get("socket_timeout") is None


async def test_closing_closes_both_clients(monkeypatch):
    closed: list[str] = []

    class Client:
        def __init__(self, name: str) -> None:
            self.name = name

        async def aclose(self) -> None:
            closed.append(self.name)

    monkeypatch.setattr(bus, "_client", Client("commands"))
    monkeypatch.setattr(bus, "_subscriber", Client("subscriptions"))
    await bus.close_redis()
    assert sorted(closed) == ["commands", "subscriptions"]
    assert (bus._client, bus._subscriber) == (None, None)
```

Create `platform/backend/tests/test_db_lock_timeout.py`:

```python
"""Every backend database connection gives up on a lock after
DB_LOCK_TIMEOUT_MS - spec 2026-09-26 section 4.4."""

import pytest
from sqlalchemy import text

from app.db import SessionLocal, WorkerSessionLocal

pytestmark = pytest.mark.db


@pytest.mark.parametrize("sessions", [SessionLocal, WorkerSessionLocal], ids=["http", "worker"])
async def test_a_backend_connection_waits_at_most_five_seconds_for_a_lock(fresh_db, sessions):
    async with sessions() as db:
        assert (await db.execute(text("SHOW lock_timeout"))).scalar_one() == "5s"
```

- [ ] **Step 2: Watch them fail**

Run: `CHECK --only backend-tests,db`
Expected:
- `backend-tests`: `11 failed, 507 passed, 19 skipped`. The eight settings tests fail: there is no
  `db_lock_timeout_ms`, and nothing refuses the bad hours. The three Redis tests fail: a
  `KeyError` for `socket_connect_timeout`, and `bus` has no `_subscriber`.
- `db`: `2 failed, 17 passed`. Both lock-timeout tests see `'0'`, not `'5s'`.

- [ ] **Step 3: The settings**

In `platform/backend/app/config.py`:
1. The import `from pydantic import Field, field_validator` becomes
   `from pydantic import Field, field_validator, model_validator`.
2. Right after the line `    postgres_password: str = ""`, add:

   ```python
       #: Spec 2026-09-26 section 4.4: a statement that waits longer than this for a
       #: lock fails with SQLSTATE 55P03 instead of hanging its request, the MQTT
       #: ingest loop or the mock's startup reset. 0 means no limit, as in Postgres.
       db_lock_timeout_ms: int = Field(default=5000, ge=0)
   ```
3. Right after the `_sim_token_unset_or_long` validator (before `@property def database_url`),
   add:

   ```python
       @model_validator(mode="after")
       def _sim_sessions_close_before_their_cards_block(self) -> "Settings":
           """Spec 2026-09-26 section 6.2: the hourly sim sweep must close a
           simulated session before sweep_cards_not_returned could block its card.
           The mock's CARD_REST_S (3 h) assumes the 2 h default."""
           if not 0 < self.sim_open_session_max_h < self.card_not_returned_after_h:
               raise ValueError(
                   "SIM_OPEN_SESSION_MAX_H must be above 0 and below CARD_NOT_RETURNED_AFTER_H "
                   f"(got {self.sim_open_session_max_h} and {self.card_not_returned_after_h})"
               )
           return self
   ```

- [ ] **Step 4: The lock timeout on both engines**

Replace the whole of `platform/backend/app/db.py` with:

```python
"""Database engine and session management."""

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from .config import settings

#: Spec 2026-09-26 section 4.4: every backend connection gets a lock timeout, so
#: a statement stuck behind a row lock fails (SQLSTATE 55P03) instead of hanging
#: its request, the MQTT ingest loop or the mock's startup reset.
CONNECT_ARGS = {"server_settings": {"lock_timeout": str(settings.db_lock_timeout_ms)}}

engine = create_async_engine(
    settings.database_url,
    echo=False,
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=20,
    connect_args=CONNECT_ARGS,
)

#: A separate engine for the background services. They hold long-lived tasks and
#: must not exhaust the pool the HTTP handlers share.
worker_engine = create_async_engine(
    settings.database_url, echo=False, poolclass=NullPool, connect_args=CONNECT_ARGS
)

SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
WorkerSessionLocal = async_sessionmaker(
    worker_engine, class_=AsyncSession, expire_on_commit=False
)


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency. One transaction per request."""
    async with SessionLocal() as session:
        yield session


async def dispose_engines() -> None:
    await engine.dispose()
    await worker_engine.dispose()
```

- [ ] **Step 5: The Redis timeouts**

In `platform/backend/app/core/bus.py`, replace everything from the line
`_client: redis.Redis | None = None` down to the end of `close_redis` with:

```python
#: Spec 2026-09-26 section 4.4. Every command below already fails open, but a
#: Redis that accepts the connection and never answers would hang it for good.
REDIS_TIMEOUT_S = 2.0

_client: redis.Redis | None = None
_subscriber: redis.Redis | None = None


def get_redis() -> redis.Redis:
    """The client for commands: connecting, and each reply, time out."""
    global _client
    if _client is None:
        _client = redis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=REDIS_TIMEOUT_S,
            socket_timeout=REDIS_TIMEOUT_S,
        )
    return _client


def get_subscriber() -> redis.Redis:
    """The client for subscriptions. Connecting times out and reading does not,
    so an idle subscription waits for its next message however long that takes,
    whatever the installed redis-py (the pin is redis>=5.2) does with a
    blocking read."""
    global _subscriber
    if _subscriber is None:
        _subscriber = redis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=REDIS_TIMEOUT_S,
        )
    return _subscriber


async def close_redis() -> None:
    global _client, _subscriber
    for client in (_client, _subscriber):
        if client is not None:
            await client.aclose()
    _client = _subscriber = None
```

In `subscribe`, the line `pubsub = get_redis().pubsub()` becomes `pubsub = get_subscriber().pubsub()`.

- [ ] **Step 6: `.env.example`**

In `platform/.env.example`, right after the line `POSTGRES_PORT=5432`, add:

```
# Spec 2026-09-26 section 4.4: a statement that waits longer than this for a
# lock fails instead of hanging. 0 means no limit.
DB_LOCK_TIMEOUT_MS=5000
```

- [ ] **Step 7: Watch them pass**

Run: `CHECK --only lint,backend-tests,db`
Expected: all three pass. `backend-tests`: `518 passed, 19 skipped`. `db`: `19 passed`.

- [ ] **Step 8: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/session-rules-2c3 add platform/backend/app/config.py platform/backend/app/db.py platform/backend/app/core/bus.py platform/.env.example platform/backend/tests/test_settings.py platform/backend/tests/test_redis_clients.py platform/backend/tests/test_db_lock_timeout.py
git -C D:/SmartParkingLot/.claude/worktrees/session-rules-2c3 commit -m "feat: the backend fails fast on a stuck lock or a hung Redis, and checks the sim-session bound" -m "Spec 2026-09-26 sections 4.4 and 6.2: DB_LOCK_TIMEOUT_MS (default 5000) is every backend connection's lock_timeout; Redis commands time out after 2 s while subscriptions keep a client without a read timeout; the backend refuses to start unless 0 < sim_open_session_max_h < card_not_returned_after_h." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 2: The locking rule

Spec §4.1, §5.3 (`patch_session`) and §7.3, cases 1 to 5.

**Files:**
- Create: `platform/backend/tests/db_helpers.py`
- Modify: `platform/backend/tests/conftest.py` (the `events` fixture, and the module docstring's first line)
- Modify: `platform/backend/tests/test_db_engine.py` (imports the moved helpers)
- Modify: `platform/backend/tests/test_db_sessions_api.py` (imports the moved helpers)
- Create: `platform/backend/tests/test_db_races.py`
- Modify: `platform/backend/app/services/session_engine.py` (`_find_pending`, `_close_exit`,
  `sweep_abandoned`, `sweep_cards_not_returned`)
- Modify: `platform/backend/app/api/v1/sessions.py` (`patch_session`)

**Interfaces:**
- Consumes: the lock timeout (Task 1). A race test whose path waits longer than 5 s fails instead
  of hanging.
- Produces:
  - `tests/db_helpers.py`: `MOTO`, `CAR`, `ROOMY`, `LANES`,
    `data(events, kind) -> list[dict]`, `add_lanes()`, `add_tag(uid, plate, vehicle_class)`,
    `capture(gate, direction, plate, reported=None)`,
    `tap(gate, direction, uid, snapshot=None)` (checked against `ROOMY` when `snapshot` is None),
    `open_session(uid) -> ParkingSession | None`, `alert_count() -> int`,
    `card_status(uid) -> CardStatus`, `auth_headers(role=UserRole.OPERATOR) -> dict[str, str]`,
    `api() -> httpx.AsyncClient`
  - `tests/conftest.py`: the `events` fixture, a list of every admin event published, in order
  - `tests/test_db_races.py`: `backend_pid(db)`, `wait_until_blocked_by(holder_pid)`,
    `locked(holder, session_id)`, `add_open(uid, *, sim, entered) -> int`,
    `session_row(session_id)`, `minutes_ago(minutes)`, which Tasks 5 and 6 append cases to

- [ ] **Step 1: Move the shared helpers**

This step changes no behaviour. The new database tests need the engine tests' helpers and the
sessions API tests' client, so they move to one module, and the `events` fixture moves to
`conftest.py`.

Create `platform/backend/tests/db_helpers.py`:

```python
"""Helpers the in-process database tests share: lanes, tags, captures, taps,
users and the API client, against spl_pytest (tests/conftest.py, whose `events`
fixture records the engine's admin events)."""

from datetime import UTC, datetime

import httpx
from sp_schemas import (
    CardEvent,
    CardKind,
    CardStatus,
    Direction,
    GateEvent,
    NodeKind,
    SessionStatus,
    UserRole,
    VehicleClass,
    uuid7,
)
from sp_schemas.plate import format_plate
from sqlalchemy import func, select

from app.core.security import create_access_token
from app.db import WorkerSessionLocal
from app.main import app
from app.models import Alert, Card, Node, ParkingSession, User, Vehicle
from app.services import session_engine

MOTO, CAR = VehicleClass.MOTORBIKE, VehicleClass.CAR
ROOMY = {
    "free": 20,
    "classes": [
        {"vehicle_class": "motorbike", "free": 10},
        {"vehicle_class": "car", "free": 10},
    ],
}
LANES = (
    ("gate-moto-in", "entry", "motorbike"),
    ("gate-moto-out", "exit", "motorbike"),
    ("gate-car-in", "entry", "car"),
    ("gate-car-out", "exit", "car"),
)


def data(events: list[dict], kind: str) -> list[dict]:
    """The payloads of every event of one type."""
    return [event["data"] for event in events if event["type"] == kind]


async def add_lanes() -> None:
    async with WorkerSessionLocal() as db:
        for gate, direction, accepts in LANES:
            db.add(
                Node(
                    id=gate, kind=NodeKind.GATE, label=gate,
                    config={"direction": direction, "accepts": accepts},
                )
            )
        await db.commit()


async def add_tag(uid: str, plate: str, vehicle_class: VehicleClass) -> None:
    """A registered tag bound to its vehicle, as the cards API leaves one."""
    async with WorkerSessionLocal() as db:
        vehicle = Vehicle(
            plate_norm=plate, plate_text=format_plate(plate), vehicle_class=vehicle_class
        )
        db.add(vehicle)
        await db.flush()
        db.add(Card(uid=uid, kind=CardKind.REGISTERED, vehicle_id=vehicle.id))
        await db.commit()


async def capture(
    gate: str, direction: Direction, plate: str | None, reported=None
) -> None:
    event = GateEvent(
        event_id=uuid7(), node_id=gate, ts=datetime.now(UTC), sim=True,
        direction=direction, plate_norm=plate, plate_text=plate,
        plate_conf=0.95 if plate else None, vehicle_class=reported,
    )
    async with WorkerSessionLocal() as db:
        await session_engine.on_gate_event(db, event, ROOMY)


async def tap(
    gate: str, direction: Direction, uid: str, snapshot: dict | None = None
) -> None:
    """A card tap, its capacity checked against `snapshot` (ROOMY when None)."""
    event = CardEvent(
        event_id=uuid7(), node_id=gate, ts=datetime.now(UTC), sim=True,
        card_uid=uid, direction=direction,
    )
    async with WorkerSessionLocal() as db:
        await session_engine.on_card_event(db, event, ROOMY if snapshot is None else snapshot)


async def open_session(uid: str) -> ParkingSession | None:
    async with WorkerSessionLocal() as db:
        query = select(ParkingSession).where(
            ParkingSession.card_uid == uid, ParkingSession.status == SessionStatus.OPEN
        )
        return (await db.execute(query)).scalars().first()


async def alert_count() -> int:
    async with WorkerSessionLocal() as db:
        return (await db.execute(select(func.count()).select_from(Alert))).scalar_one()


async def card_status(uid: str) -> CardStatus:
    async with WorkerSessionLocal() as db:
        return (await db.get(Card, uid)).status


async def auth_headers(role: UserRole = UserRole.OPERATOR) -> dict[str, str]:
    """A bearer token for a real user row of this role, named after the role:
    current_user looks the row up."""
    async with WorkerSessionLocal() as db:
        user = User(username=role.value, password_hash="x", role=role)
        db.add(user)
        await db.commit()
        token = create_access_token(user.id, user.username, user.role)
    return {"Authorization": f"Bearer {token}"}


def api() -> httpx.AsyncClient:
    """The whole app, in process. httpx's ASGI transport sends no lifespan
    events, so MQTT and the scheduler never start."""
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
```

In `platform/backend/tests/conftest.py`:
1. The module docstring's first line,
   `"""Shared test setup: the db marker and the throwaway database - spec`, becomes
   `"""Shared test setup: the db marker, the throwaway database and the recorded admin events - spec`.
   If that line is now over 100 columns, re-wrap the docstring's first paragraph. Keep its words.
2. Add at the end of the file:

   ```python
   @pytest.fixture
   def events(monkeypatch) -> list[dict]:
       """Every admin event the app publishes, in order, recorded instead of sent;
       the session engine's gate commands are dropped. So what the engine decided
       shows in the database and in these, and nothing reaches redis or the
       broker (spec 2026-09-24 section 6.1)."""
       from app.core import bus
       from app.services import session_engine

       published: list[dict] = []

       async def record(channel: str, payload: dict) -> None:
           published.append(payload)

       async def no_command(gate_id, action, reason, session_id=None) -> None:
           return None

       monkeypatch.setattr(bus, "publish", record)
       monkeypatch.setattr(session_engine, "send_gate_command", no_command)
       return published
   ```

   The imports stay inside the fixture: `conftest.py` must not import `app` before its module-level
   code has pointed the settings at `spl_pytest`.

In `platform/backend/tests/test_db_engine.py`, replace everything from the line
`from datetime import UTC, datetime, timedelta` down to the blank lines before
`# --- the admin events (spec 2026-09-17 section 3.4)` with:

```python
from datetime import UTC, datetime, timedelta

import pytest
from sp_schemas import CardStatus, Direction, SessionStatus, VehicleClass
from sqlalchemy import select

from app.db import WorkerSessionLocal
from app.models import Card, ParkingSession, Vehicle
from app.services import session_engine

from .db_helpers import (
    CAR,
    MOTO,
    add_lanes,
    add_tag,
    alert_count,
    capture,
    card_status,
    data,
    open_session,
    tap,
)

pytestmark = pytest.mark.db


async def vehicle_class_of(plate: str) -> VehicleClass | None:
    async with WorkerSessionLocal() as db:
        query = select(Vehicle).where(Vehicle.plate_norm == plate)
        return (await db.execute(query)).scalars().one().vehicle_class
```

In `platform/backend/tests/test_db_sessions_api.py`:
1. Replace everything from the line `import csv` down to the end of `def api()` (its `return`
   line) with:

   ```python
   import csv
   import io
   from datetime import UTC, datetime, timedelta

   import pytest
   from sp_schemas import CardStatus, SessionStatus
   from sqlalchemy import select

   from app.db import WorkerSessionLocal
   from app.models import AuditLog, Card, ParkingSession

   from .db_helpers import CAR, MOTO, api, auth_headers

   pytestmark = pytest.mark.db

   UTF8_BOM = "\ufeff"
   ```
2. Each of the three `headers = await operator_headers()` becomes `headers = await auth_headers()`.

Then run `RUFF check --no-cache --fix` on `db_helpers.py`, `conftest.py`, `test_db_engine.py` and
`test_db_sessions_api.py`, all under `D:/SmartParkingLot/.claude/worktrees/session-rules-2c3/platform/backend/tests/`.

Run: `CHECK --only lint,db`
Expected: both pass. `db`: `19 passed`, the same tests as before.

Commit:

```bash
git -C D:/SmartParkingLot/.claude/worktrees/session-rules-2c3 add platform/backend/tests/db_helpers.py platform/backend/tests/conftest.py platform/backend/tests/test_db_engine.py platform/backend/tests/test_db_sessions_api.py
git -C D:/SmartParkingLot/.claude/worktrees/session-rules-2c3 commit -m "test: the database tests share their helpers and the events fixture" -m "Plan 2c-3's new database tests need the engine tests' lanes, tags, captures and taps, and the sessions API tests' users and client. They move to tests/db_helpers.py, and the events fixture to conftest.py. No test changes." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

- [ ] **Step 2: Write the failing race tests**

Create `platform/backend/tests/test_db_races.py`:

```python
"""Races between the paths that change a session - spec 2026-09-26 sections
4.1 and 7.3.

Each race happens for real, on separate connections. The holder (connection A)
takes the row lock the path under test needs, or makes the competing change
without committing. The path runs as a task on its own connection. A third
connection waits until the path is really blocked by the holder; then the
holder commits, and the test checks what the path did once it got the row. A
path that never waits - its lock is missing - fails the wait, and the test with
it.
"""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sp_schemas import CardStatus, Direction, SessionStatus
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import WorkerSessionLocal
from app.models import Card, ParkingSession
from app.services import session_engine

from .db_helpers import (
    MOTO,
    add_lanes,
    alert_count,
    api,
    auth_headers,
    capture,
    card_status,
    data,
    open_session,
    tap,
)

pytestmark = pytest.mark.db

#: How long the path under test may take to reach the holder's lock.
BLOCKED_DEADLINE_S = 10.0


async def backend_pid(db: AsyncSession) -> int:
    return (await db.execute(text("SELECT pg_backend_pid()"))).scalar_one()


async def wait_until_blocked_by(holder_pid: int) -> None:
    """Return once another backend waits for a lock the holder has.

    pg_locks is read live, not from a per-transaction snapshot as
    pg_stat_activity is; the watcher still ends its transaction after each look.
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + BLOCKED_DEADLINE_S
    async with WorkerSessionLocal() as watcher:
        while True:
            waiting = (
                await watcher.execute(
                    text(
                        "SELECT count(*) FROM pg_locks "
                        "WHERE NOT granted AND :holder = ANY(pg_blocking_pids(pid))"
                    ),
                    {"holder": holder_pid},
                )
            ).scalar_one()
            await watcher.rollback()
            if waiting:
                return
            if loop.time() > deadline:
                raise AssertionError("the path under test never waited for the holder's lock")
            await asyncio.sleep(0.02)


async def locked(holder: AsyncSession, session_id: int) -> ParkingSession:
    """The session row, locked by the holder."""
    query = select(ParkingSession).where(ParkingSession.id == session_id).with_for_update()
    return (await holder.execute(query)).scalars().one()


async def add_open(uid: str, *, sim: bool, entered: datetime) -> int:
    """A card in use and its OPEN session; the session's id."""
    async with WorkerSessionLocal() as db:
        db.add(Card(uid=uid, status=CardStatus.IN_USE))
        await db.flush()
        ps = ParkingSession(
            card_uid=uid, status=SessionStatus.OPEN, sim=sim, vehicle_class=MOTO,
            entry_ts=entered, created_at=entered,
        )
        db.add(ps)
        await db.commit()
        return ps.id


async def session_row(session_id: int) -> ParkingSession:
    async with WorkerSessionLocal() as db:
        return await db.get(ParkingSession, session_id)


def minutes_ago(minutes: float) -> datetime:
    return datetime.now(UTC) - timedelta(minutes=minutes)


# --- 1: an exit against the reset's close -------------------------------------


async def test_an_exit_after_the_reset_closed_its_session_finds_no_open_session(
    fresh_db, events
):
    """The reset's close commits first. The exit then finds no open session,
    where it used to close the session a second time, with a fee."""
    session_id = await add_open("SIMG0001", sim=True, entered=minutes_ago(10))
    async with WorkerSessionLocal() as holder:
        row = await locked(holder, session_id)
        row.status, row.exit_ts = SessionStatus.FORCE_CLOSED, datetime.now(UTC)
        await holder.flush()
        holder_pid = await backend_pid(holder)
        exit_tap = asyncio.create_task(tap("gate-moto-out", Direction.EXIT, "SIMG0001"))
        await wait_until_blocked_by(holder_pid)
        await holder.commit()
    await exit_tap

    [reject] = data(events, "gate_reject")
    assert reject["reason"] == "NO_OPEN_SESSION"
    assert data(events, "session_closed") == []
    row = await session_row(session_id)
    assert (row.status, row.fee) == (SessionStatus.FORCE_CLOSED, None)


# --- 2: an operator's force-close against an exit -----------------------------


async def test_a_force_close_after_an_exit_closed_the_session_is_a_409(fresh_db, events):
    headers = await auth_headers()
    session_id = await add_open("GUEST-1", sim=False, entered=minutes_ago(60))
    async with WorkerSessionLocal() as holder:
        row = await locked(holder, session_id)
        row.status, row.exit_ts = SessionStatus.CLOSED, datetime.now(UTC)
        await holder.flush()
        holder_pid = await backend_pid(holder)
        async with api() as client:
            patch = client.patch(
                f"/api/v1/sessions/{session_id}", json={"force_close": True}, headers=headers
            )
            force_close = asyncio.create_task(patch)
            await wait_until_blocked_by(holder_pid)
            await holder.commit()
            response = await force_close

    assert response.status_code == 409, response.text
    assert response.json()["detail"] == "Session is already closed"
    assert (await session_row(session_id)).status is SessionStatus.CLOSED


# --- 3: an entry against sweep_abandoned --------------------------------------


async def test_a_tap_on_a_capture_the_sweep_abandoned_opens_a_session_of_its_own(
    fresh_db, events
):
    """The abandon commits first. The tap then counts as one with no capture
    (FR-1.5), where it used to reopen the abandoned session."""
    await add_lanes()
    await capture("gate-moto-in", Direction.ENTRY, "59K12345")
    async with WorkerSessionLocal() as db:
        [pending_id] = (await db.execute(select(ParkingSession.id))).scalars().all()
    async with WorkerSessionLocal() as holder:
        row = await locked(holder, pending_id)
        row.status = SessionStatus.ABANDONED
        await holder.flush()
        holder_pid = await backend_pid(holder)
        entry_tap = asyncio.create_task(tap("gate-moto-in", Direction.ENTRY, "GUEST-1"))
        await wait_until_blocked_by(holder_pid)
        await holder.commit()
    await entry_tap

    assert (await session_row(pending_id)).status is SessionStatus.ABANDONED
    opened = await open_session("GUEST-1")
    assert opened is not None and opened.id != pending_id
    assert opened.plate_in is None and opened.needs_review


# --- 4: sweep_abandoned against an entry --------------------------------------


async def test_the_abandon_sweep_leaves_a_session_an_entry_just_bound(fresh_db, events):
    async with WorkerSessionLocal() as db:
        db.add(Card(uid="GUEST-1", status=CardStatus.IN_USE))
        pending = ParkingSession(
            status=SessionStatus.PENDING, sim=False, vehicle_class=MOTO,
            entry_gate="gate-moto-in", created_at=minutes_ago(2),
        )
        db.add(pending)
        await db.commit()
        pending_id = pending.id
    async with WorkerSessionLocal() as holder:
        row = await locked(holder, pending_id)
        row.status, row.card_uid, row.entry_ts = SessionStatus.OPEN, "GUEST-1", datetime.now(UTC)
        await holder.flush()
        holder_pid = await backend_pid(holder)
        async with WorkerSessionLocal() as db:
            sweep = asyncio.create_task(session_engine.sweep_abandoned(db))
            await wait_until_blocked_by(holder_pid)
            await holder.commit()
            assert await sweep == 0

    assert (await session_row(pending_id)).status is SessionStatus.OPEN
    assert await alert_count() == 0 and data(events, "alert") == []


# --- 5: the not-returned sweep against an exit --------------------------------


async def test_the_not_returned_sweep_leaves_a_card_an_exit_just_took_back(fresh_db, events):
    session_id = await add_open("GUEST-1", sim=False, entered=minutes_ago(25 * 60))
    async with WorkerSessionLocal() as holder:
        row = await locked(holder, session_id)
        row.status, row.exit_ts = SessionStatus.CLOSED, datetime.now(UTC)
        (await holder.get(Card, "GUEST-1")).status = CardStatus.AVAILABLE
        await holder.flush()
        holder_pid = await backend_pid(holder)
        async with WorkerSessionLocal() as db:
            sweep = asyncio.create_task(session_engine.sweep_cards_not_returned(db))
            await wait_until_blocked_by(holder_pid)
            await holder.commit()
            assert await sweep == 0

    assert await card_status("GUEST-1") is CardStatus.AVAILABLE
    assert await alert_count() == 0
```

- [ ] **Step 3: Watch them fail**

Run: `CHECK --only db`
Expected: `5 failed, 19 passed`. Each new test fails on its outcome, not on the wait. The old code
does not lock when it reads, but it still blocks on the holder's lock when it writes, and then
overwrites the holder's change:
- **1:** the exit closes the session again, so there is no `gate_reject`
  (`ValueError: not enough values to unpack`).
- **2:** `200 != 409`.
- **3:** the abandoned session is reopened, so its status is `OPEN`.
- **4:** `1 != 0`.
- **5:** `1 != 0`.

If a test fails in `wait_until_blocked_by` ("never waited"), stop and report it: the path never
reached the holder's row, so the test is wrong, not the code.

- [ ] **Step 4: Lock where the status changes**

In `platform/backend/app/services/session_engine.py`:

1. Replace the whole of `_find_pending` with:

   ```python
   async def _find_pending(session: AsyncSession, ev: CardEvent) -> ParkingSession | None:
       """Resolve which capture this tap belongs to, and lock it.

       The gate node cannot know the id the server minted, so session_id is honoured
       when present and otherwise the newest PENDING session at this gate inside the
       abandonment window is used. The row is locked, and once the lock is held it
       must still be PENDING (spec 2026-09-26 section 4.1): a capture sweep_abandoned
       or the reset retired a moment before is not bound, and the tap is then
       treated as one with no capture.
       """
       if ev.session_id is not None:
           ps = (
               await session.execute(
                   select(ParkingSession)
                   .where(
                       ParkingSession.id == ev.session_id,
                       ParkingSession.status == SessionStatus.PENDING,
                   )
                   .with_for_update()
                   .execution_options(populate_existing=True)
               )
           ).scalars().first()
           if ps is not None:
               return ps

       cutoff = _utc(ev.ts) - timedelta(seconds=settings.pending_session_timeout_s)
       return (
           await session.execute(
               select(ParkingSession)
               .where(
                   ParkingSession.status == SessionStatus.PENDING,
                   ParkingSession.entry_gate == ev.node_id,
                   ParkingSession.created_at >= cutoff,
               )
               .order_by(ParkingSession.created_at.desc())
               .limit(1)
               .with_for_update()
               .execution_options(populate_existing=True)
           )
       ).scalars().first()
   ```

2. In `_close_exit`, replace its first statement (the `ps = (…).scalars().first()` that selects
   the card's OPEN session) with:

   ```python
       # Locked, and checked again once the lock is held (spec 2026-09-26 section
       # 4.1): a session the sim sweep, the reset or an operator closed a moment
       # before is not returned, so it is never finalised twice.
       ps = (
           await session.execute(
               select(ParkingSession)
               .where(
                   ParkingSession.card_uid == ev.card_uid,
                   ParkingSession.status == SessionStatus.OPEN,
               )
               .with_for_update()
               .execution_options(populate_existing=True)
           )
       ).scalars().first()
   ```

3. Replace the whole of `sweep_abandoned` with:

   ```python
   async def sweep_abandoned(session: AsyncSession) -> int:
       """FR-4.3: a PENDING session with no card within 60 s becomes ABANDONED.

       This is also how a car that approached the gate and drove off is detected.
       One UPDATE, which checks the status itself (spec 2026-09-26 section 4.1): a
       session an entry bound a moment before is left alone.
       """
       cutoff = datetime.now(UTC) - timedelta(seconds=settings.pending_session_timeout_s)
       stale = (
           await session.execute(
               update(ParkingSession)
               .where(
                   ParkingSession.status == SessionStatus.PENDING,
                   ParkingSession.created_at < cutoff,
               )
               .values(status=SessionStatus.ABANDONED)
               .returning(ParkingSession.id)
               .execution_options(synchronize_session=False)
           )
       ).scalars().all()
       for session_id in stale:
           await raise_alert(
               session,
               AlertKind.SESSION_ABANDONED,
               AlertSeverity.INFO,
               f"Session {session_id} abandoned: no card presented within "
               f"{settings.pending_session_timeout_s} s",
               "session",
               str(session_id),
           )
       await session.commit()
       if stale:
           log.info("abandoned sessions swept", extra={"count": len(stale)})
       return len(stale)
   ```

4. Replace the whole of `sweep_cards_not_returned` with:

   ```python
   async def sweep_cards_not_returned(session: AsyncSession) -> int:
       """FR-2.4: an OPEN session older than 24 h means the card never came back.

       The overdue sessions are locked, so a session an exit closed a moment
       before is not returned, and its card is not blocked (spec 2026-09-26
       section 4.1).
       """
       cutoff = datetime.now(UTC) - timedelta(hours=settings.card_not_returned_after_h)
       overdue = (
           await session.execute(
               select(ParkingSession)
               .where(
                   ParkingSession.status == SessionStatus.OPEN,
                   ParkingSession.entry_ts < cutoff,
               )
               .order_by(ParkingSession.id)
               .with_for_update()
               .execution_options(populate_existing=True)
           )
       ).scalars().all()

       count = 0
       for ps in overdue:
           if not ps.card_uid:
               continue
           card = await session.get(Card, ps.card_uid)
           if card is None or card.status is CardStatus.BLOCKED:
               continue
           card.status = CardStatus.BLOCKED
           card.blocked_reason = f"Not returned; session {ps.id} open since {ps.entry_ts}"
           await raise_alert(
               session,
               AlertKind.CARD_NOT_RETURNED,
               AlertSeverity.WARNING,
               f"Card {ps.card_uid} not returned after "
               f"{settings.card_not_returned_after_h} h (session {ps.id})",
               "card",
               ps.card_uid,
           )
           count += 1
       # Always: the commit also releases the rows' locks.
       await session.commit()
       return count
   ```

In `platform/backend/app/api/v1/sessions.py`, in `patch_session`:
1. Replace

   ```python
       ps = await session.get(ParkingSession, session_id)
       if ps is None:
           raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")
   ```

   with:

   ```python
       # Locked before anything changes (spec 2026-09-26 section 4.1), so a
       # force-close and an exit cannot both close the session: whichever comes
       # second finds it closed, and here answers 409.
       ps = (
           await session.execute(
               select(ParkingSession)
               .where(ParkingSession.id == session_id)
               .with_for_update()
               .execution_options(populate_existing=True)
           )
       ).scalars().first()
       if ps is None:
           raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")
   ```
2. Replace its last two lines,

   ```python
       await session.commit()
       return await session_out(session, session_id)
   ```

   with:

   ```python
       await session.commit()
       out = await session_out(session, session_id)
       if out is None:
           # There is no delete endpoint, so this cannot happen today (2b follow-up T4).
           raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")
       return out
   ```

- [ ] **Step 5: Watch them pass**

Run: `CHECK --only lint,backend-tests,db`
Expected: all three pass. `db`: `24 passed`. `backend-tests`: `518 passed, 24 skipped`.

- [ ] **Step 6: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/session-rules-2c3 add platform/backend/tests/test_db_races.py platform/backend/app/services/session_engine.py platform/backend/app/api/v1/sessions.py
git -C D:/SmartParkingLot/.claude/worktrees/session-rules-2c3 commit -m "fix: a session's status changes under its row lock, checked again" -m "Spec 2026-09-26 section 4.1. The entry, the exit, the operator's force-close and the not-returned sweep lock the session row and check its status again before changing it; sweep_abandoned is one UPDATE that checks the status itself. So an exit can no longer finalise a session the reset closed, a force-close cannot race an exit, and a sweep cannot overwrite an entry. Race tests on real separate connections pin each case. patch_session returns SessionOut, not an optional." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 3: A class with no active bays, and the exact overnight guard (D3, D4)

Spec §3.1 and §3.2.

**Files:**
- Modify: `platform/backend/app/services/session_rules.py` (`free_for_class`)
- Modify: `platform/backend/app/services/fee.py` (`same_day_max_fee`)
- Modify: `platform/backend/tests/test_session_rules.py`
- Modify: `platform/backend/tests/test_fee.py`
- Modify: `platform/backend/tests/test_availability.py` (one docstring)
- Create: `platform/backend/tests/test_db_session_rules.py`

**Interfaces:**
- Consumes: `add_lanes`, `data`, `open_session`, `tap` with `snapshot=`, and the `events` fixture
  (Task 2).
- Produces: `tests/test_db_session_rules.py`, which Task 4 extends.

- [ ] **Step 1: Write the failing tests**

In `platform/backend/tests/test_session_rules.py`, replace the whole of
`test_capacity_falls_back_to_the_whole_lot` with:

```python
def test_capacity_falls_back_to_the_whole_lot():
    """For a lane with no class, and for a snapshot with no per-class counts at
    all: one a backend older than plan 2b cached."""
    assert free_for_class(SNAPSHOT, None) == 7
    assert free_for_class({"free": 4}, CAR) == 4


def test_a_class_the_snapshot_does_not_list_has_no_free_bay():
    """Spec 2026-09-26 section 3.1 (decision D3): every bay of the class was
    deleted or deactivated, so summarise left it out. Its lane closes rather
    than admitting against the other class's bays."""
    only_cars = {"free": 7, "classes": [{"vehicle_class": "car", "free": 7}]}
    assert free_for_class(only_cars, MOTO) == 0
    assert free_for_class({"free": 4, "classes": []}, MOTO) == 0
    assert free_for_class(only_cars, CAR) == 7
```

In `platform/backend/tests/test_fee.py`, add after `test_a_policy_without_an_overnight_fee_is_not_checked`:

```python
@pytest.mark.parametrize("basis", [NightBasis.OVERLAP, NightBasis.EXIT, NightBasis.ENTRY])
def test_the_ceiling_counts_a_stay_that_leaves_as_a_cheaper_night_rate_starts(car, basis):
    """Spec 2026-09-26 section 3.2 (decision D4). Base 5,000, a night rate of
    3,000 from 18:00, no curfew. A stay that leaves at exactly 18:00 still pays
    the base, so a same-day stay can cost 5,000, and an overnight fee of 4,000
    would make leaving the vehicle overnight the cheaper choice. The old guard
    tried only 23:59:59, saw 3,000 under the OVERLAP and EXIT bases, and let it
    through. Under ENTRY an arrival before 18:00 pays the base at any exit, so
    that ceiling was already right."""
    car.flat_fee, car.night_flat_fee, car.night_from = 5_000, 3_000, time(18, 0)
    car.night_basis, car.overnight_fee = basis, 4_000
    assert same_day_max_fee(car) == 5_000
    assert overnight_fee_error(car).startswith("overnight_fee: must be more than 5000,")
```

Create `platform/backend/tests/test_db_session_rules.py`:

```python
"""The session and card rules against PostgreSQL - spec 2026-09-26 sections 2
and 3.1."""

import pytest
from sp_schemas import Direction

from .db_helpers import add_lanes, data, open_session, tap

pytestmark = pytest.mark.db


async def test_a_lane_whose_class_has_no_active_bays_is_refused_as_full(fresh_db, events):
    """Every motorbike bay deleted or deactivated: summarise leaves the class
    out of the snapshot, and the motorbike lane closes instead of admitting
    against the car bays (decision D3)."""
    await add_lanes()
    only_cars = {"free": 7, "classes": [{"vehicle_class": "car", "free": 7}]}
    await tap("gate-moto-in", Direction.ENTRY, "GUEST-1", snapshot=only_cars)

    [reject] = data(events, "gate_reject")
    assert reject["reason"] == "LOT_FULL"
    [alert] = data(events, "alert")
    assert (alert["kind"], alert["message"]) == (
        "rejected_full", "Entry refused at gate-moto-in: no free motorbike bay",
    )
    assert await open_session("GUEST-1") is None
```

- [ ] **Step 2: Watch them fail**

Run: `CHECK --only backend-tests,db`
Expected:
- `backend-tests`: `3 failed, 519 passed, 25 skipped`. The failures are
  `test_a_class_the_snapshot_does_not_list_has_no_free_bay` (`7 != 0`) and the new fee test's
  `OVERLAP` and `EXIT` cases (`3000 != 5000`). Its `ENTRY` case passes.
- `db`: `1 failed, 24 passed`. The lane test fails: the tap is admitted, so there is no
  `gate_reject`.

- [ ] **Step 3: The two rules**

In `platform/backend/app/services/session_rules.py`, replace the whole of `free_for_class` with:

```python
def free_for_class(snapshot: dict, vehicle_class: VehicleClass | None) -> int:
    """Free bays for this lane's class, from the availability snapshot.

    A lane with no class is checked against the lot-wide count. A classed lane
    is checked against its own class's count. A class the snapshot does not list
    has no active bays, so none are free and its lanes close (spec 2026-09-26
    section 3.1). Only a snapshot with no per-class counts at all - one cached
    by a backend older than plan 2b - falls back to the lot-wide count. UNKNOWN
    is never free: availability.summarise already left it out of every count.
    """
    classes = snapshot.get("classes")
    if vehicle_class is None or not isinstance(classes, list):
        return int(snapshot.get("free", 0))
    for entry in classes:
        if entry.get("vehicle_class") == vehicle_class.value:
            return int(entry.get("free", 0))
    return 0
```

In `platform/backend/app/services/fee.py`, replace the whole of `same_day_max_fee` with:

```python
def same_day_max_fee(policy: FeePolicy) -> int:
    """The most a policy charges for a stay that does not cross midnight.

    For a fixed entry the fee never falls as the exit moves later, except once:
    when a night rate cheaper than the base rate starts. So the maximum is a
    stay that leaves either at 23:59:59 lot time or exactly at night_from, the
    last moment before the night rate (spec 2026-09-26 section 3.2). Both exits
    are tried for every entry minute of the day.
    """
    day_start = datetime.combine(_REFERENCE_DAY, time(0, 0), tzinfo=LOT_TZ)
    exits = [datetime.combine(_REFERENCE_DAY, time(23, 59, 59), tzinfo=LOT_TZ)]
    if policy.night_from is not None:
        exits.append(datetime.combine(_REFERENCE_DAY, policy.night_from, tzinfo=LOT_TZ))
    return max(
        compute_fee(day_start + timedelta(minutes=minute), exit_ts, policy).fee
        for minute in range(24 * 60)
        for exit_ts in exits
    )
```

In `platform/backend/tests/test_availability.py`, the docstring of
`test_a_class_with_no_bays_is_absent_rather_than_zero` becomes:

```python
    """session_rules.free_for_class then counts the class as 0 free, so its
    lanes close (spec 2026-09-26 section 3.1)."""
```

- [ ] **Step 4: Watch them pass**

Run: `CHECK --only lint,backend-tests,db`
Expected: all three pass. `backend-tests`: `522 passed, 25 skipped`. `db`: `25 passed`. The
existing `test_the_same_day_maximum_is_a_stay_until_just_before_midnight` still expects 33,000: its
fixture's night rate (3,000) is above its base (2,000).

- [ ] **Step 5: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/session-rules-2c3 add platform/backend/app/services/session_rules.py platform/backend/app/services/fee.py platform/backend/tests/test_session_rules.py platform/backend/tests/test_fee.py platform/backend/tests/test_availability.py platform/backend/tests/test_db_session_rules.py
git -C D:/SmartParkingLot/.claude/worktrees/session-rules-2c3 commit -m "fix: a class with no active bays closes its lanes, and the overnight guard is exact" -m "Spec 2026-09-26 sections 3.1 and 3.2 (decisions D3 and D4). A class the snapshot does not list counts as 0 free instead of falling back to the lot-wide count. same_day_max_fee also tries an exit at exactly night_from, so a night rate below the base can no longer let an overnight fee undercut a same-day stay." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 4: A lost card at entry, and cards not returned (D1, D2)

Spec §2.1 and §2.2.

**Files:**
- Modify: `platform/backend/app/services/session_engine.py` (the models import, `_bind_entry`,
  `sweep_cards_not_returned`, a new `_not_returned_alert_raised`)
- Modify: `platform/backend/tests/test_db_session_rules.py`

**Interfaces:**
- Consumes: `sweep_cards_not_returned` with its row lock (Task 2); `add_tag`, `capture`,
  `card_status`, `data`, `open_session`, `tap`, `MOTO` and the `events` fixture (Task 2).
- Produces: `sweep_cards_not_returned(session) -> int`, the number of alerts it raised.

- [ ] **Step 1: Write the failing tests**

In `platform/backend/tests/test_db_session_rules.py`, replace the import block (from `import pytest`
down to the `.db_helpers` import) with:

```python
from datetime import UTC, datetime, timedelta

import pytest
from sp_schemas import AlertKind, AlertSeverity, CardStatus, Direction, SessionStatus

from app.db import WorkerSessionLocal
from app.models import Alert, Card, ParkingSession
from app.services import session_engine

from .db_helpers import MOTO, add_lanes, add_tag, capture, card_status, data, open_session, tap
```

Then add at the end of the file:

```python
# --- a lost card at entry (spec 2026-09-26 section 2.1, decision D1) -----------


async def test_a_lost_card_is_refused_at_entry_and_stays_lost(fresh_db, events):
    """Refused exactly as a blocked card is, under the same reason and alert
    kind; the lost mark is kept."""
    await add_lanes()
    async with WorkerSessionLocal() as db:
        db.add(Card(uid="GUEST-1", status=CardStatus.LOST))
        await db.commit()
    await capture("gate-moto-in", Direction.ENTRY, "59K12345")
    await tap("gate-moto-in", Direction.ENTRY, "GUEST-1")

    [reject] = data(events, "gate_reject")
    assert reject["reason"] == "CARD_BLOCKED"
    [alert] = data(events, "alert")
    assert (alert["kind"], alert["severity"], alert["entity"]) == (
        "card_blocked", "warning", "card",
    )
    assert alert["message"] == "Lost card GUEST-1 presented at gate-moto-in"
    assert await card_status("GUEST-1") is CardStatus.LOST
    assert await open_session("GUEST-1") is None


async def test_a_blocked_card_keeps_its_message(fresh_db, events):
    await add_lanes()
    async with WorkerSessionLocal() as db:
        db.add(Card(uid="GUEST-1", status=CardStatus.BLOCKED))
        await db.commit()
    await tap("gate-moto-in", Direction.ENTRY, "GUEST-1")

    [alert] = data(events, "alert")
    assert alert["message"] == "Blocked card GUEST-1 presented at gate-moto-in"


# --- cards not returned (spec 2026-09-26 section 2.2, decision D2) -------------


def hours_ago(hours: float) -> datetime:
    return datetime.now(UTC) - timedelta(hours=hours)


async def add_overdue(uid: str) -> int:
    """An OPEN session that entered 25 hours ago, on an existing card; its id."""
    entered = hours_ago(25)
    async with WorkerSessionLocal() as db:
        ps = ParkingSession(
            card_uid=uid, status=SessionStatus.OPEN, sim=False, vehicle_class=MOTO,
            entry_ts=entered, created_at=entered,
        )
        db.add(ps)
        await db.commit()
        return ps.id


async def test_the_sweep_blocks_a_guest_card_alerts_a_tag_once_and_skips_a_lost_card(
    fresh_db, events
):
    """A registered tag is never blocked, and gets one warning per session; a
    guest card is blocked; a lost card is left as the operator marked it."""
    await add_tag("REG0001", "59F123456", MOTO)
    async with WorkerSessionLocal() as db:
        db.add_all([
            Card(uid="GUEST-1", status=CardStatus.IN_USE),
            Card(uid="GUEST-2", status=CardStatus.LOST),
        ])
        (await db.get(Card, "REG0001")).status = CardStatus.IN_USE
        await db.commit()
    tag_session = await add_overdue("REG0001")
    guest_session = await add_overdue("GUEST-1")
    await add_overdue("GUEST-2")

    for expected in (2, 0):
        async with WorkerSessionLocal() as db:
            assert await session_engine.sweep_cards_not_returned(db) == expected

    assert await card_status("REG0001") is CardStatus.IN_USE
    assert await card_status("GUEST-1") is CardStatus.BLOCKED
    assert await card_status("GUEST-2") is CardStatus.LOST
    alerts = data(events, "alert")
    assert [(alert["kind"], alert["entity_id"]) for alert in alerts] == [
        ("card_not_returned", "REG0001"), ("card_not_returned", "GUEST-1"),
    ]
    assert alerts[0]["message"] == (
        f"Registered tag REG0001 has been inside for more than 24 h (session {tag_session}); "
        "the tag stays active"
    )
    assert alerts[1]["message"] == (
        f"Card GUEST-1 not returned after 24 h (session {guest_session})"
    )


async def test_a_tags_alert_from_an_earlier_session_does_not_count_for_this_one(
    fresh_db, events
):
    await add_tag("REG0001", "59F123456", MOTO)
    async with WorkerSessionLocal() as db:
        (await db.get(Card, "REG0001")).status = CardStatus.IN_USE
        db.add(
            Alert(
                ts=hours_ago(30), kind=AlertKind.CARD_NOT_RETURNED,
                severity=AlertSeverity.WARNING, message="an earlier session's alert",
                entity="card", entity_id="REG0001",
            )
        )
        await db.commit()
    await add_overdue("REG0001")

    async with WorkerSessionLocal() as db:
        assert await session_engine.sweep_cards_not_returned(db) == 1
    assert await card_status("REG0001") is CardStatus.IN_USE
```

- [ ] **Step 2: Watch them fail**

Run: `CHECK --only db`
Expected: `3 failed, 26 passed`.
- The lost-card test fails: the lost card is admitted, so there is no `gate_reject`.
- The first sweep test fails with `3 != 2`: the tag and the lost card are blocked too.
- The earlier-alert test fails at its last line: the tag is blocked.
- `test_a_blocked_card_keeps_its_message` passes already. It pins the message D1 must keep.

- [ ] **Step 3: The two rules**

In `platform/backend/app/services/session_engine.py`:

1. The import `from ..models import Card, Detection, FeePolicy, Node, ParkingSession, Vehicle`
   becomes `from ..models import Alert, Card, Detection, FeePolicy, Node, ParkingSession, Vehicle`.
2. In `_bind_entry`, replace

   ```python
       if card is not None and card.status is CardStatus.BLOCKED:
           await _reject(
               session, ev, RejectReason.CARD_BLOCKED, AlertKind.CARD_BLOCKED,
               f"Blocked card {ev.card_uid} presented at {ev.node_id}",
           )
           return
   ```

   with:

   ```python
       if card is not None and card.status in (CardStatus.BLOCKED, CardStatus.LOST):
           # A lost card is refused exactly as a blocked one, under the same reason
           # and alert kind, and keeps its lost mark (spec 2026-09-26 section 2.1).
           what = "Lost" if card.status is CardStatus.LOST else "Blocked"
           await _reject(
               session, ev, RejectReason.CARD_BLOCKED, AlertKind.CARD_BLOCKED,
               f"{what} card {ev.card_uid} presented at {ev.node_id}",
           )
           return
   ```
3. Replace the whole of `sweep_cards_not_returned` (as Task 2 left it) with the two functions
   below:

   ```python
   async def sweep_cards_not_returned(session: AsyncSession) -> int:
       """FR-2.4: an OPEN session older than 24 h means the card never came back.

       Spec 2026-09-26 section 2.2 (decision D2):
         * a guest card is blocked, with a warning
         * a registered tag is permanent, and is never blocked - finalise never
           unblocks a card, so blocking one would refuse its own vehicle at the
           next entry - but gets one warning per session
         * a card an operator has already taken out of service (blocked or lost)
           is left as they left it

       The overdue sessions are locked, so a session an exit closed a moment
       before is not returned, and its card is left alone (section 4.1). Returns
       the number of alerts raised.
       """
       cutoff = datetime.now(UTC) - timedelta(hours=settings.card_not_returned_after_h)
       overdue = (
           await session.execute(
               select(ParkingSession)
               .where(
                   ParkingSession.status == SessionStatus.OPEN,
                   ParkingSession.entry_ts < cutoff,
               )
               .order_by(ParkingSession.id)
               .with_for_update()
               .execution_options(populate_existing=True)
           )
       ).scalars().all()

       hours = settings.card_not_returned_after_h
       count = 0
       for ps in overdue:
           if not ps.card_uid:
               continue
           card = await session.get(Card, ps.card_uid)
           if card is None or card.status in (CardStatus.BLOCKED, CardStatus.LOST):
               continue
           if card.kind is CardKind.REGISTERED:
               if await _not_returned_alert_raised(session, card.uid, ps.entry_ts):
                   continue
               message = (
                   f"Registered tag {card.uid} has been inside for more than {hours} h "
                   f"(session {ps.id}); the tag stays active"
               )
           else:
               card.status = CardStatus.BLOCKED
               card.blocked_reason = f"Not returned; session {ps.id} open since {ps.entry_ts}"
               message = f"Card {card.uid} not returned after {hours} h (session {ps.id})"
           await raise_alert(
               session, AlertKind.CARD_NOT_RETURNED, AlertSeverity.WARNING,
               message, "card", card.uid,
           )
           count += 1
       # Always: the commit also releases the rows' locks.
       await session.commit()
       return count


   async def _not_returned_alert_raised(session: AsyncSession, uid: str, since: datetime) -> bool:
       """Whether this card already has a not-returned alert dated at or after
       `since`, the entry of its open session. The alerts table is the marker that
       keeps a registered tag to one warning per session (spec 2026-09-26 section
       2.2), so no column is needed."""
       query = (
           select(Alert.id)
           .where(
               Alert.kind == AlertKind.CARD_NOT_RETURNED,
               Alert.entity == "card",
               Alert.entity_id == uid,
               Alert.ts >= since,
           )
           .limit(1)
       )
       return (await session.execute(query)).first() is not None
   ```

- [ ] **Step 4: Watch them pass**

Run: `CHECK --only lint,backend-tests,db`
Expected: all three pass. `db`: `29 passed`, the race test for this sweep (Task 2, case 5)
included. `backend-tests`: `522 passed, 29 skipped`.

- [ ] **Step 5: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/session-rules-2c3 add platform/backend/app/services/session_engine.py platform/backend/tests/test_db_session_rules.py
git -C D:/SmartParkingLot/.claude/worktrees/session-rules-2c3 commit -m "fix: a lost card is refused at entry, and a registered tag is never blocked as not returned" -m "Spec 2026-09-26 sections 2.1 and 2.2 (decisions D1 and D2). A lost card is refused like a blocked one, under the card_blocked reason and alert kind, and stays lost. The not-returned sweep gives a registered tag one warning per session instead of blocking it, still blocks a guest card, and leaves a blocked or lost card alone." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 5: The reset, reordered

Spec §4.2, §4.3, §5.3 (`internal.py`) and §7.3, cases 6 and 9.

**Files:**
- Modify: `platform/backend/app/services/session_engine.py` (the `collections.abc` import, the
  simulated-session close loop, `retire_sim_sessions`)
- Modify: `platform/backend/app/api/internal.py`
- Modify: `platform/backend/tests/test_sim_reset_route.py`
- Modify: `platform/backend/tests/db_scenarios/sim_reset.py` (one assertion)
- Create: `platform/backend/tests/test_db_sim_reset.py`
- Modify: `platform/backend/tests/test_db_races.py` (cases 6 and 9)

**Interfaces:**
- Consumes: the race-test helpers (Task 2); `audit` from `app.api.deps`.
- Produces:
  - `session_engine.AuditStep = Callable[[dict], Awaitable[None]]`
  - `retire_sim_sessions(session, audit_step: AuditStep | None = None) -> SimRetirement`
  - `_open_sim_ids(session, entered_before) -> list[int]`
  - `_close_sim_sessions(session, ids) -> tuple[int, int]`
  - `_close_open_sim_sessions(session, entered_before) -> tuple[int, int]`, kept for the hourly
    sweep and `tests/test_sim_sweep.py`

- [ ] **Step 1: Write the failing tests**

Create `platform/backend/tests/test_db_sim_reset.py`:

```python
"""The reset's order against PostgreSQL - spec 2026-09-26 sections 4.2 and 4.3:
what its first commit holds, and the close loop's log."""

import logging
from datetime import UTC, datetime, timedelta

import pytest
from sp_schemas import CardStatus, SessionStatus
from sqlalchemy import select

from app.api.deps import audit
from app.db import WorkerSessionLocal
from app.models import AuditLog, Card, ParkingSession
from app.services import session_engine

from .db_helpers import MOTO

pytestmark = pytest.mark.db


async def add_sim(uid: str | None, status: SessionStatus) -> int:
    """A simulated session, on a card in use when it has one; its id."""
    ten_minutes_ago = datetime.now(UTC) - timedelta(minutes=10)
    async with WorkerSessionLocal() as db:
        if uid is not None:
            db.add(Card(uid=uid, status=CardStatus.IN_USE))
            await db.flush()
        ps = ParkingSession(
            card_uid=uid, status=status, sim=True, vehicle_class=MOTO,
            entry_ts=ten_minutes_ago if status is SessionStatus.OPEN else None,
            created_at=ten_minutes_ago,
        )
        db.add(ps)
        await db.commit()
        return ps.id


async def status_of(session_id: int) -> SessionStatus:
    async with WorkerSessionLocal() as db:
        return (await db.get(ParkingSession, session_id)).status


async def failing_finalise(*args, **kwargs) -> None:
    raise RuntimeError("the close step fails")


async def test_the_first_commit_holds_the_abandonments_and_the_audit_row(
    fresh_db, events, monkeypatch
):
    """Every close fails here, and still the abandonment and the audit row stand:
    they committed before any session was closed."""
    pending_id = await add_sim(None, SessionStatus.PENDING)
    open_id = await add_sim("SIMG0001", SessionStatus.OPEN)
    monkeypatch.setattr(session_engine, "finalise", failing_finalise)
    async with WorkerSessionLocal() as db:

        async def audit_step(detail: dict) -> None:
            await audit(db, None, "sim.reset", "session", None, detail)

        counts = await session_engine.retire_sim_sessions(db, audit_step)

    assert counts == session_engine.SimRetirement(closed=0, abandoned=1, failed=1)
    assert await status_of(pending_id) is SessionStatus.ABANDONED
    assert await status_of(open_id) is SessionStatus.OPEN
    async with WorkerSessionLocal() as db:
        query = select(AuditLog).where(AuditLog.action == "sim.reset")
        rows = (await db.execute(query)).scalars().all()
    assert [row.detail for row in rows] == [{"abandoned": 1, "to_close": 1}]


async def test_a_session_opened_after_the_reset_listed_its_sessions_is_left_open(
    fresh_db, events
):
    """The reset closes only what its first transaction listed. A session a new
    mock run opens meanwhile - here, from the audit step, on another connection
    - stays open."""
    old_id = await add_sim("SIMG0001", SessionStatus.OPEN)
    new_ids: list[int] = []

    async def audit_step(detail: dict) -> None:
        new_ids.append(await add_sim("SIMG0002", SessionStatus.OPEN))

    async with WorkerSessionLocal() as db:
        counts = await session_engine.retire_sim_sessions(db, audit_step)

    assert counts == session_engine.SimRetirement(closed=1, abandoned=0, failed=0)
    assert await status_of(old_id) is SessionStatus.FORCE_CLOSED
    assert await status_of(new_ids[0]) is SessionStatus.OPEN


async def test_a_failed_close_is_logged_before_its_rollback(
    fresh_db, events, monkeypatch, caplog
):
    """Spec 2026-09-26 section 4.3: even a rollback that raises cannot lose the
    failing session's id."""
    open_id = await add_sim("SIMG0001", SessionStatus.OPEN)

    async def failing_rollback() -> None:
        raise RuntimeError("the rollback fails too")

    monkeypatch.setattr(session_engine, "finalise", failing_finalise)
    async with WorkerSessionLocal() as db:
        monkeypatch.setattr(db, "rollback", failing_rollback)
        with caplog.at_level(logging.ERROR, logger=session_engine.log.name):
            with pytest.raises(RuntimeError, match="the rollback fails too"):
                await session_engine.retire_sim_sessions(db)

    logged = [
        record for record in caplog.records
        if record.getMessage() == "could not close a simulated session"
    ]
    assert [record.session_id for record in logged] == [open_id]
```

In `platform/backend/tests/test_db_races.py`, add at the end:

```python
# --- 6: the reset against a lock that is never released -----------------------


async def test_a_reset_that_cannot_lock_a_row_counts_it_failed_and_answers(fresh_db, events):
    """A stuck transaction holds the row for the whole reset. With a lock
    timeout the reset gives up on that row, counts it, and still answers (spec
    2026-09-26 section 4.4); the row stays OPEN for the hourly sweep. The close
    loop already worked this way: this pins what section 4.4 relies on."""
    session_id = await add_open("SIMG0001", sim=True, entered=minutes_ago(10))
    loop = asyncio.get_running_loop()
    async with WorkerSessionLocal() as holder:
        await locked(holder, session_id)
        async with WorkerSessionLocal() as db:
            await db.execute(text("SET lock_timeout = '500ms'"))
            started = loop.time()
            counts = await session_engine.retire_sim_sessions(db)
            elapsed = loop.time() - started
        await holder.rollback()

    assert counts == session_engine.SimRetirement(closed=0, abandoned=0, failed=1)
    assert elapsed < 3.0
    assert (await session_row(session_id)).status is SessionStatus.OPEN


# --- 9: the reset's PENDING step against an entry -----------------------------


async def test_the_reset_closes_a_pending_session_an_entry_just_bound(fresh_db, events):
    """The entry's bind commits first. The reset's abandon step then skips the
    session, and the reset closes it as the OPEN session it now is, releasing
    its card; the select-then-set it replaced abandoned it with the card still
    in use."""
    async with WorkerSessionLocal() as db:
        db.add(Card(uid="SIMG0001"))
        pending = ParkingSession(
            status=SessionStatus.PENDING, sim=True, vehicle_class=MOTO,
            entry_gate="gate-moto-in", created_at=datetime.now(UTC),
        )
        db.add(pending)
        await db.commit()
        pending_id = pending.id
    async with WorkerSessionLocal() as holder:
        row = await locked(holder, pending_id)
        row.status, row.card_uid, row.entry_ts = SessionStatus.OPEN, "SIMG0001", datetime.now(UTC)
        (await holder.get(Card, "SIMG0001")).status = CardStatus.IN_USE
        await holder.flush()
        holder_pid = await backend_pid(holder)
        async with WorkerSessionLocal() as db:
            reset = asyncio.create_task(session_engine.retire_sim_sessions(db))
            await wait_until_blocked_by(holder_pid)
            await holder.commit()
            counts = await reset

    assert counts == session_engine.SimRetirement(closed=1, abandoned=0, failed=0)
    assert (await session_row(pending_id)).status is SessionStatus.FORCE_CLOSED
    assert await card_status("SIMG0001") is CardStatus.AVAILABLE
```

In `platform/backend/tests/test_sim_reset_route.py`:
1. `FakeSession`'s docstring becomes:
   `"""Just what the route and the stubbed engine touch: audit's add() and the engine's commit()."""`.
   If that line is over 100 columns, wrap it after `touch:`.
2. Replace the `engine_calls` fixture's inner `retire` with:

   ```python
       async def retire(session, audit_step=None):
           calls.append(session)
           await audit_step({"abandoned": 1, "to_close": 3})
           await session.commit()
           return session_engine.SimRetirement(closed=3, abandoned=1, failed=0)
   ```
3. In `test_the_token_retires_and_writes_one_audit_row`, the line
   `assert row.detail == {"closed": 3, "abandoned": 1, "failed": 0}` becomes
   `assert row.detail == {"abandoned": 1, "to_close": 3}`. Its last line,
   `assert fake_db.commits == 1`, stays: that commit is now the engine's.
4. In `test_each_reset_answers_with_its_own_counts_and_audit_row`, replace everything from
   `counts = iter([` down to its last line with:

   ```python
       counts = iter([
           session_engine.SimRetirement(closed=3, abandoned=1, failed=0),
           session_engine.SimRetirement(closed=0, abandoned=0, failed=0),
       ])
       details = iter([{"abandoned": 1, "to_close": 3}, {"abandoned": 0, "to_close": 0}])

       async def retire(session, audit_step=None):
           await audit_step(next(details))
           await session.commit()
           return next(counts)

       monkeypatch.setattr(session_engine, "retire_sim_sessions", retire)
       first = post({"Authorization": f"Bearer {TOKEN}"})
       second = post({"Authorization": f"Bearer {TOKEN}"})
       assert (first.status_code, second.status_code) == (200, 200), second.text
       assert second.json() == {"closed": 0, "abandoned": 0, "failed": 0}
       assert [row.detail for row in fake_db.added] == [
           {"abandoned": 1, "to_close": 3},
           {"abandoned": 0, "to_close": 0},
       ]
       assert fake_db.commits == 2
   ```

In `platform/backend/tests/db_scenarios/sim_reset.py`, the line
`assert audit_row.detail == {"closed": 1, "abandoned": 0, "failed": 0}, audit_row.detail` becomes
`assert audit_row.detail == {"abandoned": 0, "to_close": 1}, audit_row.detail`.

- [ ] **Step 2: Watch them fail**

Run: `CHECK --only backend-tests,db`
Expected:
- `backend-tests`: `2 failed, 520 passed, 34 skipped`. Both route tests fail: the route still calls
  the engine with no audit step, so the stub calls `None`.
- `db`: `5 failed, 29 passed`.
  - `test_db_sim_reset.py`: all three fail. Two raise `TypeError`, because `retire_sim_sessions`
    takes no audit step. In the third, the rollback raises before anything is logged.
  - Race case 9 fails with `(0, 1, 0)`: the old PENDING step abandons the session the entry bound.
  - `test_scenario[sim_reset]` fails on the audit detail.
  - Race case 6 passes already (Spec clarifications).

- [ ] **Step 3: The reset**

In `platform/backend/app/services/session_engine.py`:

1. Add `from collections.abc import Awaitable, Callable` to the standard-library imports.
2. Replace everything from `class SimRetirement(NamedTuple):` down to the end of
   `_close_open_sim_sessions` with:

   ```python
   class SimRetirement(NamedTuple):
       """What retire_sim_sessions did. `failed` sessions are left OPEN for the
       hourly sweep."""

       closed: int
       abandoned: int
       failed: int


   #: What the reset's route hands retire_sim_sessions: it adds the sim.reset audit
   #: row, given its detail, to the session's current transaction.
   AuditStep = Callable[[dict], Awaitable[None]]


   async def _open_sim_ids(session: AsyncSession, entered_before: datetime | None) -> list[int]:
       """The OPEN simulated sessions' ids, in id order; with entered_before, only
       those that entered before it."""
       query = select(ParkingSession.id).where(
           ParkingSession.status == SessionStatus.OPEN,
           ParkingSession.sim.is_(True),
       )
       if entered_before is not None:
           query = query.where(ParkingSession.entry_ts < entered_before)
       return list((await session.execute(query.order_by(ParkingSession.id))).scalars().all())


   async def _close_sim_sessions(session: AsyncSession, ids: list[int]) -> tuple[int, int]:
       """Close these simulated sessions the way an operator's force-close does,
       with no fee: nobody knows when the vehicle left (spec 2026-09-17 section
       3.5). Shared by the hourly sweep and the mock's startup reset (spec
       2026-09-18 section 3.4).

       One session at a time, in id order: each row is locked and checked again,
       and finalise commits it on its own. A row another transaction holds fails
       after the lock timeout (DB_LOCK_TIMEOUT_MS) instead of hanging the loop. A
       session that fails is counted and logged, then rolled back - logged first,
       so its id survives a rollback that fails too (spec 2026-09-26 section 4.3)
       - and the rest still close. Returns (closed, failed).
       """
       now = datetime.now(UTC)
       closed = failed = 0
       for session_id in ids:
           try:
               ps = (
                   await session.execute(
                       select(ParkingSession)
                       .where(
                           ParkingSession.id == session_id,
                           ParkingSession.status == SessionStatus.OPEN,
                       )
                       .with_for_update()
                       .execution_options(populate_existing=True)
                   )
               ).scalars().first()
               if ps is None:
                   continue  # a real exit closed it after the ids were read
               await linker.on_session_closed(session, ps)
               await finalise(session, ps, now, SessionStatus.FORCE_CLOSED, charge=False)
               closed += 1
           except Exception:
               failed += 1
               log.exception(
                   "could not close a simulated session", extra={"session_id": session_id}
               )
               await session.rollback()
       return closed, failed


   async def _close_open_sim_sessions(
       session: AsyncSession, entered_before: datetime | None
   ) -> tuple[int, int]:
       """Close the OPEN simulated sessions that entered before entered_before,
       every one when it is None. Returns (closed, failed)."""
       return await _close_sim_sessions(session, await _open_sim_ids(session, entered_before))
   ```

   `sweep_open_sim_sessions` stays exactly as it is: it still calls `_close_open_sim_sessions`.
3. Replace the whole of `retire_sim_sessions` with:

   ```python
   async def retire_sim_sessions(
       session: AsyncSession, audit_step: AuditStep | None = None
   ) -> SimRetirement:
       """Spec 2026-09-18 section 3.3, in the order of spec 2026-09-26 section 4.2:
       retire every simulated session a simulator left behind. The mock asks for
       this at startup, before its first journey.

       First, one transaction: the PENDING simulated sessions become abandoned
       (without the alert sweep_abandoned would raise), the OPEN ones are listed,
       and audit_step - the route's sim.reset audit row - is given
       {"abandoned", "to_close"}. It commits before any session is closed, so the
       audit row cannot go missing, and a session created after it - by a new mock
       run, if this reset answers late - is never touched. Then each listed
       session closes as the sweep closes it: force_closed, no fee, card released,
       no alert. Real sessions (sim = false) are never touched.
       """
       abandoned = (
           await session.execute(
               update(ParkingSession)
               .where(
                   ParkingSession.status == SessionStatus.PENDING,
                   ParkingSession.sim.is_(True),
               )
               .values(status=SessionStatus.ABANDONED)
               .returning(ParkingSession.id)
               .execution_options(synchronize_session=False)
           )
       ).scalars().all()
       ids = await _open_sim_ids(session, entered_before=None)
       if audit_step is not None:
           await audit_step({"abandoned": len(abandoned), "to_close": len(ids)})
       await session.commit()
       closed, failed = await _close_sim_sessions(session, ids)
       return SimRetirement(closed=closed, abandoned=len(abandoned), failed=failed)
   ```

In `platform/backend/app/api/internal.py`:
1. In `require_sim_token`'s docstring, the line
   `    With no SIM_CONTROL_TOKEN on this backend the route does not exist (404).` becomes the two
   lines:

   ```
       With no SIM_CONTROL_TOKEN on this backend the route answers 404 (it is still
       registered, so a GET gets 405).
   ```
2. Replace the whole of `reset_sim_sessions` (keep its `@router.post(…)` decorator) with:

   ```python
   async def reset_sim_sessions(session: DbSession, request: Request) -> SimResetOut:
       """Retire every simulated session a previous simulator run left behind (spec
       2026-09-18 section 3.3). The mock calls this once at startup, before its
       first journey; a second call finds nothing and returns zeros.

       The sim.reset audit row goes into the reset's first commit, before any
       session closes, so it cannot go missing (spec 2026-09-26 section 4.2).
       """

       async def audit_step(detail: dict) -> None:
           await audit(session, None, "sim.reset", "session", None, detail, request)

       counts = await session_engine.retire_sim_sessions(session, audit_step)
       detail = counts._asdict()
       log.info("simulated sessions retired", extra=detail)
       return SimResetOut(**detail)
   ```

- [ ] **Step 4: Watch them pass**

Run: `CHECK --only lint,backend-tests,db`
Expected: all three pass. `backend-tests`: `522 passed, 34 skipped`, `test_sim_sweep.py`
unchanged and passing. `db`: `34 passed`.

- [ ] **Step 5: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/session-rules-2c3 add platform/backend/app/services/session_engine.py platform/backend/app/api/internal.py platform/backend/tests/test_sim_reset_route.py platform/backend/tests/db_scenarios/sim_reset.py platform/backend/tests/test_db_sim_reset.py platform/backend/tests/test_db_races.py
git -C D:/SmartParkingLot/.claude/worktrees/session-rules-2c3 commit -m "fix: the reset commits its abandonments, its list and its audit row before closing anything" -m "Spec 2026-09-26 sections 4.2 and 4.3. The PENDING step is one UPDATE that checks the status itself; the audit row, now {abandoned, to_close}, commits with it, so it cannot go missing; only sessions listed in that first transaction are closed, so a late reset cannot retire a new mock run's sessions. The close loop logs a failure before it rolls back." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 6: API errors: check first, and one net

Spec §5.1, §5.2 and §5.3 (the 422 constant), and §7.3, cases 7 and 8.

**Files:**
- Create: `platform/backend/app/api/errors.py`
- Modify: `platform/backend/app/main.py` (installs the net)
- Modify: `platform/backend/app/api/deps.py` (`require_node`)
- Modify: `platform/backend/app/api/v1/zones.py`
- Modify: `platform/backend/app/api/v1/slots.py`
- Modify: `platform/backend/app/services/cards.py` (`registered_vehicle`)
- Modify: `platform/backend/app/api/v1/admin_misc.py` (the 422s)
- Create: `platform/backend/tests/test_api_errors.py`
- Create: `platform/backend/tests/test_db_api_errors.py`
- Modify: `platform/backend/tests/test_db_races.py` (cases 7 and 8, and two imports)

**Interfaces:**
- Consumes: the race-test helpers (Task 2); `api`, `auth_headers` (Task 2).
- Produces:
  - `app.api.errors`: `UNPROCESSABLE = 422`, `unprocessable(errors: list[dict]) -> HTTPException`,
    `CONFLICT_DETAIL`, `BUSY_DETAIL`, `integrity_error`, `lock_timeout` and
    `install(app: FastAPI) -> None`
  - `app.api.deps.require_node(session, node_id: str | None) -> None`

- [ ] **Step 1: Write the failing database tests**

Create `platform/backend/tests/test_db_api_errors.py`:

```python
"""The zone, slot and card routes answer a bad reference or a taken code before
the database refuses it - spec 2026-09-26 section 5.1."""

import pytest

from .db_helpers import api, auth_headers

pytestmark = pytest.mark.db


async def test_a_zone_naming_no_node_is_a_404(fresh_db, events):
    headers = await auth_headers()
    async with api() as client:
        created = await client.post(
            "/api/v1/zones", json={"name": "Z1", "node_id": "nope"}, headers=headers
        )
        zone = await client.post("/api/v1/zones", json={"name": "Z1"}, headers=headers)
        patched = await client.patch(
            f"/api/v1/zones/{zone.json()['id']}", json={"node_id": "nope"}, headers=headers
        )
    assert (created.status_code, created.json()["detail"]) == (404, "Node nope not found")
    assert zone.status_code == 201, zone.text
    assert (patched.status_code, patched.json()["detail"]) == (404, "Node nope not found")


async def test_a_slot_is_checked_for_its_zone_its_node_and_its_code(fresh_db, events):
    headers = await auth_headers()
    async with api() as client:
        zone = await client.post("/api/v1/zones", json={"name": "Z1"}, headers=headers)
        zone_id = zone.json()["id"]

        async def create(**body):
            return await client.post(
                "/api/v1/slots", json={"zone_id": zone_id, **body}, headers=headers
            )

        async def patch(slot_id: int, **body):
            return await client.patch(f"/api/v1/slots/{slot_id}", json=body, headers=headers)

        no_zone = await client.post(
            "/api/v1/slots", json={"zone_id": 999, "code": "Z1-01"}, headers=headers
        )
        no_node = await create(code="Z1-01", sonar_node_id="nope")
        first = await create(code="Z1-01")
        second = await create(code="Z1-02")
        taken = await create(code="Z1-01")
        renamed = await patch(second.json()["id"], code="Z1-01")
        repointed = await patch(second.json()["id"], sonar_node_id="nope")
        kept = await patch(second.json()["id"], code="Z1-02")

    assert (no_zone.status_code, no_zone.json()["detail"]) == (404, "Zone 999 not found")
    assert (no_node.status_code, no_node.json()["detail"]) == (404, "Node nope not found")
    assert (first.status_code, second.status_code) == (201, 201), second.text
    for refused in (taken, renamed):
        assert (refused.status_code, refused.json()["detail"]) == (
            409, "Slot code 'Z1-01' already exists",
        )
    assert (repointed.status_code, repointed.json()["detail"]) == (404, "Node nope not found")
    assert kept.status_code == 200, kept.text
```

In `platform/backend/tests/test_db_races.py`, the import `from sp_schemas import CardStatus, Direction, SessionStatus`
becomes `from sp_schemas import CardKind, CardStatus, Direction, SessionStatus`, and
`from app.models import Card, ParkingSession` becomes
`from app.models import Card, ParkingSession, Vehicle`. Then add at the end of the file:

```python
# --- 7: two registrations binding one vehicle ---------------------------------


async def test_two_tags_registered_to_one_vehicle_at_once_answer_409(fresh_db, events):
    """Both pass the one-tag-per-vehicle check before either commits. The second
    then meets uq_cards_registered_vehicle, and the error net answers 409
    instead of a 500 (spec 2026-09-26 section 5.2)."""
    headers = await auth_headers()
    async with WorkerSessionLocal() as db:
        vehicle = Vehicle(plate_norm="59F123456", plate_text="59F1-234.56", vehicle_class=MOTO)
        db.add_all([vehicle, Card(uid="GUEST-1"), Card(uid="GUEST-2")])
        await db.commit()
        vehicle_id = vehicle.id
    async with WorkerSessionLocal() as holder:
        tag = await holder.get(Card, "GUEST-1")
        tag.kind, tag.vehicle_id = CardKind.REGISTERED, vehicle_id
        await holder.flush()
        holder_pid = await backend_pid(holder)
        async with api() as client:
            put = client.put(
                "/api/v1/cards/GUEST-2/registration",
                json={"plate": "59F1-234.56", "vehicle_class": "motorbike"},
                headers=headers,
            )
            register = asyncio.create_task(put)
            await wait_until_blocked_by(holder_pid)
            await holder.commit()
            response = await register

    assert response.status_code == 409, response.text
    assert response.json()["detail"] == (
        "This conflicts with a change saved at the same time. Reload and try again."
    )
    async with WorkerSessionLocal() as db:
        assert (await db.get(Card, "GUEST-2")).kind is CardKind.GUEST


# --- 8: two registrations of one new plate ------------------------------------


async def test_a_registration_naming_a_plate_being_created_shares_its_vehicle(
    fresh_db, events
):
    """The vehicle row is an INSERT ... ON CONFLICT DO NOTHING, then a read. The
    registration waits for the other insert, then binds its vehicle, where a
    read-then-insert answered 500 (spec 2026-09-26 section 5.1)."""
    headers = await auth_headers()
    async with WorkerSessionLocal() as db:
        db.add(Card(uid="GUEST-1"))
        await db.commit()
    async with WorkerSessionLocal() as holder:
        vehicle = Vehicle(plate_norm="59F123456", plate_text="59F1-234.56")
        holder.add(vehicle)
        await holder.flush()
        vehicle_id = vehicle.id
        holder_pid = await backend_pid(holder)
        async with api() as client:
            put = client.put(
                "/api/v1/cards/GUEST-1/registration",
                json={"plate": "59F1-234.56", "vehicle_class": "motorbike"},
                headers=headers,
            )
            register = asyncio.create_task(put)
            await wait_until_blocked_by(holder_pid)
            await holder.commit()
            response = await register

    assert response.status_code == 200, response.text
    assert response.json()["vehicle"]["id"] == vehicle_id
```

- [ ] **Step 2: Watch them fail**

Run: `CHECK --only db`
Expected: `4 failed, 34 passed`.
- `test_a_zone_naming_no_node_is_a_404`: the unknown node's `IntegrityError` escapes the app.
- The slot test fails at the rename. By then the missing zone has had the wrong 409, and the
  rename's `IntegrityError` escapes.
- Race cases 7 and 8: an `IntegrityError` escapes the app.

- [ ] **Step 3: Write the net's unit tests**

Create `platform/backend/tests/test_api_errors.py`:

```python
"""The API's shared error answers - spec 2026-09-26 section 5.2. A tiny app with
the net installed raises each database error the way SQLAlchemy's asyncpg
adapter does."""

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.api import errors
from app.main import app


class DriverError(Exception):
    """The driver's error, carrying its SQLSTATE as the asyncpg adapter's does."""

    def __init__(self, sqlstate: str) -> None:
        super().__init__(f"SQLSTATE {sqlstate}")
        self.sqlstate = sqlstate


def failing_app(error: Exception) -> FastAPI:
    failing = FastAPI()
    errors.install(failing)

    @failing.get("/")
    async def route() -> None:
        raise error

    return failing


async def answer(error: Exception) -> httpx.Response:
    transport = httpx.ASGITransport(app=failing_app(error), raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.get("/")


@pytest.mark.parametrize(
    ("error", "status", "detail"),
    [
        (IntegrityError("INSERT", {}, DriverError("23505")), 409, errors.CONFLICT_DETAIL),
        (IntegrityError("INSERT", {}, DriverError("23503")), 409, errors.CONFLICT_DETAIL),
        (DBAPIError("SELECT", {}, DriverError("55P03")), 503, errors.BUSY_DETAIL),
    ],
    ids=["unique", "foreign key", "lock timeout"],
)
async def test_a_race_answers_409_and_a_lock_timeout_503(error, status, detail):
    response = await answer(error)
    assert (response.status_code, response.json()) == (status, {"detail": detail})


@pytest.mark.parametrize(
    "error",
    [
        IntegrityError("INSERT", {}, DriverError("23502")),
        DBAPIError("SELECT", {}, DriverError("08006")),
    ],
    ids=["not null: a bug, not a race", "a lost connection"],
)
async def test_any_other_database_error_is_still_a_500(error):
    assert (await answer(error)).status_code == 500


def test_the_app_installs_both_handlers():
    assert app.exception_handlers[IntegrityError] is errors.integrity_error
    assert app.exception_handlers[DBAPIError] is errors.lock_timeout


def test_a_422_is_shaped_like_fastapis_own():
    exc = errors.unprocessable([{"loc": ["body", "name"], "msg": "x", "type": "value_error"}])
    assert (exc.status_code, exc.detail[0]["loc"]) == (422, ["body", "name"])
```

- [ ] **Step 4: Watch them fail**

Run: `CHECK --only backend-tests`
Expected: the run stops at collection, `ModuleNotFoundError: No module named 'app.api.errors'`
in `test_api_errors.py`. pytest stops a whole run on a collection error, which is why the
database tests ran first, in Step 2.

- [ ] **Step 5: The net**

Create `platform/backend/app/api/errors.py`:

```python
"""HTTP answers the routes share - spec 2026-09-26 section 5.

UNPROCESSABLE and unprocessable() shape a 422 like FastAPI's own validation
errors. The two exception handlers are the net for what slips between a
route's own checks and its commit: a unique or foreign-key violation from a
change saved at the same moment answers 409, and a statement that gave up
waiting for a lock (DB_LOCK_TIMEOUT_MS) answers 503. Every other error still
ends as a 500 with its traceback.
"""

import logging

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError, IntegrityError

log = logging.getLogger(__name__)

#: Starlette deprecates HTTP_422_UNPROCESSABLE_ENTITY, and its replacement,
#: HTTP_422_UNPROCESSABLE_CONTENT, is missing from the Starlette versions
#: fastapi>=0.115 allows. So neither name is used.
UNPROCESSABLE = 422

#: PostgreSQL's SQLSTATE codes (its manual's appendix A).
UNIQUE_VIOLATION = "23505"
FOREIGN_KEY_VIOLATION = "23503"
LOCK_NOT_AVAILABLE = "55P03"

CONFLICT_DETAIL = "This conflicts with a change saved at the same time. Reload and try again."
BUSY_DETAIL = "The record is busy. Try again in a moment."


def unprocessable(errors: list[dict]) -> HTTPException:
    """A 422 shaped like FastAPI's own validation errors, so the settings page
    reads both the same way. A model-level error has loc ["body"]."""
    return HTTPException(UNPROCESSABLE, errors)


def _sqlstate(exc: DBAPIError) -> str | None:
    """The SQLSTATE behind a database error, as the asyncpg adapter records it."""
    return getattr(exc.orig, "sqlstate", None)


async def integrity_error(request: Request, exc: IntegrityError) -> JSONResponse:
    """409 for a unique or foreign-key violation. Anything else is raised again,
    to end as a 500."""
    if _sqlstate(exc) not in (UNIQUE_VIOLATION, FOREIGN_KEY_VIOLATION):
        raise exc
    constraint = getattr(exc.orig.__cause__, "constraint_name", None)
    log.warning(
        "a change conflicted with one saved at the same time",
        extra={"constraint": constraint, "path": request.url.path},
    )
    return JSONResponse(status_code=409, content={"detail": CONFLICT_DETAIL})


async def lock_timeout(request: Request, exc: DBAPIError) -> JSONResponse:
    """503 for a statement that gave up waiting for a lock. Anything else is
    raised again, to end as a 500."""
    if _sqlstate(exc) != LOCK_NOT_AVAILABLE:
        raise exc
    log.warning("a request gave up waiting for a lock", extra={"path": request.url.path})
    return JSONResponse(status_code=503, content={"detail": BUSY_DETAIL})


def install(app: FastAPI) -> None:
    """Register both handlers. IntegrityError is a DBAPIError, and Starlette uses
    the handler of the nearest class in an exception's MRO, so an IntegrityError
    never reaches lock_timeout."""
    app.add_exception_handler(IntegrityError, integrity_error)
    app.add_exception_handler(DBAPIError, lock_timeout)
```

In `platform/backend/app/main.py`:
1. `from .api import auth, internal, public` becomes `from .api import auth, errors, internal, public`.
2. Right after the `app = FastAPI(…)` statement, before `app.add_middleware(`, add:

   ```python
   # Spec 2026-09-26 section 5.2: a race answers 409 and a lock timeout 503.
   errors.install(app)
   ```

In `platform/backend/app/api/v1/admin_misc.py`:
1. Delete the function `_unprocessable` (its `def` line down to its `return`).
2. Add `from ..errors import UNPROCESSABLE, unprocessable` right after the line
   `from ...services.session_engine import get_active_policy`.
3. In `_check_overnight_fee` and in `patch_fee_policy`, each `_unprocessable(` becomes
   `unprocessable(`.
4. In `fee_quote` and in `fee_quote_draft`, each
   `raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc` becomes
   `raise HTTPException(UNPROCESSABLE, str(exc)) from exc`.

- [ ] **Step 6: Check first**

In `platform/backend/app/api/deps.py`:
1. The module docstring becomes
   `"""Shared dependencies: the current user, role gates, the audit helper, and the node check."""`.
2. `from ..models import AuditLog, User` becomes `from ..models import AuditLog, Node, User`.
3. Add at the end of the file:

   ```python
   async def require_node(session: AsyncSession, node_id: str | None) -> None:
       """404 unless node_id is None or names a node: a zone or a slot may point
       only at a node that exists (spec 2026-09-26 section 5.1). Checked before the
       write, so the answer names what is missing rather than a constraint."""
       if node_id is not None and await session.get(Node, node_id) is None:
           raise HTTPException(status.HTTP_404_NOT_FOUND, f"Node {node_id} not found")
   ```

In `platform/backend/app/api/v1/zones.py`:
1. `from ..deps import CurrentUser, DbSession, RequireOperator, audit` becomes
   `from ..deps import CurrentUser, DbSession, RequireOperator, audit, require_node`.
2. In `create_zone`, add `    await require_node(session, body.node_id)` as the first line of the
   body, before `zone = Zone(**body.model_dump())`.
3. In `patch_zone`, add `    await require_node(session, changes.get("node_id"))` right after
   `changes = body.model_dump(exclude_unset=True)`.

In `platform/backend/app/api/v1/slots.py`:
1. Delete the import `from sqlalchemy.exc import IntegrityError`, and
   `from ..deps import CurrentUser, DbSession, RequireOperator, audit` becomes
   `from ..deps import CurrentUser, DbSession, RequireOperator, audit, require_node`.
2. Add right after `new_slot_fields`:

   ```python
   async def _refuse_a_taken_code(session: DbSession, code: str, slot_id: int | None = None) -> None:
       """409 when another slot already has this code (spec 2026-09-26 section 5.1)."""
       query = select(Slot.id).where(Slot.code == code)
       if slot_id is not None:
           query = query.where(Slot.id != slot_id)
       if (await session.execute(query)).first() is not None:
           raise HTTPException(status.HTTP_409_CONFLICT, f"Slot code '{code}' already exists")
   ```
3. In `create_slot`, replace everything from its docstring down to the end of the
   `except IntegrityError:` block (the `) from None` line) with:

   ```python
       """Adding slot 11 is this call plus a polygon - never a code change (NFR-10).

       The zone, the sonar node and the code are checked first, so each refusal
       names what is wrong (spec 2026-09-26 section 5.1); a change saved at the
       same moment is the error net's 409 (section 5.2).
       """
       zone = await session.get(Zone, body.zone_id)
       if zone is None:
           raise HTTPException(status.HTTP_404_NOT_FOUND, f"Zone {body.zone_id} not found")
       await require_node(session, body.sonar_node_id)
       await _refuse_a_taken_code(session, body.code)
       slot = Slot(**new_slot_fields(body, zone))
       session.add(slot)
       await session.flush()
   ```
4. In `patch_slot`, add right after `changes = body.model_dump(exclude_unset=True)`:

   ```python
       if changes.get("code") is not None:
           await _refuse_a_taken_code(session, changes["code"], slot_id)
       await require_node(session, changes.get("sonar_node_id"))
   ```

In `platform/backend/app/services/cards.py`:
1. Add `from datetime import UTC, datetime` as the first import, and
   `from sqlalchemy.dialects.postgresql import insert as pg_insert` right after
   `from sqlalchemy import select`.
2. Replace the whole of `registered_vehicle` with:

   ```python
   async def registered_vehicle(session: AsyncSession, registration: CardRegistration) -> Vehicle:
       """The vehicle a registration names, found by normalised plate or created.
       Its class and owner fields are set from the registration.

       The row is made with INSERT ... ON CONFLICT DO NOTHING and then read, so two
       registrations naming one new plate at the same moment end on the same row
       (spec 2026-09-26 section 5.1), where a read-then-insert raced them to a 500.
       """
       plate = normalise_plate(registration.plate)
       if not is_valid_plate(plate):
           raise CardRuleError(422, f"{registration.plate} is not a valid Vietnamese plate.")
       now = datetime.now(UTC)
       await session.execute(
           pg_insert(Vehicle.__table__)
           .values(plate_norm=plate, plate_text=format_plate(plate), first_seen=now, last_seen=now)
           .on_conflict_do_nothing(index_elements=["plate_norm"])
       )
       vehicle = (
           await session.execute(select(Vehicle).where(Vehicle.plate_norm == plate))
       ).scalars().one()
       vehicle.vehicle_class = registration.vehicle_class
       vehicle.owner_name = registration.owner_name
       vehicle.owner_ref = registration.owner_ref
       return vehicle
   ```

   `visit_count` and `inconsistent` take their server defaults.

Run `RUFF check --no-cache --fix` on each Python file this task touched.

- [ ] **Step 7: Watch them pass**

Run: `CHECK --only lint,backend-tests,db`
Expected: all three pass. `backend-tests`: `529 passed, 38 skipped`, and the base's three
deprecation warnings are gone; report any warning that remains. `db`: `38 passed`, the `cards`
scenario included.

- [ ] **Step 8: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/session-rules-2c3 add platform/backend/app/api/errors.py platform/backend/app/main.py platform/backend/app/api/deps.py platform/backend/app/api/v1/zones.py platform/backend/app/api/v1/slots.py platform/backend/app/services/cards.py platform/backend/app/api/v1/admin_misc.py platform/backend/tests/test_api_errors.py platform/backend/tests/test_db_api_errors.py platform/backend/tests/test_db_races.py
git -C D:/SmartParkingLot/.claude/worktrees/session-rules-2c3 commit -m "fix: routes answer a bad reference 404 and a race 409, never a 500" -m "Spec 2026-09-26 section 5. Zones and slots check their node, zone and code first; a registration's vehicle is an INSERT ... ON CONFLICT DO NOTHING. app/api/errors.py catches what still slips through: a unique or foreign-key violation answers 409 and a lock timeout 503, anything else stays a 500. UNPROCESSABLE = 422 replaces Starlette's deprecated name." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 7: A partial fee-policy PATCH (D5)

Spec §3.3 and §5.3 (the `loc` contract).

**Files:**
- Modify: `platform/shared/sp_schemas/sp_schemas/api.py` (`FeePolicyIn`'s docstring; a new
  `FeePolicyPatch`)
- Modify: `platform/shared/sp_schemas/tests/test_api_models.py`
- Modify: `platform/backend/app/api/v1/admin_misc.py` (`patch_fee_policy`)
- Modify: `platform/backend/tests/db_scenarios/fee_policies.py` (the PATCH bodies)
- Modify: `platform/frontend/src/types/api.d.ts` (regenerated)
- Create: `platform/backend/tests/test_db_fee_policy_api.py`

**Interfaces:**
- Consumes: `unprocessable` (Task 6); `api`, `auth_headers` (Task 2).
- Produces: `sp_schemas.api.FeePolicyPatch`, with exactly `FeePolicyIn`'s fields, each optional.

- [ ] **Step 1: Write the failing tests**

In `platform/shared/sp_schemas/tests/test_api_models.py`, add at the end:

```python
# ---------------------------------------------------------------------------
# Plan 2c-3 (spec 2026-09-26 section 3.3)
# ---------------------------------------------------------------------------
def test_the_patch_model_has_exactly_the_create_models_fields():
    assert list(api.FeePolicyPatch.model_fields) == list(api.FeePolicyIn.model_fields)


def test_an_empty_patch_is_valid():
    assert api.FeePolicyPatch().model_dump(exclude_unset=True) == {}


def test_a_partial_flat_patch_is_valid_on_its_own():
    """Only the merged policy has to be a complete flat policy."""
    patch = api.FeePolicyPatch(mode=FeeMode.FLAT)
    assert patch.model_dump(exclude_unset=True) == {"mode": FeeMode.FLAT}


@pytest.mark.parametrize(
    ("field", "value"),
    [("name", ""), ("flat_fee", -1), ("overtime_block_minutes", 0), ("currency", "VN")],
)
def test_a_patch_keeps_the_per_field_limits(field, value):
    with pytest.raises(ValidationError, match=field):
        api.FeePolicyPatch(**{field: value})
```

Create `platform/backend/tests/test_db_fee_policy_api.py`:

```python
"""PATCH /api/v1/settings/fee_policy/{id} with a partial body - spec 2026-09-26
section 3.3 (decision D5): the fields sent are merged onto the saved policy,
and the whole is validated."""

import pytest
from sp_schemas import UserRole

from .db_helpers import api, auth_headers

pytestmark = pytest.mark.db

MOTORBIKE_FLAT = {
    "name": "Motorbike", "vehicle_class": "motorbike", "mode": "flat", "flat_fee": 2000,
    "night_flat_fee": 3000, "night_from": "18:00:00", "curfew_at": "21:00:00",
    "overtime_block_fee": 10000, "overnight_fee": 50000,
}


async def created_policy(client, headers: dict[str, str]) -> int:
    response = await client.post(
        "/api/v1/settings/fee_policy", json=MOTORBIKE_FLAT, headers=headers
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def test_a_partial_patch_keeps_the_saved_fields(fresh_db, events):
    headers = await auth_headers(UserRole.ADMIN)
    async with api() as client:
        policy_id = await created_policy(client, headers)
        response = await client.patch(
            f"/api/v1/settings/fee_policy/{policy_id}", json={"is_active": False},
            headers=headers,
        )

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["name"], body["mode"], body["flat_fee"], body["overnight_fee"]) == (
        "Motorbike", "flat", 2000, 50000,
    )
    assert body["is_active"] is False


async def test_a_patch_that_leaves_the_policy_invalid_answers_422_at_the_field(
    fresh_db, events
):
    headers = await auth_headers(UserRole.ADMIN)
    async with api() as client:
        policy_id = await created_policy(client, headers)
        url = f"/api/v1/settings/fee_policy/{policy_id}"
        no_night_from = await client.patch(url, json={"night_from": None}, headers=headers)
        no_name = await client.patch(url, json={"name": None}, headers=headers)

    assert no_night_from.status_code == 422, no_night_from.text
    [error] = no_night_from.json()["detail"]
    assert error["loc"] == ["body"]
    assert error["msg"].split("Value error, ")[-1].startswith("night_from: ")
    assert no_name.status_code == 422, no_name.text
    assert [error["loc"] for error in no_name.json()["detail"]] == [["body", "name"]]
```

- [ ] **Step 2: Watch them fail**

Run: `CHECK --only schemas-tests,db`
Expected:
- `schemas-tests`: `7 failed, 98 passed`, because there is no `FeePolicyPatch`.
- `db`: `2 failed, 38 passed`. The body is still `FeePolicyIn`, so a PATCH without `name` is a 422
  before any merge.

- [ ] **Step 3: The patch model and the route**

In `platform/shared/sp_schemas/sp_schemas/api.py`:
1. `FeePolicyIn`'s docstring becomes:

   ```python
       """Create a fee policy (spec 2026-09-17 section 4.5); also the whole a PATCH
       must make.

       A PATCH body is a FeePolicyPatch: the route merges the fields it sends onto
       the saved policy and validates the result as this model. An error the
       validator below raises is model-level: its loc is ["body"], and its message
       starts with the field it is about, which is how the settings page places it
       (spec 2026-09-26 section 5.3).
       """
   ```
2. Add right after `FeePolicyIn` (before `class FeeQuote`):

   ```python
   class FeePolicyPatch(APIModel):
       """PATCH /api/v1/settings/fee_policy/{id} (spec 2026-09-26 section 3.3).

       Every FeePolicyIn field, each optional and with the same limits, and no
       model validator: the route merges the fields a request sends onto the saved
       policy and validates the result as a whole FeePolicyIn (spec 2026-09-17
       section 4.5), so a partial body is judged by the policy it makes. A field
       sent as null clears a nullable field; for one that cannot be null, the
       merged validation answers 422 at ["body", "<field>"].
       """

       name: str | None = Field(default=None, min_length=1, max_length=64)
       vehicle_class: VehicleClass | None = None
       mode: FeeMode | None = None
       flat_fee: int | None = Field(default=None, ge=0)
       night_flat_fee: int | None = Field(default=None, ge=0)
       night_from: time | None = None
       night_basis: NightBasis | None = None
       curfew_at: time | None = None
       overtime_block_minutes: int | None = Field(default=None, ge=1, le=1440)
       overtime_block_fee: int | None = Field(default=None, ge=0)
       overnight_fee: int | None = Field(default=None, ge=0)
       free_minutes: int | None = Field(default=None, ge=0, le=1440)
       first_block_minutes: int | None = Field(default=None, ge=1, le=1440)
       first_block_fee: int | None = Field(default=None, ge=0)
       additional_block_minutes: int | None = Field(default=None, ge=1, le=1440)
       additional_block_fee: int | None = Field(default=None, ge=0)
       daily_cap: int | None = Field(default=None, ge=0)
       currency: str | None = Field(default=None, min_length=3, max_length=3)
       is_active: bool | None = None
   ```

In `platform/backend/app/api/v1/admin_misc.py`:
1. In the `sp_schemas.api` import list, add `FeePolicyPatch,` after `FeePolicyOut,`.
2. In `patch_fee_policy` only (not `create_fee_policy`), `body: FeePolicyIn,` becomes
   `body: FeePolicyPatch,`, and its docstring becomes:

   ```python
       """Fields the body leaves out keep their saved values, and the merged policy
       is validated whole as a FeePolicyIn (spec 2026-09-17 section 4.5). The body
       is a FeePolicyPatch, every field optional (spec 2026-09-26 section 3.3), so
       a partial body is judged by the policy it makes. An older client that sends
       only the block fields still cannot turn a flat policy back into a block one."""
   ```

   The rest of the route stays as it is.

In `platform/backend/tests/db_scenarios/fee_policies.py`:
1. `from sp_schemas.api import FeePolicyIn, FeeQuoteDraft` becomes
   `from sp_schemas.api import FeePolicyIn, FeePolicyPatch, FeeQuoteDraft`.
2. The four PATCH bodies become:
   - `FeePolicyIn(name="Moto 1", is_active=True)` → `FeePolicyPatch(is_active=True)`. In the
     comment above it, `The body carries only name and is_active; the flat fields survive the merge.`
     becomes `The body carries only is_active; the name and the flat fields survive the merge.`
   - `FeePolicyIn(name="Moto 2 as car", vehicle_class=VehicleClass.CAR, is_active=True)` →
     `FeePolicyPatch(name="Moto 2 as car", vehicle_class=VehicleClass.CAR, is_active=True)`
   - `FeePolicyIn(name="Moto 1", overnight_fee=20_000)` → `FeePolicyPatch(overnight_fee=20_000)`
   - `FeePolicyIn(name="Moto 1", night_from=None)` → `FeePolicyPatch(night_from=None)`

   The `create_fee_policy` calls keep `FeePolicyIn`.

- [ ] **Step 4: Regenerate `api.d.ts`**

This is the same `sort_keys=True` document CI builds, fed to the committed openapi-typescript:

```bash
(cd D:/SmartParkingLot/.claude/worktrees/session-rules-2c3/platform/backend && PYTHONPATH=D:/SmartParkingLot/.claude/worktrees/session-rules-2c3/platform/shared/sp_schemas JWT_SECRET=ci-only-secret-value-at-least-32-characters-long POSTGRES_PASSWORD=ci MEDIA_DIR=D:/SmartParkingLot/.claude/worktrees/session-rules-2c3/.superpowers/sdd/2026-09-26-session-rules-and-concurrency-2c3/harness/media D:/SmartParkingLot/platform/.venv/Scripts/python.exe -B D:/SmartParkingLot/.claude/worktrees/session-rules-2c3/.superpowers/sdd/2026-09-26-session-rules-and-concurrency-2c3/harness/emit_openapi.py)
(cd D:/SmartParkingLot/.claude/worktrees/session-rules-2c3/platform/frontend && node_modules/.bin/openapi-typescript ../backend/openapi.json -o src/types/api.d.ts)
rm D:/SmartParkingLot/.claude/worktrees/session-rules-2c3/platform/backend/openapi.json
```

Expected: `git -C D:/SmartParkingLot/.claude/worktrees/session-rules-2c3 diff --stat -- platform/frontend`
lists only `src/types/api.d.ts`. Its diff adds a `FeePolicyPatch` schema, and the PATCH operation's
request body now refers to it.

- [ ] **Step 5: Watch them pass**

Run: `CHECK --only lint,schemas-tests,backend-tests,contract,frontend,db`
Expected: all six pass. `schemas-tests`: `105 passed`. `backend-tests`: `529 passed, 40 skipped`.
`contract`: `api.d.ts: matches`. `frontend`: `tsc` is clean, and the node tests pass. `db`:
`40 passed`, `test_scenario[fee_policies]` included.

- [ ] **Step 6: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/session-rules-2c3 add platform/shared/sp_schemas/sp_schemas/api.py platform/shared/sp_schemas/tests/test_api_models.py platform/backend/app/api/v1/admin_misc.py platform/backend/tests/db_scenarios/fee_policies.py platform/backend/tests/test_db_fee_policy_api.py platform/frontend/src/types/api.d.ts
git -C D:/SmartParkingLot/.claude/worktrees/session-rules-2c3 commit -m "feat: a fee-policy PATCH may send any subset of the fields" -m "Spec 2026-09-26 section 3.3 (decision D5). The PATCH body is the new FeePolicyPatch: every FeePolicyIn field, optional, with the same limits and no mode validator. The route merges it onto the saved policy and validates the whole, as spec 2026-09-17 section 4.5 always said. api.d.ts is regenerated." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 8: The seed leaves every operator change alone (D6)

Spec §6.1.

**Files:**
- Modify: `platform/backend/scripts/seed.py` (`seed_fleet`, a new `_operator_change`)
- Modify: `platform/backend/tests/test_db_seed.py`

**Interfaces:**
- Consumes: `_operator_bound_tag` (2c-1), unchanged.
- Produces: `seed_fleet` prints `fleet: <plate> left as is: its fleet tag <uid> is now <what>` for
  checks 2 and 3 of spec §6.1, and the D4 line for check 1.

- [ ] **Step 1: Write the failing tests**

In `platform/backend/tests/test_db_seed.py`, `from sp_schemas import CardKind` becomes
`from sp_schemas import CardKind, VehicleClass`. Then add at the end of the file:

```python
def fleet_vehicle(db: Session, member) -> Vehicle:
    query = select(Vehicle).where(Vehicle.plate_norm == member.plate_norm)
    return db.execute(query).scalars().one()


def registered_to(db: Session, vehicle_id: int) -> list[str]:
    query = select(Card.uid).where(
        Card.kind == CardKind.REGISTERED, Card.vehicle_id == vehicle_id
    )
    return list(db.execute(query).scalars())


async def test_a_rerun_leaves_two_swapped_fleet_tags_swapped(
    fresh_db, no_history, database, capsys
):
    """Each fleet vehicle now carries the other's tag. Check 1 of spec
    2026-09-26 section 6.1 meets both and prints the D4 line for each. This
    passes before plan 2c-3's seed change too: D4 already covered it."""
    first, second = demo_fleet.FLEET[0], demo_fleet.FLEET[1]
    assert seed.main([]) == 0
    with Session(database) as db:
        first_vehicle, second_vehicle = fleet_vehicle(db, first), fleet_vehicle(db, second)
        first_tag, second_tag = db.get(Card, first.tag_uid), db.get(Card, second.tag_uid)
        for tag in (first_tag, second_tag):
            tag.kind, tag.vehicle_id = CardKind.GUEST, None
        db.flush()
        first_tag.kind, first_tag.vehicle_id = CardKind.REGISTERED, second_vehicle.id
        second_tag.kind, second_tag.vehicle_id = CardKind.REGISTERED, first_vehicle.id
        db.commit()
        first_vehicle_id, second_vehicle_id = first_vehicle.id, second_vehicle.id
    capsys.readouterr()

    assert seed.main([]) == 0

    printed = capsys.readouterr().out
    for member, other in ((first, second), (second, first)):
        assert (
            f"fleet: {format_plate(member.plate_norm)} keeps its operator-bound tag "
            f"{other.tag_uid}; fleet tag {member.tag_uid} not bound"
        ) in printed
    with Session(database) as db:
        assert registered_to(db, first_vehicle_id) == [second.tag_uid]
        assert registered_to(db, second_vehicle_id) == [first.tag_uid]


async def test_a_rerun_leaves_a_fleet_tag_turned_guest_and_its_vehicle_alone(
    fresh_db, no_history, database, capsys
):
    """An operator unregistered the fleet tag, which clears the vehicle's owner,
    and gave the vehicle the other class. A re-run used to register the tag
    again and rewrite the owner and the class."""
    member = demo_fleet.FLEET[0]
    other_class = next(each for each in VehicleClass if each is not member.vehicle_class)
    assert seed.main([]) == 0
    with Session(database) as db:
        vehicle = fleet_vehicle(db, member)
        tag = db.get(Card, member.tag_uid)
        tag.kind, tag.vehicle_id = CardKind.GUEST, None
        vehicle.owner_name = vehicle.owner_ref = None
        vehicle.vehicle_class = other_class
        db.commit()
        vehicle_id = vehicle.id
    capsys.readouterr()

    assert seed.main([]) == 0

    printed = capsys.readouterr().out
    assert (
        f"fleet: {format_plate(member.plate_norm)} left as is: its fleet tag "
        f"{member.tag_uid} is now a guest card"
    ) in printed
    with Session(database) as db:
        tag = db.get(Card, member.tag_uid)
        assert (tag.kind, tag.vehicle_id) == (CardKind.GUEST, None)
        vehicle = db.get(Vehicle, vehicle_id)
        assert (vehicle.owner_name, vehicle.owner_ref, vehicle.vehicle_class) == (
            None, None, other_class,
        )


async def test_a_rerun_leaves_a_fleet_tag_moved_to_another_vehicle_where_it_is(
    fresh_db, no_history, database, capsys
):
    """An operator unregistered the second fleet vehicle's tag, then moved the
    first fleet tag onto that vehicle. A re-run used to move the tag back and
    register the second vehicle's own tag again."""
    first, second = demo_fleet.FLEET[0], demo_fleet.FLEET[1]
    assert seed.main([]) == 0
    with Session(database) as db:
        first_vehicle, second_vehicle = fleet_vehicle(db, first), fleet_vehicle(db, second)
        first_tag, second_tag = db.get(Card, first.tag_uid), db.get(Card, second.tag_uid)
        second_tag.kind, second_tag.vehicle_id = CardKind.GUEST, None
        db.flush()
        first_tag.vehicle_id = second_vehicle.id
        db.commit()
        first_vehicle_id, second_vehicle_id = first_vehicle.id, second_vehicle.id
    capsys.readouterr()

    assert seed.main([]) == 0

    printed = capsys.readouterr().out
    assert (
        f"fleet: {format_plate(first.plate_norm)} left as is: its fleet tag {first.tag_uid} "
        f"is now bound to {format_plate(second.plate_norm)}"
    ) in printed
    assert (
        f"fleet: {format_plate(second.plate_norm)} keeps its operator-bound tag "
        f"{first.tag_uid}; fleet tag {second.tag_uid} not bound"
    ) in printed
    with Session(database) as db:
        assert registered_to(db, first_vehicle_id) == []
        assert registered_to(db, second_vehicle_id) == [first.tag_uid]
        second_tag = db.get(Card, second.tag_uid)
        assert (second_tag.kind, second_tag.vehicle_id) == (CardKind.GUEST, None)
```

- [ ] **Step 2: Watch them fail**

Run: `CHECK --only db`
Expected: `2 failed, 41 passed`. The turned-guest and moved-tag tests fail: the re-run restores
the fleet as the seed defines it. The swapped-tags test passes already (its docstring says why).

- [ ] **Step 3: The seed**

In `platform/backend/scripts/seed.py`, replace the whole of `seed_fleet` with the code below, and
add `_operator_change` right after `_operator_bound_tag`, which stays as it is:

```python
def seed_fleet(session: Session) -> None:
    """The registered demo fleet and its tags (spec 2026-09-17 section 7). The
    mock drives the same vehicles (scripts.demo_fleet). Idempotent: an existing
    vehicle or card is updated in place.

    A seed never overrides an operator's data (decision D4, spec 2026-09-24
    section 6.4, extended by spec 2026-09-26 section 6.1). Each fleet member is
    checked in order:
      1. its vehicle has a registered tag other than the fleet tag: both stay
         as the operator left them, and the fleet tag stays unbound
      2. its fleet tag is a guest card, or
      3. registered to another vehicle, or to none: the tag and the fleet
         vehicle, whose class and owner may be the operator's too, are left
         alone
      4. otherwise - the tag does not exist yet, or is still registered to its
         own vehicle - both are created or updated
    Checks 1 to 3 print one line each. --reset empties cards first, so it
    rebuilds everything.
    """
    now = datetime.now(UTC)
    bound = 0
    for member in demo_fleet.FLEET:
        plate = format_plate(member.plate_norm)
        vehicle = session.execute(
            select(Vehicle).where(Vehicle.plate_norm == member.plate_norm)
        ).scalars().first()
        operator_tag = _operator_bound_tag(session, vehicle, member.tag_uid)
        if operator_tag is not None:
            print(
                f"fleet: {plate} keeps its operator-bound tag {operator_tag}; "
                f"fleet tag {member.tag_uid} not bound"
            )
            continue
        card = session.get(Card, member.tag_uid)
        changed = _operator_change(session, card, vehicle)
        if changed is not None:
            print(f"fleet: {plate} left as is: its fleet tag {member.tag_uid} is now {changed}")
            continue
        if vehicle is None:
            vehicle = Vehicle(
                plate_norm=member.plate_norm, first_seen=now, last_seen=now, visit_count=0
            )
            session.add(vehicle)
        vehicle.plate_text = plate
        vehicle.vehicle_class = member.vehicle_class
        vehicle.vehicle_type = member.vehicle_type
        vehicle.color_name = member.color_name
        vehicle.color_hex = demo_fleet.COLOR_HEX[member.color_name]
        vehicle.owner_name = member.owner_name
        vehicle.owner_ref = member.owner_ref
        session.flush()
        if card is None:
            card = Card(uid=member.tag_uid)
            session.add(card)
        card.label = f"Tag · {member.owner_name}"
        card.kind = CardKind.REGISTERED
        card.vehicle_id = vehicle.id
        bound += 1
    session.flush()
    print(f"fleet: {bound} registered vehicles and tags")
```

```python
def _operator_change(session: Session, card: Card | None, vehicle: Vehicle | None) -> str | None:
    """What an operator has made of an existing fleet tag, or None when there is
    no tag yet, or it is still registered to its own fleet vehicle."""
    if card is None:
        return None
    if card.kind is not CardKind.REGISTERED:
        return "a guest card"
    if vehicle is not None and card.vehicle_id == vehicle.id:
        return None
    if card.vehicle_id is None:
        return "bound to no vehicle"
    other = session.get(Vehicle, card.vehicle_id)
    return f"bound to {format_plate(other.plate_norm)}"
```

- [ ] **Step 4: Watch them pass**

Run: `CHECK --only lint,backend-tests,db`
Expected: all three pass. `db`: `43 passed`, `test_scenario[seed]` and the 2c-1 D4 test included.
`backend-tests`: `529 passed, 43 skipped`, `test_seed_cli.py` included.

- [ ] **Step 5: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/session-rules-2c3 add platform/backend/scripts/seed.py platform/backend/tests/test_db_seed.py
git -C D:/SmartParkingLot/.claude/worktrees/session-rules-2c3 commit -m "fix: a seed re-run leaves a fleet tag an operator changed, and its vehicle, alone" -m "Spec 2026-09-26 section 6.1 (decision D6) extends 2c-1's D4. A fleet tag an operator turned back into a guest card, or bound to another vehicle, is no longer re-registered to its fleet vehicle, and that vehicle's owner and class are no longer rewritten; the seed prints one line for each. The D4 check comes first, so its line and test stand." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 9: The mock stops at once, and retries its reset only while the backend is unreachable

Spec §4.5.

**Files:**
- Modify: `platform/sim/mock_publisher.py` (a `contextlib` import; `stopped_within`,
  `until_stopped` and `install_signal_handlers`; `wait_until_seeded`, `retire_previous_run` and
  `main`)
- Modify: `platform/backend/tests/test_mock_reset.py`

**Interfaces:**
- Produces:
  - `stopped_within(stop: asyncio.Event, seconds: float) -> bool`
  - `until_stopped(awaitable, stop: asyncio.Event)`: the result, or `None` if stop comes first
  - `install_signal_handlers(stop: asyncio.Event) -> None`
  - `wait_until_seeded(topology, stop, transport=None) -> bool`
  - `retire_previous_run(token=None, transport=None, stop=None) -> None`

- [ ] **Step 1: Write the failing tests**

In `platform/backend/tests/test_mock_reset.py`:
1. The module docstring's first line,
   `"""The mock's startup reset - spec 2026-09-18 section 4.`, becomes
   `"""The mock's startup reset - spec 2026-09-18 section 4, and spec 2026-09-26 section 4.5.`
   Re-wrap that paragraph if the line is now over 100 columns.
2. Add `from types import SimpleNamespace` after `from pathlib import Path`.
3. Replace the whole of `test_a_connection_error_is_retried` with:

   ```python
   @pytest.mark.parametrize(
       "unreachable",
       [httpx.ConnectError("connection refused"), httpx.ConnectTimeout("connect timed out")],
       ids=["refused", "timed out"],
   )
   def test_a_backend_that_cannot_be_reached_is_retried(monkeypatch, unreachable):
       """The request never reached the backend, so repeating it is safe."""
       monkeypatch.setattr(mock, "SEED_CHECK_S", 0.0)
       backend = Backend(
           unreachable, httpx.Response(200, json={"closed": 0, "abandoned": 0, "failed": 0})
       )
       retire(backend)
       assert len(backend.requests) == 2


   @pytest.mark.parametrize(
       "failure",
       [httpx.ReadTimeout("no reply"), httpx.RemoteProtocolError("server disconnected")],
       ids=["read timeout", "disconnected"],
   )
   def test_a_request_the_backend_may_have_run_is_not_repeated(monkeypatch, caplog, failure):
       """Spec 2026-09-26 section 4.5: repeating it would pile a second reset onto
       a backend that is already slow."""
       monkeypatch.setattr(mock, "SEED_CHECK_S", 0.0)
       backend = Backend(
           failure, httpx.Response(200, json={"closed": 0, "abandoned": 0, "failed": 0})
       )
       with caplog.at_level(logging.INFO, logger="mock"):
           retire(backend)  # returns: the mock starts
       assert len(backend.requests) == 1
       [error] = messages(caplog, logging.ERROR)
       assert error.endswith("left to the backend's hourly sweep")


   def test_stop_ends_the_seed_check_at_once():
       """The backend is down and the next check is SEED_CHECK_S away; a SIGTERM
       must not wait for it."""

       async def scenario() -> tuple[bool, float]:
           stop = asyncio.Event()
           loop = asyncio.get_running_loop()
           backend = Backend(*[httpx.ConnectError("connection refused")] * 5)
           loop.call_later(0.2, stop.set)
           started = loop.time()
           seeded = await mock.wait_until_seeded(
               SimpleNamespace(bays=[]), stop, transport=httpx.MockTransport(backend)
           )
           return seeded, loop.time() - started

       seeded, elapsed = asyncio.run(scenario())
       assert seeded is False and elapsed < 2.0


   def test_stop_ends_a_reset_request_in_flight():
       async def scenario() -> float:
           stop = asyncio.Event()
           loop = asyncio.get_running_loop()

           async def slow_backend(request: httpx.Request) -> httpx.Response:
               await asyncio.sleep(5)
               return httpx.Response(200, json={"closed": 0, "abandoned": 0, "failed": 0})

           loop.call_later(0.2, stop.set)
           started = loop.time()
           await mock.retire_previous_run(
               token=TOKEN, transport=httpx.MockTransport(slow_backend), stop=stop
           )
           return loop.time() - started

       assert asyncio.run(scenario()) < 2.0


   def test_stop_ends_the_wait_before_a_retry_at_once():
       async def scenario() -> tuple[float, int]:
           stop = asyncio.Event()
           loop = asyncio.get_running_loop()
           backend = Backend(httpx.ConnectError("connection refused"))
           loop.call_later(0.2, stop.set)
           started = loop.time()
           await mock.retire_previous_run(
               token=TOKEN, transport=httpx.MockTransport(backend), stop=stop
           )
           return loop.time() - started, len(backend.requests)

       elapsed, requests = asyncio.run(scenario())
       assert elapsed < 2.0 and requests == 1
   ```
4. In `test_main_resets_once_after_the_seed_check_and_before_the_broker`, the two fakes become:

   ```python
       async def seeded(topology, stop):
           calls.append("seeded")
           return True

       async def retired(stop=None):
           calls.append("retired")
   ```
5. Add at the end of the file:

   ```python
   def test_main_installs_the_signal_handlers_before_it_waits(monkeypatch):
       """Spec 2026-09-26 section 4.5: a SIGTERM during the seed check must reach
       the stop event, not Python's default handler."""
       calls: list[str] = []

       async def seeded(topology, stop):
           calls.append("seeded")
           return False  # stopped while waiting

       monkeypatch.setattr(mock, "install_signal_handlers", lambda stop: calls.append("signals"))
       monkeypatch.setattr(mock, "wait_until_seeded", seeded)
       assert asyncio.run(mock.main()) == 0
       assert calls == ["signals", "seeded"]


   def test_a_stop_during_the_reset_ends_the_mock_before_it_connects(monkeypatch):
       async def seeded(topology, stop):
           return True

       async def retired(stop=None):
           stop.set()  # a SIGTERM while the reset runs

       class NoClient:
           def __init__(self, **kwargs) -> None:
               raise AssertionError("connected after stop")

       monkeypatch.setattr(mock, "wait_until_seeded", seeded)
       monkeypatch.setattr(mock, "retire_previous_run", retired)
       monkeypatch.setattr(mock.aiomqtt, "Client", NoClient)
       assert asyncio.run(mock.main()) == 0


   def test_stop_ends_the_wait_before_a_reconnect_at_once(monkeypatch):
       async def seeded(topology, stop):
           return True

       async def retired(stop=None):
           asyncio.get_running_loop().call_later(0.2, stop.set)

       class DownBroker:
           def __init__(self, **kwargs) -> None:
               pass

           async def __aenter__(self):
               raise mock.aiomqtt.MqttError("broker down")

           async def __aexit__(self, *exc_info) -> bool:
               return False

       monkeypatch.setattr(mock, "wait_until_seeded", seeded)
       monkeypatch.setattr(mock, "retire_previous_run", retired)
       monkeypatch.setattr(mock.aiomqtt, "Client", DownBroker)

       async def scenario() -> float:
           loop = asyncio.get_running_loop()
           started = loop.time()
           assert await mock.main() == 0
           return loop.time() - started

       assert asyncio.run(scenario()) < 2.0
   ```

- [ ] **Step 2: Watch them fail**

Run: `CHECK --only backend-tests`
Expected: `9 failed, 529 passed, 43 skipped`.
- The two connect-error cases pass already.
- The two not-repeated cases fail: a read timeout and a dropped connection are retried today.
- The three stop tests and all four `main` tests fail with a `TypeError` (the new `stop` and
  `transport` parameters) or an `AttributeError` (`install_signal_handlers`).

- [ ] **Step 3: The mock**

In `platform/sim/mock_publisher.py`:

1. Add `import contextlib` after `import asyncio`.
2. Add these three functions right before `async def wait_until_seeded`:

   ```python
   async def stopped_within(stop: asyncio.Event, seconds: float) -> bool:
       """Wait up to `seconds`, ending early when stop is set; True when it was."""
       try:
           await asyncio.wait_for(stop.wait(), timeout=seconds)
       except TimeoutError:
           return False
       return True


   async def until_stopped(awaitable, stop: asyncio.Event):
       """The awaitable's result, or None when stop is set first, which cancels it.
       Spec 2026-09-26 section 4.5: nothing at startup may keep a SIGTERM waiting
       for Docker's SIGKILL."""
       task = asyncio.ensure_future(awaitable)
       stopper = asyncio.create_task(stop.wait(), name="stop")
       try:
           await asyncio.wait([task, stopper], return_when=asyncio.FIRST_COMPLETED)
       finally:
           stopper.cancel()
       if task.done():
           return task.result()
       task.cancel()
       with contextlib.suppress(asyncio.CancelledError):
           await task
       return None


   def install_signal_handlers(stop: asyncio.Event) -> None:
       """SIGINT and SIGTERM set stop. Installed before anything that waits (spec
       2026-09-26 section 4.5)."""
       loop = asyncio.get_running_loop()
       for sig in (signal.SIGINT, signal.SIGTERM):
           try:
               loop.add_signal_handler(sig, stop.set)
           except NotImplementedError:
               pass  # Windows
   ```
3. Replace the whole of `wait_until_seeded` with:

   ```python
   async def wait_until_seeded(
       topology: Topology,
       stop: asyncio.Event,
       transport: httpx.AsyncBaseTransport | None = None,
   ) -> bool:
       """Refuse to publish for bays the database does not know. The database is
       seeded from the same lot_geometry, so a missing bay means it was not seeded.
       Extra slots are fine: one an operator added in the dashboard (NFR-10) is
       simply not simulated. True once the lot plan has every simulated bay; False
       when stop is set first."""
       expected = {bay.code for bay in topology.bays}
       async with httpx.AsyncClient(timeout=5.0, transport=transport) as client:
           while not stop.is_set():
               try:
                   request = client.get(f"{API_URL}/api/public/lot-plan")
                   response = await until_stopped(request, stop)
                   if response is None:
                       return False
                   response.raise_for_status()
                   missing = expected - {slot["code"] for slot in response.json().get("slots", [])}
                   if not missing:
                       log.info("lot plan has all %d simulated bays", len(expected))
                       return True
                   # A plain seed converges the lot in place. --reset would also
                   # wipe sessions and cards, which a missing bay never calls for.
                   log.error(
                       "the database is not seeded with the current lot (%d of %d bays missing); "
                       "run: docker compose exec backend python -m scripts.seed",
                       len(missing), len(expected),
                   )
               except Exception as exc:  # the backend may still be starting
                   log.info("waiting for backend (%s)", exc)
               if await stopped_within(stop, SEED_CHECK_S):
                   return False
       return False
   ```
4. Replace the whole of `retire_previous_run` with:

   ```python
   async def retire_previous_run(
       token: str | None = None,
       transport: httpx.AsyncBaseTransport | None = None,
       stop: asyncio.Event | None = None,
   ) -> None:
       """Retire the sessions the previous mock process left open - spec 2026-09-18
       section 4, with the retry rule of spec 2026-09-26 section 4.5.

       Journeys live in memory, so a new process starts on an empty lot and hands
       out guest cards from SIMG0001 again; their old OPEN sessions would refuse
       every one as DUPLICATE_CARD. Called once, before the first broker
       connection: no journey of this run exists yet, and a reconnect never
       repeats it. Retried only while the backend cannot be reached - a connect
       error or timeout means the request never arrived - and never after a
       request the backend may have run, so a slow backend gets no second reset
       piled on. Nothing here stops the mock from starting: a failed reset leaves
       those sessions to the backend's hourly sweep, as before.
       """
       token = SIM_CONTROL_TOKEN if token is None else token
       stop = asyncio.Event() if stop is None else stop
       left_to_sweep = "the previous run's sessions are left to the backend's hourly sweep"
       if not token:
           log.warning("no SIM_CONTROL_TOKEN: %s", left_to_sweep)
           return
       async with httpx.AsyncClient(timeout=RESET_TIMEOUT_S, transport=transport) as client:
           while True:
               request = client.post(
                   f"{API_URL}/api/internal/sim/reset",
                   headers={"Authorization": f"Bearer {token}"},
               )
               try:
                   response = await until_stopped(request, stop)
               except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                   # The request never reached the backend, so repeating it is safe.
                   log.info("waiting for backend to retire the previous run's sessions (%s)", exc)
                   if await stopped_within(stop, SEED_CHECK_S):
                       return
                   continue
               except Exception as exc:  # the backend may have run it: never repeated
                   log.error(
                       "retiring the previous run's sessions failed (%r): %s", exc, left_to_sweep
                   )
                   return
               if response is None:  # stopped while waiting for the reply
                   return
               break
       if response.status_code == 401:
           log.error("SIM_CONTROL_TOKEN does not match the backend's: %s", left_to_sweep)
       elif response.status_code == 404:
           log.error(
               "the backend has no SIM_CONTROL_TOKEN, or predates /api/internal/sim/reset: %s",
               left_to_sweep,
           )
       elif response.status_code != 200:
           log.error(
               "retiring the previous run's sessions failed with HTTP %d: %s",
               response.status_code, left_to_sweep,
           )
       else:
           try:
               counts = response.json()
               closed, abandoned, failed = counts["closed"], counts["abandoned"], counts["failed"]
           except (ValueError, KeyError, TypeError):
               log.error("unreadable reply from the session reset: %s", left_to_sweep)
               return
           if failed:
               log.warning(
                   "retired the previous run's sessions: %d closed, %d abandoned, %d failed "
                   "(the backend's hourly sweep retries those)",
                   closed, abandoned, failed,
               )
           else:
               log.info(
                   "retired the previous run's sessions: %d closed, %d abandoned", closed, abandoned
               )
   ```

   Everything from `if response.status_code == 401:` down is today's code, unchanged.
5. In `main`, replace the lines from `topology = build_topology(load_nodes())` down to the blank line
   before `while not stop.is_set():` (the seed check, the reset, and the signal-handler loop) with:

   ```python
       # Signal handlers first (spec 2026-09-26 section 4.5): a SIGTERM during the
       # seed check or the reset used to wait out Docker's grace period.
       stop = asyncio.Event()
       install_signal_handlers(stop)
       topology = build_topology(load_nodes())
       if await wait_until_seeded(topology, stop):
           # Once per process, before the first connection: never on a reconnect.
           await retire_previous_run(stop=stop)

   ```

   Then, at the end of the loop, `await asyncio.sleep(RECONNECT_S)` becomes
   `await stopped_within(stop, RECONNECT_S)`.

- [ ] **Step 4: Watch them pass**

Run: `CHECK --only lint,backend-tests`
Expected: both pass; `lint` covers `platform/sim` under its own `ruff.toml`. `backend-tests`:
`538 passed, 43 skipped`, `test_mock_topology.py` and `test_mock_journeys.py` included.

- [ ] **Step 5: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/session-rules-2c3 add platform/sim/mock_publisher.py platform/backend/tests/test_mock_reset.py
git -C D:/SmartParkingLot/.claude/worktrees/session-rules-2c3 commit -m "fix: the mock stops at once, and retries its reset only while the backend is unreachable" -m "Spec 2026-09-26 section 4.5. main installs the signal handlers first; the seed check, the reset request, the wait before a retry and the wait before a reconnect all end at once on stop. The reset is repeated only after a connect error or timeout; after any other failure the backend may have run it, so the mock logs one line and starts." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 10: The follow-ups docs, and 2c-3 acceptance

Spec §8 and §9.

**Files:**
- Modify: `docs/superpowers/plans/2026-09-17-sessions-rfid-2b-followups.md`
- Modify: `docs/superpowers/plans/2026-09-15-lot-map-2a-followups.md`
- Modify: `docs/superpowers/plans/2026-09-10-motorbike-lot-foundation-followups.md`
- Modify: `docs/superpowers/plans/2026-09-24-checks-and-tests-2c1-followups.md`

**Interfaces:**
- Consumes: everything above.
- Produces: the finished branch.

- [ ] **Step 1: Mark what 2c-3 resolves**

Add one line at the end of each bullet below, indented like the bullet's own text. Wrap an added
line at 100 columns. Nothing else in these docs changes.

`docs/superpowers/plans/2026-09-17-sessions-rfid-2b-followups.md`:

| The bullet that starts | The line to add |
|---|---|
| `- **A CI job for the DB scenarios.**` | `**The two-session lock tests: resolved in plan 2c-3** (`tests/test_db_races.py`).` |
| `` - **`FeePolicyPatch`.** `` | `**Resolved in plan 2c-3** (`FeePolicyPatch`, spec 2026-09-26 §3.3).` |
| `- **The overnight guard is a spec §4.5 flaw.**` | `**Resolved in plan 2c-3:** the guard also tries an exit at exactly `night_from` (spec 2026-09-26 §3.2). A curfew only adds to the fee, so it needs no exit of its own.` |
| `- **Whether registered tags can be swept as "not returned".**` | `**Resolved in plan 2c-3:** a registered tag gets one warning per session and is never blocked (spec 2026-09-26 §2.2).` |
| `- **Storing the compared plate on the session.**` | `**Goes to plan 2c-4,** with the other contract changes.` |
| `` - **`free_for_class` falls back to the lot-wide count `` | `**Resolved in plan 2c-3:** a class missing from the snapshot counts as 0 free, so its lanes close (spec 2026-09-26 §3.1).` |
| `` - **T7:** a seed re-run without `--reset` `` | `**The two open cases: resolved in plan 2c-3** (spec 2026-09-26 §6.1; `tests/test_db_seed.py`).` |
| `- **T3:** a concurrent registration` | `**Resolved in plan 2c-3:** the vehicle is an upsert, and a race that still gets through answers 409 (spec 2026-09-26 §5).` |
| `` - **`_close_exit` takes no row lock** `` | `**Resolved in plan 2c-3** (spec 2026-09-26 §4.1; `tests/test_db_races.py`).` |
| `- **The reset's PENDING step is read-then-write**` | `**Resolved in plan 2c-3** (spec 2026-09-26 §4.1 and §4.2; `tests/test_db_races.py`).` |
| `- **The close loop rolls back before it logs**` | `**Resolved in plan 2c-3** (spec 2026-09-26 §4.3).` |
| `- **A stuck backend keeps a restarting mock waiting**` | `**Resolved in plan 2c-3:** the backend fails fast (`DB_LOCK_TIMEOUT_MS`, Redis timeouts), and the mock retries its reset only while the backend is unreachable (spec 2026-09-26 §4.4 and §4.5).` |
| `- **The audit row commits after the sessions**` | `**Resolved in plan 2c-3:** it commits first, with the abandonments (spec 2026-09-26 §4.2).` |
| `` - **T2:** validate `sim_open_session_max_h` `` | `**Resolved in plan 2c-3** (spec 2026-09-26 §6.2).` |
| `` - **T1:** the two new `status.HTTP_422_UNPROCESSABLE_ENTITY` call sites `` | `**Resolved in plan 2c-3** (`UNPROCESSABLE` in `app/api/errors.py`; the `loc` contract in `FeePolicyIn`'s docstring).` |
| `` - **T4:** `patch_session` is annotated `` | `**Resolved in plan 2c-3.**` |
| `` - **`internal.py`'s "does not exist".** `` | `**Resolved in plan 2c-3.**` |

`docs/superpowers/plans/2026-09-15-lot-map-2a-followups.md`:

| The bullet that starts | The line to add |
|---|---|
| `` - The mock installs its signal handlers only after `wait_until_seeded` `` | `**Resolved in plan 2c-3** (spec 2026-09-26 §4.5).` |
| `` - **`create_slot`.** `` | `**Resolved in plan 2c-3** (spec 2026-09-26 §5.1).` |

`docs/superpowers/plans/2026-09-10-motorbike-lot-foundation-followups.md`:

| The bullet that starts | The line to add |
|---|---|
| `` - `create_zone` does not catch `IntegrityError` `` | `**Resolved in plan 2c-3** (spec 2026-09-26 §5.1).` |
| `` - `admin_misc.py` uses Starlette's deprecated `` (under "Nits") | `**Resolved in plan 2c-3.**` |

`docs/superpowers/plans/2026-09-24-checks-and-tests-2c1-followups.md`:

| The bullet that starts | The line to add |
|---|---|
| `- **D4 covers one case of an operator's binding.**` | `**Resolved in plan 2c-3** (spec 2026-09-26 §6.1).` |
| `` - **`HTTP_422_UNPROCESSABLE_ENTITY` is deprecated.** `` | `**Resolved in plan 2c-3** (`UNPROCESSABLE` in `app/api/errors.py`).` |

- [ ] **Step 2: Commit the docs**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/session-rules-2c3 add docs/superpowers/plans/2026-09-17-sessions-rfid-2b-followups.md docs/superpowers/plans/2026-09-15-lot-map-2a-followups.md docs/superpowers/plans/2026-09-10-motorbike-lot-foundation-followups.md docs/superpowers/plans/2026-09-24-checks-and-tests-2c1-followups.md
git -C D:/SmartParkingLot/.claude/worktrees/session-rules-2c3 commit -m "docs: mark what plan 2c-3 resolves in the follow-ups docs" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

- [ ] **Step 3: Every gate**

Run: `CHECK`
Expected: all seven gates pass. `schemas-tests`: `105 passed`. `backend-tests`: `538 passed, 43
skipped`, with no warnings. `db`: `43 passed`. The node tests: 24. `build` passes.

- [ ] **Step 4: The race tests three times in a row**

Run `CHECK --only db` twice more. Both pass with `43 passed`. With Step 3's run, that is three runs
in a row. Then `LEFTOVERS` prints nothing.

- [ ] **Step 5: The mutation check**

Each change below removes one lock of spec §4.1, or turns one single `UPDATE` back into
select-then-set. Make one change at a time, then run `CHECK --only db`. The named race test must
fail, and every other `db` test must pass (`1 failed, 42 passed`). Restore the file before the
next change:
`git -C D:/SmartParkingLot/.claude/worktrees/session-rules-2c3 checkout -- <file>`. Nothing here is
committed.

| # | File and function | The change | The race test that must fail |
|---|---|---|---|
| 1 | `session_engine.py`, `_find_pending` | delete both `.with_for_update()` lines | `test_a_tap_on_a_capture_the_sweep_abandoned_opens_a_session_of_its_own` |
| 2 | `session_engine.py`, `_close_exit` | delete its `.with_for_update()` line | `test_an_exit_after_the_reset_closed_its_session_finds_no_open_session` |
| 3 | `api/v1/sessions.py`, `patch_session` | delete its `.with_for_update()` line | `test_a_force_close_after_an_exit_closed_the_session_is_a_409` |
| 4 | `session_engine.py`, `sweep_cards_not_returned` | delete its `.with_for_update()` line | `test_the_not_returned_sweep_leaves_a_card_an_exit_just_took_back` |
| 5 | `session_engine.py`, `sweep_abandoned` | replace the `stale = (… update(ParkingSession) …)` statement with select-then-set, below | `test_the_abandon_sweep_leaves_a_session_an_entry_just_bound` |
| 6 | `session_engine.py`, `retire_sim_sessions` | replace the `abandoned = (… update(ParkingSession) …)` statement with select-then-set, below | `test_the_reset_closes_a_pending_session_an_entry_just_bound` |

Change 5's select-then-set:

```python
    pending = (
        await session.execute(
            select(ParkingSession).where(
                ParkingSession.status == SessionStatus.PENDING,
                ParkingSession.created_at < cutoff,
            )
        )
    ).scalars().all()
    for ps in pending:
        ps.status = SessionStatus.ABANDONED
    stale = [ps.id for ps in pending]
```

Change 6's select-then-set:

```python
    pending = (
        await session.execute(
            select(ParkingSession).where(
                ParkingSession.status == SessionStatus.PENDING,
                ParkingSession.sim.is_(True),
            )
        )
    ).scalars().all()
    for ps in pending:
        ps.status = SessionStatus.ABANDONED
    abandoned = [ps.id for ps in pending]
```

Record each run's result in the report: the test that failed, and its assertion. Afterwards,
`git -C D:/SmartParkingLot/.claude/worktrees/session-rules-2c3 status --short` prints nothing, and
`LEFTOVERS` prints nothing.

---

## After the merge

This is not a task. The controller runs these steps after the final review.

1. **The follow-ups doc, before the merge.** Write
   `docs/superpowers/plans/2026-09-26-session-rules-and-concurrency-2c3-followups.md` from the
   ledger, as 2c-1 did, and commit it on the branch:
   - **After the merge:** steps 4 to 6 below.
   - **For 2c-5:** the amendments of spec §9. FR-2.4's acceptance is for guest cards only; FR-2.3
     now refuses a lost card at entry; spec 2026-09-17 §3.2, spec 2026-09-09 §5.1, and spec
     2026-09-18 §3.3 and §4 each change.
   - **Deferred:** spec §11, and whatever the reviews parked.
   - **Accepted as is:** the reviews' accepted findings.
2. **Merge.** Call `ExitWorktree` with `action: "keep"`, then merge from the main checkout, as
   `superpowers:finishing-a-development-branch` directs. Run
   `D:/SmartParkingLot/platform/.venv/Scripts/python.exe D:/SmartParkingLot/platform/check.py` on
   the merged `main`: every gate passes.
3. **Remove the worktree and its branch.** `LEFTOVERS` prints nothing.

   ```bash
   git -C D:/SmartParkingLot worktree remove D:/SmartParkingLot/.claude/worktrees/session-rules-2c3
   git -C D:/SmartParkingLot branch -d session-rules-2c3
   ```
4. **The live stack, only with the user's OK.** Ask first: this rebuilds and restarts the live
   backend, and restarts the mock. The broker, redis and the database are not touched.

   ```bash
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml up -d --no-deps --build backend
   ```

   Wait until `curl -s http://localhost:8000/health` reports `database`, `redis` and `mqtt` as true.
   The port is `BACKEND_PORT`, 8000 by default. Then:

   ```bash
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml restart mock
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml logs --tail 40 backend
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml logs --tail 20 mock
   ```

   Expected: no startup error in the backend's log, and the mock's log has its
   `retired the previous run's sessions: …` line. The mock restarts after the backend so that its
   startup reset retires anything the backend's restart stranded.
5. **Registered tags the old sweep blocked.** The new sweep never blocks a tag, but it does not
   unblock one either. List them, read-only:

   ```bash
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml exec -T db psql -U spl -d spl -c "SELECT uid, blocked_reason FROM cards WHERE kind = 'registered' AND blocked_reason LIKE 'Not returned;%'"
   ```

   If it lists any, tell the user. Unblocking them is a write to `spl`: it is theirs to do, from
   `/admin/cards`.
6. **Memory.** In the auto-memory directory:
   - `mock-restart-orphans-sessions.md`: since 2c-3 the mock retries its reset only after a connect
     error or a connect timeout. After a read timeout or an error reply it starts at once and
     leaves the old sessions to the hourly sweep, so a DUPLICATE_CARD burst after a restart means
     the mock log's reset line says it failed.
   - a new project memory: the backend has had `DB_LOCK_TIMEOUT_MS` (5 s) since 2c-3. A 503
     `The record is busy` from the API, or `ingest failed` with `LockNotAvailableError` in the
     backend log, means a row lock is stuck. The not-returned sweep no longer blocks a registered
     tag.
