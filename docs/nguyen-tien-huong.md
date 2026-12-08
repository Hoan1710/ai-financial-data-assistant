# Nguyễn Tiến Hưởng · 24022352 | Giao diện Web v2, External Benchmarks, Golden Test 100, 24 Câu Kín & Dùng thử Người dùng

> **Liên kết tài liệu:** [AGENTS.md](../AGENTS.md) · [README.md](../README.md) · [Kế hoạch tổng thể 7 ngày](ke_hoach_cong_viec_7_ngay_chi_tiet.md)

---

## 1. Hồ sơ vai trò & Phạm vi sở hữu tệp

| Hạng mục | Chi tiết |
|---|---|
| **Thành viên / MSSV** | Nguyễn Tiến Hưởng · `24022352` |
| **Vai trò chính (v2)** | Giao diện Web v2 (`app/`), External Benchmarks (`DataBench Lite` & `ConvFinQA dev`), Bộ Golden Test 100 câu, Chấm độc lập **24 câu kín** & Nghiên cứu dùng thử 2 người (Crossover) |
| **Nhánh Git** | `huong/app-benchmark` |
| **Thư mục / Tệp sở hữu độc quyền (được sửa)** | Toàn bộ `app/`, toàn bộ `danh_gia/`, `docs/nguyen-tien-huong.md` |
| **Chỉ đọc (Read-only) từ đồng đội** | `src/tinh_so/` (Hoan), `src/phieu/` (Hưng), `data/v1/`, `data/v2/` (Hưng), `scripts/run_eval.py` (Hoan) |
| **Ước tính khối lượng** | **~21 giờ** phân bổ trong 7 ngày (mốc đồng bộ **22:00** hằng ngày) |

> **Chuyển giao vai trò từ `v1 → v2` (Rất quan trọng):**
> - Ở `v1`, Hưởng hoàn thành nền tảng `src/hieu_cau/doc_cau_hoi.py` (20/20 `cau_thu.csv`, hợp đồng `huong-de-xuat-0.1`, 13–14 unit test).
> - Sang `v2`, **Lê Đức Anh tiếp quản `src/hieu_cau/`**, còn **Hưởng tiếp quản toàn bộ `app/` và `danh_gia/`** (bao gồm bộ **24 câu kín** để bảo đảm tính độc lập tuyệt đối: *người chấm và giữ bộ test kín không phải người thiết kế bộ suy luận NLP v2*).
> - **Nguyên tắc khoa học bắt buộc:** Tuyệt đối không tiết lộ 24 câu kín cho bất kỳ thành viên nào trước Ngày 5; bảo toàn nguyên vẹn kết quả lượt chấm đầu tiên; mọi lỗi hệ thống / timeout / JSON hỏng tính **0 điểm** trong tổng mẫu số.

---

## 2. Mục tiêu kỹ thuật & Thiết kế Đánh giá Chuẩn Hội nghị NLP

Hưởng chịu trách nhiệm trả lời hai câu hỏi chứng minh giá trị thực tiễn và khoa học của hệ thống:
1. **“Người dùng có thấy rõ ứng dụng đã hiểu gì, chạy mã Pandas nào, lấy số ở trang PDF nào và làm việc song song nhiều tab mà không bị lỗi không?”**
2. **“Hệ thống đạt độ chính xác thực tế bao nhiêu trên cả benchmark quốc tế (`DataBench Lite`, `ConvFinQA`) lẫn tiếng Việt (`VN-BCTC 100 câu`, `24 câu kín`) và có thực sự giúp người dùng thật tiết kiệm thời gian hay không?”**

