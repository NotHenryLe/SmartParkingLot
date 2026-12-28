#!/usr/bin/env python3
"""Where each design number of the report stands in the code: checks them all and writes Report/SOURCES.md.

    python Report/measurements/sources.py

Every row names a number as the report states it and a pattern that must match exactly one line of the file at
the measured commit. A number that has changed in the code, or a pattern that matches twice, stops the script.
"""

import re
import subprocess
import sys

import common

COMMIT = "c1c8819"
#: The box over a bay came into main after the measurements, with one bridge for all boxes.
BOX_COMMIT, BOX = "87a3f63", "edge/ceiling_box/"
#: The simulator with single boxes, which E8 and E14 were measured with.
SIM_COMMIT, SIM = "5dcd4f7", "sim/unity/"
CONFIG = "platform/backend/app/config.py"
RULES = "platform/backend/app/services/session_rules.py"
RECOGNITION = "platform/shared/sp_schemas/sp_schemas/recognition.py"
PIPELINE = "platform/recognizer/spl_recognizer/pipeline.py"
COLOUR = "platform/recognizer/spl_recognizer/colour.py"
UNITY = "sim/unity/Assets/SmartParkingSim/Runtime/Core/SimConfig.cs"
LOT = "platform/backend/scripts/lot_geometry.py"
SENSORS = "platform/backend/scripts/sensor_geometry.py"
MANIFEST = "platform/recognizer/models/manifest.json"
FIRST = "platform/backend/alembic/versions/0001_initial.py"

