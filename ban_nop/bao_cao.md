# Báo cáo Kỹ thuật — AI Financial Data Assistant (FinSight VN)

**Trợ lý Hỏi đáp Số liệu Báo cáo Tài chính Việt Nam theo Kiến trúc Neuro-Symbolic NLP / DL / LLM**

> Cập nhật thực nghiệm `v2` (30/12/2026 — sau P0/P1/P2). Toàn bộ số liệu đánh giá trong báo cáo được trích nguyên văn từ tệp thực nghiệm chạy thật (`seed = 42`, `temperature = 0.0`) tại `danh_gia/ket_qua_ablation.csv`, `danh_gia/ket_qua_databench.csv`, `danh_gia/ket_qua_convfinqa.csv`, `danh_gia/ket_qua.csv`, `data/vlm_extraction_eval.csv` và kiểm chứng hồi quy offline P0+P1+P2.

---

## Chương 1. Đặt vấn đề & Bài toán Thực tiễn

Người chuẩn bị bản tin doanh nghiệp cho câu lạc bộ đầu tư hoặc nhóm nghiên cứu tài chính cần trả lời nhanh các câu hỏi định lượng trên Báo cáo tài chính (BCTC) hợp nhất năm đã kiểm toán (ví dụ: so sánh doanh thu, tính `ROE`/`ROA`/`Nợ trên VCSH`, sàng lọc doanh nghiệp có lợi nhuận sau thuế dương nhưng dòng tiền hoạt động kinh doanh âm), đồng thời truy vết chính xác từng con số về đúng trang PDF gốc và xuất phiếu so sánh đọc được ngoại tuyến trong cuộc họp.

Các hệ thống chatbot LLM truyền thống (*Direct Chain-of-Thought* — đưa thẳng bảng số cho LLM tự tính nhẩm) bộc lộ 4 hạn chế lớn:
1. **Ảo giác số học (Numerical Hallucination):** Mô hình ngôn ngữ tính nhầm tỷ lệ, làm tròn sai hoặc bịa số liệu không tồn tại trong báo cáo.
2. **Thiếu khả năng truy vết nguồn (Provenance):** Không chỉ ra được con số đến từ tài liệu, trang PDF, dòng hay cột nào.
3. **Suy giảm trong hội thoại đa lượt:** Mất phạm vi mã doanh nghiệp hoặc nhầm điều kiện lọc khi người dùng hỏi nối tiếp (*“mã đó”*, *“còn năm 2024?”*, *“thêm FRT”*).
4. **Phụ thuộc Cloud API & bảo mật dữ liệu nội bộ:** Không thể chạy hoàn toàn ngoại tuyến trên máy cá nhân.

---

## Chương 2. Cơ sở Khoa học & Nghiên cứu Liên quan

Kiến trúc `v2` kế thừa có hệ thống 4 công trình chuẩn mực trong cộng đồng NLP:
1. **FinQA (Chen et al., EMNLP 2021):** Tách suy luận tài chính thành bước truy xuất lược đồ (*Schema Retrieval*) và sinh chương trình tính toán thay vì đoán trực tiếp đáp án số.
2. **ConvFinQA (Chen et al., EMNLP 2022):** Bổ sung bộ viết lại câu hỏi đa lượt (*Multi-turn Query Rewriter*) xử lý đồng tham chiếu (*coreference*) và tỉnh lược (*ellipsis*) qua lịch sử tối đa 4 lượt.
3. **Text-to-Pandas / DataBench (SemEval-2025 Task 8):** Sinh mã thực thi `def solve(df):`, kiểm duyệt trong *AST Security Sandbox*, kết hợp *Execution-Feedback Self-Correction* và *Execution-Verified Rejection Sampling*.
4. **ViNumQA (VLSP 2025):** Đánh giá song song **Program Accuracy (PA)** và **Execution Accuracy (EA)**, kết hợp **Fine-tune QLoRA** mô hình 3B lượng tử hóa GGUF chạy 100% offline cho tiếng Việt.

---

## Chương 3. Xây dựng Dữ liệu BCTC Kiểm toán (`data/v1` → `data/v2`)

Hệ thống thu thập **12 BCTC hợp nhất năm đã kiểm toán** (EY, PwC, KPMG) của 4 doanh nghiệp bán lẻ niêm yết HOSE (`MWG`, `FRT`, `PNJ`, `DGW`) trong 3 năm `2023–2025`:

- **`data/v1/` (Baseline `M0`):** 48 ô hợp lệ + 48 dòng nguồn PDF phủ 4 chỉ tiêu BCKQKD & BCLCTT (`doanh_thu_thuan`, `loi_nhuan_gop`, `loi_nhuan_sau_thue` Mã 60, `tien_thuan_hdkd` Mã 20).
- **`data/v2/` (Chính thức):** 96 ô hợp lệ + 96 dòng nguồn PDF (bổ sung cột `tep_pdf_cuc_bo`), mở rộng thêm 4 chỉ tiêu Bảng Cân đối Kế toán (`tong_tai_san` Mã 270, `no_phai_tra` Mã 300, `von_chu_so_huu` Mã 400, `hang_ton_kho` Mã 140).
- **Kiểm định bất biến kế toán:** **12/12 cặp `(ma_ck, nam)` thỏa tuyệt đối đẳng thức `tong_tai_san == no_phai_tra + von_chu_so_huu` (sai lệch `0` đồng)**, `tong_tai_san > 0`, `hang_ton_kho >= 0`. Toàn bộ mã băm SHA-256 của `v1` và `v2` được lưu tại `data/lich_su_cap_nhat.md`.
- **Trích xuất Document-AI VLM (`data/vlm_extraction_eval.csv`, 48 ô / 12 cặp):** `VLM Zero-shot` đạt Cell Exact Match **97,92%** (47/48) và Accounting Identity **91,67%** (11/12); bổ sung *Accounting Constraint Re-prompt* nâng lên **100,0%** (48/48 ô) và **100,0%** (12/12 đẳng thức).
- **Kiểm chứng số trang nguồn PDF (`data/v2/nguon.csv`):** Đã kiểm tra ranh giới trang toàn bộ **96/96 dòng trên 12/12 PDF** (0 tệp thiếu, 0 trang ngoài giới hạn) và **kiểm tay trực quan 6/6 trang demo** (`DGW 2025` tr. 9, 10, 12; `MWG 2025` tr. 9; `PNJ 2024` tr. 10; `FRT 2025` tr. 10) khớp tuyệt đối từng đồng theo số trang trình xem PDF (`#page=N`).

---

## Chương 4. Kiến trúc Hệ thống Neuro-Symbolic v2

### 4.1. Tầng Hiểu câu hỏi tiếng Việt (`src/hieu_cau/`)
- **Baseline `M0` (`doc_cau_hoi.py`):** Bộ quy tắc `< 5ms` đã vá 5 lỗi nghiêm trọng (cho phép câu hỏi đuôi *“...không?”*, bổ sung từ viết tắt tài chính, chặn *silent failure* ở nhánh `tra_cuu`).
- **ConvFinQA Query Rewriter (`viet_lai_cau.py`):** Giải tham chiếu 4 lượt, phân biệt phạm vi danh sách đang xét (`ma_da_xet`) với kết quả vừa trả (`ma_ket_qua`), chặn bịa ngữ cảnh khi lịch sử rỗng.
- **FinQA Schema Retriever & Abstention (`retriever.py`):** Gợi ý Top-k chỉ tiêu liên quan, nhận diện tên công ty đầy đủ (`ma_nhan_dien`), hỏi lại khi mơ hồ (vd. *“lãi”*) hoặc **thiếu năm**, và từ chối ngoài phạm vi (`EPS`, `P/E`, `EBITDA`, báo cáo quý/riêng lẻ, mã lạ như `VNM`, **năm ngoài `2023–2025`**).
- **Text-to-Pandas Generator & Hybrid Router (`sinh_pandas.py`, `bo_dinh_tuyen.py`):** Hỗ trợ đủ 5 chế độ (`rule`, `direct_cot`, `llm_api`, `qlora_local`, `hybrid`). Ở `qlora_local`, giữ nguyên System Prompt khớp SHA-256 với tập train, ChatML 4-shot, `keep_alive` Ollama, gợi ý sửa lỗi pivot/`KeyError` theo schema. Cờ **`HYBRID_OFFLINE_ONLY=1`** khóa tuyệt đối không fallback lên Cloud khi cần demo thuần ngoại tuyến.
- **Quy ước công thức tài chính:** `ROE` và `ROA` tính theo **Vốn chủ sở hữu / Tổng tài sản cuối kỳ năm tài chính** (hiển thị tường minh ngay dưới bảng UI và trong phiếu HTML v2 do dữ liệu bắt đầu từ 2023).

