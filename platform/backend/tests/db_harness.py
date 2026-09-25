"""Throwaway databases for the db-marked tests - spec 2026-09-24 section 3.

Every database here is made and dropped through SPL_TEST_PG_ADMIN_URL, the
superuser URL of a PostgreSQL server nobody else uses: platform/check.py --only
db starts one in a container, and the GitHub workflow's db job runs one as a
service. Only this harness's own databases can be made or dropped, so even a
wrong URL can never drop `spl`.
"""

import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

import psycopg

ADMIN_URL = os.environ.get("SPL_TEST_PG_ADMIN_URL")
BACKEND = Path(__file__).resolve().parents[1]
SP_SCHEMAS = BACKEND.parent / "shared" / "sp_schemas"
#: Publishes must fail at once. On Windows a closed port on 127.0.0.1 costs
#: about two seconds per connection attempt, while 0.0.0.0 is refused
#: immediately; on Linux it is simply a closed local port.
CLOSED_REDIS_URL = "redis://0.0.0.0:9/0"
#: CI's test secret. Tests only: nothing signed with it is ever served.
TEST_JWT_SECRET = "ci-only-secret-value-at-least-32-characters-long"
_OWN_DATABASE = re.compile(r"spl_pytest|spl_scn_[a-z0-9_]+")


def _own(name: str) -> str:
    if not _OWN_DATABASE.fullmatch(name):
        raise ValueError(f"{name!r} is not one of the test harness's databases")
    return name


def _admin(sql: str) -> None:
    with psycopg.connect(ADMIN_URL, autocommit=True) as connection:
        connection.execute(sql)


def recreate_database(name: str) -> None:
    """An empty database `name`, dropping any leftover of an earlier run."""
    _admin(f"DROP DATABASE IF EXISTS {_own(name)} WITH (FORCE)")
    _admin(f"CREATE DATABASE {_own(name)}")


def drop_database(name: str) -> None:
    _admin(f"DROP DATABASE IF EXISTS {_own(name)} WITH (FORCE)")


def database_env(name: str, media_dir: Path) -> dict[str, str]:
    """The variables app.config reads, pointed at database `name`."""
    url = urlsplit(ADMIN_URL)
    return {
        "POSTGRES_HOST": url.hostname or "127.0.0.1",
        "POSTGRES_PORT": str(url.port or 5432),
        "POSTGRES_USER": unquote(url.username or "postgres"),
        "POSTGRES_PASSWORD": unquote(url.password or ""),
        "POSTGRES_DB": _own(name),
        "REDIS_URL": CLOSED_REDIS_URL,
        "MEDIA_DIR": str(media_dir),
        "JWT_SECRET": TEST_JWT_SECRET,
    }


def subprocess_env(variables: dict[str, str]) -> dict[str, str]:
    """A child Python's environment: this one's plus `variables`, with this
    checkout's backend and contract package first on its path."""
    env = {**os.environ, **variables}
    env["PYTHONPATH"] = os.pathsep.join([str(BACKEND), str(SP_SCHEMAS)])
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONUTF8"] = "1"
    return env


def migrate(env: dict[str, str]) -> None:
    """alembic upgrade head, in a child process: alembic's env.py configures
    logging, which must not leak into the test process."""
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"alembic upgrade head failed ({result.returncode}):\n{result.stdout}\n{result.stderr}"
        )
