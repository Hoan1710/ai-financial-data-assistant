# Lê Đức Anh · 24022250 | Kiến trúc suy luận NLP (Rewriter, Retriever, Text-to-Pandas & Hybrid Router)

> **Liên kết tài liệu:** [AGENTS.md](../AGENTS.md) · [README.md](../README.md) · [Kế hoạch tổng thể 7 ngày](ke_hoach_cong_viec_7_ngay_chi_tiet.md)

---

## 1. Hồ sơ vai trò & Phạm vi sở hữu tệp

| Hạng mục | Chi tiết |
|---|---|
| **Thành viên / MSSV** | Lê Đức Anh · `24022250` |
| **Vai trò chính (v2)** | Kiến trúc suy luận NLP: Baseline `M0`, `ConvFinQA Query Rewriter`, `FinQA Semantic Schema Retriever & Abstention`, `Text-to-Pandas Generator (M1–M4)` & `Hybrid Router` |
| **Nhánh Git** | `ducanh/nlp-core` |
| **Thư mục / Tệp sở hữu độc quyền (được sửa)** | Toàn bộ `src/hieu_cau/`, `docs/le-duc-anh.md` |
| **Chỉ đọc (Read-only) từ đồng đội** | `data/danh_muc.csv` (Hưng), model QLoRA/GGUF `vnfin-3b` & System Prompt huấn luyện (Đức), `val_sft.jsonl` (Đức — chỉ dùng tinh chỉnh ngưỡng `tau` Retriever) |
| **Ước tính khối lượng** | **~21 giờ** phân bổ trong 7 ngày (mốc đồng bộ **22:00** hằng ngày) |

> **Chuyển giao vai trò từ `v1 → v2` (Rất quan trọng):**
> - Ở `v1`, Đức Anh xây giao diện `app/` và khung `danh_gia/`, còn Hưởng xây rule-based `src/hieu_cau/doc_cau_hoi.py` (20 câu công khai `cau_thu.csv` và 13–14 unit test).
> - Sang `v2`, **Đức Anh tiếp quản toàn bộ `src/hieu_cau/`** để nâng cấp lên kiến trúc Neuro-Symbolic NLP/LLM đa tầng; **Hưởng tiếp quản `app/` và `danh_gia/`** (bao gồm 24 câu chấm kín độc lập để giữ nguyên nguyên tắc *người làm NLP không biết bộ test kín*).
> - **Nguyên tắc bắt buộc:** Giữ nguyên `doc_cau_hoi.py` và 20 câu `cau_thu.csv` làm **Baseline `M0`**, chỉ vá 5 lỗi nghiêm trọng mà không làm vỡ các test cũ.

---

## 2. Mục tiêu kỹ thuật & Hợp đồng giao diện `nlp-v2.0`

Đức Anh chịu trách nhiệm trả lời câu hỏi: **“Làm thế nào chuyển mọi câu hỏi tiếng Việt (đơn lượt, đa lượt, không dấu, code-switching, công thức tài chính tự do hoặc ngoài phạm vi) thành chương trình Pandas chính xác hoặc quyết định từ chối an toàn?”**

### Cấu trúc tệp trong `src/hieu_cau/`
```text
src/hieu_cau/
├── __init__.py          # (Mới - Ngày 1) Export API v1/v2 & giúp unittest discover tự động nhận test
├── doc_cau_hoi.py       # (Vá 5 bug - Ngày 1) Baseline M0 rule-based (< 5ms)
├── cau_thu.csv          # (Giữ nguyên) 20 câu công khai hồi quy M0
├── test_doc_cau_hoi.py  # (Giữ pass 100%) Unit test hồi quy M0
├── viet_lai_cau.py      # (Mới - Ngày 2) ConvFinQA Multi-turn Query Rewriter (lịch sử 4 lượt)
├── retriever.py         # (Mới - Ngày 2) FinQA Bi-Encoder Schema Retriever + Abstention Filter
├── sinh_pandas.py       # (Mới - Ngày 3–4) Generator M1 (Direct CoT), M3 (LLM API), M4 (QLoRA Local) + sua_code_pandas()
├── bo_dinh_tuyen.py     # (Mới - Ngày 3–4) Hybrid Router thống nhất 5 chế độ (rule, direct_cot, llm_api, qlora_local, hybrid)
└── test_nlp_v2.py       # (Mới - Ngày 4) Unit test cho Rewriter, Retriever, Parser JSON, Abstention & Router
```

