# Kế hoạch Tối ưu hóa QLoRA (Run 2) & Lộ trình Nâng cấp lên Nghiên cứu Khoa học (NCKH)

> **Cơ sở dữ liệu thực nghiệm:** Phân tích trực tiếp từ kết quả chạy thật 5 chế độ trên 100 câu `danh_gia/golden_test_100.json` (`seed = 42`, `data/v2/` 96 ô) tại `danh_gia/ket_qua_ablation.csv`, `danh_gia/logs/vn_bctc_qlora_local_preds.jsonl` và `ban_nop/error_taxonomy.csv`.
>
> **Mục tiêu kép:**
> 1. **Ngắn hạn (Kỹ thuật — QLoRA Run 2):** Đưa mô hình 3B offline (`vnfin-3b`, chạy **0-shot** không cần 4-shot dài) từ **44% (0-shot Run 1) / 72% (4-shot Cách 1)** lên **80–85% EA** (ngang `llm_api` 82%), đồng thời giảm độ trễ p50 từ **6,7s xuống < 2,0s** trên RTX 4050.
> 2. **Trung & dài hạn (Nghiên cứu Khoa học — NCKH):** Nâng cấp hệ thống thành một bài báo hoàn chỉnh có đóng góp học thuật rõ ràng, đủ chuẩn nộp hội nghị **VLSP / RIVF / ACIIDS / ACL–EMNLP Findings**.

---

## Phần 1. Chẩn đoán Định lượng từ 28 Lỗi Thực tế của `vnfin-3b` (Run 1)

Kết quả thực nghiệm Run 1 trên 100 câu `golden_test_100.json`:
- `M0 (rule)`: **49,0% EA** (`0,45 ms`)
- `M1 (direct_cot)`: **70,0% EA**, nhưng **26,0% Hallucination Rate**
- `M4 (qlora_local` Run 1 — 0-shot): **44,0% EA** → sau khi áp dụng Cách 1 (ChatML 4-shot + chống over-abstention): **72,0% EA**, **Abstention F1 = 0,7619**, **0 lỗi runtime**
- `Hybrid (M0 + M4 offline)`: **77,0% EA**, **Abstention F1 = 0,7805** (cao nhất toàn bảng)
- `M3 (llm_api)`: **82,0% EA**, **0,0% Hallucination Rate**

Phân rã **toàn bộ 28 câu còn sai của `qlora_local`** sau Cách 1 cho thấy lỗi không phân tán ngẫu nhiên mà tập trung vào **5 cụm nguyên nhân rõ rệt**:

| Cụm lỗi | Số câu | Các ID tiêu biểu | Hiện tượng quan sát từ log | Nguyên nhân gốc |
|---|---:|---|---|---|
| **1. Truy vấn toàn tập 4 mã (Top-k / Lọc ngưỡng không nêu mã)** | **10** | `GT042, GT043, GT045, GT047, GT048, GT049, GT083, GT084, GT096, GT097` | Trả nhầm `can_hoi_lai` hoặc lọc sai ngưỡng `20.000 tỷ` / `200.000 tỷ` | Trong tập SFT, khi `ma_dang_chon=[]` và câu không có tên mã cụ thể, tỷ lệ mẫu `can_hoi_lai` lớn hơn mẫu *"lọc/xếp hạng trên toàn bộ `df`"* → model học nhầm quy tắc *"không thấy mã cụ thể ⇒ hỏi lại"*. |
| **2. Tăng trưởng / Biến động 2 năm** | **6** | `GT006, GT007, GT008, GT050, GT082, GT098` | Trả `yeu_cau_loi` (mã Pandas lỗi runtime/schema sau 2 vòng sửa) | Khi `pivot(index='ma', columns='nam')`, cột năm mang kiểu `int` (`2023`, `2024`) nhưng model viết `piv['2024']` (chuỗi) gây `KeyError`, hoặc thiếu kiểm tra năm gốc `> 0`. |
| **3. Hội thoại đa lượt (Turn 2–3)** | **5** | `GT012, GT014, GT052, GT054, GT058` | Mất điều kiện lọc cũ hoặc mất phạm vi mã khi hỏi nối tiếp | Tập train Run 1 có ít mẫu đa lượt mang cấu trúc câu tỉnh lược ngắn (*"Xét lại điều kiện đó..."*, *"Thêm FRT..."*). |
| **4. Code-switching & Tên gọi khác công ty** | **5** | `GT028` (*Digiworld*), `GT088, GT091, GT096, GT098` | Sinh `df['ma'] == 'DIGIWORLD'` thay vì `'DGW'` (`thieu_du_lieu`), hoặc sai công thức với cụm tiếng Anh | Thiếu cặp ánh xạ tên gọi khác (`Digiworld → DGW`, `FPT Retail → FRT`) và thiếu mẫu song ngữ Anh–Việt trong SFT. |
| **5. Cạnh biên đơn vị & thiếu năm** | **2** | `GT021, GT063, GT073` | Sai đơn vị quy đổi hoặc không hỏi lại khi câu thiếu năm (`GT063`) | Thiếu cặp tương phản (*contrastive pairs*) giữa câu đủ năm và câu thiếu năm. |

