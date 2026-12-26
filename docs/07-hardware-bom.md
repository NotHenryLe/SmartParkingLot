# 07 — Hardware & Sensor Bill of Materials

Scope: two things are priced, the two scales of doc `02`.
- **The lot**: the 60-bay deployment the platform, the simulation and the scaling argument assume. Four gate lanes, 50 motorbike and 10 car bays, 7 zone cameras, 60 ultrasonic sensors on 6 sonar nodes. It prices deployment only: no test equipment.
- **The pilot**: what is bought and built for the comparison study. Finger M1's 10 motorbike bays with both monitoring solutions installed at once, the motorbike entry and exit lanes, and the test equipment.

**Vehicles are excluded, as requested.**

> **Prices are indicative estimates for planning only** — check current Vietnamese retailers (Hshop, Nshop, Điện Tử Tương Lai, Thegioiic, Shopee) before ordering. USD figures assume typical VN retail; VND figures use a nominal rate of 26 000 VND/USD purely to give you a feel for scale.

---

## 1. Edge compute — choose one tier

You said this was undecided. Here is the comparison, then the recommendation.

| | **Tier A — Raspberry Pi 5** | **Tier B — Pi 5 + Hailo-8L** | **Tier C — Jetson Orin Nano Super** | **Tier D — Mini-PC only** |
|---|---|---|---|---|
| AI throughput | CPU only | 13–26 TOPS INT8 | 67 TOPS INT8 | iGPU / CPU |
| YOLOv8n inference | ~1 s @ 768×1024 (Pi 4 figure; Pi 5 is 2–3× faster) | ~30 FPS | 60+ FPS | ~10–20 FPS (N100) |
| Board cost | ~USD 80 (8 GB) | ~USD 150 combined | ~USD 249 board / 299 kit | ~USD 160 (N100 16 GB) |
| Power under load | 8–10 W | 8–10 W | 7–15 W | 10–15 W |
| Ecosystem | Huge, ARM64 ONNX | Hailo SDK, model-zoo conversion needed | CUDA + TensorRT, most mature for vision | x86, easiest dev |
| Fit for **zone node** (10 bays per camera, 2 s tick) | ✅ Expected: 0.35–0.5 s a frame against a budget of 0.6 s on paper, less in simulation (doc `01` §6). Measure it first | Overkill | Overkill | ✅ |
| Fit for the **gate inference node** (1.5 s ANPR budget, shared by the lanes) | ⚠️ Tight for one lane; fails NFR-2 across four (doc `08` §7) | ✅ Comfortable: headroom for ~35 lanes | ✅ Very comfortable | ✅ Headroom for ~18 lanes |

### Recommendation

> **Tier A for every zone node, and one shared gate inference node: Tier B for the lot, Tier A first for the pilot.**
>
> Doc `04` §3.2 estimates 0.35–0.5 s a frame on a Pi 5 CPU. The 2 s tick leaves 0.6 s on paper, but in simulation the camera used up nearly all of its 5 s before any inference (doc `01` §6). **An accelerator is not planned, but it may turn out to be needed for NFR-1.** The pilot's node measures it before the other three are bought; if the p95 is above 5 s, a smaller input, a shorter tick or a Hailo-8L (~USD 70 a node) is the answer. Spend the money you save on a better gate camera and lens, which will buy you more ANPR accuracy than any accelerator will.
>
> Gate inference is event-driven, so **one node serves every lane** (doc `08` §7). It is the node under time pressure (1.5 s for detection + rectify + OCR + type + colour). Across the lot's four lanes a Pi 5 CPU misses NFR-2, so the lot prices a Hailo-8L. For the pilot's two lanes, start on the Pi 5 CPU; if your first ANPR benchmark misses the budget, *then* add a Hailo-8L AI Kit (~USD 70). Buy it as a reaction to a measurement, not as insurance.
>
> Choose **Tier C (Jetson)** only if you also want the project to double as a CUDA/TensorRT learning exercise, or if one node must run 4+ camera streams. It is the strongest single board here, but it is 3× the price of what your latency budget actually requires.

---

## 2. Bill of materials

### Quantities

