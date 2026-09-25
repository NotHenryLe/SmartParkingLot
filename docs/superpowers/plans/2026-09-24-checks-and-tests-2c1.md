# Plan 2c-1: One Command for Every Check, and the Missing Tests, Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One committed command, `platform/check.py`, runs every check the project has on this
machine; the GitHub workflow mirrors it; the lint baseline is clean; and the tests the reviews of
plans 1, 2a, 2b and 2c-2 found missing exist.

**Architecture:**
- **`platform/check.py`** runs seven gates as subprocesses: lint, schemas-tests, backend-tests,
  contract, frontend, build, db. It sets each gate's working directory and environment itself, so
  nothing depends on the caller's shell. It writes nothing into the working tree.
- **The database harness** is plain pytest. A test marked `db` runs only when
  `SPL_TEST_PG_ADMIN_URL` names a throwaway server; `check.py`'s `db` gate starts one in a Docker
  container, and removes it afterwards. `tests/test_db_scenarios.py` runs each unchanged scenario
  script against its own fresh database. `tests/conftest.py` gives in-process tests `spl_pytest`
  and a `fresh_db` fixture.
- **The workflow** `.github/workflows/contract.yml` runs the same gates as jobs. It cannot run
  until the repository has a remote, so it is checked statically.
- **The lint cleanup** is one behaviour-neutral commit. A syntax-tree comparison proves that the
  line wraps changed no code.
- **The missing tests** pin existing behaviour. The one behaviour change is the seed re-run
  (decision D4).

**Tech Stack:**
- Python 3.12 (the host venv runs 3.14), pytest 9, pytest-asyncio 1.4, ruff 0.16, psycopg 3,
  asyncpg, Alembic, FastAPI, httpx's ASGI transport.
- Node 24 (`node --test` strips TypeScript types), TypeScript 5.9, Next.js 15.
- Docker, with the live database's image `timescale/timescaledb:latest-pg16`.
- GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-09-24-checks-and-tests-2c1-design.md`

## Global Constraints

**Where the plan runs**
- **The worktree.** The plan runs in the git worktree
  `D:/SmartParkingLot/.claude/worktrees/checks-2c1`, on branch `checks-2c1`. It never runs in the
  main checkout.
  - Before Task 1 the controller creates it from local `main`:
    ```bash
    git -C D:/SmartParkingLot worktree add D:/SmartParkingLot/.claude/worktrees/checks-2c1 -b checks-2c1 main
    ```
  - Then the controller calls `EnterWorktree` with
    `path: D:/SmartParkingLot/.claude/worktrees/checks-2c1`. Creating it with `name` would branch
    from `origin/main`, and this repository has no remote.
- **Every command is literal.** In a worktree session, the shell guard refuses a command whose
  operands are computed at runtime: `$VAR`, `$(...)`, a `PYTHONPATH` with two entries, or
  `docker exec … sh -c`. This plan uses no shell variables, and paths are written out in full.
  `check.py` builds its own `PYTHONPATH` in Python, which is why it exists.
- **Named commands.** A named command below (`CHECK`, `RUFF`, …) is text to paste with its
  arguments substituted. Never define one as a shell variable or function.
- **Git.** Every git command is `git -C D:/SmartParkingLot/.claude/worktrees/checks-2c1 …`.
- **Commit trailer.** Every commit message ends with the line
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. The commit commands below pass it as a
  second `-m`.
- **Shell.** Run shell steps in Git Bash.
- **The harness directory** is
  `D:/SmartParkingLot/.claude/worktrees/checks-2c1/.superpowers/sdd/2026-09-24-checks-and-tests-2c1/harness`.
  It is inside the git-ignored SDD workspace and is never committed.
- **One-time setup**, by the controller before Task 1:
  1. `(cd D:/SmartParkingLot/.claude/worktrees/checks-2c1/platform/frontend && npm ci --prefer-offline --no-audit --no-fund)`.
     `node_modules` is git-ignored, and three gates need its binaries.
  2. Save `ast_same.py` from the **Harness** section below into the harness directory.
  3. Confirm Docker answers: `docker info --format "{{.ServerVersion}}"` prints a version.

**The live stack is out of bounds**
- This plan runs no `docker compose` command at all. It rebuilds, restarts and seeds nothing.
- Docker is used only through `check.py`, and on containers named `spl-check-db-…` that `check.py`
  starts. Never touch the `smartparkinglot` containers, the `spl` database, redis, the broker or
  the mock.
- `check.py --keep-db` prints the throwaway database's random password inside a connection URL.
  That database is local, bound to `127.0.0.1` and deleted afterwards; no secret of the live stack
  is ever printed.

**Named commands**
- `CHECK <ARGS>` runs the one command. It exists from Task 1 on:
  ```bash
  D:/SmartParkingLot/platform/.venv/Scripts/python.exe D:/SmartParkingLot/.claude/worktrees/checks-2c1/platform/check.py <ARGS>
  ```
  It ends with a table: one row per gate, `pass`, `FAIL` or `skipped`, and the gate's time.
- `RUFF <ARGS>` is the venv's ruff:
  ```bash
  D:/SmartParkingLot/platform/.venv/Scripts/python.exe -m ruff <ARGS>
  ```
  Ruff finds each file's configuration itself, so paths may be absolute.
- `LEFTOVERS` lists throwaway database containers:
  ```bash
  docker ps -a --filter name=spl-check-db- --format "{{.Names}}"
  ```
  Expected, outside a `--keep-db` run: no output at all.

**Exact values from the spec**

Every task's requirements include these.

- **Gates, in order:** `lint`, `schemas-tests`, `backend-tests`, `contract`, `frontend`, `build`,
  `db`. `--fast` skips `build` and `db`. `--only <gate>[,<gate>…]` runs just those. `--keep-db`
  leaves the `db` gate's container running and prints how to connect to it and remove it. Every
  gate runs even after one fails; the exit code is 0 only when every gate that ran passed.
- **The throwaway database (spec §3.1):** image `timescale/timescaledb:latest-pg16`; published
  with `-p 127.0.0.1::5432`; a random `POSTGRES_PASSWORD` per run; the name
  `spl-check-db-<random>`; `pg_isready` before use; up to three retries when the port cannot be
  bound; always removed unless `--keep-db`.
- **The admin URL:** `SPL_TEST_PG_ADMIN_URL=postgresql://postgres:<password>@127.0.0.1:<port>/postgres`.
- **Databases:** `spl_scn_<script name>` per scenario; `spl_pytest` for in-process tests.
- **The skip reason:** `no test database: run platform/check.py --only db`.
- **A scenario passes** when it exits 0 and its last output line ends in `OK`. On failure the test
  shows the last 40 lines.
- **The seed's warning (D4):**
  `fleet: <plate> keeps its operator-bound tag <uid>; fleet tag <REG…> not bound`, the plate in
  display form (`59F1-234.56`).
- **Lint:** ruff's `E`, `F`, `I`, `UP` and `B` rules at 100 columns, target Python 3.12, `B008`
  ignored in the backend; ruff pinned `>=0.16,<0.17`. No reformatter ever runs; there is no
  `# noqa: E501`.
- **The test secret:** `ci-only-secret-value-at-least-32-characters-long`.
- **The redis URL for database tests:** `redis://0.0.0.0:9/0` (spec clarification below).

**New and edited Python must pass the lint gate**
- 100 columns; `from datetime import UTC` and `datetime.now(UTC)`, never `timezone.utc`.
- In the backend, `sp_schemas` sorts as a third-party package, with `pytest` and `sqlalchemy`;
  `app` and `scripts` are first-party; `from .db_harness import …` comes last.
- After adding imports to a file, run `RUFF check --no-cache --fix <FILE>`: it places them. Then
  `CHECK --only lint` must pass.

**Tests of existing behaviour**
Tasks 5, 7, 8 and 9 pin behaviour that already exists, so their tests are expected to pass on the
first run. A failure there is a finding: stop and report it. Never change application code to make
one pass. The behaviour change is Task 6's; the code move is Task 9's `isArea`.

**Test counts at the base** (`main` at `b10835b`): the backend 473 passed; the contract package 97
passed; the frontend's node tests 20. Where a step gives a count, the difference is what matters if
the base has moved.

---

## Spec clarifications committed with this plan

These were made while writing this plan and are recorded in spec §5 and §11:
- **Ruff configuration (§5).** The contract package and the simulator had no ruff configuration,
  so ruff 0.16's own, much wider defaults applied, and the result depended on the ruff version.
  Both now get the backend's rules, and ruff is pinned `>=0.16,<0.17`. In the backend, isort is
  told that `alembic` is the third-party package, not the migrations folder; in the simulator,
  that `journeys` and `scripts` are local. The recounted baseline: backend 313, contract package
  19, simulator 16. `Page` keeps `Generic[T]` with a `noqa: UP046` and its reason.
- **Order of work (§5).** `check.py` lands first (Task 1), so every later task is checked by the one
  command. Its `lint` gate reports the baseline until the cleanup commit (Task 2); the workflow's
  `lint` job (Task 4) and the acceptance runs come after it.
- **No writes (§2).** Gates run pytest with `-p no:cacheprovider` and `PYTHONDONTWRITEBYTECODE=1`,
  ruff with `--no-cache`, and `tsc` with `--incremental false`. `next build` writes its ignored
  `.next/` and `next-env.d.ts`.
- **Environment (§2, §3).** Every Python gate and scenario gets `PYTHONPATH` with this checkout's
  backend and contract package, and `PYTHONUTF8=1`.
- **Readiness (§3.1).** `pg_isready` runs over TCP inside the container, then `check.py` opens a
  real connection from the host.
- **Redis (§3.2, §3.3).** `REDIS_URL=redis://0.0.0.0:9/0`. On Windows a closed `127.0.0.1` port
  costs about two seconds per connection attempt (measured 2.06 s); `0.0.0.0` is refused at once
  (0.01 s). On Linux it is a closed local port.
- **Safety (§3.2, §3.3).** The harness can create and drop only `spl_pytest` and `spl_scn_…`.
- **The `types` job (§4)** installs the backend from `pyproject.toml` too, on Node 24.
- **§6.2:** the reset-twice test is a route test with the engine stubbed; the import-form guard is
  widened, then tested; the supervisor tests go with the mock's tests (Task 8).
- **§6.3:** "the refusal is visible" means `arrive()` answers `None` and promises no bay. Logging it
  stays 2b follow-up T8's robustness item.
- **§6.4:** the skipped vehicle is left untouched. The mirror case (a fleet tag bound to another
  vehicle) is recorded as a 2c-3 follow-up.
- **Measured before planning:** all seven scenario scripts pass from the Windows host against a
  throwaway container, in about a minute; `TRUNCATE` of the 17 tables takes 0.24 s.

---

## File Structure

| File | Responsibility | Task |
|---|---|---|
| `docs/superpowers/specs/2026-09-24-checks-and-tests-2c1-design.md` | §5 recount, §11 clarifications | committed with this plan |
| `platform/check.py` | The one command | 1 (create) |
| `platform/backend/pyproject.toml` | ruff pin and isort (2); pytest markers and loop scope (3) | 2, 3 |
| `platform/shared/sp_schemas/pyproject.toml` | The contract package's ruff rules | 2 |
| `platform/sim/ruff.toml` | The simulator's ruff rules | 2 (create) |
| About 50 files under `platform/backend`, `platform/shared/sp_schemas`, `platform/sim` | The lint cleanup | 2 |
| `platform/backend/tests/db_harness.py` | Throwaway databases: create, drop, migrate, environment | 3 (create) |
| `platform/backend/tests/conftest.py` | The `db` marker, `spl_pytest`, `fresh_db` | 3 (create) |
| `platform/backend/tests/test_db_scenarios.py` | The scenario scripts under pytest | 3 (create) |
| `.github/workflows/contract.yml` | The same gates on GitHub | 4 |
| `platform/backend/tests/test_db_engine.py` | The engine's admin events and rules | 5 (create) |
| `platform/backend/tests/test_db_sessions_api.py` | `sessions.csv` and `patch_session` | 5 (create) |
| `platform/backend/tests/test_db_seed.py` | The seed re-run | 6 (create) |
| `platform/backend/scripts/seed.py` | `seed_fleet` keeps an operator-bound tag | 6 |
| `platform/backend/tests/test_session_rules.py` | `choose_policy`'s tie-break | 7 |
| `platform/backend/tests/test_fee.py` | `policy_row` | 7 |
| `platform/shared/sp_schemas/tests/test_plate.py` | `plates_match` at length 10 | 7 |
| `platform/backend/tests/test_availability.py` | `summarise` with no rows, and a class with none | 7 |
| `platform/backend/tests/test_migration_matches_models.py` | The import-form guard, `_statements()` | 7 |
| `platform/backend/tests/test_sim_reset_route.py` | The token's 32-character boundary, a second reset | 7 |
| `platform/backend/tests/test_fee_quote_route.py` | `fee_quote`'s 422s over HTTP | 7 (create) |
| `platform/backend/tests/test_mock_journeys.py` | Journey gaps | 8 |
| `platform/backend/tests/test_mock_topology.py` | Supervisor, command loop, `perform()` | 8 |
| `platform/frontend/src/components/lot-plan-geometry.ts` | `isArea` moves here | 9 |
| `platform/frontend/src/components/lot-plan.tsx` | Imports `isArea` | 9 |
| `platform/frontend/tests/lot-plan-geometry.test.ts` | `boxOf`, the 6 m segment, `isArea` | 9 |
| `platform/frontend/tests/coalesce.test.ts` | `cancel()` with nothing pending | 9 |
| `platform/README.md` | The "Tests" section | 10 |
| Four follow-ups docs under `docs/superpowers/plans/` | What 2c-1 resolves | 10 |

---

## Harness

The controller saves this file in the harness directory. It is never committed.

**`ast_same.py`** is Task 2's proof that the line wraps changed no code. It compares each changed
`.py` file in the working tree with its staged version.

```python
"""Plan 2c-1, Task 2: the line wraps changed no code.

Compares each changed .py file in the working tree with its staged version:
their syntax trees must be equal, docstrings aside. Wrapping a line, splitting
a string into implicitly concatenated parts, or re-flowing a comment or a
docstring leaves them equal; any other edit does not.

    python ast_same.py <checkout>
"""

import ast
import subprocess
import sys
from pathlib import Path


def tree(source: str) -> str:
    module = ast.parse(source)
    for node in ast.walk(module):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            first = node.body[0] if node.body else None
            if (
                isinstance(first, ast.Expr)
                and isinstance(first.value, ast.Constant)
                and isinstance(first.value.value, str)
            ):
                first.value.value = ""
    return ast.dump(module)


def git(checkout: str, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", checkout, *args], capture_output=True, text=True, encoding="utf-8", check=True
    ).stdout


def main(checkout: str) -> int:
    changed = git(checkout, "diff", "--name-only", "--", "*.py").split()
    different = [
        path
        for path in changed
        if tree(git(checkout, "show", f":{path}"))
        != tree((Path(checkout) / path).read_text(encoding="utf-8"))
    ]
    for path in different:
        print(f"code changed, not just wrapped: {path}")
    print(
        f"{len(changed)} files changed since staging; {len(different)} with a changed syntax tree"
    )
    return 1 if different else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
```

---

### Task 1: `platform/check.py`, the one command

Spec §2 and §3.1.

**Files:**
- Create: `platform/check.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - The command line `check.py [--fast | --only GATE[,GATE…]] [--keep-db]`. The gate names are
    `lint`, `schemas-tests`, `backend-tests`, `contract`, `frontend`, `build`, `db`. Exit codes:
    0 when every gate that ran passed, 1 when one failed, 2 for a usage error or a missing
    precondition, 130 on Ctrl+C.
  - The `db` gate runs `pytest -p no:cacheprovider -q -m db tests` in `platform/backend`, with
    `SPL_TEST_PG_ADMIN_URL=postgresql://postgres:<password>@127.0.0.1:<port>/postgres` in its
    environment. Every other Python gate's environment lacks that variable.
  - Every Python gate's environment has `PYTHONPATH` (this checkout's `platform/backend` and
    `platform/shared/sp_schemas`), `PYTHONDONTWRITEBYTECODE=1`, `PYTHONUTF8=1` and
    `JWT_SECRET=ci-only-secret-value-at-least-32-characters-long`.