### Hợp đồng đầu ra `nlp-v2.0` gửi sang `src/tinh_so/` (Hoan)
Mọi chế độ qua `bo_dinh_tuyen.py` phải trả về đúng JSON/dict chuẩn sau:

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

**Quy tắc hợp đồng bắt buộc:**
- Khi `che_do == "rule"` (`M0` hoặc nhánh nhanh của `hybrid`): trả kèm `yeu_cau` đúng chuẩn `huong-de-xuat-0.1`, `pandas_code = null`.
- Khi `trang_thai in {"can_hoi_lai", "ngoai_pham_vi"}`: `pandas_code = null`, `yeu_cau = null`, `thong_diep` nêu rõ câu hỏi làm rõ hoặc lý do ngoài phạm vi.
- Trong `pandas_code` bắt buộc định nghĩa đúng 1 hàm `def solve(df):`, không dùng `import`, không dùng thuộc tính bắt đầu bằng `_`, tuân thủ hậu tố cột: `*_dong`, `*_pct`, `*_diem_pct`, `*_lan`.
- Trường `pham_vi_su_dung` phải liệt kê đầy đủ `ma`, `nam`, `chi_tieu` để **Provenance Auto-Tracker** của Hoan truy vết nguồn PDF chính xác.

---

## 3. Kế hoạch chi tiết theo 4 phân hệ kỹ thuật

### 3.1. Vá 5 lỗi của Baseline `doc_cau_hoi.py` (`M0`, Ngày 1 · ~2,5 giờ)

`doc_cau_hoi.py` vừa là Baseline `M0` trong bảng Ablation, vừa là nhánh siêu nhanh (`< 5ms`) trong `Hybrid Router`. Vá đúng 5 điểm sau mà vẫn giữ 100% pass cho 20 câu `cau_thu.csv` và toàn bộ test cũ:

1. **Thêm `src/hieu_cau/__init__.py`:** Export `doc_cau_hoi`, `MA_MAC_DINH` (và sau này thêm `xu_ly_hieu_cau_v2`) để lệnh `python -m unittest discover -s src -v` tự động phát hiện toàn bộ 14 test trong `test_doc_cau_hoi.py`.
2. **Sửa lỗi chặn nhầm chữ `"không"` tại `doc_cau_hoi.py` (dòng 159–160):**
   - Hiện tại `_co(text, ('khong', 'hoac', 'chua'))` chặn nhầm mọi câu hỏi đuôi tiếng Việt như *“...tiền kinh doanh âm không?”*, *“...có tăng hay không?”*.
   - Đổi sang chỉ chặn phủ định đứng trước vị từ tài chính (`không dương`, `không âm`, `không tăng`, `không giảm`, `không có lãi`, `không lỗ`, `chưa có`, `hoặc`), cho phép câu hỏi đuôi `...không?` / `...hay không?`.
3. **Bổ sung từ viết tắt hợp lệ tại `VIET_TAT_HOP_LE` (`doc_cau_hoi.py` dòng 24):**
   - Thêm: `BCTC`, `HDKD`, `HOSE`, `HNX`, `VCSH`, `TTS`, `HTK`, `ROE`, `ROA`, `KPMG`, `PWC`, `EY` để biểu thức `\b[A-Z]{3,5}\b` không nhận nhầm là mã chứng khoán lạ rồi hỏi lại sai.
4. **Nạp động `CONG_TY_TEN_GOI_KHAC` và `CHI_TIEU` từ `data/danh_muc.csv`:**
   - Đọc động các dòng `cong_ty` và `chi_tieu` từ `data/danh_muc.csv` (có fallback về dict mặc định nếu tệp chưa tồn tại), bảo đảm nhận diện chuẩn cụm `"tiền thuần từ hđkd"` và sẵn sàng đọc 4 chỉ tiêu CĐKT mới (`tong_tai_san`, `no_phai_tra`, `von_chu_so_huu`, `hang_ton_kho`) khi chạy chế độ mở rộng.
   - *Lưu ý hồi quy M0:* Kiểm tra kỹ `doc_cau_hoi.py` dòng 157 (`'tong tai san'`, `'roe'` đang nằm trong danh sách out-of-scope của bản `v1`) để không làm vỡ unit test cũ của `M0`, đồng thời chuyển các câu `v2` (`ROE`, `tong_tai_san`, ...) sang nhánh LLM/QLoRA trong `bo_dinh_tuyen.py`.
