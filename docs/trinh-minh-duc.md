# Trịnh Minh Đức · 24022298 | Document-AI, Data Distillation Engine & Fine-tune QLoRA

> **Liên kết tài liệu:** [AGENTS.md](../AGENTS.md) · [README.md](../README.md) · [Kế hoạch tổng thể 7 ngày](ke_hoach_cong_viec_7_ngay_chi_tiet.md)

---

## 1. Hồ sơ vai trò & Phạm vi sở hữu tệp

| Hạng mục | Chi tiết |
|---|---|
| **Thành viên / MSSV** | Trịnh Minh Đức · `24022298` |
| **Vai trò chính (v2)** | Document-AI (Scanned-PDF Extraction), Data Distillation Engine (Rejection Sampling + Leakage Guard) & Fine-tune QLoRA (`Qwen2.5-Coder-3B-Instruct`) |
| **Nhánh Git** | `duc/docai-qlora` |
| **Thư mục / Tệp sở hữu độc quyền (được sửa)** | `src/doc_ai/`, `src/training/`, `notebooks/`, `data/v2/*_draft.csv`, `data/vlm_extraction_eval.csv`, `data/sft_sample_50.jsonl`, `docs/trinh-minh-duc.md` |
| **Chỉ đọc (Read-only) từ đồng đội** | `data/BCTC_raw_pdf/`, `data/danh_muc.csv`, `data/v2/so_lieu.csv` (Hưng chốt), `src/tinh_so/sandbox_pandas.py` (Hoan), `danh_gia/golden_test_100.json` (Hưởng) |
| **Ước tính khối lượng** | **~21 giờ** phân bổ trong 7 ngày (mốc đồng bộ **22:00** hằng ngày) |
| **Hạ tầng huấn luyện & suy luận** | Google Colab Free (`T4 15–16 GB`) hoặc Kaggle Free (`P100 16 GB` / `2×T4 30 GB`); suy luận offline bằng **GGUF Q4_K_M** qua **Ollama** (`vnfin-3b`) |

> **Chuyển giao từ `v1 → v2`:** Ở `v1`, Đức đã hoàn thành thu thập 12 BCTC PDF hợp nhất kiểm toán (`MWG`, `FRT`, `PNJ`, `DGW`, 2023–2025) và 48 ô dữ liệu `data/v1/`. Sang `v2`, **Đỗ Duy Hưng** tiếp quản Data QA và khóa `data/v2/so_lieu.csv`, `data/v2/nguon.csv`; **Đức** tập trung vào toàn bộ tuyến **Document-AI**, **Data Distillation** và **Fine-tune QLoRA 3B**. **Tuyệt đối không sửa trực tiếp** `data/v1/`, `data/v2/so_lieu.csv` hay `data/v2/nguon.csv` sau khi Hưng đã khóa bản chuẩn.

---

## 2. Mục tiêu kỹ thuật & Cơ sở khoa học

Đức chịu trách nhiệm trả lời hai câu hỏi cốt lõi về dữ liệu và mô hình:
1. **“Làm thế nào trích xuất chính xác số liệu từ 12 BCTC PDF scan (0 ký tự text) với kiểm chứng kế toán tự động?”**
2. **“Làm thế nào chưng cất dữ liệu sạch (0% lỗi cú pháp, 0% rò rỉ) và huấn luyện mô hình ngôn ngữ nhỏ 3B chạy 100% offline đạt chuẩn Production?”**

Các kỹ thuật áp dụng trực tiếp từ 4 công trình nền tảng:
- **Document-AI + Constraint Re-prompting:** Khắc phục bản chất PDF ảnh scan (EY/PwC/KPMG) bằng Vision-Language Model kết hợp bất biến kế toán Việt Nam (Thông tư 200).
- **Execution-Verified Rejection Sampling (SemEval-2025 Task 8 · DataBench & VLSP 2025 · ViNumQA):** Chỉ chấp nhận mẫu code Pandas chạy qua AST Sandbox thật của Hoan mà không lỗi runtime/schema.
- **Multi-turn Dialogue Grouping (ConvFinQA · EMNLP 2022):** Chia tập `train_sft.jsonl` / `val_sft.jsonl` theo **nhóm hội thoại** để không rò rỉ ngữ cảnh lượt trước sang lượt sau.
- **QLoRA 4-bit NF4 + Response-Only Loss:** Tập trung toàn bộ gradient vào phần sinh JSON Contract `nlp-v2.0` + `def solve(df):`, nâng mạnh *Valid JSON Rate* và *Program Accuracy (PA)* trên mô hình 3B.

