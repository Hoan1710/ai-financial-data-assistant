# Đỗ Duy Hưng · 24022346 | Data QA (`data/`), Phiếu HTML v2 & Grounded NLG Verifier, Biểu đồ, Error Taxonomy, Báo cáo & Slide

> **Liên kết tài liệu:** [AGENTS.md](../AGENTS.md) · [README.md](../README.md) · [Kế hoạch tổng thể 7 ngày](ke_hoach_cong_viec_7_ngay_chi_tiet.md)

---

## 1. Hồ sơ vai trò & Phạm vi sở hữu tệp

| Hạng mục | Chi tiết |
|---|---|
| **Thành viên / MSSV** | Đỗ Duy Hưng · `24022346` |
| **Vai trò chính (v2)** | Data QA & Release Manager (`data/`), Phiếu HTML v2 & **Grounded NLG Verifier** (`src/phieu/`), Trực quan hóa 4 biểu đồ 300 DPI (`scripts/ve_bieu_do.py`), Chủ trì **Manual Error Taxonomy**, Hoàn thiện `README.md`, Báo cáo 8 chương, Slide & Kịch bản 9–10 phút (`ban_nop/`) |
| **Nhánh Git** | `hung/dataqa-phieu-report` |
| **Thư mục / Tệp sở hữu độc quyền (được sửa)** | `src/phieu/`, `data/danh_muc.csv`, `data/v1/`, `data/v2/so_lieu.csv`, `data/v2/nguon.csv`, `data/lich_su_cap_nhat.md`, `data/sft_audit_log.csv`, `scripts/ve_bieu_do.py`, `ban_nop/`, `README.md`, `docs/do-duy-hung.md` |
| **Chỉ đọc (Read-only) từ đồng đội** | `data/v2/*_draft.csv` & 12 ảnh PNG CĐKT (Đức), `data/sft_sample_50.jsonl` (Đức), `danh_gia/*.csv` & JSONL logs (Hưởng / Hoan) |
| **Ước tính khối lượng** | **~21 giờ** phân bổ trong 7 ngày (mốc đồng bộ **22:00** hằng ngày) |

> **Kế thừa từ `v1 → v2`:**
> - **Mốc `v1` đã hoàn thành (03/12/2026):** `src/phieu/` đã hoàn chỉnh (`loi_nhan_xet.py`, `mau_phieu.html`, `xuat_phieu.py`, `xuat_du_lieu_that.py`, API `tao_phieu_html`), xuất 5 phiếu thật trên `data/v1` (48 ô) trong `ban_nop/phieu_that/`, pass trọn 40 kiểm thử tích hợp.
> - **Mở rộng ở `v2`:** Hưng tiếp quản quyền kiểm định & xuất bản dữ liệu chính thức `data/` (đối chiếu tay 100% 48 ô mới từ bản nháp VLM của Đức để khóa `data/v2/` 96 ô + audit 50 mẫu SFT), nâng cấp `src/phieu/` lên **Phiếu HTML v2 + Grounded NLG Verifier (0% NLG Hallucination)**, và tổng hợp trọn bộ bằng chứng thực nghiệm (`scripts/ve_bieu_do.py`, `error_taxonomy.csv`, `README.md`, `bao_cao.md`, `slide.pdf`).

---

## 2. Mục tiêu kỹ thuật & Tiêu chuẩn Kiểm chứng

Hưng chịu trách nhiệm trả lời hai câu hỏi bảo chứng độ tin cậy đầu vào và đầu ra:
1. **“96 ô số liệu `data/v2/` và tập huấn luyện SFT có được con người kiểm định độc lập (Human-in-the-Loop) 100% thỏa bất biến kế toán hay không?”**
2. **“Phiếu HTML tải về dùng offline có minh bạch mã Pandas, khớp 100% đơn vị với giao diện và đảm bảo 0% ảo giác con số trong lời nhận xét không?”**

