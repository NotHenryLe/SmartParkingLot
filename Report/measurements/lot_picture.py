#!/usr/bin/env python3
"""Figure unity-lot.jpg: the simulated lot seen from above, rendered by the Unity editor.

    platform/.venv/Scripts/python.exe Report/measurements/lot_picture.py

Copies unity/LotPicture.cs into the project's editor folder for one batch run and removes it again.
"""

import shutil
import subprocess
import sys

import common
import stack

sys.path.insert(0, str(common.REPO / "platform"))
import check

PROJECT = common.REPO / "sim" / "unity"
VIEW = "22,27,-28,21.5,0,5,43"


def main() -> int:
    view = sys.argv[1] if len(sys.argv) > 1 else VIEW
    script = PROJECT / "Assets" / "SmartParkingSim" / "Editor" / "LotPicture.cs"
    out = common.HERE.parent / "figures" / "unity-lot.jpg"
    log = stack.WORK / "lot-picture.log"
    shutil.copy(common.HERE / "unity" / "LotPicture.cs", script)
    try:
        editor = check.find_unity_editor(check.unity_version())
        code = subprocess.run([str(editor), "-batchmode", "-projectPath", str(PROJECT),
                               "-executeMethod", "SmartParkingSim.EditorTools.LotPicture.Take",
                               "-to", str(out), "-view", view, "-logFile", str(log)],
                              stdin=subprocess.DEVNULL, timeout=600, check=False).returncode
    finally:
        script.unlink(missing_ok=True)
        script.with_suffix(".cs.meta").unlink(missing_ok=True)
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        if "[report]" in line or "error CS" in line:
            print(line)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
