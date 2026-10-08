# Unity SimBridge — design

**Date:** 2026-09-08
**Status:** approved, implementing
**Implements:** doc `05` §4–§5 (milestones S1–S4), doc `06` Phase 6
**Depends on:** the platform in `platform/`, already built and verified through Phase 5
**Amended by:** `docs/superpowers/specs/2026-10-05-unity-lot-simulation-3-design.md` (§2–§8, §10)

---

## 1. Purpose

Replace the Python mock publisher with a Unity 3D simulation that drives the real
platform through the real broker, using virtual sensors whose *physics* — not
merely whose output — are modelled.

The mock publisher decides a slot is occupied and says so. The Unity simulation
puts a car in a slot and lets two independent virtual sensors work out whether
they can tell. That difference is the whole point: it is what makes the two
sensing sources able to genuinely disagree, and therefore what makes the FR-10
comparison machinery testable before any hardware exists.

### 1.1 What this is not for

Stated here because doc `05` §7 is explicit and the boundary is examinable:

| Do not claim from this simulation | Why |
|---|---|
| ANPR accuracy | Synthetic plates lack motion blur, dirt, glare and retroreflective response |
| Ultrasonic accuracy figures | A raycast models geometry, not acoustics — no multipath, no temperature-dependent sound speed |
| Final slot-occupancy accuracy | Sim-to-real gap; synthetic data pre-trains, real data validates |
| Real-world latency | Simulated networking is not the campus Wi-Fi at 3 p.m. |

The legitimate claims are: **platform correctness, dashboard behaviour under
load, filtering-logic robustness, camera-placement optimisation, scalability.**

---

## 2. Architecture

```
UNITY                                          PLATFORM (unchanged, real)
┌────────────────────────────────────┐
│ TrafficDirector — Poisson arrivals │
│         ↓                          │
│ VehicleAgent — drives, queues at   │
│         │      the barrier, parks  │
│         ↓                          │
│ ┌──────────────┬─────────────────┐ │
│ │ VirtualSonar │ VirtualCamera   │ │
│ │ cone raycast │ mask render     │ │
│ │      ↓       │      ↓          │ │
│ │  SonarNode   │   ZoneNode      │ │   both run the REAL filters:
│ │              │                 │ │   median-of-5, 0.45/0.25 dead band,
│ │   SlotFilter (shared, table-   │ │   2-of-3, change + 60 s keep-alive
│ │    driven hysteresis + N-of-M) │ │
│ └──────┬───────┴────────┬────────┘ │
│        ↓                ↓          │
│      SimBridge (MQTTnet)           │──MQTT──▶ Mosquitto ──▶ ingestor ──▶ DB
│           ▲                        │◀──cmd─── gate commands
│      SnapshotServer :8099          │◀──HTTP── GET /api/v1/zones/{id}/frame
└────────────────────────────────────┘
```

Two properties the Python mock does not have:

1. **The barrier obeys the platform.** `VehicleAgent` waits at the arm until a
   `cmd: open` arrives on `spl/v1/gate/{id}/cmd`. A car refused because the lot
   is full, or because its card is already in an open session, turns around and
   leaves. The control loop is closed, so this tests the session engine rather
   than replaying a script past it.
2. **The calibration editor sees the real camera.** Unity serves JPEG snapshots
   on `:8099`; pointing `zones.camera_url` at it makes `/admin/zones` render the
   actual simulated view with the actual polygons over it. No backend change —
   `api/v1/zones.py` already proxies `camera_url`.

### 2.1 Identity

*Amended 2026-10-05 (plan 3): superseded. The simulation runs the 60-bay lot's 14 simulated node ids from nodes.yaml (four gates, four zone nodes, six sonar nodes), with client ids spl-unity-{node}; the simulator account gained one read rule, spl/v1/node/+/health, for the guard between the mock and Unity.*

The simulation reuses the pilot's node ids — `gate-in-01`, `gate-out-01`,
`zone-a-node`, `sonar-a` — so the existing `simulator` block in
`mosquitto/acl` already grants exactly the topics it needs. **No ACL change.**

Both zone cameras publish under `zone-a-node`, matching the seeded topology
where zones 1 and 2 share that node.

---

## 3. Scene geometry

*Amended 2026-10-05 (plan 3): superseded. The scene is generated from lot_geometry.py and sensor_geometry.py; sim/unity/SCENE.md describes it.*

Every number is derived from doc `04`, not chosen for convenience.

