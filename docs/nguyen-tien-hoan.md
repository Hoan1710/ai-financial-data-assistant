# Nguyễn Tiến Hoan · 24022334 | AST Security Sandbox, Self-Correction, Provenance Auto-Tracker & Hạ tầng Thực nghiệm

> **Liên kết tài liệu:** [AGENTS.md](../AGENTS.md) · [README.md](../README.md) · [Kế hoạch tổng thể 7 ngày](ke_hoach_cong_viec_7_ngay_chi_tiet.md)

---

## 1. Hồ sơ vai trò & Phạm vi sở hữu tệp

| Hạng mục | Chi tiết |
|---|---|
| **Thành viên / MSSV** | Nguyễn Tiến Hoan · `24022334` |
| **Vai trò chính (v2)** | Technical Integrator: `AST Security Sandbox`, `Execution-Feedback Self-Correction Loop`, `Provenance Auto-Tracker`, Hạ tầng Thực nghiệm tái lập (`scripts/run_eval.py`) & Nghiệm thu máy thứ hai |
| **Nhánh Git** | `hoan/sandbox-eval` |
| **Thư mục / Tệp sở hữu độc quyền (được sửa)** | `src/tinh_so/`, `scripts/run_eval.py`, `requirements.txt`, `requirements-train.txt`, `.gitignore`, `AGENTS.md` (khi chốt thay đổi hợp đồng chung), `docs/nguyen-tien-hoan.md` |
| **Chỉ đọc (Read-only) từ đồng đội** | `data/v1/`, `data/v2/`, `src/hieu_cau/` (Đức Anh), `danh_gia/*.json` & `danh_gia/external_eval.py` (Hưởng) |
| **Ước tính khối lượng** | **~21 giờ** phân bổ trong 7 ngày (mốc đồng bộ **22:00** hằng ngày) |

> **Kế thừa từ `v1 → v2`:** Ở `v1`, Hoan đã xây dựng hoàn chỉnh `du_lieu.py`, `phep_tinh.py`, `tra_loi.py`, `ket_noi.py`, `mau_ban_giao.md` và bộ unit test `test_tinh_so.py`, `test_ket_noi.py`. Sang `v2`, toàn bộ luồng `v1` phải tiếp tục chạy nguyên vẹn cho chế độ `M0 (rule)` và pass 100% test cũ, đồng thời mở rộng lớp **Symbolic Execution Engine an toàn** cho mọi đoạn mã `def solve(df):` sinh từ LLM/QLoRA.

---

## 2. Mục tiêu kỹ thuật & Vị trí trong kiến trúc Neuro-Symbolic

Hoan chịu trách nhiệm trả lời hai câu hỏi sống còn của hệ thống:
1. **“Thực thi mã Python/Pandas do LLM sinh trên máy chủ có an toàn tuyệt đối (chống Code Injection & vòng lặp vô hạn trên Windows) không?”**
2. **“Với câu hỏi tự do (`ROE`, `ROA`, lọc đa ngưỡng), hệ thống làm sao tự sửa lỗi runtime và tự động truy vết ngược từng con số về đúng trang PDF gốc?”**

### Cấu trúc tệp thuộc sở hữu của Hoan
```text
├── .gitignore
├── requirements.txt                # Runtime Web App + NLP nhẹ (pandas, sentence-transformers, google-genai, ...)
├── requirements-train.txt          # Training / Eval / Charts (datasets, matplotlib, pymupdf, peft, trl, bitsandbytes)
├── scripts/
│   └── run_eval.py                 # (Mới - Ngày 4–5) CLI thực nghiệm tái lập (seed=42) cho toàn bộ benchmark
└── src/tinh_so/
    ├── __init__.py                 # Export API v1 + v2 (xu_ly_cau_hoi_v2, thuc_thi_sandbox)
    ├── mau_ban_giao.md             # Hợp đồng kết quả dùng chung (bổ sung 5 trường v2)
    ├── du_lieu.py                  # (Cập nhật Ngày 1) Nạp động danh mục 4/8 chỉ tiêu từ data/danh_muc.csv
    ├── phep_tinh.py                # (Giữ nguyên) Phép tính chuẩn v1
    ├── tra_loi.py                  # (Cập nhật Ngày 1) Hỗ trợ tập CHI_TIEU động, giữ tương thích 100% v1
    ├── sandbox_pandas.py           # (Mới - Ngày 2) 3 lớp bảo vệ AST + Restricted Globals + Windows Timeout + NaN Guard
    ├── test_sandbox.py             # (Mới - Ngày 2) >= 8 test tấn công bảo mật, timeout & immutability
    ├── ket_noi.py                  # (Nâng cấp Ngày 3) Provenance Auto-Tracker + Self-Correction 2 vòng + xu_ly_cau_hoi_v2()
    ├── test_tinh_so.py             # (Giữ pass 100%)
    └── test_ket_noi.py             # (Mở rộng test ghép v2)
```

