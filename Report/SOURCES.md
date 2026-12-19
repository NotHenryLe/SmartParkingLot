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

## Chapter 3: Baseline System and Acceptance Criteria

| Claim or number | Source (file, section or line, commit) |
|---|---|

## Chapter 4: System Architecture and Methodology

| Claim or number | Source (file, section or line, commit) |
|---|---|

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