### Cấu trúc tệp thuộc sở hữu của Hưởng
```text
app/
├── __init__.py
├── man_hinh.py              # (Vá Ngày 1) Multi-session dict[session_id, PhienLamViec] + threading.Lock()
├── phien_lam_viec.py        # (Vá Ngày 1, Nâng cấp Ngày 3) Lịch sử 4 lượt, che_do NLP, tep_pdf_cuc_bo
├── phieu_adapter.py         # (Cập nhật Ngày 3 nếu cần) Truyền đủ 5 trường mới sang phiếu HTML v2
└── static/
    ├── index.html           # (Nâng cấp Ngày 3) Dropdown chọn chế độ NLP, mặc định v2, thẻ minh bạch
    ├── app.js               # (Vá Ngày 1 + Nâng cấp Ngày 3) X-Session-Id, hiển thị Rewritten Query & Pandas code, bảng động
    └── styles.css           # (Nâng cấp Ngày 3) Styling badge AST/Latency & hộp mã Pandas
danh_gia/
├── cach_cham.md             # (Cập nhật đồng bộ v2) Quy ước chấm 24 câu kín & 5 thước đo NLP
├── external_eval.py         # (Mới - Ngày 2) Loader & Metrics cho DataBench Lite, ConvFinQA dev & VN-BCTC
├── golden_test_100.json     # (Mới - Ngày 4) 100 câu tiếng Việt có đáp án vàng kiểm bằng Pandas độc lập
├── ket_qua_ablation.csv     # (Ngày 5) Kết quả M0–M4, Hybrid trên VN-BCTC 100 câu (PA, EA, Hallucination, Abstention F1, Robustness, Latency)
├── ket_qua_databench.csv    # (Ngày 5) Kết quả trên DataBench Lite 250 câu dev
├── ket_qua_convfinqa.csv    # (Ngày 5) Kết quả theo Turn 1 → Turn 4+ trên ConvFinQA dev
├── ket_qua.csv              # (Ngày 5) Bảng chấm độc lập 24 câu kín (bảo toàn lượt chấm đầu)
└── dung_thu_nguoi_dung.csv  # (Ngày 6) Nhật ký dùng thử 2 người theo thiết kế crossover
```

---

## 3. Kế hoạch chi tiết theo 3 phân hệ kỹ thuật

### 3.1. Phân hệ 1 — Vá lỗi Đa phiên & Nâng cấp Giao diện Web v2 (`app/`, Ngày 1 & Ngày 3 · ~6 giờ)

#### A. Vá lỗi Concurrency, Lịch sử 4 lượt & PDF cục bộ (Ngày 1)
1. **Cách ly phiên làm việc (Thread-Safe Multi-Session) tại `app/man_hinh.py` (dòng 170–171) & `app/phien_lam_viec.py`:**
   - Lỗi hiện tại: `khoi_chay_server()` khởi tạo duy nhất 1 đối tượng `phien = PhienLamViec()` dùng chung cho mọi kết nối của `ThreadingHTTPServer`, khiến 2 tab trình duyệt chạy song song bị ghi đè ngữ cảnh (`yeu_cau_truoc`, `ban_hien_tai`) và xảy ra race condition.
   - Cách vá chuẩn:
     - Quản lý `sessions: dict[str, PhienLamViec] = {}` được bảo vệ bằng `threading.Lock()` (và mỗi `PhienLamViec` cũng có `self._lock = threading.Lock()`).
     - Frontend `app/static/app.js` sinh `session_id` (UUID/ngẫu nhiên) lưu trong `sessionStorage` (riêng từng tab trình duyệt) và đính kèm header `X-Session-Id` vào mọi gọi `/api/init`, `/api/hoi`, `/api/bat-dau-lai`, `/api/xuat-phieu` (hoặc query `?session_id=...` cho link tải tệp `GET /api/xuat-phieu`).
     - Thêm cơ chế dọn phiên cũ (ví dụ tối đa 64 phiên LRU) để tránh rò rỉ bộ nhớ nếu chạy lâu.
2. **Lưu lịch sử hội thoại 4 lượt gần nhất (`lich_su_hoi_thoai`):**
   - Trong `PhienLamViec`, bổ sung `self.lich_su_hoi_thoai: list[dict]` lưu tối đa **4 lượt trả lời thành công gần nhất**, mỗi phần tử chứa đúng cấu trúc mà `src/hieu_cau/viet_lai_cau.py` của Đức Anh yêu cầu:
     ```python
     {
         "cau_hoi_viet_lai": ...,
         "ma_da_xet": [...],
         "ma_ket_qua": [...],
         "nam": [...],
         "chi_tieu": [...],
         "tom_tat_bang": ...,  # tóm tắt ngắn 1–2 dòng các giá trị chính
     }
     ```
   - Khi người dùng bấm **“↺ Bắt đầu lượt mới”** hoặc đổi bản dữ liệu → xóa sạch cả `yeu_cau_truoc` lẫn `lich_su_hoi_thoai`.
