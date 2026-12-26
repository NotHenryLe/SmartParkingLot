#!/usr/bin/env python3
"""The throwaway stack of E6, E7, E9, E10 and E12: this checkout's platform as compose project `spl-rep`.

    python Report/measurements/stack.py up [--frontend] | down

Like sim/unity/tools/accept_stack.py it never touches the live `smartparkinglot` project: its own name,
volumes, host ports and freshly made secrets, never printed. Its files live in .work/ (git-ignored), so it
does not need platform/.env. The recognizer runs with the model files of the main checkout, read-only.
"""

import argparse
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path[:0] = [str(HERE), str(REPO / "sim" / "unity" / "tools")]

import accept_stack
import common
from scripts.gen_nodes import load_nodes, render_mqtt_users

PROJECT = "spl-rep"
WORK = HERE / ".work"
ENV, OVERRIDE, STATE = WORK / "stack.env", WORK / "override.yml", WORK / "stack.json"
COMPOSE = REPO / "platform" / "docker-compose.yml"
PORTS = {"MQTT_PORT": 40883, "POSTGRES_PORT": 40432, "BACKEND_PORT": 40800, "FRONTEND_PORT": 40300}
RECOGNIZER_PORT = 40810
MAIN = Path(common.git("rev-parse", "--path-format=absolute", "--git-common-dir")).parent


def compose(*args: str, capture: bool = False, check: bool = True) -> subprocess.CompletedProcess:
    argv = ["docker", "compose", "-p", PROJECT, "-f", str(COMPOSE), "-f", str(OVERRIDE), "--env-file", str(ENV)]
    ports = {k: str(v) for k, v in PORTS.items()}
    # Compose merges progress into stderr; the environment wins over the env file for the host's ports.
    return subprocess.run([*argv, *args], env={**os.environ, **ports}, check=check, text=True,
                          encoding="utf-8", errors="replace", capture_output=capture)


def state() -> dict:
    return json.loads(STATE.read_text(encoding="utf-8"))


def psql(sql: str) -> list[list[str]]:
    out = compose("exec", "-T", "db", "psql", "-U", "spl_rep", "-d", "spl_rep", "-At", "-F", "|", "-c", sql,
                  capture=True).stdout
    return [line.split("|") for line in out.splitlines() if line]


def write_files() -> None:
    mqtt = {name: secrets.token_hex(16) for name in render_mqtt_users(load_nodes()).split(",")}
    made = {
        "api": f"http://localhost:{PORTS['BACKEND_PORT']}", "ws": f"ws://localhost:{PORTS['BACKEND_PORT']}",
        "recognizer": f"http://localhost:{RECOGNIZER_PORT}", "mqtt_port": PORTS["MQTT_PORT"],
        "admin_username": "admin", "admin_password": secrets.token_hex(12), "mqtt": mqtt,
        "sim_control_token": secrets.token_hex(32),
    }
    values = {
        "POSTGRES_DB": "spl_rep", "POSTGRES_USER": "spl_rep", "POSTGRES_PASSWORD": secrets.token_hex(16),
        "MQTT_PASSWORD": mqtt["backend"], "MQTT_USERS": ",".join(f"{n}:{p}" for n, p in mqtt.items()),
        "MQTT_PASSWORD_BACKEND": mqtt["backend"], "MQTT_PASSWORD_SIMULATOR": mqtt["simulator"],
        "JWT_SECRET": secrets.token_hex(32), "SIM_CONTROL_TOKEN": made["sim_control_token"],
        "GATE_CAPTURE_SECRET": secrets.token_hex(32),
        "ADMIN_USERNAME": made["admin_username"], "ADMIN_PASSWORD": made["admin_password"],
        "NEXT_PUBLIC_API_URL": made["api"], "NEXT_PUBLIC_WS_URL": made["ws"],
        "CORS_ORIGINS": f"http://localhost:{PORTS['FRONTEND_PORT']}",
    }
    WORK.mkdir(exist_ok=True)
    ENV.write_text(accept_stack.render_env(values), encoding="utf-8", newline="\n")
    STATE.write_text(json.dumps(made, indent=1), encoding="utf-8")
    env = json.dumps(ENV.as_posix())
    OVERRIDE.write_text(f"""services:
  backend:
    env_file: !override [{env}]
  mock:
    env_file: !override [{env}]
  recognizer:
    ports: ["127.0.0.1:{RECOGNIZER_PORT}:8000"]
    volumes: !override [{json.dumps((MAIN / "platform/recognizer/models").as_posix() + ":/models:ro")}]
""", encoding="utf-8", newline="\n")


def up(frontend: bool) -> int:
    if STATE.exists():
        sys.exit(f"{PROJECT} is already described in {STATE}; run down first")
    excluded = accept_stack.excluded_ranges()
    taken = [p for p in [*PORTS.values(), RECOGNIZER_PORT] if not accept_stack.is_free(p, excluded)]
    if taken:
        sys.exit(f"these host ports are taken: {taken}")
    write_files()
    services = ["mosquitto", "db", "redis", "backend", "recognizer", *(["frontend"] if frontend else [])]
    compose("up", "-d", "--build", "--wait", *services)
    compose("exec", "-T", "backend", "python", "-m", "scripts.seed", "--days", "1")
    print(f"{PROJECT} is up: {state()['api']}")
    return 0


def down() -> int:
    if not STATE.exists():
        sys.exit(f"no {PROJECT} stack")
    compose("--profile", "sim", "down", "-v", check=False)
    for path in (ENV, OVERRIDE, STATE):
        path.unlink(missing_ok=True)
    print(f"{PROJECT} is down: its containers, volumes and files are gone")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["up", "down"])
    parser.add_argument("--frontend", action="store_true")
    args = parser.parse_args()
    raise SystemExit(up(args.frontend) if args.action == "up" else down())
