# 04 — Parking-Slot Monitoring: Two Solutions

Covers FR-5.x (camera + deep learning) and FR-6.x (ultrasonic), and the framework for FR-10.x (the comparison).

---

## 1. The two solutions at a glance

**Since 2026-12-27 the box is the base system** (Solution B: an ultrasonic sensor and an ESP32-CAM over every bay, §4.8). The zone cameras with deep learning (Solution A, §3) are an optional upgrade behind it. §6.5 says how much the upgrade adds.

| | **Solution A — Zone camera + DL** | **Solution B — A box with an ultrasonic sensor per slot** |
|---|---|---|
| Unit of deployment | 1 camera per zone: a motorbike finger of 10 bays (nadir) or a car row of 5 (oblique) | 1 box per bay |
| Output | `fill_ratio ∈ [0,1]` → state | distance in mm → state |
| Sees | Whether a *vehicle-shaped object* covers the slot | Whether *anything* is above/in front of the sensor |
| Fails when | Heavy occlusion, extreme glare, camera down | Curved surface scatters the echo, non-vehicle obstacle, no ceiling to mount on |
| Marginal cost of slot N+1 | ~0 until the camera's coverage is exhausted | Fixed, one box of ~290 000 VND + power cable + mounting labour |
| Extra data it gives you free | Vehicle position, orientation, badly-parked detection, occupancy % per slot | The distance, and a close photo of the bay for the operator |
| Role in this project | **Optional upgrade**, second source | **Base system**, primary source |

Both write to the same `slot_events` table with different `source` values. Neither is authoritative over the other in storage — only in *display*, via the per-slot `primary_source` setting.

---

## 2. Why "occupancy percentage" is the right formulation

You proposed deriving Available/Occupied from a *slot occupation percentage* rather than a binary detection. That instinct is correct, and it is worth stating the reason explicitly in the report:

1. **A bounding box lies about area.** A car viewed obliquely produces an axis-aligned box that spills 20–40 % of its area into the neighbouring slot. Two adjacent boxes both "hit" the slot between them. An area ratio computed from a **segmentation mask** does not have this problem.
2. **It gives you a tunable decision instead of a fixed one.** A ratio lets you set the operating point after measuring, and lets you show an ROC/threshold-sweep curve in the report. A binary detector gives you one point and nothing to discuss.
3. **It makes the dead band possible.** Hysteresis needs a continuous quantity. This is what removes state flicker while a car manoeuvres.
4. **It is a richer artefact.** `fill_ratio = 0.72` stored on every event lets you diagnose disagreements after the fact. Storing only `occupied` throws that away.

So: **use instance segmentation, not detection**, and store the ratio, not just the state.

---

## 3. Solution A — camera + deep learning (optional upgrade)

### 3.1 Method

```
frame  →  YOLO11n-seg (COCO, the zone's class set)  →  N instance masks
                                                          │
for each slot polygon P_i:                                │
    fill_i = area( ⋃_j (mask_j ∩ P_i) ) / area(P_i)  ◀────┘
    state_i = hysteresis( fill_i, previous_state_i )
    confirm with N-of-M over the last 3 ticks
    emit slot_event(slot_id, state, fill_ratio, source='camera', conf)
```

**The class set follows the zone's vehicle class** (`zones.accepts`): a motorbike finger counts `motorcycle` masks, a car row counts `car`, `bus` and `truck` masks (§3.6).

**Thresholds (starting values, to be tuned on your own data):**

| Parameter | Value | Note |
|---|---|---|
| `T_occupied` | 0.45 | fill ≥ this → candidate OCCUPIED |
| `T_free` | 0.25 | fill ≤ this → candidate FREE |
| dead band | 0.25 – 0.45 | hold previous state |
| confirmation | 2 of last 3 ticks | |
| tick interval | 2 s | A change needs two readings, so 3 s misses NFR-1's p95 of 5 s (doc `01` §6) |
| detector confidence | 0.35 | lower than default: a partly-occluded car is still a car |

Tune `T_occupied` and `T_free` by sweeping them against your ground-truth set and plotting accuracy vs threshold. That sweep is a figure in your report.

### 3.2 Model choice and the latency evidence

A published benchmark of exactly this problem (pixel-wise ROI selection for parking-slot occupancy, YOLOv8/v9/v10/v11) reports, at 768 × 1024 input:

| Model | RTX 4060 Ti | Raspberry Pi 4 | Raspberry Pi 3 | Balanced accuracy |
|---|---|---|---|---|
| YOLOv8n | 16 ms | ~1 s | ~2 s | 94.86 % |
| YOLOv10n | 18 ms | ~1 s | ~2 s | 97.32 % |
| YOLOv11n | 17 ms | ~1 s | ~2 s | 95.10 % |
| YOLOv9e | 31 ms | ~16 s | ~92 s | **99.68 %** (best) |

