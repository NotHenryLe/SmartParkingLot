# Plan 3: the Unity simulation of the 60-bay lot (design)

**Date:** 2026-10-05
**Series:** plan 3, after the 2c series. 2c-5 (the docs 01–07 amendments) merged on 2026-10-05 as
`c60cb3f`; its follow-ups are `f5a7b74`.
**Supersedes, in part:** `docs/superpowers/specs/2026-09-08-unity-simulation-design.md` (§10 lists
what carries over).
**Status:** design approved in brainstorming on 2026-10-05. The implementation plan will be
`docs/superpowers/plans/2026-10-05-unity-lot-simulation-3.md`.

---

## 1. Goal and scope

A Unity 6 simulation of the 60-bay lot drives the real platform through the real broker, in place
of the Python mock while it runs. Vehicles physically occupy bays, and two independent virtual
sensors work out whether they can tell. That is what lets the two sensing sources genuinely
disagree, and so what makes the FR-10 comparison testable before any hardware exists.

This delivers doc `05`'s milestones S1–S4 on the 60-bay lot:
- **S1**, the static scene;
- **S2**, vehicles that arrive, park and leave;
- **S3**, virtual sonar driving the platform;
- **S4**, virtual cameras and the calibration view.

S5 (a synthetic training dataset) and S6 (a 200-slot scale test) go to a later plan.

**Where things stand.** The Unity code under `sim/unity/` was written on 2026-09-08 for the old
pilot: 10 car slots, the retired node ids, two oblique cameras. It has never been compiled, because
Unity was not installed then. Unity 6000.6.0f1 is now installed (`E:\Unity 3D`), with the `unity`
command line. The platform has since moved to 60 bays, four lanes and 15 nodes, and the Python mock
already drives all of it. `lot_geometry.py` is the single source of positions, and plan 3 was to
generate Unity's layout from it (the foundation follow-ups §4).

### Decisions taken in brainstorming

| # | Decision |
|---|---|
| U1 | **Scope:** S1–S4 on the 60-bay lot, end to end against the real platform. S5 and S6 later. |
| U2 | **The project lives in the repo:** `sim/unity/` becomes a complete Unity 6000.6 project. |
| U3 | **The mock or Unity, never both.** The mock stays the default, headless driver; Unity replaces it while it runs. |
| U4 | **All 60 bays get both physical sensors:** 60 virtual sonars on 6 nodes, 7 virtual cameras on 4 zone nodes. |
| U5 | **Procedural primitives** for vehicles and the lot; no imported models. |
| U6 | **A throwaway stack** for development and acceptance; a live soak after the merge, with the user's OK. |
| U7 | **Generated data, C# behaviour:** lot data generated from the platform's Python sources; behaviour in plain C# classes under EditMode tests; a `unity` gate in `check.py`. |

### What changes, and what does not

Changes:
- `sim/unity/`, rebuilt as a complete project (§2–§6);
- one new Python module, `platform/backend/scripts/sensor_geometry.py` (§3.1);
- one new generator, `sim/unity/tools/generate_lot_data.py` (§3.2);
- the broker's access rules gain one read rule for the `simulator` account (§7);
- the mock gains a start-up guard (§7);
- `check.py` gains an eighth gate, `unity` (§8.3);
- doc `05`, doc `06` §9 Phase 6, `sim/unity/README.md` and `SCENE.md`, and dated notes in the
  2026-09-08 spec (§10).

Does not change: the backend's behaviour, the contract (`sp_schemas`), the database, and the
frontend.

---

## 2. The project

- **Location.** `sim/unity/` is a complete Unity 6000.6.0f1 project, opened from Unity Hub at
  `D:\SmartParkingLot\sim\unity`. The template project at `E:\Unity 3D\SmartParkingSim` is left
  alone.
- **Versioned:** `Assets/`, `Packages/manifest.json` and `packages-lock.json`, `ProjectSettings/`.
  **Git-ignored:** `Library/`, `Temp/`, `Logs/`, `obj/`, `UserSettings/`, the generated `.csproj`
  and `.sln*` files.
- **Packages:** the Universal Render Pipeline, `com.unity.nuget.newtonsoft-json` and
  `com.unity.test-framework`. Nothing else from the template.
- **MQTTnet 4.3.x** (MIT) sits in `Assets/Plugins/MQTTnet/` with its licence file. The netstandard2.0
  DLL comes from nuget.org; the download is confirmed with the user when the plan runs. 4.3 is pinned
  because MQTTnet 5 renamed the factory and the options builder.
