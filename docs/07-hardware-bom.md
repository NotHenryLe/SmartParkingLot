# 07 — Hardware & Sensor Bill of Materials

Scope: everything needed to build and test the pilot (1 entry gate + 1 exit gate + 10 monitored slots, both monitoring solutions installed simultaneously). **Vehicles are excluded, as requested.**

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
| Fit for **zone node** (10 slots, 3 s tick) | ✅ **Ample.** ~2× headroom vs the latency budget | Overkill | Overkill | ✅ |
| Fit for **gate node** (1.5 s ANPR budget) | ⚠️ Tight with detection + OCR + type + colour in series | ✅ Comfortable | ✅ Very comfortable | ✅ |

### Recommendation

> **Tier A for the zone node + Tier A or D for the gate node.**
>
> Doc `04` §3.2 shows that 10 slots at a 3 s tick fits on a Pi 4 CPU, so a Pi 5 has real headroom and **no accelerator is required for the slot-monitoring solution.** Spend the money you save on a better gate camera and lens, which will buy you more ANPR accuracy than any accelerator will.
>
> The gate node is the one under time pressure (1.5 s for detection + rectify + OCR + type + colour). If your first ANPR benchmark on a Pi 5 misses that budget, *then* add a Hailo-8L AI Kit to the gate node only (~USD 70). Buy it as a reaction to a measurement, not as insurance.
>
> Choose **Tier C (Jetson)** only if you also want the project to double as a CUDA/TensorRT learning exercise, or if you plan to run 4+ camera streams. It is the strongest single board here, but it is 3× the price of what your latency budget actually requires.

---

## 2. Bill of materials

### 2.1 Gate stations (entry + exit)

| # | Item | Qty | Est. unit USD | Est. total USD | Notes |
|---|---|---|---|---|---|
| G1 | ANPR camera — IP bullet 2 MP, IR, varifocal 2.8–12 mm (Hikvision/Dahua/KBVision) | 2 | 35 | 70 | Varifocal is worth the extra — it lets you tune the FoV on site instead of moving the pole |
| G2 | Wide "context" camera — USB 1080p or Pi Camera Module 3 Wide | 2 | 25 | 50 | For vehicle type + colour; see doc `03` §7 |
| G3 | IR illuminator, 850 nm, 30 m | 2 | 12 | 24 | Plates are retroreflective — night reads become *easier* than day |
| G4 | RFID reader MFRC522 (13.56 MHz) module | 2 | 2 | 4 | See doc `03` §6.1 |
| G5 | MIFARE Classic 1K cards | 20 | 0.4 | 8 | 10 slots + spares |
| G6 | Vehicle presence sensor — E18-D80NK IR proximity (or HC-SR04 across the lane) | 2 | 4 | 8 | Trigger for the capture burst |
| G7 | Barrier servo — DS3218 20 kg·cm metal-gear (or MG996R for a scale model) | 2 | 12 | 24 | Prototype barrier arm |
| G8 | Barrier arm — aluminium tube 1 m + 3D-printed hub | 2 | 6 | 12 | |
| G9 | ESP32-S3 DevKitC (gate I/O node: servo, RFID, presence, traffic light) | 2 | 8 | 16 | Keeps GPIO timing off the Pi |
| G10 | Traffic-light module (R/Y/G) + buzzer | 2 | 4 | 8 | Local driver feedback |
| G11 | Camera mounting pole/bracket, 1.2–1.5 m | 2 | 10 | 20 | Plate height |
| G12 | Weatherproof enclosure IP65 for gate electronics | 2 | 12 | 24 | |
| | **Subtotal** | | | **≈ 268** | |

### 2.2 Slot monitoring — Solution A (camera)

