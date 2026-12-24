# 08 — Gate camera and inference placement

Two build options compared on **cost** and **accuracy**, against the requirements
this project has already committed to.

> **Prices are indicative planning estimates**, following the convention of doc `07`
> §0. Check current Vietnamese retail before ordering. USD → VND at a nominal
> 26,000.

---

## 1. The question

> Should the plate-recognition, vehicle-type and colour models run **on the
> camera's own microcontroller** — e.g. an ESP32 with a camera module — or
> somewhere else?

The honest answer is decided less by preference than by four requirements the
project has already written down.

---

## 2. What the requirements already decide

| Requirement | Text | What it rules out |
|---|---|---|
| **NFR-2** | Gate ANPR latency p95 **< 1.5 s** (trigger → barrier command) | Any inference platform that cannot run the whole chain in about a second |
| **NFR-11** | *"Edge node code runs on both x86 and ARM64; models exported to ONNX"* | **An ESP32 outright.** It is Xtensa LX7, neither x86 nor ARM64, and ESP-DL is not ONNX Runtime — it has its own quantisation format and operator set |
| **FR-3.1** | ≥ 92 % exact-string accuracy, **1-line and 2-line** plates, ≥ 300 real images | Any pipeline without rectification + line splitting |
| **FR-3.2** | Character-level accuracy reported **separately** from plate-level | **Any closed ANPR camera.** A black box emits a string; it cannot report per-character behaviour, and it cannot host the positional confusion corrector of doc `03` §2.1 |

FR-3.2 is the one people miss. A Hikvision or Dahua camera with built-in ANPR
would read plates perfectly well and would still **fail the report**, because doc
`03` §4 identifies the Vietnamese OCR model as *the contribution* — 12–16 hours of
the project's own work. Buying a box that hides it removes the thing being marked.

---

## 3. Why the models cannot run on an ESP32

The pipeline doc `03` §4.1 commits to:

```
YOLO11n (vehicle)  →  YOLO11n (plate, 1 class)  →  4-point warp + line split
                   →  OCR (VN alphabet, 1- and 2-line)
                   →  MobileNetV3-S (type)  +  HSV/Lab k-means (colour)
```

| | Needed | ESP32-S3 has |
|---|---|---|
| Weights, INT8 | ~3 MB for YOLO11n alone, before the OCR and type heads | 512 KB SRAM; PSRAM up to 8 MB but over a serial bus, at a small fraction of internal-RAM bandwidth |
| Working set | 640×640×3 input plus activation buffers | The input frame alone exceeds internal SRAM |
| Throughput | Whole chain within ~1 s | Espressif's own ESP-DL demos are face/person detection at ~96×96–240×240 |
| Toolchain | ONNX (NFR-11) | ESP-DL's own format |

The gap is not a tuning problem. It is two orders of magnitude, and it is on the
wrong side of a hard requirement.

**But the ESP32-S3 is not being removed** — doc `07` line G9 already gives it the
right job: servo, RFID, presence sensor, traffic light. *"Keeps GPIO timing off
the Pi."* Real-time GPIO is what a microcontroller is genuinely better at than a
Linux SBC. That division of labour stands.

The remaining question is therefore narrower and more interesting: **where does
the image come from, and does anything useful run on the camera?**

---

## 4. The two options

Doc `07` as written is the **baseline** both options must beat.

### Baseline — IP bullet camera + central inference

Varifocal 2.8–12 mm IP camera per lane, frames pulled over RTSP, all models on a
shared Pi 5 with a Hailo-8L.

### Option A — Self-built camera head

ESP32-S3 + OV5640 module in a 3D-printed housing. On the presence trigger it
captures, JPEG-encodes and pushes one frame to the inference node. **Models still
run centrally.** The ESP32 is an image source and a trigger, not a brain.

Choose an **M12-mount** OV5640 board. It accepts the same interchangeable and
varifocal M12 lenses as the IP camera, so Option A does not forfeit the focal-length
tuning that §6.1 shows is worth more than any accelerator. The lens, not the board,
is what has to be right.

### Option B — Smart camera with an on-device NPU

A camera that runs a quantised network on the sensor or on an adjacent NPU —
Raspberry Pi AI Camera (Sony IMX500), Seeed reCamera, Luxonis OAK-1. The **plate
detector** runs on the camera and only the plate crop travels; **OCR, type and
colour stay central**, so FR-3.2 is preserved.

---

## 5. Cost

Four lanes (motorbike in/out, car in/out). Common per-lane hardware — ESP32-S3 I/O
node, RFID reader, presence sensor, servo, arm, traffic light, pole, IP65
enclosure, IR illuminator — is **USD 70 per lane, 280 for four**, identical in all
three columns.

