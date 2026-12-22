# Hộp trần báo ô đỗ (camera + siêu âm, dùng pin) — thiết kế bản mẫu

Ngày 2026-12-22 · Trạng thái: **bản 2 đã được duyệt ngày 2026-12-22** · Phạm vi: một hộp, một ô ô tô thật

Ký hiệu: **[Bạn]** là điều bạn đã quyết; **[Đề xuất]** là lựa chọn của người thiết kế, có thể sửa. Các số ghi "ước tính" chưa được đo.

### Bản 2 thay đổi gì so với bản 1

Kết quả của việc nghiên cứu giao thức, điện năng và tốc độ phản hồi (mục 13). Linh kiện, cách lắp, cầu nối và nền tảng không đổi.

| # | Bản 1 | Bản 2 | Lý do |
|---|---|---|---|
| 1 | Đo mỗi 3 s; mục tiêu p95 < 10 s | Đo mỗi **2 s**; p95 < **5 s**, tối đa 10 s | Bản 1 ghi sai mục tiêu: NFR-1 là p95 < 5 s. Đo mỗi 3 s cho p95 khoảng 6,8 s |
| 2 | Chế độ tiết kiệm: ngủ sâu 10 s, mỗi lần gửi phải nối lại Wi-Fi | **Giữ kết nối Wi-Fi, ngủ nhẹ** giữa các lần đo | Tốn pin tương đương nhưng báo nhanh hơn 4 lần |
| 3 | Mất liên lạc ở chế độ tiết kiệm: 150 s | **25 s** (hộp báo mỗi 10 s) | Ít thời gian hiện trạng thái cũ hơn |
| 4 | Chỉ đọc pin trước khi bật Wi-Fi | Thêm: tắt Wi-Fi khoảng 1 s mỗi **30 phút** để đọc | Bản 1 chỉ đọc được pin một lần khi Wi-Fi bật liên tục |
| 5 | Ảnh SVGA màu | Ảnh **VGA thang xám** | Đủ để báo có xe, gửi nhanh hơn |
| 6 | Arduino | **ESP-IDF 5.5** | Theo phản hồi trên diễn đàn Espressif (1/2025), Arduino chưa hỗ trợ ngủ nhẹ tự động |

## 1. Mục đích

Làm một hộp gắn trần có camera và cảm biến siêu âm, lắp trên một ô thật, để chứng minh trạng thái ô đỗ đi được từ thiết bị thật lên dashboard và bảng LED.

**Mục tiêu**
- **[Bạn]** Một khối duy nhất, một ESP32-CAM, một siêu âm, chạy pin, truyền không dây.
- **[Bạn]** Camera **chỉ báo có xe hay không**, không đọc biển số.
- **[Bạn]** Tách khỏi pilot M1; M1 giữ nguyên.
- Hai nguồn camera và siêu âm được lưu riêng để so sánh (quyết định AD-3, tài liệu 01).

**Không làm trong bản này**
- Đọc biển số, xe máy, nhiều hộp, nguồn 24 V, tầng hầm trong Unity, bảng chỉ dẫn, ùn tắc, chốt bảo vệ. Các phần đó có thiết kế riêng sau.

**Coi là thất bại nếu**
- Hộp mất kết nối mà dashboard vẫn hiện trạng thái cũ.
- Một nguồn chép kết quả của nguồn kia, làm phép so sánh vô nghĩa.
- Phải sửa nền tảng hoặc làm hỏng dữ liệu của stack `smartparkinglot` đang chạy.

## 2. Các cách đã cân nhắc

| Cách | Được | Mất | Kết quả |
|---|---|---|---|
| A. Hai phần: hộp ở lối đi, đầu siêu âm trên xe | Đọc được biển số | Dây 4 m, lắp hai điểm | Loại: **[Bạn]** không cần biển số |
| **B. Một khối ở giữa ô** | Lắp một điểm, không dây rời | Camera chỉ thấy một phần xe | **Chọn** |
| C. Một khối, cấp nguồn 24 V | Không thay pin, có đèn báo ô | Phải đi dây nguồn | Để sau: **[Bạn]** chọn pin cho demo |