---

## 3. Kế hoạch chi tiết theo 3 phân hệ kỹ thuật

### 3.1. Phân hệ 1 — Document-AI trích xuất 12 PDF Scan + Constraint Re-prompting (Ngày 1–2 · ~6 giờ)

#### Bối cảnh & Yêu cầu
12/12 tệp BCTC hợp nhất kiểm toán trong `data/BCTC_raw_pdf/` là tài liệu **ảnh scan có `0 ký tự text`** tại các trang bảng tài chính (đã kiểm chứng bằng `pymupdf`). Parser text truyền thống (`pdfplumber`, `pypdf`) sẽ trả về rỗng. Cần pipeline VLM trích xuất **4 chỉ tiêu Bảng Cân đối Kế toán (CĐKT)** mới cho 12 báo cáo (48 ô mới), đồng thời đối chiếu thêm các chỉ tiêu `v1` để đo Ablation Extraction.

| `ma_chuan` | `ten_hien_thi` | Mã số TT200 | Trang PDF dự kiến |
|---|---|---|---|
| `tong_tai_san` | Tổng tài sản | Mã 270 | Trang 6–8 (CĐKT) |
| `no_phai_tra` | Nợ phải trả | Mã 300 | Trang 6–8 (CĐKT) |
| `von_chu_so_huu` | Vốn chủ sở hữu | Mã 400 | Trang 6–8 (CĐKT) |
| `hang_ton_kho` | Hàng tồn kho | Mã 140 | Trang 6–8 (CĐKT) |

#### Thiết kế triển khai `src/doc_ai/extract_bctc.py`
1. **Render ảnh chất lượng cao:** Dùng `pymupdf` (`fitz`) mở từng PDF trong `data/BCTC_raw_pdf/`, render các trang bảng tài chính (**CĐKT trang 6–8**, BCKQKD trang 9–11, BCLCTT trang 10–12) ở `dpi=200` sang PNG lưu vào `data/tmp_pages/` (thư mục bị ignore bởi Git).
2. **Trích xuất có cấu trúc bằng VLM:** Gọi SDK `google.genai` với `gemini-2.5-flash`, đặt `temperature=0.0`, `response_mime_type="application/json"`.
   - **Schema đầu ra bắt buộc cho mỗi dòng bảng:**
     ```json
     {
       "ma_so": "270",
       "ten_dong_goc": "TỔNG CỘNG TÀI SẢN",
       "gia_tri_text": "70.427.849.123.456",
       "gia_tri_so": 70427849123456,
       "don_vi": "dong",
       "cot_nam": "Số cuối năm"
     }
     ```
   - **Quy tắc bắt buộc trong System Prompt VLM:**
     - *"Số đặt trong ngoặc đơn `(42.388.528.779)` bắt buộc chuyển thành số âm `-42388528779`."*
     - *"Phân biệt tuyệt đối Mã 60 (Lợi nhuận sau thuế thu nhập doanh nghiệp toàn doanh nghiệp hợp nhất) với Mã 61 (Lợi nhuận sau thuế của cổ đông công ty mẹ)."*
     - *"Đọc chính xác tiêu đề đơn vị ở góc phải đầu bảng (VND / đồng / triệu đồng), không tự suy đoán nếu bảng bị cắt."*
3. **Chuẩn hóa thực thể kế toán (EY / PwC / KPMG → 8 `ma_chuan`):**
   - Tầng 1: Khớp cứng theo `ma_so` Thông tư 200 (`10, 20, 60` BCKQKD; `20` BCLCTT; `140, 270, 300, 400` CĐKT) kết hợp loại bảng.
   - Tầng 2: Dự phòng đối chiếu ngữ nghĩa bằng cosine similarity (`sentence_transformers`: `intfloat/multilingual-e5-small`) giữa `ten_dong_goc` và trường `ten_goi_khac` trong `data/danh_muc.csv`.