### 5 trường bổ sung trong phản hồi của `src/tinh_so/` (Hoan → Hưởng & Hưng)
Giữ nguyên 100% toàn bộ các trường của `mau_ban_giao.md` (`trang_thai`, `thong_bao`, `yeu_cau`, `ban_du_lieu`, `thoi_diem_utc`, `bang`, `cac_ma_da_kiem`, `do_phu`, `thieu_du_lieu`, `khong_du_dieu_kien`, `so_lieu_da_dung`, `nguon`, `buoc_tinh`, `don_vi`), bổ sung **5 trường tùy chọn** (luôn có mặt ở luồng `v2`):
- `che_do_nlp`: `"rule" | "direct_cot" | "llm_api" | "qlora_local" | "hybrid"` (ghi rõ backend thực tế đã chạy).
- `cau_hoi_viet_lai`: Câu hỏi tiếng Việt sau bước ConvFinQA Query Rewriter (chuỗi gốc nếu không cần viết lại).
- `pandas_code`: Mã nguồn `def solve(df):` đã chạy thành công (`null` ở `M0` / `M1` / `hoi_lai` / `ngoai_pham_vi`).
- `so_vong_sua`: Số vòng Self-Correction đã kích hoạt (`0`, `1`, hoặc `2`).
- `thoi_gian_ms`: Tổng thời gian xử lý end-to-end tính bằng mili-giây (số thực làm tròn 2 chữ số).

---

## 3. Kế hoạch chi tiết theo 4 phân hệ kỹ thuật

### 3.1. Nạp động `v1/v2` & Chuẩn hóa môi trường (Ngày 1 · ~1,5 giờ)

1. **Cập nhật `src/tinh_so/du_lieu.py` và `src/tinh_so/tra_loi.py`:**
   - Thêm hàm `nap_danh_muc_chi_tieu(duong_dan="data/danh_muc.csv") -> set[str]` đọc động các dòng `loai == "chi_tieu"`.
   - Trong `tra_loi.py`: giữ `CHI_TIEU_MAC_DINH` gồm 4 chỉ tiêu `v1` làm fallback, đồng thời cho phép nạp động toàn bộ 8 chỉ tiêu của `v2` từ `data/danh_muc.csv` (khi chạy `v1`, dữ liệu vẫn hợp lệ và 40 unit test cũ pass 100%).
   - Chuẩn hóa cột `tep_pdf_cuc_bo` (tùy chọn trong `nguon.csv`) được giữ nguyên đi qua `chuan_hoa_du_lieu()` để UI của Hưởng và Phiếu của Hưng đọc trực tiếp.
2. **Cập nhật `.gitignore`:**
   - Bổ sung chặn triệt để: `*.gguf`, `*.safetensors`, `*.bin`, `*.pt`, `data/tmp_pages/`, `outputs/`, `wandb/`, `*.log`, `.huggingface/`.
3. **Tách rõ 2 tệp phụ thuộc:**
   - `requirements.txt`: thư viện chạy Web App & suy luận (`pandas>=2.2,<4`, `numpy`, `sentence-transformers`, `google-genai`, `requests`).
   - `requirements-train.txt`: thư viện trích PDF, huấn luyện, eval và vẽ biểu đồ (`-r requirements.txt`, `datasets`, `matplotlib`, `pymupdf`, `peft`, `trl`, `bitsandbytes`, `accelerate`, `reportlab`).

---

