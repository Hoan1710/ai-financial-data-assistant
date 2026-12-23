# AI Financial Data Assistant (FinSight VN)

**Trợ lý Hỏi đáp Số liệu Báo cáo Tài chính Việt Nam theo Kiến trúc Neuro-Symbolic NLP / DL / LLM**

> Chuyển câu hỏi tiếng Việt tự nhiên (đơn lượt hoặc hội thoại đa lượt, có dấu, không dấu hoặc code-switching Anh–Việt) thành chương trình **Pandas** thực thi trong **AST Security Sandbox**, tự động truy vết ngược từng con số tới đúng **trang PDF báo cáo kiểm toán**, và xuất **phiếu so sánh HTML ngoại tuyến** với **0% NLG Hallucination**.

> [!NOTE]
> **Trạng thái hiện tại của kho mã nguồn:**
> - **Phiên bản `v1` (Baseline `M0`) & `v2` (Neuro-Symbolic NLP / DL / LLM):** Đã hoàn thiện tích hợp trọn bộ trên `main` (`data/v2/` gồm **96 ô hợp lệ** từ 12 BCTC kiểm toán 2023–2025 thỏa **12/12** đẳng thức `tong_tai_san == no_phai_tra + von_chu_so_huu`, AST Security Sandbox 3 lớp, Self-Correction 2 vòng, Provenance Auto-Tracker, ConvFinQA Rewriter, FinQA Retriever & Abstention, Hybrid Router 5 chế độ, QLoRA `Qwen2.5-Coder-3B` GGUF chạy offline qua Ollama, Phiếu HTML v2 + Grounded NLG Verifier, đạt **98/98 unit & integration test**).
> - **Thực nghiệm VN-BCTC 100 câu (`seed = 42`):** Đã đo đầy đủ cả 5 chế độ (`M0–M4, Hybrid`) trong [danh_gia/ket_qua_ablation.csv](danh_gia/ket_qua_ablation.csv), xuất 4 biểu đồ 300 DPI (`ban_nop/hinh/`) và phân loại 69 lỗi thực tế trong [ban_nop/error_taxonomy.csv](ban_nop/error_taxonomy.csv). Các hạng mục chưa chạy thực tế (External Benchmarks, 24 câu kín, dùng thử 2 người) được ghi rõ trạng thái trung thực.

---

## Mục lục

