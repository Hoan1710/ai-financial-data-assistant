# AI Financial Data Assistant

Bản tổng hợp của Đỗ Duy Hưng · 24022346, cập nhật 03/12/2026. Các ví dụ doanh nghiệp bên dưới được chạy trên CSV thật v1 trong kho dự án; kết quả dùng thử với người dùng chưa có.

## Bài toán và phạm vi dữ liệu

Người chuẩn bị bản tin doanh nghiệp cần hỏi số tài chính, xem nguồn và mang kết quả ra ngoài ứng dụng. Hệ thống nhận câu hỏi tiếng Việt trên bốn chỉ tiêu: doanh thu thuần, lợi nhuận gộp, lợi nhuận sau thuế và tiền thuần từ hoạt động kinh doanh, phạm vi hợp nhất năm.

CSV `data/v1/so_lieu.csv` và `nguon.csv` đã có dữ liệu MWG, FRT, PNJ, DGW trong 2023–2025: 48 ô số hợp lệ và 48 dòng nguồn. Đây là độ phủ theo cấu trúc dữ liệu nhóm bàn giao, không phải kết quả chấm độc lập độ chính xác của 48 ô. Hai nguồn CSV được ghi hash SHA-256 trong danh mục phiếu thật để tái lập đầu vào. Các PDF gốc nằm trong `data/BCTC_raw_pdf/`.

## Luồng thực hiện

Bộ hiểu câu của Hưởng chuyển câu hỏi thành yêu cầu có mã, năm, chỉ tiêu, phép và điều kiện. Bộ nối của Hoan chuẩn hóa yêu cầu, đọc CSV của Đức và tính bằng Pandas. Giao diện Đức Anh lưu snapshot từng lượt để hỏi tiếp, xem nguồn và tải phiếu. Hưng nhận nguyên kết quả, viết nhận xét, xuất HTML và tổng hợp bài nộp.

Khi tải, adapter của ứng dụng tìm `src.phieu.tao_phieu_html`. Hưng đã bổ sung tên API đó và hỗ trợ hợp đồng tiền kinh doanh mới `tien_thuan_hdkd_dong`; không sửa mô-đun của thành viên khác. Phiếu xử lý cả các điều kiện đơn lẻ của bộ tính, yêu cầu ngoài phạm vi và trường hợp không đủ số.

## Phiếu và khả năng kiểm lại

Mỗi phiếu ghi câu hỏi, mã/năm/phạm vi, số mã đủ dữ liệu, bảng trả lời, nhận xét, ô thiếu, giới hạn tính toán, số đồng đã dùng và nguồn. Tỷ lệ nhận từ Hoan đã nhân 100: giá trị 20 hiển thị là 20%, chênh hai tỷ lệ dùng điểm phần trăm. Phần trình bày tiền theo tỷ đồng, tối đa bốn chữ số sau dấu phẩy; số đồng và JSON nguyên kết quả vẫn được giữ.

HTML tự chứa, không tải CSS/font/script từ mạng. Khi đóng ứng dụng, dữ liệu không thay theo phiên chạy hoặc CSV mới. Tệp mới và danh mục mới có tên riêng; không ghi đè lần xuất cũ. Nguồn gồm tài liệu, trang PDF từ 1, dòng, cột và đơn vị; trang PDF có thể khác số trang in. Link báo cáo trực tuyến có vị trí trang và cần mạng. Người đọc vẫn thấy vị trí nguồn khi ngoại tuyến.

## Kết quả chạy trên dữ liệu thật v1

Bộ phiếu trong `ban_nop/phieu_that/` được sinh qua câu hỏi tự nhiên → bộ nối → bộ tính → phiếu, không điền tay kết quả. Mở danh mục HTML trong thư mục để xem từng phiếu và JSON để đọc nguyên số.

