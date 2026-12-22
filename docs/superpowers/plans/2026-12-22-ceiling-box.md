# Hộp trần báo ô đỗ — Kế hoạch thực hiện

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Một hộp ESP32-CAM và siêu âm, chạy pin, báo đúng trạng thái ô C1-1 lên dashboard của một stack riêng, với hai nguồn camera và siêu âm tách biệt.

**Architecture:** Firmware chỉ đo, chụp và gửi HTTP. Cầu nối Python trên PC bỏ phiếu riêng cho từng nguồn, rồi gửi MQTT dưới hai tài khoản `sonar-c1` và `zone-c-1`. Nền tảng chạy trong stack `spl-box` từ một git worktree riêng, không sửa backend, `sp_schemas` hay ACL.

**Tech Stack:** Python 3.12+, FastAPI, paho-mqtt 2.2, OpenCV, pydantic; ESP-IDF 5.5.3, `espressif/esp32-camera` 2.2; Docker Compose.

**Spec:** `docs/superpowers/specs/2026-12-22-ceiling-box-design.md` (bản 2)

## Ai làm gì

| Task | Người làm | Cần phần cứng? |
|---|---|---|
| 1–8 | Claude | Không |
| 9 | Bạn, Claude hướng dẫn và đọc số liệu | Có |

Task 1–8 xong là có toàn bộ phần mềm và một **hộp giả** chạy được với dashboard. Có thể mua linh kiện (spec mục 5) song song.

## Global Constraints

- Làm trong worktree `D:/SmartParkingLot/.claude/worktrees/ceiling-box`, nhánh `feat/ceiling-box`, tách từ `main`. Không commit lên `main`, không push. Không đụng hai tệp `Report/` đang staged ở checkout chính.
- Không sửa gì trong `platform/backend`, `platform/shared`, `platform/mosquitto`, `platform/frontend`, `platform/nodes.yaml`.
- Mọi lệnh compose phải có `-p spl-box` và `-f` là đường dẫn tuyệt đối tới worktree. Không bao giờ chạy lệnh compose với project `smartparkinglot`.
- Stack `spl-box`: MQTT 1893, Postgres 5442, backend 8100, frontend 3100. Cầu nối nghe cổng 8090. Không bật `mock`, không bật Unity.
- Ô C1-1, khu 6, `sonar-c1` chỉ số 0, `zone-c-1`. Mọi bản tin có `sim=false`.
- Ngưỡng siêu âm: `H − 500 mm`; mẫu hợp lệ 50–4000 mm; dưới 3 mẫu hợp lệ là "không có tiếng dội".
- Vùng chết của camera: `fill_ratio` ≤ 0,25 là trống, ≥ 0,45 là có xe.
- Nhịp: đo 2 s, báo 10 s (tiết kiệm), nhịp báo node 5 s, gửi lại trạng thái 60 s. Mất liên lạc: 10 s (demo), 25 s (tiết kiệm).
- Nhánh camera không được đọc bất kỳ giá trị nào của nhánh siêu âm, và ngược lại.
- Python: ruff theo cấu hình của `platform/recognizer` (dòng 100, `py312`, `E,F,I,UP,B`). Chạy bằng `D:/SmartParkingLot/platform/.venv/Scripts/python.exe`.
- Mật khẩu Wi-Fi, token và mật khẩu MQTT chỉ nằm trong tệp ngoài git. Mật khẩu Wi-Fi do bạn tự nhập.
- Mỗi commit kết thúc bằng đúng dòng `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`.

## Review Focus

Năm tình huống spec chỉ ngầm nói tới, dễ làm hỏng demo nhất. Mỗi dòng có test ở task ghi trong ngoặc.

1. Broker khởi động lại khi hộp vẫn khỏe: ô có thể đã về `UNKNOWN` vì LWT hoặc vì quá hạn 18 s, nên cầu nối phải gửi lại nhịp báo và trạng thái ngay khi nối lại, không đợi 60 s (Task 3).
2. Hộp khởi động lại, `seq` về 0: phải nhận tiếp, không coi là bản tin trùng (Task 3).
3. Cầu nối khởi động lại khi hộp ở chế độ tiết kiệm: camera không được im tới 10 phút, cầu nối phải xin ảnh ngay (Task 3 và 6).
4. Ảnh hỏng hoặc bị cắt giữa chừng: camera bỏ phiếu `UNKNOWN`, siêu âm trong cùng bản tin vẫn được xử lý (Task 2 và 3).
5. Mất Wi-Fi đúng lúc xe vào: khi có mạng lại, hộp phải gửi đủ ba bản tin kèm ảnh của trạng thái hiện tại (Task 6).

## Quyết định thêm khi lập kế hoạch

1. **Trả lời của cầu nối có thêm hai trường**: `threshold_mm` (ngưỡng thô cho firmware, để đổi H không phải nạp lại) và `want_photo` (cầu nối chưa có trạng thái camera, xin ba ảnh). Spec mục 6 được sửa theo.
2. **Mỗi node một kết nối MQTT** để mỗi node có LWT riêng. Khi mất kết nối, bản tin bị bỏ chứ không xếp hàng, vì bản tin cũ gửi muộn là trạng thái sai.
3. **Không dùng `scripts.seed`** cho stack này, kể cả `--days 0`: nó vẫn sinh lượt gửi giả với `sim=false`. Dùng `prepare_stack.py`, chỉ tạo khu, ô và node.
4. **Dịch firmware trong Docker** `espressif/idf:v5.5.3` (tải lần đầu khoảng 4,7 GB). Nạp bằng `esptool` trên Windows, vì Docker không thấy cổng COM.
5. **So ảnh theo từng ô vuông 16 px bằng tương quan chuẩn hóa.** Đã thử trên ảnh JPEG giả lập 640×480: ô trống và người đi ngang 0–0,05; xe trắng, xám, đen 0,73–0,79. Ngưỡng phải chỉnh lại bằng ảnh thật ở Task 9.
6. **Bước 2 của camera** (phân loại bằng `image_encoder`) không nằm trong kế hoạch này, vì cần ít nhất 200 ảnh thật. Task 3 lưu sẵn ảnh cho việc đó.

## Cấu trúc tệp