4. **Vòng kiểm chứng bất biến kế toán (Accounting Constraint Re-prompting — tối đa 1 vòng):**
   - Kiểm tra đồng thời **3 ràng buộc** cho mỗi cặp `(ma_ck, nam)`:
     1. `tong_tai_san == no_phai_tra + von_chu_so_huu` (bắt buộc bằng chính xác từng đồng).
     2. `doanh_thu_thuan >= 0` và `tong_tai_san > 0`.
     3. Nhất quán dấu: nếu `gia_tri_text` có dấu ngoặc `(...)` thì bắt buộc `gia_tri_so < 0`.
   - Khi phát hiện sai lệch `delta = tong_tai_san - (no_phai_tra + von_chu_so_huu) != 0` hoặc lỗi dấu: gửi lại ảnh trang PDF kèm thông báo lỗi cụ thể (*"Mã 270 đang lệch Mã 300 + Mã 400 đúng `delta` đồng; hãy đọc lại chính xác các chữ số tại Mã 270, Mã 300 và Mã 400"*).
   - Lưu tách biệt cả kết quả **vòng 0 (Zero-shot)** và **vòng 1 (Constraint Re-prompt)** để phục vụ đánh giá Ablation.
5. **Bàn giao & Đánh giá Document-AI:**
   - **Cuối Ngày 1 (22:00):** Xuất `data/v2/so_lieu_draft.csv`, `data/v2/nguon_draft.csv` (đúng định dạng cột CSV của `v1` + cột `tep_pdf_cuc_bo`) và đóng gói 12 ảnh PNG trang CĐKT gửi **Hưng** đối chiếu thủ công.
   - **Chiều Ngày 2:** Sau khi Hưng chốt bản chuẩn 96 ô `data/v2/so_lieu.csv`, chạy kịch bản so sánh *VLM Zero-shot* vs *VLM + Constraint Re-prompt*, xuất `data/vlm_extraction_eval.csv` với 3 thước đo bắt buộc:
     - `cell_exact_match_pct` (**Cell Exact Match %**)
     - `sign_accuracy_pct` (**Sign Accuracy %**)
     - `accounting_identity_pass_rate_pct` (**Accounting Identity Pass Rate %** trên 12 cặp mã–năm)

---

### 3.2. Phân hệ 2 — Data Distillation, Execution-Verified Rejection Sampling & Leakage Guard (Ngày 2–3 · ~6 giờ)

#### Yêu cầu chất lượng tập huấn luyện
Mọi mẫu trong tập SFT (`train_sft.jsonl`, `val_sft.jsonl`) phải tuân thủ tuyệt đối định dạng **ChatML** + **JSON Contract `nlp-v2.0`** (xem Mục 2.2 [AGENTS.md](../AGENTS.md)), trong đó **System Prompt phải được lưu thành hằng số chung và khớp từng ký tự** với `src/hieu_cau/sinh_pandas.py` của **Đức Anh**.

#### Thiết kế triển khai `src/training/tao_du_lieu_sft.py`
1. **Nguồn 1 — Public Cross-domain (~350–450 mẫu):**
   - Tải **chỉ split `train`** của **ConvFinQA** và **DataBench** từ HuggingFace (`datasets`).
   - **Cấm tuyệt đối** đọc hoặc chạm vào split `dev` / `test` của hai bộ này (Hưởng dùng `dev` cho External Evaluation).
   - Chuyển đổi sang đúng định dạng ChatML + JSON Contract `nlp-v2.0` (`def solve(df):`).