| Element | Value | Source |
|---|---|---|
| Slot | 2.5 m wide × 5.0 m long | doc 04 §4.4 |
| Rows | 2 × 5, 6 m aisle. Row A z ∈ [3, 8]; row B z ∈ [−8, −3]; x ∈ [−6.25, 6.25] | pilot config |
| Slot centre x | −5.0 + 2.5·i, i ∈ 0..4 | derived |
| Sonar | 1 per slot, overhead **H = 2.4 m**, over slot centre, 2.25 m behind the front line | doc 04 §4.4 |
| Sonar threshold | occupied if d < H − 0.50 m = **1.90 m** | doc 04 §4.4 |
| Cameras | 2 (one per row), height **5.5 m**, at z = ∓2.0 | doc 04 §3.5 |
| Camera FoV | **60° vertical → 91.5° horizontal** at 16:9, 1280×720 | doc 04 §3.5 asks for ~90° horizontal |
| Elevation to farthest slot corner | **25.0°** | derived: atan(5.5 / 11.79), confirmed by tools/push_calibration.py |
| Slot short side in image | **≈214 px** | derived; doc 04 prefers ≥120 px |
| Gates | entry x = −16, exit x = +16 (≈10 m from the lot edge) | doc 01 §2 |

Two cameras rather than one because doc 04 §3.5 requires ≥20° elevation to every
monitored slot and says plainly that two cheap cameras beat one badly-placed
one. One camera at this lot's aspect ratio cannot reach 20° for the far row
without an implausible mast.

The FoV was corrected during implementation. The first figure, 45° vertical, came
from computing the horizontal coverage flat-on; a camera tilted 25° downward
subtends less of the ground plane than that suggests, and the end slots fell
8.3 % outside the frame on each side. `tools/push_calibration.py --compare`
projects all forty corners and reports whether they land inside, which is how the
error surfaced rather than appearing later as two slots that never filled.

---

## 4. Components

Each is a single file with one responsibility.

### 4.1 Core

| Unit | Does | Depends on |
|---|---|---|
| `SimConfig` | ScriptableObject holding every tunable: broker, node ids, arrival rate, dwell, sensor physics, thresholds, cadences | — |
| `LotLayout` | Pure geometry: slot codes, centres, corners, sensor mounts, camera poses, driving waypoints. Used by both the editor scene builder and the runtime, so they cannot disagree | `SimConfig` |
| `Uuid7` | RFC 9562 UUIDv7 as a string. Formatted directly rather than via `System.Guid`, whose byte layout is mixed-endian and a classic source of silently wrong ids | — |
| `SimRandom` | Seeded RNG so a run is reproducible, plus Gaussian and exponential draws | — |

### 4.2 Vehicles

*Amended 2026-10-05 (plan 3): superseded. The catalog covers both classes: five motorbike types, and light vehicles only for the one 2.5 x 5.0 m car bay (sedan, hatchback, SUV or crossover, minivan, pickup, other light); no truck.*

`VehicleCatalog` holds the seven classes of doc `02` §4.1 with real dimensions,
chosen so the sonar margins in doc `04` §4.4 hold:

| Class | L × W × H (m) | Roof reads at H = 2.4 m |
|---|---|---|
| sedan | 4.6 × 1.80 × 1.45 | 0.95 m |
| suv_crossover | 4.7 × 1.90 × 1.75 | 0.65 m |
| hatchback | 4.0 × 1.75 × 1.50 | 0.90 m |
| pickup | 5.3 × 1.90 × 1.85 | 0.55 m |
| van_minibus | 5.2 × 1.95 × 2.10 | 0.30 m |
| truck | 6.5 × 2.20 × 2.60 | **above the mount** — deliberate edge case |
| other | randomised within plausible bounds | — |

Colours use doc `02` §4.2's eleven classes with the Vietnamese fleet
distribution (white 30 %, silver 18 %, black 17 %).

`VehicleFactory` assembles each vehicle from Unity primitives — body, cabin,
four wheels — at those dimensions. Ugly, dimensionally exact, and free of any
asset licence question under CON-3. Dimensions are what the sensors respond to;
appearance is not.

`VehicleAgent` is a state machine driving along waypoints:

```
Arriving → AtEntryGate → WaitingForBarrier → Entering → DrivingToSlot
        → Parking → Parked → Leaving → AtExitGate → WaitingForBarrier
        → Departing → Done
                     ↘ Refused → TurningAround → Done
```

