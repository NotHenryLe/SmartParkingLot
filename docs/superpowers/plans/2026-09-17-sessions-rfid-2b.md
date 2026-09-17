# Plan 2b: Sessions and RFID for Both Vehicle Classes, Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every session carries its lane's class and is charged on that class's
tariff. Registered tags verify vehicles, and operators manage cards and per-class
fees in `/admin`. The mock drives real gate and card traffic, and the seed writes
30 days of motorbike history with real fees.

**Architecture:**
- **Session engine.** It reads a lane's class from `nodes.config.accepts` and checks
  entry capacity against that class's free bays. Its decisions (class, capacity, tag
  rules, the exit comparison) are pure functions in `app/services/session_rules.py`,
  unit-tested without a database. The I/O stays in `session_engine.py`.
- **Cards.** Registration rules live in `app/services/cards.py`, and the card routes
  stay thin. Migration `0004` backs the integrity rules with a CHECK constraint and two
  partial unique indexes.
- **Fee policies.** They accept every flat-tariff field, validated by mode. An
  overnight-fee guard and a draft quote endpoint support the per-class editor.
- **Mock journeys.** They are a pure state machine in `platform/sim/journeys.py`,
  advanced once a second and by gate commands. `mock_publisher.py` only turns its
  actions into MQTT messages.
- **Demo fleet.** `scripts/demo_fleet.py` is the one deterministic registered fleet,
  and both the seed and the mock import it.
- **Database checks.** Behaviour that pure tests cannot reach is checked by scenario
  scripts against a throwaway database, through the harness below.

**Tech Stack:**
- Backend: Python 3.12, FastAPI, SQLModel / SQLAlchemy 2, Alembic, PostgreSQL 16 +
  TimescaleDB, Pydantic v2, aiomqtt 2.5, pytest.
- Frontend: Next.js 15, React 19, TypeScript 5, Tailwind 3, TanStack Query 5.

**Spec:** `docs/superpowers/specs/2026-09-17-sessions-rfid-2b-design.md`
(parent: `docs/superpowers/specs/2026-09-09-motorbike-lot-design.md`)

## Global Constraints

**Where the plan runs**
- **The worktree.** The plan runs in the git worktree
  `D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b`, on branch
  `sessions-rfid-2b`. It never runs in the main checkout. Before Task 1 the controller
  creates it from local `main` and enters it:
  ```bash
  git -C D:/SmartParkingLot worktree add D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b -b sessions-rfid-2b main
  ```
  Then it calls `EnterWorktree` with
  `path: D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b`. Creating it with
  `name` would branch from `origin/main`, and this repository has no remote.
- **Every command is literal.** In a worktree session, the shell guard refuses a
  command whose operands are computed at runtime. That covers `$VAR`, `$(...)`, a
  `PYTHONPATH` with two entries, `docker exec … sh -c`, and an `&&` chain inside
  `dbx.sh run`. This plan therefore uses no shell variables. Paths are written out in
  full.
- **Named commands.** A named command below (`PYTEST`, `SCENARIO`, …) is text to
  paste with its arguments substituted. Never define one as a shell variable or
  function.
- **Git.** Every git command is `git -C D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b …`.
- **Shell.** Run shell steps in Git Bash. A `docker` command that passes a container
  path (`/app`, `/tmp`) starts with `MSYS_NO_PATHCONV=1`.
- **The contract package.** The host venv at
  `D:/SmartParkingLot/platform/.venv/Scripts/python.exe` installs `sp_schemas` editable
  **from the main checkout**. So every host Python command sets
  `PYTHONPATH=D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/platform/shared/sp_schemas`.
  Without it, the worktree's code silently runs against `main`'s contract.
- **The harness directory** is
  `D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/.superpowers/sdd/2026-09-17-sessions-rfid-2b/harness`.
  It is inside the git-ignored SDD workspace and is never committed.
- **One-time setup**, by the controller before Task 1:
  1. `(cd D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/platform/frontend && npm ci --prefer-offline --no-audit --no-fund)`.
     `node_modules` is git-ignored, and gates 4 and 5 need its binaries.
  2. Save the three files of the **Live-Database Harness** below into the harness
     directory.
  3. `bash D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/.superpowers/sdd/2026-09-17-sessions-rfid-2b/harness/dbx.sh reset`.
     This creates the harness role and database.

**Named commands**
- `PYTEST <ARGS>`, from the backend directory:
  ```bash
  (cd D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/platform/backend && PYTHONPATH=D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/platform/shared/sp_schemas JWT_SECRET=ci-only-secret-value-at-least-32-characters-long POSTGRES_PASSWORD=ci D:/SmartParkingLot/platform/.venv/Scripts/python.exe -B -m pytest -p no:cacheprovider -q <ARGS>)
  ```
  - `-B` writes no `.pyc`, so an edit can never run against stale bytecode.
  - `python -m` puts the backend directory first on `sys.path`, so `app` and `scripts`
    are the worktree's.
  - CI runs the same suite as `pytest tests -q`.
- `SCHEMA_PYTEST`:
  ```bash
  (cd D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/platform/shared/sp_schemas && PYTHONPATH=D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/platform/shared/sp_schemas D:/SmartParkingLot/platform/.venv/Scripts/python.exe -B -m pytest -p no:cacheprovider -q tests)
  ```
- `DBX <SUBCOMMAND>`:
  `bash D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/.superpowers/sdd/2026-09-17-sessions-rfid-2b/harness/dbx.sh <SUBCOMMAND>`
- `SCENARIO <NAME>` runs `platform/backend/tests/db_scenarios/<NAME>.py` on a freshly
  migrated throwaway database. These are three commands, run one after another:
  ```bash
  bash D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/.superpowers/sdd/2026-09-17-sessions-rfid-2b/harness/dbx.sh reset
  bash D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/.superpowers/sdd/2026-09-17-sessions-rfid-2b/harness/dbx.sh run "alembic upgrade head"
  bash D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/.superpowers/sdd/2026-09-17-sessions-rfid-2b/harness/dbx.sh pyrun < D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/platform/backend/tests/db_scenarios/<NAME>.py
  ```
  The script exits non-zero on the first failed assertion. On success its last line
  is its `… OK` line. The `migration_0004` scenario walks the revisions itself, so for
  it skip the middle command.

**The five contract gates.** They must be clean at the end of every task that
touches `sp_schemas`, the API or the frontend:
1. The JSON Schemas are unchanged (2b changes no MQTT payload):
   ```bash
   rm -rf D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/.superpowers/sdd/2026-09-17-sessions-rfid-2b/harness/schemas-check
   (cd D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/platform/backend && PYTHONPATH=D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/platform/shared/sp_schemas D:/SmartParkingLot/platform/.venv/Scripts/python.exe -B -m sp_schemas.export_jsonschema D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/.superpowers/sdd/2026-09-17-sessions-rfid-2b/harness/schemas-check)
   diff --strip-trailing-cr -r D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/.superpowers/sdd/2026-09-17-sessions-rfid-2b/harness/schemas-check D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/platform/shared/schemas
   ```
   Expected: `diff` prints nothing.
2. The C# DTOs are unchanged:
   `(cd D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b && PYTHONPATH=D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/platform/shared/sp_schemas D:/SmartParkingLot/platform/.venv/Scripts/python.exe -B sim/unity/tools/generate_csharp_dtos.py --check)`
3. The ACL matches `nodes.yaml`:
   `(cd D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/platform/backend && PYTHONPATH=D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/platform/shared/sp_schemas D:/SmartParkingLot/platform/.venv/Scripts/python.exe -B -m scripts.gen_nodes --check)`
4. `api.d.ts` is regenerated. This is the same `sort_keys=True` document CI builds,
   fed to the committed openapi-typescript:
   ```bash
   (cd D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/platform/backend && PYTHONPATH=D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/platform/shared/sp_schemas JWT_SECRET=ci-only-secret-value-at-least-32-characters-long POSTGRES_PASSWORD=ci D:/SmartParkingLot/platform/.venv/Scripts/python.exe -B D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/.superpowers/sdd/2026-09-17-sessions-rfid-2b/harness/emit_openapi.py)
   (cd D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/platform/frontend && node_modules/.bin/openapi-typescript ../backend/openapi.json -o src/types/api.d.ts)
   rm D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/platform/backend/openapi.json
   ```
   Expected: `src/types/api.d.ts` changes only in a task that changed the API, and
   that change is committed with the task.
5. TypeScript compiles:
   `(cd D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/platform/frontend && node_modules/.bin/tsc --noEmit)`

**Language and data rules**
- **Versions.** Python 3.12. Pydantic `>=2.9,<3`. MQTT models (`SPModel`) set
  `extra="forbid"`.
- **Time.** Every timestamp is `timestamptz`, stored UTC; use `models.base.utcnow`.
  The tariff and the KPI row's "today" are evaluated in `LOT_TZ` (`Asia/Ho_Chi_Minh`,
  fixed +07:00).
- **Enum columns** use `enum_column(...)` (VARCHAR(32)), never a native ENUM. They
  store the enum's lowercase value, such as `'registered'`.
- **UNKNOWN is never counted as free**, in any count, anywhere.
- **No MQTT payload changes in 2b** (spec §4.1). `platform/shared/schemas/*.json` and
  `SplSchemas.generated.cs` must not change.
- **The public surface is data-minimised (FR-9.7).** No name in
  `tests/test_public_minimisation.py::FORBIDDEN` may appear on a public model. Owner
  data (`owner_name`, `owner_ref`) belongs to authenticated admin models only.
- **Response model defaults.** A response-model field that a handler fills in after
  `model_validate` must have a default (`= None`), or
  `tests/test_response_models.py` fails.
- **Fees.** `fee == 0` means free by policy. `fee IS NULL` means no fee was computed:
  either no policy applies or the simulated-session sweep closed it.
- **Card UIDs:**
  - registered fleet tags `REG0001`–`REG0045`
  - the mock's guest cards `SIMG0001`–`SIMG0300`
  - the seed's guest cards `0401B7C1`–`0420B7C1`
- **Node ids:** `gate-moto-in`, `gate-moto-out`, `gate-car-in`, `gate-car-out`,
  `zone-m-1`, `zone-m-2`, `zone-m-3`, `zone-c-1`, `sonar-m1` … `sonar-m5`,
  `sonar-c1`, `board-1`. Production code reads gate ids from `lot_geometry.GATES`;
  only tests type them.

**Live-stack safety**
- **Never** run `docker compose down -v`.
- **Never** recreate the broker (`mosquitto`).
- **Compose flags.** Every compose command uses
  `-f D:/SmartParkingLot/platform/docker-compose.yml` (Task 9 adds a second `-f`) and
  `--no-deps`.
- **The dev database `spl`** is touched only by Task 9, and only after the user says
  yes. Every other database check uses the harness.
- **The harness never reaches the live Redis or broker.** `dbx.sh` points `REDIS_URL`
  at a closed port, where `bus.publish` fails open. Scenario scripts replace
  `session_engine.send_gate_command` with a recorder, and the MQTT client is never
  started in a script.

**Secrets**
- `platform/.env` and `platform/mosquitto/passwd` are never committed, read into
  output, or printed. The full `docker compose config` output contains `.env` values
  and is never printed.
- `.env.example` holds `CHANGEME_` placeholders only.

---

## File Structure

| File | Responsibility | Task |
|---|---|---|
| `docs/superpowers/specs/2026-09-17-sessions-rfid-2b-design.md` | §4.4 amendment: `SessionOut.registered_plate` | committed with this plan |
| `platform/shared/sp_schemas/sp_schemas/enums.py` | `AlertKind.TAG_VEHICLE_MISMATCH` | 1 |
| `platform/shared/sp_schemas/sp_schemas/api.py` | Card, vehicle, session, fee-policy, quote and KPI models | 1 |
| `platform/shared/sp_schemas/tests/test_api_models.py` | `FeePolicyIn`, `FeeQuoteDraft`, `CardRegistration` | 1 |
| `platform/backend/alembic/versions/0004_registered_tags.py` | CHECK + two partial unique indexes | 1 (create) |
| `platform/backend/app/services/fee.py` | `policy_row`, `same_day_max_fee`, `overnight_fee_error` (1); `choose_policy` (2) | 1, 2 |
| `platform/backend/app/api/v1/admin_misc.py` | Fee policy create, patch, draft quote | 1 |
| `platform/backend/scripts/seed.py` | Reset order (1); `active_policy_for` (2); fleet, policies, motorbike history (7) | 1, 2, 7 |
| `platform/backend/tests/test_fee.py` | `NightBasis` ENTRY and EXIT; the overnight guard | 1 |
| `platform/backend/tests/test_public_minimisation.py` | `FORBIDDEN` gains the 2b fields | 1 |
| `platform/backend/tests/db_scenarios/migration_0004.py`, `fee_policies.py` | Database checks | 1 (create) |
| `platform/backend/app/services/session_rules.py` | Pure engine decisions | 2 (create) |
| `platform/backend/app/services/session_engine.py` | Class from lane, capacity, tag rules, sweep | 2 |
| `platform/backend/app/services/ingestor.py` | Passes the availability snapshot | 2 |
| `platform/backend/app/services/scheduler.py`, `app/config.py` | Sweep wiring, `sim_open_session_max_h` | 2 |
| `platform/backend/tests/test_session_rules.py` | Rule and policy-choice tests | 2 (create) |
| `platform/backend/tests/db_scenarios/engine.py` | Engine against a database | 2 (create) |
| `platform/backend/app/services/cards.py` | Registration rules, `card_outs` | 3 (create) |
| `platform/backend/app/api/v1/cards.py` | Card routes | 3 |
| `platform/backend/app/api/v1/vehicles.py` | Owner, class and tag on vehicles (3); session rows (4) | 3, 4 |
| `platform/backend/tests/db_scenarios/cards.py` | Card rules against a database | 3 (create) |
| `platform/backend/app/api/v1/sessions.py`, `export.py`, `stats.py` | Class, card kind, registered plate; CSV; KPI row | 4 |
| `platform/backend/tests/test_stats_summary.py` | Local day, revenue totals | 4 (create) |
| `platform/backend/tests/db_scenarios/sessions.py` | Sessions and KPI row against a database | 4 (create) |
| `platform/frontend/src/lib/types.ts`, `src/lib/api.ts` | Card types and `api.put` (5); session, fee and KPI types (6) | 5, 6 |
| `platform/frontend/src/app/admin/cards/page.tsx` | The Cards page | 5 (create) |
| `platform/frontend/src/app/admin/layout.tsx` | Cards nav entry | 5 |
| `platform/frontend/src/app/admin/page.tsx` | Alert links to cards (5); revenue KPI and ticker (6) | 5, 6 |
| `platform/frontend/src/app/admin/sessions/page.tsx` | `?card=` link target (5); class column and filter (6) | 5, 6 |
| `platform/frontend/src/components/fee-policy-editor.tsx` | Fee policies per class, with preview | 6 (create) |
| `platform/frontend/src/app/admin/settings/page.tsx` | Uses the editor | 6 |
| `platform/frontend/src/app/admin/review/page.tsx`, `src/components/session-sheet.tsx`, `src/lib/format.ts` | Class, card kind, registered plate, `fmtDong` | 6 |
| `platform/backend/scripts/demo_fleet.py` | Fleet, plates, vehicle mix | 7 (create) |
| `platform/backend/tests/test_demo_fleet.py`, `tests/test_seed_history.py` | Fleet and history tests | 7 (create) |
| `platform/backend/tests/db_scenarios/seed.py` | The seed against a database | 7 (create) |
| `platform/sim/journeys.py` | The journey state machine | 8 (create) |
| `platform/sim/mock_publisher.py` | Gates, commands, journeys | 8 |
| `platform/backend/tests/test_mock_journeys.py` | Journey tests | 8 (create) |
| `platform/backend/tests/test_mock_topology.py` | Gates, empty start, actions to MQTT | 8 |
| `docs/superpowers/plans/2026-09-10-motorbike-lot-foundation-followups.md` | Close what 2b resolves | 9 |

---

## Live-Database Harness

Every database check runs in a container on the compose network, because a
host-installed PostgreSQL shadows `localhost:5432`. The controller saves these three
files in the harness directory. They are never committed.

**`dbx.sh`**

```bash
#!/usr/bin/env bash
# Throwaway-database harness for plan 2b. Never touches the dev database `spl`,
# the live Redis or the broker.
#
#   dbx.sh reset                 recreate database spl_2b_test
#   dbx.sh run '<one command>'   run it in a backend container with the worktree's
#                                platform/ mounted, against spl_2b_test
#   dbx.sh pyrun < script.py     the same, running a Python script from stdin
#   dbx.sh psql '<sql>'          one query against spl_2b_test (unaligned, tuples only)
#   dbx.sh drop                  drop spl_2b_test; with ALL=1 also the harness role
set -euo pipefail
export MSYS_NO_PATHCONV=1
HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b"
DB="spl_2b_test"
ROLE="spl_2b_harness"
PWFILE="$HERE/.dbx-password"
[ -s "$PWFILE" ] || openssl rand -hex 16 > "$PWFILE"
PW="$(cat "$PWFILE")"

admin_psql() { docker exec smartparkinglot-db-1 psql -U spl -d postgres -v ON_ERROR_STOP=1 -q "$@"; }

mounts=(-v "$SRC/platform/backend:/app" -v "$SRC/platform/shared/sp_schemas:/src/sp_schemas"
        -v "$SRC/platform/nodes.yaml:/nodes.yaml")
# REDIS_URL points at a closed port: bus.publish and bus.get_snapshot fail open,
# so nothing a scenario does reaches the live dashboard.
env_args=(-e PYTHONPATH=/src/sp_schemas -e PYTHONDONTWRITEBYTECODE=1
          -e POSTGRES_HOST=db -e POSTGRES_PORT=5432 -e POSTGRES_DB="$DB"
          -e POSTGRES_USER="$ROLE" -e POSTGRES_PASSWORD="$PW"
          -e REDIS_URL=redis://127.0.0.1:6399/0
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
  psql)
    docker exec smartparkinglot-db-1 psql -U spl -d "$DB" -At -v ON_ERROR_STOP=1 -c "$2"
    ;;
  drop)
    admin_psql -c "DROP DATABASE IF EXISTS $DB;"
    if [ "${ALL:-0}" = 1 ]; then admin_psql -c "DROP ROLE IF EXISTS $ROLE;"; fi
    ;;
  *) echo "usage: dbx.sh reset|run CMD|pyrun|psql SQL|drop" >&2; exit 2 ;;
esac
```

**`emit_openapi.py`** is gate 4's document writer. It must run from
`platform/backend`.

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

**`compose.2b.yml`** is Task 9's second compose file. It points the three builds,
and the mock's code mount, at the worktree. Compose merges `volumes` by container
path, so it replaces the base file's `./sim:/app/sim:ro` mount rather than adding a
second one. The base file on `main` already sets the mock's `PYTHONPATH`.

```yaml
# Plan 2b cutover: build backend, frontend and mock from the 2b worktree.
services:
  backend:
    build:
      context: D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/platform
  mock:
    build:
      context: D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/platform
    volumes:
      - D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/platform/sim:/app/sim:ro
  frontend:
    build:
      context: D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/platform/frontend
```

---
### Task 1: Contracts, migration 0004 and the fee policy API

Spec §4.1, §4.2–§4.5 (models), §4.5 (fee API), §4.7, §9.

**Files:**
- Modify: `platform/shared/sp_schemas/sp_schemas/enums.py` (the `AlertKind` block, ends near line 224)
- Modify: `platform/shared/sp_schemas/sp_schemas/api.py` (imports; `SessionOut`; `VehicleOut`; the Cards section; a stats block; `FeePolicyIn`, `FeeQuote`)
- Modify: `platform/shared/sp_schemas/tests/test_api_models.py`
- Create: `platform/backend/alembic/versions/0004_registered_tags.py`
- Modify: `platform/backend/app/services/fee.py`
- Modify: `platform/backend/app/api/v1/admin_misc.py` (the fee policy section, from `def policies_to_deactivate` to the end of `fee_quote`)
- Modify: `platform/backend/scripts/seed.py` (`reset()`)
- Modify: `platform/backend/tests/test_fee.py`, `platform/backend/tests/test_public_minimisation.py`
- Create: `platform/backend/tests/db_scenarios/migration_0004.py`, `platform/backend/tests/db_scenarios/fee_policies.py`
- Modify: `platform/frontend/src/types/api.d.ts` (regenerated)

**Interfaces:**
- Consumes: nothing new.
- Produces:
  - `AlertKind.TAG_VEHICLE_MISMATCH`, value `"tag_vehicle_mismatch"`.
  - `sp_schemas.api` models:
    - `CardVehicle(id, plate_text, vehicle_class, owner_name, owner_ref)`
    - `CardOut` gains `kind: CardKind` and `vehicle: CardVehicle | None`
    - `CardRegistration(plate, vehicle_class, owner_name, owner_ref)`
    - `CardCreate` gains `registration: CardRegistration | None`
    - `SessionOut` gains `vehicle_class`, `card_kind`, `registered_plate`, each defaulting to `None`
    - `VehicleOut` gains `vehicle_class`, `owner_name`, `owner_ref`, `registered_card_uid`, each defaulting to `None`
    - `RevenueToday(motorbike: int = 0, car: int = 0)`
    - `StatsSummary(vehicles_inside, needs_review, entries_today, revenue_today)`
    - `FeePolicyIn` with every flat field
    - `FeeQuote.policy_id: int | None`
    - `FeeQuoteDraft(policy, entry_ts, exit_ts)`
  - `app.services.fee`:
    - `policy_row(body: FeePolicyIn) -> FeePolicy`
    - `same_day_max_fee(policy: FeePolicy) -> int`
    - `overnight_fee_error(policy: FeePolicy) -> str | None`
  - `app.api.v1.admin_misc`:
    - `create_fee_policy(body, session, user, request)`
    - `patch_fee_policy(policy_id, body, session, user, request)`
    - `fee_quote_draft(body, user)`
  - Database objects: CHECK constraint `ck_cards_registered_has_vehicle`, and indexes
    `uq_cards_registered_vehicle` and `uq_fee_policy_active_class`.

- [ ] **Step 1: Write the failing contract tests**

At the top of `platform/shared/sp_schemas/tests/test_api_models.py`, replace
`from sp_schemas import api` with:

```python
from datetime import time

import pytest
from pydantic import ValidationError

from sp_schemas import AlertKind, FeeMode, VehicleClass, api
```

Append to the end of the file:

```python
# ---------------------------------------------------------------------------
# Plan 2b (spec 2026-09-17 sections 4.1, 4.2 and 4.5)
# ---------------------------------------------------------------------------
def _flat(**overrides) -> dict:
    fields = dict(
        name="Motorbike", vehicle_class=VehicleClass.MOTORBIKE, mode=FeeMode.FLAT,
        flat_fee=2_000, night_flat_fee=3_000, night_from=time(18, 0),
        curfew_at=time(21, 0), overtime_block_fee=10_000, overnight_fee=50_000,
    )
    fields.update(overrides)
    return fields


def test_the_tag_vehicle_mismatch_alert_kind_exists():
    assert AlertKind("tag_vehicle_mismatch") is AlertKind.TAG_VEHICLE_MISMATCH


def test_a_complete_flat_policy_validates():
    policy = api.FeePolicyIn(**_flat())
    assert (policy.mode, policy.overnight_fee) == (FeeMode.FLAT, 50_000)


@pytest.mark.parametrize(
    "missing",
    ["flat_fee", "night_from", "curfew_at", "overnight_fee"],
)
def test_a_flat_policy_names_the_field_it_is_missing(missing):
    with pytest.raises(ValidationError, match=f"{missing}: "):
        api.FeePolicyIn(**_flat(**{missing: None}))


def test_a_block_policy_needs_only_its_name():
    policy = api.FeePolicyIn(name="Default hourly")
    assert policy.mode is FeeMode.BLOCK
    assert (policy.free_minutes, policy.first_block_fee, policy.flat_fee) == (15, 10_000, None)


def test_a_draft_quote_carries_a_whole_policy():
    draft = api.FeeQuoteDraft(
        policy=_flat(), entry_ts="2026-09-17T20:00:00+07:00", exit_ts="2026-09-17T23:30:00+07:00"
    )
    assert draft.policy.vehicle_class is VehicleClass.MOTORBIKE


def test_a_quote_may_have_no_policy_id():
    quote = api.FeeQuote(duration_s=60, fee=2_000, currency="VND", breakdown="base 2000")
    assert quote.policy_id is None


def test_a_registration_needs_a_plate_and_a_class():
    with pytest.raises(ValidationError):
        api.CardRegistration(plate="", vehicle_class=VehicleClass.MOTORBIKE)
    registration = api.CardRegistration(plate="59F1-234.56", vehicle_class="motorbike", owner_ref="2213456")
    assert registration.owner_name is None


def test_a_guest_card_out_has_no_vehicle():
    class Row:
        uid = "0401B7C1"
        label = None
        status = "available"
        kind = "guest"
        issued_at = "2026-09-17T08:00:00Z"
        blocked_reason = None

    out = api.CardOut.model_validate(Row())
    assert (out.kind, out.vehicle, out.open_session_id) == ("guest", None, None)
```

- [ ] **Step 2: Run them and watch them fail**

Run: `SCHEMA_PYTEST`
Expected: FAIL, with `ImportError` / `AttributeError` for `FeeQuoteDraft`,
`CardRegistration` and `AlertKind.TAG_VEHICLE_MISMATCH`.

- [ ] **Step 3: Add the alert kind**

In `platform/shared/sp_schemas/sp_schemas/enums.py`, directly after
`    SESSION_ABANDONED = "session_abandoned"`, add:

```python
    #: A registered tag presented at entry on a vehicle whose plate is not the
    #: tag's (spec 2026-09-17 section 3.3). A WARNING: the barrier still opens.
    TAG_VEHICLE_MISMATCH = "tag_vehicle_mismatch"
```

- [ ] **Step 4: Extend the API models**

In `platform/shared/sp_schemas/sp_schemas/api.py`:

1. Change `from pydantic import BaseModel, ConfigDict, Field` to
   `from pydantic import BaseModel, ConfigDict, Field, model_validator`. Add `CardKind,`
   to the `from .enums import (...)` list, between `BarrierState,` and `CardStatus,`.

2. In `SessionOut`, after `    created_at: datetime`, add:

```python
    vehicle_class: VehicleClass | None = None
    #: The session's card's kind, null without a card (spec 2026-09-17 section 4.4).
    card_kind: CardKind | None = None
    #: A registered tag's plate, read when the session is loaded, so the review
    #: drawer shows what an exit plate was checked against.
    registered_plate: str | None = None
```

3. In `VehicleOut`, after the `inconsistent` field, add:

```python
    vehicle_class: VehicleClass | None = None
    #: Owner data is admin-only. tests/test_public_minimisation.py keeps both
    #: names off every public model (FR-9.7).
    owner_name: str | None = None
    owner_ref: str | None = None
    registered_card_uid: str | None = None
```

4. Replace the whole Cards section, from `class CardOut(APIModel):` through the end of
   `class CardCreate(APIModel):`, with:

```python
class CardVehicle(APIModel):
    """The vehicle a registered tag is bound to."""

    id: int
    plate_text: str | None = None
    vehicle_class: VehicleClass | None = None
    owner_name: str | None = None
    owner_ref: str | None = None


class CardOut(APIModel):
    uid: str
    label: str | None
    status: CardStatus
    kind: CardKind = CardKind.GUEST
    issued_at: datetime
    blocked_reason: str | None
    open_session_id: int | None = None
    vehicle: CardVehicle | None = None


class CardRegistration(APIModel):
    """Bind a tag to a vehicle. The vehicle is found by its normalised plate, or
    created (spec 2026-09-17 section 4.2)."""

    plate: str = Field(min_length=1, max_length=24)
    vehicle_class: VehicleClass
    owner_name: str | None = Field(default=None, max_length=128)
    owner_ref: str | None = Field(default=None, max_length=64, description="For example a student ID.")


class CardCreate(APIModel):
    uid: str = Field(min_length=1, max_length=32)
    label: str | None = Field(default=None, max_length=64)
    registration: CardRegistration | None = Field(
        default=None, description="Issue a registered tag instead of a guest card."
    )
```

5. Directly above the `# Fee policy (OD-4)` comment block (the `# ---` line before
   it), add:

```python
# ---------------------------------------------------------------------------
# The KPI row (spec 2026-09-17 section 4.6)
# ---------------------------------------------------------------------------
class RevenueToday(APIModel):
    """Fees of sessions that closed today, lot time, per class."""

    motorbike: int = 0
    car: int = 0


class StatsSummary(APIModel):
    """GET /api/v1/stats/summary."""

    vehicles_inside: int
    needs_review: int
    entries_today: int
    revenue_today: RevenueToday


```

6. Replace `class FeePolicyIn(APIModel):` and `class FeeQuote(APIModel):` (both whole
   classes) with:

```python
class FeePolicyIn(APIModel):
    """Create or patch a fee policy (spec 2026-09-17 section 4.5).

    A PATCH merges the fields it sends onto the saved policy and validates the
    result as a whole, which is why every field has a default.
    """

    name: str = Field(min_length=1, max_length=64)
    vehicle_class: VehicleClass | None = Field(
        default=None, description="Null is the class-less default policy."
    )
    mode: FeeMode = FeeMode.BLOCK
    # FLAT: the wall-clock tariff (spec 2026-09-09 section 5).
    flat_fee: int | None = Field(default=None, ge=0)
    night_flat_fee: int | None = Field(default=None, ge=0)
    night_from: time | None = None
    night_basis: NightBasis = NightBasis.OVERLAP
    curfew_at: time | None = None
    overtime_block_minutes: int = Field(default=60, ge=1, le=1440)
    overtime_block_fee: int = Field(default=0, ge=0)
    overnight_fee: int | None = Field(default=None, ge=0)
    # BLOCK: the duration tariff. The defaults are the table's.
    free_minutes: int = Field(default=15, ge=0, le=1440)
    first_block_minutes: int = Field(default=60, ge=1, le=1440)
    first_block_fee: int = Field(default=10_000, ge=0)
    additional_block_minutes: int = Field(default=60, ge=1, le=1440)
    additional_block_fee: int = Field(default=10_000, ge=0)
    daily_cap: int | None = Field(default=None, ge=0)
    currency: str = Field(default="VND", min_length=3, max_length=3)
    is_active: bool = True

    @model_validator(mode="after")
    def _complete_for_its_mode(self) -> "FeePolicyIn":
        """A flat policy must say what it charges. Every message starts with the
        field it is about: the settings page shows it under that field."""
        if self.mode is FeeMode.FLAT:
            if self.flat_fee is None:
                raise ValueError("flat_fee: required for a flat policy")
            if self.night_flat_fee is not None and self.night_from is None:
                raise ValueError("night_from: required when a night fee is set")
            if self.overtime_block_fee > 0 and self.curfew_at is None:
                raise ValueError("curfew_at: required when an overtime fee is set")
            if self.curfew_at is not None and self.overnight_fee is None:
                raise ValueError("overnight_fee: required with a curfew, so a stay past midnight is priced")
        return self


class FeeQuote(APIModel):
    duration_s: int
    fee: int
    currency: str
    #: Null for a draft quote: that policy is not saved.
    policy_id: int | None = None
    breakdown: str


class FeeQuoteDraft(APIModel):
    """POST /api/v1/settings/fee_quote: what an unsaved policy would charge."""

    policy: FeePolicyIn
    entry_ts: datetime = Field(description="Stay start, ISO 8601 with timezone")
    exit_ts: datetime = Field(description="Stay end, ISO 8601 with timezone")
```

- [ ] **Step 5: Run the contract tests**

Run: `SCHEMA_PYTEST`
Expected: PASS.

- [ ] **Step 6: Write the failing backend tests**

In `platform/backend/tests/test_fee.py`, change
`from app.services.fee import compute_fee` to
`from app.services.fee import compute_fee, overnight_fee_error, same_day_max_fee`, and
append:

```python
# ---------------------------------------------------------------------------
# Plan 2b: NightBasis ENTRY and EXIT (a plan 1 follow-up), and the overnight
# guard (spec 2026-09-17 section 4.5)
# ---------------------------------------------------------------------------
def test_night_basis_entry_looks_only_at_the_arrival(moto):
    moto.night_basis = NightBasis.ENTRY
    assert compute_fee(at(time(8, 0)), at(time(18, 30)), moto).fee == 2_000
    assert compute_fee(at(time(18, 0)), at(time(18, 30)), moto).fee == 3_000


def test_night_basis_exit_looks_only_at_the_departure(moto):
    moto.night_basis = NightBasis.EXIT
    assert compute_fee(at(time(8, 0)), at(time(18, 0)), moto).fee == 2_000
    assert compute_fee(at(time(8, 0)), at(time(18, 1)), moto).fee == 3_000


def test_the_same_day_maximum_is_a_stay_until_just_before_midnight(moto):
    # The 3,000 night rate plus three started hours after 21:00 (spec 2026-09-09
    # section 5.1: 20:00 -> 23:30 is 33,000, and 23:59:59 adds no fourth hour).
    assert same_day_max_fee(moto) == 33_000


def test_an_overnight_fee_above_the_same_day_maximum_passes(moto):
    assert overnight_fee_error(moto) is None


def test_an_overnight_fee_at_or_below_the_same_day_maximum_is_refused(moto):
    moto.overnight_fee = 33_000
    assert overnight_fee_error(moto).startswith("overnight_fee: ")


def test_a_policy_without_an_overnight_fee_is_not_checked(car):
    assert overnight_fee_error(car) is None
```

In `platform/backend/tests/test_public_minimisation.py`, replace the last line of the
`FORBIDDEN` set, `    "entry_ts", "exit_ts", "node_id", "user", "username",`, with:

```python
    "entry_ts", "exit_ts", "node_id", "user", "username",
    # Plan 2b: registered tags and their owners (spec 2026-09-17 section 4.3).
    "owner_name", "owner_ref", "registered_card_uid", "registered_plate", "card_kind",
```

- [ ] **Step 7: Run them and watch them fail**

Run: `PYTEST tests/test_fee.py tests/test_public_minimisation.py`
Expected: FAIL with `ImportError: cannot import name 'overnight_fee_error'`.

- [ ] **Step 8: Add the fee helpers**

In `platform/backend/app/services/fee.py`:

1. Replace the imports block (from `import math` through
   `from ..models.base import LOT_TZ`) with:

```python
import math
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from sp_schemas import FeeMode, NightBasis
from sp_schemas.api import FeePolicyIn

from ..models import FeePolicy
from ..models.base import LOT_TZ
```

2. After the `FeeResult` dataclass, add:

```python
#: Any fixed day serves: the tariff has no date or weekday rules, and Vietnam has
#: no daylight saving.
_REFERENCE_DAY = date(2026, 1, 5)


def policy_row(body: FeePolicyIn) -> FeePolicy:
    """An unsaved FeePolicy from a validated request. A block policy's flat_fee
    is stored as 0, because the column is NOT NULL."""
    fields = body.model_dump()
    fields["flat_fee"] = fields["flat_fee"] or 0
    return FeePolicy(**fields)


def same_day_max_fee(policy: FeePolicy) -> int:
    """The most a policy charges for a stay that does not cross midnight.

    Fees never fall as the exit moves later, so the maximum is a stay that leaves
    at 23:59:59 lot time; this tries every entry minute of the day.
    """
    last_exit = datetime.combine(_REFERENCE_DAY, time(23, 59, 59), tzinfo=LOT_TZ)
    midnight = datetime.combine(_REFERENCE_DAY, time(0, 0), tzinfo=LOT_TZ)
    return max(
        compute_fee(midnight + timedelta(minutes=minute), last_exit, policy).fee
        for minute in range(24 * 60)
    )


def overnight_fee_error(policy: FeePolicy) -> str | None:
    """Spec 2026-09-09 section 5.1: leaving a vehicle overnight must cost more than
    collecting it late the same evening, or the pricing works against its own
    curfew. None when the policy is fine or has no overnight fee."""
    if policy.mode is not FeeMode.FLAT or policy.overnight_fee is None:
        return None
    ceiling = same_day_max_fee(policy)
    if policy.overnight_fee <= ceiling:
        return (
            f"overnight_fee: must be more than {ceiling}, the most a stay that ends "
            "the same day can cost"
        )
    return None
```

- [ ] **Step 9: Rewrite the fee policy endpoints**

In `platform/backend/app/api/v1/admin_misc.py`:

1. Add `from pydantic import ValidationError` after
   `from fastapi import APIRouter, HTTPException, Query, Request, status`. In the
   `from sp_schemas.api import (...)` list, add `FeeQuoteDraft,` after `FeeQuote,`.
   Replace `from ...services.fee import compute_fee` with
   `from ...services.fee import compute_fee, overnight_fee_error, policy_row`.

2. Keep `policies_to_deactivate` as it is. Replace everything after it, from
   `async def _deactivate_same_class_policies(` through the end of `fee_quote`, with:

```python
async def _deactivate_same_class_policies(
    session: DbSession, vehicle_class: VehicleClass | None, keep_id: int | None
) -> list[int]:
    """Switch off the other active policy of this class, and return the ids.

    Flushed on its own, before the saved policy is made active: migration 0004's
    unique index allows one active policy per class at every statement, and one
    flush would order the two UPDATEs by id.
    """
    active = (
        await session.execute(select(FeePolicy).where(FeePolicy.is_active.is_(True)))
    ).scalars().all()
    switched_off = policies_to_deactivate(active, vehicle_class, keep_id)
    for policy in switched_off:
        policy.is_active = False
    await session.flush()
    return [policy.id for policy in switched_off]


def _unprocessable(errors: list[dict]) -> HTTPException:
    """A 422 shaped like FastAPI's own validation errors, so the settings page
    reads both the same way."""
    return HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, errors)


def _check_overnight_fee(policy: FeePolicy) -> None:
    error = overnight_fee_error(policy)
    if error:
        raise _unprocessable([{"loc": ["body", "overnight_fee"], "msg": error, "type": "value_error"}])


@router.get("/settings/fee_policy", response_model=list[FeePolicyOut])
async def list_fee_policies(session: DbSession, user: CurrentUser) -> list[FeePolicyOut]:
    rows = (await session.execute(select(FeePolicy).order_by(FeePolicy.id))).scalars().all()
    return [FeePolicyOut.model_validate(row) for row in rows]


@router.post("/settings/fee_policy", response_model=FeePolicyOut, status_code=201)
async def create_fee_policy(
    body: FeePolicyIn, session: DbSession, user: RequireAdmin, request: Request
) -> FeePolicyOut:
    policy = policy_row(body)
    _check_overnight_fee(policy)
    switched_off: list[int] = []
    if policy.is_active:
        # Exactly one ACTIVE policy per vehicle class; get_active_policy reads
        # "the" active one for a class, falling back to the class-less default.
        switched_off = await _deactivate_same_class_policies(session, policy.vehicle_class, keep_id=None)
    session.add(policy)
    await session.flush()
    await audit(
        session, user, "fee_policy.create", "fee_policy", policy.id,
        {**body.model_dump(mode="json"), "switched_off": switched_off}, request,
    )
    await session.commit()
    return FeePolicyOut.model_validate(policy)


@router.patch("/settings/fee_policy/{policy_id}", response_model=FeePolicyOut)
async def patch_fee_policy(
    policy_id: int,
    body: FeePolicyIn,
    session: DbSession,
    user: RequireAdmin,
    request: Request,
) -> FeePolicyOut:
    """Fields the body leaves out keep their saved values, and the merged policy
    is validated whole. So an older client that sends only the block fields
    cannot turn a flat policy back into a block one."""
    policy = await session.get(FeePolicy, policy_id)
    if policy is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Fee policy not found")
    saved = {name: getattr(policy, name) for name in FeePolicyIn.model_fields}
    try:
        merged = FeePolicyIn.model_validate({**saved, **body.model_dump(exclude_unset=True)})
    except ValidationError as exc:
        raise _unprocessable([
            {"loc": ["body", *error["loc"]], "msg": error["msg"], "type": error["type"]}
            for error in exc.errors()
        ]) from exc
    candidate = policy_row(merged)
    _check_overnight_fee(candidate)
    switched_off: list[int] = []
    if merged.is_active:
        # The class the policy is saved WITH, which a PATCH may have changed.
        switched_off = await _deactivate_same_class_policies(session, merged.vehicle_class, keep_id=policy_id)
    for key, value in merged.model_dump().items():
        setattr(policy, key, value)
    policy.flat_fee = candidate.flat_fee
    await audit(
        session, user, "fee_policy.patch", "fee_policy", policy_id,
        {**body.model_dump(mode="json", exclude_unset=True), "switched_off": switched_off}, request,
    )
    await session.commit()
    return FeePolicyOut.model_validate(policy)


@router.get("/settings/fee_quote", response_model=FeeQuote)
async def fee_quote(
    session: DbSession,
    user: CurrentUser,
    entry_ts: datetime = Query(description="Stay start, ISO 8601 with timezone"),
    exit_ts: datetime = Query(description="Stay end, ISO 8601 with timezone"),
    vehicle_class: VehicleClass | None = Query(default=None),
) -> FeeQuote:
    """What the active policy would charge. The tariff depends on time of day, so
    a duration alone is no longer enough to answer this."""
    policy = await get_active_policy(session, vehicle_class)
    if policy is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No active fee policy")
    try:
        result = compute_fee(entry_ts, exit_ts, policy)
    except ValueError as exc:
        # A naive or mixed-awareness entry_ts/exit_ts: a client error, not a
        # server error - reject it the same way FastAPI itself would reject an
        # unparsable query parameter, rather than letting it surface as a 500.
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    return FeeQuote(
        duration_s=max(0, int((exit_ts - entry_ts).total_seconds())),
        fee=result.fee,
        currency=result.currency,
        policy_id=policy.id,
        breakdown=result.breakdown,
    )


@router.post("/settings/fee_quote", response_model=FeeQuote)
async def fee_quote_draft(body: FeeQuoteDraft, user: CurrentUser) -> FeeQuote:
    """What an UNSAVED policy would charge, so the editor can preview a change
    before saving it (spec 2026-09-17 section 4.5). Nothing is written."""
    policy = policy_row(body.policy)
    try:
        result = compute_fee(body.entry_ts, body.exit_ts, policy)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    return FeeQuote(
        duration_s=max(0, int((body.exit_ts - body.entry_ts).total_seconds())),
        fee=result.fee,
        currency=result.currency,
        policy_id=None,
        breakdown=result.breakdown,
    )
```

- [ ] **Step 10: Add migration 0004**

Create `platform/backend/alembic/versions/0004_registered_tags.py`:

```python
"""Registered tags and one active fee policy per class, enforced in the database.

Spec: docs/superpowers/specs/2026-09-17-sessions-rfid-2b-design.md section 4.7

No columns: plan 1's migration 0002 added cards.kind, cards.vehicle_id, the
vehicle owner fields and every fee policy field. This adds the rules the API
already keeps, so a bug or a hand-written query cannot break them either.

Revision ID: 0004
Revises: 0003
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The API has kept one active policy per class since plan 1, but rows from
    # before it may not. Keep the lowest id of each class, which is the one
    # get_active_policy already bills with, so no charge changes.
    op.execute(
        """
        UPDATE fee_policy SET is_active = FALSE
         WHERE is_active
           AND id NOT IN (
             SELECT min(id) FROM fee_policy WHERE is_active
              GROUP BY COALESCE(vehicle_class, '')
           )
        """
    )
    op.execute(
        "ALTER TABLE cards ADD CONSTRAINT ck_cards_registered_has_vehicle "
        "CHECK (kind <> 'registered' OR vehicle_id IS NOT NULL)"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_cards_registered_vehicle ON cards (vehicle_id) "
        "WHERE kind = 'registered'"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_fee_policy_active_class "
        "ON fee_policy ((COALESCE(vehicle_class, ''))) WHERE is_active"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_fee_policy_active_class")
    op.execute("DROP INDEX IF EXISTS uq_cards_registered_vehicle")
    op.execute("ALTER TABLE cards DROP CONSTRAINT IF EXISTS ck_cards_registered_has_vehicle")
```

- [ ] **Step 11: Keep the seed's reset legal under the new constraint**

In `platform/backend/scripts/seed.py`, `reset()` deletes vehicles before cards. Under
0004 that fails: `cards.vehicle_id` is `ON DELETE SET NULL`, and a registered tag
left with no vehicle breaks the CHECK. Replace these two lines:

```python
    session.execute(delete(Vehicle))
    session.execute(delete(Card))
```

with:

```python
    # Cards first: deleting a vehicle nulls its tag's vehicle_id, which migration
    # 0004's CHECK refuses for a registered tag.
    session.execute(delete(Card))
    session.execute(delete(Vehicle))
```

- [ ] **Step 12: Run the backend suite**

Run: `PYTEST tests`
Expected: PASS. That includes `test_response_models.py`, which checks that every new
field without a table column has a default.

- [ ] **Step 13: Write the database scenarios**

Create `platform/backend/tests/db_scenarios/migration_0004.py`:

```python
"""Migration 0004 against a real PostgreSQL - spec 2026-09-17 section 4.7.

Run with dbx.sh pyrun on an EMPTY throwaway database (dbx.sh reset, no upgrade):
it walks the revisions itself. Never run it against `spl`. Not collected by
pytest: the file name has no test_ prefix.
"""

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from app.config import settings

alembic_cfg = Config("alembic.ini")
engine = create_engine(settings.sync_database_url)


def scalar(sql: str):
    with engine.connect() as db:
        return db.execute(text(sql)).scalar()


def refused(sql: str) -> bool:
    """True when the database rejects the statement with an integrity error."""
    try:
        with engine.begin() as db:
            db.execute(text(sql))
    except IntegrityError:
        return True
    return False


def schema_objects() -> tuple[int, int]:
    indexes = scalar(
        "SELECT count(*) FROM pg_indexes "
        "WHERE indexname IN ('uq_cards_registered_vehicle', 'uq_fee_policy_active_class')"
    )
    checks = scalar("SELECT count(*) FROM pg_constraint WHERE conname = 'ck_cards_registered_has_vehicle'")
    return indexes, checks


# A database from before plan 1's rule can hold two active policies for a class.
command.upgrade(alembic_cfg, "0003")
with engine.begin() as db:
    db.execute(text(
        "INSERT INTO fee_policy (name, vehicle_class, mode, is_active) "
        "VALUES ('Moto A', 'motorbike', 'flat', TRUE), ('Moto B', 'motorbike', 'flat', TRUE)"
    ))

command.upgrade(alembic_cfg, "0004")
with engine.connect() as db:
    active = db.execute(text("SELECT name FROM fee_policy WHERE is_active ORDER BY id")).scalars().all()
# The lowest id of each class stays active: 0001's "Default hourly", and Moto A.
assert active == ["Default hourly", "Moto A"], active
assert schema_objects() == (2, 1), schema_objects()

with engine.begin() as db:
    db.execute(text(
        "INSERT INTO vehicles (plate_norm, first_seen, last_seen) "
        "VALUES ('59F123456', now(), now()), ('51K12345', now(), now())"
    ))
moto = scalar("SELECT id FROM vehicles WHERE plate_norm = '59F123456'")
car = scalar("SELECT id FROM vehicles WHERE plate_norm = '51K12345'")

# A registered tag needs a vehicle.
assert refused("INSERT INTO cards (uid, kind, issued_at) VALUES ('REG9001', 'registered', now())")
# A vehicle has at most one registered tag; guest cards do not count.
assert not refused(f"INSERT INTO cards (uid, kind, vehicle_id, issued_at) VALUES ('REG9002', 'registered', {moto}, now())")
assert refused(f"INSERT INTO cards (uid, kind, vehicle_id, issued_at) VALUES ('REG9003', 'registered', {moto}, now())")
assert not refused(f"INSERT INTO cards (uid, kind, vehicle_id, issued_at) VALUES ('GST9004', 'guest', {moto}, now())")
assert not refused(f"INSERT INTO cards (uid, kind, vehicle_id, issued_at) VALUES ('REG9005', 'registered', {car}, now())")
# One active policy per class, the class-less default included.
assert refused("INSERT INTO fee_policy (name, vehicle_class, mode, is_active) VALUES ('Moto C', 'motorbike', 'flat', TRUE)")
assert refused("INSERT INTO fee_policy (name, is_active) VALUES ('Default 2', TRUE)")
assert not refused("INSERT INTO fee_policy (name, vehicle_class, mode, is_active) VALUES ('Car', 'car', 'flat', TRUE)")
assert not refused("INSERT INTO fee_policy (name, vehicle_class, mode, is_active) VALUES ('Moto D', 'motorbike', 'flat', FALSE)")

command.downgrade(alembic_cfg, "0003")
assert schema_objects() == (0, 0), schema_objects()
command.upgrade(alembic_cfg, "head")
assert schema_objects() == (2, 1), schema_objects()

print("MIGRATION 0004 OK")
```

Create `platform/backend/tests/db_scenarios/fee_policies.py`:

```python
"""The fee policy endpoints against a real PostgreSQL - spec 2026-09-17 section 4.5.

Run with dbx.sh pyrun on a freshly migrated throwaway database, never on `spl`.
The route functions are called directly with a real session: this repository
has no HTTP test client, and the database is what the checks are about.
"""

import asyncio
from datetime import time

from fastapi import HTTPException
from sqlalchemy import func, select

from app.api.v1 import admin_misc
from app.db import WorkerSessionLocal
from app.models import FeePolicy, User
from sp_schemas import FeeMode, UserRole, VehicleClass
from sp_schemas.api import FeePolicyIn, FeeQuoteDraft


ADMIN_ID = 0


def moto(**overrides) -> FeePolicyIn:
    fields = dict(
        name="Motorbike", vehicle_class=VehicleClass.MOTORBIKE, mode=FeeMode.FLAT,
        flat_fee=2_000, night_flat_fee=3_000, night_from=time(18, 0), curfew_at=time(21, 0),
        overtime_block_fee=10_000, overnight_fee=50_000,
    )
    fields.update(overrides)
    return FeePolicyIn(**fields)


async def as_admin(route, *args):
    """Call a route in its own session, as each request has its own. A refused
    call rolls its session back, which expires every object loaded in it, so
    sharing one session across calls would break the next audit()."""
    async with WorkerSessionLocal() as db:
        admin = await db.get(User, ADMIN_ID)
        return await route(*args, db, admin, None)


async def active_names() -> list[str]:
    async with WorkerSessionLocal() as db:
        rows = await db.execute(
            select(FeePolicy.name).where(FeePolicy.is_active.is_(True)).order_by(FeePolicy.id)
        )
        return list(rows.scalars())


async def expect_422(route, *args, field: str) -> None:
    try:
        await as_admin(route, *args)
    except HTTPException as exc:
        assert exc.status_code == 422, exc.detail
        assert any(
            field in (error["loc"][-1], error["msg"].split(":")[0].replace("Value error, ", ""))
            for error in exc.detail
        ), exc.detail
    else:
        raise AssertionError(f"expected a 422 about {field}")


async def main() -> None:
    global ADMIN_ID
    async with WorkerSessionLocal() as db:
        admin = User(username="harness-admin", password_hash="x", role=UserRole.ADMIN)
        db.add(admin)
        await db.commit()
        ADMIN_ID = admin.id

    first = await as_admin(admin_misc.create_fee_policy, moto(name="Moto 1"))
    second = await as_admin(admin_misc.create_fee_policy, moto(name="Moto 2"))
    assert await active_names() == ["Default hourly", "Moto 2"], await active_names()

    # Re-activating the OLDER policy: its id is lower, the statement order that
    # trips the unique index when the switch-off is not flushed first. The body
    # carries only name and is_active; the flat fields survive the merge.
    await as_admin(admin_misc.patch_fee_policy, first.id, FeePolicyIn(name="Moto 1", is_active=True))
    assert await active_names() == ["Default hourly", "Moto 1"], await active_names()
    async with WorkerSessionLocal() as db:
        saved = await db.get(FeePolicy, first.id)
        assert (saved.mode, saved.overnight_fee) == (FeeMode.FLAT, 50_000), saved

    # Moving an active policy to another class switches off THAT class's policy.
    await as_admin(
        admin_misc.create_fee_policy,
        FeePolicyIn(name="Car", vehicle_class=VehicleClass.CAR, mode=FeeMode.FLAT, flat_fee=0),
    )
    await as_admin(
        admin_misc.patch_fee_policy,
        second.id, FeePolicyIn(name="Moto 2 as car", vehicle_class=VehicleClass.CAR, is_active=True),
    )
    assert await active_names() == ["Default hourly", "Moto 1", "Moto 2 as car"], await active_names()

    # The overnight guard, on create and on patch.
    await expect_422(admin_misc.create_fee_policy, moto(name="Cheap night", overnight_fee=33_000), field="overnight_fee")
    await expect_422(admin_misc.patch_fee_policy, first.id, FeePolicyIn(name="Moto 1", overnight_fee=20_000), field="overnight_fee")

    # A merged policy that breaks the flat rules is a 422 naming the field.
    await expect_422(admin_misc.patch_fee_policy, first.id, FeePolicyIn(name="Moto 1", night_from=None), field="night_from")
    assert await active_names() == ["Default hourly", "Moto 1", "Moto 2 as car"], "a refused save changed nothing"

    # A draft quote writes nothing. 20:00 -> 23:30 is 33,000 (spec 2026-09-09 section 5.1).
    async with WorkerSessionLocal() as db:
        before = await db.scalar(select(func.count()).select_from(FeePolicy))
        admin = await db.get(User, ADMIN_ID)
        quote = await admin_misc.fee_quote_draft(
            FeeQuoteDraft(policy=moto(), entry_ts="2026-09-17T20:00:00+07:00", exit_ts="2026-09-17T23:30:00+07:00"),
            admin,
        )
        assert (quote.fee, quote.policy_id) == (33_000, None), quote
        assert await db.scalar(select(func.count()).select_from(FeePolicy)) == before

    print("FEE POLICIES OK")


asyncio.run(main())
```

- [ ] **Step 14: Run both scenarios**

Run the migration scenario on an empty database, skipping the upgrade:

```bash
bash D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/.superpowers/sdd/2026-09-17-sessions-rfid-2b/harness/dbx.sh reset
bash D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/.superpowers/sdd/2026-09-17-sessions-rfid-2b/harness/dbx.sh pyrun < D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/platform/backend/tests/db_scenarios/migration_0004.py
```

Expected: the last line is `MIGRATION 0004 OK`.

Then: `SCENARIO fee_policies`
Expected: the last line is `FEE POLICIES OK`.

- [ ] **Step 15: The five gates**

Run gates 1–5. Expected:
- gate 1 prints nothing
- gates 2, 3 and 5 pass
- gate 4 changes `api.d.ts`, with the new models and the `POST /api/v1/settings/fee_quote` operation

- [ ] **Step 16: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b add platform/shared/sp_schemas/sp_schemas/enums.py platform/shared/sp_schemas/sp_schemas/api.py platform/shared/sp_schemas/tests/test_api_models.py platform/backend/alembic/versions/0004_registered_tags.py platform/backend/app/services/fee.py platform/backend/app/api/v1/admin_misc.py platform/backend/scripts/seed.py platform/backend/tests/test_fee.py platform/backend/tests/test_public_minimisation.py platform/backend/tests/db_scenarios/migration_0004.py platform/backend/tests/db_scenarios/fee_policies.py platform/frontend/src/types/api.d.ts
git -C D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b commit -m "feat: per-class fee policy API, registered-tag contracts and migration 0004"
```

---
### Task 2: Session engine: class from the lane, capacity per class, registered tags

Spec §3.1–§3.5, §9.

**Files:**
- Create: `platform/backend/app/services/session_rules.py`
- Modify: `platform/backend/app/services/fee.py` (add `choose_policy`)
- Replace: `platform/backend/app/services/session_engine.py` (whole file below)
- Modify: `platform/backend/app/services/ingestor.py` (`_free_slot_count` and its two callers)
- Modify: `platform/backend/app/services/scheduler.py` (`SLOW_TICK_S` comment, `slow_loop`)
- Modify: `platform/backend/app/config.py` (one setting)
- Modify: `platform/backend/scripts/seed.py` (`active_policy_for`)
- Create: `platform/backend/tests/test_session_rules.py`, `platform/backend/tests/db_scenarios/engine.py`

**Interfaces:**
- Consumes: `AlertKind.TAG_VEHICLE_MISMATCH` (Task 1); migration 0004 (Task 1). The
  scenario needs the index to exist, not the rules.
- Produces:
  - `app.services.session_rules`:
    - `lane_class(config: dict | None) -> VehicleClass | None`
    - `class_needs_review(lane, reported) -> bool`
    - `free_for_class(snapshot: dict, vehicle_class: VehicleClass | None) -> int`
    - `tag_mismatch_at_entry(card_kind, tag_plate, entry_plate) -> bool`
    - `exit_comparison_plate(entry_plate, card_kind, tag_plate) -> str | None`
    - `exit_mismatch(expected, exit_plate) -> bool`
  - `app.services.fee.choose_policy(active: Iterable[FeePolicy], vehicle_class) -> FeePolicy | None`
  - `session_engine`:
    - `on_gate_event(session, ev, snapshot: dict)` and
      `on_card_event(session, ev, snapshot: dict)`: the third argument is now the
      availability snapshot, not an int
    - `finalise(session, ps, at, status, *, charge: bool = True)`
    - `sweep_open_sim_sessions(session) -> int`
  - Admin events `session_pending`, `session_open` and `session_closed` gain
    `vehicle_class` and `card_kind`. `session_mismatch` gains `expected_plate`,
    `vehicle_class` and `card_kind`.
  - `settings.sim_open_session_max_h` (default 2).

- [ ] **Step 1: Write the failing rule tests**

Create `platform/backend/tests/test_session_rules.py`:

```python
"""The session engine's pure decisions - spec 2026-09-17 sections 3.1-3.3 and 3.5."""

import inspect

import pytest

from app.models import FeePolicy
from app.services import scheduler
from app.services.fee import choose_policy
from app.services.session_rules import (
    class_needs_review,
    exit_comparison_plate,
    exit_mismatch,
    free_for_class,
    lane_class,
    tag_mismatch_at_entry,
)
from sp_schemas import CardKind, FeeMode, VehicleClass

MOTO, CAR = VehicleClass.MOTORBIKE, VehicleClass.CAR
TAG, GUEST = CardKind.REGISTERED, CardKind.GUEST


@pytest.mark.parametrize(
    ("config", "expected"),
    [
        ({"accepts": "motorbike", "direction": "entry"}, MOTO),
        ({"accepts": "car"}, CAR),
        ({"direction": "entry"}, None),
        ({"accepts": "bicycle"}, None),
        ({"accepts": 3}, None),
        ({"accepts": ["car"]}, None),
        (None, None),
    ],
)
def test_the_lane_class_comes_from_the_gate_config(config, expected):
    assert lane_class(config) is expected


def test_an_agreeing_or_silent_node_needs_no_review():
    assert not class_needs_review(MOTO, MOTO)
    assert not class_needs_review(MOTO, None)


def test_a_disagreeing_node_or_a_lane_without_a_class_needs_review():
    assert class_needs_review(MOTO, CAR)
    assert class_needs_review(None, None)
    assert class_needs_review(None, MOTO)


SNAPSHOT = {
    "free": 7,
    "classes": [
        {"vehicle_class": "motorbike", "total": 50, "free": 0, "occupied": 48, "unknown": 2},
        {"vehicle_class": "car", "total": 10, "free": 7, "occupied": 3, "unknown": 0},
    ],
}


def test_capacity_is_the_free_count_of_the_lanes_own_class():
    assert free_for_class(SNAPSHOT, MOTO) == 0
    assert free_for_class(SNAPSHOT, CAR) == 7


def test_capacity_falls_back_to_the_whole_lot():
    assert free_for_class(SNAPSHOT, None) == 7
    assert free_for_class({"free": 4, "classes": []}, MOTO) == 4
    assert free_for_class({"free": 4}, CAR) == 4


@pytest.mark.parametrize(
    ("kind", "tag_plate", "entry_plate", "flagged"),
    [
        (GUEST, None, "59F123456", False),
        (GUEST, None, None, False),
        (None, None, "59F123456", False),
        (TAG, "59F123456", "59F123456", False),
        (TAG, "59F123456", "59K765432", True),
        (TAG, "59F123456", None, False),
    ],
)
def test_a_tag_on_another_vehicle_is_flagged_at_entry(kind, tag_plate, entry_plate, flagged):
    assert tag_mismatch_at_entry(kind, tag_plate, entry_plate) is flagged


@pytest.mark.parametrize(
    ("entry_plate", "kind", "tag_plate", "expected"),
    [
        ("59K100001", TAG, "59F123456", "59K100001"),  # the entry plate wins, even over a tag
        ("59K100001", GUEST, None, "59K100001"),
        (None, TAG, "59F123456", "59F123456"),  # no entry plate: the tag's plate
        (None, GUEST, None, None),  # nothing to compare with
        (None, None, None, None),
    ],
)
def test_the_exit_compares_with_the_entry_plate_then_the_tag(entry_plate, kind, tag_plate, expected):
    assert exit_comparison_plate(entry_plate, kind, tag_plate) == expected


@pytest.mark.parametrize(
    ("expected", "exit_plate", "held"),
    [
        ("59F123456", "59F123456", False),
        ("59F123456", "59K765432", True),
        ("59F123456", None, False),
        (None, "59K765432", False),
    ],
)
def test_only_two_read_plates_that_differ_hold_the_barrier(expected, exit_plate, held):
    assert exit_mismatch(expected, exit_plate) is held


def _policy(id: int, vehicle_class: VehicleClass | None) -> FeePolicy:
    return FeePolicy(
        id=id, name=f"policy-{id}", vehicle_class=vehicle_class, mode=FeeMode.FLAT,
        flat_fee=0, currency="VND", is_active=True,
    )


def test_a_class_is_billed_on_its_own_policy_first():
    default, moto, car = _policy(1, None), _policy(2, MOTO), _policy(3, CAR)
    assert choose_policy([car, default, moto], MOTO) is moto


def test_a_class_without_a_policy_falls_back_to_the_class_less_default():
    default, moto = _policy(1, None), _policy(2, MOTO)
    assert choose_policy([moto, default], CAR) is default


def test_a_class_is_never_billed_on_another_class_policy():
    assert choose_policy([_policy(2, MOTO)], CAR) is None


def test_a_session_without_a_class_uses_only_the_default():
    moto, default = _policy(2, MOTO), _policy(5, None)
    assert choose_policy([moto, default], None) is default
    assert choose_policy([moto], None) is None


def test_the_simulated_session_sweep_runs_before_the_card_sweep():
    """Section 3.5: a simulated card is released before sweep_cards_not_returned
    could block it, so the order inside the slow loop matters."""
    source = inspect.getsource(scheduler.slow_loop)
    assert source.index("sweep_open_sim_sessions") < source.index("sweep_cards_not_returned")
```

- [ ] **Step 2: Run them and watch them fail**

Run: `PYTEST tests/test_session_rules.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.services.session_rules'`.

- [ ] **Step 3: Write the rules**

Create `platform/backend/app/services/session_rules.py`:

```python
"""The session engine's decisions, as pure functions - spec 2026-09-17 section 3.

No database, no MQTT and no clock, so tests/test_session_rules.py pins every
case. session_engine gathers the facts (the gate's config, the availability
snapshot, the card and its vehicle) and acts on the answers.
"""

from sp_schemas.enums import CardKind, VehicleClass
from sp_schemas.plate import plates_match


def lane_class(config: dict | None) -> VehicleClass | None:
    """The class a gate lane admits, from nodes.config.accepts (decision B6).

    None when the gate has no config or an invalid one. The session then has no
    class, needs review, and is billed on the class-less default policy.
    """
    try:
        return VehicleClass((config or {}).get("accepts"))
    except (TypeError, ValueError):
        return None


def class_needs_review(lane: VehicleClass | None, reported: VehicleClass | None) -> bool:
    """A lane with no class, or a node reporting a class other than its lane's,
    needs a human. The lane's class is kept either way: a node's claim is never
    trusted over the lane it is mounted on."""
    return lane is None or (reported is not None and reported is not lane)


def free_for_class(snapshot: dict, vehicle_class: VehicleClass | None) -> int:
    """Free bays for this lane's class, from the availability snapshot.

    The lot-wide count is used when the lane has no class or the snapshot has no
    entry for it. UNKNOWN is never free: availability.summarise already left it
    out of both counts.
    """
    if vehicle_class is not None:
        for entry in snapshot.get("classes") or []:
            if entry.get("vehicle_class") == vehicle_class.value:
                return int(entry.get("free", 0))
    return int(snapshot.get("free", 0))


def tag_mismatch_at_entry(
    card_kind: CardKind | None, tag_plate: str | None, entry_plate: str | None
) -> bool:
    """A registered tag on a vehicle whose plate was read and is not the tag's.
    Flag it and alert; the barrier still opens (FR-1.5)."""
    return (
        card_kind is CardKind.REGISTERED
        and tag_plate is not None
        and entry_plate is not None
        and not plates_match(entry_plate, tag_plate)
    )


def exit_comparison_plate(
    entry_plate: str | None, card_kind: CardKind | None, tag_plate: str | None
) -> str | None:
    """What the exit plate must match (decision B4): the entry plate when one was
    read, otherwise a registered tag's plate, otherwise nothing."""
    if entry_plate:
        return entry_plate
    if card_kind is CardKind.REGISTERED:
        return tag_plate
    return None


def exit_mismatch(expected: str | None, exit_plate: str | None) -> bool:
    """FR-4.5: hold the barrier only when both plates were read and differ. A
    missing plate is an unknown, never a mismatch."""
    return bool(expected and exit_plate and not plates_match(expected, exit_plate))
```

In `platform/backend/app/services/fee.py`, change `from dataclasses import dataclass` to
`from collections.abc import Iterable` followed by `from dataclasses import dataclass`.
Change `from sp_schemas import FeeMode, NightBasis` to
`from sp_schemas import FeeMode, NightBasis, VehicleClass`. After `overnight_fee_error`,
add:

```python
def choose_policy(active: Iterable[FeePolicy], vehicle_class: VehicleClass | None) -> FeePolicy | None:
    """Which active policy bills a session: its class's own, else the class-less
    default, else none - never another class's (spec 2026-09-17 section 3.1).
    The lowest id wins a tie; migration 0004 leaves at most one per class."""
    ordered = sorted(active, key=lambda policy: policy.id or 0)
    if vehicle_class is not None:
        for policy in ordered:
            if policy.vehicle_class == vehicle_class:
                return policy
    for policy in ordered:
        if policy.vehicle_class is None:
            return policy
    return None
```

- [ ] **Step 4: Run the rule tests**

Run: `PYTEST tests/test_session_rules.py`
Expected: PASS, except `test_the_simulated_session_sweep_runs_before_the_card_sweep`.
That one fails with `ValueError: substring not found` until Step 6 wires the sweep.

- [ ] **Step 5: Rewrite the session engine**

Replace the whole of `platform/backend/app/services/session_engine.py` with:

```python
"""Session lifecycle - doc 01 sections 4.4, 4.5 and 5.1.

    NONE --create--> PENDING --bind card--> OPEN --exit+card--> CLOSED
                        |                     |
                 60 s timeout          operator force-close
                        v                     v
                    ABANDONED           FORCE_CLOSED

Two rules dominate this file:

  * A model must never gate the barrier (FR-1.5). Every path where inference
    failed still ends with the arm going up and needs_review set.
  * The session is created BEFORE the card is read, then bound (AD-8). The card
    UID does not exist at capture time, so a single insert is impossible.

Plan 2b (spec 2026-09-17 section 3): a session takes its class from its gate
lane, entry is checked against that class's free bays, and a registered tag
verifies the vehicle at both barriers. The decisions are pure functions in
session_rules; this module gathers the facts and acts on the answers.
"""

import logging
from datetime import datetime, timedelta, timezone

from sp_schemas.enums import (
    AlertKind,
    AlertSeverity,
    CardKind,
    CardStatus,
    Direction,
    GateAction,
    RejectReason,
    SessionStatus,
    VehicleClass,
)
from sp_schemas.ids import uuid7
from sp_schemas.mqtt import CardEvent, GateCommand, GateEvent
from sp_schemas.plate import format_plate, normalise_plate
from sp_schemas import topics
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..core import bus
from ..core.mqtt import mqtt
from ..models import Card, Detection, FeePolicy, Node, ParkingSession, Vehicle
from . import linker
from .alerts import raise_alert
from .fee import choose_policy, compute_fee
from .session_rules import (
    class_needs_review,
    exit_comparison_plate,
    exit_mismatch,
    free_for_class,
    lane_class,
    tag_mismatch_at_entry,
)

log = logging.getLogger(__name__)


def _utc(ts: datetime | None) -> datetime:
    if ts is None:
        return datetime.now(timezone.utc)
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def _value(member: VehicleClass | CardKind | None) -> str | None:
    """An enum's value for an admin event, or None."""
    return member.value if member is not None else None


async def send_gate_command(
    gate_id: str, action: GateAction, reason: str, session_id: int | None = None
) -> None:
    cmd = GateCommand(
        event_id=uuid7(),
        ts=datetime.now(timezone.utc),
        action=action,
        reason=reason,
        auto_close_s=settings.barrier_auto_close_s if action is GateAction.OPEN else None,
        session_id=session_id,
    )
    await mqtt.publish(topics.gate_cmd(gate_id), cmd, qos=1)
    log.info(
        "gate command",
        extra={"gate_id": gate_id, "action": action.value, "reason": reason},
    )


async def get_active_policy(
    session: AsyncSession, vehicle_class: VehicleClass | None = None
) -> FeePolicy | None:
    """The active policy for this class, else the class-less default, else none.

    Never another class's policy: with the car policy switched off, a car used to
    be billed on the motorbike tariff (spec 2026-09-17 section 3.1).
    """
    rows = (
        await session.execute(select(FeePolicy).where(FeePolicy.is_active.is_(True)))
    ).scalars().all()
    return choose_policy(rows, vehicle_class)


async def _lane(session: AsyncSession, gate_id: str) -> VehicleClass | None:
    """The class this gate lane admits (decision B6). The seed copies it into
    nodes.config from lot_geometry.GATES."""
    node = await session.get(Node, gate_id)
    return lane_class(node.config if node is not None else None)


async def _tag_plate(session: AsyncSession, card: Card | None) -> str | None:
    """A registered tag's plate, or None for a guest card or no card."""
    if card is None or card.kind is not CardKind.REGISTERED or card.vehicle_id is None:
        return None
    vehicle = await session.get(Vehicle, card.vehicle_id)
    return vehicle.plate_norm if vehicle is not None else None


def _full_message(gate_id: str, lane: VehicleClass | None) -> str:
    what = f"no free {lane.value} bay" if lane is not None else "lot full"
    return f"Entry refused at {gate_id}: {what}"


async def _upsert_vehicle(
    session: AsyncSession, ev: GateEvent, lane: VehicleClass | None
) -> int | None:
    """Maintain the vehicle registry (FR-8.4).

    Flags a vehicle whose type or colour has changed between visits. That is a
    data-quality signal for the report, not a fraud alarm: a silver car in
    evening light genuinely reads as grey. A vehicle with no class takes its
    lane's (spec 2026-09-17 section 3.1).
    """
    plate_norm = normalise_plate(ev.plate_norm or ev.plate_text)
    if not plate_norm:
        return None

    now = _utc(ev.ts)
    vehicle = (
        await session.execute(select(Vehicle).where(Vehicle.plate_norm == plate_norm))
    ).scalars().first()

    if vehicle is None:
        vehicle = Vehicle(
            plate_norm=plate_norm,
            plate_text=ev.plate_text or format_plate(plate_norm),
            vehicle_class=lane,
            vehicle_type=ev.vehicle_type,
            color_name=ev.color_name,
            color_hex=ev.color_hex,
            first_seen=now,
            last_seen=now,
            visit_count=1,
        )
        session.add(vehicle)
        await session.flush()
        return vehicle.id

    if ev.direction is Direction.ENTRY:
        vehicle.visit_count += 1
    vehicle.last_seen = now
    if vehicle.vehicle_class is None:
        vehicle.vehicle_class = lane
    if ev.vehicle_type and vehicle.vehicle_type and ev.vehicle_type != vehicle.vehicle_type:
        vehicle.inconsistent = True
    if ev.color_name and vehicle.color_name and ev.color_name != vehicle.color_name:
        vehicle.inconsistent = True
    vehicle.vehicle_type = ev.vehicle_type or vehicle.vehicle_type
    vehicle.color_name = ev.color_name or vehicle.color_name
    vehicle.color_hex = ev.color_hex or vehicle.color_hex
    return vehicle.id


async def record_detection(session: AsyncSession, ev: GateEvent) -> bool:
    """Persist the capture. Returns False if this event_id was already stored.

    The (ts, event_id) primary key makes this the database-level idempotency
    guard: even with Redis down, replaying a gate event cannot create a second
    session (Phase 3 DoD).
    """
    stmt = (
        pg_insert(Detection.__table__)
        .values(
            ts=_utc(ev.ts),
            event_id=ev.event_id,
            gate_id=ev.node_id,
            direction=ev.direction.value,
            plate_text=ev.plate_text,
            plate_norm=normalise_plate(ev.plate_norm or ev.plate_text),
            plate_conf=ev.plate_conf,
            vehicle_type=ev.vehicle_type.value if ev.vehicle_type else None,
            type_conf=ev.type_conf,
            color_name=ev.color_name.value if ev.color_name else None,
            color_hex=ev.color_hex,
            image_ref=ev.image_ref,
            sim=ev.sim,
        )
        .on_conflict_do_nothing(index_elements=["ts", "event_id"])
        .returning(Detection.__table__.c.event_id)
    )
    return (await session.execute(stmt)).first() is not None


async def on_gate_event(session: AsyncSession, ev: GateEvent, snapshot: dict) -> None:
    """A capture burst finished at a gate. `snapshot` is the availability
    snapshot the capacity check reads."""
    fresh = await record_detection(session, ev)
    if not fresh:
        log.info("duplicate gate event dropped", extra={"event_id": str(ev.event_id)})
        return

    if ev.direction is Direction.EXIT:
        # The exit flow is driven by the card, not by the plate. The detection is
        # persisted above and looked up when the driver taps.
        await session.commit()
        return

    await _create_pending(session, ev, snapshot)


async def _create_pending(session: AsyncSession, ev: GateEvent, snapshot: dict) -> None:
    lane = await _lane(session, ev.node_id)
    plate_norm = normalise_plate(ev.plate_norm or ev.plate_text)
    needs_review = (
        ev.needs_review or plate_norm is None or class_needs_review(lane, ev.vehicle_class)
    )

    vehicle_id = await _upsert_vehicle(session, ev, lane)
    ps = ParkingSession(
        vehicle_id=vehicle_id,
        plate_in=plate_norm,
        plate_in_conf=ev.plate_conf,
        plate_in_original=plate_norm,
        vehicle_class=lane,
        vehicle_type=ev.vehicle_type,
        color_name=ev.color_name,
        color_hex=ev.color_hex,
        entry_gate=ev.node_id,
        status=SessionStatus.PENDING,
        needs_review=needs_review,
        sim=ev.sim,
        image_in_ref=ev.image_ref,
        plate_crop_in_ref=ev.plate_crop_ref,
        created_at=_utc(ev.ts),
    )
    session.add(ps)
    await session.flush()

    await session.execute(
        update(Detection.__table__)
        .where(Detection.__table__.c.event_id == ev.event_id)
        .values(session_id=ps.id)
    )

    # Capacity gate (doc 01 section 4.2 item 5), per class since plan 2b: refuse
    # entry rather than admit a vehicle that then circles the lot forever.
    if free_for_class(snapshot, lane) <= 0:
        ps.status = SessionStatus.ABANDONED
        await raise_alert(
            session,
            AlertKind.REJECTED_FULL,
            AlertSeverity.WARNING,
            _full_message(ev.node_id, lane),
            entity="session",
            entity_id=str(ps.id),
        )
        await session.commit()
        log.info("entry rejected, full", extra={"gate_id": ev.node_id})
        return

    await session.commit()
    log.info(
        "session pending",
        extra={
            "session_id": ps.id,
            "plate": plate_norm,
            "needs_review": needs_review,
            "gate_id": ev.node_id,
        },
    )
    await bus.publish(
        bus.CH_ADMIN,
        {
            "type": "session_pending",
            "data": {
                "session_id": ps.id,
                "gate_id": ev.node_id,
                "plate": format_plate(plate_norm),
                "vehicle_class": _value(lane),
                "card_kind": None,
                "vehicle_type": ev.vehicle_type.value if ev.vehicle_type else None,
                "color_name": ev.color_name.value if ev.color_name else None,
                "color_hex": ev.color_hex,
                "image_ref": ev.image_ref,
                "needs_review": needs_review,
                "ts": _utc(ev.ts).isoformat(),
            },
        },
    )


async def on_card_event(session: AsyncSession, ev: CardEvent, snapshot: dict) -> None:
    if ev.direction is Direction.ENTRY:
        await _bind_entry(session, ev, snapshot)
    else:
        await _close_exit(session, ev)


async def _reject(
    session: AsyncSession, ev: CardEvent, reason: RejectReason, kind: AlertKind, message: str
) -> None:
    await raise_alert(session, kind, AlertSeverity.WARNING, message, "card", ev.card_uid)
    await session.commit()
    await bus.publish(
        bus.CH_ADMIN,
        {
            "type": "gate_reject",
            "data": {
                "gate_id": ev.node_id,
                "card_uid": ev.card_uid,
                "reason": reason.value,
                "ts": _utc(ev.ts).isoformat(),
            },
        },
    )
    log.info("gate rejected", extra={"reason": reason.value, "card_uid": ev.card_uid})


async def _bind_entry(session: AsyncSession, ev: CardEvent, snapshot: dict) -> None:
    lane = await _lane(session, ev.node_id)
    card = (
        await session.execute(select(Card).where(Card.uid == ev.card_uid))
    ).scalars().first()

    if card is not None and card.status is CardStatus.BLOCKED:
        await _reject(
            session, ev, RejectReason.CARD_BLOCKED, AlertKind.CARD_BLOCKED,
            f"Blocked card {ev.card_uid} presented at {ev.node_id}",
        )
        return

    # Anti-passback (FR-2.2): a UID already inside an OPEN session was never
    # returned, and accepting it would corrupt the session table.
    duplicate = (
        await session.execute(
            select(ParkingSession.id).where(
                ParkingSession.card_uid == ev.card_uid,
                ParkingSession.status == SessionStatus.OPEN,
            )
        )
    ).scalars().first()
    if duplicate is not None:
        await _reject(
            session, ev, RejectReason.DUPLICATE_CARD, AlertKind.DUPLICATE_CARD,
            f"Card {ev.card_uid} is already bound to open session {duplicate}",
        )
        return

    if free_for_class(snapshot, lane) <= 0:
        await _reject(
            session, ev, RejectReason.LOT_FULL, AlertKind.REJECTED_FULL,
            _full_message(ev.node_id, lane),
        )
        return

    ps = await _find_pending(session, ev)
    if ps is None:
        # No capture matched - the plate pipeline may be down entirely. FR-1.5
        # still requires the driver to get in, so open a session with no plate.
        # The lane still gives it a class: a card event carries none.
        ps = ParkingSession(
            entry_gate=ev.node_id,
            vehicle_class=lane,
            status=SessionStatus.PENDING,
            needs_review=True,
            sim=ev.sim,
            created_at=_utc(ev.ts),
        )
        session.add(ps)
        await session.flush()
        log.warning(
            "card with no pending session, opening with UNKNOWN plate",
            extra={"gate_id": ev.node_id, "card_uid": ev.card_uid},
        )

    if card is None:
        # An unknown UID is a guest card; registered tags come only from the
        # admin API (spec 2026-09-17 section 3.3).
        card = Card(uid=ev.card_uid, status=CardStatus.AVAILABLE)
        session.add(card)

    ps.card_uid = ev.card_uid
    ps.status = SessionStatus.OPEN
    ps.entry_ts = _utc(ev.ts)
    card.status = CardStatus.IN_USE

    tag_plate = await _tag_plate(session, card)
    if tag_mismatch_at_entry(card.kind, tag_plate, ps.plate_in):
        # Flagged for review, and the barrier still opens (FR-1.5).
        ps.mismatch_flag = True
        ps.needs_review = True
        await raise_alert(
            session,
            AlertKind.TAG_VEHICLE_MISMATCH,
            AlertSeverity.WARNING,
            f"Registered tag {card.uid} belongs to {format_plate(tag_plate)} "
            f"but entered on {format_plate(ps.plate_in)} (session {ps.id})",
            "session",
            str(ps.id),
        )
    await session.commit()

    await send_gate_command(ev.node_id, GateAction.OPEN, "session_opened", ps.id)
    await bus.publish(
        bus.CH_ADMIN,
        {
            "type": "session_open",
            "data": {
                "session_id": ps.id,
                "card_uid": ev.card_uid,
                "gate_id": ev.node_id,
                "plate": format_plate(ps.plate_in),
                "vehicle_class": _value(ps.vehicle_class),
                "card_kind": _value(card.kind),
                "needs_review": ps.needs_review,
                "ts": _utc(ev.ts).isoformat(),
            },
        },
    )
    log.info("session open", extra={"session_id": ps.id, "card_uid": ev.card_uid})


async def _find_pending(session: AsyncSession, ev: CardEvent) -> ParkingSession | None:
    """Resolve which capture this tap belongs to.

    The gate node cannot know the id the server minted, so session_id is honoured
    when present and otherwise the newest PENDING session at this gate inside the
    abandonment window is used.
    """
    if ev.session_id is not None:
        ps = await session.get(ParkingSession, ev.session_id)
        if ps is not None and ps.status is SessionStatus.PENDING:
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
        )
    ).scalars().first()


async def _latest_exit_detection(
    session: AsyncSession, gate_id: str, at: datetime
) -> Detection | None:
    """The plate read for the car currently at the exit arm.

    Looked up from the detections hypertable rather than held in memory, so a
    backend restart between the capture and the card tap does not lose it.
    """
    window = at - timedelta(seconds=120)
    return (
        await session.execute(
            select(Detection)
            .where(
                Detection.gate_id == gate_id,
                Detection.direction == Direction.EXIT.value,
                Detection.ts >= window,
                Detection.ts <= at + timedelta(seconds=30),
            )
            .order_by(Detection.ts.desc())
            .limit(1)
        )
    ).scalars().first()


async def _close_exit(session: AsyncSession, ev: CardEvent) -> None:
    ps = (
        await session.execute(
            select(ParkingSession).where(
                ParkingSession.card_uid == ev.card_uid,
                ParkingSession.status == SessionStatus.OPEN,
            )
        )
    ).scalars().first()

    if ps is None:
        await _reject(
            session, ev, RejectReason.NO_OPEN_SESSION, AlertKind.UNKNOWN_CARD,
            f"Card {ev.card_uid} presented at exit with no open session",
        )
        return

    now = _utc(ev.ts)
    detection = await _latest_exit_detection(session, ev.node_id, now)
    if detection is not None:
        ps.plate_out = detection.plate_norm
        ps.plate_out_conf = detection.plate_conf
        ps.image_out_ref = detection.image_ref
        detection.session_id = ps.id

    ps.exit_gate = ev.node_id

    card = await session.get(Card, ps.card_uid)
    card_kind = card.kind if card is not None else None
    expected = exit_comparison_plate(ps.plate_in, card_kind, await _tag_plate(session, card))

    # FR-4.5 with decision B4: an exit plate that differs from the entry plate -
    # or, when no entry plate was read, from a registered tag's plate - holds the
    # barrier for a manual release. A missing plate on either side is an unknown,
    # not a mismatch: treating it as one would strand every driver whenever a
    # camera is dirty.
    if exit_mismatch(expected, ps.plate_out):
        ps.mismatch_flag = True
        ps.needs_review = True
        source = "entered as" if ps.plate_in else "its tag is registered to"
        await raise_alert(
            session,
            AlertKind.PLATE_MISMATCH,
            AlertSeverity.CRITICAL,
            f"Plate mismatch on session {ps.id}: {source} {format_plate(expected)}, "
            f"leaving as {format_plate(ps.plate_out)}",
            "session",
            str(ps.id),
        )
        await session.commit()
        await bus.publish(
            bus.CH_ADMIN,
            {
                "type": "session_mismatch",
                "data": {
                    "session_id": ps.id,
                    "gate_id": ev.node_id,
                    "plate_in": format_plate(ps.plate_in),
                    "expected_plate": format_plate(expected),
                    "plate_out": format_plate(ps.plate_out),
                    "vehicle_class": _value(ps.vehicle_class),
                    "card_kind": _value(card_kind),
                    "ts": now.isoformat(),
                },
            },
        )
        log.warning("plate mismatch, barrier held", extra={"session_id": ps.id})
        return

    await finalise(session, ps, now, SessionStatus.CLOSED)
    await send_gate_command(ev.node_id, GateAction.OPEN, "session_closed", ps.id)


async def finalise(
    session: AsyncSession,
    ps: ParkingSession,
    at: datetime,
    status: SessionStatus,
    *,
    charge: bool = True,
) -> None:
    """Close a session: duration, fee, card released. Shared by the normal exit
    path, the operator's manual release and force-close, and the sweep for
    simulated sessions left open, which charges nothing (charge=False)."""
    entry = _utc(ps.entry_ts or ps.created_at)
    duration = max(0, int((at - entry).total_seconds()))
    ps.exit_ts = at
    ps.duration_s = duration
    ps.status = status

    if charge:
        policy = await get_active_policy(session, ps.vehicle_class)
        if policy is not None:
            ps.fee = compute_fee(entry, at, policy).fee

    card_kind = None
    if ps.card_uid:
        card = await session.get(Card, ps.card_uid)
        if card is not None:
            card_kind = card.kind
            if card.status is CardStatus.IN_USE:
                card.status = CardStatus.AVAILABLE

    await session.commit()
    await bus.publish(
        bus.CH_ADMIN,
        {
            "type": "session_closed",
            "data": {
                "session_id": ps.id,
                "card_uid": ps.card_uid,
                "plate": format_plate(ps.plate_in),
                "vehicle_class": _value(ps.vehicle_class),
                "card_kind": _value(card_kind),
                "duration_s": duration,
                "fee": ps.fee,
                "status": status.value,
                "ts": at.isoformat(),
            },
        },
    )
    log.info(
        "session closed",
        extra={"session_id": ps.id, "duration_s": duration, "fee": ps.fee, "status": status.value},
    )


async def sweep_abandoned(session: AsyncSession) -> int:
    """FR-4.3: a PENDING session with no card within 60 s becomes ABANDONED.

    This is also how a car that approached the gate and drove off is detected.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=settings.pending_session_timeout_s)
    stale = (
        await session.execute(
            select(ParkingSession).where(
                ParkingSession.status == SessionStatus.PENDING,
                ParkingSession.created_at < cutoff,
            )
        )
    ).scalars().all()
    for ps in stale:
        ps.status = SessionStatus.ABANDONED
        await raise_alert(
            session,
            AlertKind.SESSION_ABANDONED,
            AlertSeverity.INFO,
            f"Session {ps.id} abandoned: no card presented within "
            f"{settings.pending_session_timeout_s} s",
            "session",
            str(ps.id),
        )
    if stale:
        await session.commit()
        log.info("abandoned sessions swept", extra={"count": len(stale)})
    return len(stale)


async def sweep_open_sim_sessions(session: AsyncSession) -> int:
    """Spec 2026-09-17 section 3.5: close simulated sessions whose vehicle is gone.

    A held exit released from the Gates card, a mock that gave up on a hold, or a
    mock restart leaves the session OPEN. Unattended, sweep_cards_not_returned
    would then block each of those cards a day later. Closed the way an
    operator's force-close is, with no fee: nobody knows when the vehicle left.
    Real sessions (sim = false) are never touched.
    """
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=settings.sim_open_session_max_h)
    stale = (
        await session.execute(
            select(ParkingSession).where(
                ParkingSession.status == SessionStatus.OPEN,
                ParkingSession.sim.is_(True),
                ParkingSession.entry_ts < cutoff,
            )
        )
    ).scalars().all()
    for ps in stale:
        await linker.on_session_closed(session, ps)
        await finalise(session, ps, now, SessionStatus.FORCE_CLOSED, charge=False)
    if stale:
        log.info("open simulated sessions closed", extra={"count": len(stale)})
    return len(stale)


async def sweep_cards_not_returned(session: AsyncSession) -> int:
    """FR-2.4: an OPEN session older than 24 h means the card never came back."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=settings.card_not_returned_after_h)
    overdue = (
        await session.execute(
            select(ParkingSession).where(
                ParkingSession.status == SessionStatus.OPEN,
                ParkingSession.entry_ts < cutoff,
            )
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
    if count:
        await session.commit()
    return count
```

- [ ] **Step 6: Pass the snapshot from the ingestor, and wire the sweep**

In `platform/backend/app/services/ingestor.py`, replace the whole
`_free_slot_count` function with:

```python
async def _availability(session: AsyncSession) -> dict:
    """The availability snapshot the entry capacity check reads. Per class since
    plan 2b (spec 2026-09-17 section 3.2), so the whole snapshot is passed, not
    one count."""
    snapshot = await bus.get_snapshot()
    if snapshot is not None:
        return snapshot
    return await availability.build_snapshot(session)
```

In `_on_gate_event` and `_on_card_event`, replace
`    free = await _free_slot_count(session)` with
`    snapshot = await _availability(session)`. Replace the calls that pass `free` with
`await session_engine.on_gate_event(session, ev, snapshot)` and
`await session_engine.on_card_event(session, ev, snapshot)`.

In `platform/backend/app/config.py`, directly after the `card_not_returned_after_h`
line, add:

```python
    sim_open_session_max_h: int = Field(
        default=2,
        description=(
            "Spec 2026-09-17 section 3.5: an OPEN simulated session older than "
            "this is closed with no fee. Longer than any mock journey, and well "
            "under card_not_returned_after_h, so a simulated card is released "
            "before that sweep would block it."
        ),
    )
```

In `platform/backend/app/services/scheduler.py`, change the `SLOW_TICK_S` line to
`SLOW_TICK_S = 3600.0  # simulated sessions left open, cards not returned`. Replace
`slow_loop` with:

```python
async def slow_loop() -> None:
    while True:
        await asyncio.sleep(SLOW_TICK_S)
        # Simulated sessions first: their cards are released before the next job
        # could block them (spec 2026-09-17 section 3.5).
        await _guarded("sweep_open_sim_sessions", session_engine.sweep_open_sim_sessions)
        await _guarded("sweep_cards_not_returned", session_engine.sweep_cards_not_returned)
```

In `platform/backend/scripts/seed.py`, change
`from app.services.fee import compute_fee` to
`from app.services.fee import choose_policy, compute_fee`, and replace the whole
`active_policy_for` function with:

```python
def active_policy_for(session: Session, vehicle_class: VehicleClass) -> FeePolicy | None:
    """get_active_policy's rule (app.services.fee.choose_policy), over the sync
    session this script uses."""
    policies = session.execute(
        select(FeePolicy).where(FeePolicy.is_active.is_(True))
    ).scalars().all()
    return choose_policy(policies, vehicle_class)
```

- [ ] **Step 7: Run the backend suite**

Run: `PYTEST tests`
Expected: PASS.

- [ ] **Step 8: Write the engine scenario**

Create `platform/backend/tests/db_scenarios/engine.py`:

```python
"""The session engine against a real PostgreSQL - spec 2026-09-17 sections 3.1-3.5.

Run with dbx.sh pyrun on a freshly migrated throwaway database, never on `spl`.
Gate commands are recorded instead of published, and dbx.sh points REDIS_URL at
a closed port, so nothing reaches the live stack.
"""

import asyncio
from datetime import datetime, time, timedelta, timezone

from sqlalchemy import func, select

from app.db import WorkerSessionLocal
from app.models import Alert, Card, FeePolicy, Node, ParkingSession, Vehicle
from app.services import session_engine
from sp_schemas import (
    AlertKind,
    CardEvent,
    CardKind,
    CardStatus,
    Direction,
    FeeMode,
    GateAction,
    GateEvent,
    NodeKind,
    SessionStatus,
    VehicleClass,
    uuid7,
)

COMMANDS: list[tuple[str, GateAction, str, int | None]] = []


async def record_command(gate_id, action, reason, session_id=None):
    COMMANDS.append((gate_id, action, reason, session_id))


session_engine.send_gate_command = record_command

MOTO, CAR = VehicleClass.MOTORBIKE, VehicleClass.CAR
ROOMY = {"free": 20, "classes": [{"vehicle_class": "motorbike", "free": 10}, {"vehicle_class": "car", "free": 10}]}
MOTO_FULL = {"free": 10, "classes": [{"vehicle_class": "motorbike", "free": 0}, {"vehicle_class": "car", "free": 10}]}


def now() -> datetime:
    return datetime.now(timezone.utc)


def capture(gate, direction, plate, reported=None) -> GateEvent:
    return GateEvent(
        event_id=uuid7(), node_id=gate, ts=now(), sim=True, direction=direction,
        plate_norm=plate, plate_text=plate, plate_conf=0.95 if plate else None, vehicle_class=reported,
    )


def tap(gate, direction, uid) -> CardEvent:
    return CardEvent(event_id=uuid7(), node_id=gate, ts=now(), sim=True, card_uid=uid, direction=direction)


async def open_session(uid):
    async with WorkerSessionLocal() as db:
        return (
            await db.execute(
                select(ParkingSession).where(ParkingSession.card_uid == uid, ParkingSession.status == SessionStatus.OPEN)
            )
        ).scalars().first()


async def by_id(session_id):
    async with WorkerSessionLocal() as db:
        return await db.get(ParkingSession, session_id)


async def alert_count(kind):
    async with WorkerSessionLocal() as db:
        return (await db.execute(select(func.count()).select_from(Alert).where(Alert.kind == kind))).scalar_one()


async def enter(gate, plate, uid, snapshot=ROOMY, reported=None):
    """A capture then a tap, as a gate node sends them; the card's open session, if one opened."""
    async with WorkerSessionLocal() as db:
        await session_engine.on_gate_event(db, capture(gate, Direction.ENTRY, plate, reported), snapshot)
    async with WorkerSessionLocal() as db:
        await session_engine.on_card_event(db, tap(gate, Direction.ENTRY, uid), snapshot)
    return await open_session(uid)


async def leave(gate, plate, uid):
    async with WorkerSessionLocal() as db:
        await session_engine.on_gate_event(db, capture(gate, Direction.EXIT, plate), ROOMY)
    async with WorkerSessionLocal() as db:
        await session_engine.on_card_event(db, tap(gate, Direction.EXIT, uid), ROOMY)


async def setup() -> None:
    async with WorkerSessionLocal() as db:
        for gate, direction, accepts in (
            ("gate-moto-in", "entry", "motorbike"), ("gate-moto-out", "exit", "motorbike"),
            ("gate-car-in", "entry", "car"), ("gate-car-out", "exit", "car"),
        ):
            db.add(Node(id=gate, kind=NodeKind.GATE, label=gate, config={"direction": direction, "accepts": accepts}))
        db.add(Node(id="gate-unconfigured", kind=NodeKind.GATE, label="A gate with no class"))
        # Migration 0001's class-less default is switched off, so a car - which
        # has no policy here - can show that nothing else bills it.
        default = (await db.execute(select(FeePolicy).where(FeePolicy.vehicle_class.is_(None)))).scalars().one()
        default.is_active = False
        db.add(FeePolicy(
            name="Motorbike", vehicle_class=MOTO, mode=FeeMode.FLAT, flat_fee=2_000, night_flat_fee=3_000,
            night_from=time(18, 0), curfew_at=time(21, 0), overtime_block_fee=10_000, overnight_fee=50_000,
            currency="VND",
        ))
        vehicle = Vehicle(plate_norm="59F123456", plate_text="59F1-234.56", vehicle_class=MOTO)
        db.add(vehicle)
        await db.flush()
        db.add(Card(uid="REG0001", kind=CardKind.REGISTERED, vehicle_id=vehicle.id, status=CardStatus.AVAILABLE))
        await db.commit()


async def main() -> None:
    await setup()

    # 3.1: the lane gives the class, and the barrier opens.
    ps = await enter("gate-moto-in", "59K100001", "GUEST-A")
    assert ps is not None and ps.vehicle_class is MOTO and not ps.needs_review, ps
    assert COMMANDS[-1] == ("gate-moto-in", GateAction.OPEN, "session_opened", ps.id), COMMANDS[-1]

    # 3.1: a node reporting another class keeps the lane's class, and needs review.
    ps = await enter("gate-moto-in", "59K100002", "GUEST-B", reported=CAR)
    assert ps.vehicle_class is MOTO and ps.needs_review, ps

    # 3.1: a gate with no class gives none, and needs review.
    ps = await enter("gate-unconfigured", "51K10003", "GUEST-C")
    assert ps.vehicle_class is None and ps.needs_review, ps

    # 3.2: a full motorbike side refuses a motorbike and admits a car.
    before = len(COMMANDS)
    assert await enter("gate-moto-in", "59K100004", "GUEST-D", snapshot=MOTO_FULL) is None
    assert await enter("gate-car-in", "51K10004", "GUEST-E", snapshot=MOTO_FULL) is not None
    assert [command[0] for command in COMMANDS[before:]] == ["gate-car-in"], COMMANDS[before:]

    # 3.3: a tag on another vehicle is flagged, and the barrier still opens.
    ps = await enter("gate-moto-in", "59K100005", "REG0001")
    assert ps.mismatch_flag and ps.needs_review, ps
    assert COMMANDS[-1][:2] == ("gate-moto-in", GateAction.OPEN)
    assert await alert_count(AlertKind.TAG_VEHICLE_MISMATCH) == 1
    # B4: it leaves on the plate it came in with, so the exit opens.
    await leave("gate-moto-out", "59K100005", "REG0001")
    assert (await by_id(ps.id)).status is SessionStatus.CLOSED

    # B4: no entry plate on a tag - the exit is compared with the tag's plate.
    ps = await enter("gate-moto-in", None, "REG0001")
    assert not ps.mismatch_flag and ps.needs_review, ps
    await leave("gate-moto-out", "59F123456", "REG0001")
    matched = await by_id(ps.id)
    assert matched.status is SessionStatus.CLOSED and matched.fee is not None, matched

    ps = await enter("gate-moto-in", None, "REG0001")
    before = len(COMMANDS)
    await leave("gate-moto-out", "59K999999", "REG0001")
    held = await by_id(ps.id)
    assert held.status is SessionStatus.OPEN and held.mismatch_flag, held
    assert len(COMMANDS) == before, "a held exit sends no command"
    assert await alert_count(AlertKind.PLATE_MISMATCH) == 1

    # A guest with no entry plate has nothing to compare, so the exit opens. With
    # no car policy and the default switched off, the car is billed nothing.
    ps = await enter("gate-car-in", None, "GUEST-H")
    await leave("gate-car-out", "51K77777", "GUEST-H")
    car_closed = await by_id(ps.id)
    assert car_closed.status is SessionStatus.CLOSED and car_closed.fee is None, car_closed

    # A card with no capture still takes the lane's class.
    async with WorkerSessionLocal() as db:
        await session_engine.on_card_event(db, tap("gate-car-in", Direction.ENTRY, "GUEST-I"), ROOMY)
    ps = await open_session("GUEST-I")
    assert ps.vehicle_class is CAR and ps.needs_review and ps.plate_in is None, ps

    # The vehicle registry takes the lane's class.
    async with WorkerSessionLocal() as db:
        vehicle = (await db.execute(select(Vehicle).where(Vehicle.plate_norm == "59K100001"))).scalars().one()
        assert vehicle.vehicle_class is MOTO, vehicle

    # 3.5: an old simulated session is closed with no fee and its card released;
    # a real one and a recent one are left alone.
    async with WorkerSessionLocal() as db:
        three_hours_ago = now() - timedelta(hours=3)
        db.add_all([
            Card(uid="GUEST-OLD", status=CardStatus.IN_USE),
            Card(uid="GUEST-REAL", status=CardStatus.IN_USE),
            Card(uid="GUEST-NEW", status=CardStatus.IN_USE),
        ])
        await db.flush()
        old = ParkingSession(card_uid="GUEST-OLD", status=SessionStatus.OPEN, sim=True, vehicle_class=MOTO,
                             entry_ts=three_hours_ago, created_at=three_hours_ago)
        real = ParkingSession(card_uid="GUEST-REAL", status=SessionStatus.OPEN, sim=False, vehicle_class=MOTO,
                              entry_ts=three_hours_ago, created_at=three_hours_ago)
        recent = ParkingSession(card_uid="GUEST-NEW", status=SessionStatus.OPEN, sim=True, vehicle_class=MOTO,
                                entry_ts=now() - timedelta(minutes=30), created_at=now() - timedelta(minutes=30))
        db.add_all([old, real, recent])
        await db.commit()
        ids = (old.id, real.id, recent.id)
    async with WorkerSessionLocal() as db:
        assert await session_engine.sweep_open_sim_sessions(db) == 1
    swept, kept_real, kept_recent = [await by_id(session_id) for session_id in ids]
    assert swept.status is SessionStatus.FORCE_CLOSED and swept.fee is None and swept.exit_ts is not None, swept
    assert kept_real.status is SessionStatus.OPEN and kept_recent.status is SessionStatus.OPEN
    async with WorkerSessionLocal() as db:
        assert (await db.get(Card, "GUEST-OLD")).status is CardStatus.AVAILABLE

    print("ENGINE OK")


asyncio.run(main())
```

- [ ] **Step 9: Run the engine scenario**

Run: `SCENARIO engine`
Expected: the last line is `ENGINE OK`.

- [ ] **Step 10: The five gates**

Run gates 1–5. Expected: every gate is clean, and `api.d.ts` does not change. The
event payloads are not part of the OpenAPI document.

- [ ] **Step 11: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b add platform/backend/app/services/session_rules.py platform/backend/app/services/fee.py platform/backend/app/services/session_engine.py platform/backend/app/services/ingestor.py platform/backend/app/services/scheduler.py platform/backend/app/config.py platform/backend/scripts/seed.py platform/backend/tests/test_session_rules.py platform/backend/tests/db_scenarios/engine.py
git -C D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b commit -m "feat: sessions take their lane's class, capacity per class, registered tags verify vehicles"
```

---
### Task 3: Cards and vehicles API

Spec §3.3 (integrity), §4.2, §4.3, §9.

**Files:**
- Create: `platform/backend/app/services/cards.py`
- Replace: `platform/backend/app/api/v1/cards.py` (whole file below)
- Modify: `platform/backend/app/api/v1/vehicles.py` (imports, `list_vehicles`, `get_vehicle`)
- Create: `platform/backend/tests/db_scenarios/cards.py`
- Modify: `platform/frontend/src/types/api.d.ts` (regenerated)

**Interfaces:**
- Consumes (Task 1):
  - `CardOut`, `CardVehicle`, `CardCreate`, `CardRegistration`, `VehicleOut` and its new fields
  - migration 0004's CHECK constraint and unique index
- Produces:
  - `app.services.cards`:
    - `CardRuleError(status_code: int, message: str)`
    - `open_session_id(session, uid) -> int | None`
    - `register(session, card, registration) -> Vehicle`
    - `unregister(session, card) -> None`
    - `card_outs(session, cards: list[Card]) -> list[CardOut]`
  - Routes (operator role for writes, each audited):
    - `GET /api/v1/cards?status=&kind=&q=&page=&page_size=`
    - `POST /api/v1/cards`
    - `PATCH /api/v1/cards/{uid}`
    - `PUT /api/v1/cards/{uid}/registration`, audited as `card.register`
    - `DELETE /api/v1/cards/{uid}/registration`, audited as `card.unregister`
  - Route functions, called directly by the scenario:
    - `create_card(body, session, user, request)`
    - `register_card(uid, body, session, user, request)`
    - `unregister_card(uid, session, user, request)`
    - `list_cards(session, user, status_filter, kind, q, page, page_size)`
  - `VehicleOut.registered_card_uid` is filled by `GET /api/v1/vehicles` and
    `GET /api/v1/vehicles/{id}`.

- [ ] **Step 1: Write the card rules**

Create `platform/backend/app/services/cards.py`:

```python
"""Issuing cards and registering tags - spec 2026-09-17 sections 3.3 and 4.2.

The rules live here, not in the routes, so a scenario script can run them against
a real database. Every refusal is a CardRuleError carrying the HTTP status the
API answers with. Nothing is committed here: the route commits, and a refused
change rolls back with its request.
"""

from sp_schemas.api import CardOut, CardRegistration, CardVehicle
from sp_schemas.enums import CardKind, SessionStatus
from sp_schemas.plate import format_plate, is_valid_plate, normalise_plate
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Card, ParkingSession, Vehicle


class CardRuleError(Exception):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


async def open_session_id(session: AsyncSession, uid: str) -> int | None:
    return (
        await session.execute(
            select(ParkingSession.id).where(
                ParkingSession.card_uid == uid, ParkingSession.status == SessionStatus.OPEN
            )
        )
    ).scalars().first()


async def _refuse_while_inside(session: AsyncSession, card: Card) -> None:
    """A tag's binding cannot change mid-session, so the exit check never compares
    against a vehicle bound after the entry (spec section 3.3)."""
    session_id = await open_session_id(session, card.uid)
    if session_id is not None:
        raise CardRuleError(
            409,
            f"Card {card.uid} is inside the lot on session {session_id}. "
            "Change its registration after that session closes.",
        )


async def _clear_owner(session: AsyncSession, vehicle_id: int) -> None:
    vehicle = await session.get(Vehicle, vehicle_id)
    if vehicle is not None:
        vehicle.owner_name = None
        vehicle.owner_ref = None


async def registered_vehicle(session: AsyncSession, registration: CardRegistration) -> Vehicle:
    """The vehicle a registration names, found by normalised plate or created.
    Its class and owner fields are set from the registration."""
    plate = normalise_plate(registration.plate)
    if not is_valid_plate(plate):
        raise CardRuleError(422, f"{registration.plate} is not a valid Vietnamese plate.")
    vehicle = (
        await session.execute(select(Vehicle).where(Vehicle.plate_norm == plate))
    ).scalars().first()
    if vehicle is None:
        vehicle = Vehicle(plate_norm=plate, plate_text=format_plate(plate), visit_count=0)
        session.add(vehicle)
        await session.flush()
    vehicle.vehicle_class = registration.vehicle_class
    vehicle.owner_name = registration.owner_name
    vehicle.owner_ref = registration.owner_ref
    return vehicle


async def register(session: AsyncSession, card: Card, registration: CardRegistration) -> Vehicle:
    """Bind a card to a vehicle as a registered tag, or move a tag to another
    vehicle. A vehicle has at most one registered tag."""
    await _refuse_while_inside(session, card)
    previous = card.vehicle_id if card.kind is CardKind.REGISTERED else None
    vehicle = await registered_vehicle(session, registration)
    other = (
        await session.execute(
            select(Card.uid).where(
                Card.kind == CardKind.REGISTERED, Card.vehicle_id == vehicle.id, Card.uid != card.uid
            )
        )
    ).scalars().first()
    if other is not None:
        raise CardRuleError(
            409,
            f"{format_plate(vehicle.plate_norm)} already has registered tag {other}. "
            "Unregister that tag first.",
        )
    if previous is not None and previous != vehicle.id:
        # The owner belonged to the registration, which has moved.
        await _clear_owner(session, previous)
    card.kind = CardKind.REGISTERED
    card.vehicle_id = vehicle.id
    return vehicle


async def unregister(session: AsyncSession, card: Card) -> None:
    """Turn a registered tag back into a guest card. The vehicle keeps its class
    and loses its owner fields."""
    await _refuse_while_inside(session, card)
    if card.kind is CardKind.REGISTERED and card.vehicle_id is not None:
        await _clear_owner(session, card.vehicle_id)
    card.kind = CardKind.GUEST
    card.vehicle_id = None


async def card_outs(session: AsyncSession, cards: list[Card]) -> list[CardOut]:
    """CardOut for each card: its open session, and a registered tag's vehicle."""
    uids = [card.uid for card in cards]
    open_sessions: dict[str, int] = {}
    if uids:
        rows = await session.execute(
            select(ParkingSession.card_uid, ParkingSession.id).where(
                ParkingSession.status == SessionStatus.OPEN, ParkingSession.card_uid.in_(uids)
            )
        )
        open_sessions = dict(rows.all())
    vehicle_ids = {card.vehicle_id for card in cards if card.vehicle_id is not None}
    vehicles: dict[int, Vehicle] = {}
    if vehicle_ids:
        rows = await session.execute(select(Vehicle).where(Vehicle.id.in_(vehicle_ids)))
        vehicles = {vehicle.id: vehicle for vehicle in rows.scalars()}

    outs = []
    for card in cards:
        out = CardOut.model_validate(card)
        out.open_session_id = open_sessions.get(card.uid)
        vehicle = vehicles.get(card.vehicle_id)
        if card.kind is CardKind.REGISTERED and vehicle is not None:
            out.vehicle = CardVehicle(
                id=vehicle.id,
                plate_text=format_plate(vehicle.plate_norm) or vehicle.plate_text,
                vehicle_class=vehicle.vehicle_class,
                owner_name=vehicle.owner_name,
                owner_ref=vehicle.owner_ref,
            )
        outs.append(out)
    return outs
```

- [ ] **Step 2: Rewrite the card routes**

Replace the whole of `platform/backend/app/api/v1/cards.py` with:

```python
"""RFID cards and registered tags - FR-2.3, spec 2026-09-17 section 4.2."""

from fastapi import APIRouter, HTTPException, Query, Request, status
from sp_schemas.api import CardCreate, CardOut, CardPatch, CardRegistration, Page
from sp_schemas.enums import CardKind, CardStatus
from sp_schemas.plate import normalise_plate
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from ...models import Card, Vehicle
from ...services import cards as card_rules
from ..deps import CurrentUser, DbSession, RequireOperator, audit

router = APIRouter(prefix="/api/v1/cards", tags=["cards"])


async def _card_or_404(session: DbSession, uid: str) -> Card:
    card = await session.get(Card, uid.upper())
    if card is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Card not found")
    return card