---

## Phần 2. Kế hoạch Tối ưu hóa QLoRA (Run 2) — Chi tiết & Giải thích "Tại sao"

Mỗi đề xuất dưới đây đều nhắm thẳng vào một nút thắt đã đo được ở Phần 1, tuân thủ kỷ luật **0% Data Leakage** (`max_sim < 0.85` với `golden_test_100.json`).

### Trụ cột 1 — Tái cân bằng Phân phối Dữ liệu SFT (`src/training/tao_du_lieu_sft.py`)
- **Đề xuất:**
  - Tăng quy mô tập train sạch từ `~955` lên **`2.000 – 2.500` mẫu** (100% qua AST Rejection Sampling & Leakage Guard).
  - Cố định tỷ lệ mục tiêu: `san_sang = 86–88%`, `can_hoi_lai = 7–8%`, `ngoai_pham_vi = 5–6%`.
  - Tăng tỷ trọng các nhóm yếu: **Top-k & lọc ngưỡng toàn tập (20%)**, **Tăng trưởng / chênh lệch 2 năm (18%)**, **Tỷ số v2 ROE/ROA/Nợ-VCSH/HTK-TTS (20%)**, **Đa lượt 2–4 lượt (15%)**, **Code-switching & tên gọi khác công ty (15%)**.
- **Tại sao?**
  - Với mô hình nhỏ **3B tham số**, phân phối nhãn trong SFT quyết định trực tiếp *prior probability* của token `trang_thai`. Ở Run 1, khi chạy 0-shot, `vnfin-3b` bị *over-abstain* tới 39/83 câu hợp lệ. Cố định `abstention <= 13%` và tăng gấp đôi nhóm Top-k/Lọc/Tăng trưởng 2 năm sẽ triệt tiêu đồng thời **Cụm lỗi #1 (10 câu)** và **Cụm lỗi #2 (6 câu)**.

### Trụ cột 2 — Huấn luyện Tương phản (*Contrastive Minimal Pairs*) chống Over-Abstention
- **Đề xuất:**
  - Sinh các **cặp mẫu tối thiểu (minimal pairs)** chỉ khác nhau đúng 1 thành phần:
    - *(A — `san_sang`):* *"Những mã nào có tổng tài sản trên 20.000 tỷ đồng năm 2025?"* (`ma_dang_chon = []`) → lọc trên toàn bộ `df[df['nam'] == 2025]`.
    - *(B — `can_hoi_lai`):* *"Những mã nào có tổng tài sản trên 20.000 tỷ đồng?"* (thiếu năm) → `can_hoi_lai`, `truong_can_lam_ro = ["nam"]`.
    - *(C — `san_sang`):* *"Vốn chủ sở hữu của PNJ năm 2025 là bao nhiêu?"* → `san_sang`.
    - *(D — `can_hoi_lai`):* *"Vốn chủ sở hữu của PNJ là bao nhiêu?"* → `can_hoi_lai` (giải quyết trực tiếp `GT063`).
- **Tại sao?**
  - SFT thông thường dễ học *shortcut* (thấy `ma_dang_chon == []` là bật `can_hoi_lai`). **Minimal pairs** ép gradient tập trung đúng vào đặc trưng nhân quả (có/thiếu năm, câu tra cứu 1 mã vs câu sàng lọc toàn tập), giúp tăng đồng thời cả **EA** lẫn **Abstention F1** mà không cần heuristic sửa sai ở inference.

