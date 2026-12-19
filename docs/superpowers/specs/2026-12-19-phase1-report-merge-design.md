# Merging SmartParkingLot into the team's Phase 1 report — design

**Date:** 2026-12-19
**Status:** approved by the user on 2026-12-19, with the changes in §9 items 4–10
**Target:** `Report/` in the SmartParkingLot repository (D:\SmartParkingLot), on a new branch
`docs/phase1-report` cut from `main` at 03e4603. The team's 72-page report in D:\SmartParking
(branch `docs/phase1-report`, 2d86f45) is the base text and stays as it is.

## 1. Intent

The graduation thesis has one title: *Design and implementation of a smart parking management
system integrating license plate recognition and parking slot status monitoring*. It has one set of
five supervisor requirements (doc `02` §1 of SmartParkingLot):
1. Gate architecture and a barrier station with camera and RFID.
2. Vehicle recognition (plate, type, colour) linked to the RFID card.
3. Slot monitoring by ultrasonic sensor and by camera with deep learning.
4. An IoT platform with storage and a dashboard.
5. Testing and comparing the two slot solutions.

Phase 1 produced two code bases:
- **SmartParking** (the team repo) covers the gate: ANPR, Re-ID anti-swap, hybrid streaming, RFID,
  and an operator dashboard. The current report describes it, with measurements at commit `2c9ed17`.
- **SmartParkingLot** (private repo NotHenryLe/SmartParkingLot) covers the lot and the platform:
  - a 60-bay lot with dual-source slot monitoring;
  - MQTT, TimescaleDB, an admin dashboard and a public board;
  - a recognizer service;
  - mock nodes and a Unity simulation;
  - the comparison-study pipeline.

  A complete 53-page report of it exists on branch `claude/iot-proof-of-concept-5a1451` (commit 02071d0).

The user wants **one report** that covers the whole thesis, kept in the SmartParkingLot repository. It presents the two code bases as **two
subsystems of one system** (approach A, chosen by the user). Today the report covers slot monitoring
and the IoT platform only through the 1:64 benchtop; after the merge it covers all five requirements.

## 2. Goals, non-goals, anti-goals

**Goals**
- One coherent report in the existing seven-chapter skeleton, framed as:
  - a **gate subsystem** (SmartParking);
  - a **lot and platform subsystem** (SmartParkingLot).
- The five supervisor requirements become the stated scope, with a traceability table into the
  report's sections.
- Every number keeps its source and its evidence class:
  - *demo images*, *test stack* and *benchtop 1:64* for the gate subsystem;
  - *public test split* and *simulation* for the platform.
