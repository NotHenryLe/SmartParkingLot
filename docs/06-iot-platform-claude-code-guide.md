# 06 — IoT Platform & Dashboard: Build Guide for Claude Code

**This document is written to be handed to Claude Code as-is.** Open a session in `D:\SmartParkingLot`, point it at this file, and work phase by phase. Each phase has a file list, a specification, and a *Definition of Done* that must pass before moving on.

> **Instruction to Claude Code:** Implement one phase at a time. After each phase, run the Definition of Done checks and report results before starting the next phase. Do not scaffold future phases early. Do not invent schema fields that are not in §4 — if something is missing, say so and ask. All payload shapes come from `shared/sp_schemas`; never hand-write a duplicate model.

---

## 1. Stack (decided — do not substitute)

| Layer | Choice | Why |
|---|---|---|
| Broker | **Eclipse Mosquitto 2.x** | MQTT 3.1.1/5, LWT, retained messages, per-device ACL. Tiny and self-hosted. |
| Backend | **Python 3.12 + FastAPI + SQLModel + `aiomqtt` + `uvicorn`** | Same language as the AI/edge code, so Pydantic models are literally shared. Async throughout. |
| Database | **PostgreSQL 16 + TimescaleDB** | Relational (sessions, vehicles, cards) and time-series (slot events, sensor readings) in one database. Enables the comparison study as a plain SQL join. |
| Cache / fan-out | **Redis 7** | Pub/sub for WebSocket fan-out, plus the live availability snapshot. |
| Object storage | Local volume in Phase 1; **MinIO** optional later | Plate crops and vehicle snapshots. |
| Frontend | **Next.js 15 (App Router) + TypeScript + Tailwind + shadcn/ui + TanStack Query + Recharts** | One app serving both `/admin/*` (authenticated) and `/board` (public). |
| Contract | **`shared/sp_schemas` (Pydantic v2)** → OpenAPI → `openapi-typescript` | Single source of truth. See §3. |
| Deployment | **Docker Compose**, single host | `docker compose up` and it runs. |
| Auth | JWT access + refresh, roles `admin` / `operator` / `viewer` | |

Everything is self-hosted with no mandatory internet access.

---

## 2. Repository layout

```
platform/
├── docker-compose.yml
├── .env.example
├── mosquitto/
│   ├── mosquitto.conf
│   ├── passwd                      # generated, gitignored
│   └── acl
├── shared/
│   └── sp_schemas/                 # THE contract. Installed by backend and edge.
│       ├── pyproject.toml
│       └── sp_schemas/
│           ├── __init__.py
│           ├── enums.py
│           ├── mqtt.py             # every MQTT payload
│           ├── api.py              # every REST request/response
│           └── export_jsonschema.py# emits JSON Schema for C#/C++ codegen
├── backend/
│   ├── pyproject.toml
│   ├── Dockerfile
│   ├── alembic/
│   └── app/
│       ├── main.py
│       ├── config.py
│       ├── db.py
│       ├── models/                 # SQLModel tables
│       ├── api/
│       │   ├── deps.py
│       │   ├── auth.py
│       │   ├── v1/                 # authenticated admin API
│       │   │   ├── sessions.py  vehicles.py  slots.py  zones.py
│       │   │   ├── cards.py     gates.py     nodes.py   stats.py
│       │   │   ├── evaluation.py  export.py  users.py   audit.py
│       │   │   ├── recognitions.py # uploads, labels, compare, stats, send-to-gate
│       │   ├── internal.py         # simulator control: sim/reset, sim/release, sim/ground_truth
│       │   ├── gate_captures.py    # a gate camera's photo
│       │   └── public.py           # unauthenticated board API
│       ├── services/
│       │   ├── ingestor.py         # MQTT → DB → Redis
│       │   ├── session_engine.py   # PENDING → OPEN → CLOSED, holds, release
│       │   ├── session_rules.py    # the exit decision and other pure rules
│       │   ├── recognition_rules.py# judging a recognizer result: levels, readability
│       │   ├── send_to_gate.py     # an upload as a gate capture
│       │   ├── gate_capture.py     # a gate camera's photo: store, analyse, hand on
│       │   ├── gate_subject.py     # which vehicle and plate a gate's photo is about
│       │   ├── gate_taps.py        # a card tap that waits for its photo
│       │   ├── duplicate_plates.py # a plate that is already inside
│       │   ├── availability.py     # aggregator + snapshot
│       │   ├── fee.py
│       │   ├── linker.py           # session ↔ slot soft link
│       │   └── health.py           # heartbeat/LWT → node state
│       └── ws/
│           ├── admin.py
│           └── board.py
├── frontend/
│   ├── package.json
│   ├── Dockerfile
│   └── src/
│       ├── app/
│       │   ├── (admin)/…
│       │   └── board/page.tsx
│       ├── components/
│       ├── lib/
│       └── types/api.d.ts          # GENERATED — never edit by hand
├── recognizer/                     # reads photos: vehicles, plates, type, colour (Phase 8)
│   ├── Dockerfile
│   ├── spl_recognizer/             # the pipeline; ml/ imports the same code
│   └── models/                     # ONNX files, git-ignored; manifest.json committed
└── sim/
    └── mock_publisher.py           # fake nodes for Phase 1

ml/                                 # at the repository root: datasets, training,
                                    # evaluation reports, export into recognizer/models/
```

---

## 3. The contract (this is the answer to "keep everything in sync")

**Rule: a payload shape is defined exactly once, in `shared/sp_schemas`, as a Pydantic v2 model.**

Propagation:

```
shared/sp_schemas (Pydantic v2)
     │
     ├─▶ backend  : imported directly for MQTT parsing AND FastAPI response models
     │
     ├─▶ edge nodes (Python: gate_node, zone_node)
     │        pip install -e ../platform/shared/sp_schemas
     │        → the node physically cannot publish a malformed payload
     │
     ├─▶ FastAPI emits /openapi.json
     │        → `npx openapi-typescript` → frontend/src/types/api.d.ts
     │        → the frontend cannot read a field the backend does not send
     │
     └─▶ export_jsonschema.py  → shared/schemas/*.json
              → ESP32 firmware: a generated C header of field names + a
                compile-time check; or at minimum a committed JSON Schema
                that the firmware's serialiser is unit-tested against
              → Unity SimBridge: quicktype/NJsonSchema → C# DTOs
```

**CI gate (add in Phase 0):** a job that regenerates `api.d.ts` and the JSON Schemas and fails if they differ from what is committed. Without this gate the contract is a suggestion.

Every MQTT payload carries these envelope fields:

```python
class Envelope(BaseModel):
    event_id: UUID          # UUIDv7, client-generated → idempotency key
    schema_version: int = 1
    node_id: str
    ts: datetime            # UTC, node clock, ISO 8601
    sim: bool = False       # True for anything from the Unity simulator
```

---

## 4. Data model

### 4.1 Relational tables

