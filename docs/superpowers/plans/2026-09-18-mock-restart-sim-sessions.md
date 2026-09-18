# Mock Restart Retires Its Predecessor's Sessions, Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A mock restart leaves no orphaned simulated sessions and raises no duplicate-card
alerts. On startup, the mock asks the backend to retire every simulated session the previous
run left behind.

**Architecture:**
- **Backend endpoint.** A new internal route, `POST /api/internal/sim/reset`, is guarded by a
  shared `SIM_CONTROL_TOKEN` and kept out of the OpenAPI schema. It calls
  `session_engine.retire_sim_sessions`.
- **Shared close loop.** The reset and the existing hourly `sweep_open_sim_sessions` use one
  close loop. It closes sessions one at a time, in id order, locking each row, re-checking it,
  and isolating any failure.
- **Mock.** `retire_previous_run()` calls the route once, between `wait_until_seeded()` and
  the first broker connection. It never blocks the mock from starting.

**Tech Stack:** Python 3.12 (CI) / 3.14 (host venv), FastAPI, SQLAlchemy 2 async, PostgreSQL 16
+ TimescaleDB, pydantic-settings, httpx, aiomqtt, pytest (no pytest-asyncio in CI).

**Spec:** `docs/superpowers/specs/2026-09-18-mock-restart-sim-sessions-design.md`
(parent: `docs/superpowers/specs/2026-09-17-sessions-rfid-2b-design.md`)

## Global Constraints

**Where the plan runs**
- **The worktree.** The plan runs in `D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4`,
  on branch `claude/dazzling-nobel-2230f4`, which starts from `main` at `3f39495`. It never runs
  in the main checkout `D:/SmartParkingLot`, except for the post-merge rollout at the end.
- **Every command is literal.** A worktree session's shell guard may refuse commands whose
  operands are computed at runtime. That covers `$VAR`, `$(...)`, a two-entry `PYTHONPATH`,
  `docker exec … sh -c`, and `&&` inside `dbx.sh run`. Paths below are written out in full;
  never replace them with shell variables.
- **Named commands.** `PYTEST`, `DBX` and `SCENARIO` below are text to paste with the arguments
  substituted. Never define one as a shell variable or function.
- **Git.** Every git command is `git -C D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4 …`.
- **Shell.** Run shell steps in Git Bash. A `docker` command that passes a container path
  (`/app`, `/tmp`) starts with `MSYS_NO_PATHCONV=1`.
- **The contract package.** The host venv installs `sp_schemas` editable **from the main
  checkout**. Every host Python command therefore sets
  `PYTHONPATH=D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/platform/shared/sp_schemas`.
- **The harness directory** is
  `D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/.superpowers/sdd/2026-09-18-mock-restart-sim-sessions/harness`.
  `.superpowers/` is git-ignored, so nothing in it is committed.
- **One-time setup**, by the controller before Task 1:
  1. Save the files of the **Live-Database Harness** section below into the harness directory.
  2. Run `DBX reset`. It creates the harness role and database.
  3. Run `PYTEST` with no arguments. Expected: `433 passed`, which is the baseline.

**Named commands**
- `PYTEST <ARGS>`, run from the backend directory:
  ```bash
  (cd D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/platform/backend && PYTHONPATH=D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/platform/shared/sp_schemas JWT_SECRET=ci-only-secret-value-at-least-32-characters-long POSTGRES_PASSWORD=ci D:/SmartParkingLot/platform/.venv/Scripts/python.exe -B -m pytest -p no:cacheprovider -q <ARGS>)
  ```
  `-B` writes no `.pyc`, so an edit never runs against stale bytecode. CI runs the same suite as
  `pytest tests -q` with the same two environment variables.
- `DBX <SUBCOMMAND>`:
  `bash D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/.superpowers/sdd/2026-09-18-mock-restart-sim-sessions/harness/dbx.sh <SUBCOMMAND>`
- `SCENARIO sim_reset` runs `platform/backend/tests/db_scenarios/sim_reset.py` on a freshly
  migrated throwaway database. It is three commands, run one after another:
  ```bash
  bash D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/.superpowers/sdd/2026-09-18-mock-restart-sim-sessions/harness/dbx.sh reset
  bash D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/.superpowers/sdd/2026-09-18-mock-restart-sim-sessions/harness/dbx.sh run "alembic upgrade head"
  bash D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/.superpowers/sdd/2026-09-18-mock-restart-sim-sessions/harness/dbx.sh pyrun < D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/platform/backend/tests/db_scenarios/sim_reset.py
  ```
  The script exits non-zero at the first failed assertion. On success its last line is
  `SIM RESET OK`.

**The spec's exact values**
- Route `POST /api/internal/sim/reset`. Router module `platform/backend/app/api/internal.py`,
  prefix `/api/internal`, `include_in_schema=False`.
- Response `200 {"closed": <int>, "abandoned": <int>, "failed": <int>}`.
- Auth:
  - setting unset → **404**
  - no header, a non-`Bearer` scheme, or the wrong token → **401** with `WWW-Authenticate: Bearer`
  - a user's JWT, even an admin's, → **401**
  - the token is compared with `hmac.compare_digest`
- Setting `sim_control_token: str | None`, env `SIM_CONTROL_TOKEN`. Blank means unset. Under 32
  characters stops the backend with the hint `openssl rand -hex 32`.
- The reset:
  - every OPEN session with `sim = true` → `force_closed`, `exit_ts` now, `fee` null, card
    `available`, **no alert**
  - every PENDING session with `sim = true` → `abandoned`, **no alert**
  - a session with `sim = false` is never touched
- One `audit_log` row per call: `user_id` null, action `sim.reset`, entity `session`,
  `entity_id` null, `detail` the three counts.
- Mock: one POST, 30 s timeout. On `httpx.TransportError` it retries every `SEED_CHECK_S`
  (10 s). Every other outcome is logged, and the mock starts.
- `docker-compose.yml` does not change. No MQTT payload changes. The OpenAPI document is
  byte-identical to `main`'s.

**Tests**
- CI has no pytest-asyncio. Tests are plain `def` functions that drive coroutines with
  `asyncio.run(...)`, as `tests/test_mock_topology.py` and `tests/test_public_minimisation.py`
  already do.

**Live-stack safety**
- **Never** run `docker compose down -v`, and **never** recreate the broker (`mosquitto`).
- Every compose command uses `-f D:/SmartParkingLot/platform/docker-compose.yml` and `--no-deps`.
- **The dev database `spl`** is only read, and only in the post-merge rollout. Nothing writes to
  it until the user approves. Every other database check uses the harness database
  `spl_simreset_test`.
- **The harness never reaches the live Redis or broker.** `dbx.sh` points `REDIS_URL` at a
  closed port, where `bus.publish` fails open, and no scenario starts an MQTT client.

**Secrets**
- `platform/.env` is never committed, printed or read into output. Neither is any container's
  environment: no `docker compose config`, no `docker exec … env`, and no `docker inspect` of
  `Config.Env`.
- `platform/.env.example` holds no real value. `SIM_CONTROL_TOKEN` stays empty there.

---

## File Structure

