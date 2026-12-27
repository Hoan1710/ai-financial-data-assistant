"""Bộ nạp dữ liệu và hàm tính thước đo đánh giá cho Ngày 2–5 (Mục 7.2).

Hỗ trợ 3 tập đánh giá (tương thích hoàn toàn với `scripts/run_eval.py` và `scripts/ve_bieu_do.py`):
1. VN-BCTC (`danh_gia/golden_test_100.json` & 24 câu kín)
2. DataBench Lite (SemEval-2025 Task 8 · 250 câu `dev` phân tầng đều 5 kiểu đáp án, `seed=42`)
3. ConvFinQA `dev` (EMNLP 2022 · 60 chuỗi hội thoại đa lượt nguyên vẹn ~200 lượt, `seed=42`)
"""

from __future__ import annotations

import ast
import csv
import json
import math
from pathlib import Path
import random
import re
import statistics
from typing import Any


SEED_MAC_DINH = 42
ABSTAIN_STATES = {"can_hoi_lai", "ngoai_pham_vi", "hoi_lai"}

KIEU_DAP_AN_DATABENCH: tuple[str, ...] = (
    "boolean",
    "number",
    "category",
    "list[category]",
    "list[number]",
)

NHOM_LUOT_HOI_THOAI: tuple[str, ...] = (
    "Turn 1",
    "Turn 2",
    "Turn 3",
    "Turn 4+",
)

_TRUE_WORDS = {"true", "yes", "y", "có", "co", "đúng", "dung"}
_FALSE_WORDS = {"false", "no", "n", "không", "khong", "sai"}
_RANK_KEYWORDS = (
    "top ",
    "rank",
    "order",
    "sorted",
    "highest to lowest",
    "lowest to highest",
    "ascending",
    "descending",
    "xếp hạng",
    "xep hang",
    "sắp xếp",
    "sap xep",
    "từ cao xuống thấp",
    "tu cao xuong thap",
    "từ thấp lên cao",
    "tu thap len cao",
)


def chuan_hoa_chuoi(val: Any) -> str:
    """Chuẩn hóa chuỗi cho Relaxed EA: chữ thường, bỏ dấu ngoặc kép thừa, gọn khoảng trắng."""
    if val is None:
        return ""
    s = str(val).strip()
    while len(s) >= 2 and ((s[0] == '"' and s[-1] == '"') or (s[0] == "'" and s[-1] == "'")):
        s = s[1:-1].strip()
    s = re.sub(r"\s+", " ", s)
    return s.lower()


def chuan_hoa_bool(val: Any, *, cho_phep_so_01: bool = True) -> bool | None:
    """Chuyển giá trị/chuỗi boolean (`True/False`, `yes/no`, `1/0`, `có/không`) về `bool`."""
    if isinstance(val, bool):
        return val
    if val is None:
        return None
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        if not cho_phep_so_01 or not math.isfinite(float(val)):
            return None
        if val == 1:
            return True
        if val == 0:
            return False
        return None
    s = chuan_hoa_chuoi(val)
    if s in _TRUE_WORDS:
        return True
    if s in _FALSE_WORDS:
        return False
    if cho_phep_so_01:
        if s in {"1", "1.0"}:
            return True
        if s in {"0", "0.0"}:
            return False
    return None


def chuan_hoa_so(val: Any) -> float | None:
    """Chuyển giá trị số/chuỗi số về float; trả None nếu không phải số."""
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val) if math.isfinite(float(val)) else None
    s = chuan_hoa_chuoi(val)
    if not s:
        return None
    # Loại bỏ ký hiệu tiền tệ phổ biến ở đầu/cuối và dấu trừ Unicode
    s = s.replace("−", "-").replace("–", "-").replace(" ", "")
    s = re.sub(r"^(?:usd|\$|vnd|đ|€|£)", "", s)
    s = re.sub(r"(?:usd|\$|vnd|đ|€|£)$", "", s)
    s = s.rstrip("%")
    # Chuyển định dạng kế toán trong ngoặc đơn `(123.45)` -> `-123.45`
    if len(s) >= 3 and s.startswith("(") and s.endswith(")"):
        s = "-" + s[1:-1]
    if not s:
        return None
    # Hỗ trợ định dạng Việt Nam (1.234,56) và chuẩn quốc tế (1,234.56)
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        # Phân biệt hàng nghìn US (1,234,567) vs thập phân VN (12,34)
        parts = s.split(",")
        if len(parts) > 2 and all(len(p) == 3 and p.isdigit() for p in parts[1:]):
            s = "".join(parts)
        elif len(parts) == 2 and len(parts[1]) == 3 and parts[1].isdigit() and parts[0].lstrip("-+").isdigit() and len(parts[0].lstrip("-+")) <= 3 and int(parts[0]) != 0:
            # 1,000 hoặc 12,500 trong tiếng Anh/DataBench
            s = "".join(parts)
        else:
            s = s.replace(",", ".")
    try:
        num = float(s)
        return num if math.isfinite(num) else None
    except ValueError:
        return None


