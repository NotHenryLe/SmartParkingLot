# Sources of the numbers brought from SmartParkingLot

Every number added from the SmartParkingLot repository (commit 03e4603) has a row here.

## Chapter 1: Introduction

| Claim or number | Source (file, section or line, commit) | Checked |
|---|---|---|
| Lot of 60 bays: 50 motorbike, 10 car | docs/01-system-overview.md line 7; docs/07-hardware-bom.md line 4, commit 03e4603 | ✓ |
| Per-class free counts; a class with no free bay stops admitting at its lane | docs/02-requirements.md FR-1.8, FR-1.9, commit 03e4603 | ✓ |
| Bay-state latency and flicker: "within a few seconds" (NFR-1 p95 < 5 s, not stated as a number in the text) | docs/02-requirements.md line 201 (NFR-1); docs/01-system-overview.md lines 304-307 and line 122 (AD-7: "the board flickers when a pedestrian crosses a slot"); docs/04-slot-monitoring.md line 135 (dead band + N-of-M against a pedestrian), commit 03e4603 | ✓ |
| Five supervisor requirements, Vietnamese text and English rendering | branch claude/iot-proof-of-concept-5a1451, Report/chapters/ch1-introduction.tex `tab:supervisor-reqs`; cross-checked against docs/02-requirements.md section 1, commit 03e4603 | ✓ |
| Pilot = finger M1, ten motorbike bays, one overhead camera and one ultrasonic node at the same time, motorbike entry and exit lanes | docs/07-hardware-bom.md lines 4-5; docs/02-requirements.md CON-7, commit 03e4603 | ✓ |
| Both monitoring solutions write to one event table under a `source` tag | docs/01-system-overview.md line 9; docs/01-system-overview.md line 119 (AD-3); docs/02-requirements.md lines 139-140 (FR-7.3, FR-7.4), commit 03e4603 | ✓ |
| Unity simulation: 60 bays, a virtual camera and a virtual ultrasonic sensor on every bay, same messages as the hardware | branch Report/chapters/ch1-introduction.tex C4 (`sec:intro-contributions`); docs/05-simulation.md lines 92, 110-115, commit 03e4603 | ✓ |
| Per-bay sensor networks and camera-based occupancy: PKLot, CNRPark-EXT, per-bay nodes with MQTT broker; strengths and weaknesses | branch Report/chapters/ch2-background.tex `tab:related-work` rows 1-2 (cites lin2017survey, almeida2015pklot, amato2017cnrpark) | ✓ |
| Recognizer measured on public test splits, not gate images; platform run against simulated nodes only; no pilot hardware bought | branch Report/chapters/ch1-introduction.tex section "Research questions" (last paragraph); docs/01-system-overview.md line 9 (no hardware bought: docs/07-hardware-bom.md line 4), commit 03e4603 | ✓ |
| Out of scope: payment collection (fee computed, not charged), overnight parking forbidden by lot policy | branch Report/chapters/ch1-introduction.tex `sec:intro-scope` "Out of scope"; docs/01-system-overview.md line 28 (overnight parking; FR-2.4, FR-4.8) | ✓ |

## Chapter 2: Theoretical Background and Technology Choices

