# AI Financial Data Assistant | Quy ước Kiến trúc, Hợp đồng & Kế hoạch Triển khai v2 (7 Ngày)

> **Tài liệu liên quan:** [README.md](README.md) · [Kế hoạch 7 ngày chi tiết (Nguồn gốc — Chỉ đọc)](docs/ke_hoach_cong_viec_7_ngay_chi_tiet.md) · Kế hoạch từng thành viên trong `docs/`

**Người dùng mục tiêu** là người chuẩn bị bản tin doanh nghiệp cho câu lạc bộ đầu tư hoặc nhóm nghiên cứu tài chính. Trước buổi họp, họ cần biết doanh nghiệp nào đáng đọc kỹ báo cáo, con số nào dẫn tới kết luận, công thức Pandas nào đã chạy và trang PDF nào dùng để kiểm chứng. Sản phẩm hoàn thiện trọn vẹn quy trình từ **câu hỏi tiếng Việt tự do (đơn lượt hoặc hội thoại đa lượt)** → **thực thi Pandas an toàn có truy vết nguồn PDF** → **phiếu HTML ngoại tuyến không ảo giác (0% NLG Hallucination)**.

---

## 1. Nền tảng khoa học & Nguyên tắc kế thừa `v1 → v2`

Hệ thống được nâng cấp lên kiến trúc **Neuro-Symbolic NLP / DL / LLM** dựa trên 4 công trình nghiên cứu chuẩn mực:
1. **FinQA (EMNLP 2021):** Tách suy luận tài chính thành bước *Schema Retrieval* + sinh chương trình tính toán thay vì đoán số trực tiếp.
2. **ConvFinQA (EMNLP 2022):** Bổ sung *Multi-turn Query Rewriter* giải tham chiếu & tỉnh lược qua nhiều lượt hội thoại (lịch sử 4 lượt).
3. **Text-to-Pandas / DataBench (SemEval-2025 Task 8):** Sinh mã `def solve(df):`, thực thi trong *AST Sandbox*, kết hợp *Execution-Feedback Self-Correction* và *Execution-Verified Rejection Sampling*.
4. **ViNumQA (VLSP 2025):** Đánh giá song song **Program Accuracy (PA)** và **Execution Accuracy (EA)**, kết hợp **Fine-tune QLoRA** mô hình nhỏ chạy offline cho tiếng Việt.

### Nguyên tắc kế thừa bắt buộc từ nền tảng `v1`
- **Bảo toàn Baseline `M0`:** Giữ nguyên toàn bộ `data/v1/` (48 ô thật đã kiểm), toàn bộ **40 unit test cũ** và `src/hieu_cau/doc_cau_hoi.py` (chỉ vá 5 lỗi nghiêm trọng) làm Baseline `M0` cho bảng Ablation và nhánh chạy nhanh (`< 5ms`) trong Hybrid Router.
- **Giữ nguyên ví dụ đối chứng Công ty A (`MINH_HOA_v1`, đơn vị tỷ đồng):** dùng để kiểm công thức tăng trưởng, biên lãi gộp, thiếu dữ liệu và chuyển phiên bản mà không làm nhiễm dữ liệu doanh nghiệp thật.

| Chỉ tiêu (Ví dụ Công ty A — tỷ đồng) | 2024 | 2025 | Kết quả kiểm chứng bắt buộc |
|---|---:|---:|---|
| Doanh thu thuần | 100 | 120 | Tăng `20,00%` (`+20,00` tỷ đồng) |
| Lợi nhuận gộp | 25 | 24 | Tỷ lệ lãi gộp giảm từ `25,00%` xuống `20,00%` (`−5,00` đpt) |
| Lợi nhuận sau thuế | 8 | 9 | Dương (`> 0`) |
| Tiền thuần từ hoạt động kinh doanh | 6 | −3 | Âm (`< 0`) → thỏa điều kiện lãi dương nhưng tiền HĐKD âm |

- **Hạ tầng huấn luyện & suy luận:** Fine-tune QLoRA trên Google Colab Free (`T4 15–16 GB`) hoặc Kaggle Free (`P100 16 GB` / `2×T4 30 GB`); suy luận 100% offline bằng bản lượng tử hóa **GGUF `Q4_K_M`** (~2 GB) qua **Ollama** (`vnfin-3b`).