```sql
users(id, username UNIQUE, password_hash, role, is_active, created_at)

nodes(id TEXT PK, kind, label, fw_version, ip, last_seen, online BOOL,
      retired_at NULL, config JSONB, created_at)
-- kind ∈ ('gate','zone','sonar','board')
-- retired_at: set when an admin retires the node, or by the seed for a node
--   nodes.yaml leaves out that no zone or active slot uses; a retired node
--   stays retired whatever it publishes
-- config on a gate: direction ('entry' or 'exit'), accepts (the vehicle class
--   its lane admits) and map_xy (its barrier on the lot plan);
--   sends_images (true when its camera posts its photos to the platform,
--   FR-4.15) and capture_zone ([x0, y0, x1, y1] as fractions 0 to 1: the part
--   of the picture where its vehicle stands, FR-4.16; left out = the whole
--   picture), both set by backend/scripts/gate_camera.py

zones(id, name, camera_url, calibration_frame_ref, node_id FK,
      accepts, map_label NULL, created_at)
-- accepts ∈ ('car','motorbike'): the zone's vehicle class, required on
--   create, locked while the zone has active slots
-- map_label: the finger or row name on the lot plan ('M1', 'C2')

slots(id, zone_id FK, code UNIQUE, polygon JSONB, accepts,
      map_polygon JSONB NULL, sonar_node_id FK NULL, sonar_index INT NULL,
      primary_source TEXT DEFAULT 'camera', is_active BOOL, created_at)
-- polygon = [[x,y],…] in NORMALISED image coords (0..1), for fill_ratio
-- map_polygon = [[x,z],…] in lot-plan METRES, for the lot plan; a
--   different space from polygon, never interchangeable
-- accepts: its zone's class
-- primary_source ∈ ('camera','ultrasonic')

lot_features(id, kind, label, polygon JSONB)
-- kind ∈ ('plaza','road','aisle','lane'); polygon in lot-plan metres; a
--   lane's points are an open path in driving order. Every seed run
--   rewrites the table from scripts/lot_geometry.py

slot_state(slot_id PK FK, state, fill_ratio, distance_mm, source,
           confidence, updated_at,
           camera_state, camera_fill_ratio, camera_updated_at,
           ultrasonic_state, ultrasonic_distance_mm, ultrasonic_updated_at)
-- current state only, one row per slot; derived, never the source of truth
-- the per-source columns keep each source's latest reading

cards(uid TEXT PK, label, status, kind, vehicle_id FK NULL, issued_at,
      blocked_reason)
-- status ∈ ('available','in_use','blocked','lost')
-- kind ∈ ('guest','registered'); a registered tag names its vehicle, and
--   a vehicle has at most one registered tag

vehicles(id, plate_norm UNIQUE, plate_text, vehicle_type, vehicle_class,
         color_name, color_hex, owner_name, owner_ref, first_seen,
         last_seen, visit_count, inconsistent BOOL)

sessions(id, card_uid FK NULL, vehicle_id FK NULL, slot_id FK NULL,
         link_confidence,
         plate_in, plate_in_conf, plate_in_original, plate_out, plate_out_conf,
         vehicle_class, vehicle_type, color_name, color_hex,
         card_kind, tag_plate, tag_mismatch BOOL,
         entry_gate, exit_gate, entry_ts, exit_ts, duration_s, fee,
         status, needs_review BOOL, mismatch_flag BOOL, sim BOOL,
         image_in_ref, image_out_ref, plate_crop_in_ref, plate_crop_out_ref,
         plate_in_readable, plate_in_issues JSONB, plate_in_source,
         plate_out_readable, plate_out_issues JSONB,
         exit_hold_reason NULL, exit_capture_missing BOOL,
         appearance_verdict, appearance_score, appearance_reasons JSONB,
         released_by FK NULL, released_by_sim BOOL, released_at,
         exit_verdict NULL, exit_verdict_by FK NULL, exit_verdict_at,
         created_at)
-- status ∈ ('pending','open','closed','abandoned','force_closed')
-- vehicle_class: the entry lane's class
-- card_kind, tag_plate, tag_mismatch: the card as it was at entry; never
--   re-read from the card later
-- plate_in_source ∈ ('ocr','manual'): manual when staff typed the plate,
--   which makes the entry readable (FR-4.12)
-- exit_hold_reason ∈ ('plate_mismatch','plate_unreadable',
--   'appearance_mismatch','duplicate_plate'): set on an OPEN session held at
--   the exit barrier; only a release or a force-close leaves that state
--   (FR-4.5, FR-4.13)
-- appearance_verdict ∈ ('match','uncertain','mismatch','unknown') (FR-4.11);
--   appearance_reasons: the sentences that explain it
-- released_by / released_by_sim / released_at: who released a held vehicle
--   (a user, or the simulator) and when (migration 0007)
-- exit_verdict ∈ ('right_vehicle','wrong_vehicle'): the operator's answer about
--   this vehicle, with who and when; empty when nobody answered (FR-4.17)
-- appearance_reasons and exit_verdict* come from migration 0008

duplicate_plate_cases(id, earlier_session_id, later_session_id, plate,
                      earlier_checked BOOL, later_checked BOOL, opened_at,
                      outcome NULL, closed_by FK NULL, closed_at,
                      UNIQUE(earlier_session_id, later_session_id))
-- two sessions that carry one plate (FR-4.14); no foreign key on the session
--   columns, so that two gates never wait for each other's rows
-- *_checked: a person has looked at that vehicle, so the case no longer holds it
-- outcome ∈ ('stale_session','misread','copied_plate','both_right'): what was
--   found; empty while the case is open, and when no person decided it
-- the table comes from migration 0008

recognitions(id, created_at, origin, uploaded_by FK NULL, image_ref,
             original_name, model_set, analysis JSONB, embeddings BYTEA,
             subject_vehicle NULL, subject_plate NULL,
             plate_norm, plate_conf, vehicle_class, vehicle_type, color,
             label_plate, label_line_type, label_class, label_type,
             label_color, label_unusable BOOL, labelled_by FK NULL,
             labelled_at,
             sent_gate_id, sent_direction, sent_event_id, sent_session_id)
-- one photo and the recognizer's full AnalyzeResult: an upload (FR-3.11) or a
--   gate camera's (FR-4.15); the fields of the vehicle and plate it is judged
--   on are copied out for filtering
-- origin ∈ ('camera','upload'); uploaded_by and original_name are empty for a
--   camera's photo
-- subject_vehicle, subject_plate: which of the analysis' vehicles and plates
--   the gate chose (FR-4.16); empty for an upload that was not sent to a gate,
--   and when the gate could choose none
-- embeddings: each vehicle's SigLIP 2 embedding, never sent to the browser
-- label_*: the confirmed truth, the data of measured confidence (FR-3.12)
-- sent_*: where it went when sent to a gate (FR-4.10); for a camera's photo, its
--   own gate and event. A partial unique index on sent_event_id gives one event
--   one camera photo, however often the gate sends it
-- the table comes from migration 0006, the sent_* columns from 0007, origin and
--   subject_* from 0009

recognition_settings(id = 1, values JSONB, updated_at, updated_by FK NULL)
-- one row: the read and high thresholds, the quality and appearance
--   thresholds, the switches require_plate_on_vehicle and
--   motorbike_similarity_hold, and the streak alert's numbers; editable by
--   admins

fee_policy(id, name, vehicle_class, mode, is_active, currency DEFAULT 'VND',
           flat_fee, night_flat_fee, night_from, night_basis, curfew_at,
           overtime_block_minutes, overtime_block_fee, overnight_fee,
           free_minutes, first_block_minutes, first_block_fee,
           additional_block_minutes, additional_block_fee, daily_cap)
-- one active policy per vehicle_class; mode ∈ ('flat','block')
-- flat: a per-visit fee, a night rate, curfew overtime and an overnight flat fee
-- block: the original per-hour columns, retained

gate_status(gate_id PK, barrier, online BOOL, last_action, last_reason,
            updated_at)
-- the latest retained barrier status per gate, for the dashboard's gate strip

audit_log(id, ts, user_id FK, action, entity, entity_id, detail JSONB, ip)

alerts(id, ts, severity, kind, entity, entity_id, message,
       acknowledged_by FK NULL, acknowledged_at)
```

### 4.2 Hypertables (TimescaleDB)

```sql
slot_events(ts, slot_id, state, fill_ratio, distance_mm, source,
            confidence, node_id, event_id, sim BOOL)
SELECT create_hypertable('slot_events','ts');
CREATE INDEX ON slot_events (slot_id, ts DESC);
CREATE INDEX ON slot_events (source, ts DESC);
-- source ∈ ('camera','ultrasonic','manual','ground_truth')
-- ⚠️ AD-3: the two sensing sources BOTH write here. Neither overwrites the
--    other. This table is what makes requirement #5 a SQL query.

sensor_readings(ts, node_id, slot_id, sensor_index, distance_mm,
                raw_state, sim BOOL)
SELECT create_hypertable('sensor_readings','ts');

detections(ts, gate_id, session_id, plate_text, plate_conf,
           vehicle_type, type_conf, color_name, color_hex,
           bbox JSONB, image_ref, sim BOOL,
           origin, recognition_id NULL, plate_issues JSONB)
-- origin ∈ ('camera','upload'); recognition_id: the photo it came from, an
--   upload or a gate camera's, a plain integer with no foreign key; empty for
--   an event a node read itself
-- plate_issues: why the plate could not be read, as the GateEvent said, any of
--   ('no_plate','plate_too_small','plate_blurry','plate_too_dark',
--    'plate_overexposed','plate_tilted','plate_not_on_vehicle',
--    'several_plates','inference_failed')
SELECT create_hypertable('detections','ts');

node_health(ts, node_id, online, cpu_pct, mem_pct, temp_c, rssi, fw_version)
SELECT create_hypertable('node_health','ts');
```