### Cấu trúc tệp thuộc sở hữu của Hưng
```text
├── README.md                        # Tài liệu kỹ thuật đầy đủ tại gốc repo (cập nhật số đo thật Ngày 6)
├── data/
│   ├── danh_muc.csv                 # (Cập nhật Ngày 1) 4 mã + 8 chỉ tiêu (4 v1 + 4 CĐKT v2), don_vi_chuan = dong
│   ├── lich_su_cap_nhat.md          # (Mới - Ngày 1, cập nhật Ngày 2) Nhật ký phiên bản & SHA-256 cho v1, v2, MINH_HOA_v2
│   ├── sft_audit_log.csv            # (Mới - Ngày 3) Kết quả Human Audit 50 mẫu SFT + % Clean Rate
│   ├── BCTC_raw_pdf/                # (Đổi tên sạch Ngày 1) 12 tệp chuẩn {MA}_{NAM}_BCTC_HN_KT.pdf
│   ├── v1/                          # (Vá tên cột & đơn vị Ngày 1, giữ nguyên 48 giá trị)
│   └── v2/
│       ├── so_lieu.csv              # (Chốt Ngày 2) 96 ô hợp lệ (100% TTS == Nợ + VCSH)
│       └── nguon.csv                # (Chốt Ngày 2) 96 dòng nguồn kèm cột tep_pdf_cuc_bo
├── scripts/
│   └── ve_bieu_do.py                # (Mới - Ngày 4–5) Sinh 4 biểu đồ matplotlib 300 DPI từ danh_gia/*.csv
├── src/phieu/
│   ├── loi_nhan_xet.py              # (Vá Ngày 1 + Nâng cấp Ngày 3) Tôn trọng don_vi_hien_thi, 2 chữ số + verify_commentary_numbers()
│   ├── mau_phieu.html               # (Nâng cấp Ngày 3) Bổ sung Chế độ NLP, Rewritten Query, <details> Mã Pandas (escape XSS)
│   ├── xuat_phieu.py                # (Vá Ngày 1 + Nâng cấp Ngày 3) Nhãn cột v2 + định dạng hậu tố động
│   ├── test_phieu.py / test_phieu_that.py # (Giữ pass 100%)
│   └── test_phieu_v2.py             # (Mới - Ngày 3) Test đơn vị, bảng động ROE/ROA, XSS, verify_commentary_numbers()
└── ban_nop/
    ├── hinh/                        # (Ngày 5) 4 biểu đồ 300 DPI + biểu đồ Train/Val Loss từ Đức
    ├── phieu_mau/                   # (Dọn 5 tệp trùng Ngày 1)
    ├── phieu_that/                  # (Ngày 5) Bộ phiếu thật mới chạy trên data/v2
    ├── error_taxonomy.csv           # (Ngày 6) Phân loại tay 30–50 lỗi theo 6 nhóm
    ├── huong_dan.md                 # (Xóa đường dẫn cá nhân Ngày 1, cập nhật v2)
    ├── bao_cao.md                   # (Ngày 4–6) Báo cáo khoa học 8 chương
    ├── slide_noi_dung.json / tao_slide.py / slide.pdf
    └── kich_ban_trinh_bay.md        # (Ngày 6) Kịch bản 9–10 phút cho 5 thành viên
```

---

## 3. Kế hoạch chi tiết theo 3 phân hệ kỹ thuật

### 3.1. Phân hệ 1 — Chuẩn hóa `data/`, Đối chiếu tay `data/v2/` & Human Audit tập SFT (Ngày 1–3 · ~5 giờ)

#### A. Chuẩn hóa `data/v1/` & `data/danh_muc.csv` (Ngày 1)
1. **Đổi tên sạch 12 tệp PDF trong `data/BCTC_raw_pdf/`** theo chuẩn duy nhất **`{MA}_{NAM}_BCTC_HN_KT.pdf`**:
   - Ví dụ: `MWG_2023_BCTC_HN_KT.pdf`, `MWG_2024_BCTC_HN_KT.pdf`, `MWG_2025_BCTC_HN_KT.pdf`, `FRT_2023_BCTC_HN_KT.pdf`, ..., `DGW_2025_BCTC_HN_KT.pdf`.
   - Xóa hoàn toàn lỗi đuôi `.pdf.pdf` và các tên tệp DGW tiếng Việt không khớp URL.