2. **Nguồn 2 — Tiếng Việt BCTC (`data/v2/`, ~900–1.050 mẫu):**
   - Sinh phân tầng (stratified) trên toàn bộ 8 chỉ tiêu `v2` theo đúng 7 nhóm tỷ trọng:
     | Nhóm câu hỏi | Tỷ trọng | Nội dung bao phủ |
     |---|---:|---|
     | Tra cứu đơn / đa chỉ tiêu / đa năm | 15% | Lấy 1–4 chỉ tiêu, nhiều năm, quy đổi `dong` / `trieu_dong` / `ty_dong` |
     | So sánh 2–4 mã & Xếp hạng / Top-k | 15% | So chênh lệch, đồng hạng `rank(method='min')`, xếp tăng/giảm, Top-k |
     | Công thức tài chính `v2` | 20% | `ROE`, `ROA`, `Nợ/VCSH`, `Hàng tồn kho/TTS`, `biên gộp`, `biên LNST`, `CFO/LNST`, tăng trưởng YoY (chặn chia 0/gốc ≤ 0) |
     | Lọc đa điều kiện & ngưỡng động | 15% | Kết hợp `>`, `<`, ngưỡng số động (vd. *ROE > 15% và CFO > 0*), bảng rỗng hợp lệ |
     | Hội thoại đa lượt (2–4 lượt) kiểu ConvFinQA | 15% | Đại từ tham chiếu (*“mã đó”*, *“công ty đứng đầu vừa rồi”*, *“còn năm 2024?”*, *“thêm DGW”*) kèm lịch sử 4 lượt |
     | Nhiễu ngôn ngữ tiếng Việt (Robustness) | 10% | Tiếng Việt **không dấu**, viết tắt (`LNST`, `VCSH`, `TTS`, `HTK`, `CFO`), **code-switching Anh–Việt** (*“Net income va total assets cua FRT 2025”*) |
     | Ca từ chối & Hỏi lại (Abstention) | **10–15%** | `can_hoi_lai` (thiếu mã/năm, từ *“lãi”* mơ hồ, hỏi tiếp không có lịch sử) và `ngoai_pham_vi` (`EPS`, `P/E`, `P/B`, `EBITDA`, báo cáo quý/bán niên/riêng lẻ, giá cổ phiếu, tư vấn mua bán) |
   - **Quy tắc hậu tố cột bắt buộc trong `def solve(df):`:** Mọi cột tiền mang hậu tố `*_dong`, phần trăm đã nhân 100 mang `*_pct`, chênh lệch biên mang `*_diem_pct`, hệ số lần mang `*_lan`.
3. **Bộ lọc 1 — Execution-Verified Rejection Sampling:**
   - Import trực tiếp `sandbox_pandas.py` của **Hoan** (nhận cuối Ngày 2).
   - Với mọi mẫu có `trang_thai == "san_sang"`:
     - Validate JSON schema (đủ tất cả khóa của `nlp-v2.0`, `pham_vi_su_dung` hợp lệ).
     - Thực thi `pandas_code` trong `sandbox_pandas.py` trên `data/v2/so_lieu.csv`.
     - **Loại bỏ ngay** mọi mẫu gặp `SyntaxError`, `SecurityError` (vi phạm AST), lỗi runtime, timeout, trả `NaN`/`Inf`, hoặc trả rỗng bất thường khi không phải ca lọc rỗng có chủ đích.
   - Ghi nhật ký thống kê đầy đủ vào log: `tong_sinh_tho -> bi_loai_json -> bi_loai_ast_runtime -> bi_loai_dedup -> giu_lai_cuoi` (cung cấp số liệu thật cho Chương 3 báo cáo).
4. **Bộ lọc 2 — Semantic Deduplication & Data Leakage Guard (`src/training/kiem_tra_ro_ri.py`):**
   - Dùng `intfloat/multilingual-e5-small` tính ma trận cosine similarity giữa các câu hỏi trong tập train; loại bỏ câu gần trùng (`cosine_sim > 0.92`).
   - Chia tập **90% `train_sft.jsonl` / 10% `val_sft.jsonl`** (`seed=42`) theo **nhóm hội thoại (`conversation_id`)** — toàn bộ các lượt của cùng một chuỗi hội thoại nằm trọn trong train hoặc val.
   - Xuất ngẫu nhiên **50 mẫu phân tầng** ra `data/sft_sample_50.jsonl` giao **Hưng** thực hiện Human Audit vào Ngày 3.
   - **Ngày 4 — Leakage Guard:** Chạy `src/training/kiem_tra_ro_ri.py` so sánh embedding giữa `train_sft.jsonl` với toàn bộ câu hỏi trong `danh_gia/golden_test_100.json` của **Hưởng** (và bộ 20 câu `cau_thu.csv` nếu cần tách bạch). Xác nhận **`max_sim < 0.85`** (nếu có câu vi phạm, xóa khỏi tập train trước khi chốt checkpoint hoặc báo Hưởng đối chiếu) và xuất báo cáo chứng nhận `0% Data Leakage`.

---

### 3.3. Phân hệ 3 — Fine-tune QLoRA `Qwen2.5-Coder-3B-Instruct` & Export GGUF (Ngày 3–4 · ~9 giờ)