```
edge/ceiling_box/
  README.md                     nối dây, nạp, hiệu chuẩn, các bước đo
  prepare_stack.py              tạo khu, ô, node trong stack spl-box
  bridge/
    pyproject.toml, config.example.yaml, .env.example
    box_bridge/
      config.py                 cấu hình và bí mật
      sonar.py                  5 mẫu -> một phiếu
      voting.py                 2 trong 3 phiếu
      camera.py                 ảnh -> một phiếu và fill_ratio
      pipeline.py               hai nhánh, mất liên lạc, gửi lại
      mqtt.py                   hai kết nối MQTT có LWT
      store.py                  lưu ảnh, ghi events.csv
      server.py                 POST /box/v1/report
      __main__.py               ghép và chạy
    tools/fake_box.py           hộp giả
    tools/calibrate.py          chụp nền, vẽ thử đa giác
    tools/trial.py              ghi lượt thử, tính độ chính xác và p95
    tests/
  firmware/
    CMakeLists.txt, sdkconfig.defaults
    components/box_logic/       C thuần: trung vị, lịch gửi, multipart
    host_test/test_box_logic.c  chạy trên PC, không cần bo
    main/                       app_main, sonar, camera, battery, net, board.h
```

---

### Task 1: Khung cầu nối, cấu hình, nhánh siêu âm và bỏ phiếu

**Files:**
- Create: `edge/ceiling_box/bridge/{pyproject.toml,config.example.yaml,.env.example}`
- Create: `edge/ceiling_box/bridge/box_bridge/{__init__,config,sonar,voting}.py`
- Test: `edge/ceiling_box/bridge/tests/{test_config,test_sonar,test_voting}.py`
- Modify: `platform/check.py`, `.github/workflows/contract.yml`, `platform/README.md:123-140`, `.gitignore`, `.gitattributes`

**Interfaces:**
- Produces:
  - `BridgeConfig` (pydantic, `extra="forbid"`): `box_id="box-1"`, `slot_code="C1-1"`, `zone_id=6`, `sonar_node_id="sonar-c1"`, `sonar_index=0`, `zone_node_id="zone-c-1"`, `height_mm: int` (2000–4000), `polygon: list[tuple[float, float]]` (≥ 3 điểm, mỗi tọa độ 0–1), `t_free=0.25`, `t_occupied=0.45`, `min_brightness=20.0`, `max_brightness=235.0`, `min_sharpness=10.0`, `mode: Literal["demo", "saver"]="demo"`, `measure_s=2.0`, `report_s=10.0`, `mqtt_host="127.0.0.1"`, `mqtt_port=1893`, `http_port=8090`, `data_dir: Path`; thuộc tính `threshold_mm -> int`
  - `Secrets` (pydantic-settings, đọc `.env`): `box_token` (≥ 16 ký tự), `mqtt_password_sonar`, `mqtt_password_zone`
  - `load_config(path: Path) -> BridgeConfig`
  - `sonar_vote(samples_mm: Sequence[int | None], threshold_mm: int) -> SonarReading`, với `SonarReading(vote: SlotState, distance_mm: int)`
  - `MajorityVoter(unknown_needs: int)`; `.vote(state: SlotState | None) -> bool` (True khi trạng thái xác nhận vừa đổi), `.state: SlotState | None`, `.reset()`

- [ ] **Step 1: Tạo worktree và đưa spec, kế hoạch vào nhánh**

Dùng superpowers:using-git-worktrees. Chép ba tệp `docs/superpowers/specs/2026-12-22-ceiling-box-*` và `docs/superpowers/plans/2026-12-22-ceiling-box.md` từ checkout chính sang, commit `docs: the ceiling box's design and plan`.

- [ ] **Step 2: Viết test thất bại**

```python
# test_sonar.py
T = 2100
@pytest.mark.parametrize("samples, vote, mm", [
    ([2600, 2598, 2601, 2599, 2600], SlotState.FREE, 2600),
    ([1150, 1148, 1152, 1150, 1149], SlotState.OCCUPIED, 1150),
    ([1150, None, 1152, None, 1149], SlotState.OCCUPIED, 1150),   # 3 mẫu là đủ
    ([1150, None, 1152, None, None], SlotState.UNKNOWN, 0),       # 2 mẫu thì không
    ([None] * 5, SlotState.UNKNOWN, 0),                           # im lặng không phải là trống
    ([10, 4500, 2600, 2600, 2600], SlotState.FREE, 2600),         # bỏ mẫu ngoài 50-4000
    ([2100] * 5, SlotState.FREE, 2100),                           # đúng ngưỡng là trống
])
def test_sonar_vote(samples, vote, mm):
    assert sonar_vote(samples, T) == SonarReading(vote, mm)

# test_voting.py
F, O, U = SlotState.FREE, SlotState.OCCUPIED, SlotState.UNKNOWN
def test_two_of_three_confirms():
    v = MajorityVoter(unknown_needs=3)
    assert [v.vote(s) for s in (F, F, O, F, O, O)] == [False, True, False, False, True, False]
    assert v.state is O
def test_unknown_needs_three_for_sonar_and_two_for_camera():
    sonar, camera = MajorityVoter(3), MajorityVoter(2)
    for v in (sonar, camera):
        v.vote(F); v.vote(F); v.vote(U); v.vote(U)
    assert (sonar.state, camera.state) == (F, U)
    sonar.vote(U)
    assert sonar.state is U
def test_abstaining_keeps_the_state():
    v = MajorityVoter(2); v.vote(O); v.vote(O)
    assert [v.vote(None) for _ in range(5)] == [False] * 5 and v.state is O
def test_reset_forgets_everything():
    v = MajorityVoter(2); v.vote(O); v.vote(O); v.reset()
    assert v.state is None and v.vote(O) is False
```

Dãy `(F, F, O, F, O, O)` cho `O` ở phiếu thứ năm, vì ba phiếu gần nhất là `O, F, O`. `test_config.py`: `height_mm=2600` cho `threshold_mm == 2100`; khóa lạ, đa giác 2 điểm, tọa độ 1.2 và token 8 ký tự đều gây `ValidationError`; `config.example.yaml` nạp được.

- [ ] **Step 3: Chạy test, thấy thất bại**

Run (trong `bridge/`, `PYTHONPATH` gồm `bridge` và `platform/shared/sp_schemas` của worktree): `python -m pytest tests -q`
Expected: FAIL, `ModuleNotFoundError: box_bridge`

- [ ] **Step 4: Viết `config.py`, `sonar.py`, `voting.py` và `pyproject.toml`**

