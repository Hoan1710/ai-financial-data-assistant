# Mẫu bàn giao phần tính số | Bản 1

Hoan quản lý mẫu này. Hưởng gửi yêu cầu đã hiểu. Đức gửi hai bảng. Hoan trả một kết quả để Hưng làm phiếu và Đức Anh làm màn hình. Dữ liệu thử hiện là số minh họa của công ty A trong AGENTS.md. Nguồn mẫu trỏ tới bảng minh họa đó.

## Chạy ngay từ thư mục gốc dự án

```powershell
python -m pip install -r requirements.txt
python -m src.tinh_so.chay_thu
python -m unittest src.tinh_so.test_tinh_so -v
```

Lệnh chạy thử in năm phản hồi đầy đủ. Tiếng Việt trong JSON được viết bằng mã Unicode để đầu ra đọc được cả trên PowerShell dùng bảng chữ cũ. Khi đọc JSON bằng Python hoặc trình duyệt, chữ trở về tiếng Việt bình thường. Dùng Python từ 3.10.

## Hưởng gửi yêu cầu gì?

Ví dụ câu “Doanh thu thuần của A năm 2025 tăng bao nhiêu phần trăm so với 2024?”

```json
{
  "phep_tinh": "tang_truong",
  "cac_ma": ["A"],
  "chi_tieu": "doanh_thu_thuan",
  "nam_goc": 2024,
  "nam": 2025
}
```

| Phép tính | Trường cần gửi thêm ngoài cac_ma và nam | Cách xử lý |
|---|---|---|
| tra_cuu | chi_tieu | Lấy số của từng mã |
| so_sanh | chi_tieu | Cần ít nhất hai mã, xếp giảm dần và ghi hạng |
| xep_hang | chi_tieu, so_hang | Lấy vị trí đầu và giữ các mã bằng nhau tại vị trí cuối |
| tang_truong | chi_tieu, nam_goc | Trả số hai năm, chênh bằng tiền và phần trăm nếu gốc dương |
| lai_duong_tien_am | Không cần thêm | Lãi sau thuế > 0 đồng thời tiền kinh doanh < 0 |
| doanh_thu_tang_bien_giam | nam_goc | Doanh thu tăng, tỷ lệ lãi gộp trên doanh thu giảm |

Mã viết hoa, danh sách có ít nhất một mã và mỗi mã xuất hiện một lần. Năm là số nguyên. Năm gốc nhỏ hơn năm sau. Chỉ tiêu nhận một trong bốn tên sau.

- `doanh_thu_thuan`
- `loi_nhuan_gop`
- `loi_nhuan_sau_thue`
- `tien_thuan_hdkd`

Với câu “Còn năm 2024?”, Hưởng dùng lượt trước để điền lại yêu cầu đầy đủ trước khi gửi sang. Phần tính hiện nhận yêu cầu đã điền đủ. Hưởng và Đức Anh quản lý lượt hỏi trước và thao tác bắt đầu lại.

Nếu câu còn thiếu ý, Hưởng gửi mẫu dưới. Hoan chuyển nguyên câu hỏi làm rõ tới màn hình.

```json
{
  "can_hoi_lai": true,
  "cau_hoi_lam_ro": "Bạn muốn xem lợi nhuận gộp hay lợi nhuận sau thuế?"
}
```

Kết quả của mẫu này có `trang_thai = "hoi_lai"`, `thong_bao` là câu hỏi trên, `bang = []`. Bảng dữ liệu có thể chưa nạp ở bước hỏi lại.

## Đức gửi bảng thế nào?

Hàm nhận hai bảng Pandas và tên bản dữ liệu. Một lần gọi dùng một bản dữ liệu duy nhất, gồm số hợp nhất cả năm. Các cột số bắt buộc dưới đây là phần mà bộ tính đọc. Đức có thể giữ thêm giá trị và đơn vị gốc trong bảng lưu trữ để đối chiếu.

| Cột của so_lieu | Ví dụ | Ý nghĩa |
|---|---|---|
| ma | A | Mã công ty |
| nam | 2025 | Năm của số liệu |
| pham_vi | hop_nhat | Phạm vi hợp nhất |
| chi_tieu | doanh_thu_thuan | Một tên trong bốn chỉ tiêu trên |
| gia_tri_dong | 120000000000 | Số đã quy về đồng, giữ nguyên dấu |
| ma_nguon | MINH_HOA_A_2025_doanh_thu_thuan | Tìm sang bảng nguồn |

| Cột của nguon | Ví dụ | Ý nghĩa |
|---|---|---|
| ma_nguon | MINH_HOA_A_2025_doanh_thu_thuan | Mã nguồn duy nhất |
| tai_lieu | Bảng công ty A, số minh họa | Tên tài liệu |
| duong_dan | AGENTS.md | Đường dẫn tài liệu hoặc URL báo cáo thật |
| trang | 1 | Trang bắt đầu tính từ 1 |
| dong | doanh_thu_thuan | Tên dòng đủ để tìm lại số |
| cot | 2025 | Cột năm hoặc tiêu đề cột trên báo cáo |
| don_vi_goc | tỷ đồng | Đơn vị in trên báo cáo |