- [ ] **Step 1: Create `platform/check.py`**

```python
#!/usr/bin/env python3
"""Every check this project has, in one command - plan 2c-1, spec
docs/superpowers/specs/2026-09-24-checks-and-tests-2c1-design.md.

    platform/.venv/Scripts/python.exe platform/check.py                 all seven gates
    platform/.venv/Scripts/python.exe platform/check.py --fast          no build, no db
    platform/.venv/Scripts/python.exe platform/check.py --only lint,db  just these gates

The gates, in order: lint, schemas-tests, backend-tests, contract, frontend,
build, db. Each gate runs as a subprocess whose working directory and
environment are set here, so nothing depends on the caller's shell or current
directory, and PYTHONPATH is built in Python, not in a shell. Every gate runs
even after an earlier one fails, and a table at the end shows each gate's
result. The exit code is 0 only when every gate that ran passed; 2 means a
precondition is missing.

No gate writes into the working tree. The contract checks generate into a
temporary folder and compare; the exceptions are next build's git-ignored
outputs, .next/ and next-env.d.ts.

.github/workflows/contract.yml runs the same checks on GitHub. A gate added
here is added there too.
"""

import argparse
import difflib
import importlib.util
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from collections.abc import Callable, Sequence
from pathlib import Path

PLATFORM = Path(__file__).resolve().parent
REPO = PLATFORM.parent
BACKEND = PLATFORM / "backend"
SP_SCHEMAS = PLATFORM / "shared" / "sp_schemas"
SCHEMAS = PLATFORM / "shared" / "schemas"
SIM = PLATFORM / "sim"
FRONTEND = PLATFORM / "frontend"
NODE_MODULES = FRONTEND / "node_modules"
TSC = NODE_MODULES / "typescript" / "bin" / "tsc"
NEXT = NODE_MODULES / "next" / "dist" / "bin" / "next"
OPENAPI_TYPESCRIPT = NODE_MODULES / "openapi-typescript" / "bin" / "cli.js"
CSHARP_DTOS = REPO / "sim" / "unity" / "tools" / "generate_csharp_dtos.py"
API_TYPES = FRONTEND / "src" / "types" / "api.d.ts"

GATES = ("lint", "schemas-tests", "backend-tests", "contract", "frontend", "build", "db")
#: What --fast leaves out.
SLOW_GATES = ("build", "db")
#: The gates that need the host venv's packages, and those that need Node.
PYTHON_GATES = {"lint", "schemas-tests", "backend-tests", "contract", "db"}
PYTHON_MODULES = ("ruff", "pytest", "pytest_asyncio", "psycopg", "yaml")
NODE_GATES = {"contract", "frontend", "build"}
MIN_NODE_MAJOR = 24

#: The secret CI's test jobs use. Tests only: nothing signed with it is served.
TEST_JWT_SECRET = "ci-only-secret-value-at-least-32-characters-long"

DB_IMAGE = "timescale/timescaledb:latest-pg16"
DB_NAME_PREFIX = "spl-check-db-"
#: The first try and up to three retries. Windows reserves some port ranges,
#: and a port Docker picks inside one cannot be bound (spec section 3.1).
DB_START_ATTEMPTS = 4
DB_READY_TIMEOUT_S = 120

#: openapi.json exactly as CI's types job writes it: indent=2, sort_keys=True.
EMIT_OPENAPI = (
    "import json, pathlib, sys\n"
    "from app.main import app\n"
    "document = json.dumps(app.openapi(), indent=2, sort_keys=True)\n"
    "pathlib.Path(sys.argv[1]).write_text(document, encoding='utf-8')\n"
)


def say(text: str = "") -> None:
    print(text, flush=True)


def run(args: Sequence[object], cwd: Path, env: dict[str, str] | None = None) -> bool:
    """Run one command with its output going straight to this console. True
    when it exits 0."""
    argv = [str(arg) for arg in args]
    say(f"$ {subprocess.list2cmdline(argv)}")
    return subprocess.run(argv, cwd=cwd, env=env).returncode == 0


def python_env(*paths: Path, **extra: str) -> dict[str, str]:
    """The environment of a Python gate.

    PYTHONPATH puts this checkout's packages first: the host venv installs the
    backend and sp_schemas editable from the main checkout, and a worktree must
    test its own code. SPL_TEST_PG_ADMIN_URL is dropped, so the db tests run
    only where the db gate sets it.
    """
    env = dict(os.environ)
    env.pop("SPL_TEST_PG_ADMIN_URL", None)
    env.update(
        PYTHONPATH=os.pathsep.join(str(path) for path in paths),
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONUTF8="1",
        JWT_SECRET=TEST_JWT_SECRET,
    )
    env.update(extra)
    return env


def pytest_command(*args: str) -> list[object]:
    """pytest, leaving no .pytest_cache behind."""
    return [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", *args]


# --- lint and tests ---------------------------------------------------------------


def gate_lint(scratch: Path) -> bool:
    """Ruff reads each package's own configuration."""
    return run(
        [sys.executable, "-m", "ruff", "check", "--no-cache", BACKEND, SP_SCHEMAS, SIM], REPO
    )


def gate_schemas_tests(scratch: Path) -> bool:
    return run(pytest_command("tests"), SP_SCHEMAS, python_env(SP_SCHEMAS))


def gate_backend_tests(scratch: Path) -> bool:
    """The db tests skip themselves here: this environment names no database."""
    return run(pytest_command("tests"), BACKEND, python_env(BACKEND, SP_SCHEMAS))


# --- the contract -------------------------------------------------------------------


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def _show_diff(committed: Path, generated: Path, limit: int = 60) -> None:
    lines = list(
        difflib.unified_diff(
            _text(committed).splitlines(),
            _text(generated).splitlines(),
            f"{committed} (committed)",
            f"{generated.name} (generated)",
            lineterm="",
        )
    )
    for line in lines[:limit]:
        say(line)
    if len(lines) > limit:
        say(f"... and {len(lines) - limit} more lines of diff")


def _same_folder(committed: Path, generated: Path) -> bool:
    """Each generated file matches its committed copy, and neither folder has a
    file the other lacks."""
    ours = {path.name for path in committed.glob("*.json")}
    fresh = {path.name for path in generated.glob("*.json")}
    for name in sorted(fresh - ours):
        say(f"generated but not committed: {name}")
    for name in sorted(ours - fresh):
        say(f"committed but no longer generated: {name}")
    changed = [
        name for name in sorted(ours & fresh) if _text(committed / name) != _text(generated / name)
    ]
    for name in changed:
        _show_diff(committed / name, generated / name)
    return ours == fresh and not changed


def gate_contract(scratch: Path) -> bool:
    """Four drift checks, each generating into `scratch` and comparing. All four
    run even when one fails."""
    fresh = scratch / "schemas"
    exported = run(
        [sys.executable, "-m", "sp_schemas.export_jsonschema", fresh],
        REPO,
        python_env(SP_SCHEMAS),
    )
    schemas = exported and _same_folder(SCHEMAS, fresh)
    say(f"JSON Schemas: {'match' if schemas else 'DRIFT'}")

    # The Unity DTOs from the schemas just generated, as CI checks them after
    # regenerating the schemas in place.
    dtos = run(
        [sys.executable, CSHARP_DTOS, "--check", "--schemas", fresh if exported else SCHEMAS],
        REPO,
        python_env(SP_SCHEMAS),
    )
    acl = run(
        [sys.executable, "-m", "scripts.gen_nodes", "--check"],
        BACKEND,
        python_env(BACKEND, SP_SCHEMAS),
    )

    document, generated = scratch / "openapi.json", scratch / "api.d.ts"
    emitted = run(
        [sys.executable, "-c", EMIT_OPENAPI, document],
        BACKEND,
        python_env(BACKEND, SP_SCHEMAS, POSTGRES_PASSWORD="ci"),
    )
    converted = emitted and run(["node", OPENAPI_TYPESCRIPT, document, "-o", generated], FRONTEND)
    types = converted and _text(API_TYPES) == _text(generated)
    if converted and not types:
        _show_diff(API_TYPES, generated)
    say(f"api.d.ts: {'matches' if types else 'DRIFT'}")
    return schemas and dtos and acl and types


# --- the frontend -------------------------------------------------------------------


def gate_frontend(scratch: Path) -> bool:
    # --incremental false: tsconfig asks for a .tsbuildinfo, and no gate writes one.
    typed = run(["node", TSC, "--noEmit", "--incremental", "false"], FRONTEND)
    # The glob is Node's to expand: no shell runs this command.
    tested = run(
        ["node", "--disable-warning=MODULE_TYPELESS_PACKAGE_JSON", "--test", "tests/*.test.ts"],
        FRONTEND,
    )
    return typed and tested


def gate_build(scratch: Path) -> bool:
    return run(["node", NEXT, "build"], FRONTEND, dict(os.environ, NEXT_TELEMETRY_DISABLED="1"))


# --- the database -------------------------------------------------------------------


def docker(*args: object) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", *(str(arg) for arg in args)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def start_database(password: str) -> str | None:
    """A throwaway TimescaleDB, the live database's image, bound to 127.0.0.1
    on a port Docker chooses and in no compose project. Its name, or None."""
    for attempt in range(1, DB_START_ATTEMPTS + 1):
        name = DB_NAME_PREFIX + secrets.token_hex(4)
        started = docker(
            "run", "--detach", "--name", name,
            "--env", f"POSTGRES_PASSWORD={password}",
            "--env", "POSTGRES_INITDB_ARGS=--encoding=UTF8 --locale=C",
            "--publish", "127.0.0.1::5432",
            DB_IMAGE,
        )
        if started.returncode == 0:
            say(f"started {name}")
            return name
        # A container whose port could not be bound exists, created but stopped.
        docker("rm", "--force", "--volumes", name)
        say(f"docker run failed ({attempt} of {DB_START_ATTEMPTS}): {started.stderr.strip()}")
    return None


def published_port(name: str) -> int:
    """The host port Docker chose, from `docker port`'s "127.0.0.1:54321"."""
    mapping = docker("port", name, "5432/tcp").stdout.split()[0]
    return int(mapping.rsplit(":", 1)[1])


def wait_until_ready(name: str, admin_url: str) -> bool:
    """pg_isready over TCP inside the container first - the image's first-boot
    server listens on a socket only, so this waits out its restart after initdb
    - then a real connection from this host, through Docker's port forward."""
    import psycopg  # the backend's driver, needed by this gate only

    deadline = time.monotonic() + DB_READY_TIMEOUT_S
    while time.monotonic() < deadline:
        ready = docker("exec", name, "pg_isready", "-h", "127.0.0.1", "-U", "postgres")
        if ready.returncode == 0:
            try:
                with psycopg.connect(admin_url, connect_timeout=5) as connection:
                    connection.execute("SELECT 1")
                return True
            except psycopg.OperationalError:
                pass
        time.sleep(1)
    logs = docker("logs", "--tail", "40", name)
    say(logs.stdout + logs.stderr)
    return False


def gate_db(scratch: Path, keep: bool = False) -> bool:
    """The db-marked tests, against a throwaway database. The container always
    goes afterwards - after a failure and on Ctrl+C too - unless `keep`."""
    if shutil.which("docker") is None or docker("info").returncode != 0:
        say("the db gate needs Docker, and `docker info` fails: start Docker and run again")
        return False
    password = secrets.token_hex(16)
    name = start_database(password)
    if name is None:
        return False
    admin_url = None
    try:
        admin_url = f"postgresql://postgres:{password}@127.0.0.1:{published_port(name)}/postgres"
        if not wait_until_ready(name, admin_url):
            say(f"{name} was not ready within {DB_READY_TIMEOUT_S} s")
            return False
        env = python_env(BACKEND, SP_SCHEMAS, SPL_TEST_PG_ADMIN_URL=admin_url)
        return run(pytest_command("-m", "db", "tests"), BACKEND, env)
    finally:
        if keep:
            say(f"--keep-db: {name} is still running.")
            say(f"  connect: {admin_url}")
            say(f"  remove:  docker rm --force --volumes {name}")
        else:
            docker("rm", "--force", "--volumes", name)
            say(f"removed {name}")


# --- the run --------------------------------------------------------------------------

GATE_FUNCTIONS: dict[str, Callable[[Path], bool]] = {
    "lint": gate_lint,
    "schemas-tests": gate_schemas_tests,
    "backend-tests": gate_backend_tests,
    "contract": gate_contract,
    "frontend": gate_frontend,
    "build": gate_build,
    "db": gate_db,
}


def missing_preconditions(selected: Sequence[str]) -> list[str]:
    """What the selected gates need and this machine lacks, in plain words.
    Docker is not among them: without it the db gate fails, and only that gate."""
    problems = []
    if PYTHON_GATES.intersection(selected):
        missing = [name for name in PYTHON_MODULES if importlib.util.find_spec(name) is None]
        if missing:
            problems.append(
                f"{sys.executable} lacks {', '.join(missing)}. Run check.py with the host venv "
                "(platform/.venv), with the backend and its dev extras installed there: "
                'python -m pip install -e platform/shared/sp_schemas -e "platform/backend[dev]"'
            )
    if NODE_GATES.intersection(selected):
        node = shutil.which("node")
        if node is None:
            problems.append("node is not on PATH; the contract, frontend and build gates need it")
        else:
            version = subprocess.run([node, "--version"], capture_output=True, text=True).stdout
            if int(version.strip().lstrip("v").split(".")[0]) < MIN_NODE_MAJOR:
                problems.append(
                    f"node {version.strip()} is too old: node --test needs Node {MIN_NODE_MAJOR}"
                )
        if not all(path.exists() for path in (TSC, NEXT, OPENAPI_TYPESCRIPT)):
            problems.append(f"{NODE_MODULES} is missing or incomplete: run npm ci in {FRONTEND}")
    return problems


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    which = parser.add_mutually_exclusive_group()
    which.add_argument("--fast", action="store_true", help="skip the build and db gates")
    which.add_argument(
        "--only", metavar="GATE[,GATE...]", help=f"run just these gates: {', '.join(GATES)}"
    )
    parser.add_argument(
        "--keep-db",
        action="store_true",
        help="leave the db gate's database running, and print how to reach and remove it",
    )
    args = parser.parse_args(argv)

    if args.only:
        wanted = {name.strip() for name in args.only.split(",") if name.strip()}
        unknown = sorted(wanted - set(GATES))
        if unknown:
            parser.error(f"unknown gate {', '.join(unknown)}; the gates are {', '.join(GATES)}")
        selected = [name for name in GATES if name in wanted]
    elif args.fast:
        selected = [name for name in GATES if name not in SLOW_GATES]
    else:
        selected = list(GATES)
    if args.keep_db and "db" not in selected:
        parser.error("--keep-db keeps the db gate's database, and this run skips the db gate")

    problems = missing_preconditions(selected)
    for problem in problems:
        say(f"cannot run: {problem}")
    if problems:
        return 2

    results: dict[str, tuple[bool, float]] = {}
    with tempfile.TemporaryDirectory(prefix="spl-check-", ignore_cleanup_errors=True) as scratch:
        try:
            for name in selected:
                say(f"\n=== {name} ===")
                folder = Path(scratch) / name
                folder.mkdir()
                started = time.monotonic()
                try:
                    if name == "db":
                        passed = gate_db(folder, keep=args.keep_db)
                    else:
                        passed = GATE_FUNCTIONS[name](folder)
                except Exception:  # a gate that crashes has failed; the others still run
                    traceback.print_exc()
                    passed = False
                results[name] = (passed, time.monotonic() - started)
        except KeyboardInterrupt:
            say("\ninterrupted")
            return 130

    say("\ngate            result    time")
    for name in GATES:
        if name not in results:
            say(f"{name:<15} skipped")
            continue
        passed, seconds = results[name]
        say(f"{name:<15} {'pass' if passed else 'FAIL':<9} {seconds:6.1f} s")
    return 0 if all(passed for passed, _ in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 2: Lint `check.py` under the backend's rules**

`check.py` sits outside the three linted packages, so it is checked against the backend's
configuration explicitly:

```bash
D:/SmartParkingLot/platform/.venv/Scripts/python.exe -m ruff check --no-cache --config D:/SmartParkingLot/.claude/worktrees/checks-2c1/platform/backend/pyproject.toml D:/SmartParkingLot/.claude/worktrees/checks-2c1/platform/check.py
```

Expected: `All checks passed!`

- [ ] **Step 3: The options and a usage error**

Run: `CHECK --help`
Expected: the usage line and the module docstring, exit code 0.

Run: `CHECK --only bogus`
Expected: `error: unknown gate bogus; the gates are lint, schemas-tests, …`, exit code 2.

Run: `CHECK --only lint --keep-db`
Expected: `error: --keep-db keeps the db gate's database, and this run skips the db gate`, exit
code 2.