**What this means for the pilot finger's 10 bays.** Your latency ceiling is 10 s and your target is 5 s, with a 2 s tick, which leaves about 600 ms for the inference (doc `01` §6). A nano model takes ~1 s on a Raspberry Pi 4 CPU and roughly 2–3× less on a **Raspberry Pi 5**, 0.35–0.5 s, which fits the budget on paper. In simulation the camera's p95 was 4.5 s without any inference, so the node may still miss 5 s (doc `01` §6). This is an estimate until it is measured on the node. So:

> **You do not need an AI accelerator for the pilot's 10 bays**, nor for any zone node of the lot, each of which runs one or two cameras. Buy one only if a node runs more than ~4 zone cameras or the tick drops below 1 s.

That is a concrete, defensible finding, and it is the kind of engineering judgement that reads well in a report. Note the flip side honestly: the accuracy gap between nano (95.1 %) and the heaviest model (99.7 %) is real, and the heavy one takes 16 s a picture on a Raspberry Pi 4. These figures come from one lot of 16 bays and one camera, without any training on it, so FR-5.6's 95 % is not safe with a nano model as published. Hochuli et al. trained MobileNetV3 on PKLot and tested it on eleven cameras it had never seen: 95.5 % on average, but from 84.8 to 99.7 %, depending on the camera. **Fine-tune on your own lot and measure.**

**Recommendation:** `YOLO11n-seg`, fine-tuned on ~500 frames from your own zone camera, exported to ONNX. Keep `YOLOv9e` or `YOLO11m-seg` as an offline "oracle" run on recorded video to generate semi-automatic ground truth — this saves you enormous manual labelling effort for FR-10.1.

### 3.3 The baseline you should also implement (cheap, and it strengthens the report)

The classical approach is a **per-slot patch classifier**: crop each slot polygon, warp to 224 × 224, run a small CNN, get occupied/free. The mAlexNet / CarNet / MobileNetV3 lineage on PKLot and CNRPark-EXT reaches ~98 % accuracy. An improved MobileNetV3 reports 97.69 % on the test part of CNRPark-EXT, where the unchanged MobileNetV3 has 93.53 %, and 98.01 % on average when it is trained on one of the two sets and tested on the other.

It costs you about 3 hours to implement on top of the polygons you already have, and it gives you a **third row in every comparison table** (patch-classifier vs segmentation vs ultrasonic). It is also the more robust method when slots are heavily occluded, because it never has to separate two overlapping cars.

### 3.4 Calibration

Slot polygons are configuration, not code.

- Store as GeoJSON-style point arrays in the `slots.polygon` column, in **normalised image coordinates** (0–1), so a camera resolution change does not invalidate them.
- Draw them from the **dashboard**, over a live frame, with an SVG canvas editor (see `06`). This is much better than a desktop tool: the person calibrating is standing at the lot with a laptop, and re-calibration after someone bumps the camera must not require a redeploy.
- Ultralytics ships a `ParkingPtsSelection()` GUI that produces a `bounding_boxes.json` of polygons — use it as a **reference implementation and a bootstrap**, then import that JSON into your DB. Do not make it your production calibration path; it is a local Tkinter tool and your operators are on the dashboard.
- Store a `calibration_frame` image with each zone so you can visually diff after a camera nudge.

### 3.5 Camera placement rules

**Motorbike fingers are watched from straight overhead.** A motorbike aisle is 2.5 m wide, so a camera in it stands 2.35 m from the centreline of either row. To see 5 m of row each way from there it would need **130° horizontal**, and no lens at this price does that: oblique placement is arithmetically impossible in a motorbike aisle. A camera **4.5 m over the aisle centre, looking straight down (nadir)**, sees the whole finger:

| | Motorbike finger | Car row |
|---|---|---|
| Pose | nadir, over the aisle centre | oblique, across the aisle |
| Height | 4.5 m | 5.5 m |
| Footprint | 9.2 × 5.2 m, over a 6.9 × 5.0 m finger | — |
| Bay short side in the image, at 1280×720 | **139 px** | **138 px** |
| Elevation | 90° (nadir) | **25.0°** |
| Bays off the frame | 0 | 0 |

Both clear the ≥ 80 px floor below and its ≥ 120 px preference at 1280×720. Nadir also removes vehicle-on-vehicle occlusion entirely, and it costs nothing here: a zone camera only measures occupancy, and the vehicle is classified at the gate camera, where the view is oblique and the plate is legible.

**Rules for an oblique camera (the car rows), and the pixel floor for both:**

| Rule | Value | Why |
|---|---|---|
| Elevation angle to the farthest monitored bay | ≥ 20°, prefer ≥ 25° | Below this, cars occlude each other and the polygon degenerates |
| Bay short side in the image | ≥ 80 px, prefer ≥ 120 px | Below this the mask is too coarse for a meaningful area ratio. Nadir cameras must meet it too |
| Height | 4–6 m | The lot's car cameras stand at 5.5 m and see their row at 25° |
| Lens | Wide: 2.8 mm on 1/2.8" over a finger; 2.8–4 mm over a car row | The nadir footprint of 9.2 × 5.2 m from 4.5 m needs about 91° × 60° (`2 · atan(4.6 / 4.5)`, `2 · atan(2.6 / 4.5)`) |
| Direction | Not facing the low sun; prefer looking north (or south) | |
| Night | IR illuminator + IR-cut removal | |
| Weatherproofing | IP66 housing if outdoors | |

