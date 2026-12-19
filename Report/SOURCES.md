# Sources of the numbers brought from SmartParkingLot

Every number added from the SmartParkingLot repository (commit 03e4603) has a row here.

## Chapter 1: Introduction

| Claim or number | Source (file, section or line, commit) |
|---|---|
| Lot of 60 bays: 50 motorbike, 10 car | docs/01-system-overview.md line 7; docs/02-requirements.md preamble, commit 03e4603 |
| Per-class free counts; a class with no free bay stops admitting at its lane | docs/02-requirements.md FR-1.8, FR-1.9, commit 03e4603 |
| Bay-state latency and flicker: "within a few seconds" (NFR-1 p95 < 5 s, not stated as a number in the text) | docs/02-requirements.md NFR-1, commit 03e4603 |
| Five supervisor requirements, Vietnamese text and English rendering | branch claude/iot-proof-of-concept-5a1451, Report/chapters/ch1-introduction.tex `tab:supervisor-reqs`; cross-checked against docs/02-requirements.md section 1, commit 03e4603 |
| Pilot = finger M1, ten motorbike bays, one overhead camera and one ultrasonic node at the same time, motorbike entry and exit lanes | docs/07-hardware-and-cost.md lines 4-5; docs/02-requirements.md CON-7, commit 03e4603 |
| Both monitoring solutions write to one event table under a `source` tag | docs/01-system-overview.md line 9, commit 03e4603 |
| Unity simulation: 60 bays, a virtual camera and a virtual ultrasonic sensor on every bay, same messages as the hardware | branch Report/chapters/ch1-introduction.tex C4 (`sec:intro-contributions`); docs/05 (simulation), commit 03e4603 |
| Per-bay sensor networks and camera-based occupancy: PKLot, CNRPark-EXT, per-bay nodes with MQTT broker; strengths and weaknesses | branch Report/chapters/ch2-background.tex `tab:related-work` rows 1-2 (cites lin2017survey, almeida2015pklot, amato2017cnrpark) |
| Recognizer measured on public test splits, not gate images; platform run against simulated nodes only; no pilot hardware bought | branch Report/chapters/ch1-introduction.tex section "Research questions" (last paragraph); docs/01-system-overview.md, commit 03e4603 |
| Out of scope: payment collection (fee computed, not charged), overnight parking forbidden by lot policy | branch Report/chapters/ch1-introduction.tex `sec:intro-scope` "Out of scope" |

## Chapter 2: Theoretical Background and Technology Choices

| Claim or number | Source (file, section or line, commit) |
|---|---|
| Plate lengths 7, 8, 9 and the five printed forms (Table `tab:plate-forms`) | branch `ch2-background.tex`, section "Automatic number plate recognition for Vietnamese plates"; Circular 24/2023/TT-BCA |
| Index 3 left uncorrected at lengths 8 and 9, corrected at length 7 | branch `ch2-background.tex`, paragraph "Correcting the reader" |
| Fill ratio thresholds 0.45 (occupied) and 0.25 (free), two-of-three confirmation | branch `ch2-background.tex`, "Parking-slot occupancy by camera", Eq. `eq:fill-ratio` |
| 3 s tick, 5 s target, 1 s on Raspberry Pi 4 at 768x1024, balanced accuracy 94-97 % (Da Luz et al.) | branch `ch2-background.tex`, same section |
| HC-SR04: 8 pulses at 40 kHz, 2.4 m height, 14 ms floor echo, 38 ms timeout, 60 ms per reading | branch `ch2-background.tex`, "Parking-slot occupancy by ultrasonic ranging" |
| Beam angle 15 deg (datasheet), 20 to 9 deg between 15 and 45 cm, about 10 deg to 145 cm (Dyrkacz); design 30 deg motorbike bay, checked at 40 deg; occupied below H - 0.5 m = 1.90 m; blind zone 2 cm; 1:10 scale limit | branch `ch2-background.tex`, same section, Eq. `eq:beam` |
| MQTT 3.1.1 retained, last will, QoS 1; CoreIOT 4.3.1.9 rule chain failure; CON-2 offline | branch `ch2-background.tex`, "IoT messaging and storage"; docs/01 constraints |
| Technology rows marked P (Mosquitto 2, Python 3.12, PostgreSQL 16 with TimescaleDB, Redis 7, Next.js, Pydantic `sp_schemas`, Unity 6 with MQTTnet, NFR-11) | branch `ch2-background.tex`, Table `tab:tech-choices`; prices omitted by decision of 2026-12-19 |

## Chapter 3: Baseline System and Acceptance Criteria