- One Phase 2 plan that includes the integration of the two subsystems.
- Length: no hard limit (user's decision): about 110 pages, reached by cutting duplicates only.

**Non-goals**
- New measurements; changes to either code base; merging the repositories.
- A Vietnamese edition.
- Re-deciding anything already settled in the current report: the cover, the BOM dashes, the
  commit pin to `2c9ed17`.

**Anti-goals** (a failure even if it compiles)
- Putting the two recognition pipelines' accuracy side by side as if comparable. They use different
  images and different metrics: 16/17 on 18 demo images versus 172/183 on a public test split.
- Claiming that the subsystems are integrated, or that the comparison study has been run.
- Simulated, public-split or 1:64 results presented as field results; FR-3.1's 92 % shown as met.
- The IoT benchtop described twice.
- Inventing who built what, or why there are two stacks.
- Citing the private SmartParkingLot repository as if a reader could open it.
- Any number not found in a source file; every number must trace to its source.

## 3. Constraints

- **Files and toolchain.** pdfLaTeX, English. `Report/main.tex` holds the preamble, the cover and
  the front matter of the team report, unchanged except for the abstract and abbreviations. Each
  chapter and the appendix sit in `Report/chapters/` (`ch1-introduction.tex` … `ch7-conclusion.tex`,
  `appendix.tex`), pulled in with `\input`. Also in `Report/`: `figures/` and `references.bib`.
  The T5 → `txr` substitution in the preamble stays.
- **Cover.** Identical to the team report: the three students and IDs, the supervisor, the
  committee chair, member and secretary, the phase line "GD1 … Semester 261" and the committee
  name "3CC".
- **Build.** Use the `spk-tex:local` Docker image (see memory `thesis-phase1-report`). Starting Docker
  Desktop needs the user's OK, and it is stopped afterwards.
- **Where the work happens.** A git worktree at `D:\SmartParkingLot\.claude\worktrees\phase1-report`
  on branch `docs/phase1-report`. The main checkout is left alone: it has the user's staged deletion
  of the old `Report/` files, and the untracked `docs/demo/`, which is never committed.
- **Commits.** On that branch only. Merging into `main` and pushing need the user's OK. Before a
  merge, the main checkout's staged deletion has to be committed or unstaged, because git refuses
  to merge into a dirty index. The new `Report/` replaces those files either way.
- **Sources.**
  - SmartParkingLot material is taken from the report branch above (`Report/chapters/*.tex`,
    `Report/figures/`, `Report/references.bib`), docs `01`–`08` and `ml/reports/`, all read from
    the repository, nothing re-measured.
  - Pin it to SmartParkingLot `main` at `03e4603` (the same code as `4601864`, 29 Nov 2026).
  - Gate-subsystem material comes from `D:\SmartParking\report\main.tex` and its 12 figures,
    copied into `Report/figures/`. Its measurement scripts (`report/measurements/`) stay in the
    SmartParking repository: they run against SmartParking code at `2c9ed17` and are cited there.
- **Scope of changes.** The SmartParkingLot report branch and the SmartParking repository are
  source material only and are never modified.

## 4. Approaches

| Approach | Trade-off | Verdict |
|---|---|---|
| **A. Two subsystems of one system** | Matches the title and the five requirements. The duplicates (two recognizers, two dashboards, two session models) must be explained, and the integration goes into Phase 2 | **Chosen by the user** |
| B. Two parallel prototypes, compared | Honest about the duplication, but reads as two half-projects and invites "why build two?" | Not chosen |
| C. SmartParkingLot as the main architecture | Covers the five requirements in one design, but shrinks the team repo's measured gate work to a component | Not chosen |

## 5. Structure, sources and page budget

**Page budget: no hard limit (user's decision); about 110 pages expected** (now 72). Front
matter is about 13 pages and the appendix about 14.

Duplicated material is cut:
- The benchtop is described once (the current §3.5 and Ch. 6).
- The two background chapters are merged.
- The two introductions are merged.

SmartParkingLot's own content is otherwise kept nearly whole.

| Ch. | Keep from the current report | Add from SmartParkingLot (source) | Pages |
|---|---|---|---|
| Front | Cover, declaration, acknowledgements | Abstract rewritten for two subsystems. Abbreviations: MQTT, ACL, TimescaleDB, DTO… Declaration pins both commits. The AI-use appendix covers both reports' drafting | 13 |
| 1 | Background, problem, review, approach | 5 supervisor requirements (SPL ch1 §Project requirements, VN text + English). Concept figure redrawn with both subsystems. RQ5 widened to the comparison study; new RQ6 on the platform. Contributions grouped by subsystem | 9 |
| 2 | All sections, condensed | Camera occupancy, ultrasonic ranging (overhead geometry), MQTT and storage, simulation for testing (SPL ch2 §2–5). Technology tables merged | 12 |
| 3 | Scenarios, criteria C1–C9, baselines, benchtop | FR/NFR summary (SPL `tab:fr-summary`, `tab:nfr`). Lot acceptance criteria C10+, e.g. slot latency p95 < 5 s. Bench-to-project mapping and the comparison hypothesis (`tab:bench-mapping`, `tab:hypothesis-bench`) inside §3.5. SPL's duplicate bench results dropped | 12 |
| 4 | Gate subsystem: architecture, ADR-0001–0005, hardware, modules, DB, method, tests | New §4.1 "Two subsystems and their boundary", with a merged architecture figure. Lot and platform subsystem: lot and pilot (`fig:lot-layout`), layers, AD-1 to AD-8, MQTT topics, data model, session and bay state machines, latency budget, failure modes, planned hardware (SPL ch3, ch4). `check.py` ten gates and CI next to Playwright | 24 |
| 5 | ANPR, colour, Re-ID, streaming | "The platform's recognizer on public test splits" (`tab:recognizer-results`), with an evidence-class paragraph on why it is not comparable. A design-only comparison of the two pipelines: models, licences, latency budgets | 9 |
| 6 | Setups, RFID, E2E, dashboard, deployment, problems | Simulation acceptance run (`tab:sim-results`) with a link to the user's video of the simulation (a placeholder, §9 item 5), the 34-min live drive, storage NFR-7 (SPL ch5 §4). Admin overview, public board and recognition screenshots (SPL ch4). Platform Compose stack in the deployment table. SPL lessons merged into §6.6 | 12 |
| 7 | RQ answers, plan vs results, results, lessons, limitations, schedule | RQ5 and RQ6 answers. Lot rows in the plan-vs-results table. SPL limitations and risks (SPL ch6). One Phase 2 timeline merging SPL's pilot, comparison study and timeline with the current schedule, plus an integration work item (§6) | 10 |
| App. | Environment and API tables, scripts, AI use | MQTT message schemas (`tab:app-schemas`) and topics; supervisor-requirement traceability. The SPL API table is left out: its OpenAPI is served at `/docs` | 14 |

## 6. The subsystem boundary (new text in §4.1 and Ch. 7)

**Phase 1:** the subsystems run separately. The gate subsystem has its own SQLite/PostgreSQL
database and dashboard. The platform's gates are simulated by the mock and Unity gate nodes.

**Phase 2 interface (proposed):** the gate subsystem takes the platform's gate-node role over its
existing MQTT contract:
- it publishes `gate_event` (plate, type, colour, confidence, image reference) and `gate_card`;
- it consumes `gate_cmd`;
- it reports `gate_status`.

This is the platform's AD-1: results, not video, reach the platform. SmartParking's live video stays
on the gate side, for the operator view at the gate PC (MediaMTX).

**Open decision, stated as open in Ch. 7:** which side owns the session and the open/hold decision.
Two options:
- (a) The gate subsystem decides locally, because it holds the Re-ID evidence and must work offline,
  and the platform records the outcome.
- (b) The platform decides via `gate_cmd`, as its session engine does today.

The report presents both, with this trade-off, and does not pick one.

## 7. Figures, references, labels

**Figures**
- New TikZ: the concept figure (Ch. 1) and the two-subsystem architecture (§4.1).
- Brought from the SPL branch: the four TikZ pictures of its ch3: `fig:lot-layout`, `fig:layers`,
  and the two state machines of `fig:session-states`. They use `hcmutblue` and `boxbg`, and the
  calc, arrows.meta and positioning libraries, all already in this preamble.
- Also brought: `ui-admin-overview.png`, `ui-board.png`, `ui-recognition.png`. Check each screenshot
  for personal data before use.
- The redrawn concept figure marks each block by subsystem and by evidence: built and measured,
  built and simulated, or benchtop only.
- Not brought: SPL's `iot-*` images, which duplicate the current report's benchtop figures.

**References**
- Merge SPL's 23 BibTeX keys and drop the duplicates:
  - `dealmeida2015pklot` = `almeida2015pklot`
  - `iot-report` = `iot_report`
  - `docker-compose` = `docker_compose_docs`
  - `shoup2006cruising`, `lin2017survey`, `fastapi_docs`, `onnxruntime_docs`, `espressif_esp32s3`
    appear in both.
- Use the current report's keys and rewrite the SPL citations to match.
- The SmartParkingLot repository is cited as "private repository, available to the committee on
  request" (user's decision). Its numbers cite the design documents and measurement reports inside it.
- The SmartParking repository is cited by its public URL with the commit `2c9ed17`, as the team
  report does now.

**Labels**
- SPL labels (`sec:design-*`, `tab:adr-ad*`…) keep their names.
- A script lists duplicate `\label`s, which must come out empty.
- ADR prefixes stay distinct: ADR-000x is the gate subsystem, AD-x the platform.

## 8. Acceptance

- The PDF builds with no errors, no `??`, no `\todo` and no duplicate labels.
- The page count is reported; there is no hard limit.
- Overfull boxes are under 5 pt.
- Every new figure has been looked at in the rendered PDF.
- A source check: every number added from SmartParkingLot is found in the SPL branch, docs or
  `ml/reports`. The check is a list of number → file.
- No text contradicts the anti-goals.
- The results are committed on the SmartParkingLot branch `docs/phase1-report`; merging and pushing
  wait for the user.

## 9. Decided by the user (2026-12-19)

1. **Length:** no hard limit, about 110 pages; only duplicates are cut.
2. **Two stacks:** explained neutrally. Phase 1 developed the two subsystems in parallel, one
   repository each, and Phase 2 connects them through the platform's MQTT contract. No one is named.
3. **Private repository:** cited as "private repository, available to the committee on request".
4. **Repository:** the merged report is written in the SmartParkingLot repository, not in
   SmartParking.
5. **Simulation video:** the user has a video of the Unity simulation. The report links to it, and
   the link stays empty for the user to fill in.
6. **Cover:** members, supervisor and committee exactly as in the team report.
7. **Phase 2 timeline:** one table by month, January to May 2027, merging both reports' work.
8. **Unity figure:** a frame of the user's demonstration video (`Demo1.mp4`, Google Drive, 8 min
   17 s, 1080p), at 400 s. It shows the Unity scene beside the platform's calibration page, with
   the virtual camera's frame of row C1 and bay C1-2 occupied (fill ratio 0.68). The run in the
   video logs "no operator login, so no ground truth", so the caption claims nothing about ground
   truth.
9. **Video link printed:** `\SimVideoURL` is the Drive link the user gave, so no `\todo` remains.
10. **No prices:** SmartParkingLot's budget and gate-camera cost tables show `--` for every price,
    like the team BOM. Text that argued from a price is rephrased without it.

## 10. Calls made in this design (the user can overrule)

- RQ6 is added for the platform, and RQ5 is widened to the comparison study.
- Every results-table caption names its evidence class.
- The SPL API table is left out of the appendix.
- The Phase 2 session-ownership question is presented as open, with options, rather than decided.
- This design doc and the plan are committed on the report branch, as the repository does for
  every plan.
- Chapters are split into files, so the work can be done and reviewed one chapter at a time.
- The branch is named `docs/phase1-report`, like the team repository's.

## 11. Left to the builder

Exact wording and condensation within each chapter's budget; table and figure placement; the order
of sections inside Ch. 4's platform part; the RQ6 wording; which SPL lessons survive the merge into
§6.6.
