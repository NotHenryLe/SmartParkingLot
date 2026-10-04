# Plan 2c-5: the docs 01–07 amendments (design)

**Date:** 2026-10-04
**Series:** plan 2c, last cycle. 2c-4 (node lifecycle and the session contract, migration 0005)
merged on 2026-10-04 as `220745a` and is live.
**Status:** design approved in brainstorming on 2026-10-04. The implementation plan is
`docs/superpowers/plans/2026-10-04-docs-amendments-2c5.md`; §14 records what planning clarified.

---

## 1. Goal and scope

Docs `01`–`07` still describe the system as it was designed before plan 1: ten car slots, one
entry and one exit gate, no motorbikes. Since then, plans 1 to 2c-4 have built a 60-bay lot,
motorbike-first, with four lanes, registered tags, a lot plan, per-class fees and a node
lifecycle. Only two sections of the docs were amended along the way: FR-9.2 in doc `02`, and
doc `06` §8.

Three lists were handed to this plan:
- **The parent spec's §11** (`docs/superpowers/specs/2026-09-09-motorbike-lot-design.md`):
  doc `01` §1, doc `02` §4.1 and new FRs, doc `03` §2, doc `04` §3.5 and §4.4, and doc `07`.
  Plans 2a and 2b both left it for later.
- **The 2c-3 handover** (`docs/superpowers/plans/2026-09-26-session-rules-and-concurrency-2c3-followups.md`
  §2): FR-2.3, FR-2.4 and doc `01`'s "Card not returned" row, plus notes for four earlier specs.
- **The 2c-4 handover** (`docs/superpowers/plans/2026-10-01-node-lifecycle-and-session-contract-2c4-followups.md`
  §2): doc `06` §5 and §7.6, FR-8.6, and notes for three earlier specs.

What changes:
- docs `01`, `02`, `03`, `04`, `06` and `07`, section by section (§3 to §8);
- dated notes in seven earlier design specs (§9);
- one new backend test that keeps the docs' exact facts in step with the code (§10).

What does not change:
- No application code, no contract, no migration. The live stack is not touched; the plan ends at
  the merge.
- Docs `05` and `08` (§11).

### Decisions taken in brainstorming