Every count below comes from the lot's layout; the priced tables cite these rows. `platform/backend/tests/test_doc_facts.py` checks the table against the code.

| Quantity | Lot | Pilot | Source |
|---|---|---|---|
| Motorbike bays | 50 | 10 | `lot_geometry.py` |
| Car bays | 10 | 0 | `lot_geometry.py` |
| Ultrasonic sensors | 60 | 10 | one per bay |
| Sonar nodes | 6 | 1 | `nodes.yaml` |
| Zone cameras | 7 | 1 | one per zone (`lot_geometry.py`) |
| Zone nodes | 4 | 1 | `nodes.yaml` |
| Gate lanes | 4 | 2 | `nodes.yaml` |

Each priced table gives the lot's and the pilot's quantity and total side by side; the unit price is the same for both.

### 2.1 Gate stations (one per gate lane)

| # | Item | Unit USD | Lot qty | Lot USD | Pilot qty | Pilot USD | Basis and notes |
|---|---|---|---|---|---|---|---|
| G1 | ANPR camera — IP bullet 2 MP, IR, varifocal 2.8–12 mm (Hikvision/Dahua/KBVision) | 35 | 4 | 140 | 2 | 70 | 1 per gate lane. Varifocal is worth the extra — it lets you tune the FoV on site instead of moving the pole |
| G2 | Wide "context" camera — USB 1080p or Pi Camera Module 3 Wide | 25 | 4 | 100 | 2 | 50 | 1 per gate lane. For vehicle type + colour; see doc `03` §7 |
| G3 | IR illuminator, 850 nm, 30 m | 12 | 4 | 48 | 2 | 24 | 1 per gate lane. Plates are retroreflective — night reads become *easier* than day |
| G4 | RFID reader MFRC522 (13.56 MHz) module | 2 | 4 | 8 | 2 | 4 | 1 per gate lane. See doc `03` §6.1 |
| G5 | MIFARE Classic 1K cards | 0.4 | 70 | 28 | 20 | 8 | The guest pool, shared by both classes: 1 per bay + spares (lot 60 + 10, pilot 10 + 10). A registered tag is its owner's own card |
| G6 | Vehicle presence sensor — E18-D80NK IR proximity (or HC-SR04 across the lane) | 4 | 4 | 16 | 2 | 8 | 1 per gate lane. Trigger for the capture burst |
| G7 | Barrier servo — DS3218 20 kg·cm metal-gear (or MG996R for a scale model) | 12 | 4 | 48 | 2 | 24 | 1 per gate lane. Prototype barrier arm |
| G8 | Barrier arm — aluminium tube 1 m + 3D-printed hub | 6 | 4 | 24 | 2 | 12 | 1 per gate lane |
| G9 | ESP32-S3 DevKitC (gate I/O node: servo, RFID, presence, traffic light) | 8 | 4 | 32 | 2 | 16 | 1 per gate lane. Keeps GPIO timing off the Pi |
| G10 | Traffic-light module (R/Y/G) + buzzer | 4 | 4 | 16 | 2 | 8 | 1 per gate lane. Local driver feedback |
| G11 | Camera mounting pole/bracket, 1.2–1.5 m | 10 | 4 | 40 | 2 | 20 | 1 per gate lane. Plate height |
| G12 | Weatherproof enclosure IP65 for gate electronics | 12 | 4 | 48 | 2 | 24 | 1 per gate lane |
| G13 | Self-built camera head — ESP32-S3 + M12-mount OV5640 + 3D-printed housing (doc `08` Option A) | 16 | 1 | 16 | 1 | 16 | One head, built first and measured against G1 (doc `08` §8) |
| | **Subtotal** | | | **564** | | **284** | |

Per lane, G3, G4 and G6–G12 come to USD 70, doc `08` §5's common per-lane hardware. Doc `08` §8 decided the cameras: build the one G13 head first and run its measurement 3 (§9) before buying G1 and G2. If it holds, every lane takes a G13 head instead of G1 + G2, USD 16 instead of 60 a lane. The software is the same either way.

### 2.2 Slot monitoring — Solution A (camera)