Ô thiếu số được bỏ khỏi bảng tính, ghi lý do trong bảng theo dõi của Đức. Bộ tính tìm đúng các ô còn thiếu cho câu hỏi đang xét. Dòng có số 0 vẫn phải giữ. Bảng rỗng cần giữ đủ tên cột. Dòng trùng mã–năm–phạm vi–chỉ tiêu, mã nguồn trùng, nguồn mất, số rỗng hoặc vô hạn đều bị báo lỗi trước khi tính.

Ví dụ đọc dữ liệu khi Đức đã giao hai tệp theo mẫu trong `data/v1/`.

```python
from src.tinh_so import nap_du_lieu, tra_loi, xu_ly_cau_hoi

so_lieu, nguon = nap_du_lieu("data/v1")
yeu_cau = {
    "phep_tinh": "tra_cuu",
    "cac_ma": ["MWG"],
    "chi_tieu": "doanh_thu_thuan",
    "nam": 2025,
}
ket_qua = tra_loi(yeu_cau, so_lieu, nguon, "v1")

# Hoặc chạy trọn luồng từ câu hỏi tiếng Việt (nối qua doc_cau_hoi):
ket_qua_day_du = xu_ly_cau_hoi("Doanh thu thuần MWG năm 2025?", so_lieu, nguon, "v1")
```

`nap_du_lieu()` tự động ánh xạ tên cột từ CSV của Đức (`ma_ck` → `ma`, `ten_tai_lieu` → `tai_lieu`, `trang_pdf` → `trang`, `ten_dong` → `dong`, `cot_nam` → `cot`) và lọc các dòng `trang_thai == "hop_le"`. Để chạy thử nhanh trên số minh họa, dùng `tao_du_lieu_mau()` trong `chay_thu.py`.

## Hưng và Đức Anh đọc kết quả ra sao?

Kết quả là một dict có thể lưu thành JSON. Tiền trong bảng trả về tính bằng đồng, tỷ lệ đã nhân 100. Ví dụ 20 là 20%. Hai bạn chỉ đổi tiền sang tỷ và làm tròn khi hiển thị.

| Trường | Cách dùng |
|---|---|
| trang_thai, thong_bao | Đọc trước khi hiện bảng hoặc hỏi tiếp |
| yeu_cau | Yêu cầu đầy đủ đã nhận, dùng làm tiêu đề và mô tả phạm vi |
| ban_du_lieu, thoi_diem_utc | Ghi trên phiếu, đổi giờ hiển thị sang giờ Việt Nam nếu cần |
| bang | Các dòng trả lời, có tên trường mô tả giá trị và đơn vị |
| cac_ma_da_kiem | Mã có đủ tất cả số cần dùng cho yêu cầu, kể cả mã không thỏa điều kiện lọc |
| do_phu | Số mã đủ số trên tổng mã đã chọn |
| thieu_du_lieu | Từng mã thiếu ô nào, năm nào |
| khong_du_dieu_kien | Mã có đủ số nhưng chưa thể tính tỷ lệ và lý do |
| so_lieu_da_dung | Các dòng tìm thấy khi lọc mã, năm và chỉ tiêu, gồm cả dòng có được của mã còn thiếu số |
| nguon | Nguồn của các dòng trên, nối bằng ma_nguon |
| buoc_tinh | Phép lọc Pandas với tham số và công thức đã áp dụng |
| don_vi | Tiền theo VND, tỷ lệ theo phần trăm, chênh hai tỷ lệ theo điểm phần trăm |

Muốn mở nguồn cho một dòng kết quả, lấy mã của dòng đó, lọc `so_lieu_da_dung` theo mã, năm và chỉ tiêu tạo ra kết quả, rồi tra `ma_nguon` trong `nguon`. Bảng xếp hạng có thể dùng nhiều mã để xét thứ tự. Phản hồi giữ các dòng đã xét để kiểm lại.

### Mẫu có số

Với yêu cầu tăng trưởng ở đầu tài liệu, `bang` có dòng sau.

```json
{
  "ma": "A",
  "nam": 2025,
  "nam_goc": 2024,
  "gia_tri_goc_dong": 100000000000,
  "gia_tri_sau_dong": 120000000000,
  "chenh_lech_dong": 20000000000,
  "tang_truong_pct": 20.0,
  "ghi_chu": ""
}
```

Trạng thái là `tra_loi`, độ phủ là `{"du": 1, "tong": 1}`. Có hai dòng đầu vào và nguồn cho hai năm. Chạy `chay_thu.py` để xem đầy đủ phản hồi.