#### Thiết kế triển khai `notebooks/finetune_qwen25_coder_3b_qlora.ipynb`
1. **Môi trường chạy:**
   - **Khuyến nghị 1 (T4 15–16 GB trên Colab/Kaggle):** Dùng `unsloth` (tiết kiệm ~60% VRAM, tăng tốc ~2×).
   - **Khuyến nghị 2 (Kaggle P100 16 GB):** Dùng `transformers + peft + bitsandbytes + trl` (vì một số kernel Triton/Unsloth yêu cầu compute capability ≥ 7.5 của T4).
2. **Siêu tham số chuẩn hóa (bắt buộc giữ nguyên để tái lập & tránh OOM):**
   ```python
   BASE_MODEL = "Qwen/Qwen2.5-Coder-3B-Instruct"

   # Quantization 4-bit NF4
   load_in_4bit = True
   bnb_4bit_quant_type = "nf4"
   bnb_4bit_use_double_quant = True
   bnb_4bit_compute_dtype = torch.float16  # T4/P100 bắt buộc fp16

   # LoRA Adapter (toàn bộ 7 linear projection layers)
   r = 16
   lora_alpha = 32
   lora_dropout = 0.05
   target_modules = [
       "q_proj", "k_proj", "v_proj", "o_proj",
       "gate_proj", "up_proj", "down_proj",
   ]

   # Response-Only Loss (CHỈ tính loss trên phần assistant JSON)
   # Unsloth: train_on_responses_only(trainer, instruction_part="<|im_start|>user\n", response_part="<|im_start|>assistant\n")
   # TRL: DataCollatorForCompletionOnlyLM(response_template="<|im_start|>assistant\n", tokenizer=tokenizer)

   # Training Arguments
   max_seq_length = 1536
   per_device_train_batch_size = 2
   gradient_accumulation_steps = 8   # Effective batch size = 16
   learning_rate = 2e-4
   lr_scheduler_type = "cosine"
   warmup_ratio = 0.05
   num_train_epochs = 3
   optim = "paged_adamw_8bit"
   fp16 = True
   bf16 = False                      # TUYỆT ĐỐI KHÔNG BẬT trên T4/P100
   eval_strategy = "epoch"
   save_strategy = "epoch"
   logging_steps = 10
   seed = 42
   ```
   - Thời gian chạy dự kiến: **~25–40 phút** trên 1 GPU T4 cho ~1.300 mẫu.
3. **Đánh giá chọn Checkpoint trên `val_sft.jsonl` (`temperature=0.0, do_sample=False`):**
   - So sánh 4 mốc: **Base `Qwen2.5-Coder-3B` (Zero-shot)** vs **QLoRA Epoch 1 / Epoch 2 / Epoch 3** trên 3 thước đo:
     1. **Valid JSON Rate (%)** (mục tiêu ≥ 98%)
     2. **AST Pass Rate (%)** (qua `sandbox_pandas.py`)
     3. **Val Execution Accuracy (%)**
   - Chọn checkpoint có Val EA cao nhất mà không overfit; xuất ảnh biểu đồ **Train Loss vs. Val Loss (300 DPI)** gửi **Hưng** đưa vào báo cáo/slide.
4. **Đóng gói & Bàn giao suy luận Offline:**
   - Đẩy LoRA adapter (~70 MB) lên **HuggingFace Hub** (công khai hoặc kèm link cài đặt trong `README.md`).
   - Merge LoRA vào Base model và convert sang **GGUF `Q4_K_M`** (~2 GB) bằng `llama.cpp` hoặc `model.save_pretrained_gguf(..., quantization_method="q4_k_m")` trong Unsloth.
   - Viết file `src/training/Modelfile` (không commit file `.gguf` lên Git!) chuẩn ChatML cho Ollama:
     ```dockerfile
     FROM ./vnfin-qwen25-coder-3b-q4_k_m.gguf
     PARAMETER temperature 0
     PARAMETER seed 42
     PARAMETER num_ctx 4096
     ```
   - Chạy kiểm thử trên laptop (CPU RAM 8–16 GB):
     ```powershell
     ollama create vnfin-3b -f src/training/Modelfile
     ollama run vnfin-3b
     ```
   - Đo độ trễ trung bình (ms/câu) và bàn giao tên model `vnfin-3b` + đúng **System Prompt nguyên văn** cho **Đức Anh** trước 22:00 Ngày 4.

---

