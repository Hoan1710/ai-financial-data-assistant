# AI Financial Data Assistant

Bản tổng hợp của Đỗ Duy Hưng · 24022346, ngày 02/12/2026. **Bản bàn giao kỹ thuật phần phiếu; chưa phải báo cáo đánh giá sản phẩm hoàn chỉnh.**

## Bài toán và phạm vi

Người chuẩn bị bản tin doanh nghiệp cần so số liệu, đọc nguồn và mang kết quả vào buổi họp. Nhóm đề xuất hỏi bằng tiếng Việt trên báo cáo hợp nhất năm, với bốn chỉ tiêu: doanh thu thuần, lợi nhuận gộp, lợi nhuận sau thuế và tiền thuần từ hoạt động kinh doanh. Phạm vi đề xuất MWG, FRT, PNJ, DGW trong 2023–2025 tương ứng 48 vị trí cần đối chiếu; chưa công bố độ phủ thực vì chưa có bảng CSV đã bàn giao.

## Các phần hiện có trong kho mã

Hưởng có bộ hiểu câu bằng quy tắc, tập câu công khai và kiểm thử. Hoan có bộ tính Pandas, hợp đồng dữ liệu/nguồn, kết quả độc lập mỗi lượt và bộ số minh họa A. Các tên trường ở bộ hiểu câu và bộ tính chưa đồng nhất; Hoan cần ghép trước khi tuyên bố chạy được câu hỏi tự nhiên đến phiếu.

Hưng đã bổ sung `src/phieu/`: nhận xét dùng chung cho màn hình/phiếu, HTML tự chứa, xuất tệp tên riêng và năm ví dụ được sinh qua bộ tính. `app/` và `danh_gia/` hiện chưa có triển khai hay kết quả chấm. `data/BCTC_raw_pdf/` có báo cáo gốc; sự có mặt của PDF không đồng nghĩa các ô số đã được trích và kiểm tra.

## Cách tạo phiếu có thể kiểm lại

Phiếu nhận nguyên kết quả theo `src/tinh_so/mau_ban_giao.md`. Mỗi phiếu ghi câu hỏi, mã/năm/phạm vi, độ phủ, nhận xét, bảng kết quả, từng ô thiếu, lý do không tính được, số đồng đã dùng, mã nguồn, tài liệu, trang, dòng, cột, đơn vị gốc, bản dữ liệu và thời điểm xuất. Cách tính và JSON của lần trả lời cũng nằm trong HTML.

HTML không tải CSS, script hay font từ mạng. Liên kết báo cáo trực tuyến cần kết nối, nhưng người đọc vẫn thấy vị trí nguồn khi ngoại tuyến. Khi đổi dữ liệu, phiếu đã ghi không đọc lại CSV và không cập nhật theo phiên ứng dụng. Mỗi lần xuất dùng tên riêng và mở tệp ở chế độ không ghi đè. Câu nhận xét dựa trên các số Hoan đã tính, không giải thích nguyên nhân khi chưa có bằng chứng.

## Ví dụ đối chứng: công ty A, số minh họa

Nguồn: bảng công ty A trong AGENTS.md và `src/tinh_so/chay_thu.py`, không phải doanh nghiệp thực.

- Năm 2024: doanh thu 100 tỷ, lãi gộp 25 tỷ, lãi sau thuế 8 tỷ, tiền kinh doanh 6 tỷ.
- Năm 2025: doanh thu 120 tỷ, lãi gộp 24 tỷ, lãi sau thuế 9 tỷ, tiền kinh doanh -3 tỷ.
- Bộ tính trả doanh thu tăng 20%; tỷ lệ lãi gộp từ 25% xuống 20%, chênh -5 điểm phần trăm. Phiếu giữ đơn vị điểm phần trăm, không viết thành giảm 5%.
- Điều kiện lãi dương/tiền âm chọn A năm 2025, kèm cả hai số 9 và -3 tỷ cùng nguồn. Năm 2024 đủ số nhưng không thỏa điều kiện.
- Chọn A và B năm 2025: chỉ A đủ số, độ phủ 1/2. B thiếu hai chỉ tiêu; không suy ra B không thỏa điều kiện.
- Bản minh họa v2 chỉ thay lãi sau thuế 2025 từ 9 lên 10 tỷ để thử lưu phiếu cũ. Đây là thay đổi giả lập, không phải điều chỉnh báo cáo thật.

## Kiểm thử kỹ thuật và giới hạn bằng chứng

Lệnh kiểm thử và cách tạo phiếu ghi trong `huong_dan.md`. Kiểm thử phần Hưng bao phủ tỷ lệ và nguồn, trạng thái rỗng/thiếu số, mẫu gốc không dương, yêu cầu lỗi/hỏi lại, xếp hạng bằng nhau, JSON chụp nguyên kết quả, không sửa đầu vào, không ghi đè tệp và escape nội dung HTML/URL không tin cậy. Các kiểm thử tính số và hiểu câu được chạy cùng để kiểm tương thích hiện tại.

Các kiểm thử trên số minh họa không xác nhận độ chính xác trích báo cáo, hiệu quả thao tác, hay khả năng chạy trên máy khác. Mục tiêu 20/24 câu chưa được đo. Chưa có thời gian làm tay/dùng ứng dụng, nhận xét người dùng hoặc ảnh giao diện thật; do đó chưa thể kết luận ứng dụng giúp tiết kiệm thời gian.

## Kết quả cần bổ sung để chốt bài nộp

Đức bàn giao số liệu và nguồn thực có phiên bản. Hoan bàn giao luồng tích hợp cùng hướng dẫn chạy ứng dụng. Đức Anh bàn giao kết quả từng câu trong 24 câu giữ riêng, hai lượt dùng thử mỗi người theo thứ tự đảo, thời gian, độ đúng và các chỗ cần trợ giúp. Hưng đối chiếu từng số trước khi cập nhật báo cáo và slide; không thay kết quả đo đầu bằng kết quả sau sửa.

Biểu mẫu `tiep_nhan_ket_qua.csv` hiện chỉ có cột, chưa có số đo. `kich_ban_trinh_bay.md` chia bài nói 9 phút cho năm thành viên. Trước khi trình bày chính thức, thay ví dụ minh họa bằng phiếu số thật có đối chiếu và điền kết quả đo được.