2. **Bổ sung cột `tep_pdf_cuc_bo` vào `data/v1/nguon.csv`** (khớp chính xác 12 tên tệp trên) và **thống nhất đơn vị `dong`** ở cả `data/danh_muc.csv` (hiện đang ghi `VND` → đổi sang `dong` cho nhất quán), `data/v1/so_lieu.csv`, `data/v1/nguon.csv`.
3. **Cập nhật `data/danh_muc.csv` thêm 4 chỉ tiêu CĐKT mới:**
   | `ma_chuan` | `ten_hien_thi` | `ten_goi_khac` | `don_vi_chuan` | `ghi_chu` |
   |---|---|---|---|---|
   | `tong_tai_san` | Tổng tài sản | Tổng cộng tài sản; Tổng tài sản; TTS; Total Assets | `dong` | CĐKT hợp nhất - Mã số 270 |
   | `no_phai_tra` | Nợ phải trả | Tổng nợ; Nợ phải trả; Total Liabilities | `dong` | CĐKT hợp nhất - Mã số 300 |
   | `von_chu_so_huu` | Vốn chủ sở hữu | VCSH; Vốn chủ; Equity; Total Equity | `dong` | CĐKT hợp nhất - Mã số 400 |
   | `hang_ton_kho` | Hàng tồn kho | Tồn kho; Hàng tồn kho thuần; Inventory | `dong` | CĐKT hợp nhất - Mã số 140 |
4. **Tạo `data/lich_su_cap_nhat.md`:** Ghi nhật ký thay đổi và mã băm **SHA-256** của `data/v1/so_lieu.csv`, `data/v1/nguon.csv`, bản thử `MINH_HOA_v2`, và cập nhật thêm SHA-256 của `data/v2/` ngay sau khi chốt ở Ngày 2.

#### B. Đối chiếu kiểm tay 100% 48 ô mới chốt `data/v2/` (Ngày 2 — Critical Path)
- Nhận `data/v2/so_lieu_draft.csv`, `data/v2/nguon_draft.csv` và 12 ảnh PNG trang CĐKT từ **Đức**.
- Đối chiếu trực quan bằng mắt **100% cả 48 ô mới** (4 mã × 3 năm × 4 chỉ tiêu CĐKT) trên từng trang ảnh PNG:
  - Kiểm tra từng chữ số, đơn vị gốc, số trang PDF (tính từ 1), tên dòng, cột năm (`Số cuối năm` / `31/12/202x`), và dấu âm (nếu có).
  - Xác nhận bằng script kiểm tra tự động: **12/12 cặp `(ma_ck, nam)` thỏa tuyệt đối đẳng thức kế toán `tong_tai_san == no_phai_tra + von_chu_so_huu`** (lệch `0` đồng) và `tong_tai_san > 0`, `hang_ton_kho >= 0`.
- Xuất bản chính thức **`data/v2/so_lieu.csv` (96 ô)** và **`data/v2/nguon.csv` (96 dòng kèm `tep_pdf_cuc_bo`)** trước **22:00 Ngày 2** để Đức chấm VLM Ablation + tạo tập SFT, Hoan chạy Sandbox, và Hưởng làm Golden Test 100!

#### C. Human Audit 50 mẫu Train SFT (Ngày 3)
- Nhận `data/sft_sample_50.jsonl` từ **Đức**.
- Đọc kiểm tra từng mẫu trên **3 tiêu chí nhị phân (`1`/`0`)**:
  1. `tieng_viet_tu_nhien`: Câu hỏi tiếng Việt tự nhiên, hợp lý về mặt nghiệp vụ tài chính.
  2. `pandas_code_dung_y`: Logic `def solve(df):` và hậu tố cột khớp đúng ý định câu hỏi (không sai công thức, không thiếu bảo vệ chia 0).
  3. `nhan_abstention_hop_ly`: Trạng thái `san_sang` / `can_hoi_lai` / `ngoai_pham_vi` chính xác.
- Lưu toàn bộ kết quả đánh giá + ghi chú từng lỗi vào **`data/sft_audit_log.csv`**, tính **`% Clean Rate`** (tỷ lệ mẫu đạt cả 3 tiêu chí) và gửi phản hồi ngay cho Đức nếu phát hiện lỗi hệ thống trong prompt sinh dữ liệu.

---

### 3.2. Phân hệ 2 — Vá lỗi & Nâng cấp Phiếu HTML v2 + Grounded NLG Verifier (`src/phieu/`, Ngày 1 & Ngày 3 · ~5,5 giờ)

#### A. Vá lỗi đồng nhất & Dọn rác bài nộp (Ngày 1)
1. **Đồng bộ đơn vị & làm tròn trong `src/phieu/loi_nhan_xet.py` và `src/phieu/xuat_phieu.py`:**
   - Hiện tại `loi_nhan_xet.py` đang cố định hàm `tien_ty()` và làm tròn tối đa **4 chữ số thập phân** (`:,.4f`), bỏ qua `don_vi_hien_thi` (`dong`, `trieu_dong`, `ty_dong`).
   - Sửa lại để tôn trọng đầy đủ `don_vi_hien_thi` (lấy từ `ket_qua["yeu_cau"].get("don_vi_hien_thi")` hoặc `ket_qua.get("don_vi_hien_thi")`, mặc định `ty_dong`) và làm tròn **chính xác 2 chữ số thập phân** (`dong` là số nguyên), đồng bộ 100% với UI của Hưởng và [cach_cham.md](../danh_gia/cach_cham.md).
   - **Bắt buộc giữ nguyên** giá trị đồng nguyên bản trong bảng *Số gốc* và khối JSON snapshot nhúng trong HTML.
