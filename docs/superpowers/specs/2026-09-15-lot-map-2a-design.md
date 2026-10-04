# Plan 2a: the lot map on the web (design)

**Date:** 2026-09-15
**Parent spec:** `docs/superpowers/specs/2026-09-09-motorbike-lot-design.md`, which remains
the authority for everything it already decides (site layout §2, lot map §8)
**Builds on:** plan 1 (`docs/superpowers/plans/2026-09-10-motorbike-lot-foundation.md`,
merged to `main`) and its follow-ups doc
**Status:** design approved in brainstorming on 2026-09-15; implementation plan:
`docs/superpowers/plans/2026-09-15-lot-map-2a.md`
**Amended by:** `docs/superpowers/specs/2026-10-04-docs-amendments-2c5-design.md` (§3.4, §3.5)

---

## 1. Goal, and why plan 2 is split

Plan 1 said plan 2 "covers session/RFID, availability, the lot-map API and the UI".
That is too much for one review cycle, so plan 2 is split at the first thing a user
can see:

- **2a (this document):** the 60-bay lot is drawn and live on `/admin` and `/board`,
  fed by a rebuilt mock that speaks for the 15 real node ids.
- **2b (later):** sessions and RFID for both classes. That covers per-lane
  `vehicle_class` on sessions, registered tags, gate and card traffic in the mock,
  and per-class fee administration.

2a ships a working demo on the new layout without touching the session engine.

### Decisions taken in brainstorming

