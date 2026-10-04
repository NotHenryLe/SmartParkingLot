# Plan 2c-4: node lifecycle and the session contract (design)

**Date:** 2026-10-01
**Series:** plan 2c. 2c-3 (session and card rules, and concurrency) merged on 2026-10-01 as
`7517bdb` and is live. After 2c-4 comes 2c-5 (the docs 01–07 amendments).
**Status:** design approved in brainstorming on 2026-10-01. The implementation plan is
`docs/superpowers/plans/2026-10-01-node-lifecycle-and-session-contract-2c4.md`; §15 records the
clarifications made while writing it.
**Amended by:** `docs/superpowers/specs/2026-10-04-docs-amendments-2c5-design.md` (§3.3, §6, §10)

---

## 1. Goal and scope

The backlog map of 2026-09-19 left two groups that share a migration:
- **Group E, the node lifecycle.** A node cannot be retired. A stale retained heartbeat can
  bring a node back online. A node that has never sent a heartbeat counts as offline forever.
  The health handler commits empty transactions.
- **Group F, the session and slot contract.** A session reads its card's kind and its tag's
  plate when a request comes in, so an old session shows the tag's current registration. The
  Review page re-derives "tag on another vehicle" with a strict string compare. A zone added
  from the dashboard is always a car zone, and a slot added from the dashboard cannot be placed
  on the lot plan. `sessions.exit_ts` has no index.

2c-3 handed two of these to 2c-4: storing the compared plate on the session, and the Review
page's badge.

What changes:
- **Migration 0005** (§9): `nodes.retired_at`, three `sessions` columns with a backfill, and
  `ix_sessions_exit_ts`.
- Retiring and restoring a node, and the seed's roster rule (§2).
- The heartbeat rules (§3), and how nodes are shown (§4).
- What a session stores about its card (§5).
- The zone owns the vehicle class (§6), and a dashboard slot can be placed on the plan (§7).
- One locking pass over the new paths (§8).
- **The REST contract:** `NodeOut`, `SessionOut`, `ZoneCreate`, `ZonePatch`, `ZoneOut`,
  `SlotCreate` and `SlotPatch`. `api.d.ts` regenerates and `lib/types.ts` follows.

What does not change:
- **The MQTT contract.** The retain flag is part of the transport, not a payload field. The mock,
  the firmware docs and Unity's generated DTOs are untouched.
- **The ACL and `nodes.yaml`.** Retirement is an inventory state, not access control (§2.2).
- **`mismatch_flag`**, which stays the review flag (§5.2).

### Decisions taken in brainstorming

The scope is all seven backlog items, in one plan with one migration.

| # | Decision |
|---|---|
| E1 | **A retirement flag.** `nodes.retired_at`. A retired node keeps its row and its history. It leaves the Devices list, the offline counts and the offline sweep. A node a zone or an active slot still uses cannot be retired. |
| E2 | **A retired node's heartbeat is recorded and never revives it.** Only an admin's restore brings it back. |
| E3 | **`nodes.yaml` is the roster.** A seed run retires every node it does not list, skips one that is still in use, and never restores a node an operator retired. |
| E4 | **The MQTT retain flag settles stale heartbeats.** A replayed message may take a node offline but never brings one online. No clock assumption. |
| E5 | **"Not seen yet."** A node that has never sent a heartbeat is neither online nor offline. It is not counted as offline. |
| F1 | **A snapshot at entry.** The session stores `card_kind`, `tag_plate` and `tag_mismatch` when its card is read at entry. The engine sets `tag_mismatch` with `plates_match`. Review's badge reads the flag. |
| F2 | **The zone owns the vehicle class.** Zones take a class when they are created. A slot's class is always its zone's. A zone with active slots cannot change class. |
| F3 | **A plan position through the API and a coordinates form.** `SlotCreate` and `SlotPatch` accept `map_polygon`. The Zones page gets four x/z rows and a preview. |

### Sources