| # | Item | Unit USD | Lot qty | Lot USD | Pilot qty | Pilot USD | Basis and notes |
|---|---|---|---|---|---|---|---|
| C1 | Zone camera — IP 2 MP wide (2.8 mm), IR, IP66 | 35 | 7 | 245 | 1 | 35 | 1 per zone camera: nadir over each motorbike finger, oblique over each car row (doc `04` §3.5) |
| C2 | Mounting pole 5–6 m + base + cross-arm | 60 | 7 | 420 | 1 | 60 | 1 per zone camera. Over a finger, a 5 m pole's cross-arm holds the camera 4.5 m above the aisle centre; a car row's camera stands at 5.5 m, on a 6 m pole. USD 60 is the estimate for either |
| C3 | PoE injector or 12 V PSU + cable run | 10 | 7 | 70 | 1 | 10 | 1 per zone camera |
| C4 | Cat6 outdoor cable, 50 m | 15 | 7 | 105 | 1 | 15 | One run per zone camera |
| | **Subtotal** | | | **840** | | **120** | |

### 2.3 Slot monitoring — Solution B (ultrasonic)

| # | Item | Unit USD | Lot qty | Lot USD | Pilot qty | Pilot USD | Basis and notes |
|---|---|---|---|---|---|---|---|
| U1 | HC-SR04 ultrasonic module | 2 | 66 | 132 | 12 | 24 | 1 per ultrasonic sensor + spares (lot 60 + 6, pilot 10 + 2). **1 per bay, overhead** (doc `04` §4.4) |
| U2 | JSN-SR04T waterproof ultrasonic | 7 | 0 | 0 | 0 | 0 | **Car bays only** (doc `04` §4.3), in place of U1 where the install is exposed to rain. The pilot has no car bay, and the lot's car rows are priced with U1 |
| U3 | VL53L1X ToF module | 6 | 0 | 0 | 2 | 12 | Pilot only: an optional third sensing modality — cheap, and it buys a whole extra row in every comparison table |
| U4 | ESP32-WROOM-32 DevKit (sonar node) | 6 | 7 | 42 | 2 | 12 | 1 per sonar node + 1 spare. 10 sensors with a trigger and an echo pin each = 20 GPIO, fits one ESP32 |
| U5 | Logic level shifter / resistor kit for ECHO lines | 5 | 6 sets | 30 | 1 set | 5 | 1 set per sonar node. **Mandatory** — HC-SR04 ECHO is 5 V, ESP32 is 3.3 V (doc `04` §4.7) |
| U6 | 3D-printed sensor brackets (overhead mount) | 1 | 66 | 66 | 12 | 12 | 1 per U1. Print from the Blender model |
| U7 | Overhead frame — aluminium extrusion 2020 or PVC pipe, ~20 m | 45 | 6 sets | 270 | 1 set | 45 | 1 set per sonar node, over its 10 bays at 2.4 m. **This is the hidden cost that makes ultrasonic expensive outdoors; at the lot's 60 bays it is the cost the comparison chapter turns on (FR-10.4, FR-10.5)** |
| U8 | 4-core shielded cable, 30 m | 12 | 6 | 72 | 1 | 12 | 1 per sonar node. Sensor runs |
| U9 | Screw terminal / prototyping shield for ESP32 | 4 | 7 | 28 | 2 | 8 | 1 per U4. Ten sensors on a breadboard will not survive a demo |
| | **Subtotal** | | | **640** | | **130** | |

### 2.4 Compute & platform

