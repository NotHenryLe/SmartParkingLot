# 01 — System Overview & Architecture

## 1. Project description

The system manages a parking lot end to end: it identifies every vehicle at the gate, links that identity to a physical RFID card, tracks which slots are free or occupied by two independent sensing modalities, stores everything on a self-hosted IoT platform, and exposes the result through two very different UIs — an operator dashboard and a public availability board at the gate.

The lot is motorbike-first, as a Vietnamese university lot is: **60 bays, 50 for motorbikes and 10 for cars**, with an entry and an exit lane for each class. The platform, the simulation and the scaling argument all assume this lot.

Every bay is watched by a **box**: an ESP32-CAM with an ultrasonic sensor, hung over the bay, that reports to the server. This is the base system, and it is complete by itself. Zone cameras with deep learning on Raspberry Pi 5 computers are an **optional upgrade** behind the boxes (AD-9).

The project is also built as a **comparison experiment**, not just a working system: on the pilot finger M1 (§2) the upgrade's zone camera is installed over the same ten bays as the boxes, and both run **at the same time**, writing to the same database with a `source` discriminator, so accuracy / cost / scalability / reliability can be measured against a common ground truth rather than argued about.

### 1.1 Scope

**In scope**
- Four barrier lanes, an entry and an exit lane for each vehicle class, at two plazas set back from the lot. The pilot builds the two motorbike lanes.
- Automatic Number Plate Recognition (ANPR) for Vietnamese car and motorbike plates, 1-line and 2-line, including the one-line motorbike form `59-F1 234.56` (doc `03` §2).
- Vehicle body-type classification (twelve types in two classes) and dominant-colour extraction. The lane, not the classifier, decides a vehicle's class.
- RFID: guest cards issued and returned per visit, registered tags bound to one vehicle, and the binding of a card UID to a parking session.
- A fee policy per vehicle class: a per-visit motorbike tariff with night, curfew and overnight tiers; cars free by an explicit zero-fee policy.
- 60 monitored bays in the platform and the simulation. The pilot's ten each get a box; one zone camera over the same ten measures what the upgrade adds.
- Self-hosted IoT platform: MQTT broker, time-series storage, REST + WebSocket API.
- Admin dashboard with a live lot plan, and a public LED-board/user view with a free count per class.
- A simulation environment used to develop and test before hardware exists.

**Out of scope (Phase 1)**
- Payment gateway / cashless payment integration (fee is *computed and displayed*, not collected).
- Multi-storey / multi-lot federation.
- ANPR of foreign or military/special plates.
- Overnight parking. The lot's policy forbids it: a stay that crosses midnight pays the overnight flat fee (FR-4.8), and one longer than 24 h raises "card not returned" (FR-2.4).
- A separate card pool per class: one guest pool serves both.
- Vehicles themselves (the BOM in `07` deliberately excludes them).

### 1.2 Actors

| Actor | Interacts with | Needs |
|---|---|---|
| Driver | Gate station, LED board | Know whether there is a free bay of their class before entering; take a guest card or tap a registered tag; leave without friction |
| Operator / guard | Admin dashboard | See live state, override the barrier, resolve a failed plate read or a plate mismatch, handle a lost card |
| Administrator | Admin dashboard | Configure zones (their vehicle class) and slots (polygon, sensor, plan position), manage users, manage cards and register tags to vehicles, set each class's fee policy, retire and restore nodes, export data |
| Researcher (you) | Comparison page + `eval/` | Compare the two monitoring solutions against ground truth |
| Edge nodes | MQTT broker | Publish events, receive commands, report health |

---

## 2. Physical layout

```
  N ↑                                                         (not to scale)
  ENTRY PLAZA                                       EXIT PLAZA
  [moto in][car in]                                 [car out][moto out]
    barriers ▬▬▬▬▬                                  ▬▬▬▬▬ barriers
  LED board ▣  ║                                      ║
               ║ entry road ↓            exit road ↑  ║
               ║    ┌────┐ ┌────┐                     ║
               ║    │ M4 │ │ M5 │                     ║
               ║    └────┘ └────┘                     ║
               ║   central road, one-way, west → east ║
               ╚══════════════════════════════════════╝
                    ┌────┐ ┌────┐ ┌────┐   ┌─────────┐
                    │ M1 │ │ M2 │ │ M3 │   │ C1 · C2 │
                    │ ** │ │    │ │    │   │car rows │
                    └────┘ └────┘ └────┘   └─────────┘
                    ** the pilot finger
```

