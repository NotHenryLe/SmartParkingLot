# Plan 3 follow-ups: the Unity simulation of the 60-bay lot

This file lists what plan 3 deliberately left undone, and the rulings execution made on its own. The
plan is `docs/superpowers/plans/2026-10-05-unity-lot-simulation-3.md`, and its spec is
`docs/superpowers/specs/2026-10-05-unity-lot-simulation-3-design.md`. The spec's §14 records the
planning clarifications: one 2.5 × 5.0 m car bay for light vehicles only, and no truck.

The items come from the ten task reviews, the final whole-branch review, and its fix wave. The
execution ledger that recorded them lived in a git-ignored workspace; this file is where they
survive.

**Acceptance.** All eight `check.py` gates pass on the branch head `1769fc2`, which `main`
fast-forwarded to on 2026-10-08: `lint`, `schemas-tests` 109, `backend-tests` 590 passed and 82
skipped, `contract`, `frontend` (36 node tests), `build`, `db` 82, and `unity` 93 EditMode tests.
The acceptance run (`sim/unity/tools/accept_run.py`: spec §9.2's ten checks, measured on the
database and the API of a throwaway `spl-unity` stack) passed 10 of 10 three times. The last run
came after the Task 9 fixes made checks 1 and 2 stricter, on a fresh stack: worst one-second window
918 fps, 14 nodes connected, 6 375 messages. No run changed the live stack.

## 1. After the merge

- **The live broker's ACL: done on 2026-10-09.** The broker restarted at 10:04Z with the
  simulator's read rule, `topic read spl/v1/node/+/health`, and the mock after it: its log showed
  `no other simulator is publishing; starting` after its 8 s probe, and `retired the previous run's
  sessions: 50 closed`. The ACL is a bind mount, and the mock runs the mounted `platform/sim` on its
  image's own `sp_schemas`, so neither needed a rebuild.
- **The live soak: done on 2026-10-09, 11:36Z–12:10Z** (spec §9.3). The user saved and pushed the
  calibration, wrote `SplLocal.json` with no operator login, and pressed Play; all 14 nodes
  reported `fw_version` `unity-sim-3`. The mock, started while Unity ran, logged `another simulator
  is publishing live as sonar-m2 (the Unity simulation?); waiting` and kept waiting for the whole
  run. The backend logged no error. Every Unity node's heartbeat was at most about 5 s old. Sessions
  opened, closed and linked to bays. The backend container fetched Unity's frames through
  `host.docker.internal:8099` (a 51 KB JPEG for zone 1). About 20 s after Stop, the mock logged
  `no other simulator is publishing any more; starting` and retired Unity's sessions (33 closed,
  1 abandoned). `--restore` put back all 7 camera URLs and 60 polygons, which matched the backup
  exactly, and no zone still pointed at port 8099. The user watched for the whole run and saw
  Unity, `/board` and `/admin` stay in step: Zones and the calibration view showed the scene's
  vehicles, colours and counts correctly in fingers M1–M5 and rows C1–C2. The Sessions page and the
  review queue were not checked against the scene; do that in the next soak.
