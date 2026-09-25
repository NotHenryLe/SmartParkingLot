# Plan 2c-1: one command for every check, and the missing tests (design)

**Date:** 2026-09-24
**Series:** plan 2c. 2c-2 (the lot-plan redesign) merged on 2026-09-24 as `bbbcfe9`. Then come
2c-3 (session and card rules), 2c-4 (node lifecycle and migration 0005) and 2c-5 (docs), in that
order.
**Status:** design approved in brainstorming on 2026-09-24. The implementation plan is
`docs/superpowers/plans/2026-09-24-checks-and-tests-2c1.md`; §11 records the clarifications made
while writing it.

---

## 1. Goal and scope

Every gate the project has today runs only when a plan's steps run it by hand:
- the backend and contract suites
- the JSON Schema, C# DTO, ACL and `api.d.ts` checks
- `tsc`

The GitHub workflow `.github/workflows/contract.yml` has never run, because the repository has no
git remote.

The database scenarios, which are the only tests of the engine, card and reset wiring against a
real PostgreSQL, need a harness script that each plan copies into its git-ignored workspace.

So 2c-3 and 2c-4 would change engine code with no gate that catches a regression.

2c-1 gives the project:
- one command that runs every check on this machine
- a workflow that runs the same checks on GitHub, for when a remote exists
- a clean lint baseline
- the tests the reviews of plans 1, 2a, 2b and 2c-2 found missing

### Decisions taken in brainstorming

| # | Decision |
|---|---|
| D1 | **Checks run in both places.** One committed command runs every gate locally, and the GitHub workflow mirrors it. |
| D2 | **Scope:** the check machinery **and** the missing tests. 2c-3 and 2c-4 start with their areas covered. |
| D3 | **Lint:** every ruff rule the project configures, all clean. One behaviour-neutral cleanup commit, then the gate. |
| D4 | **The seed re-run:** when an operator has bound a different registered tag to a demo-fleet vehicle, the seed keeps the operator's tag and prints a warning. A seed never overrides an operator's data. |
| D5 | **The database harness:** pytest wraps the unchanged scenario scripts. Each runs in a subprocess against its own fresh database. New database tests are ordinary pytest tests, marked `db`. |

---

## 2. The one command: `platform/check.py`

A Python script run with the host venv:
`D:/SmartParkingLot/platform/.venv/Scripts/python.exe platform/check.py`.
- It runs on Windows and in any POSIX shell. It uses no shell features.
- Each gate is a subprocess, with its working directory and environment set by the script. So a
  gate never depends on the caller's `cwd`, and multi-entry paths such as `PYTHONPATH` are built in
  Python, not in a shell.

### 2.1 Gates, in order

| # | Gate | What it runs |
|---|---|---|
| 1 | `lint` | `ruff check` on `platform/backend`, `platform/shared/sp_schemas` and `platform/sim` (each under its own ruff config) |
| 2 | `schemas-tests` | `pytest platform/shared/sp_schemas/tests` |
| 3 | `backend-tests` | `pytest platform/backend/tests` (the `db` tests skip themselves, §3.3) |
| 4 | `contract` | four drift checks: JSON Schemas exported to a temp folder and compared with `platform/shared/schemas`; `sim/unity/tools/generate_csharp_dtos.py --check`; `scripts.gen_nodes --check`; `openapi.json` emitted exactly as CI does it (`indent=2, sort_keys=True`) into a temp folder, fed to the lockfile's `openapi-typescript`, and the result compared with `src/types/api.d.ts` |
| 5 | `frontend` | `tsc --noEmit`, then `node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON --test "tests/*.test.ts"` |
| 6 | `build` | `next build` |
| 7 | `db` | the database gate (§3.1) |

- No gate writes into the working tree. The contract checks generate into temp folders and compare.
  The one exception is `next build`'s ignored `.next/` output.
- Every gate runs even after an earlier one fails, so one run reports everything.
- At the end, a table shows each gate's result (pass, fail or skipped) and its time. The exit code
  is 0 only if every gate that ran passed.

### 2.2 Options

- **`--fast`** skips the `build` and `db` gates, for quick loops while iterating.
- **`--only <gate>[,<gate>…]`** runs just the named gates. For example, `--only db` is what a plan
  runs in place of today's per-plan harness.