---

## 2. Kiến trúc hệ thống Neuro-Symbolic v2

```mermaid
flowchart TD
    PDF["12 BCTC PDF Scan (0 text)"] --> DOC["Document-AI: VLM + Accounting Constraint Re-prompt (Duc)"]
    DOC -->|"so_lieu_draft.csv + 12 PNG"| QA["Kiem tay 100% 48 o moi + Chot data/v2 (Hung)"]
    QA --> DB[("data/v2: 96 o hop le + nguon.csv + danh_muc.csv")]
    U["Nguoi dung: Cau hoi TV + Danh sach ma + Lich su 4 luot"] --> RW["ConvFinQA Query Rewriter (Duc Anh)"]
    RW --> RET["FinQA Semantic Schema Retriever & Abstention (Duc Anh)"]
    RET -->|"Mo ho / Ngoai pham vi"| ASK["Hoi lai / Tu choi (Abstention)"]
    RET -->|"Hop le + Top-k Schema"| RT["Hybrid Router (Duc Anh)"]
    RT -->|"Don gian v1 (M0)"| RB["Rule-based Baseline (< 5ms)"]
    RT -->|"Tu do / v2 / Da buoc"| GEN["Text-to-Pandas: LLM API (M3) / QLoRA 3B GGUF (M4 - Duc)"]
    GEN -->|"JSON nlp-v2.0 + def solve(df)"| AST["AST Security Sandbox + Self-Correction 2 vong (Hoan)"]
    DB --> AST
    AST -->|"Loi runtime / schema"| GEN
    AST -->|"OK"| PROV["Provenance Auto-Tracker: gan ma_nguon -> Trang PDF"]
    RB --> PROV
    PROV --> UI["Web UI v2 (Multi-session) + Benchmarks PA/EA (Huong)"]
    PROV --> SHEET["Phieu HTML v2 + Grounded NLG Verifier (Hung)"]
```

### 5 Chế độ Suy luận (phục vụ vận hành & bảng Ablation)

| Mã | Tên chế độ (`che_do`) | Mô tả kỹ thuật | Vai trò |
|---|---|---|---|
| **M0** | `rule` | `src/hieu_cau/doc_cau_hoi.py` (rule-based `< 5ms`) | Baseline v1 & nhánh nhanh của `hybrid` |
| **M1** | `direct_cot` | Truyền thẳng CSV vào LLM tự tính nhẩm (không chạy Pandas) | **Chỉ dùng cho Ablation** đo *Hallucination Rate* |
| **M2/M3** | `llm_api` | Few-shot Text-to-Pandas qua Gemini / OpenAI-compatible API + AST Sandbox | Upper-bound cloud LLM & nhánh dự phòng |
| **M4** | `qlora_local` | `Qwen2.5-Coder-3B-Instruct` Fine-tune QLoRA (GGUF `Q4_K_M` qua Ollama `vnfin-3b`) + AST Sandbox | Suy luận **100% offline / bảo mật dữ liệu nội bộ** |
| **Hybrid** | `hybrid` | Rewriter → Retriever/Abstention → `M0` cho câu v1 đơn giản, `M4` (fallback `M3`) cho câu phức tạp | **Chế độ mặc định trên Web UI v2** |

---

## 3. Phân công sở hữu tệp độc quyền (Không chồng chéo)

> **Lưu ý chuyển vai `v1 → v2`:** So với giai đoạn `v1`, nhóm đã hoán đổi phạm vi giữa **Đức Anh** và **Hưởng**, đồng thời chuyển quyền Data QA sang **Hưng** để **Đức** tập trung Document-AI & QLoRA. Mọi thành viên và AI coding agent **bắt buộc** tuân thủ bảng sở hữu v2 dưới đây; **tuyệt đối không sửa tệp ngoài thư mục sở hữu**.