- **What the soak taught** (each cost time on 2026-10-09):
  - **Never open the project as administrator.** The first open ran elevated, so `Library/`,
    `UserSettings/`, `.vscode/` and the generated `.csproj`/`.slnx` were owned by
    `BUILTIN\Administrators`. D:'s inherited ACL gives Users write but not delete, so the next,
    normal open could not replace its own files. The errors were bee_backend's "Unable to rename
    state file", "Failed to move temp file" and "error 3", and the failed build showed up as a
    compile-error/Safe Mode prompt; the C# was fine. The fix was to delete those items from an
    elevated shell (`rmdir` with a `\\?\` path) and reopen without elevation. Add this to
    `sim/unity/README.md`'s troubleshooting table.
  - `check.py`'s `unity` gate runs on the checkout's own project, so it cannot run while the
    editor has that project open. Run the gates from a worktree, or close the editor.
  - Unity writes `ProjectSettings/*.asset` with LF, and with `core.autocrlf=true` the main
    checkout then lists four of them as modified with an empty diff. A
    `sim/unity/**/*.asset text eol=lf` rule in `.gitattributes` would stop that.
  - After the broker's restart, its log showed no `New client connected` lines, so it cannot show
    which clients are connected; check `nodes.fw_version` and `last_seen` in the database instead.
    `docker logs --since` printed nothing on this host; `--tail` works.
- **Compose and the mock's profile.** The mock is in the `sim` profile, but Compose acts on a
  service named on the command line: a `--dry-run` of `stop mock` and of `restart mock` against
  `D:/SmartParkingLot/platform/docker-compose.yml`, without `--profile sim`, both act on
  `smartparkinglot-mock-1` (checked 2026-10-08). The commands in the plan and in
  `sim/unity/README.md` work as written.
- **For the next live soak** (spec §9.3; the plan's After the merge, step 2), three corrections to
  the plan's steps, all applied on 2026-10-09:
  - `push_calibration.py` needs the platform venv, not the system Python:
    `D:/SmartParkingLot/platform/.venv/Scripts/python.exe sim/unity/tools/push_calibration.py …`.
  - `--save D:/SmartParkingLot/sim/unity/Logs/…` fails while `sim/unity/Logs` does not exist, and the
    main checkout had none on 2026-10-08 (Unity creates it when it opens the project, which is
    step 4). Create the folder before step 1.
  - Do not press Play again while the mock is waiting (§3, the guard). After the mock resumes, its
    log should also show `retired the previous run's sessions`.
  The 918 fps was measured in batch mode, with vSync off and no Game or Scene view, so check 10
  does not bound the interactive editor; glance at the runner's periodic fps line during the soak.
- **The backend image.** `platform/backend/Dockerfile` and `pyproject.toml` now pin
  `sqlalchemy>=2.0.36,<2.1`. A fresh build without the pin resolves SQLAlchemy 2.1.4, which no
  longer installs greenlet, and the backend crash-loops on start. The live image (built 2026-10-04,
  SQLAlchemy 2.0.54) is unaffected, and its next rebuild stays on 2.0.x. Moving to 2.1 needs
  greenlet (or `sqlalchemy[asyncio]`) and its own change.
- **Leftover images.** The acceptance stack's `down` removes its containers, volumes, `.env` and
  state file, but not its images: `spl-unity-backend` and `spl-unity-mock`, about 410 MB each, stay
  in Docker's store. Remove them with `docker image rm` if the space matters.

## 2. Rulings made during execution

Each ruling settled a plan defect, or a question the plan left open, against the spec. Each says
what it costs if it was wrong.

1. `platform/README.md`'s gate list (seven gates, no `unity` row) was updated in Task 10's docs
   work, not in Task 1. Cost: one stale paragraph between the two tasks.
2. `sim/unity/.gitignore` ignores `/.vscode/`, which Unity writes on import. Cost: nothing.
3. `ProjectSettings/EditorSettings.asset` sets `m_EnterPlayModeOptionsEnabled: 0` (the template
   disabled domain and scene reload), so SimRunner's statics start fresh on every Play. Cost: a few
   seconds slower Play entry.
4. `.github/workflows/contract.yml`'s header no longer says every `check.py` gate is mirrored; the
   `unity` gate is exempt. Cost: one comment line.
5. `SimRunner.Awake` refuses to start on a malformed `SplLocal.json`, naming the file but never
   echoing its text. Cost: a clearer error, nothing else.
6. `LotBuilder.Build` ends with `Physics.SyncTransforms()`, so a lot built in the editor or a test
   is in physics at once. Cost: one cheap call per build.
7. `VehicleFactory.RemoveCollider` strips a fresh primitive's collider with `DestroyImmediate`, so
   only the ground echoes in Play mode too (`Destroy` defers to the end of the frame). Cost: an
   editor warning at worst.
8. The plan's sonar neighbour test put the neighbour on x; it moved to z, where motorbike bays
   neighbour, with a positive control that the outer ring must hear. Cost: test-only; EditMode
   became 93.
9. `push_calibration.py --save` refuses an existing file before any request, and is exclusive with
   `--compare` and `--restore`. The backup is the only copy of the live calibration. Cost: a user
   picks another file name.
10. `SimRunner.Start`'s cancellation catch is filtered on its own token, so any other cancellation
    is logged as a failure; `WaitForLotAsync` retries a request that timed out. Cost: one more log
    line and a retry.
11. Task 9's five findings, all fixed: the SQLAlchemy pin went into `pyproject.toml` too; a
    simulated node's message on a topic with no route fails check 1; check 2 needs all of the
    node's bays UNKNOWN; a held exit counts as released only after a successful release; the
    orchestrator guards the mock calls and cleans up in `try/finally`. A third full acceptance run
    proved the stricter checks. Cost: about 40 minutes.
12. The final fix wave: `sim/unity/README.md`'s live run omits the operator login and says why,
    SimRunner's no-login warning names the throwaway stack, the backup goes to
    `sim/unity/Logs/calibration-backup.json`, `platform/README.md` names the `unity` gate's
    git-ignored folders, and `generate_lot_data.py --check` also fails when `Lot.unity`'s six
    serialised mix values drift from `journeys.py`. Cost: a stricter check and clearer docs.

## 3. Behaviour to fix

None of these failed an acceptance check.

- **One throwing subsystem silences every node.** `SimRunner.Update` has no guard per subsystem. A
  camera that throws is picked again every frame, because `ZoneCameras` advances `_due` only after
  a successful capture, so heartbeats, dropouts and ground truth stop for the rest of the run, and
  all 14 nodes go stale. Wrap each subsystem in its own try/catch with a throttled log, and advance
  `_due` before `Capture`.
- **The guard runs only at start-up** (`Guard.cs`, `sim_guard.py`). If Play is pressed again soon
  after Stop, a waiting mock can resume inside Unity's 10–20 s start-up, and both run. Pausing the
  editor stops heartbeats, so a probing mock starts. Keep listening while running; `fw_version`
  (`unity-sim-3`) tells Unity from the mock.
- **Both guards fail open** when the broker grants nothing for the `node/+/health` subscription;
  neither checks the SUBACK. Failing open never wedges the live mock. Log a warning when the SUBACK
  grants nothing.
- **A CLOSE during the arm's rise strands a vehicle.** A CLOSE in the arm's ~0.78 s rise leaves the
  head vehicle passing for good, and its class queues behind it with cards and bays held, until
  another OPEN. `journeys.py` has a 2 s `PASS_S`; Traffic has no passing timeout. Only an
  operator's manual close sends CLOSE (the backend's auto-close default is 15 s).
