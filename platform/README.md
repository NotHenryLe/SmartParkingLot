# Smart Parking Lot — IoT platform

Self-hosted platform for the HCMUT smart parking-lot pilot: MQTT ingestion,
dual-source slot monitoring, entry/exit session lifecycle, a public availability
board, and the camera-versus-ultrasonic comparison study.

Built to `docs/06-iot-platform-claude-code-guide.md`. Requirement IDs referenced
in the code (FR-x, NFR-x, AD-x) come from `docs/02-requirements.md` and
`docs/01-system-overview.md`.

---

## Quick start

On a new computer, start with the repository's front page, [`README.md`](../README.md): what to install, every `.env` value,
the model files that are not in Git, and the usual problems. In short:

```bash
cp .env.example .env      # then replace every CHANGEME
docker compose up -d
```

Then, once the backend is healthy:

```bash
docker compose exec backend python -m scripts.seed --days 30
docker compose --profile sim up -d mock
```

When the mock starts, it first retires the sessions its previous run left open, so a restart
leaves no phantom sessions and its reused guest cards are not refused. The backend and the mock
share `SIM_CONTROL_TOKEN` in `.env` for this (`openssl rand -hex 32`). Without it the mock still
runs, and those sessions wait for the backend's hourly sweep instead.

Running the seed again converges the lot in place:

- **Rewritten.** The seven zones and sixty bays that `backend/scripts/lot_geometry.py` declares are
  rewritten from that file. A dashboard edit to one of their seeded fields reverts: a zone's
  name, node, class or label, or a bay's class, plan polygon, sonar wiring or primary source.
  Camera calibration polygons are kept. The gates' plan positions and the plan's plazas, roads
  and aisles are rewritten too.
- **Retired.** Only the ten slots the pre-plan-1 seed created, A1–A5 and B1–B5, and they are
  deactivated rather than deleted. A slot added in the dashboard (NFR-10) survives.
- **`--reset`** deletes the lot, its history, sessions and cards first.

| Surface | URL | Auth |
|---|---|---|
| Public board | http://localhost:3000/board | none (FR-9.1) |
| Admin dashboard | http://localhost:3000/admin | JWT |
| API docs | http://localhost:8000/docs | none to read |
| Health | http://localhost:8000/health | none |

Sign in with `ADMIN_USERNAME` / `ADMIN_PASSWORD` from `.env`. The seed script
also creates a `viewer` account (`viewer` / `viewer-demo-2026`) so the FR-8.10
role check can be exercised without creating one by hand.

---

## What runs

| Service | Role |
|---|---|
| `mosquitto` | MQTT 3.1.1/5 broker. `allow_anonymous false`, one credential per device, explicit per-topic ACL. |
| `db` | PostgreSQL 16 + TimescaleDB. Relational tables and four hypertables in one database, so the comparison study is a SQL join rather than an ETL job. |
| `redis` | Idempotency guard (`SETNX` on `event_id`), the live availability snapshot, and pub/sub fan-out to WebSocket clients. |
| `backend` | FastAPI. Ingestor, session engine, availability aggregator, linker, fee, health. Runs migrations on start. |
| `recognizer` | Reads photos: uploads, and the photos a gate's camera sends. Optional; see [Recognizer](#recognizer). |
| `frontend` | Next.js. `/admin/*` authenticated, `/board` public. |
| `mock` | Fake nodes (profile `sim`). Not started by default. |

---

## The contract

A payload shape is defined **exactly once**, in `shared/sp_schemas`, as a
Pydantic v2 model, and propagates outward:

```
shared/sp_schemas
  ├─▶ backend       imported for MQTT parsing AND as FastAPI response models
  ├─▶ edge nodes    pip install -e ../platform/shared/sp_schemas
  ├─▶ frontend      /openapi.json → openapi-typescript → src/types/api.d.ts
  └─▶ firmware/Unity  python -m sp_schemas.export_jsonschema → shared/schemas/*.json
```