### 4.2. AST Security Sandbox, Self-Correction & Provenance (`src/tinh_so/`)
- **AST Security Sandbox 3 lớp (`sandbox_pandas.py`):**
  1. *AST Static Validator:* Bắt buộc đúng 1 hàm `def solve(df):`; chặn `Import`, `While`, `With`, `ClassDef`, thuộc tính `_dunder`, `eval`/`exec`/`open`/`getattr`/`os`/`sys` và các hàm Pandas IO/`eval`/`query`/`pipe`.
  2. *Restricted Globals & Windows Timeout:* Thực thi trên `df.copy(deep=True)` với `SAFE_BUILTINS`, timeout `3.0s` tương thích Windows (có chế độ `subprocess` cưỡng chế `terminate()`).
  3. *Output Normalization & NaN/Inf Guard:* Chuẩn hóa kết quả về `list[dict]`, ép kiểu `numpy` sang Python thuần, kiểm chứng `json.dumps(..., allow_nan=False)`. Đã vượt qua **12/12 test tấn công bảo mật & biên** (`test_sandbox.py`).
- **Self-Correction Loop & Provenance Auto-Tracker (`ket_noi.py`):** Tự sửa lỗi runtime tối đa 2 vòng kèm schema hợp lệ; tự thu thập `(mã, năm, chỉ tiêu)` từ 3 nguồn (NLP ∪ bảng kết quả + ánh xạ tỷ số `ROE`/`ROA` ∪ hằng số AST) để truy vết ngược trang PDF và độ phủ `du/tong`.

### 4.3. Giao diện Web đa phiên & Phiếu HTML v2 + Grounded NLG Verifier (`app/`, `src/phieu/`)
- **Web UI đa phiên (`app/man_hinh.py`):** Thread-safe LRU 64 phiên, phản hồi lỗi JSON UTF-8 sạch, warm-up Ollama nền (`VNFIN_OLLAMA_WARMUP=1`), cache phiên an toàn kèm ngữ cảnh (`VNFIN_UI_CACHE=1`), nhãn `Hệ thống hiểu:` (Mã · Năm · Chỉ tiêu · Phép · Đơn vị · Bản), câu kết luận tất định (`tao_cau_chot()`), hiển thị mã Pandas và nguồn PDF.
- **Phiếu HTML v2 ngoại tuyến & Grounded NLG Verifier (`src/phieu/`):** Thống nhất làm tròn 2 chữ số thập phân và đơn vị (`đồng`, `triệu đồng`, `tỷ đồng`), escape XSS cho `pandas_code`, nhúng JSON snapshot tự chứa. Hàm `verify_commentary_numbers()` đối chiếu mọi con số trong lời nhận xét với bảng kết quả, bảo đảm **0% NLG Hallucination**.

---

## Chương 5. Huấn luyện QLoRA Offline (`src/training/`, `notebooks/`)

- **Base model:** `Qwen/Qwen2.5-Coder-3B-Instruct` · **Lượng tử hóa train:** 4-bit NF4 (`fp16=True, bf16=False`) · **LoRA:** `r=16, alpha=32`, 7 linear projections, **Response-Only Loss**.
- **Chống lỗi & chống rò rỉ:** Tập SFT lọc 100% qua `sandbox_pandas.py`, chia 90/10 theo conversation group, kiểm rò rỉ qua `kiem_tra_ro_ri.py`.
- **Triển khai cục bộ:** Đóng gói GGUF `Q4_K_M` (`~2 GB`) chạy qua Ollama (`vnfin-3b`, `temperature=0, seed=42`), nằm gọn trên VRAM RTX 4050 6 GB hoặc CPU 8–16 GB RAM.

---

## Chương 6. Kết quả Thực nghiệm & Phân tích Ablation

Thực nghiệm chạy tái lập qua `python scripts/run_eval.py --suite vn_bctc --modes rule,direct_cot,llm_api,qlora_local,hybrid --seed 42 --out danh_gia/ket_qua_ablation.csv` trên bộ **100 câu `danh_gia/golden_test_100.json`** (70 câu tiếng Việt chuẩn, 15 câu không dấu, 15 câu code-switching Anh–Việt; đáp án vàng tính tự động bằng Pandas trên `data/v2/so_lieu.csv`):

| Chế độ | PA (%) | EA (%) | Hallucination (%) | Abstention F1 | TV chuẩn EA (%) | Không dấu EA (%) | Code-switch EA (%) | p50 / p95 (ms) | Lỗi runtime |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `M0` — `rule` | 49,0 | 49,0 | **0,0** | 0,4250 | 54,3 | 40,0 | 33,3 | **0,45** / 15,97 | 0 |
| `M1` — `direct_cot` | 8,0 | 70,0 | **26,0** | 0,6897 | 65,7 | 80,0 | 80,0 | 3.965,22 / 14.557,42 | 0 |
| `M3` — `llm_api` | **82,0** | **82,0** | **0,0** | 0,7083 | **81,4** | **86,7** | **80,0** | 3.524,81 / 15.842,36 | 0 |
| `M4` — `qlora_local` (3B offline) | 72,0 | 72,0 | **1,0** | 0,7619 | 72,9 | 73,3 | 66,7 | 6.742,59 / 15.563,78 | 0 |
| **`Hybrid` (`M0 + M4` offline)** | **77,0** | **77,0** | **1,0** | **0,7805** | 80,0 | 73,3 | 66,7 | 5.012,63 / 15.624,31 | 0 |

