# Sáu mươi hộp đơn trong Unity — thiết kế

Ngày 2026-12-28 · Trạng thái: **đã được duyệt ngày 2026-12-28** · Mở rộng [thiết kế mô phỏng](2026-10-05-unity-lot-simulation-3-design.md) và theo [một cầu nối cho nhiều hộp](2026-12-27-many-boxes-design.md)

Ký hiệu: **[Bạn]** là điều người dùng đã quyết; **[Đề xuất]** là lựa chọn của người thiết kế, có thể sửa.

## 1. Mục đích

- **[Bạn]** Hộp ở mỗi ô là hệ thống chính. Camera khu là phần nâng cấp tùy chọn.
- Unity vẫn mô phỏng sáu node mười cảm biến: một node im che mất mười ô. Con số "+0,9 điểm" của phần nâng cấp vì thế phải đo lại với hộp đơn.

**Coi là thất bại nếu:** một hộp im làm ô khác mất trạng thái; không chạy lại được các lần chạy cũ; báo cáo nêu lợi ích mà không nêu giả định hộp im bao nhiêu.

## 2. Các cách đã cân nhắc

| Cách | Kết quả |
|---|---|
| **Phần "hộp" mới theo quy tắc của cầu nối thật, giữ nguyên phần mười cảm biến, một cài đặt để chọn** | **Chọn.** Các lần chạy cũ chạy lại được y như trước |
| Chỉnh phần mười cảm biến cho giống hộp | Loại: quy tắc phiếu và quy tắc im lặng khác nhau, dễ làm hỏng kiểu cũ |
| Unity làm hộp giả, nối vào cầu nối thật | Loại: cầu nối ghi `sim=false`, số mô phỏng sẽ lẫn với số đo thật |

## 3. Hộp

Quy tắc lấy từ `edge/ceiling_box/bridge/box_bridge` (`turns.py`, `sonar.py`, `voting.py`, `pipeline.py`); một test so các hằng số hai bên.

| Phần | Giá trị |
|---|---|
| Đo | 5 xung cách nhau 60 ms, mỗi 2 s một lần, trong lượt của hộp |
| Lượt | `(vị trí trong hàng + 3 × hàng) mod 6`, sáu lượt trong 2 s, chung một đồng hồ |
| Quyết định | Trung vị thấp của các xung hợp lệ (50–4000 mm); dưới 3 xung hợp lệ là phiếu `unknown`; có xe khi gần hơn H − 0,50 m |
| Phiếu | 2 trong 3; `unknown` cần 3 trong 3 |
| Im | Không nghe quá 10 s: ô của nó thành `unknown` với 0 mm; nói lại thì bỏ phiếu lại từ đầu |
| Gửi | Khi đổi trạng thái, và lặp lại sau 60 s; mười hộp chung một tài khoản `sonar-*`; bản tin không đổi |

Không mô phỏng: thời gian truyền qua Wi-Fi, hộp nghe nhầm hộp bên cạnh, ảnh của hộp, cầu nối hỏng (khi đó cả 60 ô cùng mất).

## 4. Hộp im bao nhiêu

- **[Bạn]** Mỗi hộp im **1,43 %** thời gian (`boxSilentShare`), mỗi lần 40–70 s, ngẫu nhiên và độc lập. Đây là **giả định**, không phải số đo: đúng bằng phần thời gian mỗi ô bị che trong kiểu cũ (55 s mỗi 385 s, một trong mười node).
- Camera khu im đúng vào những lúc như các lần chạy cũ: lịch cũ vẫn được rút từ cùng hạt giống, lượt nào rút trúng `sonar-*` thì bỏ qua.
- E14 thêm một bảng tính lợi ích ở các mức im khác (0,1 %, 0,5 %, 5 %), vì lợi ích gần như tỉ lệ với mức này.

## 5. Chọn kiểu

`SimConfig.sonarModel`: `Boxes` (mặc định) hoặc `TenSensorNodes`. Biến môi trường `SPL_SONAR=boxes|nodes`, hoặc `"sonar"` trong `SplLocal.json`; `SPL_BOX_SILENT_SHARE` đổi mức im. `accept_run.py --sonar` và `e08_unity.py --sonar` chuyển tiếp. Giá trị lạ thì Unity từ chối chạy.

## 6. Kiểm tra và đo lại

- Kiểm tra 2 của `accept_run.py`: mỗi hộp im thì ô của nó thành `unknown` rồi trở lại, chín ô cùng tài khoản không đổi theo.
- Kiểm tra 6: hai hộp chỉ được đo cùng lúc khi cùng lượt, tức là cách nhau ít nhất ba ô.
- E8 chạy lại sáu hạt giống cũ, rồi E14. Kết quả cũ, cả dữ liệu thô, chuyển vào `Report/measurements/results/before/`; mã mới đọc dữ liệu cũ phải ra đúng con số cũ.

## 7. Đạt khi

Test EditMode và mọi cổng của `platform/check.py` đều qua; E8 và E14 có kết quả mới; báo cáo nói rõ điều gì đổi so với +0,9 điểm.

## Kết quả (2026-12-28)

Sáu lần chạy, cùng seed như trước, 1.138 lần đổi trạng thái, 106 lần hộp im.

| | Sáu node mười cảm biến | 60 hộp đơn |
|---|---|---|
| Một ô mất cảm biến | 1,4 % thời gian | 1,4 % thời gian |
| Chỉ hộp: bảng đúng | 98,0 % | 97,6 % |
| Thêm camera vùng phía sau | 98,9 % | 98,8 % |
| **Phần thêm của camera** | **+0,9 điểm** (0,3 đến 1,6) | **+1,2 điểm** (0,9 đến 1,5) |

- Mức thêm tăng vì cầu nối báo "không rõ" sau 10 s, còn nền tảng chờ 18 s mới bỏ một node im. Tính lại sáu lần chạy mới với luật 18 s thì được +1,0 điểm.
- Khoảng tin cậy hẹp hơn vì các lần im rải đều trên 60 ô, thay cho mười lần mà mỗi lần mất mười ô.
- Mức thêm gần như tỉ lệ với thời gian hộp im: 0,1 % thì +0,1 điểm, 0,5 % thì +0,4, 5 % thì +4,3. Pilot phải đếm con số này trên hộp thật.
- Lần chạy đầu trượt mục 1 (tin nhắn hợp lệ). Nhiều khả năng do công cụ kiểm tra chấm nhầm tin của mock phát lại lúc cuối; đã sửa ở `verify_simbridge.py`.