| # | Decision |
|---|---|
| S1 | **Scope:** the listed items, plus every other stale statement inside a section they touch. Sections nothing touches stay as they are. |
| S2 | **Edit style:** a changed section is rewritten to describe the system as it is now, with no superseded text left in the body. Each changed doc ends with a "Revision history" table. |
| S3 | **A doc-facts test** keeps the facts that mirror code exactly (the taxonomies, the lot's quantities) in step with the code. |
| S4 | **New requirements extend the existing FR groups.** No ID is ever renumbered. |
| S5 | **Doc `07` prices two things:** the 60-bay lot, and the physical pilot. |
| S6 | **The pilot is finger M1 and two motorbike lanes:** 10 motorbike bays, one nadir zone camera, one sonar node of 10 sensors, the motorbike entry lane and the motorbike exit lane. Cars are simulation-only. |

### The lot and the pilot

Two scales appear throughout the docs, and every rewritten statement says which it means:
- **The lot**, what the platform, the simulation and the report's scaling argument assume: 60 bays
  (50 motorbike, 10 car) in seven fingers, four gate lanes, fifteen nodes. Sources:
  `platform/backend/scripts/lot_geometry.py`, `platform/nodes.yaml`, parent spec §2 and §3.
- **The pilot**, what is physically built and measured for the comparison study: finger M1. Many of
  today's "10 slots" statements stay true of the pilot (doc `04` §3.2 and §6.4, for example), and
  they stay, restated as the pilot's.

---

## 2. Conventions

### 2.1 Docs 01–07

- **Rewrite in place.** A changed section describes the current system. Superseded text is removed,
  not struck through.
- **Revision history.** Each changed doc ends with a `## Revision history` section: a table with
  columns `Date`, `Plan`, `Sections`, `Change`. One row per plan that changed the doc, oldest
  first.
  - Doc `01`'s first row says that motorbikes moved into scope on 2026-09-09 (parent spec §1), and
    why: a Vietnamese university lot is mostly two-wheelers. That keeps the report from
    contradicting itself.
  - The two existing notes become rows: FR-9.2 in doc `02` (2026-09-17, plan 2a) and §8.1 and the
    §8.2 contrast row in doc `06` (2026-09-17, plan 2a; 2026-09-19, plan 2c-2). Their notes leave
    the body.
- **Scope rule (S1).** A section changes when a listed item touches it. Within that section, every
  statement the shipped system contradicts is corrected too. The 60-bay lot is itself a listed item
  (parent spec §11, doc `01` §1), so any section that states the lot's size is touched.
- **Lot or pilot.** See §1. A statement about the platform says 60 bays; a statement about the
  physical experiment says the pilot.
- **IDs.** FR, NFR and CON IDs are never renumbered or reused. A new requirement takes the next free
  number in its group.
- **Style.** Each doc keeps its own voice, table shapes and heading levels. Lines stay within the
  doc's existing wrapping.

### 2.2 The earlier design specs

The specs under `docs/superpowers/specs/` are decision records. They keep their own convention:
- a dated note at the amended place, e.g. *"Amended 2026-10-04 (plan 2c-5): …"*, naming the plan and
  the spec section that made the change;
- an `**Amended by:**` line in the header, naming this spec.

Nothing in them is rewritten.

### 2.3 Sources

The implementation plan gives every amended statement its source: a section of a spec in
`docs/superpowers/specs/`, a code path, or a measurement in this spec. The task reviews check each
statement against its source.

---

## 3. Doc 02 — requirements

Doc `02` goes first: every other doc cites its IDs.

### 3.1 Changed requirements

| ID | Change | Source |
|---|---|---|
| FR-1.7 | The exit flow is `01` §4.5 as amended: the exit plate is compared under FR-4.5. | spec 2026-09-17 B4 |
| FR-2.3 | Acceptance adds: a lost card is refused at entry, as a blocked card is, under `CARD_BLOCKED`. | spec 2026-09-26 §2.1 (D1) |
| FR-2.4 | A guest card's OPEN session older than 24 h raises the alert and the card is auto-blocked. A registered tag's raises one alert per session and the tag stays active. | spec 2026-09-26 §2.2 (D2) |
| FR-3.1 | Car **and motorbike** plates, 1-line and 2-line, including the one-line motorbike form `59-F1 234.56`. | parent spec §4.3 |
| FR-3.3 | Normalisation never rewrites a position whose class differs between legal parses (doc `03` §2.1). | parent spec §4.4 |
| FR-3.5 | The taxonomy of §4.1, twelve types grouped by vehicle class. | `sp_schemas.enums.VehicleType`, `VEHICLE_TYPE_CLASS` |
| FR-4.5 | The exit plate is compared with the entry plate; only when no entry plate was read, and the card is a registered tag, with the tag's plate. A missing plate on either side is an unknown, never a mismatch. Comparison uses `plates_match`. | spec 2026-09-17 B4, `session_rules.exit_mismatch` |
| FR-5.1 | One zone camera per finger of 10 bays: nadir over a motorbike aisle, oblique over a car row. The lot needs 7, the pilot 1. | parent spec §2.2, §3.1 |
| FR-6.1 | Every bay has one overhead sensor: 60 for the lot, 10 for the pilot. | parent spec §3.2 |
| FR-6.8 | Each sonar node sweeps its 10 sensors, median of 5 readings 60 ms apart, in ≤ 3.0 s; 2-of-3 confirmation completes in ≤ 30 s. | parent spec §3.3 |
| FR-7.6 | Health is retained on the broker. A heartbeat replayed on subscribe never brings a node online; a node's LWT always takes it offline and never moves `last_seen`; a retired node stays retired whatever it publishes. | spec 2026-10-01 §3, §15 and its fix wave |
| FR-8.2 | The lot map is drawn from each slot's plan position in lot-plan metres, with roads, the one-way lane and the gates; the board draws the same plan. Click a slot → its history and both sources. | parent spec §8; specs 2026-09-15 §3.5 and 2026-09-19 |
| FR-8.5 | The editor also sets a zone's vehicle class (locked while it has active slots) and a slot's plan position. | spec 2026-10-01 §6, §7 |
| FR-8.6 | Adds the `not seen yet` and retired states, and retire and restore for admins. | spec 2026-10-01 §2, §4 |
| FR-9.2 | The row keeps its current text; its note moves to the revision history. | doc `02` itself |
| FR-9.3 | The board shows each vehicle class's free count beside the lot plan, instead of a per-zone breakdown. | spec 2026-09-15 §4.3 |
| NFR-7 | Restated for the lot (§3.3). | measurement |
| NFR-10 | A new slot is a polygon, a sensor index and a plan position; it takes its zone's class. No code change. | spec 2026-10-01 §6, §7 |
| CON-7 | Both monitoring solutions are installed on the same bays: the pilot finger. | S6 |

### 3.2 New requirements

| ID | Requirement | Pri | Acceptance criterion | Source |
|---|---|---|---|---|
| FR-1.8 | Each gate lane admits one vehicle class, and the lane, not the type classifier, sets the session's class | M | A session's `vehicle_class` equals its entry lane's, whatever the classifier said | spec 2026-09-17 B6 |
| FR-1.9 | Entry shall be refused when the lane's class has no free bay | M | `LOT_FULL`, with an alert; a class with no active bays counts as full | spec 2026-09-17 §3.2, spec 2026-09-26 §3.1 (D3) |
| FR-2.6 | A registered tag shall be bound to one vehicle, and a vehicle to at most one registered tag | M | A second binding is refused with 409; a tag cannot be rebound or unregistered while its session is open | spec 2026-09-17 §3.3, migration 0004 |
| FR-2.7 | At entry, a registered tag on a vehicle whose plate does not match the tag's shall be flagged for review, and the barrier shall still open | M | `mismatch_flag`, `needs_review`, a `tag_vehicle_mismatch` alert; one confusable character is tolerated (`plates_match`) | parent spec §6, `session_rules.tag_mismatch_at_entry` |
| FR-4.8 | Each vehicle class shall have exactly one active fee policy, editable by an admin | M | Motorbike: the four tiers of parent spec §5.1, and its ten example rows; car: an explicit zero. Saving a policy whose overnight fee is not more than the most a same-day stay can cost is refused | parent spec §5, spec 2026-09-26 §3.2 and §3.3, `fee.overnight_fee_error` |
| FR-4.9 | A session shall record its card's kind, a registered tag's plate and the tag check as they were at entry | M | Changing a tag's registration later does not change a past session; correcting `plate_in` recomputes the tag check | spec 2026-10-01 §5 |
| FR-7.11 | `nodes.yaml` shall be the single source of the MQTT ACL, the MQTT users and the node table | M | `gen_nodes --check` fails on a hand-edited ACL; a seed run retires every node it does not list | parent spec §3.4, spec 2026-10-01 §2.3 |

### 3.3 Taxonomy, NFR-7 and done

- **§4.1** lists the twelve `VehicleType` values in two groups, by `VEHICLE_TYPE_CLASS`: car
  (`sedan`, `suv_crossover`, `hatchback`, `pickup`, `van_minibus`, `truck`) and motorbike
  (`scooter`, `underbone`, `manual_moto`, `big_bike`, `electric_moto`), then `other`. The note on
  `other` stays. The class is set by the lane (FR-1.8), so a type that disagrees with it is a
  classifier error, not a re-classification.
- **§4.2** is unchanged. The doc-facts test (§10) checks both lists.
- **NFR-7**, restated:
  - Worst case, if every tick were stored: 60 bays × 2 sources × 28 800 ticks a day = 3 456 000
    rows a day.
  - With on-change publishing and a 60 s keep-alive (doc `06` §4.3), the simulated lot stored
    30 727 `slot_events` rows in the day up to 2026-10-04 05:20 UTC (10 031 camera, 20 696
    ultrasonic), at about 300 bytes a row with indexes (533 MB for 1 862 605 rows).
  - At one-year retention that is about 3.4 GB a year, within the 20 GB target.
- **§14, definition of done**, gains the parent spec's §10 items:
  - a motorbike parks and both sources report it within 30 s;
  - the board shows separate class counts;
  - a registered-tag plate mismatch at exit holds the barrier;
  - `/admin` draws all 60 bays on the lot plan.

  Item 3's "one fewer free slot" becomes "one fewer free bay of its class".

---

## 4. Doc 01 — overview

- **§1 Project description and §1.1 Scope.**
  - Motorbikes are in scope and the primary case: 50 motorbike and 10 car bays, four lanes, and the
    pilot finger M1.
  - "the same 10 slots" becomes the pilot finger's 10 bays.
  - "Motorbikes and mixed 2-wheel/4-wheel lots" leaves the out-of-scope list. Its other items
    stay, and the parent spec's §12 adds overnight parking (flagged, not priced by policy) and
    per-class card pools.
- **§1.2 Actors.** The administrator also manages registered tags, fee policies per class and node
  retirement.
- **§2 Physical layout.** The 10-slot sketch becomes a short ASCII sketch of the site: two plazas,
  the one-way loop, five motorbike fingers and the car area, with the pilot finger marked. Then:
  - the rule *one finger = one aisle = 10 bays = one zone = one camera = one sonar node*;
  - why motorbike fingers are watched from straight overhead (pointing at doc `04` §3.5);
  - the gate-to-bay distance (≈ 25 m driven), and why it still serves the soft link of §5.3.

  The 2×5-block reasoning is removed; it is restated, for oblique car rows only, in doc `04` §3.5.
- **§4.4 and §4.5, the activity diagrams.**
  - Entry gains the per-class capacity check (FR-1.9), the lost/blocked check (FR-2.3) and the
    registered-tag check (FR-2.7).
  - Exit compares under B4 (FR-4.5).
  - The diagrams stay ASCII, in the current style.
- **§7 Failure modes.**
  - The "Card not returned" row splits by card kind (FR-2.4).
  - New rows: "Lost card at entry" and "No free bay of the lane's class".
  - "Plate mismatch at exit" detects with `plates_match` after normalisation.
  - The non-vehicle row reads "rubbish bin, a pallet": a motorbike is now a vehicle the masks
    detect.
- **Untouched:** §3, §5, §6 and §8. §6's budget is per zone node and still holds.

---

## 5. Doc 03 — vehicle recognition

- **§2, the plate table.**
  - The "Current civilian format" row becomes the grammar of parent spec §4.3: two digits, a
    series of one or two characters whose second may be a letter or a digit, then four or five
    digits. Lengths 7, 8 and 9 are the only legal ones.
  - A table of the five printed forms follows: `51AB-123.45`, `51K-123.45`, `51AB-1234`,
    `51K-1234`, and the one-line motorbike `59-F1 234.56`. Each gives its normalised form and
    length.
  - Two-line plates now include motorbike plates.
- **§2.1, post-OCR correction.**
  - Stage 1's "position 3 (and sometimes 4) is a letter" is the rule that mangled plates.
  - It becomes parent spec §4.4's rule: correct only positions whose character class is the same
    in every legal parse. Index 3 at length 8 or 9 is never rewritten.
  - The two failures it fixed stay as worked examples: `59F123456` → `59FL23456`, and `51AB1234` →
    `51A81234`.
  - A sentence notes that comparing two reads (`plates_match`) tolerates one known confusion at that
    free position.
  - Stage 2 is unchanged.
- **§6.2, the binding protocol.**
  - Step 5's checks become: a card in an OPEN session → `DUPLICATE_CARD`; a blocked **or lost**
    card → `CARD_BLOCKED`; no free bay of the lane's class → `LOT_FULL`.
  - A new step after binding: a registered tag whose plate does not match is flagged, and the
    barrier still opens.
  - One paragraph contrasts guest cards and registered tags.
- **Untouched:** §1, §3 to §5, §6.1, §7 and §8. §7's gate camera discussion is superseded in
  detail by doc `08`, which it may name in one sentence.

---

## 6. Doc 04 — slot monitoring

- **§1, at a glance.** The camera's unit of deployment is one camera per finger of 10 bays; the
  ultrasonic one stays one sensor per bay.
- **§3.5, camera placement.**
  - Narrow aisles: from a 2.5 m aisle, an oblique camera would need 130° horizontal to see 5 m of
    row each way, so motorbike fingers are watched from straight overhead (nadir) at 4.5 m.
  - The parent spec's §3.1 footprint table: a 9.2 × 5.2 m footprint over a 6.9 × 5.0 m finger;
    139 px and 138 px on a bay's short side at 1280×720.
  - The ≥ 20° elevation rule and the ≥ 80 px floor now apply to oblique car rows. The 2×5-block
    sizing is removed.
- **§4.3, sensor options.** The JSN-SR04T is excluded from motorbike bays: at 60° it bleeds into the
  neighbouring bay at every object height. It stays an option for car bays.
- **§4.4, overhead mounting.**
  - Bleed is decided by the cone's diameter at the object's height, not at the floor.
  - The parent spec's §3.2 margin table at 20°, 30°, 40° and 60°, for a handlebar (1.10 m), a
    saddle (0.78 m) and a low scooter (0.55 m).
  - A motorbike sensor mounts 1.0 m behind the bay's front line. The 1.90 m threshold is unchanged.
  - "Why not 2?" is recomputed on object height, which gives the same answer.
- **§4.5, timing.**
  - The median-of-5 protocol takes 300 ms per sensor and 3.0 s per node of 10 sensors.
  - The parent spec's §3.3 table (1, 2 and 6 nodes) shows why the lot needs six nodes. The pilot
    has one.
  - The "full sweep = 600 ms" line becomes the per-reading figure it was.
- **Kept as the pilot's:** §3.2 ("no accelerator for 10 slots") and §6.4's predicted results at
  10 bays. Their wording names the pilot finger.

---

## 7. Doc 06 — build guide

- **§4.1, relational tables.** Each listed item's columns are added in the doc's style, one line
  each with a short comment:
  - `nodes.retired_at`;
  - `zones.accepts`, `zones.map_label`;
  - `slots.accepts`, `slots.map_polygon` (lot-plan metres, beside `polygon` in image space);
  - `vehicles.vehicle_class`, `owner_name`, `owner_ref`;
  - `cards.kind`, `cards.vehicle_id`;
  - `sessions.vehicle_class`, `card_kind`, `tag_plate`, `tag_mismatch`;
  - `fee_policy`'s class and mode fields.

  A new `lot_features` table is added.
- **§4.3, volume.** The worst case is restated for 60 bays (3 456 000 rows a day), with §3.3's
  measured figure.
- **§5, MQTT.**
  - Health topics are retained. A heartbeat the broker replays on subscribe never brings a node
    online, and an LWT is still applied. An LWT carries no `ts`: it is never compared with
    `last_seen` and never moves it.
  - A heartbeat's `ts` must be UTC with an offset, from a synchronised clock. `last_seen` comes
    from the node's own clock, so a node more than `NODE_OFFLINE_AFTER_S` behind is swept offline
    while alive.
  - The payload examples use real ids: `gate-moto-in`, `zone-m-1`, slot `M1-01`.
- **§6.1, API surface.** The routes the listed items added:
  - public: `GET /api/public/lot-plan`, and per-class `classes` in the availability payload;
  - admin: `GET /api/v1/lot-map`; card registration (`PUT`/`DELETE /api/v1/cards/{uid}/registration`);
    node retire and restore; the per-class fee policies and the fee quote under
    `/api/v1/settings/`.

  The plan checks the list against the generated OpenAPI document (`api.d.ts`).
- **§7, admin pages.**
  - §7.1: the overview draws the lot plan.
  - §7.3: Review's "tag on another vehicle" badge is the stored verdict.
  - §7.5: the Zone card (class, new zone) and a slot's plan position.
  - §7.6: Devices' four states (online, offline, not seen yet, retired), the retired toggle, and
    retire and restore for admins.
- **§9, Phase 1:** the mock now drives the 60-bay lot. Only that sentence changes.
- **Untouched:** §1 to §3, §4.2, §6's service table, §7.2, §7.4, §7.7 to §7.9, §8 (already amended)
  and §10 to §12.

---

## 8. Doc 07 — bill of materials

- **Scope line.** The doc prices two things (S5): the 60-bay lot, and the pilot (S6).
- **§1, compute.** It adds the shared gate inference node of doc `08` §7: one node for four lanes.
  The zone-node fit row reads "10 bays per camera, 3 s tick".
- **§2, quantities and prices.**
  - A **Quantities** table comes first: one row per derived quantity, with its count for the lot,
    its count for the pilot, and its source. The doc-facts test (§10) checks it.

    | Quantity | Lot | Pilot | Source |
    |---|---|---|---|
    | Motorbike bays | 50 | 10 | `lot_geometry.py` |
    | Car bays | 10 | 0 | `lot_geometry.py` |
    | Ultrasonic sensors | 60 | 10 | one per bay |
    | Sonar nodes | 6 | 1 | `nodes.yaml` |
    | Zone cameras | 7 | 1 | one per zone (`lot_geometry.py`) |
    | Zone nodes | 4 | 1 | `nodes.yaml` |
    | Gate lanes | 4 | 2 | `nodes.yaml` |

  - The priced tables follow, one set for the lot and one for the pilot. They keep the doc's item
    ids (G, C, U, P, D, N, T), and each quantity cites its row above.
    - **Gate cameras** follow doc `08` §8's decision: one self-built Option A head first, then a
      choice for every lane after measuring. Its cost is doc `08` §5's.
    - **U2 (JSN-SR04T):** car bays only.
    - **U7 (overhead framing)** is priced for the lot's 60 bays. That cost is the one the comparison
      chapter turns on (FR-10.4, FR-10.5).
- **§3, budget.** Two totals, lot and pilot. The reduced-budget path applies to the pilot.
- **§4, sensor rationale.** Restated for the pilot finger and motorbike bays: the cone at object
  height (doc `04` §4.4), one node of 10 sensors (doc `04` §4.5), one nadir camera (doc `04` §3.5).
- **§5, checklist.** Restated for the pilot finger: a 2.4 m mount over 10 motorbike bays, and a
  4.5 m nadir mount over the aisle.
- **Prices** are the doc's existing indicative unit prices unless doc `08` gives a newer one. The
  doc's warning that prices are estimates stays.

---

## 9. The earlier design specs

Each gets a dated note at the amended place and an `**Amended by:**` header line (§2.2).

| Spec | Section | The note |
|---|---|---|
| `2026-09-09-motorbike-lot-design.md` | §5.1 | The overnight guard tries two exits: 23:59:59 and exactly `night_from` (spec 2026-09-26 §3.2, D4). |
| `2026-09-17-sessions-rfid-2b-design.md` | §3.2 | A class missing from the snapshot counts as 0 free, so its lanes close (spec 2026-09-26 §3.1, D3). |
| `2026-09-17-sessions-rfid-2b-design.md` | §4.4 | A session stores its card's kind and the tag's plate at entry; `registered_plate` became `tag_plate`, and `tag_mismatch` was added (spec 2026-10-01 §5). |
| `2026-09-15-lot-map-2a-design.md` | §3.4, §3.5 | A zone owns the vehicle class, required when a zone is created; a dashboard slot can carry a `map_polygon` (spec 2026-10-01 §6, §7). |
| `2026-09-18-mock-restart-sim-sessions-design.md` | §3.3, §4 | The reset commits its abandonments, its list of sessions to close and its audit row (`{abandoned, to_close}`) before it closes any; the mock retries the reset only while the backend is unreachable (spec 2026-09-26 §4.2, §4.5). |
| `2026-09-26-session-rules-and-concurrency-2c3-design.md` | §4.1, §4.4, §10 | `_find_pending` binds the next-newest PENDING capture at the gate; "a hung Redis blocks forever" holds only before redis-py 8; the lock timeout covers every lock wait, not only row locks (2c-3 follow-ups §2, §3). |
| `2026-10-01-node-lifecycle-and-session-contract-2c4-design.md` | §3.3, §6 | Only a message that carries its own `ts` is compared with `last_seen`, and an LWT never moves it; the class select's reason states a fact, since no screen can deactivate a slot (2c-4 follow-ups §2). |

---

## 10. The doc-facts test

`platform/backend/tests/test_doc_facts.py`, without a database, in the `backend-tests` gate.

- **Where the docs are.** The test finds `docs/` from the repository root (three levels above
  `platform/backend/tests`). When it is absent, as in the backend image, every test skips with a
  reason. That matches how `test_gen_nodes.py` treats a missing `mosquitto/` directory.
- **Doc 02:**
  - The vehicle types listed in §4.1 are exactly `VehicleType`'s values, each under the class
    `VEHICLE_TYPE_CLASS` gives it.
  - The colours listed in §4.2 are exactly `ColorName`'s values.
- **Doc 07:** the Quantities table (§8) is parsed by its row labels. Every lot count matches
  `nodes.yaml` and `lot_geometry.py`:
  - motorbike and car bays per class;
  - sensors = bays;
  - sonar, zone and gate nodes by kind;
  - zone cameras = zones.

  The pilot counts match finger M1: its bays, and one camera and one sonar node.
- **Failure messages** name the doc, the section and both values, so a later change to an enum or
  the topology tells its author which doc to update.
- Each check lands with the task that writes the text it checks (§12).

---

## 11. Out of scope

- **Doc `05`.** Its Unity scene of 2×5 slots is rebuilt by plan 3, which generates `LotLayout` from
  `lot_geometry.py`. Its stale size goes to this plan's follow-ups for plan 3.
- **Doc `08`**, which is current.
- **`platform/README.md`**'s note that time conversion happens only in `format.ts` (the foundation
  follow-ups, not on the 2c-5 lists).