If one position cannot give ≥ 20° to every bay of a row, **use two cameras.** Two cheap cameras beat one badly-placed one, and the marginal cost is small compared with the accuracy you lose to obliquity.

### 3.6 Robustness measures

| Threat | Mitigation |
|---|---|
| Camera nudged/rotated | Periodic ORB feature match against the stored `calibration_frame`; if the homography drifts beyond a threshold, raise a `calibration_drift` alert |
| Blur / lens dirt | Laplacian variance below a threshold → mark zone slots UNKNOWN |
| Sudden darkness / lights off | Mean brightness check → UNKNOWN |
| Pedestrian crossing a slot | Dead band + N-of-M confirmation; also, `person` is not in the vehicle class set so it produces no mask |
| Motorbike parked in a car bay | The class set follows the zone's class (§3.1), so a motorbike in a car bay produces no mask there: the camera sees the bay FREE while the ultrasonic sensor reports it occupied. Recommendation: log it as `slot_misuse` — that is a feature, not a bug — and keep the disagreement for the comparison chapter |
| Shadows | Segmentation masks are far less shadow-sensitive than background subtraction; this is a reason to prefer DL over classical CV, and worth one paragraph in the report |
| Water/reflection on wet tarmac | Fine-tune with rainy-day frames |

---

## 4. Ultrasonic sensing — the physics you need

This is the part you said you did not know, so this section derives it rather than asserting it.

### 4.1 Beam geometry

An ultrasonic transducer radiates a **cone**, not a ray. For a cone of full angle θ, the diameter of the footprint at distance *d* is:

```
D(d) = 2 · d · tan(θ / 2)
```

### 4.2 What the beam angle of an HC-SR04 actually is

The datasheet figure usually quoted is **"measuring angle ≤ 15°"**. Independent bench measurements tell a more useful story:

| Distance | Measured half-angle | Full angle |
|---|---|---|
| 15 cm | ~20° | ~40° |
| 15 → 45 cm | falls from ~20° to ~9° | 40° → 18° |
| 45 → 145 cm | roughly constant ~10° | ~20° |
| beyond 145 cm | decreases ~0.06°/cm | narrowing |
| large flat target aimed at the sensor, > 125 cm | up to ~23.5° | ~47° |

Two conclusions that matter for design:

1. **For guaranteed detection, assume a narrow cone (~15° full).** This is the conservative number for *whether you will see the target*.
2. **For cross-talk analysis, assume a wide cone (~40–47° full).** This is the conservative number for *whether you will see the neighbour's car*.

Design with both numbers, in opposite directions. This is exactly the mistake most student projects make — they use 15° for both and then cannot explain their false positives.

Also critical: **detection depends on target area and orientation, not just angle.** A small target needs favourable aiming; a large flat target perpendicular to the beam is detected far outside the nominal cone. A car's *curved* flank scatters the echo away from the receiver, which is the dominant false-negative mode of the whole solution.

### 4.3 Sensor options

| Sensor | Range | Beam angle | Notes |
|---|---|---|---|
| **HC-SR04** | 2–400 cm | ≤ 15° nominal (~20° effective mid-range) | ~2 USD, 5 V, not waterproof, 40 kHz. The default choice for indoor/covered. |
| **JSN-SR04T (v2/v3)** | 25–450 cm | **< 50°** | Waterproof probe, 40 kHz, 5 V. **Note the 25 cm blind zone** and the much wider beam. **Excluded from motorbike bays:** taking 60° as the conservative cross-talk figure for this wider beam, its cone reaches a motorbike in the neighbouring bay at every object height (§4.4); even at its nominal 50°, the saddle and the low scooter already bleed. On a car bay, use it only if the install is exposed to rain. |
| **VL53L1X (laser ToF, not ultrasonic)** | up to 4 m (long mode), ~1.3 m (short mode) | **27°, and the ROI is programmable** so you can narrow it | I²C, mm resolution, immune to target colour/texture. **But** long-distance mode range is significantly degraded by ambient light — a problem in Vietnamese daylight. Excellent indoors, questionable in an open lot. |
| Magnetometer (in-ground) | — | — | The most robust outdoor option in industry, but out of scope for this budget. Mention it in the "scalability" discussion as the commercial alternative. |

### 4.4 Mounting geometry — three options

#### Option 1: OVERHEAD (recommended)

Sensor on the ceiling / gantry, pointing straight down at the slot.

```
            sensor at H = 2.4 m
                  │
                  │  cone
                 /│\
                / │ \
               /  │  \
              /   ▼   \
        ┌────────────────────┐  car roof at 1.45 m  → measured d = 0.95 m
        │      🚗            │
   ─────┴────────────────────┴─────  floor          → measured d = 2.40 m
        |◀── slot width 2.5 m ──▶|
```

