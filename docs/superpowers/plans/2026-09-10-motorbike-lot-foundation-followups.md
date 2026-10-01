# Plan 1 follow-ups: motorbike lot foundation

What plan 1 (`docs/superpowers/plans/2026-09-10-motorbike-lot-foundation.md`)
deliberately left undone. The items come from the per-task reviews, the final
whole-branch review, the re-review of its fix round, and the controller's own
checks. The execution ledger that recorded them lived in a git-ignored
workspace; this file is where they survive.

## 1. Re-seeding retired slots added in the dashboard (resolved in plan 2a)

The seed now retires only the ten codes the pre-plan-1 seed created (A1-A5,
B1-B5); a slot an operator adds in the dashboard (NFR-10) survives a re-seed.
`tests/test_seed_retire.py` pins this. A re-seed still rewrites the seven zones
and sixty bays that `lot_geometry.py` declares, by design.

## 2. Freeze migration 0001 (done in plan 2a)

Done in plan 2a task 1: 0001 runs frozen DDL (`0001_initial_schema.sql`)
captured from the models at `a721d07`, proven equal to the old chain by schema
fingerprint. The history below explains why it was needed.

Until then, `platform/backend/alembic/versions/0001_initial.py` built the tables
with `SQLModel.metadata.create_all()` from the **live** models. So every model
change reached a fresh database twice: once through 0001, and again through the
migration that introduced it.

Migration 0002 survived only because every statement sat behind an inspector
guard, and those guards match on names alone. That is how a fresh database once
got a duplicate foreign key on `cards.vehicle_id` (fixed in plan 1 by naming the
key on the model). The guards stay after the freeze, because the databases the
old 0001 created after plan 1's model changes already hold 0002's columns.

This follow-up asked for 0001's `create_all()` to be replaced with frozen DDL
for the 0001-era schema before plan 2 added any migration. Until the freeze,
`tests/test_migration_matches_models.py` was the only guard, and it watched six
tables by column name. It now also checks every model table against the
columns the migrations create.

## 3. Plan 2 scope surfaced by plan 1

- **Simulator.** Plan 2a rebuilt `platform/sim/mock_publisher.py` for the 60-bay
  lot: both sources and retained heartbeats for all 14 gate, zone and sonar
  nodes, with ids read from `nodes.yaml` and `lot_geometry.py`, and a supervisor
  that survives broker restarts. Plan 2b added gate and card journeys on the four
  lanes. Unity's `SimConfig.cs` still names the retired ids until plan 3.
- **The live mock's gate and health traffic.** Plan 2a replaced the mock that
  produced it. The new mock publishes as the real node ids and survives broker
  restarts, and task 8 confirmed node_health rows from all 14 simulated nodes.
  Plan 2b's journeys brought gate detections back.
- **Retire nodes.** `Node` has no `is_active` column, so reseeding an old
  database leaves the retired node rows in place, although nothing points at
  them any more. Add a retirement flag, or delete them once no history refers to
  them.
  **Resolved in plan 2c-4:** a retirement flag, retire and restore for admins, and the seed retires
  every node nodes.yaml does not list (spec 2026-10-01 §2).
- **Per-class fee policies in the admin API and UI** (resolved in plan 2b).
  `FeePolicyIn` takes the class, the mode and every flat-tariff field. The settings
  page edits policies per class with a draft preview, and `tests/test_fee.py`
  covers `NightBasis.ENTRY` and `NightBasis.EXIT`.
- **Synthetic motorbike sessions in the seed** (resolved in plan 2b). The seed
  writes 30 days of motorbike sessions billed on the motorbike tariff, the
  registered demo fleet, and slot history for all 60 bays.

## 4. Plan 3: one source for lot geometry

Spec section 9 kept Unity's `LotLayout` as "the single source of every
position", while plan 1 made `platform/backend/scripts/lot_geometry.py` the
source of `map_polygon`. That was two sources for one geometry.

