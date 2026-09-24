# Plan 2c-2: The Lot-Plan Redesign, Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver the six fixes the user asked for on the lot plan, plus the deferred fixes that
live in the same files:
- the roads join, with a dashed centre line and direction arrows
- zone labels move off the roads
- gates read "Vào / In" (or "Ra / Out") beside a car or motorbike pictogram
- the kiosk's FULL red and its grey text reach 7:1
- the slot drawer is 896 px with two columns
- `/admin` refetches the lot map at most once a second

**Architecture:**
- **Geometry.** `lot_geometry.py` stays the single source of every position. It gains the joined
  central road and a `lane` feature: the one-way loop's centre line, derived from the roads. The
  contract gains one enum value and no migration. A new `seed --site-only` writes just the
  geometry to a live database.
- **Layout helpers.** Everything the map derives from the payload moves into a pure module,
  `lot-plan-geometry.ts`, unit-tested with Node's built-in `node --test`:
  - which side a zone's label goes
  - where the arrows stand
  - what a gate reads
  - how far the drawing grows

  `lot-plan.tsx` only draws.
- **Board and admin.** Colour and layout fixes in `board/page.tsx`, and a two-column `SlotSheet`.
  A small coalescer (`lib/coalesce.ts`, also unit-tested) batches `/admin`'s refetches.
- **Rollout.** The last task runs before the merge, from the worktree, as plan 2b's cutover did. It
  rebuilds the backend and the frontend, and runs the site-only seed on the dev database after the
  user says yes.

**Tech Stack:**
- Backend: Python 3.12, FastAPI, SQLModel / SQLAlchemy 2, Pydantic v2, pytest.
- Frontend: Next.js 15, React 19, TypeScript 5, Tailwind 3, TanStack Query 5, and Node 24's
  `node --test` (type stripping) for the pure helpers.

**Spec:** `docs/superpowers/specs/2026-09-19-lot-plan-redesign-2c2-design.md`
(parent: `docs/superpowers/specs/2026-09-09-motorbike-lot-design.md`; builds on
`docs/superpowers/specs/2026-09-15-lot-map-2a-design.md`)

## Global Constraints

**Where the plan runs**
- **The worktree.** The plan runs in the git worktree
  `D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2`, on branch `lot-plan-2c2`. It never runs in
  the main checkout.
  - Before Task 1 the controller creates it from local `main`:
    ```bash
    git -C D:/SmartParkingLot worktree add D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2 -b lot-plan-2c2 main
    ```
  - Then the controller calls `EnterWorktree` with
    `path: D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2`. Creating it with `name` would branch
    from `origin/main`, and this repository has no remote.
- **Every command is literal.** In a worktree session, the shell guard refuses a command whose
  operands are computed at runtime: `$VAR`, `$(...)`, a `PYTHONPATH` with two entries, or
  `docker exec … sh -c`. This plan uses no shell variables, and paths are written out in full.
- **Named commands.** A named command below (`PYTEST`, `NODE_TEST`, …) is text to paste with its
  arguments substituted. Never define one as a shell variable or function.
- **Git.** Every git command is `git -C D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2 …`.
- **Commit trailer.** Every commit message ends with the line
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. The commit commands below pass it as a
  second `-m`.
- **Shell.** Run shell steps in Git Bash. A `docker` command that passes a container path (`/app`,
  `/tmp`) starts with `MSYS_NO_PATHCONV=1`.
- **The contract package.** The host venv at `D:/SmartParkingLot/platform/.venv/Scripts/python.exe`
  installs `sp_schemas` editable **from the main checkout**. So every host Python command sets
  `PYTHONPATH=D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/platform/shared/sp_schemas`.
  Without it, the worktree's code silently runs against `main`'s contract.
- **The harness directory** is
  `D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/.superpowers/sdd/2026-09-23-lot-plan-redesign-2c2/harness`.
  It is inside the git-ignored SDD workspace and is never committed.
- **One-time setup**, by the controller before Task 1:
  1. `(cd D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/platform/frontend && npm ci --prefer-offline --no-audit --no-fund)`.
     `node_modules` is git-ignored, and the frontend gates need its binaries.
  2. `cp D:/SmartParkingLot/platform/frontend/next-env.d.ts D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/platform/frontend/next-env.d.ts`.
     It is git-ignored too, and `tsconfig.json` includes it.
  3. Save the two files of the **Harness** section below into the harness directory.

**Named commands**
- `PYTEST <ARGS>`, from the backend directory:
  ```bash
  (cd D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/platform/backend && PYTHONPATH=D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/platform/shared/sp_schemas JWT_SECRET=ci-only-secret-value-at-least-32-characters-long POSTGRES_PASSWORD=ci D:/SmartParkingLot/platform/.venv/Scripts/python.exe -B -m pytest -p no:cacheprovider -q <ARGS>)
  ```
  - `-B` writes no `.pyc`, so an edit can never run against stale bytecode.
  - `python -m` puts the backend directory first on `sys.path`, so `app` and `scripts` are the
    worktree's.
- `SCHEMA_PYTEST`:
  ```bash
  (cd D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/platform/shared/sp_schemas && PYTHONPATH=D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/platform/shared/sp_schemas D:/SmartParkingLot/platform/.venv/Scripts/python.exe -B -m pytest -p no:cacheprovider -q tests)
  ```
- `NODE_TEST` runs the frontend's unit tests with Node 24's built-in runner:
  ```bash
  (cd D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/platform/frontend && node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON --test "tests/*.test.ts")
  ```
  - Node strips the TypeScript types itself, so no test framework is installed.
  - The glob stays quoted: Node expands it, the shell does not.
  - `package.json` declares no module type. The flag silences only the warning that Node prints
    when it detects ES module syntax, so the output stays clean.
- `NEXT_BUILD` is the production build, which also type-checks every included file:
  ```bash
  (cd D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/platform/frontend && node_modules/.bin/next build)
  ```
  Expected: `✓ Compiled successfully`, the route table, and exit code 0. A note that ESLint is not
  configured is fine.

**The five contract gates.** They must be clean at the end of every task that touches `sp_schemas`,
the API or the frontend:
1. **The JSON Schemas are unchanged.** 2c-2 changes no MQTT payload, and `LotFeatureKind` is in
   none.
   ```bash
   rm -rf D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/.superpowers/sdd/2026-09-23-lot-plan-redesign-2c2/harness/schemas-check
   (cd D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/platform/backend && PYTHONPATH=D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/platform/shared/sp_schemas D:/SmartParkingLot/platform/.venv/Scripts/python.exe -B -m sp_schemas.export_jsonschema D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/.superpowers/sdd/2026-09-23-lot-plan-redesign-2c2/harness/schemas-check)
   diff --strip-trailing-cr -r D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/.superpowers/sdd/2026-09-23-lot-plan-redesign-2c2/harness/schemas-check D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/platform/shared/schemas
   ```
   Expected: `diff` prints nothing.
2. **The C# DTOs are unchanged:**
   `(cd D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2 && PYTHONPATH=D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/platform/shared/sp_schemas D:/SmartParkingLot/platform/.venv/Scripts/python.exe -B sim/unity/tools/generate_csharp_dtos.py --check)`
3. **The ACL matches `nodes.yaml`:**
   `(cd D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/platform/backend && PYTHONPATH=D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/platform/shared/sp_schemas D:/SmartParkingLot/platform/.venv/Scripts/python.exe -B -m scripts.gen_nodes --check)`
4. **`api.d.ts` is regenerated.** This is the same `sort_keys=True` document CI builds, fed to the
   committed openapi-typescript:
   ```bash
   (cd D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/platform/backend && PYTHONPATH=D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/platform/shared/sp_schemas JWT_SECRET=ci-only-secret-value-at-least-32-characters-long POSTGRES_PASSWORD=ci D:/SmartParkingLot/platform/.venv/Scripts/python.exe -B D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/.superpowers/sdd/2026-09-23-lot-plan-redesign-2c2/harness/emit_openapi.py)
   (cd D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/platform/frontend && node_modules/.bin/openapi-typescript ../backend/openapi.json -o src/types/api.d.ts)
   rm D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/platform/backend/openapi.json
   ```
   Expected: `src/types/api.d.ts` changes only in Task 1, and the change is committed with it.
5. **TypeScript compiles:**
   `(cd D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/platform/frontend && node_modules/.bin/tsc --noEmit)`

**Exact values from the spec**

Every task's requirements include these.

- **Geometry (spec §2):**
  - **Central road:** x ∈ [−6, 48], z ∈ [0, 6]; it was [−6, 42].
  - **The lane:** kind `"lane"`, label `"Traffic lane"`, points `[[-3, 26], [-3, 3], [45, 3], [45, 26]]`
    in driving order. It is an open path, derived from the three roads' centre lines.
  - **Features:** twelve, drawn in the order plazas, roads, lane, aisles.
- **Contract (spec §2.2):** `LotFeatureKind.LANE = "lane"`. `LotFeature`'s fields do not change, and
  there is no migration.
- **Seed (spec §2.4):** `--site-only` runs `seed_site` alone, commits, and exits. It cannot be
  combined with `--reset`.
- **Map, general (spec §3):**
  - The component holds no coordinate of its own.
  - Unknown feature kinds are skipped.
  - Plazas and roads get a 0.06 m stroke in their own fill.
- **Lane markings (spec §3.2):**
  - **Centre line:** dash 1.6 m, gap 1.4 m, width 0.18 m, round joins.
  - **Arrows:** about every 8 m, 1.5 m either side of the line, none within 3 m of a corner.
    Chevron size 1.4 m, stroke 0.3 m.
  - **Colours:**

    | Theme | Line | Arrows |
    |---|---|---|
    | dark | `#CBD5E1` | `#94A3B8` |
    | light | `#64748B` | `#64748B` |
- **Zone labels (spec §3.3):**
  - Each goes on the side farther from a road that overlaps its x-range. No road, or a tie, keeps
    it above.
  - Labels clear the bays by `LABEL_CLEAR_M` = 0.3 m, and the drawing grows at the bottom to fit
    them.
- **Gate captions (spec §3.4):**
  - `"Vào"` / `"In"` for an entry, `"Ra"` / `"Out"` for an exit. Two lines on the board, one on
    `/admin` (`"Vào · In"`).
  - The pictogram is 2.6 m wide, in the gate colour, 1.55 m from the barrier on the lot's side.
  - A gate missing `direction` or `accepts` keeps its label, with no pictogram.
  - The label becomes the `<title>`, and gates are keyed by index.
- **Keyboard (spec §3.5, `/admin` only):**
  - The SVG is `role="group"`.
  - Each bay is `role="button"`, `tabIndex={0}`, with `aria-label` `"M2-07, occupied"`.
  - Enter and Space select a bay.
  - The focus outline is 0.22 m, `#0EA5E9`.
  - The board keeps `role="img"`, and nothing on it is focusable.
- **Board (spec §4):**
  - FULL red `#991B1B`.
  - Totals and footer at 70% white.
  - Stale and unknown grey `#94A3B8`.
  - Everything on the red is full white, including the header and footer when the whole lot is full.
  - `whitespace-nowrap` on "· SMART PARKING".
  - Nothing under 32 px.
- **Drawer (spec §5.1):**
  - `max-w-4xl` (896 px).
  - At `md` and wider, two columns: 320 px on the left, and the events filling the height on the
    right. One column below `md`.
- **Refetch (spec §5.2):**
  - The same four query keys, invalidated at most once a second, one second after the first event
    of a burst.
  - `api.get(path, signal?)`, with TanStack Query's `signal` passed in.

**Live-stack safety**
- **Never** run `docker compose down -v`.
- **Never** recreate the broker (`mosquitto`). The mock is not rebuilt in this plan either.
- **Compose flags.** Every compose command uses `-f D:/SmartParkingLot/platform/docker-compose.yml`
  (Task 6 adds a second `-f`) and `--no-deps`.
- **The dev database `spl`** is touched only by Task 6, and only after the user says yes.

**Secrets**
- `platform/.env` and `platform/mosquitto/passwd` are never committed, read into output, or printed.
- The full `docker compose config` output contains `.env` values and is never printed.

---

## Spec clarifications committed with this plan

These were made while writing this plan, and are committed with it:
- **Spec §2.1:** the lane's points are derived from the roads' centre lines.
- **Spec §3.3:** the drawing grows 4.64 m at the bottom on the board and 0.26 m on `/admin`. The
  earlier 6.1 m and 1.8 m came from mockups that kept a full margin below the labels.
- **Spec §4:**
  - Landscape comes to about 16.1 px/m, gate labels about 35 px, zone labels about 43 px.
  - When the whole lot is full, the header and footer text are full white too, because 70% white on
    `#991B1B` is only 4.75:1.
- **Spec §6.2:** the pure helpers get `node --test` unit tests.
- **Spec §7:** the rollout runs before the merge, from the worktree.
- **Spec §9:** the landscape board shrinks about 8%, not 11%.

---

## File Structure

