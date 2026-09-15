# Plan 1 follow-ups: motorbike lot foundation

What plan 1 (`docs/superpowers/plans/2026-09-10-motorbike-lot-foundation.md`)
deliberately left undone. The items come from the per-task reviews, the final
whole-branch review, the re-review of its fix round, and the controller's own
checks. The execution ledger that recorded them lived in a git-ignored
workspace; this file is where they survive.

## 1. Open at merge: re-seeding retires slots added in the dashboard

To converge an old-seeded database onto the current lot, `seed_lot`
(`platform/backend/scripts/seed.py`) sets `is_active = False` on every slot
whose code `scripts/lot_geometry.py` does not declare. That is meant for the old
seed's A1-A5 and B1-B5. It also catches a slot an operator added through
`POST /api/v1/slots`, which is the documented way to add a slot without a code
change (NFR-10). So re-running the seed without `--reset` silently takes such a
slot off the board.

- Nothing runs the seed automatically. `entrypoint.sh` runs only the migrations
  and `scripts.create_admin`, so the risk is a manual re-seed of a database that
  has operator-added slots.
- It is reversible and loses nothing: the row is kept, and
  `PATCH /api/v1/slots/{id}` with `is_active: true` restores it.
- Fix: retire only the codes the pre-plan-1 seed created (A1-A5, B1-B5), or put
  the wider retirement behind an explicit flag. Add a test that an
  operator-added slot survives a re-seed.
- Related, and intended: a re-seed also rewrites the 7 declared zones and the 60
  declared slots from `lot_geometry.py`, so dashboard edits to those revert.
  Say so next to the seed command in `platform/README.md`.

## 2. Plan 2's first task: freeze migration 0001

`platform/backend/alembic/versions/0001_initial.py` builds the tables with
`SQLModel.metadata.create_all()` from the **live** models. So every model change
reaches a fresh database twice: once through 0001, and again through the
migration that introduces it.

Migration 0002 survives only because every statement sits behind an inspector
guard, and those guards match on names alone. That is how a fresh database once
got a duplicate foreign key on `cards.vehicle_id` (fixed on this branch by naming
the key on the model).

Replace 0001's `create_all()` with frozen DDL for the 0001-era schema before
plan 2 adds any migration. Until then, `tests/test_migration_matches_models.py`
is the only guard, and it watches six tables by column name.

## 3. Plan 2 scope surfaced by plan 1

- **Rebuild the simulator for the new lot.** `platform/sim/mock_publisher.py`
  (lines 64-67) and Unity's `SimConfig.cs` (lines 28-31) still publish as the
  retired node ids: `gate-in-01`, `gate-out-01`, `zone-a-node` and `sonar-a`.
  - The new broker ACL denies their gate events, card taps, sonar readings and
    health messages.
  - Only zone slot writes (`spl/v1/zone/<id>/slots`) pass. Those stop matching
    once a database is reseeded into the 60-slot layout, where zones 1-2 become
    motorbike rows M1 and M2.
- **The live mock's gate and health traffic.** In the development stack, no gate
  detection or node-health row has reached the database since 2026-09-08, before
  plan 1 began. Investigate alongside the rebuild.
- **Retire nodes.** `Node` has no `is_active` column, so reseeding an old
  database leaves the retired node rows in place, although nothing points at
  them any more. Add a retirement flag, or delete them once no history refers to
  them.
- **Per-class fee policies in the admin API and UI.** `FeePolicyIn`, the create
  and patch body, has no `vehicle_class`, `mode`, night, curfew or overnight
  fields. So the admin API can only create class-less policies, and it cannot
  edit the flat-tariff fields of the seeded motorbike and car policies. The
  settings page likewise previews the class-less policy only. Add the fields and
  a vehicle-class selector. Once policies can use them, add tests for
  `NightBasis.ENTRY` and `NightBasis.EXIT`.
- **Round `map_polygon` coordinates** to 3 decimal places where the lot-map API
  payload is shaped. Today they carry float noise such as `10.600000000000001`.
- **Synthetic motorbike sessions in the seed.** Every seeded session is a car,
  and cars are priced at 0, so seeded revenue is 0.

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
- `fee_quote`: no HTTP-level test asserts the 422 for naive timestamps. The repo
  has no TestClient harness at all.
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
- `create_zone` does not catch `IntegrityError`, unlike the slot, node, card and
  user routes, so a conflict returns an unhandled 500.
- `evaluation.py` hardcodes `'Asia/Ho_Chi_Minh'` in SQL instead of using
  `LOT_TZ`.
- Nits:
  - `get_active_policy` is fee logic living in `session_engine`; `fee.py` is its
    natural home.
  - `_car_row` keys the sonar offset on the label string `"C1"`.
  - `load_nodes` does not reject duplicate ids.
  - `admin_misc.py` uses Starlette's deprecated `HTTP_422_UNPROCESSABLE_ENTITY`
    constant, which warns at runtime.