## 4. Lịch thực hiện chi tiết 7 ngày (Mốc bàn giao 22:00 hằng ngày)

| Ngày | Nhiệm vụ cụ thể | Đầu ra bàn giao bắt buộc (22:00) | Phối hợp |
|---|---|---|---|
| **Ngày 1** | Viết `src/doc_ai/extract_bctc.py` (render 12 PDF → PNG `dpi=200`, gọi Gemini 2.5 Flash JSON + vòng Constraint Re-prompt). Chạy trích 4 chỉ tiêu CĐKT (48 ô mới). | `data/v2/so_lieu_draft.csv`, `data/v2/nguon_draft.csv`, 12 ảnh PNG CĐKT gửi Hưng. | Chốt tên cột & mã TT200 với **Hưng**; chốt System Prompt v2 với **Đức Anh**. |
| **Ngày 2** | Sau khi Hưng chốt `data/v2/so_lieu.csv` (96 ô), chạy script chấm Ablation VLM Zero-shot vs Constraint Re-prompt. Chuẩn bị loader public `train` split của ConvFinQA & DataBench. | `data/vlm_extraction_eval.csv` (3 chỉ số); sẵn sàng pipeline sinh SFT chờ Sandbox của Hoan. | Nhận `data/v2/so_lieu.csv` từ **Hưng** và `sandbox_pandas.py` từ **Hoan**. |
| **Ngày 3** | Chạy `src/training/tao_du_lieu_sft.py`: sinh ~1.300–1.500 mẫu, lọc 100% qua `sandbox_pandas.py`, dedup `sim > 0.92`, chia 90/10 theo conversation. Chạy QLoRA Run 1 trên Colab/Kaggle. | `data/sft_sample_50.jsonl` giao Hưng audit; `train_sft.jsonl`, `val_sft.jsonl`, checkpoint Run 1. | Nhận feedback Human Audit 50 mẫu từ **Hưng**; khớp nguyên văn System Prompt với **Đức Anh**. |
| **Ngày 4** | Hoàn thiện đánh giá Base 3B vs QLoRA Epoch 1/2/3 trên Val. Đẩy adapter lên HF Hub, export GGUF `Q4_K_M` + `Modelfile`, test Ollama trên CPU. Chạy `kiem_tra_ro_ri.py` kiểm `0% leakage` với `golden_test_100.json`. | Link HF Hub + `vnfin-3b` Ollama sẵn sàng cho Đức Anh; log `max_sim < 0.85` với Golden Test 100. | Bàn giao `vnfin-3b` cho **Đức Anh**; nhận `golden_test_100.json` từ **Hưởng**. |
| **Ngày 5** | Hỗ trợ Hoan chạy trọn bộ eval `M4 (qlora_local)` trên `scripts/run_eval.py`. Xuất biểu đồ Train/Val Loss (300 DPI) và bảng tổng hợp VLM Extraction + Rejection Sampling funnel. | Ảnh Train/Val Loss 300 DPI + bảng số liệu QLoRA/VLM gửi Hưng & Hưởng. | Phối hợp **Hoan** & **Hưởng** khi eval `M4`. |
| **Ngày 6** | Tham gia họp **Manual Error Taxonomy** (1 giờ) cùng cả nhóm; phân tích lỗi đặc thù của `M4 QLoRA` và VLM. Gửi Hưng toàn bộ nội dung kỹ thuật mục Document-AI, Distillation & QLoRA. | Đoạn viết báo cáo + thông số slide cho mục Document-AI & QLoRA gửi Hưng. | Họp nhóm do **Hưng** chủ trì. |
| **Ngày 7** | Kiểm thử demo `M4 QLoRA GGUF` chạy offline (ngắt Wi-Fi) trên máy trình diễn; diễn tập 9–10 phút toàn đội; luyện phản biện Câu 3 (Data Quality/Leakage) & Câu 5 (Giá trị QLoRA 3B). | Sẵn sàng demo offline & trình bày khung **1:45–3:45**. | Diễn tập cùng cả nhóm. |

---

## 5. Rủi ro kỹ thuật & Phương án dự phòng