**What decides bleed is the cone's diameter at the height of the object, not at the floor.** The sensor sees a neighbouring vehicle only if its cone is wider than the gap at the height where that vehicle is.

**On a car bay the floor is the worst case**, because a car fills its bay from the floor up and the cone is widest there. Footprint at H = 2.4 m:

| Assumed beam | D = 2 · 2.4 · tan(θ/2) |
|---|---|
| 15° (conservative detection) | **0.63 m** |
| 20° (effective mid-range) | 0.85 m |
| 40° (worst case, large flat target) | **1.75 m** |

A standard car bay is 2.5 m wide. Even the worst-case 1.75 m footprint stays **inside** the bay with 0.37 m clearance on each side. → **No cross-talk into the neighbouring bay.**

**A motorbike bay is 1.0 m wide**, narrower than the cone at the floor (1.29 m at 30°). But a motorbike's parts stand well above the floor: a handlebar is 1.10 m up, only 1.30 m from the sensor, where the cone at 30° is `2 × 1.30 × tan 15° = 0.70 m` across. The margin between the cone's edge and a motorbike parked normally in the next bay (its nearest part 0.15 m inside its own bay, so `margin = 0.65 m − D/2`):

| Beam | Handlebar 1.10 m | Saddle 0.78 m | Low scooter 0.55 m |
|---|---|---|---|
| 20° | +0.42 m clear | +0.36 m | +0.32 m |
| **30° (HC-SR04)** | **+0.30 m** | **+0.22 m** | **+0.15 m** |
| 40° | +0.18 m | +0.06 m | **−0.02 m bleed** |
| 60° (JSN-SR04T) | −0.10 m | −0.29 m | −0.42 m |

At these distances (1.3–1.85 m from the sensor) the bench-measured HC-SR04 cone is about 20° (§4.2), so 30° is the design figure with margin, and at 40°, the low end of §4.2's cross-talk range, only a low scooter bleeds, by 2 cm. At 47°, its top (a large flat target aimed at the sensor), the saddle and the low scooter would bleed too (−0.05 and −0.15 m); a saddle is smaller and more curved than that target, so the pilot measures this case with T9's reference targets. The worst case, a low scooter pushed hard against the shared boundary, leaves 30° with no margin (0.004 m). So:
- **HC-SR04 is usable per bay on motorbikes.** Round-robin firing (§4.5) already guarantees no two sensors fire together, so this is beam geometry only.
- **JSN-SR04T is excluded from motorbike bays** (§4.3).

**Decision threshold:** `occupied if measured_distance < H − 0.50 m` (i.e. < 1.90 m), for both classes.
Car margins: sedan roof 1.45 m → reads 0.95 m; SUV roof 1.75 m → reads 0.65 m; bonnet 1.10 m → reads 1.30 m. Motorbike margins: handlebar → reads 1.30 m; saddle → 1.62 m; rear rack → 1.55 m. Every case is at least 0.28 m clear of the threshold, so a two-wheeler needs no other threshold. Overhead is the right answer for both.

> **Answer to your question: 1 sensor per bay, mounted overhead, is sufficient.** On a car bay, place it over the middle of the bay, ~2.0–2.5 m back from the front line, above the bonnet/windscreen/roof region of a typical car regardless of how far forward it parks. On a motorbike bay, place it **1.0 m behind the front line**, over the saddle and handlebar; the car rule would land behind the bike on a 2.2 m bay.

**Requirement:** you need something to mount on at ~2.4 m. A covered car park has this. An open lot does not — you need a gantry or a pole-and-cross-arm per row. **This mounting requirement is the single biggest practical disadvantage of the ultrasonic solution and belongs prominently in your comparison chapter**. A box hangs in the same place and needs the same structure, because the camera needs one pole per zone (a motorbike finger of ten bays, a car row of five) while the ultrasonic needs a structure over every bay.

#### Option 2: FRONT-FACING (cheap outdoor fallback)

Sensor on a low bollard at the head of the slot (~0.45 m high), aiming horizontally along the slot's 5 m length.

- Empty → no echo within range → timeout → FREE.
- Occupied → front/rear bumper at 0.3–1.5 m → OCCUPIED.
- **1 sensor per slot.**
- Pros: no overhead structure needed, cheapest install.
- Cons: bumper height is exactly knee height — it gets kicked, splashed and reversed into; a person standing in the slot reads as a car; a curved bumper scatters the echo.
- Mitigation: require the reading to be sustained for **≥ 3 s** before a state change (a car passing in the aisle takes < 2 s), and protect the sensor with a bollard.

#### Option 3: SIDE-FACING (do not use unless forced)

Sensor on a post at the slot's side, ~0.55 m high, aiming across the 2.5 m width.