| Claim or number | Source (file, section or line, commit) | Checked |
|---|---|---|
| Plate lengths 7, 8, 9 and the five printed forms (Table `tab:plate-forms`) | branch `ch2-background.tex`, section "Automatic number plate recognition for Vietnamese plates"; Circular 24/2023/TT-BCA | ✓ |
| Index 3 left uncorrected at lengths 8 and 9, corrected at length 7 | branch `ch2-background.tex`, paragraph "Correcting the reader" | ✓ |
| Fill ratio thresholds 0.45 (occupied) and 0.25 (free), two-of-three confirmation | branch `ch2-background.tex`, "Parking-slot occupancy by camera", Eq. `eq:fill-ratio`; thresholds docs/04-slot-monitoring.md lines 56-57 (T_occupied 0.45, T_free 0.25) | ✓ |
| 3 s tick, 5 s target, 1 s on Raspberry Pi 4 at 768x1024, balanced accuracy 94-97 % (Da Luz et al.) | branch `ch2-background.tex`, same section | ✓ |
| HC-SR04: 8 pulses at 40 kHz, 2.4 m height, 14 ms floor echo, 38 ms timeout, 60 ms per reading | branch `ch2-background.tex`, "Parking-slot occupancy by ultrasonic ranging"; docs/04-slot-monitoring.md lines 156-171 (beam), 179 (HC-SR04), 269-271 (14 ms, 38 ms), 290 (3.0 s sweep) | ✓ |
| Beam angle 15 deg (datasheet), 20 to 9 deg between 15 and 45 cm, about 10 deg to 145 cm (Dyrkacz); design 30 deg motorbike bay, checked at 40 deg; occupied below H - 0.5 m = 1.90 m (the 0.5 m margin); blind zone 2 cm; 1:10 scale limit | branch `ch2-background.tex`, same section, Eq. `eq:beam`; docs/04-slot-monitoring.md line 229 (threshold H - 0.50 m), 313 (blind zone), 302-313 (1:10) | ✓ |
| MQTT 3.1.1 retained, last will, QoS 1; CoreIOT 4.3.1.9 rule chain failure; CON-2 offline | branch `ch2-background.tex`, "IoT messaging and storage"; CON-2 = docs/02-requirements.md line 221; the CoreIOT version is from the bench report (`iot_report`), not from docs/ | ✓ |
| Technology rows marked P (Mosquitto 2, Python 3.12, PostgreSQL 16 with TimescaleDB, Redis 7, Next.js, Pydantic `sp_schemas`, Unity 6 with MQTTnet, NFR-11) | branch `ch2-background.tex`, Table `tab:tech-choices`; prices omitted by decision of 2026-12-19 | ✓ |

## Chapter 3: Baseline System and Acceptance Criteria

| Claim or number | Source (file, section or line, commit) | Checked |
|---|---|---|
| 99 functional requirements in ten groups (9, 7, 13, 13, 9, 8, 11, 12, 9, 8); twelve NFRs; seven constraints; CON-2, CON-3, NFR-11 wording | docs/02-requirements.md FR table (99 `FR-` rows: FR-1 9, FR-2 7, FR-3 13, FR-4 13, FR-5 9, FR-6 8, FR-7 11, FR-8 12, FR-9 9, FR-10 8, counted), NFR table (12 rows), section 13 Constraints lines 216-226 (CON-2 line 221, CON-3 line 222, NFR-11 line 211), commit 03e4603; branch `ch3-design.tex` `tab:fr-summary`, `tab:nfr`, `tab:constraints`; prices omitted by decision of 2026-12-19 | ✓ |
| C10: 172/183 (94.0 %) exact plate, public test split; FR-3.1 is 92 % on 300 gate images | docs/03-vehicle-recognition.md section 9.2 line 372; ml/reports/2026-11-24-plate-ocr.md table row `trained plate all 183`; docs/02-requirements.md line 56 (FR-3.1), commit 03e4603 | ✓ |
| C11: body type 98.2 % top-1 (2394/2438) on a public split; FR-3.5 85 %, FR-3.6 85 % on 200 images | docs/03 section 9.2 line 373; ml/reports/2026-11-24-body-type.md line 11; docs/02-requirements.md lines 60-61 (FR-3.5, FR-3.6) | ✓ |
| C12: p95 950 ms (1080p), 1116 ms (12 MP); NFR-2 p95 < 1.5 s | docs/03 section 9.2 line 374 (ml/reports/2026-11-25-export.md); docs/02-requirements.md line 202 (NFR-2) | ✓ |
| C13: acceptance checks 4 and 8 (FR-7.3, FR-7.4, FR-10.1, FR-10.2) | sim/unity/tools/accept_run.py lines 315 and 352; docs/02-requirements.md lines 139-140 (FR-7.3, FR-7.4), 186-187 (FR-10.1, FR-10.2); branch `ch5-evaluation.tex` `tab:sim-results` | ✓ |
| C14: acceptance check 2 (FR-5.7, FR-6.5, FR-7.6) | sim/unity/tools/accept_run.py line 286; docs/02-requirements.md lines 116 (FR-5.7), 128 (FR-6.5), 142 (FR-7.6) | ✓ |
| C15: NFR-1 p95 < 5 s, pilot only | docs/02-requirements.md line 201 (NFR-1) | ✓ |
| C16: 30 727 events in a simulated day against 3 456 000 | docs/02 NFR-7 line 207; docs/06-iot-platform-claude-code-guide.md line 294 (3 456 000 only; the 30 727 count is in docs/02-requirements.md line 207 itself) | ✓ |
| C17: FR-5 accuracy, FR-10 comparison, Phase 2 | docs/02-requirements.md FR-5 (lines 112-120), FR-10 (lines 186-193) | ✓ |
| Bench mapping table rows (RC522, SG90, ESP-NOW, CoreIOT, 128x64 OLED, 480p webcams, 2.4 m overhead) | branch `ch5-evaluation.tex` `tab:bench-mapping`; docs/02-requirements.md lines 112 (FR-5.3), 124 (FR-6.1), 138 (FR-7.2), 171 (FR-9.2), 221 (CON-2) | ✓ |
| Hypothesis column: ultrasonic moderate misses, 97-99 % at night, camera 88-95 % with IR, p95 3-5 s camera and 3-6 s ultrasonic | docs/04-slot-monitoring.md lines 380-385, commit 03e4603 | ✓ |
| Bench column: 3 of 20 angled, 0.00 COCO score on 1:64 toy cars, means 2.96 / 2.43 s, maxima 3.68 / 2.67 s, 20 transitions each | `iot_report` through branch `ch5-evaluation.tex` `tab:bench-results` row Q4 (mean 2.96 s, maximum 3.68 s, 20 transitions) and row Q3 (3 of 20 angled); 2.43 s mean = team `tab:zone_ab`; the 2.67 s ultrasonic maximum appears only in branch `tab:hypothesis-bench` line 123, with no underlying row (see report concerns) | ✓ |