`pyproject.toml` theo mẫu `platform/recognizer/pyproject.toml`, tên `spl-ceiling-box-bridge`, cùng các khoảng phiên bản cho numpy, opencv-python-headless, pydantic, fastapi, starlette, uvicorn, python-multipart, pyyaml, pydantic-settings, httpx; thêm `paho-mqtt>=2.2,<2.3`; extra `dev`: pytest, httpx2, ruff. `.gitignore` thêm `edge/ceiling_box/data/`, `edge/ceiling_box/bridge/{.env,config.yaml}`, `edge/ceiling_box/firmware/{build,managed_components}/`, `edge/ceiling_box/firmware/sdkconfig`, `edge/ceiling_box/firmware/main/secrets.h`. `.gitattributes` thêm `edge/** text=auto eol=lf`.

- [ ] **Step 5: Chạy test, thấy qua** — cùng lệnh; Expected: PASS

- [ ] **Step 6: Thêm cổng kiểm tra `bridge-tests`**

Trong `check.py`: hằng `BRIDGE = REPO / "edge" / "ceiling_box" / "bridge"`; gate `bridge-tests` đứng sau `recognizer-tests`, chạy `pytest_command("tests")` với `python_env(BRIDGE, SP_SCHEMAS)`, nằm trong `PYTHON_GATES`, và cần các mô-đun `numpy, cv2, fastapi, python_multipart, httpx2, paho, pydantic_settings`; `gate_lint` quét thêm `REPO / "edge"`. Sửa docstring và README từ "ten gates" thành "eleven gates", thêm một dòng vào bảng. CI: job `bridge-tests` theo mẫu `recognizer-tests`, job lint quét thêm `edge`.

Run: `python platform/check.py --only lint,bridge-tests`
Expected: cả hai `pass`

- [ ] **Step 7: Commit** — `feat: the ceiling box bridge's config, sonar vote and majority rule`

---

### Task 2: Nhánh camera — phát hiện thay đổi so với ô trống

**Files:**
- Create: `edge/ceiling_box/bridge/box_bridge/camera.py`
- Test: `edge/ceiling_box/bridge/tests/{test_camera.py,scenes.py}`

**Interfaces:**
- Consumes: `BridgeConfig`
- Produces:
  - `CameraReading(vote: SlotState | None, fill_ratio: float | None, reason: str)`; `reason` là một trong `ok, dead_zone, unreadable, too_dark, too_bright, blurred`; `vote=None` chỉ khi `dead_zone`
  - `ChangeDetector(references: Sequence[np.ndarray], config: BridgeConfig)`; `.observe(jpeg: bytes) -> CameraReading`
  - `load_references(folder: Path) -> list[np.ndarray]` (ảnh xám `*.jpg`, thư mục trống hoặc không có thì trả `[]`)
  - `scenes.py` (test và hộp giả dùng chung): `empty(gain=1.0, shadow=False)`, `car(level)`, `person()`, `dark()` trả ảnh xám 640×480; `jpeg(image) -> bytes`

- [ ] **Step 1: Viết test thất bại**

```python
REFS = [scenes.empty(1.0), scenes.empty(0.6), scenes.empty(1.4)]

@pytest.mark.parametrize("image", [
    scenes.empty(), scenes.empty(0.45), scenes.empty(1.6), scenes.empty(shadow=True), scenes.person(),
])
def test_empty_bay_and_a_passer_by_read_free(detector, image):
    r = detector.observe(scenes.jpeg(image))
    assert r.vote is SlotState.FREE and r.fill_ratio <= 0.15

@pytest.mark.parametrize("level", [25, 110, 210])     # đen, cùng màu sàn, trắng
def test_a_car_reads_occupied(detector, level):
    r = detector.observe(scenes.jpeg(scenes.car(level)))
    assert r.vote is SlotState.OCCUPIED and r.fill_ratio >= 0.55

@pytest.mark.parametrize("data, reason", [
    (scenes.jpeg(scenes.dark()), "too_dark"),
    (scenes.jpeg(np.full((480, 640), 250, np.uint8)), "too_bright"),
    (scenes.jpeg(np.full((480, 640), 90, np.uint8)), "blurred"),        # ống kính bị che
    (b"", "unreadable"), (b"not a jpeg", "unreadable"),
    (scenes.jpeg(scenes.empty())[:400], "unreadable"),                  # ảnh bị cắt giữa chừng
])
def test_an_unusable_photo_says_unknown_and_why(detector, data, reason):
    assert detector.observe(data) == CameraReading(SlotState.UNKNOWN, None, reason)

def test_the_dead_zone_abstains(detector, monkeypatch):
    monkeypatch.setattr(detector, "_fill_ratio", lambda image: 0.35)
    assert detector.observe(scenes.jpeg(scenes.empty())) == CameraReading(None, 0.35, "dead_zone")

def test_change_outside_the_polygon_is_ignored(config):
    left = config.model_copy(update={"polygon": [(0, 0), (0.05, 0), (0.05, 1), (0, 1)]})
    r = ChangeDetector(REFS, left).observe(scenes.jpeg(scenes.car(210)))   # xe bắt đầu từ x = 0,1
    assert r.vote is SlotState.FREE

def test_no_references_is_refused(config):
    with pytest.raises(ValueError, match="reference"):
        ChangeDetector([], config)
```

- [ ] **Step 2: Chạy, thấy thất bại** — `python -m pytest tests/test_camera.py -q`; Expected: FAIL, không có `box_bridge.camera`

- [ ] **Step 3: Viết `camera.py` và `scenes.py`**

Ảnh JPEG thiếu dấu kết thúc `FF D9` là `unreadable`, vì OpenCV vẫn giải mã được ảnh cụt. Thứ tự kiểm tra: đọc được → độ sáng trung bình trong đa giác → độ nét (phương sai Laplacian toàn ảnh) → tỉ lệ thay đổi. Kiểm tra độ sáng trước độ nét, để ảnh tắt đèn báo `too_dark`.

Tỉ lệ thay đổi, đã thử (320×240, ô 16 px):

```python
def _normalised(image, mask):            # một lần cho ảnh, một lần cho mỗi ảnh nền
    p = cv2.GaussianBlur(cv2.resize(image, (320, 240), interpolation=cv2.INTER_AREA), (5, 5), 0)
    p = p.astype(np.float32)
    return p * (128 / max(float(np.median(p[mask > 0])), 1.0))

# với a, b là các ô 16x16 của ảnh và ảnh nền; m là các ô nằm ít nhất một nửa trong đa giác
ncc = mean((a - a.mean) * (b - b.mean)) / max(a.std * b.std, 1e-6)
changed = where(maximum(a.std, b.std) >= 4, ncc < 0.5, abs(a.mean - b.mean) > 25)
fill_ratio = min(changed[m].mean() for each reference)
```

