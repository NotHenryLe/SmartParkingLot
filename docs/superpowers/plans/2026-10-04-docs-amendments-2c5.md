# Plan 2c-5: The Docs 01–07 Amendments, Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Bring docs `01`–`04`, `06` and `07` up to the system that plans 1 to 2c-4 built (a
60-bay, motorbike-first lot with four lanes, registered tags, a lot plan, per-class fees and a node
lifecycle), add dated notes to seven earlier design specs, and add one test that keeps the docs'
exact facts in step with the code.

**Architecture:**
- **One task per doc.** Doc `02` goes first, because every other doc cites its requirement IDs.
  Each task gives the target text of every section it changes, with its sources. The implementer
  places the text, checks every fact against its source, and adds the doc's revision history.
- **The doc-facts test** (`platform/backend/tests/test_doc_facts.py`) checks doc `02`'s taxonomy
  tables against `sp_schemas` (Task 1), and doc `07`'s Quantities table against `nodes.yaml` and
  `lot_geometry.py` (Task 6).
- **Six earlier specs** get dated notes, not rewrites (Task 7).
- **Acceptance** (Task 8) is every `check.py` gate, plus a sweep for stale words whose every
  remaining hit must be justified.

**Tech Stack:**
- Markdown (GitHub-flavoured, with Mermaid in doc `01`).
- Python 3.12 (the host venv runs 3.14), pytest 9; the backend's `scripts` and the `sp_schemas`
  package.

**Spec:** `docs/superpowers/specs/2026-10-04-docs-amendments-2c5-design.md`

## Global Constraints

**Where the plan runs**
- **The worktree.** The plan runs in the git worktree
  `D:/SmartParkingLot/.claude/worktrees/docs-amendments-2c5`, on branch `docs-amendments-2c5`. It
  never runs in the main checkout.
  - Before Task 1 the controller creates it from local `main`:
    ```bash
    git -C D:/SmartParkingLot worktree add D:/SmartParkingLot/.claude/worktrees/docs-amendments-2c5 -b docs-amendments-2c5 main
    ```
  - Then the controller calls `EnterWorktree` with
    `path: D:/SmartParkingLot/.claude/worktrees/docs-amendments-2c5`.
- **Every command is literal.** In a worktree session, the shell guard refuses a command whose
  operands are computed at runtime: `$VAR`, `$(...)`, a `PYTHONPATH` with two entries, or a compound
  construct it cannot verify. This plan uses no shell variables, and paths are written out in full.
  Run commands one at a time.
- **Named commands.** A named command below (`CHECK`, `RUFF`, `SWEEP`) is text to paste with its
  arguments substituted. Never define one as a shell variable or function.
- **Git.** Every git command is `git -C D:/SmartParkingLot/.claude/worktrees/docs-amendments-2c5 …`.
- **Commit trailer.** Every commit message ends with exactly this line, not your own model's name:
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. The commit commands below pass it as
  the last `-m`.
- **Shell.** Run shell steps in Git Bash.
- **One-time setup**, by the controller before Task 1: confirm Docker answers
  (`docker info --format "{{.ServerVersion}}"` prints a version), and run
  `(cd D:/SmartParkingLot/.claude/worktrees/docs-amendments-2c5/platform/frontend && npm ci --prefer-offline --no-audit --no-fund)`.
  Only Task 8's full `CHECK` needs either.

**The live stack is out of bounds.** No task runs a `docker compose` command. Nothing is rebuilt,
restarted or seeded, and the `spl` database is never touched. This plan changes no application code
and ends at the merge.

**Named commands**
- `CHECK <ARGS>` runs the one command:
  ```bash
  D:/SmartParkingLot/platform/.venv/Scripts/python.exe D:/SmartParkingLot/.claude/worktrees/docs-amendments-2c5/platform/check.py <ARGS>
  ```
  The gates are `lint`, `schemas-tests`, `backend-tests`, `contract`, `frontend`, `build` and `db`.
  `--only a,b` runs just those. It ends with a table: one row per gate, `pass`, `FAIL` or
  `skipped`.
- `RUFF <ARGS>` is the venv's ruff:
  ```bash
  D:/SmartParkingLot/platform/.venv/Scripts/python.exe -m ruff <ARGS>
  ```
- `SWEEP` lists every stale-word hit in docs `01`–`07`:
  ```bash
  grep -n -i -E "10 slots|ten slots|2 ?× ?5|2 rows|\bA1\b|\bB5\b|\brow A\b|car plates|seven classes|registered_plate|JSN-SR04T|gate-in-01" D:/SmartParkingLot/.claude/worktrees/docs-amendments-2c5/docs/01-system-overview.md D:/SmartParkingLot/.claude/worktrees/docs-amendments-2c5/docs/02-requirements.md D:/SmartParkingLot/.claude/worktrees/docs-amendments-2c5/docs/03-vehicle-recognition.md D:/SmartParkingLot/.claude/worktrees/docs-amendments-2c5/docs/04-slot-monitoring.md D:/SmartParkingLot/.claude/worktrees/docs-amendments-2c5/docs/05-simulation.md D:/SmartParkingLot/.claude/worktrees/docs-amendments-2c5/docs/06-iot-platform-claude-code-guide.md D:/SmartParkingLot/.claude/worktrees/docs-amendments-2c5/docs/07-hardware-bom.md
  ```

**The doc rules (spec §2), which every doc task follows**
- **Rewrite in place.** A changed section describes the system as it is now. Superseded text is
  removed, not struck through. Text this plan gives verbatim is placed verbatim; the implementer
  changes it only to fix a fact its source contradicts, and says so in the report.
- **Lot or pilot.** Two scales appear throughout:
  - **the lot** is 60 bays (50 motorbike, 10 car) in seven fingers, four gate lanes and fifteen
    nodes;
  - **the pilot** is finger M1: 10 motorbike bays, one nadir zone camera, one sonar node of 10
    sensors, and the motorbike entry and exit lanes. Cars are simulation-only.

  Every rewritten statement that sizes something says which one it means.
- **Scope.** Change only the sections a task lists. Within a listed section, also correct any other
  statement the shipped system contradicts, and name it in the report. Leave every unlisted section
  untouched, even if it looks stale; list such statements in the report instead.
- **IDs.** FR, NFR and CON IDs are never renumbered or reused.
- **Style.** Each doc keeps its own voice, table shapes, heading levels and line wrapping. Doc `01`'s
  diagrams stay Mermaid.
- **Revision history.** Each changed doc ends with:

  ```markdown
  ## Revision history

  | Date | Plan | Sections | Change |
  |---|---|---|---|
  ```

  One row per plan that changed the doc, oldest first. The rows are given in each task.
- **Sources.** Each task names the source of every fact: a spec section in
  `docs/superpowers/specs/`, a code path, or a measurement in the spec. The implementer checks each
  one against its source before committing, and the report lists any that disagreed.

**Exact values from the spec**
- The lot: 50 motorbike bays (fingers M1–M5, codes `M1-01` … `M5-10`), 10 car bays (rows C1 and C2,
  codes `C1-1` … `C2-5`). Seven zones, one camera each. Fifteen nodes: 4 gate (`gate-moto-in`,
  `gate-moto-out`, `gate-car-in`, `gate-car-out`), 4 zone (`zone-m-1` … `zone-m-3`, `zone-c-1`),
  6 sonar (`sonar-m1` … `sonar-m5`, `sonar-c1`), 1 board (`board-1`).
- The pilot: finger M1 (zone `zone-m-1`'s first camera, sonar node `sonar-m1`), lanes `gate-moto-in`
  and `gate-moto-out`.
- NFR-7's measurement: 30 727 `slot_events` rows in the day up to 2026-10-04 05:20 UTC (10 031
  camera, 20 696 ultrasonic), 533 MB for 1 862 605 rows, about 300 bytes a row with indexes, about
  3.4 GB a year at one-year retention. Worst case if every tick were stored: 3 456 000 rows a day.
- New requirement IDs: FR-1.8, FR-1.9, FR-2.6, FR-2.7, FR-4.8, FR-4.9, FR-7.11.

**New and edited Python must pass the lint gate:** 100 columns; in the backend, `sp_schemas` sorts
as a third-party package with `pytest`; `scripts` is first-party. After editing a file's imports,
run `RUFF check --no-cache --fix <FILE>`, then `CHECK --only lint`.

**Test counts at the base** (`main` with this plan committed; the code is as at `919d6f9`): `backend-tests` 558 passed, 82 skipped. Task 1
adds 2 tests, Task 6 adds 7 (one per Quantities row): 567 passed at the end.

---

## Spec clarifications committed with this plan

Made while writing this plan; recorded in the spec's §14:
- **Doc `01`'s diagrams are Mermaid, not ASCII** (spec §4 said ASCII). They stay Mermaid. The new site
  sketch in §2 is ASCII, like the one it replaces.
- **Doc `01` §4.4 checks capacity twice, as the engine does:** when the capture creates the PENDING
  session (`session_engine._create_pending`), and again when the card is read, after the
  lost/blocked and duplicate checks (`session_engine._bind_entry`).
- **Doc `02` FR-9.7's acceptance** names the lot-plan endpoint too: the public plan carries
  geometry, and the minimisation test covers it (`tests/test_public_minimisation.py`). FR-6.1's
  reference to "`04` §5" becomes "`04` §4.4", the section that justifies the geometry.
- **Doc `03` §6.2 follows the engine's order** (blocked or lost, duplicate, capacity, then the session
  to bind) and states that a card event's `session_id` is optional: MQTT has no reply, so a node
  often cannot know it (`sp_schemas.mqtt.CardEvent`, `session_engine._find_pending`). §7 gains the
  one sentence naming doc `08` that spec §5 allowed.
- **Doc `04` §3.1 and §3.6** are touched: the mask class set follows the zone's vehicle class
  (`zones.accepts`), so a motorbike finger counts `motorcycle` masks. §3.6's row assumed motorbikes
  were out of scope, and §3.1's class set (car, bus, truck) would have contradicted the new row.
- **Doc `04` §4.4's motorbike margins** are `0.65 m − D/2`: the neighbouring motorbike's nearest part
  stands 0.15 m inside its own bay. That reproduces every cell of parent spec §3.2's table, and the
  doc now says so.
- **Doc `06`:**
  - §5's topic tree gains the two topics the code has and the doc lacks, `spl/v1/zone/{zone_id}/config`
    and `spl/v1/node/{node_id}/cmd`; the slot topic is `{slot_code}`, as the code names it.
  - §4.1 lists every table and column of `app/models/core.py`, including `slot_state`'s per-source
    columns, `vehicles.inconsistent`, `sessions.plate_in_original` and `gate_status`, which predate
    the listed items but sit in the same block.
  - §7 gains §7.10, `/admin/cards`, the page plan 2b added for registered tags.
  - §8's dated notes move to the revision history (spec §2.1), and §8.1's "Per-zone breakdown
    (FR-9.3)" drops its FR reference, since FR-9.3 now asks for the class counts. Nothing else in
    §8 changes.
- **Doc `07`:**
  - Each priced section is one table with a lot and a pilot column (a quantity and a total for each),
    rather than two sets of tables: one item, one unit price, both scales on one row.
  - The Quantities table is an unnumbered `### Quantities` under §2, like `### Recommendation`
    under §1, so the item ids and section numbers doc `08` cites stay.
  - The lot prices deployment only; test and calibration equipment is the pilot's. The guest card
    pool is one card per bay plus spares (70 for the lot, 20 for the pilot). The lot's gate inference
    node includes the Hailo-8L, because doc `08` §7 shows a Pi 5 CPU failing NFR-2 at four lanes.
  - Both scales include the one self-built Option A camera head (G13, USD 16) that doc `08` §8
    decided to build first. The totals, recomputed item by item: lot ≈ USD 3 434, pilot
    ≈ USD 1 481, the pilot's reduced path ≈ USD 1 080. The plan carries every sum.
- **More spec notes than spec §9 lists:** the parent spec's §3.3 (a shared trigger line would fire
  all ten sensors at once, against round-robin) and §11 (marked done, in Task 7 rather than Task 8);
  the 2c-3 spec's §10 (its risk row's "row-lock hold"); the 2c-4 spec's §10 (six race cases, as its
  §15 records). The mock-restart spec's §4 note goes in §4.1, where `retire_previous_run` is.

---

## File Structure

| File | Responsibility | Task |
|---|---|---|
| `docs/02-requirements.md` | Requirements: changed and new FRs, the taxonomy, NFR-7, done, history | 1 |
| `platform/backend/tests/test_doc_facts.py` | Doc `02`'s taxonomy (1); doc `07`'s quantities (6) | 1 (create), 6 |
| `docs/01-system-overview.md` | Scope, actors, the site, the diagrams, failure modes, history | 2 |
| `docs/03-vehicle-recognition.md` | The plate grammar, the corrector rule, the binding protocol, history | 3 |
| `docs/04-slot-monitoring.md` | Placement, sensors, mounting, timing, mask classes, history | 4 |
| `docs/06-iot-platform-claude-code-guide.md` | Data model, volume, MQTT, API, admin pages, the mock, history | 5 |
| `docs/07-hardware-bom.md` | Quantities, the lot's and the pilot's BOMs, budgets, history | 6 |
| Six specs under `docs/superpowers/specs/` | Dated notes and an "Amended by" line; the parent spec's §11 marked done | 7 |
| `docs/superpowers/specs/2026-10-04-docs-amendments-2c5-design.md` | §14, the planning clarifications | committed with this plan |
| Two follow-ups docs under `docs/superpowers/plans/` | Their "For 2c-5" items marked resolved | 8 |

---
### Task 1: Doc 02, and the test's taxonomy checks

