# Plan 2c-4: Node Lifecycle and the Session Contract, Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let an admin retire a node, stop stale retained heartbeats from bringing nodes online,
show never-seen nodes honestly, store what a session knew about its card at entry, let zones own
the vehicle class, and let a dashboard slot be placed on the lot plan, with migration 0005.

**Architecture:**
- **Migration 0005** adds `nodes.retired_at`, three `sessions` columns (`card_kind`, `tag_plate`,
  `tag_mismatch`) with a backfill, and `ix_sessions_exit_ts`.
- **Heartbeats.** The MQTT loop passes the broker's retain flag to ingest. `record_health` returns a
  `HealthOutcome`, locks the node row, never lets a replayed heartbeat bring a node online, and
  keeps a retired node unchanged.
- **Retirement.** Admin routes retire and restore a node. `require_node` locks the node `FOR SHARE`
  and refuses a retired one. The gate strip and both lot plans leave retired gates out. The seed
  retires every node `nodes.yaml` does not list.
- **Sessions.** The engine writes the three card columns at entry, the exit compares against
  them, and a plate correction recomputes `tag_mismatch`. `SessionOut.registered_plate` becomes
  `tag_plate`, and `tag_mismatch` is added.
- **Zones and slots.** `ZoneCreate` requires `accepts`. A zone with active slots cannot change
  class. `SlotCreate` and `SlotPatch` take `map_polygon`, checked against the lot's features.
- **Frontend.** Pure helpers in `src/lib/` (node status, review badges, plan position) with node
  tests, used by Devices, the overview, Review, the session drawer and Zones.

**Tech Stack:**
- Python 3.12 (the host venv runs 3.14), FastAPI, SQLAlchemy 2 async with asyncpg, Alembic,
  Pydantic v2, pytest 9 with pytest-asyncio in auto mode, httpx's ASGI transport, aiomqtt.
- PostgreSQL 16 with TimescaleDB, in `check.py`'s throwaway container.
- Next.js 15, React 19, TanStack Query 5, TypeScript 5, Node 24's built-in test runner,
  openapi-typescript for `api.d.ts`.

**Spec:** `docs/superpowers/specs/2026-10-01-node-lifecycle-and-session-contract-2c4-design.md`

## Global Constraints

**Where the plan runs**
- **The worktree.** The plan runs in the git worktree
  `D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4`, on branch `node-lifecycle-2c4`. It
  never runs in the main checkout.
  - Before Task 1 the controller creates it from local `main`:
    ```bash
    git -C D:/SmartParkingLot worktree add D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4 -b node-lifecycle-2c4 main
    ```
  - Then the controller calls `EnterWorktree` with
    `path: D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4`. Creating it with `name` would
    branch from `origin/main`, and this repository has no remote.
- **Every command is literal.** In a worktree session, the shell guard refuses a command whose
  operands are computed at runtime: `$VAR`, `$(...)`, a `PYTHONPATH` with two entries, or
  `docker exec … sh -c`. This plan uses no shell variables, and paths are written out in full.
- **Named commands.** A named command below (`CHECK`, `RUFF`, `REGEN`, `LEFTOVERS`) is text to
  paste with its arguments substituted. Never define one as a shell variable or function.
- **Git.** Every git command is `git -C D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4 …`.
- **Commit trailer.** Every commit message ends with exactly this line, not your own model's name:
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. The commit commands below pass it as
  the last `-m`.
- **Shell.** Run shell steps in Git Bash.
- **The harness directory** is
  `D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4/.superpowers/sdd/2026-10-01-node-lifecycle-and-session-contract-2c4/harness`.
  It is inside the git-ignored SDD workspace and is never committed.
- **One-time setup**, by the controller before Task 1:
  1. `(cd D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4/platform/frontend && npm ci --prefer-offline --no-audit --no-fund)`.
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
  D:/SmartParkingLot/platform/.venv/Scripts/python.exe D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4/platform/check.py <ARGS>
  ```
  The gates are `lint`, `schemas-tests`, `backend-tests`, `contract`, `frontend`, `build` and `db`.
  `--fast` skips `build` and `db`; `--only a,b` runs just those. It ends with a table: one row per
  gate, `pass`, `FAIL` or `skipped`.
- `RUFF <ARGS>` is the venv's ruff:
  ```bash
  D:/SmartParkingLot/platform/.venv/Scripts/python.exe -m ruff <ARGS>
  ```
- `REGEN` regenerates `platform/frontend/src/types/api.d.ts` from the worktree's backend, as CI
  does. Run both lines, in order:
  ```bash
  (cd D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4/platform/backend && PYTHONPATH=D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4/platform/shared/sp_schemas JWT_SECRET=ci-only-secret-value-at-least-32-characters-long POSTGRES_PASSWORD=ci MEDIA_DIR=D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4/.superpowers/sdd/2026-10-01-node-lifecycle-and-session-contract-2c4/harness/media D:/SmartParkingLot/platform/.venv/Scripts/python.exe -B D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4/.superpowers/sdd/2026-10-01-node-lifecycle-and-session-contract-2c4/harness/emit_openapi.py)
  (cd D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4/platform/frontend && node_modules/.bin/openapi-typescript ../backend/openapi.json -o src/types/api.d.ts)
  ```
  `platform/backend/openapi.json` is git-ignored. Afterwards
  `git -C D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4 status --short` lists
  `src/types/api.d.ts` among the changes, and never `openapi.json`.
- `LEFTOVERS` lists throwaway database containers:
  ```bash
  docker ps -a --filter name=spl-check-db- --format "{{.Names}}"
  ```
  Expected, outside a `--keep-db` run: no output at all.

**Running tests.** Unit tests run in `CHECK --only backend-tests` (or `schemas-tests`). Database
tests run in `CHECK --only db`, which runs every `db` test; a single database test cannot be run
alone. The frontend's node tests run in `CHECK --only frontend`, after `tsc`. A failing test's name
and assertion are in the gate's output.

**Exact values from the spec**

Every task's requirements include these. `<id>`, `<n>` and so on are filled in; everything else is
verbatim.

- **Migration:** revision `0005`, file
  `platform/backend/alembic/versions/0005_node_lifecycle_and_session_card.py`. Columns
  `nodes.retired_at` (timestamptz, nullable); `sessions.card_kind` (VARCHAR(32) enum of `guest` /
  `registered`, nullable); `sessions.tag_plate` (VARCHAR(16), nullable); `sessions.tag_mismatch`
  (boolean, not null, server default false). Index `ix_sessions_exit_ts`, a plain btree on
  `sessions.exit_ts`.
- **Backfill:** `card_kind` from `cards.kind` on `card_uid`; `tag_plate` from the tag's vehicle's
  `plate_norm` when `cards.kind = 'registered'`; `tag_mismatch` true exactly when an alert exists
  with `kind = 'tag_vehicle_mismatch'`, `entity = 'session'` and `entity_id = sessions.id::text`.
- **`HealthOutcome`:** `IGNORED` (nothing written), `RECORDED` (written, online state unchanged),
  `CHANGED` (online state changed). `_on_node_health` commits unless `IGNORED`, and refreshes
  availability only on `CHANGED`.
- **Heartbeats:** a replayed (`retained`) message is never written to `node_health` and never moves
  `last_seen`; a replayed `online: true` changes nothing and registers no node; a replayed
  `online: false` takes a known, not-retired, online node offline (slots UNKNOWN, CRITICAL
  `node_offline` alert `Node <id> went offline`). A live heartbeat from a retired node is written to
  history and changes nothing else; the backend logs `heartbeat from retired node` (WARNING) once
  per node per process. A live heartbeat older than the node's `last_seen` is history only.
- **Retire and restore** (`POST /api/v1/nodes/{node_id}/retire`, `…/restore`, admin only):
  - 404 `Node <id> not found`
  - 409 `Node <id> is already retired` / `Node <id> is not retired`
  - 409 `Node <id> is used by <users>. Point them at another node or deactivate them first.`, where
    `<users>` is `zone 1`, `zones 1 and 2` or `zones 1, 2 and 3`, and/or `1 active slot (M1-01)` or
    `10 active slots (M1-01, M1-02, M1-03, …)` (the first three codes, then `…` when there are
    more), the two parts joined by ` and `.
  - Audit actions `node.retire`, `node.restore`, detail `None`.
  - One admin event after the commit: `{"type": "node_health", "data": {"node_id": <id>,
    "online": False, "ts": <iso>}}`.
- **Other node answers:** `POST /api/v1/nodes` on a retired id → 409
  `Node <id> exists and is retired. Restore it instead.`; on an active id → 409
  `Node <id> already exists`. A zone or slot naming a retired node → 422 `Node <id> is retired`.
  `GET /api/v1/nodes` takes `include_retired` (default false) and sorts: active before retired;
  then offline, not seen yet (`last_seen` null), online; then id.
- **The seed's lines:** `nodes: retired <id> (not in nodes.yaml)`;
  `nodes: kept <id> (not in nodes.yaml), used by <users>`; `nodes: <id> left retired by an operator`.
- **Zones:** `ZoneCreate.accepts` is required; `ZonePatch.accepts: null` is a 422. A class change on
  a zone with active slots → 409 `Zone <name> has 1 active slot; deactivate it first` or
  `Zone <name> has <n> active slots; deactivate them first`.
- **Plan position:** `map_polygon` is exactly four `[x, z]` points, finite. A point outside the
  bounding box of the lot's features → 422
  `Point <k> (<x>, <z>) is outside the lot (x <min_x> to <max_x>, z <min_z> to <max_z>)`, every
  number with one decimal, `<k>` counting from 1. With no lot features only the shape is checked.
- **`SessionOut`:** `card_kind` and `tag_mismatch` from the columns; `registered_plate` is renamed
  `tag_plate`, in display form (`format_plate`).
- **Frontend strings:** `not seen yet`, `Show retired (<n>)`, `Hide retired`,
  `Retired <date>`, the Devices summary `<a> offline · <b> not seen yet` (either part alone when the
  other is 0) or `all online`; `Tag registered to <plate> at entry`; the overview's chips hint
  `Not on the plan yet (no map polygon). Set a plan position on the Zones page.`
- **The lock order is node, then zone, then slot.** Every new lock is described in its task.

**New and edited code must pass the gates**
- Python: 100 columns; `from datetime import UTC` and `datetime.now(UTC)`, never `timezone.utc`.
  In the backend, `sp_schemas` sorts as a third-party package with `pytest` and `sqlalchemy`; `app`
  and `scripts` are first-party; relative imports (`from .db_helpers import …`) come last. After
  editing a file's imports, run `RUFF check --no-cache --fix <FILE>`, then `CHECK --only lint`.
- TypeScript: `tsc --noEmit` is clean. A module under `src/lib/` that a node test imports may use
  only type-only imports (`import type …`), because Node strips types but does not resolve `@/`.

**Test counts at the base** (`main` at `b8cf7d0`): `schemas-tests` 105 passed; `backend-tests` 539
passed, 45 skipped; `db` 45 passed; the frontend's node tests 24. Each task says how many tests it
adds. Where the base has moved, the difference is what matters.

---

## Spec clarifications committed with this plan

These were made while writing this plan and are recorded in spec §15:
- **Six race tests, one per lock (§8, §10).** Cases 11 to 16: a heartbeat against a retire; the
  offline sweep against a heartbeat; a zone patch naming a node being retired; a retire against a
  zone patch naming its node; a slot created in a zone being re-classed; a class change against a
  slot being created. The mutation check (§11) removes each lock in turn, so each needs its own
  race test.
- **The Zones page has no zone forms today (§6).** Task 9 adds a Zone card: the active zone's class
  select, and a New zone form (name and class).
- **The plan-position block edits the selected slot (§7).** A new slot is still created with its
  camera polygon first, then placed.
- **The node list order is the API's (§2.1, §4).** The Devices page always fetches
  `include_retired=true` and hides retired rows behind its toggle, so the toggle can show the count.
- **Wording.** The in-use 409 always ends `Point them at another node or deactivate them first.`;
  the zone class 409 has a singular and a plural form; the plan-position 422 prints one decimal.
- **`ZonePatch` refuses `"accepts": null`** with a 422, since `zones.accepts` is not null.
- **`require_node` keeps its name** and gains the `FOR SHARE` lock and the retired check.
  `create_slot` and `patch_zone` check the node before they lock the zone.
- **`MessageHandler` is a Protocol** with a keyword-only `retained`, and `MqttService._dispatch`
  hands over one message, so the flag is unit-tested without a broker.
- **A replayed offline message for an unknown, retired or already offline node is `IGNORED`.**
- **0005's backfill is tested by a db scenario,** `migration_0005`, as 0004's is.

**Order of work.** The migration comes first (Task 1), since every later task reads its columns.
The heartbeat rules (Task 2) come before the retire routes (Task 3), so the retire tests meet the
new `record_health`. The frontend (Tasks 7 to 9) comes after every contract change, so `api.d.ts`
is final when the pages change.

---

## File Structure

| File | Responsibility | Task |
|---|---|---|
| `platform/backend/alembic/versions/0005_node_lifecycle_and_session_card.py` | The migration and its backfill | 1 (create) |
| `platform/backend/app/models/core.py` | `Node.retired_at`; the session card columns; the `exit_ts` index | 1 |
| `platform/backend/tests/test_migration_matches_models.py` | Reads 0005's `add_column` calls | 1 |
| `platform/backend/tests/db_scenarios/migration_0005.py` | The backfill against PostgreSQL | 1 (create) |
| `platform/backend/tests/test_db_scenarios.py` | `migration_0005` walks its own revisions | 1 |
| `platform/backend/app/services/health.py` | `HealthOutcome`; the heartbeat rules; the sweep's lock | 2 |
| `platform/backend/app/services/ingestor.py` | `handle`'s `retained`; `_on_node_health`'s commit | 2 |
| `platform/backend/app/core/mqtt.py` | `MessageHandler`; `_dispatch` | 2 |
| `platform/backend/tests/test_health_ingest.py` | The outcome; the replayed and ignored paths | 2 |
| `platform/backend/tests/test_mqtt_dispatch.py` | The retain flag reaches the handler | 2 (create) |
| `platform/backend/tests/db_helpers.py` | `add_node`, `node_row` (2); `add_zone`, `add_slot` (3) | 2, 3 |
| `platform/backend/tests/test_db_health.py` | The heartbeat rules against PostgreSQL | 2 (create) |
| `platform/backend/tests/test_db_races.py` | Race cases 11 and 12 (2), 13 and 14 (3), 15 and 16 (6) | 2, 3, 6 |
| `platform/backend/app/services/node_lifecycle.py` | Words for a node's users; the list order; the queries; the event | 3 (create) |
| `platform/shared/sp_schemas/sp_schemas/api.py` | `NodeOut` (3); `SessionOut` (5); zones and slots (6) | 3, 5, 6 |
| `platform/backend/app/api/v1/nodes.py` | Retire, restore, the list, create | 3 |
| `platform/backend/app/api/deps.py` | `require_node`'s lock and retired check | 3 |
| `platform/backend/app/api/v1/slots.py` | Reactivation (3); the zone lock, the class, `map_polygon` (6) | 3, 6 |
| `platform/backend/app/api/v1/gates.py` | Retired gates left out | 3 |
| `platform/backend/app/services/lot_plan.py` | Retired gates left out (3); the feature box (6) | 3, 6 |
| `platform/backend/tests/test_node_lifecycle.py` | The words and the order | 3 (create) |
| `platform/backend/tests/test_db_nodes_api.py` | The node routes against PostgreSQL | 3 (create) |
| `platform/frontend/src/types/api.d.ts` | Regenerated | 3, 5, 6 |
| `platform/backend/scripts/seed.py` | The roster rule (4); the stays' card columns (5) | 4, 5 |
| `platform/backend/tests/test_db_seed.py` | The roster rule | 4 |
| `platform/backend/app/services/session_engine.py` | The snapshot at entry; the exit and the events read it | 5 |
| `platform/backend/app/api/v1/sessions.py` | `session_rows`; the correction recomputes `tag_mismatch` | 5 |
| `platform/backend/tests/test_db_engine.py` | The snapshot and the exit | 5 |
| `platform/backend/tests/test_db_sessions_api.py` | The correction | 5 |
| `platform/backend/tests/db_scenarios/sessions.py` | `tag_plate` | 5 |
| `platform/backend/tests/db_scenarios/seed.py` | The stays' card columns | 5 |
| `platform/backend/tests/test_public_minimisation.py` | `tag_plate`, `tag_mismatch` are forbidden | 5 |
| `platform/backend/app/api/v1/zones.py` | The class, its lock and its 409 | 6 |
| `platform/shared/sp_schemas/tests/test_api_models.py` | The zone class; the plan position | 6 |
| `platform/backend/tests/test_slot_create.py` | `new_slot_fields` always takes the zone's class | 6 |
| `platform/backend/tests/test_lot_plan.py` | `feature_box`, `first_point_outside` | 6 |
| `platform/backend/tests/test_db_api_errors.py` | Zones are created with a class | 6 |
| `platform/backend/tests/test_db_zones_api.py` | Zone classes and plan positions against PostgreSQL | 6 (create) |
| `platform/frontend/src/lib/node-status.ts` | A node's four states; the Devices summary | 7 (create) |
| `platform/frontend/tests/node-status.test.ts` | Its tests | 7 (create) |
| `platform/frontend/src/lib/types.ts` | `Node.retired_at` (7); the session fields (8); `Zone.accepts` (9) | 7, 8, 9 |
| `platform/frontend/src/app/admin/devices/page.tsx` | States, the summary, retire and restore | 7 |
| `platform/frontend/src/app/admin/page.tsx` | Node dots (7); the chips hint (9) | 7, 9 |
| `platform/frontend/src/lib/review-badges.ts` | Which mismatch badges Review shows | 8 (create) |
| `platform/frontend/tests/review-badges.test.ts` | Its tests | 8 (create) |
| `platform/frontend/src/app/admin/review/page.tsx` | Reads the stored verdict and `tag_plate` | 8 |
| `platform/frontend/src/components/session-sheet.tsx` | `Tag registered to X at entry` | 8 |
| `platform/frontend/src/lib/plan-position.ts` | The plan-position form and its preview | 9 (create) |
| `platform/frontend/tests/plan-position.test.ts` | Its tests | 9 (create) |
| `platform/frontend/src/app/admin/zones/page.tsx` | The Zone card; the Plan position card | 9 |
| Five follow-ups docs under `docs/superpowers/plans/` | What 2c-4 resolves | 10 |

---

## Harness

The controller saves this file in the harness directory. It is never committed.

**`emit_openapi.py`** writes `openapi.json` exactly as CI does, for `REGEN`. It must run from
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

---
### Task 1: Migration 0005 and the models

Spec §2.1 (the column), §5.1 (the columns), §5.4 (the backfill) and §9.1.

**Files:**
- Create: `platform/backend/alembic/versions/0005_node_lifecycle_and_session_card.py`
- Modify: `platform/backend/app/models/core.py` (`Node`, `ParkingSession`)
- Modify: `platform/backend/tests/test_migration_matches_models.py`
- Create: `platform/backend/tests/db_scenarios/migration_0005.py`
- Modify: `platform/backend/tests/test_db_scenarios.py` (`UNMIGRATED`)

**Interfaces:**
- Consumes: migration `0004` (`down_revision`).
- Produces:
  - `Node.retired_at: datetime | None`
  - `ParkingSession.card_kind: CardKind | None`, `ParkingSession.tag_plate: str | None` (normalised,
    like `plate_in`), `ParkingSession.tag_mismatch: bool` (default False)
  - `ParkingSession.exit_ts` is indexed (`ix_sessions_exit_ts`)

- [ ] **Step 1: Make the migration test read 0005**

In `platform/backend/tests/test_migration_matches_models.py`:

1. Below `LATER_CREATE_TABLE_MIGRATIONS = [MIGRATIONS_DIR / "0003_lot_features.py"]`, add:

   ```python

   #: Migrations after 0002 that add columns with a plain op.add_column() (plan 2c-4).
   LATER_ADD_COLUMN_MIGRATIONS = [MIGRATIONS_DIR / "0005_node_lifecycle_and_session_card.py"]
   ```

2. Directly after the function `_columns_created_by_create_table` (after its `return created`), add:

   ```python


   def _columns_added_by_add_column(path: Path) -> dict[str, set[str]]:
       """{table: columns} for every op.add_column("<table>", sa.Column("<name>", ...))
       in a migration's upgrade(), parsed like create_table above."""
       tree = ast.parse(path.read_text(encoding="utf-8"))
       upgrade = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "upgrade")
       added: dict[str, set[str]] = {}
       for node in ast.walk(upgrade):
           if (
               isinstance(node, ast.Call)
               and isinstance(node.func, ast.Attribute)
               and node.func.attr == "add_column"
           ):
               column = node.args[1]
               added.setdefault(node.args[0].value, set()).add(column.args[0].value)
       return added


   def _columns_added_after_0002() -> dict[str, set[str]]:
       """Every column the migrations after 0002 add with op.add_column, by table."""
       added: dict[str, set[str]] = {}
       for path in LATER_ADD_COLUMN_MIGRATIONS:
           for table, columns in _columns_added_by_add_column(path).items():
               added.setdefault(table, set()).update(columns)
       return added
   ```

3. In `test_every_model_column_is_in_migration_0001_or_0002`, replace the line

   ```python
       expected = PRE_EXISTING_COLUMNS_BY_TABLE[table] | added_by_0002.get(table, set())
   ```

   with:

   ```python
       # Plan 2c-4: a later migration's add_column calls count too - 0005 adds
       # the session's card columns.
       expected = (
           PRE_EXISTING_COLUMNS_BY_TABLE[table]
           | added_by_0002.get(table, set())
           | _columns_added_after_0002().get(table, set())
       )
   ```

4. In `_all_created_columns`, below the line
   `    sources += [_columns_created_by_create_table(path) for path in LATER_CREATE_TABLE_MIGRATIONS]`,
   add:

   ```python
       sources += [_columns_added_by_add_column(path) for path in LATER_ADD_COLUMN_MIGRATIONS]
   ```

5. At the end of the file, add:

   ```python


   def test_migration_0005_adds_exactly_the_2c4_columns():
       """Spec 2026-10-01 section 9.1: one node column, three session columns."""
       assert _columns_added_after_0002() == {
           "nodes": {"retired_at"},
           "sessions": {"card_kind", "tag_plate", "tag_mismatch"},
       }
   ```

- [ ] **Step 2: Write the backfill scenario**

Create `platform/backend/tests/db_scenarios/migration_0005.py`:

```python
"""Migration 0005 against a real PostgreSQL - spec 2026-10-01 sections 5.4 and 9.1.

Run by tests/test_db_scenarios.py (platform/check.py --only db) on its own
EMPTY throwaway database (no upgrade): it walks the revisions itself. Never
run it against `spl`. Not collected by pytest: the file name has no test_
prefix.
"""

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from app.config import settings

alembic_cfg = Config("alembic.ini")
engine = create_engine(settings.sync_database_url)


def rows(sql: str) -> list:
    with engine.connect() as db:
        return db.execute(text(sql)).all()


def scalar(sql: str):
    return rows(sql)[0][0]


def schema_objects() -> tuple[int, int]:
    """(how many of the four new columns exist, how many ix_sessions_exit_ts)"""
    columns = scalar(
        "SELECT count(*) FROM information_schema.columns WHERE "
        "(table_name = 'nodes' AND column_name = 'retired_at') OR "
        "(table_name = 'sessions' "
        "AND column_name IN ('card_kind', 'tag_plate', 'tag_mismatch'))"
    )
    index = scalar("SELECT count(*) FROM pg_indexes WHERE indexname = 'ix_sessions_exit_ts'")
    return columns, index