`scenes.py`: sàn là nhiễu Gauss làm mờ sigma 6, độ lệch 8 quanh mức 110, hạt giống cố định, kèm một vạch sáng dọc; xe là mảng phẳng phủ x từ 0,1 đến 0,94 và y từ 0,17 tới đáy, có một đường kính chắn gió; người là hình elip bán trục 64×52 px. Mọi ảnh cộng nhiễu sigma 3 với hạt giống khác nhau.

- [ ] **Step 4: Chạy, thấy qua** — cùng lệnh; Expected: PASS. Nếu một ngưỡng test không đạt, sửa thuật toán hoặc cảnh giả rồi ghi lý do; không nới `t_free`, `t_occupied`.

- [ ] **Step 5: Commit** — `feat: the camera branch votes on change against empty-bay references`

---

### Task 3: Luồng xử lý — hai nhánh độc lập, mất liên lạc, gửi lại

**Files:**
- Create: `edge/ceiling_box/bridge/box_bridge/{pipeline,store}.py`
- Test: `edge/ceiling_box/bridge/tests/{test_pipeline,test_store,fakes}.py`

**Interfaces:**
- Consumes: Task 1, Task 2
- Produces:
  - `Report(box_id, seq, mode, samples_mm, battery_mv, rssi, uptime_s, fw_version, photo: bytes | None)` (dataclass đóng băng)
  - `Reply(mode, measure_s, report_s, threshold_mm, want_photo)` (pydantic)
  - `Publisher` (Protocol): `health(node_id: str, message: NodeHealth) -> None`, `readings(message: SensorReadings) -> None`, `slots(message: ZoneSlots) -> None`
  - `Pipeline(config, publisher, detector: ChangeDetector | None, store: Store, clock: Callable[[], float], now: Callable[[], datetime])`; `.handle(report) -> Reply`, `.tick() -> None`, `.reconnected(node_id: str) -> None`
  - `Store(root: Path)`; `.photo(jpeg, at) -> Path`, `.event(at, source: Source, state, value: float | None)`, `.purge(at) -> int`. Cột của `events.csv`: `ts,source,state,value`, `ts` là ISO 8601 UTC

- [ ] **Step 1: Viết test thất bại** (`fakes.py` có `FakePublisher` ghi lại bản tin và `FakeClock`)

```python
def test_two_reports_confirm_and_publish_both_sources(box):
    box.report(CAR_MM, photo=CAR); assert box.states() == []
    box.advance(2); box.report(CAR_MM, photo=CAR)
    assert box.states() == [("sonar-c1", "occupied", 1150), ("zone-c-1", "occupied", ANY)]
    sensor, zone = box.published.readings[-1], box.published.slots[-1]
    assert (sensor.sim, sensor.readings[0].slot_id, sensor.readings[0].sensor_index) == (False, "C1-1", 0)
    assert (zone.source, zone.slots[0].slot_id, zone.sim) == (Source.CAMERA, "C1-1", False)

def test_the_branches_do_not_copy_each_other(box):
    box.settle(CAR_MM, photo=EMPTY)
    assert box.last("sonar-c1") == "occupied" and box.last("zone-c-1") == "free"

def test_a_confirmed_state_is_repeated_every_60_s_and_not_before(box):
    box.settle(EMPTY_MM, photo=EMPTY); n = len(box.states())
    box.keep_reporting(58); assert len(box.states()) == n
    box.keep_reporting(4); assert len(box.states()) == n + 2

def test_heartbeats_every_5_s_only_while_the_box_is_heard(box):
    box.tick(); assert box.health() == []                      # chưa nghe hộp thì node không online
    box.settle(EMPTY_MM); box.keep_reporting(20)
    assert 4 <= box.count_online("sonar-c1") <= 5

@pytest.mark.parametrize("mode, limit", [("demo", 10), ("saver", 25)])
def test_a_silent_box_takes_both_nodes_offline_once(box, mode, limit):
    box.settle(EMPTY_MM, mode=mode, photo=EMPTY)
    box.advance(limit - 1); box.tick(); assert box.count_offline() == 0
    box.advance(2); box.tick(); box.tick()
    assert box.count_offline("sonar-c1") == box.count_offline("zone-c-1") == 1
    box.report(EMPTY_MM, photo=EMPTY); box.advance(2); box.report(EMPTY_MM, photo=EMPTY)
    assert box.last_health("sonar-c1").online and box.states()[-2:] == [
        ("sonar-c1", "free", 2600), ("zone-c-1", "free", ANY)]   # xác nhận lại từ đầu

def test_reconnecting_to_the_broker_republishes_at_once(box):          # Review Focus 1
    box.settle(CAR_MM, photo=CAR); box.published.clear()
    box.pipeline.reconnected("sonar-c1")
    assert box.last_health("sonar-c1").online and box.states() == [("sonar-c1", "occupied", 1150)]

def test_a_repeated_seq_is_dropped_but_a_restarted_box_is_heard(box):  # Review Focus 2
    box.report(CAR_MM, seq=7, uptime_s=70); box.report(CAR_MM, seq=7, uptime_s=70)
    assert box.states() == []                                          # một phiếu, không phải hai
    box.report(CAR_MM, seq=0, uptime_s=1); box.report(CAR_MM, seq=1, uptime_s=3)
    assert box.last("sonar-c1") == "occupied"

def test_the_reply_asks_for_photos_until_the_camera_has_a_state(box):  # Review Focus 3
    assert box.report(EMPTY_MM, photo=None).want_photo is True
    box.settle(EMPTY_MM, photo=EMPTY)
    assert box.report(EMPTY_MM, photo=None).want_photo is False

def test_a_broken_photo_does_not_stop_the_sonar(box):                  # Review Focus 4
    box.settle(CAR_MM, photo=b"\xff\xd8broken")
    assert box.last("sonar-c1") == "occupied" and box.last("zone-c-1") == "unknown"

def test_no_echo_is_published_as_unknown_with_zero_distance(box):
    for _ in range(3): box.report([None] * 5); box.advance(2)
    assert box.states() == [("sonar-c1", "unknown", 0)]

def test_without_references_the_zone_node_stays_silent(box_without_detector):
    box_without_detector.settle(CAR_MM, photo=CAR)
    assert box_without_detector.nodes_heard() == {"sonar-c1"}
```

`test_store.py`: ảnh nằm ở `photos/2026-12-22/`, tên chỉ có giờ và số thứ tự (không có khoảng cách, để người gán nhãn không bị gợi ý); `purge` xóa ảnh cũ hơn 30 ngày trong `photos/` và không đụng `labelled/` hay `references/`; `events.csv` có đúng một dòng tiêu đề sau hai lần mở.

