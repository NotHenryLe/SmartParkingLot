# 07 — Hardware & Sensor Bill of Materials

Scope: two things are priced, the two scales of doc `02`.
- **The lot**: the 60-bay deployment the platform, the simulation and the scaling argument assume. Four gate lanes, 50 motorbike and 10 car bays, a box over each. It prices deployment only: no test equipment.
- **The optional upgrade** (§2.2): 7 zone cameras with 4 Raspberry Pi 5 computers for deep learning. It is priced apart and is in no total of the lot (doc `01` AD-9).
- **The pilot**: what is bought and built for the comparison study. Finger M1's 10 motorbike bays under ten boxes, with one zone camera of the upgrade over the same bays, the motorbike entry and exit lanes, and the test equipment.

**Vehicles are excluded, as requested.**

> **Prices are indicative estimates for planning only** — check current Vietnamese retailers (Hshop, Nshop, Điện Tử Tương Lai, Thegioiic, Shopee) before ordering. The Phase 1 report has real shop prices of 2026-12-27 for most articles. USD figures assume typical VN retail; VND figures use a nominal rate of 26 000 VND/USD purely to give you a feel for scale.

---

## 1. Edge compute — choose one tier

You said this was undecided. Here is the comparison, then the recommendation. **Zone nodes exist only in the optional upgrade**; the boxes need no computer of their own, their bridge runs on the platform server (P5).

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
| Boxes | 60 | 10 | one per bay |
| Ultrasonic sensors | 60 | 10 | one per box |
| Sonar nodes | 6 | 1 | `nodes.yaml`; no hardware, the bridge speaks for ten boxes under each name |
| Zone cameras | 7 | 1 | upgrade only, one per zone (`lot_geometry.py`) |
| Zone nodes | 4 | 1 | upgrade only, `nodes.yaml` |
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

### 2.2 Optional upgrade — zone cameras with deep learning

Not part of the lot's total. The pilot takes one set to measure what it adds (doc `04` §6.5).

| # | Item | Unit USD | Lot qty | Lot USD | Pilot qty | Pilot USD | Basis and notes |
|---|---|---|---|---|---|---|---|
| C1 | Zone camera — IP 2 MP wide (2.8 mm), IR, IP66 | 35 | 7 | 245 | 1 | 35 | 1 per zone camera: nadir over each motorbike finger, oblique over each car row (doc `04` §3.5) |
| C2 | Mounting pole 5–6 m + base + cross-arm | 60 | 7 | 420 | 1 | 60 | 1 per zone camera. Over a finger, a 5 m pole's cross-arm holds the camera 4.5 m above the aisle centre; a car row's camera stands at 5.5 m, on a 6 m pole. USD 60 is the estimate for either |
| C3 | PoE injector or 12 V PSU + cable run | 10 | 7 | 70 | 1 | 10 | 1 per zone camera |
| C4 | Cat6 outdoor cable, 50 m | 15 | 7 | 105 | 1 | 15 | One run per zone camera |
| C5 | Zone node — one set of P1 to P4 (Pi 5, cooler, supply, NVMe) | 130 | 4 | 520 | 1 | 130 | 1 per zone node. Buy the pilot's first and time the network on it before the other three |
| C6 | Gigabit switch, 8-port | 18 | 2 | 36 | 0 | 0 | 7 cameras and 4 Pis need 11 more ports |
| | **Subtotal** | | | **1 396** | | **250** | |

### 2.3 Slot monitoring — the boxes (base system)

One box per bay (doc `04` §4.8). Numbers keep the job a part had in the older list; U3 and the ten-sensor ESP32 node are gone.