**Decided 2026-09-15:** `lot_geometry.py` is the single source. The web receives
positions through the seed (plan 2a,
`docs/superpowers/specs/2026-09-15-lot-map-2a-design.md`), and plan 3 generates
`LotLayout` from it, as `sim/unity/tools/generate_csharp_dtos.py` does for the
DTOs. Slots added in the dashboard (NFR-10) keep their `map_polygon` in the
database and are drawn from there; plan 2a's seed fix stops a re-seed from
retiring them.

## 5. Deferred minors

Tests:
- `plates_match`: no test fails if the `len(ca) in (8, 9)` guard is removed. Add
  one: a length-10 pair that differs only at index 3 must not match.
  **Resolved in plan 2c-1.**
- `fee_quote`: no HTTP-level test asserts the 422 for naive timestamps. The repo
  has no TestClient harness at all.
  **Resolved in plan 2c-1** (`tests/test_fee_quote_route.py`).
- `test_adjacent_fingers_are_one_inter_finger_gap_apart` groups fingers by
  float-tuple keys. That is safe with today's literal origins; revisit it if the
  origins become computed.

Migration 0002:
- The inspector guards match on names only, never on type, nullability or
  default.
- `alembic upgrade 0001:0002 --sql` (offline SQL) no longer works, because the
  guards need a live connection.
- No enum column has a CHECK constraint. This predates plan 1 (since 0001).

Seed:
- `generate()`'s idempotence guard checks only whether any session exists. A run
  interrupted after the sessions commit therefore leaves the later tables
  partial. `--reset` recovers.
- The seed now prices the sessions it generates through `compute_fee`. An
  upgraded database keeps the synthetic sessions its old seed wrote, at the fees
  that seed gave them, until `--reset`.
- `active_policy_for` copies `session_engine.get_active_policy`'s selection
  rule, because that one is async and the seed is sync. No test keeps the two in
  step. Move the rule into one pure function in `fee.py` that both call; that
  also settles the `get_active_policy` placement nit in section 6.

Docs:
- `platform/README.md`'s operational notes say the UTC-to-local conversion
  happens in `frontend/src/lib/format.ts` and nowhere else. The backend also
  converts, through `LOT_TZ` in `app/models/base.py`: the fee tariff since this
  branch, and the stats heatmap since before it.

Cosmetic:
- The `_FIRST_DIGIT_INDEX` comment's length-8 row undersells that the second
  series character may be a digit.
- Duplicate mid-file imports in `test_plate.py` and `test_contract.py`.
- A double blank line after the backend block in the generated ACL.

## 6. Pre-existing issues outside plan 1

- `platform/.env.example` sets `ADMIN_PASSWORD=admin`, which contradicts NFR-8
  and the file's own header.
- There is no `.dockerignore` for the `platform/` build context. `.env` and a
  local `mosquitto/passwd` therefore reach the Docker daemon on every build,
  though not the image layers.
- CI's `types` job runs `npx --yes openapi-typescript` without `npm ci`, so it
  uses whatever version npm serves rather than the lockfile's 7.13.0. CI also
  never runs `tsc --noEmit`. Fix: run `npm ci` in `platform/frontend`, use the
  local binary, and add a `tsc --noEmit` step.
  **Resolved in plan 2c-1:** the job runs `npm ci` and the lockfile's binary,
  and the `frontend` job runs `tsc --noEmit`.
- `create_zone` does not catch `IntegrityError`, unlike the slot, node, card and
  user routes, so a conflict returns an unhandled 500.
  **Resolved in plan 2c-3** (spec 2026-09-26 §5.1).
- `evaluation.py` hardcodes `'Asia/Ho_Chi_Minh'` in SQL instead of using
  `LOT_TZ`.
- Nits:
  - `get_active_policy` is fee logic living in `session_engine`; `fee.py` is its
    natural home.
  - `_car_row` keys the sonar offset on the label string `"C1"`.
  - `load_nodes` does not reject duplicate ids.
  - `admin_misc.py` uses Starlette's deprecated `HTTP_422_UNPROCESSABLE_ENTITY`
    constant, which warns at runtime.
    **Resolved in plan 2c-3.**
