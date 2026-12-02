# Quy ước chấm điểm và nghiệm thu | Bộ đánh giá độc lập

Tài liệu này chốt cách chấm chung cho cả nhóm từ Tuần 1 (phụ trách: **Lê Đức Anh · 24022250**). Bộ **24 câu chấm chính thức** được giữ riêng đến Tuần 4 để bảo đảm đánh giá độc lập, không trùng với 20 câu thử công khai trong `src/hieu_cau/cau_thu.csv`.

## 1. Cấu trúc bộ 24 câu chấm (6 nhóm × 4 câu)

| Nhóm | Số câu | Điều kiện để tính Đạt |
|---|---|---|
| **Tra cứu** | 4 | Đúng mã công ty, năm, chỉ tiêu, giá trị, đơn vị và mở được đúng vị trí số gốc (tài liệu, trang, dòng, cột). |
| **So sánh hoặc xếp hạng** | 4 | Đúng danh sách mã đang xét, đúng thứ tự giảm dần, giữ tất cả mã đồng hạng ở vị trí cuối và kèm nguồn đầy đủ. |
| **Tăng giảm** | 4 | Đúng năm gốc và năm sau; phân biệt rõ mức chênh bằng tiền với tăng trưởng phần trăm; không tính `%` khi năm gốc bằng 0 hoặc âm. |
| **Hỏi tiếp** | 4 | Chạy đúng thứ tự lượt hỏi đã ghi; đổi đúng năm hoặc thêm đúng mã mà vẫn giữ phần còn lại của yêu cầu; xóa sạch ngữ cảnh sau khi bấm bắt đầu lại. |
| **Tìm mã theo điều kiện** | 4 | Đúng danh sách mã thỏa điều kiện; hiển thị các con số tạo nên kết luận kèm đủ nguồn; ghi rõ độ phủ `số mã đủ dữ liệu / tổng mã đã chọn`. |
| **Thiếu thông tin** | 4 | Hỏi lại đúng điểm còn mơ hồ (ví dụ gặp từ “lãi” hỏi lãi gộp hay lãi sau thuế) hoặc giải thích đúng mã thiếu số / doanh thu không dương để tính tỷ lệ. |

## 2. Nguyên tắc chấm & làm tròn

1. **Tính đủ mẫu số:** Điểm tổng tính trên đủ **24 câu**. Các câu bị đứng máy, lỗi hệ thống hoặc không trả kết quả đều tính là không đạt trong mẫu số 24. Mục tiêu đề xuất của nhóm là **≥ 20/24**.
2. **Bảo toàn kết quả lần đầu:** Toàn bộ kết quả chấm lần đầu trên bản chốt được giữ nguyên làm bằng chứng trong `danh_gia/ket_qua.csv`. Mọi lần chạy lại sau khi sửa lỗi được ghi ở cột/lượt riêng.
3. **Quy ước đơn vị và làm tròn:**
   - Phép tính thực hiện trên **đơn vị đồng** (`VND`), chỉ quy đổi sang **tỷ đồng** hoặc **triệu đồng** ở tầng hiển thị và phiếu.
   - Tỷ lệ phần trăm làm tròn **2 chữ số thập phân** khi hiển thị, nhưng mọi phép so sánh điều kiện (như biên lãi gộp giảm) phải so sánh **trước khi làm tròn**.
   - Số âm phải giữ nguyên dấu âm (`−`), không dùng trị tuyệt đối làm mất dấu.
4. **Hỏi nối tiếp đúng thứ tự:** Các câu hỏi tiếp chỉ hợp lệ khi chạy ngay sau câu tiền nhiệm thành công tương ứng; nếu người dùng bấm *“Bắt đầu lượt mới”*, câu thiếu thông tin sau đó bắt buộc phải hỏi lại.

## 3. Một số ví dụ minh họa cách chấm (khác với 20 câu công khai và 24 câu giữ kín)

| Tình huống mẫu | Điều kiện đầu vào | Đầu ra đạt chuẩn |
|---|---|---|
| Tra cứu đơn lẻ | Chọn `MWG`, hỏi doanh thu thuần năm 2023 | Hiển thị đúng giá trị quy đổi từ `118.279.788.455.442` đ kèm nguồn trang 9 BCKQKD hợp nhất 2023. |
| Hỏi mơ hồ | Hỏi “DGW năm 2024 lãi bao nhiêu?” | Trạng thái `hoi_lai`, không tự chọn một loại lãi và không xuất bảng số giả. |
| Thiếu năm gốc hoặc doanh thu âm | Hỏi `%` tăng trưởng với năm gốc `≤ 0` | Không chia cho số không dương; hiển thị hai con số gốc, chênh lệch tiền và ghi rõ lý do bỏ tính `%`. |
| Bảng rỗng sau lọc | Hỏi mã có LNST dương nhưng tiền HĐKD âm năm 2025 chỉ trên `[MWG, FRT]` | Trạng thái `tra_loi`, bảng rỗng, báo rõ đã kiểm đủ `2/2` mã và không có mã nào thỏa điều kiện. |