ROWS = [
    # (what the report says, value, file, pattern)
    ("Tap waits for a photo being read", "5 s", CONFIG, r"gate_analysis_timeout_s: float = 5\.0"),
    ("Tap waits for a photo not yet arrived", "5 s", CONFIG, r"gate_capture_grace_s: float = 5\.0"),
    ("All waits of a tap together", "20 s", "platform/backend/app/services/gate_taps.py", r"^TAP_WAIT_MAX_S = 20\.0"),
    ("Same plate again counts as the previous vehicle", "30 s", RULES, r"^PREVIOUS_VEHICLE_S = 30$"),
    ("Recogniser timeout", "30 s", CONFIG, r"recognizer_timeout_s: float = 30\.0"),
    ("A photo without a card expires", "60 s", CONFIG, r"pending_session_timeout_s: int = Field\(default=60"),
    ("Barrier closes by itself", "15 s", CONFIG, r"barrier_auto_close_s: int = Field\(default=15"),
    ("Bay link window, from", "5 s", CONFIG, r"link_window_min_s: int = Field\(default=5,"),
    ("Bay link window, to", "120 s", CONFIG, r"link_window_max_s: int = Field\(default=120,"),
    ("Memory for message numbers", "10 min", CONFIG, r"dedupe_ttl_s: int = Field\(default=600,"),
    ("Board turns grey", "30 s", CONFIG, r"board_stale_after_s: int = Field\(default=30,"),
    ("Database lock timeout", "5 s", CONFIG, r"db_lock_timeout_ms: int = Field\(default=5000,"),
    ("Photos kept", "30 days", CONFIG, r"media_retention_days: int = 30$"),
    ("Device offline after silence", "18 s", CONFIG, r"^        default=18,$"),
    ("Plate text: unreadable, unsure below", "0.70", RECOGNITION, r"plate_read: Unit = 0\.70"),
    ("Plate text: sure from", "0.85", RECOGNITION, r"plate_high: Unit = 0\.85"),
    ("Plate width, warn", "100 px", RECOGNITION, r"plate_width_warn_px: NonNeg = 100$"),
    ("Plate width, fail", "60 px", RECOGNITION, r"plate_width_fail_px: NonNeg = 60$"),
    ("Sharpness, warn", "750", RECOGNITION, r"sharpness_warn: NonNeg = 750$"),
    ("Sharpness, fail", "300", RECOGNITION, r"sharpness_fail: NonNeg = 300$"),
    ("Brightness, warn", "0.40", RECOGNITION, r"dark_warn: Unit = 0\.40"),
    ("Brightness, fail", "0.25", RECOGNITION, r"dark_fail: Unit = 0\.25"),
    ("Blown-out pixels, warn", "0.35", RECOGNITION, r"overexposed_warn: Unit = 0\.35"),
    ("Blown-out pixels, fail", "0.60", RECOGNITION, r"overexposed_fail: Unit = 0\.60"),
    ("Tilt, warn", "10 degrees", RECOGNITION, r"tilt_warn_deg: NonNeg = 10$"),
    ("Tilt, fail, one line", "20 degrees", RECOGNITION, r"tilt_fail_deg: NonNeg = 20$"),
    ("Tilt, fail, two lines", "15 degrees", RECOGNITION, r"tilt_fail_deg_double: NonNeg = 15$"),
    ("Similarity that holds a car, below", "0.70", RECOGNITION, r"appearance_low: Unit = 0\.70"),
    ("Similarity that counts as the same, from", "0.90", RECOGNITION, r"appearance_high: Unit = 0\.90"),
    ("Motorbikes held for low similarity", "off", RECOGNITION, r"motorbike_similarity_hold: bool = False"),
    ("Truck kept unless pickup or van is sure", "0.85", PIPELINE, r"^TRUCK_KEEP_P = 0\.85"),
    ("Detection runs on a copy with long side", "1920 px", PIPELINE, r"^WORKING_LONG_SIDE = 1920"),
    ("Two plate rows from a gap of", "0.5 character heights", "platform/recognizer/spl_recognizer/plate_text.py",
     r"^ROW_GAP = 0\.5"),
    ("Clusters of the colour step", "3", COLOUR, r"k: int = 3, extreme_share"),
    ("Embedding length", "768", MANIFEST, r"image_embeds \[N, 768\]"),
    ("Body type is `other` below", "0.85", MANIFEST, r'^        "other_threshold": 0\.8548'),
    ("Bay occupied from", "0.45", UNITY, r"tOccupied = 0\.45f"),
    ("Bay free up to", "0.25", UNITY, r"tFree = 0\.25f"),
    ("Camera reading every", "2 s", UNITY, r"zoneTickS = 2f"),
    ("Agreeing readings", "2", UNITY, r"confirmN = 2;"),
    ("Out of", "3", UNITY, r"confirmM = 3;"),
    ("Bay state repeated every", "60 s", UNITY, r"keepAliveS = 60f"),
    ("Heartbeat every", "5 s", UNITY, r"heartbeatS = 5f"),
    ("Simulated sound cone", "30 degrees", UNITY, r"sonarBeamAngleDeg = 30f"),
    ("Time between pulses", "60 ms", UNITY, r"sonarPingIntervalS = 0\.06f"),
    ("Simulated box: pulses of a measurement", "5", UNITY, r"boxPings = 5;"),
    ("Simulated box: between two measurements", "2 s", UNITY, r"boxPeriodS = 2f"),
    ("Simulated box: given up after", "10 s", UNITY, r"boxSilenceLimitS = 10f"),
    ("Simulated box: silent for this share of the time", "1/70", UNITY, r"boxSilentShare = 1f / 70f"),
    ("Simulated box: shortest silence", "40 s", UNITY, r"boxSilentForMinS = 40f"),
    ("Simulated box: longest silence", "70 s", UNITY, r"boxSilentForMaxS = 70f"),
    ("Lost echoes", "2 %", UNITY, r"sonarDropoutProbability = 0\.02f"),
    ("Margin of the distance rule", "0.5 m", UNITY, r"sonarOccupiedMargin = 0\.5f"),
    ("Shortest silence of a node", "40 s", UNITY, r"dropoutForMinS = 40f"),
    ("Longest silence of a node", "70 s", UNITY, r"dropoutForMaxS = 70f"),
    ("Sensor height", "2.4 m", SENSORS, r"^SONAR_HEIGHT = 2\.4"),
    ("Camera height over motorbikes", "4.5 m", SENSORS, r"^NADIR_HEIGHT = 4\.5"),
    ("Camera height over cars", "5.5 m", SENSORS, r'"C1": \(\(36\.0, 5\.5'),
    ("Events of bays kept", "1 year", FIRST, None),
    ("Events of bays compressed after", "7 days", "platform/backend/alembic/versions/0010_compress_slot_events.py",
     r"^COMPRESS_AFTER_DAYS = 7"),
    ("Messages the broker keeps for a client", "1,000", "platform/mosquitto/mosquitto.conf",
     r"^max_queued_messages 1000"),
    ("Box: pulses of a measurement", "5", BOX + "firmware/main/app_main.c", r"^#define SAMPLES 5$"),
    ("Box: between two pulses", "60 ms", BOX + "firmware/main/sonar.c", r"^#define PING_EVERY_MS 60$"),
    ("Box: between two measurements", "2 s", BOX + "bridge/box_bridge/config.py", r"measure_s: float = Field\(default=2\.0"),
    ("Box: nearer than the floor by", "0.5 m", BOX + "bridge/box_bridge/config.py", r"^VEHICLE_CLEARANCE_MM = 500$"),
    ("Box: votes that must agree", "2", BOX + "bridge/box_bridge/voting.py", r"^NEEDED = 2$"),
    ("Box: votes looked at", "3", BOX + "bridge/box_bridge/voting.py", r"^WINDOW = 3$"),
    ("Box: turns in a period", "6", BOX + "bridge/box_bridge/turns.py", r"^TURNS = 6$"),
    ("Box: turns between the rows of a finger", "3", BOX + "bridge/box_bridge/turns.py", r"return \(place \+ 3 \* row\) % TURNS$"),
    ("Requirements: functional, non-functional, constraints", "104, 12, 7", "docs/02-requirements.md", None),
]