| File | Responsibility | Task |
|---|---|---|
| `docs/superpowers/specs/2026-09-19-lot-plan-redesign-2c2-design.md` | Clarifications above | committed with this plan |
| `platform/shared/sp_schemas/sp_schemas/enums.py` | `LotFeatureKind.LANE` | 1 |
| `platform/shared/sp_schemas/sp_schemas/api.py` | `LotFeature` docstring | 1 |
| `platform/shared/sp_schemas/tests/test_api_models.py` | A lane is an open path | 1 |
| `platform/backend/scripts/lot_geometry.py` | Central road to x = 48; the derived lane | 1 |
| `platform/backend/scripts/seed.py` | `main(argv)`, `--site-only` | 1 |
| `platform/backend/tests/test_lot_geometry.py` | Extents, twelve features, one network, the lane | 1 |
| `platform/backend/tests/test_lot_plan.py` | A lane passes through the builders | 1 |
| `platform/backend/tests/test_seed_cli.py` | `--site-only` | 1 (create) |
| `platform/frontend/src/types/api.d.ts` | Regenerated (gate 4) | 1 |
| `docs/superpowers/specs/2026-09-09-motorbike-lot-design.md` | §2.1 | 1 |
| `docs/superpowers/specs/2026-09-15-lot-map-2a-design.md` | §3.1 (Task 1), §4.1 (Task 3), §4.2 (Task 5) | 1, 3, 5 |
| `platform/frontend/src/components/lot-plan-geometry.ts` | Pure layout helpers | 2 (create) |
| `platform/frontend/tests/lot-plan-geometry.test.ts` | Their tests | 2 (create) |
| `platform/frontend/tsconfig.json` | `allowImportingTsExtensions` | 2 |
| `platform/frontend/src/components/lot-plan.tsx` | Layers, markings, labels, captions, keyboard | 3 |
| `platform/frontend/src/lib/types.ts` | `LotFeatureKind` gains `"lane"` | 3 |
| `platform/frontend/src/app/board/page.tsx` | Red, contrast, header, label-scale comment | 4 |
| `platform/frontend/tailwind.config.ts` | `board.full`, `board.muted` | 4 |
| `docs/06-iot-platform-claude-code-guide.md` | §8.1, §8.2 | 4 |
| `platform/frontend/src/lib/coalesce.ts` | The refetch coalescer | 5 (create) |
| `platform/frontend/tests/coalesce.test.ts` | Its tests | 5 (create) |
| `platform/frontend/src/lib/api.ts` | `api.get(path, signal?)` | 5 |
| `platform/frontend/src/app/admin/page.tsx` | Coalesced refetch, signals, `SlotSheet` | 5 |
| `docs/superpowers/plans/2026-09-15-lot-map-2a-followups.md` | Close what 2c-2 resolves | 6 |

---

## Harness

The controller saves these two files in the harness directory. They are never committed.

**`emit_openapi.py`** is gate 4's document writer. It must run from `platform/backend`.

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

**`compose.2c2.yml`** is Task 6's second compose file. It points the backend and frontend builds at
the worktree. The mock is not listed: it reads only the lot plan's slot codes, so it needs no
rebuild.

```yaml
# Plan 2c-2 cutover: build the backend and the frontend from the 2c-2 worktree.
services:
  backend:
    build:
      context: D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/platform
  frontend:
    build:
      context: D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/platform/frontend
```

---

### Task 1: Geometry, contract and the site-only seed

Spec §2.

**Files:**
- Modify: `docs/superpowers/specs/2026-09-09-motorbike-lot-design.md` (§2.1 table)
- Modify: `docs/superpowers/specs/2026-09-15-lot-map-2a-design.md` (§3.1)
- Modify: `platform/shared/sp_schemas/sp_schemas/enums.py` (`LotFeatureKind`)
- Modify: `platform/shared/sp_schemas/sp_schemas/api.py` (`LotFeature`)
- Modify: `platform/shared/sp_schemas/tests/test_api_models.py`
- Modify: `platform/backend/scripts/lot_geometry.py` (`FeatureSpec`, `_features`)
- Modify: `platform/backend/scripts/seed.py` (docstring, `main`)
- Modify: `platform/backend/tests/test_lot_geometry.py`
- Modify: `platform/backend/tests/test_lot_plan.py`
- Create: `platform/backend/tests/test_seed_cli.py`
- Modify: `platform/frontend/src/types/api.d.ts` (regenerated by gate 4)

**Interfaces:**
- Consumes: nothing new.
- Produces:
  - `LotFeatureKind.LANE` (`"lane"`), in `sp_schemas`.
  - In `lot_geometry`: the road constants `ENTRY_ROAD`, `CENTRAL_ROAD` and `EXIT_ROAD`, each an
    `(x0, x1, z0, z1)` tuple, and a `FEATURES` list of twelve with one lane. The public
    `/api/public/lot-plan` and `/api/v1/lot-map` payloads carry the lane as a feature of kind
    `"lane"`, whose `polygon` is an open path in driving order.
  - `scripts.seed.main(argv: list[str] | None = None) -> int`, with `--site-only`.

- [ ] **Step 1: Amend the parent spec first**

The geometry tests copy their numbers from parent spec §2.1, so the spec changes first.

In `docs/superpowers/specs/2026-09-09-motorbike-lot-design.md`, make two edits.

Replace the row
```
| Central road | x ∈ [−6, 42], z ∈ [0, 6] | 6 m, one-way west → east |
```
with
```
| Central road | x ∈ [−6, 48], z ∈ [0, 6] | 6 m, one-way west → east. It runs on to x = 48, where it meets the shared exit road along its whole width (amended 2026-09-19, plan 2c-2) |
```

After the row that starts `| Exit plaza |`, add this row:
```
| Traffic lane | (−3, 26) → (−3, 3) → (45, 3) → (45, 26) | The one-way loop's centre line, in driving order: down the entry road, east along the central road, up the exit road. Stored as a `lane` feature whose points are an open path (amended 2026-09-19, plan 2c-2) |
```

- [ ] **Step 2: Write the failing geometry tests**

In `platform/backend/tests/test_lot_geometry.py`:

(a) Add `import math` between the module docstring and `import pytest`, so the top reads:

```python
"""The lot plan is arithmetic, so it is asserted rather than eyeballed."""

import math

import pytest
```

(b) Replace the whole function `test_fixed_circulation_matches_spec_section_2_1` with:

```python
def test_fixed_circulation_matches_spec_section_2_1():
    areas = (LotFeatureKind.PLAZA, LotFeatureKind.ROAD)
    fixed = {f.label: _extent(f.polygon) for f in FEATURES if f.kind in areas}
    assert fixed == {
        "Entry plaza": (-11.0, 0.0, 26.0, 32.0),
        "Exit plaza": (42.0, 53.0, 26.0, 32.0),
        "Shared entry road": (-6.0, 0.0, 6.0, 26.0),
        "Central road": (-6.0, 48.0, 0.0, 6.0),
        "Shared exit road": (42.0, 48.0, 6.0, 26.0),
    }
```

(c) Replace the whole function `test_eleven_features_in_draw_order` with:

```python
def test_twelve_features_in_draw_order():
    kinds = [f.kind for f in FEATURES]
    order = [LotFeatureKind.PLAZA, LotFeatureKind.ROAD, LotFeatureKind.LANE, LotFeatureKind.AISLE]
    assert len(FEATURES) == 12
    assert kinds == sorted(kinds, key=order.index)
```

(d) Append at the end of the file:

```python
# ---------------------------------------------------------------------------
# Plan 2c-2: the roads join, and a lane runs along them (spec 2026-09-19
# section 2). Every expected number is copied from that spec or from parent
# spec section 2.1, not from lot_geometry.
# ---------------------------------------------------------------------------


def _touch_along_an_edge(a, b):
    """Two axis-aligned rectangles, as (min_x, max_x, min_z, max_z), overlap or
    share a boundary segment of positive length. Meeting at one corner does not
    count: that is how the exit road used to meet the central road (P1)."""
    x_overlap = min(a[1], b[1]) - max(a[0], b[0])
    z_overlap = min(a[3], b[3]) - max(a[2], b[2])
    return (x_overlap > 0 and z_overlap >= 0) or (z_overlap > 0 and x_overlap >= 0)


def test_plazas_and_roads_form_one_connected_network():
    areas = [
        (f.label, _extent(f.polygon))
        for f in FEATURES
        if f.kind in (LotFeatureKind.PLAZA, LotFeatureKind.ROAD)
    ]
    reached = {areas[0][0]}
    frontier = [areas[0]]
    while frontier:
        _, box = frontier.pop()
        for label, other in areas:
            if label not in reached and _touch_along_an_edge(box, other):
                reached.add(label)
                frontier.append((label, other))
    assert reached == {label for label, _ in areas}


def _lane():
    lanes = [f for f in FEATURES if f.kind is LotFeatureKind.LANE]
    assert len(lanes) == 1
    return lanes[0]


def test_the_lane_is_the_loop_centre_line_in_driving_order():
    lane = _lane()
    assert lane.label == "Traffic lane"
    assert lane.polygon == [[-3.0, 26.0], [-3.0, 3.0], [45.0, 3.0], [45.0, 26.0]]


def test_every_point_of_the_lane_lies_on_a_road():
    roads = [_extent(f.polygon) for f in FEATURES if f.kind is LotFeatureKind.ROAD]
    path = _lane().polygon
    for (x0, z0), (x1, z1) in zip(path, path[1:]):
        steps = max(1, int(math.hypot(x1 - x0, z1 - z0) / 0.5))
        for i in range(steps + 1):
            x = x0 + (x1 - x0) * i / steps
            z = z0 + (z1 - z0) * i / steps
            on_road = any(rx0 <= x <= rx1 and rz0 <= z <= rz1 for rx0, rx1, rz0, rz1 in roads)
            assert on_road, (x, z)


def test_the_lane_starts_and_ends_on_a_plaza_edge():
    plazas = [_extent(f.polygon) for f in FEATURES if f.kind is LotFeatureKind.PLAZA]
    path = _lane().polygon
    for x, z in (path[0], path[-1]):
        on_edge = any(px0 <= x <= px1 and z in (pz0, pz1) for px0, px1, pz0, pz1 in plazas)
        assert on_edge, (x, z)
```

- [ ] **Step 3: Write the failing contract, builder and seed tests**

In `platform/shared/sp_schemas/tests/test_api_models.py`:
1. Change the import line `from sp_schemas import AlertKind, FeeMode, VehicleClass, api` to
   `from sp_schemas import AlertKind, FeeMode, LotFeatureKind, VehicleClass, api`.
2. Append:

```python
def test_a_lane_feature_carries_an_open_path_in_driving_order():
    """Spec 2026-09-19 section 2.2: for a lane, `polygon` is an open path."""
    lane = api.LotFeature(
        kind="lane", label="Traffic lane", polygon=[[-3, 26], [-3, 3], [45, 3], [45, 26]]
    )
    assert lane.kind is LotFeatureKind.LANE
    assert lane.polygon == [(-3.0, 26.0), (-3.0, 3.0), (45.0, 3.0), (45.0, 26.0)]
```

In `platform/backend/tests/test_lot_plan.py`:
1. Add `from sp_schemas import LotFeatureKind` on the line above
   `from sp_schemas.api import LotPlanSlot, SlotOut`.
2. After the line that defines `ROAD = Row(...)`, add:

```python
LANE = Row(kind="lane", label="Traffic lane",
           polygon=[[-3.0, 26.0], [-3.0, 3.0], [45.0, 3.0], [45.0, 26.0]])
```

3. Append at the end of the file:

```python
def test_a_lane_passes_through_as_an_open_path_in_driving_order():
    """Spec 2026-09-19 section 2.2: the builders copy a lane's points as they
    are, in order and unclosed, like any other feature's."""
    features = build_lot_plan([ZONE], [SLOT], [GATE], [ROAD, LANE]).features
    assert [f.kind for f in features] == [LotFeatureKind.ROAD, LotFeatureKind.LANE]
    assert [list(point) for point in features[1].polygon] == LANE.polygon
```

Create `platform/backend/tests/test_seed_cli.py`:

```python
"""The seed's command line - spec 2026-09-19 section 2.4.

`--site-only` is how a geometry change reaches a live database. It must run
seed_site alone: the fleet step can abort a re-run, and the fee-policy step
must never overwrite an operator's edits.
"""

import pytest

from scripts import seed

STEPS = (
    "reset",
    "seed_lot",
    "seed_site",
    "seed_fee_policies",
    "seed_fleet",
    "ensure_topology",
    "generate",
)


class _Session:
    """Stands in for sqlalchemy's Session: a context manager that records commits."""

    def __init__(self, calls):
        self.calls = calls

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def commit(self):
        self.calls.append("commit")


@pytest.fixture
def calls(monkeypatch):
    recorded = []
    monkeypatch.setattr(seed, "create_engine", lambda url: object())
    monkeypatch.setattr(seed, "Session", lambda engine: _Session(recorded))
    for name in STEPS:
        monkeypatch.setattr(
            seed, name, lambda *args, _name=name, **kwargs: recorded.append(_name) or []
        )
    return recorded


def test_site_only_runs_seed_site_alone_then_commits(calls):
    assert seed.main(["--site-only"]) == 0
    assert calls == ["seed_site", "commit"]


def test_a_plain_seed_still_runs_every_step_in_order(calls):
    assert seed.main([]) == 0
    assert calls == [
        "seed_lot",
        "seed_site",
        "seed_fee_policies",
        "seed_fleet",
        "commit",
        "ensure_topology",
        "generate",
    ]


def test_site_only_refuses_reset(calls):
    with pytest.raises(SystemExit):
        seed.main(["--site-only", "--reset"])
    assert calls == []
```

- [ ] **Step 4: Run the new tests to see them fail**

Run: `PYTEST tests/test_lot_geometry.py tests/test_lot_plan.py tests/test_seed_cli.py`

Expected: FAIL.
- `test_fixed_circulation_matches_spec_section_2_1` fails: the central road still ends at `42.0`.
- `test_plazas_and_roads_form_one_connected_network` fails: the reached set misses the shared exit
  road and the exit plaza.
- The four lane and feature-order tests fail with `AttributeError: LANE`.
- `test_a_lane_passes_through…` fails with a `ValidationError`, or `AttributeError: LANE`.
- The three seed tests fail with `TypeError: main() takes 0 positional arguments`.

Run: `SCHEMA_PYTEST`

Expected: `test_a_lane_feature_carries_an_open_path_in_driving_order` fails. Every other test passes.

- [ ] **Step 5: Add the enum value and the docstring**

In `platform/shared/sp_schemas/sp_schemas/enums.py`, replace the whole class `LotFeatureKind` with:

```python
class LotFeatureKind(StrEnum):
    """A non-parking feature drawn on the lot plan (spec 2026-09-15 section 3.1).

    PLAZA, ROAD and AISLE are closed areas. LANE (spec 2026-09-19 section 2.2) is
    a traffic lane's centre line: its points are an open path in driving order.
    """

    PLAZA = "plaza"
    ROAD = "road"
    AISLE = "aisle"
    LANE = "lane"
```

In `platform/shared/sp_schemas/sp_schemas/api.py`, replace