| # | Item | Unit USD | Lot qty | Lot USD | Pilot qty | Pilot USD | Basis and notes |
|---|---|---|---|---|---|---|---|
| U1 | HC-SR04P ultrasonic module (runs on 3.3 V) | 2 | 66 | 132 | 12 | 24 | 1 per box + spares (lot 60 + 6, pilot 10 + 2). With a plain HC-SR04 at 5 V, ECHO needs a divider (doc `04` §4.7) |
| U2 | JSN-SR04T waterproof ultrasonic | 7 | 0 | 0 | 0 | 0 | **Car bays only** (doc `04` §4.3), in place of U1 where the install is exposed to rain |
| U4 | ESP32-CAM (AI-Thinker, OV2640) | 8 | 66 | 528 | 12 | 96 | 1 per box + spares. 205 000 to 395 000 VND in Vietnamese shops on 2026-12-27, and sold out in one of three: order early |
| U5 | Step-down converter MP1584, 24 V to 5 V | 1 | 66 | 66 | 12 | 12 | 1 per box. Set to 5.0 V before connecting |
| U6 | Sealed enclosure, about 115 × 90 × 55 mm | 1.5 | 66 | 99 | 12 | 18 | 1 per box, with a tilting mount for the camera |
| U7 | Overhead frame — aluminium extrusion 2020 or PVC pipe, ~20 m | 45 | 6 sets | 270 | 1 set | 45 | 1 set per ten bays, at 2.4 m. **Almost half of the boxes' price at real shop prices, and not needed under a ceiling** |
| U8 | Two-core cable for 24 V, 30 m | 8 | 6 | 48 | 1 | 8 | 1 per ten bays |
| U9 | 470 µF capacitor, resistors, fuse, connectors | 1 | 66 | 66 | 12 | 12 | 1 set per box. The capacitor carries the Wi-Fi peaks |
| U10 | Programming base for the ESP32-CAM | 1 | 2 | 2 | 1 | 1 | First flash only |
| U11 | 24 V 2 A supply | 4 | 6 | 24 | 1 | 4 | 1 per ten boxes, about 30 W at the peak |
| | **Subtotal** | | | **1 235** | | **220** | |

### 2.4 Compute & platform

| # | Item | Unit USD | Lot qty | Lot USD | Pilot qty | Pilot USD | Basis and notes |
|---|---|---|---|---|---|---|---|
| P1 | Raspberry Pi 5 8 GB | 80 | 1 | 80 | 1 | 80 | The shared gate inference node. The zone nodes' are in §2.2 |
| P2 | Pi 5 active cooler | 6 | 1 | 6 | 1 | 6 | 1 per P1. Sustained inference makes the Pi 5 throttle without it |
| P3 | Pi 5 official 27 W USB-C PSU | 14 | 1 | 14 | 1 | 14 | 1 per P1. Underpowering a Pi 5 causes camera dropouts that look like software bugs |
| P4 | NVMe HAT + 256 GB NVMe SSD (or 128 GB A2 microSD) | 30 | 1 | 30 | 1 | 30 | 1 per P1. SD cards die under continuous logging. The SSD is worth it. |
| P5 | Mini-PC (N100, 16 GB, 512 GB) as the platform server | 160 | 1 | 160 | 1 | 160 | Runs Docker Compose and the boxes' bridge. **A lab desktop works instead — save this if you have one.** |
| P6 | Hailo-8L AI Kit for Pi 5 | 70 | 1 | 70 | 0–1 | 0 | On the gate inference node. The lot includes it: a Pi 5 CPU does not meet NFR-2 across four lanes (doc `08` §7). The pilot: **buy only if the gate node misses its 1.5 s budget** (doc `08` §9, measurement 1) |
| | **Subtotal** | | | **360** | | **290** (360 with P6) | |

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
| N1 | Gigabit switch, 8-port | 18 | 1 | 18 | 1 | 18 | 4 gate cameras, the gate's Pi, the server and 2 access points |
| N2 | Wi-Fi access point | 25 | 2 | 50 | 1 | 25 | Isolated LAN. The boxes use 2.4 GHz; 60 of them sending a 15 KB photo every 2 s make about 3.6 Mbit/s, shared by two access points |
| N3 | 5 V 5 A regulated PSU | 10 | 1 | 10 | 1 | 10 | Gate electronics |
| N4 | 12 V 5 A regulated PSU | 12 | 2 | 24 | 1 | 12 | Servos, LED, cameras: 1 per plaza in the lot; the pilot's two lanes share one |
| N5 | Buck converters LM2596 / MP1584 | 1.5 | 10 | 15 | 5 | 8 | The pilot's 5 × 1.5 = 7.5 is shown to the whole dollar |
| N6 | Capacitor kit (100 µF/1000 µF electrolytics) | 5 | 1 | 5 | 1 | 5 | Gate electronics; the boxes' are in U9 |
| N7 | UPS / power bank for graceful shutdown | 35 | 1 | 35 | 1 | 35 | For the server. Optional but prevents SD/SSD corruption during demos |
| N8 | Dupont + JST wiring, terminal blocks, heat-shrink | 20 | 2 sets | 40 | 1 set | 20 | |
| N9 | Cable management: trunking, ties, glands | 20 | 2 sets | 40 | 1 set | 20 | |
| N10 | Junction/enclosure boxes | 6 | 10 | 60 | 4 | 24 | Lot: 1 per 24 V supply and per gate lane |
| | **Subtotal** | | | **297** | | **177** | |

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