| # | Item | Unit USD | Lot qty | Lot USD | Pilot qty | Pilot USD | Basis and notes |
|---|---|---|---|---|---|---|---|
| P1 | Raspberry Pi 5 8 GB | 80 | 5 | 400 | 2 | 160 | The shared gate inference node + 1 per zone node (lot 4; pilot 1, `zone-m-1` for finger M1) |
| P2 | Pi 5 active cooler | 6 | 5 | 30 | 2 | 12 | 1 per P1. Sustained inference makes the Pi 5 throttle without it |
| P3 | Pi 5 official 27 W USB-C PSU | 14 | 5 | 70 | 2 | 28 | 1 per P1. Underpowering a Pi 5 causes camera dropouts that look like software bugs |
| P4 | NVMe HAT + 256 GB NVMe SSD (or 128 GB A2 microSD) | 30 | 5 | 150 | 2 | 60 | 1 per P1. SD cards die under continuous logging. The SSD is worth it. |
| P5 | Mini-PC (N100, 16 GB, 512 GB) as the platform server | 160 | 1 | 160 | 1 | 160 | Runs Docker Compose. **A lab desktop works instead — save this if you have one.** |
| P6 | Hailo-8L AI Kit for Pi 5 | 70 | 1 | 70 | 0–1 | 0 | On the gate inference node. The lot includes it: a Pi 5 CPU does not meet NFR-2 across four lanes (doc `08` §7). The pilot: **buy only if the gate node misses its 1.5 s budget** (doc `08` §9, measurement 1) |
| | **Subtotal** | | | **880** | | **420** (490 with P6) | |

### 2.5 Display / user view

| # | Item | Unit USD | Lot qty | Lot USD | Pilot qty | Pilot USD | Basis and notes |
|---|---|---|---|---|---|---|---|
| D1 | 24–32" HDMI monitor or TV (kiosk mode, runs `/board`) | 110 | 1 | 110 | 1 | 110 | **Recommended** — it renders the real user view from doc `06` §8, which is what you are graded on |
| D2 | Raspberry Pi Zero 2 W or Pi 4 (2 GB) to drive the board | 25 | 1 | 25 | 1 | 25 | Chromium in kiosk mode |
| D3 | *Alternative:* HUB75 RGB LED matrix 64×32 P4 ×2 + ESP32 | 45 | — | — | — | — | Cheaper and more "IoT-looking", but it shows the class counts without the lot plan. Pick D1 **or** D3, not both |
| D4 | VESA stand / weatherproof housing | 25 | 1 | 25 | 1 | 25 | |
| | **Subtotal (D1 path)** | | | **160** | | **160** | One board, `board-1`, at the entry plaza |

### 2.6 Network, power, workshop

| # | Item | Unit USD | Lot qty | Lot USD | Pilot qty | Pilot USD | Basis and notes |
|---|---|---|---|---|---|---|---|
| N1 | Gigabit switch, 8-port | 18 | 2 | 36 | 1 | 18 | The lot's 7 zone cameras, 5 Pis and the server need about 14 ports |
| N2 | Wi-Fi router / AP | 25 | 1 | 25 | 1 | 25 | Isolated LAN for the platform |
| N3 | 5 V 5 A regulated PSU | 10 | 7 | 70 | 2 | 20 | Sensor rails: 1 per sonar node + 1 for the gate electronics. Keep them separate from logic |
| N4 | 12 V 5 A regulated PSU | 12 | 2 | 24 | 1 | 12 | Servos, LED, cameras: 1 per plaza in the lot; the pilot's two lanes share one |
| N5 | Buck converters LM2596 / MP1584 | 1.5 | 10 | 15 | 5 | 8 | The pilot's 5 × 1.5 = 7.5 is shown to the whole dollar |
| N6 | Capacitor kit (100 µF/1000 µF electrolytics) | 5 | 1 | 5 | 1 | 5 | Bulk caps near the sensor bank — doc `04` §4.7 |
| N7 | UPS / power bank for graceful shutdown | 35 | 1 | 35 | 1 | 35 | For the server. Optional but prevents SD/SSD corruption during demos |
| N8 | Dupont + JST wiring, terminal blocks, heat-shrink | 20 | 2 sets | 40 | 1 set | 20 | |
| N9 | Cable management: trunking, ties, glands | 20 | 2 sets | 40 | 1 set | 20 | |
| N10 | Junction/enclosure boxes | 6 | 10 | 60 | 4 | 24 | Lot: 1 per sonar node and per gate lane |
| | **Subtotal** | | | **350** | | **187** | |

### 2.7 Test, calibration & measurement equipment (the pilot)

These exist specifically to make the FR-10 comparison credible. Skipping them means your evaluation chapter is anecdote. The lot needs none of them: it is a deployment, priced for the scaling argument.