Xử lý ảnh ở đâu:

| Cách | Được | Mất | Kết quả |
|---|---|---|---|
| Trên ESP32-CAM | Không gửi ảnh | Khó sửa, khó xem vì sao sai | Loại cho bản mẫu |
| **Trên PC, qua một chương trình cầu nối** | Firmware nhỏ; lưu được ảnh để huấn luyện; dùng lại `sp_schemas` | Cần PC bật | **Chọn** |

Truyền không dây bằng gì:

| Giao thức | Được | Mất | Kết quả |
|---|---|---|---|
| **Wi-Fi, giữ kết nối, ngủ nhẹ** | Không thêm thiết bị; gửi ảnh nhanh; dùng HTTP có sẵn | Cần sóng Wi-Fi ở ô; tốn thêm khoảng 2–5 mA để giữ kết nối | **Chọn cho bản này** |
| Wi-Fi, ngủ sâu rồi nối lại | Đơn giản | Mỗi lần nối và gửi tốn 0,8–2,9 s; báo chậm | Bản 1, thay bằng dòng trên |
| ESP-NOW | Không cần router; một tin ngắn tốn khoảng 1/14 điện so với nối lại Wi-Fi | Thêm một ESP32 làm trạm thu cắm USB vào PC; phải tự chia ảnh thành gói nhỏ | **Để dành cho bản nhiều hộp**, xem mục 13 |
| Bluetooth LE | PC thường có sẵn | Gửi ảnh chậm, tầm ngắn trong hầm | Loại |
| LoRa | Xa, rất tiết kiệm | Ảnh 15 KB mất ít nhất 22 s ở SF7 | Loại vì có camera; hợp với hộp chỉ có siêu âm |
| Zigbee, Thread | Tiết kiệm, có mạng lưới | ESP32-CAM không có sóng này | Loại |

## 3. Vị trí lắp và hình học

![Mặt cắt ngang](2026-12-22-ceiling-box-geometry.svg)

| Thông số | Giá trị | Lý do |
|---|---|---|
| Vị trí | Giữa ô: cách mép ô 2,5 m, cách hai vạch bên 1,25 m | Nằm trên nóc xe dù xe tiến hay lùi vào ô |
| Độ cao H | 2,6 m, đo lại khi lắp | Trần hầm thông thường |
| Siêu âm | Chiếu thẳng xuống | Nóc xe phẳng, dội âm tốt |
| Camera | Nghiêng **20° về phía tường trong**, cạnh dài của ảnh theo chiều dài xe | Thấy nóc, kính và một đầu xe; không thấy xe chạy ngoài lối đi |

**Camera thấy gì** (giả định ống kính thường: 54° × 42°, đo lại ở bước 1 mục 9). Khoảng cách tính từ điểm ngay dưới hộp, số dương là về phía tường:

| Mặt phẳng | Dọc theo xe | Bề ngang tại tâm ảnh |
|---|---|---|
| Sàn (ô trống) | −0,3 đến +2,8 m | 2,1 m |
| Nắp ca-pô, cao 0,95 m | −0,2 đến +1,8 m | — |
| Nóc sedan, cao 1,45 m | −0,1 đến +1,2 m | 0,9 m |

Camera thấy khoảng nửa ô phía trong. Phần ảnh ngoài vạch ô bị cắt bỏ bằng một đa giác vẽ khi hiệu chuẩn.

**Siêu âm.** Chùm 30° rộng 1,4 m ở sàn và 0,6 m ở nóc xe, nằm trong ô 2,5 m. Kể cả trường hợp xấu 47° (tài liệu 04 §4.2) cũng chỉ 2,3 m.

## 4. Sơ đồ khối