@router.get("", response_model=Page[CardOut])
async def list_cards(
    session: DbSession,
    user: CurrentUser,
    status_filter: CardStatus | None = Query(default=None, alias="status"),
    kind: CardKind | None = None,
    q: str | None = Query(default=None, description="A UID, plate or owner substring"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=1, le=500),
) -> Page[CardOut]:
    filters = []
    if status_filter:
        filters.append(Card.status == status_filter)
    if kind:
        filters.append(Card.kind == kind)
    if q:
        needle = q.strip()
        # Plates are stored normalised, so "59F1-234.56" and "59f123456" match alike.
        plate = normalise_plate(needle) or needle.upper()
        filters.append(
            or_(
                Card.uid.ilike(f"%{needle}%"),
                Vehicle.plate_norm.ilike(f"%{plate}%"),
                Vehicle.owner_name.ilike(f"%{needle}%"),
                Vehicle.owner_ref.ilike(f"%{needle}%"),
            )
        )

    matching = (
        select(Card).join(Vehicle, Vehicle.id == Card.vehicle_id, isouter=True).where(*filters)
    )
    total = (
        await session.execute(select(func.count()).select_from(matching.subquery()))
    ).scalar_one()
    cards = (
        await session.execute(
            # Registered tags first: there are few, and they are the ones managed.
            matching.order_by(Card.kind.desc(), Card.uid)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()
    items = await card_rules.card_outs(session, list(cards))
    return Page[CardOut](items=items, total=total, page=page, page_size=page_size)


@router.post("", response_model=CardOut, status_code=status.HTTP_201_CREATED)
async def create_card(
    body: CardCreate, session: DbSession, user: RequireOperator, request: Request
) -> CardOut:
    """Issue a guest card, or a registered tag when the body has a registration."""
    uid = body.uid.upper()
    card = Card(uid=uid, label=body.label)
    session.add(card)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, f"Card {uid} already exists")
    if body.registration is not None:
        try:
            await card_rules.register(session, card, body.registration)
        except card_rules.CardRuleError as exc:
            await session.rollback()
            raise HTTPException(exc.status_code, exc.message) from exc
    await audit(session, user, "card.create", "card", uid, body.model_dump(mode="json"), request)
    await session.commit()
    return (await card_rules.card_outs(session, [card]))[0]


@router.patch("/{uid}", response_model=CardOut)
async def patch_card(
    uid: str,
    body: CardPatch,
    session: DbSession,
    user: RequireOperator,
    request: Request,
) -> CardOut:
    """Block, unblock or mark a card lost.

    A blocked card is refused at entry by the session engine, so this is the
    control that actually takes a lost card out of circulation (FR-2.3).
    """
    card = await _card_or_404(session, uid)
    changes = body.model_dump(exclude_unset=True)
    if body.status is not None and body.status is not CardStatus.BLOCKED:
        card.blocked_reason = None
    for key, value in changes.items():
        setattr(card, key, value)

    await audit(session, user, "card.patch", "card", card.uid, changes, request)
    await session.commit()
    return (await card_rules.card_outs(session, [card]))[0]


@router.put("/{uid}/registration", response_model=CardOut)
async def register_card(
    uid: str,
    body: CardRegistration,
    session: DbSession,
    user: RequireOperator,
    request: Request,
) -> CardOut:
    """Bind a tag to a vehicle, or move it to another one. A guest card becomes a
    registered tag."""
    card = await _card_or_404(session, uid)
    try:
        await card_rules.register(session, card, body)
    except card_rules.CardRuleError as exc:
        await session.rollback()
        raise HTTPException(exc.status_code, exc.message) from exc
    await audit(session, user, "card.register", "card", card.uid, body.model_dump(mode="json"), request)
    await session.commit()
    return (await card_rules.card_outs(session, [card]))[0]


@router.delete("/{uid}/registration", response_model=CardOut)
async def unregister_card(
    uid: str,
    session: DbSession,
    user: RequireOperator,
    request: Request,
) -> CardOut:
    """Turn a registered tag back into a guest card. The vehicle keeps its class
    and loses its owner fields."""
    card = await _card_or_404(session, uid)
    try:
        await card_rules.unregister(session, card)
    except card_rules.CardRuleError as exc:
        await session.rollback()
        raise HTTPException(exc.status_code, exc.message) from exc
    await audit(session, user, "card.unregister", "card", card.uid, None, request)
    await session.commit()
    return (await card_rules.card_outs(session, [card]))[0]
```

- [ ] **Step 3: Show owner, class and tag on vehicles**

In `platform/backend/app/api/v1/vehicles.py`:

1. Add `from sp_schemas.enums import CardKind` after
   `from sp_schemas.api import Page, SessionOut, VehicleOut`. Change
   `from ...models import ParkingSession, Slot, Vehicle` to
   `from ...models import Card, ParkingSession, Slot, Vehicle`.

2. Above `@router.get("", response_model=Page[VehicleOut])`, add:

```python
async def _registered_tags(session: DbSession, vehicle_ids: list[int]) -> dict[int, str]:
    """vehicle id -> the UID of its registered tag (at most one, migration 0004)."""
    if not vehicle_ids:
        return {}
    rows = await session.execute(
        select(Card.vehicle_id, Card.uid).where(
            Card.kind == CardKind.REGISTERED, Card.vehicle_id.in_(vehicle_ids)
        )
    )
    return dict(rows.all())
```

3. In `list_vehicles`, replace the block from `    items = []` through
   `        items.append(out)` with:

```python
    tags = await _registered_tags(session, [vehicle.id for vehicle in rows])
    items = []
    for vehicle in rows:
        out = VehicleOut.model_validate(vehicle)
        out.plate_text = format_plate(vehicle.plate_norm) or vehicle.plate_text
        out.registered_card_uid = tags.get(vehicle.id)
        items.append(out)
```

4. In `get_vehicle`, replace
   `    out.plate_text = format_plate(vehicle.plate_norm) or vehicle.plate_text` with:

```python
    out.plate_text = format_plate(vehicle.plate_norm) or vehicle.plate_text
    out.registered_card_uid = (await _registered_tags(session, [vehicle.id])).get(vehicle.id)
```

`VehicleOut.model_validate` already fills `vehicle_class`, `owner_name` and
`owner_ref` from the columns of the same names.

- [ ] **Step 4: Run the backend suite**

Run: `PYTEST tests`
Expected: PASS.

- [ ] **Step 5: Write the cards scenario**

Create `platform/backend/tests/db_scenarios/cards.py`:

```python
"""Cards and registered tags against a real PostgreSQL - spec 2026-09-17
sections 3.3, 4.2, 4.3 and 4.7.

Run with dbx.sh pyrun on a freshly migrated throwaway database, never on `spl`.
Each route call gets its own session, as each request does: a refused call rolls
its session back, which expires everything loaded in it.
"""

import asyncio
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.v1 import cards, vehicles
from app.db import WorkerSessionLocal
from app.models import Card, ParkingSession, User, Vehicle
from sp_schemas import CardKind, SessionStatus, UserRole, VehicleClass
from sp_schemas.api import CardCreate, CardRegistration

OPERATOR_ID = 0


def registration(plate: str, **extra) -> CardRegistration:
    return CardRegistration(plate=plate, vehicle_class=VehicleClass.MOTORBIKE, **extra)


async def as_operator(route, *args):
    async with WorkerSessionLocal() as db:
        operator = await db.get(User, OPERATOR_ID)
        return await route(*args, db, operator, None)


async def refused(status_code: int, route, *args) -> str:
    try:
        await as_operator(route, *args)
    except HTTPException as exc:
        assert exc.status_code == status_code, (exc.status_code, exc.detail)
        return exc.detail
    raise AssertionError(f"expected {status_code} from {route.__name__}")


async def listed(**filters) -> list[str]:
    async with WorkerSessionLocal() as db:
        operator = await db.get(User, OPERATOR_ID)
        page = await cards.list_cards(
            db, operator, status_filter=None, kind=filters.get("kind"), q=filters.get("q"),
            page=1, page_size=100,
        )
        return sorted(item.uid for item in page.items)


async def vehicle(plate: str) -> Vehicle:
    async with WorkerSessionLocal() as db:
        return (await db.execute(select(Vehicle).where(Vehicle.plate_norm == plate))).scalars().one()


async def main() -> None:
    global OPERATOR_ID
    async with WorkerSessionLocal() as db:
        operator = User(username="harness-operator", password_hash="x", role=UserRole.OPERATOR)
        db.add(operator)
        await db.commit()
        OPERATOR_ID = operator.id

    # A registered tag creates its vehicle, with class and owner.
    tag = await as_operator(
        cards.create_card,
        CardCreate(uid="reg0001", registration=registration("59F1-234.56", owner_name="Nguyễn Văn An", owner_ref="2213456")),
    )
    assert tag.uid == "REG0001" and tag.kind is CardKind.REGISTERED, tag
    assert (tag.vehicle.plate_text, tag.vehicle.vehicle_class, tag.vehicle.owner_ref) == (
        "59F1-234.56", VehicleClass.MOTORBIKE, "2213456"
    ), tag.vehicle

    # An existing vehicle is reused, found by its normalised plate.
    async with WorkerSessionLocal() as db:
        db.add(Vehicle(plate_norm="59K765432", plate_text="59K7-654.32"))
        await db.commit()
    second = await as_operator(cards.create_card, CardCreate(uid="REG0002", registration=registration("59K7 654 32")))
    async with WorkerSessionLocal() as db:
        found = (await db.execute(select(Vehicle).where(Vehicle.plate_norm == "59K765432"))).scalars().all()
    assert len(found) == 1 and second.vehicle.plate_text == "59K7-654.32", (found, second)

    # 409: a vehicle has at most one registered tag; the refused card is not kept.
    detail = await refused(409, cards.create_card, CardCreate(uid="REG0003", registration=registration("59F123456")))
    assert "REG0001" in detail, detail
    # 422: not a Vietnamese plate.
    await refused(422, cards.create_card, CardCreate(uid="REG0004", registration=registration("HELLO")))
    async with WorkerSessionLocal() as db:
        assert await db.get(Card, "REG0003") is None and await db.get(Card, "REG0004") is None

    # 409: no registration change while the tag is inside the lot.
    async with WorkerSessionLocal() as db:
        db.add(ParkingSession(card_uid="REG0001", status=SessionStatus.OPEN, sim=True, entry_ts=datetime.now(timezone.utc)))
        await db.commit()
    await refused(409, cards.register_card, "REG0001", registration("59F888888"))
    await refused(409, cards.unregister_card, "REG0001")
    async with WorkerSessionLocal() as db:
        inside = (await db.execute(select(ParkingSession).where(ParkingSession.card_uid == "REG0001"))).scalars().one()
        inside.status = SessionStatus.CLOSED
        await db.commit()

    # Unregistering clears the owner and keeps the class.
    guest = await as_operator(cards.unregister_card, "REG0001")
    assert guest.kind is CardKind.GUEST and guest.vehicle is None, guest
    first_vehicle = await vehicle("59F123456")
    assert (first_vehicle.owner_name, first_vehicle.owner_ref, first_vehicle.vehicle_class) == (
        None, None, VehicleClass.MOTORBIKE
    ), first_vehicle

    # A guest card can be registered in place; moving a tag clears the old owner.
    again = await as_operator(cards.register_card, "REG0001", registration("59F123456", owner_name="Trần Thị Bình"))
    assert again.vehicle.owner_name == "Trần Thị Bình", again
    await as_operator(cards.register_card, "REG0001", registration("59F555555", owner_name="Lê Minh Châu"))
    assert (await vehicle("59F123456")).owner_name is None

    # Filters: kind, and q over UID, plate and owner.
    async with WorkerSessionLocal() as db:
        db.add(Card(uid="0401B7C1"))
        await db.commit()
    assert await listed(kind=CardKind.REGISTERED) == ["REG0001", "REG0002"]
    assert await listed(kind=CardKind.GUEST) == ["0401B7C1"]
    assert await listed(q="Minh Châu") == ["REG0001"]
    assert await listed(q="59K7-654") == ["REG0002"]
    assert await listed(q="0401") == ["0401B7C1"]

    # The vehicle registry shows the owner and the tag.
    async with WorkerSessionLocal() as db:
        operator = await db.get(User, OPERATOR_ID)
        page = await vehicles.list_vehicles(db, operator, q="59F555555", page=1, page_size=50)
    assert (page.items[0].registered_card_uid, page.items[0].owner_name) == ("REG0001", "Lê Minh Châu"), page.items

    # The database refuses what the rules refuse, without the API in the way.
    for bad in (
        Card(uid="BAD0001", kind=CardKind.REGISTERED),
        Card(uid="BAD0002", kind=CardKind.REGISTERED, vehicle_id=second.vehicle.id),
    ):
        async with WorkerSessionLocal() as db:
            db.add(bad)
            try:
                await db.commit()
            except IntegrityError:
                await db.rollback()
            else:
                raise AssertionError(f"{bad.uid} was stored")

    print("CARDS OK")


asyncio.run(main())
```

- [ ] **Step 6: Run the scenario**

Run: `SCENARIO cards`
Expected: the last line is `CARDS OK`.

- [ ] **Step 7: The five gates**

Run gates 1–5. Expected: every gate is clean, and gate 4 changes `api.d.ts` with
the new card operations and query parameters.

- [ ] **Step 8: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b add platform/backend/app/services/cards.py platform/backend/app/api/v1/cards.py platform/backend/app/api/v1/vehicles.py platform/backend/tests/db_scenarios/cards.py platform/frontend/src/types/api.d.ts
git -C D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b commit -m "feat: issue registered tags and manage their vehicles from the cards API"
```

---
### Task 4: Sessions API, CSV export and the KPI row

Spec §4.4, §4.6, §9.

**Files:**
- Replace: `platform/backend/app/api/v1/sessions.py` (whole file below)
- Modify: `platform/backend/app/api/v1/vehicles.py` (imports, `vehicle_sessions`)
- Modify: `platform/backend/app/api/v1/export.py` (`export_sessions`)
- Modify: `platform/backend/app/api/v1/stats.py` (imports, `summary`)
- Create: `platform/backend/tests/test_stats_summary.py`, `platform/backend/tests/db_scenarios/sessions.py`
- Modify: `platform/frontend/src/types/api.d.ts` (regenerated)

**Interfaces:**
- Consumes (Task 1): `SessionOut.vehicle_class`, `.card_kind` and `.registered_plate`,
  and the `StatsSummary` and `RevenueToday` models.
- Produces:
  - `app.api.v1.sessions`:
    - `session_rows() -> Select`, which yields
      `(ParkingSession, slot_code, card_kind, registered_plate_norm)` rows
    - `row_out(row) -> SessionOut`
    - `session_out(session, session_id) -> SessionOut | None`
  - `GET /api/v1/sessions` gains `vehicle_class`.
  - `sessions.csv` gains a last column, `vehicle_class`.
  - `GET /api/v1/stats/summary` returns `StatsSummary`.
  - `app.api.v1.stats`:
    - `local_day_start(now: datetime) -> datetime`
    - `revenue_by_class(rows) -> RevenueToday`

- [ ] **Step 1: Write the failing KPI tests**

Create `platform/backend/tests/test_stats_summary.py`:

```python
"""The KPI row's day and revenue - spec 2026-09-17 section 4.6."""

from datetime import datetime, timezone

from app.api.v1.stats import local_day_start, revenue_by_class
from sp_schemas import VehicleClass


def test_the_lot_day_starts_at_midnight_in_ho_chi_minh_city():
    # 16:59:59 UTC is 23:59:59 in Vietnam: that day began at 17:00 UTC the day before.
    assert local_day_start(datetime(2026, 9, 17, 16, 59, 59, tzinfo=timezone.utc)) == datetime(
        2026, 9, 16, 17, 0, tzinfo=timezone.utc
    )
    assert local_day_start(datetime(2026, 9, 17, 17, 0, 0, tzinfo=timezone.utc)) == datetime(
        2026, 9, 17, 17, 0, tzinfo=timezone.utc
    )


def test_utc_midnight_is_already_seven_in_the_morning_of_the_lot_day():
    assert local_day_start(datetime(2026, 9, 17, 0, 0, tzinfo=timezone.utc)) == datetime(
        2026, 9, 16, 17, 0, tzinfo=timezone.utc
    )


def test_revenue_is_summed_per_class_and_a_class_without_sessions_is_zero():
    revenue = revenue_by_class([(VehicleClass.MOTORBIKE, 26_000), (None, 5_000)])
    assert (revenue.motorbike, revenue.car) == (26_000, 0)


def test_a_null_total_counts_as_zero():
    assert revenue_by_class([(VehicleClass.CAR, None)]).car == 0
```

- [ ] **Step 2: Run them and watch them fail**

Run: `PYTEST tests/test_stats_summary.py`
Expected: FAIL with `ImportError: cannot import name 'local_day_start'`.

- [ ] **Step 3: The KPI row**

In `platform/backend/app/api/v1/stats.py`:

1. In the `from sp_schemas.api import (...)` list, add `RevenueToday,` after
   `OccupancyPoint,`, and `StatsSummary,` after `SlotTurnover,`.

2. Replace the whole `summary` function (from `@router.get("/summary", ...)` to its
   `return`) with:

```python
def local_day_start(now: datetime) -> datetime:
    """Midnight at the start of the lot's current day, as a UTC instant. UTC
    midnight is 07:00 in Ho Chi Minh City, so a UTC day would count half the
    morning into yesterday."""
    local = now.astimezone(LOT_TZ)
    return local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)


def revenue_by_class(rows) -> RevenueToday:
    """(vehicle_class, fee total) rows to the KPI's per-class totals. A session
    with no class counts in neither."""
    totals = {
        vehicle_class.value: int(total or 0)
        for vehicle_class, total in rows
        if vehicle_class is not None
    }
    return RevenueToday(motorbike=totals.get("motorbike", 0), car=totals.get("car", 0))


@router.get("/summary", response_model=StatsSummary)
async def summary(session: DbSession, user: CurrentUser) -> StatsSummary:
    """The KPI row's session numbers: vehicles inside right now (FR-8.1),
    sessions that still need a human, and today's entries and revenue. "Today"
    is the lot's local day, and simulated sessions count, as they always have
    here (spec 2026-09-17 section 4.6)."""
    inside = (
        await session.execute(
            select(func.count()).select_from(ParkingSession).where(
                ParkingSession.status == SessionStatus.OPEN
            )
        )
    ).scalar_one()
    review = (
        await session.execute(
            select(func.count()).select_from(ParkingSession).where(
                ParkingSession.needs_review.is_(True) | ParkingSession.mismatch_flag.is_(True)
            )
        )
    ).scalar_one()
    day_start = local_day_start(datetime.now(timezone.utc))
    day_end = day_start + timedelta(days=1)
    entries_today = (
        await session.execute(
            select(func.count()).select_from(ParkingSession).where(
                ParkingSession.entry_ts >= day_start, ParkingSession.entry_ts < day_end
            )
        )
    ).scalar_one()
    revenue_rows = (
        await session.execute(
            select(ParkingSession.vehicle_class, func.sum(ParkingSession.fee))
            .where(
                ParkingSession.status.in_([SessionStatus.CLOSED, SessionStatus.FORCE_CLOSED]),
                ParkingSession.fee.is_not(None),
                ParkingSession.exit_ts >= day_start,
                ParkingSession.exit_ts < day_end,
            )
            .group_by(ParkingSession.vehicle_class)
        )
    ).all()
    return StatsSummary(
        vehicles_inside=inside,
        needs_review=review,
        entries_today=entries_today,
        revenue_today=revenue_by_class(revenue_rows),
    )
```

- [ ] **Step 4: Run the KPI tests**

Run: `PYTEST tests/test_stats_summary.py`
Expected: PASS.

- [ ] **Step 5: Rewrite the sessions routes**

Replace the whole of `platform/backend/app/api/v1/sessions.py` with:

```python
"""Entry/exit history and the review queue - FR-4.7, FR-8.3, FR-8.8."""

from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query, Request, status
from sp_schemas.api import Page, SessionOut, SessionPatch
from sp_schemas.enums import CardKind, ColorName, SessionStatus, VehicleClass, VehicleType
from sp_schemas.plate import format_plate, normalise_plate
from sqlalchemy import Select, and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from ...models import Card, ParkingSession, Slot, Vehicle
from ...services import linker, session_engine
from ..deps import CurrentUser, DbSession, RequireOperator, audit

router = APIRouter(prefix="/api/v1/sessions", tags=["sessions"])


def _to_out(
    ps: ParkingSession,
    slot_code: str | None,
    card_kind: CardKind | None = None,
    registered_plate: str | None = None,
) -> SessionOut:
    out = SessionOut.model_validate(ps)
    out.slot_code = slot_code
    # The stored form is normalised; the display form is reconstructed, because
    # real plates print their separators inconsistently (doc 03 section 2).
    out.plate_in = format_plate(ps.plate_in)
    out.plate_out = format_plate(ps.plate_out)
    out.plate_in_original = format_plate(ps.plate_in_original)
    out.card_kind = card_kind
    out.registered_plate = format_plate(registered_plate)
    return out


def session_rows() -> Select:
    """Sessions with their slot code, card kind and a registered tag's plate.

    The tag's plate is read at request time, not stored on the session. A tag
    cannot be re-registered while its session is open (spec 2026-09-17 section
    3.3), so for an open session - the kind a reviewer acts on - it is the plate
    the exit was checked against.
    """
    slot = aliased(Slot)
    tag_vehicle = aliased(Vehicle)
    return (
        select(ParkingSession, slot.code, Card.kind, tag_vehicle.plate_norm)
        .join(slot, slot.id == ParkingSession.slot_id, isouter=True)
        .join(Card, Card.uid == ParkingSession.card_uid, isouter=True)
        .join(
            tag_vehicle,
            and_(tag_vehicle.id == Card.vehicle_id, Card.kind == CardKind.REGISTERED),
            isouter=True,
        )
    )


def row_out(row) -> SessionOut:
    ps, slot_code, card_kind, registered_plate = row
    return _to_out(ps, slot_code, card_kind, registered_plate)


async def session_out(session: AsyncSession, session_id: int) -> SessionOut | None:
    row = (await session.execute(session_rows().where(ParkingSession.id == session_id))).first()
    return row_out(row) if row is not None else None


@router.get("", response_model=Page[SessionOut])
async def list_sessions(
    session: DbSession,
    user: CurrentUser,
    from_: datetime | None = Query(default=None, alias="from"),
    to: datetime | None = None,
    status_filter: SessionStatus | None = Query(default=None, alias="status"),
    vehicle_class: VehicleClass | None = None,
    plate: str | None = Query(default=None, description="Substring match on the normalised plate"),
    card: str | None = None,
    type_: VehicleType | None = Query(default=None, alias="type"),
    color: ColorName | None = None,
    flag: str | None = Query(default=None, description="needs_review | mismatch | sim"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=500),
) -> Page[SessionOut]:
    filters = []
    if from_:
        filters.append(ParkingSession.created_at >= from_)
    if to:
        filters.append(ParkingSession.created_at <= to)
    if status_filter:
        filters.append(ParkingSession.status == status_filter)
    if vehicle_class:
        filters.append(ParkingSession.vehicle_class == vehicle_class)
    if plate:
        needle = normalise_plate(plate) or plate.upper()
        filters.append(ParkingSession.plate_in.ilike(f"%{needle}%"))
    if card:
        filters.append(ParkingSession.card_uid == card)
    if type_:
        filters.append(ParkingSession.vehicle_type == type_)
    if color:
        filters.append(ParkingSession.color_name == color)
    if flag == "needs_review":
        filters.append(ParkingSession.needs_review.is_(True))
    elif flag == "mismatch":
        filters.append(ParkingSession.mismatch_flag.is_(True))
    elif flag == "sim":
        filters.append(ParkingSession.sim.is_(True))

    stmt = session_rows()
    if filters:
        stmt = stmt.where(*filters)

    total = (
        await session.execute(
            select(func.count()).select_from(ParkingSession).where(*filters)
            if filters
            else select(func.count()).select_from(ParkingSession)
        )
    ).scalar_one()

    rows = (
        await session.execute(
            stmt.order_by(ParkingSession.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()

    return Page[SessionOut](
        items=[row_out(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/review", response_model=Page[SessionOut])
async def review_queue(
    session: DbSession,
    user: CurrentUser,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=500),
) -> Page[SessionOut]:
    """FR-8.8: only sessions a human still has to look at."""
    condition = ParkingSession.needs_review.is_(True) | ParkingSession.mismatch_flag.is_(True)
    total = (
        await session.execute(
            select(func.count()).select_from(ParkingSession).where(condition)
        )
    ).scalar_one()
    rows = (
        await session.execute(
            session_rows()
            .where(condition)
            .order_by(ParkingSession.created_at.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    return Page[SessionOut](
        items=[row_out(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{session_id}", response_model=SessionOut)
async def get_session_detail(session_id: int, session: DbSession, user: CurrentUser) -> SessionOut:
    out = await session_out(session, session_id)
    if out is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")
    return out


@router.patch("/{session_id}", response_model=SessionOut)
async def patch_session(
    session_id: int,
    body: SessionPatch,
    session: DbSession,
    user: RequireOperator,
    request: Request,
) -> SessionOut:
    """Correct a plate, resolve a review, or force-close (FR-3.9, FR-8.8).

    A plate correction keeps the model's original answer in plate_in_original,
    so "how often was the OCR wrong" stays answerable after the humans have
    tidied up (doc 06 section 7.3).
    """
    ps = await session.get(ParkingSession, session_id)
    if ps is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")

    changes: dict[str, list] = {}

    if body.plate_in is not None:
        corrected = normalise_plate(body.plate_in)
        if ps.plate_in_original is None:
            ps.plate_in_original = ps.plate_in
        changes["plate_in"] = [ps.plate_in, corrected]
        ps.plate_in = corrected
    if body.plate_out is not None:
        corrected = normalise_plate(body.plate_out)
        changes["plate_out"] = [ps.plate_out, corrected]
        ps.plate_out = corrected
    if body.vehicle_type is not None:
        changes["vehicle_type"] = [str(ps.vehicle_type), body.vehicle_type.value]
        ps.vehicle_type = body.vehicle_type
    if body.color_name is not None:
        changes["color_name"] = [str(ps.color_name), body.color_name.value]
        ps.color_name = body.color_name
    if body.needs_review is not None:
        changes["needs_review"] = [ps.needs_review, body.needs_review]
        ps.needs_review = body.needs_review
    if body.mismatch_flag is not None:
        changes["mismatch_flag"] = [ps.mismatch_flag, body.mismatch_flag]
        ps.mismatch_flag = body.mismatch_flag

    if body.force_close:
        if ps.status not in (SessionStatus.PENDING, SessionStatus.OPEN):
            raise HTTPException(
                status.HTTP_409_CONFLICT, f"Session is already {ps.status}"
            )
        changes["status"] = [str(ps.status), SessionStatus.FORCE_CLOSED.value]
        await linker.on_session_closed(session, ps)
        await session_engine.finalise(
            session, ps, datetime.now(timezone.utc), SessionStatus.FORCE_CLOSED
        )

    await audit(
        session,
        user,
        "session.patch",
        "session",
        session_id,
        {"changes": changes, "note": body.note},
        request,
    )
    await session.commit()
    return await session_out(session, session_id)
```

In `platform/backend/app/api/v1/vehicles.py`:

1. Fix the imports:
   - Delete the line `from sqlalchemy.orm import aliased`.
   - Replace `from ...models import Card, ParkingSession, Slot, Vehicle` with
     `from ...models import Card, ParkingSession, Vehicle`.
   - Replace `from .sessions import _to_out` with
     `from .sessions import row_out, session_rows`.
2. In `vehicle_sessions`, delete the line `    slot = aliased(Slot)`, and replace the
   `rows = (...)` statement and the `return` with:

```python
    rows = (
        await session.execute(
            session_rows()
            .where(ParkingSession.vehicle_id == vehicle_id)
            .order_by(ParkingSession.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    return Page[SessionOut](
        items=[row_out(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )
```

- [ ] **Step 6: The CSV column**

In `platform/backend/app/api/v1/export.py`, in `export_sessions`:
- Change the last header line `        "slot_code", "link_confidence", "needs_review", "mismatch_flag", "sim",`
  to `        "slot_code", "link_confidence", "needs_review", "mismatch_flag", "sim", "vehicle_class",`.
- Change the record line `            ps.needs_review, ps.mismatch_flag, ps.sim,` to
  `            ps.needs_review, ps.mismatch_flag, ps.sim, str(ps.vehicle_class or ""),`.

The column goes last, so a spreadsheet built on the old columns keeps working.

- [ ] **Step 7: Run the backend suite**

Run: `PYTEST tests`
Expected: PASS.

- [ ] **Step 8: Write the sessions scenario**

Create `platform/backend/tests/db_scenarios/sessions.py`:

```python
"""Sessions and the KPI row against a real PostgreSQL - spec 2026-09-17
sections 4.4 and 4.6.

Run with dbx.sh pyrun on a freshly migrated throwaway database, never on `spl`.
"""

import asyncio
from datetime import datetime, timedelta, timezone

from app.api.v1 import sessions, stats, vehicles
from app.api.v1.stats import local_day_start
from app.db import WorkerSessionLocal
from app.models import Card, ParkingSession, User, Vehicle
from sp_schemas import CardKind, SessionStatus, UserRole, VehicleClass

MOTO, CAR = VehicleClass.MOTORBIKE, VehicleClass.CAR


def stay(card, vehicle_class, status, fee, exit_ts, **extra) -> ParkingSession:
    entry = exit_ts - timedelta(hours=1)
    return ParkingSession(
        card_uid=card, vehicle_class=vehicle_class, status=status, fee=fee,
        entry_ts=entry, exit_ts=exit_ts, created_at=entry, **extra,
    )


def listing(db, viewer, **filters):
    arguments = dict(
        from_=None, to=None, status_filter=None, vehicle_class=None, plate=None,
        card=None, type_=None, color=None, flag=None, page=1, page_size=50,
    )
    arguments.update(filters)
    return sessions.list_sessions(db, viewer, **arguments)


async def main() -> None:
    today = local_day_start(datetime.now(timezone.utc))
    async with WorkerSessionLocal() as db:
        viewer = User(username="harness-viewer", password_hash="x", role=UserRole.VIEWER)
        tagged = Vehicle(plate_norm="59F123456", plate_text="59F1-234.56", vehicle_class=MOTO)
        db.add_all([viewer, tagged])
        await db.flush()
        db.add_all([
            Card(uid="REG0001", kind=CardKind.REGISTERED, vehicle_id=tagged.id),
            Card(uid="GUEST-1"),
        ])
        await db.flush()
        rows = [
            # Closed today, lot time: counted as revenue.
            stay("REG0001", MOTO, SessionStatus.CLOSED, 2_000, today + timedelta(hours=9), vehicle_id=tagged.id),
            stay("GUEST-1", MOTO, SessionStatus.FORCE_CLOSED, 13_000, today + timedelta(hours=22)),
            stay("GUEST-1", CAR, SessionStatus.CLOSED, 0, today + timedelta(hours=10)),
            # Closed a minute before the lot's midnight: yesterday.
            stay("GUEST-1", MOTO, SessionStatus.CLOSED, 3_000, today - timedelta(minutes=1)),
            # Not revenue: no fee computed, or never closed.
            stay("GUEST-1", MOTO, SessionStatus.CLOSED, None, today + timedelta(hours=11)),
            stay("GUEST-1", MOTO, SessionStatus.ABANDONED, 5_000, today + timedelta(hours=12)),
        ]
        db.add_all(rows)
        await db.commit()
        viewer_id, tagged_id, tag_session_id = viewer.id, tagged.id, rows[0].id

    async with WorkerSessionLocal() as db:
        viewer = await db.get(User, viewer_id)

        summary = await stats.summary(db, viewer)
        assert (summary.revenue_today.motorbike, summary.revenue_today.car) == (15_000, 0), summary
        # Entries on the lot's day: every stay above but yesterday's.
        assert summary.entries_today == 5, summary

        cars = await listing(db, viewer, vehicle_class=CAR)
        assert [item.vehicle_class for item in cars.items] == [CAR], cars.items

        detail = await sessions.get_session_detail(tag_session_id, db, viewer)
        assert (detail.card_kind, detail.registered_plate) == (CardKind.REGISTERED, "59F1-234.56"), detail

        history = await vehicles.vehicle_sessions(tagged_id, db, viewer, page=1, page_size=50)
        assert [item.registered_plate for item in history.items] == ["59F1-234.56"], history.items

        guests = await listing(db, viewer, card="GUEST-1")
        assert len(guests.items) == 5, guests.items
        assert {item.card_kind for item in guests.items} == {CardKind.GUEST}, guests.items
        assert all(item.registered_plate is None for item in guests.items), guests.items

    print("SESSIONS OK")


asyncio.run(main())
```

- [ ] **Step 9: Run the scenario**

Run: `SCENARIO sessions`
Expected: the last line is `SESSIONS OK`.

- [ ] **Step 10: The five gates**

Run gates 1–5. Expected: every gate is clean, and gate 4 changes `api.d.ts`
(`vehicle_class` on the sessions list, `StatsSummary` on the summary).

- [ ] **Step 11: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b add platform/backend/app/api/v1/sessions.py platform/backend/app/api/v1/vehicles.py platform/backend/app/api/v1/export.py platform/backend/app/api/v1/stats.py platform/backend/tests/test_stats_summary.py platform/backend/tests/db_scenarios/sessions.py platform/frontend/src/types/api.d.ts
git -C D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b commit -m "feat: class and card kind on sessions, revenue today on the lot's local day"
```

---
### Task 5: The Cards page

Spec §5.1.

**Files:**
- Modify: `platform/frontend/src/lib/types.ts` (the `Card` interface, plus new types)
- Modify: `platform/frontend/src/lib/api.ts` (`api.put`)
- Create: `platform/frontend/src/app/admin/cards/page.tsx`
- Modify: `platform/frontend/src/app/admin/layout.tsx` (nav entry)
- Modify: `platform/frontend/src/app/admin/page.tsx` (alert links)
- Modify: `platform/frontend/src/app/admin/sessions/page.tsx` (reads `?card=`)

**Interfaces:**
- Consumes (Task 3): `GET/POST /api/v1/cards`, `PATCH /api/v1/cards/{uid}`, and
  `PUT/DELETE /api/v1/cards/{uid}/registration`, with their 409 and 422 messages.
- Produces:
  - TypeScript types `CardKind`, `CardVehicle` and `CardRegistration`, and `Card`
    with `kind` and `vehicle`.
  - `api.put<T>(path, body)`.
  - The page `/admin/cards`, which reads `?q=`.
  - `/admin/sessions` reads `?card=`.

There is no frontend test runner in this repository. The checks are gate 5 (`tsc`)
and the visual check in Task 9.

- [ ] **Step 1: Types and `api.put`**

In `platform/frontend/src/lib/types.ts`, replace the whole `export interface Card { ... }`
block with:

```ts
export type CardKind = "guest" | "registered";

/** The vehicle a registered tag is bound to. */
export interface CardVehicle {
  id: number;
  plate_text: string | null;
  vehicle_class: VehicleClass | null;
  owner_name: string | null;
  owner_ref: string | null;
}

export interface Card {
  uid: string;
  label: string | null;
  status: CardStatus;
  kind: CardKind;
  issued_at: string;
  blocked_reason: string | null;
  open_session_id: number | null;
  vehicle: CardVehicle | null;
}

/** Body of PUT /api/v1/cards/{uid}/registration, and CardCreate.registration. */
export interface CardRegistration {
  plate: string;
  vehicle_class: VehicleClass;
  owner_name: string | null;
  owner_ref: string | null;
}
```

In `platform/frontend/src/lib/api.ts`, inside `export const api = { ... }`, after the
`patch:` entry, add:

```ts
  put: <T>(path: string, body: unknown) =>
    request<T>(path, { method: "PUT", body: JSON.stringify(body) }),
```

- [ ] **Step 2: The page**

Create `platform/frontend/src/app/admin/cards/page.tsx`:

```tsx
"use client";

/**
 * Cards and registered tags - spec 2026-09-17 section 5.1, FR-2.3.
 *
 * A guest card is dispensed at entry and returned at exit. A registered tag is
 * bound to one vehicle and verifies it at both barriers. The API refuses a
 * change that would disturb a session in progress (409); this page says why,
 * in the API's own words.
 */

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useState } from "react";

import { ApiError, api, can, qs, tokens } from "@/lib/api";
import { fmtDateTime, labelise } from "@/lib/format";
import {
  Badge,
  Button,
  Card,
  ErrorNote,
  Field,
  Sheet,
  Spinner,
  Table,
  inputClass,
} from "@/components/ui";
import type {
  Card as RfidCard,
  CardRegistration,
  CardStatus,
  Page,
  VehicleClass,
} from "@/lib/types";

const PAGE_SIZE = 50;

const STATUSES: CardStatus[] = ["available", "in_use", "blocked", "lost"];

const STATUS_TONE: Record<CardStatus, "green" | "sky" | "red" | "amber"> = {
  available: "green",
  in_use: "sky",
  blocked: "red",
  lost: "amber",
};

const NO_REGISTRATION: CardRegistration = {
  plate: "",
  vehicle_class: "motorbike",
  owner_name: null,
  owner_ref: null,
};

/** An API refusal in plain words: the backend's own sentence when it sent one. */
function explain(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 403) return "Your role cannot change cards.";
    if (error.status === 422 && error.message.startsWith("[")) {
      return "Check the form: a card needs a UID, and a registered tag also needs a plate and a vehicle class.";
    }
    return error.message;
  }
  return error instanceof Error ? error.message : String(error);
}

