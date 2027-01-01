# Nhật ký Kiểm định & Phiên bản Dữ liệu `data/v3/`

## 1. Tổng quan
- **Phạm vi:** 12 doanh nghiệp niêm yết HOSE (`BMP, DGW, FPT, FRT, GMD, MSN, MWG, PET, PNJ, REE, VHM, VNM`) × 3 năm (`2023–2025`) × 19 chỉ tiêu TT200/202 = **684 ô số liệu hợp nhất đã kiểm định**.
- **Tập Unseen Test (khóa tuyệt đối khỏi SFT train/val):** `VNM`, `REE` (114 ô).
- **Trạng thái kiểm định 5 tầng TT200 (`audit_flags.csv`):**
  - `expected_cells`: **684**
  - `populated_cells`: **684** (`missing_cells_count = 0`)
  - `hop_le_cells`: **684**
  - `hard_fails_count`: **0**
  - `restatement_flags_count`: **0**
  - `soft_warnings_count`: **14** (toàn bộ là biến động kinh doanh thật hoặc chênh lệch biến động HTK/LCTT hợp lý)
- **Đối chiếu chéo bản chuẩn vàng `data/v2/so_lieu.csv` (96 ô lõi MWG/FRT/PNJ/DGW):**
  - **96 / 96 khớp tuyệt đối từng đồng** (`v2_gold_mismatches_count = 0`).

## 2. Mã kiểm tra SHA-256

| Tệp | Kích thước (bytes) | SHA-256 |
|---|---:|---|
| `data/v3/so_lieu.csv` | 70,651 | `9c914dc0a6d287482bdbc731903f23651d993271dc3f29c0645059b4a1144fb5` |
| `data/v3/nguon.csv` | 187,894 | `ecbb11a44b69a9fa6e1cc5d8e162dd385261bf2c92125c0ba17c1fac6b461c1a` |
| `data/v3/danh_muc.csv` | 6,133 | `68e9351c00db48814cea86e31572bf56baac72fdb726cd1c29f8a868694d161d` |
| `data/v3/audit_flags.csv` | 4,094 | `23347fd1b48222edbf39aa4c8d4619073659c13b61a0cdecdf50cf4fb1d1c0e2` |

## 3. Ghi chú Truy vết Nguồn & Kiểm định Trực quan PNG

1. **Tệp `FPT_2024_BCTC_HN_KT.pdf` là BCTC RIÊNG (`B01-DN`, 47 trang):**
   - Đã loại khỏi vòng trích xuất trực tiếp để tránh nhiễm số liệu công ty mẹ vào bộ hợp nhất.
   - Toàn bộ 19 chỉ tiêu hợp nhất năm **2024** của **`FPT`** được suy xuất tất định từ cột so sánh năm trước (`2024`) trong BCTC hợp nhất kiểm toán **`FPT_2025_BCTC_HN_KT.pdf`**.
   - Kết quả kiểm định nội bộ 19/19 chỉ tiêu: **0 hard fail**, đối chiếu liên năm `FPT_2023 ↔ FPT_2024 ↔ FPT_2025` khớp hoàn toàn.

2. **Đơn vị gốc khác nhau (đã quy đổi chuẩn về `dong`):**
   - `MSN` và `VHM` công bố theo **`Triệu VND` (`trieu_dong`)**; 10 mã còn lại công bố theo **`VND` (`dong`)**.
   - Cả `so_lieu.csv` và `nguon.csv` thống nhất quy đổi chuẩn `dong` (`don_vi_goc = dong`).

3. **Các trường hợp đặc thù phát hiện tự động bởi bộ luật TT200 & đã xác minh trên PNG gốc:**
   - **`MWG_2025` (`MWG_2025_p08.png`):** Không có mục Nợ dài hạn (Mã `300 == 310 == 50.769.502.237.457`). Đã ghi nhận `vay_dai_han` (Mã `338`) = `0` đồng (nhất quán với `MWG_2024`).
   - **`PNJ_2023` (`PNJ_2023_p07.png`):** KPMG in nhãn `"Tiền"` cho Mã `110` (do không có tương đương tiền, `110 == 111`) và tiêu đề cột đầu kỳ là `"1/1/2023"`. Cả hai đã được xử lý tổng quát trong luật kiểm định.
   - **Lỗi in ấn thật trong BCTC kiểm toán gốc #1 — `DGW_2024` (`DGW_2024_p07.png`):** Dưới mục `A. TÀI SẢN NGẮN HẠN`, dòng Mã `120` in nhầm tên `"II. Đầu tư tài chính dài hạn"` (giá trị `2.255.000.000` VND vẫn khớp đẳng thức `100 = 110+120+130+140+150`). Đã chú thích giữ nguyên cả tên gốc in nhầm trong `ten_dong`.
   - **Lỗi in ấn thật trong BCTC kiểm toán gốc #2 — `GMD_2023` (`GMD_2023_p12.png`):** Dòng Mã `60` in nhầm tên `"Lưu chuyển tiền thuần trong năm"` (chép nhầm từ Mã `50`; thuyết minh `V.1`, giá trị `1.364.349.572.162` VND khớp tiền đầu năm). Đã chú thích giữ nguyên cả tên gốc in nhầm trong `ten_dong`.
   - **KPMG trùng Mã `02` trên LCTT — `MSN` (`MSN_2024_p13.png`, `MSN_2023`):** KPMG in 2 dòng cùng Mã `02` (*Khấu hao và phân bổ* + *Lợi thế thương mại âm phát sinh từ hợp nhất kinh doanh*). Đã tách đúng `khau_hao_tscd` thuần (`4.123.663` / `4.132.955` / `3.428.706` triệu VND) và chuyển khoản lợi thế thương mại âm (`-117.107` triệu VND năm 2023) sang Mã `07` để bảo toàn đẳng thức `LCTT 08 = tổng 01→07`. Loại bỏ dòng EPS không thuộc lõi `kqkd 70` của `MSN_2025`.
   - **KPMG trùng Mã `02`, `05` và thêm dòng `62` trên LCTT — `VNM` (`VNM_*_p12.png`, `VNM_*_p14.png`):** Đã tách riêng `khau_hao_tscd` thuần (Mã `02`: `2.054.586.864.472` / `2.095.159.644.941` / `2.116.245.292.358` VND), chuyển *Phân bổ lợi thế thương mại* sang Mã `07`, gộp các dòng cùng Mã `05` và gộp dòng `62` (*Chênh lệch quy đổi tiền tệ*) vào Mã `61` để bảo toàn chính xác từng đồng cả 2 đẳng thức `LCTT 08` và `LCTT 70`.

4. **Tổng chi phí API VLM trích xuất (`kora/gemini-4-helium-req`, chỉ dùng cho OCR/BCTC PDF):**
   - Pilot `MWG` (3 PDF): `14` requests, `116,212` tokens.
   - Batch 1 `FRT, PNJ, DGW` (9 PDF): `51` requests, `498,777` tokens.
   - Batch 2 `BMP, FPT, GMD, MSN` (11 PDF): `65` requests, `702,022` tokens.
   - Batch 3 `PET, VHM, VNM, REE` (12 PDF): `42` requests, `427,790` tokens.
   - Pass tổng hợp `data/v3/` cuối cùng: `0` requests, `0` tokens (100% cache).
   - **Tổng cộng 35 PDF:** **172 requests**, **1,744,801 tokens** (cùng `FPT_2024` suy xuất miễn phí từ `FPT_2025`).