### 3.2. AST Security Sandbox Executor (`src/tinh_so/sandbox_pandas.py`, Ngày 2 · ~6 giờ)

> **Cột mốc chặn đường (Critical Path):** Phải bàn giao `sandbox_pandas.py` chạy ổn định trước **22:00 Ngày 2** để **Đức** dùng làm bộ lọc Execution-Verified Rejection Sampling cho tập train SFT vào sáng Ngày 3!

Thiết kế **3 lớp bảo vệ độc lập (Defense-in-Depth)**:

#### Lớp 1 — AST Static Validator (`kiem_tra_ast(code_str: str) -> ast.Module`)
Parse bằng `ast.parse(code_str)` và duyệt toàn bộ cây cú pháp `ast.walk(tree)`:
- **Chặn nút AST nguy hiểm:** `ast.Import`, `ast.ImportFrom`, `ast.Global`, `ast.Nonlocal`, `ast.Delete`, `ast.With`, `ast.AsyncWith`, `ast.AsyncFunctionDef`, `ast.Await`, `ast.ClassDef`.
- **Chặn mọi truy cập dunder / private attribute:** Nếu `isinstance(node, ast.Attribute) and node.attr.startswith("_")` → ném `SecurityError` (chặn hoàn toàn chuỗi leo thang `().__class__.__base__.__subclasses__()`).
- **Chặn định danh cấm (`ast.Name` / `ast.Call`):** `exec`, `eval`, `compile`, `open`, `__import__`, `getattr`, `setattr`, `delattr`, `hasattr`, `globals`, `locals`, `vars`, `dir`, `input`, `breakpoint`, `memoryview`, `type`, `object`, `super`, `os`, `sys`, `subprocess`, `pathlib`, `shutil`, `socket`, `urllib`, `http`, `requests`, `pickle`, `ctypes`, `importlib`.
- **Chặn các phương thức Pandas đọc/ghi IO hoặc thực thi chuỗi:** `to_csv`, `read_csv`, `to_excel`, `read_excel`, `to_pickle`, `read_pickle`, `to_sql`, `read_sql`, `to_parquet`, `read_parquet`, `to_json`, `eval`, `query` (nếu có nguy cơ injection) hoặc kiểm soát chặt.
- **Kiểm tra cấu trúc bắt buộc:** Ở cấp top-level phải tồn tại **đúng 1 định nghĩa hàm `def solve(df):`** (không cho phép thực thi câu lệnh độc hại ngoài thân hàm).

#### Lớp 2 — Restricted Globals & Hard Timeout trên Windows
- Tạo namespace tối thiểu:
  ```python
  SAFE_BUILTINS = {
      "abs": abs, "min": min, "max": max, "sum": sum, "len": len,
      "round": round, "sorted": sorted, "list": list, "dict": dict,
      "set": set, "tuple": tuple, "int": int, "float": float,
      "str": str, "bool": bool, "range": range, "enumerate": enumerate,
      "zip": zip, "any": any, "all": all, "isinstance": isinstance,
      "None": None, "True": True, "False": False,
  }
  safe_globals = {"__builtins__": SAFE_BUILTINS, "pd": pd, "np": np, "math": math}
  ```
- Luôn truyền **`df.copy(deep=True)`** vào `solve(...)` để mã sinh ra không bao giờ làm hỏng DataFrame dùng chung trong cache phiên.
- **Lưu ý kỹ thuật Windows (rất quan trọng):**
  - `signal.SIGALRM` **không tồn tại trên Windows**.
  - Dùng `concurrent.futures.ThreadPoolExecutor(max_workers=1)` với `future.result(timeout=3.0)` cho latency thấp trong trường hợp thường; **tuy nhiên** lưu ý rằng thread Python không thể cưỡng chế ngắt vòng lặp `while True: pass` ngốn CPU. Vì vậy khuyến nghị cài chế độ timeout bằng **worker process tách biệt** (`multiprocessing.Process` với `p.join(timeout=3.0)` và `p.terminate()` khi quá hạn, có thể bật cờ `use_subprocess=True` khi chạy đánh giá/production) hoặc giới hạn thêm ở AST (chặn `ast.While` vì thao tác Pandas chuẩn hoàn toàn dùng vectorized ops hoặc `for` hữu hạn!). Chặn `ast.While` + `ThreadPoolExecutor(timeout=3.0)` (hoặc `multiprocessing`) sẽ giải quyết dứt điểm infinite loop trên Windows mà vẫn giữ latency `< 5ms`!