```python
class LotFeature(APIModel):
    kind: LotFeatureKind
```

with

```python
class LotFeature(APIModel):
    """A plaza, road or aisle as a closed polygon, or a lane as an open path in
    driving order (spec 2026-09-19 section 2.2)."""

    kind: LotFeatureKind
```

- [ ] **Step 6: Join the roads and derive the lane**

In `platform/backend/scripts/lot_geometry.py`, replace the `FeatureSpec` class and the head of
`_features()`, from `@dataclass(frozen=True)` above `class FeatureSpec:` through the closing `]` of
the `fixed` list. The current text is:

```python
@dataclass(frozen=True)
class FeatureSpec:
    kind: LotFeatureKind
    label: str
    polygon: list[list[float]]


def _features() -> list[FeatureSpec]:
    """Plazas, then roads, then aisles: the order they are drawn in. The aisles
    are derived from ZONES and the bay constants rather than typed."""
    fixed = [
        FeatureSpec(LotFeatureKind.PLAZA, "Entry plaza", _rect(-11.0, 0.0, 26.0, 32.0)),
        FeatureSpec(LotFeatureKind.PLAZA, "Exit plaza", _rect(42.0, 53.0, 26.0, 32.0)),
        FeatureSpec(LotFeatureKind.ROAD, "Shared entry road", _rect(-6.0, 0.0, 6.0, 26.0)),
        FeatureSpec(LotFeatureKind.ROAD, "Central road", _rect(-6.0, 42.0, 0.0, 6.0)),
        FeatureSpec(LotFeatureKind.ROAD, "Shared exit road", _rect(42.0, 48.0, 6.0, 26.0)),
    ]
```

Replace it with:

```python
@dataclass(frozen=True)
class FeatureSpec:
    kind: LotFeatureKind
    label: str
    #: A closed polygon for a plaza, road or aisle; for a lane, an open path in
    #: driving order (spec 2026-09-19 section 2.2).
    polygon: list[list[float]]


# The three roads, as (x0, x1, z0, z1) - parent spec section 2.1. The central
# road runs on to x = 48, where it meets the shared exit road along its whole
# width instead of at one corner (P1, spec 2026-09-19 section 2.1).
ENTRY_ROAD = (-6.0, 0.0, 6.0, 26.0)
CENTRAL_ROAD = (-6.0, 48.0, 0.0, 6.0)
EXIT_ROAD = (42.0, 48.0, 6.0, 26.0)


def _mid(a: float, b: float) -> float:
    return _r((a + b) / 2)


def _lane() -> list[list[float]]:
    """The one-way loop's centre line, in driving order: down the entry road,
    east along the central road, up the exit road. It starts and ends where the
    two roads meet their plazas. Derived from the roads, never typed."""
    entry_x = _mid(ENTRY_ROAD[0], ENTRY_ROAD[1])
    exit_x = _mid(EXIT_ROAD[0], EXIT_ROAD[1])
    central_z = _mid(CENTRAL_ROAD[2], CENTRAL_ROAD[3])
    return [
        [entry_x, _r(ENTRY_ROAD[3])],
        [entry_x, central_z],
        [exit_x, central_z],
        [exit_x, _r(EXIT_ROAD[3])],
    ]


def _features() -> list[FeatureSpec]:
    """Plazas, then roads, then the lane, then aisles: the order they are drawn
    in. The lane and the aisles are derived rather than typed."""
    fixed = [
        FeatureSpec(LotFeatureKind.PLAZA, "Entry plaza", _rect(-11.0, 0.0, 26.0, 32.0)),
        FeatureSpec(LotFeatureKind.PLAZA, "Exit plaza", _rect(42.0, 53.0, 26.0, 32.0)),
        FeatureSpec(LotFeatureKind.ROAD, "Shared entry road", _rect(*ENTRY_ROAD)),
        FeatureSpec(LotFeatureKind.ROAD, "Central road", _rect(*CENTRAL_ROAD)),
        FeatureSpec(LotFeatureKind.ROAD, "Shared exit road", _rect(*EXIT_ROAD)),
        FeatureSpec(LotFeatureKind.LANE, "Traffic lane", _lane()),
    ]
```

The rest of `_features()`, the aisles and `return fixed + aisles`, stays as it is.

- [ ] **Step 7: Add `--site-only` to the seed**

In `platform/backend/scripts/seed.py`, replace the usage line near the top of the module docstring,

```
    docker compose exec backend python -m scripts.seed [--days 30] [--reset]
```

with

```
    docker compose exec backend python -m scripts.seed [--days 30] [--reset]
    docker compose exec backend python -m scripts.seed --site-only

--site-only rewrites only the lot plan's circulation and gate positions
(seed_site) and stops: the live rollout of a geometry change, which must not
run the fleet or fee-policy steps (spec 2026-09-19 section 2.4).
```

Then replace the whole function `main` with:

```python
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--reset", action="store_true", help="Delete existing data first")
    parser.add_argument(
        "--site-only",
        action="store_true",
        help="Rewrite only the lot plan's circulation and gate positions, then stop",
    )
    args = parser.parse_args(argv)
    if args.site_only and args.reset:
        parser.error("--site-only cannot be combined with --reset")

    engine = create_engine(settings.sync_database_url)
    with Session(engine) as session:
        if args.site_only:
            seed_site(session)
            session.commit()
            print("site seeded: lot features and gate positions only")
            return 0
        if args.reset:
            reset(session)
        seed_lot(session)
        seed_site(session)
        seed_fee_policies(session)
        seed_fleet(session)
        session.commit()
        slots = ensure_topology(session)
        generate(session, slots, args.days)
    print("seed complete")
    return 0
```

The `if __name__ == "__main__": sys.exit(main())` block stays as it is.

- [ ] **Step 8: Run the tests to see them pass**

Run: `PYTEST tests/test_lot_geometry.py tests/test_lot_plan.py tests/test_seed_cli.py`
Expected: PASS, output clean.

Run: `SCHEMA_PYTEST`
Expected: PASS.

- [ ] **Step 9: Amend the 2a spec's geometry section**

In `docs/superpowers/specs/2026-09-15-lot-map-2a-design.md` §3.1, make four edits:

1. Replace `four `[x, z]` corners like `map_polygon`.` with
   `four `[x, z]` corners like `map_polygon`. The lane (spec 2026-09-19) is the one exception: its points are an open path, not a rectangle.`
2. Replace the row `| road | Central road | x ∈ [−6, 42], z ∈ [0, 6] |` with
   `| road | Central road | x ∈ [−6, 48], z ∈ [0, 6] (was 42; amended by spec 2026-09-19 §2.1) |`.
3. After the row `| plaza | Exit plaza | x ∈ [42, 53], z ∈ [26, 32] |`, add the row
   `| lane | Traffic lane | (−3, 26) → (−3, 3) → (45, 3) → (45, 26), an open path in driving order: **derived** from the three roads' centre lines (spec 2026-09-19 §2.1) |`.
4. In the **Tests** list, after the bullet `- the feature extents match parent spec §2.1`, add the
   bullet
   `- plazas and roads form one connected network, and the lane lies on the roads, starting and ending on a plaza's edge (spec 2026-09-19)`.

- [ ] **Step 10: Run the gates and the full suites**

Run gates 1 to 5.

Expected:
- Gates 1, 2 and 3 are clean.
- Gate 4 changes `platform/frontend/src/types/api.d.ts`: `LotFeatureKind` gains `"lane"`, and the
  `LotFeature` and `LotFeatureKind` descriptions change to match the new docstrings. Nothing else in
  the file changes.
- Gate 5 is clean. The frontend's hand-kept `lib/types.ts` does not change until Task 3.

Then run `PYTEST tests` and `SCHEMA_PYTEST`. Expected: all pass, output clean.

- [ ] **Step 11: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2 add docs/superpowers/specs/2026-09-09-motorbike-lot-design.md docs/superpowers/specs/2026-09-15-lot-map-2a-design.md platform/shared/sp_schemas/sp_schemas/enums.py platform/shared/sp_schemas/sp_schemas/api.py platform/shared/sp_schemas/tests/test_api_models.py platform/backend/scripts/lot_geometry.py platform/backend/scripts/seed.py platform/backend/tests/test_lot_geometry.py platform/backend/tests/test_lot_plan.py platform/backend/tests/test_seed_cli.py platform/frontend/src/types/api.d.ts
git -C D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2 commit -m "feat: join the central road to the exit road, add the lane path, and a site-only seed" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 2: The lot plan's layout helpers

Spec §3.2–§3.4 (the arithmetic), §6.2 (unit tests).

This task adds a pure module that nothing uses yet. Task 3 switches the component over to it and
deletes the component's own copies of `LINE_EM`, `DESCENT_EM`, `ASCENT_EM`, `LABEL_CLEAR_M`,
`GATE_CAP_M`, `CROWDED_EM`, `MARGIN_M` and `gateLabelBaselines`. Until then the two copies
coexist, deliberately.

**Files:**
- Create: `platform/frontend/src/components/lot-plan-geometry.ts`
- Create: `platform/frontend/tests/lot-plan-geometry.test.ts`
- Modify: `platform/frontend/tsconfig.json`

**Interfaces:**
- Consumes: the types `Bounds`, `LotPlanGate`, `Point` and `VehicleClass` from `@/lib/types`
  (type imports only).
- Produces, all exported from `@/components/lot-plan-geometry` (the component imports
  `./lot-plan-geometry`):
  - **Constants, in metres unless noted:**
    - `MARGIN_M` = 1.5
    - `LINE_EM` = 1.05, `DESCENT_EM` = 0.25, `ASCENT_EM` = 0.8 (these three in ems)
    - `LABEL_CLEAR_M` = 0.3
    - `GATE_CAP_M` = 0.45
    - `CROWDED_EM` = 4 (in ems)
    - `LANE_DASH_M` = 1.6, `LANE_GAP_M` = 1.4, `LANE_LINE_M` = 0.18
    - `ARROW_SPACING_M` = 8, `ARROW_CORNER_CLEAR_M` = 3, `ARROW_LANE_OFFSET_M` = 1.5
    - `ARROW_SIZE_M` = 1.4, `ARROW_STROKE_M` = 0.3
    - `PICTOGRAM_WIDTH_M` = 2.6, `PICTOGRAM_OFFSET_M` = 1.55
  - **Types:**
    - `interface Box { minX; maxX; minZ; maxZ }`
    - `type Side = "above" | "below"`
    - `interface GateCaption { lines: string[]; pictogram: VehicleClass | null }`
    - `interface Chevron { x; z; dx; dz }`
  - **Functions:**
    - `boxOf(points: Point[]): Box`
    - `zoneLabelSide(zone: Box, roads: Box[]): Side`
    - `zoneLabelBaseline(side: Side, zone: Box, lines: number, font: number): number`
    - `labelTop(baseline: number, lines: number, font: number): number`
    - `labelBottom(baseline: number, font: number): number`
    - `extraTop(highest: number, maxZ: number): number`
    - `extraBottom(lowest: number, minZ: number): number`
    - `gateLabelBaselines(gates: Array<Pick<LotPlanGate, "map_xy">>, captions: string[][], font: number): number[]`
    - `gateCaption(gate: Pick<LotPlanGate, "label" | "direction" | "accepts">): GateCaption`
    - `pictogramCentre(barrier: Point, bounds: Bounds): Point`
    - `laneChevrons(path: Point[]): Chevron[]`
    - `chevronPoints(chevron: Chevron, size: number): Point[]`

- [ ] **Step 1: Let `tsc` type-check tests that import `.ts` files**

Node needs the `.ts` extension on a relative import, and `tsc` refuses one unless it is allowed.
The frontend already sets `noEmit`, which that option requires. In
`platform/frontend/tsconfig.json`, add one line after `"noEmit": true,`:

```json
    "allowImportingTsExtensions": true,
```

- [ ] **Step 2: Write the failing tests**

Create `platform/frontend/tests/lot-plan-geometry.test.ts`:

```ts
/**
 * The lot plan's derived layout - spec 2026-09-19 sections 3.2 to 3.4.
 *
 * Run from platform/frontend with Node's built-in runner, which strips the types:
 *   node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON --test "tests/*.test.ts"
 * Every expected number is copied from parent spec section 2.1 (the lot) or from
 * spec 2026-09-19, not from the module under test.
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import {
  ARROW_CORNER_CLEAR_M,
  ARROW_LANE_OFFSET_M,
  CROWDED_EM,
  LABEL_CLEAR_M,
  LINE_EM,
  boxOf,
  chevronPoints,
  extraBottom,
  extraTop,
  gateCaption,
  gateLabelBaselines,
  labelBottom,
  labelTop,
  laneChevrons,
  pictogramCentre,
  zoneLabelBaseline,
  zoneLabelSide,
  type Box,
} from "../src/components/lot-plan-geometry.ts";
import type { Bounds, Point } from "../src/lib/types.ts";

function near(actual: number, expected: number, tolerance = 1e-9): void {
  assert.ok(Math.abs(actual - expected) <= tolerance, `${actual} is not ${expected}`);
}

// Parent spec section 2.1, with the central road running on to x = 48.
const ENTRY_ROAD = boxOf([[-6, 6], [0, 6], [0, 26], [-6, 26]]);
const CENTRAL_ROAD = boxOf([[-6, 0], [48, 0], [48, 6], [-6, 6]]);
const EXIT_ROAD = boxOf([[42, 6], [48, 6], [48, 26], [42, 26]]);
const ROADS = [ENTRY_ROAD, CENTRAL_ROAD, EXIT_ROAD];
const LANE: Point[] = [[-3, 26], [-3, 3], [45, 3], [45, 26]];
const BOUNDS: Bounds = [-11, -12.5, 53, 32];
const M1: Box = { minX: 0, maxX: 6.9, minZ: -5, maxZ: 0 };
const M4: Box = { minX: 0, maxX: 6.9, minZ: 6, maxZ: 11 };
const C1: Box = { minX: 26, maxX: 31, minZ: -12.5, maxZ: 0 };
/** The board's label sizes: 1.1 m (zone) and 0.9 m (gate) at labelScale 2.4. */
const BOARD_ZONE_FONT = 1.1 * 2.4;
const BOARD_GATE_FONT = 0.9 * 2.4;

test("fingers and car rows under the central road are labelled below", () => {
  const M2: Box = { minX: 8.4, maxX: 15.3, minZ: -5, maxZ: 0 };
  const M3: Box = { minX: 16.8, maxX: 23.7, minZ: -5, maxZ: 0 };
  const C2: Box = { minX: 37, maxX: 42, minZ: -12.5, maxZ: 0 };
  for (const zone of [M1, M2, M3, C1, C2]) assert.equal(zoneLabelSide(zone, ROADS), "below");
});

test("fingers over the central road keep their labels above", () => {
  // M4 meets the entry road only along x = 0, which is not overlap.
  const M5: Box = { minX: 8.4, maxX: 15.3, minZ: 6, maxZ: 11 };
  for (const zone of [M4, M5]) assert.equal(zoneLabelSide(zone, ROADS), "above");
});

test("with no road on either side, or a tie, the label stays above", () => {
  assert.equal(zoneLabelSide({ minX: 100, maxX: 110, minZ: 0, maxZ: 5 }, ROADS), "above");
  const roadAbove = boxOf([[0, 10], [10, 10], [10, 12], [0, 12]]);
  const roadBelow = boxOf([[0, -4], [10, -4], [10, -2], [0, -2]]);
  const between: Box = { minX: 2, maxX: 8, minZ: 0, maxZ: 8 };
  assert.equal(zoneLabelSide(between, [roadAbove, roadBelow]), "above");
});

test("a label below the bays clears them by LABEL_CLEAR_M at its top", () => {
  const baseline = zoneLabelBaseline("below", M1, 2, BOARD_ZONE_FONT);
  near(labelTop(baseline, 2, BOARD_ZONE_FONT), M1.minZ - LABEL_CLEAR_M);
});

test("a label above the bays clears them by LABEL_CLEAR_M under its descent", () => {
  const baseline = zoneLabelBaseline("above", M4, 2, BOARD_ZONE_FONT);
  near(labelBottom(baseline, BOARD_ZONE_FONT), M4.maxZ + LABEL_CLEAR_M);
});

test("the drawing grows only as far as a label passes its margin", () => {
  // The margin is 1.5 m, and a label keeps LABEL_CLEAR_M (0.3 m) from the edge.
  near(extraBottom(-12.5 - 1.5 + 0.3, -12.5), 0);
  near(extraBottom(-12.5 - 1.5 + 0.3 - 2, -12.5), 2);
  near(extraTop(32 + 1.5 - 0.3, 32), 0);
  near(extraTop(32 + 1.5 - 0.3 + 2, 32), 2);
});

test("on the board, the car rows' labels grow the drawing by 4.644 m", () => {
  const baseline = zoneLabelBaseline("below", C1, 2, BOARD_ZONE_FONT);
  near(extraBottom(labelBottom(baseline, BOARD_ZONE_FONT), C1.minZ), 4.644, 1e-6);
});

test("a gate reads its direction in Vietnamese over English, with its class as a pictogram", () => {
  assert.deepEqual(gateCaption({ label: "Vào · xe máy", direction: "entry", accepts: "motorbike" }), {
    lines: ["Vào", "In"],
    pictogram: "motorbike",
  });
  assert.deepEqual(gateCaption({ label: "Ra · ô tô", direction: "exit", accepts: "car" }), {
    lines: ["Ra", "Out"],
    pictogram: "car",
  });
});

test("a gate missing its direction or class keeps its label, with no pictogram", () => {
  assert.deepEqual(gateCaption({ label: "Vào · xe máy", direction: null, accepts: "motorbike" }), {
    lines: ["Vào", "xe máy"],
    pictogram: null,
  });
  assert.deepEqual(gateCaption({ label: "Lane 3", direction: "exit", accepts: null }), {
    lines: ["Lane 3"],
    pictogram: null,
  });
});

test("one label of each crowded plaza pair is raised by a line", () => {
  // The four barriers of parent spec section 2.1, all on z = 29.
  const gates = [[-8.5, 29], [-3, 29], [44.5, 29], [50, 29]].map((xy) => ({ map_xy: xy as Point }));
  const captions = [["Vào", "In"], ["Vào", "In"], ["Ra", "Out"], ["Ra", "Out"]];
  const baselines = gateLabelBaselines(gates, captions, BOARD_GATE_FONT);
  const low = 29 + 0.45 + LABEL_CLEAR_M + 0.25 * BOARD_GATE_FONT;
  const high = low + LINE_EM * BOARD_GATE_FONT;
  [low, high, low, high].forEach((expected, index) => near(baselines[index], expected));
});

test("gates further apart than CROWDED_EM label sizes share one baseline", () => {
  const font = 0.9;
  const gates = [{ map_xy: [0, 29] as Point }, { map_xy: [CROWDED_EM * font + 1, 29] as Point }];
  const [first, second] = gateLabelBaselines(gates, [["Vào", "In"], ["Ra", "Out"]], font);
  assert.equal(first, second);
});

test("a pictogram stands 1.55 m from its barrier, on the lot's side", () => {
  const [x, z] = pictogramCentre([-8.5, 29], BOUNDS);
  near(x, -8.5);
  near(z, 27.45);
  // A barrier south of the plan's middle would put its pictogram to the north.
  near(pictogramCentre([0, -20], BOUNDS)[1], -18.45);
});

test("the loop gets 24 arrows: 3, 6 and 3 positions, one arrow per lane at each", () => {
  assert.equal(laneChevrons(LANE).length, 24);
});

test("the arrows point down the entry road, then east, then up the exit road", () => {
  const directions = laneChevrons(LANE).map((c) => `${Math.round(c.dx)},${Math.round(c.dz)}`);
  assert.deepEqual(directions, [
    ...Array(6).fill("0,-1"),
    ...Array(12).fill("1,0"),
    ...Array(6).fill("0,1"),
  ]);
});

function distanceToSegment([px, pz]: Point, [ax, az]: Point, [bx, bz]: Point): number {
  const [dx, dz] = [bx - ax, bz - az];
  const t = Math.max(0, Math.min(1, ((px - ax) * dx + (pz - az) * dz) / (dx * dx + dz * dz)));
  return Math.hypot(px - (ax + t * dx), pz - (az + t * dz));
}

test("every arrow stands one lane offset from the centre line, clear of every corner", () => {
  for (const c of laneChevrons(LANE)) {
    const distances = LANE.slice(1).map((end, i) => distanceToSegment([c.x, c.z], LANE[i], end));
    near(Math.min(...distances), ARROW_LANE_OFFSET_M);
    for (const corner of LANE.slice(1, -1)) {
      const clear = Math.hypot(c.x - corner[0], c.z - corner[1]);
      assert.ok(clear >= ARROW_CORNER_CLEAR_M, `${c.x},${c.z}`);
    }
  }
});

test("a segment too short for its clearances gets no arrow", () => {
  assert.deepEqual(laneChevrons([[0, 0], [5, 0]]), []);
});

test("a chevron's tip points the way the traffic goes", () => {
  const [wingA, tip, wingB] = chevronPoints({ x: 10, z: 3, dx: 1, dz: 0 }, 1.4);
  assert.ok(tip[0] > wingA[0] && tip[0] > wingB[0]);
  near(wingA[0], wingB[0]);
  near(wingA[1] - 3, 3 - wingB[1]);
});
```

- [ ] **Step 3: Run the tests to see them fail**

Run: `NODE_TEST`
Expected: FAIL. The test file cannot load, with `ERR_MODULE_NOT_FOUND` for
`src/components/lot-plan-geometry.ts`.

- [ ] **Step 4: Write the helpers**

Create `platform/frontend/src/components/lot-plan-geometry.ts`:

```ts
/**
 * The lot plan's derived layout - spec 2026-09-19 sections 3.2 to 3.4.
 *
 * Pure functions over the plan payload, kept out of lot-plan.tsx so they can be
 * unit-tested without React (tests/lot-plan-geometry.test.ts, run with
 * `node --test`). Like the component, they hold no coordinate of their own:
 * every position comes from the payload, and the constants are drawing sizes
 * in metres.
 *
 * Only type imports: `node --test` strips them, so this module needs nothing
 * at run time.
 */

import type { Bounds, LotPlanGate, Point, VehicleClass } from "@/lib/types";

/** The margin around the drawing, in metres. */
export const MARGIN_M = 1.5;
/**
 * Two-line labels, in units of the label's own font size: the spacing between
 * baselines, the room kept under the bottom line for descenders ("y", "/"),
 * and the room kept over the top line for Vietnamese diacritics.
 */
export const LINE_EM = 1.05;
export const DESCENT_EM = 0.25;
export const ASCENT_EM = 0.8;
/** The gap a label keeps from the bays, the barrier or the drawing's edge. */
export const LABEL_CLEAR_M = 0.3;
/** Radius of the round cap drawn at one end of each barrier. */
export const GATE_CAP_M = 0.45;
/**
 * Two gates' two-line labels are crowded when their barriers stand on one line
 * closer than this many label-font sizes apart, as a plaza's two lanes do:
 * their widest lines would touch, or read across as one phrase.
 */
export const CROWDED_EM = 4;

/** Lane markings (section 3.2). */
export const LANE_DASH_M = 1.6;
export const LANE_GAP_M = 1.4;
export const LANE_LINE_M = 0.18;
export const ARROW_SPACING_M = 8;
export const ARROW_CORNER_CLEAR_M = 3;
export const ARROW_LANE_OFFSET_M = 1.5;
export const ARROW_SIZE_M = 1.4;
export const ARROW_STROKE_M = 0.3;

/** Gate pictograms (section 3.4). */
export const PICTOGRAM_WIDTH_M = 2.6;
export const PICTOGRAM_OFFSET_M = 1.55;

/** An axis-aligned box, in metres. */
export interface Box {
  minX: number;
  maxX: number;
  minZ: number;
  maxZ: number;
}

export function boxOf(points: Point[]): Box {
  const xs = points.map((point) => point[0]);
  const zs = points.map((point) => point[1]);
  return { minX: Math.min(...xs), maxX: Math.max(...xs), minZ: Math.min(...zs), maxZ: Math.max(...zs) };
}

export type Side = "above" | "below";

/**
 * The side of a zone its label stands on (section 3.3): the side farther from
 * a road. Only roads that overlap the zone's x-range count, and a shared
 * boundary point is not overlap. With no road on either side, or a tie, the
 * label stays above, where it always stood.
 */
export function zoneLabelSide(zone: Box, roads: Box[]): Side {
  let above = Number.POSITIVE_INFINITY;
  let below = Number.POSITIVE_INFINITY;
  for (const road of roads) {
    if (road.maxX <= zone.minX || road.minX >= zone.maxX) continue;
    if (road.minZ >= zone.maxZ) above = Math.min(above, road.minZ - zone.maxZ);
    if (road.maxZ <= zone.minZ) below = Math.min(below, zone.minZ - road.maxZ);
  }
  return above < below ? "below" : "above";
}

/**
 * The baseline of a zone label's last line, in metres (z), for a label of
 * `lines` lines set at `font` metres. Earlier lines stand LINE_EM above the one
 * after them. Above the bays, the last line's descent clears them by
 * LABEL_CLEAR_M; below them, the first line's top does.
 */
export function zoneLabelBaseline(side: Side, zone: Box, lines: number, font: number): number {
  if (side === "above") return zone.maxZ + LABEL_CLEAR_M + DESCENT_EM * font;
  return zone.minZ - LABEL_CLEAR_M - ((lines - 1) * LINE_EM + ASCENT_EM) * font;
}

/** The top of a label's first line, from its last line's baseline. */
export function labelTop(baseline: number, lines: number, font: number): number {
  return baseline + ((lines - 1) * LINE_EM + ASCENT_EM) * font;
}

/** The bottom of a label's last line, below its baseline. */
export function labelBottom(baseline: number, font: number): number {
  return baseline - DESCENT_EM * font;
}

/**
 * How far the drawing grows past its top margin so the highest label, and its
 * clearance, fit inside it (0 when they already fit).
 */
export function extraTop(highest: number, maxZ: number): number {
  return Math.max(0, highest + LABEL_CLEAR_M - (maxZ + MARGIN_M));
}

/** The same at the bottom, for the lowest label. */
export function extraBottom(lowest: number, minZ: number): number {
  return Math.max(0, minZ - MARGIN_M - (lowest - LABEL_CLEAR_M));
}

/**
 * The last-line baseline of each gate's two-line label, in metres: clear of the
 * barrier's cap, with room for descenders. In each crowded pair of gates, the
 * label whose last line is shorter is raised by one line (the second of a tie),
 * so the pair shares at most one baseline, and on it a short line stands
 * beside a short line.
 */
export function gateLabelBaselines(
  gates: Array<Pick<LotPlanGate, "map_xy">>,
  captions: string[][],
  font: number,
): number[] {
  const baselines = gates.map((gate) => gate.map_xy[1] + GATE_CAP_M + LABEL_CLEAR_M + DESCENT_EM * font);
  const lastLineLength = (index: number) => captions[index].at(-1)?.length ?? 0;
  const byX = gates.map((_, index) => index).sort((a, b) => gates[a].map_xy[0] - gates[b].map_xy[0]);
  for (let k = 0; k + 1 < byX.length; k += 1) {
    const [a, b] = [byX[k], byX[k + 1]];
    const sameLine = Math.abs(gates[a].map_xy[1] - gates[b].map_xy[1]) < 1e-6;
    if (!sameLine || gates[b].map_xy[0] - gates[a].map_xy[0] >= CROWDED_EM * font) continue;
    baselines[lastLineLength(a) < lastLineLength(b) ? a : b] += LINE_EM * font;
    k += 1; // a gate belongs to one pair at most
  }
  return baselines;
}

export interface GateCaption {
  /** Vietnamese first, English second (doc 06 section 8.2). */
  lines: string[];
  /** The class drawn as a pictogram, or null for a gate with a caption only. */
  pictogram: VehicleClass | null;
}

const DIRECTION_WORDS: Record<"entry" | "exit", [string, string]> = {
  entry: ["Vào", "In"],
  exit: ["Ra", "Out"],
};

/**
 * A gate's caption (section 3.4): its direction in both languages, and its
 * class as a pictogram. A gate missing either field keeps its stored label,
 * split at " · ", with no pictogram.
 */
export function gateCaption(gate: Pick<LotPlanGate, "label" | "direction" | "accepts">): GateCaption {
  if (gate.direction && gate.accepts) {
    return { lines: [...DIRECTION_WORDS[gate.direction]], pictogram: gate.accepts };
  }
  return { lines: gate.label.split(" · "), pictogram: null };
}

/**
 * Where a gate's pictogram stands (section 3.4): PICTOGRAM_OFFSET_M from the
 * barrier, on the lot's side of it, the side facing the middle of the plan.
 */
export function pictogramCentre(barrier: Point, bounds: Bounds): Point {
  const [x, z] = barrier;
  const middleZ = (bounds[1] + bounds[3]) / 2;
  return [x, z > middleZ ? z - PICTOGRAM_OFFSET_M : z + PICTOGRAM_OFFSET_M];
}

/** One direction arrow: its centre, and a unit vector along the traffic. */
export interface Chevron {
  x: number;
  z: number;
  dx: number;
  dz: number;
}

/**
 * The direction arrows along a lane path (section 3.2). On each segment, as
 * many positions as fit about ARROW_SPACING_M apart, spread evenly between
 * ARROW_CORNER_CLEAR_M from its start and from its end; at each position, one
 * chevron per lane, ARROW_LANE_OFFSET_M either side of the centre line. A
 * segment too short for its clearances gets none.
 */
export function laneChevrons(path: Point[]): Chevron[] {
  const chevrons: Chevron[] = [];
  for (let i = 0; i + 1 < path.length; i += 1) {
    const [x0, z0] = path[i];
    const [x1, z1] = path[i + 1];
    const length = Math.hypot(x1 - x0, z1 - z0);
    const usable = length - 2 * ARROW_CORNER_CLEAR_M;
    if (usable < 0) continue;
    const dx = (x1 - x0) / length;
    const dz = (z1 - z0) / length;
    const count = Math.floor(usable / ARROW_SPACING_M) + 1;
    for (let k = 0; k < count; k += 1) {
      const along = ARROW_CORNER_CLEAR_M + (count === 1 ? usable / 2 : (usable * k) / (count - 1));
      for (const side of [-1, 1]) {
        chevrons.push({
          x: x0 + dx * along - dz * ARROW_LANE_OFFSET_M * side,
          z: z0 + dz * along + dx * ARROW_LANE_OFFSET_M * side,
          dx,
          dz,
        });
      }
    }
  }
  return chevrons;
}

/** A chevron's three points, the tip in the middle, `size` metres long. */
export function chevronPoints(chevron: Chevron, size: number): Point[] {
  const { x, z, dx, dz } = chevron;
  const half = size / 2;
  const wing = size * 0.55;
  return [
    [x - dx * half - dz * wing, z - dz * half + dx * wing],
    [x + dx * half, z + dz * half],
    [x - dx * half + dz * wing, z - dz * half - dx * wing],
  ];
}
```