3. **Sửa lỗi gợi ý & ánh xạ PDF cục bộ:**
   - Sửa câu gợi ý số 1 trên `MINH_HOA_v1` tại `app/phien_lam_viec.py` (dòng 45 — hiện đang bị nối hai câu và chứa từ `"không"` từng gây lỗi rule cũ).
   - Cập nhật `tim_pdf_cuc_bo()` (`app/phien_lam_viec.py` dòng 108–126) ưu tiên đọc thẳng cột mới **`tep_pdf_cuc_bo`** từ `nguon.csv` (do Hưng bổ sung Ngày 1 theo quy ước `{MA}_{NAM}_BCTC_HN_KT.pdf`), giữ logic cũ làm fallback nếu đọc `v1` chưa cập nhật.

#### B. Nâng cấp Giao diện Web v2 (Ngày 3)
1. **Bộ chọn Chế độ NLP & Bản dữ liệu mặc định `v2` (`index.html`, `app.js`):**
   - Bổ sung dropdown **Chế độ NLP** trên thanh điều khiển:
     - `hybrid` (*Hybrid — Mặc định: Rule nhanh + QLoRA 3B / LLM*)
     - `qlora_local` (*QLoRA 3B Local — Ollama Offline*)
     - `llm_api` (*LLM Text-to-Pandas — API*)
     - `rule` (*Rule-based Baseline — M0*)
   - Truyền `che_do` lên `POST /api/hoi` → gọi `xu_ly_cau_hoi_v2(...)` của Hoan.
   - Khi `data/v2/` tồn tại, mặc định chọn `v2` khi khởi động (vẫn cho phép người dùng chuyển về `v1` hoặc `MINH_HOA_v1`).
2. **Thẻ minh bạch Neuro-Symbolic trên kết quả:**
   - **Câu hỏi sau giải tham chiếu (Rewritten Query):** Hiện rõ thẻ *"Câu hỏi hệ thống hiểu độc lập: ..."* khi `cau_hoi_viet_lai != cau_hoi_goc` ở câu hỏi nối tiếp.
   - **Badge trạng thái thực thi:** `Chế độ: ... · AST An toàn · Tự sửa: X vòng · Y ms`.
   - **Hộp thu gọn `<details>` xem Mã Pandas (`pandas_code`):** Escape HTML đầy đủ chống XSS, cho phép người dùng kiểm chứng trực tiếp hàm `def solve(df):` đã chạy.
3. **Định dạng bảng động đồng nhất 100% với Phiếu HTML của Hưng (Hợp đồng hậu tố cột):**
   - `*_dong`: quy đổi theo `don_vi_hien_thi` (`ty_dong` mặc định chia `1.000.000.000`, `trieu_dong` chia `1.000.000`, `dong` nguyên bản), làm tròn **2 chữ số thập phân** (trừ `dong` là số nguyên), dùng định dạng số Việt Nam (dấu `.` phân tách hàng nghìn, dấu `,` thập phân, giữ dấu âm `−`).
   - `*_pct`: hiển thị `19,88%` (2 chữ số thập phân).
   - `*_diem_pct`: hiển thị `−0,64 đpt` (2 chữ số thập phân).
   - `*_lan`: hiển thị `1,45 lần` (2 chữ số thập phân).
   - Mở rộng bảng nhãn tiếng Việt (`TEN_CHI_TIEU`, nhãn cột động) cho toàn bộ 8 chỉ tiêu `v2` (`tong_tai_san`, `no_phai_tra`, `von_chu_so_huu`, `hang_ton_kho`) và các tỷ số (`roe_pct`, `roa_pct`, `bien_lnst_pct`, `no_tren_vcsh_lan`, `cfo_tren_lnst_lan`, `ton_kho_tren_tts_pct`).

---

### 3.2. Phân hệ 2 — Bộ nạp & Thước đo cho 2 External Benchmarks (`danh_gia/external_eval.py`, Ngày 2 & Ngày 5 · ~6 giờ)