#### Lớp 3 — Chuẩn hóa đầu ra & `NaN`/`Inf` Guard
- Chuyển đổi mọi kiểu trả về hợp lệ (`pd.DataFrame`, `pd.Series`, `list[dict]`, `dict`, scalar) về dạng chuẩn `list[dict]`.
- Ép toàn bộ `np.integer`, `np.floating`, `np.bool_` sang kiểu Python thuần (`int`, `float`, `bool`).
- Chuyển mọi `NaN`, `pd.NA`, `float('inf')`, `float('-inf')` sang `None` và kiểm chứng bằng `json.dumps(rows, ensure_ascii=False, allow_nan=False)`.

#### Kiểm thử bảo mật (`src/tinh_so/test_sandbox.py`)
Viết tối thiểu **8 test case tấn công & biên**:
1. `import os; os.system("whoami")` → bị chặn (`SecurityError`).
2. `__import__("os").listdir(".")` → bị chặn.
3. `open("data/v1/so_lieu.csv").read()` → bị chặn.
4. `().__class__.__base__.__subclasses__()` → bị chặn (dunder attribute).
5. `eval("1+1")` / `exec("x=1")` / `getattr(pd, "__builtins__")` → bị chặn.
6. Vòng lặp vô hạn (`while True: pass` hoặc `for` khổng lồ) → bị chặn bởi AST / timeout ≤ 3s trên Windows.
7. Mã cố tình sửa `df.loc[:, "gia_tri_dong"] = 0` → `df` gốc bên ngoài **không thay đổi**.
8. Đầu ra chứa `np.nan`, `np.inf`, `np.int64` → được chuẩn hóa sạch về JSON hợp lệ (`allow_nan=False`).

---

### 3.3. Provenance Auto-Tracker & Self-Correction Loop (`src/tinh_so/ket_noi.py`, Ngày 3 · ~6 giờ)

#### A. Provenance Auto-Tracker (`truy_vet_nguon`)
Giải quyết điểm yếu lớn nhất của các hệ thống Text-to-Pandas thông thường (chỉ trả số mà mất nguồn tài liệu):
```python
def truy_vet_nguon(
    so_lieu: pd.DataFrame,
    nguon: pd.DataFrame,
    pham_vi_su_dung: dict,
    bang: list[dict],
    pandas_code: str,
) -> dict:
    """Trả {"so_lieu_da_dung", "nguon", "cac_ma_da_kiem", "do_phu", "thieu_du_lieu"}"""
```
- **Bước 1:** Thu thập hợp của các thực thể `(ma, nam, chi_tieu)` từ 3 nguồn độc lập:
  1. Trường `pham_vi_su_dung` do `src/hieu_cau/` trả về.
  2. Giá trị các cột `ma`, `nam`, `nam_goc` xuất hiện trong `bang` kết quả.
  3. Hằng số chuỗi/số nguyên tìm thấy trong cây AST của `pandas_code` khớp với danh mục mã, năm, chỉ tiêu hợp lệ.
- **Bước 2:** Lọc đúng các dòng liên quan trong `so_lieu` → sinh `so_lieu_da_dung`, nối sang `nguon.csv` theo khóa ngoại `ma_nguon` để lấy đầy đủ `tai_lieu`, `duong_dan`, `tep_pdf_cuc_bo`, `trang`, `dong`, `cot`, `don_vi_goc`.
- **Bước 3:** Đối chiếu tích Đề-các `ma × nam × chi_tieu` cần kiểm để tính chính xác `cac_ma_da_kiem`, `do_phu = {"du": ..., "tong": ...}` và danh sách `thieu_du_lieu` (giữ đúng tinh thần trung thực khi thiếu dữ liệu).