| # | Item | Qty | Est. unit USD | Est. total USD | Notes |
|---|---|---|---|---|---|
| C1 | Zone camera — IP 2 MP wide (2.8 mm), IR, IP66 | 2 | 35 | 70 | 1 per 5 slots. Two is safer than one badly-placed camera (doc `04` §3.5) |
| C2 | Mounting pole 5 m + base + cross-arm | 1 | 60 | 60 | The ≥ 20° elevation rule drives this height |
| C3 | PoE injector or 12 V PSU + cable run | 2 | 10 | 20 | |
| C4 | Cat6 outdoor cable, 50 m | 1 | 15 | 15 | |
| | **Subtotal** | | | **≈ 165** | |

### 2.3 Slot monitoring — Solution B (ultrasonic)

| # | Item | Qty | Est. unit USD | Est. total USD | Notes |
|---|---|---|---|---|---|
| U1 | HC-SR04 ultrasonic module | 12 | 2 | 24 | 10 slots + 2 spares. **1 per slot, overhead** (doc `04` §4.4) |
| U2 | JSN-SR04T waterproof ultrasonic | 2 | 7 | 14 | Only if the install is exposed; also gives you a beam-angle comparison for the report |
| U3 | VL53L1X ToF module | 2 | 6 | 12 | Optional third sensing modality — cheap and buys a whole extra row in every comparison table |
| U4 | ESP32-WROOM-32 DevKit (sonar node) | 2 | 6 | 12 | 1 primary + 1 spare; 10 sensors = 20 GPIO, fits one ESP32 |
| U5 | Logic level shifter / resistor kit for ECHO lines | 1 set | 5 | 5 | **Mandatory** — HC-SR04 ECHO is 5 V, ESP32 is 3.3 V (doc `04` §4.7) |
| U6 | 3D-printed sensor brackets (overhead mount) | 12 | 1 | 12 | Print from the Blender model |
| U7 | Overhead frame — aluminium extrusion 2020 or PVC pipe, ~20 m | 1 set | 45 | 45 | The structure to mount 10 overhead sensors — **this is the hidden cost that makes ultrasonic expensive outdoors, and it belongs in your cost comparison** |
| U8 | 4-core shielded cable, 30 m | 1 | 12 | 12 | Sensor runs |
| U9 | Screw terminal / prototyping shield for ESP32 | 2 | 4 | 8 | Ten sensors on a breadboard will not survive a demo |
| | **Subtotal** | | | **≈ 144** | |

### 2.4 Compute & platform

| # | Item | Qty | Est. unit USD | Est. total USD | Notes |
|---|---|---|---|---|---|
| P1 | Raspberry Pi 5 8 GB | 2 | 80 | 160 | Gate node + zone node |
| P2 | Pi 5 active cooler | 2 | 6 | 12 | Sustained inference makes the Pi 5 throttle without it |
| P3 | Pi 5 official 27 W USB-C PSU | 2 | 14 | 28 | Underpowering a Pi 5 causes camera dropouts that look like software bugs |
| P4 | NVMe HAT + 256 GB NVMe SSD (or 128 GB A2 microSD) | 2 | 30 | 60 | SD cards die under continuous logging. The SSD is worth it. |
| P5 | Mini-PC (N100, 16 GB, 512 GB) as the platform server | 1 | 160 | 160 | Runs Docker Compose. **A lab desktop works instead — save this if you have one.** |
| P6 | Hailo-8L AI Kit for Pi 5 | 0–1 | 70 | 0–70 | **Buy only if the gate node misses its 1.5 s budget** |
| | **Subtotal** | | | **≈ 420–490** | (≈ 260–330 if you use an existing PC as the server) |

### 2.5 Display / user view

| # | Item | Qty | Est. unit USD | Est. total USD | Notes |
|---|---|---|---|---|---|
| D1 | 24–32" HDMI monitor or TV (kiosk mode, runs `/board`) | 1 | 110 | 110 | **Recommended** — it renders the real user view from doc `06` §8, which is what you are graded on |
| D2 | Raspberry Pi Zero 2 W or Pi 4 (2 GB) to drive the board | 1 | 25 | 25 | Chromium in kiosk mode |
| D3 | *Alternative:* HUB75 RGB LED matrix 64×32 P4 ×2 + ESP32 | 1 set | 45 | 45 | Cheaper, more "IoT-looking", but you lose the map and zone breakdown. Pick D1 **or** D3, not both |
| D4 | VESA stand / weatherproof housing | 1 | 25 | 25 | |
| | **Subtotal** | | | **≈ 160 (D1 path)** | |

