# Plan 2c-1 follow-ups: one command for every check, and the missing tests

This file lists what plan 2c-1 deliberately left undone. The plan is
`docs/superpowers/plans/2026-09-24-checks-and-tests-2c1.md`, and its spec is
`docs/superpowers/specs/2026-09-24-checks-and-tests-2c1-design.md`.

The items come from three places: the per-task reviews, the final whole-branch review, and its fix
wave. The execution ledger that recorded them lived in a git-ignored workspace; this file is where
they survive.

## 1. After the merge

Nothing on the live stack changes: no rebuild, no seed, no restart.
- **The backend.** The live image predates this branch. The next ordinary rebuild picks up the lint
  cleanup, which is behaviour-neutral, and the D4 seed change, which matters only when someone runs
  the seed.
- **The mock.** It bind-mounts `platform/sim` and keeps running the code it started with. Its
  changes are line wraps and `UTC` only, so its next ordinary restart picks them up with no change
  in behaviour.

Then:
1. **Merge.** Call `ExitWorktree` with `action: "keep"`, then merge from the main checkout. Run
   `D:/SmartParkingLot/platform/.venv/Scripts/python.exe D:/SmartParkingLot/platform/check.py` on
   the merged `main`: every gate passes.
2. **Remove the worktree and its branch.** No throwaway database container is left
   (`docker ps -a --filter name=spl-check-db-` prints nothing).

   ```bash
   git -C D:/SmartParkingLot worktree remove D:/SmartParkingLot/.claude/worktrees/checks-2c1
   git -C D:/SmartParkingLot branch -d checks-2c1
   ```

## 2. Deferred to 2c-3 or later

- **No lint gate covers `platform/check.py`.** The gate and the workflow lint only
  `platform/backend`, `platform/shared/sp_schemas` and `platform/sim`. No ruff configuration applies
  to `platform/check.py` implicitly, so a bare `ruff check` on it uses ruff 0.16's much wider
  defaults. Fix: a `platform/ruff.toml` with `extend = "backend/pyproject.toml"`, and `check.py` in
  both lint paths.
- **The workflow's `schemas` job misses a new, never-committed schema file.** `git diff --exit-code`
  ignores untracked files; `check.py`'s contract gate compares both folders and does catch it.
  Fix: fail on any output from `git status --porcelain -- platform/shared/schemas`.
- **A Ctrl+C during `docker run` can leak a throwaway container.** `start_database`'s retry loop
  runs before `gate_db`'s `try/finally`. The window is the few seconds of `docker run`, and a leaked
  container is a throwaway on `127.0.0.1` that `docker ps -a --filter name=spl-check-db-` shows.
  Fix: choose the names in `gate_db`, remove every attempted name in `finally`, and add a SIGTERM
  handler that raises `KeyboardInterrupt`.
- **D4 covers one case of an operator's binding.** Two are still overwritten by a seed re-run:
  - fleet tags swapped between two fleet vehicles
  - a fleet tag an operator turned back into a guest card, which a re-run registers again,
    rewriting its vehicle's owner and class

  Both are also noted in `seed_fleet`'s docstring and in the 2b follow-ups (T7). Neither aborts
  the seed.
  **Resolved in plan 2c-3** (spec 2026-09-26 §6.1).
- **The production backend image ships `tests/` and pytest.** There is no `.dockerignore`
  (foundation follow-ups). `fresh_db` now refuses to empty any database but `spl_pytest`, but
  keeping tests out of the image removes the in-container test path altogether.
- **`HTTP_422_UNPROCESSABLE_ENTITY` is deprecated.** `admin_misc.py` raises it, and newer Starlette
  renames it `HTTP_422_UNPROCESSABLE_CONTENT`. The fee-quote tests show three
  `StarletteDeprecationWarning`s until it changes.
  **Resolved in plan 2c-3** (`UNPROCESSABLE` in `app/api/errors.py`).
- **Once a remote exists:** run `actionlint` on `.github/workflows/contract.yml` (it was not
  installed during this plan), check that the action versions (`checkout@v4`, `setup-python@v5`,
  `setup-node@v4`) are still current, and watch the first real run.

## 3. Accepted as is

These were triaged by the final whole-branch review.
- **`check.py` parses `node --version` with an unguarded `int()`.** The output format is stable; the
  worst case is a traceback and exit 1 instead of a plain message and exit 2.
- **`migrate()`'s error prints stdout and stderr without labels.** Both are shown.
- **`pytest_sessionfinish` removes the temporary media folder with `ignore_errors=True`.** Nothing
  depends on it.
- **The workflow omits `check.py`'s `--no-cache` and `-p no:cacheprovider`.** GitHub's runners are
  ephemeral.
- **`test_db_engine.py` wraps three signatures that would fit on one line.** Style only.
- **`AREA_KINDS` is typed `readonly string[]`.** The wider type is what lets
  `.includes(feature.kind)` type-check without a cast.
- **In the 2c-2 follow-ups, one "Resolved in plan 2c-1" note stands as a paragraph.** The "Test
  broadening" item's note follows a blank line inside its list item; the indent keeps it in place.