| Thành viên | MSSV | Nhánh Git | Thư mục / Tệp sở hữu độc quyền (được sửa) | Chỉ đọc từ người khác | Tài liệu riêng |
|---|---|---|---|---|---|
| **Trịnh Minh Đức** | `24022298` | `duc/docai-qlora` | `src/doc_ai/`, `src/training/`, `notebooks/`, `data/v2/*_draft.csv`, `data/vlm_extraction_eval.csv`, `data/sft_sample_50.jsonl` | `data/BCTC_raw_pdf/`, `data/danh_muc.csv`, `data/v2/so_lieu.csv`, `src/tinh_so/sandbox_pandas.py`, `danh_gia/golden_test_100.json` | [Việc của Đức](docs/trinh-minh-duc.md) |
| **Lê Đức Anh** | `24022250` | `ducanh/nlp-core` | `src/hieu_cau/` | `data/danh_muc.csv`, model QLoRA/GGUF & prompt train (Đức) | [Việc của Đức Anh](docs/le-duc-anh.md) |
| **Nguyễn Tiến Hoan** | `24022334` | `hoan/sandbox-eval` | `src/tinh_so/`, `scripts/run_eval.py`, `requirements*.txt`, `.gitignore`, `AGENTS.md` | `data/v1/`, `data/v2/`, `src/hieu_cau/`, `danh_gia/*.json`, `danh_gia/external_eval.py` | [Việc của Hoan](docs/nguyen-tien-hoan.md) |
| **Nguyễn Tiến Hưởng** | `24022352` | `huong/app-benchmark` | `app/`, `danh_gia/` | `src/tinh_so/`, `src/phieu/`, `data/v1/`, `data/v2/` | [Việc của Hưởng](docs/nguyen-tien-huong.md) |
| **Đỗ Duy Hưng** | `24022346` | `hung/dataqa-phieu-report` | `src/phieu/`, `data/danh_muc.csv`, `data/v1/`, `data/v2/so_lieu.csv`, `data/v2/nguon.csv`, `data/lich_su_cap_nhat.md`, `data/sft_audit_log.csv`, `scripts/ve_bieu_do.py`, `ban_nop/`, `README.md` | `data/v2/*_draft.csv` & `data/sft_sample_50.jsonl` (Đức), `danh_gia/*.csv` (Hưởng/Hoan) | [Việc của Hưng](docs/do-duy-hung.md) |

- Trong `docs/`, mỗi thành viên chỉ sửa tệp mang tên mình. **Cấm sửa** `docs/ke_hoach_cong_viec_7_ngay_chi_tiet.md` (tài liệu quy chuẩn tổng chỉ đọc).
- Nếu cần thay đổi hợp đồng giao diện chung, gửi **Hoan** một ví dụ trước/sau để cập nhật `AGENTS.md` & `src/tinh_so/mau_ban_giao.md` và thông báo đồng bộ cho các bên liên quan.

---

## 4. Hợp đồng giao diện v2 (Chốt cứng trước khi lập trình)

### 4.1. Quy chuẩn dữ liệu `data/v2/` (96 ô = 4 mã × 3 năm × 8 chỉ tiêu)
Phạm vi 4 doanh nghiệp bán lẻ niêm yết HOSE: **`MWG`, `FRT`, `PNJ`, `DGW`** trong **3 năm `2023–2025`**, báo cáo tài chính **hợp nhất năm đã kiểm toán**.

- **4 chỉ tiêu kế thừa từ `v1` (BCKQKD & BCLCTT):** `doanh_thu_thuan` (Mã 10), `loi_nhuan_gop` (Mã 20), `loi_nhuan_sau_thue` (Mã 60 — toàn doanh nghiệp hợp nhất, **không lấy Mã 61**), `tien_thuan_hdkd` (Mã 20 BCLCTT).
- **4 chỉ tiêu mới từ Bảng Cân đối Kế toán hợp nhất (trang 6–8 của 12 PDF):**