- **Assemblies** (asmdefs):
  - `SmartParkingSim` (runtime): everything that runs in Play mode;
  - `SmartParkingSim.Editor`: the preview menu and the batch-mode entry points;
  - `SmartParkingSim.Tests.EditMode`: the tests (§8.2).
- **Layers** are set in `ProjectSettings/TagManager.asset`: `SplVehicle` and `SplObstacle`. Nobody sets
  them by hand.
- **Settings.** `SimConfig` (a ScriptableObject) holds every tunable, each with the doc rule it
  implements: the broker and API addresses, rates, timings, sensor physics, thresholds, cadences, and
  a named *acceptance* profile (§9.2).
- **Secrets are never committed.** The broker password, the `SIM_CONTROL_TOKEN` and the optional
  operator login are read from `sim/unity/UserSettings/SplSecrets.json` (untracked), or from the
  environment variables `SPL_MQTT_PASSWORD`, `SPL_SIM_CONTROL_TOKEN`, `SPL_OPERATOR_USERNAME` and
  `SPL_OPERATOR_PASSWORD`, which win. No secret is logged.

---

## 3. Data and generation

### 3.1 Sensor mounts: `sensor_geometry.py`

A new module beside `lot_geometry.py` derives every mount from the bays, by doc `04`'s rules. It is
the single source of the poses, read by the generator (§3.2), by `push_calibration.py` and by the
tests.

| Rig | Pose | Source |
|---|---|---|
| Motorbike finger camera, one per finger | Nadir, 4.5 m over the aisle centre at the finger's centre in z; image long axis across the aisle | doc `04` §3.5, parent spec §3.1 |
| Car row C1 camera | (36.0, 5.5, −6.25), looking at (28.5, 0, −6.25) | parent spec §3.1 |
| Car row C2 camera | (32.0, 5.5, −6.25), looking at (39.5, 0, −6.25) | parent spec §3.1 |
| Every camera | 1280×720, 60° vertical field of view | doc `04` §3.5 |
| Motorbike sonar | 2.4 m up, over the bay's centre along the row, 1.0 m behind the front line (the aisle side) | doc `04` §4.4 |
| Car sonar | 2.4 m up, over the bay's centre along the row, 2.25 m behind the front line | doc `04` §4.4 |

Backend tests check the poses against doc `04`'s figures:
- each nadir footprint (9.2 × 5.2 m) covers its whole finger (6.9 × 5.0 m), with no bay corner off
  the frame;
- a bay's short side is at least 120 px in its camera's image (139 px expected for a motorbike bay,
  138 px for a car bay);
- the car rows are seen at an elevation of at least 20° (25.0° expected);
- every sonar mount lies inside its bay, 2.4 m up.

### 3.2 The lot data: `generate_lot_data.py`

`sim/unity/tools/generate_lot_data.py` writes
`sim/unity/Assets/SmartParkingSim/Runtime/Generated/LotData.generated.cs`. The header says it is
generated and must not be edited; the output is sorted, so a run with no source change writes no
diff; `--check` fails on drift.

| Data | Source |
|---|---|
| 7 zones: id, name, class, map label, zone node, sonar node | `lot_geometry.ZONES` |
| 60 bays: code, zone, class, sonar node and index, map polygon | `lot_geometry.slots_for` |
| 4 gates: node id, direction, class, label, lane x-extent, barrier position | `lot_geometry.GATES` |
| Plazas, roads, aisles, the lane's centre-line | `lot_geometry.FEATURES` |
| 15 node ids and kinds | `nodes.yaml`, through `scripts.gen_nodes.load_nodes` |
| Camera rigs and sonar mounts | `sensor_geometry.py` |
| 45 registered vehicles: plate, display plate, type, class, colour, tag UID | `scripts.demo_fleet` |
| Guest plates' provinces and series letters; per-class type and colour mixes | `scripts.demo_fleet` |
| The scenario mix: arrival means, dwell ranges, tap delays, pass time, timeouts, card rest, guest-card count, fleet share, failure and mismatch rates | `platform/sim/journeys.py` |
| Topic templates | `sp_schemas.topics` |

- **The DTOs stay generated** by the existing `generate_csharp_dtos.py`; its output moves to
  `Runtime/Generated/SplSchemas.generated.cs`.
- Both generators' `--check` runs in the `contract` gate. A change to the lot, the nodes, the fleet,
  the scenario mix or the contract either reaches Unity or fails `check.py`.
- **Coordinates.** The lot plan's (x, z) in metres maps to Unity's world (x, 0, z), with +y up. One
  conversion function does it, with a test.