**Retention policies:** `sensor_readings` 30 days, `node_health` 30 days, `slot_events` 1 year, `detections` 1 year. `sessions` never.

**Compression:** `slot_events` rows older than 7 days (migration `0010`), segmented by `slot_id, source`, ordered by `ts DESC, event_id`. They are read, inserted and deleted like any other row. The other tables are small enough without it (§4.3).

**Continuous aggregates:** hourly occupancy per zone, hourly entries/exits, daily average dwell time. Build them in Phase 5, not before.

### 4.3 Volume sanity check

The lot's 60 bays × 2 sources × 1 event / 2 s = 5 184 000 rows/day worst case if every tick is emitted (60 × 2 × 43 200 ticks). **Only emit on state change plus a 60 s keep-alive**, which cuts this to 9 884 `slot_events` rows an hour, about 237 000 a day, for a simulated lot that runs day and night (73 hours with traffic in the 14 days before 2026-12-26).

| Table | Kept | Bytes a row, with indexes | A year |
|---|---|---|---|
| `slot_events`, not compressed | 1 year | 330 | 28.6 GB |
| `slot_events`, compressed after 7 days | 1 year | 32 once compressed | 3.8 GB |
| `detections` | 1 year | 390 | 1.9 GB |
| `sessions` | always | 640 | 1.6 GB |
| `node_health` | 30 days | 247 | 1.5 GB |
| `sensor_readings` | 30 days | 259 | 1.2 GB |

With the compression a year takes 9.9 GB of NFR-7's 20; without it 34.7 GB. A chunk holds 7 days, so up to 14 days stay uncompressed, and the 3.8 GB count them. Storing only the changes would drop the 44 % of the rows that repeat a state and still leave 22 GB. Emitting every tick is the single easiest way to make this database unmanageable — do not do it.

---

## 5. MQTT topic tree and payloads

```
spl/v1/gate/{gate_id}/event          edge→srv  QoS1        entry/exit detections
spl/v1/gate/{gate_id}/card           edge→srv  QoS1        RFID UID read
spl/v1/gate/{gate_id}/cmd            srv→edge  QoS1        open/close/hold
spl/v1/gate/{gate_id}/status         edge→srv  QoS1 RET    barrier + LWT
spl/v1/zone/{zone_id}/slots          edge→srv  QoS1        batch slot states
spl/v1/zone/{zone_id}/config         srv→edge  QoS1 RET    polygons + thresholds, hot reload
spl/v1/slot/{slot_code}/state        srv→all   QoS1 RET    canonical slot state
spl/v1/sensor/{node_id}/readings     edge→srv  QoS1        bay states with raw distances
spl/v1/node/{node_id}/health         edge→srv  QoS1 RET    heartbeat, LWT payload
spl/v1/node/{node_id}/cmd            srv→edge  QoS1        restart / reload_config / identify
spl/v1/board/{board_id}/display      srv→edge  QoS1 RET    what the board shows
```

`{zone_id}` is the zone's integer id; `{slot_code}` is a slot code such as `M1-01`.

**A gate whose config has `sends_images`** posts its photo to `POST /api/internal/gates/{id}/captures` (§6.1) instead of publishing `…/event`. The platform reads the photo and makes the same `GateEvent` from it. An `…/event` message from such a gate is dropped, and the backend logs a warning, so that one vehicle never gives two events. Its `card`, `cmd` and `status` topics do not change.

**What outlasts a restart** (NFR-5). The backend's session at the broker is a lasting one (`clean_session=False`). While the backend is away the broker keeps its QoS 1 messages, up to 1 000, about seven minutes of a busy lot. The backend acknowledges a message only once it has handled it, so one it was handling when it stopped comes again; `event_id` keeps it from counting twice. While the database is away the backend can store nothing, so it leaves the broker without acknowledging and tries again every second; the events wait at the broker as if the backend itself were away. It subscribes to `…/event`, `…/slots` and `…/readings` at QoS 1, and to the rest at QoS 0:
- a card tap is a request made now. Answered minutes later it would open the barrier for somebody else, so a tap made while the platform is away is lost and the driver taps again;
- `…/status` and `…/health` are retained, so the latest is replayed when the backend subscribes. Old heartbeats would only crowd the queue.

Every node registers an **LWT** on `spl/v1/node/{node_id}/health` with `{"online": false}`, and publishes its heartbeat there, retained, every 5 s. The health service:
- marks a node offline once its heartbeat has been silent for `NODE_OFFLINE_AFTER_S` (18 s), and flips its slots to `UNKNOWN`, inside the 30 s of FR-5.7;
- applies an LWT at once. An LWT carries no `ts`, so it is never compared with `last_seen` and never moves it;
- never lets a heartbeat the broker **replays** from its retained copy (the MQTT retain flag is set) bring a node online, since it proves only that the node was alive once. A replayed LWT is still applied;
- leaves a retired node retired, whatever it publishes.

A heartbeat's `ts` is UTC with an offset, from a synchronised clock; a `ts` without an offset is read as UTC. `last_seen` is that node-clock time, so a node whose clock runs more than `NODE_OFFLINE_AFTER_S` behind is swept offline while it is alive.

### 5.1 Payload examples

```jsonc
// spl/v1/gate/gate-moto-in/event
{
  "event_id": "0192f0c1-...", "schema_version": 1,
  "node_id": "gate-moto-in", "ts": "2026-09-07T08:14:22.310Z", "sim": false,
  "direction": "entry",
  "plate_text": "59F1-234.56", "plate_norm": "59F123456", "plate_conf": 0.94,
  "plate_line_type": "single",           // "single" | "double"
  "plate_bg_class": "white",
  "vehicle_type": "scooter", "vehicle_class": "motorbike", "type_conf": 0.88,
  "color_name": "silver", "color_hex": "#B7BCC0", "color_conf": 0.81,
  "image_ref": "s3://spl/2026/09/07/gate-moto-in/0192f0c1.jpg",
  "plate_crop_ref": "s3://spl/2026/09/07/gate-moto-in/0192f0c1_plate.jpg",
  "needs_review": false
}

// spl/v1/gate/gate-moto-in/card
{ "event_id":"…", "node_id":"gate-moto-in", "ts":"…", "sim":false,
  "card_uid": "04A2B7C1", "direction": "entry",
  "session_id": null }   // set only when the node knows the PENDING session's id

// spl/v1/gate/gate-moto-in/cmd   (server → edge)
{ "event_id":"…", "ts":"…", "action":"open",
  "reason":"session_opened", "auto_close_s":15, "session_id":4821 }

// spl/v1/zone/1/slots   (zone 1 is finger M1)
{ "event_id":"…", "node_id":"zone-m-1", "ts":"…", "sim":false,
  "source":"camera", "inference_ms": 1180,
  "slots":[ {"slot_id":"M1-01","state":"occupied","fill_ratio":0.72,"confidence":0.91},
            {"slot_id":"M1-02","state":"free","fill_ratio":0.04,"confidence":0.95} ] }

// spl/v1/sensor/sonar-m1/readings
{ "event_id":"…", "node_id":"sonar-m1", "ts":"…", "sim":false,
  "readings":[ {"slot_id":"M1-01","sensor_index":0,"distance_mm":1302,"raw_state":"occupied"},
               {"slot_id":"M1-02","sensor_index":1,"distance_mm":2398,"raw_state":"free"} ] }

// spl/v1/node/zone-m-1/health   (retained; LWT sets online:false)
{ "node_id":"zone-m-1","ts":"…","online":true,"fw_version":"1.2.0",
  "cpu_pct":41.2,"mem_pct":58.0,"temp_c":56.1,"rssi":-58,"uptime_s":83421 }
```