`.github/workflows/contract.yml` regenerates both the JSON Schemas and
`api.d.ts` and fails the build on any drift. Without that gate the contract is
a suggestion.

Regenerate locally:

```bash
python -m sp_schemas.export_jsonschema shared/schemas
cd frontend && npx openapi-typescript http://localhost:8000/openapi.json -o src/types/api.d.ts
```

---

## The one design decision to understand

**AD-3: both sensing sources write to `slot_events`, and neither overwrites the
other.** Only `slot_state` collapses them into one displayed value, and only
according to `slots.primary_source`.

That is what makes lecturer requirement #5 — comparing the camera solution
against the ultrasonic one — a set of SQL queries over data that was already
being collected, instead of a separate experiment. `app/services/slot_state.py`
is where it is enforced; if you find yourself writing an `UPSERT` that lets one
source replace another's row in `slot_events`, stop.

Ground truth lands in the same table with `source='ground_truth'`, so scoring a
sensor against reality is a self-join. An operator's comes from
`POST /api/v1/evaluation/ground_truth` and is never simulated; a simulator's comes
from `POST /api/internal/sim/ground_truth` with `SIM_CONTROL_TOKEN` and always is.
The simulator stamps its truth at the instant a bay changes, so score it with
`include_sim=true&settle_s=10` (doc `05` §4).

---

## Tests

One command runs every check the project has (plan 2c-1). From `platform/`:

```bash
.venv/Scripts/python.exe check.py        # .venv/bin/python on Linux and macOS
```

It runs eleven gates in order, each in its own subprocess, and ends with a table of their results.
Every gate runs even after one fails, and the exit code is 0 only when every gate that ran passed.
Nothing is written into the working tree except `next build`'s git-ignored output and the Unity
editor's git-ignored `sim/unity/Library`, `Temp`, `Logs` and `UserSettings`.

| Gate | What it runs |
|---|---|
| `lint` | `ruff check` on `backend/`, `shared/sp_schemas/`, `sim/`, `recognizer/`, `../edge/` and the training workspace `../ml/`, each under its own config |
| `schemas-tests` | the contract package's tests |
| `backend-tests` | the backend's tests; the `db` tests skip themselves here |
| `recognizer-tests` | the recognizer package's tests (`recognizer/tests`): plate text, colour, the model manifest, the models' pre- and post-processing and the body-type heads |
| `bridge-tests` | the ceiling boxes' PC bridge (`../edge/ceiling_box/bridge/tests`): its config, the sonar and camera votes, the messages to the platform, the boxes' HTTP reports, their turns and what is kept on disk, and its tools: calibration, the trials with a car, the fake box and the fake lot |
| `contract` | the JSON Schemas and `frontend/src/types/api.d.ts`, regenerated into a temporary folder, and the Unity DTOs, the Unity lot data (`generate_lot_data.py --check`) and the broker ACL, rendered in memory by their own `--check`; each is compared with what is committed |
| `frontend` | `tsc --noEmit`, then the node tests in `frontend/tests/` |
| `build` | `next build` |
| `db` | the `db` tests, against a throwaway TimescaleDB container |
| `unity` | the Unity project's EditMode tests in batch mode (`sim/unity`); `skipped` where the project's Unity editor is not installed. It needs a Unity licence (be signed in to Unity Hub; without one the editor stops with "Access token is unavailable"), and no editor may hold the project open |
| `ml` | the training workspace's tests that need neither the GPU nor trained models (`ml/tests`, in `ml/.venv`); `skipped` without `ml/.venv`, and CI does not run it |

- `--fast` skips `build`, `db` and `unity`; `ml` still runs (when `ml/.venv` exists), and takes a
  few minutes.
- `--only db` runs just the named gates; list several with commas.
- `--keep-db` leaves the `db` gate's container running, and prints how to connect to it and
  remove it.

Before the first run:
- the host venv, with the backend's dev extras:
  `python -m pip install -e shared/sp_schemas -e "backend[dev]" -e "recognizer[dev]" -e "../edge/ceiling_box/bridge[dev]"`