- Requires **2 sensors per slot** (at roughly 1/3 and 2/3 of the slot length), because a car parked far forward or far back would be missed by a single one.
- Worst reliability of the three: aisle traffic triggers it, the car's curved flank scatters the echo (false negative), and adjacent slots' sensors face each other.
- If you must use it: OR-logic across the two sensors, ≥ 3 s sustain, and stagger the trigger timing so opposing sensors never fire together.

**Summary of sensors per bay:**

| Geometry | Sensors per bay | Pilot (10 bays) | Lot (60 bays) | Recommended? |
|---|---|---|---|---|
| Overhead | 1 | 10 | 60 | ✅ **Yes** |
| Front-facing | 1 | 10 | 60 | ⚠️ Only if no overhead structure |
| Side-facing | 2 | 20 | 120 | ❌ No |

For the pilot, budget **12** sensors (10 + 2 spares). Optionally add 2 × VL53L1X on two bays to produce a third sensing row in the comparison table — that costs ~10 USD and buys you a whole extra paragraph of analysis. Doc `07` §2 has the lot's quantities.

### 4.5 Timing, cross-talk and the sampling loop

Speed of sound ≈ 343 m/s.

- Round trip at 2.4 m = 4.8 m → **14 ms**.
- Round trip at max 4 m = 8 m → **23 ms**.
- Module timeout when nothing is detected ≈ **38 ms**.

→ **Allocate 60 ms per reading**, fired strictly round-robin (never in parallel), so a stale echo from sensor *k* cannot be received by sensor *k+1*.

```
one reading from each of 10 sensors = 10 × 60 ms = 600 ms
```

Use that headroom for filtering rather than for speed:

```
per sensor, per sweep:
    take 3 readings, 60 ms apart (3 × 60 ms = 180 ms)
    d = median(readings)                     ← kills single-ping dropouts
    reject if d outside [0.05, 4.00] m       ← physical sanity
    candidate = OCCUPIED if d < H - 0.50 else FREE
    state changes only after 2 of the last 3 sweeps agree
```

A node of 10 sensors therefore sweeps in 10 × 180 ms = **1.8 s**. Two agreeing sweeps confirm a change, at most 3.6 s after it, inside NFR-1's p95 of 5 s; three bound it if one reading in between is lost, 5.4 s: inside its 10 s maximum, and well inside the 30 s of FR-6.8. Five readings a sensor, as this section asked for until 2026-12-26, made the sweep 3.0 s and missed the 5 s. Three still outvote one lost echo, and the 2-of-3 rule catches a sweep that lost two. That is what sets the number of sensors per node:

| Layout | Sweep | Confirm, worst case (3 sweeps) | Within NFR-1's 10 s? |
|---|---|---|---|
| 60 sensors, 1 node | 10.8 s | 32.4 s | **No** |
| 30 × 2 nodes | 5.4 s | 16.2 s | No |
| **10 × 6 nodes** | **1.8 s** | **5.4 s** | **Yes** |

The lot therefore has six sonar nodes of ten sensors, one per motorbike finger and one for the two car rows. The pilot has one.

Publish **both** the filtered state (to `slot_events`) and the raw median distance (to `sensor_readings`). The raw distance is what lets you plot "distance vs time" for a park/leave event in the report, which is a far more convincing figure than a binary trace.

**Boxes take turns too.** The table above is for sensors that share one ESP32. A box has its own, so nothing orders sixty boxes that all measure every 2 s, and two of them can stay in step for minutes. §4.8 gives neighbours different turns.

### 4.6 Scale-model note (if you build a 1:10 sa bàn)

The beam geometry scales linearly, so the **footprint-to-slot-width ratio is scale-invariant** — a 1:10 model behaves identically in that respect. What does *not* scale is the sensor's fixed limits:

| Quantity | Full scale | 1:10 model | Still OK? |
|---|---|---|---|
| Slot | 2.5 × 5.0 m | 25 × 50 cm | ✅ |
| Mount height | 2.40 m | 24 cm | ✅ |
| Model-car roof | 1.45 m | 14.5 cm | ✅ |
| Sensor-to-roof distance | 0.95 m | 9.5 cm | ✅ (min range 2 cm) |
| Footprint @ 15° | 0.63 m | 6.3 cm | ✅ (< 25 cm slot) |
| HC-SR04 blind zone | 2 cm | 2 cm (**does not scale**) | ✅ with 7.5 cm margin |
| HC-SR04 resolution | ~3 mm | ~3 mm | ✅ |

**Do not go below 1:10.** At 1:20 the mount height is 12 cm and the sensor-to-roof distance is ~4.5 cm, leaving only 2.5 cm above the blind zone — the measurement stops being trustworthy and your ultrasonic results will look worse than the technology deserves.

Also: a JSN-SR04T is **unusable** in a scale model — its 25 cm blind zone exceeds the entire mount height.

### 4.7 Electrical notes (do not skip these)

