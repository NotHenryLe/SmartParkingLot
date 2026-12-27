#!/usr/bin/env python3
"""Every check this project has, in one command - plan 2c-1, spec
docs/superpowers/specs/2026-09-24-checks-and-tests-2c1-design.md.

    platform/.venv/Scripts/python.exe platform/check.py                 all eleven gates
    platform/.venv/Scripts/python.exe platform/check.py --fast          no build, db or unity
    platform/.venv/Scripts/python.exe platform/check.py --only lint,db  just these gates

The gates, in order: lint, schemas-tests, backend-tests, recognizer-tests,
bridge-tests, contract, frontend, build, db, unity, ml. Each gate runs as a
subprocess whose working directory and environment are set here, so nothing
depends on the caller's shell or current directory, and PYTHONPATH is built in
Python, not in a shell. Every gate runs even after an earlier one fails, and a
table at the end shows each gate's result. The exit code is 0 when every gate
that ran passed, 1 when a gate failed, 2 for a usage error or a missing
precondition, and 130 for an interrupt.

No gate writes into the working tree: the contract checks generate into a
temporary folder or render in memory, then compare. The exceptions are next
build's git-ignored output, .next/ and next-env.d.ts, and the Unity editor's,
sim/unity/Library/, Temp/, Logs/ and UserSettings/.

.github/workflows/contract.yml runs the same checks on GitHub, except unity,
which needs a licensed Unity editor, and ml, which needs the GPU environment in
ml/.venv (plan 4b) that CI does not have. A gate added here is added there too
otherwise.
"""

import argparse
import difflib
import importlib.util
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import xml.etree.ElementTree as ET
from collections.abc import Callable, Sequence
from pathlib import Path

PLATFORM = Path(__file__).resolve().parent
REPO = PLATFORM.parent
BACKEND = PLATFORM / "backend"
SP_SCHEMAS = PLATFORM / "shared" / "sp_schemas"
SCHEMAS = PLATFORM / "shared" / "schemas"
SIM = PLATFORM / "sim"
RECOGNIZER = PLATFORM / "recognizer"
BRIDGE = REPO / "edge" / "ceiling_box" / "bridge"
ML = REPO / "ml"
FRONTEND = PLATFORM / "frontend"
NODE_MODULES = FRONTEND / "node_modules"
TSC = NODE_MODULES / "typescript" / "bin" / "tsc"
NEXT = NODE_MODULES / "next" / "dist" / "bin" / "next"
OPENAPI_TYPESCRIPT = NODE_MODULES / "openapi-typescript" / "bin" / "cli.js"
CSHARP_DTOS = REPO / "sim" / "unity" / "tools" / "generate_csharp_dtos.py"
LOT_DATA = REPO / "sim" / "unity" / "tools" / "generate_lot_data.py"
API_TYPES = FRONTEND / "src" / "types" / "api.d.ts"
UNITY_PROJECT = REPO / "sim" / "unity"
#: Long enough for a first import of a fresh Library folder.
UNITY_TIMEOUT_S = 1800

GATES = (
    "lint", "schemas-tests", "backend-tests", "recognizer-tests", "bridge-tests", "contract",
    "frontend", "build", "db", "unity", "ml",
)
#: What --fast leaves out.
SLOW_GATES = ("build", "db", "unity")
#: The gates that need the host venv's packages, and those that need Node.
PYTHON_GATES = {
    "lint", "schemas-tests", "backend-tests", "recognizer-tests", "bridge-tests", "contract", "db",
}
PYTHON_MODULES = ("ruff", "pytest", "pytest_asyncio", "psycopg", "yaml")
#: What the recognizer-tests gate needs on top of PYTHON_MODULES.
RECOGNIZER_MODULES = ("numpy", "cv2", "PIL", "onnxruntime", "fastapi", "python_multipart", "httpx2")
#: And the bridge-tests gate.
BRIDGE_MODULES = (
    "numpy", "cv2", "fastapi", "python_multipart", "httpx2", "paho", "pydantic_settings",
)
NODE_GATES = {"contract", "frontend", "build"}
MIN_NODE_MAJOR = 24

