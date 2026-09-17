# Plan 2a follow-ups: the lot map on the web

What plan 2a (`docs/superpowers/plans/2026-09-15-lot-map-2a.md`, spec
`docs/superpowers/specs/2026-09-15-lot-map-2a-design.md`) deliberately left undone.
The items come from the per-task reviews, the final whole-branch review, the
user's review of `/admin` after the live cutover, and the final fix wave. The
execution ledger that recorded them lived in a git-ignored workspace; this file is
where they survive. The changes made during execution are in the spec's §12.

## 1. After the merge, in this order

The live stack runs plan 2a's code from its worktree until these steps are done.
A second, git-ignored compose file points the backend, frontend and mock builds
at the worktree, and the mock bind-mounts the worktree's `platform/sim`. The
final fix wave rebuilt only the frontend. The running backend image still
predates that wave's backend changes: a dashboard slot taking its zone's class,
the gate-label and invalid-config rules, and the aiomqtt pin. The running mock
process predates its new seed hint, which is on its mounted `platform/sim` and
applies from its next restart.

1. **Rebuild the backend, frontend and mock from `main`,** passing only the base
   compose file, `-f D:/SmartParkingLot/platform/docker-compose.yml`. Use
   `--no-deps`, rebuild the mock last with `--profile sim`, and never recreate
   the broker.
2. **Retire the git-ignored override** (`compose.2a.yml`), so no later compose
   command builds from the worktree again.
3. **Only then remove the worktree.** The mock mounts the worktree's
   `platform/sim`, so removing the worktree first breaks the mock on its next
   restart.
4. **Run `ALL=1 dbx.sh drop`.** It removes the `spl_2a_harness` superuser role
   and the throwaway databases from the dev Postgres. `dbx.sh` lives in the
   worktree's git-ignored `.superpowers/sdd/2026-09-15-lot-map-2a/` directory,
   so copy it out before step 3.

## 2. Waiting for a design decision

- **M5. Stale heartbeats can still bring nodes online.** A replayed heartbeat is
  ignored only while its `(ts, node_id)` row is still stored (spec §12). After
  `seed --reset`, which truncates `node_health`, or after the 30-day retention
  drops the row, a backend restart with the mock stopped replays 14 retained
  `online: true` heartbeats as new. They mark the nodes online, and the next
  offline sweep raises 14 CRITICAL alerts. A stronger rule: a heartbeat older
  than the offline window never brings a node online. **Why it waits:** it needs
  a decision on the window, and on how far a real node's clock may drift before
  its heartbeats count as stale.
- **M6. `/admin` refetches too eagerly.** Every sensor observation, keep-alives
  included, invalidates `["lot-map"]`, `["nodes"]` and `["gates"]` in
  `admin/page.tsx`'s `onEvent`, so each one causes a full `/api/v1/lot-map`
  fetch. `api.get` passes no abort signal, so superseded requests are never
  cancelled either. That is about 120 events a minute per admin tab. Coalesce
  the refetch to about once a second, or update the query cache from the events
  themselves. **Why it waits:** spec §4.2 mandates the pattern, it is fine at
  demo scale, and it belongs with the `/admin` redesign in §3.

## 3. The `/admin` lot-plan redesign

On 2026-09-17, after checking `/admin` on the live stack, the user asked for
these. It was not an acceptance blocker: "you can redesign these anytime, just
keep them in mind."

- **Roads should visibly connect (P1).** The shared exit road does not join the
  central road: the corner x ∈ [42, 48], z ∈ [0, 6] is empty. The defect is in
  parent spec §2.1 (`docs/superpowers/specs/2026-09-09-motorbike-lot-design.md`),
  where the central road ends at x = 42 and the exit road starts at z = 6. 2a
  copied it faithfully, and `test_fixed_circulation_matches_spec_section_2_1` in
  `platform/backend/tests/test_lot_geometry.py` now locks it in. Fix it at the
  source, in this order:
  1. Amend §2.1, extending the central road to x = 48.
  2. Update `FEATURES` in `platform/backend/scripts/lot_geometry.py`.
  3. Update that test.
  4. Re-seed.

  Plan 3 then generates Unity's `LotLayout` from the corrected geometry.