- **Doc `06`'s untouched sections** (§7 above), and every untouched section of the other docs.
- **New figures** beyond doc `01`'s ASCII sketch of the site.
- **The deferred code items** in the 2c-3 and 2c-4 follow-ups docs. 2c-5 changes no behaviour.

---

## 12. Plan shape, testing and acceptance

### 12.1 Tasks

| # | Task | Notes |
|---|---|---|
| 1 | Doc `02`, and the test's taxonomy checks | Creates `test_doc_facts.py` |
| 2 | Doc `01` | |
| 3 | Doc `03` | |
| 4 | Doc `04` | |
| 5 | Doc `06` | §6.1 checked against `api.d.ts` |
| 6 | Doc `07`, and the test's quantity checks | |
| 7 | The seven spec notes (§9) | One batch |
| 8 | The follow-ups docs, the stale-word sweep, acceptance | |

The plan gives each task its doc's target text section by section, with sources. Numbers that are
computed (NFR-7, §4.3, both budgets) carry their arithmetic.

### 12.2 Acceptance

- `check.py` passes all seven gates on the finished branch, with `test_doc_facts.py` in
  `backend-tests`.
- **The stale-word sweep.** A search of docs `01`–`07` for `10 slots`, `ten slots`, `2×5`, `2 rows`,
  `A1`, `B5`, `row A`, `car plates`, `Seven classes`, `registered_plate`, `JSN-SR04T` and
  `gate-in-01`. Every remaining hit must be:
  - about the pilot,
  - in a revision history,
  - in doc `05`, or
  - correct as written. The sweep's report names each kept hit and why.
