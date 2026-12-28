# 05 — Simulation: Unity vs Blender

You asked which to use before physical testing. The short answer is at the top; the reasoning and the concrete build plan follow.

---

## 1. Verdict

> **Use Unity as the simulator. Use Blender only as the asset pipeline that feeds it.**
>
> They are not competitors here — they solve different halves of the problem. Blender makes the *things*; Unity makes them *behave*, renders them from *virtual cameras in real time*, and — the decisive point — **can drive your actual MQTT broker and API as if it were real hardware.**

If you have time for only one, it is Unity. A Blender-only pipeline cannot test your platform; a Unity-only pipeline can (with uglier assets).

---

## 2. What you actually need the simulation to do

Be precise about the requirement, because "make a simulation" hides four different jobs:

| # | Job | Blender | Unity |
|---|---|---|---|
| J1 | **Visualise** the lot, barrier and layout for the report and the defence slides | ✅ Excellent (Cycles photorealism) | ⚠️ Good enough (HDRP is close, Built-in/URP is not) |
| J2 | **Generate labelled synthetic training data** for the slot-occupancy model before you have real footage | ✅ Possible via scripting / BlenderProc | ✅ Purpose-built (Perception package: randomisers + 2D bbox, instance and semantic segmentation labels emitted automatically) |
| J3 | **Simulate system behaviour over time** — cars arriving on a schedule, taking cards, occupying slots, leaving | ❌ No. Blender has no runtime agent loop. You would be animating a fixed script, not simulating. | ✅ Native. This is what a game engine is. |
| J4 | **Hardware-in-the-loop: drive the real platform from virtual sensors** — virtual camera → real inference service; virtual ultrasonic → real MQTT topic | ❌ No runtime, no networking | ✅ Yes. C# with an MQTT client publishes to Mosquitto exactly like an ESP32 would. |

**J3 and J4 are the ones that make the simulation worth building at all**, and Blender does neither. J1 is where Blender is genuinely better, and J1 is also the cheapest to satisfy — a handful of hero renders.

---

## 3. The decision, argued

### 3.1 Why Unity wins