| `ma_chuan` | `ten_hien_thi` | `ten_goi_khac` (trong `data/danh_muc.csv`) | Mã số TT200 |
|---|---|---|---|
| `tong_tai_san` | Tổng tài sản | Tổng cộng tài sản; Tổng tài sản; TTS; Total Assets | Mã 270 |
| `no_phai_tra` | Nợ phải trả | Tổng nợ; Nợ phải trả; Total Liabilities | Mã 300 |
| `von_chu_so_huu` | Vốn chủ sở hữu | VCSH; Vốn chủ; Equity; Total Equity | Mã 400 |
| `hang_ton_kho` | Hàng tồn kho | Tồn kho; Hàng tồn kho thuần; Inventory | Mã 140 |

- **Bất biến kế toán bắt buộc (12/12 cặp mã–năm):** `tong_tai_san == no_phai_tra + von_chu_so_huu` (chính xác từng đồng).
- **Tên tệp PDF cục bộ chuẩn hóa:** `{MA}_{NAM}_BCTC_HN_KT.pdf` (vd. `MWG_2023_BCTC_HN_KT.pdf`), khai báo tường minh trong cột mới `tep_pdf_cuc_bo` của `nguon.csv`.
- **Đơn vị thống nhất:** `dong` ở cả `danh_muc.csv`, `so_lieu.csv`, `nguon.csv`. Số `0` là giá trị hợp lệ; ô thiếu có trạng thái và lý do riêng.

### 4.2. Đầu ra của `src/hieu_cau/` — Hợp đồng `nlp-v2.0` (Đức Anh → Hoan)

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

- Khi `che_do == "rule"` (`M0`): trả `yeu_cau` theo định dạng `huong-de-xuat-0.1`, `pandas_code = null`.
- Khi `trang_thai in {"can_hoi_lai", "ngoai_pham_vi"}`: `pandas_code = null`, `yeu_cau = null`, `thong_diep` ghi rõ câu hỏi làm rõ hoặc lý do từ chối.

### 4.3. Quy ước hậu tố cột & Định dạng hiển thị (Đồng bộ UI của Hưởng ↔ Phiếu của Hưng)
Mọi phép tính thực hiện trên **đơn vị đồng (`dong`)**, so sánh điều kiện thực hiện **trước khi làm tròn**; chỉ quy đổi và làm tròn ở tầng trình bày:
- `*_dong`: tiền theo đồng → quy đổi theo `don_vi_hien_thi` (`dong`, `trieu_dong`, `ty_dong`), làm tròn **2 chữ số thập phân** (trừ `dong` là số nguyên).
- `*_pct`: tỷ lệ phần trăm đã nhân 100 (`19.88` → `19,88%`).
- `*_diem_pct`: chênh lệch điểm phần trăm (`-0.64` → `−0,64 đpt`).
- `*_lan`: hệ số lần (`1.45` → `1,45 lần`).

### 4.4. Trường mở rộng trong phản hồi `src/tinh_so/` (Hoan → Hưởng & Hưng)
Giữ nguyên toàn bộ trường trong [src/tinh_so/mau_ban_giao.md](src/tinh_so/mau_ban_giao.md), bổ sung **5 trường tùy chọn**:
- `che_do_nlp`, `cau_hoi_viet_lai`, `pandas_code`, `so_vong_sua`, `thoi_gian_ms`.

---

## 5. Cấu trúc thư mục dự án