Với điều kiện doanh thu tăng và tỷ lệ lãi gộp giảm, dòng trả về gồm doanh thu hai năm, `bien_goc_pct = 25`, `bien_sau_pct = 20`, `chenh_bien_diem_pct = -5`. Giữ dấu âm hoặc viết “giảm 5 điểm phần trăm”. Điều kiện lãi dương và tiền âm trả hai trường `loi_nhuan_sau_thue_dong`, `tien_thuan_hdkd_dong`.

### Mẫu thiếu số

Gửi tra cứu lợi nhuận sau thuế năm 2025 với `cac_ma = ["A", "B"]` trên bảng mẫu chỉ có A.

```json
{
  "trang_thai": "thieu_du_lieu",
  "do_phu": {"du": 1, "tong": 2},
  "cac_ma_da_kiem": ["A"],
  "thieu_du_lieu": [
    {"ma": "B", "cac_o": [{"nam": 2025, "chi_tieu": "loi_nhuan_sau_thue"}]}
  ]
}
```

Đây là các trường cần đọc trong phản hồi đầy đủ. Bảng vẫn có số của A. Hiện thông báo thiếu số cạnh bảng và trên phiếu. Với phép so sánh, khi còn dưới hai mã đủ số, các dòng hiện có chỉ là số tham khảo và thông báo thiếu số cần xuất hiện trước bảng.

### Các trạng thái còn lại

| Giá trị | Người dùng cần thấy |
|---|---|
| hoi_lai | Câu hỏi làm rõ, không lấy kết luận từ bảng rỗng |
| ngoai_pham_vi | Yêu cầu nằm ngoài phạm vi hỗ trợ (vd theo quý, đơn lẻ, chỉ tiêu ngoài danh mục) |
| yeu_cau_loi | Yêu cầu chưa đủ hoặc dùng phép ngoài danh mục, hiển thị lời giải thích |
| du_lieu_loi | Bản dữ liệu có lỗi, báo người phụ trách dữ liệu trước khi tính lại |
| khong_du_dieu_kien | Số đã có nhưng gốc không dương hoặc không thể chia doanh thu. Hiện số gốc và lý do |

Khi vừa thiếu số vừa có mã không thể tính tỷ lệ, trạng thái ưu tiên là `thieu_du_lieu`. Luôn đọc cả hai danh sách chi tiết. Bảng rỗng cùng `tra_loi` nghĩa là đã kiểm đủ nhưng không mã nào phù hợp. Bảng rỗng cùng trạng thái khác cần đọc lý do.

Kết quả hiện được trả độc lập cho mỗi lần gọi, có bản dữ liệu và thời điểm. Hưng lưu toàn bộ nội dung kết quả vào phiếu khi xuất để phiếu cũ giữ được số của lượt cũ. Hưởng nối giao diện, Đức Anh nối hiểu câu v2, Hưng nối xuất phiếu khi phần tương ứng sẵn sàng.

---

## Mở rộng Hợp đồng v2 (`xu_ly_cau_hoi_v2`, `sandbox_pandas`, Provenance Auto-Tracker)

Luồng `v2` giữ nguyên 100% các trường ở trên và bổ sung **5 trường tùy chọn** trong `ket_qua`:

| Trường mới (v2) | Kiểu | Ý nghĩa |
|---|---|---|
| `che_do_nlp` | `str` | Backend thực tế đã chạy: `"rule"`, `"direct_cot"`, `"llm_api"`, `"qlora_local"`, `"hybrid"`. |
| `cau_hoi_viet_lai` | `str` | Câu hỏi sau ConvFinQA Query Rewriter (giữ nguyên câu gốc nếu không viết lại). |
| `pandas_code` | `str \| null` | Mã nguồn `def solve(df):` đã chạy qua AST Sandbox (`null` ở `rule`/`direct_cot`/`hoi_lai`/`ngoai_pham_vi`). |
| `so_vong_sua` | `int` | Số vòng Self-Correction đã kích hoạt (`0`, `1` hoặc `2`). |
| `thoi_gian_ms` | `float` | Tổng thời gian xử lý end-to-end (mili-giây, làm tròn 2 chữ số). |

Ngoài ra, khi `nguon.csv` có cột `tep_pdf_cuc_bo` (vd. `MWG_2025_BCTC_HN_KT.pdf`), `nap_du_lieu()`, `tra_loi()` và `truy_vet_nguon()` giữ nguyên cột này trong từng phần tử của `ket_qua["nguon"]` để UI và Phiếu HTML hiển thị liên kết PDF cục bộ.

### Ví dụ gọi API v2

```python
from src.tinh_so import nap_du_lieu, xu_ly_cau_hoi_v2

so_lieu, nguon = nap_du_lieu("data/v1")
ket_qua_v2 = xu_ly_cau_hoi_v2(
    "Doanh thu thuần MWG năm 2025?",
    so_lieu,
    nguon,
    "v1",
    che_do="hybrid",
)
```
