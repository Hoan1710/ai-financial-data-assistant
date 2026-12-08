# KẾ HOẠCH TRIỂN KHAI & BÀN GIAO CÔNG VIỆC 7 NGÀY
## AI Financial Data Assistant (Bản nâng cấp Neuro-Symbolic NLP / DL / LLM)

- **Nền tảng tham khảo (4 công trình):** **FinQA** (EMNLP 2021) · **ConvFinQA** (EMNLP 2022) · **Text-to-Pandas / DataBench** (SemEval-2025 Task 8) · **ViNumQA** (VLSP 2025).
- **Hạ tầng huấn luyện:** Google Colab Free (T4 15–16 GB) hoặc Kaggle Free (P100 16 GB / 2×T4 30 GB); suy luận offline bằng GGUF Q4_K_M trên Ollama.
- **Nguyên tắc kỹ thuật:** Giữ nguyên `data/v1/`, toàn bộ 40 unit test cũ và bản `doc_cau_hoi.py` làm **Baseline `M0`**. Mỗi thành viên chỉ sửa tệp trong phạm vi sở hữu của mình.

---

## 1. Phân công sở hữu tệp (Không chồng chéo) & Kiến trúc hệ thống

### 1.1. Bảng phân vai, phạm vi tệp và nhánh Git

| Thành viên | MSSV | Nhánh Git | Thư mục / Tệp sở hữu độc quyền (được sửa) | Chỉ đọc từ người khác | Ước tính tải |
|---|---|---|---|---|---:|
| **Trịnh Minh Đức** | 24022298 | `duc/docai-qlora` | `src/doc_ai/`, `src/training/`, `notebooks/`, `data/v2/*_draft.csv`, `data/vlm_extraction_eval.csv`, `data/sft_sample_50.jsonl` | `data/BCTC_raw_pdf/`, `data/v2/so_lieu.csv`, `src/tinh_so/sandbox_pandas.py`, `danh_gia/golden_test_100.json` | ~21 giờ |
| **Lê Đức Anh** | 24022250 | `ducanh/nlp-core` | `src/hieu_cau/` | `data/danh_muc.csv`, model QLoRA/GGUF (Đức) | ~21 giờ |
| **Nguyễn Tiến Hoan** | 24022334 | `hoan/sandbox-eval` | `src/tinh_so/`, `scripts/run_eval.py`, `requirements*.txt`, `.gitignore` | `data/v1/`, `data/v2/`, `src/hieu_cau/`, `danh_gia/*.json` | ~21 giờ |
| **Nguyễn Tiến Hưởng** | 24022352 | `huong/app-benchmark` | `app/`, `danh_gia/` | `src/tinh_so/`, `src/phieu/`, `data/v1/`, `data/v2/` | ~21 giờ |
| **Đỗ Duy Hưng** | 24022346 | `hung/dataqa-phieu-report` | `src/phieu/`, `data/danh_muc.csv`, `data/v1/`, `data/v2/so_lieu.csv`, `data/v2/nguon.csv`, `data/lich_su_cap_nhat.md`, `data/sft_audit_log.csv`, `scripts/ve_bieu_do.py`, `ban_nop/`, `README.md` | `data/v2/*_draft.csv` (Đức), `data/sft_sample_50.jsonl` (Đức), `danh_gia/*.csv` (Hưởng/Hoan) | ~21 giờ |

### 1.2. Kiến trúc hệ thống

```mermaid
flowchart TD
    PDF["12 BCTC PDF Scan"] --> DOC["Document-AI: VLM + Rang buoc ke toan (Duc)"]
    DOC -->|"so_lieu_draft.csv"| QA["Kiem tay 48 o moi + Chot data/v2 (Hung)"]
    QA --> DB[("data/v2: 96 o hop le + nguon.csv + danh_muc.csv")]
    U["Nguoi dung: Cau hoi TV + Danh sach ma + Lich su 4 luot"] --> RW["ConvFinQA Query Rewriter (Duc Anh)"]
    RW --> RET["FinQA Semantic Schema Retriever & Abstention (Duc Anh)"]
    RET -->|"Mo ho / Ngoai pham vi"| ASK["Hoi lai / Tu choi (Abstention)"]
    RET -->|"Hop le + Top-k Schema"| RT["Hybrid Router (Duc Anh)"]
    RT -->|"Don gian (M0)"| RB["Rule-based Baseline (< 5ms)"]
    RT -->|"Tu do / Da buoc"| GEN["Text-to-Pandas: LLM API (M3) / QLoRA 3B GGUF (M4 - Duc)"]
    GEN -->|"JSON + def solve(df)"| AST["AST Sandbox + Self-Correction 2 vong (Hoan)"]
    DB --> AST
    AST -->|"Loi runtime / schema"| GEN
    AST -->|"OK"| PROV["Provenance Auto-Tracker: gan ma_nguon -> Trang PDF"]
    RB --> PROV
    PROV --> UI["Web UI v2 + Benchmark PA/EA (Huong)"]
    PROV --> SHEET["Phieu HTML v2 + Grounded NLG Verifier (Hung)"]
```

### 1.3. Quy tắc Git bắt buộc
- Không push thẳng lên `main`; mỗi đầu việc mở PR từ nhánh cá nhân và chỉ chứa các tệp thuộc thư mục sở hữu.
- Không commit trọng số mô hình (`*.gguf`, `*.safetensors`, `*.bin`), ảnh cắt PDF tạm (`data/tmp_pages/`), hay log cache (`outputs/`, `wandb/`).

---

## 2. Hợp đồng giao diện v2 (Chốt trước khi lập trình)

### 2.1. Quy chuẩn dữ liệu `data/v2/` (96 ô = 4 mã × 3 năm × 8 chỉ tiêu)
Giữ nguyên 4 chỉ tiêu của `v1` (`doanh_thu_thuan`, `loi_nhuan_gop`, `loi_nhuan_sau_thue`, `tien_thuan_hdkd`) và bổ sung 4 chỉ tiêu từ **Bảng Cân đối Kế toán hợp nhất** (trang 6–8 của 12 PDF đang có):

| `ma_chuan` | `ten_hien_thi` | `ten_goi_khac` (trong `danh_muc.csv`) | Mã số TT200 |
|---|---|---|---|
| `tong_tai_san` | Tổng tài sản | Tổng cộng tài sản; Tổng tài sản; TTS; Total Assets | Mã 270 |
| `no_phai_tra` | Nợ phải trả | Tổng nợ; Nợ phải trả; Total Liabilities | Mã 300 |
| `von_chu_so_huu` | Vốn chủ sở hữu | VCSH; Vốn chủ; Equity; Total Equity | Mã 400 |
| `hang_ton_kho` | Hàng tồn kho | Tồn kho; Hàng tồn kho thuần; Inventory | Mã 140 |

- **Đẳng thức kiểm định bắt buộc (12/12 cặp mã–năm):** `tong_tai_san == no_phai_tra + von_chu_so_huu`.
- **Tên tệp PDF cục bộ thống nhất:** `{MA}_{NAM}_BCTC_HN_KT.pdf` (vd. `MWG_2023_BCTC_HN_KT.pdf`), ghi vào cột mới `tep_pdf_cuc_bo` trong `nguon.csv`.
- **Đơn vị thống nhất:** `dong` ở cả `danh_muc.csv`, `so_lieu.csv`, `nguon.csv`.

### 2.2. Đầu ra của `src/hieu_cau/` (Đức Anh → Hoan)

```json
{
  "phien_ban_mau": "nlp-v2.0",
  "che_do": "qlora_local",
  "cau_hoi_goc": "ROE của mã đó năm 2025 là bao nhiêu?",
  "cau_hoi_viet_lai": "ROE của DGW năm 2025 là bao nhiêu?",
  "trang_thai": "san_sang",
  "truong_can_lam_ro": [],
  "thong_diep": null,
  "don_vi_hien_thi": "ty_dong",
  "pham_vi_su_dung": {
    "ma": ["DGW"],
    "nam": [2025],
    "chi_tieu": ["loi_nhuan_sau_thue", "von_chu_so_huu"]
  },
  "pandas_code": "def solve(df):\n    sub = df[(df['ma'] == 'DGW') & (df['nam'] == 2025)]\n    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n    piv['roe_pct'] = piv.apply(lambda r: (r['loi_nhuan_sau_thue'] / r['von_chu_so_huu'] * 100) if r['von_chu_so_huu'] > 0 else None, axis=1)\n    return piv[['ma', 'nam', 'loi_nhuan_sau_thue', 'von_chu_so_huu', 'roe_pct']]",
  "yeu_cau": null
}
```