- [ ] **Step 5: Run the tests to see them pass**

Run: `NODE_TEST`
Expected: `ℹ pass 17`, `ℹ fail 0`, no warnings.

- [ ] **Step 6: Gates**

Run gate 5 (`tsc`). It now type-checks the test file too. Expected: clean.

Run `NEXT_BUILD`. Expected: `✓ Compiled successfully`.

- [ ] **Step 7: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2 add platform/frontend/tsconfig.json platform/frontend/src/components/lot-plan-geometry.ts platform/frontend/tests/lot-plan-geometry.test.ts
git -C D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2 commit -m "feat: unit-tested layout helpers for the lot plan" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 3: The map component

Spec §3.1–§3.5.

**Files:**
- Modify: `platform/frontend/src/components/lot-plan.tsx` (replaced whole)
- Modify: `platform/frontend/src/lib/types.ts` (`LotFeatureKind`)
- Modify: `docs/superpowers/specs/2026-09-15-lot-map-2a-design.md` (§4.1)

**Interfaces:**
- Consumes: everything Task 2 exports from `./lot-plan-geometry`, and the `lane` feature from
  Task 1.
- Produces:
  - `LotPlan` with **unchanged props**: `plan`, `states`, `highlight`, `onSelect`, `theme`,
    `labelScale`, `className`. `/admin` and `/board` need no change to use it.
  - **New `data-` attributes for Task 6's acceptance script:**
    - `data-kind` on each area polygon (`plaza`, `road`, `aisle`)
    - `data-role="lane-line"` and `data-role="lane-arrow"` on the markings
    - `data-role="gate-label"` and `data-role="zone-label"` on the label `<text>` elements
    - `data-role="gate-pictogram"` on each pictogram

- [ ] **Step 1: Add the lane to the hand-kept types**

In `platform/frontend/src/lib/types.ts`, replace

```ts
export type LotFeatureKind = "plaza" | "road" | "aisle";
```

with

```ts
/** "lane" is a traffic lane's centre line: an open path in driving order (spec 2026-09-19). */
export type LotFeatureKind = "plaza" | "road" | "aisle" | "lane";
```

Run gate 5. Expected: FAIL. Today's `lot-plan.tsx` indexes its palette with `feature.kind`, which
has no `"lane"` entry (`TS7053`). That is the failing check this task turns green.

- [ ] **Step 2: Replace the component**

Replace the whole of `platform/frontend/src/components/lot-plan.tsx` with:

```tsx
"use client";

/**
 * The lot plan - spec 2026-09-15 section 4.1, redesigned by spec 2026-09-19
 * section 3.
 *
 * One SVG in lot-plan metres, north up: SVG x = x, SVG y = -z. Every position
 * comes from the API, which reads what the seed copied from lot_geometry.py;
 * this component knows no coordinate of its own. What it derives from those
 * positions (which side a label goes, where the arrows stand, what a gate
 * reads) lives in lot-plan-geometry.ts, where it is unit-tested.
 *
 * Bays are labelled by zone, with the zone's free count ("M2 · 7/10"), because
 * a 1.0 m x 2.2 m motorbike bay is too small to carry a readable code
 * (decision D7). A bay's code is in its SVG <title>, so hovering shows it.
 * Each zone's label stands at its outer end, away from the road, so no label
 * covers a road or its markings.
 *
 * Labels are sized in metres as well, so they scale with the drawing. The
 * board enlarges them with labelScale for reading at kiosk distance. A scaled
 * label is set on two lines: a zone over its free count, a gate's direction in
 * Vietnamese over English. Even so, the two lanes of a plaza sit too close for
 * their labels to share baselines, so one of the pair is raised by a line
 * (gateLabelBaselines).
 */

import { type KeyboardEvent, useId, useMemo, useState } from "react";

import type { LotFeature, LotGeometry, Point, SlotState, VehicleClass } from "@/lib/types";

import {
  ARROW_SIZE_M,
  ARROW_STROKE_M,
  GATE_CAP_M,
  LANE_DASH_M,
  LANE_GAP_M,
  LANE_LINE_M,
  LINE_EM,
  MARGIN_M,
  PICTOGRAM_WIDTH_M,
  boxOf,
  chevronPoints,
  extraBottom,
  extraTop,
  gateCaption,
  gateLabelBaselines,
  labelBottom,
  labelTop,
  laneChevrons,
  pictogramCentre,
  zoneLabelBaseline,
  zoneLabelSide,
} from "./lot-plan-geometry";

/** Label font sizes at labelScale 1 (the /admin sizes), in metres. */
const ZONE_LABEL_M = 1.1;
const GATE_LABEL_M = 0.9;
/** Half a barrier arm's length, and how far an unscaled gate label stands above it. */
const ARM_M = 2;
const GATE_LABEL_RISE_M = 0.9;
/** The width of the amber disagreement outline and of the focus outline. */
const OUTLINE_M = 0.22;
const DISAGREE_COLOUR = "#F59E0B";
/** Keyboard focus is sky blue, never the amber that marks a disagreement (section 3.5). */
const FOCUS_COLOUR = "#0EA5E9";
/** Plazas and roads are outlined in their own fill, so shared edges show no seam. */
const SEAM_M = 0.06;

type AreaKind = "plaza" | "road" | "aisle";
type AreaFeature = LotFeature & { kind: AreaKind };
const AREA_KINDS: readonly string[] = ["plaza", "road", "aisle"];

/** A feature the component can fill. Any other kind is skipped, not drawn black. */
function isArea(feature: LotFeature): feature is AreaFeature {
  return AREA_KINDS.includes(feature.kind);
}

const PALETTE = {
  light: {
    background: "#F8FAFC",
    plaza: "#E2E8F0",
    road: "#E2E8F0",
    aisle: "#F1F5F9",
    free: "rgba(34,197,94,0.45)",
    occupied: "rgba(239,68,68,0.5)",
    hatchBack: "#E2E8F0",
    hatchLine: "#94A3B8",
    stroke: "rgba(100,116,139,0.6)",
    label: "#0F172A",
    gate: "#B45309",
    laneLine: "#64748B",
    laneArrow: "#64748B",
  },
  dark: {
    background: "#0A0E14",
    plaza: "#1E293B",
    road: "#1F2937",
    aisle: "#111827",
    free: "#16A34A",
    occupied: "#DC2626",
    hatchBack: "#1F2937",
    hatchLine: "#64748B",
    stroke: "rgba(2,6,23,0.9)",
    label: "#E5E7EB",
    gate: "#FBBF24",
    laneLine: "#CBD5E1",
    laneArrow: "#94A3B8",
  },
} as const;

export interface LotPlanProps {
  plan: LotGeometry;
  /** Shown state per slot code. A code with no entry is drawn as unknown. */
  states: Record<string, SlotState>;
  /** Slot codes to outline in amber: the admin's "Both" disagreements. */
  highlight?: ReadonlySet<string>;
  /** When given, bays are clickable and keyboard-operable, and report their code. */
  onSelect?: (code: string) => void;
  theme?: "light" | "dark";
  /**
   * Multiplies every label's size; 1, the default, is what /admin draws.
   * Above 1 each label is set on two lines (see the module comment), and the
   * drawing grows at the top and bottom until the labels fit inside it.
   */
  labelScale?: number;
  className?: string;
}

function toPoints(polygon: Point[]): string {
  return polygon.map(([x, z]) => `${x},${-z}`).join(" ");
}

/** A two-line label's lines as tspans: the last line's baseline at `baselineZ`
 *  metres, each earlier line LINE_EM above the one after it. */
function stackedLines(lines: string[], x: number, baselineZ: number, fontSize: number) {
  return lines.map((line, index) => (
    <tspan key={index} x={x} y={-(baselineZ + (lines.length - 1 - index) * LINE_EM * fontSize)}>
      {line}
    </tspan>
  ));
}

/** A side-view car or motorbike (section 3.4), drawn in a unit box and scaled
 *  to PICTOGRAM_WIDTH_M, centred at (x, z). */
function Pictogram({ kind, x, z, colour }: { kind: VehicleClass; x: number; z: number; colour: string }) {
  return (
    <g
      data-role="gate-pictogram"
      transform={`translate(${x} ${-z}) scale(${PICTOGRAM_WIDTH_M})`}
      fill="none"
      stroke={colour}
      strokeWidth={0.09}
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {kind === "car" ? (
        <>
          <path d="M-0.48 0.12 L-0.48 -0.05 L-0.3 -0.08 L-0.16 -0.26 L0.18 -0.26 L0.32 -0.08 L0.48 -0.04 L0.48 0.12 Z" />
          <circle cx={-0.26} cy={0.14} r={0.1} fill={colour} />
          <circle cx={0.26} cy={0.14} r={0.1} fill={colour} />
        </>
      ) : (
        <>
          <circle cx={-0.3} cy={0.12} r={0.16} />
          <circle cx={0.3} cy={0.12} r={0.16} />
          <path d="M-0.3 0.12 L-0.05 -0.02 L0.18 -0.02 L0.3 0.12 M0.18 -0.02 L0.1 -0.24 L0.22 -0.26 M-0.2 -0.1 L0.02 -0.1" />
        </>
      )}
    </g>
  );
}

export function LotPlan({
  plan,
  states,
  highlight,
  onSelect,
  theme = "light",
  labelScale = 1,
  className,
}: LotPlanProps) {
  const colours = PALETTE[theme];
  // useId() returns ":r0:"-style ids; a colon is not valid inside url(#...).
  const hatchId = `lotplan-hatch-${useId().replace(/:/g, "")}`;
  const [focused, setFocused] = useState<string | null>(null);
  const stacked = labelScale > 1;
  const zoneFont = ZONE_LABEL_M * labelScale;
  const gateFont = GATE_LABEL_M * labelScale;
  const [minX, minZ, maxX, maxZ] = plan.bounds;

  const areas = plan.features.filter(isArea);
  const lanes = plan.features.filter((feature) => feature.kind === "lane");
  const captions = useMemo(() => plan.gates.map((gate) => gateCaption(gate)), [plan.gates]);
  const gateBaselines = stacked
    ? gateLabelBaselines(plan.gates, captions.map((caption) => caption.lines), gateFont)
    : [];

  // One label per zone, at its outer end: the side away from the nearest road.
  const zoneLabels = useMemo(() => {
    const roads = plan.features
      .filter((feature) => feature.kind === "road")
      .map((feature) => boxOf(feature.polygon));
    return plan.zones.flatMap((zone) => {
      const polygons = plan.slots
        .filter((slot) => slot.zone_id === zone.id && slot.map_polygon)
        .map((slot) => slot.map_polygon as Point[]);
      if (polygons.length === 0) return [];
      const box = boxOf(polygons.flat());
      const codes = plan.slots.filter((slot) => slot.zone_id === zone.id).map((slot) => slot.code);
      const free = codes.filter((code) => states[code] === "free").length;
      const lines = [`${zone.label ?? zone.id}`, `${free}/${codes.length}`];
      const side = zoneLabelSide(box, roads);
      const baseline = zoneLabelBaseline(side, box, stacked ? lines.length : 1, zoneFont);
      return [{ id: zone.id, lines, x: (box.minX + box.maxX) / 2, baseline }];
    });
  }, [plan.features, plan.zones, plan.slots, states, stacked, zoneFont]);

  // The drawing grows past its margins until the gate labels (top) and the zone
  // labels (bottom) fit inside it.
  const top =
    stacked && plan.gates.length > 0
      ? extraTop(
          Math.max(
            ...plan.gates.map((_, index) =>
              labelTop(gateBaselines[index], captions[index].lines.length, gateFont),
            ),
          ),
          maxZ,
        )
      : 0;
  const bottom =
    zoneLabels.length > 0
      ? extraBottom(Math.min(...zoneLabels.map((label) => labelBottom(label.baseline, zoneFont))), minZ)
      : 0;
  const viewBox = [
    minX - MARGIN_M,
    -(maxZ + MARGIN_M + top),
    maxX - minX + 2 * MARGIN_M,
    maxZ - minZ + 2 * MARGIN_M + top + bottom,
  ].join(" ");

  const fill = (code: string) => {
    const state = states[code] ?? "unknown";
    if (state === "free") return colours.free;
    if (state === "occupied") return colours.occupied;
    return `url(#${hatchId})`;
  };
  const focusedPolygon = focused
    ? (plan.slots.find((slot) => slot.code === focused)?.map_polygon ?? null)
    : null;

  return (
    <svg
      viewBox={viewBox}
      className={className}
      role={onSelect ? "group" : "img"}
      aria-label="Parking lot plan"
      preserveAspectRatio="xMidYMid meet"
      style={{ backgroundColor: colours.background }}
    >
      <defs>
        <pattern
          id={hatchId}
          width="0.6"
          height="0.6"
          patternTransform="rotate(45)"
          patternUnits="userSpaceOnUse"
        >
          <rect width="0.6" height="0.6" fill={colours.hatchBack} />
          <line x1="0" y1="0" x2="0" y2="0.6" stroke={colours.hatchLine} strokeWidth="0.25" />
        </pattern>
      </defs>

      {/* Layers, bottom to top (spec 2026-09-19 section 3.1): areas, lane
          markings, bays, gates, zone labels. */}
      {areas.map((feature, index) => {
        const colour = colours[feature.kind];
        const seam = feature.kind === "aisle" ? undefined : colour;
        return (
          <polygon
            key={`area-${index}`}
            data-kind={feature.kind}
            points={toPoints(feature.polygon)}
            fill={colour}
            stroke={seam}
            strokeWidth={seam ? SEAM_M : undefined}
          >
            {feature.label && <title>{feature.label}</title>}
          </polygon>
        );
      })}

      {lanes.map((lane, index) => (
        <g key={`lane-${index}`}>
          {lane.label && <title>{lane.label}</title>}
          <polyline
            data-role="lane-line"
            points={toPoints(lane.polygon)}
            fill="none"
            stroke={colours.laneLine}
            strokeWidth={LANE_LINE_M}
            strokeDasharray={`${LANE_DASH_M} ${LANE_GAP_M}`}
            strokeLinejoin="round"
          />
          {laneChevrons(lane.polygon).map((chevron, k) => (
            <polyline
              key={k}
              data-role="lane-arrow"
              points={toPoints(chevronPoints(chevron, ARROW_SIZE_M))}
              fill="none"
              stroke={colours.laneArrow}
              strokeWidth={ARROW_STROKE_M}
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          ))}
        </g>
      ))}

      {plan.slots.map((slot) => {
        if (!slot.map_polygon) return null;
        const state = states[slot.code] ?? "unknown";
        const flagged = highlight?.has(slot.code) ?? false;
        const select = onSelect ? () => onSelect(slot.code) : undefined;
        // Section 3.5: on /admin each bay is a keyboard-operable button. The
        // board passes no onSelect, so nothing on it is focusable.
        const keyboard = select
          ? {
              role: "button",
              tabIndex: 0,
              "aria-label": `${slot.code}, ${state}`,
              onKeyDown: (event: KeyboardEvent<SVGPolygonElement>) => {
                if (event.key === "Enter" || event.key === " ") {
                  event.preventDefault();
                  select();
                }
              },
              onFocus: () => setFocused(slot.code),
              onBlur: () => setFocused((current) => (current === slot.code ? null : current)),
              style: { outline: "none" },
            }
          : {};
        return (
          <polygon
            key={slot.code}
            points={toPoints(slot.map_polygon)}
            fill={fill(slot.code)}
            stroke={flagged ? DISAGREE_COLOUR : colours.stroke}
            strokeWidth={flagged ? OUTLINE_M : 0.05}
            onClick={select}
            className={select ? "cursor-pointer" : undefined}
            {...keyboard}
          >
            <title>{`${slot.code} · ${state}`}</title>
          </polygon>
        );
      })}

      {/* The focus outline is drawn over every bay, so no neighbour hides it. */}
      {focusedPolygon && (
        <polygon
          points={toPoints(focusedPolygon)}
          fill="none"
          stroke={FOCUS_COLOUR}
          strokeWidth={OUTLINE_M}
          pointerEvents="none"
        />
      )}

      {plan.gates.map((gate, index) => {
        const [x, z] = gate.map_xy;
        const caption = captions[index];
        const [px, pz] = pictogramCentre(gate.map_xy, plan.bounds);
        return (
          <g key={index}>
            <title>{gate.label}</title>
            <line x1={x - ARM_M} y1={-z} x2={x + ARM_M} y2={-z} stroke={colours.gate} strokeWidth={0.35} strokeLinecap="round" />
            <circle cx={x - ARM_M} cy={-z} r={GATE_CAP_M} fill={colours.gate} />
            <text
              data-role="gate-label"
              x={x}
              y={stacked ? undefined : -(z + GATE_LABEL_RISE_M)}
              textAnchor="middle"
              fontSize={gateFont}
              fill={colours.gate}
            >
              {stacked ? stackedLines(caption.lines, x, gateBaselines[index], gateFont) : caption.lines.join(" · ")}
            </text>
            {caption.pictogram && <Pictogram kind={caption.pictogram} x={px} z={pz} colour={colours.gate} />}
          </g>
        );
      })}

      {zoneLabels.map((label) => (
        <text
          key={`zone-${label.id}`}
          data-role="zone-label"
          x={label.x}
          y={stacked ? undefined : -label.baseline}
          textAnchor="middle"
          fontSize={zoneFont}
          fontWeight={700}
          fill={colours.label}
        >
          {stacked ? stackedLines(label.lines, label.x, label.baseline, zoneFont) : label.lines.join(" · ")}
        </text>
      ))}
    </svg>
  );
}
```

- [ ] **Step 3: Check that nothing duplicates the helpers**

Run: `grep -n "CROWDED_EM\|DESCENT_EM\|ASCENT_EM\|LABEL_CLEAR_M\|function gateLabelBaselines" D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/platform/frontend/src/components/lot-plan.tsx`

Expected: no output. The only definitions are in `lot-plan-geometry.ts`.

- [ ] **Step 4: Amend the 2a spec's component section**

In `docs/superpowers/specs/2026-09-15-lot-map-2a-design.md` §4.1, replace

```
- **Layers, bottom to top:**
  1. features (plazas, roads, aisles)
  2. bays: green free, red occupied, hatched grey unknown (the existing palette)
  3. gate markers with a lane label, such as "Vào · xe máy"
  4. finger labels with the finger's free count (D7)