### 5.2 Broker security

- One MQTT user per node, password in `mosquitto/passwd`.
- ACL: a gate node may publish only to `spl/v1/gate/{its own id}/#` and subscribe only to its own `cmd`. A sonar node cannot publish to a zone topic. Write the ACL file explicitly; do not use a wildcard allow.
- `allow_anonymous false`.
- TLS on port 8883 is a Phase-7 nice-to-have; plain 1883 on an isolated LAN is acceptable for the pilot, but say so in the report rather than pretending it is secure.

---

## 6. Backend services

| Service | Responsibility |
|---|---|
| `ingestor` | Subscribe to all edge topics. Validate against `sp_schemas`. Deduplicate on `event_id` (Redis SETNX, 10 min TTL). Write to DB. Publish to Redis pub/sub for WS fan-out. |
| `session_engine` | PENDING creation, card binding with `DUPLICATE_CARD`/`CARD_BLOCKED` checks, 60 s abandonment sweep, exit lookup, close, force-close. The exit decision of FR-4.5 (`session_rules.exit_decision`): hold on a differing or unreadable plate, a clearly different vehicle, or a plate that another vehicle inside carries too; open and flag on an outage or a vehicle that may differ. A tap without a photo is refused with `VEHICLE_HELD` while another vehicle is held at that exit and nobody has answered for it, and a `card_while_held` alert names that vehicle. At an entry whose camera sends photos, a session that opens without an analysed photo raises `entry_camera_outage`. It also raises the plate, exit outage and streak alerts. Release of a held vehicle by an operator or the simulator (FR-4.13). Emits gate `cmd`. |
| `duplicate_plates` | Finds a second open session with the same plate at the card tap and when staff type or correct an entry plate, opens the case and raises one `duplicate_plate` alert. Settles the case when both vehicles are checked, one is marked as wrong, a plate is corrected, or the vehicle that is not in the lot is closed (FR-4.14). |
| `gate_capture` | Takes a gate camera's photo: checks and stores it as an upload is stored, has the recognizer read it for at most `GATE_ANALYSIS_TIMEOUT_S` (5 s), and passes the `GateEvent` to `session_engine`. Photos of one gate are handled one at a time. A photo that was not analysed in time still makes an event, with the issue `inference_failed` (FR-4.15). |
| `gate_subject` | Chooses the vehicle and the plate a gate's photo is about, by the lane's class and the gate's `capture_zone` (FR-4.16). A pure function; send-to-gate uses it too. |
| `gate_taps` | Holds a card tap that came before its photo, until the photo has been read, for `GATE_CAPTURE_GRACE_S` (5 s) when none has begun and 20 s in all. Waiting taps are kept in memory, and the taps of the whole lot are judged one at a time (FR-4.15). |
| `send_to_gate` | Turns an analysed upload into a `GateEvent` (and a `CardEvent` when a card UID is given) and passes it through the same ingest path as a camera's; refuses a gate a simulator drives (FR-4.10). |
| `recognizer` | A separate service (`platform/recognizer/`), on the compose network only, with no published port. FastAPI with onnxruntime on the CPU: `POST /v1/analyze` measures vehicles, plates, plate text, body type, colour, the view and the image-quality values; the backend judges them (`recognition_rules`), so thresholds change without a restart. Its models are pinned by `models/manifest.json`, and it refuses to start on a missing file or a hash mismatch. The platform runs without it. An upload is refused with 503 while it is down; a gate's photo is kept and judged as one that was not analysed. |
| `availability` | Maintain the live snapshot in Redis: total/free/occupied/unknown per zone and overall, derived **only** from `slot_state`. Publish `spl/v1/board/{id}/display` on change. |
| `linker` | On FREE→OCCUPIED, find sessions that opened 5–120 s ago; link with `high`/`low` confidence per doc `01` §5.3. |
| `fee` | Compute fee from `fee_policy` and duration. Pure function, unit-tested. |
| `health` | Heartbeat/LWT → `nodes.online`; on offline, flip that node's slots to `UNKNOWN` and raise an alert. |

### 6.1 API surface

**Public (no auth, data-minimised — FR-9.7):**
```
GET  /api/public/availability
     → { total, free, occupied, unknown,
         zones:[{id,name,label,accepts,total,free,occupied,unknown}],
         classes:[{vehicle_class,total,free,occupied,unknown}],
         slots:[{code,state}],                 // NO plate, NO session
         updated_at, stale:false }
GET  /api/public/lot-plan                      // static geometry for the board
     → { bounds, zones:[{id,label,accepts}],
         slots:[{code,zone_id,accepts,map_polygon}],
         gates:[{label,direction,accepts,map_xy}],
         features:[{kind,label,polygon}] }     // NO state, NO node id
WS   /ws/public/availability                   // the availability payload on change
```

**Admin (JWT):**
```
POST   /api/v1/auth/login | refresh | logout
GET    /api/v1/sessions?from&to&status&plate&card&type&color&flag&page
GET    /api/v1/sessions/{id}
PATCH  /api/v1/sessions/{id}          # correct plate, resolve review, force-close
GET    /api/v1/sessions/review         # needs review, flagged, held, or on a plate that
                                       #   is already inside; held first
GET    /api/v1/sessions/held           # held at the exit, the longest held first
POST   /api/v1/sessions/{id}/release   # "right vehicle": opens a held barrier; records the approver
POST   /api/v1/sessions/{id}/exit-verdict       # right_vehicle | wrong_vehicle | null (undo) + note;
                                       #   opens nothing. right_vehicle answers 409 while the
                                       #   vehicle is held (release it) or parked (duplicate-checked)
POST   /api/v1/sessions/{id}/duplicate-checked  # this vehicle of a duplicate-plate case was checked
POST   /api/v1/recognitions            # upload a photo → RecognitionOut
GET    /api/v1/recognitions?labelled&level&vehicle_class&date_from&date_to&model_set&origin&page
                                       # origin=upload (default) | camera
GET    /api/v1/recognitions/{id} | /{id}/image
PATCH  /api/v1/recognitions/{id}/label        # confirm or correct; audited
POST   /api/v1/recognitions/{id}/send-to-gate # as if the gate's camera took it
POST   /api/v1/recognitions/compare           # two ids → CompareOut
GET    /api/v1/recognitions/stats?model_set&date_from&date_to&origin   # measured confidence (FR-3.12)
GET    /api/v1/recognitions/gate-checks?date_from&date_to   # what operators answered (FR-4.17)
GET    /api/v1/settings/recognition | PUT     # thresholds; PUT is admin-only
GET    /api/v1/vehicles?q=&page
GET    /api/v1/vehicles/{id}/sessions
GET    /api/v1/zones | POST | PATCH  # accepts: the zone's class
GET    /api/v1/zones/{id}/frame       # live JPEG for the calibration editor
GET    /api/v1/slots | POST | PATCH | DELETE   # polygon, map_polygon, primary_source
GET    /api/v1/slots/{id}/history?from&to&source
GET    /api/v1/cards | POST | PATCH   # block / unblock / mark lost
PUT    /api/v1/cards/{uid}/registration   # bind a registered tag to a vehicle
DELETE /api/v1/cards/{uid}/registration   # make it a guest card again
GET    /api/v1/lot-map                    # the lot plan with state and both sources
GET    /api/v1/settings/fee_policy | POST | PATCH /{id}   # one active policy per class
GET    /api/v1/settings/fee_quote | POST  # what a stay would cost, for the editor
POST   /api/v1/gates/{id}/open        # audited manual override
POST   /api/v1/gates/{id}/close
GET    /api/v1/nodes | POST /api/v1/nodes/{id}/restart | retire | restore
GET    /api/v1/stats/occupancy?bucket=1h&from&to&zone
GET    /api/v1/stats/traffic?bucket=1h&from&to
GET    /api/v1/stats/dwell?from&to
GET    /api/v1/stats/distribution?dim=type|color
GET    /api/v1/evaluation/metrics?from&to&include_sim&settle_s   # accuracy per source
GET    /api/v1/evaluation/disagreements?from&to
POST   /api/v1/evaluation/ground_truth           # operator marks true state
GET    /api/v1/export/{sessions|slot_events|sensor_readings}.csv?from&to&source
GET    /api/v1/alerts | POST /api/v1/alerts/{id}/ack
GET    /api/v1/audit?from&to&user
WS     /ws/admin                                  # all live events
```