- Khi `che_do == "rule"` (`M0`): trả `yeu_cau` theo định dạng `huong-de-xuat-0.1` cũ.
- Khi `trang_thai in {"can_hoi_lai", "ngoai_pham_vi"}`: `pandas_code = null`, `thong_diep` ghi rõ câu hỏi làm rõ hoặc lý do từ chối.

### 2.3. Quy ước hậu tố cột kết quả (đồng bộ giữa UI của Hưởng & Phiếu của Hưng)
- `*_dong`: tiền theo đồng → hiển thị quy đổi theo `don_vi_hien_thi` (`dong`, `trieu_dong`, `ty_dong`), làm tròn **2 chữ số thập phân** (trừ `dong` là số nguyên).
- `*_pct`: tỷ lệ phần trăm đã nhân 100 (`19.88` → `19,88%`).
- `*_diem_pct`: chênh lệch điểm phần trăm (`-0.64` → `−0,64 đpt`).
- `*_lan`: hệ số lần (`1.45` → `1,45 lần`).

### 2.4. Trường bổ sung trong phản hồi của `src/tinh_so/` (Hoan → Hưởng & Hưng)
Giữ nguyên toàn bộ trường trong `mau_ban_giao.md`, bổ sung 5 trường tùy chọn: `che_do_nlp`, `cau_hoi_viet_lai`, `pandas_code`, `so_vong_sua`, `thoi_gian_ms`.

---

## 3. Tiến trình tổng thể 7 ngày (Mốc bàn giao 22:00 hằng ngày)

| Ngày | Mốc bàn giao bắt buộc cuối ngày | Đức | Đức Anh | Hoan | Hưởng | Hưng |
|---|---|---|---|---|---|---|
| **Ngày 1** | Vá sạch lỗi cũ, dọn tên PDF, có bản nháp VLM `v2` | Code `extract_bctc.py` → xuất `so_lieu_draft.csv` + ảnh PNG CĐKT cho Hưng. | Vá 5 bug `doc_cau_hoi.py`, thêm `__init__.py`, chốt prompt v2. | Sửa `du_lieu.py`, `tra_loi.py` nạp động `danh_muc.csv`; cập nhật `.gitignore`. | Vá session + `Lock` ở `man_hinh.py`, lưu lịch sử 4 lượt, sửa gợi ý `MINH_HOA_v1`. | Đổi tên 12 PDF, tạo `lich_su_cap_nhat.md`, vá đơn vị/làm tròn `src/phieu/`, xóa phiếu trùng. |
| **Ngày 2** | Chốt `data/v2` (96 ô), xong Sandbox, Retriever, Rewriter | Chấm Ablation VLM xuất `vlm_extraction_eval.csv`; chuẩn bị nguồn ConvFinQA/DataBench train. | Code `viet_lai_cau.py` (ConvFinQA) + `retriever.py` (FinQA Embedding & Abstention). | Code `sandbox_pandas.py` + `test_sandbox.py` → bàn giao Đức lọc data train. | Code `danh_gia/external_eval.py` nạp **DataBench Lite** & **ConvFinQA `dev`** + metric PA/EA. | Kiểm tay 100% 48 ô mới từ bản nháp VLM → chốt `data/v2/so_lieu.csv` & `nguon.csv`. |
| **Ngày 3** | Có tập Train sạch, chạy xong QLoRA run 1, xong M3 & Phiếu v2 | Chạy `tao_du_lieu_sft.py` (lọc AST + Dedup) → giao `sft_sample_50.jsonl` cho Hưng; chạy QLoRA Colab/Kaggle. | Code `sinh_pandas.py` (`M1 Direct CoT`, `M3 LLM API`, `sua_code_pandas`) + `bo_dinh_tuyen.py`. | Code **Self-Correction Loop (2 vòng)** + **Provenance Auto-Tracker** + `xu_ly_cau_hoi_v2()`. | Nâng cấp UI v2 (`index.html`, `app.js`): chọn mode NLP, `v1/v2`, hiện Rewritten Query & mã Pandas. | Audit 50 mẫu SFT ghi `sft_audit_log.csv`; nâng cấp Phiếu HTML v2 + `verify_commentary_numbers()`. |
| **Ngày 4** | Xong QLoRA offline, ghép đủ 5 chế độ, chốt Golden Test 100 | Chấm Base 3B vs QLoRA 3B trên Val, đẩy HF Hub + xuất GGUF Q4_K_M; chạy `kiem_tra_ro_ri.py` với Test 100. | Nối `qlora_local` (Ollama) vào `sinh_pandas.py`, test đủ 5 chế độ + viết `test_nlp_v2.py`. | Ghép đủ 5 chế độ (`M0–M4, Hybrid`) + hoàn thiện `scripts/run_eval.py`. | Chốt **Golden Test 100 câu** (chạy sandbox kiểm đáp án vàng) + khóa riêng **24 câu kín**. | Viết `scripts/ve_bieu_do.py` sẵn 4 khung biểu đồ + dựng khung `README.md` & `bao_cao.md`. |
| **Ngày 5** | Hoàn tất 100% số đo thực nghiệm thật | Chạy/hỗ trợ eval `M4 QLoRA 3B`, xuất biểu đồ Train/Val Loss & bảng VLM Extraction. | Rà lỗi parser nếu có (không sửa đề test), ghi nhận độ trễ từng tầng. | Chạy trọn `scripts/run_eval.py` (DataBench Lite, ConvFinQA, VN-BCTC 100 câu, Robustness, Multi-turn). | Chấm **24 câu kín** (`danh_gia/ket_qua.csv`), tổng hợp bảng PA, EA, Hallucination, Abstention F1. | Chạy `scripts/ve_bieu_do.py` xuất **4 biểu đồ 300 DPI** + xuất bộ phiếu thật mới trên `v2`. |
| **Ngày 6** | Xong Error Taxonomy, Dùng thử 2 người, Báo cáo & Slide | Họp Error Taxonomy (1h) + gửi Hưng nội dung mục Document-AI & QLoRA. | Họp Error Taxonomy (1h) + gửi Hưng nội dung mục Rewriter, Retriever & Hybrid Router. | Họp Error Taxonomy (1h) + gửi Hưng nội dung mục AST Sandbox & Self-Correction. | Tổ chức **dùng thử 2 người** (crossover) xuất `dung_thu_nguoi_dung.csv` + gửi mục Thực nghiệm. | Chủ trì tổng hợp **Error Taxonomy (30–50 lỗi)** + hoàn thiện `README.md`, `bao_cao.md`, `slide.pdf`, kịch bản 9p. |
| **Ngày 7** | Nghiệm thu máy thứ hai & Diễn tập 9–10 phút | Kiểm demo QLoRA GGUF offline + luyện phản biện QLoRA/VLM. | Kiểm demo câu đa lượt/code-switching so sánh M0 vs M4. | Cài mới sạch từ `README.md` trên máy 2, chạy pass 100% unit test & `run_eval.py`. | Kiểm UI, bảng điểm 24 câu & bằng chứng dùng thử trên máy 2. | Điều phối diễn tập 9–10 phút toàn đội + luyện trả lời 5 câu vấn đáp. |

---

## 4. Nhiệm vụ chi tiết — Trịnh Minh Đức (24022298)
**Vai trò:** Document-AI, Data Distillation Engine & Fine-tune QLoRA  
**Tệp được sửa:** `src/doc_ai/`, `src/training/`, `notebooks/`, `data/v2/*_draft.csv`, `data/vlm_extraction_eval.csv`, `data/sft_sample_50.jsonl`

### 4.1. Document-AI trích xuất 12 PDF Scan + Constraint Re-prompting (Ngày 1–2 · ~6 giờ)
**Giải thích kỹ thuật:** 12/12 BCTC kiểm toán trong `data/BCTC_raw_pdf/` là ảnh scan có `0 ký tự text` ở các trang bảng tài chính (đã xác minh bằng `pymupdf`). Thay vì dùng parser text sẽ ra rỗng, cần pipeline Vision-Language Model kết hợp **kiểm chứng bất biến kế toán** (khi sai tổng tài sản, hệ thống tự gửi ảnh hỏi lại thay vì chấp nhận con số sai).