- **Start and stop races in Unity.** A Stop during a slow lot-plan GET or login lets the run go on
  after `OnDisable` and connect a bridge that nobody disposes, until the next domain reload. A
  login timeout logs a raw `TaskCanceledException`. `Guard.IsOnline` throws on an empty retained
  payload (only a manual `mosquitto_pub -r -n` makes one; the mock's twin treats it as garbage). A
  failed ground-truth post is never retried, and the `CancellationTokenSource`s are not disposed.
- **The mock's side of the guard.** The probe is not raced against stop, so a stop during its 8 s
  listen is noticed only after it (still inside Docker's 10 s grace), and
  `wait_while_another_simulator_runs` can return true after stop was set.
- **`SnapshotServer`** serves one connection at a time with no `SendTimeout`, so a reader that stalls
  mid-JPEG blocks it for good; accept failures can spin; any method is served as GET. It listens
  on all interfaces (Docker Desktop needs that), so scope the firewall rule to private networks.
- **`LotBuilder` mixes local and world placement.** The lot's root is parented locally, while
  cameras and sonars are placed in world space and vehicles are not parented. Moving the SimRunner
  object off the origin puts the floor out of step with the sonars. Place everything in world
  space, or refuse a non-identity transform.

## 4. For the next acceptance run

- **Vary the seed.** `randomSeed` is fixed at 20261005, so every run draws the same dropouts. All
  three were zone nodes, and check 2's sonar branch has never run (SonarNode's republish after a
  dropout is unit-tested). The `finally` path under a real failure is also unexercised.
- **The checks.** Check 3 counts any `rejected_full`, not only cars, and any release log line, not
  one tied to the held session. Check 8's `tp + fp + tn + fn == n` is a tautology; it should check
  that `n` is at most the truth count, that the result is not degenerate, and the `include_sim =
  false` difference. The ts tolerance is 59 ms against the spec's 60. The wire check records one
  timestamp per message. `WorstFps` skips the first 30 s.
- **The tooling.** A permanent release failure is retried every sample (a 200 without `published`
  re-POSTs an open each time). The `finally`'s steps are not guarded one by one, so a kill or
  `SplLocal.json` removal error skips the mock stop. The unroutable rule misses wrong prefixes,
  dropped segments and mistyped topics that end in an exempt leaf. On Windows `kill()` ends only
  Unity's parent process. `down()` ignores a compose failure and deletes the state anyway. `--manual`
  is unexercised (it uses a byte offset as a character index, and `SplLocal.json` can linger). No
  negative control covers the verifier or `score()`. `accept_run.py` mixes orchestration, SQL and
  scorers in 448 lines.

## 5. For later plans

- **S5**, Unity Perception: domain randomisation (sun angle, weather, vehicle models, colours,
  textures) and a labelled dataset export with exact masks (doc `05` §3, J2).
- **S6**, the scale test: 200 bays, 20 cameras, platform throughput and dashboard responsiveness
  (FR-10.5).
- Doc `05`'s stop-loss applies: both earn their time only once the comparison study has real
  footage to measure against.

## 6. Smaller deferred items

Each is small, and none changes what the simulation reports. Grouped by area.

**Traffic and vehicles**
- The car and motorbike exit approaches share x = 45 for 20 m as separate lanes, so the two
  classes drive through each other; a long motorbike hold stacks later bikes on one point.
- Traffic frees a bay when the dwell ends, before the vehicle has backed out, so a bin can be placed
  under a reversing vehicle.
- A turned-away vehicle drives back through its queue. No scene test covers a turn-away, hold
  removal, the no-bay loop, spawn backpressure or the 300 ms presence. Per-frame allocations
  (speeds per vehicle, `ToList` in `Tick` and `Update`, LINQ in `Paths.Gate`).
  `TrafficDirector.Clear` and `Obstacles.Clear` are teardown-only without saying so.
- `VehicleTests`' saddle and handlebar bounds pass only because adding the Rigidbody re-attaches the
  shapes. `CentralRoadZ` is recomputed on every access. Feature-kind lookups are unguarded.
  `Shader.Find` falls back with no clear error, and `ParseHex` silently gives grey. The car test
  checks only the pickup's height and length, and `Every_car_type` passes vacuously on a renamed
  mix key. `BuildPreview` neither dirties the scene nor registers undo.

**Sonar**
- A sweep with no valid echo holds the state, yet a keep-alive publishes `distance_mm` 4000 beside
  it, and a sensor that never hears an echo never goes UNKNOWN (`ForceUnknown` is unused). Check
  doc `04` §4.5 and doc `06` rule 3. A sweep with no echo needs about 0.02⁵ per sensor.
- Untested: fault injection (noise, a dropout's null, scatter, publish every sweep, `event_id`,
  `ts.Kind`), the median of an even count, one or two samples, an all-rejected sweep, a node going
  down mid-sweep.
- 0.06 s widened to double gives a 2.99999993 s sweep (about 2 ms a day). `SonarSweep` divides by
  zero with no mounts. The sensor index assumes contiguous 0-based mounts. A stall is caught up
  without bound. `VirtualSonar`'s comment says "off-axis" where the code tests surface incidence.
  The cone's six segments make a hexagon, not doc `04`'s circle. `Due` and `Median` allocate on
  every tick.

**Cameras and calibration**
- `RenderMask`'s restore loop is not guarded per vehicle, and `Update` before `Start` throws.
- `SlotIndexMap` gives a pixel two bays overlap to the first. Frame health lives in `ZoneCameras`,
  though spec §5.2 puts it on `ZoneNode`. A covered lens sends one UNKNOWN, then silence (no
  keep-alive for UNKNOWN). A malformed point or a duplicate `slot_id` throws in `Apply`, and
  `Apply` logs once per config message.
- Untested: `ZoneNode` going down and up, `Reload`, `tFree` and the tick from config, a config
  without polygons, the uncalibrated warning; the tool's save and restore round trip. The polygon
  test compares the tool with the function it calls.
- `CameraCapture.ReadBack` does not check a reused destination's size or format against the source.
- `push_calibration.py`: `restore()` reports the saved count, not what it wrote, and stops with a
  404 at a missing zone (it is idempotent, so a rerun finishes the job). `--save` does not create
  `sim/unity/Logs` (§1). The docstring still shows the bare backup name and bare `python`.

**Core and the bridge**
- `LocalSettings`: a set-but-empty `SPL_*` variable overrides the file with an empty string, and a
  non-numeric `SPL_MQTT_PORT` silently falls back to the file's port. `LocalSettings.Load` is
  untested.
- `RecordingBridge.Message` drops the QoS, and `Deliver` iterates the handlers while a handler could
  subscribe. `SimServices`' statics are mutable, and `Now` cannot be faked.
- `SlotFilter`: 2.4f − 0.5f is 1.9000001f, so exactly 1.90 m reads occupied; margins and `n <= m`
  are not validated. `SlotFilterTests.cs:82`'s message says "larger free margin" where a smaller one
  opens the hold band; `SlotFilter.cs:17`'s comment tells `HoldCandidate` from null, though both are
  null.
- Test depth: 3 of 9 `MqttTopics` builders asserted, 2 of 6 mix defaults, only the MQTT password in
  the masking test, `Uuid7` ordering untested; an unused `using` in `CoreTests.cs`.

**The generator and the backend scripts**
- `generate_lot_data.py --check`'s help still says "if the file would change", and its drift hint
  "open it in Unity" should say to edit the six values in the SimRunner's Inspector. Its failure
  path (diff, exit 1) has no test of its own.
- `test_sensor_geometry` pins the worst car elevation at 25.0° without asserting doc `04`'s ≥ 20°
  rule.
- `seed.py`'s historical `VEHICLE_TYPES` still seeds trucks (0.04) and pickups at 0.06. The
  simulation has no truck; the seed is outside it.
- `sim/unity/tools` is outside the `lint` gate's paths.

**`check.py`'s `unity` gate**
- `find_unity_editor` is silent when `UNITY_EDITOR` points at a missing file; an unset `APPDATA`
  gives a relative path; a timeout kills only the top-level Unity process; the gate's FAIL paths
  were not exercised.

**The Unity project's settings**
- `Assets/Settings/{PC,Mobile}_RPAsset.asset` reference the template's missing
  `SampleSceneProfile`; `ProjectSettings.asset`'s `templateDefaultScene` names a missing scene.
- `ProjectSettings.asset` carries the template's Unity Cloud project id and name, and an
  `organizationId` that is the user's account handle (identifiers, not secrets). Blank them before
  any public remote.
- `Packages/manifest.json` keeps the template's IDE packages (Rider, Visual Studio), against spec
  §2's "nothing else from the template". Harmless.

**Docs**
- `sim/unity/README.md`: a live run with `SPL_OPERATOR_USERNAME` and `SPL_OPERATOR_PASSWORD` in
  Unity's environment still posts ground truth; the README warns only about `SplLocal.json`. Add a
  clause.
- `sim/unity/README.md`: `push_calibration.py`'s account (`--username` or `SPL_OPERATOR_USERNAME`,
  default `admin`, not `SplLocal.json`), `--api` and `--camera-base` are unexplained; "the tools
  import scripts" overstates it (`generate_csharp_dtos.py` is stdlib only); the acceptance section
  leaves out its ~35 minutes, the closed-editor rule and `UNITY_EDITOR`; one long line.
- `platform/README.md`: the contract row does not mention the scene check; the workflow sentence
  at about line 155 reads as a contradiction without "otherwise"; no `UNITY_EDITOR` override is
  mentioned.
- Doc `05`: line 9 (Blender as the asset pipeline), §3.3 (stop after S3) and §2's J4 (camera →
  inference service) contradict the rewritten parts. §4's "sixty sonars fire strictly one after
  another … 3.0 s" means per node of ten.

## 7. Accepted as is

- `Guard.cs` and `sim_guard.py` are deliberate twins, in C# and Python, with mirrored tests;
  Traffic ports `journeys.py` by design.
- Materials are built in code, not saved as assets, and the lot and vehicles are procedural
  primitives, so doc `05`'s Blender list is not used.
- The mock's guard fails open: the safe direction for the live mock, which it can never wedge.