- [ ] **Step 4: The fast gates**

Run: `CHECK --fast`

Expected, in the table:
- `lint FAIL`. The cleanup is Task 2; until then ruff reports the baseline, with the contract
  package and the simulator still on ruff's own defaults.
- `schemas-tests pass` (97 passed), `backend-tests pass` (473 passed), `contract pass` (the log
  says `JSON Schemas: match` and `api.d.ts: matches`), `frontend pass` (20 node tests).
- `build skipped`, `db skipped`. Exit code 1.

If any gate other than `lint` fails, fix `check.py`: on this base, those gates are green.

- [ ] **Step 5: The build gate**

Run: `CHECK --only build`
Expected: `✓ Compiled successfully` and the route table in the log; `build pass`; exit code 0.

- [ ] **Step 6: The db gate's container lifecycle**

Run: `CHECK --only db`

Expected:
- `started spl-check-db-…`, then pytest's summary `473 deselected`. There are no `db` tests before
  Task 3, so pytest runs nothing and exits 5, and the gate fails: `db FAIL`, exit code 1.
- `removed spl-check-db-…`.

Run: `LEFTOVERS`
Expected: no output.

- [ ] **Step 7: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/checks-2c1 add platform/check.py
git -C D:/SmartParkingLot/.claude/worktrees/checks-2c1 commit -m "feat: platform/check.py, one command for every check" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 2: The lint cleanup

Spec §5 and decision D3. One behaviour-neutral commit.

**Files:**
- Modify: `platform/backend/pyproject.toml` (dev extras, `[tool.ruff.lint.isort]`)
- Modify: `platform/shared/sp_schemas/pyproject.toml` (`[tool.ruff]`)
- Create: `platform/sim/ruff.toml`
- Modify: every file ruff reports under `platform/backend`, `platform/shared/sp_schemas` and
  `platform/sim` (about 50)

**Interfaces:**
- Consumes: `CHECK` (Task 1).
- Produces: a lint-clean tree; `CHECK --only lint` passes from here on, and every later task keeps
  it passing.

**How the cleanup proves it is behaviour-neutral:**
1. Phase A: the configuration, ruff's safe automatic fixes and the judged fixes. The suites and the
   contract gate must still pass.
2. Everything is staged.
3. Phase B: the long lines, wrapped by hand. `ast_same.py` then shows that no file's syntax tree
   changed, docstrings aside.
4. One commit.

- [ ] **Step 1: The configuration**

In `platform/backend/pyproject.toml`, replace the `dev` list with:

```toml
dev = [
    "pytest>=8.3",
    "pytest-asyncio>=0.24",
    "aiosqlite>=0.20",
    # Pinned to a minor: a new ruff can change what the lint gate reports.
    "ruff>=0.16,<0.17",
]
```

and add at the end of the file:

```toml
[tool.ruff.lint.isort]
# alembic/ here is the migrations folder; `alembic` in an import is the package.
known-third-party = ["alembic"]
```

At the end of `platform/shared/sp_schemas/pyproject.toml`, add:

```toml
# The backend's rules (platform/backend/pyproject.toml), so platform/check.py
# and the workflow lint every package the same way - plan 2c-1.
[tool.ruff]
line-length = 100
target-version = "py312"

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]
```

Create `platform/sim/ruff.toml`:

```toml
# The backend's rules (platform/backend/pyproject.toml), so platform/check.py
# and the workflow lint every package the same way - plan 2c-1.
line-length = 100
target-version = "py312"

[lint]
select = ["E", "F", "I", "UP", "B"]

[lint.isort]
# The mock runs with PYTHONPATH=/app: journeys is its sibling module, and
# scripts is the backend's package. Both are this repository's own code.
known-first-party = ["journeys", "scripts"]
```

The venv already has ruff 0.16.6, inside the new pin.

- [ ] **Step 2: The baseline under the new configuration**

Run:

```bash
D:/SmartParkingLot/platform/.venv/Scripts/python.exe -m ruff check --no-cache --statistics D:/SmartParkingLot/.claude/worktrees/checks-2c1/platform/backend D:/SmartParkingLot/.claude/worktrees/checks-2c1/platform/shared/sp_schemas D:/SmartParkingLot/.claude/worktrees/checks-2c1/platform/sim
```

Expected: `Found 348 errors.` — 218 E501, 79 UP017, 20 I001, 7 F401, 7 F811, 6 E402, 5 B905,
4 B904, 1 B007, 1 UP046. That is 313 in the backend, 19 in the contract package and 16 in the
simulator.

- [ ] **Step 3: Remove the contract package's mid-file re-imports (F811, E402)**

In `platform/shared/sp_schemas/tests/test_contract.py`, about two thirds down, delete this block,
which re-imports names halfway through the file:

```python
import pytest
from pydantic import ValidationError

from sp_schemas import VEHICLE_TYPE_CLASS, VehicleClass, VehicleType
from sp_schemas.mqtt import GateEvent
```

`pytest`, `ValidationError`, `VehicleType` and `GateEvent` are already imported at the top
(`sp_schemas.GateEvent` is the same class as `sp_schemas.mqtt.GateEvent`). Add the two that are
not, `VEHICLE_TYPE_CLASS` and `VehicleClass`, to the top's `from sp_schemas import (…)` list.
Leave two blank lines between the function above the deleted block and the next `def`.

In `platform/shared/sp_schemas/tests/test_plate.py`, partway down, after the `plates_match` tests,
delete:

```python
import pytest

from sp_schemas.plate import correct_positional, is_valid_plate, normalise_plate
```

All four names are imported at the top already.

- [ ] **Step 4: Keep `Page`'s `Generic[T]` (UP046)**

In `platform/shared/sp_schemas/sp_schemas/api.py`, replace

```python
class Page(APIModel, Generic[T]):
```

with

```python
# Generic[T] rather than PEP 695's `class Page[T]`: this class names the paged
# schemas in the OpenAPI document that api.d.ts is generated from, and a lint
# fix must not risk the contract.
class Page(APIModel, Generic[T]):  # noqa: UP046
```

- [ ] **Step 5: Ruff's safe automatic fixes**

```bash
D:/SmartParkingLot/platform/.venv/Scripts/python.exe -m ruff check --no-cache --fix D:/SmartParkingLot/.claude/worktrees/checks-2c1/platform/backend D:/SmartParkingLot/.claude/worktrees/checks-2c1/platform/shared/sp_schemas D:/SmartParkingLot/.claude/worktrees/checks-2c1/platform/sim
```

This applies only ruff's safe fixes: never pass `--unsafe-fixes`. It rewrites `timezone.utc` as
`UTC` (UP017; `datetime.UTC` is the same object), sorts imports (I001) and drops unused imports
(F401, among them `BarrierState` in `sp_schemas/api.py`, which nothing imports from there).

Expected: the summary reports fixes, and only E501, B905, B904 and B007 remain.

- [ ] **Step 6: The judged fixes (B904, B905, B007)**

**B904**, four times. Each `raise HTTPException(status.HTTP_409_CONFLICT, …)` inside
`except IntegrityError:` gets `from None`: the IntegrityError is the conflict the route exists to
translate, and its traceback adds nothing to a 409. The sites:
- `platform/backend/app/api/v1/admin_misc.py` (`User … already exists`)
- `platform/backend/app/api/v1/cards.py` (`Card … already exists`)
- `platform/backend/app/api/v1/nodes.py` (`Node … already exists`)
- `platform/backend/app/api/v1/slots.py` (`Slot code … already exists`)

Where the line then passes 100 columns, wrap it as:

```python
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"User {body.username} already exists"
        ) from None
```

**B905**, five times, each judged:
- `platform/backend/app/api/v1/stats.py`, `zip(edges, edges[1:])`: pairs of neighbouring bucket
  edges, so the shorter partner is intended: `zip(edges, edges[1:], strict=False)`.
- `platform/backend/scripts/seed.py`, `zip(times, occupied_series(occupancy[slot.code], times))`:
  `occupied_series` yields one value per time, so the lengths must match:
  `strict=True`.
- `platform/backend/tests/test_lot_geometry.py`, `zip(extents, extents[1:])` and
  `zip(path, path[1:])`: neighbouring pairs, `strict=False`.
- `platform/backend/tests/test_seed_history.py`, `zip(intervals, intervals[1:])`: neighbouring
  pairs, `strict=False`.

**B007**, once: in `platform/backend/app/services/health.py`, the loop that republishes refreshed
states reads `for slot, row in rows:` and never uses `row`. Make it `for slot, _ in rows:`.

- [ ] **Step 7: Phase A holds**

Run: `RUFF check --no-cache --statistics D:/SmartParkingLot/.claude/worktrees/checks-2c1/platform/backend D:/SmartParkingLot/.claude/worktrees/checks-2c1/platform/shared/sp_schemas D:/SmartParkingLot/.claude/worktrees/checks-2c1/platform/sim`
Expected: only E501 remains.

Run: `CHECK --fast`
Expected: `lint FAIL` (the long lines), and `schemas-tests`, `backend-tests`, `contract` and
`frontend` pass with the same counts as in Task 1. A failure here means a fix changed behaviour:
find it and undo it before going on.

- [ ] **Step 8: Stage phase A**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/checks-2c1 add -A
```

- [ ] **Step 9: Wrap every long line by hand (E501)**

List them with
`RUFF check --no-cache --select E501 --output-format concise D:/SmartParkingLot/.claude/worktrees/checks-2c1/platform/backend D:/SmartParkingLot/.claude/worktrees/checks-2c1/platform/shared/sp_schemas D:/SmartParkingLot/.claude/worktrees/checks-2c1/platform/sim`.
About 210 remain: 53 in `app/models/core.py`, about 60 across `tests/db_scenarios/`, the rest in
ones and twos.

The rules:
- **Wrap code at its brackets,** the way the surrounding code already wraps: the arguments on the
  next line, or one per line with a trailing comma when they do not fit on one.
  ```python
  # before (a model column)
  status: CardStatus = Field(
      default=CardStatus.AVAILABLE,
      sa_column=sa.Column(enum_column(CardStatus), nullable=False, server_default=CardStatus.AVAILABLE.value),
  )
  # after
  status: CardStatus = Field(
      default=CardStatus.AVAILABLE,
      sa_column=sa.Column(
          enum_column(CardStatus), nullable=False, server_default=CardStatus.AVAILABLE.value
      ),
  )
  ```
- **Split a long string** into implicitly concatenated parts inside brackets that are already
  there, or inside new parentheses. The value must stay byte for byte the same, spaces included.
  This covers the SQL in `tests/db_scenarios/` and in `alembic/versions/0002_motorbike_lot.py`.
- **Re-flow a long comment or docstring** without changing its words.
- **Never run a reformatter** (`ruff format`, black), and never add `# noqa: E501`.
- **Leave frozen files alone:** `alembic/versions/0001_initial.py` and `0001_initial_schema.sql`
  have no long lines, and must not change.

Docstrings of routes (`app/api/`) and of the contract's models (`sp_schemas/api.py`,
`sp_schemas/mqtt.py`) feed the OpenAPI document and the JSON Schemas. None of their long lines is
a docstring, so nothing there needs re-flowing; the contract gate below would catch it if one did.

- [ ] **Step 10: The wraps changed no code**

Run:

```bash
D:/SmartParkingLot/platform/.venv/Scripts/python.exe D:/SmartParkingLot/.claude/worktrees/checks-2c1/.superpowers/sdd/2026-09-24-checks-and-tests-2c1/harness/ast_same.py D:/SmartParkingLot/.claude/worktrees/checks-2c1
```

Expected: `… files changed since staging; 0 with a changed syntax tree`, exit code 0. A file named
`code changed, not just wrapped` has an edit that is not a wrap: redo that file's wraps.

- [ ] **Step 11: Every fast gate passes**

Run: `CHECK --fast`
Expected: all five gates `pass`, with the counts of Task 1; `build` and `db` skipped; exit code 0.

- [ ] **Step 12: Commit, once**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/checks-2c1 add -A
git -C D:/SmartParkingLot/.claude/worktrees/checks-2c1 commit -m "style: ruff clean across the backend, the contract package and the simulator" -m "The contract package and the simulator get the backend's rules instead of ruff's own defaults, and ruff is pinned to 0.16. Safe automatic fixes, judged B904/B905/B007 fixes and hand-wrapped long lines; no reformatter. The suites and the contract gate pass unchanged, and the wraps leave every syntax tree as it was." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

The database scenarios run for the first time under this cleanup in Task 3; a regression there
would show then.

---

### Task 3: The database harness

Spec §3.2 and §3.3.

**Files:**
- Modify: `platform/backend/pyproject.toml` (`[tool.pytest.ini_options]`)
- Create: `platform/backend/tests/db_harness.py`
- Create: `platform/backend/tests/conftest.py`
- Create: `platform/backend/tests/test_db_scenarios.py`

**Interfaces:**
- Consumes: the `db` gate's `SPL_TEST_PG_ADMIN_URL` (Task 1).
- Produces:
  - The `db` marker. A test carrying it is skipped with
    `no test database: run platform/check.py --only db` unless `SPL_TEST_PG_ADMIN_URL` is set.
  - With the URL set, the database `spl_pytest`, migrated, with `POSTGRES_*`, `REDIS_URL`,
    `MEDIA_DIR` and `JWT_SECRET` pointing at it before any test module is imported.
  - The async fixture `fresh_db`: every table but `alembic_version` truncated before the test; the
    redis client closed and `app.db.dispose_engines()` awaited after it.
  - `tests/db_harness.py`: `ADMIN_URL`, `BACKEND`, `SP_SCHEMAS`, `CLOSED_REDIS_URL`,
    `TEST_JWT_SECRET`, `recreate_database(name)`, `drop_database(name)`,
    `database_env(name, media_dir) -> dict[str, str]`, `subprocess_env(variables) -> dict[str, str]`,
    `migrate(env)`.

- [ ] **Step 1: pytest's configuration**

In `platform/backend/pyproject.toml`, replace the `[tool.pytest.ini_options]` table with:

```toml
[tool.pytest.ini_options]
asyncio_mode = "auto"
asyncio_default_fixture_loop_scope = "function"
testpaths = ["tests"]
filterwarnings = ["ignore::DeprecationWarning"]
markers = [
    "db: needs a throwaway PostgreSQL; skipped unless SPL_TEST_PG_ADMIN_URL is set (platform/check.py --only db)",
]
```

- [ ] **Step 2: Create `platform/backend/tests/db_harness.py`**

