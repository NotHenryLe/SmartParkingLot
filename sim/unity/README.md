# Unity SimBridge

A Unity simulation that drives the **real** platform through the **real** broker,
using virtual sensors whose physics are modelled rather than whose output is
scripted.

The Python mock in `platform/sim/` decides a slot is occupied and says so. This
puts a car in a bay and lets two independent virtual sensors work out whether
they can tell. That is the difference that lets the two sensing sources genuinely
disagree, and therefore the difference that makes the FR-10 comparison testable
before any hardware exists.

Implements doc `05` §4–§5 (milestones S1–S4) and doc `06` Phase 6.
Design: `docs/superpowers/specs/2026-09-08-unity-simulation-design.md`.

---

## Status

**The C# has not been compiled.** Unity is not installed on the machine this was
written on, so the scripts are reviewed and the DTOs are generated, but nothing
has been through a compiler. Expect to fix a few things on first import; the
"First run" checklist below is ordered so failures surface early and
individually.

The Python tools **have** been run: the DTO generator round-trips, and
`push_calibration.py --compare` reproduces the 25.0° elevation and confirms all
forty slot corners land inside the frame.

---

## Setup

### 1. Unity

**Unity 6 LTS (6000.x)** or **2022.3 LTS**. Either render pipeline — the mask
shader is plain CG and the material swap avoids `SetReplacementShader`, which URP
silently ignores.

Create a new **3D (URP)** or **3D (Built-in)** project, then copy the `Assets/`
folder from here into it.

### 2. Packages

| Package | How |
|---|---|
| Newtonsoft Json | Package Manager → Add package by name → `com.unity.nuget.newtonsoft-json` |
| MQTTnet **4.3.x** | See below |

MQTTnet is a NuGet package, which Unity does not read directly. Either:

- install [NuGetForUnity](https://github.com/GlitchEnzo/NuGetForUnity), then
  NuGet → Manage NuGet Packages → search `MQTTnet` → install **4.3.7.1207**; or
- download the `.nupkg`, rename to `.zip`, and copy
  `lib/netstandard2.0/MQTTnet.dll` into `Assets/Plugins/`.

Pin 4.3.x. MQTTnet 5 renamed `MqttFactory` to `MqttClientFactory` and changed the
options builder, so `SimBridge.cs` will not compile against it.

### 3. Layers

**Project Settings → Tags and Layers → Layers**, add two:

- `SplVehicle`
- `SplObstacle`

Build Scene checks for these and refuses without them. On Default, the mask
camera would capture the ground plane and every fill ratio would read 1.0 — a
failure that looks like a sensor bug and is not.

### 4. Build the scene

**Smart Parking → Build Scene**

This creates everything from `LotLayout.cs`, and writes
`Assets/SmartParkingSim/Resources/SimConfig.asset` if it is missing. The console
prints the two geometry checks from doc 04 §3.5 and §4.4.

### 5. Credentials

Select `SimConfig.asset` and set **Mqtt Password** to the `simulator` password
from `platform/.env`:

```bash
grep '^MQTT_USERS=' platform/.env | tr ',' '\n' | grep '^simulator:'
```

Leave `Mqtt Host` as `localhost` if Docker runs on the same machine.

For ground truth, create an operator account and put it on the
`GroundTruthPublisher` component:

```bash
docker compose exec backend python -m scripts.create_user simulator operator
```

Without it, ground truth is skipped with a warning and everything else still runs.

### 6. Stop the Python mock

Both would publish as the same nodes, and the platform would see one very
confused sensor:

```bash
docker compose --profile sim stop mock
```

---

## First run

Press Play, then work down this list. Each step fails independently, so a
failure tells you which layer is wrong.

| # | Check | Where |
|---|---|---|
| 1 | `[SimBridge] gate-in-01 connected to localhost:1883` ×4 | Unity console |
| 2 | Payloads conform to `sp_schemas` | `python sim/unity/tools/verify_simbridge.py --password <backend pw> --seconds 90` |
| 3 | Cars appear on the dashboard's lot map | http://localhost:3000/admin |
| 4 | The board count changes | http://localhost:3000/board |
| 5 | Sessions open and close | /admin/sessions |
| 6 | Both sources present for the same slot | /admin, source toggle → **Both** |

Then wire the calibration:

```bash
python sim/unity/tools/push_calibration.py --password <admin password>
```

and open `/admin/zones` — it now shows the actual Unity view with polygons over
the actual bays, served from the simulation's snapshot server.

---

## The contract

`Assets/SmartParkingSim/Scripts/Bridge/SplSchemas.generated.cs` is **generated**
from `platform/shared/schemas/*.json`:

```bash
python sim/unity/tools/generate_csharp_dtos.py           # write
python sim/unity/tools/generate_csharp_dtos.py --check   # CI: fail on drift
```

Never edit it. Doc 05 §4 states the reason directly: *"If the simulator and the
hardware can drift apart, the simulator stops being a test and becomes a demo."*
The check runs in `.github/workflows/contract.yml` alongside the JSON Schema and
TypeScript gates, so a field added to `sp_schemas` either reaches Unity or breaks
the build.

The generator refuses to guess. Feed it a construct it does not know and it exits
non-zero with the offending node, rather than emitting plausible C# that is
quietly wrong.

---

## What this simulation is not for

Doc 05 §7, restated because the boundary is examinable and stating it is worth
marks:

| Do not claim | Why |
|---|---|
| ANPR accuracy | Synthetic plates lack motion blur, dirt, glare, plate deformation and the retroreflective response of real plates under IR |
| Ultrasonic accuracy figures | A raycast models geometry, not acoustics. No echo scatter from real curved panels, no multipath, no temperature-dependent sound speed |
| Final slot-occupancy accuracy | Sim-to-real gap. Pre-train on synthetic, fine-tune on ≥500 real frames, report both so the transfer is visible |
| Real-world latency | Simulated networking is not the campus Wi-Fi at 3 p.m. |

The legitimate claims — and they are worth having — are **platform correctness,
dashboard behaviour under load, filtering-logic robustness, camera-placement
optimisation, and scalability**.

Everything published carries `sim: true`, and the evaluation endpoints exclude
simulated rows unless `include_sim=true` is passed. So the comparison page can be
validated end to end against the simulation while the report's headline numbers
stay clean.

---

## Files

```
Assets/SmartParkingSim/
├── Scripts/
│   ├── Core/
│   │   ├── SimConfig.cs        every tunable, with the doc rule each implements
│   │   ├── LotLayout.cs        all geometry — one source of truth
│   │   ├── Uuid7.cs            RFC 9562 v7, string-formatted to dodge Guid's endianness
│   │   └── SimRandom.cs        seeded; Gaussian and exponential draws
│   ├── Vehicles/
│   │   ├── VehicleCatalog.cs   7 classes, real dimensions; 11 colours, VN distribution
│   │   ├── VehicleFactory.cs   procedural bodies from primitives
│   │   ├── VehicleAgent.cs     state machine; waits at the barrier for the platform
│   │   └── TrafficDirector.cs  Poisson arrivals, slot reservation, obstacles
│   ├── Sensors/
│   │   ├── VirtualSonar.cs     13-ray cone, min distance, 4 injected faults
│   │   ├── SonarNode.cs        60 ms round-robin, median-of-5, per-sensor timestamps
│   │   ├── VirtualCamera.cs    mask render, slot index map, fill_ratio
│   │   ├── ZoneNode.cs         3 s tick, frame health, config hot-reload
│   │   ├── SlotFilter.cs       hysteresis + N-of-M, shared by both sources
│   │   └── GroundTruthPublisher.cs   posts true state over REST, as an operator would
│   ├── Gates/
│   │   └── GateController.cs   presence → capture → card; arm obeys cmd only
│   ├── Bridge/
│   │   ├── SimBridge.cs        one MQTT connection per node, each with its own LWT
│   │   ├── MqttTopics.cs       the topic tree
│   │   ├── HeartbeatPublisher.cs
│   │   ├── SnapshotServer.cs   TcpListener :8099, JPEG per zone
│   │   └── SplSchemas.generated.cs   ← generated, do not edit
│   └── Editor/
│       └── SceneBuilder.cs     Smart Parking → Build Scene / Report Geometry
└── Shaders/
    └── MaskUnlit.shader        flat unlit, pipeline-agnostic

tools/
├── generate_csharp_dtos.py     shared/schemas/*.json → SplSchemas.generated.cs
├── push_calibration.py         project slot corners → PATCH /api/v1/slots
└── verify_simbridge.py         subscribe and validate every payload
```

---

## Troubleshooting

| Symptom | Cause |
|---|---|
| `Connection Refused: not authorised` | Wrong `simulator` password, or the user is missing from `MQTT_USERS` in `platform/.env` |
| Connects, but nothing on the dashboard | Slot codes must exist in the platform. Run `docker compose exec backend python -m scripts.seed` |
| Every fill ratio is 1.0 | Vehicles are on the wrong layer — the mask camera is capturing the ground |
| Every fill ratio is 0.0 | `MaskUnlit` shader not found, or polygons never pushed. Check the console for the shader warning |
| Slots go UNKNOWN and stay there | Heartbeats not arriving. Check `HeartbeatPublisher.offlineNodes` is empty |
| `/admin/zones` shows the placeholder | The backend cannot reach the snapshot server. In Docker it must be `host.docker.internal:8099`, not `localhost` |
| Two cars in one bay | The Python mock is still running as the same nodes. Stop it |
| Compile error on `MqttFactory` | MQTTnet 5 is installed; pin 4.3.x |
