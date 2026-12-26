#!/usr/bin/env python3
"""Counts that are read, not measured: the size of each part of the code, and the training photos.

    python Report/measurements/e00_facts.py
"""

import csv
import io
import json
import subprocess
import tarfile
from collections import Counter
from pathlib import Path

import common

#: folder, what counts as its program, language and framework, task
PARTS = [
    ("platform/shared/sp_schemas/sp_schemas", ".py", "Python, Pydantic", "The messages and the plate rules, shared by all parts"),
    ("platform/backend/app", ".py", "Python, FastAPI", "Gate and session logic, storage, API, live updates"),
    ("platform/recognizer/spl_recognizer", ".py", "Python, ONNX Runtime", "Reading one photo"),
    ("platform/frontend/src", (".ts", ".tsx"), "TypeScript, Next.js", "Dashboard and public board"),
    ("platform/sim", ".py", "Python", "Simple traffic generator without graphics"),
    ("sim/unity/Assets", ".cs", "C\\#, Unity 6", "The simulated lot"),
    ("ml/spl_ml", ".py", "Python, PyTorch", "Training and evaluation of the networks"),
]
GENERATED = ("api.d.ts", ".generated.cs")


def main() -> int:
    commit = common.git("merge-base", "HEAD", "main")
    archive = subprocess.run(["git", "-C", str(common.REPO), "archive", commit, "platform", "sim/unity/Assets", "ml"],
                             capture_output=True, check=True).stdout
    code, tests = {folder: [0, 0] for folder, *_ in PARTS}, [0, 0]
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        for member in tar:
            path = member.name
            if not member.isfile() or not path.endswith((".py", ".ts", ".tsx", ".cs", ".mjs")):
                continue
            lines = tar.extractfile(member).read().count(b"\n")
            if "/tests/" in path.lower():
                tests[0] += 1
                tests[1] += lines
                continue
            for folder, extension, *_ in PARTS:
                if path.startswith(folder + "/") and path.endswith(extension) and not path.endswith(GENERATED):
                    code[folder][0] += 1
                    code[folder][1] += lines
    main_checkout = Path(common.git("rev-parse", "--path-format=absolute", "--git-common-dir")).parent
    with (main_checkout / "ml/data/body_type/manifest.csv").open(encoding="utf-8", newline="") as file:
        types = Counter(row["split"] for row in csv.DictReader(file))
    data = {
        **common.stamp("e00_facts.py"), "evidence": "counted in the repository",
        "code": [{"folder": folder, "language": language, "task": task, "files": code[folder][0],
                  "lines": code[folder][1]} for folder, _, language, task in PARTS],
        "tests": {"files": tests[0], "lines": tests[1]}, "body_type_photos": dict(types),
    }
    common.save("e00_facts", data)
    print(json.dumps(data, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