### 3.3 Cards

- **Registered tags** are the fleet's own, from `LotData`.
- **Guest cards** are Unity's own range, `SIMU0001` to `SIMU0300`, apart from the mock's `SIMG…`, so
  the database shows which simulator produced a session. The backend accepts any unknown UID as a
  guest card, so nothing is seeded.
- The pool follows the mock's rules: the lowest free card is taken, released at a normal exit, and
  rested (`CARD_REST_S`) after a refused or held trip.

---

## 4. Scene and vehicles

### 4.1 The lot is built from data at Play

A runtime `LotBuilder` constructs everything from `LotData` under one root object:
- the ground, and the plazas, roads and aisles from the feature polygons;
- each bay's line markings from its map polygon, and arrows along the lane;
- the four gates: a housing and a barrier arm each, 2.0 m on the motorbike lanes and 3.5 m on the car
  lanes (parent spec §9);
- the seven camera poles with their Unity cameras at the generated poses;
- the overhead sonar frames, with a sensor body at each generated mount;
- the LED board at the entry plaza.

The committed scene holds only a bootstrap object (`SimRunner`), the light and a viewing camera, so
it cannot drift from the lot. *Smart Parking → Build Preview* runs the same builder in the editor.

### 4.2 Vehicles

Procedural primitives at the catalog's real dimensions (L × W × H, metres). Appearance is plain;
dimensions are what the sensors respond to, and nothing needs a licence (CON-3).

| Class | Type | Dimensions | Notes |
|---|---|---|---|
| Motorbike | scooter | 1.87 × 0.68 × 1.10 | Parent spec §9 |
| Motorbike | underbone | 1.92 × 0.70 × 1.08 | |
| Motorbike | manual_moto | 2.00 × 0.72 × 1.09 | |
| Motorbike | big_bike | 2.10 × 0.80 × 1.15 | |
| Motorbike | electric_moto | 1.85 × 0.68 × 1.09 | |
| Car | sedan | 4.6 × 1.80 × 1.45 | 2026-09-08 spec §4.2 |
| Car | suv_crossover | 4.7 × 1.90 × 1.75 | |
| Car | hatchback | 4.0 × 1.75 × 1.50 | |
| Car | pickup | 5.3 × 1.90 × 1.85 | |
| Car | van_minibus | 5.2 × 1.95 × 2.10 | |
| Car | truck | **5.0 × 2.0 × 2.3** | Corrected: a 2.6 m truck cannot pass under the 2.4 m sonar frame, and a 6.5 m one does not fit a 5.0 m bay. Superseded by §14: light vehicles only, no truck |
| Car | other | 3.8–4.8 × 1.70–1.90 × 1.45–1.90, drawn per vehicle | |

- A motorbike has a body, two wheels, a saddle at 0.78 m and a handlebar at 1.05–1.10 m.
- A car has a body, a cabin and four wheels.
- Colours render from the eleven colour names.

### 4.3 Driving

Vehicles move kinematically along paths built from `LotData`. There is no physics and no NavMesh.

1. **Arrive** in the class's entry lane on the plaza, and stop at the barrier line (z = 29) until the
   platform sends `open`.
2. **In:** through the barrier; down the entry road on the lane's centre-line; east along the central
   road; into the zone's aisle.
3. **Park:** a car turns into its bay. A motorbike is pushed the last 2 m at walking pace, so the sonar
   sees the slow transition (parent spec §9).
4. **Dwell**, then **back out** to the aisle.
5. **Out:** east along the central road, up the exit road, and stop at the class's exit barrier until
   `open`; then leave the plaza and despawn.

- **Speeds** (`SimConfig` defaults): a car 4 m/s on the roads and 1.5 m/s in an aisle; a motorbike
  3.5 m/s and 1.5 m/s; a pushed motorbike 1.2 m/s.
- **Following:** a vehicle keeps a 2 m gap (1 m for a motorbike) to the one ahead on the same path,
  so queues form at a busy barrier.
- **Refused at entry** (no `open` within `ENTRY_OPEN_TIMEOUT_S`): it turns around and leaves.
- **Held at the exit:** it waits up to `EXIT_HOLD_TIMEOUT_S` for an operator's release, then is
  removed.

### 4.4 Traffic

`TrafficDirector` draws per-class Poisson arrivals and uniform dwell times from the generated mix
(`journeys.py`): a motorbike every 12 s and a car every 90 s on average; dwell 120–600 s and
240–840 s.

