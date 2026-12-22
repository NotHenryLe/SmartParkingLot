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
sensor against reality is a self-join.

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
| `bridge-tests` | the ceiling box's PC bridge (`../edge/ceiling_box/bridge/tests`): its config, the sonar and camera votes, the messages to the platform, the box's HTTP reports and what is kept on disk, and its tools: calibration, the trials with a car and the fake box |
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
  the same holds for an outage, no capture or a node's `inference_failed`: the card
  opens the barrier and an `exit_camera_outage` alert is raised. A capture whose
  plate cannot be read is different: it holds the barrier until an operator
  releases the vehicle (FR-4.5, FR-4.13).
- **Adding slot 11** is a row in `slots` plus a polygon drawn in the dashboard.
  It is never a code change (NFR-10).
- **Plain MQTT on 1883** is acceptable on an isolated LAN for the pilot and is
  what is configured. Say so in the report rather than implying the link is
  secure; TLS on 8883 is the Phase 7 hardening step.

---

## Recognizer

`recognizer` is an optional service (plan 4c) that reads a photo: vehicles, plates, plate text,
body type and colour. The platform runs without it; only the recognition page
(`/admin/recognition`) needs it, and uploads return 503 while it is down. Nothing publishes its port.

- **Models.** Six ONNX files in `recognizer/models/`, pinned by `manifest.json`. They are git-ignored,
  rebuilt by `ml/` (see `ml/README.md`) and mounted read-only at `/models`; the service refuses to
  start if a file is missing or its hash differs.
- **`RECOGNIZER_URL`.** The backend's address for it, default `http://recognizer:8000`. Images stay on
  the machine: nothing is sent to a cloud service.
- **Training data.** Labelled recognitions export with
  `docker compose -p smartparkinglot -f <absolute path of the live docker-compose.yml> exec backend python -m scripts.export_recognitions --out /tmp/recognitions`,
  then `docker compose -p smartparkinglot -f <same absolute path> cp backend:/tmp/recognitions <repo>/ml/data/collected` (see the script's docstring).

**Held vehicles and the simulators (plan 4d).**
- A held vehicle leaves only through `POST /api/v1/sessions/{id}/release` (the panel's Release
  button) or a force-close. The mock and Unity act as the guard: about 60–120 s after a hold they call
  `POST /api/internal/sim/release` with the same `SIM_CONTROL_TOKEN` as `sim/reset`. Without the token
  they release nothing, and each hold times out on the simulator's side after 180 s while the session
  stays held until the 2-hour sweep.
- Send-to-gate answers 409 at a gate a simulator drives, and keeps doing so for 300 s after the mock
  stops, so stop the simulation and wait before sending uploads to a gate.
- **Rollback of migration `0007`.** Its downgrade refuses while any session is held. Release or
  force-close the held sessions first, then run `alembic downgrade 0006` inside the backend container,
  then redeploy the previous images.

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
