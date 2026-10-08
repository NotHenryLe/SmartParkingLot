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
