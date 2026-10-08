# The Unity simulation of the 60-bay lot

A Unity 6 simulation drives the real platform through the real broker, in place of the Python mock
while it runs: vehicles physically occupy bays, and 60 virtual sonars and 7 virtual cameras work out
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
  "sim_control_token": "<platform/.env's SIM_CONTROL_TOKEN>",
  "operator_username": "<throwaway stack only: an operator or admin account, for ground truth>",
  "operator_password": "<throwaway stack only: its password>"
}
```

`operator_username` and `operator_password` are for a throwaway stack only: the backend stores ground
truth as a real operator's assertion (not simulated), so against the live stack it would land in the
live comparison data. Leave them out there.

Environment variables win over the file: `SPL_MQTT_HOST`, `SPL_MQTT_PORT`, `SPL_API_URL`,
`SPL_MQTT_PASSWORD`, `SPL_SIM_CONTROL_TOKEN`, `SPL_OPERATOR_USERNAME`, `SPL_OPERATOR_PASSWORD`, and
`SPL_PROFILE` (`acceptance` picks the acceptance profile; `"profile"` in the file does the same). Unity
logs its settings with every secret masked. Without an operator login it runs without ground truth
and says so once, which is right for the live stack.

Every other tunable is on the `SimRunner` object of `Assets/SmartParkingSim/Scenes/Lot.unity`
(`SimConfig`), each with the rule it implements.

## A run against the live stack

Leave `operator_username` and `operator_password` out of `SplLocal.json` for the live stack: the
backend stores ground truth as a real operator's assertion (not simulated), so a soak would put
hundreds of permanent rows in the live comparison data. Ground truth is for the throwaway stack,
where the acceptance run posts it. Unity then warns once that it has no ground truth, as it should.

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
checks; `--manual` asks you to press Play and Stop in the editor instead. Reports land in
`sim/unity/Logs/` (git-ignored).

`accept_stack.py up` builds the mock's image as well as starting the broker, database, cache and
backend, writes `platform/.env` from `.env.example` with fresh secrets, and refuses to touch a
`platform/.env` it did not write, so run it from a checkout that has none. `down` removes the
project's containers and volumes and the files `up` wrote, and leaves the built images.

## The other tools

| Tool | What it does |
|---|---|
| `verify_simbridge.py` | Subscribes as the backend account and validates every live payload a simulated node publishes against `sp_schemas`. Takes `--host`, `--port`, `--username` (default `backend`), `--seconds` and `--stop-file`; the password comes only from the `MQTT_PASSWORD` environment variable, never an argument. |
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