## Chapter 4: System Architecture and Methodology

| Claim or number | Source (file, section or line, commit) | Checked |
|---|---|---|
| Platform components in `fig:subsystems` and `tab:subsystem_roles` (Mosquitto, backend, TimescaleDB, Redis, recognizer, Next.js admin and board, mock and Unity nodes) | docs/01-system-overview.md lines 66-68 and 78-108 (layers), platform/docker-compose.yml lines 9-144 (seven services), commit 03e4603; branch `ch4-implementation.tex` `sec:impl-services` | ✓ |
| Phase 2 interface: `gate_event`, `gate_card` up, `gate_cmd` down, `gate_status`; platform AD-1 | branch `appendix.tex` `tab:app-schemas`; branch `ch3-design.tex` `tab:adr-ad1`; docs/superpowers/specs/2026-12-19-phase1-report-merge-design.md section 6; topic names platform/shared/ topic module, commit 03e4603 | ✓ |
| Simulation run: 20 minutes, arrival every 20 s, one exit in ten with a wrong plate, ten checks | branch `ch5-evaluation.tex` `sec:eval-simulation`, first paragraph; docs/05-simulation.md line 102 (20 minutes, ten checks); sim/unity/tools/accept_run.py lines 271-362 (checks 1-10) | ✓ |
| Recognizer evaluated on public splits; the evaluation reports name their splits, commits and confidence intervals (the export report has no intervals), reports in `ml/reports` | `ml/reports/2026-11-24-plate-ocr.md`, `2026-11-24-body-type.md`, `2026-11-25-export.md`, commit 03e4603 | ✓ |
| `check.py` ten gates and test counts (132, 976 of which 793 without a database, 87, 84, 183, 97, 135 of 142); CI in seven jobs, run on pushes to main and on pull requests | branch `ch4-implementation.tex` `sec:impl-checks`; `platform/check.py` lines 65-68 (GATES, ten names); `.github/workflows/contract.yml` lines 14-16 (triggers: push to main, pull_request), 19, 55, 110, 127, 150, 166, 196 (7 jobs); counts copied from the branch table, not rerun (decision of Task 11), commit 03e4603 | ✓ |
| Lot geometry: 60 bays (50 motorbike in five fingers M1-M5 of ten bays, 10 car in C1 and C2), bay sizes 1.0x2.2 m and 2.5x5.0 m, 6 m central road, 2.5 m aisles, seven zones, seven zone cameras on four zone nodes, six sonar nodes of ten sensors, four gate lanes | branch `ch3-design.tex` `sec:design-lot`; docs/01-system-overview.md lines 7, 66-68; docs/07-hardware-bom.md lines 3-4 (60 bays, 7 zone cameras, 60 sensors on 6 sonar nodes, four gate lanes), commit 03e4603 | ✓ |
| Camera heights 4.5 m (fingers) and 5.5 m (car rows); 130 degree field of view for an oblique finger view; barrier distances 20 m, 30 m, 39-56 m, 66 m | branch `ch3-design.tex` `sec:design-lot`; docs/01-system-overview.md lines 73 (130 degrees, 4.5 m, 5.5 m), 75 (20 m, 30 m, 39-56 m, 66 m); docs/04-slot-monitoring.md line 106, commit 03e4603 | ✓ |
| AD-1 to AD-8 text, about 18 KB/s peak network load, 1 KB result | branch `ch3-design.tex` `sec:design-architecture`, `tab:adr-ad1`..`tab:adr-others`; docs/01-system-overview.md lines 116-123 (AD-1 to AD-8, ~1 KB per event on line 116); docs/08-gate-camera-options.md line 205 (18 KB/s at peak) | ✓ |
| Gate flow rules: 300 ms presence, 15 s barrier close, 60 s abandon, 5-120 s link window, 180 s clear window, fill thresholds 0.45 and 0.25, 2-of-3 confirmation, 3 missed heartbeats | branch `ch3-design.tex` `sec:design-flows`; docs/01-system-overview.md lines 173 (300 ms), 199 (15 s), 205 (60 s), 164 and 255 and 296 (5-120 s), 300 (180 s), 167 and 286 (3 heartbeats); docs/04-slot-monitoring.md lines 56-57 (0.45, 0.25); docs/02-requirements.md lines 30-32, commit 03e4603 | ✓ |
| Latency budget stages (3 000, 150, 300-1 500, 20, 50, 100, 200 ms; total 3.8-5.0 s) | branch `ch3-design.tex` `tab:latency-budget`; docs/01-system-overview.md lines 304-319 (stages and total 3.8-5.0 s) | ✓ |
| Failure-mode behaviours (500-event buffer, 30 s grey-out, 24 h card alert) | branch `ch3-design.tex` `tab:failure-modes`; docs/01-system-overview.md lines 329-335 (500 events line 331, 24 h line 334), docs/02-requirements.md line 175 (FR-9.6, 30 s grey-out) | ✓ |
| Gate inference queue: one M/G/1 queue at the one shared inference node, Poisson arrivals of one vehicle every 10 s in total; Pi 5 CPU p95 1.61 s, Hailo-8L p95 0.31 s; about 35 lanes | branch `ch3-design.tex` `sec:design-hardware`; docs/08-gate-camera-options.md §7 "One shared inference node for all four lanes", lines 189-197 (the table columns, lines 189-192, are the total arrival rate at the shared node: Pi 5 CPU 1.61 s and Hailo-8L 0.31 s in the column `1 veh/10 s`, the Service column comes first; "per lane" belongs only to line 196, the headroom of 35 lanes at a peak of one vehicle per 10 s per lane, line 196; 1.00 s service time is an estimate, line 207), commit 03e4603 | ✓ |
| ESP32-S3 limits (3 MB INT8, 512 KB SRAM), OCR pixel heights 16/25/23/60/30, 5.6 mm blur at 1/500 s, 200-500 ms IP frame grab; decision of 10 September 2026 | branch `ch3-design.tex` `sec:design-gate-camera`; docs/08-gate-camera-options.md lines 49-51 (3 MB, 512 KB), 127-136 (16/25 px; 2.8 mm 23 px, 12 mm 60 px, 3.6 mm 30 px), 149-156 (10 km/h, 5.6 mm at 1/500 s), 173 (200-500 ms), 219-220 (decision 2026-09-10); docs/07-hardware-bom.md lines 61, 63 (850 nm), commit 03e4603 | ✓ |
| `tab:gate-camera-cost` and `tab:bom-summary`: rows and quantities only; every price shown as "--" by the user's decision of 2026-12-19 | branch `ch3-design.tex` `tab:gate-camera-cost`, `tab:bom-summary`; docs/07-hardware-bom.md lines 61-99 (item rows and quantities), commit 03e4603 | ✓ |
| Services table (mosquitto:2, TimescaleDB PG 16, redis:7, Python 3.12, Node 22, Next.js 15), 5 s lock timeout, 409/503 | branch `ch4-implementation.tex` `sec:impl-services`, `sec:impl-sessions`; `platform/docker-compose.yml` lines 9-144; 5 s lock timeout: docs/superpowers/plans/2026-09-26-session-rules-and-concurrency-2c3.md line 110 (`DB_LOCK_TIMEOUT_MS` default 5000), platform/backend/app/api/errors.py line 56 (503), commit 03e4603 | ✓ |
| MQTT topics and QoS, 5 s heartbeat, 18 s offline, 30 s FR-5.7 | branch `ch4-implementation.tex` `tab:mqtt-topics`; docs/06-iot-platform-claude-code-guide.md lines 309-317 (topics, 5 s heartbeat, 18 s, FR-5.7 30 s), docs/02-requirements.md line 116, commit 03e4603 | ✓ |
| Data model: four hypertables, retention 30 days/1 year, 30 727 slot events per simulated day, 60 s republish | branch `ch4-implementation.tex` `sec:impl-data`; docs/06-iot-platform-claude-code-guide.md lines 264-294 (hypertables line 264-285, retention line 288, 60 s keep-alive line 294), docs/02 line 207, commit 03e4603 | ✓ |
| Simulation: 60 sonars on 6 nodes, 3.0 s sweep, 5 pings 60 ms apart, 13 ray casts, 1.90 m threshold, 7 cameras on 4 zone nodes, 14 nodes, S1-S4 done, 20-minute acceptance with ten properties, S6 200 bays in April 2027 | branch `ch4-implementation.tex` `sec:impl-simulation`; docs/05-simulation.md lines 79-80, 92, 102, 110-115, commit 03e4603 | ✓ |
| `fig:unity-scene`: frame at 400 s of Demo1.mp4, the user's demonstration video (link in `\SimVideoURL`); bay C1-2 occupied, fill ratio 0.68 read from the frame | Demo1.mp4 at 400 s, the user's demonstration video | ✓ |
| CON-2 (self-hosted, fully offline on a LAN), cited in Chapters 2 and 3 | docs/02-requirements.md line 221, commit 03e4603 | ✓ |
| FR-5.7 (bays UNKNOWN within 30 s of an unhealthy node), cited in Chapters 3, 4, 6 and Appendix B | docs/02-requirements.md line 116; docs/06-iot-platform-claude-code-guide.md line 317 (18 s inside the 30 s), commit 03e4603 | ✓ |
| FR-9.6 (board "as of" stamp, grey out after 30 s), used in Chapters 4 and 6 | docs/02-requirements.md line 175, commit 03e4603 | ✓ |
| Flicker claim in AD-7 ("the board flickers when a pedestrian crosses a bay") | docs/01-system-overview.md line 122 (AD-7); docs/04-slot-monitoring.md line 135, commit 03e4603 | ✓ |
| Gate inference queue: 1.0 s service time (an estimate), total arrivals at the shared node one vehicle every 10 s (1.61 s on the Pi 5 CPU, 0.31 s with Hailo-8L); 35 lanes at a peak of one vehicle per 10 s per lane | docs/08-gate-camera-options.md lines 189-192 (column `1 veh/10 s`, total at the shared node), 196-197 (per lane, 35 lanes) and 207 (1.0 s estimate) | ✓ |
| Option A chosen first for capture on the trigger edge (the RTSP stream costs 200-500 ms); the cost comparison is Phase 2 | docs/08-gate-camera-options.md §6.3, lines 170-178, commit 03e4603 | ✓ |
| 850 nm illuminator; 10 km/h motorbike; 5.6 mm blur at 1/500 s | docs/07-hardware-bom.md line 63; docs/08-gate-camera-options.md lines 149-160, commit 03e4603 | ✓ |
| Lens focal lengths 2.8 / 3.6 / 12 mm and 23 / 30 / 60 pixel character heights | docs/08-gate-camera-options.md lines 133-136, commit 03e4603 | ✓ |
| The 0.5 m margin in "H - 0.5 m" (1.90 m at H = 2.4 m) | docs/04-slot-monitoring.md line 229, commit 03e4603 | ✓ |
| About 1 KB per result | docs/01-system-overview.md line 116 (AD-1: "~1 KB/event"), commit 03e4603 | ✓ |