**Cách thực hiện trong `src/doc_ai/extract_bctc.py`:**
1. Dùng `pymupdf` (`fitz`) mở từng PDF, render các trang bảng tài chính (CĐKT trang 6–8, BCKQKD trang 9–11, BCLCTT trang 10–12) ở `dpi=200` sang PNG lưu vào `data/tmp_pages/`.
2. Gọi `google.genai` (`gemini-2.5-flash`, `temperature=0.0`, `response_mime_type="application/json"`) trích mảng đối tượng `{ma_so, ten_dong_goc, gia_tri_text, gia_tri_so, don_vi, cot_nam}`.
   - Prompt bắt buộc nêu rõ: *"Số đặt trong ngoặc đơn `(42.388.528.779)` là số âm `-42388528779`. Phân biệt Mã 60 (LNST toàn doanh nghiệp hợp nhất) với Mã 61 (LNST cổ đông công ty mẹ)."*
3. Chuẩn hóa tên dòng kế toán biến thiên giữa EY/PwC/KPMG về 8 `ma_chuan` bằng đối chiếu `ma_so` Thông tư 200 kết hợp cosine similarity (`sentence_transformers`: `intfloat/multilingual-e5-small`) với `ten_goi_khac` trong `data/danh_muc.csv`.
4. **Vòng kiểm chứng ràng buộc kế toán (tối đa 1 vòng re-prompt):**
   - Kiểm tra 3 điều kiện cho từng `(ma_ck, nam)`: (a) `tong_tai_san == no_phai_tra + von_chu_so_huu`, (b) `doanh_thu_thuan >= 0` và `tong_tai_san > 0`, (c) `gia_tri_text` có dấu ngoặc `(...)` ⇒ `gia_tri_so < 0`.
   - Nếu lệch, gọi lại VLM kèm thông báo lỗi lệch bao nhiêu đồng để đọc lại đúng mã số bị sai.
5. **Bàn giao & đánh giá:**
   - Cuối Ngày 1 xuất `data/v2/so_lieu_draft.csv`, `data/v2/nguon_draft.csv` và gửi 12 ảnh PNG trang CĐKT cho **Hưng** đối chiếu tay.
   - Chiều Ngày 2, khi Hưng chốt `data/v2/so_lieu.csv` chuẩn 96 ô, chạy so sánh đầu ra *VLM Zero-shot* vs *VLM + Constraint Re-prompt* ghi vào `data/vlm_extraction_eval.csv` với 3 cột: **Cell Exact Match (%)**, **Sign Accuracy (%)**, **Accounting Identity Pass Rate (%)**.

### 4.2. Data Distillation, Execution-Verified Rejection Sampling & Leakage Guard (Ngày 2–3 · ~6 giờ)
**Giải thích kỹ thuật:** Áp dụng đúng kỹ thuật *Rejection Sampling* của các đội điểm cao tại SemEval-2025 Task 8 và track SFT của ViNumQA (VLSP 2025): mọi mẫu code Pandas sinh bởi Teacher LLM đều phải chạy kiểm chứng thật trong AST Sandbox trước khi vào tập train để loại sạch lỗi cú pháp và ảo giác.

**Cách thực hiện trong `src/training/tao_du_lieu_sft.py` và `src/training/kiem_tra_ro_ri.py`:**
1. **Nguồn Public (~350–450 mẫu):** Tải split **`train`** (tuyệt đối không đụng `dev`/`test`) của **ConvFinQA** và **DataBench** từ HuggingFace; chuẩn hóa sang định dạng ChatML + JSON Contract v2 (`def solve(df):`).
2. **Nguồn Tiếng Việt BCTC (`v2`, ~900–1.050 mẫu):** Sinh phân tầng đủ 7 nhóm:
   - 15% tra cứu đơn/đa chỉ tiêu/đa năm; 15% so sánh 2–4 mã & xếp hạng/Top-k; 20% công thức `v2` (`ROE`, `ROA`, `Nợ/VCSH`, `tồn kho/TTS`, `biên gộp`, `biên LNST`, `CFO/LNST`, `tăng trưởng YoY`); 15% lọc nhiều điều kiện & ngưỡng động; 15% hội thoại 2–4 lượt kiểu ConvFinQA; 10% tiếng Việt không dấu/viết tắt/code-switching Anh–Việt; **10–15% ca từ chối (`can_hoi_lai` / `ngoai_pham_vi`)**.
3. **Bộ lọc 1 (Execution-Verified Rejection Sampling):** Với mọi mẫu `trang_thai == "san_sang"`, gọi `sandbox_pandas.py` của Hoan chạy trực tiếp trên `data/v2/so_lieu.csv`. Loại bỏ mọi mẫu lỗi cú pháp, vi phạm AST, lỗi runtime, hoặc trả `NaN`/rỗng bất thường. Ghi log số lượng `sinh thô -> bị loại -> giữ lại`.
4. **Bộ lọc 2 (Semantic Deduplication & Leakage Guard):** Dùng `intfloat/multilingual-e5-small` tính cosine similarity giữa các câu hỏi train, loại bỏ mẫu trùng lặp gần giống (`sim > 0.92`). Sang Ngày 4, chạy `kiem_tra_ro_ri.py` giữa `train_sft.jsonl` và `danh_gia/golden_test_100.json` của Hưởng, xác nhận không có câu rò rỉ (`max_sim < 0.85`).
5. Chia `train_sft.jsonl` (90%) / `val_sft.jsonl` (10%) theo **nhóm hội thoại** (cả 1 chuỗi hội thoại nằm trọn trong train hoặc val). Xuất 50 mẫu ngẫu nhiên ra `data/sft_sample_50.jsonl` giao **Hưng** audit.

### 4.3. Fine-tune QLoRA `Qwen2.5-Coder-3B` trên Colab/Kaggle & Export GGUF (Ngày 3–4 · ~9 giờ)
**Giải thích kỹ thuật:** Dùng QLoRA 4-bit NF4 trên mô hình `Qwen2.5-Coder-3B-Instruct` (mạnh cả tiếng Việt lẫn Python/Pandas) và bắt buộc dùng **Response-Only Loss** (chỉ tính loss trên token phần `assistant` JSON, không tính loss lên system prompt lặp lại) giúp tăng mạnh *Valid JSON Rate* và *Program Accuracy*.

**Cách thực hiện trong `notebooks/finetune_qwen25_coder_3b_qlora.ipynb`:**
1. **GPU:** Kaggle Free (`GPU T4 x2` hoặc `P100 16GB`) hoặc Google Colab Free (`T4 15GB`).
2. **Thư viện:** Dùng `unsloth` trên T4 (tiết kiệm ~60% VRAM, nhanh gấp 2×); nếu chạy Kaggle P100 thì dùng `transformers + peft + bitsandbytes + trl`.
3. **Cấu hình chuẩn không OOM trên 16 GB VRAM:**
   ```python
   BASE_MODEL = "Qwen/Qwen2.5-Coder-3B-Instruct"
   # Quantization: 4-bit NF4, bnb_4bit_compute_dtype = torch.float16
   # LoRA: r=16, lora_alpha=32, lora_dropout=0.05
   # target_modules = ["q_proj","k_proj","v_proj","o_proj","gate_proj","up_proj","down_proj"]
   # Response-Only Loss: train_on_responses_only (Unsloth) hoặc DataCollatorForCompletionOnlyLM (TRL)
   # max_seq_length = 1536, per_device_train_batch_size = 2, gradient_accumulation_steps = 8
   # learning_rate = 2e-4, lr_scheduler_type = "cosine", warmup_ratio = 0.05
   # num_train_epochs = 3, optim = "paged_adamw_8bit", fp16 = True, bf16 = False, seed = 42
   ```
   - Thời gian chạy thực tế: **~25–40 phút** trên 1 GPU T4 cho ~1.300 mẫu.
4. **Đánh giá Val & Lưu mô hình:**
   - Lưu ảnh biểu đồ **Train Loss vs. Val Loss** (300 DPI) gửi Hưng.
   - Chạy so sánh trên `val_sft.jsonl`: **Base `Qwen2.5-Coder-3B` (Zero-shot)** vs **QLoRA Epoch 1 / 2 / 3** trên 3 chỉ số (*Valid JSON Rate*, *AST Pass Rate*, *Val Execution Accuracy*), chọn checkpoint tốt nhất.
   - Đẩy LoRA adapter (~70 MB) lên HuggingFace Hub.
   - Export **GGUF Q4_K_M (~2 GB)** + file `Modelfile` chạy bằng Ollama (`ollama create vnfin-3b -f Modelfile`), kiểm thử tốc độ suy luận trên laptop (CPU RAM 8–16 GB) và bàn giao tên model cho **Đức Anh**.

