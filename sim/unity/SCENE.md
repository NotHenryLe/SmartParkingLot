# Scene reference

Everything here is built by **Smart Parking → Build Scene**, from `LotLayout.cs`.
This document is for checking and adjusting it, not for placing things by hand —
positions computed twice are positions that eventually disagree, and a sensor
mount nudged 20 cm in the editor changes every distance the "sensor" reports in a
way that looks like noise.

---

## Axes

```
                    row A  (zone 1)  z ∈ [+3, +8]
        A1      A2      A3      A4      A5
     ┌──────┬──────┬──────┬──────┬──────┐        +z
     │      │      │      │      │      │         ▲
  ───┴──────┴──────┴──────┴──────┴──────┴───      │
                                                  │
  entry ═══════════ aisle, z = 0 ═══════════ exit ├──▶ +x
  x = −16                                  x = +16
  ───┬──────┬──────┬──────┬──────┬──────┬───
     │      │      │      │      │      │
     └──────┴──────┴──────┴──────┴──────┘
        B1      B2      B3      B4      B5
                    row B  (zone 2)  z ∈ [−8, −3]
```

- **+x** runs along the rows; cars drive in from the entry gate along `z = 0`.
- **+z** separates the rows. Row A is positive, row B negative.
- **+y** is up. Ground is `y = 0`.
- World origin is the centre of the aisle, centre of the lot.

---

## Computed positions

With the default `SimConfig` (5 slots per row, 2.5 × 5.0 m bays, 6 m aisle):

| Object | Position | Notes |
|---|---|---|
| Slot A*i* centre | `(−5.0 + 2.5·i, 0, 5.5)` | i = 0…4, so A1 is at x = −5.0 |
| Slot B*i* centre | `(−5.0 + 2.5·i, 0, −5.5)` | |
| Sonar A*i* | `(−5.0 + 2.5·i, 2.4, 5.25)` | H = 2.4 m, 2.25 m behind the front line |
| Sonar B*i* | `(−5.0 + 2.5·i, 2.4, −5.25)` | |
| Camera A | `(0, 5.5, −2.0)` looking at `(0, 0, 5.5)` | across the aisle at its own row |
| Camera B | `(0, 5.5, +2.0)` looking at `(0, 0, −5.5)` | |
| Entry gate | `(−16.25, 0, 0)` | ≈10 m from the lot edge |
| Exit gate | `(+16.25, 0, 0)` | |
| Spawn | `(−41.25, 0, 0)` | off-screen |
| Despawn | `(+41.25, 0, 0)` | |

Sensor index is `row × 5 + i`, so A1…A5 are 0–4 and B1…B5 are 5–9. That is the
`sensor_index` the platform stores, and it is what `slots.sonar_index` should be
set to.

---

## Why the cameras sit where they do

Doc 04 §3.5 sets two floors, and both are checked by **Smart Parking → Report
Geometry**, which prints them to the console:

| Rule | Value here |
|---|---|
| Elevation to the farthest monitored slot corner ≥ 20°, prefer ≥ 25° | **25.0°** |
| Slot short side in the image ≥ 80 px, prefer ≥ 120 px | **≈214 px** |

The camera for row A is placed *across the aisle*, at `z = −2.0`, looking back at
row A. Putting it over its own row would look tidier and would fail the elevation
rule: the angle to the far corner would collapse and cars would occlude one
another, which is exactly the degenerate polygon doc 04 warns about.

Two cameras rather than one, because doc 04 §3.5 says plainly that two cheap
cameras beat one badly-placed one, and one camera cannot reach 20° for both rows
without an implausible mast.

**Vertical FoV is 60°, giving 91.5° horizontal** — the ~90° doc 04 §3.5
specifies. Do not lower it. A camera tilted 25° downward covers less of the
ground plane than a flat-on calculation suggests; at 45° the end slots fall
outside the frame entirely and their fill ratios read as though the bays were
half the size. `tools/push_calibration.py --compare` projects all forty corners
and reports whether any land outside.

