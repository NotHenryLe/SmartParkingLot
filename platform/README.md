# Smart Parking Lot — IoT platform

Self-hosted platform for the HCMUT smart parking-lot pilot: MQTT ingestion,
dual-source slot monitoring, entry/exit session lifecycle, a public availability
board, and the camera-versus-ultrasonic comparison study.

Built to `docs/06-iot-platform-claude-code-guide.md`. Requirement IDs referenced
in the code (FR-x, NFR-x, AD-x) come from `docs/02-requirements.md` and
`docs/01-system-overview.md`.

---

## Quick start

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

```bash
pytest shared/sp_schemas/tests -q          # contract + plate normalisation
docker compose exec backend python -m pytest tests -q
```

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
- **A model never gates the barrier.** With ANPR down, a card tap still opens a
  session with `plate = UNKNOWN` and `needs_review = true` (FR-1.5).
- **Adding slot 11** is a row in `slots` plus a polygon drawn in the dashboard.
  It is never a code change (NFR-10).
- **Plain MQTT on 1883** is acceptable on an isolated LAN for the pilot and is
  what is configured. Say so in the report rather than implying the link is
  secure; TLS on 8883 is the Phase 7 hardening step.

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