- Each task's review checks every amended statement against its source (§2.3).
- **No live rollout.** The plan ends at the merge.

### 12.3 Follow-ups and memory

- The 2c-3 and 2c-4 follow-ups docs mark their "For 2c-5" items resolved, with this spec's
  section. The parent spec's §11 rows are marked done in a dated note.
- A 2c-5 follow-ups doc records:
  - doc `05` for plan 3;
  - the README note;
  - anything the reviews defer.
- The plan is the last of the 2c series.

---

## 13. Risks

| Risk | Mitigation |
|---|---|
| A rewritten statement drifts from the code | Every statement cites its source (§2.3) and is reviewed against it; the taxonomies and quantities are tested (§10) |
| "10 slots" means the pilot in one place and is stale in another | The lot/pilot rule (§1) and the stale-word sweep (§12.2), which must justify every kept hit |
| The doc-facts test is brittle to table formatting | It parses one marked table per doc by row label and the enum values as words, not columns or line numbers |
| Budget arithmetic errors in doc `07` | The plan carries every total's sum; the review re-adds them |
| A doc grows hard to read with two scales | Every table and paragraph that sizes something says "lot" or "pilot" in its heading or first words |

---

## 14. Clarifications made while planning (2026-10-04)

Made while writing `docs/superpowers/plans/2026-10-04-docs-amendments-2c5.md`, which carries the
text and the arithmetic. Where they differ from §3 to §12, these win.