| Rủi ro | Dấu hiệu nhận biết | Biện pháp xử lý chuẩn |
|---|---|---|
| **NaN Loss / Crash trên T4 hoặc P100** | Loss lập tức thành `NaN` hoặc `RuntimeError: bf16 not supported` | Đảm bảo tuyệt đối `fp16=True, bf16=False`, `bnb_4bit_compute_dtype=torch.float16`. |
| **OOM trên GPU 15–16 GB** | `CUDA out of memory` ở bước forward/backward | Bật `gradient_checkpointing="unsloth"` (hoặc `True`), giảm `max_seq_length` từ `1536` → `1280` hoặc `batch_size=1, grad_accum=16`. |
| **VLM đọc nhầm dấu ngoặc / nhầm Mã 60 và 61** | `tong_tai_san != no + vcsh` hoặc LNST khác bản kiểm toán | Tăng DPI crop vùng bảng (`dpi=250`), gửi kèm thông báo lệch cụ thể ở vòng re-prompt; mọi ô vẫn qua Hưng kiểm tay 100%. |
| **Rò rỉ dữ liệu train–test (`max_sim >= 0.85`)** | `kiem_tra_ro_ri.py` báo cảnh báo trùng gần | Lọc bỏ ngay các mẫu train vi phạm khỏi `train_sft.jsonl`, nếu ảnh hưởng đáng kể thì re-train nhanh (~30 phút) để đảm bảo 0% leakage tuyệt đối. |
| **Ollama chậm hoặc không kịp export GGUF** | Lỗi convert `llama.cpp` | Dùng `model.save_pretrained_gguf(..., "q4_k_m")` tích hợp sẵn của Unsloth hoặc dùng quant `Q4_0`; luôn giữ HF Hub LoRA adapter làm bản sao dự phòng chạy qua `transformers`. |
| **Lỡ đẩy file nặng lên Git** | `git push` báo lỗi kích thước > 100 MB | Không bao giờ `git add` file `*.gguf`, `*.safetensors`, `*.bin`, `data/tmp_pages/`; kiểm tra `.gitignore` trước mỗi lần commit. |

---

## 6. Checklist nghiệm thu & Phần trình bày Ngày 7

### Checklist bàn giao bắt buộc
- [ ] `src/doc_ai/extract_bctc.py` chạy tái lập được và xuất `data/vlm_extraction_eval.csv` đầy đủ 3 cột (*Cell Exact Match %*, *Sign Accuracy %*, *Accounting Identity Pass Rate %*) cho Zero-shot vs Constraint Re-prompt.
- [ ] `train_sft.jsonl` & `val_sft.jsonl` đạt **100% AST pass** qua `sandbox_pandas.py`, đã loại trùng (`sim <= 0.92`), chia theo conversation group, có log số liệu rejection sampling và xác nhận **0% leakage** (`max_sim < 0.85`) với `danh_gia/golden_test_100.json`.
- [ ] Đã giao `data/sft_sample_50.jsonl` cho Hưng audit và xử lý các lỗi hệ thống (nếu có).
- [ ] Model QLoRA `Qwen2.5-Coder-3B` vượt rõ rệt Base 3B trên Val Set (**Valid JSON Rate ≥ 98%**), có biểu đồ **Train/Val Loss (300 DPI)**, có link **HuggingFace Hub**, và bản **GGUF `Q4_K_M`** chạy offline qua Ollama (`vnfin-3b`).
- [ ] Không sửa tệp ngoài vùng sở hữu và không commit trọng số nặng / ảnh tạm lên Git.

### Nhiệm vụ trình bày & Phản biện (Ngày 7)
- **Khung thời gian (1:45–3:45 — 2 phút):** Trình bày bài toán 12/12 PDF scan + kết quả **VLM Extraction Ablation**, quy trình **Execution-Verified Data Distillation + Leakage Guard**, và kết quả **Fine-tune QLoRA `Qwen2.5-Coder-3B`** (Train/Val Loss + chạy GGUF offline).
- **Câu hỏi phản biện phụ trách chính:**
  - *Câu 3:* Tập train do AI sinh có bị nhiễu hoặc rò rỉ dữ liệu test không? (Trình bày Rejection Sampling + Dedup `0.92` + Leakage Guard `< 0.85` + Human Audit 50 mẫu).
  - *Câu 5:* Fine-tune QLoRA 3B có giá trị gì khi đã có API LLM lớn? (Bảo mật offline dữ liệu BCTC nội bộ, chi phí suy luận = 0, cải thiện Valid JSON & PA so với Base 3B, ghép Hybrid Router).
