# Measurements of the report

Each script writes `results/<name>.json` with the date, the commit, the machine and the sample size. Run from
the repository root. "platform" is `platform/.venv/Scripts/python.exe`, "ml" is `ml/.venv/Scripts/python.exe`
of the main checkout, where the photos and the model files live.

| Step | Python | Command |
|---|---|---|
| E1 | platform | `e01_checks.py` (after `npm ci` in `platform/frontend`) |
| E2–E5 | ml | `e02_e05_recogniser.py plates`, `types`, `colours`, `pairs` |
| A separate platform | platform | `stack.py up --frontend`, at the end `stack.py down` |
| Photos for E7 | ml | `e07_photos.py` |
| E6, E7, E9 | platform | `e06_recogniser_time.py`, `e07_gate.py`, `e09_websocket.py`, one at a time on an idle computer |
| E10, E12 | platform | `e10_restarts.py`; `--start` runs E12 alone, on an idle computer |
| E13 | platform | `e13_silent.py` |
| Screenshots | platform | `shots.py` |
| E8 | platform | `e08_unity.py run` (about 40 minutes a seed), then `e08_unity.py summarise` |
| E14 | any | `e14_upgrade.py` (replays the result of E8 in a second) |
| Check of E8 and E14 | platform | `-m pytest -p no:cacheprovider Report/measurements/test_replay.py` |
| E11 | platform | `e11_storage.py` (reads the live database, writes nothing) |
| Prices | any | `prices.py` |
| Lot picture | platform | `lot_picture.py` (needs the Unity editor) |
| Numbers | any | `make_numbers.py`, `sources.py`, `audit_numbers.py` |
| Charts and plan | ml, platform | `draw_charts.py`, `draw_lot.py` |
| PDF | - | `bash Report/build.sh` |

Photos and frames with plates stay in `.work/`, which Git ignores.

`results/before/` keeps earlier rounds. E8 and E14 from before 2026-12-28 had six nodes of ten sensors over the
bays instead of sixty single boxes: `before/e08_unity_nodes.json`, `before/e14_upgrade_nodes.json`, and their raw
files in `before/raw_nodes/`. `before/e14_upgrade_nodes_by_share.json` is the same replay by today's script, which
also gives the silent time of a bay. Both scripts still read them (`--raw before/raw_nodes`), and `e08_unity.py run
--sonar nodes` repeats such a run.
