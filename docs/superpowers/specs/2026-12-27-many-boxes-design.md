# Một cầu nối cho nhiều hộp, và lượt đo — thiết kế

Ngày 2026-12-27 · Trạng thái: **đã được duyệt ngày 2026-12-27** · Mở rộng [thiết kế một hộp](2026-12-22-ceiling-box-design.md)

Ký hiệu: **[Bạn]** là điều người dùng đã quyết; **[Đề xuất]** là lựa chọn của người thiết kế, có thể sửa. Các số ghi "tính" chưa được đo trên hộp thật.

## 1. Mục đích

- **[Bạn]** Hộp ở mỗi ô là hệ thống chính của bãi 60 ô. Camera khu và Raspberry Pi 5 là phần nâng cấp tùy chọn.
- Cầu nối hiện chỉ nhận một hộp. Bản này cho một cầu nối nhận mọi hộp của bãi.

**Làm**
1. Một cầu nối, nhiều hộp. Mỗi hộp có mã bí mật, phiếu và ảnh ô trống riêng. Mười hộp nói với nền tảng bằng một tài khoản siêu âm đang có.
2. Một hộp im lặng chỉ làm ô của nó thành `UNKNOWN`.
3. Mỗi hộp có một lượt đo trong nhịp 2 giây; hàng xóm không đo cùng lúc.
4. Mỗi khu chọn ai gửi nguồn `camera`: cầu nối hay máy tính của khu.

**Không làm:** sửa bản tin, danh sách quyền hay `nodes.yaml` của nền tảng; hộp trong Unity; nạp firmware hàng loạt; cảnh báo trên dashboard khi một hộp hỏng.

**Coi là thất bại nếu:** một ô giữ trạng thái cũ khi hộp của nó đã im; cầu nối và máy tính của khu cùng gửi `camera` cho một ô; ổ đĩa đầy vì ảnh.

## 2. Các cách đã cân nhắc

| Việc | Cách | Kết quả |
|---|---|---|
| Cấu hình | **Theo khu, trong mỗi khu một dòng cho mỗi hộp** | **Chọn.** Phần chung chỉ viết một lần; chỗ chọn ai gửi `camera` nằm đúng ở khu |
| | Một danh sách phẳng 60 hộp, mỗi hộp ghi đủ mọi thứ | Loại: lặp lại, dễ lệch nhau |
| | Mỗi hộp một tiến trình cầu nối | Loại: mười tiến trình tranh nhau một tài khoản MQTT |
| Lượt đo | **Cầu nối trả về "đo lại sau bao nhiêu mili giây"** | **Chọn.** Hộp không cần đồng hồ chung |
| | Cầu nối trả về số thứ tự lượt | Loại: hộp phải biết giờ của cầu nối mới dùng được |
| | Hộp tự đo lệch ngẫu nhiên | Loại: vẫn trùng, chỉ là không trùng mãi |
| Giữ ảnh | **Giữ hết 10 phút, sau đó chỉ giữ ảnh đáng xem lại** | **Chọn [Bạn]** |
| | Giữ hết 30 ngày | Loại: khoảng 39 GB mỗi ngày (tính) |

## 3. Cấu hình

```yaml
polygons:                    # ô nằm ở đâu trong ảnh, theo loại ô
  motorbike: [[0.05, 0.05], [0.95, 0.05], [0.95, 0.95], [0.05, 0.95]]
zones:
  - id: 1
    class: motorbike
    height_mm: 2400
    sonar_node: sonar-m1
    zone_node: zone-m-1
    camera_from: bridge      # hoặc zone_node
    boxes:
      - {id: box-m1-01, bay: M1-01, sensor_index: 0}
      - {id: box-m1-02, bay: M1-02, sensor_index: 1, height_mm: 2385}
```

- Hộp có thể ghi đè `height_mm`, `polygon`, và bật `keep_all_photos`.
- Cầu nối từ chối chạy khi: hai hộp trùng tên, trùng ô, hoặc trùng số thứ tự trong một tài khoản; hộp không có đa giác; hai khu chung một tài khoản camera mà chọn `camera_from` khác nhau; có từ hai hộp trở lên mà nhịp đo dưới 1,8 giây.
- `config.lot.yaml` ghi sẵn 60 hộp. Một bài kiểm tra so nó với `platform/backend/scripts/lot_geometry.py` và `nodes.yaml`.

**Bí mật.** `.env` giữ mật khẩu MQTT ở `MQTT_USERS`, cùng dạng với `.env` của nền tảng, chỉ cần các tài khoản cầu nối dùng. `box-tokens.yaml` giữ mã của từng hộp; `python -m tools.tokens` tạo mã còn thiếu và không in mã nào. Cả hai tệp không vào git.