- **HC-SR04 ECHO is a 5 V output. ESP32 GPIO is 3.3 V-tolerant only.** Use a divider (1 kΩ / 2 kΩ, giving 3.3 V) or a level shifter on every ECHO line. Feeding 5 V straight into an ESP32 pin is the most common way these projects die.
- TRIG can be driven directly from 3.3 V on most HC-SR04 units, but a 3.3→5 V shifter is safer if you see flaky triggering.
- Power the sensors from a **separate 5 V rail** with ≥ 2 A capacity and a 100 µF bulk capacitor near the sensor bank — ten transducers pulsing cause supply dips that corrupt readings.
- Common ground between the ESP32 and the 5 V rail.
- Above ~3 m cable runs, use shielded cable or move to an ESP32 per row.

### 4.8 The box

One box hangs over every bay: an ESP32-CAM with its OV2640 camera, an HC-SR04 and a 24 V to 5 V converter. Its design is `docs/superpowers/specs/2026-12-22-ceiling-box-design.md`, written for one battery-powered prototype over a car bay. `docs/superpowers/specs/2026-12-27-box-first-design.md` says what changes for the whole lot, and `docs/superpowers/specs/2026-12-27-many-boxes-design.md` how one bridge serves every box. The code and its guide are in `edge/ceiling_box/`.

```
box: 5 echoes + a photo every 2 s ──Wi-Fi, HTTP──▶ bridge on the server
bridge: median, H − 0.50 m, 2 of 3   ──MQTT──▶ sensor/sonar-…/readings   source = ultrasonic (primary)
        photo against the empty bay  ──MQTT──▶ zone/…/slots              source = camera
```

- **The ultrasonic sensor decides**, with the geometry of §4.4 and the rule of §4.5. A car bay's box hangs 2.0–2.5 m behind the front line, a motorbike bay's 1.0 m behind it with its camera straight down.
- **The photo is compared with photos of the empty bay**, tile by tile. This says that something stands there, not that it is a vehicle, so it cannot tell a car from a carton. No deep learning is involved, and no extra computer.
- **Turns.** Five echoes take 0.3 s of the 2 s period, which leaves room for six turns. The bridge hands them out in its replies, as the milliseconds to wait, so that the boxes need no common clock. The five boxes of a row get five different turns and the second row of a finger is three turns ahead, so boxes that share a turn are three bays apart. A box without a reply keeps its turn.
- **Power** comes from a 24 V cable. A battery lasts 6–10 days by calculation, which suits the prototype and not sixty boxes.
- **With the upgrade**, the zone node publishes `source = camera` for its bays and the bridge stops doing so there (`camera_from: zone_node` in its config). Two senders of one source would overwrite each other. Zones that share a camera login must choose alike: M1 with M2, M3 with M4, C1 with C2.
- **A silent box** makes only its own bay `UNKNOWN`. The login goes offline when all its boxes are silent.

**Not done yet:** no box has run on hardware. The bridge was tried with sixty boxes played by a program (`tools.fake_lot`). How sixty boxes share one Wi-Fi network, and whether real sensors hear each other, is not measured.

---

## 5. Which solution for which situation

| Situation | Use |
|---|---|
| Covered / multi-storey car park | **Boxes.** The ceiling replaces the frame, which is almost half of their price, and per-slot lights are trivial to add. |
| Open outdoor lot | Boxes on a frame, 35.4 M VND for 60 bays at the prices of 2026-12-27. Zone cameras with their computers cost 40.6 M without poles, so the frame alone is no reason to prefer them; labour may be. |
| Very large lot (100+ slots) | Camera, with more cameras. Ultrasonic's cost and cabling grow linearly and never stop. |
| Slots with irregular geometry / no marked bays | Zone camera. |
| Bins, cartons or trolleys often left in bays | Boxes with the upgrade: only a trained network says that it is not a vehicle. |
| Need per-slot indicator lights | Ultrasonic (the sensor and the light share a node). |
| Cheapest possible 10-slot demo | Ultrasonic, *if* you have a ceiling. |

---

## 6. The comparison study (FR-10)

### 6.1 Why the architecture already gives you this

Because both sources write to `slot_events` with a `source` column and never overwrite each other (decision AD-3 in doc `01`), the entire study is a set of SQL queries plus a ground-truth table. No separate experiment, no re-instrumentation.

### 6.2 Ground truth

Three options, in decreasing order of effort and increasing order of risk:

1. **Manual tablet logging** — an operator taps a slot map when a car parks/leaves. Accurate, exhausting, ~200 events max.
2. **Reference video + offline oracle** — record the zone camera continuously, run a heavy model (`YOLOv9e` / `YOLO11x-seg`) offline, spot-check 10 % by hand. **Recommended** — this gets you thousands of ground-truth slot-observations for a few hours of work. Be explicit in the report that ground truth is model-assisted with human verification of a 10 % sample, and report the sample's agreement rate.
3. **Session-derived** — infer from entry/exit sessions. Weakest; only tells you total count, not per-slot.

Store ground truth in its own table with `source = 'ground_truth'` so the same queries work.