def chuan_hoa_danh_sach(val: Any) -> list[Any] | None:
    """Chuyển list/tuple/set, chuỗi biểu diễn list, hoặc bảng 1 cột (`[{'gia_tri': x}, ...]`) về list."""
    if isinstance(val, (list, tuple, set)):
        ds = list(val)
        # Khi `sandbox_pandas` chuẩn hóa list/Series/DataFrame 1 cột thành `[{'gia_tri': v}, ...]`
        if ds and all(isinstance(x, dict) and len(x) == 1 for x in ds):
            return [next(iter(x.values())) for x in ds]
        return ds
    if not isinstance(val, str):
        return None
    s = val.strip()
    if not (s.startswith("[") and s.endswith("]")):
        return None
    for parser in (json.loads, ast.literal_eval):
        try:
            parsed = parser(s)
            if isinstance(parsed, (list, tuple, set)):
                ds = list(parsed)
                if ds and all(isinstance(x, dict) and len(x) == 1 for x in ds):
                    return [next(iter(x.values())) for x in ds]
                return ds
        except (ValueError, SyntaxError):
            continue
    return None


def _khop_so(so_dd: float, so_da: float, *, rel_tol: float, abs_tol: float) -> bool:
    if so_da == 0.0:
        return abs(so_dd) <= abs_tol
    return abs(so_dd - so_da) / max(abs(so_da), 1e-9) <= rel_tol


def _khop_danh_sach_khong_thu_tu(
    ds_dd: list[Any],
    ds_da: list[Any],
    *,
    rel_tol: float,
    abs_tol: float,
    kieu_phan_tu: str | None = None,
) -> bool:
    """So khớp hai danh sách không phân biệt thứ tự (bipartite matching cho số/chuỗi)."""
    n = len(ds_da)
    if len(ds_dd) != n:
        return False
    if n == 0:
        return True

    adj: list[list[int]] = []
    for a in ds_dd:
        matches = [
            j
            for j, b in enumerate(ds_da)
            if khop_gia_tri(
                a,
                b,
                rel_tol=rel_tol,
                abs_tol=abs_tol,
                bo_qua_thu_tu=True,
                kieu_dap_an=kieu_phan_tu,
            )
        ]
        if not matches:
            return False
        adj.append(matches)

    match_right = [-1] * n

    def _dfs(u: int, visited: set[int]) -> bool:
        for v in adj[u]:
            if v in visited:
                continue
            visited.add(v)
            if match_right[v] == -1 or _dfs(match_right[v], visited):
                match_right[v] = u
                return True
        return False

    return all(_dfs(u, set()) for u in range(n))


def khop_gia_tri(
    du_doan: Any,
    dap_an: Any,
    rel_tol: float = 0.01,
    abs_tol: float = 1e-4,
    *,
    bo_qua_thu_tu: bool = True,
    kieu_dap_an: str | None = None,
) -> bool:
    """So sánh kết quả thực thi chuẩn SemEval-2025 Relaxed EA (`rel_tol=0.01`).

    Hỗ trợ:
    - `boolean`: chuẩn hóa `True/False`, `yes/no`, `có/không`, `1/0`.
    - `number`: `|pred - gold| / max(|gold|, 1e-9) <= rel_tol` (hoặc `<= abs_tol` khi `gold == 0`).
    - `category`: chữ thường, cắt khoảng trắng và dấu ngoặc thừa.
    - `list[category]` / `list[number]`: không phân biệt thứ tự khi `bo_qua_thu_tu=True`
      (đặt `bo_qua_thu_tu=False` cho câu yêu cầu xếp hạng).
    """
    kieu = _chuan_hoa_ten_kieu(kieu_dap_an) if kieu_dap_an else None

    # 1. Xử lý danh sách (list[category] / list[number])
    ds_da = chuan_hoa_danh_sach(dap_an)
    ds_dd = chuan_hoa_danh_sach(du_doan)
    if kieu in {"list[category]", "list[number]"} or (ds_da is not None and ds_dd is not None):
        if ds_da is None or ds_dd is None or len(ds_dd) != len(ds_da):
            return False
        kieu_pt = "number" if kieu == "list[number]" else ("category" if kieu == "list[category]" else None)
        if bo_qua_thu_tu:
            return _khop_danh_sach_khong_thu_tu(
                ds_dd,
                ds_da,
                rel_tol=rel_tol,
                abs_tol=abs_tol,
                kieu_phan_tu=kieu_pt,
            )
        return all(
            khop_gia_tri(a, b, rel_tol=rel_tol, abs_tol=abs_tol, bo_qua_thu_tu=False, kieu_dap_an=kieu_pt)
            for a, b in zip(ds_dd, ds_da)
        )

    # 2. Xử lý boolean (`yes/no`, `true/false`, `1/0`)
    if kieu == "boolean" or isinstance(dap_an, bool) or isinstance(du_doan, bool):
        b_dd = chuan_hoa_bool(du_doan, cho_phep_so_01=True)
        b_da = chuan_hoa_bool(dap_an, cho_phep_so_01=True)
        if b_dd is not None and b_da is not None:
            return b_dd is b_da
        return False

    b_dd_word = chuan_hoa_bool(du_doan, cho_phep_so_01=False)
    b_da_word = chuan_hoa_bool(dap_an, cho_phep_so_01=False)
    if b_dd_word is not None and b_da_word is not None:
        return b_dd_word is b_da_word

    # 3. Xử lý số thực (number), kèm đối chiếu lệch 100x giữa thập phân (0.25) và phần trăm ("25%") ở ConvFinQA
    if kieu == "number" or kieu is None:
        so_dd = chuan_hoa_so(du_doan)
        so_da = chuan_hoa_so(dap_an)
        if so_dd is not None and so_da is not None:
            if _khop_so(so_dd, so_da, rel_tol=rel_tol, abs_tol=abs_tol):
                return True
            co_pct_da = isinstance(dap_an, str) and "%" in dap_an
            co_pct_dd = isinstance(du_doan, str) and "%" in du_doan
            if co_pct_da and not co_pct_dd and _khop_so(so_dd * 100.0, so_da, rel_tol=rel_tol, abs_tol=abs_tol):
                return True
            if co_pct_dd and not co_pct_da and _khop_so(so_dd / 100.0, so_da, rel_tol=rel_tol, abs_tol=abs_tol):
                return True
            return False
        if kieu == "number":
            return False

    # 4. Xử lý chuỗi phân loại (category)
    return chuan_hoa_chuoi(du_doan) == chuan_hoa_chuoi(dap_an)