| File | Responsibility | Task |
|---|---|---|
| `platform/backend/app/services/session_engine.py` | `SimRetirement`, the shared close loop, `sweep_open_sim_sessions` on it, `retire_sim_sessions` | 1 |
| `platform/backend/tests/db_scenarios/sim_reset.py` | The close loop and the reset against a real database (1); the route and its audit row (2) | 1 (create), 2 |
| `docs/superpowers/plans/2026-09-17-sessions-rfid-2b-followups.md` | Drop the T2 sweep-robustness item, now done | 1 |
| `platform/backend/app/config.py` | `sim_control_token` and its validator | 2 |
| `platform/backend/app/api/internal.py` | `require_sim_token`, `SimResetOut`, `POST /api/internal/sim/reset` | 2 (create) |
| `platform/backend/app/main.py` | Register `internal.router` | 2 |
| `platform/backend/tests/test_sim_reset_route.py` | Token check, route wiring, validator, schema exclusion | 2 (create) |
| `platform/.env.example` | `SIM_CONTROL_TOKEN=` (empty), with its comment | 2 |
| `platform/sim/mock_publisher.py` | `SIM_CONTROL_TOKEN`, `RESET_TIMEOUT_S`, `retire_previous_run()`, the call in `main()`, docstring | 3 |
| `platform/backend/tests/test_mock_reset.py` | `retire_previous_run` outcomes; `main()` order | 3 (create) |
| `platform/README.md` | A line about the token beside `--profile sim up -d mock` | 3 |
| `docs/superpowers/specs/2026-09-17-sessions-rfid-2b-design.md` | §3.5 and §6.4 amended, header note | 3 |

---

## Live-Database Harness

A host-installed PostgreSQL shadows `localhost:5432`, so every database check runs in a
container on the compose network. The harness creates its own role and database inside the live
`smartparkinglot-db-1` container, never touches `spl`, and uses the live
`smartparkinglot-backend` image with this worktree's code mounted over `/app`. The controller
saves these files in the harness directory.

**`dbx.sh`**

```bash
#!/usr/bin/env bash
# Throwaway-database harness for the mock-restart plan. Never touches the dev
# database `spl`, the live Redis or the broker.
#
#   dbx.sh reset                 recreate database spl_simreset_test
#   dbx.sh run '<one command>'   run it in a backend container with the worktree's
#                                platform/ mounted, against spl_simreset_test
#   dbx.sh pyrun < script.py     the same, running a Python script from stdin
#   dbx.sh drop                  drop spl_simreset_test; with ALL=1 also the harness role
set -euo pipefail
export MSYS_NO_PATHCONV=1
HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4"
DB="spl_simreset_test"
ROLE="spl_simreset_harness"
PWFILE="$HERE/.dbx-password"
[ -s "$PWFILE" ] || openssl rand -hex 16 > "$PWFILE"
PW="$(cat "$PWFILE")"

admin_psql() { docker exec smartparkinglot-db-1 psql -U spl -d postgres -v ON_ERROR_STOP=1 -q "$@"; }

mounts=(-v "$SRC/platform/backend:/app" -v "$SRC/platform/shared/sp_schemas:/src/sp_schemas"
        -v "$SRC/platform/nodes.yaml:/nodes.yaml")
# REDIS_URL points at a closed port: bus.publish and bus.get_snapshot fail open,
# so nothing a scenario does reaches the live dashboard. MEDIA_DIR keeps
# app.main's media mkdir out of the mounted worktree.
env_args=(-e PYTHONPATH=/src/sp_schemas -e PYTHONDONTWRITEBYTECODE=1
          -e POSTGRES_HOST=db -e POSTGRES_PORT=5432 -e POSTGRES_DB="$DB"
          -e POSTGRES_USER="$ROLE" -e POSTGRES_PASSWORD="$PW"
          -e REDIS_URL=redis://127.0.0.1:6399/0
          -e MEDIA_DIR=/tmp/media
          -e JWT_SECRET=ci-only-secret-value-at-least-32-characters-long)

case "${1:-}" in
  reset)
    admin_psql -c "DO \$\$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '$ROLE') THEN CREATE ROLE $ROLE LOGIN SUPERUSER PASSWORD '$PW'; END IF; END \$\$;"
    admin_psql -c "DROP DATABASE IF EXISTS $DB;" -c "CREATE DATABASE $DB OWNER $ROLE;"
    ;;
  run)
    docker run --rm --network smartparkinglot_default "${mounts[@]}" -w /app "${env_args[@]}" \
      --entrypoint sh smartparkinglot-backend -c "$2"
    ;;
  pyrun)
    docker run -i --rm --network smartparkinglot_default "${mounts[@]}" -w /app "${env_args[@]}" \
      --entrypoint python smartparkinglot-backend -
    ;;
  drop)
    admin_psql -c "DROP DATABASE IF EXISTS $DB;"
    if [ "${ALL:-0}" = 1 ]; then admin_psql -c "DROP ROLE IF EXISTS $ROLE;"; fi
    ;;
  *) echo "usage: dbx.sh reset|run CMD|pyrun|drop" >&2; exit 2 ;;
esac
```

**`emit_openapi.py`** writes the OpenAPI document for the branch gates. Run it from a
`platform/backend` directory.

```python
"""Write openapi.json exactly as CI does (indent=2, sort_keys=True).

Run from a platform/backend directory: the current directory is put on sys.path
so `app` is that tree's own package.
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

**`add_sim_token.py`** adds the token to the live `.env` in the rollout, without printing it.

```python
"""Put a fresh SIM_CONTROL_TOKEN into the live platform/.env. Prints only what
it did - never the token and never any other line of the file.

Refuses when a non-empty SIM_CONTROL_TOKEN is already there. An empty one (from
.env.example) is replaced; otherwise the line is appended. Keeps the file's own
line endings.
"""

import pathlib
import secrets

ENV = pathlib.Path("D:/SmartParkingLot/platform/.env")
KEY = "SIM_CONTROL_TOKEN="

text = ENV.read_text(encoding="utf-8")
newline = "\r\n" if "\r\n" in text else "\n"
lines = text.split(newline)
existing = [line for line in lines if line.startswith(KEY)]
if any(line.strip() != KEY for line in existing):
    raise SystemExit("SIM_CONTROL_TOKEN is already set in platform/.env; nothing changed")
lines = [line for line in lines if not line.startswith(KEY)]
if lines and lines[-1] == "":
    lines.pop()
lines += [KEY + secrets.token_hex(32), ""]
with ENV.open("w", encoding="utf-8", newline="") as handle:
    handle.write(newline.join(lines))
print("replaced the empty SIM_CONTROL_TOKEN" if existing else "appended SIM_CONTROL_TOKEN")
```

---

### Task 1: The shared close loop and `retire_sim_sessions`

**Files:**
- Modify: `platform/backend/app/services/session_engine.py` (imports at lines 22-23; `sweep_open_sim_sessions` at lines 644-669)
- Create: `platform/backend/tests/db_scenarios/sim_reset.py`
- Modify: `docs/superpowers/plans/2026-09-17-sessions-rfid-2b-followups.md` (lines 126-130)

**Interfaces:**
- Consumes: `finalise(session, ps, at, status, *, charge=True)` and `linker.on_session_closed(session, ps)`, both existing.
- Produces:
  - `class SimRetirement(NamedTuple)`, with fields `closed: int`, `abandoned: int`, `failed: int`
  - `async def retire_sim_sessions(session: AsyncSession) -> SimRetirement`
  - `async def sweep_open_sim_sessions(session: AsyncSession) -> int`. Unchanged signature: it still returns the number closed.
  - `async def _close_open_sim_sessions(session: AsyncSession, entered_before: datetime | None) -> tuple[int, int]` returns `(closed, failed)`. It is private.

- [ ] **Step 1: Write the failing DB scenario**

Create `platform/backend/tests/db_scenarios/sim_reset.py`:

```python
"""The simulated-session close loop against a real PostgreSQL - spec 2026-09-18
sections 3.3 and 3.4.

Run with dbx.sh pyrun on a freshly migrated throwaway database, never on `spl`.
dbx.sh points REDIS_URL at a closed port, so finalise's admin events fail open
and nothing reaches the live dashboard; no MQTT client is started.
"""

import asyncio
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from app.db import WorkerSessionLocal
from app.models import Alert, Card, ParkingSession
from app.services import linker, session_engine
from sp_schemas import CardStatus, SessionStatus, VehicleClass

MOTO = VehicleClass.MOTORBIKE
OPEN, PENDING, CLOSED = SessionStatus.OPEN, SessionStatus.PENDING, SessionStatus.CLOSED