- **Lãi dương/tiền kinh doanh âm, năm 2025:** đủ số 4/4 mã; DGW thỏa điều kiện, lãi sau thuế 554.897.159.618 đồng và tiền kinh doanh -42.388.528.779 đồng. Hai số hiển thị lần lượt 554,8972 và -42,3885 tỷ đồng. Nguồn DGW 2025: trang PDF 10, dòng mã 60; trang PDF 12, dòng mã 20, cột Năm nay, đơn vị VND. Đã mở và đối chiếu trực quan hai trang PDF cục bộ này.
- **Doanh thu tăng/biên giảm, 2023–2024:** đủ số 4/4 mã; PNJ thỏa điều kiện. Doanh thu từ 33.136.929.196.429 lên 37.822.837.171.385 đồng, tỷ lệ lãi gộp từ 18,2835% xuống 17,6441%, giảm 0,6394 điểm phần trăm. Đã đối chiếu trực quan số doanh thu và lãi gộp hai năm trên trang PDF 10 của BCTC PNJ 2024; CSV lưu nguồn năm 2023 riêng để truy lại.
- **Không có mã phù hợp, năm 2023:** đủ số 4/4 mã; không mã nào đồng thời có lãi sau thuế dương và tiền kinh doanh âm. Bảng rỗng là kết quả đã kiểm đủ, không phải lỗi thiếu số.
- **Hỏi tiếp từ 2023 sang 2024:** giữ bốn mã và điều kiện lãi dương/tiền âm, trả DGW năm 2024 với lãi 448.547.310.254 đồng và tiền kinh doanh -107.551.659.849 đồng.
- **So sánh doanh thu MWG/FRT 2025:** phiếu ghi hai số và xếp hạng trong hai mã đã chọn, kèm nguồn riêng cho từng số.

Các nhận xét trên chỉ mô tả điều kiện quan sát được. Không suy ra nguyên nhân biến động hoặc khuyến nghị đầu tư từ những phép lọc này.

## Kiểm thử và giới hạn bằng chứng

Lệnh kiểm trong `huong_dan.md` chạy thành công 40 kiểm thử ngày 03/12/2026. Các phần được kiểm gồm hiểu câu công khai, nạp 48 ô, phép tính, trạng thái thiếu số/không có kết quả, gốc không dương, lọc đơn lẻ, escape HTML, giữ JSON và tệp cũ, API adapter và HTTP tải đúng lượt cũ sau khi hỏi tiếp.

Bộ 20 câu công khai được dùng trong kiểm thử tích hợp; không thay thế bộ 24 câu giữ riêng của Đức Anh. Chưa có điểm 24 câu độc lập, thời gian làm tay/dùng ứng dụng, nhận xét người dùng hoặc kiểm tra máy thứ hai. Mục tiêu ít nhất 20/24 là mục tiêu nhóm đề xuất, không phải số đo đã đạt. Không kết luận ứng dụng tiết kiệm thời gian khi chưa có phép đo.

CSV v1 đủ số nên tình huống thiếu dữ liệu và chuyển bản v1/v2 vẫn được kiểm bằng bộ công ty A riêng trong `phieu_mau/`, có nhãn MINH_HOA. Không sửa hoặc làm thiếu CSV thật để tạo bằng chứng giả về dữ liệu doanh nghiệp.

## Bàn giao và phần còn lại

Hưng bàn giao code xuất phiếu, bộ phiếu thật có snapshot/nguồn, hướng dẫn chạy và API, báo cáo này, slide PDF và nguồn nội dung, kịch bản 9 phút, biểu mẫu tiếp nhận kết quả. Hướng dẫn đã cập nhật để chạy giao diện thật bằng `python -m app.man_hinh`.

Đức Anh tiếp tục chấm độc lập 24 câu, dùng thử hai người với thứ tự đảo, kiểm tải và ngoại tuyến trên máy thứ hai. Các thành viên sửa lỗi theo phần phụ trách, giữ kết quả lần chấm đầu. Hưng nhận bằng chứng để hoàn thiện phần đánh giá và bài trình bày; không tạo thay số đo hay phát biểu người dùng.