```mermaid
flowchart LR
  subgraph BOX["Hộp trần"]
    BAT["2 pin 18650"] --> PWR["Sạc, bảo vệ, nâng áp 5 V"]
    PWR --> ESP["ESP32-CAM"]
    US["Siêu âm HC-SR04P"] <--> ESP
    CAM["Camera OV2640"] --> ESP
  end
  subgraph PC["PC ở chốt"]
    BR["Cầu nối box_bridge"]
    MQ["Mosquitto"]
    PF["Backend và cơ sở dữ liệu"]
    UI["Dashboard và bảng LED"]
    IMG["Thư mục ảnh"]
  end
  ESP -- "Wi-Fi, HTTP: khoảng cách và ảnh JPEG" --> BR
  BR --> IMG
  BR -- "MQTT, tài khoản sonar-c1" --> MQ
  BR -- "MQTT, tài khoản zone-c-1" --> MQ
  MQ --> PF --> UI
```

**Vì sao có cầu nối.** Backend coi node là mất kết nối sau 18 s không có nhịp báo (`node_offline_after_s`), trong khi hộp ở chế độ tiết kiệm chỉ báo mỗi 10 s, lỡ một nhịp là đã sát hạn. Cầu nối còn bỏ phiếu và xử lý ảnh, đồng thời nói đúng giao thức hiện có của nền tảng, nên **không phải sửa backend, `sp_schemas` hay ACL**.

## 5. Phần cứng

| # | Linh kiện | SL | USD ước tính |
|---|---|---|---|
| 1 | ESP32-CAM AI-Thinker (OV2640) kèm đế nạp ESP32-CAM-MB | 1 | 10 |
| 2 | HC-SR04**P** (bản chạy 3–5,5 V) | 2 (1 dự phòng) | 4 |
| 3 | Pin 18650 3000 mAh có thương hiệu, cùng loại, cùng tuổi | 2 | 8 |
| 4 | Khay pin có dây riêng cho từng viên và mạch sạc TP4056 **có bảo vệ** | 1 | 2 |
| 5 | Mạch nâng áp MT3608, chỉnh 5,0 V trước khi nối | 1 | 1 |
| 6 | Tụ 470 µF/10 V, điện trở 2 × 100 kΩ, công tắc, dây | 1 bộ | 2 |
| 7 | Vỏ in 3D khoảng 130 × 80 × 50 mm và đế gắn trần | 1 | 4 |
| 8 | Cầu chì 2 A và đế cầu chì, một bộ cho mỗi viên pin | 2 | 2 |
| | **Tổng** | | **khoảng 33** |

### Nối dây

```mermaid
flowchart LR
  B["Hai pin 18650 song song 3,0-4,2 V"] -- "mỗi viên một cầu chì 2 A" --> C["TP4056 có bảo vệ"]
  C -- "OUT+" --> S["Công tắc"]
  S --> M["MT3608 ra 5,0 V"]
  M -- "5V và GND" --> E["ESP32-CAM"]
  K["Tụ 470 uF"] --- E
  E -- "3V3 và GND" --> U["HC-SR04P"]
  E -- "GPIO14 đến TRIG" --> U
  U -- "ECHO đến GPIO13" --> E
  S -- "chia áp 100k/100k đến GPIO15" --> E
```

| Chân ESP32-CAM | Nối với | Ghi chú |
|---|---|---|
| 5V, GND | MT3608 | Tụ 470 µF sát chân, tránh sụt áp khi Wi-Fi phát |
| 3V3 | VCC của HC-SR04P | Cấp 3,3 V thì ECHO cũng ra 3,3 V, không cần chia áp |
| GPIO14 | TRIG | |
| GPIO13 | ECHO | |
| GPIO15 | Điểm giữa cầu chia áp pin | Thuộc ADC2: chỉ đọc được **khi Wi-Fi tắt**, nên đọc lúc khởi động và mỗi 30 phút |
| GPIO4 | Để trống | Đèn flash trên bo, firmware luôn tắt |
| GPIO12, GPIO0 | Để trống | Chân chọn chế độ khởi động |

Không dùng khe thẻ nhớ, vì nó chung chân 13, 14, 15. Nếu chỉ mua được HC-SR04 thường (5 V) thì **bắt buộc** thêm cầu chia áp 1 kΩ/2 kΩ ở ECHO.

