# Hướng dẫn bàn giao phần phiếu của Hưng

Cập nhật 03/12/2026. Dự án đã có CSV thật của Đức, bộ nối câu hỏi của Hoan và giao diện của Đức Anh. Các tệp trong `phieu_mau/` là bộ minh họa cũ; bộ dữ liệu thật nằm riêng ở `phieu_that/`.

## 1. Chạy ứng dụng với dữ liệu thật

Mở CMD, chạy lần lượt:

```cmd
cd /d C:\Users\Acer\Downloads\NLP-BTL\ai-financial-data-assistant
python -m pip install -r requirements.txt
python -m app.man_hinh
```

Ứng dụng mặc định tại http://127.0.0.1:8000. Chọn bản `v1 · Dữ liệu BCTC thật`, chọn MWG, FRT, PNJ, DGW, rồi hỏi:

> Trong MWG, FRT, PNJ, DGW năm 2025, mã nào vẫn có LNST dương mà tiền kinh doanh lại âm?

Kết quả theo CSV v1: DGW có lãi sau thuế 554,8972 tỷ đồng, tiền kinh doanh -42,3885 tỷ đồng. Đã xét đủ 4/4 mã. Xem nguồn rồi bấm Xuất phiếu. Tiếp tục hỏi “Còn năm 2024 thì sao?” để kiểm giữ mã và điều kiện. Ctrl+C tại cửa sổ CMD để dừng máy chủ.

## 2. Xuất phiếu thật không cần mở ứng dụng

```cmd
python -m src.phieu.xuat_du_lieu_that
explorer ban_nop\phieu_that
```

Mở tệp `index_*.html` theo đường dẫn được in sau khi chạy. Danh mục dẫn đến năm phiếu: so sánh doanh thu MWG/FRT 2025, lãi dương/tiền âm 2025, doanh thu tăng/biên giảm 2023–2024, không có mã thỏa điều kiện 2023, hỏi tiếp sang 2024. Mỗi lần xuất tạo một bộ có tên riêng, không ghi đè phiếu hay danh mục cũ.

Xuất một câu riêng:

```cmd
python -m src.phieu.xuat_du_lieu_that --cau-hoi "Doanh thu thuần MWG năm 2025?"
```

`--ma MWG FRT` đặt danh sách đang chọn khi câu không nêu mã. `--du-lieu data/v1` chọn thư mục dữ liệu; `--thu-muc ban_nop/phieu_that` chọn nơi xuất. Tên bản trong CSV phải trùng tên thư mục. CSV được đọc qua bộ chuẩn hóa của Hoan, không chỉnh trực tiếp.

## 3. Phân biệt dữ liệu thật và tình huống giả lập

`data/v1` hiện có 48 ô hợp lệ và 48 dòng nguồn, bao phủ bốn mã × ba năm × bốn chỉ tiêu. CSV chưa có ô thiếu, vì vậy ví dụ thiếu số và thay phiên bản vẫn dùng bộ minh họa riêng:

```cmd
python -m src.phieu.chay_thu
```

Không dùng các phiếu công ty A để trình bày như dữ liệu doanh nghiệp. Không tự bỏ số thật hoặc đổi tên bản thành v2 để giả làm dữ liệu mới. Kiểm giữ phiếu cũ khi cập nhật dữ liệu được thực hiện bằng dữ liệu giả lập và kiểm thử snapshot.

## 4. Hợp đồng tích hợp với Đức Anh

```python
from src.phieu import tao_nhan_xet, tao_phieu_html, tao_ten_tep, xuat_phieu

nhan_xet = tao_nhan_xet(ket_qua)
html = tao_phieu_html(ket_qua, cau_hoi="Câu hỏi gốc")
ten_tep = tao_ten_tep(ket_qua)
path = xuat_phieu(ket_qua, "ban_nop/phieu_da_xuat", "Câu hỏi gốc")
```

`tao_phieu_html` tương đương `tao_html`, là tên `app/phieu_adapter.py` đang dò tìm. Không cần sửa giao diện để gọi phiếu của Hưng. Nút tải trả UTF-8 với MIME `text/html; charset=utf-8`. Phần phiếu đã hỗ trợ tên trường mới `tien_thuan_hdkd`/`tien_thuan_hdkd_dong`, vẫn đọc được snapshot cũ `tien_kinh_doanh_dong`, và các điều kiện lọc đơn lẻ.

Phiếu giữ số đồng, JSON kết quả, vị trí nguồn, bản dữ liệu, thời điểm tính và thời điểm xuất UTC+07:00. Chỉ đổi đơn vị/làm tròn khi hiển thị, không tính lại tỷ lệ. Trang nguồn là thứ tự trang PDF từ 1; có thể khác số trang in trên giấy. Liên kết HTTP(S) kèm `#page=`. Đường dẫn tương đối được in bằng chữ để không dẫn sai khi chuyển máy.

## 5. Kiểm thử và thử trực tiếp

```cmd
python -m unittest src.phieu.test_phieu src.phieu.test_phieu_that src.tinh_so.test_tinh_so src.tinh_so.test_ket_noi src.hieu_cau.test_doc_cau_hoi -v
```

Ngày 03/12/2026: 40 kiểm thử thành công, gồm kiểm thử HTTP localhost tải lại đúng lượt cũ sau khi hỏi câu tiếp theo. Đây là kiểm thử kỹ thuật, chưa phải chấm độc lập 24 câu hoặc thử với hai người dùng.

Cần người thực hiện trên máy thứ hai: tải hai phiếu khác nhau, đóng ứng dụng, ngắt mạng, mở lại, kiểm tiếng Việt/âm/đơn vị/nguồn; Ctrl+P chọn A4 ngang. Bảng và vị trí nguồn đọc được ngoại tuyến; link tới báo cáo trực tuyến cần mạng. Chấm 24 câu và dùng thử hai người vẫn do Đức Anh phụ trách. Ghi bằng chứng thật vào `tiep_nhan_ket_qua.csv` rồi cập nhật báo cáo/slide.

## 6. Dựng lại slide

Nguồn nội dung ở `slide_noi_dung.json`, lời dẫn theo `kich_ban_trinh_bay.md`.

```cmd
python -m pip install reportlab
python ban_nop/tao_slide.py
```

Script dùng Arial trên Windows. Hệ khác truyền `--font-dir` chứa `arial.ttf`, `arialbd.ttf`. Bộ phiếu thật đã lưu có danh mục kèm kết quả và SHA-256 của hai CSV để xác định đúng đầu vào khi kiểm lại.
