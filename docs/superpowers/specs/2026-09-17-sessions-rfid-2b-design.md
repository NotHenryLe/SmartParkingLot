# Plan 2b: sessions and RFID for both vehicle classes (design)

**Date:** 2026-09-17
**Parent spec:** `docs/superpowers/specs/2026-09-09-motorbike-lot-design.md`. It remains the
authority for everything it already decides, in particular the fee model (§5) and RFID and
the session flow (§6). §12 below amends §6's exit rule.
**Builds on:**
- plan 1, `docs/superpowers/plans/2026-09-10-motorbike-lot-foundation.md`
- plan 2a, `docs/superpowers/specs/2026-09-15-lot-map-2a-design.md`, merged to `main` at `69643e2`
- their follow-ups docs
**Status:** design approved in brainstorming on 2026-09-17; implementation plan not yet written
**Amended by:** `docs/superpowers/specs/2026-09-18-mock-restart-sim-sessions-design.md` (§3.5, §6.4); `docs/superpowers/specs/2026-10-04-docs-amendments-2c5-design.md` (§3.2, §4.4)

---

## 1. Goal, and why plan 2b is split again

The 2a spec left sessions and RFID for both classes to 2b. Its out-of-scope list holds
eight pieces of very different size, so 2b is split at what makes sessions work end
to end:

- **2b (this document):** every session carries the class of the lane it entered, and the
  class tariff applies. Registered tags identify and verify vehicles. Operators manage cards
  and per-class fee policies in `/admin`. The mock drives real gate and card traffic, and the
  seed fills 30 days of motorbike history with real fees.
- **2c (later), housekeeping:** see §11.

### Decisions taken in brainstorming

| # | Decision | Rejected alternatives |
|---|---|---|
| B1 | Split 2b into **2b** (sessions and fees end to end) and **2c** (housekeeping) | One plan for all eight pieces; a backend-first split |
| B2 | Registered tags pay **the same tariff as guest cards**. The fee depends only on vehicle class and time; the tag only identifies and verifies | Free per visit (a pass); a separate registered tariff |
| B3 | A new **`/admin/cards` page** issues cards and registers tags to vehicles | Inside the Vehicles page; API only |
| B4 | At exit, the plate is compared with **the entry plate**. Only when no entry plate was read and the card is a registered tag is it compared with **the tag's registered plate** instead. This amends parent spec §6 (§12) | The registered plate always (§6 as written); the entry plate only |
| B5 | Revenue: **"revenue today" per class** on the overview KPI row, plus a class column and filter on Sessions | A revenue chart by day and class; no revenue view |
| B6 | A session's class comes **from the gate lane**, `nodes.config.accepts`. A `GateEvent.vehicle_class` that disagrees is flagged and never trusted | Trust the node's `vehicle_class`; derive the class from the recognised vehicle type |
| B7 | The mock simulates **time-driven journeys** (gate → bay → gate) in one tick loop | Gate traffic independent of bay occupancy; one asyncio task per vehicle |

---

## 2. Task order

Each task gets its own implementer and task review.

| # | Task | Why this position |
|---|---|---|
| 1 | Contracts (`AlertKind`, the API models), migration `0004`, and the fee policy API with draft quotes | Everything downstream reads these models |
| 2 | Session engine: class from the lane, per-class capacity, registered tag rules, and the sweep for simulated sessions left open | The core behaviour; needs Task 1's alert kind and models |
| 3 | Cards and vehicles API | Needs Task 2's integrity rules |
| 4 | Sessions API (class, card kind, filter, CSV) and the KPI row (revenue today, local day) | Needs sessions to carry a class (Task 2) |
| 5 | The Cards page | Needs Task 3 |
| 6 | Fee settings, Sessions and Review, and the overview KPI | Needs Tasks 1 and 4 |
| 7 | The demo fleet and motorbike sessions in the seed | Needs Tasks 1–3 |
| 8 | Mock journeys | Needs the shared fleet (Task 7) and the engine (Task 2) |
| 9 | Cutover and acceptance | Live stack; needs all of the above |