---

## Why the sonars sit where they do

Doc 04 §4.4, overhead mounting:

- **H = 2.4 m.** A 20° cone spreads to 0.85 m at the floor, and even a worst-case
  40° cone spreads to 1.75 m — inside a 2.5 m bay with 0.37 m clear each side. No
  cross-talk into the neighbouring slot.
- **2.25 m behind the front line**, so the beam lands on the bonnet, windscreen
  or roof regardless of how far forward the car parks.
- **Occupied below 1.90 m** (H − 0.50). A sedan roof reads 0.95 m, an SUV 0.65 m,
  a bonnet 1.30 m — every case at least 0.6 m clear of the threshold.

The visible housings in the scene are not decoration. They are there because the
gantry they imply is, per doc 04 §4.4, the single biggest practical disadvantage
of the ultrasonic solution — the camera needs one pole for ten slots, the
ultrasonic needs structure over every one — and that belongs in the comparison
chapter rather than being invisible.

---

## Layers

Two layers must exist before **Build Scene** runs. It checks and refuses rather
than proceeding, because the failure is otherwise baffling.

| Layer | Holds | Why it must be separate |
|---|---|---|
| `SplVehicle` | Every spawned car | The mask camera culls to this layer alone. On Default it would capture the ground plane too and every fill ratio would read 1.0 |
| `SplObstacle` | Bins, motorbikes | Deliberately excluded from the mask. The sonar sees them, the camera does not — doc 01 §7's genuine disagreement |

Add both under **Project Settings → Tags and Layers → Layers**.

---

## Object tree after building

```
SmartParkingSim
├── Ground
├── SlotMarkings
│   └── Slot A1 … Slot B5        (side lines only, as a real bay is marked)
├── SonarSensors
│   └── Sonar A1 … Sonar B5      VirtualSonar + housing
├── ZoneCameras
│   ├── ZoneCamera A (zone 1)    Camera + VirtualCamera
│   ├── ZoneCamera B (zone 2)
│   └── Mast ×2
├── Gates
│   ├── Gate gate-in-01          GateController + BarrierHinge/BarrierArm
│   └── Gate gate-out-01
├── Sun
└── Services
    ├── SimBridge                one MQTT connection per node, each with its own LWT
    ├── HeartbeatPublisher       5 s beats; toggle a node offline here to demo UNKNOWN
    ├── SonarNode                round-robin sweep over the ten sensors
    ├── ZoneNode                 3 s tick over the two cameras
    ├── SnapshotServer           :8099, JPEG per zone
    ├── TrafficDirector          Poisson arrivals, slot reservation, obstacles
    └── GroundTruthPublisher     posts the true state over the REST API
```

---

## Things worth trying once it runs

| To see | Do |
|---|---|
| Slots go UNKNOWN when a node dies | On `HeartbeatPublisher`, add `sonar-a` to **Offline Nodes**. Within ~23 s the dashboard shows UNKNOWN for the ultrasonic source |
| A real source disagreement | Wait for an obstacle (or set `obstacleIntervalMinS` low). Sonar reports occupied, camera reports free, and neither is broken |
| The barrier actually obeying the platform | Fill the lot. The next car sits at the arm, gets no `cmd: open`, and turns around |
| The calibration loop | Run `push_calibration.py`, open `/admin/zones`, drag a polygon off a bay, save — the fill ratio for that slot changes within one tick, with no restart |
| The camera-placement argument | Change `cameraHeight` and run **Report Geometry**. This is how the mounting position is derived before anyone drills a hole, and it is a report figure |
| A lorry in a car bay | Raise the `truck` weight in `VehicleCatalog`. It is taller than the 2.4 m mount, so the sonar sits inside its bounding box and returns nonsense — a real failure mode worth characterising |