**An toàn pin.** Hai pin phải cùng mức điện áp trước khi mắc song song, và luôn lắp cùng chiều. Một viên ngược là hai viên chập vào nhau ở phía trước mạch bảo vệ của TP4056, nên mỗi viên có cầu chì riêng. Tháo hộp xuống để sạc, không sạc trên trần. Hộp phải có dây an toàn chống rơi trúng xe.

### Pin dùng được bao lâu (ước tính)

Giả định: 6000 mAh dùng được 80 %, mạch nâng áp hiệu suất 85 %, bo tốn 6 mA kể cả khi ngủ, siêu âm tốn 2 mA liên tục.

| Chế độ | Cách chạy | Dòng trung bình ở 5 V | Thời gian |
|---|---|---|---|
| **Demo** | Đo và chụp mỗi 2 s, không ngủ | 100–160 mA | **khoảng 19–30 giờ** |
| **Tiết kiệm** | Giữ Wi-Fi, ngủ nhẹ; đo mỗi 2 s; báo mỗi 10 s; chụp 3 ảnh khi đổi trạng thái và 1 ảnh mỗi 10 phút | 13–22 mA | **khoảng 6–10 ngày** |
| Tiết kiệm, nếu ngủ nhẹ không chạy được với camera | Như trên, chỉ tắt sóng giữa các nhịp Wi-Fi | khoảng 33 mA | khoảng 4 ngày |

Bo và siêu âm luôn tốn 8 mA, tức khoảng một phần ba đến hơn một nửa điện ở chế độ tiết kiệm. Vì vậy muốn pin lâu hơn hẳn thì phải sửa phần cứng trước, đổi giao thức chỉ giúp thêm một ít (mục 13).

## 6. Firmware

Đặt tại `edge/ceiling_box/firmware`, ESP-IDF 5.5 với thư viện `espressif/esp32-camera`. Firmware chỉ đo, chụp và gửi; mọi ngưỡng nằm ở cầu nối, trừ ngưỡng thô để biết khi nào cần chụp ở chế độ tiết kiệm.

```mermaid
flowchart TD
  A["Khởi động"] --> B["Đọc điện áp pin"]
  B --> W["Nối Wi-Fi và giữ kết nối"]
  W --> C["Đo 5 lần, cách nhau 60 ms"]
  C --> D{"Chế độ?"}
  D -- "Demo" --> E["Chụp ảnh, gửi kèm khoảng cách"]
  D -- "Tiết kiệm" --> H{"Trạng thái thô đổi, còn lượt xác nhận, hoặc đã 10 phút?"}
  H -- "Có" --> E
  H -- "Không" --> J{"Đã 10 s chưa gửi?"}
  J -- "Có" --> K["Gửi khoảng cách"]
  J -- "Không" --> L["Chờ đủ 2 s, tiết kiệm thì ngủ nhẹ"]
  E --> L
  K --> L
  L --> M{"Đã 30 phút chưa đọc pin?"}
  M -- "Không" --> C
  M -- "Có" --> N["Tắt Wi-Fi"] --> B
```

- Khi có mẫu bất kỳ không hợp lệ (ngoài 0,05–4,00 m hoặc hết giờ), bỏ mẫu đó. Còn dưới 3 mẫu thì gửi "không có tiếng dội", **không** coi là ô trống.
- Chế độ tiết kiệm: khi trạng thái thô đổi, hộp gửi cả khoảng cách và ảnh ở **ba lần đo liên tiếp** (cách nhau 2 s), để cầu nối đủ phiếu cho quy tắc 2 trong 3. Camera bật suốt ba lượt đó rồi tắt hẳn.
- Khóa ngủ nhẹ trong lúc chờ tiếng dội, chụp và gửi. Khi ngủ, giữ chân GPIO32 ở mức tắt camera; nếu không, camera có thể vẫn ăn điện.
- Giữ một kết nối HTTP mở (keep-alive), không bắt tay lại ở mỗi bản tin.
- Nhịp đo, nhịp báo và chế độ là tham số cầu nối trả về, không cần nạp lại firmware.
- Mất Wi-Fi: thử lại sau 1, 2, 4… tối đa 30 s. Không lưu ảnh cũ để gửi bù.
- Ảnh VGA (640 × 480), JPEG, bật hiệu ứng thang xám của cảm biến để không phải nén lại bằng phần mềm. Bỏ 8 khung hình đầu sau khi bật camera để phơi sáng ổn định (khoảng 0,65 s, số tính).
- Camera lỗi thì bản tin vẫn đi, không có ảnh. Chụp lại sau 20 s; hỏng liên tiếp thì mỗi 60 s một lần.
- Tên Wi-Fi, mật khẩu, địa chỉ PC và mã hộp nằm trong `secrets.h`, không đưa vào git.