- **Doc `01`'s diagrams are Mermaid, not ASCII** (§4 said ASCII). They stay Mermaid. The new site
  sketch in §2 is ASCII, like the one it replaces.
- **Doc `01` §4.4 checks capacity twice, as the engine does:** when the capture creates the PENDING
  session (`session_engine._create_pending`), and again when the card is read, after the
  lost/blocked and duplicate checks (`session_engine._bind_entry`).
- **Doc `02` FR-9.7's acceptance** names the lot-plan endpoint too: the public plan carries
  geometry, and the minimisation test covers it (`tests/test_public_minimisation.py`). FR-6.1's
  reference to "`04` §5" becomes "`04` §4.4", the section that justifies the geometry.
- **Doc `03` §6.2 follows the engine's order** (blocked or lost, duplicate, capacity, then the session
  to bind) and states that a card event's `session_id` is optional: MQTT has no reply, so a node
  often cannot know it (`sp_schemas.mqtt.CardEvent`, `session_engine._find_pending`). §7 gains the
  one sentence naming doc `08` that §5 allowed.
- **Doc `04` §3.1 and §3.6** are touched: the mask class set follows the zone's vehicle class
  (`zones.accepts`), so a motorbike finger counts `motorcycle` masks. §3.6's row assumed motorbikes
  were out of scope, and §3.1's class set (car, bus, truck) would have contradicted the new row.