- the frontend's packages: `npm ci` in `frontend/`
- Docker, for the `db` gate only
- `ml/.venv`, for the `ml` gate only: set it up as `ml/README.md` says
- the Unity editor version in `sim/unity/ProjectSettings/ProjectVersion.txt`, for the `unity` gate only

**The `db` marker.** A test that needs PostgreSQL is marked `db`. It runs only when
`SPL_TEST_PG_ADMIN_URL` names a throwaway server, so a plain `pytest` skips it. The `db` gate
starts one in a container named `spl-check-db-…`, bound to `127.0.0.1` on a port Docker picks, and
removes it afterwards; it never touches the compose stack. Each script in
`backend/tests/db_scenarios/` runs under `tests/test_db_scenarios.py` against its own fresh
database, and in-process tests use the `fresh_db` fixture.

`.github/workflows/contract.yml` runs the same checks on GitHub, except `unity`, which needs a
licensed editor, and `ml`, which needs the GPU environment; a gate added to one is added to the other.
It runs on every push to `main` and on every pull request.

The tests that matter, per the build guide: fee calculation (pure function),
plate normalisation and the positional confusion corrector, the two-source
collapse, and the public endpoint's data minimisation. The hysteresis and N-of-M
filter of FR-5.4 belongs to the zone node in `edge/`, not here — the node decides
what it saw, the platform decides which source is shown.

---

## Operational notes

- **UTC in the database, `Asia/Ho_Chi_Minh` in the UI.** The conversion happens
  in `frontend/src/lib/format.ts` and nowhere else.
- **UNKNOWN is a real state.** A slot whose source has gone quiet for more than
  `NODE_OFFLINE_AFTER_S` becomes UNKNOWN and is subtracted from the free count —
  never counted as free. The board greys out rather than presenting a stale
  number as current.
- **A model failure never strands a driver.** With ANPR down, a card tap still opens a
  session with `plate = UNKNOWN` and `needs_review = true` (FR-1.5). At the exit
  the same holds for an outage, no capture or one that was not analysed: the card
  opens the barrier and an `exit_camera_outage` alert is raised. There are two
  exceptions (FR-4.5): while another vehicle is held at that exit and no operator has
  answered for it, a tap without a photo is refused; and a vehicle whose plate is
  already inside, and which nobody has checked, is held also without a photo.
- **A doubtful vehicle does wait at the exit.** The barrier stays closed until an operator
  has answered when the plate cannot be read or differs, when the vehicle is clearly a
  different one, and when another vehicle inside carries the same plate (FR-4.5, FR-4.14).
- **Adding slot 11** is a row in `slots` plus a polygon drawn in the dashboard.
  It is never a code change (NFR-10).
- **Plain MQTT on 1883** is acceptable on an isolated LAN for the pilot and is
  what is configured. Say so in the report rather than implying the link is
  secure; TLS on 8883 is the Phase 7 hardening step.

---

## Recognizer