```text
ai-financial-data-assistant/
├── AGENTS.md                        # Quy ước kiến trúc, hợp đồng & vận hành (file này)
├── README.md                        # Tài liệu tổng quan, cài đặt, chạy offline & tái lập thực nghiệm (Hưng)
├── requirements.txt                 # Thư viện runtime Web App + NLP nhẹ (Hoan)
├── requirements-train.txt           # [v2] Thư viện Document-AI, QLoRA, Eval & Charts (Hoan)
├── .gitignore                       # Chặn trọng số model, ảnh PDF tạm, log/cache (Hoan)
├── docs/
│   ├── ke_hoach_cong_viec_7_ngay_chi_tiet.md   # Kế hoạch gốc 7 ngày (CHỈ ĐỌC — CẤM SỬA)
│   ├── trinh-minh-duc.md            # Kế hoạch chi tiết của Đức
│   ├── le-duc-anh.md                # Kế hoạch chi tiết của Đức Anh
│   ├── nguyen-tien-hoan.md          # Kế hoạch chi tiết của Hoan
│   ├── nguyen-tien-huong.md         # Kế hoạch chi tiết của Hưởng
│   └── do-duy-hung.md               # Kế hoạch chi tiết của Hưng
├── data/
│   ├── BCTC_raw_pdf/                # 12 BCTC PDF scan chuẩn hóa tên {MA}_{NAM}_BCTC_HN_KT.pdf (Hưng)
│   ├── danh_muc.csv                 # 4 mã + 8 chỉ tiêu TT200, don_vi_chuan = dong (Hưng)
│   ├── lich_su_cap_nhat.md          # [v2] SHA-256 & nhật ký phiên bản v1, v2, MINH_HOA_v2 (Hưng)
│   ├── vlm_extraction_eval.csv      # [v2] Ablation VLM Zero-shot vs Constraint Re-prompt (Đức)
│   ├── sft_sample_50.jsonl          # [v2] 50 mẫu train SFT trích xuất để audit (Đức)
│   ├── sft_audit_log.csv            # [v2] Human Audit 50 mẫu SFT + % Clean Rate (Hưng)
│   ├── v1/                          # 48 ô thật baseline (giữ nguyên làm đối chứng M0)
│   └── v2/                          # [v2] 96 ô (4 mã × 3 năm × 8 chỉ tiêu) + *_draft.csv (Đức → Hưng chốt)
├── notebooks/
│   └── finetune_qwen25_coder_3b_qlora.ipynb    # [v2] Notebook QLoRA Colab/Kaggle + export GGUF (Đức)
├── scripts/
│   ├── run_eval.py                  # [v2] CLI thực nghiệm tái lập seed=42 (Hoan)
│   └── ve_bieu_do.py                # [v2] Xuất 4 biểu đồ 300 DPI từ danh_gia/*.csv (Hưng)
├── src/
│   ├── doc_ai/                      # [v2 - Đức] extract_bctc.py (VLM + Constraint Re-prompting)
│   ├── training/                    # [v2 - Đức] tao_du_lieu_sft.py, kiem_tra_ro_ri.py, Modelfile
│   ├── hieu_cau/                    # [Đức Anh] __init__.py, doc_cau_hoi.py (M0), cau_thu.csv,
│   │                                #           viet_lai_cau.py, retriever.py, sinh_pandas.py,
│   │                                #           bo_dinh_tuyen.py, test_doc_cau_hoi.py, test_nlp_v2.py
│   ├── tinh_so/                     # [Hoan] du_lieu.py, phep_tinh.py, tra_loi.py, ket_noi.py,
│   │                                #        sandbox_pandas.py, mau_ban_giao.md,
│   │                                #        test_tinh_so.py, test_ket_noi.py, test_sandbox.py
│   └── phieu/                       # [Hưng] loi_nhan_xet.py (+ verify_commentary_numbers),
│                                    #        mau_phieu.html, xuat_phieu.py, xuat_du_lieu_that.py,
│                                    #        test_phieu.py, test_phieu_that.py, test_phieu_v2.py
├── app/                             # [Hưởng] man_hinh.py (multi-session), phien_lam_viec.py,
│                                    #         phieu_adapter.py, static/{index.html, app.js, styles.css}
├── danh_gia/                        # [Hưởng] cach_cham.md, external_eval.py, golden_test_100.json,
│                                    #         ket_qua_ablation.csv, ket_qua_databench.csv,
│                                    #         ket_qua_convfinqa.csv, ket_qua.csv (24 câu kín),
│                                    #         dung_thu_nguoi_dung.csv
└── ban_nop/                         # [Hưng] bao_cao.md (8 chương), huong_dan.md, slide.pdf,
                                     #        kich_ban_trinh_bay.md, error_taxonomy.csv,
                                     #        hinh/ (4 biểu đồ 300 DPI), phieu_mau/, phieu_that/
```

---

## 6. Lịch trình 7 ngày & Mốc đồng bộ 22:00 hằng ngày