export default function CardsPage() {
  const queryClient = useQueryClient();
  const editable = can(tokens.user()?.role, "operator");
  const [filters, setFilters] = useState({ kind: "", status: "", q: "" });
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<RfidCard | null>(null);
  const [issuing, setIssuing] = useState(false);

  // An overview alert links here as /admin/cards?q=<uid>. Read once on mount:
  // useSearchParams would need a Suspense boundary to build.
  useEffect(() => {
    const q = new URLSearchParams(window.location.search).get("q");
    if (q) setFilters((current) => ({ ...current, q }));
  }, []);

  const query = qs({ ...filters, page, page_size: PAGE_SIZE });
  const cards = useQuery({
    queryKey: ["cards", query],
    queryFn: () => api.get<Page<RfidCard>>(`/api/v1/cards${query}`),
  });

  const changed = async (card: RfidCard | null) => {
    setSelected(card);
    await queryClient.invalidateQueries({ queryKey: ["cards"] });
  };

  const update = (key: keyof typeof filters, value: string) => {
    setFilters((current) => ({ ...current, [key]: value }));
    setPage(1);
  };

  const pages = Math.max(1, Math.ceil((cards.data?.total ?? 0) / PAGE_SIZE));

  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900 dark:text-slate-100">Cards</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            {cards.data?.total ?? 0} card(s). Guest cards are dispensed at entry; a registered
            tag is bound to one vehicle and checked at both barriers.
          </p>
        </div>
        {editable && (
          <Button variant="primary" onClick={() => setIssuing(true)}>
            Issue card
          </Button>
        )}
      </header>

      <Card title="Filters">
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Kind">
            <select
              className={inputClass}
              value={filters.kind}
              onChange={(e) => update("kind", e.target.value)}
            >
              <option value="">Any</option>
              <option value="registered">Registered tag</option>
              <option value="guest">Guest card</option>
            </select>
          </Field>
          <Field label="Status">
            <select
              className={inputClass}
              value={filters.status}
              onChange={(e) => update("status", e.target.value)}
            >
              <option value="">Any</option>
              {STATUSES.map((status) => (
                <option key={status} value={status}>
                  {labelise(status)}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Search">
            <input
              className={inputClass}
              placeholder="UID, plate or owner"
              value={filters.q}
              onChange={(e) => update("q", e.target.value)}
            />
          </Field>
        </div>
      </Card>

      <Card>
        {cards.isLoading ? (
          <Spinner />
        ) : cards.error ? (
          <ErrorNote error={cards.error} />
        ) : (
          <>
            <Table
              empty={(cards.data?.items.length ?? 0) === 0}
              head={["UID", "Kind", "Status", "Inside on", "Vehicle", "Owner", "Issued", "Block reason"]}
            >
              {(cards.data?.items ?? []).map((card) => (
                <tr
                  key={card.uid}
                  onClick={() => setSelected(card)}
                  className="cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-800/60"
                >
                  <td className="px-3 py-2 font-mono text-xs">{card.uid}</td>
                  <td className="px-3 py-2">
                    <Badge tone={card.kind === "registered" ? "violet" : "slate"}>
                      {card.kind === "registered" ? "registered" : "guest"}
                    </Badge>
                  </td>
                  <td className="px-3 py-2">
                    <Badge tone={STATUS_TONE[card.status]}>{labelise(card.status)}</Badge>
                  </td>
                  <td className="px-3 py-2">
                    {card.open_session_id ? (
                      <Link
                        href={`/admin/sessions?card=${encodeURIComponent(card.uid)}`}
                        onClick={(e) => e.stopPropagation()}
                        className="text-sky-600 hover:underline dark:text-sky-400"
                      >
                        Session {card.open_session_id}
                      </Link>
                    ) : (
                      "—"
                    )}
                  </td>
                  <td className="px-3 py-2 whitespace-nowrap">
                    {card.vehicle ? (
                      <>
                        <span className="font-mono">{card.vehicle.plate_text}</span>
                        <span className="ml-1.5 text-xs text-slate-500">
                          {labelise(card.vehicle.vehicle_class)}
                        </span>
                      </>
                    ) : (
                      "—"
                    )}
                  </td>
                  <td className="px-3 py-2">
                    {card.vehicle?.owner_name ?? "—"}
                    {card.vehicle?.owner_ref && (
                      <span className="ml-1.5 text-xs text-slate-500">{card.vehicle.owner_ref}</span>
                    )}
                  </td>
                  <td className="px-3 py-2 whitespace-nowrap">{fmtDateTime(card.issued_at)}</td>
                  <td className="px-3 py-2 text-xs text-slate-500">{card.blocked_reason ?? "—"}</td>
                </tr>
              ))}
            </Table>

            <div className="mt-3 flex items-center justify-between text-sm">
              <span className="text-slate-500">
                Page {page} of {pages}
              </span>
              <div className="flex gap-2">
                <Button size="sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
                  Previous
                </Button>
                <Button size="sm" disabled={page >= pages} onClick={() => setPage((p) => p + 1)}>
                  Next
                </Button>
              </div>
            </div>
          </>
        )}
      </Card>

      <IssueSheet
        open={issuing}
        onClose={() => setIssuing(false)}
        onIssued={async (card) => {
          setIssuing(false);
          await changed(card);
        }}
      />
      <CardSheet
        card={selected}
        editable={editable}
        onClose={() => setSelected(null)}
        onChanged={changed}
      />
    </div>
  );
}

function RegistrationFields({
  value,
  onChange,
}: {
  value: CardRegistration;
  onChange: (next: CardRegistration) => void;
}) {
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <Field label="Plate" hint="Any format, for example 59F1-234.56">
        <input
          className={`${inputClass} font-mono`}
          value={value.plate}
          onChange={(e) => onChange({ ...value, plate: e.target.value })}
        />
      </Field>
      <Field label="Vehicle class">
        <select
          className={inputClass}
          value={value.vehicle_class}
          onChange={(e) => onChange({ ...value, vehicle_class: e.target.value as VehicleClass })}
        >
          <option value="motorbike">Motorbike</option>
          <option value="car">Car</option>
        </select>
      </Field>
      <Field label="Owner name">
        <input
          className={inputClass}
          value={value.owner_name ?? ""}
          onChange={(e) => onChange({ ...value, owner_name: e.target.value || null })}
        />
      </Field>
      <Field label="Owner ref" hint="For example a student ID">
        <input
          className={inputClass}
          value={value.owner_ref ?? ""}
          onChange={(e) => onChange({ ...value, owner_ref: e.target.value || null })}
        />
      </Field>
    </div>
  );
}

function Refusal({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <p className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700 dark:bg-rose-950/40 dark:text-rose-300">
      {message}
    </p>
  );
}

function IssueSheet({
  open,
  onClose,
  onIssued,
}: {
  open: boolean;
  onClose: () => void;
  onIssued: (card: RfidCard) => Promise<void>;
}) {
  const [uid, setUid] = useState("");
  const [label, setLabel] = useState("");
  const [registered, setRegistered] = useState(false);
  const [registration, setRegistration] = useState<CardRegistration>(NO_REGISTRATION);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      const card = await api.post<RfidCard>("/api/v1/cards", {
        uid: uid.trim(),
        label: label.trim() || null,
        registration: registered ? registration : null,
      });
      setUid("");
      setLabel("");
      setRegistered(false);
      setRegistration(NO_REGISTRATION);
      await onIssued(card);
    } catch (exc) {
      setError(explain(exc));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Sheet open={open} onClose={onClose} title="Issue a card" width="max-w-lg">
      <div className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="UID">
            <input
              className={`${inputClass} font-mono`}
              value={uid}
              onChange={(e) => setUid(e.target.value.toUpperCase())}
            />
          </Field>
          <Field label="Label" hint="Optional">
            <input className={inputClass} value={label} onChange={(e) => setLabel(e.target.value)} />
          </Field>
        </div>
        <label className="flex items-center gap-2 text-sm text-slate-700 dark:text-slate-200">
          <input
            type="checkbox"
            checked={registered}
            onChange={(e) => setRegistered(e.target.checked)}
          />
          Registered tag, bound to one vehicle
        </label>
        {registered && <RegistrationFields value={registration} onChange={setRegistration} />}
        <Refusal message={error} />
        <Button variant="primary" onClick={submit} disabled={busy || !uid.trim()}>
          Issue
        </Button>
      </div>
    </Sheet>
  );
}

function CardSheet({
  card,
  editable,
  onClose,
  onChanged,
}: {
  card: RfidCard | null;
  editable: boolean;
  onClose: () => void;
  onChanged: (card: RfidCard | null) => Promise<void>;
}) {
  const [registration, setRegistration] = useState<CardRegistration>(NO_REGISTRATION);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // Opening a card fills the form with its current vehicle.
  useEffect(() => {
    setError(null);
    setReason("");
    setRegistration(
      card?.vehicle
        ? {
            plate: card.vehicle.plate_text ?? "",
            vehicle_class: card.vehicle.vehicle_class ?? "motorbike",
            owner_name: card.vehicle.owner_name,
            owner_ref: card.vehicle.owner_ref,
          }
        : NO_REGISTRATION,
    );
  }, [card]);

  const act = async (request: () => Promise<RfidCard>) => {
    setBusy(true);
    setError(null);
    try {
      await onChanged(await request());
    } catch (exc) {
      setError(explain(exc));
    } finally {
      setBusy(false);
    }
  };

  if (!card) return null;
  const path = `/api/v1/cards/${encodeURIComponent(card.uid)}`;
  const registered = card.kind === "registered";
  const outOfService = card.status === "blocked" || card.status === "lost";

  return (
    <Sheet open onClose={onClose} title={`Card ${card.uid}`} width="max-w-lg">
      <div className="space-y-5">
        <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
          <Detail term="Kind" value={registered ? "Registered tag" : "Guest card"} />
          <Detail term="Status" value={labelise(card.status)} />
          <Detail term="Label" value={card.label ?? "—"} />
          <Detail term="Issued" value={fmtDateTime(card.issued_at)} />
          <Detail term="Inside on" value={card.open_session_id ? `Session ${card.open_session_id}` : "—"} />
          <Detail term="Block reason" value={card.blocked_reason ?? "—"} />
        </dl>

        {editable ? (
          <>
            <section className="space-y-3 border-t border-slate-200 pt-4 dark:border-slate-800">
              <h3 className="text-sm font-semibold text-slate-800 dark:text-slate-100">
                {registered ? "Registered vehicle" : "Register to a vehicle"}
              </h3>
              <RegistrationFields value={registration} onChange={setRegistration} />
              <div className="flex flex-wrap gap-2">
                <Button
                  variant="primary"
                  disabled={busy || !registration.plate.trim()}
                  onClick={() => act(() => api.put<RfidCard>(`${path}/registration`, registration))}
                >
                  {registered ? "Save vehicle" : "Register"}
                </Button>
                {registered && (
                  <Button
                    disabled={busy}
                    onClick={() => act(() => api.delete<RfidCard>(`${path}/registration`))}
                  >
                    Unregister
                  </Button>
                )}
              </div>
            </section>

            <section className="space-y-3 border-t border-slate-200 pt-4 dark:border-slate-800">
              <h3 className="text-sm font-semibold text-slate-800 dark:text-slate-100">Status</h3>
              {outOfService ? (
                <Button
                  disabled={busy}
                  onClick={() => act(() => api.patch<RfidCard>(path, { status: "available" }))}
                >
                  Return to service
                </Button>
              ) : (
                <div className="flex flex-wrap items-end gap-2">
                  <Field label="Reason for blocking">
                    <input
                      className={inputClass}
                      value={reason}
                      onChange={(e) => setReason(e.target.value)}
                    />
                  </Field>
                  <Button
                    variant="danger"
                    disabled={busy || !reason.trim()}
                    onClick={() =>
                      act(() =>
                        api.patch<RfidCard>(path, { status: "blocked", blocked_reason: reason.trim() }),
                      )
                    }
                  >
                    Block
                  </Button>
                  <Button
                    disabled={busy}
                    onClick={() => act(() => api.patch<RfidCard>(path, { status: "lost" }))}
                  >
                    Mark lost
                  </Button>
                </div>
              )}
            </section>
          </>
        ) : (
          <p className="text-sm text-slate-500">Changing a card needs the operator role.</p>
        )}

        <Refusal message={error} />
      </div>
    </Sheet>
  );
}

function Detail({ term, value }: { term: string; value: React.ReactNode }) {
  return (
    <div>
      <dt className="text-xs uppercase tracking-wide text-slate-500">{term}</dt>
      <dd className="font-medium text-slate-800 dark:text-slate-100">{value}</dd>
    </div>
  );
}
```

- [ ] **Step 3: Nav entry, alert links, and the sessions page's `?card=`**

In `platform/frontend/src/app/admin/layout.tsx`, add `CreditCard,` to the
`lucide-react` import list after `ClipboardCheck,`. In `NAV`, after the Vehicles
entry, add:

```ts
  { href: "/admin/cards", label: "Cards", icon: CreditCard },
```

In `platform/frontend/src/app/admin/page.tsx`, add `import Link from "next/link";`
after the `@tanstack/react-query` import. In the unacknowledged-alerts list, replace
`                <span>{alert.message}</span>` with:

```tsx
                <span>{alert.message}</span>
                {alert.entity === "card" && alert.entity_id && (
                  <Link
                    href={`/admin/cards?q=${encodeURIComponent(alert.entity_id)}`}
                    className="underline"
                  >
                    View card
                  </Link>
                )}
```

In `platform/frontend/src/app/admin/sessions/page.tsx`, change
`import { useMemo, useState } from "react";` to
`import { useEffect, useMemo, useState } from "react";`. Directly after the
`const [selected, setSelected] = ...` line, add:

```tsx
  // The Cards page links an open session here as /admin/sessions?card=<uid>.
  useEffect(() => {
    const card = new URLSearchParams(window.location.search).get("card");
    if (card) setFilters((current) => ({ ...current, card }));
  }, []);
```

- [ ] **Step 4: The five gates**

Run gates 1–5. Expected: every gate is clean, `api.d.ts` does not change, and gate 5
(`tsc --noEmit`) passes.

- [ ] **Step 5: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b add platform/frontend/src/lib/types.ts platform/frontend/src/lib/api.ts platform/frontend/src/app/admin/cards/page.tsx platform/frontend/src/app/admin/layout.tsx platform/frontend/src/app/admin/page.tsx platform/frontend/src/app/admin/sessions/page.tsx
git -C D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b commit -m "feat: a Cards page to issue cards and register tags to vehicles"
```

---
### Task 6: Fee settings per class, class and card kind on sessions, revenue today

Spec §5.2–§5.5.

**Files:**
- Modify: `platform/frontend/src/lib/types.ts` (`VehicleType`, `ParkingSession`, `FeePolicy`, new types)
- Modify: `platform/frontend/src/lib/format.ts` (`fmtDong`)
- Create: `platform/frontend/src/components/fee-policy-editor.tsx`
- Modify: `platform/frontend/src/app/admin/settings/page.tsx` (imports, header, `FeeSection` removed)
- Modify: `platform/frontend/src/app/admin/sessions/page.tsx` (class filter and column)
- Modify: `platform/frontend/src/app/admin/review/page.tsx` (badges, registered plate)
- Modify: `platform/frontend/src/components/session-sheet.tsx` (three details)
- Modify: `platform/frontend/src/app/admin/page.tsx` (summary type, revenue KPI, ticker)

**Interfaces:**
- Consumes:
  - `GET/POST/PATCH /api/v1/settings/fee_policy` and `POST /api/v1/settings/fee_quote`
    (Task 1), with their 422 shapes: FastAPI's list of `{loc, msg}`, where a model
    check's `msg` starts with `<field>: `
  - `SessionOut.vehicle_class`, `.card_kind` and `.registered_plate`, and
    `GET /api/v1/stats/summary` as `StatsSummary` (Task 4)
  - admin events carrying `vehicle_class`, `card_kind` and `expected_plate` (Task 2)
- Produces:
  - TypeScript types `FeeMode`, `NightBasis`, `FeePolicyInput`, `FeeQuote` and
    `StatsSummary`, with `FeePolicy` and `ParkingSession` extended
  - `fmtDong(amount)`
  - the component `FeePolicyEditor({ editable })`

- [ ] **Step 1: Types and `fmtDong`**

In `platform/frontend/src/lib/types.ts`:

1. Replace the `VehicleType` union with:

```ts
export type VehicleType =
  | "sedan" | "suv_crossover" | "hatchback" | "pickup" | "van_minibus" | "truck"
  | "scooter" | "underbone" | "manual_moto" | "big_bike" | "electric_moto" | "other";
```

2. In `interface ParkingSession`, after `  created_at: string;`, add:

```ts
  vehicle_class: VehicleClass | null;
  card_kind: CardKind | null;
  /** A registered tag's plate: what an exit plate is checked against. */
  registered_plate: string | null;
```

3. Replace the whole `export interface FeePolicy { ... }` block with:

```ts
export type FeeMode = "flat" | "block";
export type NightBasis = "entry" | "exit" | "overlap";

export interface FeePolicy {
  id: number;
  name: string;
  vehicle_class: VehicleClass | null;
  mode: FeeMode;
  flat_fee: number;
  night_flat_fee: number | null;
  /** "HH:MM:SS", lot time. */
  night_from: string | null;
  night_basis: NightBasis;
  curfew_at: string | null;
  overtime_block_minutes: number;
  overtime_block_fee: number;
  overnight_fee: number | null;
  free_minutes: number;
  first_block_minutes: number;
  first_block_fee: number;
  additional_block_minutes: number;
  additional_block_fee: number;
  daily_cap: number | null;
  currency: string;
  is_active: boolean;
}

/** The body of POST and PATCH /api/v1/settings/fee_policy. */
export type FeePolicyInput = Omit<FeePolicy, "id">;

export interface FeeQuote {
  duration_s: number;
  fee: number;
  currency: string;
  policy_id: number | null;
  breakdown: string;
}

/** GET /api/v1/stats/summary. */
export interface StatsSummary {
  vehicles_inside: number;
  needs_review: number;
  entries_today: number;
  revenue_today: { motorbike: number; car: number };
}
```

In `platform/frontend/src/lib/format.ts`, after `fmtFee`, add:

```ts
/** Money on the KPI row: "26.000 ₫". */
export function fmtDong(amount: number | null | undefined): string {
  if (amount === null || amount === undefined) return "—";
  return `${vnd.format(amount)} ₫`;
}
```

- [ ] **Step 2: The fee policy editor**

Create `platform/frontend/src/components/fee-policy-editor.tsx`:

```tsx
"use client";

/**
 * Fee policies per vehicle class - spec 2026-09-17 section 5.2.
 *
 * One tab per class. The form follows the policy's mode, and the preview quotes
 * the UNSAVED draft (POST /api/v1/settings/fee_quote), so an admin sees what a
 * change charges before saving it. A 422 from the API appears under the field
 * it names.
 */

import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";

import { ApiError, api } from "@/lib/api";
import { TZ, fmtFee } from "@/lib/format";
import { Badge, Button, Card, ErrorNote, Field, Spinner, inputClass } from "@/components/ui";
import type {
  FeeMode,
  FeePolicy,
  FeePolicyInput,
  FeeQuote,
  NightBasis,
  VehicleClass,
} from "@/lib/types";

type Tab = VehicleClass | "default";
type FieldErrors = Record<string, string>;
type Setter = (key: keyof FeePolicyInput, value: FeePolicyInput[keyof FeePolicyInput]) => void;

const TABS: { key: Tab; label: string }[] = [
  { key: "motorbike", label: "Motorbike" },
  { key: "car", label: "Car" },
  { key: "default", label: "Default (no class)" },
];

/** Parent spec section 5.1's worked examples, in lot time. */
const EXAMPLES = [
  { label: "08:00 → 18:01", entry: "08:00", exit: "18:01", nextDay: false },
  { label: "08:00 → 21:01", entry: "08:00", exit: "21:01", nextDay: false },
  { label: "20:00 → 23:30", entry: "20:00", exit: "23:30", nextDay: false },
  { label: "Overnight, 20:00 → 07:00", entry: "20:00", exit: "07:00", nextDay: true },
];

function classOf(tab: Tab): VehicleClass | null {
  return tab === "default" ? null : tab;
}

function blankPolicy(tab: Tab): FeePolicyInput {
  return {
    name: "",
    vehicle_class: classOf(tab),
    mode: "flat",
    flat_fee: 0,
    night_flat_fee: null,
    night_from: null,
    night_basis: "overlap",
    curfew_at: null,
    overtime_block_minutes: 60,
    overtime_block_fee: 0,
    overnight_fee: null,
    free_minutes: 15,
    first_block_minutes: 60,
    first_block_fee: 10000,
    additional_block_minutes: 60,
    additional_block_fee: 10000,
    daily_cap: null,
    currency: "VND",
    is_active: false,
  };
}

function inputOf(policy: FeePolicy): FeePolicyInput {
  const copy: Partial<FeePolicy> = { ...policy };
  delete copy.id;
  return copy as FeePolicyInput;
}

/** Today's date in the lot's timezone, as YYYY-MM-DD. */
function lotToday(): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: TZ }).format(new Date());
}

function addDays(day: string, days: number): string {
  const date = new Date(`${day}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

/** A datetime-local value, read as lot time. Vietnam keeps +07:00 all year. */
function lotInstant(local: string): string {
  return `${local.length === 16 ? `${local}:00` : local}+07:00`;
}

/** An API error keyed by field. FastAPI's 422 is a list of {loc, msg}; a model
 * check names its field at the start of msg ("night_from: required when ..."). */
function fieldErrors(error: unknown): FieldErrors {
  if (!(error instanceof ApiError)) {
    return { form: error instanceof Error ? error.message : String(error) };
  }
  if (error.status !== 422) return { form: error.message };
  try {
    const detail = JSON.parse(error.message) as { loc?: (string | number)[]; msg: string }[];
    const errors: FieldErrors = {};
    for (const item of detail) {
      const last = item.loc?.[item.loc.length - 1];
      let field = typeof last === "string" && last !== "body" && last !== "policy" ? last : "form";
      let message = item.msg.replace(/^Value error, /, "");
      const named = /^([a-z_]+): (.*)$/.exec(message);
      if (named) {
        field = named[1];
        message = named[2];
      }
      errors[field] = message;
    }
    return errors;
  } catch {
    return { form: error.message };
  }
}

export function FeePolicyEditor({ editable }: { editable: boolean }) {
  const queryClient = useQueryClient();
  const policies = useQuery({
    queryKey: ["fee-policies"],
    queryFn: () => api.get<FeePolicy[]>("/api/v1/settings/fee_policy"),
  });
  const [tab, setTab] = useState<Tab>("motorbike");
  const [editing, setEditing] = useState<number | "new" | null>(null);
  const [draft, setDraft] = useState<FeePolicyInput | null>(null);
  const [errors, setErrors] = useState<FieldErrors>({});
  const [note, setNote] = useState<string | null>(null);

  const inTab = useMemo(
    () => (policies.data ?? []).filter((policy) => policy.vehicle_class === classOf(tab)),
    [policies.data, tab],
  );
  const active = inTab.find((policy) => policy.is_active) ?? null;

  // A tab opens on its active policy, or its first one. Saving reloads the list,
  // which reopens the tab the same way.
  useEffect(() => {
    const list = (policies.data ?? []).filter((policy) => policy.vehicle_class === classOf(tab));
    const first = list.find((policy) => policy.is_active) ?? list[0] ?? null;
    setEditing(first ? first.id : null);
    setDraft(first ? inputOf(first) : null);
    setErrors({});
  }, [tab, policies.data]);

  const open = (policy: FeePolicy) => {
    setEditing(policy.id);
    setDraft(inputOf(policy));
    setErrors({});
    setNote(null);
  };

  const create = () => {
    setEditing("new");
    setDraft(blankPolicy(tab));
    setErrors({});
    setNote(null);
  };

  const set: Setter = (key, value) =>
    setDraft((current) => (current ? ({ ...current, [key]: value } as FeePolicyInput) : current));

  const save = async () => {
    if (!draft) return;
    setErrors({});
    setNote(null);
    try {
      const saved =
        editing === "new" || editing === null
          ? await api.post<FeePolicy>("/api/v1/settings/fee_policy", draft)
          : await api.patch<FeePolicy>(`/api/v1/settings/fee_policy/${editing}`, draft);
      setNote(`Saved "${saved.name}". It applies to sessions that close from now on.`);
      await queryClient.invalidateQueries({ queryKey: ["fee-policies"] });
    } catch (exc) {
      setErrors(fieldErrors(exc));
    }
  };

  if (policies.isLoading) return <Spinner />;
  if (policies.error) return <ErrorNote error={policies.error} />;

  const tabLabel = TABS.find((option) => option.key === tab)?.label ?? "";
  const replaces = draft?.is_active && active && active.id !== editing ? active : null;

  return (
    <Card title="Fee policies">
      <div className="mb-4 flex flex-wrap gap-1 border-b border-slate-200 dark:border-slate-800">
        {TABS.map((option) => (
          <button
            key={option.key}
            onClick={() => setTab(option.key)}
            className={[
              "-mb-px border-b-2 px-3 py-2 text-sm transition",
              tab === option.key
                ? "border-sky-600 font-medium text-sky-700 dark:text-sky-300"
                : "border-transparent text-slate-600 hover:text-slate-900 dark:text-slate-300",
            ].join(" ")}
          >
            {option.label}
          </button>
        ))}
      </div>

      <div className="grid gap-4 lg:grid-cols-4">
        <aside className="space-y-1.5">
          {inTab.map((policy) => (
            <button
              key={policy.id}
              onClick={() => open(policy)}
              className={[
                "flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-sm",
                editing === policy.id
                  ? "bg-sky-50 text-sky-800 dark:bg-sky-950/50 dark:text-sky-200"
                  : "hover:bg-slate-100 dark:hover:bg-slate-800",
              ].join(" ")}
            >
              <span className="truncate">{policy.name}</span>
              <span className="flex shrink-0 gap-1">
                <Badge>{policy.mode}</Badge>
                {policy.is_active && <Badge tone="green">active</Badge>}
              </span>
            </button>
          ))}
          {inTab.length === 0 && (
            <p className="text-sm text-slate-500">
              No policy for this class yet.
              {tab !== "default" && " Its sessions are billed on the default policy."}
            </p>
          )}
          {editable && (
            <Button size="sm" onClick={create}>
              New policy
            </Button>
          )}
        </aside>

        <div className="space-y-4 lg:col-span-3">
          {draft ? (
            <>
              <PolicyForm draft={draft} errors={errors} editable={editable} set={set} />
              {editable && (
                <div className="flex flex-wrap items-center gap-3 border-t border-slate-200 pt-3 dark:border-slate-800">
                  <Button variant="primary" onClick={save}>
                    Save policy
                  </Button>
                  {replaces && (
                    <span className="text-xs text-amber-700 dark:text-amber-300">
                      Saving switches off &quot;{replaces.name}&quot;, the active {tabLabel.toLowerCase()} policy.
                    </span>
                  )}
                  {errors.form && <span className="text-xs text-rose-600 dark:text-rose-400">{errors.form}</span>}
                  {note && <span className="text-xs text-slate-500">{note}</span>}
                </div>
              )}
              <Preview draft={draft} />
            </>
          ) : (
            <p className="text-sm text-slate-500">Select a policy, or create one.</p>
          )}
        </div>
      </div>
    </Card>
  );
}

function FieldError({ message }: { message?: string }) {
  if (!message) return null;
  return <p className="mt-1 text-xs text-rose-600 dark:text-rose-400">{message}</p>;
}

function NumberField({
  label,
  value,
  onChange,
  error,
  disabled,
  hint,
  nullable = false,
}: {
  label: string;
  value: number | null;
  onChange: (value: number | null) => void;
  error?: string;
  disabled: boolean;
  hint?: string;
  nullable?: boolean;
}) {
  return (
    <div>
      <Field label={label} hint={hint}>
        <input
          type="number"
          min={0}
          className={inputClass}
          disabled={disabled}
          placeholder={nullable ? "none" : undefined}
          value={value ?? ""}
          onChange={(e) =>
            onChange(e.target.value === "" ? (nullable ? null : 0) : Number(e.target.value))
          }
        />
      </Field>
      <FieldError message={error} />
    </div>
  );
}

function TimeField({
  label,
  value,
  onChange,
  error,
  disabled,
}: {
  label: string;
  value: string | null;
  onChange: (value: string | null) => void;
  error?: string;
  disabled: boolean;
}) {
  return (
    <div>
      <Field label={label}>
        <input
          type="time"
          className={inputClass}
          disabled={disabled}
          value={value?.slice(0, 5) ?? ""}
          onChange={(e) => onChange(e.target.value ? `${e.target.value}:00` : null)}
        />
      </Field>
      <FieldError message={error} />
    </div>
  );
}

function PolicyForm({
  draft,
  errors,
  editable,
  set,
}: {
  draft: FeePolicyInput;
  errors: FieldErrors;
  editable: boolean;
  set: Setter;
}) {
  const disabled = !editable;
  return (
    <div className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-3">
        <div>
          <Field label="Name">
            <input
              className={inputClass}
              disabled={disabled}
              value={draft.name}
              onChange={(e) => set("name", e.target.value)}
            />
          </Field>
          <FieldError message={errors.name} />
        </div>
        <Field label="Mode">
          <select
            className={inputClass}
            disabled={disabled}
            value={draft.mode}
            onChange={(e) => set("mode", e.target.value as FeeMode)}
          >
            <option value="flat">Flat, by time of day</option>
            <option value="block">Blocks, by duration</option>
          </select>
        </Field>
        <label className="flex items-end gap-2 pb-2 text-sm text-slate-700 dark:text-slate-200">
          <input
            type="checkbox"
            disabled={disabled}
            checked={draft.is_active}
            onChange={(e) => set("is_active", e.target.checked)}
          />
          Active
        </label>
      </div>

      {draft.mode === "flat" ? (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <NumberField label="Base fee" disabled={disabled} value={draft.flat_fee}
            error={errors.flat_fee} onChange={(value) => set("flat_fee", value ?? 0)} />
          <NumberField label="Night fee" nullable disabled={disabled} value={draft.night_flat_fee}
            error={errors.night_flat_fee} onChange={(value) => set("night_flat_fee", value)} />
          <TimeField label="Night from" disabled={disabled} value={draft.night_from}
            error={errors.night_from} onChange={(value) => set("night_from", value)} />
          <Field label="Night fee applies when the stay">
            <select
              className={inputClass}
              disabled={disabled}
              value={draft.night_basis}
              onChange={(e) => set("night_basis", e.target.value as NightBasis)}
            >
              <option value="overlap">overlaps the night</option>
              <option value="entry">starts at night</option>
              <option value="exit">ends at night</option>
            </select>
          </Field>
          <TimeField label="Curfew" disabled={disabled} value={draft.curfew_at}
            error={errors.curfew_at} onChange={(value) => set("curfew_at", value)} />
          <NumberField label="Overtime block (minutes)" disabled={disabled} value={draft.overtime_block_minutes}
            error={errors.overtime_block_minutes} onChange={(value) => set("overtime_block_minutes", value ?? 60)} />
          <NumberField label="Overtime block fee" disabled={disabled} value={draft.overtime_block_fee}
            error={errors.overtime_block_fee} onChange={(value) => set("overtime_block_fee", value ?? 0)} />
          <NumberField label="Overnight fee" nullable disabled={disabled} value={draft.overnight_fee}
            hint="A stay that crosses midnight" error={errors.overnight_fee}
            onChange={(value) => set("overnight_fee", value)} />
        </div>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          <NumberField label="Free minutes" disabled={disabled} value={draft.free_minutes}
            error={errors.free_minutes} onChange={(value) => set("free_minutes", value ?? 0)} />
          <NumberField label="First block (minutes)" disabled={disabled} value={draft.first_block_minutes}
            error={errors.first_block_minutes} onChange={(value) => set("first_block_minutes", value ?? 60)} />
          <NumberField label="First block fee" disabled={disabled} value={draft.first_block_fee}
            error={errors.first_block_fee} onChange={(value) => set("first_block_fee", value ?? 0)} />
          <NumberField label="Additional block (minutes)" disabled={disabled} value={draft.additional_block_minutes}
            error={errors.additional_block_minutes} onChange={(value) => set("additional_block_minutes", value ?? 60)} />
          <NumberField label="Additional block fee" disabled={disabled} value={draft.additional_block_fee}
            error={errors.additional_block_fee} onChange={(value) => set("additional_block_fee", value ?? 0)} />
          <NumberField label="Daily cap" nullable disabled={disabled} value={draft.daily_cap}
            error={errors.daily_cap} onChange={(value) => set("daily_cap", value)} />
        </div>
      )}
    </div>
  );
}

