# Merged Phase 1 Report Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Write one Phase 1 thesis report, kept in SmartParkingLot's `Report/`. It presents two
subsystems: SmartParking (the gate) and SmartParkingLot (the lot and the IoT platform). It starts
from the team's 72-page report and adds the SmartParkingLot material from its 53-page report.

**Architecture:**
- **Layout.**
  - `Report/main.tex` keeps the team report's preamble, cover, front matter and back matter.
  - Each chapter becomes one file in `Report/chapters/`, pulled in with `\input`.
- **First task.** It splits the team report verbatim, so the PDF is still 72 pages. It also adds
  the shared resources every later task needs: the bibliography, the figures, the build script and
  the source list.
- **Chapter tasks.** Each one merges SmartParkingLot material into one chapter file, builds, and
  commits.
- **Last task.** It checks the whole report against its sources.

**Tech Stack:**
- pdfLaTeX, BibTeX (IEEEtran) and TikZ, in the `spk-tex:local` Docker image.
- PyMuPDF for page renders; OpenCV from `ml/.venv` for the video frame.

**Spec:** `docs/superpowers/specs/2026-12-19-phase1-report-merge-design.md`

## Global Constraints

**Sources**
- Team text: `D:/SmartParking/report/main.tex` and `report/figures/` (branch `docs/phase1-report`,
  2d86f45). Never modify the SmartParking repository.
- SmartParkingLot report text: `git show claude/iot-proof-of-concept-5a1451:Report/<path>`. Never
  modify that branch.
- SmartParkingLot `docs/01`–`08` and `ml/reports/`, at `main` 03e4603.

**Language and preamble**
- English, pdfLaTeX.
- The preamble is the team's, unchanged, except for one added macro after `\newcommand{\todo}`:
  `\SimVideoURL` (its value is set in Task 1).

**Cover**
- Identical to the team report: students, IDs, supervisor, committee, phase line, committee name.

**Evidence**
- No number without a source. Every number brought from SmartParkingLot gets a row in
  `Report/SOURCES.md`.
- Every results table or figure caption names its evidence class: demo images, test stack,
  benchtop 1:64, public test split, or simulation.

**Never write**
- The two recognizers' accuracies side by side, or as comparable.
- That the subsystems are integrated.
- That FR-3.1 (92 % on gate images) is met.
- That the camera-versus-ultrasonic comparison has been run.

**Framing**
- The two stacks are explained in this sentence or a close paraphrase: "Phase 1 developed the two
  subsystems in parallel, one repository each; Phase 2 connects them through the platform's MQTT
  contract." Name no person.

**Citations**
- SmartParkingLot is `\cite{spl_repo}`, a "private repository, available to the committee on
  request".
- SmartParking is `\cite{spk_repo}`, pinned to commit `2c9ed17` as it is now.
- The gate subsystem's numbers stay as the team report has them.

**Numbering and labels**
- RQ1–RQ6.
- Criteria C1–C9 for the gate subsystem (unchanged) and C10–C17 for the platform.
- ADR-0001…0005 for the gate subsystem and AD-1…AD-8 for the platform.
- Team labels unchanged. SmartParkingLot labels keep their names, and their dropped labels are
  rewritten as the Label Map says. No `\label` is multiply defined.

**Schedule**
- Phase 2 is one timeline by month, January–May 2027.