### Phân tích phát hiện chính
1. **Chứng minh giá trị của kiến trúc Neuro-Symbolic:** `direct_cot` (`M1`) tuy đạt 70,0% EA nhưng chịu tới **26,0% Hallucination Rate** (tính nhầm/bịa số) và không có mã thực thi kiểm chứng được (`PA = 8,0%`). Ngược lại, toàn bộ nhánh Text-to-Pandas + AST Sandbox giảm Hallucination xuống **0,0%–1,0%** và đạt `0` lỗi runtime.
2. **Hiệu quả nâng cấp P0+P1 trên `golden_test_100.json` (100% offline `HYBRID_OFFLINE_ONLY=1`, `seed = 42`):**
   - `rule` (`M0`): **49,0% EA**, `0,0%` Hallucination, Abstention F1 `0,4250`, p50 **`0,35 ms`**, `0` lỗi.
   - `qlora_local` (`M4`): **72,0% EA**, Hallucination giảm `1,0%` → **`0,0%`**, Abstention F1 tăng `0,7619` → **`0,7907`**, Self-Correction **`8,33%`**, p50 giảm `6.742,59` → **`3.956,14 ms`**.
   - **`hybrid` (thuần offline):** EA tăng `77,0%` → **`82,0%`** (**ngang bằng Cloud `llm_api` 82,0%**), Hallucination **`0,0%`**, Abstention F1 **`0,8095` cao nhất toàn bảng**, p50 giảm `5.012,63` → **`3.051,62 ms`** (p95 giảm `15.624,31` → **`6.373,58 ms`**), `0` lỗi runtime.
3. **Thực nghiệm ngoài miền & bộ kiểm tra bổ sung (`danh_gia/*.csv`, `seed = 42`):**

| Bộ đánh giá | Chế độ | Số mẫu | PA / EA (%) | Self-Corr (%) | p50 / p95 (ms) | Lỗi runtime |
|---|---|---:|---:|---:|---:|---:|
| **DataBench Lite (dev)** | `llm_api` | 250 | **81,6%** | 0,0 | 10.639,92 / 24.017,98 | 0 |
| **DataBench Lite (dev)** | `qlora_local` | 250 | **53,6%** | 12,0 | 1.518,78 / 5.011,84 | 39 |
| **ConvFinQA (dev)** | `llm_api` *(có lịch sử)* | 200 | **68,5%** | **66,67** | 14.695,72 / 35.362,47 | 0 |
| **ConvFinQA (dev)** | `llm_api_no_history` | 200 | **36,0%** | 0,0 | 10.247,86 / 35.690,73 | 0 |
| **ConvFinQA (dev)** | `qlora_local` | 200 | **29,0%** | 4,0 | 2.344,09 / 10.452,70 | 50 |
| **24 câu chấm kín (`ket_qua.csv`)** | `rule` | 24 | **100,0%** (24/24) | 0,0 | — | 0 |
| **UI v2 quick 32 (sau P0+P1, offline)** | `rule` / `qlora_local` / `hybrid` | 32 | **56,25% / 59,38% / 75,00%** | 0,0 | 0,62 / 4.612,81 / **12,46** | 0 |

   *(Đáng chú ý trên ConvFinQA dev 200 lượt: việc giữ lịch sử đa lượt giúp `llm_api` tăng từ **36,0% → 68,5% (+32,5 đpt)**, còn trên UI v2 quick 32 câu, P0+P1 xóa sạch hallucination `3,12% → 0,0%` và đẩy Abstention F1 của `qlora_local`/`hybrid` lên **`0,8000`**.)*
4. **Kiểm thử tự động & Phiếu v2:** Toàn bộ **154 unit & integration test** (`src`: 140 với 1 skipped, `app`: 5, `danh_gia`: 9 — 0 fail) đều pass; bộ phiếu thật `v2` đã xuất tại `ban_nop/phieu_that/` và hash System Prompt `M4` khớp 100% (`9e1377d0...`).