### Bản tin hộp → cầu nối

`POST http://<ip-pc>:8090/box/v1/report`, header `X-Box-Token`, dạng multipart:

| Trường | Kiểu | Ý nghĩa |
|---|---|---|
| `box_id` | chuỗi | `box-1` |
| `seq` | số | Tăng dần, để bỏ bản tin trùng |
| `mode` | `demo` / `saver` | |
| `samples_mm` | 5 số hoặc null | Từng lần đo, null là không có tiếng dội |
| `battery_mv` | số hoặc null | |
| `rssi`, `uptime_s`, `fw_version` | | Chuyển vào nhịp báo của node |
| `photo` | JPEG, có thể vắng | |

Trả lời `200` kèm `{"mode": "demo", "measure_s": 2, "report_s": 10, "threshold_mm": 2100, "want_photo": false}`, để đổi chế độ, nhịp và ngưỡng thô từ PC. `want_photo` là true khi cầu nối chưa có trạng thái camera (vừa khởi động hoặc vừa nghe lại hộp); hộp gửi ba ảnh ở ba lần đo kế tiếp. `seq` về 0 cùng với `uptime_s` nhỏ hơn lần trước nghĩa là hộp vừa khởi động lại, không phải bản tin trùng. Cầu nối dùng giờ của PC khi nhận, nên hộp không cần đồng bộ giờ.

## 7. Cầu nối trên PC

Đặt tại `edge/ceiling_box/bridge`, Python, dùng `sp_schemas`. Một tệp cấu hình ghi: mã ô, H, đa giác ô, các ngưỡng.

```mermaid
flowchart TD
  R["Nhận bản tin"] --> S1["Trung vị các mẫu hợp lệ"]
  S1 --> S2{"nhỏ hơn H - 0,50 m?"}
  S2 -- "Có" --> S3["Phiếu: CÓ XE"]
  S2 -- "Không" --> S4["Phiếu: TRỐNG"]
  S3 --> SV["2 trong 3 phiếu gần nhất"]
  S4 --> SV
  SV --> SP["Gửi sensor/sonar-c1/readings"]
  R --> P1{"Có ảnh?"}
  P1 -- "Có" --> P2{"Ảnh đủ sáng và nét?"}
  P2 -- "Không" --> P3["Phiếu: KHÔNG RÕ"]
  P2 -- "Có" --> P4["Cắt theo đa giác, so với ảnh ô trống"]
  P4 --> P5["Tỉ lệ thay đổi, vùng chết 0,25-0,45"]
  P5 --> PV["2 trong 3 phiếu gần nhất"]
  P3 --> PV
  PV --> PP["Gửi zone/6/slots"]
```

**Hai nhánh không nhìn kết quả của nhau.** Ở chế độ tiết kiệm, ảnh được chụp *vì* siêu âm đổi, nên dữ liệu chế độ này **không được dùng để so sánh hai nguồn**; chỉ dùng chế độ demo.

**Siêu âm.** H = 2,60 m nên ngưỡng 2,10 m. Ba lượt liên tiếp không có tiếng dội thì trạng thái là `UNKNOWN`: ô trống phải dội lại từ sàn, nên im lặng là bất thường.