command.upgrade(alembic_cfg, "0004")
with engine.begin() as db:
    db.execute(text(
        "INSERT INTO vehicles (plate_norm, first_seen, last_seen) "
        "VALUES ('59F123456', now(), now())"
    ))
    vehicle = db.execute(text("SELECT id FROM vehicles WHERE plate_norm = '59F123456'")).scalar()
    db.execute(text(
        "INSERT INTO cards (uid, kind, vehicle_id, issued_at) VALUES "
        f"('REG0001', 'registered', {vehicle}, now()), ('GUEST-1', 'guest', NULL, now())"
    ))
    # Each session's plate_in tells its case apart.
    db.execute(text(
        "INSERT INTO sessions (card_uid, plate_in, status, created_at) VALUES "
        "('REG0001', '59F123456', 'closed', now()), "
        "('REG0001', '59F199999', 'closed', now()), "
        "('REG0001', '59F199998', 'closed', now()), "
        "('GUEST-1', '51K12345', 'closed', now()), "
        "(NULL, '51K54321', 'abandoned', now())"
    ))
    # The engine flagged the second session; the third differs from the tag's
    # plate as strictly as the second, but the engine let it through.
    flagged = db.execute(text("SELECT id FROM sessions WHERE plate_in = '59F199999'")).scalar()
    db.execute(text(
        "INSERT INTO alerts (ts, severity, kind, entity, entity_id, message) VALUES "
        f"(now(), 'warning', 'tag_vehicle_mismatch', 'session', '{flagged}', 'flagged')"
    ))

command.upgrade(alembic_cfg, "0005")
backfilled = [
    tuple(row)
    for row in rows("SELECT plate_in, card_kind, tag_plate, tag_mismatch FROM sessions ORDER BY id")
]
assert backfilled == [
    ("59F123456", "registered", "59F123456", False),
    ("59F199999", "registered", "59F123456", True),
    ("59F199998", "registered", "59F123456", False),
    ("51K12345", "guest", None, False),
    ("51K54321", None, None, False),
], backfilled
assert schema_objects() == (4, 1), schema_objects()

command.downgrade(alembic_cfg, "0004")
assert schema_objects() == (0, 0), schema_objects()
command.upgrade(alembic_cfg, "head")
assert schema_objects() == (4, 1), schema_objects()

print("MIGRATION 0005 OK")
```

In `platform/backend/tests/test_db_scenarios.py`, replace

```python
#: It walks the revisions itself, so it gets an empty database.
UNMIGRATED = {"migration_0004"}
```

with:

```python
#: They walk the revisions themselves, so they get an empty database.
UNMIGRATED = {"migration_0004", "migration_0005"}
```

- [ ] **Step 3: Run the tests to see them fail**

Run: `CHECK --only backend-tests,db`
Expected: both FAIL. `backend-tests`: the tests that read 0005 fail with `FileNotFoundError` naming
`0005_node_lifecycle_and_session_card.py`. `db`: `test_scenario[migration_0005]` fails, because
`alembic upgrade 0005` finds no such revision.

- [ ] **Step 4: Write the migration**

Create `platform/backend/alembic/versions/0005_node_lifecycle_and_session_card.py`:

```python
"""Node retirement, what a session remembers about its card, and the exit_ts index.

Spec: docs/superpowers/specs/2026-10-01-node-lifecycle-and-session-contract-2c4-design.md
sections 2.1, 5.4 and 9.1

- nodes.retired_at: set when an admin retires a node.
- sessions.card_kind, tag_plate and tag_mismatch: written at entry from now on.
  Existing rows are backfilled from today's join, and tag_mismatch from the
  engine's own tag_vehicle_mismatch alerts, which are never expired - so the
  backfill replays what the engine decided, not a strict plate compare. A
  closed session from before this migration gets its tag's registration as of
  now, which is what the API showed for it until now.
- ix_sessions_exit_ts: the revenue and time-bucket stats range on exit_ts.

No inspector guards: 0001 is frozen, so no database has these columns before
this migration runs.

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

CARD_KIND = sa.Enum("guest", "registered", name="cardkind", native_enum=False, length=32)


def upgrade() -> None:
    op.add_column("nodes", sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("sessions", sa.Column("card_kind", CARD_KIND, nullable=True))
    op.add_column("sessions", sa.Column("tag_plate", sa.String(16), nullable=True))
    op.add_column(
        "sessions",
        sa.Column("tag_mismatch", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.execute(
        "UPDATE sessions s SET card_kind = c.kind FROM cards c WHERE c.uid = s.card_uid"
    )
    op.execute(
        "UPDATE sessions s SET tag_plate = v.plate_norm "
        "FROM cards c JOIN vehicles v ON v.id = c.vehicle_id "
        "WHERE c.uid = s.card_uid AND c.kind = 'registered'"
    )
    op.execute(
        "UPDATE sessions s SET tag_mismatch = TRUE WHERE EXISTS ("
        "SELECT 1 FROM alerts a WHERE a.kind = 'tag_vehicle_mismatch' "
        "AND a.entity = 'session' AND a.entity_id = s.id::text)"
    )
    op.create_index("ix_sessions_exit_ts", "sessions", ["exit_ts"])


def downgrade() -> None:
    op.drop_index("ix_sessions_exit_ts", table_name="sessions")
    op.drop_column("sessions", "tag_mismatch")
    op.drop_column("sessions", "tag_plate")
    op.drop_column("sessions", "card_kind")
    op.drop_column("nodes", "retired_at")
```

- [ ] **Step 5: Declare the columns on the models**

In `platform/backend/app/models/core.py`:

1. In `class Node`, directly below the `online: bool = Field(...)` field, add:

   ```python
       #: Set when an admin retires the node (spec 2026-10-01 section 2). A
       #: retired node keeps its row and its history, and leaves the device list,
       #: the offline counts and the offline sweep.
       retired_at: datetime | None = Field(default=None, sa_column=sa.Column(TZDateTime))
   ```

2. In `class ParkingSession`, replace

   ```python
       exit_ts: datetime | None = Field(default=None, sa_column=sa.Column(TZDateTime))
   ```

   with:

   ```python
       #: Indexed: the revenue and time-bucket stats range on it (spec 2026-10-01
       #: section 9.1).
       exit_ts: datetime | None = Field(default=None, sa_column=sa.Column(TZDateTime, index=True))
   ```

3. In `class ParkingSession`, directly below the `mismatch_flag: bool = Field(...)` field, add:

   ```python
       #: What the session remembers about its card, written when the card is
       #: read at entry (spec 2026-10-01 section 5.1): the card's kind, a
       #: registered tag's plate (normalised, like plate_in), and whether that
       #: plate failed plates_match against plate_in. mismatch_flag stays the
       #: review flag; tag_mismatch is the fact.
       card_kind: CardKind | None = Field(
           default=None, sa_column=sa.Column(enum_column(CardKind))
       )
       tag_plate: str | None = Field(default=None, sa_column=sa.Column(sa.String(16)))
       tag_mismatch: bool = Field(
           default=False,
           sa_column=sa.Column(sa.Boolean, nullable=False, server_default=sa.false()),
       )
   ```

`CardKind` is already imported in `core.py`.

- [ ] **Step 6: Run the tests**

Run: `CHECK --only lint,backend-tests,db`
Expected: all three pass. `backend-tests`: one test more than the base passes
(`test_migration_0005_adds_exactly_the_2c4_columns`). `db`: one more passes than the base
(`test_scenario[migration_0005]`): 46.

- [ ] **Step 7: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4 add platform/backend/alembic/versions/0005_node_lifecycle_and_session_card.py platform/backend/app/models/core.py platform/backend/tests/test_migration_matches_models.py platform/backend/tests/db_scenarios/migration_0005.py platform/backend/tests/test_db_scenarios.py
git -C D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4 commit -m "feat: migration 0005, node retirement and the session's card columns" -m "Spec 2026-10-01 sections 5.4 and 9.1. nodes.retired_at; sessions.card_kind, tag_plate and tag_mismatch, backfilled from the card join and from the engine's own tag_vehicle_mismatch alerts; and ix_sessions_exit_ts. The migration-vs-models test now reads a later migration's add_column calls." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 2: The heartbeat rules

Spec §3, §8 (`record_health` and the sweep) and §10 (race cases 11 and 12).

**Files:**
- Modify: `platform/backend/app/services/health.py`
- Modify: `platform/backend/app/services/ingestor.py` (`handle`, `_on_node_health`)
- Modify: `platform/backend/app/core/mqtt.py` (`MessageHandler`, `_dispatch`)
- Modify: `platform/backend/tests/test_health_ingest.py`
- Create: `platform/backend/tests/test_mqtt_dispatch.py`
- Modify: `platform/backend/tests/db_helpers.py` (`add_node`, `node_row`)
- Create: `platform/backend/tests/test_db_health.py`
- Modify: `platform/backend/tests/test_db_races.py` (cases 11 and 12)

**Interfaces:**
- Consumes: `Node.retired_at` (Task 1).
- Produces:
  - `app.services.health.HealthOutcome` (StrEnum: `IGNORED`, `RECORDED`, `CHANGED`)
  - `record_health(session, node_id: str, health: NodeHealth, *, retained: bool = False) -> HealthOutcome`
  - `app.services.health._warned_retired: set[str]` (tests reset it)
  - `app.services.ingestor.handle(topic: str, payload: bytes, *, retained: bool = False)`
  - `app.core.mqtt.MessageHandler` (a Protocol) and `MqttService._dispatch(message)`
  - `tests/db_helpers.py`: `add_node(node_id, kind=NodeKind.ZONE, **fields)`,
    `node_row(node_id) -> Node | None`
  - `tests/test_db_races.py`: `locked_node(holder, node_id) -> Node`, which Task 3 uses

- [ ] **Step 1: The database helpers**

In `platform/backend/tests/db_helpers.py`, add at the end of the file:

```python


async def add_node(node_id: str, kind: NodeKind = NodeKind.ZONE, **fields) -> None:
    """A node row, labelled with its id; `fields` sets any other column."""
    async with WorkerSessionLocal() as db:
        db.add(Node(id=node_id, kind=kind, label=node_id, **fields))
        await db.commit()


async def node_row(node_id: str) -> Node | None:
    async with WorkerSessionLocal() as db:
        return await db.get(Node, node_id)
```

`Node`, `NodeKind` and `WorkerSessionLocal` are already imported there.

- [ ] **Step 2: Write the failing unit tests**

In `platform/backend/tests/test_health_ingest.py`:

1. Replace the line

   ```python
   from app.services.health import node_health_insert, record_health
   ```

   with:

   ```python
   from app.services import health as health_service
   from app.services import ingestor
   from app.services.health import HealthOutcome, node_health_insert, record_health
   ```

2. In `test_a_replayed_heartbeat_changes_nothing`, replace
   `    assert asyncio.run(scenario()) is False` with
   `    assert asyncio.run(scenario()) is HealthOutcome.IGNORED`.

3. Add at the end of the file:

   ```python


   class _NoDatabaseSession:
       """A replayed online heartbeat must be dropped before any SQL at all: no
       history row and no node read (spec 2026-10-01 section 3.1)."""

       async def execute(self, statement):
           raise AssertionError("a replayed online heartbeat reached the database")

       async def get(self, *args, **kwargs):
           raise AssertionError("a replayed online heartbeat read the node")


   def test_a_replayed_online_heartbeat_touches_nothing():
       async def scenario():
           return await record_health(
               _NoDatabaseSession(), "zone-m-1", NodeHealth(online=True), retained=True
           )

       assert asyncio.run(scenario()) is HealthOutcome.IGNORED


   class _NoCommitSession:
       async def commit(self):
           raise AssertionError("_on_node_health committed a message that wrote nothing")


   def test_an_ignored_message_is_not_committed(monkeypatch):
       """2a follow-ups section 4: nothing written, nothing to commit."""
       seen = {}

       async def ignored(session, node_id, health, *, retained=False):
           seen.update(node_id=node_id, retained=retained)
           return HealthOutcome.IGNORED

       monkeypatch.setattr(health_service, "record_health", ignored)
       asyncio.run(
           ingestor._on_node_health(
               _NoCommitSession(), "zone-m-1", b'{"online": true}', retained=True
           )
       )
       assert seen == {"node_id": "zone-m-1", "retained": True}


   def test_handle_passes_the_retain_flag_to_node_health(monkeypatch):
       calls = []

       async def on_node_health(session, node_id, payload, *, retained=False):
           calls.append((node_id, payload, retained))

       class _Session:
           async def __aenter__(self):
               return self

           async def __aexit__(self, *exc):
               return False

       monkeypatch.setattr(ingestor, "_on_node_health", on_node_health)
       monkeypatch.setattr(ingestor, "WorkerSessionLocal", _Session)
       asyncio.run(ingestor.handle("spl/v1/node/zone-m-1/health", b"{}", retained=True))
       asyncio.run(ingestor.handle("spl/v1/node/zone-m-1/health", b"{}"))
       assert calls == [("zone-m-1", b"{}", True), ("zone-m-1", b"{}", False)]
   ```

Create `platform/backend/tests/test_mqtt_dispatch.py`:

```python
"""The MQTT loop hands each message's retain flag to the handler - spec
2026-10-01 section 3.1. Under MQTT 3.1.1 the broker sets it only on a retained
message replayed to a new subscription, so it is how ingest tells a message
from before this connection apart. No broker: _dispatch takes one message."""

import asyncio
from types import SimpleNamespace as Message

from app.core.mqtt import MqttService

TOPIC = "spl/v1/node/zone-m-1/health"


def test_the_retain_flag_reaches_the_handler():
    seen = []

    async def handler(topic, payload, *, retained):
        seen.append((topic, payload, retained))

    service = MqttService()
    service.configure(("spl/v1/#",), handler)
    asyncio.run(service._dispatch(Message(topic=TOPIC, payload=b"{}", retain=True)))
    asyncio.run(service._dispatch(Message(topic=TOPIC, payload=b"{}", retain=False)))
    assert seen == [(TOPIC, b"{}", True), (TOPIC, b"{}", False)]


def test_a_handler_error_never_escapes_the_loop():
    async def handler(topic, payload, *, retained):
        raise RuntimeError("a malformed payload")

    service = MqttService()
    service.configure(("spl/v1/#",), handler)
    asyncio.run(service._dispatch(Message(topic=TOPIC, payload=b"{}", retain=False)))
```

- [ ] **Step 3: Write the failing database tests**

Create `platform/backend/tests/test_db_health.py`:

```python
"""Heartbeats and LWTs against PostgreSQL - spec 2026-10-01 section 3.

In-process on spl_pytest (tests/conftest.py). The events fixture records the
admin events instead of sending them."""

from datetime import UTC, datetime, timedelta

import pytest
from sp_schemas import AlertKind, NodeKind
from sp_schemas.mqtt import NodeHealth
from sqlalchemy import func, select

from app.db import WorkerSessionLocal
from app.models import Alert, NodeHealthRow
from app.services import health
from app.services.health import HealthOutcome

from .db_helpers import add_node, data, node_row

pytestmark = pytest.mark.db


class _Log:
    """Stands in for health.log, keeping only the warnings."""

    def __init__(self) -> None:
        self.warnings: list[str] = []

    def warning(self, message, *args, **kwargs) -> None:
        self.warnings.append(message)

    def info(self, *args, **kwargs) -> None:
        pass

    def debug(self, *args, **kwargs) -> None:
        pass


@pytest.fixture
def log(monkeypatch) -> _Log:
    """A fresh record of warnings, and no retired node already warned about."""
    recorder = _Log()
    monkeypatch.setattr(health, "log", recorder)
    monkeypatch.setattr(health, "_warned_retired", set())
    return recorder


def ago(minutes: float) -> datetime:
    return datetime.now(UTC) - timedelta(minutes=minutes)


async def beat(node_id: str, message: NodeHealth, *, retained: bool = False) -> HealthOutcome:
    async with WorkerSessionLocal() as db:
        outcome = await health.record_health(db, node_id, message, retained=retained)
        await db.commit()
        return outcome


async def history(node_id: str) -> int:
    async with WorkerSessionLocal() as db:
        query = select(func.count()).select_from(NodeHealthRow).where(
            NodeHealthRow.node_id == node_id
        )
        return (await db.execute(query)).scalar_one()


async def offline_alerts() -> int:
    async with WorkerSessionLocal() as db:
        query = select(func.count()).select_from(Alert).where(
            Alert.kind == AlertKind.NODE_OFFLINE
        )
        return (await db.execute(query)).scalar_one()


async def test_a_replayed_online_heartbeat_brings_no_node_online(fresh_db, events, log):
    """M5 (2a follow-ups section 2): after seed --reset or the 30-day retention
    the replayed heartbeat's row is gone, so the idempotent insert no longer
    catches it. The retain flag does."""
    seen = ago(60)
    await add_node("zone-m-1", online=False, last_seen=seen)
    outcome = await beat("zone-m-1", NodeHealth(online=True, ts=ago(1)), retained=True)
    node = await node_row("zone-m-1")
    assert outcome is HealthOutcome.IGNORED
    assert (node.online, node.last_seen) == (False, seen)
    assert await history("zone-m-1") == 0
    assert events == []


async def test_a_replayed_message_never_registers_a_node(fresh_db, events, log):
    for message in (NodeHealth(online=True, ts=ago(1)), NodeHealth(online=False)):
        assert await beat("zone-x-9", message, retained=True) is HealthOutcome.IGNORED
    assert await node_row("zone-x-9") is None


async def test_a_replayed_lwt_takes_an_online_node_offline(fresh_db, events, log):
    """An LWT the backend missed while it was down still counts, without
    moving last_seen or writing history."""
    seen = ago(0.2)
    await add_node("zone-m-1", online=True, last_seen=seen)
    outcome = await beat("zone-m-1", NodeHealth(online=False), retained=True)
    node = await node_row("zone-m-1")
    assert outcome is HealthOutcome.CHANGED
    assert (node.online, node.last_seen) == (False, seen)
    assert await history("zone-m-1") == 0
    assert await offline_alerts() == 1
    assert [event["online"] for event in data(events, "node_health")] == [False]


async def test_a_live_heartbeat_from_a_retired_node_is_history_only(fresh_db, events, log):
    seen = ago(60)
    await add_node(
        "zone-m-1", online=False, last_seen=seen, retired_at=ago(30), fw_version="1.0"
    )
    first = await beat("zone-m-1", NodeHealth(online=True, ts=ago(2), fw_version="2.0"))
    second = await beat("zone-m-1", NodeHealth(online=True, ts=ago(1), fw_version="2.0"))
    node = await node_row("zone-m-1")
    assert (first, second) == (HealthOutcome.RECORDED, HealthOutcome.RECORDED)
    assert (node.online, node.last_seen, node.fw_version) == (False, seen, "1.0")
    assert await history("zone-m-1") == 2
    assert log.warnings == ["heartbeat from retired node"]
    assert events == []


async def test_an_older_live_heartbeat_leaves_the_node_alone(fresh_db, events, log):
    seen = ago(0.1)
    await add_node("zone-m-1", online=True, last_seen=seen)
    outcome = await beat("zone-m-1", NodeHealth(online=False, ts=ago(5)))
    node = await node_row("zone-m-1")
    assert outcome is HealthOutcome.RECORDED
    assert (node.online, node.last_seen) == (True, seen)
    assert await history("zone-m-1") == 1
    assert await offline_alerts() == 0


async def test_a_live_heartbeat_registers_an_unknown_node(fresh_db, events, log):
    outcome = await beat("sonar-x9", NodeHealth(online=True, ts=ago(0.1)))
    node = await node_row("sonar-x9")
    assert outcome is HealthOutcome.CHANGED
    assert (node.kind, node.online) == (NodeKind.SONAR, True)


async def test_the_sweep_skips_a_retired_node(fresh_db, events, log):
    await add_node("zone-m-1", online=True, last_seen=ago(60), retired_at=ago(1))
    async with WorkerSessionLocal() as db:
        assert await health.sweep_offline(db) == 0
    assert (await node_row("zone-m-1")).online is True
    assert await offline_alerts() == 0
```

In `platform/backend/tests/test_db_races.py`:

1. Add these imports: `from sp_schemas.mqtt import NodeHealth`; `Node` to the
   `from app.models import …` line; `health` to the `from app.services import …` line; and
   `add_node` and `node_row` to the `from .db_helpers import (…)` list. Then run
   `RUFF check --no-cache --fix D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4/platform/backend/tests/test_db_races.py`
   to sort them.

2. Below the function `minutes_ago`, add:

   ```python


   async def locked_node(holder: AsyncSession, node_id: str) -> Node:
       """The node row, locked by the holder (spec 2026-10-01 section 8)."""
       query = select(Node).where(Node.id == node_id).with_for_update()
       return (await holder.execute(query)).scalars().one()
   ```

3. Add at the end of the file:

   ```python


   # --- 11: a heartbeat against a retire -----------------------------------------


   async def test_a_heartbeat_waits_for_a_retire_and_leaves_the_node_retired(fresh_db, events):
       """record_health locks the node row before it writes. A retire committing
       meanwhile is then seen, and the heartbeat is history only, where it used to
       write online = true onto the node just retired (spec 2026-10-01 section 8)."""
       await add_node("zone-m-1", online=False, last_seen=minutes_ago(10))
       async with WorkerSessionLocal() as holder:
           node = await locked_node(holder, "zone-m-1")
           node.retired_at = datetime.now(UTC)
           await holder.flush()
           holder_pid = await backend_pid(holder)
           async with WorkerSessionLocal() as db:
               message = NodeHealth(online=True, ts=datetime.now(UTC))
               beat = asyncio.create_task(health.record_health(db, "zone-m-1", message))
               await wait_until_blocked_by(holder_pid)
               await holder.commit()
               outcome = await beat
               await db.commit()

       assert outcome is health.HealthOutcome.RECORDED
       node = await node_row("zone-m-1")
       assert node.retired_at is not None
       assert node.online is False


   # --- 12: the offline sweep against a heartbeat --------------------------------


   async def test_the_offline_sweep_leaves_a_node_a_heartbeat_just_refreshed(fresh_db, events):
       """The sweep selects its stale nodes FOR UPDATE, so Postgres checks the
       condition again on a row a heartbeat has just changed. The node stays
       online, with no CRITICAL alert, where the sweep used to overwrite it."""
       await add_node("zone-m-1", online=True, last_seen=minutes_ago(10))
       async with WorkerSessionLocal() as holder:
           node = await locked_node(holder, "zone-m-1")
           node.last_seen = datetime.now(UTC)
           await holder.flush()
           holder_pid = await backend_pid(holder)
           async with WorkerSessionLocal() as db:
               sweep = asyncio.create_task(health.sweep_offline(db))
               await wait_until_blocked_by(holder_pid)
               await holder.commit()
               swept = await sweep

       assert swept == 0
       assert (await node_row("zone-m-1")).online is True
       assert await alert_count() == 0
   ```

- [ ] **Step 4: Run the tests to see them fail**

Run: `CHECK --only backend-tests,db`
Expected: both FAIL.
- `backend-tests`: `test_health_ingest.py` fails to import `HealthOutcome`, and
  `test_mqtt_dispatch.py` fails with `AttributeError` on `_dispatch`.
- `db`: `test_db_health.py` fails to import `HealthOutcome`, and so do the race tests' module and
  its cases.

- [ ] **Step 5: The outcome and the heartbeat rules**

In `platform/backend/app/services/health.py`:

1. Add `from enum import StrEnum` below `from datetime import UTC, datetime, timedelta`.

2. Below the line `log = logging.getLogger(__name__)`, add:

   ```python

   #: The retired nodes a live heartbeat has already been logged for in this
   #: process (spec 2026-10-01 section 3.2): one warning per node, not one per
   #: heartbeat.
   _warned_retired: set[str] = set()


   class HealthOutcome(StrEnum):
       """What record_health did with one message - spec 2026-10-01 section 3.3."""

       #: Nothing was written: a replay of a stored row, or a replayed message
       #: that changes nothing.
       IGNORED = "ignored"
       #: Written, and the node's online state did not change.
       RECORDED = "recorded"
       #: The node went online or offline.
       CHANGED = "changed"
   ```

3. Replace the whole function `record_health`, from `async def record_health(` to its last line
   `    return changed`, with:

   ```python
   async def record_health(
       session: AsyncSession, node_id: str, health: NodeHealth, *, retained: bool = False
   ) -> HealthOutcome:
       """Apply a heartbeat or an LWT - spec 2026-10-01 section 3.

       `retained` is the broker's retain flag. Under MQTT 3.1.1 it is set only on a
       retained message replayed to a new subscription, so it marks a message from
       before this backend connected (section 3.1), handled by _apply_replayed.

       A live message is inserted first, idempotently. When its (ts, node_id) row
       is already stored, nothing else happens - before any node is registered or
       touched, any slot taken UNKNOWN, any alert raised. Then the node row is
       locked (section 8), so a retire committing meanwhile is seen: a retired
       node, or a heartbeat older than the node's last_seen, is history only.
       """
       now = datetime.now(UTC)
       if retained:
           return await _apply_replayed(session, node_id, health, now)

       ts = health.ts or now
       if ts.tzinfo is None:
           ts = ts.replace(tzinfo=UTC)

       inserted = (await session.execute(node_health_insert(node_id, ts, health))).first()
       if inserted is None:
           log.debug(
               "replayed heartbeat ignored", extra={"node_id": node_id, "ts": ts.isoformat()}
           )
           return HealthOutcome.IGNORED

       node = await _locked_node(session, node_id)
       if node is None:
           node = Node(id=node_id, kind=_infer_kind(node_id), created_at=now)
           session.add(node)
           await session.flush()
           log.info("node auto-registered", extra={"node_id": node_id, "kind": node.kind})

       if node.retired_at is not None:
           if node_id not in _warned_retired:
               _warned_retired.add(node_id)
               log.warning("heartbeat from retired node", extra={"node_id": node_id})
           return HealthOutcome.RECORDED
       if node.last_seen is not None and ts < _aware(node.last_seen):
           return HealthOutcome.RECORDED

       was_online = node.online
       node.online = health.online
       node.last_seen = ts
       if health.fw_version:
           node.fw_version = health.fw_version
       if health.ip:
           node.ip = health.ip

       if was_online == health.online:
           return HealthOutcome.RECORDED
       await _announce(session, node_id, health.online, ts, now)
       return HealthOutcome.CHANGED


   def _aware(ts: datetime) -> datetime:
       return ts if ts.tzinfo else ts.replace(tzinfo=UTC)


   async def _locked_node(session: AsyncSession, node_id: str) -> Node | None:
       """The node row, locked until the caller commits (spec 2026-10-01 section
       8), and read fresh rather than from the session's identity map."""
       return await session.get(Node, node_id, with_for_update=True, populate_existing=True)


   async def _apply_replayed(
       session: AsyncSession, node_id: str, health: NodeHealth, now: datetime
   ) -> HealthOutcome:
       """A retained message the broker replayed on subscribe (spec 2026-10-01
       section 3.1). It is never written to history and never moves last_seen. An
       online one changes nothing, so after seed --reset or the 30-day retention a
       restart no longer brings stopped nodes online. An offline one is an LWT the
       backend missed while it was down, so it still takes the node offline."""
       if health.online:
           log.debug("replayed heartbeat ignored", extra={"node_id": node_id})
           return HealthOutcome.IGNORED
       node = await _locked_node(session, node_id)
       if node is None or node.retired_at is not None or not node.online:
           return HealthOutcome.IGNORED
       node.online = False
       await _announce(session, node_id, False, now, now)
       return HealthOutcome.CHANGED


   async def _announce(
       session: AsyncSession, node_id: str, online: bool, ts: datetime, now: datetime
   ) -> None:
       """A node's online state changed. An offline node's slots go UNKNOWN and a
       CRITICAL alert is raised; either way the admin dashboards hear of it."""
       if not online:
           await _take_slots_unknown(session, node_id, now)
           await raise_alert(
               session,
               AlertKind.NODE_OFFLINE,
               AlertSeverity.CRITICAL,
               f"Node {node_id} went offline",
               "node",
               node_id,
           )
       await bus.publish(
           bus.CH_ADMIN,
           {
               "type": "node_health",
               "data": {"node_id": node_id, "online": online, "ts": ts.isoformat()},
           },
       )
       log.info("node state changed", extra={"node_id": node_id, "online": online})
   ```

4. In `sweep_offline`, replace

   ```python
       stale = (
           await session.execute(
               select(Node).where(Node.online.is_(True), Node.last_seen < cutoff)
           )
       ).scalars().all()
   ```

   with:

   ```python
       # Locked (spec 2026-10-01 section 8): Postgres checks the condition again on
       # a row a heartbeat or a retire has just changed, so neither is overwritten.
       stale = (
           await session.execute(
               select(Node)
               .where(
                   Node.online.is_(True),
                   Node.last_seen < cutoff,
                   Node.retired_at.is_(None),
               )
               .with_for_update()
               .execution_options(populate_existing=True)
           )
       ).scalars().all()
   ```

   and add one paragraph at the end of its docstring:

   ```
       A retired node is never swept (spec 2026-10-01 section 3.2).
   ```

- [ ] **Step 6: Ingest and the MQTT loop**

In `platform/backend/app/services/ingestor.py`:

1. Replace

   ```python
   async def handle(topic: str, payload: bytes) -> None:
       """Entry point wired into MqttService."""
   ```

   with:

   ```python
   async def handle(topic: str, payload: bytes, *, retained: bool = False) -> None:
       """Entry point wired into MqttService. `retained` is the broker's retain
       flag; only node health reads it (spec 2026-10-01 section 3.1)."""
   ```

2. In `handle`, replace `                await _on_node_health(session, device_id, payload)` with
   `                await _on_node_health(session, device_id, payload, retained=retained)`.

3. Replace the whole function `_on_node_health` with:

   ```python
   async def _on_node_health(
       session: AsyncSession, node_id: str, payload: bytes, *, retained: bool = False
   ) -> None:
       msg = NodeHealth.model_validate_json(payload)
       # The LWT carries neither node id nor timestamp, so the topic supplies one
       # and the server clock the other.
       resolved = msg.node_id or topics.parse_node_id(f"spl/v1/node/{node_id}/health") or node_id
       outcome = await health.record_health(session, resolved, msg, retained=retained)
       if outcome is health.HealthOutcome.IGNORED:
           # Nothing was written, so there is nothing to commit (2a follow-ups
           # section 4). Closing the session releases any lock taken.
           return
       await session.commit()
       if outcome is health.HealthOutcome.CHANGED:
           await availability.refresh(session)
   ```

In `platform/backend/app/core/mqtt.py`:

1. Replace

   ```python
   from collections.abc import Awaitable, Callable
   from typing import Any
   ```

   with:

   ```python
   from collections.abc import Awaitable
   from typing import Any, Protocol
   ```

2. Replace `MessageHandler = Callable[[str, bytes], Awaitable[None]]` with:

   ```python
   class MessageHandler(Protocol):
       """What the service hands each message to: its topic, its payload, and the
       broker's retain flag (spec 2026-10-01 section 3.1)."""

       def __call__(self, topic: str, payload: bytes, *, retained: bool) -> Awaitable[None]: ...
   ```

3. Directly above the line `    # --- supervisor ---…`, add:

   ```python
       # --- one message -------------------------------------------------------
       async def _dispatch(self, message: aiomqtt.Message) -> None:
           """Hand one message to the handler. The client connects as MQTT 3.1.1,
           aiomqtt's default, under which the broker sets the retain flag only on
           a retained message replayed to a new subscription, never on one
           forwarded live - so `retained` marks a message from before this
           connection (spec 2026-10-01 section 3.1)."""
           if self._handler is None:
               return
           try:
               await self._handler(
                   str(message.topic), bytes(message.payload), retained=bool(message.retain)
               )
           except Exception:
               # One malformed payload must never end the loop and
               # take every other node's events down with it.
               log.exception("message handler raised", extra={"topic": str(message.topic)})

   ```