5. **Chặn *Silent Failure* ở nhánh `else: operation = 'tra_cuu'` (`doc_cau_hoi.py` dòng 252–253):**
   - Nếu câu có dấu hiệu lọc/xếp hạng/ngưỡng (`top`, `cao nhất`, `thấp nhất`, `lớn nhất`, `nhỏ nhất`, `âm`, `dương`, `>`, `<`, `trên`, `dưới`, `tối thiểu`, `tối đa`) nhưng không khớp các rule lọc/xếp hạng có sẵn → trả về `trang_thai = "can_hoi_lai"` (trong `M0`) thay vì âm thầm trả `tra_cuu`. (Khi ở chế độ `hybrid`, Router sẽ tự động chuyển các câu này sang `qlora_local` / `llm_api`!).

---

### 3.2. ConvFinQA Multi-turn Query Rewriter (`src/hieu_cau/viet_lai_cau.py`, Ngày 2 · ~3,5 giờ)

Áp dụng bài học từ **ConvFinQA (EMNLP 2022)**: tách bước giải tham chiếu hội thoại (coreference & ellipsis resolution) thành một module độc lập trước khi gọi Retriever và Text-to-Pandas.

**Chữ ký hàm đề xuất:**
```python
def viet_lai_cau_hoi(
    cau_hoi: str,
    ma_dang_chon: list[str] | None = None,
    lich_su: list[dict] | None = None,
    bat_dau_lai: bool = False,
    backend: str = "qlora_local",  # hoặc "llm_api"
) -> dict:
    """Trả {"trang_thai": "san_sang"|"can_hoi_lai", "cau_hoi_viet_lai": str, "da_viet_lai": bool, "thong_diep": str|None}"""
```

**Logic 4 bước:**
1. **Lịch sử 4 lượt gần nhất:** Mỗi phần tử trong `lich_su` có cấu trúc `{cau_hoi_viet_lai, ma_da_xet, ma_ket_qua, nam, chi_tieu, tom_tat_bang}` (tối đa 4 phần tử mới nhất do `app/phien_lam_viec.py` của Hưởng truyền xuống).
2. **Fast-path không tốn gọi model:** Nếu `bat_dau_lai=True`, HOẶC câu đã có đủ mã/năm/chỉ tiêu độc lập và không chứa dấu hiệu tham chiếu/tỉnh lược (*“mã đó”, “công ty đó”, “công ty đứng đầu”, “vừa rồi”, “còn năm...”, “thêm...”, “thế còn...”, “của nó”, “tương tự”, “vậy còn...”*) → trả nguyên `cau_hoi_goc` với `da_viet_lai = False` (`< 1ms`).
3. **Chặn bịa ngữ cảnh khi thiếu lịch sử:** Nếu phát hiện đại từ tham chiếu hoặc câu tỉnh lược nhưng `lich_su` rỗng (hoặc `bat_dau_lai=True`) → trả ngay `trang_thai = "can_hoi_lai"`, `thong_diep` hỏi rõ mã/chỉ tiêu/năm.
4. **Viết lại có ngữ cảnh:** Khi có lịch sử hợp lệ → gọi model (`temperature=0.0`) để viết lại thành **đúng 1 câu tiếng Việt độc lập hoàn chỉnh**, phân biệt rõ hai loại tham chiếu:
   - Tham chiếu danh sách đang xét (*“Còn năm 2024 thì sao?”*, *“Thêm PNJ vào nữa”*) → giữ `ma_da_xet` (toàn bộ danh sách đang xét, không thu hẹp theo bảng kết quả).
   - Tham chiếu kết quả vừa trả (*“ROE của mã đứng đầu vừa rồi là bao nhiêu?”*, *“Công ty đó có tồn kho bao nhiêu?”*) → giải tham chiếu sang đúng mã trong `ma_ket_qua` / `tom_tat_bang`.

---