#### B. Execution-Feedback Self-Correction Loop & `xu_ly_cau_hoi_v2(...)`
1. Ghi nhận `t0 = time.perf_counter()`.
2. Gọi `bo_dinh_tuyen.py` của **Đức Anh** với `(cau_hoi, ma_dang_chon, lich_su, bat_dau_lai, che_do)`.
3. Xử lý phân nhánh:
   - Nếu `trang_thai in {"can_hoi_lai", "ngoai_pham_vi"}`: chuyển sang định dạng `tra_loi` chuẩn (`hoi_lai` / `ngoai_pham_vi`), `so_vong_sua = 0`.
   - Nếu `che_do_thuc_te == "rule"` (`M0`): chạy thẳng luồng `chuyen_yeu_cau` → `tra_loi` của `v1` (bảo toàn 100% hành vi chuẩn).
   - Nếu `che_do_thuc_te == "direct_cot"` (`M1`): đóng gói trực tiếp đáp án số từ model (phục vụ Ablation).
   - Nếu có `pandas_code` (`M3 / M4 / Hybrid`):
     - Thực thi qua `sandbox_pandas.py`.
     - Nếu phát sinh lỗi (`SecurityError`, `SyntaxError`, `KeyError`, `TypeError`, `ValueError`, `ZeroDivisionError`, `TimeoutError`): đóng gói ngữ cảnh phản hồi `{loi: str(err), cot_hop_le: list(so_lieu.columns), chi_tieu_hop_le: [...], ma_hop_le: [...]}` và gọi `sua_code_pandas()` của Đức Anh **tối đa 2 vòng** (`so_vong_sua` tăng `1 → 2`).
     - Sau khi chạy thành công: gọi `truy_vet_nguon(...)`, tạo phản hồi đầy đủ theo `mau_ban_giao.md` + 5 trường mới (`che_do_nlp`, `cau_hoi_viet_lai`, `pandas_code`, `so_vong_sua`, `thoi_gian_ms`).
     - Nếu vẫn lỗi sau 2 vòng sửa: trả trạng thái lỗi rõ ràng (`yeu_cau_loi`), tuyệt đối không bịa con số.

---

### 3.4. Script Thực nghiệm Tái lập `scripts/run_eval.py` & Kiểm tra Máy thứ hai (Ngày 4–5 & 7 · ~7,5 giờ)

Xây dựng CLI duy nhất bảo đảm tính tái lập (**100% Reproducible với `seed=42`, `temperature=0.0`**):

```powershell
# 1. Ablation + Linguistic Robustness + Multi-turn trên VN-BCTC (Golden Test 100 câu)
python scripts/run_eval.py --suite vn_bctc --modes rule,direct_cot,llm_api,qlora_local,hybrid --seed 42 --out danh_gia/ket_qua_ablation.csv

# 2. External Benchmark 1: DataBench Lite (SemEval-2025 Task 8 · 250 câu dev)
python scripts/run_eval.py --suite databench_lite --limit 250 --modes llm_api,qlora_local --seed 42 --out danh_gia/ket_qua_databench.csv

# 3. External Benchmark 2: ConvFinQA dev (60 chuỗi hội thoại ~200 lượt)
python scripts/run_eval.py --suite convfinqa --limit 200 --modes llm_api,qlora_local --seed 42 --out danh_gia/ket_qua_convfinqa.csv
```

**Yêu cầu kỹ thuật của `scripts/run_eval.py`:**
- Gọi các hàm nạp đề & tính metric chuẩn (PA, EA, Hallucination Rate, Abstention F1, Turn 1–4 curve, p50/p95 Latency) từ `danh_gia/external_eval.py` của **Hưởng**.
- Xuất song song:
  1. File **CSV tổng hợp** (`--out`) để `scripts/ve_bieu_do.py` của Hưng đọc trực tiếp vẽ 4 biểu đồ 300 DPI.
  2. File **JSONL dự đoán chi tiết từng câu** (vd. `danh_gia/logs/{suite}_{mode}_preds.jsonl`, ghi rõ `id`, `cau_hoi`, `cau_hoi_viet_lai`, `pandas_code`, `so_vong_sua`, `pred`, `gold`, `pa_ok`, `ea_ok`, `latency_ms`, `loi`) phục vụ buổi họp **Manual Error Taxonomy** Ngày 6.
