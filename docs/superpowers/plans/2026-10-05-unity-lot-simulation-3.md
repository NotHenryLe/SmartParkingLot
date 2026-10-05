# Plan 3: The Unity Simulation of the 60-Bay Lot, Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Unity 6 project in `sim/unity/` simulates the 60-bay lot and drives the real platform
through the real broker, in place of the Python mock while it runs, with physically modelled sonar
and camera sensors on every bay.

**Architecture:**
- **Data is generated, never typed.** `generate_lot_data.py` writes `LotData.generated.cs` from
  `lot_geometry.py`, a new `sensor_geometry.py`, `nodes.yaml`, `demo_fleet.py`, `journeys.py` and
  `sp_schemas.topics`; `generate_csharp_dtos.py` keeps writing the DTOs. Both `--check` in the
  `contract` gate.
- **Behaviour is plain C#, tested in EditMode.** The journey state machine is a port of the mock's
  `journeys.py`; the sonar scheduler, the slot filter, the publishing policy, the bay index map,
  the paths and the guard decision are pure classes. Thin MonoBehaviours wire them to the scene and
  to MQTT. A new `unity` gate in `check.py` runs the EditMode tests in batch mode.
- **The acceptance run is a Unity PlayMode test** against a throwaway compose stack, driven by a
  Python orchestrator that also checks the platform's database and API.

**Tech Stack:**
- Unity 6000.6.0f1, the Universal Render Pipeline 17.6, the Unity Test Framework 1.8, Newtonsoft
  JSON for Unity 3.2, MQTTnet 4.3.7 (netstandard2.1 DLL), C# 9.
- Python 3 (the host venv), pytest, ruff; the platform's `sp_schemas` and backend `scripts`.
- Docker Compose for the throwaway stack.

**Spec:** `docs/superpowers/specs/2026-10-05-unity-lot-simulation-3-design.md` (its §14 records this
plan's clarifications).

## Global Constraints

**Where the plan runs**
- **The worktree.** The plan runs in `D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3`, on branch
  `unity-lot-sim-3`. It never runs in the main checkout.
  - Before Task 1 the controller creates it from local `main`:
    ```bash
    git -C D:/SmartParkingLot worktree add D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3 -b unity-lot-sim-3 main
    ```
  - Then the controller calls `EnterWorktree` with
    `path: D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3`.
- **Every command is literal.** In a worktree session the shell guard refuses a command whose
  operands are computed at runtime: `$VAR`, `$(...)`, a `PYTHONPATH` with two entries, or a compound
  construct it cannot verify. Paths are written out in full. Run commands one at a time.
- **Named commands.** A named command below is text to paste with its arguments substituted. Never
  define one as a shell variable or function.
- **Git.** Every git command is `git -C D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3 …`.
- **Commit trailer.** Every commit message ends with exactly this line, not your own model's name:
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. The commit commands below pass it as
  the last `-m`.
- **Shell.** Git Bash. Prefer the Read/Edit/Write tools for files.

**What needs the user, asked by the controller before the task that needs it**
- **Before Task 1:** approval to download MQTTnet 4.3.7.1207 from nuget.org
  (`https://www.nuget.org/api/v2/package/MQTTnet/4.3.7.1207`, about 1 MB). The task extracts only
  `lib/netstandard2.1/MQTTnet.dll`.
- **Before Task 1 and Task 9:** Docker Desktop running (`docker info --format "{{.ServerVersion}}"`
  prints a version). Starting it also restarts the live stack; that is the user's to do.
- **The Unity editor must not have `sim/unity` of the worktree open** while a task runs Unity in
  batch mode; batch mode refuses a project another Unity holds.
- **One-time setup**, by the controller before Task 1:
  `(cd D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/platform/frontend && npm ci --prefer-offline --no-audit --no-fund)`.

**The live stack is out of bounds.** No task runs `docker compose` without `-p spl-unity`, and the
live `spl` database is never touched. Task 9's throwaway stack is the only compose project this plan
starts. The live soak is after the merge, with the user's OK (After the merge).

**Named commands**
- `CHECK <ARGS>` runs the one command:
  ```bash
  D:/SmartParkingLot/platform/.venv/Scripts/python.exe D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/platform/check.py <ARGS>
  ```
  The gates are `lint`, `schemas-tests`, `backend-tests`, `contract`, `frontend`, `build`, `db` and,
  from Task 1, `unity`. `--only a,b` runs just those. It ends with a table: one row per gate, `pass`,
  `FAIL` or `skipped`.
- `RUFF <ARGS>` is the venv's ruff:
  ```bash
  D:/SmartParkingLot/platform/.venv/Scripts/python.exe -m ruff <ARGS>
  ```
- `PY <ARGS>` is the venv's python, for this plan's tools (each tool puts the platform's packages on
  its own `sys.path`):
  ```bash
  D:/SmartParkingLot/platform/.venv/Scripts/python.exe <ARGS>
  ```
- `UNITY <LOG> <ARGS>` runs the Unity editor in batch mode on the worktree's project, logging to
  `sim/unity/Logs/<LOG>.log` (git-ignored):
  ```bash
  "E:/Unity 3D/6000.6.0f1/Editor/Unity.exe" -batchmode -projectPath D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/sim/unity -logFile D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/sim/unity/Logs/<LOG>.log <ARGS>
  ```
  The first run imports the project and takes several minutes. On failure, read the log's last
  80 lines.

**Code rules**
- **Python** passes the lint gate: 100 columns; in the backend `sp_schemas` sorts with `pytest` as
  third-party and `scripts` as first-party. After editing imports run
  `RUFF check --no-cache --fix <FILE>`, then `CHECK --only lint`.
- **C#**: namespaces `SmartParkingSim.Core`, `.Lot`, `.Vehicles`, `.Sensors`, `.Gates`, `.Bridge`
  (which also holds the generated DTOs), `.Generated`, `.EditorTools`, `.Tests`. Four-space indents,
  braces on their own lines, file-scoped types only where the existing code has them. No
  `UnityEngine.Random` (use `SimRandom`), no `FindObjectsOfType` in a per-tick path.
- **Every published payload carries `sim = true`**, a UUIDv7 `event_id` from `Uuid7.NewString()`,
  and a UTC `ts` serialised with a `Z` offset.
- **Secrets are never committed, logged or printed.** They live in
  `sim/unity/UserSettings/SplLocal.json` (git-ignored) or `SPL_*` environment variables.

**Exact values from the spec and the clarification**
- The lot: 60 bays (`M1-01` … `M5-10` motorbike, `C1-1` … `C2-5` car) in seven zones; 15 nodes, of
  which Unity simulates 14 (`board-1` is the kiosk); four lanes `gate-moto-in`, `gate-moto-out`,
  `gate-car-in`, `gate-car-out`.
- **Car bays are one size, 2.5 × 5.0 m, for light vehicles only:** sedan, hatchback, crossover/SUV,
  minivan, pickup (a Ford Ranger or Mitsubishi Triton), and `other` light. No truck is simulated, and
  `demo_fleet.py`'s car mix moves the truck's 0.04 to the pickup (the 45-vehicle fleet is unchanged).
- Sonar: 13-ray cone, θ = 30°, H = 2.4 m, occupied below 1.90 m; 60 ms a ping, 5 pings a sensor,
  3.0 s a sweep of 10; median, reject outside 0.05–4.00 m, 2-of-3; σ = 8 mm noise.
- Cameras: 1280 × 720, 60° vertical field of view; nadir 4.5 m over each finger's aisle centre
  (image top = north, +z); car row C1 at (36.0, 5.5, −6.25) looking at (28.5, 0, −6.25), C2 at
  (32.0, 5.5, −6.25) looking at (39.5, 0, −6.25); a 3 s tick; the 0.45 / 0.25 dead band; 2-of-3.
- Publishing: on change plus a 60 s keep-alive; heartbeats every 5 s, retained.
- Guest cards `SIMU0001` … `SIMU0300`. Snapshot server on port 8099, `/zone/{zone_id}.jpg`.
- Guard: listen 8 s on `spl/v1/node/+/health`; the mock re-probes every 30 s.

**Test counts at the base** (`main` at `eedfd1a`, the spec's commit): `backend-tests` 567 passed,
82 skipped. Each task states what it adds.

---

## Spec clarifications committed with this plan

Made while writing this plan; recorded in the spec's §14:
- **Light vehicles only, one bay size** (the user, after the spec). Car bays stay 2.5 × 5.0 m. The
  simulation never spawns a truck, and `demo_fleet.py`'s car mix gives the truck's 0.04 to the
  pickup, which keeps the registered fleet identical. The car catalog becomes:

  | Type | L × W × H (m) | Like |
  |---|---|---|
  | sedan | 4.60 × 1.80 × 1.45 | Toyota Vios, Camry |
  | hatchback | 4.00 × 1.75 × 1.50 | Hyundai i10, VinFast Fadil |
  | suv_crossover | 4.70 × 1.90 × 1.75 | Toyota Fortuner, Mazda CX-5 |
  | van_minibus (minivan) | 4.90 × 1.90 × 1.80 | Toyota Innova, Kia Carnival |
  | pickup | 5.37 × 1.92 × 1.88 | Ford Ranger, Mitsubishi Triton |
  | other | 3.80–4.80 × 1.70–1.90 × 1.45–1.85, drawn per vehicle | |

  A pickup overhangs its 5.0 m bay by about 0.4 m into the 6 m aisle, as it does in a real 5 m bay (a
  parked vehicle's far end sits 0.05 m inside the back line).
- **The sonar sweep is sensor-major.** Each sensor takes its 5 pings 60 ms apart, then the next
  sensor fires, and each sensor's decision is stamped at its last ping's scheduled time. The
  2026-09-08 code interleaved the pings across sensors and stamped all ten decisions in one frame,
  which gave them one timestamp: fixed.
- **A dropout publishes the last-will payload itself.** The node publishes `{"online": false}`,
  retained, then pauses its heartbeats and sensor messages for the window, as the mock does. Closing
  the connection could send a clean DISCONNECT, which suppresses the broker's will; the real will
  stays registered for a crash.
- **Rendering goes through `RenderPipeline.SubmitRenderRequest`** with a `StandardRequest` into a
  render texture, the URP-supported path (URP does not support `Camera.Render`). One helper,
  `CameraCapture.RenderInto`, holds it; Task 1's spike confirms it on this machine.
- **The acceptance run is a PlayMode test** (`-runTests -testPlatform PlayMode`), the supported way to
  enter Play mode in batch mode with graphics. It is a separate test assembly that the `unity` gate
  (EditMode only) never runs.
- **Ground truth is "a vehicle is in the bay".** An obstacle is not a vehicle, so the bay's ground
  truth stays free while the sonar reads it occupied: its documented false positive (doc `04` §6.4).
- **The acceptance run posts ground truth with the throwaway stack's admin account** (admins hold
  operator rights), so no extra account is created.
- **The local settings file is `sim/unity/UserSettings/SplLocal.json`.** It holds the secrets and the
  broker and API addresses; `SPL_*` environment variables win over it.
- **The project's settings are seeded from the local Unity 6000.6 URP template**
  (`E:\Unity 3D\SmartParkingSim`): `ProjectSettings/` and `Assets/Settings/` are copied, then the two
  layers, `runInBackground: 1` and `activeInputHandler: 0` are set.
- **The barrier closes after pass-through** (FR-1.3), as well as on `auto_close_s`; the mock only
  times out. **Arrivals are Poisson draws** (exponential gaps) rather than the mock's per-second coin
  flip. Unity's MQTT client ids are `spl-unity-<node id>`.
- **The 2026-09-08 scripts are removed in Task 1** so the project compiles from the start; later
  tasks recreate what carries over, with tests. Git history keeps the originals.
- **The bootstrap scene is generated** by an editor batch method in Task 8, not authored by hand.
- **`SimConfig` is a serialisable class on the `SimRunner` object**, edited in the inspector, not a
  ScriptableObject asset. The acceptance profile is `SimConfig.Acceptance()`, picked by
  `"profile": "acceptance"` in `SplLocal.json` or `SPL_PROFILE`. Besides cars every 20 s and a 10 % exit
  mismatch, it raises the tag-on-another-vehicle rate to 25 % of fleet arrivals, so a
  `tag_vehicle_mismatch` alert happens within 20 minutes (at the demo's 5 %, about one run in ten has none).
- **MQTTnet's netstandard2.1 DLL** (the spec said 2.0): Unity 6 runs .NET Standard 2.1.
- **Vehicles follow one another on the barrier approaches**, where queues form. Elsewhere vehicles at
  one speed keep the spacing the barrier gave them, and two in one aisle may briefly overlap.
- **A motorbike's body is 0.85 W × 0.8 L and a car's cabin 0.6 L**, so a parked vehicle's mask fills at
  least 0.51 of a motorbike bay and 0.48 of a car bay in its camera's image (the threshold is 0.45). A
  projection check while planning found the 2026-09-08 proportions gave 0.27.
- **Dropouts take zone and sonar nodes only**, as the mock's do; gates never drop out.
- **A barrier's status is published as open or closed** when it is commanded, as the mock does, not as
  `moving`.
- **Ground truth is posted for every bay once at the start**, then on change, checked once a second.
- **The guards' probe client ids** are `simulator-probe-unity-…` and `simulator-probe-mock-…`. The mock's
  guard runs between its seed check and its reset.
- **`push_calibration.py` takes the password from `SPL_OPERATOR_PASSWORD` or a prompt**, never an
  argument, and can `--save` and `--restore` what it replaces (the live soak).
- **The throwaway stack** names its database `spl_unity`, seeds one day of history, and builds the mock's
  image, which runs only for the guard checks.
- **`verify_simbridge.py` checks each sonar node's timestamps** (distinct, at least 60 ms apart) instead
  of adjacent-sensor pairs, and counts only live messages from the 14 simulated nodes.
- **The live soak posts no ground truth** (no operator login in its `SplLocal.json`), so only simulated
  rows land in the live database.

---

## File Structure

`sim/unity/` (the Unity project):

| Path | Responsibility | Task |
|---|---|---|
| `.gitignore`, `Packages/manifest.json`, `ProjectSettings/`, `Assets/Settings/` | The project itself: packages, URP settings, layers, run-in-background | 1 |
| `Assets/Plugins/MQTTnet/MQTTnet.dll`, `LICENSE.txt` | The MQTT client library (MIT) | 1 |
| `Assets/SmartParkingSim/Runtime/SmartParkingSim.asmdef` | The runtime assembly | 1 |
| `Assets/SmartParkingSim/Runtime/Generated/SplSchemas.generated.cs` | The DTOs (generated; moved) | 1 |
| `Assets/SmartParkingSim/Runtime/Generated/LotData.generated.cs` | The lot, rigs, fleet, mix, topics (generated) | 2 |
| `Assets/SmartParkingSim/Runtime/Core/CameraCapture.cs` | Render a camera into a texture under URP | 1 |
| `Assets/SmartParkingSim/Runtime/Core/LotTypes.cs` | The record types the generated data uses | 2 |
| `Assets/SmartParkingSim/Runtime/Core/{LotMath, Plates, Draws, SimRandom, Uuid7, SimConfig, LocalSettings, SimServices, MqttTopics}.cs` | Coordinates, plates, weighted draws, randomness, ids, tunables, secrets, the publisher seam, topics | 3 |
| `Assets/SmartParkingSim/Runtime/Sensors/{SlotFilter, EmissionPolicy}.cs` | Hysteresis + N-of-M; change + keep-alive | 3 |
| `Assets/SmartParkingSim/Runtime/Lot/LotBuilder.cs` | Builds the lot from `LotData` | 4 |
| `Assets/SmartParkingSim/Runtime/Vehicles/{VehicleCatalog, VehicleFactory}.cs` | Dimensions; procedural vehicles and the obstacle | 4 |
| `Assets/SmartParkingSim/Runtime/Lot/Paths.cs` | Waypoints for every leg of a journey | 5 |
| `Assets/SmartParkingSim/Runtime/Vehicles/{Journeys, GuestCards, Traffic}.cs` | The port of `journeys.py` | 5 |
| `Assets/SmartParkingSim/Runtime/Vehicles/{Vehicle, TrafficDirector, Obstacles}.cs`, `Runtime/Gates/Barriers.cs` | Movement and queues, the glue, the bins, the barrier arms | 5 |
| `Assets/SmartParkingSim/Runtime/Sensors/{Cone, SonarSweep, VirtualSonar, SonarNode}.cs` | The ultrasonic source | 6 |
| `Assets/SmartParkingSim/Runtime/Sensors/{SlotIndexMap, VirtualCamera, ZoneNode}.cs`, `Bridge/SnapshotServer.cs` | The camera source and the calibration view | 7 |
| `Assets/SmartParkingSim/Runtime/Bridge/{SimBridge, Heartbeats, Guard, PlatformApi}.cs`, `Sensors/GroundTruthPublisher.cs`, `SimRunner.cs` | MQTT, heartbeats and dropouts, the guard, the REST calls, ground truth, start-up | 8 |
| `Assets/SmartParkingSim/Editor/{SmartParkingSim.Editor.asmdef, BatchTools.cs, BuildPreview.cs, ProjectSetup.cs}` | The spikes, the preview menu, the scene generator | 1, 4, 8 |
| `Assets/SmartParkingSim/Scenes/Lot.unity` | The bootstrap scene (generated) | 8 |
| `Assets/SmartParkingSim/Shaders/MaskUnlit.shader` | The flat mask shader (kept) | 7 |
| `Assets/SmartParkingSim/Tests/EditMode/*` | EditMode tests | 1, 3–8 |
| `Assets/SmartParkingSim/Tests/Acceptance/*` | The PlayMode acceptance tests | 9 |
| `tools/generate_lot_data.py` | The lot-data generator | 2 |
| `tools/generate_csharp_dtos.py` | DTO generator (output path moved) | 1 |
| `tools/push_calibration.py` | Polygons and `camera_url`, from `sensor_geometry.py`; save and restore | 7 |
| `tools/verify_simbridge.py` | Payload validation (simulator node ids, per-node timestamps) | 9 |
| `tools/accept_stack.py`, `tools/accept_run.py` | The throwaway stack; the acceptance orchestration and checks | 9 |
| `README.md`, `SCENE.md` | Setup and reference | 10 |

The platform:

| Path | Responsibility | Task |
|---|---|---|
| `platform/check.py`, `.github/workflows/contract.yml` | The `unity` gate; the lot-data check in `contract` | 1, 2 |
| `platform/backend/scripts/sensor_geometry.py`, `tests/test_sensor_geometry.py` | Camera rigs and sonar mounts, from the bays | 2 |
| `platform/backend/scripts/demo_fleet.py`, `tests/test_demo_fleet.py` | Light vehicles only in the car mix | 2 |
| `platform/backend/tests/test_generate_lot_data.py` | The generator's output | 2 |
| `platform/backend/scripts/gen_nodes.py`, `platform/mosquitto/acl`, `tests/test_gen_nodes.py` | The simulator's health read rule | 8 |
| `platform/sim/sim_guard.py`, `platform/sim/mock_publisher.py`, `tests/test_mock_guard.py`, `tests/test_mock_reset.py` | The mock's guard | 8 |
| `platform/backend/tests/test_push_calibration.py` | The calibration tool pushes sensor_geometry's polygons | 7 |
| `docs/05-simulation.md`, `docs/06-…` §9, `docs/01-…` §2, the 2026-09-08 spec | Docs | 10 |

---

### Task 1: The project skeleton, two spikes, and the `unity` gate

Spec §2, §8.3, §13 (the MQTTnet, rendering and licence risks).

**Files:**
- Delete: `sim/unity/Assets/SmartParkingSim/Scripts/` (the 2026-09-08 scripts; git keeps them)
- Create: `sim/unity/.gitignore`, `sim/unity/Packages/manifest.json`
- Copy and modify: `sim/unity/ProjectSettings/` and `sim/unity/Assets/Settings/` from the local URP template
- Create: `sim/unity/Assets/Plugins/MQTTnet/MQTTnet.dll`, `sim/unity/Assets/Plugins/MQTTnet/LICENSE.txt`
- Create: `sim/unity/Assets/SmartParkingSim/Runtime/SmartParkingSim.asmdef`
- Create: `sim/unity/Assets/SmartParkingSim/Runtime/Core/CameraCapture.cs`
- Create: `sim/unity/Assets/SmartParkingSim/Editor/SmartParkingSim.Editor.asmdef`, `Editor/BatchTools.cs`
- Create: `sim/unity/Assets/SmartParkingSim/Tests/EditMode/SmartParkingSim.Tests.EditMode.asmdef`,
  `Tests/EditMode/ProjectSmokeTests.cs`
- Modify: `sim/unity/tools/generate_csharp_dtos.py` (output path) → regenerates
  `Runtime/Generated/SplSchemas.generated.cs`
- Modify: `platform/check.py` (the `unity` gate, and a `skipped` result)
- Commit too: every `.meta` file and `Packages/packages-lock.json` Unity writes on the first import

**Interfaces:**
- Produces:
  - `SmartParkingSim.Core.CameraCapture.RenderInto(Camera camera, RenderTexture target)`,
    `CameraCapture.ReadBack(RenderTexture source, Texture2D destination = null) -> Texture2D`,
    `CameraCapture.LastPath` (`"StandardRequest"` or `"Camera.Render"`).
  - The assemblies `SmartParkingSim` (runtime), `SmartParkingSim.Editor`, `SmartParkingSim.Tests.EditMode`.
    Later tasks add files under these folders and never add an assembly, except Task 9's acceptance one.
  - Layers `SplVehicle` (8) and `SplObstacle` (9).
  - `CHECK --only unity`.

- [ ] **Step 1: Remove the old scripts and move the DTO output**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3 rm -r -q sim/unity/Assets/SmartParkingSim/Scripts
```

In `sim/unity/tools/generate_csharp_dtos.py`, the output path becomes:

```python
OUTPUT = (
    REPO / "sim" / "unity" / "Assets" / "SmartParkingSim" / "Runtime" / "Generated"
    / "SplSchemas.generated.cs"
)
```

Then write it, and check it is in step:

```bash
D:/SmartParkingLot/platform/.venv/Scripts/python.exe D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/sim/unity/tools/generate_csharp_dtos.py
```
```bash
D:/SmartParkingLot/platform/.venv/Scripts/python.exe D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/sim/unity/tools/generate_csharp_dtos.py --check
```
Expected: the second prints that the file is up to date.

- [ ] **Step 2: Seed the project settings from the URP template**

The template `E:/Unity 3D/SmartParkingSim` is a fresh Unity 6000.6.0f1 URP project. Copy its settings,
leaving out the AI Assistant package's settings and the sample scene's volume profile:

```bash
cp -r "E:/Unity 3D/SmartParkingSim/ProjectSettings" D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/sim/unity/ProjectSettings
```
```bash
rm -r D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/sim/unity/ProjectSettings/Packages/com.unity.ai.assistant
```
```bash
mkdir -p D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/sim/unity/Assets/Settings
```
Then copy these 12 files from `E:/Unity 3D/SmartParkingSim/Assets/Settings/` into
`sim/unity/Assets/Settings/`, one `cp` each: `DefaultVolumeProfile.asset`, `Mobile_RPAsset.asset`,
`Mobile_Renderer.asset`, `PC_RPAsset.asset`, `PC_Renderer.asset`,
`UniversalRenderPipelineGlobalSettings.asset`, and each one's `.meta`. The `.meta` files carry the
GUIDs `GraphicsSettings.asset` and `QualitySettings.asset` refer to, so they must come too.

Edit three settings files:
- `ProjectSettings/TagManager.asset`: the layers list gains the two simulation layers at indices 8 and
  9. Replace (note the trailing space after each `-`)
  ```
    - UI
    - 
    - 
    - 
    - 
  ```
  with
  ```
    - UI
    - 
    - 
    - SplVehicle
    - SplObstacle
  ```
- `ProjectSettings/ProjectSettings.asset`: `runInBackground: 0` → `runInBackground: 1` (the
  simulation keeps running when the editor is not focused, and in batch mode), and
  `activeInputHandler: 1` → `activeInputHandler: 0` (no Input System package).
- `ProjectSettings/EditorBuildSettings.asset`: the template's scene and config objects go. Replace
  everything from `  m_Scenes:` to the end of the file with:
  ```
    m_Scenes: []
    m_configObjects: {}
  ```

- [ ] **Step 3: Packages and the ignore file**

`sim/unity/Packages/manifest.json`:

```json
{
  "dependencies": {
    "com.unity.ide.rider": "3.0.38",
    "com.unity.ide.visualstudio": "2.0.26",
    "com.unity.nuget.newtonsoft-json": "3.2.1",
    "com.unity.render-pipelines.universal": "17.6.0",
    "com.unity.test-framework": "1.8.0",
    "com.unity.modules.imageconversion": "1.0.0",
    "com.unity.modules.jsonserialize": "1.0.0",
    "com.unity.modules.physics": "1.0.0",
    "com.unity.modules.ui": "1.0.0",
    "com.unity.modules.unitywebrequest": "1.0.0"
  }
}
```

`sim/unity/.gitignore`:

```gitignore
# Unity regenerates these; UserSettings also holds SplLocal.json, the local secrets.
/[Ll]ibrary/
/[Tt]emp/
/[Oo]bj/
/[Bb]uild/
/[Bb]uilds/
/[Ll]ogs/
/[Uu]ser[Ss]ettings/
/[Mm]emoryCaptures/
/.vs/
/.idea/
*.csproj
*.sln
*.slnx
*.suo
*.user
*.pidb
*.svd
*.pdb
*.mdb
*.opendb
*.VC.db
```

- [ ] **Step 4: MQTTnet**

Only after the controller has relayed the user's approval of the download:

```bash
mkdir -p D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/sim/unity/Temp/mqttnet
```
```bash
curl -L --fail -o D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/sim/unity/Temp/mqttnet/mqttnet.4.3.7.1207.nupkg https://www.nuget.org/api/v2/package/MQTTnet/4.3.7.1207
```
```bash
D:/SmartParkingLot/platform/.venv/Scripts/python.exe -c "import zipfile; zipfile.ZipFile('D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/sim/unity/Temp/mqttnet/mqttnet.4.3.7.1207.nupkg').extract('lib/netstandard2.1/MQTTnet.dll', 'D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/sim/unity/Temp/mqttnet')"
```
```bash
mkdir -p D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/sim/unity/Assets/Plugins/MQTTnet
```
```bash
cp D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/sim/unity/Temp/mqttnet/lib/netstandard2.1/MQTTnet.dll D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/sim/unity/Assets/Plugins/MQTTnet/MQTTnet.dll
```

`sim/unity/Assets/Plugins/MQTTnet/LICENSE.txt`:

```text
MQTTnet 4.3.7.1207 (lib/netstandard2.1/MQTTnet.dll), from https://www.nuget.org/packages/MQTTnet/4.3.7.1207
Source: https://github.com/dotnet/MQTTnet

MIT License

Copyright (c) .NET Foundation and Contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

Pin 4.3.x: MQTTnet 5 renamed `MqttFactory` and changed the options builder.

- [ ] **Step 5: The assemblies, the capture helper, the spikes and a smoke test**

`sim/unity/Assets/SmartParkingSim/Runtime/SmartParkingSim.asmdef`:

```json
{
    "name": "SmartParkingSim",
    "rootNamespace": "SmartParkingSim",
    "references": [
        "Unity.RenderPipelines.Core.Runtime",
        "Unity.RenderPipelines.Universal.Runtime"
    ],
    "includePlatforms": [],
    "excludePlatforms": [],
    "allowUnsafeCode": false,
    "overrideReferences": false,
    "precompiledReferences": [],
    "autoReferenced": true,
    "defineConstraints": [],
    "versionDefines": [],
    "noEngineReferences": false
}
```

`sim/unity/Assets/SmartParkingSim/Editor/SmartParkingSim.Editor.asmdef`:

```json
{
    "name": "SmartParkingSim.Editor",
    "rootNamespace": "SmartParkingSim.EditorTools",
    "references": [
        "SmartParkingSim",
        "Unity.RenderPipelines.Core.Runtime",
        "Unity.RenderPipelines.Universal.Runtime"
    ],
    "includePlatforms": ["Editor"],
    "excludePlatforms": [],
    "allowUnsafeCode": false,
    "overrideReferences": false,
    "precompiledReferences": [],
    "autoReferenced": true,
    "defineConstraints": [],
    "versionDefines": [],
    "noEngineReferences": false
}
```

`sim/unity/Assets/SmartParkingSim/Tests/EditMode/SmartParkingSim.Tests.EditMode.asmdef`:

```json
{
    "name": "SmartParkingSim.Tests.EditMode",
    "rootNamespace": "SmartParkingSim.Tests",
    "references": [
        "UnityEngine.TestRunner",
        "UnityEditor.TestRunner",
        "SmartParkingSim"
    ],
    "includePlatforms": ["Editor"],
    "excludePlatforms": [],
    "allowUnsafeCode": false,
    "overrideReferences": true,
    "precompiledReferences": ["nunit.framework.dll", "Newtonsoft.Json.dll"],
    "autoReferenced": false,
    "defineConstraints": ["UNITY_INCLUDE_TESTS"],
    "versionDefines": [],
    "noEngineReferences": false
}
```

`sim/unity/Assets/SmartParkingSim/Runtime/Core/CameraCapture.cs`:

```csharp
using UnityEngine;
using UnityEngine.Rendering;

namespace SmartParkingSim.Core
{
    /// <summary>
    /// Renders one camera into a texture on demand, and reads it back.
    ///
    /// URP does not support Camera.Render; its on-demand path is a render
    /// request (spec 2026-10-05 section 14). The fallback exists for a pipeline
    /// that reports it cannot take the request, and LastPath says which ran,
    /// which is what Task 1's render spike prints.
    /// </summary>
    public static class CameraCapture
    {
        public static string LastPath { get; private set; } = "none";

        public static void RenderInto(Camera camera, RenderTexture target)
        {
            var request = new RenderPipeline.StandardRequest { destination = target };
            if (RenderPipeline.SupportsRenderRequest(camera, request))
            {
                RenderPipeline.SubmitRenderRequest(camera, request);
                LastPath = "StandardRequest";
                return;
            }

            RenderTexture previous = camera.targetTexture;
            camera.targetTexture = target;
            camera.Render();
            camera.targetTexture = previous;
            LastPath = "Camera.Render";
        }

        /// <summary>Copy a render texture into a CPU texture. Row 0 is the bottom row.</summary>
        public static Texture2D ReadBack(RenderTexture source, Texture2D destination = null)
        {
            destination ??= new Texture2D(source.width, source.height, TextureFormat.RGB24, false);
            RenderTexture previous = RenderTexture.active;
            RenderTexture.active = source;
            destination.ReadPixels(new Rect(0, 0, source.width, source.height), 0, 0);
            destination.Apply(false);
            RenderTexture.active = previous;
            return destination;
        }
    }
}
```

`sim/unity/Assets/SmartParkingSim/Editor/BatchTools.cs`:

```csharp
using System;
using System.Text;
using System.Threading.Tasks;
using MQTTnet;
using MQTTnet.Client;
using MQTTnet.Formatter;
using MQTTnet.Protocol;
using SmartParkingSim.Core;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

namespace SmartParkingSim.EditorTools
{
    /// <summary>
    /// Batch-mode entry points, run with -executeMethod. Each logs one line
    /// starting "[spike]" and exits the editor with 0 on success, 1 on failure.
    /// </summary>
    public static class BatchTools
    {
        /// <summary>
        /// MQTTnet loads in this editor and does a round trip through a real
        /// broker: connect two clients (each with a last will), subscribe,
        /// publish, receive. Arguments: -mqttPort N (default 1883).
        /// </summary>
        public static void MqttSpike()
        {
            int port = IntArgument("-mqttPort", 1883);
            bool passed = false;
            try
            {
                passed = Task.Run(() => MqttRoundTrip(port)).GetAwaiter().GetResult();
            }
            catch (Exception exc)
            {
                Debug.LogError($"[spike] MQTT failed: {exc}");
            }
            Debug.Log(passed ? "[spike] MQTT round trip passed" : "[spike] MQTT round trip FAILED");
            EditorApplication.Exit(passed ? 0 : 1);
        }

        private static async Task<bool> MqttRoundTrip(int port)
        {
            var factory = new MqttFactory();
            using IMqttClient subscriber = factory.CreateMqttClient();
            using IMqttClient publisher = factory.CreateMqttClient();
            var received = new TaskCompletionSource<string>();
            subscriber.ApplicationMessageReceivedAsync += args =>
            {
                received.TrySetResult(args.ApplicationMessage.ConvertPayloadToString());
                return Task.CompletedTask;
            };

            MqttClientOptions Options(string clientId) => new MqttClientOptionsBuilder()
                .WithProtocolVersion(MqttProtocolVersion.V311)
                .WithTcpServer("localhost", port)
                .WithClientId(clientId)
                .WithWillTopic($"spl-spike/{clientId}/health")
                .WithWillPayload(Encoding.UTF8.GetBytes("{\"online\": false}"))
                .WithWillQualityOfServiceLevel(MqttQualityOfServiceLevel.AtLeastOnce)
                .WithWillRetain(true)
                .Build();

            await subscriber.ConnectAsync(Options("spl-unity-spike-sub"));
            await subscriber.SubscribeAsync(factory.CreateSubscribeOptionsBuilder()
                .WithTopicFilter(filter => filter
                    .WithTopic("spl-spike/#")
                    .WithQualityOfServiceLevel(MqttQualityOfServiceLevel.AtLeastOnce))
                .Build());
            await publisher.ConnectAsync(Options("spl-unity-spike-pub"));
            await publisher.PublishAsync(new MqttApplicationMessageBuilder()
                .WithTopic("spl-spike/hello")
                .WithPayload("unity")
                .WithQualityOfServiceLevel(MqttQualityOfServiceLevel.AtLeastOnce)
                .Build());

            Task finished = await Task.WhenAny(received.Task, Task.Delay(5000));
            bool passed = finished == received.Task && received.Task.Result == "unity";
            await publisher.DisconnectAsync();
            await subscriber.DisconnectAsync();
            return passed;
        }

        /// <summary>
        /// The URP render path works here: a white mask-shaded cube in front of
        /// a camera clearing to black renders some white pixels and some black.
        /// Run without -nographics.
        /// </summary>
        public static void RenderSpike()
        {
            bool passed = false;
            try
            {
                passed = RenderOnce();
            }
            catch (Exception exc)
            {
                Debug.LogError($"[spike] render failed: {exc}");
            }
            Debug.Log(passed
                ? $"[spike] render passed via {CameraCapture.LastPath}"
                : "[spike] render FAILED");
            EditorApplication.Exit(passed ? 0 : 1);
        }

        private static bool RenderOnce()
        {
            EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            var camera = new GameObject("SpikeCamera").AddComponent<Camera>();
            camera.enabled = false;
            camera.clearFlags = CameraClearFlags.SolidColor;
            camera.backgroundColor = Color.black;
            camera.transform.position = new Vector3(0f, 0f, -5f);

            Shader mask = Shader.Find("SmartParkingSim/MaskUnlit");
            if (mask == null)
            {
                Debug.LogError("[spike] the SmartParkingSim/MaskUnlit shader was not found");
                return false;
            }
            var cube = GameObject.CreatePrimitive(PrimitiveType.Cube);
            cube.GetComponent<Renderer>().sharedMaterial = new Material(mask) { color = Color.white };

            var target = new RenderTexture(64, 64, 24);
            target.Create();
            CameraCapture.RenderInto(camera, target);
            Color32[] pixels = CameraCapture.ReadBack(target).GetPixels32();
            int white = 0;
            foreach (Color32 pixel in pixels)
            {
                if (pixel.r > 127) white++;
            }
            Debug.Log($"[spike] {white} of {pixels.Length} pixels are the cube");
            return white > 0 && white < pixels.Length;
        }

        private static int IntArgument(string name, int fallback)
        {
            string[] args = Environment.GetCommandLineArgs();
            for (int i = 0; i < args.Length - 1; i++)
            {
                if (args[i] == name && int.TryParse(args[i + 1], out int value)) return value;
            }
            return fallback;
        }
    }
}
```

`sim/unity/Assets/SmartParkingSim/Tests/EditMode/ProjectSmokeTests.cs`:

```csharp
using Newtonsoft.Json;
using NUnit.Framework;
using SmartParkingSim.Bridge;

namespace SmartParkingSim.Tests
{
    public class ProjectSmokeTests
    {
        [Test]
        public void A_generated_dto_serialises_with_its_wire_names()
        {
            string json = JsonConvert.SerializeObject(new NodeHealth { node_id = "sonar-m1", online = true });
            StringAssert.Contains("\"node_id\":\"sonar-m1\"", json);
            StringAssert.Contains("\"online\":true", json);
        }
    }
}
```

The shader `Assets/SmartParkingSim/Shaders/MaskUnlit.shader` stays where it is.

- [ ] **Step 6: The first import**

```bash
"E:/Unity 3D/6000.6.0f1/Editor/Unity.exe" -batchmode -quit -projectPath D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/sim/unity -logFile D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/sim/unity/Logs/import.log
```
Expected: exit 0. `grep -n "error CS" .../Logs/import.log` finds nothing. Unity has written
`Packages/packages-lock.json` and a `.meta` beside every new file and folder. If the log says the
licence is missing, stop and report: the user activates a licence in Unity Hub.

- [ ] **Step 7: Run the MQTT spike against a throwaway broker**

Pick a free port outside Windows' reserved ranges: run
`netsh interface ipv4 show excludedportrange protocol=tcp` and choose one of 41883, 43883, 45883
that is in none of the listed ranges and not in use (`netstat -ano | grep LISTENING | grep :41883`
prints nothing). Below it is 41883; substitute your choice.

```bash
docker run -d --rm --name spl-unity-spike-broker -p 41883:1883 eclipse-mosquitto:2 mosquitto -c /mosquitto-no-auth.conf
```
```bash
"E:/Unity 3D/6000.6.0f1/Editor/Unity.exe" -batchmode -projectPath D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/sim/unity -logFile D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/sim/unity/Logs/spike-mqtt.log -executeMethod SmartParkingSim.EditorTools.BatchTools.MqttSpike -mqttPort 41883
```
```bash
docker stop spl-unity-spike-broker
```
Expected: exit 0, and the log has `[spike] MQTT round trip passed`. If MQTTnet fails to load or the
round trip fails, stop and report BLOCKED with the log's `[spike]` and exception lines: the spec's
fallback (a small MQTT client) is the controller's decision.

- [ ] **Step 8: Run the render spike**

```bash
"E:/Unity 3D/6000.6.0f1/Editor/Unity.exe" -batchmode -projectPath D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/sim/unity -logFile D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/sim/unity/Logs/spike-render.log -executeMethod SmartParkingSim.EditorTools.BatchTools.RenderSpike
```
Expected: exit 0, and the log has `[spike] render passed via StandardRequest` (or `via Camera.Render`;
report which). Report the `[spike] N of 4096 pixels` line too. A failure here is BLOCKED, with the
log lines.

- [ ] **Step 9: The `unity` gate in `check.py`**

In `platform/check.py`:
- the docstring's first usage line says `all eight gates`; the gate list adds `unity`; and the
  sentence about the GitHub workflow becomes: `.github/workflows/contract.yml runs the same checks on
  GitHub, except unity, which needs a licensed Unity editor. A gate added here is added there too
  otherwise.`
- imports gain `import json` and `import xml.etree.ElementTree as ET` (sorted with the others);
- constants:

```python
UNITY_PROJECT = REPO / "sim" / "unity"
#: Long enough for a first import of a fresh Library folder.
UNITY_TIMEOUT_S = 1800

GATES = (
    "lint", "schemas-tests", "backend-tests", "contract", "frontend", "build", "db", "unity",
)
#: What --fast leaves out.
SLOW_GATES = ("build", "db", "unity")
```

- the gate, after `gate_db`:

```python
# --- the Unity simulation ---------------------------------------------------------


def unity_version() -> str:
    """The editor version the Unity project pins."""
    text = (UNITY_PROJECT / "ProjectSettings" / "ProjectVersion.txt").read_text(encoding="utf-8")
    for line in text.splitlines():
        if line.startswith("m_EditorVersion:"):
            return line.split(":", 1)[1].strip()
    raise ValueError("ProjectVersion.txt names no m_EditorVersion")


def find_unity_editor(version: str) -> Path | None:
    """UNITY_EDITOR if set, else that version where Unity Hub installs editors."""
    candidates = []
    if os.environ.get("UNITY_EDITOR"):
        candidates.append(Path(os.environ["UNITY_EDITOR"]))
    hub_record = Path(os.environ.get("APPDATA", "")) / "UnityHub" / "secondaryInstallPath.json"
    if hub_record.is_file():
        root = json.loads(hub_record.read_text(encoding="utf-8"))
        if root:
            candidates.append(Path(root) / version / "Editor" / "Unity.exe")
    candidates.append(Path("C:/Program Files/Unity/Hub/Editor") / version / "Editor" / "Unity.exe")
    return next((path for path in candidates if path.is_file()), None)


def nunit_summary(results: Path) -> tuple[bool, str]:
    """Whether a Unity test results file records a passing run, and its counts."""
    if not results.is_file():
        return False, "no results file"
    run_element = ET.parse(results).getroot()
    counts = {key: int(run_element.get(key, "0")) for key in ("total", "passed", "failed", "skipped")}
    passed = (
        run_element.get("result", "").startswith("Passed")
        and counts["failed"] == 0
        and counts["total"] > 0
    )
    return passed, (
        f"{counts['passed']} passed, {counts['failed']} failed, "
        f"{counts['skipped']} skipped of {counts['total']}"
    )


def gate_unity(scratch: Path) -> bool | None:
    """The Unity project's EditMode tests, in batch mode. None (skipped) where the
    project's editor is not installed; the Unity editor must not hold the project open."""
    version = unity_version()
    editor = find_unity_editor(version)
    if editor is None:
        say(
            f"skipped: no Unity {version} editor here "
            "(set UNITY_EDITOR to its Unity.exe, or install it with Unity Hub)"
        )
        return None
    results, log = scratch / "editmode.xml", scratch / "unity.log"
    argv = [
        str(editor), "-batchmode", "-nographics", "-projectPath", str(UNITY_PROJECT),
        "-runTests", "-testPlatform", "EditMode",
        "-testResults", str(results), "-logFile", str(log),
    ]
    say(f"$ {subprocess.list2cmdline(argv)}")
    try:
        code = subprocess.run(argv, timeout=UNITY_TIMEOUT_S).returncode
    except subprocess.TimeoutExpired:
        say(f"Unity did not finish within {UNITY_TIMEOUT_S} s")
        code = -1
    passed, summary = nunit_summary(results)
    say(f"EditMode tests: {summary} (exit {code})")
    if not passed and log.is_file():
        lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
        say("\n".join(lines[-80:]))
    return passed and code == 0
```

- `GATE_FUNCTIONS` gains `"unity": gate_unity`, and its annotation becomes
  `dict[str, Callable[[Path], bool | None]]`;
- `results` becomes `dict[str, tuple[bool | None, float]]`, and the summary prints a ran-but-skipped
  gate as `skipped` and exits 0 unless a gate returned `False`:

```python
    say("\ngate            result    time")
    for name in GATES:
        if name not in results:
            say(f"{name:<15} skipped")
            continue
        passed, seconds = results[name]
        label = "skipped" if passed is None else ("pass" if passed else "FAIL")
        say(f"{name:<15} {label:<9} {seconds:6.1f} s")
    return 0 if all(passed is not False for passed, _ in results.values()) else 1
```

`check.py` is not under the lint gate; keep its style and 100 columns anyway.

- [ ] **Step 10: Run the gate, and the gates this task touched**

Run: `CHECK --only unity`
Expected: `EditMode tests: 1 passed, 0 failed, 0 skipped of 1`, and `unity pass`.

Run: `CHECK --only contract`
Expected: pass (the DTOs regenerate into their new folder).

Confirm the skip path without uninstalling Unity:
```bash
D:/SmartParkingLot/platform/.venv/Scripts/python.exe -c "import sys; sys.path.insert(0, 'D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/platform'); import check; print(check.find_unity_editor('0000.0.0f0'))"
```
Expected: `None`.

- [ ] **Step 11: Commit**

`git status` must show no `Library/`, `Temp/`, `Logs/` or `UserSettings/` file. Then:

```bash
git -C D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3 add sim/unity platform/check.py
```
```bash
git -C D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3 commit -m "feat: sim/unity is a complete Unity 6 URP project, with MQTTnet and a unity gate in check.py" -m "Plan 3 task 1 (spec 2026-10-05 sections 2, 8.3, 13). Settings from the local URP template with the SplVehicle and SplObstacle layers and run-in-background; the 2026-09-08 scripts removed; MQTTnet 4.3.7; a URP capture helper; MQTT and render spikes passed; check.py runs the EditMode tests in batch mode and skips without the editor." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 2: Sensor mounts and the lot-data generator

Spec §3, and the light-vehicle clarification.

**Files:**
- Create: `platform/backend/scripts/sensor_geometry.py`, `platform/backend/tests/test_sensor_geometry.py`
- Modify: `platform/backend/scripts/demo_fleet.py` (`TYPE_WEIGHTS`), `platform/backend/tests/test_demo_fleet.py`
- Create: `sim/unity/tools/generate_lot_data.py`, `platform/backend/tests/test_generate_lot_data.py`
- Create: `sim/unity/Assets/SmartParkingSim/Runtime/Core/LotTypes.cs`
- Create (generated): `sim/unity/Assets/SmartParkingSim/Runtime/Generated/LotData.generated.cs`
- Create: `sim/unity/Assets/SmartParkingSim/Tests/EditMode/LotDataTests.cs`
- Modify: `platform/check.py` (`contract` gate), `.github/workflows/contract.yml`

**Interfaces:**
- Consumes: the Task 1 assemblies.
- Produces:
  - Python: `sensor_geometry.CameraRig(zone_id, node_id, position, forward, up)`,
    `SonarMount(slot_code, node_id, index, position)`, `aisle_x(zone) -> float`,
    `camera_rig(zone)`, `camera_rigs()`, `sonar_mount(zone, slot)`, `sonar_mounts()`,
    `project(rig, point) -> tuple[float, float] | None`, `bay_polygon(rig, slot) -> list[list[float]] | None`,
    `elevation_deg(rig, point) -> float`; constants `IMAGE_WIDTH`, `IMAGE_HEIGHT`, `VERTICAL_FOV_DEG`.
  - C# (`SmartParkingSim.Core`): `ZoneData`, `BayData`, `GateData`, `FeatureData`, `NodeData`,
    `CameraRig`, `SonarMount`, `FleetVehicle`, `Weighted`, `ColorHex` (fields below).
  - C# (`SmartParkingSim.Generated.LotData`): `BarrierZ`, `Zones`, `Bays`, `Gates`, `Features`,
    `Nodes`, `Cameras`, `SonarMounts`, `Fleet`, `CarTypeMix`, `MotorbikeTypeMix`, `ColorMix`,
    `ColorHexes`, `Provinces`, `Series`, `LotData.Mix.*`, `LotData.Topics.*`.

- [ ] **Step 1: Write the failing Python tests**

`platform/backend/tests/test_sensor_geometry.py`:

```python
"""Camera rigs and sonar mounts - plan 3, spec 2026-10-05 section 3.1.

The figures are doc 04's: a nadir footprint covers its whole finger, a bay's
short side is at least 120 px in its camera's image, the car rows are seen at no
less than 20 degrees, and every sonar hangs 2.4 m over its own bay."""

import math

from sp_schemas.enums import VehicleClass

from scripts import sensor_geometry as sg
from scripts.lot_geometry import ZONES, slots_for


def _short_side_px(rig, slot) -> float:
    corners = [
        (u * sg.IMAGE_WIDTH, v * sg.IMAGE_HEIGHT) for u, v in sg.bay_polygon(rig, slot)
    ]
    return min(math.dist(corners[i], corners[(i + 1) % 4]) for i in range(4))


def test_every_zone_has_one_camera_on_its_own_node():
    rigs = sg.camera_rigs()
    assert [rig.zone_id for rig in rigs] == [zone.id for zone in ZONES]
    assert all(rig.node_id == zone.node_id for rig, zone in zip(rigs, ZONES, strict=True))


def test_a_motorbike_camera_looks_straight_down_from_4_5_m_over_the_aisle():
    for zone in ZONES:
        if zone.accepts is not VehicleClass.MOTORBIKE:
            continue
        rig = sg.camera_rig(zone)
        assert rig.position == (sg.aisle_x(zone), 4.5, zone.origin[1] + 2.5)
        assert rig.forward == (0.0, -1.0, 0.0)
        assert rig.up == (0.0, 0.0, 1.0)


def test_every_bay_lies_whole_in_its_camera_image():
    for zone in ZONES:
        rig = sg.camera_rig(zone)
        for slot in slots_for(zone):
            assert sg.bay_polygon(rig, slot) is not None, slot.code


def test_a_bay_short_side_is_at_least_120_px():
    shortest = {VehicleClass.MOTORBIKE: math.inf, VehicleClass.CAR: math.inf}
    for zone in ZONES:
        rig = sg.camera_rig(zone)
        for slot in slots_for(zone):
            shortest[zone.accepts] = min(shortest[zone.accepts], _short_side_px(rig, slot))
    assert round(shortest[VehicleClass.MOTORBIKE]) == 139
    assert round(shortest[VehicleClass.CAR]) == 138
    assert min(shortest.values()) >= 120


def test_the_car_rows_are_seen_at_25_degrees_at_worst():
    worst = min(
        sg.elevation_deg(sg.camera_rig(zone), (x, 0.0, z))
        for zone in ZONES if zone.accepts is VehicleClass.CAR
        for slot in slots_for(zone)
        for x, z in slot.map_polygon
    )
    assert round(worst, 1) == 25.0


def test_every_bay_has_one_sonar_2_4_m_over_it_behind_its_front_line():
    mounts = {mount.slot_code: mount for mount in sg.sonar_mounts()}
    assert len(mounts) == 60
    for zone in ZONES:
        setback = 1.0 if zone.accepts is VehicleClass.MOTORBIKE else 2.25
        for slot in slots_for(zone):
            mount = mounts[slot.code]
            xs = [p[0] for p in slot.map_polygon]
            zs = [p[1] for p in slot.map_polygon]
            x, y, z = mount.position
            assert (mount.node_id, mount.index) == (slot.sonar_node_id, slot.sonar_index)
            assert y == 2.4
            assert min(xs) < x < max(xs) and min(zs) < z < max(zs), slot.code
            front = min(xs, key=lambda edge: abs(edge - sg.aisle_x(zone)))
            assert math.isclose(abs(x - front), setback), slot.code
```

`platform/backend/tests/test_generate_lot_data.py`:

```python
"""The Unity lot-data generator - plan 3, spec 2026-10-05 section 3.2.

Without sim/unity - the backend image ships none - every test skips."""

import importlib.util
from pathlib import Path

import pytest

from scripts import lot_geometry
from scripts.demo_fleet import FLEET
from scripts.gen_nodes import load_nodes

_PARENTS = Path(__file__).resolve().parents
GENERATOR = (
    _PARENTS[3] / "sim" / "unity" / "tools" / "generate_lot_data.py" if len(_PARENTS) > 3 else None
)
if GENERATOR is None or not GENERATOR.exists():
    pytest.skip("sim/unity is not in this tree", allow_module_level=True)


def _load():
    spec = importlib.util.spec_from_file_location("spl_generate_lot_data", GENERATOR)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


generator = _load()


def test_the_committed_file_matches_the_sources():
    assert generator.OUTPUT.read_text(encoding="utf-8") == generator.render()


def test_rendering_twice_gives_the_same_text():
    assert generator.render() == generator.render()


def test_every_bay_node_and_fleet_tag_reaches_the_simulation():
    text = generator.render()
    codes = [slot.code for zone in lot_geometry.ZONES for slot in lot_geometry.slots_for(zone)]
    assert len(codes) == 60
    for name in [*codes, *(node.id for node in load_nodes()), *(v.tag_uid for v in FLEET)]:
        assert f'"{name}"' in text, name


def test_no_truck_reaches_the_simulation():
    assert '"truck"' not in generator.render()
```

In `platform/backend/tests/test_demo_fleet.py`, add after the existing tests:

```python
def test_the_car_mix_is_light_vehicles_only():
    """Car bays are one size, 2.5 x 5.0 m, for light vehicles (plan 3)."""
    car_mix = dict(TYPE_WEIGHTS[VehicleClass.CAR])
    assert VehicleType.TRUCK not in car_mix
    assert car_mix[VehicleType.PICKUP] == pytest.approx(0.10)
    assert sum(car_mix.values()) == pytest.approx(1.0)


def test_moving_the_truck_weight_to_the_pickup_keeps_the_fleet():
    cars = [(v.tag_uid, v.plate_norm, v.vehicle_type.value) for v in FLEET
            if v.vehicle_class is VehicleClass.CAR]
    assert cars == [
        ("REG0041", "51S56119", "sedan"),
        ("REG0042", "51X90403", "sedan"),
        ("REG0043", "59M65231", "sedan"),
        ("REG0044", "59H57390", "hatchback"),
        ("REG0045", "59H96292", "hatchback"),
    ]
```

Its imports become (then `RUFF check --no-cache --fix` the file):

```python
import random

import pytest
from sp_schemas import VEHICLE_TYPE_CLASS, VehicleClass, VehicleType
from sp_schemas.plate import format_plate, is_valid_plate

from scripts.demo_fleet import FLEET, TYPE_WEIGHTS, build_fleet, random_plate
```

- [ ] **Step 2: Run them to see them fail**

Run: `CHECK --only backend-tests`
Expected: FAIL — `test_sensor_geometry.py` cannot import `scripts.sensor_geometry`;
`test_generate_lot_data.py` skips or fails at load (no generator yet); the car-mix test fails (the
truck is still in the mix). The fleet test passes already.

- [ ] **Step 3: `sensor_geometry.py`**

`platform/backend/scripts/sensor_geometry.py`:

```python
"""Camera rigs and sonar mounts for the lot, derived from its bays - plan 3,
spec docs/superpowers/specs/2026-10-05-unity-lot-simulation-3-design.md section 3.1.

Doc 04's rules, applied to lot_geometry.py's bays:
  * a motorbike finger is watched by one camera 4.5 m over its aisle centre,
    looking straight down, with the top of the image to the north (+z);
  * each car row by an oblique camera at the parent spec's position (its
    section 3.1);
  * every camera renders 1280 x 720 with a 60 degree vertical field of view;
  * every bay has one sonar 2.4 m up, over the bay's centre along the row, and
    1.0 m (motorbike) or 2.25 m (car) behind its front line, the edge on the aisle.

The Unity simulation's cameras and sensors are generated from this module
(sim/unity/tools/generate_lot_data.py), and push_calibration.py projects the
bays through the same cameras, so the simulated view and the polygons the
platform stores cannot disagree.
"""

import math
from dataclasses import dataclass

from sp_schemas.enums import VehicleClass

from scripts.lot_geometry import CAR_BAY_DEPTH, MOTO_AISLE, MOTO_BAY_DEPTH, ZONES, SlotSpec, ZoneSpec, slots_for

IMAGE_WIDTH = 1280
IMAGE_HEIGHT = 720
VERTICAL_FOV_DEG = 60.0
NADIR_HEIGHT = 4.5
SONAR_HEIGHT = 2.4
#: How far behind the bay's front line its sonar hangs (doc 04 section 4.4).
SONAR_SETBACK = {VehicleClass.MOTORBIKE: 1.0, VehicleClass.CAR: 2.25}
#: The car rows' cameras as (position, look-at), from the parent spec section 3.1.
CAR_CAMERAS = {
    "C1": ((36.0, 5.5, -6.25), (28.5, 0.0, -6.25)),
    "C2": ((32.0, 5.5, -6.25), (39.5, 0.0, -6.25)),
}

Vector = tuple[float, float, float]


@dataclass(frozen=True)
class CameraRig:
    zone_id: int
    node_id: str
    position: Vector
    forward: Vector
    #: The up hint Unity's Quaternion.LookRotation takes. For a nadir camera it
    #: is exactly the image's top edge; for an oblique one it is world up.
    up: Vector


@dataclass(frozen=True)
class SonarMount:
    slot_code: str
    node_id: str
    index: int
    position: Vector


def _sub(a: Vector, b: Vector) -> Vector:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _dot(a: Vector, b: Vector) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Vector, b: Vector) -> Vector:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _unit(a: Vector) -> Vector:
    length = math.sqrt(_dot(a, a))
    return (a[0] / length, a[1] / length, a[2] / length)


def aisle_x(zone: ZoneSpec) -> float:
    """The x of the centre line of the aisle the zone's bays open onto."""
    if zone.accepts is VehicleClass.MOTORBIKE:
        return round(zone.origin[0] + MOTO_BAY_DEPTH + MOTO_AISLE / 2, 3)
    west, east = sorted(z.origin[0] for z in ZONES if z.accepts is VehicleClass.CAR)
    return round((west + CAR_BAY_DEPTH + east) / 2, 3)


def camera_rig(zone: ZoneSpec) -> CameraRig:
    if zone.accepts is VehicleClass.MOTORBIKE:
        position = (aisle_x(zone), NADIR_HEIGHT, zone.origin[1] + 2.5)
        return CameraRig(zone.id, zone.node_id, position, (0.0, -1.0, 0.0), (0.0, 0.0, 1.0))
    position, target = CAR_CAMERAS[zone.map_label]
    return CameraRig(zone.id, zone.node_id, position, _unit(_sub(target, position)), (0.0, 1.0, 0.0))


def camera_rigs() -> list[CameraRig]:
    return [camera_rig(zone) for zone in ZONES]


def project(rig: CameraRig, point: Vector) -> tuple[float, float] | None:
    """A world point in normalised image coordinates, origin top-left, as Unity's
    camera renders it: right = up x forward, then up = forward x right, as
    Quaternion.LookRotation builds them. None for a point behind the camera."""
    right = _unit(_cross(rig.up, rig.forward))
    up = _cross(rig.forward, right)
    offset = _sub(point, rig.position)
    depth = _dot(offset, rig.forward)
    if depth <= 0:
        return None
    half_height = math.tan(math.radians(VERTICAL_FOV_DEG) / 2)
    half_width = half_height * IMAGE_WIDTH / IMAGE_HEIGHT
    u = (_dot(offset, right) / depth / half_width + 1) / 2
    v = (1 - _dot(offset, up) / depth / half_height) / 2
    return (u, v)


def bay_polygon(rig: CameraRig, slot: SlotSpec) -> list[list[float]] | None:
    """A bay's corners in its camera's image, rounded to 4 places; None when a
    corner is behind the camera or off the frame."""
    points = []
    for x, z in slot.map_polygon:
        projected = project(rig, (x, 0.0, z))
        if projected is None or not all(0.0 <= value <= 1.0 for value in projected):
            return None
        points.append([round(projected[0], 4), round(projected[1], 4)])
    return points


def elevation_deg(rig: CameraRig, point: Vector) -> float:
    """The angle below horizontal from the camera to a point (doc 04 section 3.5)."""
    horizontal = math.hypot(point[0] - rig.position[0], point[2] - rig.position[2])
    return math.degrees(math.atan2(rig.position[1] - point[1], horizontal))


def sonar_mount(zone: ZoneSpec, slot: SlotSpec) -> SonarMount:
    xs = [p[0] for p in slot.map_polygon]
    zs = [p[1] for p in slot.map_polygon]
    front = min(xs, key=lambda edge: abs(edge - aisle_x(zone)))
    inward = -1.0 if front == max(xs) else 1.0
    x = round(front + inward * SONAR_SETBACK[zone.accepts], 3)
    return SonarMount(
        slot.code, slot.sonar_node_id, slot.sonar_index,
        (x, SONAR_HEIGHT, round((min(zs) + max(zs)) / 2, 3)),
    )


def sonar_mounts() -> list[SonarMount]:
    return [sonar_mount(zone, slot) for zone in ZONES for slot in slots_for(zone)]
```

The `scripts.lot_geometry` import line is longer than 100 columns as written here; let ruff wrap it
(`RUFF check --no-cache --fix`) or wrap it by hand in parentheses.

- [ ] **Step 4: The light-vehicle car mix**

In `platform/backend/scripts/demo_fleet.py`, the car entry of `TYPE_WEIGHTS` becomes:

```python
    #: Light vehicles only: the car bays are one size, 2.5 x 5.0 m (plan 3). The
    #: truck's old 0.04 went to the pickup, which leaves the fleet unchanged.
    VehicleClass.CAR: [
        (VehicleType.SEDAN, 0.40), (VehicleType.SUV_CROSSOVER, 0.25), (VehicleType.HATCHBACK, 0.13),
        (VehicleType.VAN_MINIBUS, 0.08), (VehicleType.PICKUP, 0.10), (VehicleType.OTHER, 0.04),
    ],
```

- [ ] **Step 5: The C# record types**

`sim/unity/Assets/SmartParkingSim/Runtime/Core/LotTypes.cs`:

```csharp
using UnityEngine;

namespace SmartParkingSim.Core
{
    // The shapes LotData.generated.cs fills. Plan coordinates are (x, z) in
    // metres on the lot plan; LotMath maps them to Unity's (x, 0, z).

    public sealed class ZoneData
    {
        public readonly int Id;
        public readonly string Name;
        public readonly string Accepts;
        public readonly string Label;
        public readonly string NodeId;
        public readonly string SonarNodeId;
        /// <summary>x of the centre line of the aisle the zone's bays open onto.</summary>
        public readonly float AisleX;

        public ZoneData(int id, string name, string accepts, string label, string nodeId,
                        string sonarNodeId, float aisleX)
        {
            Id = id; Name = name; Accepts = accepts; Label = label; NodeId = nodeId;
            SonarNodeId = sonarNodeId; AisleX = aisleX;
        }
    }

    public sealed class BayData
    {
        public readonly string Code;
        public readonly int ZoneId;
        public readonly string Accepts;
        public readonly string SonarNodeId;
        public readonly int SonarIndex;
        /// <summary>Four corners in plan metres.</summary>
        public readonly Vector2[] Polygon;

        public BayData(string code, int zoneId, string accepts, string sonarNodeId, int sonarIndex,
                       Vector2[] polygon)
        {
            Code = code; ZoneId = zoneId; Accepts = accepts; SonarNodeId = sonarNodeId;
            SonarIndex = sonarIndex; Polygon = polygon;
        }

        public float MinX => Mathf.Min(Polygon[0].x, Polygon[1].x, Polygon[2].x, Polygon[3].x);
        public float MaxX => Mathf.Max(Polygon[0].x, Polygon[1].x, Polygon[2].x, Polygon[3].x);
        public float MinZ => Mathf.Min(Polygon[0].y, Polygon[1].y, Polygon[2].y, Polygon[3].y);
        public float MaxZ => Mathf.Max(Polygon[0].y, Polygon[1].y, Polygon[2].y, Polygon[3].y);
        public Vector2 Centre => new Vector2((MinX + MaxX) / 2f, (MinZ + MaxZ) / 2f);
    }

    public sealed class GateData
    {
        public readonly string NodeId;
        public readonly string Direction;
        public readonly string Accepts;
        public readonly string Label;
        public readonly float LaneX0;
        public readonly float LaneX1;
        /// <summary>The barrier, at the middle of its lane on the barrier line.</summary>
        public readonly Vector2 Barrier;

        public GateData(string nodeId, string direction, string accepts, string label,
                        float laneX0, float laneX1, Vector2 barrier)
        {
            NodeId = nodeId; Direction = direction; Accepts = accepts; Label = label;
            LaneX0 = laneX0; LaneX1 = laneX1; Barrier = barrier;
        }

        public float LaneWidth => LaneX1 - LaneX0;
    }

    public sealed class FeatureData
    {
        public readonly string Kind;
        public readonly string Label;
        /// <summary>A closed polygon, or for the lane an open path in driving order.</summary>
        public readonly Vector2[] Points;

        public FeatureData(string kind, string label, Vector2[] points)
        {
            Kind = kind; Label = label; Points = points;
        }
    }

    public sealed class NodeData
    {
        public readonly string Id;
        public readonly string Kind;

        public NodeData(string id, string kind)
        {
            Id = id; Kind = kind;
        }
    }

    public sealed class CameraRig
    {
        public readonly int ZoneId;
        public readonly string NodeId;
        public readonly Vector3 Position;
        public readonly Vector3 Forward;
        /// <summary>The up hint for Quaternion.LookRotation.</summary>
        public readonly Vector3 Up;
        public readonly float VerticalFov;
        public readonly int Width;
        public readonly int Height;

        public CameraRig(int zoneId, string nodeId, Vector3 position, Vector3 forward, Vector3 up,
                         float verticalFov, int width, int height)
        {
            ZoneId = zoneId; NodeId = nodeId; Position = position; Forward = forward; Up = up;
            VerticalFov = verticalFov; Width = width; Height = height;
        }
    }

    public sealed class SonarMount
    {
        public readonly string BayCode;
        public readonly string NodeId;
        public readonly int Index;
        public readonly Vector3 Position;

        public SonarMount(string bayCode, string nodeId, int index, Vector3 position)
        {
            BayCode = bayCode; NodeId = nodeId; Index = index; Position = position;
        }
    }

    public sealed class FleetVehicle
    {
        public readonly string TagUid;
        public readonly string PlateNorm;
        public readonly string VehicleClass;
        public readonly string VehicleType;
        public readonly string ColorName;

        public FleetVehicle(string tagUid, string plateNorm, string vehicleClass, string vehicleType,
                            string colorName)
        {
            TagUid = tagUid; PlateNorm = plateNorm; VehicleClass = vehicleClass;
            VehicleType = vehicleType; ColorName = colorName;
        }
    }

    public sealed class Weighted
    {
        public readonly string Value;
        public readonly float Weight;

        public Weighted(string value, float weight)
        {
            Value = value; Weight = weight;
        }
    }

    public sealed class ColorHex
    {
        public readonly string Name;
        public readonly string Hex;

        public ColorHex(string name, string hex)
        {
            Name = name; Hex = hex;
        }
    }
}
```

- [ ] **Step 6: The generator**

`sim/unity/tools/generate_lot_data.py`:

```python
#!/usr/bin/env python3
"""Generate the Unity simulation's lot data from the platform's own sources -
plan 3, spec docs/superpowers/specs/2026-10-05-unity-lot-simulation-3-design.md
section 3.2.

    python sim/unity/tools/generate_lot_data.py           # write
    python sim/unity/tools/generate_lot_data.py --check   # fail on drift (contract gate)

Every position, node id, registered vehicle, mix and topic the simulation uses
comes from platform/backend/scripts (lot_geometry.py, sensor_geometry.py,
demo_fleet.py, and nodes.yaml through gen_nodes), platform/sim/journeys.py and
sp_schemas.topics. Nothing is typed twice.
"""

import argparse
import difflib
import json
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parents[3]
for _path in (
    REPO / "platform" / "sim",
    REPO / "platform" / "shared" / "sp_schemas",
    REPO / "platform" / "backend",
):
    sys.path.insert(0, str(_path))

import journeys  # noqa: E402
from scripts import demo_fleet, lot_geometry, sensor_geometry  # noqa: E402
from scripts.gen_nodes import load_nodes  # noqa: E402
from sp_schemas import topics  # noqa: E402
from sp_schemas.enums import VehicleClass  # noqa: E402

OUTPUT = (
    REPO / "sim" / "unity" / "Assets" / "SmartParkingSim" / "Runtime" / "Generated"
    / "LotData.generated.cs"
)

HEADER = """\
// <auto-generated>
//     Generated by sim/unity/tools/generate_lot_data.py from lot_geometry.py,
//     sensor_geometry.py, demo_fleet.py, nodes.yaml, journeys.py and
//     sp_schemas.topics. DO NOT EDIT: change the source and regenerate, or the
//     simulation stops describing the lot the platform runs.
//
//     Regenerate:  python sim/unity/tools/generate_lot_data.py
// </auto-generated>

using SmartParkingSim.Core;
using UnityEngine;

namespace SmartParkingSim.Generated
{
    public static class LotData
    {"""


def f(value: float) -> str:
    """A C# float literal, rounded to 6 places so arithmetic noise never shows."""
    return f"{round(float(value), 6)!r}f"


def s(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)


def v2(point) -> str:
    return f"new Vector2({f(point[0])}, {f(point[1])})"


def v3(point) -> str:
    return f"new Vector3({f(point[0])}, {f(point[1])}, {f(point[2])})"


def array(type_name: str, name: str, items: list[str]) -> list[str]:
    lines = [f"        public static readonly {type_name}[] {name} =", "        {"]
    lines += [f"            {item}," for item in items]
    lines += ["        };", ""]
    return lines


def render() -> str:
    zones = lot_geometry.ZONES
    lines = [HEADER, f"        public const float BarrierZ = {f(lot_geometry.BARRIER_Z)};", ""]

    lines += array("ZoneData", "Zones", [
        f"new ZoneData({z.id}, {s(z.name)}, {s(z.accepts.value)}, {s(z.map_label)}, "
        f"{s(z.node_id)}, {s(z.sonar_node_id)}, {f(sensor_geometry.aisle_x(z))})"
        for z in zones
    ])
    lines += array("BayData", "Bays", [
        f"new BayData({s(slot.code)}, {z.id}, {s(z.accepts.value)}, {s(slot.sonar_node_id)}, "
        f"{slot.sonar_index}, new[] {{ {', '.join(v2(p) for p in slot.map_polygon)} }})"
        for z in zones for slot in lot_geometry.slots_for(z)
    ])
    lines += array("GateData", "Gates", [
        f"new GateData({s(g.node_id)}, {s(g.direction.value)}, {s(g.accepts.value)}, "
        f"{s(g.label)}, {f(g.lane_x[0])}, {f(g.lane_x[1])}, {v2(g.map_xy)})"
        for g in lot_geometry.GATES
    ])
    lines += array("FeatureData", "Features", [
        f"new FeatureData({s(feature.kind.value)}, {s(feature.label)}, "
        f"new[] {{ {', '.join(v2(p) for p in feature.polygon)} }})"
        for feature in lot_geometry.FEATURES
    ])
    lines += array("NodeData", "Nodes", [
        f"new NodeData({s(node.id)}, {s(node.kind)})" for node in load_nodes()
    ])
    lines += array("CameraRig", "Cameras", [
        f"new CameraRig({rig.zone_id}, {s(rig.node_id)}, {v3(rig.position)}, {v3(rig.forward)}, "
        f"{v3(rig.up)}, {f(sensor_geometry.VERTICAL_FOV_DEG)}, {sensor_geometry.IMAGE_WIDTH}, "
        f"{sensor_geometry.IMAGE_HEIGHT})"
        for rig in sensor_geometry.camera_rigs()
    ])
    lines += array("SonarMount", "SonarMounts", [
        f"new SonarMount({s(m.slot_code)}, {s(m.node_id)}, {m.index}, {v3(m.position)})"
        for m in sensor_geometry.sonar_mounts()
    ])
    lines += array("FleetVehicle", "Fleet", [
        f"new FleetVehicle({s(v.tag_uid)}, {s(v.plate_norm)}, {s(v.vehicle_class.value)}, "
        f"{s(v.vehicle_type.value)}, {s(v.color_name.value)})"
        for v in demo_fleet.FLEET
    ])
    for name, vehicle_class in (("CarTypeMix", VehicleClass.CAR), ("MotorbikeTypeMix", VehicleClass.MOTORBIKE)):
        lines += array("Weighted", name, [
            f"new Weighted({s(t.value)}, {f(w)})" for t, w in demo_fleet.TYPE_WEIGHTS[vehicle_class]
        ])
    lines += array("Weighted", "ColorMix", [
        f"new Weighted({s(c.value)}, {f(w)})" for c, w in demo_fleet.COLOR_WEIGHTS
    ])
    lines += array("ColorHex", "ColorHexes", [
        f"new ColorHex({s(c.value)}, {s(hexcode)})" for c, hexcode in demo_fleet.COLOR_HEX.items()
    ])
    lines += array("string", "Provinces", [s(p) for p in demo_fleet.PROVINCES])
    lines.append(f"        public const string Series = {s(demo_fleet.SERIES)};")
    lines.append("")

    moto, car = VehicleClass.MOTORBIKE, VehicleClass.CAR
    mix = [
        ("float", "MotorbikeArrivalMeanS", f(journeys.ARRIVAL_MEAN_S[moto])),
        ("float", "CarArrivalMeanS", f(journeys.ARRIVAL_MEAN_S[car])),
        ("float", "MotorbikeDwellMinS", f(journeys.DWELL_S[moto][0])),
        ("float", "MotorbikeDwellMaxS", f(journeys.DWELL_S[moto][1])),
        ("float", "CarDwellMinS", f(journeys.DWELL_S[car][0])),
        ("float", "CarDwellMaxS", f(journeys.DWELL_S[car][1])),
        ("float", "EntryTapMinS", f(journeys.ENTRY_TAP_AFTER_S[0])),
        ("float", "EntryTapMaxS", f(journeys.ENTRY_TAP_AFTER_S[1])),
        ("float", "ExitTapMinS", f(journeys.EXIT_TAP_AFTER_S[0])),
        ("float", "ExitTapMaxS", f(journeys.EXIT_TAP_AFTER_S[1])),
        ("float", "EntryOpenTimeoutS", f(journeys.ENTRY_OPEN_TIMEOUT_S)),
        ("float", "ExitHoldTimeoutS", f(journeys.EXIT_HOLD_TIMEOUT_S)),
        ("float", "DefaultAutoCloseS", f(journeys.DEFAULT_AUTO_CLOSE_S)),
        ("float", "CardRestS", f(journeys.CARD_REST_S)),
        ("int", "GuestCardCount", str(journeys.GUEST_CARD_COUNT)),
        ("float", "FleetShare", f(journeys.FLEET_SHARE)),
        ("float", "EntryReadFailure", f(journeys.ENTRY_READ_FAILURE)),
        ("float", "TagOnOtherVehicle", f(journeys.TAG_ON_OTHER_VEHICLE)),
        ("float", "ExitPlateMismatch", f(journeys.EXIT_PLATE_MISMATCH)),
    ]
    lines += ["        /// <summary>The demo mix, from platform/sim/journeys.py.</summary>",
              "        public static class Mix", "        {"]
    lines += [f"            public const {kind} {name} = {value};" for kind, name, value in mix]
    lines += ["        }", ""]

    templates = [
        ("GateEvent", topics.GATE_EVENT), ("GateCard", topics.GATE_CARD),
        ("GateStatus", topics.GATE_STATUS), ("GateCmd", topics.GATE_CMD),
        ("ZoneSlots", topics.ZONE_SLOTS), ("ZoneConfig", topics.ZONE_CONFIG),
        ("SensorReadings", topics.SENSOR_READINGS), ("NodeHealth", topics.NODE_HEALTH),
        ("NodeCmd", topics.NODE_CMD),
    ]
    lines += ["        /// <summary>Topic templates, from sp_schemas.topics.</summary>",
              "        public static class Topics", "        {"]
    lines += [f"            public const string {name} = {s(value)};" for name, value in templates]
    lines += ["        }", "    }", "}", ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Exit non-zero if the file would change.")
    args = parser.parse_args()
    text = render()
    if args.check:
        current = OUTPUT.read_text(encoding="utf-8") if OUTPUT.exists() else ""
        if current == text:
            print(f"{OUTPUT.name} is up to date")
            return 0
        sys.stdout.writelines(difflib.unified_diff(
            current.splitlines(keepends=True), text.splitlines(keepends=True),
            "committed", "generated",
        ))
        print(f"\n{OUTPUT.name} is out of date: run python sim/unity/tools/generate_lot_data.py")
        return 1
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {OUTPUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

Write the file:

```bash
D:/SmartParkingLot/platform/.venv/Scripts/python.exe D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/sim/unity/tools/generate_lot_data.py
```

Open the result and check it by eye: 7 zones, 60 bays, 4 gates, 15 nodes, 7 cameras, 60 sonar mounts,
45 fleet vehicles, no `"truck"`, and `BarrierZ = 29.0f`.

- [ ] **Step 7: The EditMode test of the generated data**

`sim/unity/Assets/SmartParkingSim/Tests/EditMode/LotDataTests.cs`:

```csharp
using System.Linq;
using NUnit.Framework;
using SmartParkingSim.Generated;

namespace SmartParkingSim.Tests
{
    public class LotDataTests
    {
        [Test]
        public void The_lot_is_sixty_bays_in_seven_zones()
        {
            Assert.AreEqual(60, LotData.Bays.Length);
            Assert.AreEqual(50, LotData.Bays.Count(b => b.Accepts == "motorbike"));
            Assert.AreEqual(10, LotData.Bays.Count(b => b.Accepts == "car"));
            Assert.AreEqual(7, LotData.Zones.Length);
            Assert.AreEqual(7, LotData.Cameras.Length);
            Assert.AreEqual(4, LotData.Gates.Length);
        }

        [Test]
        public void Fourteen_of_the_fifteen_nodes_are_simulated()
        {
            Assert.AreEqual(15, LotData.Nodes.Length);
            Assert.AreEqual(14, LotData.Nodes.Count(n => n.Kind != "board"));
        }

        [Test]
        public void Every_bay_has_one_sonar_inside_it()
        {
            Assert.AreEqual(60, LotData.SonarMounts.Length);
            foreach (var bay in LotData.Bays)
            {
                var mount = LotData.SonarMounts.Single(m => m.BayCode == bay.Code);
                Assert.AreEqual(bay.SonarNodeId, mount.NodeId, bay.Code);
                Assert.AreEqual(bay.SonarIndex, mount.Index, bay.Code);
                Assert.That(mount.Position.x, Is.InRange(bay.MinX, bay.MaxX), bay.Code);
                Assert.That(mount.Position.z, Is.InRange(bay.MinZ, bay.MaxZ), bay.Code);
                Assert.AreEqual(2.4f, mount.Position.y, 1e-4f, bay.Code);
            }
        }

        [Test]
        public void The_cars_are_light_vehicles_only()
        {
            Assert.IsFalse(LotData.CarTypeMix.Any(w => w.Value == "truck"));
            Assert.IsFalse(LotData.Fleet.Any(v => v.VehicleType == "truck"));
        }

        [Test]
        public void Topic_templates_carry_their_placeholders()
        {
            StringAssert.Contains("{gate_id}", LotData.Topics.GateEvent);
            StringAssert.Contains("{zone_id}", LotData.Topics.ZoneSlots);
            StringAssert.Contains("{node_id}", LotData.Topics.NodeHealth);
        }
    }
}
```

- [ ] **Step 8: The contract gate and the workflow**

In `platform/check.py`, beside `CSHARP_DTOS`:

```python
LOT_DATA = REPO / "sim" / "unity" / "tools" / "generate_lot_data.py"
```

In `gate_contract`, after the `dtos = run(...)` call:

```python
    lot_data = run(
        [sys.executable, LOT_DATA, "--check"], REPO, python_env(BACKEND, SP_SCHEMAS)
    )
```

and its docstring says "Five drift checks" and names the Unity lot data; the return becomes
`return schemas and dtos and lot_data and acl and types`.

In `.github/workflows/contract.yml`, after the step `Unity DTOs match the schemas`:

```yaml
      - name: Unity lot data matches the platform
        run: pip install pyyaml && python sim/unity/tools/generate_lot_data.py --check
```

- [ ] **Step 9: Run the gates**

Run: `RUFF check --no-cache --fix D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/platform/backend/scripts/sensor_geometry.py D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/platform/backend/scripts/demo_fleet.py D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/platform/backend/tests/test_sensor_geometry.py D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/platform/backend/tests/test_generate_lot_data.py D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/platform/backend/tests/test_demo_fleet.py`

Run: `CHECK --only lint,backend-tests,contract,unity`
Expected: all pass. `backend-tests`: 579 passed (567 + 6 sensor geometry + 4 generator + 2 fleet),
82 skipped. `unity`: 6 passed (1 smoke + 5 lot data).

- [ ] **Step 10: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3 add platform/backend/scripts/sensor_geometry.py platform/backend/scripts/demo_fleet.py platform/backend/tests/test_sensor_geometry.py platform/backend/tests/test_generate_lot_data.py platform/backend/tests/test_demo_fleet.py platform/check.py .github/workflows/contract.yml sim/unity/tools/generate_lot_data.py sim/unity/Assets/SmartParkingSim
```
```bash
git -C D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3 commit -m "feat: the Unity lot data is generated from the platform's lot, nodes, fleet, mix and topics" -m "Plan 3 task 2 (spec 2026-10-05 section 3). sensor_geometry.py derives the camera rigs and sonar mounts from the bays by doc 04's rules and tests its figures; generate_lot_data.py writes LotData.generated.cs and is checked in the contract gate; the car mix is light vehicles only, with the fleet unchanged." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 3: The core

Spec §2 (settings and secrets), §3.2 (coordinates), §5.1–§5.3 (the shared filter and the publishing
policy). The 2026-09-08 `SlotFilter`, `Uuid7` and `SimRandom` carry over with tests.

**Files** (all under `sim/unity/Assets/SmartParkingSim/`):
- Create: `Runtime/Core/LotMath.cs`, `Runtime/Core/Plates.cs`, `Runtime/Core/Draws.cs`,
  `Runtime/Core/SimRandom.cs`, `Runtime/Core/Uuid7.cs`, `Runtime/Core/SimConfig.cs`,
  `Runtime/Core/LocalSettings.cs`, `Runtime/Core/SimServices.cs`, `Runtime/Core/MqttTopics.cs`
- Create: `Runtime/Sensors/SlotFilter.cs`, `Runtime/Sensors/EmissionPolicy.cs`
- Test: `Tests/EditMode/CoreTests.cs`, `Tests/EditMode/SlotFilterTests.cs`

**Interfaces:**
- Consumes: `LotData` and the `LotTypes` records (Task 2); the DTOs' `SlotState` constants (Task 1).
- Produces (later tasks use exactly these):
  - `LotMath.ToWorld(Vector2 plan, float y = 0f) -> Vector3`, `LotMath.ToPlan(Vector3) -> Vector2`,
    `LotMath.Contains(Vector2[] polygon, Vector2 point) -> bool`.
  - `Plates.Format(string plateNorm) -> string`, `Plates.Random(string vehicleClass, SimRandom rng) -> string`.
  - `Draws.Pick(IReadOnlyList<Weighted>, SimRandom) -> string`, `Draws.VehicleType(string vehicleClass, SimRandom)`,
    `Draws.Colour(SimRandom)`, `Draws.Hex(string colorName) -> string`.
  - `SimRandom(int seed)`: `NextDouble()`, `Range(float, float)`, `Range(int, int)` (max exclusive),
    `Chance(float)`, `Pick<T>(IReadOnlyList<T>)`, `Gaussian(float mean, float sigma)`, `Exponential(float mean)`.
  - `Uuid7.NewString() -> string`.
  - `SimConfig` (serialisable class; fields below) and `SimConfig.Acceptance()`.
  - `LocalSettings.Load(string projectRoot)`, `LocalSettings.Parse(string json, Func<string, string> environment)`,
    fields `MqttHost`, `MqttPort`, `ApiUrl`, `MqttPassword`, `SimControlToken`, `OperatorUsername`,
    `OperatorPassword`, `Profile` (`"acceptance"` picks `SimConfig.Acceptance()`), `ApplyTo(SimConfig)`.
  - `ISimBridge` (`Publish(nodeId, topic, payload, qos = 1, retain = false)`, `On(topicFilter, handler)`,
    `IsNodeUp(nodeId)`), `RecordingBridge : ISimBridge` (its `Published` list), and `SimServices.Bridge`,
    `SimServices.Config`, `SimServices.Now` (UTC `DateTime`).
  - `MqttTopics.GateEvent(gateId)`, `GateCard`, `GateStatus`, `GateCmd`, `ZoneSlots(int zoneId)`,
    `ZoneConfig(int zoneId)`, `SensorReadings(nodeId)`, `NodeHealth(nodeId)`, `NodeCmd(nodeId)`,
    `MqttTopics.Matches(string filter, string topic) -> bool`.
  - `SlotFilter(int n, int m)`: `State`, `Offer(string candidate) -> bool`, `ForceUnknown() -> bool`,
    `SlotFilter.HoldCandidate` (null), `CandidateFromFillRatio(float fill, float tOccupied, float tFree)`,
    `CandidateFromDistance(float? distanceM, float mountHeight, float occupiedMargin, float freeMargin)`.
  - `EmissionPolicy(double keepAliveS)`: `ShouldPublish(string key, bool changed, double now) -> bool`,
    `Forget(string key)`.

- [ ] **Step 1: Write the failing tests**

`sim/unity/Assets/SmartParkingSim/Tests/EditMode/SlotFilterTests.cs`:

```csharp
using NUnit.Framework;
using SmartParkingSim.Bridge;
using SmartParkingSim.Sensors;

namespace SmartParkingSim.Tests
{
    /// <summary>
    /// FR-5.4's 2-of-3 confirmation and the 0.45 / 0.25 dead band, and doc 04
    /// section 4.5's 1.90 m threshold. One filter serves both sources.
    /// </summary>
    public class SlotFilterTests
    {
        private const string O = SlotState.Occupied;
        private const string F = SlotState.Free;
        private const string Hold = SlotFilter.HoldCandidate;

        private static string[] Run(params string[] candidates)
        {
            var filter = new SlotFilter(2, 3);
            var states = new string[candidates.Length];
            for (int i = 0; i < candidates.Length; i++)
            {
                filter.Offer(candidates[i]);
                states[i] = filter.State;
            }
            return states;
        }

        [Test]
        public void It_starts_unknown_and_confirms_on_the_second_agreeing_sweep()
        {
            CollectionAssert.AreEqual(new[] { SlotState.Unknown, O }, Run(O, O));
        }

        [Test]
        public void Two_of_the_last_three_confirm_even_with_one_disagreement_between()
        {
            CollectionAssert.AreEqual(new[] { SlotState.Unknown, SlotState.Unknown, O }, Run(O, F, O));
        }

        [Test]
        public void One_contrary_reading_does_not_flip_a_confirmed_state()
        {
            CollectionAssert.AreEqual(new[] { SlotState.Unknown, F, F, F }, Run(F, F, O, F));
        }

        [Test]
        public void A_hold_neither_confirms_nor_contradicts()
        {
            CollectionAssert.AreEqual(
                new[] { SlotState.Unknown, SlotState.Unknown, SlotState.Unknown, O },
                Run(O, Hold, Hold, O));
        }

        [Test]
        public void Forcing_unknown_clears_the_window()
        {
            var filter = new SlotFilter(2, 3);
            filter.Offer(O);
            filter.Offer(O);
            Assert.IsTrue(filter.ForceUnknown());
            Assert.AreEqual(SlotState.Unknown, filter.State);
            Assert.IsFalse(filter.Offer(O));
            Assert.IsTrue(filter.Offer(O));
        }

        [TestCase(0.45f, O)]
        [TestCase(0.44f, Hold)]
        [TestCase(0.26f, Hold)]
        [TestCase(0.25f, F)]
        public void The_fill_ratio_dead_band(float fill, string expected)
        {
            Assert.AreEqual(expected, SlotFilter.CandidateFromFillRatio(fill, 0.45f, 0.25f));
        }

        [Test]
        public void Occupied_below_1_90_m_free_from_1_90_m_and_no_echo_holds()
        {
            Assert.AreEqual(O, SlotFilter.CandidateFromDistance(1.85f, 2.4f, 0.5f, 0.5f));
            Assert.AreEqual(F, SlotFilter.CandidateFromDistance(1.95f, 2.4f, 0.5f, 0.5f));
            Assert.AreEqual(Hold, SlotFilter.CandidateFromDistance(1.95f, 2.4f, 0.5f, 0.4f),
                "a larger free margin opens a hold band");
            Assert.AreEqual(Hold, SlotFilter.CandidateFromDistance(null, 2.4f, 0.5f, 0.5f));
        }
    }
}
```

`sim/unity/Assets/SmartParkingSim/Tests/EditMode/CoreTests.cs`:

```csharp
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;
using NUnit.Framework;
using SmartParkingSim.Core;
using SmartParkingSim.Generated;
using SmartParkingSim.Sensors;
using UnityEngine;

namespace SmartParkingSim.Tests
{
    public class CoreTests
    {
        [Test]
        public void Plan_coordinates_map_to_the_ground_plane()
        {
            Assert.AreEqual(new Vector3(3.45f, 0f, -2.5f), LotMath.ToWorld(new Vector2(3.45f, -2.5f)));
            Assert.AreEqual(new Vector2(3.45f, -2.5f), LotMath.ToPlan(new Vector3(3.45f, 9f, -2.5f)));
            var square = new[] { new Vector2(0, 0), new Vector2(1, 0), new Vector2(1, 1), new Vector2(0, 1) };
            Assert.IsTrue(LotMath.Contains(square, new Vector2(0.5f, 0.5f)));
            Assert.IsFalse(LotMath.Contains(square, new Vector2(1.5f, 0.5f)));
        }

        [TestCase("51AB12345", "51AB-123.45")]
        [TestCase("51K12345", "51K-123.45")]
        [TestCase("51AB1234", "51AB-1234")]
        [TestCase("51K1234", "51K-1234")]
        [TestCase("59F123456", "59F1-234.56")]
        [TestCase("NOTAPLATE", "NOTAPLATE")]
        public void Plates_display_as_sp_schemas_formats_them(string norm, string display)
        {
            Assert.AreEqual(display, Plates.Format(norm));
        }

        [Test]
        public void Random_plates_follow_their_class()
        {
            var rng = new SimRandom(7);
            for (int i = 0; i < 50; i++)
            {
                string car = Plates.Random("car", rng);
                string moto = Plates.Random("motorbike", rng);
                StringAssert.IsMatch(@"^(59|51)[A-Z]\d{5}$", car);
                StringAssert.IsMatch(@"^(59|51)[A-Z][1-9]\d{5}$", moto);
            }
        }

        [Test]
        public void Draws_follow_the_weights_and_never_give_a_truck()
        {
            var rng = new SimRandom(11);
            var cars = Enumerable.Range(0, 2000).Select(_ => Draws.VehicleType("car", rng)).ToList();
            Assert.IsFalse(cars.Contains("truck"));
            int sedans = cars.Count(t => t == "sedan");
            Assert.That(sedans, Is.InRange(700, 900), "sedan is 40 % of the car mix");
            Assert.AreEqual("#F2F4F7", Draws.Hex("white"));
        }

        [Test]
        public void Uuid7_is_a_version_7_uuid_and_unique()
        {
            var ids = new HashSet<string>();
            for (int i = 0; i < 100; i++) Assert.IsTrue(ids.Add(Uuid7.NewString()));
            foreach (string id in ids)
                StringAssert.IsMatch("^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$", id);
        }

        [Test]
        public void SimRandom_is_reproducible()
        {
            var a = new SimRandom(42);
            var b = new SimRandom(42);
            for (int i = 0; i < 10; i++) Assert.AreEqual(a.Exponential(12f), b.Exponential(12f));
        }

        [Test]
        public void The_config_defaults_come_from_the_generated_mix()
        {
            var config = new SimConfig();
            Assert.AreEqual(LotData.Mix.CarArrivalMeanS, config.carArrivalMeanS);
            Assert.AreEqual(LotData.Mix.ExitPlateMismatch, config.exitPlateMismatch);
            var acceptance = SimConfig.Acceptance();
            Assert.AreEqual(20f, acceptance.carArrivalMeanS);
            Assert.AreEqual(0.10f, acceptance.exitPlateMismatch, 1e-6f);
            Assert.AreEqual(0.25f, acceptance.tagOnOtherVehicle, 1e-6f);
        }

        [Test]
        public void Local_settings_take_the_file_then_the_environment_and_never_print_a_secret()
        {
            var environment = new Dictionary<string, string> { ["SPL_MQTT_PORT"] = "41883" };
            LocalSettings settings = LocalSettings.Parse(
                "{\"mqtt_host\": \"127.0.0.1\", \"mqtt_port\": 1883, \"mqtt_password\": \"pw-123456\"}",
                name => environment.TryGetValue(name, out string value) ? value : null);
            Assert.AreEqual("127.0.0.1", settings.MqttHost);
            Assert.AreEqual(41883, settings.MqttPort);
            Assert.AreEqual("pw-123456", settings.MqttPassword);
            StringAssert.DoesNotContain("pw-123456", settings.ToString());
            Assert.IsNull(settings.Profile);
            Assert.AreEqual("acceptance", LocalSettings.Parse("{}", name => name == "SPL_PROFILE" ? "acceptance" : null).Profile);

            var config = new SimConfig();
            settings.ApplyTo(config);
            Assert.AreEqual("127.0.0.1", config.mqttHost);
            Assert.AreEqual(41883, config.mqttPort);
        }

        [Test]
        public void Topics_fill_their_templates_and_filters_match()
        {
            Assert.AreEqual("spl/v1/gate/gate-moto-in/event", MqttTopics.GateEvent("gate-moto-in"));
            Assert.AreEqual("spl/v1/zone/1/config", MqttTopics.ZoneConfig(1));
            Assert.AreEqual("spl/v1/sensor/sonar-m1/readings", MqttTopics.SensorReadings("sonar-m1"));
            Assert.IsTrue(MqttTopics.Matches("spl/v1/node/+/health", "spl/v1/node/zone-m-1/health"));
            Assert.IsTrue(MqttTopics.Matches("spl/v1/#", "spl/v1/zone/1/config"));
            Assert.IsFalse(MqttTopics.Matches("spl/v1/node/+/health", "spl/v1/node/zone-m-1/cmd"));
        }

        [Test]
        public void A_source_publishes_on_change_and_on_its_keep_alive()
        {
            var policy = new EmissionPolicy(60.0);
            Assert.IsTrue(policy.ShouldPublish("M1-01", changed: false, now: 0.0), "first ever");
            Assert.IsFalse(policy.ShouldPublish("M1-01", changed: false, now: 30.0));
            Assert.IsTrue(policy.ShouldPublish("M1-01", changed: true, now: 31.0));
            Assert.IsFalse(policy.ShouldPublish("M1-01", changed: false, now: 90.0));
            Assert.IsTrue(policy.ShouldPublish("M1-01", changed: false, now: 91.0), "keep-alive");
            policy.Forget("M1-01");
            Assert.IsTrue(policy.ShouldPublish("M1-01", changed: false, now: 92.0), "after a dropout");
        }

        [Test]
        public void The_recording_bridge_keeps_what_was_published()
        {
            var bridge = new RecordingBridge();
            bridge.Publish("sonar-m1", "spl/v1/sensor/sonar-m1/readings", new object(), qos: 0);
            Assert.AreEqual(1, bridge.Published.Count);
            Assert.AreEqual("sonar-m1", bridge.Published[0].NodeId);
            Assert.IsTrue(bridge.IsNodeUp("sonar-m1"));
        }
    }
}
```

- [ ] **Step 2: Run them to see them fail**

Run: `CHECK --only unity`
Expected: FAIL — the test assembly does not compile (`SlotFilter`, `LotMath` and the rest do not
exist). The log tail shows `error CS0246`.

- [ ] **Step 3: Carry over `SimRandom`, `Uuid7` and `SlotFilter`**

`Runtime/Core/SimRandom.cs` and `Runtime/Core/Uuid7.cs` are the 2026-09-08 files unchanged, from git:

```bash
git -C D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3 show eedfd1a:sim/unity/Assets/SmartParkingSim/Scripts/Core/SimRandom.cs
```
```bash
git -C D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3 show eedfd1a:sim/unity/Assets/SmartParkingSim/Scripts/Core/Uuid7.cs
```

Write each output to its new path as it is (namespace `SmartParkingSim.Core` already).

`Runtime/Sensors/SlotFilter.cs` is the 2026-09-08 file
(`git -C D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3 show eedfd1a:sim/unity/Assets/SmartParkingSim/Scripts/Sensors/SlotFilter.cs`)
with one change. Doc 04 section 4.5's rule is "occupied below H − 0.50, else free", so with
`freeMargin == occupiedMargin` (the default, Step 4) there must be no hold band. The old method
returned a hold at exactly the free threshold. Replace the whole `CandidateFromDistance` method,
summary included, with:

```csharp
        /// <summary>
        /// Ultrasonic candidate from a filtered distance, in metres. Doc 04 section
        /// 4.5: occupied when d &lt; H − occupiedMargin, free from H − freeMargin
        /// up. A smaller freeMargin opens a hold band between the two; the default
        /// makes them equal, as the doc has it.
        /// </summary>
        public static string CandidateFromDistance(
            float? distanceM, float mountHeight, float occupiedMargin, float freeMargin)
        {
            if (!distanceM.HasValue) return HoldCandidate;   // no echo this sweep
            if (distanceM.Value < mountHeight - occupiedMargin) return SlotState.Occupied;
            if (distanceM.Value >= mountHeight - freeMargin) return SlotState.Free;
            return HoldCandidate;
        }
```

- [ ] **Step 4: Write the rest of the core**

`Runtime/Core/LotMath.cs`:

```csharp
using UnityEngine;

namespace SmartParkingSim.Core
{
    /// <summary>
    /// The lot plan's (x, z) in metres is Unity's world (x, 0, z), with +y up
    /// (spec 2026-10-05 section 3.2). This is the one place that says so.
    /// </summary>
    public static class LotMath
    {
        public static Vector3 ToWorld(Vector2 plan, float y = 0f) => new Vector3(plan.x, y, plan.y);

        public static Vector2 ToPlan(Vector3 world) => new Vector2(world.x, world.z);

        /// <summary>Even-odd test of a point against a closed polygon.</summary>
        public static bool Contains(Vector2[] polygon, Vector2 point)
        {
            bool inside = false;
            for (int i = 0, j = polygon.Length - 1; i < polygon.Length; j = i++)
            {
                Vector2 a = polygon[i], b = polygon[j];
                if (a.y > point.y == b.y > point.y) continue;
                float crossX = (b.x - a.x) * (point.y - a.y) / (b.y - a.y) + a.x;
                if (point.x < crossX) inside = !inside;
            }
            return inside;
        }
    }
}
```

`Runtime/Core/Plates.cs`:

```csharp
using System.Text.RegularExpressions;
using SmartParkingSim.Generated;

namespace SmartParkingSim.Core
{
    /// <summary>
    /// Plates as sp_schemas.plate and demo_fleet make them: the display form from
    /// the normalised one, and a random plate in its class's format (a car's
    /// series is one letter, a motorbike's a letter and a digit).
    /// </summary>
    public static class Plates
    {
        private static readonly Regex PlateRe = new Regex(@"^(\d{2})([A-Z][A-Z0-9]??)(\d{4,5})$");

        public static string Format(string plateNorm)
        {
            if (string.IsNullOrEmpty(plateNorm)) return null;
            Match match = PlateRe.Match(plateNorm);
            if (!match.Success) return plateNorm;
            string digits = match.Groups[3].Value;
            string tail = digits.Length == 5 ? $"{digits.Substring(0, 3)}.{digits.Substring(3)}" : digits;
            return $"{match.Groups[1].Value}{match.Groups[2].Value}-{tail}";
        }

        public static string Random(string vehicleClass, SimRandom rng)
        {
            string province = rng.Pick(LotData.Provinces);
            char letter = LotData.Series[rng.Range(0, LotData.Series.Length)];
            int digits = rng.Range(10000, 100000);
            return vehicleClass == "motorbike"
                ? $"{province}{letter}{rng.Range(1, 10)}{digits}"
                : $"{province}{letter}{digits}";
        }
    }
}
```

`Runtime/Core/Draws.cs`:

```csharp
using System.Collections.Generic;
using SmartParkingSim.Generated;

namespace SmartParkingSim.Core
{
    /// <summary>Weighted draws from the generated demo mixes, as demo_fleet.weighted does them.</summary>
    public static class Draws
    {
        public static string Pick(IReadOnlyList<Weighted> options, SimRandom rng)
        {
            float total = 0f;
            foreach (Weighted option in options) total += option.Weight;
            double pick = rng.NextDouble() * total;
            foreach (Weighted option in options)
            {
                pick -= option.Weight;
                if (pick <= 0) return option.Value;
            }
            return options[options.Count - 1].Value;
        }

        public static string VehicleType(string vehicleClass, SimRandom rng) =>
            Pick(vehicleClass == "motorbike" ? LotData.MotorbikeTypeMix : LotData.CarTypeMix, rng);

        public static string Colour(SimRandom rng) => Pick(LotData.ColorMix, rng);

        public static string Hex(string colorName)
        {
            foreach (ColorHex entry in LotData.ColorHexes)
            {
                if (entry.Name == colorName) return entry.Hex;
            }
            return "#94A3B8";
        }
    }
}
```

`Runtime/Core/SimConfig.cs`:

```csharp
using System;
using SmartParkingSim.Generated;
using UnityEngine;

namespace SmartParkingSim.Core
{
    /// <summary>
    /// Every tunable, with the rule each implements. The traffic defaults are the
    /// generated mix (journeys.py); the obstacle and dropout timings are the
    /// mock's (mock_publisher.py); the sensor figures are doc 04's.
    /// Addresses come from LocalSettings, never from here, on a real run.
    /// </summary>
    [Serializable]
    public sealed class SimConfig
    {
        [Header("Run")]
        public int randomSeed = 20261005;

        [Header("Traffic (journeys.py)")]
        public float motorbikeArrivalMeanS = LotData.Mix.MotorbikeArrivalMeanS;
        public float carArrivalMeanS = LotData.Mix.CarArrivalMeanS;
        public float fleetShare = LotData.Mix.FleetShare;
        public float entryReadFailure = LotData.Mix.EntryReadFailure;
        public float tagOnOtherVehicle = LotData.Mix.TagOnOtherVehicle;
        public float exitPlateMismatch = LotData.Mix.ExitPlateMismatch;

        [Header("Driving")]
        public float carRoadSpeed = 4f;
        public float carAisleSpeed = 1.5f;
        public float motorbikeRoadSpeed = 3.5f;
        public float motorbikeAisleSpeed = 1.5f;
        /// <summary>Walking pace for the last 2 m into a motorbike bay (parent spec section 9).</summary>
        public float pushSpeed = 1.2f;
        public float carGap = 2f;
        public float motorbikeGap = 1f;
        /// <summary>FR-1.1: presence stable this long before the capture.</summary>
        public float presenceStableS = 0.3f;

        [Header("Obstacles and dropouts (mock_publisher.py)")]
        public bool enableObstacles = true;
        public float obstacleEveryMinS = 300f;
        public float obstacleEveryMaxS = 600f;
        public float obstacleForMinS = 120f;
        public float obstacleForMaxS = 300f;
        public bool enableDropouts = true;
        public float dropoutEveryMinS = 240f;
        public float dropoutEveryMaxS = 420f;
        public float dropoutForMinS = 40f;
        public float dropoutForMaxS = 70f;

        [Header("Sonar (doc 04 sections 4.4-4.5)")]
        public float sonarBeamAngleDeg = 30f;
        public float sonarPingIntervalS = 0.06f;
        public int sonarPingsPerSensor = 5;
        public float sonarMinRange = 0.05f;
        public float sonarMaxRange = 4.0f;
        public float sonarNoiseSigma = 0.008f;
        public float sonarDropoutProbability = 0.02f;
        public float sonarScatterAngleDeg = 30f;
        public float sonarScatterProbability = 0.5f;
        public float sonarMountHeight = 2.4f;
        public float sonarOccupiedMargin = 0.5f;
        public float sonarFreeMargin = 0.5f;
        /// <summary>Publish every sweep instead of on change plus keep-alive (short experiments).</summary>
        public bool sonarPublishEverySweep = false;

        [Header("Camera (FR-5.3, FR-5.4)")]
        public float tOccupied = 0.45f;
        public float tFree = 0.25f;
        public float zoneTickS = 3f;
        public int confirmN = 2;
        public int confirmM = 3;
        public float frameHealthMinBrightness = 0.05f;
        /// <summary>A zone whose lens is "covered", to exercise frame health; 0 for none.</summary>
        public int coveredZoneId = 0;

        [Header("Publishing (doc 06 sections 4.3, 5)")]
        public float keepAliveS = 60f;
        public float heartbeatS = 5f;

        [Header("Platform")]
        public string mqttHost = "localhost";
        public int mqttPort = 1883;
        public string apiUrl = "http://localhost:8000";
        public int snapshotPort = 8099;
        public float guardListenS = 8f;
        public float seedCheckS = 10f;

        /// <summary>
        /// The acceptance run's profile (spec section 9.2): cars every 20 s so the
        /// car class fills and a LOT_FULL refusal happens, a 10 % exit mismatch
        /// rate so a hold happens within the run, and a 25 % tag-on-another-vehicle
        /// rate among fleet arrivals so a tag_vehicle_mismatch alert does too (at
        /// the demo's 5 % one is missing from about one 20-minute run in ten).
        /// </summary>
        public static SimConfig Acceptance()
        {
            var config = new SimConfig { carArrivalMeanS = 20f, exitPlateMismatch = 0.10f, tagOnOtherVehicle = 0.25f };
            return config;
        }
    }
}
```

`Runtime/Core/LocalSettings.cs`:

```csharp
using System;
using System.IO;
using Newtonsoft.Json;

namespace SmartParkingSim.Core
{
    /// <summary>
    /// The machine-local settings: the broker and API addresses and the
    /// secrets. Read from sim/unity/UserSettings/SplLocal.json (git-ignored),
    /// with SPL_* environment variables winning. Never logged: ToString masks
    /// every secret.
    /// </summary>
    public sealed class LocalSettings
    {
        public string MqttHost;
        public int? MqttPort;
        public string ApiUrl;
        public string MqttPassword;
        public string SimControlToken;
        public string OperatorUsername;
        public string OperatorPassword;
        /// <summary>"acceptance" picks SimConfig.Acceptance(); anything else, the scene's config.</summary>
        public string Profile;

        private sealed class FileShape
        {
            [JsonProperty("mqtt_host")] public string MqttHost = null;
            [JsonProperty("mqtt_port")] public int? MqttPort = null;
            [JsonProperty("api_url")] public string ApiUrl = null;
            [JsonProperty("mqtt_password")] public string MqttPassword = null;
            [JsonProperty("sim_control_token")] public string SimControlToken = null;
            [JsonProperty("operator_username")] public string OperatorUsername = null;
            [JsonProperty("operator_password")] public string OperatorPassword = null;
            [JsonProperty("profile")] public string Profile = null;
        }

        public static LocalSettings Load(string projectRoot)
        {
            string path = Path.Combine(projectRoot, "UserSettings", "SplLocal.json");
            string json = File.Exists(path) ? File.ReadAllText(path) : "{}";
            return Parse(json, Environment.GetEnvironmentVariable);
        }

        public static LocalSettings Parse(string json, Func<string, string> environment)
        {
            FileShape file = JsonConvert.DeserializeObject<FileShape>(json) ?? new FileShape();
            var settings = new LocalSettings
            {
                MqttHost = environment("SPL_MQTT_HOST") ?? file.MqttHost,
                MqttPort = int.TryParse(environment("SPL_MQTT_PORT"), out int port) ? port : file.MqttPort,
                ApiUrl = environment("SPL_API_URL") ?? file.ApiUrl,
                MqttPassword = environment("SPL_MQTT_PASSWORD") ?? file.MqttPassword,
                SimControlToken = environment("SPL_SIM_CONTROL_TOKEN") ?? file.SimControlToken,
                OperatorUsername = environment("SPL_OPERATOR_USERNAME") ?? file.OperatorUsername,
                OperatorPassword = environment("SPL_OPERATOR_PASSWORD") ?? file.OperatorPassword,
                Profile = environment("SPL_PROFILE") ?? file.Profile,
            };
            return settings;
        }

        public void ApplyTo(SimConfig config)
        {
            if (!string.IsNullOrEmpty(MqttHost)) config.mqttHost = MqttHost;
            if (MqttPort.HasValue) config.mqttPort = MqttPort.Value;
            if (!string.IsNullOrEmpty(ApiUrl)) config.apiUrl = ApiUrl;
        }

        public override string ToString() =>
            $"broker {MqttHost ?? "(config)"}:{MqttPort?.ToString() ?? "(config)"}, api {ApiUrl ?? "(config)"}, " +
            $"mqtt password {(string.IsNullOrEmpty(MqttPassword) ? "missing" : "set")}, " +
            $"sim token {(string.IsNullOrEmpty(SimControlToken) ? "missing" : "set")}, " +
            $"operator {(string.IsNullOrEmpty(OperatorPassword) ? "missing" : "set")}, " +
            $"profile {Profile ?? "(scene)"}";
    }
}
```

`Runtime/Core/SimServices.cs`:

```csharp
using System;
using System.Collections.Generic;

namespace SmartParkingSim.Core
{
    /// <summary>
    /// The seam between the simulation and MQTT. Sensors, gates and heartbeats
    /// publish through ISimBridge; SimBridge (Task 8) is the MQTT one, and
    /// RecordingBridge stands in until then and in tests.
    /// </summary>
    public interface ISimBridge
    {
        void Publish(string nodeId, string topic, object payload, int qos = 1, bool retain = false);

        /// <summary>Handle messages matching a topic filter, on Unity's main thread.</summary>
        void On(string topicFilter, Action<string, string> handler);

        /// <summary>False while a node is in a simulated dropout.</summary>
        bool IsNodeUp(string nodeId);
    }

    public sealed class RecordingBridge : ISimBridge
    {
        public readonly struct Message
        {
            public readonly string NodeId;
            public readonly string Topic;
            public readonly object Payload;
            public readonly bool Retain;

            public Message(string nodeId, string topic, object payload, bool retain)
            {
                NodeId = nodeId; Topic = topic; Payload = payload; Retain = retain;
            }
        }

        public readonly List<Message> Published = new List<Message>();
        public readonly HashSet<string> DownNodes = new HashSet<string>();
        private readonly List<(string filter, Action<string, string> handler)> _handlers =
            new List<(string, Action<string, string>)>();

        public void Publish(string nodeId, string topic, object payload, int qos = 1, bool retain = false) =>
            Published.Add(new Message(nodeId, topic, payload, retain));

        public void On(string topicFilter, Action<string, string> handler) =>
            _handlers.Add((topicFilter, handler));

        public bool IsNodeUp(string nodeId) => !DownNodes.Contains(nodeId);

        /// <summary>Deliver a message as the broker would, for tests.</summary>
        public void Deliver(string topic, string payload)
        {
            foreach (var (filter, handler) in _handlers)
            {
                if (MqttTopics.Matches(filter, topic)) handler(topic, payload);
            }
        }
    }

    public static class SimServices
    {
        public static ISimBridge Bridge { get; set; } = new RecordingBridge();
        public static SimConfig Config { get; set; } = new SimConfig();

        /// <summary>UTC now: the only clock the platform stores.</summary>
        public static DateTime Now => DateTime.UtcNow;
    }
}
```

`Runtime/Core/MqttTopics.cs`:

```csharp
using SmartParkingSim.Generated;

namespace SmartParkingSim.Core
{
    /// <summary>The topic tree, from the generated sp_schemas.topics templates.</summary>
    public static class MqttTopics
    {
        public static string GateEvent(string gateId) => LotData.Topics.GateEvent.Replace("{gate_id}", gateId);
        public static string GateCard(string gateId) => LotData.Topics.GateCard.Replace("{gate_id}", gateId);
        public static string GateStatus(string gateId) => LotData.Topics.GateStatus.Replace("{gate_id}", gateId);
        public static string GateCmd(string gateId) => LotData.Topics.GateCmd.Replace("{gate_id}", gateId);
        public static string ZoneSlots(int zoneId) => LotData.Topics.ZoneSlots.Replace("{zone_id}", zoneId.ToString());
        public static string ZoneConfig(int zoneId) => LotData.Topics.ZoneConfig.Replace("{zone_id}", zoneId.ToString());
        public static string SensorReadings(string nodeId) => LotData.Topics.SensorReadings.Replace("{node_id}", nodeId);
        public static string NodeHealth(string nodeId) => LotData.Topics.NodeHealth.Replace("{node_id}", nodeId);
        public static string NodeCmd(string nodeId) => LotData.Topics.NodeCmd.Replace("{node_id}", nodeId);

        /// <summary>MQTT filter matching: '+' one level, '#' the rest.</summary>
        public static bool Matches(string filter, string topic)
        {
            if (filter == topic) return true;
            string[] f = filter.Split('/');
            string[] t = topic.Split('/');
            for (int i = 0; i < f.Length; i++)
            {
                if (f[i] == "#") return true;
                if (i >= t.Length) return false;
                if (f[i] == "+") continue;
                if (f[i] != t[i]) return false;
            }
            return f.Length == t.Length;
        }
    }
}
```

`Runtime/Sensors/EmissionPolicy.cs`:

```csharp
using System.Collections.Generic;

namespace SmartParkingSim.Sensors
{
    /// <summary>
    /// Doc 06 section 4.3: a source publishes a bay when its state changes or its
    /// keep-alive is due, never every tick. One policy per source per node.
    /// </summary>
    public sealed class EmissionPolicy
    {
        private readonly double _keepAliveS;
        private readonly Dictionary<string, double> _last = new Dictionary<string, double>();

        public EmissionPolicy(double keepAliveS)
        {
            _keepAliveS = keepAliveS;
        }

        /// <summary>True, and recorded as published, when this key should go out now.</summary>
        public bool ShouldPublish(string key, bool changed, double now)
        {
            if (changed || !_last.TryGetValue(key, out double last) || now - last >= _keepAliveS)
            {
                _last[key] = now;
                return true;
            }
            return false;
        }

        /// <summary>Forget a key, so its next reading goes out (after a dropout).</summary>
        public void Forget(string key) => _last.Remove(key);
    }
}
```

- [ ] **Step 5: Run the tests**

Run: `CHECK --only unity`
Expected: pass, `32 passed, 0 failed, 0 skipped of 32` (1 smoke, 5 lot data, 10 slot filter with
each `TestCase` counted, 16 core).

- [ ] **Step 6: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3 add sim/unity/Assets/SmartParkingSim
```
```bash
git -C D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3 commit -m "feat: the simulation's core: coordinates, plates, draws, settings, the bridge seam, topics, the slot filter and the publishing policy" -m "Plan 3 task 3 (spec 2026-10-05 sections 2, 3.2, 5.1-5.3). SlotFilter, Uuid7 and SimRandom carry over from 2026-09-08 with tests; SimConfig takes its traffic defaults from the generated mix; LocalSettings reads SplLocal.json and SPL_* variables and never prints a secret." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 4: The lot, the catalog and the vehicles

Spec §4.1, §4.2, and the light-vehicle clarification.

**Files** (under `sim/unity/Assets/SmartParkingSim/`):
- Create: `Runtime/Lot/LotBuilder.cs`
- Create: `Runtime/Vehicles/VehicleCatalog.cs`, `Runtime/Vehicles/VehicleFactory.cs`
- Create: `Editor/BuildPreview.cs`
- Test: `Tests/EditMode/LotBuilderTests.cs`, `Tests/EditMode/VehicleTests.cs`

**Interfaces:**
- Consumes: `LotData`, `LotMath`, `SimRandom` (Tasks 2–3); `CameraCapture` (Task 1) is not used here.
- Produces:
  - `LotScene` with `Root`, `Ground`, `BarrierArms` (gate id → arm pivot `Transform`),
    `Cameras` (zone id → `Camera`), `SonarMounts` (bay code → `Transform`), and
    `LotBuilder.Build(Transform parent = null) -> LotScene`; `LotBuilder.CentralRoadZ` (3.0),
    `LotBuilder.OpenArmAngle` (80°).
  - `VehicleSpec` (`Type`, `Class`, `Length`, `Width`, `Height`, `HalfLength`, `IsMotorbike`) and
    `VehicleCatalog.For(string vehicleClass, string vehicleType, SimRandom rng) -> VehicleSpec`,
    `VehicleCatalog.SaddleHeight` (0.78).
  - `VehicleFactory.Build(VehicleSpec spec, Color colour, string name) -> GameObject` (every part on
    `SplVehicle`; colliders on the body, cabin, saddle and handlebar, none on wheels),
    `VehicleFactory.BuildObstacle(string name) -> GameObject` (on `SplObstacle`),
    `VehicleFactory.VehicleLayer`, `VehicleFactory.ObstacleLayer`,
    `VehicleFactory.ParseHex(string hex) -> Color`, `VehicleFactory.DestroyNow(Object)`.

- [ ] **Step 1: Write the failing tests**

`Tests/EditMode/LotBuilderTests.cs`:

```csharp
using System.Linq;
using NUnit.Framework;
using SmartParkingSim.Core;
using SmartParkingSim.Generated;
using SmartParkingSim.Lot;
using SmartParkingSim.Vehicles;
using UnityEngine;

namespace SmartParkingSim.Tests
{
    public class LotBuilderTests
    {
        private LotScene _scene;

        [SetUp]
        public void BuildLot() => _scene = LotBuilder.Build();

        [TearDown]
        public void DestroyLot() => VehicleFactory.DestroyNow(_scene.Root.gameObject);

        [Test]
        public void Every_bay_is_marked()
        {
            var bays = _scene.Root.GetComponentsInChildren<Transform>()
                .Where(t => t.name.StartsWith("Bay ")).Select(t => t.name.Substring(4)).ToList();
            CollectionAssert.AreEquivalent(LotData.Bays.Select(b => b.Code), bays);
        }

        [Test]
        public void Every_camera_sits_at_its_generated_rig()
        {
            Assert.AreEqual(7, _scene.Cameras.Count);
            foreach (CameraRig rig in LotData.Cameras)
            {
                Camera camera = _scene.Cameras[rig.ZoneId];
                Assert.Less(Vector3.Distance(rig.Position, camera.transform.position), 1e-3f, $"zone {rig.ZoneId}");
                Assert.Less(Vector3.Angle(rig.Forward, camera.transform.forward), 0.01f, $"zone {rig.ZoneId}");
                Assert.AreEqual(rig.VerticalFov, camera.fieldOfView, 1e-3f);
                Assert.IsFalse(camera.enabled, "cameras render on demand, never every frame");
            }
        }

        [Test]
        public void A_nadir_camera_has_north_at_the_top_of_its_image()
        {
            Camera camera = _scene.Cameras[1];
            Assert.Less(Vector3.Angle(Vector3.forward, camera.transform.up), 0.01f);
        }

        [Test]
        public void Every_sonar_hangs_at_its_mount_and_every_gate_has_an_arm()
        {
            Assert.AreEqual(60, _scene.SonarMounts.Count);
            foreach (SonarMount mount in LotData.SonarMounts)
                Assert.Less(Vector3.Distance(mount.Position, _scene.SonarMounts[mount.BayCode].position), 1e-3f);
            CollectionAssert.AreEquivalent(LotData.Gates.Select(g => g.NodeId), _scene.BarrierArms.Keys);
        }

        [Test]
        public void Only_the_ground_has_a_collider_and_its_top_is_y_0()
        {
            Collider[] colliders = _scene.Root.GetComponentsInChildren<Collider>();
            Assert.AreEqual(1, colliders.Length, string.Join(", ", colliders.Select(c => c.name)));
            Assert.AreEqual(0f, colliders[0].bounds.max.y, 1e-3f);
        }
    }
}
```

`Tests/EditMode/VehicleTests.cs`:

```csharp
using System.Linq;
using NUnit.Framework;
using SmartParkingSim.Core;
using SmartParkingSim.Generated;
using SmartParkingSim.Vehicles;
using UnityEngine;

namespace SmartParkingSim.Tests
{
    public class VehicleTests
    {
        private static Bounds BoundsOf(GameObject vehicle)
        {
            Renderer[] renderers = vehicle.GetComponentsInChildren<Renderer>();
            Bounds bounds = renderers[0].bounds;
            foreach (Renderer renderer in renderers) bounds.Encapsulate(renderer.bounds);
            return bounds;
        }

        [Test]
        public void Every_car_type_in_the_mix_is_a_light_vehicle_under_the_sonar()
        {
            var rng = new SimRandom(3);
            foreach (Weighted entry in LotData.CarTypeMix)
            {
                VehicleSpec spec = VehicleCatalog.For("car", entry.Value, rng);
                Assert.LessOrEqual(spec.Length, 5.4f, entry.Value);
                Assert.LessOrEqual(spec.Width, 2.0f, entry.Value);
                Assert.Less(spec.Height, 2.4f - 0.05f, $"{entry.Value} must pass under the sonar frame");
            }
        }

        [Test]
        public void A_built_car_has_its_catalog_size()
        {
            VehicleSpec spec = VehicleCatalog.For("car", "pickup", new SimRandom(1));
            GameObject car = VehicleFactory.Build(spec, Color.white, "Pickup");
            try
            {
                Bounds bounds = BoundsOf(car);
                Assert.AreEqual(spec.Height, bounds.max.y, 0.02f);
                Assert.AreEqual(spec.Length, bounds.size.z, 0.05f);
                Assert.IsTrue(car.GetComponentsInChildren<Transform>().All(t => t.gameObject.layer == VehicleFactory.VehicleLayer));
            }
            finally
            {
                VehicleFactory.DestroyNow(car);
            }
        }

        [Test]
        public void A_built_motorbike_has_its_saddle_and_handlebar_where_the_sonar_expects_them()
        {
            VehicleSpec spec = VehicleCatalog.For("motorbike", "scooter", new SimRandom(1));
            GameObject bike = VehicleFactory.Build(spec, Color.red, "Scooter");
            try
            {
                Collider saddle = bike.GetComponentsInChildren<Collider>().Single(c => c.name == "Saddle");
                Collider handlebar = bike.GetComponentsInChildren<Collider>().Single(c => c.name == "Handlebar");
                Assert.AreEqual(VehicleCatalog.SaddleHeight, saddle.bounds.max.y, 0.01f);
                Assert.AreEqual(spec.Height, handlebar.bounds.max.y, 0.01f);
                Assert.IsFalse(bike.GetComponentsInChildren<Collider>().Any(c => c.name.StartsWith("Wheel")));
            }
            finally
            {
                VehicleFactory.DestroyNow(bike);
            }
        }

        [Test]
        public void An_obstacle_is_on_its_own_layer()
        {
            GameObject bin = VehicleFactory.BuildObstacle("Bin");
            try
            {
                Assert.IsTrue(bin.GetComponentsInChildren<Transform>().All(t => t.gameObject.layer == VehicleFactory.ObstacleLayer));
                Assert.AreNotEqual(VehicleFactory.VehicleLayer, VehicleFactory.ObstacleLayer);
            }
            finally
            {
                VehicleFactory.DestroyNow(bin);
            }
        }

        [Test]
        public void Hex_colours_parse()
        {
            Assert.AreEqual(new Color32(0xF2, 0xF4, 0xF7, 0xFF), (Color32)VehicleFactory.ParseHex("#F2F4F7"));
        }
    }
}
```

- [ ] **Step 2: Run them to see them fail**

Run: `CHECK --only unity`
Expected: FAIL (`LotBuilder`, `VehicleCatalog`, `VehicleFactory` do not exist).

- [ ] **Step 3: The catalog and the factory**

`Runtime/Vehicles/VehicleCatalog.cs`:

```csharp
using System.Collections.Generic;
using SmartParkingSim.Core;

namespace SmartParkingSim.Vehicles
{
    public sealed class VehicleSpec
    {
        public readonly string Type;
        public readonly string Class;
        public readonly float Length;
        public readonly float Width;
        public readonly float Height;

        public VehicleSpec(string type, string vehicleClass, float length, float width, float height)
        {
            Type = type; Class = vehicleClass; Length = length; Width = width; Height = height;
        }

        public float HalfLength => Length / 2f;
        public bool IsMotorbike => Class == "motorbike";
    }

    /// <summary>
    /// Real sizes, L x W x H in metres. Motorbikes are the parent spec's section 9;
    /// cars are light vehicles only, for the one 2.5 x 5.0 m bay size (plan 3).
    /// A pickup like the Ford Ranger overhangs its bay by about 0.37 m.
    /// </summary>
    public static class VehicleCatalog
    {
        public const float SaddleHeight = 0.78f;

        private static readonly Dictionary<string, (float length, float width, float height)> Sizes =
            new Dictionary<string, (float, float, float)>
            {
                ["scooter"] = (1.87f, 0.68f, 1.10f),
                ["underbone"] = (1.92f, 0.70f, 1.08f),
                ["manual_moto"] = (2.00f, 0.72f, 1.09f),
                ["big_bike"] = (2.10f, 0.80f, 1.15f),
                ["electric_moto"] = (1.85f, 0.68f, 1.09f),
                ["sedan"] = (4.60f, 1.80f, 1.45f),
                ["hatchback"] = (4.00f, 1.75f, 1.50f),
                ["suv_crossover"] = (4.70f, 1.90f, 1.75f),
                ["van_minibus"] = (4.90f, 1.90f, 1.80f),
                ["pickup"] = (5.37f, 1.92f, 1.88f),
            };

        public static VehicleSpec For(string vehicleClass, string vehicleType, SimRandom rng)
        {
            if (Sizes.TryGetValue(vehicleType, out var size))
                return new VehicleSpec(vehicleType, vehicleClass, size.length, size.width, size.height);
            if (vehicleClass == "motorbike")
            {
                var scooter = Sizes["scooter"];
                return new VehicleSpec(vehicleType, vehicleClass, scooter.length, scooter.width, scooter.height);
            }
            // "other": a light vehicle of no listed shape, drawn per vehicle.
            return new VehicleSpec(vehicleType, vehicleClass,
                rng.Range(3.8f, 4.8f), rng.Range(1.70f, 1.90f), rng.Range(1.45f, 1.85f));
        }
    }
}
```

`Runtime/Vehicles/VehicleFactory.cs`:

```csharp
using System.Collections.Generic;
using UnityEngine;

namespace SmartParkingSim.Vehicles
{
    /// <summary>
    /// Vehicles and obstacles from Unity primitives at their catalog sizes.
    /// Plain to look at and exact in size: dimensions are what the sensors
    /// respond to, and nothing needs an asset licence (CON-3). Colliders sit on
    /// the parts a sonar's echo can return from; wheels have none.
    /// </summary>
    public static class VehicleFactory
    {
        public const string VehicleLayerName = "SplVehicle";
        public const string ObstacleLayerName = "SplObstacle";

        private static readonly Dictionary<Color, Material> Materials = new Dictionary<Color, Material>();

        public static int VehicleLayer => RequireLayer(VehicleLayerName);
        public static int ObstacleLayer => RequireLayer(ObstacleLayerName);

        public static GameObject Build(VehicleSpec spec, Color colour, string name)
        {
            var root = new GameObject(name) { layer = VehicleLayer };
            if (spec.IsMotorbike) BuildMotorbike(root, spec, colour);
            else BuildCar(root, spec, colour);
            // Moved by its transform every frame: a kinematic body is how PhysX
            // expects moving colliders to be declared.
            var body = root.AddComponent<Rigidbody>();
            body.isKinematic = true;
            body.useGravity = false;
            return root;
        }

        public static GameObject BuildObstacle(string name)
        {
            var root = new GameObject(name) { layer = ObstacleLayer };
            AddBox(root, "Bin", MaterialFor(new Color(0.25f, 0.45f, 0.30f)), root.layer,
                new Vector3(0f, 0.55f, 0f), new Vector3(0.6f, 1.1f, 0.6f), collider: true);
            return root;
        }

        private static void BuildCar(GameObject root, VehicleSpec spec, Color colour)
        {
            int layer = root.layer;
            float wheelRadius = 0.32f;
            float bonnet = spec.Height * 0.55f;
            AddBox(root, "Hull", MaterialFor(colour), layer,
                new Vector3(0f, (wheelRadius + bonnet) / 2f, 0f),
                new Vector3(spec.Width, bonnet - wheelRadius, spec.Length), collider: true);
            AddBox(root, "Cabin", MaterialFor(new Color(0.10f, 0.12f, 0.15f)), layer,
                new Vector3(0f, (bonnet + spec.Height) / 2f, -spec.Length * 0.05f),
                new Vector3(spec.Width * 0.88f, spec.Height - bonnet, spec.Length * 0.6f), collider: true);
            Material tyre = MaterialFor(new Color(0.06f, 0.06f, 0.07f));
            float axleZ = spec.Length * 0.32f;
            float axleX = spec.Width * 0.5f - wheelRadius * 0.35f;
            AddWheel(root, "WheelFL", tyre, layer, new Vector3(-axleX, wheelRadius, axleZ), wheelRadius, 0.22f);
            AddWheel(root, "WheelFR", tyre, layer, new Vector3(axleX, wheelRadius, axleZ), wheelRadius, 0.22f);
            AddWheel(root, "WheelRL", tyre, layer, new Vector3(-axleX, wheelRadius, -axleZ), wheelRadius, 0.22f);
            AddWheel(root, "WheelRR", tyre, layer, new Vector3(axleX, wheelRadius, -axleZ), wheelRadius, 0.22f);
        }

        private static void BuildMotorbike(GameObject root, VehicleSpec spec, Color colour)
        {
            int layer = root.layer;
            float wheelRadius = 0.30f;
            Material paint = MaterialFor(colour);
            Material dark = MaterialFor(new Color(0.08f, 0.08f, 0.09f));
            // Wide and long enough that the nadir camera's mask fills about half
            // the 1.0 x 2.2 m bay (0.51 at worst, plan 3's projection check),
            // as a scooter's body and floorboard do; its top stays under the saddle.
            AddBox(root, "Body", paint, layer, new Vector3(0f, 0.495f, 0f),
                new Vector3(spec.Width * 0.85f, 0.49f, spec.Length * 0.8f), collider: true);
            AddBox(root, "Saddle", paint, layer,
                new Vector3(0f, VehicleCatalog.SaddleHeight - 0.03f, -spec.Length * 0.12f),
                new Vector3(0.30f, 0.06f, 0.60f), collider: true);
            AddBox(root, "Fork", dark, layer,
                new Vector3(0f, (spec.Height + wheelRadius) / 2f, spec.Length * 0.32f),
                new Vector3(0.06f, spec.Height - wheelRadius, 0.06f), collider: false);
            AddBox(root, "Handlebar", dark, layer,
                new Vector3(0f, spec.Height - 0.02f, spec.Length * 0.32f),
                new Vector3(spec.Width, 0.04f, 0.06f), collider: true);
            AddWheel(root, "WheelF", dark, layer, new Vector3(0f, wheelRadius, spec.HalfLength - wheelRadius), wheelRadius, 0.10f);
            AddWheel(root, "WheelR", dark, layer, new Vector3(0f, wheelRadius, -(spec.HalfLength - wheelRadius)), wheelRadius, 0.10f);
        }

        private static void AddBox(GameObject parent, string name, Material material, int layer,
                                   Vector3 localPosition, Vector3 size, bool collider)
        {
            var box = GameObject.CreatePrimitive(PrimitiveType.Cube);
            box.name = name;
            box.layer = layer;
            box.transform.SetParent(parent.transform, false);
            box.transform.localPosition = localPosition;
            box.transform.localScale = size;
            box.GetComponent<Renderer>().sharedMaterial = material;
            if (!collider) DestroyNow(box.GetComponent<Collider>());
        }

        private static void AddWheel(GameObject parent, string name, Material material, int layer,
                                     Vector3 localPosition, float radius, float thickness)
        {
            var wheel = GameObject.CreatePrimitive(PrimitiveType.Cylinder);
            wheel.name = name;
            wheel.layer = layer;
            wheel.transform.SetParent(parent.transform, false);
            wheel.transform.localPosition = localPosition;
            // A cylinder stands on its end; roll it so its axle runs along x.
            wheel.transform.localRotation = Quaternion.Euler(0f, 0f, 90f);
            wheel.transform.localScale = new Vector3(radius * 2f, thickness / 2f, radius * 2f);
            wheel.GetComponent<Renderer>().sharedMaterial = material;
            DestroyNow(wheel.GetComponent<Collider>());
        }

        /// <summary>One material per colour, shared, so a long run does not leak materials.</summary>
        public static Material MaterialFor(Color colour)
        {
            if (Materials.TryGetValue(colour, out Material cached) && cached != null) return cached;
            Shader shader = Shader.Find("Universal Render Pipeline/Lit") ?? Shader.Find("Standard");
            var material = new Material(shader);
            if (material.HasProperty("_BaseColor")) material.SetColor("_BaseColor", colour);
            if (material.HasProperty("_Color")) material.SetColor("_Color", colour);
            Materials[colour] = material;
            return material;
        }

        public static Color ParseHex(string hex) =>
            ColorUtility.TryParseHtmlString(hex, out Color colour) ? colour : Color.grey;

        /// <summary>Destroy now in edit mode (tests, the preview), at frame end in play mode.</summary>
        public static void DestroyNow(Object target)
        {
            if (target == null) return;
            if (Application.isPlaying) Object.Destroy(target);
            else Object.DestroyImmediate(target);
        }

        private static int RequireLayer(string layerName)
        {
            int layer = LayerMask.NameToLayer(layerName);
            if (layer < 0)
                throw new System.InvalidOperationException(
                    $"Layer '{layerName}' is missing from ProjectSettings/TagManager.asset (plan 3 task 1).");
            return layer;
        }
    }
}
```

- [ ] **Step 4: The lot builder**

`Runtime/Lot/LotBuilder.cs`:

```csharp
using System.Collections.Generic;
using System.Linq;
using SmartParkingSim.Core;
using SmartParkingSim.Generated;
using SmartParkingSim.Vehicles;
using UnityEngine;
using UnityEngine.Rendering.Universal;

namespace SmartParkingSim.Lot
{
    public sealed class LotScene
    {
        public Transform Root;
        public GameObject Ground;
        public readonly Dictionary<string, Transform> BarrierArms = new Dictionary<string, Transform>();
        public readonly Dictionary<int, Camera> Cameras = new Dictionary<int, Camera>();
        public readonly Dictionary<string, Transform> SonarMounts = new Dictionary<string, Transform>();
    }

    /// <summary>
    /// Builds the whole lot from LotData under one root, at Play or for the
    /// editor preview (spec 2026-10-05 section 4.1). Only the ground has a
    /// collider: the sonar's echo from an empty bay is the ground at 2.40 m, and
    /// nothing decorative may return one.
    /// </summary>
    public static class LotBuilder
    {
        public const string RootName = "Lot";
        public const float OpenArmAngle = 80f;
        /// <summary>The z of the central road's centre line (the lane), where vehicles drive east.</summary>
        public static float CentralRoadZ => LotData.Features.First(f => f.Kind == "lane").Points[1].y;

        public static LotScene Build(Transform parent = null)
        {
            var scene = new LotScene();
            var root = new GameObject(RootName);
            if (parent != null) root.transform.SetParent(parent, false);
            scene.Root = root.transform;

            BuildGround(scene);
            BuildFeatures(scene);
            BuildBays(scene);
            BuildGates(scene);
            BuildCameras(scene);
            BuildSonars(scene);
            BuildBoard(scene);
            if (Object.FindFirstObjectByType<Light>() == null) BuildSun(scene);
            return scene;
        }

        private static Transform Group(LotScene scene, string name)
        {
            var group = new GameObject(name).transform;
            group.SetParent(scene.Root, false);
            return group;
        }

        private static GameObject Box(Transform parent, string name, Vector3 centre, Vector3 size, Color colour,
                                      Quaternion? rotation = null)
        {
            var box = GameObject.CreatePrimitive(PrimitiveType.Cube);
            box.name = name;
            box.transform.SetParent(parent, false);
            box.transform.localPosition = centre;
            box.transform.localRotation = rotation ?? Quaternion.identity;
            box.transform.localScale = size;
            box.GetComponent<Renderer>().sharedMaterial = VehicleFactory.MaterialFor(colour);
            VehicleFactory.DestroyNow(box.GetComponent<Collider>());
            return box;
        }

        private static void Strip(Transform parent, string name, Vector2 from, Vector2 to, float width, float y, Color colour)
        {
            Vector2 along = to - from;
            Quaternion rotation = Quaternion.LookRotation(LotMath.ToWorld(along.normalized));
            Box(parent, name, LotMath.ToWorld((from + to) / 2f, y), new Vector3(width, 0.004f, along.magnitude),
                colour, rotation);
        }

        private static void BuildGround(LotScene scene)
        {
            IEnumerable<Vector2> points = LotData.Bays.SelectMany(b => b.Polygon)
                .Concat(LotData.Features.SelectMany(f => f.Points));
            float minX = points.Min(p => p.x) - 10f, maxX = points.Max(p => p.x) + 10f;
            float minZ = points.Min(p => p.y) - 10f, maxZ = points.Max(p => p.y) + 10f;
            var ground = GameObject.CreatePrimitive(PrimitiveType.Cube);
            ground.name = "Ground";
            ground.transform.SetParent(scene.Root, false);
            ground.transform.localPosition = new Vector3((minX + maxX) / 2f, -0.05f, (minZ + maxZ) / 2f);
            ground.transform.localScale = new Vector3(maxX - minX, 0.1f, maxZ - minZ);
            ground.GetComponent<Renderer>().sharedMaterial = VehicleFactory.MaterialFor(new Color(0.30f, 0.34f, 0.30f));
            scene.Ground = ground;
        }

        private static void BuildFeatures(LotScene scene)
        {
            Transform features = Group(scene, "Features");
            var colours = new Dictionary<string, Color>
            {
                ["plaza"] = new Color(0.62f, 0.62f, 0.60f),
                ["road"] = new Color(0.22f, 0.23f, 0.25f),
                ["aisle"] = new Color(0.40f, 0.41f, 0.43f),
            };
            var heights = new Dictionary<string, float> { ["plaza"] = 0.002f, ["road"] = 0.004f, ["aisle"] = 0.006f };
            foreach (FeatureData feature in LotData.Features)
            {
                if (feature.Kind == "lane")
                {
                    BuildLane(features, feature);
                    continue;
                }
                float minX = feature.Points.Min(p => p.x), maxX = feature.Points.Max(p => p.x);
                float minZ = feature.Points.Min(p => p.y), maxZ = feature.Points.Max(p => p.y);
                Box(features, feature.Label, new Vector3((minX + maxX) / 2f, heights[feature.Kind], (minZ + maxZ) / 2f),
                    new Vector3(maxX - minX, 0.004f, maxZ - minZ), colours[feature.Kind]);
            }
        }

        /// <summary>The lane's centre line, with a chevron every 6 m pointing the way traffic drives.</summary>
        private static void BuildLane(Transform parent, FeatureData lane)
        {
            var yellow = new Color(0.95f, 0.80f, 0.20f);
            for (int i = 0; i < lane.Points.Length - 1; i++)
            {
                Vector2 from = lane.Points[i], to = lane.Points[i + 1];
                Strip(parent, $"Lane {i}", from, to, 0.12f, 0.010f, yellow);
                Vector2 direction = (to - from).normalized;
                for (float distance = 3f; distance < (to - from).magnitude - 1f; distance += 6f)
                {
                    Vector2 tip = from + direction * distance;
                    foreach (float side in new[] { -1f, 1f })
                    {
                        Vector2 wing = (Vector2)(Quaternion.Euler(0f, 0f, side * 145f) * direction);
                        Strip(parent, $"Chevron {i}", tip, tip + wing * 0.8f, 0.12f, 0.010f, yellow);
                    }
                }
            }
        }

        private static void BuildBays(LotScene scene)
        {
            Transform bays = Group(scene, "Bays");
            foreach (BayData bay in LotData.Bays)
            {
                var marking = new GameObject($"Bay {bay.Code}").transform;
                marking.SetParent(bays, false);
                for (int i = 0; i < 4; i++)
                    Strip(marking, "Line", bay.Polygon[i], bay.Polygon[(i + 1) % 4], 0.06f, 0.012f, Color.white);
            }
        }

        private static void BuildGates(LotScene scene)
        {
            Transform gates = Group(scene, "Gates");
            foreach (GateData gate in LotData.Gates)
            {
                // The arm spans the lane's centre line, where vehicles drive; it
                // rises about the lane's direction (z), tip first.
                float armLength = gate.Accepts == "motorbike" ? 2.0f : 3.5f;
                var housingAt = new Vector3(gate.Barrier.x - armLength / 2f - 0.3f, 0f, gate.Barrier.y);
                Box(gates, $"Barrier housing {gate.NodeId}", housingAt + new Vector3(0f, 0.55f, 0f),
                    new Vector3(0.4f, 1.1f, 0.4f), new Color(0.85f, 0.85f, 0.88f));
                var pivot = new GameObject($"Barrier arm {gate.NodeId}").transform;
                pivot.SetParent(gates, false);
                pivot.localPosition = housingAt + new Vector3(0.2f, 1.0f, 0f);
                Box(pivot, "Arm", new Vector3(armLength / 2f, 0f, 0f), new Vector3(armLength, 0.08f, 0.08f),
                    new Color(0.85f, 0.15f, 0.15f));
                scene.BarrierArms[gate.NodeId] = pivot;
            }
        }

        private static void BuildCameras(LotScene scene)
        {
            Transform cameras = Group(scene, "Cameras");
            var steel = new Color(0.55f, 0.57f, 0.60f);
            foreach (CameraRig rig in LotData.Cameras)
            {
                var cameraObject = new GameObject($"Camera zone {rig.ZoneId}");
                cameraObject.transform.SetParent(cameras, false);
                cameraObject.transform.position = rig.Position;
                cameraObject.transform.rotation = Quaternion.LookRotation(rig.Forward, rig.Up);
                var camera = cameraObject.AddComponent<Camera>();
                camera.enabled = false;
                camera.fieldOfView = rig.VerticalFov;
                camera.aspect = rig.Width / (float)rig.Height;
                camera.nearClipPlane = 0.1f;
                camera.farClipPlane = 80f;
                UniversalAdditionalCameraData data = camera.GetUniversalAdditionalCameraData();
                data.renderPostProcessing = false;
                data.antialiasing = AntialiasingMode.None;
                scene.Cameras[rig.ZoneId] = camera;

                // The pole stands clear of every aisle and outside the camera's
                // view, with an arm out to the camera just above it: beyond the
                // finger's far end for a nadir camera, behind the camera and past
                // the far row's back line for a car-row camera.
                bool nadir = Vector3.Angle(rig.Forward, Vector3.down) < 1f;
                Vector3 away = nadir
                    ? new Vector3(0f, 0f, rig.Position.z < CentralRoadZ ? -3.1f : 3.1f)
                    : -new Vector3(rig.Forward.x, 0f, rig.Forward.z).normalized * 6.5f;
                Vector3 polePlan = rig.Position + away;
                Box(cameras, $"Camera arm {rig.ZoneId}",
                    new Vector3(rig.Position.x + away.x / 2f, rig.Position.y + 0.1f, rig.Position.z + away.z / 2f),
                    new Vector3(0.08f, 0.08f, away.magnitude), steel, Quaternion.LookRotation(away.normalized));
                Box(cameras, $"Camera pole {rig.ZoneId}",
                    new Vector3(polePlan.x, rig.Position.y / 2f, polePlan.z),
                    new Vector3(0.12f, rig.Position.y + 0.2f, 0.12f), steel);
            }
        }

        private static void BuildSonars(LotScene scene)
        {
            Transform sonars = Group(scene, "Sonars");
            foreach (SonarMount mount in LotData.SonarMounts)
            {
                var sensor = new GameObject($"Sonar {mount.BayCode}").transform;
                sensor.SetParent(sonars, false);
                sensor.position = mount.Position;
                Box(sensor, "Body", new Vector3(0f, 0.04f, 0f), new Vector3(0.08f, 0.05f, 0.08f), new Color(0.2f, 0.4f, 0.8f));
                // The overhead frame the sensor hangs from, along the row (doc 07 U7).
                Box(sensor, "Frame", new Vector3(0f, 0.09f, 0f), new Vector3(0.05f, 0.05f, 1.0f), new Color(0.7f, 0.7f, 0.7f));
                scene.SonarMounts[mount.BayCode] = sensor;
            }
        }

        private static void BuildBoard(LotScene scene)
        {
            // On the entry plaza's west edge, facing the arriving traffic.
            GateData entry = LotData.Gates.First(g => g.NodeId == "gate-moto-in");
            Box(scene.Root, "LED board", new Vector3(entry.LaneX0 - 0.6f, 2.5f, entry.Barrier.y + 1.0f),
                new Vector3(0.1f, 1.0f, 2.0f), new Color(0.05f, 0.05f, 0.06f));
        }

        private static void BuildSun(LotScene scene)
        {
            var sun = new GameObject("Sun").AddComponent<Light>();
            sun.type = LightType.Directional;
            sun.intensity = 1.2f;
            sun.transform.SetParent(scene.Root, false);
            sun.transform.rotation = Quaternion.Euler(55f, -30f, 0f);
        }
    }
}
```

`Editor/BuildPreview.cs`:

```csharp
using SmartParkingSim.Lot;
using SmartParkingSim.Vehicles;
using UnityEditor;
using UnityEngine;

namespace SmartParkingSim.EditorTools
{
    /// <summary>The lot in the editor, without pressing Play, from the same builder.</summary>
    public static class BuildPreview
    {
        private const string PreviewName = "Lot (preview)";

        [MenuItem("Smart Parking/Build Preview")]
        public static void Build()
        {
            Clear();
            LotBuilder.Build().Root.name = PreviewName;
        }

        [MenuItem("Smart Parking/Clear Preview")]
        public static void Clear()
        {
            GameObject existing = GameObject.Find(PreviewName);
            if (existing != null) VehicleFactory.DestroyNow(existing);
        }
    }
}
```

- [ ] **Step 5: Run the tests**

Run: `CHECK --only unity`
Expected: pass, `42 passed, 0 failed, 0 skipped of 42` (32 before, 5 lot builder, 5 vehicle).

- [ ] **Step 6: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3 add sim/unity/Assets/SmartParkingSim
```
```bash
git -C D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3 commit -m "feat: the lot is built from the generated data, and vehicles from primitives at their real sizes" -m "Plan 3 task 4 (spec 2026-10-05 sections 4.1-4.2). LotBuilder draws the ground, plazas, roads, aisles, lane, bays, gates, cameras, sonar frames and board, with only the ground holding a collider; the catalog is light vehicles only; a preview menu runs the same builder." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 5: Paths, journeys, vehicles, barriers and obstacles

Spec §3.3 (cards), §4.3 (driving), §4.4 (traffic), §6.1 (the barrier's movement; the MQTT side is
Task 8). The journey state machine is a port of `platform/sim/journeys.py`, with physical milestones
(at the line, cleared the barrier, parked, reached the exit) in place of its timers, and one
deliberate difference: a full class still sends its vehicle to the gate (spec §4.4).

**Files** (under `sim/unity/Assets/SmartParkingSim/`):
- Create: `Runtime/Lot/Paths.cs`
- Create: `Runtime/Vehicles/Journeys.cs`, `Runtime/Vehicles/GuestCards.cs`, `Runtime/Vehicles/Traffic.cs`
- Create: `Runtime/Vehicles/Vehicle.cs`, `Runtime/Vehicles/TrafficDirector.cs`, `Runtime/Vehicles/Obstacles.cs`
- Create: `Runtime/Gates/Barriers.cs`
- Test: `Tests/EditMode/PathsTests.cs`, `Tests/EditMode/TrafficTests.cs`, `Tests/EditMode/SceneTrafficTests.cs`

**Interfaces:**
- Consumes: `LotData`, `LotMath`, `Plates`, `Draws`, `SimRandom`, `SimConfig`, `SimServices`,
  `ISimBridge`, `RecordingBridge`, `MqttTopics`, `Uuid7` (Tasks 2–3); `LotBuilder`, `LotScene`,
  `VehicleSpec`, `VehicleCatalog`, `VehicleFactory` (Task 4); the DTOs `GateEvent`, `CardEvent`,
  `GateStatus`, `GateCommand` and the constants `Direction`, `GateAction`, `BarrierState`.
- Produces:
  - `PathPoint(Vector2 at, float speed, bool reverse = false)`; `Speeds.For(VehicleSpec, SimConfig)`;
    `Paths.SpawnPoint(gateId)`, `EntryApproach(gateId, speeds)`, `EntryToBay(gateId, bay, spec, speeds)`,
    `EntryToExit(gateId, speeds)`, `BayToExit(bay, speeds)`, `ExitApproach(gateId, speeds)`,
    `Depart(gateId, speeds)`, `TurnAway(gateId, speeds)`, `Parked(bay, spec)`, `AisleX(bay)`,
    `Gate(gateId)`, `CentralZ`, `ExitJoin`, constants `StopShort`, `BackMargin`, `PushDistance`.
  - `Phase`, `Outcome`, `Bay` (`Data`, `Code`, `Accepts`, `Occupied`, `Reserved`, `Obstacle`, `IsFree`),
    `Journey`, and the actions `CaptureAction`, `CardTapAction`, `BarrierAction`.
  - `GuestCards(int count, double restS)`: `Take(now)`, `Release(uid)`, `Rest(uid, now)`, `Uids`.
  - `Traffic(IEnumerable<BayData>, IEnumerable<FleetVehicle>, SimConfig, SimRandom)`: `Bays`,
    `GuestCards`, `Arrive(vehicleClass, now)`, `Tick(now)`, `AtBarrier(journey, now)`,
    `ClearedBarrier(journey, now)`, `Parked(journey, now)`, `ReachedExit(journey, now)`,
    `OnCommand(gateId, action, sessionId, autoCloseS, reason, now)`, `QueueAt(gateId)`.
  - `Vehicle(spec, journey, colour, name)`: `Place`, `Follow(leg, points)`, `Step(dt, now)`,
    `Position`, `Facing`, `Rear`, `Leg`, `Arrived`, `StoppedSince`, `Renderers`, `ShowAs(material)`,
    `Hide()`, `Restore()`, `Despawn()`; `FollowLane`.
  - `TrafficDirector(traffic, barriers, config, rng, bridge)`: `Start(now)`, `ArriveNow(class, now)`,
    `Update(now, dt)`, `OnCommand(gateId, GateCommand, now)`, `Vehicles`, `ArrivalsOn`, `Clear()`.
  - `Barriers(IReadOnlyDictionary<string, Transform> arms, ISimBridge bridge)`: `Apply(BarrierAction)`,
    `ReportAllClosed(reason)`, `Step(dt)`, `IsUp(gateId)`.
  - `Obstacles(IReadOnlyList<Bay>, SimConfig, SimRandom)`: `Start(now)`, `Update(now)`, `Current`, `Clear()`.
  - Log lines the acceptance run reads (Task 9): `[sim] obstacle in <bay> from <utc> for <s> s …`,
    `[sim] obstacle removed from <bay> at <utc>`, `[sim] manual release at <gate> …`.

- [ ] **Step 1: Write the failing tests**

`Tests/EditMode/PathsTests.cs`:

```csharp
using System.Collections.Generic;
using System.Linq;
using NUnit.Framework;
using SmartParkingSim.Core;
using SmartParkingSim.Generated;
using SmartParkingSim.Lot;
using SmartParkingSim.Vehicles;
using UnityEngine;

namespace SmartParkingSim.Tests
{
    /// <summary>Spec 2026-10-05 sections 4.3 and 8.2: every bay is reachable, and the central road is one-way.</summary>
    public class PathsTests
    {
        private static readonly SimConfig Config = new SimConfig();

        private static VehicleSpec Largest(string vehicleClass) =>
            VehicleCatalog.For(vehicleClass, vehicleClass == "motorbike" ? "big_bike" : "pickup", new SimRandom(1));

        private static string EntryGate(string vehicleClass) =>
            LotData.Gates.First(g => g.Accepts == vehicleClass && g.Direction == "entry").NodeId;

        private static IEnumerable<List<PathPoint>> EveryLeg()
        {
            foreach (BayData bay in LotData.Bays)
            {
                VehicleSpec spec = Largest(bay.Accepts);
                Speeds speeds = Speeds.For(spec, Config);
                yield return Paths.EntryToBay(EntryGate(bay.Accepts), bay, spec, speeds);
                var leaving = new List<PathPoint> { new PathPoint(Paths.Parked(bay, spec), 0f) };
                leaving.AddRange(Paths.BayToExit(bay, speeds));
                yield return leaving;
            }
            foreach (GateData gate in LotData.Gates)
            {
                Speeds speeds = Speeds.For(Largest(gate.Accepts), Config);
                if (gate.Direction == "entry")
                {
                    yield return Paths.EntryApproach(gate.NodeId, speeds);
                    yield return Paths.EntryToExit(gate.NodeId, speeds);
                }
                else
                {
                    yield return Paths.ExitApproach(gate.NodeId, speeds);
                }
            }
        }

        [Test]
        public void Every_bay_is_reached_and_its_vehicle_parks_inside_its_lines()
        {
            foreach (BayData bay in LotData.Bays)
            {
                VehicleSpec spec = Largest(bay.Accepts);
                List<PathPoint> leg = Paths.EntryToBay(EntryGate(bay.Accepts), bay, spec, Speeds.For(spec, Config));
                Vector2 parked = leg[leg.Count - 1].At;
                Assert.IsTrue(LotMath.Contains(bay.Polygon, parked), bay.Code);
                float aisleX = Paths.AisleX(bay);
                float back = Mathf.Abs(bay.MinX - aisleX) > Mathf.Abs(bay.MaxX - aisleX) ? bay.MinX : bay.MaxX;
                Assert.AreEqual(Paths.BackMargin + spec.HalfLength, Mathf.Abs(parked.x - back), 1e-4f, bay.Code);
            }
        }

        [Test]
        public void A_motorbike_is_pushed_the_last_two_metres()
        {
            VehicleSpec spec = Largest("motorbike");
            foreach (BayData bay in LotData.Bays.Where(b => b.Accepts == "motorbike"))
            {
                List<PathPoint> leg = Paths.EntryToBay(EntryGate("motorbike"), bay, spec, Speeds.For(spec, Config));
                PathPoint last = leg[leg.Count - 1];
                Assert.AreEqual(Paths.PushDistance, Vector2.Distance(leg[leg.Count - 2].At, last.At), 1e-4f, bay.Code);
                Assert.AreEqual(Config.pushSpeed, last.Speed, bay.Code);
            }
        }

        [Test]
        public void The_central_road_is_only_driven_west_to_east()
        {
            foreach (List<PathPoint> leg in EveryLeg())
            {
                for (int i = 1; i < leg.Count; i++)
                {
                    Vector2 from = leg[i - 1].At, to = leg[i].At;
                    bool alongTheRoad = Mathf.Approximately(from.y, Paths.CentralZ)
                        && Mathf.Approximately(to.y, Paths.CentralZ);
                    if (alongTheRoad) Assert.GreaterOrEqual(to.x, from.x, $"{from} -> {to}");
                }
            }
        }

        [Test]
        public void Every_vehicle_stops_half_a_metre_short_of_its_barrier_and_square_to_it()
        {
            VehicleSpec pickup = Largest("car");
            Speeds speeds = Speeds.For(pickup, Config);
            foreach (GateData gate in LotData.Gates)
            {
                List<PathPoint> approach = gate.Direction == "entry"
                    ? Paths.EntryApproach(gate.NodeId, speeds)
                    : Paths.ExitApproach(gate.NodeId, speeds);
                Vector2 end = approach[approach.Count - 1].At;
                float expected = gate.Direction == "entry"
                    ? gate.Barrier.y + Paths.StopShort
                    : gate.Barrier.y - Paths.StopShort;
                Assert.AreEqual(gate.Barrier.x, end.x, 1e-4f, gate.NodeId);
                Assert.AreEqual(expected, end.y, 1e-4f, gate.NodeId);
                Assert.GreaterOrEqual(Vector2.Distance(approach[approach.Count - 2].At, end), pickup.HalfLength,
                    $"{gate.NodeId}: the last run is straight");
            }
        }

        [Test]
        public void Every_way_out_ends_where_the_exit_queue_begins()
        {
            Assert.AreEqual(Paths.CentralZ, Paths.ExitJoin.y, 1e-4f);
            Assert.Greater(Paths.ExitJoin.x, LotData.Zones.Max(z => z.AisleX), "nobody drives west to reach it");
            Speeds speeds = Speeds.For(Largest("car"), Config);
            foreach (BayData bay in LotData.Bays)
            {
                List<PathPoint> leg = Paths.BayToExit(bay, speeds);
                Assert.AreEqual(Paths.ExitJoin, leg[leg.Count - 1].At, bay.Code);
                Assert.IsTrue(leg[0].Reverse, $"{bay.Code}: it backs out");
            }
            foreach (GateData gate in LotData.Gates.Where(g => g.Direction == "exit"))
                Assert.AreEqual(Paths.ExitJoin, Paths.ExitApproach(gate.NodeId, speeds)[0].At, gate.NodeId);
        }
    }
}
```

`Tests/EditMode/TrafficTests.cs`:

```csharp
using System.Collections.Generic;
using System.Linq;
using NUnit.Framework;
using SmartParkingSim.Bridge;
using SmartParkingSim.Core;
using SmartParkingSim.Generated;
using SmartParkingSim.Vehicles;

namespace SmartParkingSim.Tests
{
    /// <summary>
    /// The journey state machine, mirroring platform/backend/tests/test_mock_journeys.py
    /// where the two agree. Time is explicit: every call takes the "now" the test chooses.
    /// </summary>
    public class TrafficTests
    {
        private static SimConfig Plain() => new SimConfig
        {
            fleetShare = 0f, entryReadFailure = 0f, tagOnOtherVehicle = 0f, exitPlateMismatch = 0f,
        };

        private static Traffic NewTraffic(SimConfig config = null, IEnumerable<FleetVehicle> fleet = null) =>
            new Traffic(
                LotData.Bays.Where(b => b.Code == "M1-01" || b.Code == "M1-02" || b.Code == "C1-1"),
                fleet ?? new FleetVehicle[0], config ?? Plain(), new SimRandom(5));

        /// <summary>Through the entry with session 42 and into its bay; parked at 30 s.</summary>
        private static Journey Admit(Traffic traffic, string vehicleClass)
        {
            Journey journey = traffic.Arrive(vehicleClass, 0.0);
            traffic.AtBarrier(journey, 0.0);
            traffic.Tick(8.0);
            traffic.OnCommand(journey.EntryGate, GateAction.Open, 42, 15, "entry", 9.0);
            traffic.ClearedBarrier(journey, 11.0);
            traffic.Parked(journey, 30.0);
            return journey;
        }

        /// <summary>Out of its bay, through the exit capture and the card tap; returns the tap time.</summary>
        private static double ToExitWait(Traffic traffic, Journey journey)
        {
            double leave = journey.Due;
            traffic.Tick(leave);
            traffic.ReachedExit(journey, leave + 20.0);
            traffic.AtBarrier(journey, leave + 21.0);
            traffic.Tick(leave + 26.0);
            Assert.AreEqual(Phase.ExitWait, journey.Phase);
            return leave + 26.0;
        }

        [Test]
        public void A_vehicle_is_captured_taps_waits_for_open_and_parks()
        {
            Traffic traffic = NewTraffic();
            Journey journey = traffic.Arrive("motorbike", 0.0);
            Assert.AreEqual(Phase.EntryQueue, journey.Phase);
            var capture = (CaptureAction)traffic.AtBarrier(journey, 1.0).Single();
            Assert.AreEqual("gate-moto-in", capture.GateId);
            Assert.AreEqual(Direction.Entry, capture.Direction);
            Assert.AreEqual(journey.EntryPlate, capture.Plate);
            var tap = (CardTapAction)traffic.Tick(9.0).Single();
            Assert.AreEqual(journey.CardUid, tap.CardUid);
            Assert.IsNull(tap.SessionId);
            var open = (BarrierAction)traffic.OnCommand("gate-moto-in", GateAction.Open, 42, 15, "entry", 10.0).Single();
            Assert.IsTrue(open.IsOpen);
            Assert.AreEqual(Phase.EntryPassing, journey.Phase);
            Assert.AreEqual(42, journey.SessionId);
            var close = (BarrierAction)traffic.ClearedBarrier(journey, 12.0).Single();
            Assert.IsFalse(close.IsOpen);
            Assert.AreEqual("passed_through", close.Reason);
            traffic.Parked(journey, 30.0);
            Assert.AreEqual(Phase.Parked, journey.Phase);
            Assert.IsTrue(journey.Bay.Occupied);
            Assert.IsFalse(journey.Bay.Reserved);
        }

        [Test]
        public void No_open_within_ten_seconds_turns_the_vehicle_away_and_rests_its_card()
        {
            Traffic traffic = NewTraffic();
            Journey journey = traffic.Arrive("motorbike", 0.0);
            traffic.AtBarrier(journey, 0.0);
            traffic.Tick(8.0);
            traffic.Tick(17.9);
            Assert.AreEqual(Phase.EntryWait, journey.Phase);
            traffic.Tick(18.0);
            Assert.AreEqual(Phase.Done, journey.Phase);
            Assert.AreEqual(Outcome.TurnedAway, journey.Outcome);
            Assert.IsFalse(journey.Bay.Reserved);
            Assert.AreEqual("SIMU0002", traffic.GuestCards.Take(19.0), "SIMU0001 rests");
        }

        [Test]
        public void One_vehicle_at_a_time_at_each_barrier()
        {
            Traffic traffic = NewTraffic();
            Journey first = traffic.Arrive("motorbike", 0.0);
            Journey second = traffic.Arrive("motorbike", 0.0);
            Assert.IsEmpty(traffic.AtBarrier(second, 1.0));
            Assert.AreEqual(Phase.EntryQueue, second.Phase);
            Assert.IsNotEmpty(traffic.AtBarrier(first, 1.0));
        }

        [Test]
        public void A_full_class_still_sends_its_vehicle_to_the_gate_with_no_bay()
        {
            Traffic traffic = NewTraffic();
            Journey first = traffic.Arrive("car", 0.0);
            Journey second = traffic.Arrive("car", 0.0);
            Assert.AreEqual("C1-1", first.Bay.Code);
            Assert.IsNull(second.Bay);
            Assert.AreEqual(Phase.EntryQueue, second.Phase);
        }

        [Test]
        public void An_admitted_vehicle_with_no_bay_goes_straight_to_the_exit_queue()
        {
            Traffic traffic = NewTraffic();
            traffic.Bays.Single(b => b.Code == "C1-1").Occupied = true;
            Journey journey = traffic.Arrive("car", 0.0);
            Assert.IsNull(journey.Bay);
            traffic.AtBarrier(journey, 0.0);
            traffic.Tick(8.0);
            traffic.OnCommand("gate-car-in", GateAction.Open, 7, 15, "entry", 9.0);
            traffic.ClearedBarrier(journey, 10.0);
            Assert.AreEqual(Phase.DrivingIn, journey.Phase);
            traffic.ReachedExit(journey, 40.0);
            Assert.AreEqual(Phase.ExitQueue, journey.Phase);
            Assert.AreSame(journey, traffic.QueueAt("gate-car-out")[0]);
        }

        [Test]
        public void An_open_for_its_session_lets_it_out_and_frees_its_card()
        {
            Traffic traffic = NewTraffic();
            Journey journey = Admit(traffic, "motorbike");
            double tapped = ToExitWait(traffic, journey);
            traffic.OnCommand("gate-moto-out", GateAction.Open, 42, 15, "exit", tapped + 1.0);
            Assert.AreEqual(Phase.ExitPassing, journey.Phase);
            traffic.ClearedBarrier(journey, tapped + 3.0);
            Assert.AreEqual(Outcome.Left, journey.Outcome);
            Assert.AreEqual("SIMU0001", traffic.GuestCards.Take(tapped + 4.0), "freed at once");
        }

        [Test]
        public void An_open_for_another_session_leaves_it_waiting()
        {
            Traffic traffic = NewTraffic();
            Journey journey = Admit(traffic, "motorbike");
            double tapped = ToExitWait(traffic, journey);
            traffic.OnCommand("gate-moto-out", GateAction.Open, 99, 15, "exit", tapped + 1.0);
            Assert.AreEqual(Phase.ExitWait, journey.Phase);
        }

        [Test]
        public void A_manual_open_releases_a_held_vehicle_and_rests_its_card()
        {
            Traffic traffic = NewTraffic();
            Journey journey = Admit(traffic, "motorbike");
            double tapped = ToExitWait(traffic, journey);
            traffic.OnCommand("gate-moto-out", GateAction.Open, null, 15, "manual: release", tapped + 1.0);
            Assert.IsTrue(journey.ReleasedManually);
            traffic.ClearedBarrier(journey, tapped + 3.0);
            Assert.AreEqual(Outcome.Left, journey.Outcome);
            Assert.AreEqual("SIMU0002", traffic.GuestCards.Take(tapped + 4.0), "its session is still open");
        }

        [Test]
        public void A_held_vehicle_is_removed_after_three_minutes_and_rests_its_card()
        {
            Traffic traffic = NewTraffic();
            Journey journey = Admit(traffic, "motorbike");
            double tapped = ToExitWait(traffic, journey);
            traffic.Tick(tapped + LotData.Mix.ExitHoldTimeoutS - 0.1);
            Assert.AreEqual(Phase.ExitWait, journey.Phase);
            traffic.Tick(tapped + LotData.Mix.ExitHoldTimeoutS);
            Assert.AreEqual(Outcome.HoldExpired, journey.Outcome);
            Assert.IsEmpty(traffic.QueueAt("gate-moto-out"));
            Assert.AreEqual("SIMU0002", traffic.GuestCards.Take(tapped + 200.0));
        }

        [Test]
        public void The_barrier_closes_on_auto_close_and_a_pass_through_cancels_it()
        {
            Traffic traffic = NewTraffic();
            traffic.OnCommand("gate-car-in", GateAction.Open, null, 15, "manual: test", 0.0);
            var auto = (BarrierAction)traffic.Tick(15.0).Single();
            Assert.AreEqual("auto_close", auto.Reason);
            Journey journey = traffic.Arrive("car", 20.0);
            traffic.AtBarrier(journey, 20.0);
            traffic.Tick(28.0);
            traffic.OnCommand("gate-car-in", GateAction.Open, 5, 15, "entry", 29.0);
            traffic.ClearedBarrier(journey, 31.0);
            Assert.IsEmpty(traffic.Tick(60.0).OfType<BarrierAction>());
        }

        [Test]
        public void A_command_for_a_gate_that_is_not_a_lane_is_ignored()
        {
            Assert.IsEmpty(NewTraffic().OnCommand("zone-m-1", GateAction.Open, null, 15, "x", 0.0));
        }

        [Test]
        public void A_tag_on_another_vehicle_keeps_the_tag_with_another_plate()
        {
            FleetVehicle member = LotData.Fleet.First(v => v.VehicleClass == "motorbike");
            var config = new SimConfig
            {
                fleetShare = 1f, tagOnOtherVehicle = 1f, entryReadFailure = 0f, exitPlateMismatch = 0f,
            };
            Journey journey = NewTraffic(config, new[] { member }).Arrive("motorbike", 0.0);
            Assert.AreEqual(member.TagUid, journey.CardUid);
            Assert.IsTrue(journey.FleetTag);
            Assert.AreNotEqual(member.PlateNorm, journey.EntryPlate);
            Assert.AreEqual(journey.EntryPlate, journey.ExitPlate, "it leaves on the plate it came in with");
        }

        [Test]
        public void A_failed_read_and_an_exit_mismatch_change_only_what_the_cameras_see()
        {
            var config = new SimConfig
            {
                fleetShare = 0f, tagOnOtherVehicle = 0f, entryReadFailure = 1f, exitPlateMismatch = 1f,
            };
            Traffic traffic = NewTraffic(config);
            Journey journey = traffic.Arrive("motorbike", 0.0);
            Assert.IsNull(journey.EntryPlate);
            Assert.IsNotNull(journey.ExitPlate);
            var capture = (CaptureAction)traffic.AtBarrier(journey, 0.0).Single();
            Assert.IsNull(capture.Plate);
        }

        [Test]
        public void Guest_cards_are_unitys_own_the_lowest_free_first_and_rest_for_three_hours()
        {
            var cards = new GuestCards(LotData.Mix.GuestCardCount, LotData.Mix.CardRestS);
            Assert.AreEqual(300, cards.Uids.Count);
            Assert.AreEqual("SIMU0300", cards.Uids[299]);
            Assert.AreEqual("SIMU0001", cards.Take(0.0));
            Assert.AreEqual("SIMU0002", cards.Take(0.0));
            cards.Rest("SIMU0001", 0.0);
            cards.Release("SIMU0002");
            Assert.AreEqual("SIMU0002", cards.Take(1.0));
            Assert.AreEqual("SIMU0003", cards.Take(1.0));
            Assert.AreEqual("SIMU0001", cards.Take(LotData.Mix.CardRestS));
        }
    }
}
```

`Tests/EditMode/SceneTrafficTests.cs`:

```csharp
using System.Collections.Generic;
using System.Linq;
using NUnit.Framework;
using SmartParkingSim.Bridge;
using SmartParkingSim.Core;
using SmartParkingSim.Gates;
using SmartParkingSim.Generated;
using SmartParkingSim.Lot;
using SmartParkingSim.Vehicles;
using UnityEngine;

namespace SmartParkingSim.Tests
{
    /// <summary>Vehicles moving in the scene, the barrier arms, the bins, and one whole trip.</summary>
    public class SceneTrafficTests
    {
        private static Vehicle Sedan(string name) =>
            new Vehicle(VehicleCatalog.For("car", "sedan", new SimRandom(1)), new Journey(), Color.white, name);

        [Test]
        public void A_vehicle_follows_its_leg_at_its_speed_and_turns_to_face_its_way()
        {
            Vehicle vehicle = Sedan("Sedan");
            try
            {
                vehicle.Place(Vector2.zero, Vector2.up);
                vehicle.Follow("test", new[] { new PathPoint(new Vector2(10f, 0f), 2f) });
                vehicle.Step(1f, 1.0);
                Assert.AreEqual(2f, vehicle.Travelled, 1e-4f);
                Assert.AreEqual(2f, vehicle.Position.x, 1e-4f);
                Assert.Less(Vector2.Angle(Vector2.right, vehicle.Facing), 0.5f);
                Assert.IsFalse(vehicle.Arrived);
                for (int i = 0; i < 50; i++) vehicle.Step(0.1f, 2.0 + i * 0.1);
                Assert.IsTrue(vehicle.Arrived);
            }
            finally
            {
                vehicle.Despawn();
            }
        }

        [Test]
        public void Backing_out_keeps_the_nose_away_from_the_way_it_moves()
        {
            Vehicle vehicle = Sedan("Sedan");
            try
            {
                vehicle.Place(Vector2.zero, Vector2.left);
                vehicle.Follow("test", new[] { new PathPoint(new Vector2(5f, 0f), 1.5f, reverse: true) });
                for (int i = 0; i < 10; i++) vehicle.Step(0.1f, i * 0.1);
                Assert.AreEqual(1.5f, vehicle.Position.x, 1e-3f);
                Assert.Less(Vector2.Angle(Vector2.left, vehicle.Facing), 0.5f);
            }
            finally
            {
                vehicle.Despawn();
            }
        }

        [Test]
        public void A_queue_keeps_its_gap_and_the_head_stands_at_the_line()
        {
            var config = new SimConfig();
            var rng = new SimRandom(1);
            var lane = new FollowLane();
            var first = new Vehicle(VehicleCatalog.For("car", "sedan", rng), new Journey(), Color.white, "First");
            var second = new Vehicle(VehicleCatalog.For("car", "pickup", rng), new Journey(), Color.white, "Second");
            try
            {
                foreach (Vehicle vehicle in new[] { first, second })
                {
                    vehicle.Place(Paths.SpawnPoint("gate-car-in"), Vector2.down);
                    vehicle.Follow("approach", Paths.EntryApproach("gate-car-in", Speeds.For(vehicle.Spec, config)));
                    lane.Vehicles.Add(vehicle);
                }
                for (int i = 0; i < 200; i++)
                {
                    lane.Constrain(config.carGap, config.motorbikeGap);
                    first.Step(0.05f, i * 0.05);
                    second.Step(0.05f, i * 0.05);
                }
                float line = Paths.Gate("gate-car-in").Barrier.y;
                Assert.AreEqual(line + Paths.StopShort, first.Position.y - first.Spec.HalfLength, 1e-3f,
                    "its front stands half a metre from the barrier");
                float gap = (second.Position.y - second.Spec.HalfLength) - (first.Position.y + first.Spec.HalfLength);
                Assert.AreEqual(config.carGap, gap, 1e-3f);
                Assert.IsTrue(lane.AtLine(first));
                Assert.IsFalse(double.IsNaN(first.StoppedSince));
            }
            finally
            {
                first.Despawn();
                second.Despawn();
            }
        }

        [Test]
        public void An_arm_rises_on_open_closes_on_close_and_every_move_is_published_retained()
        {
            var bridge = new RecordingBridge();
            Transform arm = new GameObject("Arm").transform;
            try
            {
                var barriers = new Barriers(new Dictionary<string, Transform> { ["gate-car-in"] = arm }, bridge);
                barriers.Apply(new BarrierAction("gate-car-in", true, GateAction.Open, "entry"));
                Assert.IsFalse(barriers.IsUp("gate-car-in"), "an arm takes time to rise");
                barriers.Step(1f);
                Assert.IsTrue(barriers.IsUp("gate-car-in"));
                barriers.Apply(new BarrierAction("gate-car-in", false, GateAction.Close, "passed_through"));
                barriers.Step(1f);
                Assert.IsFalse(barriers.IsUp("gate-car-in"));
                CollectionAssert.AreEqual(
                    new[] { BarrierState.Open, BarrierState.Closed },
                    bridge.Published.Select(m => ((GateStatus)m.Payload).barrier));
                Assert.IsTrue(bridge.Published.All(m => m.Retain && m.Topic == "spl/v1/gate/gate-car-in/status"));
            }
            finally
            {
                VehicleFactory.DestroyNow(arm.gameObject);
            }
        }

        [Test]
        public void An_obstacle_goes_only_in_a_free_bay_on_its_own_layer_and_leaves()
        {
            List<Bay> bays = LotData.Bays.Where(b => b.ZoneId == 1).Select(b => new Bay(b)).ToList();
            foreach (Bay bay in bays) bay.Occupied = bay.Code != "M1-03";
            var config = new SimConfig
            {
                obstacleEveryMinS = 10f, obstacleEveryMaxS = 10f, obstacleForMinS = 5f, obstacleForMaxS = 5f,
            };
            var obstacles = new Obstacles(bays, config, new SimRandom(2));
            try
            {
                obstacles.Start(0.0);
                obstacles.Update(9.0);
                Assert.IsNull(obstacles.Current);
                obstacles.Update(10.0);
                Assert.AreEqual("M1-03", obstacles.Current.Code);
                Assert.IsTrue(obstacles.Current.Obstacle);
                Assert.AreEqual(VehicleFactory.ObstacleLayer, GameObject.Find("Bin M1-03").layer);
                obstacles.Update(15.0);
                Assert.IsNull(obstacles.Current);
                Assert.IsFalse(bays.Single(b => b.Code == "M1-03").Obstacle);
            }
            finally
            {
                obstacles.Clear();
            }
        }

        [Test]
        public void A_motorbike_drives_in_parks_and_leaves_through_both_barriers()
        {
            var bridge = new RecordingBridge();
            LotScene scene = LotBuilder.Build();
            var config = new SimConfig
            {
                fleetShare = 0f, entryReadFailure = 0f, tagOnOtherVehicle = 0f, exitPlateMismatch = 0f,
            };
            var traffic = new Traffic(LotData.Bays.Where(b => b.Code == "M1-03"), new FleetVehicle[0], config,
                new SimRandom(3));
            var director = new TrafficDirector(traffic, new Barriers(scene.BarrierArms, bridge), config,
                new SimRandom(4), bridge) { ArrivalsOn = false };
            try
            {
                Journey journey = director.ArriveNow("motorbike", 0.0);
                int answered = 0;
                bool parked = false;
                double now = 0.0;
                for (int frame = 0; frame < 40000; frame++)
                {
                    now += 0.05;
                    director.Update(now, 0.05f);
                    parked |= journey.Phase == Phase.Parked;
                    // The platform: every card tap is answered with an OPEN for session 1.
                    List<RecordingBridge.Message> taps = bridge.Published.Where(m => m.Payload is CardEvent).ToList();
                    for (; answered < taps.Count; answered++)
                    {
                        var open = new GateCommand { action = GateAction.Open, session_id = 1, auto_close_s = 15, reason = "test" };
                        director.OnCommand(taps[answered].NodeId, open, now);
                    }
                    if (journey.Phase == Phase.Done && !director.Vehicles.Any()) break;
                }
                Assert.AreEqual(Outcome.Left, journey.Outcome);
                Assert.IsTrue(parked);
                Assert.IsEmpty(director.Vehicles);
                Assert.AreEqual(2, bridge.Published.Count(m => m.Payload is GateEvent));
                CollectionAssert.AreEquivalent(
                    new[] { "gate-moto-in", "gate-moto-out" },
                    bridge.Published.Where(m => m.Payload is GateStatus status && status.barrier == BarrierState.Open)
                        .Select(m => m.NodeId));
                Assert.IsTrue(bridge.Published.Where(m => m.Payload is GateStatus).All(m => m.Retain));
            }
            finally
            {
                director.Clear();
                VehicleFactory.DestroyNow(scene.Root.gameObject);
            }
        }
    }
}
```

- [ ] **Step 2: Run them to see them fail**

Run: `CHECK --only unity`
Expected: FAIL — the test assembly does not compile (`Paths`, `Traffic`, `Vehicle` and the rest do not exist).

- [ ] **Step 3: The paths**

`Runtime/Lot/Paths.cs`:

```csharp
using System.Collections.Generic;
using System.Linq;
using SmartParkingSim.Core;
using SmartParkingSim.Generated;
using SmartParkingSim.Vehicles;
using UnityEngine;

namespace SmartParkingSim.Lot
{
    /// <summary>One waypoint: where the vehicle's centre goes, how fast it travels the
    /// segment that ends here, and whether it backs along that segment.</summary>
    public readonly struct PathPoint
    {
        public readonly Vector2 At;
        public readonly float Speed;
        public readonly bool Reverse;

        public PathPoint(Vector2 at, float speed, bool reverse = false)
        {
            At = at;
            Speed = speed;
            Reverse = reverse;
        }
    }

    /// <summary>A vehicle's speeds, in m/s (spec section 4.3).</summary>
    public sealed class Speeds
    {
        public readonly float Road;
        public readonly float Aisle;
        /// <summary>The last metres into a bay, and the first out of it.</summary>
        public readonly float Push;

        public Speeds(float road, float aisle, float push)
        {
            Road = road;
            Aisle = aisle;
            Push = push;
        }

        public static Speeds For(VehicleSpec spec, SimConfig config) => spec.IsMotorbike
            ? new Speeds(config.motorbikeRoadSpeed, config.motorbikeAisleSpeed, config.pushSpeed)
            : new Speeds(config.carRoadSpeed, config.carAisleSpeed, config.carAisleSpeed);
    }

    /// <summary>
    /// Every leg of a journey as waypoints in plan metres, from LotData (spec
    /// 2026-10-05 section 4.3): the plazas' lanes, the one-way loop's centre line
    /// (entry road, central road west to east, exit road), the aisles and the
    /// bays. A leg's points are where the vehicle's centre goes; a barrier
    /// approach ends at the stop line, which the vehicle's front stops at.
    /// </summary>
    public static class Paths
    {
        /// <summary>How far north of the barrier line vehicles appear and vanish.</summary>
        public const float PlazaReach = 12f;
        /// <summary>A front stops this far short of its barrier.</summary>
        public const float StopShort = 0.5f;
        /// <summary>A parked vehicle's far end sits this far inside the bay's back line.</summary>
        public const float BackMargin = 0.05f;
        /// <summary>A motorbike is pushed the last 2 m into its bay (parent spec section 9).</summary>
        public const float PushDistance = 2f;
        /// <summary>The straight run before an exit stop line, so a vehicle stands square to its barrier.</summary>
        public const float StraightRun = 3f;

        private static Vector2[] Loop => LotData.Features.First(f => f.Kind == "lane").Points;

        /// <summary>The central road's centre line, driven west to east only.</summary>
        public static float CentralZ => LotBuilder.CentralRoadZ;
        public static float EntryRoadX => Loop[0].x;
        public static float EntryRoadTop => Loop[0].y;
        public static float ExitRoadX => Loop[Loop.Length - 1].x;
        public static float ExitRoadTop => Loop[Loop.Length - 1].y;
        /// <summary>The loop's last corner, east of every aisle: where every exit queue begins.</summary>
        public static Vector2 ExitJoin => Loop[Loop.Length - 2];

        public static GateData Gate(string gateId) => LotData.Gates.First(g => g.NodeId == gateId);

        public static float AisleX(BayData bay) => LotData.Zones.First(z => z.Id == bay.ZoneId).AisleX;

        public static Vector2 SpawnPoint(string gateId)
        {
            GateData gate = Gate(gateId);
            return new Vector2(gate.Barrier.x, gate.Barrier.y + PlazaReach);
        }

        /// <summary>Where a parked vehicle's centre stands: across the bay's middle, nose
        /// in, its far end BackMargin inside the back line. A pickup overhangs the
        /// front line by about 0.4 m, as in a real 5 m bay.</summary>
        public static Vector2 Parked(BayData bay, VehicleSpec spec)
        {
            float aisleX = AisleX(bay);
            float back = Mathf.Abs(bay.MinX - aisleX) > Mathf.Abs(bay.MaxX - aisleX) ? bay.MinX : bay.MaxX;
            float toAisle = Mathf.Sign(aisleX - back);
            return new Vector2(back + toAisle * (BackMargin + spec.HalfLength), bay.Centre.y);
        }

        /// <summary>From the spawn point to the entry stop line, heading south.</summary>
        public static List<PathPoint> EntryApproach(string gateId, Speeds speeds)
        {
            GateData gate = Gate(gateId);
            return new List<PathPoint>
            {
                new PathPoint(SpawnPoint(gateId), speeds.Road),
                new PathPoint(new Vector2(gate.Barrier.x, gate.Barrier.y + StopShort), speeds.Road),
            };
        }

        /// <summary>Through the entry barrier, onto the entry road, down to the central road.</summary>
        private static List<PathPoint> IntoLot(string gateId, Speeds speeds)
        {
            GateData gate = Gate(gateId);
            return new List<PathPoint>
            {
                new PathPoint(new Vector2(gate.Barrier.x, gate.Barrier.y - 1f), speeds.Road),
                new PathPoint(new Vector2(EntryRoadX, EntryRoadTop - StraightRun), speeds.Road),
                new PathPoint(new Vector2(EntryRoadX, CentralZ), speeds.Road),
            };
        }

        /// <summary>From the entry barrier into the bay, nose first. A motorbike is pushed the last 2 m.</summary>
        public static List<PathPoint> EntryToBay(string gateId, BayData bay, VehicleSpec spec, Speeds speeds)
        {
            List<PathPoint> points = IntoLot(gateId, speeds);
            float aisleX = AisleX(bay);
            float z = bay.Centre.y;
            Vector2 parked = Parked(bay, spec);
            points.Add(new PathPoint(new Vector2(aisleX, CentralZ), speeds.Road));
            points.Add(new PathPoint(new Vector2(aisleX, z), speeds.Aisle));
            if (spec.IsMotorbike)
            {
                float toAisle = Mathf.Sign(aisleX - parked.x);
                points.Add(new PathPoint(new Vector2(parked.x + toAisle * PushDistance, z), speeds.Aisle));
            }
            points.Add(new PathPoint(parked, speeds.Push));
            return points;
        }

        /// <summary>An admitted vehicle with no bay drives the loop to the exit queue (spec section 4.4).</summary>
        public static List<PathPoint> EntryToExit(string gateId, Speeds speeds)
        {
            List<PathPoint> points = IntoLot(gateId, speeds);
            points.Add(new PathPoint(ExitJoin, speeds.Road));
            return points;
        }

        /// <summary>Back out into the aisle, then out to the central road and east to the exit queue.</summary>
        public static List<PathPoint> BayToExit(BayData bay, Speeds speeds)
        {
            float aisleX = AisleX(bay);
            return new List<PathPoint>
            {
                new PathPoint(new Vector2(aisleX, bay.Centre.y), speeds.Push, reverse: true),
                new PathPoint(new Vector2(aisleX, CentralZ), speeds.Aisle),
                new PathPoint(ExitJoin, speeds.Road),
            };
        }

        /// <summary>Up the exit road to the class's exit stop line, heading north.</summary>
        public static List<PathPoint> ExitApproach(string gateId, Speeds speeds)
        {
            GateData gate = Gate(gateId);
            float line = gate.Barrier.y - StopShort;
            return new List<PathPoint>
            {
                new PathPoint(ExitJoin, speeds.Road),
                new PathPoint(new Vector2(ExitRoadX, ExitRoadTop - StraightRun), speeds.Road),
                new PathPoint(new Vector2(gate.Barrier.x, line - StraightRun), speeds.Road),
                new PathPoint(new Vector2(gate.Barrier.x, line), speeds.Road),
            };
        }

        /// <summary>Through the exit barrier and off the plaza, where the vehicle is removed.</summary>
        public static List<PathPoint> Depart(string gateId, Speeds speeds)
        {
            GateData gate = Gate(gateId);
            return new List<PathPoint>
            {
                new PathPoint(new Vector2(gate.Barrier.x, gate.Barrier.y + PlazaReach), speeds.Road),
            };
        }

        /// <summary>Refused at the entry: it turns round and leaves the way it came.</summary>
        public static List<PathPoint> TurnAway(string gateId, Speeds speeds) =>
            new List<PathPoint> { new PathPoint(SpawnPoint(gateId), speeds.Road) };
    }
}
```

The paths cut a corner of grass where a plaza lane meets its road (the motorbike lanes sit beside
the roads); that is cosmetic, and no test asserts it away.

- [ ] **Step 4: The journey state machine and the cards**

`Runtime/Vehicles/Journeys.cs`:

```csharp
using SmartParkingSim.Core;

namespace SmartParkingSim.Vehicles
{
    /// <summary>A trip's phases, as platform/sim/journeys.py names them.</summary>
    public enum Phase
    {
        EntryQueue, EntryTapDue, EntryWait, EntryPassing, DrivingIn, Parked,
        DrivingOut, ExitQueue, ExitTapDue, ExitWait, ExitPassing, Done,
    }

    /// <summary>How a finished trip ended.</summary>
    public enum Outcome { None, Left, TurnedAway, HoldExpired }

    /// <summary>One bay as the traffic sees it: promised, taken, or holding a bin.</summary>
    public sealed class Bay
    {
        public readonly BayData Data;
        public bool Occupied;
        public bool Reserved;
        public bool Obstacle;

        public Bay(BayData data)
        {
            Data = data;
        }

        public string Code => Data.Code;
        public string Accepts => Data.Accepts;
        public bool IsFree => !(Occupied || Reserved || Obstacle);
    }

    public sealed class Journey
    {
        public string VehicleClass;
        /// <summary>What the entry camera reads; null is a failed read.</summary>
        public string EntryPlate;
        /// <summary>What the exit camera reads: another plate on a mismatch trip.</summary>
        public string ExitPlate;
        public string VehicleType;
        public string ColorName;
        public string CardUid;
        /// <summary>The card is a fleet member's registered tag.</summary>
        public bool FleetTag;
        /// <summary>Null when its class was full on arrival (spec section 4.4).</summary>
        public Bay Bay;
        public double DwellS;
        public string EntryGate;
        public string ExitGate;
        public Phase Phase = Phase.EntryQueue;
        public double Due;
        public double WaitingSince;
        /// <summary>From the entry OPEN; the exit waits for an OPEN carrying it.</summary>
        public int? SessionId;
        /// <summary>Let out by an operator's OPEN with no session id: its session is still open.</summary>
        public bool ReleasedManually;
        public Outcome Outcome = Outcome.None;
    }

    public abstract class SimAction
    {
        public readonly string GateId;

        protected SimAction(string gateId)
        {
            GateId = gateId;
        }
    }

    /// <summary>The lane camera's capture: a GateEvent.</summary>
    public sealed class CaptureAction : SimAction
    {
        public readonly string Direction;
        /// <summary>Null is a failed read.</summary>
        public readonly string Plate;
        public readonly string VehicleClass;
        public readonly string VehicleType;
        public readonly string ColorName;

        public CaptureAction(string gateId, string direction, string plate, string vehicleClass,
                             string vehicleType, string colorName) : base(gateId)
        {
            Direction = direction;
            Plate = plate;
            VehicleClass = vehicleClass;
            VehicleType = vehicleType;
            ColorName = colorName;
        }
    }

    /// <summary>A card tap: a CardEvent.</summary>
    public sealed class CardTapAction : SimAction
    {
        public readonly string Direction;
        public readonly string CardUid;
        public readonly int? SessionId;

        public CardTapAction(string gateId, string direction, string cardUid, int? sessionId) : base(gateId)
        {
            Direction = direction;
            CardUid = cardUid;
            SessionId = sessionId;
        }
    }

    /// <summary>An arm movement: a retained GateStatus.</summary>
    public sealed class BarrierAction : SimAction
    {
        public readonly bool IsOpen;
        public readonly string Action;
        public readonly string Reason;

        public BarrierAction(string gateId, bool isOpen, string action, string reason) : base(gateId)
        {
            IsOpen = isOpen;
            Action = action;
            Reason = reason;
        }
    }
}
```

`Runtime/Vehicles/GuestCards.cs`:

```csharp
using System.Collections.Generic;
using System.Linq;

namespace SmartParkingSim.Vehicles
{
    /// <summary>
    /// Unity's own guest cards, SIMU0001-SIMU0300, apart from the mock's SIMG
    /// range so the database shows which simulator ran a session (spec section
    /// 3.3). The lowest free card is taken; a card from a refused or held trip
    /// rests until the backend's sweep has closed its session.
    /// </summary>
    public sealed class GuestCards
    {
        public const string Prefix = "SIMU";

        public readonly IReadOnlyList<string> Uids;
        private readonly double _restS;
        private readonly HashSet<string> _inUse = new HashSet<string>();
        private readonly Dictionary<string, double> _restingUntil = new Dictionary<string, double>();

        public GuestCards(int count, double restS)
        {
            Uids = Enumerable.Range(1, count).Select(n => $"{Prefix}{n:D4}").ToList();
            _restS = restS;
        }

        public string Take(double now)
        {
            foreach (string uid in Uids)
            {
                if (_inUse.Contains(uid)) continue;
                if (_restingUntil.TryGetValue(uid, out double until) && until > now) continue;
                _inUse.Add(uid);
                return uid;
            }
            return null;
        }

        public void Release(string uid) => _inUse.Remove(uid);

        public void Rest(string uid, double now)
        {
            _inUse.Remove(uid);
            _restingUntil[uid] = now + _restS;
        }
    }
}
```

`Runtime/Vehicles/Traffic.cs`:

```csharp
using System.Collections.Generic;
using System.Linq;
using SmartParkingSim.Bridge;
using SmartParkingSim.Core;
using SmartParkingSim.Generated;
using UnityEngine;

namespace SmartParkingSim.Vehicles
{
    /// <summary>
    /// The journey state machine: a port of platform/sim/journeys.py (spec
    /// 2026-10-05 section 4.4). It has no clock and no scene of its own: the
    /// director calls Tick for the timed steps and the physical milestones (at the
    /// line, cleared the barrier, parked, reached the exit) when a vehicle reaches
    /// them, and publishes the actions every call returns. The mix comes from
    /// SimConfig, whose defaults are journeys.py's.
    /// </summary>
    public sealed class Traffic
    {
        public readonly List<Bay> Bays;
        public readonly GuestCards GuestCards;
        public readonly List<Journey> Journeys = new List<Journey>();

        private readonly List<FleetVehicle> _fleet;
        private readonly SimConfig _config;
        private readonly SimRandom _rng;
        private readonly Dictionary<string, string> _entryGates = new Dictionary<string, string>();
        private readonly Dictionary<string, string> _exitGates = new Dictionary<string, string>();
        private readonly Dictionary<string, List<Journey>> _queues = new Dictionary<string, List<Journey>>();
        private readonly HashSet<string> _fleetInJourney = new HashSet<string>();
        private readonly Dictionary<string, double> _tagRestingUntil = new Dictionary<string, double>();
        private readonly Dictionary<string, double> _barrierClosesAt = new Dictionary<string, double>();

        public Traffic(IEnumerable<BayData> bays, IEnumerable<FleetVehicle> fleet, SimConfig config, SimRandom rng)
        {
            Bays = bays.Select(b => new Bay(b)).ToList();
            _fleet = fleet.ToList();
            _config = config;
            _rng = rng;
            GuestCards = new GuestCards(LotData.Mix.GuestCardCount, LotData.Mix.CardRestS);
            foreach (GateData gate in LotData.Gates)
            {
                (gate.Direction == Direction.Entry ? _entryGates : _exitGates)[gate.Accepts] = gate.NodeId;
                _queues[gate.NodeId] = new List<Journey>();
            }
        }

        public IReadOnlyList<Journey> QueueAt(string gateId) => _queues[gateId];

        // --- arrivals -----------------------------------------------------------

        /// <summary>
        /// A vehicle of this class reaches its entry lane. Its bay is promised now,
        /// so two vehicles never head for one bay. Unlike the mock, a full class
        /// still sends its vehicle to the gate, with no bay, so the platform's
        /// LOT_FULL refusal is exercised. Null only when no guest card is free.
        /// </summary>
        public Journey Arrive(string vehicleClass, double now)
        {
            List<Bay> free = Bays.Where(b => b.Accepts == vehicleClass && b.IsFree).ToList();
            FleetVehicle member = _rng.Chance(_config.fleetShare) ? FleetMember(vehicleClass, now) : null;
            string card, plate, type, colour;
            if (member != null)
            {
                card = member.TagUid;
                if (_rng.Chance(_config.tagOnOtherVehicle))
                {
                    // Somebody else's vehicle on this member's tag: flagged at
                    // entry, and it leaves on the plate it came in with (B4).
                    (plate, type, colour) = NewVehicle(vehicleClass);
                }
                else
                {
                    (plate, type, colour) = (member.PlateNorm, member.VehicleType, member.ColorName);
                }
                _fleetInJourney.Add(card);
            }
            else
            {
                card = GuestCards.Take(now);
                if (card == null) return null;
                (plate, type, colour) = NewVehicle(vehicleClass);
            }
            Bay bay = free.Count > 0 ? _rng.Pick(free) : null;
            if (bay != null) bay.Reserved = true;
            bool motorbike = vehicleClass == "motorbike";
            var journey = new Journey
            {
                VehicleClass = vehicleClass,
                EntryPlate = _rng.Chance(_config.entryReadFailure) ? null : plate,
                ExitPlate = _rng.Chance(_config.exitPlateMismatch) ? NewVehicle(vehicleClass).plate : plate,
                VehicleType = type,
                ColorName = colour,
                CardUid = card,
                FleetTag = member != null,
                Bay = bay,
                DwellS = motorbike
                    ? _rng.Range(LotData.Mix.MotorbikeDwellMinS, LotData.Mix.MotorbikeDwellMaxS)
                    : _rng.Range(LotData.Mix.CarDwellMinS, LotData.Mix.CarDwellMaxS),
                EntryGate = _entryGates[vehicleClass],
                ExitGate = _exitGates[vehicleClass],
                Due = now,
            };
            Journeys.Add(journey);
            _queues[journey.EntryGate].Add(journey);
            return journey;
        }

        private (string plate, string type, string colour) NewVehicle(string vehicleClass) =>
            (Plates.Random(vehicleClass, _rng), Draws.VehicleType(vehicleClass, _rng), Draws.Colour(_rng));

        private FleetVehicle FleetMember(string vehicleClass, double now)
        {
            List<FleetVehicle> candidates = _fleet
                .Where(m => m.VehicleClass == vehicleClass
                    && !_fleetInJourney.Contains(m.TagUid)
                    && !(_tagRestingUntil.TryGetValue(m.TagUid, out double until) && until > now))
                .ToList();
            return candidates.Count > 0 ? _rng.Pick(candidates) : null;
        }

        // --- time ---------------------------------------------------------------

        /// <summary>The timed steps: card taps, refusals, dwell ends, expired holds, auto-close.</summary>
        public List<SimAction> Tick(double now)
        {
            var actions = new List<SimAction>();
            foreach (Journey journey in Journeys.ToList()) Advance(journey, now, actions);
            foreach (KeyValuePair<string, double> closing in _barrierClosesAt.ToList())
            {
                if (now < closing.Value) continue;
                _barrierClosesAt.Remove(closing.Key);
                actions.Add(new BarrierAction(closing.Key, false, GateAction.Close, "auto_close"));
            }
            Journeys.RemoveAll(j => j.Phase == Phase.Done);
            return actions;
        }

        private void Advance(Journey journey, double now, List<SimAction> actions)
        {
            switch (journey.Phase)
            {
                case Phase.EntryTapDue when now >= journey.Due:
                    actions.Add(new CardTapAction(journey.EntryGate, Direction.Entry, journey.CardUid, null));
                    journey.Phase = Phase.EntryWait;
                    journey.WaitingSince = now;
                    break;
                case Phase.EntryWait when now - journey.WaitingSince >= LotData.Mix.EntryOpenTimeoutS:
                    // A refusal sends no command, so silence is how one looks from here.
                    Debug.Log($"[sim] turned away at {journey.EntryGate}: no open for card {journey.CardUid}");
                    _queues[journey.EntryGate].Remove(journey);
                    if (journey.Bay != null) journey.Bay.Reserved = false;
                    RestCard(journey, now);
                    Finish(journey, Outcome.TurnedAway);
                    break;
                case Phase.Parked when now >= journey.Due:
                    journey.Bay.Occupied = false;
                    journey.Phase = Phase.DrivingOut;
                    break;
                case Phase.ExitTapDue when now >= journey.Due:
                    actions.Add(new CardTapAction(journey.ExitGate, Direction.Exit, journey.CardUid, journey.SessionId));
                    journey.Phase = Phase.ExitWait;
                    journey.WaitingSince = now;
                    break;
                case Phase.ExitWait when now - journey.WaitingSince >= LotData.Mix.ExitHoldTimeoutS:
                    Debug.LogWarning(
                        $"[sim] held at {journey.ExitGate} for {LotData.Mix.ExitHoldTimeoutS:0} s with no release; " +
                        $"removed (card {journey.CardUid})");
                    _queues[journey.ExitGate].Remove(journey);
                    RestCard(journey, now);
                    Finish(journey, Outcome.HoldExpired);
                    break;
            }
        }

        // --- physical milestones -------------------------------------------------

        /// <summary>The vehicle has stood at the line long enough (FR-1.1): its lane's camera captures it.</summary>
        public List<SimAction> AtBarrier(Journey journey, double now)
        {
            var actions = new List<SimAction>();
            if (journey.Phase == Phase.EntryQueue && IsHead(journey.EntryGate, journey))
            {
                actions.Add(Capture(journey.EntryGate, Direction.Entry, journey, journey.EntryPlate));
                journey.Phase = Phase.EntryTapDue;
                journey.Due = now + _rng.Range(LotData.Mix.EntryTapMinS, LotData.Mix.EntryTapMaxS);
            }
            else if (journey.Phase == Phase.ExitQueue && IsHead(journey.ExitGate, journey))
            {
                actions.Add(Capture(journey.ExitGate, Direction.Exit, journey, journey.ExitPlate));
                journey.Phase = Phase.ExitTapDue;
                journey.Due = now + _rng.Range(LotData.Mix.ExitTapMinS, LotData.Mix.ExitTapMaxS);
            }
            return actions;
        }

        /// <summary>The vehicle's rear has cleared the barrier: the lane takes the next
        /// vehicle and the arm closes after pass-through (FR-1.3).</summary>
        public List<SimAction> ClearedBarrier(Journey journey, double now)
        {
            var actions = new List<SimAction>();
            string gate;
            if (journey.Phase == Phase.EntryPassing)
            {
                gate = journey.EntryGate;
                _queues[gate].Remove(journey);
                journey.Phase = Phase.DrivingIn;
            }
            else if (journey.Phase == Phase.ExitPassing)
            {
                gate = journey.ExitGate;
                _queues[gate].Remove(journey);
                if (journey.ReleasedManually) RestCard(journey, now);
                else FreeCard(journey);
                Finish(journey, Outcome.Left);
            }
            else
            {
                return actions;
            }
            _barrierClosesAt.Remove(gate);
            actions.Add(new BarrierAction(gate, false, GateAction.Close, "passed_through"));
            return actions;
        }

        /// <summary>The vehicle stands in its bay.</summary>
        public void Parked(Journey journey, double now)
        {
            if (journey.Phase != Phase.DrivingIn || journey.Bay == null) return;
            journey.Bay.Reserved = false;
            journey.Bay.Occupied = true;
            journey.Phase = Phase.Parked;
            journey.Due = now + journey.DwellS;
        }

        /// <summary>The vehicle reached the exit queue: out of its bay, or round the loop with none.</summary>
        public void ReachedExit(Journey journey, double now)
        {
            bool fromBay = journey.Phase == Phase.DrivingOut;
            bool withoutBay = journey.Phase == Phase.DrivingIn && journey.Bay == null;
            if (!fromBay && !withoutBay) return;
            _queues[journey.ExitGate].Add(journey);
            journey.Phase = Phase.ExitQueue;
        }

        // --- commands -----------------------------------------------------------

        /// <summary>
        /// A barrier command for one of the lanes; only OPEN moves a vehicle. At an
        /// entry, OPEN admits the vehicle waiting at the barrier and names its
        /// session. At an exit, OPEN with that vehicle's session id means its session
        /// closed; OPEN with none is an operator's manual release of a held exit.
        /// </summary>
        public List<SimAction> OnCommand(string gateId, string action, int? sessionId, int? autoCloseS,
                                         string reason, double now)
        {
            var actions = new List<SimAction>();
            if (!_queues.TryGetValue(gateId, out List<Journey> queue)) return actions;
            if (action == GateAction.Close)
            {
                _barrierClosesAt.Remove(gateId);
                actions.Add(new BarrierAction(gateId, false, GateAction.Close, reason));
                return actions;
            }
            if (action != GateAction.Open) return actions;
            actions.Add(new BarrierAction(gateId, true, GateAction.Open, reason));
            double autoClose = autoCloseS.HasValue && autoCloseS.Value > 0
                ? autoCloseS.Value
                : LotData.Mix.DefaultAutoCloseS;
            _barrierClosesAt[gateId] = now + autoClose;
            Journey head = queue.Count > 0 ? queue[0] : null;
            if (head == null) return actions;
            if (head.Phase == Phase.EntryWait)
            {
                head.SessionId = sessionId;
                head.Phase = Phase.EntryPassing;
            }
            else if (head.Phase == Phase.ExitWait)
            {
                if (sessionId == null)
                {
                    Debug.Log($"[sim] manual release at {gateId} for card {head.CardUid}");
                    head.ReleasedManually = true;
                }
                else if (sessionId != head.SessionId)
                {
                    return actions;
                }
                head.Phase = Phase.ExitPassing;
            }
            return actions;
        }

        // --- helpers --------------------------------------------------------------

        private bool IsHead(string gateId, Journey journey)
        {
            List<Journey> queue = _queues[gateId];
            return queue.Count > 0 && queue[0] == journey;
        }

        private static CaptureAction Capture(string gateId, string direction, Journey journey, string plate) =>
            new CaptureAction(gateId, direction, plate, journey.VehicleClass, journey.VehicleType, journey.ColorName);

        private static void Finish(Journey journey, Outcome outcome)
        {
            journey.Phase = Phase.Done;
            journey.Outcome = outcome;
        }

        private void FreeCard(Journey journey)
        {
            if (journey.FleetTag) _fleetInJourney.Remove(journey.CardUid);
            else GuestCards.Release(journey.CardUid);
        }

        /// <summary>A card that may still be inside an open session sits out until the backend's sweep closes it.</summary>
        private void RestCard(Journey journey, double now)
        {
            if (journey.FleetTag)
            {
                _fleetInJourney.Remove(journey.CardUid);
                _tagRestingUntil[journey.CardUid] = now + LotData.Mix.CardRestS;
            }
            else
            {
                GuestCards.Rest(journey.CardUid, now);
            }
        }
    }
}
```

- [ ] **Step 5: Vehicles, the director, the barriers and the bins**

`Runtime/Vehicles/Vehicle.cs`:

```csharp
using System.Collections.Generic;
using SmartParkingSim.Core;
using SmartParkingSim.Lot;
using UnityEngine;

namespace SmartParkingSim.Vehicles
{
    /// <summary>
    /// One vehicle in the scene, moved kinematically along a leg of waypoints
    /// (spec 2026-10-05 section 4.3): no physics, no NavMesh. Its centre follows
    /// the leg; it turns to face along the leg, or against it while backing.
    /// </summary>
    public sealed class Vehicle
    {
        public const float TurnRateDeg = 270f;

        public readonly VehicleSpec Spec;
        public readonly Journey Journey;
        public readonly GameObject Body;
        public readonly Renderer[] Renderers;
        private readonly Material[] _materials;

        public string Leg { get; private set; } = "";
        public float Travelled { get; private set; }
        public float LegLength { get; private set; }
        /// <summary>How far along the leg it may go: its stop line, or its gap behind the vehicle ahead.</summary>
        public float Limit = float.MaxValue;
        /// <summary>When it last came to a stand; NaN while it moves.</summary>
        public double StoppedSince { get; private set; } = double.NaN;
        public bool Arrived { get; private set; }

        private readonly List<PathPoint> _points = new List<PathPoint>();
        private readonly List<float> _distances = new List<float>();

        public Vehicle(VehicleSpec spec, Journey journey, Color colour, string name)
        {
            Spec = spec;
            Journey = journey;
            Body = VehicleFactory.Build(spec, colour, name);
            Renderers = Body.GetComponentsInChildren<Renderer>();
            _materials = new Material[Renderers.Length];
            for (int i = 0; i < Renderers.Length; i++) _materials[i] = Renderers[i].sharedMaterial;
        }

        public Vector2 Position => LotMath.ToPlan(Body.transform.position);

        /// <summary>The way its nose points, on the plan.</summary>
        public Vector2 Facing => new Vector2(Body.transform.forward.x, Body.transform.forward.z).normalized;

        public Vector2 Rear => Position - Facing * Spec.HalfLength;

        public void Place(Vector2 at, Vector2 facing) =>
            Body.transform.SetPositionAndRotation(LotMath.ToWorld(at), Quaternion.LookRotation(LotMath.ToWorld(facing)));

        /// <summary>Start a leg from where the vehicle stands.</summary>
        public void Follow(string leg, IReadOnlyList<PathPoint> points)
        {
            _points.Clear();
            _distances.Clear();
            _points.Add(new PathPoint(Position, 0f));
            foreach (PathPoint point in points) _points.Add(point);
            float total = 0f;
            _distances.Add(0f);
            for (int i = 1; i < _points.Count; i++)
            {
                total += Vector2.Distance(_points[i - 1].At, _points[i].At);
                _distances.Add(total);
            }
            Leg = leg;
            LegLength = total;
            Travelled = 0f;
            Limit = float.MaxValue;
            Arrived = false;
            StoppedSince = double.NaN;
        }

        public void Step(float dt, double now)
        {
            if (_points.Count < 2) return;
            float target = Mathf.Clamp(Limit, Travelled, LegLength);
            float previous = Travelled;
            Travelled = Mathf.MoveTowards(Travelled, target, _points[SegmentAt(Travelled) + 1].Speed * dt);
            if (Travelled > previous + 1e-5f) StoppedSince = double.NaN;
            else if (double.IsNaN(StoppedSince)) StoppedSince = now;

            int at = SegmentAt(Travelled);
            Vector2 from = _points[at].At, to = _points[at + 1].At;
            float length = _distances[at + 1] - _distances[at];
            float t = length > 1e-6f ? (Travelled - _distances[at]) / length : 1f;
            Body.transform.position = LotMath.ToWorld(Vector2.Lerp(from, to, t));
            Vector2 way = to - from;
            if (way.sqrMagnitude > 1e-6f)
            {
                Vector2 facing = _points[at + 1].Reverse ? -way.normalized : way.normalized;
                Quaternion wanted = Quaternion.LookRotation(LotMath.ToWorld(facing));
                Body.transform.rotation = Quaternion.RotateTowards(Body.transform.rotation, wanted, TurnRateDeg * dt);
            }
            if (!Arrived && Travelled >= LegLength - 1e-4f) Arrived = true;
        }

        /// <summary>The segment (points i to i + 1) that holds this distance; zero-length ones are skipped.</summary>
        private int SegmentAt(float distance)
        {
            for (int i = 0; i < _points.Count - 2; i++)
            {
                if (distance < _distances[i + 1]) return i;
            }
            return _points.Count - 2;
        }

        /// <summary>For a mask render: every part in one flat material.</summary>
        public void ShowAs(Material material)
        {
            foreach (Renderer part in Renderers) part.sharedMaterial = material;
        }

        public void Hide()
        {
            foreach (Renderer part in Renderers) part.enabled = false;
        }

        public void Restore()
        {
            for (int i = 0; i < Renderers.Length; i++)
            {
                Renderers[i].sharedMaterial = _materials[i];
                Renderers[i].enabled = true;
            }
        }

        public void Despawn() => VehicleFactory.DestroyNow(Body);
    }

    /// <summary>
    /// The vehicles on one barrier approach, in arrival order. Each keeps its gap
    /// behind the one ahead (2 m, 1 m for a motorbike), and the head stops at the
    /// line, so queues form at a busy barrier. Elsewhere vehicles do not follow:
    /// at one speed in one direction they keep the spacing the barrier gave them,
    /// and two in one aisle may briefly overlap.
    /// </summary>
    public sealed class FollowLane
    {
        public readonly List<Vehicle> Vehicles = new List<Vehicle>();

        public Vehicle Head => Vehicles.Count > 0 ? Vehicles[0] : null;

        /// <summary>Where a vehicle's centre stops, with its front at the line.</summary>
        public static float StopAt(Vehicle vehicle) => vehicle.LegLength - vehicle.Spec.HalfLength;

        public bool AtLine(Vehicle vehicle) => vehicle.Travelled >= StopAt(vehicle) - 0.01f;

        public void Constrain(float carGap, float motorbikeGap)
        {
            for (int i = 0; i < Vehicles.Count; i++)
            {
                Vehicle vehicle = Vehicles[i];
                float limit = StopAt(vehicle);
                if (i > 0)
                {
                    Vehicle ahead = Vehicles[i - 1];
                    float gap = vehicle.Spec.IsMotorbike ? motorbikeGap : carGap;
                    limit = Mathf.Min(limit, ahead.Travelled - ahead.Spec.HalfLength - gap - vehicle.Spec.HalfLength);
                }
                vehicle.Limit = limit;
            }
        }

        /// <summary>Whether a new vehicle fits at the leg's start behind the last one.</summary>
        public bool HasRoom(float halfLength, float gap)
        {
            if (Vehicles.Count == 0) return true;
            Vehicle last = Vehicles[Vehicles.Count - 1];
            return last.Travelled - last.Spec.HalfLength >= halfLength + gap;
        }
    }
}
```

`Runtime/Gates/Barriers.cs`:

```csharp
using System.Collections.Generic;
using SmartParkingSim.Bridge;
using SmartParkingSim.Core;
using SmartParkingSim.Lot;
using SmartParkingSim.Vehicles;
using UnityEngine;

namespace SmartParkingSim.Gates
{
    /// <summary>
    /// The four barrier arms (spec section 6.1). An arm moves only on Traffic's
    /// barrier actions, which come from the platform's OPEN, a pass-through or the
    /// auto-close; each is published as the gate node's retained GateStatus.
    /// </summary>
    public sealed class Barriers
    {
        public const float SwingDegPerS = 90f;

        private readonly IReadOnlyDictionary<string, Transform> _arms;
        private readonly ISimBridge _bridge;
        private readonly Dictionary<string, float> _angle = new Dictionary<string, float>();
        private readonly Dictionary<string, float> _target = new Dictionary<string, float>();

        public Barriers(IReadOnlyDictionary<string, Transform> arms, ISimBridge bridge)
        {
            _arms = arms;
            _bridge = bridge;
            foreach (string gateId in arms.Keys)
            {
                _angle[gateId] = 0f;
                _target[gateId] = 0f;
            }
        }

        public bool IsUp(string gateId) =>
            _angle.TryGetValue(gateId, out float angle) && angle >= LotBuilder.OpenArmAngle - 10f;

        public void Apply(BarrierAction action)
        {
            if (!_arms.ContainsKey(action.GateId)) return;
            _target[action.GateId] = action.IsOpen ? LotBuilder.OpenArmAngle : 0f;
            Publish(action.GateId, action.IsOpen, action.Action, action.Reason);
        }

        /// <summary>Every barrier closed, as each gate node reports when it connects.</summary>
        public void ReportAllClosed(string reason)
        {
            foreach (string gateId in _arms.Keys)
            {
                _target[gateId] = 0f;
                Publish(gateId, false, GateAction.Close, reason);
            }
        }

        public void Step(float dt)
        {
            foreach (KeyValuePair<string, Transform> arm in _arms)
            {
                float angle = Mathf.MoveTowards(_angle[arm.Key], _target[arm.Key], SwingDegPerS * dt);
                _angle[arm.Key] = angle;
                arm.Value.localRotation = Quaternion.Euler(0f, 0f, angle);
            }
        }

        private void Publish(string gateId, bool isOpen, string action, string reason)
        {
            var status = new GateStatus
            {
                event_id = Uuid7.NewString(),
                node_id = gateId,
                ts = SimServices.Now,
                sim = true,
                online = true,
                barrier = isOpen ? BarrierState.Open : BarrierState.Closed,
                last_action = action,
                last_reason = reason,
            };
            _bridge.Publish(gateId, MqttTopics.GateStatus(gateId), status, qos: 1, retain: true);
        }
    }
}
```

`Runtime/Vehicles/TrafficDirector.cs`:

```csharp
using System;
using System.Collections.Generic;
using System.Linq;
using SmartParkingSim.Bridge;
using SmartParkingSim.Core;
using SmartParkingSim.Gates;
using SmartParkingSim.Generated;
using SmartParkingSim.Lot;
using UnityEngine;

namespace SmartParkingSim.Vehicles
{
    /// <summary>
    /// The glue between Traffic and the scene (spec sections 4.3, 4.4, 6.1): it
    /// draws Poisson arrivals per class, spawns and moves the vehicles, turns their
    /// physical milestones into Traffic's events, and publishes what Traffic
    /// decides as the gate nodes would.
    /// </summary>
    public sealed class TrafficDirector
    {
        public readonly Traffic Traffic;
        public readonly Barriers Barriers;
        public bool ArrivalsOn = true;

        private readonly SimConfig _config;
        private readonly SimRandom _rng;
        private readonly ISimBridge _bridge;
        private readonly Dictionary<Journey, Vehicle> _vehicles = new Dictionary<Journey, Vehicle>();
        private readonly Dictionary<string, FollowLane> _lanes = new Dictionary<string, FollowLane>();
        private readonly Dictionary<string, Queue<(Journey journey, VehicleSpec spec)>> _waiting =
            new Dictionary<string, Queue<(Journey, VehicleSpec)>>();
        private double _nextMotorbike = double.MaxValue;
        private double _nextCar = double.MaxValue;
        private int _spawned;

        public TrafficDirector(Traffic traffic, Barriers barriers, SimConfig config, SimRandom rng, ISimBridge bridge)
        {
            Traffic = traffic;
            Barriers = barriers;
            _config = config;
            _rng = rng;
            _bridge = bridge;
            foreach (GateData gate in LotData.Gates)
            {
                _lanes[gate.NodeId] = new FollowLane();
                _waiting[gate.NodeId] = new Queue<(Journey, VehicleSpec)>();
            }
        }

        public IEnumerable<Vehicle> Vehicles => _vehicles.Values;

        /// <summary>Schedule the first arrival of each class.</summary>
        public void Start(double now)
        {
            _nextMotorbike = now + _rng.Exponential(_config.motorbikeArrivalMeanS);
            _nextCar = now + _rng.Exponential(_config.carArrivalMeanS);
        }

        public Journey ArriveNow(string vehicleClass, double now)
        {
            Journey journey = Traffic.Arrive(vehicleClass, now);
            if (journey != null)
            {
                VehicleSpec spec = VehicleCatalog.For(journey.VehicleClass, journey.VehicleType, _rng);
                _waiting[journey.EntryGate].Enqueue((journey, spec));
            }
            return journey;
        }

        public void Update(double now, float dt)
        {
            if (ArrivalsOn)
            {
                if (now >= _nextMotorbike)
                {
                    ArriveNow("motorbike", now);
                    _nextMotorbike = now + _rng.Exponential(_config.motorbikeArrivalMeanS);
                }
                if (now >= _nextCar)
                {
                    ArriveNow("car", now);
                    _nextCar = now + _rng.Exponential(_config.carArrivalMeanS);
                }
            }
            SpawnWaiting();
            Perform(Traffic.Tick(now));
            foreach (FollowLane lane in _lanes.Values) lane.Constrain(_config.carGap, _config.motorbikeGap);
            foreach (Vehicle vehicle in _vehicles.Values.ToList())
            {
                vehicle.Step(dt, now);
                React(vehicle, now);
            }
            Barriers.Step(dt);
        }

        public void OnCommand(string gateId, GateCommand command, double now) =>
            Perform(Traffic.OnCommand(gateId, command.action, command.session_id, command.auto_close_s,
                command.reason, now));

        /// <summary>Remove every vehicle from the scene.</summary>
        public void Clear()
        {
            foreach (Vehicle vehicle in _vehicles.Values) vehicle.Despawn();
            _vehicles.Clear();
            foreach (FollowLane lane in _lanes.Values) lane.Vehicles.Clear();
        }

        private void SpawnWaiting()
        {
            foreach (KeyValuePair<string, Queue<(Journey journey, VehicleSpec spec)>> gate in _waiting)
            {
                FollowLane lane = _lanes[gate.Key];
                while (gate.Value.Count > 0)
                {
                    (Journey journey, VehicleSpec spec) = gate.Value.Peek();
                    if (!lane.HasRoom(spec.HalfLength, Gap(spec))) break;
                    gate.Value.Dequeue();
                    Color colour = VehicleFactory.ParseHex(Draws.Hex(journey.ColorName));
                    var vehicle = new Vehicle(spec, journey, colour, $"{journey.VehicleType} {journey.CardUid} #{++_spawned}");
                    vehicle.Place(Paths.SpawnPoint(journey.EntryGate), Vector2.down);
                    vehicle.Follow("approach", Paths.EntryApproach(journey.EntryGate, SpeedsFor(spec)));
                    lane.Vehicles.Add(vehicle);
                    _vehicles[journey] = vehicle;
                }
            }
        }

        private void React(Vehicle vehicle, double now)
        {
            Journey journey = vehicle.Journey;
            Speeds speeds = SpeedsFor(vehicle.Spec);
            switch (vehicle.Leg)
            {
                case "approach":
                {
                    FollowLane lane = _lanes[journey.EntryGate];
                    if (journey.Phase == Phase.Done)
                    {
                        lane.Vehicles.Remove(vehicle);
                        vehicle.Follow("away", Paths.TurnAway(journey.EntryGate, speeds));
                    }
                    else if (journey.Phase == Phase.EntryQueue && StoodAtLine(lane, vehicle, now))
                    {
                        Perform(Traffic.AtBarrier(journey, now));
                    }
                    else if (journey.Phase == Phase.EntryPassing && Barriers.IsUp(journey.EntryGate))
                    {
                        lane.Vehicles.Remove(vehicle);
                        vehicle.Follow("in", journey.Bay != null
                            ? Paths.EntryToBay(journey.EntryGate, journey.Bay.Data, vehicle.Spec, speeds)
                            : Paths.EntryToExit(journey.EntryGate, speeds));
                    }
                    break;
                }
                case "in":
                    if (journey.Phase == Phase.EntryPassing
                        && (Cleared(vehicle, journey.EntryGate, south: true) || vehicle.Arrived))
                    {
                        Perform(Traffic.ClearedBarrier(journey, now));
                    }
                    if (!vehicle.Arrived) break;
                    if (journey.Bay == null) JoinExit(vehicle, now);
                    else if (journey.Phase == Phase.DrivingIn) Traffic.Parked(journey, now);
                    else if (journey.Phase == Phase.DrivingOut) vehicle.Follow("out", Paths.BayToExit(journey.Bay.Data, speeds));
                    break;
                case "out":
                    if (vehicle.Arrived) JoinExit(vehicle, now);
                    break;
                case "exit":
                {
                    FollowLane lane = _lanes[journey.ExitGate];
                    if (journey.Phase == Phase.Done)
                    {
                        // The hold ran out with no release: the vehicle is removed.
                        lane.Vehicles.Remove(vehicle);
                        Remove(vehicle);
                    }
                    else if (journey.Phase == Phase.ExitQueue && StoodAtLine(lane, vehicle, now))
                    {
                        Perform(Traffic.AtBarrier(journey, now));
                    }
                    else if (journey.Phase == Phase.ExitPassing && Barriers.IsUp(journey.ExitGate))
                    {
                        lane.Vehicles.Remove(vehicle);
                        vehicle.Follow("depart", Paths.Depart(journey.ExitGate, speeds));
                    }
                    break;
                }
                case "depart":
                    if (journey.Phase == Phase.ExitPassing
                        && (Cleared(vehicle, journey.ExitGate, south: false) || vehicle.Arrived))
                    {
                        Perform(Traffic.ClearedBarrier(journey, now));
                    }
                    if (vehicle.Arrived) Remove(vehicle);
                    break;
                case "away":
                    if (vehicle.Arrived) Remove(vehicle);
                    break;
            }
        }

        private void JoinExit(Vehicle vehicle, double now)
        {
            Journey journey = vehicle.Journey;
            Traffic.ReachedExit(journey, now);
            _lanes[journey.ExitGate].Vehicles.Add(vehicle);
            vehicle.Follow("exit", Paths.ExitApproach(journey.ExitGate, SpeedsFor(vehicle.Spec)));
        }

        private bool StoodAtLine(FollowLane lane, Vehicle vehicle, double now) =>
            lane.Head == vehicle && lane.AtLine(vehicle) && !double.IsNaN(vehicle.StoppedSince)
            && now - vehicle.StoppedSince >= _config.presenceStableS;

        /// <summary>The rear is half a metre past the barrier line, in the direction of travel.</summary>
        private static bool Cleared(Vehicle vehicle, string gateId, bool south)
        {
            float line = Paths.Gate(gateId).Barrier.y;
            return south ? vehicle.Rear.y < line - 0.5f : vehicle.Rear.y > line + 0.5f;
        }

        private void Remove(Vehicle vehicle)
        {
            vehicle.Despawn();
            _vehicles.Remove(vehicle.Journey);
        }

        private void Perform(List<SimAction> actions)
        {
            foreach (SimAction action in actions)
            {
                switch (action)
                {
                    case CaptureAction capture:
                        PublishCapture(capture);
                        break;
                    case CardTapAction tap:
                        PublishTap(tap);
                        break;
                    case BarrierAction barrier:
                        Barriers.Apply(barrier);
                        break;
                }
            }
        }

        /// <summary>The lane camera's capture: plate, type and colour from the vehicle's record (doc 05 section 7).</summary>
        private void PublishCapture(CaptureAction capture)
        {
            var message = new GateEvent
            {
                event_id = Uuid7.NewString(),
                node_id = capture.GateId,
                ts = SimServices.Now,
                sim = true,
                direction = capture.Direction,
                plate_norm = capture.Plate,
                plate_text = Plates.Format(capture.Plate),
                plate_conf = capture.Plate != null ? Math.Round((double)_rng.Range(0.86f, 0.99f), 3) : (double?)null,
                vehicle_class = capture.VehicleClass,
                vehicle_type = capture.VehicleType,
                color_name = capture.ColorName,
                color_hex = Draws.Hex(capture.ColorName),
                needs_review = capture.Plate == null,
            };
            _bridge.Publish(capture.GateId, MqttTopics.GateEvent(capture.GateId), message);
        }

        private void PublishTap(CardTapAction tap)
        {
            var message = new CardEvent
            {
                event_id = Uuid7.NewString(),
                node_id = tap.GateId,
                ts = SimServices.Now,
                sim = true,
                card_uid = tap.CardUid,
                direction = tap.Direction,
                session_id = tap.SessionId,
            };
            _bridge.Publish(tap.GateId, MqttTopics.GateCard(tap.GateId), message);
        }

        private float Gap(VehicleSpec spec) => spec.IsMotorbike ? _config.motorbikeGap : _config.carGap;

        private Speeds SpeedsFor(VehicleSpec spec) => Speeds.For(spec, _config);
    }
}
```

`Runtime/Vehicles/Obstacles.cs`:

```csharp
using System.Collections.Generic;
using System.Linq;
using SmartParkingSim.Core;
using SmartParkingSim.Generated;
using UnityEngine;

namespace SmartParkingSim.Vehicles
{
    /// <summary>
    /// A bin in a free bay now and then, on the SplObstacle layer: an echo for
    /// the sonar, nothing for the camera, so the two sources disagree for a
    /// documented reason (spec section 4.4; the timings are mock_publisher.py's).
    /// One at a time; never a bay a vehicle is heading for.
    /// </summary>
    public sealed class Obstacles
    {
        private readonly IReadOnlyList<Bay> _bays;
        private readonly SimConfig _config;
        private readonly SimRandom _rng;
        private double _next = double.MaxValue;
        private double _until;
        private GameObject _bin;

        public Obstacles(IReadOnlyList<Bay> bays, SimConfig config, SimRandom rng)
        {
            _bays = bays;
            _config = config;
            _rng = rng;
        }

        public Bay Current { get; private set; }

        public void Start(double now) =>
            _next = now + _rng.Range(_config.obstacleEveryMinS, _config.obstacleEveryMaxS);

        public void Update(double now)
        {
            if (Current != null && now >= _until) Remove(now);
            if (Current != null || !_config.enableObstacles || now < _next) return;
            List<Bay> free = _bays.Where(b => b.IsFree).ToList();
            if (free.Count == 0)
            {
                _next = now + 30.0;
                return;
            }
            Current = _rng.Pick(free);
            Current.Obstacle = true;
            float duration = _rng.Range(_config.obstacleForMinS, _config.obstacleForMaxS);
            _until = now + duration;
            // Under the bay's sonar, where a bin left in the bay would stand.
            Vector3 mount = LotData.SonarMounts.First(m => m.BayCode == Current.Code).Position;
            _bin = VehicleFactory.BuildObstacle($"Bin {Current.Code}");
            _bin.transform.position = new Vector3(mount.x, 0f, mount.z);
            Debug.Log($"[sim] obstacle in {Current.Code} from {SimServices.Now:o} for {duration:0} s " +
                      "(camera: free, sonar: occupied)");
        }

        public void Clear()
        {
            if (Current != null) Remove(0.0);
        }

        private void Remove(double now)
        {
            Current.Obstacle = false;
            VehicleFactory.DestroyNow(_bin);
            Debug.Log($"[sim] obstacle removed from {Current.Code} at {SimServices.Now:o}");
            Current = null;
            _bin = null;
            _next = now + _rng.Range(_config.obstacleEveryMinS, _config.obstacleEveryMaxS);
        }
    }
}
```

- [ ] **Step 6: Run the tests**

Run: `CHECK --only unity`
Expected: pass, `67 passed, 0 failed, 0 skipped of 67` (42 before; 5 paths, 14 traffic, 6 scene).
The whole-trip test simulates up to 2000 s in 50 ms steps; it takes a few seconds.

- [ ] **Step 7: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3 add sim/unity/Assets/SmartParkingSim
```
```bash
git -C D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3 commit -m "feat: vehicles arrive, queue, park and leave on journeys ported from the mock" -m "Plan 3 task 5 (spec 2026-10-05 sections 3.3, 4.3, 4.4, 6.1). Paths from LotData with a one-way central road; Traffic ports journeys.py with physical milestones, SIMU guest cards and a full class still reaching the gate; vehicles follow their legs kinematically and queue at the barriers; the arms move only on barrier actions and publish retained statuses; bins go in free bays." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 6: The sonar

Spec §5.1, and the sensor-major sweep clarification. 60 virtual sonars on 6 nodes: each casts a
13-ray cone and hears the nearest echo; each node sweeps its ten sensors strictly one after another,
takes the median of five pings, rejects readings outside 0.05–4.00 m, calls a bay occupied below
1.90 m, confirms on 2 of 3, and publishes one `SensorReadings` per decision, stamped at that sensor's
last ping, on change and on the 60 s keep-alive.

**Files** (under `sim/unity/Assets/SmartParkingSim/`):
- Create: `Runtime/Sensors/Cone.cs`, `Runtime/Sensors/VirtualSonar.cs`, `Runtime/Sensors/SonarSweep.cs`,
  `Runtime/Sensors/SonarNode.cs`
- Test: `Tests/EditMode/SonarTests.cs`

**Interfaces:**
- Consumes: `SimConfig` (the `sonar*` fields, `confirmN`, `confirmM`, `keepAliveS`), `SimRandom`,
  `SonarMount`, `LotData.SonarMounts`, `SlotFilter`, `EmissionPolicy`, `ISimBridge`,
  `RecordingBridge` (its `DownNodes`), `MqttTopics.SensorReadings`, `Uuid7`, the DTOs
  `SensorReadings`, `SensorReading` and `SlotState` (Tasks 1–3); `VehicleFactory.DestroyNow` (Task 4).
- Produces:
  - `Cone.Directions(Vector3 axis, float beamAngleDeg) -> List<Vector3>` (13 rays).
  - `VirtualSonar(SonarMount mount, SimConfig config, SimRandom rng)`: `Ping() -> float?`, `BayCode`, `Index`.
  - `SonarPing` (`Sensor`, `Number`, `At`); `SonarSweep(int sensors, int pingsPerSensor, double intervalS, double start)`:
    `Due(double now) -> List<SonarPing>`, `SweepS`.
  - `SonarNode(string nodeId, IEnumerable<SonarMount> mounts, Func<int, float?> ping, SimConfig config,
    ISimBridge bridge, double start)`: `Tick(double now, Func<double, DateTime> utcAt)`, `StateOf(int index)`,
    `NodeId`. Physics must be in step before `Tick` (`Physics.SyncTransforms()`, Task 8's runner does it
    once a frame).

- [ ] **Step 1: Write the failing tests**

`Tests/EditMode/SonarTests.cs`:

```csharp
using System;
using System.Collections.Generic;
using System.Linq;
using NUnit.Framework;
using SmartParkingSim.Bridge;
using SmartParkingSim.Core;
using SmartParkingSim.Generated;
using SmartParkingSim.Sensors;
using SmartParkingSim.Vehicles;
using UnityEngine;

namespace SmartParkingSim.Tests
{
    /// <summary>Spec 2026-10-05 sections 5.1 and 8.2; doc 04 sections 4.4 and 4.5.</summary>
    public class SonarTests
    {
        private static readonly DateTime Epoch = new DateTime(2026, 10, 6, 0, 0, 0, DateTimeKind.Utc);
        private readonly List<GameObject> _made = new List<GameObject>();

        private static SimConfig Quiet() => new SimConfig
        {
            sonarNoiseSigma = 0f, sonarDropoutProbability = 0f, sonarScatterProbability = 0f,
        };

        private GameObject Box(Vector3 centre, Vector3 size)
        {
            GameObject box = GameObject.CreatePrimitive(PrimitiveType.Cube);
            box.transform.position = centre;
            box.transform.localScale = size;
            _made.Add(box);
            return box;
        }

        private static float PingAtOrigin()
        {
            Physics.SyncTransforms();
            var mount = new SonarMount("T-01", "sonar-test", 0, new Vector3(0f, 2.4f, 0f));
            return new VirtualSonar(mount, Quiet(), new SimRandom(1)).Ping().Value;
        }

        private static void Run(SonarNode node, double from, double to)
        {
            for (double t = from; t < to; t += 0.05) node.Tick(t, s => Epoch.AddSeconds(s));
        }

        private static List<SonarMount> MountsOfM1() =>
            LotData.SonarMounts.Where(m => m.NodeId == "sonar-m1").ToList();

        [SetUp]
        public void Ground() => Box(new Vector3(0f, -0.05f, 0f), new Vector3(20f, 0.1f, 20f));

        [TearDown]
        public void Clear()
        {
            foreach (GameObject made in _made) VehicleFactory.DestroyNow(made);
            _made.Clear();
        }

        [Test]
        public void The_cone_is_thirteen_rays_with_its_edge_at_half_the_beam_angle()
        {
            List<Vector3> rays = Cone.Directions(Vector3.down, 30f);
            Assert.AreEqual(13, rays.Count);
            List<float> angles = rays.Select(r => Vector3.Angle(Vector3.down, r)).ToList();
            Assert.AreEqual(1, angles.Count(a => a < 0.01f));
            Assert.AreEqual(6, angles.Count(a => Mathf.Abs(a - 7.5f) < 0.01f));
            Assert.AreEqual(6, angles.Count(a => Mathf.Abs(a - 15f) < 0.01f));
        }

        [Test]
        public void The_sweep_is_strict_round_robin_one_sensor_after_another()
        {
            var sweep = new SonarSweep(10, 5, 0.06, 100.0);
            Assert.AreEqual(3.0, sweep.SweepS, 1e-9);
            List<SonarPing> first = sweep.Due(102.999);
            Assert.AreEqual(50, first.Count);
            CollectionAssert.AreEqual(Enumerable.Range(0, 50).Select(k => k / 5), first.Select(p => p.Sensor));
            CollectionAssert.AreEqual(Enumerable.Range(0, 50).Select(k => k % 5), first.Select(p => p.Number));
            Assert.AreEqual(101.14, first[19].At, 1e-9, "sensor 3's last ping");
            SonarPing next = sweep.Due(103.0).Single();
            Assert.AreEqual(0, next.Sensor);
            Assert.AreEqual(103.0, next.At, 1e-9);
        }

        [Test]
        public void A_late_tick_fires_every_missed_ping_once_in_order()
        {
            var sweep = new SonarSweep(10, 5, 0.06, 100.0);
            List<SonarPing> due = sweep.Due(100.5);
            Assert.AreEqual(9, due.Count);
            CollectionAssert.IsOrdered(due.Select(p => p.At));
            Assert.IsEmpty(sweep.Due(100.5));
        }

        [Test]
        public void Over_an_empty_bay_the_sonar_hears_the_floor_at_2_40_m()
        {
            Assert.AreEqual(2.40f, PingAtOrigin(), 1e-3f);
        }

        [Test]
        public void A_box_under_the_sensor_reads_its_top()
        {
            Box(new Vector3(0f, 0.55f, 0f), new Vector3(0.6f, 1.1f, 0.6f));
            Assert.AreEqual(1.30f, PingAtOrigin(), 1e-3f);
        }

        [TestCase(1.10f, TestName = "A handlebar in the next bay stays unseen at 30 degrees")]
        [TestCase(0.78f, TestName = "A saddle in the next bay stays unseen at 30 degrees")]
        [TestCase(0.55f, TestName = "A low scooter in the next bay stays unseen at 30 degrees")]
        public void A_part_in_the_next_bay_stays_unseen(float height)
        {
            // Doc 04 section 4.4: the next bike's nearest part is 0.15 m inside its
            // own bay, 0.65 m from this sensor's axis.
            Box(new Vector3(0.8f, height / 2f, 0f), new Vector3(0.3f, height, 1.0f));
            Assert.AreEqual(2.40f, PingAtOrigin(), 1e-3f);
        }

        [Test]
        public void A_node_takes_the_median_rejects_out_of_range_and_confirms_on_two_of_three()
        {
            var bridge = new RecordingBridge();
            var scripted = new float?[] { 1.5f, 1.6f, 9.0f, 1.55f, null };
            var pings = new int[10];
            Func<int, float?> ping = sensor =>
            {
                int number = pings[sensor]++ % 5;
                return sensor == 0 ? scripted[number] : 2.4f;
            };
            var node = new SonarNode("sonar-m1", MountsOfM1(), ping, Quiet(), bridge, 0.0);
            Run(node, 0.0, 3.0);
            Assert.IsEmpty(bridge.Published, "one sweep confirms nothing");
            Run(node, 3.0, 6.0);
            Assert.AreEqual(SlotState.Occupied, node.StateOf(0));
            List<SensorReadings> messages = bridge.Published.Select(m => (SensorReadings)m.Payload).ToList();
            Assert.AreEqual(10, messages.Count);
            Assert.IsTrue(messages.All(m => m.readings.Count == 1 && m.sim == true));
            SensorReading first = messages[0].readings[0];
            Assert.AreEqual("M1-01", first.slot_id);
            Assert.AreEqual(1550, first.distance_mm, "the median of 1.50, 1.60 and 1.55; 9.0 and the lost echo rejected");
            Assert.AreEqual(SlotState.Occupied, first.raw_state);
            Assert.AreEqual(3240.0, (messages[0].ts - Epoch).TotalMilliseconds, 1.0, "stamped at its own last ping");
            for (int i = 1; i < messages.Count; i++)
                Assert.AreEqual(300.0, (messages[i].ts - messages[i - 1].ts).TotalMilliseconds, 1.0);
            Assert.IsTrue(bridge.Published.All(m => m.Topic == "spl/v1/sensor/sonar-m1/readings"));
        }

        [Test]
        public void A_node_publishes_on_change_and_on_its_keep_alive_and_not_while_it_is_down()
        {
            var bridge = new RecordingBridge();
            SimConfig config = Quiet();
            config.keepAliveS = 31f;
            var node = new SonarNode("sonar-m1", MountsOfM1(), _ => 2.4f, config, bridge, 0.0);
            Run(node, 0.0, 39.0);
            Assert.AreEqual(20, bridge.Published.Count, "confirmed at sweep 1, kept alive at sweep 12");
            bridge.DownNodes.Add("sonar-m1");
            Run(node, 39.0, 54.0);
            Assert.AreEqual(20, bridge.Published.Count, "nothing while the node is down");
            bridge.DownNodes.Remove("sonar-m1");
            Run(node, 54.0, 57.0);
            Assert.AreEqual(30, bridge.Published.Count, "every bay again on its first sweep back");
        }
    }
}
```

- [ ] **Step 2: Run them to see them fail**

Run: `CHECK --only unity`
Expected: FAIL — the test assembly does not compile (`Cone`, `VirtualSonar`, `SonarSweep`, `SonarNode`
do not exist).

- [ ] **Step 3: The cone and the sensor**

`Runtime/Sensors/Cone.cs`:

```csharp
using System.Collections.Generic;
using UnityEngine;

namespace SmartParkingSim.Sensors
{
    /// <summary>
    /// The rays of an ultrasonic cone (spec section 5.1): the axis, and rings of
    /// six at θ/4 and θ/2. The outer ring is the beam's edge, the boundary doc 04
    /// section 4.1's footprint D(d) = 2·d·tan(θ/2) describes.
    /// </summary>
    public static class Cone
    {
        public const int RingSegments = 6;

        public static List<Vector3> Directions(Vector3 axis, float beamAngleDeg)
        {
            axis = axis.normalized;
            Vector3 helper = Mathf.Abs(axis.y) < 0.99f ? Vector3.up : Vector3.forward;
            Vector3 side = Vector3.Cross(axis, helper).normalized;
            var rays = new List<Vector3> { axis };
            float half = beamAngleDeg / 2f;
            foreach (float tilt in new[] { half / 2f, half })
            {
                Vector3 tilted = Quaternion.AngleAxis(tilt, side) * axis;
                for (int i = 0; i < RingSegments; i++)
                    rays.Add(Quaternion.AngleAxis(360f * i / RingSegments, axis) * tilted);
            }
            return rays;
        }
    }
}
```

`Runtime/Sensors/VirtualSonar.cs`:

```csharp
using System.Collections.Generic;
using SmartParkingSim.Core;
using UnityEngine;

namespace SmartParkingSim.Sensors
{
    /// <summary>
    /// One overhead ultrasonic sensor at its generated mount (doc 04 sections
    /// 4.1-4.4). A transducer radiates a cone and reports the FIRST echo, so the
    /// reading is the nearest hit across the cone's rays: vehicles, bins and the
    /// floor, which reads 2.40 m. Three faults are injected, each named in the
    /// sources: Gaussian noise, a lost echo (a timeout), and curved-surface
    /// scatter, where a hit more than 30 degrees off-axis returns nothing (FR-6.7).
    /// Range rejection is the node's job, as on the hardware.
    /// </summary>
    public sealed class VirtualSonar
    {
        public readonly string BayCode;
        public readonly int Index;
        public readonly Vector3 Position;

        private readonly SimConfig _config;
        private readonly SimRandom _rng;
        private readonly List<Vector3> _rays;

        public VirtualSonar(SonarMount mount, SimConfig config, SimRandom rng)
        {
            BayCode = mount.BayCode;
            Index = mount.Index;
            Position = mount.Position;
            _config = config;
            _rng = rng;
            _rays = Cone.Directions(Vector3.down, config.sonarBeamAngleDeg);
        }

        /// <summary>One ping: the nearest echo in metres, or null for a lost echo.</summary>
        public float? Ping()
        {
            if (_rng.Chance(_config.sonarDropoutProbability)) return null;
            float best = float.MaxValue;
            foreach (Vector3 ray in _rays)
            {
                if (!Physics.Raycast(Position, ray, out RaycastHit hit, _config.sonarMaxRange * 1.5f,
                        Physics.DefaultRaycastLayers, QueryTriggerInteraction.Ignore))
                {
                    continue;
                }
                float incidence = Vector3.Angle(-ray, hit.normal);
                if (incidence > _config.sonarScatterAngleDeg && _rng.Chance(_config.sonarScatterProbability)) continue;
                if (hit.distance < best) best = hit.distance;
            }
            if (best == float.MaxValue) return null;
            return best + _rng.Gaussian(0f, _config.sonarNoiseSigma);
        }
    }
}
```

- [ ] **Step 4: The sweep and the node**

`Runtime/Sensors/SonarSweep.cs`:

```csharp
using System.Collections.Generic;

namespace SmartParkingSim.Sensors
{
    public readonly struct SonarPing
    {
        public readonly int Sensor;
        /// <summary>0 to pings-per-sensor - 1 within the sensor's turn.</summary>
        public readonly int Number;
        /// <summary>Its scheduled time, in simulation seconds.</summary>
        public readonly double At;

        public SonarPing(int sensor, int number, double at)
        {
            Sensor = sensor;
            Number = number;
            At = at;
        }
    }

    /// <summary>
    /// Doc 04 section 4.5's firing order, sensor-major: sensor 0 pings five times
    /// 60 ms apart, then sensor 1, and so on, a 3.0 s sweep of ten. No two
    /// sensors ever fire together, so a stale echo cannot reach a neighbour. The
    /// schedule is fixed in advance; a late frame fires every ping it missed, in
    /// order, each stamped with its own scheduled time.
    /// </summary>
    public sealed class SonarSweep
    {
        private readonly int _sensors;
        private readonly int _pings;
        private readonly double _interval;
        private readonly double _start;
        private long _next;

        public SonarSweep(int sensors, int pingsPerSensor, double intervalS, double start)
        {
            _sensors = sensors;
            _pings = pingsPerSensor;
            _interval = intervalS;
            _start = start;
        }

        public double SweepS => _sensors * _pings * _interval;

        public List<SonarPing> Due(double now)
        {
            var due = new List<SonarPing>();
            while (TimeOf(_next) <= now + 1e-9)
            {
                long k = _next++;
                int inSweep = (int)(k % (_sensors * _pings));
                due.Add(new SonarPing(inSweep / _pings, inSweep % _pings, TimeOf(k)));
            }
            return due;
        }

        private double TimeOf(long k) => _start + k * _interval;
    }
}
```

`Runtime/Sensors/SonarNode.cs`:

```csharp
using System;
using System.Collections.Generic;
using System.Linq;
using SmartParkingSim.Bridge;
using SmartParkingSim.Core;

namespace SmartParkingSim.Sensors
{
    /// <summary>
    /// One sonar node and its ten sensors (doc 04 section 4.5, spec section 5.1):
    /// the sweep, the median of five, the 0.05-4.00 m reject range, the 1.90 m
    /// threshold and SlotFilter's 2-of-3. Each decision is its own SensorReadings
    /// message, stamped at that sensor's last ping, with raw_state the filtered
    /// state; batching ten under one timestamp would claim they were simultaneous.
    /// A bay goes out when its state changes or its keep-alive is due (doc 06
    /// section 4.3), or every sweep with sonarPublishEverySweep.
    /// </summary>
    public sealed class SonarNode
    {
        public readonly string NodeId;

        private readonly List<SonarMount> _mounts;
        private readonly Func<int, float?> _ping;
        private readonly SimConfig _config;
        private readonly ISimBridge _bridge;
        private readonly SonarSweep _sweep;
        private readonly SlotFilter[] _filters;
        private readonly List<float>[] _samples;
        private EmissionPolicy _policy;
        private bool _wasUp = true;

        public SonarNode(string nodeId, IEnumerable<SonarMount> mounts, Func<int, float?> ping, SimConfig config,
                         ISimBridge bridge, double start)
        {
            NodeId = nodeId;
            _mounts = mounts.OrderBy(m => m.Index).ToList();
            _ping = ping;
            _config = config;
            _bridge = bridge;
            _sweep = new SonarSweep(_mounts.Count, config.sonarPingsPerSensor, config.sonarPingIntervalS, start);
            _filters = _mounts.Select(_ => new SlotFilter(config.confirmN, config.confirmM)).ToArray();
            _samples = _mounts.Select(_ => new List<float>()).ToArray();
            _policy = new EmissionPolicy(config.keepAliveS);
        }

        public string StateOf(int index) => _filters[index].State;

        /// <summary>Fire every ping due by now and decide each sensor whose turn ended.</summary>
        public void Tick(double now, Func<double, DateTime> utcAt)
        {
            bool up = _bridge.IsNodeUp(NodeId);
            // Back from a dropout: every bay goes out again, as after a reconnect.
            if (up && !_wasUp) _policy = new EmissionPolicy(_config.keepAliveS);
            _wasUp = up;
            foreach (SonarPing ping in _sweep.Due(now))
            {
                float? distance = _ping(ping.Sensor);
                if (distance.HasValue && distance.Value >= _config.sonarMinRange && distance.Value <= _config.sonarMaxRange)
                    _samples[ping.Sensor].Add(distance.Value);
                if (ping.Number == _config.sonarPingsPerSensor - 1) Decide(ping.Sensor, ping.At, utcAt, up);
            }
        }

        private void Decide(int sensor, double at, Func<double, DateTime> utcAt, bool up)
        {
            float? median = Median(_samples[sensor]);
            _samples[sensor].Clear();
            string candidate = SlotFilter.CandidateFromDistance(
                median, _config.sonarMountHeight, _config.sonarOccupiedMargin, _config.sonarFreeMargin);
            SlotFilter filter = _filters[sensor];
            bool changed = filter.Offer(candidate);
            if (!up || filter.State == SlotState.Unknown) return;
            SonarMount mount = _mounts[sensor];
            if (!_config.sonarPublishEverySweep && !_policy.ShouldPublish(mount.BayCode, changed, at)) return;
            var message = new SensorReadings
            {
                event_id = Uuid7.NewString(),
                node_id = NodeId,
                ts = utcAt(at),
                sim = true,
                readings = new List<SensorReading>
                {
                    new SensorReading
                    {
                        slot_id = mount.BayCode,
                        sensor_index = mount.Index,
                        distance_mm = (int)Math.Round((median ?? _config.sonarMaxRange) * 1000f),
                        raw_state = filter.State,
                    },
                },
            };
            _bridge.Publish(NodeId, MqttTopics.SensorReadings(NodeId), message, qos: 0);
        }

        private static float? Median(List<float> samples)
        {
            if (samples.Count == 0) return null;
            List<float> sorted = samples.OrderBy(s => s).ToList();
            int middle = sorted.Count / 2;
            return sorted.Count % 2 == 1 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2f;
        }
    }
}
```

- [ ] **Step 5: Run the tests**

Run: `CHECK --only unity`
Expected: pass, `77 passed, 0 failed, 0 skipped of 77` (67 before; 10 sonar, with each `TestCase`
counted).

- [ ] **Step 6: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3 add sim/unity/Assets/SmartParkingSim
```
```bash
git -C D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3 commit -m "feat: virtual sonars cast a 13-ray cone and sonar nodes sweep them sensor by sensor" -m "Plan 3 task 6 (spec 2026-10-05 section 5.1). The nearest echo with noise, lost echoes and scatter; a strict sensor-major round-robin at 60 ms; the median of five, the reject range, the 1.90 m threshold and 2-of-3; one message per decision stamped at its own last ping, on change and keep-alive." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 7: The camera and the calibration view

Spec §5.2, §5.3 (`SnapshotServer`, `push_calibration.py`). Seven virtual cameras on four zone nodes:
each renders a mask of its class's vehicles; a per-pixel bay index map turns the mask into fill
ratios (FR-5.3); the zone node filters and publishes them; the colour frame feeds the frame-health
check and the snapshot server that `/admin/zones` shows through the backend's proxy.

Projection check, made while planning: with the Task 4 bodies, a parked vehicle's mask fills at
least 0.51 of a motorbike bay and 0.48 of a car bay in its camera's image (the 0.45 threshold), and
spills at most 0.08 into a neighbouring motorbike bay and 0.29 into a neighbouring car bay (a pickup;
the dead band holds it).

**Files** (under `sim/unity/` unless the path says otherwise):
- Create: `Assets/SmartParkingSim/Runtime/Sensors/SlotIndexMap.cs`
- Create: `Assets/SmartParkingSim/Runtime/Sensors/VirtualCamera.cs` (`VirtualCamera`, `CameraResult`, `ZoneCameras`)
- Create: `Assets/SmartParkingSim/Runtime/Sensors/ZoneNode.cs`
- Create: `Assets/SmartParkingSim/Runtime/Bridge/SnapshotServer.cs`
- Keep: `Assets/SmartParkingSim/Shaders/MaskUnlit.shader` (the material swapped in for the mask)
- Rewrite: `tools/push_calibration.py`
- Test: `Assets/SmartParkingSim/Tests/EditMode/CameraTests.cs`, `platform/backend/tests/test_push_calibration.py`

**Interfaces:**
- Consumes: `CameraCapture` (Task 1); `CameraRig`, `LotData` (Task 2); `LotMath`, `SimConfig`
  (`tOccupied`, `tFree`, `zoneTickS`, `confirmN`, `confirmM`, `frameHealthMinBrightness`,
  `coveredZoneId`, `keepAliveS`), `SlotFilter`, `EmissionPolicy`, `ISimBridge`, `RecordingBridge`,
  `MqttTopics.ZoneSlots`, `Uuid7` (Task 3); `VehicleFactory.VehicleLayer` (Task 4); `Vehicle`
  (`Spec`, `ShowAs`, `Hide`, `Restore`) (Task 5); the DTOs `ZoneConfig`, `SlotConfig`, `ZoneSlots`,
  `SlotObservation`, `SlotState`; `sensor_geometry.camera_rig`, `bay_polygon` (Task 2).
- Produces:
  - `SlotIndexMap(int width, int height, IReadOnlyList<(string code, Vector2[] polygon)> bays)`: `Codes`,
    `PixelsOf(int bay)`, `Fill(byte[] mask, int bytesPerPixel) -> float[]` (rows bottom-up, as
    `ReadPixels` gives them; polygons normalised with the origin top-left, as the platform stores them).
  - `ZoneNode(string nodeId, IEnumerable<CameraRig> rigs, SimConfig config, ISimBridge bridge)`:
    `Apply(ZoneConfig)`, `Reload()`, `IsCalibrated(zoneId)`, `MapFor(zoneId)`, `TickFor(zoneId)`,
    `Report(zoneId, float[] fills, bool frameHealthy, int inferenceMs, double now, DateTime ts)`,
    `NodeId`, `ZoneIds`.
  - `VirtualCamera(CameraRig rig, string accepts, Camera camera, Material mask)`:
    `Capture(SlotIndexMap map, IEnumerable<Vehicle> vehicles, bool covered) -> CameraResult`,
    `LatestJpeg`, `Rig`, `Dispose()`. `CameraResult` (`Fills`, `Brightness`, `InferenceMs`).
  - `ZoneCameras(IEnumerable<(VirtualCamera camera, ZoneNode node)>, SimConfig, SnapshotServer)`:
    `Start(now)`, `Update(now, vehicles, utcAt)`.
  - `SnapshotServer`: `Start(int port)` (0 picks a free port), `Port`, `SetFrame(zoneId, jpeg)`,
    `Dispose()`; routes `GET /zone/{id}.jpg` (200, or 503 before a frame) and `GET /stats`
    (`{"served": {"<zone>": count}}`, used by the acceptance run's check 7).
  - `push_calibration.polygons()`, `camera_url(base, zone_id)`, `login`, `save`, `push`, `restore`,
    `DEFAULT_CAMERA_BASE`.

- [ ] **Step 1: Write the failing tests**

`Assets/SmartParkingSim/Tests/EditMode/CameraTests.cs`:

```csharp
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Net.Sockets;
using System.Text;
using NUnit.Framework;
using SmartParkingSim.Bridge;
using SmartParkingSim.Core;
using SmartParkingSim.Generated;
using SmartParkingSim.Sensors;
using UnityEngine;

namespace SmartParkingSim.Tests
{
    /// <summary>Spec 2026-10-05 sections 5.2, 5.3 and 8.2: the index map, the zone node, the snapshot server.</summary>
    public class CameraTests
    {
        private static readonly DateTime Ts = new DateTime(2026, 10, 6, 0, 0, 0, DateTimeKind.Utc);

        private static byte[] MaskWhere(int width, int height, Func<int, int, bool> set)
        {
            var mask = new byte[width * height * 3];
            for (int row = 0; row < height; row++)
            {
                for (int x = 0; x < width; x++)
                {
                    if (set(x, row)) mask[(row * width + x) * 3] = 255;
                }
            }
            return mask;
        }

        private static ZoneNode NodeM1(RecordingBridge bridge) =>
            new ZoneNode("zone-m-1", LotData.Cameras.Where(r => r.NodeId == "zone-m-1"), new SimConfig(), bridge);

        /// <summary>Zone 1's ten bays as thin strips across the image, in code order.</summary>
        private static ZoneConfig ConfigOfZone1(double? tOccupied = null, List<int> nOfM = null) => new ZoneConfig
        {
            zone_id = 1,
            ts = Ts,
            event_id = "test",
            t_occupied = tOccupied,
            n_of_m = nOfM,
            slots = LotData.Bays.Where(b => b.ZoneId == 1).Select((bay, k) => new SlotConfig
            {
                slot_id = bay.Code,
                polygon = new List<List<double>>
                {
                    new List<double> { k * 0.1, 0.0 },
                    new List<double> { k * 0.1 + 0.08, 0.0 },
                    new List<double> { k * 0.1 + 0.08, 1.0 },
                    new List<double> { k * 0.1, 1.0 },
                },
            }).ToList(),
        };

        /// <summary>M1-01 at the given fill, the other nine at 0.1.</summary>
        private static float[] Fills(float first) =>
            Enumerable.Range(0, 10).Select(k => k == 0 ? first : 0.1f).ToArray();

        private static string Get(int port, string path, out int status)
        {
            using var client = new TcpClient("127.0.0.1", port);
            using NetworkStream stream = client.GetStream();
            byte[] request = Encoding.ASCII.GetBytes($"GET {path} HTTP/1.1\r\nHost: localhost\r\n\r\n");
            stream.Write(request, 0, request.Length);
            using var reader = new StreamReader(stream, Encoding.ASCII);
            string response = reader.ReadToEnd();
            status = int.Parse(response.Split(' ')[1]);
            return response.Substring(response.IndexOf("\r\n\r\n", StringComparison.Ordinal) + 4);
        }

        [Test]
        public void A_bay_owns_the_pixels_inside_its_polygon_with_rows_bottom_up()
        {
            var topLeft = new[] { new Vector2(0f, 0f), new Vector2(0.5f, 0f), new Vector2(0.5f, 0.5f), new Vector2(0f, 0.5f) };
            var map = new SlotIndexMap(8, 4, new List<(string, Vector2[])> { ("A", topLeft) });
            Assert.AreEqual(8, map.PixelsOf(0));
            Assert.AreEqual(0f, map.Fill(MaskWhere(8, 4, (x, row) => x < 4 && row < 2), 3)[0]);
            Assert.AreEqual(1f, map.Fill(MaskWhere(8, 4, (x, row) => x < 4 && row >= 2), 3)[0]);
        }

        [Test]
        public void The_fill_ratio_is_mask_pixels_inside_over_the_polygons_pixels()
        {
            var whole = new[] { new Vector2(0f, 0f), new Vector2(1f, 0f), new Vector2(1f, 1f), new Vector2(0f, 1f) };
            var map = new SlotIndexMap(10, 10, new List<(string, Vector2[])> { ("A", whole) });
            Assert.AreEqual(100, map.PixelsOf(0));
            Assert.AreEqual(0.5f, map.Fill(MaskWhere(10, 10, (x, row) => x < 5), 3)[0], 1e-6f);
        }

        [Test]
        public void A_zone_publishes_nothing_until_its_polygons_arrive()
        {
            var bridge = new RecordingBridge();
            ZoneNode node = NodeM1(bridge);
            node.Report(1, Fills(0.6f), true, 12, 0.0, Ts);
            Assert.IsFalse(node.IsCalibrated(1));
            Assert.IsEmpty(bridge.Published);
            node.Apply(ConfigOfZone1());
            Assert.IsTrue(node.IsCalibrated(1));
            Assert.IsFalse(node.IsCalibrated(2));
            CollectionAssert.AreEqual(LotData.Bays.Where(b => b.ZoneId == 1).Select(b => b.Code), node.MapFor(1).Codes);
        }

        [Test]
        public void A_zone_confirms_on_two_of_three_and_publishes_on_change_and_keep_alive()
        {
            var bridge = new RecordingBridge();
            ZoneNode node = NodeM1(bridge);
            node.Apply(ConfigOfZone1());
            node.Report(1, Fills(0.6f), true, 12, 0.0, Ts);
            Assert.IsEmpty(bridge.Published, "one tick confirms nothing");
            node.Report(1, Fills(0.6f), true, 12, 3.0, Ts);
            Assert.AreEqual("spl/v1/zone/1/slots", bridge.Published.Single().Topic);
            var first = (ZoneSlots)bridge.Published[0].Payload;
            Assert.AreEqual(10, first.slots.Count);
            Assert.AreEqual("zone-m-1", first.node_id);
            Assert.AreEqual(true, first.sim);
            SlotObservation m101 = first.slots.Single(s => s.slot_id == "M1-01");
            Assert.AreEqual(SlotState.Occupied, m101.state);
            Assert.AreEqual(0.6, m101.fill_ratio.Value, 1e-6);
            Assert.IsTrue(first.slots.Where(s => s.slot_id != "M1-01").All(s => s.state == SlotState.Free));
            node.Report(1, Fills(0.6f), true, 12, 6.0, Ts);
            Assert.AreEqual(1, bridge.Published.Count, "nothing changed");
            node.Report(1, Fills(0.6f), true, 12, 63.0, Ts);
            Assert.AreEqual(10, ((ZoneSlots)bridge.Published[1].Payload).slots.Count, "the keep-alive");
        }

        [Test]
        public void A_frame_that_fails_its_health_check_sends_the_zones_bays_to_unknown()
        {
            var bridge = new RecordingBridge();
            ZoneNode node = NodeM1(bridge);
            node.Apply(ConfigOfZone1());
            node.Report(1, Fills(0.6f), true, 12, 0.0, Ts);
            node.Report(1, Fills(0.6f), true, 12, 3.0, Ts);
            node.Report(1, Fills(0f), false, 12, 6.0, Ts);
            var unknown = (ZoneSlots)bridge.Published.Last().Payload;
            Assert.AreEqual(10, unknown.slots.Count);
            Assert.IsTrue(unknown.slots.All(s => s.state == SlotState.Unknown && s.fill_ratio == null));
        }

        [Test]
        public void Thresholds_and_n_of_m_come_from_the_zones_config()
        {
            var bridge = new RecordingBridge();
            ZoneNode node = NodeM1(bridge);
            node.Apply(ConfigOfZone1(tOccupied: 0.7, nOfM: new List<int> { 1, 1 }));
            node.Report(1, Fills(0.6f), true, 12, 0.0, Ts);
            var first = (ZoneSlots)bridge.Published.Single().Payload;
            Assert.AreEqual(9, first.slots.Count, "1-of-1 confirms at once; 0.6 is in the new dead band");
            Assert.IsFalse(first.slots.Any(s => s.slot_id == "M1-01"));
            node.Report(1, Fills(0.75f), true, 12, 3.0, Ts);
            Assert.AreEqual(SlotState.Occupied, ((ZoneSlots)bridge.Published.Last().Payload).slots.Single().state);
        }

        [Test]
        public void The_snapshot_server_serves_each_zones_latest_frame_and_counts_what_it_served()
        {
            using var server = new SnapshotServer();
            server.Start(0);
            Get(server.Port, "/zone/3.jpg", out int before);
            Assert.AreEqual(503, before, "no frame yet");
            server.SetFrame(3, Encoding.ASCII.GetBytes("frame-3"));
            Assert.AreEqual("frame-3", Get(server.Port, "/zone/3.jpg", out int served));
            Assert.AreEqual(200, served);
            StringAssert.Contains("\"3\":1", Get(server.Port, "/stats", out int stats));
            Assert.AreEqual(200, stats);
            Get(server.Port, "/", out int missing);
            Assert.AreEqual(404, missing);
        }
    }
}
```

`platform/backend/tests/test_push_calibration.py`:

```python
"""push_calibration.py pushes sensor_geometry's polygons - plan 3, spec
2026-10-05 section 5.3. Without sim/unity - the backend image ships none - it skips."""

import importlib.util
from pathlib import Path

import pytest

from scripts import sensor_geometry
from scripts.lot_geometry import ZONES, slots_for

_PARENTS = Path(__file__).resolve().parents
TOOL = _PARENTS[3] / "sim" / "unity" / "tools" / "push_calibration.py" if len(_PARENTS) > 3 else None
if TOOL is None or not TOOL.exists():
    pytest.skip("sim/unity is not in this tree", allow_module_level=True)


def _load():
    spec = importlib.util.spec_from_file_location("spl_push_calibration", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


tool = _load()


def test_every_bay_is_pushed_through_its_own_camera():
    polygons = tool.polygons()
    assert len(polygons) == 60
    for zone in ZONES:
        rig = sensor_geometry.camera_rig(zone)
        for slot in slots_for(zone):
            assert polygons[slot.code] == sensor_geometry.bay_polygon(rig, slot), slot.code


def test_each_zone_points_at_its_snapshot_on_the_host():
    assert tool.camera_url(tool.DEFAULT_CAMERA_BASE, 3) == "http://host.docker.internal:8099/zone/3.jpg"
```

- [ ] **Step 2: Run them to see them fail**

Run: `CHECK --only backend-tests,unity`
Expected: FAIL — `test_push_calibration.py` fails (the old tool has no `polygons`), and the Unity test
assembly does not compile (`SlotIndexMap`, `ZoneNode`, `SnapshotServer` do not exist).

- [ ] **Step 3: The index map and the zone node**

`Assets/SmartParkingSim/Runtime/Sensors/SlotIndexMap.cs`:

```csharp
using System.Collections.Generic;
using System.Linq;
using SmartParkingSim.Core;
using UnityEngine;

namespace SmartParkingSim.Sensors
{
    /// <summary>
    /// Which bay each pixel of a zone camera's image belongs to, for FR-5.3:
    /// fill_ratio = mask pixels inside a bay's polygon / the polygon's pixels.
    /// Rebuilt whenever the zone's polygons change. Polygons are normalised
    /// image coordinates with the origin at the top-left, as the platform stores
    /// them; the index rows run bottom-up, as ReadPixels returns them. Where two
    /// polygons overlap, the first in code order owns the pixel.
    /// </summary>
    public sealed class SlotIndexMap
    {
        public readonly int Width;
        public readonly int Height;
        public readonly IReadOnlyList<string> Codes;

        private readonly byte[] _index;
        private readonly int[] _pixels;

        public SlotIndexMap(int width, int height, IReadOnlyList<(string code, Vector2[] polygon)> bays)
        {
            if (bays.Count > 254) throw new System.ArgumentException("at most 254 bays in one image");
            Width = width;
            Height = height;
            Codes = bays.Select(b => b.code).ToList();
            _index = new byte[width * height];
            _pixels = new int[bays.Count];
            for (int bay = 0; bay < bays.Count; bay++)
            {
                Vector2[] polygon = bays[bay].polygon.Select(p => new Vector2(p.x * width, p.y * height)).ToArray();
                int x0 = Mathf.Max(0, Mathf.FloorToInt(polygon.Min(p => p.x)));
                int x1 = Mathf.Min(width - 1, Mathf.CeilToInt(polygon.Max(p => p.x)));
                int y0 = Mathf.Max(0, Mathf.FloorToInt(polygon.Min(p => p.y)));
                int y1 = Mathf.Min(height - 1, Mathf.CeilToInt(polygon.Max(p => p.y)));
                for (int y = y0; y <= y1; y++)
                {
                    for (int x = x0; x <= x1; x++)
                    {
                        if (!LotMath.Contains(polygon, new Vector2(x + 0.5f, y + 0.5f))) continue;
                        int i = (height - 1 - y) * width + x;
                        if (_index[i] != 0) continue;
                        _index[i] = (byte)(bay + 1);
                        _pixels[bay]++;
                    }
                }
            }
        }

        public int PixelsOf(int bay) => _pixels[bay];

        /// <summary>Each bay's fill ratio; a mask pixel counts when its first (red) byte is over 127.</summary>
        public float[] Fill(byte[] mask, int bytesPerPixel)
        {
            var hits = new int[_pixels.Length];
            for (int i = 0; i < _index.Length; i++)
            {
                int bay = _index[i];
                if (bay != 0 && mask[i * bytesPerPixel] > 127) hits[bay - 1]++;
            }
            var fills = new float[_pixels.Length];
            for (int bay = 0; bay < fills.Length; bay++)
                fills[bay] = _pixels[bay] > 0 ? hits[bay] / (float)_pixels[bay] : 0f;
            return fills;
        }
    }
}
```

`Assets/SmartParkingSim/Runtime/Sensors/ZoneNode.cs`:

```csharp
using System;
using System.Collections.Generic;
using System.Linq;
using SmartParkingSim.Bridge;
using SmartParkingSim.Core;
using UnityEngine;

namespace SmartParkingSim.Sensors
{
    /// <summary>
    /// One zone camera node and its zones (zone-m-1 runs zones 1 and 2), run as
    /// hardware runs them (spec section 5.2). Each zone's polygons, thresholds,
    /// tick and N-of-M come from its retained spl/v1/zone/{id}/config (FR-5.2);
    /// until one with polygons arrives the node publishes nothing for that zone
    /// and warns once. Each bay runs through SlotFilter; a frame that fails its
    /// health check sends the zone's bays to UNKNOWN; ZoneSlots go out on change
    /// plus the keep-alive.
    /// </summary>
    public sealed class ZoneNode
    {
        public readonly string NodeId;
        public readonly IReadOnlyList<int> ZoneIds;

        private readonly Dictionary<int, CameraRig> _rigs;
        private readonly SimConfig _config;
        private readonly ISimBridge _bridge;
        private readonly Dictionary<int, Calibration> _zones = new Dictionary<int, Calibration>();
        private readonly Dictionary<int, ZoneConfig> _configs = new Dictionary<int, ZoneConfig>();
        private readonly HashSet<int> _warned = new HashSet<int>();
        private EmissionPolicy _policy;
        private bool _wasUp = true;

        private sealed class Calibration
        {
            public SlotIndexMap Map;
            public float TOccupied;
            public float TFree;
            public double TickS;
            public Dictionary<string, SlotFilter> Filters;
        }

        public ZoneNode(string nodeId, IEnumerable<CameraRig> rigs, SimConfig config, ISimBridge bridge)
        {
            NodeId = nodeId;
            _rigs = rigs.ToDictionary(r => r.ZoneId);
            ZoneIds = _rigs.Keys.OrderBy(id => id).ToList();
            _config = config;
            _bridge = bridge;
            _policy = new EmissionPolicy(config.keepAliveS);
        }

        public bool IsCalibrated(int zoneId) => _zones.ContainsKey(zoneId);

        public SlotIndexMap MapFor(int zoneId) => _zones.TryGetValue(zoneId, out Calibration zone) ? zone.Map : null;

        public double TickFor(int zoneId) => _zones.TryGetValue(zoneId, out Calibration zone) ? zone.TickS : _config.zoneTickS;

        /// <summary>A zone's config: rebuild its index map and filters.</summary>
        public void Apply(ZoneConfig config)
        {
            if (!_rigs.TryGetValue(config.zone_id, out CameraRig rig)) return;
            _configs[config.zone_id] = config;
            List<(string code, Vector2[] polygon)> bays = (config.slots ?? new List<SlotConfig>())
                .Where(s => s.is_active != false && s.polygon != null && s.polygon.Count >= 3)
                .OrderBy(s => s.slot_id, StringComparer.Ordinal)
                .Select(s => (code: s.slot_id,
                              polygon: s.polygon.Select(p => new Vector2((float)p[0], (float)p[1])).ToArray()))
                .ToList();
            if (bays.Count == 0)
            {
                _zones.Remove(config.zone_id);
                return;
            }
            bool hasNofM = config.n_of_m != null && config.n_of_m.Count == 2;
            int n = hasNofM ? config.n_of_m[0] : _config.confirmN;
            int m = hasNofM ? config.n_of_m[1] : _config.confirmM;
            _zones[config.zone_id] = new Calibration
            {
                Map = new SlotIndexMap(rig.Width, rig.Height, bays),
                TOccupied = (float)(config.t_occupied ?? _config.tOccupied),
                TFree = (float)(config.t_free ?? _config.tFree),
                TickS = config.tick_interval_s ?? _config.zoneTickS,
                Filters = bays.ToDictionary(b => b.code, b => new SlotFilter(n, m)),
            };
            _warned.Remove(config.zone_id);
            Debug.Log($"[sim] {NodeId}: zone {config.zone_id} calibrated with {bays.Count} polygons");
        }

        /// <summary>The reload_config node command (spec section 6.2): apply each zone's last config again.</summary>
        public void Reload()
        {
            foreach (ZoneConfig config in _configs.Values.ToList()) Apply(config);
        }

        /// <summary>One tick of a zone: each bay's fill ratio (null before calibration) and the frame's health.</summary>
        public void Report(int zoneId, float[] fills, bool frameHealthy, int inferenceMs, double now, DateTime ts)
        {
            if (!_zones.TryGetValue(zoneId, out Calibration zone) || fills == null)
            {
                if (_warned.Add(zoneId))
                {
                    Debug.LogWarning($"[sim] {NodeId}: no polygons for zone {zoneId} yet, so it publishes nothing; " +
                                     "push the calibration (python sim/unity/tools/push_calibration.py)");
                }
                return;
            }
            bool up = _bridge.IsNodeUp(NodeId);
            if (up && !_wasUp) _policy = new EmissionPolicy(_config.keepAliveS);
            _wasUp = up;
            var observations = new List<SlotObservation>();
            for (int bay = 0; bay < zone.Map.Codes.Count; bay++)
            {
                string code = zone.Map.Codes[bay];
                SlotFilter filter = zone.Filters[code];
                bool changed = frameHealthy
                    ? filter.Offer(SlotFilter.CandidateFromFillRatio(fills[bay], zone.TOccupied, zone.TFree))
                    : filter.ForceUnknown();
                if (!up) continue;
                if (filter.State == SlotState.Unknown && !changed) continue;
                if (!_policy.ShouldPublish(code, changed, now)) continue;
                observations.Add(new SlotObservation
                {
                    slot_id = code,
                    state = filter.State,
                    fill_ratio = frameHealthy ? Math.Round(fills[bay], 3) : (double?)null,
                    confidence = frameHealthy ? Confidence(fills[bay], zone) : (double?)null,
                });
            }
            if (observations.Count == 0) return;
            var message = new ZoneSlots
            {
                event_id = Uuid7.NewString(),
                node_id = NodeId,
                ts = ts,
                sim = true,
                inference_ms = inferenceMs,
                slots = observations,
            };
            _bridge.Publish(NodeId, MqttTopics.ZoneSlots(zoneId), message);
        }

        /// <summary>How far the fill sits from the dead band's middle, as a 0.50-0.99 confidence.</summary>
        private static double Confidence(float fill, Calibration zone) =>
            Math.Round(Mathf.Clamp(0.5f + Mathf.Abs(fill - (zone.TOccupied + zone.TFree) / 2f), 0.5f, 0.99f), 3);
    }
}
```

- [ ] **Step 4: The camera, the scheduler and the snapshot server**

`Assets/SmartParkingSim/Runtime/Sensors/VirtualCamera.cs`:

```csharp
using System;
using System.Collections.Generic;
using System.Linq;
using SmartParkingSim.Bridge;
using SmartParkingSim.Core;
using SmartParkingSim.Vehicles;
using UnityEngine;

namespace SmartParkingSim.Sensors
{
    public readonly struct CameraResult
    {
        /// <summary>Each bay's fill ratio, in the map's code order; null before calibration.</summary>
        public readonly float[] Fills;
        /// <summary>The colour frame's mean brightness, 0 to 1.</summary>
        public readonly float Brightness;
        public readonly int InferenceMs;

        public CameraResult(float[] fills, float brightness, int inferenceMs)
        {
            Fills = fills;
            Brightness = brightness;
            InferenceMs = inferenceMs;
        }
    }

    /// <summary>
    /// One zone's camera at its generated pose (spec section 5.2). Each tick it
    /// renders a mask: only vehicles of the zone's class, flat white on black, by
    /// swapping their materials for one unlit white material for the render. The
    /// other class and the bins are left out, so a motorbike in a car bay gives no
    /// mask there while the sonar sees it; occlusion and perspective are real.
    /// Then the colour frame, for the frame-health check and the snapshot server.
    /// </summary>
    public sealed class VirtualCamera : IDisposable
    {
        public readonly CameraRig Rig;
        public readonly string Accepts;

        private readonly Camera _camera;
        private readonly Material _mask;
        private readonly RenderTexture _target;
        private readonly Texture2D _readback;
        private readonly byte[] _pixels;

        public VirtualCamera(CameraRig rig, string accepts, Camera camera, Material mask)
        {
            Rig = rig;
            Accepts = accepts;
            _camera = camera;
            _mask = mask;
            _target = new RenderTexture(rig.Width, rig.Height, 24, RenderTextureFormat.ARGB32);
            _target.Create();
            _readback = new Texture2D(rig.Width, rig.Height, TextureFormat.RGB24, false);
            _pixels = new byte[rig.Width * rig.Height * 3];
        }

        public byte[] LatestJpeg { get; private set; }

        public CameraResult Capture(SlotIndexMap map, IEnumerable<Vehicle> vehicles, bool covered)
        {
            var watch = System.Diagnostics.Stopwatch.StartNew();
            float[] fills = null;
            if (map != null)
            {
                RenderMask(vehicles.ToList());
                Read();
                fills = map.Fill(_pixels, 3);
            }
            Render(covered ? 0 : _camera.cullingMask, covered);
            Read();
            float brightness = MeanBrightness();
            LatestJpeg = _readback.EncodeToJPG(75);
            return new CameraResult(fills, brightness, (int)watch.ElapsedMilliseconds);
        }

        private void RenderMask(List<Vehicle> vehicles)
        {
            try
            {
                foreach (Vehicle vehicle in vehicles)
                {
                    if (vehicle.Spec.Class == Accepts) vehicle.ShowAs(_mask);
                    else vehicle.Hide();
                }
                Render(1 << VehicleFactory.VehicleLayer, black: true);
            }
            finally
            {
                foreach (Vehicle vehicle in vehicles) vehicle.Restore();
            }
        }

        /// <summary>Render with this culling mask; on black when asked (a mask, or a covered lens).</summary>
        private void Render(int cullingMask, bool black)
        {
            int previousMask = _camera.cullingMask;
            CameraClearFlags previousClear = _camera.clearFlags;
            Color previousBackground = _camera.backgroundColor;
            try
            {
                _camera.cullingMask = cullingMask;
                if (black)
                {
                    _camera.clearFlags = CameraClearFlags.SolidColor;
                    _camera.backgroundColor = Color.black;
                }
                CameraCapture.RenderInto(_camera, _target);
            }
            finally
            {
                _camera.cullingMask = previousMask;
                _camera.clearFlags = previousClear;
                _camera.backgroundColor = previousBackground;
            }
        }

        private void Read()
        {
            CameraCapture.ReadBack(_target, _readback);
            _readback.GetRawTextureData<byte>().CopyTo(_pixels);
        }

        /// <summary>Mean brightness over every 16th pixel.</summary>
        private float MeanBrightness()
        {
            long sum = 0;
            int count = 0;
            for (int i = 0; i + 2 < _pixels.Length; i += 48)
            {
                sum += _pixels[i] + _pixels[i + 1] + _pixels[i + 2];
                count++;
            }
            return count == 0 ? 0f : sum / (count * 3f * 255f);
        }

        public void Dispose()
        {
            _target.Release();
            VehicleFactory.DestroyNow(_target);
            VehicleFactory.DestroyNow(_readback);
        }
    }

    /// <summary>
    /// The seven cameras and their zone nodes. At most one zone renders a frame,
    /// the most overdue, so the renders are staggered across the tick (spec
    /// section 5.2); each frame goes to the snapshot server.
    /// </summary>
    public sealed class ZoneCameras
    {
        private readonly List<(VirtualCamera camera, ZoneNode node)> _cameras;
        private readonly SimConfig _config;
        private readonly SnapshotServer _snapshots;
        private readonly Dictionary<int, double> _due = new Dictionary<int, double>();

        public ZoneCameras(IEnumerable<(VirtualCamera camera, ZoneNode node)> cameras, SimConfig config,
                           SnapshotServer snapshots)
        {
            _cameras = cameras.ToList();
            _config = config;
            _snapshots = snapshots;
        }

        public void Start(double now)
        {
            for (int i = 0; i < _cameras.Count; i++)
                _due[_cameras[i].camera.Rig.ZoneId] = now + _config.zoneTickS * i / _cameras.Count;
        }

        public void Update(double now, IEnumerable<Vehicle> vehicles, Func<double, DateTime> utcAt)
        {
            int next = -1;
            double earliest = double.MaxValue;
            for (int i = 0; i < _cameras.Count; i++)
            {
                double due = _due[_cameras[i].camera.Rig.ZoneId];
                if (due <= now && due < earliest)
                {
                    earliest = due;
                    next = i;
                }
            }
            if (next < 0) return;
            (VirtualCamera camera, ZoneNode node) = _cameras[next];
            int zoneId = camera.Rig.ZoneId;
            CameraResult result = camera.Capture(node.MapFor(zoneId), vehicles, _config.coveredZoneId == zoneId);
            _snapshots?.SetFrame(zoneId, camera.LatestJpeg);
            bool healthy = result.Brightness >= _config.frameHealthMinBrightness;
            node.Report(zoneId, result.Fills, healthy, result.InferenceMs, now, utcAt(now));
            _due[zoneId] = now + node.TickFor(zoneId);
        }
    }
}
```

`Assets/SmartParkingSim/Runtime/Bridge/SnapshotServer.cs`:

```csharp
using System;
using System.Collections.Generic;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Threading;
using Newtonsoft.Json;
using UnityEngine;

namespace SmartParkingSim.Bridge
{
    /// <summary>
    /// Serves each zone's latest colour frame as a JPEG on /zone/{id}.jpg (spec
    /// section 5.3). Set zones.camera_url to it and the backend proxies the frame,
    /// so /admin/zones draws the real polygons over the simulated view. Frames are
    /// encoded on the main thread at the tick; this thread only hands out the
    /// cached bytes. /stats counts what it served, per zone, for the acceptance
    /// run's check that the backend's frame really came from here.
    ///
    /// A raw TcpListener, not HttpListener: on Windows HttpListener needs an
    /// admin-registered URL ACL for any prefix but localhost, and the backend
    /// reaches the host as host.docker.internal.
    /// </summary>
    public sealed class SnapshotServer : IDisposable
    {
        private readonly Dictionary<int, byte[]> _frames = new Dictionary<int, byte[]>();
        private readonly Dictionary<int, int> _served = new Dictionary<int, int>();
        private readonly object _lock = new object();
        private TcpListener _listener;
        private Thread _thread;
        private volatile bool _running;

        public int Port { get; private set; }

        /// <summary>Listen on every interface; port 0 picks a free one.</summary>
        public void Start(int port)
        {
            _listener = new TcpListener(IPAddress.Any, port);
            _listener.Start();
            Port = ((IPEndPoint)_listener.LocalEndpoint).Port;
            _running = true;
            _thread = new Thread(Serve) { IsBackground = true, Name = "spl-snapshot" };
            _thread.Start();
        }

        public void SetFrame(int zoneId, byte[] jpeg)
        {
            lock (_lock) _frames[zoneId] = jpeg;
        }

        public void Dispose()
        {
            _running = false;
            try
            {
                _listener?.Stop();
            }
            catch (SocketException)
            {
                // already closed
            }
            _thread?.Join(500);
        }

        private void Serve()
        {
            while (_running)
            {
                try
                {
                    using TcpClient client = _listener.AcceptTcpClient();
                    client.ReceiveTimeout = 2000;
                    using NetworkStream stream = client.GetStream();
                    Handle(stream);
                }
                catch (SocketException)
                {
                    // the listener stopped
                }
                catch (ObjectDisposedException)
                {
                    // the listener stopped
                }
                catch (Exception exc)
                {
                    if (_running) Debug.LogWarning($"[sim] snapshot request failed: {exc.Message}");
                }
            }
        }

        private void Handle(NetworkStream stream)
        {
            var buffer = new byte[2048];
            int read = stream.Read(buffer, 0, buffer.Length);
            if (read <= 0) return;
            string[] requestLine = Encoding.ASCII.GetString(buffer, 0, read).Split('\n')[0].Split(' ');
            string path = requestLine.Length > 1 ? requestLine[1] : "";
            if (path == "/stats")
            {
                string json;
                lock (_lock) json = JsonConvert.SerializeObject(new { served = _served });
                Respond(stream, 200, "application/json", Encoding.UTF8.GetBytes(json));
                return;
            }
            int zoneId = ZoneOf(path);
            if (zoneId < 0)
            {
                Respond(stream, 404, "text/plain", Encoding.UTF8.GetBytes("GET /zone/{id}.jpg or /stats\n"));
                return;
            }
            byte[] jpeg;
            lock (_lock)
            {
                _frames.TryGetValue(zoneId, out jpeg);
                if (jpeg != null) _served[zoneId] = (_served.TryGetValue(zoneId, out int count) ? count : 0) + 1;
            }
            if (jpeg == null)
            {
                Respond(stream, 503, "text/plain", Encoding.UTF8.GetBytes($"no frame yet for zone {zoneId}\n"));
                return;
            }
            Respond(stream, 200, "image/jpeg", jpeg);
        }

        private static int ZoneOf(string path)
        {
            const string prefix = "/zone/";
            if (!path.StartsWith(prefix, StringComparison.Ordinal)) return -1;
            string rest = path.Substring(prefix.Length);
            int dot = rest.IndexOf('.');
            if (dot > 0) rest = rest.Substring(0, dot);
            return int.TryParse(rest, out int zoneId) ? zoneId : -1;
        }

        private static void Respond(NetworkStream stream, int status, string contentType, byte[] body)
        {
            string reason = status == 200 ? "OK" : status == 404 ? "Not Found" : "Service Unavailable";
            string header =
                $"HTTP/1.1 {status} {reason}\r\n" +
                $"Content-Type: {contentType}\r\n" +
                $"Content-Length: {body.Length}\r\n" +
                "Cache-Control: no-store\r\n" +
                "Connection: close\r\n\r\n";
            byte[] head = Encoding.ASCII.GetBytes(header);
            stream.Write(head, 0, head.Length);
            stream.Write(body, 0, body.Length);
            stream.Flush();
        }
    }
}
```

- [ ] **Step 5: `push_calibration.py`**

Replace `sim/unity/tools/push_calibration.py` with:

```python
#!/usr/bin/env python3
"""Push the simulation's calibration to the platform - plan 3, spec
docs/superpowers/specs/2026-10-05-unity-lot-simulation-3-design.md section 5.3.

    python sim/unity/tools/push_calibration.py --compare
    python sim/unity/tools/push_calibration.py --save calibration-backup.json
    python sim/unity/tools/push_calibration.py --restore calibration-backup.json

Projects every bay's corners through its zone's camera - the rigs in
platform/backend/scripts/sensor_geometry.py, which Unity's cameras are generated
from - PATCHes each slot's polygon, and points each zone's camera_url at Unity's
snapshot server, so /admin/zones shows the simulated view with the real polygons
over it. Calibration is an operator action, so it goes through the REST API,
not from Unity.

--save writes the zones' camera_url and the slots' polygons as they are before
pushing; --restore puts them back (the live soak, spec section 9.3).

The API and the account come from --api / SPL_API_URL and --username /
SPL_OPERATOR_USERNAME, the password from SPL_OPERATOR_PASSWORD or a prompt. It is
never an argument, so it never lands in shell history.
"""

import argparse
import getpass
import json
import os
import pathlib
import sys
import urllib.error
import urllib.request

REPO = pathlib.Path(__file__).resolve().parents[3]
for _path in (REPO / "platform" / "shared" / "sp_schemas", REPO / "platform" / "backend"):
    sys.path.insert(0, str(_path))

from scripts import sensor_geometry  # noqa: E402
from scripts.lot_geometry import ZONES, slots_for  # noqa: E402

#: Unity's snapshot server, as the backend container reaches the host.
DEFAULT_CAMERA_BASE = "http://host.docker.internal:8099"


def polygons() -> dict[str, list[list[float]]]:
    """Every bay's corners in its camera's image, normalised, origin top-left."""
    result = {}
    for zone in ZONES:
        rig = sensor_geometry.camera_rig(zone)
        for slot in slots_for(zone):
            polygon = sensor_geometry.bay_polygon(rig, slot)
            if polygon is None:
                raise ValueError(f"{slot.code} is not wholly inside its camera's image")
            result[slot.code] = polygon
    return result


def camera_url(base: str, zone_id: int) -> str:
    return f"{base.rstrip('/')}/zone/{zone_id}.jpg"


def request(url: str, method: str = "GET", body=None, token: str | None = None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=15) as response:
        raw = response.read()
        return json.loads(raw) if raw else None


def login(api: str, username: str, password: str) -> str:
    tokens = request(f"{api}/api/v1/auth/login", "POST", {"username": username, "password": password})
    return tokens["access_token"]


def save(api: str, token: str, path: pathlib.Path) -> None:
    zones = request(f"{api}/api/v1/zones", token=token)
    slots = request(f"{api}/api/v1/slots", token=token)
    saved = {
        "zones": {str(zone["id"]): zone["camera_url"] for zone in zones},
        "slots": {slot["code"]: slot["polygon"] for slot in slots},
    }
    path.write_text(json.dumps(saved, indent=2), encoding="utf-8")
    print(f"saved {len(saved['zones'])} camera URLs and {len(saved['slots'])} polygons to {path}")


def push(api: str, token: str, camera_base: str) -> None:
    by_code = {slot["code"]: slot for slot in request(f"{api}/api/v1/slots", token=token)}
    written = 0
    for code, polygon in polygons().items():
        slot = by_code.get(code)
        if slot is None:
            print(f"  skipped {code}: no such slot in the platform")
            continue
        request(f"{api}/api/v1/slots/{slot['id']}", "PATCH", {"polygon": polygon}, token=token)
        written += 1
    print(f"wrote {written} polygons; each zone node gets them in its retained config (FR-5.2)")
    for zone in request(f"{api}/api/v1/zones", token=token):
        url = camera_url(camera_base, zone["id"])
        request(f"{api}/api/v1/zones/{zone['id']}", "PATCH", {"camera_url": url}, token=token)
        print(f"  zone {zone['id']} camera_url -> {url}")


def restore(api: str, token: str, path: pathlib.Path) -> None:
    saved = json.loads(path.read_text(encoding="utf-8"))
    by_code = {slot["code"]: slot for slot in request(f"{api}/api/v1/slots", token=token)}
    for code, polygon in saved["slots"].items():
        if code in by_code:
            request(f"{api}/api/v1/slots/{by_code[code]['id']}", "PATCH", {"polygon": polygon}, token=token)
    for zone_id, url in saved["zones"].items():
        request(f"{api}/api/v1/zones/{zone_id}", "PATCH", {"camera_url": url}, token=token)
    print(f"restored {len(saved['zones'])} camera URLs and {len(saved['slots'])} polygons from {path}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--api", default=os.environ.get("SPL_API_URL", "http://localhost:8000"))
    parser.add_argument("--username", default=os.environ.get("SPL_OPERATOR_USERNAME", "admin"))
    parser.add_argument("--camera-base", default=DEFAULT_CAMERA_BASE,
                        help="Unity's snapshot server, as the backend container reaches it.")
    parser.add_argument("--save", type=pathlib.Path, metavar="FILE", help="Save the current values here first.")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--compare", action="store_true", help="Print the polygons; write nothing.")
    modes.add_argument("--restore", type=pathlib.Path, metavar="FILE", help="Put back what --save wrote.")
    args = parser.parse_args()

    if args.compare:
        print(json.dumps(polygons(), indent=2))
        return 0
    password = os.environ.get("SPL_OPERATOR_PASSWORD") or getpass.getpass(f"password for {args.username}: ")
    try:
        token = login(args.api, args.username, password)
        if args.restore:
            restore(args.api, token, args.restore)
            return 0
        if args.save:
            save(args.api, token, args.save)
        push(args.api, token, args.camera_base)
    except urllib.error.HTTPError as exc:
        print(f"error: HTTP {exc.code} from {exc.url}", file=sys.stderr)
        return 2
    except urllib.error.URLError as exc:
        print(f"error: cannot reach the platform at {args.api}: {exc.reason}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

Check it by eye: `PY D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/sim/unity/tools/push_calibration.py --compare`
prints 60 polygons, every coordinate between 0 and 1.

- [ ] **Step 6: Run the tests**

Run: `CHECK --only lint,backend-tests,unity`
Expected: pass. `backend-tests`: 581 passed (579 + 2), 82 skipped. `unity`: `84 passed, 0 failed,
0 skipped of 84` (77 + 7).

- [ ] **Step 7: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3 add sim/unity/Assets/SmartParkingSim sim/unity/tools/push_calibration.py platform/backend/tests/test_push_calibration.py
```
```bash
git -C D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3 commit -m "feat: virtual cameras render class masks into fill ratios, zone nodes filter them, and a snapshot server feeds the calibration view" -m "Plan 3 task 7 (spec 2026-10-05 sections 5.2-5.3). A per-pixel bay index map from the zone config's polygons; thresholds, tick and N-of-M from the retained config; frame health to UNKNOWN; renders staggered one per frame; push_calibration.py projects through sensor_geometry's rigs and can save and restore what it replaces." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 8: The bridge, start-up, and the two guards

Spec §5.3 (ground truth), §6.2 (the bridge), §6.3 (start-up and stop), §7 (the broker's read rule and
the mock's guard), and the dropout clarification. After this task, pressing Play on `Lot.unity` with
a `SplLocal.json` runs the whole simulation against a stack; Task 9 does that against a throwaway one.

**Files:**
- Create (under `sim/unity/Assets/SmartParkingSim/`): `Runtime/Bridge/SimBridge.cs`,
  `Runtime/Bridge/Heartbeats.cs` (`Heartbeats`, `Dropouts`), `Runtime/Bridge/Guard.cs`,
  `Runtime/Bridge/PlatformApi.cs`, `Runtime/Sensors/GroundTruthPublisher.cs`, `Runtime/SimRunner.cs`,
  `Editor/ProjectSetup.cs`
- Create (generated by `ProjectSetup`): `sim/unity/Assets/SmartParkingSim/Scenes/Lot.unity`; modify
  `sim/unity/ProjectSettings/EditorBuildSettings.asset` (the scene list)
- Test: `sim/unity/Assets/SmartParkingSim/Tests/EditMode/BridgeTests.cs`
- Modify: `platform/backend/scripts/gen_nodes.py` (`render_acl`), `platform/mosquitto/acl` (regenerated),
  `platform/backend/tests/test_gen_nodes.py`
- Create: `platform/sim/sim_guard.py`, `platform/backend/tests/test_mock_guard.py`
- Modify: `platform/sim/mock_publisher.py`, `platform/backend/tests/test_mock_reset.py`

**Interfaces:**
- Consumes: everything from Tasks 1–7: `LocalSettings` (with `Profile`), `SimConfig.Acceptance()`,
  `LotBuilder`, `Traffic`, `TrafficDirector`, `Barriers`, `Obstacles`, `VirtualSonar`, `SonarNode`,
  `ZoneNode`, `VirtualCamera`, `ZoneCameras`, `SnapshotServer`, `MqttTopics`, `RecordingBridge`;
  MQTTnet 4.3's `MqttFactory`, `MqttClientOptionsBuilder`, `MqttApplicationMessageBuilder`.
- Produces:
  - `SimBridge(SimConfig config, string password) : ISimBridge, IDisposable`: `Connect(nodeIds)`,
    `Pump()`, `On(filter, handler)`, `Publish(...)`, `IsNodeUp(nodeId)`, `SetDown(nodeId, down)`,
    `Restart(nodeId)`, `GoOffline()`, `AllConnected`, `NodesConnectedEver`, `PublishedCount`;
    statics `Serialize(object)`, `SubscriptionsFor(nodeId)`, `Json`, `OfflinePayload`, `Username`.
  - `Heartbeats(nodes, bridge, config, rng, start)`: `Update(now, ts)`.
    `Dropouts(candidates, bridge, Action<string, bool> setDown, config, rng)`: `Start(now)`, `Update(now)`,
    `Down`, `Clear()`.
  - `HeardHealth(topic, retained, payload)`; `Guard.LiveImpostor(heard, ownNodes) -> string`,
    `Guard.ProbeAsync(config, password, ownNodes, token) -> Task<string>`.
  - `PlatformApi(apiUrl)`: `ResetPreviousRunAsync(token, retryS, cancel)`, `WaitForLotAsync(codes, checkS, cancel)`,
    `LoginAsync(username, password)`, `PostGroundTruthAsync(code, state, ts)`.
  - `GroundTruthPublisher(bays, post, intervalS = 1.0)`: `Update(now, ts, vehicleCentres)`,
    static `Truth(bays, vehicleCentres)`.
  - `SimRunner : MonoBehaviour`: `State` (`RunState.Starting | Refused | Running | Stopped | Failed`),
    `RefusalReason`, `WorstFps`, `PublishedCount`, `NodesConnectedEver`, static `SimulatedNodes`.
  - `ProjectSetup.CreateLotScene()`, `ProjectSetup.CreateLotSceneInBatch()`, `ProjectSetup.ScenePath`.
  - Python: `sim_guard.live_impostor(heard, own_nodes)`, `sim_guard.probe(...)`,
    `sim_guard.wait_while_another_simulator_runs(probe_once, stop, reprobe_s=30.0)`;
    `mock_publisher.wait_for_other_simulators(topology, stop)`.
  - Log lines Task 9 reads: Unity `[sim] dropout of <node> from <utc> for <s> s`,
    `[sim] refusing to start: …`, `[sim] running: …`; the mock `another simulator is publishing live as …`
    and `no other simulator is publishing any more; starting`.

- [ ] **Step 1: Write the failing tests**

`sim/unity/Assets/SmartParkingSim/Tests/EditMode/BridgeTests.cs`:

```csharp
using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using NUnit.Framework;
using SmartParkingSim.Bridge;
using SmartParkingSim.Core;
using SmartParkingSim.Generated;
using SmartParkingSim.Sensors;
using UnityEngine;

namespace SmartParkingSim.Tests
{
    /// <summary>Spec 2026-10-05 sections 5.3, 6.2 and 6.3: the guard, liveness, ground truth, the wire format.</summary>
    public class BridgeTests
    {
        private static readonly DateTime Ts = new DateTime(2026, 10, 6, 0, 0, 0, DateTimeKind.Utc);
        private static readonly string[] Own = { "zone-m-1", "sonar-m1" };
        private const string Online = "{\"node_id\": \"zone-m-1\", \"online\": true}";

        [Test]
        public void A_live_heartbeat_from_one_of_its_own_nodes_is_another_simulator()
        {
            var heard = new[] { new HeardHealth("spl/v1/node/zone-m-1/health", false, Online) };
            Assert.AreEqual("zone-m-1", Guard.LiveImpostor(heard, Own));
        }

        [Test]
        public void A_retained_heartbeat_is_a_replay_not_a_publisher()
        {
            var heard = new[] { new HeardHealth("spl/v1/node/zone-m-1/health", true, Online) };
            Assert.IsNull(Guard.LiveImpostor(heard, Own));
        }

        [Test]
        public void Another_nodes_heartbeat_an_offline_will_or_garbage_do_not_count()
        {
            var heard = new[]
            {
                new HeardHealth("spl/v1/node/board-1/health", false, "{\"online\": true}"),
                new HeardHealth("spl/v1/node/sonar-m1/health", false, "{\"online\": false}"),
                new HeardHealth("spl/v1/node/zone-m-1/health", false, "not json"),
            };
            Assert.IsNull(Guard.LiveImpostor(heard, Own));
        }

        [Test]
        public void Every_node_beats_every_five_seconds_retained_except_one_that_is_down()
        {
            var bridge = new RecordingBridge();
            var heartbeats = new Heartbeats(new[] { "gate-moto-in", "sonar-m1" }, bridge, new SimConfig(), new SimRandom(1), 0.0);
            heartbeats.Update(0.0, Ts);
            heartbeats.Update(4.9, Ts);
            Assert.AreEqual(2, bridge.Published.Count);
            Assert.IsTrue(bridge.Published.All(m => m.Retain && ((NodeHealth)m.Payload).online && ((NodeHealth)m.Payload).sim == true));
            bridge.DownNodes.Add("sonar-m1");
            heartbeats.Update(5.0, Ts);
            Assert.AreEqual(3, bridge.Published.Count);
            Assert.AreEqual("spl/v1/node/gate-moto-in/health", bridge.Published[2].Topic);
        }

        [Test]
        public void A_dropout_publishes_the_last_will_itself_falls_silent_and_comes_back()
        {
            var bridge = new RecordingBridge();
            var config = new SimConfig { dropoutEveryMinS = 10f, dropoutEveryMaxS = 10f, dropoutForMinS = 40f, dropoutForMaxS = 40f };
            Action<string, bool> setDown = (node, down) =>
            {
                if (down) bridge.DownNodes.Add(node);
                else bridge.DownNodes.Remove(node);
            };
            var dropouts = new Dropouts(new[] { "sonar-m2" }, bridge, setDown, config, new SimRandom(1));
            dropouts.Start(0.0);
            dropouts.Update(9.0);
            Assert.IsNull(dropouts.Down);
            dropouts.Update(10.0);
            Assert.AreEqual("sonar-m2", dropouts.Down);
            Assert.IsFalse(bridge.IsNodeUp("sonar-m2"));
            RecordingBridge.Message will = bridge.Published.Single();
            Assert.IsTrue(will.Retain);
            Assert.AreEqual("spl/v1/node/sonar-m2/health", will.Topic);
            Assert.AreEqual("{\"online\":false}", SimBridge.Serialize(will.Payload));
            dropouts.Update(50.0);
            Assert.IsNull(dropouts.Down);
            Assert.IsTrue(bridge.IsNodeUp("sonar-m2"));
        }

        [Test]
        public void Ground_truth_is_a_vehicle_centre_inside_the_bay_and_only_changes_are_posted()
        {
            var posted = new List<(string code, string state)>();
            List<BayData> bays = LotData.Bays.Where(b => b.ZoneId == 1).ToList();
            var publisher = new GroundTruthPublisher(bays, (code, state, ts) =>
            {
                posted.Add((code, state));
                return Task.CompletedTask;
            });
            Vector2 inM101 = bays.Single(b => b.Code == "M1-01").Centre;
            publisher.Update(0.0, Ts, new[] { inM101 });
            Assert.AreEqual(10, posted.Count, "every bay once at the start");
            Assert.AreEqual(("M1-01", SlotState.Occupied), posted.Single(p => p.state == SlotState.Occupied));
            posted.Clear();
            publisher.Update(0.5, Ts, new Vector2[0]);
            Assert.IsEmpty(posted, "at most once a second");
            publisher.Update(1.0, Ts, new Vector2[0]);
            CollectionAssert.AreEqual(new[] { ("M1-01", SlotState.Free) }, posted);
        }

        [Test]
        public void Payloads_leave_out_unset_fields_and_stamp_utc_with_a_z()
        {
            Assert.AreEqual("{\"online\":false}", SimBridge.Serialize(new NodeHealth { online = false }));
            string json = SimBridge.Serialize(new GateStatus
            {
                node_id = "gate-car-in",
                ts = new DateTime(2026, 10, 6, 1, 2, 3, 456, DateTimeKind.Utc),
                barrier = BarrierState.Open,
            });
            StringAssert.Contains("\"ts\":\"2026-10-06T01:02:03.456Z\"", json);
            StringAssert.DoesNotContain("null", json);
        }

        [Test]
        public void Each_node_subscribes_to_its_commands_and_a_zone_node_to_its_zones_configs()
        {
            CollectionAssert.AreEquivalent(
                new[] { "spl/v1/node/gate-car-out/cmd", "spl/v1/gate/gate-car-out/cmd" },
                SimBridge.SubscriptionsFor("gate-car-out"));
            CollectionAssert.AreEquivalent(
                new[] { "spl/v1/node/zone-m-1/cmd", "spl/v1/zone/1/config", "spl/v1/zone/2/config" },
                SimBridge.SubscriptionsFor("zone-m-1"));
            CollectionAssert.AreEquivalent(new[] { "spl/v1/node/sonar-c1/cmd" }, SimBridge.SubscriptionsFor("sonar-c1"));
        }
    }
}
```

In `platform/backend/tests/test_gen_nodes.py`, after `test_zone_node_reaches_only_its_own_zones`:

```python
def test_the_simulator_reads_node_health_for_its_guard_and_writes_no_wildcard(acl):
    """Plan 3: a simulator listens on spl/v1/node/+/health before it starts, so
    the mock and Unity never run at once. A '+' is fine in a read; the simulator
    still has no wildcard write (FR-7.2)."""
    rules = [
        line for line in acl.split("user simulator\n")[1].splitlines() if line.startswith("topic ")
    ]
    assert "topic read spl/v1/node/+/health" in rules
    for rule in rules:
        assert "#" not in rule, rule
        if rule.startswith("topic write"):
            assert "+" not in rule, rule
```

`platform/backend/tests/test_mock_guard.py`:

```python
"""The simulators' guard - plan 3, spec 2026-10-05 sections 6.3 and 7.

sim_guard.py is a script module under platform/sim, loaded by path as the mock
loads it. Inside the backend image platform/sim is absent, so it skips there."""

import asyncio
import json
import sys
from pathlib import Path

import pytest

SIM_DIR = Path(__file__).resolve().parents[2] / "sim"
if not SIM_DIR.exists():
    pytest.skip("platform/sim is not in this tree", allow_module_level=True)
sys.path.insert(0, str(SIM_DIR))

import sim_guard  # noqa: E402

OWN = {"zone-m-1", "sonar-m1"}
ONLINE = json.dumps({"node_id": "zone-m-1", "online": True}).encode()


def test_a_live_heartbeat_from_one_of_its_nodes_means_wait():
    heard = [("spl/v1/node/zone-m-1/health", False, ONLINE)]
    assert sim_guard.live_impostor(heard, OWN) == "zone-m-1"


def test_a_retained_heartbeat_is_a_replay_not_a_publisher():
    assert sim_guard.live_impostor([("spl/v1/node/zone-m-1/health", True, ONLINE)], OWN) is None


def test_another_nodes_heartbeat_an_offline_will_or_garbage_does_not_count():
    heard = [
        ("spl/v1/node/board-1/health", False, b'{"online": true}'),
        ("spl/v1/node/sonar-m1/health", False, b'{"online": false}'),
        ("spl/v1/node/zone-m-1/health", False, b"not json"),
    ]
    assert sim_guard.live_impostor(heard, OWN) is None


def test_the_mock_waits_and_probes_again_until_the_other_simulator_stops():
    answers = iter(["zone-m-1", "zone-m-1", None])
    probes: list[int] = []

    async def probe_once():
        probes.append(1)
        return next(answers)

    started = asyncio.run(
        sim_guard.wait_while_another_simulator_runs(probe_once, asyncio.Event(), reprobe_s=0.01)
    )
    assert started is True
    assert len(probes) == 3


def test_a_stop_while_waiting_means_do_not_start():
    async def scenario() -> bool:
        stop = asyncio.Event()

        async def probe_once():
            stop.set()
            return "zone-m-1"

        return await sim_guard.wait_while_another_simulator_runs(probe_once, stop, reprobe_s=5.0)

    assert asyncio.run(scenario()) is False
```

In `platform/backend/tests/test_mock_reset.py`, after the module's `mock = _load_mock()` line (or
wherever the module object is created), add:

```python
@pytest.fixture(autouse=True)
def no_other_simulator(monkeypatch):
    """The guard's broker probe (plan 3) is test_mock_guard.py's; here nobody else is live."""

    async def clear(topology, stop):
        return True

    monkeypatch.setattr(mock, "wait_for_other_simulators", clear)
```

and at the end of the file:

```python
def test_the_mock_waits_for_any_other_simulator_after_the_seed_check_and_before_the_reset(
    monkeypatch,
):
    """Plan 3 (spec 2026-10-05 section 7): the guard runs once the lot is seeded,
    and a stop while it waits ends the mock before the reset or a connection."""
    calls: list[str] = []

    async def seeded(topology, stop):
        calls.append("seeded")
        return True

    async def guard(topology, stop):
        calls.append("guard")
        stop.set()
        return False

    async def retired(stop=None):
        calls.append("retired")

    monkeypatch.setattr(mock, "wait_until_seeded", seeded)
    monkeypatch.setattr(mock, "wait_for_other_simulators", guard)
    monkeypatch.setattr(mock, "retire_previous_run", retired)
    assert asyncio.run(mock.main()) == 0
    assert calls == ["seeded", "guard"]
```

Read `test_mock_reset.py`'s header first: if `pytest` or `asyncio` is not imported there yet, add the
import and run `RUFF check --no-cache --fix` on the file.

- [ ] **Step 2: Run them to see them fail**

Run: `CHECK --only backend-tests,unity`
Expected: FAIL — `test_mock_guard.py` cannot import `sim_guard`; the ACL test finds no
`node/+/health` read; `test_mock_reset.py` fails (no `wait_for_other_simulators` to patch); the Unity
test assembly does not compile (`Guard`, `Heartbeats`, `SimBridge` and the rest do not exist).

- [ ] **Step 3: The broker's read rule**

In `platform/backend/scripts/gen_nodes.py`, `render_acl`'s simulator block becomes:

```python
    out.append("\n# --- simulator (mock publisher and the Unity SimBridge) --------------------")
    out.append("# Everything it publishes carries sim=true, which every evaluation query")
    out.append("# filters out (FR-10, Phase 6 DoD). It reads every node's health for the")
    out.append("# guard that keeps the mock and Unity from running at once (plan 3).")
    out.append("user simulator")
    for node in nodes:
        out.extend(rule for rule in _rules(node) if rule.startswith("topic write"))
    out.extend([
        "topic read spl/v1/gate/+/cmd",
        "topic read spl/v1/zone/+/config",
        "topic read spl/v1/node/+/cmd",
        "topic read spl/v1/node/+/health",
        "topic read spl/v1/slot/+/state",
    ])
    return "\n".join(out) + "\n"
```

Regenerate the ACL:

```bash
D:/SmartParkingLot/platform/.venv/Scripts/python.exe D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/platform/backend/scripts/gen_nodes.py
```
`git -C D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3 diff --stat platform/mosquitto/acl` shows
one file, three lines added. The live broker reads its ACL at start; nothing here restarts it (After
the merge).

- [ ] **Step 4: The mock's guard**

`platform/sim/sim_guard.py`:

```python
"""The simulators' guard - plan 3, spec
docs/superpowers/specs/2026-10-05-unity-lot-simulation-3-design.md sections 6.3 and 7.

The mock and the Unity simulation publish as the same 14 node ids, so only one
may run. Before it starts, a simulator listens on spl/v1/node/+/health for 8 s.
A live heartbeat - delivered without the retain flag - from one of its own
nodes, saying online, means another simulator (or real hardware) is publishing
as that node. A retained heartbeat is a replay of the past and an offline one is
a node going away; neither counts. Unity's twin of this is Guard.cs.

The mock does not exit when it hears one: it says why it is waiting, probes
again every 30 s, and starts on its own once the other simulator has stopped.
"""

import asyncio
import json
import logging
import secrets
from collections.abc import Awaitable, Callable, Iterable

import aiomqtt
from sp_schemas import topics

log = logging.getLogger("mock.guard")

LISTEN_S = 8.0
REPROBE_S = 30.0

#: (topic, delivered with the retain flag, payload)
Heard = tuple[str, bool, bytes]


def live_impostor(heard: Iterable[Heard], own_nodes: set[str]) -> str | None:
    """The first of our nodes another publisher is live as, or None."""
    for topic, retained, payload in heard:
        if retained:
            continue
        node_id = topics.parse_node_id(topic)
        if node_id not in own_nodes:
            continue
        try:
            online = json.loads(payload).get("online") is True
        except (ValueError, AttributeError):
            continue
        if online:
            return node_id
    return None


async def probe(
    host: str,
    port: int,
    username: str,
    password: str,
    own_nodes: set[str],
    listen_s: float = LISTEN_S,
) -> str | None:
    """Listen on every node's health topic for listen_s: is anyone live as one of ours?"""
    heard: list[Heard] = []
    async with aiomqtt.Client(
        hostname=host,
        port=port,
        username=username or None,
        password=password or None,
        identifier=f"simulator-probe-mock-{secrets.token_hex(4)}",
    ) as client:
        await client.subscribe(topics.node_health("+"), qos=0)

        async def collect() -> None:
            async for message in client.messages:
                heard.append((str(message.topic), bool(message.retain), bytes(message.payload)))

        try:
            await asyncio.wait_for(collect(), timeout=listen_s)
        except TimeoutError:
            pass
    return live_impostor(heard, own_nodes)


async def wait_while_another_simulator_runs(
    probe_once: Callable[[], Awaitable[str | None]],
    stop: asyncio.Event,
    reprobe_s: float = REPROBE_S,
) -> bool:
    """Probe until nobody else is live as our nodes. True to start; False when
    stop was set first."""
    waited = False
    while not stop.is_set():
        try:
            impostor = await probe_once()
        except Exception as exc:  # the broker may still be starting
            log.info("guard probe failed (%s); probing again in %.0f s", exc, reprobe_s)
        else:
            if impostor is None:
                if waited:
                    log.info("no other simulator is publishing any more; starting")
                else:
                    log.info("no other simulator is publishing; starting")
                return True
            waited = True
            log.warning(
                "another simulator is publishing live as %s (the Unity simulation?); "
                "waiting, and probing again every %.0f s",
                impostor,
                reprobe_s,
            )
        try:
            await asyncio.wait_for(stop.wait(), timeout=reprobe_s)
        except TimeoutError:
            continue
    return False
```

In `platform/sim/mock_publisher.py`:
- the docstring gains, after the paragraph that ends "(retire_previous_run, spec 2026-09-18).":
  ```
  Before that it waits while another simulator - the Unity simulation - is live
  as its nodes (sim_guard.py, spec 2026-10-05 section 7), and starts on its own
  once that one stops.
  ```
- `import sim_guard` joins `import journeys` (then `RUFF check --no-cache --fix` the file);
- before `async def main`, add:

```python
async def wait_for_other_simulators(topology: Topology, stop: asyncio.Event) -> bool:
    """Spec 2026-10-05 section 7: never alongside the Unity simulation. True to
    start; False when stop was set while waiting."""
    own = set(topology.heartbeat_nodes)
    return await sim_guard.wait_while_another_simulator_runs(
        lambda: sim_guard.probe(MQTT_HOST, MQTT_PORT, MQTT_USER, MQTT_PASS, own), stop
    )
```

- in `main`, replace

```python
    if await wait_until_seeded(topology, stop):
        # Once per process, before the first connection: never on a reconnect.
        await retire_previous_run(stop=stop)
    else:
        # False only when stop fired first (wait_until_seeded's contract): make
        # that explicit here too, so main never opens a broker connection after.
        stop.set()
```

with

```python
    if await wait_until_seeded(topology, stop) and await wait_for_other_simulators(topology, stop):
        # Once per process, before the first connection: never on a reconnect.
        await retire_previous_run(stop=stop)
    else:
        # False only when stop fired first (both waits' contract): make that
        # explicit here too, so main never opens a broker connection after.
        stop.set()
```

- [ ] **Step 5: The bridge, liveness, the guard, the REST calls and ground truth**

`Runtime/Bridge/SimBridge.cs`:

```csharp
using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using MQTTnet;
using MQTTnet.Client;
using MQTTnet.Formatter;
using MQTTnet.Protocol;
using Newtonsoft.Json;
using SmartParkingSim.Core;
using SmartParkingSim.Generated;
using UnityEngine;

namespace SmartParkingSim.Bridge
{
    /// <summary>
    /// The simulation's link to the real broker (spec section 6.2): one MQTTnet
    /// connection per simulated node, 14 in all, each logging in as `simulator`
    /// with client id spl-unity-{node}, each with its own last will
    /// ({"online": false}, retained, on its health topic), each reconnecting with
    /// back-off. MQTTnet calls back on background threads, so inbound messages
    /// are queued and handled on Unity's main thread in Pump. Publishing is
    /// fire-and-forget: a message that cannot reach the broker must not stall the
    /// simulation, and the platform's idempotency covers the gap.
    /// </summary>
    public sealed class SimBridge : ISimBridge, IDisposable
    {
        public const string Username = "simulator";
        public const string OfflinePayload = "{\"online\": false}";

        public static readonly JsonSerializerSettings Json = new JsonSerializerSettings
        {
            // Every optional sp_schemas field has a default, so an unset field is
            // left out for Pydantic to fill; an explicit null would fail on fields
            // such as `sim: bool = False`.
            NullValueHandling = NullValueHandling.Ignore,
            DateTimeZoneHandling = DateTimeZoneHandling.Utc,
            DateFormatString = "yyyy-MM-dd'T'HH:mm:ss.fff'Z'",
        };

        private readonly SimConfig _config;
        private readonly string _password;
        private readonly MqttFactory _factory = new MqttFactory();
        private readonly ConcurrentDictionary<string, IMqttClient> _clients = new ConcurrentDictionary<string, IMqttClient>();
        private readonly ConcurrentDictionary<string, CancellationTokenSource> _loops =
            new ConcurrentDictionary<string, CancellationTokenSource>();
        private readonly ConcurrentDictionary<string, bool> _everConnected = new ConcurrentDictionary<string, bool>();
        private readonly ConcurrentQueue<(string topic, string payload)> _inbound = new ConcurrentQueue<(string, string)>();
        private readonly List<(string filter, Action<string, string> handler)> _handlers =
            new List<(string, Action<string, string>)>();
        private readonly HashSet<string> _down = new HashSet<string>();
        private int _expected;
        private int _published;

        public SimBridge(SimConfig config, string password)
        {
            _config = config;
            _password = password;
        }

        public bool AllConnected => _expected > 0 && _clients.Count == _expected && _clients.Values.All(c => c.IsConnected);
        public int NodesConnectedEver => _everConnected.Count;
        public int PublishedCount => _published;

        public static string Serialize(object payload) => JsonConvert.SerializeObject(payload, Json);

        /// <summary>A node's subscriptions: its commands, a gate's barrier commands, a zone node's zone configs.</summary>
        public static List<string> SubscriptionsFor(string nodeId)
        {
            var filters = new List<string> { MqttTopics.NodeCmd(nodeId) };
            string kind = LotData.Nodes.First(n => n.Id == nodeId).Kind;
            if (kind == "gate") filters.Add(MqttTopics.GateCmd(nodeId));
            if (kind == "zone")
                filters.AddRange(LotData.Zones.Where(z => z.NodeId == nodeId).Select(z => MqttTopics.ZoneConfig(z.Id)));
            return filters;
        }

        public void Connect(IEnumerable<string> nodeIds)
        {
            List<string> nodes = nodeIds.ToList();
            _expected = nodes.Count;
            foreach (string nodeId in nodes) StartLoop(nodeId, TimeSpan.Zero);
        }

        public void On(string topicFilter, Action<string, string> handler) => _handlers.Add((topicFilter, handler));

        /// <summary>Handle the queued inbound messages, on the main thread.</summary>
        public void Pump()
        {
            while (_inbound.TryDequeue(out (string topic, string payload) message))
            {
                foreach ((string filter, Action<string, string> handler) in _handlers)
                {
                    if (!MqttTopics.Matches(filter, message.topic)) continue;
                    try
                    {
                        handler(message.topic, message.payload);
                    }
                    catch (Exception exc)
                    {
                        Debug.LogWarning($"[sim] handling {message.topic} failed: {exc.Message}");
                    }
                }
            }
        }

        public bool IsNodeUp(string nodeId) => !_down.Contains(nodeId);

        /// <summary>A simulated dropout: the node publishes nothing while it is down.</summary>
        public void SetDown(string nodeId, bool down)
        {
            if (down) _down.Add(nodeId);
            else _down.Remove(nodeId);
        }

        public void Publish(string nodeId, string topic, object payload, int qos = 1, bool retain = false)
        {
            if (_down.Contains(nodeId)) return;
            if (!_clients.TryGetValue(nodeId, out IMqttClient client) || !client.IsConnected) return;
            MqttApplicationMessage message = new MqttApplicationMessageBuilder()
                .WithTopic(topic)
                .WithPayload(Encoding.UTF8.GetBytes(Serialize(payload)))
                .WithQualityOfServiceLevel((MqttQualityOfServiceLevel)qos)
                .WithRetainFlag(retain)
                .Build();
            Interlocked.Increment(ref _published);
            _ = PublishSafelyAsync(client, message);
        }

        /// <summary>The restart node command: drop the connection, reconnect after three seconds.</summary>
        public void Restart(string nodeId)
        {
            if (_loops.TryRemove(nodeId, out CancellationTokenSource loop)) loop.Cancel();
            if (_clients.TryRemove(nodeId, out IMqttClient client))
            {
                _ = Task.Run(async () =>
                {
                    try
                    {
                        await client.DisconnectAsync().ConfigureAwait(false);
                    }
                    catch (Exception)
                    {
                        // already gone
                    }
                    client.Dispose();
                });
            }
            StartLoop(nodeId, TimeSpan.FromSeconds(3));
        }

        /// <summary>
        /// Play stopped: every node says it is offline, retained, then disconnects,
        /// so the dashboard shows them offline at once rather than after the 18 s
        /// window. Runs off the main thread and waits at most five seconds.
        /// </summary>
        public void GoOffline()
        {
            foreach (CancellationTokenSource loop in _loops.Values) loop.Cancel();
            Task.Run(async () =>
            {
                foreach (KeyValuePair<string, IMqttClient> node in _clients)
                {
                    if (!node.Value.IsConnected) continue;
                    try
                    {
                        await node.Value.PublishAsync(new MqttApplicationMessageBuilder()
                            .WithTopic(MqttTopics.NodeHealth(node.Key))
                            .WithPayload(Encoding.UTF8.GetBytes(OfflinePayload))
                            .WithQualityOfServiceLevel(MqttQualityOfServiceLevel.AtLeastOnce)
                            .WithRetainFlag(true)
                            .Build()).ConfigureAwait(false);
                        await node.Value.DisconnectAsync().ConfigureAwait(false);
                    }
                    catch (Exception exc)
                    {
                        Debug.LogWarning($"[sim] {node.Key} could not say goodbye: {exc.Message}");
                    }
                }
            }).Wait(TimeSpan.FromSeconds(5));
        }

        public void Dispose()
        {
            foreach (CancellationTokenSource loop in _loops.Values) loop.Cancel();
            foreach (IMqttClient client in _clients.Values) client.Dispose();
            _loops.Clear();
            _clients.Clear();
        }

        private void StartLoop(string nodeId, TimeSpan delay)
        {
            var cancel = new CancellationTokenSource();
            _loops[nodeId] = cancel;
            _ = Task.Run(() => RunNodeAsync(nodeId, delay, cancel.Token));
        }

        private async Task RunNodeAsync(string nodeId, TimeSpan delay, CancellationToken token)
        {
            try
            {
                if (delay > TimeSpan.Zero) await Task.Delay(delay, token).ConfigureAwait(false);
            }
            catch (OperationCanceledException)
            {
                return;
            }
            IMqttClient client = _factory.CreateMqttClient();
            _clients[nodeId] = client;
            client.ApplicationMessageReceivedAsync += args =>
            {
                _inbound.Enqueue((args.ApplicationMessage.Topic, args.ApplicationMessage.ConvertPayloadToString()));
                return Task.CompletedTask;
            };
            MqttClientOptions options = new MqttClientOptionsBuilder()
                .WithProtocolVersion(MqttProtocolVersion.V311)
                .WithTcpServer(_config.mqttHost, _config.mqttPort)
                .WithCredentials(Username, _password)
                .WithClientId($"spl-unity-{nodeId}")
                .WithKeepAlivePeriod(TimeSpan.FromSeconds(15))
                .WithCleanSession()
                .WithWillTopic(MqttTopics.NodeHealth(nodeId))
                .WithWillPayload(Encoding.UTF8.GetBytes(OfflinePayload))
                .WithWillQualityOfServiceLevel(MqttQualityOfServiceLevel.AtLeastOnce)
                .WithWillRetain(true)
                .Build();
            double backoff = 1.0;
            while (!token.IsCancellationRequested)
            {
                try
                {
                    await client.ConnectAsync(options, token).ConfigureAwait(false);
                    foreach (string filter in SubscriptionsFor(nodeId))
                    {
                        await client.SubscribeAsync(_factory.CreateSubscribeOptionsBuilder()
                            .WithTopicFilter(f => f.WithTopic(filter).WithQualityOfServiceLevel(MqttQualityOfServiceLevel.AtLeastOnce))
                            .Build(), token).ConfigureAwait(false);
                    }
                    _everConnected[nodeId] = true;
                    Debug.Log($"[sim] {nodeId} connected to {_config.mqttHost}:{_config.mqttPort}");
                    backoff = 1.0;
                    while (client.IsConnected && !token.IsCancellationRequested)
                        await Task.Delay(500, token).ConfigureAwait(false);
                    if (!token.IsCancellationRequested) Debug.LogWarning($"[sim] {nodeId} lost its connection; reconnecting");
                }
                catch (OperationCanceledException)
                {
                    return;
                }
                catch (Exception exc)
                {
                    Debug.LogWarning($"[sim] {nodeId}: {exc.Message}; retrying in {backoff:0} s");
                }
                try
                {
                    await Task.Delay(TimeSpan.FromSeconds(backoff), token).ConfigureAwait(false);
                }
                catch (OperationCanceledException)
                {
                    return;
                }
                backoff = Math.Min(backoff * 2.0, 30.0);
            }
        }

        private static async Task PublishSafelyAsync(IMqttClient client, MqttApplicationMessage message)
        {
            try
            {
                await client.PublishAsync(message, CancellationToken.None).ConfigureAwait(false);
            }
            catch (Exception exc)
            {
                Debug.LogWarning($"[sim] publishing to {message.Topic} failed: {exc.Message}");
            }
        }
    }
}
```

`Runtime/Bridge/Heartbeats.cs`:

```csharp
using System;
using System.Collections.Generic;
using System.Linq;
using SmartParkingSim.Core;
using UnityEngine;

namespace SmartParkingSim.Bridge
{
    /// <summary>A retained heartbeat from every simulated node every 5 s, as real nodes send (doc 06 section 5).</summary>
    public sealed class Heartbeats
    {
        public const string Firmware = "unity-sim-3";

        private readonly List<string> _nodes;
        private readonly ISimBridge _bridge;
        private readonly SimConfig _config;
        private readonly SimRandom _rng;
        private readonly double _start;
        private double _next;

        public Heartbeats(IEnumerable<string> nodes, ISimBridge bridge, SimConfig config, SimRandom rng, double start)
        {
            _nodes = nodes.ToList();
            _bridge = bridge;
            _config = config;
            _rng = rng;
            _start = start;
            _next = start;
        }

        public void Update(double now, DateTime ts)
        {
            if (now < _next) return;
            _next = now + _config.heartbeatS;
            foreach (string nodeId in _nodes)
            {
                if (!_bridge.IsNodeUp(nodeId)) continue;
                var health = new NodeHealth
                {
                    node_id = nodeId,
                    ts = ts,
                    online = true,
                    sim = true,
                    fw_version = Firmware,
                    cpu_pct = Math.Round(_rng.Range(18f, 64f), 1),
                    mem_pct = Math.Round(_rng.Range(35f, 72f), 1),
                    temp_c = Math.Round(_rng.Range(42f, 63f), 1),
                    rssi = _rng.Range(-72, -43),
                    uptime_s = (int)(now - _start),
                };
                _bridge.Publish(nodeId, MqttTopics.NodeHealth(nodeId), health, qos: 1, retain: true);
            }
        }
    }

    /// <summary>
    /// Now and then one zone or sonar node drops out for 40-70 s (spec section
    /// 4.4; the mock's timings). It publishes its last-will payload itself,
    /// retained, then falls silent: no heartbeats, no readings. Closing the
    /// connection instead could send a clean DISCONNECT, which suppresses the
    /// broker's will; the real will stays registered for a crash.
    /// </summary>
    public sealed class Dropouts
    {
        private readonly List<string> _candidates;
        private readonly ISimBridge _bridge;
        private readonly Action<string, bool> _setDown;
        private readonly SimConfig _config;
        private readonly SimRandom _rng;
        private double _next = double.MaxValue;
        private double _until;

        public Dropouts(IEnumerable<string> candidates, ISimBridge bridge, Action<string, bool> setDown,
                        SimConfig config, SimRandom rng)
        {
            _candidates = candidates.ToList();
            _bridge = bridge;
            _setDown = setDown;
            _config = config;
            _rng = rng;
        }

        /// <summary>The node in a dropout now, or null.</summary>
        public string Down { get; private set; }

        public void Start(double now) => _next = now + _rng.Range(_config.dropoutEveryMinS, _config.dropoutEveryMaxS);

        public void Update(double now)
        {
            if (Down != null && now >= _until)
            {
                _setDown(Down, false);
                Debug.Log($"[sim] {Down} back online at {SimServices.Now:o}");
                Down = null;
                _next = now + _rng.Range(_config.dropoutEveryMinS, _config.dropoutEveryMaxS);
            }
            if (Down != null || !_config.enableDropouts || now < _next) return;
            Down = _rng.Pick(_candidates);
            float duration = _rng.Range(_config.dropoutForMinS, _config.dropoutForMaxS);
            _until = now + duration;
            _bridge.Publish(Down, MqttTopics.NodeHealth(Down), new NodeHealth { online = false }, qos: 1, retain: true);
            _setDown(Down, true);
            Debug.LogWarning($"[sim] dropout of {Down} from {SimServices.Now:o} for {duration:0} s");
        }

        /// <summary>End any dropout now (Play stopping).</summary>
        public void Clear()
        {
            if (Down == null) return;
            _setDown(Down, false);
            Down = null;
        }
    }
}
```

`Runtime/Bridge/Guard.cs`:

```csharp
using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Threading;
using System.Threading.Tasks;
using MQTTnet;
using MQTTnet.Client;
using MQTTnet.Formatter;
using MQTTnet.Protocol;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using SmartParkingSim.Core;

namespace SmartParkingSim.Bridge
{
    /// <summary>One heartbeat the guard heard.</summary>
    public readonly struct HeardHealth
    {
        public readonly string Topic;
        public readonly bool Retained;
        public readonly string Payload;

        public HeardHealth(string topic, bool retained, string payload)
        {
            Topic = topic;
            Retained = retained;
            Payload = payload;
        }
    }

    /// <summary>
    /// The mock or Unity, never both (spec sections 6.3 and 7). Before it starts
    /// a simulator listens on spl/v1/node/+/health for 8 s. A live heartbeat (the
    /// retain flag clear) from one of its own nodes, saying online, means another
    /// simulator, or real hardware, is publishing as that node. A retained one is
    /// a replay of the past and an offline one is a node going away; neither
    /// counts. platform/sim/sim_guard.py is the mock's twin of this.
    /// </summary>
    public static class Guard
    {
        public static string LiveImpostor(IEnumerable<HeardHealth> heard, ICollection<string> ownNodes)
        {
            foreach (HeardHealth health in heard)
            {
                if (health.Retained) continue;
                string[] parts = health.Topic.Split('/');
                if (parts.Length != 5 || !ownNodes.Contains(parts[3])) continue;
                if (IsOnline(health.Payload)) return parts[3];
            }
            return null;
        }

        public static async Task<string> ProbeAsync(SimConfig config, string password, ICollection<string> ownNodes,
                                                    CancellationToken token)
        {
            var heard = new ConcurrentQueue<HeardHealth>();
            var factory = new MqttFactory();
            using IMqttClient client = factory.CreateMqttClient();
            client.ApplicationMessageReceivedAsync += args =>
            {
                heard.Enqueue(new HeardHealth(args.ApplicationMessage.Topic, args.ApplicationMessage.Retain,
                    args.ApplicationMessage.ConvertPayloadToString()));
                return Task.CompletedTask;
            };
            MqttClientOptions options = new MqttClientOptionsBuilder()
                .WithProtocolVersion(MqttProtocolVersion.V311)
                .WithTcpServer(config.mqttHost, config.mqttPort)
                .WithCredentials(SimBridge.Username, password)
                .WithClientId($"simulator-probe-unity-{Guid.NewGuid():N}".Substring(0, 30))
                .WithCleanSession()
                .Build();
            await client.ConnectAsync(options, token).ConfigureAwait(false);
            await client.SubscribeAsync(factory.CreateSubscribeOptionsBuilder()
                .WithTopicFilter(f => f.WithTopic(MqttTopics.NodeHealth("+")).WithQualityOfServiceLevel(MqttQualityOfServiceLevel.AtMostOnce))
                .Build(), token).ConfigureAwait(false);
            await Task.Delay(TimeSpan.FromSeconds(config.guardListenS), token).ConfigureAwait(false);
            await client.DisconnectAsync().ConfigureAwait(false);
            return LiveImpostor(heard, ownNodes);
        }

        private static bool IsOnline(string payload)
        {
            try
            {
                JToken online = JObject.Parse(payload)["online"];
                return online != null && online.Type == JTokenType.Boolean && online.Value<bool>();
            }
            catch (JsonException)
            {
                return false;
            }
        }
    }
}
```

`Runtime/Bridge/PlatformApi.cs`:

```csharp
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Net.Sockets;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using UnityEngine;

namespace SmartParkingSim.Bridge
{
    /// <summary>The few REST calls the simulation makes: the reset, the lot plan, an operator login, ground truth.</summary>
    public sealed class PlatformApi : IDisposable
    {
        private const string LeftToSweep = "the previous run's sessions are left to the backend's hourly sweep";

        private readonly HttpClient _http = new HttpClient { Timeout = TimeSpan.FromSeconds(30) };
        private readonly string _base;
        private string _username;
        private string _password;
        private string _token;

        public PlatformApi(string apiUrl)
        {
            _base = apiUrl.TrimEnd('/');
        }

        /// <summary>
        /// POST /api/internal/sim/reset retires the sessions whichever simulator ran
        /// before left open. Retried only while the request cannot reach the
        /// backend; never after one it may have run (spec 2026-09-26 section 4.5).
        /// Returns the line to log.
        /// </summary>
        public async Task<string> ResetPreviousRunAsync(string simControlToken, double retryS, CancellationToken cancel)
        {
            if (string.IsNullOrEmpty(simControlToken)) return $"no SIM_CONTROL_TOKEN: {LeftToSweep}";
            while (true)
            {
                var request = new HttpRequestMessage(HttpMethod.Post, $"{_base}/api/internal/sim/reset");
                request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", simControlToken);
                try
                {
                    using HttpResponseMessage response = await _http.SendAsync(request, cancel);
                    string body = await response.Content.ReadAsStringAsync();
                    switch ((int)response.StatusCode)
                    {
                        case 200: return $"retired the previous run's sessions: {body}";
                        case 401: return $"SIM_CONTROL_TOKEN does not match the backend's: {LeftToSweep}";
                        case 404: return $"the backend has no SIM_CONTROL_TOKEN: {LeftToSweep}";
                        default: return $"retiring the previous run's sessions failed with HTTP {(int)response.StatusCode}: {LeftToSweep}";
                    }
                }
                catch (HttpRequestException exc) when (NeverArrived(exc))
                {
                    Debug.Log($"[sim] waiting for the backend to retire the previous run's sessions ({exc.InnerException?.Message})");
                    await Task.Delay(TimeSpan.FromSeconds(retryS), cancel);
                }
                catch (Exception exc) when (!cancel.IsCancellationRequested)
                {
                    return $"retiring the previous run's sessions failed ({exc.GetType().Name}): {LeftToSweep}";
                }
            }
        }

        /// <summary>Wait until GET /api/public/lot-plan lists every simulated bay (the database is seeded).</summary>
        public async Task WaitForLotAsync(IReadOnlyCollection<string> codes, double checkS, CancellationToken cancel)
        {
            while (true)
            {
                try
                {
                    string json = await _http.GetStringAsync($"{_base}/api/public/lot-plan");
                    var present = new HashSet<string>(JObject.Parse(json)["slots"].Select(s => (string)s["code"]));
                    int missing = codes.Count(code => !present.Contains(code));
                    if (missing == 0)
                    {
                        Debug.Log($"[sim] the lot plan has all {codes.Count} bays");
                        return;
                    }
                    Debug.LogWarning($"[sim] the database is not seeded with the current lot ({missing} of {codes.Count} " +
                                     "bays missing); run: docker compose exec backend python -m scripts.seed");
                }
                catch (HttpRequestException exc)
                {
                    Debug.Log($"[sim] waiting for the backend ({exc.Message})");
                }
                await Task.Delay(TimeSpan.FromSeconds(checkS), cancel);
            }
        }

        /// <summary>Log in as an operator, for ground truth. The password is never logged.</summary>
        public async Task<bool> LoginAsync(string username, string password)
        {
            _username = username;
            _password = password;
            string body = JsonConvert.SerializeObject(new { username, password });
            using HttpResponseMessage response = await _http.PostAsync($"{_base}/api/v1/auth/login",
                new StringContent(body, Encoding.UTF8, "application/json"));
            _token = response.IsSuccessStatusCode
                ? (string)JObject.Parse(await response.Content.ReadAsStringAsync())["access_token"]
                : null;
            if (_token == null) Debug.LogWarning($"[sim] the operator login was refused with HTTP {(int)response.StatusCode}");
            return _token != null;
        }

        /// <summary>POST /api/v1/evaluation/ground_truth (FR-10.1); logs in again once if the token has expired.</summary>
        public async Task PostGroundTruthAsync(string code, string state, DateTime ts)
        {
            if (_token == null) return;
            string body = JsonConvert.SerializeObject(new
            {
                slot_code = code,
                state,
                ts = ts.ToString("yyyy-MM-dd'T'HH:mm:ss.fff'Z'", CultureInfo.InvariantCulture),
            });
            HttpStatusCode status = await PostAsync("/api/v1/evaluation/ground_truth", body);
            if (status == HttpStatusCode.Unauthorized && await LoginAsync(_username, _password))
                status = await PostAsync("/api/v1/evaluation/ground_truth", body);
            if (status != HttpStatusCode.Created) Debug.LogWarning($"[sim] ground truth for {code} was refused with HTTP {(int)status}");
        }

        public void Dispose() => _http.Dispose();

        private async Task<HttpStatusCode> PostAsync(string path, string body)
        {
            var request = new HttpRequestMessage(HttpMethod.Post, _base + path)
            {
                Content = new StringContent(body, Encoding.UTF8, "application/json"),
            };
            request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", _token);
            using HttpResponseMessage response = await _http.SendAsync(request);
            return response.StatusCode;
        }

        /// <summary>The request never reached the backend: nothing listening, or no such host.</summary>
        private static bool NeverArrived(HttpRequestException exc) =>
            exc.InnerException is SocketException
            || exc.InnerException is WebException web
               && (web.Status == WebExceptionStatus.ConnectFailure || web.Status == WebExceptionStatus.NameResolutionFailure);
    }
}
```

`Runtime/Sensors/GroundTruthPublisher.cs`:

```csharp
using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using SmartParkingSim.Bridge;
using SmartParkingSim.Core;
using UnityEngine;

namespace SmartParkingSim.Sensors
{
    /// <summary>
    /// What is really in each bay, for FR-10's comparison (spec section 5.3): a
    /// bay is occupied when a vehicle's centre stands inside its polygon. A bin
    /// is not a vehicle, so a bay holding one stays free here while its sonar reads
    /// it occupied, the sonar's documented false positive (doc 04 section 6.4).
    /// Each bay's state goes to the platform once at the start, then on change,
    /// checked once a second.
    /// </summary>
    public sealed class GroundTruthPublisher
    {
        private readonly IReadOnlyList<BayData> _bays;
        private readonly Func<string, string, DateTime, Task> _post;
        private readonly double _intervalS;
        private readonly Dictionary<string, string> _last = new Dictionary<string, string>();
        private double _next = double.MinValue;

        public GroundTruthPublisher(IReadOnlyList<BayData> bays, Func<string, string, DateTime, Task> post,
                                    double intervalS = 1.0)
        {
            _bays = bays;
            _post = post;
            _intervalS = intervalS;
        }

        public static Dictionary<string, string> Truth(IEnumerable<BayData> bays, IEnumerable<Vector2> vehicleCentres)
        {
            List<Vector2> centres = vehicleCentres.ToList();
            return bays.ToDictionary(
                bay => bay.Code,
                bay => centres.Any(centre => LotMath.Contains(bay.Polygon, centre)) ? SlotState.Occupied : SlotState.Free);
        }

        public void Update(double now, DateTime ts, IEnumerable<Vector2> vehicleCentres)
        {
            if (now < _next) return;
            _next = now + _intervalS;
            foreach (KeyValuePair<string, string> bay in Truth(_bays, vehicleCentres))
            {
                if (_last.TryGetValue(bay.Key, out string last) && last == bay.Value) continue;
                _last[bay.Key] = bay.Value;
                _ = Send(bay.Key, bay.Value, ts);
            }
        }

        private async Task Send(string code, string state, DateTime ts)
        {
            try
            {
                await _post(code, state, ts);
            }
            catch (Exception exc)
            {
                Debug.LogWarning($"[sim] ground truth for {code} failed: {exc.Message}");
            }
        }
    }
}
```

- [ ] **Step 6: The runner and the scene**

`Runtime/SimRunner.cs`:

```csharp
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Newtonsoft.Json;
using SmartParkingSim.Bridge;
using SmartParkingSim.Core;
using SmartParkingSim.Gates;
using SmartParkingSim.Generated;
using SmartParkingSim.Lot;
using SmartParkingSim.Sensors;
using SmartParkingSim.Vehicles;
using UnityEngine;

namespace SmartParkingSim
{
    /// <summary>
    /// The bootstrap (spec section 6.3). At Play it builds the lot, then guards
    /// (nobody else is live as its nodes), resets (the previous simulator's open
    /// sessions are retired), waits for the seeded lot, connects the 14 nodes,
    /// reports every barrier closed and starts traffic on an empty lot. When Play
    /// stops, every node says it is offline and disconnects.
    /// </summary>
    public sealed class SimRunner : MonoBehaviour
    {
        public enum RunState { Starting, Refused, Running, Stopped, Failed }

        [Tooltip("Used unless SplLocal.json's profile or SPL_PROFILE is \"acceptance\".")]
        public SimConfig config = new SimConfig();

        public RunState State { get; private set; } = RunState.Starting;
        public string RefusalReason { get; private set; } = "";
        /// <summary>The slowest one-second window's frame rate after a 30 s warm-up (spec section 9.2 check 10).</summary>
        public float WorstFps { get; private set; } = float.MaxValue;
        public int PublishedCount => _bridge?.PublishedCount ?? 0;
        public int NodesConnectedEver => _bridge?.NodesConnectedEver ?? 0;

        /// <summary>The 14 simulated nodes: all but the board, which is the real kiosk.</summary>
        public static IReadOnlyList<string> SimulatedNodes =>
            LotData.Nodes.Where(n => n.Kind != "board").Select(n => n.Id).ToList();

        private LocalSettings _local;
        private CancellationTokenSource _cancel;
        private LotScene _scene;
        private SimBridge _bridge;
        private PlatformApi _api;
        private TrafficDirector _director;
        private Obstacles _obstacles;
        private readonly List<SonarNode> _sonarNodes = new List<SonarNode>();
        private readonly Dictionary<string, ZoneNode> _zoneNodes = new Dictionary<string, ZoneNode>();
        private readonly List<VirtualCamera> _cameras = new List<VirtualCamera>();
        private ZoneCameras _zoneCameras;
        private SnapshotServer _snapshots;
        private Heartbeats _heartbeats;
        private Dropouts _dropouts;
        private GroundTruthPublisher _groundTruth;
        private double _startedAt;
        private double _windowStart;
        private int _windowFrames;
        private double _nextFpsLog;

        private void Awake()
        {
            _local = LocalSettings.Load(Path.GetDirectoryName(Application.dataPath));
            if (_local.Profile == "acceptance") config = SimConfig.Acceptance();
            _local.ApplyTo(config);
            SimServices.Config = config;
            Debug.Log($"[sim] settings: {_local}");
        }

        private async void Start()
        {
            _cancel = new CancellationTokenSource();
            try
            {
                await RunAsync(_cancel.Token);
            }
            catch (OperationCanceledException)
            {
                // Play stopped during start-up.
            }
            catch (Exception exc)
            {
                State = RunState.Failed;
                Debug.LogError($"[sim] start-up failed: {exc}");
            }
        }

        private async Task RunAsync(CancellationToken cancel)
        {
            _scene = LotBuilder.Build(transform);
            if (string.IsNullOrEmpty(_local.MqttPassword))
            {
                Refuse("no password for the simulator account: set mqtt_password in " +
                       "sim/unity/UserSettings/SplLocal.json, or SPL_MQTT_PASSWORD");
                return;
            }
            string impostor = await Guard.ProbeAsync(config, _local.MqttPassword, new HashSet<string>(SimulatedNodes), cancel);
            if (impostor != null)
            {
                Refuse($"another publisher is live as {impostor}: the mock, or real hardware. Stop the mock " +
                       "(docker compose -f <repo>/platform/docker-compose.yml stop mock); started again, it waits " +
                       "on its own while Unity runs");
                return;
            }
            _api = new PlatformApi(config.apiUrl);
            Debug.Log("[sim] " + await _api.ResetPreviousRunAsync(_local.SimControlToken, config.seedCheckS, cancel));
            await _api.WaitForLotAsync(LotData.Bays.Select(b => b.Code).ToList(), config.seedCheckS, cancel);
            if (!string.IsNullOrEmpty(_local.OperatorUsername) && !string.IsNullOrEmpty(_local.OperatorPassword)
                && await _api.LoginAsync(_local.OperatorUsername, _local.OperatorPassword))
            {
                _groundTruth = new GroundTruthPublisher(LotData.Bays, (code, state, ts) => _api.PostGroundTruthAsync(code, state, ts));
            }
            else
            {
                Debug.LogWarning("[sim] no operator login, so no ground truth: set operator_username and " +
                                 "operator_password in SplLocal.json to post it");
            }
            _bridge = new SimBridge(config, _local.MqttPassword);
            SimServices.Bridge = _bridge;
            BuildWorld();
            _bridge.On(MqttTopics.GateCmd("+"), OnGateCommand);
            _bridge.On(LotData.Topics.ZoneConfig.Replace("{zone_id}", "+"), OnZoneConfig);
            _bridge.On(MqttTopics.NodeCmd("+"), OnNodeCommand);
            _bridge.Connect(SimulatedNodes);
            double deadline = Time.realtimeSinceStartupAsDouble + 30.0;
            while (!_bridge.AllConnected && Time.realtimeSinceStartupAsDouble < deadline) await Task.Delay(250, cancel);
            if (!_bridge.AllConnected) Debug.LogWarning("[sim] not every node connected within 30 s; starting, the rest keep retrying");
            Begin();
        }

        /// <summary>Everything that must exist before the first message arrives: traffic, barriers, zone nodes, cameras.</summary>
        private void BuildWorld()
        {
            int seed = config.randomSeed;
            var traffic = new Traffic(LotData.Bays, LotData.Fleet, config, new SimRandom(seed + 1));
            _director = new TrafficDirector(traffic, new Barriers(_scene.BarrierArms, _bridge), config, new SimRandom(seed + 2), _bridge);
            _obstacles = new Obstacles(traffic.Bays, config, new SimRandom(seed + 3));
            Shader maskShader = Shader.Find("SmartParkingSim/MaskUnlit");
            if (maskShader == null) throw new InvalidOperationException("the SmartParkingSim/MaskUnlit shader is missing");
            var mask = new Material(maskShader) { color = Color.white };
            var pairs = new List<(VirtualCamera camera, ZoneNode node)>();
            foreach (IGrouping<string, CameraRig> rigs in LotData.Cameras.GroupBy(r => r.NodeId))
            {
                var zoneNode = new ZoneNode(rigs.Key, rigs, config, _bridge);
                _zoneNodes[rigs.Key] = zoneNode;
                foreach (CameraRig rig in rigs)
                {
                    string accepts = LotData.Zones.First(z => z.Id == rig.ZoneId).Accepts;
                    var camera = new VirtualCamera(rig, accepts, _scene.Cameras[rig.ZoneId], mask);
                    _cameras.Add(camera);
                    pairs.Add((camera, zoneNode));
                }
            }
            _snapshots = new SnapshotServer();
            try
            {
                _snapshots.Start(config.snapshotPort);
                Debug.Log($"[sim] zone frames on http://localhost:{_snapshots.Port}/zone/{{id}}.jpg");
            }
            catch (Exception exc)
            {
                Debug.LogWarning($"[sim] the snapshot server could not listen on {config.snapshotPort}: {exc.Message}");
                _snapshots = null;
            }
            _zoneCameras = new ZoneCameras(pairs, config, _snapshots);
        }

        /// <summary>Connected: report the barriers closed and start the clocks, on an empty lot.</summary>
        private void Begin()
        {
            double now = Time.timeAsDouble;
            int seed = config.randomSeed + 1000;
            foreach (IGrouping<string, SonarMount> mounts in LotData.SonarMounts.GroupBy(m => m.NodeId))
            {
                List<VirtualSonar> sonars = mounts.OrderBy(m => m.Index)
                    .Select(m => new VirtualSonar(m, config, new SimRandom(seed++))).ToList();
                _sonarNodes.Add(new SonarNode(mounts.Key, mounts, index => sonars[index].Ping(), config, _bridge, now));
            }
            _heartbeats = new Heartbeats(SimulatedNodes, _bridge, config, new SimRandom(config.randomSeed + 4), now);
            _dropouts = new Dropouts(
                SimulatedNodes.Where(id => LotData.Nodes.First(n => n.Id == id).Kind != "gate"),
                _bridge, _bridge.SetDown, config, new SimRandom(config.randomSeed + 5));
            _director.Barriers.ReportAllClosed("simulator connected");
            _director.Start(now);
            _obstacles.Start(now);
            _zoneCameras.Start(now);
            _dropouts.Start(now);
            _startedAt = now;
            _windowStart = Time.realtimeSinceStartupAsDouble;
            _nextFpsLog = now + 60.0;
            State = RunState.Running;
            Debug.Log("[sim] running: traffic starts on an empty lot");
        }

        private void Update()
        {
            _bridge?.Pump();
            if (State != RunState.Running) return;
            double now = Time.timeAsDouble;
            _director.Update(now, Time.deltaTime);
            _obstacles.Update(now);
            Physics.SyncTransforms();
            foreach (SonarNode node in _sonarNodes) node.Tick(now, UtcAt);
            _zoneCameras.Update(now, _director.Vehicles, UtcAt);
            _heartbeats.Update(now, SimServices.Now);
            _dropouts.Update(now);
            _groundTruth?.Update(now, SimServices.Now, _director.Vehicles.Select(v => v.Position));
            MeasureFrameRate(now);
        }

        /// <summary>A simulation time as UTC: the clock the platform stores.</summary>
        private static DateTime UtcAt(double t) => DateTime.UtcNow - TimeSpan.FromSeconds(Time.timeAsDouble - t);

        private void MeasureFrameRate(double now)
        {
            _windowFrames++;
            double real = Time.realtimeSinceStartupAsDouble;
            if (real - _windowStart < 1.0) return;
            float fps = (float)(_windowFrames / (real - _windowStart));
            if (now - _startedAt >= 30.0) WorstFps = Mathf.Min(WorstFps, fps);
            _windowFrames = 0;
            _windowStart = real;
            if (now < _nextFpsLog) return;
            _nextFpsLog = now + 60.0;
            Debug.Log($"[sim] {fps:0} fps, worst one-second window so far {WorstFps:0}; " +
                      $"{_director.Vehicles.Count()} vehicles, {PublishedCount} messages");
        }

        private void OnGateCommand(string topic, string payload)
        {
            if (_director == null) return;
            var command = JsonConvert.DeserializeObject<GateCommand>(payload);
            _director.OnCommand(topic.Split('/')[3], command, Time.timeAsDouble);
        }

        private void OnZoneConfig(string topic, string payload)
        {
            var zoneConfig = JsonConvert.DeserializeObject<ZoneConfig>(payload);
            foreach (ZoneNode node in _zoneNodes.Values)
            {
                if (node.ZoneIds.Contains(zoneConfig.zone_id)) node.Apply(zoneConfig);
            }
        }

        private void OnNodeCommand(string topic, string payload)
        {
            string nodeId = topic.Split('/')[3];
            var command = JsonConvert.DeserializeObject<NodeCommand>(payload);
            Debug.Log($"[sim] {nodeId}: node command {command.action}");
            switch (command.action)
            {
                case "restart":
                    _bridge.Restart(nodeId);
                    break;
                case "reload_config":
                    if (_zoneNodes.TryGetValue(nodeId, out ZoneNode zoneNode)) zoneNode.Reload();
                    break;
                case "identify":
                    Identify(nodeId);
                    break;
            }
        }

        /// <summary>The identify command: a light over the node's equipment for five seconds.</summary>
        private void Identify(string nodeId)
        {
            List<Vector3> parts = LotData.Gates.Where(g => g.NodeId == nodeId).Select(g => LotMath.ToWorld(g.Barrier, 1.5f))
                .Concat(LotData.Cameras.Where(r => r.NodeId == nodeId).Select(r => r.Position))
                .Concat(LotData.SonarMounts.Where(m => m.NodeId == nodeId).Select(m => m.Position))
                .ToList();
            if (parts.Count == 0) return;
            var marker = new GameObject($"Identify {nodeId}");
            marker.transform.position = new Vector3(parts.Average(p => p.x), parts.Max(p => p.y) + 1f, parts.Average(p => p.z));
            var light = marker.AddComponent<Light>();
            light.type = LightType.Point;
            light.color = Color.yellow;
            light.intensity = 8f;
            light.range = 8f;
            Destroy(marker, 5f);
        }

        private void Refuse(string reason)
        {
            State = RunState.Refused;
            RefusalReason = reason;
            Debug.LogWarning($"[sim] refusing to start: {reason}");
        }

        private void OnDisable()
        {
            _cancel?.Cancel();
            _dropouts?.Clear();
            if (_bridge != null)
            {
                _bridge.GoOffline();
                _bridge.Dispose();
                Debug.Log("[sim] every node reported offline and disconnected");
            }
            _snapshots?.Dispose();
            _director?.Clear();
            _obstacles?.Clear();
            foreach (VirtualCamera camera in _cameras) camera.Dispose();
            _api?.Dispose();
            SimServices.Bridge = new RecordingBridge();
            if (State == RunState.Running) State = RunState.Stopped;
        }
    }
}
```

`Editor/ProjectSetup.cs`:

```csharp
using System.IO;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace SmartParkingSim.EditorTools
{
    /// <summary>
    /// Generates the bootstrap scene (spec section 4.1): a light, a viewing camera
    /// and the SimRunner, nothing else, so the scene cannot drift from the lot,
    /// which SimRunner builds from LotData at Play.
    /// </summary>
    public static class ProjectSetup
    {
        public const string ScenePath = "Assets/SmartParkingSim/Scenes/Lot.unity";

        [MenuItem("Smart Parking/Create Lot Scene")]
        public static void CreateLotScene()
        {
            Scene scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            var sun = new GameObject("Sun").AddComponent<Light>();
            sun.type = LightType.Directional;
            sun.intensity = 1.2f;
            sun.transform.rotation = Quaternion.Euler(55f, -30f, 0f);
            var view = new GameObject("Viewing Camera").AddComponent<Camera>();
            view.gameObject.tag = "MainCamera";
            view.transform.position = new Vector3(21f, 48f, -30f);
            view.transform.LookAt(new Vector3(21f, 0f, 8f));
            view.farClipPlane = 200f;
            new GameObject("SimRunner").AddComponent<SimRunner>();
            Directory.CreateDirectory(Path.GetDirectoryName(ScenePath));
            EditorSceneManager.SaveScene(scene, ScenePath);
            EditorBuildSettings.scenes = new[] { new EditorBuildSettingsScene(ScenePath, true) };
            Debug.Log($"[setup] wrote {ScenePath}");
        }

        /// <summary>Batch entry: -executeMethod SmartParkingSim.EditorTools.ProjectSetup.CreateLotSceneInBatch</summary>
        public static void CreateLotSceneInBatch()
        {
            CreateLotScene();
            EditorApplication.Exit(0);
        }
    }
}
```

- [ ] **Step 7: Run the tests, then generate the scene**

Run: `RUFF check --no-cache --fix D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/platform/sim/sim_guard.py D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/platform/sim/mock_publisher.py D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/platform/backend/tests/test_mock_guard.py D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/platform/backend/tests/test_mock_reset.py D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/platform/backend/tests/test_gen_nodes.py`

Run: `CHECK --only lint,backend-tests,contract,unity`
Expected: pass. `backend-tests`: 588 passed (581 + 1 ACL + 5 guard + 1 mock order), 82 skipped.
`contract`: the ACL matches its generator. `unity`: `92 passed, 0 failed, 0 skipped of 92` (84 + 8).

Generate the scene (the editor must not hold the project):

```bash
"E:/Unity 3D/6000.6.0f1/Editor/Unity.exe" -batchmode -projectPath D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/sim/unity -logFile D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/sim/unity/Logs/create-scene.log -executeMethod SmartParkingSim.EditorTools.ProjectSetup.CreateLotSceneInBatch
```
Expected: exit 0; the log has `[setup] wrote Assets/SmartParkingSim/Scenes/Lot.unity`; `git status`
shows `Lot.unity`, its `.meta`, the `Scenes` folder's `.meta`, and `EditorBuildSettings.asset` changed.

- [ ] **Step 8: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3 add sim/unity/Assets/SmartParkingSim sim/unity/ProjectSettings/EditorBuildSettings.asset platform/backend/scripts/gen_nodes.py platform/mosquitto/acl platform/backend/tests/test_gen_nodes.py platform/sim/sim_guard.py platform/sim/mock_publisher.py platform/backend/tests/test_mock_guard.py platform/backend/tests/test_mock_reset.py
```
```bash
git -C D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3 commit -m "feat: Unity connects 14 nodes to the real broker, and the mock and Unity guard against running together" -m "Plan 3 task 8 (spec 2026-10-05 sections 5.3, 6.2, 6.3, 7). One MQTTnet connection per node with its own will; retained heartbeats and dropouts that publish the will payload; the start-up guard, reset, seed wait and offline-on-stop; ground truth with an operator login; a generated bootstrap scene. The simulator account may read node health, and the mock waits while another simulator is live as its nodes." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 9: The acceptance run on a throwaway stack

Spec §9.1, §9.2. A throwaway compose project `spl-unity` runs the platform; Unity runs 20 minutes on
the acceptance profile as a PlayMode test in batch mode with graphics; an orchestrator watches the
database and the API meanwhile, releases held exits, exercises both guards, and then scores checks 1–10.

**Before this task** the controller confirms Docker Desktop is running
(`docker info --format "{{.ServerVersion}}"` prints a version). The Unity editor must not hold the
worktree's project. The live stack is never touched: every compose command here carries
`-p spl-unity`, and `accept_stack.py` refuses to write a `platform/.env` it did not write.

**Files:**
- Create: `sim/unity/Assets/SmartParkingSim/Tests/Acceptance/SmartParkingSim.Tests.Acceptance.asmdef`,
  `sim/unity/Assets/SmartParkingSim/Tests/Acceptance/AcceptanceRun.cs`
- Create: `sim/unity/tools/accept_stack.py`, `sim/unity/tools/accept_run.py`
- Rewrite: `sim/unity/tools/verify_simbridge.py`

**Interfaces:**
- Consumes: `SimRunner` (`State`, `RefusalReason`, `WorstFps`, `NodesConnectedEver`, `PublishedCount`),
  `LocalSettings`' `SPL_*` variables and `SPL_PROFILE` (Tasks 3, 8); `SnapshotServer`'s `/stats`
  (Task 7); `push_calibration.push`, `login`, `DEFAULT_CAMERA_BASE` (Task 7); `check.find_unity_editor`,
  `check.unity_version`, `check.nunit_summary` (Task 1); the log lines of Tasks 5 and 8; `sim_guard`'s
  log lines (Task 8); `scripts.gen_nodes.load_nodes`, `render_mqtt_users`; `scripts.lot_geometry`.
- Produces: `accept_stack.py up|down`, `accept_stack.compose(*args, check=True, capture=False)`,
  `accept_stack.PROJECT`, `accept_stack.STATE`; `accept_run.py [--seconds N] [--manual]`;
  `verify_simbridge.py --port N --seconds N --stop-file PATH` (password from `MQTT_PASSWORD`);
  the report `sim/unity/Logs/accept-report.json`.

- [ ] **Step 1: The PlayMode acceptance tests**

`sim/unity/Assets/SmartParkingSim/Tests/Acceptance/SmartParkingSim.Tests.Acceptance.asmdef`:

```json
{
    "name": "SmartParkingSim.Tests.Acceptance",
    "rootNamespace": "SmartParkingSim.Tests.Acceptance",
    "references": [
        "UnityEngine.TestRunner",
        "UnityEditor.TestRunner",
        "SmartParkingSim"
    ],
    "includePlatforms": [],
    "excludePlatforms": [],
    "allowUnsafeCode": false,
    "overrideReferences": true,
    "precompiledReferences": ["nunit.framework.dll"],
    "autoReferenced": false,
    "defineConstraints": ["UNITY_INCLUDE_TESTS"],
    "versionDefines": [],
    "noEngineReferences": false
}
```

`sim/unity/Assets/SmartParkingSim/Tests/Acceptance/AcceptanceRun.cs`:

```csharp
using System;
using System.Collections;
using NUnit.Framework;
using UnityEngine;
using UnityEngine.TestTools;

namespace SmartParkingSim.Tests.Acceptance
{
    /// <summary>
    /// The acceptance run (spec 2026-10-05 section 9.2), entered by
    /// sim/unity/tools/accept_run.py with -testPlatform PlayMode and a
    /// -testFilter naming one test. Both ignore themselves unless
    /// SPL_ACCEPTANCE=1, so a stray run of every PlayMode test never connects
    /// anywhere. Addresses, secrets and the acceptance profile come from SPL_*
    /// variables, which LocalSettings reads.
    /// </summary>
    public class AcceptanceRun
    {
        private GameObject _runner;

        [TearDown]
        public void StopTheRunner()
        {
            if (_runner != null) UnityEngine.Object.Destroy(_runner);
        }

        private static void RequireAcceptance()
        {
            if (Environment.GetEnvironmentVariable("SPL_ACCEPTANCE") != "1")
                Assert.Ignore("run by sim/unity/tools/accept_run.py, which sets SPL_ACCEPTANCE=1");
        }

        private SimRunner StartRunner()
        {
            QualitySettings.vSyncCount = 0;
            Application.targetFrameRate = -1;
            _runner = new GameObject("SimRunner");
            return _runner.AddComponent<SimRunner>();
        }

        [UnityTest, Timeout(3600000)]
        public IEnumerator The_lot_runs_against_the_throwaway_stack()
        {
            RequireAcceptance();
            int seconds = int.TryParse(Environment.GetEnvironmentVariable("SPL_RUN_SECONDS"), out int s) ? s : 1200;
            SimRunner runner = StartRunner();
            double startBy = Time.realtimeSinceStartupAsDouble + 240.0;
            while (runner.State == SimRunner.RunState.Starting && Time.realtimeSinceStartupAsDouble < startBy)
                yield return null;
            Assert.AreEqual(SimRunner.RunState.Running, runner.State, runner.RefusalReason);
            Debug.Log("[accept] running");
            double end = Time.realtimeSinceStartupAsDouble + seconds;
            while (Time.realtimeSinceStartupAsDouble < end)
            {
                Assert.AreEqual(SimRunner.RunState.Running, runner.State);
                yield return null;
            }
            Debug.Log($"[accept] done: worst fps {runner.WorstFps:0.0}, {runner.NodesConnectedEver} nodes, " +
                      $"{runner.PublishedCount} messages");
            Assert.AreEqual(14, runner.NodesConnectedEver, "every simulated node connected");
            Assert.GreaterOrEqual(runner.WorstFps, 30f, "spec section 9.2 check 10");
        }

        [UnityTest, Timeout(600000)]
        public IEnumerator It_refuses_to_start_while_the_mock_publishes()
        {
            RequireAcceptance();
            SimRunner runner = StartRunner();
            double by = Time.realtimeSinceStartupAsDouble + 120.0;
            while (runner.State == SimRunner.RunState.Starting && Time.realtimeSinceStartupAsDouble < by)
                yield return null;
            Assert.AreEqual(SimRunner.RunState.Refused, runner.State);
            StringAssert.Contains("another publisher is live as", runner.RefusalReason);
        }
    }
}
```

Run: `CHECK --only unity`
Expected: pass, still `92 passed, 0 failed, 0 skipped of 92`: the new assembly compiles, and the gate
runs EditMode tests only.

- [ ] **Step 2: The throwaway stack**

`sim/unity/tools/accept_stack.py`:

```python
#!/usr/bin/env python3
"""The throwaway stack for plan 3's acceptance run - spec
docs/superpowers/specs/2026-10-05-unity-lot-simulation-3-design.md section 9.1.

    python sim/unity/tools/accept_stack.py up
    python sim/unity/tools/accept_stack.py down

Compose project `spl-unity`, from THIS checkout's platform/docker-compose.yml
given as an absolute path, so it never shares the live `smartparkinglot`
stack's name, volumes or ports. `up` writes this checkout's platform/.env from
.env.example with fresh secrets (never printed), picks host ports clear of the
live stack, of anything listening and of Windows' reserved ranges, starts the
broker, database, cache and backend (no frontend; the mock's image is built but
not started), and seeds the lot with one day of history. It records the ports
and secrets in sim/unity/UserSettings/accept-stack.json (git-ignored) for
accept_run.py. `down` removes the project with its volumes, and the files it wrote.

It refuses to touch a platform/.env it did not write: that is how it can never
overwrite the live stack's.
"""

import argparse
import json
import os
import pathlib
import re
import secrets
import socket
import subprocess
import sys

REPO = pathlib.Path(__file__).resolve().parents[3]
for _path in (REPO / "platform" / "shared" / "sp_schemas", REPO / "platform" / "backend"):
    sys.path.insert(0, str(_path))

from scripts.gen_nodes import load_nodes, render_mqtt_users  # noqa: E402

PROJECT = "spl-unity"
COMPOSE = REPO / "platform" / "docker-compose.yml"
ENV_FILE = REPO / "platform" / ".env"
ENV_TEMPLATE = REPO / "platform" / ".env.example"
STATE = REPO / "sim" / "unity" / "UserSettings" / "accept-stack.json"
MARKER = "# spl-unity throwaway stack: written by sim/unity/tools/accept_stack.py, removed by its down."
SERVICES = ["mosquitto", "db", "redis", "backend"]
#: Host ports, below Windows' dynamic range (49152 up) and clear of the live stack's.
CANDIDATES = {
    "MQTT_PORT": [41883, 42883, 43883, 44883],
    "POSTGRES_PORT": [45432, 46432, 47432, 48432],
    "BACKEND_PORT": [41800, 42800, 43800, 44800],
    "FRONTEND_PORT": [41300, 42300, 43300, 44300],
}


def saved_ports() -> dict[str, str]:
    if not STATE.exists():
        return {}
    return {name: str(port) for name, port in json.loads(STATE.read_text(encoding="utf-8"))["ports"].items()}


def compose(*args: str, ports: dict[str, str] | None = None, check: bool = True,
            capture: bool = False) -> subprocess.CompletedProcess:
    """docker compose on the spl-unity project only. Host ports come from the shell
    environment, which wins over .env in compose's interpolation; the containers
    keep .env's own ports (5432, 1883) inside the compose network."""
    argv = ["docker", "compose", "-p", PROJECT, "-f", str(COMPOSE)]
    if ENV_FILE.exists():
        argv += ["--env-file", str(ENV_FILE)]
    env = {**os.environ, **(ports if ports is not None else saved_ports())}
    return subprocess.run([*argv, *args], env=env, check=check, text=True, capture_output=capture)


def excluded_ranges() -> list[tuple[int, int]]:
    """Windows' reserved TCP port ranges (Hyper-V, WinNAT): idle-looking but unbindable."""
    if os.name != "nt":
        return []
    out = subprocess.run(
        ["netsh", "interface", "ipv4", "show", "excludedportrange", "protocol=tcp"],
        text=True, capture_output=True, check=False,
    ).stdout
    return [(int(a), int(b)) for a, b in re.findall(r"^\s*(\d+)\s+(\d+)", out, re.MULTILINE)]


def is_free(port: int, excluded: list[tuple[int, int]]) -> bool:
    if any(start <= port <= end for start, end in excluded):
        return False
    with socket.socket() as sock:
        try:
            sock.bind(("0.0.0.0", port))
        except OSError:
            return False
    return True


def pick_ports() -> dict[str, str]:
    excluded = excluded_ranges()
    ports = {}
    for name, options in CANDIDATES.items():
        port = next((p for p in options if is_free(p, excluded)), None)
        if port is None:
            sys.exit(f"no free port for {name} among {options}")
        ports[name] = str(port)
    return ports


def render_env(values: dict[str, str]) -> str:
    lines = [MARKER]
    for line in ENV_TEMPLATE.read_text(encoding="utf-8").splitlines():
        key = line.split("=", 1)[0] if "=" in line and not line.lstrip().startswith("#") else None
        lines.append(f"{key}={values[key]}" if key in values else line)
    leftover = [line for line in lines if "CHANGEME" in line and not line.lstrip().startswith("#")]
    if leftover:
        names = [line.split("=")[0] for line in leftover]
        sys.exit(f"the template has a CHANGEME this tool does not fill: {names}")
    return "\n".join(lines) + "\n"


def up() -> int:
    if ENV_FILE.exists() and not ENV_FILE.read_text(encoding="utf-8").startswith(MARKER):
        sys.exit(f"{ENV_FILE} exists and was not written by this tool; refusing to overwrite it")
    ports = pick_ports()
    mqtt = {name: secrets.token_hex(16) for name in render_mqtt_users(load_nodes()).split(",")}
    state = {
        "project": PROJECT,
        "ports": {name: int(port) for name, port in ports.items()},
        "api": f"http://localhost:{ports['BACKEND_PORT']}",
        "mqtt_port": int(ports["MQTT_PORT"]),
        "postgres_db": "spl_unity",
        "postgres_user": "spl_unity",
        "admin_username": "admin",
        "admin_password": secrets.token_hex(12),
        "mqtt_password_backend": mqtt["backend"],
        "mqtt_password_simulator": mqtt["simulator"],
        "sim_control_token": secrets.token_hex(32),
    }
    values = {
        "POSTGRES_DB": state["postgres_db"],
        "POSTGRES_USER": state["postgres_user"],
        "POSTGRES_PASSWORD": secrets.token_hex(16),
        "MQTT_PASSWORD": mqtt["backend"],
        "MQTT_USERS": ",".join(f"{name}:{password}" for name, password in mqtt.items()),
        "MQTT_PASSWORD_BACKEND": mqtt["backend"],
        "MQTT_PASSWORD_SIMULATOR": mqtt["simulator"],
        "JWT_SECRET": secrets.token_hex(32),
        "SIM_CONTROL_TOKEN": state["sim_control_token"],
        "ADMIN_USERNAME": state["admin_username"],
        "ADMIN_PASSWORD": state["admin_password"],
    }
    ENV_FILE.write_text(render_env(values), encoding="utf-8", newline="\n")
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=2), encoding="utf-8")
    compose("up", "-d", "--build", "--wait", *SERVICES, ports=ports)
    compose("--profile", "sim", "build", "mock", ports=ports)
    compose("exec", "-T", "backend", "python", "-m", "scripts.seed", "--days", "1", ports=ports)
    print(f"{PROJECT} is up: broker localhost:{ports['MQTT_PORT']}, api {state['api']}, "
          f"postgres localhost:{ports['POSTGRES_PORT']}")
    print(f"its secrets are in {STATE} (git-ignored) and are never printed")
    return 0


def down() -> int:
    compose("--profile", "sim", "down", "-v", "--remove-orphans", check=False)
    if ENV_FILE.exists() and ENV_FILE.read_text(encoding="utf-8").startswith(MARKER):
        ENV_FILE.unlink()
    STATE.unlink(missing_ok=True)
    print(f"{PROJECT} is down: its containers, volumes, .env and state file are gone")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["up", "down"])
    args = parser.parse_args()
    return up() if args.action == "up" else down()


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 3: The verifier**

Replace `sim/unity/tools/verify_simbridge.py` with:

```python
#!/usr/bin/env python3
"""Validate what the Unity simulation publishes against sp_schemas - plan 3, spec
docs/superpowers/specs/2026-10-05-unity-lot-simulation-3-design.md section 9.2 checks 1 and 6.

    MQTT_PASSWORD=<backend's> python sim/unity/tools/verify_simbridge.py --port 41883 --seconds 1500 --stop-file STOP

Subscribes as the backend account, which may read the whole tree, and parses
every live message a simulated node publishes with the Pydantic models the
backend uses. The ingestor drops an invalid payload with a warning and carries
on, which is right in production and useless for finding out that the simulator
has published something subtly wrong for an hour; here it is a loud failure with
the payload attached. Beyond the schema it checks that every simulated topic is
one the ingestor subscribes to, that every payload but an offline will carries
sim=true, and that no two readings from one sonar node share a timestamp and
consecutive ones are at least 60 ms apart (doc 04 section 4.5).

Retained messages are a replay of whatever ran before, and the backend's own
topics are not the simulator's; neither counts. It stops after --seconds, or as
soon as --stop-file exists.
"""

import argparse
import asyncio
import collections
import contextlib
import os
import pathlib
import sys
from datetime import timedelta

REPO = pathlib.Path(__file__).resolve().parents[3]
for _path in (REPO / "platform" / "shared" / "sp_schemas", REPO / "platform" / "backend"):
    sys.path.insert(0, str(_path))

import aiomqtt  # noqa: E402
from pydantic import ValidationError  # noqa: E402
from scripts.gen_nodes import load_nodes  # noqa: E402
from sp_schemas import topics  # noqa: E402
from sp_schemas.mqtt import (  # noqa: E402
    CardEvent,
    GateEvent,
    GateStatus,
    NodeHealth,
    SensorReadings,
    ZoneSlots,
)

#: (tree, leaf) -> model, as the ingestor routes them.
ROUTES = {
    ("gate", "event"): GateEvent,
    ("gate", "card"): CardEvent,
    ("gate", "status"): GateStatus,
    ("zone", "slots"): ZoneSlots,
    ("sensor", "readings"): SensorReadings,
    ("node", "health"): NodeHealth,
}
SIMULATED = {node.id for node in load_nodes() if node.kind != "board"}
#: 60 ms between pings, less a millisecond for the timestamps' rounding.
MIN_GAP = timedelta(milliseconds=59)


def model_for(topic: str):
    parts = topic.split("/")
    return ROUTES.get((parts[2], parts[4])) if len(parts) == 5 else None


def topic_is_ingested(topic: str) -> bool:
    for pattern in topics.INGEST_SUBSCRIPTIONS:
        p, t = pattern.split("/"), topic.split("/")
        if len(p) == len(t) and all(a == "+" or a == b for a, b in zip(p, t, strict=True)):
            return True
    return False


class Report:
    def __init__(self) -> None:
        self.valid: collections.Counter[str] = collections.Counter()
        self.invalid: list[tuple[str, str, str]] = []
        self.not_ingested: set[str] = set()
        self.not_simulated: set[str] = set()
        self.sonar: dict[str, list] = collections.defaultdict(list)

    def record(self, topic: str, payload: bytes, retained: bool) -> None:
        model = model_for(topic)
        if retained or model is None:
            return
        try:
            parsed = model.model_validate_json(payload)
        except ValidationError as exc:
            if topics.parse_node_id(topic) != "board-1":
                self.invalid.append((topic, payload.decode("utf-8", "replace")[:400], str(exc)))
            return
        node_id = getattr(parsed, "node_id", None) or topics.parse_node_id(topic)
        if node_id not in SIMULATED:
            return
        self.valid[model.__name__] += 1
        if not topic_is_ingested(topic):
            self.not_ingested.add(topic)
        offline_will = isinstance(parsed, NodeHealth) and not parsed.online
        if parsed.sim is not True and not offline_will:
            self.not_simulated.add(topic)
        if isinstance(parsed, SensorReadings):
            self.sonar[parsed.node_id].append(parsed.ts)

    def timestamp_violations(self) -> list[tuple[str, object, object]]:
        bad = []
        for node_id, stamps in self.sonar.items():
            ordered = sorted(stamps)
            bad += [(node_id, a, b) for a, b in zip(ordered, ordered[1:]) if b - a < MIN_GAP]
        return bad

    def print(self) -> int:
        total = sum(self.valid.values())
        print("\n=== messages from the simulated nodes ===\n")
        if total == 0:
            print("  none received: is Unity running, and are the broker's address and password right?")
            return 1
        for name, count in sorted(self.valid.items()):
            print(f"  {name:<16} {count:>7}")
        print(f"  {'total':<16} {total:>7}")
        ok = True
        if self.invalid:
            ok = False
            print(f"\n  INVALID PAYLOADS: {len(self.invalid)}")
            for topic, payload, error in self.invalid[:5]:
                print(f"    {topic}\n      payload: {payload}\n      {error.splitlines()[0]}")
        if self.not_ingested:
            ok = False
            print(f"\n  TOPICS THE BACKEND DOES NOT SUBSCRIBE TO: {sorted(self.not_ingested)}")
        if self.not_simulated:
            ok = False
            print(f"\n  PAYLOADS WITHOUT sim=true on: {sorted(self.not_simulated)[:5]}")
        violations = self.timestamp_violations()
        readings = sum(len(stamps) for stamps in self.sonar.values())
        if violations:
            ok = False
            print(f"\n  SONAR TIMESTAMPS: {len(violations)} pairs closer than 60 ms")
            for node_id, a, b in violations[:5]:
                print(f"    {node_id}: {a.isoformat()} then {b.isoformat()}")
        else:
            print(f"\n  sonar timestamps: {readings} readings from {len(self.sonar)} nodes, "
                  "all distinct and at least 60 ms apart")
        print("\n  RESULT: " + ("conformant" if ok else "PROBLEMS FOUND"))
        return 0 if ok else 1


async def listen(args: argparse.Namespace, report: Report) -> None:
    async with aiomqtt.Client(
        hostname=args.host, port=args.port, username=args.username,
        password=os.environ.get("MQTT_PASSWORD") or None, identifier="spl-verify-simbridge",
    ) as client:
        await client.subscribe("spl/v1/#", qos=1)
        print(f"listening on {args.host}:{args.port} for up to {args.seconds} s", flush=True)

        async def pump() -> None:
            async for message in client.messages:
                report.record(str(message.topic), bytes(message.payload), bool(message.retain))

        task = asyncio.create_task(pump())
        loop = asyncio.get_running_loop()
        end = loop.time() + args.seconds
        try:
            while loop.time() < end and not (args.stop_file and args.stop_file.exists()):
                await asyncio.sleep(1.0)
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", default="localhost")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--username", default="backend")
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--stop-file", type=pathlib.Path, default=None)
    args = parser.parse_args()
    report = Report()
    try:
        asyncio.run(listen(args, report))
    except aiomqtt.MqttError as exc:
        print(f"connection failed: {exc}", file=sys.stderr)
        return 2
    return report.print()


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: The orchestrator**

`sim/unity/tools/accept_run.py`:

```python
#!/usr/bin/env python3
"""Plan 3's acceptance run against the throwaway stack - spec
docs/superpowers/specs/2026-10-05-unity-lot-simulation-3-design.md section 9.2.

    python sim/unity/tools/accept_stack.py up
    python sim/unity/tools/accept_run.py            # about 35 minutes
    python sim/unity/tools/accept_stack.py down

In order:
  1. pushes the calibration (polygons and camera URLs) as the stack's admin;
  2. check 9, second half: starts the mock and, once it publishes, has Unity try
     to start; Unity must refuse. The mock is stopped;
  3. starts verify_simbridge.py (checks 1 and 6) and Unity's run, on the
     acceptance profile, in batch mode with graphics;
  4. while Unity runs: samples slot_state every 5 s, releases each held exit
     through the API, fetches each zone's frame through the backend (check 7),
     and at minute 5 starts the mock, which must wait (check 9, first half);
  5. after Unity stops: the mock must resume on its own; it is then stopped;
  6. scores checks 1-10 against the verifier, the database, the API and Unity's log.

--manual is the fallback for a machine where batch mode cannot render: it writes
sim/unity/UserSettings/SplLocal.json for the throwaway stack, and asks you to
press Play (and Stop) on Assets/SmartParkingSim/Scenes/Lot.unity in the editor;
the same checks run against the editor's log.

It prints one row per check and exits 0 only when all pass. What it writes stays
under sim/unity/Logs (git-ignored); it prints no secret.
"""

import argparse
import json
import os
import pathlib
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta

REPO = pathlib.Path(__file__).resolve().parents[3]
TOOLS = REPO / "sim" / "unity" / "tools"
PROJECT_DIR = REPO / "sim" / "unity"
LOGS = PROJECT_DIR / "Logs"
LOCAL_SETTINGS = PROJECT_DIR / "UserSettings" / "SplLocal.json"
EDITOR_LOG = pathlib.Path(os.environ.get("LOCALAPPDATA", "")) / "Unity" / "Editor" / "Editor.log"
for _path in (REPO / "platform", REPO / "platform" / "shared" / "sp_schemas", REPO / "platform" / "backend", TOOLS):
    sys.path.insert(0, str(_path))

import accept_stack  # noqa: E402
import check  # noqa: E402
import push_calibration  # noqa: E402
from scripts.lot_geometry import ZONES, slots_for  # noqa: E402

RUN_TEST = "SmartParkingSim.Tests.Acceptance.AcceptanceRun.The_lot_runs_against_the_throwaway_stack"
REFUSAL_TEST = "SmartParkingSim.Tests.Acceptance.AcceptanceRun.It_refuses_to_start_while_the_mock_publishes"
SAMPLE_S = 5.0
FRAMES_AT_S = 180.0
MOCK_AT_S = 300.0
GATES = {"gate-moto-in", "gate-car-in", "gate-moto-out", "gate-car-out"}
EXIT_GATE = {"motorbike": "gate-moto-out", "car": "gate-car-out"}
SONAR_NODES = sorted({slot.sonar_node_id for zone in ZONES for slot in slots_for(zone)})
SIMULATED = sorted({zone.node_id for zone in ZONES} | set(SONAR_NODES) | GATES)
MOCK_STARTED = "no other simulator is publishing; starting"
MOCK_WAITING = "another simulator is publishing live as"
MOCK_RESUMED = "no other simulator is publishing any more; starting"
LOCAL_MARKER = "accept_run.py"


def now() -> datetime:
    return datetime.now(UTC)


def parse_utc(text: str) -> datetime:
    """A .NET round-trip UTC stamp (seven fractional digits and a Z)."""
    match = re.match(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d+))?Z", text)
    stamp = datetime.fromisoformat(match.group(1)).replace(tzinfo=UTC)
    return stamp + timedelta(microseconds=int((match.group(2) or "0")[:6].ljust(6, "0")))


# --- the stack ------------------------------------------------------------------------


def request(state: dict, path: str, method: str = "GET", body=None, token: str | None = None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(state["api"] + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=20) as response:
        return response.status, response.headers.get("Content-Type", ""), response.read()


def login(state: dict) -> str:
    return push_calibration.login(state["api"], state["admin_username"], state["admin_password"])


def psql(state: dict, sql: str) -> list[list[str]]:
    out = accept_stack.compose(
        "exec", "-T", "db", "psql", "-U", state["postgres_user"], "-d", state["postgres_db"],
        "-At", "-F", "|", "-c", sql, capture=True,
    ).stdout
    return [line.split("|") for line in out.splitlines() if line]


def ts(moment: datetime) -> str:
    return f"'{moment.isoformat()}'"


def mock(*args: str, capture: bool = False) -> subprocess.CompletedProcess:
    return accept_stack.compose("--profile", "sim", *args, capture=capture)


def mock_log() -> str:
    return mock("logs", "--no-color", "mock", capture=True).stdout


def wait_for(read, text: str, seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if text in read():
            return True
        time.sleep(2.0)
    return False


def slot_states(state: dict) -> dict[str, tuple[str, str]]:
    rows = psql(state, "select s.code, coalesce(ss.camera_state::text, ''), "
                       "coalesce(ss.ultrasonic_state::text, '') "
                       "from slots s left join slot_state ss on ss.slot_id = s.id")
    return {code: (camera, ultrasonic) for code, camera, ultrasonic in rows}


# --- Unity ----------------------------------------------------------------------------


def unity_env(state: dict, seconds: int) -> dict[str, str]:
    return {
        **os.environ,
        "SPL_ACCEPTANCE": "1",
        "SPL_PROFILE": "acceptance",
        "SPL_RUN_SECONDS": str(seconds),
        "SPL_MQTT_HOST": "localhost",
        "SPL_MQTT_PORT": str(state["mqtt_port"]),
        "SPL_API_URL": state["api"],
        "SPL_MQTT_PASSWORD": state["mqtt_password_simulator"],
        "SPL_SIM_CONTROL_TOKEN": state["sim_control_token"],
        "SPL_OPERATOR_USERNAME": state["admin_username"],
        "SPL_OPERATOR_PASSWORD": state["admin_password"],
    }


def unity_test(state: dict, test: str, name: str, seconds: int) -> subprocess.Popen:
    editor = check.find_unity_editor(check.unity_version())
    if editor is None:
        sys.exit("no Unity editor found: set UNITY_EDITOR to its Unity.exe")
    for suffix in (".xml", ".log"):
        (LOGS / f"{name}{suffix}").unlink(missing_ok=True)
    argv = [
        str(editor), "-batchmode", "-projectPath", str(PROJECT_DIR),
        "-runTests", "-testPlatform", "PlayMode", "-testFilter", test,
        "-testResults", str(LOGS / f"{name}.xml"), "-logFile", str(LOGS / f"{name}.log"),
    ]
    return subprocess.Popen(argv, env=unity_env(state, seconds))


def write_local_settings(state: dict) -> None:
    """--manual: the editor's Play reads SplLocal.json (git-ignored)."""
    if LOCAL_SETTINGS.exists() and LOCAL_MARKER not in LOCAL_SETTINGS.read_text(encoding="utf-8"):
        sys.exit(f"{LOCAL_SETTINGS} exists and was not written by this tool; move it aside first")
    LOCAL_SETTINGS.write_text(json.dumps({
        "written_by": LOCAL_MARKER,
        "profile": "acceptance",
        "mqtt_host": "localhost",
        "mqtt_port": state["mqtt_port"],
        "api_url": state["api"],
        "mqtt_password": state["mqtt_password_simulator"],
        "sim_control_token": state["sim_control_token"],
        "operator_username": state["admin_username"],
        "operator_password": state["admin_password"],
    }, indent=2), encoding="utf-8")


def online_nodes(state: dict) -> set[str]:
    return {row[0] for row in psql(state, "select id from nodes where online")}


# --- during the run -------------------------------------------------------------------


def release_held_exits(state: dict, since: datetime, seen: set[str], released: list) -> None:
    rows = psql(state, f"select a.id, s.vehicle_class from alerts a join sessions s on s.id::text = a.entity_id "
                       f"where a.kind = 'plate_mismatch' and a.entity = 'session' and a.ts >= {ts(since)}")
    for alert_id, vehicle_class in rows:
        if alert_id in seen:
            continue
        seen.add(alert_id)
        gate = EXIT_GATE.get(vehicle_class)
        if gate is None:
            continue
        status, _, body = request(state, f"/api/v1/gates/{gate}/open", "POST",
                                  {"reason": "acceptance: release a held exit", "auto_close_s": 15}, login(state))
        released.append({"alert": alert_id, "gate": gate, "published": status == 200 and json.loads(body)["published"]})


def check_frames(state: dict) -> tuple[bool, str]:
    """Check 7: each zone's frame through the backend is a JPEG Unity's snapshot server served."""
    token = login(state)
    failures = []
    for zone in ZONES:
        before = json.loads(urllib.request.urlopen("http://localhost:8099/stats", timeout=5).read())["served"]
        status, content_type, body = request(state, f"/api/v1/zones/{zone.id}/frame", token=token)
        after = json.loads(urllib.request.urlopen("http://localhost:8099/stats", timeout=5).read())["served"]
        served = after.get(str(zone.id), 0) > before.get(str(zone.id), 0)
        if not (status == 200 and content_type.startswith("image/jpeg") and body[:2] == b"\xff\xd8" and served):
            failures.append(zone.id)
    return (not failures, "all 7 zones" if not failures else f"zones {failures} did not come from Unity")


# --- the checks -----------------------------------------------------------------------


def bays_of(node_id: str) -> list[str]:
    return [slot.code for zone in ZONES for slot in slots_for(zone)
            if zone.node_id == node_id or slot.sonar_node_id == node_id]


def windows(log: str, what: str) -> list[tuple[str, datetime, float]]:
    pattern = rf"\[sim\] {what} (\S+) from (\S+) for (\d+) s"
    return [(name, parse_utc(start), float(seconds)) for name, start, seconds in re.findall(pattern, log)]


def score(state: dict, t0: datetime, t1: datetime, log: str, samples: list, extra: dict) -> dict:
    checks: dict[str, tuple[bool, str]] = {}
    checks["1 payloads conform"] = extra["verify"]

    seen = {row[0] for row in psql(state, f"select distinct node_id from node_health "
                                          f"where online and ts between {ts(t0)} and {ts(t1)}")}
    missing = sorted(set(SIMULATED) - seen)
    drops = windows(log, "dropout of")
    drop_ok = []
    for node_id, start, seconds in drops:
        index = 0 if any(zone.node_id == node_id for zone in ZONES) else 1
        bays = bays_of(node_id)
        went = any(start + timedelta(seconds=5) <= at <= start + timedelta(seconds=seconds - 2)
                   and any(states[bay][index] == "unknown" for bay in bays) for at, states in samples)
        back = any(start + timedelta(seconds=seconds + 15) <= at <= start + timedelta(seconds=seconds + 90)
                   and all(states[bay][index] != "unknown" for bay in bays) for at, states in samples)
        drop_ok.append(went and back)
    checks["2 nodes online; dropouts to UNKNOWN and back"] = (
        not missing and bool(drops) and all(drop_ok),
        f"missing {missing}; {sum(drop_ok)} of {len(drops)} dropouts went UNKNOWN and came back",
    )

    used = {gate for row in psql(state, f"select entry_gate, exit_gate from sessions where status = 'closed' "
                                        f"and created_at between {ts(t0)} and {ts(t1)} "
                                        f"and card_uid not like 'SIMG%'") for gate in row}
    def alerts(kind: str) -> int:
        return int(psql(state, f"select count(*) from alerts where kind = '{kind}' "
                               f"and ts between {ts(t0)} and {ts(t1)}")[0][0])
    full, tagged = alerts("rejected_full"), alerts("tag_vehicle_mismatch")
    released = any(r["published"] for r in extra["released"]) and "[sim] manual release at" in log
    checks["3 four lanes, LOT_FULL, tag mismatch, a released hold"] = (
        GATES <= used and full > 0 and tagged > 0 and released,
        f"lanes {sorted(used & GATES)}; {full} LOT_FULL; {tagged} tag mismatches; "
        f"{len(extra['released'])} releases",
    )

    reported: dict[str, set[str]] = {"camera": set(), "ultrasonic": set()}
    occupied: dict[str, set[str]] = {"camera": set(), "ultrasonic": set()}
    for code, source, any_occupied in psql(
        state, f"select s.code, e.source::text, bool_or(e.state::text = 'occupied') from slot_events e "
               f"join slots s on s.id = e.slot_id where e.sim and e.ts between {ts(t0)} and {ts(t1)} "
               f"and e.source::text in ('camera', 'ultrasonic') group by s.code, e.source"):
        reported[source].add(code)
        if any_occupied == "t":
            occupied[source].add(code)
    both = occupied["camera"] & occupied["ultrasonic"]
    checks["4 every bay from both sources; 40 seen occupied by both"] = (
        len(reported["camera"]) == 60 and len(reported["ultrasonic"]) == 60 and len(both) >= 40,
        f"camera {len(reported['camera'])}, ultrasonic {len(reported['ultrasonic'])}, both occupied {len(both)}",
    )

    bins = windows(log, "obstacle in")
    disagreed = [code for code, start, seconds in bins if any(
        start + timedelta(seconds=15) <= at <= start + timedelta(seconds=seconds)
        and states[code] == ("free", "occupied") for at, states in samples)]
    checks["5 an obstacle: sonar occupied, camera free"] = (
        bool(disagreed), f"{len(disagreed)} of {len(bins)} obstacles: {disagreed}")

    stamps: dict[str, list[float]] = {}
    for node_id, epoch in psql(state, f"select node_id, extract(epoch from ts) from sensor_readings "
                                      f"where sim and ts between {ts(t0)} and {ts(t1)} order by node_id, ts"):
        stamps.setdefault(node_id, []).append(float(epoch))
    close = sum(1 for values in stamps.values() for a, b in zip(values, values[1:]) if b - a < 0.059)
    checks["6 sonar timestamps distinct, 60 ms apart"] = (
        sorted(stamps) == SONAR_NODES and close == 0,
        f"{sum(len(v) for v in stamps.values())} readings from {len(stamps)} nodes; {close} too close",
    )

    checks["7 each zone's frame comes from Unity"] = extra["frames"]

    query = urllib.parse.urlencode({"include_sim": "true", "from": t0.isoformat(), "to": t1.isoformat()})
    _, _, body = request(state, f"/api/v1/evaluation/metrics?{query}", token=login(state))
    metrics = {m["source"]: m for m in json.loads(body)["metrics"] if m["period"] == "all"}
    truth = int(psql(state, f"select count(*) from slot_events where source::text = 'ground_truth' "
                            f"and ts between {ts(t0)} and {ts(t1)}")[0][0])

    def matrix_ok(source: str) -> bool:
        m = metrics.get(source)
        if not m or m["n"] == 0:
            return False
        c = m["confusion"]
        return c["true_positive"] + c["false_positive"] + c["true_negative"] + c["false_negative"] == m["n"]

    checks["8 confusion matrices on Unity's ground truth"] = (
        truth > 0 and matrix_ok("camera") and matrix_ok("ultrasonic"),
        f"{truth} ground-truth rows; n camera {metrics.get('camera', {}).get('n')}, "
        f"ultrasonic {metrics.get('ultrasonic', {}).get('n')}",
    )

    checks["9 the guards: Unity refuses, the mock waits and resumes"] = extra["guards"]

    worst = re.findall(r"worst one-second window so far (\d+)", log)
    fps = float(worst[-1]) if worst else 0.0
    checks["10 at least 30 frames a second"] = (fps >= 30 and extra["unity_passed"], f"worst {fps:.0f} fps")
    return checks


# --- the run --------------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seconds", type=int, default=1200, help="How long Unity runs (spec: 20 minutes).")
    parser.add_argument("--manual", action="store_true", help="Press Play in the editor instead of batch mode.")
    args = parser.parse_args()
    if not accept_stack.STATE.exists():
        sys.exit("no throwaway stack: run python sim/unity/tools/accept_stack.py up first")
    state = json.loads(accept_stack.STATE.read_text(encoding="utf-8"))
    LOGS.mkdir(parents=True, exist_ok=True)
    extra: dict = {"released": []}

    push_calibration.push(state["api"], login(state), push_calibration.DEFAULT_CAMERA_BASE)
    if args.manual:
        write_local_settings(state)

    # Check 9, second half: Unity refuses while the mock publishes.
    mock("up", "-d", "--no-deps", "mock")
    mock_up = wait_for(mock_log, MOCK_STARTED, 240)
    time.sleep(15)
    if args.manual:
        mark = EDITOR_LOG.stat().st_size if EDITOR_LOG.exists() else 0
        print("\n>>> Press Play on Assets/SmartParkingSim/Scenes/Lot.unity now: Unity must refuse.", flush=True)
        refused = wait_for(lambda: EDITOR_LOG.read_text(encoding="utf-8", errors="replace")[mark:],
                           "[sim] refusing to start: another publisher is live as", 300)
        print(">>> Press Stop.", flush=True)
        time.sleep(20)
    else:
        refusal = unity_test(state, REFUSAL_TEST, "accept-refusal", 0)
        refusal.wait(timeout=1200)
        refused, _ = check.nunit_summary(LOGS / "accept-refusal.xml")
    mock("stop", "mock")
    # The mock left without a will: wait for the backend's offline sweep before Unity starts.
    wait_for(lambda: "" if online_nodes(state) & set(SIMULATED) else "clear", "clear", 120)

    # Checks 1 and 6 listen for the whole run.
    stop_file = LOGS / "accept-verify.stop"
    stop_file.unlink(missing_ok=True)
    verify_out = (LOGS / "accept-verify.txt").open("w", encoding="utf-8")
    verify = subprocess.Popen(
        [sys.executable, str(TOOLS / "verify_simbridge.py"), "--port", str(state["mqtt_port"]),
         "--seconds", str(args.seconds + 3600), "--stop-file", str(stop_file)],
        env={**os.environ, "MQTT_PASSWORD": state["mqtt_password_backend"]},
        stdout=verify_out, stderr=subprocess.STDOUT,
    )

    if args.manual:
        mark = EDITOR_LOG.stat().st_size if EDITOR_LOG.exists() else 0
        print(f"\n>>> Press Play now. Leave it running; you will be asked to press Stop in "
              f"{args.seconds // 60} minutes.", flush=True)
        if not wait_for(lambda: "up" if set(SIMULATED) <= online_nodes(state) else "", "up", 600):
            sys.exit("Unity's 14 nodes did not come online within 10 minutes")
        run = None
    else:
        run = unity_test(state, RUN_TEST, "accept-run", args.seconds)
    t0 = now()
    samples: list = []
    seen_alerts: set[str] = set()
    mock_started_at = None
    mock_waited = False
    extra["frames"] = (False, "not reached")
    while (run.poll() is None) if run else (now() - t0).total_seconds() < args.seconds + 60:
        elapsed = (now() - t0).total_seconds()
        try:
            samples.append((now(), slot_states(state)))
            release_held_exits(state, t0, seen_alerts, extra["released"])
            if extra["frames"][1] == "not reached" and elapsed >= FRAMES_AT_S:
                extra["frames"] = check_frames(state)
        except (subprocess.CalledProcessError, urllib.error.URLError, OSError) as exc:
            print(f"(a sample failed: {exc})", flush=True)
        if mock_started_at is None and elapsed >= MOCK_AT_S:
            mock("up", "-d", "--no-deps", "mock")
            mock_started_at = now()
        if mock_started_at is not None and not mock_waited:
            mock_waited = MOCK_WAITING in mock_log()
        if run is not None and elapsed > args.seconds + 1800:
            run.kill()
            break
        time.sleep(SAMPLE_S)
    if run is None:
        print("\n>>> Press Stop now.", flush=True)
        wait_for(lambda: "gone" if not online_nodes(state) & set(SIMULATED) else "", "gone", 600)
    t1 = now()
    stop_file.touch()
    verify_code = verify.wait(timeout=120)
    verify_out.close()
    verify_text = (LOGS / "accept-verify.txt").read_text(encoding="utf-8", errors="replace")
    extra["verify"] = (verify_code == 0, verify_text.strip().splitlines()[-1] if verify_text.strip() else "no output")

    resumed = wait_for(mock_log, MOCK_RESUMED, 150)
    mock("stop", "mock")
    extra["guards"] = (refused and mock_up and mock_waited and resumed,
                       f"unity refused {refused}; mock waited {mock_waited}; resumed {resumed}")

    if run is not None:
        log = (LOGS / "accept-run.log").read_text(encoding="utf-8", errors="replace")
        extra["unity_passed"], unity_summary = check.nunit_summary(LOGS / "accept-run.xml")
        print(f"Unity's run: {unity_summary}")
    else:
        log = EDITOR_LOG.read_text(encoding="utf-8", errors="replace")[mark:]
        extra["unity_passed"] = True
        LOCAL_SETTINGS.unlink(missing_ok=True)

    checks = score(state, t0, t1, log, samples, extra)
    print("\ncheck                                                    result  detail")
    for name, (passed, detail) in checks.items():
        print(f"{name:<56} {'pass' if passed else 'FAIL':<7} {detail}")
    report = {"t0": t0.isoformat(), "t1": t1.isoformat(),
              "checks": {name: {"passed": passed, "detail": detail} for name, (passed, detail) in checks.items()}}
    (LOGS / "accept-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 0 if all(passed for passed, _ in checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 5: Bring up the throwaway stack**

```bash
D:/SmartParkingLot/platform/.venv/Scripts/python.exe D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/sim/unity/tools/accept_stack.py up
```
Expected: the last lines name the broker, API and Postgres ports, and the state file; no secret is
printed. `docker ps --filter label=com.docker.compose.project=spl-unity --format "{{.Names}} {{.Status}}"`
lists four containers, all `healthy` or `Up`. The live stack's containers are untouched:
`docker ps --filter label=com.docker.compose.project=smartparkinglot --format "{{.Names}} {{.Status}}"`
shows the same uptimes as before this step.

If a port in `CANDIDATES` is reported unavailable everywhere, stop and report it: picking ports is
the controller's decision.

- [ ] **Step 6: Run the acceptance**

It takes about 35 minutes: run it in the background (Bash `run_in_background`, timeout 7200000) and
wait for it once.

```bash
D:/SmartParkingLot/platform/.venv/Scripts/python.exe D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/sim/unity/tools/accept_run.py
```

Expected: exit 0 and ten `pass` rows. On a FAIL:
- read `sim/unity/Logs/accept-run.log` (Unity), `accept-verify.txt` and `accept-report.json`;
- a defect in this plan's code is fixed in a new commit, with a test where the defect is testable in
  EditMode, and the run repeated;
- if Unity cannot render in batch mode (`accept-run.log` shows the cameras' renders failing, or no
  `[accept] running` line), stop and report BLOCKED: the controller asks the user to run
  `accept_run.py --manual` and press Play and Stop in the editor when it says so;
- if check 7 fails with the snapshot server serving nothing to the backend, Windows' firewall may be
  blocking Unity's port 8099 from Docker: report it, the user decides whether to allow it.

- [ ] **Step 7: Take the throwaway stack down**

Always, whatever the result:

```bash
D:/SmartParkingLot/platform/.venv/Scripts/python.exe D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3/sim/unity/tools/accept_stack.py down
```
Expected: `spl-unity is down`. `git status` shows no `platform/.env` and nothing under
`sim/unity/UserSettings/` or `sim/unity/Logs/` (both git-ignored).

- [ ] **Step 8: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3 add sim/unity/Assets/SmartParkingSim/Tests/Acceptance sim/unity/tools/accept_stack.py sim/unity/tools/accept_run.py sim/unity/tools/verify_simbridge.py
```
```bash
git -C D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3 commit -m "test: a 20-minute acceptance run of Unity against a throwaway stack scores the spec's ten checks" -m "Plan 3 task 9 (spec 2026-10-05 sections 9.1-9.2). accept_stack.py brings up the spl-unity compose project with fresh secrets and safe ports; PlayMode tests run the lot and the refusal; accept_run.py exercises both guards, releases held exits, samples the database and scores checks 1-10; verify_simbridge.py checks only live simulated messages, per-node sonar timestamps included." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

Report the ten rows (pass or FAIL and the detail column) in the task report.

---

### Task 10: Docs

Spec §10. Doc `05` describes the delivered simulation and gains a revision history; doc `06` §9's
Phase 6 and its revision history follow; `sim/unity/README.md` and `SCENE.md` are rewritten; the
2026-09-08 spec gets dated notes and an `**Amended by:**` line. Notes use the 2c-5 form: an italic
line `*Amended 2026-10-05 (plan 3): …*` under the amended heading.

**Files:**
- Modify: `docs/05-simulation.md`, `docs/06-iot-platform-claude-code-guide.md`,
  `docs/superpowers/specs/2026-09-08-unity-simulation-design.md`
- Rewrite: `sim/unity/README.md`, `sim/unity/SCENE.md`

**Interfaces:** Consumes the names and figures of Tasks 1–9. Produces no code.

- [ ] **Step 1: Doc `05`**

Five replacements and two additions, each by exact text.

1. In §3.1, item 1: replace
   ``A Unity scene publishing to `spl/v1/slot/+/state` and `spl/v1/gate/+/event` lets you``
   with
   ``A Unity scene publishing what the nodes publish (`spl/v1/zone/+/slots`, `spl/v1/sensor/+/readings`, `spl/v1/gate/+/event` and the rest) lets you``.

2. In §3.1, replace item 2 (the whole line starting `2. **Virtual ultrasonic is a raycast.**`) with:

```markdown
2. **Virtual ultrasonic is a cone of raycasts.** Thirteen rays across the beam (the axis, and rings at θ/4 and θ/2, whose edge is doc `04`'s footprint `D(d) = 2·d·tan(θ/2)`), with the nearest hit as the reading, because an ultrasonic sensor hears the first echo. You can then *inject faults*: Gaussian noise, echo dropouts, curved-surface scatter. That lets you test your filtering logic against failure modes you cannot reliably reproduce with real hardware on demand.
```

3. In §3.1, replace item 3 (the whole line starting `3. **Virtual cameras are real cameras.**`) with:

```markdown
3. **Virtual cameras are real cameras.** A Unity `Camera` renders a mask of the zone's vehicles, and the zone node's own rule turns it into fill ratios (FR-5.3), with real perspective and real occlusion. The camera poses are derived from the bays by doc `04`'s rules (`platform/backend/scripts/sensor_geometry.py`), whose tests check the ≥ 20° elevation rule of doc `04` §3.5 and the bay's size in the image; the simulation renders from exactly those poses, so the validation is a report figure.
```

4. In §3.1, item 5: replace
   `You have 10 physical slots. In Unity you can build 200 and measure`
   with
   `The pilot instruments ten bays of the 60-bay lot; the simulation instruments all 60 with both sensors, and can build 200 to measure`.

5. At the end of §3.2 (after its last bullet, the one starting `- **BlenderProc**`), add a blank line and:

```markdown
*Amended 2026-10-05 (plan 3): the delivered simulation builds the lot and every vehicle from procedural primitives at their real dimensions (decision U5), so it needs no Blender asset to run. Blender stays the tool for the report's hero renders.*
```

6. Replace everything from the line `## 4. Simulation architecture` up to (not including) the `---` line
   before `## 5.` with:

````markdown
## 4. Simulation architecture

The simulation is a Unity 6 project in `sim/unity/` (the Universal Render Pipeline, MQTTnet 4.3, Newtonsoft JSON). It drives the real platform through the real broker, in place of the Python mock while it runs.

```
┌──────────────────────────── UNITY  sim/unity ─────────────────────────────┐
│  LotData.generated.cs  ← lot_geometry · sensor_geometry · nodes.yaml ·     │
│                           demo_fleet · journeys.py · sp_schemas.topics     │
│  LotBuilder: 60 bays, 7 zones, 4 lanes, 7 camera poles, 60 sonar frames    │
│                                                                             │
│  TrafficDirector ── Traffic (the mock's journeys) ── vehicles on paths      │
│     captures, card taps ▼                 ▲ barrier commands                │
│  Barriers: the arms, a retained GateStatus                                  │
│                                                                             │
│  VirtualSonar ×60 → SonarNode ×6     VirtualCamera ×7 → ZoneNode ×4        │
│  13-ray cone, noise, lost echoes,    class mask → bay index map →          │
│  sensor by sensor at 60 ms,          fill ratio, 0.45 / 0.25, 2-of-3,      │
│  median of 5, 1.90 m, 2-of-3         frame health; frames on :8099         │
│                                                                             │
│  SimBridge: 14 MQTT connections, one per node, each with its will;         │
│  heartbeats, dropouts, the guard, the reset, ground truth over REST        │
└──────────────────────────────────┬──────────────────────────────────────────┘
                                   │ same topics, same sp_schemas payloads, sim=true
                                   ▼
              Mosquitto · FastAPI · Postgres/TimescaleDB · /admin · /board
```

- **Nothing is typed twice.** `sim/unity/tools/generate_lot_data.py` writes `LotData.generated.cs` from the platform's sources: the bays, zones, lanes and plan features from `lot_geometry.py`; the camera rigs and sonar mounts from `sensor_geometry.py`; the 15 node ids from `nodes.yaml`; the registered fleet and the type and colour mixes from `demo_fleet.py`; the scenario mix from the mock's `journeys.py`; the topic templates from `sp_schemas`. The DTOs are generated from the `sp_schemas` models by `generate_csharp_dtos.py`. Both generators' `--check` run in `check.py`'s `contract` gate, so a change to the lot, the nodes, the fleet, the mix or the contract either reaches Unity or fails the gate.
- **Vehicles physically occupy bays.** A port of the mock's journey state machine sends motorbikes and light vehicles (a sedan to a pickup; the car bays are one size, 2.5 × 5.0 m) through the four lanes on Poisson arrivals: a capture at the barrier line, a card tap, the barrier opening only on the platform's command, a bay, a dwell, the way out. A full class still comes to the gate, so `LOT_FULL` is exercised.
- **Two independent sensors on every bay.** Sixty virtual sonars on six nodes fire strictly one after another, five pings 60 ms apart each, a 3.0 s sweep; the median, the 1.90 m threshold and 2-of-3; each decision its own message, stamped at its own ping. Seven virtual cameras on four zone nodes render a mask of their class's vehicles; a per-pixel bay index map built from the polygons in the retained zone config turns it into fill ratios; the 0.45 / 0.25 dead band, 2-of-3, and a frame-health check. A bin in a free bay is heard by the sonar and not seen by the camera; so is a motorbike in a car bay. The sources disagree for the reasons they would in the lot.
- **The nodes' own wire format.** One MQTT connection per simulated node (14; the board is the real kiosk), each with its last will, retained heartbeats every 5 s, and doc `06` §4.3's publishing rule: on change plus a 60 s keep-alive. A dropout publishes the will and falls silent.
- **The mock or Unity, never both.** Both publish as the same node ids. Each listens for live heartbeats before it starts: Unity refuses to start while the mock publishes; the mock waits while Unity publishes and resumes on its own when Unity stops. At every start the previous simulator's open sessions are retired.
- **Ground truth for FR-10.** With an operator login, Unity posts each bay's true state (a vehicle in it, or not) when it changes, so the evaluation endpoints with `include_sim=true` build confusion matrices before any hardware exists.
- **The calibration view.** Each zone's frame is served on port 8099. `push_calibration.py` projects every bay through the same rigs, writes the polygons and points each zone's `camera_url` at its frame, so `/admin/zones` shows the simulated view with the real polygons over it.

The critical constraint stands: **the simulation publishes exactly the payloads real hardware does**, from the schemas in `shared/sp_schemas`. If the simulator and the hardware could drift apart, the simulator would stop being a test and become a demo.

Every simulated payload carries `sim=true` (only the offline will cannot, and it is a node going away), and the evaluation queries leave simulated rows out unless asked. Do **not** let simulated events into the comparison study.

`sim/unity/tools/accept_run.py` runs the simulation for 20 minutes against a throwaway compose stack and checks ten things, from every payload conforming to the schemas to 30 frames a second. `sim/unity/README.md` covers setup and running; `sim/unity/SCENE.md` the coordinates, rigs and paths.

````

7. Replace everything from the line `## 5. Build milestones (timeboxed, in priority order)` up to (not
   including) the `---` line before `## 6.` with:

```markdown
## 5. Build milestones

| # | Milestone | Status | Delivers |
|---|---|---|---|
| **S1** | Static scene: the 60-bay lot built from generated data — bays, aisles, roads, plazas, four gates, seven camera poles, sixty sonar frames, the LED board | Delivered (plan 3, 2026-10) | J1 partially; a visual for the report |
| **S2** | Vehicles: Poisson arrivals per class, kinematic paths through the gates to a promised bay, dwell, the way out; queues at the barriers; bins in free bays | Delivered (plan 3) | J3 — the behavioural simulation |
| **S3** | Virtual sonar and the bridge: 60 cone sensors on 6 nodes, round-robin at 60 ms, noise, lost echoes and scatter, publishing real MQTT with heartbeats, wills and dropouts | Delivered (plan 3) | **J4 — the platform is testable with zero hardware** |
| **S4** | Virtual cameras: class masks, fill ratios from the platform's own polygons, frame health, the calibration view; ground truth for FR-10 | Delivered (plan 3) | J4 for the camera path; the fill-ratio logic and the comparison pipeline validated |
| **S5** | Unity Perception: domain randomisation (sun angle, weather, vehicle models, colours, textures) and a labelled dataset export | Next | J2 — synthetic training data with exact masks |
| **S6** | Scale test: 200 bays, 20 cameras, platform throughput and dashboard responsiveness | Next | FR-10.5 scalability evidence |

S1–S4 came as one plan rather than four timeboxes, because the simulation drives the 60-bay lot the platform already runs, with both sensors on every bay. **Stop-loss** still applies to what is left: S5 and S6 earn their time only once the comparison study has real footage to measure against.

```

8. Under `## 6. Blender task list (small, do it first)`, before its list, add a blank line and:

```markdown
*Amended 2026-10-05 (plan 3): not used. The simulation builds the lot and every vehicle from procedural primitives at their real dimensions (decision U5), so it needs no asset and no licence. The list stays for the report's hero renders, which remain optional.*
```

9. At the end of the file, after the Sources list, add:

```markdown

---

## Revision history

| Date | Plan | Sections | Change |
|---|---|---|---|
| 2026-10-05 | 3 (`docs/superpowers/specs/2026-10-05-unity-lot-simulation-3-design.md` §10) | §3.1, §3.2, §4, §5, §6 | The Unity simulation was built for the 60-bay lot: generated data, both physical sensors on every bay, one connection per node, the guard between the mock and Unity, ground truth and the calibration view. S1–S4 are delivered and S5 and S6 are next. The Blender list is not used, because the lot and the vehicles are procedural primitives. §7's limits stand unchanged. |
```

- [ ] **Step 2: Doc `06`**

In §9, replace the Phase 6 block

```markdown
### Phase 6 — Simulation bridge
Build: Unity `SimBridge` publishing real MQTT with `sim: true`; all evaluation queries exclude `sim = true`.

**DoD**
- [ ] Unity drives the dashboard end to end with no hardware connected
- [ ] `/api/v1/evaluation/metrics` returns identical results with the simulator running and stopped
```

with

```markdown
### Phase 6 — Simulation bridge
Build: the Unity simulation of the 60-bay lot in `sim/unity/` (doc `05` §4): generated lot data, vehicles on the mock's journeys, 60 virtual sonars and 7 virtual cameras on the real node ids, one MQTT connection per node with its will, `sim: true` on every payload; all evaluation queries exclude `sim = true` unless asked with `include_sim=true`. The mock and Unity guard against running together.

**DoD**
- [x] Unity drives the dashboard end to end with no hardware connected (plan 3's acceptance run, 2026-10)
- [x] Every simulated payload conforms to `sp_schemas` (`sim/unity/tools/verify_simbridge.py`, in the same run)
- [ ] `/api/v1/evaluation/metrics` returns identical results with the simulator running and stopped
```

and add a row at the end of its revision history table:

```markdown
| 2026-10-05 | 3 (`docs/superpowers/specs/2026-10-05-unity-lot-simulation-3-design.md` §10) | §9 | Phase 6 describes the delivered Unity simulation of the 60-bay lot, and its DoD records what plan 3's acceptance run showed. |
```

- [ ] **Step 3: The 2026-09-08 spec**

In `docs/superpowers/specs/2026-09-08-unity-simulation-design.md`:
- after the header line `**Depends on:** the platform in \`platform/\`, already built and verified through Phase 5`, add:
  ```markdown
  **Amended by:** `docs/superpowers/specs/2026-10-05-unity-lot-simulation-3-design.md` (§2–§8, §10)
  ```
- under each heading below, after a blank line, add the note:

| Heading | Note |
|---|---|
| `### 2.1 Identity` | `*Amended 2026-10-05 (plan 3): superseded. The simulation runs the 60-bay lot's 14 simulated node ids from nodes.yaml (four gates, four zone nodes, six sonar nodes), with client ids spl-unity-{node}; the simulator account gained one read rule, spl/v1/node/+/health, for the guard between the mock and Unity.*` |
| `## 3. Scene geometry` | `*Amended 2026-10-05 (plan 3): superseded. The scene is generated from lot_geometry.py and sensor_geometry.py; sim/unity/SCENE.md describes it.*` |
| `### 4.2 Vehicles` | `*Amended 2026-10-05 (plan 3): superseded. The catalog covers both classes: five motorbike types, and light vehicles only for the one 2.5 x 5.0 m car bay (sedan, hatchback, SUV or crossover, minivan, pickup, other light); no truck.*` |
| `### 4.3 Sensors` | `*Amended 2026-10-05 (plan 3): carried over, with the sweep made sensor-major and each decision stamped at its own last ping; the cameras render on demand through URP's render requests.*` |
| `### 4.4 Gates` | `*Amended 2026-10-05 (plan 3): superseded. Four lanes, each its own gate node, on journeys ported from the mock; the barrier closes after pass-through or auto_close_s.*` |
| `### 4.5 Bridge` | `*Amended 2026-10-05 (plan 3): carried over: one connection per node with its own will, inbound messages handled on the main thread. A dropout now publishes the will payload itself, and Play stopping publishes it for every node.*` |
| `## 5. Platform change` | `*Amended 2026-10-05 (plan 3): superseded. include_sim already exists on the evaluation endpoints; plan 3's platform changes are the guard's ACL read rule, the mock's guard and sensor_geometry.py.*` |
| `## 6. Testing` | `*Amended 2026-10-05 (plan 3): superseded. Unity is installed: the behaviour is under EditMode tests in check.py's unity gate, and an acceptance run checks the rest against a throwaway stack.*` |
| `## 7. Deliverables` | `*Amended 2026-10-05 (plan 3): superseded by plan 3's file structure (docs/superpowers/plans/2026-10-05-unity-lot-simulation-3.md).*` |
| `## 8. Build order` | `*Amended 2026-10-05 (plan 3): superseded by plan 3's ten tasks.*` |

- [ ] **Step 4: `sim/unity/README.md`**

Replace the whole file with:

````markdown
# The Unity simulation of the 60-bay lot

A Unity 6 simulation drives the real platform through the real broker, in place of the Python mock
while it runs: vehicles physically occupy bays, and 60 virtual sonars and 7 virtual cameras work out
whether they can tell. Design: `docs/superpowers/specs/2026-10-05-unity-lot-simulation-3-design.md`;
overview: doc `05` §4; the scene's numbers: `SCENE.md`.

## What you need

- Unity 6000.6.0f1 (the version in `ProjectSettings/ProjectVersion.txt`) from Unity Hub, with a
  licence activated. Open the project from Unity Hub at `sim/unity`; the first import takes minutes.
- The platform running: the live stack (`platform/docker-compose.yml`) or the throwaway one below.
- The host Python venv, `platform/.venv`, for the tools.

## Settings and secrets

Nothing secret is committed. Create `sim/unity/UserSettings/SplLocal.json` (`UserSettings/` is
git-ignored):

```json
{
  "mqtt_host": "localhost",
  "mqtt_port": 1883,
  "api_url": "http://localhost:8000",
  "mqtt_password": "<platform/.env's MQTT_PASSWORD_SIMULATOR>",
  "sim_control_token": "<platform/.env's SIM_CONTROL_TOKEN>",
  "operator_username": "<an operator or admin account, for ground truth>",
  "operator_password": "<its password>"
}
```

Environment variables win over the file: `SPL_MQTT_HOST`, `SPL_MQTT_PORT`, `SPL_API_URL`,
`SPL_MQTT_PASSWORD`, `SPL_SIM_CONTROL_TOKEN`, `SPL_OPERATOR_USERNAME`, `SPL_OPERATOR_PASSWORD`, and
`SPL_PROFILE` (`acceptance` picks the acceptance profile; `"profile"` in the file does the same). Unity
logs its settings with every secret masked. Without an operator login it runs without ground truth
and says so once.

Every other tunable is on the `SimRunner` object of `Assets/SmartParkingSim/Scenes/Lot.unity`
(`SimConfig`), each with the rule it implements.

## A run against the live stack

1. Stop the mock, which publishes as the same nodes:
   `docker compose -f D:/SmartParkingLot/platform/docker-compose.yml stop mock`
2. Push the calibration, saving what it replaces (the password from `SPL_OPERATOR_PASSWORD`, or a
   prompt): `python sim/unity/tools/push_calibration.py --save calibration-backup.json`
3. Open `Assets/SmartParkingSim/Scenes/Lot.unity` and press Play. The console shows the guard, the
   reset, the seed check, 14 nodes connecting, then `[sim] running`.
4. Watch `/admin` (both sources, the lot plan, the calibration view) and `/board`.
5. Press Stop: every node reports offline at once.
6. Put things back: `python sim/unity/tools/push_calibration.py --restore calibration-backup.json`,
   then `docker compose -f D:/SmartParkingLot/platform/docker-compose.yml start mock`.

## The mock or Unity, never both

Both publish as the same 14 node ids. Before it starts, each listens on `spl/v1/node/+/health` for
8 s; a live heartbeat from one of its nodes means another simulator is running.
- Unity refuses to start while the mock publishes, and says how to stop it.
- The mock, started while Unity runs, waits and logs why, probes again every 30 s, and starts on its
  own once Unity stops.

At every start the simulator retires the sessions its predecessor left open
(`POST /api/internal/sim/reset`). The guard needs the broker's ACL from plan 3 (the simulator may read
`spl/v1/node/+/health`); a broker started before it hears nothing, and lets both run.

## Tests

`python platform/check.py --only unity` runs the EditMode tests in batch mode; the editor must not have
the project open. Where Unity is not installed the gate reports `skipped`.

`--only contract` checks `LotData.generated.cs` and the DTOs against the platform. After changing the
lot, the nodes, the fleet, the mix or the contract, regenerate them:

```bash
python sim/unity/tools/generate_lot_data.py
```
```bash
python sim/unity/tools/generate_csharp_dtos.py
```

## The acceptance run

On a throwaway compose project, `spl-unity`, that never touches the live stack:

```bash
python sim/unity/tools/accept_stack.py up
```
```bash
python sim/unity/tools/accept_run.py
```
```bash
python sim/unity/tools/accept_stack.py down
```

`accept_run.py` runs Unity for 20 minutes in batch mode with graphics and scores spec §9.2's ten
checks; `--manual` asks you to press Play and Stop in the editor instead. Reports land in
`sim/unity/Logs/` (git-ignored).

## Troubleshooting

| Symptom | Cause |
|---|---|
| `[sim] refusing to start: another publisher is live as …` | The mock is running: stop it (above). |
| `no password for the simulator account` | `SplLocal.json` has no `mqtt_password`. |
| Nodes keep reconnecting with `NotAuthorized` | The password is not the simulator account's. |
| `[sim] … no polygons for zone N yet` | Push the calibration: a zone node takes its polygons from its retained config. |
| `/admin/zones` shows the placeholder | The zone's `camera_url` is not `http://host.docker.internal:8099/zone/N.jpg`, or the firewall blocks Unity's port 8099 from Docker. |
| `the database is not seeded with the current lot` | `docker compose -f D:/SmartParkingLot/platform/docker-compose.yml exec backend python -m scripts.seed` |
| `DUPLICATE_CARD` refusals after a start | The reset failed: check `sim_control_token`. |
| Fewer than 30 frames a second | Close other GPU work; the cameras render one zone a frame, so a slow frame is usually the GPU. |
````

- [ ] **Step 5: `sim/unity/SCENE.md`**

Replace the whole file with:

````markdown
# The simulated lot

Everything here is generated from the platform's sources by `sim/unity/tools/generate_lot_data.py`:
change the source and regenerate; never edit `LotData.generated.cs`.

## Coordinates

The lot plan's (x, z) in metres is Unity's world (x, 0, z), with +y up: +x east, +z north, the
origin at the west end of the central road's south edge (`lot_geometry.py`). `LotMath.ToWorld` is the
one conversion.

## The lot

| Part | Where (plan metres) |
|---|---|
| Motorbike fingers M1, M2, M3 | x 0–6.9, 8.4–15.3, 16.8–23.7; z −5 to 0 |
| Motorbike fingers M4, M5 | x 0–6.9, 8.4–15.3; z 6 to 11 |
| One finger | a west row of five 1.0 × 2.2 m bays (01–05), a 2.5 m aisle, an east row (06–10) |
| Car rows C1, C2 | x 26–31 and 37–42, z −12.5 to 0; five 2.5 × 5.0 m bays each; the car aisle x 31–37 |
| Central road | x −6 to 48, z 0 to 6; driven west to east on z = 3 |
| Entry road, exit road | x −6 to 0 and 42 to 48; z 6 to 26 |
| Entry plaza, exit plaza | x −11 to 0 and 42 to 53; z 26 to 32; the barriers on z = 29 |
| Lanes | motorbike in x −11 to −6, car in −6 to 0, car out 42 to 47, motorbike out 47 to 53 |

Only the ground has a collider among the lot's parts: an empty bay's echo is the floor, at 2.40 m.

## The cameras

| Zone | Node | Camera | Pose |
|---|---|---|---|
| 1, M1 | zone-m-1 | nadir | (3.45, 4.5, −2.5), the image's top to the north |
| 2, M2 | zone-m-1 | nadir | (11.85, 4.5, −2.5) |
| 3, M3 | zone-m-2 | nadir | (20.25, 4.5, −2.5) |
| 4, M4 | zone-m-2 | nadir | (3.45, 4.5, 8.5) |
| 5, M5 | zone-m-3 | nadir | (11.85, 4.5, 8.5) |
| 6, C1 | zone-c-1 | oblique | (36.0, 5.5, −6.25), looking at (28.5, 0, −6.25) |
| 7, C2 | zone-c-1 | oblique | (32.0, 5.5, −6.25), looking at (39.5, 0, −6.25) |

All render 1280 × 720 with a 60° vertical field of view (`sensor_geometry.py`, whose tests hold them
to doc `04` §3.5: every bay wholly in frame, a bay's short side at least 138 px, the car rows seen at
25° or steeper). A camera's pole stands clear of every aisle and out of its view.

## The sonars

One per bay, 2.4 m up over the bay's middle along the row, 1.0 m (motorbike) or 2.25 m (car) behind
its front line, the edge on the aisle. Nodes `sonar-m1` to `sonar-m5` take one finger each, index 0–9
in bay order; `sonar-c1` takes C1 (0–4) and C2 (5–9).

## Vehicles

| Class | Type | L × W × H (m) |
|---|---|---|
| Motorbike | scooter | 1.87 × 0.68 × 1.10 |
| Motorbike | underbone | 1.92 × 0.70 × 1.08 |
| Motorbike | manual_moto | 2.00 × 0.72 × 1.09 |
| Motorbike | big_bike | 2.10 × 0.80 × 1.15 |
| Motorbike | electric_moto | 1.85 × 0.68 × 1.09 |
| Car | sedan | 4.60 × 1.80 × 1.45 |
| Car | hatchback | 4.00 × 1.75 × 1.50 |
| Car | suv_crossover | 4.70 × 1.90 × 1.75 |
| Car | van_minibus (minivan) | 4.90 × 1.90 × 1.80 |
| Car | pickup | 5.37 × 1.92 × 1.88 |
| Car | other | 3.80–4.80 × 1.70–1.90 × 1.45–1.85, drawn per vehicle |

Car bays are one size, for light vehicles only; no truck is simulated. A motorbike's saddle is at
0.78 m and its handlebar at its full height. A parked vehicle's far end is 0.05 m inside the bay's
back line; a pickup overhangs the front line by about 0.4 m.

## Paths

A vehicle's centre follows waypoints (`Paths.cs`); it faces along its way, or against it while backing.
1. **Approach**: from 12 m north of its entry barrier, south to the stop line, its front 0.5 m short of
   the barrier. Vehicles queue there with a 2 m gap (1 m between motorbikes).
2. **In**: through the barrier, down the entry road (x = −3), east along the central road (z = 3), into
   its aisle, nose first into its bay; a motorbike is pushed the last 2 m at 1.2 m/s.
3. **Out**: backing out to the aisle, out to the central road, east to the loop's corner (45, 3).
4. **Exit**: up the exit road to its class's exit stop line, queued as at the entry.
5. **Depart**: through the exit barrier and 12 m north, where it is removed. A vehicle refused at the
   entry turns round and leaves the same way; one held at the exit and not released in three minutes is
   removed.

Speeds: a car 4 m/s on the roads and 1.5 m/s in an aisle; a motorbike 3.5 and 1.5 m/s.

## Layers

`SplVehicle` (8) holds vehicles; the cameras' masks see only these, and only their zone's class.
`SplObstacle` (9) holds the bins, which the sonar hears and the cameras do not.
````

- [ ] **Step 6: Check the docs**

Run: `CHECK --only backend-tests`
Expected: pass, 588 passed, 82 skipped (`test_doc_facts.py` still holds; it does not read doc `05`).

Read each changed doc once from top to bottom: every name it uses (files, classes, ports, topics)
exists in this branch.

- [ ] **Step 7: Commit**

```bash
git -C D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3 add docs/05-simulation.md docs/06-iot-platform-claude-code-guide.md docs/superpowers/specs/2026-09-08-unity-simulation-design.md sim/unity/README.md sim/unity/SCENE.md
```
```bash
git -C D:/SmartParkingLot/.claude/worktrees/unity-lot-sim-3 commit -m "docs: doc 05, doc 06's Phase 6, the Unity README and SCENE describe the delivered 60-bay simulation" -m "Plan 3 task 10 (spec 2026-10-05 section 10). Doc 05's architecture, milestones (S1-S4 delivered) and revision history; the Blender list marked unused; dated notes in the 2026-09-08 spec for what was superseded and what carried over." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

Then run every gate once on the finished branch:

Run: `CHECK`
Expected: every gate `pass` (`db` needs Docker Desktop running; `unity` the editor not holding the
project): `backend-tests` 588 passed, `unity` 92 passed.

---

## After the merge

The controller's, once Task 10 is reviewed and the branch merged; not part of any task.

The merge itself follows superpowers:finishing-a-development-branch, with the user's choice. Then:

**1. The live broker's ACL (needs the user's OK).** The live broker reads `platform/mosquitto/acl` at
start, so the guard's read rule reaches it only on a restart, and a restarted broker must be followed
by a mock restart (the mock then also picks up its guard from the mounted `platform/sim`):

```bash
docker compose -f D:/SmartParkingLot/platform/docker-compose.yml restart mosquitto
```
```bash
docker compose -f D:/SmartParkingLot/platform/docker-compose.yml restart mock
```
The mock's log then shows `no other simulator is publishing; starting`. No other live service changes:
the backend's behaviour, the contract, the database and the frontend are untouched by this plan.

**2. The live soak (spec §9.3), only with the user's OK.** The user runs the steps that need a password
or the editor; the controller runs the rest and reads the logs.
1. The user saves and pushes the calibration from the main checkout (password from
   `SPL_OPERATOR_PASSWORD` or the prompt):
   `python sim/unity/tools/push_calibration.py --save D:/SmartParkingLot/sim/unity/Logs/live-calibration-backup.json`
2. Stop the live mock: `docker compose -f D:/SmartParkingLot/platform/docker-compose.yml stop mock`
3. The user writes `D:/SmartParkingLot/sim/unity/UserSettings/SplLocal.json` with the live broker and
   API addresses, the simulator's password and the `SIM_CONTROL_TOKEN`, and **no operator login**, so
   no ground truth lands in the live database (the acceptance run has already checked ground truth).
4. The user opens `D:/SmartParkingLot/sim/unity` in Unity, opens `Lot.unity` and presses Play.
5. Start the mock again: `docker compose -f D:/SmartParkingLot/platform/docker-compose.yml start mock`.
   Its log must show `another simulator is publishing live as …` and nothing else of note.
6. For 30 minutes, the user looks at `/admin` (both sources, the lot plan, the calibration view) and
   `/board`.
7. The user presses Stop. Within about 30 s the mock's log shows
   `no other simulator is publishing any more; starting`, and its traffic resumes on the board.
8. The user restores the calibration:
   `python sim/unity/tools/push_calibration.py --restore D:/SmartParkingLot/sim/unity/Logs/live-calibration-backup.json`

**3. Records.** A follow-ups doc `docs/superpowers/plans/2026-10-05-unity-lot-simulation-3-followups.md`
(rulings, parked findings, what the soak showed, S5 and S6), and a memory entry for plan 3 (merged
commit, live state, the guard's restart rule).