function Preview({ draft }: { draft: FeePolicyInput }) {
  const today = lotToday();
  const [entry, setEntry] = useState(`${today}T08:00`);
  const [exit, setExit] = useState(`${today}T18:01`);

  const quote = useQuery({
    queryKey: ["fee-draft-quote", draft, entry, exit],
    queryFn: () =>
      api.post<FeeQuote>("/api/v1/settings/fee_quote", {
        // A new policy may have no name yet; a quote does not need one.
        policy: { ...draft, name: draft.name || "draft" },
        entry_ts: lotInstant(entry),
        exit_ts: lotInstant(exit),
      }),
    placeholderData: keepPreviousData,
    retry: false,
  });

  const example = (item: (typeof EXAMPLES)[number]) => {
    setEntry(`${today}T${item.entry}`);
    setExit(`${item.nextDay ? addDays(today, 1) : today}T${item.exit}`);
  };

  const problem = quote.error ? Object.values(fieldErrors(quote.error)).join(" ") : null;

  return (
    <section className="space-y-3 rounded-lg border border-slate-200 p-3 dark:border-slate-800">
      <h3 className="text-sm font-semibold text-slate-800 dark:text-slate-100">
        Preview, before saving
      </h3>
      <div className="flex flex-wrap gap-2">
        {EXAMPLES.map((item) => (
          <Button key={item.label} size="sm" onClick={() => example(item)}>
            {item.label}
          </Button>
        ))}
      </div>
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Entry (lot time)">
          <input
            type="datetime-local"
            className={inputClass}
            value={entry}
            onChange={(e) => setEntry(e.target.value)}
          />
        </Field>
        <Field label="Exit (lot time)">
          <input
            type="datetime-local"
            className={inputClass}
            value={exit}
            onChange={(e) => setExit(e.target.value)}
          />
        </Field>
        <div className="text-sm">
          <p className="text-lg font-semibold tabular-nums">
            {quote.data && !problem ? fmtFee(quote.data.fee, quote.data.currency) : "—"}
          </p>
          <p className="text-xs text-slate-500">{problem ?? quote.data?.breakdown}</p>
        </div>
      </div>
    </section>
  );
}
```

- [ ] **Step 3: Use the editor on the settings page**

In `platform/frontend/src/app/admin/settings/page.tsx`:

1. Replace the imports block (from `import { useQuery, useQueryClient }` through
   `import type { AuditEntry, FeePolicy, Page, User } from "@/lib/types";`) with:

```tsx
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, can, qs, tokens } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { Badge, Button, Card, Field, Spinner, Table, inputClass } from "@/components/ui";
import { FeePolicyEditor } from "@/components/fee-policy-editor";
import type { AuditEntry, Page, User } from "@/lib/types";
```

2. Change the doc comment `/** Settings - doc 06 section 7.9: fee policy, thresholds, retention, users, audit. */`
   to `/** Settings - doc 06 section 7.9: fee policies per class, thresholds, retention, users, audit. */`.
   Change the header line `Fee policy, platform thresholds, retention, accounts and the audit log.`
   to `Fee policies per vehicle class, platform thresholds, retention, accounts and the audit log.`

3. Replace `      <FeeSection editable={isAdmin} />` with
   `      <FeePolicyEditor editable={isAdmin} />`.

4. Delete the whole `function FeeSection({ editable }: { editable: boolean }) { ... }`
   function, which ends just before `function ThresholdsSection() {`.

- [ ] **Step 4: Class and card kind on Sessions, Review and the drawer**

In `platform/frontend/src/app/admin/sessions/page.tsx`:

1. Replace the `TYPES` constant with:

```tsx
const TYPES = [
  "", "scooter", "underbone", "manual_moto", "big_bike", "electric_moto",
  "sedan", "suv_crossover", "hatchback", "pickup", "van_minibus", "truck", "other",
];
```

2. In the `useState` for `filters`, add `vehicle_class: ""` after `status: ""`.

3. After the Status `<Field>` in the filter grid, add:

```tsx
          <Field label="Vehicle class">
            <select className={inputClass} value={filters.vehicle_class}
              onChange={(e) => update("vehicle_class", e.target.value)}>
              <option value="">Any</option>
              <option value="motorbike">Motorbike</option>
              <option value="car">Car</option>
            </select>
          </Field>
```

4. Change the table `head` to
   `head={["Plate", "Class", "Type", "Colour", "Card", "Entry", "Exit", "Duration", "Fee", "Slot", "Flags"]}`.
   After the plate `<td>`, add `                  <td className="px-3 py-2">{labelise(row.vehicle_class)}</td>`.
   Replace the card cell,
   `                  <td className="px-3 py-2 font-mono text-xs">{row.card_uid ?? "—"}</td>`, with:

```tsx
                  <td className="px-3 py-2 font-mono text-xs">
                    {row.card_uid ?? "—"}
                    {row.card_kind === "registered" && (
                      <span className="ml-1.5"><Badge tone="violet">tag</Badge></span>
                    )}
                  </td>
```

In `platform/frontend/src/app/admin/review/page.tsx`:

1. In the badges row, after
   `{current.sim && <Badge tone="violet">simulated</Badge>}`, add:

```tsx
                  {current.vehicle_class && <Badge tone="sky">{current.vehicle_class}</Badge>}
                  {current.card_kind === "registered" && <Badge tone="violet">registered tag</Badge>}
```

2. Replace the exit-read fragment
   `(confidence {current.plate_in_conf?.toFixed(3) ?? "—"}). Exit read:{" "}` and the
   `<span className="font-mono">{current.plate_out ?? "—"}</span>` line that follows it
   with:

```tsx
                    (confidence {current.plate_in_conf?.toFixed(3) ?? "—"}). Exit read:{" "}
                    <span className="font-mono">{current.plate_out ?? "—"}</span>
                    {current.registered_plate && (
                      <>
                        . Tag registered to:{" "}
                        <span className="font-mono">{current.registered_plate}</span>
                      </>
                    )}
```

In `platform/frontend/src/components/session-sheet.tsx`, after
`            <Detail term="Status" value={labelise(session.status)} />`, add:

```tsx
            <Detail term="Class" value={labelise(session.vehicle_class)} />
            <Detail
              term="Card kind"
              value={session.card_kind === "registered" ? "Registered tag" : labelise(session.card_kind)}
            />
            <Detail term="Registered plate" value={session.registered_plate ?? "—"} />
```

- [ ] **Step 5: Revenue today and the ticker on the overview**

In `platform/frontend/src/app/admin/page.tsx`:

1. Change the format import to
   `import { ageSeconds, fmtAge, fmtDateTime, fmtDong, fmtTime, labelise } from "@/lib/format";`.
   Add `  StatsSummary,` to the `import type { ... } from "@/lib/types";` list, after
   `SlotState,`.

2. Replace the `summary` query's `queryFn` with
   `    queryFn: () => api.get<StatsSummary>("/api/v1/stats/summary"),`. After the `summary`
   query, add `  const revenue = summary.data?.revenue_today;`.

3. Change the KPI grid's class from
   `"grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-8"` to
   `"grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-10"`. After the
   "Vehicles inside" `<Kpi ... />`, add:

```tsx
        {/* Two columns wide: a day's takings in dong do not fit one. */}
        <div className="col-span-2">
          <Kpi
            label="Revenue today"
            value={revenue ? fmtDong(revenue.motorbike + revenue.car) : "—"}
            hint={revenue ? `Motorbike ${fmtDong(revenue.motorbike)} · Car ${fmtDong(revenue.car)}` : undefined}
          />
        </div>
```

4. Replace the whole `describe` function with:

```tsx
/** " · motorbike, registered tag", from what the event carries. */
function tags(data: Record<string, unknown>): string {
  const parts = [
    typeof data.vehicle_class === "string" ? data.vehicle_class : null,
    data.card_kind === "registered" ? "registered tag" : null,
  ].filter(Boolean);
  return parts.length ? ` · ${parts.join(", ")}` : "";
}

function describe(event: LiveEvent): string {
  const data = (event.data ?? {}) as Record<string, unknown>;
  switch (event.type) {
    case "session_pending":
      return `Capture at ${data.gate_id}: ${data.plate ?? "UNKNOWN plate"}${tags(data)}`;
    case "session_open":
      return `Session ${data.session_id} opened with card ${data.card_uid}${tags(data)}`;
    case "session_closed":
      return `Session ${data.session_id} closed · fee ${data.fee ?? "—"}${tags(data)}`;
    case "session_mismatch":
      return `Plate mismatch: expected ${data.expected_plate ?? data.plate_in}, out ${data.plate_out} — barrier held${tags(data)}`;
    case "gate_reject":
      return `Rejected at ${data.gate_id}: ${data.reason}`;
    case "alert":
      return String(data.message ?? "");
    default:
      return JSON.stringify(data).slice(0, 120);
  }
}
```

- [ ] **Step 6: The five gates**

Run gates 1–5. Expected: every gate is clean, `api.d.ts` does not change, and gate 5
(`tsc --noEmit`) passes.

- [ ] **Step 7: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b add platform/frontend/src/lib/types.ts platform/frontend/src/lib/format.ts platform/frontend/src/components/fee-policy-editor.tsx platform/frontend/src/app/admin/settings/page.tsx platform/frontend/src/app/admin/sessions/page.tsx platform/frontend/src/app/admin/review/page.tsx platform/frontend/src/components/session-sheet.tsx platform/frontend/src/app/admin/page.tsx
git -C D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b commit -m "feat: fee policies per class with a draft preview, class and card kind on sessions, revenue today"
```

---
### Task 7: The demo fleet, and motorbike history in the seed

Spec §6.3 (the fleet), §7, §9.

**Files:**
- Create: `platform/backend/scripts/demo_fleet.py`
- Modify: `platform/backend/scripts/seed.py`: the docstring, imports, constants,
  `seed_fee_policies`, `ensure_topology`, `generate` and `_generate_slot_events`,
  plus new helper functions and `seed_fleet`
- Create: `platform/backend/tests/test_demo_fleet.py`, `platform/backend/tests/test_seed_history.py`
- Create: `platform/backend/tests/db_scenarios/seed.py`

**Interfaces:**
- Consumes:
  - `choose_policy` via `active_policy_for` (Task 2)
  - migration 0004's CHECK constraint and indexes (Task 1)
  - the reset order fixed in Task 1
- Produces:
  - `scripts.demo_fleet`:
    - `FleetVehicle(tag_uid, plate_norm, vehicle_class, vehicle_type, color_name, owner_name, owner_ref)`
    - `FLEET: list[FleetVehicle]`, 45 entries, tags `REG0001`–`REG0045`
    - `build_fleet(seed=FLEET_SEED)`
    - `random_plate(vehicle_class, rng) -> str`
    - `weighted(options, rng)`
    - `TYPE_WEIGHTS: dict[VehicleClass, list[tuple[VehicleType, float]]]`
    - `COLOR_WEIGHTS: list[tuple[ColorName, float]]`
    - `COLOR_HEX: dict[ColorName, str]`
  - `scripts.seed`:
    - `seed_fleet(session)`
    - `take_free(free_at, entry, exit_ts) -> str | None`
    - `occupied_series(stays, times) -> Iterator[bool]`
    - `moto_arrival_hour() -> float`
    - `moto_exit(entry) -> datetime`
    - `MOTORBIKE_HISTORY_DAYS`
  - After `seed --reset`: 45 registered tags with owners, 20 guest cards, closed car and
    motorbike sessions only, and slot history for all 60 bays.

- [ ] **Step 1: Write the failing fleet and history tests**

Create `platform/backend/tests/test_demo_fleet.py`:

```python
"""The shared demo fleet - spec 2026-09-17 section 6.3."""

import random

from scripts.demo_fleet import FLEET, build_fleet, random_plate
from sp_schemas import VEHICLE_TYPE_CLASS, VehicleClass
from sp_schemas.plate import format_plate, is_valid_plate


def test_the_fleet_is_forty_motorbikes_and_five_cars():
    counts = {vehicle_class: sum(v.vehicle_class is vehicle_class for v in FLEET) for vehicle_class in VehicleClass}
    assert counts == {VehicleClass.MOTORBIKE: 40, VehicleClass.CAR: 5}


def test_tags_are_numbered_and_every_plate_is_unique_and_valid():
    assert [v.tag_uid for v in FLEET] == [f"REG{n:04d}" for n in range(1, 46)]
    assert len({v.plate_norm for v in FLEET}) == 45
    assert all(is_valid_plate(v.plate_norm) for v in FLEET)


def test_every_member_has_an_owner():
    assert all(v.owner_name and len(v.owner_ref) == 7 and v.owner_ref.isdigit() for v in FLEET)


def test_a_vehicle_type_never_contradicts_its_class():
    for vehicle in FLEET:
        assert VEHICLE_TYPE_CLASS[vehicle.vehicle_type] in (vehicle.vehicle_class, None), vehicle


def test_the_fleet_is_the_same_wherever_it_is_built():
    assert build_fleet() == build_fleet() == FLEET


def test_plates_follow_their_class_format():
    rng = random.Random(1)
    moto = random_plate(VehicleClass.MOTORBIKE, rng)
    car = random_plate(VehicleClass.CAR, rng)
    # 59F1-234.56 and 51K-123.45 (doc 03 section 2).
    assert len(moto) == 9 and moto[3].isdigit() and format_plate(moto)[4] == "-"
    assert len(car) == 8 and car[2].isalpha() and format_plate(car)[3] == "-"
    assert is_valid_plate(moto) and is_valid_plate(car)
```

Create `platform/backend/tests/test_seed_history.py`:

```python
"""The seed's motorbike history helpers - spec 2026-09-17 section 7."""

import random
from datetime import datetime, timedelta, timezone

from app.models.base import LOT_TZ
from scripts import seed

BASE = datetime(2026, 9, 1, tzinfo=timezone.utc)


def test_occupied_series_matches_a_scan_of_every_stay():
    stays = [
        (BASE + timedelta(minutes=10), BASE + timedelta(minutes=40), 0),
        (BASE + timedelta(minutes=40), BASE + timedelta(minutes=45), 1),
        (BASE + timedelta(hours=2), BASE + timedelta(hours=3), 2),
    ]
    times = [BASE + timedelta(minutes=5 * n) for n in range(60)]
    walked = list(seed.occupied_series(stays, times))
    scanned = [seed._truth_at(stays, at) == "occupied" for at in times]
    assert walked == scanned
    assert any(walked) and not all(walked)


def test_take_free_never_books_one_bay_twice(monkeypatch):
    monkeypatch.setattr(seed, "rng", random.Random(7))
    draws = random.Random(3)
    stays = []
    for _ in range(200):
        entry = BASE + timedelta(minutes=draws.randint(0, 600))
        stays.append((entry, entry + timedelta(minutes=draws.randint(5, 120))))
    free_at = {code: BASE for code in ("M1-01", "M1-02", "M1-03")}
    booked: dict[str, list[tuple[datetime, datetime]]] = {code: [] for code in free_at}
    for entry, exit_ts in sorted(stays):
        code = seed.take_free(free_at, entry, exit_ts)
        if code is not None:
            booked[code].append((entry, exit_ts))
    for intervals in booked.values():
        for (_, first_exit), (second_entry, _) in zip(intervals, intervals[1:]):
            assert first_exit <= second_entry
    assert 0 < sum(map(len, booked.values())) < 200  # three bays cannot take them all


def test_motorbike_stays_mostly_end_the_same_day_and_few_run_late(monkeypatch):
    monkeypatch.setattr(seed, "rng", random.Random(11))
    monday = datetime(2026, 9, 14, tzinfo=LOT_TZ)
    stays = []
    for _ in range(5000):
        entry = monday + timedelta(hours=seed.moto_arrival_hour())
        stays.append((entry, seed.moto_exit(entry).astimezone(LOT_TZ)))
    assert all(exit_ts > entry for entry, exit_ts in stays)
    same_day = [(e, x) for e, x in stays if x.date() == e.date()]
    overnight = 1 - len(same_day) / len(stays)
    evening = sum(x.hour >= 18 for _, x in same_day) / len(stays)
    late = sum(x.hour >= 21 for _, x in same_day) / len(stays)
    assert 0 < overnight < 0.02, overnight
    assert 0.005 < late < 0.06, late
    assert 0.05 < evening < 0.40, evening
```

- [ ] **Step 2: Run them and watch them fail**

Run: `PYTEST tests/test_demo_fleet.py tests/test_seed_history.py`
Expected: FAIL, with `ModuleNotFoundError: No module named 'scripts.demo_fleet'` and
`AttributeError: module 'scripts.seed' has no attribute 'occupied_series'`.

- [ ] **Step 3: The demo fleet**

Create `platform/backend/scripts/demo_fleet.py`:

```python
"""The registered demo fleet, and the demo's plates and vehicle mix - spec
2026-09-17 section 6.3.

One module for both writers of demo traffic: the seed stores these vehicles and
their tags, and the mock drives them through the gates. The fleet is built from
a fixed seed, so both processes get the same 45 vehicles without the mock asking
the API who owns which tag.
"""

import random
from dataclasses import dataclass

from sp_schemas.enums import ColorName, VehicleClass, VehicleType

FLEET_SEED = 20260917
FLEET_SIZE: dict[VehicleClass, int] = {VehicleClass.MOTORBIKE: 40, VehicleClass.CAR: 5}

#: Series letters that appear on real plates.
SERIES = "ABCDEFGHKLMNPSTVXZ"
#: Ho Chi Minh City's codes: the lot is there.
PROVINCES = ("59", "51")

#: Doc 02 section 4's mix, per class.
TYPE_WEIGHTS: dict[VehicleClass, list[tuple[VehicleType, float]]] = {
    VehicleClass.MOTORBIKE: [
        (VehicleType.SCOOTER, 0.45), (VehicleType.UNDERBONE, 0.35), (VehicleType.MANUAL_MOTO, 0.10),
        (VehicleType.ELECTRIC_MOTO, 0.08), (VehicleType.BIG_BIKE, 0.02),
    ],
    VehicleClass.CAR: [
        (VehicleType.SEDAN, 0.40), (VehicleType.SUV_CROSSOVER, 0.25), (VehicleType.HATCHBACK, 0.13),
        (VehicleType.VAN_MINIBUS, 0.08), (VehicleType.PICKUP, 0.06), (VehicleType.TRUCK, 0.04),
        (VehicleType.OTHER, 0.04),
    ],
}

COLOR_WEIGHTS: list[tuple[ColorName, float]] = [
    (ColorName.WHITE, 0.30), (ColorName.SILVER, 0.18), (ColorName.BLACK, 0.17), (ColorName.GREY, 0.10),
    (ColorName.BLUE, 0.08), (ColorName.RED, 0.07), (ColorName.BROWN_BEIGE, 0.04), (ColorName.GREEN, 0.03),
    (ColorName.YELLOW, 0.02), (ColorName.ORANGE, 0.005), (ColorName.OTHER, 0.005),
]

COLOR_HEX: dict[ColorName, str] = {
    ColorName.WHITE: "#F2F4F7", ColorName.SILVER: "#B7BCC0", ColorName.BLACK: "#15181D",
    ColorName.GREY: "#6B7280", ColorName.BLUE: "#2563EB", ColorName.RED: "#DC2626",
    ColorName.BROWN_BEIGE: "#A47551", ColorName.GREEN: "#16A34A", ColorName.YELLOW: "#FACC15",
    ColorName.ORANGE: "#F97316", ColorName.OTHER: "#94A3B8",
}

FAMILY = ("Nguyễn", "Trần", "Lê", "Phạm", "Hoàng", "Huỳnh", "Phan", "Võ", "Đặng", "Bùi")
MIDDLE = ("Văn", "Thị", "Minh", "Ngọc", "Quốc", "Thanh", "Gia", "Hữu")
GIVEN = ("An", "Bình", "Châu", "Dũng", "Giang", "Hà", "Khoa", "Linh", "My", "Nam", "Phúc", "Quân", "Sơn", "Trang", "Vy")


@dataclass(frozen=True)
class FleetVehicle:
    tag_uid: str
    plate_norm: str
    vehicle_class: VehicleClass
    vehicle_type: VehicleType
    color_name: ColorName
    owner_name: str
    #: A fake student ID.
    owner_ref: str


def random_plate(vehicle_class: VehicleClass, rng: random.Random) -> str:
    """A normalised plate in its class's format (doc 03 section 2): a car's series
    is one letter (51K12345), a motorbike's a letter and a digit (59F123456)."""
    province = rng.choice(PROVINCES)
    letter = rng.choice(SERIES)
    digits = rng.randint(10000, 99999)
    if vehicle_class is VehicleClass.MOTORBIKE:
        return f"{province}{letter}{rng.randint(1, 9)}{digits}"
    return f"{province}{letter}{digits}"


def weighted(options, rng: random.Random):
    """One value from (value, weight) pairs."""
    pick = rng.random() * sum(weight for _, weight in options)
    for value, weight in options:
        pick -= weight
        if pick <= 0:
            return value
    return options[-1][0]


def build_fleet(seed: int = FLEET_SEED) -> list[FleetVehicle]:
    rng = random.Random(seed)
    fleet: list[FleetVehicle] = []
    plates: set[str] = set()
    for vehicle_class, size in FLEET_SIZE.items():
        for _ in range(size):
            plate = random_plate(vehicle_class, rng)
            while plate in plates:
                plate = random_plate(vehicle_class, rng)
            plates.add(plate)
            fleet.append(
                FleetVehicle(
                    tag_uid=f"REG{len(fleet) + 1:04d}",
                    plate_norm=plate,
                    vehicle_class=vehicle_class,
                    vehicle_type=weighted(TYPE_WEIGHTS[vehicle_class], rng),
                    color_name=weighted(COLOR_WEIGHTS, rng),
                    owner_name=f"{rng.choice(FAMILY)} {rng.choice(MIDDLE)} {rng.choice(GIVEN)}",
                    owner_ref=f"{rng.choice(('22', '23', '24', '25'))}{rng.randint(10000, 99999)}",
                )
            )
    return fleet


FLEET: list[FleetVehicle] = build_fleet()
```

- [ ] **Step 4: Run the fleet tests**

Run: `PYTEST tests/test_demo_fleet.py`
Expected: PASS.

- [ ] **Step 5: The seed: imports and constants**

In `platform/backend/scripts/seed.py`:

1. In the module docstring, after the paragraph that ends
   `including deliberate disagreements, because a comparison study seeded with two
   sources that always agree teaches nothing.`, add:

```text
Plan 2b (spec 2026-09-17 section 7) adds the registered demo fleet, a
university's motorbike traffic billed on the motorbike tariff, and slot history
for all sixty bays. Every seeded stay is closed, because the mock starts on an
empty lot.
```

2. Replace the imports block (from `import argparse` through
   `from sp_schemas.plate import format_plate`) with:

```python
import argparse
import math
import random
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, timezone

from sqlalchemy import create_engine, delete, insert, select, text
from sqlalchemy.orm import Session

from app.config import settings
from app.core.security import hash_password
from app.models import (
    Card,
    Detection,
    FeePolicy,
    LotFeature,
    Node,
    NodeHealthRow,
    ParkingSession,
    SensorReadingRow,
    Slot,
    SlotEvent,
    SlotStateRow,
    User,
    Vehicle,
    Zone,
)
from app.models.base import LOT_TZ
from app.services.fee import choose_policy, compute_fee
from scripts import demo_fleet
from scripts.gen_nodes import load_nodes
from scripts.lot_geometry import FEATURES, GATES, ZONES, slots_for
from sp_schemas import CardKind, Direction, FeeMode, NightBasis, NodeKind, PrimarySource, VehicleClass
from sp_schemas.ids import uuid7
from sp_schemas.plate import format_plate
```

3. Replace the block that starts with the comment
   `#: generate()'s vehicle-type mix below is car body types only (doc 02 section`
   and ends with `CAR_EXIT_GATE = "gate-car-out"` with:

```python
def _gate(direction: Direction, accepts: VehicleClass) -> str:
    """A lane's node id, from lot_geometry.GATES rather than retyped."""
    return next(gate.node_id for gate in GATES if gate.direction is direction and gate.accepts is accepts)


CAR_ENTRY_GATE = _gate(Direction.ENTRY, VehicleClass.CAR)
CAR_EXIT_GATE = _gate(Direction.EXIT, VehicleClass.CAR)
MOTO_ENTRY_GATE = _gate(Direction.ENTRY, VehicleClass.MOTORBIKE)
MOTO_EXIT_GATE = _gate(Direction.EXIT, VehicleClass.MOTORBIKE)
#: Each zone's camera node, from lot_geometry.ZONES.
CAMERA_NODE_BY_ZONE = {zone.id: zone.node_id for zone in ZONES}
GUEST_CARDS = [f"04{i:02d}B7C1" for i in range(1, 21)]

#: Spec 2026-09-17 section 7: motorbike stays per lot-local day.
MOTO_WEEKDAY = (120, 170)
MOTO_WEEKEND = (30, 60)
#: About this share of motorbike stays is the registered fleet on its own tags.
FLEET_SHARE = 0.30
#: How many days of slot history the fifty motorbike bays get. The seed's
#: budget is 5 minutes for --days 30; if it is over, this becomes 7 while the
#: motorbike sessions still cover every day (spec section 7).
MOTORBIKE_HISTORY_DAYS = 30
```

- [ ] **Step 6: The seed: fleet, policies and topology**

1. Replace the whole `seed_fee_policies` function with:

```python
def seed_fee_policies(session: Session) -> None:
    """One active policy per class. The car policy is an explicit zero, not an
    absent one: fee == 0 means free by policy, fee IS NULL means could not be
    computed, and the revenue report has to tell them apart."""
    wanted = [
        dict(
            name="Motorbike", vehicle_class=VehicleClass.MOTORBIKE, mode=FeeMode.FLAT,
            flat_fee=2_000, night_flat_fee=3_000, night_from=time(18, 0),
            night_basis=NightBasis.OVERLAP, curfew_at=time(21, 0),
            overtime_block_minutes=60, overtime_block_fee=10_000, overnight_fee=50_000,
        ),
        dict(
            name="Car (not charged yet)", vehicle_class=VehicleClass.CAR,
            mode=FeeMode.FLAT, flat_fee=0,
        ),
    ]
    for fields in wanted:
        existing = session.execute(
            select(FeePolicy).where(FeePolicy.vehicle_class == fields["vehicle_class"])
        ).scalars().first()
        policy = existing or FeePolicy()
        for key, value in fields.items():
            setattr(policy, key, value)
        # Another active policy of this class, saved from the settings page, is
        # switched off first and flushed: migration 0004's unique index allows
        # one active policy per class at every statement.
        others = session.execute(
            select(FeePolicy).where(
                FeePolicy.is_active.is_(True), FeePolicy.vehicle_class == fields["vehicle_class"]
            )
        ).scalars().all()
        for other in others:
            if other is not policy:
                other.is_active = False
        session.flush()
        policy.is_active = True
        policy.currency = "VND"
        if existing is None:
            session.add(policy)
    session.flush()
```

2. After `active_policy_for`, add:

```python
def seed_fleet(session: Session) -> None:
    """The registered demo fleet and its tags (spec 2026-09-17 section 7). The
    mock drives the same vehicles (scripts.demo_fleet). Idempotent: an existing
    vehicle or card is updated in place."""
    now = datetime.now(timezone.utc)
    for member in demo_fleet.FLEET:
        vehicle = session.execute(
            select(Vehicle).where(Vehicle.plate_norm == member.plate_norm)
        ).scalars().first()
        if vehicle is None:
            vehicle = Vehicle(plate_norm=member.plate_norm, first_seen=now, last_seen=now, visit_count=0)
            session.add(vehicle)
        vehicle.plate_text = format_plate(member.plate_norm)
        vehicle.vehicle_class = member.vehicle_class
        vehicle.vehicle_type = member.vehicle_type
        vehicle.color_name = member.color_name
        vehicle.color_hex = demo_fleet.COLOR_HEX[member.color_name]
        vehicle.owner_name = member.owner_name
        vehicle.owner_ref = member.owner_ref
        session.flush()
        card = session.get(Card, member.tag_uid)
        if card is None:
            card = Card(uid=member.tag_uid)
            session.add(card)
        card.label = f"Tag · {member.owner_name}"
        card.kind = CardKind.REGISTERED
        card.vehicle_id = vehicle.id
    session.flush()
    print(f"fleet: {len(demo_fleet.FLEET)} registered vehicles and tags")
```

3. In `ensure_topology`:
   - Replace its docstring with
     `"""Guest cards and the demo viewer account, plus the slots the synthetic history covers: every seeded bay, which is every active slot with a sonar node."""`.
   - Replace the loop `for i in range(1, 21):` and the two lines inside it with:

```python
    for i, uid in enumerate(GUEST_CARDS, start=1):
        if session.get(Card, uid) is None:
            session.add(Card(uid=uid, label=f"Card {i:02d}", status="available"))
```

   - Replace the final `slots = list(...)` statement and its `print` with:

```python
    # A slot added from the dashboard has no sonar node, and a sensor reading
    # needs one: synthetic history covers the seeded bays only.
    slots = list(
        session.execute(
            select(Slot)
            .where(Slot.is_active.is_(True), Slot.sonar_node_id.is_not(None))
            .order_by(Slot.code)
        ).scalars().all()
    )
    motorbike = sum(slot.accepts is VehicleClass.MOTORBIKE for slot in slots)
    print(f"topology ready: {len(slots)} slots ({motorbike} motorbike, {len(slots) - motorbike} car)")
    return slots
```

4. In `main`, after `        seed_fee_policies(session)`, add `        seed_fleet(session)`.

- [ ] **Step 7: The seed: history**

Replace the whole `generate` function with:

```python
@dataclass
class History:
    """The rows the generators build before anything is written."""

    sessions: list[dict] = field(default_factory=list)
    detections: list[dict] = field(default_factory=list)
    vehicles: dict[str, dict] = field(default_factory=dict)
    #: slot code -> (occupied_from, occupied_to, session index); a bay's stays never overlap
    occupancy: dict[str, list[tuple[datetime, datetime, int]]] = field(default_factory=dict)


def moto_arrival_hour() -> float:
    """A university's motorbikes: the morning shift, midday, the afternoon shift."""
    roll = rng.random()
    if roll < 0.50:
        hour = rng.gauss(7.4, 0.5)
    elif roll < 0.72:
        hour = rng.gauss(12.3, 0.8)
    else:
        hour = rng.gauss(14.6, 1.1)
    return min(20.5, max(6.0, hour))


def moto_exit(entry: datetime) -> datetime:
    """When a motorbike leaves, in the spec 2026-09-09 section 5.1 tiers' rough
    demo proportions: most by 18:00, a few after the 21:00 curfew, and very
    rarely overnight, collected the next morning."""
    local = entry.astimezone(LOT_TZ)
    roll = rng.random()
    if roll < 0.003:
        leave = (local + timedelta(days=1)).replace(hour=7, minute=rng.randint(0, 59))
    elif roll < 0.025:
        leave = local.replace(hour=21, minute=rng.randint(5, 59))
    else:
        dwell = min(9.5 * 3600, max(20 * 60, math.exp(rng.gauss(math.log(3.2 * 3600), 0.55))))
        leave = local + timedelta(seconds=dwell)
    return max(leave, local + timedelta(minutes=20)).astimezone(timezone.utc)


def take_free(free_at: dict[str, datetime], entry: datetime, exit_ts: datetime) -> str | None:
    """A key (a bay, or a fleet plate) free from `entry`, chosen at random, then
    busy until `exit_ts`. Stays must be offered in entry order."""
    candidates = [key for key, until in free_at.items() if until <= entry]
    if not candidates:
        return None
    key = rng.choice(candidates)
    free_at[key] = exit_ts
    return key


def _add_stay(
    history: History,
    known: dict[str, int],
    *,
    slot_code: str | None,
    vehicle_class: VehicleClass,
    plate: str,
    vehicle_type: str,
    color_name: str,
    color_hex: str,
    card_uid: str,
    entry: datetime,
    exit_ts: datetime,
    fee: int,
    failed_ocr: bool,
    exit_plate: str,
    mismatch: bool,
    entry_gate: str,
    exit_gate: str,
) -> None:
    """One closed stay: its session row, entry detection, vehicle and bay."""
    index = len(history.sessions)
    plate_conf = round(rng.uniform(0.55, 0.79), 3) if failed_ocr else round(rng.uniform(0.84, 0.995), 3)
    history.sessions.append(
        {
            "card_uid": card_uid,
            "plate_in": None if failed_ocr else plate,
            "plate_in_conf": plate_conf,
            "plate_in_original": None if failed_ocr else plate,
            "plate_out": exit_plate,
            "plate_out_conf": round(rng.uniform(0.8, 0.99), 3),
            "vehicle_class": vehicle_class,
            "vehicle_type": vehicle_type,
            "color_name": color_name,
            "color_hex": color_hex,
            "entry_gate": entry_gate,
            "exit_gate": exit_gate,
            "entry_ts": entry,
            "exit_ts": exit_ts,
            "duration_s": int((exit_ts - entry).total_seconds()),
            # What finalise() would charge: compute_fee against the class's own
            # active policy, on tz-aware instants.
            "fee": fee,
            "status": "closed",
            "needs_review": failed_ocr or mismatch,
            "mismatch_flag": mismatch,
            "sim": False,
            "created_at": entry - timedelta(seconds=rng.randint(4, 20)),
            "link_confidence": "high" if slot_code else None,
            "_slot_code": slot_code,
        }
    )
    if slot_code:
        history.occupancy[slot_code].append((entry, exit_ts, index))
    if not failed_ocr and plate not in known:
        history.vehicles.setdefault(
            plate,
            {
                "plate_norm": plate, "plate_text": format_plate(plate), "vehicle_class": vehicle_class,
                "vehicle_type": vehicle_type, "color_name": color_name, "color_hex": color_hex,
                # Visits and first/last seen are set from the sessions once written.
                "first_seen": entry, "last_seen": entry, "visit_count": 0, "inconsistent": False,
            },
        )
    history.detections.append(
        {
            "ts": entry, "event_id": uuid7(), "gate_id": entry_gate, "direction": "entry",
            "plate_text": None if failed_ocr else format_plate(plate),
            "plate_norm": None if failed_ocr else plate,
            "plate_conf": plate_conf, "vehicle_type": vehicle_type,
            "type_conf": round(rng.uniform(0.7, 0.99), 3), "color_name": color_name,
            "color_hex": color_hex, "image_ref": None, "sim": False,
        }
    )


def _generate_cars(history: History, slots: list[Slot], days: int, start: datetime, now: datetime,
                   policy: FeePolicy, known: dict[str, int]) -> None:
    """Car traffic, as the seed has written it since plan 1, every stay closed."""
    # A pool of regulars, so the vehicle registry has repeat visitors to show.
    regulars = [random_plate() for _ in range(40)]
    for day in range(days):
        day_start = start + timedelta(days=day)
        weekend = day_start.weekday() >= 5
        for _ in range(rng.randint(18, 32) if weekend else rng.randint(38, 66)):
            entry = day_start + timedelta(hours=arrival_hour())
            exit_ts = entry + timedelta(seconds=dwell_seconds())
            if exit_ts > now:
                # Still inside at the end. The seed leaves nothing open: the
                # mock starts on an empty lot (spec 2026-09-17 section 7).
                continue
            plate = rng.choice(regulars) if rng.random() < 0.45 else random_plate()
            vehicle_type = weighted(VEHICLE_TYPES)[0]
            color_name, color_hex, _ = weighted(COLORS)
            # A slot that is free for the whole stay, if there is one.
            free = [
                slot.code for slot in slots
                if all(not (entry < end and begin < exit_ts) for begin, end, _ in history.occupancy[slot.code])
            ]
            # ~4 % of reads fail badly enough to need a human (FR-1.5, FR-3.9),
            # and a rare genuine exit mismatch is the case FR-4.5 exists for.
            failed_ocr = rng.random() < 0.04
            mismatch = rng.random() < 0.015
            _add_stay(
                history, known,
                slot_code=rng.choice(free) if free else None,
                vehicle_class=VehicleClass.CAR, plate=plate, vehicle_type=vehicle_type,
                color_name=color_name, color_hex=color_hex, card_uid=rng.choice(GUEST_CARDS),
                entry=entry, exit_ts=exit_ts, fee=compute_fee(entry, exit_ts, policy).fee,
                failed_ocr=failed_ocr, exit_plate=random_plate() if mismatch else plate,
                mismatch=mismatch, entry_gate=CAR_ENTRY_GATE, exit_gate=CAR_EXIT_GATE,
            )


def _generate_motorbikes(history: History, slots: list[Slot], days: int, now: datetime,
                         policy: FeePolicy, known: dict[str, int]) -> None:
    """Spec 2026-09-17 section 7: a university's motorbike traffic on lot-local
    days, about FLEET_SHARE of it the registered fleet on its own tags. A stay no
    bay can take is dropped, because the barrier would have refused it."""
    fleet = {m.plate_norm: m for m in demo_fleet.FLEET if m.vehicle_class is VehicleClass.MOTORBIKE}
    long_ago = datetime.min.replace(tzinfo=timezone.utc)
    fleet_free_at = {plate: long_ago for plate in fleet}
    bay_free_at = {slot.code: long_ago for slot in slots}
    first_day = (now.astimezone(LOT_TZ) - timedelta(days=days)).date()

    for offset in range(days + 1):
        day = first_day + timedelta(days=offset)
        midnight = datetime.combine(day, time(0, 0), tzinfo=LOT_TZ)
        low, high = MOTO_WEEKEND if day.weekday() >= 5 else MOTO_WEEKDAY
        stays = []
        for _ in range(rng.randint(low, high)):
            entry = midnight + timedelta(hours=moto_arrival_hour())
            exit_ts = moto_exit(entry)
            if exit_ts <= now:
                stays.append((entry.astimezone(timezone.utc), exit_ts))
        for entry, exit_ts in sorted(stays):
            slot_code = take_free(bay_free_at, entry, exit_ts)
            if slot_code is None:
                continue
            member = None
            if rng.random() < FLEET_SHARE:
                plate = take_free(fleet_free_at, entry, exit_ts)
                member = fleet[plate] if plate else None
            if member is not None:
                plate, vehicle_type, color, card_uid = (
                    member.plate_norm, member.vehicle_type, member.color_name, member.tag_uid
                )
            else:
                plate = demo_fleet.random_plate(VehicleClass.MOTORBIKE, rng)
                vehicle_type = demo_fleet.weighted(demo_fleet.TYPE_WEIGHTS[VehicleClass.MOTORBIKE], rng)
                color = demo_fleet.weighted(demo_fleet.COLOR_WEIGHTS, rng)
                card_uid = rng.choice(GUEST_CARDS)
            failed_ocr = rng.random() < 0.04
            mismatch = rng.random() < 0.015
            _add_stay(
                history, known,
                slot_code=slot_code, vehicle_class=VehicleClass.MOTORBIKE, plate=plate,
                vehicle_type=vehicle_type.value, color_name=color.value, color_hex=demo_fleet.COLOR_HEX[color],
                card_uid=card_uid, entry=entry, exit_ts=exit_ts, fee=compute_fee(entry, exit_ts, policy).fee,
                failed_ocr=failed_ocr,
                exit_plate=demo_fleet.random_plate(VehicleClass.MOTORBIKE, rng) if mismatch else plate,
                mismatch=mismatch, entry_gate=MOTO_ENTRY_GATE, exit_gate=MOTO_EXIT_GATE,
            )


def _persist(session: Session, history: History, slots: list[Slot], known: dict[str, int]) -> None:
    if history.vehicles:
        session.execute(insert(Vehicle.__table__), list(history.vehicles.values()))
        session.commit()
        known.update({vehicle.plate_norm: vehicle.id for vehicle in session.execute(select(Vehicle)).scalars()})

    slot_ids = {slot.code: slot.id for slot in slots}
    payload = []
    for row in history.sessions:
        record = {key: value for key, value in row.items() if not key.startswith("_")}
        record["slot_id"] = slot_ids.get(row["_slot_code"])
        record["vehicle_id"] = known.get(row["plate_in"]) if row["plate_in"] else None
        payload.append(record)
    for chunk in _chunks(payload, 5000):
        session.execute(insert(ParkingSession.__table__), chunk)
    for chunk in _chunks(history.detections, 5000):
        session.execute(insert(Detection.__table__), chunk)
    # Visits and first/last seen for every vehicle, the fleet's included.
    session.execute(
        text(
            "UPDATE vehicles v SET visit_count = s.visits, first_seen = s.first_entry, "
            "last_seen = s.last_entry FROM (SELECT vehicle_id, count(*) AS visits, "
            "min(entry_ts) AS first_entry, max(entry_ts) AS last_entry FROM sessions "
            "WHERE vehicle_id IS NOT NULL GROUP BY vehicle_id) s WHERE v.id = s.vehicle_id"
        )
    )
    session.commit()
    print(f"sessions: {len(payload)}, detections: {len(history.detections)}")


def generate(session: Session, slots: list[Slot], days: int) -> None:
    # Idempotent, like the rest of main(): rng is seeded with a fixed constant
    # (module scope, above), so a second bare run of this same process entry
    # point redraws the identical plate/day/hour sequence and would collide
    # with the vehicles it inserted last time on vehicles.plate_norm. Rather
    # than reseed rng from the clock - which would make the "plausible data"
    # non-reproducible between runs - skip regeneration outright once any
    # session exists, matching the "second run changes nothing" contract the
    # rest of main() already follows.
    if session.execute(select(ParkingSession.id).limit(1)).first() is not None:
        print("sessions already present, skipping synthetic data generation")
        return

    # The policies get_active_policy bills each class with (session_engine.finalise).
    # seed_fee_policies() runs, and commits, before generate() is called.
    car_policy = active_policy_for(session, VehicleClass.CAR)
    moto_policy = active_policy_for(session, VehicleClass.MOTORBIKE)
    if car_policy is None or moto_policy is None:
        raise RuntimeError("no active car or motorbike fee policy - seed_fee_policies() must run before generate()")

    now = datetime.now(timezone.utc)
    start = (now - timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)
    known = {vehicle.plate_norm: vehicle.id for vehicle in session.execute(select(Vehicle)).scalars()}

    history = History(occupancy={slot.code: [] for slot in slots})
    _generate_cars(history, [s for s in slots if s.accepts is VehicleClass.CAR], days, start, now, car_policy, known)
    _generate_motorbikes(history, [s for s in slots if s.accepts is VehicleClass.MOTORBIKE], days, now, moto_policy, known)
    _persist(session, history, slots, known)
    _generate_slot_events(session, slots, history.occupancy, start, now)
    _generate_node_health(session, start, now)
```

Then replace the whole `_generate_slot_events` function (keep `_truth_at` above it)
with:

```python
def occupied_series(stays: Iterable[tuple[datetime, datetime, int]], times: list[datetime]) -> Iterator[bool]:
    """Whether a bay is occupied at each of `times`, which must be ascending.

    A bay's stays never overlap, so one walk over them replaces scanning every
    stay at every step. With fifty more bays, that scan would have been the
    seed's slowest part.
    """
    ordered = sorted(stays)
    index = 0
    for at in times:
        while index < len(ordered) and ordered[index][1] <= at:
            index += 1
        yield index < len(ordered) and ordered[index][0] <= at


def _generate_slot_events(session, slots, occupancy, start, now) -> None:
    """Both sources, independently, into one table.

    The camera's fill_ratio is sampled around the thresholds of FR-5.4 so the
    threshold sweep in the comparison page has a real curve to plot, rather than
    two clusters at 0 and 1. Rows are written in batches as they are made, so a
    month of sixty bays never sits in memory at once.
    """
    motorbike_from = max(start, now - timedelta(days=MOTORBIKE_HISTORY_DAYS))
    events: list[dict] = []
    readings: list[dict] = []
    written = {"events": 0, "readings": 0}

    def flush() -> None:
        if events:
            session.execute(insert(SlotEvent.__table__), events)
            written["events"] += len(events)
            events.clear()
        if readings:
            session.execute(insert(SensorReadingRow.__table__), readings)
            written["readings"] += len(readings)
            readings.clear()

    for slot in slots:
        times = []
        cursor = motorbike_from if slot.accepts is VehicleClass.MOTORBIKE else start
        while cursor < now:
            times.append(cursor)
            cursor += timedelta(seconds=KEEPALIVE_S)
        camera_node = CAMERA_NODE_BY_ZONE.get(slot.zone_id)
        for at, occupied in zip(times, occupied_series(occupancy[slot.code], times)):
            truth = "occupied" if occupied else "free"

            # --- camera ---------------------------------------------------
            if occupied:
                fill = round(min(0.98, max(0.46, rng.gauss(0.74, 0.10))), 3)
            else:
                fill = round(min(0.24, max(0.0, rng.gauss(0.06, 0.05))), 3)
            events.append(
                {
                    "ts": at, "slot_id": slot.id, "source": "camera",
                    "event_id": uuid7(), "state": "occupied" if fill >= 0.45 else "free",
                    "fill_ratio": fill, "distance_mm": None,
                    "confidence": round(rng.uniform(0.82, 0.99), 3),
                    "node_id": camera_node, "sim": False, "note": None,
                }
            )

            # --- ultrasonic ------------------------------------------------
            disagrees = rng.random() < DISAGREE_P
            sonar_state = ("occupied" if truth == "free" else "free") if disagrees else truth
            distance = (
                rng.randint(700, 1400) if sonar_state == "occupied" else rng.randint(2100, 2600)
            )
            events.append(
                {
                    "ts": at, "slot_id": slot.id, "source": "ultrasonic",
                    "event_id": uuid7(), "state": sonar_state, "fill_ratio": None,
                    "distance_mm": distance, "confidence": None,
                    "node_id": slot.sonar_node_id, "sim": False, "note": None,
                }
            )
            readings.append(
                {
                    "ts": at, "node_id": slot.sonar_node_id, "sensor_index": slot.sonar_index,
                    "slot_id": slot.id, "distance_mm": distance,
                    "raw_state": sonar_state, "sim": False,
                }
            )
        if len(events) >= 20_000:
            flush()
    flush()

    # --- ground truth: an operator sampling slots through the period -------
    truths: list[dict] = []
    days = max(1, int((now - start).total_seconds() // 86400))
    for _ in range(GROUND_TRUTH_PER_DAY * days):
        slot = rng.choice(slots)
        at = start + timedelta(seconds=rng.random() * (now - start).total_seconds())
        truths.append(
            {
                "ts": at, "slot_id": slot.id, "source": "ground_truth",
                "event_id": uuid7(), "state": _truth_at(occupancy[slot.code], at),
                "fill_ratio": None, "distance_mm": None, "confidence": None,
                "node_id": "user:seed", "sim": False, "note": "seeded observation",
            }
        )
    for chunk in _chunks(truths, 5000):
        session.execute(insert(SlotEvent.__table__), chunk)
    session.commit()
    print(f"slot_events: {written['events'] + len(truths)} (ground truth: {len(truths)})")
    print(f"sensor_readings: {written['readings']}")

    # Current state, so the dashboard is populated the moment it loads.
    for slot in slots:
        row = session.get(SlotStateRow, slot.id)
        state = _truth_at(occupancy[slot.code], now - timedelta(seconds=1))
        if row is None:
            row = SlotStateRow(slot_id=slot.id)
            session.add(row)
        row.state = state
        row.source = "camera"
        row.camera_state = state
        row.camera_updated_at = now
        row.camera_fill_ratio = 0.72 if state == "occupied" else 0.05
        row.ultrasonic_state = state
        row.ultrasonic_updated_at = now
        row.ultrasonic_distance_mm = 950 if state == "occupied" else 2400
        row.fill_ratio = row.camera_fill_ratio
        row.updated_at = now
    session.commit()
```

The last block, "Current state", is the old function's closing block unchanged.
`_generate_node_health` and `_chunks` stay as they are.

- [ ] **Step 8: Run the backend suite**

Run: `PYTEST tests`
Expected: PASS, including `test_seed_history.py` and the existing `test_seed_retire.py`.

- [ ] **Step 9: Write the seed scenario**

Create `platform/backend/tests/db_scenarios/seed.py`:

```python
"""The seed against a real PostgreSQL - spec 2026-09-17 section 7.

Run with dbx.sh pyrun on a freshly migrated throwaway database, never on `spl`.
Two days keep it quick; the timing step runs --days 30 on its own.
"""

import sys

from sqlalchemy import create_engine, text

from app.config import settings
from scripts import seed

sys.argv = ["seed", "--reset", "--days", "2"]
assert seed.main() == 0

engine = create_engine(settings.sync_database_url)


def rows(sql: str) -> list:
    with engine.connect() as db:
        return db.execute(text(sql)).all()


def one(sql: str):
    return rows(sql)[0][0]


# The registered fleet: 45 tags, each bound to a vehicle with an owner.
assert one(
    "SELECT count(*) FROM cards c JOIN vehicles v ON v.id = c.vehicle_id "
    "WHERE c.kind = 'registered' AND v.owner_name IS NOT NULL AND v.owner_ref IS NOT NULL"
) == 45
assert one("SELECT count(*) FROM cards WHERE kind = 'guest'") == 20
assert rows(
    "SELECT v.vehicle_class, count(*) FROM vehicles v JOIN cards c ON c.vehicle_id = v.id "
    "WHERE c.kind = 'registered' GROUP BY 1 ORDER BY 1"
) == [("car", 5), ("motorbike", 40)]

# Nothing is left open, and every stay was billed on its class's tariff.
assert one("SELECT count(*) FROM sessions WHERE status <> 'closed'") == 0
total, billed, cheapest = rows(
    "SELECT count(*), count(fee), min(fee) FROM sessions WHERE vehicle_class = 'motorbike'"
)[0]
assert total > 0 and billed == total and cheapest >= 2000, (total, billed, cheapest)
assert one("SELECT count(*) FROM sessions WHERE vehicle_class = 'car' AND fee <> 0") == 0
assert one("SELECT count(*) FROM sessions WHERE vehicle_class = 'motorbike' AND entry_gate <> 'gate-moto-in'") == 0
fleet_share = float(one(
    "SELECT avg(CASE WHEN card_uid LIKE 'REG%' THEN 1 ELSE 0 END) FROM sessions WHERE vehicle_class = 'motorbike'"
))
assert 0.1 <= fleet_share <= 0.5, fleet_share

# One active policy per class.
assert one("SELECT count(*) FROM fee_policy WHERE is_active") == one(
    "SELECT count(DISTINCT COALESCE(vehicle_class, '')) FROM fee_policy WHERE is_active"
)

# Every motorbike bay has camera history from its own zone's node, and the fleet has visits.
assert one(
    "SELECT count(DISTINCT e.slot_id) FROM slot_events e JOIN slots s ON s.id = e.slot_id "
    "WHERE s.accepts = 'motorbike' AND e.source = 'camera'"
) == 50
assert [row[0] for row in rows(
    "SELECT DISTINCT e.node_id FROM slot_events e JOIN slots s ON s.id = e.slot_id "
    "WHERE s.code = 'M1-01' AND e.source = 'camera'"
)] == ["zone-m-1"]
assert one(
    "SELECT count(*) FROM vehicles v JOIN cards c ON c.vehicle_id = v.id "
    "WHERE c.kind = 'registered' AND v.visit_count > 0"
) > 0

print("SEED OK")
```

- [ ] **Step 10: Run the scenario, then time the full seed**

Run: `SCENARIO seed`
Expected: the last line is `SEED OK`.

Then time a 30-day seed on a fresh database:

```bash
bash D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/.superpowers/sdd/2026-09-17-sessions-rfid-2b/harness/dbx.sh reset
bash D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/.superpowers/sdd/2026-09-17-sessions-rfid-2b/harness/dbx.sh run "alembic upgrade head"
time bash D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/.superpowers/sdd/2026-09-17-sessions-rfid-2b/harness/dbx.sh run "python -m scripts.seed --reset --days 30"
```

Expected: `seed complete`, with `real` under `5m0s`. Record the time and the printed
counts in the report.
- **If it takes 5 minutes or more:** set `MOTORBIKE_HISTORY_DAYS = 7` in `seed.py`,
  re-run all three commands, and record both times. This is the spec §7 fallback.
- **If it is still over:** report `DONE_WITH_CONCERNS` with both measurements.

- [ ] **Step 11: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b add platform/backend/scripts/demo_fleet.py platform/backend/scripts/seed.py platform/backend/tests/test_demo_fleet.py platform/backend/tests/test_seed_history.py platform/backend/tests/db_scenarios/seed.py
git -C D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b commit -m "feat: seed the registered demo fleet and 30 days of motorbike history"
```

---
### Task 8: Mock journeys

Spec §6, §9.

**Files:**
- Create: `platform/sim/journeys.py`
- Replace: `platform/sim/mock_publisher.py` (whole file below)
- Create: `platform/backend/tests/test_mock_journeys.py`
- Modify: `platform/backend/tests/test_mock_topology.py`

**Interfaces:**
- Consumes:
  - `scripts.demo_fleet` (`FLEET`, `random_plate`, `weighted`, `TYPE_WEIGHTS`,
    `COLOR_WEIGHTS`, `COLOR_HEX`) from Task 7
  - `scripts.lot_geometry.GATES`
  - the backend's behaviour from Task 2: an entry `OPEN` carries the new session's id,
    an exit `OPEN` carries the closed session's id, and a refusal or a hold sends no
    command
- Produces:
  - `journeys`:
    - `Traffic(bays, lanes, fleet, new_vehicle, rng=None, random_arrivals=True)` with
      `.arrive(vehicle_class, now) -> Journey | None`, `.tick(now) -> list[Action]`,
      `.on_command(gate_id, action, session_id, auto_close_s, reason, now) -> list[Action]`,
      `.journeys`, `.queues`, `.guest_cards`, `.lanes`
    - `Lanes(entry, exit)`
    - `GuestCards`
    - `Phase`
    - the actions `PublishGateEvent`, `PublishCardTap` and `PublishBarrier`
  - `mock_publisher`:
    - `build_topology(nodes, zones=ZONES, gates=GATES, fleet=FLEET) -> Topology`, with
      `bays`, `heartbeat_nodes`, `gates` and `traffic`
    - `Mock.perform(action)`
    - `Bay.reserved`
    - `occupy_initially` and `Bay.leaves_at` are removed

The mock is two scripts in `platform/sim`, not a package. In the container,
`/app/sim` is the script's directory, so `import journeys` resolves. Tests put
`platform/sim` on `sys.path` first.

- [ ] **Step 1: Write the failing journey tests**

Create `platform/backend/tests/test_mock_journeys.py`:

```python
"""The mock's gate journeys - spec 2026-09-17 section 6.

journeys.py is pure, so every case runs on an explicit clock: tick(now) and
on_command(..., now) are called with the times a test chooses.
"""

import random
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

from sp_schemas.enums import ColorName, Direction, GateAction, VehicleClass, VehicleType

SIM_DIR = Path(__file__).resolve().parents[2] / "sim"
if not SIM_DIR.exists():
    # Inside the backend image platform/sim is absent (see test_mock_topology.py).
    pytest.skip("platform/sim is not in this tree", allow_module_level=True)
sys.path.insert(0, str(SIM_DIR))

import journeys  # noqa: E402
from journeys import Phase, PublishBarrier, PublishCardTap, PublishGateEvent  # noqa: E402

MOTO, CAR = VehicleClass.MOTORBIKE, VehicleClass.CAR
LANES = journeys.Lanes(
    entry={MOTO: "gate-moto-in", CAR: "gate-car-in"},
    exit={MOTO: "gate-moto-out", CAR: "gate-car-out"},
)


@dataclass
class FakeBay:
    code: str
    accepts: VehicleClass
    occupied: bool = False
    obstacle: bool = False
    reserved: bool = False


@dataclass(frozen=True)
class Member:
    tag_uid: str
    plate_norm: str
    vehicle_class: VehicleClass
    vehicle_type: VehicleType = VehicleType.SCOOTER
    color_name: ColorName = ColorName.BLACK


def plate_factory():
    numbers = iter(range(100001, 999999))

    def new_vehicle(vehicle_class, rng):
        return f"59K{next(numbers)}", VehicleType.SCOOTER, ColorName.RED

    return new_vehicle


def traffic(bays=None, fleet=()):
    if bays is None:
        bays = [FakeBay("M1-01", MOTO), FakeBay("M1-02", MOTO), FakeBay("C1-1", CAR)]
    return journeys.Traffic(bays, LANES, list(fleet), plate_factory(), rng=random.Random(5), random_arrivals=False)


def run(t, start, end):
    """Tick once a second from start to end inclusive; every action, in order."""
    actions = []
    now = start
    while now <= end:
        actions.extend(t.tick(now))
        now += 1.0
    return actions


@pytest.fixture(autouse=True)
def plain_mix(monkeypatch):
    """Guests only, every plate read, no mismatch - unless a test says otherwise."""
    monkeypatch.setattr(journeys, "FLEET_SHARE", 0.0)
    monkeypatch.setattr(journeys, "ENTRY_READ_FAILURE", 0.0)
    monkeypatch.setattr(journeys, "TAG_ON_OTHER_VEHICLE", 0.0)
    monkeypatch.setattr(journeys, "EXIT_PLATE_MISMATCH", 0.0)


def to_exit_wait(t, journey, session_id=7):
    """Drive one motorbike from arrival to waiting at the exit barrier."""
    actions = run(t, 0.0, 8.0)
    actions += t.on_command("gate-moto-in", GateAction.OPEN, session_id, 15, "session_opened", now=8.5)
    actions += run(t, 9.0, 40.0)
    assert journey.phase is Phase.PARKED
    journey.due = 41.0  # dwell over
    actions += run(t, 41.0, 100.0)
    assert journey.phase is Phase.EXIT_WAIT
    return actions


def test_a_vehicle_is_captured_taps_waits_for_open_and_parks():
    t = traffic()
    journey = t.arrive(MOTO, now=0.0)
    assert journey.bay.reserved
    assert t.tick(0.0) == [
        PublishGateEvent("gate-moto-in", Direction.ENTRY, journey.entry_plate, MOTO, VehicleType.SCOOTER, ColorName.RED)
    ]
    assert run(t, 1.0, 8.0) == [PublishCardTap("gate-moto-in", Direction.ENTRY, "SIMG0001", None)]
    assert t.on_command("gate-moto-in", GateAction.OPEN, 41, 15, "session_opened", now=9.0) == [
        PublishBarrier("gate-moto-in", True, GateAction.OPEN, "session_opened")
    ]
    assert journey.session_id == 41
    run(t, 10.0, 11.0)
    assert journey.phase is Phase.DRIVING_IN and not t.queues["gate-moto-in"]
    run(t, 12.0, 40.0)
    assert journey.phase is Phase.PARKED and journey.bay.occupied and not journey.bay.reserved


def test_no_open_within_ten_seconds_turns_the_vehicle_away_and_rests_its_card():
    t = traffic()
    journey = t.arrive(MOTO, now=0.0)
    run(t, 0.0, 30.0)
    assert journey.phase is Phase.DONE and journey not in t.journeys
    assert not journey.bay.reserved and not t.queues["gate-moto-in"]
    assert "SIMG0001" in t.guest_cards.resting_until
    assert t.guest_cards.take(now=31.0) == "SIMG0002"


def test_one_vehicle_at_a_time_at_each_barrier():
    t = traffic()
    t.arrive(MOTO, 0.0)
    second = t.arrive(MOTO, 0.0)
    events = [a for a in run(t, 0.0, 9.0) if isinstance(a, PublishGateEvent)]
    assert len(events) == 1, "the second vehicle waits behind the first"
    t.on_command("gate-moto-in", GateAction.OPEN, 1, 15, "session_opened", now=9.5)
    events = [a for a in run(t, 10.0, 13.0) if isinstance(a, PublishGateEvent)]
    assert [event.plate for event in events] == [second.entry_plate]


def test_no_arrival_when_every_bay_of_the_class_is_taken_or_promised():
    t = traffic(bays=[FakeBay("M1-01", MOTO, occupied=True), FakeBay("M1-02", MOTO, reserved=True), FakeBay("C1-1", CAR)])
    assert t.arrive(MOTO, 0.0) is None
    assert t.arrive(CAR, 0.0) is not None


def test_an_open_for_its_session_lets_it_out_and_frees_its_card():
    t = traffic()
    journey = t.arrive(MOTO, 0.0)
    actions = to_exit_wait(t, journey, session_id=7)
    assert PublishCardTap("gate-moto-out", Direction.EXIT, "SIMG0001", 7) in actions
    assert not journey.bay.occupied
    t.on_command("gate-moto-out", GateAction.OPEN, 7, 15, "session_closed", now=101.0)
    run(t, 102.0, 104.0)
    assert journey.phase is Phase.DONE
    assert t.guest_cards.take(now=105.0) == "SIMG0001"


def test_an_open_for_another_session_leaves_it_waiting():
    t = traffic()
    journey = t.arrive(MOTO, 0.0)
    to_exit_wait(t, journey, session_id=7)
    t.on_command("gate-moto-out", GateAction.OPEN, 99, 15, "session_closed", now=101.0)
    run(t, 102.0, 110.0)
    assert journey.phase is Phase.EXIT_WAIT


def test_a_manual_open_releases_a_held_vehicle_and_rests_its_card():
    t = traffic()
    journey = t.arrive(MOTO, 0.0)
    to_exit_wait(t, journey)
    t.on_command("gate-moto-out", GateAction.OPEN, None, 15, "manual: release", now=101.0)
    run(t, 102.0, 104.0)
    assert journey.phase is Phase.DONE
    assert "SIMG0001" in t.guest_cards.resting_until


def test_a_held_vehicle_leaves_after_three_minutes_and_rests_its_card(caplog):
    t = traffic()
    journey = t.arrive(MOTO, 0.0)
    to_exit_wait(t, journey)
    run(t, 101.0, 100.0 + journeys.EXIT_HOLD_TIMEOUT_S + 5)
    assert journey.phase is Phase.DONE and not t.queues["gate-moto-out"]
    assert "leaving anyway" in caplog.text
    assert "SIMG0001" in t.guest_cards.resting_until


def test_guest_cards_are_the_lowest_free_uid_and_rest_for_three_hours():
    cards = journeys.GuestCards(count=3)
    assert [cards.take(0.0), cards.take(0.0)] == ["SIMG0001", "SIMG0002"]
    cards.rest("SIMG0001", now=10.0)
    cards.release("SIMG0002")
    assert [cards.take(20.0), cards.take(20.0), cards.take(20.0)] == ["SIMG0002", "SIMG0003", None]
    assert cards.take(10.0 + journeys.CARD_REST_S) == "SIMG0001"


def test_a_fleet_vehicle_uses_its_tag_and_sits_out_while_the_tag_rests(monkeypatch):
    monkeypatch.setattr(journeys, "FLEET_SHARE", 1.0)
    t = traffic(fleet=[Member("REG0001", "59F123456", MOTO)])
    journey = t.arrive(MOTO, 0.0)
    assert (journey.card_uid, journey.entry_plate, journey.fleet_tag) == ("REG0001", "59F123456", True)
    run(t, 0.0, 30.0)  # no OPEN: turned away, and the tag rests
    again = t.arrive(MOTO, 31.0)
    assert (again.card_uid, again.fleet_tag) == ("SIMG0001", False)


def test_a_tag_on_another_vehicle_keeps_the_tag_and_leaves_on_its_own_plate(monkeypatch):
    monkeypatch.setattr(journeys, "FLEET_SHARE", 1.0)
    monkeypatch.setattr(journeys, "TAG_ON_OTHER_VEHICLE", 1.0)
    t = traffic(fleet=[Member("REG0001", "59F123456", MOTO)])
    journey = t.arrive(MOTO, 0.0)
    assert journey.card_uid == "REG0001" and journey.entry_plate != "59F123456"
    assert journey.exit_plate == journey.entry_plate


def test_a_failed_read_and_an_exit_mismatch_change_only_what_the_cameras_see(monkeypatch):
    monkeypatch.setattr(journeys, "ENTRY_READ_FAILURE", 1.0)
    monkeypatch.setattr(journeys, "EXIT_PLATE_MISMATCH", 1.0)
    journey = traffic().arrive(MOTO, 0.0)
    assert journey.entry_plate is None and journey.exit_plate is not None


def test_the_barrier_closes_after_auto_close_and_a_later_open_restarts_the_timer():
    t = traffic()
    t.on_command("gate-car-in", GateAction.OPEN, None, 15, "manual: test", now=0.0)
    t.on_command("gate-car-in", GateAction.OPEN, None, 15, "manual: test", now=10.0)
    assert not [a for a in run(t, 0.0, 24.0) if isinstance(a, PublishBarrier)]
    assert [a for a in run(t, 25.0, 30.0) if isinstance(a, PublishBarrier)] == [
        PublishBarrier("gate-car-in", False, GateAction.CLOSE, "auto_close")
    ]


def test_a_command_for_a_gate_that_is_not_a_lane_is_ignored():
    assert traffic().on_command("board-1", GateAction.OPEN, None, 15, "manual", now=0.0) == []
```

- [ ] **Step 2: Run them and watch them fail**

Run: `PYTEST tests/test_mock_journeys.py`
Expected: FAIL with `ModuleNotFoundError: No module named 'journeys'`.

- [ ] **Step 3: The journey state machine**

Create `platform/sim/journeys.py`:

```python
"""Gate journeys for the mock - spec 2026-09-17 section 6.

A vehicle's trip through the lot, as a pure state machine: no MQTT and no clock
of its own. mock_publisher calls Traffic.tick(now) once a second and
Traffic.on_command(...) for every barrier command, and publishes the actions
they return. `now` is the event loop's monotonic clock, in seconds.

    ENTRY_QUEUE -> ENTRY_TAP_DUE -> ENTRY_WAIT -> ENTRY_PASSING -> DRIVING_IN
      -> PARKED -> DRIVING_OUT -> EXIT_QUEUE -> EXIT_TAP_DUE -> EXIT_WAIT
      -> EXIT_PASSING -> DONE

A refused entry (no OPEN within 10 s) and a hold nobody releases (3 min) end in
DONE too, with the card resting (spec section 6.3).
"""

from __future__ import annotations

import logging
import random
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from sp_schemas.enums import ColorName, Direction, GateAction, VehicleClass, VehicleType

log = logging.getLogger("mock.journeys")

#: Per-class arrival rates and dwell, unchanged from plan 2a: steady occupancy is
#: about 30 of the 50 motorbike bays and 6 of the 10 car bays.
ARRIVAL_MEAN_S = {VehicleClass.MOTORBIKE: 12.0, VehicleClass.CAR: 90.0}
DWELL_S = {VehicleClass.MOTORBIKE: (120.0, 600.0), VehicleClass.CAR: (240.0, 840.0)}
ENTRY_TAP_AFTER_S = (3.0, 8.0)
EXIT_TAP_AFTER_S = (2.0, 5.0)
#: From an OPEN until the vehicle clears the barrier and the lane takes the next.
PASS_S = 2.0
DRIVE_IN_S = (20.0, 25.0)
DRIVE_OUT_S = (15.0, 25.0)
ENTRY_OPEN_TIMEOUT_S = 10.0
EXIT_HOLD_TIMEOUT_S = 180.0
DEFAULT_AUTO_CLOSE_S = 15.0
#: Longer than the backend's sim_open_session_max_h (2 h) plus its hourly sweep,
#: so a resting card's session is closed before the card is used again.
CARD_REST_S = 3 * 3600.0
GUEST_CARD_COUNT = 300
#: The demo mix (spec section 6.3). About 340 exits an hour at the rates above,
#: so EXIT_PLATE_MISMATCH holds a barrier every 15-20 minutes.
FLEET_SHARE = 0.30
ENTRY_READ_FAILURE = 0.05
TAG_ON_OTHER_VEHICLE = 0.05
EXIT_PLATE_MISMATCH = 0.01


class BayLike(Protocol):
    code: str
    accepts: VehicleClass
    occupied: bool
    obstacle: bool
    reserved: bool


class FleetMember(Protocol):
    tag_uid: str
    plate_norm: str
    vehicle_class: VehicleClass
    vehicle_type: VehicleType
    color_name: ColorName


#: (vehicle_class, rng) -> (plate, type, colour) for a vehicle outside the fleet.
NewVehicle = Callable[[VehicleClass, random.Random], tuple[str, VehicleType, ColorName]]


class Phase(StrEnum):
    ENTRY_QUEUE = "entry_queue"
    ENTRY_TAP_DUE = "entry_tap_due"
    ENTRY_WAIT = "entry_wait"
    ENTRY_PASSING = "entry_passing"
    DRIVING_IN = "driving_in"
    PARKED = "parked"
    DRIVING_OUT = "driving_out"
    EXIT_QUEUE = "exit_queue"
    EXIT_TAP_DUE = "exit_tap_due"
    EXIT_WAIT = "exit_wait"
    EXIT_PASSING = "exit_passing"
    DONE = "done"


@dataclass(frozen=True)
class PublishGateEvent:
    gate_id: str
    direction: Direction
    #: None is a failed read.
    plate: str | None
    vehicle_class: VehicleClass
    vehicle_type: VehicleType
    color_name: ColorName


@dataclass(frozen=True)
class PublishCardTap:
    gate_id: str
    direction: Direction
    card_uid: str
    session_id: int | None


@dataclass(frozen=True)
class PublishBarrier:
    gate_id: str
    is_open: bool
    action: GateAction
    reason: str


Action = PublishGateEvent | PublishCardTap | PublishBarrier


@dataclass(frozen=True)
class Lanes:
    """The entry and exit gate of each class, from lot_geometry.GATES."""

    entry: dict[VehicleClass, str]
    exit: dict[VehicleClass, str]


@dataclass
class Journey:
    vehicle_class: VehicleClass
    #: What the entry camera reads; None is a failed read.
    entry_plate: str | None
    #: What the exit camera reads. Not the entry plate on a mismatch trip.
    exit_plate: str
    vehicle_type: VehicleType
    color_name: ColorName
    card_uid: str
    #: The card is the registered tag of a fleet member.
    fleet_tag: bool
    bay: BayLike
    dwell_s: float
    phase: Phase = Phase.ENTRY_QUEUE
    due: float = 0.0
    waiting_since: float = 0.0
    #: From the entry OPEN; the exit waits for an OPEN carrying it.
    session_id: int | None = None
    #: Let out by an operator's OPEN with no session id: its session is still open.
    released_manually: bool = False


class GuestCards:
    """The mock's own guest cards, SIMG0001-SIMG0300 (spec section 6.3)."""

    def __init__(self, count: int = GUEST_CARD_COUNT) -> None:
        self.uids = [f"SIMG{n:04d}" for n in range(1, count + 1)]
        self.in_use: set[str] = set()
        self.resting_until: dict[str, float] = {}

    def take(self, now: float) -> str | None:
        """The lowest-numbered card neither in a journey nor resting."""
        for uid in self.uids:
            if uid not in self.in_use and self.resting_until.get(uid, 0.0) <= now:
                self.in_use.add(uid)
                return uid
        return None

    def release(self, uid: str) -> None:
        self.in_use.discard(uid)

    def rest(self, uid: str, now: float) -> None:
        """A card that may still be inside an open session sits out until the
        backend's sweep has closed that session (spec section 3.5)."""
        self.in_use.discard(uid)
        self.resting_until[uid] = now + CARD_REST_S


class Traffic:
    def __init__(
        self,
        bays: Iterable[BayLike],
        lanes: Lanes,
        fleet: Iterable[FleetMember],
        new_vehicle: NewVehicle,
        rng: random.Random | None = None,
        random_arrivals: bool = True,
    ) -> None:
        self.bays = list(bays)
        self.lanes = lanes
        self.fleet = list(fleet)
        self.new_vehicle = new_vehicle
        self.rng = rng or random.Random()
        self.random_arrivals = random_arrivals
        self.guest_cards = GuestCards()
        self.journeys: list[Journey] = []
        self.queues: dict[str, deque[Journey]] = {
            gate: deque() for gate in [*lanes.entry.values(), *lanes.exit.values()]
        }
        self.fleet_in_journey: set[str] = set()
        self.tag_resting_until: dict[str, float] = {}
        self.barrier_closes_at: dict[str, float] = {}

    # --- arrivals -----------------------------------------------------------
    def arrive(self, vehicle_class: VehicleClass, now: float) -> Journey | None:
        """A vehicle of this class reaches its entry lane, if a bay can take it.
        The bay is promised now, so two vehicles never head for the same one."""
        free = [
            bay for bay in self.bays
            if bay.accepts is vehicle_class and not (bay.occupied or bay.reserved or bay.obstacle)
        ]
        if not free:
            return None
        member = self._fleet_member(vehicle_class, now) if self.rng.random() < FLEET_SHARE else None
        if member is not None:
            card_uid = member.tag_uid
            if self.rng.random() < TAG_ON_OTHER_VEHICLE:
                # Somebody else's vehicle on this member's tag: flagged at entry,
                # and it leaves on the plate it came in with (decision B4).
                plate, vehicle_type, color = self.new_vehicle(vehicle_class, self.rng)
            else:
                plate, vehicle_type, color = member.plate_norm, member.vehicle_type, member.color_name
            self.fleet_in_journey.add(card_uid)
        else:
            card_uid = self.guest_cards.take(now)
            if card_uid is None:
                return None
            plate, vehicle_type, color = self.new_vehicle(vehicle_class, self.rng)
        bay = self.rng.choice(free)
        bay.reserved = True
        journey = Journey(
            vehicle_class=vehicle_class,
            entry_plate=None if self.rng.random() < ENTRY_READ_FAILURE else plate,
            exit_plate=(
                self.new_vehicle(vehicle_class, self.rng)[0]
                if self.rng.random() < EXIT_PLATE_MISMATCH
                else plate
            ),
            vehicle_type=vehicle_type,
            color_name=color,
            card_uid=card_uid,
            fleet_tag=member is not None,
            bay=bay,
            dwell_s=self.rng.uniform(*DWELL_S[vehicle_class]),
            due=now,
        )
        self.journeys.append(journey)
        self.queues[self.lanes.entry[vehicle_class]].append(journey)
        return journey

    def _fleet_member(self, vehicle_class: VehicleClass, now: float) -> FleetMember | None:
        candidates = [
            member for member in self.fleet
            if member.vehicle_class is vehicle_class
            and member.tag_uid not in self.fleet_in_journey
            and self.tag_resting_until.get(member.tag_uid, 0.0) <= now
        ]
        return self.rng.choice(candidates) if candidates else None

    # --- time ---------------------------------------------------------------
    def tick(self, now: float) -> list[Action]:
        """Advance every journey that is due, and close barriers whose time is up."""
        actions: list[Action] = []
        if self.random_arrivals:
            for vehicle_class, mean_s in ARRIVAL_MEAN_S.items():
                if self.rng.random() < 1.0 / mean_s:
                    self.arrive(vehicle_class, now)
        for journey in list(self.journeys):
            self._advance(journey, now, actions)
        for gate_id, closes_at in list(self.barrier_closes_at.items()):
            if now >= closes_at:
                del self.barrier_closes_at[gate_id]
                actions.append(PublishBarrier(gate_id, False, GateAction.CLOSE, "auto_close"))
        self.journeys = [journey for journey in self.journeys if journey.phase is not Phase.DONE]
        return actions

    def _at_barrier(self, journey: Journey, gate_id: str) -> bool:
        queue = self.queues[gate_id]
        return bool(queue) and queue[0] is journey

    def _advance(self, journey: Journey, now: float, actions: list[Action]) -> None:
        entry_gate = self.lanes.entry[journey.vehicle_class]
        exit_gate = self.lanes.exit[journey.vehicle_class]
        phase = journey.phase
        if phase is Phase.ENTRY_QUEUE and self._at_barrier(journey, entry_gate):
            actions.append(self._capture(entry_gate, Direction.ENTRY, journey, journey.entry_plate))
            journey.phase, journey.due = Phase.ENTRY_TAP_DUE, now + self.rng.uniform(*ENTRY_TAP_AFTER_S)
        elif phase is Phase.ENTRY_TAP_DUE and now >= journey.due:
            actions.append(PublishCardTap(entry_gate, Direction.ENTRY, journey.card_uid, None))
            journey.phase, journey.waiting_since = Phase.ENTRY_WAIT, now
        elif phase is Phase.ENTRY_WAIT and now - journey.waiting_since >= ENTRY_OPEN_TIMEOUT_S:
            # A refusal sends no command (lot full, blocked card, card already
            # inside), so silence is how a refusal looks from here.
            log.info("turned away at %s: no OPEN for card %s", entry_gate, journey.card_uid)
            self.queues[entry_gate].popleft()
            journey.bay.reserved = False
            self._rest_card(journey, now)
            journey.phase = Phase.DONE
        elif phase is Phase.ENTRY_PASSING and now >= journey.due:
            self.queues[entry_gate].popleft()
            journey.phase, journey.due = Phase.DRIVING_IN, now + self.rng.uniform(*DRIVE_IN_S)
        elif phase is Phase.DRIVING_IN and now >= journey.due:
            journey.bay.reserved = False
            journey.bay.occupied = True
            log.info("parked in %s", journey.bay.code)
            journey.phase, journey.due = Phase.PARKED, now + journey.dwell_s
        elif phase is Phase.PARKED and now >= journey.due:
            journey.bay.occupied = False
            log.info("left %s", journey.bay.code)
            journey.phase, journey.due = Phase.DRIVING_OUT, now + self.rng.uniform(*DRIVE_OUT_S)
        elif phase is Phase.DRIVING_OUT and now >= journey.due:
            self.queues[exit_gate].append(journey)
            journey.phase = Phase.EXIT_QUEUE
        elif phase is Phase.EXIT_QUEUE and self._at_barrier(journey, exit_gate):
            actions.append(self._capture(exit_gate, Direction.EXIT, journey, journey.exit_plate))
            journey.phase, journey.due = Phase.EXIT_TAP_DUE, now + self.rng.uniform(*EXIT_TAP_AFTER_S)
        elif phase is Phase.EXIT_TAP_DUE and now >= journey.due:
            actions.append(PublishCardTap(exit_gate, Direction.EXIT, journey.card_uid, journey.session_id))
            journey.phase, journey.waiting_since = Phase.EXIT_WAIT, now
        elif phase is Phase.EXIT_WAIT and now - journey.waiting_since >= EXIT_HOLD_TIMEOUT_S:
            log.warning(
                "held at %s for %.0f s with no release; leaving anyway (card %s)",
                exit_gate, EXIT_HOLD_TIMEOUT_S, journey.card_uid,
            )
            self._leave(journey, exit_gate, now, closed=False)
        elif phase is Phase.EXIT_PASSING and now >= journey.due:
            self._leave(journey, exit_gate, now, closed=not journey.released_manually)

    def _capture(self, gate_id: str, direction: Direction, journey: Journey, plate: str | None) -> PublishGateEvent:
        return PublishGateEvent(
            gate_id, direction, plate, journey.vehicle_class, journey.vehicle_type, journey.color_name
        )

    def _leave(self, journey: Journey, exit_gate: str, now: float, closed: bool) -> None:
        self.queues[exit_gate].popleft()
        if closed:
            self._free_card(journey)
        else:
            self._rest_card(journey, now)
        journey.phase = Phase.DONE

    def _free_card(self, journey: Journey) -> None:
        if journey.fleet_tag:
            self.fleet_in_journey.discard(journey.card_uid)
        else:
            self.guest_cards.release(journey.card_uid)

    def _rest_card(self, journey: Journey, now: float) -> None:
        if journey.fleet_tag:
            self.fleet_in_journey.discard(journey.card_uid)
            self.tag_resting_until[journey.card_uid] = now + CARD_REST_S
        else:
            self.guest_cards.rest(journey.card_uid, now)

    # --- commands ------------------------------------------------------------
    def on_command(
        self,
        gate_id: str,
        action: GateAction,
        session_id: int | None,
        auto_close_s: int | None,
        reason: str,
        now: float,
    ) -> list[Action]:
        """A barrier command for one of the lanes. Only OPEN moves a vehicle.

        At an entry, OPEN admits the vehicle waiting at the barrier and names its
        session. At an exit, OPEN with that vehicle's session id means the session
        closed; OPEN with no session id is an operator's manual release of a held
        exit, whose session stays open. OPEN for any other session is not this
        vehicle's.
        """
        if gate_id not in self.queues:
            return []
        if action is GateAction.CLOSE:
            self.barrier_closes_at.pop(gate_id, None)
            return [PublishBarrier(gate_id, False, GateAction.CLOSE, reason)]
        if action is not GateAction.OPEN:
            return []
        actions: list[Action] = [PublishBarrier(gate_id, True, GateAction.OPEN, reason)]
        self.barrier_closes_at[gate_id] = now + (auto_close_s or DEFAULT_AUTO_CLOSE_S)
        queue = self.queues[gate_id]
        head = queue[0] if queue else None
        if head is None:
            return actions
        if head.phase is Phase.ENTRY_WAIT:
            head.session_id = session_id
            head.phase, head.due = Phase.ENTRY_PASSING, now + PASS_S
        elif head.phase is Phase.EXIT_WAIT:
            if session_id is None:
                log.info("manual release at %s for card %s", gate_id, head.card_uid)
                head.released_manually = True
            elif session_id != head.session_id:
                return actions
            head.phase, head.due = Phase.EXIT_PASSING, now + PASS_S
        return actions
```

- [ ] **Step 4: Run the journey tests**

Run: `PYTEST tests/test_mock_journeys.py`
Expected: PASS.

- [ ] **Step 5: Rewrite the publisher around the journeys**

Replace the whole of `platform/sim/mock_publisher.py` with:

```python
#!/usr/bin/env python3
"""Fake nodes for the 60-bay lot - plan 2a (spec 2026-09-15 section 5), with plan
2b's gate journeys (spec 2026-09-17 section 6).

Publishes real MQTT on the real topics, with the real sp_schemas models and the
15 real node ids, so the platform cannot tell the difference between this and
hardware:

  * vehicles on journeys through the four lanes: a capture, a card tap, the
    barrier command the backend answers with, a bay, and the way out. The
    decisions are journeys.py's, which is pure; this file publishes them
  * both sensing sources, independently: each zone camera node publishes its
    zones' slots, each sonar node its ten readings
  * deliberate disagreements, non-vehicle obstacles and node dropouts, so the
    UNKNOWN path is exercised rather than assumed
  * retained heartbeats for every gate, zone and sonar node, and a retained
    barrier status for every gate, as the MQTT contract specifies for real nodes

Nothing here types a node id, a slot code or a plate: the topology comes from
nodes.yaml (scripts.gen_nodes) and lot_geometry.py (scripts.lot_geometry), and
the registered fleet from scripts.demo_fleet, which is why the compose service
runs this with PYTHONPATH=/app. Every heartbeat, observation, capture, tap and
barrier status carries sim=true, so every evaluation query filters it out; a
dropout publishes the bare LWT payload {"online": false}, exactly what the
broker would send.

The lot starts empty: only journeys park vehicles, so open sessions, occupied
bays and "vehicles inside" agree. Journeys live on the Topology, not on the
connection, so a broker reconnect keeps them; a process restart does not
(spec section 6.4).

    python sim/mock_publisher.py
"""

import asyncio
import logging
import os
import random
import signal
from dataclasses import dataclass, field
from datetime import datetime, timezone

import aiomqtt
import httpx
from sp_schemas import topics
from sp_schemas.enums import (
    BarrierState,
    ColorName,
    Direction,
    GateAction,
    SlotState,
    VehicleClass,
    VehicleType,
)
from sp_schemas.ids import uuid7
from sp_schemas.mqtt import (
    CardEvent,
    GateCommand,
    GateEvent,
    GateStatus,
    NodeHealth,
    SensorReading,
    SensorReadings,
    SlotObservation,
    ZoneSlots,
)
from sp_schemas.plate import format_plate

import journeys
from scripts import demo_fleet
from scripts.gen_nodes import NodeSpec, load_nodes
from scripts.lot_geometry import GATES, ZONES, GateSpec, ZoneSpec, slots_for

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)-5s %(name)s %(message)s",
)
log = logging.getLogger("mock")