`TrafficDirector` draws inter-arrival times from an exponential distribution,
reserves a free slot at spawn time (so two cars are never sent to the same
space), assigns a card UID, and despawns finished vehicles.

### 4.3 Sensors

*Amended 2026-10-05 (plan 3): carried over, with the sweep made sensor-major and each decision stamped at its own last ping; the cameras render on demand through URP's render requests.*

**`VirtualSonar`** casts 13 rays in a cone — centre plus rings at θ/4 and θ/2 —
and takes the **minimum** distance, because an ultrasonic returns the first
echo, not an average. Four faults are injected, each one named in the source
documents rather than invented:

| Fault | Model | Why |
|---|---|---|
| Gaussian noise | σ ≈ 8 mm on the returned distance | median-of-5 must survive it |
| Echo dropout | probability per ping → timeout at max range | doc 04 §4.5 filtering |
| Curved-surface scatter | hit normal > 30° off-axis → probabilistic no-return | **FR-6.7**, the documented false negative |
| Non-vehicle obstacle | bin/motorbike object placed in a slot | doc 01 §7 — sonar occupied, camera free. The genuine disagreement |

**`SonarNode`** implements doc `04` §4.5 exactly: 60 ms per sensor, strict
round-robin, 5 pings → median → reject outside [0.05, 4.00] m → threshold →
2-of-3 confirmation. It publishes **one MQTT message per sensor, stamped at that
sensor's own ping time**, rather than a batch. Batching ten readings under one
timestamp would assert they happened simultaneously — which is precisely what
the Phase 4 DoD says must never happen — and would make that check unfalsifiable.

**`VirtualCamera`** renders through a real Unity `Camera` restricted to the
vehicle layer, with every vehicle material temporarily swapped for a flat unlit
white one, clearing to black. Occlusion between vehicles is therefore real. It
computes

```
fill_ratio = |mask pixels inside polygon| / |polygon pixels|
```

which is FR-5.3's formulation in genuine pixel space, with perspective and
foreshortening. Non-vehicle obstacles are on a different layer and produce no
mask — exactly as a vehicle-class segmentation model produces no mask for a
rubbish bin.

A material swap is used rather than `Camera.SetReplacementShader` because
replacement shaders are silently ignored under URP; a swap behaves identically
in Built-in and URP.

Performance: a per-pixel **slot index map** is precomputed whenever polygons
change, so each tick is one linear pass over the mask rather than a
point-in-polygon test per pixel per slot.

**`ZoneNode`** applies FR-5.4 — the 0.45 / 0.25 dead band and 2-of-3
confirmation — plus a frame-health check (mean brightness) that takes the zone's
slots to UNKNOWN when the lens is "covered", satisfying the Phase 2 DoD.

**`SlotFilter`** is the shared, table-driven hysteresis and N-of-M state machine
used by both nodes. One implementation, so the two sources cannot accidentally
filter differently and make the comparison meaningless.

Both nodes emit **on state change plus a 60 s keep-alive**, per doc `06` §4.3 —
the emission policy the platform's freshness logic is now tuned for.

### 4.4 Gates

*Amended 2026-10-05 (plan 3): superseded. Four lanes, each its own gate node, on journeys ported from the mock; the barrier closes after pass-through or auto_close_s.*

`GateController` requires presence stable for ≥300 ms (FR-1.1), fires a capture
burst, publishes `GateEvent`, then publishes `CardEvent` when the driver taps
3–8 s later. It subscribes to `spl/v1/gate/{id}/cmd` and only raises the arm on
`open`, publishing retained `GateStatus` as it moves.

Plate, type and colour come from the vehicle's own record. A configurable
failure rate produces `plate = null, needs_review = true` so FR-1.5's path — the
barrier must still open — is exercised.

### 4.5 Bridge

*Amended 2026-10-05 (plan 3): carried over: one connection per node with its own will, inbound messages handled on the main thread. A dropout now publishes the will payload itself, and Play stopping publishes it for every node.*

`SimBridge` wraps MQTTnet: connect with backoff, LWT `{"online": false}` on each
node's health topic, heartbeats every 5 s (matching `node_offline_after_s = 18`),
publish helpers, and an inbound queue drained on the Unity main thread because
MQTT callbacks arrive on background threads.

`SnapshotServer` runs an `HttpListener` on port 8099 serving the latest JPEG per
zone. Encoding happens on the main thread at tick rate; the HTTP thread only
hands out cached bytes.

