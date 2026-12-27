# Hộp trần báo ô đỗ: lắp, nạp, hiệu chuẩn và đo

Một hộp chạy pin gắn trên trần, giữa ô đỗ, có camera và siêu âm. Hộp gửi khoảng cách và ảnh qua Wi-Fi
về PC. Trên PC, chương trình **cầu nối** xét riêng từng nguồn rồi báo trạng thái của ô lên dashboard. Một cầu nối
phục vụ được mọi hộp của bãi, tối đa mỗi ô một hộp.

Các mục 1 đến 13 dựng **hộp đầu tiên**, `box-1` ở ô **C1-1**. Làm lần lượt từ mục 1. Khi hộp đó đã chạy tốt thì sang
[mục 14](#14-nhiều-hộp-và-cả-bãi) để thêm hộp. Lý do của từng lựa chọn nằm trong
[thiết kế một hộp](../../docs/superpowers/specs/2026-12-22-ceiling-box-design.md) và
[thiết kế nhiều hộp](../../docs/superpowers/specs/2026-12-27-many-boxes-design.md). Phần cứng **chưa được chạy
thử lần nào**: phần mềm mới chạy với hộp giả, còn số pin và góc nhìn camera là số tính.

| Mục | Việc | Cần |
|---|---|---|
| [1](#1-an-toàn) | An toàn | Đọc trước khi cầm mỏ hàn |
| [2](#2-linh-kiện-và-dụng-cụ) | Linh kiện và dụng cụ | |
| [3](#3-chuẩn-bị-pc) | Chuẩn bị PC | PC |
| [4](#4-nạp-firmware) | Nạp firmware, thử camera và Wi-Fi | Bo, đế nạp, cáp USB |
| [5](#5-làm-phần-nguồn) | Làm phần nguồn | Pin, mỏ hàn, đồng hồ đo |
| [6](#6-nối-dây) | Nối dây | |
| [7](#7-thử-trên-bàn) | Thử trên bàn | Cả hộp |
| [8](#8-lắp-lên-trần-và-hiệu-chuẩn) | Lắp trần, hiệu chuẩn | Ô thật, đang trống; một ô tô ở mục 8.5 |
| [9](#9-đo-với-xe-thật) | Đo với xe thật | Ít nhất hai loại xe |
| [10](#10-tình-huống-khó-và-pin) | Tình huống khó, pin | |
| [11](#11-bảng-kết-quả) | Bảng kết quả để điền | |
| [12](#12-lỗi-thường-gặp) | Lỗi thường gặp | |
| [13](#13-tắt-bật-lại-dựng-trên-máy-khác) | Tắt, bật lại, dựng trên máy khác | |
| [14](#14-nhiều-hộp-và-cả-bãi) | Nhiều hộp và cả bãi | Hộp đầu đã qua mục 9 |

## 1. An toàn

**Pin 18650 cháy được.** Pin bị chập, đấu ngược hoặc sạc sai có thể bốc lửa.

- Chỉ dùng pin có thương hiệu, **cùng loại, cùng tuổi**. Bỏ pin phồng, móp, rách vỏ hoặc nóng bất thường.
- Trước khi mắc song song, đo từng viên. Hai viên phải **cùng mức điện áp**, chênh không quá 0,05 V. Chênh
  nhiều thì viên cao xả ồ ạt sang viên thấp. Sạc riêng từng viên cho bằng nhau rồi mới lắp.
- Đánh dấu **cực dương và cực âm** trên khay trước khi hàn, đo lại bằng đồng hồ. Đấu ngược là hỏng mạch ngay.
- **Hai viên pin luôn phải lắp cùng chiều: một viên ngược là hai viên chập thẳng vào nhau qua khay.** Dòng lên tới hàng chục
  ampe (số tính). Mạch bảo vệ của TP4056 nằm sau khay nên không ngắt được dòng này; chỉ cầu chì của từng viên ngắt được.
- **Mỗi lần lắp pin:** công tắc tắt, nhìn dấu + trên pin và trên khay, lắp **từng viên một**. Có viên nào ấm lên, xì hoặc có
  mùi thì **lấy pin ra ngay**, tìm ra lỗi rồi mới lắp lại. Cầu chì đứt cũng vậy: tìm ra lỗi rồi mới thay.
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

Dòng 1–8 lấy từ mục 5 của thiết kế; dòng 9 chỉ để đo dòng điện ở [mục 7.3](#73-dòng-điện-ở-chế-độ-tiết-kiệm). Giá là ước
tính.

| # | Linh kiện | SL | USD |
|---|---|---|---|
| 1 | ESP32-CAM AI-Thinker (camera OV2640) kèm đế nạp ESP32-CAM-MB | 1 | 10 |
| 2 | HC-SR04**P** (bản chạy 3–5,5 V) | 2 (1 dự phòng) | 4 |
| 3 | Pin 18650 3000 mAh có thương hiệu, cùng loại, cùng tuổi | 2 | 8 |
| 4 | Khay pin 18650 có **dây riêng cho từng viên** (hoặc hai khay đơn), và mạch sạc TP4056 **có bảo vệ** (có chân OUT+ và OUT−) | 1 bộ | 2 |
| 5 | Mạch nâng áp MT3608 | 1 | 1 |
| 6 | Tụ 470 µF/10 V, điện trở 2 × 100 kΩ, công tắc, dây | 1 bộ | 2 |
| 7 | Vỏ in 3D khoảng 130 × 80 × 50 mm và đế gắn trần, **bạn tự thiết kế** ([mục 6.1](#61-vỏ-hộp)) | 1 | 4 |
| 8 | Cầu chì ô tô loại *mini* **2 A** (trên vỏ ghi 32 V) và đế cầu chì có sẵn dây | 2 bộ, thêm 3 cầu chì dự phòng | 2 |
| 9 | Điện trở 1 Ω (1 %, 1 W), 47 kΩ và 220 Ω (¼ W), thêm một tụ 470 µF/10 V **mới** | 1 bộ | 1 |
| | **Tổng** | | **khoảng 34** |

**Vì sao 2 A** (số tính). Mỗi cầu chì phải chịu được cả dòng của hộp, phòng khi chỉ còn một viên: TP4056 sạc tối đa 1 A, và lúc
Wi-Fi phát hộp lấy từ pin cũng khoảng 1 A. 2 A là gấp đôi mức đó. Khi một viên lắp ngược, dòng hàng chục ampe đi qua cả hai cầu
chì và làm chúng đứt trong vài phần trăm giây. Không mua được loại 2 A thì dùng 3 A. Đừng dùng loại lớn hơn, đừng nối tắt.

Dụng cụ: mỏ hàn, đồng hồ đo điện, tua vít nhỏ, ống co nhiệt, dây an toàn, thước dây, cáp USB **có dây dữ
liệu** (cáp chỉ sạc thì PC không thấy bo), băng dính sáng màu để đánh dấu sàn, nhiệt kế đo không khí. Đồng hồ
phải có thang mV một chiều.

## 3. Chuẩn bị PC

Mọi lệnh dùng cho PowerShell. Kho mã nằm ở `D:\SmartParkingLot\.claude\worktrees\ceiling-box`; nếu của bạn ở
chỗ khác, thay cả cụm đó trong các lệnh.

**Hộp phải có một worktree hoặc một bản clone riêng. Không bao giờ dùng `D:\SmartParkingLot`**, kể cả sau khi nhánh này đã gộp
vào `main`. `platform\.env` ở đó là của hệ thống `smartparkinglot` đang chạy: cổng sẽ trùng nhau, cơ sở dữ liệu của `spl-box`
không nhận mật khẩu, và ghi đè tệp đó là mất bản duy nhất chứa các mật khẩu của hệ thống kia. Vì vậy, khi gộp nhánh hãy **giữ lại
worktree này**. Hướng dẫn chỉ mượn chương trình Python đã cài ở `D:\SmartParkingLot\platform\.venv`.

Mở **hai cửa sổ PowerShell**, cả hai đều vào thư mục cầu nối:

```powershell
cd D:\SmartParkingLot\.claude\worktrees\ceiling-box\edge\ceiling_box\bridge
```

- **Cửa sổ A** chỉ để chạy cầu nối.
- **Cửa sổ B** để chạy mọi lệnh khác. Đường dẫn `..\data` trong hướng dẫn tính từ thư mục này.

Mỗi hộp có một thư mục riêng mang tên nó: ảnh, ảnh nền và số liệu của `box-1` nằm trong `..\data\box-1`.

### 3.1 Bật nền tảng

Hộp dùng một nền tảng riêng tên `spl-box`, không đụng tới `smartparkinglot` đang chạy. Lệnh nào của nó cũng
phải có `-p spl-box` và **cả hai** tệp `-f`; thiếu tệp thứ hai thì backend không chạy được.

1. Kiểm tra đúng kho. Lệnh phải in đúng `ENVIRONMENT=ceiling-box`:

   ```powershell
   (Select-String -Path D:\SmartParkingLot\.claude\worktrees\ceiling-box\platform\.env -Pattern '^ENVIRONMENT=').Line
   ```

   In ra tên khác thì **dừng lại, đừng chạy lệnh nào tiếp**: đó là tệp của một hệ thống khác. Báo không tìm thấy tệp thì làm phần
   *Dựng trên máy khác* ở [mục 13](#13-tắt-bật-lại-dựng-trên-máy-khác) trước.

2. Mở Docker Desktop, rồi bật nền tảng:

   ```powershell
   docker compose -p spl-box -f D:\SmartParkingLot\.claude\worktrees\ceiling-box\platform\docker-compose.yml -f D:\SmartParkingLot\.claude\worktrees\ceiling-box\edge\ceiling_box\compose.box.yml up -d mosquitto db redis backend frontend
   ```

3. Chờ tới khi cả năm dòng đều `healthy`:

   ```powershell
   docker compose -p spl-box -f D:\SmartParkingLot\.claude\worktrees\ceiling-box\platform\docker-compose.yml -f D:\SmartParkingLot\.claude\worktrees\ceiling-box\edge\ceiling_box\compose.box.yml ps
   ```

4. Tạo khu và ô, đặt mọi ô theo siêu âm. Chạy lại nhiều lần cũng được. Kết quả phải là
   `7 zones, 60 bays, all primary=ultrasonic`:

   ```powershell
   Get-Content D:\SmartParkingLot\.claude\worktrees\ceiling-box\edge\ceiling_box\prepare_stack.py | docker compose -p spl-box -f D:\SmartParkingLot\.claude\worktrees\ceiling-box\platform\docker-compose.yml -f D:\SmartParkingLot\.claude\worktrees\ceiling-box\edge\ceiling_box\compose.box.yml exec -T backend python -
   ```

5. Mở http://localhost:3100/admin, đăng nhập bằng `ADMIN_USERNAME` và `ADMIN_PASSWORD` trong
   `D:\SmartParkingLot\.claude\worktrees\ceiling-box\platform\.env`. Bấm ô **C1-1**: khung bên trái hiện riêng
   *Camera* và *Ultrasonic*. Ô nào chưa có hộp thì luôn là `unknown`.

### 3.2 Dọn dữ liệu của hộp giả

Trước hộp thật, phần mềm được thử bằng một **hộp giả** gửi ảnh vẽ bằng máy. Phải dọn ảnh đó đi **trước lần
chạy đầu tiên của camera thật**. Nếu không, camera thật bị đem so với ảnh vẽ và gần như lúc nào cũng báo có xe.

Làm trước khi hộp thật **đầu tiên** gửi bản tin đầu tiên, lúc cầu nối chưa chạy. Thư mục `data` là của mọi hộp, nên khi đã có một hộp
thật thì chỉ cất thư mục của riêng hộp giả, ví dụ `data\box-2`, và bỏ qua bước 2.

1. Cất ảnh và số liệu của hộp giả sang bên cạnh. Lệnh đổi tên thư mục `data` thành `data-gia-<ngày giờ>`, không xóa gì.
   Báo `does not exist` nghĩa là chưa có dữ liệu nào:

   ```powershell
   Rename-Item D:\SmartParkingLot\.claude\worktrees\ceiling-box\edge\ceiling_box\data "data-gia-$(Get-Date -Format yyyyMMdd-HHmmss)"
   ```

   Lỡ chạy lại khi đã có ảnh thật cũng không mất gì: ảnh thật nằm trong thư mục `data-gia-...` mới nhất. Dừng cầu nối rồi đổi
   tên nó về `data` (nếu đã có thư mục `data` mới thì đổi tên thư mục mới đó đi trước).

   Khi không cần dữ liệu giả nữa, xóa cả thư mục bằng một lệnh. Mở thư mục ra xem cho chắc, rồi thay tên trong lệnh bằng tên
   thật:

   ```powershell
   Remove-Item -Recurse D:\SmartParkingLot\.claude\worktrees\ceiling-box\edge\ceiling_box\data-gia-20261223-010000
   ```

2. Xóa lịch sử trạng thái trong cơ sở dữ liệu của `spl-box`, nếu không trang Comparison sẽ tính cả hộp giả. Lệnh này **xóa
   hẳn**, kể cả các lượt đo đã gửi, nên không chạy lại khi đã có số liệu thật:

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

Cầu nối đọc ba tệp trong thư mục `bridge`, không tệp nào vào git. Chưa có, hoặc còn tệp từ bản chỉ có một hộp, thì xem
[mục 13](#13-tắt-bật-lại-dựng-trên-máy-khác).

| Tệp | Chứa gì |
|---|---|
| `config.yaml` | Các khu, mỗi khu có những hộp nào. Mỗi hộp: tên (`id`), ô (`bay`), chỗ trong khu (`sensor_index`), và nếu cần thì `height_mm`, `polygon` riêng |
| `box-tokens.yaml` | Mã riêng của từng hộp, do lệnh `tools.tokens` tạo ra |
| `.env` | Mật khẩu MQTT của các nút mà cầu nối nói thay |

1. Trong **cửa sổ A**:

   ```powershell
   D:\SmartParkingLot\platform\.venv\Scripts\python.exe -m box_bridge --config config.yaml
   ```

   Phải thấy `MQTT sonar-c1: connected`, `MQTT zone-c-1: connected` và `1 box(es); listening on 0.0.0.0:8090`. Dòng
   `no reference photos ... running with the sonar only for box-1` là bình thường khi chưa hiệu chuẩn, và
   `not heard yet: box-1` là bình thường khi hộp chưa bật. Dừng bằng `Ctrl+C`.

   Nếu Windows hỏi có cho Python dùng mạng không: chỉ chọn *Private networks*, bỏ *Public networks*, rồi bấm *Allow*. Đừng
   bấm Cancel, vì Windows sẽ tạo quy tắc **chặn** Python, và quy tắc chặn thắng quy tắc của cổng 8090.

   *Allow* ở đây mở **mọi cổng** mà chương trình Python này dùng, không chỉ 8090, cho các máy trong mạng Private. Chỉ làm vậy
   ở mạng bạn tin. Khi không dùng hộp nữa, xóa các quy tắc `Python` vừa có thêm trong `wf.msc` (*Inbound Rules*), với quyền
   quản trị.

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

2. Tạo mã cho mọi hộp có trong `config.yaml`, rồi mở tệp mã. Chạy lại lệnh đầu bao nhiêu lần cũng được: hộp đã có mã thì giữ
   nguyên mã cũ. Cầu nối chỉ đọc tệp này lúc khởi động:

   ```powershell
   D:\SmartParkingLot\platform\.venv\Scripts\python.exe -m tools.tokens
   ```

   ```powershell
   notepad box-tokens.yaml
   ```

3. Tự điền năm dòng của `secrets.h`, giữ nguyên dấu ngoặc kép:

   | Dòng | Điền |
   |---|---|
   | `WIFI_SSID`, `WIFI_PASSWORD` | Wi-Fi **2,4 GHz**, cùng mạng với PC. ESP32 không bắt được 5 GHz. Chỉ dùng Wi-Fi bạn quản lý, vì đường truyền không mã hóa ([mục 13](#13-tắt-bật-lại-dựng-trên-máy-khác)). Tên hoặc mật khẩu có `"` hay `\` thì viết `\"`, `\\` |
   | `BRIDGE_URL` | `http://<địa chỉ PC>:8090/box/v1/report`, dùng địa chỉ số, không dùng tên máy |
   | `BOX_ID` | `box-1`, giống `id` của hộp trong `config.yaml` |
   | `BOX_TOKEN` | Mã nằm cạnh đúng tên hộp đó trong `box-tokens.yaml` |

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
3. Cửa sổ A phải hiện `box-1 is heard (firmware box-0.2.0)`.
4. Thoát log rồi xem ảnh mới nhất:

   ```powershell
   D:\SmartParkingLot\platform\.venv\Scripts\python.exe -m tools.calibrate preview
   ```

   ```powershell
   Invoke-Item ..\data\box-1\preview.jpg
   ```

   Ảnh phải xám, nét, không cháy sáng. Ảnh mờ: lau ống kính, xem đã bóc miếng nhựa chưa.

   Lúc này lệnh in `brightness` (độ sáng), `sharpness` (độ nét) và `no references yet, so no vote`. Khi đã có ảnh nền (mục 8.4),
   nó in thêm `fill_ratio`: tỉ lệ ô vuông trong ô đỗ trông khác lúc trống. Tới 0,25 là `vote free`, từ 0,45 là
   `vote occupied`. Ở giữa là `vote none (dead_zone)`: camera chưa chắc nên không bỏ phiếu, trạng thái cũ được giữ.

Cổng COM chỉ một chương trình dùng được: thoát log trước khi nạp lại. Nạp lại là làm lại bước 3 của mục 4.3.

## 5. Làm phần nguồn

Pin ngoài khay mỗi khi hàn. Chưa nối bo ở mục này.

1. Đo hai viên pin: mỗi viên 3,0–4,2 V, chênh nhau không quá 0,05 V.
2. Làm phần khay, **chưa nối TP4056**. Hai viên mắc **song song**, mỗi viên có cầu chì riêng:
   - dây dương của mỗi viên đi qua **một cầu chì**, rồi đầu ra của hai cầu chì nối chung thành **dây dương chung**;
   - hai dây âm nối chung thành **dây âm chung**.

   Khay đôi chỉ có hai dây ra là đã nối sẵn bên trong, không gắn cầu chì riêng được. Dùng khay có bốn dây hoặc hai khay đơn.
3. **Thử chiều từng ngăn.** Lắp **một viên** vào ngăn thứ nhất, đo giữa dây dương chung và dây âm chung: phải 3,0–4,2 V, **đúng
   dấu**. Tháo ra rồi làm lại với ngăn thứ hai, cũng chỉ một viên. Bằng 0 là cầu chì đứt hoặc hở mạch. Sai dấu là ngăn đó hàn
   ngược: sửa lại trước khi làm tiếp. Tháo pin.
4. Hàn dây dương chung vào `B+`, dây âm chung vào `B−` của TP4056.
5. Lắp pin (**cùng chiều, từng viên một**), đo giữa `OUT+` và `OUT−`: phải 3,0–4,2 V và **đúng dấu**. Nếu bằng 0, cắm sạc USB
   vào TP4056 vài giây để mạch bảo vệ mở ra, rồi đo lại. Tháo pin.
6. Hàn `OUT+` → công tắc → `VIN+` của MT3608, và `OUT−` → `VIN−`.
7. **Chỉnh MT3608, đầu ra để hở.** Lắp pin (**cùng chiều, từng viên một**), bật công tắc, đo `VOUT+` và `VOUT−`. Xoay biến trở
   tới khi được **5,0 V** (4,95–5,05 V). Biến trở có nhiều vòng; có thể phải xoay hơn chục vòng số đo mới đổi.
8. Tắt rồi bật công tắc, đo lại lần nữa. Vẫn 5,0 V thì cố định biến trở bằng một giọt keo.
9. Tắt công tắc, **tháo pin**.

## 6. Nối dây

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
4. Lắp pin (**cùng chiều, từng viên một**), bật công tắc. Đo ngay: chân 5V được 5,0 V; chân 3V3 được 3,3 V;
   GPIO15 bằng nửa điện áp pin, không quá 2,1 V. Có gì nóng hoặc sai số thì tắt và tháo pin.
5. Đặt vào vỏ: siêu âm nhìn **thẳng xuống**; camera nghiêng **20°**, cạnh dài của ảnh theo chiều dài xe; dây không bị
   kẹp; có lỗ luồn dây an toàn.

### 6.1 Vỏ hộp

Kho này **không có mô hình 3D**: bạn tự vẽ và in. Mục 7 chưa cần vỏ, mục 8 thì cần. Những chỗ quan trọng:

- **Kích thước ngoài** khoảng 130 × 80 × 50 mm. Thứ to nhất là khay hai pin, khoảng 77 × 41 × 20 mm.
- **Siêu âm:** hai lỗ tròn khoảng 16 mm, tâm cách nhau khoảng 26 mm, mặt này song song với sàn. Hai đầu siêu âm phải ngang mặt vỏ
  hoặc nhô ra; thụt vào trong thì sóng dội ngay ở mép lỗ.
- **Camera:** mặt gắn nghiêng 20°, tốt nhất là khớp chỉnh được 0–30°. Lỗ loe rộng ra ngoài, hơn góc nhìn 54° × 42°, để viền vỏ
  không lọt vào ảnh.
- **Khe** cho công tắc và cổng sạc của TP4056, với tới được khi hộp đã đóng.
- **Chừa chỗ cho hai đế cầu chì**, với tới được khi mở nắp. Dấu + của từng ngăn pin phải nhìn thấy được khi lắp pin.
- **Dây an toàn** luồn qua thân vỏ, không buộc vào nắp. Nắp bắt vít, vì phải mở ra để cắm bo vào đế nạp khi cần xem log.
- Đừng để pin hay tấm kim loại sát ăng-ten của bo.

Kích thước mô-đun ở trên là số thường gặp. **Đo linh kiện của bạn trước khi in.**

## 7. Thử trên bàn

Cầu nối đang chạy ở cửa sổ A, `mode: demo` trong `config.yaml`.

Muốn xem log: **tắt công tắc của hộp**, cắm bo vào đế MB, cắm USB, mở log như [mục 4.4](#44-đọc-log-và-xem-ảnh-đầu-tiên).
Khi chạy bằng USB, số đo pin sai (gần 0) và cầu nối có thể báo pin yếu: bỏ qua.

Khi chạy bằng pin không có log thì xem năm bản tin mới nhất. Cột `uptime_s` tụt về số nhỏ là hộp vừa khởi động lại:

```powershell
Import-Csv (Get-ChildItem ..\data\box-1\reports-*.csv | Select-Object -Last 1).FullName | Select-Object -Last 5 | Format-Table ts, mode, median_mm, battery_mv, rssi, uptime_s, camera_reason
```

Giờ trong mọi tệp ở `..\data`, cả tên ảnh, là giờ **UTC**: giờ Việt Nam trừ 7. Các công cụ `calibrate` và `trial` in giờ
địa phương.

**Không mở các tệp CSV trong `..\data` bằng Excel khi cầu nối đang chạy.** Excel khóa tệp và cầu nối không ghi được.
Chép ra chỗ khác rồi mở bản chép.

### 7.1 Đọc log

Kiểm tra theo đúng thứ tự này:

1. `box: firmware box-0.2.0, box-1, reset reason N`. N = 1 là vừa có điện. 9 là **sụt áp**: nguồn yếu, thường xảy ra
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
   - `photo=0 ok=1` kèm `no photo (...)`: cáp camera lỏng hoặc thiếu điện. Hộp thử lại sau 20 giây; hỏng liên tiếp thì mỗi 60
     giây một lần. Chụp được một ảnh là tính lại từ đầu. Ở demo, hỏng một lần thì camera vẫn giữ trạng thái; hỏng hai lần liền
     thì quá 30 giây không có ảnh và cầu nối báo camera `unknown`.
   - `send=1 ok=0`: một dòng `net:` nói lý do. `nothing can be sent: ...` chỉ in một lần khi lý do đổi, nên có thể nằm
     phía trên: Wi-Fi chưa nối, router chưa cấp địa chỉ, hoặc `BRIDGE_URL` sai. Các lý do khác in mỗi lần: `401` mã
     không có trong `box-tokens.yaml`, `404` mã của hộp khác hoặc sai đường dẫn, `no answer from <URL>` sai địa chỉ, tường lửa hoặc cầu nối chưa chạy.
6. Xem ảnh bằng `calibrate preview`: xám, nét, sáng vừa. Mỗi lần bật camera, hộp bỏ 8 khung hình đầu để camera tự chỉnh sáng,
   mất khoảng 0,65 giây (số tính), nên `ms=` của lượt đó lớn hơn các lượt sau. Nếu ảnh đầu của một loạt vẫn sáng hơn hoặc tối hơn
   hẳn các ảnh sau thì ghi lại, và tăng `WARM_UP_FRAMES` trong `firmware\main\camera.c` lên 16, dịch và nạp lại.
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
   siêu âm** tới tường: 1000 mm. Đọc nhiệt độ không khí cạnh hộp.
2. Để yên ít nhất 40 giây (20 bản tin ở demo), rồi chạy, thay 28 bằng nhiệt độ vừa đọc (°C, số lẻ dùng dấu chấm). Sai số
   **đã hiệu chỉnh** cần **trong 20 mm**:

   ```powershell
   D:\SmartParkingLot\platform\.venv\Scripts\python.exe -m tools.calibrate sonar --true-mm 1000 --air-c 28
   ```

   Hộp tính khoảng cách với vận tốc âm cố định 343 m/s, đúng ở khoảng 19 °C; trời nóng hơn thì âm đi nhanh hơn và hộp đọc
   **ngắn** đi, ở 28 °C là 15, 23 và 39 mm cho 1000, 1500 và 2600 mm. Việc báo có xe hay trống không bị ảnh hưởng, vì khoảng hở
   là 500 mm.
3. Làm lại với `--true-mm 1500` và `--true-mm 2600`. Có cảnh báo `the distances differ a lot` thì để yên thêm rồi chạy lại.
4. Dán thước nằm ngang lên tường, camera vuông góc và cách tường đúng 1,00 m. Chạy `calibrate preview`, đọc trên ảnh bề
   ngang nhìn thấy W (mét); làm tương tự với chiều dọc. Góc nhìn = 2 × arctan(W / 2). Thiết kế giả định 54° × 42°, tức
   thấy khoảng 1,02 m × 0,77 m.

### 7.3 Dòng điện ở chế độ tiết kiệm

Thử sớm, vì chưa ai biết ngủ nhẹ có chạy được với camera trên bo này không.

Dòng nhảy liên tục nên đồng hồ không đọc thẳng được. Vì vậy cho dòng chạy qua một điện trở 1 Ω, để một tụ lấy trung bình điện
áp trên nó, rồi đọc tụ: **1 mV là 1 mA**.

Chỉ chạy bằng **pin** trong cả mục này. **Không cắm USB** vào bo hay đế nạp: điện từ USB không qua điện trở, nên số đo sai. Chỉ có
một ngoại lệ là nạp lại firmware ở bước 8: tắt công tắc, **tháo pin**, cắm USB, nạp, rồi **rút USB** trước khi lắp pin.

1. Tắt công tắc, tháo pin. Gỡ dây 5 V của bo khỏi `VOUT+` của MT3608, rồi hàn mạch đo:
   - điện trở 1 Ω vào `VOUT+`. Đầu này gọi là **A**, đầu kia là **B**;
   - từ A qua điện trở 47 kΩ tới **cực dương** của tụ 470 µF mới;
   - **cực âm** của tụ (vạch trắng) vào B.

   Hàn 47 kΩ và tụ sát hai chân của điện trở 1 Ω. Tụ ở chân 5V của bo vẫn để nguyên.
2. **Thử mạch đo trước khi nối bo.** Nối tạm 220 Ω giữa B và `VOUT−`. Đồng hồ ở thang mV một chiều, que đỏ vào cực dương của tụ,
   que đen vào cực âm. Lắp pin (**cùng chiều, từng viên một**), bật công tắc, **để đồng hồ nối suốt ba phút** rồi mới đọc: phải được
   **21–24 mV**. Sau đó đo thẳng trên điện trở 1 Ω, cùng thang đo, que đỏ ở A: hai số không được chênh quá **0,5 mV**.

   Phải nối suốt, vì đồng hồ rẻ có điện trở vào 1 MΩ kéo điện áp của tụ xuống từ từ, tổng cộng khoảng 4,5 %, tức 1 mV (số tính).
   Chạm que vào rồi đọc ngay thì không thấy lỗi này. Tụ bị rò cũng cho số thấp hơn: thay tụ khác. Vẫn thấp thì lấy số trên điện trở
   chia số trên tụ, và nhân mọi số đo sau này với tỉ lệ đó.
3. Tắt công tắc, tháo pin. Gỡ 220 Ω, nối dây 5 V của bo vào B.
4. Trong `config.yaml` đổi thành `mode: saver`, rồi dừng (`Ctrl+C`) và chạy lại cầu nối ở cửa sổ A:

   ```powershell
   notepad config.yaml
   ```

5. Lắp pin (**cùng chiều, từng viên một**), bật công tắc, ghi giờ. Để đồng hồ nối suốt vào tụ và không động vào gì dưới hộp. Chờ
   **ba phút** kể từ khi cột `mode` (lệnh ở [mục 7](#7-thử-trên-bàn)) là `saver`, rồi ghi số mV **mỗi phút một lần trong mười phút**
   và lấy trung bình. Một số vọt lên là lúc hộp chụp ảnh định kỳ: **vẫn tính**.
6. Xem lại cột `uptime_s` bằng lệnh đó. Số ở dòng cuối phải gần bằng số giây từ lúc bật công tắc. Nhỏ hơn hẳn là hộp đã khởi động
   lại giữa chừng, và lần đo này bỏ. Điện trở 1 Ω lấy mất 0,3–0,4 V lúc hộp ăn dòng mạnh nhất; bo còn khoảng 4,6 V, tính ra vẫn đủ.
7. Đạt: trung bình **≤ 22 mV**, và camera vẫn chụp sau ít nhất năm lần đưa vật vào ra (dòng 7 của [mục 7.1](#71-đọc-log)). Trung
   bình từ 20 đến 24 mV là sát ngưỡng: đọc thêm mười phút nữa, vì ảnh chụp định kỳ có thể làm lệch 1–2 mV.
8. Không đạt: trong `firmware\main\app_main.c`, hàm `set_sleep`, thay `.light_sleep_enable = mode == BOX_SAVER` bằng
   `.light_sleep_enable = false`. Dịch, nạp lại đúng như ngoại lệ ở đầu mục này, rồi đo lần nữa từ bước 5. Dự kiến khoảng 33 mA.
   Ghi rõ trong bảng kết quả.
9. Xong thì đổi lại `mode: demo` và chạy lại cầu nối. Tắt công tắc, tháo pin, **gỡ điện trở 1 Ω và mạch lọc**, hàn dây 5 V của bo
   trở lại `VOUT+`.

Ai có sẵn INA219 thì mắc nó vào chỗ điện trở 1 Ω; mô-đun này không có màn hình, phải có thêm một bo khác đọc nó.

### 7.4 Nối với dashboard

1. Lắp pin (**cùng chiều, từng viên một**), bật công tắc. Đặt hộp nằm ngang, hướng vào tường cách 2,6 m, giữa hai bên trống. Mở
   C1-1 trên dashboard: *Ultrasonic* là `free`. *Camera* còn là `unknown` cho tới khi có ảnh nền (mục 8).
2. Giữ tấm bìa cứng to cách siêu âm khoảng 1,15 m, thay cho nóc xe: vài giây sau C1-1 thành `occupied`. Bỏ bìa ra: `free`.
3. Tắt công tắc: C1-1 phải thành `unknown` trong 30 giây. Làm lại ở chế độ tiết kiệm: trong 45 giây.

## 8. Lắp lên trần và hiệu chuẩn

Cần ô có trần 2,4–2,8 m, được phép gắn hộp, và đang **trống**. Mục 8.5 cần thêm một ô tô thật. Dùng `mode: demo`.

### 8.1 Gắn hộp

1. Bật hộp, cầm lên sát chỗ định gắn, xem cột `rssi` bằng lệnh ở [mục 7](#7-thử-trên-bàn). Phải **lớn hơn −75** (−60 tốt
   hơn −75). Yếu hơn thì đặt thêm bộ phát Wi-Fi trước khi gắn.
2. Buộc **dây an toàn** trước, rồi mới gắn hộp: giữa ô, cách mép ô 2,5 m, cách hai vạch bên 1,25 m. Siêu âm thẳng xuống,
   camera nghiêng 20° về phía **tường trong**. Kéo thử cả đế lẫn dây.
3. Đo từ mặt siêu âm xuống sàn bằng thước, ghi số milimét vào `height_mm` trong `config.yaml` (2000–4000).
   Số ghi ở khu dùng cho mọi hộp của khu; hộp nào khác thì ghi thêm ở dòng của hộp đó ([mục 14](#141-khai-hộp)). Ghi đúng số
   trên thước, **không** hiệu chỉnh nhiệt độ. Dừng rồi chạy lại cầu nối: nó chỉ đọc tệp này lúc khởi động. Ngưỡng có xe
   tự tính là `height_mm − 500`, không cần nạp lại hộp.
4. Kiểm tra bằng siêu âm, thay 2600 bằng số vừa đo và 28 bằng nhiệt độ không khí dưới trần:

   ```powershell
   D:\SmartParkingLot\platform\.venv\Scripts\python.exe -m tools.calibrate sonar --true-mm 2600 --air-c 28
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
   Invoke-Item ..\data\box-1\preview.jpg
   ```

2. Đọc tọa độ các góc của ô theo thang `.1` đến `.9` ở mép trên (x) và mép trái (y).
3. Sửa `car` dưới `polygons` trong `config.yaml`, dùng cho mọi ô ô tô: mỗi góc là `[x, y]`, đi vòng quanh ô, ít nhất ba góc. Bỏ ra ngoài lối đi, ô bên cạnh
   và tường.
4. Chạy lại bước 1 cho tới khi khung xanh ôm đúng phần ô.

### 8.4 Chụp ảnh nền của ô trống

1. Chạy `calibrate preview` khi đủ đèn và xem số `sharpness`. Mức `min_sharpness: 1.5` trong `config.yaml` lấy từ ảnh vẽ, nên ảnh
   thật có thể thấp hơn. Khi đó ảnh nhìn rõ mà vẫn bị báo `blurred`, và bước 3 sẽ từ chối mọi ảnh. Nếu vậy, tạm đặt
   `min_sharpness` bằng một nửa số vừa đọc; mục 8.5 sẽ đặt lại cho đúng.
2. Cầu nối đang chạy, ô trống. Trong **hai phút**, đổi mức sáng vài lần, **giữ mỗi mức ít nhất 20 giây**: đủ đèn, bớt đèn, thêm
   đèn pha hoặc đèn pin rọi từ ngoài. Người đứng **ngoài khung ảnh**.
3. Ngay sau đó, lấy 20 ảnh rải đều trong 60 ảnh mới nhất, tức hai phút vừa rồi:

   ```powershell
   D:\SmartParkingLot\platform\.venv\Scripts\python.exe -m tools.calibrate references --count 20 --last 60 --replace
   ```

   - Không đổi được ánh sáng thì bỏ `--count 20 --last 60`: lệnh lấy 15 ảnh mới nhất.
   - Đừng lấy quá 20 ảnh. Cầu nối so với ảnh nền **giống nhất**, nên thêm ảnh chỉ làm xe dễ bị bỏ sót.
   - Ảnh tối, cháy sáng, mờ hoặc hỏng bị bỏ qua và được đếm. Dưới 10 ảnh dùng được thì lệnh từ chối.
   - `--replace` chuyển ảnh nền cũ sang thư mục `references-<ngày giờ>` bên cạnh, không xóa.
4. Đọc ba thứ trong kết quả:
   - `taken from ... to ...` phải đúng là khoảng thời gian vừa rồi, khi ô trống;
   - `texture_share`: cố đạt **0,70**. Dưới 0,50 thì có `WARNING` và cầu nối tắt camera. Xe cùng màu sàn chỉ làm đổi những ô vuông
     có hoa văn, nên ngay trên 0,50 nó vẫn dễ rơi vào khoảng `dead_zone`. Chưa tới 0,70 thì dán thêm ở
     [mục 8.2](#82-đánh-dấu-sàn);
   - `lowest sharpness`: ghi vào bảng kết quả.
5. Mở thư mục và **xem từng ảnh**. Ảnh nào có xe, người hoặc đồ vật thì xóa:

   ```powershell
   Invoke-Item ..\data\box-1\references
   ```

6. Dừng và chạy lại cầu nối. Dòng `running with the sonar only` phải **không còn**. Chạy `calibrate preview`: phải ra
   `vote free`, gần như không có ô đỏ.

### 8.5 Che ống kính, tắt đèn, rồi cho một xe vào

`min_sharpness` là để nhận ra ống kính bị che. Xe che mất sàn, nên ảnh có xe kém nét hơn ảnh ô trống **rất nhiều**. Vì vậy đừng lấy
ảnh ô trống làm mốc: đặt cao quá thì cứ có xe là camera báo `unknown (blurred)`. Phải đo cả với xe thật. Chọn xe **sẫm màu, nóc
trơn** (không cửa sổ trời, không giá nóc), vì đó là loại khó nhất.

Sau mỗi thay đổi, chờ vài giây rồi chạy lệnh này. Nó đọc lại `config.yaml` mỗi lần chạy, nên cầu nối chưa cần khởi động lại:

```powershell
D:\SmartParkingLot\platform\.venv\Scripts\python.exe -m tools.calibrate preview
```

1. **Che ống kính** bằng một tờ giấy trắng mỏng, đủ sáng. Ghi `sharpness`. Bỏ giấy ra.
2. **Tắt đèn** trong bãi, ô vẫn trống. Ghi `brightness` và `sharpness`. Phải ra `vote unknown (too_dark)`. Nếu không, đặt
   `min_brightness` trong `config.yaml` cao hơn số `brightness` này một chút rồi thử lại. Độ sáng được xét trước độ nét, nên ảnh đã
   `too_dark` thì `sharpness` của nó không ảnh hưởng gì. Bật đèn lại.
3. **Cho xe vào ô**, đủ đèn. Ghi `sharpness` và loại xe. Có nhiều xe thì thử từng chiếc, lấy số **thấp nhất**.
4. Đặt `min_sharpness` trong `config.yaml`, viết dấu chấm, không viết dấu phẩy:
   - bình thường: **gấp đôi số lúc che ống kính**, miễn là không quá **một nửa** số thấp nhất của xe. Ví dụ che được 0,05 và xe
     được 4 thì đặt `0.1`. Che mà in ra 0.00 thì lấy `0.02`;
   - gấp đôi số lúc che đã vượt một nửa số của xe là hai loại ảnh gần như **chồng lên nhau**. Khi đó ưu tiên xe: đặt bằng một nửa
     số của xe, và ghi điều này vào bảng kết quả. Nhỏ nhất là `0`, tức là tắt hẳn phép kiểm tra này.
5. Xe vẫn trong ô, chạy lại `calibrate preview`: **phải ra `vote occupied`. Chưa được thì chưa sang mục 9.**
   - `blurred`: hạ `min_sharpness`.
   - `too_dark`: hạ `min_brightness`, nhưng vẫn cao hơn số lúc tắt đèn.
   - `vote free` hoặc `dead_zone`: thêm dấu trên sàn ([mục 8.2](#82-đánh-dấu-sàn)) rồi chụp lại ảnh nền.
6. Dừng rồi chạy lại cầu nối. Khi *Camera* trên dashboard đã là `occupied`, cho xe ra: phải về `free`. Tắt đèn lần nữa: *Camera* phải
   thành `unknown`. Che ống kính lần nữa: `calibrate preview` phải ra `vote unknown (blurred)`, trừ khi hai loại ảnh chồng lên nhau.

**Giới hạn.** Nóc xe trơn một màu, chiếm hết khung ảnh, trông y như ống kính bị che. Phép kiểm tra này không phân biệt được hai thứ
đó, dù đặt số nào. Vì vậy có thể có lúc ống kính bị che mà cầu nối không biết: khi ấy *Camera* báo `occupied` trong khi
*Ultrasonic* báo `free`. Thấy như vậy ở ô trống thì đi xem ống kính.

### 8.6 Để ô trống một giờ

Mỗi dòng của `events.csv` là một lần đổi trạng thái của một nguồn. Xem hai dòng cuối và chép lại, hoặc chụp màn hình:

```powershell
Get-Content ..\data\box-1\events.csv -Tail 2
```

Để ô trống một giờ, không dừng cầu nối, rồi chạy lại đúng lệnh đó. Đạt khi **hai dòng y hệt lúc đầu**. So dòng, đừng so với đồng
hồ của bạn: giờ trong tệp là UTC, tức giờ Việt Nam trừ 7.

## 9. Đo với xe thật

20 lượt vào và 20 lượt ra, ít nhất hai loại xe, `mode: demo`. Chế độ tiết kiệm không dùng để so hai nguồn được, vì ở đó ảnh
được chụp *do* siêu âm đổi.

**Chỉ bắt đầu khi `calibrate preview` đã ra `vote occupied` với một xe thật** ([mục 8.5](#85-che-ống-kính-tắt-đèn-rồi-cho-một-xe-vào)).

Công cụ đo phải chạy trên **chính PC đang chạy cầu nối**, để hai bên dùng chung một đồng hồ. PC ở xa ô thì một người đứng ở
ô gọi điện báo đúng lúc, người kia nhấn Enter.

**Lúc hộp đọc pin.** Cứ 30 phút kể từ khi bật, hộp tắt Wi-Fi vài giây để đọc pin. Xe dừng đúng lúc đó thì xác nhận chậm tới khoảng
8,5 giây, hoặc 12,5 giây nếu Wi-Fi nối lại chậm (số tính). Để tránh, tắt rồi bật lại hộp **ngay trước mỗi loạt đo**, chờ C1-1 hiện lại
đúng trạng thái, và đo xong loạt đó trong 25 phút. 40 lượt thì chia thành vài loạt.

Trước khi đo, bảo cầu nối **giữ lại mọi ảnh** của hộp này, để sau còn xem lại những lượt sai. Trong `config.yaml`, thêm
`keep_all_photos: true` vào dòng của hộp rồi chạy lại cầu nối; đo xong thì bỏ đi. Không có dòng này thì phần lớn ảnh bị xóa sau 10 phút
([mục 10.2](#102-thời-gian-dùng-pin)):

```yaml
      - {id: box-1, bay: C1-1, sensor_index: 0, keep_all_photos: true}
```

1. Có số liệu thử từ trước thì cất đi để bắt đầu loạt mới. Tên mới phải chưa có trong thư mục. Các lượt thử đã gửi vẫn còn ở nền
   tảng:

   ```powershell
   Rename-Item ..\data\box-1\trials.csv trials-thu.csv
   ```

2. Chạy ở cửa sổ B, đăng nhập bằng tài khoản quản trị trong `platform\.env`. Mật khẩu không hiện khi gõ:

   ```powershell
   D:\SmartParkingLot\platform\.venv\Scripts\python.exe -m tools.trial run --api http://localhost:8100
   ```

3. Với mỗi lượt:
   - Nhấn **Enter đúng lúc xe dừng hẳn**, hoặc lúc **đuôi xe ra khỏi vạch**.
   - Gõ `v` (vào) hoặc `r` (ra). Bấm nhầm thì gõ `x`.
   - Ghi loại xe, Enter. Lượt đo được lưu ngay vào `..\data\box-1\trials.csv`.
   - Giữ nguyên xe và ô tới khi hiện kết quả của hai nguồn, tức 10 giây sau lần Enter đầu.
   - Báo `the platform did not take it` nghĩa là lượt đo **vẫn được lưu**, chỉ nền tảng chưa nhận. Nhấn Enter để gửi lại,
     hoặc `s` để bỏ qua.
   - Dòng `WARNING: no report from the box` hoặc `the camera judged no photo`: hộp, cầu nối hoặc nhánh camera không chạy, nhưng
     lượt đo vẫn bị chấm theo trạng thái cũ. Sửa lỗi, xóa dòng của lượt đó trong `..\data\box-1\trials.csv` bằng Notepad, rồi đo lại.
   - Kết quả có `camera unknown (blurred)`: camera có ảnh nhưng không xét được, và lượt đó bị tính là sai. Trong ngoặc là lý do.
     Gặp `blurred` hoặc `too_dark` khi có xe thì dừng lại, làm lại bước 3 đến 6 của mục 8.5 với xe này, rồi đo lại từ đầu.
4. Gõ `q` để dừng. Chạy lại lệnh bất cứ lúc nào để đo tiếp vào cùng tệp.
5. Xem kết quả, không cần đăng nhập:

   ```powershell
   D:\SmartParkingLot\platform\.venv\Scripts\python.exe -m tools.trial report
   ```

6. Lượt nào chậm bất thường thì xem có rơi vào lúc đọc pin không. Lệnh này in những khoảng hộp im quá 3 giây trong tệp mới nhất,
   theo giờ địa phương như `trial report`:

   ```powershell
   $old = $null; Import-Csv (Get-ChildItem ..\data\box-1\reports-*.csv | Select-Object -Last 1).FullName | ForEach-Object { $t = [datetime]$_.ts; if ($old -and ($t - $old).TotalSeconds -gt 3) { '{0:HH:mm:ss} - {1:HH:mm:ss}' -f $old, $t }; $old = $t }
   ```

   Nếu giờ của lượt đó nằm trong một khoảng như vậy, hoặc trước nó vài giây, thì hộp đã im đúng lúc xe dừng. Khoảng im do đọc pin đến
   sau khi bật hộp, hoặc sau lần đọc trước, 30 đến 35 phút. **Giữ nguyên lượt đo**, ghi số thứ tự (cột `#`) và nguyên nhân vào bảng
   kết quả.

Đạt khi mỗi nguồn đúng **≥ 38/40**, p95 **< 5 giây**, dài nhất **≤ 10 giây**. Nếu p95 vượt 5 giây, giảm `measure_s` xuống
1–1,5 trong `config.yaml`, chạy lại cầu nối và đo lại từ đầu. Chỉ làm được khi `config.yaml` có **một hộp**: nhiều hộp phải đo lần lượt
nên cần ít nhất 1,8 giây, và cầu nối từ chối số nhỏ hơn.

**Đọc số nào.**

- **Tỉ lệ đúng và độ trễ đều chỉ lấy từ `trial report`.** Độ trễ tính từ lúc bạn nhấn Enter tới lúc cầu nối xác
  nhận trạng thái. Với hộp giả, dữ liệu tới backend muộn hơn khoảng 0,1 giây.
- **Không dùng độ trễ trên trang Comparison của nền tảng.** Công cụ cố ý gửi trạng thái thật muộn 10 giây để nền tảng so với
  trạng thái đã ổn định. Vì vậy trang đó bỏ lỡ lần đổi thật và bắt vào một bản tin về sau. Thử với hộp giả: đổi thật mất
  2,5–3,8 giây, trang đó ghi 12–42 giây.
- **Tỉ lệ đúng trên trang đó cũng chỉ để tham khảo.** Nó bỏ qua `unknown`, còn `trial report` tính `unknown` là sai. Nó gồm cả các
  lượt bạn thử trước khi đo thật. Một lượt gửi lại sau khi nền tảng trả lời chậm cũng có thể bị tính hai lần.
- `before` là nguồn đã báo đúng lúc bạn nhấn Enter và giữ nguyên, vì nó thấy xe từ lúc đang lăn bánh. `never` là nguồn không báo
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
   Import-Csv (Get-ChildItem ..\data\box-1\reports-*.csv | Select-Object -Last 1).FullName | Select-Object -Last 1
   ```

4. **Sạc lại ngay trong ngày hộp cạn**, vì pin để cạn sẽ hỏng. Tắt công tắc, tháo pin, để yên một giờ rồi đo từng viên:
   - dưới khoảng **2,5 V**: bỏ viên đó, đừng sạc nữa. Pin cạn quá mức có thể chập bên trong khi sạc;
   - hai viên chênh nhau quá 0,05 V: sạc riêng từng viên cho bằng nhau rồi mới lắp chung, **cùng chiều, từng viên một**.
5. Ghi số thật vào [bảng kết quả](#11-bảng-kết-quả), rồi thay vào bảng pin ở mục 5 của
   [thiết kế](../../docs/superpowers/specs/2026-12-22-ceiling-box-design.md).

**Chỗ trên đĩa** (số tính). Cầu nối xét mỗi ảnh ngay khi nhận được; giữ ảnh chỉ để người xem lại sau. Có hai chỗ giữ:

| Thư mục của hộp | Ảnh nào | Giữ bao lâu |
|---|---|---|
| `recent` | Mọi ảnh vừa nhận | 10 phút, đủ để hiệu chuẩn |
| `photos` | Ảnh lúc ô đổi trạng thái, và mỗi 10 phút một ảnh | 30 ngày |

Có `keep_all_photos: true` thì mọi ảnh của hộp đó vào `photos`. Ở demo là 43 200 ảnh mỗi ngày; với 15 KB một ảnh như thiết kế giả định,
đó là khoảng 0,65 GB mỗi ngày và khoảng 20 GB khi đủ 30 ngày. Vì vậy chỉ bật cho hộp đang đo với xe thật. Lệnh này cho số ảnh, cỡ
trung bình và tổng của mọi hộp, tính bằng byte:

```powershell
Get-ChildItem ..\data -Recurse -Filter *.jpg | Measure-Object Length -Average -Sum | Format-List Count, Average, Sum
```

**Tắt hộp khi tắt PC.** Hộp nào cũng khởi động ở chế độ demo, và chỉ cầu nối mới chuyển được nó sang tiết kiệm. Nếu hộp khởi
động lại lúc PC đang tắt, nó tốn điện gần như ở demo cho tới khi cầu nối trả lời.

## 11. Bảng kết quả

Chép bảng sang tệp mới `edge/ceiling_box/RESULTS.md` rồi điền. **Ghi số đo được, kể cả khi không đạt.**

| Bước | Đo gì | Đạt khi | Đo được | Đạt? | Ngày, ghi chú |
|---|---|---|---|---|---|
| 1. Trên bàn (7.2) | Nhiệt độ không khí lúc đo | Ghi lại | | | |
| | Sai số siêu âm ở 1000 mm, đã hiệu chỉnh nhiệt độ | ≤ 20 mm | | | |
| | Sai số siêu âm ở 1500 mm, đã hiệu chỉnh nhiệt độ | ≤ 20 mm | | | |
| | Sai số siêu âm ở 2600 mm, đã hiệu chỉnh nhiệt độ | ≤ 20 mm | | | |
| | Góc nhìn thật, ngang × dọc | Ghi lại, thay cho 54° × 42° | | | |
| 2. Ngủ nhẹ (7.3) | Dòng ở 5 V, tiết kiệm, trung bình 10 phút | ≤ 22 mA | | | |
| | Camera chụp được sau số lần bật tắt | ≥ 5 | | | |
| | Đọc pin tới khi có lại Wi-Fi (7.1, dòng 8) | < 5,5 s | | | |
| 3. Nền tảng (7.4) | C1-1 đổi theo tấm bìa | Có xe rồi trống | | | |
| | Tắt hộp tới khi `unknown`, demo | ≤ 30 s | | | |
| | Tắt hộp tới khi `unknown`, tiết kiệm | ≤ 45 s | | | |
| 4. Lắp trần (mục 8) | Độ cao H | 2,4–2,8 m | | | |
| | `rssi` tại ô | > −75 dBm | | | |
| | `texture_share` | ≥ 0,50, nên ≥ 0,70 | | | |
| | `sharpness` thấp nhất của ảnh nền | Ghi lại | | | |
| | `sharpness` khi che ống kính | Ghi lại | | | |
| | `brightness` và `sharpness` khi tắt đèn | `too_dark` | | | |
| | `sharpness` thấp nhất khi có xe, loại xe | Ghi lại | | | |
| | `min_sharpness` chọn | Trên số lúc che, dưới một nửa số khi có xe. Chồng lên nhau thì ghi rõ | | | |
| | `calibrate preview` khi có xe | `vote occupied` | | | |
| | Ô trống một giờ | 0 lần đổi trạng thái sai | | | |
| 5. Xe thật (mục 9) | Số lượt vào và ra, các loại xe | 20 + 20, ≥ 2 loại | | | |
| | Siêu âm đúng | ≥ 38/40 | | | |
| | Camera đúng | ≥ 38/40 | | | |
| | Siêu âm: p95, dài nhất, số lượt `timed` | < 5 s, ≤ 10 s | | | |
| | Camera: p95, dài nhất, số lượt `timed` | < 5 s, ≤ 10 s | | | |
| | Các lượt rơi vào lúc đọc pin (cột `#`) | Ghi lại | | | |
| 6. Pin (10.2) | Demo tới khi cạn | Có số thật | | | |
| | Tiết kiệm tới khi cạn | Có số thật | | | |
| | Điện áp từng viên sau khi cạn, để yên một giờ | ≥ 2,5 V | | | |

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
| Log của hộp: `401` | `BOX_TOKEN` trong `secrets.h` không có trong `box-tokens.yaml`. Chép lại, dịch lại, nạp lại. Vừa tạo mã thì chạy lại cầu nối |
| Log: `404` | `BOX_TOKEN` là mã của **hộp khác**, không phải của `BOX_ID`; hoặc `BRIDGE_URL` không kết thúc bằng `/box/v1/report` |
| Cầu nối: `box-tokens.yaml` không có mã của một hộp | Vừa thêm hộp vào `config.yaml`: chạy `tools.tokens` ([mục 4.1](#41-điền-secretsh)) |
| Cầu nối: `MQTT_USERS has no password for ...` | Thiếu nút đó trong `.env` của cầu nối. Chép cặp `tên:mật khẩu` từ `platform\.env` |
| Cầu nối: `not heard yet: ...` | Các hộp có trong `config.yaml` nhưng chưa gửi gì: chưa bật, sai Wi-Fi, hoặc sai mã |
| Cầu nối: `... is silent: its bay ... is unknown` | Hộp đó mất liên lạc: hết pin hoặc mất Wi-Fi. Các ô khác không bị ảnh hưởng |
| `calibrate` hoặc `trial` báo `say which, such as --box ...` | `config.yaml` có nhiều hộp: thêm `--box` và tên hộp vào lệnh |
| Log: `no answer from http://...` | Làm lại phép thử bằng điện thoại ở mục 3.4. **Điện thoại cũng không vào được**: cầu nối chưa chạy, mạng PC là Public, thiếu quy tắc tường lửa, hoặc có quy tắc chặn Python (xem dưới bảng). **Điện thoại vào được**: `BRIDGE_URL` sai, thường do địa chỉ PC đã đổi |
| Điện thoại và PC cùng mạng mà vẫn không thấy nhau | Router bật cách ly thiết bị (*AP isolation*), hoặc hộp ở mạng khách. Dùng Wi-Fi chính |
| Bật nền tảng báo `port is already allocated`, hoặc backend không vào được cơ sở dữ liệu | Có thể đang dùng `platform\.env` của hệ thống khác. Dừng lại, xem đầu mục 3 và bước 1 của mục 3.1 |
| Hai viên pin chênh nhau quá 0,05 V sau khi chạy chung | Một cầu chì đã đứt, nên hộp chỉ chạy bằng một viên, hoặc khay tiếp xúc kém. Tháo pin, đo thông mạch từng cầu chì, tìm lỗi rồi mới thay |
| Hộp khởi động lại khi Wi-Fi phát, `reset reason 9` | Sụt áp. Tụ 470 µF phải sát chân 5V–GND và đúng cực; dây 5 V ngắn và to hơn; đo lại 5,0 V khi hộp đang chạy; sạc pin |
| `Wi-Fi: not connected, reason 201` | Sai tên mạng, hoặc mạng chỉ có 5 GHz |
| `Wi-Fi: not connected, reason 15`, `202` hoặc `204` | Thường là sai mật khẩu Wi-Fi |
| PC không hiện cổng COM | Cáp chỉ có dây sạc, hoặc thiếu trình điều khiển CH340. Đổi cáp trước |
| esptool dừng ở `Connecting...` | Giữ IO0, bấm RST, xem mục 4.3. Đang mở log thì thoát trước |
| Log toàn ký tự lạ | Sai tốc độ: phải là 115200 |
| Log im lặng khi mở miniterm | Thường do thiếu `--rts 0 --dtr 0`: đế nạp giữ bo ở trạng thái reset. Thêm vào rồi bấm RST |
| `raw=no_echo` mãi | Đảo TRIG với ECHO, mất 3V3, hoặc hướng vào vật nghiêng, vật mềm |
| `calibrate sonar` báo `NOT within`, sai số tăng đều theo khoảng cách | Nhiệt độ không khí, không phải cảm biến hỏng. Thêm `--air-c`, xem mục 7.2 |
| `calibrate sonar` báo `NOT within`, sai số gần như nhau ở mọi khoảng cách | Đo sai mốc: thước phải tính từ mặt đầu siêu âm |
| `no photo (...)` hoặc `no PSRAM` | Cáp camera lỏng: tắt điện, mở chốt, cắm lại. `no PSRAM`: đổi bo |
| Cầu nối: `running with the sonar only` | Chưa có ảnh nền (mục 8.4), hoặc sàn quá trơn (mục 8.2) |
| Cầu nối: `cannot listen on port 8090` | Một cầu nối khác đang chạy. Đóng cửa sổ kia |
| Cầu nối: `wrong secrets` hoặc `cannot read config.yaml` | Đang ở sai thư mục. Vào thư mục `bridge`, xem mục 3 |
| Cầu nối: `could not write to ...` | Tệp CSV đang mở trong Excel, hoặc hết chỗ trên đĩa |
| Cầu nối: `has sent no photo for over ...` | Camera hỏng, siêu âm vẫn chạy. Xem dòng `no photo (...)` trong log của hộp |
| Hộp gửi được nhưng C1-1 vẫn `unknown` | Nền tảng chưa chạy, hoặc cầu nối không có dòng `MQTT ...: connected`. Xem mục 3.1. Vừa khởi động lại Mosquitto thì chờ một phút |
| Camera luôn báo có xe | Ảnh nền là của hộp giả (mục 3.2), hoặc hộp đã xê dịch: chụp lại ảnh nền. Siêu âm báo `free` thì xem cả ống kính có bị che không (mục 8.5) |
| Có xe mà camera báo `unknown`, lý do `blurred` | `min_sharpness` cao hơn ảnh có xe. Làm lại bước 3 đến 6 của mục 8.5 |
| `calibrate references` từ chối, gần như mọi ảnh là `blurred` | `min_sharpness` cao hơn ảnh thật. Xem bước 1 của mục 8.4 |
| `trial run`: `WARNING: ...` | Một nguồn không xét gì nên lượt đo không có giá trị cho nguồn đó. Xem mục 9 |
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

**Bật lại:** nền tảng (mục 3.1, bước 1 đến 3), cầu nối (mục 3.4), hộp sau cùng.

**Ảnh** chỉ nằm trên PC, trong thư mục của từng hộp ở `..\data`, và tự xóa sau 10 phút hoặc 30 ngày
([mục 10.2](#102-thời-gian-dùng-pin)). Ảnh nền không bị xóa. Ảnh có thể có người: không đưa
lên mạng.

**Mạng.** Đường truyền từ hộp tới PC **không mã hóa**. Ai ở cùng Wi-Fi cũng có thể xem ảnh, đọc `BOX_TOKEN` rồi gửi bản tin giả.
Nền tảng `spl-box` cũng mở MQTT (1893), cơ sở dữ liệu (5442), API (8100) và dashboard (3100) cho mọi máy trong mạng. Vì vậy chỉ dùng
Wi-Fi mà bạn quản lý, không dùng Wi-Fi khách hay Wi-Fi công cộng. Nghi mã của một hộp bị lộ thì xóa dòng của hộp đó
trong `box-tokens.yaml`, chạy `tools.tokens` để có mã mới, chạy lại cầu nối, rồi chép mã mới vào `secrets.h`, dịch và nạp lại hộp đó
([mục 4](#4-nạp-firmware)). Mã của hộp này không dùng được cho hộp khác, nên các hộp còn lại không phải nạp lại.

**Giữ lại thư mục kho này** (một git worktree) khi nhánh được gộp vào `main`: hộp luôn chạy từ đây, không chạy từ
`D:\SmartParkingLot` ([mục 3](#3-chuẩn-bị-pc)). Chỉ xóa khi không dùng hộp nữa, và chép dữ liệu ra ngoài trước. `data`, `config.yaml` và
`box-tokens.yaml` không nằm trong git, nên xóa worktree là mất hết ảnh, lượt đo, số hiệu chuẩn và mã của các hộp. Thư mục đích phải chưa có:

```powershell
Copy-Item -Recurse D:\SmartParkingLot\.claude\worktrees\ceiling-box\edge\ceiling_box\data D:\ceiling-box-data
```

```powershell
Copy-Item D:\SmartParkingLot\.claude\worktrees\ceiling-box\edge\ceiling_box\bridge\config.yaml, D:\SmartParkingLot\.claude\worktrees\ceiling-box\edge\ceiling_box\bridge\box-tokens.yaml D:\ceiling-box-data
```

**Thử không cần hộp thật:** hộp giả nói chuyện với cầu nối y như hộp thật. Chỉ dùng khi **chưa có số liệu thật**, vì ảnh vẽ sẽ
lẫn vào `..\data`; dùng xong thì làm lại mục 3.2. Các kịch bản: `park`, `leave`, `dark`, `silent`.

```powershell
D:\SmartParkingLot\platform\.venv\Scripts\python.exe -m tools.fake_box --scenario park --seconds 30
```

**Dựng trên máy khác.** Dùng một bản clone hoặc worktree **chỉ dành cho hộp**, không bao giờ là `D:\SmartParkingLot`. Các tệp sau
không nằm trong git, phải tạo lại trong đó (`secrets.h` đã có ở mục 4.1). Lệnh nào in `STOP` là tệp đã có sẵn và lệnh không chép gì.
Với `platform\.env` thì **dừng hẳn lại**: tệp đó có thể là bản duy nhất chứa mật khẩu của một hệ thống khác.

1. Tạo `platform\.env`:

   ```powershell
   if (Test-Path D:\SmartParkingLot\.claude\worktrees\ceiling-box\platform\.env) { 'STOP: platform\.env already exists, nothing was copied' } else { Copy-Item D:\SmartParkingLot\.claude\worktrees\ceiling-box\platform\.env.example D:\SmartParkingLot\.claude\worktrees\ceiling-box\platform\.env }
   ```

   Mở tệp vừa tạo, thay mọi `CHANGEME` như README ở gốc kho, và đổi các dòng sau:

   | Dòng | Giá trị |
   |---|---|
   | `ENVIRONMENT` | `ceiling-box` |
   | `MQTT_PORT`, `POSTGRES_PORT` | `1893`, `5442` |
   | `BACKEND_PORT`, `FRONTEND_PORT` | `8100`, `3100` |
   | `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_WS_URL` | `http://localhost:8100`, `ws://localhost:8100` |
   | `CORS_ORIGINS` | `http://localhost:3100` |

2. Trong thư mục `bridge` của mục 3, tạo `.env` của cầu nối. Tệp chỉ có một dòng, `MQTT_USERS=`. Chép vào đó hai cặp
   `tên:mật khẩu` của `sonar-c1` và `zone-c-1` từ dòng `MQTT_USERS` của tệp trên, cách nhau bằng dấu phẩy:

   ```powershell
   if (Test-Path .env) { 'STOP: .env already exists, nothing was copied' } else { Copy-Item .env.example .env }
   ```

3. Tạo `config.yaml`, cũng ở đó. Mã của hộp thì tạo ở [mục 4.1](#41-điền-secretsh), và phải có trước khi chạy cầu nối:

   ```powershell
   if (Test-Path config.yaml) { 'STOP: config.yaml already exists, nothing was copied' } else { Copy-Item config.example.yaml config.yaml }
   ```

4. Tạo môi trường Python (3.12 trở lên), cũng trong thư mục `bridge` của mục 3:

   ```powershell
   python -m venv .venv
   ```

   ```powershell
   .venv\Scripts\python.exe -m pip install ..\..\..\platform\shared\sp_schemas .
   ```

   Từ đó dùng `.venv\Scripts\python.exe` thay cho `D:\SmartParkingLot\platform\.venv\Scripts\python.exe` trong mọi lệnh.

5. Làm mục 3.1 từ bước 1: `ENVIRONMENT` phải là `ceiling-box`. Lần bật nền tảng đầu tiên, thêm `--build` vào sau `up -d`.

**Đang có tệp từ bản chỉ một hộp** (`config.yaml` có dòng `slot_code`, `.env` có dòng `BOX_TOKEN`). Cầu nối mới không đọc các tệp đó và
báo lỗi ngay khi chạy. Dừng cầu nối cũ rồi làm một lần:

1. Cất dữ liệu và hai tệp cũ vào thư mục `data-cu`, rồi tạo hai tệp mới theo bước 2 và 3 ở trên:

   ```powershell
   New-Item -ItemType Directory -Force ..\data | Out-Null; Rename-Item ..\data data-cu; Move-Item config.yaml, .env ..\data-cu
   ```

2. Chép `height_mm`, đa giác và các ngưỡng đã đo từ `..\data-cu\config.yaml` sang `config.yaml` mới.
3. Nếu dữ liệu cũ là của hộp thật thì chuyển nó vào thư mục của hộp. Của hộp giả thì để nguyên trong `data-cu`:

   ```powershell
   New-Item -ItemType Directory ..\data\box-1; Get-ChildItem ..\data-cu -Exclude config.yaml, .env | Move-Item -Destination ..\data\box-1
   ```

4. Tạo mã mới và nạp lại hộp ([mục 4](#4-nạp-firmware)): firmware `box-0.1.0` không biết đo theo lượt.

## 14. Nhiều hộp và cả bãi

Một cầu nối nói thay cho mọi hộp. Với nền tảng, mười hộp của một khu xe máy là **một** nút siêu âm có sẵn (`sonar-m1`), nên không phải sửa
gì ở nền tảng. Mỗi hộp vẫn có mã, ảnh nền và phiếu xét của riêng nó.

**Một hộp hỏng chỉ làm mất ô của nó.** Hộp im quá 10 giây ở demo, 25 giây ở tiết kiệm, thì ô đó thành `unknown`; các ô khác vẫn báo như
thường. Chỉ khi cả nhóm cùng im thì nút siêu âm của nhóm mới bị coi là mất liên lạc.

### 14.1 Khai hộp

Tệp `config.lot.yaml` đã kê sẵn đủ 60 ô. Có hai cách:

- **Thêm dần:** chép từng khu, từng dòng hộp từ `config.lot.yaml` sang `config.yaml` của bạn. Chỉ khai hộp **đã treo**; ô khai mà chưa có hộp
  thì luôn `unknown` và làm dài dòng `not heard yet`.
- **Cả bãi một lúc:** dùng `config.lot.yaml` thay cho `config.example.yaml` ở bước 3 của mục 13.

Một khu trông như sau:

```yaml
zones:
  - id: 1
    class: motorbike
    height_mm: 2400            # dùng cho mọi hộp của khu
    sonar_node: sonar-m1
    zone_node: zone-m-1
    camera_from: bridge
    boxes:
      - {id: box-m1-01, bay: M1-01, sensor_index: 0}
      - {id: box-m1-02, bay: M1-02, sensor_index: 1, height_mm: 2450}   # hộp này cao hơn
```

- `sensor_index`: 0 đến 4 là một dãy, 5 đến 9 là dãy đối diện, 5 đứng trước mặt 0. Khai sai thì các hộp gần nhau có thể đo cùng lúc.
- Hộp đầu tiên của bạn tên `box-1`, còn `config.lot.yaml` gọi hộp ở C1-1 là `box-c1-1`. Giữ tên `box-1` thì không phải nạp lại hộp đó: sửa tên ở
  dòng C1-1.
- Ô xe máy dùng đa giác `motorbike` dưới `polygons`. Hai đa giác trong tệp là số tính, chưa thử với ảnh thật.

### 14.2 Với mỗi hộp mới

1. Khai hộp trong `config.yaml`, rồi chạy `tools.tokens`. Lệnh chỉ thêm mã cho hộp mới.
2. Thêm nút mới vào `MQTT_USERS` trong `.env` của cầu nối, nếu khu đó chưa có: cả `sonar_node` lẫn `zone_node`.
3. Điền `BOX_ID` và `BOX_TOKEN` của hộp này vào `secrets.h`, dịch và nạp ([mục 4](#4-nạp-firmware)). **Mỗi hộp phải dịch một lần**, vì mã nằm trong
   firmware. Dán nhãn tên lên hộp ngay khi nạp xong.
4. Chạy lại cầu nối, bật hộp, chờ dòng `<tên hộp> is heard`.
5. Treo và hiệu chuẩn như [mục 8](#8-lắp-lên-trần-và-hiệu-chuẩn). Mỗi hộp cần **ảnh nền riêng**, chụp lúc ô của nó trống. Trong mọi lệnh `calibrate` và
   `trial`, thêm `--box` và tên hộp; trong đường dẫn, thay `box-1` bằng tên đó:

   ```powershell
   D:\SmartParkingLot\platform\.venv\Scripts\python.exe -m tools.calibrate preview --box box-m1-02
   ```

### 14.3 Hộp đo theo lượt

Hai siêu âm gần nhau mà kêu cùng lúc thì nghe nhầm tiếng của nhau. Vì vậy cầu nối chia mỗi 2 giây thành **sáu lượt**. Hai hộp cách nhau một
hoặc hai ô luôn khác lượt, dù cùng dãy, ở dãy đối diện hay ở hai dãy quay lưng vào nhau như M1 và M2. Theo bản đồ bãi, hai hộp **cùng lượt**
gần nhau nhất cũng cách 4,76 m.

- Lượt đi kèm câu trả lời của cầu nối: "đo lần tới sau bao nhiêu mili giây". Hộp không cần đồng hồ chung.
- Hộp mất câu trả lời thì **vẫn đo đều**, theo nhịp cũ. Có câu trả lời lại thì chỉnh lại lượt.
- Vì vậy khi `config.yaml` có nhiều hộp, `measure_s` phải từ 1,8 trở lên.

4,76 m có đủ xa hay không thì **chưa ai thử**. Khi đã treo hai hộp cùng lượt gần nhau, ví dụ M1-06 và M2-04, để cả hai ô trống một giờ và
xem `events.csv` của từng hộp có lần nào báo `occupied` sai không.

### 14.4 Ai gửi trạng thái camera

`camera_from` của mỗi khu nói ai gửi trạng thái camera của khu đó. **Không bao giờ để cả hai cùng gửi cho một ô.**

| Giá trị | Nghĩa |
|---|---|
| `bridge` | Cầu nối xét ảnh của hộp và gửi. Dùng khi chỉ có hộp |
| `zone_node` | Máy tính của khu (Raspberry Pi với camera khu) gửi. Cầu nối chỉ gửi siêu âm, và không đăng nhập bằng nút của khu |

Nút `zone-m-1` lo cả M1 và M2, `zone-m-2` lo M3 và M4, `zone-c-1` lo C1 và C2. Đổi `camera_from` thì phải đổi **cả hai khu của cặp**; khác nhau
thì cầu nối báo lỗi và không chạy. Dừng cầu nối trước, đổi, chạy lại cầu nối, rồi mới bật máy của khu.

### 14.5 Thử cả bãi không cần phần cứng

`tools.fake_lot` đóng vai mọi hộp trong `config.yaml` cùng lúc. Cứ hai ô thì một ô có xe. Như với hộp giả ở
[mục 13](#13-tắt-bật-lại-dựng-trên-máy-khác), chỉ dùng khi **chưa có số liệu thật**, rồi dọn theo mục 3.2.

```powershell
D:\SmartParkingLot\platform\.venv\Scripts\python.exe -m tools.fake_lot --save-references
```

Chạy lại cầu nối, rồi cho cả bãi chạy một phút. Ở giây thứ 30, một hộp im hẳn: chỉ ô M1-03 được thành `unknown`:

```powershell
D:\SmartParkingLot\platform\.venv\Scripts\python.exe -m tools.fake_lot --seconds 60 --stop box-m1-03 --stop-after 30
```

Dòng cuối, `neighbours measured together 0 times`, là số lần hai hộp gần nhau đo trùng. Đã chạy như vậy ngày 2026-12-27 với 60 hộp giả và một
nền tảng riêng: đủ 60 ô sau khoảng 10 giây, ô của hộp bị dừng thành `unknown` sau khoảng 8 giây, 59 ô còn lại vẫn đúng, 0 lần đo trùng.
Đó là chương trình với chương trình trên cùng một PC. **Wi-Fi thật với 60 hộp, và siêu âm thật ở cạnh nhau, chưa ai đo.**