2. **Dọn sạch đường dẫn cá nhân & phiếu trùng:**
   - Xóa đường dẫn tuyệt đối của máy cá nhân tại `ban_nop/huong_dan.md` (dòng 10), thay bằng hướng dẫn chạy tương đối từ thư mục gốc repo.
   - Xóa **5 tệp phiếu minh họa lưu trùng** trong `ban_nop/phieu_mau/` (hiện đang có 2 bản timestamp `105324...` và `153416...` trùng nội dung → giữ lại đúng 1 bộ 5 phiếu minh họa chuẩn và cập nhật `danh_muc.json`).

#### B. Nâng cấp Phiếu HTML v2 & Cài Grounded NLG Verifier (Ngày 3)
1. **Bổ sung từ điển nhãn tiếng Việt & Định dạng bảng động theo hậu tố Mục 2.3:**
   - Mở rộng `TEN_CHI_TIEU` và `NHAN` cho các cột `v2`: `tong_tai_san_dong`, `no_phai_tra_dong`, `von_chu_so_huu_dong`, `hang_ton_kho_dong`, `roe_pct`, `roa_pct`, `bien_lnst_pct`, `no_tren_vcsh_lan`, `cfo_tren_lnst_lan`, `ton_kho_tren_tts_pct`.
   - Với mọi cột tự do sinh bởi `def solve(df):` chưa có trong từ điển cứng `NHAN`: tự động định dạng theo hậu tố (`*_dong` → quy đổi đơn vị, `*_pct` → `%`, `*_diem_pct` → `đpt`, `*_lan` → `lần`), làm tròn 2 chữ số thập phân và giữ dấu âm `−`.
2. **Nâng cấp `src/phieu/mau_phieu.html` (Chống XSS tuyệt đối):**
   - Hiển thị rõ các siêu dữ liệu mới của `v2` (nếu có):
     - **Chế độ NLP** (`che_do_nlp`), số vòng tự sửa (`so_vong_sua`), độ trễ (`thoi_gian_ms`).
     - **Câu hỏi sau giải tham chiếu** (`cau_hoi_viet_lai`) khi khác `cau_hoi_goc`.
     - **Khối thu gọn `<details>` chứa Mã Pandas đã thực thi (`pandas_code`)**: toàn bộ chuỗi code bắt buộc đi qua `_e()` (`html.escape(..., quote=True)`) để chống XSS tuyệt đối ngay cả khi mã chứa `<script>` hoặc ký tự `<`, `>`, `&`, `"`.
   - Giữ tính năng **100% self-contained offline** (không tải CSS/JS/font ngoài mạng, in A4 ngang đẹp).
3. **Cài `verify_commentary_numbers(cac_cau: list[str], ket_qua: dict) -> dict` trong `src/phieu/loi_nhan_xet.py`:**
   - **Mục đích:** Bảo đảm **0% NLG Hallucination** cho mọi lời nhận xét hiển thị trên màn hình và trên phiếu HTML.
   - **Thuật toán kiểm chứng số học:**
     - Xây tập hợp số hợp lệ `hop_le` từ:
       - Mọi giá trị số trong `ket_qua["bang"]` (gồm cả giá trị gốc theo đồng, giá trị quy đổi sang `ty_dong`/`trieu_dong`, trị tuyệt đối cho các câu viết *"giảm X điểm phần trăm"*, hạng `hang`).
       - Các năm `nam`, `nam_goc` trong `yeu_cau` và `bang`.
       - Số đếm trong `ket_qua["do_phu"]` (`du`, `tong`) và số lượng mã thiếu / số vòng sửa.
     - Dùng regex trích toàn bộ token số kiểu Việt Nam trong `cac_cau` (ví dụ `−42,39`, `155.928,15`, `20,00`, `1,45`), phân biệt rõ dấu `.` phân tách hàng nghìn với dấu `,` thập phân, đổi sang `Decimal`/`float`.
     - Kiểm tra từng số trích xuất xem có khớp ít nhất 1 giá trị trong `hop_le` với sai số làm tròn `<= 0,01` (hoặc tương đối `<= 1e-4` cho số rất lớn) hay không.
     - Trả về `{"hop_le": bool, "so_khong_khop": list[str], "tong_so_da_kiem": int}`; nếu phát hiện số lạ không có căn cứ trong bảng → ghi cảnh báo rõ ràng / thay thế bằng câu an toàn từ bảng để chặn hoàn toàn NLG Hallucination!
