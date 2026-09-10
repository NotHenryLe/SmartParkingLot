# 01 — System Overview & Architecture

## 1. Project description

The system manages a parking lot end to end: it identifies every vehicle at the gate, links that identity to a physical RFID card, tracks which slots are free or occupied by two independent sensing modalities, stores everything on a self-hosted IoT platform, and exposes the result through two very different UIs — an operator dashboard and a public availability board at the gate.

The project is deliberately built as a **comparison experiment**, not just a working system: two slot-monitoring solutions (camera + deep learning, and ultrasonic ranging) run **at the same time on the same 10 slots**, writing to the same database with a `source` discriminator, so accuracy / cost / scalability / reliability can be measured against a common ground truth rather than argued about.

### 1.1 Scope

**In scope**
- One entry barrier station and one exit barrier station (may share a lane in Phase 1).
- Automatic Number Plate Recognition (ANPR) for Vietnamese car plates, 1-line and 2-line.
- Vehicle body-type classification and dominant-colour extraction.
- RFID card issue/return and binding of card UID to a parking session.
- 10 monitored slots, each covered by **both** a camera-based detector and an ultrasonic sensor.
- Self-hosted IoT platform: MQTT broker, time-series storage, REST + WebSocket API.
- Admin dashboard and a public LED-board/user view.
- A simulation environment used to develop and test before hardware exists.

**Out of scope (Phase 1)**
- Motorbikes and mixed 2-wheel/4-wheel lots.
- Payment gateway / cashless payment integration (fee is *computed and displayed*, not collected).
- Multi-storey / multi-lot federation.
- ANPR of foreign or military/special plates.
- Vehicles themselves (the BOM in `07` deliberately excludes them).

### 1.2 Actors

| Actor | Interacts with | Needs |
|---|---|---|
| Driver | Gate station, LED board | Know if the lot is full before entering; get a card; leave without friction |
| Operator / guard | Admin dashboard | See live state, override the barrier, resolve a failed plate read, handle a lost card |
| Administrator | Admin dashboard | Configure zones/slots, manage users, manage cards, export data |
| Researcher (you) | Comparison page + `eval/` | Compare the two monitoring solutions against ground truth |
| Edge nodes | MQTT broker | Publish events, receive commands, report health |

---

## 2. Physical layout (pilot)

```
                         ┌──────────── zone camera on 5 m pole ────────────┐
                         │                                                  │
    ┌─────────┐          │   ┌────┬────┬────┬────┬────┐                     │
    │  ENTRY  │          │   │ A1 │ A2 │ A3 │ A4 │ A5 │   row A             │
──▶ │ barrier │──── ~10 m ──▶├────┼────┼────┼────┼────┤   (drive aisle)     │
    │ cam+RFID│              │ B1 │ B2 │ B3 │ B4 │ B5 │   row B             │
    └─────────┘              └────┴────┴────┴────┴────┘                     │
    ┌─────────┐                    ▲ 1 ultrasonic sensor overhead per slot  │
◀── │  EXIT   │ ◀──────────────────┘                                        │
    │ barrier │                                                             │
    │ cam+RFID│                                                             │
    └─────────┘                                                             │
    ┌─────────┐
    │LED BOARD│  ← faces the approach road, shows FREE / FULL
    └─────────┘
```

**Why 2 rows × 5 and not 1 row × 10.** A single row of 10 standard slots is ~25 m wide. From a 4 m pole the elevation angle to the farthest slot would be `atan(4/12.5) = 17.7°`, which is too oblique — cars occlude each other and the slot polygon degenerates into a sliver. A 2×5 block is ~12.5 m × 11 m; from a 5 m pole at the block corner the worst-case elevation angle is `atan(5/12) ≈ 22.6°`, which is acceptable. **Design rule: keep the elevation angle to the farthest monitored slot ≥ 20°, and keep the slot's short side ≥ 80 px in the frame.** If you cannot raise the camera, use two cameras of 5 slots each instead.