### 2.6 Network, power, workshop

| # | Item | Qty | Est. unit USD | Est. total USD | Notes |
|---|---|---|---|---|---|
| N1 | Gigabit switch, 8-port | 1 | 18 | 18 | |
| N2 | Wi-Fi router / AP | 1 | 25 | 25 | Isolated LAN for the pilot |
| N3 | 5 V 5 A regulated PSU | 2 | 10 | 20 | Sensor rail — keep it separate from logic |
| N4 | 12 V 5 A regulated PSU | 1 | 12 | 12 | Servos, LED, cameras |
| N5 | Buck converters LM2596 / MP1584 | 5 | 1.5 | 8 | |
| N6 | Capacitor kit (100 µF/1000 µF electrolytics) | 1 | 5 | 5 | Bulk caps near the sensor bank — doc `04` §4.7 |
| N7 | UPS / power bank for graceful shutdown | 1 | 35 | 35 | Optional but prevents SD/SSD corruption during demos |
| N8 | Dupont + JST wiring, terminal blocks, heat-shrink | 1 set | 20 | 20 | |
| N9 | Cable management: trunking, ties, glands | 1 set | 20 | 20 | |
| N10 | Junction/enclosure boxes | 4 | 6 | 24 | |
| | **Subtotal** | | | **≈ 187** | |

### 2.7 Test, calibration & measurement equipment

These exist specifically to make the FR-10 comparison credible. Skipping them means your evaluation chapter is anecdote.

| # | Item | Qty | Est. unit USD | Est. total USD | Notes |
|---|---|---|---|---|---|
| T1 | Laser distance meter (0.05–40 m, ±2 mm) | 1 | 25 | 25 | **Ground truth for ultrasonic accuracy.** Without it you are comparing a sensor to itself |
| T2 | Tape measure 5 m + chalk line | 1 set | 8 | 8 | Slot marking |
| T3 | Digital protractor / angle finder | 1 | 12 | 12 | Verifying camera elevation angle and sensor perpendicularity |
| T4 | Lux meter (or a calibrated phone app) | 1 | 15 | 15 | Records the lighting condition of every accuracy measurement — turns "night accuracy" into "accuracy at 12 lux" |
| T5 | USB logic analyser (8-ch, 24 MHz) | 1 | 12 | 12 | Verifying the 60 ms round-robin timing claim in doc `04` §4.5 |
| T6 | Digital multimeter | 1 | 15 | 15 | |
| T7 | Calibration checkerboard (A2, printed on rigid board) | 1 | 6 | 6 | Camera intrinsics if you do any metric work |
| T8 | Tripods (adjustable, 2 m) | 2 | 22 | 44 | Camera placement experiments before you commit to a pole position |
| T9 | Reference targets: flat A4 aluminium plate + curved panel | 1 set | 8 | 8 | Reproducing the echo-scatter failure mode on demand for the report |
| T10 | Soldering iron, solder, flux, helping hands | 1 set | 35 | 35 | If you do not already have one |
| | **Subtotal** | | | **≈ 180** | |

### 2.8 Scale-model option (only if you build a 1:10 sa bàn instead of a full-scale rig)

Replaces items C2, U7 and part of G11. Do not go below 1:10 — see doc `04` §4.6.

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

| Section | Est. USD | Est. VND (@26 000) |
|---|---|---|
| Gate stations | 268 | ~7.0 M |
| Slot monitoring — camera | 165 | ~4.3 M |
| Slot monitoring — ultrasonic | 144 | ~3.7 M |
| Compute & platform | 420 | ~10.9 M |
| Display / user view | 160 | ~4.2 M |
| Network, power, workshop | 187 | ~4.9 M |
| Test & calibration equipment | 180 | ~4.7 M |
| **Total (full build)** | **≈ 1 524** | **≈ 39.6 M** |