`recognizer` is an optional service (plan 4c) that reads a photo: vehicles, plates, plate text,
body type and colour. The platform runs without it. Two things need it: the recognition page
(`/admin/recognition`), whose uploads return 503 while it is down, and a gate whose camera sends its
photos, whose photos then count as not analysed (see [A gate's camera](#a-gates-camera)). Nothing
publishes its port.

- **Models.** Six ONNX files in `recognizer/models/`, pinned by `manifest.json`. They are git-ignored,
  rebuilt by `ml/` (see `ml/README.md`) and mounted read-only at `/models`; the service refuses to
  start if a file is missing or its hash differs.
- **`RECOGNIZER_URL`.** The backend's address for it, default `http://recognizer:8000`. Images stay on
  the machine: nothing is sent to a cloud service.
- **Training data.** Labelled recognitions export with
  `docker compose -p smartparkinglot -f <absolute path of the live docker-compose.yml> exec backend python -m scripts.export_recognitions --out /tmp/recognitions`,
  then `docker compose -p smartparkinglot -f <same absolute path> cp backend:/tmp/recognitions <repo>/ml/data/collected` (see the script's docstring).

**Held vehicles and the simulators (plan 4d).**
- A hold ends through `POST /api/v1/sessions/{id}/release` (the panel's **Right vehicle: open**, or
  **Open with a note** after **Wrong vehicle: keep closed**), which opens the barrier, or through a
  force-close, which opens nothing. Opening the barrier by hand lets the vehicle out, but its session
  stays held. The mock and Unity act as the guard: about 60–120 s after a hold they call
  `POST /api/internal/sim/release` with the same `SIM_CONTROL_TOKEN` as `sim/reset`. Without the token
  they release nothing, and each hold times out on the simulator's side after 180 s while the session
  stays held until the 2-hour sweep.
- Send-to-gate answers 409 at a gate a simulator drives, and keeps doing so for 300 s after the mock
  stops, so stop the simulation and wait before sending uploads to a gate.
- **Rollback of migration `0007`.** Newer migrations are undone first: follow
  [Rollback of plan 5](#a-gates-camera) below through its step 5. Its step 1 matters here too, because
  this downgrade refuses while any session is held. Then, with the backend still stopped, run
  `docker compose run --rm --entrypoint alembic backend downgrade 0006`, and only after that build and
  start the older images.

---

## A gate's camera

A gate's camera can send its photo to the platform, which reads it with the recognizer and judges the
card tap on it (plan 5, FR-4.15). The route, its fields and its answers are in
`docs/06-iot-platform-claude-code-guide.md` §6.1. Every gate is off until it is switched on, and a gate
that is off works over MQTT as before.

**Switch a gate on.**

1. **The secret.** Set `GATE_CAPTURE_SECRET` in `.env` (`openssl rand -hex 32`; at least 32 characters)
   and run `docker compose up -d backend`. Every gate's token is made from it, so a new secret means new
   tokens for all of them. Do not remove it while a gate is on: that gate's photos are then refused and
   its MQTT events are dropped, so every capture is lost. Card taps still work: vehicles go in without a
   plate, and leave as in a camera outage. The backend logs a warning about this when it starts.
2. **The clock.** Run NTP on the gate's node. The time of a tap comes from the node, the time of a photo
   from the platform. At an exit a tap finds no photo when the node is more than 30 s slow, at an entry
   when it is more than 60 s fast and the tap does not name its photo's session. Vehicles then go in and
   out as if the camera were dead. An entry also goes wrong when the node is more than about 5 s
   slow: the platform then cannot always tell a late photo of the last vehicle from one of the next, and a
   wrong plate can pass from one vehicle to another. A second or two can matter too: the platform compares
   the two times to tell whose photo it is.
3. **No simulator.** Stop a simulation that drives the gate, then wait 5 minutes. Until then the photo
   route answers 409.
4. **The switch,** for both gates of a lane. With a photo at one side only, the vehicles are not compared.

```bash
docker compose exec backend python -m scripts.gate_camera on gate-car-in --zone 0 0.2 1 1
docker compose exec backend python -m scripts.gate_camera token gate-car-in    # what its camera presents
docker compose exec backend python -m scripts.gate_camera off gate-car-in
```

- `--zone` is the part of the picture where the vehicle stands: left, top, right and bottom, each from 0
  to 1. Set it when the neighbouring lane is in the picture. `on` without `--zone` uses the whole picture
  and removes a zone saved before.
- The token is that gate's password. Keep it on the gate's node only.
- From the moment a gate is on, its MQTT `event` messages are dropped. Its card taps still come over MQTT.
- Vehicles that went in before have no entry photo, so their look is not compared at the exit.

**What the alerts mean.**

| Alert | What happened | What to do |
|---|---|---|
| `entry_camera_outage` | A vehicle went in without a photo, or with one that was not analysed. While the alert is open the next taps do not wait. These vehicles have no plate, so they are held at the exit | Check the camera, its network and the recognizer. Type the plates in the review queue while the vehicles are parked |
| `exit_camera_outage` | The same at an exit. The card opened the barrier, unless the vehicle's plate is already inside. The session is flagged, and the vehicle was not checked | Check as above, and look at the flagged sessions |
| `card_while_held` | A card was tapped without a photo while another vehicle is held at that exit. The tap was refused | Answer for the held vehicle, which the alert names. If the camera is dead, the vehicles behind it wait until then |

- The gate's next analysed photo closes an outage alert by itself. When you acknowledge one while the
  camera is still dead, the next tap waits its 5 s again and raises a new one.
- An entry camera that dies right after a good photo is reported one or two vehicles later.
- A card may be tapped long after the exit photo: the gate's newest photo that belongs to no vehicle counts
  however old it is, so waiting at the arm opens nothing. A photo can also be left over, from a vehicle that
  backed out or that was let out by hand. When the next vehicle's own photo does not come, it is judged on the
  leftover and most likely held, and the alert says how old the photo was. If the exit photo shows another
  vehicle than the one at the arm, check that vehicle yourself, then the camera.
- A `card_while_held` refusal ends when an operator answers at the exit, releases the vehicle or closes its
  session. "Wrong vehicle" marked while it was still parked does not count: undo it and mark it again.
- Opening the barrier by hand (the gate strip, `POST /api/v1/gates/{id}/open`) lets a held vehicle out, but
  its session stays open and held, and taps without a photo stay refused at that gate. Answer for that
  vehicle or close its session afterwards.

**Rollback of plan 5.** Take a backup first, and pick a quiet hour: from step 2 to step 6 the gates get no
answer. Do these in order, before the older images are built:

1. Switch every gate off, and release or force-close every held vehicle. Deal by hand with parked vehicles
   that were marked as the wrong one: the older code does not know that mark.
2. Check once more that no vehicle is held, then stop the backend: `docker compose stop backend`. While it
   runs it can raise the alerts of step 3 again, and after a downgrade it misses columns.
3. Delete the alerts that a backend from before plan 5c cannot load, also when no migration is undone. With
   one left, its alert list fails:
   `docker compose exec db psql -U spl -d spl -c "DELETE FROM alerts WHERE kind IN ('card_while_held', 'entry_camera_outage')"`
4. For a backend from before migration `0009`, undo it:
   `docker compose run --rm --entrypoint alembic backend downgrade 0008`. Gate photos become uploads for
   good. (`exec` needs a running backend, and one that starts runs the migrations again.) This undoes
   migration `0010` on the way: see [Size of the database](#size-of-the-database).
5. For one from before migration `0008`, then run the same command with `0007`. It refuses while a vehicle
   is held for its look or for a duplicate plate. The operators' answers, the duplicate-plate cases and
   their alerts are lost.
6. Build and start the older images.

---

## Size of the database

Bay events (`slot_events`) older than a week are compressed by a job of TimescaleDB (migration `0010`,
NFR-7). They read like any other row. To see what it does:

```bash
docker compose exec db psql -U spl -d spl -c "SELECT pg_size_pretty(before_compression_total_bytes) AS before, pg_size_pretty(after_compression_total_bytes) AS after FROM hypertable_compression_stats('slot_events')"
```

- **The first start with migration `0010`** compresses every older chunk in the background, a few seconds for
  a month of data. Take a backup first, as before any migration.
- **Rollback of migration `0010`.** Stop the backend, then run
  `docker compose run --rm --entrypoint alembic backend downgrade 0009`. It writes every compressed row back,
  so the disk needs room for the old size, about ten times the compressed one. No row is lost. Do this
  before starting an older backend: its start runs the migrations, and it stops at a revision it does not know.

---

## Useful commands

```bash
docker compose logs -f backend                  # structured JSON logs
docker compose exec backend python -m scripts.seed --days 30 --reset
docker compose exec backend python -m scripts.create_user alice operator
docker compose exec db psql -U spl -d spl
docker compose --profile sim up -d mock         # start the fake nodes
docker compose --profile sim stop mock          # watch the board degrade to UNKNOWN
```