Replaces items C2 (upgrade), U7 and G11 of the pilot. Do not go below 1:10 — see doc `04` §4.6.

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
| Boxes for every bay | 1 235 | ~32.1 M | 220 | ~5.7 M |
| Compute & platform | 360 | ~9.4 M | 290 | ~7.5 M |
| Display / user view | 160 | ~4.2 M | 160 | ~4.2 M |
| Network, power, workshop | 297 | ~7.7 M | 177 | ~4.6 M |
| Test & calibration equipment | — | — | 180 | ~4.7 M |
| **Total, base system** | **≈ 2 616** | **≈ 68.0 M** | **≈ 1 311** | **≈ 34.1 M** |
| Optional upgrade: zone cameras + Pi 5 | 1 396 | ~36.3 M | 250 | ~6.5 M |
| **Total with the upgrade** | **≈ 4 012** | **≈ 104.3 M** | **≈ 1 561** | **≈ 40.6 M** |

The lot is what the scaling argument prices (FR-10.4, FR-10.5). The pilot is what you buy; it takes one set of the upgrade, because the comparison needs both on the same bays.

### Reduced-budget path for the pilot (≈ USD 922 / ≈ 24.0 M VND)

If the pilot is beyond budget, cut in this order — each cut is chosen so that no *graded* requirement is lost. The figure is without the upgrade; leaving that out loses the comparison of FR-10 on real devices. The Hailo-8L (P6) is already out of the pilot's total.

| Cut | Saves | What you lose |
|---|---|---|
| Use an existing PC/laptop as the platform server (drop P5) | 160 | Nothing — it is just a Docker host |
| Option A heads on both lanes, **only if** doc `08` §9 measurement 3 holds (drop G1 and G2, add one head to G13) | 104 | Nothing, if the measurement holds — that is what it decides. Do not take this cut on a guess |
| HUB75 LED matrix instead of a monitor (D3 instead of D1+D2) | 90 | The lot plan on the physical board; `/board` still draws it in any browser, and the class counts stay |
| Skip the UPS (N7) | 35 | Risk of storage corruption on power loss |
| Build at 1:10 scale (S1–S5 instead of C2 + U7 + G11) | ~43 net, nothing without the upgrade | Realism; ANPR on model plates is not representative — **plan to test ANPR at full scale separately even if the lot is a scale model**. Not counted in the reduced total |

**Do not cut:** the laser distance meter (T1) or the lux meter (T4). They are cheap and they are what separates a measured comparison from a claimed one.

---