**The lot.** Every position is in metres in `platform/backend/scripts/lot_geometry.py`, the single source the seed, the lot plan and the simulation read.
- **Two plazas, set back from the parking area.** The entry plaza holds the motorbike and car entry lanes, the exit plaza the car and motorbike exit lanes. Both classes share one entry road, the central road (6 m, one-way west → east) and one exit road.
- **Five motorbike fingers, M1–M5**, three south of the central road and two north of it, and **the car area** to the south-east: rows C1 and C2 of five bays each, either side of a 6 m aisle.
- Motorbike bays are 1.0 × 2.2 m on a 2.5 m aisle; car bays are 2.5 × 5.0 m. Every bay opens onto an aisle, and every aisle onto the central road. Slot codes run `M1-01` … `M5-10` (west row 01–05, east row 06–10) and `C1-1` … `C2-5`.
- The LED board stands at the entry plaza, facing the approach road.

**One finger = one aisle = 10 bays = one zone = ten boxes = one `sonar` login.** To the platform the ten boxes of a finger are one sonar node of ten sensors: the bridge on the server speaks for them (doc `04` §4.8). The car area is two zones of five bays, whose ten boxes share one login, so the lot has 60 boxes and six sonar nodes. The optional upgrade follows the same rule: a zone camera covers exactly one zone, seven for the lot, driven by four zone nodes.

**Why the upgrade watches the motorbike fingers from straight overhead.** A 2.5 m aisle leaves no room for an oblique camera: to see 5 m of row each way from the aisle, it would need 130° horizontal. A camera 4.5 m over the aisle centre, looking straight down, sees the whole finger, and no vehicle hides another. The car rows keep an oblique camera, 5.5 m up. Doc `04` §3.5 has the figures.

**Why the gate-to-bay distance matters.** The motorbike entry barrier is ≈ 20 m in a straight line from the nearest finger (M4) and ≈ 30 m from the pilot finger M1. Driven along the one-way lane, a motorbike covers about 39–56 m to its finger's aisle and a car about 66 m to the car aisle. That gives several seconds of travel between the entry event and the first slot-state change, the window that lets you *soft-link* a session to a slot without a plate-reading camera at each bay (see §5.3).

**The pilot** builds finger M1 for real, marked `**` above: its ten motorbike bays under ten boxes, with the motorbike entry and exit lanes, and one nadir zone camera to measure the upgrade. Everything else, cars included, runs in the simulation (doc `05`) and the platform's mock publisher.

---

## 3. Architecture

### 3.1 Layer view

```
┌──────────────────────────────────────────────────────────────────────┐
│ L5  PRESENTATION                                                     │
│     Admin dashboard (Next.js)   |   Public board /board   |  Mobile  │
├──────────────────────────────────────────────────────────────────────┤
│ L4  APPLICATION / IoT PLATFORM  (self-hosted, Docker Compose)        │
│     FastAPI REST + WebSocket · MQTT ingestor · session engine ·      │
│     fee engine · availability aggregator · auth/RBAC · audit ·       │
│     recognizer (uploaded photos, and photos a gate's camera sends)   │
├──────────────────────────────────────────────────────────────────────┤
│ L3  DATA                                                             │
│     PostgreSQL 16 + TimescaleDB (hypertables) · Redis (pub/sub,      │
│     live snapshot) · object store for plate/vehicle crops            │
├──────────────────────────────────────────────────────────────────────┤
│ L2  MESSAGING                                                        │
│     Eclipse Mosquitto — MQTT 3.1.1/5, per-device ACL, LWT, retained  │
├──────────────────────────────────────────────────────────────────────┤
│ L1  EDGE / INFERENCE                                                 │
│     gate_node (ANPR + type + colour + RFID + barrier control)        │
│     box (ESP32-CAM + ultrasonic, one per bay) → bridge on the server │
│     zone_node (upgrade: segmentation → fill-ratio → state)           │
├──────────────────────────────────────────────────────────────────────┤
│ L0  PHYSICAL                                                         │
│     gate cameras · RFID readers · barrier servo · presence sensor ·  │
│     boxes · LED board · zone cameras (upgrade)                       │
└──────────────────────────────────────────────────────────────────────┘
```

### 3.2 Key architectural decisions