Xây dựng module `danh_gia/external_eval.py` chuẩn hóa, được `scripts/run_eval.py` của **Hoan** import trực tiếp:

1. **External Benchmark 1 — DataBench Lite (`SemEval-2025 Task 8`):**
   - Tải tập công khai: `datasets.load_dataset("cardiffnlp/databench", name="qa", split="dev")`.
   - Lấy mẫu phân tầng cố định **250 câu (`seed=42`)** phủ đủ 5 kiểu đáp án: `boolean`, `number`, `category`, `list[category]`, `list[number]`.
   - Cài hàm chấm **Relaxed Execution Accuracy (EA)** chuẩn SemEval-2025:
     - Chuỗi (`category`): chuẩn hóa chữ thường, cắt khoảng trắng thừa, bỏ dấu ngoặc kép thừa.
     - Số (`number`): đạt khi `|pred - gold| / max(|gold|, 1e-9) <= 0.01` (hoặc tuyệt đối `<= 1e-4` khi `gold == 0`).
     - `boolean`: chuẩn hóa `True/False`, `yes/no`, `1/0`.
     - Danh sách (`list[category]`, `list[number]`): so khớp từng phần tử / tập hợp tương ứng kiểu dữ liệu (bỏ qua thứ tự nếu câu không yêu cầu xếp hạng).
2. **External Benchmark 2 — ConvFinQA `dev` (`EMNLP 2022`):**
   - Tải tập `dev.json` chính thức từ GitHub/HuggingFace (tuyệt đối tách biệt với `train.json` mà Đức dùng!).
   - Chọn cố định **60 chuỗi hội thoại đa lượt (~200 lượt hỏi, `seed=42`)** có độ dài 2–4+ lượt.
   - Chạy và tổng hợp **EA tách riêng theo từng lượt (`Turn 1`, `Turn 2`, `Turn 3`, `Turn 4+`)** cho hai cấu hình:
     - *Có ConvFinQA Query Rewriter*
     - *Không có Query Rewriter (Ablation)*
   - Xuất dữ liệu đúng định dạng để `scripts/ve_bieu_do.py` của Hưng vẽ `hinh2_multiturn_curve.png`.

---

### 3.3. Phân hệ 3 — Golden Test 100 câu, 24 Câu Kín & Dùng thử 2 Người (Ngày 4–6 · ~9 giờ)

#### A. Bộ `danh_gia/golden_test_100.json` (Ngày 4)
Gồm **20 câu công khai cũ** (từ `src/hieu_cau/cau_thu.csv`) + **80 câu tiếng Việt mới** biên soạn có hệ thống trên `data/v2/` (96 ô), phủ đủ các lát cắt đánh giá:
- Tra cứu đơn/đa chỉ tiêu, đa năm (gồm 4 chỉ tiêu CĐKT mới).
- Công thức tài chính `v2`: `ROE`, `ROA`, `Nợ/VCSH`, `Hàng tồn kho / Tổng tài sản`, `Biên LNST`, `CFO / LNST`, tăng trưởng YoY, biên lãi gộp.
- So sánh, Top-k, xếp hạng có đồng hạng (`rank(method='min')`), lọc đa điều kiện & ngưỡng số động, bảng rỗng hợp lệ.
- Chuỗi hội thoại đa lượt **3–4 lượt** (giải tham chiếu *“mã đó”*, *“công ty đứng đầu”*, *“còn năm 2024?”*, *“thêm DGW”*).
- Ca từ chối & mơ hồ (`can_hoi_lai`, `ngoai_pham_vi`: `EPS`, `P/E`, `EBITDA`, báo cáo quý/riêng lẻ, từ *“lãi”* mơ hồ).
- **Nhóm Linguistic Robustness (30 câu):**
  - **15 câu tiếng Việt không dấu** (vd. *"roe cua pnj nam 2025 la bao nhieu"*).
  - **15 câu code-switching Anh–Việt** (vd. *"Tinh ROE va Debt to Equity cua MWG nam 2025"*).