`SplSchemas.generated.cs` is **generated** from `platform/shared/schemas/*.json`
by `tools/generate_csharp_dtos.py`. Doc `05` §4 is explicit about why: "If the
simulator and the hardware can drift apart, the simulator stops being a test and
becomes a demo." The generator runs in the existing contract CI job, which fails
on any diff.

### 4.6 Editor

`SceneBuilder` is a menu item — *Smart Parking → Build Scene* — that constructs
the entire scene at the computed coordinates: slab, markings, ten slots, ten
sensor mounts, two cameras, two gates with barrier arms, spawn points and
waypoints. Opening Unity and clicking once is the whole setup. Hand-placing ten
sensors would be both tedious and a source of geometry that silently disagrees
with `LotLayout`.

---

## 5. Platform change

*Amended 2026-10-05 (plan 3): superseded. include_sim already exists on the evaluation endpoints; plan 3's platform changes are the guard's ACL read rule, the mock's guard and sensor_geometry.py.*

One contained addition: an `include_sim` query flag on the evaluation endpoints,
defaulting to `false`.

Today those endpoints hard-filter `sim = FALSE`, so the comparison page cannot
be exercised at all until real hardware exists. With the flag, the default stays
exactly as doc `05` §4 requires — simulated events out of the comparison study —
while allowing the confusion matrices, threshold sweep and disagreement analysis
to be validated end to end against the simulation.

The simulator publishes `source = ground_truth` alongside the two sensor
sources, because it is the only component that knows the true state of every
slot with certainty. Those rows carry `sim = true` like everything else.

---

## 6. Testing

*Amended 2026-10-05 (plan 3): superseded. Unity is installed: the behaviour is under EditMode tests in check.py's unity gate, and an acceptance run checks the rest against a throwaway stack.*

| What | How |
|---|---|
| Payload conformance | `tools/verify_simbridge.py` subscribes to the broker and validates every message the simulator publishes against `sp_schemas`. A malformed payload fails loudly rather than being silently dropped by the ingestor |
| Contract drift | CI regenerates `SplSchemas.generated.cs` and fails on a diff |
| Cross-talk | SQL over `sensor_readings`: no two adjacent sensors share a timestamp |
| Filter behaviour | `SlotFilter` is pure and table-driven; its cases mirror `tests/test_slot_state.py` |
| `include_sim` default | Backend tests assert the evaluation endpoints exclude simulated rows unless asked |

Unity is not installed on this machine, so the C# is delivered reviewed and
generated but not compiled. `README.md` states this plainly and lists the first
three checks to run once Unity is installed.

---

## 7. Deliverables

*Amended 2026-10-05 (plan 3): superseded by plan 3's file structure (docs/superpowers/plans/2026-10-05-unity-lot-simulation-3.md).*

```
sim/unity/
├── README.md                      setup, versions, packages, known limits
├── SCENE.md                       exact coordinates and component wiring
├── Assets/SmartParkingSim/
│   ├── Scripts/
│   │   ├── Core/      SimConfig, LotLayout, Uuid7, SimRandom
│   │   ├── Vehicles/  VehicleCatalog, VehicleFactory, VehicleAgent, TrafficDirector
│   │   ├── Sensors/   VirtualSonar, SonarNode, VirtualCamera, ZoneNode, SlotFilter
│   │   ├── Gates/     GateController
│   │   ├── Bridge/    SimBridge, MqttTopics, SnapshotServer, SplSchemas.generated.cs
│   │   └── Editor/    SceneBuilder
│   └── Shaders/       SplMaskUnlit.shader
└── tools/
    ├── generate_csharp_dtos.py    shared/schemas/*.json → SplSchemas.generated.cs
    ├── push_calibration.py        project slot corners → PATCH /api/v1/slots
    └── verify_simbridge.py        subscribe and validate against sp_schemas
```

---

## 8. Build order

*Amended 2026-10-05 (plan 3): superseded by plan 3's ten tasks.*

Follows doc `05` §5, whose stop-loss is: if behind schedule after S3, ship
S1–S3 and drop the rest.

| Step | Delivers | Doc 05 milestone |
|---|---|---|
| 1 | DTO generator + generated C# | prerequisite for S3 |
| 2 | Core + SceneBuilder — the scene exists | S1 |
| 3 | Vehicles + TrafficDirector — cars arrive, park, leave | S2 |
| 4 | SonarNode + SimBridge — platform driven with no hardware | **S3** |
| 5 | ZoneNode + VirtualCamera + SnapshotServer | S4 |
| 6 | `include_sim` flag, calibration push, verification tools | — |