### 3.3. FinQA Semantic Schema Retriever & Abstention Filter (`src/hieu_cau/retriever.py`, Ngày 2 · ~5 giờ)

Áp dụng tầng **Retriever của FinQANet (FinQA · EMNLP 2021)** bằng Bi-Encoder đa ngữ `intfloat/multilingual-e5-small` (~118 MB, chạy CPU `< 15ms`/câu) để xử lý tiếng Việt không dấu, từ đồng nghĩa và code-switching Anh–Việt.

**Thiết kế chi tiết:**
1. **Khởi tạo & Cache Embedding (Singleton):**
   - Đọc `data/danh_muc.csv` (8 chỉ tiêu `v2`), xây chuỗi mô tả giàu ngữ nghĩa cho từng chỉ tiêu (sử dụng prefix chuẩn của họ E5: `"passage: ..."` cho tài liệu schema, `"query: ..."` cho câu hỏi!).
   - Bổ sung ánh xạ công thức dẫn xuất vào mô tả schema:
     - `ROE` / *tỷ suất sinh lời trên vốn chủ sở hữu* → `loi_nhuan_sau_thue`, `von_chu_so_huu`
     - `ROA` / *tỷ suất sinh lời trên tổng tài sản* → `loi_nhuan_sau_thue`, `tong_tai_san`
     - `biên lãi gộp` / `gross margin` → `loi_nhuan_gop`, `doanh_thu_thuan`
     - `biên lợi nhuận ròng` / `net margin` → `loi_nhuan_sau_thue`, `doanh_thu_thuan`
     - `đòn bẩy` / `nợ trên VCSH` / `D/E` → `no_phai_tra`, `von_chu_so_huu`
     - `tỷ trọng tồn kho` → `hang_ton_kho`, `tong_tai_san`
     - `chất lượng lợi nhuận` / `CFO/LNST` → `tien_thuan_hdkd`, `loi_nhuan_sau_thue`
   - Mã hóa sẵn thành ma trận NumPy chuẩn hóa L2 (tính cosine similarity chỉ bằng 1 phép nhân ma trận `q @ M.T`, độ trễ `< 15ms` trên CPU).
2. **Top-k Schema Retrieval:**
   - Trả về Top-k (`k=4` mặc định) chỉ tiêu kèm `score`, tự động mở rộng đủ các chỉ tiêu thành phần nếu câu hỏi đề cập tỷ số tài chính dẫn xuất (vd. hỏi `ROE` bắt buộc nạp cả `loi_nhuan_sau_thue` lẫn `von_chu_so_huu`).
3. **Abstention Filter (Chặn Out-of-Scope & Ambiguity sớm):**
   - Xây dựng bộ **Prototype Embeddings cho Out-of-Scope**: `EPS`, `P/E`, `P/B`, `EV/EBITDA`, `EBITDA`, `báo cáo quý (Q1–Q4)`, `bán niên (6 tháng)`, `báo cáo riêng lẻ (công ty mẹ)`, `giá cổ phiếu / thị giá / vốn hóa`, `khuyến nghị mua bán / dự báo tương lai`.
   - Kết hợp **quy tắc chính xác cao** cho câu mơ hồ:
     - Từ *“lãi”* / *“lợi nhuận”* đứng riêng (không kèm *gộp*, *sau thuế*, *ròng*, *LNST*, *LNG*, *biên*, *ROE*, *ROA*) → `can_hoi_lai` (`["chi_tieu"]`).
     - Không có mã nào trong câu lẫn `ma_dang_chon` (và không phải câu hỏi toàn thị trường trong danh mục 4 mã được nêu rõ) → `can_hoi_lai` (`["ma"]`).
   - **Tinh chỉnh ngưỡng `tau` trên `val_sft.jsonl` vào Ngày 4** (tuyệt đối không tinh chỉnh trên `golden_test_100.json` hay 24 câu kín!) để tối đa hóa **Abstention F1** mà không từ chối nhầm câu hợp lệ.

---

### 3.4. Text-to-Pandas Generator & Hybrid Router (`sinh_pandas.py`, `bo_dinh_tuyen.py`, Ngày 3–4 · ~10 giờ)

#### A. `src/hieu_cau/sinh_pandas.py`
Thống nhất giao diện sinh kết quả cho 4 backend (bắt buộc **`temperature = 0.0`** khi chạy đánh giá):