### Trụ cột 3 — Chuẩn hóa Mẫu mã Pandas (*Canonical Code Templates*) cho bài toán 2 năm & Ngưỡng tỷ đồng
- **Đề xuất:**
  - Trong `tao_du_lieu_sft.py`, thống nhất **1 khuôn mẫu Pandas duy nhất, ít lỗi nhất** cho 3 tác vụ hay gãy:
    1. **Tăng trưởng 2 năm:** Dùng `df_y0 = df[(df['nam'] == y0) & ...]` và `df_y1 = ...` rồi `merge(..., on='ma', suffixes=('_goc', '_sau'))` **thay vì** `pivot(columns='nam')`.
    2. **Lọc ngưỡng tiền:** Luôn viết tường minh nhân `1_000_000_000` (vd. `20_000 * 1_000_000_000` cho `20.000 tỷ đồng`) trong toàn bộ mẫu SFT.
    3. **Ánh xạ tên gọi khác doanh nghiệp:** Đưa đầy đủ alias từ `data/danh_muc.csv` (*Digiworld → DGW, Thế Giới Di Động / TGDĐ / Bách Hóa Xanh → MWG, FPT Retail / Long Châu → FRT, Phú Nhuận Jewelry → PNJ*) vào mọi nhóm câu hỏi.
- **Tại sao?**
  - Mô hình 3B có dung lượng nhớ cú pháp hạn chế; khi tập train pha trộn 3–4 kiểu viết `pivot`/`groupby`/`unstack` khác nhau cho cùng 1 phép tăng trưởng, xác suất sinh `KeyError` tăng cao (`piv['2024']` vs `piv[2024]`). **Giảm phương sai cú pháp (Code Style Canonicalization)** là kỹ thuật đã được chứng minh giúp mô hình nhỏ 3B tăng mạnh *Execution Accuracy* ở các bài toán Text-to-SQL / Text-to-Pandas.

### Trụ cột 4 — Đồng bộ 100% `schema_hint` & Thêm Dữ liệu Self-Correction (Multi-turn Repair SFT)
- **Đề xuất:**
  - **Đồng bộ `schema_hint`:** Mọi mẫu trong `train_sft.jsonl` phải đi qua đúng `retriever.truy_xuat_schema()` (thêm dòng `Chỉ tiêu gợi ý liên quan: [...]`) để khớp 100% định dạng input thực tế khi chạy `M4` / `Hybrid`.
  - **Bổ sung ~10% mẫu Self-Correction 2 lượt (Repair SFT):** Lượt 1 cố tình chèn một lỗi phổ biến (`KeyError`, chia 0, thiếu guard `nam_goc > 0`, dùng `import`) → Lượt 2 là phản hồi lỗi từ Sandbox + JSON sửa đúng.
- **Tại sao?**
  - Khi `vnfin-3b` quen đọc `schema_hint` ngay trong SFT, ta **không cần gửi 4 ví dụ ChatML few-shot dài (~1.800 token)** lúc suy luận nữa → **giảm độ trễ p50 từ 6,7s xuống ~1,5–2,0s** trên RTX 4050 (nhanh hơn 3–4×).
  - Hiện `self_correction_rate_pct = 0%` vì model 3B chưa từng được dạy cách đọc traceback để sửa mã. Bổ sung 10% Repair SFT sẽ kích hoạt thực sự sức mạnh của vòng Self-Correction 2 vòng trong `src/tinh_so/ket_noi.py`.

### Trụ cột 5 — Tối ưu Siêu tham số QLoRA trên Colab T4 (`notebooks/finetune_qwen25_coder_3b_qlora.ipynb`)
Đối chiếu cấu hình hiện tại (Cell 8 & Cell 10) và đề xuất tối ưu cho Run 2:

| Tham số | Run 1 hiện tại | Đề xuất Run 2 | Lý do kỹ thuật (Tại sao?) |
|---|---|---|---|
| `LORA_R` / `LORA_ALPHA` | `16` / `32` | **`32` / `64`** (bật `use_rslora=True`) | Tăng dung lượng biểu diễn cho 8 chỉ tiêu + công thức đa bước + song ngữ Anh–Việt; **RSLoRA** chia scale theo $\alpha/\sqrt{r}$ giúp gradient ổn định hơn ở rank cao mà không tăng VRAM đáng kể trên T4 16 GB. |
| `LEARNING_RATE` | `2e-4` | **`1.5e-4`** (cosine, `warmup_ratio=0.08`) | Khi tăng rank lên `r=32` và tăng số mẫu lên `~2.200`, giảm nhẹ LR giúp tránh dao động loss ở cuối epoch và giảm quên kiến thức code gốc của `Qwen2.5-Coder`. |
| `NUM_EPOCHS` | `3` | **`4`** + **`load_best_model_at_end=True`** (`metric_for_best_model="eval_loss"`) | Tự động chọn checkpoint có `eval_loss` tốt nhất thay vì lấy mù epoch cuối → chống overfit tuyệt đối. |
| `LORA_DROPOUT` | `0.05` | **`0.05`** (hoặc `0.0` nếu dùng Unsloth fast kernel) | Giữ regularization nhẹ cho tập ~2.200 mẫu; Unsloth tối ưu tốc độ nhất khi `dropout=0` + `weight_decay=0.01`. |
| `MAX_SEQ_LENGTH` | `1536` | **`2048`** | Bảo đảm các chuỗi hội thoại 4 lượt + mẫu Repair SFT không bao giờ bị cắt cụt JSON ở cuối câu. |
| `fp16` / `bf16` | `fp16=True, bf16=False` | **Giữ nguyên** (`fp16=True` trên T4/P100) | T4 (Turing) không hỗ trợ phần cứng `bf16`; giữ **Response-Only Loss** để 100% gradient tập trung vào JSON đầu ra. |

### Trụ cột 6 — Hậu huấn luyện bằng Execution-Verified Preference Optimization (DPO / ORPO — *Tùy chọn nâng cao*)
- **Đề xuất:**
  - Sau SFT Run 2, chạy `vnfin-3b` sinh `K = 4` ứng viên (`temperature = 0.7`) trên tập train → chấm từng ứng viên bằng **AST Security Sandbox + đối chiếu kết quả số thật trên `data/v2`**.
  - Cặp `(chosen = mã chạy đúng kết quả vàng, rejected = mã lỗi AST/runtime hoặc trả nhầm can_hoi_lai)` → chạy thêm **1 epoch DPO / ORPO** (chỉ mất ~10 phút trên Colab T4).
- **Tại sao?**
  - SFT chỉ học *bắt chước* đáp án đúng (cross-entropy), không phạt trực tiếp việc sinh ra `can_hoi_lai` nhầm hay mã lỗi `KeyError`. **Execution-Verified DPO** dạy trực tiếp mô hình *tránh* các lỗi thực tế mà chính nó hay mắc phải, thường cộng thêm **+5 đến +10% EA** trên các mô hình 3B–7B.

### Trụ cột 7 — Lượng tử hóa & Suy luận tối ưu cho RTX 4050 (`Modelfile` & Ollama)
- **Đề xuất:**
  - Thử nghiệm song song **`Q5_K_M` (~2,35 GB)** và **`Q4_K_M` (~2,0 GB)** — cả hai đều nằm gọn 100% trên **RTX 4050 6 GB VRAM**.
  - Đặt `PARAMETER num_ctx 3072` (đủ cho 0-shot + 4 lượt lịch sử, giảm phân bổ KV-cache không cần thiết so với `4096`) và `PARAMETER num_predict 768`.
- **Tại sao?**
  - Với tác vụ sinh code + JSON nghiêm ngặt, lượng tử hóa 4-bit đôi khi làm lệch xác suất các ký tự cú pháp (`"`, `]`, `}`). **`Q5_K_M`** giữ gần như nguyên vẹn perplexity của bản FP16 (~99,5%) trong khi chỉ tăng ~350 MB VRAM, gần như không đổi tốc độ trên RTX 4050.