- **Dashed road markings.** Draw lane lines on the roads.
- **Zone labels off the roads.** M1–M3, C1 and C2 are labelled on the central
  road. Since the final fix wave, the board's two-line finger labels stand on it
  too.
- **A larger slot detail drawer** on `/admin`.
- **Fold in the deferred Task 5 minors:**
  - Accessibility: clickable bays sit inside an `svg` with `role="img"`, with no
    `role="button"` or keyboard handler. This regressed from the old `LotMap`,
    which at least set `role="button"`.
  - Theme: `/admin` never passes `theme`, so the plan draws its light palette on
    a dark page. The app has no theme context to read.
  - Gate key: gate markers are keyed by label, which breaks if two gates ever
    share one.

## 4. Deferred minors

Every item below was triaged "can wait" by the final whole-branch review.

Migrations and their tests (Task 1):
- Ruff and cosmetic items in `tests/test_migration_matches_models.py`:
  - E305 and E501
  - an import-order nit and a long line in brief-verbatim text
  - `_load_migration_0001` duplicates `_load_migration_0002`
  - `MIGRATIONS_DIR` recomputes `MIGRATION_0002_PATH`'s directory

  CI runs pytest only.
- `test_migration_0001_does_not_depend_on_the_live_models` misses several import
  forms: `from app.models.core import …`, `ast.Import`, and sqlmodel imports. The
  `create_all` check still catches what matters.
- `test_frozen_0001_sql_splits_into_statements` is partly tautological: it
  checks `endswith(";")`, does not enforce the allowed statement prefixes, and
  leaves `_statements()`'s two `ValueError` branches untested. The schema
  fingerprint proof covers the SQL itself.

Geometry (Task 2):
- `GateSpec.map_xy` rounds only x, and returns `BARRIER_Z` unrounded. That is
  harmless while it is 29.0; `_r(BARRIER_Z)` would make the rounding rule hold by
  construction.

Availability (Task 3):
- The public WebSocket's initial send and heartbeat forward the cached snapshot
  without `PublicAvailability` validation (`app/ws/board.py`). For the seconds
  between a deploy and the first `refresh()`, a client can get a payload without
  `classes`. Two things cover this: the startup warm-up, and the board, which
  since the final fix wave reads "—" for a class with no counts.
- `summarise()` has no test for a class with no rows, or for empty rows.

Lot-map API (Task 4):
- `lot_plan.load()` joins `SlotStateRow` even for the public plan, which discards
  it. The extra join is negligible, and nothing leaks.

The mock and heartbeat ingestion (Task 7):
- The mock installs its signal handlers only after `wait_until_seeded`, and the
  reconnect sleep ignores `stop`. With python as PID 1, a SIGTERM during the seed
  wait waits for SIGKILL; the worst case is a forced kill after 10 s.
- Loop tasks are cancelled only after `Client.__aexit__`. That is harmless on
  aiomqtt 2.5.1, now pinned below 3.
- A loop failure is logged with `%r` and no traceback, so a code bug shows up
  only as a silent 5 s reconnect loop. Cheap to add.
- No test covers the supervisor's cancelled or ended-without-error branches. The
  occupancy test passes with a single occupied bay and checks no dwell bounds.
- `ingestor._on_node_health` commits unconditionally, including an empty
  transaction for a replayed heartbeat.
- Older ruff items in `app/services/health.py`: `datetime.timezone.utc` rather
  than `datetime.UTC`, and an unused loop variable in `sweep_offline`.

## 5. Noticed during the final fix wave

- **CI.** `.github/workflows/contract.yml` still installs aiomqtt without an upper
  bound. The fix wave pinned `<3` in `platform/backend/Dockerfile` and
  `pyproject.toml` only.
- **Portrait header.** On the 1080×1920 board the header title wraps inside
  "· SMART PARKING". This predates 2a.
- **Measuring the board.**
  - "320 px digits" (FR-9.2) is the count's font size, not its glyph height.
  - Each count's line height is 0.9, so a counter's `scrollHeight` exceeds its
    `clientHeight` by the font's descent area, although the digits stay inside.
    Measure the ink, not `scrollHeight`.
- **`create_slot`.** It answers any `IntegrityError` with 409 "Slot code …
  already exists", including a `zone_id` that names no zone. This predates 2a.