### 6.3 Metrics per criterion

| Criterion | Metric | How to compute |
|---|---|---|
| **Accuracy** | Accuracy, precision, recall, F1, confusion matrix, per-slot breakdown | Join `slot_events` against `ground_truth` on (slot_id, time window). Report per source, and split by day/night/rain. |
| | Threshold sensitivity | Sweep `T_occupied` from 0.2 to 0.7, plot accuracy — camera only |
| | Disagreement analysis | Every window where camera ≠ ultrasonic: categorise (occlusion / non-vehicle object / echo scatter / node offline / genuine timing skew) and count |
| **Cost** | CapEx per slot, CapEx per lot at 10 / 50 / 200 slots | Include sensors, compute amortised, cabling, mounting hardware, and **install labour in hours** — labour is where ultrasonic really loses and student reports usually forget it |
| **Scalability** | Marginal cost of slot N+1; cost curve to 200 slots | Camera is a step function (0 until the camera saturates, then +1 camera); ultrasonic is linear. Plot both on one chart — it is the most persuasive figure in the whole comparison. |
| | Config effort per new slot | Camera: draw a polygon (~30 s). Ultrasonic: mount + wire + configure (~30 min). |
| **Reliability** | Availability % over a 72 h soak | `1 − (time in UNKNOWN) / total time`, per source |
| | Mean time between false state changes | Count state flips not corroborated by ground truth |
| | Failure-mode catalogue | Table of every failure observed, its cause, its frequency, and whether it fails safe (→ UNKNOWN) or fails silently (→ wrong state). **Failing silently is much worse and should be weighted as such.** |
| **Latency** | Median and p95, physical change → published state | Timestamp the physical event from the reference video; compare with `slot_events.ts` |

### 6.4 Predicted result (state your hypothesis before you measure)

Write this down *before* running the study; it is good practice and examiners notice.

| | Camera | Ultrasonic |
|---|---|---|
| Accuracy, daylight, unoccluded | 95–98 % | 97–99 % |
| Accuracy, night | 88–95 % (with IR) | 97–99 % (unaffected) |
| Accuracy, heavy occlusion | 80–90 % | 97–99 % |
| False positive on non-vehicle object | Low (class-filtered) | **High** |
| False negative on curved surface | Low | Moderate |
| Latency p95 | 4–5 s (two 2 s ticks and the inference) | 3–4 s (two 1.8 s sweeps) |
| CapEx @ the pilot's 10 bays | ~USD 120 (1 cam + share of compute) | ~USD 60 (10 sensors + node) |
| CapEx @ 200 slots | ~USD 1 400 (20 cams + 4 nodes) | ~USD 1 500 + far more labour and structure |
| Install labour @ the pilot's 10 bays | ~3 h | ~12 h |
| Extra features | Position, orientation, bad-parking detection, occupancy % | None |

The table was written before the prices were looked up and before the box existed; its CapEx lines are replaced by §5 and by doc `07`.

The interesting expected finding is that **ultrasonic wins on raw per-slot accuracy while camera wins on total cost of ownership, scalability, and information richness** — and that neither dominates. A comparison that concludes "the camera is better at everything" is almost certainly a badly-run comparison.

### 6.5 What the upgrade adds, as far as it is known

Experiment E14 (`Report/measurements/e14_upgrade.py`) replays the six recorded runs of the simulated lot, 116 bay-hours, under the platform's display rule. The lot has sixty single boxes over the bays, and each is silent on its own for 1/70 of the time, 40 to 70 s at once. That share is an assumption: no box has run yet. It asks for every bay and moment whether the board was right, so the difference between two setups is paired.

| Setup | Board right | Against boxes alone, 95 % interval over six runs |
|---|---|---|
| Boxes alone | 97.6 % of the time | — |
| Boxes first, zone camera when a box is silent | 98.8 % | **+1.2 points** (0.9 to 1.5) |
| Zone camera first, a network without errors | 99.1 % | +1.4 points (0.9 to 1.9) |
| Zone camera first, 97.7 % accurate (published, trained on the same lot) | 96.8 % | −0.8 points |
| Zone camera first, 95.1 % accurate (YOLO11n as published) | 94.3 % | −3.3 points |

The gain follows the time in which a box is silent almost in proportion:

| Box silent for | Boxes alone | With the zone camera behind | Gain |
|---|---|---|---|
| 0.1 % of the time | 98.8 % | 98.9 % | +0.1 points |
| 0.5 % | 98.4 % | 98.8 % | +0.4 points |
| 1.4 % (the runs) | 97.6 % | 98.8 % | +1.2 points |
| 5 % | 94.4 % | 98.8 % | +4.3 points |

**What changed.** Until 2026-12-28 the simulator had six nodes of ten sensors in place of the boxes, and the gain was +0.9 points (0.3 to 1.6). A bay was without its sensor just as long then, 1.4 % of the time, so it does not matter for the average whether one bay fails or ten together. The gain is larger because the bridge gives up a silent box after 10 s and the platform a silent node only after 18 s: the board says earlier that it does not know, and the camera has more to add. With the platform's 18 s for the boxes too, the same new runs would give +1.0 points. The interval is narrower because 106 single silences spread over sixty bays instead of ten that took ten bays each.