### Trụ cột 8 — Kiểm soát Thực nghiệm Nghiêm ngặt (Ablation Run 1 vs Run 2)
- Luôn chạy `python -m src.training.kiem_tra_ro_ri --train outputs/train_sft.jsonl --test danh_gia/golden_test_100.json --clean-out outputs/train_sft_clean.jsonl` trước khi train (bảo đảm `max_sim < 0.85`).
- Lưu đồ thị **Train/Val Loss (300 DPI)** vào `ban_nop/hinh/hinh0_qlora_loss.png`.
- So sánh trực tiếp bảng Ablation 3 mốc trên cùng `golden_test_100.json` (`seed = 42`):
  - `M4-Run1 (0-shot)`: `44,0% EA`
  - `M4-Run1 + 4-shot (Cách 1)`: `72,0% EA` (`p50 = 6,74s`)
  - `M4-Run2 (0-shot, Q5_K_M)`: kỳ vọng **`80–85% EA`** (`p50 < 2,0s`) → `Hybrid` kỳ vọng **`83–88% EA`**.

---

## Phần 3. Đề xuất 5 Hướng Nâng cấp Project lên chuẩn Nghiên cứu Khoa học (NCKH)

Dự án hiện tại đã có **nền tảng kỹ thuật rất hiếm gặp ở đồ án sinh viên** (dữ liệu BCTC kiểm toán thật, AST Sandbox 3 lớp, Provenance, QLoRA 3B offline, Ablation chứng minh Direct CoT bị 26% Hallucination vs 0–1% Neuro-Symbolic). Để nâng thành **bài báo NCKH có tính mới (novelty) gửi VLSP / RIVF / ACIIDS / ACL–EMNLP Findings**, bạn có thể chọn **1 hoặc kết hợp 2** trong 5 hướng sau:

### Hướng 1 (Tiềm năng công bố cao nhất) — **RLVR / GRPO với Phần thưởng Xác minh Thực thi cho Vietnamese Financial Text-to-Pandas**
- **Ý tưởng mới (Novelty):** Áp dụng tinh thần **DeepSeek-R1 / RLVR (Reinforcement Learning with Verifiable Rewards)** lên mô hình nhỏ 3B chạy cục bộ. Thay vì cần Reward Model tốn kém, dùng chính **hệ thống của bạn** làm hàm thưởng xác định đa mục tiêu:
  $$R(y) = 0.2 \cdot R_{\text{JSON}} + 0.2 \cdot R_{\text{AST}} + 0.4 \cdot R_{\text{ExecMatch}} + 0.1 \cdot R_{\text{Provenance}} + 0.1 \cdot R_{\text{Abstain}}$$
- **Câu hỏi nghiên cứu (RQ):** *Liệu RLVR (GRPO) trên mô hình 3B có vượt qua SFT thuần và tiệm cận Cloud LLM (70B+) về cả Execution Accuracy lẫn Selective Abstention trên tiếng Việt tài chính không?*
- **Khả thi:** Dùng `trl.GRPOTrainer` + `Unslot` trên Colab T4/A100 với chính `sandbox_pandas.py` và `truy_vet_nguon()` làm reward function!

### Hướng 2 — **Hiệu chuẩn Độ tin cậy & Định tuyến Chọn lọc (*Uncertainty-Aware Selective Abstention & Hybrid Routing*)**
- **Ý tưởng mới (Novelty):** Thay vì định tuyến bằng rule cứng trong `bo_dinh_tuyen.py`, đo **độ bất định (entropy token / semantic consistency across $K$ samples)** của mô hình 3B để áp dụng **Selective Classification / Conformal Prediction**:
  - Tự tin cao → trả kết quả ngay từ `M4 (3B offline)`.
  - Bất định trung bình → kích hoạt **Self-Correction** hoặc chuyển lên `M3 (Cloud API)`.
  - Bất định cao / ngoài miền → **Abstention** (hỏi lại / từ chối).
- **Thước đo chuẩn NCKH:** Đường cong **Risk–Coverage (AURC)** và **Expected Calibration Error (ECE)** — cực kỳ được ưa chuộng ở các track *Trustworthy / Reliable NLP* (ACL/EMNLP).