- **Doc `04` §4.4's motorbike margins** are `0.65 m − D/2`: the neighbouring motorbike's nearest part
  stands 0.15 m inside its own bay. That reproduces every cell of parent spec §3.2's table, and the
  doc now says so.
- **Doc `06`:**
  - §5's topic tree gains the two topics the code has and the doc lacks, `spl/v1/zone/{zone_id}/config`
    and `spl/v1/node/{node_id}/cmd`; the slot topic is `{slot_code}`, as the code names it.
  - §4.1 lists every table and column of `app/models/core.py`, including `slot_state`'s per-source
    columns, `vehicles.inconsistent`, `sessions.plate_in_original` and `gate_status`, which predate
    the listed items but sit in the same block.
  - §7 gains §7.10, `/admin/cards`, the page plan 2b added for registered tags.
  - §8's dated notes move to the revision history (§2.1), and §8.1's "Per-zone breakdown
    (FR-9.3)" drops its FR reference, since FR-9.3 now asks for the class counts. Nothing else in
    §8 changes.
- **Doc `07`:**
  - Each priced section is one table with a lot and a pilot column (a quantity and a total for each),
    rather than two sets of tables: one item, one unit price, both scales on one row.
  - The Quantities table is an unnumbered `### Quantities` under §2, like `### Recommendation`
    under §1, so the item ids and section numbers doc `08` cites stay.
  - The lot prices deployment only; test and calibration equipment is the pilot's. The guest card
    pool is one card per bay plus spares (70 for the lot, 20 for the pilot). The lot's gate inference
    node includes the Hailo-8L, because doc `08` §7 shows a Pi 5 CPU failing NFR-2 at four lanes.
  - Both scales include the one self-built Option A camera head (G13, USD 16) that doc `08` §8
    decided to build first. The totals, recomputed item by item: lot ≈ USD 3 434, pilot
    ≈ USD 1 481, the pilot's reduced path ≈ USD 1 080. The plan carries every sum.