MQTT_HOST = os.environ.get("MQTT_HOST", "localhost")
MQTT_PORT = int(os.environ.get("MQTT_PORT", "1883"))
MQTT_USER = os.environ.get("MQTT_USERNAME", "simulator")
MQTT_PASS = os.environ.get("MQTT_PASSWORD", "")
API_URL = os.environ.get("INTERNAL_API_URL", "http://backend:8000")

TICK_S = 3.0
KEEPALIVE_S = 60.0
#: Real nodes use the same cadence; node_offline_after_s tolerates three misses.
HEARTBEAT_S = 5.0
RECONNECT_S = 5.0
SEED_CHECK_S = 10.0
JOURNEY_TICK_S = 1.0
DISAGREE_P = 0.04
DROPOUT_EVERY_S = (240.0, 420.0)
DROPOUT_FOR_S = (40.0, 70.0)
OBSTACLE_EVERY_S = (300.0, 600.0)
OBSTACLE_FOR_S = (120.0, 300.0)

rng = random.Random()


def now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class Bay:
    """One bay's physical truth, plus what each source last published for it."""

    code: str
    zone_id: int
    accepts: VehicleClass
    zone_node: str
    sonar_node: str
    sonar_index: int
    occupied: bool = False
    #: Promised to a vehicle on its way in (journeys.Traffic.arrive).
    reserved: bool = False
    #: A bin or a stray trolley: an echo for the sonar, no vehicle mask for the
    #: camera - neither source is malfunctioning (doc 01 section 7).
    obstacle: bool = False
    last_published: dict[str, SlotState] = field(default_factory=dict)
    last_published_at: dict[str, float] = field(default_factory=dict)

    def camera_reading(self) -> tuple[SlotState, float, float]:
        if self.occupied:
            fill = min(0.98, max(0.46, rng.gauss(0.75, 0.09)))
        else:
            fill = min(0.24, max(0.0, rng.gauss(0.05, 0.04)))
        state = SlotState.OCCUPIED if fill >= 0.45 else SlotState.FREE
        return state, round(fill, 3), round(rng.uniform(0.84, 0.99), 3)

    def sonar_reading(self) -> tuple[SlotState, int]:
        occupied = self.occupied or self.obstacle
        if rng.random() < DISAGREE_P:
            occupied = not occupied
        distance = rng.randint(700, 1400) if occupied else rng.randint(2100, 2600)
        return (SlotState.OCCUPIED if occupied else SlotState.FREE), distance