```python
"""Throwaway databases for the db-marked tests - spec 2026-09-24 section 3.

Every database here is made and dropped through SPL_TEST_PG_ADMIN_URL, the
superuser URL of a PostgreSQL server nobody else uses: platform/check.py --only
db starts one in a container, and the GitHub workflow's db job runs one as a
service. Only this harness's own databases can be made or dropped, so even a
wrong URL can never drop `spl`.
"""

import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

import psycopg

ADMIN_URL = os.environ.get("SPL_TEST_PG_ADMIN_URL")
BACKEND = Path(__file__).resolve().parents[1]
SP_SCHEMAS = BACKEND.parent / "shared" / "sp_schemas"
#: Publishes must fail at once. On Windows a closed port on 127.0.0.1 costs
#: about two seconds per connection attempt, while 0.0.0.0 is refused
#: immediately; on Linux it is simply a closed local port.
CLOSED_REDIS_URL = "redis://0.0.0.0:9/0"
#: CI's test secret. Tests only: nothing signed with it is ever served.
TEST_JWT_SECRET = "ci-only-secret-value-at-least-32-characters-long"
_OWN_DATABASE = re.compile(r"spl_pytest|spl_scn_[a-z0-9_]+")


def _own(name: str) -> str:
    if not _OWN_DATABASE.fullmatch(name):
        raise ValueError(f"{name!r} is not one of the test harness's databases")
    return name


def _admin(sql: str) -> None:
    with psycopg.connect(ADMIN_URL, autocommit=True) as connection:
        connection.execute(sql)


def recreate_database(name: str) -> None:
    """An empty database `name`, dropping any leftover of an earlier run."""
    _admin(f"DROP DATABASE IF EXISTS {_own(name)} WITH (FORCE)")
    _admin(f"CREATE DATABASE {_own(name)}")


def drop_database(name: str) -> None:
    _admin(f"DROP DATABASE IF EXISTS {_own(name)} WITH (FORCE)")


def database_env(name: str, media_dir: Path) -> dict[str, str]:
    """The variables app.config reads, pointed at database `name`."""
    url = urlsplit(ADMIN_URL)
    return {
        "POSTGRES_HOST": url.hostname or "127.0.0.1",
        "POSTGRES_PORT": str(url.port or 5432),
        "POSTGRES_USER": unquote(url.username or "postgres"),
        "POSTGRES_PASSWORD": unquote(url.password or ""),
        "POSTGRES_DB": _own(name),
        "REDIS_URL": CLOSED_REDIS_URL,
        "MEDIA_DIR": str(media_dir),
        "JWT_SECRET": TEST_JWT_SECRET,
    }


def subprocess_env(variables: dict[str, str]) -> dict[str, str]:
    """A child Python's environment: this one's plus `variables`, with this
    checkout's backend and contract package first on its path."""
    env = {**os.environ, **variables}
    env["PYTHONPATH"] = os.pathsep.join([str(BACKEND), str(SP_SCHEMAS)])
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONUTF8"] = "1"
    return env


def migrate(env: dict[str, str]) -> None:
    """alembic upgrade head, in a child process: alembic's env.py configures
    logging, which must not leak into the test process."""
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"alembic upgrade head failed ({result.returncode}):\n{result.stdout}\n{result.stderr}"
        )
```

- [ ] **Step 3: Create `platform/backend/tests/conftest.py`**

```python
"""Shared test setup: the db marker and the throwaway database - spec
2026-09-24 section 3.3.

A test marked db needs PostgreSQL. It runs only when SPL_TEST_PG_ADMIN_URL
names a throwaway server - platform/check.py --only db starts one, and the
GitHub workflow's db job runs one - and is skipped otherwise, so a plain pytest
stays database-free.

With that URL set, importing this module creates the database spl_pytest,
migrates it, and points the POSTGRES_* variables at it. It has to happen here:
pytest imports conftest.py before any test module, and the app builds its
engines from settings the first time `app` is imported.
"""

import os
import shutil
import tempfile
from pathlib import Path

import pytest

from .db_harness import (
    ADMIN_URL,
    database_env,
    drop_database,
    migrate,
    recreate_database,
    subprocess_env,
)

TEST_DATABASE = "spl_pytest"
SKIP_REASON = "no test database: run platform/check.py --only db"

if ADMIN_URL:
    _media = Path(tempfile.mkdtemp(prefix="spl-pytest-media-"))
    _variables = database_env(TEST_DATABASE, _media)
    recreate_database(TEST_DATABASE)
    migrate(subprocess_env(_variables))
    os.environ.update(_variables)


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers", "db: needs a throwaway PostgreSQL (platform/check.py --only db)"
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if ADMIN_URL:
        return
    skip = pytest.mark.skip(reason=SKIP_REASON)
    for item in items:
        if item.get_closest_marker("db") is not None:
            item.add_marker(skip)


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    if ADMIN_URL:
        drop_database(TEST_DATABASE)
        shutil.rmtree(_media, ignore_errors=True)


@pytest.fixture
async def fresh_db():
    """spl_pytest, emptied, for one in-process test.

    Before the test every table but alembic_version is truncated. After it the
    app's engines are disposed, because asyncpg connections belong to the
    event loop that opened them and pytest-asyncio gives every test a new
    loop; the redis client goes too, for the same reason.
    """
    from sqlalchemy import text

    from app import db as app_db
    from app.core import bus

    async with app_db.engine.begin() as connection:
        tables = (
            await connection.execute(
                text(
                    "SELECT tablename FROM pg_tables "
                    "WHERE schemaname = 'public' AND tablename <> 'alembic_version'"
                )
            )
        ).scalars().all()
        await connection.execute(text(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE"))
    yield
    await bus.close_redis()
    await app_db.dispose_engines()
```

- [ ] **Step 4: Create `platform/backend/tests/test_db_scenarios.py`**

```python
"""The database scenarios, run by pytest - spec 2026-09-24 section 3.2.

Each script in db_scenarios/ runs unchanged, in a child process, against its
own fresh database, and passes when it exits 0 and its last line ends in OK
("ENGINE OK", "SEED OK", ...). A script added there is picked up without an
edit here. Marked db: skipped unless SPL_TEST_PG_ADMIN_URL names a throwaway
server (tests/conftest.py).
"""

import subprocess
import sys
from pathlib import Path

import pytest

from .db_harness import (
    BACKEND,
    database_env,
    drop_database,
    migrate,
    recreate_database,
    subprocess_env,
)

SCENARIOS = sorted((Path(__file__).parent / "db_scenarios").glob("*.py"))
#: It walks the revisions itself, so it gets an empty database.
UNMIGRATED = {"migration_0004"}
TAIL = 40


def _tail(output: str) -> str:
    return "\n".join(output.splitlines()[-TAIL:])


@pytest.mark.db
@pytest.mark.parametrize("script", SCENARIOS, ids=[script.stem for script in SCENARIOS])
def test_scenario(script: Path, tmp_path: Path) -> None:
    database = f"spl_scn_{script.stem}"
    recreate_database(database)
    try:
        env = subprocess_env(database_env(database, tmp_path))
        if script.stem not in UNMIGRATED:
            migrate(env)
        result = subprocess.run(
            [sys.executable, str(script)],
            cwd=BACKEND,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=900,
        )
    finally:
        drop_database(database)
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    passed = result.returncode == 0 and bool(lines) and lines[-1].rstrip().endswith("OK")
    assert passed, (
        f"{script.name} exited {result.returncode}\n"
        f"--- the last {TAIL} lines of its output ---\n{_tail(result.stdout)}\n"
        f"--- the last {TAIL} lines of its errors ---\n{_tail(result.stderr)}"
    )
```

- [ ] **Step 5: Without a database, the scenarios skip**

Run: `CHECK --only lint,backend-tests`
Expected: both pass; pytest reports `473 passed, 7 skipped`.

- [ ] **Step 6: With one, they pass**

Run: `CHECK --only db`
Expected: `7 passed, 473 deselected` in about a minute and a half; `db pass`; `removed spl-check-db-…`.

Run: `LEFTOVERS`
Expected: no output.

- [ ] **Step 7: A failing scenario fails the gate, and shows why**

In `platform/backend/tests/db_scenarios/engine.py`, change the last line of `main()` from
`print("ENGINE OK")` to `print("ENGINE DONE")`.

Run: `CHECK --only db`
Expected: `test_scenario[engine]` fails; the message shows `engine.py exited 0` and, in its output
tail, `ENGINE DONE`; `db FAIL`; the container is removed.

Restore the file:

```bash
git -C D:/SmartParkingLot/.claude/worktrees/checks-2c1 checkout -- platform/backend/tests/db_scenarios/engine.py
```

- [ ] **Step 8: `--keep-db` keeps the container, and says how to remove it**

Run: `CHECK --only db --keep-db`
Expected: `db pass`, then `--keep-db: spl-check-db-<id> is still running.` with a `connect:` URL
and a `remove:` command.

Run: `LEFTOVERS`
Expected: that one name.

Run the printed `remove:` command, with the container's actual name written out, for example
`docker rm --force --volumes spl-check-db-1a2b3c4d`. Then `LEFTOVERS` again: no output.

- [ ] **Step 9: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/checks-2c1 add platform/backend/pyproject.toml platform/backend/tests/db_harness.py platform/backend/tests/conftest.py platform/backend/tests/test_db_scenarios.py
git -C D:/SmartParkingLot/.claude/worktrees/checks-2c1 commit -m "test: run the database scenarios under pytest against a throwaway database" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 4: The GitHub workflow mirrors `check.py`

Spec §4.

**Files:**
- Modify: `.github/workflows/contract.yml` (replaced whole)

**Interfaces:**
- Consumes: the gates of Task 1, the `db` marker of Task 3, the ruff pin of Task 2.
- Produces: jobs `schemas`, `types`, `lint`, `tests`, `frontend`, `db`.

- [ ] **Step 1: Replace `.github/workflows/contract.yml`**

The `schemas` job is unchanged.

```yaml
# The project's checks, on GitHub - doc 06 section 3, plan 2c-1.
#
# "Without this gate the contract is a suggestion." A payload change breaks the
# build, instead of breaking silently at 2 a.m.
#
# platform/check.py runs the same checks on a developer's machine: a gate added
# to one is added to the other. The repository has no remote yet, so this
# workflow has not run; it is kept in step with check.py so that it works as
# soon as one exists.

name: contract

on:
  push:
    branches: [main]
  pull_request:

jobs:
  schemas:
    name: JSON Schemas match sp_schemas
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"

      - name: Install the contract package
        run: pip install ./platform/shared/sp_schemas

      - name: Regenerate JSON Schemas
        run: python -m sp_schemas.export_jsonschema platform/shared/schemas

      - name: Fail on drift
        run: |
          if ! git diff --exit-code -- platform/shared/schemas; then
            echo "::error::shared/schemas is out of date."
            echo "Run: python -m sp_schemas.export_jsonschema platform/shared/schemas"
            exit 1
          fi

      # Doc 05 §4: "If the simulator and the hardware can drift apart, the
      # simulator stops being a test and becomes a demo." The Unity DTOs are
      # generated from the same schemas, so a field added to sp_schemas either
      # reaches the simulator or breaks this build.
      - name: Unity DTOs match the schemas
        run: python sim/unity/tools/generate_csharp_dtos.py --check

      - name: Mosquitto ACL matches nodes.yaml
        run: pip install pyyaml && cd platform/backend && python -m scripts.gen_nodes --check

  types:
    name: api.d.ts matches the live OpenAPI
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - uses: actions/setup-node@v4
        with:
          node-version: "24"
          cache: npm
          cache-dependency-path: platform/frontend/package-lock.json

      # From the backend's own dependency list, so its pins (aiomqtt<3,
      # bcrypt<4.1) live in pyproject.toml alone.
      - name: Install backend and contract
        run: pip install ./platform/shared/sp_schemas ./platform/backend

      # The lockfile's openapi-typescript, not whatever version npx would fetch.
      - name: Install the frontend's packages
        working-directory: platform/frontend
        run: npm ci --no-audit --no-fund

      - name: Emit openapi.json
        working-directory: platform/backend
        env:
          # The document is generated from the app object without starting the
          # server, so no database, broker or cache is needed here.
          JWT_SECRET: ci-only-secret-value-at-least-32-characters-long
          POSTGRES_PASSWORD: ci
        run: |
          python - <<'PY'
          import json, pathlib
          from app.main import app
          pathlib.Path("openapi.json").write_text(
              json.dumps(app.openapi(), indent=2, sort_keys=True), encoding="utf-8"
          )
          PY

      - name: Regenerate TypeScript types
        working-directory: platform/frontend
        run: node_modules/.bin/openapi-typescript ../backend/openapi.json -o src/types/api.d.ts

      - name: Fail on drift
        run: |
          if ! git diff --exit-code -- platform/frontend/src/types/api.d.ts; then
            echo "::error::frontend/src/types/api.d.ts is out of date."
            echo "Regenerate it from the backend's /openapi.json and commit the result."
            exit 1
          fi

  lint:
    name: Ruff on the backend, the contract package and the simulator
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"

      # The backend's dev extras pin ruff, so the pin lives in one place.
      - name: Install
        run: pip install ./platform/shared/sp_schemas "./platform/backend[dev]"

      - name: Ruff
        run: ruff check platform/backend platform/shared/sp_schemas platform/sim

  tests:
    name: Contract and unit tests
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"

      - name: Install
        run: pip install ./platform/shared/sp_schemas "./platform/backend[dev]"

      - name: sp_schemas tests
        run: pytest platform/shared/sp_schemas/tests -q

      # The db-marked tests skip themselves here; the db job runs them.
      - name: Backend unit tests
        working-directory: platform/backend
        env:
          JWT_SECRET: ci-only-secret-value-at-least-32-characters-long
          POSTGRES_PASSWORD: ci
        run: pytest tests -q

  frontend:
    name: TypeScript, node tests and the production build
    runs-on: ubuntu-latest
    defaults:
      run:
        working-directory: platform/frontend
    steps:
      - uses: actions/checkout@v4
      # Node 24 strips TypeScript types for node --test without a flag. The
      # frontend's Docker image stays on Node 22: it only builds.
      - uses: actions/setup-node@v4
        with:
          node-version: "24"
          cache: npm
          cache-dependency-path: platform/frontend/package-lock.json

      - name: Install
        run: npm ci --no-audit --no-fund

      - name: TypeScript
        run: node_modules/.bin/tsc --noEmit --incremental false

      - name: Node tests
        run: node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON --test "tests/*.test.ts"

      - name: Production build
        env:
          NEXT_TELEMETRY_DISABLED: "1"
        run: node_modules/.bin/next build

  db:
    name: Database scenarios and tests
    runs-on: ubuntu-latest
    services:
      # The live database's image. A throwaway: nothing else uses it.
      postgres:
        image: timescale/timescaledb:latest-pg16
        env:
          POSTGRES_PASSWORD: ci-throwaway-database
          POSTGRES_INITDB_ARGS: "--encoding=UTF8 --locale=C"
        ports:
          - 5432:5432
        options: >-
          --health-cmd "pg_isready -h 127.0.0.1 -U postgres"
          --health-interval 5s
          --health-timeout 5s
          --health-retries 20
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"

      - name: Install
        run: pip install ./platform/shared/sp_schemas "./platform/backend[dev]"

      - name: Database tests
        working-directory: platform/backend
        env:
          JWT_SECRET: ci-only-secret-value-at-least-32-characters-long
          SPL_TEST_PG_ADMIN_URL: postgresql://postgres:ci-throwaway-database@localhost:5432/postgres
        run: pytest tests -q -m db
```

- [ ] **Step 2: The file parses, with the six jobs**

```bash
D:/SmartParkingLot/platform/.venv/Scripts/python.exe -c "import yaml; doc = yaml.safe_load(open('D:/SmartParkingLot/.claude/worktrees/checks-2c1/.github/workflows/contract.yml', encoding='utf-8')); print(sorted(doc['jobs']))"
```

Expected: `['db', 'frontend', 'lint', 'schemas', 'tests', 'types']`

- [ ] **Step 3: actionlint, if it is installed**

Run: `actionlint -version`. If it prints a version, run
`actionlint D:/SmartParkingLot/.claude/worktrees/checks-2c1/.github/workflows/contract.yml` and
expect no output. If it is not installed, do not install it: say so in the report, and rely on
Step 4.

- [ ] **Step 4: Read it against `check.py`, gate by gate**

| `check.py` gate | Where the workflow runs it |
|---|---|
| `lint` | `lint`: the same three paths, ruff from the backend's dev extras |
| `schemas-tests` | `tests`: "sp_schemas tests" |
| `backend-tests` | `tests`: "Backend unit tests", with the same `JWT_SECRET` |
| `contract`: JSON Schemas, Unity DTOs, ACL | `schemas` |
| `contract`: `api.d.ts` | `types`: `npm ci`, the lockfile's binary, `indent=2, sort_keys=True` |
| `frontend` | `frontend`: "TypeScript" and "Node tests", on Node 24 |
| `build` | `frontend`: "Production build" |
| `db` | `db`: the live database's image with `pg_isready`, `SPL_TEST_PG_ADMIN_URL`, `pytest -m db` |