**Camera.**
- **Bước 1, dùng ngay:** so với 10–20 ảnh ô trống chụp ở nhiều mức sáng. Ảnh được chuẩn hóa độ sáng, chia ô vuông nhỏ và so đường nét; tỉ lệ ô vuông khác ảnh nền là `fill_ratio`. Nó phát hiện "có vật", chưa phân biệt được xe với thùng carton.
- **Bước 2, khi có ảnh thật:** với ít nhất 200 ảnh tự gán nhãn (trống, xe, vật khác), huấn luyện một lớp phân loại nhỏ trên `image_encoder` mà recognizer đã có. Đây là lúc camera biết điều siêu âm không biết: vật đó có phải xe không.
- YOLO có sẵn chỉ được chạy thử để đối chiếu. Nó học từ ảnh chụp ngang; ở cự ly 1,15 m từ trên xuống có thể không nhận ra xe.

`fill_ratio` ở đây là *tỉ lệ thay đổi*, khác *tỉ lệ mặt nạ xe* của camera khu. Báo cáo phải ghi rõ, không gộp hai số.

**Gửi lên nền tảng**
- Gửi khi trạng thái đổi và gửi lại trạng thái đã xác nhận mỗi 60 s khi hộp còn liên lạc, `sim=false`, đúng schema `SensorReadings` và `ZoneSlots`. Với "không có tiếng dội": `distance_mm = 0`, `raw_state = UNKNOWN`.
- Nhịp báo mỗi 5 s cho cả hai node, kèm LWT, **chỉ khi hộp còn liên lạc**: chế độ demo là có bản tin trong 10 s gần nhất; tiết kiệm là 25 s.
- Pin dưới 3,4 V thì cầu nối ghi cảnh báo vào log và hiện trên màn hình chạy cầu nối.
- Quá hạn thì ngừng nhịp báo và gửi `online=false`, để ô chuyển `UNKNOWN`.
- Lưu ảnh vào `edge/ceiling_box/data/` (ngoài git), xóa sau 30 ngày trừ ảnh đã gán nhãn.

## 8. Gắn vào nền tảng

**[Đề xuất]** Chạy một stack riêng tên `spl-box`, có cổng, `.env` và cơ sở dữ liệu riêng, **không bật mock hay Unity**. Hộp đóng vai ô **C1-1**: siêu âm là `sonar-c1` chỉ số 0, camera là `zone-c-1`, khu 6. Đặt `primary_source` của C1-1 là `ultrasonic`.

- `docker-compose.yml` đọc cố định `platform/.env`, nên stack này chạy từ một git worktree riêng có `.env` riêng, với `docker compose -p spl-box`.
- Stack `smartparkinglot` không bị đụng tới, và dữ liệu thật không lẫn dữ liệu mô phỏng.
- 59 ô còn lại hiện `UNKNOWN`. Điều này đúng với thực tế: chỉ có một ô được lắp cảm biến.
- Hai cổng vào/ra không có thiết bị trong demo này.

```mermaid
sequenceDiagram
  participant X as Xe
  participant H as Hộp trần
  participant B as Cầu nối
  participant P as Nền tảng
  participant D as Dashboard
  X->>H: Đỗ vào ô
  loop mỗi 2 s
    H->>B: khoảng cách và ảnh
  end
  B->>B: 2 trong 3 phiếu, từng nguồn riêng
  B->>P: ultrasonic: OCCUPIED, 1150 mm
  B->>P: camera: OCCUPIED, tỉ lệ thay đổi
  P->>D: C1-1 chuyển sang có xe
```

**Tốc độ phản hồi** (mô phỏng: xe đến ở thời điểm ngẫu nhiên, 2 trong 3 phiếu, cộng 1 s cho đo, gửi và xử lý; giả định 1 s chưa được đo):

| Cách chạy | Trung vị | p95 | p95 khi mất 5 % bản tin |
|---|---|---|---|
| Bản 1, demo, mỗi 3 s | 5,5 s | 6,8 s | 8,6 s |
| Bản 1, tiết kiệm, mỗi 10 s | 17 s | 21,5 s | 27 s |
| **Bản 2, cả hai chế độ, mỗi 2 s** | **4,0 s** | **4,9 s** | 6,0 s |
| Nếu cần nhanh hơn, mỗi 1 s | 2,5 s | 3,0 s | 3,5 s |

