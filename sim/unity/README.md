# The Unity simulation of the 60-bay lot

A Unity 6 simulation drives the real platform through the real broker, in place of the Python mock
while it runs: vehicles physically occupy bays, and 60 virtual ceiling boxes and 7 virtual cameras work out
whether they can tell. Design: `docs/superpowers/specs/2026-10-05-unity-lot-simulation-3-design.md`;
overview: doc `05` §4; the scene's numbers: `SCENE.md`.

## What you need

- Unity 6000.6.0f1 (the version in `ProjectSettings/ProjectVersion.txt`) from Unity Hub, with a
  licence activated. Open the project from Unity Hub at `sim/unity`; the first import takes minutes.
- The platform running: the live stack (`platform/docker-compose.yml`) or the throwaway one below.
- The platform's host Python venv, `platform/.venv`, for the tools: run them as
  `platform/.venv/Scripts/python.exe sim/unity/tools/<tool>.py` from the repository root, because
  they import the platform's `scripts` package.

## Settings and secrets

Nothing secret is committed. Create `sim/unity/UserSettings/SplLocal.json` (`UserSettings/` is
git-ignored):

```json
{
  "mqtt_host": "localhost",
  "mqtt_port": 1883,
  "api_url": "http://localhost:8000",
  "mqtt_password": "<platform/.env's MQTT_PASSWORD_SIMULATOR>",
  "sim_control_token": "<platform/.env's SIM_CONTROL_TOKEN>"
}
```

The simulator never logs in as a user. `sim_control_token` is what retires the previous run's
sessions, releases a held exit and posts ground truth: the backend stores that ground truth with
`sim=true`, like every simulated sensor event, so it stays out of the comparison study unless
`include_sim=true` asks for it. Without the token Unity runs without ground truth and says so once.
An `operator_username` or `operator_password` left in an older `SplLocal.json` is ignored.

Environment variables win over the file: `SPL_MQTT_HOST`, `SPL_MQTT_PORT`, `SPL_API_URL`,
`SPL_MQTT_PASSWORD`, `SPL_SIM_CONTROL_TOKEN`, and `SPL_PROFILE` (`acceptance` picks the acceptance
profile; `"profile"` in the file does the same). Unity logs its settings with every secret masked.

What hangs over the bays is a setting too:

| Variable | In the file | Meaning |
|---|---|---|
| `SPL_SONAR` | `sonar` | `boxes` (the default): sixty single boxes that fall silent one by one. `nodes`: six nodes of ten sensors, as in the runs before 2026-12-28 |
| `SPL_BOX_SILENT_SHARE` | `box_silent_share` | The share of the time in which each box is silent, from 0 to below 1. The default, 1/70, is an assumption |

Every other tunable is on the `SimRunner` object of `Assets/SmartParkingSim/Scenes/Lot.unity`
(`SimConfig`), each with the rule it implements.

## A run against the live stack

A soak posts ground truth to the live stack as well, hundreds of rows an hour, all `sim=true`: the
comparison page and the default evaluation queries leave them out, as they leave out the simulated
sensors.

1. Stop the mock, which publishes as the same nodes:
   `docker compose -f D:/SmartParkingLot/platform/docker-compose.yml stop mock`
2. Push the calibration, saving what it replaces (the password from `SPL_OPERATOR_PASSWORD`, or a
   prompt): `platform/.venv/Scripts/python.exe sim/unity/tools/push_calibration.py --save sim/unity/Logs/calibration-backup.json`
   (`--save` refuses a file that already exists, since it may hold the only copy of what the first
   push replaced; `sim/unity/Logs/` is git-ignored, so the backup stays out of the repository).
3. Open `Assets/SmartParkingSim/Scenes/Lot.unity` and press Play. The console shows the guard, the
   reset, the seed check, 14 nodes connecting, then `[sim] running`.
4. Watch `/admin` (both sources, the lot plan, the calibration view) and `/board`.
5. Press Stop: every node reports offline at once.
6. Put things back:
   `platform/.venv/Scripts/python.exe sim/unity/tools/push_calibration.py --restore sim/unity/Logs/calibration-backup.json`,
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

`platform/.venv/Scripts/python.exe platform/check.py --only unity` runs the EditMode tests in batch mode; the editor must not have
the project open. Where Unity is not installed the gate reports `skipped`.

`--only contract` checks `LotData.generated.cs` and the DTOs against the platform. After changing the
lot, the nodes, the fleet, the mix or the contract, regenerate them:

```bash
platform/.venv/Scripts/python.exe sim/unity/tools/generate_lot_data.py
```
```bash
platform/.venv/Scripts/python.exe sim/unity/tools/generate_csharp_dtos.py
```

## The acceptance run

On a throwaway compose project, `spl-unity`, that never touches the live stack:

```bash
platform/.venv/Scripts/python.exe sim/unity/tools/accept_stack.py up
```
```bash
platform/.venv/Scripts/python.exe sim/unity/tools/accept_run.py
```
```bash
platform/.venv/Scripts/python.exe sim/unity/tools/accept_stack.py down
```

`accept_run.py` runs Unity for 20 minutes in batch mode with graphics and scores spec §9.2's ten
checks. `--sonar nodes` runs the earlier ten-sensor model, `--box-silent-share 0.005` makes the boxes
fall silent less often. `--manual` asks you to press Play and Stop in the editor instead. Reports land in
`sim/unity/Logs/` (git-ignored). Check 8 scores each source against Unity's ground truth with
`settle_s=10`, because that truth is stamped at the instant a bay changes (doc `05` §4): it needs
every ground-truth row in the run to be simulated and each source to reach 90 % accuracy.

`accept_stack.py up` builds the mock's image as well as starting the broker, database, cache and
backend, writes `platform/.env` from `.env.example` with fresh secrets, and refuses to touch a
`platform/.env` it did not write, so run it from a checkout that has none. `down` removes the
project's containers and volumes and the files `up` wrote, and leaves the built images.

## The other tools

| Tool | What it does |
|---|---|
| `verify_simbridge.py` | Subscribes as the backend account and validates every live payload a simulated node publishes against `sp_schemas`, and that neighbouring boxes keep their turns. Takes `--host`, `--port`, `--username` (default `backend`), `--seconds`, `--stop-file` and `--sonar`; the password comes only from the `MQTT_PASSWORD` environment variable, never an argument. |
| `push_calibration.py` | Projects every bay through its zone's camera, writes the polygons, and points each zone's `camera_url` at Unity's frame server. `--save FILE`, `--compare` and `--restore FILE` are alternatives; `--save` pushes after saving, `--compare` prints and writes nothing. The password comes from `SPL_OPERATOR_PASSWORD` or a prompt. |
| `generate_lot_data.py`, `generate_csharp_dtos.py` | Write `LotData.generated.cs` and the DTOs; `--check` fails on drift (the `contract` gate). |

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
