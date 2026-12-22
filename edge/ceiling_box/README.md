# Hộp trần báo ô đỗ: lắp, nạp, hiệu chuẩn và đo

Một hộp chạy pin gắn trên trần, giữa ô đỗ, có camera và siêu âm. Hộp gửi khoảng cách và ảnh qua Wi-Fi
về PC. Trên PC, chương trình **cầu nối** xét riêng từng nguồn rồi báo trạng thái ô **C1-1** lên
dashboard.

Làm lần lượt từ mục 1. Lý do của từng lựa chọn nằm trong
[thiết kế](../../docs/superpowers/specs/2026-12-22-ceiling-box-design.md). Phần cứng **chưa được chạy
thử lần nào**: phần mềm mới chạy với một hộp giả, còn số pin và góc nhìn camera là số tính.

| Mục | Việc | Cần |
|---|---|---|
| [1](#1-an-toàn) | An toàn | Đọc trước khi cầm mỏ hàn |
| [2](#2-linh-kiện-và-dụng-cụ) | Linh kiện và dụng cụ | |
| [3](#3-chuẩn-bị-pc) | Chuẩn bị PC | PC |
| [4](#4-nạp-firmware) | Nạp firmware, thử camera và Wi-Fi | Bo, đế nạp, cáp USB |
| [5](#5-làm-phần-nguồn) | Làm phần nguồn | Pin, mỏ hàn, đồng hồ đo |
| [6](#6-nối-dây) | Nối dây | |
| [7](#7-thử-trên-bàn) | Thử trên bàn | Cả hộp |
| [8](#8-lắp-lên-trần-và-hiệu-chuẩn) | Lắp trần, hiệu chuẩn | Ô thật, đang trống |
| [9](#9-đo-với-xe-thật) | Đo với xe thật | Ít nhất hai loại xe |
| [10](#10-tình-huống-khó-và-pin) | Tình huống khó, pin | |
| [11](#11-bảng-kết-quả) | Bảng kết quả để điền | |
| [12](#12-lỗi-thường-gặp) | Lỗi thường gặp | |
| [13](#13-tắt-bật-lại-dựng-trên-máy-khác) | Tắt, bật lại, dựng trên máy khác | |

## 1. An toàn

**Pin 18650 cháy được.** Pin bị chập, đấu ngược hoặc sạc sai có thể bốc lửa.

- Chỉ dùng pin có thương hiệu, **cùng loại, cùng tuổi**. Bỏ pin phồng, móp, rách vỏ hoặc nóng bất thường.
- Trước khi mắc song song, đo từng viên. Hai viên phải **cùng mức điện áp**, chênh không quá 0,05 V. Chênh
  nhiều thì viên cao xả ồ ạt sang viên thấp. Sạc riêng từng viên cho bằng nhau rồi mới lắp.
- Đánh dấu **cực dương và cực âm** trên khay trước khi hàn, đo lại bằng đồng hồ. Đấu ngược là hỏng mạch ngay.
- **Tháo pin ra khỏi khay trước mỗi lần hàn** hoặc sửa dây.
- **Tháo hộp xuống để sạc, không sạc trên trần.** Khi sạc: tắt công tắc của hộp, đặt trên mặt không cháy, có
  người ở gần. Thấy nóng, phồng hoặc có mùi thì rút sạc và mang ra chỗ thoáng.

**Điện áp sai là cháy bo.**

- Chỉnh MT3608 về **5,0 V trước khi nối bo**. Mạch mới mua có thể đang để ở mức cao hơn nhiều.
- **Không bao giờ cấp hai nguồn cùng lúc.** Công tắc của hộp phải **tắt** mỗi khi cắm USB vào bo hoặc đế nạp.
- HC-SR04**P** chạy ở 3,3 V. Nếu chỉ mua được **HC-SR04 thường (5 V)** thì chân ECHO ra 5 V và làm hỏng ESP32:
  **bắt buộc** có cầu chia áp, xem [mục 6](#6-nối-dây).

**Hộp ở trên đầu người và xe.**

- Buộc **dây an toàn** vào hộp và vào một điểm trên trần **không phụ thuộc đế gắn**, trước khi gắn hộp.
- Có người giữ thang. Không để xe hay người đứng dưới khi đang lắp.
- Được phép của nơi quản lý bãi rồi mới khoan hoặc dán lên trần.

## 2. Linh kiện và dụng cụ

Lấy từ mục 5 của thiết kế. Giá là ước tính.

| # | Linh kiện | SL | USD |
|---|---|---|---|
| 1 | ESP32-CAM AI-Thinker (camera OV2640) kèm đế nạp ESP32-CAM-MB | 1 | 10 |
| 2 | HC-SR04**P** (bản chạy 3–5,5 V) | 2 (1 dự phòng) | 4 |
| 3 | Pin 18650 3000 mAh có thương hiệu, cùng loại, cùng tuổi | 2 | 8 |
| 4 | Khay pin song song và mạch sạc TP4056 **có bảo vệ** (có chân OUT+ và OUT−) | 1 | 2 |
| 5 | Mạch nâng áp MT3608 | 1 | 1 |
| 6 | Tụ 470 µF/10 V, điện trở 2 × 100 kΩ, công tắc, dây | 1 bộ | 2 |
| 7 | Vỏ in 3D khoảng 130 × 80 × 50 mm và đế gắn trần | 1 | 4 |
| | **Tổng** | | **khoảng 31** |

Dụng cụ: mỏ hàn, đồng hồ đo điện, tua vít nhỏ, ống co nhiệt, dây an toàn, thước dây, cáp USB **có dây dữ
liệu** (cáp chỉ sạc thì PC không thấy bo), băng dính sáng màu để đánh dấu sàn. Để đo dòng: mô-đun INA219.

## 3. Chuẩn bị PC

Mọi lệnh dùng cho PowerShell. Kho mã nằm ở `D:\SmartParkingLot\.claude\worktrees\ceiling-box`; nếu của bạn ở
chỗ khác, thay cả cụm đó trong các lệnh.

Mở **hai cửa sổ PowerShell**, cả hai đều vào thư mục cầu nối:

```powershell
cd D:\SmartParkingLot\.claude\worktrees\ceiling-box\edge\ceiling_box\bridge
```

- **Cửa sổ A** chỉ để chạy cầu nối.
- **Cửa sổ B** để chạy mọi lệnh khác. Đường dẫn `..\data` trong hướng dẫn tính từ thư mục này.

### 3.1 Bật nền tảng

Hộp dùng một nền tảng riêng tên `spl-box`, không đụng tới `smartparkinglot` đang chạy. Lệnh nào của nó cũng
phải có `-p spl-box` và **cả hai** tệp `-f`; thiếu tệp thứ hai thì backend không chạy được.

1. Mở Docker Desktop, rồi bật nền tảng:

   ```powershell
   docker compose -p spl-box -f D:\SmartParkingLot\.claude\worktrees\ceiling-box\platform\docker-compose.yml -f D:\SmartParkingLot\.claude\worktrees\ceiling-box\edge\ceiling_box\compose.box.yml up -d mosquitto db redis backend frontend
   ```

2. Chờ tới khi cả năm dòng đều `healthy`:

   ```powershell
   docker compose -p spl-box -f D:\SmartParkingLot\.claude\worktrees\ceiling-box\platform\docker-compose.yml -f D:\SmartParkingLot\.claude\worktrees\ceiling-box\edge\ceiling_box\compose.box.yml ps
   ```

3. Tạo khu và ô, đặt C1-1 theo siêu âm. Chạy lại nhiều lần cũng được. Kết quả phải là
   `7 zones, 60 bays, C1-1 primary=ultrasonic`:

   ```powershell
   Get-Content D:\SmartParkingLot\.claude\worktrees\ceiling-box\edge\ceiling_box\prepare_stack.py | docker compose -p spl-box -f D:\SmartParkingLot\.claude\worktrees\ceiling-box\platform\docker-compose.yml -f D:\SmartParkingLot\.claude\worktrees\ceiling-box\edge\ceiling_box\compose.box.yml exec -T backend python -
   ```

4. Mở http://localhost:3100/admin, đăng nhập bằng `ADMIN_USERNAME` và `ADMIN_PASSWORD` trong
   `D:\SmartParkingLot\.claude\worktrees\ceiling-box\platform\.env`. Bấm ô **C1-1**: khung bên trái hiện riêng
   *Camera* và *Ultrasonic*. 59 ô còn lại luôn là `unknown`, vì không có cảm biến.

### 3.2 Xóa dữ liệu của hộp giả

Trước hộp thật, phần mềm được thử bằng một **hộp giả** gửi ảnh vẽ bằng máy. Phải xóa ảnh đó **trước lần chạy
đầu tiên của camera thật**. Nếu không, camera thật bị đem so với ảnh vẽ và gần như lúc nào cũng báo có xe.

Làm một lần duy nhất, khi cầu nối chưa chạy. Từ khi có ảnh thật thì **không** chạy lại hai lệnh này.

1. Xóa ảnh và số liệu trên đĩa. Gõ `Y` khi được hỏi. Báo không tìm thấy thư mục nghĩa là đã sạch:

   ```powershell
   Remove-Item -Recurse -Confirm D:\SmartParkingLot\.claude\worktrees\ceiling-box\edge\ceiling_box\data
   ```

2. Xóa lịch sử trạng thái trong cơ sở dữ liệu của `spl-box`, nếu không trang Comparison sẽ tính cả hộp giả:

   ```powershell
   docker exec spl-box-db-1 sh -c 'psql -U $POSTGRES_USER -d $POSTGRES_DB -c ''TRUNCATE slot_events'''
   ```

### 3.3 Mở cổng 8090 và tìm địa chỉ của PC

Hộp gọi vào cổng TCP 8090 của PC, nên tường lửa phải cho qua. Bạn tự làm bước này.

1. Xem mạng của PC. Cột `NetworkCategory` phải là `Private`:

   ```powershell
   Get-NetConnectionProfile
   ```

   Nếu là `Public` mà đây đúng là mạng của bạn, đổi trong *Settings → Network & internet* → chọn mạng →
   *Private network*. Đừng đổi khi đang dùng Wi-Fi công cộng.

2. Mở một cửa sổ PowerShell **quyền quản trị** (*Run as administrator*) và chạy. Lệnh chỉ mở cổng 8090, chỉ cho
   mạng Private:

   ```powershell
   New-NetFirewallRule -DisplayName 'Ceiling box bridge 8090' -Direction Inbound -Protocol TCP -LocalPort 8090 -Profile Private -Action Allow
   ```

   Khi không dùng hộp nữa, xóa bằng `Remove-NetFirewallRule -DisplayName 'Ceiling box bridge 8090'`, cũng với
   quyền quản trị.

3. Lấy địa chỉ của PC, ví dụ `192.168.1.7`, và ghi lại:

   ```powershell
   (Get-NetIPConfiguration | Where-Object IPv4DefaultGateway).IPv4Address.IPAddress
   ```

   Router có thể đổi địa chỉ này sau khi khởi động lại. Nên vào trang của router đặt địa chỉ cố định cho PC;
   nếu không, mỗi lần đổi phải nạp lại hộp.

### 3.4 Chạy cầu nối

Cầu nối đọc `config.yaml` và `.env` trong thư mục `bridge`. Hai tệp đã có sẵn ở kho này; máy khác xem
[mục 13](#13-tắt-bật-lại-dựng-trên-máy-khác).

1. Trong **cửa sổ A**:

   ```powershell
   D:\SmartParkingLot\platform\.venv\Scripts\python.exe -m box_bridge --config config.yaml
   ```

   Phải thấy `MQTT sonar-c1: connected`, `MQTT zone-c-1: connected` và `listening on 0.0.0.0:8090`. Dòng
   `no reference photos ... running with the sonar only` là bình thường khi chưa hiệu chuẩn. Dừng bằng `Ctrl+C`.

   Nếu Windows hỏi có cho Python dùng mạng không, chọn **cho phép mạng Private** và bỏ chọn Public. Bấm Cancel sẽ
   tạo một quy tắc chặn, mạnh hơn quy tắc vừa mở.

2. Lấy điện thoại nối **cùng Wi-Fi mà hộp sẽ dùng**, mở `http://<địa chỉ PC>:8090/box/v1/report`. Thấy dòng
   `a Content-Length of at most 320000 is required` là **tốt**: điện thoại đã tới được cầu nối. Nếu trang quay mãi,
   xem [mục 12](#12-lỗi-thường-gặp) rồi mới đi tiếp.

## 4. Nạp firmware

Làm khi bo **còn trần**, cắm trên đế ESP32-CAM-MB, chưa nối pin hay siêu âm. Bóc miếng nhựa bảo vệ trên ống kính.

### 4.1 Điền `secrets.h`

1. Tạo tệp nếu chưa có, rồi mở:

   ```powershell
   if (-not (Test-Path ..\firmware\main\secrets.h)) { Copy-Item ..\firmware\main\secrets.example.h ..\firmware\main\secrets.h }
   ```

   ```powershell
   notepad ..\firmware\main\secrets.h
   ```

2. Mở tệp có mã chung giữa hộp và cầu nối:

   ```powershell
   notepad .env
   ```

3. Tự điền năm dòng của `secrets.h`, giữ nguyên dấu ngoặc kép:

   | Dòng | Điền |
   |---|---|
   | `WIFI_SSID`, `WIFI_PASSWORD` | Wi-Fi **2,4 GHz**, cùng mạng với PC. ESP32 không bắt được 5 GHz. Tên hoặc mật khẩu có `"` hay `\` thì viết `\"`, `\\` |
   | `BRIDGE_URL` | `http://<địa chỉ PC>:8090/box/v1/report`, dùng địa chỉ số, không dùng tên máy |
   | `BOX_TOKEN` | Chép đúng giá trị `BOX_TOKEN` trong `.env` |
   | `BOX_ID` | `box-1`, giống `box_id` trong `config.yaml` |

`secrets.h` không vào git. Tệp đã dịch `ceiling_box.bin` cũng chứa mật khẩu Wi-Fi: đừng gửi cho người khác.

### 4.2 Dịch

Mỗi lần sửa `secrets.h` đều phải **dịch lại rồi nạp lại**. Lần đầu Docker tải bộ công cụ khoảng 4,7 GB.

```powershell
docker run --rm -v "D:\SmartParkingLot\.claude\worktrees\ceiling-box\edge\ceiling_box\firmware:/project" -w /project espressif/idf:v5.5.3 idf.py build
```

Đạt khi có dòng `Project build complete`. Kiểm tra giờ của tệp là vừa xong:

```powershell
Get-Item ..\firmware\build\ceiling_box.bin
```

### 4.3 Nạp

1. Cài công cụ nạp, một lần:

   ```powershell
   python -m venv ..\firmware\.venv
   ```

   ```powershell
   ..\firmware\.venv\Scripts\python.exe -m pip install "esptool>=5,<6"
   ```

2. Tìm cổng COM. Chạy lệnh dưới **trước và sau** khi cắm USB; cổng mới hiện ra là của bo, thường tên
   `USB-SERIAL CH340 (COM5)`. Các cổng `Bluetooth` không phải.

   ```powershell
   Get-CimInstance Win32_PnPEntity | Where-Object Name -match '\(COM\d+\)' | Select-Object Name
   ```

3. Vào thư mục đã dịch và nạp, thay `COM5` bằng cổng của bạn. Dấu ngoặc kép quanh `@flash_args` là bắt buộc:

   ```powershell
   cd D:\SmartParkingLot\.claude\worktrees\ceiling-box\edge\ceiling_box\firmware\build
   ```

   ```powershell
   ..\.venv\Scripts\python.exe -m esptool --chip esp32 --port COM5 write-flash "@flash_args"
   ```

   Vài dòng cảnh báo `deprecated` về `--flash_mode` là vô hại. Đạt khi có `Hash of data verified` cho cả ba tệp.

   Nếu dừng ở `Connecting...`: giữ nút **IO0** trên đế, bấm rồi nhả **RST**, chạy lại lệnh, thả IO0 khi bắt đầu ghi.

### 4.4 Đọc log và xem ảnh đầu tiên

1. Quay về thư mục `bridge`, rồi mở log (vẫn thay `COM5` bằng cổng của bạn). Thoát log bằng `Ctrl+]`:

   ```powershell
   cd D:\SmartParkingLot\.claude\worktrees\ceiling-box\edge\ceiling_box\bridge
   ```

   ```powershell
   ..\firmware\.venv\Scripts\python.exe -m serial.tools.miniterm --rts 0 --dtr 0 COM5 115200
   ```

2. Bấm **RST** để xem từ đầu. So với các dòng 1, 2, 4 và 5 của [bảng kiểm tra](#71-đọc-log). Chưa có siêu âm nên
   `raw=no_echo` là đúng; `battery_mv` lúc này vô nghĩa. Cần thấy `photo=1 ok=1`.
3. Cửa sổ A phải hiện `box-1 is heard (firmware box-0.1.0)`.
4. Thoát log rồi xem ảnh mới nhất:

   ```powershell
   D:\SmartParkingLot\platform\.venv\Scripts\python.exe -m tools.calibrate preview
   ```

   ```powershell
   Invoke-Item ..\data\preview.jpg
   ```

   Ảnh phải xám, nét, không cháy sáng. Ảnh mờ: lau ống kính, xem đã bóc miếng nhựa chưa.

Cổng COM chỉ một chương trình dùng được: thoát log trước khi nạp lại. Nạp lại là làm lại bước 3 của mục 4.3.

## 5. Làm phần nguồn

Pin ngoài khay mỗi khi hàn. Chưa nối bo ở mục này.

1. Đo hai viên pin: mỗi viên 3,0–4,2 V, chênh nhau không quá 0,05 V.
2. Hàn khay pin (hai viên **song song**) vào TP4056: cực dương vào `B+`, cực âm vào `B−`.
3. Lắp pin, đo giữa `OUT+` và `OUT−`: phải 3,0–4,2 V và **đúng dấu**. Nếu bằng 0, cắm sạc USB vào TP4056 vài giây để
   mạch bảo vệ mở ra, rồi đo lại. Tháo pin.
4. Hàn `OUT+` → công tắc → `VIN+` của MT3608, và `OUT−` → `VIN−`.
5. **Chỉnh MT3608, đầu ra để hở.** Lắp pin, bật công tắc, đo `VOUT+` và `VOUT−`. Xoay biến trở tới khi được **5,0 V**
   (4,95–5,05 V). Biến trở có nhiều vòng; có thể phải xoay hơn chục vòng số đo mới đổi.
6. Tắt rồi bật công tắc, đo lại lần nữa. Vẫn 5,0 V thì cố định biến trở bằng một giọt keo.
7. Tắt công tắc, **tháo pin**.

## 6. Nối dây

```mermaid
flowchart LR
  B["Pin 18650 song song 3,0-4,2 V"] --> C["TP4056 có bảo vệ"]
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
| 5V, GND | `VOUT+`, `VOUT−` của MT3608 | Tụ 470 µF sát chân, **vạch trắng (cực âm) vào GND**. Tụ đỡ sụt áp khi Wi-Fi phát |
| 3V3, GND | VCC, GND của HC-SR04P | Cấp 3,3 V thì ECHO cũng ra 3,3 V, không cần chia áp |
| GPIO14 | TRIG | |
| GPIO13 | ECHO | |
| GPIO15 | Điểm giữa hai điện trở 100 kΩ | Một điện trở lên dây **sau công tắc, trước MT3608**; một điện trở xuống GND |
| GPIO4, GPIO12, GPIO0 | **Để trống** | GPIO4 là đèn flash; hai chân kia chọn chế độ khởi động |
| Khe thẻ nhớ | **Để trống** | Dùng chung chân 13, 14, 15 |

**Nếu là HC-SR04 thường (5 V):** VCC nối vào 5V thay vì 3V3, và ECHO **không** nối thẳng vào bo. Nối ECHO → 1 kΩ →
GPIO13, rồi GPIO13 → 2 kΩ → GND.

Các bước:

1. Hàn dây vào **mặt trên** của hàng chân (mặt có camera), để phía dưới vẫn cắm được vào đế nạp khi cần xem log.
2. Hàn theo bảng trên, bọc ống co nhiệt từng mối.
3. **Trước khi lắp pin**, đo thông mạch: 5V–GND, 3V3–GND và `OUT+`–`OUT−` đều không được chập.
   Đồng hồ kêu một tiếng ngắn rồi thôi là do tụ đang nạp, không phải chập.
4. Lắp pin, bật công tắc. Đo ngay: chân 5V được 5,0 V; chân 3V3 được 3,3 V; GPIO15 bằng nửa điện áp pin, không quá
   2,1 V. Có gì nóng hoặc sai số thì tắt và tháo pin.
5. Đặt vào vỏ: siêu âm nhìn **thẳng xuống**; camera nghiêng **20°**, cạnh dài của ảnh theo chiều dài xe; dây không bị
   kẹp; có lỗ luồn dây an toàn.

## 7. Thử trên bàn

Cầu nối đang chạy ở cửa sổ A, `mode: demo` trong `config.yaml`.

Muốn xem log: **tắt công tắc của hộp**, cắm bo vào đế MB, cắm USB, mở log như [mục 4.4](#44-đọc-log-và-xem-ảnh-đầu-tiên).
Khi chạy bằng USB, số đo pin sai (gần 0) và cầu nối có thể báo pin yếu: bỏ qua.

Khi chạy bằng pin không có log thì xem năm bản tin mới nhất. Cột `uptime_s` tụt về số nhỏ là hộp vừa khởi động lại:

```powershell
Import-Csv (Get-ChildItem ..\data\reports-*.csv | Select-Object -Last 1).FullName | Select-Object -Last 5 | Format-Table ts, mode, median_mm, battery_mv, rssi, uptime_s, camera_reason
```

Giờ trong mọi tệp ở `..\data`, cả tên ảnh, là giờ **UTC**: giờ Việt Nam trừ 7. Các công cụ `calibrate` và `trial` in giờ
địa phương.

**Không mở các tệp CSV trong `..\data` bằng Excel khi cầu nối đang chạy.** Excel khóa tệp và cầu nối không ghi được.
Chép ra chỗ khác rồi mở bản chép.

### 7.1 Đọc log

Kiểm tra theo đúng thứ tự này:

1. `box: firmware box-0.1.0, box-1, reset reason N`. N = 1 là vừa có điện. 9 là **sụt áp**: nguồn yếu, thường xảy ra
   lúc Wi-Fi phát. 4 đến 7 là treo hoặc lỗi; đọc các dòng ngay trước đó.
2. **Không** có dòng `no PSRAM`. Có dòng này thì hộp không bao giờ gửi được ảnh: đổi bo khác.
3. `box: battery_mv=...`, chỉ có nghĩa khi chạy bằng pin (xem cột `battery_mv` của lệnh trên). So với đồng hồ đo. `-1`
   đi kèm dòng `battery: not read`. Sai nhiều thì nghi có điện trở kéo lên ở GPIO15 (chân CMD của khe thẻ nhớ).
4. `net: Wi-Fi: connected, address ...` trong khoảng 6 giây.
   - Trước đó, `nothing can be sent: Wi-Fi is not connected` và vài dòng `send=1 photo=0 ok=0` là bình thường. Dòng
     `the router has not given the box an address` trong một hai giây cũng vậy; nếu còn mãi thì lỗi ở DHCP của router.
   - Không nối được thì `Wi-Fi: not connected, reason N` cho biết vì sao. 201: không thấy mạng (sai tên, hoặc mạng chỉ
     có 5 GHz). 15, 202 hoặc 204: thường là sai mật khẩu.
5. Ở chế độ demo, mỗi 2 giây một dòng `box: raw=free median_mm=2600 send=1 photo=1 ok=1 ms=...`.
   - `ok` chỉ có nghĩa ở dòng `send=1`. `send=0 photo=0 ok=0` là chưa tới lượt gửi: ở chế độ tiết kiệm là giữa hai bản
     tin; ở demo là hộp đang chờ 1 đến 30 giây sau một lần gửi hỏng.
   - `raw=no_echo`: đảo ECHO với TRIG, mất 3V3, hoặc vật nằm nghiêng.
   - `photo=0 ok=1` kèm `no photo (...)`: cáp camera lỏng hoặc thiếu điện. Hộp thử lại sau 60 giây.
   - `send=1 ok=0`: một dòng `net:` nói lý do. `nothing can be sent: ...` chỉ in một lần khi lý do đổi, nên có thể nằm
     phía trên: Wi-Fi chưa nối, router chưa cấp địa chỉ, hoặc `BRIDGE_URL` sai. Các lý do khác in mỗi lần: `401` sai
     mã, `404` sai `BOX_ID` hoặc đường dẫn, `no answer from <URL>` sai địa chỉ, tường lửa hoặc cầu nối chưa chạy.
6. Xem ảnh bằng `calibrate preview`: xám, nét, sáng vừa. Hộp chỉ bỏ khung hình đầu sau khi bật camera; ảnh đầu của
   một loạt quá sáng hoặc quá tối là dấu hiệu camera cần nhiều khung hơn để chỉnh sáng. Ghi lại nếu gặp.
7. Chuyển sang tiết kiệm ([mục 7.3](#73-dòng-điện-ở-chế-độ-tiết-kiệm)): một dòng `mode saver`, rồi `send=1 photo=0` mỗi
   10 giây và `send=0` ở giữa. Việc chuyển không tự sinh ra ảnh. Đưa một vật vào dưới hộp: ba dòng có `photo=1` rồi
   hết. Lặp lại ít nhất **năm lần**.
8. Sau 30 phút, trễ thêm tối đa 5 phút nếu đang gửi một loạt ảnh: một dòng `memory:`, một dòng `battery_mv` mới, rồi
   Wi-Fi nối lại.
   - Ở demo, một hai dòng `send=1 ok=0` theo sau là bình thường. Thời gian từ `battery_mv` tới `Wi-Fi: connected` phải
     **dưới 5,5 giây**; lâu hơn thì cầu nối có thể coi hộp mất liên lạc trong chốc lát (giới hạn 10 giây). Ở tiết kiệm
     thường không hỏng lượt nào.
   - Bộ nhớ: để hộp ở một chế độ, chỉ so các dòng `memory:` có cùng `mode=`, lấy lúc bản tin vẫn gửi được. Lúc khởi
     động không có dòng này, nên sau một giờ mới so được lần đầu. `heap` và `psram` dao động ít; chúng không được giảm
     đều qua từng dòng trong nhiều giờ.
   - `dma_block` phải từ **32 768** ở các dòng `mode=saver`, nếu không camera sẽ không bật lại được. Ở demo, camera
     đang chạy giữ khối đó nên số nhỏ hơn là bình thường. Ở tiết kiệm cũng có một ngoại lệ: dòng ghi đúng lúc đang gửi
     loạt ảnh (dòng trước nó có `photo=1`).
9. Rút điện bộ phát Wi-Fi rồi cắm lại; sau đó tắt cầu nối rồi bật lại. Hộp vẫn đo và tự nối lại: trong khoảng 35 giây sau
   khi cầu nối trở lại, trong khoảng 65 giây sau khi Wi-Fi mất lâu trở lại. Không có Wi-Fi thì hộp không chụp
   (`photo=0`). Không có cầu nối thì mỗi lần thử hộp chụp một ảnh, giữa các lần camera tắt.

Các dòng vô hại:

- `gpio: ... ISR service already installed` và `ledc: GPIO 0 is not usable, maybe conflict with others`, mỗi lần bật
  camera trừ lần đầu.
- `net: the kept connection was gone, trying a new one`.

### 7.2 Sai số siêu âm và góc nhìn camera

1. Hướng siêu âm vuông góc vào tường phẳng, hộp cách sàn và vật xung quanh ít nhất 0,8 m. Đo bằng thước từ **mặt đầu
   siêu âm** tới tường: 1000 mm.
2. Để yên ít nhất 40 giây (20 bản tin ở demo), rồi chạy. Sai số cần **trong 20 mm**:

   ```powershell
   D:\SmartParkingLot\platform\.venv\Scripts\python.exe -m tools.calibrate sonar --true-mm 1000
   ```

3. Làm lại với `--true-mm 1500` và `--true-mm 2600`. Có cảnh báo `the distances differ a lot` thì để yên thêm rồi chạy lại.
4. Dán thước nằm ngang lên tường, camera vuông góc và cách tường đúng 1,00 m. Chạy `calibrate preview`, đọc trên ảnh bề
   ngang nhìn thấy W (mét); làm tương tự với chiều dọc. Góc nhìn = 2 × arctan(W / 2). Thiết kế giả định 54° × 42°, tức
   thấy khoảng 1,02 m × 0,77 m.

### 7.3 Dòng điện ở chế độ tiết kiệm

Thử sớm, vì chưa ai biết ngủ nhẹ có chạy được với camera trên bo này không.

1. Chạy bằng **pin**. Mắc INA219 nối tiếp trên dây 5 V giữa MT3608 và bo. Dùng đồng hồ thường cũng được, nhưng dòng nhảy
   liên tục nên khó lấy trung bình, và sụt áp qua đồng hồ có thể làm bo khởi động lại.
2. Trong `config.yaml` đổi thành `mode: saver`, rồi dừng (`Ctrl+C`) và chạy lại cầu nối ở cửa sổ A:

   ```powershell
   notepad config.yaml
   ```

3. Chờ một phút, lấy trung bình trong 10 phút. Đạt: **≤ 22 mA**, và camera vẫn chụp sau ít nhất 5 lần đưa vật vào ra.
4. Không đạt: trong `firmware\main\app_main.c`, hàm `set_sleep`, thay `.light_sleep_enable = mode == BOX_SAVER` bằng
   `.light_sleep_enable = false`, dịch và nạp lại, đo lần nữa. Dự kiến khoảng 33 mA. Ghi rõ trong bảng kết quả.
5. Đổi lại `mode: demo` và chạy lại cầu nối.

### 7.4 Nối với dashboard

1. Đặt hộp nằm ngang, hướng vào tường cách 2,6 m, giữa hai bên trống. Mở C1-1 trên dashboard: *Ultrasonic* là `free`.
   *Camera* còn là `unknown` cho tới khi có ảnh nền (mục 8).
2. Giữ tấm bìa cứng to cách siêu âm khoảng 1,15 m, thay cho nóc xe: vài giây sau C1-1 thành `occupied`. Bỏ bìa ra: `free`.
3. Tắt công tắc: C1-1 phải thành `unknown` trong 30 giây. Làm lại ở chế độ tiết kiệm: trong 45 giây.

## 8. Lắp lên trần và hiệu chuẩn

Cần ô có trần 2,4–2,8 m, được phép gắn hộp, và đang **trống**. Dùng `mode: demo`.

### 8.1 Gắn hộp

1. Bật hộp, cầm lên sát chỗ định gắn, xem cột `rssi` bằng lệnh ở [mục 7](#7-thử-trên-bàn). Phải **lớn hơn −75** (−60 tốt
   hơn −75). Yếu hơn thì đặt thêm bộ phát Wi-Fi trước khi gắn.
2. Buộc **dây an toàn** trước, rồi mới gắn hộp: giữa ô, cách mép ô 2,5 m, cách hai vạch bên 1,25 m. Siêu âm thẳng xuống,
   camera nghiêng 20° về phía **tường trong**. Kéo thử cả đế lẫn dây.
3. Đo từ mặt siêu âm xuống sàn bằng thước, ghi số milimét vào `height_mm` trong `config.yaml` (2000–4000). Dừng rồi chạy lại
   cầu nối: nó chỉ đọc tệp này lúc khởi động. Ngưỡng có xe tự tính là `height_mm − 500`, không cần nạp lại hộp.
4. Kiểm tra bằng siêu âm, thay 2600 bằng số vừa đo:

   ```powershell
   D:\SmartParkingLot\platform\.venv\Scripts\python.exe -m tools.calibrate sonar --true-mm 2600
   ```

### 8.2 Đánh dấu sàn

Camera so từng ô vuông nhỏ của ảnh với ảnh ô trống. Sàn quá trơn thì không có gì để so: **xe có thể bị báo là trống**. Vì
vậy khi sàn trơn, cầu nối tự tắt nhánh camera và chỉ dùng siêu âm.

Sàn bê tông nhẵn hoặc sơn một màu thì dán vài dải băng dính, hoặc sơn vạch chéo, rải đều phần ô mà camera thấy. Lệnh ở
mục 8.4 cho biết đã đủ chưa.

### 8.3 Vẽ đa giác của ô

Đa giác cho biết phần nào của ảnh là ô đỗ. Phần ngoài bị bỏ qua.

1. Vẽ thử lên ảnh mới nhất, rồi mở ảnh ra xem. Lệnh chạy được cả khi chưa có ảnh nền:

   ```powershell
   D:\SmartParkingLot\platform\.venv\Scripts\python.exe -m tools.calibrate preview
   ```

   ```powershell
   Invoke-Item ..\data\preview.jpg
   ```

2. Đọc tọa độ các góc của ô theo thang `.1` đến `.9` ở mép trên (x) và mép trái (y).
3. Sửa `polygon` trong `config.yaml`: mỗi góc là `[x, y]`, đi vòng quanh ô, ít nhất ba góc. Bỏ ra ngoài lối đi, ô bên cạnh
   và tường.
4. Chạy lại bước 1 cho tới khi khung xanh ôm đúng phần ô.

### 8.4 Chụp ảnh nền của ô trống

1. Cầu nối đang chạy, ô trống. Trong **hai phút**, đổi mức sáng vài lần: đủ đèn, bớt đèn, thêm đèn pha hoặc đèn pin rọi
   từ ngoài. Người đứng **ngoài khung ảnh**.
2. Ngay sau đó, lấy 60 ảnh mới nhất, tức hai phút vừa rồi:

   ```powershell
   D:\SmartParkingLot\platform\.venv\Scripts\python.exe -m tools.calibrate references --count 60 --replace
   ```

   - Nếu ánh sáng không đổi thì 15 ảnh là đủ: bỏ `--count 60`.
   - Ảnh tối, cháy sáng, mờ hoặc hỏng bị bỏ qua và được đếm. Dưới 10 ảnh dùng được thì lệnh từ chối.
   - `--replace` chuyển ảnh nền cũ sang thư mục `references-<ngày giờ>` bên cạnh, không xóa.
3. Đọc ba thứ trong kết quả:
   - `taken from ... to ...` phải đúng là khoảng thời gian vừa rồi, khi ô trống;
   - `texture_share` từ 0,50 trở lên. Có `WARNING` thì quay lại [mục 8.2](#82-đánh-dấu-sàn);
   - `lowest sharpness`: ghi lại, dùng ở mục 8.5.
4. Mở thư mục và **xem từng ảnh**. Ảnh nào có xe, người hoặc đồ vật thì xóa:

   ```powershell
   Invoke-Item ..\data\references
   ```

5. Dừng và chạy lại cầu nối. Dòng `running with the sonar only` phải **không còn**. Chạy `calibrate preview`: phải ra
   `vote free`, gần như không có ô đỏ.

### 8.5 Thử che ống kính và tắt đèn

1. Che ống kính bằng một tờ giấy trắng mỏng, đủ sáng. Chờ vài giây rồi chạy `calibrate preview` và ghi số
   `sharpness`. (`preview` in sẵn số này, nên không có lệnh riêng cho ống kính.)
2. Mức `min_sharpness: 1.5` trong `config.yaml` lấy từ ảnh vẽ, chưa thử với ảnh thật. Đặt lại vào **giữa** hai số: lúc che
   và `lowest sharpness` của ảnh nền. Chạy lại cầu nối, rồi che ống kính lần nữa: `calibrate preview` phải ra `vote unknown`
   với `blurred` hoặc `too_dark`. Bỏ giấy ra: lại `vote free`.
3. Tắt đèn trong bãi: `calibrate preview` phải ra `too_dark`, và *Camera* trên dashboard thành `unknown`. Vẫn báo `free` hay
   `occupied` thì tăng `min_brightness` lên trên số `brightness` lúc tắt đèn, rồi chạy lại cầu nối.

### 8.6 Để ô trống một giờ

Ghi giờ bắt đầu, để ô trống một giờ rồi xem các lần đổi trạng thái:

```powershell
Get-Content ..\data\events.csv -Tail 10
```

Đạt khi trong giờ đó **không có dòng nào mới**. Mỗi dòng là một lần đổi trạng thái của một nguồn.

## 9. Đo với xe thật

20 lượt vào và 20 lượt ra, ít nhất hai loại xe, `mode: demo`. Chế độ tiết kiệm không dùng để so hai nguồn được, vì ở đó ảnh
được chụp *do* siêu âm đổi.

Công cụ đo phải chạy trên **chính PC đang chạy cầu nối**, để hai bên dùng chung một đồng hồ. PC ở xa ô thì một người đứng ở
ô gọi điện báo đúng lúc, người kia nhấn Enter.

1. Có số liệu thử từ trước thì cất đi để bắt đầu loạt mới. Tên mới phải chưa có trong thư mục:

   ```powershell
   Rename-Item ..\data\trials.csv trials-thu.csv
   ```

2. Chạy ở cửa sổ B, đăng nhập bằng tài khoản quản trị trong `platform\.env`. Mật khẩu không hiện khi gõ:

   ```powershell
   D:\SmartParkingLot\platform\.venv\Scripts\python.exe -m tools.trial run --api http://localhost:8100
   ```

3. Với mỗi lượt:
   - Nhấn **Enter đúng lúc xe dừng hẳn**, hoặc lúc **đuôi xe ra khỏi vạch**.
   - Gõ `v` (vào) hoặc `r` (ra). Bấm nhầm thì gõ `x`.
   - Ghi loại xe, Enter. Lượt đo được lưu ngay vào `..\data\trials.csv`.
   - Giữ nguyên xe và ô tới khi hiện kết quả của hai nguồn, tức 10 giây sau lần Enter đầu.
   - Báo `the platform did not take it` nghĩa là lượt đo **vẫn được lưu**, chỉ nền tảng chưa nhận. Nhấn Enter để gửi lại,
     hoặc `s` để bỏ qua.
4. Gõ `q` để dừng. Chạy lại lệnh bất cứ lúc nào để đo tiếp vào cùng tệp.
5. Xem kết quả, không cần đăng nhập:

   ```powershell
   D:\SmartParkingLot\platform\.venv\Scripts\python.exe -m tools.trial report
   ```

Đạt khi mỗi nguồn đúng **≥ 38/40**, p95 **< 5 giây**, dài nhất **≤ 10 giây**. Nếu p95 vượt 5 giây, giảm `measure_s` xuống
1–1,5 trong `config.yaml`, chạy lại cầu nối và đo lại từ đầu.

**Đọc số nào.**

- **Độ trễ chỉ lấy từ `trial report`.** Nó tính từ lúc bạn nhấn Enter tới lúc cầu nối xác nhận trạng thái. Với hộp giả, dữ
  liệu tới backend muộn hơn khoảng 0,1 giây.
- **Không dùng độ trễ trên trang Comparison của nền tảng.** Công cụ cố ý gửi trạng thái thật muộn 10 giây để nền tảng so với
  trạng thái đã ổn định. Vì vậy trang đó bỏ lỡ lần đổi thật và bắt vào một bản tin về sau. Thử với hộp giả: đổi thật mất
  2,5–3,8 giây, trang đó ghi 12–42 giây.
- Tỉ lệ đúng trên trang Comparison dùng được, nhưng trang đó **bỏ qua** `unknown`, còn `trial report` tính `unknown` là sai.
- `before` là nguồn đã báo đúng trước khi bạn nhấn Enter, vì nó thấy xe từ lúc đang lăn bánh. `never` là nguồn không báo
  đúng trước lượt sau. Cả hai không nằm trong p95, nên hãy ghi kèm số lượt `timed`.

## 10. Tình huống khó và pin

### 10.1 Tình huống khó

Với mỗi tình huống, giữ yên 30 giây rồi ghi cả hai nguồn trên dashboard vào bảng. Không có đáp án "phải đúng", trừ dòng tắt
đèn: camera chỉ biết *có vật*, chưa phân biệt được xe với thùng carton.

### 10.2 Thời gian dùng pin

Các số này là **tính ra, chưa đo**. Giả định: 6000 mAh dùng được 80 %, mạch nâng áp hiệu suất 85 %.

| Chế độ | Dòng trung bình ở 5 V (tính) | Thời gian (tính) | Thời gian đo được |
|---|---|---|---|
| Demo | 100–160 mA | khoảng 19–30 giờ | |
| Tiết kiệm | 13–22 mA | khoảng 6–10 ngày | |
| Tiết kiệm, không ngủ nhẹ được | khoảng 33 mA | khoảng 4 ngày | |

1. Tháo hộp xuống, sạc đầy, đặt `mode`, chạy cầu nối **trước**, bật hộp sau. Ghi ngày giờ.
2. PC phải bật suốt: tắt chế độ ngủ của Windows trong *Settings → System → Power* cho tới khi đo xong.
3. Dưới 3,4 V cầu nối báo `battery is low`. Hộp im hẳn là hết pin. Giờ kết thúc là dòng cuối của tệp mới nhất:

   ```powershell
   Import-Csv (Get-ChildItem ..\data\reports-*.csv | Select-Object -Last 1).FullName | Select-Object -Last 1
   ```

4. Ghi số thật vào [bảng kết quả](#11-bảng-kết-quả), rồi thay vào bảng pin ở mục 5 của
   [thiết kế](../../docs/superpowers/specs/2026-12-22-ceiling-box-design.md).

**Tắt hộp khi tắt PC.** Hộp nào cũng khởi động ở chế độ demo, và chỉ cầu nối mới chuyển được nó sang tiết kiệm. Nếu hộp khởi
động lại lúc PC đang tắt, nó tốn điện gần như ở demo cho tới khi cầu nối trả lời.

## 11. Bảng kết quả

Chép bảng sang tệp mới `edge/ceiling_box/RESULTS.md` rồi điền. **Ghi số đo được, kể cả khi không đạt.**

| Bước | Đo gì | Đạt khi | Đo được | Đạt? | Ngày, ghi chú |
|---|---|---|---|---|---|
| 1. Trên bàn (7.2) | Sai số siêu âm ở 1000 mm | ≤ 20 mm | | | |
| | Sai số siêu âm ở 1500 mm | ≤ 20 mm | | | |
| | Sai số siêu âm ở 2600 mm | ≤ 20 mm | | | |
| | Góc nhìn thật, ngang × dọc | Ghi lại, thay cho 54° × 42° | | | |
| 2. Ngủ nhẹ (7.3) | Dòng ở 5 V, tiết kiệm, trung bình 10 phút | ≤ 22 mA | | | |
| | Camera chụp được sau số lần bật tắt | ≥ 5 | | | |
| | Đọc pin tới khi có lại Wi-Fi (7.1, dòng 8) | < 5,5 s | | | |
| 3. Nền tảng (7.4) | C1-1 đổi theo tấm bìa | Có xe rồi trống | | | |
| | Tắt hộp tới khi `unknown`, demo | ≤ 30 s | | | |
| | Tắt hộp tới khi `unknown`, tiết kiệm | ≤ 45 s | | | |
| 4. Lắp trần (mục 8) | Độ cao H | 2,4–2,8 m | | | |
| | `rssi` tại ô | > −75 dBm | | | |
| | `texture_share` | ≥ 0,50 | | | |
| | `sharpness` thấp nhất của ảnh nền | Ghi lại | | | |
| | `sharpness` khi che ống kính | Ghi lại | | | |
| | `min_sharpness` chọn | Ở giữa hai số trên | | | |
| | Ô trống một giờ | 0 lần đổi trạng thái sai | | | |
| 5. Xe thật (mục 9) | Số lượt vào và ra, các loại xe | 20 + 20, ≥ 2 loại | | | |
| | Siêu âm đúng | ≥ 38/40 | | | |
| | Camera đúng | ≥ 38/40 | | | |
| | Siêu âm: p95, dài nhất, số lượt `timed` | < 5 s, ≤ 10 s | | | |
| | Camera: p95, dài nhất, số lượt `timed` | < 5 s, ≤ 10 s | | | |
| 6. Pin (10.2) | Demo tới khi cạn | Có số thật | | | |
| | Tiết kiệm tới khi cạn | Có số thật | | | |

| Tình huống khó (10.1) | Siêu âm báo | Camera báo | Ghi chú |
|---|---|---|---|
| Người đứng trong ô | | | |
| Thùng carton | | | |
| Xe máy | | | |
| Tắt đèn, ô trống | | | Camera **phải** là `unknown` |
| Tắt đèn, có xe | | | Camera **phải** là `unknown` |
| Xe đỗ lệch | | | |

## 12. Lỗi thường gặp

| Dấu hiệu | Nguyên nhân và cách sửa |
|---|---|
| Log của hộp: `401` | `BOX_TOKEN` trong `secrets.h` khác `.env` của cầu nối. Chép lại, dịch lại, nạp lại |
| Log: `404` | `BOX_ID` khác `box_id` trong `config.yaml`, hoặc `BRIDGE_URL` không kết thúc bằng `/box/v1/report` |
| Log: `no answer from http://...` | Làm lại phép thử bằng điện thoại ở mục 3.4. **Điện thoại cũng không vào được**: cầu nối chưa chạy, mạng PC là Public, thiếu quy tắc tường lửa, hoặc có quy tắc chặn Python (xem dưới bảng). **Điện thoại vào được**: `BRIDGE_URL` sai, thường do địa chỉ PC đã đổi |
| Điện thoại và PC cùng mạng mà vẫn không thấy nhau | Router bật cách ly thiết bị (*AP isolation*), hoặc hộp ở mạng khách. Dùng Wi-Fi chính |
| Hộp khởi động lại khi Wi-Fi phát, `reset reason 9` | Sụt áp. Tụ 470 µF phải sát chân 5V–GND và đúng cực; dây 5 V ngắn và to hơn; đo lại 5,0 V khi hộp đang chạy; sạc pin |
| `Wi-Fi: not connected, reason 201` | Sai tên mạng, hoặc mạng chỉ có 5 GHz |
| `Wi-Fi: not connected, reason 15`, `202` hoặc `204` | Thường là sai mật khẩu Wi-Fi |
| PC không hiện cổng COM | Cáp chỉ có dây sạc, hoặc thiếu trình điều khiển CH340. Đổi cáp trước |
| esptool dừng ở `Connecting...` | Giữ IO0, bấm RST, xem mục 4.3. Đang mở log thì thoát trước |
| Log toàn ký tự lạ | Sai tốc độ: phải là 115200 |
| Log im lặng khi mở miniterm | Thường do thiếu `--rts 0 --dtr 0`: đế nạp giữ bo ở trạng thái reset. Thêm vào rồi bấm RST |
| `raw=no_echo` mãi | Đảo TRIG với ECHO, mất 3V3, hoặc hướng vào vật nghiêng, vật mềm |
| `no photo (...)` hoặc `no PSRAM` | Cáp camera lỏng: tắt điện, mở chốt, cắm lại. `no PSRAM`: đổi bo |
| Cầu nối: `running with the sonar only` | Chưa có ảnh nền (mục 8.4), hoặc sàn quá trơn (mục 8.2) |
| Cầu nối: `cannot listen on port 8090` | Một cầu nối khác đang chạy. Đóng cửa sổ kia |
| Cầu nối: `wrong secrets` hoặc `cannot read config.yaml` | Đang ở sai thư mục. Vào thư mục `bridge`, xem mục 3 |
| Cầu nối: `could not write to ...` | Tệp CSV đang mở trong Excel, hoặc hết chỗ trên đĩa |
| Cầu nối: `has sent no photo for over ...` | Camera hỏng, siêu âm vẫn chạy. Xem dòng `no photo (...)` trong log của hộp |
| Hộp gửi được nhưng C1-1 vẫn `unknown` | Nền tảng chưa chạy, hoặc cầu nối không có dòng `MQTT ...: connected`. Xem mục 3.1. Vừa khởi động lại Mosquitto thì chờ một phút |
| Camera luôn báo có xe | Ảnh nền là của hộp giả (mục 3.2), hoặc hộp đã xê dịch: chụp lại ảnh nền |
| Camera báo trống khi có xe | Sàn trơn hoặc ảnh nền có lẫn xe. Xem lại mục 8.2 và 8.4 |
| `trial run`: `wrong user name or password` | Dùng `ADMIN_USERNAME`, `ADMIN_PASSWORD` trong `platform\.env` của kho này, không phải của `smartparkinglot` |

Tìm quy tắc chặn Python. Dòng nào có `Action` là `Block` thì xóa trong `wf.msc` (*Inbound Rules*), với quyền quản trị:

```powershell
Get-NetFirewallRule -DisplayName 'Python*' | Format-Table DisplayName, Action, Profile, Enabled
```

## 13. Tắt, bật lại, dựng trên máy khác

**Tắt:** tắt công tắc của hộp, `Ctrl+C` ở cửa sổ A, rồi dừng nền tảng. Dữ liệu được giữ lại:

```powershell
docker compose -p spl-box -f D:\SmartParkingLot\.claude\worktrees\ceiling-box\platform\docker-compose.yml -f D:\SmartParkingLot\.claude\worktrees\ceiling-box\edge\ceiling_box\compose.box.yml stop
```

**Bật lại:** nền tảng (mục 3.1, bước 1 và 2), cầu nối (mục 3.4), hộp sau cùng.

**Ảnh** chỉ nằm trên PC, trong `..\data\photos`, và tự xóa sau 30 ngày. Ảnh nền không bị xóa. Ảnh có thể có người: không đưa
lên mạng.

**Thử không cần hộp thật:** hộp giả nói chuyện với cầu nối y như hộp thật. Chỉ dùng khi **chưa
có số liệu thật**, vì ảnh vẽ sẽ lẫn vào `..\data`; dùng xong thì làm lại mục 3.2. Các kịch bản: `park`, `leave`, `dark`, `silent`.

```powershell
D:\SmartParkingLot\platform\.venv\Scripts\python.exe -m tools.fake_box --scenario park --seconds 30
```

**Dựng trên máy khác.** Các tệp sau không nằm trong git, phải tạo lại trong kho vừa tải về (`secrets.h` đã có ở mục 4.1):

1. `platform\.env`: chép từ `platform\.env.example`, thay mọi `CHANGEME` như README ở gốc kho, và đổi các dòng sau:

   | Dòng | Giá trị |
   |---|---|
   | `ENVIRONMENT` | `ceiling-box` |
   | `MQTT_PORT`, `POSTGRES_PORT` | `1893`, `5442` |
   | `BACKEND_PORT`, `FRONTEND_PORT` | `8100`, `3100` |
   | `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_WS_URL` | `http://localhost:8100`, `ws://localhost:8100` |
   | `CORS_ORIGINS` | `http://localhost:3100` |

2. `edge\ceiling_box\bridge\.env`: chép từ `.env.example`. `BOX_TOKEN` là chuỗi ngẫu nhiên từ 16 ký tự. Hai mật khẩu MQTT chép từ
   `sonar-c1` và `zone-c-1` trong `MQTT_USERS` của tệp trên.
3. `edge\ceiling_box\bridge\config.yaml`: chép từ `config.example.yaml`.
4. Tạo môi trường Python, từ gốc kho, rồi dùng `edge\ceiling_box\bridge\.venv\Scripts\python.exe` thay cho đường dẫn Python trong
   hướng dẫn:

   ```powershell
   python -m venv edge\ceiling_box\bridge\.venv
   ```

   ```powershell
   edge\ceiling_box\bridge\.venv\Scripts\python.exe -m pip install .\platform\shared\sp_schemas .\edge\ceiling_box\bridge
   ```

5. Lần bật nền tảng đầu tiên, thêm `--build` vào sau `up -d`.