4. **Viết `src/phieu/test_phieu_v2.py`:**
   - Kiểm thử đơn vị `dong` / `trieu_dong` / `ty_dong` và làm tròn đúng 2 chữ số thập phân.
   - Kiểm thử bảng động `v2` (`ROE`, `ROA`, `Nợ/VCSH`, `tồn kho/TTS`) và cột tự do có hậu tố `_pct`, `_lan`, `_diem_pct`, `_dong`.
   - Kiểm thử chống XSS với `pandas_code` chứa `<script>alert(1)</script>` và `cau_hoi_viet_lai` chứa thẻ HTML.
   - Kiểm thử `verify_commentary_numbers()` với cả ca hợp lệ (pass) và ca cố tình chèn số bịa `999,99` (bị phát hiện và chặn).

---

### 3.3. Phân hệ 3 — 4 Biểu đồ 300 DPI, Manual Error Taxonomy, Báo cáo 8 Chương, Slide & `README.md` (Ngày 4–7 · ~10,5 giờ)

#### A. `scripts/ve_bieu_do.py` (Ngày 4 dựng khung, Ngày 5 chạy trên số đo thật)
Đọc trực tiếp các file CSV từ `danh_gia/` (tuyệt đối không hardcode số liệu trong code vẽ!) và xuất **4 biểu đồ `matplotlib` độ phân giải 300 DPI** (hỗ trợ font tiếng Việt sạch đẹp như `DejaVu Sans` / `Arial`) vào `ban_nop/hinh/`:
1. `ban_nop/hinh/hinh1_ablation_pa_ea.png`: **Grouped Bar Chart** so sánh **PA (%)**, **EA (%)** và **Hallucination Rate (%)** qua các chế độ `M0 (Rule)`, `M1 (Direct CoT)`, `M3 (LLM API)`, `M4 (QLoRA 3B)`, `Hybrid`.
2. `ban_nop/hinh/hinh2_multiturn_curve.png`: **Line Chart** độ chính xác EA theo chiều sâu hội thoại **Lượt 1 → Lượt 2 → Lượt 3 → Lượt 4+** trên **ConvFinQA `dev`** và **VN-BCTC** (*Có Query Rewriter* vs *Không có Rewriter*).
3. `ban_nop/hinh/hinh3_robustness.png`: **Grouped Bar Chart** đánh giá **Linguistic Robustness** tiếng Việt (*Tiếng Việt chuẩn* vs *Không dấu* vs *Code-switching Anh–Việt*) giữa `M0`, `M3`, `M4`, `Hybrid`.
4. `ban_nop/hinh/hinh4_latency_tradeoff.png`: **Scatter Plot** đánh đổi **Execution Accuracy (%) vs. Latency p50/p95 (ms)** (trục X log scale nếu cần) giữa `M0`, `M3`, `M4`, `Hybrid`, thể hiện đường biên Pareto của `Hybrid`.

#### B. Chủ trì Manual Error Taxonomy (Ngày 6 — họp 1 giờ toàn đội)
- Đọc toàn bộ các dòng dự đoán sai từ log JSONL của `scripts/run_eval.py` (Hoan cung cấp Ngày 5).
- Chủ trì buổi họp 1 giờ cùng Đức, Đức Anh, Hoan, Hưởng để phân loại thủ công **30–50 lỗi đại diện** vào **`ban_nop/error_taxonomy.csv`** (`ma_loi`, `suite`, `che_do`, `cau_hoi`, `nhom_loi`, `nguyen_nhan_goc`, `cach_khac_phuc`, `nguoi_phu_trach`) theo đúng **6 nhóm chuẩn**:
  1. Thuật ngữ tài chính Việt (vd. nhầm LNST công ty mẹ / hợp nhất, viết tắt hiếm)
  2. Giải tham chiếu đa lượt (ConvFinQA coreference / ellipsis)
  3. Cú pháp / Logic Pandas (vd. pivot, thiếu guard chia 0, sai công thức)
  4. Đơn vị / Dấu âm (vd. tỷ vs triệu, dấu ngoặc đơn)
  5. Lỗi Abstention (False Positive từ chối nhầm / False Negative không từ chối câu ngoài phạm vi)
  6. Khác (timeout, JSON cắt cụt, lỗi mạng)