- **The fleet:** 30 % of arrivals are registered fleet vehicles, the rest guests with generated
  plates.
- **Scenarios**, at the generated rates: the entry plate read fails (5 %); a fleet tag rides on
  another vehicle (5 %); the exit camera reads another plate (1 %).
- **Bays:** a vehicle reserves a random free bay of its class when it spawns, so two vehicles never
  head for one bay. If its class is full, it still comes to the gate, so the platform's `LOT_FULL`
  path is exercised. If the platform admits a vehicle that has no bay (its sensors lag reality), it
  drives the loop and leaves.
- **Obstacles:** every 300–600 s a bin is placed in a free bay for 120–300 s, on the `SplObstacle`
  layer. The sonar sees it; the camera does not.
- **Dropouts:** every 240–420 s one node drops its connection for 40–70 s, so its last will fires.

The obstacle and dropout timings, which live in `mock_publisher.py` rather than `journeys.py`, are
`SimConfig` defaults with the same values.

---

## 5. Sensors

### 5.1 Ultrasonic: 60 sonars on 6 nodes

- **`VirtualSonar`**, one per bay at its generated mount:
  - casts a 13-ray cone (the centre and rings at θ/4 and θ/2; θ = 30°, the doc `04` §4.4 design
    figure, configurable) and returns the nearest hit, since an ultrasonic sensor hears the first
    echo;
  - hits vehicles, obstacles and the ground (which reads 2.40 m);
  - injects Gaussian noise (σ = 8 mm), echo dropouts (a timeout at maximum range), and curved-surface
    scatter: a hit more than 30° off-axis returns nothing with a configurable probability (FR-6.7).
- **`SonarNode`**, one per sonar node, implements doc `04` §4.5:
  - strict round-robin, 60 ms per ping, 5 pings per sensor: a 3.0 s sweep of 10;
  - the median of 5; readings outside 0.05–4.00 m rejected; occupied below 2.4 − 0.50 = 1.90 m;
  - `SlotFilter`'s 2-of-3 confirmation.
- **Publishing.** Each reading is its own `SensorReadings` message on
  `spl/v1/sensor/{node_id}/readings`, stamped at that sensor's ping time, with `raw_state` set to the
  filtered state. Batching ten readings under one timestamp would claim they were simultaneous. A
  sensor publishes when its filtered state changes or its 60 s keep-alive is due, the mock's policy
  and doc `06` §4.3's, which keeps the database within NFR-7. A `SimConfig` switch publishes every
  sweep instead, for short distance-versus-time experiments.

### 5.2 Camera: 7 cameras on 4 zone nodes

- **`VirtualCamera`**, one per zone at its generated pose. Each tick it renders a mask through its
  Unity camera:
  - only vehicles of its zone's class (from `LotData`), drawn flat white on black, by swapping their
    materials for one unlit white material for the render;
  - obstacles, and vehicles of the other class, are hidden for the render. A motorbike in a car bay
    gives no mask there, while the sonar sees it;
  - occlusion and perspective are real;
  - `fill_ratio = mask pixels inside the bay's polygon / the polygon's pixels` (FR-5.3), from a
    per-pixel bay index map rebuilt whenever the polygons change.

  The seven renders are staggered one per frame across the 3 s tick.
- **`ZoneNode`**, one per zone node (`zone-m-1` runs zones 1 and 2):
  - takes each zone's polygons, thresholds (0.45 / 0.25), tick and N-of-M from the retained
    `spl/v1/zone/{zone_id}/config` message, as hardware does (FR-5.2). Until a zone's config with
    polygons arrives, it publishes nothing for that zone and warns that calibration has not been
    pushed;
  - runs each bay through `SlotFilter`;
  - checks frame health by mean brightness and sends a zone's bays to UNKNOWN when it fails; a
    `SimConfig` toggle "covers" a lens to exercise it;
  - publishes `ZoneSlots` on `spl/v1/zone/{zone_id}/slots`, on change plus a 60 s keep-alive.

### 5.3 Shared pieces

- **`SlotFilter`** is one table-driven C# class used by both sources, so they cannot filter
  differently. Its cases mirror the backend's slot-state tests.
- **`SnapshotServer`** serves each zone's latest colour frame as a JPEG on port 8099
  (`/zone/{zone_id}.jpg`). Encoding happens on the main thread at the tick; the HTTP thread only hands
  out cached bytes.
- **`push_calibration.py`** projects each bay's corners through the generated cameras, PATCHes
  `slots.polygon`, and sets each zone's `camera_url` to the snapshot server. `/admin/zones` then shows
  the simulated view with the real polygons over it (the backend already proxies `camera_url`).
