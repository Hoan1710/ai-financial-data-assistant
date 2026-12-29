# Kịch bản Trình bày 9 phút 30 giây — Phiên bản v2 (Neuro-Symbolic NLP / LLM)

> Nội dung trình chiếu tại `ban_nop/slide_noi_dung.json` và `ban_nop/slide.pdf` (8 slide 16:9). Toàn bộ số liệu trích từ kết quả thực nghiệm thật (`seed = 42`) tại `danh_gia/ket_qua_ablation.csv`, `data/v2/` và `ban_nop/error_taxonomy.csv`.

1. **Nguyễn Tiến Hoan · 0:00–1:45 · Slide 1–2 (Mở màn — Kiến trúc & Bảo mật):**
   - Nêu bài toán thực tế chuẩn bị bản tin doanh nghiệp và 4 hạn chế của LLM tính nhẩm (*Direct CoT*).
   - Giới thiệu kiến trúc Neuro-Symbolic kế thừa FinQA, ConvFinQA, DataBench, ViNumQA.
   - Trình bày **AST Security Sandbox 3 lớp** (12/12 test bảo mật), **Self-Correction 2 vòng** và **Provenance Auto-Tracker**.

2. **Trịnh Minh Đức · 1:45–3:45 · Slide 3 (Dữ liệu v2 & QLoRA Offline):**
   - Giới thiệu 12 BCTC hợp nhất kiểm toán (`MWG, FRT, PNJ, DGW`, `2023–2025`) và bản `data/v2/` gồm **96 ô hợp lệ** thỏa **12/12** đẳng thức `tong_tai_san == no_phai_tra + von_chu_so_huu` (lệch 0 đồng).
   - Trình bày pipeline Fine-tune **QLoRA `Qwen2.5-Coder-3B-Instruct`** (4-bit NF4, Response-Only Loss, lọc qua AST Sandbox) và đóng gói **GGUF `Q4_K_M` (~2 GB)** chạy 100% offline qua Ollama (`vnfin-3b`).

3. **Lê Đức Anh · 3:45–5:30 · Slide 4 (NLP v2 & Demo live):**
   - Giải thích **ConvFinQA Query Rewriter (4 lượt)**, **FinQA Retriever & Abstention** và **Hybrid Router 5 chế độ**.
   - Demo sống trên `python -m app.man_hinh` (chọn bản `v2`, chế độ `hybrid`): hỏi *"ROE của DGW năm 2025 là bao nhiêu?"*, hỏi nối tiếp *"Còn năm 2024 thì sao?"*, và thử 1 câu mơ hồ (*"MWG năm 2025 lãi bao nhiêu?"*) để thấy cơ chế hỏi lại an toàn.

4. **Nguyễn Tiến Hưởng · 5:30–7:30 · Slide 5–6 (Thực nghiệm Ablation & Robustness):**
   - Trình bày bảng Ablation 100 câu (`seed = 42`): `M1 Direct CoT` bị **26,0% Hallucination**, trong khi sau P0+P1 nhánh offline đạt **0,0% Hallucination** (`M4 QLoRA 3B`: **72,0% EA**, **`Hybrid` thuần offline `HYBRID_OFFLINE_ONLY=1`: 82,0% EA — ngang Cloud `M3` & Abstention F1 = 0,8095 cao nhất**).
   - Nêu kết quả ngoài miền (`DataBench Lite 250 dev`: `81,6%` / `53,6%`; `ConvFinQA 200 dev`: `36,0% → 68,5%` nhờ lịch sử; **24/24 câu kín `DAT`**) và UI v2 quick 32 câu (`Hybrid`: **75,0% EA**, p50 **12,46 ms**).

5. **Đỗ Duy Hưng · 7:30–9:30 · Slide 7–8 (Phiếu HTML v2, Error Taxonomy & Kết luận):**
   - Tắt server, mở phiếu HTML v2 ngoại tuyến trong `ban_nop/phieu_that/` cho thấy mã Pandas đã escape XSS, đơn vị chuẩn 2 chữ số, nhãn `Hệ thống hiểu:`, ghi chú quy ước **ROE/ROA cuối kỳ**, câu chốt tất định và **Grounded NLG Verifier (`0%` NLG Hallucination)**; nêu mốc **154 unit & integration test (153 pass, 1 skipped, 0 fail)**.
   - Tóm tắt **69 lỗi thật** trong `ban_nop/error_taxonomy.csv`, nêu trung thực các giới hạn còn lại (dùng thử 2 người & kiểm máy thứ hai) và cam kết đạo đức AI (**không khuyến nghị đầu tư**).