- Trích **4 case study lỗi tiêu biểu** (kèm input, output sai, phân tích gốc rễ) đưa vào Chương 7 báo cáo và Slide.

#### C. Hoàn thiện `README.md`, Báo cáo 8 chương, Slide PDF & Kịch bản 9–10 phút (Ngày 6–7)
1. **`README.md`:** Cập nhật toàn bộ bảng số liệu thật sau Ngày 5–6, chèn sơ đồ kiến trúc, link 4 biểu đồ, hướng dẫn cài đặt & chạy app + Ollama QLoRA offline, lệnh chạy unit test và lệnh tái lập `scripts/run_eval.py`.
2. **`ban_nop/bao_cao.md` (Cấu trúc chuẩn bài báo học thuật 8 chương):**
   - *Chương 1:* Đặt vấn đề & Bài toán thực tiễn
   - *Chương 2:* Cơ sở khoa học từ 4 công trình nền tảng (FinQA, ConvFinQA, DataBench/SemEval-2025, ViNumQA/VLSP 2025)
   - *Chương 3:* Dữ liệu `v2` (96 ô), 12/12 PDF scan (VLM Ablation), Rejection Sampling & Human Audit 50 mẫu SFT
   - *Chương 4:* Kiến trúc Neuro-Symbolic (Rewriter, Retriever, Hybrid Router, AST Sandbox, Self-Correction, Provenance, Grounded NLG) & Fine-tuning QLoRA 3B
   - *Chương 5:* Thiết kế Thực nghiệm (PA, EA, Hallucination, Abstention F1, Robustness, External Benchmarks, 24 câu kín, Crossover User Study)
   - *Chương 6:* Kết quả Thực nghiệm, 4 Biểu đồ 300 DPI & Kết quả Dùng thử 2 người
   - *Chương 7:* Manual Error Taxonomy (30–50 lỗi) & 4 Case Studies phân tích sâu
   - *Chương 8:* Giới hạn, Đạo đức AI (ACL Ethics Checklist — không khuyến nghị đầu tư, minh bạch nguồn, bảo mật offline) & Hướng phát triển
3. **`ban_nop/slide_noi_dung.json` → `ban_nop/slide.pdf` & `ban_nop/kich_ban_trinh_bay.md` (9–10 phút):**
   - **Hoan (0:00–1:45):** Bài toán, kiến trúc Neuro-Symbolic từ 4 bài báo, AST Sandbox + Self-Correction + Provenance.
   - **Đức (1:45–3:45):** 12/12 PDF scan + VLM Extraction Ablation, Execution-Verified Distillation & Fine-tune QLoRA `Qwen2.5-Coder-3B`.
   - **Đức Anh (3:45–5:30):** ConvFinQA Query Rewriter, FinQA Retriever, Hybrid Router & demo so sánh `M0` vs `M4/Hybrid`.
   - **Hưng (5:30–7:15):** Mở phiếu HTML offline chứa mã Pandas & nguồn PDF, trình bày **Grounded NLG Verifier**, **Manual Error Taxonomy** & **Limitations/Ethics**.
   - **Hưởng (7:15–9:30):** Bảng Ablation DataBench Lite / ConvFinQA / VN-BCTC, điểm 24 câu kín, dùng thử 2 người & thử trực tiếp 1 câu mới từ giảng viên.

---

## 4. Lịch thực hiện chi tiết 7 ngày (Mốc bàn giao 22:00 hằng ngày)