- **Ground truth.** With an operator login, Unity posts each bay's true state when it changes to
  `POST /api/v1/evaluation/ground_truth`. The comparison endpoints use it with `include_sim=true`.
  Without the login, Unity skips ground truth with one warning.

---

## 6. Gates and the bridge

### 6.1 Gates

One `GateController` per lane:
1. **Capture.** When a vehicle has stood at the barrier line for at least 300 ms (FR-1.1), it publishes
   a `GateEvent`: the plate, type and colour from the vehicle's record, the lane's class, and the
   direction. On a failed read: no plate, `needs_review`.
2. **Card.** After the generated delay (3–8 s at the entry, 2–5 s at the exit), a `CardEvent` with the
   vehicle's card: a guest card, the fleet vehicle's tag, or, in the mismatch scenario, another fleet
   vehicle's tag.
3. **Barrier.** The arm moves only on an `open` from `spl/v1/gate/{id}/cmd`. The controller publishes a
   retained `GateStatus` as the arm moves, and closes it after pass-through or `auto_close_s`.

### 6.2 The bridge

- **`SimBridge`** (MQTTnet 4.3) opens one connection per simulated node: 14 in all, 4 gate, 4 zone and
  6 sonar. `board-1` is the real kiosk, as with the mock.
  - Each logs in as `simulator`, with its node id as the client id.
  - Each registers its last will, `{"online": false}`, retained on its health topic.
  - Each publishes a retained heartbeat every 5 s, its `ts` in UTC with an offset.
  - Each reconnects with back-off.
- **Inbound messages** (gate commands, zone configs, node commands) are queued and handled on Unity's
  main thread, since MQTT callbacks arrive on background threads.
- **Node commands** on `spl/v1/node/{id}/cmd`: `restart` drops and reconnects that node;
  `reload_config` makes a zone node re-read its config; `identify` highlights the node in the scene.

### 6.3 Start-up and stop

When Play starts, `SimRunner`:
1. **Guards.** A probe connection (client id `simulator-probe-…`) listens on `spl/v1/node/+/health`
   for 8 s. A live heartbeat (retain flag false) from one of its own nodes means another simulator, or
   real hardware, is publishing as that node. Unity then refuses to start and says how to stop the
   mock.
2. **Resets.** `POST /api/internal/sim/reset` with `Authorization: Bearer <SIM_CONTROL_TOKEN>`,
   which retires the open simulated sessions of whichever simulator ran before. It retries only while
   the backend is unreachable; any other failure is logged once (spec 2026-09-26 §4.5).
3. **Waits** until `GET /api/public/lot-plan` lists every bay in `LotData`, checking every 10 s.
4. **Connects** the 14 nodes, publishes every barrier closed, and starts traffic with an empty lot.

When Play stops, Unity publishes `{"online": false}` on each node's health topic, then disconnects, so
the dashboard shows the nodes offline at once instead of after the 18 s window. Sessions left open are
retired by the next start's reset.

---

## 7. Platform changes

- **The broker's access rules.** `gen_nodes` renders one more line for the `simulator` account,
  `topic read spl/v1/node/+/health`, for the guard. FR-7.2's test already allows `+` in a read.
- **The mock's guard.** `mock_publisher.py` runs the same probe at start-up, as a pure decision
  function plus the MQTT probe. If it hears another publisher's live heartbeats, it does not exit:
  it logs that a Unity simulation is running, waits, and probes again every 30 s. When Unity stops, the
  mock resumes on its own, after its reset. The live stack thus returns to mock traffic without a
  restart.
- **`sensor_geometry.py`** and its tests (§3.1). `push_calibration.py` imports it.
- **Nothing else.** The backend's behaviour, the contract, the database and the frontend are unchanged.

---

## 8. Testing

### 8.1 Python

- `generate_lot_data.py --check` and `generate_csharp_dtos.py --check` in the `contract` gate.
- `sensor_geometry.py`'s doc `04` figures in `backend-tests` (§3.1).
- `gen_nodes`'s ACL tests cover the new read rule, and still find no wildcard write.
- The mock's guard decision is a pure function with its own tests: a live heartbeat from one of its
  nodes means wait; a replayed one, or one from another node, does not.

### 8.2 Unity EditMode tests

Plain C# classes, tested without Play mode:
- `SlotFilter`'s table, mirroring the backend's slot-state cases;
- `SonarNode`'s timing: strict round-robin at 60 ms, a 3.0 s sweep, a distinct timestamp per sensor,
  the median, the reject range, the 1.90 m threshold;