Check every row. Also check: no step uses `npx --yes`; no job keeps a hand-kept `pip install` list;
every `pip install` of the backend also installs `./platform/shared/sp_schemas` in the same command
(the backend depends on `sp-schemas`, which is not on PyPI).

- [ ] **Step 5: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/checks-2c1 add .github/workflows/contract.yml
git -C D:/SmartParkingLot/.claude/worktrees/checks-2c1 commit -m "ci: mirror check.py's gates in the contract workflow" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 5: The engine and the sessions API against PostgreSQL

Spec §6.1. These pin existing behaviour (see the Global Constraints).

**Files:**
- Create: `platform/backend/tests/test_db_engine.py`
- Create: `platform/backend/tests/test_db_sessions_api.py`

**Interfaces:**
- Consumes: the `db` marker and `fresh_db` (Task 3).
- Produces: nothing later tasks use.

- [ ] **Step 1: Create `platform/backend/tests/test_db_engine.py`**

```python
"""The session engine against PostgreSQL: what db_scenarios/engine.py leaves
unpinned - spec 2026-09-24 section 6.1 (2b follow-up T2).

In-process on spl_pytest (tests/conftest.py), emptied before each test by
fresh_db. The admin events are recorded instead of published and the gate
commands dropped, so nothing reaches redis or the broker, and the run logs no
"publish failed" noise.
"""

from datetime import UTC, datetime, timedelta

import pytest
from sp_schemas import (
    CardEvent,
    CardKind,
    CardStatus,
    Direction,
    GateEvent,
    NodeKind,
    SessionStatus,
    VehicleClass,
    uuid7,
)
from sp_schemas.plate import format_plate
from sqlalchemy import func, select

from app.core import bus
from app.db import WorkerSessionLocal
from app.models import Alert, Card, Node, ParkingSession, Vehicle
from app.services import session_engine

pytestmark = pytest.mark.db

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


@pytest.fixture
def events(monkeypatch) -> list[dict]:
    """Every admin event the engine publishes, in order. Gate commands are
    dropped: what the engine decided shows in the database and in these."""
    published: list[dict] = []

    async def record(channel: str, payload: dict) -> None:
        published.append(payload)

    async def no_command(gate_id, action, reason, session_id=None) -> None:
        return None

    monkeypatch.setattr(bus, "publish", record)
    monkeypatch.setattr(session_engine, "send_gate_command", no_command)
    return published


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


async def capture(gate: str, direction: Direction, plate: str | None, reported=None) -> None:
    event = GateEvent(
        event_id=uuid7(), node_id=gate, ts=datetime.now(UTC), sim=True, direction=direction,
        plate_norm=plate, plate_text=plate, plate_conf=0.95 if plate else None,
        vehicle_class=reported,
    )
    async with WorkerSessionLocal() as db:
        await session_engine.on_gate_event(db, event, ROOMY)


async def tap(gate: str, direction: Direction, uid: str) -> None:
    event = CardEvent(
        event_id=uuid7(), node_id=gate, ts=datetime.now(UTC), sim=True, card_uid=uid,
        direction=direction,
    )
    async with WorkerSessionLocal() as db:
        await session_engine.on_card_event(db, event, ROOMY)


async def open_session(uid: str) -> ParkingSession | None:
    async with WorkerSessionLocal() as db:
        query = select(ParkingSession).where(
            ParkingSession.card_uid == uid, ParkingSession.status == SessionStatus.OPEN
        )
        return (await db.execute(query)).scalars().first()


async def vehicle_class_of(plate: str) -> VehicleClass | None:
    async with WorkerSessionLocal() as db:
        query = select(Vehicle).where(Vehicle.plate_norm == plate)
        return (await db.execute(query)).scalars().one().vehicle_class


async def alert_count() -> int:
    async with WorkerSessionLocal() as db:
        return (await db.execute(select(func.count()).select_from(Alert))).scalar_one()


async def card_status(uid: str) -> CardStatus:
    async with WorkerSessionLocal() as db:
        return (await db.get(Card, uid)).status


# --- the admin events (spec 2026-09-17 section 3.4) ---------------------------------


async def test_a_held_exit_names_the_plate_it_expected_from_the_tag(fresh_db, events):
    """No entry plate was read, so the exit is compared with the registered
    tag's plate (decision B4), and the held-exit event says which plate that was."""
    await add_lanes()
    await add_tag("REG0001", "59F123456", MOTO)
    await capture("gate-moto-in", Direction.ENTRY, None)
    await tap("gate-moto-in", Direction.ENTRY, "REG0001")
    await capture("gate-moto-out", Direction.EXIT, "51K12345")
    await tap("gate-moto-out", Direction.EXIT, "REG0001")

    [pending] = data(events, "session_pending")
    assert (pending["vehicle_class"], pending["card_kind"]) == ("motorbike", None)
    [opened] = data(events, "session_open")
    assert (opened["vehicle_class"], opened["card_kind"]) == ("motorbike", "registered")
    [held] = data(events, "session_mismatch")
    assert held["expected_plate"] == "59F1-234.56"
    assert (held["plate_in"], held["plate_out"]) == (None, "51K-123.45")
    assert (held["vehicle_class"], held["card_kind"]) == ("motorbike", "registered")


async def test_a_closed_session_event_carries_its_class_and_card_kind(fresh_db, events):
    await add_lanes()
    await capture("gate-car-in", Direction.ENTRY, "51K12345")
    await tap("gate-car-in", Direction.ENTRY, "GUEST-1")
    await capture("gate-car-out", Direction.EXIT, "51K12345")
    await tap("gate-car-out", Direction.EXIT, "GUEST-1")

    [closed] = data(events, "session_closed")
    assert (closed["vehicle_class"], closed["card_kind"], closed["status"]) == (
        "car", "guest", "closed",
    )


# --- the engine's rules (spec 2026-09-17 sections 3.1, 3.3 and 3.5) -----------------


async def test_a_known_vehicle_without_a_class_takes_its_lanes(fresh_db, events):
    """A vehicle with no class gains the lane's; one with a class keeps it."""
    await add_lanes()
    async with WorkerSessionLocal() as db:
        db.add_all([
            Vehicle(plate_norm="59K12345", plate_text="59K-123.45"),
            Vehicle(plate_norm="51K12345", plate_text="51K-123.45", vehicle_class=CAR),
        ])
        await db.commit()
    await capture("gate-moto-in", Direction.ENTRY, "59K12345")
    await capture("gate-moto-in", Direction.ENTRY, "51K12345")
    assert await vehicle_class_of("59K12345") is MOTO
    assert await vehicle_class_of("51K12345") is CAR


async def test_a_node_reporting_its_lanes_class_raises_no_review(fresh_db, events):
    await add_lanes()
    await capture("gate-moto-in", Direction.ENTRY, "59K12345", reported=MOTO)
    await tap("gate-moto-in", Direction.ENTRY, "GUEST-1")
    session = await open_session("GUEST-1")
    assert session.vehicle_class is MOTO and not session.needs_review


async def test_a_tag_read_with_one_confusable_character_is_its_own_vehicle(fresh_db, events):
    """59F1234S6 is 59F123456 with the second 5 read as S. plates_match accepts
    it, so the entry is neither flagged nor alerted."""
    await add_lanes()
    await add_tag("REG0001", "59F123456", MOTO)
    await capture("gate-moto-in", Direction.ENTRY, "59F1234S6")
    await tap("gate-moto-in", Direction.ENTRY, "REG0001")
    session = await open_session("REG0001")
    assert not session.mismatch_flag and not session.needs_review
    assert await alert_count() == 0 and not data(events, "alert")


async def test_the_sim_sweep_raises_no_alert_and_leaves_real_cards_alone(fresh_db, events):
    """An old simulated session closes quietly and frees its card; a real one
    as old stays open, its card still in use."""
    three_hours_ago = datetime.now(UTC) - timedelta(hours=3)
    async with WorkerSessionLocal() as db:
        db.add_all([
            Card(uid="SIMG0001", status=CardStatus.IN_USE),
            Card(uid="REAL-0001", status=CardStatus.IN_USE),
        ])
        await db.flush()
        for uid, sim in (("SIMG0001", True), ("REAL-0001", False)):
            db.add(
                ParkingSession(
                    card_uid=uid, status=SessionStatus.OPEN, sim=sim, vehicle_class=MOTO,
                    entry_ts=three_hours_ago, created_at=three_hours_ago,
                )
            )
        await db.commit()
    async with WorkerSessionLocal() as db:
        assert await session_engine.sweep_open_sim_sessions(db) == 1
    assert await alert_count() == 0 and not data(events, "alert")
    assert await card_status("SIMG0001") is CardStatus.AVAILABLE
    assert await card_status("REAL-0001") is CardStatus.IN_USE
    assert await open_session("REAL-0001") is not None
```

- [ ] **Step 2: Create `platform/backend/tests/test_db_sessions_api.py`**

```python
"""The sessions API against PostgreSQL - spec 2026-09-24 section 6.1 (2b
follow-up T4): the CSV export's vehicle_class column, and what patch_session
returns, force-close included.

In-process on spl_pytest (tests/conftest.py), through the ASGI app with a real
operator's token. httpx's ASGI transport sends no lifespan events, so MQTT and
the scheduler never start.
"""

import csv
import io
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sp_schemas import CardStatus, SessionStatus, UserRole, VehicleClass
from sqlalchemy import select

from app.core.security import create_access_token
from app.db import WorkerSessionLocal
from app.main import app
from app.models import AuditLog, Card, ParkingSession, User

pytestmark = pytest.mark.db

MOTO, CAR = VehicleClass.MOTORBIKE, VehicleClass.CAR
UTF8_BOM = "\ufeff"


async def operator_headers() -> dict[str, str]:
    """A bearer token for a real operator row: current_user looks it up."""
    async with WorkerSessionLocal() as db:
        user = User(username="operator", password_hash="x", role=UserRole.OPERATOR)
        db.add(user)
        await db.commit()
        token = create_access_token(user.id, user.username, user.role)
    return {"Authorization": f"Bearer {token}"}


def api() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def add_session(uid: str, card_status=CardStatus.AVAILABLE, **fields) -> int:
    """A card and one session on it. The session's id."""
    async with WorkerSessionLocal() as db:
        db.add(Card(uid=uid, status=card_status))
        await db.flush()
        session = ParkingSession(card_uid=uid, **fields)
        db.add(session)
        await db.commit()
        return session.id


async def card_status_of(uid: str) -> CardStatus:
    async with WorkerSessionLocal() as db:
        return (await db.get(Card, uid)).status


async def test_the_sessions_csv_carries_each_sessions_class(fresh_db):
    headers = await operator_headers()
    hour_ago = datetime.now(UTC) - timedelta(hours=1)
    for minute, (uid, vehicle_class) in enumerate(
        [("GUEST-1", MOTO), ("GUEST-2", CAR), ("GUEST-3", None)]
    ):
        created = hour_ago + timedelta(minutes=minute)
        await add_session(
            uid, status=SessionStatus.CLOSED, vehicle_class=vehicle_class,
            entry_ts=created, exit_ts=created + timedelta(minutes=30), created_at=created,
        )
    async with api() as client:
        response = await client.get("/api/v1/export/sessions.csv", headers=headers)
    assert response.status_code == 200, response.text
    assert response.text.startswith(UTF8_BOM)
    rows = list(csv.DictReader(io.StringIO(response.text.removeprefix(UTF8_BOM))))
    assert [(row["card_uid"], row["vehicle_class"]) for row in rows] == [
        ("GUEST-1", "motorbike"), ("GUEST-2", "car"), ("GUEST-3", ""),
    ]


async def test_a_force_close_returns_the_closed_session_and_frees_its_card(fresh_db):
    headers = await operator_headers()
    entry = datetime.now(UTC) - timedelta(hours=1)
    session_id = await add_session(
        "GUEST-1", card_status=CardStatus.IN_USE, status=SessionStatus.OPEN,
        vehicle_class=MOTO, plate_in="59K12345", entry_ts=entry, created_at=entry,
    )
    async with api() as client:
        response = await client.patch(
            f"/api/v1/sessions/{session_id}",
            json={"force_close": True, "note": "left without tapping"},
            headers=headers,
        )
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["id"], body["status"], body["plate_in"]) == (
        session_id, "force_closed", "59K-123.45",
    )
    assert body["exit_ts"] is not None and body["duration_s"] >= 3600
    assert (body["vehicle_class"], body["card_kind"]) == ("motorbike", "guest")
    assert await card_status_of("GUEST-1") is CardStatus.AVAILABLE
    async with WorkerSessionLocal() as db:
        query = select(AuditLog).where(AuditLog.action == "session.patch")
        [row] = (await db.execute(query)).scalars().all()
    assert row.detail == {
        "changes": {"status": ["open", "force_closed"]}, "note": "left without tapping",
    }


async def test_a_plate_correction_returns_the_display_form_and_keeps_the_ocrs(fresh_db):
    """The correction answers in display form and keeps the OCR's answer; a
    closed session cannot be force-closed."""
    headers = await operator_headers()
    entry = datetime.now(UTC) - timedelta(hours=2)
    session_id = await add_session(
        "GUEST-1", status=SessionStatus.CLOSED, vehicle_class=MOTO, plate_in="59K12345",
        entry_ts=entry, exit_ts=entry + timedelta(hours=1), created_at=entry,
    )
    async with api() as client:
        corrected = await client.patch(
            f"/api/v1/sessions/{session_id}", json={"plate_in": "59K-123.46"}, headers=headers
        )
        again = await client.patch(
            f"/api/v1/sessions/{session_id}", json={"force_close": True}, headers=headers
        )
    assert corrected.status_code == 200, corrected.text
    body = corrected.json()
    assert (body["plate_in"], body["plate_in_original"]) == ("59K-123.46", "59K-123.45")
    assert again.status_code == 409, again.text
    assert again.json()["detail"] == "Session is already closed"
```

- [ ] **Step 3: Run them**

Run: `CHECK --only lint,backend-tests,db`
Expected: `lint pass`; `backend-tests pass` with `473 passed, 16 skipped`; `db pass` with
`16 passed, 473 deselected` (7 scenarios, 6 engine tests, 3 API tests); `LEFTOVERS` empty after.

- [ ] **Step 4: The event test catches a lost field**

In `platform/backend/app/services/session_engine.py`, in the `session_mismatch` payload inside
`_close_exit`, change `"expected_plate": format_plate(expected),` to `"expected_plate": None,`.

Run: `CHECK --only db`
Expected: `test_a_held_exit_names_the_plate_it_expected_from_the_tag` fails; `db FAIL`.

Restore it:

```bash
git -C D:/SmartParkingLot/.claude/worktrees/checks-2c1 checkout -- platform/backend/app/services/session_engine.py
```

- [ ] **Step 5: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/checks-2c1 add platform/backend/tests/test_db_engine.py platform/backend/tests/test_db_sessions_api.py
git -C D:/SmartParkingLot/.claude/worktrees/checks-2c1 commit -m "test: the engine's admin events and rules, and the sessions API, against PostgreSQL" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 6: A seed re-run keeps an operator's tag (D4)

Spec §6.4. The one behaviour change; test first.

**Files:**
- Create: `platform/backend/tests/test_db_seed.py`
- Modify: `platform/backend/scripts/seed.py` (`seed_fleet`, a new `_operator_bound_tag`)

**Interfaces:**
- Consumes: `fresh_db` and the `db` marker (Task 3).
- Produces: `seed_fleet(session)` prints
  `fleet: <plate> keeps its operator-bound tag <uid>; fleet tag <REG…> not bound` for each skipped
  vehicle, and then `fleet: <n> registered vehicles and tags`, `n` being the vehicles it bound.

- [ ] **Step 1: Write the failing test**

Create `platform/backend/tests/test_db_seed.py`:

```python
"""A seed re-run keeps what an operator bound - spec 2026-09-24 section 6.4
(decision D4; 2b follow-up T7).

In-process on spl_pytest (tests/conftest.py). The synthetic history is stubbed
out: the fleet step is what a re-run used to trip over, and history would add
a minute to every run.
"""

import pytest
from sp_schemas import CardKind
from sp_schemas.plate import format_plate
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Card, Vehicle
from scripts import demo_fleet, seed

pytestmark = pytest.mark.db


@pytest.fixture
def no_history(monkeypatch):
    monkeypatch.setattr(seed, "ensure_topology", lambda session: [])
    monkeypatch.setattr(seed, "generate", lambda session, slots, days: None)


@pytest.fixture
def database():
    engine = create_engine(settings.sync_database_url)
    yield engine
    engine.dispose()


async def test_a_rerun_keeps_an_operator_bound_tag_and_says_so(
    fresh_db, no_history, database, capsys
):
    member = demo_fleet.FLEET[0]
    assert seed.main([]) == 0

    # An operator moves this vehicle to a tag of their own, as the cards API
    # does: the fleet tag becomes a guest card first, then the new tag is bound.
    with Session(database) as db:
        query = select(Vehicle).where(Vehicle.plate_norm == member.plate_norm)
        vehicle = db.execute(query).scalars().one()
        fleet_tag = db.get(Card, member.tag_uid)
        fleet_tag.kind, fleet_tag.vehicle_id = CardKind.GUEST, None
        db.flush()
        db.add(Card(uid="OPER-0001", kind=CardKind.REGISTERED, vehicle_id=vehicle.id))
        vehicle.owner_name, vehicle.owner_ref = "An operator's owner", "OP-1"
        db.commit()
        vehicle_id = vehicle.id
    capsys.readouterr()

    assert seed.main([]) == 0

    printed = capsys.readouterr().out
    assert (
        f"fleet: {format_plate(member.plate_norm)} keeps its operator-bound tag OPER-0001; "
        f"fleet tag {member.tag_uid} not bound"
    ) in printed
    with Session(database) as db:
        assert db.get(Card, "OPER-0001").vehicle_id == vehicle_id
        fleet_tag = db.get(Card, member.tag_uid)
        assert (fleet_tag.kind, fleet_tag.vehicle_id) == (CardKind.GUEST, None)
        vehicle = db.get(Vehicle, vehicle_id)
        assert (vehicle.owner_name, vehicle.owner_ref) == ("An operator's owner", "OP-1")
        fleet_tags_bound = db.execute(
            select(func.count())
            .select_from(Card)
            .where(Card.kind == CardKind.REGISTERED, Card.uid.startswith("REG"))
        ).scalar_one()
        assert fleet_tags_bound == len(demo_fleet.FLEET) - 1
```

- [ ] **Step 2: Watch it fail**

Run: `CHECK --only db`
Expected: `test_a_rerun_keeps_an_operator_bound_tag_and_says_so` fails with an `IntegrityError`
naming `uq_cards_registered_vehicle`, raised by the second `seed.main([])`. Every other `db` test
passes.

- [ ] **Step 3: The fix**

In `platform/backend/scripts/seed.py`, make `seed_fleet` read as below, and add
`_operator_bound_tag` right after it. The changes are the docstring's second paragraph, the
`bound` counter, the operator-tag check at the top of the loop, and the final `print`. Keep the
rest of the loop body exactly as Task 2 left it.

```python
def seed_fleet(session: Session) -> None:
    """The registered demo fleet and its tags (spec 2026-09-17 section 7). The
    mock drives the same vehicles (scripts.demo_fleet). Idempotent: an existing
    vehicle or card is updated in place.

    A seed never overrides an operator's data (spec 2026-09-24 section 6.4,
    decision D4). A fleet vehicle an operator has since bound to another
    registered tag is left exactly as the operator left it - its tag, class and
    owner - and its fleet tag stays unbound. Binding the fleet tag anyway would
    break uq_cards_registered_vehicle and abort the whole re-run.
    """
    now = datetime.now(UTC)
    bound = 0
    for member in demo_fleet.FLEET:
        vehicle = session.execute(
            select(Vehicle).where(Vehicle.plate_norm == member.plate_norm)
        ).scalars().first()
        operator_tag = _operator_bound_tag(session, vehicle, member.tag_uid)
        if operator_tag is not None:
            print(
                f"fleet: {format_plate(member.plate_norm)} keeps its operator-bound tag "
                f"{operator_tag}; fleet tag {member.tag_uid} not bound"
            )
            continue
        if vehicle is None:
            vehicle = Vehicle(
                plate_norm=member.plate_norm, first_seen=now, last_seen=now, visit_count=0
            )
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
        bound += 1
    session.flush()
    print(f"fleet: {bound} registered vehicles and tags")


def _operator_bound_tag(session: Session, vehicle: Vehicle | None, fleet_tag: str) -> str | None:
    """The registered tag other than the fleet's own bound to `vehicle`, if any."""
    if vehicle is None:
        return None
    return session.execute(
        select(Card.uid).where(
            Card.kind == CardKind.REGISTERED,
            Card.vehicle_id == vehicle.id,
            Card.uid != fleet_tag,
        )
    ).scalars().first()
```

- [ ] **Step 4: Watch it pass**

Run: `CHECK --only lint,backend-tests,db`
Expected: all three pass. `db`: `17 passed`, the seed scenario (`test_scenario[seed]`) among them.
`backend-tests`: `473 passed, 17 skipped`, `test_seed_cli.py` included.

- [ ] **Step 5: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/checks-2c1 add platform/backend/tests/test_db_seed.py platform/backend/scripts/seed.py
git -C D:/SmartParkingLot/.claude/worktrees/checks-2c1 commit -m "fix: a seed re-run keeps an operator-bound fleet tag and says so" -m "Decision D4 of plan 2c-1: a seed never overrides an operator's data. A re-run without --reset used to abort on uq_cards_registered_vehicle once an operator had bound another tag to a demo-fleet vehicle." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 7: The unit-test gaps

Spec §6.2, except the supervisor (Task 8). These pin existing behaviour; the import-form guard is
test code, widened.

**Files:**
- Modify: `platform/backend/tests/test_session_rules.py`
- Modify: `platform/backend/tests/test_fee.py`
- Modify: `platform/shared/sp_schemas/tests/test_plate.py`
- Modify: `platform/backend/tests/test_availability.py`
- Modify: `platform/backend/tests/test_migration_matches_models.py`
- Modify: `platform/backend/tests/test_sim_reset_route.py`
- Create: `platform/backend/tests/test_fee_quote_route.py`

**Interfaces:**
- Consumes: nothing from earlier tasks but the clean lint baseline.
- Produces: nothing later tasks use.

- [ ] **Step 1: `choose_policy`'s tie-break**

In `platform/backend/tests/test_session_rules.py`, after
`test_a_session_without_a_class_uses_only_the_default`, add:

```python
def test_the_lowest_id_wins_between_two_policies_of_one_class():
    """Migration 0004 leaves one active policy per class; were there ever two,
    the choice must not depend on the order the query returned them in."""
    older, newer = _policy(4, MOTO), _policy(9, MOTO)
    assert choose_policy([newer, older], MOTO) is older
    assert choose_policy([older, newer], MOTO) is older
    first_default, second_default = _policy(3, None), _policy(8, None)
    assert choose_policy([second_default, first_default], CAR) is first_default
```

- [ ] **Step 2: `policy_row`**

In `platform/backend/tests/test_fee.py`, add `policy_row` to the
`from app.services.fee import …` line, and add the import `from sp_schemas.api import FeePolicyIn`.
At the end of the file, add:

```python
def test_a_block_policy_is_stored_with_a_flat_fee_of_zero():
    """flat_fee is NOT NULL, and a block policy has none (2b follow-up T1)."""
    row = policy_row(FeePolicyIn(name="Hourly", mode=FeeMode.BLOCK))
    assert (row.mode, row.flat_fee, row.first_block_fee) == (FeeMode.BLOCK, 0, 10_000)


def test_a_flat_policy_keeps_its_fee_and_class():
    body = FeePolicyIn(
        name="Motorbike", vehicle_class=VehicleClass.MOTORBIKE, mode=FeeMode.FLAT, flat_fee=2_000
    )
    row = policy_row(body)
    assert (row.flat_fee, row.vehicle_class, row.id) == (2_000, VehicleClass.MOTORBIKE, None)
```

Then run `RUFF check --no-cache --fix D:/SmartParkingLot/.claude/worktrees/checks-2c1/platform/backend/tests/test_fee.py`
to place the new import.

- [ ] **Step 3: `plates_match` at length 10**

At the end of `platform/shared/sp_schemas/tests/test_plate.py`, add:

```python
def test_the_index_3_tolerance_is_for_lengths_8_and_9_only():
    """At length 9 a B read as 8 at index 3 is one misread. No plate has 10
    characters, so the same difference there is two different strings
    (foundation follow-up: no test failed when the length guard was removed)."""
    assert plates_match("51AB12345", "51A812345") is True
    assert plates_match("51AB123456", "51A8123456") is False
```

- [ ] **Step 4: `summarise` at its edges**

At the end of `platform/backend/tests/test_availability.py`, add:

```python
def test_an_empty_lot_counts_nothing():
    payload = summarise([], NOW)
    counts = {key: payload[key] for key in ("total", "free", "occupied", "unknown")}
    assert counts == {"total": 0, "free": 0, "occupied": 0, "unknown": 0}
    assert (payload["zones"], payload["classes"], payload["slots"]) == ([], [], [])
    assert (payload["updated_at"], payload["stale"]) == (NOW.isoformat(), False)


def test_a_class_with_no_bays_is_absent_rather_than_zero():
    """session_rules.free_for_class then falls back to the lot-wide count for
    it: a known behaviour, listed in the 2b follow-ups."""
    payload = summarise([slot_row("M1-01", M1, "free")], NOW)
    assert [entry["vehicle_class"] for entry in payload["classes"]] == ["motorbike"]
```

- [ ] **Step 5: The frozen-migration guard catches every import form**

In `platform/backend/tests/test_migration_matches_models.py`, replace the whole function
`test_migration_0001_does_not_depend_on_the_live_models` with:

```python
def _is_live_model_module(name: str) -> bool:
    """sqlmodel or app.models, or anything under either."""
    return any(name == root or name.startswith(f"{root}.") for root in ("sqlmodel", "app.models"))


def _live_model_dependencies(source: str) -> list[str]:
    """What in a migration's source ties it to the live models: an import of
    app.models or sqlmodel in any form, or a create_all() call. `from X import
    Y` counts as both X and X.Y, which is how `from app import models` is caught.
    The first version of this guard missed `from app.models.core import ...`,
    `import app.models` and sqlmodel (plan 2a follow-ups)."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found += [alias.name for alias in node.names if _is_live_model_module(alias.name)]
        elif isinstance(node, ast.ImportFrom) and node.module:
            dotted = [node.module, *(f"{node.module}.{alias.name}" for alias in node.names)]
            found += [name for name in dotted if _is_live_model_module(name)]
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr == "create_all":
                found.append("create_all()")
    return found


def test_migration_0001_does_not_depend_on_the_live_models():
    assert _live_model_dependencies(MIGRATION_0001_PATH.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize(
    "source",
    [
        "from app.models import Zone",
        "from app import models",
        "from app.models.core import Zone",
        "import app.models",
        "import app.models.core as core",
        "from sqlmodel import SQLModel",
        "import sqlmodel",
        "SQLModel.metadata.create_all(connection)",
    ],
)
def test_the_frozen_migration_guard_catches_every_form(source):
    assert _live_model_dependencies(source), source


def test_the_frozen_migration_guard_allows_what_0001_uses():
    source = "import sqlalchemy as sa\nfrom alembic import op\nfrom pathlib import Path\n"
    assert _live_model_dependencies(source) == []
```

After `test_frozen_0001_sql_splits_into_statements`, add:

```python
def test_frozen_0001_refuses_a_dollar_quoted_body():
    module = _load_migration_0001()
    with pytest.raises(ValueError, match="dollar-quoted"):
        module._statements("CREATE FUNCTION f() RETURNS int AS $$ SELECT 1; $$ LANGUAGE sql;\n")


def test_frozen_0001_refuses_sql_that_stops_inside_a_statement():
    module = _load_migration_0001()
    with pytest.raises(ValueError, match="middle of a statement"):
        module._statements("CREATE TABLE public.t (\n    id integer\n);\nCREATE TABLE public.u (\n")


def test_frozen_0001_skips_comments_and_blank_lines():
    module = _load_migration_0001()
    sql = (
        "-- a comment\n\nCREATE TABLE public.t (\n    id integer\n);\n"
        "  -- an indented comment\nALTER TABLE public.t OWNER TO spl;\n"
    )
    assert module._statements(sql) == [
        "CREATE TABLE public.t (\n    id integer\n);",
        "ALTER TABLE public.t OWNER TO spl;",
    ]
```

- [ ] **Step 6: The reset's token boundary, and a second reset**

At the end of `platform/backend/tests/test_sim_reset_route.py`, add:

```python
def test_a_31_character_token_is_refused():
    with pytest.raises(ValidationError, match="SIM_CONTROL_TOKEN"):
        Settings(sim_control_token="t" * 31)


def test_a_32_character_token_is_kept():
    assert Settings(sim_control_token="t" * 32).sim_control_token == "t" * 32


def test_each_reset_answers_with_its_own_counts_and_audit_row(monkeypatch, fake_db):
    """A second call is answered like the first. The engine is stubbed here; that
    a second retirement finds nothing is pinned by db_scenarios/sim_reset.py."""
    monkeypatch.setattr(settings, "sim_control_token", TOKEN)
    counts = iter([
        session_engine.SimRetirement(closed=3, abandoned=1, failed=0),
        session_engine.SimRetirement(closed=0, abandoned=0, failed=0),
    ])

    async def retire(session):
        return next(counts)

    monkeypatch.setattr(session_engine, "retire_sim_sessions", retire)
    first = post({"Authorization": f"Bearer {TOKEN}"})
    second = post({"Authorization": f"Bearer {TOKEN}"})
    assert (first.status_code, second.status_code) == (200, 200), second.text
    assert second.json() == {"closed": 0, "abandoned": 0, "failed": 0}
    assert [row.detail for row in fake_db.added] == [
        {"closed": 3, "abandoned": 1, "failed": 0},
        {"closed": 0, "abandoned": 0, "failed": 0},
    ]
    assert fake_db.commits == 2
```

- [ ] **Step 7: `fee_quote` over HTTP**

Create `platform/backend/tests/test_fee_quote_route.py`:

```python
"""GET and POST /api/v1/settings/fee_quote refuse a naive time with a 422 -
spec 2026-09-24 section 6.2 (foundation follow-up: no HTTP-level test).

compute_fee raises ValueError for a time with no zone, and both routes answer
it as the client's error, never a 500. Through the ASGI app, with the user, the
database and the active policy stubbed: no lifespan runs, so nothing connects.
"""

import asyncio

import httpx
import pytest
from sp_schemas import FeeMode, UserRole

from app.api import deps
from app.api.v1 import admin_misc
from app.db import get_session
from app.main import app
from app.models import FeePolicy, User

PATH = "/api/v1/settings/fee_quote"
ENTRY = "2026-09-24T08:00:00+07:00"
EXIT = "2026-09-24T09:00:00+07:00"
NAIVE_ENTRY = "2026-09-24T08:00:00"
NAIVE_EXIT = "2026-09-24T09:00:00"
DRAFT = {"name": "Draft", "mode": "flat", "flat_fee": 2_000}


@pytest.fixture(autouse=True)
def signed_in(monkeypatch):
    """A viewer is enough: both routes need only a signed-in user."""

    async def no_database():
        yield None

    async def motorbike_policy(session, vehicle_class=None):
        return FeePolicy(
            id=1, name="Motorbike", mode=FeeMode.FLAT, flat_fee=2_000, currency="VND",
            is_active=True,
        )

    app.dependency_overrides[get_session] = no_database
    app.dependency_overrides[deps.current_user] = lambda: User(
        id=1, username="viewer", password_hash="x", role=UserRole.VIEWER
    )
    monkeypatch.setattr(admin_misc, "get_active_policy", motorbike_policy)
    yield
    app.dependency_overrides.pop(get_session, None)
    app.dependency_overrides.pop(deps.current_user, None)


def send(method: str, **kwargs) -> httpx.Response:
    async def go() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.request(method, PATH, **kwargs)

    return asyncio.run(go())


def test_a_quote_between_two_aware_times_is_answered():
    response = send("GET", params={"entry_ts": ENTRY, "exit_ts": EXIT})
    assert response.status_code == 200, response.text
    assert (response.json()["fee"], response.json()["policy_id"]) == (2_000, 1)


@pytest.mark.parametrize(
    ("entry_ts", "exit_ts", "field"),
    [(ENTRY, NAIVE_EXIT, "exit_ts"), (NAIVE_ENTRY, NAIVE_EXIT, "entry_ts")],
    ids=["naive exit", "both naive"],
)
def test_a_quote_with_a_naive_time_is_a_422(entry_ts, exit_ts, field):
    response = send("GET", params={"entry_ts": entry_ts, "exit_ts": exit_ts})
    assert response.status_code == 422, response.text
    # compute_fee's own message, not FastAPI's validation list: the refusal
    # came from the tariff, as the route intends.
    assert response.json()["detail"].startswith(f"{field} is a naive datetime")


def test_a_draft_quote_between_two_aware_times_is_answered():
    response = send("POST", json={"policy": DRAFT, "entry_ts": ENTRY, "exit_ts": EXIT})
    assert response.status_code == 200, response.text
    assert (response.json()["fee"], response.json()["policy_id"]) == (2_000, None)


def test_a_draft_quote_with_a_naive_time_is_a_422():
    response = send("POST", json={"policy": DRAFT, "entry_ts": ENTRY, "exit_ts": NAIVE_EXIT})
    assert response.status_code == 422, response.text
    assert response.json()["detail"].startswith("exit_ts is a naive datetime")
```

- [ ] **Step 8: Run them**

Run: `CHECK --only lint,schemas-tests,backend-tests`
Expected: all three pass; `98 passed` for the contract package; `498 passed, 17 skipped` for the
backend (25 new: 1 tie-break, 2 `policy_row`, 2 `summarise`, 12 migration, 3 reset, 5 fee quote).
pytest also lists 3 `StarletteDeprecationWarning`s from the fee-quote tests: `admin_misc.py` raises
`HTTP_422_UNPROCESSABLE_ENTITY`, which newer Starlette renames. That is application code, and out
of this plan's scope; leave it.

- [ ] **Step 9: Two of them catch the bug they exist for**

`check.py` runs Python with `PYTHONDONTWRITEBYTECODE=1`, so no stale bytecode can hide an edit.

1. In `platform/shared/sp_schemas/sp_schemas/plate.py`, delete the line
   `        and len(ca) in (8, 9)` inside `plates_match`.
   Run: `CHECK --only schemas-tests`
   Expected: `test_the_index_3_tolerance_is_for_lengths_8_and_9_only` fails; `schemas-tests FAIL`.
   Restore: `git -C D:/SmartParkingLot/.claude/worktrees/checks-2c1 checkout -- platform/shared/sp_schemas/sp_schemas/plate.py`
2. In `platform/backend/app/services/fee.py`, in `choose_policy`, change
   `ordered = sorted(active, key=lambda policy: policy.id or 0)` to `ordered = list(active)`.
   Run: `CHECK --only backend-tests`
   Expected: `test_the_lowest_id_wins_between_two_policies_of_one_class` fails.
   Restore: `git -C D:/SmartParkingLot/.claude/worktrees/checks-2c1 checkout -- platform/backend/app/services/fee.py`

- [ ] **Step 10: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/checks-2c1 add platform/backend/tests/test_session_rules.py platform/backend/tests/test_fee.py platform/shared/sp_schemas/tests/test_plate.py platform/backend/tests/test_availability.py platform/backend/tests/test_migration_matches_models.py platform/backend/tests/test_sim_reset_route.py platform/backend/tests/test_fee_quote_route.py
git -C D:/SmartParkingLot/.claude/worktrees/checks-2c1 commit -m "test: fill the unit-test gaps the reviews of plans 1 to 2b found" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 8: The mock's tests

Spec §6.3, and §6.2's supervisor branches. These pin existing behaviour.

**Files:**
- Modify: `platform/backend/tests/test_mock_journeys.py`
- Modify: `platform/backend/tests/test_mock_topology.py`

**Interfaces:**
- Consumes: nothing from earlier tasks.
- Produces: `RecordingClient` in `test_mock_topology.py`, a stand-in for `aiomqtt.Client`, used by
  that file's tests only.

- [ ] **Step 1: The journeys**

In `platform/backend/tests/test_mock_journeys.py`, replace
`test_a_failed_read_and_an_exit_mismatch_change_only_what_the_cameras_see` with these two tests:

```python
def test_a_failed_read_and_an_exit_mismatch_change_only_what_the_cameras_see(monkeypatch):
    monkeypatch.setattr(journeys, "ENTRY_READ_FAILURE", 1.0)
    monkeypatch.setattr(journeys, "EXIT_PLATE_MISMATCH", 1.0)
    journey = traffic().arrive(MOTO, 0.0)
    # plate_factory numbers plates in order: the vehicle's own is 59K100001, and
    # the exit camera reads another vehicle's, 59K100002.
    assert (journey.entry_plate, journey.exit_plate) == (None, "59K100002")


def test_an_exit_mismatch_reads_another_vehicles_plate(monkeypatch):
    monkeypatch.setattr(journeys, "EXIT_PLATE_MISMATCH", 1.0)
    journey = traffic().arrive(MOTO, 0.0)
    assert (journey.entry_plate, journey.exit_plate) == ("59K100001", "59K100002")
```

After the helper `to_exit_wait`, add:

```python
def exit_captures(actions):
    """The exit cameras' captures among `actions`."""
    return [
        action
        for action in actions
        if isinstance(action, PublishGateEvent) and action.direction is Direction.EXIT
    ]
```

At the end of the file, add:

```python
def test_a_fleet_vehicle_that_leaves_normally_frees_its_tag_at_once(monkeypatch):
    """The _free_card fleet branch: no rest, so the tag can arrive again."""
    monkeypatch.setattr(journeys, "FLEET_SHARE", 1.0)
    t = traffic(fleet=[Member("REG0001", "59F123456", MOTO)])
    journey = t.arrive(MOTO, 0.0)
    to_exit_wait(t, journey, session_id=7)
    t.on_command("gate-moto-out", GateAction.OPEN, 7, 15, "session_closed", now=101.0)
    run(t, 102.0, 104.0)
    assert journey.phase is Phase.DONE
    assert "REG0001" not in t.fleet_in_journey and "REG0001" not in t.tag_resting_until
    again = t.arrive(MOTO, 105.0)
    assert (again.card_uid, again.fleet_tag) == ("REG0001", True)


def test_a_vehicle_queues_behind_a_held_exit_until_it_clears():
    t = traffic()
    held = t.arrive(MOTO, 0.0)
    to_exit_wait(t, held, session_id=7)  # at the exit barrier from here on: no OPEN comes
    behind = t.arrive(MOTO, 100.0)
    actions = run(t, 101.0, 109.0)
    assert behind.phase is Phase.ENTRY_WAIT
    t.on_command("gate-moto-in", GateAction.OPEN, 8, 15, "session_opened", now=109.5)
    actions += run(t, 110.0, 140.0)
    assert behind.phase is Phase.PARKED
    behind.due = 141.0  # dwell over
    actions += run(t, 141.0, 170.0)
    assert behind.phase is Phase.EXIT_QUEUE
    assert list(t.queues["gate-moto-out"]) == [held, behind]
    assert exit_captures(actions) == []
    t.on_command("gate-moto-out", GateAction.OPEN, None, 15, "manual: release", now=170.5)
    captures = exit_captures(run(t, 171.0, 174.0))
    assert [capture.plate for capture in captures] == [behind.exit_plate]
    assert held.phase is Phase.DONE and behind.phase is Phase.EXIT_TAP_DUE


def test_with_no_guest_card_free_an_arrival_is_refused_and_promises_no_bay():
    """arrive() answers None, as it does for a full class, and leaves no trace:
    no journey, no place in a queue, no promised bay. Logging the refusal is 2b
    follow-up T8's robustness item."""
    t = traffic()
    t.guest_cards = journeys.GuestCards(count=1)
    first = t.arrive(MOTO, 0.0)
    assert t.arrive(MOTO, 0.0) is None
    assert t.journeys == [first] and list(t.queues["gate-moto-in"]) == [first]
    assert sum(bay.reserved for bay in t.bays) == 1


def test_a_manual_open_at_the_entry_admits_the_waiting_vehicle_with_no_session():
    t = traffic()
    journey = t.arrive(MOTO, 0.0)
    run(t, 0.0, 8.0)
    assert journey.phase is Phase.ENTRY_WAIT
    assert t.on_command("gate-moto-in", GateAction.OPEN, None, 15, "manual: open", now=8.5) == [
        PublishBarrier("gate-moto-in", True, GateAction.OPEN, "manual: open")
    ]
    run(t, 9.0, 40.0)
    assert journey.phase is Phase.PARKED and journey.session_id is None
```

- [ ] **Step 2: A recording client for the topology tests**

In `platform/backend/tests/test_mock_topology.py`, add `from types import SimpleNamespace` to the
standard-library imports, and after `mock = _load_mock()` add:

```python
class RecordingClient:
    """Stands in for aiomqtt.Client: records what is published and subscribed,
    and hands `messages` to whoever iterates client.messages."""

    def __init__(self, messages=()):
        self.sent = []
        self.subscribed = []
        self._messages = list(messages)

    async def publish(self, topic, payload, qos=1, retain=False):
        self.sent.append((topic, payload, retain))

    async def subscribe(self, topic, qos=1):
        self.subscribed.append(topic)

    @property
    def messages(self):
        async def delivered():
            for message in self._messages:
                yield message

        return delivered()
```

In `test_actions_become_valid_mqtt_messages`, delete its local `class Client` and its
`client = Client()`, and write `client = RecordingClient()` in their place.

- [ ] **Step 3: The supervisor, the command loop and `perform()`**

At the end of `platform/backend/tests/test_mock_topology.py`, add:

```python
def test_the_supervisor_reports_a_cancelled_task():
    async def scenario():
        async def runs_forever():
            await asyncio.Event().wait()

        task = asyncio.create_task(runs_forever(), name="zone_loop")
        await asyncio.sleep(0)
        task.cancel()
        return await mock.run_until_first_failure([task], asyncio.Event())

    failure = asyncio.run(scenario())
    assert isinstance(failure, asyncio.CancelledError)
    assert str(failure) == "zone_loop was cancelled"


def test_the_supervisor_reports_a_task_that_ended_without_an_error():
    async def scenario():
        async def returns():
            return None

        task = asyncio.create_task(returns(), name="journey_loop")
        return await mock.run_until_first_failure([task], asyncio.Event())

    failure = asyncio.run(scenario())
    assert isinstance(failure, RuntimeError)
    assert str(failure) == "journey_loop ended without an error"


def car_in(payload: bytes) -> SimpleNamespace:
    """A message on gate-car-in's command topic."""
    return SimpleNamespace(topic="spl/v1/gate/gate-car-in/cmd", payload=payload)


def gate_command(action, reason: str) -> bytes:
    """A barrier command as the backend publishes it."""
    command = mock.GateCommand(event_id=mock.uuid7(), ts=mock.now(), action=action, reason=reason)
    return command.model_dump_json().encode("utf-8")


def test_the_command_loop_closes_a_barrier_and_drops_its_auto_close():
    """Every lane first reports its barrier closed. An OPEN then arms the
    auto-close, an unreadable command is skipped, and a CLOSE is published back
    as the gate's closed status, with the command's reason, and disarms it."""
    topology = mock.build_topology(load_nodes())
    client = RecordingClient([
        car_in(gate_command(mock.GateAction.OPEN, "manual: open")),
        car_in(b"not a command"),
        car_in(gate_command(mock.GateAction.CLOSE, "manual: close")),
    ])
    asyncio.run(mock.Mock(client, topology).command_loop())

    assert client.subscribed == ["spl/v1/gate/+/cmd"]
    statuses = [
        mock.GateStatus.model_validate_json(payload)
        for topic, payload, _ in client.sent
        if topic == "spl/v1/gate/gate-car-in/status"
    ]
    assert [(status.barrier, status.last_reason) for status in statuses] == [
        (mock.BarrierState.CLOSED, "simulator connected"),
        (mock.BarrierState.OPEN, "manual: open"),
        (mock.BarrierState.CLOSED, "manual: close"),
    ]
    assert "gate-car-in" not in topology.traffic.barrier_closes_at


def test_a_read_plate_is_published_normalised_and_in_its_display_form():
    client = RecordingClient()
    instance = mock.Mock(client, mock.build_topology(load_nodes()))
    action = mock.journeys.PublishGateEvent(
        "gate-moto-in", mock.Direction.ENTRY, "59F123456", mock.VehicleClass.MOTORBIKE,
        mock.VehicleType.SCOOTER, mock.ColorName.RED,
    )
    asyncio.run(instance.perform(action))
    [(topic, payload, retained)] = client.sent
    event = mock.GateEvent.model_validate_json(payload)
    assert (topic, retained) == ("spl/v1/gate/gate-moto-in/event", False)
    assert (event.plate_norm, event.plate_text) == ("59F123456", "59F1-234.56")
    assert 0.86 <= event.plate_conf <= 0.99 and not event.needs_review
    assert event.color_hex == mock.demo_fleet.COLOR_HEX[mock.ColorName.RED]
```

- [ ] **Step 4: Run them**

Run: `CHECK --only lint,backend-tests`
Expected: both pass; `507 passed, 17 skipped` (9 new: 5 in the journeys, 4 in the topology).

- [ ] **Step 5: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/checks-2c1 add platform/backend/tests/test_mock_journeys.py platform/backend/tests/test_mock_topology.py
git -C D:/SmartParkingLot/.claude/worktrees/checks-2c1 commit -m "test: the mock's supervisor, command loop and journey gaps" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 9: The frontend's tests, and `isArea` in the pure module

Spec §6.5.

**Files:**
- Modify: `platform/frontend/src/components/lot-plan-geometry.ts`
- Modify: `platform/frontend/src/components/lot-plan.tsx`
- Modify: `platform/frontend/tests/lot-plan-geometry.test.ts`
- Modify: `platform/frontend/tests/coalesce.test.ts`

**Interfaces:**
- Consumes: nothing from earlier tasks.
- Produces: `isArea(feature: LotFeature): feature is AreaFeature`, and the types `AreaKind` and
  `AreaFeature`, exported from `lot-plan-geometry.ts`.

- [ ] **Step 1: Move `isArea` into `lot-plan-geometry.ts`**

In `platform/frontend/src/components/lot-plan-geometry.ts`, change the type import to:

```ts
import type { Bounds, LotFeature, LotPlanGate, Point, VehicleClass } from "@/lib/types";
```

and right after the `boxOf` function, add:

```ts
/** The kinds the plan fills as areas. A lane is drawn as markings instead. */
export type AreaKind = "plaza" | "road" | "aisle";
export type AreaFeature = LotFeature & { kind: AreaKind };
const AREA_KINDS: readonly string[] = ["plaza", "road", "aisle"];

/**
 * A feature the plan fills (spec 2026-09-19 section 3.1). Any other kind - the
 * lane, or one a newer backend adds - is skipped, not drawn black.
 */
export function isArea(feature: LotFeature): feature is AreaFeature {
  return AREA_KINDS.includes(feature.kind);
}
```

In `platform/frontend/src/components/lot-plan.tsx`:
- Delete this block:
  ```ts
  type AreaKind = "plaza" | "road" | "aisle";
  type AreaFeature = LotFeature & { kind: AreaKind };
  const AREA_KINDS: readonly string[] = ["plaza", "road", "aisle"];

  /** A feature the component can fill. Any other kind is skipped, not drawn black. */
  function isArea(feature: LotFeature): feature is AreaFeature {
    return AREA_KINDS.includes(feature.kind);
  }
  ```