| Ngày | Nhiệm vụ cụ thể | Đầu ra bàn giao bắt buộc (22:00) | Phối hợp |
|---|---|---|---|
| **Ngày 1** | Đổi tên sạch 12 PDF → `{MA}_{NAM}_BCTC_HN_KT.pdf`; thêm `tep_pdf_cuc_bo` & thống nhất `dong` ở `data/v1/` & `data/danh_muc.csv` (thêm 4 chỉ tiêu CĐKT); tạo `data/lich_su_cap_nhat.md`; vá `don_vi_hien_thi` & làm tròn 2 chữ số trong `src/phieu/`; xóa path cá nhân `huong_dan.md` & 5 phiếu trùng `phieu_mau/`. | `data/danh_muc.csv` (8 chỉ tiêu), 12 PDF sạch tên, `data/lich_su_cap_nhat.md`, PR vá `src/phieu/`. | Nhận `so_lieu_draft.csv` + 12 PNG CĐKT từ **Đức** cuối ngày; đồng bộ tên cột với **Hoan** & **Hưởng**. |
| **Ngày 2** | Đối chiếu kiểm tay **100% 48 ô CĐKT mới** trên 12 ảnh PNG, kiểm 12/12 đẳng thức `TTS == Nợ + VCSH`; khóa chính thức `data/v2/so_lieu.csv` & `data/v2/nguon.csv` (96 ô) kèm SHA-256 vào `lich_su_cap_nhat.md`. | **`data/v2/so_lieu.csv` & `data/v2/nguon.csv` (96/96 ô chuẩn)** bàn giao toàn đội. | **Cột mốc mở khóa** cho Đức (chấm VLM + sinh SFT), Hoan (test Sandbox) & Hưởng (Golden Test). |
| **Ngày 3** | Thực hiện **Human Audit 50 mẫu SFT** (`data/sft_sample_50.jsonl`) xuất `data/sft_audit_log.csv` + `% Clean Rate`. Nâng cấp Phiếu HTML v2 (`loi_nhan_xet.py`, `xuat_phieu.py`, `mau_phieu.html`), cài `verify_commentary_numbers()` & `test_phieu_v2.py`. | `data/sft_audit_log.csv`, Phiếu HTML v2 + Grounded NLG Verifier pass 100% unit test. | Gửi kết quả audit cho **Đức**; khớp định dạng hiển thị 2 chữ số với UI của **Hưởng**. |
| **Ngày 4** | Viết sẵn khung `scripts/ve_bieu_do.py` cho 4 biểu đồ 300 DPI (chạy thử bằng dữ liệu mock cấu trúc chuẩn CSV); dựng khung 8 chương `ban_nop/bao_cao.md` và hoàn thiện khung `README.md`. | `scripts/ve_bieu_do.py` sẵn sàng nhận CSV thật; khung `bao_cao.md` 8 chương. | Chốt tên cột CSV thực nghiệm với **Hoan** & **Hưởng**. |
| **Ngày 5** | Chạy `scripts/ve_bieu_do.py` trên các file CSV kết quả thật từ `danh_gia/` xuất **4 biểu đồ 300 DPI** vào `ban_nop/hinh/`; xuất bộ **phiếu thật mới trên `data/v2/`** vào `ban_nop/phieu_that/` (gồm cả phiếu có `ROE`, `ROA`, mã Pandas). | 4 biểu đồ 300 DPI + ảnh Train/Val Loss từ Đức + bộ phiếu thật `v2`. | Nhận CSV thật từ **Hoan** & **Hưởng**; nhận biểu đồ Loss từ **Đức**. |
| **Ngày 6** | Chủ trì buổi họp **Manual Error Taxonomy (1h)** tổng hợp 30–50 lỗi vào `ban_nop/error_taxonomy.csv`; ghép đóng góp của 4 thành viên để hoàn thiện `README.md`, `ban_nop/bao_cao.md` (8 chương), `ban_nop/slide.pdf` và `kich_ban_trinh_bay.md`. | Trọn bộ `error_taxonomy.csv`, `README.md`, `bao_cao.md`, `slide.pdf`, `kich_ban_trinh_bay.md`. | Thu nhận phần viết kỹ thuật từ **Đức, Đức Anh, Hoan, Hưởng**. |
| **Ngày 7** | Điều phối buổi **diễn tập 9–10 phút** toàn đội, bấm giờ chính xác từng phân đoạn, kiểm tra mở phiếu HTML offline sau khi tắt app & ngắt mạng, luyện phản biện 5 câu hỏi trọng tâm. | Toàn đội sẵn sàng thuyết trình & nộp bài đạt 10/10 checklist nghiệm thu. | Điều phối chung cùng 4 thành viên. |

---

## 5. Rủi ro kỹ thuật & Phương án dự phòng