def show(path: str) -> list[str]:
    commit = BOX_COMMIT if path.startswith(BOX) else SIM_COMMIT if path.startswith(SIM) else COMMIT
    return subprocess.run(["git", "show", f"{commit}:{path}"], cwd=common.REPO, text=True, capture_output=True,
                          encoding="utf-8", check=True).stdout.splitlines()


def main() -> int:
    files, out, wrong = {}, [], []
    for what, value, path, pattern in ROWS:
        lines = files.setdefault(path, show(path))
        if path == FIRST:
            at = [n for n, line in enumerate(lines, 1) if "slot_events" in line and "365" in line]
        elif path == "docs/02-requirements.md":
            ids = [re.match(r"\| ((FR|NFR|CON)-[\d.]+) \|", line) for line in lines]
            kinds = [m[2] for m in ids if m]
            assert tuple(kinds.count(k) for k in ("FR", "NFR", "CON")) == (104, 12, 7), kinds.__len__()
            at = [next(n for n, m in enumerate(ids, 1) if m)]
        else:
            at = [n for n, line in enumerate(lines, 1) if re.search(pattern, line)]
        if len(at) != 1:
            wrong.append(f"{what}: {path} matches {at}")
            continue
        out.append(f"| {what} | {value} | `{path}:{at[0]}` |")
    if wrong:
        sys.exit("\n".join(wrong))
    migrations = [f for f in subprocess.run(["git", "ls-tree", "--name-only", COMMIT, "platform/backend/alembic/versions/"],
                                            cwd=common.REPO, text=True, capture_output=True, check=True).stdout.split()
                  if re.search(r"/\d{4}_\w+\.py$", f)]
    out.append(f"| Database migrations | {len(migrations)} | `platform/backend/alembic/versions/` |")
    text = f"""# Sources of the numbers in the report

Written by `measurements/sources.py`; do not edit. Three kinds of number stand in the report:

- **Measured numbers** come from `measurements/results/*.json` through `numbers.tex`, whose comments name the file.
- **Design numbers** are listed here with the line that sets them, at commit `{COMMIT}`;
  those of the box (`{BOX}`) at `{BOX_COMMIT}` and those of the simulator (`{SIM}`) at `{SIM_COMMIT}`, both later.
- **Numbers from the literature** stand beside their citation. Each source was opened again on 26 December 2026,
  those on the accuracy of occupancy networks on 27 December.

| Number | Value | Line |
|---|---|---|
""" + "\n".join(out) + "\n"
    (common.HERE.parent / "SOURCES.md").write_text(text, encoding="utf-8", newline="\n")
    print(f"{len(out)} design numbers, all found once")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