## 4. Quantity rationale for the sensors (the question you asked)

For the pilot finger's motorbike bays:

| Question | Answer | Where it is derived |
|---|---|---|
| How many ultrasonic sensors per bay? | **1**, mounted overhead at ~2.4 m, 1.0 m behind the bay's front line | doc `04` §4.4, Option 1 |
| Why not 2? | What decides bleed is the cone at the object's height. At 30° a handlebar, a saddle and a low scooter all stay clear of the next bay (+0.30, +0.22 and +0.15 m), and every occupied reading (1.30–1.62 m) is at least 0.28 m clear of the 1.90 m threshold. A second sensor adds nothing | doc `04` §4.4 |
| When would you need 2? | Only in the side-facing geometry, which is not recommended | doc `04` §4.4, Option 3 |
| How do I stop sensors interfering? | The bridge gives neighbouring boxes different turns within the 2 s period: five echoes take 0.3 s, so there are six turns | doc `04` §4.8 |
| How many zone cameras would the upgrade need for the pilot's 10 bays? | 1, nadir, 4.5 m over the aisle centre: 139 px on a bay's short side at 1280×720 | doc `04` §3.5 |
| Total to buy for the pilot? | 12 sets of box parts (10 + 2 spares), 1 zone camera with its Pi 5 for the comparison, 2 gate cameras, 2 context cameras and 1 self-built camera head | this document |

---

## 5. Pre-purchase checklist

For the pilot:
- [ ] Decide OD-1 (compute tier) and OD-2 (full scale vs 1:10) — they change C2, U7, G11 and S1–S5
- [ ] Confirm you have somewhere to mount at 2.4 m over the pilot's 10 motorbike bays. **If not, the boxes need the U7 frame — price it before committing.** This constraint alone is a legitimate finding for the comparison chapter
- [ ] Build one box and run it over a real bay before buying the other nine
- [ ] For the upgrade: confirm a 4.5 m nadir mount over the aisle centre of finger M1 (C2's cross-arm), and that its footprint covers all 10 bays (check with T3 and a tripod before buying the pole)
- [ ] Build the G13 head and run doc `08` §9 measurement 3 before buying G1 and G2
- [ ] Check whether the lab already has: mini-PC, monitor, soldering equipment, multimeter, tripods — this is often USD 300+ of the list
- [ ] Verify Pi 5 stock and the current price; Vietnamese retail fluctuates significantly
- [ ] Buy spares of the cheap failure-prone items: HC-SR04P, ESP32-CAM, microSD, USB-C cables. A dead ESP32 the night before a demo costs more than USD 6

---

## Revision history

| Date | Plan | Sections | Change |
|---|---|---|---|
| 2026-10-04 | 2c-5 (`docs/superpowers/specs/2026-10-04-docs-amendments-2c5-design.md` §8) | Whole document | Re-scoped from one entry and one exit gate over 10 car slots to two priced scales: the 60-bay lot and the motorbike pilot finger M1. Quantities come from the lot's layout and are tested. The gate cameras follow doc `08` §8's decision, with one shared gate inference node (doc `08` §7); the JSN-SR04T is limited to car bays; the overhead frame is priced for all 60 bays. |
| 2026-12-26 | — (the restart, storage and delay fixes after the Phase 1 measurements) | §1, §4 | The 2 s tick and the 1.8 s sweep; the zone node's inference time must be measured on the pilot before the other nodes are bought. |
| 2026-12-27 | Box first (`docs/superpowers/specs/2026-12-27-box-first-design.md`) | Scope, §1, Quantities, §2.2–2.4, §2.6, §2.8, §3–§5 | A box over every bay replaces the ten-sensor ESP32 nodes and is the base system. The zone cameras move with their four Pi 5 computers into an optional upgrade that is priced apart. Two access points instead of one, one 5 V supply instead of seven. The third modality (U3) is dropped, because it hung on the old node. |