#: The secret CI's test jobs use. Tests only: nothing signed with it is served.
TEST_JWT_SECRET = "ci-only-secret-value-at-least-32-characters-long"

DB_IMAGE = "timescale/timescaledb:latest-pg16"
DB_NAME_PREFIX = "spl-check-db-"
#: The first try and up to three retries. Windows reserves some port ranges,
#: and a port Docker picks inside one cannot be bound (spec section 3.1).
DB_START_ATTEMPTS = 4
DB_READY_TIMEOUT_S = 120

#: openapi.json exactly as CI's types job writes it: indent=2, sort_keys=True.
EMIT_OPENAPI = (
    "import json, pathlib, sys\n"
    "from app.main import app\n"
    "document = json.dumps(app.openapi(), indent=2, sort_keys=True)\n"
    "pathlib.Path(sys.argv[1]).write_text(document, encoding='utf-8')\n"
)


def say(text: str = "") -> None:
    print(text, flush=True)


def run(args: Sequence[object], cwd: Path, env: dict[str, str] | None = None) -> bool:
    """Run one command with its output going straight to this console. True
    when it exits 0."""
    argv = [str(arg) for arg in args]
    say(f"$ {subprocess.list2cmdline(argv)}")
    return subprocess.run(argv, cwd=cwd, env=env).returncode == 0


def python_env(*paths: Path, **extra: str) -> dict[str, str]:
    """The environment of a Python gate.

    PYTHONPATH puts this checkout's packages first: the host venv installs the
    backend and sp_schemas editable from the main checkout, and a worktree must
    test its own code. SPL_TEST_PG_ADMIN_URL is dropped, so the db tests run
    only where the db gate sets it.
    """
    env = dict(os.environ)
    env.pop("SPL_TEST_PG_ADMIN_URL", None)
    env.update(
        PYTHONPATH=os.pathsep.join(str(path) for path in paths),
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONUTF8="1",
        JWT_SECRET=TEST_JWT_SECRET,
    )
    env.update(extra)
    return env


