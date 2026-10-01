"""The database scenarios, run by pytest - spec 2026-09-24 section 3.2.

Each script in db_scenarios/ runs unchanged, in a child process, against its
own fresh database, and passes when it exits 0 and its last line ends in OK
("ENGINE OK", "SEED OK", ...). A script added there is picked up without an
edit here. Marked db: skipped unless SPL_TEST_PG_ADMIN_URL names a throwaway
server (tests/conftest.py).
"""

import subprocess
import sys
from pathlib import Path

import pytest

from .db_harness import (
    BACKEND,
    database_env,
    drop_database,
    migrate,
    recreate_database,
    subprocess_env,
)

SCENARIOS = sorted((Path(__file__).parent / "db_scenarios").glob("*.py"))
#: They walk the revisions themselves, so they get an empty database.
UNMIGRATED = {"migration_0004", "migration_0005"}
TAIL = 40


def _tail(output: str) -> str:
    return "\n".join(output.splitlines()[-TAIL:])


@pytest.mark.db
@pytest.mark.parametrize("script", SCENARIOS, ids=[script.stem for script in SCENARIOS])
def test_scenario(script: Path, tmp_path: Path) -> None:
    database = f"spl_scn_{script.stem}"
    recreate_database(database)
    try:
        env = subprocess_env(database_env(database, tmp_path))
        if script.stem not in UNMIGRATED:
            migrate(env)
        result = subprocess.run(
            [sys.executable, str(script)],
            cwd=BACKEND,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=900,
        )
    finally:
        drop_database(database)
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    passed = result.returncode == 0 and bool(lines) and lines[-1].rstrip().endswith("OK")
    assert passed, (
        f"{script.name} exited {result.returncode}\n"
        f"--- the last {TAIL} lines of its output ---\n{_tail(result.stdout)}\n"
        f"--- the last {TAIL} lines of its errors ---\n{_tail(result.stderr)}"
    )