Spec §3 and §10 (doc `02`'s half).

**Files:**
- Create: `platform/backend/tests/test_doc_facts.py`
- Modify: `docs/02-requirements.md` (replaced whole)

**Interfaces:**
- Produces:
  - `tests/test_doc_facts.py`: `DOCS` (the repo's `docs/` directory), `section(doc, prefix) -> list[str]`,
    `table_rows(lines) -> list[list[str]]`, `CODE` (a regex for `` `snake_case` `` words). Task 6
    adds the doc `07` checks with these helpers.
  - Doc `02`'s requirement IDs, which Tasks 2 to 6 cite: FR-1.8, FR-1.9, FR-2.6, FR-2.7, FR-4.8,
    FR-4.9 and FR-7.11, and the changed rows of spec §3.1.

- [ ] **Step 1: Write the failing test**

Create `platform/backend/tests/test_doc_facts.py`:

```python
"""Docs 02 and 07 state facts that mirror the code exactly - spec 2026-10-04
section 10. A later change to an enum, or to the lot's topology, fails here
until the docs follow, and the failure names the doc and the section to edit.

Prose is checked by review, not here. Without docs/ - the backend image ships
none - every test skips."""

import re
from pathlib import Path

import pytest
from sp_schemas.enums import VEHICLE_TYPE_CLASS, ColorName, VehicleClass

#: The repository's docs/, three levels above platform/backend/tests.
DOCS = Path(__file__).resolve().parents[3] / "docs"

pytestmark = pytest.mark.skipif(
    not DOCS.is_dir(), reason=f"no {DOCS}: not a source checkout"
)

#: A `snake_case` word in backticks: a taxonomy value as the docs print it.
CODE = re.compile(r"`([a-z][a-z_]*)`")

#: How doc 02 section 4.1 names each class in its first column.
CLASS_LABELS: dict[str, VehicleClass | None] = {
    "Car": VehicleClass.CAR,
    "Motorbike": VehicleClass.MOTORBIKE,
    "Either": None,
}


def section(doc: str, prefix: str) -> list[str]:
    """The lines of one section of a doc: after the heading that starts with
    `prefix` (for example "### 4.1 "), up to the next heading of the same or a
    higher level."""
    lines = (DOCS / doc).read_text(encoding="utf-8").splitlines()
    level = len(prefix) - len(prefix.lstrip("#"))
    start = next((i for i, line in enumerate(lines) if line.startswith(prefix)), None)
    assert start is not None, f"docs/{doc}: no heading starting {prefix.strip()!r}"
    body = []
    for line in lines[start + 1:]:
        hashes = len(line) - len(line.lstrip("#"))
        if 0 < hashes <= level and line[hashes:hashes + 1] == " ":
            break
        body.append(line)
    return body


def table_rows(lines: list[str]) -> list[list[str]]:
    """The cells of every markdown table row in `lines`, without the header row
    and the separator row."""
    rows = []
    for line in lines:
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if all(set(cell) <= set("-: ") for cell in cells):
            continue
        rows.append(cells)
    return rows[1:]


def test_doc_02_lists_every_vehicle_type_under_its_class():
    listed: dict[str, VehicleClass | None] = {}
    for cells in table_rows(section("02-requirements.md", "### 4.1 ")):
        label, types = cells[0], cells[1]
        assert label in CLASS_LABELS, f"doc 02 section 4.1: unknown class {label!r}"
        for name in CODE.findall(types):
            listed[name] = CLASS_LABELS[label]
    expected = {member.value: vehicle_class for member, vehicle_class in VEHICLE_TYPE_CLASS.items()}
    assert listed == expected, (
        "doc 02 section 4.1 must list exactly the VehicleType values, each under the "
        f"class VEHICLE_TYPE_CLASS gives it.\n  doc:  {listed}\n  code: {expected}"
    )


def test_doc_02_lists_exactly_the_colour_names():
    listed = set(CODE.findall("\n".join(section("02-requirements.md", "### 4.2 "))))
    expected = {member.value for member in ColorName}
    assert listed == expected, (
        "doc 02 section 4.2 must list exactly the ColorName values.\n"
        f"  doc:  {sorted(listed)}\n  code: {sorted(expected)}"
    )
```

Run `RUFF check --no-cache --fix D:/SmartParkingLot/.claude/worktrees/docs-amendments-2c5/platform/backend/tests/test_doc_facts.py`.

- [ ] **Step 2: Run it to see it fail**

Run: `CHECK --only backend-tests`
Expected: FAIL. `test_doc_02_lists_every_vehicle_type_under_its_class` fails: today's §4.1 is a
single line, not a table, so nothing is listed. `test_doc_02_lists_exactly_the_colour_names`
passes already, because §4.2 does not change.

- [ ] **Step 3: Rewrite doc 02**

Replace the whole of `docs/02-requirements.md` with the text below. It keeps every requirement the
doc had, word for word unless the spec's §3 changes it, and adds the seven new ones.

Check these facts against their sources before committing, and list any disagreement in the report:
- FR-1.8, FR-1.9: `platform/backend/app/services/session_rules.py` (`lane_class`,
  `free_for_class`), `session_engine._bind_entry`.
- FR-2.3, FR-2.4: `session_engine._bind_entry`, `session_engine.sweep_cards_not_returned`,
  `app/config.py` `card_not_returned_after_h` (24).
- FR-2.6: migration `0004` (`uq_cards_registered_vehicle`), `app/api/v1/cards.py`.
- FR-2.7, FR-4.5: `session_rules.tag_mismatch_at_entry`, `exit_comparison_plate`, `exit_mismatch`.
- FR-3.5 and §4.1: `sp_schemas/enums.py` `VehicleType`, `VEHICLE_TYPE_CLASS`. The test checks them.
- FR-4.8: parent spec §5; `app/services/fee.py` (`overnight_fee_error`).
- FR-4.9: spec 2026-10-01 §5.
- FR-6.8: parent spec §3.3.
- FR-7.6: `app/services/health.py` `record_health`, `_apply_replayed`.
- FR-7.11: `platform/nodes.yaml`, `scripts/gen_nodes.py`, `scripts/seed.py` `retire_leftover_nodes`.
- FR-9.7: `tests/test_public_minimisation.py`.
- NFR-7: the measurement in Global Constraints.

````markdown
# 02 — Requirements Specification

Requirement IDs are stable and are referenced from every other document and from the implementation guide (`06`).

- **FR** = functional requirement
- **NFR** = non-functional requirement
- **CON** = constraint
- Priority: **M** = must (graded), **S** = should, **C** = could

Two scales appear below. **The lot** is what the platform runs: 60 bays (50 motorbike, 10 car) in seven fingers, four gate lanes. **The pilot** is what is built physically for the comparison study: finger M1, ten motorbike bays, with the motorbike entry and exit lanes (doc `07`).

---

## 1. Traceability to the supervisor's requirements

| Supervisor requirement (VN) | Covered by |
|---|---|
| Khảo sát kiến trúc tổng thể hệ thống và thiết kế trạm barrier ra vào tích hợp camera và đầu đọc thẻ RFID | FR-1.x, FR-2.x, doc `01` |
| Xây dựng khối nhận dạng phương tiện: biển số, kiểu xe, màu chủ đạo; ghi nhận và liên kết dữ liệu ra vào với mã thẻ RFID | FR-3.x, FR-4.x, doc `03` |
| Giám sát ô đỗ bằng cảm biến siêu âm và giải pháp nâng cao bằng camera + học sâu | FR-5.x (camera), FR-6.x (ultrasonic), doc `04` |
| Nền tảng IoT lưu trữ dữ liệu và dashboard trực quan (ô trống/đầy, lịch sử ra vào) | FR-7.x, FR-8.x, FR-9.x, doc `06` |
| Kiểm thử, đánh giá và so sánh hai giải pháp trên độ chính xác, chi phí, khả năng mở rộng, độ tin cậy | FR-10.x, doc `04` §7 |

---

## 2. FR-1 — Barrier station (physical + control)

| ID | Requirement | Pri | Acceptance criterion |
|---|---|---|---|
| FR-1.1 | The entry station shall detect vehicle presence before capture | M | Presence signal is stable for ≥ 300 ms before the capture burst fires; no capture triggered by a pedestrian passing at 1 m/s |
| FR-1.2 | The station shall raise/lower a barrier arm under software command | M | `POST /api/v1/gates/{id}/open` raises the arm within 500 ms |
| FR-1.3 | The barrier shall auto-close after pass-through, or after a 15 s timeout | M | Arm returns to closed in both cases; each close is logged with its cause |
| FR-1.4 | An operator shall be able to force-open/force-close from the dashboard | M | Action succeeds within 1 s and writes an `audit_log` row with the operator identity |
| FR-1.5 | The barrier shall never be blocked by a failed model inference | M | With the ANPR service stopped, a card tap still opens the barrier and creates a session with `plate = UNKNOWN` |
| FR-1.6 | The station shall expose local status indication (traffic light / buzzer) | S | Green on open, red on closed/full, distinct buzzer on reject |
| FR-1.7 | The exit station shall implement the exit flow of `01` §4.5 | M | Card lookup → plate check (FR-4.5) → fee → close session → open |
| FR-1.8 | Each gate lane shall admit one vehicle class, and the lane, not the type classifier, shall set the session's class | M | A session's `vehicle_class` equals its entry lane's, whatever the classifier said |
| FR-1.9 | Entry shall be refused when the lane's class has no free bay | M | Reject `LOT_FULL` with a `rejected_full` alert; a class with no active bays counts as full |

## 3. FR-2 — RFID

| ID | Requirement | Pri | Acceptance criterion |
|---|---|---|---|
| FR-2.1 | The reader shall read a card UID and publish it within 500 ms of presentation | M | Measured over 50 presentations, p95 < 500 ms |
| FR-2.2 | A card UID shall be bound to exactly one session at a time | M | Presenting a UID that is already in an OPEN session is rejected with `DUPLICATE_CARD` |
| FR-2.3 | Card inventory (issued / available / blocked / lost) shall be manageable from the dashboard | M | Admin can block a card or mark it lost; a blocked or lost card is rejected at entry with `CARD_BLOCKED` |
| FR-2.4 | An OPEN session older than 24 h shall raise a "card not returned" alert | S | A guest card gets the alert and is auto-blocked; a registered tag gets one alert per session and stays active |
| FR-2.5 | The card UID shall be stored hashed at rest if the card is a personal credential | C | Not required for anonymous visitor cards |
| FR-2.6 | A registered tag shall be bound to one vehicle, and a vehicle to at most one registered tag | M | A second binding is refused with 409; a tag cannot be rebound or unregistered while its session is open |
| FR-2.7 | At entry, a registered tag on a vehicle whose plate does not match the tag's shall be flagged for review, and the barrier shall still open | M | `mismatch_flag`, `needs_review` and a `tag_vehicle_mismatch` alert; one confusable character is tolerated (`plates_match`) |

## 4. FR-3 — Vehicle recognition (plate, type, colour)

| ID | Requirement | Pri | Acceptance criterion |
|---|---|---|---|
| FR-3.1 | The system shall detect and read Vietnamese car and motorbike plates, both 1-line (long) and 2-line (square), including the one-line motorbike form `59-F1 234.56` | M | ≥ 92 % exact-string accuracy on a held-out set of ≥ 300 real gate images, daytime |
| FR-3.2 | Character-level accuracy shall be reported separately from plate-level | M | Both figures in the evaluation report |
| FR-3.3 | Plate text shall be normalised and format-validated before storage, and normalisation shall never rewrite a position whose character class differs between legal readings (`03` §2.1) | M | Stored as `plate_norm` (uppercase, no separators) plus `plate_text` (display form `51K-123.45`) |
| FR-3.4 | A confidence score shall be stored with every read | M | `plate_conf ∈ [0,1]` present on every `detections` row |
| FR-3.5 | The system shall classify vehicle body type into a fixed taxonomy | M | Taxonomy of §4.1 below; ≥ 85 % top-1 on a held-out set |
| FR-3.6 | The system shall extract the dominant vehicle colour and map it to a named colour | M | ≥ 85 % agreement with human labelling on 200 daytime images |
| FR-3.7 | Recognition shall run at the edge and publish only results plus a cropped image reference | M | No continuous video leaves the gate node |
| FR-3.8 | Gate-side inference shall complete within 1.5 s of the presence trigger | M | p95 measured over 100 entries |
| FR-3.9 | The operator shall be able to correct a plate from the dashboard | M | Correction updates the session, is audited, and the original read is retained |
| FR-3.10 | Night-time performance shall be measured and reported, not assumed | S | Separate accuracy figure for ≥ 100 night images |

### 4.1 Vehicle type taxonomy (fixed)

| Class | Types |
|---|---|
| Car | `sedan` · `suv_crossover` · `hatchback` · `pickup` · `van_minibus` · `truck` |
| Motorbike | `scooter` · `underbone` · `manual_moto` · `big_bike` · `electric_moto` |
| Either | `other` |

Twelve types. The lane sets the vehicle class (FR-1.8), so a type from the other class is a classifier error, not a reclassification. `other` is mandatory — it is what stops the model from confidently mislabelling a vehicle it has never seen, and it gives you a clean bucket for the report.

### 4.2 Colour taxonomy (fixed)

`white` · `black` · `silver` · `grey` · `red` · `blue` · `green` · `yellow` · `orange` · `brown_beige` · `other`

Eleven classes. Rationale in `03` §5: white/silver/grey/black are ~75 % of Vietnamese cars and are the *hardest* to separate, so they must be distinct classes, not merged.

## 5. FR-4 — Session recording and linking

| ID | Requirement | Pri | Acceptance criterion |
|---|---|---|---|
| FR-4.1 | Every entry shall create a session record containing plate, type, colour, timestamp, gate, image references | M | Row exists in `sessions` within 1 s of the card bind |
| FR-4.2 | The session shall be bound to the RFID card UID presented at that entry | M | `sessions.card_uid` non-null for every OPEN session |
| FR-4.3 | A PENDING session with no card within 60 s shall become ABANDONED | M | Verified by test |
| FR-4.4 | Exit shall close the session by card UID and record `plate_out`, `exit_ts`, `duration`, `fee` | M | All fields populated on CLOSED sessions |
| FR-4.5 | The exit plate shall be compared with the entry plate, or, when no entry plate was read and the card is a registered tag, with the tag's plate; a mismatch shall raise a flag and require manual release | M | `mismatch_flag = true`, barrier held, operator sees both crops; plates compared with `plates_match`; a missing plate on either side is an unknown, never a mismatch |
| FR-4.6 | Sessions shall be soft-linked to a slot per `01` §5.3 | S | `slot_id` and `link_confidence` populated where determinable |
| FR-4.7 | Full entry/exit history shall be queryable and exportable | M | Filter by date range, plate, card, type, colour, flag; CSV export |
| FR-4.8 | Each vehicle class shall have exactly one active fee policy, editable by an admin | M | Motorbike: the four tiers of the motorbike-lot design (base, night, curfew overtime, overnight flat) and its ten example rows; car: an explicit zero. A policy whose overnight fee is not more than the most a same-day stay can cost is refused |
| FR-4.9 | A session shall record its card's kind, a registered tag's plate and the tag check as they were at entry | M | Changing a tag's registration later does not change a past session; correcting `plate_in` recomputes the tag check |

## 6. FR-5 — Slot monitoring, camera solution

| ID | Requirement | Pri | Acceptance criterion |
|---|---|---|---|
| FR-5.1 | One zone camera shall monitor one finger of 10 bays: from straight overhead (nadir) over a motorbike aisle, obliquely over a car row | M | The lot's 60 bays covered by 7 cameras; the pilot's 10 by 1 |
| FR-5.2 | Slot regions shall be defined as polygons in image space, editable from the dashboard | M | Admin draws/edits polygons on a live frame; saved to DB; takes effect without restarting the node |
| FR-5.3 | Occupancy shall be computed as an area ratio, not a bounding-box hit test | M | `fill_ratio = area(vehicle_mask ∩ polygon) / area(polygon)`, stored per event |
| FR-5.4 | State transition shall use hysteresis and N-of-M confirmation | M | Occupied ≥ 0.45, free ≤ 0.25, hold in between; 2 of last 3 ticks |
| FR-5.5 | State shall be published within 10 s of the physical change; target p95 < 5 s | M | Measured with a stopwatch over 30 park/leave events |
| FR-5.6 | Accuracy shall be ≥ 95 % against manual ground truth in daylight | M | Confusion matrix over ≥ 500 slot-observations |
| FR-5.7 | Slots shall become UNKNOWN when the source node is unhealthy | M | Kill the node; within 30 s the dashboard shows UNKNOWN, not stale values |
| FR-5.8 | The node shall run within the latency budget on the chosen edge hardware without a dedicated accelerator | S | Documented benchmark on RPi 5 CPU |
| FR-5.9 | Night operation shall be supported with IR illumination and measured separately | S | Separate accuracy figure |

## 7. FR-6 — Slot monitoring, ultrasonic solution

| ID | Requirement | Pri | Acceptance criterion |
|---|---|---|---|
| FR-6.1 | Every bay shall have ultrasonic coverage | M | 1 overhead sensor per bay (geometry justified in `04` §4.4): 60 for the lot, 10 for the pilot |
| FR-6.2 | Sensors shall be triggered round-robin to prevent cross-talk | M | ≥ 60 ms between adjacent triggers; verified by logging simultaneous readings |
| FR-6.3 | Raw distance readings shall be filtered before a state decision | M | Median-of-5 + hysteresis on distance thresholds |
| FR-6.4 | The node shall publish per-slot state with `source = ultrasonic` and raw distance | M | Both `slot_events` and `sensor_readings` rows written |
| FR-6.5 | The node shall publish a heartbeat and register an MQTT LWT | M | Unplugging the node marks its slots UNKNOWN within 30 s |
| FR-6.6 | The solution shall not require the camera solution to function | M | Stop the zone node; ultrasonic states continue to update |
| FR-6.7 | Known false-negative modes shall be characterised, not hidden | M | Report includes the curved-surface echo-scatter case and the empty-slot-with-obstacle case |
| FR-6.8 | Each sonar node shall sweep its 10 sensors, 5 readings each, within 3.0 s | S | Measured; 10 × 5 × 60 ms = 3.0 s, and 2-of-3 confirmation completes within 30 s |

## 8. FR-7 — IoT platform

| ID | Requirement | Pri | Acceptance criterion |
|---|---|---|---|
| FR-7.1 | The platform shall be fully self-hosted and start with a single `docker compose up` | M | Clean machine → running system in < 10 min |
| FR-7.2 | Device communication shall use MQTT with per-device credentials and topic ACLs | M | A gate node's credentials cannot publish to a slot topic |
| FR-7.3 | All slot events shall be persisted to a time-series store with a `source` discriminator | M | `slot_events` hypertable with `source ∈ {camera, ultrasonic, manual}` |
| FR-7.4 | The two monitoring sources shall never overwrite each other | M | Both sources present for the same slot and timestamp in the same table |
| FR-7.5 | A per-slot `primary_source` shall decide the displayed state | M | Switchable at runtime from the dashboard |
| FR-7.6 | Node health shall be tracked via heartbeat + LWT | M | `nodes.last_seen` and online/offline state visible; a heartbeat the broker replays from its retained copy never brings a node online; a node's LWT always takes it offline and never moves `last_seen`; a retired node stays retired whatever it publishes |
| FR-7.7 | REST + WebSocket API shall serve the frontend; OpenAPI shall be published | M | `/docs` reachable; TS types generated from it |
| FR-7.8 | Payload schemas shall be defined once and shared by backend, edge nodes and frontend types | M | `shared/sp_schemas` imported by backend and edge; TS generated in CI |
| FR-7.9 | Retention: raw sensor readings 30 days, slot events 1 year, sessions indefinite | S | Timescale retention policies configured |
| FR-7.10 | Data shall be exportable as CSV and via a JSON API for the evaluation study | M | `/api/v1/export/slot_events?from=&to=&source=` |
| FR-7.11 | `platform/nodes.yaml` shall be the single source of the MQTT ACL, the MQTT users and the node table | M | `python -m scripts.gen_nodes --check` fails on a hand-edited ACL; a seed run retires every node the file does not list |

## 9. FR-8 — Admin dashboard

| ID | Requirement | Pri | Acceptance criterion |
|---|---|---|---|
| FR-8.1 | Live overview with KPI tiles: total / free / occupied / occupancy % / vehicles inside | M | Updates over WebSocket within 1 s of a state change |
| FR-8.2 | Live lot plan drawn from each slot's plan position in metres, with the roads, the one-way lane and the gates, colour-coded by state; the public board draws the same plan | M | Click a slot → its history and both sources |
| FR-8.3 | Entry/exit history table with plate crop thumbnail, type, colour, card UID, times, duration, fee, flags | M | Sortable, filterable, paginated, CSV export |
| FR-8.4 | Vehicle registry searchable by plate with per-vehicle visit history | M | Search returns in < 500 ms on 100 k rows |
| FR-8.5 | Zone/slot calibration editor: draw and edit polygons over a live frame, set each zone's vehicle class and each slot's plan position | M | Changes apply to the running node without redeploy; a zone with active slots keeps its class |
| FR-8.6 | Device page: node list, last heartbeat, state (online / offline / not seen yet / retired), firmware version, restart command; admins retire and restore nodes | M | A node that has never sent a heartbeat is shown as not seen yet, not offline; a node a zone or an active slot uses cannot be retired |
| FR-8.7 | Analytics: occupancy over time, peak-hour heatmap, average dwell time, entries/exits per hour, type and colour distribution | M | Backed by Timescale `time_bucket` / continuous aggregates |
| FR-8.8 | Review queue for `needs_review` plates and `mismatch_flag` sessions | M | Operator can correct and resolve; all corrections audited |
| FR-8.9 | Comparison page (see FR-10) | M | |
| FR-8.10 | Role-based access: admin / operator / viewer | M | A viewer cannot open a barrier |
| FR-8.11 | Audit log of every privileged action | M | |

## 10. FR-9 — Public user view (LED board)

| ID | Requirement | Pri | Acceptance criterion |
|---|---|---|---|
| FR-9.1 | A dedicated unauthenticated route shall render the availability board | M | `/board` loads with no login |
| FR-9.2 | The board shall show the free-slot count of each vehicle class as its dominant elements, readable from 15 m | M | Each class's free count ≥ 320 px digits at kiosk resolutions (1920×1080 and 1080×1920); contrast ratio ≥ 7:1 |
| FR-9.3 | The board shall show each vehicle class's free count beside a simplified, colour-coded lot plan | M | |
| FR-9.4 | The board shall show a FULL banner when free = 0 | M | |
| FR-9.5 | The board shall update over WebSocket with polling fallback | M | Kill the WS; board still updates within 15 s |
| FR-9.6 | The board shall display an "as of hh:mm:ss" freshness stamp and grey out after 30 s of staleness | M | |
| FR-9.7 | The board endpoints shall expose no plate, card, session, vehicle or node data | M | The availability and lot-plan responses carry only counts, slot states and geometry |
| FR-9.8 | The board shall be kiosk-safe: no scrollbars, no interactive chrome, auto-recover from reload | M | Runs 24 h unattended without intervention |
| FR-9.9 | A mobile-friendly variant of the same data shall exist for drivers | S | Same endpoint, responsive layout |

"320 px digits" in FR-9.2 means the count's computed font size, as the board has always been measured (doc `06` §8.1).

## 11. FR-10 — Evaluation and comparison

| ID | Requirement | Pri | Acceptance criterion |
|---|---|---|---|
| FR-10.1 | A ground-truth logging mechanism shall exist | M | Operator marks true slot state from a tablet, or timestamped reference video is annotated |
| FR-10.2 | Accuracy, precision, recall, F1 and confusion matrix shall be computed per source | M | Over ≥ 1 000 slot-observations per source |
| FR-10.3 | Latency distribution (physical change → published state) shall be measured per source | M | Median and p95 |
| FR-10.4 | Cost shall be reported as CapEx per slot and per lot, plus install effort | M | Include cabling, mounting, compute amortised per slot |
| FR-10.5 | Scalability shall be reported as marginal cost and marginal effort of slot N+1, and of slot 100 | M | |
| FR-10.6 | Reliability shall be reported as availability %, MTBF proxy, and a catalogue of failure modes with observed frequency | M | |
| FR-10.7 | Disagreements between the two sources shall be logged and categorised | M | Every disagreement window stored with both readings and the ground truth |
| FR-10.8 | Results shall be reproducible from stored data | M | `eval/` scripts regenerate every figure from the database |

---

## 12. Non-functional requirements

| ID | Requirement | Target |
|---|---|---|
| NFR-1 | Slot-state end-to-end latency | p95 < 5 s, max 10 s |
| NFR-2 | Gate ANPR latency (trigger → barrier command) | p95 < 1.5 s |
| NFR-3 | Dashboard live update latency | < 1 s from event ingestion |
| NFR-4 | Platform availability during a 72 h soak test | ≥ 99 % |
| NFR-5 | Data durability | No event loss on broker restart (QoS 1 + node-side buffer of 500 events) |
| NFR-6 | Concurrent dashboard clients | ≥ 10 without degradation |
| NFR-7 | DB sizing | The lot's 60 bays × 2 sources at a 3 s tick could produce 3 456 000 rows/day if every tick were stored. Publishing on change plus a 60 s keep-alive (doc `06` §4.3) keeps it to tens of thousands: 30 727 `slot_events` rows in one day of the simulated lot (2026-10-04), at about 300 bytes a row with indexes, about 3.4 GB/year at one-year retention. Retention policy must keep the DB under 20 GB/year |
| NFR-8 | Security | No default passwords; MQTT ACL per device; JWT with refresh; public board endpoint read-only and data-minimised |
| NFR-9 | Privacy | Plate images retained 30 days by default; retention configurable; export/erase by plate supported |
| NFR-10 | Maintainability | Every service starts from compose; a new slot is added by drawing a polygon, assigning a sensor index and placing it on the lot plan, and takes its zone's vehicle class, with no code change |
| NFR-11 | Portability | Edge node code runs on both x86 and ARM64; models exported to ONNX |
| NFR-12 | Observability | Structured JSON logs, health endpoints, per-node metrics |

---

## 13. Constraints

| ID | Constraint |
|---|---|
| CON-1 | Vietnamese plate formats per the current registration regulation (TT 24/2023/TT-BCA): 1-line long plate and 2-line square plate; white/yellow/blue/red backgrounds by vehicle category |
| CON-2 | Self-hosted only — no mandatory cloud dependency; the system must run fully offline on a LAN |
| CON-3 | Free/open-source or academically-licensed components only; check the licence of every pretrained weight before use |
| CON-4 | Ultrasonic solution restricted to a covered/overhead-mountable area (see `04` §5.4) |
| CON-5 | Student budget; hardware BOM in `07` must stay within the chosen tier |
| CON-6 | No vehicles in the BOM |
| CON-7 | Both monitoring solutions must be installable on the same bays simultaneously — the pilot finger's ten — since the comparison depends on it |

---

## 14. Definition of done for the whole project

1. `docker compose up` on a clean machine brings up the full platform.
2. A real vehicle drives to the entry gate; within 1.5 s the plate, type and colour appear on the dashboard; the card taps; the barrier opens.
3. The vehicle parks in a bay; within 5 s both the LED board and the dashboard show one fewer free bay of its class, from *both* sources independently.
4. The vehicle leaves; the card is returned; the session closes with a duration and fee; the plate matched.
5. A node is unplugged; its slots go UNKNOWN within 30 s and the board degrades honestly instead of lying.
6. `eval/` regenerates the full comparison — accuracy, latency, cost, scalability, reliability — from stored data, with confusion matrices for both sources.
7. A motorbike parks in a pilot bay and both sources report it within 30 s.
8. The board shows the motorbike and car free counts separately.
9. A registered tag whose vehicle leaves on another plate is held at the exit barrier.
10. `/admin` draws all 60 bays of the lot on the lot plan.

---

## Revision history

| Date | Plan | Sections | Change |
|---|---|---|---|
| 2026-09-17 | 2a (`docs/superpowers/specs/2026-09-15-lot-map-2a-design.md` §12) | FR-9.2 | The board shows two free counts, one per vehicle class, beside the lot plan. The criterion was "count occupies ≥ 30 % of viewport height" and became "each class's free count ≥ 320 px digits at kiosk resolutions": two counts cannot each take 30 % of a portrait screen and leave room for the plan. |
| 2026-10-04 | 2c-5 (`docs/superpowers/specs/2026-10-04-docs-amendments-2c5-design.md` §3) | Intro, FR-1.7–1.9, FR-2.3–2.7, FR-3.1, FR-3.3, FR-3.5, §4.1, FR-4.5, FR-4.8, FR-4.9, FR-5.1, FR-6.1, FR-6.8, FR-7.6, FR-7.11, FR-8.2, FR-8.5, FR-8.6, FR-9.3, FR-9.7, NFR-7, NFR-10, CON-7, §14 | Motorbikes moved into scope on 2026-09-09 (`docs/superpowers/specs/2026-09-09-motorbike-lot-design.md`): a 60-bay lot of 50 motorbike and 10 car bays, four lanes, and a ten-bay motorbike pilot. Plans 1 to 2c-4 built it: lanes by class, registered tags, per-class fees, the lot plan, and the node lifecycle. Seven requirements are new; none is renumbered. |
````

- [ ] **Step 4: Run the tests**

Run: `CHECK --only lint,backend-tests`
Expected: both pass. `backend-tests`: 560 passed (558 + 2).

- [ ] **Step 5: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/docs-amendments-2c5 add docs/02-requirements.md platform/backend/tests/test_doc_facts.py
git -C D:/SmartParkingLot/.claude/worktrees/docs-amendments-2c5 commit -m "docs: doc 02 describes the 60-bay motorbike-first lot, and a test keeps its taxonomies in step" -m "Spec 2026-10-04 sections 3 and 10. The changed and new requirements (lanes by class, lost and not-returned cards, registered tags, the plate rule, the twelve types, per-class fees, the stored card facts, the node rules, the lot plan), NFR-7 measured on the simulated lot, the pilot in CON-7, the parent spec's done items, and a revision history. test_doc_facts.py checks section 4.1 and 4.2 against sp_schemas." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---
### Task 2: Doc 01, the overview

Spec §4.

**Files:**
- Modify: `docs/01-system-overview.md` (§1, §1.1, §1.2, §2, §4.4, §4.5, §7; a revision history at
  the end)

**Interfaces:**
- Consumes: doc `02`'s IDs from Task 1: FR-1.5, FR-1.8, FR-1.9, FR-2.3, FR-2.4, FR-2.6, FR-2.7,
  FR-4.5, FR-4.8, FR-4.9.
- Produces: nothing later tasks read.

Each step below replaces one section: from its heading line up to, not including, the next heading
of the same or a higher level. A heading the text below repeats stays as it is. §3, §4.1 to §4.3,
§4.6, §5, §6 and §8 are not touched.

- [ ] **Step 1: Replace §1's body, keeping its first paragraph**

Keep the first paragraph ("The system manages a parking lot end to end: …") word for word. Replace
the second paragraph ("The project is deliberately built as a **comparison experiment** …") with:

```markdown
The lot is motorbike-first, as a Vietnamese university lot is: **60 bays, 50 for motorbikes and 10 for cars**, with an entry and an exit lane for each class. The platform, the simulation and the scaling argument all assume this lot.

The project is deliberately built as a **comparison experiment**, not just a working system: two slot-monitoring solutions (camera + deep learning, and ultrasonic ranging) run **at the same time on the same ten bays — the pilot finger M1 (§2)**, writing to the same database with a `source` discriminator, so accuracy / cost / scalability / reliability can be measured against a common ground truth rather than argued about.
```

- [ ] **Step 2: Replace §1.1 Scope**

```markdown
### 1.1 Scope

**In scope**
- Four barrier lanes, an entry and an exit lane for each vehicle class, at two plazas set back from the lot. The pilot builds the two motorbike lanes.
- Automatic Number Plate Recognition (ANPR) for Vietnamese car and motorbike plates, 1-line and 2-line, including the one-line motorbike form `59-F1 234.56` (doc `03` §2).
- Vehicle body-type classification (twelve types in two classes) and dominant-colour extraction. The lane, not the classifier, decides a vehicle's class.
- RFID: guest cards issued and returned per visit, registered tags bound to one vehicle, and the binding of a card UID to a parking session.
- A fee policy per vehicle class: a per-visit motorbike tariff with night, curfew and overnight tiers; cars free by an explicit zero-fee policy.
- 60 monitored bays in the platform and the simulation. The pilot's ten are covered physically by **both** a camera-based detector and an ultrasonic sensor.
- Self-hosted IoT platform: MQTT broker, time-series storage, REST + WebSocket API.
- Admin dashboard with a live lot plan, and a public LED-board/user view with a free count per class.
- A simulation environment used to develop and test before hardware exists.

**Out of scope (Phase 1)**
- Payment gateway / cashless payment integration (fee is *computed and displayed*, not collected).
- Multi-storey / multi-lot federation.
- ANPR of foreign or military/special plates.
- Overnight parking. The lot's policy forbids it: a stay that crosses midnight pays the overnight flat fee (FR-4.8), and one longer than 24 h raises "card not returned" (FR-2.4).
- A separate card pool per class: one guest pool serves both.
- Vehicles themselves (the BOM in `07` deliberately excludes them).
```

- [ ] **Step 3: Replace §1.2 Actors**

```markdown
### 1.2 Actors

| Actor | Interacts with | Needs |
|---|---|---|
| Driver | Gate station, LED board | Know whether there is a free bay of their class before entering; take a guest card or tap a registered tag; leave without friction |
| Operator / guard | Admin dashboard | See live state, override the barrier, resolve a failed plate read or a plate mismatch, handle a lost card |
| Administrator | Admin dashboard | Configure zones (their vehicle class) and slots (polygon, sensor, plan position), manage users, manage cards and register tags to vehicles, set each class's fee policy, retire and restore nodes, export data |
| Researcher (you) | Comparison page + `eval/` | Compare the two monitoring solutions against ground truth |
| Edge nodes | MQTT broker | Publish events, receive commands, report health |
```

- [ ] **Step 4: Replace §2**

Replace the whole of §2, from `## 2. Physical layout (pilot)` to the `---` before `## 3.`, with the
text below. The sketch is schematic, not to scale; keep it exactly as given, since its columns are
aligned for a monospace font.

````markdown
## 2. Physical layout

```
  N ↑                                                         (not to scale)
  ENTRY PLAZA                                       EXIT PLAZA
  [moto in][car in]                                 [car out][moto out]
    barriers ▬▬▬▬▬                                  ▬▬▬▬▬ barriers
  LED board ▣  ║                                      ║
               ║ entry road ↓            exit road ↑  ║
               ║    ┌────┐ ┌────┐                     ║
               ║    │ M4 │ │ M5 │                     ║
               ║    └────┘ └────┘                     ║
               ║   central road, one-way, west → east ║
               ╚══════════════════════════════════════╝
                    ┌────┐ ┌────┐ ┌────┐   ┌─────────┐
                    │ M1 │ │ M2 │ │ M3 │   │ C1 · C2 │
                    │ ** │ │    │ │    │   │car rows │
                    └────┘ └────┘ └────┘   └─────────┘
                    ** the pilot finger
```

**The lot.** Every position is in metres in `platform/backend/scripts/lot_geometry.py`, the single source the seed, the lot plan and the simulation read.
- **Two plazas, set back from the parking area.** The entry plaza holds the motorbike and car entry lanes, the exit plaza the car and motorbike exit lanes. Both classes share one entry road, the central road (6 m, one-way west → east) and one exit road.
- **Five motorbike fingers, M1–M5**, three south of the central road and two north of it, and **the car area** to the south-east: rows C1 and C2 of five bays each, either side of a 6 m aisle.
- Motorbike bays are 1.0 × 2.2 m on a 2.5 m aisle; car bays are 2.5 × 5.0 m. Every bay opens onto an aisle, and every aisle onto the central road. Slot codes run `M1-01` … `M5-10` (west row 01–05, east row 06–10) and `C1-1` … `C2-5`.
- The LED board stands at the entry plaza, facing the approach road.

**One finger = one aisle = 10 bays = one zone = one camera = one sonar node.** This rule is what makes the rest line up: a zone camera covers exactly one finger, and a sonar node of ten sensors sweeps it within the timing budget (doc `04` §4.5). The car area is two zones of five bays, a camera each, sharing one sonar node. The lot has seven zones and seven zone cameras, driven by four zone nodes, and six sonar nodes.

**Why the motorbike fingers are watched from straight overhead.** A 2.5 m aisle leaves no room for an oblique camera: to see 5 m of row each way from the aisle, it would need 130° horizontal. A camera 4.5 m over the aisle centre, looking straight down, sees the whole finger, and no vehicle hides another. The car rows keep an oblique camera, 5.5 m up. Doc `04` §3.5 has the figures.

**Why the gate-to-bay distance matters.** A barrier is ≈ 20 m in a straight line from the nearest bay, and ≈ 25 m driven. That gives several seconds of travel between the entry event and the first slot-state change, the window that lets you *soft-link* a session to a slot without a plate-reading camera at each bay (see §5.3).

**The pilot** builds finger M1 for real, marked `**` above: its ten motorbike bays under one nadir camera and one sonar node of ten sensors, with the motorbike entry and exit lanes. Everything else, cars included, runs in the simulation (doc `05`) and the platform's mock publisher.
````

- [ ] **Step 5: Replace §4.4, the entry diagram**

The engine checks capacity twice: when the capture creates the PENDING session
(`session_engine._create_pending`) and again when the card is read, after the lost/blocked and
duplicate checks (`session_engine._bind_entry`). The diagram follows the engine.

````markdown
### 4.4 Corrected entry activity diagram

```mermaid
flowchart TD
    A[Vehicle approaches its class's entry lane] --> B{Presence sensor triggered<br/>and stable 300 ms?}
    B -- No --> A
    B -- Yes --> C[Capture burst: 5 frames @ 5 fps]
    C --> D[ANPR: detect plate -> rectify -> OCR -> validate format]
    D --> E[Vehicle type + dominant colour<br/>from the same frames]
    E --> F{plate_conf >= 0.80<br/>AND format valid<br/>AND 2 of 5 frames agree?}
    F -- No --> G[Retry burst, max 3 attempts]
    G --> H{Still failed?}
    H -- No --> J
    H -- Yes --> I[plate = UNKNOWN<br/>needs_review = true<br/>store all frames]
    F -- Yes --> J[Create session status=PENDING<br/>class = the lane's class<br/>plate, type, colour, images, ts]
    I --> J
    J --> K{A free bay of<br/>the lane's class?}
    K -- No --> L[Session ABANDONED<br/>no card dispensed<br/>barrier stays closed<br/>alert rejected_full]
    K -- Yes --> M[Driver takes a guest card<br/>or taps a registered tag]
    M --> N[Reader publishes card_uid]
    N --> O{Card blocked or lost?}
    O -- Yes --> P[Reject CARD_BLOCKED<br/>alert operator]
    O -- No --> Q{card_uid already in<br/>an OPEN session?}
    Q -- Yes --> R[Reject DUPLICATE_CARD<br/>alert operator]
    Q -- No --> S{Still a free bay<br/>of the lane's class?}
    S -- No --> T[Reject LOT_FULL<br/>alert rejected_full]
    S -- Yes --> U[Bind card_uid to session<br/>status = OPEN, entry_ts set<br/>store the card kind and the tag's plate]
    U --> V{Registered tag whose plate<br/>does not match the entry plate?}
    V -- Yes --> W[mismatch_flag, needs_review<br/>alert tag_vehicle_mismatch]
    V -- No --> X
    W --> X[Barrier opens<br/>close after pass-through OR 15 s timeout]
    X --> Y[Vehicle drives about 25 m to its bay]
    Y --> Z([handled by the slot-monitoring loop])
    L --> A
```

Timeout guard on the whole PENDING branch: if no card is taken within 60 s, expire the session (`status = ABANDONED`) and release the reserved capacity.

Capacity is checked twice, per vehicle class (FR-1.9): when the capture creates the session, and again when the card is read, because the class may have filled while the driver reached for a card. A class with no active bays counts as full.

A card read with no capture to bind (the plate pipeline is down) still opens a session, with `plate = UNKNOWN` and `needs_review` (FR-1.5). A registered tag on the wrong vehicle is flagged, never refused (FR-2.7): a model's reading must not gate a physical barrier at the entry.
````

- [ ] **Step 6: Replace §4.5, the exit diagram**

````markdown
### 4.5 Exit activity diagram (missing from your version)

```mermaid
flowchart TD
    A[Vehicle at its class's exit lane] --> B{Presence sensor triggered?}
    B -- Yes --> C[Capture burst + ANPR -> plate_out]
    C --> D[Driver returns the guest card<br/>or taps the registered tag]
    D --> E[Reader publishes card_uid]
    E --> F{Open session for this card_uid?}
    F -- No --> G[Reject: unknown / already-closed card<br/>alert operator, barrier stays closed]
    F -- Yes --> H[Load session: plate_in, entry_ts,<br/>the card kind and tag plate stored at entry]
    H --> I[Expected plate = plate_in, or the tag's<br/>plate when no entry plate was read]
    I --> J{Expected plate and plate_out<br/>both read, and plates_match fails?}
    J -- Yes --> K[mismatch_flag = true<br/>alert plate_mismatch with both crops<br/>require manual release]
    J -- No --> L[duration = exit_ts - entry_ts<br/>fee = the class's fee policy]
    K --> M{Operator approves?}
    M -- No --> G
    M -- Yes --> L
    L --> N[status = CLOSED, card status = AVAILABLE]
    N --> O[Barrier opens, display duration + fee]
    O --> P[Availability counter +1 confirmed<br/>by the slot loop, not assumed]
```

The comparison is FR-4.5's. `plates_match` compares normalised plates and tolerates one known OCR confusion. A plate missing on either side is an unknown, never a mismatch: holding the barrier whenever a camera is dirty would strand every driver.

Note the last box: **do not increment the free-slot counter from the exit event.** The counter is derived from slot state only. Deriving it from two places is how these systems drift out of sync by lunchtime.
````

- [ ] **Step 7: Replace §7's table**

Keep the heading and the table's header row. The rows become:

```markdown
| Failure | Detection | Behaviour |
|---|---|---|
| Zone camera offline | MQTT LWT + missed heartbeat | Its slots → `UNKNOWN`; board shows a degraded banner and the *ultrasonic* count instead if that source is healthy |
| Ultrasonic node offline | LWT | Camera remains primary; comparison study marks the window as excluded |
| Broker down | Node reconnect loop with backoff | Nodes buffer up to 500 events locally and replay on reconnect |
| Backend down | Frontend WS reconnect | Board shows last known values **with a visible "as of hh:mm:ss" timestamp**, greys out after 30 s |
| ANPR fails | Confidence + format validation | Session opens with `UNKNOWN` plate, `needs_review`; barrier still opens |
| Guest card not returned | Open session > 24 h | `card_not_returned` alert; the card is auto-blocked |
| Registered tag inside > 24 h | Open session > 24 h | One `card_not_returned` alert per session; the tag stays active, since blocking it would refuse its own vehicle at the next entry |
| Lost card presented at entry | Card status | Refused as a blocked card is (`CARD_BLOCKED`); the card keeps its lost mark |
| Card presented twice | Open-session lookup | Rejected, `DUPLICATE_CARD` event |
| No free bay of the lane's class | Per-class availability, when the capture arrives and again when the card is read | Entry refused: `LOT_FULL` and a `rejected_full` alert. A class with no active bays counts as full |
| Plate mismatch at exit | `plates_match` after normalisation, against the entry plate, or against a registered tag's plate when no entry plate was read | Barrier held, operator sees entry and exit crops side by side. A plate missing on either side never holds the barrier |
| Slot occupied by a non-vehicle (rubbish bin, a pallet) | fill_ratio from vehicle-class masks only | Non-vehicle → no mask → slot stays FREE. Ultrasonic *will* report occupied. **This is a real disagreement case and belongs in the comparison chapter.** |
```

- [ ] **Step 8: Add the revision history**

Append to the end of the file, after §8's last paragraph, with one blank line before:

```markdown
---

## Revision history

| Date | Plan | Sections | Change |
|---|---|---|---|
| 2026-10-04 | 2c-5 (`docs/superpowers/specs/2026-10-04-docs-amendments-2c5-design.md` §4) | §1, §1.1, §1.2, §2, §4.4, §4.5, §7 | Motorbikes moved into scope on 2026-09-09 (`docs/superpowers/specs/2026-09-09-motorbike-lot-design.md` §1), because a Vietnamese university lot is mostly two-wheelers: the lot became 50 motorbike and 10 car bays with four lanes, and the comparison moved to a ten-bay motorbike pilot. The entry and exit diagrams follow the session engine that plans 2b to 2c-4 built: capacity per class, lost cards, registered tags and the exit comparison of FR-4.5. |
```

- [ ] **Step 9: Check the facts, then sweep**

Check these against their sources, and list any disagreement in the report:
- §1, §1.1, §2 (the lot, the plazas, the fingers, the bay sizes, the codes, the distances):
  parent spec §1, §2.1, §2.2; `platform/backend/scripts/lot_geometry.py`.
- §2 (seven zones, four zone nodes, six sonar nodes; the car rows share `sonar-c1`):
  `platform/nodes.yaml`, `lot_geometry.ZONES`.
- §2 (nadir, 130°, 4.5 m and 5.5 m): parent spec §3.1.
- §1.1 (overnight, the card pool): parent spec §5.1, §6, §12; `app/services/fee.py`;
  `session_engine.sweep_cards_not_returned`.
- §4.4: `session_engine._create_pending`, `_bind_entry`, `_find_pending`;
  `session_rules.tag_mismatch_at_entry`.
- §4.5: `session_engine._close_exit`, `finalise`; `session_rules.exit_comparison_plate`,
  `exit_mismatch`; `sp_schemas/plate.py` `plates_match`.
- §7: the same functions, and `sweep_cards_not_returned`.

Then run `SWEEP`. Only hits in `docs/01-system-overview.md` matter for this task: each one must be
about the pilot, in the revision history, or correct as written. Report each kept hit and why.

- [ ] **Step 10: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/docs-amendments-2c5 add docs/01-system-overview.md
git -C D:/SmartParkingLot/.claude/worktrees/docs-amendments-2c5 commit -m "docs: doc 01 describes the 60-bay lot, the pilot finger and the entry and exit the engine runs" -m "Spec 2026-10-04 section 4. Motorbikes in scope with the date and the reason, the site and the finger rule, the entry diagram with per-class capacity, lost cards and the registered-tag check, the exit diagram with the FR-4.5 comparison, the split card-not-returned rows, and a revision history." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 3: Doc 03, vehicle recognition

Spec §5.

**Files:**
- Modify: `docs/03-vehicle-recognition.md` (§2, §2.1, §6.2, one sentence at the end of §7; a
  revision history at the end)

**Interfaces:**
- Consumes: FR-1.5, FR-2.3, FR-2.6, FR-2.7, FR-4.5 and FR-4.9 from Task 1.
- Produces: doc `03` §2.1's rule, which doc `02` FR-3.3 cites.

§1, §3 to §5, §6.1 and §8 are not touched.

- [ ] **Step 1: Replace §2's table, and add the forms table after it**

Keep §2's heading. Replace its table with the one below, then add the paragraph and the forms table
directly after it. Rows other than "Two physical formats" and "Plate grammar" are unchanged.

```markdown
| Property | Detail | Consequence for the pipeline |
|---|---|---|
| Two physical formats | Long 1-line plate and square 2-line plate. A car often has a long plate at the front and a square plate at the rear; a motorbike carries a square 2-line plate, or the one-line form `59-F1 234.56` | The OCR stage **must** handle 2 lines. This is the single biggest reason generic international OCR models underperform here. |
| Plate grammar | Two province digits, then a series of one or two characters whose second may be a letter **or a digit**, then four or five digits. Lengths 7, 8 and 9 are the only legal ones. The five printed forms are below. | The validation regex is `^(\d{2})([A-Z][A-Z0-9]??)(\d{4,5})$`. Store both `plate_text` (display) and `plate_norm` (`51K12345`). |
| Province code | Leading two digits, valid range roughly 11–99 with gaps | A code outside the valid set is strong evidence of an OCR error — use it to trigger a re-read rather than to reject the car. |
| Plate colours | White/black = private; yellow/black = commercial; blue/white = government; red/white = military | The background colour is a **free extra feature** — a cheap HSV classification of the plate crop gives you `plate_class` with near-zero cost, and it is a nice addition to the report. |
| Separator rendering | The dot and dash are printed inconsistently and sometimes omitted | Strip all separators in `plate_norm`; reconstruct them for display from the known format. |
| Physical size | Long plate approx. 470 × 110 mm | Drives the camera/lens choice — see §7. |

Every plate in scope, one-line or two-line, car or motorbike, reduces to one string:

| Printed form | Example | `plate_norm` | Length | Display (`plate_text`) |
|---|---|---|---|---|
| `NN-AA` / `NNN.NN` | `51AB-123.45` | `51AB12345` | 9 | `51AB-123.45` |
| `NN-A` / `NNN.NN` | `51K-123.45` | `51K12345` | 8 | `51K-123.45` |
| `NN-AA` / `NNNN` | `51AB-1234` | `51AB1234` | 8 | `51AB-1234` |
| `NN-A` / `NNNN` | `51K-1234` | `51K1234` | 7 | `51K-1234` |
| one line, series letter + digit | `59-F1 234.56` | `59F123456` | 9 | `59F1-234.56` |

The regex matches the series' second character lazily, so a string that reads both ways is taken as one series letter and five digits.
```

- [ ] **Step 2: Replace §2.1's Stage 1**

Keep §2.1's heading and its first line ("Build a two-stage corrector. …"). Replace everything from
**Stage 1** up to, not including, **Stage 2** with:

````markdown
**Stage 1 — positional confusion mapping, only where every legal reading agrees.** Counting from 0, indexes 0 and 1 are digits and index 2 is a letter on every legal plate. After that it depends on the length:

```
len 7  →  [0,1] digit   [2] letter   [3..6] digit
len 8  →  [0,1] digit   [2] letter   [3] LEAVE   [4..7] digit
len 9  →  [0,1] digit   [2] letter   [3] LEAVE   [4..8] digit
```

Index 3 is a free position. At length 8 it is a digit in `51K12345` and a letter in `51AB1234`, both car plates; at length 9, a digit in `59F123456` and a letter in `59AB23456`, both motorbike plates. Knowing the vehicle class does not help, so index 3 is never rewritten. At the positions every reading agrees on, apply the confusion map *directionally*:

| At a digit position, if OCR said | replace with |
|---|---|
| `O`, `Q`, `D` | `0` |
| `I`, `L` | `1` |
| `Z` | `2` |
| `S` | `5` |
| `G` | `6` |
| `T` | `7` |
| `B` | `8` |

| At a letter position, if OCR said | replace with |
|---|---|
| `0` | `D` |
| `1` | `L` |
| `2` | `Z` |
| `5` | `S` |
| `6` | `G` |
| `7` | `T` |
| `8` | `B` |

**Why the rule is this narrow.** The corrector used to infer the series length from the plate's length, and it mangled valid plates without raising an error, because the corrupted plate still validated:
- `59-F1 234.56` → `59F123456` became `59FL23456`: the series digit was forced to a letter.
- `51AB-1234` → `51AB1234` became `51A81234`: the series letter was forced to a digit.

The narrow rule leaves all five forms of §2 untouched and still fixes genuine confusions at the determined positions: `5IK12345` → `51K12345`, `59F1Z3456` → `59F123456`, `29X1234S6` → `29X123456`.

Comparing two reads of one vehicle is a different question. `plates_match` (FR-4.5) accepts two reads that differ only at index 3, by a known confusion pair such as `B`/`8` or `1`/`L`: they are one plate read twice. That tolerance lives in the comparison and never in the corrector, because a single read cannot tell which side is right.

````

Stage 2 and the "Do not skip Stage 1" paragraph stay as they are.

- [ ] **Step 3: Replace §6.2, the binding protocol**

````markdown
### 6.2 The binding protocol

```
1. gate_node publishes  entry.detected  { gate_id, plate, plate_conf, type, color,
                                          image_refs, ts }
2. backend creates session status=PENDING, class = the lane's class
      - no free bay of the lane's class          → ABANDONED, rejected_full alert
3. gate_node polls the reader for up to 60 s
4. on UID read, gate_node publishes  entry.card  { gate_id, card_uid, ts,
                                                   session_id when the node knows it }
5. backend validates, in this order:
      - card is blocked or lost                  → CARD_BLOCKED
      - card_uid is in an OPEN session           → DUPLICATE_CARD
      - no free bay of the lane's class          → LOT_FULL
      - the PENDING session to bind: the one named, else the newest PENDING
        capture at this gate within 60 s, else a new session with no plate
6. backend sets status=OPEN, entry_ts=now, and stores the card's kind and,
   for a registered tag, the tag's plate
7. registered tag whose plate does not match the entry plate (plates_match)
      → mismatch_flag, needs_review, tag_vehicle_mismatch alert; carry on
8. backend publishes gate cmd { action: "open" }
9. gate_node raises the barrier
```

**Why the session ID travels with the card event, when it can.** Without it, two vehicles arriving 4 s apart at two lanes could have their cards crossed; carrying `session_id` makes the binding explicit rather than inferred from timing. But MQTT has no reply to a publish, so a node often cannot know the id the backend minted. Then the backend binds the newest PENDING capture at that same gate within the 60 s window, or the next-newest if that one was retired a moment before.

**Idempotency.** Every event carries a client-generated `event_id` (UUIDv7). The backend deduplicates on it. This matters because MQTT QoS 1 is *at-least-once* — a redelivered card event must not open a second session.

**Guest cards and registered tags.** A guest card is dispensed at the entry and collected at the exit; it identifies nothing but the session. A registered tag is bound to one vehicle (FR-2.6), as a student card is, and stays with its owner. Tapping it tells the backend which plate to expect, which turns ANPR from identification into verification: at the entry a mismatch is flagged and the barrier still opens (FR-2.7); at the exit a mismatch holds the barrier (FR-4.5). Both kinds use the same readers and the same session table, and the session stores the card's kind and the tag's plate as they were at entry (FR-4.9).
````

- [ ] **Step 4: Point §7 at doc 08**

Append this sentence as its own paragraph at the end of §7, after the "Practical note" paragraph:

```markdown
Doc `08` compares the gate camera options for the lot's four lanes, prices them, and puts the models on one inference node shared by all four lanes. Where the two differ on hardware, doc `08` is the later decision.
```

- [ ] **Step 5: Add the revision history**

Append to the end of the file, after the Sources list, with one blank line before:

```markdown
---

## Revision history

| Date | Plan | Sections | Change |
|---|---|---|---|
| 2026-10-04 | 2c-5 (`docs/superpowers/specs/2026-10-04-docs-amendments-2c5-design.md` §5) | §2, §2.1, §6.2, §7 | Motorbike plates (the series digit of `59-F1 234.56`), the plate grammar and its five forms. The corrector fixes only the positions every legal reading agrees on, after the old rule was found mangling valid car and motorbike plates (`docs/superpowers/specs/2026-09-09-motorbike-lot-design.md` §4.2–§4.4). The binding protocol gains lost cards, capacity per class and the registered-tag check. §7 points at doc `08`. |
```

- [ ] **Step 6: Check the facts, then sweep**

Check these against their sources, and list any disagreement in the report:
- §2 and §2.1: `platform/shared/sp_schemas/sp_schemas/plate.py` (`_PLATE_RE`, `_TO_DIGIT`,
  `_TO_LETTER`, `_FIRST_DIGIT_INDEX`, `correct_positional`, `format_plate`, `plates_match`); parent
  spec §4.2–§4.4. Every example in the two tables and the worked examples must give the stated
  result. Check them with the venv:
  ```bash
  D:/SmartParkingLot/platform/.venv/Scripts/python.exe -c "from sp_schemas.plate import correct_positional, format_plate, normalise_plate; print([(p, normalise_plate(p), correct_positional(normalise_plate(p)), format_plate(normalise_plate(p))) for p in ['51AB-123.45', '51K-123.45', '51AB-1234', '51K-1234', '59-F1 234.56']]); print([correct_positional(p) for p in ['5IK12345', '59F1Z3456', '29X1234S6']])"
  ```
  Expected: each form's `plate_norm` and display as in the forms table, unchanged by
  `correct_positional`; then `['51K12345', '59F123456', '29X123456']`.
- §6.2: `session_engine._create_pending`, `_bind_entry`, `_find_pending` (its docstring);
  `sp_schemas/mqtt.py` `CardEvent` (`session_id` optional); `session_rules.tag_mismatch_at_entry`.
- §7's sentence: doc `08` §7 and §8.

Then run `SWEEP`. Only hits in `docs/03-vehicle-recognition.md` matter here. Report each kept hit.

- [ ] **Step 7: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/docs-amendments-2c5 add docs/03-vehicle-recognition.md
git -C D:/SmartParkingLot/.claude/worktrees/docs-amendments-2c5 commit -m "docs: doc 03 gives the plate grammar, the narrow corrector rule and the binding protocol the engine runs" -m "Spec 2026-10-04 section 5. Motorbike plates and the five printed forms, the rule that leaves index 3 alone with the two plates the old rule mangled, lost cards, per-class capacity and the registered-tag check at entry, guest cards against registered tags, a pointer to doc 08, and a revision history." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 4: Doc 04, slot monitoring

Spec §6.

**Files:**
- Modify: `docs/04-slot-monitoring.md` (§1, §3.1's class set, §3.2, §3.5, §3.6, §4.3, §4.4, §4.5,
  §6.4; a revision history at the end)

**Interfaces:**
- Consumes: FR-5.1, FR-6.1 and FR-6.8 from Task 1.
- Produces: §3.5, §4.3, §4.4 and §4.5 as doc `07` (Task 6) and doc `01` (Task 2) cite them.

§2, §3.3, §3.4, §4.1, §4.2, §4.6, §4.7, §5, §6.1 to §6.3 and the Sources are not touched.

**Where the motorbike margins come from.** Parent spec §3.2's table is reproduced exactly by
`margin = 0.65 m − D/2`, with `D = 2 · d · tan(θ/2)` and `d = 2.40 m − object height`: the
neighbouring motorbike's nearest part stands 0.15 m inside its own 1.0 m bay. For example, a
handlebar at 30°: `d = 1.30`, `D/2 = 1.30 × tan 15° = 0.348`, margin `0.65 − 0.348 = +0.30`. The
"pushed hard against the boundary" worst case is `0.50 − D/2`: a low scooter at 30° gives
`0.50 − 1.85 × tan 15° = 0.004 ≈ 0.00`. The reviewer re-derives every cell this way.

- [ ] **Step 1: Change §1's "Unit of deployment" row**

Only that row changes:

```markdown
| Unit of deployment | 1 camera per finger of 10 bays: nadir over a motorbike aisle, oblique over a car row | 1 sensor per bay |
```

- [ ] **Step 2: Change §3.1's class set**

In §3.1's code block, the first line becomes:

```
frame  →  YOLO11n-seg (COCO, the zone's class set)  →  N instance masks
```

and directly after the code block, before **Thresholds**, add:

```markdown
**The class set follows the zone's vehicle class** (`zones.accepts`): a motorbike finger counts `motorcycle` masks, a car row counts `car`, `bus` and `truck` masks (§3.6).
```

- [ ] **Step 3: Restate §3.2's finding as the pilot's**

Replace the paragraph that starts "**What this means for your 10-slot pilot.**" and the quote under
it with:

```markdown
**What this means for the pilot finger's 10 bays.** Your latency ceiling is 10 s and your target is 5 s, with a 3 s tick. A nano model on a **Raspberry Pi 4 CPU** already fits (~1 s inference). A Raspberry Pi 5 is roughly 2–3× faster again. So:

> **You do not need an AI accelerator for the pilot's 10 bays**, nor for any zone node of the lot, each of which runs one or two cameras. Buy one only if a node runs more than ~4 zone cameras or the tick drops below 1 s.
```

The rest of §3.2 stays.

- [ ] **Step 4: Replace §3.5**

```markdown
### 3.5 Camera placement rules

**Motorbike fingers are watched from straight overhead.** A motorbike aisle is 2.5 m wide, so a camera in it stands 2.35 m from the centreline of either row. To see 5 m of row each way from there it would need **130° horizontal**, and no lens at this price does that: oblique placement is arithmetically impossible in a motorbike aisle. A camera **4.5 m over the aisle centre, looking straight down (nadir)**, sees the whole finger:

| | Motorbike finger | Car row |
|---|---|---|
| Pose | nadir, over the aisle centre | oblique, across the aisle |
| Height | 4.5 m | 5.5 m |
| Footprint | 9.2 × 5.2 m, over a 6.9 × 5.0 m finger | — |
| Bay short side in the image, at 1280×720 | **139 px** | **138 px** |
| Elevation | 90° (nadir) | **25.0°** |
| Bays off the frame | 0 | 0 |

Both clear the ≥ 80 px floor below and its ≥ 120 px preference at 1280×720. Nadir also removes vehicle-on-vehicle occlusion entirely, and it costs nothing here: a zone camera only measures occupancy, and the vehicle is classified at the gate camera, where the view is oblique and the plate is legible.

**Rules for an oblique camera (the car rows), and the pixel floor for both:**

| Rule | Value | Why |
|---|---|---|
| Elevation angle to the farthest monitored bay | ≥ 20°, prefer ≥ 25° | Below this, cars occlude each other and the polygon degenerates |
| Bay short side in the image | ≥ 80 px, prefer ≥ 120 px | Below this the mask is too coarse for a meaningful area ratio. Nadir cameras must meet it too |
| Height | 4–6 m | The lot's car cameras stand at 5.5 m and see their row at 25° |
| Lens | Wide (2.8–4 mm on 1/2.8") | The nadir footprint of 9.2 × 5.2 m from 4.5 m needs about 91° × 60° (`2 · atan(4.6 / 4.5)`, `2 · atan(2.6 / 4.5)`) |
| Direction | Not facing the low sun; prefer looking north (or south) | |
| Night | IR illuminator + IR-cut removal | |
| Weatherproofing | IP66 housing if outdoors | |

If one position cannot give ≥ 20° to every bay of a row, **use two cameras.** Two cheap cameras beat one badly-placed one, and the marginal cost is small compared with the accuracy you lose to obliquity.
```

- [ ] **Step 5: Change §3.6's motorbike row**

Only the "Motorbike parked in a car slot" row changes:

```markdown
| Motorbike parked in a car bay | The class set follows the zone's class (§3.1), so a motorbike in a car bay produces no mask there: the camera sees the bay FREE while the ultrasonic sensor reports it occupied. Recommendation: log it as `slot_misuse` — that is a feature, not a bug — and keep the disagreement for the comparison chapter |
```

- [ ] **Step 6: Change §4.3's JSN-SR04T row**

Only that row changes:

```markdown
| **JSN-SR04T (v2/v3)** | 25–450 cm | **< 50°** | Waterproof probe, 40 kHz, 5 V. **Note the 25 cm blind zone** and the much wider beam. **Excluded from motorbike bays:** for cross-talk assume the wide figure (§4.2), 60°, and at 60° its cone reaches a motorbike in the neighbouring bay at every object height (§4.4). On a car bay, use it only if the install is exposed to rain. |
```

- [ ] **Step 7: Replace §4.4's Option 1**

Replace from `#### Option 1: OVERHEAD (recommended)` up to, not including,
`#### Option 2: FRONT-FACING (cheap outdoor fallback)` with:

````markdown
#### Option 1: OVERHEAD (recommended)

Sensor on the ceiling / gantry, pointing straight down at the slot.

```
            sensor at H = 2.4 m
                  │
                  │  cone
                 /│\
                / │ \
               /  │  \
              /   ▼   \
        ┌────────────────────┐  car roof at 1.45 m  → measured d = 0.95 m
        │      🚗            │
   ─────┴────────────────────┴─────  floor          → measured d = 2.40 m
        |◀── slot width 2.5 m ──▶|
```

**What decides bleed is the cone's diameter at the height of the object, not at the floor.** The sensor sees a neighbouring vehicle only if its cone is wider than the gap at the height where that vehicle is.

**On a car bay the floor is the worst case**, because a car fills its bay from the floor up and the cone is widest there. Footprint at H = 2.4 m:

| Assumed beam | D = 2 · 2.4 · tan(θ/2) |
|---|---|
| 15° (conservative detection) | **0.63 m** |
| 20° (effective mid-range) | 0.85 m |
| 40° (worst case, large flat target) | **1.75 m** |

A standard car bay is 2.5 m wide. Even the worst-case 1.75 m footprint stays **inside** the bay with 0.37 m clearance on each side. → **No cross-talk into the neighbouring bay.**

**A motorbike bay is 1.0 m wide**, narrower than the cone at the floor (1.29 m at 30°). But a motorbike's parts stand well above the floor: a handlebar is 1.10 m up, only 1.30 m from the sensor, where the cone at 30° is `2 × 1.30 × tan 15° = 0.70 m` across. The margin between the cone's edge and a motorbike parked normally in the next bay (its nearest part 0.15 m inside its own bay, so `margin = 0.65 m − D/2`):

| Beam | Handlebar 1.10 m | Saddle 0.78 m | Low scooter 0.55 m |
|---|---|---|---|
| 20° | +0.42 m clear | +0.36 m | +0.32 m |
| **30° (HC-SR04)** | **+0.30 m** | **+0.22 m** | **+0.15 m** |
| 40° | +0.18 m | +0.06 m | **−0.02 m bleed** |
| 60° (JSN-SR04T) | −0.10 m | −0.29 m | −0.42 m |

At these distances (1.3–1.85 m from the sensor) the bench-measured HC-SR04 cone is about 20° (§4.2), so 30° is the design figure with margin, and at 40°, the large-flat-target case, only a low scooter bleeds, by 2 cm. The worst case, a low scooter pushed hard against the shared boundary, leaves 30° at exactly 0.00 m. So:
- **HC-SR04 is usable per bay on motorbikes.** Round-robin firing (§4.5) already guarantees no two sensors fire together, so this is beam geometry only.
- **JSN-SR04T is excluded from motorbike bays** (§4.3).

**Decision threshold:** `occupied if measured_distance < H − 0.50 m` (i.e. < 1.90 m), for both classes.
Car margins: sedan roof 1.45 m → reads 0.95 m; SUV roof 1.75 m → reads 0.65 m; bonnet 1.10 m → reads 1.30 m. Motorbike margins: handlebar → reads 1.30 m; saddle → 1.62 m; rear rack → 1.55 m. Every case is at least 0.28 m clear of the threshold, so a two-wheeler needs no other threshold. Overhead is the right answer for both.

> **Answer to your question: 1 sensor per bay, mounted overhead, is sufficient.** On a car bay, place it over the middle of the bay, ~2.0–2.5 m back from the front line, above the bonnet/windscreen/roof region of a typical car regardless of how far forward it parks. On a motorbike bay, place it **1.0 m behind the front line**, over the saddle and handlebar; the car rule would land behind the bike on a 2.2 m bay.

**Requirement:** you need something to mount on at ~2.4 m. A covered car park has this. An open lot does not — you need a gantry or a pole-and-cross-arm per row. **This mounting requirement is the single biggest practical disadvantage of the ultrasonic solution and belongs prominently in your comparison chapter**, because the camera needs one pole per finger of ten bays while the ultrasonic needs a structure over every bay.

````

- [ ] **Step 8: Replace §4.4's closing summary**

Replace from `**Summary of sensors per slot:**` to the end of §4.4 (the "Budget **12** sensors"
paragraph included) with:

```markdown
**Summary of sensors per bay:**

| Geometry | Sensors per bay | Pilot (10 bays) | Lot (60 bays) | Recommended? |
|---|---|---|---|---|
| Overhead | 1 | 10 | 60 | ✅ **Yes** |
| Front-facing | 1 | 10 | 60 | ⚠️ Only if no overhead structure |
| Side-facing | 2 | 20 | 120 | ❌ No |

For the pilot, budget **12** sensors (10 + 2 spares). Optionally add 2 × VL53L1X on two bays to produce a third sensing row in the comparison table — that costs ~10 USD and buys you a whole extra paragraph of analysis. Doc `07` §2 has the lot's quantities.
```

- [ ] **Step 9: Replace §4.5 up to the publish paragraph**

Keep §4.5's heading, the speed-of-sound bullets and the "Publish **both** …" paragraph at its end.
Replace everything between them (from "→ **Allocate 60 ms per sensor**" up to, not including,
"Publish **both**") with:

````markdown
→ **Allocate 60 ms per reading**, fired strictly round-robin (never in parallel), so a stale echo from sensor *k* cannot be received by sensor *k+1*.

```
one reading from each of 10 sensors = 10 × 60 ms = 600 ms
```

Use that headroom for filtering rather than for speed:

```
per sensor, per sweep:
    take 5 readings, 60 ms apart (5 × 60 ms = 300 ms)
    d = median(readings)                     ← kills single-ping dropouts
    reject if d outside [0.05, 4.00] m       ← physical sanity
    candidate = OCCUPIED if d < H - 0.50 else FREE
    state changes only after 2 of the last 3 sweeps agree
```

A node of 10 sensors therefore sweeps in 10 × 300 ms = **3.0 s**, and 2-of-3 confirmation needs three sweeps, 9 s, well inside the 30 s the definition of done allows (FR-6.8). That is what sets the number of sensors per node:

| Layout | Sweep | 2-of-3 confirm | Within 30 s? |
|---|---|---|---|
| 60 sensors, 1 node | 18.0 s | 54 s | **No** |
| 30 × 2 nodes | 9.0 s | 27 s | Yes, with no margin |
| **10 × 6 nodes** | **3.0 s** | **9 s** | **Yes** |

The lot therefore has six sonar nodes of ten sensors, one per motorbike finger and one for the two car rows. The pilot has one.

````

- [ ] **Step 10: Restate §6.4's two "@ 10 slots" rows as the pilot's**

In §6.4's table, change only the first-column labels of two rows:
- `CapEx @ 10 slots` → `CapEx @ the pilot's 10 bays`
- `Install labour @ 10 slots` → `Install labour @ the pilot's 10 bays`

Their values and every other row stay.

- [ ] **Step 11: Add the revision history**

Append to the end of the file, after the Sources list, with one blank line before:

```markdown
---

## Revision history

| Date | Plan | Sections | Change |
|---|---|---|---|
| 2026-10-04 | 2c-5 (`docs/superpowers/specs/2026-10-04-docs-amendments-2c5-design.md` §6) | §1, §3.1, §3.2, §3.5, §3.6, §4.3, §4.4, §4.5, §6.4 | The 60-bay lot (`docs/superpowers/specs/2026-09-09-motorbike-lot-design.md` §3): motorbike fingers watched from straight overhead, since an oblique camera in a 2.5 m aisle would need 130°; mask classes that follow the zone's class; the ultrasonic cone judged at the object's height, which keeps the HC-SR04 per bay on motorbikes and excludes the JSN-SR04T there; the sweep timing that puts ten sensors on a node; the 10-slot figures restated as the pilot finger's. |
```

- [ ] **Step 12: Check the facts, then sweep**

Check these against their sources, and list any disagreement in the report:
- §3.5, §3.2: parent spec §3.1; `platform/nodes.yaml` (cameras per zone node: `zones:` lists).
- §3.1, §3.6: parent spec §3.1 ("zone cameras only measure occupancy"); `zones.accepts`
  (spec 2026-10-01 §6).
- §4.3, §4.4: parent spec §3.2; re-derive every margin with the formula above.
- §4.5: parent spec §3.3; `platform/nodes.yaml` (six sonar nodes); `lot_geometry._car_row` (both
  car rows on `sonar-c1`).

Then run `SWEEP`. Only hits in `docs/04-slot-monitoring.md` matter here. Report each kept hit.

- [ ] **Step 13: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/docs-amendments-2c5 add docs/04-slot-monitoring.md
git -C D:/SmartParkingLot/.claude/worktrees/docs-amendments-2c5 commit -m "docs: doc 04 places nadir cameras over motorbike fingers and judges the sonar cone at object height" -m "Spec 2026-10-04 section 6. One camera per finger, the class set by zone, the 130-degree result and the footprint table, the JSN-SR04T excluded from motorbike bays, the margin table and the 1.0 m mounting point, the 3.0 s sweep and six nodes, the pilot's figures, and a revision history." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 5: Doc 06, the build guide

Spec §7.

**Files:**
- Modify: `docs/06-iot-platform-claude-code-guide.md` (§4.1, §4.3, §5, §5.1, §6.1, §7.1, §7.3,
  §7.5, §7.6, a new §7.10, §8.1 and §8.2's notes, §9 Phase 1; a revision history at the end)

**Interfaces:**
- Consumes: FR-4.8, FR-4.9, FR-7.6, FR-7.11, FR-8.5, FR-8.6, FR-9.7 and NFR-7 from Task 1.
- Produces: nothing later tasks read.

§1 to §3, §4.2, §5.2, §6's service table, §7.2, §7.4, §7.7 to §7.9, §8.3 and §10 to §12 are not
touched.

- [ ] **Step 1: Replace §4.1's code block**

Keep §4.1's heading. Replace its `sql` code block with:

````markdown
```sql
users(id, username UNIQUE, password_hash, role, is_active, created_at)

nodes(id TEXT PK, kind, label, fw_version, ip, last_seen, online BOOL,
      retired_at NULL, config JSONB, created_at)
-- kind ∈ ('gate','zone','sonar','board')
-- retired_at: set when an admin retires the node; a retired node stays
--   retired whatever it publishes
-- config on a gate: accepts (the vehicle class its lane admits) and
--   map_xy (its barrier on the lot plan)

zones(id, name, camera_url, calibration_frame_ref, node_id FK,
      accepts, map_label NULL, created_at)
-- accepts ∈ ('car','motorbike'): the zone's vehicle class, required on
--   create, locked while the zone has active slots
-- map_label: the finger or row name on the lot plan ('M1', 'C2')

slots(id, zone_id FK, code UNIQUE, polygon JSONB, accepts,
      map_polygon JSONB NULL, sonar_node_id FK NULL, sonar_index INT NULL,
      primary_source TEXT DEFAULT 'camera', is_active BOOL, created_at)
-- polygon = [[x,y],…] in NORMALISED image coords (0..1), for fill_ratio
-- map_polygon = [[x,z],…] in lot-plan METRES, for the lot plan; a
--   different space from polygon, never interchangeable
-- accepts: its zone's class
-- primary_source ∈ ('camera','ultrasonic')

lot_features(id, kind, label, polygon JSONB)
-- kind ∈ ('plaza','road','aisle','lane'); polygon in lot-plan metres; a
--   lane's points are an open path in driving order. Every seed run
--   rewrites the table from scripts/lot_geometry.py

slot_state(slot_id PK FK, state, fill_ratio, distance_mm, source,
           confidence, updated_at,
           camera_state, camera_fill_ratio, camera_updated_at,
           ultrasonic_state, ultrasonic_distance_mm, ultrasonic_updated_at)
-- current state only, one row per slot; derived, never the source of truth
-- the per-source columns keep each source's latest reading

cards(uid TEXT PK, label, status, kind, vehicle_id FK NULL, issued_at,
      blocked_reason)
-- status ∈ ('available','in_use','blocked','lost')
-- kind ∈ ('guest','registered'); a registered tag names its vehicle, and
--   a vehicle has at most one registered tag

vehicles(id, plate_norm UNIQUE, plate_text, vehicle_type, vehicle_class,
         color_name, color_hex, owner_name, owner_ref, first_seen,
         last_seen, visit_count, inconsistent BOOL)

sessions(id, card_uid FK NULL, vehicle_id FK NULL, slot_id FK NULL,
         link_confidence,
         plate_in, plate_in_conf, plate_in_original, plate_out, plate_out_conf,
         vehicle_class, vehicle_type, color_name, color_hex,
         card_kind, tag_plate, tag_mismatch BOOL,
         entry_gate, exit_gate, entry_ts, exit_ts, duration_s, fee,
         status, needs_review BOOL, mismatch_flag BOOL, sim BOOL,
         image_in_ref, image_out_ref, plate_crop_in_ref, plate_crop_out_ref,
         created_at)
-- status ∈ ('pending','open','closed','abandoned','force_closed')
-- vehicle_class: the entry lane's class
-- card_kind, tag_plate, tag_mismatch: the card as it was at entry; never
--   re-read from the card later

fee_policy(id, name, vehicle_class, mode, is_active, currency DEFAULT 'VND',
           flat_fee, night_flat_fee, night_from, night_basis, curfew_at,
           overtime_block_minutes, overtime_block_fee, overnight_fee,
           free_minutes, first_block_minutes, first_block_fee,
           additional_block_minutes, additional_block_fee, daily_cap)
-- one active policy per vehicle_class; mode ∈ ('flat','block')
-- flat: a per-visit fee, a night rate, curfew overtime and an overnight flat fee
-- block: the original per-hour columns, retained

gate_status(gate_id PK, barrier, online BOOL, last_action, last_reason,
            updated_at)
-- the latest retained barrier status per gate, for the dashboard's gate strip

audit_log(id, ts, user_id FK, action, entity, entity_id, detail JSONB, ip)

alerts(id, ts, severity, kind, entity, entity_id, message,
       acknowledged_by FK NULL, acknowledged_at)
```
````

- [ ] **Step 2: Replace §4.3's paragraph**

```markdown
The lot's 60 bays × 2 sources × 1 event / 3 s = 3 456 000 rows/day worst case if every tick is emitted (60 × 2 × 28 800 ticks). **Only emit on state change plus a 60 s keep-alive**, which cuts this to tens of thousands: the simulated lot stored 30 727 `slot_events` rows in the day up to 2026-10-04 05:20 UTC (10 031 camera, 20 696 ultrasonic). At about 300 bytes a row with its indexes (533 MB for 1 862 605 rows), one year's retention is about 3.4 GB (NFR-7). Emitting every tick is the single easiest way to make this database unmanageable — do not do it.
```

- [ ] **Step 3: Replace §5's topic tree and the paragraph under it**

Keep §5's heading. Replace its code block and the LWT paragraph after it with:

````markdown
```
spl/v1/gate/{gate_id}/event          edge→srv  QoS1        entry/exit detections
spl/v1/gate/{gate_id}/card           edge→srv  QoS1        RFID UID read
spl/v1/gate/{gate_id}/cmd            srv→edge  QoS1        open/close/hold
spl/v1/gate/{gate_id}/status         edge→srv  QoS1 RET    barrier + LWT
spl/v1/zone/{zone_id}/slots          edge→srv  QoS1        batch slot states
spl/v1/zone/{zone_id}/config         srv→edge  QoS1 RET    polygons + thresholds, hot reload
spl/v1/slot/{slot_code}/state        srv→all   QoS1 RET    canonical slot state
spl/v1/sensor/{node_id}/readings     edge→srv  QoS0        raw distances
spl/v1/node/{node_id}/health         edge→srv  QoS1 RET    heartbeat, LWT payload
spl/v1/node/{node_id}/cmd            srv→edge  QoS1        restart / reload_config / identify
spl/v1/board/{board_id}/display      srv→edge  QoS1 RET    what the board shows
```

`{zone_id}` is the zone's integer id; `{slot_code}` is a slot code such as `M1-01`.

Every node registers an **LWT** on `spl/v1/node/{node_id}/health` with `{"online": false}`, and publishes its heartbeat there, retained, every 5 s. The health service:
- marks a node offline once its heartbeat has been silent for `NODE_OFFLINE_AFTER_S` (18 s), and flips its slots to `UNKNOWN`, inside the 30 s of FR-5.7;
- applies an LWT at once. An LWT carries no `ts`, so it is never compared with `last_seen` and never moves it;
- never lets a heartbeat the broker **replays** from its retained copy (the MQTT retain flag is set) bring a node online, since it proves only that the node was alive once. A replayed LWT is still applied;
- leaves a retired node retired, whatever it publishes.

A heartbeat's `ts` is UTC with an offset, from a synchronised clock; a `ts` without an offset is read as UTC. `last_seen` is that node-clock time, so a node whose clock runs more than `NODE_OFFLINE_AFTER_S` behind is swept offline while it is alive.
````

- [ ] **Step 4: Replace §5.1's payload examples**

Keep §5.1's heading. Replace its `jsonc` code block with:

````markdown
```jsonc
// spl/v1/gate/gate-moto-in/event
{
  "event_id": "0192f0c1-...", "schema_version": 1,
  "node_id": "gate-moto-in", "ts": "2026-09-07T08:14:22.310Z", "sim": false,
  "direction": "entry",
  "plate_text": "59F1-234.56", "plate_norm": "59F123456", "plate_conf": 0.94,
  "plate_line_type": "single",           // "single" | "double"
  "plate_bg_class": "white",
  "vehicle_type": "scooter", "vehicle_class": "motorbike", "type_conf": 0.88,
  "color_name": "silver", "color_hex": "#B7BCC0", "color_conf": 0.81,
  "image_ref": "s3://spl/2026/09/07/gate-moto-in/0192f0c1.jpg",
  "plate_crop_ref": "s3://spl/2026/09/07/gate-moto-in/0192f0c1_plate.jpg",
  "needs_review": false
}

// spl/v1/gate/gate-moto-in/card
{ "event_id":"…", "node_id":"gate-moto-in", "ts":"…", "sim":false,
  "card_uid": "04A2B7C1", "direction": "entry",
  "session_id": null }   // set only when the node knows the PENDING session's id

// spl/v1/gate/gate-moto-in/cmd   (server → edge)
{ "event_id":"…", "ts":"…", "action":"open",
  "reason":"session_opened", "auto_close_s":15, "session_id":4821 }

// spl/v1/zone/1/slots   (zone 1 is finger M1)
{ "event_id":"…", "node_id":"zone-m-1", "ts":"…", "sim":false,
  "source":"camera", "inference_ms": 1180,
  "slots":[ {"slot_id":"M1-01","state":"occupied","fill_ratio":0.72,"confidence":0.91},
            {"slot_id":"M1-02","state":"free","fill_ratio":0.04,"confidence":0.95} ] }

// spl/v1/sensor/sonar-m1/readings
{ "event_id":"…", "node_id":"sonar-m1", "ts":"…", "sim":false,
  "readings":[ {"slot_id":"M1-01","sensor_index":0,"distance_mm":1302,"raw_state":"occupied"},
               {"slot_id":"M1-02","sensor_index":1,"distance_mm":2398,"raw_state":"free"} ] }

// spl/v1/node/zone-m-1/health   (retained; LWT sets online:false)
{ "node_id":"zone-m-1","ts":"…","online":true,"fw_version":"1.2.0",
  "cpu_pct":41.2,"mem_pct":58.0,"temp_c":56.1,"rssi":-58,"uptime_s":83421 }
```
````

- [ ] **Step 5: Extend §6.1's routes**

Replace the **Public** code block with:

````markdown
```
GET  /api/public/availability
     → { total, free, occupied, unknown,
         zones:[{id,name,label,accepts,total,free,occupied,unknown}],
         classes:[{vehicle_class,total,free,occupied,unknown}],
         slots:[{code,state}],                 // NO plate, NO session
         updated_at, stale:false }
GET  /api/public/lot-plan                      // static geometry for the board
     → { bounds, zones:[{id,label,accepts}],
         slots:[{code,zone_id,accepts,map_polygon}],
         gates:[{label,direction,accepts,map_xy}],
         features:[{kind,label,polygon}] }     // NO state, NO node id
WS   /ws/public/availability                   // the availability payload on change
```
````

In the **Admin** code block, change these lines in place:
- `GET    /api/v1/zones | POST | PATCH` → `GET    /api/v1/zones | POST | PATCH  # accepts: the zone's class`
- `GET    /api/v1/slots | POST | PATCH   # includes polygon + primary_source` →
  `GET    /api/v1/slots | POST | PATCH | DELETE   # polygon, map_polygon, primary_source`
- `GET    /api/v1/nodes | POST /api/v1/nodes/{id}/restart` →
  `GET    /api/v1/nodes | POST /api/v1/nodes/{id}/restart | retire | restore`

and insert these lines after the `/api/v1/cards` line:

```
PUT    /api/v1/cards/{uid}/registration   # bind a registered tag to a vehicle
DELETE /api/v1/cards/{uid}/registration   # make it a guest card again
GET    /api/v1/lot-map                    # the lot plan with state and both sources
GET    /api/v1/settings/fee_policy | POST | PATCH /{id}   # one active policy per class
GET    /api/v1/settings/fee_quote | POST  # what a stay would cost, for the editor
```

Then compare the whole Admin block with the paths in
`platform/frontend/src/types/api.d.ts` (generated from the backend's OpenAPI). Every route the
block names must exist there with that method. The block may leave routes out, but name every route
you find in `api.d.ts` and not in the block in the report.

- [ ] **Step 6: Replace §7.1's "Lot map" bullet**

Only that bullet changes:

```markdown
- **Lot plan:** the whole lot drawn in metres from each slot's `map_polygon`, with the plazas, the roads, the one-way lane and the gates (`GET /api/v1/lot-map`). Green = free, red = occupied, grey hatched = unknown. Click a slot → side sheet with its state history, both sources side by side, and the linked session.
```

- [ ] **Step 7: Replace §7.3's paragraph**

```markdown
Only `needs_review` or `mismatch_flag` sessions. Large plate crop, an editable text field pre-filled with the OCR guess, keyboard-first (`Enter` = confirm, `↓` = next). A session whose registered tag belongs to another plate shows a "tag on another vehicle" badge; it reads the stored verdict (`sessions.tag_mismatch`), and correcting `plate_in` recomputes it. Every correction writes to `audit_log` and **keeps the original OCR value** so you can measure how often the model was wrong.
```

- [ ] **Step 8: Extend §7.5**

Keep §7.5's bullets. Add these two bullets after "Overlay the current fill_ratio …":

```markdown
- **Zone card.** Sets the zone's vehicle class, which its slots take; while the zone has active slots the select is locked and says why. A new zone is created with a name and a class.
- **Plan position.** Places the selected slot on the lot plan as a `map_polygon` in metres, inside the box of its finger or row, or clears it.
```

- [ ] **Step 9: Replace §7.6's paragraph**

```markdown
Node table: id, kind, state, last seen, firmware, IP, RSSI, CPU/mem/temp sparklines, restart button. A node is in one of four states: **online**, **offline**, **not seen yet** (it has never sent a heartbeat, and is not counted as offline) and **retired**. Offline nodes are at the top; retired nodes are hidden behind a "Show retired" toggle. Admins can retire a node no zone or active slot uses, and restore it; the health history is kept either way.
```

- [ ] **Step 10: Add §7.10, after §7.9**

```markdown
### 7.10 `/admin/cards`
Card inventory: UID, kind, status, the vehicle a registered tag belongs to. Operators block a card or mark it lost (FR-2.3), and register a tag to a vehicle by plate or unregister it (FR-2.6). A change that would disturb a session in progress is refused (409), and the page shows the API's reason.
```

- [ ] **Step 11: Fold §8's dated notes into the revision history**

Remove the notes; the facts they record move to the revision history (Step 13):
- §8.1: delete the italic paragraph that starts "*Amended 2026-09-17 for the 60-bay lot" (four
  lines), and the blank line after it.
- §8.1's bullet **Per-zone breakdown (FR-9.3).** becomes **Per-zone breakdown.** (FR-9.3 now asks
  for the class counts beside the plan; the per-zone labels are an extra).
- §8.1's bullet **The plan is read-only.**: delete ` (plan 2c-2)` after "33 px at 1080×1920".
- §8.2's "Readable from 15 m" row: `(FR-9.2, amended 2026-09-17)` becomes `(FR-9.2)`.
- §8.2's "Contrast ≥ 7:1" row: delete the last sentence, from ` Amended 2026-09-19 (plan 2c-2):`
  to the end of the cell.
- §8.2's "Bilingual" row: delete ` (plan 2c-2)` at the end of the cell.

Nothing else in §8 changes.

- [ ] **Step 12: Restate §9 Phase 1's mock**

In Phase 1's "Build:" line, `` `sim/mock_publisher.py` (10 slots, `` becomes
`` `sim/mock_publisher.py` (the 60-bay lot of `lot_geometry.py` and `nodes.yaml`, ``. The rest of the
line and the DoD list stay.

- [ ] **Step 13: Add the revision history**

Append to the end of the file, after §12's code block, with one blank line before:

```markdown
---

## Revision history

| Date | Plan | Sections | Change |
|---|---|---|---|
| 2026-09-17 | 2a (`docs/superpowers/specs/2026-09-15-lot-map-2a-design.md` §4.3, §12) | §8.1, §8.2 | The board became layout A for the 60-bay lot: one counter per vehicle class beside the lot plan, each count ≥ 320 px (FR-9.2). It replaced a single count over zone bars and a slot strip, which suited two zones of five slots but not two vehicle classes on a 60-bay plan. |
| 2026-09-19 | 2c-2 (`docs/superpowers/specs/2026-09-19-lot-plan-redesign-2c2-design.md` §4, §8) | §8.1, §8.2 | The plan's labels on the board drawn at 2.4× their `/admin` size; bilingual gate captions with a class pictogram; the FULL red and the stale grey changed for contrast, since `#EF4444` gave only 3.8:1 and `#94A3B8` only 6.8:1 on a panel. |
| 2026-10-04 | 2c-5 (`docs/superpowers/specs/2026-10-04-docs-amendments-2c5-design.md` §7) | §4.1, §4.3, §5, §5.1, §6.1, §7.1, §7.3, §7.5, §7.6, §7.10, §8, §9 | The data model, topics, routes and pages that plans 1 to 2c-4 added: vehicle classes, registered tags, per-class fee policies, the lot plan, the session's card facts and the node lifecycle. The health rules for retained heartbeats and LWTs. The volume check measured on the simulated lot. §8's dated notes moved to this table. |
```

- [ ] **Step 14: Check the facts, then sweep**

Check these against their sources, and list any disagreement in the report:
- §4.1: `platform/backend/app/models/core.py` (every table and column named), `sp_schemas/enums.py`
  (`NodeKind`, `CardStatus`, `CardKind`, `FeeMode`, `LotFeatureKind`); migration `0004`
  (`uq_cards_registered_vehicle`); spec 2026-10-01 §6 (the class lock).
- §4.3: the measurement in Global Constraints; `platform/sim/mock_publisher.py` `KEEPALIVE_S`.
- §5: the topic comments in `sp_schemas/mqtt.py`; `app/services/config_push.py` (QoS and retain
  of `config` and `cmd`); `app/services/health.py` (`record_health`, `_apply_replayed`,
  `_aware`); `app/config.py` `node_offline_after_s`.
- §5.1: `sp_schemas/mqtt.py` (`GateEvent`, `CardEvent`, `GateCommand`, `ZoneSlots`,
  `SensorReadings`, `NodeHealth`); `lot_geometry.ZONES` (zone 1 is M1 on `zone-m-1` and
  `sonar-m1`); `sp_schemas.plate.format_plate("59F123456")` is `59F1-234.56`.
- §6.1: `platform/frontend/src/types/api.d.ts`; `sp_schemas/api.py` (`PublicAvailability`,
  `AvailabilityZone`, `AvailabilityClass`, `LotPlan`, `LotPlanSlot`, `LotPlanGate`, `LotFeature`);
  `app/ws/board.py`.
- §7: `platform/frontend/src/app/admin/page.tsx`, `review/page.tsx`, `zones/page.tsx`,
  `devices/page.tsx`, `cards/page.tsx`; `src/lib/node-status.ts`; `app/api/v1/cards.py` (the
  routes' roles).
- §8's history rows: the two specs they cite.

Then run `SWEEP`. Only hits in `docs/06-iot-platform-claude-code-guide.md` matter here. Report each
kept hit.

- [ ] **Step 15: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/docs-amendments-2c5 add docs/06-iot-platform-claude-code-guide.md
git -C D:/SmartParkingLot/.claude/worktrees/docs-amendments-2c5 commit -m "docs: doc 06 matches the shipped data model, topics, routes and admin pages" -m "Spec 2026-10-04 section 7. The columns plans 1 to 2c-4 added and lot_features, the volume check on the 60-bay lot with the measured day, the config and cmd topics and the health rules, payloads with real ids, the new routes checked against api.d.ts, the lot plan, Review, Zones, Devices and Cards pages, the mock's lot, and a revision history that takes in section 8's notes." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 6: Doc 07, and the test's quantity checks

Spec §8 and §10 (doc `07`'s half).

**Files:**
- Modify: `platform/backend/tests/test_doc_facts.py` (add the quantity checks)
- Modify: `docs/07-hardware-bom.md` (replaced whole)

**Interfaces:**
- Consumes: from Task 1, `DOCS`, `section(doc, prefix)` and `table_rows(lines)` in
  `tests/test_doc_facts.py`. From Task 4, doc `04` §3.5, §4.3, §4.4 and §4.5 as cited below.
- Produces: nothing later tasks read.

**The arithmetic.** Every priced row is `quantity × unit price`; the unit prices are the doc's
existing ones, and doc `08` §5 supplies G13. The subtotals, for the review to re-add:

| Section | Lot | Pilot |
|---|---|---|
| 2.1 Gate stations | 140+100+48+8+28+16+48+24+32+16+40+48+16 = **564** | 70+50+24+4+8+8+24+12+16+8+20+24+16 = **284** |
| 2.2 Camera | 245+420+70+105 = **840** | 35+60+10+15 = **120** |
| 2.3 Ultrasonic | 132+0+0+42+30+66+270+72+28 = **640** | 24+0+12+12+5+12+45+12+8 = **130** |
| 2.4 Compute | 400+30+70+150+160+70 = **880** | 160+12+28+60+160+0 = **420** |
| 2.5 Display | 110+25+25 = **160** | **160** |
| 2.6 Network | 36+25+70+24+15+5+35+40+40+60 = **350** | 18+25+20+12+8+5+35+20+20+24 = **187** |
| 2.7 Test equipment | — | **180** (unchanged) |
| **Total** | **3 434** (89.3 M VND) | **1 481** (38.5 M VND) |

VND is USD × 26 000, rounded to 0.1 M. The pilot's reduced path cuts 160 + 104 + 90 + 35 + 12 = 401,
so 1 481 − 401 = **1 080** (28.1 M VND). Checks against doc `08` §5: per lane, G3, G4 and G6–G12
come to 12+2+4+12+6+8+4+10+12 = 70; G1 + G2 is the baseline camera per lane, 60; G13 is Option A's
16.

- [ ] **Step 1: Write the failing tests**

Add to `platform/backend/tests/test_doc_facts.py`. The imports join the existing ones:

```python
from collections import Counter

from scripts.gen_nodes import load_nodes
from scripts.lot_geometry import GATES, ZONES, slots_for
```

and at the end of the file:

```python
#: The pilot: finger M1 and its class's two lanes (spec 2026-10-04 decision S6).
PILOT_ZONES = {"M1"}

#: Doc 07's Quantities rows, in the order the doc lists them.
QUANTITY_ROWS = [
    "Motorbike bays",
    "Car bays",
    "Ultrasonic sensors",
    "Sonar nodes",
    "Zone cameras",
    "Zone nodes",
    "Gate lanes",
]


def quantities_from_code() -> dict[str, tuple[int, int]]:
    """Each Quantities row's (lot, pilot) count, from nodes.yaml and lot_geometry."""
    kinds = Counter(node.kind for node in load_nodes())
    pilot = [zone for zone in ZONES if zone.map_label in PILOT_ZONES]
    pilot_classes = {zone.accepts for zone in pilot}

    def bays(zones, vehicle_class: VehicleClass) -> int:
        return sum(len(slots_for(zone)) for zone in zones if zone.accepts is vehicle_class)

    def sensors(zones) -> int:
        return sum(1 for zone in zones for slot in slots_for(zone) if slot.sonar_node_id)

    return {
        "Motorbike bays": (
            bays(ZONES, VehicleClass.MOTORBIKE), bays(pilot, VehicleClass.MOTORBIKE)
        ),
        "Car bays": (bays(ZONES, VehicleClass.CAR), bays(pilot, VehicleClass.CAR)),
        "Ultrasonic sensors": (sensors(ZONES), sensors(pilot)),
        "Sonar nodes": (kinds["sonar"], len({zone.sonar_node_id for zone in pilot})),
        "Zone cameras": (len(ZONES), len(pilot)),
        "Zone nodes": (kinds["zone"], len({zone.node_id for zone in pilot})),
        "Gate lanes": (
            kinds["gate"], sum(1 for gate in GATES if gate.accepts in pilot_classes)
        ),
    }


@pytest.mark.parametrize("label", QUANTITY_ROWS)
def test_doc_07_quantities_match_the_lot(label):
    lines = section("07-hardware-bom.md", "### Quantities")
    rows = {cells[0]: cells for cells in table_rows(lines)}
    assert label in rows, f"doc 07 section 2, Quantities: no row {label!r}"
    listed = (int(rows[label][1]), int(rows[label][2]))
    expected = quantities_from_code()[label]
    assert listed == expected, (
        f"doc 07 section 2, Quantities, row {label!r}: (lot, pilot) must match nodes.yaml "
        f"and lot_geometry.py.\n  doc:  {listed}\n  code: {expected}"
    )
```

Run `RUFF check --no-cache --fix D:/SmartParkingLot/.claude/worktrees/docs-amendments-2c5/platform/backend/tests/test_doc_facts.py`.

- [ ] **Step 2: Run them to see them fail**

Run: `CHECK --only backend-tests`
Expected: FAIL. The seven `test_doc_07_quantities_match_the_lot` cases fail with
`docs/07-hardware-bom.md: no heading starting '### Quantities'`. Task 1's two tests still pass.

- [ ] **Step 3: Rewrite doc 07**

Replace the whole of `docs/07-hardware-bom.md` with the text below. Item ids and section numbers stay,
because doc `08` cites them (G1, G3, G9, §1); the Quantities table is an unnumbered `###` under §2,
as `### Recommendation` is under §1.

`````markdown
# 07 — Hardware & Sensor Bill of Materials

Scope: two things are priced, the two scales of doc `02`.
- **The lot**: the 60-bay deployment the platform, the simulation and the scaling argument assume. Four gate lanes, 50 motorbike and 10 car bays, 7 zone cameras, 60 ultrasonic sensors on 6 sonar nodes. It prices deployment only: no test equipment.
- **The pilot**: what is bought and built for the comparison study. Finger M1's 10 motorbike bays with both monitoring solutions installed at once, the motorbike entry and exit lanes, and the test equipment.

**Vehicles are excluded, as requested.**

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
| Fit for **zone node** (10 bays per camera, 3 s tick) | ✅ **Ample.** ~2× headroom vs the latency budget | Overkill | Overkill | ✅ |
| Fit for the **gate inference node** (1.5 s ANPR budget, shared by the lanes) | ⚠️ Tight for one lane; fails NFR-2 across four (doc `08` §7) | ✅ Comfortable: headroom for ~35 lanes | ✅ Very comfortable | ✅ Headroom for ~18 lanes |

### Recommendation

> **Tier A for every zone node, and one shared gate inference node: Tier B for the lot, Tier A first for the pilot.**
>
> Doc `04` §3.2 shows that a camera's 10 bays at a 3 s tick fit on a Pi 4 CPU, so a Pi 5 has real headroom, even with two cameras, and **no accelerator is required for the slot-monitoring solution.** Spend the money you save on a better gate camera and lens, which will buy you more ANPR accuracy than any accelerator will.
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
| Ultrasonic sensors | 60 | 10 | one per bay |
| Sonar nodes | 6 | 1 | `nodes.yaml` |
| Zone cameras | 7 | 1 | one per zone (`lot_geometry.py`) |
| Zone nodes | 4 | 1 | `nodes.yaml` |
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

### 2.2 Slot monitoring — Solution A (camera)

| # | Item | Unit USD | Lot qty | Lot USD | Pilot qty | Pilot USD | Basis and notes |
|---|---|---|---|---|---|---|---|
| C1 | Zone camera — IP 2 MP wide (2.8 mm), IR, IP66 | 35 | 7 | 245 | 1 | 35 | 1 per zone camera: nadir over each motorbike finger, oblique over each car row (doc `04` §3.5) |
| C2 | Mounting pole 5 m + base + cross-arm | 60 | 7 | 420 | 1 | 60 | 1 per zone camera. Over a finger, the cross-arm holds the camera 4.5 m above the aisle centre; a car row's camera stands at 5.5 m |
| C3 | PoE injector or 12 V PSU + cable run | 10 | 7 | 70 | 1 | 10 | 1 per zone camera |
| C4 | Cat6 outdoor cable, 50 m | 15 | 7 | 105 | 1 | 15 | One run per zone camera |
| | **Subtotal** | | | **840** | | **120** | |

### 2.3 Slot monitoring — Solution B (ultrasonic)

| # | Item | Unit USD | Lot qty | Lot USD | Pilot qty | Pilot USD | Basis and notes |
|---|---|---|---|---|---|---|---|
| U1 | HC-SR04 ultrasonic module | 2 | 66 | 132 | 12 | 24 | 1 per ultrasonic sensor + 10 % spares (lot 60 + 6, pilot 10 + 2). **1 per bay, overhead** (doc `04` §4.4) |
| U2 | JSN-SR04T waterproof ultrasonic | 7 | 0 | 0 | 0 | 0 | **Car bays only** (doc `04` §4.3), in place of U1 where the install is exposed to rain. The pilot has no car bay, and the lot's car rows are priced with U1 |
| U3 | VL53L1X ToF module | 6 | 0 | 0 | 2 | 12 | Pilot only: an optional third sensing modality — cheap, and it buys a whole extra row in every comparison table |
| U4 | ESP32-WROOM-32 DevKit (sonar node) | 6 | 7 | 42 | 2 | 12 | 1 per sonar node + 1 spare. 10 sensors with a trigger and an echo pin each = 20 GPIO, fits one ESP32 |
| U5 | Logic level shifter / resistor kit for ECHO lines | 5 | 6 sets | 30 | 1 set | 5 | 1 set per sonar node. **Mandatory** — HC-SR04 ECHO is 5 V, ESP32 is 3.3 V (doc `04` §4.7) |
| U6 | 3D-printed sensor brackets (overhead mount) | 1 | 66 | 66 | 12 | 12 | 1 per U1. Print from the Blender model |
| U7 | Overhead frame — aluminium extrusion 2020 or PVC pipe, ~20 m | 45 | 6 sets | 270 | 1 set | 45 | 1 set per sonar node, over its 10 bays at 2.4 m. **This is the hidden cost that makes ultrasonic expensive outdoors; at the lot's 60 bays it is the cost the comparison chapter turns on (FR-10.4, FR-10.5)** |
| U8 | 4-core shielded cable, 30 m | 12 | 6 | 72 | 1 | 12 | 1 per sonar node. Sensor runs |
| U9 | Screw terminal / prototyping shield for ESP32 | 4 | 7 | 28 | 2 | 8 | 1 per U4. Ten sensors on a breadboard will not survive a demo |
| | **Subtotal** | | | **640** | | **130** | |

### 2.4 Compute & platform

| # | Item | Unit USD | Lot qty | Lot USD | Pilot qty | Pilot USD | Basis and notes |
|---|---|---|---|---|---|---|---|
| P1 | Raspberry Pi 5 8 GB | 80 | 5 | 400 | 2 | 160 | The shared gate inference node + 1 per zone node (lot 4; pilot 1, `zone-m-1` for finger M1) |
| P2 | Pi 5 active cooler | 6 | 5 | 30 | 2 | 12 | 1 per P1. Sustained inference makes the Pi 5 throttle without it |
| P3 | Pi 5 official 27 W USB-C PSU | 14 | 5 | 70 | 2 | 28 | 1 per P1. Underpowering a Pi 5 causes camera dropouts that look like software bugs |
| P4 | NVMe HAT + 256 GB NVMe SSD (or 128 GB A2 microSD) | 30 | 5 | 150 | 2 | 60 | 1 per P1. SD cards die under continuous logging. The SSD is worth it. |
| P5 | Mini-PC (N100, 16 GB, 512 GB) as the platform server | 160 | 1 | 160 | 1 | 160 | Runs Docker Compose. **A lab desktop works instead — save this if you have one.** |
| P6 | Hailo-8L AI Kit for Pi 5 | 70 | 1 | 70 | 0–1 | 0 | On the gate inference node. The lot includes it: a Pi 5 CPU does not meet NFR-2 across four lanes (doc `08` §7). The pilot: **buy only if the gate node misses its 1.5 s budget** (doc `08` §9, measurement 1) |
| | **Subtotal** | | | **880** | | **420** (490 with P6) | |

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
| N1 | Gigabit switch, 8-port | 18 | 2 | 36 | 1 | 18 | The lot's 7 zone cameras, 5 Pis and the server need about 14 ports |
| N2 | Wi-Fi router / AP | 25 | 1 | 25 | 1 | 25 | Isolated LAN for the platform |
| N3 | 5 V 5 A regulated PSU | 10 | 7 | 70 | 2 | 20 | Sensor rails: 1 per sonar node + 1 for the gate electronics. Keep them separate from logic |
| N4 | 12 V 5 A regulated PSU | 12 | 2 | 24 | 1 | 12 | Servos, LED, cameras: 1 per plaza |
| N5 | Buck converters LM2596 / MP1584 | 1.5 | 10 | 15 | 5 | 8 | |
| N6 | Capacitor kit (100 µF/1000 µF electrolytics) | 5 | 1 | 5 | 1 | 5 | Bulk caps near the sensor bank — doc `04` §4.7 |
| N7 | UPS / power bank for graceful shutdown | 35 | 1 | 35 | 1 | 35 | For the server. Optional but prevents SD/SSD corruption during demos |
| N8 | Dupont + JST wiring, terminal blocks, heat-shrink | 20 | 2 sets | 40 | 1 set | 20 | |
| N9 | Cable management: trunking, ties, glands | 20 | 2 sets | 40 | 1 set | 20 | |
| N10 | Junction/enclosure boxes | 6 | 10 | 60 | 4 | 24 | Lot: 1 per sonar node and per gate lane |
| | **Subtotal** | | | **350** | | **187** | |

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

Replaces items C2, U7 and G11 of the pilot. Do not go below 1:10 — see doc `04` §4.6.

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
| Slot monitoring — camera | 840 | ~21.8 M | 120 | ~3.1 M |
| Slot monitoring — ultrasonic | 640 | ~16.6 M | 130 | ~3.4 M |
| Compute & platform | 880 | ~22.9 M | 420 | ~10.9 M |
| Display / user view | 160 | ~4.2 M | 160 | ~4.2 M |
| Network, power, workshop | 350 | ~9.1 M | 187 | ~4.9 M |
| Test & calibration equipment | — | — | 180 | ~4.7 M |
| **Total** | **≈ 3 434** | **≈ 89.3 M** | **≈ 1 481** | **≈ 38.5 M** |

The lot is what the scaling argument prices (FR-10.4, FR-10.5). The pilot is what you buy.

### Reduced-budget path for the pilot (≈ USD 1 080 / ≈ 28.1 M VND)

If the pilot is beyond budget, cut in this order — each cut is chosen so that no *graded* requirement is lost. The Hailo-8L (P6) is already out of the pilot's total.

| Cut | Saves | What you lose |
|---|---|---|
| Use an existing PC/laptop as the platform server (drop P5) | 160 | Nothing — it is just a Docker host |
| Option A heads on both lanes, **only if** doc `08` §9 measurement 3 holds (drop G1 and G2, add one head to G13) | 104 | Nothing, if the measurement holds — that is what it decides. Do not take this cut on a guess |
| HUB75 LED matrix instead of a monitor (D3 instead of D1+D2) | 90 | The lot plan on the physical board; `/board` still draws it in any browser, and the class counts stay |
| Skip the UPS (N7) | 35 | Risk of storage corruption on power loss |
| Skip the third modality (U3) | 12 | One extra row in the comparison tables |
| Build at 1:10 scale (S1–S5 instead of C2 + U7 + G11) | ~43 net | Realism; ANPR on model plates is not representative — **plan to test ANPR at full scale separately even if the lot is a scale model**. Not counted in the reduced total |

**Do not cut:** the laser distance meter (T1) or the lux meter (T4). They are cheap and they are what separates a measured comparison from a claimed one.

---

## 4. Quantity rationale for the sensors (the question you asked)

For the pilot finger's motorbike bays:

| Question | Answer | Where it is derived |
|---|---|---|
| How many ultrasonic sensors per bay? | **1**, mounted overhead at ~2.4 m, 1.0 m behind the bay's front line | doc `04` §4.4, Option 1 |
| Why not 2? | What decides bleed is the cone at the object's height. At 30° a handlebar, a saddle and a low scooter all stay clear of the next bay (+0.30, +0.22 and +0.15 m), and every occupied reading (1.30–1.62 m) is at least 0.28 m clear of the 1.90 m threshold. A second sensor adds nothing | doc `04` §4.4 |
| When would you need 2? | Only in the side-facing geometry, which is not recommended | doc `04` §4.4, Option 3 |
| How do I stop sensors interfering? | Round-robin firing, 60 ms apart. With 5 readings a sensor, a node of 10 sweeps in 3.0 s and confirms a change within 9 s | doc `04` §4.5 |
| How many sensors per node? | 10, one finger. A node of 30 would need 27 s to confirm, with no margin against the 30 s requirement | doc `04` §4.5 |
| How many cameras for the pilot's 10 bays? | 1, nadir, 4.5 m over the aisle centre: 139 px on a bay's short side at 1280×720 | doc `04` §3.5 |
| Total to buy for the pilot? | 12 HC-SR04 (10 + 2 spares), 2 VL53L1X as a comparison modality, 1 zone camera, 2 gate cameras, 2 context cameras and 1 self-built camera head | this document |

---

## 5. Pre-purchase checklist

For the pilot:
- [ ] Decide OD-1 (compute tier) and OD-2 (full scale vs 1:10) — they change C2, U7, G11 and S1–S5
- [ ] Confirm you have somewhere to mount at 2.4 m over the pilot's 10 motorbike bays. **If not, the ultrasonic solution needs the U7 frame — price it before committing.** This constraint alone is a legitimate finding for the comparison chapter
- [ ] Confirm a 4.5 m nadir mount over the aisle centre of finger M1 (C2's cross-arm), and that its footprint covers all 10 bays (check with T3 and a tripod before buying the pole)
- [ ] Build the G13 head and run doc `08` §9 measurement 3 before buying G1 and G2
- [ ] Check whether the lab already has: mini-PC, monitor, soldering equipment, multimeter, tripods — this is often USD 300+ of the list
- [ ] Verify Pi 5 stock and the current price; Vietnamese retail fluctuates significantly
- [ ] Buy spares of the cheap failure-prone items: HC-SR04, ESP32, microSD, USB-C cables. A dead ESP32 the night before a demo costs more than USD 6

---

## Revision history

| Date | Plan | Sections | Change |
|---|---|---|---|
| 2026-10-04 | 2c-5 (`docs/superpowers/specs/2026-10-04-docs-amendments-2c5-design.md` §8) | Whole document | Re-scoped from one entry and one exit gate over 10 car slots to two priced scales: the 60-bay lot and the motorbike pilot finger M1. Quantities come from the lot's layout and are tested. The gate cameras follow doc `08` §8's decision, with one shared gate inference node (doc `08` §7); the JSN-SR04T is limited to car bays; the overhead frame is priced for all 60 bays. |
`````

- [ ] **Step 4: Check the facts**

Check these against their sources, and list any disagreement in the report:
- The Quantities table: the test checks it.
- §1: doc `08` §7 (35 and 18 lanes; a Pi 5 CPU fails NFR-2 at four lanes); doc `04` §3.2 as Task 4
  left it; `platform/nodes.yaml` (cameras per zone node).
- §2: re-add every row and subtotal with the arithmetic above; doc `08` §5 and §8 (G13, the
  per-lane USD 70, the decision); doc `04` §3.5, §4.3, §4.4, §4.5 as Task 4 left them.
- §3: re-add both totals and the reduced path; check every VND figure is USD × 26 000.
- §4: doc `04` §4.4 and §4.5 as Task 4 left them.

- [ ] **Step 5: Run the tests**

Run: `CHECK --only lint,backend-tests`
Expected: both pass. `backend-tests`: 567 passed (560 + 7).

Then run `SWEEP`. Only hits in `docs/07-hardware-bom.md` matter here; each must be correct as
written or in the revision history. Report each kept hit.

- [ ] **Step 6: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/docs-amendments-2c5 add docs/07-hardware-bom.md platform/backend/tests/test_doc_facts.py
git -C D:/SmartParkingLot/.claude/worktrees/docs-amendments-2c5 commit -m "docs: doc 07 prices the 60-bay lot and the motorbike pilot, and a test keeps its quantities in step" -m "Spec 2026-10-04 sections 8 and 10. A Quantities table derived from nodes.yaml and lot_geometry.py, each priced table with a lot and a pilot column, the gate cameras per doc 08's decision and one shared inference node, the JSN-SR04T on car bays only, two budgets and the pilot's reduced path, the sensor rationale for motorbike bays, and a revision history. test_doc_facts.py checks the Quantities rows." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 7: Dated notes in the earlier specs

Spec §9 and §2.2, plus the parent spec's §3.3 and §11 and the 2c-4 spec's §10 (planning
clarifications). One batch: every edit is a dated note or a header line.

**Files:**
- Modify: `docs/superpowers/specs/2026-09-09-motorbike-lot-design.md` (header, §3.3, §5.1, §11)
- Modify: `docs/superpowers/specs/2026-09-15-lot-map-2a-design.md` (header, §3.4, §3.5)
- Modify: `docs/superpowers/specs/2026-09-17-sessions-rfid-2b-design.md` (header, §3.2, §4.4)
- Modify: `docs/superpowers/specs/2026-09-18-mock-restart-sim-sessions-design.md` (header, §3.3,
  §4.1)
- Modify: `docs/superpowers/specs/2026-09-26-session-rules-and-concurrency-2c3-design.md` (header,
  §4.1, §4.4, §10)
- Modify: `docs/superpowers/specs/2026-10-01-node-lifecycle-and-session-contract-2c4-design.md`
  (header, §3.3, §6, §10)

**Interfaces:**
- Consumes: doc `07` U4 (Task 6), which the parent spec's §3.3 note cites.
- Produces: nothing later tasks read.

**How every note is placed.** Nothing in these specs is rewritten (spec §2.2).
- **A note** is one italic paragraph, placed at the end of the named section: after its last line
  and before the next heading or `---`, with a blank line on each side. A note on a section with
  subsections goes at the end of the named subsection only.
- **The header line** goes after the last bold header line (`**Date:**`, `**Status:**` and the
  like), before the first `---`. In the 2b spec, which has an `**Amended by:**` line already, the
  2c-5 entry is appended to that line after a semicolon.

The spec path `docs/superpowers/specs/2026-10-04-docs-amendments-2c5-design.md` is written in full in
each header line; inside notes, earlier specs are cited by their date, as the specs already do.

- [ ] **Step 1: The parent spec, `2026-09-09-motorbike-lot-design.md`**

Header line:

```markdown
**Amended by:** `docs/superpowers/specs/2026-10-04-docs-amendments-2c5-design.md` (§3.3, §5.1, §11)
```

At the end of §3.3:

```markdown
*Amended 2026-10-04 (plan 2c-5): a shared trigger line would fire all ten sensors at once, which the round-robin of doc `04` §4.5 forbids. Each sensor keeps its own trigger pin: 20 GPIO a node, which still fits one ESP32 (doc `07` U4).*
```

At the end of §5.1:

```markdown
*Amended 2026-10-04 (plan 2c-5): the check that the overnight fee exceeds the most a same-day stay can cost tries two exits for every entry, 23:59:59 and exactly `night_from`, since a same-day fee peaks at one or the other (spec 2026-09-26 §3.2, D4).*
```

At the end of §11:

```markdown
*Amended 2026-10-04 (plan 2c-5): done. Plan 2c-5 made every amendment this table lists for docs `01`–`04` and `07` (spec 2026-10-04 §3–§8); doc `08` was already written.*
```

- [ ] **Step 2: The 2a spec, `2026-09-15-lot-map-2a-design.md`**

Header line:

```markdown
**Amended by:** `docs/superpowers/specs/2026-10-04-docs-amendments-2c5-design.md` (§3.4, §3.5)
```

At the end of §3.4:

```markdown
*Amended 2026-10-04 (plan 2c-5): a zone owns the vehicle class. `ZoneCreate.accepts` is required, a slot takes its zone's class, and a zone with active slots keeps its class (spec 2026-10-01 §6).*
```

At the end of §3.5:

```markdown
*Amended 2026-10-04 (plan 2c-5): a slot created or edited from the dashboard can carry a `map_polygon`, which must lie inside the box of its finger or row (spec 2026-10-01 §7).*
```

- [ ] **Step 3: The 2b spec, `2026-09-17-sessions-rfid-2b-design.md`**

Its header's `**Amended by:**` line becomes:

```markdown
**Amended by:** `docs/superpowers/specs/2026-09-18-mock-restart-sim-sessions-design.md` (§3.5, §6.4); `docs/superpowers/specs/2026-10-04-docs-amendments-2c5-design.md` (§3.2, §4.4)
```

At the end of §3.2:

```markdown
*Amended 2026-10-04 (plan 2c-5): a class the availability snapshot does not list counts as 0 free, so its lanes close (spec 2026-09-26 §3.1, D3).*
```

At the end of §4.4:

```markdown
*Amended 2026-10-04 (plan 2c-5): a session stores its card's kind and the registered tag's plate at entry, rather than reading the card when a request comes in. `SessionOut.registered_plate` became `tag_plate`, and `tag_mismatch` was added (spec 2026-10-01 §5).*
```

- [ ] **Step 4: The mock-restart spec, `2026-09-18-mock-restart-sim-sessions-design.md`**

Header line:

```markdown
**Amended by:** `docs/superpowers/specs/2026-10-04-docs-amendments-2c5-design.md` (§3.3, §4.1)
```

At the end of §3.3:

```markdown
*Amended 2026-10-04 (plan 2c-5): the reset commits its abandonments, the ids of the sessions it will close and its audit row, with the detail `{abandoned, to_close}`, before it closes any of them; then each session closes on its own (spec 2026-09-26 §4.2).*
```

At the end of §4.1:

```markdown
*Amended 2026-10-04 (plan 2c-5): `retire_previous_run` retries the reset only while the backend is unreachable (`httpx.ConnectError`, `httpx.ConnectTimeout`). Any other failure is logged once and the mock starts (spec 2026-09-26 §4.5).*
```

- [ ] **Step 5: The 2c-3 spec, `2026-09-26-session-rules-and-concurrency-2c3-design.md`**

Header line:

```markdown
**Amended by:** `docs/superpowers/specs/2026-10-04-docs-amendments-2c5-design.md` (§4.1, §4.4, §10)
```

At the end of §4.1:

```markdown
*Amended 2026-10-04 (plan 2c-5): when the PENDING capture `_find_pending` chose is no longer PENDING once its lock is held, the tap binds the next-newest PENDING capture at that gate inside the window; only when none is left does it count as a tap with no capture (the 2c-3 follow-ups §2).*
```

At the end of §4.4:

```markdown
*Amended 2026-10-04 (plan 2c-5): "a Redis that hangs blocks them forever" holds only for redis-py older than 8, which gives every connection a default socket timeout. The lock timeout covers every lock wait, not only row locks: the daily retention job queued behind a long export, or the seed's `--reset`, can make other statements wait past it too (the 2c-3 follow-ups §2, §3).*
```

At the end of §10:

```markdown
*Amended 2026-10-04 (plan 2c-5): the first row's "row-lock hold" understates the case; the lock timeout also covers waits on table locks (§4.4's note).*
```

- [ ] **Step 6: The 2c-4 spec, `2026-10-01-node-lifecycle-and-session-contract-2c4-design.md`**

Header line:

```markdown
**Amended by:** `docs/superpowers/specs/2026-10-04-docs-amendments-2c5-design.md` (§3.3, §6, §10)
```

At the end of §3.3:

```markdown
*Amended 2026-10-04 (plan 2c-5): the rule that a heartbeat older than `last_seen` changes nothing covers only a message that carries its own `ts`. An LWT carries none: it is never compared with `last_seen` and never moves it (the final fix wave, `2ed5c8e`).*
```

At the end of §6:

```markdown
*Amended 2026-10-04 (plan 2c-5): the locked select's one-line reason states a fact, `This zone has N active slots, so its class cannot change.`, since no screen can deactivate a slot (the 2c-4 follow-ups §2).*
```

At the end of §10:

```markdown
*Amended 2026-10-04 (plan 2c-5): race cases 11 to 13 became 11 to 16, one per lock; §15 records why.*
```

- [ ] **Step 7: Check the notes against their sources**

Each note's facts against the source it names; list any disagreement in the report. In particular:
- the parent spec's §3.3 note: doc `04` §4.5 (round-robin) and doc `07` U4 (Task 6);
- the 2c-3 §4.4 note: the 2c-3 follow-ups doc §3 ("The lock timeout covers every lock wait") and
  "Redis versions";
- the 2c-4 §3.3 note: `app/services/health.py` `record_health` (its docstring) and commit
  `2ed5c8e`;
- the 2c-4 §6 note: `platform/frontend/src/app/admin/zones/page.tsx` (the message).

Confirm that no other line of these six files changed:
`git -C D:/SmartParkingLot/.claude/worktrees/docs-amendments-2c5 diff --stat` shows only these six
files, and `git -C D:/SmartParkingLot/.claude/worktrees/docs-amendments-2c5 diff` shows only added
lines, apart from the 2b spec's `**Amended by:**` line.

- [ ] **Step 8: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/docs-amendments-2c5 add docs/superpowers/specs/2026-09-09-motorbike-lot-design.md docs/superpowers/specs/2026-09-15-lot-map-2a-design.md docs/superpowers/specs/2026-09-17-sessions-rfid-2b-design.md docs/superpowers/specs/2026-09-18-mock-restart-sim-sessions-design.md docs/superpowers/specs/2026-09-26-session-rules-and-concurrency-2c3-design.md docs/superpowers/specs/2026-10-01-node-lifecycle-and-session-contract-2c4-design.md
git -C D:/SmartParkingLot/.claude/worktrees/docs-amendments-2c5 commit -m "docs: dated notes in six earlier specs for what plans 2c-3 and 2c-4 changed" -m "Spec 2026-10-04 section 9. The overnight guard's two exits, the missing class counted full, the session's stored card facts, the zone's class and a slot's plan position, the reset's order and the mock's retry rule, the next-newest capture, the Redis and lock-timeout limits, the LWT and last_seen, the class lock's reason, the six race cases; the parent spec's shared trigger corrected and its section 11 marked done." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 8: The follow-ups docs, the sweep, and acceptance

Spec §12.2 and §12.3.

**Files:**
- Modify: `docs/superpowers/plans/2026-09-26-session-rules-and-concurrency-2c3-followups.md` (§2)
- Modify: `docs/superpowers/plans/2026-10-01-node-lifecycle-and-session-contract-2c4-followups.md`
  (§2)

**Interfaces:**
- Consumes: every earlier task's commits.
- Produces: the branch the final review reads.

- [ ] **Step 1: Mark the two "For 2c-5" sections resolved**

In each follow-ups doc, directly under the heading `## 2. For 2c-5 (the docs 01–07 amendments)`,
add one paragraph, with a blank line on each side:

```markdown
*Resolved 2026-10-04 by plan 2c-5 (`docs/superpowers/specs/2026-10-04-docs-amendments-2c5-design.md`): the docs items in §3, §4 and §7 of that spec, the spec notes in its §9.*
```

The items below the paragraph stay as they are.

- [ ] **Step 2: Run the sweep and account for every hit**

Run `SWEEP`. Every hit must be about the pilot, in a revision history, in doc `05`, or correct as
written. These are the hits expected to remain, and why each stays:

| Doc | Where | Why it stays |
|---|---|---|
| `01` | §4.1, "one zone camera per 5–10 slots" | Correct: a car row's camera covers 5 bays, a finger's 10 |
| `01` | §6, "Polygon intersection, 10 slots" and "at 10 slots and a 3 s tick" | Correct: the budget is per zone camera, and none covers more than 10 bays |
| `04` | §4.3's and §4.4's JSN-SR04T rows, §4.6's scale-model note, the Sources link | Correct as written |
| `04` | the revision history | A revision history |
| `05` | the Unity scene's "2×5 slot lot" | Doc `05` is out of scope (spec §11) |
| `07` | U2, and the revision history | Correct as written; a revision history |

A hit not in this table: fix it if it is in a section a task changed, and say so in the report;
otherwise report it with its doc, line and why it is stale, and leave it. Put the full list of
kept hits, each with its reason, in the report.

- [ ] **Step 3: Run every gate**

Run: `CHECK`
Expected: all seven gates `pass`. `backend-tests`: 567 passed. `db` needs Docker; if it is down,
stop and report.

- [ ] **Step 4: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/docs-amendments-2c5 add docs/superpowers/plans/2026-09-26-session-rules-and-concurrency-2c3-followups.md docs/superpowers/plans/2026-10-01-node-lifecycle-and-session-contract-2c4-followups.md
git -C D:/SmartParkingLot/.claude/worktrees/docs-amendments-2c5 commit -m "docs: mark what plan 2c-5 resolves in the 2c-3 and 2c-4 follow-ups docs" -m "Spec 2026-10-04 section 12.3." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

## After the merge

For the controller, after Task 8; not part of any task's brief. No live rollout: the plan changes no running code (spec §12.2). After the final review and the
merge into `main`:

1. **Run `check.py` on merged `main`** (all seven gates), as the finishing skill does.
2. **Write `docs/superpowers/plans/2026-10-04-docs-amendments-2c5-followups.md`**, before the SDD
   ledger is deleted, with:
   - **For plan 3:** doc `05`'s Unity scene of 2×5 slots, to be rebuilt from `lot_geometry.py`
     (spec §11).
   - **Elsewhere:** `platform/README.md`'s note that time conversion happens only in `format.ts`
     (the foundation follow-ups); `docs/README.md`'s OD-1 row ("Raspberry Pi 5 8GB × 2", and a
     pointer to `07` §3 for a comparison that is in §1).
   - **Stale statements in untouched sections**, collected from the task reports.
   - **Anything the reviews deferred**, with the ruling.
   It is committed on `main` with the trailer, as `220745a` was for 2c-4.
3. **Memory:** one project memory recording that 2c-5 merged (the commit), that docs `01`–`07`
   describe the 60-bay lot as of 2026-10-04 with revision histories, that `test_doc_facts.py`
   ties doc `02`'s taxonomies and doc `07`'s quantities to the code, and that the 2c series is
   complete. Add its line to `MEMORY.md`.