**Prices**
- No prices anywhere (user's decision, 2026-12-19). Every unit price, total and budget figure, in
  USD or VND, shows as `--`, as in the team BOM. Tables keep items and quantities.
- Text that argues from a price (for example "saves USD 176") is rephrased without the figure. The
  cost comparison is Phase 2 work.

**Video link**
- `\SimVideoURL` is
  `\url{https://drive.google.com/file/d/10RtA_iqYGL_oAubEkpgZdFCvz978YO4Q/view}` (user's decision,
  2026-12-19).

**Build and Docker**
- `bash Report/build.sh`. Docker Desktop was started with the user's OK given on 2026-12-19; it is
  stopped in Task 11.
- Never run `docker compose`, and never touch the `smartparkinglot` or `smart-garden` stacks.

**Commits**
- Only on branch `docs/phase1-report` in the worktree
  `D:/SmartParkingLot/.claude/worktrees/phase1-report`.
- Every commit message ends with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- No push and no merge. `docs/demo/` is never committed.

## Review Focus

1. **A number changed in transit**, such as 172/183, 94.0 %, 6 375 messages or 30 727 events: each
   chapter task adds a `SOURCES.md` row per number, and Task 11 re-reads every row against its
   source.
2. **A reference to SmartParkingLot material that moved or was dropped**, such as
   `tab:bench-results` or `sec:impl-ui`: tasks follow the Label Map, and Task 11 builds with
   `STRICT=1`, which fails on any undefined reference.
3. **A simulated or public-split result read as a field result**, or the two recognizers read as
   comparable: every results caption names its evidence class, and Task 11 greps the risky phrases
   and reads each hit.
4. **The same topic told twice**, such as the benchtop, plate formats or related systems: each
   chapter task drops the SmartParkingLot text the team text already covers, and Task 11 compares
   all section titles.
5. **Vietnamese text set without `\vn`**, as in the supervisor requirements: `build.sh` fails on
   "Missing character" and on an undefined T5 font shape.

---

## File structure (all under the worktree)

| File | Responsibility | Task |
|---|---|---|
| `Report/main.tex` | Team preamble, cover, front matter, `\input`s, List of Publications, bibliography, `\appendix` | 1, 10 |
| `Report/chapters/ch1-introduction.tex` | Ch. 1 | 1, 2 |
| `Report/chapters/ch2-background.tex` | Ch. 2 | 1, 3 |
| `Report/chapters/ch3-baseline.tex` | Ch. 3 | 1, 4 |
| `Report/chapters/ch4-architecture.tex` | Ch. 4: subsystem boundary, gate subsystem, method, testing; `\input`s `ch4-platform` | 1, 5 |
| `Report/chapters/ch4-platform.tex` | Ch. 4: the platform subsystem's sections | 5 (stub), 6 |
| `Report/chapters/ch5-vision-streaming.tex` | Ch. 5 | 1, 7 |
| `Report/chapters/ch6-integration.tex` | Ch. 6 | 1, 8 |
| `Report/chapters/ch7-conclusion.tex` | Ch. 7 | 1, 9 |
| `Report/chapters/appendix.tex` | Appendix A (team) and B (platform contract, traceability) | 1, 10 |
| `Report/references.bib` | Team entries plus SmartParkingLot's | 1 |
| `Report/figures/` | 12 team figures, 3 platform screenshots, `unity-scene.jpg` | 1 |
| `Report/SOURCES.md` | Number → source for everything added from SmartParkingLot | 1–10 |
| `Report/build.sh`, `Report/tex/Dockerfile`, `Report/.gitignore`, `Report/README.md` | Build and how to use it | 1 |

## Label Map

**New labels and the task that creates them.** Earlier tasks may reference them; until then the
build reports them as undefined, which is allowed outside `STRICT=1`.

| Task | Labels |
|---|---|
| 2 | `sec:intro-requirements`, `tab:supervisor-reqs` |
| 3 | `sec:bg-camera`, `eq:fill-ratio`, `sec:bg-ultrasonic`, `eq:beam`, `sec:bg-iot`, `sec:bg-simulation`, `tab:plate-forms` |
| 4 | `sec:base_platform`, `tab:fr-summary`, `tab:nfr`, `tab:constraints`, `tab:acceptance_platform`, `tab:bench-mapping`, `tab:hypothesis-bench` |
| 5 | `sec:arch_subsystems`, `fig:subsystems`, `tab:subsystem_roles`, `tab:check-gates` |
| 6 | `sec:design-lot`, `fig:lot-layout`, `sec:design-architecture`, `fig:layers`, `tab:adr-ad1`…`tab:adr-ad4`, `tab:adr-others`, `sec:design-flows`, `fig:session-states`, `sec:design-latency`, `tab:latency-budget`, `sec:design-failures`, `tab:failure-modes`, `sec:design-hardware`, `sec:design-gate-camera`, `tab:gate-camera-cost`, `tab:bom-summary`, `sec:impl-services`, `tab:services`, `sec:impl-sessions`, `sec:impl-contract`, `tab:mqtt-topics`, `sec:impl-data`, `sec:impl-simulation`, `fig:unity-scene` |
| 7 | `sec:eval-recognizer`, `tab:recognizer-built`, `tab:recognizer-results`, `tab:pipelines` |
| 8 | `sec:eval-simulation`, `tab:sim-results`, `sec:int_platform_ui`, `fig:ui-lot-plan`, `fig:ui-board`, `fig:ui-recognition` |
| 9 | `sec:plan-pilot`, `sec:plan-study`, `sec:conc_integration`, `tab:phase2-timeline`, `tab:risks` |
| 10 | `app:contract`, `app:schemas`, `tab:app-schemas`, `app:traceability`, `tab:app-trace`, `tab:app-supervisor` |

**SmartParkingLot labels that do not survive.** Rewrite every reference to them as shown.

| Dropped | Use instead |
|---|---|
| `ch:intro`, `ch:design`, `ch:implementation`, `ch:evaluation`, `ch:plan` | `ch:introduction`, `ch:architecture`, `ch:architecture`, the chapter now holding the result, `ch:conclusion` |
| `sec:intro-rq`, `sec:intro-scope` | `sec:intro_goals` |
| `sec:intro-motivation`, `sec:intro-problem`, `sec:intro-contributions`, `sec:intro-outline` | `sec:intro_background`, `sec:intro_problem`, `sec:intro_contributions`, `sec:intro_outline` |
| `sec:bg-anpr`, `sec:bg-choices`, `tab:tech-choices` | `sec:bg_anpr`, `sec:bg_choices`, `tab:tech_summary` |
| `sec:bg-related`, `tab:related-work` | `sec:intro_review`, `tab:solution_comparison` |
| `sec:design-requirements` | `sec:base_platform` |
| `sec:impl-process`, `tab:plans` | dropped, no reference |
| `sec:impl-ui` | `sec:int_platform_ui` |
| `sec:impl-recognizer` | `sec:eval-recognizer` |
| `sec:impl-checks` | `sec:arch_testing` |
| `sec:eval-bench`, `fig:iot-bench`, `fig:iot-review`, `fig:iot-benchmark`, `tab:bench-results` | `sec:base_benchtop`, `fig:iot_results`, `fig:base_exception_review`, `fig:iot_results`, `tab:iot_metrics` |
| `sec:eval-lessons` | `sec:int_problems` |
| `sec:plan-timeline`, `sec:plan-risks`, `sec:plan-conclusion`, `tab:plan-vs-results`, its `tab:limitations` | `tab:phase2-timeline`, `tab:risks`, `ch:conclusion`, `tab:plan_vs_results`, the team's `tab:limitations` |
| `app:api`, `tab:app-api` | dropped; the platform API is served at `/docs` |
| team `tab:future_schedule` | `tab:phase2-timeline` |

---

### Task 1: Worktree, verbatim split, shared resources and the build check

**Files:**
- Create in the worktree:
  - `Report/main.tex` and `Report/chapters/*.tex`, except `ch4-platform.tex`;
  - `Report/references.bib`, `Report/figures/*`, `Report/SOURCES.md`;
  - `Report/build.sh`, `Report/tex/Dockerfile`, `Report/.gitignore`, `Report/README.md`.
- Delete: `Report/proof-of-concept.tex` and `Report/figures/iot-bench.jpg`, with `git rm`.
- Move from the main checkout (they are untracked there, and must not block a later merge):
  - `docs/superpowers/specs/2026-12-19-phase1-report-merge-design.md`;
  - `docs/superpowers/plans/2026-12-19-phase1-report-merge.md`.

**Interfaces:**
- **Produces `Report/build.sh`.**
  - It copies `main.tex`, `references.bib`, `chapters/` and `figures/` to `Report/build/`.
  - It runs `pdflatex`, `bibtex`, `pdflatex`, `pdflatex` there, in `spk-tex:local`, with
    `MSYS_NO_PATHCONV=1` and the mount path from `pwd -W`.
  - It prints:
    - the page count, from "Output written on main.pdf (N pages";
    - every undefined reference and citation;
    - every overfull box;
    - each `\todo{` use in `main.tex` and `chapters/`, except the definition lines.
  - It exits 1 on any of: a `!` error line, "multiply defined", "Missing character", "Font shape
    \`T5" with "undefined", or an overfull box over 5 pt.
  - With `STRICT=1` it also exits 1 on any undefined reference or citation.
- **Produces `SOURCES.md`.** A heading per chapter and a table `| Claim or number | Source (file,
  section or line, commit) |`.

- [ ] **Step 1:** `git -C D:/SmartParkingLot worktree add -b docs/phase1-report D:/SmartParkingLot/.claude/worktrees/phase1-report main`. Then `mv` the two docs into the same paths in the worktree. Then `git rm Report/proof-of-concept.tex Report/figures/iot-bench.jpg` in the worktree.
- [ ] **Step 2: Split the team `main.tex` verbatim.**
  - Chapter files: each runs from its `\chapter{` line (source lines 457, 629, 846, 1061, 1386,
    1529, 1720) to the line before the next banner comment. The files are `ch1-introduction`,
    `ch2-background`, `ch3-baseline`, `ch4-architecture`, `ch5-vision-streaming`,
    `ch6-integration` and `ch7-conclusion`.
  - Appendix: `\chapter{System Configuration…` (line 1890) up to, but not including,
    `\end{document}`.
  - `main.tex` keeps everything else, with `\input{chapters/<name>}` in place of each body.
  - Add `\SimVideoURL` after the `\todo` definition, with the value given in the Global
    Constraints.
- [ ] **Step 3: Bibliography.** Copy the team `references.bib`. Append these SmartParkingLot entries
  from the branch, unchanged: `jocher2024yolo11`, `fastalpr`, `tt24-2023`, `trungdinh22lpr`,
  `tschannen2025siglip2`, `amato2017cnrpark`, `daluz2024pixelwise`, `hcsr04`, `garydyr-beam`,
  `mqtt311`, `light2017mosquitto`, `timescaledb`, `thingsboard-gateway`, `borkman2021perception`,
  `nextjs`.
  - Do not copy `dealmeida2015pklot`, `iot-report` or `docker-compose`. Later tasks cite them as
    `almeida2015pklot`, `iot_report` and `docker_compose_docs`.
  - The five shared keys keep the team's entry.
  - Add `spl_repo`, shaped like `spk_repo`: author `{{SmartParking Thesis Team}}`, title
    `{{SmartParkingLot}}: Platform, Slot Monitoring and Simulation Repository`, howpublished
    `Private repository, available to the committee on request`, note `Commit 03e4603, December 2026`.
- [ ] **Step 4: Figures.**
  - The 12 team figures.
  - `ui-admin-overview.png`, `ui-board.png` and `ui-recognition.png`, from the branch with
    `git show … > file`.
  - `unity-scene.jpg`: the scratchpad frame
    `C:/Users/admin/AppData/Local/Temp/claude/s/374466601953/scratchpad/unityframes2/f_400.0.png`,
    saved as JPEG at quality 90 with `ml/.venv` OpenCV (run with `-I`).
  - View the four new images. They must show no personal data: no names, e-mails or account
    details.
- [ ] **Step 5:** Write the remaining files:
  - `tex/Dockerfile`, a copy of the scratchpad `teximg/Dockerfile`;
  - `build.sh`, per Interfaces;
  - `.gitignore` with `build/`;
  - `README.md`: what the report is, `docker build -t spk-tex:local Report/tex`,
    `bash Report/build.sh`, where `\SimVideoURL` is set, and that `SOURCES.md` lists every number's
    source;
  - `SOURCES.md` headings.
- [ ] **Step 6:** Start Docker Desktop. Wait until `docker info` succeeds, and check that
  `docker image inspect spk-tex:local` succeeds (build the image if it does not).
  Run `bash Report/build.sh`. Expected: exit 0, 72 pages, no undefined references, at most the
  team's one 0.45 pt overfull box, and no `\todo` use.
- [ ] **Step 7:** Commit `docs: the merged phase-1 report's scaffold, from the team report split by chapter`.

### Task 2: Chapter 1, Introduction

**Files:** Modify `Report/chapters/ch1-introduction.tex`, `Report/SOURCES.md`.
**Interfaces:** Consumes the Label Map. Produces `sec:intro-requirements` and `tab:supervisor-reqs`.
**Sources:** branch `Report/chapters/ch1-introduction.tex` (all sections),
`ch2-background.tex` §`sec:bg-related`.

- [ ] **Step 1:** In `sec:intro_background` and `sec:intro_problem`, add the lot-side motivation
  and problem: finding a free bay, and per-class availability. Add only what the team text lacks.
- [ ] **Step 2:** Insert the section `Project requirements` `\label{sec:intro-requirements}` after
  `sec:intro_problem`. It holds `tab:supervisor-reqs` with the Vietnamese text in `\vn{}` and its
  English rendering. State these five as the thesis scope, and point to `tab:app-supervisor`.
- [ ] **Step 3:** In `sec:intro_review`, add the systems of `tab:related-work` that
  `tab:solution_comparison` lacks, into that table or its text. Keep one table.
- [ ] **Step 4:** In `sec:intro_approach`, add the two-subsystem paragraph, with the framing
  sentence from the Global Constraints. Redraw `fig:system_concept` in TikZ:
  - two groups: "Gate subsystem (SmartParking)" and "Lot and platform subsystem (SmartParkingLot)";
  - a dashed link between them, labelled "Phase 2: MQTT gate contract";
  - each block's fill marks its evidence: measured (demo images or test stack), simulated, or
    benchtop only, with a legend.
- [ ] **Step 5:** In `sec:intro_goals`:
  - The goal sentence covers both subsystems.
  - Widen **RQ5** to compare camera and ultrasonic monitoring on accuracy, latency, cost,
    scalability and reliability on the same bays.
  - Add **RQ6**: can one self-hosted platform keep gates, both monitoring sources and the
    dashboards consistent, degrade visibly when a node fails, and be verified against a
    simulation before the pilot hardware is bought? Keep the team's *Significance* style.
  - The scope paragraph adds the platform's Phase 1 scope.
- [ ] **Step 6:**
  - `sec:intro_contributions`: group the contributions under the two subsystems.
  - `sec:intro_outline`: describe the merged chapters. Ch. 6's title is "End-to-End Integration,
    Simulation, and Deployment".
- [ ] **Step 7:** Add a `SOURCES.md` row for every number brought in. Run `bash Report/build.sh`.
  Expected: exit 0, and every undefined label belongs to a later task in the Label Map. Render the
  concept figure's page and look at it. Commit `docs: report chapter 1 covers both subsystems`.

### Task 3: Chapter 2, Background

**Files:** Modify `Report/chapters/ch2-background.tex`, `Report/SOURCES.md`.
**Interfaces:** Produces `sec:bg-camera`, `eq:fill-ratio`, `sec:bg-ultrasonic`, `eq:beam`,
`sec:bg-iot`, `sec:bg-simulation` and `tab:plate-forms`.
**Sources:** branch `ch2-background.tex`.

- [ ] **Step 1:** Into `sec:bg_anpr`, merge the Vietnamese plate forms: `tab:plate-forms`, with its
  `tt24-2023` text. Merge also the SmartParkingLot detector and OCR background that the team text
  lacks (YOLO11, fast-plate-ocr).
- [ ] **Step 2:** After `sec:bg_reid`, add the four SmartParkingLot sections with their labels and
  equations:
  - `sec:bg-camera`;
  - `sec:bg-ultrasonic` (overhead geometry, `eq:beam`);
  - `sec:bg-iot` (MQTT, Mosquitto, TimescaleDB);
  - `sec:bg-simulation`.

  Merge `sec:bg-ultrasonic` with any ultrasonic text already in `sec:bg_rfid` or `sec:bg_choices`,
  so the topic is told once.
- [ ] **Step 3:** In `sec:bg_choices`, merge `tab:tech-choices` into `tab:tech_summary`: one table
  whose rows are marked by subsystem. Keep the team's hardware and BOM tables as they are.
- [ ] **Step 4:** `SOURCES.md` rows; build (exit 0, undefined labels only from later tasks); commit
  `docs: report chapter 2 adds slot sensing, IoT messaging and simulation background`.

### Task 4: Chapter 3, Baseline and acceptance criteria

**Files:** Modify `Report/chapters/ch3-baseline.tex`, `Report/SOURCES.md`.
**Interfaces:** Produces `sec:base_platform`, `tab:fr-summary`, `tab:nfr`, `tab:constraints`,
`tab:acceptance_platform`, `tab:bench-mapping` and `tab:hypothesis-bench`.
**Sources:**
- branch `ch3-design.tex` §`sec:design-requirements`;
- branch `ch5-evaluation.tex` §`sec:eval-bench`, `tab:recognizer-results` and `tab:sim-results`;
- SmartParkingLot `docs/02` for the FR and NFR ids.

- [ ] **Step 1:** Add a section `Platform subsystem: requirements and acceptance criteria`
  `\label{sec:base_platform}` before `sec:base_benchtop`. It holds the actors paragraph,
  `tab:fr-summary`, `tab:nfr` and `tab:constraints`.
- [ ] **Step 2:** In the same section, add `tab:acceptance_platform`. Use the columns of
  `tab:acceptance_criteria`, and these rows and verdicts. Confirm each requirement id in `docs/02`
  and each figure in its source.

  | ID | Area | Criterion | Verdict |
  |---|---|---|---|
  | C10 | Plate recognition | FR-3.1 | **Pending**. Public test split 172/183 (94.0 %); gate images in Phase 2 |
  | C11 | Vehicle type and colour | FR-3 targets | **Partial**. Body type 98.2 % top-1 on a public split; colour and gate images in Phase 2 |
  | C12 | Gate recognition latency | NFR-2 | **Partial**. Recognizer p95 950 ms (1080p), 1116 ms (12 MP); trigger to barrier not measured |
  | C13 | Two sources per bay | FR-7.3, FR-7.4, FR-10.1, FR-10.2 | **Pass** (simulation). Acceptance checks 4 and 8 |
  | C14 | Node failure | FR-5.7, FR-6.5, FR-7.6 | **Pass** (simulation). Check 2 |
  | C15 | Slot-state latency | NFR-1 | **Pending** (Phase 2 pilot) |
  | C16 | Storage | NFR-7 | **Pass** (simulation). 30 727 events in a simulated day against 3 456 000 |
  | C17 | Monitoring accuracy and comparison | FR-5 accuracy, FR-10 | **Pending** (Phase 2) |
- [ ] **Step 3:** In `sec:base_benchtop`, add `tab:bench-mapping` and `tab:hypothesis-bench` with
  their text. Include why front-facing 1:64 sensors explain the bench's ultrasonic misses. Do not
  bring `tab:bench-results` or the bench figures: `tab:iot_metrics` and `fig:iot_results` already
  hold them.
- [ ] **Step 4:** The chapter's opening paragraph names both subsystems. Add `SOURCES.md` rows,
  one per verdict figure. Build; commit `docs: report chapter 3 adds the platform's requirements and criteria C10-C17`.

### Task 5: Chapter 4, the boundary, the gate subsystem, method and testing

**Files:** Modify `Report/chapters/ch4-architecture.tex`, `Report/SOURCES.md`.
**Interfaces:**
- Produces `sec:arch_subsystems`, `fig:subsystems`, `tab:subsystem_roles` and `tab:check-gates`.
- `\input{chapters/ch4-platform}` goes right after `sec:arch_database`. Create `ch4-platform.tex`
  as a one-line comment stub, so the build passes before Task 6.

**Sources:**
- design §6;
- branch `ch3-design.tex` AD-1 (`tab:adr-ad1`);
- branch `ch4-implementation.tex` §`sec:impl-services` and §`sec:impl-checks`;
- branch `ch5-evaluation.tex` §`sec:eval-simulation`, first paragraph (the run's method);
- `appendix.tex` `tab:app-schemas`, for the gate messages.

- [ ] **Step 1:** Insert the first section, `Two subsystems and their boundary`
  `\label{sec:arch_subsystems}`. It contains:
  - the framing sentence;
  - `tab:subsystem_roles`, saying what each subsystem covers against the five supervisor
    requirements;
  - `fig:subsystems` (described below);
  - one paragraph on Phase 1 (separate) and the proposed Phase 2 interface;
  - a pointer to `sec:conc_integration` for the open decision.

  `fig:subsystems` is TikZ:
  - left, the gate subsystem: cameras, the ESP32-S3 RFID reader, the gate PC with FastAPI, ONNX,
    MediaMTX, PostgreSQL or SQLite, and the dashboard;
  - right, the platform: Mosquitto, the backend services, PostgreSQL with TimescaleDB, Redis, the
    recognizer, the Next.js admin and board, and the mock and Unity nodes;
  - a dashed Phase 2 link: `gate_event` and `gate_card` up, `gate_cmd` down, `gate_status`
    (MQTT).
- [ ] **Step 2:** Prefix the five existing gate sections' titles with "Gate subsystem: ". Shorten
  where it helps, for example "Gate subsystem: design decisions (ADR-0001 to ADR-0005)". Keep their
  labels.
- [ ] **Step 3:** In `sec:arch_eval_method`, add the platform's method:
  - the simulation acceptance run: 20 minutes on a throwaway stack, an arrival every 20 s, one exit
    in ten with a wrong plate, ten checks;
  - the recognizer's evaluation on public splits (`ml/reports`);
  - the code pin 03e4603.
- [ ] **Step 4:** In `sec:arch_testing`, add `check.py`'s ten gates and the CI as `tab:check-gates`,
  next to the Playwright suite.
- [ ] **Step 5:** The chapter's opening paragraph describes the new order. Add `SOURCES.md` rows.
  Build, render and look at `fig:subsystems`, then commit
  `docs: report chapter 4 opens with the two subsystems and their boundary`.

### Task 6: Chapter 4, the platform subsystem

**Files:** Modify `Report/chapters/ch4-platform.tex` (the stub), `Report/SOURCES.md`.
**Interfaces:** Produces the Task 6 labels in the Label Map.
**Sources:** branch `ch3-design.tex` §§`sec:design-lot` to `sec:design-hardware`;
`ch4-implementation.tex` §§`sec:impl-services`, `sec:impl-sessions`, `sec:impl-contract`,
`sec:impl-data` and `sec:impl-simulation`.

- [ ] **Step 1:** Write these sections, in this order. Each title starts with "Platform subsystem: ".
  1. The lot and the pilot: `sec:design-lot`, `fig:lot-layout`.
  2. Architecture and decisions: `sec:design-architecture`, `fig:layers`, AD-1 to AD-4,
     `tab:adr-others`.
  3. Gate flows, state machines and latency: `sec:design-flows`, `fig:session-states`, and a
     subsection `sec:design-latency` with `tab:latency-budget`. Add one sentence: the gate
     subsystem's own flow is in `sec:arch_software`, and which side owns the session is decided in
     Phase 2 (`sec:conc_integration`).
  4. Failure modes: `sec:design-failures`, `tab:failure-modes`.
  5. Hardware: `sec:design-hardware`, a subsection `sec:design-gate-camera`, `tab:gate-camera-cost`
     and `tab:bom-summary`. Both tables keep their rows and quantities, with every price as `--`
     (Global Constraints, Prices). The text explains the gate-camera decision without
     figures.
  6. Services, sessions, contract and data: subsections `sec:impl-services` (with `tab:services`),
     `sec:impl-sessions`, `sec:impl-contract` (with `tab:mqtt-topics`) and `sec:impl-data`.
  7. The simulation: `sec:impl-simulation`, with `fig:unity-scene` using `figures/unity-scene.jpg`
     and no `\IfFileExists` fallback. Caption: "The Unity simulation (left) driving the platform:
     the calibration page (right) shows the virtual camera's frame of row C1, with bay C1-2
     occupied (fill ratio 0.68). Frame from the demonstration video." Say nothing about ground
     truth in the caption.
- [ ] **Step 2:** Rewrite every SmartParkingLot reference with the Label Map. Drop the process
  history (`tab:plans`) and any text that repeats Ch. 2 or Ch. 3. Keep every table.
- [ ] **Step 3:** Add a `SOURCES.md` row for each number, including the frame's "400 s of
  Demo1.mp4". Build, render the TikZ figures' pages and `fig:unity-scene`'s page and look at them,
  then commit `docs: report chapter 4 adds the platform subsystem's design and implementation`.

### Task 7: Chapter 5, the platform's recognizer

**Files:** Modify `Report/chapters/ch5-vision-streaming.tex`, `Report/SOURCES.md`.
**Interfaces:** Produces `sec:eval-recognizer`, `tab:recognizer-built`, `tab:recognizer-results`
and `tab:pipelines`.
**Sources:**
- branch `ch4-implementation.tex` §`sec:impl-recognizer`;
- branch `ch5-evaluation.tex` §`sec:eval-recognizer`;
- `docs/03` §9.2;
- `ml/reports/`.

- [ ] **Step 1:** Add a section `The platform's recognizer on public test splits`
  `\label{sec:eval-recognizer}` after `sec:eval_reid`. It holds:
  - what was built, in `tab:recognizer-built`;
  - the results, in `tab:recognizer-results`, captioned "Evidence: public test splits";
  - a paragraph on why these numbers are not comparable with `sec:eval_anpr`: different images,
    sample sizes and metrics.
- [ ] **Step 2:** Add `tab:pipelines`, "The two recognition pipelines, by design". Its rows are:
  detector, OCR, vehicle type, colour, appearance or Re-ID, runtime, latency budget, and evaluation
  data. Licence is a row only if both sources state it. There is no accuracy column.
- [ ] **Step 3:** Update the chapter's opening paragraph. Add `SOURCES.md` rows. Build; commit
  `docs: report chapter 5 adds the platform's recognizer and the two pipelines by design`.

### Task 8: Chapter 6, simulation, platform dashboards and deployment

**Files:** Modify `Report/chapters/ch6-integration.tex`, `Report/SOURCES.md`.
**Interfaces:** Produces `sec:eval-simulation`, `tab:sim-results`, `sec:int_platform_ui`,
`fig:ui-lot-plan`, `fig:ui-board` and `fig:ui-recognition`. Consumes `\SimVideoURL`.
**Sources:**
- branch `ch5-evaluation.tex` §§`sec:eval-simulation` and `sec:eval-lessons`;
- branch `ch4-implementation.tex` §`sec:impl-ui` and `fig:ui-recognition`;
- `tab:services`.

- [ ] **Step 1:** Retitle the chapter "End-to-End Integration, Simulation, and Deployment". In
  `sec:int_setup`, add the platform's throwaway and live stacks as setups.
- [ ] **Step 2:** After `sec:int_e2e`, add `The platform against the simulation`
  `\label{sec:eval-simulation}`. It holds:
  - the run;
  - `tab:sim-results`, captioned "Evidence: simulation";
  - the 34-minute live drive;
  - NFR-7 storage;
  - the "fit, not accuracy" paragraph;
  - the sentence "A recording of the simulation driving the platform is at \SimVideoURL."
- [ ] **Step 3:** After `sec:int_demo`, add `Platform dashboards and public board`
  `\label{sec:int_platform_ui}`, with `fig:ui-lot-plan` (using `ui-admin-overview.png`),
  `fig:ui-board` and `fig:ui-recognition`.
- [ ] **Step 4:** In `sec:int_deploy`, add the platform's Compose stack: its services, from
  `tab:services`. In `sec:int_problems`, add the SmartParkingLot lessons the team list lacks.
- [ ] **Step 5:** Add `SOURCES.md` rows. Build, look at the three screenshot pages, and commit
  `docs: report chapter 6 adds the simulation run and the platform's dashboards`.

### Task 9: Chapter 7, answers, results, limitations and the Phase 2 plan

**Files:** Modify `Report/chapters/ch7-conclusion.tex`, `Report/SOURCES.md`.
**Interfaces:** Produces `sec:plan-pilot`, `sec:plan-study`, `sec:conc_integration`,
`tab:phase2-timeline` and `tab:risks`. `tab:future_schedule` is removed.
**Sources:**
- branch `ch6-plan-conclusion.tex` (all of it);
- design §6;
- the team text's Phase 2 table.

- [ ] **Step 1:**
  - `sec:conc_rqs`: answer **RQ5**. The bench hypothesis and a working comparison pipeline in
    simulation; the measured comparison is Phase 2.
  - Answer **RQ6** from the simulation run and the live drive, naming the evidence class.
- [ ] **Step 2:** Add the platform's rows:
  - to `tab:plan_vs_results`, from the branch's `tab:plan-vs-results`;
  - to `sec:conc_results`;
  - to the team's `tab:limitations`, from the branch's limitations, without duplicate rows.
- [ ] **Step 3:** Rename `sec:conc_future` to "Phase 2 plan" (keep its label). Give it these
  subsections:
  - `sec:plan-pilot`;
  - `sec:plan-study`;
  - `sec:conc_integration`: "Connecting the two subsystems". It covers the interface, and the open
    decision with options (a) gate decides locally and (b) platform decides via `gate_cmd`, with
    their trade-off and no pick.
  - `tab:phase2-timeline`: one table by month, January to May 2027. It merges the branch's months
    with the team's work items: field dataset, NUC latency, streaming measurement, slot and gate
    merge, 24–72 h endurance run, Alembic and snapshot-token tests, pilot, final report. Integration
    is its own row.
  - `tab:risks`: the branch's risks, plus the team's risks if any.

  Replace every `\ref{tab:future_schedule}` in all chapters (`grep -rn future_schedule Report/`).
- [ ] **Step 4:** Add `SOURCES.md` rows. Build; commit `docs: report chapter 7 answers RQ5-RQ6 and plans phase 2 for both subsystems`.

### Task 10: Appendix and front matter

**Files:** Modify `Report/chapters/appendix.tex`, `Report/main.tex`, `Report/SOURCES.md`.
**Interfaces:** Produces `app:contract`, `app:schemas`, `tab:app-schemas`, `app:traceability`,
`tab:app-trace` and `tab:app-supervisor`.
**Sources:** branch `appendix.tex`; SmartParkingLot `docs/02` §1.

- [ ] **Step 1: Appendix.**
  - A.3 says the measurement scripts are in the SmartParking repository, under
    `report/measurements/`, at commit 2c9ed17.
  - A.4 declares AI use for both subsystems' report text.
  - Add Appendix B, "Platform Contract and Requirement Traceability" `\label{app:contract}`, with:
    - `app:schemas` and `tab:app-schemas`;
    - `app:traceability` and `tab:app-trace`;
    - the new `tab:app-supervisor`: each supervisor requirement, then its report sections for the
      gate and for the platform, then its Phase 1 status.
- [ ] **Step 2: Front matter in `main.tex`.**
  - Abstract, about 350 words, in four paragraphs: problem, two subsystems, Phase 1 results with
    their evidence classes, Phase 2 plan.
  - Abbreviations: add every abbreviation the new text uses that the list lacks, for example ACL,
    AD, CI, FR, NFR, QoS and LWT.
  - Declaration: pin both commits, SmartParking 2c9ed17 and SmartParkingLot 03e4603.
  - List of Publications: mention the comparison study as a candidate paper.
- [ ] **Step 3:** Run `STRICT=1 bash Report/build.sh`. Expected: exit 0. Commit
  `docs: report appendix B and front matter for both subsystems`.

### Task 11: Whole-report check

**Files:** Any `Report/` file a check finds wrong; `Report/SOURCES.md`.

- [ ] **Step 1:** Run `STRICT=1 bash Report/build.sh`. Expected: exit 0. Record the page count.
  There is no `\todo` use. Run
  `grep -n -E "USD|VND|[0-9]+(\.[0-9])?\\,?M\b|đ" Report/chapters/*.tex Report/main.tex`: no price
  may remain.
- [ ] **Step 2:** For every `SOURCES.md` row, open the source and confirm the number. Fix the text
  where it differs, and mark each row checked.
- [ ] **Step 3:** Run `grep -n -i -E "integrat|comparab|field|real-world|in practice|outperform|better than" Report/chapters/*.tex`
  and read each hit against the anti-goals. List every results caption, `grep -n "caption" …`, and
  confirm each names its evidence class.
- [ ] **Step 4:** List every `\section` and `\subsection` title. No topic may appear twice:
  benchtop, plate forms, related systems, ultrasonic geometry.
- [ ] **Step 5:** Render every page with a new or redrawn figure, using the scratchpad `pg.py`
  with offset 13, and look at each one. Fix any overlap or overflow.
- [ ] **Step 6:** Commit `docs: report review fixes` if anything changed. Then stop Docker Desktop,
  and check that `docker info` fails.