**Internal (bearer `SIM_CONTROL_TOKEN`, not in the OpenAPI document; 404 when the token is unset):**
```
POST   /api/internal/sim/reset        # retire the previous simulator run's sessions
POST   /api/internal/sim/release      # the simulated guard releases its own held vehicle
POST   /api/internal/sim/ground_truth # a simulator's ground truth, stored sim=true
```

**Internal, for a gate's camera (bearer: that gate's own token; not in the OpenAPI document; 404 when `GATE_CAPTURE_SECRET` is unset):**
```
POST   /api/internal/gates/{gate_id}/captures
       multipart: image (JPEG, PNG or WebP, up to 15 MB and 50 megapixels),
                  event_id (UUID), sim ("true" | "false", default false)
       → { event_id, session_id }
```
- The token is the hex HMAC-SHA256 of the gate id under `GATE_CAPTURE_SECRET`, so a token of one gate does not work at another. `scripts.gate_camera token` prints it (`platform/README.md`).
- The answer comes after the photo has been read. At an entry, `session_id` is the session the photo made. It is null at an exit, where the card tap decides, and for a second photo of the vehicle that just went in, which makes no session.
- The same `event_id` sent again gets the same answer and changes nothing, so a gate may repeat a post that failed.
- Refusals: 401 for a wrong token; 404 for an unknown or retired gate; 409 for a gate that is not set to send photos, a gate a simulator drives, or an `event_id` used at another gate; 408 when the body takes longer than 10 s; 413 and 415 for a picture that is too large or of another format; 422 for an unusable form or a gate without a direction. A refused photo makes no event.
- The photo's time is the moment its upload reached the platform. The card tap's time comes from the node, so the node's clock must be synchronised (`platform/README.md`).

---

## 7. Frontend — Admin view

Route group `(admin)`, authenticated, dark/light aware, sidebar navigation.

### 7.1 `/admin` — Live Overview
- **KPI row (9 tiles):** Total slots · Free · Motorbike free · Car free · Occupied · Unknown · Occupancy % · Vehicles inside · Revenue today.
- **Lot plan:** the whole lot drawn in metres from each slot's `map_polygon`, with the plazas, the roads, the one-way lane and the gates (`GET /api/v1/lot-map`). Green = free, red = occupied, grey hatched = unknown. Click a slot → side sheet with its state history and both sources side by side.
- **Source toggle:** a segmented control `Camera | Ultrasonic | Both`. In `Both`, a slot where the two sources disagree is outlined in amber. *This one control is the most compelling live demo of your whole comparison study — build it.*
- **Gate strip:** for each gate, its barrier state and last update, an online badge, and manual open/close buttons (role-gated).
- **Activity ticker:** the last 20 session events, gate rejections and alerts, streaming over WS.
- **Node health strip:** one chip per node that is not retired, green (online), red (offline) or grey (not seen yet), with last-seen age.
- **Alert banner:** unacknowledged alerts; operators and admins acknowledge one with a button.
- **Held at exit:** shown only while a vehicle is held at an exit barrier (FR-4.5), the longest held first. Each card shows the entry and exit captures side by side, both plates with their readability and reasons, the appearance verdict with a "Why:" line, the hold reason and how long it has been held. The reasons are "Plates differ", "Plate unreadable", "Vehicle looks different" and "Plate already inside". An operator has two buttons (FR-4.13, FR-4.17): **Right vehicle: open** releases the vehicle, with an optional note and exit plate, and **Wrong vehicle: keep closed** records that answer and opens nothing. After "Wrong vehicle" the card shows the badge "Wrong vehicle", **Undo**, and **Open with a note**, which needs a note. On a duplicate plate the card links to the other session and asks the operator to compare the registration papers. It refreshes on the `session_held`, `session_answered`, `duplicate_plate` and `session_closed` events.

### 7.2 `/admin/sessions` — Entry/exit history
Table columns: thumbnail · plate (display form) · type · colour swatch + name · card UID · entry time · exit time · duration · fee · slot · flags (`needs_review`, `mismatch`, `sim`).
Filters: date range, status, plate contains, card, type, colour, flags-only. Server-side pagination. CSV export of the current filter. Row click → detail drawer with entry and exit images side by side and the full event timeline.

### 7.3 `/admin/review` — Review queue
Only `needs_review` or `mismatch_flag` sessions, plus held ones and those on a plate that is already inside. Large plate crop, an editable text field pre-filled with the OCR guess, keyboard-first (`Enter` = confirm, `↓` = next). A session whose registered tag belongs to another plate shows a "tag on another vehicle" badge; it reads the stored verdict (`sessions.tag_mismatch`), and correcting `plate_in` recomputes it. Every correction writes to `audit_log` and **keeps the original OCR value** so you can measure how often the model was wrong.

Since plan 4: the "Held at exit" panel of §7.1 sits at the top, and held sessions lead the queue, where Confirm is disabled because it opens no barrier: **Right vehicle: open** does, or **Open with a note** after "Wrong vehicle". An unreadable entry plate shows an "entry plate unreadable" badge with its reasons, and a plate typed here makes the entry readable (FR-4.12). The current session is tracked by id, so a hold or a release elsewhere never changes the session on screen; after an operator clicks a queue item, Skip or Confirm, focus returns to the plate field, unless the operator has moved it elsewhere meanwhile, so the next `Enter` confirms the session on screen. The queue's `Enter` and `↓` act only on the plate field and the page itself: on a button, a link or another field the key is that element's own.

Since plan 5: a session on a plate that another vehicle inside carries too shows the badge "Plate already inside" (FR-4.14). While that vehicle is parked, the operator goes to its bay and answers with **Checked: right vehicle** or **Wrong vehicle**, or presses **Not in the lot: close this session**, which closes the session after a second click, charges its fee and opens no barrier. A session that left with a warning can still be answered with **Right vehicle** or **Wrong vehicle**; this only records the answer (FR-4.17).

### 7.4 `/admin/vehicles`
Searchable registry by plate. Per-vehicle: visit count, first/last seen, type, colour, full visit history, and a flag if the type/colour has ever been inconsistent across visits (a useful data-quality signal).

### 7.5 `/admin/zones` — Calibration editor
The important one.
- Live frame from `GET /api/v1/zones/{id}/frame` as the canvas background.
- Draw a polygon by clicking points; close with double-click. To adjust a slot's polygon, select it and draw it again. Assign a slot code, a sonar node + index, and a `primary_source`.
- Overlay the current fill_ratio on each polygon as a translucent fill, so the operator sees immediately whether the polygon is well-placed.
- **Zone card.** Sets the zone's vehicle class, which its slots take; while the zone has active slots the select is locked and says why. A new zone is created with a name and a class.
- **Plan position.** Places the selected slot on the lot plan as a `map_polygon` in metres, inside the bounding box of the lot's plazas, roads, aisles and lane (a point outside it is refused with 422), or clears it.
- Save → `PATCH /api/v1/slots` → backend publishes a config-changed message → the zone node reloads polygons **without restarting** (FR-5.2).

### 7.6 `/admin/devices`
Node table: id, kind, state, last seen, firmware, IP, CPU, memory, temperature, RSSI, restart button; a row opens CPU, memory, temperature and RSSI sparklines over the last 24 h. A node is in one of four states: **online**, **offline**, **not seen yet** (it has never sent a heartbeat, and is not counted as offline) and **retired**. Offline nodes are at the top; retired nodes are hidden behind a "Show retired" toggle. Admins can retire a node no zone or active slot uses, and restore it; the health history is kept either way.

### 7.7 `/admin/analytics`
- Occupancy over time (area chart, `time_bucket`), selectable range and zone.
- Peak-hour heatmap: day-of-week × hour-of-day, cell = average occupancy.
- Entries/exits per hour (grouped bars).
- Dwell-time distribution (histogram) and median.
- Vehicle type distribution (bar) and colour distribution (bar, using real `color_hex` as the bar fill — small touch, looks great).
- Turnover rate per slot: which slots are used most. Useful and nobody expects it.