| | Camera / lane | ×4 | Inference | Cards | **Total** | vs baseline |
|---|---|---|---|---|---|---|
| Baseline | 60 | 240 | 150 | 8 | **USD 678** (17.6 M ₫) | — |
| **Option A** | 16 | 64 | 150 | 8 | **USD 502** (13.1 M ₫) | **−176** |
| **Option B** | 85 | 340 | 80 | 8 | **USD 708** (18.4 M ₫) | +30 |

Two things worth noticing:

- **Option A saves 26 %**, and every dollar of it comes out of the optics.
- **Option B costs about the same as the baseline**, because moving the detector
  onto the camera removes the need for the Hailo-8L accelerator. It is not a
  premium option; it is a re-allocation of the same money.

---

## 6. Accuracy — what actually moves the number

Where the model runs has almost no effect on accuracy. Two things dominate, and
both are optical.

### 6.1 Pixels per character

Reliable OCR needs **≥ 16 px** character height, **≥ 25 px** to be comfortable.
Vietnamese square (2-line) plates have ~70 mm characters — the harder case.

| Camera | HFoV | Scene width | px / character | |
|---|---|---|---|---|
| ESP32-CAM OV2640 1600×1200, **f = 2.8 mm stock** @ 3 m | 88° | 5.75 m | **19** | marginal |
| ESP32-S3 + OV5640 1920×1080, f = 3.6 mm @ 3 m | 73° | 4.48 m | **30** | good |
| IP bullet 1080p, f = 2.8 mm (wide end) @ 3 m | 88° | 5.75 m | 23 | marginal |
| IP bullet 1080p, f = 6 mm @ 4 m | 48° | 3.58 m | 38 | good |
| IP bullet 1080p, **f = 12 mm (tele end)** @ 5 m | 25° | 2.24 m | **60** | ample |

The lens matters more than the sensor. The stock 2.8 mm lens shipped on most
ESP32-CAM boards lands **below the comfortable threshold** — but swapping to a
3.6 mm module clears it. So resolution is *not* the fatal objection to Option A;
choosing the module carelessly is.

This table is also the quantitative justification for doc `07` G1's varifocal:
2.8 mm gives 23 px, 12 mm gives 60 px, from the *same camera*. Being able to tune
that on site, after the pole is concreted in, is worth more than any accelerator.

### 6.2 Motion blur — the constraint that forces the IR lamp

A motorbike enters at roughly 10 km/h = 2.8 m/s.

| Shutter | Subject movement | Blur @ 577 px/m | |
|---|---|---|---|
| 1/60 s | 46.7 mm | 26.9 px | unusable |
| 1/100 s | 28.0 mm | 16.2 px | unusable |
| 1/250 s | 11.2 mm | 6.5 px | smeared |
| 1/500 s | 5.6 mm | 3.2 px | acceptable |
| 1/1000 s | 2.8 mm | 1.6 px | clean |

**1/500 s is the floor.** At that shutter the sensor is starved of light, which is
precisely why doc `07` G3 budgets an 850 nm illuminator — and why Vietnamese plates,
being retroreflective, are often *easier* to read under IR at night than in daylight
glare.

This is where Option A carries real risk. Reaching 1/500 s means locking exposure
and gain manually, and driving an IR-cut filter. An IP camera does this in firmware
with a day/night profile; on an ESP32 + OV5640 it is SCCB register work, and the
`esp32-camera` driver exposes only part of the sensor's control surface. **This, not
resolution, is Option A's exposure to failure.**

### 6.3 Where Option A wins: capture timing

An RTSP stream is buffered. Pulling "the current frame" from an IP camera typically
costs **200–500 ms** of pipeline latency, spent from an NFR-2 budget of 1,500 ms,
and the frame you get is not the instant the presence sensor fired.

An ESP32 holding the sensor captures **on the trigger edge**, deterministically. For
a fast-moving motorbike at a narrow gate, catching the right 50 ms matters. A Pi
Camera Module on the CSI bus gives the same control with better optics, and is worth
considering as a fourth path.

---

## 7. One shared inference node for all four lanes

Gate inference is event-driven — it fires on a presence trigger, not continuously —
so the four lanes can share one machine. Simulated as M/G/1 with Poisson arrivals
and lognormal service (CV = 0.20), p95 of **queueing + inference**:

| Tier | Service | 1 veh/30 s | 1 veh/10 s | 1 veh/4 s | 1 veh/2 s |
|---|---|---|---|---|---|
| Pi 5 CPU | 1.00 s | 1.42 s | **1.61 s ✗** | **2.08 s ✗** | **3.18 s ✗** |
| **Pi 5 + Hailo-8L** | 0.22 s | 0.30 s | **0.31 s** | 0.32 s | 0.36 s |
| Jetson Orin Nano | 0.12 s | 0.16 s | 0.17 s | 0.17 s | 0.18 s |
| Mini-PC N100 | 0.35 s | 0.48 s | 0.50 s | 0.55 s | 0.65 s |

At a peak of one vehicle per 10 s per lane, a **Hailo-equipped Pi 5 has headroom for
35 lanes**; an N100 for 18. Four lanes need **one** inference box, not four.