| Rủi ro | Dấu hiệu nhận biết | Biện pháp xử lý chuẩn |
|---|---|---|
| **Dương/âm hoặc đơn vị làm lệch `TTS == Nợ + VCSH` trên BCTC gốc** | Lệch 1 đồng do làm tròn hoặc đọc nhầm cột *Số đầu năm* thay vì *Số cuối năm* | Kiểm tra trực tiếp trên ảnh PNG gốc cột *Tại ngày 31/12/202x* (*Số cuối năm*); ghi chú rõ nếu có chênh lệch kiểm toán thực tế (nếu xảy ra). |
| **Regex của `verify_commentary_numbers()` bắt nhầm năm (`2025`) hoặc mã TT200 (`Mã 60`) là số lạ** | Cảnh báo giả (False Positive) trên câu nhận xét đúng | Đưa tập `nam`, `nam_goc`, giá trị `do_phu` vào tập `hop_le` và bỏ qua số đi sau từ khóa định danh (`năm 2025`, `hạng 1`, `Mã 60`, `vòng 1`). |
| **Biểu đồ `matplotlib` bị lỗi ô vuông khi hiển thị tiếng Việt có dấu** | Chữ tiếng Việt hiển thị lỗi font trên Windows/Linux | Cấu hình tường minh `plt.rcParams["font.sans-serif"] = ["Arial", "DejaVu Sans"]` và `plt.rcParams["axes.unicode_minus"] = False` trong `scripts/ve_bieu_do.py`. |
| **Chậm nhận số liệu Ngày 5 làm dồn việc viết báo cáo Ngày 6** | Tới sáng Ngày 6 vẫn chưa xong biểu đồ/bảng số | Đã chuẩn bị sẵn **khung `ve_bieu_do.py` và khung 8 chương `bao_cao.md` từ Ngày 4**; Ngày 5–6 chỉ cần chạy script đổ số thật, phân tích Error Taxonomy và tinh chỉnh câu chữ. |

---

## 6. Lệnh kiểm thử, Checklist nghiệm thu & Phần trình bày

### Lệnh kiểm thử nhanh
```powershell
python -m unittest src.phieu.test_phieu src.phieu.test_phieu_that src.phieu.test_phieu_v2 -v
python -m src.phieu.xuat_du_lieu_that --du-lieu data/v2
python scripts/ve_bieu_do.py
python ban_nop/tao_slide.py
```

### Checklist bàn giao bắt buộc
- [ ] `data/v2/` đạt **96/96 ô hợp lệ**, 12/12 cặp thỏa `tong_tai_san == no_phai_tra + von_chu_so_huu`, 12 PDF sạch tên `{MA}_{NAM}_BCTC_HN_KT.pdf`, có `data/lich_su_cap_nhat.md` (SHA-256) và `data/sft_audit_log.csv` (`% Clean Rate`).
- [ ] Phiếu HTML v2 khớp **100% đơn vị (`dong`/`trieu_dong`/`ty_dong`) và làm tròn 2 chữ số** với UI, chống XSS tuyệt đối, mở đọc offline sau khi đóng app & ngắt mạng.
- [ ] `verify_commentary_numbers()` pass 100% unit test trong `src/phieu/test_phieu_v2.py` (0% NLG Hallucination).
- [ ] Đủ **4 biểu đồ 300 DPI** trong `ban_nop/hinh/`, `ban_nop/error_taxonomy.csv` (30–50 lỗi, 6 nhóm), `README.md`, `ban_nop/bao_cao.md` (8 chương + Limitations & ACL Ethics), `ban_nop/slide.pdf`, `ban_nop/kich_ban_trinh_bay.md` và bộ phiếu thật mới trên `data/v2`.
- [ ] Không còn đường dẫn máy cá nhân trong `ban_nop/huong_dan.md` và không còn phiếu trùng trong `ban_nop/phieu_mau/`.

### Nhiệm vụ trình bày & Phản biện (Ngày 7)
- **Khung thời gian (5:30–7:15 — 1 phút 45 giây):** Mở trực tiếp **phiếu HTML offline** (đã tắt server & ngắt mạng) chứa bảng `v2`, khối `<details>` mã Pandas & nguồn PDF; trình bày **Grounded NLG Verifier (0% NLG Hallucination)**, **Manual Error Taxonomy (30–50 lỗi)** và **Limitations & ACL Ethics**.
- **Câu hỏi phản biện phụ trách hỗ trợ:**
  - *Câu 3 (phối hợp Đức):* Vai trò của **Human Audit 50 mẫu SFT** (`sft_audit_log.csv`) và kiểm tay 100% 48 ô mới `data/v2/`.
  - *Đạo đức & Độ tin cậy AI:* Tại sao hệ thống chỉ mô tả số liệu kiểm chứng được, không suy đoán nguyên nhân biến động hay khuyến nghị đầu tư?
