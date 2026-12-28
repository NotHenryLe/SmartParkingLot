#!/usr/bin/env python3
"""E1 - the repository's own ten check groups, and how many tests each one ran.

    platform/.venv/Scripts/python.exe Report/measurements/e01_checks.py

Three check.py processes run side by side: the groups do not depend on each other. The ml group runs in the
main checkout, whose ml/.venv this worktree does not have; the script first makes sure that ml/ and
platform/recognizer are the same there. It needs `npm ci` in platform/frontend.
"""

import re
import subprocess
import sys
import time

import common
import stack

MAIN = stack.MAIN
JOBS = {
    "server": (common.REPO, "lint,schemas-tests,contract,frontend,build,backend-tests,recognizer-tests"),
    "db": (common.REPO, "db"),
    "unity": (common.REPO, "unity"),
    "ml": (MAIN, "ml"),
}
PYTHON = MAIN / "platform" / ".venv" / "Scripts" / "python.exe"
COUNTS = [
    re.compile(r"(?P<passed>\d+) passed(?:, (?P<skipped>\d+) skipped)?(?:, \d+ deselected)?.* in [\d.]+s"),
    re.compile(r"EditMode tests: (?P<passed>\d+) passed, (?P<failed>\d+) failed"),
    re.compile(r"^\S+ pass (?P<passed>\d+)$", re.MULTILINE),
]


def start(name: str) -> tuple[subprocess.Popen, object]:
    root, gates = JOBS[name]
    log = (stack.WORK / f"e01-{name}.log").open("w", encoding="utf-8")
    return subprocess.Popen([str(PYTHON), str(root / "platform" / "check.py"), "--only", gates],
                            stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, cwd=root), log


def main() -> int:
    parts = ["ml", "platform/recognizer"]
    differs = subprocess.run(["git", "diff", "--stat", "main", "--", *parts], cwd=common.REPO, text=True,
                             capture_output=True, check=True).stdout
    dirty = subprocess.run(["git", "-C", str(MAIN), "status", "--porcelain", "--", *parts], text=True,
                           capture_output=True, check=True).stdout
    if differs or dirty:
        sys.exit(f"ml/ or platform/recognizer differ from main:\n{differs}{dirty}")
    began = time.perf_counter()
    running = {name: start(name) for name in ("server", "db", "unity")}
    codes = {"unity": running["unity"][0].wait()}
    running["ml"] = start("ml")  # after Unity, so that at most three run at once
    for name, (process, log) in running.items():
        codes[name] = process.wait()
        log.close()
    gates = {}
    for name in JOBS:
        text = (stack.WORK / f"e01-{name}.log").read_text(encoding="utf-8", errors="replace")
        body, table = text.rsplit("\ngate ", 1)
        for line in table.splitlines()[1:]:
            if m := re.match(r"(\S+)\s+(pass|FAIL|fail)\s+([\d.]+) s", line):
                part = re.search(rf"=== {re.escape(m[1])} ===\n(.*?)(?=\n=== |\Z)", body, re.DOTALL)
                found = [c for c in (p.search(part[1]) for p in COUNTS) if c] if part else []
                counts = {k: int(v or 0) for k, v in found[0].groupdict().items()} if found else {}
                gates[m[1]] = {"result": m[2].lower(), "seconds": float(m[3]), **counts}
    common.save("e01_checks", {**common.stamp("Report/measurements/e01_checks.py"), "evidence": "automated tests",
                               "exit_codes": codes, "gates": gates, "wall_s": time.perf_counter() - began})
    for name, gate in gates.items():
        print(name, gate)
    return max(codes.values())


if __name__ == "__main__":
    raise SystemExit(main())