def cau_hoi_yeu_cau_thu_tu(cau_hoi: str) -> bool:
    """Phát hiện câu hỏi có yêu cầu xếp hạng/thứ tự cụ thể hay không."""
    q = chuan_hoa_chuoi(cau_hoi)
    return any(kw in q for kw in _RANK_KEYWORDS)


def cham_relaxed_ea_databench(
    du_doan: Any,
    dap_an: Any,
    *,
    kieu_dap_an: str | None = None,
    cau_hoi: str = "",
    yeu_cau_thu_tu: bool | None = None,
    rel_tol: float = 0.01,
    abs_tol: float = 1e-4,
) -> bool:
    """Chấm Relaxed EA chuẩn SemEval-2025 cho một mẫu DataBench Lite."""
    co_thu_tu = cau_hoi_yeu_cau_thu_tu(cau_hoi) if yeu_cau_thu_tu is None else bool(yeu_cau_thu_tu)
    return khop_gia_tri(
        du_doan,
        dap_an,
        rel_tol=rel_tol,
        abs_tol=abs_tol,
        bo_qua_thu_tu=not co_thu_tu,
        kieu_dap_an=kieu_dap_an,
    )


def tinh_execution_accuracy(
    ket_qua_ds: list[dict[str, Any]],
    *,
    rel_tol: float = 0.01,
    abs_tol: float = 1e-4,
) -> float:
    """Tính Execution Accuracy (EA) trên toàn bộ mẫu số (lỗi/timeout tính 0)."""
    if not ket_qua_ds:
        return 0.0
    dung = 0
    for item in ket_qua_ds:
        if item.get("loi"):
            continue
        if "ea_ok" in item and "du_doan" not in item:
            if item["ea_ok"]:
                dung += 1
            continue
        kieu = item.get("kieu_dap_an") or item.get("answer_type") or item.get("type")
        cau_hoi = str(item.get("cau_hoi") or item.get("question") or "")
        if cham_relaxed_ea_databench(
            item.get("du_doan"),
            item.get("dap_an"),
            kieu_dap_an=kieu,
            cau_hoi=cau_hoi,
            rel_tol=rel_tol,
            abs_tol=abs_tol,
        ):
            dung += 1
    return round(dung / len(ket_qua_ds) * 100.0, 2)


def tinh_program_accuracy(ket_qua_ds: list[dict[str, Any]]) -> float:
    """Tính Program Accuracy (PA): kiểm tra đúng hàm/công thức hoặc đúng chỉ tiêu & phép."""
    if not ket_qua_ds:
        return 0.0
    dung = 0
    for item in ket_qua_ds:
        if item.get("loi"):
            continue
        if "program_dung" in item or "pa_ok" in item:
            if item.get("program_dung", item.get("pa_ok")):
                dung += 1
            continue
        code = str(item.get("pandas_code") or "")
        tokens = item.get("tu_khoa_chuong_trinh") or []
        if code and all(str(t) in code for t in tokens):
            dung += 1
    return round(dung / len(ket_qua_ds) * 100.0, 2)


def tinh_abstention_f1(ket_qua_ds: list[dict[str, Any]]) -> dict[str, float]:
    """Tính Precision, Recall và F1 cho khả năng từ chối/hỏi lại (Abstention)."""
    tp = fp = fn = 0
    for item in ket_qua_ds:
        pred_abstain = str(item.get("trang_thai_du_doan") or "") in ABSTAIN_STATES or bool(item.get("abstention_pred"))
        gold_abstain = str(item.get("trang_thai_mong_doi") or "") in ABSTAIN_STATES or bool(item.get("abstention_gold"))
        if pred_abstain and gold_abstain:
            tp += 1
        elif pred_abstain and not gold_abstain:
            fp += 1
        elif not pred_abstain and gold_abstain:
            fn += 1

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    return {
        "precision": round(precision * 100.0, 2),
        "recall": round(recall * 100.0, 2),
        "f1": round(f1 * 100.0, 2),
    }