def pytest_command(*args: str) -> list[object]:
    """pytest, leaving no .pytest_cache behind."""
    return [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", *args]


# --- lint and tests ---------------------------------------------------------------


def gate_lint(scratch: Path) -> bool:
    """Ruff reads each package's own configuration."""
    return run(
        [
            sys.executable, "-m", "ruff", "check", "--no-cache",
            BACKEND, SP_SCHEMAS, SIM, RECOGNIZER, ML, REPO / "edge",
        ],
        REPO,
        python_env(BACKEND, SP_SCHEMAS, RECOGNIZER),
    )


def gate_schemas_tests(scratch: Path) -> bool:
    return run(pytest_command("tests"), SP_SCHEMAS, python_env(SP_SCHEMAS))


def gate_recognizer_tests(scratch: Path) -> bool:
    return run(pytest_command("tests"), RECOGNIZER, python_env(RECOGNIZER, SP_SCHEMAS))


def gate_bridge_tests(scratch: Path) -> bool:
    return run(pytest_command("tests"), BRIDGE, python_env(BRIDGE, SP_SCHEMAS))


def gate_backend_tests(scratch: Path) -> bool:
    """The db tests skip themselves here: this environment names no database."""
    return run(pytest_command("tests"), BACKEND, python_env(BACKEND, SP_SCHEMAS))


# --- the contract -------------------------------------------------------------------


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def _show_diff(committed: Path, generated: Path, limit: int = 60) -> None:
    lines = list(
        difflib.unified_diff(
            _text(committed).splitlines(),
            _text(generated).splitlines(),
            f"{committed} (committed)",
            f"{generated.name} (generated)",
            lineterm="",
        )
    )
    for line in lines[:limit]:
        say(line)
    if len(lines) > limit:
        say(f"... and {len(lines) - limit} more lines of diff")


def _same_folder(committed: Path, generated: Path) -> bool:
    """Each generated file matches its committed copy, and neither folder has a
    file the other lacks."""
    ours = {path.name for path in committed.glob("*.json")}
    fresh = {path.name for path in generated.glob("*.json")}
    for name in sorted(fresh - ours):
        say(f"generated but not committed: {name}")
    for name in sorted(ours - fresh):
        say(f"committed but no longer generated: {name}")
    changed = [
        name for name in sorted(ours & fresh) if _text(committed / name) != _text(generated / name)
    ]
    for name in changed:
        _show_diff(committed / name, generated / name)
    return ours == fresh and not changed


def gate_contract(scratch: Path) -> bool:
    """Five drift checks. The JSON Schemas and api.d.ts are generated into
    `scratch`; the Unity DTOs, the Unity lot data and the broker ACL are
    rendered in memory by their own --check. Each is compared with what is
    committed, and all five run even when one fails."""
    fresh = scratch / "schemas"
    exported = run(
        [sys.executable, "-m", "sp_schemas.export_jsonschema", fresh],
        REPO,
        python_env(SP_SCHEMAS),
    )
    schemas = exported and _same_folder(SCHEMAS, fresh)
    say(f"JSON Schemas: {'match' if schemas else 'DRIFT'}")

    # The Unity DTOs from the schemas just generated, as CI checks them after
    # regenerating the schemas in place.
    dtos = run(
        [sys.executable, CSHARP_DTOS, "--check", "--schemas", fresh if exported else SCHEMAS],
        REPO,
        python_env(SP_SCHEMAS),
    )
    lot_data = run(
        [sys.executable, LOT_DATA, "--check"], REPO, python_env(BACKEND, SP_SCHEMAS)
    )
    acl = run(
        [sys.executable, "-m", "scripts.gen_nodes", "--check"],
        BACKEND,
        python_env(BACKEND, SP_SCHEMAS),
    )

    document, generated = scratch / "openapi.json", scratch / "api.d.ts"
    emitted = run(
        [sys.executable, "-c", EMIT_OPENAPI, document],
        BACKEND,
        # Importing the app creates MEDIA_DIR; its default is the container's /app/media.
        python_env(BACKEND, SP_SCHEMAS, POSTGRES_PASSWORD="ci", MEDIA_DIR=str(scratch / "media")),
    )
    converted = emitted and run(["node", OPENAPI_TYPESCRIPT, document, "-o", generated], FRONTEND)
    types = converted and _text(API_TYPES) == _text(generated)
    if converted and not types:
        _show_diff(API_TYPES, generated)
    say(f"api.d.ts: {'matches' if types else 'DRIFT'}")
    return schemas and dtos and lot_data and acl and types


# --- the frontend -------------------------------------------------------------------


def gate_frontend(scratch: Path) -> bool:
    # --incremental false: tsconfig asks for a .tsbuildinfo, and no gate writes one.
    typed = run(["node", TSC, "--noEmit", "--incremental", "false"], FRONTEND)
    # The glob is Node's to expand: no shell runs this command.
    tested = run(
        ["node", "--disable-warning=MODULE_TYPELESS_PACKAGE_JSON", "--test", "tests/*.test.ts"],
        FRONTEND,
    )
    return typed and tested


def gate_build(scratch: Path) -> bool:
    return run(["node", NEXT, "build"], FRONTEND, dict(os.environ, NEXT_TELEMETRY_DISABLED="1"))


# --- the database -------------------------------------------------------------------


def docker(*args: object) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", *(str(arg) for arg in args)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def start_database(password: str) -> str | None:
    """A throwaway TimescaleDB, the live database's image, bound to 127.0.0.1
    on a port Docker chooses and in no compose project. Its name, or None."""
    for attempt in range(1, DB_START_ATTEMPTS + 1):
        name = DB_NAME_PREFIX + secrets.token_hex(4)
        started = docker(
            "run", "--detach", "--name", name,
            "--env", f"POSTGRES_PASSWORD={password}",
            "--env", "POSTGRES_INITDB_ARGS=--encoding=UTF8 --locale=C",
            "--publish", "127.0.0.1::5432",
            DB_IMAGE,
        )
        if started.returncode == 0:
            say(f"started {name}")
            return name
        # A container whose port could not be bound exists, created but stopped.
        removed = docker("rm", "--force", "--volumes", name)
        if removed.returncode != 0:
            say(f"could not remove {name}: {removed.stderr.strip()}")
            say(f"  remove it by hand: docker rm --force --volumes {name}")
        say(f"docker run failed ({attempt} of {DB_START_ATTEMPTS}): {started.stderr.strip()}")
    return None


def published_port(name: str) -> int:
    """The host port Docker chose, from `docker port`'s "127.0.0.1:54321"."""
    mapping = docker("port", name, "5432/tcp").stdout.split()[0]
    return int(mapping.rsplit(":", 1)[1])


def wait_until_ready(name: str, admin_url: str) -> bool:
    """pg_isready over TCP inside the container first - the image's first-boot
    server listens on a socket only, so this waits out its restart after initdb
    - then a real connection from this host, through Docker's port forward."""
    import psycopg  # the backend's driver, needed by this gate only

    deadline = time.monotonic() + DB_READY_TIMEOUT_S
    while time.monotonic() < deadline:
        ready = docker("exec", name, "pg_isready", "-h", "127.0.0.1", "-U", "postgres")
        if ready.returncode == 0:
            try:
                with psycopg.connect(admin_url, connect_timeout=5) as connection:
                    connection.execute("SELECT 1")
                return True
            except psycopg.OperationalError:
                pass
        time.sleep(1)
    logs = docker("logs", "--tail", "40", name)
    say(logs.stdout + logs.stderr)
    return False


def gate_db(scratch: Path, keep: bool = False) -> bool:
    """The db-marked tests, against a throwaway database. The container always
    goes afterwards - after a failure and on Ctrl+C too - unless `keep`."""
    if shutil.which("docker") is None or docker("info").returncode != 0:
        say("the db gate needs Docker, and `docker info` fails: start Docker and run again")
        return False
    password = secrets.token_hex(16)
    name = start_database(password)
    if name is None:
        return False
    admin_url = None
    try:
        admin_url = f"postgresql://postgres:{password}@127.0.0.1:{published_port(name)}/postgres"
        if not wait_until_ready(name, admin_url):
            say(f"{name} was not ready within {DB_READY_TIMEOUT_S} s")
            return False
        env = python_env(BACKEND, SP_SCHEMAS, SPL_TEST_PG_ADMIN_URL=admin_url)
        return run(pytest_command("-m", "db", "tests"), BACKEND, env)
    finally:
        if keep:
            say(f"--keep-db: {name} is still running.")
            if admin_url is None:
                say("  connect: (the port could not be read; see the error above)")
            else:
                say(f"  connect: {admin_url}")
            say(f"  remove:  docker rm --force --volumes {name}")
        else:
            removed = docker("rm", "--force", "--volumes", name)
            if removed.returncode == 0:
                say(f"removed {name}")
            else:
                say(f"could not remove {name}: {removed.stderr.strip()}")
                say(f"  remove it by hand: docker rm --force --volumes {name}")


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
    keys = ("total", "passed", "failed", "skipped")
    counts = {key: int(run_element.get(key, "0")) for key in keys}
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


# --- the ml workspace ---------------------------------------------------------------


def ml_python() -> Path:
    """The interpreter of ml/.venv, the workspace's own GPU environment."""
    scripts = ML / ".venv" / ("Scripts" if os.name == "nt" else "bin")
    return scripts / ("python.exe" if os.name == "nt" else "python")


def gate_ml(scratch: Path) -> bool | None:
    """The ml tests that need neither the GPU nor trained models, in ml/.venv. None
    (skipped) where that environment has not been created (see ml/README.md)."""
    python = ml_python()
    if not python.is_file():
        say(f"skipped: no {python} (create the ml environment as ml/README.md says)")
        return None
    env = python_env(ML, RECOGNIZER, SP_SCHEMAS)
    argv = [python, "-m", "pytest", "-p", "no:cacheprovider", "-q"]
    return run([*argv, "ml/tests", "-m", "not gpu and not models"], REPO, env)


# --- the run --------------------------------------------------------------------------

GATE_FUNCTIONS: dict[str, Callable[[Path], bool | None]] = {
    "lint": gate_lint,
    "schemas-tests": gate_schemas_tests,
    "backend-tests": gate_backend_tests,
    "recognizer-tests": gate_recognizer_tests,
    "bridge-tests": gate_bridge_tests,
    "contract": gate_contract,
    "frontend": gate_frontend,
    "build": gate_build,
    "db": gate_db,
    "unity": gate_unity,
    "ml": gate_ml,
}


def missing_preconditions(selected: Sequence[str]) -> list[str]:
    """What the selected gates need and this machine lacks, in plain words.
    Docker is not among them: without it the db gate fails, and only that gate."""
    problems = []
    if PYTHON_GATES.intersection(selected):
        needed = PYTHON_MODULES
        if "recognizer-tests" in selected:
            needed += RECOGNIZER_MODULES
        if "bridge-tests" in selected:
            needed += BRIDGE_MODULES
        missing = [name for name in dict.fromkeys(needed) if importlib.util.find_spec(name) is None]
        if missing:
            problems.append(
                f"{sys.executable} lacks {', '.join(missing)}. Run check.py with the host venv "
                "(platform/.venv), with the backend, the recognizer, the ceiling box bridge and"
                " their dev extras installed there: python -m pip install"
                " -e platform/shared/sp_schemas"
                ' -e "platform/backend[dev]" -e "platform/recognizer[dev]"'
                ' -e "edge/ceiling_box/bridge[dev]"'
            )
    if NODE_GATES.intersection(selected):
        node = shutil.which("node")
        if node is None:
            problems.append("node is not on PATH; the contract, frontend and build gates need it")
        else:
            version = subprocess.run([node, "--version"], capture_output=True, text=True).stdout
            if int(version.strip().lstrip("v").split(".")[0]) < MIN_NODE_MAJOR:
                problems.append(
                    f"node {version.strip()} is too old: node --test needs Node {MIN_NODE_MAJOR}"
                )
        if not all(path.exists() for path in (TSC, NEXT, OPENAPI_TYPESCRIPT)):
            problems.append(f"{NODE_MODULES} is missing or incomplete: run npm ci in {FRONTEND}")
    return problems


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    which = parser.add_mutually_exclusive_group()
    which.add_argument("--fast", action="store_true", help="skip the build, db and unity gates")
    which.add_argument(
        "--only", metavar="GATE[,GATE...]", help=f"run just these gates: {', '.join(GATES)}"
    )
    parser.add_argument(
        "--keep-db",
        action="store_true",
        help="leave the db gate's database running, and print how to reach and remove it",
    )
    args = parser.parse_args(argv)

    if args.only is not None:
        wanted = {name.strip() for name in args.only.split(",") if name.strip()}
        if not wanted:
            parser.error(f"--only needs at least one gate; the gates are {', '.join(GATES)}")
        unknown = sorted(wanted - set(GATES))
        if unknown:
            parser.error(f"unknown gate {', '.join(unknown)}; the gates are {', '.join(GATES)}")
        selected = [name for name in GATES if name in wanted]
    elif args.fast:
        selected = [name for name in GATES if name not in SLOW_GATES]
    else:
        selected = list(GATES)
    if args.keep_db and "db" not in selected:
        parser.error("--keep-db keeps the db gate's database, and this run skips the db gate")

    problems = missing_preconditions(selected)
    for problem in problems:
        say(f"cannot run: {problem}")
    if problems:
        return 2

    results: dict[str, tuple[bool | None, float]] = {}
    with tempfile.TemporaryDirectory(prefix="spl-check-", ignore_cleanup_errors=True) as scratch:
        try:
            for name in selected:
                say(f"\n=== {name} ===")
                folder = Path(scratch) / name
                folder.mkdir()
                started = time.monotonic()
                try:
                    if name == "db":
                        passed = gate_db(folder, keep=args.keep_db)
                    else:
                        passed = GATE_FUNCTIONS[name](folder)
                except Exception:  # a gate that crashes has failed; the others still run
                    traceback.print_exc()
                    passed = False
                results[name] = (passed, time.monotonic() - started)
        except KeyboardInterrupt:
            say("\ninterrupted")
            return 130

    say("\ngate            result    time")
    for name in GATES:
        if name not in results:
            say(f"{name:<15} skipped")
            continue
        passed, seconds = results[name]
        label = "skipped" if passed is None else ("pass" if passed else "FAIL")
        say(f"{name:<15} {label:<9} {seconds:6.1f} s")
    return 0 if all(passed is not False for passed, _ in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