### Hướng 3 — **End-to-End Multimodal Scanned-BCTC → Neuro-Symbolic Reasoning (gắn trực tiếp VLSP 2026 ViTNumChart)**
- **Ý tưởng mới (Novelty):** Nghiên cứu bài toán **lan truyền sai số (Error Propagation)** trong hệ thống 2 tầng: *VLM trích bảng từ ảnh PDF scan (tầng 1) → Neuro-Symbolic Pandas Reasoning (tầng 2)*, kết hợp **Accounting-Invariant Constraint Verification** (`TTS == Nợ + VCSH`, tổng cột/hàng) để tự phát hiện và sửa lỗi OCR trước khi suy luận.
- **Đánh giá:** Chạy song song trên **12 BCTC scan thực tế** của nhóm và **VLSP 2026 ViTNumChart** → dễ có bài gửi trực tiếp **VLSP Workshop**!

### Hướng 4 — **Xây dựng & Công bố Bộ Benchmark Mở `ViFinPandas-Bench`** *(Resource Track — LREC / VLSP / ACL Resource)*
- **Ý tưởng mới (Novelty):** Cộng đồng NLP tiếng Việt hiện rất thiếu bộ dữ liệu **Text-to-Pandas tài chính chuẩn TT200 có truy vết trang PDF + hội thoại đa lượt + nhiễu ngôn ngữ (không dấu, code-switching) + nhãn Abstention**.
- **Mở rộng đề xuất:**
  - Tăng từ 4 mã lên **20–30 doanh nghiệp VN30** đa ngành (Bán lẻ, Ngân hàng, Bất động sản, Thép, Công nghệ), **5 năm (`2021–2025`)**, **15–20 chỉ tiêu TT200**.
  - Xây bộ **500–1.000 câu test chuẩn** (có kiểm định đồng thuận liên người gán nhãn **Cohen's $\kappa \ge 0.85$**), công bố mở trên HuggingFace + GitHub kèm bảng xếp hạng 6–8 mô hình (Qwen2.5-Coder 3B/7B, Llama-3.1-8B, DeepSeek, Gemini, GPT).

### Hướng 5 — **Truy vết Nguồn hình thức (*Column/Cell-Level Data Lineage*) & Kiểm chứng NLG không ảo giác**
- **Ý tưởng mới (Novelty):** Mở rộng `truy_vet_nguon()` từ mức tập thực thể `(ma, nam, chi_tieu)` lên **đồ thị truy vết từng ô (*Cell-Level Provenance Graph*)** bằng phân tích luồng dữ liệu trên AST của `def solve(df):`, kết hợp `verify_commentary_numbers()` để chứng minh **0% Hallucination ở cả tầng Tính toán lẫn tầng Diễn đạt NLG**.

---

## Phần 4. Cấu trúc Bài báo NCKH Đề xuất (Nếu viết Paper từ Dự án này)

1. **Abstract & Introduction:** Bài toán QA tài chính tiếng Việt, khoảng trống giữa Direct CoT (26% ảo giác) và triển khai offline bảo mật; 3 đóng góp chính.
2. **Related Work:** FinQA, ConvFinQA, DataBench (SemEval-2025), ViNumQA (VLSP 2025), Code-LLM & RLVR.
3. **Dataset & Benchmark (`ViFinPandas`):** Quy trình trích PDF scan có kiểm định bất biến kế toán TT200, phân tầng 7 nhóm câu hỏi, đo Cohen's $\kappa$ và chứng minh 0% Data Leakage.
4. **Methodology:** Kiến trúc Neuro-Symbolic 5 tầng (Rewriter → Retriever/Abstention → QLoRA/GRPO 3B → 3-Layer AST Sandbox + Self-Correction → Provenance & Grounded NLG Verifier).
5. **Experimental Setup:** 5 chế độ (`M0–M4, Hybrid`), `seed=42`, `temperature=0`, thước đo PA/EA/Hallucination/Abstention F1/AURC/Latency, thêm 2 External Benchmarks (`DataBench Lite`, `ConvFinQA dev`).
6. **Results & Ablation Study:** Bảng so sánh chính + Ablation từng thành phần (bỏ Rewriter, bỏ Retriever, bỏ Self-Correction, SFT vs DPO/GRPO, Q4 vs Q5).
7. **Error Analysis & Case Studies:** Manual Error Taxonomy (6 nhóm lỗi) + 4 ví dụ minh họa sâu.
8. **Limitations & Ethics Statement:** Giới hạn miền dữ liệu, bảo mật thực thi mã, tuyên bố không khuyến nghị đầu tư (*Financial Disclaimer*).