---

## 3. Sessions

### 3.1 Vehicle class from the lane (B6)

- **Source.** On every entry, whether a `GateEvent` or a card tap with no capture, the engine
  reads the gate node's `nodes.config.accepts` and writes it to `sessions.vehicle_class`. The
  2a seed already writes `accepts` from `lot_geometry.GATES`. A `CardEvent` carries no class,
  so the lane is also the only source when the plate camera is down.
- **Disagreement.** If a `GateEvent.vehicle_class` differs from the lane, the session keeps
  the lane's class and gets `needs_review = true`.
- **Misconfigured gate.** A gate node with no valid `accepts` gives `vehicle_class = null` and
  `needs_review = true`. The fee then comes from the class-less default policy.
- **Vehicle registry.** A vehicle whose class is empty takes the lane's class. A registration
  (§4.2) sets the class explicitly.
- **Billing.** `finalise` already calls `get_active_policy(session, ps.vehicle_class)`. From
  2b, motorbikes are charged on the four tiers of parent spec §5.1, and cars 0 (§5.2).
- **No fallback to another class's policy.**
  - Today `get_active_policy` has a last resort. With neither an active policy for the class
    nor a class-less default, it returns any active policy.
  - So once an admin switches the car policy off, cars would be charged the motorbike tariff.
  - 2b removes that last resort. Such a session closes with `fee` null, which already means
    "could not be computed", as opposed to 0, "free by policy".
  - The seed's synchronous mirror, `active_policy_for`, changes with it.

### 3.2 Capacity per class

Both entry paths already receive a free-bay count from the ingestor, which reads the lot-wide
`free` from the cached availability snapshot:
- At capture, `_create_pending` marks the new pending session abandoned when the count is 0.
- At the card tap, `_bind_entry` refuses the entry (`LOT_FULL`) and sends no command.

In 2b the count is **the free bays of the lane's class**, from the same snapshot's `classes`
(2a):
- **Fallback.** The lot-wide count is used only when the lane has no class, or the snapshot
  has no entry for it.
- **UNKNOWN** bays are still never counted free.

*Amended 2026-10-04 (plan 2c-5): a class the availability snapshot does not list counts as 0 free, so its lanes close (spec 2026-09-26 §3.1, D3).*

### 3.3 Registered tags

A registered tag is a card with `kind = registered` and a `vehicle_id` (both columns exist
since plan 1).

**Entry.**
- **Where the check runs.** In `_bind_entry`, after the pending session is resolved.
- **Mismatch.** If the card is a registered tag and the entry plate was read but does not
  match the tag vehicle's plate (`plates_match`), the session gets `mismatch_flag = true` and
  `needs_review = true`. A WARNING alert of the new kind `tag_vehicle_mismatch` is raised.
  **The barrier still opens.** A model's confidence never gates a physical barrier (FR-1.5,
  parent spec §6).
- **Unread plate.** The session opens with no plate, as it does today.

**Exit (B4).** In `_close_exit`, the plate to compare against is chosen as follows:

| Entry plate | Card | Compare the exit plate with |
|---|---|---|
| Read | Any | The entry plate (as today) |
| Not read | Registered tag | The tag vehicle's plate |
| Not read | Guest | Nothing, so the barrier opens (as today) |