**Lưu ý kỹ thuật cho Đức:**
- Tuyệt đối đặt `fp16=True, bf16=False` trên T4/P100 (bật `bf16` sẽ crash hoặc lỗi NaN loss).
- Khi chạy đánh giá Val/Test bắt buộc đặt `temperature=0.0, do_sample=False`.
- Không sửa trực tiếp `data/v2/so_lieu.csv` sau khi Hưng đã khóa bản chuẩn.

**Checklist bàn giao của Đức:**
- [ ] `data/vlm_extraction_eval.csv` có đủ kết quả Zero-shot vs Constraint Re-prompt.
- [ ] `train_sft.jsonl` & `val_sft.jsonl` đạt 100% AST pass, đã loại trùng và kiểm 0% leakage với Golden Test 100 câu.
- [ ] Model QLoRA vượt rõ rệt Base 3B trên Val Set (Valid JSON ≥ 98%), có link HF Hub và bản GGUF chạy được trên Ollama.

---

## 5. Nhiệm vụ chi tiết — Lê Đức Anh (24022250)
**Vai trò:** Kiến trúc suy luận NLP (`ConvFinQA Rewriter`, `FinQA Retriever`, `Text-to-Pandas`, `Hybrid Router`)  
**Tệp được sửa:** Toàn bộ thư mục `src/hieu_cau/`