- [ ] **Step 2: Chạy, thấy thất bại** — `python -m pytest tests/test_pipeline.py tests/test_store.py -q`; Expected: FAIL, thiếu mô-đun

- [ ] **Step 3: Viết `pipeline.py` và `store.py`**

- Một khóa quanh `handle`, `tick`, `reconnected`, vì HTTP, bộ đếm giờ và MQTT chạy ở ba luồng.
- Bản tin trùng: `seq` không lớn hơn lần trước **và** `uptime_s` không nhỏ hơn lần trước. `uptime_s` nhỏ hơn là hộp khởi động lại: xóa phiếu, giữ trạng thái đã xác nhận.
- Mất liên lạc: gửi `NodeHealth(online=False)` không kèm `ts`, như mock; xóa phiếu và trạng thái của cả hai nhánh.
- Nhịp báo đầu tiên đi trước bản tin trạng thái. `NodeHealth` mang `rssi`, `uptime_s`, `fw_version` của hộp. `event_id` lấy từ `sp_schemas.ids.uuid7`.
- `battery_mv` dưới 3400: `log.warning`, tối đa mỗi 10 phút một lần.
- `want_photo` là `detector is not None and camera_voter.state is None`.
- Mỗi trạng thái được gửi vì **đổi** thì ghi một dòng `events.csv`; lần gửi lại 60 s thì không ghi. Mất liên lạc ghi `unknown` cho cả hai nguồn.

- [ ] **Step 4: Chạy, thấy qua** — `python -m pytest tests -q`; Expected: PASS

- [ ] **Step 5: Commit** — `feat: the bridge pipeline, two independent branches and an honest offline`

---

### Task 4: Cầu nối chạy được — MQTT, HTTP, chương trình chính

**Files:**
- Create: `edge/ceiling_box/bridge/box_bridge/{mqtt,server,__main__}.py`
- Test: `edge/ceiling_box/bridge/tests/{test_mqtt,test_server}.py`

**Interfaces:**
- Consumes: `Pipeline`, `Reply`, `Publisher`, `Secrets`
- Produces:
  - `MqttPublisher(config, secrets, on_reconnect: Callable[[str], None], client_factory=paho.Client)` đúng `Publisher`; `.start()`, `.stop()`
  - `create_app(pipeline: Pipeline, config: BridgeConfig, token: str) -> FastAPI`
  - Lệnh `python -m box_bridge --config config.yaml`
  - Bản tin HTTP: `POST /box/v1/report`, multipart, mọi trường là chuỗi; `samples_mm` là JSON, ví dụ `[2600,null,2598,2601,2599]`; `battery_mv` và `photo` có thể vắng

- [ ] **Step 1: Viết test thất bại**

`test_server.py` (dùng `TestClient` và pipeline giả):

| Test | Kỳ vọng |
|---|---|
| bản tin đủ trường, đúng token | 200, thân là `{"mode": "demo", "measure_s": 2.0, "report_s": 10.0, "threshold_mm": 2100, "want_photo": true}`; pipeline nhận đúng `samples_mm=(2600, None, 2598, 2601, 2599)` |
| thiếu `battery_mv` và `photo` | 200, cả hai là `None` |
| sai token, thiếu token | 401, pipeline không được gọi |
| `box_id` là `box-9` | 404, pipeline không được gọi |
| `samples_mm` là `"abc"`, có 0 phần tử, có 21 phần tử, hoặc `mode=turbo` | 422 |
| ảnh 300 001 byte | 413 |

`test_mqtt.py` (client giả): mỗi node một client với đúng tên đăng nhập; LWT là `spl/v1/node/<id>/health`, `{"online": false}`, QoS 1, retain; `readings` đi qua client `sonar-c1` QoS 0; `slots` tới `spl/v1/zone/6/slots` qua client `zone-c-1` QoS 1; `health` có retain; khi chưa nối thì `publish` của client không được gọi; `on_connect` gọi `on_reconnect(node_id)` mỗi lần nối, kể cả lần đầu; `on_connect` với mã lỗi thì không gọi.

- [ ] **Step 2: Chạy, thấy thất bại** — `python -m pytest tests/test_server.py tests/test_mqtt.py -q`; Expected: FAIL

- [ ] **Step 3: Viết `mqtt.py`, `server.py`, `__main__.py`**

paho 2 với `CallbackAPIVersion.VERSION2`, `connect_async` và `loop_start`. So token bằng `hmac.compare_digest`. `on_reconnect` nối với `Pipeline.reconnected`; hàm đó không gửi gì khi hộp chưa được nghe. `__main__` chạy uvicorn ở `0.0.0.0:http_port`, một luồng gọi `tick()` mỗi giây và `purge` mỗi ngày. Nếu `data/references/` trống thì in cảnh báo và chạy chỉ với siêu âm. Tắt bằng Ctrl+C phải gửi `online=false` trước khi ngắt, vì ngắt sạch thì broker không gửi LWT.

- [ ] **Step 4: Chạy, thấy qua** — `python platform/check.py --only lint,bridge-tests`; Expected: `pass`

- [ ] **Step 5: Commit** — `feat: the bridge serves the box over HTTP and speaks MQTT as two nodes`

---

### Task 5: Stack `spl-box` và hộp giả, chạy từ đầu tới cuối

**Files:**
- Create: `edge/ceiling_box/prepare_stack.py`, `edge/ceiling_box/bridge/tools/{__init__,fake_box}.py`
- Create (ngoài git): `platform/.env` của worktree, `bridge/.env`, `bridge/config.yaml`

**Interfaces:**
- Consumes: bản tin HTTP của Task 4, `scenes.py` của Task 2
- Produces: `python -m tools.fake_box --url http://127.0.0.1:8090 --scenario park|leave|dark|silent --mode demo|saver`; `prepare_stack.py` chạy qua `docker compose exec -T backend python -`

- [ ] **Step 1: Viết `prepare_stack.py`**

Chỉ dùng ký tự ASCII trong tệp này: PowerShell 5.1 làm hỏng dấu tiếng Việt khi chuyển tệp vào `docker`. Từ chối chạy (thoát mã 2, nói lý do) nếu `settings.environment != "ceiling-box"` hoặc đã có bất kỳ `ParkingSession` nào. Đây là chốt chặn để không bao giờ chạy nhầm vào stack thật. Sau đó gọi `seed_lot`, `seed_site`, `seed_fee_policies` từ `scripts.seed`, đặt `primary_source` của C1-1 là `ultrasonic`, commit, in số khu và số ô. Chạy lại lần hai phải cho cùng kết quả.