- **More spec notes than §9 lists:** the parent spec's §3.3 (a shared trigger line would fire
  all ten sensors at once, against round-robin) and §11 (marked done, in Task 7 rather than Task 8);
  the 2c-3 spec's §10 (its risk row's "row-lock hold"); the 2c-4 spec's §10 (six race cases, as its
  §15 records). The mock-restart spec's §4 note goes in §4.1, where `retire_previous_run` is.

---

## 15. Corrections made during execution (2026-10-04)

Found by the task reviews and the final review; the docs carry the corrected statements, and §1 to
§14 above keep the original wording.

- **Seven zones, not seven fingers.** The lot is five motorbike fingers of ten bays and two car rows
  of five, one zone and one camera each (§1, §3.1 FR-5.1, §6). FR-5.1 reads "One zone camera shall
  monitor one zone: a motorbike finger of 10 bays from straight overhead (nadir), or a car row of 5
  bays obliquely".
- **The driven distance** is about 39–56 m for a motorbike and about 66 m for a car, not ≈ 25 m
  (§4; parent spec §2.1, now with a dated note). The straight line is ≈ 20 m only to finger M4.
- **FR-1.9's capture check** abandons the PENDING session with a `rejected_full` alert; only the
  card read rejects with `LOT_FULL` (§3.2).
- **FR-2.7 and definition-of-done item 9** compare plates under FR-4.5 with `plates_match`, which
  corrects every determined position and tolerates one known confusion at index 3, not "one
  confusable character".
- **Sonar timing:** two agreeing sweeps confirm a change within 6 s, three bound it at 9 s; nodes are
  sized against NFR-1's 10 s maximum as well as FR-6.8's 30 s. Doc 04 §6.4 now predicts 3–6 s for
  the ultrasonic p95, against NFR-1's 5 s target: a question for the evaluation.
- **Smaller corrections:** a timed-out PENDING session reserved no capacity (doc 01 §4.4); doc 07's
  C2 pole is 5–6 m, since a car row's camera stands at 5.5 m; a dashboard slot's `map_polygon` must
  lie inside the bounding box of the lot's features, not "the box of its finger or row" (doc 06
  §7.5, the 2a spec's §3.5 note); the JSN-SR04T's 60° is a conservative cross-talk figure, not one
  doc 04 §4.2 gives.