| Ngày | Mốc bàn giao bắt buộc (22:00) | Critical Path (Đường găng bàn giao) |
|---|---|---|
| **Ngày 1** | Vá sạch lỗi cũ (`M0`, multi-session UI, đơn vị phiếu), đổi tên 12 PDF, xuất bản nháp VLM `data/v2/*_draft.csv`. | **Đức → Hưng:** `so_lieu_draft.csv` + 12 PNG CĐKT. **Đức ↔ Đức Anh:** chốt System Prompt `nlp-v2.0`. |
| **Ngày 2** | Chốt `data/v2/` (96/96 ô thỏa `TTS == Nợ + VCSH`); hoàn thiện `sandbox_pandas.py`, `viet_lai_cau.py`, `retriever.py`, `external_eval.py`. | **Hưng → Toàn đội:** `data/v2/so_lieu.csv` & `nguon.csv`. **Hoan → Đức:** `sandbox_pandas.py` để lọc SFT. |
| **Ngày 3** | Có tập Train SFT sạch (100% AST pass + Dedup), chạy QLoRA Run 1, hoàn thiện `M3`, Self-Correction 2 vòng, Provenance Auto-Tracker, UI v2, Phiếu v2 + NLG Verifier. | **Đức → Hưng:** `sft_sample_50.jsonl` audit. **Đức Anh ↔ Hoan → Hưởng/Hưng:** chạy trọn `xu_ly_cau_hoi_v2()`. |
| **Ngày 4** | Xong QLoRA offline (`vnfin-3b` GGUF + HF Hub), ghép đủ 5 chế độ (`M0–M4, Hybrid`), chốt `golden_test_100.json` (0% leakage), khóa riêng 24 câu kín, xong khung `run_eval.py` & `ve_bieu_do.py`. | **Đức → Đức Anh:** `vnfin-3b` Ollama. **Hưởng → Đức:** `golden_test_100.json` kiểm `max_sim < 0.85`. |
| **Ngày 5** | Hoàn tất **100% số đo thực nghiệm thật** (`vn_bctc`, `databench_lite`, `convfinqa`, 24 câu kín), xuất 4 biểu đồ 300 DPI & bộ phiếu thật `v2`. | **Hoan/Hưởng → Hưng:** toàn bộ `danh_gia/*.csv` + JSONL logs dự đoán sai. |
| **Ngày 6** | Họp **Manual Error Taxonomy** (30–50 lỗi), hoàn tất dùng thử 2 người (crossover), chốt `README.md`, Báo cáo 8 chương, `slide.pdf`, kịch bản 9–10 phút. | **Đức/Đức Anh/Hoan/Hưởng → Hưng:** số liệu & đoạn viết mục phụ trách. |
| **Ngày 7** | Cài mới sạch và chạy pass 100% trên **máy tính thứ hai** theo `README.md`; diễn tập 9–10 phút & luyện 5 câu phản biện. | **Hoan + Hưởng + Toàn đội:** nghiệm thu 10/10 checklist trước khi nộp. |

---

## 7. Quy tắc kỹ thuật, Bảo mật, Tái lập ML & Git (Bắt buộc cho Người & AI Agent)

1. **Bảo mật thực thi mã (`sandbox_pandas.py`):**
   - **Cấm tuyệt đối** dùng `exec()`/`eval()` trần trên code do LLM sinh. Phải qua đủ 3 lớp: AST Static Validator (chặn `Import`, `With`, `While`, thuộc tính `_dunder`, `open`/`eval`/`exec`/`getattr`/`os`/`sys`, Pandas IO/eval), Restricted Builtins trên `df.copy(deep=True)`, Timeout `3.0s` tương thích **Windows** (không dùng `signal.SIGALRM`), và `NaN`/`Inf` Guard (`json.dumps(..., allow_nan=False)`).
2. **Tái lập ML & Chống rò rỉ dữ liệu:**
   - Mọi kịch bản eval, chia tập và lấy mẫu bắt buộc cố định **`seed = 42`** và **`temperature = 0.0, do_sample = False`**.
   - Fine-tune QLoRA trên T4/P100 bắt buộc đặt **`fp16 = True, bf16 = False`** và dùng **Response-Only Loss**.
   - System Prompt của `M4 (qlora_local)` trong `src/hieu_cau/sinh_pandas.py` phải **khớp nguyên văn từng ký tự** với `train_sft.jsonl`.
   - **Tuyệt đối không dùng** split `dev`/`test` của DataBench/ConvFinQA, bộ `golden_test_100.json`, hay **24 câu kín** để huấn luyện hoặc tinh chỉnh prompt. Xác minh `max_sim < 0.85` bằng `kiem_tra_ro_ri.py`.