```

with

```
- **Layers, bottom to top** (amended by spec 2026-09-19 §3):
  1. area features (plazas, roads, aisles). Plazas and roads are outlined in their own fill, so
     shared edges show no seam, and a feature kind the component does not know is skipped.
  2. lane markings: a dashed centre line and direction arrows along each `lane` feature
  3. bays: green free, red occupied, hatched grey unknown (the existing palette)
  4. gate markers, captioned `Vào` / `In` or `Ra` / `Out` (from `direction`), with a car or
     motorbike pictogram (from `accepts`) on the lot side of the barrier
  5. zone labels with the zone's free count (D7), each at its zone's outer end: the side away
     from the nearest road
```

and replace

```
  - `onSelect` (optional; the admin passes it, the board does not)
```

with

```
  - `onSelect` (optional; the admin passes it, the board does not). When it is given, the plan is
    keyboard-operable: bays are buttons, Enter or Space selects one, and focus shows a sky-blue
    outline (spec 2026-09-19 §3.5).
```

- [ ] **Step 5: Gates and tests**

Run gate 5. Expected: clean.
Run `NODE_TEST`. Expected: `ℹ pass 17`, `ℹ fail 0`.
Run `NEXT_BUILD`. Expected: `✓ Compiled successfully`.

- [ ] **Step 6: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2 add platform/frontend/src/components/lot-plan.tsx platform/frontend/src/lib/types.ts docs/superpowers/specs/2026-09-15-lot-map-2a-design.md
git -C D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2 commit -m "feat: lane markings, outer-end zone labels, bilingual gate captions and keyboard access on the lot plan" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 4: The board

Spec §4.

**Files:**
- Modify: `platform/frontend/src/app/board/page.tsx`
- Modify: `platform/frontend/tailwind.config.ts`
- Modify: `docs/06-iot-platform-claude-code-guide.md` (§8.1, §8.2)

**Interfaces:**
- Consumes: Task 3's `LotPlan` (unchanged props).
- Produces: no new interface.

- [ ] **Step 1: The palette**

In `platform/frontend/tailwind.config.ts`, replace

```ts
        // The board's palette is fixed by doc 06 section 8.2: near-black ground,
        // green for available, red for full, all at a contrast ratio of 7:1 or
        // better so the sign is readable from 15 m.
        board: {
          bg: "#0A0E14",
          free: "#22C55E",
          full: "#EF4444",
          muted: "#64748B",
          panel: "#111827",
        },
```

with

```ts
        // The board's palette is fixed by doc 06 section 8.2: near-black ground,
        // green for available, red for full, all at a contrast ratio of 7:1 or
        // better so the sign is readable from 15 m. Red and muted grey since spec
        // 2026-09-19: #EF4444 and #64748B gave only 3.8:1 and 4.1:1.
        board: {
          bg: "#0A0E14",
          free: "#22C55E",
          full: "#991B1B",
          muted: "#94A3B8",
          panel: "#111827",
        },