![So sánh Ablation PA / EA / Hallucination](hinh/hinh1_ablation_pa_ea.png)
![Đường cong Multi-turn](hinh/hinh2_multiturn_curve.png)
![Đánh giá Linguistic Robustness](hinh/hinh3_robustness.png)
![Đánh đổi EA vs Latency](hinh/hinh4_latency_tradeoff.png)

---

## Chương 7. Phân tích Lỗi (Error Taxonomy)

Tổng hợp từ 69 bản ghi sai của 3 chế độ (`qlora_local`: 28 lỗi, `llm_api`: 18 lỗi, `hybrid`: 23 lỗi) lưu chi tiết trong `ban_nop/error_taxonomy.csv`:

| Nhóm lỗi | Số lượng | Tỷ trọng (%) | Nguyên nhân gốc & hướng khắc phục |
|---|---:|---:|---|
| **Lỗi Abstention (FP/FN)** | 30 | 43,5% | Một số câu lọc/Top-k trên 4 mã bị từ chối nhầm (`can_hoi_lai`) ở `qlora_local` hoặc câu mơ hồ chưa bị chặn ở `llm_api`. Cần cân bằng tỷ lệ `can_hoi_lai <= 12%` trong SFT Run 2 và bổ sung prototype Retriever. |
| **Cú pháp / Logic Pandas** | 23 | 33,3% | Chênh lệch logic tăng trưởng 2 năm hoặc pivot đa chỉ tiêu khi tên cột sinh ra chưa khớp hoàn toàn. Cần tăng mẫu tăng trưởng 2 năm & lọc ngưỡng vào SFT Run 2. |
| **Thuật ngữ tài chính Việt / Song ngữ** | 7 | 10,1% | Các cụm tiếng Anh (`Total Assets`, `Debt to Equity`, `Inventory`) ở mô hình 3B offline. Cần bổ sung 15–20% mẫu code-switching Anh–Việt vào tập train. |
| **Giải tham chiếu đa lượt** | 6 | 8,7% | Một số lượt hỏi tỉnh lược ngắn (*“Xét lại điều kiện đó cho năm 2024”*) chưa giữ đủ điều kiện cũ khi chuyển sang nhánh 3B. |
| **Đơn vị / Dấu âm** | 3 | 4,3% | Sai quy đổi ngưỡng tỷ đồng (`20.000 tỷ` ↔ `20_000_000_000_000` đồng) trong điều kiện lọc. |

---

## Chương 8. Giới hạn, Đạo đức AI & Hướng phát triển

- **Giới hạn bằng chứng hiện tại:** Hệ thống đã hoàn tất số đo thật cho **VN-BCTC 100 câu** (baseline & P0+P1 offline), **DataBench Lite (250 dev)**, **ConvFinQA `dev` (200 lượt)**, **24 câu chấm kín (`24/24 DAT`)**, **UI v2 quick 32 câu**, **VLM Extraction Ablation (48 ô)**, **SFT Audit (50/50)**, **kiểm tay 6/6 trang PDF demo** và **154 unit tests**. Hiện còn **nghiên cứu dùng thử 2 người (`danh_gia/dung_thu_nguoi_dung.csv`)** đang ở khung trống `U1/U2 × A/B` và bước kiểm tra cài sạch trên **máy tính thứ hai** trước giờ nộp cuối.
- **Giới hạn miền dữ liệu:** Hiện bao phủ 4 doanh nghiệp bán lẻ (`MWG`, `FRT`, `PNJ`, `DGW`), giai đoạn `2023–2025`, phạm vi BCTC hợp nhất năm (8 chỉ tiêu); chưa hỗ trợ BCTC quý, bán niên, báo cáo riêng lẻ hay dữ liệu thị trường thời gian thực (`EPS`, `P/E`, `P/B`).
- **Đạo đức AI & Khuyến cáo tài chính (ACL Ethics):** Hệ thống là công cụ hỗ trợ tra cứu và sàng lọc định lượng có truy vết nguồn PDF, **không đưa ra khuyến nghị mua/bán hay tư vấn đầu tư**. Mọi mã Python do LLM sinh đều bị cô lập trong AST Security Sandbox 3 lớp, và chế độ `Hybrid/QLoRA` cho phép vận hành 100% ngoại tuyến để bảo vệ dữ liệu tài chính nhạy cảm.
- **Hướng phát triển (QLoRA Run 2):** Cân bằng lại tập SFT (giảm `can_hoi_lai <= 12%`, bổ sung mẫu tăng trưởng 2 năm, Top-k/ngưỡng số và code-switching Anh–Việt) để kéo `vnfin-3b` 0-shot lên ngang tầm Cloud LLM (`>= 80% EA`) với độ trễ p50 dưới `2s`.