1. **It replaces hardware you do not have yet.** Phase P1 of the delivery plan gives you a platform and a dashboard with nothing to feed them. A Unity scene publishing what the nodes publish (`spl/v1/zone/+/slots`, `spl/v1/sensor/+/readings`, `spl/v1/gate/+/event` and the rest) lets you build and demo the *entire* Admin dashboard and LED board before a single sensor is bought. This is the single highest-value thing the simulation does.
2. **Virtual ultrasonic is a cone of raycasts.** Thirteen rays across the beam (the axis, and rings at θ/4 and θ/2, whose edge is doc `04`'s footprint `D(d) = 2·d·tan(θ/2)`), with the nearest hit as the reading, because an ultrasonic sensor hears the first echo. You can then *inject faults*: Gaussian noise, echo dropouts, curved-surface scatter. That lets you test your filtering logic against failure modes you cannot reliably reproduce with real hardware on demand.
3. **Virtual cameras are real cameras.** A Unity `Camera` renders a mask of the zone's vehicles, and the zone node's own rule turns it into fill ratios (FR-5.3), with real perspective and real occlusion. The camera poses are derived from the bays by doc `04`'s rules (`platform/backend/scripts/sensor_geometry.py`), whose tests check the ≥ 20° elevation rule of doc `04` §3.5 and the bay's size in the image; the simulation renders from exactly those poses, so the validation is a report figure.
4. **Unity Perception gives labelled data for free.** The open-source Perception package (`Unity-Technologies/com.unity.perception`) provides domain randomisation (lighting, textures, object placement, camera pose) and emits 2D bounding boxes plus instance and semantic segmentation labels automatically. For slot occupancy you need *masks*, and hand-labelling masks is brutal. Synthetic masks are exact and free.
5. **You can scale the experiment past your budget.** The pilot instruments ten bays of the 60-bay lot; the simulation instruments all 60 with both sensors, and can build 200 to measure how the platform, the aggregator and the dashboard behave at that scale. That gives you a real "scalability" section (FR-10.5) instead of extrapolation.
6. **Licensing is fine.** Unity Personal is free below the revenue threshold; a student project is nowhere near it.

### 3.2 Where Blender still earns its place

- **Modelling the lot, barrier, bollards, signage, LED board and the sa bàn geometry.** Blender is a far better modeller than Unity. Model once, export glTF/FBX, import to Unity.
- **Hero renders for the report and the defence deck.** Four or five Cycles renders of the system look dramatically better than Unity screenshots and take an afternoon.
- **BlenderProc** is a legitimate alternative to Unity Perception *if* your only need were J2 (a static labelled image dataset) and you wanted to avoid learning C#. Since you need J3 and J4 anyway, this does not apply — but mention it in the report as the considered alternative.

*Amended 2026-10-05 (plan 3): the delivered simulation builds the lot and every vehicle from procedural primitives at their real dimensions (decision U5), so it needs no Blender asset to run. Blender stays the tool for the report's hero renders.*

### 3.3 The honest cost

| | Unity | Blender |
|---|---|---|
| Learning curve if new | ~2 weeks to productive C# + scene setup | ~1 week to productive modelling |
| Effort for this project's scope | 30–40 h | 10–15 h (assets + renders) |
| Risk | You spend three weeks on a game engine instead of on the ANPR model | Low |

**Risk control:** timebox the Unity work to 30 hours and build it in the order given in §5. Stop after Milestone S3 if you are behind — S1–S3 alone already deliver the value. Do not let the simulator become the project.

---

## 4. Simulation architecture

The simulation is a Unity 6 project in `sim/unity/` (the Universal Render Pipeline, MQTTnet 4.3, Newtonsoft JSON). It drives the real platform through the real broker, in place of the Python mock while it runs.

```
┌──────────────────────────── UNITY  sim/unity ─────────────────────────────┐
│  LotData.generated.cs  ← lot_geometry · sensor_geometry · nodes.yaml ·     │
│                           demo_fleet · journeys.py · sp_schemas.topics     │
│  LotBuilder: 60 bays, 7 zones, 4 lanes, 7 camera poles, 60 sonar frames    │
│                                                                             │
│  TrafficDirector ── Traffic (the mock's journeys) ── vehicles on paths      │
│     captures, card taps ▼                 ▲ barrier commands                │
│  Barriers: the arms, a retained GateStatus                                  │
│                                                                             │
│  VirtualSonar ×60 → 60 boxes         VirtualCamera ×7 → ZoneNode ×4        │
│  13-ray cone, noise, lost echoes,    class mask → bay index map →          │
│  5 pulses in the box's turn,         fill ratio, 0.45 / 0.25, 2-of-3,      │
│  median, 1.90 m, 2-of-3              frame health; frames on :8099         │
│                                                                             │
│  SimBridge: 14 MQTT connections, one per node, each with its will;         │
│  heartbeats, dropouts, the guard, the reset, ground truth over REST        │
└──────────────────────────────────┬──────────────────────────────────────────┘
                                   │ same topics, same sp_schemas payloads, sim=true
                                   ▼
              Mosquitto · FastAPI · Postgres/TimescaleDB · /admin · /board
```

- **Nothing is typed twice.** `sim/unity/tools/generate_lot_data.py` writes `LotData.generated.cs` from the platform's sources: the bays, zones, lanes and plan features from `lot_geometry.py`; the camera rigs and sonar mounts from `sensor_geometry.py`; the 15 node ids from `nodes.yaml`; the registered fleet and the type and colour mixes from `demo_fleet.py`; the scenario mix from the mock's `journeys.py`; the topic templates from `sp_schemas`. The DTOs are generated from the `sp_schemas` models by `generate_csharp_dtos.py`. Both generators' `--check` run in `check.py`'s `contract` gate, so a change to the lot, the nodes, the fleet, the mix or the contract either reaches Unity or fails the gate.
- **Vehicles physically occupy bays.** A port of the mock's journey state machine sends motorbikes and light vehicles (a sedan to a pickup; the car bays are one size, 2.5 × 5.0 m) through the four lanes on Poisson arrivals: a capture at the barrier line, a card tap, the barrier opening only on the platform's command, a bay, a dwell, the way out. A full class still comes to the gate, so `LOT_FULL` is exercised.
- **Two independent sensors on every bay.** They stand for the boxes of the base system and for the zone cameras of the optional upgrade (doc `01` AD-9). Sixty virtual boxes follow the rules of the real bridge (`edge/ceiling_box/bridge`, compared by a test): five pulses 60 ms apart every 2 s, each box in its own of six turns, the low median, the 1.90 m threshold and 2-of-3. Ten boxes speak as one `sonar-*` login, each decision its own message. Each box falls silent on its own; ten seconds after its last word its bay becomes `unknown`, and no other. How often that happens, 1/70 of the time for 40 to 70 s each, is an **assumption** (`boxSilentShare`): no box has run yet. Not modelled: the way over the Wi-Fi, a neighbour's pulse heard as an echo, the box's photo, and a failure of the bridge, which would take all sixty bays. `SPL_SONAR=nodes` brings back the earlier model, six nodes of ten sensors that fire one after another in a 1.8 s sweep and fall silent ten bays at a time, to repeat runs from before 2026-12-28. Seven virtual cameras on four zone nodes render a mask of their class's vehicles; a per-pixel bay index map built from the polygons in the retained zone config turns it into fill ratios; the 0.45 / 0.25 dead band, 2-of-3, and a frame-health check. A bin in a free bay is heard by the sonar and not seen by the camera; so is a motorbike in a car bay. The sources disagree for the reasons they would in the lot.
- **The nodes' own wire format.** One MQTT connection per simulated node (14; the board is the real kiosk), each with its last will, retained heartbeats every 5 s, and doc `06` §4.3's publishing rule: on change plus a 60 s keep-alive. A dropout of a zone node publishes the will and falls silent.
- **The mock or Unity, never both.** Both publish as the same node ids. Each listens for live heartbeats before it starts: Unity refuses to start while the mock publishes; the mock waits while Unity publishes and resumes on its own when Unity stops. At every start the previous simulator's open sessions are retired.
- **Ground truth for FR-10.** Unity posts each bay's true state (a vehicle's centre in it, or not) at the start and whenever it changes, checked once a second, so the evaluation endpoints with `include_sim=true` build confusion matrices before any hardware exists. It posts to `POST /api/internal/sim/ground_truth` with `SIM_CONTROL_TOKEN`, never with a user's login, and that route stores every row with `sim=true`; an operator's route, `POST /api/v1/evaluation/ground_truth`, never does, whatever its body says. Each row is stamped with the second the change was seen, so the latency (FR-10.3) is the sensors' own lag. The accuracy is scored with `settle_s=10`: both sensors take seconds to confirm a change (the camera's 2-of-3 on a 2 s tick up to 6 s; on the 3 s tick of the 2026-12-20 acceptance run 1.9–7.9 s), and scored at the instant, every sensor is scored on what it said before the change reached it. That run's 267 rows gave camera 22.5 % and ultrasonic 22.1 % at the instant, and 97.8 % and 99.6 % with the settle. The default, `settle_s=0`, stays the rule for an operator's truth, recorded once a change has settled. The delay is applied when the rows are scored, not built into Unity's stamp, so one row serves both the latency, which needs the instant, and the accuracy. The acceptance run's check 8 scores both sources this way and fails either below 90 %.
- **The calibration view.** Each zone's frame is served on port 8099. `push_calibration.py` projects every bay through the same rigs, writes the polygons and points each zone's `camera_url` at its frame, so `/admin/zones` shows the simulated view with the real polygons over it.