```

- [ ] **Step 2: The board page**

Make these replacements in `platform/frontend/src/app/board/page.tsx`. Each "old" line occurs
exactly once.

1. The stale and unknown grey on a count:
   - old: `  const colour = full ? "#FFFFFF" : !counts || stale || blind ? "#64748B" : "#22C55E";`
   - new: `  const colour = full ? "#FFFFFF" : !counts || stale || blind ? "#94A3B8" : "#22C55E";`
2. A full class's panel:
   - old: `      style={{ backgroundColor: full ? "#EF4444" : "rgba(255,255,255,0.05)" }}`
   - new: `      style={{ backgroundColor: full ? "#991B1B" : "rgba(255,255,255,0.05)" }}`
3. The "/ 50" total. Old:
   ```tsx
          "text-[clamp(24px,4vmax,80px)] font-semibold tabular-nums text-white/45",
   ```
   New:
   ```tsx
          "text-[clamp(24px,4vmax,80px)] font-semibold tabular-nums",
          // 70% white is 9.6:1 on the ground; on the FULL red only full white
          // reaches 7:1 (doc 06 section 8.2).
          full ? "text-white" : "text-white/70",
   ```
4. The whole-lot FULL ground:
   - old: `      style={{ backgroundColor: lotFull ? "#EF4444" : "#0A0E14" }}`
   - new: `      style={{ backgroundColor: lotFull ? "#991B1B" : "#0A0E14" }}`
5. The header's English half. It keeps its phrase on one line, and on the red it turns full
   white:
   - old: `          <span className="ml-2 font-normal text-white/60">· SMART PARKING</span>`
   - new: ``          <span className={`ml-2 whitespace-nowrap font-normal ${lotFull ? "text-white" : "text-white/60"}`}>· SMART PARKING</span>``
6. The clock:
   - old: `        <time className="font-mono text-[15px] tabular-nums text-white/80 md:text-[clamp(20px,2.2vmax,40px)]">`
   - new: ``        <time className={`font-mono text-[15px] tabular-nums md:text-[clamp(20px,2.2vmax,40px)] ${lotFull ? "text-white" : "text-white/80"}`}>``
7. The footer's update line:
   - old: `            degraded ? "text-board-muted" : "text-white/55",`
   - new: `            degraded ? "text-board-muted" : lotFull ? "text-white" : "text-white/70",`
8. The label-scale comment. Old:
   ```ts
   /**
    * The plan's labels at 2.4 times their /admin size. That keeps the smallest
    * label, a gate's, above 32 px on both kiosk screens: about 38 px at
    * 1920x1080, and about 33 px at 1080x1920, where the plan's width limits its
    * scale. Much larger, and a finger's two-line label would outgrow the 6 m
    * central road it stands on.
    */
   ```
   New:
   ```ts
   /**
    * The plan's labels at 2.4 times their /admin size. That keeps the smallest
    * label, a gate's, above 32 px on both kiosk screens: about 35 px at
    * 1920x1080, where the zone labels under the rows now make the plan's height
    * limit its scale, and about 33 px at 1080x1920, where its width does (spec
    * 2026-09-19 section 4). The sizes are measured, not derived: re-measure both
    * screens after changing this.
    */
   ```

- [ ] **Step 3: Check that no old colour is left**

Run: `grep -n "#EF4444\|#64748B\|white/45\|white/55" D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/platform/frontend/src/app/board/page.tsx`

Expected: no output.

- [ ] **Step 4: Amend doc 06**

In `docs/06-iot-platform-claude-code-guide.md`, make three edits.

1. §8.1. Replace
   ```
   - **The plan is read-only.** It shows no slot codes and takes no input. Its labels are drawn at
     2.4× their `/admin` size, each on two lines, so the smallest (a gate's) stays above 32 px on
     both screens.
   ```
   with
   ```
   - **The plan is read-only.** It shows no slot codes and takes no input. Its labels are drawn at
     2.4× their `/admin` size, each on two lines, so the smallest (a gate's) stays above 32 px on
     both screens: about 35 px at 1920×1080 and 33 px at 1080×1920 (plan 2c-2). Each zone's label
     stands at its outer end, away from the road. Each gate reads `Vào` over `In` (or `Ra` over
     `Out`), with a car or motorbike pictogram in its lane.
   ```
2. §8.2, the contrast row. Replace
   ```
   | Contrast ≥ 7:1 | Near-black background `#0A0E14`, free-count in `#22C55E`, FULL state in `#EF4444` |
   ```
   with
   ```
   | Contrast ≥ 7:1 | Near-black background `#0A0E14`; free count `#22C55E` (8.5:1); FULL state white on `#991B1B` (8.3:1), with all text on the red full white; secondary text 70% white (9.6:1); stale and unknown grey `#94A3B8` (7.5:1). Amended 2026-09-19 (plan 2c-2): `#EF4444` gave only 3.8:1 |
   ```
3. §8.2, the bilingual row. Replace
   ```
   | Bilingual | Vietnamese primary, English secondary, on one line each: a counter reads `XE MÁY · CÒN TRỐNG` over `MOTORBIKES · AVAILABLE` |
   ```
   with
   ```
   | Bilingual | Vietnamese primary, English secondary, on one line each: a counter reads `XE MÁY · CÒN TRỐNG` over `MOTORBIKES · AVAILABLE`. The plan's gate captions follow the same rule (`Vào` over `In`, `Ra` over `Out`), and the vehicle class is a pictogram rather than words (plan 2c-2) |
   ```

- [ ] **Step 5: Gates**

Run gate 5. Expected: clean.
Run `NEXT_BUILD`. Expected: `✓ Compiled successfully`.

- [ ] **Step 6: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2 add platform/frontend/src/app/board/page.tsx platform/frontend/tailwind.config.ts docs/06-iot-platform-claude-code-guide.md
git -C D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2 commit -m "fix: the board's FULL red and secondary text reach 7:1, and the portrait header keeps its phrase" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 5: `/admin`: the slot drawer and coalesced refetches

Spec §5.

**Files:**
- Create: `platform/frontend/src/lib/coalesce.ts`
- Create: `platform/frontend/tests/coalesce.test.ts`
- Modify: `platform/frontend/src/lib/api.ts` (`api.get`)
- Modify: `platform/frontend/src/app/admin/page.tsx`
- Modify: `docs/superpowers/specs/2026-09-15-lot-map-2a-design.md` (§4.2)

**Interfaces:**
- Consumes: `Sheet`'s existing `width` prop (`components/ui.tsx`, default `max-w-2xl`).
- Produces:
  - `coalesce(flush: () => void, delayMs: number): Coalescer`, where
    `Coalescer = { trigger(): void; cancel(): void }`, in `@/lib/coalesce`.
  - `api.get<T>(path: string, signal?: AbortSignal): Promise<T>`. It is backward compatible: every
    existing call passes one argument.

- [ ] **Step 1: Write the failing coalescer tests**

Create `platform/frontend/tests/coalesce.test.ts`:

```ts
/**
 * The admin overview's refetch coalescer - spec 2026-09-19 section 5.2.
 *
 * Run from platform/frontend:
 *   node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON --test "tests/*.test.ts"
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import { coalesce } from "../src/lib/coalesce.ts";

test("a burst of triggers flushes once, a delay after the first", (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  let flushed = 0;
  const refetch = coalesce(() => {
    flushed += 1;
  }, 1000);
  refetch.trigger();
  t.mock.timers.tick(400);
  refetch.trigger();
  refetch.trigger();
  t.mock.timers.tick(599);
  assert.equal(flushed, 0);
  t.mock.timers.tick(1);
  assert.equal(flushed, 1);
  t.mock.timers.tick(10_000);
  assert.equal(flushed, 1);
});

test("a trigger after a flush opens a new window", (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  let flushed = 0;
  const refetch = coalesce(() => {
    flushed += 1;
  }, 1000);
  refetch.trigger();
  t.mock.timers.tick(1000);
  refetch.trigger();
  t.mock.timers.tick(1000);
  assert.equal(flushed, 2);
});

test("cancel drops a pending flush, and the coalescer still works after it", (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  let flushed = 0;
  const refetch = coalesce(() => {
    flushed += 1;
  }, 1000);
  refetch.trigger();
  refetch.cancel();
  t.mock.timers.tick(5000);
  assert.equal(flushed, 0);
  refetch.trigger();
  t.mock.timers.tick(1000);
  assert.equal(flushed, 1);
});
```

- [ ] **Step 2: Run them to see them fail**

Run: `NODE_TEST`
Expected: `tests/coalesce.test.ts` fails to load with `ERR_MODULE_NOT_FOUND`. The 17 layout tests
still pass.

- [ ] **Step 3: Write the coalescer**

Create `platform/frontend/src/lib/coalesce.ts`:

```ts
/**
 * Coalescing for bursts of live events - spec 2026-09-19 section 5.2 (2a
 * follow-up M6). `flush` runs once, `delayMs` after the first trigger of a
 * burst; triggers inside that window are absorbed.
 */

export interface Coalescer {
  /** Ask for a flush: open the window, or join the one already open. */
  trigger(): void;
  /** Drop a pending flush, as on unmount. The coalescer stays usable. */
  cancel(): void;
}

export function coalesce(flush: () => void, delayMs: number): Coalescer {
  let timer: ReturnType<typeof setTimeout> | null = null;
  return {
    trigger() {
      if (timer !== null) return;
      timer = setTimeout(() => {
        timer = null;
        flush();
      }, delayMs);
    },
    cancel() {
      if (timer !== null) clearTimeout(timer);
      timer = null;
    },
  };
}
```

Run: `NODE_TEST`. Expected: `ℹ pass 20`, `ℹ fail 0`.

- [ ] **Step 4: Let `api.get` take an abort signal**

In `platform/frontend/src/lib/api.ts`, replace

```ts
  get: <T>(path: string) => request<T>(path),
```

with

```ts
  /** A GET. Pass TanStack Query's `signal`, so a superseded fetch is aborted. */
  get: <T>(path: string, signal?: AbortSignal) => request<T>(path, { signal }),
```

`request` already spreads its `init` into `fetch`. A token refresh replays the same `init`, and so
the same signal.

- [ ] **Step 5: Coalesce the overview's refetches, and pass the signals**

In `platform/frontend/src/app/admin/page.tsx`:

1. Replace `import { useCallback, useMemo, useState } from "react";` with
   `import { useCallback, useEffect, useMemo, useState } from "react";`.
2. Add `import { coalesce } from "@/lib/coalesce";` on the line after
   `import { api, can, qs, tokens } from "@/lib/api";`.
3. Directly above `export default function OverviewPage() {`, add:

```tsx
/**
 * Sensor, node and gate events arrive over a hundred times a minute, and each
 * would refetch the whole lot map. They are coalesced into one refetch a second
 * (spec 2026-09-19 section 5.2, 2a follow-up M6).
 */
const LIVE_EVENT_TYPES = new Set(["slot_state", "node_health", "gate_status"]);
const LIVE_QUERY_KEYS = ["slots", "lot-map", "nodes", "gates"] as const;
const LIVE_REFETCH_MS = 1000;

```

4. Replace

```tsx
  const onEvent = useCallback(
    (event: LiveEvent) => {
      if (["slot_state", "node_health", "gate_status"].includes(event.type)) {
        void queryClient.invalidateQueries({ queryKey: ["slots"] });
        void queryClient.invalidateQueries({ queryKey: ["lot-map"] });
        void queryClient.invalidateQueries({ queryKey: ["nodes"] });
        void queryClient.invalidateQueries({ queryKey: ["gates"] });
      }
```

with

```tsx
  const liveRefetch = useMemo(
    () =>
      coalesce(() => {
        for (const key of LIVE_QUERY_KEYS) void queryClient.invalidateQueries({ queryKey: [key] });
      }, LIVE_REFETCH_MS),
    [queryClient],
  );
  useEffect(() => () => liveRefetch.cancel(), [liveRefetch]);

  const onEvent = useCallback(
    (event: LiveEvent) => {
      if (LIVE_EVENT_TYPES.has(event.type)) liveRefetch.trigger();
```

5. Replace

```tsx
    [queryClient],
  );
  const connection = useAdminEvents(onEvent);
```

with

```tsx
    [queryClient, liveRefetch],
  );
  const connection = useAdminEvents(onEvent);
```

6. Replace

```tsx
  const lotMap = useQuery({
    queryKey: ["lot-map"],
    queryFn: () => api.get<LotMap>("/api/v1/lot-map"),
    refetchInterval: 15_000,
  });
  const nodes = useQuery({
    queryKey: ["nodes"],
    queryFn: () => api.get<Node[]>("/api/v1/nodes"),
    refetchInterval: 20_000,
  });
  const gates = useQuery({
    queryKey: ["gates"],
    queryFn: () => api.get<GateStatus[]>("/api/v1/gates"),
    refetchInterval: 20_000,
  });
```

with

```tsx
  const lotMap = useQuery({
    queryKey: ["lot-map"],
    queryFn: ({ signal }) => api.get<LotMap>("/api/v1/lot-map", signal),
    refetchInterval: 15_000,
  });
  const nodes = useQuery({
    queryKey: ["nodes"],
    queryFn: ({ signal }) => api.get<Node[]>("/api/v1/nodes", signal),
    refetchInterval: 20_000,
  });
  const gates = useQuery({
    queryKey: ["gates"],
    queryFn: ({ signal }) => api.get<GateStatus[]>("/api/v1/gates", signal),
    refetchInterval: 20_000,
  });
```

- [ ] **Step 6: The two-column slot drawer**

In the same file, replace the whole function `SlotSheet` with:

```tsx
function SlotSheet({ slot, onClose }: { slot: Slot | null; onClose: () => void }) {
  const history = useQuery({
    queryKey: ["slot-history", slot?.id],
    queryFn: () =>
      api.get<SlotHistoryPoint[]>(`/api/v1/slots/${slot!.id}/history${qs({ limit: 60 })}`),
    enabled: Boolean(slot),
  });

  // Spec 2026-09-19 section 5.1: 896 px. At md and wider, the sensors stand in
  // a 320 px column and the events fill the other column's height, scrolling on
  // their own; below md, one column, as before.
  return (
    <Sheet
      open={Boolean(slot)}
      onClose={onClose}
      title={`Slot ${slot?.code ?? ""}`}
      width="max-w-4xl"
    >
      {slot && (
        <div className="grid gap-4 md:h-[calc(100dvh_-_6rem)] md:grid-cols-[320px_minmax(0,1fr)]">
          <div className="space-y-4">
            <p className="text-xs text-slate-500">
              Vehicle class: <strong className="capitalize">{slot.accepts}</strong>
            </p>
            <div className="grid grid-cols-2 gap-3 md:grid-cols-1">
              <div className="rounded-lg border border-slate-200 p-3 dark:border-slate-800">
                <p className="text-xs uppercase text-slate-500">Camera</p>
                <p className="flex items-center gap-2 text-lg font-semibold">
                  <StateDot state={slot.camera_state ?? "unknown"} />
                  {slot.camera_state ?? "unknown"}
                </p>
                <p className="text-xs text-slate-500">
                  fill_ratio {slot.fill_ratio?.toFixed(3) ?? "—"}
                </p>
              </div>
              <div className="rounded-lg border border-slate-200 p-3 dark:border-slate-800">
                <p className="text-xs uppercase text-slate-500">Ultrasonic</p>
                <p className="flex items-center gap-2 text-lg font-semibold">
                  <StateDot state={slot.ultrasonic_state ?? "unknown"} />
                  {slot.ultrasonic_state ?? "unknown"}
                </p>
                <p className="text-xs text-slate-500">
                  distance {slot.distance_mm ?? "—"} mm
                </p>
              </div>
            </div>

            <p className="text-xs text-slate-500">
              Displayed state comes from <strong>{slot.primary_source}</strong> (primary);{" "}
              currently sourced from <strong>{slot.source ?? "none"}</strong>.
              {slot.disagree && (
                <span className="ml-1 text-amber-600">The two sources disagree right now.</span>
              )}
            </p>
          </div>

          <div className="flex min-h-0 flex-col">
            <h3 className="mb-2 text-sm font-semibold">Recent events, both sources</h3>
            {history.isLoading ? (
              <Spinner />
            ) : (
              <ul className="max-h-96 space-y-1 overflow-y-auto text-xs md:max-h-none md:min-h-0 md:flex-1">
                {(history.data ?? []).map((point, index) => (
                  <li
                    key={index}
                    className="flex items-center justify-between gap-2 rounded border border-slate-100 px-2 py-1 dark:border-slate-800"
                  >
                    <span className="text-slate-500">{fmtDateTime(point.ts)}</span>
                    <Badge tone={point.source === "camera" ? "sky" : "violet"}>
                      {point.source}
                    </Badge>
                    <span className="flex items-center gap-1">
                      <StateDot state={point.state} />
                      {point.state}
                    </span>
                    <span className="text-slate-500">
                      {point.fill_ratio !== null
                        ? `fill ${point.fill_ratio.toFixed(2)}`
                        : point.distance_mm !== null
                          ? `${point.distance_mm} mm`
                          : ""}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </Sheet>
  );
}
```

The drawer's content height is its viewport height minus `Sheet`'s header and padding, about
5.5rem, with 6rem allowed. The events column is then the only thing that scrolls. `Sheet` itself
is unchanged, so every other drawer keeps its layout.

- [ ] **Step 7: Amend the 2a spec's admin section**

In `docs/superpowers/specs/2026-09-15-lot-map-2a-design.md` §4.2, replace

```
- Data comes from `/api/v1/lot-map` under query key `["lot-map"]`. The admin
  WebSocket's existing invalidation list gains this key, next to the existing 15 s
  refetch.
```

with

```
- Data comes from `/api/v1/lot-map` under query key `["lot-map"]`, next to the existing
  15 s refetch. Sensor, node and gate events invalidate it, with `["slots"]`, `["nodes"]`
  and `["gates"]`, at most once a second, and a superseded fetch is aborted (amended by
  spec 2026-09-19 §5.2).
```

and replace

```
  - `SlotSheet`, which gains the bay's class and its per-source states
```

with

```
  - `SlotSheet`, which gains the bay's class and its per-source states. It is 896 px wide with
    two columns since spec 2026-09-19 §5.1.
```

- [ ] **Step 8: Gates and tests**

Run `NODE_TEST`. Expected: `ℹ pass 20`, `ℹ fail 0`.
Run gate 5. Expected: clean.
Run `NEXT_BUILD`. Expected: `✓ Compiled successfully`.

- [ ] **Step 9: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2 add platform/frontend/src/lib/coalesce.ts platform/frontend/tests/coalesce.test.ts platform/frontend/src/lib/api.ts platform/frontend/src/app/admin/page.tsx docs/superpowers/specs/2026-09-15-lot-map-2a-design.md
git -C D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2 commit -m "feat: a two-column slot drawer, and lot-map refetches coalesced to one a second on /admin" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 6: Cutover and 2c-2 acceptance

Spec §6.2, §6.3, §7.

This task changes the live stack and **writes to the dev database**, so it starts by asking the
user. Every command below is literal.

`COMPOSE` means:
`docker compose -f D:/SmartParkingLot/platform/docker-compose.yml -f D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/.superpowers/sdd/2026-09-23-lot-plan-redesign-2c2/harness/compose.2c2.yml`

**Who runs what.**
- The implementer runs Steps 1 and 3–8, and 11–12.
- The controller runs Step 2 (asking the user), Step 9 (the browser measurement; only the
  controller drives the browser pane) and Step 10 (the user's check).

**Files:**
- Modify: `docs/superpowers/plans/2026-09-15-lot-map-2a-followups.md`

**Interfaces:**
- Consumes: everything from Tasks 1–5, and the live compose stack.
- Produces: a dev stack running 2c-2, and the acceptance evidence.

- [ ] **Step 1: Preconditions**

Check all of these:
- **The tree is clean.** `git -C D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2 status --short`
  prints nothing, and Tasks 1–5 are committed.
- **The stack is up.** `docker ps --format "{{.Names}}"` lists the six `smartparkinglot-*`
  containers. If Docker Desktop is not running, the controller starts it and waits for the six
  containers.
- **The backup folder exists.** `ls -d D:/SmartParkingLot-backups` succeeds.
- **The override points at the worktree.** Print only these fields, because the full `config`
  output contains `.env` values:

  ```bash
  docker compose -f D:/SmartParkingLot/platform/docker-compose.yml -f D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/.superpowers/sdd/2026-09-23-lot-plan-redesign-2c2/harness/compose.2c2.yml config --format json | D:/SmartParkingLot/platform/.venv/Scripts/python.exe -B -c "import json,sys; s=json.load(sys.stdin)['services']; print({n: s[n]['build']['context'] for n in ('backend','frontend')})"
  ```

  Expected: both contexts are under `D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/platform`,
  or its Windows spelling.

- [ ] **Step 2: Ask the user (controller)**

Stop and ask the user, in these words or close to them:

> Task 6 rebuilds the backend and the frontend from the 2c-2 worktree. It then rewrites the lot
> plan's geometry in the dev database `spl`, using `seed --site-only`. That touches only
> `lot_features` and the gates' map keys; sessions, cards, fees and history are untouched. It
> keeps a backup at `D:\SmartParkingLot-backups\spl-before-2c2.dump`, and the mock keeps running.
> Go ahead?

Continue only on a clear yes.

- [ ] **Step 3: Back up the dev database**

```bash
MSYS_NO_PATHCONV=1 docker exec smartparkinglot-db-1 pg_dump -U spl -d spl -Fc -f /tmp/spl-before-2c2.dump
MSYS_NO_PATHCONV=1 docker cp smartparkinglot-db-1:/tmp/spl-before-2c2.dump D:/SmartParkingLot-backups/spl-before-2c2.dump
MSYS_NO_PATHCONV=1 docker exec smartparkinglot-db-1 stat -c %s /tmp/spl-before-2c2.dump
stat -c %s /d/SmartParkingLot-backups/spl-before-2c2.dump
MSYS_NO_PATHCONV=1 docker exec smartparkinglot-db-1 rm -f /tmp/spl-before-2c2.dump
```

Expected: the two sizes are equal.

- [ ] **Step 4: Rebuild the backend**

```bash
docker compose -f D:/SmartParkingLot/platform/docker-compose.yml -f D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/.superpowers/sdd/2026-09-23-lot-plan-redesign-2c2/harness/compose.2c2.yml up -d --no-deps --build backend
timeout 180 docker logs -f smartparkinglot-backend-1 2>&1 | grep -m1 -E "Application startup complete|Traceback"
```

Expected: `Application startup complete`. 2c-2 adds no migration.

- [ ] **Step 5: Rebuild the frontend**

```bash
docker compose -f D:/SmartParkingLot/platform/docker-compose.yml -f D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/.superpowers/sdd/2026-09-23-lot-plan-redesign-2c2/harness/compose.2c2.yml up -d --no-deps --build frontend
docker ps --filter name=smartparkinglot-frontend-1 --format "{{.Status}}"
```

Expected: the build succeeds, and the status reads `Up … (healthy)` within a minute.

- [ ] **Step 6: Run the site-only seed**

```bash
docker compose -f D:/SmartParkingLot/platform/docker-compose.yml -f D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2/.superpowers/sdd/2026-09-23-lot-plan-redesign-2c2/harness/compose.2c2.yml exec -T backend python -m scripts.seed --site-only
```

Expected: `site seeded: lot features and gate positions only`.

- [ ] **Step 7: Acceptance: the payload**

```bash
MSYS_NO_PATHCONV=1 docker exec smartparkinglot-backend-1 python -c "import json, urllib.request; p = json.load(urllib.request.urlopen('http://localhost:8000/api/public/lot-plan')); f = p['features']; print(len(f), [x['kind'] for x in f].count('lane')); print([x['polygon'] for x in f if x['label'] == 'Central road']); print([x['polygon'] for x in f if x['kind'] == 'lane']); print(p['bounds'])"
```

Expected, four lines:
```
12 1
[[[-6.0, 0.0], [48.0, 0.0], [48.0, 6.0], [-6.0, 6.0]]]
[[[-3.0, 26.0], [-3.0, 3.0], [45.0, 3.0], [45.0, 26.0]]]
[-11.0, -12.5, 53.0, 32.0]
```

- [ ] **Step 8: Acceptance: the mock is unaffected**

At least 5 minutes after Step 6, run:

```bash
docker logs --since 10m smartparkinglot-mock-1 2>&1 | grep -c -E "Traceback|ERROR"
MSYS_NO_PATHCONV=1 docker exec smartparkinglot-db-1 psql -U spl -d spl -At -c "SELECT count(*) FROM sessions WHERE sim AND created_at > now() - interval '5 minutes'"
```

Expected: `0`, then a count of at least `1`. The mock reads only the lot plan's slot codes, and it
keeps driving journeys through the rebuilt backend.

- [ ] **Step 9: Acceptance: the board, measured (controller)**

In the browser pane:
1. Open `http://localhost:3000/board`.
2. Set the viewport to 1920×1080 and reload.
3. Run this script with the page's JavaScript tool:

```js
(() => {
  const svg = document.querySelector('svg[aria-label="Parking lot plan"]');
  const vb = svg.viewBox.baseVal;
  const box = svg.getBoundingClientRect();
  const scale = Math.min(box.width / vb.width, box.height / vb.height);
  const size = (el) => Number(el.getAttribute("font-size")) * scale;
  const labels = [...svg.querySelectorAll('[data-role="gate-label"], [data-role="zone-label"]')];
  const roads = [...svg.querySelectorAll('polygon[data-kind="road"]')].map((p) => p.getBoundingClientRect());
  const onRoad = [...svg.querySelectorAll('[data-role="zone-label"]')].filter((label) => {
    const r = label.getBoundingClientRect();
    return roads.some((road) => r.left < road.right && r.right > road.left && r.top < road.bottom && r.bottom > road.top);
  });
  return {
    pxPerMetre: +scale.toFixed(2),
    smallestLabelPx: +Math.min(...labels.map(size)).toFixed(1),
    zoneLabelsOnRoads: onRoad.map((label) => label.textContent),
    laneLines: svg.querySelectorAll('[data-role="lane-line"]').length,
    arrows: svg.querySelectorAll('[data-role="lane-arrow"]').length,
    pictograms: svg.querySelectorAll('[data-role="gate-pictogram"]').length,
    gateCaptions: [...svg.querySelectorAll('[data-role="gate-label"]')].map((t) => t.textContent),
    focusable: document.querySelectorAll("a[href], button, input, select, textarea, [tabindex]").length,
  };
})()
```

4. Set the viewport to 1080×1920, reload, and run the same script.
5. Take a screenshot at each size, and show them to the user.
6. Reset the viewport afterwards.

Expected:

| Field | 1920×1080 | 1080×1920 |
|---|---|---|
| `pxPerMetre` | about 16.1 | about 15.2 |
| `smallestLabelPx` | about 34.9, at least 32 | about 32.7, at least 32 |
| `zoneLabelsOnRoads` | `[]` | `[]` |
| `laneLines` | 1 | 1 |
| `arrows` | 24 | 24 |
| `pictograms` | 4 | 4 |
| `gateCaptions` | `["VàoIn","RaOut","VàoIn","RaOut"]` (the payload lists gates by node id; corrected after the run) | same |
| `focusable` | 0 | 0 |

A `smallestLabelPx` under 32 fails the plan. Record the values in the report.

The FULL states cannot be triggered on the live lot. Their colours were checked in Task 4
(Step 3), and the user saw them in the brainstorm's mockups.

- [ ] **Step 10: Acceptance: `/admin` (controller, with the user)**

`/admin` needs a sign-in, and agents must not enter passwords. Ask the user to sign in and check
each of these:
- **The map.**
  - The roads join in the lower right.
  - A dashed line with arrows runs down the entry road, east along the central road, and up the
    exit road.
  - The labels of M1–M3, C1 and C2 sit below their bays, and M4 and M5 above theirs.
  - Each gate reads "Vào · In" or "Ra · Out", beside a small car or motorbike.
- **Keyboard.** Press Tab until a bay shows a sky-blue outline, then press Enter. The slot drawer
  opens for that bay.
- **The drawer.** It is wider, with the sensors on the left and the events filling the right
  column, which scrolls on its own.

Record the user's answer.

- [ ] **Step 11: Final suites and gates**

Run `PYTEST tests`, `SCHEMA_PYTEST`, `NODE_TEST`, gates 1–5, and `NEXT_BUILD`. Expected: all green,
and `git -C D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2 status --short` is clean.

- [ ] **Step 12: Close the 2a follow-ups that 2c-2 resolves**

In `docs/superpowers/plans/2026-09-15-lot-map-2a-followups.md`, make these replacements.

1. **M6.** Replace the whole bullet that starts ``- **M6. `/admin` refetches too eagerly.**`` (it
   runs to `it belongs with the `/admin` redesign in §3.`) with:

```markdown
- **M6. `/admin` refetches too eagerly** (resolved in plan 2c-2). Sensor, node and gate
  events now invalidate the four queries at most once a second, and a superseded fetch
  is aborted (spec 2026-09-19 §5.2).
```

2. **§3.** Replace the whole section `## 3. The `/admin` lot-plan redesign`, from its heading down
   to the line before `## 4. Deferred minors`, with:

```markdown
## 3. The `/admin` lot-plan redesign

Resolved in plan 2c-2 (spec `docs/superpowers/specs/2026-09-19-lot-plan-redesign-2c2-design.md`):
- the roads connect (P1)
- a dashed centre line with direction arrows runs along a new `lane` feature
- zone labels stand at their zone's outer end
- gates read `Vào` / `In` or `Ra` / `Out` beside a class pictogram
- the slot drawer is 896 px with two columns

Of the Task 5 minors, keyboard access and the gate key are fixed. The theme item is closed as
won't fix: `/admin` is light-only by design.

```

3. **Portrait header.** In §5, replace the bullet

```markdown
- **Portrait header.** On the 1080×1920 board the header title wraps inside
  "· SMART PARKING". This predates 2a.
```

with

```markdown
- **Portrait header** (resolved in plan 2c-2). "· SMART PARKING" no longer breaks inside
  the phrase.
```

Then commit:

```bash
git -C D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2 add docs/superpowers/plans/2026-09-15-lot-map-2a-followups.md
git -C D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2 commit -m "docs: close the 2a follow-ups that plan 2c-2 resolves" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

## After the merge

This is not a task. The controller runs these steps after the final review, once
`superpowers:finishing-a-development-branch` has merged the branch into `main`.

The live backend and frontend still run images built from the worktree, so they move back to
`main` before the worktree goes:

1. **Merge.** Call `ExitWorktree` with `action: "keep"`, then merge from the main checkout, as that
   skill directs.
2. **Rebuild the two services from `main`,** with only the base compose file:

   ```bash
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml up -d --no-deps --build backend
   docker compose -f D:/SmartParkingLot/platform/docker-compose.yml up -d --no-deps --build frontend
   ```

   No seed is needed. The database already holds the new geometry, and `main`'s `seed_site` would
   write the same rows. The mock was never rebuilt, and still mounts `D:\SmartParkingLot\platform\sim`.
3. **Remove the worktree and its branch.** There is no harness database to drop.

   ```bash
   git -C D:/SmartParkingLot worktree remove D:/SmartParkingLot/.claude/worktrees/lot-plan-2c2
   git -C D:/SmartParkingLot branch -d lot-plan-2c2
   ```
