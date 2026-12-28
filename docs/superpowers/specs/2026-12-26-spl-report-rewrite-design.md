# Báo cáo giai đoạn 1 viết lại, chỉ về SmartParkingLot: thiết kế

Ngày 2026-12-26 · Trạng thái: **đã được duyệt ngày 2026-12-26** · Nhánh `docs/spl-report`, tách từ `main` (1a7fdb6)

Ký hiệu: **[Bạn]** là điều bạn đã quyết; **[Đề xuất]** là lựa chọn của mình, bạn có thể sửa.

## 1. Mục đích

Bản 118 trang có số liệu sai nên không dùng được. Báo cáo mới giữ khung của bản đó, viết lại lời, và chỉ chứa
số đo lại được hoặc dẫn được nguồn.

- **[Bạn]** Chỉ viết về SmartParkingLot. Không đo và không viết về SmartParking.
- **[Bạn]** Bỏ hẳn bàn thử tỉ lệ 1:64.
- **[Bạn]** Thông số thiết kế đọc lại từ mã nguồn và tài liệu hiện tại.
- **[Bạn]** Mục của SmartParking trong khung cũ được thay bằng phần tương ứng của SmartParkingLot.
- **[Bạn]** Bìa ghi cả nhóm ba người như bản cũ.
- **[Bạn]** Giá linh kiện tra trên thị trường hiện tại.
- **[Đề xuất]** Viết tiếng Anh như mẫu cũ, khoảng 80–100 trang. Bản 118 trang giữ nguyên trên nhánh của nó.

**Không làm:** không chép câu nào có số từ bản cũ, không đoán số, không gọi kết quả mô phỏng là kết quả thực địa.

## 2. Các cách đã cân nhắc

| Cách | Được | Mất |
|---|---|---|
| **A. Giữ khung, thay phần tương ứng (bạn chọn)** | Đủ 7 chương, chương nào cũng có nội dung thật | Phải viết mới gần hết |
| B. Chỉ cắt phần SmartParking | Nhanh, sát khung cũ nhất | Chương 3 và 5 gần như trống |
| C. Sửa thẳng trên bản cũ | Ít việc nhất | Số sai dễ sót lại; bỏ vì trái với yêu cầu của bạn |

## 3. Khung mới

Có áp dụng nhận xét của giảng viên trong `SmartParking/report/sample/REVIEWS.md`.

| Chương | Nội dung | Thay cho phần cũ |
|---|---|---|
| 1. Introduction | Bối cảnh, bài toán (kèm hình đổi thẻ, đổi biển số), 5 yêu cầu của thầy, giải pháp hiện có, hướng làm, **mục tiêu đo được**, đóng góp, tóm tắt từng chương | "Câu hỏi nghiên cứu" bị bỏ, vì thầy chê lối này |
| 2. Background (tối đa 25 trang) | Đọc biển số Việt Nam, kiểu và màu xe, so hai ảnh của một xe, phát hiện ô đỗ bằng camera và bằng siêu âm, MQTT và lưu chuỗi thời gian, mô phỏng, thẻ RFID, thước đo thống kê, lý do chọn công nghệ | Re-ID → so ảnh vào và ra; bỏ truyền video và ESP-NOW |
| 3. Requirements and acceptance criteria | Bãi 60 ô, kịch bản, yêu cầu, bảng tiêu chí đạt/chưa đạt, mốc so sánh, cách đo và loại bằng chứng | Số liệu nền của cổng và bàn thử |
| 4. Architecture and implementation | Kiến trúc, 8 quyết định, mặt bằng, luồng cổng, chống đổi xe, hai cách giám sát ô, hợp đồng thông điệp, dữ liệu, khi hỏng thì sao, phần cứng và giá, tổ chức mã nguồn, mô phỏng Unity | Gộp hai tệp chương 4 cũ |
| 5. Core pipeline evaluation | Biển số, kiểu xe, màu, so xe ở cổng ra, tốc độ nhận dạng, tốc độ cập nhật màn hình | Re-ID và truyền video |
| 6. Integration and deployment | Cổng từ ảnh đến lệnh mở, kịch bản gian lận, chạy cùng Unity, so hai cách giám sát trong mô phỏng, giao diện, triển khai, độ bền, kiểm thử tự động, lỗi đã gặp | Đầu đọc ESP32, bàn thử |
| 7. Conclusion | Mục tiêu so với kết quả, bài học, giới hạn, kế hoạch giai đoạn 2 | Phần nối hai hệ thống |
| Phụ lục | A: cài đặt, cấu hình, API, script đo, khai báo dùng AI. B: hợp đồng thông điệp, bảng truy vết yêu cầu | Giữ |