def tinh_hallucination_rate(ket_qua_ds: list[dict[str, Any]]) -> float:
    """Tính tỷ lệ ảo giác (% câu trả lời sai số liệu hoặc bịa số không có trong nguồn)."""
    if not ket_qua_ds:
        return 0.0
    ao_giac = sum(1 for item in ket_qua_ds if bool(item.get("ao_giac", item.get("hallucinated"))))
    return round(ao_giac / len(ket_qua_ds) * 100.0, 2)


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    if len(s) == 1:
        return round(s[0], 2)
    k = (len(s) - 1) * (pct / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return round(s[int(k)], 2)
    return round(s[f] * (c - k) + s[c] * (k - f), 2)


def tinh_phan_vi_do_tre(ket_qua_ds: list[dict[str, Any]]) -> dict[str, float]:
    """Tính p50 và p95 độ trễ (ms)."""
    latencies = [
        float(item["thoi_gian_ms"] if item.get("thoi_gian_ms") is not None else item["latency_ms"])
        for item in ket_qua_ds
        if item.get("thoi_gian_ms") is not None or item.get("latency_ms") is not None
    ]
    return {
        "p50_latency_ms": _percentile(latencies, 50.0),
        "p95_latency_ms": _percentile(latencies, 95.0),
    }


def tong_hop_chi_so(ket_qua_ds: list[dict[str, Any]]) -> dict[str, Any]:
    """Tổng hợp toàn bộ thước đo chuẩn cho bảng Ablation."""
    latencies = [
        float(item["thoi_gian_ms"] if item.get("thoi_gian_ms") is not None else item["latency_ms"])
        for item in ket_qua_ds
        if item.get("thoi_gian_ms") is not None or item.get("latency_ms") is not None
    ]
    abstain = tinh_abstention_f1(ket_qua_ds)
    p_lat = tinh_phan_vi_do_tre(ket_qua_ds)
    return {
        "tong_mau": len(ket_qua_ds),
        "execution_accuracy_pct": tinh_execution_accuracy(ket_qua_ds),
        "program_accuracy_pct": tinh_program_accuracy(ket_qua_ds),
        "hallucination_rate_pct": tinh_hallucination_rate(ket_qua_ds),
        "abstention_f1_pct": abstain["f1"],
        "latency_mean_ms": round(statistics.mean(latencies), 2) if latencies else 0.0,
        "latency_median_ms": round(statistics.median(latencies), 2) if latencies else 0.0,
        "p50_latency_ms": p_lat["p50_latency_ms"],
        "p95_latency_ms": p_lat["p95_latency_ms"],
    }


def nhom_luot(turn: int) -> str:
    """Ánh xạ chỉ số lượt hỏi (`1, 2, 3, 4+`) sang nhãn chuẩn báo cáo."""
    t = int(turn)
    if t <= 1:
        return "Turn 1"
    if t == 2:
        return "Turn 2"
    if t == 3:
        return "Turn 3"
    return "Turn 4+"


def thong_ke_ea_theo_luot(
    ket_qua_ds: list[dict[str, Any]],
    *,
    rel_tol: float = 0.01,
    abs_tol: float = 1e-4,
) -> dict[str, Any]:
    """Thống kê EA (%) tách riêng theo từng lượt hội thoại (`Turn 1`, `Turn 2`, `Turn 3`, `Turn 4+`).

    Tương thích cả bản ghi dự đoán của `scripts/run_eval.py` (`ea_ok`, `turn`)
    lẫn bản ghi dạng `external_eval` (`du_doan`, `dap_an`, `turn`).
    """
    buckets: dict[str, list[dict[str, Any]]] = {k: [] for k in NHOM_LUOT_HOI_THOAI}
    for item in ket_qua_ds:
        bucket = nhom_luot(int(item.get("turn") or 1))
        buckets[bucket].append(item)

    def _dem_dung(ds: list[dict[str, Any]]) -> int:
        dung = 0
        for rec in ds:
            if rec.get("loi"):
                continue
            if "ea_ok" in rec and "du_doan" not in rec:
                if rec["ea_ok"]:
                    dung += 1
            else:
                kieu = rec.get("kieu_dap_an") or rec.get("answer_type") or rec.get("type")
                cau_hoi = str(rec.get("cau_hoi") or rec.get("question") or "")
                if cham_relaxed_ea_databench(
                    rec.get("du_doan"),
                    rec.get("dap_an"),
                    kieu_dap_an=kieu,
                    cau_hoi=cau_hoi,
                    rel_tol=rel_tol,
                    abs_tol=abs_tol,
                ):
                    dung += 1
        return dung

    theo_luot: dict[str, dict[str, Any]] = {}
    tong_luot = 0
    tong_dung = 0
    for nhan in NHOM_LUOT_HOI_THOAI:
        ds = buckets[nhan]
        so_luot = len(ds)
        so_dung = _dem_dung(ds)
        tong_luot += so_luot
        tong_dung += so_dung
        theo_luot[nhan] = {
            "so_luot": so_luot,
            "so_dung": so_dung,
            "ea_pct": round(so_dung / so_luot * 100.0, 2) if so_luot > 0 else 0.0,
        }

    return {
        "theo_luot": theo_luot,
        "tong": {
            "so_luot": tong_luot,
            "so_dung": tong_dung,
            "ea_pct": round(tong_dung / tong_luot * 100.0, 2) if tong_luot > 0 else 0.0,
        },
    }


def so_sanh_rewriter_theo_luot(
    ket_qua_co_rewriter: list[dict[str, Any]],
    ket_qua_khong_rewriter: list[dict[str, Any]],
    *,
    rel_tol: float = 0.01,
    abs_tol: float = 1e-4,
) -> list[dict[str, Any]]:
    """So sánh EA theo từng lượt (`Turn 1`..`Turn 4+` & Tổng) giữa Có vs Không Có Query Rewriter."""
    co = thong_ke_ea_theo_luot(ket_qua_co_rewriter, rel_tol=rel_tol, abs_tol=abs_tol)
    khong = thong_ke_ea_theo_luot(ket_qua_khong_rewriter, rel_tol=rel_tol, abs_tol=abs_tol)

    bang: list[dict[str, Any]] = []
    for nhan in NHOM_LUOT_HOI_THOAI:
        c = co["theo_luot"][nhan]
        k = khong["theo_luot"][nhan]
        bang.append({
            "luot": nhan,
            "so_luot_co_rewriter": c["so_luot"],
            "ea_co_rewriter_pct": c["ea_pct"],
            "so_luot_khong_rewriter": k["so_luot"],
            "ea_khong_rewriter_pct": k["ea_pct"],
            "chenh_lech_diem_pct": round(c["ea_pct"] - k["ea_pct"], 2),
        })

    c_tong = co["tong"]
    k_tong = khong["tong"]
    bang.append({
        "luot": "Tong",
        "so_luot_co_rewriter": c_tong["so_luot"],
        "ea_co_rewriter_pct": c_tong["ea_pct"],
        "so_luot_khong_rewriter": k_tong["so_luot"],
        "ea_khong_rewriter_pct": k_tong["ea_pct"],
        "chenh_lech_diem_pct": round(c_tong["ea_pct"] - k_tong["ea_pct"], 2),
    })
    return bang


def nap_vn_bctc(duong_dan: str | Path) -> list[dict[str, Any]]:
    """Nạp bộ câu hỏi VN-BCTC từ tệp JSON (ví dụ `golden_test_100.json`)."""
    p = Path(duong_dan)
    data = json.loads(p.read_text(encoding="utf-8-sig"))
    if isinstance(data, dict) and isinstance(data.get("items"), list):
        return data["items"]
    if not isinstance(data, list):
        raise ValueError(f"Tệp {p} phải chứa danh sách câu hỏi JSON.")
    return data


def _chuan_hoa_ten_kieu(raw_type: Any) -> str | None:
    if raw_type is None:
        return None
    s = str(raw_type).strip().lower().replace(" ", "")
    alias = {
        "bool": "boolean",
        "boolean": "boolean",
        "num": "number",
        "number": "number",
        "int": "number",
        "float": "number",
        "cat": "category",
        "category": "category",
        "str": "category",
        "string": "category",
        "text": "category",
        "list[cat]": "list[category]",
        "list[category]": "list[category]",
        "list[str]": "list[category]",
        "list[num]": "list[number]",
        "list[number]": "list[number]",
        "list[float]": "list[number]",
        "list[int]": "list[number]",
    }
    return alias.get(s)


def phan_loai_kieu_dap_an_databench(record: dict[str, Any]) -> str:
    """Xác định 1 trong 5 kiểu đáp án chuẩn DataBench (`boolean`, `number`, `category`, `list[category]`, `list[number]`)."""
    for key in ("answer_type", "type"):
        norm = _chuan_hoa_ten_kieu(record.get(key))
        if norm in KIEU_DAP_AN_DATABENCH:
            return norm

    ans = record.get("sample_answer") if record.get("sample_answer") is not None else record.get("answer")
    if isinstance(ans, bool):
        return "boolean"
    ds = chuan_hoa_danh_sach(ans)
    if ds is not None:
        if ds and all(chuan_hoa_so(x) is not None and not isinstance(x, bool) for x in ds):
            return "list[number]"
        return "list[category]"
    if chuan_hoa_bool(ans, cho_phep_so_01=False) is not None:
        return "boolean"
    if chuan_hoa_so(ans) is not None:
        return "number"
    return "category"


def lay_mau_phan_tang_databench(
    records: list[dict[str, Any]],
    *,
    gioi_han: int = 250,
    seed: int = SEED_MAC_DINH,
) -> list[dict[str, Any]]:
    """Lấy mẫu phân tầng đều đủ 5 kiểu đáp án DataBench với `seed` cố định."""
    if gioi_han <= 0 or not records:
        return []

    buckets: dict[str, list[dict[str, Any]]] = {k: [] for k in KIEU_DAP_AN_DATABENCH}
    for row in records:
        item = dict(row)
        kieu = phan_loai_kieu_dap_an_databench(item)
        item["answer_type"] = kieu
        if not item.get("type"):
            item["type"] = kieu
        buckets[kieu].append(item)

    rng = random.Random(seed)
    for kieu in KIEU_DAP_AN_DATABENCH:
        rng.shuffle(buckets[kieu])

    if len(records) <= gioi_han:
        ket_qua_all = [it for kieu in KIEU_DAP_AN_DATABENCH for it in buckets[kieu]]
        rng.shuffle(ket_qua_all)
        return ket_qua_all

    # Bước 1: chia đều quota cho từng kiểu (ví dụ 250 // 5 = 50 câu/kiểu)
    quota = gioi_han // len(KIEU_DAP_AN_DATABENCH)
    da_chon: list[dict[str, Any]] = []
    con_du: dict[str, list[dict[str, Any]]] = {}

    for kieu in KIEU_DAP_AN_DATABENCH:
        ds = buckets[kieu]
        lay = min(quota, len(ds))
        da_chon.extend(ds[:lay])
        con_du[kieu] = ds[lay:]

    # Bước 2: bổ sung phần dư xoay vòng (round-robin) nếu có nhóm thiếu mẫu hoặc gioi_han % 5 != 0
    while len(da_chon) < gioi_han:
        them_duoc = False
        for kieu in KIEU_DAP_AN_DATABENCH:
            if len(da_chon) >= gioi_han:
                break
            if con_du[kieu]:
                da_chon.append(con_du[kieu].pop(0))
                them_duoc = True
        if not them_duoc:
            break

    return da_chon


def _tai_bang_databench_lite(dataset_name: str, cache: dict[str, Any]) -> Any:
    """Tải bảng 20 dòng `sample.parquet` của DataBench Lite từ HuggingFace Hub (có cache theo dataset)."""
    if dataset_name in cache:
        return cache[dataset_name]
    try:
        from huggingface_hub import hf_hub_download  # type: ignore
        import pandas as pd

        local_path = hf_hub_download(
            repo_id="cardiffnlp/databench",
            filename=f"data/{dataset_name}/sample.parquet",
            repo_type="dataset",
        )
        df = pd.read_parquet(local_path)
        cache[dataset_name] = df
        return df
    except Exception:  # noqa: BLE001 — dự phòng an toàn khi chạy offline hoặc mock test
        cache[dataset_name] = None
        return None


def nap_databench_lite(
    duong_dan: str | Path | None = None,
    *,
    gioi_han: int = 250,
    seed: int = SEED_MAC_DINH,
    config_name: str = "semeval",
    split: str = "dev",
    dung_sample_answer: bool = True,
    tai_bang_lite: bool = True,
    manifest_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Nạp DataBench Lite (250 câu `dev` phân tầng đều 5 kiểu đáp án) từ tệp cục bộ hoặc HuggingFace.

    Lưu ý kỹ thuật HuggingFace `cardiffnlp/databench`:
    - Cấu hình SemEval-2025 Task 8 có split `dev` chính thức là `name="semeval", split="dev"`
      (cấu hình `name="qa"` chỉ có `split="train"` — tuyệt đối không lấy `train` để chống rò rỉ).
    - Bản **DataBench Lite** đánh giá trên cột `sample_answer` và tự nạp bảng 20 dòng
      `data/{dataset}/sample.parquet` vào khóa `table` để `scripts/run_eval.py` chạy trực tiếp.
    """
    records: list[dict[str, Any]] = []
    if duong_dan is not None:
        p = Path(duong_dan)
        if p.suffix.lower() == ".jsonl":
            records = [
                json.loads(line)
                for line in p.read_text(encoding="utf-8-sig").splitlines()
                if line.strip()
            ]
        else:
            raw = json.loads(p.read_text(encoding="utf-8-sig"))
            records = raw["items"] if isinstance(raw, dict) and isinstance(raw.get("items"), list) else raw
    else:
        try:
            from datasets import load_dataset  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "Chưa có tệp cục bộ và chưa cài thư viện `datasets` để tải DataBench Lite."
            ) from exc

        if split.strip().lower() == "train":
            raise ValueError("Tuyệt đối không dùng split='train' của DataBench để đánh giá (chống rò rỉ dữ liệu).")

        ung_vien = [(config_name, split)]
        if (config_name, split) != ("semeval", "dev"):
            ung_vien.append(("semeval", "dev"))
        if (config_name, split) != ("qa", "dev"):
            ung_vien.append(("qa", "dev"))

        ds = None
        loi_cuoi: Exception | None = None
        for cfg, sp in ung_vien:
            try:
                ds = load_dataset("cardiffnlp/databench", name=cfg, split=sp)
                break
            except Exception as exc:  # noqa: BLE001
                loi_cuoi = exc
        if ds is None:
            raise RuntimeError(
                f"Không tải được `cardiffnlp/databench` (đã thử {ung_vien}): {loi_cuoi}"
            ) from loi_cuoi
        records = [dict(row) for row in ds]

    chuan_hoa: list[dict[str, Any]] = []
    for idx, row in enumerate(records):
        item = dict(row)
        if "id" not in item or not item["id"]:
            ds_name = item.get("dataset") or "databench"
            item["id"] = f"{ds_name}_{idx:04d}"
        if dung_sample_answer and item.get("sample_answer") is not None:
            item.setdefault("full_answer", item.get("answer"))
            item["answer"] = item["sample_answer"]
        item["answer_type"] = phan_loai_kieu_dap_an_databench(item)
        item.setdefault("type", item["answer_type"])
        chuan_hoa.append(item)

    sampled = lay_mau_phan_tang_databench(chuan_hoa, gioi_han=gioi_han, seed=seed)

    # Tự gắn bảng 20 dòng `sample.parquet` khi tải trực tiếp từ HuggingFace và bản ghi chưa có `table`
    if duong_dan is None and tai_bang_lite:
        table_cache: dict[str, Any] = {}
        for item in sampled:
            if item.get("table") is None and item.get("dataset"):
                tbl = _tai_bang_databench_lite(str(item["dataset"]), table_cache)
                if tbl is not None:
                    item["table"] = tbl

    if manifest_path is not None:
        mp = Path(manifest_path)
        mp.parent.mkdir(parents=True, exist_ok=True)
        phan_bo = {k: sum(1 for r in sampled if r.get("answer_type") == k) for k in KIEU_DAP_AN_DATABENCH}
        manifest = {
            "suite": "databench_lite",
            "seed": seed,
            "tong_mau": len(sampled),
            "phan_bo_kieu": phan_bo,
            "ids": [r["id"] for r in sampled],
        }
        mp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    return sampled


def _trich_qa_convfinqa(doc: dict[str, Any]) -> list[dict[str, Any]]:
    """Trích chuỗi cặp (question, answer) nguyên vẹn theo thứ tự lượt từ 1 tài liệu ConvFinQA."""
    qa_raw = doc.get("qa")
    if isinstance(qa_raw, list) and qa_raw:
        return [
            {
                "question": str(q.get("question") or "").strip(),
                "answer": q.get("answer", q.get("exe_ans")),
            }
            for q in qa_raw
            if isinstance(q, dict) and str(q.get("question") or "").strip()
        ]

    ann = doc.get("annotation")
    if isinstance(ann, dict):
        # Chuẩn chính thức ConvFinQA dev.json (`dialogue_break` + `exe_ans_list`)
        qs = ann.get("dialogue_break") or ann.get("cur_dial") or []
        ans = ann.get("exe_ans_list") or ann.get("cur_ans") or []
        if qs:
            # Nếu thiếu danh sách đáp án tương ứng độ dài, lấy phần khớp zip
            out = []
            for idx, q in enumerate(qs):
                q_str = str(q or "").strip()
                if not q_str:
                    continue
                a_val = ans[idx] if idx < len(ans) else None
                out.append({"question": q_str, "answer": a_val})
            if out:
                return out

    # Dự phòng định dạng qa_0, qa_1 (nhiều hội thoại trong 1 doc)
    qa_multi = []
    for key in sorted(k for k in doc if re.fullmatch(r"qa_\d+", k)):
        qobj = doc.get(key)
        if isinstance(qobj, dict) and qobj.get("question"):
            qa_multi.append({
                "question": str(qobj["question"]).strip(),
                "answer": qobj.get("exe_ans", qobj.get("answer")),
            })
    if qa_multi:
        return qa_multi

    if isinstance(qa_raw, dict) and qa_raw.get("question"):
        return [{
            "question": str(qa_raw["question"]).strip(),
            "answer": qa_raw.get("exe_ans", qa_raw.get("answer")),
        }]
    return []


def _ghep_ngu_canh_convfinqa(doc: dict[str, Any]) -> str:
    """Ghép văn bản thuyết minh (`context` hoặc `pre_text` + `post_text`) để truyền vào `sinh_pandas_bang_ngoai`."""
    ctx_san = doc.get("context") or doc.get("ngu_canh")
    if isinstance(ctx_san, str) and ctx_san.strip():
        return ctx_san.strip()
    phan: list[str] = []
    for key in ("pre_text", "post_text"):
        raw_list = doc.get(key)
        if isinstance(raw_list, list):
            for s in raw_list:
                txt = str(s or "").strip()
                if txt and txt != ".":
                    phan.append(txt)
        elif isinstance(raw_list, str) and raw_list.strip():
            phan.append(raw_list.strip())
    return "\n".join(phan)


def nap_convfinqa_dev(
    duong_dan: str | Path,
    *,
    so_hoi_thoai: int = 60,
    gioi_han_luot: int | None = 200,
    min_luot: int = 2,
    seed: int = SEED_MAC_DINH,
    giu_lich_su: bool = True,
    manifest_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Nạp ConvFinQA `dev.json` theo **chuỗi hội thoại nguyên vẹn** (mặc định 60 hội thoại / ~200 lượt).

    - Tuyệt đối không lấy mẫu lượt rời rạc làm đứt mạch hội thoại: mỗi hội thoại được chọn
      đều giữ nguyên liền mạch từ `Turn 1` đến lượt cuối cùng.
    - Tự ghép khóa `context` từ `pre_text` + `post_text` để tương thích trực tiếp với
      `sinh_pandas_bang_ngoai()` trên nhánh `duc_anh`.
    - Đặt `giu_lich_su=False` khi chạy Ablation *Không Có Query Rewriter / History*.
    """
    p = Path(duong_dan)
    if p.suffix.lower() == ".zip":
        import zipfile

        with zipfile.ZipFile(p, "r") as zf:
            names = zf.namelist()
            target = next(
                (n for n in ("data/dev.json", "dev.json") if n in names),
                next((n for n in names if n.lower().endswith("dev.json")), None),
            )
            if not target:
                raise FileNotFoundError(f"Không tìm thấy `dev.json` bên trong tệp zip: {p}")
            raw = json.loads(zf.read(target).decode("utf-8-sig"))
    else:
        raw = json.loads(p.read_text(encoding="utf-8-sig"))
    if isinstance(raw, dict) and isinstance(raw.get("data"), list):
        raw = raw["data"]
    if not isinstance(raw, list):
        raise ValueError(f"Tệp ConvFinQA {p} phải là danh sách hội thoại JSON.")

    hoi_thoai_hop_le: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []
    tat_ca_hoi_thoai: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []

    for idx, doc in enumerate(raw):
        if not isinstance(doc, dict):
            continue
        qa_list = _trich_qa_convfinqa(doc)
        if not qa_list:
            continue
        doc_copy = dict(doc)
        if not doc_copy.get("id"):
            doc_copy["id"] = f"cfq_{idx:04d}"
        tat_ca_hoi_thoai.append((doc_copy, qa_list))
        if len(qa_list) >= min_luot:
            hoi_thoai_hop_le.append((doc_copy, qa_list))

    nguon_chon = hoi_thoai_hop_le if hoi_thoai_hop_le else tat_ca_hoi_thoai
    rng = random.Random(seed)
    chi_so = list(range(len(nguon_chon)))
    rng.shuffle(chi_so)

    hoi_thoai_da_chon: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []
    tong_luot = 0

    for i in chi_so:
        if so_hoi_thoai > 0 and len(hoi_thoai_da_chon) >= so_hoi_thoai:
            break
        doc, qa_list = nguon_chon[i]
        so_luot_doc = len(qa_list)
        if gioi_han_luot is not None and gioi_han_luot > 0:
            if hoi_thoai_da_chon and (tong_luot + so_luot_doc > gioi_han_luot):
                # Thử tìm hội thoại nguyên vẹn tiếp theo vừa khít giới hạn mà không cắt ngang chuỗi
                continue
        hoi_thoai_da_chon.append((doc, qa_list))
        tong_luot += so_luot_doc
        if gioi_han_luot is not None and gioi_han_luot > 0 and tong_luot >= gioi_han_luot:
            break

    turns: list[dict[str, Any]] = []
    for doc, qa_list in hoi_thoai_da_chon:
        doc_id = str(doc.get("id") or "")
        total_turns = len(qa_list)
        context_text = _ghep_ngu_canh_convfinqa(doc)
        lich_su: list[dict[str, Any]] = []
        for idx, qa in enumerate(qa_list, start=1):
            q_text = str(qa.get("question") or "")
            a_val = qa.get("answer")
            turns.append({
                "id": f"{doc_id}_t{idx}",
                "doc_id": doc_id,
                "turn": idx,
                "turn_bucket": nhom_luot(idx),
                "total_turns": total_turns,
                "question": q_text,
                "answer": a_val,
                "history": list(lich_su) if giu_lich_su else [],
                "context": context_text,
                "table": doc.get("table") or doc.get("table_ori"),
                "pre_text": doc.get("pre_text") or [],
                "post_text": doc.get("post_text") or [],
            })
            lich_su.append({
                "turn": idx,
                "question": q_text,
                "answer": str(a_val) if a_val is not None else "",
                "cau_hoi_viet_lai": q_text,
            })

    if manifest_path is not None:
        mp = Path(manifest_path)
        mp.parent.mkdir(parents=True, exist_ok=True)
        phan_bo_luot = {k: sum(1 for t in turns if t["turn_bucket"] == k) for k in NHOM_LUOT_HOI_THOAI}
        manifest = {
            "suite": "convfinqa_dev",
            "seed": seed,
            "so_hoi_thoai": len(hoi_thoai_da_chon),
            "tong_luot": len(turns),
            "phan_bo_luot": phan_bo_luot,
            "doc_ids": [str(doc.get("id") or "") for doc, _ in hoi_thoai_da_chon],
        }
        mp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    return turns


def xuat_bao_cao_csv(cac_dong: list[dict[str, Any]], duong_dan_csv: str | Path) -> Path:
    """Xuất bảng kết quả đánh giá ra CSV UTF-8-SIG."""
    p = Path(duong_dan_csv)
    p.parent.mkdir(parents=True, exist_ok=True)
    if not cac_dong:
        p.write_text("", encoding="utf-8-sig")
        return p
    fieldnames = list(cac_dong[0].keys())
    with p.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(cac_dong)
    return p