| # | Item | Qty | Est. unit USD | Est. total USD | Notes |
|---|---|---|---|---|---|
| T1 | Laser distance meter (0.05–40 m, ±2 mm) | 1 | 25 | 25 | **Ground truth for ultrasonic accuracy.** Without it you are comparing a sensor to itself |
| T2 | Tape measure 5 m + chalk line | 1 set | 8 | 8 | Slot marking |
| T3 | Digital protractor / angle finder | 1 | 12 | 12 | Verifying camera angles and sensor perpendicularity |
| T4 | Lux meter (or a calibrated phone app) | 1 | 15 | 15 | Records the lighting condition of every accuracy measurement — turns "night accuracy" into "accuracy at 12 lux" |
| T5 | USB logic analyser (8-ch, 24 MHz) | 1 | 12 | 12 | Verifying the 60 ms round-robin timing claim in doc `04` §4.5 |
| T6 | Digital multimeter | 1 | 15 | 15 | |
| T7 | Calibration checkerboard (A2, printed on rigid board) | 1 | 6 | 6 | Camera intrinsics if you do any metric work |
| T8 | Tripods (adjustable, 2 m) | 2 | 22 | 44 | Camera placement experiments before you commit to a pole position |
| T9 | Reference targets: flat A4 aluminium plate + curved panel | 1 set | 8 | 8 | Reproducing the echo-scatter failure mode on demand for the report |
| T10 | Soldering iron, solder, flux, helping hands | 1 set | 35 | 35 | If you do not already have one |
| | **Subtotal** | | | **≈ 180** | |

### 2.8 Scale-model option (only if you build a 1:10 sa bàn instead of a full-scale rig)

Replaces items C2, U7 and G11 of the pilot. Do not go below 1:10 — see doc `04` §4.6.

| # | Item | Qty | Est. unit USD | Est. total USD |
|---|---|---|---|---|
| S1 | Plywood/MDF base 1.2 × 1.0 m | 1 | 20 | 20 |
| S2 | Aluminium extrusion 2020 for the 24 cm sensor gantry, 8 m | 1 | 25 | 25 |
| S3 | Camera mast, 60 cm adjustable | 1 | 15 | 15 |
| S4 | Model-scale barrier + signage (3D printed) | 1 set | 10 | 10 |
| S5 | Paint, tape for slot markings, matte finish | 1 set | 12 | 12 |
| | **Subtotal** | | | **≈ 82** |

---

## 3. Budget summary

| Section | Lot USD | Lot VND (@26 000) | Pilot USD | Pilot VND (@26 000) |
|---|---|---|---|---|
| Gate stations | 564 | ~14.7 M | 284 | ~7.4 M |
| Slot monitoring — camera | 840 | ~21.8 M | 120 | ~3.1 M |
| Slot monitoring — ultrasonic | 640 | ~16.6 M | 130 | ~3.4 M |
| Compute & platform | 880 | ~22.9 M | 420 | ~10.9 M |
| Display / user view | 160 | ~4.2 M | 160 | ~4.2 M |
| Network, power, workshop | 350 | ~9.1 M | 187 | ~4.9 M |
| Test & calibration equipment | — | — | 180 | ~4.7 M |
| **Total** | **≈ 3 434** | **≈ 89.3 M** | **≈ 1 481** | **≈ 38.5 M** |

The lot is what the scaling argument prices (FR-10.4, FR-10.5). The pilot is what you buy.

### Reduced-budget path for the pilot (≈ USD 1 080 / ≈ 28.1 M VND)

If the pilot is beyond budget, cut in this order — each cut is chosen so that no *graded* requirement is lost. The Hailo-8L (P6) is already out of the pilot's total.

| Cut | Saves | What you lose |
|---|---|---|
| Use an existing PC/laptop as the platform server (drop P5) | 160 | Nothing — it is just a Docker host |
| Option A heads on both lanes, **only if** doc `08` §9 measurement 3 holds (drop G1 and G2, add one head to G13) | 104 | Nothing, if the measurement holds — that is what it decides. Do not take this cut on a guess |
| HUB75 LED matrix instead of a monitor (D3 instead of D1+D2) | 90 | The lot plan on the physical board; `/board` still draws it in any browser, and the class counts stay |
| Skip the UPS (N7) | 35 | Risk of storage corruption on power loss |
| Skip the third modality (U3) | 12 | One extra row in the comparison tables |
| Build at 1:10 scale (S1–S5 instead of C2 + U7 + G11) | ~43 net | Realism; ANPR on model plates is not representative — **plan to test ANPR at full scale separately even if the lot is a scale model**. Not counted in the reduced total |