**So the box stays first.** The camera earns the first place only when the pilot shows it to be right more often than the box on the same bays. If the real sensor is worse than the simulated one, that happens sooner: with boxes that are right 92.8 % of the time, a 97.7 % camera in front adds 4.0 points.

The numbers are a simulation's. The virtual sensor hardly ever errs, the virtual camera's mask is perfect, and how often a box falls silent or a bin stands in a bay (0.4 % of the time) is a setting. The boxes fail one by one: a failure of the bridge or of the Wi-Fi, which would silence all sixty, is not in the runs. **The pilot has to count how often and how long a real box is silent.** The camera errors in the last two rows are published accuracies put into the replay by calculation.

---

## Sources

- [Smart Parking with Pixel-Wise ROI Selection for Vehicle Detection Using YOLOv8/v9/v10/v11 (arXiv 2412.01983)](https://arxiv.org/html/2412.01983v1) — accuracy and per-device inference times quoted in §3.2
- [Parking Lot Occupancy Detection with Improved MobileNetV3 (Sensors 23(17):7642)](https://www.mdpi.com/1424-8220/23/17/7642) — PKLot / CNRPark-EXT accuracy for the patch-classifier baseline
- [Deep Single Models vs. Ensembles: Insights for a Fast Deployment of Parking Monitoring Systems (arXiv 2309.16495)](https://arxiv.org/abs/2309.16495) — accuracy on eleven unseen cameras quoted in §3.2
- [CNRPark-EXT dataset](http://cnrpark.it/)
- [Ultralytics — parking management solution and ParkingPtsSelection](https://github.com/ultralytics/ultralytics/blob/main/docs/en/guides/parking-management.md)
- [GaryDyr/HC-SR04-beam-tests — measured beam dispersion](https://github.com/GaryDyr/HC-SR04-beam-tests)
- [JSN-SR04T datasheet and specifications (components101)](https://components101.com/sensors/jsnsr04t-waterproof-ultrasonic-sensor-pinout-datasheet-working-application-alternative)
- [Pololu — VL53L1X carrier: 27° FoV, programmable ROI, ambient-light behaviour](https://www.pololu.com/product/3415)
- [Intelligent Car Park Occupancy Monitoring Based on Slot and Vehicle Detection with YOLOv11 (MDPI AI)](https://www.mdpi.com/2673-2688/7/2/74)

---

## Revision history

| Date | Plan | Sections | Change |
|---|---|---|---|
| 2026-10-04 | 2c-5 (`docs/superpowers/specs/2026-10-04-docs-amendments-2c5-design.md` §6) | §1, §3.1, §3.2, §3.5, §3.6, §4.3, §4.4, §4.5, §6.4 | The 60-bay lot (`docs/superpowers/specs/2026-09-09-motorbike-lot-design.md` §3): motorbike fingers watched from straight overhead, since an oblique camera in a 2.5 m aisle would need 130°; mask classes that follow the zone's class; the ultrasonic cone judged at the object's height, which keeps the HC-SR04 per bay on motorbikes and excludes the JSN-SR04T there; the sweep timing that puts ten sensors on a node; the 10-slot figures restated as the pilot finger's. §6.4's ultrasonic latency prediction rose from 2–3 s to 3–6 s, since a change needs two 3.0 s sweeps. |
| 2026-12-26 | — (the restart, storage and delay fixes after the Phase 1 measurements) | §3.1, §3.2, §4.5, §6.4 | A 2 s tick for the camera and three readings a sensor instead of five, a 1.8 s sweep, so that a confirmed change meets NFR-1's p95 of 5 s. |
| 2026-12-27 | Box first (`docs/superpowers/specs/2026-12-27-box-first-design.md`) | §1, §3, §3.2, §3.3, §4.4, §4.5, §4.8, §5, §6.4, §6.5 | The box over every bay is the base system, the zone camera an optional upgrade, with the measured gain. The accuracies in §3.2 and §3.3 are now the papers' own: the 99.68 % belongs to a network that a Raspberry Pi cannot run in time, and two figures of the improved MobileNetV3 had been mixed up. |
| 2026-12-28 | One bridge for many boxes (`docs/superpowers/specs/2026-12-27-many-boxes-design.md`, merged as 87a3f63) | §4.8 | The bridge serves all sixty boxes, hands out the turns and leaves the `camera` source to a zone node where one is installed. What was listed as not built is now only the hardware. |
| 2026-12-28 | Single boxes in the simulator (`docs/superpowers/specs/2026-12-28-single-boxes-in-unity-design.md`) | §6.5 | The gain of the upgrade measured again with sixty single boxes: +1.2 points instead of +0.9, and how it depends on the time in which a box is silent. |
