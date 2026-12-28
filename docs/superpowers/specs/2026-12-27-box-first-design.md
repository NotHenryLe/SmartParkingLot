# Hộp ở mỗi ô là hệ thống chính, camera khu và Pi 5 là bản nâng cấp

Ngày 2026-12-27 · Thay phần "nguồn chính / nguồn đối chứng" trong tài liệu 04 §1

Ký hiệu: **[Bạn]** là điều người dùng đã quyết; **[Đề xuất]** là lựa chọn của người thiết kế, có thể sửa.

## 1. Quyết định

- **[Bạn]** Hệ thống dùng hộp: mỗi ô một hộp có ESP32-CAM và cảm biến siêu âm, gửi về máy chủ. Dự án tiếp tục theo hướng này.
- **[Bạn]** Pi 5 chạy học sâu là phần nâng cấp tùy chọn: 7 camera khu và 4 Raspberry Pi 5. Không có phần này hệ thống vẫn chạy đủ.
- **[Bạn]** Không tải bộ ảnh bãi đỗ công khai. Mức cải thiện lấy từ mô phỏng của dự án và từ các bài báo.
- **[Đề xuất]** Khi có nâng cấp, hộp **vẫn đứng trước**. Camera khu thế chỗ khi hộp im lặng. Chỉ đưa camera lên trước khi đo thật cho thấy nó đúng hơn hộp (mục 4).

Máy tính đọc biển số ở cổng (Pi 5 kèm Hailo-8L) là việc khác và giữ nguyên. Tài liệu 08 §7 tính ra một Pi 5 không có Hailo thì quá chậm cho bốn làn.

## 2. Các cách đã cân nhắc

Giá linh kiện cho 60 ô, đọc từ trang cửa hàng ngày 2026-12-27; hai dòng cuối là giá ngày 2026-12-26.

| Cách | Được | Mất | Giá | Kết quả |
|---|---|---|---|---|
| **A. Hộp ở mỗi ô** | Hỏng một hộp chỉ mất một ô; ảnh gần để người trực xem; lắp thêm từng ô một | 60 thiết bị phải cấp nguồn và nối Wi-Fi; cần chỗ treo cao khoảng 2,4 m | 35,4 triệu (19,8 triệu nếu có trần) | **Chọn** |
| **B. A thêm camera khu và Pi 5** | Có nguồn thứ hai cho mỗi ô; phân biệt xe với vật khác | Thêm 7 cột, 4 máy tính, phải huấn luyện mạng | thêm 40,6 triệu | **Nâng cấp tùy chọn** |
| C. Chỉ camera khu và Pi 5 | Ít thiết bị | Một camera hỏng mất cả khu; phụ thuộc mạng chưa huấn luyện | khoảng 40 triệu | Loại |
| D. Cảm biến siêu âm rời, mười cái một ESP32 | Rẻ nhất | Không có ảnh; dây dài; một ESP32 hỏng mất mười ô | 19,7 triệu (4,1 triệu nếu có trần) | Loại, nhưng là đường lùi nếu ESP32-CAM khó mua |

Điểm cần biết: hộp đắt hơn cách D khoảng 15,7 triệu. Khoản đó mua được ảnh ở từng ô và việc hỏng hóc không lan.

## 3. Hộp

Hộp lấy theo thiết kế ngày 2026-12-22 , với các thay đổi sau để dùng cho cả bãi.

| Phần | Bản mẫu một ô | Cả bãi |
|---|---|---|
| Nguồn | Pin, tính được 6–10 ngày | Dây 24 V, mỗi hộp một mạch hạ áp 5 V. Thay pin cho 60 hộp mỗi tuần là không khả thi |
| Chỗ lắp, ô ô tô | Giữa ô, camera nghiêng 20° | 2,0–2,5 m sau vạch trước |
| Chỗ lắp, ô xe máy | Chưa có | 1,0 m sau vạch trước, cao 2,4 m, camera nhìn thẳng xuống, cạnh dài của ảnh theo chiều dài ô |
| Quy tắc siêu âm | Có xe khi đo được dưới H − 0,50 m; trung vị; 2 trong 3 | Giữ nguyên, đo mỗi 2 s |
| Ảnh | Cầu nối so với ảnh ô trống | Giữ nguyên. Cách này biết "có vật", không biết vật đó là xe hay thùng carton |

Với ống kính 54° × 42°, camera ở 2,4 m thấy khoảng 2,4 × 1,8 m mặt sàn, đủ phủ ô xe máy 2,2 × 1,0 m. Đây là số tính, cần kiểm tra trên hộp thật.