4. In `_run`, replace the whole loop

   ```python
                       async for message in client.messages:
                           if self._handler is None:
                               continue
                           try:
                               await self._handler(str(message.topic), bytes(message.payload))
                           except Exception:
                               # One malformed payload must never end the loop and
                               # take every other node's events down with it.
                               log.exception(
                                   "message handler raised",
                                   extra={"topic": str(message.topic)},
                               )
   ```

   with:

   ```python
                       async for message in client.messages:
                           await self._dispatch(message)
   ```

Then run `RUFF check --no-cache --fix` on `health.py`, `ingestor.py`, `mqtt.py`,
`test_health_ingest.py`, `test_mqtt_dispatch.py`, `test_db_health.py`, `test_db_races.py` and
`db_helpers.py`.

- [ ] **Step 7: Run the tests**

Run: `CHECK --only lint,backend-tests,db`
Expected: all three pass.
- `backend-tests`: five more pass than after Task 1: three in `test_health_ingest.py`, two in
  `test_mqtt_dispatch.py`.
- `db`: nine more pass than after Task 1: seven in `test_db_health.py`, and race cases 11 and 12.

- [ ] **Step 8: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4 add platform/backend/app/services/health.py platform/backend/app/services/ingestor.py platform/backend/app/core/mqtt.py platform/backend/tests/test_health_ingest.py platform/backend/tests/test_mqtt_dispatch.py platform/backend/tests/db_helpers.py platform/backend/tests/test_db_health.py platform/backend/tests/test_db_races.py
git -C D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4 commit -m "fix: a replayed heartbeat never brings a node online, and a retired node stays retired" -m "Spec 2026-10-01 section 3. The MQTT loop passes the broker's retain flag to ingest: a replayed online heartbeat changes nothing, and a replayed LWT still takes the node offline, neither written to history. record_health returns a HealthOutcome and locks the node row, so a retire committing meanwhile is seen; a retired node, or an older heartbeat, is history only. _on_node_health commits only what was written, and the offline sweep locks its nodes and skips retired ones. Race cases 11 and 12." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---
### Task 3: Retiring and restoring a node