Mức 4,9 s chỉ vừa đủ NFR-1. Nếu đo thật ở bước 5 vượt 5 s thì hạ `measure_s` xuống 1–1,5 s; phần lớn thời gian là chờ đủ hai phiếu, không phải thời gian truyền. Không bỏ quy tắc hai phiếu, vì nó chặn báo sai khi có người đi ngang.

## 9. Các bước làm và cách kiểm tra

| Bước | Làm | Đạt khi |
|---|---|---|
| 1. Trên bàn | Nối siêu âm và camera, đo góc nhìn thật của ống kính | Sai số khoảng cách, sau khi hiệu chỉnh theo nhiệt độ không khí, ≤ 2 cm ở 1,0 / 1,5 / 2,6 m; biết góc nhìn thật; dòng trung bình ở chế độ tiết kiệm ≤ 22 mA ở 5 V, đo bằng đồng hồ vạn năng qua điện trở 1 Ω và bộ lọc, hoặc bằng INA219 kèm một bo đọc nó |
| 2. Cầu nối | Chạy với bản tin giả, chưa cần hộp | Bản tin gửi ra hợp lệ theo `sp_schemas`; test cho ngưỡng, bỏ phiếu, mất liên lạc |
| 3. Nối nền tảng | Hộp trên bàn, dùng tấm bìa thay nóc xe | C1-1 đổi trạng thái trên dashboard; rút pin thì thành `UNKNOWN` trong 30 s (demo) và 45 s (tiết kiệm) |
| 4. Lắp trần | Đo H, chụp ảnh ô trống, vẽ đa giác | Ô trống ổn định 1 giờ, không đổi trạng thái sai |
| 5. Xe thật | 20 lượt vào và 20 lượt ra, ít nhất 2 loại xe | Mỗi nguồn đúng ≥ 38/40; thời gian xác nhận p95 < 5 s, tối đa 10 s |
| 6. Tình huống khó | Người đứng, thùng carton, xe máy, tắt đèn, xe đỗ lệch | Ghi lại từng nguồn báo gì; tắt đèn thì camera phải báo `UNKNOWN` |
| 7. Pin | Chạy mỗi chế độ tới khi cạn | Có số đo thật thay cho bảng mục 5 |

Ở bước 5, người quan sát ghi trạng thái thật qua endpoint `ground_truth` đã có, sau khi xe đứng yên ít nhất 10 s.

## 10. Rủi ro

| Rủi ro | Xử lý |
|---|---|
| Hầm tối, ảnh nhiễu | Kiểm tra độ sáng; tối thì báo `UNKNOWN`, không đoán |
| Kính lái hoặc cửa sổ trời làm lệch tiếng dội | Trung vị 5 lần; ghi lại theo loại xe ở bước 5 |
| Bóng đổ, đèn xe bên cạnh | So đường nét thay vì độ sáng; ảnh nền ở nhiều mức sáng |
| Sụt áp làm ESP32 khởi động lại | Tụ 470 µF; kiểm tra lúc Wi-Fi phát ở bước 1 |
| Ngủ nhẹ xung đột với camera hoặc PSRAM | Thử ngay ở bước 1; không được thì dùng cách chỉ tắt sóng, pin còn khoảng 4 ngày |
| Wi-Fi yếu trong hầm | Đo `rssi` tại ô trước khi lắp; dưới −75 dBm thì đặt thêm điểm phát hoặc chuyển sang ESP-NOW |
| Ảnh có người | Chỉ giữ trong mạng nội bộ, xóa sau 30 ngày |
| Không có trần 2,6 m để lắp | Dùng giá đỡ hoặc cần chữ T; đo lại H và ngưỡng |

## 11. Để người lắp tự quyết