1. **`direct_cot` (`M1` — chỉ dùng cho Ablation đo Hallucination Rate):**
   - Nhúng thẳng bảng số liệu CSV (dạng Markdown/CSV ngắn) vào prompt và yêu cầu LLM tự suy luận Chain-of-Thought ra đáp án cuối mà không chạy Pandas.
   - Dùng để chứng minh định lượng khoảng cách *Hallucination Rate* so với Neuro-Symbolic (`M3`, `M4`).
2. **`llm_api` (`M2/M3` — Gemini API / OpenAI-compatible API):**
   - Đọc API key từ biến môi trường (`GEMINI_API_KEY` hoặc `OPENAI_API_KEY` — không hardcode key vào source!).
   - Prompt cấu trúc gồm: (a) System Prompt chuẩn `nlp-v2.0`, (b) Top-k schema từ `retriever.py` + danh sách mã/năm hợp lệ + quy ước hậu tố cột, (c) **5 ví dụ Few-shot chọn lọc** (tuyệt đối không lấy từ `cau_thu.csv` hay `golden_test_100.json`):
     1. Tra cứu đơn/đa chỉ tiêu.
     2. Tính tỷ số `v2` (`ROE` / biên lãi gộp) có bảo vệ mẫu số `> 0`.
     3. Lọc 2 điều kiện đồng thời (lãi dương + tiền âm).
     4. Xếp hạng có đồng hạng (`rank(method='min', ascending=False)`).
     5. Ví dụ trả `can_hoi_lai` / `ngoai_pham_vi`.
   - Cấu hình retry nhẹ có backoff cho lỗi mạng tạm thời (`429/503`).
3. **`qlora_local` (`M4` — Ollama `vnfin-3b`):**
   - Gọi HTTP `POST http://127.0.0.1:11434/api/chat` (dùng `urllib.request` hoặc `requests` với timeout hợp lý):
     ```python
     payload = {
         "model": model_name,  # mặc định "vnfin-3b"
         "stream": False,
         "format": "json",
         "options": {"temperature": 0, "seed": 42},
         "messages": [
             {"role": "system", "content": SYSTEM_PROMPT_QLORA},
             {"role": "user", "content": user_prompt},
         ],
     }
     ```
   - **Yêu cầu sống còn:** `SYSTEM_PROMPT_QLORA` phải **khớp từng ký tự (byte-for-byte)** với system prompt trong `train_sft.jsonl` của **Đức** (kiểm tra bằng SHA-256 hash trong unit test!).
4. **Hàm tiện ích bắt buộc:**
   - `_trich_json(raw_text: str) -> dict`: Loại bỏ thẻ markdown ```` ```json ... ``` ````, tìm khối JSON hợp lệ đầu tiên, validate đủ các khóa bắt buộc của `nlp-v2.0`.
   - `sua_code_pandas(cau_hoi: str, code_cu: str, thong_bao_loi: str, schema_info: dict, backend: str = "qlora_local") -> dict`: Cho phép **Self-Correction Loop** của **Hoan** gửi traceback + danh sách cột/mã/chỉ tiêu hợp lệ để sinh lại `pandas_code` đã sửa (tối đa 2 vòng).

#### B. `src/hieu_cau/bo_dinh_tuyen.py`
Hỗ trợ 5 chế độ: `che_do in {"rule", "direct_cot", "llm_api", "qlora_local", "hybrid"}`.

**Luồng quyết định của chế độ `hybrid`:**
1. Chạy `viet_lai_cau_hoi(...)` nếu có lịch sử hoặc đại từ tham chiếu. Nếu thiếu ngữ cảnh → trả `can_hoi_lai`.
2. Chạy `retriever.truy_xuat(...)` kiểm tra Out-of-Scope và độ mơ hồ. Nếu vượt ngưỡng từ chối → trả `ngoai_pham_vi` / `can_hoi_lai` ngay (`< 20ms`).
3. Thử nhánh nhanh `doc_cau_hoi` (`M0`): **chỉ chấp nhận** khi câu thuộc nhóm cơ bản 4 chỉ tiêu `v1`, trả `trang_thai == "san_sang"`, không chứa công thức `v2` (`ROE`, `ROA`, `Nợ/VCSH`, `tồn kho`, `tài sản`, `vốn chủ`, `biên ròng`, `CFO/LNST`, ngưỡng số tùy chỉnh, Top-k) → trả nhanh `< 5ms` với `che_do = "rule"`.
4. Mọi câu tự do / `v2` / đa bước / không dấu / code-switching còn lại → định tuyến sang `qlora_local` (`M4`); nếu Ollama chưa chạy trên máy người dùng (lỗi kết nối `ConnectionRefusedError`), tự động fallback sang `llm_api` (`M3`) và ghi rõ nguồn thực thi thực tế vào `che_do`.