## Chapter 5: Core Pipeline Evaluation

| Claim or number | Source (file, section or line, commit) | Checked |
|---|---|---|
| Exact plate 172 of 183 (94.0 %, 95 % interval 89.6-96.6); baseline `fast-plate-ocr` 169 (92.3 %); two-line 157 of 165 against 151; one-line 15 of 18 against 18 | docs/03-vehicle-recognition.md section 9.2 line 372; ml/reports/2026-11-24-plate-ocr.md table, commit 03e4603 | ✓ |
| Body type 98.2 % top-1 (2394 of 2438) against zero-shot 90.2 %; 92 % of the split is Stanford Cars | docs/03 section 9.2 line 373; ml/reports/2026-11-24-body-type.md lines 11, 19-20, commit 03e4603 | ✓ |
| Latency p95 950 ms (1080p) and 1116 ms (12 MP), budgets 1.5 s and 3 s; re-measured 2026-11-26 in the container, i5-13400F | docs/03 section 9.2 line 374; ml/reports/2026-11-25-export.md line 92, commit 03e4603 | ✓ |
| Recognizer components: YOLO11s COCO classes, fast-alpr YOLOv9-t, YOLO11n character detector, SigLIP 2 + logistic regression over five types, colour by rules, motorbike colour below the rider | docs/03 section 9.1 table (lines 360-364); branch ch4-implementation.tex `tab:recognizer-built`, commit 03e4603 | ✓ |
| Seven image-quality measurements; 1 882 real plate regions; plate width fails below 60 px; high 0.85, read 0.70; medium cap for motorbikes and for vehicles over 85 % of the image; Wilson 95 % interval (FR-3.12) | docs/03 lines 378-384; branch ch4-implementation.tex `sec:impl-recognizer`, commit 03e4603 | ✓ |
| Appearance at exit from embedding similarity, colours and car type (no separate Re-ID model) | docs/02-requirements.md FR-4.11 line 100; docs/03 line 363, commit 03e4603 | ✓ |
| FR-3.1 92 % on gate images not measured; FR-3.5 body type at least 85 % | branch ch5-evaluation.tex `sec:eval-recognizer`; ml/reports/2026-11-24-body-type.md line 11, commit 03e4603 | ✓ |

