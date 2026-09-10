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

1. **It replaces hardware you do not have yet.** Phase P1 of the delivery plan gives you a platform and a dashboard with nothing to feed them. A Unity scene publishing to `spl/v1/slot/+/state` and `spl/v1/gate/+/event` lets you build and demo the *entire* Admin dashboard and LED board before a single sensor is bought. This is the single highest-value thing the simulation does.
2. **Virtual ultrasonic is a raycast.** A `Physics.Raycast` from a virtual sensor transform, returning `hit.distance`, is a faithful model of an overhead ultrasonic sensor — including the cone, if you use `SphereCast` with the radius derived from `D(d) = 2·d·tan(θ/2)`. You can then *inject faults*: add Gaussian noise, force echo dropouts, simulate a curved-surface scatter failure. That lets you test your filtering logic against failure modes you cannot reliably reproduce with real hardware on demand.
3. **Virtual cameras are real cameras.** A Unity `Camera` renders to a `RenderTexture`, which you encode and push to your inference service over HTTP or write to a virtual video device. Your zone node cannot tell the difference. You can then sweep camera height and angle in the simulator to *derive* the optimal mounting position before drilling a single hole — which directly validates the ≥ 20° elevation rule in doc `04` §3.5, and that validation is a report figure.
4. **Unity Perception gives labelled data for free.** The open-source Perception package (`Unity-Technologies/com.unity.perception`) provides domain randomisation (lighting, textures, object placement, camera pose) and emits 2D bounding boxes plus instance and semantic segmentation labels automatically. For slot occupancy you need *masks*, and hand-labelling masks is brutal. Synthetic masks are exact and free.
5. **You can scale the experiment past your budget.** You have 10 physical slots. In Unity you can build 200 and measure how the platform, the aggregator and the dashboard behave at that scale. That gives you a real "scalability" section (FR-10.5) instead of extrapolation.
6. **Licensing is fine.** Unity Personal is free below the revenue threshold; a student project is nowhere near it.

### 3.2 Where Blender still earns its place

- **Modelling the lot, barrier, bollards, signage, LED board and the sa bàn geometry.** Blender is a far better modeller than Unity. Model once, export glTF/FBX, import to Unity.
- **Hero renders for the report and the defence deck.** Four or five Cycles renders of the system look dramatically better than Unity screenshots and take an afternoon.
- **BlenderProc** is a legitimate alternative to Unity Perception *if* your only need were J2 (a static labelled image dataset) and you wanted to avoid learning C#. Since you need J3 and J4 anyway, this does not apply — but mention it in the report as the considered alternative.

### 3.3 The honest cost

| | Unity | Blender |
|---|---|---|
| Learning curve if new | ~2 weeks to productive C# + scene setup | ~1 week to productive modelling |
| Effort for this project's scope | 30–40 h | 10–15 h (assets + renders) |
| Risk | You spend three weeks on a game engine instead of on the ANPR model | Low |

**Risk control:** timebox the Unity work to 30 hours and build it in the order given in §5. Stop after Milestone S3 if you are behind — S1–S3 alone already deliver the value. Do not let the simulator become the project.

---

## 4. Simulation architecture

```
┌──────────────────────── UNITY ────────────────────────┐
│                                                        │
│  Scene: 2×5 slot lot, entry/exit gates, 10 m approach  │
│                                                        │
│  ┌──────────────┐   ┌───────────────┐  ┌────────────┐ │
│  │ VehicleAgent │   │ VirtualSonar  │  │ VirtualCam │ │
│  │ - spawn by   │   │ - SphereCast  │  │ - Camera → │ │
│  │   Poisson λ  │   │ - noise, drop │  │  RenderTex │ │
│  │ - NavMesh to │   │ - 60 ms RR    │  │ - JPEG enc │ │
│  │   free slot  │   └───────┬───────┘  └──────┬─────┘ │
│  │ - dwell time │           │                  │       │
│  │ - exit       │           │                  │       │
│  └──────┬───────┘           │                  │       │
│         │                   │                  │       │
│  ┌──────▼───────────────────▼──────────────────▼─────┐ │
│  │        SimBridge  (MQTTnet client, C#)            │ │
│  └───────────────────────┬───────────────────────────┘ │
└──────────────────────────┼─────────────────────────────┘
                           │ same topics, same payload schema
                           │ as the real ESP32 / Pi nodes
                           ▼
              ┌────────────────────────┐
              │  Mosquitto (real)      │
              └───────────┬────────────┘
                          ▼
        ┌───────────────────────────────────┐
        │ FastAPI ingestor · Postgres/TSDB  │  ← the REAL platform
        │ Admin dashboard · /board          │     under test
        └───────────────────────────────────┘
```

The critical constraint: **SimBridge must publish the exact same payloads as real hardware**, produced by the same schemas in `shared/sp_schemas`. Generate the C# DTOs from the JSON Schema that `sp_schemas` emits. If the simulator and the hardware can drift apart, the simulator stops being a test and becomes a demo.

Add a `sim=true` flag on every simulated payload so simulated data can be excluded from the evaluation queries. Do **not** let simulated events into the comparison study.

---

## 5. Build milestones (timeboxed, in priority order)

| # | Milestone | Hours | Delivers |
|---|---|---|---|
| **S1** | Static scene: lot geometry, 10 slot markers, 2 gates, LED board plane. Blender assets imported. | 6 | J1 partially; a visual for the report |
| **S2** | `VehicleAgent`: cars spawn on a Poisson arrival process, drive the 10 m approach via NavMesh, park in a chosen free slot, dwell, leave | 8 | J3 — the behavioural simulation |
| **S3** | `VirtualSonar` + `SimBridge`: 10 raycast sensors, round-robin at 60 ms, noise + dropout injection, publishing real MQTT | 8 | **J4 — the platform is now testable with zero hardware** |
| **S4** | `VirtualCam`: RenderTexture → JPEG → POST to the zone node's inference endpoint; slot polygons calibrated in the sim | 8 | J4 for the camera path; lets you validate the fill-ratio logic |
| **S5** | Unity Perception: domain randomisation (sun angle, weather, car models, colours, textures) + labelled dataset export | 8 | J2 — synthetic training data with exact masks |
| **S6** | Scale test: 200 slots, 20 cameras, measure platform throughput and dashboard responsiveness | 4 | FR-10.5 scalability evidence |

**Stop-loss:** if you are behind schedule after S3, ship S1–S3 and drop S4–S6. S1–S3 already give you the report figures and the ability to develop the dashboard without hardware.

---

## 6. Blender task list (small, do it first)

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