| Claim or number | Source (file, section or line, commit) |
|---|---|
| 99 functional requirements in ten groups (9, 7, 13, 13, 9, 8, 11, 12, 9, 8); twelve NFRs; seven constraints; CON-2, CON-3, NFR-11 wording | docs/02-requirements.md FR table (99 `FR-` rows), NFR table (12 rows), section 13 Constraints, commit 03e4603; branch `ch3-design.tex` `tab:fr-summary`, `tab:nfr`, `tab:constraints`; prices omitted by decision of 2026-12-19 |
| C10: 172/183 (94.0 %) exact plate, public test split; FR-3.1 is 92 % on 300 gate images | docs/03-vehicle-recognition.md section 9.2 line 372; ml/reports/2026-11-24-plate-ocr.md table row `trained plate all 183`; docs/02 FR-3.1, commit 03e4603 |
| C11: body type 98.2 % top-1 (2394/2438) on a public split; FR-3.5 85 %, FR-3.6 85 % on 200 images | docs/03 section 9.2 line 373; ml/reports/2026-11-24-body-type.md line 11; docs/02 FR-3.5, FR-3.6 |
| C12: p95 950 ms (1080p), 1116 ms (12 MP); NFR-2 p95 < 1.5 s | docs/03 section 9.2 line 374 (ml/reports/2026-11-25-export.md); docs/02 NFR-2 |
| C13: acceptance checks 4 and 8 (FR-7.3, FR-7.4, FR-10.1, FR-10.2) | sim/unity/tools/accept_run.py lines 315 and 352; docs/02 FR ids; branch `ch5-evaluation.tex` `tab:sim-results` |
| C14: acceptance check 2 (FR-5.7, FR-6.5, FR-7.6) | sim/unity/tools/accept_run.py line 286; docs/02 FR ids |
| C15: NFR-1 p95 < 5 s, pilot only | docs/02 NFR-1 |
| C16: 30 727 events in a simulated day against 3 456 000 | docs/02 NFR-7 line 207; docs/06-iot-platform-claude-code-guide.md line 294 |
| C17: FR-5 accuracy, FR-10 comparison, Phase 2 | docs/02 FR-5, FR-10 |
| Bench mapping table rows (RC522, SG90, ESP-NOW, CoreIOT, 128x64 OLED, 480p webcams, 2.4 m overhead) | branch `ch5-evaluation.tex` `tab:bench-mapping`; docs/02 FR-5.3, FR-6.1, FR-7.2, FR-9.2, CON-2 |
| Hypothesis column: ultrasonic moderate misses, 97-99 % at night, camera 88-95 % with IR, p95 3-5 s camera and 3-6 s ultrasonic | docs/04-slot-monitoring.md lines 380-385, commit 03e4603 |
| Bench column: 3 of 20 angled, 0.00 COCO score on 1:64 toy cars, means 2.96 / 2.43 s, maxima 3.68 / 2.67 s, 20 transitions each | branch `ch5-evaluation.tex` `tab:hypothesis-bench` and its closing paragraph (means also in team `tab:zone_ab`; maxima not in the repository docs) |

## Chapter 4: System Architecture and Methodology

| Claim or number | Source (file, section or line, commit) |
|---|---|
| Platform components in `fig:subsystems` and `tab:subsystem_roles` (Mosquitto, backend, TimescaleDB, Redis, recognizer, Next.js admin and board, mock and Unity nodes) | `docs/` design documents and `platform/` layout, commit 03e4603; branch `ch4-implementation.tex` `sec:impl-services` |
| Phase 2 interface: `gate_event`, `gate_card` up, `gate_cmd` down, `gate_status`; platform AD-1 | branch `appendix.tex` `tab:app-schemas`; branch `ch3-design.tex` `tab:adr-ad1`; design spec section 6 |
| Simulation run: 20 minutes, arrival every 20 s, one exit in ten with a wrong plate, ten checks | branch `ch5-evaluation.tex` `sec:eval-simulation`, first paragraph |
| Recognizer evaluated on public splits, reports in `ml/reports` | `ml/reports/2026-11-24-plate-ocr.md`, `2026-11-24-body-type.md`, `2026-11-25-export.md`, commit 03e4603 |
| `check.py` ten gates and test counts (132, 976 of which 793 without a database, 87, 84, 183, 97, 135 of 142); CI in seven jobs | branch `ch4-implementation.tex` `sec:impl-checks`; `platform/check.py` GATES tuple; `.github/workflows/contract.yml` (7 jobs), commit 03e4603 |

## Chapter 5: Core Pipeline Evaluation

| Claim or number | Source (file, section or line, commit) |
|---|---|

## Chapter 6: End-to-End Integration and Deployment

| Claim or number | Source (file, section or line, commit) |
|---|---|

## Chapter 7: Evaluation, Conclusions and Future Work

| Claim or number | Source (file, section or line, commit) |
|---|---|

## Appendices

| Claim or number | Source (file, section or line, commit) |
|---|---|