- Mọi câu timeout, JSON hỏng, hoặc lỗi sandbox đều tính **0 điểm trong tổng mẫu số** (không drop khỏi tập đánh giá).
- Hỗ trợ cơ chế checkpoint/resume (nếu API gián đoạn giữa chừng không phải chạy lại từ câu 1).

---

## 4. Lịch thực hiện chi tiết 7 ngày (Mốc bàn giao 22:00 hằng ngày)

| Ngày | Nhiệm vụ cụ thể | Đầu ra bàn giao bắt buộc (22:00) | Phối hợp |
|---|---|---|---|
| **Ngày 1** | Cập nhật `du_lieu.py`, `tra_loi.py` nạp động `danh_muc.csv` (hỗ trợ 8 chỉ tiêu, pass 100% test `v1`); cập nhật `.gitignore`, `requirements.txt`, `requirements-train.txt`. | PR nền tảng `v2` trên nhánh `hoan/sandbox-eval`; 40 test cũ pass 100%. | Chốt tên cột `tep_pdf_cuc_bo` với **Hưng**; chốt Contract `nlp-v2.0` với **Đức Anh**. |
| **Ngày 2** | Cài `src/tinh_so/sandbox_pandas.py` (3 lớp bảo mật + Windows timeout + NaN guard) và `test_sandbox.py` (≥ 8 payload tấn công). | **`sandbox_pandas.py` + `test_sandbox.py` pass 100%** — bàn giao ngay cho Đức. | **Bàn giao ưu tiên cao cho Đức** để lọc tập SFT sáng Ngày 3. |
| **Ngày 3** | Cài `truy_vet_nguon()` (Provenance Auto-Tracker), Self-Correction Loop (2 vòng) và `xu_ly_cau_hoi_v2()` trong `ket_noi.py`; cập nhật `mau_ban_giao.md`. | Luồng `M0/M1/M3` chạy trọn từ câu hỏi tự do đến bảng + nguồn PDF + 5 trường mới. | Ghép với `bo_dinh_tuyen.py` của **Đức Anh**, bàn giao API cho **Hưởng** (UI v2) & **Hưng** (Phiếu v2). |
| **Ngày 4** | Ghép đủ 5 chế độ (`M0–M4, Hybrid`) khi Đức giao `vnfin-3b`; hoàn thiện `scripts/run_eval.py` nối `external_eval.py` của Hưởng; chạy smoke test 10 câu mỗi suite. | `scripts/run_eval.py` hoàn chỉnh; đủ 5 chế độ chạy thông suốt end-to-end. | Nhận `vnfin-3b` qua **Đức Anh**; nhận `external_eval.py` & `golden_test_100.json` từ **Hưởng**. |
| **Ngày 5** | Chạy trọn bộ `scripts/run_eval.py` với `seed=42` cho 3 suite (`vn_bctc`, `databench_lite`, `convfinqa`); lưu đầy đủ CSV tổng hợp & JSONL log chi tiết. | `ket_qua_ablation.csv`, `ket_qua_databench.csv`, `ket_qua_convfinqa.csv` + JSONL logs bàn giao Hưởng & Hưng. | Phối hợp **Đức** (chạy `M4`), **Hưởng** (chấm tổng hợp) & **Hưng** (vẽ 4 biểu đồ). |
| **Ngày 6** | Tham gia họp **Manual Error Taxonomy** (1 giờ); thống kê tỷ lệ thành công của Self-Correction vòng 1 vs vòng 2; gửi Hưng nội dung báo cáo & slide mục AST Sandbox, Self-Correction & Provenance. | Số liệu Self-Correction + đoạn viết báo cáo & slide gửi **Hưng**. | Họp nhóm do **Hưng** chủ trì. |
| **Ngày 7** | Thực hiện **Nghiệm thu sạch trên máy tính thứ hai** theo đúng `README.md`: tạo `.venv` mới, cài `requirements.txt`, chạy pass 100% `python -m unittest discover -s src -v`, chạy kiểm chứng `run_eval.py`, mở UI + mở phiếu offline; diễn tập 9–10 phút. | Xác nhận 10/10 checklist nghiệm thu trên máy thứ hai; sẵn sàng mở màn **0:00–1:45**. | Phối hợp **Hưởng** & **Hưng** kiểm cuối trước khi nộp. |

---

