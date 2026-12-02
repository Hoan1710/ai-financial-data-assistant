# Hướng dẫn bàn giao phần phiếu của Hưng

## Chạy ngay

Từ thư mục gốc `ai-financial-data-assistant`, dùng Python 3.10 trở lên:

```powershell
python -m pip install -r requirements.txt
python -m src.phieu.chay_thu
python -m unittest src.phieu.test_phieu -v
```

Mở `ban_nop/phieu_mau/danh_muc.json` để tìm năm phiếu vừa xuất: đủ số, thiếu mã B, không có mã phù hợp, tỷ lệ lãi gộp giảm và bản dữ liệu mới. Tên tệp gồm mã, năm, bản dữ liệu, thời điểm và mã riêng của lần xuất. Chạy lại tạo tệp mới, không ghi đè phiếu cũ. Toàn bộ số trong các phiếu này là **minh họa**, lấy bảng công ty A ở AGENTS.md. Các tệp PDF tài chính gốc đã có trong `data/BCTC_raw_pdf/`, nhưng chưa có CSV số liệu/nguồn đã đối chiếu để tạo phiếu thật.

Đóng ứng dụng rồi mở HTML bằng trình duyệt. Ngắt mạng: câu hỏi, bảng, số gốc, dòng/cột/trang nguồn, bản dữ liệu và ngày xuất vẫn đọc được. Dùng Ctrl+P, chọn A4 ngang để in. Link HTTP(S) báo cáo thật cần mạng; đường dẫn tương đối trong repo được in như văn bản vì phiếu có thể được mang sang máy khác. Nguồn minh họa `AGENTS.md`, trang 1 là vị trí giả lập theo bộ mẫu của Hoan; bảng công ty A trong AGENTS.md mới là chỗ đối chiếu.

## API bàn giao cho Đức Anh

```python
from src.phieu import tao_html, tao_ten_tep, tao_nhan_xet, xuat_phieu

# ket_qua là dict trả nguyên từ src.tinh_so.tra_loi(...).
nhan_xet_tren_man_hinh = tao_nhan_xet(ket_qua)  # list[str]
noi_dung = tao_html(ket_qua, cau_hoi="Câu hỏi gốc người dùng")
ten_tep = tao_ten_tep(ket_qua)
tep_da_luu = xuat_phieu(ket_qua, "ban_nop/phieu_da_xuat", "Câu hỏi gốc")
```

Nút tải nhận `noi_dung.encode("utf-8")`, tên `ten_tep`, MIME `text/html; charset=utf-8`. Tạo lại nội dung từ **kết quả lượt hiện tại** khi chuẩn bị nút tải. Dùng `tao_nhan_xet` trên màn hình để cùng lời nhận xét với phiếu. Phần này không thêm phụ thuộc ngoài thư viện chuẩn Python; script chạy minh họa dùng Pandas đã có trong requirements.txt.

`tao_html` không đọc lại dữ liệu, không tính lại tỷ lệ và không truy cập mạng. Tiền nhận bằng đồng và chỉ đổi đơn vị khi trình bày; giá trị tỷ lệ 20 được in là 20%. Số đồng và toàn bộ JSON gốc được lưu trong phiếu để giữ chính xác số. Ngày xuất theo UTC+07:00, thời điểm tính của Hoan vẫn được giữ riêng. Chỉ mở liên kết nguồn HTTP(S); nội dung câu hỏi, nguồn và mã được escape HTML.

## Tích hợp còn chờ

- Đức: CSV số liệu hợp nhất, bảng nguồn có vị trí thật, tên bản dữ liệu, lý do ô thiếu.
- Hoan: ghép đầu ra bộ hiểu câu của Hưởng với hợp đồng bộ tính. Hiện hai mô-đun dùng các trường khác nhau (`phep`/`ma` và `phep_tinh`/`cac_ma`); chưa có luồng hỏi tự nhiên chạy liền mạch.
- Đức Anh: giao diện, nút tải, chấm độc lập 24 câu và dùng thử hai người. Chưa kiểm thử nút tải trên ứng dụng vì `app/` hiện chỉ có khung thư mục.

## Kiểm tra trước khi nộp bản cuối

1. Dùng CSV đã đối chiếu để xuất lại ba tình huống: đủ số, thiếu số, không mã nào phù hợp; tự mở từng báo cáo và kiểm dòng/cột/trang.
2. Xuất phiếu từ v1, lưu lại; nạp v2 rồi xuất phiếu mới. Mở lại phiếu cũ, đối chiếu bản dữ liệu và số không đổi. Hai phiếu MINH_HOA_v1/v2 hiện có cho ví dụ lãi 9/10 tỷ.
3. Đức Anh bấm tải hai câu khác nhau liên tiếp, kiểm không lấy nhầm nội dung câu trước.
4. Trên máy thứ hai, đóng ứng dụng, ngắt mạng, mở HTML và kiểm bản in. Việc này cần người thực hiện; kiểm thử tự động không thay thế quan sát đó.
5. Ghi kết quả thực vào `tiep_nhan_ket_qua.csv`, cập nhật báo cáo/slide. Không điền 20/24 như kết quả: đó chỉ là mục tiêu nhóm đề xuất.

## Tạo lại slide PDF

Slide PDF nằm trong bộ nộp, mở độc lập để trình chiếu. Nguồn dựng ở `tao_slide.py`; cần `reportlab` ngoài phụ thuộc chạy ứng dụng:

```powershell
python -m pip install reportlab
python ban_nop/tao_slide.py
```

Script dùng font Arial trên Windows; hệ khác truyền thư mục chứa `arial.ttf` và `arialbd.ttf` qua `--font-dir`. `slide_noi_dung.json` chứa nội dung và lời dẫn từng trang để sửa và dựng lại.