| ID | Decision | Rationale |
|---|---|---|
| AD-1 | **Inference at the edge, not on the server.** Nodes publish *results* (plate string, slot states), not video. A gate without a computer for recognition is the exception: its camera sends one photo per capture, and the platform's recognizer reads it (FR-4.15). | A 10 m gate→server video stream is wasteful and fragile; results are ~1 KB/event. Keeps the platform hardware-independent. |
| AD-2 | **MQTT for device↔platform, REST/WS for browser↔platform.** | MQTT gives LWT (offline detection for free), retained messages (a new subscriber immediately learns current state), and QoS. Browsers get a clean HTTP/WS surface without an MQTT client. |
| AD-3 | **Both monitoring sources write to the same `slot_events` hypertable with a `source` column; neither overwrites the other.** A configurable `primary_source` per slot decides what the dashboard shows. | This single decision is what makes lecturer requirement #5 (the comparison) a SQL query rather than a separate experiment. Do not let the two solutions share a "current state" row. |
| AD-4 | **One PostgreSQL + TimescaleDB, not Postgres + InfluxDB.** | Sessions/vehicles are relational; slot events and sensor readings are time-series. TimescaleDB gives hypertables, `time_bucket`, continuous aggregates and retention policies inside the same database, so a comparison join across relational and time-series data needs no ETL. |
| AD-5 | **Pydantic models in `shared/sp_schemas` are the single source of truth** for MQTT payloads *and* the REST API; TypeScript types are generated from the emitted OpenAPI. | This is the concrete answer to "keep frontend, backend, hardware and AI in sync". A payload change breaks the build instead of breaking silently at 2 a.m. |
| AD-6 | **The public board view is a separate unauthenticated route with its own reduced endpoint.** | The board runs on a screen nobody logs into. It must never be able to leak plate data, and must keep working if the auth service is down. |
| AD-7 | **Slot state is a filtered state machine, not a raw prediction.** Hysteresis + N-of-M confirmation. | Without it the board flickers when a pedestrian crosses a slot, and the accuracy figures in the report become meaningless. |
| AD-8 | **Session is created *before* the card is read, then bound.** | The card UID does not exist until the driver takes the card. See §5.1. |
| AD-9 | **The box over the bay is the base system; zone cameras with deep learning are an optional upgrade behind it.** `primary_source` is `ultrasonic` for every bay. The camera stands in when a box is silent, and comes first only where it has been measured to be right more often than the box. | One broken box hides one bay, one broken zone camera hides ten. In the replay of the simulated lot the upgrade adds 1.2 percentage points to the time the board is right, for 58 % more parts cost, if a box is silent 1.4 % of the time; a camera with a published small network put *first* would lose 3.3 points (doc `04` §6.5). |

---

## 4. Review of your proposed activity diagram

Your proposal:

> Vehicle arrives → Barrier (camera captures plate, classifies type, colour, saves to DB with the corresponding RFID) → car takes the card and enters → car enters an empty slot (that slot's camera analyses fill level and returns Available/Occupied to the system)

The backbone is right. Nine things need changing before it is implementable. They are listed by how much they would hurt if left as-is.

### 4.1 Critical — will break the implementation

**(1) The RFID UID does not exist at the moment of capture, so you cannot "save to DB with the corresponding RFID" in one step.**
The camera fires when the vehicle is detected at the gate; the card UID only appears when the driver takes/taps the card, typically 3–10 s later. Writing one DB row needs a UID you do not have yet.
→ **Fix:** split into *create PENDING session* (plate, type, colour, image, timestamp; no card) then *bind* (card UID attaches, status → OPEN). A PENDING session older than 60 s is auto-expired and flagged — this is also how you detect a car that approached and drove off.

**(2) There is no exit flow at all.** Half of the lecturer's requirement #2 ("ghi nhận và liên kết dữ liệu ra vào") is the *ra* (exit). Exit is where the RFID binding actually earns its keep, because that is where you verify that the car leaving is the car that entered.
→ **Fix:** add the exit activity (§5.2). It is not symmetric with entry — it is a *lookup* by card UID plus a *plate match check*, and the mismatch branch is the security value of the whole system.

**(3) Slot monitoring is drawn as a consequence of a car entering. It is not.** It is an independent periodic loop that must also detect **departures**, and must run when nobody has entered for an hour.
→ **Fix:** model it as a separate concurrent swimlane / loop, triggered by a timer (every 2 s), not by the entry event.

**(4) "Cam tại ô đó" — one camera per slot — is the wrong unit and roughly 8× the cost.** A camera at 5 m covers 8–12 slots comfortably. Ten cameras means ten power drops, ten network endpoints, ten calibrations and ten failure points, for worse results (a camera directly above a slot sees only the roof, which is the least discriminative view).
→ **Fix:** **one zone camera per 5–10 slots**, with slot polygons defined in image space. The "per-slot analysis" you want still happens — it happens per polygon inside one frame. Section `04` §3 covers this.
→ **Since 2026-12-27** the base system does have a device per bay, but not the one refused here: a box of about 290 000 VND, whose ultrasonic sensor decides and whose camera only shows the bay (AD-9). The camera that recognises vehicles is still one per zone, and it is the upgrade.

### 4.2 Important — will hurt the demo

**(5) No capacity gate before the barrier opens.** If the lot is full the system must refuse entry, not admit a car that then circles forever.
→ **Fix:** insert `available_slots > 0?` before dispensing the card. On false: board shows `FULL`, barrier stays closed, event logged.

**(6) No failure branch for ANPR.** Plates fail: rain, glare, a bent plate, a motorbike in front. If the diagram has no branch, the physical barrier deadlocks with a car in front of it.
→ **Fix:** retry burst up to 3×; on final failure create the session with `plate = UNKNOWN`, `needs_review = true`, store the image, **and still open the barrier**. The operator corrects it later from the dashboard. *Never* let a model's confidence keep an entry barrier closed. At the exit a doubtful plate or vehicle holds the barrier, and a person decides (FR-4.5).

**(7) No anti-passback / duplicate-card check.** If a card UID is already inside an OPEN session, it was never returned — accepting it corrupts the session table.
→ **Fix:** check the UID against open sessions before binding; reject and alert.

### 4.3 Worth adding — improves the report

**(8) Nothing links the session to the slot.** Your diagram ends at "Available/Occupied" but never records *which car is in A3*. That is a genuinely useful feature and the 10 m approach distance gives you it almost free.
→ **Fix (soft link):** when a slot transitions FREE→OCCUPIED, look for a session that went OPEN in the preceding 5–120 s. Exactly one candidate → link with `confidence = high`. Multiple → link the earliest with `confidence = low` and flag. Zero → the slot was filled by a car already inside (re-park), leave unlinked. State honestly in the report that this is a temporal heuristic, not a measurement — it is a correct and defensible design, and pretending otherwise is what examiners catch.

**(9) No node-health state.** If the zone camera dies, every slot silently freezes at its last value and the board confidently lies.
→ **Fix:** third slot state `UNKNOWN`. Any slot whose source node has missed 3 heartbeats goes UNKNOWN; the board shows `—` for that slot and a degraded banner. MQTT LWT gives you this almost free.

### 4.4 Corrected entry activity diagram

```mermaid
flowchart TD
    A[Vehicle approaches its class's entry lane] --> B{Presence sensor triggered<br/>and stable 300 ms?}
    B -- No --> A
    B -- Yes --> C[Capture burst: 5 frames @ 5 fps]
    C --> D[ANPR: detect plate -> rectify -> OCR -> validate format]
    D --> E[Vehicle type + dominant colour<br/>from the same frames]
    E --> F{plate_conf >= 0.80<br/>AND format valid<br/>AND 2 of 5 frames agree?}
    F -- No --> G[Retry burst, max 3 attempts]
    G --> H{Still failed?}
    H -- No --> J
    H -- Yes --> I[plate = UNKNOWN<br/>needs_review = true<br/>store all frames]
    F -- Yes --> J[Create session status=PENDING<br/>class = the lane's class<br/>plate, type, colour, images, ts]
    I --> J
    J --> K{A free bay of<br/>the lane's class?}
    K -- No --> L[Session ABANDONED<br/>no card dispensed<br/>barrier stays closed<br/>alert rejected_full]
    K -- Yes --> M[Driver takes a guest card<br/>or taps a registered tag]
    M --> N[Reader publishes card_uid]
    N --> N1{Camera sends its photos, and one is being read<br/>or this vehicle's has not begun?}
    N1 -- Yes --> N2[The tap waits, at most 20 s in all: always for one being read,<br/>up to 5 s for one that has not begun, but not for that<br/>when the card will be refused or the class is full]
    N2 --> O
    N1 -- No --> O{Card blocked or lost?}
    O -- Yes --> P[Reject CARD_BLOCKED<br/>alert operator]
    O -- No --> Q{card_uid already in<br/>an OPEN session?}
    Q -- Yes --> R[Reject DUPLICATE_CARD<br/>alert operator]
    Q -- No --> S{Still a free bay<br/>of the lane's class?}
    S -- No --> T[Reject LOT_FULL<br/>alert rejected_full]
    S -- Yes --> U[Bind card_uid to session<br/>status = OPEN, entry_ts set<br/>store the card kind and the tag's plate]
    U --> V{Registered tag whose plate<br/>does not match the entry plate?}
    V -- Yes --> W[mismatch_flag, needs_review<br/>alert tag_vehicle_mismatch]
    V -- No --> V1{Another vehicle inside<br/>on the same plate?}
    W --> V1
    V1 -- Yes --> V2[alert duplicate_plate<br/>both held at their exits until checked]
    V2 --> X
    V1 -- No --> X[Barrier opens<br/>close after pass-through OR 15 s timeout]
    X --> Y[Vehicle drives about 39–66 m to its bay]
    Y --> Z([handled by the slot-monitoring loop])
    L --> A
```

Timeout guard on the whole PENDING branch: if no card is taken within 60 s, expire the session (`status = ABANDONED`). It held no bay: availability comes from slot state only.

Capacity is checked twice, per vehicle class (FR-1.9): when the capture creates the session, and again when the card is read, because the class may have filled while the driver reached for a card. A class with no active bays counts as full.

At a gate whose camera sends its photos to the platform (FR-4.15), the card may be read before the photo. The tap always waits for a photo that is being read. It also waits up to 5 s for one that has not begun, unless the card will be refused anyway (blocked, lost or already inside) or the lane's class is full. It waits at most 20 s in all, and only then are the checks above made.

A card read with no capture to bind (the plate pipeline is down) still opens a session, with `plate = UNKNOWN` and `needs_review` (FR-1.5). At a gate whose camera sends photos, this also raises one `entry_camera_outage` alert, and while it is open the next taps do not wait. A registered tag on the wrong vehicle, or a plate that is already inside, is flagged, never refused (FR-2.7, FR-4.14): a model's reading must not gate a physical barrier at the entry, and the honest driver may be the second to arrive.

### 4.5 Exit activity diagram (missing from your version)

```mermaid
flowchart TD
    A[Vehicle at its class's exit lane] --> B{Presence sensor triggered?}
    B -- Yes --> C[Capture burst + ANPR -> plate_out]
    C --> D[Driver returns the guest card<br/>or taps the registered tag]
    D --> E[Reader publishes card_uid]
    E --> F{Open session for this card_uid?}
    F -- No --> G[Reject: unknown / already-closed card<br/>alert operator, barrier stays closed]
    F -- Yes --> H[Load session: plate_in, entry_ts,<br/>the card kind and tag plate stored at entry<br/>the tap waits for its photo as at the entry]
    H --> I[Expected plate = plate_in, or the tag's<br/>plate when no entry plate was read]
    I --> R{No capture, and another vehicle is held<br/>here that nobody has answered for?}
    R -- Yes --> R1[Reject VEHICLE_HELD<br/>alert card_while_held<br/>barrier stays closed]
    R -- No --> J{Expected plate and plate_out<br/>both read, and plates_match fails?}
    J -- Yes --> K[Hold: exit_hold_reason, needs_review, alert<br/>mismatch_flag when the plates differ<br/>entry and exit photos side by side]
    J -- No --> P1{Another vehicle inside on this plate,<br/>and this one not checked yet?}
    P1 -- Yes --> K
    P1 -- No --> C1{A capture to judge?}
    C1 -- No --> C2[exit_capture_missing, needs_review<br/>alert exit_camera_outage]
    C2 --> L
    C1 -- Yes --> U1{Expected plate or plate_out<br/>could not be read?}
    U1 -- Yes --> K
    U1 -- No --> V1{Exit vehicle compared<br/>with the entry vehicle}
    V1 -- clearly different --> K
    V1 -- may differ --> V2[needs_review, warning]
    V2 --> L
    V1 -- alike, or not compared --> L[duration = exit_ts - entry_ts<br/>fee = the class's fee policy]
    K --> M{Operator: right vehicle?}
    M -- Yes --> L
    M -- No --> W[Answer recorded, barrier stays closed<br/>opening it later needs a note]
    L --> N[status = CLOSED, card status = AVAILABLE]
    N --> O[Barrier opens, display duration + fee]
    O --> P[Availability counter +1 confirmed<br/>by the slot loop, not assumed]
```

The comparison is FR-4.5's. `plates_match` compares the normalised plates after positional correction, and also accepts two reads that differ only by a known OCR confusion at the one position correction cannot settle (doc `03` §2.1). A plate that was captured but cannot be read, on either side, holds the barrier until an operator has looked at the vehicle. With no capture at all the card opens it, so a dead camera does not strand every driver. There are two exceptions. A vehicle whose plate is already inside, and which nobody has checked, is held also without a capture (FR-4.14). And while another vehicle is held at that exit and nobody has answered for it, the tap is refused, because the driver of the held vehicle could otherwise tap a second card and leave. The vehicles are compared by their look (FR-4.11, doc `03` §9.6), and two motorbikes that only look unlike are flagged, not held, until an admin turns that hold on.

Note the last box: **do not increment the free-slot counter from the exit event.** The counter is derived from slot state only. Deriving it from two places is how these systems drift out of sync by lunchtime.

### 4.6 Slot-monitoring loop (concurrent, timer-driven)

```mermaid
flowchart TD
    A[Timer tick, every 2 s] --> B[Grab frame from zone camera]
    B --> C{Frame healthy?<br/>Laplacian variance, brightness}
    C -- No --> D[Mark zone slots UNKNOWN<br/>raise camera_degraded alert] --> A
    C -- Yes --> E[YOLO11n-seg inference at 960 px]
    E --> F[For each slot polygon:<br/>fill_ratio = area mask ∩ polygon / area polygon]
    F --> G{Hysteresis<br/>occupied if fill >= 0.45<br/>free if fill <= 0.25<br/>else hold previous}
    G --> H{Same candidate state for<br/>2 of the last 3 ticks?}
    H -- No --> A
    H -- Yes --> I[Emit slot_event: slot_id, state,<br/>fill_ratio, source=camera, conf]
    I --> J[Publish MQTT retained<br/>spl/v1/slot/id/state]
    J --> K[Aggregator recomputes availability]
    K --> L[Push to dashboard WS + LED board]
    I --> M{FREE -> OCCUPIED transition?}
    M -- Yes --> N[Soft-link to a session that<br/>opened 5-120 s ago]
    L --> A
```

This is the loop of the upgrade's zone node. The boxes run the identical state machine with `source = ultrasonic` and its own thresholds, in the bridge on the server, and a lot without the upgrade runs only that one. Same table, same event shape, different `source`.

---

## 5. State machines

### 5.1 Session

```
        create                bind card              exit + card
NONE ─────────▶ PENDING ─────────────▶ OPEN ──────────────────▶ CLOSED
                   │                     │
                   │ 60 s timeout        │ operator force-close
                   ▼                     ▼
               ABANDONED             FORCE_CLOSED
```

`PENDING` also carries `needs_review` when the plate failed. A `CLOSED` session with `mismatch_flag = true` stays visible in a dedicated dashboard filter. A vehicle held at the exit keeps its session `OPEN`, with `exit_hold_reason` set; only a release or a force-close ends that.

### 5.2 Slot

```
                 fill >= 0.45 for 2 of 3 ticks
   FREE ◀───────────────────────────────────────▶ OCCUPIED
     │           fill <= 0.25 for 2 of 3 ticks       │
     │                                                │
     └──────────▶ UNKNOWN ◀───────────────────────────┘
         source node missed 3 heartbeats,
         or frame health check failed
```

The band `0.25 < fill < 0.45` is a **dead band**: the state is held, not changed. This is what removes flicker from a car manoeuvring into the slot or a pedestrian walking through.

### 5.3 Session ↔ slot soft link

| Condition when a slot goes FREE→OCCUPIED | Action | `link_confidence` |
|---|---|---|
| Exactly one session opened 5–120 s ago | Link | `high` |
| More than one candidate | Link the earliest, flag for review | `low` |
| None | Leave `slot_id = NULL` (re-park inside the lot) | — |

Symmetrically, on OCCUPIED→FREE, clear `slot_id` on the linked session only if that session is CLOSED or closes within 180 s; otherwise the car merely moved.

---

## 6. End-to-end latency budget

Requirement: slot state visible on the board within **10 s**; target p95 **< 5 s**.

| Stage | Budget | Notes |
|---|---|---|
| Wait for the first reading after the change | 1 900 ms | A change falls anywhere in the 2 s tick; 95 % wait less |
| Second reading that agrees (2 of 3) | 2 000 ms | One tick more. The two waits dominate |
| Frame grab + decode | 150 ms | 1080p MJPEG/RTSP |
| Inference (YOLO11n-seg, 960 px) | 600 ms | Not measured yet. For an RPi 5 CPU the estimates run from 0.35–0.5 s (doc `04` §3.2) to 1.2 s; RPi 5 + Hailo-8L ≈ 60 ms; Jetson Orin Nano ≈ 25 ms |
| Polygon intersection, 10 slots | < 20 ms | Pure numpy/shapely |
| State machine + MQTT publish | 50 ms | QoS 1, local broker |
| Ingestor → DB → Redis → WS | 100 ms | |
| Browser render / board refresh | 200 ms | |
| **Total p95** | **≈ 5.0 s** | Comfortably inside 10 s; inside 5 s only while the inference keeps to its budget, and the simulation leaves it less (below) |

The consequence worth writing in the report: **the inference has at most 600 ms a frame, and that decides the zone node's hardware.** Until 2026-12-26 this table counted one tick of 3 s and forgot the second reading, so the target was missed: in simulation, where the inference costs nothing, p95 was 6.4 s for the camera and 5.6 s for the ultrasonic sensor. With the 2 s tick and three readings a sensor the same six runs (1,174 changes) gave 4.5 s and 3.3 s. Unity looks at the truth once a second, half a second late on average, so the camera is near 5 s before any inference: with 0.35 to 1.2 s for it, p95 would be about 5.3 to 6.2 s. The ultrasonic node keeps its margin. With a 2 s tick a node with two cameras has 1 s for each. Measure the inference on the Raspberry Pi 5 before buying the other nodes. To win the time back, use a smaller input, a shorter tick (1.5 s) or an accelerator (~USD 70 a node, doc `07`).

Gate-side ANPR is stricter (a driver is waiting): **budget 1.5 s** from presence trigger to barrier command, which is why the gate node is the one that benefits from an accelerator, not the zone node.

---

## 7. Failure modes and the intended behaviour

| Failure | Detection | Behaviour |
|---|---|---|
| Box offline | No report for 10 s at the bridge | Its bay → `UNKNOWN`. With the upgrade, the board shows the zone camera's state for that bay instead |
| Bridge offline | MQTT LWT + missed heartbeat | All bays of its nodes → `UNKNOWN`, or the zone cameras' states where the upgrade is installed |
| Zone camera offline (upgrade) | MQTT LWT + missed heartbeat | Nothing changes on the board while the boxes run; the comparison study marks the window as excluded |
| Broker down | Node reconnect loop with backoff | Nodes buffer up to 500 events locally and replay on reconnect; the broker keeps its queues across the restart |
| Backend or database down | Frontend WS reconnect; the backend tries the database every second | The broker keeps up to 1 000 events for the backend, which works through them on its return. Board shows last known values **with a visible "as of hh:mm:ss" timestamp**, greys out after 30 s |
| ANPR fails | Confidence + format validation, and the image-quality checks | At the entry the session opens with an `UNKNOWN` plate and `needs_review`, and the barrier opens. That vehicle is held at its exit (`plate_unreadable`), unless staff type its plate before or a registered tag supplies it. At the exit an unreadable plate holds the barrier until an operator has looked at the vehicle |
| Entry camera or recognizer dead, at a gate whose camera sends photos | No photo within 5 s of the tap, or one that was not analysed | The barrier opens with an `UNKNOWN` plate, and one `entry_camera_outage` alert is raised. While it is open the next taps do not wait; the gate's next analysed photo ends it. These vehicles are held at their exits, as above |
| Exit camera or recognizer dead | No capture for the tap, or one that was not analysed | The card opens the barrier; the session gets `exit_capture_missing` and `needs_review`, and one `exit_camera_outage` alert is raised for the gate. There are two exceptions: a vehicle whose plate is already inside, and which nobody has checked, is still held; and while another vehicle is held there and nobody has answered for it, the tap is refused |
| Guest card not returned | Open session > 24 h | `card_not_returned` alert; the card is auto-blocked |
| Registered tag inside > 24 h | Open session > 24 h | One `card_not_returned` alert per session; the tag stays active, since blocking it would refuse its own vehicle at the next entry |
| Lost card presented at entry | Card status | Refused as a blocked card is (`CARD_BLOCKED`); the card keeps its lost mark |
| Card presented twice | Open-session lookup | Rejected, `DUPLICATE_CARD` event |
| No free bay of the lane's class | Per-class availability, when the capture arrives and again when the card is read | Entry refused: at the capture the session is abandoned, at the card read the tap is rejected `LOT_FULL`, with a `rejected_full` alert either way. A class with no active bays counts as full |
| Plate mismatch at exit | `plates_match` after normalisation, against the entry plate, or against a registered tag's plate when no entry plate was read | Barrier held, operator sees entry and exit crops side by side and answers whether it is the right vehicle (FR-4.17) |
| A clearly different vehicle on the right plate | The exit photo's vehicle compared with the entry photo's (FR-4.11) | Barrier held (`appearance_mismatch`). When the vehicles only may differ, the barrier opens and the session is flagged |
| A plate that is already inside | The expected plates of the open sessions, compared at the card tap and when staff type or correct an entry plate | The entry opens with one `duplicate_plate` alert; each of the two vehicles is held at its exit until an operator has checked it (FR-4.14) |
| A second card while a vehicle is held | A tap without a photo at an exit where a held vehicle has no answer yet | Rejected `VEHICLE_HELD`, with a `card_while_held` alert that names the held vehicle. If the camera is really dead, the vehicles behind wait until the operator has answered |
| Slot occupied by a non-vehicle (rubbish bin, a pallet) | fill_ratio from vehicle-class masks only | Non-vehicle → no mask → slot stays FREE. Ultrasonic *will* report occupied. **This is a real disagreement case and belongs in the comparison chapter.** |

---

## 8. Phased delivery plan

| Phase | Deliverable | Depends on |
|---|---|---|
| P0 | Repo scaffold, `docker-compose up` brings up broker + DB + API + empty dashboard; mock publisher (`sim/mock_publisher.py`) emits fake events | — |
| P1 | Slot data model, MQTT ingestor, availability aggregator, `/board` public view driven by mock data | P0 |
| P2 | Zone camera node (now the optional upgrade): calibration UI, YOLO11n-seg, fill-ratio, state machine, real slot events | P1 |
| P3 | Gate node: ANPR + type + colour, RFID binding, session engine, barrier control, entry+exit flows | P1 |
| P4 | Boxes: ESP32-CAM firmware, ranging and photos, the bridge that filters and votes for all of them | P1 |
| P5 | Admin dashboard complete: sessions, vehicles, analytics, devices, calibration editor | P2, P3 |
| P6 | Unity simulation driving the real platform (virtual cameras + virtual sonar) | P1 |
| P7 | Comparison study: ground-truth logger, metrics page, report | P2, P4 |

P6 can start any time after P1 and is what lets P5 be developed without waiting for hardware.

---

## Revision history

| Date | Plan | Sections | Change |
|---|---|---|---|
| 2026-10-04 | 2c-5 (`docs/superpowers/specs/2026-10-04-docs-amendments-2c5-design.md` §4) | §1, §1.1, §1.2, §2, §4.4, §4.5, §7 | Motorbikes moved into scope on 2026-09-09 (`docs/superpowers/specs/2026-09-09-motorbike-lot-design.md` §1), because a Vietnamese university lot is mostly two-wheelers: the lot became 50 motorbike and 10 car bays with four lanes, and the comparison moved to a ten-bay motorbike pilot. The entry and exit diagrams follow the session engine that plans 2b to 2c-4 built: capacity per class, lost cards, registered tags and the exit comparison of FR-4.5. |
| 2026-12-24 | 5c (`docs/superpowers/specs/2026-12-23-gate-anti-spoofing-5-design.md`) | §3.1, AD-1, §4.2, §4.4, §4.5, §5.1, §7 | The gates as plans 4 and 5 built them. The exit diagram has the whole decision of FR-4.5: the plate, a plate that is already inside, the outage, the look of the vehicle, and the operator's answer. §4.5 and §7 still said that a missing plate never holds the barrier, which has been wrong since plan 4. The entry diagram has the tap that waits for its photo. §7 has five new rows. A gate's camera may send its photo to the platform, an exception to AD-1. |
| 2026-12-26 | — (the restart, storage and delay fixes after the Phase 1 measurements) | §4.1, §4.6, §6, §7 | The zone camera reads its bays every 2 s instead of 3 s. The latency budget now counts the second reading that confirms a change, which it had left out, and gives the inference 600 ms. The simulation, measured again, leaves the camera less than that. |
| 2026-12-27 | Box first (`docs/superpowers/specs/2026-12-27-box-first-design.md`) | §1, §1.1, §2, §3.1, AD-9, §4.1, §4.6, §7, §8 | The user's decision: a box over every bay is the base system, and zone cameras with deep learning on Pi 5 computers become an optional upgrade behind it. Before, the zone camera was primary and the ultrasonic sensors, ten to an ESP32, were the baseline of the comparison. |
| 2026-12-28 | Single boxes in the simulator (`docs/superpowers/specs/2026-12-28-single-boxes-in-unity-design.md`) | AD-9 | The gain of the upgrade as measured again with sixty single boxes. |