**A Pi 5 CPU alone does not meet NFR-2 across four lanes** — 1.42 s p95 even when
idle, breaching at peak. Doc `07` §1 flagged the gate node as *"⚠️ Tight"* for a
single lane; at four it becomes a failure. This does not contradict FR-5.8, which
requires accelerator-free operation for the **zone** node, where doc `04` §3.2 shows
ample headroom.

Uplink is negligible either way: 18 KB/s at peak for full frames.

**What is built.** The platform's `recognizer` service is this shared node. A gate's
camera posts its photo to the platform (doc `06` §6.1), and the service reads **one
photo at a time**, on the CPU. Measured on the development PC on 2026-12-24 (plan 5b's
acceptance), from the start of the upload:

| Load | Until | p95 |
|---|---|---|
| One vehicle after another, entry (50 vehicles) | the barrier command | 1.26 s |
| One vehicle after another, exit (the 26 of 50 that opened; the other 24 were held) | the barrier command | 1.24 s |
| All four gates take a photo in the same second (40 photos) | the photo's answer | 3.77 s |

One vehicle at a time it stays under NFR-2's 1.5 s, without the camera's own time; when all
four gates fire at once it does not. A script on the same PC sent the photos, so the time that
a camera needs to take and send one is not in these figures (§9, row 6). The PC is not one of
the tiers in the table above.

> The 1.00 s Pi 5 CPU figure is an estimate extrapolated from doc `07` §1's Pi 4
> benchmark plus the OCR, type and colour stages. **Measure it before buying an
> accelerator** — doc `07` §1: *"Buy it as a reaction to a measurement, not as
> insurance."*

---

## 8. Recommendation

**Baseline architecture, with Option A built as a measured comparison.**

> **Decided 2026-09-10.** Build **one** Option A head first (≈ USD 16) and run
> measurement #3 of §9 before buying any gate optics. If it holds 1/500 s under the
> 850 nm lamp, all four lanes go to ESP32-S3 + OV5640 and the project keeps USD 176;
> if it does not, the baseline IP cameras are bought and the one head stays as the
> comparison arm. **The software is identical either way** — both paths deliver a
> JPEG to the same shared inference node — so this hardware question does not block
> any platform work, and nothing needs rewriting when it is answered.

1. **Optics per lane:** varifocal IP camera (doc `07` G1) or a Pi Camera Module 3
   on CSI. §6.1 and §6.2 show this is where accuracy is won.
2. **Inference:** one shared node for all four lanes. Start on Pi 5 CPU, measure
   against NFR-2, add the Hailo-8L when the measurement demands it.
3. **ESP32-S3 keeps its GPIO role** (doc `07` G9), in a 3D-printed enclosure. The
   satisfaction of building and printing your own hardware is preserved, on the part
   of the system where a microcontroller is genuinely the right chip.
4. **Build the Option A camera head anyway.** At roughly USD 16 it is cheap, and
   running it against the IP camera over the *same* held-out set of ≥ 300 images
   turns a hardware preference into a measured result. FR-3.1 and FR-3.2 already
   require that evaluation harness to exist, so the marginal cost is one more column
   in a table you are producing regardless.

**Option B is the one to choose if** the project wants an NPU-camera learning
exercise, or if lane count grows beyond about eight. At four lanes it costs the same
as the baseline and buys latency headroom that NFR-2 does not need.

**Do not** buy a closed ANPR camera. It would read plates well and fail FR-3.2,
and it would delete the project's main technical contribution.

---

## 9. Measure these before committing

| # | Measurement | Decides |
|---|---|---|
| 1 | Whole-chain ANPR latency on a Pi 5 CPU, 100 real gate images | Whether the Hailo-8L is needed at all |
| 2 | Character height in pixels at the installed pole position and angle | Lens focal length; re-run §6.1 with the real distance |
| 3 | Shortest shutter reaching usable exposure with the 850 nm lamp on | Whether 1/500 s is achievable, and so whether Option A is viable |
| 4 | Trigger → frame-captured latency, RTSP vs ESP32 vs CSI | How much of the 1,500 ms budget the camera path consumes |
| 5 | Exact-string and character-level accuracy, per camera, same held-out set | FR-3.1, FR-3.2, and the Option A vs baseline verdict |
| 6 | Shutter → photo at the platform → barrier command, with a real camera on the gate's network, one vehicle at a time and with all four gates at once | Whether NFR-2 still holds with the camera's own time in it, which the figures of §7 leave out |

Every row is a figure the report needs anyway.

---

## Revision history

| Date | Plan | Sections | Change |
|---|---|---|---|
| 2026-12-24 | 5c (`docs/superpowers/specs/2026-12-23-gate-anti-spoofing-5-design.md`) | §7, §9 | The platform's recognizer is the shared node of §7 and reads the photos that a gate's camera sends (plan 5b). §7 has the times measured on the development PC, and §9 a new row, because no real camera was part of that measurement. |