**Why the 10 m gate→lot distance matters.** It gives 5–15 s of travel time between the entry event and the first slot-state change. That window is what lets you *soft-link* a session to a slot without needing a plate-reading camera at each slot (see §5.3).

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
│     fee engine · availability aggregator · auth/RBAC · audit         │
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
│     zone_node (slot segmentation → fill-ratio → state)               │
│     esp32_sonar_node (10× ultrasonic, round-robin, filtered)         │
├──────────────────────────────────────────────────────────────────────┤
│ L0  PHYSICAL                                                         │
│     gate cameras · RFID readers · barrier servo · presence sensor ·  │
│     zone camera · ultrasonic sensors · LED board                     │
└──────────────────────────────────────────────────────────────────────┘
```

### 3.2 Key architectural decisions

| ID | Decision | Rationale |
|---|---|---|
| AD-1 | **Inference at the edge, not on the server.** Nodes publish *results* (plate string, slot states), not video. | A 10 m gate→server video stream is wasteful and fragile; results are ~1 KB/event. Keeps the platform hardware-independent. |
| AD-2 | **MQTT for device↔platform, REST/WS for browser↔platform.** | MQTT gives LWT (offline detection for free), retained messages (a new subscriber immediately learns current state), and QoS. Browsers get a clean HTTP/WS surface without an MQTT client. |
| AD-3 | **Both monitoring sources write to the same `slot_events` hypertable with a `source` column; neither overwrites the other.** A configurable `primary_source` per slot decides what the dashboard shows. | This single decision is what makes lecturer requirement #5 (the comparison) a SQL query rather than a separate experiment. Do not let the two solutions share a "current state" row. |
| AD-4 | **One PostgreSQL + TimescaleDB, not Postgres + InfluxDB.** | Sessions/vehicles are relational; slot events and sensor readings are time-series. TimescaleDB gives hypertables, `time_bucket`, continuous aggregates and retention policies inside the same database, so a comparison join across relational and time-series data needs no ETL. |
| AD-5 | **Pydantic models in `shared/sp_schemas` are the single source of truth** for MQTT payloads *and* the REST API; TypeScript types are generated from the emitted OpenAPI. | This is the concrete answer to "keep frontend, backend, hardware and AI in sync". A payload change breaks the build instead of breaking silently at 2 a.m. |
| AD-6 | **The public board view is a separate unauthenticated route with its own reduced endpoint.** | The board runs on a screen nobody logs into. It must never be able to leak plate data, and must keep working if the auth service is down. |
| AD-7 | **Slot state is a filtered state machine, not a raw prediction.** Hysteresis + N-of-M confirmation. | Without it the board flickers when a pedestrian crosses a slot, and the accuracy figures in the report become meaningless. |
| AD-8 | **Session is created *before* the card is read, then bound.** | The card UID does not exist until the driver takes the card. See §5.1. |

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
→ **Fix:** model it as a separate concurrent swimlane / loop, triggered by a timer (every 3 s), not by the entry event.

**(4) "Cam tại ô đó" — one camera per slot — is the wrong unit and roughly 8× the cost.** A camera at 5 m covers 8–12 slots comfortably. Ten cameras means ten power drops, ten network endpoints, ten calibrations and ten failure points, for worse results (a camera directly above a slot sees only the roof, which is the least discriminative view).
→ **Fix:** **one zone camera per 5–10 slots**, with slot polygons defined in image space. The "per-slot analysis" you want still happens — it happens per polygon inside one frame. Section `04` §3 covers this.

### 4.2 Important — will hurt the demo

**(5) No capacity gate before the barrier opens.** If the lot is full the system must refuse entry, not admit a car that then circles forever.
→ **Fix:** insert `available_slots > 0?` before dispensing the card. On false: board shows `FULL`, barrier stays closed, event logged.

**(6) No failure branch for ANPR.** Plates fail: rain, glare, a bent plate, a motorbike in front. If the diagram has no branch, the physical barrier deadlocks with a car in front of it.
→ **Fix:** retry burst up to 3×; on final failure create the session with `plate = UNKNOWN`, `needs_review = true`, store the image, **and still open the barrier**. The operator corrects it later from the dashboard. *Never* let a model's confidence gate a physical barrier.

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
    A[Vehicle approaches entry gate] --> B{Presence sensor triggered<br/>and stable 300 ms?}
    B -- No --> A
    B -- Yes --> C[Capture burst: 5 frames @ 5 fps]
    C --> D[ANPR: detect plate -> rectify -> OCR -> validate format]
    D --> E[Vehicle type + dominant colour<br/>from the same frames]
    E --> F{plate_conf >= 0.80<br/>AND format valid<br/>AND 2 of 5 frames agree?}
    F -- No --> G[Retry burst, max 3 attempts]
    G --> H{Still failed?}
    H -- No --> J
    H -- Yes --> I[plate = UNKNOWN<br/>needs_review = true<br/>store all frames]
    F -- Yes --> J[Create session status=PENDING<br/>plate, type, colour, images, ts]
    I --> J
    J --> K{available_slots > 0?}
    K -- No --> L[Board: FULL<br/>no card dispensed<br/>barrier stays closed<br/>log REJECTED_FULL]
    K -- Yes --> M[Driver takes / taps RFID card]
    M --> N[Reader publishes card_uid]
    N --> O{card_uid already in<br/>an OPEN session?}
    O -- Yes --> P[Reject, alert operator<br/>log DUPLICATE_CARD]
    O -- No --> Q[Bind card_uid to session<br/>status = OPEN, entry_ts set]
    Q --> R[Barrier opens<br/>close after pass-through OR 15 s timeout]
    R --> S[Vehicle drives ~10 m into the lot]
    S --> T([handled by the slot-monitoring loop])
    L --> A
```

Timeout guard on the whole PENDING branch: if no card is taken within 60 s, expire the session (`status = ABANDONED`) and release the reserved capacity.

### 4.5 Exit activity diagram (missing from your version)