- **`--keep-db`** leaves the throwaway database container running after the `db` gate, and prints
  how to connect and how to remove it. It exists for debugging a failing scenario; by default the
  container is always removed.

### 2.3 Preconditions, checked up front, with a plain message when missing

- **The host venv** at `platform/.venv`, with the backend's `dev` extras (ruff, pytest,
  pytest-asyncio).
- **`platform/frontend/node_modules`,** installed with `npm ci`. `check.py` does not install
  packages itself; it names the command to run.
- **Docker,** for the `db` gate only. Without it, that gate fails with the reason; the other gates
  are unaffected.

---

## 3. The database harness

### 3.1 The `db` gate's throwaway database

1. **Start a container** from `timescale/timescaledb:latest-pg16`, the live database's image:
   - bound to `127.0.0.1`, on a host port Docker chooses (`-p 127.0.0.1::5432`)
   - with a random `POSTGRES_PASSWORD` generated per run
   - with a unique container name, `spl-check-db-<random>`
2. **Read the port back,** and wait until `pg_isready` answers.
3. **If the port cannot be bound, retry up to three times.** Windows reserves some port ranges, and
   a bind error there means the container never started.
4. **Run the database tests.** The gate runs `pytest -m db` in `platform/backend`, with
   `SPL_TEST_PG_ADMIN_URL=postgresql://postgres:<password>@127.0.0.1:<port>/postgres`.
5. **Always remove the container,** in a `finally` block and on Ctrl+C, unless `--keep-db` was
   given.

The gate never touches the live stack, the live database container, `spl`, redis or the broker. It
uses no compose project, so it cannot collide with the live `smartparkinglot` stack.

### 3.2 `platform/backend/tests/test_db_scenarios.py`: the scenario scripts

This file holds one parametrized test per script in `tests/db_scenarios/*.py`, marked `db`. Each
case:
1. **Creates a fresh database,** `spl_scn_<script name>`, through the admin URL, dropping any
   leftover first.
2. **Runs `alembic upgrade head` against it** in a subprocess. The exception is `migration_0004`,
   which walks the revisions itself and needs an empty database.
3. **Runs the script, unchanged, in a subprocess.**
   - Its working directory is `platform/backend`.
   - `PYTHONPATH` holds the backend and `platform/shared/sp_schemas`.
   - `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_USER`, `POSTGRES_PASSWORD` and `POSTGRES_DB` point
     at that database.
   - `REDIS_URL` points at a closed port, so publishes fail open, as under the old harness.
   - `MEDIA_DIR` is a fresh temp folder.
   - `JWT_SECRET` is the CI test secret.
4. **Passes** when the exit code is 0 and the last output line ends in `OK`. Every script ends with
   one: `ENGINE OK`, `SEED OK`, and so on.
5. **Drops the database.**

- On failure, the test shows the script's last 40 lines of output.
- A new scenario script dropped into `tests/db_scenarios/` is picked up without editing the test.

### 3.3 `platform/backend/tests/conftest.py`: in-process database tests

There is no `conftest.py` today. The new one does three things.

- **It registers the `db` marker,** also listed in `pyproject.toml`'s pytest markers.
- **It sets the database up before `app` is imported.** When `SPL_TEST_PG_ADMIN_URL` is set, at
  import time (pytest imports `conftest.py` before any test module, and so before `app`) it:
  - creates the database `spl_pytest`, dropping any leftover first
  - points the `POSTGRES_*` variables at it
  - sets `REDIS_URL` and `MEDIA_DIR` as §3.2 does
  - runs `alembic upgrade head` once
  - drops the database at the end of the session

  The app's engines are module globals, built from settings at import time, and seven modules
  import the session makers by name. So the database must be in the environment before `app` is
  first imported. That is why this happens at `conftest.py` import, not in a fixture.
- **It skips every `db` test when `SPL_TEST_PG_ADMIN_URL` is not set,** with the reason "no test
  database: run platform/check.py --only db". A plain `pytest` therefore stays database-free,
  exactly as today.

The **`fresh_db`** fixture (async, function-scoped) is for in-process database tests:
- **Before the test,** it truncates every application table except `alembic_version`, with
  `RESTART IDENTITY CASCADE`.
- **After the test,** it awaits `app.db.dispose_engines()`. asyncpg connections belong to the event
  loop that opened them, and pytest-asyncio gives each test a new loop.

---

## 4. The GitHub workflow