#: Session ids whose close raises, standing in for a row that cannot be closed.
POISONED: set[int] = set()
_real_on_session_closed = linker.on_session_closed


async def poisonable_on_session_closed(session, ps):
    if ps.id in POISONED:
        raise RuntimeError(f"poisoned session {ps.id}")
    await _real_on_session_closed(session, ps)


# session_engine calls linker.on_session_closed through the module, so this reaches it.
linker.on_session_closed = poisonable_on_session_closed


def now() -> datetime:
    return datetime.now(timezone.utc)


async def add_sessions() -> dict[str, int]:
    """One session of each kind the reset must tell apart. Flushed one by one,
    so ids ascend down the dict: the poisoned session comes before one the
    reset must still close."""
    three_hours_ago = now() - timedelta(hours=3)
    ten_minutes_ago = now() - timedelta(minutes=10)
    async with WorkerSessionLocal() as db:
        db.add_all([
            Card(uid=uid, status=CardStatus.IN_USE)
            for uid in ("SIMG0001", "SIMG0002", "SIMG0003", "REAL-0001")
        ])
        await db.flush()
        rows = {
            "sim_old": ParkingSession(
                card_uid="SIMG0001", status=OPEN, sim=True, vehicle_class=MOTO,
                entry_ts=three_hours_ago, created_at=three_hours_ago,
            ),
            "sim_poisoned": ParkingSession(
                card_uid="SIMG0002", status=OPEN, sim=True, vehicle_class=MOTO,
                entry_ts=ten_minutes_ago, created_at=ten_minutes_ago,
            ),
            "sim_fresh": ParkingSession(
                card_uid="SIMG0003", status=OPEN, sim=True, vehicle_class=MOTO,
                entry_ts=ten_minutes_ago, created_at=ten_minutes_ago,
            ),
            "real_open": ParkingSession(
                card_uid="REAL-0001", status=OPEN, sim=False, vehicle_class=MOTO,
                entry_ts=three_hours_ago, created_at=three_hours_ago,
            ),
            "sim_pending": ParkingSession(status=PENDING, sim=True, vehicle_class=MOTO, created_at=now()),
            "real_pending": ParkingSession(status=PENDING, sim=False, vehicle_class=MOTO, created_at=now()),
            "sim_closed": ParkingSession(
                status=CLOSED, sim=True, vehicle_class=MOTO, fee=2_000,
                entry_ts=three_hours_ago, exit_ts=ten_minutes_ago, created_at=three_hours_ago,
            ),
        }
        for ps in rows.values():
            db.add(ps)
            await db.flush()
        await db.commit()
        return {name: ps.id for name, ps in rows.items()}


async def by_id(session_id: int) -> ParkingSession:
    async with WorkerSessionLocal() as db:
        return await db.get(ParkingSession, session_id)


async def card_status(uid: str) -> CardStatus:
    async with WorkerSessionLocal() as db:
        return (await db.get(Card, uid)).status


async def alert_count() -> int:
    async with WorkerSessionLocal() as db:
        return (await db.execute(select(func.count()).select_from(Alert))).scalar_one()


async def main() -> None:
    ids = await add_sessions()

    # The sweep keeps its sim_open_session_max_h cutoff: only the old one closes.
    async with WorkerSessionLocal() as db:
        assert await session_engine.sweep_open_sim_sessions(db) == 1
    swept = await by_id(ids["sim_old"])
    assert swept.status is SessionStatus.FORCE_CLOSED and swept.fee is None and swept.exit_ts is not None, swept
    assert await card_status("SIMG0001") is CardStatus.AVAILABLE
    for name in ("sim_poisoned", "sim_fresh", "real_open"):
        assert (await by_id(ids[name])).status is OPEN, name

    # The reset closes every simulated OPEN session whenever it entered, and a
    # session that fails does not stop the ones after it.
    POISONED.add(ids["sim_poisoned"])
    async with WorkerSessionLocal() as db:
        counts = await session_engine.retire_sim_sessions(db)
    assert counts == session_engine.SimRetirement(closed=1, abandoned=1, failed=1), counts
    fresh = await by_id(ids["sim_fresh"])
    assert fresh.status is SessionStatus.FORCE_CLOSED and fresh.fee is None and fresh.exit_ts is not None, fresh
    assert await card_status("SIMG0003") is CardStatus.AVAILABLE
    assert (await by_id(ids["sim_poisoned"])).status is OPEN
    assert await card_status("SIMG0002") is CardStatus.IN_USE
    assert (await by_id(ids["sim_pending"])).status is SessionStatus.ABANDONED

    # Real sessions and closed ones are never touched.
    assert (await by_id(ids["real_open"])).status is OPEN
    assert await card_status("REAL-0001") is CardStatus.IN_USE
    assert (await by_id(ids["real_pending"])).status is PENDING
    closed = await by_id(ids["sim_closed"])
    assert closed.status is CLOSED and closed.fee == 2_000, closed

    # Once the row can be closed, the next reset closes it. After that nothing
    # is left, and a reset returns zeros.
    POISONED.clear()
    async with WorkerSessionLocal() as db:
        assert await session_engine.retire_sim_sessions(db) == session_engine.SimRetirement(1, 0, 0)
    assert (await by_id(ids["sim_poisoned"])).status is SessionStatus.FORCE_CLOSED
    assert await card_status("SIMG0002") is CardStatus.AVAILABLE
    async with WorkerSessionLocal() as db:
        assert await session_engine.retire_sim_sessions(db) == session_engine.SimRetirement(0, 0, 0)

    # Neither the sweep nor the reset raises an alert.
    assert await alert_count() == 0

    print("SIM RESET OK")


asyncio.run(main())
```

- [ ] **Step 2: Run the scenario and watch it fail**

Run `SCENARIO sim_reset`: all three commands, in order.
Expected: the third command ends with
`AttributeError: module 'app.services.session_engine' has no attribute 'retire_sim_sessions'`.
The sweep block before it passes, because the old sweep already honours its cutoff.

- [ ] **Step 3: Add the import**

In `platform/backend/app/services/session_engine.py`, change

```python
import logging
from datetime import datetime, timedelta, timezone
```

to

```python
import logging
from datetime import datetime, timedelta, timezone
from typing import NamedTuple
```

- [ ] **Step 4: Replace `sweep_open_sim_sessions` with the shared loop, the sweep, and the reset**

In the same file, replace the whole of `async def sweep_open_sim_sessions(...)`, from its `def`
line through `return len(stale)`, with:

```python
class SimRetirement(NamedTuple):
    """What retire_sim_sessions did. `failed` sessions are left OPEN for the
    hourly sweep."""

    closed: int
    abandoned: int
    failed: int


async def _close_open_sim_sessions(
    session: AsyncSession, entered_before: datetime | None
) -> tuple[int, int]:
    """Close OPEN simulated sessions the way an operator's force-close does, with
    no fee: nobody knows when the vehicle left (spec 2026-09-17 section 3.5).
    Shared by the hourly sweep and the mock's startup reset (spec 2026-09-18
    section 3.4). With entered_before None, every one closes, whenever it entered.

    One session at a time, in id order: each row is locked and re-checked, and
    finalise commits it on its own. A session that fails is rolled back, logged
    and counted, and the rest still close. Returns (closed, failed).
    """
    now = datetime.now(timezone.utc)
    query = select(ParkingSession.id).where(
        ParkingSession.status == SessionStatus.OPEN,
        ParkingSession.sim.is_(True),
    )
    if entered_before is not None:
        query = query.where(ParkingSession.entry_ts < entered_before)
    ids = (await session.execute(query.order_by(ParkingSession.id))).scalars().all()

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
            await session.rollback()
            failed += 1
            log.exception(
                "could not close a simulated session", extra={"session_id": session_id}
            )
    return closed, failed