## 4. Hộp im lặng

| Tình huống | Cầu nối gửi |
|---|---|
| Một hộp im quá 10 s (25 s ở chế độ tiết kiệm), tài khoản vẫn còn hộp khác | `UNKNOWN` cho riêng ô đó, ở cả hai nguồn, gửi lại mỗi 60 s |
| Mọi hộp của một tài khoản đều im | `online=false` cho tài khoản, một lần |
| Hộp chưa nói lần nào từ khi cầu nối chạy | Như hộp im |
| Hộp nói lại | Bỏ phiếu lại từ đầu; ô giữ `UNKNOWN` tới khi đủ hai phiếu |

Nhịp báo của một tài khoản nói thay cho nhiều hộp: `rssi` yếu nhất, `uptime_s` ngắn nhất, các bản firmware đang có (tối đa 32 ký tự, vì cột của nền tảng chỉ dài vậy).

## 5. Lượt đo

Nhịp 2 s chia sáu lượt, mỗi lượt 0,33 s. Một lần đo năm xung mất 0,27 s (tính).

```
Hàng tây    01: 1   02: 2   03: 3   04: 4   05: 5
            ---------------- lối đi ----------------
Hàng đông   06: 4   07: 5   08: 6   09: 1   10: 2
```

- Lượt tính từ số thứ tự cảm biến: `(vị trí trong hàng + 3 × hàng) mod 6`. Hai hộp trùng lượt trong một dãy luôn lệch ba ô. Hai dãy quay lưng vào nhau (M1 và M2, M2 và M3, M4 và M5) cũng vậy.
- Trả lời có thêm `measure_in_ms`. Hộp hẹn lần đo kế tiếp theo số đó, tính từ lúc nhận. Sai lệch chỉ là thời gian truyền, chừng vài mili giây; lượt dư 68 ms.
- Không có trả lời thì hộp đo theo nhịp của chính nó và **giữ nguyên lượt**. Lỡ một lượt thì chờ lượt kế tiếp, không đo bù.
- Trùng nhau một lần chỉ hỏng một phiếu; quy tắc 2 trong 3 chịu được.

## 6. Ai gửi `camera`

`camera_from: zone_node` thì cầu nối không đăng nhập tài khoản camera của khu và không gửi `zone/<n>/slots`. Ảnh vẫn được lưu để người trực xem.

Tài khoản `zone-m-1` dùng cho cả M1 và M2, `zone-m-2` cho M3 và M4, `zone-c-1` cho C1 và C2. Hai khu chung tài khoản phải chọn giống nhau: nhịp báo và lời báo mất kết nối là của tài khoản, nên hai bên cùng dùng sẽ tắt khu của nhau.

## 7. Giữ ảnh

| Ảnh | Giữ | Ở đâu |
|---|---|---|
| Mọi ảnh | 10 phút | `<hộp>/recent/` |
| Ảnh lúc một nguồn đổi trạng thái | 30 ngày | `<hộp>/photos/` |
| Mỗi 10 phút một ảnh | 30 ngày | `<hộp>/photos/` |
| Mọi ảnh, khi hộp bật `keep_all_photos` | 30 ngày | `<hộp>/photos/` |

Khoảng 5 GB cho 60 hộp trong 30 ngày (tính, 15 KB một ảnh, 10 lượt xe mỗi ô mỗi ngày). Bật `keep_all_photos` cho hộp đang đo với xe thật: khoảng 20 GB một hộp. Tên ảnh vẫn chỉ có giờ và số thứ tự.

## 8. Thay đổi nhỏ kèm theo

- Bản tin siêu âm gửi QoS 1 thay vì 0, theo hợp đồng hiện tại của `sp_schemas` trên `main`.
- `prepare_stack.py` đặt siêu âm làm nguồn chính cho mọi ô, không chỉ C1-1.
- Các công cụ `calibrate`, `trial`, `fake_box` nhận `--box`; `fake_lot` chạy cả bãi hộp giả.

## 9. Đạt khi

- Mọi test của cầu nối và test firmware trên PC đều qua; firmware dịch được.
- 60 hộp giả với một nền tảng tạm: đủ 60 ô có trạng thái. Dừng một hộp giả: đúng một ô thành `UNKNOWN`.
- README của `edge/ceiling_box` giải thích cấu hình mới.

Phần cứng vẫn **chưa chạy lần nào**: độ lệch của lượt đo trên Wi-Fi thật và việc hộp có thật sự nghe nhầm hàng xóm hay không phải đo trên hộp thật.
