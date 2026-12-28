# Sixty single boxes in Unity — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Unity models sixty boxes that fall silent one by one, and E8 and E14 measure the zone cameras' gain again.

**Architecture:** `CeilingBoxes` is the ten boxes behind one `sonar-*` login together with the bridge's judgement of them; `BoxTurns` is its schedule, `BoxVoter` its vote and `BoxSilences` the failures. `SonarNode` stays as it is, behind the shared interface `ISonarSource`. E8 and E14 read a silence per bay and source, so old and new recordings go through the same code.

**Tech Stack:** Unity 6000.6, C#, NUnit; Python 3.14 of `platform/.venv`, pytest; LaTeX.

**Spec:** `docs/superpowers/specs/2026-12-28-single-boxes-in-unity-design.md`

## Global Constraints

- The messages to the platform do not change; every one carries `sim=true`.
- 5 pulses, 60 ms apart, every 2.0 s, six turns, H − 0.50 m, 2 of 3 (`unknown` 3 of 3), at least 3 valid echoes, silent after 10 s, repeat after 60 s.
- `boxSilentShare = 1/70`, 40 to 70 s a time; `SPL_SONAR=nodes` repeats the earlier runs.
- Nothing is installed into `platform/.venv`; the live stack is only read; `ProjectAuditorSettings.asset` is restored before a commit.

## Review Focus

1. A box that is silent from the start of the run: its bay becomes `unknown` after 10 s, it does not stay empty (Task 1).
2. A box that falls silent in the middle of its five pulses: the half measurement gives no vote (Task 1).
3. A late frame: every missed pulse once, in order, also across two turns (Task 1).
4. A silence that begins just before a run ends: not counted against check 2 (Task 3).
5. A mistyped `SPL_SONAR`: refused, never quietly the other model (Task 2).

### Task 1: The boxes

**Files:** create `Runtime/Sensors/{BoxTurns,BoxVoter,BoxSilences,CeilingBoxes}.cs`, `Tests/EditMode/CeilingBoxTests.cs`; modify `Runtime/Core/SimConfig.cs`, `Runtime/Sensors/SonarNode.cs` (only `: ISonarSource`); test `platform/backend/tests/test_slot_timing.py`.

**Produces:**
- `enum SonarModel { Boxes, TenSensorNodes }`; `SimConfig.sonarModel, boxPings = 5, boxPeriodS = 2f, boxMinEchoes = 3, boxSilenceLimitS = 10f, boxSilentShare = 1f / 70f, boxSilentForMinS = 40f, boxSilentForMaxS = 70f`.
- `BoxTurns.Turns == 6`, `BoxTurns.TurnOf(int index) -> int`, `new BoxTurns(int boxes, SimConfig, double start).Due(double now) -> List<SonarPing>`.
- `BoxVoter.Vote(string state) -> bool`, `Expire()`, `State` (null before the first agreement).
- `new BoxSilences(IEnumerable<string> bays, SimConfig, SimRandom)`, `Start(double)`, `Update(double)`, `IsSilent(string bay) -> bool`; logs `[sim] silence of {bay} from {utc:o} for {seconds:0} s`.
- `new CeilingBoxes(string nodeId, IEnumerable<SonarMount>, Func<int, float?> ping, Func<string, bool> isSilent, SimConfig, ISimBridge, double start) : ISonarSource`; `ISonarSource.Tick(double now, Func<double, DateTime> utcAt)`.

- [ ] Tests: turns equal `turns.py`'s; boxes nearer than 4.5 m never share a turn on the generated mounts; five pulses in the box's own turn; a late tick; low median, range and the three-echo rule; first message after two votes, stamped at the last pulse; a silent box alone becomes unknown, repeated after 60 s, and needs two votes to come back; silent from the start; silent in mid-measurement; the share of silent time over a long schedule is within a tenth of the setting; share 0 is never silent. Python: the constants equal the bridge's.
- [ ] See them fail, write the classes, see them pass (`check.py --only unity`), commit.

### Task 2: Choosing the model, and the runner

**Files:** `Runtime/Core/LocalSettings.cs`, `Runtime/SimRunner.cs`, `Runtime/Bridge/Heartbeats.cs`, `Tests/EditMode/{CoreTests,BridgeTests}.cs`.

**Produces:** `LocalSettings.Sonar`, `BoxSilentShare`, `Problem` (null, or what is wrong); `Dropouts(..., Func<string, bool> spares = null)`: a drawn node it spares stays up while the schedule runs on.

- [ ] Tests: `SPL_SONAR` and `SPL_BOX_SILENT_SHARE` reach the config, a wrong word and a share outside [0, 1) are a `Problem`; a spared node publishes nothing and the next draw comes at the same second as without sparing.
- [ ] See them fail, implement, see them pass, commit.

### Task 3: The acceptance checks

**Files:** `sim/unity/tools/{accept_run,verify_simbridge}.py`, `platform/backend/tests/test_accept_run_boxes.py`.

**Produces:** `accept_run.py --sonar boxes|nodes --box-silent-share S`; `box_silence_check(silences, samples, bays_of_login) -> (seen, scored)`; `sonar_model(log) -> str`; `turns_check(rows) -> list` (pairs of readings under 0.25 s apart whose boxes do not share a turn); `accept-report.json` gains `sonar`; `verify_simbridge.py --sonar`.

- [ ] Tests with made-up samples and rows: a silence that shows alone passes; a neighbour that goes unknown with it fails; one that ends after the last sample is not scored; equal stamps of indices 0 and 8 pass and of 0 and 1 fail; `unknown` rows do not count.
- [ ] See them fail, implement, see them pass, commit.

### Task 4: E8 and E14

**Files:** `Report/measurements/{e08_unity,e14_upgrade}.py`, `Report/measurements/test_replay.py`; move `results/{e08_unity,e14_upgrade}.json` to `results/before/*_nodes.json` and `results/raw/e08-*` to `results/before/raw_nodes/`.

**Produces:** `e08.silences(meta, seed, begin, end) -> dict[(bay, source), list[(start, stop)]]`; `summarise --raw DIR --name NAME`; the same two options for E14; E14's `box_silent_share` and `by_silent_share`.

- [ ] Regression: both scripts on the old raw files give the old numbers. Tests on a made-up run: a silent box is right until its own message, unknown after it, and the camera stands in; the gain at half the share is half the gain.
- [ ] Implement, commit.

### Task 5: Gates and a short trial

- [ ] All gates of `platform/check.py`; one short acceptance run in each model, removed afterwards. Ask before the long runs.

### Task 6: The runs, the report and the documents

**Files:** `Report/measurements/{numbers_late,draw_charts}.py`, `Report/chapters/*.tex`, `Report/SOURCES.md`, `Report/measurements/README.md`; `docs/04` §6.5, `docs/05` §4, `sim/unity/{README,SCENE}.md`, the box-first design.

- [ ] E8 over the six seeds, E14, numbers, charts, text, `bash Report/build.sh`; the text says what changed against +0.9 and why; commit.