- [ ] **Step 2: Tạo `.env` của stack**

Từ `platform/.env.example`: `ENVIRONMENT=ceiling-box`, bốn cổng ở Global Constraints, `NEXT_PUBLIC_API_URL=http://localhost:8100`, `NEXT_PUBLIC_WS_URL=ws://localhost:8100`, `CORS_ORIGINS=http://localhost:3100`, mỗi `CHANGEME` là một chuỗi ngẫu nhiên mới (`secrets.token_hex(16)`). Không chép giá trị nào từ `.env` của checkout chính. Tên đăng nhập và mật khẩu admin ghi trong tệp này để bạn tự đọc.

- [ ] **Step 3: Dựng stack, kiểm tra stack cũ còn nguyên**

```powershell
docker ps --filter name=smartparkinglot --format "{{.Names}} {{.ID}} {{.Status}}"
docker compose -p spl-box -f D:/SmartParkingLot/.claude/worktrees/ceiling-box/platform/docker-compose.yml up -d --build mosquitto db redis backend frontend
Get-Content edge/ceiling_box/prepare_stack.py | docker compose -p spl-box -f D:/SmartParkingLot/.claude/worktrees/ceiling-box/platform/docker-compose.yml exec -T backend python -
```

Expected: năm container `spl-box-*`; script in `7 zones, 60 bays, C1-1 primary=ultrasonic`; chạy lại lệnh đầu cho cùng ID container như trước.

- [ ] **Step 4: Viết `fake_box.py`** — gửi đúng bản tin multipart, tôn trọng `measure_s`, `report_s`, `want_photo` trong trả lời; `--save-references` ghi ba ảnh ô trống giả vào `data/references/`

- [ ] **Step 5: Chạy từ đầu tới cuối và ghi lại kết quả**

| Làm | Phải thấy trên `http://localhost:3100/admin` và trong `GET /api/v1/slots?zone_id=6` |
|---|---|
| `leave` | C1-1 `free`, `source=ultrasonic`, camera `free` |
| `park` | C1-1 `occupied` trong 5 s, 1150 mm; camera cũng `occupied` |
| `dark` | siêu âm giữ trạng thái, camera `unknown` |
| `silent` (demo) | C1-1 `unknown` trong 30 s |
| `park` lại, rồi `docker compose -p spl-box … restart mosquitto` | còn hoặc về lại `occupied`, chậm nhất 65 s (thường vài giây; nếu backend nối lại sau cầu nối thì phải đợi nhịp 60 s) |
| `saver`, rồi `silent` | `unknown` trong 45 s |
| 59 ô còn lại | `unknown` suốt buổi |

Chụp màn hình dashboard ở trạng thái `occupied` để đưa bạn xem.

- [ ] **Step 6: Commit** — `feat: a stack of its own for the ceiling box, and a fake box to drive it`

---

### Task 6: Phần logic của firmware, test trên PC

**Files:**
- Create: `edge/ceiling_box/firmware/components/box_logic/{CMakeLists.txt,box_logic.c,include/box_logic.h}`
- Test: `edge/ceiling_box/firmware/host_test/test_box_logic.c`
- Modify: `.github/workflows/contract.yml` (job `firmware-logic`)

**Interfaces:**
- Produces (C11, không phụ thuộc ESP-IDF):

```c
typedef enum { BOX_RAW_NONE, BOX_RAW_FREE, BOX_RAW_OCCUPIED, BOX_RAW_NO_ECHO } box_raw_t;
typedef enum { BOX_DEMO, BOX_SAVER } box_mode_t;
typedef struct { box_mode_t mode; int measure_ms, report_ms, threshold_mm; } box_params_t;
typedef struct { box_raw_t last_raw; int confirm_left, fails;
                 int64_t last_report_ms, last_photo_ms, next_try_ms; } box_state_t;
typedef struct { bool send, photo; } box_action_t;
typedef struct { const char *box_id, *fw_version; uint32_t seq, uptime_s; box_mode_t mode;
                 const int32_t *samples_mm; int n_samples, battery_mv, rssi; } box_report_t;

box_params_t box_params_default(void);                 // demo, 2000, 10000, 2100
void box_params_apply(box_params_t *p, box_mode_t mode, double measure_s, double report_s, int threshold_mm);
int  box_median(const int32_t *mm, int n, int *valid); // -1 là không có tiếng dội
box_raw_t box_classify(int median_mm, int valid, int threshold_mm);
box_action_t box_step(box_state_t *s, const box_params_t *p, int64_t now_ms, box_raw_t raw);
void box_sent(box_state_t *s, bool ok, bool want_photo, int64_t now_ms);
int  box_multipart_head(char *buf, size_t cap, const char *boundary, const box_report_t *r, bool photo);
```

- [ ] **Step 1: Viết test C thất bại** (mỗi mục một hàm, dùng `assert`)

| Test | Kỳ vọng |
|---|---|
| trung vị và phân loại | cùng bảy trường hợp của `test_sonar.py` |
| demo | mọi `box_step` là `{send, photo}` |
| tiết kiệm, vừa khởi động | ba bước đầu `{1,1}`, bước thứ tư `{0,0}` |
| tiết kiệm, đứng yên | gửi không ảnh đúng mỗi 10 s; ảnh sau 600 s |
| tiết kiệm, trạng thái thô đổi | ba bước kế tiếp `{1,1}` |
| gửi lỗi liên tiếp | lần thử sau cách 1, 2, 4, 8, 16, 30, 30 s; trong lúc chờ là `{0,0}` |
| lỗi rồi gửi được (Review Focus 5) | ba bước kế tiếp `{1,1}` |
| `want_photo` (Review Focus 3) | ba bước kế tiếp `{1,1}`; lặp lại `want_photo` khi đang trong loạt ba ảnh thì không kéo dài thêm |
| `box_params_apply` với 0, 0.1, 999 | kẹp vào 500–10000 ms (đo), 2000–60000 ms (báo), 500–3900 mm; NaN thì giữ giá trị cũ |
| multipart | có `name="samples_mm"` với `[2600,null,2598]`; `battery_mv=-1` thì không có trường đó; bộ đệm quá nhỏ trả -1, không ghi tràn |

- [ ] **Step 2: Chạy, thấy thất bại**