## Chapter 6: End-to-End Integration and Deployment

| Claim or number | Source (file, section or line, commit) | Checked |
|---|---|---|
| Acceptance run: 20 minutes, a car every 20 s, one exit in ten with the wrong plate, ten of ten three times, merged 8 October 2026; last run 14 nodes and 6 375 messages | branch ch5-evaluation.tex `sec:eval-simulation`; docs/superpowers/plans/2026-10-05-unity-lot-simulation-3-followups.md (6 375), commit 03e4603 | ✓ |
| `tab:sim-results`: the ten checks and their requirement IDs | branch ch5-evaluation.tex `tab:sim-results`; docs/02-requirements.md FR/AD IDs, commit 03e4603 | ✓ |
| Live drive on 9 October: 34 minutes, 14 nodes, no backend error, the mock waited when it saw another simulator | branch ch5-evaluation.tex `sec:eval-simulation` | ✓ |
| NFR-7: 30 727 slot events in one simulated day, 3 456 000 rows if every tick were stored, under 1 % | docs/02-requirements.md NFR-7 line 207; docs/06 section 4.3 line 294, commit 03e4603 | ✓ |
| Platform dashboard: eleven pages, three roles; board returns only counts, states and geometry (AD-6, FR-9.7), greys out after 30 s; `fig:ui-lot-plan`, `fig:ui-board`, `fig:ui-recognition` and their data from mock or simulated nodes | branch ch4-implementation.tex `sec:impl-ui`, `fig:ui-*` captions; Report/figures/ui-*.png | ✓ |
| Compose stack: seven services, recognizer on the internal network with no published port | Report/chapters/ch4-platform.tex `tab:services` (source docs/, commit 03e4603) | ✓ |
| Published ports: mosquitto, db, backend and frontend publish a host port; redis, recognizer and mock do not | platform/docker-compose.yml lines 18-19, 49-50, 90-91, 138-139 (no `ports:` for redis, recognizer, mock), commit 03e4603 | ✓ |
| Benchtop lessons: 32 ms gap and median of three against 60 ms and median of five at 2.4 m (FR-6.2, FR-6.3); gate fell back to local card checking within 7.6 s; open and flag on an unreadable plate (FR-4.12, FR-1.5) | branch ch5-evaluation.tex `sec:eval-lessons` items 2, 4, 5 | ✓ |