`.github/workflows/contract.yml` runs the same checks as `check.py`, split into jobs. A comment at
the top of each file names the other, so a new gate gets added to both.

| Job | Runs |
|---|---|
| `schemas` | unchanged: JSON Schemas, C# DTOs, broker ACL |
| `types` | `npm ci` in `platform/frontend`, then `node_modules/.bin/openapi-typescript` (the lockfile's version, replacing `npx --yes`), then the `api.d.ts` drift check |
| `lint` (new) | ruff on `platform/backend`, `platform/shared/sp_schemas`, `platform/sim` |
| `tests` | `pip install ./platform/shared/sp_schemas "./platform/backend[dev]"`, which replaces the hand-kept list, so pins such as `aiomqtt<3` come from `pyproject.toml` alone; then both suites |
| `frontend` (new) | Node 24; `npm ci`; `tsc --noEmit`; `node --test "tests/*.test.ts"`; `next build` |
| `db` (new) | a `timescale/timescaledb:latest-pg16` service with a `pg_isready` health check; the backend installed as in `tests`; `pytest -m db` with `SPL_TEST_PG_ADMIN_URL` pointing at the service |

- Every job is required; there is no advisory tier.
- Node 24 is used for the frontend job because `node --test` strips TypeScript types there without
  a flag. The frontend's Docker image stays on Node 22, since it only builds.

---

## 5. The lint cleanup (all clean)

**The configuration.** Until 2c-1 only the backend had a ruff configuration. The contract package
and the simulator fell back to ruff's own defaults, which ruff 0.16 widened to many more rule
families, so what they reported depended on the ruff version installed. 2c-1 therefore:
- gives `platform/shared/sp_schemas` (in its `pyproject.toml`) and `platform/sim` (a `ruff.toml`)
  the backend's rules: `E`, `F`, `I`, `UP` and `B` at 100 columns, for Python 3.12
- pins ruff to `>=0.16,<0.17` in the backend's `dev` extras, which the host venv, `check.py` and
  the workflow all install
- tells isort what the folder layout hides: in the backend, `alembic` is the third-party package,
  not the migrations folder; in the simulator, `journeys` and `scripts` are local

**Baseline on 2026-09-24, under that configuration:** 348 findings.
- `platform/backend`: 313.
  - 200 E501 (line too long)
  - 78 UP017 (`timezone.utc`)
  - 19 I001 (imports)
  - 6 F401 (unused imports)
  - 5 B905 (`zip` without `strict`)
  - 4 B904 (`raise` without `from`)
  - 1 B007 (unused loop variable)
- `platform/shared/sp_schemas`: 19.
  - 7 F811 and 6 E402: names imported a second time halfway down `tests/test_contract.py` and
    `tests/test_plate.py`. They are redundant imports, not duplicate tests.
  - 3 E501, 1 I001, 1 F401, and 1 UP046 (the generic `Page` model)
- `platform/sim`: 16, which are 15 E501 and 1 UP017.

The first draft of this section counted 317, 17 and 3, the last two under ruff's defaults.

**The cleanup is one commit, before the gate is switched on:**
- **`ruff check --fix`** for the safe automatic fixes. No reformatter runs over the code, so the
  diff stays line-for-line reviewable.
- **E501:** every long line wrapped by hand, following the surrounding style. The limit stays 100.
- **B904:** `raise … from err`, or `from None` where the cause is noise, case by case.
- **B905:** `strict=True` where the lengths must match, and an explicit `strict=False` where a
  shorter partner is intended. Each call site is judged, not defaulted.
- **B007:** rename the variable to `_`.
- **The contract package and simulator:**
  - the mid-file re-imports removed (F811, E402)
  - `Page` keeps `Generic[T]`, with a `noqa: UP046` and its reason: the class names the paged
    schemas in the OpenAPI document that `api.d.ts` is generated from, and a lint fix must not
    risk the contract

The full suites and the contract gates pass unchanged before and after. That is the proof that the
cleanup is behaviour-neutral.

---

## 6. The missing tests

Each item names what it pins. Everything here tests **existing** behaviour, except §6.4, which is a
behaviour change (D4).

### 6.1 Database tests (in-process, `db`, `fresh_db`)

- **Engine events.** The admin events carry `vehicle_class`, `card_kind` and `expected_plate`. The
  redis publish is replaced by a recorder, so the run has no "publish failed" noise.
- **Engine rules.** Each of these checks the database state:
  - an existing vehicle with no class gains its lane's class
  - a reported class that agrees with the lane raises no review
  - a registered tag matched to a plate differing by one confusable character is accepted
  - the simulated-session sweep raises no alert and leaves real sessions' cards untouched
- **Sessions API.**
  - `sessions.csv`, including its `vehicle_class` column.
  - `patch_session`'s return path, including the force-close branch.

### 6.2 Pure unit tests

- **Fee policy choice:** the `choose_policy` tie-break between two policies of the same class.
- **`policy_row`:** stores `flat_fee` as 0 for a block-mode policy.
- **`plates_match`:** a length-10 pair differing by one confusable character.
- **Fee quote:** `GET` and `POST fee_quote` answer 422 over HTTP (through the existing ASGI
  harness).
- **Availability:** `summarise()` with no rows, and with a class that has no rows.
- **The mock's supervisor:** `run_until_first_failure`'s cancelled and clean-exit branches.
- **Migration tests:** the migration 0001 import-form guard, and `_statements()`'s `ValueError`
  branches.
- **Sim reset:**
  - `SIM_CONTROL_TOKEN` at 31 characters is refused, and at 32 accepted.
  - The reset endpoint called twice returns sane results both times.

### 6.3 Mock journeys (`tests/test_mock_journeys.py`, `tests/test_mock_topology.py`)

- The exit-mismatch test asserts the actual mismatching plate, not merely `not None`.
- A fleet vehicle's normal close (the `_free_card` fleet branch).
- `command_loop` handling `CLOSE`.
- A queue forming behind a held exit.
- An empty guest pool: the arrival is refused, and the refusal is visible.
- `perform()` with a read plate.
- A manual entry `OPEN`.

### 6.4 The seed re-run (D4, a behaviour change)

- **The rule.** `seed_fleet` meets a fleet vehicle whose registered tag is not the fleet's own:
  an operator has bound another. The seed then:
  - leaves that registration alone
  - does not bind the fleet tag
  - prints `fleet: <plate> keeps its operator-bound tag <uid>; fleet tag <REG…> not bound`
  - carries on with the rest

  Today a re-run without `--reset` aborts on `uq_cards_registered_vehicle`.
- **The test** is a database test. It seeds, rebinds one fleet vehicle to another tag, re-runs the
  seed without `--reset`, and checks that the run completes, the operator's binding survives, and
  the warning is printed.

### 6.5 Frontend (node tests)

- **`boxOf`,** tested directly.
- **`laneChevrons`** on a segment exactly 6 m long (`usable === 0`).
- **`coalesce`:** `cancel()` with nothing pending is a no-op, and the coalescer still works
  afterwards.
- **The unknown-feature-kind skip** moves out of `lot-plan.tsx` into `lot-plan-geometry.ts`, as an
  exported predicate, and gets a test. It is the component behaviour most likely to break silently.

---

## 7. Rollout and acceptance

- **Nothing changes on the live stack.** There is no cutover, no seed and no database write. The
  `db` gate uses its own throwaway container.
- **Acceptance:**
  - `check.py` passes all seven gates on the finished branch.
  - It passes them again on a second run, which shows it is repeatable and that the throwaway
    container really goes: `docker ps -a` lists no `spl-check-db-*` afterwards.
  - On a scratch branch, discarded afterwards, one deliberate break per gate is shown to fail that
    gate. The breaks: a lint error, a failing unit test, schema drift, a TypeScript error, a failing
    node test, a build error, and a failing scenario.
- **The GitHub workflow is checked statically:** `actionlint`, if available, otherwise a careful
  read. It cannot run until a remote exists.

---

## 8. Documentation (made by the implementation plan)

- **`platform/README.md`, "Tests" section:** `check.py`, its gates and options, the preconditions,
  and the `db` marker. The old two-line recipe goes.
- **Follow-ups docs, CI and test-gap items marked resolved:**
  - `docs/superpowers/plans/2026-09-17-sessions-rfid-2b-followups.md`
  - `2026-09-15-lot-map-2a-followups.md`
  - `2026-09-10-motorbike-lot-foundation-followups.md`
  - `2026-09-23-lot-plan-redesign-2c2-followups.md`
- **Memory:** `check.py` is the one command; the GitHub workflow mirrors it and runs only once a
  remote exists; a plan's database checks use `check.py --only db`.

---

## 9. Risks

| Risk | Mitigation |
|---|---|
| The lint cleanup touches many files | One commit, no reformatter, hand-wrapped lines, and the full suites plus the contract gates before and after |
| A B905 `strict=True` turns a silent truncation into an error | Each call site is judged (§5), and the suites cover the paths |
| Windows refuses the port Docker picks | The `db` gate retries up to three times with a new container (§3.1) |
| A test leaves state in `spl_pytest` | `fresh_db` truncates before every test, and the database is recreated each session |
| asyncpg loop errors in in-process database tests | `fresh_db` disposes the engines after every test (§3.3) |
| The workflow cannot be exercised without a remote | It mirrors `check.py`, which does run; it is checked statically (§7) |

---

## 10. Out of scope

- **The two-session lock tests.** They come with 2c-3's concurrency fixes.
- **A visual render of the board's FULL states.** It stays a manual follow-up (2c-2 follow-ups §3).
- **ESLint for the frontend.** `tsc` is the frontend gate; `next lint` is not configured.
- **A git remote, or pushing anywhere.**

---

## 11. Clarifications made while planning (2026-09-24)

The implementation plan, `docs/superpowers/plans/2026-09-24-checks-and-tests-2c1.md`, rests on
these. §5's configuration and recount are the first of them.

- **§2 and §5, the order of work.** `check.py` lands first, so every later task, the lint cleanup
  included, is checked by the one command. Its `lint` gate reports the baseline until the cleanup
  commit; the workflow's `lint` job and the acceptance runs come after that commit.
- **§2, no writes.** The gates run pytest with `-p no:cacheprovider` and
  `PYTHONDONTWRITEBYTECODE=1`, ruff with `--no-cache`, and `tsc` with `--incremental false`.
  `next build` writes its git-ignored `.next/` and `next-env.d.ts`.
- **§2 and §3, the environment.** Every Python gate and every scenario gets a `PYTHONPATH` naming
  this checkout's backend and contract package: the host venv installs both editable from the main
  checkout, and a worktree must test its own code. They also get `PYTHONUTF8=1`, so no Windows
  console fails on Vietnamese output.
- **§3.1, readiness.** `pg_isready` runs over TCP inside the container, which waits out the
  image's restart after `initdb`; then `check.py` opens a real connection from the host.
- **§3.2 and §3.3, redis.** `REDIS_URL` is `redis://0.0.0.0:9/0`. On Windows a closed port on
  `127.0.0.1` costs about two seconds per connection attempt (2.06 s measured), while `0.0.0.0` is
  refused at once (0.01 s). On Linux it is simply a closed local port.
- **§3.2 and §3.3, safety.** The harness can create and drop only `spl_pytest` and `spl_scn_…`, so
  even a wrong admin URL can never drop `spl`.
- **§4, the `types` job.** It installs the backend from `pyproject.toml` too, and runs on Node 24
  like the `frontend` job.
- **§6.2, the reset called twice.** It is a route test with the engine stubbed: each call answers
  with its own counts and writes its own audit row. That a second retirement finds nothing is
  already pinned by `db_scenarios/sim_reset.py`.
- **§6.2, the import-form guard.** The guard itself is widened to catch every import form the 2a
  review found it missing, and a test feeds it each form.
- **§6.2 and §6.3, placement.** The supervisor tests go with the other mock tests.
- **§6.3, the empty guest pool.** "The refusal is visible" means that `arrive()` answers `None`
  and promises no bay. Logging the refusal stays 2b follow-up T8's robustness item, for 2c-3.
- **§6.4, the seed.** The skipped vehicle is left untouched: its tag, class and owner fields are
  the operator's registration. The warning gives the plate in display form (`59F1-234.56`). The
  mirror case, a fleet tag an operator has bound to *another* vehicle, is still re-bound by the
  seed; it is recorded as a 2c-3 follow-up.
- **Measured before planning.** All seven scenario scripts pass from the Windows host against a
  throwaway `timescale/timescaledb:latest-pg16` container, in about a minute, and `TRUNCATE` of
  the 17 tables takes 0.24 s. A dry run of the plan's code on a scratch copy of the backend passed
  every gate; the seed re-run test failed with `uq_cards_registered_vehicle` until the §6.4 fix,
  then passed.