---

## 4. Lịch thực hiện chi tiết 7 ngày (Mốc bàn giao 22:00 hằng ngày)

| Ngày | Nhiệm vụ cụ thể | Đầu ra bàn giao bắt buộc (22:00) | Phối hợp |
|---|---|---|---|
| **Ngày 1** | Tạo `src/hieu_cau/__init__.py`; vá sạch 5 bug `doc_cau_hoi.py` (`M0`); chốt System Prompt chuẩn `nlp-v2.0` cùng Đức. Chạy pass 100% 14 test cũ + 20 câu `cau_thu.csv`. | PR nhánh `ducanh/nlp-core` vá `M0` + file hằng số prompt `nlp-v2.0`. | Khớp System Prompt với **Đức**; khớp JSON Contract v2 với **Hoan**. |
| **Ngày 2** | Cài `viet_lai_cau.py` (ConvFinQA 4 lượt) và `retriever.py` (Bi-Encoder `intfloat/multilingual-e5-small` + Out-of-Scope prototypes + ambiguity rules). | `viet_lai_cau.py`, `retriever.py` chạy ổn định `< 30ms` trên CPU. | Đọc `data/danh_muc.csv` (8 chỉ tiêu) từ **Hưng**. |
| **Ngày 3** | Cài `sinh_pandas.py` (`direct_cot`, `llm_api`, `_trich_json`, `sua_code_pandas`) và khung `bo_dinh_tuyen.py` nối chạy thử với `xu_ly_cau_hoi_v2()` của Hoan. | `M0`, `M1`, `M3` và `sua_code_pandas()` chạy thông suốt qua Sandbox của Hoan. | Kiểm thử ghép trực tiếp với **Hoan**. |
| **Ngày 4** | Nối `qlora_local` (Ollama `vnfin-3b` của Đức) vào `sinh_pandas.py` & `bo_dinh_tuyen.py`; tinh chỉnh ngưỡng `tau` của Retriever trên `val_sft.jsonl`; viết `test_nlp_v2.py`. | Đủ 5 chế độ (`rule, direct_cot, llm_api, qlora_local, hybrid`) + `test_nlp_v2.py` pass 100%. | Nhận `vnfin-3b` & `val_sft.jsonl` từ **Đức**; bàn giao cho **Hoan** tích hợp `run_eval.py`. |
| **Ngày 5** | Hỗ trợ theo dõi quá trình chạy `scripts/run_eval.py`; ghi nhận độ trễ từng tầng (Rewriter / Retriever / Generator); rà lỗi parser JSON nếu phát sinh (**tuyệt đối không nhìn hay chỉnh theo bộ test kín**). | Bảng phân rã độ trễ từng tầng NLP gửi Hoan/Hưng. | Phối hợp **Hoan** & **Hưởng**. |
| **Ngày 6** | Tham gia họp **Manual Error Taxonomy** (1 giờ); phân tích lỗi giải tham chiếu, thuật ngữ tài chính và Abstention; gửi Hưng nội dung báo cáo & slide mục Rewriter, Retriever & Hybrid Router. | Đoạn viết báo cáo + sơ đồ luồng định tuyến cho **Hưng**. | Họp nhóm do **Hưng** chủ trì. |
| **Ngày 7** | Chuẩn bị và kiểm thử các ca demo so sánh trực tiếp `M0` vs `M4/Hybrid` (hỏi đa lượt 3–4 lượt, tính `ROE`, câu không dấu & code-switching Anh–Việt); diễn tập 9–10 phút. | Sẵn sàng demo sống & trình bày khung **3:45–5:30**. | Diễn tập cùng cả nhóm. |

