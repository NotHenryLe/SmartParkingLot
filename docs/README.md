# Smart Parking Lot — Documentation Set

**Project:** Smart parking-lot management system with automated entry/exit barrier stations, camera-based vehicle recognition, dual-modality parking-slot monitoring, and a self-hosted IoT platform + dashboard.

**Institution:** Ho Chi Minh City University of Technology (HCMUT) — Computer Science and Engineering
**Author:** Henry
**Doc revision:** v1.0 — 2026-09-07
**Language:** English (technical terms kept in English throughout)

---

## Pilot configuration this doc set is written against

| Parameter | Value |
|---|---|
| Entry gates | 1 (camera + RFID + barrier) |
| Exit gates | 1 (can share the same physical lane in Phase 1) |
| Gate → lot distance | ~10 m |
| Parking slots | 10 (recommended layout: 2 rows × 5) |
| Slot monitoring | A box with an ultrasonic sensor and a camera over every bay (base system); zone cameras + DL on Raspberry Pi 5 (optional upgrade) |
| Vehicle class | Cars (4-wheel) |
| Platform | Self-hosted, Docker Compose, single host |
| Slot state latency target | p95 < 5 s, hard ceiling 10 s |

---

## How to read this set

| # | File | What it answers |
|---|---|---|
| 01 | [`01-system-overview.md`](01-system-overview.md) | Architecture, subsystems, data flow, **activity-diagram review + corrected flows**, state machines |
| 02 | [`02-requirements.md`](02-requirements.md) | Functional + non-functional requirements, traceability to the 5 lecturer requirements, acceptance criteria |
| 03 | [`03-vehicle-recognition.md`](03-vehicle-recognition.md) | ANPR, vehicle type, dominant colour, RFID binding — **build-vs-reuse evaluation with concrete repos** |
| 04 | [`04-slot-monitoring.md`](04-slot-monitoring.md) | Camera occupancy-ratio solution + **ultrasonic sensor geometry math (how many sensors per slot, beam angles)** |
| 05 | [`05-simulation.md`](05-simulation.md) | **Unity vs Blender decision** and the simulation architecture |
| 06 | [`06-iot-platform-claude-code-guide.md`](06-iot-platform-claude-code-guide.md) | **Ready-to-hand-to-Claude-Code build guide** for the platform, Admin view and public User/LED-board view |
| 07 | [`07-hardware-bom.md`](07-hardware-bom.md) | Devices, sensors, compute, wiring notes, budget tiers (no vehicles included) |

To run the whole project on another computer from the GitHub repository, follow the repository's front page, [`README.md`](../README.md).

Documents 01–05 are the **design/report** material. Document 06 is the **implementation prompt** — it is written to be pasted into Claude Code as-is. Document 07 is the **procurement list**.

---

## Reading order for a first pass

1. `01` → understand the shape of the system and check the corrected activity diagram against your own.
2. `03` §4 → the build-vs-reuse verdict table (this is the decision you asked about).
3. `04` §5 → the ultrasonic geometry answer (1 sensor per slot, overhead, with the math).
4. `05` §3 → the Unity-vs-Blender verdict.
5. `06` → hand to Claude Code when you are ready to build.

---

## Open decisions still owned by you

These are deliberately left open; everything else in the set is decided.

| ID | Decision | Default assumed in this doc | When you must decide |
|---|---|---|---|
| OD-1 | Edge compute tier | Raspberry Pi 5 8GB × 2 (see `07` §3 for the comparison) | Before procurement |
| OD-2 | Full-scale outdoor lot vs 1:10 scale model | Full scale, with 1:10 scaling law given in `04` §5.6 | Before building the rig |
| OD-3 | RFID: HF card (MFRC522) vs UHF hands-free tag | HF MFRC522 — matches "driver takes a card" | Before procurement |
| OD-4 | Fee model | Time-based, VND/hour, configurable | Before Phase 4 |
| OD-5 | LED board hardware: HUB75 matrix vs HDMI TV in kiosk mode | HDMI TV — it renders the real `/board` page | Before Phase 5 |

---

## Repository layout this doc set assumes

```
D:\SmartParkingLot\
├── docs/                     ← this documentation set
├── platform/                 ← IoT platform (see 06)
│   ├── docker-compose.yml
│   ├── backend/              ← FastAPI + SQLModel + MQTT ingestor
│   ├── frontend/             ← Next.js (admin + /board public view)
│   └── shared/               ← sp_schemas: single source of truth for payloads
├── edge/
│   ├── gate_node/            ← ANPR + type + colour + RFID + barrier
│   ├── zone_node/            ← slot occupancy from camera
│   └── firmware/             ← ESP32 ultrasonic node, ESP32 gate I/O node
├── ml/
│   ├── datasets/
│   ├── training/             ← plate detector, char OCR, type, colour, seg
│   └── models/               ← exported ONNX / TensorRT
├── sim/                      ← Unity project + Blender assets (see 05)
└── eval/                     ← comparison study scripts and results (req. #5)
```