The critical constraint stands: **the simulation publishes exactly the payloads real hardware does**, from the schemas in `shared/sp_schemas`. If the simulator and the hardware could drift apart, the simulator would stop being a test and become a demo.

Every simulated payload carries `sim=true` (only the offline will cannot, and it is a node going away), and the evaluation queries leave simulated rows out unless asked. Do **not** let simulated events into the comparison study.

`sim/unity/tools/accept_run.py` runs the simulation for 20 minutes against a throwaway compose stack and checks ten things, from every payload conforming to the schemas to 30 frames a second. `sim/unity/README.md` covers setup and running; `sim/unity/SCENE.md` the coordinates, rigs and paths.

---

## 5. Build milestones

| # | Milestone | Status | Delivers |
|---|---|---|---|
| **S1** | Static scene: the 60-bay lot built from generated data — bays, aisles, roads, plazas, four gates, seven camera poles, sixty sonar frames, the LED board | Delivered (plan 3, 2026-10) | J1 partially; a visual for the report |
| **S2** | Vehicles: Poisson arrivals per class, kinematic paths through the gates to a promised bay, dwell, the way out; queues at the barriers; bins in free bays | Delivered (plan 3) | J3 — the behavioural simulation |
| **S3** | Virtual sonar and the bridge: 60 cone sensors on 6 nodes, round-robin at 60 ms, noise, lost echoes and scatter, publishing real MQTT with heartbeats, wills and dropouts | Delivered (plan 3) | **J4 — the platform is testable with zero hardware** |
| **S4** | Virtual cameras: class masks, fill ratios from the platform's own polygons, frame health, the calibration view; ground truth for FR-10 | Delivered (plan 3) | J4 for the camera path; the fill-ratio logic and the comparison pipeline validated |
| **S5** | Unity Perception: domain randomisation (sun angle, weather, vehicle models, colours, textures) and a labelled dataset export | Next | J2 — synthetic training data with exact masks |
| **S6** | Scale test: 200 bays, 20 cameras, platform throughput and dashboard responsiveness | Next | FR-10.5 scalability evidence |