### Reduced-budget path (≈ USD 800 / ≈ 21 M VND)

If the full build is beyond budget, cut in this order — each cut is chosen so that no *graded* requirement is lost:

| Cut | Saves | What you lose |
|---|---|---|
| Use an existing PC/laptop as the platform server (drop P5) | 160 | Nothing — it is just a Docker host |
| Skip the Hailo accelerator (P6) | 70 | Nothing, if the Pi 5 meets the 1.5 s gate budget (measure first) |
| One zone camera instead of two (drop 1× C1) | 35 | Requires a better camera position; verify the ≥ 20° rule holds for all 10 slots |
| Use USB webcams instead of IP cameras at the gates (G1 → webcam) | 45 | Night performance and lens flexibility. **Do not cut this if your demo includes night operation** |
| Drop the context cameras (G2) | 50 | Type/colour must come from the plate camera's tighter crop — slightly lower accuracy |
| HUB75 LED matrix instead of a monitor (D3 instead of D1+D2) | 90 | The rich board layout; you keep the free/full count |
| Skip the UPS (N7) | 35 | Risk of storage corruption on power loss |
| Build at 1:10 scale (S1–S5 instead of C2 + U7 + G11) | ~50 net | Realism; ANPR on model plates is not representative — **plan to test ANPR at full scale separately even if the lot is a scale model** |

**Do not cut:** the laser distance meter (T1) or the lux meter (T4). They are cheap and they are what separates a measured comparison from a claimed one.

---

## 4. Quantity rationale for the sensors (the question you asked)

| Question | Answer | Where it is derived |
|---|---|---|
| How many ultrasonic sensors per slot? | **1**, mounted overhead at ~2.4 m over the middle of the slot | doc `04` §4.4, Option 1 |
| Why not 2? | The 15° conservative beam gives a 0.63 m footprint at 2.4 m, and even the 40° worst case gives 1.75 m — both fit inside a 2.5 m slot, and the vertical margin between an empty slot (2.40 m) and an occupied one (0.65–1.30 m) is over 0.6 m | doc `04` §4.4 |
| When would you need 2? | Only in the side-facing geometry, which is not recommended | doc `04` §4.4, Option 3 |
| How do I stop sensors interfering? | Round-robin firing, 60 ms apart. Full sweep of 10 = 600 ms, 16× inside the latency budget | doc `04` §4.5 |
| How many cameras for 10 slots? | 1 if you can achieve ≥ 20° elevation to every slot from one position (5 m pole, 2×5 block); otherwise 2 | doc `04` §3.5 |
| Total sensors to buy? | 12 HC-SR04 (10 + 2 spares), 2 JSN-SR04T and 2 VL53L1X as comparison modalities, 2 zone cameras, 2 gate cameras, 2 context cameras | this document |

---

## 5. Pre-purchase checklist

- [ ] Decide OD-1 (compute tier) and OD-2 (full scale vs 1:10) — they change C2, U7, G11 and S1–S5
- [ ] Confirm you have somewhere to mount at 2.4 m over 10 slots. **If not, the ultrasonic solution needs the U7 frame — price it before committing.** This constraint alone is a legitimate finding for the comparison chapter
- [ ] Confirm the zone-camera position achieves ≥ 20° elevation to all 10 slots (measure with T3 and a tripod before buying the pole)
- [ ] Check whether the lab already has: mini-PC, monitor, soldering equipment, multimeter, tripods — this is often USD 300+ of the list
- [ ] Verify Pi 5 stock and the current price; Vietnamese retail fluctuates significantly
- [ ] Buy spares of the cheap failure-prone items: HC-SR04, ESP32, microSD, USB-C cables. A dead ESP32 the night before a demo costs more than USD 6