```powershell
docker run --rm -v D:/SmartParkingLot/.claude/worktrees/ceiling-box/edge/ceiling_box/firmware:/fw -w /fw python:3.12 sh -c "cc -std=c11 -Wall -Wextra -Werror -fsanitize=address,undefined,float-cast-overflow -fno-sanitize-recover=all -Icomponents/box_logic/include host_test/test_box_logic.c components/box_logic/box_logic.c -lm -o /tmp/t && /tmp/t"
```

Expected: lỗi biên dịch, chưa có `box_logic.c`. (Image `python:3.12` đã có trên máy và có sẵn `cc`.)

- [ ] **Step 3: Viết `box_logic.c`** — `box_sent(ok=false)` đặt `confirm_left = 3` và `next_try_ms`; `box_sent(ok=true)` xóa `fails`

- [ ] **Step 4: Chạy, thấy qua** — cùng lệnh; Expected: in `box_logic: all tests passed`, mã 0. Thêm job CI chạy đúng dòng `cc` đó trên `ubuntu-latest`.

- [ ] **Step 5: Commit** — `feat: the box firmware's decisions, tested off the board`

---

### Task 7: Firmware trên ESP32-CAM

**Files:**
- Create: `edge/ceiling_box/firmware/{CMakeLists.txt,sdkconfig.defaults}`
- Create: `edge/ceiling_box/firmware/main/{CMakeLists.txt,idf_component.yml,board.h,secrets.example.h,app_main.c,sonar.c,sonar.h,camera.c,camera.h,battery.c,battery.h,net.c,net.h}`

**Interfaces:**
- Consumes: `box_logic.h`, bản tin HTTP của Task 4
- Produces: `sonar_init(void)`, `sonar_sample(int32_t *mm, int n)` (−1 là không có tiếng dội); `camera_on(void) -> esp_err_t`, `camera_shot(const uint8_t **jpeg, size_t *len) -> esp_err_t`, `camera_release(void)`, `camera_off(void)`; `battery_read_mv(void) -> int` (−1 nếu lỗi); `net_start(box_mode_t)`, `net_stop(void)`, `net_post(const box_report_t *, const uint8_t *jpeg, size_t len, box_reply_t *) -> bool`, với `box_reply_t { box_mode_t mode; double measure_s, report_s; int threshold_mm; bool want_photo; }`

- [ ] **Step 1: `board.h`, `sdkconfig.defaults`, `idf_component.yml`**

Chân camera của AI-Thinker: PWDN 32, XCLK 0, SDA 26, SCL 27, D7–D0 = 35, 34, 39, 36, 21, 19, 18, 5, VSYNC 25, HREF 23, PCLK 22, không có RESET. TRIG 14, ECHO 13, pin 15, đèn flash 4 (luôn kéo thấp). `idf_component.yml`: `espressif/esp32-camera: "~2.2.0"`. `sdkconfig.defaults` bật `CONFIG_PM_ENABLE`, `CONFIG_FREERTOS_USE_TICKLESS_IDLE`, `CONFIG_SPIRAM`, flash 4 MB, phân vùng một ứng dụng lớn. `secrets.example.h` có `WIFI_SSID`, `WIFI_PASSWORD`, `BRIDGE_URL`, `BOX_TOKEN`, `BOX_ID`.

- [ ] **Step 2: Viết các mô-đun**

- `sonar.c`: 5 lần đo cách nhau 60 ms, hết giờ 25 ms, vận tốc âm 343 m/s. Chạy ở nhân 1 (Wi-Fi ở nhân 0), giữ khóa `ESP_PM_NO_LIGHT_SLEEP` chỉ trong lúc chờ tiếng dội.
- `camera.c`: VGA, `PIXFORMAT_JPEG`, chất lượng 12, 1 khung trong PSRAM, `set_special_effect(s, 2)` cho ảnh xám, bỏ khung đầu sau khi bật. `camera_off` gọi `esp_camera_deinit`, rồi **tự kéo PWDN lên cao và `gpio_hold_en`**: thư viện không tắt nguồn camera khi deinit. `camera_on` bỏ hold trước.
- `battery.c`: ADC2 kênh 3 (GPIO15), chỉ gọi khi Wi-Fi tắt, hiệu chỉnh bằng `adc_cali`, nhân 2, trung bình 16 lần.
- `net.c`: chế độ demo dùng `WIFI_PS_NONE`, tiết kiệm dùng `WIFI_PS_MIN_MODEM`. Một `esp_http_client` dùng lại, `keep_alive_enable`, hết giờ 3 s. Trả lời không phải 200 hoặc JSON hỏng là thất bại. Không ghi mật khẩu hay token ra log.
- `app_main.c`: theo lưu đồ spec mục 6. `esp_pm_configure` (160/40 MHz) với `light_sleep_enable` chỉ ở chế độ tiết kiệm. Camera bật suốt loạt ba ảnh rồi tắt. Đọc pin lúc khởi động và mỗi 30 phút. Mỗi vòng in một dòng: `raw`, `median_mm`, `send`, `photo`, `ok`, `ms`.

- [ ] **Step 3: Dịch**

```powershell
docker run --rm -v D:/SmartParkingLot/.claude/worktrees/ceiling-box/edge/ceiling_box/firmware:/project -w /project espressif/idf:v5.5.3 sh -c "test -f main/secrets.h || cp main/secrets.example.h main/secrets.h; idf.py build"
```

Lần đầu tải image khoảng 4,7 GB, chạy nền.

Expected: `Project build complete`, không có cảnh báo từ `main/` và `components/box_logic/`; có `build/flash_args`. `git status` không thấy `secrets.h`, `sdkconfig`, `build/`.

- [ ] **Step 4: Commit** — `feat: the ceiling box firmware for the ESP32-CAM`

Task này chỉ chứng minh firmware **dịch được**. Chạy đúng trên bo được chứng minh ở Task 9.

---

### Task 8: Công cụ hiệu chuẩn, công cụ đo và tài liệu lắp đặt

**Files:**
- Create: `edge/ceiling_box/bridge/tools/{calibrate,trial}.py`, `edge/ceiling_box/README.md`
- Test: `edge/ceiling_box/bridge/tests/{test_trial,test_calibrate}.py`
- Modify: `README.md` (một dòng trỏ tới `edge/ceiling_box/README.md`)

