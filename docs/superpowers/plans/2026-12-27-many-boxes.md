# One bridge for many boxes, and turns — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One bridge serves the lot's sixty boxes, a silent box costs only its own bay, and neighbouring boxes never measure together.

**Architecture:** `BridgeConfig` is the file; `BridgeConfig.boxes` resolves it into one frozen `BoxConfig` per box, which is what the camera, the tools and the pipeline take. The pipeline keeps a state per box and a heartbeat per MQTT login. The bridge's clock hands out turns as `measure_in_ms` in each reply.

**Tech Stack:** Python 3.12, FastAPI, paho-mqtt 2.2, pydantic 2.14, OpenCV; C11 and ESP-IDF 5.5.3.

**Spec:** `docs/superpowers/specs/2026-12-27-many-boxes-design.md`

## Global Constraints

- `platform/` messages, ACL and `nodes.yaml` do not change. Nothing is installed into `platform/.venv`.
- No secret in a log, an error message or a commit.
- `nodes.fw_version` holds 32 characters; bay codes 16.
- Six turns; a turn is at least 0.3 s, so the period is at least 1.8 s with two or more boxes.
- Silence limits 10 s demo, 25 s saver; repeat 60 s; heartbeat 5 s.
- Firmware logic stays plain C11 with a host test; files under `edge/` are LF.

## Review Focus

1. A box that never spoke since the bridge started: its bay must be UNKNOWN once its login is online (Task 3).
2. The last box of a login goes silent: offline once, not UNKNOWN every minute (Task 3).
3. A box posts with its own token and another box's id: refused, neither box votes (Task 4).
4. A turn that passed while the box read its battery: the next one, never a shot out of turn (Task 5).
5. The bridge restarts often: photos in `recent/` must still be thinned (Task 2).

### Task 1: The configuration of many boxes

**Files:** `box_bridge/config.py`, `box_bridge/turns.py`, `config.example.yaml`, `config.lot.yaml`, `tools/tokens.py`, `.env.example`, `.gitignore`; tests `test_config.py`, `test_turns.py`, `test_lot_config.py`, `test_tokens.py`.

**Produces:**
- `BoxConfig` (frozen): `box_id, slot_code, zone_id, vehicle_class, sonar_node_id, sonar_index, zone_node_id, camera_from, height_mm, polygon, keep_all_photos, mode, data_dir`, the camera limits; properties `threshold_mm`, `turn`.
- `BridgeConfig`: `zones, polygons, mode, measure_s, report_s, mqtt_host, mqtt_port, http_port, data_dir`, the camera limits; `boxes -> tuple[BoxConfig, ...]`, `box(box_id: str | None) -> BoxConfig`, `logins -> tuple[str, ...]`.
- `Secrets.passwords(logins) -> dict[str, str]`; `load_tokens(path, box_ids) -> dict[str, str]`; `TOKENS_FILE = "box-tokens.yaml"`.
- `turns.turn_of(sensor_index) -> int`; `turns.until_turn(now_s, turn, period_s) -> float`; `turns.MIN_PERIOD_S == 1.8`.

- [ ] Tests: every refusal in spec section 3; overrides win; one box needs no `--box`; no two boxes of a row share a turn, facing boxes differ, same turn at least three bays apart; `config.lot.yaml` equals `lot_geometry` and `nodes.yaml`; `tools.tokens` keeps old tokens and prints none.
- [ ] Implement, run, commit.

### Task 2: What is kept

**Files:** `box_bridge/store.py`, `tests/test_store.py`.

**Produces:** `Store(root, keep_all=False)`; `photo(jpeg, at, keep=False) -> Path`; `newest_photos(root) -> list[Path]`; `purge(at) -> int` also empties `recent/` of what is over ten minutes old.

- [ ] Tests: the first photo and one every ten minutes go to `photos/`, a `keep` one too, the rest to `recent/`; ten minutes later those are gone, after a restart as well; `keep_all` puts all in `photos/`; two photos of one second never share a name across the two folders.
- [ ] Implement, run, commit.

### Task 3: The pipeline of many boxes

**Files:** `box_bridge/pipeline.py`, `box_bridge/mqtt.py`, `tests/fakes.py`, `tests/test_pipeline.py`, `tests/test_many_boxes.py`, `tests/test_mqtt.py`.

**Produces:** `Pipeline(config, publisher, detectors: Mapping[str, ChangeDetector], stores: Mapping[str, Store], clock, now)`; `Reply.measure_in_ms: int`; `Publisher.slots(zone_id, message)`; `MqttPublisher(config, passwords, on_reconnect, client_factory)`.

- [ ] Tests: spec section 4's table row by row; two boxes do not share votes, sequence numbers or photo requests; `camera_from: zone_node` publishes nothing for the zone login and opens no client for it; readings go out with QoS 1; a slow detector of one box does not hold up another.
- [ ] Implement, run, commit.

### Task 4: HTTP and the program

**Files:** `box_bridge/server.py`, `box_bridge/__main__.py`, their tests, `test_firmware_body.py`.

**Produces:** `create_app(pipeline, tokens: Mapping[str, str])`, box id to token.

- [ ] Tests: each token opens only its own box (404 otherwise); a missing token file or password ends with exit 2 and names the box or login; every box gets its own detector from its own `references/`.
- [ ] Implement, run, commit.

### Task 5: Turns in the firmware

**Files:** `firmware/components/box_logic/*`, `firmware/main/{app_main,net}.c`, `net.h`, `secrets.example.h`, `host_test/test_box_logic.c`.

**Produces:** `int64_t box_turn_ms(double measure_in_ms, int64_t replied_ms, int period_ms)`, -1 without a usable turn; `int64_t box_next_start_ms(int64_t start_ms, int period_ms, int64_t turn_ms, int64_t now_ms)`, which keeps the phase.

- [ ] Host tests: a turn is followed; NaN, negative or over two periods is ignored; without a reply the phase stays; a passed turn means the next one; a report still goes out every fifth measurement when turns shift by a few ms.
- [ ] Implement, host test, build with `espressif/idf:v5.5.3`, commit.

### Task 6: Tools

**Files:** `tools/{fake_box,fake_lot,calibrate,trial}.py`, their tests, `prepare_stack.py`.

**Produces:** `--box` on every tool; `python -m tools.fake_lot --config … [--stop BOX] [--stop-after S] [--seconds S] [--save-references]`, which ends with how often neighbours measured together.

- [ ] Tests: sixty fake boxes started at random against the real pipeline on a virtual clock, replies delayed by up to 60 ms: no neighbours overlap after the first reply.
- [ ] Implement, run, commit.

### Task 7: The whole lot, once for real, and the README

- [ ] A throwaway compose project with its own `.env`, ports and volumes: 60 bays with a state; one stopped box, one UNKNOWN bay; then `down -v`.
- [ ] README: new config, tokens, `--box`, the lot, photos, turns. `check.py --only lint bridge-tests`, host test, commit.