| Item | Where it comes from | Section |
|---|---|---|
| Retire nodes | foundation follow-ups §3 | §2 |
| Retired node rows left in place by a re-seed | `seed.seed_lot`'s docstring | §2.3 |
| M5: stale heartbeats can still bring nodes online | 2a follow-ups §2 | §3.1 |
| `_on_node_health` commits unconditionally | 2a follow-ups §4 | §3.3 |
| board-1 counts as offline though it has never been seen | backlog group E; live `nodes` (board-1 has `last_seen` null) | §4 |
| Storing the compared plate on the session | 2b follow-ups §2 | §5 |
| Review's "tag on another vehicle" badge compares plates strictly | 2b follow-ups §3 | §5.3 |
| A settable class for dashboard slots "waits for plan 2b" | spec 2026-09-15 §12 (§3.4, §3.5 entry) | §6 |
| Dashboard slots are listed as "Not on the plan yet" | spec 2026-09-15 §3.5 | §7 |
| Revenue query index on `sessions.exit_ts` | 2b follow-ups §3 | §9.1 |

---

## 2. Retiring a node

### 2.1 The routes

Migration 0005 adds `nodes.retired_at` (`timestamptz`, nullable). `NodeOut` exposes it.

- **`POST /api/v1/nodes/{id}/retire`** (admin):
  - 404 for an unknown node.
  - 409 if it is already retired.
  - **409 if a zone or an active slot uses it.** The message names them, e.g. `Node sonar-m1 is
    used by 10 active slots (M1-01, M1-02, M1-03, …). Point them at another node or deactivate
    them first.`, or `Node zone-m-1 is used by zones 1 and 2.`
  - Otherwise it sets `retired_at = now` and `online = false`. It raises no alert and changes no
    slot, since no active slot uses the node. It writes a `node.retire` audit row and publishes
    one admin `node_health` event (`online: false`), so open dashboards refetch.
  - It answers the `NodeOut`.
- **`POST /api/v1/nodes/{id}/restore`** (admin):
  - 404 for an unknown node, 409 if it is not retired.
  - It clears `retired_at`. The node stays offline until its next live heartbeat (§3).
  - It writes a `node.restore` audit row and publishes the same admin event.
- **`GET /api/v1/nodes`** leaves retired nodes out unless `?include_retired=true` is passed.
  Retired nodes sort last.
- **`POST /api/v1/nodes`** on the id of a retired node answers 409: `Node X exists and is
  retired. Restore it instead.`
- **Zone and slot routes refuse a retired node with 422** (`Node X is retired`):
  - `ZoneCreate` and `ZonePatch` naming it as `node_id`.
  - `SlotCreate` and `SlotPatch` naming it as `sonar_node_id`.
  - A `SlotPatch` that reactivates a slot whose sonar node is retired.

Admin, not operator: retiring a node silences its monitoring.

### 2.2 What retirement does not touch

- **Access.** A retired node keeps its broker credentials while `nodes.yaml` lists it. Revoking
  access means removing it from `nodes.yaml` and regenerating the ACL. Gate, zone and sensor
  traffic from a retired node is processed as before. In practice none arrives that matters,
  because no zone and no active slot can use a retired node.
- **Retained topics.** The broker keeps a retired node's last retained heartbeat. Under §3.1 it
  is harmless. Clearing it would mean the backend publishing an empty retained payload, which
  ingest would then receive and drop as invalid.
- **History.** `node_health` rows, sessions' gate ids and alerts are unchanged.

### 2.3 The seed

`seed_lot` gets a last step, after the zones are rewired and the old slots retired:
- **Every node that `nodes.yaml` does not list and that is not retired is retired**, with a
  printed line: `nodes: retired zone-a-node (not in nodes.yaml)`.
- **One that a zone or an active slot still uses is kept**, with a line naming what uses it.
- **A retired node that `nodes.yaml` lists stays retired**, with a line: `nodes: sonar-m1 left
  retired by an operator`.
- Nodes added through `POST /api/v1/nodes` but missing from `nodes.yaml` count as leftovers.
  They have no broker credentials, so they could never publish.

