# Smart Parking Lot

A smart parking-lot management system for an HCMUT pilot: entry and exit gates with camera-based
vehicle recognition, RFID cards and barriers; parking-bay monitoring by camera and by ultrasonic
sensor; and a self-hosted IoT platform with an admin dashboard and a public availability board.
When no hardware is connected, a simulated lot drives it: the platform's mock nodes or the Unity
scene.

| Folder | What it holds |
|---|---|
| [`docs/`](docs/README.md) | The design documents: architecture, requirements, vehicle recognition, slot monitoring, simulation, the platform build guide and the hardware list |
| [`platform/`](platform/README.md) | The running system: the Docker Compose stack with the backend, frontend, MQTT broker, database, recognizer and mock nodes, and its tests |
| [`ml/`](ml/README.md) | Training the recognition models |
| [`sim/unity/`](sim/unity/README.md) | The Unity simulation of the lot |
| [`edge/ceiling_box/`](edge/ceiling_box/README.md) | The ceiling box: a battery-powered camera and sonar over a bay, and the PC bridge that serves up to one box per bay. The build guide is in Vietnamese |

---

## Running the project on a new machine

How to get the whole platform running from the GitHub repository on another computer: the
dashboard, the public board, the API, the MQTT broker, the database, the recognizer and the
simulated lot. The commands are PowerShell, for Windows; on macOS or Linux only the secret
generator and the path separators differ.

Two things are **not** in the repository, by design, and have to be brought to the new machine:
the `.env` file with its passwords (step 3), and the recognizer's model files (step 4).

---

### 1. What the machine needs