### 5.1. Vá 5 lỗi của Baseline `doc_cau_hoi.py` (`M0`, Ngày 1 · ~2,5 giờ)
**Giải thích kỹ thuật:** `doc_cau_hoi.py` vừa là Baseline `M0` để so sánh Ablation, vừa là nhánh chạy nhanh (`< 5ms`) trong Hybrid Router. Cần vá các lỗi làm sập giao diện và trả sai âm thầm mà không làm vỡ 20 câu [cau_thu.csv](file:///d:/Code_VSCODE_Python/BTL_HKI_2627_UET/ai-financial-data-assistant/src/hieu_cau/cau_thu.csv).

**Cách thực hiện:**
1. Tạo `src/hieu_cau/__init__.py` để `python -m unittest discover -s src` tự động phát hiện toàn bộ 14 test cũ.
2. Sửa lỗi chữ `"không"` tại [doc_cau_hoi.py](file:///d:/Code_VSCODE_Python/BTL_HKI_2627_UET/ai-financial-data-assistant/src/hieu_cau/doc_cau_hoi.py#L159-L160): chỉ chặn phủ định trước vị từ (`không dương`, `không âm`, `không tăng`, `không giảm`), không chặn câu hỏi đuôi tiếng Việt (`...âm không?`, `...hay không?`).
3. Bổ sung `BCTC, HDKD, HOSE, HNX, VCSH, TTS, HTK, ROE, ROA, KPMG, PWC, EY` vào `VIET_TAT_HOP_LE` ([doc_cau_hoi.py](file:///d:/Code_VSCODE_Python/BTL_HKI_2627_UET/ai-financial-data-assistant/src/hieu_cau/doc_cau_hoi.py#L24)) để không nhận nhầm là mã chứng khoán lạ.
4. Đọc động `CONG_TY_TEN_GOI_KHAC` và `CHI_TIEU` từ `data/danh_muc.csv` (hỗ trợ `"tiền thuần từ hđkd"` và 4 chỉ tiêu CĐKT mới).
5. Chặn *Silent Failure* ở nhánh `else: operation = 'tra_cuu'` ([doc_cau_hoi.py](file:///d:/Code_VSCODE_Python/BTL_HKI_2627_UET/ai-financial-data-assistant/src/hieu_cau/doc_cau_hoi.py#L252-L253)): nếu câu có dấu hiệu lọc/xếp hạng (`top`, `cao nhất`, `thấp nhất`, `âm`, `dương`, `>`, `<`) mà chưa khớp rule → trả `can_hoi_lai` thay vì âm thầm trả `tra_cuu`.

### 5.2. ConvFinQA Multi-turn Query Rewriter (`src/hieu_cau/viet_lai_cau.py`, Ngày 2 · ~3,5 giờ)
**Giải thích kỹ thuật:** Trong **ConvFinQA (EMNLP 2022)**, độ chính xác sụt mạnh ở lượt 2–4 do đại từ tham chiếu và tỉnh lược (*“mã đó”*, *“công ty đứng đầu vừa rồi”*, *“còn năm 2024?”*). Tách riêng bước viết lại câu thành câu hỏi độc lập giúp tầng sinh Pandas phía sau xử lý đồng nhất như câu đơn lẻ.

**Cách thực hiện:**
1. Nhận `(cau_hoi, ma_dang_chon, lich_su, bat_dau_lai)`, trong đó `lich_su` chứa tối đa 4 lượt gần nhất (`{cau_hoi_viet_lai, ma_da_xet, ma_ket_qua, nam, chi_tieu, tom_tat_bang}`).
2. Nếu `bat_dau_lai=True` hoặc câu đã có đủ mã/năm/chỉ tiêu độc lập và không chứa đại từ tham chiếu → giữ nguyên câu gốc (không tốn lệnh gọi model).
3. Nếu câu có đại từ/tỉnh lược nhưng `lich_su` rỗng → trả ngay `trang_thai = "can_hoi_lai"`, không tự bịa ngữ cảnh.
4. Nếu có lịch sử hợp lệ → gọi LLM/QLoRA viết lại thành 1 câu tiếng Việt hoàn chỉnh, bảo toàn đúng ý định, danh sách mã đã lọc hoặc toàn bộ danh sách đang xét tùy ngữ cảnh.

### 5.3. FinQA Semantic Schema Retriever & Abstention Filter (`src/hieu_cau/retriever.py`, Ngày 2 · ~5 giờ)
**Giải thích kỹ thuật:** Áp dụng tầng **Retriever của FinQANet (FinQA · EMNLP 2021)** bằng Bi-Encoder đa ngữ (`intfloat/multilingual-e5-small`, ~118 MB, chạy CPU `< 15ms`/câu) nhằm ánh xạ câu hỏi không dấu / code-switching Anh–Việt vào đúng chỉ tiêu trong `danh_muc.csv`, đồng thời chặn sớm câu ngoài phạm vi để tăng **Abstention F1**.

**Cách thực hiện:**
1. Lúc khởi tạo, nạp `data/danh_muc.csv`, tạo đoạn mô tả giàu ngữ nghĩa cho từng chỉ tiêu (tên chuẩn + alias + chỉ số dẫn xuất liên quan như `ROE -> loi_nhuan_sau_thue, von_chu_so_huu`; `ROA -> loi_nhuan_sau_thue, tong_tai_san`; `biên gộp -> loi_nhuan_gop, doanh_thu_thuan`) rồi mã hóa sẵn thành ma trận embedding chuẩn hóa L2.
2. Khi nhận `cau_hoi_viet_lai`, tính cosine similarity để trả về Top-k chỉ tiêu liên quan nhất (`chi_tieu_lien_quan`) kèm điểm số.
3. Xây dựng bộ **Prototype Embeddings cho Out-of-Scope** (`EPS, P/E, P/B, EBITDA, báo cáo quý, bán niên, riêng lẻ, giá cổ phiếu, khuyến nghị mua bán`) + quy tắc bắt mơ hồ (`"lãi"` đứng riêng không có `"gộp"`, `"ròng"`, `"sau thuế"`, `"biên"`). Tinh chỉnh ngưỡng `tau` trên `val_sft.jsonl` ở Ngày 4.

### 5.4. Text-to-Pandas Generator & Hybrid Router (`sinh_pandas.py`, `bo_dinh_tuyen.py`, Ngày 3–4 · ~10 giờ)
**Giải thích kỹ thuật:** Áp dụng **Text-to-Pandas (SemEval-2025 Task 8)** và **ViNumQA (VLSP 2025)** tách biệt suy luận ngôn ngữ khỏi tính toán số học, kết hợp **Hybrid Routing** để cân bằng giữa độ trễ và độ chính xác.

**Cách thực hiện:**
1. **`src/hieu_cau/sinh_pandas.py`:** Cài 4 backend thống nhất với `temperature = 0.0` khi đánh giá:
   - `direct_cot` (**M1 — chỉ dùng cho Ablation**): truyền thẳng bảng CSV vào prompt, yêu cầu LLM tự tính nhẩm ra kết quả cuối để đo **Hallucination Rate**.
   - `llm_api` (**M2/M3**): gọi Gemini API (`google.genai`) hoặc OpenAI-compatible API, đưa Top-k schema từ `retriever.py` + 5 ví dụ Few-shot chuẩn (tra cứu, ROE/biên gộp, lọc 2 điều kiện, đồng hạng `rank(method='min')`, và 1 ví dụ `can_hoi_lai`) → trả JSON theo Contract v2.
   - `qlora_local` (**M4**): gọi model QLoRA `Qwen2.5-Coder-3B` GGUF của Đức qua Ollama HTTP API (`http://127.0.0.1:11434/api/chat`) dùng đúng định dạng prompt huấn luyện.
   - Cài hàm `_trich_json(raw_text)` dọn sạch thẻ ```` ```json ```` và xác thực đủ khóa bắt buộc.
   - Cài hàm `sua_code_pandas(cau_hoi, code_cu, thong_bao_loi, schema_info)` để Hoan gọi khi vòng Self-Correction kích hoạt.
2. **`src/hieu_cau/bo_dinh_tuyen.py`:** Hỗ trợ `che_do in {"rule", "direct_cot", "llm_api", "qlora_local", "hybrid"}`. Ở chế độ `hybrid`: chạy `viet_lai_cau` → `retriever` (nếu phát hiện ngoài phạm vi/mơ hồ thì trả Abstention ngay) → nếu khớp chắc chắn câu đơn giản của `M0` thì trả bằng `M0` (`< 5ms`); ngược lại chuyển sang `qlora_local` (tự dự phòng sang `llm_api` nếu Ollama chưa bật).
3. Viết `src/hieu_cau/test_nlp_v2.py` kiểm thử Query Rewriter, Retriever (có dấu, không dấu, code-switching), parser JSON và Abstention.

**Lưu ý kỹ thuật cho Đức Anh:**
- System prompt của `M4 (qlora_local)` phải **khớp nguyên văn từng ký tự** với system prompt trong `train_sft.jsonl` của Đức để model đạt hiệu năng cao nhất.
- Khi gọi Ollama ở `M4`, đặt `"format": "json"` và `"options": {"temperature": 0, "seed": 42}`.

**Checklist bàn giao của Đức Anh:**
- [ ] 14 test cũ + 20 câu `cau_thu.csv` pass 100%, không còn 5 lỗi của `M0`.
- [ ] `retriever.py` nhận diện chính xác câu không dấu & code-switching Anh–Việt, độ trễ `< 30ms` trên CPU.
- [ ] Cả 5 chế độ (`rule, direct_cot, llm_api, qlora_local, hybrid`) trả đúng JSON Contract v2 và hỗ trợ `sua_code_pandas()`.

---

## 6. Nhiệm vụ chi tiết — Nguyễn Tiến Hoan (24022334)
**Vai trò:** AST Security Sandbox, Execution-Feedback Self-Correction, Provenance Auto-Tracker & Hạ tầng Thực nghiệm  
**Tệp được sửa:** `src/tinh_so/`, `scripts/run_eval.py`, `requirements.txt`, `requirements-train.txt`, `.gitignore`

### 6.1. Nạp động `v1/v2` & Chuẩn hóa môi trường (Ngày 1 · ~1,5 giờ)
1. Cập nhật [du_lieu.py](file:///d:/Code_VSCODE_Python/BTL_HKI_2627_UET/ai-financial-data-assistant/src/tinh_so/du_lieu.py) và [tra_loi.py](file:///d:/Code_VSCODE_Python/BTL_HKI_2627_UET/ai-financial-data-assistant/src/tinh_so/tra_loi.py): đọc tập `CHI_TIEU` động từ `data/danh_muc.csv` (mặc định giữ 4 chỉ tiêu khi chạy `v1` để 40 test cũ pass 100%).
2. Cập nhật `.gitignore` (chặn `*.gguf`, `*.safetensors`, `*.bin`, `data/tmp_pages/`, `outputs/`, `wandb/`).
3. Tách rõ `requirements.txt` (thư viện chạy web app + `sentence-transformers` + `google-genai`) và `requirements-train.txt` (thư viện eval/train: `datasets`, `matplotlib`, `pymupdf`, `peft`, `trl`, `bitsandbytes`).

### 6.2. AST Security Sandbox Executor (`src/tinh_so/sandbox_pandas.py`, Ngày 2 · ~6 giờ)
**Giải thích kỹ thuật:** Tuyệt đối không dùng `exec()` trực tiếp trên code do LLM sinh ra vì rủi ro tấn công *Code Injection* (đọc tệp hệ thống, chạy lệnh shell). Cần kiểm duyệt tĩnh cây cú pháp AST trước khi thực thi và giới hạn thời gian chạy trên Windows.

**Cách thực hiện (bàn giao ngay cuối Ngày 2 để Đức dùng lọc dữ liệu train SFT):**
1. **Lớp 1 — AST Static Validator (`kiem_tra_ast(code_str)`):**
   - Dùng `ast.parse(code_str)` và duyệt toàn bộ bằng `ast.walk(tree)`:
     - Chặn `ast.Import`, `ast.ImportFrom`, `ast.Global`, `ast.Nonlocal`, `ast.Delete`, `ast.With`, `ast.AsyncWith`.
     - Chặn mọi thuộc tính bắt đầu bằng `_` (`isinstance(node, ast.Attribute) and node.attr.startswith("_")`) để cắt đứt đường leo thang `__class__.__base__.__subclasses__()`.
     - Chặn tên cấm: `exec, eval, compile, open, __import__, getattr, setattr, delattr, globals, locals, vars, dir, input, breakpoint, os, sys, subprocess, pathlib, shutil`.
     - Bắt buộc tồn tại đúng 1 hàm `def solve(df):`.
2. **Lớp 2 — Restricted Globals & Timeout Windows:**
   - Cấp `safe_globals = {"__builtins__": SAFE_BUILTINS, "pd": pd, "np": np, "math": math}` (chỉ chứa hàm thuần: `abs, min, max, sum, len, round, sorted, list, dict, set, tuple, int, float, str, bool, range, enumerate, zip, any, all, isinstance`).
   - Luôn truyền `df.copy(deep=True)` vào `solve(...)`.
   - **Chú ý Windows:** Không dùng `signal.SIGALRM` (không tồn tại trên Windows); dùng `concurrent.futures.ThreadPoolExecutor` / tiến trình phụ có `timeout=3.0` giây để chặn vòng lặp vô hạn.
3. **Lớp 3 — Chuẩn hóa đầu ra & NaN/Inf Guard:**
   - Chuyển `DataFrame / Series / dict / scalar` sang `list[dict]`, ép `numpy` scalar thành `int/float` Python, chuyển `NaN`/`Inf` thành `None` để `json.dumps(..., allow_nan=False)` luôn hợp lệ.
4. Viết `src/tinh_so/test_sandbox.py` kiểm thử tối thiểu 8 payload tấn công (`import os`, `__import__('os')`, `open(...)`, `().__class__.__base__.__subclasses__()`, `eval(...)`, vòng lặp vô hạn, ghi đè `df` gốc).

### 6.3. Provenance Auto-Tracker & Self-Correction Loop (`src/tinh_so/ket_noi.py`, Ngày 3 · ~6 giờ)
**Giải thích kỹ thuật:** Kết hợp **SemEval-2025 Task 8 (Execution-Feedback Loop)** với thế mạnh truy vết nguồn PDF của nhóm: khi code sinh ra lỗi runtime/cột, hệ thống tự gửi traceback quay lại mô hình sửa tối đa 2 vòng; khi chạy xong, tự động truy ngược mọi ô dữ liệu đã dùng để gắn `ma_nguon`.

**Cách thực hiện:**
1. **`truy_vet_nguon(so_lieu, nguon, pham_vi_su_dung, bang, pandas_code)`:**
   - Tổng hợp tập `(ma, nam, chi_tieu)` từ `pham_vi_su_dung` kết hợp tên mã/năm xuất hiện trong `bang` và AST code → lọc chính xác `so_lieu_da_dung`, nối sang `nguon.csv` qua `ma_nguon`, tính `do_phu = {"du": ..., "tong": ...}` và danh sách `thieu_du_lieu`.
2. **`xu_ly_cau_hoi_v2(...)`:**
   - Gọi `bo_dinh_tuyen.py` của Đức Anh. Nếu `che_do == "rule"`, gọi luồng cũ `tra_loi()`.
   - Nếu có `pandas_code`: thực thi qua `sandbox_pandas.py`. Nếu lỗi (`SecurityError`, `SyntaxError`, `KeyError`, `TypeError`, `ZeroDivisionError`), gửi `{loi, cot_hop_le, chi_tieu_hop_le, ma_hop_le}` gọi `sua_code_pandas()` tối đa **2 vòng**.
   - Ghi đủ 5 trường mới (`che_do_nlp`, `cau_hoi_viet_lai`, `pandas_code`, `so_vong_sua`, `thoi_gian_ms`) vào phản hồi chuẩn.

### 6.4. Script thực nghiệm tái lập `scripts/run_eval.py` & Kiểm tra máy thứ hai (Ngày 4–5 & 7 · ~7,5 giờ)
1. Xây CLI `scripts/run_eval.py` chạy thống nhất mọi bộ đánh giá với `seed = 42`, xuất cả bảng tổng hợp CSV lẫn file JSONL dự đoán chi tiết từng câu (để Hưng & nhóm làm Error Taxonomy):
   ```powershell
   python scripts/run_eval.py --suite vn_bctc --modes rule,direct_cot,llm_api,qlora_local,hybrid --seed 42 --out danh_gia/ket_qua_ablation.csv
   python scripts/run_eval.py --suite databench_lite --limit 250 --modes llm_api,qlora_local --seed 42 --out danh_gia/ket_qua_databench.csv
   python scripts/run_eval.py --suite convfinqa --limit 200 --modes llm_api,qlora_local --seed 42 --out danh_gia/ket_qua_convfinqa.csv
   ```
2. Ngày 7: trực tiếp cài đặt sạch trên **máy tính thứ hai** theo đúng `README.md`, chạy `python -m unittest discover -s src -v` và kiểm thử lại lệnh `run_eval.py`.

**Checklist bàn giao của Hoan:**
- [ ] 8/8 test tấn công bảo mật bị `sandbox_pandas.py` chặn sạch, timeout hoạt động trên Windows.
- [ ] Mọi câu hỏi tự do (`ROE`, `ROA`, `Top-2`, lọc đa ngưỡng) đều tự động trả đủ `so_lieu_da_dung` & `nguon` PDF.
- [ ] `scripts/run_eval.py` chạy trọn gói không lỗi, xuất đầy đủ CSV/JSONL với `seed = 42`.

---

## 7. Nhiệm vụ chi tiết — Nguyễn Tiến Hưởng (24022352)
**Vai trò:** Giao diện Web v2, Nghiên cứu & chạy Benchmark chuẩn (DataBench / ConvFinQA / VN-BCTC), 24 câu kín & Dùng thử người dùng  
**Tệp được sửa:** `app/`, `danh_gia/`

### 7.1. Vá lỗi đa phiên & Nâng cấp Web UI v2 (Ngày 1 & Ngày 3 · ~6 giờ)
1. **Sửa lỗi concurrency & lịch sử đa lượt (Ngày 1):**
   - Trong [man_hinh.py](file:///d:/Code_VSCODE_Python/BTL_HKI_2627_UET/ai-financial-data-assistant/app/man_hinh.py#L170-L171) và [phien_lam_viec.py](file:///d:/Code_VSCODE_Python/BTL_HKI_2627_UET/ai-financial-data-assistant/app/phien_lam_viec.py): thay đối tượng `PhienLamViec()` toàn cục bằng `dict[session_id, PhienLamViec]` có `threading.Lock()` (frontend tạo `session_id` trong `sessionStorage` gửi qua header `X-Session-Id`).
   - Lưu `lich_su_hoi_thoai` (4 lượt gần nhất gồm câu viết lại + tóm tắt bảng kết quả) để hỗ trợ ConvFinQA multi-turn.
   - Sửa câu gợi ý số 1 trên `MINH_HOA_v1` ([phien_lam_viec.py](file:///d:/Code_VSCODE_Python/BTL_HKI_2627_UET/ai-financial-data-assistant/app/phien_lam_viec.py#L45)) và sửa `tim_pdf_cuc_bo()` đọc thẳng cột `tep_pdf_cuc_bo` từ `nguon.csv`.
2. **Nâng cấp giao diện Web v2 (Ngày 3):**
   - Trong [index.html](file:///d:/Code_VSCODE_Python/BTL_HKI_2627_UET/ai-financial-data-assistant/app/static/index.html) & [app.js](file:///d:/Code_VSCODE_Python/BTL_HKI_2627_UET/ai-financial-data-assistant/app/static/app.js):
     - Thêm dropdown chọn **Chế độ NLP** (`Hybrid` · `QLoRA 3B Local` · `LLM Text-to-Pandas` · `Rule-based Baseline`) và mặc định nạp `v2`.
     - Hiển thị thẻ minh bạch trên kết quả: **Câu hỏi sau viết lại** (khi hỏi tiếp), **Mã Pandas thực thi**, badge `AST An toàn · Tự sửa: X vòng · Y ms`.
     - Định dạng bảng động theo quy ước hậu tố Mục 2.3 (`_dong`, `_pct`, `_diem_pct`, `_lan`) với **2 chữ số thập phân**, đồng nhất 100% với phiếu HTML.

### 7.2. Xây bộ nạp & thước đo cho 2 External Benchmarks (Ngày 2 & Ngày 5 · ~6 giờ)
**Giải thích kỹ thuật:** Đánh giá trên benchmark quốc tế công khai chứng minh pipeline Text-to-Pandas + Query Rewriter + QLoRA có khả năng tổng quát hóa ngoài miền 4 công ty Việt Nam.

**Cách thực hiện trong `danh_gia/external_eval.py`:**
1. **DataBench Lite (`SemEval-2025 Task 8`):**
   - Tải bằng `datasets.load_dataset("cardiffnlp/databench", name="qa", split="dev")`.
   - Lấy mẫu phân tầng cố định **250 câu (`seed=42`)** bao phủ đủ 5 kiểu đáp án (`boolean`, `number`, `category`, `list[category]`, `list[number]`).
   - Cài chuẩn **Relaxed Execution Accuracy (EA)**: chuẩn hóa chữ thường/khoảng trắng cho chuỗi, so sánh số thực với sai số tương đối `|pred - gold| / max(|gold|, 1e-9) <= 0.01`.
2. **ConvFinQA `dev` (`EMNLP 2022`):**
   - Tải tập `dev.json` chính thức từ GitHub/HuggingFace, chọn **60 chuỗi hội thoại đa lượt (~200 lượt hỏi, `seed=42`)** dài 2–4+ lượt.
   - Thống kê **EA tách riêng theo từng lượt (`Turn 1`, `Turn 2`, `Turn 3`, `Turn 4+`)** cho hai cấu hình *Có Query Rewriter* vs *Không có Query Rewriter*.

### 7.3. Golden Test 100 câu, 24 câu kín & Dùng thử 2 người (Ngày 4–6 · ~9 giờ)
**Giải thích kỹ thuật:** Áp dụng bộ chỉ số kép **PA + EA** của **ViNumQA (VLSP 2025)** kết hợp đo **Hallucination Rate**, **Abstention F1** và **Linguistic Robustness** tiếng Việt.

**Cách thực hiện:**
1. **Xây `danh_gia/golden_test_100.json` (Ngày 4):**
   - Gồm 20 câu công khai cũ + 80 câu mới tự biên soạn phủ đủ: tra cứu đa chỉ tiêu, công thức `v2` (`ROE`, `ROA`, `Nợ/VCSH`, `tồn kho/TTS`, `biên ròng`, `CFO/LNST`), Top-k, lọc đa ngưỡng, chuỗi hội thoại 3–4 lượt, ca mơ hồ/ngoài phạm vi, và nhóm **Linguistic Robustness** (15 câu không dấu + 15 câu code-switching Anh–Việt).
   - Chạy kiểm đáp án vàng bằng code Pandas độc lập trên `data/v2/so_lieu.csv`; gửi danh sách câu hỏi cho Đức chạy `kiem_tra_ro_ri.py` xác nhận 0% rò rỉ với tập train.
2. **Soạn & Chấm độc lập 24 câu kín (`danh_gia/ket_qua.csv`, Ngày 4–5):**
   - Tự soạn **24 câu giữ kín** (6 nhóm × 4 câu theo [cach_cham.md](file:///d:/Code_VSCODE_Python/BTL_HKI_2627_UET/ai-financial-data-assistant/danh_gia/cach_cham.md)), tuyệt đối không chia sẻ trước Ngày 5; bảo toàn nguyên kết quả lần chấm đầu.
3. **Tổng hợp đủ 5 thước đo chuẩn NLP trên 5 cấu hình (`M0–M4, Hybrid`):**
   - **PA (Program Accuracy):** Đúng thực thể, năm, chỉ tiêu và logic tính toán.
   - **EA (Execution Accuracy):** Đúng đáp án số trong sai số `<= 0,01%` và đúng danh sách mã.
   - **Hallucination Rate (%):** Tỷ lệ câu trả ra con số không có căn cứ / sai tính toán.
   - **Abstention F1:** Precision, Recall, F1 trên nhóm câu mơ hồ / thiếu số / ngoài phạm vi.
   - **Robustness & Latency (p50/p95 ms).**
4. **Dùng thử 2 người thật (Ngày 6):**
   - Thiết kế **crossover**: Người 1 làm tay Bài A → dùng app Bài B; Người 2 dùng app Bài A → làm tay Bài B.
   - Lưu đầy đủ thời gian (giây), độ đúng, chỗ lúng túng, nhận xét vào `danh_gia/dung_thu_nguoi_dung.csv` và bàn giao cho **Hưng**.

**Lưu ý kỹ thuật cho Hưởng:**
- Câu lỗi hệ thống, timeout hoặc JSON hỏng bắt buộc tính **0 điểm** trong tổng mẫu số (không loại khỏi mẫu số).
- Ghi nhận trung thực kết quả dùng thử kể cả nếu có lượt làm tay nhanh hơn.

**Checklist bàn giao của Hưởng:**
- [ ] Hai tab trình duyệt chạy song song không bị đè ngữ cảnh; UI hiển thị đủ Rewritten Query, mã Pandas, bảng động & nguồn PDF.
- [ ] Có đủ số liệu thật: `ket_qua_databench.csv`, `ket_qua_convfinqa.csv`, `ket_qua_ablation.csv`, `danh_gia/ket_qua.csv`, `dung_thu_nguoi_dung.csv`.

---

## 8. Nhiệm vụ chi tiết — Đỗ Duy Hưng (24022346)
**Vai trò:** Data QA (`data/`), Phiếu HTML v2 & Grounded NLG Verifier (`src/phieu/`), Biểu đồ, Error Taxonomy, Báo cáo & Slide (`ban_nop/`, `README.md`)  
**Tệp được sửa:** `src/phieu/`, `data/danh_muc.csv`, `data/v1/`, `data/v2/so_lieu.csv`, `data/v2/nguon.csv`, `data/lich_su_cap_nhat.md`, `data/sft_audit_log.csv`, `scripts/ve_bieu_do.py`, `ban_nop/`, `README.md`

### 8.1. Chuẩn hóa `data/`, Đối chiếu tay `data/v2/` & Audit tập Train SFT (Ngày 1–3 · ~5 giờ)
1. **Chuẩn hóa `data/v1/` (Ngày 1):**
   - Đổi tên sạch 12 tệp trong `data/BCTC_raw_pdf/` về `{MA}_{NAM}_BCTC_HN_KT.pdf` (xóa đuôi `.pdf.pdf` và tên DGW không khớp URL), bổ sung cột `tep_pdf_cuc_bo` vào `nguon.csv`, thống nhất `don_vi_chuan = dong`.
   - Cập nhật `data/danh_muc.csv` thêm 4 chỉ tiêu CĐKT (Mục 2.1).
   - Tạo `data/lich_su_cap_nhat.md` ghi hash SHA-256 của `v1`, `v2` và bản thử `MINH_HOA_v2`.
2. **Đối chiếu kiểm tay 100% 48 ô mới chốt `data/v2/` (Ngày 2):**
   - Nhận `so_lieu_draft.csv`, `nguon_draft.csv` và 12 ảnh PNG CĐKT từ Đức; kiểm bằng mắt toàn bộ 48 ô mới, xác nhận 12/12 cặp thỏa **đẳng thức `tong_tai_san == no_phai_tra + von_chu_so_huu`** → xuất bản chính thức `data/v2/so_lieu.csv` và `data/v2/nguon.csv` (96 ô).
3. **Human Audit 50 mẫu Train SFT (Ngày 3):**
   - Đọc kiểm tra 50 mẫu trong `data/sft_sample_50.jsonl` của Đức trên 3 tiêu chí: tiếng Việt tự nhiên, `pandas_code` đúng ý câu hỏi, nhãn `clarify`/`out_of_scope` hợp lý → ghi `data/sft_audit_log.csv` và tính tỷ lệ `% Clean Rate`.

### 8.2. Vá lỗi & Nâng cấp Phiếu HTML v2 + Grounded NLG Verifier (`src/phieu/`, Ngày 1 & Ngày 3 · ~5,5 giờ)
**Giải thích kỹ thuật:** Trong Financial NLP, phần sinh lời giải thích (*NLG Commentary*) rất dễ bị lệch đơn vị hoặc nhầm số so với bảng. Bổ sung hàm kiểm chứng số học tự động (`verify_commentary_numbers`) bảo đảm **0% NLG Hallucination** trên cả giao diện lẫn phiếu HTML.

**Cách thực hiện:**
1. **Vá lỗi đồng nhất (Ngày 1):**
   - Sửa [loi_nhan_xet.py](file:///d:/Code_VSCODE_Python/BTL_HKI_2627_UET/ai-financial-data-assistant/src/phieu/loi_nhan_xet.py) và [xuat_phieu.py](file:///d:/Code_VSCODE_Python/BTL_HKI_2627_UET/ai-financial-data-assistant/src/phieu/xuat_phieu.py) tôn trọng `don_vi_hien_thi` (`dong`, `trieu_dong`, `ty_dong`) và đồng bộ làm tròn **2 chữ số thập phân** với UI & [cach_cham.md](file:///d:/Code_VSCODE_Python/BTL_HKI_2627_UET/ai-financial-data-assistant/danh_gia/cach_cham.md) (giữ số đồng nguyên bản ở bảng *Số gốc* và JSON snapshot).
   - Xóa đường dẫn máy cá nhân ở [huong_dan.md](file:///d:/Code_VSCODE_Python/BTL_HKI_2627_UET/ai-financial-data-assistant/ban_nop/huong_dan.md#L10) và xóa 5 phiếu minh họa bị lưu trùng trong `ban_nop/phieu_mau/`.
2. **Nâng cấp Phiếu HTML v2 (Ngày 3):**
   - Bổ sung nhãn tiếng Việt cho toàn bộ cột mới của `v2` (`tong_tai_san_dong`, `no_phai_tra_dong`, `von_chu_so_huu_dong`, `hang_ton_kho_dong`, `roe_pct`, `roa_pct`, `bien_lnst_pct`, `no_tren_vcsh_lan`, `cfo_tren_lnst_lan`) + xử lý bảng động theo quy ước hậu tố Mục 2.3.
   - Bổ sung vào [mau_phieu.html](file:///d:/Code_VSCODE_Python/BTL_HKI_2627_UET/ai-financial-data-assistant/src/phieu/mau_phieu.html) (escape HTML chống XSS): **Chế độ NLP**, **Câu hỏi sau giải tham chiếu**, và khối thu gọn `<details>` chứa **Mã Pandas đã thực thi**.
3. **Cài `verify_commentary_numbers(cac_cau, ket_qua)` trong `loi_nhan_xet.py`:**
   - Trích xuất tất cả con số trong câu nhận xét (định dạng số Việt Nam), đối chiếu với tập giá trị hợp lệ từ `ket_qua["bang"]` và `ket_qua["do_phu"]` (sai số làm tròn `<= 0,01`). Nếu phát hiện số lạ không thuộc bảng → cảnh báo/chặn ngay.
   - Viết `src/phieu/test_phieu_v2.py` kiểm chứng đơn vị `trieu_dong/dong/ty_dong`, bảng ROE/ROA động, XSS trong `pandas_code` và `verify_commentary_numbers()`.

### 8.3. Script vẽ 4 Biểu đồ 300 DPI, Error Taxonomy, Báo cáo 8 chương & Slide (Ngày 4–7 · ~10,5 giờ)
1. **`scripts/ve_bieu_do.py` (Ngày 4–5):** Đọc trực tiếp file CSV kết quả từ `danh_gia/` và xuất 4 biểu đồ `matplotlib` 300 DPI vào `ban_nop/hinh/`:
   - `hinh1_ablation_pa_ea.png`: Bar chart PA, EA và Hallucination Rate (`M0–M4, Hybrid`).
   - `hinh2_multiturn_curve.png`: Line chart EA theo **Lượt 1 → Lượt 4** trên ConvFinQA & VN-BCTC (*Có Rewriter* vs *Không Rewriter*).
   - `hinh3_robustness.png`: Grouped bar chart **Linguistic Robustness** (*Chuẩn tiếng Việt* vs *Không dấu* vs *Code-switching Anh–Việt*).
   - `hinh4_latency_tradeoff.png`: Scatter plot **Execution Accuracy vs. Latency (ms)** giữa `M0, M3, M4, Hybrid`.
2. **Chủ trì Manual Error Taxonomy (Ngày 6):** Từ log dự đoán sai của `run_eval.py`, chủ trì buổi họp nhóm 1 giờ phân loại tay **30–50 lỗi** vào `ban_nop/error_taxonomy.csv` theo 6 nhóm: *(1) Thuật ngữ tài chính Việt*, *(2) Giải tham chiếu đa lượt*, *(3) Cú pháp/Logic Pandas*, *(4) Đơn vị/Dấu âm*, *(5) Lỗi Abstention*, *(6) Khác*; trích 4 case study tiêu biểu vào báo cáo.
3. **Hoàn thiện `README.md`, `ban_nop/bao_cao.md`, `ban_nop/slide.pdf` & Kịch bản 9–10 phút (Ngày 6–7):**
   - `README.md`: Sơ đồ kiến trúc, hướng dẫn cài đặt & chạy app (kèm chạy QLoRA offline qua Ollama), lệnh chạy unit test và 1 lệnh tái lập `scripts/run_eval.py`.
   - `ban_nop/bao_cao.md` theo 8 chương: *(1) Đặt vấn đề → (2) 4 bài báo nền tảng → (3) Dữ liệu `v2`, 12/12 PDF scan (VLM Ablation) & Audit SFT → (4) Kiến trúc Neuro-Symbolic & QLoRA Fine-tuning → (5) Thiết kế Thực nghiệm PA/EA → (6) Kết quả Thực nghiệm, 4 Biểu đồ & Dùng thử 2 người → (7) Manual Error Taxonomy → (8) Giới hạn, Đạo đức (ACL Checklist) & Hướng phát triển*.
   - **Phân bổ kịch bản trình bày 9–10 phút (`ban_nop/kich_ban_trinh_bay.md`):**
     - **Hoan (0:00–1:45):** Bài toán, kiến trúc Neuro-Symbolic từ 4 bài báo, AST Sandbox + Self-Correction + Provenance.
     - **Đức (1:45–3:45):** 12/12 PDF scan + VLM Extraction Ablation, Execution-Verified Distillation & Fine-tune QLoRA `Qwen2.5-Coder-3B` (Train/Val Loss + GGUF offline).
     - **Đức Anh (3:45–5:30):** ConvFinQA Query Rewriter, FinQA Retriever, Hybrid Router & demo so sánh `M0` vs `M4/Hybrid` trên câu đa lượt/ROE/code-switching.
     - **Hưng (5:30–7:15):** Mở phiếu HTML offline chứa mã Pandas & nguồn PDF, trình bày Grounded NLG Verifier, Manual Error Taxonomy & Limitations.
     - **Hưởng (7:15–9:30):** Bảng Ablation DataBench Lite / ConvFinQA / VN-BCTC (PA, EA, Hallucination, Robustness), điểm 24 câu kín, kết quả dùng thử 2 người & thử trực tiếp 1 câu hỏi từ giảng viên.

**Checklist bàn giao của Hưng:**
- [ ] `data/v2/` đạt 96/96 ô thỏa đẳng thức kế toán, có `lich_su_cap_nhat.md` và `sft_audit_log.csv`.
- [ ] Phiếu HTML v2 khớp 100% đơn vị và làm tròn 2 chữ số với UI, `verify_commentary_numbers()` pass unit test.
- [ ] Đủ 4 biểu đồ 300 DPI, `error_taxonomy.csv`, `README.md`, `bao_cao.md`, `slide.pdf` và bộ phiếu thật mới trên `v2`.

---

## 9. Checklist nghiệm thu cuối Ngày 7 & 5 câu hỏi vấn đáp trọng tâm

### 9.1. Checklist nghiệm thu chung (10/10 trước khi nộp)
- [ ] `python -m unittest discover -s src -v` pass **100%** (40 test cũ + AST Sandbox + NLP v2 + Phiếu v2 & NLG Verifier).
- [ ] `python scripts/run_eval.py` tái lập trọn bộ bảng điểm với `seed = 42`.
- [ ] `data/v2/` đủ **96/96 ô** thỏa 100% đẳng thức `TTS == Nợ + VCSH`, sạch đuôi `.pdf.pdf`, có `lich_su_cap_nhat.md` và `sft_audit_log.csv`.
- [ ] Có bảng **VLM Scanned-PDF Extraction Accuracy** (Zero-shot vs Constraint Re-prompt).
- [ ] Notebook QLoRA chạy sạch trên Colab/Kaggle, có biểu đồ Train/Val Loss, adapter trên HuggingFace Hub và bản GGUF chạy offline qua Ollama.
- [ ] UI và Phiếu HTML đồng bộ 100% đơn vị (`đồng / triệu / tỷ`) và làm tròn 2 chữ số.
- [ ] Có đủ số đo thật cho: **DataBench Lite**, **ConvFinQA `dev`**, **VN-BCTC 100 câu (M0–M4, Hybrid)**, **24 câu kín**, và **Dùng thử 2 người**.
- [ ] Đã kiểm chứng **0% Data Leakage** giữa tập train QLoRA và các tập test.
- [ ] Có đủ **4 biểu đồ 300 DPI** + **Manual Error Taxonomy (30–50 lỗi)** + mục **Limitations & Ethics** trong báo cáo và slide.
- [ ] Đã cài mới và chạy sạch trên **máy tính thứ hai** theo `README.md`, không dính đường dẫn cá nhân hay tệp trọng số nặng trong Git.

### 9.2. 5 câu hỏi phản biện trọng tâm cần chuẩn bị sẵn
1. **“Tại sao phải sinh mã Pandas thay vì đưa thẳng bảng vào LLM hỏi đáp (Direct CoT)?”**
   → Dẫn **FinQA** & **SemEval-2025 Task 8** cùng cột **Hallucination Rate** giữa `M1 (Direct CoT)` và `M3/M4`.
2. **“Tại sao phải đánh giá song song PA và EA?”**
   → Dẫn **ViNumQA (VLSP 2025)**: ngăn hiện tượng *đoán đúng đáp án nhưng sai công thức*; PA kiểm chứng logic suy luận, EA kiểm chứng kết quả thực thi.
3. **“Tập train do AI sinh có bị nhiễu hoặc rò rỉ dữ liệu test không?”**
   → Nêu 4 chốt chặn: **Execution-Verified Rejection Sampling** qua AST sandbox (Đức/Hoan), **Embedding Deduplication & Leakage Guard** (`max_sim < 0.85` — Đức), **Human Audit 50 mẫu** (Hưng), và kiểm định ngoài miền trên **DataBench Lite / ConvFinQA** + **24 câu kín độc lập** (Hưởng).
4. **“Thực thi mã Python do LLM sinh trên server có an toàn không?”**
   → Trình bày 3 lớp bảo vệ của Hoan: **AST Static Whitelist** (cấm `import`, `open`, `eval`, `__dunder__`), **Restricted Builtins trên `df.copy()`**, **Timeout 3 giây**, minh họa bằng `test_sandbox.py`.
5. **“Fine-tune QLoRA 3B có giá trị gì khi đã có API LLM lớn?”**
   → Nêu 4 chỉ số đo được: chạy **100% offline/bảo mật** dữ liệu BCTC nội bộ (GGUF ~2 GB), chi phí suy luận = 0, tăng mạnh **Valid JSON Rate & PA** so với 3B gốc (khớp phát hiện VLSP 2025), và tối ưu độ trễ qua **Hybrid Router**.