- the publishing policy: on change, and on the 60 s keep-alive;
- `VirtualSonar`'s cone against doc `04` §4.4: boxes at handlebar (1.10 m), saddle (0.78 m) and
  low-scooter (0.55 m) heights in the neighbouring bay stay unseen at 30°;
- the bay index map and `fill_ratio` from a synthetic mask;
- the journey state machine, mirroring `journeys.py`'s cases; bay reservation; the guest-card pool;
- the paths: every bay is reachable, and the central road is only ever driven west to east;
- `LotData`: 60 bays, the codes, the zones' classes, the coordinate conversion;
- `Uuid7`'s format.

Rendering is not unit-tested; the acceptance run covers it (§9).

### 8.3 The `unity` gate

`check.py` gains an eighth gate, `unity`, listed with the slow gates (`--fast` leaves it out):
- It finds the editor from `UNITY_EDITOR`, or from Unity Hub's install records, and requires the
  version in `ProjectSettings/ProjectVersion.txt`.
- It runs the EditMode tests in batch mode on `sim/unity` (`-batchmode -nographics -runTests
  -testPlatform EditMode`) and passes only if every test in the results file passed.
- On a machine without that editor, it reports `skipped` with the reason, and the run does not fail.

---

## 9. Acceptance

### 9.1 The throwaway stack

- Its own compose project name, `spl-unity`, with `-f` given as the absolute path to
  `platform/docker-compose.yml`, so it never shares the live `smartparkinglot` stack's name, database
  or ports.
- Its own `.env`, generated with fresh secrets and never printed.
- Ports chosen clear of the live stack and of Windows' reserved ranges.
- A freshly seeded database, and no mock service.

### 9.2 The run

Unity runs for 20 minutes from a batch-mode entry point that enters Play mode with graphics (not
`-nographics`), so the cameras render. It uses `SimConfig`'s *acceptance* profile: cars arrive every
20 s, so the car class fills, and the exit-mismatch rate is 10 %. Scripted checks then confirm:

1. Every message Unity published conforms to `sp_schemas` (`verify_simbridge.py`: zero failures).
2. All 14 nodes came online; each dropout sent its node's bays to UNKNOWN and back.
3. Sessions opened and closed on all four lanes. A car was refused with `LOT_FULL`. A
   `tag_vehicle_mismatch` alert was raised. An exit was held, and was released through the API.
4. All 60 bays reported from both sources, and at least 40 bays were seen occupied by both.
5. At least one obstacle produced a disagreement window: the sonar occupied, the camera free.
6. No two readings from one sonar node share a timestamp, and consecutive readings are at least 60 ms
   apart.
7. `GET /api/v1/zones/{id}/frame` returns Unity's JPEG for each of the 7 zones.
8. The evaluation endpoints, with `include_sim=true`, return confusion matrices built on Unity's
   ground truth.
9. The guards work: started while Unity runs, the mock waits and logs why; pressing Play while the mock
   runs makes Unity refuse.
10. Performance: the simulation holds at least 30 frames per second on this machine throughout.

If headless rendering fails in batch mode, the run is done by pressing Play in the editor, and the same
checks apply.

### 9.3 The live soak (after the merge)

With the user's OK, and only then:
1. Save each zone's `camera_url` and each bay's `polygon` from the live database.
2. Stop the live mock, push the calibration, and run Unity against the live stack for 30 minutes.
3. Look at `/admin` (both sources, the lot plan, the calibration view) and `/board`.
4. Stop Unity, and confirm that the mock resumes on its own.
5. Restore the saved `camera_url` and `polygon` values.

---

## 10. Docs

- **Doc `05`** is rewritten for the 60-bay simulation: the scene, the architecture (generated data,
  both sensors, the bridge, the guard), the milestones (S1–S4 delivered; S5 and S6 next), and §6's
  Blender list marked unused (primitives, U5). §7's limits stand unchanged. It gains a revision
  history.
- **`sim/unity/README.md`** (setup, secrets, the first run, the guard, troubleshooting) and
  **`SCENE.md`** (the coordinates, the rigs, the paths) are rewritten.
- **The 2026-09-08 spec** gets dated notes and an `**Amended by:**` line naming this spec:
  - superseded: the node ids (§2.1), the scene geometry (§3), the car-only catalog (§4.2), the two-gate
    controller (§4.4), the platform change (§5, `include_sim` already exists), the test notes (§6,
    Unity is now installed), the deliverables (§7) and the build order (§8);
  - carried over: the purpose and limits (§1), the sensor physics (§4.3), the bridge's design (§4.5),
    and the DTO generator.