| # | Decision | Rejected alternative |
|---|---|---|
| D1 | Split plan 2 into 2a (map on the web) and 2b (sessions/RFID) | One plan 2; or backend-then-UI |
| D2 | `platform/backend/scripts/lot_geometry.py` is the **single source of every position**. The web receives positions through the seed. Plan 3 **generates** Unity's `LotLayout` from it | Unity's `LotLayout` as the source (the parent spec's old §9 wording) |
| D3 | Positions reach the web as **DB copies written by the seed**, and the lot-map API **reads only the DB** | A generated JSON artifact; importing `lot_geometry` from the API |
| D4 | Cut the dev database over with **`seed --reset`**. A backup is taken first | Converging in place, which mixes the old 10-slot history into the analytics |
| D5 | The 2a mock simulates **bay-level occupancy only**, with no gate or card events | Gate traffic now, which would be priced by the class-less hourly policy until 2b |
| D6 | `/board` uses layout **A**: two large per-class counters on the left, the plan on the right | Map-dominant (B); counts-first with a small map strip (C) |
| D7 | `/admin` labels bays **by finger** ("M2 · 7/10"). A bay's code appears on hover and in the detail drawer | A code printed on every bay, which is unreadable at 1 m × 2.2 m |

---

## 2. Scope and task order

Each task gets its own implementer and task review.

| # | Task | Why this position |
|---|---|---|
| 1 | Freeze migration 0001 | Plan 1's follow-ups make this plan 2's first task. Task 2 adds a table, and an unfrozen 0001 would create that table twice on a fresh database |
| 2 | Site geometry: gates and circulation in `lot_geometry.py`, migration `0003_lot_features`, seed changes | Everything downstream reads these rows |
| 3 | Per-class availability in the snapshot, the public API and the public WebSocket | The board's counters |
| 4 | The two lot-map endpoints and their contract models, then regenerate `api.d.ts` | The UI's data |
| 5 | The shared `LotPlan` component and `/admin` | |
| 6 | `/board` in layout A | |
| 7 | The new mock, and idempotent `node_health` ingestion (§5) | Needs the seeded 60-bay topology to check itself against |
| 8 | Cutover and 2a acceptance | Live stack; needs all of the above |

**In 2a but not a task of its own.** This commit amends the parent spec's §9 to
record D2, and records D2 in the follow-ups doc's §4.

**Out of scope, left for 2b:**
- gate and card events
- per-lane `vehicle_class` on sessions: today no session ever gets a class, so every
  session falls back to the class-less "Default hourly" policy
- registered tags (parent spec §6)
- per-class fee policies in the admin API and UI
- synthetic motorbike sessions in the seed
- a node-retirement flag
- per-class counts in the MQTT `BoardDisplay` message for a hardware LED board
- the doc amendments listed in parent spec §11

---

## 3. Backend

### 3.1 Geometry, defined in `lot_geometry.py` and nowhere else

**Gates.** A new `GATES` constant holds one `GateSpec(node_id, direction, accepts,
label, lane_x)` per lane; its `map_xy` is derived, not typed. Each barrier sits on
the barrier line z = 29 (parent spec §2.1) at its lane's centre:

| Node | Direction | Class | Lane (x) | `map_xy` (x, z) |
|---|---|---|---|---|
| `gate-moto-in` | entry | motorbike | [−11, −6] | (−8.5, 29) |
| `gate-car-in` | entry | car | [−6, 0] | (−3.0, 29) |
| `gate-car-out` | exit | car | [42, 47] | (44.5, 29) |
| `gate-moto-out` | exit | motorbike | [47, 53] | (50.0, 29) |

**Circulation.** A new `FEATURES` constant lists axis-aligned rectangles, stored as
four `[x, z]` corners like `map_polygon`. The lane (spec 2026-09-19) is the one exception: its points are an open path, not a rectangle.

| Kind | Label | Extent |
|---|---|---|
| plaza | Entry plaza | x ∈ [−11, 0], z ∈ [26, 32] |
| road | Shared entry road | x ∈ [−6, 0], z ∈ [6, 26] |
| road | Central road | x ∈ [−6, 48], z ∈ [0, 6] (was 42; amended by spec 2026-09-19 §2.1) |
| road | Shared exit road | x ∈ [42, 48], z ∈ [6, 26] |
| plaza | Exit plaza | x ∈ [42, 53], z ∈ [26, 32] |
| lane | Traffic lane | (−3, 26) → (−3, 3) → (45, 3) → (45, 26), an open path in driving order: **derived** from the three roads' centre lines (spec 2026-09-19 §2.1) |
| aisle | M1 … M5 | x ∈ [origin.x + 2.2, origin.x + 4.7], z over the finger's extent: **derived** from `ZONES` and the bay constants, never typed |
| aisle | Car aisle | x ∈ [31, 37], z ∈ [−12.5, 0]: **derived** |

**Rounding.** `lot_geometry` rounds every coordinate it emits to 3 decimal places.
This removes float noise such as `10.600000000000001` at the source, for the seed now
and for the Unity generator later.

**Tests (pure, no database):**
- every gate lies inside its lane on z = 29
- every gate's node id exists in `nodes.yaml` with kind `gate`, and the four gates
  cover all four gate nodes
- the feature extents match parent spec §2.1
- plazas and roads form one connected network, and the lane lies on the roads, starting and ending on a plaza's edge (spec 2026-09-19)
- aisle widths equal `MOTO_AISLE` and the 6.0 m car aisle
- the site bounds are 64 × 44.5 m

### 3.2 Database

**Migration `0003_lot_features`** adds one table:

| Column | Type | Notes |
|---|---|---|
| `id` | serial PK | draw order: plazas, then roads, then the lane, then aisles (the lane since spec 2026-09-19) |
| `kind` | VARCHAR(32), NOT NULL | `plaza` \| `road` \| `aisle` \| `lane`, via the project's `enum_column` pattern with a new `LotFeatureKind` enum (`lane` since spec 2026-09-19; no migration, as the column has no CHECK) |
| `label` | VARCHAR(64), NULL | |
| `polygon` | JSONB, NOT NULL | `[[x, z], …]` in metres, lot-plan coordinates |

It is the first ordinary migration after the freeze: no inspector guards, and it
works on fresh and existing databases alike. The model/migration drift test covers
the new table.

**Gate positions** go where parent spec §8 already put them: `nodes.config`. The seed
merges `{"map_xy": [x, z], "direction": …, "accepts": …, "map_label": …}` into each
gate node's `config` and leaves any other keys in place.

### 3.3 Seed changes (`scripts/seed.py`)

- Rewrite all `lot_features` rows on every run: delete them, then insert them in
  `FEATURES` order. The rows are static, so the result is idempotent by construction.
- Merge each gate's position into its node's `config`.
- **Fix the follow-ups' open issue §1.** Retire only the ten codes the pre-plan-1 seed
  created (`A1`–`A5`, `B1`–`B5`), not every undeclared code. The decision becomes a
  pure function, `slots_to_retire(existing_codes, declared_codes)`, so it can be
  tested without a database. An operator-added slot now survives a re-seed.

### 3.4 Per-class availability (`app/services/availability.py`)

`build_snapshot` gains per-class totals, keyed on `Slot.accepts`:

- `classes: [{vehicle_class, total, free, occupied, unknown}]`, one entry per class
  present
- each zone gains `label` (from `map_label`) and `accepts`

UNKNOWN is still never counted as free (doc 06 §8.2). `PublicAvailability`, the
public GET and the public WebSocket share this payload, so all three change together.

The retained MQTT `BoardDisplay` is built from the same snapshot and does **not**
change. It forbids unknown fields, so `refresh()` publishes a projection of the
snapshot onto its original fields, and the public payload uses API-only zone and
class models (amended while planning; see §11).

*Amended 2026-10-04 (plan 2c-5): a zone owns the vehicle class. `ZoneCreate.accepts` is required, a slot takes its zone's class, and a zone with active slots keeps its class (spec 2026-10-01 §6).*

### 3.5 The two lot-map endpoints

Both return geometry in lot-plan metres plus `bounds: [min_x, min_z, max_x, max_z]`,
computed from features, bays and gates.

| | `GET /api/v1/lot-map` (authenticated, `/admin`) | `GET /api/public/lot-plan` (anonymous, `/board`) |
|---|---|---|
| zones | id, label, name, accepts, node_id | id, label, accepts |
| slots | `SlotOut`, gaining `map_polygon` and `accepts`, with per-source state and `disagree` as today | code, zone_id, accepts, map_polygon, with **no state** |
| gates | node_id, label, direction, accepts, map_xy, online | label, direction, accepts, map_xy |
| features | kind, label, polygon | kind, label, polygon |

- **Live state on the board** keeps arriving through the existing public WebSocket,
  which sends codes and states. `/board` fetches the static plan once, then joins the
  two on the slot code.
- **Slots without a `map_polygon`**, for example ones added from the dashboard
  (NFR-10), are returned and counted as normal. The admin UI lists them as chips, as
  it does today.
- **Gates without `map_xy`** are omitted from the drawing.
- **Data minimisation (FR-9.7).** The existing public-endpoint test is extended to
  `/api/public/lot-plan`: no plate, card, session or vehicle field may appear.

*Amended 2026-10-04 (plan 2c-5): a slot created or edited from the dashboard can carry a `map_polygon`, which must lie inside the bounding box of the lot's features (spec 2026-10-01 §7).*

### 3.6 Contract

- The new response models live in `sp_schemas/api.py`: `LotPlan`, `LotPlanZone`,
  `LotPlanSlot`, `LotPlanGate`, `LotMap`, `LotMapZone`, `LotMapGate` and
  `LotFeature`, plus `AvailabilityZone` and `AvailabilityClass` for the
  availability payload.
- Every new field has a default or is required deliberately; the existing
  response-model test enforces this.
- `api.d.ts` is regenerated through the existing CI procedure. MQTT payloads do not
  change, so neither the JSON Schemas nor the C# DTOs move.

---

## 4. Frontend

### 4.1 `LotPlan` (`components/lot-plan.tsx`), shared

- **Orientation.** One SVG in lot-plan metres, **north up**: SVG `x = x`, SVG
  `y = −z`. The `viewBox` is the payload's bounds plus a margin. The entry and exit
  plazas therefore sit at the top, M4 and M5 just above the central road, M1–M3 below
  it, and the car rows at the bottom right.
- **Layers, bottom to top** (amended by spec 2026-09-19 §3):
  1. area features (plazas, roads, aisles). Plazas and roads are outlined in their own fill, so
     shared edges show no seam, and a feature kind the component does not know is skipped.
  2. lane markings: a dashed centre line and direction arrows along each `lane` feature
  3. bays: green free, red occupied, hatched grey unknown (the existing palette)
  4. gate markers, captioned `Vào` / `In` or `Ra` / `Out` (from `direction`), with a car or
     motorbike pictogram (from `accepts`) on the lot side of the barrier
  5. zone labels with the zone's free count (D7), each at its zone's outer end: the side away
     from the nearest road
- **Hover.** Each bay carries an SVG `<title>` with its code and state. That is the
  hover tooltip; no custom tooltip code is needed.
- **Props:**
  - `plan` (geometry)
  - `states` (code → shown state)
  - `highlight` (codes to outline amber)
  - `onSelect` (optional; the admin passes it, the board does not). When it is given, the plan is
    keyboard-operable: bays are buttons, Enter or Space selects one, and focus shows a sky-blue
    outline (spec 2026-09-19 §3.5).
- Bays with no `map_polygon` are not drawn.

### 4.2 `/admin`

- `LotPlan` replaces the inline `LotMap`, which draws from camera-image `polygon`
  and cannot place seven cameras' bays on one plan (parent spec §7).
- Data comes from `/api/v1/lot-map` under query key `["lot-map"]`, next to the existing
  15 s refetch. Sensor, node and gate events invalidate it, with `["slots"]`, `["nodes"]`
  and `["gates"]`, at most once a second, and a superseded fetch is aborted (amended by
  spec 2026-09-19 §5.2).
- These stay as they are:
  - the Camera / Ultrasonic / Both toggle and `shownState`
  - the amber outline for `disagree` in Both
  - the chips for bays without a polygon
  - `SlotSheet`, which gains the bay's class and its per-source states. It is 896 px wide with
    two columns since spec 2026-09-19 §5.1.
- The KPI row gains per-class free counts.
- The Zones page (camera calibration in image coordinates) is untouched.

### 4.3 `/board`, layout A

- **Left:** two large counters, "XE MÁY · CÒN TRỐNG n/50" and "Ô TÔ · CÒN TRỐNG
  n/10", from `classes`. A class with no free bay turns red and reads "HẾT CHỖ".
- **Right:** `LotPlan`, read-only, with no codes and no interaction.
- **Honest degradation stays exactly as it is:** stale data desaturates and shows
  "ĐANG CẬP NHẬT · UPDATING", and unknown bays are hatched and never counted free.
- If `/api/public/lot-plan` fails, the board still shows the counters, without the
  plan.

### 4.4 Frontend verification

`tsc --noEmit`, run by hand: CI does not run `tsc` yet (plan 1 follow-ups §6). The
repo has no UI test runner and 2a adds none. Visual verification against real data
is a step in task 8.

---

## 5. The new mock (`platform/sim/mock_publisher.py`, rewritten)

**Topology comes from the single sources; no id is typed.**
- The mock reads nodes through `scripts.gen_nodes.load_nodes()` (from `/nodes.yaml`
  in the image), and bays from `scripts.lot_geometry` (`ZONES`, `slots_for`): code,
  zone, class, sonar node and sensor index.
- The compose `mock` service gains `PYTHONPATH=/app` so those imports resolve.
- **Startup check.** The mock compares its bay codes with `/api/public/lot-plan`. If
  any simulated bay is missing, it logs "the database is not seeded with the current
  lot" and retries, and publishes nothing until every bay exists. Extra slots, such
  as one an operator added (NFR-10), are allowed and simply not simulated.

**Behaviour:**
- **Arrivals and departures happen at bay level, per class.** Rates and dwell times
  are constants chosen for a readable demo: about 60 % steady occupancy, with
  motorbikes arriving several times as often as cars.
- **Camera source:** one `ZoneSlots` per zone, published by that zone's node
  (`zone-m-1` publishes zones 1 and 2). It publishes on change plus a keep-alive, as
  today.
- **Ultrasonic source:** one `SensorReadings` per sonar node.
- **Kept from the old mock:** occasional source disagreement, node dropouts (a zone
  or sonar node goes silent, so its bays go UNKNOWN), and non-vehicle obstacles.
- **Heartbeats** for the 14 simulated nodes (4 gates, 4 zones, 6 sonar), published
  **retained**, as the MQTT contract specifies for real nodes. The broker replays
  retained health to the backend on every restart, which today makes the
  `node_health` insert fail on a duplicate key. That is fixed in ingestion rather
  than in the mock: the insert becomes idempotent (`ON CONFLICT DO NOTHING`), so
  real nodes get the fix too (amended while planning; see §11).
- **No gate or card events (D5).** Everything carries `sim=true`.
- The `simulator` ACL block already permits every topic above.

**The reconnect fix** (follow-ups; the 2026-09-13 outage). `main()` waits on all loop
tasks together with the stop signal. If any task ends, whether by exception or by the
connection dropping, it cancels the rest and reconnects after 5 s. A vehicle
occupies its bay the moment it arrives, so no in-flight journey or reservation can
leak across a reconnect. A broker restart can no longer wedge the mock.

The mock's image is the backend image, and the running one predates `lot_geometry.py`,
so the cutover rebuilds it.

---

## 6. Task 1 in detail: freezing migration 0001

- **Capture.** Build a throwaway database from the 0001-era code (commit `a721d07`)
  and capture its tables with `pg_dump --schema-only`. 0001 executes that DDL from
  a sibling file, `0001_initial_schema.sql`.
- **Freeze the literals too.** The hypertable list and the retention days that 0001
  reads from `app.models` today become literals in 0001, because they are 0001-era
  facts.
- **Unchanged:** the extension, hypertables, composite indexes, retention policies
  and the "Default hourly" seed row.
- **0002's inspector guards stay.** Databases created by the old 0001 already hold
  0002's columns and still need them. On a fresh database the guards now take their
  DDL path, which is the path plan 1 could only test through a schema clone.

**Proof, live, on throwaway databases** on the compose network, as in plan 1. Task
1 runs before `0003` exists, so it compares the two chains up to `0002`:
1. A fresh database through the new chain (frozen 0001, then 0002) has the same
   `pg_dump --schema-only` as a fresh database through the old chain (old 0001,
   then 0002).
2. A database built by `a721d07`'s own migration and seed upgrades cleanly to head.
3. The model-drift test passes.

Task 2 repeats checks 1 and 2 with `0003` in the chain, so the table it adds is
proven on both the fresh and the upgrade path.

---

## 7. Task 8: cutover and acceptance

**Procedure**, in this order. Every compose command uses
`-f D:/SmartParkingLot/platform/docker-compose.yml`, and the broker is never
recreated. Until 2a is merged, a second compose file, kept outside the repo, points
the backend, frontend and mock builds and the mock's `sim` mount at the 2a worktree.
The live stack then runs 2a's code while `.env` stays in the main checkout:

1. Back up the dev database (`pg_dump -Fc`) to `D:\SmartParkingLot-backups\`.
2. Stop the old mock (`--profile sim stop mock`). Otherwise its heartbeats for the
   retired node ids auto-register those nodes again in the reset database
   (amended while planning; see §11).
3. Clear the four stale retained health topics of the retired nodes (`gate-in-01`,
   `gate-out-01`, `zone-a-node`, `sonar-a`) by publishing empty retained messages as
   `backend` from inside the broker container.
4. `up -d --no-deps --build backend`. The entrypoint applies `0003`.
5. `exec backend python -m scripts.seed --reset --days 30`.
6. `up -d --no-deps --build frontend`.
7. `--profile sim up -d --no-deps --build --force-recreate mock`, **last**.

**2a is accepted when:**
- `/admin` draws all 60 bays with plazas, roads and the four gates. Hover shows the
  code, a click opens the drawer, and Both outlines disagreements.
- `/board` shows "xe máy n/50" and "ô tô n/10" beside the plan.
- A bay change is reported by both sources within 30 s.
- When a node drops out, exactly its bays lose that node's source (UNKNOWN in that
  source's view) within 30 s. Their shown state falls back to the other source while
  it is fresh (doc 01 §7); a bay with no fresh source is UNKNOWN and never counted
  free.
- **After a broker restart, the mock reconnects by itself** and slot events resume.
- The backend and `sp_schemas` suites pass, and so do the five contract gates
  (JSON Schemas, C# DTOs, `gen_nodes --check`, `api.d.ts`, `tsc --noEmit`).
- The freeze proofs in §6 hold.
- The backend no longer logs `node_health` duplicate-key errors at startup.

---

## 8. Testing summary

| Area | Test |
|---|---|
| Geometry | The gate and feature assertions of §3.1 |
| Seed | `slots_to_retire`: retires exactly A1–B5, keeps operator-added codes, and an empty input yields an empty result |
| Availability | Per-class counts; UNKNOWN never free; zones carry label and class |
| Lot-map API | Payload shape, and bounds cover every drawn element (pure functions over model objects, as the repo's tests do today) |
| Public minimisation | Extended to `/api/public/lot-plan` |
| Migration | The drift test covers `lot_features`; the §6 proofs run live |
| Mock | Topology and the task supervisor as pure tests; live in task 8, including a broker restart |
| Heartbeat ingestion | A replayed retained heartbeat compiles to `ON CONFLICT DO NOTHING` |
| Frontend | `tsc --noEmit`, plus screenshots in task 8 |

---

## 9. Risks

| Risk | Mitigation |
|---|---|
| The frozen 0001 differs subtly from what `create_all` produced | A schema diff against the old chain, not inspection (§6) |
| Cutover disrupts the live demo | Fixed order, a backup first, the broker never recreated, and the mock last |
| Parallel sessions keep merging into `main` | 2a works on its own feature branch, in its own worktree, and integrates at the end. The cutover builds from that worktree (§7) |
| A new public endpoint leaks data | The minimisation test covers it |

---

## 10. Amendments made with this document

- Parent spec §9: `LotLayout` is now **generated from** `lot_geometry.py`, not "the
  single source of every position" (D2).
- Follow-ups doc §4: records D2.

---

## 11. Amendments made while planning (2026-09-15)

Reading the code for the implementation plan
(`docs/superpowers/plans/2026-09-15-lot-map-2a.md`) turned up these corrections.
The sections above already carry them.

- **§3.1, §3.2.** `GateSpec` carries the lane's x extent and a display label.
  `map_xy` is derived as the lane's centre on z = 29, and the seed also writes the
  label into the gate's `config` as `map_label`.
- **§3.3.** `slots_to_retire(existing_codes, declared_codes)` also takes the
  declared codes, so a code `lot_geometry` declares is never retired.
- **§3.4.** `BoardZone` is an MQTT model inside `BoardDisplay`, which forbids unknown
  fields. The public payload therefore uses API-only `AvailabilityZone` and
  `AvailabilityClass` models, and `refresh()` publishes a projection of the snapshot
  onto `BoardDisplay`, which keeps its shape.
- **§5.** Heartbeats stay retained, as the MQTT contract specifies for real nodes.
  The duplicate-key errors are fixed in ingestion instead
  (`ON CONFLICT DO NOTHING`).
- **§5.** The startup check waits until every simulated bay exists, and allows extra
  slots an operator added (NFR-10). An exact match would stop the mock for good
  after one dashboard edit. The new mock has no reservations to reset on reconnect.
- **§6.** The frozen DDL lives beside 0001 in `0001_initial_schema.sql` rather than
  inside the Python file.
- **§7.** The old mock is stopped before the reset. Otherwise its heartbeats would
  auto-register the retired nodes again.
- **§7.** A dropped node takes only its own source to UNKNOWN. The shown state falls
  back to the other source while that one is fresh (doc 01 §7,
  `slot_state.recompute_canonical`), so the acceptance check reads the per-source
  state.
- **§7, §9.** 2a runs in its own worktree, so the cutover builds the backend,
  frontend and mock from it through a second compose file, and acceptance runs on
  the live stack before the merge.

---

## 12. Amendments made during execution (2026-09-17)

The task reviews, the live cutover and the final whole-branch review turned up
these corrections. The sections above keep their approved text; where they
differ, this section wins. The follow-ups these reviews left open are in
`docs/superpowers/plans/2026-09-15-lot-map-2a-followups.md`.

- **§5.** A replayed heartbeat whose `(ts, node_id)` row already exists changes
  nothing. `ON CONFLICT DO NOTHING` on its own only avoided the duplicate-key
  error: `record_health` still marked the node online. A stale retained
  `online: true`, replayed after the offline sweep, then brought the node back,
  and the next sweep raised a fresh CRITICAL alert, up to 14 per backend restart
  while the mock was stopped. The insert now runs first, with `RETURNING`. When no
  row comes back, `record_health` returns before it registers or touches the node
  (task 7 review).
- **§5.** A dropout's offline message stays the bare LWT payload,
  `NodeHealth(online=False)`, without `sim=true`. It is what the broker publishes
  for a real node's last will, `node_health` has no `sim` column, and
  `record_health` never reads the flag. "Everything carries `sim=true`" means
  every heartbeat and observation.
- **§7.** The cutover's compose override also sets `PYTHONPATH: /app` on the
  `mock` service. Under the override the mock's service definition comes from the
  main checkout's compose file, which does not have §5's `PYTHONPATH=/app`. The
  new mock then failed with `ModuleNotFoundError: No module named 'scripts'`.
  Compose merges `environment` by key, so the base file's MQTT settings stay.
- **§4.3.** The final review measured layout A against FR-9.2 and doc 06 §8:
  counts of 184 px (17 % of the height) against a Must of 30 % and 320 px digits,
  plan labels of 21–25 px, and a two-digit count that overflowed into the plan on
  a portrait screen. The user chose to enlarge the board, not waive the rule:
  - Each class's count is `30vmin`, 324 px at both 1920×1080 and 1080×1920. No
    text is below 32 px.
  - On a portrait screen the counters stack above the plan, each with its count
    beside its labels.
  - The class labels are bilingual again: "XE MÁY · CÒN TRỐNG" over "MOTORBIKES ·
    AVAILABLE".
  - A full class turns its own counter red and reads HẾT CHỖ / FULL. When every
    class is full on fresh data, the whole screen turns red.
  - A class missing from the payload reads "—", never a green 0.
  - `LotPlan` gains `labelScale`: 1 on `/admin`, which renders unchanged, and 2.4
    on the board. Scaled labels are set on two lines, and in each plaza one gate's
    label is raised a line so the pair does not read as one phrase.
  - FR-9.2 now reads "each class's free count ≥ 320 px digits at kiosk
    resolutions", since two counts cannot each take 30 % of a portrait screen.
    Doc 06 §8.1 and §8.2 describe layout A.
- **§3.4, §3.5.** A slot added from the dashboard takes its zone's `accepts` when
  the zone declares one (`slots.new_slot_fields`). Before, every such slot counted
  as a car, so adding M1-11 made the board read "Ô TÔ … n/11". `SlotCreate` and
  `SlotPatch` still have no `accepts`; a settable class waits for plan 2b.
- **§3.5.** A gate is also left off the plan when it has neither a `map_label`
  nor a node label, because a label never falls back to the node id (FR-9.7). The
  same goes for a gate whose `nodes.config` does not validate, such as
  `"direction": "in"`. That gate is logged as a warning, and the plan no longer
  returns 500.