async def sweep_open_sim_sessions(session: AsyncSession) -> int:
    """Spec 2026-09-17 section 3.5: close simulated sessions whose vehicle is gone.

    A held exit released from the Gates card, a mock that gave up on a hold, or a
    mock restart whose startup reset was off or failed (spec 2026-09-18) leaves
    the session OPEN. Unattended, sweep_cards_not_returned would then block each
    of those cards a day later. Only sessions older than sim_open_session_max_h
    close here; real sessions (sim = false) are never touched.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(hours=settings.sim_open_session_max_h)
    closed, failed = await _close_open_sim_sessions(session, entered_before=cutoff)
    if closed or failed:
        log.info("open simulated sessions closed", extra={"count": closed, "failed": failed})
    return closed


async def retire_sim_sessions(session: AsyncSession) -> SimRetirement:
    """Spec 2026-09-18 section 3.3: retire every simulated session a simulator
    left behind. The mock asks for this at startup, before its first journey.

    OPEN sessions close as the sweep closes them - force_closed, no fee, card
    released, no alert - whenever they entered. PENDING ones become abandoned
    without the alert sweep_abandoned would raise. Real sessions (sim = false)
    are never touched.
    """
    closed, failed = await _close_open_sim_sessions(session, entered_before=None)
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
    await session.commit()
    return SimRetirement(closed=closed, abandoned=len(pending), failed=failed)
```

- [ ] **Step 5: Run the scenario and the existing engine scenario**

Run `SCENARIO sim_reset`. Expected: the last line is `SIM RESET OK`. The log shows one
`could not close a simulated session` traceback (the poisoned row, on purpose) and several
`redis publish failed` warnings (the closed Redis port, on purpose).

Then run the existing engine scenario, which also checks the sweep:
```bash
bash D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/.superpowers/sdd/2026-09-18-mock-restart-sim-sessions/harness/dbx.sh reset
bash D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/.superpowers/sdd/2026-09-18-mock-restart-sim-sessions/harness/dbx.sh run "alembic upgrade head"
bash D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/.superpowers/sdd/2026-09-18-mock-restart-sim-sessions/harness/dbx.sh pyrun < D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/platform/backend/tests/db_scenarios/engine.py
```
Expected: the last line is `ENGINE OK`.

- [ ] **Step 6: Run the unit suite**

Run `PYTEST`. Expected: `433 passed`. Nothing new yet; this proves nothing broke.

- [ ] **Step 7: Drop the follow-up this task resolves**

In `docs/superpowers/plans/2026-09-17-sessions-rfid-2b-followups.md`, under `### Robustness`,
delete this bullet (five lines) and nothing else:

```markdown
- **T2:** `sweep_open_sim_sessions` (`platform/backend/app/services/session_engine.py:644`)
  has no per-session isolation and no `ORDER BY`, so one failing session stops the
  batch, and there is no row lock against a concurrent real exit. Each `finalise`
  commits individually, so a failure only defers the rest by an hour (the next
  sweep). The scenario exercises only one stale session.
```

- [ ] **Step 8: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4 add platform/backend/app/services/session_engine.py platform/backend/tests/db_scenarios/sim_reset.py docs/superpowers/plans/2026-09-17-sessions-rfid-2b-followups.md
git -C D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4 commit -m "feat: retire_sim_sessions and one isolated close loop for the sim sweep" -m "Spec 2026-09-18 sections 3.3-3.4. The reset closes every open simulated session and abandons pending ones, without alerts; the hourly sweep keeps its 2 h cutoff. Both now close one locked, re-checked row at a time in id order, so one failure no longer stops the rest (2b follow-up T2)." -m "Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"
```

---

### Task 2: The token setting and `POST /api/internal/sim/reset`

**Files:**
- Modify: `platform/backend/app/config.py` (Auth block ending at `admin_password: str = ""`; validators after `_secret_must_be_set`)
- Create: `platform/backend/app/api/internal.py`
- Modify: `platform/backend/app/main.py` (the `from .api import auth, public` line; the router tuple)
- Create: `platform/backend/tests/test_sim_reset_route.py`
- Modify: `platform/backend/tests/db_scenarios/sim_reset.py`
- Modify: `platform/.env.example` (the Auth block)

**Interfaces:**
- Consumes: `session_engine.retire_sim_sessions(session) -> SimRetirement` and `SimRetirement(closed, abandoned, failed)` from Task 1; `deps.audit(...)`, `deps.bearer`, `deps.DbSession`.
- Produces:
  - `settings.sim_control_token: str | None`
  - `app.api.internal.router`
  - `app.api.internal.require_sim_token`
  - `app.api.internal.SimResetOut`
  - the route `POST /api/internal/sim/reset`, which Task 3's mock calls with `Authorization: Bearer <token>` and whose 200 body is `{"closed", "abandoned", "failed"}`

- [ ] **Step 1: Write the failing unit tests**

Create `platform/backend/tests/test_sim_reset_route.py`:

```python
"""POST /api/internal/sim/reset and its token - spec 2026-09-18 sections 3.1-3.2.

The token check and the route's wiring, with the database and the engine
stubbed: httpx's ASGI transport sends no lifespan events, so MQTT and the
scheduler never start, and get_session is overridden, so nothing connects to
PostgreSQL. The engine itself is checked by db_scenarios/sim_reset.py.
"""

import asyncio

import httpx
import pytest
from pydantic import ValidationError

from app.config import Settings, settings
from app.core.security import create_access_token
from app.db import get_session
from app.main import app
from app.models import AuditLog
from app.services import session_engine

TOKEN = "t" * 64
PATH = "/api/internal/sim/reset"


class FakeSession:
    """Just what the route touches besides the stubbed engine: audit's add()
    and the route's commit()."""

    def __init__(self) -> None:
        self.added: list = []
        self.commits = 0

    def add(self, row) -> None:
        self.added.append(row)

    async def commit(self) -> None:
        self.commits += 1


@pytest.fixture
def fake_db():
    db = FakeSession()

    async def override():
        yield db

    app.dependency_overrides[get_session] = override
    yield db
    app.dependency_overrides.pop(get_session, None)


@pytest.fixture
def engine_calls(monkeypatch):
    calls: list = []

    async def retire(session):
        calls.append(session)
        return session_engine.SimRetirement(closed=3, abandoned=1, failed=0)

    monkeypatch.setattr(session_engine, "retire_sim_sessions", retire)
    return calls


def post(headers: dict[str, str] | None = None) -> httpx.Response:
    async def send() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.post(PATH, headers=headers or {})

    return asyncio.run(send())


def test_without_a_configured_token_the_route_does_not_exist(monkeypatch, fake_db, engine_calls):
    monkeypatch.setattr(settings, "sim_control_token", None)
    response = post({"Authorization": f"Bearer {TOKEN}"})
    assert response.status_code == 404, response.text
    assert engine_calls == []


@pytest.mark.parametrize(
    "headers",
    [
        None,
        {"Authorization": "Bearer wrong-token"},
        {"Authorization": f"Basic {TOKEN}"},
        {"Authorization": TOKEN},
    ],
    ids=["no header", "wrong token", "basic scheme", "no scheme"],
)
def test_anything_but_the_token_is_a_401(monkeypatch, fake_db, engine_calls, headers):
    monkeypatch.setattr(settings, "sim_control_token", TOKEN)
    response = post(headers)
    assert response.status_code == 401, response.text
    assert response.headers["www-authenticate"] == "Bearer"
    assert engine_calls == []


def test_a_users_jwt_is_refused_even_an_admins(monkeypatch, fake_db, engine_calls):
    monkeypatch.setattr(settings, "sim_control_token", TOKEN)
    jwt = create_access_token(1, "admin", "admin")
    response = post({"Authorization": f"Bearer {jwt}"})
    assert response.status_code == 401, response.text
    assert engine_calls == []