@dataclass
class Topology:
    bays: list[Bay]
    #: Every gate, zone and sonar node. board-1 is a screen, not simulated here.
    heartbeat_nodes: list[str]
    gates: list[str]
    #: Here, not on the MQTT connection, so a reconnect keeps every journey.
    traffic: journeys.Traffic


def new_vehicle(vehicle_class: VehicleClass, generator: random.Random) -> tuple[str, VehicleType, ColorName]:
    """A vehicle outside the registered fleet, in the demo mix."""
    return (
        demo_fleet.random_plate(vehicle_class, generator),
        demo_fleet.weighted(demo_fleet.TYPE_WEIGHTS[vehicle_class], generator),
        demo_fleet.weighted(demo_fleet.COLOR_WEIGHTS, generator),
    )


def build_topology(
    nodes: list[NodeSpec],
    zones: list[ZoneSpec] = ZONES,
    gates: list[GateSpec] = GATES,
    fleet: list[demo_fleet.FleetVehicle] = demo_fleet.FLEET,
) -> Topology:
    """The mock's whole world, derived from the single sources."""
    bays = [
        Bay(
            code=spec.code, zone_id=zone.id, accepts=zone.accepts, zone_node=zone.node_id,
            sonar_node=spec.sonar_node_id, sonar_index=spec.sonar_index,
        )
        for zone in zones
        for spec in slots_for(zone)
    ]
    referenced = (
        {bay.zone_node for bay in bays}
        | {bay.sonar_node for bay in bays}
        | {gate.node_id for gate in gates}
    )
    missing = referenced - {node.id for node in nodes}
    if missing:
        raise ValueError(f"lot_geometry names nodes that nodes.yaml does not: {sorted(missing)}")
    heartbeat = [node.id for node in nodes if node.kind in ("gate", "zone", "sonar")]
    lanes = journeys.Lanes(
        entry={gate.accepts: gate.node_id for gate in gates if gate.direction is Direction.ENTRY},
        exit={gate.accepts: gate.node_id for gate in gates if gate.direction is Direction.EXIT},
    )
    return Topology(
        bays=bays,
        heartbeat_nodes=heartbeat,
        gates=[gate.node_id for gate in gates],
        traffic=journeys.Traffic(bays, lanes, fleet, new_vehicle, rng=rng),
    )


async def run_until_first_failure(tasks: list[asyncio.Task], stop: asyncio.Event) -> BaseException | None:
    """Wait for the stop signal or for ANY task to end, whichever comes first.

    The old mock awaited only stop.wait(). When the broker restarted, each loop
    died inside its own task, nothing noticed, and the mock never reconnected
    (2026-09-13). A loop never ends on its own, so an ending task always means
    trouble: its exception is returned, and the caller reconnects.
    """
    stopper = asyncio.create_task(stop.wait(), name="stop")
    try:
        done, _pending = await asyncio.wait([*tasks, stopper], return_when=asyncio.FIRST_COMPLETED)
    finally:
        stopper.cancel()
    for task in done:
        if task is stopper:
            continue
        if task.cancelled():
            return asyncio.CancelledError(f"{task.get_name()} was cancelled")
        return task.exception() or RuntimeError(f"{task.get_name()} ended without an error")
    return None


class Mock:
    def __init__(self, client: aiomqtt.Client, topology: Topology) -> None:
        self.client = client
        self.bays = topology.bays
        self.heartbeat_nodes = topology.heartbeat_nodes
        self.gates = topology.gates
        self.traffic = topology.traffic
        self.offline: set[str] = set()

    def start(self) -> list[asyncio.Task]:
        loops = [self.heartbeats, self.zone_loop, self.sonar_loop, self.journey_loop,
                 self.command_loop, self.dropout_loop, self.obstacle_loop]
        return [asyncio.create_task(loop(), name=loop.__name__) for loop in loops]

    async def publish(self, topic: str, model, qos: int = 1, retain: bool = False) -> None:
        await self.client.publish(topic, model.model_dump_json().encode("utf-8"), qos=qos, retain=retain)

    # --- heartbeats ----------------------------------------------------------
    async def heartbeats(self) -> None:
        while True:
            for node_id in self.heartbeat_nodes:
                if node_id in self.offline:
                    continue
                await self.publish(
                    topics.node_health(node_id),
                    NodeHealth(
                        node_id=node_id, ts=now(), online=True, sim=True, fw_version="2.0-sim",
                        cpu_pct=round(rng.uniform(18, 64), 1), mem_pct=round(rng.uniform(35, 72), 1),
                        temp_c=round(rng.uniform(42, 63), 1), rssi=rng.randint(-72, -44),
                        uptime_s=int(asyncio.get_running_loop().time()),
                    ),
                    retain=True,
                )
            await asyncio.sleep(HEARTBEAT_S)

    # --- slot sources ----------------------------------------------------------
    @staticmethod
    def _due(bay: Bay, source: str, state: SlotState, clock: float) -> bool:
        """Publish on change plus a keep-alive, never every tick (doc 06 4.3)."""
        fresh = clock - bay.last_published_at.get(source, float("-inf")) < KEEPALIVE_S
        if bay.last_published.get(source) == state and fresh:
            return False
        bay.last_published[source] = state
        bay.last_published_at[source] = clock
        return True

    async def zone_loop(self) -> None:
        while True:
            await asyncio.sleep(TICK_S)
            clock = asyncio.get_running_loop().time()
            batches: dict[tuple[str, int], list[SlotObservation]] = {}
            for bay in self.bays:
                if bay.zone_node in self.offline:
                    continue
                state, fill, confidence = bay.camera_reading()
                if self._due(bay, "camera", state, clock):
                    batches.setdefault((bay.zone_node, bay.zone_id), []).append(
                        SlotObservation(slot_id=bay.code, state=state, fill_ratio=fill, confidence=confidence)
                    )
            for (node_id, zone_id), observations in batches.items():
                await self.publish(
                    topics.zone_slots(zone_id),
                    ZoneSlots(event_id=uuid7(), node_id=node_id, ts=now(), sim=True,
                              inference_ms=rng.randint(950, 1400), slots=observations),
                )

    async def sonar_loop(self) -> None:
        while True:
            await asyncio.sleep(TICK_S)
            clock = asyncio.get_running_loop().time()
            batches: dict[str, list[SensorReading]] = {}
            for bay in self.bays:
                if bay.sonar_node in self.offline:
                    continue
                state, distance = bay.sonar_reading()
                if self._due(bay, "ultrasonic", state, clock):
                    batches.setdefault(bay.sonar_node, []).append(
                        SensorReading(slot_id=bay.code, sensor_index=bay.sonar_index,
                                      distance_mm=distance, raw_state=state)
                    )
            for node_id, readings in batches.items():
                await self.publish(
                    topics.sensor_readings(node_id),
                    SensorReadings(event_id=uuid7(), node_id=node_id, ts=now(), sim=True, readings=readings),
                    qos=0,
                )

    # --- gate journeys (spec 2026-09-17 section 6) -------------------------------
    async def perform(self, action: journeys.Action) -> None:
        """Publish what a journey did, as the gate node that saw it would."""
        if isinstance(action, journeys.PublishGateEvent):
            await self.publish(
                topics.gate_event(action.gate_id),
                GateEvent(
                    event_id=uuid7(), node_id=action.gate_id, ts=now(), sim=True,
                    direction=action.direction,
                    plate_text=format_plate(action.plate), plate_norm=action.plate,
                    plate_conf=round(rng.uniform(0.86, 0.99), 3) if action.plate else None,
                    vehicle_type=action.vehicle_type, vehicle_class=action.vehicle_class,
                    color_name=action.color_name, color_hex=demo_fleet.COLOR_HEX[action.color_name],
                    needs_review=action.plate is None,
                ),
            )
        elif isinstance(action, journeys.PublishCardTap):
            await self.publish(
                topics.gate_card(action.gate_id),
                CardEvent(
                    event_id=uuid7(), node_id=action.gate_id, ts=now(), sim=True,
                    card_uid=action.card_uid, direction=action.direction, session_id=action.session_id,
                ),
            )
        elif isinstance(action, journeys.PublishBarrier):
            await self.publish(
                topics.gate_status(action.gate_id),
                GateStatus(
                    event_id=uuid7(), node_id=action.gate_id, ts=now(), sim=True, online=True,
                    barrier=BarrierState.OPEN if action.is_open else BarrierState.CLOSED,
                    last_action=action.action, last_reason=action.reason,
                ),
                retain=True,
            )

    async def journey_loop(self) -> None:
        """Advance every journey once a second (spec section 6.1)."""
        loop = asyncio.get_running_loop()
        while True:
            await asyncio.sleep(JOURNEY_TICK_S)
            for action in self.traffic.tick(loop.time()):
                await self.perform(action)

    async def command_loop(self) -> None:
        """Barrier commands for the four lanes. The simulator's ACL may read
        spl/v1/gate/+/cmd; every gate first reports its barrier closed."""
        loop = asyncio.get_running_loop()
        for gate_id in self.gates:
            await self.perform(journeys.PublishBarrier(gate_id, False, GateAction.CLOSE, "simulator connected"))
        await self.client.subscribe(topics.gate_cmd("+"), qos=1)
        async for message in self.client.messages:
            gate_id = topics.parse_node_id(str(message.topic))
            try:
                command = GateCommand.model_validate_json(message.payload)
            except ValueError as exc:
                log.warning("unreadable gate command on %s (%s)", message.topic, exc)
                continue
            for action in self.traffic.on_command(
                gate_id, command.action, command.session_id, command.auto_close_s,
                command.reason, loop.time(),
            ):
                await self.perform(action)

    # --- fault injection ---------------------------------------------------------
    async def dropout_loop(self) -> None:
        """Take a zone or sonar node offline now and then, with the retained
        offline heartbeat its LWT would produce."""
        candidates = sorted({b.zone_node for b in self.bays} | {b.sonar_node for b in self.bays})
        while True:
            await asyncio.sleep(rng.uniform(*DROPOUT_EVERY_S))
            node_id = rng.choice(candidates)
            duration = rng.uniform(*DROPOUT_FOR_S)
            log.warning("simulating dropout of %s for %.0f s", node_id, duration)
            self.offline.add(node_id)
            await self.publish(topics.node_health(node_id), NodeHealth(online=False), retain=True)
            await asyncio.sleep(duration)
            self.offline.discard(node_id)
            for bay in self.bays:
                if node_id in (bay.zone_node, bay.sonar_node):
                    bay.last_published.clear()
            log.info("node %s back online", node_id)

    async def obstacle_loop(self) -> None:
        while True:
            await asyncio.sleep(rng.uniform(*OBSTACLE_EVERY_S))
            # Never a bay a vehicle is heading for.
            free = [b for b in self.bays if not (b.occupied or b.reserved or b.obstacle)]
            if not free:
                continue
            bay = rng.choice(free)
            bay.obstacle = True
            log.warning("obstacle placed in %s (camera: free, sonar: occupied)", bay.code)
            try:
                await asyncio.sleep(rng.uniform(*OBSTACLE_FOR_S))
            finally:
                # Also on cancellation: main() cancels every loop task on a
                # reconnect, and bays carry over to the next connection, so a
                # hold that only cleared on normal completion left that bay
                # permanently obstacle=True (review finding on 3e0e0b5).
                bay.obstacle = False


async def wait_until_seeded(topology: Topology) -> None:
    """Refuse to publish for bays the database does not know. The database is
    seeded from the same lot_geometry, so a missing bay means it was not seeded.
    Extra slots are fine: one an operator added in the dashboard (NFR-10) is
    simply not simulated."""
    expected = {bay.code for bay in topology.bays}
    async with httpx.AsyncClient(timeout=5.0) as client:
        while True:
            try:
                response = await client.get(f"{API_URL}/api/public/lot-plan")
                response.raise_for_status()
                missing = expected - {slot["code"] for slot in response.json().get("slots", [])}
                if not missing:
                    log.info("lot plan has all %d simulated bays", len(expected))
                    return
                # A plain seed converges the lot in place. --reset would also
                # wipe sessions and cards, which a missing bay never calls for.
                log.error(
                    "the database is not seeded with the current lot (%d of %d bays missing); "
                    "run: docker compose exec backend python -m scripts.seed",
                    len(missing), len(expected),
                )
            except Exception as exc:  # the backend may still be starting
                log.info("waiting for backend (%s)", exc)
            await asyncio.sleep(SEED_CHECK_S)


async def main() -> int:
    topology = build_topology(load_nodes())
    await wait_until_seeded(topology)

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:
            pass  # Windows

    while not stop.is_set():
        tasks: list[asyncio.Task] = []
        try:
            async with aiomqtt.Client(
                hostname=MQTT_HOST, port=MQTT_PORT,
                username=MQTT_USER or None, password=MQTT_PASS or None,
                identifier="spl-mock-publisher",
            ) as client:
                log.info("connected to %s:%s as %s", MQTT_HOST, MQTT_PORT, MQTT_USER)
                # A fresh connection republishes every bay on the first tick.
                for bay in topology.bays:
                    bay.last_published.clear()
                tasks = Mock(client, topology).start()
                failure = await run_until_first_failure(tasks, stop)
                if failure is not None:
                    log.warning("a mock loop ended (%r); reconnecting in %.0f s", failure, RECONNECT_S)
        except aiomqtt.MqttError as exc:
            log.warning("broker connection failed (%s); retrying in %.0f s", exc, RECONNECT_S)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        if not stop.is_set():
            await asyncio.sleep(RECONNECT_S)

    log.info("mock publisher stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
```

- [ ] **Step 6: Update the topology tests**

In `platform/backend/tests/test_mock_topology.py`:

1. Add `import sys` after `import importlib.util`. Directly after the
   `if not MOCK_PATH.exists(): ...` block, add:

```python
# mock_publisher imports its sibling module journeys, as it does in the container.
sys.path.insert(0, str(MOCK_PATH.parent))
```

2. Delete the whole `test_initial_occupancy_leaves_at_a_future_time` function.

3. Append:

```python
def test_each_class_has_one_entry_and_one_exit_lane():
    lanes = mock.build_topology(load_nodes()).traffic.lanes
    assert lanes.entry == {mock.VehicleClass.MOTORBIKE: "gate-moto-in", mock.VehicleClass.CAR: "gate-car-in"}
    assert lanes.exit == {mock.VehicleClass.MOTORBIKE: "gate-moto-out", mock.VehicleClass.CAR: "gate-car-out"}


def test_a_gate_missing_from_nodes_yaml_is_refused():
    nodes = [n for n in load_nodes() if n.id != "gate-car-out"]
    with pytest.raises(ValueError, match="gate-car-out"):
        mock.build_topology(nodes)


def test_the_lot_starts_empty():
    topology = mock.build_topology(load_nodes())
    assert not any(bay.occupied or bay.reserved for bay in topology.bays)
    assert topology.traffic.journeys == []


def test_journeys_live_on_the_topology_so_a_reconnect_keeps_them():
    topology = mock.build_topology(load_nodes())
    journey = topology.traffic.arrive(mock.VehicleClass.CAR, now=0.0)
    first, second = mock.Mock(None, topology), mock.Mock(None, topology)
    assert first.traffic is second.traffic and journey in second.traffic.journeys


def test_actions_become_valid_mqtt_messages():
    class Client:
        def __init__(self):
            self.sent = []

        async def publish(self, topic, payload, qos=1, retain=False):
            self.sent.append((topic, payload, retain))

    client = Client()
    instance = mock.Mock(client, mock.build_topology(load_nodes()))
    journeys = mock.journeys
    actions = [
        journeys.PublishGateEvent(
            "gate-moto-in", mock.Direction.ENTRY, None, mock.VehicleClass.MOTORBIKE,
            mock.VehicleType.SCOOTER, mock.ColorName.RED,
        ),
        journeys.PublishCardTap("gate-moto-out", mock.Direction.EXIT, "SIMG0001", 7),
        journeys.PublishBarrier("gate-car-in", True, mock.GateAction.OPEN, "session_opened"),
    ]

    async def scenario():
        for action in actions:
            await instance.perform(action)

    asyncio.run(scenario())
    (event_topic, event, _), (tap_topic, tap, _), (status_topic, status, retained) = client.sent
    event = mock.GateEvent.model_validate_json(event)
    assert event_topic == "spl/v1/gate/gate-moto-in/event"
    assert event.sim and event.plate_norm is None and event.needs_review
    assert tap_topic == "spl/v1/gate/gate-moto-out/card"
    assert mock.CardEvent.model_validate_json(tap).session_id == 7
    assert status_topic == "spl/v1/gate/gate-car-in/status" and retained
    assert mock.GateStatus.model_validate_json(status).barrier is mock.BarrierState.OPEN
```

- [ ] **Step 7: Run the backend suite**

Run: `PYTEST tests`
Expected: PASS, including every mock test.

- [ ] **Step 8: Check the mock starts, without the live broker**

The live broker is not used before Task 9. Check that the module imports in the
backend image with the worktree's `platform/sim` mounted, as it will run:

```bash
MSYS_NO_PATHCONV=1 docker run --rm -v D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/platform/backend:/app -v D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/platform/sim:/app/sim:ro -v D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/platform/nodes.yaml:/nodes.yaml -e PYTHONPATH=/app -w /app/sim --entrypoint python smartparkinglot-backend -c "import mock_publisher as m; t = m.build_topology(m.load_nodes()); print(len(t.bays), len(t.gates), len(t.traffic.fleet))"
```

Expected: `60 4 45`. This is how the mock container runs it (`PYTHONPATH=/app`, the
script's directory first on `sys.path`). The image's installed `sp_schemas` is
`main`'s, which is enough here: 2b changes no MQTT model.

- [ ] **Step 9: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b add platform/sim/journeys.py platform/sim/mock_publisher.py platform/backend/tests/test_mock_journeys.py platform/backend/tests/test_mock_topology.py
git -C D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b commit -m "feat: the mock drives gate journeys - capture, tap, barrier, bay, and out"
```

---
### Task 9: Cutover and 2b acceptance

Spec §8.

This task changes the live stack and **resets the dev database**, so it starts by
asking the user. Every command below is literal.

`COMPOSE` means:
`docker compose -f D:/SmartParkingLot/platform/docker-compose.yml -f D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/.superpowers/sdd/2026-09-17-sessions-rfid-2b/harness/compose.2b.yml`

**Files:**
- Modify: `docs/superpowers/plans/2026-09-10-motorbike-lot-foundation-followups.md`

**Interfaces:**
- Consumes: everything from Tasks 1–8, and the live compose stack.
- Produces: a dev stack running 2b, and the acceptance evidence.

- [ ] **Step 1: Preconditions**

Check all of these:
- `git -C D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b status --short` prints
  nothing, and Tasks 1–8 are committed.
- `docker ps --format "{{.Names}}"` lists the six `smartparkinglot-*` containers.
- `D:/SmartParkingLot-backups` exists.
- The second compose file resolves to the worktree. Print only these fields, because
  the full `config` output contains `.env` values:

  ```bash
  docker compose -f D:/SmartParkingLot/platform/docker-compose.yml -f D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/.superpowers/sdd/2026-09-17-sessions-rfid-2b/harness/compose.2b.yml --profile sim config --format json | D:/SmartParkingLot/platform/.venv/Scripts/python.exe -B -c "import json,sys; s=json.load(sys.stdin)['services']; print({n: s[n]['build']['context'] for n in ('backend','frontend','mock')}, [v['source'] for v in s['mock']['volumes']])"
  ```

  Expected: all three contexts under
  `D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/platform` (or its Windows
  spelling), and one mock volume, the worktree's `platform/sim`.

- [ ] **Step 2: Ask the user**

Stop and ask the user, in these words or close to them:

> Task 9 resets the dev database `spl`. It keeps a backup at
> `D:\SmartParkingLot-backups\spl-before-2b.dump`, then rebuilds the backend, the
> frontend and the mock from the 2b worktree, and re-seeds 30 days of data. Go ahead?

Continue only on a clear yes.

- [ ] **Step 3: Back up the dev database**

```bash
MSYS_NO_PATHCONV=1 docker exec smartparkinglot-db-1 pg_dump -U spl -d spl -Fc -f /tmp/spl-before-2b.dump
MSYS_NO_PATHCONV=1 docker cp smartparkinglot-db-1:/tmp/spl-before-2b.dump D:/SmartParkingLot-backups/spl-before-2b.dump
MSYS_NO_PATHCONV=1 docker exec smartparkinglot-db-1 stat -c %s /tmp/spl-before-2b.dump
stat -c %s /d/SmartParkingLot-backups/spl-before-2b.dump
MSYS_NO_PATHCONV=1 docker exec smartparkinglot-db-1 rm -f /tmp/spl-before-2b.dump
```

Expected: the two sizes are equal.

- [ ] **Step 4: Stop the mock**

```bash
docker compose -f D:/SmartParkingLot/platform/docker-compose.yml -f D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/.superpowers/sdd/2026-09-17-sessions-rfid-2b/harness/compose.2b.yml --profile sim stop mock
```

- [ ] **Step 5: Rebuild the backend, which runs migration 0004**

```bash
docker compose -f D:/SmartParkingLot/platform/docker-compose.yml -f D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/.superpowers/sdd/2026-09-17-sessions-rfid-2b/harness/compose.2b.yml up -d --no-deps --build backend
timeout 180 docker logs -f smartparkinglot-backend-1 2>&1 | grep -m1 -E "Application startup complete|Traceback"
docker logs smartparkinglot-backend-1 2>&1 | grep "Running upgrade"
MSYS_NO_PATHCONV=1 docker exec smartparkinglot-db-1 psql -U spl -d spl -At -c "SELECT version_num FROM alembic_version"
```

Expected: `Application startup complete`, then `Running upgrade 0003 -> 0004`, then
`0004`.

- [ ] **Step 6: Reset and seed**

```bash
time docker compose -f D:/SmartParkingLot/platform/docker-compose.yml -f D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/.superpowers/sdd/2026-09-17-sessions-rfid-2b/harness/compose.2b.yml exec -T backend python -m scripts.seed --reset --days 30
MSYS_NO_PATHCONV=1 docker exec smartparkinglot-db-1 psql -U spl -d spl -At -c "SELECT 'registered tags', count(*) FROM cards WHERE kind = 'registered'" -c "SELECT 'not closed', count(*) FROM sessions WHERE status <> 'closed'" -c "SELECT vehicle_class, count(*), sum(fee) FROM sessions GROUP BY 1 ORDER BY 1" -c "SELECT 'active policies', count(*), count(DISTINCT COALESCE(vehicle_class, '')) FROM fee_policy WHERE is_active"
```

Expected:
- the seed prints `fleet: 45 registered vehicles and tags`, then
  `topology ready: 60 slots (50 motorbike, 10 car)`, then `seed complete`
- `real` is under `5m0s`
- `registered tags|45` and `not closed|0`
- `car|<n>|0` and `motorbike|<m>|<a positive sum>`
- `active policies|<k>|<k>`, the two numbers equal

- [ ] **Step 7: Rebuild the frontend**

```bash
docker compose -f D:/SmartParkingLot/platform/docker-compose.yml -f D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/.superpowers/sdd/2026-09-17-sessions-rfid-2b/harness/compose.2b.yml up -d --no-deps --build frontend
docker ps --filter name=smartparkinglot-frontend-1 --format "{{.Status}}"
```

Expected: the build succeeds (`next build` also runs the linter), and the status reads
`Up … (healthy)` within a minute.

- [ ] **Step 8: Build and start the mock, last**

```bash
docker compose -f D:/SmartParkingLot/platform/docker-compose.yml -f D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/.superpowers/sdd/2026-09-17-sessions-rfid-2b/harness/compose.2b.yml --profile sim up -d --no-deps --build --force-recreate mock
timeout 120 docker logs -f smartparkinglot-mock-1 2>&1 | grep -m1 "connected to"
docker logs smartparkinglot-mock-1 2>&1 | grep -m1 "lot plan has all"
date -u
```

Expected: `lot plan has all 60 simulated bays`, and
`connected to mosquitto:1883 as simulator`. Record the `date -u` output in the
report as the mock's start. The acceptance queries below count relative to `now()`,
so no command needs it.

- [ ] **Step 9: Acceptance: every lane, the right class, the tariff**

At least 10 minutes after Step 8, run:

```bash
MSYS_NO_PATHCONV=1 docker exec smartparkinglot-db-1 psql -U spl -d spl -At -c "SELECT entry_gate, vehicle_class, count(*) FILTER (WHERE status = 'open'), count(*) FILTER (WHERE status = 'closed') FROM sessions WHERE sim AND created_at > now() - interval '30 minutes' GROUP BY 1, 2 ORDER BY 1" -c "SELECT exit_gate, vehicle_class, count(*) FROM sessions WHERE sim AND status = 'closed' AND exit_ts > now() - interval '30 minutes' GROUP BY 1, 2 ORDER BY 1" -c "SELECT vehicle_class, fee, count(*) FROM sessions WHERE sim AND status = 'closed' AND exit_ts > now() - interval '30 minutes' GROUP BY 1, 2 ORDER BY 1, 2"
MSYS_NO_PATHCONV=1 docker exec smartparkinglot-db-1 psql -U spl -d spl -At -c "SELECT gate_id, online, barrier FROM gate_status ORDER BY gate_id"
```

Expected:
- **Entries:** `gate-car-in|car|…|≥1` and `gate-moto-in|motorbike|…|≥1`. No other class
  on either lane.
- **Exits:** `gate-car-out|car|≥1` and `gate-moto-out|motorbike|≥1`.
- **Fees:**
  - every `car` row has fee `0`
  - `motorbike` fees follow the time of day in Ho Chi Minh City: `2000` before 18:00;
    `3000` once a stay overlaps 18:00; plus `10000` per started hour after 21:00
- **Gates:** four `gate_status` rows, each `t` (online), with barrier `open` or `closed`.

- [ ] **Step 10: Acceptance: a tag on another vehicle, and nothing broken**

Poll once a minute, for up to 45 minutes, until the first query returns at least 1.
At the demo mix, this happens about five times an hour.

```bash
MSYS_NO_PATHCONV=1 docker exec smartparkinglot-db-1 psql -U spl -d spl -At -c "SELECT count(*) FROM alerts WHERE kind = 'tag_vehicle_mismatch' AND ts > now() - interval '2 hours'"
MSYS_NO_PATHCONV=1 docker exec smartparkinglot-db-1 psql -U spl -d spl -At -c "SELECT s.id, s.status, s.mismatch_flag, s.card_uid FROM alerts a JOIN sessions s ON a.entity = 'session' AND s.id = a.entity_id::int WHERE a.kind = 'tag_vehicle_mismatch' ORDER BY a.ts DESC LIMIT 1"
docker logs --since 30m smartparkinglot-backend-1 2>&1 | grep -c -E "ingest failed|invalid payload dropped"
```

Expected:
- the count is ≥ 1
- the session row has status `open` or `closed` (the barrier opened), `t`
  (flagged), and a `REG…` card
- the ingest error count is `0`

- [ ] **Step 11: Acceptance: a held exit, released by the user**

Wait for the next exit mismatch. At the demo mix this is every 15–20 minutes, so
allow up to 45:

```bash
timeout 2700 docker logs -f --since 1m smartparkinglot-backend-1 2>&1 | grep -m1 "plate mismatch, barrier held"
```

As soon as it appears, ask the user:

> An exit barrier is being held for a plate mismatch. Please open `/admin`, find the
> `plate_mismatch` alert, and press **Open** on that exit gate in the Gates card
> within 3 minutes. Then, if you like, force-close the session from Review.

After the user answers, run:

```bash
docker logs --since 10m smartparkinglot-mock-1 2>&1 | grep -E "manual release at|leaving anyway"
```

Expected:
- `manual release at gate-…` when the user opened the gate in time
- otherwise `held at gate-… leaving anyway`, which is also acceptable (spec §8)

Record which one.

- [ ] **Step 12: Acceptance: the pages**

`/admin` needs a login, and agents must not enter passwords. Ask the user to sign in
and confirm each of these:
- **Overview.** "Revenue today" shows a total above 0 ₫ and its motorbike/car split.
  The activity ticker shows classes, and "registered tag" on tag sessions.
- **Cards.** The page lists the 45 `REG…` tags with plate, class and owner, and the
  guest cards (`0401B7C1` … and the mock's `SIMG…`).
  - Filtering by kind and searching by a plate both work.
  - Registering a guest card to a vehicle whose tag is inside the lot is refused, with
    a plain message.
- **Settings → Fees.**
  - The Motorbike, Car and Default tabs work.
  - The one-click "20:00 → 23:30" example on the Motorbike policy previews
    33.000 VND.
  - Lowering the overnight fee to 30000 and saving shows an error under
    "Overnight fee". Leave the page without saving afterwards.
- **Sessions.** It shows Class and a "tag" badge. The class filter works. A
  registered-tag session's drawer shows its registered plate.

- [ ] **Step 13: Final suites and gates**

Run `PYTEST tests`, then `SCHEMA_PYTEST`, then gates 1–5. Expected: all green, and
`git -C D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b status --short` is
clean.

- [ ] **Step 14: Close the follow-ups 2b resolved**

In `docs/superpowers/plans/2026-09-10-motorbike-lot-foundation-followups.md`, make
these replacements:

1. **Simulator.** In the bullet that starts `- **Simulator.**`, replace the sentence
   `Gate and card traffic on the four lanes is plan 2b.` (it wraps across two lines)
   with `Plan 2b added gate and card journeys on the four lanes.`

2. **Live mock traffic.** In the bullet that starts
   `- **The live mock's gate and health traffic.**`, replace the sentence
   `Gate detections return with the gate traffic of plan 2b.` with
   `Plan 2b's journeys brought gate detections back.`

3. **Fee policies.** Replace the whole bullet that starts
   `- **Per-class fee policies in the admin API and UI.**` with:

```markdown
- **Per-class fee policies in the admin API and UI** (resolved in plan 2b).
  `FeePolicyIn` takes the class, the mode and every flat-tariff field. The settings
  page edits policies per class with a draft preview, and `tests/test_fee.py`
  covers `NightBasis.ENTRY` and `NightBasis.EXIT`.
```

4. **Motorbike sessions.** Replace the whole bullet that starts
   `- **Synthetic motorbike sessions in the seed.**` with:

```markdown
- **Synthetic motorbike sessions in the seed** (resolved in plan 2b). The seed
  writes 30 days of motorbike sessions billed on the motorbike tariff, the
  registered demo fleet, and slot history for all 60 bays.
```

Then commit:

```bash
git -C D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b add docs/superpowers/plans/2026-09-10-motorbike-lot-foundation-followups.md
git -C D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b commit -m "docs: close the plan 1 follow-ups that plan 2b resolves"
```

---

## After the merge

This is not a task. The controller runs these steps after the final review, once
`superpowers:finishing-a-development-branch` has merged the branch into `main`.

The live stack still builds from the worktree, so it has to move back to `main`
before the worktree goes:

1. `ExitWorktree` with `action: "keep"`, then merge from the main checkout, as that
   skill directs.
2. Rebuild the three services from `main`, with only the base compose file:

   ```bash
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml up -d --no-deps --build backend
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml up -d --no-deps --build frontend
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml --profile sim up -d --no-deps --build --force-recreate mock
   docker inspect -f "{{range .Mounts}}{{.Source}} {{end}}" smartparkinglot-mock-1
   ```

   Expected: the mock's mount is `D:\SmartParkingLot\platform\sim`. The restarted mock
   begins on an empty lot. Sessions it left open close within about 3 hours
   (spec §6.4).

3. Drop the harness, then remove the worktree and its branch:

   ```bash
   ALL=1 bash D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b/.superpowers/sdd/2026-09-17-sessions-rfid-2b/harness/dbx.sh drop
   git -C D:/SmartParkingLot worktree remove D:/SmartParkingLot/.claude/worktrees/sessions-rfid-2b
   git -C D:/SmartParkingLot branch -d sessions-rfid-2b
   ```