1. [Bài toán & Cơ sở khoa học](#1-bài-toán--cơ-sở-khoa-học)
2. [Kiến trúc hệ thống Neuro-Symbolic](#2-kiến-trúc-hệ-thống-neuro-symbolic)
3. [Dữ liệu BCTC Kiểm toán & Hợp đồng giao diện v2](#3-dữ-liệu-bctc-kiểm-toán--hợp-đồng-giao-diện-v2)
4. [Hướng dẫn Cài đặt & Chạy ứng dụng](#4-hướng-dẫn-cài-đặt--chạy-ứng-dụng)
5. [Chạy suy luận Offline với QLoRA 3B qua Ollama](#5-chạy-suy-luận-offline-với-qlora-3b-qua-ollama)
6. [Quy trình Document-AI, Data Distillation & Fine-tune QLoRA](#6-quy-trình-document-ai-data-distillation--fine-tune-qlora)
7. [Kiểm thử tự động & Tái lập Thực nghiệm](#7-kiểm-thử-tự-động--tái-lập-thực-nghiệm)
8. [Khung Đánh giá & Kết quả Thực nghiệm](#8-khung-đánh-giá--kết-quả-thực-nghiệm)
9. [Cấu trúc thư mục dự án](#9-cấu-trúc-thư-mục-dự-án)
10. [Đội ngũ, Phân công & Tài liệu chi tiết](#10-đội-ngũ-phân-công--tài-liệu-chi-tiết)
11. [Bảo mật, Giới hạn & Đạo đức AI](#11-bảo-mật-giới-hạn--đạo-đức-ai)
12. [Tài liệu tham khảo](#12-tài-liệu-tham-khảo)

---

## 1. Bài toán & Cơ sở khoa học

Người chuẩn bị bản tin doanh nghiệp cho câu lạc bộ đầu tư hoặc nhóm nghiên cứu cần sàng lọc nhanh doanh nghiệp đáng đọc kỹ báo cáo, kiểm chứng chính xác từng con số về đúng dòng/trang BCTC kiểm toán và mang phiếu so sánh vào buổi họp ngay cả khi không có mạng. Các chatbot LLM truyền thống (*Direct CoT*) thường gặp 4 điểm yếu chí mạng trong miền tài chính: **(1) ảo giác tính toán số học**, **(2) không trích dẫn được trang nguồn PDF**, **(3) suy giảm mạnh khi hỏi nối tiếp nhiều lượt**, và **(4) rủi ro lộ dữ liệu nội bộ khi phụ thuộc hoàn toàn vào Cloud API**.

Dự án giải quyết đồng bộ cả 4 bài toán dựa trên **4 công trình nghiên cứu nền tảng**:

| Công trình nền tảng | Ý tưởng cốt lõi kế thừa | Phân hệ hiện thực hóa trong dự án |
|---|---|---|
| **FinQA** *(Chen et al., EMNLP 2021)* | Tách biệt *Schema Retrieval* với *Program Generation* để loại bỏ tính nhẩm bằng LLM | `src/hieu_cau/retriever.py` (`intfloat/multilingual-e5-small`) + `src/hieu_cau/sinh_pandas.py` |
| **ConvFinQA** *(Chen et al., EMNLP 2022)* | Giải tham chiếu & tỉnh lược trong hội thoại tài chính đa lượt trước khi suy luận | `src/hieu_cau/viet_lai_cau.py` (lịch sử 4 lượt gần nhất) + đánh giá `ConvFinQA dev` |
| **Text-to-Pandas / DataBench** *(SemEval-2025 Task 8)* | Sinh hàm `def solve(df):`, thực thi trong sandbox, *Self-Correction* và *Rejection Sampling* | `src/tinh_so/sandbox_pandas.py`, `ket_noi.py`, `src/training/tao_du_lieu_sft.py` + `DataBench Lite` |
| **ViNumQA** *(VLSP 2025)* | Đánh giá song song **Program Accuracy (PA)** & **Execution Accuracy (EA)**; Fine-tune mô hình nhỏ cho tiếng Việt | `notebooks/finetune_qwen25_coder_3b_qlora.ipynb`, `danh_gia/external_eval.py`, `scripts/run_eval.py` |

---

## 2. Kiến trúc hệ thống Neuro-Symbolic

```mermaid
flowchart TD
    PDF["12 BCTC PDF Scan (0 ky tu text)"] --> DOC["Document-AI: VLM + Accounting Constraint Re-prompt"]
    DOC -->|"so_lieu_draft.csv + 12 PNG"| QA["Human-in-the-Loop QA (100% 48 o moi)"]
    QA --> DB[("data/v2: 96 o hop le + nguon.csv + danh_muc.csv")]
    U["Cau hoi TV + Danh sach ma + Lich su 4 luot"] --> RW["ConvFinQA Query Rewriter"]
    RW --> RET["FinQA Bi-Encoder Retriever & Abstention Filter"]
    RET -->|"Mo ho / Ngoai pham vi"| ASK["Hoi lai / Tu choi an toan (Abstention)"]
    RET -->|"Hop le + Top-k Schema"| RT["Hybrid Router"]
    RT -->|"Cau don gian v1 (M0)"| RB["Rule-based Baseline (< 5ms)"]
    RT -->|"Tu do / v2 / Da buoc / Nhieu ngon ngu"| GEN["Text-to-Pandas: LLM API (M3) / QLoRA 3B GGUF (M4)"]
    GEN -->|"JSON nlp-v2.0 + def solve(df)"| AST["3-Layer AST Security Sandbox + Self-Correction (2 vong)"]
    DB --> AST
    AST -->|"Traceback + Schema Hop le"| GEN
    AST -->|"Ket qua chuan JSON"| PROV["Provenance Auto-Tracker (ma_nguon -> Trang PDF)"]
    RB --> PROV
    PROV --> UI["Web UI v2 (Multi-Session)"]
    PROV --> SHEET["Phieu HTML v2 Offline + Grounded NLG Verifier"]
```

### 5 Chế độ suy luận (Vận hành & Ablation Study)

| Mã cấu hình | Giá trị `che_do` | Cơ chế hoạt động | Mục đích |
|---|---|---|---|
| **M0** | `rule` | Bộ quy tắc `src/hieu_cau/doc_cau_hoi.py` (`< 5ms`) | Baseline `v1` & nhánh siêu nhanh của `Hybrid` |
| **M1** | `direct_cot` | Nhúng trực tiếp bảng CSV vào prompt, LLM tự tính nhẩm | **Chỉ dùng cho Ablation** để đo khoảng cách *Hallucination Rate* |
| **M2 / M3** | `llm_api` | Few-shot Text-to-Pandas (Gemini / OpenAI-compatible API) + AST Sandbox | Cloud LLM tham chiếu & nhánh dự phòng |
| **M4** | `qlora_local` | `Qwen2.5-Coder-3B-Instruct` Fine-tune QLoRA (GGUF `Q4_K_M` qua Ollama) + AST Sandbox | Suy luận **100% offline**, chi phí = 0, bảo mật dữ liệu nội bộ |
| **Hybrid** | `hybrid` | Rewriter → Retriever/Abstention → `M0` cho câu đơn giản, `M4` (fallback `M3`) cho câu phức tạp | **Chế độ mặc định trên Web UI v2**, cân bằng độ chính xác & độ trễ |

### Các chốt chặn độ tin cậy cốt lõi
- **AST Security Sandbox 3 lớp (`src/tinh_so/sandbox_pandas.py`):** Kiểm duyệt tĩnh cây cú pháp AST (chặn `Import`, `With`, `While`, thuộc tính `_dunder`, `open`/`eval`/`exec`/`getattr`/`os`/`sys`, Pandas IO), namespace hạn chế trên `df.copy(deep=True)`, hard timeout `3.0s` tương thích Windows, và chuẩn hóa `NaN`/`Inf` → `None`.
- **Execution-Feedback Self-Correction (`src/tinh_so/ket_noi.py`):** Khi mã Pandas gặp lỗi cú pháp/runtime/cột, tự động gửi traceback kèm danh sách cột/mã/chỉ tiêu hợp lệ quay lại mô hình sửa tối đa **2 vòng**.
- **Provenance Auto-Tracker (`src/tinh_so/ket_noi.py`):** Tự động phân tích phạm vi, bảng kết quả và cây AST của `pandas_code` để gắn đầy đủ `so_lieu_da_dung`, `ma_nguon`, số trang PDF, độ phủ `du/tong` và danh sách mã thiếu số.
- **Grounded NLG Verifier (`src/phieu/loi_nhan_xet.py`):** Hàm `verify_commentary_numbers()` đối chiếu mọi con số xuất hiện trong câu nhận xét tiếng Việt với bảng kết quả (sai số làm tròn `<= 0,01`), bảo đảm **0% NLG Hallucination**.

---

## 3. Dữ liệu BCTC Kiểm toán & Hợp đồng giao diện v2

### 3.1. Bộ dữ liệu doanh nghiệp thật (`MWG`, `FRT`, `PNJ`, `DGW` · `2023–2025`)
Nguồn dữ liệu là **12 BCTC hợp nhất năm đã kiểm toán** (EY, PwC, KPMG) lưu tại `data/BCTC_raw_pdf/` (tất cả 12 tệp là PDF ảnh scan `0 ký tự text` ở các trang bảng tài chính):

| Phiên bản | Quy mô | Chỉ tiêu bao phủ | Kiểm định chất lượng |
|---|---|---|---|
| **`data/v1/`** *(Hiện có)* | **48 ô** (4 mã × 3 năm × 4 chỉ tiêu) | `doanh_thu_thuan` (Mã 10), `loi_nhuan_gop` (Mã 20), `loi_nhuan_sau_thue` (Mã 60 — toàn DN hợp nhất), `tien_thuan_hdkd` (Mã 20 BCLCTT) | Đầy đủ 48/48 ô hợp lệ & 48 dòng nguồn (trang PDF, tên dòng, cột năm, URL gốc) |
| **`data/v2/`** *(Nâng cấp 7 ngày)* | **96 ô** (4 mã × 3 năm × 8 chỉ tiêu) | Giữ trọn 4 chỉ tiêu `v1` + bổ sung 4 chỉ tiêu CĐKT: `tong_tai_san` (Mã 270), `no_phai_tra` (Mã 300), `von_chu_so_huu` (Mã 400), `hang_ton_kho` (Mã 140) | Trích nháp bằng VLM + Constraint Re-prompt → **kiểm tay 100% 48 ô mới**; bắt buộc thỏa `12/12` đẳng thức **`tong_tai_san == no_phai_tra + von_chu_so_huu`** |
| **`MINH_HOA_v1`** *(Tích hợp sẵn)* | Công ty A (`2024–2025`) | 4 chỉ tiêu minh họa từ `AGENTS.md` | Dùng độc lập để kiểm thử công thức, trường hợp thiếu số và so sánh phiên bản mà không làm giả dữ liệu thật |

- **Đơn vị chuẩn hóa:** `dong` xuyên suốt `danh_muc.csv`, `so_lieu.csv`, `nguon.csv`.
- **Tên tệp PDF cục bộ chuẩn hóa (`v2`):** `{MA}_{NAM}_BCTC_HN_KT.pdf` (lưu tại cột `tep_pdf_cuc_bo` trong `nguon.csv`).
- **Hàm kiểm tra phiên bản:** `data/lich_su_cap_nhat.md` lưu hash SHA-256 cho `v1`, `v2`, `MINH_HOA_v2`.

### 3.2. Quy ước hậu tố cột & Định dạng hiển thị (UI ↔ Phiếu HTML)
Mọi phép tính số học chạy trên đơn vị **`dong`**, so sánh điều kiện thực hiện **trước khi làm tròn**; tầng trình bày tuân thủ thống nhất:
- `*_dong` → quy đổi theo `don_vi_hien_thi` (`ty_dong` mặc định, `trieu_dong`, hoặc `dong`), làm tròn **2 chữ số thập phân** (trừ `dong` là số nguyên).
- `*_pct` → phần trăm đã nhân 100 (vd. `19.88` → `19,88%`).
- `*_diem_pct` → chênh lệch điểm phần trăm (vd. `-0.64` → `−0,64 đpt`).
- `*_lan` → hệ số lần (vd. `1.45` → `1,45 lần`).

Chi tiết đầy đủ về hợp đồng `nlp-v2.0` và phản hồi `src/tinh_so/` xem tại [AGENTS.md](AGENTS.md) và [src/tinh_so/mau_ban_giao.md](src/tinh_so/mau_ban_giao.md).

---

## 4. Hướng dẫn Cài đặt & Chạy ứng dụng

### Yêu cầu hệ thống
- **Python:** `3.10+` (khuyến nghị `3.10`–`3.12`)
- **Hệ điều hành:** Windows 10/11 (PowerShell), Linux hoặc macOS
- **RAM:** Tối thiểu 4 GB (cho `M0/M3`), khuyến nghị 8–16 GB RAM nếu chạy **QLoRA 3B GGUF offline** qua Ollama

### Bước 1: Clone mã nguồn và khởi tạo môi trường ảo

**Windows (PowerShell):**
```powershell
git clone <URL_REPO>
cd ai-financial-data-assistant
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

**Linux / macOS:**
```bash
git clone <URL_REPO>
cd ai-financial-data-assistant
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

> Nếu cần chạy pipeline trích PDF (`pymupdf`), đánh giá benchmark quốc tế (`datasets`), vẽ biểu đồ (`matplotlib`) hoặc dựng slide (`reportlab`), cài thêm `requirements-train.txt` (khi được bổ sung ở Ngày 1):
> ```powershell
> python -m pip install -r requirements-train.txt
> ```

### Bước 2: Cấu hình biến môi trường (Tùy chọn cho `M3 LLM API` & Document-AI)
Tạo tệp `.env` ở thư mục gốc (đã có trong `.gitignore`, **không commit lên Git**):
```env
GEMINI_API_KEY=your_gemini_api_key_here
OLLAMA_HOST=http://127.0.0.1:11434
VNFIN_OLLAMA_MODEL=vnfin-3b
```
*(Chế độ `M0 (rule)` chạy hoàn toàn không cần API key hay Ollama; chế độ `M4 (qlora_local)` chạy 100% offline chỉ cần Ollama cục bộ).*

### Bước 3: Khởi chạy giao diện Web cục bộ

```powershell
python -m app.man_hinh
```

Các tùy chọn dòng lệnh hỗ trợ:
```powershell
python -m app.man_hinh --host 127.0.0.1 --port 8000 --no-open
```

Truy cập **`http://127.0.0.1:8000`** trên trình duyệt. Các bước trải nghiệm mẫu:
1. Chọn bản dữ liệu (`v2` khi đã chốt, hoặc `v1 · Dữ liệu BCTC thật` hiện có) và danh sách theo dõi `MWG, FRT, PNJ, DGW`.
2. Nhập câu hỏi mẫu:
   - *Lọc điều kiện:* `Trong MWG, FRT, PNJ, DGW năm 2025, mã nào vẫn có LNST dương mà tiền kinh doanh lại âm?`
   - *Hỏi nối tiếp (Multi-turn):* `Còn năm 2024 thì sao?`
   - *Công thức v2 (`M3/M4/Hybrid`):* `Tính ROE và tỷ lệ Nợ trên VCSH của MWG và PNJ năm 2025, xếp theo ROE giảm dần.`
   - *Kiểm tra Abstention:* `PNJ năm 2024 có lãi bao nhiêu?` *(hỏi lại lãi gộp hay LNST)* hoặc `P/E của MWG năm 2025 là bao nhiêu?` *(từ chối ngoài phạm vi)*.
3. Bấm **Xem nguồn** để đối chiếu đúng trang PDF báo cáo kiểm toán, và bấm **Xuất phiếu** để tải tệp `.html` độc lập (tắt server và ngắt mạng vẫn mở đọc, in A4 ngang đầy đủ).

### Bước 4: Xuất bộ phiếu thật trực tiếp từ dòng lệnh (Không cần mở Web UI)

```powershell
# Xuất trọn bộ phiếu thật vào ban_nop/phieu_that/
python -m src.phieu.xuat_du_lieu_that

# Xuất một câu hỏi bất kỳ
python -m src.phieu.xuat_du_lieu_that --cau-hoi "Doanh thu thuần MWG năm 2025?" --ma MWG FRT --du-lieu data/v1

# Xuất bộ phiếu minh họa Công ty A (kiểm thử tình huống thiếu số & chuyển phiên bản)
python -m src.phieu.chay_thu
```

---

## 5. Chạy suy luận Offline với QLoRA 3B qua Ollama

Mô hình `Qwen2.5-Coder-3B-Instruct` sau khi fine-tune QLoRA trên tập dữ liệu tài chính Việt–Anh sạch được lượng tử hóa sang **GGUF `Q4_K_M` (~2 GB)** để chạy 100% offline trên CPU laptop (8–16 GB RAM), bảo vệ tuyệt đối dữ liệu BCTC nội bộ.

1. Cài đặt [Ollama](https://ollama.com/) cho Windows / Linux / macOS.
2. Tải tệp trọng số GGUF (`vnfin-qwen25-coder-3b-q4_k_m.gguf`) từ liên kết HuggingFace Hub của nhóm *(sẽ cập nhật link công khai sau Ngày 4)* đặt cạnh `src/training/Modelfile`.
3. Đăng ký model cục bộ và khởi chạy dịch vụ Ollama:
   ```powershell
   ollama create vnfin-3b -f src/training/Modelfile
   ollama list
   ```
4. Khởi chạy Web App (`python -m app.man_hinh`) và chọn chế độ **`QLoRA 3B Local`** hoặc **`Hybrid`** trên giao diện (có thể ngắt Wi-Fi hoàn toàn để kiểm chứng suy luận offline).

---

## 6. Quy trình Document-AI, Data Distillation & Fine-tune QLoRA

Toàn bộ pipeline huấn luyện được thiết kế để chạy miễn phí trên **Google Colab Free (T4 15–16 GB)** hoặc **Kaggle Free (P100 16 GB / 2×T4 30 GB)** và có thể tái lập hoàn toàn:

1. **Document-AI Trích 12 PDF Scan (`src/doc_ai/extract_bctc.py`):**
   - Render các trang bảng tài chính ở `dpi=200` bằng `pymupdf`.
   - Gọi VLM (`gemini-2.5-flash`, `temperature=0.0`, JSON mode) kết hợp chuẩn hóa Mã số Thông tư 200 & cosine similarity (`intfloat/multilingual-e5-small`).
   - Tự động kiểm định 3 bất biến kế toán (`tong_tai_san == no_phai_tra + von_chu_so_huu`, tính không âm doanh thu/TTS, dấu âm ngoặc đơn `(...)`) và re-prompt tối đa 1 vòng khi lệch số; xuất bảng Ablation `data/vlm_extraction_eval.csv`.
2. **Data Distillation + Rejection Sampling + Leakage Guard (`src/training/`):**
   - Kết hợp `~350–450` mẫu từ split **`train`** của ConvFinQA & DataBench + `~900–1.050` mẫu tiếng Việt phân tầng đủ 7 nhóm (gồm 10–15% ca từ chối/mơ hồ và 10% không dấu/code-switching).
   - **Lọc 100% qua `sandbox_pandas.py`** (loại toàn bộ mẫu lỗi cú pháp/AST/runtime/`NaN`).
   - **Semantic Deduplication** (`intfloat/multilingual-e5-small`, `sim > 0.92`), chia **90/10 theo conversation group** (`seed=42`).
   - **Data Leakage Guard (`kiem_tra_ro_ri.py`):** Xác nhận `max_sim < 0.85` với `danh_gia/golden_test_100.json` (**0% Data Leakage**).
   - **Human Audit:** Đọc tay độc lập 50 mẫu ngẫu nhiên (`data/sft_sample_50.jsonl` → `data/sft_audit_log.csv`).
3. **Fine-tune QLoRA (`notebooks/finetune_qwen25_coder_3b_qlora.ipynb`):**
   - **Base Model:** `Qwen/Qwen2.5-Coder-3B-Instruct` · **Quantization:** 4-bit NF4 (`fp16=True, bf16=False`)
   - **LoRA:** `r=16`, `lora_alpha=32`, `lora_dropout=0.05`, 7 linear projections (`q, k, v, o, gate, up, down`)
   - **Loss:** **Response-Only Loss** (chỉ tính loss trên token phần `assistant` JSON)
   - **Optimizer & Schedule:** `paged_adamw_8bit`, `lr=2e-4`, `cosine`, `warmup_ratio=0.05`, `epochs=3`, `max_seq_length=1536`, effective batch size `16` (`2 × 8`), `seed=42` (~25–40 phút trên 1 GPU T4).

---

## 7. Kiểm thử tự động & Tái lập Thực nghiệm

### 7.1. Chạy bộ kiểm thử tự động (Unit & Integration Tests)

**Bộ kiểm thử nền tảng `v1` (chạy được ngay hôm nay — 40/40 pass):**
```powershell
python -m unittest src.phieu.test_phieu src.phieu.test_phieu_that src.tinh_so.test_tinh_so src.tinh_so.test_ket_noi src.hieu_cau.test_doc_cau_hoi -v
```

**Chạy toàn bộ bộ kiểm thử `v1 + v2` (sau khi hoàn tất `src/hieu_cau/__init__.py`, `test_sandbox.py`, `test_nlp_v2.py`, `test_phieu_v2.py`):**
```powershell
python -m unittest discover -s src -v
```

### 7.2. Tái lập trọn bộ đánh giá thực nghiệm (`seed = 42`, `temperature = 0.0`)

```powershell
# 1. Ablation (M0–M4, Hybrid) + Robustness + Multi-turn trên VN-BCTC (100 câu Golden Test)
python scripts/run_eval.py --suite vn_bctc --modes rule,direct_cot,llm_api,qlora_local,hybrid --seed 42 --out danh_gia/ket_qua_ablation.csv

# 2. External Benchmark 1: DataBench Lite (SemEval-2025 Task 8 · 250 câu dev phân tầng)
python scripts/run_eval.py --suite databench_lite --limit 250 --modes llm_api,qlora_local --seed 42 --out danh_gia/ket_qua_databench.csv

# 3. External Benchmark 2: ConvFinQA dev (60 hội thoại đa lượt ~200 lượt hỏi)
python scripts/run_eval.py --suite convfinqa --limit 200 --modes llm_api,qlora_local --seed 42 --out danh_gia/ket_qua_convfinqa.csv
```

### 7.3. Sinh 4 biểu đồ báo cáo (300 DPI) & Dựng lại Slide PDF

```powershell
# Xuất 4 biểu đồ 300 DPI vào ban_nop/hinh/
python scripts/ve_bieu_do.py

# Dựng lại ban_nop/slide.pdf từ ban_nop/slide_noi_dung.json
python ban_nop/tao_slide.py
```

---

## 8. Khung Đánh giá & Kết quả Thực nghiệm

Hệ thống áp dụng bộ thước đo đa chiều chuẩn hội nghị NLP (**PA**, **EA**, **Hallucination Rate**, **Abstention F1**, **Linguistic Robustness**, **Latency p50/p95**), đánh giá trên cả **2 benchmark quốc tế công khai**, **VN-BCTC 100 câu**, **24 câu kín độc lập** và **nghiên cứu dùng thử 2 người (crossover)**. Mọi câu lỗi hệ thống, timeout hoặc JSON hỏng đều tính **0 điểm trong tổng mẫu số**.

### 8.1. Kết quả Ablation trên VN-BCTC (Golden Test 100 câu · `seed = 42`)

Nguồn: [danh_gia/ket_qua_ablation.csv](danh_gia/ket_qua_ablation.csv) và log chi tiết tại `danh_gia/logs/vn_bctc_*_preds.jsonl` (70 câu tiếng Việt chuẩn, 15 câu không dấu, 15 câu code-switching Anh–Việt; 0 lỗi runtime ở cả 5 chế độ):

| Cấu hình | PA (%) | EA (%) | Hallucination Rate (%) | Abstention F1 | Robustness (Không dấu / Code-switch EA %) | Latency p50 / p95 (ms) |
|---|---:|---:|---:|---:|---:|---:|
| `M0` — Rule-based Baseline (`v1`) | 49,0 | 49,0 | **0,0** | 0,4250 | 40,0% / 33,3% | **0,45** / 15,97 |
| `M1` — LLM Direct CoT *(Ablation)* | 8,0 | 70,0 | **26,0** | 0,6897 | 80,0% / 80,0% | 3.965,22 / 14.557,42 |
| `M3` — LLM API Text-to-Pandas + Sandbox | **82,0** | **82,0** | **0,0** | 0,7083 | **86,7%** / **80,0%** | 3.524,81 / 15.842,36 |
| `M4` — QLoRA `Qwen2.5-Coder-3B` Offline (GGUF) | 72,0 | 72,0 | **1,0** | 0,7619 | 73,3% / 66,7% | 6.742,59 / 15.563,78 |
| **`Hybrid`** — Rewriter + Retriever + `M0/M4` *(Offline)* | **77,0** | **77,0** | **1,0** | **0,7805** | 73,3% / 66,7% | 5.012,63 / 15.624,31 |

### 8.2. Kiểm định dữ liệu, Hệ thống & Các hạng mục đánh giá mở rộng

| Hạng mục kiểm định | Bộ dữ liệu / Thiết kế | Thước đo chính | Trạng thái / Kết quả |
|---|---|---|---|
| **Kiểm thử tự động `v1 + v2`** | `tinh_so`, `hieu_cau`, `phieu` (+ HTTP thật), `training` | Unit & Integration Tests | **Đã đạt: 98/98 pass** (gồm **12/12 test bảo mật AST Sandbox**) |
| **Kiểm định dữ liệu `data/v2/`** | 96 ô (4 mã × 3 năm × 8 chỉ tiêu) | Đẳng thức `TTS == Nợ + VCSH` | **Đã đạt: 12/12 cặp lệch 0 đồng** (SHA-256 tại [data/lich_su_cap_nhat.md](data/lich_su_cap_nhat.md)) |
| **Manual Error Taxonomy** | Log dự đoán sai `qlora_local`, `llm_api`, `hybrid` | Phân loại 6 nhóm lỗi chuẩn | **Đã lập: 69 lỗi** tại [ban_nop/error_taxonomy.csv](ban_nop/error_taxonomy.csv) |
| **4 Biểu đồ Thực nghiệm 300 DPI** | Sinh tự động qua `scripts/ve_bieu_do.py` | Ablation, Multi-turn, Robustness, Latency | **Đã xuất đủ 4/4 biểu đồ** tại `ban_nop/hinh/` |
| **Kiểm chứng chống rò rỉ SFT** | `kiem_tra_ro_ri.py` trên `train_sft_clean.jsonl` vs `golden_test_100.json` | `max_sim < 0.85` (0% Data Leakage) | **Đã đạt: 0 vi phạm** (`955/989` mẫu sạch) + xuất `data/sft_sample_50.jsonl` |
| **Đánh giá độc lập 24 câu kín** | 6 nhóm × 4 câu (tách biệt hoàn toàn `cau_thu.csv` & `golden_test_100.json`) | Tổng điểm lượt chấm đầu trên 24 (mục tiêu ≥ 20/24) | **Đã đạt: 24/24** tại [danh_gia/ket_qua.csv](danh_gia/ket_qua.csv) |
| **External: DataBench Lite & ConvFinQA `dev`** | 250 câu `dev` + ~200 lượt hội thoại (`seed=42`) | Relaxed EA & Turn 1–4 curve | *Sẵn sàng chạy qua `scripts/run_eval.py` khi tải tệp `dev`* |
| **Dùng thử 2 người thật** | Thiết kế đảo thứ tự (Crossover: Bài A ↔ Bài B) | Thời gian (giây), độ đúng, điểm lúng túng | *Chờ ghi nhận người dùng thật (không giả lập số)* |

**4 biểu đồ thực nghiệm 300 DPI (`ban_nop/hinh/`):**
- [hinh1_ablation_pa_ea.png](ban_nop/hinh/hinh1_ablation_pa_ea.png) — So sánh PA / EA / Hallucination Rate giữa 5 chế độ.
- [hinh2_multiturn_curve.png](ban_nop/hinh/hinh2_multiturn_curve.png) — Đường cong EA theo chiều sâu hội thoại (Lượt 1 → Lượt 4+).
- [hinh3_robustness.png](ban_nop/hinh/hinh3_robustness.png) — Linguistic Robustness (Tiếng Việt chuẩn / Không dấu / Code-switching).
- [hinh4_latency_tradeoff.png](ban_nop/hinh/hinh4_latency_tradeoff.png) — Đánh đổi Độ chính xác (EA) vs. Độ trễ p50.

---

## 9. Cấu trúc thư mục dự án

```text
ai-financial-data-assistant/
├── AGENTS.md                        # Quy ước kiến trúc, hợp đồng giao diện v2 & kỷ luật Git
├── README.md                        # Tài liệu tổng quan, cài đặt & tái lập (tệp này)
├── requirements.txt                 # Phụ thuộc runtime Web App & NLP nhẹ
├── requirements-train.txt           # [v2] Phụ thuộc Document-AI, QLoRA, Benchmark & Charts
├── docs/
│   ├── ke_hoach_cong_viec_7_ngay_chi_tiet.md   # Kế hoạch tổng thể 7 ngày (chỉ đọc)
│   ├── trinh-minh-duc.md            # Kế hoạch chi tiết — Document-AI & QLoRA
│   ├── le-duc-anh.md                # Kế hoạch chi tiết — NLP Core & Hybrid Router
│   ├── nguyen-tien-hoan.md          # Kế hoạch chi tiết — AST Sandbox & Eval Infra
│   ├── nguyen-tien-huong.md         # Kế hoạch chi tiết — Web UI v2 & Benchmarks
│   └── do-duy-hung.md               # Kế hoạch chi tiết — Data QA, Phiếu v2 & Báo cáo
├── data/
│   ├── BCTC_raw_pdf/                # 12 BCTC PDF hợp nhất kiểm toán 2023–2025
│   ├── danh_muc.csv                 # Danh mục mã chứng khoán & 8 chỉ tiêu TT200
│   ├── v1/                          # Bản dữ liệu thật v1 (48 ô, 48 dòng nguồn)
│   └── v2/                          # [v2] Bản dữ liệu thật v2 (96 ô, 100% TTS == Nợ + VCSH)
├── notebooks/                       # [v2] Notebook huấn luyện QLoRA trên Colab/Kaggle
├── scripts/                         # [v2] run_eval.py (Hoan) & ve_bieu_do.py (Hưng)
├── src/
│   ├── doc_ai/                      # [v2] Trích xuất 12 PDF scan + Constraint Re-prompting
│   ├── training/                    # [v2] Data Distillation, Rejection Sampling & Leakage Guard
│   ├── hieu_cau/                    # Baseline M0, Query Rewriter, Retriever, Generator & Router
│   ├── tinh_so/                     # Chuẩn hóa dữ liệu, Pandas Engine, AST Sandbox & Provenance
│   └── phieu/                       # Grounded NLG Verifier & Xuất phiếu HTML ngoại tuyến
├── app/                             # Máy chủ HTTP đa phiên & Web UI tĩnh (HTML/CSS/JS)
├── danh_gia/                        # Quy ước chấm, External Benchmarks, Golden Test & 24 câu kín
└── ban_nop/                         # Báo cáo 8 chương, hướng dẫn, slide PDF, biểu đồ & phiếu mẫu/thật
```

---

## 10. Đội ngũ, Phân công & Tài liệu chi tiết

| Thành viên | MSSV | Vai trò chính (v2) | Phạm vi sở hữu độc quyền | Nhánh Git | Kế hoạch riêng |
|---|---|---|---|---|---|
| **Trịnh Minh Đức** | `24022298` | Document-AI, Data Distillation & Fine-tune QLoRA | `src/doc_ai/`, `src/training/`, `notebooks/`, `data/v2/*_draft.csv`, `data/vlm_extraction_eval.csv`, `data/sft_sample_50.jsonl` | `duc/docai-qlora` | [trinh-minh-duc.md](docs/trinh-minh-duc.md) |
| **Lê Đức Anh** | `24022250` | Kiến trúc suy luận NLP (`Rewriter`, `Retriever`, `Text-to-Pandas`, `Hybrid Router`) | `src/hieu_cau/` | `ducanh/nlp-core` | [le-duc-anh.md](docs/le-duc-anh.md) |
| **Nguyễn Tiến Hoan** | `24022334` | AST Security Sandbox, Self-Correction, Provenance Auto-Tracker & Hạ tầng Thực nghiệm | `src/tinh_so/`, `scripts/run_eval.py`, `requirements*.txt`, `.gitignore`, `AGENTS.md` | `hoan/sandbox-eval` | [nguyen-tien-hoan.md](docs/nguyen-tien-hoan.md) |
| **Nguyễn Tiến Hưởng** | `24022352` | Giao diện Web v2, External Benchmarks, Golden Test 100, 24 câu kín & Dùng thử 2 người | `app/`, `danh_gia/` | `huong/app-benchmark` | [nguyen-tien-huong.md](docs/nguyen-tien-huong.md) |
| **Đỗ Duy Hưng** | `24022346` | Data QA (`data/`), Phiếu HTML v2 & Grounded NLG Verifier, 4 Biểu đồ, Error Taxonomy, Báo cáo & Slide | `src/phieu/`, `data/danh_muc.csv`, `data/v1/`, `data/v2/so_lieu.csv`, `data/v2/nguon.csv`, `data/lich_su_cap_nhat.md`, `data/sft_audit_log.csv`, `scripts/ve_bieu_do.py`, `ban_nop/`, `README.md` | `hung/dataqa-phieu-report` | [do-duy-hung.md](docs/do-duy-hung.md) |

**Các tài liệu kỹ thuật trọng yếu khác:**
- [AGENTS.md](AGENTS.md) — Quy chuẩn kiến trúc, hợp đồng `nlp-v2.0`, quy tắc bảo mật & checklist nghiệm thu 10/10.
- [src/tinh_so/mau_ban_giao.md](src/tinh_so/mau_ban_giao.md) — Hợp đồng dữ liệu & JSON đầu ra của bộ tính số.
- [danh_gia/cach_cham.md](danh_gia/cach_cham.md) — Quy ước chấm điểm độc lập 24 câu kín & quy tắc làm tròn.
- [ban_nop/bao_cao.md](ban_nop/bao_cao.md) & [ban_nop/huong_dan.md](ban_nop/huong_dan.md) — Báo cáo tổng hợp và hướng dẫn vận hành bộ phiếu.

---

## 11. Bảo mật, Giới hạn & Đạo đức AI

- **An toàn thực thi mã (Defense-in-Depth):** Mọi mã Python/Pandas do LLM/QLoRA sinh đều bắt buộc đi qua kiểm duyệt tĩnh AST, namespace thu hẹp trên `df.copy(deep=True)` và timeout `3.0s` — ngăn chặn triệt để Code Injection và tấn công từ chối dịch vụ. Toàn bộ mã nguồn và câu hỏi hiển thị trên Web UI và Phiếu HTML đều được escape chống XSS.
- **Bảo mật dữ liệu nội bộ:** Chế độ `M4 (qlora_local)` chạy hoàn toàn cục bộ trên CPU thông qua Ollama GGUF; không gửi dữ liệu tài chính nhạy cảm ra bên ngoài khi vận hành offline.
- **Không khuyến nghị đầu tư (Financial Disclaimer):** Hệ thống chỉ thực hiện tra cứu, tính toán và sàng lọc định lượng trên báo cáo tài chính hợp nhất năm đã kiểm toán, đồng thời chỉ dẫn nguồn để người đọc tự kiểm chứng. Các câu nhận xét không suy đoán nguyên nhân kinh doanh và **không cấu thành tư vấn hay khuyến nghị mua/bán chứng khoán**.
- **Giới hạn phạm vi hiện tại:** Chỉ bao phủ 4 doanh nghiệp bán lẻ (`MWG`, `FRT`, `PNJ`, `DGW`), giai đoạn `2023–2025`, báo cáo **hợp nhất năm** trên 8 chỉ tiêu cốt lõi; chưa hỗ trợ báo cáo quý, bán niên, báo cáo riêng lẻ, giá thị trường thời gian thực (`P/E`, `P/B`, `EPS`) hay tự động thu thập báo cáo mới theo lịch công bố.

---

## 12. Tài liệu tham khảo

1. **FinQA:** Zhiyu Chen, Wenhu Chen, Charese Smiley, Sameena Shah, Iana Borova, Dylan Langdon, Reema Moussa, Matt Beane, Ting-Hao Huang, Bryan Routledge, William Yang Wang. *FinQA: A Dataset of Numerical Reasoning over Financial Data*. **EMNLP 2021**.
2. **ConvFinQA:** Zhiyu Chen, Shiyang Li, Charese Smiley, Zhiqiang Ma, Sameena Shah, William Yang Wang. *ConvFinQA: Exploring the Chain of Numerical Reasoning in Conversational Finance Question Answering*. **EMNLP 2022**.
3. **DataBench / SemEval-2025 Task 8:** Jorge Osés Grijalba, L. Alfonso Ureña-López, Eugenio Martínez Cámara, Jose Camacho-Collados. *Question Answering over Tabular Data with DataBench: A Large-Scale Empirical Evaluation of LLMs* / **SemEval-2025 Task 8 (Question Answering over Tabular Data)**.
4. **ViNumQA:** *Vietnamese Numerical Reasoning & Mathematical/Tabular Question Answering* — **VLSP 2025 Shared Task**.