- **Mismatch** (the exit plate is read, the comparison plate exists, and they don't match):
  **barrier held**, a CRITICAL `plate_mismatch` alert, and `mismatch_flag` and `needs_review`.
  That is exactly today's flow.
- **Unread exit plate:** not a mismatch, as today (FR-4.5).

**Held exits** work as they do today:
- **Release.** The operator lets the vehicle out with "Open" on the Gates card. That sends an
  `OPEN` with no session id, and closes nothing.
- **Closing.** The operator then force-closes the session from Review.
- **Unattended demo.** §3.5 closes simulated sessions that nobody attends to.

**Unchanged, for both card kinds:**
- anti-passback (FR-2.2)
- blocked cards are rejected
- an unknown UID tapped at entry auto-creates a **guest** card; registered tags are created
  only through the admin API (§4.2)

**Integrity.**
- A registered tag belongs to exactly one vehicle, enforced by a CHECK constraint (§4.7).
- A vehicle has at most one registered tag (a partial unique index, §4.7).
- A tag cannot be rebound or unregistered while it is inside an open session (409, §4.2).
  So the exit check never compares against a vehicle bound after the entry.

### 3.4 Admin events

`session_pending`, `session_open` and `session_closed` gain `vehicle_class` and `card_kind`.
`card_kind` is null before a card is bound.

### 3.5 Simulated sessions left open

**How a simulated session outlives its vehicle.**
- An operator released a held exit from the Gates card, which closes nothing.
- The mock gave up on a hold (§6.2).
- The mock process restarted with its startup reset turned off or failing (§6.4).

**Why that matters.** Unattended, held exits alone leave about 80 open sessions a day
(§6.3's mix). Within 25 hours, `sweep_cards_not_returned` then **blocks** each of those cards,
so fleet tags stop working one by one.

**The new sweep.**
- **What it closes.** Every OPEN session with `sim = true` whose `entry_ts` is older than the
  setting `sim_open_session_max_h`, default **2**. The mock's longest journey takes under
  30 minutes, holds included.
- **How.** The same way an operator's force-close does: status `force_closed`, card released.
  It charges **no fee**: `fee` stays null, because nobody knows when the vehicle left.
- **When.** In the scheduler's hourly slow loop, **before** `sweep_cards_not_returned`. So a
  simulated card is released, never blocked.
- **Scope.** A session with `sim = false` is never touched, and the seed's sessions all have
  `sim = false`.
- **Noise.** It raises no alert and only logs a count.

---

## 4. Contracts, API and database

### 4.1 `sp_schemas`

- `AlertKind` gains `TAG_VEHICLE_MISMATCH = "tag_vehicle_mismatch"`.
- **No MQTT payload changes in 2b.** The per-class `BoardDisplay` is 2c. The JSON Schemas and
  the C# DTOs must not change; only `api.d.ts` is regenerated.

### 4.2 Cards (`/api/v1/cards`)

- **`CardOut`** gains `kind: CardKind` and `vehicle: CardVehicle | None`, a registered tag's
  vehicle summary: `id`, `plate_text`, `vehicle_class`, `owner_name`, `owner_ref`.
- **`POST /cards`** issues a guest card. When the body carries
  `registration: {plate, vehicle_class, owner_name?, owner_ref?}`, it issues a registered tag
  instead:
  - The vehicle is found by normalised plate (`normalise_plate`), or created.
  - The vehicle's class and owner fields are set from the registration.
  - A plate that `is_valid_plate` rejects is a 422.
- **`PUT /cards/{uid}/registration`** takes the same `registration` body. It binds or rebinds
  a tag to a vehicle, turning a guest card into a registered tag.
- **`DELETE /cards/{uid}/registration`** turns a registered tag back into a guest card. It
  clears the vehicle's owner fields, since the owner belongs to the registration, and the
  vehicle keeps its class.
- **Refusals.**
  - A registration, by `POST` or `PUT`, is **409** when the vehicle already has another
    registered tag.
  - `PUT` and `DELETE` are **409** while the card is inside an open session.
- **`GET /cards`** already filters by `status`. It gains `kind` and `q` (a UID, plate or owner
  substring).
- **Writes** require the operator role and are recorded in the audit log, as today.

### 4.3 Vehicles

`VehicleOut` gains `vehicle_class`, `owner_name`, `owner_ref` and `registered_card_uid`. Owner
data belongs to the authenticated admin API only. §9 extends the public-minimisation test so
it can never reach a public model (FR-9.7).

### 4.4 Sessions

- `SessionOut` gains `vehicle_class` and `card_kind`. `card_kind` is read from the session's
  card, and is null without one.
- `SessionOut` also gains `registered_plate`: a registered tag's plate, read when the session
  is loaded. The detail drawer (§5.3) shows it. A tag cannot be rebound while its session is
  open (§3.3), so for a held exit it is the plate the exit was checked against.
- `GET /api/v1/sessions` gains a `vehicle_class` filter, and `sessions.csv` gains a
  `vehicle_class` column.

*Amended 2026-10-04 (plan 2c-5): a session stores its card's kind and the registered tag's plate at entry, rather than reading the card when a request comes in. `SessionOut.registered_plate` became `tag_plate`, and `tag_mismatch` was added (spec 2026-10-01 §5).*

### 4.5 Fee policies and quotes (`/api/v1/settings/...`)

Plan 1 already built two things this section relies on:
- **Quotes.** `GET /settings/fee_quote` quotes the active policy by `vehicle_class`,
  `entry_ts` and `exit_ts`, which must be timezone-aware (a naive time is a 422).
- **Single active policy.** Saving an active policy switches off the other active policy of
  the same class (`_deactivate_same_class_policies`).

**`FeePolicyIn`** gains `vehicle_class`, `mode` and every flat-tariff field:
- `flat_fee`
- `night_flat_fee`, `night_from`, `night_basis`
- `curfew_at`, `overtime_block_minutes`, `overtime_block_fee`
- `overnight_fee`

It is validated by mode:
- **FLAT** requires `flat_fee`.
- `night_flat_fee` requires `night_from`.
- `overtime_block_fee > 0` requires `curfew_at`.
- A policy with a curfew must also set `overnight_fee`, which keeps the schedule bounded
  (parent spec §5.1).
- **BLOCK** keeps today's rules.

Writes stay admin-only. A PATCH merges the fields it sends onto the saved policy, and the
merged policy is validated as a whole. So a client that sends only the block fields cannot
turn a flat policy back into a block one.

**One active policy per class.**
- Choosing a class is new. So a PATCH that moves an active policy to another class switches
  off the active policy of the class it moves to.
- The audit entry of a create or patch lists the policies it switched off.
- Migration `0004` backs the rule with a unique index (§4.7).

**Monotonic guard.**
- Saving a FLAT policy with an `overnight_fee` returns **422** unless the overnight fee is
  greater than the policy's same-day maximum.
- The same-day maximum is the largest `compute_fee` over every entry minute of a day, with
  exit at 23:59:59 lot time.
- Otherwise leaving a bike overnight would cost less than collecting it late, and the
  pricing would work against its own curfew (parent spec §5.1).

**Draft quotes.**
- `POST /settings/fee_quote` takes `{policy: FeePolicyIn, entry_ts, exit_ts}` and quotes an
  **unsaved draft**, so the editor can preview a change before saving it.
- It persists nothing.
- It returns the GET's `FeeQuote`. `policy_id` becomes optional in that model, null for a
  draft.

### 4.6 The KPI row (`GET /api/v1/stats/summary`)

**`revenue_today: {motorbike: int, car: int}`** is new:
- **Which sessions:** those with status `closed` or `force_closed`, a non-null fee, and an
  `exit_ts` on today's local date in `LOT_TZ` (Asia/Ho_Chi_Minh).
- **Totals:** their fees, summed per class. A class with no such sessions reports 0.
- **Simulated sessions count,** as they already do in `vehicles_inside` and `entries_today`.

**`entries_today`** moves to the same local day. Today it counts from UTC midnight, which is
07:00 in Ho Chi Minh City. The two numbers beside each other would otherwise disagree about
what "today" means.

### 4.7 Database: migration `0004`

No new columns. Plan 1's migration `0002` added `cards.kind`, `cards.vehicle_id`, the vehicle
class and owner fields, `sessions.vehicle_class` and every fee policy field. `0004` adds:
- a CHECK constraint on `cards`: `kind <> 'registered' OR vehicle_id IS NOT NULL`
- a partial unique index on `cards (vehicle_id) WHERE kind = 'registered'`
- a partial unique index on `fee_policy (COALESCE(vehicle_class, '')) WHERE is_active`

**Existing data.**
- **Cards.** Nothing could create a registered tag before 2b, so the card rules apply cleanly.
- **Fee policies.** The API has kept one active policy per class since plan 1, but older rows
  may not.
  - Before creating the index, the migration switches off every active policy except the
    lowest-id one of each class.
  - That is the one `get_active_policy` already picks, so no charge changes.
- **Downgrade.** It drops the constraint and the indexes, and leaves the flags as they are.

It is an ordinary migration, with no inspector guards.

---

## 5. `/admin` UI

### 5.1 Cards page (`/admin/cards`, B3)

- **Table:** UID, kind (guest or registered), status, open session (linked), bound vehicle
  (plate, class, owner name, owner ref), issue date, and block reason.
- **Filters:** kind, status, and a search box for UID, plate or owner.
- **Actions** (operator and above; viewers only look):
  - **Issue card:** a UID and an optional label. "Registered tag" reveals plate, vehicle class,
    owner name and owner ref, such as a student ID.
  - **Per card:** register or change vehicle, unregister (back to guest), block or unblock,
    mark lost.
  - **Refusals:** an API refusal (409 inside the lot, 422 invalid plate) is shown in plain words.
- **Alert links:** the overview's "card not returned" and "card blocked" alerts link to the
  card.

### 5.2 Settings → Fees

- **Tabs:** one per class (Motorbike, Car, Default). Each shows the active policy and the
  class's other policies.
- **Form by mode:**
  - **FLAT:** base fee; night fee, night start and basis (entry, exit or overlap); curfew with
    its overtime block; and overnight fee.
  - **BLOCK:** today's fields.
- **Preview:**
  - entry and exit pickers, the same day or different days
  - the fee and its breakdown, computed on the unsaved draft (`POST fee_quote`)
  - one-click examples from parent spec §5.1's table: 08:00→18:01, 08:00→21:01, 20:00→23:30
    and overnight
- **Saving** (admins only, as today; everyone can preview):
  - A 422 appears under the offending field.
  - Activation says which active policy of the same class will be switched off.

### 5.3 Sessions and Review

- **Columns:** both pages gain vehicle class and card kind. Sessions also gains a vehicle
  class filter.
- **Detail drawer:** shows the class, the card kind and, for a registered tag, the tag's
  registered plate beside the entry and exit plates. An operator can see at a glance why a
  barrier was held.

### 5.4 Overview

- **KPI row:** gains "Revenue today", split into motorbike and car, formatted in ₫.
- **Activity ticker:** shows vehicle class and card kind.

### 5.5 Verification

- `tsc --noEmit`.
- The pages are checked visually at the cutover (§8). The user logs in; agents never do.

---

## 6. The mock's gate journeys (B7)

### 6.1 Model

- **Journeys.** 2a's `traffic_loop` is replaced by journeys. A journey is one record per
  vehicle: class, plate, vehicle type and colour, card, bay, session id, phase, and the loop
  time its next phase is due.
- **One loop.** A single 1 s tick loop advances every journey. There are no per-vehicle
  tasks, and journeys live on the `Topology`, not on the MQTT connection. So a broker
  reconnect loses nothing, which is the lesson of the 2a outage.
- **Occupancy.** Only journeys change `Bay.occupied`, so open sessions, occupied bays and
  "vehicles inside" agree.
- **Start state.** The lot starts **empty** and fills within minutes. 2a's random initial
  occupancy (`occupy_initially`), which had no sessions behind it, is removed.

### 6.2 Phases

1. **Arrive** at the entry lane of the vehicle's class, at 2a's per-class arrival rates.
   - The journey reserves a free bay of its class. When every bay is taken or reserved, the
     arrival is skipped, as in 2a.
   - Each lane is a queue, with one vehicle at the barrier at a time.
   - The mock publishes a `GateEvent`: entry, plate, the lane's `vehicle_class`, type and colour.
     The type is consistent with the class, which the contract's validator requires.
2. **Tap a card** after 3–8 s: a guest card from the mock's pool, or the vehicle's registered
   tag.
3. **Wait for `OPEN`** on `spl/v1/gate/<gate>/cmd`.
   - The simulator's ACL already allows reading it (`topic read spl/v1/gate/+/cmd`), so the
     mock subscribes.
   - **Admitted.** An `OPEN` at the lane admits the vehicle at its barrier. The mock records
     the command's `session_id` as the journey's session.
   - **Lane throughput.** The vehicle passes 2 s later, and the lane takes its next vehicle.
   - **Barrier status.** The mock publishes a retained `GateStatus` with the barrier open. It
     publishes it closed after the command's `auto_close_s`, and a later `OPEN` restarts that
     timer.
   - **Refused.** With no `OPEN` within **10 s**, the vehicle turns away, its bay reservation
     is released, and the journey ends. A refusal (lot full, blocked card, card already
     inside) sends no command, so this is how the mock sees one.
4. **Drive** 20–25 s and park in the reserved bay.
5. **Dwell** for 2a's per-class dwell, then leave the bay and drive 15–25 s to the exit lane
   of the vehicle's class.
6. **Exit.** A `GateEvent`, then a `CardEvent` 2–5 s later, then wait at the barrier:
   - An `OPEN` carrying the journey's session id means the session closed. The vehicle
     leaves, and its card is free again.
   - An `OPEN` with no session id is an operator's manual open, the release of a held exit.
     The vehicle leaves, but its session is still open.
   - A held vehicle blocks its lane, as a real held barrier does. After **3 minutes** with no
     `OPEN` it leaves anyway and the mock logs a warning, so an unattended demo never jams.

At connect, the mock publishes a retained `GateStatus` (online, barrier closed) for each of
the four gates.

### 6.3 Supporting pieces

- **Shared registered fleet** (`platform/backend/scripts/demo_fleet.py`). It is deterministic,
  generated from a fixed seed, and holds 40 motorbikes and 5 cars, each with:
  - a tag UID
  - a valid Vietnamese plate for its class
  - a vehicle type and colour
  - a fake owner name and student ID

  The seed writes it (§7). The mock runs from the backend image with `PYTHONPATH=/app`, so it
  imports the same module. Only the mock's own `sim/` directory is mounted, so a fleet change
  reaches the mock when its image is rebuilt.
- **Guest cards.**
  - The mock owns UIDs `SIMG0001`–`SIMG0300`.
  - It uses the lowest-numbered one that is neither in a journey nor resting.
  - The backend auto-creates each as a guest card at its first entry.
- **Resting cards.** A card that may still be inside an open session rests for **3 hours**.
  That is longer than §3.5's threshold plus its hourly tick. The rule covers:
  - a card refused at entry (no `OPEN` within 10 s)
  - a card whose vehicle left a held exit on a manual open or on the 3 minute timeout

  A fleet vehicle is not chosen for trips while its tag rests.
- **Demo mix** (tunable constants):
  - about 30 % of trips use a fleet vehicle with its registered tag
  - 5 % of entries have a failed plate read (needs review, barrier opens)
  - about 5 % of fleet trips arrive on a different vehicle with the tag, which is flagged at
    entry and passes at exit per B4
  - about 1 exit in 100 presents a different plate (barrier held). 2a's rates give about
    340 exits an hour, so that is one hold every 15–20 minutes.
- **Unchanged from 2a:** heartbeats, the zone and sonar loops, dropouts, obstacles, the startup
  seed check (`wait_until_seeded`), and the reconnect supervisor.

### 6.4 Known limit

Journeys live in memory. A broker reconnect keeps them. A **restart of the mock process**
begins with an empty lot, but first it asks the backend to retire the previous run's sessions
(`docs/superpowers/specs/2026-09-18-mock-restart-sim-sessions-design.md`). Their cards are then
not refused, and "vehicles inside" stops counting them. Only when that reset is off or fails:
- the previous run's open sessions stay open until §3.5's sweep closes them, within about
  3 hours
- until then, each of their cards is refused at most once and then rests
- meanwhile, "vehicles inside" still counts them

The cutover's `seed --reset` starts clean.

### 6.5 Tests

Pure functions, with no broker or database:
- the journey state machine, phase by phase
- bay reservation, and releasing it on a turn-away
- the per-lane queue
- matching `OPEN` commands by lane, by session id, and a manual open with no session id
- the 10 s turn-away and the 3 min hold timeout
- the guest card pool and resting cards
- the fleet being identical wherever it is generated

---

## 7. Seed (`platform/backend/scripts/seed.py`)

- **Registered fleet.** Insert the 45 vehicles of `demo_fleet`, with class and owner fields, and
  their registered tags: `kind = registered`, bound `vehicle_id`, status `available`.
- **Guest card pool.** 20 cards, as today.
- **Fee policies.** `seed_fee_policies` also switches off any other active policy of the class
  it activates, so a seed run without `--reset` never breaks migration `0004`'s index.
- **Synthetic motorbike sessions**, for every day in `--days`:
  - **Arrivals** follow a university pattern: a morning peak, midday traffic and an afternoon
    peak.
  - **Tiers.** A small share stays past 18:00 (the night rate). A few stay past 21:00
    (overtime). Very rarely, one stays overnight (50,000 ₫).
  - **Cards.** About 30 % come from the fleet with their tags. The rest use random motorbike
    plates and guest cards.
  - **Lanes.** Entry is `gate-moto-in` and exit `gate-moto-out`, so the class follows the lane.
  - **Fees.** `compute_fee` under the active motorbike policy, through `active_policy_for`.
- **Bay history.** It comes from those sessions' parking intervals, through the existing slot
  event generator, so the occupancy charts and the sessions agree.
- **End state.** Every synthetic session, cars included, is **closed** when the seed finishes.
  Today's seed leaves the stays that run past "now" open. Closing them matches the mock
  starting on an empty lot (§6.1).
- **Runtime budget.**
  - `seed --reset --days 30` must finish in **≤ 5 minutes** on the development machine.
  - Today the seed generates slot history for the ten car bays only. Fifty motorbike bays with
    several times the traffic multiply its slot events and sensor readings.
  - The plan measures the runtime on the throwaway harness database before the cutover.
  - If it is over budget, motorbike slot events are generated for the last 7 days only, while
    the motorbike sessions still span every day.

---

## 8. Cutover and acceptance

**Procedure** (the last task, on the live stack, same pattern as 2a Task 8).

The user is asked first, because it resets the dev database.

1. Back up `spl` (`pg_dump -Fc`) to `D:\SmartParkingLot-backups\`.
2. Stop the mock.
3. Rebuild the backend from the 2b worktree, which applies migration `0004`.
4. Run `seed --reset --days 30`.
5. Rebuild the frontend.
6. Rebuild and start the mock, **last**.

Notes:
- The builds point at the worktree through a second compose file kept outside git, as 2a's
  `compose.2a.yml` was. `main`'s base compose file already gives the mock `PYTHONPATH`.
- Every command is written in the literal forms the worktree guard accepts (memory:
  `worktree-isolation-guard`).
- No retained topics need clearing.

**After the merge:** rebuild the backend, frontend and mock from `main` with only the base
compose file. Then remove the worktree and the harness. The mock's restart then begins with
an empty lot, which §6.4 covers.

**2b is accepted when:**
- **Sessions.** Within about 10 minutes of the mock starting (cars stay 4–14 minutes):
  - all four lanes open and close sessions carrying the correct class
  - closed motorbike sessions carry parent spec §5.1's tariff for their times, for example
    2,000 ₫ by day and 3,000 ₫ once the stay overlaps 18:00
  - car sessions carry 0
- **Tag on a different vehicle.** A fleet tag arriving on a different vehicle raises
  `tag_vehicle_mismatch`, and the barrier still opens.
- **Exit mismatch.**
  - An exit plate mismatch holds the barrier with a `plate_mismatch` alert.
  - The hold lasts until the user opens the gate from the Gates card, or the mock's 3 minute
    timeout passes.
  - The session then waits in Review for a force-close.
- **Gates card.** The `/admin` Gates card shows live barrier status for all four gates.
- **The user confirms on `/admin`:**
  - revenue today per class is above zero
  - the Cards page lists the 45 registered tags and the guest cards
  - fee settings work per class, preview included
  - Sessions shows class and card kind
- **Checks.**
  - The backend logs show no ingest errors.
  - The seed finishes within its budget.
  - The contract CI gates pass:
    - the JSON Schemas and C# DTOs are unchanged
    - `gen_nodes --check`
    - `api.d.ts` matches the OpenAPI
    - the `sp_schemas` and backend test suites
  - `tsc --noEmit` passes.

---

## 9. Testing summary

| Area | Test |
|---|---|
| Class from lane | Normal; the node's class disagrees (flagged); `accepts` missing (null and review); a vehicle without a class takes the lane's |
| Capacity | The free count is chosen per class from the snapshot; lot-wide fallback |
| Tag rules | A truth table. Guest card: plates match, differ or unknown. Tag at entry: matches, differs or unread. Tag at exit: compared with the entry plate; with no entry plate, compared with the registered plate; nothing read, barrier opens |
| Fees | `FeePolicyIn` validation by mode; the monotonic guard's 422; `NightBasis` ENTRY and EXIT (a plan 1 follow-up); draft quotes; a PATCH that changes class switches off that class's active policy; no fallback to another class's policy (fee null) |
| Simulated sessions | The sweep closes only `sim` sessions past the threshold, with no fee, and runs before the card sweep |
| Cards and vehicles | 409 while inside an open session; 409 when a vehicle already has a tag; registration creates or updates the vehicle; 422 on an invalid plate |
| Public minimisation | `owner_name` and `owner_ref` join `FORBIDDEN` |
| KPI row | `revenue_today` and `entries_today` both use the `LOT_TZ` day; revenue sums per class |
| Mock | §6.5 |
| Seed | 45 vehicles and 45 tags; motorbike fees computed; nothing left open; another active policy of a class is switched off |
| Migration | `0004` upgrade and downgrade on the throwaway harness; duplicate active policies reduced to the lowest id; the constraint and indexes exist |
| Contract gates | JSON Schemas and C# DTOs unchanged; `gen_nodes --check`; `api.d.ts` regenerated; `tsc --noEmit` |

---

## 10. Risks

| Risk | Mitigation |
|---|---|
| The seed becomes too slow with fifty more bays of history | A 5 minute budget, measured on the harness first, with a 7-day slot-event fallback (§7) |
| Held exits and mock restarts leave simulated sessions open, and their cards get blocked a day later | The sweep closes them within about 3 hours (§3.5); the mock rests cards that may still be inside (§6.3) |
| A held barrier jams the unattended demo | A 3 minute hold timeout; mismatches are rare (about one exit in 100) |
| Worktree guard friction, as in 2a | Literal command forms in the plan from the start |
| Owner personal data reaches a public surface | Admin API only; `FORBIDDEN` extended |
| A tag rebound mid-session makes the exit check compare against the wrong vehicle | 409 on rebind or unregister while inside |

---

## 11. Out of scope, left for 2c

- **Node retirement:** a flag for retired nodes (`Node` has no `is_active`).
- **LED board payload:** per-class counts in the MQTT `BoardDisplay` for a hardware LED board.
  This changes the MQTT contract, the JSON Schemas and the C# DTOs.
- **Doc amendments:** those listed in parent spec §11, for docs 01, 02, 03, 04 and 07.
- **2a follow-ups:** M5 (stale heartbeats after a reset or retention) and M6 (admin refetch
  coalescing), from `docs/superpowers/plans/2026-09-15-lot-map-2a-followups.md` §2.
- **The `/admin` lot-plan redesign** from the same doc's §3: connected roads, dashed markings,
  zone labels off the roads, a larger slot drawer, and the Task 5 minors.

Also out of scope:
- payment collection (parent spec §12)
- rejecting `lost` cards at entry
- persisting the mock's journeys across a process restart

---

## 12. Amendments made with this document

- **Parent spec §6.** Its exit row said the barrier is held when the plate differs from the
  tag's vehicle. It now follows B4: the exit plate is compared with the entry plate, and with
  the tag's registered plate only when no entry plate was read.