- **Kiểm chứng đáp án vàng & Chống rò rỉ:**
  - Chạy script Pandas độc lập kiểm chứng 100% đáp án vàng trên `data/v2/so_lieu.csv`.
  - Chuyển danh sách 100 câu cho **Đức** chạy `src/training/kiem_tra_ro_ri.py` xác nhận `max_sim < 0.85` (**0% Data Leakage**) trước khi đánh giá Ngày 5.

#### B. Soạn & Chấm độc lập 24 Câu Kín (`danh_gia/ket_qua.csv`, Ngày 4–5)
- Biên soạn **24 câu giữ kín** theo đúng cấu trúc **6 nhóm × 4 câu** trong [cach_cham.md](../danh_gia/cach_cham.md):
  1. Tra cứu (4 câu)
  2. So sánh hoặc xếp hạng (4 câu)
  3. Tăng giảm (4 câu)
  4. Hỏi tiếp (4 câu — chạy đúng thứ tự tiền nhiệm)
  5. Tìm mã theo điều kiện (4 câu)
  6. Thiếu thông tin / ngoài phạm vi (4 câu)
- Tự tính đáp án độc lập từ báo cáo gốc + `data/v2/so_lieu.csv`; **không chia sẻ bộ đề với bất kỳ ai trước lượt chấm Ngày 5**.
- Chấm đủ mẫu số 24 (mọi câu lỗi/timeout = 0 điểm), ghi nguyên vẹn **kết quả lượt chấm đầu tiên** vào `danh_gia/ket_qua.csv` (mục tiêu đề xuất ≥ 20/24; công bố trung thực số thực đo).

#### C. Bộ 5 Thước đo Chuẩn NLP (Tổng hợp Ngày 5 cho `M0–M4, Hybrid`)
Cài đặt nhất quán trong `danh_gia/external_eval.py`:
1. **PA (Program Accuracy, %):** Đúng thực thể mã, năm, chỉ tiêu và logic công thức / điều kiện lọc (theo tinh thần **ViNumQA · VLSP 2025**).
2. **EA (Execution Accuracy, %):** Đúng đáp án số trong sai số tương đối `<= 0,01%` (trên VN-BCTC) và đúng tập mã kết quả.
3. **Hallucination Rate (%):** Tỷ lệ câu sinh ra con số không có căn cứ / sai tính toán số học (tách biệt rõ lỗi tính sai ở `M1 Direct CoT` với `M3/M4`).
4. **Abstention F1:** Precision, Recall, F1 trên nhóm câu `can_hoi_lai` & `ngoai_pham_vi`.
5. **Linguistic Robustness & Latency:** EA tách 3 nhóm (*Chuẩn tiếng Việt* / *Không dấu* / *Code-switching*) và độ trễ **p50 / p95 (ms)**.

#### D. Nghiên cứu Dùng thử 2 Người thật — Thiết kế Crossover (Ngày 6)
- Thiết kế **2 bài nhiệm vụ tương đương (Bài A & Bài B)**: mỗi bài yêu cầu (1) so sánh hoặc sàng lọc 2–4 công ty trên BCTC thật, (2) mở đúng trang PDF nguồn xác nhận số gốc, (3) xuất được phiếu tóm tắt mang ra ngoài ứng dụng.
- **Đảo thứ tự (Crossover) để loại bỏ hiệu ứng học quen:**
  - **Người dùng 1:** Làm tay Bài A (dùng PDF + Excel/máy tính) → Dùng ứng dụng Bài B.
  - **Người dùng 2:** Dùng ứng dụng Bài A → Làm tay Bài B.
- Ghi chép trung thực vào `danh_gia/dung_thu_nguoi_dung.csv`: `nguoi_dung`, `bai`, `phuong_phap` (`thu_cong`/`ung_dung`), `thu_tu`, `thoi_gian_giay`, `do_dung` (`dat`/`khong_dat`), `so_lan_nho_tro_giup`, `diem_lung_tung`, `nhan_xet`. **Giữ nguyên kết quả kể cả nếu có lượt làm tay nhanh hơn.**

---

## 4. Lịch thực hiện chi tiết 7 ngày (Mốc bàn giao 22:00 hằng ngày)