Spec §2.1, §2.2, §4 (the API's half), §8 (retire and `require_node`) and §10 (race cases 13 and 14).

**Files:**
- Create: `platform/backend/app/services/node_lifecycle.py`
- Modify: `platform/shared/sp_schemas/sp_schemas/api.py` (`NodeOut`)
- Modify: `platform/backend/app/api/v1/nodes.py`
- Modify: `platform/backend/app/api/deps.py` (`require_node`)
- Modify: `platform/backend/app/api/v1/slots.py` (`patch_slot`)
- Modify: `platform/backend/app/api/v1/gates.py` (`list_gates`)
- Modify: `platform/backend/app/services/lot_plan.py` (`load`)
- Modify: `platform/backend/tests/db_helpers.py` (`add_zone`, `add_slot`)
- Create: `platform/backend/tests/test_node_lifecycle.py`
- Create: `platform/backend/tests/test_db_nodes_api.py`
- Modify: `platform/backend/tests/test_db_races.py` (cases 13 and 14)
- Modify: `platform/frontend/src/types/api.d.ts` (regenerated)

**Interfaces:**
- Consumes: `Node.retired_at` (Task 1); `tests/db_helpers.py`'s `add_node` and `node_row`, and
  `tests/test_db_races.py`'s `locked_node` (Task 2).
- Produces:
  - `app.services.node_lifecycle`: `describe_users(zone_ids, slot_codes) -> str | None`,
    `in_use_message(node_id, users) -> str`, `sort_key(node) -> tuple[bool, int, str]`,
    `users_of(session, node_id) -> tuple[list[int], list[str]]`, `announce(node_id, at)`. Task 4's
    seed uses `describe_users`.
  - `NodeOut.retired_at: datetime | None`
  - `require_node(session, node_id)`: locks the node `FOR SHARE`; 404 when missing, 422 when
    retired. Task 6's `create_slot` and `patch_zone` call it before they lock the zone.
  - `tests/db_helpers.py`: `add_zone(name, node_id=None, accepts=MOTO) -> int`,
    `add_slot(zone_id, code, sonar_node_id=None, *, active=True, accepts=MOTO) -> int`

- [ ] **Step 1: The database helpers**

In `platform/backend/tests/db_helpers.py`, add `Slot` and `Zone` to the
`from app.models import …` line, then add at the end of the file:

```python


async def add_zone(name: str, node_id: str | None = None, accepts: VehicleClass = MOTO) -> int:
    """A zone row; its id."""
    async with WorkerSessionLocal() as db:
        zone = Zone(name=name, node_id=node_id, accepts=accepts)
        db.add(zone)
        await db.commit()
        return zone.id


async def add_slot(
    zone_id: int,
    code: str,
    sonar_node_id: str | None = None,
    *,
    active: bool = True,
    accepts: VehicleClass = MOTO,
) -> int:
    """A slot row; its id."""
    async with WorkerSessionLocal() as db:
        slot = Slot(
            zone_id=zone_id, code=code, sonar_node_id=sonar_node_id, is_active=active,
            accepts=accepts,
        )
        db.add(slot)
        await db.commit()
        return slot.id
```

- [ ] **Step 2: Write the failing tests**

Create `platform/backend/tests/test_node_lifecycle.py`:

```python
"""What still uses a node, in words, and the order nodes are listed in - spec
2026-10-01 sections 2.1 and 4. Pure: the API and the seed share these."""

from datetime import UTC, datetime
from types import SimpleNamespace as Row

import pytest

from app.services.node_lifecycle import describe_users, in_use_message, sort_key


@pytest.mark.parametrize(
    ("zone_ids", "slot_codes", "words"),
    [
        ([], [], None),
        ([1], [], "zone 1"),
        ([1, 2], [], "zones 1 and 2"),
        ([1, 2, 3], [], "zones 1, 2 and 3"),
        ([], ["M1-01"], "1 active slot (M1-01)"),
        ([], ["M1-01", "M1-02", "M1-03"], "3 active slots (M1-01, M1-02, M1-03)"),
        (
            [],
            [f"M1-{number:02d}" for number in range(1, 11)],
            "10 active slots (M1-01, M1-02, M1-03, …)",
        ),
        ([1], ["M1-01"], "zone 1 and 1 active slot (M1-01)"),
    ],
)
def test_what_uses_a_node_is_said_in_words(zone_ids, slot_codes, words):
    assert describe_users(zone_ids, slot_codes) == words


def test_the_refusal_names_the_node_and_what_to_do():
    assert in_use_message("zone-m-1", "zones 1 and 2") == (
        "Node zone-m-1 is used by zones 1 and 2. "
        "Point them at another node or deactivate them first."
    )


def test_nodes_needing_attention_come_first_and_retired_ones_last():
    seen = datetime(2026, 10, 1, tzinfo=UTC)
    nodes = [
        Row(id="a-online", online=True, last_seen=seen, retired_at=None),
        Row(id="b-unseen", online=False, last_seen=None, retired_at=None),
        Row(id="c-offline", online=False, last_seen=seen, retired_at=None),
        Row(id="a-retired", online=False, last_seen=seen, retired_at=seen),
        Row(id="d-offline", online=False, last_seen=seen, retired_at=None),
    ]
    assert [node.id for node in sorted(nodes, key=sort_key)] == [
        "c-offline", "d-offline", "b-unseen", "a-online", "a-retired",
    ]
```

Create `platform/backend/tests/test_db_nodes_api.py`:

```python
"""Retiring and restoring a node, and what a retired node may no longer do -
spec 2026-10-01 sections 2 and 4. In-process on spl_pytest (tests/conftest.py)."""

from datetime import UTC, datetime, timedelta

import pytest
from sp_schemas import NodeKind, UserRole
from sqlalchemy import select

from app.db import WorkerSessionLocal
from app.models import AuditLog, GateStatusRow

from .db_helpers import add_node, add_slot, add_zone, api, auth_headers, data, node_row

pytestmark = pytest.mark.db

IN_USE = "Point them at another node or deactivate them first."


async def audit_actions() -> list[str]:
    async with WorkerSessionLocal() as db:
        query = select(AuditLog.action).order_by(AuditLog.id)
        return list((await db.execute(query)).scalars().all())


async def test_an_unused_node_is_retired_and_restored(fresh_db, events):
    admin = await auth_headers(UserRole.ADMIN)
    await add_node("sonar-m9", NodeKind.SONAR, online=True, last_seen=datetime.now(UTC))
    async with api() as client:
        retired = await client.post("/api/v1/nodes/sonar-m9/retire", headers=admin)
        again = await client.post("/api/v1/nodes/sonar-m9/retire", headers=admin)
        restored = await client.post("/api/v1/nodes/sonar-m9/restore", headers=admin)
        twice = await client.post("/api/v1/nodes/sonar-m9/restore", headers=admin)
        missing = await client.post("/api/v1/nodes/nope/retire", headers=admin)

    assert retired.status_code == 200, retired.text
    assert retired.json()["retired_at"] is not None
    assert retired.json()["online"] is False
    assert (again.status_code, again.json()["detail"]) == (409, "Node sonar-m9 is already retired")
    assert restored.status_code == 200, restored.text
    assert (restored.json()["retired_at"], restored.json()["online"]) == (None, False)
    assert (twice.status_code, twice.json()["detail"]) == (409, "Node sonar-m9 is not retired")
    assert (missing.status_code, missing.json()["detail"]) == (404, "Node nope not found")
    assert await audit_actions() == ["node.retire", "node.restore"]
    assert [event["online"] for event in data(events, "node_health")] == [False, False]


async def test_only_an_admin_retires_a_node(fresh_db, events):
    operator = await auth_headers()
    await add_node("sonar-m9", NodeKind.SONAR)
    async with api() as client:
        response = await client.post("/api/v1/nodes/sonar-m9/retire", headers=operator)
    assert response.status_code == 403
    assert (await node_row("sonar-m9")).retired_at is None


async def test_a_node_in_use_is_not_retired(fresh_db, events):
    admin = await auth_headers(UserRole.ADMIN)
    await add_node("zone-m-9")
    await add_node("sonar-m9", NodeKind.SONAR)
    first = await add_zone("Z1", "zone-m-9")
    second = await add_zone("Z2", "zone-m-9")
    for number in range(1, 5):
        await add_slot(first, f"M9-0{number}", "sonar-m9")
    await add_slot(first, "M9-05", "sonar-m9", active=False)
    async with api() as client:
        zones = await client.post("/api/v1/nodes/zone-m-9/retire", headers=admin)
        slots = await client.post("/api/v1/nodes/sonar-m9/retire", headers=admin)

    assert (zones.status_code, zones.json()["detail"]) == (
        409, f"Node zone-m-9 is used by zones {first} and {second}. {IN_USE}"
    )
    assert (slots.status_code, slots.json()["detail"]) == (
        409, f"Node sonar-m9 is used by 4 active slots (M9-01, M9-02, M9-03, …). {IN_USE}"
    )
    assert (await node_row("zone-m-9")).retired_at is None
    assert (await node_row("sonar-m9")).retired_at is None


async def test_the_node_list_hides_retired_nodes_unless_asked(fresh_db, events):
    viewer = await auth_headers(UserRole.VIEWER)
    now = datetime.now(UTC)
    await add_node("a-online", online=True, last_seen=now)
    await add_node("b-unseen")
    await add_node("c-offline", last_seen=now - timedelta(hours=1))
    await add_node("d-retired", last_seen=now, retired_at=now)
    async with api() as client:
        default = await client.get("/api/v1/nodes", headers=viewer)
        everything = await client.get("/api/v1/nodes?include_retired=true", headers=viewer)

    assert [node["id"] for node in default.json()] == ["c-offline", "b-unseen", "a-online"]
    assert [node["id"] for node in everything.json()] == [
        "c-offline", "b-unseen", "a-online", "d-retired",
    ]


async def test_a_retired_id_cannot_be_created_again(fresh_db, events):
    operator = await auth_headers()
    await add_node("sonar-m9", NodeKind.SONAR, retired_at=datetime.now(UTC))
    await add_node("sonar-m8", NodeKind.SONAR)
    async with api() as client:
        retired = await client.post(
            "/api/v1/nodes", json={"id": "sonar-m9", "kind": "sonar"}, headers=operator
        )
        active = await client.post(
            "/api/v1/nodes", json={"id": "sonar-m8", "kind": "sonar"}, headers=operator
        )

    assert (retired.status_code, retired.json()["detail"]) == (
        409, "Node sonar-m9 exists and is retired. Restore it instead."
    )
    assert (active.status_code, active.json()["detail"]) == (409, "Node sonar-m8 already exists")


async def test_zones_and_slots_cannot_point_at_a_retired_node(fresh_db, events):
    operator = await auth_headers()
    now = datetime.now(UTC)
    await add_node("zone-m-9", retired_at=now)
    await add_node("sonar-m9", NodeKind.SONAR, retired_at=now)
    zone_id = await add_zone("Z1")
    idle = await add_slot(zone_id, "M9-01", "sonar-m9", active=False)
    async with api() as client:
        zone = await client.post(
            "/api/v1/zones",
            json={"name": "Z2", "node_id": "zone-m-9", "accepts": "motorbike"},
            headers=operator,
        )
        rewired = await client.patch(
            f"/api/v1/zones/{zone_id}", json={"node_id": "zone-m-9"}, headers=operator
        )
        slot = await client.post(
            "/api/v1/slots",
            json={"zone_id": zone_id, "code": "M9-02", "sonar_node_id": "sonar-m9"},
            headers=operator,
        )
        repointed = await client.patch(
            f"/api/v1/slots/{idle}", json={"sonar_node_id": "sonar-m9"}, headers=operator
        )
        reactivated = await client.patch(
            f"/api/v1/slots/{idle}", json={"is_active": True}, headers=operator
        )
        unhooked = await client.patch(
            f"/api/v1/slots/{idle}",
            json={"is_active": True, "sonar_node_id": None},
            headers=operator,
        )

    for refused, node_id in (
        (zone, "zone-m-9"),
        (rewired, "zone-m-9"),
        (slot, "sonar-m9"),
        (repointed, "sonar-m9"),
        (reactivated, "sonar-m9"),
    ):
        assert (refused.status_code, refused.json()["detail"]) == (
            422, f"Node {node_id} is retired"
        )
    assert unhooked.status_code == 200, unhooked.text
    assert unhooked.json()["is_active"] is True


async def test_retired_gates_leave_the_gate_strip_and_both_plans(fresh_db, events):
    viewer = await auth_headers(UserRole.VIEWER)
    config = {
        "map_xy": [0.0, 0.0], "direction": "entry", "accepts": "motorbike", "map_label": "Vào",
    }
    await add_node("gate-a", NodeKind.GATE, config=config)
    await add_node("gate-b", NodeKind.GATE, config=config, retired_at=datetime.now(UTC))
    async with WorkerSessionLocal() as db:
        db.add_all([GateStatusRow(gate_id=gate) for gate in ("gate-a", "gate-b", "gate-c")])
        await db.commit()
    async with api() as client:
        gates = await client.get("/api/v1/gates", headers=viewer)
        admin_plan = await client.get("/api/v1/lot-map", headers=viewer)
        public_plan = await client.get("/api/public/lot-plan")

    # gate-c has no node row at all, so nothing retired it.
    assert [gate["gate_id"] for gate in gates.json()] == ["gate-a", "gate-c"]
    assert [gate["node_id"] for gate in admin_plan.json()["gates"]] == ["gate-a"]
    assert len(public_plan.json()["gates"]) == 1
```

The `"accepts": "motorbike"` in the zone body is ignored until Task 6 makes it a field, and
required after.

In `platform/backend/tests/test_db_races.py`:

1. Add `UserRole` to the `from sp_schemas import (…)` list, `Zone` to the `from app.models import …`
   line, and `add_zone` to the `from .db_helpers import (…)` list. Then run
   `RUFF check --no-cache --fix D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4/platform/backend/tests/test_db_races.py`.

2. Add at the end of the file:

   ```python


   # --- 13: a zone patch naming a node being retired -----------------------------


   async def test_a_zone_patch_naming_a_node_being_retired_is_refused(fresh_db, events):
       """require_node reads the node FOR SHARE, so it waits for the retire and
       then sees it: 422, where the zone used to end up on a retired node
       (spec 2026-10-01 section 8)."""
       headers = await auth_headers()
       await add_node("zone-m-9")
       zone_id = await add_zone("Z9")
       async with WorkerSessionLocal() as holder:
           node = await locked_node(holder, "zone-m-9")
           node.retired_at, node.online = datetime.now(UTC), False
           await holder.flush()
           holder_pid = await backend_pid(holder)
           async with api() as client:
               patch = client.patch(
                   f"/api/v1/zones/{zone_id}", json={"node_id": "zone-m-9"}, headers=headers
               )
               rewire = asyncio.create_task(patch)
               await wait_until_blocked_by(holder_pid)
               await holder.commit()
               response = await rewire

       assert (response.status_code, response.json()["detail"]) == (
           422, "Node zone-m-9 is retired"
       )


   # --- 14: a retire against a zone patch naming its node ------------------------


   async def test_a_retire_waits_for_a_zone_patch_naming_its_node(fresh_db, events):
       """The retire locks the node FOR UPDATE before it counts the node's users,
       so it waits for a zone route holding the node FOR SHARE, then counts that
       zone: 409, where the node used to be retired under the zone."""
       headers = await auth_headers(UserRole.ADMIN)
       await add_node("zone-m-9")
       zone_id = await add_zone("Z9")
       async with WorkerSessionLocal() as holder:
           await holder.execute(
               select(Node).where(Node.id == "zone-m-9").with_for_update(read=True)
           )
           (await holder.get(Zone, zone_id)).node_id = "zone-m-9"
           await holder.flush()
           holder_pid = await backend_pid(holder)
           async with api() as client:
               retire = asyncio.create_task(
                   client.post("/api/v1/nodes/zone-m-9/retire", headers=headers)
               )
               await wait_until_blocked_by(holder_pid)
               await holder.commit()
               response = await retire

       assert (response.status_code, response.json()["detail"]) == (
           409,
           f"Node zone-m-9 is used by zone {zone_id}. "
           "Point them at another node or deactivate them first.",
       )
       assert (await node_row("zone-m-9")).retired_at is None
   ```

- [ ] **Step 3: Run the tests to see them fail**

Run: `CHECK --only backend-tests,db`
Expected: both FAIL. `backend-tests`: `test_node_lifecycle.py` cannot import
`app.services.node_lifecycle`. `db`: the retire and restore routes answer 404 or 405, a retired
node is still accepted by the zone and slot routes, and race cases 13 and 14 fail.

- [ ] **Step 4: The node lifecycle helpers**

Create `platform/backend/app/services/node_lifecycle.py`:

```python
"""Retiring a node - spec 2026-10-01 sections 2 and 4.

The words for what still uses a node, and the order nodes are listed in, are
pure and shared with the seed, which is synchronous. The queries and the admin
event below are the API's.
"""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core import bus
from ..models import Slot, Zone

#: How many slot codes a refusal names before it says "…".
SLOT_CODES_NAMED = 3


def _series(items: Sequence[str]) -> str:
    """'a', 'a and b', 'a, b and c'."""
    if len(items) <= 1:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"


def describe_users(zone_ids: Sequence[int], slot_codes: Sequence[str]) -> str | None:
    """What still uses a node, in words, or None when nothing does: 'zone 1',
    'zones 1 and 2', '1 active slot (M1-01)', '10 active slots (M1-01, M1-02,
    M1-03, …)', or a zone part and a slot part joined by ' and '."""
    parts = []
    if zone_ids:
        noun = "zone" if len(zone_ids) == 1 else "zones"
        parts.append(f"{noun} {_series([str(zone_id) for zone_id in zone_ids])}")
    if slot_codes:
        named = list(slot_codes[:SLOT_CODES_NAMED])
        if len(slot_codes) > SLOT_CODES_NAMED:
            named.append("…")
        noun = "active slot" if len(slot_codes) == 1 else "active slots"
        parts.append(f"{len(slot_codes)} {noun} ({', '.join(named)})")
    return " and ".join(parts) or None


def in_use_message(node_id: str, users: str) -> str:
    """The 409 a retire answers while something still uses the node."""
    return (
        f"Node {node_id} is used by {users}. "
        "Point them at another node or deactivate them first."
    )


def sort_key(node) -> tuple[bool, int, str]:
    """Active nodes before retired ones; then offline, not seen yet, online -
    the ones needing attention first (doc 06 section 7.6); then by id."""
    if node.online:
        rank = 2
    elif node.last_seen is None:
        rank = 1
    else:
        rank = 0
    return (node.retired_at is not None, rank, node.id)


async def users_of(session: AsyncSession, node_id: str) -> tuple[list[int], list[str]]:
    """The ids of the zones that use the node, and the codes of the active slots
    wired to it as their sonar."""
    zone_ids = (
        await session.execute(select(Zone.id).where(Zone.node_id == node_id).order_by(Zone.id))
    ).scalars().all()
    slot_codes = (
        await session.execute(
            select(Slot.code)
            .where(Slot.sonar_node_id == node_id, Slot.is_active.is_(True))
            .order_by(Slot.code)
        )
    ).scalars().all()
    return list(zone_ids), list(slot_codes)


async def announce(node_id: str, at: datetime) -> None:
    """One admin node_health event after a retire or a restore, so open
    dashboards refetch the node list. A retired or restored node is offline."""
    await bus.publish(
        bus.CH_ADMIN,
        {"type": "node_health", "data": {"node_id": node_id, "online": False,
                                         "ts": at.isoformat()}},
    )
```

- [ ] **Step 5: The contract and the routes**

In `platform/shared/sp_schemas/sp_schemas/api.py`, in `class NodeOut`, directly below
`    created_at: datetime`, add:

```python
    #: Set when an admin retired the node (spec 2026-10-01 section 2.1).
    retired_at: datetime | None = None
```

In `platform/backend/app/api/v1/nodes.py`:

1. Replace

   ```python
   from ...models import Node, NodeHealthRow
   from ...services.config_push import send_node_command
   from ..deps import CurrentUser, DbSession, RequireOperator, audit
   ```

   with:

   ```python
   from ...models import Node, NodeHealthRow
   from ...services import node_lifecycle
   from ...services.config_push import send_node_command
   from ..deps import CurrentUser, DbSession, RequireAdmin, RequireOperator, audit
   ```

2. Replace

   ```python
   @router.get("", response_model=list[NodeOut])
   async def list_nodes(session: DbSession, user: CurrentUser) -> list[NodeOut]:
       """Offline nodes first - they are the ones needing attention (doc 06 s7.6)."""
       nodes = (await session.execute(select(Node).order_by(Node.id))).scalars().all()
   ```

   with:

   ```python
   @router.get("", response_model=list[NodeOut])
   async def list_nodes(
       session: DbSession,
       user: CurrentUser,
       include_retired: bool = Query(default=False, description="Also list retired nodes, last."),
   ) -> list[NodeOut]:
       """Offline nodes first - they are the ones needing attention (doc 06 s7.6) -
       then the ones not seen yet, then the online ones. Retired nodes only on
       request, after the rest (spec 2026-10-01 sections 2.1 and 4)."""
       query = select(Node).order_by(Node.id)
       if not include_retired:
           query = query.where(Node.retired_at.is_(None))
       nodes = (await session.execute(query)).scalars().all()
   ```

3. In `list_nodes`, replace `    out.sort(key=lambda n: (n.online, n.id))` with
   `    out.sort(key=node_lifecycle.sort_key)`.

4. In `create_node`, replace

   ```python
       node = Node(id=body.id, kind=body.kind, label=body.label)
   ```

   with:

   ```python
       existing = await session.get(Node, body.id)
       if existing is not None:
           # A retired id is not free: its row and history stay (spec 2026-10-01
           # section 2.1).
           detail = (
               f"Node {body.id} exists and is retired. Restore it instead."
               if existing.retired_at is not None
               else f"Node {body.id} already exists"
           )
           raise HTTPException(status.HTTP_409_CONFLICT, detail)
       node = Node(id=body.id, kind=body.kind, label=body.label)
   ```

5. Add at the end of the file:

   ```python


   async def _locked_node(session: DbSession, node_id: str) -> Node:
       """The node row FOR UPDATE, or 404 (spec 2026-10-01 section 8)."""
       node = (
           await session.execute(
               select(Node)
               .where(Node.id == node_id)
               .with_for_update()
               .execution_options(populate_existing=True)
           )
       ).scalars().first()
       if node is None:
           raise HTTPException(status.HTTP_404_NOT_FOUND, f"Node {node_id} not found")
       return node


   @router.post("/{node_id}/retire", response_model=NodeOut)
   async def retire_node(
       node_id: str, session: DbSession, user: RequireAdmin, request: Request
   ) -> NodeOut:
       """Retire a node no zone and no active slot uses - spec 2026-10-01 section
       2.1. Its row and history stay; it leaves the node list, the offline counts
       and the sweep. Admin only: retiring silences the node's monitoring.

       The row is locked before its users are counted (section 8). A zone or slot
       route naming the node holds it FOR SHARE, so it either commits first and is
       counted here, or waits and then sees the retirement.
       """
       node = await _locked_node(session, node_id)
       if node.retired_at is not None:
           raise HTTPException(status.HTTP_409_CONFLICT, f"Node {node_id} is already retired")
       users = node_lifecycle.describe_users(*await node_lifecycle.users_of(session, node_id))
       if users is not None:
           raise HTTPException(
               status.HTTP_409_CONFLICT, node_lifecycle.in_use_message(node_id, users)
           )
       now = datetime.now(UTC)
       node.retired_at, node.online = now, False
       await audit(session, user, "node.retire", "node", node_id, None, request)
       await session.commit()
       await node_lifecycle.announce(node_id, now)
       return _to_out(node, None)


   @router.post("/{node_id}/restore", response_model=NodeOut)
   async def restore_node(
       node_id: str, session: DbSession, user: RequireAdmin, request: Request
   ) -> NodeOut:
       """Bring a retired node back - spec 2026-10-01 section 2.1. It stays
       offline until its next live heartbeat."""
       node = await _locked_node(session, node_id)
       if node.retired_at is None:
           raise HTTPException(status.HTTP_409_CONFLICT, f"Node {node_id} is not retired")
       node.retired_at = None
       await audit(session, user, "node.restore", "node", node_id, None, request)
       await session.commit()
       await node_lifecycle.announce(node_id, datetime.now(UTC))
       return _to_out(node, None)
   ```

In `platform/backend/app/api/deps.py`:

1. Add `from sqlalchemy import select` above `from sqlalchemy.ext.asyncio import AsyncSession`, and
   `from .errors import UNPROCESSABLE` below `from ..models import AuditLog, Node, User`.

2. Replace the whole function `require_node` with:

   ```python
   async def require_node(session: AsyncSession, node_id: str | None) -> None:
       """404 unless node_id is None or names a node, and 422 when that node is
       retired: a zone or a slot may point only at a node that exists and is in
       service (spec 2026-09-26 section 5.1, spec 2026-10-01 section 2.1).
       Checked before the write, so the answer names what is wrong rather than a
       constraint.

       The node row is read FOR SHARE and held until the caller commits (spec
       2026-10-01 section 8). A retire takes it FOR UPDATE, so the two cannot pass
       each other: whichever comes second sees the other's result. Callers check
       the node before they lock a zone or a slot - node, then zone, then slot is
       the one lock order.
       """
       if node_id is None:
           return
       node = (
           await session.execute(
               select(Node)
               .where(Node.id == node_id)
               .with_for_update(read=True)
               .execution_options(populate_existing=True)
           )
       ).scalars().first()
       if node is None:
           raise HTTPException(status.HTTP_404_NOT_FOUND, f"Node {node_id} not found")
       if node.retired_at is not None:
           raise HTTPException(UNPROCESSABLE, f"Node {node_id} is retired")
   ```

3. The module docstring's first line, `"""Shared dependencies: the current user, role gates, the audit helper, and the node check."""`,
   stays.

In `platform/backend/app/api/v1/slots.py`, in `patch_slot`, replace

```python
    changes = body.model_dump(exclude_unset=True)
    if changes.get("code") is not None:
        await _refuse_a_taken_code(session, changes["code"], slot_id)
    await require_node(session, changes.get("sonar_node_id"))
```

with:

```python
    changes = body.model_dump(exclude_unset=True)
    if changes.get("code") is not None:
        await _refuse_a_taken_code(session, changes["code"], slot_id)
    # A slot may not be pointed at a retired sonar node, nor reactivated onto
    # one (spec 2026-10-01 section 2.1).
    node_id = changes["sonar_node_id"] if "sonar_node_id" in changes else slot.sonar_node_id
    reactivating = changes.get("is_active") is True and not slot.is_active
    if "sonar_node_id" in changes or reactivating:
        await require_node(session, node_id)
```

In `platform/backend/app/api/v1/gates.py`:

1. Replace `from ...models import GateStatusRow` with `from ...models import GateStatusRow, Node`.
2. In `list_gates`, replace

   ```python
       rows = (
           await session.execute(select(GateStatusRow).order_by(GateStatusRow.gate_id))
       ).scalars().all()
   ```

   with:

   ```python
       # A retired gate leaves the gate strip (spec 2026-10-01 section 4). A row
       # whose gate has no node at all stays: nothing retired it.
       rows = (
           await session.execute(
               select(GateStatusRow)
               .outerjoin(Node, Node.id == GateStatusRow.gate_id)
               .where(Node.retired_at.is_(None))
               .order_by(GateStatusRow.gate_id)
           )
       ).scalars().all()
   ```

In `platform/backend/app/services/lot_plan.py`, in `load`, replace

```python
    gate_nodes = (
        await session.execute(select(Node).where(Node.kind == NodeKind.GATE).order_by(Node.id))
    ).scalars().all()
```

with:

```python
    # A retired gate is left off both plans (spec 2026-10-01 section 4).
    gate_nodes = (
        await session.execute(
            select(Node)
            .where(Node.kind == NodeKind.GATE, Node.retired_at.is_(None))
            .order_by(Node.id)
        )
    ).scalars().all()
```

Then run `RUFF check --no-cache --fix` on every Python file this task touched.

- [ ] **Step 6: Regenerate `api.d.ts`**

Run `REGEN`. Its diff adds `retired_at` to the `NodeOut` schema, the `include_retired` query
parameter, and the two new operations.

- [ ] **Step 7: Run the tests**

Run: `CHECK --only lint,backend-tests,contract,db`
Expected: all four pass.
- `backend-tests`: ten more pass than after Task 2, all in `test_node_lifecycle.py`.
- `contract`: `api.d.ts: matches`.
- `db`: nine more pass than after Task 2: seven in `test_db_nodes_api.py`, and race cases 13 and 14.

- [ ] **Step 8: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4 add platform/backend/app/services/node_lifecycle.py platform/shared/sp_schemas/sp_schemas/api.py platform/backend/app/api/v1/nodes.py platform/backend/app/api/deps.py platform/backend/app/api/v1/slots.py platform/backend/app/api/v1/gates.py platform/backend/app/services/lot_plan.py platform/backend/tests/db_helpers.py platform/backend/tests/test_node_lifecycle.py platform/backend/tests/test_db_nodes_api.py platform/backend/tests/test_db_races.py platform/frontend/src/types/api.d.ts
git -C D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4 commit -m "feat: an admin retires and restores a node" -m "Spec 2026-10-01 sections 2.1, 4 and 8. A node no zone and no active slot uses can be retired and restored; the node list leaves retired nodes out unless asked, after the rest, and sorts offline before not seen yet before online. Zones and slots refuse a retired node, reactivation included, with require_node reading the node FOR SHARE against the retire's FOR UPDATE. Retired gates leave the gate strip and both lot plans. Race cases 13 and 14." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 4: The seed keeps the nodes in step with `nodes.yaml`

Spec §2.3.

**Files:**
- Modify: `platform/backend/scripts/seed.py` (`seed_lot`, a new `retire_leftover_nodes`)
- Modify: `platform/backend/tests/test_db_seed.py`

**Interfaces:**
- Consumes: `Node.retired_at` (Task 1); `app.services.node_lifecycle.describe_users` (Task 3).
- Produces: `scripts.seed.retire_leftover_nodes(session: Session) -> None`, called last in
  `seed_lot`.

- [ ] **Step 1: Write the failing tests**

In `platform/backend/tests/test_db_seed.py`:

1. Add these imports: `from datetime import UTC, datetime`; `NodeKind` to the
   `from sp_schemas import …` line; `Node` and `Zone` to the `from app.models import …` line. Then
   run `RUFF check --no-cache --fix` on the file.

2. Add at the end of the file:

   ```python


   async def test_a_rerun_retires_the_nodes_nodes_yaml_does_not_list(
       fresh_db, no_history, database, capsys
   ):
       """Spec 2026-10-01 section 2.3. A node nodes.yaml does not list has no broker
       credentials. It is retired, unless something still uses it: here an
       operator's zone, which the seed does not rewire."""
       with Session(database) as db:
           db.add_all([
               Node(id="zone-a-node", kind=NodeKind.ZONE, online=True),
               Node(id="cam-x", kind=NodeKind.ZONE),
           ])
           db.flush()
           db.add(Zone(id=99, name="Operator zone", node_id="cam-x"))
           db.commit()

       assert seed.main([]) == 0

       printed = capsys.readouterr().out
       assert "nodes: retired zone-a-node (not in nodes.yaml)" in printed
       assert "nodes: kept cam-x (not in nodes.yaml), used by zone 99" in printed
       with Session(database) as db:
           leftover = db.get(Node, "zone-a-node")
           assert leftover.retired_at is not None
           assert leftover.online is False
           assert db.get(Node, "cam-x").retired_at is None
           retired = select(func.count()).select_from(Node).where(Node.retired_at.is_not(None))
           assert db.execute(retired).scalar_one() == 1


   async def test_a_rerun_leaves_an_operator_retirement_alone(
       fresh_db, no_history, database, capsys
   ):
       """nodes.yaml lists board-1, but an operator retired it: it stays retired."""
       assert seed.main([]) == 0
       with Session(database) as db:
           db.get(Node, "board-1").retired_at = datetime.now(UTC)
           db.commit()
       capsys.readouterr()

       assert seed.main([]) == 0

       assert "nodes: board-1 left retired by an operator" in capsys.readouterr().out
       with Session(database) as db:
           assert db.get(Node, "board-1").retired_at is not None
   ```

- [ ] **Step 2: Run the tests to see them fail**

Run: `CHECK --only db`
Expected: FAIL. Both new tests fail on their first printed-line assertion: the seed retires
nothing and prints no `nodes:` line.

- [ ] **Step 3: The roster rule**

In `platform/backend/scripts/seed.py`:

1. Add `from app.services.node_lifecycle import describe_users` below
   `from app.services.fee import choose_policy, compute_fee`.

2. In `seed_lot`'s docstring, replace

   ```
         - Retired Node rows (e.g. zone-a-node itself) are left alone - Node has
           no is_active column, and adding one is out of scope here. Once the
           zone rewiring above runs, nothing in the current topology points at
           them any more.
   ```

   with:

   ```
         - Every node nodes.yaml does not list (e.g. zone-a-node itself) is
           retired (`retired_at`), never deleted, once the zone rewiring above
           has run - unless a zone or an active slot still uses it, which the
           seed prints. A node an operator retired stays retired, even when
           nodes.yaml lists it (spec 2026-10-01 section 2.3).
   ```

3. In `seed_lot`, directly below the block

   ```python
       if retire:
           for slot in session.execute(select(Slot).where(Slot.code.in_(retire))).scalars():
               slot.is_active = False
       session.flush()
   ```

   add:

   ```python

       # nodes.yaml is the roster. Last, once the zones are rewired and the old
       # slots retired, so a node only they used is no longer in use.
       retire_leftover_nodes(session)
   ```

4. Directly below the function `seed_lot`, add:

   ```python


   def retire_leftover_nodes(session: Session) -> None:
       """nodes.yaml is the roster (spec 2026-10-01 section 2.3). A node it does
       not list has no broker credentials, so it can never publish again: it is
       retired, unless a zone or an active slot still uses it. A node an operator
       retired stays retired, even when nodes.yaml lists it. Nodes added through
       POST /api/v1/nodes count as leftovers too."""
       declared = {spec.id for spec in load_nodes()}
       now = datetime.now(UTC)
       for node in session.execute(select(Node).order_by(Node.id)).scalars().all():
           if node.retired_at is not None:
               if node.id in declared:
                   print(f"nodes: {node.id} left retired by an operator")
               continue
           if node.id in declared:
               continue
           zone_ids = session.execute(
               select(Zone.id).where(Zone.node_id == node.id).order_by(Zone.id)
           ).scalars().all()
           slot_codes = session.execute(
               select(Slot.code)
               .where(Slot.sonar_node_id == node.id, Slot.is_active.is_(True))
               .order_by(Slot.code)
           ).scalars().all()
           users = describe_users(zone_ids, slot_codes)
           if users is not None:
               print(f"nodes: kept {node.id} (not in nodes.yaml), used by {users}")
               continue
           node.retired_at, node.online = now, False
           print(f"nodes: retired {node.id} (not in nodes.yaml)")
       session.flush()
   ```

Then run `RUFF check --no-cache --fix D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4/platform/backend/scripts/seed.py`.

- [ ] **Step 4: Run the tests**

Run: `CHECK --only lint,db`
Expected: both pass. `db`: two more pass than after Task 3. The seed scenario
(`test_scenario[seed]`), which runs `--reset`, still passes: a reset database has only the
`nodes.yaml` nodes.

- [ ] **Step 5: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4 add platform/backend/scripts/seed.py platform/backend/tests/test_db_seed.py
git -C D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4 commit -m "feat: the seed retires every node nodes.yaml does not list" -m "Spec 2026-10-01 section 2.3. nodes.yaml is the roster: a seed run retires a leftover node unless a zone or an active slot still uses it, printing a line for each, and never restores a node an operator retired." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---
### Task 5: What a session remembers about its card

Spec §5.1 to §5.4 (the backend's half; the seed's stays).

**Files:**
- Modify: `platform/shared/sp_schemas/sp_schemas/api.py` (`SessionOut`)
- Modify: `platform/backend/app/services/session_engine.py` (`_bind_entry`, `_close_exit`,
  `finalise`)
- Modify: `platform/backend/app/api/v1/sessions.py` (`_to_out`, `session_rows`, `row_out`,
  `patch_session`)
- Modify: `platform/backend/scripts/seed.py` (`_add_stay` and the motorbike generator)
- Modify: `platform/backend/tests/test_db_engine.py`
- Modify: `platform/backend/tests/test_db_sessions_api.py`
- Modify: `platform/backend/tests/db_scenarios/sessions.py`
- Modify: `platform/backend/tests/db_scenarios/seed.py`
- Modify: `platform/backend/tests/test_public_minimisation.py`
- Modify: `platform/frontend/src/types/api.d.ts` (regenerated)

**Interfaces:**
- Consumes: `ParkingSession.card_kind`, `tag_plate`, `tag_mismatch` (Task 1).
- Produces: `SessionOut.card_kind`, `SessionOut.tag_plate` (display form), `SessionOut.tag_mismatch`.
  `SessionOut.registered_plate` no longer exists. Task 8's frontend reads the new names.

- [ ] **Step 1: Write the failing tests**

In `platform/backend/tests/test_db_engine.py`, add `CardKind` to the `from sp_schemas import …` line,
then add at the end of the file:

```python


# --- what a session remembers about its card (spec 2026-10-01 section 5.1) ----


async def stored_card_facts(session_id: int) -> tuple:
    async with WorkerSessionLocal() as db:
        ps = await db.get(ParkingSession, session_id)
        return ps.card_kind, ps.tag_plate, ps.tag_mismatch


async def test_an_entry_stores_its_card_facts(fresh_db, events):
    await add_lanes()
    await add_tag("REG0001", "59F123456", MOTO)
    await capture("gate-moto-in", Direction.ENTRY, "59F123456")
    await tap("gate-moto-in", Direction.ENTRY, "REG0001")
    await capture("gate-moto-in", Direction.ENTRY, "59F199999")
    await tap("gate-moto-in", Direction.ENTRY, "GUEST-1")

    tagged = await open_session("REG0001")
    guest = await open_session("GUEST-1")
    assert await stored_card_facts(tagged.id) == (CardKind.REGISTERED, "59F123456", False)
    assert await stored_card_facts(guest.id) == (CardKind.GUEST, None, False)


async def test_a_tag_on_another_vehicle_is_stored_as_a_tag_mismatch(fresh_db, events):
    await add_lanes()
    await add_tag("REG0001", "59F123456", MOTO)
    await capture("gate-moto-in", Direction.ENTRY, "59F199999")
    await tap("gate-moto-in", Direction.ENTRY, "REG0001")

    ps = await open_session("REG0001")
    assert await stored_card_facts(ps.id) == (CardKind.REGISTERED, "59F123456", True)
    assert (ps.mismatch_flag, ps.needs_review) == (True, True)


async def test_a_misread_plates_match_accepts_is_no_tag_mismatch(fresh_db, events):
    """One confusable character (plates_match's own example, 1 read as I). The
    Review page's strict string compare used to flag it (2b follow-ups
    section 3); the stored verdict does not."""
    await add_lanes()
    await add_tag("REG0002", "51K12345", CAR)
    await capture("gate-car-in", Direction.ENTRY, "51KI2345")
    await tap("gate-car-in", Direction.ENTRY, "REG0002")

    ps = await open_session("REG0002")
    assert await stored_card_facts(ps.id) == (CardKind.REGISTERED, "51K12345", False)
    assert ps.mismatch_flag is False


async def test_a_tap_with_no_capture_stores_its_card_facts(fresh_db, events):
    await add_lanes()
    await add_tag("REG0001", "59F123456", MOTO)
    await tap("gate-moto-in", Direction.ENTRY, "REG0001")

    ps = await open_session("REG0001")
    assert await stored_card_facts(ps.id) == (CardKind.REGISTERED, "59F123456", False)


async def test_the_exit_compares_against_the_stored_tag_plate(fresh_db, events):
    """No entry plate was read, so the exit checks the tag's plate: the one stored
    at entry, even after the vehicle row has changed (spec 2026-10-01 section
    5.1). The engine used to look the plate up again, and held this barrier."""
    await add_lanes()
    await add_tag("REG0001", "59F123456", MOTO)
    await tap("gate-moto-in", Direction.ENTRY, "REG0001")
    async with WorkerSessionLocal() as db:
        query = select(Vehicle).where(Vehicle.plate_norm == "59F123456")
        (await db.execute(query)).scalars().one().plate_norm = "59F177777"
        await db.commit()

    await capture("gate-moto-out", Direction.EXIT, "59F123456")
    await tap("gate-moto-out", Direction.EXIT, "REG0001")

    assert await open_session("REG0001") is None
    assert data(events, "session_mismatch") == []
```

In `platform/backend/tests/test_db_sessions_api.py`, add `CardKind` to the `from sp_schemas import …`
line, then add at the end of the file:

```python


async def test_a_plate_correction_recomputes_the_tag_mismatch(fresh_db, events):
    """Spec 2026-10-01 section 5.2: the corrected plate is the tag's own, so the
    tag was not on another vehicle. mismatch_flag stays the operator's to clear."""
    headers = await auth_headers()
    async with WorkerSessionLocal() as db:
        ps = ParkingSession(
            status=SessionStatus.OPEN, card_kind=CardKind.REGISTERED, tag_plate="59F123456",
            plate_in="59F199999", tag_mismatch=True, mismatch_flag=True, needs_review=True,
            created_at=datetime.now(UTC),
        )
        db.add(ps)
        await db.commit()
        session_id = ps.id
    async with api() as client:
        response = await client.patch(
            f"/api/v1/sessions/{session_id}", json={"plate_in": "59F1-234.56"}, headers=headers
        )

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["tag_mismatch"], body["mismatch_flag"], body["tag_plate"]) == (
        False, True, "59F1-234.56"
    )
    async with WorkerSessionLocal() as db:
        query = select(AuditLog).where(AuditLog.action == "session.patch")
        entry = (await db.execute(query)).scalars().one()
    assert entry.detail["changes"]["tag_mismatch"] == [True, False]
```

In `platform/backend/tests/db_scenarios/sessions.py`:

1. Replace the function `stay` with:

   ```python
   def stay(card, vehicle_class, status, fee, exit_ts, **extra) -> ParkingSession:
       entry = exit_ts - timedelta(hours=1)
       # The card's kind as the engine stores it at entry (spec 2026-10-01
       # section 5.1); a tag's plate is passed in.
       kind = CardKind.REGISTERED if card.startswith("REG") else CardKind.GUEST
       extra.setdefault("card_kind", kind)
       return ParkingSession(
           card_uid=card, vehicle_class=vehicle_class, status=status, fee=fee,
           entry_ts=entry, exit_ts=exit_ts, created_at=entry, **extra,
       )
   ```

2. In the first `stay(` call of `rows`, replace `                vehicle_id=tagged.id,` with
   `                vehicle_id=tagged.id, tag_plate="59F123456",`.

3. Replace

   ```python
           detail = await sessions.get_session_detail(tag_session_id, db, viewer)
           assert (detail.card_kind, detail.registered_plate) == (
               CardKind.REGISTERED, "59F1-234.56"
           ), detail

           history = await vehicles.vehicle_sessions(tagged_id, db, viewer, page=1, page_size=50)
           assert [item.registered_plate for item in history.items] == ["59F1-234.56"], history.items

           guests = await listing(db, viewer, card="GUEST-1")
           assert len(guests.items) == 5, guests.items
           assert {item.card_kind for item in guests.items} == {CardKind.GUEST}, guests.items
           assert all(item.registered_plate is None for item in guests.items), guests.items
   ```

   with:

   ```python
           detail = await sessions.get_session_detail(tag_session_id, db, viewer)
           assert (detail.card_kind, detail.tag_plate) == (
               CardKind.REGISTERED, "59F1-234.56"
           ), detail

           history = await vehicles.vehicle_sessions(tagged_id, db, viewer, page=1, page_size=50)
           assert [item.tag_plate for item in history.items] == ["59F1-234.56"], history.items

           guests = await listing(db, viewer, card="GUEST-1")
           assert len(guests.items) == 5, guests.items
           assert {item.card_kind for item in guests.items} == {CardKind.GUEST}, guests.items
           assert all(item.tag_plate is None for item in guests.items), guests.items

       # The tag moves to another vehicle. The session still shows the plate its
       # exit was checked against, not the tag's registration now.
       async with WorkerSessionLocal() as db:
           other = Vehicle(plate_norm="59F177777", plate_text="59F1-777.77", vehicle_class=MOTO)
           db.add(other)
           await db.flush()
           (await db.get(Card, "REG0001")).vehicle_id = other.id
           await db.commit()
       async with WorkerSessionLocal() as db:
           viewer = await db.get(User, viewer_id)
           detail = await sessions.get_session_detail(tag_session_id, db, viewer)
           assert detail.tag_plate == "59F1-234.56", detail
   ```

In `platform/backend/tests/db_scenarios/seed.py`, below the line `assert 0.1 <= fleet_share <= 0.5, fleet_share`,
add:

```python

# What each stay remembers about its card (spec 2026-10-01 section 5.1): fleet
# stays are on their member's registered tag, the rest on guest cards, and the
# synthetic history has no tag on another vehicle.
assert one(
    "SELECT count(*) FROM sessions "
    "WHERE (card_uid LIKE 'REG%') <> (card_kind = 'registered')"
) == 0
assert one(
    "SELECT count(*) FROM sessions s JOIN cards c ON c.uid = s.card_uid "
    "JOIN vehicles v ON v.id = c.vehicle_id "
    "WHERE c.kind = 'registered' AND s.tag_plate IS DISTINCT FROM v.plate_norm"
) == 0
assert one("SELECT count(*) FROM sessions WHERE card_kind = 'guest' AND tag_plate IS NOT NULL") == 0
assert one("SELECT count(*) FROM sessions WHERE tag_mismatch") == 0
```

In `platform/backend/tests/test_public_minimisation.py`, in `FORBIDDEN`, below the line
`    "owner_name", "owner_ref", "registered_card_uid", "registered_plate", "card_kind",`, add:

```python
    # Plan 2c-4: what a session stores about its card (spec 2026-10-01 section 5).
    "tag_plate", "tag_mismatch",
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `CHECK --only db`
Expected: FAIL. The new engine tests find `card_kind`, `tag_plate` and `tag_mismatch` unset, and the
exit test finds the barrier held. The correction test's body has no `tag_mismatch`. The sessions
scenario fails on `detail.tag_plate`, and the seed scenario on the card columns.

- [ ] **Step 3: The engine stores the facts and reads them back**

In `platform/backend/app/services/session_engine.py`:

1. In `_bind_entry`, replace

   ```python
       tag_plate = await _tag_plate(session, card)
       if tag_mismatch_at_entry(card.kind, tag_plate, ps.plate_in):
           # Flagged for review, and the barrier still opens (FR-1.5).
   ```

   with:

   ```python
       # What the session remembers about its card (spec 2026-10-01 section 5.1).
       # The exit, the Review page and the history read these, never the card's
       # registration at that later moment.
       tag_plate = await _tag_plate(session, card)
       ps.card_kind = card.kind
       ps.tag_plate = tag_plate
       ps.tag_mismatch = tag_mismatch_at_entry(card.kind, tag_plate, ps.plate_in)
       if ps.tag_mismatch:
           # Flagged for review, and the barrier still opens (FR-1.5).
   ```

2. In `_close_exit`, replace

   ```python
       card = await session.get(Card, ps.card_uid)
       card_kind = card.kind if card is not None else None
       expected = exit_comparison_plate(ps.plate_in, card_kind, await _tag_plate(session, card))
   ```

   with:

   ```python
       # The card facts the entry stored (spec 2026-10-01 section 5.1), not the
       # card's registration now.
       expected = exit_comparison_plate(ps.plate_in, ps.card_kind, ps.tag_plate)
   ```

3. In `finalise`, replace

   ```python
       card_kind = None
       if ps.card_uid:
           card = await session.get(Card, ps.card_uid)
           if card is not None:
               card_kind = card.kind
               if card.status is CardStatus.IN_USE:
                   card.status = CardStatus.AVAILABLE
   ```

   with:

   ```python
       if ps.card_uid:
           card = await session.get(Card, ps.card_uid)
           if card is not None and card.status is CardStatus.IN_USE:
               card.status = CardStatus.AVAILABLE
   ```

4. The line `                    "card_kind": _value(card_kind),` appears twice: in `_close_exit`'s
   `session_mismatch` event and in `finalise`'s `session_closed` event. Replace both with
   `                    "card_kind": _value(ps.card_kind),`.

- [ ] **Step 4: The sessions API reads the columns**

In `platform/backend/app/api/v1/sessions.py`:

1. Replace the functions `_to_out`, `session_rows` and `row_out`, from `def _to_out(` down to the end
   of `row_out` (its `return` line), with:

   ```python
   def _to_out(ps: ParkingSession, slot_code: str | None) -> SessionOut:
       out = SessionOut.model_validate(ps)
       out.slot_code = slot_code
       # The stored form is normalised; the display form is reconstructed, because
       # real plates print their separators inconsistently (doc 03 section 2).
       out.plate_in = format_plate(ps.plate_in)
       out.plate_out = format_plate(ps.plate_out)
       out.plate_in_original = format_plate(ps.plate_in_original)
       out.tag_plate = format_plate(ps.tag_plate)
       return out


   def session_rows() -> Select:
       """Sessions with their slot code.

       A session's card kind and its tag's plate are its own columns, written when
       the card is read at entry (spec 2026-10-01 section 5.1), so an old session
       shows what its exit was checked against, not the tag's registration now.
       """
       slot = aliased(Slot)
       return select(ParkingSession, slot.code).join(
           slot, slot.id == ParkingSession.slot_id, isouter=True
       )


   def row_out(row) -> SessionOut:
       ps, slot_code = row
       return _to_out(ps, slot_code)
   ```

2. Add `from ...services.session_rules import tag_mismatch_at_entry` below
   `from ...services import linker, session_engine`.

3. In `patch_session`, replace

   ```python
           changes["plate_in"] = [ps.plate_in, corrected]
           ps.plate_in = corrected
   ```

   with:

   ```python
           changes["plate_in"] = [ps.plate_in, corrected]
           ps.plate_in = corrected
           # The tag check follows the corrected plate (spec 2026-10-01 section
           # 5.2): a corrected OCR misread stops claiming the tag was on another
           # vehicle. mismatch_flag, the review flag, is the operator's to clear.
           flagged = tag_mismatch_at_entry(ps.card_kind, ps.tag_plate, corrected)
           if flagged != ps.tag_mismatch:
               changes["tag_mismatch"] = [ps.tag_mismatch, flagged]
               ps.tag_mismatch = flagged
   ```

In `platform/shared/sp_schemas/sp_schemas/api.py`, in `class SessionOut`, replace

```python
    #: The session's card's kind, null without a card (spec 2026-09-17 section 4.4).
    card_kind: CardKind | None = None
    #: A registered tag's plate, read when the session is loaded, so the review
    #: drawer shows what an exit plate was checked against.
    registered_plate: str | None = None
```

with:

```python
    #: The session's card's kind, null without a card. Stored when the card is
    #: read at entry (spec 2026-10-01 section 5.1), not looked up now.
    card_kind: CardKind | None = None
    #: A registered tag's plate as it was at entry, in display form: what an exit
    #: with no entry plate is checked against.
    tag_plate: str | None = None
    #: The tag's plate failed plates_match against plate_in. Recomputed when an
    #: operator corrects plate_in; mismatch_flag stays the review flag.
    tag_mismatch: bool = False
```

- [ ] **Step 5: The seed's stays carry the facts**

In `platform/backend/scripts/seed.py`:

1. In `_add_stay`'s parameters, below `    exit_gate: str,`, add `    tag_plate: str | None = None,`.
2. In the dict `_add_stay` appends to `history.sessions`, below `            "mismatch_flag": mismatch,`,
   add:

   ```python
               # What the engine stores at entry (spec 2026-10-01 section 5.1): a
               # fleet stay is on its member's registered tag, any other on a guest
               # card, and the synthetic history has no tag on another vehicle.
               "card_kind": CardKind.REGISTERED if tag_plate else CardKind.GUEST,
               "tag_plate": tag_plate,
               "tag_mismatch": False,
   ```

3. In `_generate_motorbikes`' `_add_stay(` call, below `                exit_gate=MOTO_EXIT_GATE,`,
   add `                tag_plate=member.plate_norm if member is not None else None,`.

`CardKind` is already imported in `seed.py`. The car generator's call keeps the default, `None`.

Then run `RUFF check --no-cache --fix` on every Python file this task touched. It removes the
imports `sessions.py` no longer uses (`and_`, `CardKind`, `Card`, `Vehicle`). Nothing in
`session_engine.py` becomes unused: `_bind_entry` still reads the card and `_tag_plate`, and
`finalise` still releases the card.

- [ ] **Step 6: Regenerate `api.d.ts`**

Run `REGEN`. Its diff renames `registered_plate` to `tag_plate` in the `SessionOut` schema and
adds `tag_mismatch`.

- [ ] **Step 7: Run the tests**

Run: `CHECK --only lint,schemas-tests,backend-tests,contract,db`
Expected: all five pass. `contract`: `api.d.ts: matches`. `db`: six more pass than after Task 4:
five in `test_db_engine.py`, one in `test_db_sessions_api.py`. The `frontend` gate is not run here:
`lib/types.ts` still names `registered_plate` until Task 8, and `tsc` checks the pages against it,
not against `api.d.ts`.

- [ ] **Step 8: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4 add platform/shared/sp_schemas/sp_schemas/api.py platform/backend/app/services/session_engine.py platform/backend/app/api/v1/sessions.py platform/backend/scripts/seed.py platform/backend/tests/test_db_engine.py platform/backend/tests/test_db_sessions_api.py platform/backend/tests/db_scenarios/sessions.py platform/backend/tests/db_scenarios/seed.py platform/backend/tests/test_public_minimisation.py platform/frontend/src/types/api.d.ts
git -C D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4 commit -m "feat: a session stores its card's kind, its tag's plate and the tag check at entry" -m "Spec 2026-10-01 section 5. The engine writes card_kind, tag_plate and tag_mismatch when the card is read at entry, with the same plates_match check that raises the alert; the exit and the admin events read them back. A plate correction recomputes tag_mismatch and audits it. SessionOut.registered_plate becomes tag_plate, tag_mismatch is added, and session_rows drops the card and vehicle joins. The seed's stays carry the facts." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 6: The zone owns the class, and a slot's plan position

Spec §6, §7, §8 (the zone locks) and §10 (race cases 15 and 16).

**Files:**
- Modify: `platform/shared/sp_schemas/sp_schemas/api.py` (`ZoneOut`, `ZoneCreate`, `ZonePatch`,
  `SlotCreate`, `SlotPatch`)
- Modify: `platform/shared/sp_schemas/tests/test_api_models.py`
- Modify: `platform/backend/app/api/v1/zones.py` (`patch_zone`)
- Modify: `platform/backend/app/api/v1/slots.py` (`new_slot_fields`, `create_slot`, `patch_slot`)
- Modify: `platform/backend/app/services/lot_plan.py` (`feature_box`, `first_point_outside`)
- Modify: `platform/backend/tests/test_slot_create.py`
- Modify: `platform/backend/tests/test_lot_plan.py`
- Modify: `platform/backend/tests/test_db_api_errors.py`
- Create: `platform/backend/tests/test_db_zones_api.py`
- Modify: `platform/backend/tests/test_db_races.py` (cases 15 and 16)
- Modify: `platform/frontend/src/types/api.d.ts` (regenerated)

**Interfaces:**
- Consumes: `require_node` (Task 3), which `create_slot` and `patch_zone` call before they lock the
  zone; `tests/db_helpers.py`'s `add_zone` and `add_slot` (Task 3).
- Produces:
  - `ZoneOut.accepts`, `ZoneCreate.accepts` (required), `ZonePatch.accepts` (optional, never null)
  - `SlotCreate.map_polygon`, `SlotPatch.map_polygon`: `list[tuple[float, float]] | None`, exactly
    four finite points
  - `app.services.lot_plan.feature_box(features)` and `first_point_outside(points, box)`
  - Task 9's Zones page posts `{"name", "accepts"}` and patches `{"accepts"}` and
    `{"map_polygon"}`.

- [ ] **Step 1: Write the failing tests**

In `platform/shared/sp_schemas/tests/test_api_models.py`, add at the end of the file:

```python


# --- plan 2c-4: the zone's class and a slot's plan position (spec 2026-10-01) ---


def test_a_zone_needs_a_class():
    with pytest.raises(ValidationError):
        api.ZoneCreate(name="Z1")
    assert api.ZoneCreate(name="Z1", accepts="car").accepts is VehicleClass.CAR


def test_a_zone_class_cannot_be_patched_to_null():
    with pytest.raises(ValidationError):
        api.ZonePatch.model_validate({"accepts": None})
    assert api.ZonePatch.model_validate({}).accepts is None


QUAD = [[0.0, 0.0], [2.2, 0.0], [2.2, 1.0], [0.0, 1.0]]


@pytest.mark.parametrize("model", [api.SlotCreate, api.SlotPatch])
def test_a_plan_position_is_four_finite_points(model):
    base = {"zone_id": 1, "code": "M1-11"} if model is api.SlotCreate else {}
    placed = model.model_validate({**base, "map_polygon": QUAD})
    assert placed.map_polygon == [tuple(point) for point in QUAD]
    assert model.model_validate({**base, "map_polygon": None}).map_polygon is None
    for bad in (
        QUAD[:3],
        [*QUAD, [1.0, 1.0]],
        [[float("nan"), 0.0], *QUAD[1:]],
        [[float("inf"), 0.0], *QUAD[1:]],
    ):
        with pytest.raises(ValidationError):
            model.model_validate({**base, "map_polygon": bad})
```

`VehicleClass`, `api`, `pytest` and `ValidationError` are already imported there.

In `platform/backend/tests/test_slot_create.py`:

1. Replace the module docstring with:

   ```python
   """A slot added from the dashboard counts in its zone's vehicle class - spec
   2026-09-15 sections 3.4 and 3.5, and spec 2026-10-01 section 6: a slot's class
   is always its zone's.

   Pure, like the repo's other tests: create_slot only loads the zone and builds
   the row from new_slot_fields, so the rule is tested there, without a database.
   """
   ```

2. Delete the whole test `test_without_a_declared_class_the_model_default_stands`. Every zone has a
   class now (`zones.accepts` is not null).

3. Add at the end of the file:

   ```python


   def test_a_plan_position_is_kept_as_sent():
       quad = [(0.0, -5.0), (2.2, -5.0), (2.2, -4.0), (0.0, -4.0)]
       body = SlotCreate(zone_id=1, code="M1-11", map_polygon=quad)
       assert Slot(**new_slot_fields(body, Row(accepts="motorbike"))).map_polygon == quad
   ```

In `platform/backend/tests/test_lot_plan.py`:

1. Replace `from app.services.lot_plan import build_lot_map, build_lot_plan, gate_marker, plan_bounds`
   with:

   ```python
   from app.services.lot_plan import (
       build_lot_map,
       build_lot_plan,
       feature_box,
       first_point_outside,
       gate_marker,
       plan_bounds,
   )
   ```

2. Add at the end of the file:

   ```python


   def test_the_feature_box_covers_every_feature_and_is_none_without_any():
       """Spec 2026-10-01 section 7: the box a plan position must lie in."""
       assert feature_box([ROAD, LANE]) == (-6.0, 0.0, 45.0, 26.0)
       assert feature_box([]) is None


   def test_the_first_corner_outside_the_box_is_found():
       box = (0.0, 0.0, 40.0, 20.0)
       on_the_edges = [(0.0, 0.0), (40.0, 0.0), (40.0, 20.0), (0.0, 20.0)]
       assert first_point_outside(on_the_edges, box) is None
       assert first_point_outside([(1.0, 1.0), (2.0, 1.0), (512.0, 10.0), (1.0, 2.0)], box) == 2
   ```

In `platform/backend/tests/test_db_api_errors.py`, every zone is now created with a class:

1. Replace `"/api/v1/zones", json={"name": "Z1", "node_id": "nope"}, headers=headers` with
   `"/api/v1/zones", json={"name": "Z1", "node_id": "nope", "accepts": "car"}, headers=headers`.
2. The line `        zone = await client.post("/api/v1/zones", json={"name": "Z1"}, headers=headers)`
   appears twice. Replace both with:

   ```python
           zone = await client.post(
               "/api/v1/zones", json={"name": "Z1", "accepts": "car"}, headers=headers
           )
   ```

Create `platform/backend/tests/test_db_zones_api.py`:

```python
"""A zone owns its vehicle class, and a dashboard slot can be placed on the lot
plan - spec 2026-10-01 sections 6 and 7. In-process on spl_pytest
(tests/conftest.py)."""

import pytest
from sp_schemas import LotFeatureKind, VehicleClass
from sqlalchemy import select

from app.db import WorkerSessionLocal
from app.models import LotFeature, Slot

from .db_helpers import CAR, MOTO, add_slot, add_zone, api, auth_headers

pytestmark = pytest.mark.db

QUAD = [[1.0, 1.0], [3.2, 1.0], [3.2, 2.0], [1.0, 2.0]]
OFF_THE_LOT = [[1.0, 1.0], [3.2, 1.0], [512.0, 10.0], [1.0, 2.0]]


async def slot_classes(zone_id: int) -> list[VehicleClass]:
    async with WorkerSessionLocal() as db:
        query = select(Slot.accepts).where(Slot.zone_id == zone_id).order_by(Slot.code)
        return list((await db.execute(query)).scalars().all())


async def add_road() -> None:
    """One lot feature, so the box a plan position must lie in is x 0 to 40,
    z 0 to 20."""
    async with WorkerSessionLocal() as db:
        db.add(
            LotFeature(
                kind=LotFeatureKind.ROAD,
                label="Road",
                polygon=[[0.0, 0.0], [40.0, 0.0], [40.0, 20.0], [0.0, 20.0]],
            )
        )
        await db.commit()


async def test_a_zone_is_created_with_its_class(fresh_db, events):
    headers = await auth_headers()
    async with api() as client:
        created = await client.post(
            "/api/v1/zones", json={"name": "M9", "accepts": "motorbike"}, headers=headers
        )
        unclassed = await client.post("/api/v1/zones", json={"name": "M8"}, headers=headers)
        listed = await client.get("/api/v1/zones", headers=headers)

    assert created.status_code == 201, created.text
    assert created.json()["accepts"] == "motorbike"
    assert unclassed.status_code == 422
    assert [zone["accepts"] for zone in listed.json()] == ["motorbike"]


async def test_a_zone_with_active_slots_keeps_its_class(fresh_db, events):
    headers = await auth_headers()
    zone_id = await add_zone("M9", accepts=MOTO)
    await add_slot(zone_id, "M9-01")
    await add_slot(zone_id, "M9-02")
    async with api() as client:
        reclassed = await client.patch(
            f"/api/v1/zones/{zone_id}", json={"accepts": "car"}, headers=headers
        )
        nulled = await client.patch(
            f"/api/v1/zones/{zone_id}", json={"accepts": None}, headers=headers
        )
        renamed = await client.patch(
            f"/api/v1/zones/{zone_id}",
            json={"accepts": "motorbike", "name": "M9b"},
            headers=headers,
        )

    assert (reclassed.status_code, reclassed.json()["detail"]) == (
        409, "Zone M9 has 2 active slots; deactivate them first"
    )
    assert nulled.status_code == 422
    assert renamed.status_code == 200, renamed.text
    assert await slot_classes(zone_id) == [MOTO, MOTO]


async def test_a_class_change_reclasses_the_zones_inactive_slots(fresh_db, events):
    headers = await auth_headers()
    zone_id = await add_zone("M9", accepts=MOTO)
    await add_slot(zone_id, "M9-01", active=False)
    await add_slot(zone_id, "M9-02", active=False)
    async with api() as client:
        reclassed = await client.patch(
            f"/api/v1/zones/{zone_id}", json={"accepts": "car"}, headers=headers
        )
        created = await client.post(
            "/api/v1/slots", json={"zone_id": zone_id, "code": "M9-03"}, headers=headers
        )
        back = await client.patch(
            f"/api/v1/zones/{zone_id}", json={"accepts": "motorbike"}, headers=headers
        )

    assert reclassed.status_code == 200, reclassed.text
    assert reclassed.json()["accepts"] == "car"
    assert created.json()["accepts"] == "car"
    assert (back.status_code, back.json()["detail"]) == (
        409, "Zone M9 has 1 active slot; deactivate it first"
    )
    assert await slot_classes(zone_id) == [CAR, CAR, CAR]


async def test_a_plan_position_inside_the_lot_is_saved_and_can_be_cleared(fresh_db, events):
    headers = await auth_headers()
    await add_road()
    zone_id = await add_zone("M9")
    async with api() as client:
        created = await client.post(
            "/api/v1/slots",
            json={"zone_id": zone_id, "code": "M9-01", "map_polygon": QUAD},
            headers=headers,
        )
        slot_id = created.json()["id"]
        cleared = await client.patch(
            f"/api/v1/slots/{slot_id}", json={"map_polygon": None}, headers=headers
        )
        moved = await client.patch(
            f"/api/v1/slots/{slot_id}", json={"map_polygon": OFF_THE_LOT}, headers=headers
        )
        refused = await client.post(
            "/api/v1/slots",
            json={"zone_id": zone_id, "code": "M9-02", "map_polygon": OFF_THE_LOT},
            headers=headers,
        )
        three = await client.patch(
            f"/api/v1/slots/{slot_id}", json={"map_polygon": QUAD[:3]}, headers=headers
        )

    assert created.status_code == 201, created.text
    assert created.json()["map_polygon"] == QUAD
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["map_polygon"] is None
    off = "Point 3 (512.0, 10.0) is outside the lot (x 0.0 to 40.0, z 0.0 to 20.0)"
    assert (moved.status_code, moved.json()["detail"]) == (422, off)
    assert (refused.status_code, refused.json()["detail"]) == (422, off)
    assert three.status_code == 422


async def test_without_lot_features_only_the_shape_is_checked(fresh_db, events):
    headers = await auth_headers()
    zone_id = await add_zone("M9")
    far = [[500.0, 500.0], [502.2, 500.0], [502.2, 501.0], [500.0, 501.0]]
    async with api() as client:
        created = await client.post(
            "/api/v1/slots",
            json={"zone_id": zone_id, "code": "M9-01", "map_polygon": far},
            headers=headers,
        )
    assert created.status_code == 201, created.text
```

In `platform/backend/tests/test_db_races.py`:

1. Add `CAR` to the `from .db_helpers import (…)` list, and `Slot` to the
   `from app.models import …` line. Then run `RUFF check --no-cache --fix` on the file.

2. Add at the end of the file:

   ```python


   # --- 15: a slot created in a zone being re-classed ----------------------------


   async def test_a_slot_created_in_a_zone_being_reclassed_takes_the_new_class(fresh_db, events):
       """create_slot reads its zone FOR SHARE, so it waits for the class change
       and then takes the zone's new class, where it used to take the old one and
       leave a motorbike bay in a car zone (spec 2026-10-01 section 8)."""
       headers = await auth_headers()
       zone_id = await add_zone("Z9", accepts=MOTO)
       async with WorkerSessionLocal() as holder:
           query = select(Zone).where(Zone.id == zone_id).with_for_update()
           (await holder.execute(query)).scalars().one().accepts = CAR
           await holder.flush()
           holder_pid = await backend_pid(holder)
           async with api() as client:
               post = client.post(
                   "/api/v1/slots", json={"zone_id": zone_id, "code": "Z9-01"}, headers=headers
               )
               create = asyncio.create_task(post)
               await wait_until_blocked_by(holder_pid)
               await holder.commit()
               response = await create

       assert response.status_code == 201, response.text
       assert response.json()["accepts"] == "car"


   # --- 16: a class change against a slot being created -------------------------


   async def test_a_class_change_waits_for_a_slot_being_created_in_the_zone(fresh_db, events):
       """patch_zone locks the zone FOR UPDATE before it counts the active slots,
       so it waits for a slot create holding the zone FOR SHARE, then counts that
       slot: 409, where the zone used to change class under an active slot."""
       headers = await auth_headers()
       zone_id = await add_zone("Z9", accepts=MOTO)
       async with WorkerSessionLocal() as holder:
           await holder.execute(select(Zone).where(Zone.id == zone_id).with_for_update(read=True))
           holder.add(Slot(zone_id=zone_id, code="Z9-01", accepts=MOTO))
           await holder.flush()
           holder_pid = await backend_pid(holder)
           async with api() as client:
               patch = client.patch(
                   f"/api/v1/zones/{zone_id}", json={"accepts": "car"}, headers=headers
               )
               reclass = asyncio.create_task(patch)
               await wait_until_blocked_by(holder_pid)
               await holder.commit()
               response = await reclass

       assert (response.status_code, response.json()["detail"]) == (
           409, "Zone Z9 has 1 active slot; deactivate it first"
       )
   ```

- [ ] **Step 2: Run the tests to see them fail**

Run: `CHECK --only schemas-tests,backend-tests,db`
Expected: all three FAIL. `schemas-tests`: a zone without a class validates, and `map_polygon` is
not a field. `backend-tests`: `feature_box` cannot be imported. `db`: the zone routes return no
`accepts` and change a class freely, `map_polygon` is ignored, and race cases 15 and 16 fail.

- [ ] **Step 3: The contract**

In `platform/shared/sp_schemas/sp_schemas/api.py`:

1. Replace `from typing import Generic, TypeVar` with `from typing import Annotated, Generic, TypeVar`,
   and `from pydantic import BaseModel, ConfigDict, Field, model_validator` with
   `from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator`.

2. Replace the classes `ZoneOut`, `ZoneCreate` and `ZonePatch` with:

   ```python
   class ZoneOut(APIModel):
       id: int
       name: str
       camera_url: str | None
       node_id: str | None
       calibration_frame_ref: str | None
       #: Every slot in the zone has this class (spec 2026-10-01 section 6).
       accepts: VehicleClass
       slot_count: int = 0
       created_at: datetime


   class ZoneCreate(APIModel):
       name: str = Field(min_length=1, max_length=64)
       camera_url: str | None = None
       node_id: str | None = None
       #: Required: a zone's class is never guessed (spec 2026-10-01 section 6).
       accepts: VehicleClass


   class ZonePatch(APIModel):
       name: str | None = Field(default=None, min_length=1, max_length=64)
       camera_url: str | None = None
       node_id: str | None = None
       calibration_frame_ref: str | None = None
       accepts: VehicleClass | None = Field(
           default=None,
           description="Refused with 409 while the zone has active slots; re-classes its "
           "inactive ones (spec 2026-10-01 section 6).",
       )

       @field_validator("accepts")
       @classmethod
       def _a_class_is_never_null(cls, value: VehicleClass | None) -> VehicleClass:
           """Leave the field out to keep the class: zones.accepts is not null."""
           if value is None:
               raise ValueError("accepts cannot be null; leave it out to keep the zone's class")
           return value
   ```

3. Directly above `class SlotCreate(APIModel):`, add:

   ```python
   #: A lot-plan coordinate in metres: finite, never NaN or infinity.
   PlanCoordinate = Annotated[float, Field(allow_inf_nan=False)]
   #: A bay on the lot plan: exactly four [x, z] corners in metres, the shape every
   #: seeded bay has (spec 2026-10-01 section 7).
   PlanQuad = Annotated[
       list[tuple[PlanCoordinate, PlanCoordinate]], Field(min_length=4, max_length=4)
   ]


   ```

4. In `class SlotCreate`, below `    is_active: bool = True`, add:

   ```python
       #: Where the bay is drawn on the lot plan. The route refuses a corner outside
       #: the lot's features.
       map_polygon: PlanQuad | None = None
   ```

5. In `class SlotPatch`, below `    is_active: bool | None = None`, add:

   ```python
       #: An explicit null takes the slot off the lot plan.
       map_polygon: PlanQuad | None = None
   ```

- [ ] **Step 4: The feature box**

In `platform/backend/app/services/lot_plan.py`, directly below the function `plan_bounds`, add:

```python


def feature_box(features) -> tuple[float, float, float, float] | None:
    """(min_x, min_z, max_x, max_z) of every lot feature's points, or None when
    the lot has no features yet: the box a plan position must lie in (spec
    2026-10-01 section 7). The plan's own bounds grow to fit its slots, so they
    cannot be the check."""
    points = [point for feature in features for point in feature.polygon]
    return plan_bounds(points) if points else None


def first_point_outside(
    points: Sequence[Sequence[float]], box: tuple[float, float, float, float]
) -> int | None:
    """The index of the first point outside the box, or None. A point on an
    edge is inside."""
    min_x, min_z, max_x, max_z = box
    for index, (x, z) in enumerate(points):
        if not (min_x <= x <= max_x and min_z <= z <= max_z):
            return index
    return None
```

- [ ] **Step 5: The routes**

In `platform/backend/app/api/v1/zones.py`:

1. Replace `from sqlalchemy import func, select` with `from sqlalchemy import func, select, update`,
   and `from ...services.config_push import publish_zone_config` with:

   ```python
   from ...services import availability
   from ...services.config_push import publish_zone_config
   ```

2. Replace the whole function `patch_zone` (from its `@router.patch` line to its `return` line) with:

   ```python
   async def _refuse_a_class_change_with_active_slots(session, zone: Zone) -> None:
       """409 while the zone has active slots: a slot's class is always its zone's
       (spec 2026-10-01 section 6), and an active slot's class cannot change under
       its counts."""
       active = (
           await session.execute(
               select(func.count())
               .select_from(Slot)
               .where(Slot.zone_id == zone.id, Slot.is_active.is_(True))
           )
       ).scalar_one()
       if active == 1:
           raise HTTPException(
               status.HTTP_409_CONFLICT, f"Zone {zone.name} has 1 active slot; deactivate it first"
           )
       if active:
           raise HTTPException(
               status.HTTP_409_CONFLICT,
               f"Zone {zone.name} has {active} active slots; deactivate them first",
           )


   @router.patch("/{zone_id}", response_model=ZoneOut)
   async def patch_zone(
       zone_id: int,
       body: ZonePatch,
       session: DbSession,
       user: RequireOperator,
       request: Request,
   ) -> ZoneOut:
       """Rename, rewire or re-class a zone.

       The node is checked first and the zone locked FOR UPDATE after it - node,
       then zone, then slot is the one lock order (spec 2026-10-01 section 8). A
       slot create reads the zone FOR SHARE, so a class change waits for it and
       then counts it. A class change is refused while the zone has active slots,
       and re-classes its inactive ones in the same transaction (section 6).
       """
       changes = body.model_dump(exclude_unset=True)
       await require_node(session, changes.get("node_id"))
       zone = (
           await session.execute(
               select(Zone)
               .where(Zone.id == zone_id)
               .with_for_update()
               .execution_options(populate_existing=True)
           )
       ).scalars().first()
       if zone is None:
           raise HTTPException(status.HTTP_404_NOT_FOUND, "Zone not found")
       reclassed = "accepts" in changes and changes["accepts"] != zone.accepts
       if reclassed:
           await _refuse_a_class_change_with_active_slots(session, zone)
           await session.execute(
               update(Slot).where(Slot.zone_id == zone_id).values(accepts=changes["accepts"])
           )
       for key, value in changes.items():
           setattr(zone, key, value)
       await audit(session, user, "zone.patch", "zone", zone_id, changes, request)
       await session.commit()
       await publish_zone_config(session, zone_id)
       if reclassed:
           await availability.refresh(session)
       return ZoneOut.model_validate(zone)
   ```

`create_zone` needs no change: `Zone(**body.model_dump())` now carries `accepts`.

In `platform/backend/app/api/v1/slots.py`:

1. Replace `from ...models import Slot, SlotEvent, SlotStateRow, Zone` with
   `from ...models import LotFeature, Slot, SlotEvent, SlotStateRow, Zone`, and
   `from ...services import availability` with `from ...services import availability, lot_plan`.
   Add `from ..errors import UNPROCESSABLE` below the `from ..deps import …` line.

2. Replace the whole function `new_slot_fields` with:

   ```python
   def new_slot_fields(body: SlotCreate, zone: Zone) -> dict:
       """The columns a slot added from the dashboard is created with: the
       request, plus its zone's vehicle class. A slot's class is always its
       zone's (spec 2026-10-01 section 6), so SlotCreate has none of its own.
       Before plan 2a every such slot took the model default, car, and the
       board's per-class counts put a new M1 bay among the cars (spec 2026-09-15
       sections 3.4 and 3.5)."""
       return {**body.model_dump(), "accepts": VehicleClass(zone.accepts)}
   ```

3. Directly below the function `_refuse_a_taken_code`, add:

   ```python


   async def _refuse_a_point_off_the_lot(session: DbSession, map_polygon) -> None:
       """422 naming the first corner outside the lot: outside the bounding box of
       the lot's features (spec 2026-10-01 section 7). The plan's own bounds grow
       to fit its slots, so a typo would otherwise shrink the whole drawing rather
       than be refused. With no features yet, only the model's shape check
       applies."""
       if not map_polygon:
           return
       features = (await session.execute(select(LotFeature))).scalars().all()
       box = lot_plan.feature_box(features)
       if box is None:
           return
       index = lot_plan.first_point_outside(map_polygon, box)
       if index is None:
           return
       x, z = map_polygon[index]
       min_x, min_z, max_x, max_z = box
       raise HTTPException(
           UNPROCESSABLE,
           f"Point {index + 1} ({x:.1f}, {z:.1f}) is outside the lot "
           f"(x {min_x:.1f} to {max_x:.1f}, z {min_z:.1f} to {max_z:.1f})",
       )
   ```

4. In `create_slot`, replace the docstring and the lines down to `    slot = Slot(**new_slot_fields(body, zone))`
   with:

   ```python
       """Adding slot 11 is this call plus a polygon - never a code change (NFR-10).

       The node, the zone, the code and the plan position are checked first, so
       each refusal names what is wrong (spec 2026-09-26 section 5.1); a change
       saved at the same moment is the error net's 409 (section 5.2). The node is
       locked before the zone - the one lock order (spec 2026-10-01 section 8) -
       and the zone is read FOR SHARE, so a class change either waits for this
       slot or this slot takes the new class.
       """
       await require_node(session, body.sonar_node_id)
       zone = (
           await session.execute(
               select(Zone)
               .where(Zone.id == body.zone_id)
               .with_for_update(read=True)
               .execution_options(populate_existing=True)
           )
       ).scalars().first()
       if zone is None:
           raise HTTPException(status.HTTP_404_NOT_FOUND, f"Zone {body.zone_id} not found")
       await _refuse_a_taken_code(session, body.code)
       await _refuse_a_point_off_the_lot(session, body.map_polygon)
       slot = Slot(**new_slot_fields(body, zone))
   ```

5. In `patch_slot`, directly below the block Task 3 added

   ```python
       if "sonar_node_id" in changes or reactivating:
           await require_node(session, node_id)
   ```

   add:

   ```python
       if "map_polygon" in changes:
           await _refuse_a_point_off_the_lot(session, changes["map_polygon"])
   ```

Then run `RUFF check --no-cache --fix` on every Python file this task touched.

- [ ] **Step 6: Regenerate `api.d.ts`**

Run `REGEN`. Its diff adds `accepts` to the three zone schemas and `map_polygon` to `SlotCreate`
and `SlotPatch`.

- [ ] **Step 7: Run the tests**

Run: `CHECK --only lint,schemas-tests,backend-tests,contract,db`
Expected: all five pass.
- `schemas-tests`: four more pass than the base.
- `backend-tests`: two more pass than after Task 5. `test_slot_create.py` lost one test and gained
  one.
- `contract`: `api.d.ts: matches`.
- `db`: seven more pass than after Task 5: five in `test_db_zones_api.py`, and race cases 15 and 16.

- [ ] **Step 8: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4 add platform/shared/sp_schemas/sp_schemas/api.py platform/shared/sp_schemas/tests/test_api_models.py platform/backend/app/api/v1/zones.py platform/backend/app/api/v1/slots.py platform/backend/app/services/lot_plan.py platform/backend/tests/test_slot_create.py platform/backend/tests/test_lot_plan.py platform/backend/tests/test_db_api_errors.py platform/backend/tests/test_db_zones_api.py platform/backend/tests/test_db_races.py platform/frontend/src/types/api.d.ts
git -C D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4 commit -m "feat: a zone owns its vehicle class, and a dashboard slot can be placed on the plan" -m "Spec 2026-10-01 sections 6, 7 and 8. ZoneCreate requires accepts; a zone with active slots cannot change class, and a change re-classes its inactive slots, under a zone lock that a slot create's FOR SHARE meets. SlotCreate and SlotPatch take map_polygon, four finite points, refused with a 422 naming the first corner outside the lot's features; an explicit null takes a slot off the plan. Race cases 15 and 16." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---
### Task 7: Nodes in the dashboard

Spec §4 (the frontend's half) and §2.1 (retire and restore from Devices).

**Files:**
- Create: `platform/frontend/src/lib/node-status.ts`
- Create: `platform/frontend/tests/node-status.test.ts`
- Modify: `platform/frontend/src/lib/types.ts` (`Node`)
- Modify: `platform/frontend/src/app/admin/devices/page.tsx`
- Modify: `platform/frontend/src/app/admin/page.tsx` (the Nodes card)

**Interfaces:**
- Consumes: `NodeOut.retired_at`, `GET /api/v1/nodes?include_retired=true`, and
  `POST /api/v1/nodes/{id}/retire` and `…/restore` (Task 3).
- Produces: `src/lib/node-status.ts`: `NodeStatus`, `nodeStatus(node)`, `STATUS_LABEL`,
  `STATUS_TONE`, `countStatuses(nodes)`, `nodeSummary(counts)`.

- [ ] **Step 1: Write the failing test**

Create `platform/frontend/tests/node-status.test.ts`:

```ts
/**
 * A node's state as the dashboard shows it - spec 2026-10-01 section 4.
 *
 * Run from platform/frontend:
 *   node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON --test "tests/*.test.ts"
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import { countStatuses, nodeStatus, nodeSummary } from "../src/lib/node-status.ts";

const seen = "2026-10-01T08:00:00Z";

test("a node that has never sent a heartbeat is not seen yet, not offline", () => {
  assert.equal(nodeStatus({ online: false, last_seen: null, retired_at: null }), "not_seen");
  assert.equal(nodeStatus({ online: false, last_seen: seen, retired_at: null }), "offline");
  assert.equal(nodeStatus({ online: true, last_seen: seen, retired_at: null }), "online");
});

test("retired wins over every other state", () => {
  assert.equal(nodeStatus({ online: true, last_seen: seen, retired_at: seen }), "retired");
  assert.equal(nodeStatus({ online: false, last_seen: null, retired_at: seen }), "retired");
});

test("the summary counts offline and not-seen nodes apart, and never retired ones", () => {
  const nodes = [
    { online: false, last_seen: seen, retired_at: null },
    { online: false, last_seen: null, retired_at: null },
    { online: true, last_seen: seen, retired_at: null },
    { online: false, last_seen: seen, retired_at: seen },
  ];
  assert.equal(nodeSummary(countStatuses(nodes)), "1 offline · 1 not seen yet");
  assert.equal(nodeSummary(countStatuses(nodes.slice(1))), "1 not seen yet");
  assert.equal(nodeSummary(countStatuses(nodes.slice(2))), "all online");
});
```

- [ ] **Step 2: Run it to see it fail**

Run: `CHECK --only frontend`
Expected: FAIL. `tsc` cannot find `../src/lib/node-status.ts`.

- [ ] **Step 3: The helper and the type**

Create `platform/frontend/src/lib/node-status.ts`:

```ts
/**
 * A node's state as the dashboard shows it - spec 2026-10-01 section 4.
 *
 * A node that has never sent a heartbeat (last_seen null) is neither online
 * nor offline: it is "not seen yet", and is not counted as offline - the entrance
 * LED board was, for good, before this. A retired node is shown only on request.
 * Pure, so tests/node-status.test.ts runs it under Node's own test runner.
 */

import type { Node } from "@/lib/types";

export type NodeStatus = "online" | "offline" | "not_seen" | "retired";

type NodeFacts = Pick<Node, "online" | "last_seen" | "retired_at">;

export function nodeStatus(node: NodeFacts): NodeStatus {
  if (node.retired_at) return "retired";
  if (node.online) return "online";
  return node.last_seen === null ? "not_seen" : "offline";
}

export const STATUS_LABEL: Record<NodeStatus, string> = {
  online: "online",
  offline: "offline",
  not_seen: "not seen yet",
  retired: "retired",
};

export const STATUS_TONE: Record<NodeStatus, "green" | "red" | "slate"> = {
  online: "green",
  offline: "red",
  not_seen: "slate",
  retired: "slate",
};

export function countStatuses(nodes: NodeFacts[]): Record<NodeStatus, number> {
  const counts: Record<NodeStatus, number> = { online: 0, offline: 0, not_seen: 0, retired: 0 };
  for (const node of nodes) counts[nodeStatus(node)] += 1;
  return counts;
}

/** The Devices header: "1 offline · 1 not seen yet", either part alone, or "all online". */
export function nodeSummary(counts: Record<NodeStatus, number>): string {
  const parts: string[] = [];
  if (counts.offline > 0) parts.push(`${counts.offline} offline`);
  if (counts.not_seen > 0) parts.push(`${counts.not_seen} not seen yet`);
  return parts.length > 0 ? parts.join(" · ") : "all online";
}
```

In `platform/frontend/src/lib/types.ts`, in `interface Node`, below `  created_at: string;`, add:

```ts
  /** Set when an admin retired the node (spec 2026-10-01 section 2.1). */
  retired_at: string | null;
```

- [ ] **Step 4: The Devices page**

Replace `platform/frontend/src/app/admin/devices/page.tsx` with:

```tsx
"use client";

/**
 * Device inventory - doc 06 section 7.6, FR-8.6. Nodes needing attention sort
 * first: offline, then not seen yet, then online - the API's order. Retired
 * nodes hide behind a toggle, and admins retire and restore nodes here (spec
 * 2026-10-01 sections 2.1 and 4).
 */

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Line, LineChart, ResponsiveContainer, Tooltip, YAxis } from "recharts";

import { api, can, tokens } from "@/lib/api";
import { fmtAge, fmtDateTime } from "@/lib/format";
import {
  STATUS_LABEL,
  STATUS_TONE,
  countStatuses,
  nodeStatus,
  nodeSummary,
} from "@/lib/node-status";
import { Badge, Button, Card, ErrorNote, Sheet, Spinner, Table } from "@/components/ui";
import type { Node } from "@/lib/types";

interface HealthPoint {
  ts: string;
  online: boolean;
  cpu_pct: number | null;
  mem_pct: number | null;
  temp_c: number | null;
  rssi: number | null;
}

export default function DevicesPage() {
  const user = tokens.user();
  const queryClient = useQueryClient();
  const [selected, setSelected] = useState<Node | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [showRetired, setShowRetired] = useState(false);

  // Retired nodes are always fetched, so the toggle can say how many there are.
  const nodes = useQuery({
    queryKey: ["nodes", "with-retired"],
    queryFn: () => api.get<Node[]>("/api/v1/nodes?include_retired=true"),
    refetchInterval: 15_000,
  });

  const health = useQuery({
    queryKey: ["node-health", selected?.id],
    queryFn: () => api.get<HealthPoint[]>(`/api/v1/nodes/${selected!.id}/health?hours=24`),
    enabled: Boolean(selected),
  });

  const restart = async (nodeId: string) => {
    try {
      const result = await api.post<{ detail: string }>(`/api/v1/nodes/${nodeId}/restart`);
      setNote(result.detail);
    } catch (exc) {
      setNote(exc instanceof Error ? exc.message : "Restart failed");
    }
  };

  const changeRetirement = async (node: Node, action: "retire" | "restore") => {
    if (
      action === "retire" &&
      !window.confirm(
        `Retire ${node.id}? It leaves this list and the offline counts. Its health history is kept.`,
      )
    ) {
      return;
    }
    try {
      await api.post<Node>(`/api/v1/nodes/${node.id}/${action}`);
      setNote(
        action === "retire"
          ? `${node.id} retired.`
          : `${node.id} restored. It shows online again at its next heartbeat.`,
      );
      await queryClient.invalidateQueries({ queryKey: ["nodes"] });
    } catch (exc) {
      setNote(exc instanceof Error ? exc.message : `Could not ${action} ${node.id}`);
    }
  };

  if (nodes.isLoading) return <Spinner />;
  if (nodes.error) return <ErrorNote error={nodes.error} />;

  const all = nodes.data ?? [];
  const active = all.filter((node) => !node.retired_at);
  const retiredCount = all.length - active.length;
  const counts = countStatuses(active);
  const shown = showRetired ? all : active;
  const summaryTone =
    counts.offline > 0
      ? "text-rose-600 dark:text-rose-400"
      : counts.not_seen > 0
        ? "text-slate-600 dark:text-slate-300"
        : "text-emerald-600 dark:text-emerald-400";

  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900 dark:text-slate-100">Devices</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            {active.length} node(s) · <span className={summaryTone}>{nodeSummary(counts)}</span>
          </p>
        </div>
        {retiredCount > 0 && (
          <Button size="sm" onClick={() => setShowRetired((value) => !value)}>
            {showRetired ? "Hide retired" : `Show retired (${retiredCount})`}
          </Button>
        )}
      </header>

      {note && (
        <p className="rounded-lg bg-sky-50 px-3 py-2 text-sm text-sky-800 dark:bg-sky-950/40 dark:text-sky-300">
          {note}
        </p>
      )}

      <Card>
        <Table
          head={["Node", "Kind", "State", "Last seen", "Firmware", "IP", "CPU", "Mem", "Temp", "RSSI", ""]}
        >
          {shown.map((node) => {
            const status = nodeStatus(node);
            const retired = status === "retired";
            return (
              <tr
                key={node.id}
                className={[
                  "cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-800/60",
                  retired ? "opacity-60" : "",
                ].join(" ")}
                onClick={() => setSelected(node)}
              >
                <td className="px-3 py-2 font-mono font-medium">{node.id}</td>
                <td className="px-3 py-2">{node.kind}</td>
                <td className="px-3 py-2">
                  <Badge tone={STATUS_TONE[status]}>
                    {retired ? `Retired ${fmtDateTime(node.retired_at)}` : STATUS_LABEL[status]}
                  </Badge>
                </td>
                <td className="px-3 py-2 whitespace-nowrap">
                  {node.last_seen ? (
                    <>
                      {fmtDateTime(node.last_seen)}
                      <span className="ml-1 text-xs text-slate-500">
                        ({fmtAge(node.age_s ?? Infinity)} ago)
                      </span>
                    </>
                  ) : (
                    "—"
                  )}
                </td>
                <td className="px-3 py-2">{node.fw_version ?? "—"}</td>
                <td className="px-3 py-2">{node.ip ?? "—"}</td>
                <td className="px-3 py-2 tabular-nums">
                  {node.cpu_pct !== null ? `${node.cpu_pct.toFixed(0)} %` : "—"}
                </td>
                <td className="px-3 py-2 tabular-nums">
                  {node.mem_pct !== null ? `${node.mem_pct.toFixed(0)} %` : "—"}
                </td>
                <td className="px-3 py-2 tabular-nums">
                  {node.temp_c !== null ? `${node.temp_c.toFixed(0)} °C` : "—"}
                </td>
                <td className="px-3 py-2 tabular-nums">{node.rssi ?? "—"}</td>
                {/* The actions must not also open the health sheet. */}
                <td className="px-3 py-2" onClick={(event) => event.stopPropagation()}>
                  <div className="flex gap-1.5">
                    {!retired && can(user?.role, "operator") && (
                      <Button
                        size="sm"
                        onClick={() => {
                          void restart(node.id);
                        }}
                      >
                        Restart
                      </Button>
                    )}
                    {can(user?.role, "admin") && (
                      <Button
                        size="sm"
                        onClick={() => {
                          void changeRetirement(node, retired ? "restore" : "retire");
                        }}
                      >
                        {retired ? "Restore" : "Retire"}
                      </Button>
                    )}
                  </div>
                </td>
              </tr>
            );
          })}
        </Table>
      </Card>

      <Sheet open={Boolean(selected)} onClose={() => setSelected(null)} title={selected?.id ?? ""}>
        {selected && (
          <div className="space-y-4">
            <p className="text-sm text-slate-500">
              {selected.kind} · registered {fmtDateTime(selected.created_at)}
            </p>
            {health.isLoading ? (
              <Spinner />
            ) : (health.data ?? []).length === 0 ? (
              <p className="text-sm text-slate-500">No health samples in the last 24 h.</p>
            ) : (
              <>
                <Sparkline data={health.data!} field="cpu_pct" label="CPU %" colour="#0EA5E9" />
                <Sparkline data={health.data!} field="mem_pct" label="Memory %" colour="#8B5CF6" />
                <Sparkline data={health.data!} field="temp_c" label="Temperature °C" colour="#F97316" />
                <Sparkline data={health.data!} field="rssi" label="RSSI dBm" colour="#10B981" />
              </>
            )}
          </div>
        )}
      </Sheet>
    </div>
  );
}

function Sparkline({
  data,
  field,
  label,
  colour,
}: {
  data: HealthPoint[];
  field: keyof HealthPoint;
  label: string;
  colour: string;
}) {
  return (
    <div>
      <p className="mb-1 text-xs font-medium text-slate-600 dark:text-slate-300">{label}</p>
      <div className="h-24">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data}>
            <YAxis hide domain={["auto", "auto"]} />
            <Tooltip
              labelFormatter={(_, payload) =>
                payload?.[0] ? fmtDateTime(String(payload[0].payload.ts)) : ""
              }
            />
            <Line
              type="monotone"
              dataKey={field as string}
              stroke={colour}
              dot={false}
              strokeWidth={1.5}
              isAnimationActive={false}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
```

`Sparkline` is unchanged from today's file.

- [ ] **Step 5: The overview's node dots**

In `platform/frontend/src/app/admin/page.tsx`:

1. Add `import { nodeStatus, type NodeStatus } from "@/lib/node-status";` below
   `import { coalesce } from "@/lib/coalesce";`.

2. Below the line `const LIVE_REFETCH_MS = 1000;`, add:

   ```tsx

   /** A node dot's colours. GET /api/v1/nodes leaves retired nodes out, and a
    * node never seen is grey, not red (spec 2026-10-01 section 4). */
   const NODE_CHIP: Record<NodeStatus, { chip: string; dot: string }> = {
     online: {
       chip: "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-300",
       dot: "bg-emerald-500",
     },
     offline: {
       chip: "bg-rose-100 text-rose-800 dark:bg-rose-900/40 dark:text-rose-300",
       dot: "bg-rose-500",
     },
     not_seen: {
       chip: "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300",
       dot: "bg-slate-400",
     },
     retired: {
       chip: "bg-slate-100 text-slate-500 dark:bg-slate-800 dark:text-slate-400",
       dot: "bg-slate-300",
     },
   };
   ```

3. In the `<Card title="Nodes">`, replace the whole `{(nodes.data ?? []).map((node) => ( … ))}`
   expression (from `{(nodes.data ?? []).map((node) => (` down to its closing `))}`, just above
   `{(nodes.data ?? []).length === 0 && (`) with:

   ```tsx
                 {(nodes.data ?? []).map((node) => {
                   const status = nodeStatus(node);
                   return (
                     <span
                       key={node.id}
                       title={
                         status === "not_seen"
                           ? `${node.kind} · not seen yet`
                           : `${node.kind} · last seen ${fmtDateTime(node.last_seen)}`
                       }
                       className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs ${NODE_CHIP[status].chip}`}
                     >
                       <span className={`h-1.5 w-1.5 rounded-full ${NODE_CHIP[status].dot}`} />
                       {node.id}
                       {status !== "not_seen" && (
                         <span className="opacity-60">{fmtAge(node.age_s ?? Infinity)}</span>
                       )}
                     </span>
                   );
                 })}
   ```

- [ ] **Step 6: Run the checks**

Run: `CHECK --only frontend`
Expected: pass. `tsc` is clean, and the node tests pass: three more than the base (27).

- [ ] **Step 7: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4 add platform/frontend/src/lib/node-status.ts platform/frontend/tests/node-status.test.ts platform/frontend/src/lib/types.ts platform/frontend/src/app/admin/devices/page.tsx platform/frontend/src/app/admin/page.tsx
git -C D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4 commit -m "feat: Devices shows nodes not seen yet and retired ones, and admins retire and restore" -m "Spec 2026-10-01 sections 2.1 and 4. A node that has never sent a heartbeat is 'not seen yet', grey, and no longer counted offline; the summary counts offline and not-seen nodes apart. Retired nodes hide behind a toggle that shows their count. The overview's node dots follow the same states." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 8: Review and the session drawer read the stored card facts

Spec §5.3 (the frontend's half).

**Files:**
- Create: `platform/frontend/src/lib/review-badges.ts`
- Create: `platform/frontend/tests/review-badges.test.ts`
- Modify: `platform/frontend/src/lib/types.ts` (`ParkingSession`)
- Modify: `platform/frontend/src/app/admin/review/page.tsx`
- Modify: `platform/frontend/src/components/session-sheet.tsx`

**Interfaces:**
- Consumes: `SessionOut.tag_plate` and `SessionOut.tag_mismatch` (Task 5).
- Produces: `src/lib/review-badges.ts`: `ReviewBadges`, `reviewBadges(session)`.

- [ ] **Step 1: Write the failing test**

Create `platform/frontend/tests/review-badges.test.ts`:

```ts
/**
 * Which mismatch badges the Review page shows - spec 2026-10-01 section 5.3.
 *
 * Run from platform/frontend:
 *   node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON --test "tests/*.test.ts"
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import { reviewBadges } from "../src/lib/review-badges.ts";

const quiet = { mismatch_flag: false, status: "open", plate_out: null, tag_mismatch: false } as const;
const none = { barrierHeld: false, tagOnAnotherVehicle: false, plainMismatch: false };

test("the tag badge is the engine's stored verdict", () => {
  assert.deepEqual(reviewBadges({ ...quiet, mismatch_flag: true, tag_mismatch: true }), {
    ...none,
    tagOnAnotherVehicle: true,
  });
});

test("a misread the engine accepted shows no badge", () => {
  // The page used to compare plate_in with the tag's plate as strings, and
  // flagged a single confusable character the engine had accepted.
  assert.deepEqual(reviewBadges(quiet), none);
});

test("an exit plate that mismatched holds the barrier, and is no plain mismatch too", () => {
  assert.deepEqual(reviewBadges({ ...quiet, mismatch_flag: true, plate_out: "59F1-999.99" }), {
    ...none,
    barrierHeld: true,
  });
});

test("a mismatch left after a manual release is a plain mismatch", () => {
  const released = { ...quiet, mismatch_flag: true, status: "closed", plate_out: "59F1-999.99" } as const;
  assert.deepEqual(reviewBadges(released), { ...none, plainMismatch: true });
});

test("no session, no badge", () => {
  assert.deepEqual(reviewBadges(undefined), none);
});
```

- [ ] **Step 2: Run it to see it fail**

Run: `CHECK --only frontend`
Expected: FAIL. `tsc` cannot find `../src/lib/review-badges.ts`.

- [ ] **Step 3: The helper, the type and the pages**

Create `platform/frontend/src/lib/review-badges.ts`:

```ts
/**
 * Which mismatch badges the Review page shows for a session - spec 2026-10-01
 * section 5.3.
 *
 * "Tag on another vehicle" is the engine's own verdict, stored on the session
 * at entry (tag_mismatch, from plates_match). The page used to compare two
 * display plates as strings, which flagged a misread the engine had accepted
 * (2b follow-ups section 3). Pure, so tests/review-badges.test.ts runs it under
 * Node's own test runner.
 */

import type { ParkingSession } from "@/lib/types";

type Facts = Pick<ParkingSession, "mismatch_flag" | "status" | "plate_out" | "tag_mismatch">;

export interface ReviewBadges {
  /** An exit plate mismatched: the barrier is held until a manual release. */
  barrierHeld: boolean;
  /** The registered tag entered on a vehicle that is not its own. */
  tagOnAnotherVehicle: boolean;
  /** Any other mismatch_flag, e.g. one left after a manual release. */
  plainMismatch: boolean;
}

export function reviewBadges(session: Facts | undefined): ReviewBadges {
  if (!session) return { barrierHeld: false, tagOnAnotherVehicle: false, plainMismatch: false };
  const barrierHeld =
    session.mismatch_flag && session.status === "open" && Boolean(session.plate_out);
  const tagOnAnotherVehicle = session.tag_mismatch;
  return {
    barrierHeld,
    tagOnAnotherVehicle,
    plainMismatch: session.mismatch_flag && !barrierHeld && !tagOnAnotherVehicle,
  };
}
```

In `platform/frontend/src/lib/types.ts`, in `interface ParkingSession`, replace

```ts
  card_kind: CardKind | null;
  /** A registered tag's plate: what an exit plate is checked against. */
  registered_plate: string | null;
```

with:

```ts
  /** Stored when the card was read at entry (spec 2026-10-01 section 5). */
  card_kind: CardKind | null;
  /** The registered tag's plate as it was at entry. */
  tag_plate: string | null;
  /** The engine's verdict at entry: the tag's plate failed plates_match against plate_in. */
  tag_mismatch: boolean;
```

In `platform/frontend/src/app/admin/review/page.tsx`:

1. Add `import { reviewBadges } from "@/lib/review-badges";` below
   `import { fmtDateTime, labelise } from "@/lib/format";`.

2. Replace the comment and the three constants, from
   `  // mismatch_flag is set in two places (session_engine.py): a registered tag` down to
   `  const plainMismatch = Boolean(current?.mismatch_flag) && !barrierHeld && !tagOnAnotherVehicle;`,
   with:

   ```tsx
     // Which mismatch badges to show (spec 2026-10-01 section 5.3). The tag badge
     // is the engine's stored verdict, not a compare of two display plates.
     const { barrierHeld, tagOnAnotherVehicle, plainMismatch } = reviewBadges(current);
   ```

3. Replace

   ```tsx
                       {current.registered_plate && (
                         <>
                           . Tag registered to:{" "}
                           <span className="font-mono">{current.registered_plate}</span>
                         </>
                       )}
   ```

   with:

   ```tsx
                       {current.tag_plate && (
                         <>
                           . Tag registered at entry to:{" "}
                           <span className="font-mono">{current.tag_plate}</span>
                         </>
                       )}
   ```

In `platform/frontend/src/components/session-sheet.tsx`, replace

```tsx
          {session.registered_plate && (
            <p className="text-center text-xs text-slate-500">
              Tag registered to <span className="font-mono">{session.registered_plate}</span>
            </p>
          )}
```

with:

```tsx
          {session.tag_plate && (
            <p className="text-center text-xs text-slate-500">
              Tag registered to <span className="font-mono">{session.tag_plate}</span> at entry
            </p>
          )}
```

- [ ] **Step 4: Run the checks**

Run: `CHECK --only frontend`
Expected: pass. `tsc` is clean, so nothing still reads `registered_plate`, and the node tests pass:
five more than after Task 7 (32).

- [ ] **Step 5: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4 add platform/frontend/src/lib/review-badges.ts platform/frontend/tests/review-badges.test.ts platform/frontend/src/lib/types.ts platform/frontend/src/app/admin/review/page.tsx platform/frontend/src/components/session-sheet.tsx
git -C D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4 commit -m "feat: Review's tag badge is the engine's stored verdict" -m "Spec 2026-10-01 section 5.3. The badge choice moves to lib/review-badges.ts, and 'tag on another vehicle' reads the session's tag_mismatch instead of a strict compare of two display plates, which flagged misreads plates_match accepts. Review and the session drawer show the tag's plate as it was at entry." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 9: Zones: the class and a slot's plan position

Spec §6 and §7 (the frontend's halves), and this plan's clarifications on the Zones page.

**Files:**
- Create: `platform/frontend/src/lib/plan-position.ts`
- Create: `platform/frontend/tests/plan-position.test.ts`
- Modify: `platform/frontend/src/lib/types.ts` (`Zone`)
- Modify: `platform/frontend/src/app/admin/zones/page.tsx`
- Modify: `platform/frontend/src/app/admin/page.tsx` (the chips hint)

**Interfaces:**
- Consumes: `ZoneOut.accepts`, `POST /api/v1/zones` with `{name, accepts}`, `PATCH` with
  `{accepts}`, and `SlotPatch.map_polygon` (Task 6); `GET /api/v1/lot-map` (existing).
- Produces: `src/lib/plan-position.ts`: `PositionRow`, `ParsedPosition`, `CORNERS`,
  `rowsFrom(polygon)`, `parsePosition(rows)`, `previewViewBox(polygons, margin?)`,
  `svgPoints(polygon)`.

- [ ] **Step 1: Write the failing test**

Create `platform/frontend/tests/plan-position.test.ts`:

```ts
/**
 * The Zones page's plan-position form - spec 2026-10-01 section 7.
 *
 * Run from platform/frontend:
 *   node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON --test "tests/*.test.ts"
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import {
  parsePosition,
  previewViewBox,
  rowsFrom,
  svgPoints,
} from "../src/lib/plan-position.ts";
import type { Point } from "../src/lib/types.ts";

test("four filled rows become the polygon the API takes", () => {
  const rows = [
    { x: "1", z: "2" },
    { x: " 3.2 ", z: "2" },
    { x: "3.2", z: "3" },
    { x: "1", z: "-3.5" },
  ];
  assert.deepEqual(parsePosition(rows), {
    ok: true,
    polygon: [[1, 2], [3.2, 2], [3.2, 3], [1, -3.5]],
  });
});

test("an empty or non-numeric cell names its point", () => {
  const rows = rowsFrom([[1, 2], [3, 2], [3, 3], [1, 3]]);
  const emptyX = rows.map((row, index) => (index === 1 ? { ...row, x: "" } : row));
  const wordZ = rows.map((row, index) => (index === 3 ? { ...row, z: "abc" } : row));
  assert.deepEqual(parsePosition(emptyX), { ok: false, error: "Point 2: x is not a number." });
  assert.deepEqual(parsePosition(wordZ), { ok: false, error: "Point 4: z is not a number." });
  assert.deepEqual(parsePosition(rows.slice(0, 3)), { ok: false, error: "A bay has 4 corners." });
});

test("rows round-trip from a saved polygon, and start empty without one", () => {
  const polygon: Point[] = [[1, 2], [3.2, 2], [3.2, 3], [1, 3]];
  assert.deepEqual(parsePosition(rowsFrom(polygon)), { ok: true, polygon });
  assert.deepEqual(
    rowsFrom(null),
    Array.from({ length: 4 }, () => ({ x: "", z: "" })),
  );
});

test("the preview fits every polygon, with north up", () => {
  assert.equal(previewViewBox([[[0, 0], [2, 0], [2, 1], [0, 1]]]), "-1 -2 4 3");
  assert.equal(svgPoints([[0, 0], [2, 1]]), "0,0 2,-1");
  assert.equal(previewViewBox([]), null);
});
```

- [ ] **Step 2: Run it to see it fail**

Run: `CHECK --only frontend`
Expected: FAIL. `tsc` cannot find `../src/lib/plan-position.ts`.

- [ ] **Step 3: The helper and the type**

Create `platform/frontend/src/lib/plan-position.ts`:

```ts
/**
 * The Zones page's "Plan position" form - spec 2026-10-01 section 7.
 *
 * A bay on the lot plan is four [x, z] corners in metres: x grows east, z grows
 * north. The form has four rows of x and z inputs; these helpers turn them into
 * the polygon the API takes and back, and fit the small preview. The API checks
 * that the corners lie inside the lot; this only checks that they are numbers.
 * Pure, so tests/plan-position.test.ts runs it under Node's own test runner.
 */

import type { Point } from "@/lib/types";

/** One corner as the user typed it. */
export interface PositionRow {
  x: string;
  z: string;
}

export type ParsedPosition = { ok: true; polygon: Point[] } | { ok: false; error: string };

/** A bay's corners, as the API requires. */
export const CORNERS = 4;

/** The form's rows for a saved polygon, or four empty rows without one. */
export function rowsFrom(polygon: Point[] | null): PositionRow[] {
  return Array.from({ length: CORNERS }, (_, index) => {
    const point = polygon?.[index];
    return point ? { x: String(point[0]), z: String(point[1]) } : { x: "", z: "" };
  });
}

function coordinate(text: string): number | null {
  const trimmed = text.trim();
  if (trimmed === "") return null;
  const value = Number(trimmed);
  return Number.isFinite(value) ? value : null;
}

/** The polygon the rows describe, or the first cell that is not a number. */
export function parsePosition(rows: PositionRow[]): ParsedPosition {
  if (rows.length !== CORNERS) return { ok: false, error: `A bay has ${CORNERS} corners.` };
  const polygon: Point[] = [];
  for (const [index, row] of rows.entries()) {
    const x = coordinate(row.x);
    if (x === null) return { ok: false, error: `Point ${index + 1}: x is not a number.` };
    const z = coordinate(row.z);
    if (z === null) return { ok: false, error: `Point ${index + 1}: z is not a number.` };
    polygon.push([x, z]);
  }
  return { ok: true, polygon };
}

/**
 * The SVG viewBox ("x y width height") that fits every polygon with `margin`
 * metres to spare, in svgPoints' space; null when there is nothing to draw.
 */
export function previewViewBox(polygons: Point[][], margin = 1): string | null {
  const points = polygons.flat();
  if (points.length === 0) return null;
  const xs = points.map(([x]) => x);
  const ys = points.map(([, z]) => -z);
  const minX = Math.min(...xs) - margin;
  const minY = Math.min(...ys) - margin;
  const width = Math.max(...xs) + margin - minX;
  const height = Math.max(...ys) + margin - minY;
  return `${minX} ${minY} ${width} ${height}`;
}

/**
 * A polygon's SVG points: x as is and z negated, because SVG's y grows
 * downward while the plan's z grows north.
 */
export function svgPoints(polygon: Point[]): string {
  return polygon.map(([x, z]) => `${x},${-z}`).join(" ");
}
```

In `platform/frontend/src/lib/types.ts`, in `interface Zone`, below `  calibration_frame_ref: string | null;`,
add:

```ts
  /** Every slot in the zone has this class (spec 2026-10-01 section 6). */
  accepts: VehicleClass;
```

- [ ] **Step 4: The Zones page**

In `platform/frontend/src/app/admin/zones/page.tsx`:

1. Replace the imports

   ```tsx
   import { useQuery, useQueryClient } from "@tanstack/react-query";
   import { useMemo, useRef, useState } from "react";

   import { api, can, tokens } from "@/lib/api";
   import { Badge, Button, Card, ErrorNote, Field, Spinner, StateDot, inputClass } from "@/components/ui";
   import type { Node, Slot, Zone } from "@/lib/types";
   ```

   with:

   ```tsx
   import { useQuery, useQueryClient } from "@tanstack/react-query";
   import { useEffect, useMemo, useRef, useState } from "react";

   import { api, can, tokens } from "@/lib/api";
   import {
     type PositionRow,
     parsePosition,
     previewViewBox,
     rowsFrom,
     svgPoints,
   } from "@/lib/plan-position";
   import { Badge, Button, Card, ErrorNote, Field, Spinner, StateDot, inputClass } from "@/components/ui";
   import type { LotMap, Node, Slot, VehicleClass, Zone } from "@/lib/types";

   const CLASS_LABEL: Record<VehicleClass, string> = { motorbike: "Motorbike", car: "Car" };
   ```

2. Below the `slots` query (the `useQuery` whose key is `["slots", activeZone?.id]`), add:

   ```tsx
     // The plan-position preview draws the zone's other bays (spec 2026-10-01
     // section 7).
     const lotMap = useQuery({
       queryKey: ["lot-map"],
       queryFn: () => api.get<LotMap>("/api/v1/lot-map"),
     });
   ```

3. Below the line `  const svgRef = useRef<SVGSVGElement>(null);`, add:

   ```tsx
     const [newZone, setNewZone] = useState<{ name: string; accepts: VehicleClass }>({
       name: "",
       accepts: "motorbike",
     });
     const [position, setPosition] = useState<PositionRow[]>(rowsFrom(null));

     const selected = slots.data?.find((slot) => slot.id === selectedSlot) ?? null;
     // The rows follow the selected slot's saved position; serialised, so a
     // refetch that returns the same polygon does not wipe what is being typed.
     const savedPosition = JSON.stringify(selected?.map_polygon ?? null);
     useEffect(() => {
       setPosition(rowsFrom(JSON.parse(savedPosition) as Point[] | null));
     }, [selectedSlot, savedPosition]);
   ```

4. Below the function `patchSlot` (after its closing `};`), add:

   ```tsx

     const changeClass = async (accepts: VehicleClass) => {
       if (!activeZone) return;
       try {
         await api.patch(`/api/v1/zones/${activeZone.id}`, { accepts });
         await queryClient.invalidateQueries({ queryKey: ["zones"] });
         await queryClient.invalidateQueries({ queryKey: ["slots"] });
         setStatus(`Zone ${activeZone.name} now takes: ${CLASS_LABEL[accepts]}.`);
       } catch (exc) {
         setStatus(exc instanceof Error ? exc.message : "Save failed");
       }
     };

     const createZone = async () => {
       const name = newZone.name.trim();
       if (!name) {
         setStatus("Give the new zone a name first.");
         return;
       }
       try {
         const created = await api.post<Zone>("/api/v1/zones", { name, accepts: newZone.accepts });
         await queryClient.invalidateQueries({ queryKey: ["zones"] });
         setZoneId(created.id);
         setNewZone({ name: "", accepts: newZone.accepts });
         setStatus(`Zone ${created.name} created.`);
       } catch (exc) {
         setStatus(exc instanceof Error ? exc.message : "Create failed");
       }
     };

     const savePosition = async (polygon: Point[] | null) => {
       if (!selected) return;
       try {
         await api.patch(`/api/v1/slots/${selected.id}`, { map_polygon: polygon });
         await queryClient.invalidateQueries({ queryKey: ["slots"] });
         await queryClient.invalidateQueries({ queryKey: ["lot-map"] });
         setStatus(
           polygon
             ? `${selected.code} placed on the lot plan.`
             : `${selected.code} taken off the lot plan.`,
         );
       } catch (exc) {
         setStatus(exc instanceof Error ? exc.message : "Save failed");
       }
     };
   ```

5. Directly below the two early returns
   (`  if (zones.isLoading) return <Spinner />;` and `  if (zones.error) return <ErrorNote error={zones.error} />;`),
   add:

   ```tsx

     const activeSlots = (slots.data ?? []).filter((slot) => slot.is_active).length;
     const parsed = parsePosition(position);
     const neighbours = (lotMap.data?.slots ?? [])
       .filter(
         (slot) =>
           slot.zone_id === activeZone?.id && slot.id !== selected?.id && slot.map_polygon,
       )
       .map((slot) => slot.map_polygon as Point[]);
     const viewBox = previewViewBox(parsed.ok ? [...neighbours, parsed.polygon] : neighbours);
   ```

6. Directly below the `{frame.error && ( … )}` block (above `<div className="grid gap-4 xl:grid-cols-3">`),
   add:

   ```tsx
         <Card title="Zone">
           <div className="flex flex-wrap items-end gap-4">
             {activeZone && (
               <Field
                 label={`Vehicle class of ${activeZone.name}`}
                 hint={
                   activeSlots > 0
                     ? `Deactivate this zone's ${activeSlots} active slot${activeSlots === 1 ? "" : "s"} to change its class.`
                     : undefined
                 }
               >
                 <select
                   className={inputClass}
                   value={activeZone.accepts}
                   disabled={!editable || activeSlots > 0}
                   onChange={(e) => void changeClass(e.target.value as VehicleClass)}
                 >
                   <option value="motorbike">{CLASS_LABEL.motorbike}</option>
                   <option value="car">{CLASS_LABEL.car}</option>
                 </select>
               </Field>
             )}
             {editable && (
               <div className="ml-auto flex flex-wrap items-end gap-2">
                 <Field label="New zone">
                   <input
                     className={inputClass}
                     placeholder="M6"
                     value={newZone.name}
                     onChange={(e) => setNewZone({ ...newZone, name: e.target.value })}
                   />
                 </Field>
                 <Field label="Its class">
                   <select
                     className={inputClass}
                     value={newZone.accepts}
                     onChange={(e) =>
                       setNewZone({ ...newZone, accepts: e.target.value as VehicleClass })
                     }
                   >
                     <option value="motorbike">{CLASS_LABEL.motorbike}</option>
                     <option value="car">{CLASS_LABEL.car}</option>
                   </select>
                 </Field>
                 <Button onClick={() => void createZone()}>Create zone</Button>
               </div>
             )}
           </div>
         </Card>

   ```

7. At the end of the page, directly above the last two closing lines (`    </div>` and `  );`) of
   `ZonesPage`'s return, add:

   ```tsx

         {selected && (
           <Card title={`Plan position · ${selected.code}`}>
             <div className="grid gap-4 md:grid-cols-2">
               <div className="space-y-2">
                 <p className="text-xs text-slate-500">
                   Four corners in metres on the lot plan: x grows east, z grows north.
                 </p>
                 {position.map((row, index) => (
                   <div key={index} className="flex items-center gap-2">
                     <span className="w-14 text-xs text-slate-500">Point {index + 1}</span>
                     <input
                       type="number"
                       step="0.1"
                       aria-label={`Point ${index + 1} x`}
                       placeholder="x"
                       className={`${inputClass} py-1 text-xs`}
                       value={row.x}
                       disabled={!editable}
                       onChange={(e) =>
                         setPosition(
                           position.map((cell, i) => (i === index ? { ...cell, x: e.target.value } : cell)),
                         )
                       }
                     />
                     <input
                       type="number"
                       step="0.1"
                       aria-label={`Point ${index + 1} z`}
                       placeholder="z"
                       className={`${inputClass} py-1 text-xs`}
                       value={row.z}
                       disabled={!editable}
                       onChange={(e) =>
                         setPosition(
                           position.map((cell, i) => (i === index ? { ...cell, z: e.target.value } : cell)),
                         )
                       }
                     />
                   </div>
                 ))}
                 {editable && (
                   <div className="flex gap-2 pt-1">
                     <Button
                       variant="primary"
                       onClick={() => {
                         if (!parsed.ok) {
                           setStatus(parsed.error);
                           return;
                         }
                         void savePosition(parsed.polygon);
                       }}
                     >
                       Save position
                     </Button>
                     <Button onClick={() => void savePosition(null)} disabled={!selected.map_polygon}>
                       Take off the plan
                     </Button>
                   </div>
                 )}
               </div>
               <div className="rounded-lg bg-slate-50 p-2 dark:bg-slate-900">
                 {viewBox ? (
                   <svg viewBox={viewBox} className="h-48 w-full">
                     {neighbours.map((polygon, index) => (
                       <polygon
                         key={index}
                         points={svgPoints(polygon)}
                         fill="rgba(100,116,139,0.25)"
                         stroke="rgba(100,116,139,0.8)"
                         strokeWidth={1}
                         vectorEffect="non-scaling-stroke"
                       />
                     ))}
                     {parsed.ok && (
                       <polygon
                         points={svgPoints(parsed.polygon)}
                         fill="rgba(56,189,248,0.35)"
                         stroke="#0EA5E9"
                         strokeWidth={2}
                         vectorEffect="non-scaling-stroke"
                       />
                     )}
                   </svg>
                 ) : (
                   <p className="text-xs text-slate-500">Nothing to preview yet.</p>
                 )}
               </div>
             </div>
           </Card>
         )}
   ```

`Point` here is the page's own `type Point = [number, number];`, the same shape as `lib/types`'
`Point`.

In `platform/frontend/src/app/admin/page.tsx`, replace
`<p className="mb-1.5 text-xs text-slate-500">Not on the plan yet (no map polygon):</p>` with:

```tsx
                  <p className="mb-1.5 text-xs text-slate-500">
                    Not on the plan yet (no map polygon). Set a plan position on the Zones page.
                  </p>
```

- [ ] **Step 5: Run the checks**

Run: `CHECK --only frontend,build`
Expected: both pass. `tsc` is clean, the node tests pass (four more than after Task 8: 36), and
`next build` succeeds.

- [ ] **Step 6: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4 add platform/frontend/src/lib/plan-position.ts platform/frontend/tests/plan-position.test.ts platform/frontend/src/lib/types.ts platform/frontend/src/app/admin/zones/page.tsx platform/frontend/src/app/admin/page.tsx
git -C D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4 commit -m "feat: Zones sets a zone's class and places a slot on the lot plan" -m "Spec 2026-10-01 sections 6 and 7. A Zone card shows the active zone's class, locked while it has active slots, and creates a zone with a name and a class. The selected slot gets a Plan position card: four rows of x and z in metres, parsed by lib/plan-position.ts, with a preview drawn over the zone's other bays. The overview's unplaced chips say where to place them." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 10: The follow-ups docs, and 2c-4 acceptance

Spec §11 (acceptance) and §12 (documentation made by this plan).

**Files:**
- Modify: `docs/superpowers/plans/2026-09-10-motorbike-lot-foundation-followups.md`
- Modify: `docs/superpowers/plans/2026-09-15-lot-map-2a-followups.md`
- Modify: `docs/superpowers/plans/2026-09-17-sessions-rfid-2b-followups.md`
- Modify: `docs/superpowers/plans/2026-09-26-session-rules-and-concurrency-2c3-followups.md`

**Interfaces:**
- Consumes: everything above.
- Produces: the finished branch.

- [ ] **Step 1: Mark what 2c-4 resolves**

Add one line at the end of each bullet below, indented like the bullet's own text. Wrap an added
line at 100 columns. Nothing else in these docs changes.

`docs/superpowers/plans/2026-09-10-motorbike-lot-foundation-followups.md`:

| The bullet that starts | The line to add |
|---|---|
| `- **Retire nodes.**` | `**Resolved in plan 2c-4:** a retirement flag, retire and restore for admins, and the seed retires every node nodes.yaml does not list (spec 2026-10-01 §2).` |

`docs/superpowers/plans/2026-09-15-lot-map-2a-followups.md`:

| The bullet that starts | The line to add |
|---|---|
| `- **M5. Stale heartbeats can still bring nodes online.**` | `**Resolved in plan 2c-4:** a heartbeat the broker replays never brings a node online. The MQTT retain flag decides, with no clock assumption (spec 2026-10-01 §3.1).` |
| `` - `ingestor._on_node_health` commits unconditionally `` | `**Resolved in plan 2c-4** (spec 2026-10-01 §3.3).` |

`docs/superpowers/plans/2026-09-17-sessions-rfid-2b-followups.md`:

| The bullet that starts | The line to add |
|---|---|
| `- **Storing the compared plate on the session.**` | `**Resolved in plan 2c-4:** the session stores `card_kind`, `tag_plate` and `tag_mismatch` at entry (spec 2026-10-01 §5).` |
| `- **Revenue query index.**` | `**Resolved in plan 2c-4:** `ix_sessions_exit_ts`, on `exit_ts` alone (spec 2026-10-01 §9.1).` |
| `- **Review's "tag on another vehicle" badge compares plates strictly**` | `**Resolved in plan 2c-4:** the badge reads the stored `tag_mismatch` (spec 2026-10-01 §5.3).` |

`docs/superpowers/plans/2026-09-26-session-rules-and-concurrency-2c3-followups.md`:

| The line that starts | The text to add at its end |
|---|---|
| `- The Review page's plate comparison and review badge, which go to 2c-4.` | ` **Resolved in plan 2c-4** (spec 2026-10-01 §5.3).` |

- [ ] **Step 2: Commit the docs**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4 add docs/superpowers/plans/2026-09-10-motorbike-lot-foundation-followups.md docs/superpowers/plans/2026-09-15-lot-map-2a-followups.md docs/superpowers/plans/2026-09-17-sessions-rfid-2b-followups.md docs/superpowers/plans/2026-09-26-session-rules-and-concurrency-2c3-followups.md
git -C D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4 commit -m "docs: mark what plan 2c-4 resolves in the follow-ups docs" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

- [ ] **Step 3: Every gate**

Run: `CHECK`
Expected: all seven gates pass, with no warnings. Against the base: `schemas-tests` +4 (109);
`backend-tests` +18 passed (557), with the 34 new `db` tests among its skips (79 skipped); `db` +34
(79); the node tests +12 (36). `build` passes.

- [ ] **Step 4: The race tests three times in a row**

Run `CHECK --only db` twice more. Both pass with the same count as Step 3. With Step 3's run, that
is three runs in a row. Then `LEFTOVERS` prints nothing.

- [ ] **Step 5: The mutation check**

Each change below removes one lock of spec §8. Make one change at a time, then run
`CHECK --only db`. The named race test must fail, and every other `db` test must pass
(`1 failed, 78 passed`). Restore the file before the next change:
`git -C D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4 checkout -- <file>`. Nothing here is
committed.

| # | File and function | The change | The race test that must fail |
|---|---|---|---|
| 1 | `app/services/health.py`, `_locked_node` | delete `with_for_update=True, ` | `test_a_heartbeat_waits_for_a_retire_and_leaves_the_node_retired` |
| 2 | `app/services/health.py`, `sweep_offline` | delete its `.with_for_update()` line | `test_the_offline_sweep_leaves_a_node_a_heartbeat_just_refreshed` |
| 3 | `app/api/deps.py`, `require_node` | delete its `.with_for_update(read=True)` line | `test_a_zone_patch_naming_a_node_being_retired_is_refused` |
| 4 | `app/api/v1/nodes.py`, `_locked_node` | delete its `.with_for_update()` line | `test_a_retire_waits_for_a_zone_patch_naming_its_node` |
| 5 | `app/api/v1/slots.py`, `create_slot` | delete its `.with_for_update(read=True)` line | `test_a_slot_created_in_a_zone_being_reclassed_takes_the_new_class` |
| 6 | `app/api/v1/zones.py`, `patch_zone` | delete its `.with_for_update()` line | `test_a_class_change_waits_for_a_slot_being_created_in_the_zone` |

All paths are under `platform/backend/`. Record each run's result in the report: the test that
failed, and its assertion. Afterwards,
`git -C D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4 status --short` prints nothing, and
`LEFTOVERS` prints nothing.

---

## After the merge

This is not a task. The controller runs these steps after the final review.

1. **The follow-ups doc, before the merge.** Write
   `docs/superpowers/plans/2026-10-01-node-lifecycle-and-session-contract-2c4-followups.md` from
   the ledger, as 2c-3 did, and commit it on the branch:
   - **After the merge:** steps 4 to 7 below.
   - **For 2c-5:** the amendments of spec §12. Doc 06 §5 (the retain rule), doc 06 §7.6 and FR-8.6
     (the Devices states, retire and restore), spec 2026-09-17 §4.4 (the stored card facts), and
     spec 2026-09-15 §3.4 and §3.5 (zones own the class; dashboard slots carry a `map_polygon`).
   - **Deferred:** spec §14, and whatever the reviews parked.
   - **Accepted as is:** the reviews' accepted findings.
2. **Merge.** Call `ExitWorktree` with `action: "keep"`, then merge from the main checkout, as
   `superpowers:finishing-a-development-branch` directs. Run
   `D:/SmartParkingLot/platform/.venv/Scripts/python.exe D:/SmartParkingLot/platform/check.py` on
   the merged `main`: every gate passes.
3. **Remove the worktree and its branch.** `LEFTOVERS` prints nothing.

   ```bash
   git -C D:/SmartParkingLot worktree remove D:/SmartParkingLot/.claude/worktrees/node-lifecycle-2c4
   git -C D:/SmartParkingLot branch -d node-lifecycle-2c4
   ```
4. **Before the rollout, read-only:** counts to compare against afterwards.

   ```bash
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml exec -T db psql -U spl -d spl -c "SELECT count(*) AS nodes FROM nodes" -c "SELECT count(*) AS sessions FROM sessions" -c "SELECT kind, count(*) FROM alerts GROUP BY 1 ORDER BY 1"
   ```
5. **The live stack, only with the user's OK.** Ask first: this rebuilds and restarts the live
   backend, which runs migration 0005 against `spl` at start, then the frontend, then restarts the
   mock. The broker, redis and the database container are not recreated.

   ```bash
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml up -d --no-deps --build backend
   ```

   Wait until `curl -s http://localhost:8000/health` reports `database`, `redis` and `mqtt` as true.
   The port is `BACKEND_PORT`, 8000 by default. Then:

   ```bash
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml logs --tail 60 backend
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml up -d --no-deps --build frontend
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml restart mock
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml logs --tail 20 mock
   ```

   Expected: the backend's log shows `Running upgrade 0004 -> 0005` and no startup error; the mock's
   log has its `retired the previous run's sessions: …` line.
6. **Checks, read-only.**

   ```bash
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml exec -T db psql -U spl -d spl -c "SELECT count(*) FILTER (WHERE retired_at IS NOT NULL) AS retired, count(*) AS nodes FROM nodes" -c "SELECT count(*) FILTER (WHERE tag_mismatch) AS tag_mismatch, count(*) FILTER (WHERE card_kind IS NULL AND card_uid IS NOT NULL) AS kind_missing FROM sessions" -c "SELECT count(*) AS alerted FROM alerts WHERE kind = 'tag_vehicle_mismatch' AND entity = 'session'" -c "SELECT indexname FROM pg_indexes WHERE indexname = 'ix_sessions_exit_ts'"
   ```

   Expected: 0 retired of 15 nodes; `tag_mismatch` equals `alerted` (192 on 2026-10-01, plus any
   since); `kind_missing` is 0; the index is listed.
7. **The M5 acceptance, with the user's OK.** Note the time, restart only the backend with the mock
   running, wait two minutes, then look:

   ```bash
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml restart backend
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml logs --since 3m backend
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml exec -T db psql -U spl -d spl -c "SELECT ts, entity_id, message FROM alerts WHERE kind = 'node_offline' AND ts > now() - interval '3 minutes'"
   ```

   Expected: no `node_offline` alert in the window, and no `node state changed` line in the log
   other than one a real dropout of the mock explains (the mock takes a zone or sonar node offline
   now and then; check the log's node against the mock's).
8. **The user checks `/admin`.** I do not sign in. Devices shows board-1 as `not seen yet` and the
   summary no longer counts it offline; Review and the session drawer show `tag_plate`; Zones shows
   each zone's class, and a selected slot's Plan position card.
9. **Memory.** In the auto-memory directory, a project memory: since 2c-4 the live database has
   migration 0005; a replayed retained heartbeat never brings a node online (the retain flag), a
   retired node stays retired whatever it publishes, and the seed retires every node `nodes.yaml`
   does not list.