def test_the_token_retires_and_writes_one_audit_row(monkeypatch, fake_db, engine_calls):
    monkeypatch.setattr(settings, "sim_control_token", TOKEN)
    response = post({"Authorization": f"Bearer {TOKEN}"})
    assert response.status_code == 200, response.text
    assert response.json() == {"closed": 3, "abandoned": 1, "failed": 0}
    assert engine_calls == [fake_db]
    [row] = fake_db.added
    assert isinstance(row, AuditLog)
    assert (row.user_id, row.action, row.entity, row.entity_id) == (None, "sim.reset", "session", None)
    assert row.detail == {"closed": 3, "abandoned": 1, "failed": 0}
    assert fake_db.commits == 1


def test_the_route_is_not_in_the_openapi_document():
    """The frontend's api.d.ts is generated from this document; an internal
    route must not change it."""
    assert PATH not in app.openapi()["paths"]


@pytest.mark.parametrize("value", [None, "", "   "])
def test_a_blank_token_means_unset(value):
    assert Settings(sim_control_token=value).sim_control_token is None


def test_a_short_token_stops_the_backend():
    with pytest.raises(ValidationError, match="SIM_CONTROL_TOKEN"):
        Settings(sim_control_token="too-short")


def test_a_long_token_is_kept():
    assert Settings(sim_control_token=TOKEN).sim_control_token == TOKEN
```

- [ ] **Step 2: Run the tests and watch them fail**

Run `PYTEST tests/test_sim_reset_route.py`.
Expected: `12 failed, 1 passed`.
- The route and validator tests fail with `AttributeError`, because the setting does not exist
  yet. `monkeypatch.setattr` refuses to set a missing attribute, and `Settings(...)` ignores the
  unknown keyword.
- `test_a_short_token_stops_the_backend` fails with `DID NOT RAISE`.
- `test_the_route_is_not_in_the_openapi_document` already passes, because the route does not
  exist yet. It guards against the route later being added to the schema.

- [ ] **Step 3: Add the setting and its validator**

In `platform/backend/app/config.py`, right after

```python
    admin_username: str = "admin"
    admin_password: str = ""
```

add

```python
    #: Spec 2026-09-18 section 3.2: the token the mock presents to
    #: POST /api/internal/sim/reset. Unset, that route answers 404.
    sim_control_token: str | None = None
```

and right after the `_secret_must_be_set` validator (its closing `return v`), add

```python

    @field_validator("sim_control_token")
    @classmethod
    def _sim_token_unset_or_long(cls, v: str | None) -> str | None:
        """Blank means unset. A short token is refused, as a short JWT_SECRET is:
        it is all that stands between the network and closing sessions."""
        if v is None or not v.strip():
            return None
        if len(v) < 32:
            raise ValueError(
                "SIM_CONTROL_TOKEN must be empty or at least 32 characters. "
                "Generate one with: openssl rand -hex 32"
            )
        return v
```

- [ ] **Step 4: Create the router**

Create `platform/backend/app/api/internal.py`:

```python
"""Endpoints for the platform's own services, not for browsers - spec 2026-09-18.

Kept out of the OpenAPI document (include_in_schema=False): the frontend's
api.d.ts is generated from it, and nothing here is part of that contract. A
route here authenticates its caller with a service token, never a user's JWT.
"""

import hmac
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel

from ..config import settings
from ..services import session_engine
from .deps import DbSession, audit, bearer

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/internal", tags=["internal"], include_in_schema=False)


def require_sim_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> None:
    """Spec 2026-09-18 section 3.2: the simulator's shared token, and nothing else.

    With no SIM_CONTROL_TOKEN on this backend the route does not exist (404).
    Otherwise anything but that exact bearer token is a 401 - a user's JWT
    included, an admin's too: operators close a session with
    PATCH /api/v1/sessions/{id}. Compared in constant time.
    """
    expected = settings.sim_control_token
    if not expected:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    given = credentials.credentials if credentials is not None else ""
    if not hmac.compare_digest(given.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Invalid simulator token",
            headers={"WWW-Authenticate": "Bearer"},
        )


class SimResetOut(BaseModel):
    closed: int
    abandoned: int
    failed: int


@router.post(
    "/sim/reset", response_model=SimResetOut, dependencies=[Depends(require_sim_token)]
)
async def reset_sim_sessions(session: DbSession, request: Request) -> SimResetOut:
    """Retire every simulated session a previous simulator run left behind (spec
    2026-09-18 section 3.3). The mock calls this once at startup, before its
    first journey; a second call finds nothing and returns zeros."""
    counts = await session_engine.retire_sim_sessions(session)
    detail = counts._asdict()
    await audit(session, None, "sim.reset", "session", None, detail, request)
    await session.commit()
    log.info("simulated sessions retired", extra=detail)
    return SimResetOut(**detail)
```

- [ ] **Step 5: Register the router**

In `platform/backend/app/main.py`, change `from .api import auth, public` to

```python
from .api import auth, internal, public
```

and in the `for router in (...)` tuple change

```python
    public.router,
```

to

```python
    public.router,
    internal.router,
```

- [ ] **Step 6: Run the new tests, then the whole suite**

Run `PYTEST tests/test_sim_reset_route.py`. Expected: `13 passed`.
Run `PYTEST`. Expected: `447 passed`.

- [ ] **Step 7: Add the route to the DB scenario**

In `platform/backend/tests/db_scenarios/sim_reset.py`:

1. Change the module docstring's first line to
   `"""The simulated-session reset against a real PostgreSQL - spec 2026-09-18`. Change its
   second line to `sections 3.1-3.4: the close loop, the reset, and the route that runs it.`
2. Replace the imports block, from `import asyncio` through the `from sp_schemas import …` line, with:

```python
import asyncio
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import func, select

from app.config import settings
from app.db import WorkerSessionLocal, dispose_engines
from app.main import app
from app.models import Alert, AuditLog, Card, ParkingSession
from app.services import linker, session_engine
from sp_schemas import CardStatus, SessionStatus, VehicleClass
```

3. Below the line `OPEN, PENDING, CLOSED = …`, add:

```python
TOKEN = "scenario-sim-control-token-" + "x" * 32
```

4. Directly above `async def main() -> None:`, add:

```python
async def call_reset(token: str | None) -> httpx.Response:
    """The route as the mock calls it, through the whole app, on this database."""
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.post("/api/internal/sim/reset", headers=headers)


```

5. In `main()`, directly above the comment `# Neither the sweep nor the reset raises an alert.`,
   insert:

```python
    # The route (spec 2026-09-18 section 3.1): refused without the token; with
    # it, the counts and exactly one audit row.
    settings.sim_control_token = TOKEN
    async with WorkerSessionLocal() as db:
        db.add(Card(uid="SIMG0004", status=CardStatus.IN_USE))
        await db.flush()
        db.add(ParkingSession(card_uid="SIMG0004", status=OPEN, sim=True, vehicle_class=MOTO,
                              entry_ts=now(), created_at=now()))
        await db.commit()
    refused = await call_reset(None)
    assert refused.status_code == 401, refused.text
    assert await card_status("SIMG0004") is CardStatus.IN_USE
    response = await call_reset(TOKEN)
    assert response.status_code == 200, response.text
    assert response.json() == {"closed": 1, "abandoned": 0, "failed": 0}, response.json()
    assert await card_status("SIMG0004") is CardStatus.AVAILABLE
    async with WorkerSessionLocal() as db:
        audits = (await db.execute(select(AuditLog).where(AuditLog.action == "sim.reset"))).scalars().all()
    assert len(audits) == 1, audits
    [audit_row] = audits
    assert audit_row.user_id is None and audit_row.entity == "session" and audit_row.entity_id is None, audit_row
    assert audit_row.detail == {"closed": 1, "abandoned": 0, "failed": 0}, audit_row.detail

```

6. Directly above `    print("SIM RESET OK")`, insert `    await dispose_engines()`.

- [ ] **Step 8: Run the scenario**

Run `SCENARIO sim_reset`. Expected: the last line is `SIM RESET OK`.

- [ ] **Step 9: Document the setting in the env template**

In `platform/.env.example`, in the `# --- Auth ---` block, directly after the `REFRESH_TOKEN_DAYS=…`
line, insert a blank line and then:

```
# The shared secret the mock presents to POST /api/internal/sim/reset, to retire
# the sessions its previous run left open. The backend and the mock both read
# it from this file. Generate one with: openssl rand -hex 32
# Leave it empty to turn the endpoint off; a mock restart then leaves those
# sessions to the backend's hourly sweep.
SIM_CONTROL_TOKEN=
```

Then check that the template gate still passes. Run `PYTEST tests/test_env_template.py`.
Expected: every test passes.

- [ ] **Step 10: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4 add platform/backend/app/config.py platform/backend/app/api/internal.py platform/backend/app/main.py platform/backend/tests/test_sim_reset_route.py platform/backend/tests/db_scenarios/sim_reset.py platform/.env.example
git -C D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4 commit -m "feat: POST /api/internal/sim/reset behind SIM_CONTROL_TOKEN" -m "Spec 2026-09-18 sections 3.1-3.2. A shared token, compared in constant time; unset turns the route off (404), anything else is a 401, users' JWTs included. It retires the simulated sessions, writes one sim.reset audit row, and stays out of the OpenAPI document." -m "Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"
```

---

### Task 3: The mock retires its predecessor's sessions at startup

**Files:**
- Modify: `platform/sim/mock_publisher.py` (module docstring lines 27-30; constants after line 84; a new coroutine after `wait_until_seeded`; `main()`)
- Create: `platform/backend/tests/test_mock_reset.py`
- Modify: `platform/README.md` (after the quickstart block ending `docker compose --profile sim up -d mock`)
- Modify: `docs/superpowers/specs/2026-09-17-sessions-rfid-2b-design.md` (header; §3.5 line 151; §6.4 lines 434-443)

**Interfaces:**
- Consumes: the route from Task 2. The mock sends `POST {API_URL}/api/internal/sim/reset` with header `Authorization: Bearer <token>`. The route replies 200 `{"closed": int, "abandoned": int, "failed": int}`, 401, or 404.
- Produces:
  - `async def retire_previous_run(token: str | None = None, transport: httpx.AsyncBaseTransport | None = None) -> None` in `mock_publisher.py`. A `token` of `None` reads the module's `SIM_CONTROL_TOKEN`.
  - module constants `SIM_CONTROL_TOKEN: str` and `RESET_TIMEOUT_S = 30.0`

- [ ] **Step 1: Write the failing tests**

Create `platform/backend/tests/test_mock_reset.py`:

```python
"""The mock's startup reset - spec 2026-09-18 section 4.