### 7.8 `/admin/comparison` — the FR-10 page
- Period selector and source selector.
- Two confusion matrices side by side (camera vs ground truth, ultrasonic vs ground truth).
- Metric table: accuracy, precision, recall, F1, per source, split by day/night.
- Latency distribution: box plot per source.
- Disagreement timeline: a horizontal strip per slot over time, coloured where the sources disagree; click a disagreement → the frame, the distance reading and the ground truth at that moment.
- Threshold sweep: accuracy vs `T_occupied`, computed from stored `fill_ratio` values. Because you stored the ratio, this needs no re-run.
- Cost/scalability calculator: inputs (number of slots, cost per sensor, cost per camera, slots per camera, labour hours per unit) → the two cost curves plotted together. Hard-code nothing; let the report author change assumptions live.

### 7.9 `/admin/settings`
Fee policy editor, retention settings, thresholds (`T_occupied`, `T_free`, tick interval, sonar mount height per slot) pushed to nodes as config, users and roles, audit log viewer. A **Recognition** section holds the recognition thresholds (`GET`/`PUT /api/v1/settings/recognition`): read and high levels per field, the image-quality thresholds, the appearance thresholds and the streak alert's numbers, with two switches: "Require the plate to be on a vehicle" (`require_plate_on_vehicle`, on, FR-4.16; when it is off a loose plate is accepted, and with no vehicle to compare the exit opens without a flag) and "Hold motorbikes on low similarity" (`motorbike_similarity_hold`, off, FR-4.11); editable by admins, read-only for operators, and not shown to viewers.

### 7.10 `/admin/cards`
Card inventory: UID, kind, status, the vehicle a registered tag belongs to. Operators block a card or mark it lost (FR-2.3), and register a tag to a vehicle by plate or unregister it (FR-2.6). A change that would disturb a session in progress is refused (409), and the page shows the API's reason.