**Interfaces:**
- Consumes: `events.csv` của Task 3, `ChangeDetector`, API `POST /api/v1/evaluation/ground_truth`
- Produces:
  - `python -m tools.calibrate references --count 15` (chép ảnh ô trống mới nhất vào `data/references/`), `preview` (vẽ đa giác và các ô vuông thay đổi lên ảnh mới nhất, ghi `data/preview.jpg`), `sonar --true-mm 1500` (in sai số trung vị của 20 bản tin gần nhất)
  - `score(trials: list[Trial], events: list[Event]) -> dict[Source, SourceScore]`, với `Trial(at: datetime, truth: SlotState, note: str)`, `SourceScore(right: int, total: int, latencies_s: list[float], p95_s: float | None, max_s: float | None)`
  - `python -m tools.trial run --api http://localhost:8100` và `python -m tools.trial report`

- [ ] **Step 1: Viết test thất bại**

`test_trial.py`: trạng thái đúng tính tại `at + 10 s`; độ trễ là sự kiện đầu tiên **sau** `at` có trạng thái đúng; nguồn báo sai rồi sửa ở giây 12 thì tính sai và có độ trễ 12; nguồn báo `unknown` tính là sai; p95 dùng hạng gần nhất: 20 giá trị 1…20 cho 19; không có lượt nào thì `None`, không chia cho 0. `test_calibrate.py`: `references` từ chối khi thư mục ảnh có ít hơn 10 ảnh; `preview` ghi ảnh cùng kích thước ảnh gốc.

- [ ] **Step 2: Chạy, thấy thất bại**, rồi **Step 3: viết hai công cụ**

`trial run`: hỏi tên đăng nhập, mật khẩu bằng `getpass`. Bạn nhấn Enter đúng lúc xe dừng hẳn (hoặc đuôi xe ra khỏi vạch), gõ `v` hoặc `r` và ghi chú loại xe. Công cụ ghi `data/trials.csv` ngay, và gửi `ground_truth` **sau đó 10 s**: gửi ngay thì phép so sánh của nền tảng sẽ bắt gặp trạng thái cũ và tính là sai.

- [ ] **Step 4: Viết `edge/ceiling_box/README.md`** (tiếng Việt)

Danh sách linh kiện, sơ đồ nối dây và cảnh báo pin (chép từ spec mục 5, dẫn nguồn); chỉnh MT3608 về 5,0 V **trước khi** nối bo; điền `secrets.h`; dịch; nạp:

```powershell
python -m venv edge/ceiling_box/firmware/.venv
edge/ceiling_box/firmware/.venv/Scripts/python.exe -m pip install esptool
```

rồi trong `firmware/build`: `..\.venv\Scripts\python.exe -m esptool --chip esp32 --port COM5 write-flash "@flash_args"`; cách tìm số cổng COM; giữ nút IO0 nếu không vào chế độ nạp; quy tắc tường lửa bạn tự chạy bằng PowerShell quyền quản trị (chỉ mạng Private, chỉ cổng 8090); dựng và tắt stack `spl-box`; hiệu chuẩn; bảng Task 9; bảng lỗi thường gặp (hộp báo 401, không nối được PC, khởi động lại khi Wi-Fi phát).

- [ ] **Step 5: Chạy toàn bộ kiểm tra** — `python platform/check.py --fast`; Expected: mọi cổng `pass` hoặc `skipped`. Cần `npm ci` trong `platform/frontend` của worktree trước.

- [ ] **Step 6: Commit** — `docs: how to build, flash, calibrate and measure the ceiling box`

---

### Task 9: Lắp và đo với phần cứng thật

Bạn làm phần tay, Claude đọc log và tính số. Kết quả ghi vào `edge/ceiling_box/RESULTS.md`, **ghi số đo được, kể cả khi không đạt**.

- [ ] **Step 1: Trên bàn.** Nối siêu âm trước, camera sau. Sai số, sau khi hiệu chỉnh theo nhiệt độ không khí, ≤ 2 cm ở 1,0 / 1,5 / 2,6 m (`calibrate sonar --air-c`). Chụp thước để tính góc nhìn thật, thay cho 54° × 42°.
- [ ] **Step 2: Thử ngủ nhẹ sớm.** Chuyển sang chế độ tiết kiệm, đo dòng ở đường 5 V trong 10 phút. Đạt: ≤ 22 mA, và camera vẫn chụp được sau ít nhất 5 lần bật tắt. Không đạt: tắt `light_sleep_enable`, giữ `WIFI_PS_MIN_MODEM`, đo lại (dự kiến khoảng 33 mA), ghi rõ trong kết quả và sửa bảng pin của spec.
- [ ] **Step 3: Nối nền tảng.** Hộp trên bàn, bìa cứng thay nóc xe: C1-1 đổi trạng thái; rút pin thì `UNKNOWN` trong 30 s (demo) và 45 s (tiết kiệm).
- [ ] **Step 4: Lắp trần.** Cần ô có trần 2,4–2,8 m, được phép gắn, `rssi` tốt hơn −75 dBm. Gắn dây an toàn trước. Đo H, sửa `height_mm`, chụp 10–20 ảnh nền ở nhiều mức sáng, vẽ đa giác. Đạt: ô trống 1 giờ không đổi trạng thái sai.
- [ ] **Step 5: Xe thật.** 20 lượt vào, 20 lượt ra, ít nhất 2 loại xe, chế độ demo, dùng `trial run`. Đạt: mỗi nguồn đúng ≥ 38/40; p95 < 5 s, tối đa 10 s. Nếu p95 vượt: hạ `measure_s` xuống 1–1,5 s rồi đo lại.
- [ ] **Step 6: Tình huống khó.** Người đứng, thùng carton, xe máy, tắt đèn, xe đỗ lệch: ghi từng nguồn báo gì. Tắt đèn thì camera phải `UNKNOWN`.
- [ ] **Step 7: Pin.** Sạc đầy, chạy mỗi chế độ tới khi cạn, thay số thật vào bảng pin của spec.
- [ ] **Step 8: Commit** — `docs: what the ceiling box measured on a real bay`

## Đối chiếu với spec

| Spec | Task |
|---|---|
| §3 vị trí, góc nhìn | 9 (bước 1, 4) |
| §5 phần cứng, pin | 8 (README), 9 (bước 2, 7) |
| §6 firmware, bản tin, mất Wi-Fi, đọc pin | 6, 7 |
| §7 siêu âm, camera bước 1, nhịp báo, lưu ảnh 30 ngày | 1–4 |
| §7 camera bước 2 | Không thuộc kế hoạch này (quyết định 6) |
| §8 stack riêng, C1-1, 59 ô `UNKNOWN` | 5 |
| §9 các bước và mức đạt | 5, 8, 9 |
| §10 rủi ro | 2 (tối, bóng), 7 và 9 (ngủ nhẹ), 3 (ảnh có người, xóa sau 30 ngày) |