**Do not cut:** the laser distance meter (T1) or the lux meter (T4). They are cheap and they are what separates a measured comparison from a claimed one.

---

## 4. Quantity rationale for the sensors (the question you asked)

For the pilot finger's motorbike bays:

| Question | Answer | Where it is derived |
|---|---|---|
| How many ultrasonic sensors per bay? | **1**, mounted overhead at ~2.4 m, 1.0 m behind the bay's front line | doc `04` §4.4, Option 1 |
| Why not 2? | What decides bleed is the cone at the object's height. At 30° a handlebar, a saddle and a low scooter all stay clear of the next bay (+0.30, +0.22 and +0.15 m), and every occupied reading (1.30–1.62 m) is at least 0.28 m clear of the 1.90 m threshold. A second sensor adds nothing | doc `04` §4.4 |
| When would you need 2? | Only in the side-facing geometry, which is not recommended | doc `04` §4.4, Option 3 |
| How do I stop sensors interfering? | Round-robin firing, 60 ms apart. With 3 readings a sensor, a node of 10 sweeps in 1.8 s and confirms a change within 5.4 s at worst | doc `04` §4.5 |
| How many sensors per node? | 10, one finger. A node of 30 would need 16 s at worst to confirm, far past NFR-1's 10 s maximum | doc `04` §4.5 |
| How many cameras for the pilot's 10 bays? | 1, nadir, 4.5 m over the aisle centre: 139 px on a bay's short side at 1280×720 | doc `04` §3.5 |
| Total to buy for the pilot? | 12 HC-SR04 (10 + 2 spares), 2 VL53L1X as a comparison modality, 1 zone camera, 2 gate cameras, 2 context cameras and 1 self-built camera head | this document |

---

## 5. Pre-purchase checklist

For the pilot:
- [ ] Decide OD-1 (compute tier) and OD-2 (full scale vs 1:10) — they change C2, U7, G11 and S1–S5
- [ ] Confirm you have somewhere to mount at 2.4 m over the pilot's 10 motorbike bays. **If not, the ultrasonic solution needs the U7 frame — price it before committing.** This constraint alone is a legitimate finding for the comparison chapter
- [ ] Confirm a 4.5 m nadir mount over the aisle centre of finger M1 (C2's cross-arm), and that its footprint covers all 10 bays (check with T3 and a tripod before buying the pole)
- [ ] Build the G13 head and run doc `08` §9 measurement 3 before buying G1 and G2
- [ ] Check whether the lab already has: mini-PC, monitor, soldering equipment, multimeter, tripods — this is often USD 300+ of the list
- [ ] Verify Pi 5 stock and the current price; Vietnamese retail fluctuates significantly
- [ ] Buy spares of the cheap failure-prone items: HC-SR04, ESP32, microSD, USB-C cables. A dead ESP32 the night before a demo costs more than USD 6

---

## Revision history

| Date | Plan | Sections | Change |
|---|---|---|---|
| 2026-10-04 | 2c-5 (`docs/superpowers/specs/2026-10-04-docs-amendments-2c5-design.md` §8) | Whole document | Re-scoped from one entry and one exit gate over 10 car slots to two priced scales: the 60-bay lot and the motorbike pilot finger M1. Quantities come from the lot's layout and are tested. The gate cameras follow doc `08` §8's decision, with one shared gate inference node (doc `08` §7); the JSN-SR04T is limited to car bays; the overhead frame is priced for all 60 bays. |
| 2026-12-26 | — (the restart, storage and delay fixes after the Phase 1 measurements) | §1, §4 | The 2 s tick and the 1.8 s sweep; the zone node's inference time must be measured on the pilot before the other nodes are bought. |