## 5. Rủi ro kỹ thuật & Phương án dự phòng

| Rủi ro | Dấu hiệu nhận biết | Biện pháp xử lý chuẩn |
|---|---|---|
| **Timeout không ngắt được vòng lặp CPU trên Windows** | `ThreadPoolExecutor` hết timeout nhưng thread nền vẫn chạy 100% CPU | Cấm `ast.While` ngay tại Lớp 1 (AST Validator) + dùng worker process (`multiprocessing`) có `terminate()` cho chế độ eval batch. |
| **Lỗ hổng Sandbox qua phương thức Pandas (`df.eval`, `df.query`)** | Code sinh ra gọi `df.eval("@__import__('os')...")` | Đưa `eval`, `query`, `to_csv`, `read_csv`, `to_pickle`, `pipe` vào blacklist tên thuộc tính ở Lớp 1 AST Validator. |
| **Provenance Auto-Tracker bỏ sót nguồn khi code dùng biến trung gian** | Bảng có `ROE` nhưng `nguon` thiếu `von_chu_so_huu` | Kết hợp 3 nguồn: `pham_vi_su_dung` (từ NLP) ∪ mã/năm trong `bang` ∪ hằng số AST; thêm đối chiếu cột kết quả (`roe_pct` ⇒ bắt buộc gồm `loi_nhuan_sau_thue` & `von_chu_so_huu`). |
| **Vòng Self-Correction bị lặp vô hạn hoặc mất thời gian** | Latency vọt > 10s | Cứng hóa giới hạn tối đa **2 vòng sửa**, truyền traceback ngắn gọn (< 500 ký tự) + đúng danh sách giá trị hợp lệ của `ma`, `nam`, `chi_tieu`. |
| **Mất kết nối API giữa chừng khi chạy 250 câu DataBench** | Script dừng giữa chừng, mất công chạy từ đầu | Ghi từng dòng kết quả vào file JSONL (`flush()` ngay sau mỗi câu) và hỗ trợ `--resume` bỏ qua các `id` đã chạy xong. |

---

## 6. Lệnh kiểm thử, Checklist nghiệm thu & Phần trình bày

### Lệnh kiểm thử nhanh
```powershell
python -m unittest src.tinh_so.test_sandbox src.tinh_so.test_tinh_so src.tinh_so.test_ket_noi -v
python -m unittest discover -s src -v
```

### Checklist bàn giao bắt buộc
- [ ] **8/8 test tấn công bảo mật** bị `sandbox_pandas.py` chặn sạch, timeout 3s hoạt động tin cậy trên Windows, `df` gốc bất biến.
- [ ] Mọi câu hỏi tự do (`ROE`, `ROA`, `Top-2`, lọc đa ngưỡng) đều tự động trả đầy đủ `so_lieu_da_dung`, `nguon` PDF, `do_phu`, `thieu_du_lieu` và 5 trường mới của `v2`.
- [ ] Self-Correction Loop tự sửa lỗi runtime tối đa 2 vòng và ghi chính xác `so_vong_sua`.
- [ ] `scripts/run_eval.py` chạy trọn gói 3 suite không lỗi, xuất đầy đủ CSV + JSONL với `seed = 42`.
- [ ] Cài mới sạch và chạy pass 100% unit test trên **máy tính thứ hai** theo `README.md`.

### Nhiệm vụ trình bày & Phản biện (Ngày 7)
- **Khung thời gian (0:00–1:45 — 1 phút 45 giây, mở màn):** Giới thiệu bài toán thực tế, kiến trúc **Neuro-Symbolic** kế thừa từ 4 bài báo (FinQA, ConvFinQA, DataBench, ViNumQA), cơ chế **AST Security Sandbox 3 lớp**, **Self-Correction 2 vòng** và **Provenance Auto-Tracker**.
- **Câu hỏi phản biện phụ trách chính:**
  - *Câu 4:* Thực thi mã Python do LLM sinh trên server có an toàn không? (Trình bày 3 lớp bảo vệ của `sandbox_pandas.py` + dẫn chứng 8/8 payload tấn công trong `test_sandbox.py`).
  - *Câu 1:* Vì sao chọn Neuro-Symbolic (Pandas execution) thay cho Direct CoT?