```mermaid
flowchart TD
    A[Vehicle at exit gate] --> B{Presence sensor triggered?}
    B -- Yes --> C[Capture burst + ANPR -> plate_out]
    C --> D[Driver returns / taps card]
    D --> E[Reader publishes card_uid]
    E --> F{Open session for this card_uid?}
    F -- No --> G[Reject: unknown / already-closed card<br/>alert operator, barrier stays closed]
    F -- Yes --> H[Load session: plate_in, entry_ts, type, colour]
    H --> I{normalised plate_out == plate_in?}
    I -- No --> J[mismatch_flag = true<br/>alert operator with both crops<br/>require manual release]
    I -- Yes --> K[duration = exit_ts - entry_ts<br/>fee = fee_policy duration]
    J --> L{Operator approves?}
    L -- No --> G
    L -- Yes --> K
    K --> M[status = CLOSED, card status = AVAILABLE]
    M --> N[Barrier opens, display duration + fee]
    N --> O[Availability counter +1 confirmed<br/>by the slot loop, not assumed]
```

Note the last box: **do not increment the free-slot counter from the exit event.** The counter is derived from slot state only. Deriving it from two places is how these systems drift out of sync by lunchtime.

### 4.6 Slot-monitoring loop (concurrent, timer-driven)

```mermaid
flowchart TD
    A[Timer tick, every 3 s] --> B[Grab frame from zone camera]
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

The ultrasonic node runs the identical state machine with `source = ultrasonic` and its own thresholds. Same table, same event shape, different `source`.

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

`PENDING` also carries `needs_review` when the plate failed. A `CLOSED` session with `mismatch_flag = true` stays visible in a dedicated dashboard filter.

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
| Tick interval (worst case wait) | 3 000 ms | Configurable; this dominates |
| Frame grab + decode | 150 ms | 1080p MJPEG/RTSP |
| Inference (YOLO11n-seg, 960 px) | 300–1 500 ms | RPi 5 CPU ≈ 1.2 s; RPi 5 + Hailo-8L ≈ 60 ms; Jetson Orin Nano ≈ 25 ms |
| Polygon intersection, 10 slots | < 20 ms | Pure numpy/shapely |
| State machine + MQTT publish | 50 ms | QoS 1, local broker |
| Ingestor → DB → Redis → WS | 100 ms | |
| Browser render / board refresh | 200 ms | |
| **Total p95** | **≈ 3.8–5.0 s** | Comfortably inside 10 s |

The consequence worth writing in the report: **at 10 slots and a 3 s tick, no AI accelerator is required.** A Raspberry Pi 5 on CPU alone meets the budget with ~2× headroom. The accelerator only becomes necessary above ~4 zone cameras or below a 1 s tick. Do not buy hardware to solve a problem the latency budget says you do not have.

Gate-side ANPR is stricter (a driver is waiting): **budget 1.5 s** from presence trigger to barrier command, which is why the gate node is the one that benefits from an accelerator, not the zone node.

---

## 7. Failure modes and the intended behaviour

| Failure | Detection | Behaviour |
|---|---|---|
| Zone camera offline | MQTT LWT + missed heartbeat | Its slots → `UNKNOWN`; board shows a degraded banner and the *ultrasonic* count instead if that source is healthy |
| Ultrasonic node offline | LWT | Camera remains primary; comparison study marks the window as excluded |
| Broker down | Node reconnect loop with backoff | Nodes buffer up to 500 events locally and replay on reconnect |
| Backend down | Frontend WS reconnect | Board shows last known values **with a visible "as of hh:mm:ss" timestamp**, greys out after 30 s |
| ANPR fails | Confidence + format validation | Session opens with `UNKNOWN` plate, `needs_review`; barrier still opens |
| Card not returned | Open session > 24 h | Auto-flag; card blocked; operator notified |
| Card presented twice | Open-session lookup | Rejected, `DUPLICATE_CARD` event |
| Plate mismatch at exit | String compare after normalisation | Barrier held, operator sees entry and exit crops side by side |
| Slot occupied by a non-vehicle (rubbish bin, motorbike) | fill_ratio from vehicle-class masks only | Non-vehicle → no mask → slot stays FREE. Ultrasonic *will* report occupied. **This is a real disagreement case and belongs in the comparison chapter.** |

---

## 8. Phased delivery plan

| Phase | Deliverable | Depends on |
|---|---|---|
| P0 | Repo scaffold, `docker-compose up` brings up broker + DB + API + empty dashboard; mock publisher (`sim/mock_publisher.py`) emits fake events | — |
| P1 | Slot data model, MQTT ingestor, availability aggregator, `/board` public view driven by mock data | P0 |
| P2 | Zone camera node: calibration UI, YOLO11n-seg, fill-ratio, state machine, real slot events | P1 |
| P3 | Gate node: ANPR + type + colour, RFID binding, session engine, barrier control, entry+exit flows | P1 |
| P4 | Ultrasonic node: ESP32 firmware, round-robin ranging, filtering, second `source` stream | P1 |
| P5 | Admin dashboard complete: sessions, vehicles, analytics, devices, calibration editor | P2, P3 |
| P6 | Unity simulation driving the real platform (virtual cameras + virtual sonar) | P1 |
| P7 | Comparison study: ground-truth logger, metrics page, report | P2, P4 |

P6 can start any time after P1 and is what lets P5 be developed without waiting for hardware.