Kiểu dáng vỏ, thư viện HTTP và camera, kích thước ô vuông khi so ảnh, số cổng của stack `spl-box`, cách chỉnh góc camera (nên để khớp xoay 0–30°).

## 12. Cần bạn xác nhận trước khi lắp

1. Có ô ô tô với trần khoảng 2,4–2,8 m và được phép gắn hộp không?
2. Ô đó có bắt được Wi-Fi từ PC không?

Hai câu này không chặn các bước 1–3.

## 13. Cải tiến sau bản mẫu

Sắp theo mức lợi. Không mục nào thuộc bản này.

| # | Cải tiến | Được gì | Cái giá |
|---|---|---|---|
| 1 | Bỏ mạch nâng áp và AMS1117; cấp thẳng 3,3 V từ pin qua mạch buck-boost ít hao; ngắt nguồn siêu âm giữa các lần đo | Khoảng **2–5 tuần** với Wi-Fi | Gỡ chip bằng máy khò, thêm mạch đóng ngắt. Một người làm trên ESP32-CAM còn 0,6 mA khi ngủ sâu |
| 2 | Sau mục 1, đổi Wi-Fi sang ESP-NOW | Khoảng **3–7 tuần**; không cần router | Trạm thu USB khoảng 5 USD, viết phần chia gói ảnh |
| 3 | Bước 2 của camera: phân loại xe và vật khác | Camera biết điều siêu âm không biết | Cần ít nhất 200 ảnh thật |
| 4 | Cập nhật firmware qua Wi-Fi (OTA) | Không phải tháo hộp khỏi trần | Chia lại bộ nhớ, thêm xác thực |
| 5 | Nguồn 24 V và đèn báo ô xanh/đỏ | Không lo pin; dẫn xe vào ô trống | Đi dây; đã tách thành thiết kế riêng |

**Đổi giao thức trước khi sửa phần cứng được ít.** Với bo để nguyên, ESP-NOW chỉ kéo từ khoảng 6–10 ngày lên 8–11 ngày.

**Đổi sang XIAO ESP32S3 Sense chưa chắc lợi.** Nhà sản xuất ghi bo có camera tốn 3 mA khi ngủ sâu và 5 mA khi ngủ nhẹ; con số 14 µA là của bản không có camera.

### Số liệu lấy từ đâu

| Số | Nguồn |
|---|---|
| Giữ Wi-Fi và ngủ nhẹ: 2,2–3,3 mA (chỉ chip, trong hộp chắn sóng); mô hình dùng 2,3–6 mA | [Espressif, Low power Wi-Fi](https://docs.espressif.com/projects/esp-idf/en/v5.5/esp32/api-guides/low-power-mode/low-power-mode-wifi.html) |
| Thức dậy và gửi một tin: ESP-NOW 119 ms, 7,7 mC; Wi-Fi IP tĩnh với MQTT 774 ms, 108,6 mC; Wi-Fi DHCP với HTTP 2928 ms, 341 mC | [glenn20, đo bằng PPK2](https://github.com/glenn20/upy-esp32-experiments) |
| ESP-NOW: 214 kbps ngoài trời, 555 kbps trong hộp chắn; tối đa 250 hoặc 1470 byte một gói | [Espressif, ESP-NOW FAQ](https://docs.espressif.com/projects/espressif-esp-faq/en/latest/application-solution/esp-now.html) |
| ESP32-CAM sửa nguồn còn 0,6 mA | [Elektor Labs, dự án của người dùng](https://www.elektormagazine.com/labs/esp32-low-consumption-power-supply-for-lithium-battery-solar-recharge) |
| XIAO ESP32S3 Sense | [Seeed Studio](https://wiki.seeedstudio.com/xiao_esp32s3_getting_started/) |
| Arduino chưa hỗ trợ ngủ nhẹ tự động | [Diễn đàn Espressif](https://esp32.com/viewtopic.php?p=146452) |

Các số pin và độ trễ của hộp là **kết quả tính**, chưa đo trên thiết bị. Ảnh 15 KB, thời gian bật camera và dòng khi đo là giả định.