- **Doc `06` §9 Phase 6** is updated to the delivered simulation.

---

## 11. Out of scope

- S5, the Unity Perception dataset; S6, the 200-slot scale test.
- Imported models (U5).
- ANPR from rendered plates. Plates come from each vehicle's record, as the mock's do; doc `05` §7's
  limits stand.
- Any change to the backend's behaviour, the contract, the database or the frontend.
- A Unity build for other machines or a CI runner. The gate skips where Unity is not installed.

---

## 12. Plan shape

| # | Task | Notes |
|---|---|---|
| 1 | The project skeleton and a compile spike | Packages, settings, asmdefs, `.gitignore`; MQTTnet connects to a throwaway broker; the `unity` gate |
| 2 | `sensor_geometry.py` and `generate_lot_data.py` | With their tests and `--check` in the contract gate; the DTO output path moves |
| 3 | The core | `LotData` access, coordinates, `SimConfig` and secrets, `Uuid7`, `SimRandom`, `SlotFilter` |
| 4 | `LotBuilder`, the catalog and the factory | The preview menu |
| 5 | Paths, vehicles, traffic and journeys | The guest-card pool, bay reservation, obstacles |
| 6 | The sonar | `VirtualSonar`, `SonarNode` |
| 7 | The camera | `VirtualCamera`, `ZoneNode`, `SnapshotServer`, `push_calibration.py` |
| 8 | Gates, the bridge and start-up | The guard, the reset, ground truth; the broker read rule; the mock's guard |
| 9 | The throwaway-stack acceptance | The stack, the batch-mode run, the checks of §9.2 |
| 10 | Docs | §10 |

Each adapted file of the 2026-09-08 code arrives with its tests. The live soak (§9.3) follows the merge.

---

## 13. Risks

| Risk | Mitigation |
|---|---|
| MQTTnet 4.3 does not load in Unity 6 | Task 1 proves it first. Fallback: a small, tested MQTT 3.1.1 client (connect, last will, publish QoS 0/1, subscribe, ping) |
| Batch-mode rendering does not work | The acceptance run falls back to pressing Play in the editor (§9.2) |
| Unity's licence does not run in batch mode | Task 1 checks it; until it works, the `unity` gate reports `skipped` with the reason |
| Seven mask renders and 60 cone casts cost too much | Renders are staggered one per frame; §9.2's check 10 measures it |
| The never-compiled 2026-09-08 code hides defects | Each adapted file arrives with tests; nothing is carried over untested |
| The simulators fight over the node ids | The guards (§6.3, §7), and the reset at every start |
| The throwaway stack collides with the live one | Its own project name, absolute `-f`, its own ports, as the db gate does |
| The live soak disturbs live data | Only with the user's OK; the calibration values are saved and restored; the reset retires the soak's sessions |

---

## 14. Clarifications made while planning

Made on 2026-10-05 while writing `docs/superpowers/plans/2026-10-05-unity-lot-simulation-3.md`. Where one differs from a section above, it wins.

