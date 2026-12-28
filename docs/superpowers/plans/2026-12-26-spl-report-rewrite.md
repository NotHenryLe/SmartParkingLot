# Phase 1 report rewritten on SmartParkingLot: implementation plan

**Goal:** an English pdfLaTeX report of 80 to 100 pages in `Report/`, on SmartParkingLot alone, in which every number comes
from a raw result file or a named source line.

**Spec:** `docs/superpowers/specs/2026-12-26-spl-report-rewrite-design.md` (approved 2026-12-26). Executed natively in this
session, one task after another, with an independent number audit at the end.

## Global constraints

- Take no number and no sentence with a number from branch `docs/phase1-report`. Its LaTeX preamble, cover, front-matter
  layout, `build.sh` and `tex/Dockerfile` may be copied.
- No mention of SmartParking (the gate repository) or of the 1:64 bench.
- Measured numbers reach the text only as macros of `Report/numbers.tex`, written by `Report/measurements/make_numbers.py`
  from `Report/measurements/results/*.json`. Each result file records date, commit, machine, command, n.
- Design numbers have a row in `Report/SOURCES.md` with file and line at the commit the report names.
- The live stack `smartparkinglot` is never stopped, written to or rebuilt. Throwaway projects only (`spl-unity`, `spl-rep`).
- Real plates in pictures are masked with a solid box before the file enters git.
- Commits end with the session's trailer. No push, no merge.

## Tasks

- [ ] **1. Scaffold.** `Report/main.tex` (preamble, cover, front matter without text), `build.sh`, `tex/`, `.gitignore`,
  `figures/bk_logo.png`, empty chapters; the bench files on main are removed. Check: `bash Report/build.sh` prints BUILD OK.
- [ ] **2. Seed for the simulation.** `SPL_RANDOM_SEED` in `LocalSettings`, applied to `SimConfig.randomSeed`; test in
  `CoreTests.cs` first. `accept_run.py --seed N`. Check: `check.py --only unity` passes.
- [ ] **3. E8.** `measurements/e08_unity.py`: four seeds, a fresh throwaway stack for each, results of the ten checks, the FR-10
  metrics at settle 0 and 10 s, latency, disagreements. Runs in the background, about 2 h 40 min.
- [ ] **4. E2 to E5.** `measurements/e02_plates.py`, `e03_body_type.py`, `e04_colour.py`, `e05_gate_pairs.py`: the shipped model
  files of `platform/recognizer/models/`, through `spl_recognizer`. Wilson 95 % intervals.
- [ ] **5. E6, E7, E9, E10, E12.** `measurements/stack.py` (project `spl-rep`) and one script each, after E8 so that nothing
  competes for the processor. E11 reads the live database. E1 is `platform/check.py`.
- [ ] **6. Prices.** `measurements/results/prices.json`: item, quantity of `docs/07`, shop, address, date, price; two shops
  where found.
- [ ] **7. References.** Every entry kept in `references.bib` is opened again; every literature number has its page or section.
- [ ] **8. Figures.** TikZ diagrams, charts drawn from the result files, screenshots of the throwaway stack and of Unity.
- [ ] **9. Chapters 3, 4, 5, 6, 1, 2, 7, abstract, appendices.**
- [ ] **10. Audit.** `measurements/audit_numbers.py`: every number typed by hand in the chapters is listed with its
  `SOURCES.md` row, and the ones that also stand in the old report are looked at one by one. `STRICT=1 bash Report/build.sh`.
  The PDF is read page by page.