---

## 5. Rủi ro kỹ thuật & Phương án dự phòng

| Rủi ro | Dấu hiệu nhận biết | Biện pháp xử lý chuẩn |
|---|---|---|
| **Lệch System Prompt giữa train và inference `M4`** | `vnfin-3b` sinh sai định dạng JSON hoặc thừa lời giải thích | Đóng băng `SYSTEM_PROMPT_QLORA` trong module riêng, kiểm tra hash trùng khớp với `train_sft.jsonl` của Đức. |
| **Model trả JSON kèm văn bản thừa / markdown** | `json.loads` báo `JSONDecodeError` | Đặt `"format": "json"` (Ollama) / `response_mime_type="application/json"` (Gemini) + bộ dọn `_trich_json()` trích cân bằng ngoặc `{...}`. |
| **Ollama chưa khởi động khi demo / test** | `ConnectionRefusedError` ở cổng `11434` | `bo_dinh_tuyen.py` tự kiểm tra health endpoint `/api/tags` (timeout 0.5s); ở chế độ `hybrid` tự fallback sang `llm_api`, ở chế độ `qlora_local` trả thông báo hướng dẫn bật `ollama serve`. |
| **Bi-Encoder chậm ở lần gọi đầu tiên** | Lần hỏi đầu mất 3–5 giây nạp model | Cache singleton model trong bộ nhớ và nạp ấm (warm-up) khi server khởi động; các truy vấn sau đạt `< 15–30ms`. |
| **Abstention Filter quá chặt hoặc quá lỏng** | Từ chối nhầm câu hợp lệ `v2` hoặc lọt câu `P/E`, `EPS` | Tinh chỉnh ngưỡng `tau` độc lập trên `val_sft.jsonl`, kết hợp hard-rule cho từ khóa ngoài phạm vi chắc chắn (`EPS`, `P/E`, `P/B`, `EBITDA`, `quý`, `bán niên`, `riêng lẻ`). |

---

## 6. Lệnh kiểm thử, Checklist nghiệm thu & Phần trình bày

### Lệnh kiểm thử nhanh
```powershell
python -m unittest src.hieu_cau.test_doc_cau_hoi -v
python src/hieu_cau/doc_cau_hoi.py --kiem-tra
python -m unittest src.hieu_cau.test_nlp_v2 -v
```

### Checklist bàn giao bắt buộc
- [ ] 14/14 unit test cũ + 20/20 câu `cau_thu.csv` pass 100%, đã vá dứt điểm 5 lỗi của `M0`.
- [ ] `viet_lai_cau.py` xử lý chuẩn hội thoại 2–4 lượt (phân biệt tham chiếu `ma_da_xet` với `ma_ket_qua`) và từ chối bịa ngữ cảnh khi `lich_su` rỗng.
- [ ] `retriever.py` nhận diện đúng câu có dấu, không dấu và code-switching Anh–Việt; độ trễ suy luận `< 30ms` trên CPU.
- [ ] Cả 5 chế độ (`rule`, `direct_cot`, `llm_api`, `qlora_local`, `hybrid`) trả chuẩn JSON Contract `nlp-v2.0` với `temperature=0.0` và hỗ trợ `sua_code_pandas()`.
- [ ] Không sửa tệp ngoài `src/hieu_cau/` và tuyệt đối giữ nguyên tính độc lập với bộ 24 câu kín của Hưởng.

### Nhiệm vụ trình bày & Phản biện (Ngày 7)
- **Khung thời gian (3:45–5:30 — 1 phút 45 giây):** Trình bày kiến trúc **ConvFinQA Query Rewriter**, **FinQA Bi-Encoder Retriever + Abstention**, **Hybrid Router** và demo sống so sánh `M0` vs `M4/Hybrid` trên câu đa lượt / `ROE` / code-switching Anh–Việt.
- **Câu hỏi phản biện phụ trách hỗ trợ:**
  - *Câu 1:* Vì sao tách bước hiểu ngôn ngữ (sinh Pandas) khỏi tính toán thay vì Direct CoT (`M1`)?
  - *Câu 5:* Vai trò của Hybrid Router trong cân bằng độ chính xác và độ trễ giữa `M0`, `M3` và `M4`.