- **Light vehicles only, one bay size** (the user, after the spec). Car bays stay 2.5 × 5.0 m. The
  simulation never spawns a truck, and `demo_fleet.py`'s car mix gives the truck's 0.04 to the
  pickup, which keeps the registered fleet identical. The car catalog becomes:

  | Type | L × W × H (m) | Like |
  |---|---|---|
  | sedan | 4.60 × 1.80 × 1.45 | Toyota Vios, Camry |
  | hatchback | 4.00 × 1.75 × 1.50 | Hyundai i10, VinFast Fadil |
  | suv_crossover | 4.70 × 1.90 × 1.75 | Toyota Fortuner, Mazda CX-5 |
  | van_minibus (minivan) | 4.90 × 1.90 × 1.80 | Toyota Innova, Kia Carnival |
  | pickup | 5.37 × 1.92 × 1.88 | Ford Ranger, Mitsubishi Triton |
  | other | 3.80–4.80 × 1.70–1.90 × 1.45–1.85, drawn per vehicle | |

  A pickup overhangs its 5.0 m bay by about 0.4 m into the 6 m aisle, as it does in a real 5 m bay (a
  parked vehicle's far end sits 0.05 m inside the back line).
- **The sonar sweep is sensor-major.** Each sensor takes its 5 pings 60 ms apart, then the next
  sensor fires, and each sensor's decision is stamped at its last ping's scheduled time. The
  2026-09-08 code interleaved the pings across sensors and stamped all ten decisions in one frame,
  which gave them one timestamp: fixed.
- **A dropout publishes the last-will payload itself.** The node publishes `{"online": false}`,
  retained, then pauses its heartbeats and sensor messages for the window, as the mock does. Closing
  the connection could send a clean DISCONNECT, which suppresses the broker's will; the real will
  stays registered for a crash.
- **Rendering goes through `RenderPipeline.SubmitRenderRequest`** with a `StandardRequest` into a
  render texture, the URP-supported path (URP does not support `Camera.Render`). One helper,
  `CameraCapture.RenderInto`, holds it; Task 1's spike confirms it on this machine.
- **The acceptance run is a PlayMode test** (`-runTests -testPlatform PlayMode`), the supported way to
  enter Play mode in batch mode with graphics. It is a separate test assembly that the `unity` gate
  (EditMode only) never runs.
- **Ground truth is "a vehicle is in the bay".** An obstacle is not a vehicle, so the bay's ground
  truth stays free while the sonar reads it occupied: its documented false positive (doc `04` §6.4).
- **The acceptance run posts ground truth with the throwaway stack's admin account** (admins hold
  operator rights), so no extra account is created.
- **The local settings file is `sim/unity/UserSettings/SplLocal.json`.** It holds the secrets and the
  broker and API addresses; `SPL_*` environment variables win over it.
- **The project's settings are seeded from the local Unity 6000.6 URP template**
  (`E:\Unity 3D\SmartParkingSim`): `ProjectSettings/` and `Assets/Settings/` are copied, then the two
  layers, `runInBackground: 1` and `activeInputHandler: 0` are set.
- **The barrier closes after pass-through** (FR-1.3), as well as on `auto_close_s`; the mock only
  times out. **Arrivals are Poisson draws** (exponential gaps) rather than the mock's per-second coin
  flip. Unity's MQTT client ids are `spl-unity-<node id>`.
- **The 2026-09-08 scripts are removed in Task 1** so the project compiles from the start; later
  tasks recreate what carries over, with tests. Git history keeps the originals.
- **The bootstrap scene is generated** by an editor batch method in Task 8, not authored by hand.
- **`SimConfig` is a serialisable class on the `SimRunner` object**, edited in the inspector, not a
  ScriptableObject asset. The acceptance profile is `SimConfig.Acceptance()`, picked by
  `"profile": "acceptance"` in `SplLocal.json` or `SPL_PROFILE`. Besides cars every 20 s and a 10 % exit
  mismatch, it raises the tag-on-another-vehicle rate to 25 % of fleet arrivals, so a
  `tag_vehicle_mismatch` alert happens within 20 minutes (at the demo's 5 %, about one run in ten has none).
- **MQTTnet's netstandard2.1 DLL** (the spec said 2.0): Unity 6 runs .NET Standard 2.1.
- **Vehicles follow one another on the barrier approaches**, where queues form. Elsewhere vehicles at
  one speed keep the spacing the barrier gave them, and two in one aisle may briefly overlap.
- **A motorbike's body is 0.85 W × 0.8 L and a car's cabin 0.6 L**, so a parked vehicle's mask fills at
  least 0.51 of a motorbike bay and 0.48 of a car bay in its camera's image (the threshold is 0.45). A
  projection check while planning found the 2026-09-08 proportions gave 0.27.
- **Dropouts take zone and sonar nodes only**, as the mock's do; gates never drop out.
- **A barrier's status is published as open or closed** when it is commanded, as the mock does, not as
  `moving`.
- **Ground truth is posted for every bay once at the start**, then on change, checked once a second.
- **The guards' probe client ids** are `simulator-probe-unity-…` and `simulator-probe-mock-…`. The mock's
  guard runs between its seed check and its reset.
- **`push_calibration.py` takes the password from `SPL_OPERATOR_PASSWORD` or a prompt**, never an
  argument, and can `--save` and `--restore` what it replaces (the live soak).
- **The throwaway stack** names its database `spl_unity`, seeds one day of history, and builds the mock's
  image, which runs only for the guard checks.
- **`verify_simbridge.py` checks each sonar node's timestamps** (distinct, at least 60 ms apart) instead
  of adjacent-sensor pairs, and counts only live messages from the 14 simulated nodes.
- **The live soak posts no ground truth** (no operator login in its `SplLocal.json`), so only simulated
  rows land in the live database.