| Ngày | Nhiệm vụ cụ thể | Đầu ra bàn giao bắt buộc (22:00) | Phối hợp |
|---|---|---|---|
| **Ngày 1** | Vá multi-session + `threading.Lock()` ở `man_hinh.py`/`phien_lam_viec.py`, thêm `X-Session-Id` (`sessionStorage`), lưu lịch sử 4 lượt, sửa gợi ý `MINH_HOA_v1` dòng 45, đọc `tep_pdf_cuc_bo`. | PR vá đa phiên trên nhánh `huong/app-benchmark`; 2 tab song song không đè ngữ cảnh. | Nhận tên cột `tep_pdf_cuc_bo` từ **Hưng**; khớp format `lich_su` 4 lượt với **Đức Anh**. |
| **Ngày 2** | Viết `danh_gia/external_eval.py`: loader **DataBench Lite (250 dev, `seed=42`)**, loader **ConvFinQA `dev` (60 hội thoại ~200 lượt)**, cài trọn bộ metric **PA, EA, Relaxed EA, Hallucination Rate, Abstention F1, p50/p95**. | `danh_gia/external_eval.py` chạy tải đề & chấm smoke test thành công. | Chốt interface import với `scripts/run_eval.py` của **Hoan**. |
| **Ngày 3** | Nâng cấp Web UI v2 (`index.html`, `app.js`, `styles.css`, `phien_lam_viec.py`): dropdown chế độ NLP, mặc định `v2`, hiện Rewritten Query, mã Pandas, badge AST/số vòng sửa/ms, bảng động 2 chữ số thập phân. | Giao diện Web v2 hoàn chỉnh chạy thông suốt với `xu_ly_cau_hoi_v2()` của Hoan & phiếu v2 của Hưng. | Ghép API với **Hoan** & kiểm đồng bộ đơn vị/làm tròn với **Hưng**. |
| **Ngày 4** | Hoàn thiện **`danh_gia/golden_test_100.json`** (kiểm đáp án vàng bằng Pandas độc lập); gửi câu hỏi cho Đức chạy Leakage Guard; tự soạn & khóa riêng **24 câu kín** (không chia sẻ). | `danh_gia/golden_test_100.json` sạch 0% leakage; bộ 24 câu kín sẵn sàng chấm Ngày 5. | Gửi 100 câu cho **Đức** kiểm `max_sim < 0.85`; chốt tên cột CSV kết quả cho `ve_bieu_do.py` của **Hưng**. |
| **Ngày 5** | Phối hợp Hoan chạy xong 3 suite trên `run_eval.py`; độc lập chấm **24 câu kín** lưu `danh_gia/ket_qua.csv`; tổng hợp đầy đủ bảng điểm PA, EA, Hallucination, Abstention F1, Robustness, Latency. | Đủ 4 bảng số liệu thật (`ket_qua_ablation.csv`, `ket_qua_databench.csv`, `ket_qua_convfinqa.csv`, `ket_qua.csv`) giao Hưng vẽ biểu đồ. | Bàn giao ngay cho **Hưng** vẽ 4 biểu đồ 300 DPI. |
| **Ngày 6** | Tổ chức buổi **dùng thử 2 người thật** theo thiết kế crossover xuất `danh_gia/dung_thu_nguoi_dung.csv`; tham gia họp **Manual Error Taxonomy** (1h); gửi Hưng toàn bộ nội dung mục Thực nghiệm & Đánh giá. | `dung_thu_nguoi_dung.csv` + phần viết báo cáo & slide mục Thực nghiệm gửi **Hưng**. | Họp Error Taxonomy do **Hưng** chủ trì. |
| **Ngày 7** | Cùng Hoan kiểm tra UI v2, bảng điểm 24 câu và bằng chứng dùng thử trên **máy tính thứ hai**; diễn tập 9–10 phút và luyện thử trực tiếp 1 câu hỏi mới từ giảng viên. | Sẵn sàng trình bày khung **7:15–9:30** & demo Q&A sống. | Phối hợp **Hoan** & **Hưng** nghiệm thu cuối. |

---

## 5. Rủi ro kỹ thuật & Phương án dự phòng