### 7.11 `/admin/recognition`
"Recognition" in the navigation (FR-3.11 to FR-3.13, FR-4.10, FR-4.17). Three tabs, with the history inside the first:
- **Analyze.** Upload a photo by drag and drop, paste or the file picker. The image is drawn with its vehicle and plate boxes; the main vehicle's panel shows the plate laid out on one or two lines like the real plate, car or motorbike, a car's body type with its top three, and the colour with a swatch, each with its confidence, level badge, reasons and measured-confidence line. A checklist gives every quality check with its value, threshold and a plain sentence. Other vehicles are tabs. Actions: confirm or correct (Enter confirms; "unusable image" is an option), send as gate camera (a gate picker showing each gate's direction, and an optional card UID, then a link to the session or the reason it is held), and compare with another image.
- **Compare.** Two images side by side: the plate comparison, the class, type and colour agreement, the similarity and verdict, and the sentence the exit decision would give, image A as the entry and B as the exit. Only uploads can be chosen.
- **Evaluate.** The measured confidence of FR-3.12, with a model-version filter; a note above it says these figures are not FR-3.1's. "Photos from" switches between uploads and gate cameras; the two are never added together. The **Gate checks** card below shows FR-4.17's table: for each check and class, how many vehicles were held or warned about, the operators' answers, the share of false alarms with its interval, and the median hold. Gate cameras and uploads sent to a gate are separate groups.
- **History** (in Analyze). Recent uploads with filters, labelled and unlabelled marked. "Photos from" also shows the photos of the gate cameras, with their gate. A gate's photo is confirmed or corrected like an upload, with a thicker frame around the vehicle and the plate it was judged on; it cannot be sent to a gate again.

---

## 8. Frontend — Public User view (`/board`)

This is the screen at the entrance. Different constraints from everything else: read at distance, unattended, never lies.

### 8.1 Layout (1920×1080 landscape, also 1080×1920 portrait)

Landscape: one counter per vehicle class on the left, the lot plan on the right.

```
┌────────────────────────────────────────────────────────────┐
│  BÃI ĐỖ XE THÔNG MINH · SMART PARKING          08:14:22    │  ← header 8%
├─────────────────────────┬──────────────────────────────────┤
│ XE MÁY · CÒN TRỐNG      │                                  │
│ MOTORBIKES · AVAILABLE  │  lot plan: plazas and gates,     │
│  ██  ██                 │  roads, fingers M1–M5 and rows   │
│  ██  ██   / 50          │  C1–C2, every bay free, occupied │  ← counters and plan 85%
├─────────────────────────┤  or unknown; each finger         │     each count ≥ 320px
│ Ô TÔ · CÒN TRỐNG        │  labelled with its free count    │
│ CARS · AVAILABLE        │  ("M2" over "7/10")              │
│  ██  ██   / 10          │                                  │
│ +2 chưa xác định        │                                  │
├─────────────────────────┴──────────────────────────────────┤
│  Cập nhật · updated 2 s ago                                │  ← footer 7%
└────────────────────────────────────────────────────────────┘
```

Portrait: the counters stack above the plan instead of beside it. Each counter puts its count
beside its two label lines and its total, so the plan keeps as much height as possible.

```
┌──────────────────────────────────┐
│ BÃI ĐỖ XE THÔNG MINH   08:14:22  │  ← header 8%
│ · SMART PARKING                  │
├──────────────────────────────────┤
│ ██ ██  XE MÁY · CÒN TRỐNG        │
│ ██ ██  MOTORBIKES · AVAILABLE    │
│ ██ ██  / 50                      │
│ ██ ██  Ô TÔ · CÒN TRỐNG          │  ← counters and plan 85%
│ ██ ██  CARS · AVAILABLE          │     each count ≥ 320px
│ ██ ██  / 10                      │
│ +2 chưa xác định                 │
│                                  │
│             lot plan             │
│                                  │
├──────────────────────────────────┤
│ Cập nhật · updated 2 s ago       │  ← footer 7%
└──────────────────────────────────┘
```

- **Sizes.** Every size is in `vmin`, so both kiosk orientations get the same counters and any
  other screen a proportional copy. Each count is `30vmin`: 324 px at both 1920×1080 and
  1080×1920.
- **Per-zone breakdown.** It is on the plan: each finger's and car row's label carries
  its free count.
- **The plan is read-only.** It shows no slot codes and takes no input. Its labels are drawn at
  2.4× their `/admin` size, each on two lines, so the smallest (a gate's) stays above 32 px on
  both screens: about 35 px at 1920×1080 and 33 px at 1080×1920. Each zone's label
  stands at its outer end, away from the road. Each gate reads `Vào` over `In` (or `Ra` over
  `Out`), with a car or motorbike pictogram in its lane.
- **The phone variant (§8.3)** stacks everything and may use smaller type.

### 8.2 Rules
| Rule | Implementation |
|---|---|
| Readable from 15 m | Each vehicle class's free count ≥ 320 px (its font size) at both kiosk resolutions (FR-9.2); nothing below 32 px anywhere on the page |
| Contrast ≥ 7:1 | Near-black background `#0A0E14`; free count `#22C55E` (8.5:1); FULL state white on `#991B1B` (8.3:1), with all text on the red full white; secondary text 70% white (9.6:1); stale and unknown grey `#A1ADC0` (7.7:1 on a class panel, 8.5:1 on the ground). |
| Bilingual | Vietnamese primary, English secondary, on one line each: a counter reads `XE MÁY · CÒN TRỐNG` over `MOTORBIKES · AVAILABLE`. The plan's gate captions follow the same rule (`Vào` over `In`, `Ra` over `Out`), and the vehicle class is a pictogram rather than words |
| FULL state | **Per class:** when a class has no free bay and no unknown one, on fresh data, its counter turns red and reads `HẾT CHỖ` / `FULL`. **Whole lot:** when every class is full, the whole viewport turns red — unmissable from the approach road. Unknown bays or stale data never show FULL. |
| Freshness | `updated N s ago` always visible. At > 30 s, the number desaturates to grey and a `ĐANG CẬP NHẬT / UPDATING` chip appears. **Never show a confident number over stale data.** |
| Unknown slots | Rendered as `▨` grey hatch and **subtracted from the free count**, never counted as free. Show `+N chưa xác định` when any exist. |
| Transport | WebSocket `/ws/public/availability`; on disconnect, exponential-backoff reconnect **and** a 10 s polling fallback to `GET /api/public/availability` |
| Kiosk safety | `overflow: hidden`, no scrollbars, no focusable elements, `cursor: none`, self-reload every 6 h, service worker caches the shell so a backend restart shows the last state rather than a browser error page |
| Zero PII | The endpoint returns counts and slot states only. No plate, no card, no session. Verify this in a test. |
| Animation | Count changes animate over 400 ms; nothing else moves. Motion attracts the eye — spend it only on the number that changed. |
| Dark only | The board is always dark. Do not inherit the admin theme switcher. |

### 8.3 Driver mobile variant
Same route with a responsive breakpoint: stacked layout, free count still dominant, plus a "last updated" line. Reachable from a QR code on the physical board. No extra endpoint.

---

## 9. Phases and Definition of Done

### Phase 0 — Scaffold
Build: repo layout, `docker-compose.yml` (mosquitto, postgres+timescale, redis, backend, frontend), `.env.example`, `shared/sp_schemas` with all §5 models, Alembic init, CI job for schema/type generation.

**DoD**
- [ ] `docker compose up` on a clean machine → all services healthy
- [ ] `GET /health` returns 200; `GET /docs` renders
- [ ] `npx openapi-typescript` regenerates `types/api.d.ts` with no diff
- [ ] `mosquitto_sub -t 'spl/#'` connects with credentials and is refused without

### Phase 1 — Data model + ingestor + mock + board
Build: all tables and hypertables, the ingestor, the availability aggregator, the health service, `sim/mock_publisher.py` (the 60-bay lot of `lot_geometry.py` and `nodes.yaml`, realistic arrival/departure, both sources, occasional disagreement and occasional node dropout), public API + WS, `/board`.

**DoD**
- [ ] Mock publisher runs; `/board` shows a live changing count
- [ ] Kill the mock → within 30 s the board shows UNKNOWN slots and a stale banner
- [ ] `slot_events` contains rows from both `camera` and `ultrasonic` for the same slot
- [ ] `curl /api/public/availability | grep -i plate` returns nothing
- [ ] Board renders correctly at 1920×1080 and on a phone

### Phase 2 — Zone camera node
Build: `edge/zone_node` (frame grab, YOLO11n-seg ONNX, polygon fill-ratio, hysteresis + N-of-M, MQTT publish, config hot-reload, frame-health check), plus the calibration editor in the dashboard.

**DoD**
- [ ] Polygons drawn in the dashboard take effect within 10 s without a node restart
- [ ] A real (or simulated) car parking flips the slot within 5 s (p95 over 20 events)
- [ ] A pedestrian walking through a slot causes **zero** state changes
- [ ] Covering the lens → slots go UNKNOWN within 30 s
- [ ] `fill_ratio` is stored on every event

### Phase 3 — Gate node + session engine
Build: `edge/gate_node` (presence trigger, capture burst, ANPR + type + colour per doc `03`, RFID poll, barrier GPIO), session engine, entry and exit flows, review queue.

**DoD**
- [ ] Entry: presence → session PENDING → card → OPEN → barrier opens, all within 1.5 s of the card tap
- [ ] Killing the ANPR service still allows entry with `plate = UNKNOWN`, `needs_review = true` (FR-1.5)
- [ ] Presenting a card already in an OPEN session is rejected with `DUPLICATE_CARD`
- [ ] No card within 60 s → session `ABANDONED`
- [ ] Exit with a mismatched plate holds the barrier and shows both crops in the review queue
- [ ] Replaying the same MQTT event twice creates exactly one session (idempotency)

### Phase 4 — Ultrasonic node
Build: ESP32 firmware (round-robin 60 ms, median-of-5, hysteresis, MQTT, LWT, OTA optional), backend handling of the second source, `sensor_readings` ingestion.

**DoD**
- [ ] Full 10-sensor sweep completes in < 2 s (log the measured value)
- [ ] Simultaneous readings from adjacent sensors never occur (verified from timestamps)
- [ ] Unplug the node → its slots go UNKNOWN within 30 s via LWT
- [ ] Both sources visible for the same slot in the dashboard's `Both` mode
- [ ] Raw distance plotted over a park/leave event shows the expected step

### Phase 5 — Admin dashboard complete
Build: sessions, review, vehicles, devices, analytics (with continuous aggregates), settings, RBAC, audit log.

**DoD**
- [ ] A `viewer` account cannot open a barrier (403, and the button is not rendered)
- [ ] Every privileged action appears in the audit log with the actor
- [ ] Analytics queries return in < 1 s over 30 days of seeded data
- [ ] CSV export opens correctly in Excel with UTF-8 Vietnamese text

### Phase 6 — Simulation bridge
Build: the Unity simulation of the 60-bay lot in `sim/unity/` (doc `05` §4): generated lot data, vehicles on the mock's journeys, 60 virtual sonars and 7 virtual cameras on the real node ids, one MQTT connection per node with its will, `sim: true` on every payload; all evaluation queries exclude `sim = true` unless asked with `include_sim=true`. The mock and Unity guard against running together.

**DoD**
- [x] Unity drives the dashboard end to end with no hardware connected (plan 3's acceptance run, 2026-10)
- [x] Every simulated payload conforms to `sp_schemas` (`sim/unity/tools/verify_simbridge.py`, in the same run)
- [ ] `/api/v1/evaluation/metrics` returns identical results with the simulator running and stopped

### Phase 7 — Evaluation
Build: ground-truth capture, metrics endpoints, comparison page, `eval/` scripts that regenerate every report figure from the database.

**DoD**
- [ ] Confusion matrices for both sources over ≥ 1 000 observations
- [ ] Threshold sweep renders from stored `fill_ratio` with no re-inference
- [ ] `python eval/run_all.py` regenerates every figure from a fresh clone + DB dump

### Phase 8 — Recognition from uploads (plan 4)
Build: the training workspace `ml/` (datasets, the YOLO11n character detector, the SigLIP 2 body-type head, the reports, the ONNX export and its manifest), the `recognizer` service, the recognition page (§7.11), send-to-gate, the exit decision with holds and release (FR-4.5, FR-4.13), appearance matching, the held-vehicle panels and the simulated guard in the mock and Unity. Spec `docs/superpowers/specs/2026-11-24-vehicle-recognition-4-design.md`; doc `03` §9 records what was built.

**DoD**
- [x] Uploads analyse within the budget: p95 950 ms at 1080p and 1116 ms at 12 MP in the container (plan 4c's acceptance, 2026-11-26)
- [x] Send-to-gate drives the exit decision end to end for an unreadable entry left unfixed (held, R4), an entry plate typed by staff (R5) and a different-looking vehicle, which opened with a warning under plan 4's ruling P4 (plan 4d's acceptance, 2026-11-28); the unreadable-exit row is covered by the `db` tests. Since plan 5a a clearly different vehicle is held instead (ruling U3 of the plan 5 spec)
- [x] A held vehicle is released from the panel, and the approver is recorded (plan 4d's acceptance, 2026-11-28)
- [x] The simulated guard releases held vehicles in 60–120 s: in a 20-minute soak, 3 holds were released after 67, 98 and 116 s (2026-11-28)
- [ ] At least 30 of the user's own phone photos confirmed, with their measured confidence marked as phone photos
- [ ] FR-3.1 measured on ≥ 300 real gate images (needs the gate camera)

---

## 10. Instructions to Claude Code — working rules

1. **Contract first.** Before writing any handler, define its payload in `shared/sp_schemas`. If a field is not there, add it there — never inline a dict.
2. **Do not merge the two sources.** `slot_events` keeps both. Only `slot_state` collapses them, and only according to `slots.primary_source`. If you find yourself writing an `UPSERT` that lets one source overwrite the other in `slot_events`, stop — that breaks requirement #5.
3. **Fail safe, not silent.** Any uncertainty becomes `UNKNOWN` and is surfaced. Never hold a stale value and present it as current.
4. **Never let a model failure strand a driver.** Inference failure must still allow entry, and an exit with no capture opens on the card. A doubt is for a person to settle: a captured plate that differs or cannot be read, a clearly different vehicle, and a plate that another vehicle inside carries too hold the exit barrier until an operator has answered (FR-4.5); the last one holds it also without a capture. While a held vehicle waits for that answer, another card without a capture is refused at that exit.
5. **Idempotency everywhere.** Every MQTT handler deduplicates on `event_id`. QoS 1 is at-least-once.
6. **UTC in the database, `Asia/Ho_Chi_Minh` in the UI.** Store `timestamptz`, format at the edge of the system only.
7. **Vietnamese text is UTF-8 end to end.** Set the DB encoding, the CSV BOM, and the HTTP charset. Test with `Đỗ xe · Bãi đầy`.
8. **Config, not code.** Adding slot 11 is: draw a polygon, assign a sensor index. If it requires a code change, the design is wrong.
9. **Tests that matter:** fee calculation (pure function), the hysteresis state machine (table-driven), plate normalisation and the positional confusion corrector, session state transitions, the public endpoint's data minimisation. Skip testing framework glue.
10. **Seed data.** Ship `scripts/seed.py` producing 30 days of plausible sessions and slot events so the dashboard is never developed against an empty database.
11. **Ask rather than invent.** If a requirement in doc `02` is ambiguous, say which FR is ambiguous and what you assumed. Do not silently pick.

---

## 11. `docker-compose.yml` skeleton

```yaml
services:
  mosquitto:
    image: eclipse-mosquitto:2
    ports: ["1883:1883"]
    volumes:
      - ./mosquitto/mosquitto.conf:/mosquitto/config/mosquitto.conf:ro
      - ./mosquitto/passwd:/mosquitto/config/passwd:ro
      - ./mosquitto/acl:/mosquitto/config/acl:ro
      - mosquitto_data:/mosquitto/data

  db:
    image: timescale/timescaledb:latest-pg16
    environment:
      POSTGRES_DB: ${POSTGRES_DB}
      POSTGRES_USER: ${POSTGRES_USER}
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
    volumes: [pgdata:/var/lib/postgresql/data]
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U ${POSTGRES_USER}"]
      interval: 5s

  redis:
    image: redis:7-alpine
    command: ["redis-server", "--appendonly", "yes"]
    volumes: [redisdata:/data]

  backend:
    build: ./backend
    env_file: .env
    depends_on:
      db: { condition: service_healthy }
      redis: { condition: service_started }
      mosquitto: { condition: service_started }
    ports: ["8000:8000"]
    volumes: [media:/app/media]

  frontend:
    build: ./frontend
    environment:
      NEXT_PUBLIC_API_URL: http://backend:8000
    depends_on: [backend]
    ports: ["3000:3000"]

  recognizer:                       # Phase 8; no published port
    build: { context: ., dockerfile: recognizer/Dockerfile }
    environment:
      MODELS_DIR: /models
    volumes: ["./recognizer/models:/models:ro"]   # rebuilt by ml/, not in the image

volumes: { pgdata: , redisdata: , mosquitto_data: , media: }
```

---

## 12. First prompt to paste into Claude Code

```
Read docs/06-iot-platform-claude-code-guide.md, docs/02-requirements.md and
docs/01-system-overview.md in this repository.

Implement Phase 0 only, exactly as specified in §9 of the build guide:
- the repository layout in §2
- docker-compose.yml per §11
- shared/sp_schemas with every model in §5, using Pydantic v2, including the
  Envelope base class
- a FastAPI backend that boots, exposes /health and /docs, and connects to
  Mosquitto, Postgres and Redis
- a Next.js frontend that boots with an empty shell and the /board route stubbed
- the CI job that regenerates types/api.d.ts and the JSON Schemas and fails on
  a diff

Do not implement Phase 1. When Phase 0 is done, run every Phase 0 DoD check
and report the results. If anything in the spec is ambiguous, tell me which
section and what you assumed rather than guessing silently.
```

---

## Revision history

| Date | Plan | Sections | Change |
|---|---|---|---|
| 2026-09-17 | 2a (`docs/superpowers/specs/2026-09-15-lot-map-2a-design.md` §4.3, §12) | §8.1, §8.2 | The board became layout A for the 60-bay lot: one counter per vehicle class beside the lot plan, each count ≥ 320 px (FR-9.2). It replaced a single count over zone bars and a slot strip, which suited two zones of five slots but not two vehicle classes on a 60-bay plan. |
| 2026-09-19 | 2c-2 (`docs/superpowers/specs/2026-09-19-lot-plan-redesign-2c2-design.md` §4, §8) | §8.1, §8.2 | The plan's labels on the board drawn at 2.4× their `/admin` size; bilingual gate captions with a class pictogram; the FULL red and the stale grey changed for contrast, since `#EF4444` gave only 3.8:1 and `#94A3B8` only 6.8:1 on a panel. |
| 2026-10-04 | 2c-5 (`docs/superpowers/specs/2026-10-04-docs-amendments-2c5-design.md` §7) | §4.1, §4.3, §5, §5.1, §6.1, §7.1, §7.3, §7.5, §7.6, §7.10, §8, §9 | The data model, topics, routes and pages that plans 1 to 2c-4 added: vehicle classes, registered tags, per-class fee policies, the lot plan, the session's card facts and the node lifecycle. The health rules for retained heartbeats and LWTs. The volume check measured on the simulated lot. §8's dated notes moved to this table. §7.1 and §7.5 describe the pages as built: gate thumbnails, vertex dragging and the inference test button were never built and are no longer described. |
| 2026-10-05 | 3 (`docs/superpowers/specs/2026-10-05-unity-lot-simulation-3-design.md` §10) | §9 | Phase 6 describes the delivered Unity simulation of the 60-bay lot, and its DoD records what plan 3's acceptance run showed. |
| 2026-11-29 | 4e (`docs/superpowers/specs/2026-11-24-vehicle-recognition-4-design.md` §11) | §2, §4.1, §4.2, §6, §6.1, §7.1, §7.3, §7.9, §7.11, §9, §10, §11 | What plan 4 added: the `recognizer` service and the `ml/` workspace, the `recognitions` and `recognition_settings` tables of migration `0006` and the session, detection and `recognitions.sent_*` columns of `0007`, the recognition, held-session and release routes and the internal simulator routes, the held-vehicle panel, the review queue's held sessions and focus rule, the Recognition settings and page, Phase 8 with what plans 4c and 4d's acceptance runs showed, and §10's rule 4, since an unreadable plate now holds the exit barrier. |
| 2026-12-20 | — (the FR-10 fix after the 2026-12-20 acceptance run) | §2, §6.1 | The simulator's ground-truth route, `POST /api/internal/sim/ground_truth`, which stores its rows as simulated, and the metrics' `include_sim` and `settle_s` parameters (doc `05` §4). |
| 2026-12-24 | 5c (`docs/superpowers/specs/2026-12-23-gate-anti-spoofing-5-design.md`) | §2, §4.1, §4.2, §5, §6, §6.1, §7.1, §7.3, §7.9, §7.11, §9, §10 | What plans 5a to 5c built. The two new hold reasons, the operator's answer and the duplicate plate cases of migration `0008`; the origin, vehicle and plate of a gate camera's photo of migration `0009`; the gate's `sends_images` and `capture_zone`; every plate issue. The photo route, the two answer routes and the gate checks. The services that take a gate's photo, choose its vehicle and plate, and let a tap wait. The held panel's two buttons, the duplicate-plate badge, the two new settings and the `origin` filter. Phase 8's line on the different-looking vehicle and §10's rule 4 follow the new exit rule. |
| 2026-12-26 | — (the restart, storage and delay fixes after the Phase 1 measurements) | §4.2, §4.3, §5 | Compression of old `slot_events` rows and the measured size of the database, which replaces an estimate from a day of a few hours. The readings of the ultrasonic nodes at QoS 1, and what outlasts a restart of the backend, the broker or the database. |