S1–S4 came as one plan rather than four timeboxes, because the simulation drives the 60-bay lot the platform already runs, with both sensors on every bay. **Stop-loss** still applies to what is left: S5 and S6 earn their time only once the comparison study has real footage to measure against.

---

## 6. Blender task list (small, do it first)

*Amended 2026-10-05 (plan 3): not used. The simulation builds the lot and every vehicle from procedural primitives at their real dimensions (decision U5), so it needs no asset and no licence. The list stays for the report's hero renders, which remain optional.*

1. Model the lot slab, slot line markings, kerbs, two barrier arms, two gate housings, a pole with the zone camera, an LED board frame. Keep it low-poly — it goes into a real-time engine.
2. Bake simple materials; export **glTF 2.0** (better Unity import than FBX for PBR materials).
3. Render 4 hero images at 1920×1080 in Cycles: overall lot, entry gate close-up, slot with overhead sensor, LED board in context. These go in the report and the defence deck.
4. If you build a physical 1:10 sa bàn, use the same Blender model to produce the cutting/laser plan and the 3D-printed sensor bracket STLs. That is a real reuse of the modelling effort, not busywork.

---

## 7. What the simulation must **not** be used for

State these limitations explicitly in the report — examiners test whether you know the boundary of your own tool.

| Do not claim | Why |
|---|---|
| ANPR accuracy from synthetic plates | Synthetic plates lack real motion blur, dirt, glare, plate deformation and the retroreflective response of real plates under IR. Synthetic ANPR numbers are meaningless. |
| Ultrasonic accuracy from raycasts | A raycast models geometry, not acoustics. It cannot reproduce echo scatter from curved panels, multipath, or temperature-dependent sound speed. Use it to test your *filtering logic*, not to produce accuracy figures. |
| Final slot-occupancy accuracy from synthetic data alone | Sim-to-real gap. Use synthetic data to **pre-train**, then fine-tune on ≥ 500 real frames, and report both numbers so the transfer is visible. |
| Real-world latency | Simulated network conditions are not your Wi-Fi at 3 p.m. |

The legitimate claims are: platform correctness, dashboard behaviour under load, scalability, filtering-logic robustness, camera-placement optimisation, and pre-training data.

---

## Sources

- [Unity Perception package (open source, Unity-Technologies)](https://github.com/Unity-Technologies/com.unity.perception) — randomisers, automatic 2D bbox / instance / semantic segmentation labels
- [Unity Perception: Generate Synthetic Data for Computer Vision (arXiv 2107.04259)](https://www.arxiv-vanity.com/papers/2107.04259/)
- [Unity blog — Perception 1.0: expanding the toolbox for synthetic data](https://blog.unity.com/engine-platform/perception-open-source-toolbox-for-synthetic-data)
- [Unity-Technologies/SynthDet — reference synthetic-data project](https://github.com/Unity-Technologies/SynthDet)
- [Synthetic data generation: using Unity and Blender for computer vision](https://neuronix.us/?p=71)
- [BlendersSynth / BlenderProc-style synthetic rendering for Blender](https://pypi.org/project/blendersynth/0.0.1)

---

## Revision history

| Date | Plan | Sections | Change |
|---|---|---|---|
| 2026-10-05 | 3 (`docs/superpowers/specs/2026-10-05-unity-lot-simulation-3-design.md` §10) | §3.1, §3.2, §4, §5, §6 | The Unity simulation was built for the 60-bay lot: generated data, both physical sensors on every bay, one connection per node, the guard between the mock and Unity, ground truth and the calibration view. S1–S4 are delivered and S5 and S6 are next. The Blender list is not used, because the lot and the vehicles are procedural primitives. §7's limits stand unchanged. |
| 2026-12-20 | — (the FR-10 fix after the 2026-12-20 acceptance run) | §4 | Unity's ground truth goes to the simulator's own route and is stored as simulated, and needs no operator login. It is scored with `settle_s=10`, because it is stamped at the instant a bay changes, and check 8 holds each source to 90 % accuracy. |
| 2026-12-26 | — (the restart, storage and delay fixes after the Phase 1 measurements) | §4 | The virtual cameras read every 2 s and the virtual sonars take three pings, as doc `04` now asks. |
| 2026-12-27 | Box first (`docs/superpowers/specs/2026-12-27-box-first-design.md`) | §4 | Says what the two virtual sensors stand for since the boxes became the base system, and how the simulated nodes differ from boxes. |
| 2026-12-28 | Single boxes (`docs/superpowers/specs/2026-12-28-single-boxes-in-unity-design.md`) | §4 | Unity models sixty boxes that measure in turns and fall silent one by one. The nodes of ten sensors stay selectable. |
