"""What every measurement shares: the stamp of a result file, intervals and percentiles."""

import json
import math
import platform
import subprocess
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
RESULTS = HERE / "results"
#: The branch with the measured code. E2 to E7 and the prices were taken before its three corrections, on
#: main at 1a7fdb6; their result files say so, and the parts they measure are the same on both.
CODE = "fix/nfr-1-5-7"
MACHINE = "Intel Core i5-13400F (16 threads), NVIDIA GeForce RTX 5060, 16 GB RAM, Windows 11 Pro"


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(REPO), *args], text=True, capture_output=True, check=True).stdout.strip()


def stamp(command: str) -> dict:
    """When, on which code and where a number was measured. `product_changes` lists what differs from
    that commit in the measured code itself (platform, ml, sim), the report's own files left out."""
    base = git("merge-base", "HEAD", CODE)
    return {
        "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "command": command,
        "code_commit": base[:7],
        "product_changes": git("diff", "--name-only", base, "--", "platform", "ml", "sim").splitlines(),
        "machine": MACHINE,
        "python": platform.python_version(),
    }


def wilson(good: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    """The 95 % Wilson interval of a proportion."""
    if n == 0:
        return (0.0, 1.0)
    p = good / n
    middle, half = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((middle - half) / (1 + z * z / n), (middle + half) / (1 + z * z / n))


def share(good: int, n: int) -> dict:
    low, high = wilson(good, n)
    return {"good": good, "n": n, "value": good / n if n else None, "low": low, "high": high}


def percentile(values: list[float], q: float) -> float:
    """Linear interpolation between the closest ranks, as NumPy's default."""
    ordered = sorted(values)
    position = (len(ordered) - 1) * q
    below = math.floor(position)
    above = min(below + 1, len(ordered) - 1)
    return ordered[below] + (ordered[above] - ordered[below]) * (position - below)


def spread(values: list[float]) -> dict:
    if not values:
        return {"n": 0}
    return {"n": len(values), "min": min(values), "median": percentile(values, 0.5),
            "p95": percentile(values, 0.95), "max": max(values)}


def save(name: str, data: dict) -> Path:
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / f"{name}.json"
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {path.relative_to(REPO)}", flush=True)
    return path


#: E7: ordinary visits, one vehicle in and the same one out before the next comes.
SINGLE_VISITS = ("honest", "swapped_vehicle", "other_plate", "covered_plate", "bare_plate", "two_plates")


def opening_times(rows: list[dict]) -> dict:
    """E7: the seconds from the photo to the open barrier. Only the ordinary visits count: where one car follows
    another into the same gate within 5 s, the platform waits for a newer photo on purpose, which no lane needs."""
    return {step: [r["seconds"] for r in rows
                   if r["answer"] == "open" and r["step"] == step and r["scenario"] in SINGLE_VISITS]
            for step in ("entry", "exit")}