## Chapter 7: Evaluation, Conclusions and Future Work

| Claim or number | Source (file, section or line, commit) | Checked |
|---|---|---|
| RQ6 answer: ten of ten checks three times, 14 nodes, 6 375 messages, 34-minute live drive, 30 727 events | branch ch6-plan-conclusion.tex RQ3 box; rows already listed under Chapter 6 (`sec:eval-simulation`) | ✓ |
| RQ5 answer: the comparison hypothesis (ultrasonic wins per-bay accuracy, camera wins cost, scalability and information, neither dominates); open until M1 | branch ch6-plan-conclusion.tex RQ2 box; docs/01 section 8 and docs/02 section 11, commit 03e4603 | ✓ |
| `tab:plan_vs_results` platform rows: platform services, recognizer, Unity simulation, comparison pipeline, edge nodes, TLS and NFR-9 open; eleven pages; S6 200-bay test in April 2027 | branch ch6-plan-conclusion.tex `tab:plan-vs-results` and its opening paragraph | ✓ |
| Definition of done: two items met outright, two in software, one-command start not tried on a clean machine, five need field or edge | branch ch6-plan-conclusion.tex 'Plan against results' paragraph; docs/01 section 8 | ✓ |
| Limitations rows: no edge hardware; public splits with 92 % of the body-type split one car dataset; simulated sensors behave as modelled; pilot is ten motorbike bays; broker without TLS; AGPL-3.0 detector weights and non-commercial baseline reader; bench with toy cars, front-facing sensors, 10 to 20 trials a case | branch ch6-plan-conclusion.tex `tab:limitations` | ✓ |
| Pilot M1: ten bays, one zone camera, one sonar node of ten sensors, sensors at 2.4 m, camera at 4.5 m, Raspberry Pi 5 and HF reader by default, three pre-purchase checks, zone node, sonar node (60 ms, median of five, two-of-three) and gate I/O node firmware, 1/500 s shutter test under the 850 nm lamp, 100 gate images, laser meter and lux meter | branch ch6-plan-conclusion.tex `sec:plan-pilot` | ✓ |
| Comparison study: one label in ten checked by hand, about 200 hand events, at least 1 000 observations per source (FR-10.2), FR-10.3 to FR-10.8, 200-bay scale test (S6), 72 h soak (NFR-4) | branch ch6-plan-conclusion.tex `sec:plan-study`; docs/02-requirements.md FR-10, commit 03e4603 | ✓ |
| Timeline rows, platform track (Jan to May 2027): purchase and camera head in January, nodes and mounting in February, 300 daytime gate images in March, 1 000 observations and soak in April, analysis and defence in May | branch ch6-plan-conclusion.tex `tab:phase2-timeline` | ✓ |
| Timeline rows, gate track: field dataset, NUC latency, streaming with 1 to 4 RTSP cameras, 24 to 72 h endurance run, Alembic, snapshot-token tests, pilot, final report (weeks of the team table mapped to months by the author) | team text `tab:future_schedule` (Report/chapters/ch7-conclusion.tex before this commit) | ✓ |
| Timeline integration row and `sec:conc_integration` steps, acceptance checks and option costs; the `tab:risks` gate rows and the two-records row | design section 6 (docs/superpowers/specs/2026-12-19-phase1-report-merge-design.md); Chapter 4 `sec:arch_subsystems`; no measured numbers | ✓ |
| `tab:risks` platform rows: no place for sensors, parts late, 1/500 s not reached, plate reads below 92 %, too few vehicles, rain, platform host down (prices removed) | branch ch6-plan-conclusion.tex `tab:risks` | ✓ |

## Appendices

| Claim or number | Source (file, section or line, commit) | Checked |
|---|---|---|
| Appendix B message schemas (eleven types, required and optional fields) | branch `appendix.tex` `tab:app-schemas`; platform/shared/schemas/*.json, commit 03e4603 | ✓ |
| `tab:app-trace`: meaning of every FR/NFR ID cited in chapters 2 to 7, shortened | docs/02-requirements.md FR and NFR tables, commit 03e4603; section column from the chapters' own `\ref`s | ✓ |
| `tab:app-supervisor`: five supervisor requirements, report sections and status | docs/02 section 1 (traceability); Table `tab:subsystem_roles` in Chapter 4; no new numbers | ✓ |
| Abstract: 16/17 plates, 88 tests twice, 14 ms swipe, 10/10 checks three times, 60 bays | numbers already in the team text and in `tab:sim-results` (Chapter 6); no new source | ✓ |