| Rủi ro | Dấu hiệu nhận biết | Biện pháp xử lý chuẩn |
|---|---|---|
| **Link tải phiếu (`GET /api/xuat-phieu`) không gửi được header `X-Session-Id`** | Bấm nút *Xuất phiếu* trả `404` khi dùng `<a download>` hoặc `window.location` | Hỗ trợ đọc `session_id` từ cả header `X-Session-Id` lẫn query parameter `?session_id=...` (hoặc dùng `fetch()` kèm header rồi tạo Blob download). |
| **Dataset HuggingFace `databench` hoặc `convfinqa` tải chậm / đổi tên cấu hình** | `load_dataset` lỗi mạng hoặc sai `config_name` | Kiểm tra tải và cache cục bộ ngay từ Ngày 2; lưu danh sách 250 ID mẫu DataBench và 60 ID hội thoại ConvFinQA vào JSON manifest trong `danh_gia/` để luôn tái lập y hệt. |
| **Lệch định dạng số giữa UI và Phiếu HTML** | UI hiện `19.88%` còn phiếu hiện `19,88%` hoặc lệch số chữ số thập phân | Thống nhất dùng đúng quy tắc 2 chữ số thập phân + dấu `,` thập phân, dấu `.` hàng nghìn, dấu âm `−` theo Mục 2.3 [AGENTS.md](../AGENTS.md); viết test so chéo kết quả UI vs Phiếu. |
| **Câu trong `golden_test_100.json` vô tình trùng gần với `train_sft.jsonl`** | `kiem_tra_ro_ri.py` của Đức báo `sim >= 0.85` | Giữ nguyên bộ 24 câu kín hoàn toàn độc lập; với `golden_test_100.json`, phối hợp Đức lọc câu trùng khỏi tập train (hoặc viết lại câu test bằng cách diễn đạt khác biệt hoàn toàn) rồi chạy kiểm lại `max_sim < 0.85`. |

---

## 6. Checklist nghiệm thu & Phần trình bày Ngày 7

### Checklist bàn giao bắt buộc
- [ ] Hai tab trình duyệt mở song song chạy hoàn toàn độc lập, không bị ghi đè ngữ cảnh hay race condition; giữ tốt lịch sử 4 lượt.
- [ ] Giao diện Web v2 có dropdown chọn chế độ NLP, mặc định nạp `v2`, hiển thị rõ **Rewritten Query**, **Mã Pandas**, badge `AST An toàn · Tự sửa · ms`, mở đúng PDF cục bộ bằng `tep_pdf_cuc_bo`, và định dạng bảng động khớp 100% Phiếu HTML.
- [ ] Có đủ 5 tệp số liệu thực nghiệm thật, tái lập được: `ket_qua_databench.csv`, `ket_qua_convfinqa.csv`, `ket_qua_ablation.csv`, `danh_gia/ket_qua.csv` (bảo toàn lượt chấm đầu 24 câu kín), `danh_gia/dung_thu_nguoi_dung.csv`.
- [ ] `golden_test_100.json` đã kiểm đáp án vàng bằng Pandas độc lập và được Đức xác nhận `0% Data Leakage`.
- [ ] Không sửa tệp ngoài `app/` và `danh_gia/`.

### Nhiệm vụ trình bày & Phản biện (Ngày 7)
- **Khung thời gian (7:15–9:30 — 2 phút 15 giây, chốt bài & live test):** Trình bày kết quả Ablation trên **DataBench Lite**, **ConvFinQA `dev`**, **VN-BCTC 100 câu** (PA, EA, Hallucination Rate, Abstention F1, Linguistic Robustness), điểm thực đo **24 câu kín**, kết quả **dùng thử 2 người (crossover)**, và chạy thử trực tiếp **1 câu hỏi mới từ giảng viên**.
- **Câu hỏi phản biện phụ trách chính:**
  - *Câu 2:* Tại sao phải đánh giá song song **PA (Program Accuracy)** và **EA (Execution Accuracy)**? (Dẫn **ViNumQA · VLSP 2025**: chống đoán đúng đáp án bằng công thức sai).
  - *Câu 3 (phối hợp Đức):* Chứng minh tính khách quan của đánh giá ngoài miền (DataBench Lite / ConvFinQA `dev`) và bộ 24 câu kín độc lập.