`--reset` deletes and recreates the nodes, as before. The docstring's note that "Node has no
is_active column" is replaced by the rule above.

---

## 3. Heartbeats

### 3.1 Replayed messages (E4)

Under MQTT 3.1.1, a message the broker delivers because of a new subscription to a retained topic
carries `retain = 1`. A message forwarded live carries `retain = 0`, whatever flag its publisher
set. The backend connects as 3.1.1 (aiomqtt's default).

- **The MQTT loop passes `message.retain`** to the handler: `handle(topic, payload, *, retained:
  bool = False)`. The default keeps every existing caller and test working.
- **A replayed message is never written to history.** It was written when it was live, or
  retention has since dropped it on purpose.
- **A replayed `online: true` changes nothing.** It does not register an unknown id, and it does
  not move `last_seen`. A live node comes back at its next heartbeat.
- **A replayed `online: false` is applied** to a known node that is not retired and is online:
  the node goes offline, its slots go UNKNOWN, and the usual CRITICAL `node_offline` alert is
  raised. This is an LWT the backend missed while it was down. It does not move `last_seen`.
- This closes M5. After `seed --reset` or the 30-day retention, a backend restart no longer
  brings stopped nodes online, and the next sweep no longer raises a CRITICAL alert for each.

### 3.2 Retired nodes (E2)

- A **live** heartbeat from a retired node is written to `node_health`. The node's row is not
  changed: no `online`, no `last_seen`, no firmware or IP.
- The backend logs one warning per node per process: `heartbeat from retired node`.
- `sweep_offline` skips retired nodes.

### 3.3 Ordering, registration and commits

- **`last_seen` only moves forward.** A live heartbeat whose `ts` is older than the node's
  `last_seen` is written to history and changes nothing else.
- **Auto-registration happens only on a live message.**
- **`record_health` returns an outcome**, not a bool: `HealthOutcome.IGNORED` (nothing written),
  `RECORDED` (written, with no change of online state) or `CHANGED` (online state changed).
  `_on_node_health` commits only when the outcome is not `IGNORED`, and refreshes availability
  only on `CHANGED`. This removes the empty commit.

*Amended 2026-10-04 (plan 2c-5): the rule that a heartbeat older than `last_seen` changes nothing covers only a message that carries its own `ts`. An LWT carries none: it is never compared with `last_seen` and never moves it (the final fix wave, `2ed5c8e`).*

---

## 4. Showing nodes

- **Four states**, from one pure helper in `lib/node-status.ts`:
  - `retired`: `retired_at` is set.
  - `not_seen`: `last_seen` is null.
  - `online`.
  - `offline`.
- **Devices** (`app/admin/devices/page.tsx`):
  - "Not seen yet" is a grey badge. Those nodes sort after the offline ones.
  - The summary counts offline and not-seen nodes separately: `1 offline · 1 not seen yet`, or
    `all online`.
  - Retired nodes are hidden behind a `Show retired (n)` toggle, which fetches with
    `include_retired=true`. They show greyed, with `Retired <date>`.
  - Admins see a Retire action on active rows, with a confirm step, and Restore on retired rows.
    A 409 shows its message.
- **Overview** (`app/admin/page.tsx`): the node dots leave out retired nodes, since the list
  already does. A not-seen node's dot is grey, not red.
- **Gates.** `GET /api/v1/gates` leaves out the gate_status rows of retired gates. `lot_plan`
  leaves retired gates off both the admin lot map and the public lot plan.

The live database needs no change: board-1 has `last_seen` null, so it shows as not seen yet.

---

## 5. What a session remembers about its card

### 5.1 The columns and the engine (F1)

Migration 0005 adds to `sessions`:
- `card_kind`: the `CardKind` enum column, nullable.
- `tag_plate`: `String(16)`, nullable, normalised like `plate_in`.
- `tag_mismatch`: boolean, not null, server default false.

The engine:
- **At entry**, once the card is resolved (a new guest card included), it sets:
  - `card_kind` to the card's kind.
  - `tag_plate` to the tag's vehicle plate for a registered tag, otherwise null.
  - `tag_mismatch` to `tag_mismatch_at_entry(card_kind, tag_plate, plate_in)`.
  - The flag is computed once. When it is true, the engine sets `mismatch_flag` and
    `needs_review` and raises the `tag_vehicle_mismatch` alert, as today.
- **The "card with no pending session" path** fills the columns the same way.
- **At exit**, the comparison plate is `exit_comparison_plate(ps.plate_in, ps.card_kind,
  ps.tag_plate)`. It reads the session's own columns instead of looking the card up again. For
  an open session the result is the same, because a tag cannot be re-registered while its session
  is open (spec 2026-09-17 §3.3).
- **The admin events** (`session_mismatch`, `session_closed`) take `card_kind` from the session.
- A session that never had a card keeps null, null and false.

### 5.2 Review corrections

- When `PATCH /api/v1/sessions/{id}` corrects `plate_in`, `tag_mismatch` is recomputed with
  `tag_mismatch_at_entry(ps.card_kind, ps.tag_plate, corrected)`. A change goes into the audit
  row's `changes`. A corrected OCR misread then stops claiming the tag was on another vehicle.
- `mismatch_flag` is not recomputed. It stays the review flag: clearing it resolves the review,
  while `tag_mismatch` stays the fact. No alert is raised or withdrawn.

### 5.3 The API and the frontend

- `SessionOut.card_kind` comes from the column.
- `SessionOut.registered_plate` is **renamed `tag_plate`** (display form, through
  `format_plate`), so the name says it was captured at entry.
- `SessionOut.tag_mismatch` is added.
- `session_rows()` drops the card and tag-vehicle joins and keeps the slot join.
- **Review** (`app/admin/review/page.tsx`). The badge choice moves into a pure helper,
  `lib/review-badges.ts`:
  - "Tag on another vehicle" is `tag_mismatch`.
  - "Barrier held" keeps its rule: `mismatch_flag`, open, with `plate_out`.
  - "Plain mismatch" is `mismatch_flag && !barrierHeld && !tag_mismatch`.
  - "Tag registered to" reads `tag_plate`.
- **The session drawer** (`components/session-sheet.tsx`) reads `Tag registered to X at entry`.
- `lib/types.ts` follows `api.d.ts`.

### 5.4 The backfill

In migration 0005, in this order:
1. `card_kind` from `cards.kind`, joined on `card_uid`.
2. `tag_plate` from the tag's vehicle, for cards whose kind is `registered`.
3. `tag_mismatch` is true where a `tag_vehicle_mismatch` alert exists with `entity =
   'session'` and `entity_id = sessions.id::text`. Alerts are never expired, so this replays
   what the engine decided. On the live database on 2026-10-01 there were 192 such alerts, on
   the same 192 sessions where the strict compare differs today. Seed sessions have no such
   alert, and correctly backfill false.

**Known limit:** a closed session from before 0005 gets its tag's registration as of the
migration, which is what it shows today.

**The seed's synthetic sessions** write the three columns. Fleet stays get `registered` and the
member's plate, and guest stays get `guest`. None is a tag mismatch.

---

## 6. The zone owns the vehicle class (F2)

- **`ZoneCreate.accepts`** is a required `VehicleClass`. The API never guesses a class again.
- **`ZonePatch.accepts`** is optional, and **`ZoneOut.accepts`** is added.
- **Changing a zone's class:**
  - It is refused with 409 while the zone has active slots: `Zone X has N active slots;
    deactivate them first`.
  - Otherwise the zone's inactive slots are re-classed in the same transaction, so reactivating
    one later cannot break the rule.
- **`new_slot_fields`** always takes the zone's class. Its "zone declares no class" branch goes,
  since `zones.accepts` is not null.
- `SlotCreate` and `SlotPatch` stay without a class.
- **The seed** keeps every slot's class equal to its zone's, as it does today. On the live
  database on 2026-10-01, 0 of 60 slots differed from their zone.
- **The Zones page** (`app/admin/zones/page.tsx`):
  - The create form gets a Motorbike / Car select.
  - The edit form shows the class. The select is disabled, with a one-line reason, while the zone
    has active slots.

*Amended 2026-10-04 (plan 2c-5): the locked select's one-line reason states a fact, `This zone has N active slots, so its class cannot change.`, since no screen can deactivate a slot (the 2c-4 follow-ups §2).*

---

## 7. A plan position for dashboard slots (F3)

- **`SlotCreate.map_polygon` and `SlotPatch.map_polygon`**: exactly four `[x, z]` points in
  lot-plan metres, the shape of all 60 seeded bays. The coordinates are finite floats
  (`allow_inf_nan=False`).
- **The route checks that every point lies inside the bounding box of the lot's features**
  (plazas, roads, aisles and the lane). A failure is a 422 that names the point: `Point 3
  (512.0, 10.0) is outside the lot (x -11.0 to 53.0, z -12.5 to 32.0)`. The plan's own bounds
  are computed from the slots, so a typo would otherwise silently shrink the whole drawing. With
  no lot features, only the shape checks apply. On the live database on 2026-10-01, all 60
  seeded bays lie inside that box.
- **An explicit `null` in `SlotPatch`** takes a slot off the plan. The route's `exclude_unset`
  handling already supports it.
- **The Zones page slot form** gets a "Plan position" block:
  - Four rows of x and z number inputs, parsed by a pure helper, `lib/plan-position.ts`.
  - A small SVG preview draws the zone's other bays from `GET /api/v1/lot-map`, with the new quad
    highlighted, so a misplaced or twisted bay shows before it is saved.
- **The overview's "Not on the plan yet" chips** get a hint: `Set a plan position on the Zones
  page.`
- **No overlap check** against other bays. The preview covers it cheaply.

---

## 8. Concurrency

2c-3's rule applies: lock the row, re-check, then write. **The lock order is node, then zone,
then slot.**

- **Retire** locks the node `FOR UPDATE`, then checks for zones and active slots that use it.
- **The zone and slot routes that name a node** lock it `FOR SHARE` and check `retired_at`. The
  same goes for a `SlotPatch` that reactivates a slot with a sonar node. Whichever of a retire
  and an assignment runs second sees the other's result.
- **`record_health`** fetches the node `FOR UPDATE`. Otherwise a heartbeat racing a retire could
  write `online = true` onto a node that was just retired. Heartbeats are per node, so this adds
  no contention.
- **`sweep_offline`** selects `online AND last_seen < cutoff AND retired_at IS NULL ... FOR
  UPDATE`. Postgres re-evaluates the condition on a row a heartbeat or a retire has just changed.
- **A zone's class change** locks the zone `FOR UPDATE` before counting its active slots.
- **`SlotCreate`** reads its zone's class under `FOR SHARE`, so a slot cannot slip into a zone
  while it is being re-classed.

---

## 9. Migration 0005 and the contract

### 9.1 The migration

`0005_node_lifecycle_and_session_card.py`, in one transaction:
1. `nodes.retired_at`.
2. `sessions.card_kind`, `sessions.tag_plate` and `sessions.tag_mismatch`, then the backfill
   (§5.4).
3. `ix_sessions_exit_ts`, a plain btree on `exit_ts`. The 2b follow-up suggested `(status,
   exit_ts)`, but 99 % of sessions are closed, two of the three queries do not filter on status,
   and all three range on `exit_ts`.
4. The downgrade drops all of it.

The models declare the same columns and `index=True`, so `test_migration_matches_models` keeps
them in step. The migration runs from `entrypoint.sh` when the rebuilt backend starts, as
0002–0004 did. 20 096 sessions on 2026-10-01: the backfill and the index take well under a
second.

### 9.2 The contract

The changed models are `NodeOut`, `SessionOut`, `ZoneCreate`, `ZonePatch`, `ZoneOut`,
`SlotCreate` and `SlotPatch`.
- `api.d.ts` is regenerated, and the contract gate checks it.
- `lib/types.ts`, which duplicates it by hand, follows.
- The Devices page's local node type gains `retired_at`.

---

## 10. Testing

Everything runs through `platform/check.py`.

**Backend unit tests:**
- `record_health`:
  - A replayed online heartbeat is `IGNORED`.
  - A replayed offline takes an online node offline, with no history row.
  - A replayed message never registers an unknown id.
  - A live heartbeat from a retired node is `RECORDED`, and the node is unchanged.
  - An older live heartbeat leaves `last_seen` alone.
  - `_on_node_health` does not commit on `IGNORED`.
- The MQTT loop passes `message.retain` to the handler.
- Retire and restore: the 404s and 409s, the in-use message, the audit rows, `include_retired`,
  and 409 on creating a retired id.
- Zone and slot routes refuse a retired node, reactivation included.
- `GET /api/v1/gates` and both lot-plan endpoints leave out retired gates.
- The seed: it retires leftovers, keeps a used node, and never restores an operator's
  retirement.
- The engine: the snapshot at entry, on both entry paths; the exit reading the stored columns;
  a `plate_in` correction recomputing `tag_mismatch` and auditing it.
- Zone class: required on create, 409 with active slots, inactive slots re-classed, a new slot
  taking its zone's class.
- `map_polygon`: four points only, finite only, inside the feature box, and `null` clears it.

**DB tests:**
- 0005's backfill against fixture rows: a session with a `tag_vehicle_mismatch` alert gets true,
  and one whose plates differ strictly but has no alert gets false.
- The migration still matches the models.
- **Race cases 11 to 13** in `tests/test_db_races.py`, built like 1 to 10: a holder connection
  and a `pg_blocking_pids` watcher.
  - 11: a retire against a zone patch naming the same node.
  - 12: a zone class change against a slot create in that zone.
  - 13: a heartbeat against a retire.

**Frontend** (node:test, `platform/frontend/tests/`): the node status helper, the plan-position
parser and the review badge helper.

*Amended 2026-10-04 (plan 2c-5): race cases 11 to 13 became 11 to 16, one per lock; §15 records why.*

---

## 11. Rollout and acceptance

- **Acceptance:**
  - `check.py` passes all seven gates on the finished branch.
  - The `db` gate passes three runs in a row.
  - **A mutation check.** On a scratch copy, never committed, each lock of §8 that a race case
    covers is removed in turn, and its race test fails.
- **The live stack, after the merge.** Each step writes to `spl` or restarts a service, so each
  waits for the user's OK:
  1. A read-only snapshot of counts: nodes, sessions, and alerts by kind.
  2. Rebuild and recreate the backend, with `-f D:/SmartParkingLot/platform/docker-compose.yml`
     and `--no-deps`. Migration 0005 runs at start.
  3. Rebuild and recreate the frontend the same way.
  4. Restart the mock, so that its startup reset retires anything the backend's restart
     stranded. The broker is not touched.
  5. Read-only checks:
     - All 15 nodes have `retired_at` null.
     - `tag_mismatch` is true on exactly the 192 alerted sessions, plus any made since.
     - `ix_sessions_exit_ts` exists.
  6. **M5 acceptance:** restart only the backend, with the mock running. Over the next two
     minutes there are no new `node_offline` alerts and no `node state changed` log lines.
  7. The user checks `/admin`: Devices shows board-1 as not seen yet, and Review and Zones work.
- **No seed run** is needed. The live nodes match `nodes.yaml`.

---

## 12. Documentation

- **Made by this plan:**
  - The follow-ups docs mark their items resolved, with the commit: foundation follow-ups §3, 2a
    follow-ups §2 (M5) and §4, and 2b follow-ups §2 and §3.
  - `seed_lot`'s docstring (§2.3).
  - A 2c-4 follow-ups doc at the end, as usual.
- **Handed to 2c-5,** because they amend the requirements or earlier designs:
  - Doc 06 §5: a replayed retained heartbeat never brings a node online, and a replayed LWT is
    applied.
  - Doc 06 §7.6 and FR-8.6: the Devices page's retired and not-seen states, and retire and
    restore.
  - Spec 2026-09-17 §4.4: `card_kind` and the tag's plate are stored at entry, not read at
    request time.
  - Spec 2026-09-15 §3.4 and §3.5: zones own the class, and a dashboard slot can carry a
    `map_polygon`.
- **Memory:** the live-stack notes get migration 0005 and the retain rule.

---

## 13. Risks

| Risk | Mitigation |
|---|---|
| A broker or client delivers live messages with `retain = 1` | MQTT 3.1.1 forbids it, and the backend connects as 3.1.1. If it happened, live heartbeats would be ignored and nodes would go offline at the next sweep, which the M5 acceptance step would show at once. |
| A replayed LWT takes a node offline that has since come back | A node that came back has published a newer heartbeat, which replaced the retained LWT on the broker. |
| A retired node is still in use | Retire refuses it, under a lock (§8), and the seed skips it. |
| The rename of `registered_plate` breaks a consumer | Only the three frontend files in §5.3 read it. tsc and the contract gate catch any other. |
| The backfill's `tag_mismatch` differs from what the engine decided | It replays the engine's own alerts, and the live counts agree (§5.4). |
| `FOR UPDATE` in `record_health` slows ingest | One heartbeat per node every few seconds. The lock is held for one short transaction. |

---

## 14. Out of scope

- **Clearing a retired node's retained topics** (§2.2).
- **Click-to-place** on the lot plan, and an overlap check between bays.
- **A `tag_mismatch` filter** on the sessions list.
- **The startup race:** a backend that was down for longer than the offline window can sweep
  live nodes offline before their next heartbeat arrives.
- **A slot class that differs from its zone's.**
- **The LED board's per-class `BoardDisplay` payload** (backlog group I).

---

## 15. Clarifications made while planning (2026-10-01)

The plan is `docs/superpowers/plans/2026-10-01-node-lifecycle-and-session-contract-2c4.md`.

- **Six race tests, one per lock (§8, §10).** Cases 11 to 16 replace §10's three:
  - 11: a heartbeat against a retire.
  - 12: the offline sweep against a heartbeat.
  - 13: a zone patch naming a node being retired.
  - 14: a retire against a zone patch naming its node.
  - 15: a slot created in a zone being re-classed.
  - 16: a class change against a slot being created.

  The mutation check (§11) removes each lock in turn, so each lock needs its own race test.
- **The Zones page has no zone forms today (§6).** The plan adds a Zone card: the active zone's
  class select, and a New zone form with a name and a class.
- **The plan-position block edits the selected slot (§7).** A new slot is still created with its
  camera polygon first, then placed.
- **The node list order is the API's (§2.1, §4).** The Devices page always fetches
  `include_retired=true` and hides retired rows behind its toggle, so the toggle can show the count.
- **Wording.**
  - The in-use 409 always ends `Point them at another node or deactivate them first.`, for one
    zone too.
  - The zone class 409 reads `Zone <name> has 1 active slot; deactivate it first`, or
    `Zone <name> has <n> active slots; deactivate them first`.
  - The plan-position 422 prints every number with one decimal.
- **`ZonePatch` refuses `"accepts": null`** with a 422, since `zones.accepts` is not null.
- **`require_node` keeps its name** and gains the `FOR SHARE` lock and the retired check.
  `create_slot` and `patch_zone` check the node before they lock the zone.
- **`MessageHandler` is a Protocol** with a keyword-only `retained`. `MqttService._dispatch` hands
  over one message, so the flag is unit-tested without a broker.
- **A replayed offline message for an unknown, retired or already offline node is `IGNORED`.**
- **0005's backfill is tested by a db scenario,** `migration_0005`, as 0004's is.