**Hộp cạnh nhau có thể nghe nhầm tiếng của nhau.** Các cảm biến chung một ESP32 lần lượt phát, còn 60 hộp rời thì không ai điều phối. Hai hộp cùng nhịp 2 s có thể trùng lượt trong nhiều phút. **[Đề xuất]** Cầu nối trả về cho mỗi hộp một lượt đo trong nhịp 2 s. Một lượt năm lần đo mất 0,3 s, nên có sáu lượt; năm hộp trong một hàng nhận năm lượt khác nhau.

**Gắn vào nền tảng.** Cầu nối nói thay cho hộp bằng đúng tài khoản và bản tin đang có: siêu âm là các node `sonar-*`, ảnh là nguồn `camera`. Không phải sửa backend.

## 4. Nâng cấp hơn bao nhiêu

Thí nghiệm E14 (`Report/measurements/e14_upgrade.py`) phát lại sáu lần chạy của bãi mô phỏng và hỏi: ở từng ô, từng lúc, bảng báo đúng hay sai. Các cách được so trên cùng ô, cùng lúc.

**Đo lại ngày 2026-12-28, với 60 hộp đơn trong mô phỏng:** chỉ hộp 97,6 %, hộp trước và camera thế chỗ 98,8 %, tức **+1,2 điểm** (0,9 đến 1,5), khi mỗi hộp im 1,4 % thời gian. Hộp im 0,1 % thì chỉ còn +0,1 điểm. Quyết định "hộp trước" không đổi. Số mới và lý do ở `docs/04-slot-monitoring.md` §6.5; bảng dưới là số ngày 27.

| Cách | Bảng đúng | Sai hoặc không rõ | Hơn hộp |
|---|---|---|---|
| Chỉ hộp | 98,0 % thời gian | 2,0 % | — |
| Hộp trước, camera thế chỗ | 98,9 % | 1,1 % | **+0,9 điểm** (0,3 đến 1,6) |
| Camera trước, mạng không bao giờ sai | 99,2 % | 0,8 % | +1,2 điểm (0,4 đến 2,0) |
| Camera trước, mạng đúng 97,7 % (huấn luyện trên ảnh của chính bãi) | 96,9 % | 3,1 % | −1,1 điểm |
| Camera trước, mạng đúng 95,1 % (YOLO11n, không huấn luyện thêm) | 94,4 % | 5,6 % | −3,6 điểm |

Hai dòng cuối lấy độ đúng của mạng từ bài báo rồi tính, không phải đo trên bãi. Mạng tốt nhất trong các bài (99,7 %) mất 16 s một ảnh trên Raspberry Pi 4, nên không chạy được mỗi 2 s.

Nếu cảm biến thật kém hơn cảm biến mô phỏng thì camera có giá trị hơn. Ví dụ hộp chỉ còn đúng 93,2 % thời gian: camera đứng trước với mạng 97,7 % sẽ hơn 3,7 điểm.

**Quy tắc quyết định:** đo hộp và camera trên cùng ô ở pilot. Camera chỉ đứng trước khi nó đúng hơn hộp; bằng nhau thì hộp đứng trước.

**Những điều các số này không nói được**
- Đây là mô phỏng. Cảm biến ảo gần như không sai, mặt nạ xe của camera ảo là hoàn hảo.
- Phần +0,9 đến từ lúc hộp im lặng. Mô phỏng cố ý tắt node trong 2,9 % thời gian; bãi thật có thể ít hơn, khi đó lợi ích cũng ít hơn.
- Vật không phải xe đứng trong 0,4 % thời gian, do chương trình mô phỏng đặt ra. Ô có thùng rác thì tài xế cũng không đỗ được, nên hộp báo "có vật" chưa hẳn là sai.
- Mô phỏng dùng node mười cảm biến, đo mỗi 1,8 s, không phải hộp đo mỗi 2 s. Quy tắc quyết định giống nhau; hộp chậm hơn khoảng 0,4 s.

## 5. Đã đổi gì, còn thiếu gì

Đã đổi: ô mới và ô do `seed.py` tạo lấy siêu âm làm nguồn chính; tài liệu 01, 02, 04, 05, 07; báo cáo Phase 1. Trên hệ thống đang chạy chưa đổi gì; người quản trị đổi từng ô ở trang Zones.

Chưa làm, theo thứ tự:
1. Lắp một hộp thật và đo (các bước 1–7 của thiết kế ngày 2026-12-22).
2. ~~Unity mô phỏng hộp thay cho node mười cảm biến, rồi chạy lại E8 và E14.~~ Làm ngày 2026-12-28, thiết kế ở `2026-12-28-single-boxes-in-unity-design.md`.

Đã làm sau khi bản này được viết (vào `main` ngày 2026-12-28, thiết kế ở `2026-12-27-many-boxes-design.md`): một cầu nối cho 60 hộp, lượt đo cho từng hộp, và mỗi khu chọn ai gửi nguồn `camera`. Mới thử với hộp giả.