Hộp trần (`feat/ceiling-box`) chưa chạy trên phần cứng và chưa vào `main`, nên **[Đề xuất]** chỉ xuất hiện trong kế
hoạch giai đoạn 2. Lịch giai đoạn 2 giữ mốc tháng 1–5/2027 bạn đã chọn trước đây, chỉ còn việc của SmartParkingLot.

## 4. Những gì sẽ đo

Đo trên PC này (i5-13400F, RTX 5060, Windows 11), mã ở commit 1a7fdb6. Mỗi phép đo có script trong
`Report/measurements/` và tệp kết quả thô ghi ngày, commit và cỡ mẫu.

| # | Phép đo | Dữ liệu | Đối chiếu |
|---|---|---|---|
| E1 | Mười cổng kiểm thử tự động | Mã hiện tại | Tất cả phải đạt |
| E2 | Đọc đúng cả biển số, bằng đúng tệp mô hình đang chạy | Tập kiểm tra công khai winter2897 | FR-3.1 (đích là ảnh cổng, nên chỉ để tham khảo) |
| E3 | Kiểu thân xe, bằng đúng tệp mô hình đang chạy | Tập kiểm tra công khai VTID2 và Stanford Cars | FR-3.5 |
| E4 | Màu xe | Ảnh công khai đã dán nhãn (do Claude dán, sẽ ghi rõ) | FR-3.6 |
| E5 | So xe vào với xe ra: giữ lại, cảnh báo, cho qua | Các cặp xe khác nhau của VTID2 | Chưa có đích |
| E6 | Thời gian nhận dạng một ảnh | Ảnh Full HD và 12 MP | NFR-2 |
| E7 | Từ ảnh và thẻ đến lệnh mở cổng, kèm bảng kịch bản gian lận | Stack tạm, ảnh công khai dán biển số giả | NFR-2, FR-4.x |
| E8 | Chạy cùng Unity: 10 kiểm tra, độ chính xác và độ trễ của camera và siêu âm | 4 lượt, mỗi lượt khoảng 35 phút, khác hạt giống ngẫu nhiên | FR-10.2 (từ 1.000 quan sát), NFR-1 |
| E9 | Từ sự kiện đến màn hình, với 1, 10 và 50 máy xem | Stack tạm | NFR-3, NFR-6 |
| E10 | Khởi động lại broker và backend: có mất sự kiện không | Stack tạm | NFR-5 |
| E11 | Dung lượng lưu mỗi ngày và mỗi năm | Cơ sở dữ liệu đang chạy, chỉ đọc | NFR-7 |
| E12 | Thời gian khởi động, bộ nhớ | Stack tạm | Chưa có đích |

**Không đo được trong giai đoạn 1, sẽ ghi là chưa đo:** ảnh cổng thật, cảm biến thật, xe máy thật, chạy liên tục
72 giờ, chi phí lắp đặt thật.

Bốn điều cần biết trước:

- **E2 và E3 có thể ra lại số cũ.** Mô hình và tập kiểm tra không đổi, nên kết quả giống bản cũ là bình thường.
- **E11 nhiều khả năng cho kết quả xấu.** Tài liệu ghi 30.727 dòng một ngày; ngày 24/12 cơ sở dữ liệu ghi khoảng
  163.000. Nếu đúng vậy, dung lượng một năm sẽ sát giới hạn 20 GB của NFR-7. Báo cáo sẽ ghi đúng kết quả đo.
- **E10 cũng có thể cho kết quả xấu.** Theo mã, backend nối broker mà không giữ phiên (`core/mqtt.py`), nên sự kiện gửi
  trong lúc backend tắt có thể mất. Bộ đệm 500 sự kiện của NFR-5 nằm ở thiết bị thật, chưa có để đo.
- **E8 cần thêm một tham số hạt giống cho mô phỏng**, nếu không bốn lượt sẽ có cùng dòng xe. Thay đổi nằm trên nhánh
  báo cáo, không gộp vào `main` khi bạn chưa đồng ý.

Hệ thống đang chạy không bị đụng tới, trừ các câu truy vấn chỉ đọc của E11. Nó vẫn chạy nền khi đo, và báo cáo sẽ ghi
điều này.

## 5. Giữ cho số không sai lần nữa

1. **Không gõ tay số đo.** Script đọc tệp kết quả thô và sinh ra `numbers.tex`; các chương chỉ gọi tên số.
2. **`Report/SOURCES.md` viết mới.** Mỗi số thiết kế có tệp và dòng trong mã; mỗi số từ tài liệu ngoài có đường dẫn
   đã mở lại. Không mở lại được nguồn thì bỏ số đó.
3. **Đối chiếu với bản cũ.** Script liệt kê mọi số xuất hiện trong cả hai bản; mình xem từng số và ghi lý do giữ.
4. **Mỗi kết quả ghi loại bằng chứng:** tập công khai, mô phỏng, kiểm thử tự động, hay thiết kế.
5. **Soát cuối** toàn bộ PDF, so lại từng bảng với tệp kết quả.

## 6. Giá linh kiện

Tra giá bán hiện tại ở cửa hàng Việt Nam cho từng dòng của `docs/07`, ghi tên cửa hàng, đường dẫn và ngày xem; thiếu
thì lấy giá nước ngoài và ghi rõ. Mỗi dòng cố tìm hai nơi bán và dùng giá thấp hơn của hàng còn bán. Dòng nào không
tìm được thì để "--". Bảng ghi rõ đây là giá niêm yết, chưa gồm phí giao và công lắp.

## 7. Hình

- Sơ đồ vẽ lại bằng TikZ: kiến trúc tổng thể (đầu vào, đầu ra, khối nào ở chương nào), luồng vào và ra, chống đổi xe,
  mặt bằng bãi.
- Ảnh giao diện và Unity chụp mới từ stack tạm. Không dùng hình nào của bản cũ, trừ logo trường.
- Mọi biển số thật trong ảnh đều được che. Biển số giả do script dán thì để nguyên và ghi rõ.
- Link video mô phỏng giữ lại, ghi ngày quay 16/10/2026.

## 8. Thứ tự làm

1. Dựng khung LaTeX và công cụ sinh số.
2. Đo E1–E12, song song với tra giá và mở lại nguồn tài liệu tham khảo.
3. Viết chương 3 và 4, rồi 5 và 6, rồi 1, 2, 7, sau cùng là tóm tắt và phụ lục.
4. Dựng PDF, soát số, gửi bạn. Không đẩy lên GitHub và không gộp khi bạn chưa đồng ý.

## 9. Xong là khi

- PDF dựng không lỗi, không còn tham chiếu trống.
- Mọi số trong PDF có dòng nguồn hoặc tệp kết quả.
- Không còn nhắc tới SmartParking hay bàn thử, trừ khi bạn muốn.
- Mỗi yêu cầu của thầy có mục trả lời và ghi rõ đã làm gì, chưa làm gì.