retire_previous_run() runs against httpx's MockTransport, so no backend is
needed. main() runs with the seed check, the reset and the broker faked, to pin
its order: the reset runs once, after the seed check and before the first
connection, and a reconnect never repeats it.
"""

import asyncio
import importlib.util
import logging
import sys
from pathlib import Path

import httpx
import pytest

MOCK_PATH = Path(__file__).resolve().parents[2] / "sim" / "mock_publisher.py"

if not MOCK_PATH.exists():
    # Inside the backend image platform/sim is absent (see test_mock_topology.py).
    pytest.skip("platform/sim is not in this tree", allow_module_level=True)

# mock_publisher imports its sibling module journeys, as it does in the container.
sys.path.insert(0, str(MOCK_PATH.parent))


def _load_mock():
    spec = importlib.util.spec_from_file_location("spl_mock_publisher_reset", MOCK_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mock = _load_mock()

TOKEN = "t" * 64
RESET_URL = f"{mock.API_URL}/api/internal/sim/reset"


class Backend:
    """A scripted backend: each request takes the next reply, which is either
    returned or, for an exception, raised as the transport would."""

    def __init__(self, *replies) -> None:
        self.replies = list(replies)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def retire(backend: Backend, token: str = TOKEN) -> None:
    asyncio.run(mock.retire_previous_run(token=token, transport=httpx.MockTransport(backend)))


def messages(caplog, level: int) -> list[str]:
    return [record.getMessage() for record in caplog.records if record.levelno == level]


def test_without_a_token_nothing_is_sent(caplog):
    backend = Backend()
    with caplog.at_level(logging.INFO, logger="mock"):
        retire(backend, token="")
    assert backend.requests == []
    assert any("SIM_CONTROL_TOKEN" in message for message in messages(caplog, logging.WARNING))


def test_a_reset_sends_the_token_and_logs_the_counts(caplog):
    backend = Backend(httpx.Response(200, json={"closed": 69, "abandoned": 1, "failed": 0}))
    with caplog.at_level(logging.INFO, logger="mock"):
        retire(backend)
    [request] = backend.requests
    assert request.method == "POST"
    assert str(request.url) == RESET_URL
    assert request.headers["authorization"] == f"Bearer {TOKEN}"
    assert any("69 closed, 1 abandoned" in message for message in messages(caplog, logging.INFO))
    assert messages(caplog, logging.WARNING) == []


def test_sessions_the_backend_could_not_close_are_a_warning(caplog):
    backend = Backend(httpx.Response(200, json={"closed": 67, "abandoned": 0, "failed": 2}))
    with caplog.at_level(logging.INFO, logger="mock"):
        retire(backend)
    assert any("2 failed" in message for message in messages(caplog, logging.WARNING))


@pytest.mark.parametrize(
    ("status", "phrase"),
    [(401, "does not match"), (404, "has no SIM_CONTROL_TOKEN"), (500, "HTTP 500")],
)
def test_a_refusal_is_logged_and_the_mock_starts_anyway(caplog, status, phrase):
    backend = Backend(httpx.Response(status))
    with caplog.at_level(logging.INFO, logger="mock"):
        retire(backend)  # returns: nothing here may stop the mock
    assert len(backend.requests) == 1
    errors = messages(caplog, logging.ERROR)
    assert len(errors) == 1 and phrase in errors[0], errors


def test_an_unreadable_reply_is_logged_and_the_mock_starts_anyway(caplog):
    backend = Backend(httpx.Response(200, text="not json"))
    with caplog.at_level(logging.INFO, logger="mock"):
        retire(backend)
    assert len(messages(caplog, logging.ERROR)) == 1


def test_a_connection_error_is_retried(monkeypatch):
    monkeypatch.setattr(mock, "SEED_CHECK_S", 0.0)
    backend = Backend(
        httpx.ConnectError("connection refused"),
        httpx.Response(200, json={"closed": 0, "abandoned": 0, "failed": 0}),
    )
    retire(backend)
    assert len(backend.requests) == 2


def test_main_resets_once_after_the_seed_check_and_before_the_broker(monkeypatch):
    calls: list[str] = []

    class Stop(Exception):
        pass

    async def seeded(topology):
        calls.append("seeded")

    async def retired():
        calls.append("retired")

    class FakeClient:
        """Fails the first connection, as a restarting broker does, then ends
        the test on the second."""

        def __init__(self, **kwargs) -> None:
            pass

        async def __aenter__(self):
            calls.append("connect")
            if calls.count("connect") == 1:
                raise mock.aiomqtt.MqttError("broker restarting")
            raise Stop

        async def __aexit__(self, *exc_info) -> bool:
            return False

    monkeypatch.setattr(mock, "wait_until_seeded", seeded)
    monkeypatch.setattr(mock, "retire_previous_run", retired)
    monkeypatch.setattr(mock.aiomqtt, "Client", FakeClient)
    monkeypatch.setattr(mock, "RECONNECT_S", 0.0)
    with pytest.raises(Stop):
        asyncio.run(mock.main())
    assert calls == ["seeded", "retired", "connect", "connect"]
```

- [ ] **Step 2: Run the tests and watch them fail**

Run `PYTEST tests/test_mock_reset.py`.
Expected: `9 failed`, each with `AttributeError`, because `retire_previous_run` does not exist
yet. The `main()` test fails there too: `monkeypatch.setattr(mock, "retire_previous_run", …)`
refuses to set a missing attribute.

- [ ] **Step 3: Add the constants**

In `platform/sim/mock_publisher.py`, directly after

```python
API_URL = os.environ.get("INTERNAL_API_URL", "http://backend:8000")
```

add

```python
#: Shared with the backend through .env (spec 2026-09-18 section 3.2).
SIM_CONTROL_TOKEN = os.environ.get("SIM_CONTROL_TOKEN", "")
```

and directly after `SEED_CHECK_S = 10.0` add

```python
#: The reset commits about 70 sessions one by one: well under this.
RESET_TIMEOUT_S = 30.0
```

- [ ] **Step 4: Add `retire_previous_run`**

In the same file, directly after the end of `wait_until_seeded` (its
`await asyncio.sleep(SEED_CHECK_S)` line) and before `async def main()`, add:

```python


async def retire_previous_run(
    token: str | None = None, transport: httpx.AsyncBaseTransport | None = None
) -> None:
    """Retire the sessions the previous mock process left open - spec 2026-09-18
    section 4.

    Journeys live in memory, so a new process starts on an empty lot and hands
    out guest cards from SIMG0001 again; their old OPEN sessions would refuse
    every one as DUPLICATE_CARD. Called once, before the first broker
    connection: no journey of this run exists yet, and a reconnect never
    repeats it. Nothing here stops the mock from starting - a failed reset
    leaves those sessions to the backend's hourly sweep, as before.
    """
    token = SIM_CONTROL_TOKEN if token is None else token
    left_to_sweep = "the previous run's sessions are left to the backend's hourly sweep"
    if not token:
        log.warning("no SIM_CONTROL_TOKEN: %s", left_to_sweep)
        return
    async with httpx.AsyncClient(timeout=RESET_TIMEOUT_S, transport=transport) as client:
        while True:
            try:
                response = await client.post(
                    f"{API_URL}/api/internal/sim/reset",
                    headers={"Authorization": f"Bearer {token}"},
                )
                break
            except httpx.TransportError as exc:  # the backend may be restarting
                # Safe to repeat: a reset that did land finds nothing the second time.
                log.info("waiting for backend to retire the previous run's sessions (%s)", exc)
                await asyncio.sleep(SEED_CHECK_S)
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

- [ ] **Step 5: Call it from `main()`**

In `main()`, change

```python
    topology = build_topology(load_nodes())
    await wait_until_seeded(topology)
```

to

```python
    topology = build_topology(load_nodes())
    await wait_until_seeded(topology)
    # Once per process, before the first connection: never on a reconnect.
    await retire_previous_run()
```

- [ ] **Step 6: Update the module docstring**

In the module docstring, replace

```
The lot starts empty: only journeys park vehicles, so open sessions, occupied
bays and "vehicles inside" agree. Journeys live on the Topology, not on the
connection, so a broker reconnect keeps them; a process restart does not
(spec section 6.4).
```

with

```
The lot starts empty: only journeys park vehicles, so open sessions, occupied
bays and "vehicles inside" agree. Journeys live on the Topology, not on the
connection, so a broker reconnect keeps them; a process restart does not
(spec section 6.4). A new process therefore first asks the backend to retire
the sessions its predecessor left open (retire_previous_run, spec 2026-09-18).
```

- [ ] **Step 7: Run the new tests, the other mock tests, and the whole suite**

Run `PYTEST tests/test_mock_reset.py`. Expected: `9 passed`.
Run `PYTEST tests/test_mock_topology.py tests/test_mock_journeys.py`. Expected: every test passes.
Run `PYTEST`. Expected: `456 passed`.

- [ ] **Step 8: Document it in the README**

In `platform/README.md`, directly after the code block that ends with
`docker compose --profile sim up -d mock` (and before the line
`Running the seed again converges the lot in place:`), insert:

```markdown
When the mock starts, it first retires the sessions its previous run left open, so a restart
leaves no phantom sessions and its reused guest cards are not refused. The backend and the mock
share `SIM_CONTROL_TOKEN` in `.env` for this (`openssl rand -hex 32`). Without it the mock still
runs, and those sessions wait for the backend's hourly sweep instead.

```

- [ ] **Step 9: Amend the 2b spec**

In `docs/superpowers/specs/2026-09-17-sessions-rfid-2b-design.md`:

1. After the header line `**Status:** design approved in brainstorming on 2026-09-17; implementation plan not yet written`, add a new line:

```markdown
**Amended by:** `docs/superpowers/specs/2026-09-18-mock-restart-sim-sessions-design.md` (§3.5, §6.4)
```

2. In §3.5, replace the bullet `- The mock process restarted (§6.4).` with:

```markdown
- The mock process restarted with its startup reset turned off or failing (§6.4).
```

3. Replace §6.4's body, from `Journeys live in memory. A broker reconnect keeps them. A **restart of the mock process**`
   through `- meanwhile, "vehicles inside" still counts them`, with:

```markdown
Journeys live in memory. A broker reconnect keeps them. A **restart of the mock process**
begins with an empty lot, but first it asks the backend to retire the previous run's sessions
(`docs/superpowers/specs/2026-09-18-mock-restart-sim-sessions-design.md`). Their cards are then
not refused, and "vehicles inside" stops counting them. Only when that reset is off or fails:
- the previous run's open sessions stay open until §3.5's sweep closes them, within about
  3 hours
- until then, each of their cards is refused at most once and then rests
- meanwhile, "vehicles inside" still counts them
```

Leave the line `The cutover's `seed --reset` starts clean.` as it is.

- [ ] **Step 10: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4 add platform/sim/mock_publisher.py platform/backend/tests/test_mock_reset.py platform/README.md docs/superpowers/specs/2026-09-17-sessions-rfid-2b-design.md
git -C D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4 commit -m "feat: the mock retires its predecessor's sessions when it starts" -m "Spec 2026-09-18 section 4. Once per process, after the seed check and before the first broker connection, the mock calls POST /api/internal/sim/reset with SIM_CONTROL_TOKEN. A missing token, a refusal or an unreadable reply is logged and the mock starts anyway; a connection error is retried every 10 s. Amends 2b spec sections 3.5 and 6.4." -m "Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>"
```

---

## Branch Gates (controller, before the final review)

These run once all three tasks are in. Each must pass before the whole-branch review.

- [ ] **The unit suite.** Run `PYTEST`. Expected: `460 passed`.
- [ ] **The sp_schemas suite:**
  ```bash
  (cd D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/platform/shared/sp_schemas && PYTHONPATH=D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/platform/shared/sp_schemas D:/SmartParkingLot/platform/.venv/Scripts/python.exe -B -m pytest -p no:cacheprovider -q tests)
  ```
  Expected: every test passes.
- [ ] **Both DB scenarios** on a fresh database. Run `SCENARIO sim_reset`, expecting
  `SIM RESET OK`. Then run the three `engine.py` commands from Task 1 Step 5, expecting
  `ENGINE OK`.
- [ ] **The JSON Schemas are unchanged:**
  ```bash
  rm -rf D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/.superpowers/sdd/2026-09-18-mock-restart-sim-sessions/harness/schemas-check
  (cd D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/platform/backend && PYTHONPATH=D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/platform/shared/sp_schemas D:/SmartParkingLot/platform/.venv/Scripts/python.exe -B -m sp_schemas.export_jsonschema D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/.superpowers/sdd/2026-09-18-mock-restart-sim-sessions/harness/schemas-check)
  diff --strip-trailing-cr -r D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/.superpowers/sdd/2026-09-18-mock-restart-sim-sessions/harness/schemas-check D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/platform/shared/schemas
  ```
  Expected: `diff` prints nothing.
- [ ] **The C# DTOs are unchanged:**
  `(cd D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4 && PYTHONPATH=D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/platform/shared/sp_schemas D:/SmartParkingLot/platform/.venv/Scripts/python.exe -B sim/unity/tools/generate_csharp_dtos.py --check)`
- [ ] **The ACL matches `nodes.yaml`:**
  `(cd D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/platform/backend && PYTHONPATH=D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/platform/shared/sp_schemas D:/SmartParkingLot/platform/.venv/Scripts/python.exe -B -m scripts.gen_nodes --check)`
- [ ] **The OpenAPI document is byte-identical to `main`'s**, so `api.d.ts` needs no change.
  Extract the base tree, write both documents, compare them, and remove the worktree's copy:
  ```bash
  rm -rf D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/.superpowers/sdd/2026-09-18-mock-restart-sim-sessions/harness/base
  mkdir -p D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/.superpowers/sdd/2026-09-18-mock-restart-sim-sessions/harness/base
  git -C D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4 archive 3f39495 platform | tar -xf - -C D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/.superpowers/sdd/2026-09-18-mock-restart-sim-sessions/harness/base
  (cd D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/.superpowers/sdd/2026-09-18-mock-restart-sim-sessions/harness/base/platform/backend && PYTHONPATH=D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/.superpowers/sdd/2026-09-18-mock-restart-sim-sessions/harness/base/platform/shared/sp_schemas JWT_SECRET=ci-only-secret-value-at-least-32-characters-long POSTGRES_PASSWORD=ci D:/SmartParkingLot/platform/.venv/Scripts/python.exe -B D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/.superpowers/sdd/2026-09-18-mock-restart-sim-sessions/harness/emit_openapi.py)
  (cd D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/platform/backend && PYTHONPATH=D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/platform/shared/sp_schemas JWT_SECRET=ci-only-secret-value-at-least-32-characters-long POSTGRES_PASSWORD=ci D:/SmartParkingLot/platform/.venv/Scripts/python.exe -B D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/.superpowers/sdd/2026-09-18-mock-restart-sim-sessions/harness/emit_openapi.py)
  diff D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/.superpowers/sdd/2026-09-18-mock-restart-sim-sessions/harness/base/platform/backend/openapi.json D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/platform/backend/openapi.json
  rm D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/platform/backend/openapi.json
  ```
  Expected: `diff` prints nothing, and `git -C D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4 status --short` is clean.
- [ ] **No compose or MQTT contract change:**
  `git -C D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4 diff --stat 3f39495 -- platform/docker-compose.yml platform/shared platform/mosquitto sim/unity platform/frontend`
  Expected: no output.

After the final review is clean, drop the harness database and role with
`ALL=1 bash D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/.superpowers/sdd/2026-09-18-mock-restart-sim-sessions/harness/dbx.sh drop`,
then run `superpowers:finishing-a-development-branch` to merge into `main`.

---

## After the Merge: Rollout and Acceptance (controller, live stack)

This part is not a subagent task. It writes to the live `.env`, rebuilds the backend and the
mock, and the reset writes to `spl`. **Ask the user first, and wait for a yes.** Run it from
`main` once the merge is in the main checkout `D:/SmartParkingLot`. The live stack builds from
that checkout, and the mock bind-mounts its `platform/sim`, so no override compose file is
needed.

- [ ] **Step 1: Line endings.**
  `git -C D:/SmartParkingLot ls-files --eol -- platform | grep -c w/crlf`. Expected: `0`. If not,
  fix them first (memory: worktree CRLF line endings), or the backend image cannot start.
- [ ] **Step 2: Count before (read-only).**
  ```bash
  docker exec smartparkinglot-db-1 psql -U spl -d spl -At -c "SELECT status, count(*) FROM sessions WHERE sim AND status IN ('open', 'pending') GROUP BY status"
  ```
  Write the counts down.
- [ ] **Step 3: The token.** Run
  `D:/SmartParkingLot/platform/.venv/Scripts/python.exe -B D:/SmartParkingLot/.claude/worktrees/dazzling-nobel-2230f4/.superpowers/sdd/2026-09-18-mock-restart-sim-sessions/harness/add_sim_token.py`.
  Expected: `appended SIM_CONTROL_TOKEN` or `replaced the empty SIM_CONTROL_TOKEN`. The token is
  never printed. If the worktree is already gone, save `add_sim_token.py` from this plan into the
  scratchpad first and run it from there.
- [ ] **Step 4: The backend.**
  ```bash
  docker compose -f D:/SmartParkingLot/platform/docker-compose.yml up -d --no-deps --build backend
  docker inspect -f "{{.State.Health.Status}}" smartparkinglot-backend-1
  MSYS_NO_PATHCONV=1 docker exec smartparkinglot-backend-1 curl -s -o /dev/null -w "%{http_code}\n" -X POST http://localhost:8000/api/internal/sim/reset
  ```
  Expected: `healthy` (repeat the `inspect` until it is), then `401`. A 401 means the route is on
  and the token check works, and it changes nothing. A `404` means the backend has no token: stop
  and check Step 3. The request runs inside the backend container, so a changed `BACKEND_PORT` or
  a Windows-reserved host port cannot mislead it.
- [ ] **Step 5: The mock, last.** The broker is not touched.
  ```bash
  docker compose -f D:/SmartParkingLot/platform/docker-compose.yml --profile sim up -d --no-deps --build --force-recreate mock
  docker inspect -f "{{range .Mounts}}{{.Source}} {{end}}" smartparkinglot-mock-1
  docker inspect -f "{{.State.StartedAt}}" smartparkinglot-mock-1
  docker logs smartparkinglot-mock-1 2>&1 | grep -m1 "retired the previous run"
  ```
  Expected:
  - the mount is `D:\SmartParkingLot\platform\sim`
  - write down the start time as `STARTED`
  - the log line reads `retired the previous run's sessions: N closed, M abandoned` — the mock
    first waits for the seed check, so repeat the `docker logs` line until it prints
  - N is close to Step 2's open count. The old mock kept running until its container was
    replaced, so the two may differ by a few.
- [ ] **Step 6: Nothing from the old run is left (read-only).** Substitute `STARTED` literally:
  ```bash
  docker exec smartparkinglot-db-1 psql -U spl -d spl -At -c "SELECT count(*) FROM sessions WHERE sim AND status IN ('open', 'pending') AND created_at < 'STARTED'"
  docker exec smartparkinglot-db-1 psql -U spl -d spl -At -c "SELECT detail FROM audit_log WHERE action = 'sim.reset' ORDER BY id DESC LIMIT 1"
  ```
  Expected: `0`, then the counts from Step 5's log line, with `"failed": 0`.
- [ ] **Step 7: Entries flow at once (read-only), about 1 minute after `STARTED`:**
  ```bash
  docker exec smartparkinglot-db-1 psql -U spl -d spl -At -c "SELECT min(card_uid), count(*) FROM sessions WHERE sim AND card_uid LIKE 'SIMG%' AND created_at >= 'STARTED'"
  ```
  Expected: `SIMG0001` and a count above zero.
- [ ] **Step 8: Ten minutes on (read-only):**
  ```bash
  docker exec smartparkinglot-db-1 psql -U spl -d spl -At -c "SELECT count(*) FROM alerts WHERE kind = 'duplicate_card' AND ts >= 'STARTED'"
  docker logs smartparkinglot-mock-1 2>&1 | grep "turned away"
  ```
  Expected: `0` duplicate-card alerts. A "turned away" line is acceptable only as a genuine
  refusal, for example a full class. Check against the backend with
  `docker logs smartparkinglot-backend-1 --since STARTED 2>&1 | grep -ci duplicate_card`, which
  must print `0` (the backend logs the reason as `DUPLICATE_CARD`, hence `-i`).
- [ ] **Step 9: Report to the user.** Give the counts before and after, the reset's log line, the
  audit row, and the alert count. Then remove the worktree, as
  `superpowers:finishing-a-development-branch` directs. The mock already mounts `main`'s
  `platform/sim` (Step 5), so the removal cannot break it.