| Need | Notes |
|---|---|
| Access to the repository | `NotHenryLe/SmartParkingLot` is private. The owner invites the other person's GitHub account as a collaborator, and they sign in to GitHub when Git asks. |
| Git | [git-scm.com](https://git-scm.com). |
| Docker Desktop | With the WSL 2 backend on Windows. Give it at least **8 GB of memory** (Settings → Resources) and keep about **15 GB of disk** free for the images and data. |
| Free ports | 3000 (dashboard), 8000 (API), 1883 (MQTT) and the Postgres port (5432 by default). If PostgreSQL is already installed on the machine, it holds 5432: set `POSTGRES_PORT` to another port, such as 15432, in step 3. |

Running the platform needs nothing else. Python, Node, a GPU and Unity are only for development,
for retraining the models, or for the 3D simulation (section 9).

### 2. Get the code

```powershell
git clone https://github.com/NotHenryLe/SmartParkingLot.git
```

Every later command runs from the `platform` folder of the clone:

```powershell
cd SmartParkingLot\platform
```

### 3. Create `.env`

```powershell
Copy-Item .env.example .env
```

Open `.env` and replace **every `CHANGEME`**. Nothing in it has a working default, on purpose.

| Key | What to put |
|---|---|
| `POSTGRES_PASSWORD` | A new random password. |
| `MQTT_USERS` | One `user:password` pair per MQTT user. Replace each `CHANGEME_…` password and keep the user names as they are. |
| `MQTT_PASSWORD`, `MQTT_PASSWORD_BACKEND` | Both must equal the `backend` password in `MQTT_USERS`. |
| `MQTT_PASSWORD_SIMULATOR` | Must equal the `simulator` password in `MQTT_USERS`. |
| `JWT_SECRET` | At least 32 characters. |
| `SIM_CONTROL_TOKEN` | 64 hex characters. The backend and the simulators share it. |
| `GATE_CAPTURE_SECRET` | Leave it empty until a gate has a camera that sends photos. Then 64 hex characters; see [`platform/README.md`](platform/README.md#a-gates-camera). |
| `ADMIN_USERNAME`, `ADMIN_PASSWORD` | The first admin account, created when the backend starts. |
| `POSTGRES_PORT` | Only if 5432 is taken (section 1). |

This prints a random 64-character hex string. Run it once for each secret:

```powershell
$b = New-Object byte[] 32; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b); -join ($b | ForEach-Object { $_.ToString('x2') })
```

Never commit `.env`; Git already ignores it. Keep a copy somewhere safe, because the database and
the broker are created with these passwords.

### 4. The recognizer's models (optional)

The recognition page (`/admin/recognition`), and a gate whose camera sends photos, need six model files
in `platform\recognizer\models\`, about 409 MB in all. They are not in Git:

- `vehicle_detector.onnx`
- `plate_detector.onnx`
- `char_detector.onnx`
- `image_encoder.onnx`
- `body_type_head.npz`
- `zero_shot_text.npz`

Copy them from a machine that has them, on a USB drive or a shared folder, into the same folder.
`manifest.json` is in Git and pins each file's SHA-256, so the recognizer refuses a file that
differs and says which one.

Without them everything else still works. The `recognizer` container keeps restarting, and uploads
on the recognition page answer 503. Rebuilding the models from scratch with `ml/` is possible but
needs an NVIDIA RTX 50-series GPU with CUDA 12.8, several GB of datasets and hours of training (see
[`ml/README.md`](ml/README.md)).

### 5. Start everything

The first build takes a while: it builds the backend, the recognizer, the mock and the Next.js
frontend.

```powershell
docker compose -p smartparkinglot up -d --build
```

The backend runs the database migrations and creates the admin from `.env` as it starts. Wait until
`backend` shows `healthy`:

```powershell
docker compose -p smartparkinglot ps
```

Then create the 60-bay lot and 30 days of sample data. This also creates a `viewer` account,
`viewer` / `viewer-demo-2026`:

```powershell
docker compose -p smartparkinglot exec backend python -m scripts.seed --days 30
```

Start the simulated traffic, vehicles entering, parking and leaving:

```powershell
docker compose -p smartparkinglot --profile sim up -d mock
```

### 6. Check that it works

| What | Where |
|---|---|
| Admin dashboard | http://localhost:3000/admin, signed in with `ADMIN_USERNAME` / `ADMIN_PASSWORD` |
| Public board | http://localhost:3000/board, with no sign-in |
| API documentation | http://localhost:8000/docs |
| Health | http://localhost:8000/health |

A healthy start looks like this:
- `docker compose -p smartparkinglot ps` shows these as `healthy`: `mosquitto`, `db`, `redis`,
  `backend` and `frontend`, plus `recognizer` when its models are in place. `mock` shows `Up`.
- The live overview shows the lot plan with bays changing colour.
- The mock's log ends with lines such as `parked in M1-08`:

```powershell
docker compose -p smartparkinglot logs --tail 20 mock
```

More accounts: run this, and the password is asked for interactively. The role is `admin`,
`operator` or `viewer`.

```powershell
docker compose -p smartparkinglot exec backend python -m scripts.create_user alice operator
```

### 7. Everyday use

Stop everything, keeping the data:

```powershell
docker compose -p smartparkinglot --profile sim stop
```

Start it again:

```powershell
docker compose -p smartparkinglot --profile sim start
```

Update to the latest code, then rebuild. The backend migrates the database by itself:

```powershell
git pull
```

```powershell
docker compose -p smartparkinglot --profile sim up -d --build
```

Logs of one service:

```powershell
docker compose -p smartparkinglot logs -f backend
```

`docker compose down -v` **deletes the database and the uploaded images**; do not use `-v` unless
that is the point.

### 8. Using it from other devices on the network

By default the dashboard talks to the API at `localhost`, which works only on the machine itself.
To open the dashboard from a phone or another laptop on the same network:

1. In `.env`, change three values, where `<ip>` is the machine's address on the network:
   - `NEXT_PUBLIC_API_URL` to `http://<ip>:8000`;
   - `NEXT_PUBLIC_WS_URL` to `ws://<ip>:8000`;
   - `CORS_ORIGINS`: add `http://<ip>:3000`, comma-separated, after `http://localhost:3000`.
2. Rebuild the frontend, because the `NEXT_PUBLIC_*` values are built into it:

   ```powershell
   docker compose -p smartparkinglot up -d --build frontend backend
   ```

3. Allow ports 3000 and 8000 through the Windows firewall.

### 9. Optional extras

**Moving the data of another machine.** A fresh start has only the seed data. The sessions,
recognitions and history of an existing installation live in its database and its `media` volume
(the uploaded images). To move them:

1. On the old machine, write the dump inside the container, then copy it out. Do not redirect it
   with `>` in PowerShell, which rewrites binary output as text and corrupts the dump.

   ```powershell
   docker compose -p smartparkinglot exec db sh -c 'pg_dump -U $POSTGRES_USER -d spl -Fc -f /tmp/spl.dump'
   ```

   ```powershell
   docker compose -p smartparkinglot cp db:/tmp/spl.dump .\spl.dump
   ```

2. On the new machine, restore it into an empty `spl` database, between
   `SELECT timescaledb_pre_restore();` and `SELECT timescaledb_post_restore();`, with the backend
   and the mock stopped. Both machines must run the same TimescaleDB version.
3. Copy the `media` volume separately.

This procedure has not been tried end to end on this project; follow TimescaleDB's
backup-and-restore guide for the details.

**The Unity simulation.** It is an alternative to the mock ([doc 05](docs/05-simulation.md)).
- It needs Unity Hub, signed in for a licence, and the editor version in
  `sim/unity/ProjectSettings/ProjectVersion.txt`.
- Open `sim/unity` as a normal user, never as administrator.
- Create `sim/unity/UserSettings/SplLocal.json`. Git ignores it. It holds these keys:
  - `mqtt_host` and `mqtt_port`;
  - `api_url`;
  - `mqtt_password`, the simulator's MQTT password;
  - `sim_control_token`;
  - `operator_username` and `operator_password`, for an operator account made with
    `scripts.create_user`.
- `SPL_*` environment variables override the file.
- Run only one simulator at a time: stop the mock before pressing Play.

**Development and tests.** [`platform/README.md`](platform/README.md#tests) ("Tests") lists what the checks need:
- a Python 3.12+ virtual environment in `platform/.venv`;
- `npm ci` in `platform/frontend`;
- Docker, for the database tests.

Then run `python platform/check.py` from the repository root.

### 10. Common problems

| Symptom | Cause and fix |
|---|---|
| `db` fails to start, or the port is in use | Another PostgreSQL holds 5432. Set `POSTGRES_PORT` in `.env` (section 3). |
| `mosquitto` stays unhealthy | `MQTT_PASSWORD_BACKEND` differs from the `backend` password in `MQTT_USERS`. |
| `recognizer` keeps restarting | The model files are missing or differ from `manifest.json` (section 4). Its log names the file. |
| Signing in fails right after the first start | The admin is created from `.env` when the backend starts. Check `ADMIN_USERNAME` / `ADMIN_PASSWORD` and the backend's log. |
| "Stop the simulation before sending uploads to this gate" | Expected while the mock runs: uploads cannot be sent to a gate a simulator drives. Stop the mock and wait 5 minutes. |
| The machine becomes very slow | Docker Desktop needs more memory (section 1). |
