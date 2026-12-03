# Kịch bản 9 phút với dữ liệu thật v1

Cập nhật 03/12/2026. Nội dung ở `slide_noi_dung.json`, bản trình chiếu `slide.pdf`. Các ví dụ DGW và PNJ lấy từ CSV thật; công ty A chỉ dùng kiểm tình huống giả lập.

1. **Hoan · 0:00–1:00 · trang 1–2.** Nêu nhu cầu chuẩn bị bản tin. Chạy `python -m app.man_hinh`, mở địa chỉ được in, chọn dữ liệu v1 và bốn mã. Giải thích luồng hiểu câu → tính → nguồn → phiếu.
2. **Đức · 1:00–2:15 · trang 3.** Nêu 48 ô hợp lệ, mở CSV nguồn. Chỉ hai dòng DGW 2025: lãi sau thuế mã 60, trang PDF 10 và tiền kinh doanh mã 20, trang PDF 12, cột Năm nay. Phân biệt trang PDF với số in ở chân trang.
3. **Hưởng · 2:15–3:30 · trang 4.** Hỏi “Trong MWG, FRT, PNJ, DGW năm 2023, mã nào vẫn có LNST dương mà tiền kinh doanh lại âm?”. Kết quả đủ 4/4 và không có mã phù hợp. Hỏi tiếp “Còn năm 2024 thì sao?” để trả DGW, giữ điều kiện và danh sách.
4. **Hưng · 3:30–6:30 · trang 5–7.** Hỏi cùng điều kiện cho 2025, mở phiếu và chỉ 554,8972/-42,3885 tỷ đồng của DGW cùng hai nguồn. Mở phiếu PNJ 2023–2024: doanh thu 33.136,9292 → 37.822,8372 tỷ; biên 18,2835% → 17,6441%, giảm 0,6394 điểm phần trăm. Đóng ứng dụng rồi mở HTML đã tải. Nếu cần thiếu số/chuyển bản, dùng mẫu A có nhãn MINH_HOA.
5. **Đức Anh · 6:30–9:00 · trang 8.** Trình bày kết quả kỹ thuật 40 kiểm thử, tách khỏi đánh giá người dùng. Hiện chưa có điểm chấm 24 câu hay thời gian thực: nêu kế hoạch đo, không báo đã đạt 20/24. Khi có đo, cập nhật trang này bằng kết quả và bằng chứng. Kết thúc bằng một câu hỏi trong phạm vi CSV v1.

Trước buổi diễn tập, chuyển cả thư mục `ban_nop/` sang máy khác, mở PDF và HTML, kiểm tiếng Việt, dấu âm, nguồn và bản in A4 ngang. Phiếu thật nằm trong `phieu_that/`, mở `index_*.html` để tìm từng tình huống. Link báo cáo trực tuyến cần mạng, còn số và vị trí nguồn không cần ứng dụng đang chạy.

Quan sát người đọc tìm số và nguồn, ghi lời họ nói, thời gian thực và chỗ cần trợ giúp vào biểu mẫu tiếp nhận. Không dùng kiểm thử tự động thay số đo người dùng.