3. **Trung thực khoa học & 0% NLG Hallucination:**
   - **Tuyệt đối không bịa số liệu đánh giá, không làm tròn che giấu lỗi, không loại câu lỗi/timeout khỏi mẫu số.** Bảo toàn nguyên vẹn kết quả lượt chấm đầu tiên trên 24 câu kín.
   - Lời nhận xét chỉ mô tả số liệu kiểm chứng được qua `verify_commentary_numbers()` — **không suy đoán nguyên nhân kinh doanh và không đưa ra khuyến nghị đầu tư**.
   - Tăng trưởng `%` chỉ tính khi năm gốc `> 0`; tỷ lệ biên/ROE/ROA chỉ tính khi mẫu số `> 0`. Phân biệt rạch ròi *"đã kiểm đủ nhưng không có mã thỏa"* với *"chưa đủ dữ liệu để kết luận"*.
4. **Quy tắc Git & Môi trường:**
   - Không push trực tiếp lên `main`; mỗi đầu việc mở PR từ nhánh cá nhân và chỉ chứa tệp trong phạm vi sở hữu.
   - **Cấm commit** trọng số mô hình (`*.gguf`, `*.safetensors`, `*.bin`, `*.pt`), ảnh cắt PDF tạm (`data/tmp_pages/`), cache/log (`outputs/`, `wandb/`), API keys (`.env`), hay đường dẫn máy cá nhân vào tài liệu/code.

---

## 8. Checklist nghiệm thu cuối Ngày 7 (10/10 trước khi nộp)

- [ ] `python -m unittest discover -s src -v` pass **100%** (40 test cũ + AST Sandbox + NLP v2 + Phiếu v2 & NLG Verifier).
- [ ] `python scripts/run_eval.py` tái lập trọn bộ bảng điểm với `seed = 42`.
- [ ] `data/v2/` đủ **96/96 ô** thỏa 100% đẳng thức `tong_tai_san == no_phai_tra + von_chu_so_huu`, 12 PDF sạch đuôi `.pdf.pdf`, có `data/lich_su_cap_nhat.md` và `data/sft_audit_log.csv`.
- [ ] Có bảng **VLM Scanned-PDF Extraction Accuracy** (`data/vlm_extraction_eval.csv`: Zero-shot vs Constraint Re-prompt).
- [ ] Notebook QLoRA chạy sạch trên Colab/Kaggle, có biểu đồ **Train/Val Loss (300 DPI)**, adapter trên HuggingFace Hub và bản GGUF `Q4_K_M` chạy offline qua Ollama (`vnfin-3b`).
- [ ] UI Web v2 và Phiếu HTML v2 đồng bộ **100% đơn vị (`đồng / triệu / tỷ`) và làm tròn 2 chữ số**, chạy multi-session không đè ngữ cảnh.
- [ ] Có đủ số đo thật cho: **DataBench Lite (250 dev)**, **ConvFinQA `dev` (~200 lượt)**, **VN-BCTC 100 câu (`M0–M4, Hybrid`)**, **24 câu kín (`danh_gia/ket_qua.csv`)** và **Dùng thử 2 người (`danh_gia/dung_thu_nguoi_dung.csv`)**.
- [ ] Đã kiểm chứng **0% Data Leakage** (`max_sim < 0.85`) giữa `train_sft.jsonl` và các tập test.
- [ ] Có đủ **4 biểu đồ 300 DPI** (`ban_nop/hinh/`) + **Manual Error Taxonomy (30–50 lỗi)** (`ban_nop/error_taxonomy.csv`) + mục **Limitations & ACL Ethics** trong báo cáo 8 chương và slide.
- [ ] Đã cài mới sạch và chạy không lỗi trên **máy tính thứ hai** theo `README.md`, không dính đường dẫn cá nhân hay tệp trọng số nặng trong Git.