- Add `isArea,` to the `./lot-plan-geometry` import list, between `gateLabelBaselines,` and
  `labelBottom,`.
- In the `@/lib/types` import, drop `LotFeature`, which the component no longer names:
  ```ts
  import type { LotGeometry, Point, SlotState, VehicleClass } from "@/lib/types";
  ```

- [ ] **Step 2: The geometry tests**

In `platform/frontend/tests/lot-plan-geometry.test.ts`, add `isArea,` to the
`../src/components/lot-plan-geometry.ts` import list (between `gateLabelBaselines,` and
`labelBottom,`), and change the type import to:

```ts
import type { Bounds, LotFeature, Point } from "../src/lib/types.ts";
```

At the end of the file, add:

```ts
test("boxOf spans every point, and one point is a box of no size", () => {
  assert.deepEqual(boxOf([[1, 2], [-3, 5], [4, -1]]), { minX: -3, maxX: 4, minZ: -1, maxZ: 5 });
  assert.deepEqual(boxOf([[7, 8]]), { minX: 7, maxX: 7, minZ: 8, maxZ: 8 });
});

test("a 6 m segment, just its two corner clearances, gets one arrow per lane at its middle", () => {
  // Spec 2026-09-19 section 3.2: no arrow within 3 m of a corner, 1.5 m either side of the line.
  const chevrons = laneChevrons([[0, 0], [6, 0]]);
  assert.equal(chevrons.length, 2);
  for (const chevron of chevrons) {
    near(chevron.x, 3);
    near(Math.abs(chevron.z), 1.5);
    assert.deepEqual([chevron.dx, chevron.dz], [1, 0]);
  }
  assert.notEqual(chevrons[0].z, chevrons[1].z);
});

test("only plazas, roads and aisles are filled; a lane or an unknown kind is skipped", () => {
  const feature = (kind: string) => ({ kind, label: null, polygon: [] }) as unknown as LotFeature;
  assert.deepEqual(
    ["plaza", "road", "aisle", "lane", "fountain"].map((kind) => isArea(feature(kind))),
    [true, true, true, false, false],
  );
});
```

- [ ] **Step 3: The coalescer's idle `cancel()`**

At the end of `platform/frontend/tests/coalesce.test.ts`, add:

```ts
test("cancel with nothing pending does nothing, and the coalescer still works", (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  let flushed = 0;
  const refetch = coalesce(() => {
    flushed += 1;
  }, 1000);
  refetch.cancel();
  refetch.cancel();
  t.mock.timers.tick(5000);
  assert.equal(flushed, 0);
  refetch.trigger();
  t.mock.timers.tick(1000);
  assert.equal(flushed, 1);
});
```

- [ ] **Step 4: Run them, and build**

Run: `CHECK --only frontend,build`
Expected: both pass; 24 node tests (4 new).

- [ ] **Step 5: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/checks-2c1 add platform/frontend/src/components/lot-plan-geometry.ts platform/frontend/src/components/lot-plan.tsx platform/frontend/tests/lot-plan-geometry.test.ts platform/frontend/tests/coalesce.test.ts
git -C D:/SmartParkingLot/.claude/worktrees/checks-2c1 commit -m "test: the lot plan's area filter moves to the pure module, with its tests" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

- [ ] **Step 6: The skip test catches a lost filter**

In `platform/frontend/src/components/lot-plan-geometry.ts`, change
`const AREA_KINDS: readonly string[] = ["plaza", "road", "aisle"];` to
`const AREA_KINDS: readonly string[] = ["plaza", "road", "aisle", "lane", "fountain"];`.

Run: `CHECK --only frontend`
Expected: the `isArea` test fails; `frontend FAIL`.

Restore the committed file, then confirm:

```bash
git -C D:/SmartParkingLot/.claude/worktrees/checks-2c1 checkout -- platform/frontend/src/components/lot-plan-geometry.ts
```

Run: `CHECK --only frontend`
Expected: `frontend pass`.

---

### Task 10: The docs, and 2c-1 acceptance

Spec §7 and §8.

**Files:**
- Modify: `platform/README.md` ("Tests")
- Modify: `docs/superpowers/plans/2026-09-17-sessions-rfid-2b-followups.md`
- Modify: `docs/superpowers/plans/2026-09-15-lot-map-2a-followups.md`
- Modify: `docs/superpowers/plans/2026-09-10-motorbike-lot-foundation-followups.md`
- Modify: `docs/superpowers/plans/2026-09-23-lot-plan-redesign-2c2-followups.md`

**Interfaces:**
- Consumes: everything above.
- Produces: the finished branch.

- [ ] **Step 1: The README's "Tests" section**

In `platform/README.md`, replace the "Tests" section's opening, from `## Tests` down to (not
including) the paragraph that starts `The tests that matter, per the build guide:`, with:

````markdown
## Tests

One command runs every check the project has (plan 2c-1). From `platform/`:

```bash
.venv/Scripts/python.exe check.py        # .venv/bin/python on Linux and macOS
```

It runs seven gates in order, each in its own subprocess, and ends with a table of their results.
Every gate runs even after one fails, and the exit code is 0 only when every gate that ran passed.
Nothing is written into the working tree except `next build`'s git-ignored output.

| Gate | What it runs |
|---|---|
| `lint` | `ruff check` on `backend/`, `shared/sp_schemas/` and `sim/`, each under its own config |
| `schemas-tests` | the contract package's tests |
| `backend-tests` | the backend's tests; the `db` tests skip themselves here |
| `contract` | the JSON Schemas, the Unity DTOs, the broker ACL and `frontend/src/types/api.d.ts`, each regenerated into a temporary folder and compared with what is committed |
| `frontend` | `tsc --noEmit`, then the node tests in `frontend/tests/` |
| `build` | `next build` |
| `db` | the `db` tests, against a throwaway TimescaleDB container |

- `--fast` skips `build` and `db`.
- `--only db` runs just the named gates; list several with commas.
- `--keep-db` leaves the `db` gate's container running, and prints how to connect to it and
  remove it.

Before the first run:
- the host venv, with the backend's dev extras:
  `python -m pip install -e shared/sp_schemas -e "backend[dev]"`
- the frontend's packages: `npm ci` in `frontend/`
- Docker, for the `db` gate only

**The `db` marker.** A test that needs PostgreSQL is marked `db`. It runs only when
`SPL_TEST_PG_ADMIN_URL` names a throwaway server, so a plain `pytest` skips it. The `db` gate
starts one in a container named `spl-check-db-…`, bound to `127.0.0.1` on a port Docker picks, and
removes it afterwards; it never touches the compose stack. Each script in
`backend/tests/db_scenarios/` runs under `tests/test_db_scenarios.py` against its own fresh
database, and in-process tests use the `fresh_db` fixture.

`.github/workflows/contract.yml` runs the same checks on GitHub; a gate added to one is added to
the other. The repository has no remote yet, so the workflow has not run.
````

- [ ] **Step 2: The follow-ups 2c-1 resolves**

Append each sentence below to the end of the item it names, as the last line of that bullet.

In `docs/superpowers/plans/2026-09-17-sessions-rfid-2b-followups.md`:
- §2, **A CI job for the DB scenarios.**: "**Resolved in plan 2c-1,** except the two-session lock
  test, which comes with 2c-3's concurrency fixes: every scenario runs under
  `tests/test_db_scenarios.py`, in `platform/check.py`'s `db` gate and in the workflow's `db` job."
- §3 Tests, **T1:**: "**Resolved in plan 2c-1** (`tests/test_fee.py`)."
- **T2:**: "**Resolved in plan 2c-1** (`tests/test_db_engine.py`; the tie-break in
  `tests/test_session_rules.py`)."
- **T4:**: "**Resolved in plan 2c-1** (`tests/test_db_sessions_api.py`)."
- **T7:** (the seed re-run): "**Resolved in plan 2c-1:** the seed keeps an operator-bound tag and
  says so (decision D4), and `tests/test_db_seed.py` re-runs it. Still open, for 2c-3: a fleet tag
  that an operator has bound to *another* vehicle is re-bound to its fleet vehicle by the seed."
- **T8:** (the journey test gaps): "**Resolved in plan 2c-1** (`tests/test_mock_journeys.py`,
  `tests/test_mock_topology.py`)."
- **The reset's tests.**: "**Resolved in plan 2c-1** (`tests/test_sim_reset_route.py`)."
- **Line length.**: "**Resolved in plan 2c-1:** ruff runs in `platform/check.py` and in the
  workflow, and the tree is clean."

In `docs/superpowers/plans/2026-09-15-lot-map-2a-followups.md`, §4:
- "Ruff and cosmetic items in `tests/test_migration_matches_models.py`:": add a last sub-bullet
  "  - **Partly resolved in plan 2c-1:** ruff runs in the workflow and in `platform/check.py`, and
    the long lines and import order are fixed. The two loader items remain."
- "`test_migration_0001_does_not_depend_on_the_live_models` misses several import forms":
  "**Resolved in plan 2c-1:** the guard catches every form, and a test feeds it each one."
- "`test_frozen_0001_sql_splits_into_statements` is partly tautological":
  "**Partly resolved in plan 2c-1:** `_statements()`'s two `ValueError` branches and its comment
  handling are tested. The allowed-prefix rule remains."
- "`summarise()` has no test for a class with no rows, or for empty rows.":
  "**Resolved in plan 2c-1.**"
- "No test covers the supervisor's cancelled or ended-without-error branches.": "**The supervisor
  branches are resolved in plan 2c-1;** the occupancy test's bounds remain."
- "Older ruff items in `app/services/health.py`": "**Resolved in plan 2c-1.**"
- §5, **CI.**: "**Resolved in plan 2c-1:** the workflow installs the backend from `pyproject.toml`,
  its pins included."

In `docs/superpowers/plans/2026-09-10-motorbike-lot-foundation-followups.md`, §5:
- "`plates_match`: no test fails if the `len(ca) in (8, 9)` guard is removed.":
  "**Resolved in plan 2c-1.**"
- "`fee_quote`: no HTTP-level test asserts the 422 for naive timestamps.": "**Resolved in plan
  2c-1** (`tests/test_fee_quote_route.py`)."
- "CI's `types` job runs `npx --yes openapi-typescript` without `npm ci`": "**Resolved in plan
  2c-1:** the job runs `npm ci` and the lockfile's binary, and the `frontend` job runs
  `tsc --noEmit`."

In `docs/superpowers/plans/2026-09-23-lot-plan-redesign-2c2-followups.md`:
- **Move the unknown-kind skip into the pure module and test it.**: "**Resolved in plan 2c-1:**
  `isArea` lives in `lot-plan-geometry.ts`, with a test."
- **Test broadening for the layout helpers:**: "**Resolved in plan 2c-1.**"
- **Coalescer test broadening:**: "**Resolved in plan 2c-1.**"
- **CI:** (frontend tests in CI): "**Resolved in plan 2c-1:** the `frontend` gate and job run them."

- [ ] **Step 3: Commit the docs**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/checks-2c1 add platform/README.md docs/superpowers/plans/2026-09-17-sessions-rfid-2b-followups.md docs/superpowers/plans/2026-09-15-lot-map-2a-followups.md docs/superpowers/plans/2026-09-10-motorbike-lot-foundation-followups.md docs/superpowers/plans/2026-09-23-lot-plan-redesign-2c2-followups.md
git -C D:/SmartParkingLot/.claude/worktrees/checks-2c1 commit -m "docs: check.py in the README, and the follow-ups plan 2c-1 resolves" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

- [ ] **Step 4: Acceptance: every gate, twice**

Run: `CHECK`
Expected: all seven gates `pass`, exit code 0. `schemas-tests` 98 passed; `backend-tests`
`507 passed, 17 skipped`; `db` `17 passed`; 24 node tests.

Run `CHECK` a second time. Expected: the same.

Run: `LEFTOVERS`
Expected: no output.

- [ ] **Step 5: Acceptance: each gate fails on a deliberate break**

Work on a scratch branch. Nothing here is committed.

```bash
git -C D:/SmartParkingLot/.claude/worktrees/checks-2c1 switch -c checks-2c1-breaks
```

Make one break at a time. Run its gate, confirm `FAIL` in the table, then restore the file with
`git -C D:/SmartParkingLot/.claude/worktrees/checks-2c1 checkout -- <file>` before the next.

| Gate | The break | File | Run |
|---|---|---|---|
| `lint` | add `import os` as the first import | `platform/backend/app/services/fee.py` | `CHECK --only lint` |
| `backend-tests` | in `test_a_class_is_never_billed_on_another_class_policy`, `is None` becomes `is not None` | `platform/backend/tests/test_session_rules.py` | `CHECK --only backend-tests` |
| `contract` | add `note: str \| None = None` as the last field of `NodeHealth` | `platform/shared/sp_schemas/sp_schemas/mqtt.py` | `CHECK --only contract` |
| `frontend` (tsc) | append `export const broken: number = "not a number";` | `platform/frontend/src/lib/coalesce.ts` | `CHECK --only frontend` |
| `frontend` (node test) | the first `assert.equal(flushed, 1);` becomes `assert.equal(flushed, 2);` | `platform/frontend/tests/coalesce.test.ts` | `CHECK --only frontend` |
| `build` | add `import "./does-not-exist.css";` after the last import | `platform/frontend/src/app/board/page.tsx` | `CHECK --only build` |
| `db` | `assert summary.entries_today == 5, summary` becomes `== 6` | `platform/backend/tests/db_scenarios/sessions.py` | `CHECK --only db` |

What each failure must show:
- `lint`: F401 for `os`.
- `backend-tests`: the one failing test.
- `contract`: `JSON Schemas: DRIFT` with `node_health.json`'s diff, and the Unity DTO check failing.
- `frontend`, the tsc break: the TS2322 error; the node tests still pass.
- `frontend`, the node break: `tsc` passes; one node test fails.
- `build`: `Module not found` for `./does-not-exist.css`. (`tsc` does not resolve a side-effect
  import, so the `frontend` gate would pass on this one.)
- `db`: `test_scenario[sessions]` fails, and its output tail shows the `AssertionError`.

Afterwards, `LEFTOVERS` prints nothing, and
`git -C D:/SmartParkingLot/.claude/worktrees/checks-2c1 status --short` prints nothing. Then:

```bash
git -C D:/SmartParkingLot/.claude/worktrees/checks-2c1 switch checks-2c1
git -C D:/SmartParkingLot/.claude/worktrees/checks-2c1 branch -d checks-2c1-breaks
```

---

## After the merge

This is not a task. The controller runs these steps after the final review, once
`superpowers:finishing-a-development-branch` has merged the branch into `main`.

Nothing on the live stack changes. No image is rebuilt, and the mock keeps running the code it
started with; its `platform/sim` changes are line wraps and `UTC`, so its next ordinary restart
picks them up with no change in behaviour.

1. **Merge.** Call `ExitWorktree` with `action: "keep"`, then merge from the main checkout, as that
   skill directs. Run `D:/SmartParkingLot/platform/.venv/Scripts/python.exe D:/SmartParkingLot/platform/check.py`
   on the merged `main`: every gate passes.
2. **Remove the worktree and its branch.** There is no harness database to drop: `LEFTOVERS` prints
   nothing.

   ```bash
   git -C D:/SmartParkingLot worktree remove D:/SmartParkingLot/.claude/worktrees/checks-2c1
   git -C D:/SmartParkingLot branch -d checks-2c1
   ```
3. **Memory.** Record, in the auto-memory directory:
   - a new project memory: `platform/check.py` is the one command for every check (plan 2c-1,
     merged on the day of the merge). A plan's database work runs `check.py --only db`; no plan
     writes its own database harness again. The workflow mirrors it and has never run, because
     there is no remote. `REDIS_URL=redis://0.0.0.0:9/0` fails fast on Windows, where a closed
     `127.0.0.1` port costs two seconds per attempt.
   - in `host-python-venv.md`: `check.py` sets `PYTHONPATH`, `JWT_SECRET` and
     `PYTHONDONTWRITEBYTECODE` itself.
   - in `frontend-worktree-checks.md`: `check.py` needs `node_modules` from `npm ci`, and `tsc`
     passes without `next-env.d.ts` (checked on 2026-09-24).
