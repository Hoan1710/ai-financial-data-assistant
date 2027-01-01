"""Data Distillation, Execution-Verified Rejection Sampling & Semantic Deduplication Pipeline.

Sở hữu độc quyền: Trịnh Minh Đức (24022298) — nhánh `duc/docai-qlora`.
Tham chiếu: `docs/trinh-minh-duc.md` & `docs/ke_hoach_cong_viec_7_ngay_chi_tiet.md` (Mục 4.2).

Quy trình 5 bước chuẩn SemEval-2025 Task 8 (DataBench) & VLSP 2025 (ViNumQA):
1. Nạp nguồn Public (~350–450 mẫu) CHỈ từ split `train` của ConvFinQA & DataBench (cấm đụng `dev`/`test`).
2. Sinh phân tầng nguồn Tiếng Việt BCTC v2 (~900–1.050 mẫu) đủ 7 nhóm:
   15% tra cứu | 15% so sánh & xếp hạng/Top-k | 20% công thức v2 (ROE, ROA, Nợ/VCSH, tồn kho/TTS, biên, CFO/LNST, YoY)
   15% lọc đa điều kiện & ngưỡng động | 15% hội thoại 2–4 lượt | 10% không dấu/viết tắt/code-switching | 12% Abstention.
   (Tùy chọn bật `--use-teacher-llm` dùng Gemini 2.5 Flash paraphrase câu hỏi để tăng đa dạng diễn đạt).
3. Bộ lọc 1 — Execution-Verified Rejection Sampling: chạy trực tiếp `pandas_code` trong `src/tinh_so/sandbox_pandas.py` của Hoan
   trên `data/v2/so_lieu.csv`; loại mọi mẫu lỗi cú pháp, vi phạm AST, runtime, `NaN`/`Inf` hoặc rỗng bất thường.
4. Bộ lọc 2 — Semantic Deduplication (`intfloat/multilingual-e5-small`, loại cặp có `cosine_sim > 0.92`) & loại câu trùng `cau_thu.csv`.
5. Chia `train_sft.jsonl` (90%) / `val_sft.jsonl` (10%) theo `conversation_id` (`seed=42`) và xuất 50 mẫu ngẫu nhiên phân tầng
   ra `data/sft_sample_50.jsonl` giao Hưng thực hiện Human Audit (Ngày 3).

Cách chạy từ thư mục gốc (sau khi Hưng chốt `data/v2/so_lieu.csv` & Hoan giao `sandbox_pandas.py` cuối Ngày 2):
    python -m src.training.tao_du_lieu_sft --so-lieu data/v2/so_lieu.csv --out-dir outputs --audit-out data/sft_sample_50.jsonl --seed 42
"""

from __future__ import annotations

import argparse
import ast
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
import importlib
import json
import math
import os
from pathlib import Path
import random
import re
from typing import Any
import unicodedata
import urllib.error
import urllib.request
import zipfile

import numpy as np
import pandas as pd

from .kiem_tra_ro_ri import encode_texts, extract_question_from_record
from .prompts import (
    VALID_METRICS_V2,
    VALID_TICKERS,
    VALID_YEARS,
    build_chatml_sample,
    build_user_prompt,
    validate_nlp_v2_payload,
)

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None


ROOT_DIR = Path(__file__).resolve().parents[2]
DEFAULT_SO_LIEU_V2 = ROOT_DIR / "data" / "v2" / "so_lieu.csv"
DEFAULT_OUT_DIR = ROOT_DIR / "outputs"
DEFAULT_AUDIT_OUT = ROOT_DIR / "data" / "sft_sample_50.jsonl"
DEFAULT_CAU_THU = ROOT_DIR / "src" / "hieu_cau" / "cau_thu.csv"

DEFAULT_DEDUP_THRESHOLD = 0.92
DEFAULT_SEED = 42

# ==============================================================================
# 1. Execution-Verified Rejection Sampling (ưu tiên sandbox_pandas.py của Hoan)
# ==============================================================================

_FORBIDDEN_NAMES = {
    "exec", "eval", "compile", "open", "__import__", "getattr", "setattr",
    "delattr", "hasattr", "globals", "locals", "vars", "dir", "input",
    "breakpoint", "os", "sys", "subprocess", "pathlib", "shutil", "pickle",
    "socket", "urllib", "requests", "importlib",
}
_FORBIDDEN_ATTRS = {"to_csv", "read_csv", "to_excel", "read_excel", "to_pickle", "read_pickle", "eval", "query"}
_SAFE_BUILTINS = {
    "abs": abs, "min": min, "max": max, "sum": sum, "len": len, "round": round,
    "sorted": sorted, "list": list, "dict": dict, "set": set, "tuple": tuple,
    "int": int, "float": float, "str": str, "bool": bool, "range": range,
    "enumerate": enumerate, "zip": zip, "any": any, "all": all,
    "isinstance": isinstance, "None": None, "True": True, "False": False,
}


def _check_ast_strict(code: str) -> None:
    tree = ast.parse(code)
    solve_funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "solve"]
    if len(solve_funcs) != 1 or len(tree.body) != 1:
        raise ValueError("Code phải chứa duy nhất 1 hàm top-level `def solve(df):`.")
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom, ast.Global, ast.Nonlocal, ast.Delete, ast.With, ast.AsyncWith, ast.While, ast.ClassDef)):
            raise ValueError(f"Cấm cấu trúc AST: {type(node).__name__}")
        if isinstance(node, ast.Attribute):
            if node.attr.startswith("_") or node.attr in _FORBIDDEN_ATTRS:
                raise ValueError(f"Cấm thuộc tính: {node.attr}")
        if isinstance(node, ast.Name) and node.id in _FORBIDDEN_NAMES:
            raise ValueError(f"Cấm định danh: {node.id}")


def _sanitize_output(obj: Any) -> list[dict[str, Any]]:
    if isinstance(obj, pd.DataFrame):
        rows = obj.to_dict(orient="records")
    elif isinstance(obj, pd.Series):
        rows = [obj.to_dict()]
    elif isinstance(obj, dict):
        rows = [obj]
    elif isinstance(obj, list):
        rows = obj
    else:
        rows = [{"ket_qua": obj}]

    def _clean(val: Any) -> Any:
        if isinstance(val, dict):
            return {str(k): _clean(v) for k, v in val.items()}
        if isinstance(val, (list, tuple)):
            return [_clean(v) for v in val]
        if hasattr(val, "item") and callable(val.item):
            val = val.item()
        if isinstance(val, float) and (math.isnan(val) or math.isinf(val)):
            return None
        if val is pd.NA:
            return None
        return val

    cleaned = _clean(rows)
    json.dumps(cleaned, ensure_ascii=False, allow_nan=False)
    return cleaned


def _load_hoan_sandbox():
    """Tự động nạp `src.tinh_so.sandbox_pandas` khi Hoan đã hoàn thiện (cuối Ngày 2)."""
    try:
        mod = importlib.import_module("src.tinh_so.sandbox_pandas")
        for fn_name in ("thuc_thi_sandbox", "chay_pandas_an_toan", "run_pandas_sandbox", "execute_sandbox"):
            fn = getattr(mod, fn_name, None)
            if callable(fn):
                return fn
    except Exception:
        return None
    return None


def verify_code_in_sandbox(
    code: str,
    df: pd.DataFrame,
    *,
    allow_empty: bool = False,
    hoan_sandbox_fn=None,
) -> tuple[bool, str, list[dict[str, Any]]]:
    """Kiểm chứng 1 đoạn `def solve(df):` bằng AST + thực thi trên `df.copy(deep=True)`."""
    try:
        _check_ast_strict(code)
    except Exception as exc:
        return False, f"ASTError: {exc}", []

    try:
        if hoan_sandbox_fn is not None:
            raw_res = hoan_sandbox_fn(code, df.copy(deep=True))
            rows = _sanitize_output(raw_res["bang"] if isinstance(raw_res, dict) and "bang" in raw_res else raw_res)
        else:
            safe_globals = {"__builtins__": _SAFE_BUILTINS, "pd": pd, "np": np, "math": math}
            local_ns: dict[str, Any] = {}
            exec(compile(code, "<sft_verify>", "exec"), safe_globals, local_ns)  # noqa: S102
            result = local_ns["solve"](df.copy(deep=True))
            rows = _sanitize_output(result)
    except Exception as exc:
        return False, f"RuntimeError: {type(exc).__name__}: {exc}", []

    if not allow_empty and len(rows) == 0:
        return False, "EmptyResultError: trả bảng rỗng bất thường", []
    return True, "OK", rows


def load_normalized_so_lieu(so_lieu_path: Path) -> pd.DataFrame:
    """Đọc `so_lieu.csv` và chuẩn hóa cột `ma_ck` -> `ma` theo đúng schema `df` của `src/tinh_so/`."""
    df = pd.read_csv(so_lieu_path, encoding="utf-8-sig")
    if "ma" not in df.columns and "ma_ck" in df.columns:
        df = df.rename(columns={"ma_ck": "ma"})
    if "trang_thai" in df.columns:
        df = df.loc[df["trang_thai"] == "hop_le"].copy()
    df["ma"] = df["ma"].astype(str).str.strip().str.upper()
    df["nam"] = df["nam"].astype(int)
    df["chi_tieu"] = df["chi_tieu"].astype(str).str.strip()
    df["gia_tri_dong"] = pd.to_numeric(df["gia_tri_dong"], errors="coerce")
    return df.dropna(subset=["gia_tri_dong"]).reset_index(drop=True)


# ==============================================================================
# 2. Bộ sinh phân tầng 7 nhóm Tiếng Việt BCTC v2 (~900–1.050 mẫu)
# ==============================================================================

_METRIC_PHRASES: dict[str, list[str]] = {
    "doanh_thu_thuan": ["doanh thu thuần", "doanh số thuần", "DTT", "net revenue"],
    "loi_nhuan_gop": ["lợi nhuận gộp", "lãi gộp", "LNG", "gross profit"],
    "loi_nhuan_sau_thue": ["lợi nhuận sau thuế", "LNST", "lãi ròng", "lãi sau thuế", "net income"],
    "tien_thuan_hdkd": ["tiền thuần từ hoạt động kinh doanh", "dòng tiền kinh doanh", "dòng tiền HĐKD", "CFO", "operating cash flow"],
    "tong_tai_san": ["tổng tài sản", "tổng cộng tài sản", "TTS", "total assets"],
    "no_phai_tra": ["nợ phải trả", "tổng nợ phải trả", "tổng nợ", "total liabilities"],
    "von_chu_so_huu": ["vốn chủ sở hữu", "VCSH", "vốn chủ", "total equity"],
    "hang_ton_kho": ["hàng tồn kho", "tồn kho", "HTK", "inventory"],
    # 11 chỉ tiêu mở rộng
    "tai_san_ngan_han": ["tài sản ngắn hạn", "TSNH", "current assets"],
    "tien_va_tuong_duong_tien": ["tiền và tương đương tiền", "tiền mặt và tương đương tiền", "cash and cash equivalents"],
    "dau_tu_tc_ngan_han": ["đầu tư tài chính ngắn hạn", "ĐTTC ngắn hạn", "short-term investments"],
    "no_ngan_han": ["nợ ngắn hạn", "NNH", "current liabilities"],
    "vay_ngan_han": ["vay ngắn hạn", "vay và nợ thuê tài chính ngắn hạn", "short-term debt"],
    "vay_dai_han": ["vay dài hạn", "vay và nợ thuê tài chính dài hạn", "long-term debt"],
    "gia_von_hang_ban": ["giá vốn hàng bán", "giá vốn", "GVHB", "COGS"],
    "chi_phi_lai_vay": ["chi phí lãi vay", "lãi vay", "interest expense"],
    "loi_nhuan_truoc_thue": ["lợi nhuận trước thuế", "LNTT", "EBT", "profit before tax"],
    "khau_hao_tscd": ["khấu hao TSCĐ", "khấu hao tài sản cố định", "D&A", "depreciation"],
    "mua_sam_tscd": ["mua sắm TSCĐ", "chi mua sắm TSCĐ", "CapEx", "capital expenditure"],
}

_EXTENDED_V3_REQUIRED: frozenset[str] = frozenset({
    "tai_san_ngan_han",
    "tien_va_tuong_duong_tien",
    "dau_tu_tc_ngan_han",
    "no_ngan_han",
    "vay_ngan_han",
    "vay_dai_han",
    "gia_von_hang_ban",
    "chi_phi_lai_vay",
    "loi_nhuan_truoc_thue",
    "khau_hao_tscd",
    "mua_sam_tscd",
})

_UNIT_SPECS = [
    ("ty_dong", "tỷ đồng"),
    ("trieu_dong", "triệu đồng"),
    ("dong", "đồng"),
]


def _remove_accents(text: str) -> str:
    s = unicodedata.normalize("NFD", text.replace("đ", "d").replace("Đ", "D"))
    return "".join(c for c in s if not unicodedata.combining(c))


def _make_payload(
    cau_hoi_goc: str,
    cau_hoi_viet_lai: str,
    trang_thai: str,
    *,
    don_vi: str = "ty_dong",
    ma: list[str] | None = None,
    nam: list[int] | None = None,
    chi_tieu: list[str] | None = None,
    pandas_code: str | None = None,
    truong_can_lam_ro: list[str] | None = None,
    thong_diep: str | None = None,
) -> dict[str, Any]:
    return {
        "phien_ban_mau": "nlp-v2.0",
        "che_do": "qlora_local",
        "cau_hoi_goc": cau_hoi_goc,
        "cau_hoi_viet_lai": cau_hoi_viet_lai,
        "trang_thai": trang_thai,
        "truong_can_lam_ro": list(truong_can_lam_ro or []),
        "thong_diep": thong_diep,
        "don_vi_hien_thi": don_vi,
        "pham_vi_su_dung": {
            "ma": list(ma or []),
            "nam": [int(y) for y in (nam or [])],
            "chi_tieu": list(chi_tieu or []),
        },
        "pandas_code": pandas_code,
        "yeu_cau": None,
    }


def _top_ticker_from_df(df: pd.DataFrame | None, tickers: list[str], year: int, metric: str) -> str:
    """Tìm mã đứng đầu thực tế trên `df` (fallback về mã đầu danh sách nếu `df is None`)."""
    if df is not None:
        sub = df[(df["ma"].isin(tickers)) & (df["nam"] == year) & (df["chi_tieu"] == metric)]
        if not sub.empty:
            top_row = sub.sort_values(["gia_tri_dong", "ma"], ascending=[False, True]).iloc[0]
            return str(top_row["ma"])
    return tickers[0]


def _pick_unique(pool: list[dict[str, Any]], quota_n: int, rng: random.Random) -> list[dict[str, Any]]:
    """Xáo trộn ngẫu nhiên và lấy tối đa `quota_n` mẫu từ pool ứng viên."""
    items = list(pool)
    rng.shuffle(items)
    return items[:quota_n] if quota_n < len(items) else items


def _build_ticker_pairs(tickers: list[str], limit: int = 8) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    n = len(tickers)
    for i in range(n):
        for j in range(i + 1, n):
            pairs.append((tickers[i], tickers[j]))
            if len(pairs) >= limit:
                return pairs
    return pairs


def _build_ticker_groups(tickers: list[str]) -> list[list[str]]:
    if len(tickers) <= 2:
        return [list(tickers)]
    if len(tickers) == 3:
        return [tickers[:2], tickers[1:], list(tickers)]
    groups = [
        tickers[:2],
        tickers[2:4],
        [tickers[0], tickers[2], tickers[3]] if len(tickers) >= 4 else list(tickers),
        list(tickers),
    ]
    if len(tickers) >= 6:
        groups.append(tickers[4:6])
        groups.append(tickers[:6])
    return groups


def _gen_lookup_candidates(
    metrics_pool: list[str],
    has_v2: bool,
    quota_n: int,
    rng: random.Random,
    next_conv,
    has_v3: bool = False,
    tickers: list[str] | tuple[str, ...] = VALID_TICKERS,
) -> list[dict[str, Any]]:
    """Nhóm 1: Tra cứu đơn/đa chỉ tiêu, đa năm, đa mã và tổng hợp 3 năm."""
    active_tickers = list(tickers)
    pool: list[dict[str, Any]] = []
    single_tpls = [
        "Cho biết {m_label} của {ticker} trong năm {year} theo đơn vị {u_label}.",
        "Giá trị {m_label} năm {year} của doanh nghiệp {ticker} là bao nhiêu ({u_label})?",
        "{ticker} ghi nhận {m_label} bao nhiêu {u_label} trong năm {year}?",
        "Tra số liệu {m_label} năm {year} của mã {ticker} ({u_label}).",
    ]
    for idx, t in enumerate(active_tickers):
        for j, y in enumerate(VALID_YEARS):
            for k, m in enumerate(metrics_pool):
                unit_code, u_label = _UNIT_SPECS[(idx + j + k) % len(_UNIT_SPECS)]
                m_label = _METRIC_PHRASES[m][(idx + k) % len(_METRIC_PHRASES[m])]
                q = single_tpls[(idx + j + k) % len(single_tpls)].format(m_label=m_label, ticker=t, year=y, u_label=u_label)
                code = (
                    "def solve(df):\n"
                    f"    sub = df[(df['ma'] == '{t}') & (df['nam'] == {y}) & (df['chi_tieu'] == '{m}')].copy()\n"
                    f"    return sub[['ma', 'nam', 'gia_tri_dong']].rename(columns={{'gia_tri_dong': '{m}_dong'}}).reset_index(drop=True)"
                )
                payload = _make_payload(q, q, "san_sang", don_vi=unit_code, ma=[t], nam=[y], chi_tieu=[m], pandas_code=code)
                up = build_user_prompt(q, active_tickers, [], [m])
                pool.append(build_chatml_sample(up, payload, sample_id=f"vn_lkp_s_{len(pool):04d}", conversation_id=next_conv(), source="vn_bctc_v2", category="lookup"))

    year_ranges = [([2023, 2024, 2025], "2023–2025"), ([2024, 2025], "2024–2025"), ([2023, 2024], "2023–2024")]
    for idx, t in enumerate(active_tickers):
        for j, (ys, y_lbl) in enumerate(year_ranges):
            for k, m in enumerate(metrics_pool):
                unit_code, u_label = _UNIT_SPECS[(idx + j + k) % len(_UNIT_SPECS)]
                m_label = _METRIC_PHRASES[m][(j + k) % len(_METRIC_PHRASES[m])]
                q = (
                    f"Tra cứu {m_label} của {t} giai đoạn {y_lbl} ({u_label})."
                    if (idx + k) % 2 == 0
                    else f"Chuỗi số liệu {m_label} của {t} trong các năm {', '.join(str(x) for x in ys)} theo {u_label}."
                )
                code = (
                    "def solve(df):\n"
                    f"    sub = df[(df['ma'] == '{t}') & (df['nam'].isin({ys})) & (df['chi_tieu'] == '{m}')].copy()\n"
                    f"    return sub.sort_values('nam')[['ma', 'nam', 'gia_tri_dong']].rename(columns={{'gia_tri_dong': '{m}_dong'}}).reset_index(drop=True)"
                )
                payload = _make_payload(q, q, "san_sang", don_vi=unit_code, ma=[t], nam=ys, chi_tieu=[m], pandas_code=code)
                up = build_user_prompt(q, [t], [], [m])
                pool.append(build_chatml_sample(up, payload, sample_id=f"vn_lkp_y_{len(pool):04d}", conversation_id=next_conv(), source="vn_bctc_v2", category="lookup"))

    metric_bundles = [
        ["doanh_thu_thuan", "loi_nhuan_gop"],
        ["doanh_thu_thuan", "loi_nhuan_sau_thue"],
        ["loi_nhuan_sau_thue", "tien_thuan_hdkd"],
        ["doanh_thu_thuan", "loi_nhuan_gop", "loi_nhuan_sau_thue"],
    ]
    if has_v2:
        metric_bundles.extend([
            ["tong_tai_san", "no_phai_tra", "von_chu_so_huu"],
            ["tong_tai_san", "hang_ton_kho"],
            ["von_chu_so_huu", "loi_nhuan_sau_thue"],
            ["tong_tai_san", "no_phai_tra", "von_chu_so_huu", "hang_ton_kho"],
        ])
    if has_v3:
        metric_bundles.extend([
            ["tai_san_ngan_han", "no_ngan_han", "tien_va_tuong_duong_tien"],
            ["vay_ngan_han", "vay_dai_han", "dau_tu_tc_ngan_han"],
            ["doanh_thu_thuan", "gia_von_hang_ban", "loi_nhuan_gop"],
            ["loi_nhuan_truoc_thue", "chi_phi_lai_vay", "khau_hao_tscd"],
            ["tien_thuan_hdkd", "mua_sam_tscd"],
        ])
    for idx, t in enumerate(active_tickers):
        for j, y in enumerate(VALID_YEARS):
            for k, bundle in enumerate(metric_bundles):
                unit_code, u_label = _UNIT_SPECS[(idx + j + k) % 2]
                labels = ", ".join(_METRIC_PHRASES[m][0] for m in bundle)
                q = f"Liệt kê {labels} của {t} trong năm {y} (đơn vị {u_label})."
                ren_map = ", ".join(f"'{m}': '{m}_dong'" for m in bundle)
                cols = ", ".join(f"'{m}_dong'" for m in bundle)
                code = (
                    "def solve(df):\n"
                    f"    sub = df[(df['ma'] == '{t}') & (df['nam'] == {y}) & (df['chi_tieu'].isin({bundle}))]\n"
                    "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                    f"    return piv.rename(columns={{{ren_map}}})[['ma', 'nam', {cols}]]"
                )
                payload = _make_payload(q, q, "san_sang", don_vi=unit_code, ma=[t], nam=[y], chi_tieu=bundle, pandas_code=code)
                up = build_user_prompt(q, [t], [], bundle)
                pool.append(build_chatml_sample(up, payload, sample_id=f"vn_lkp_b_{len(pool):04d}", conversation_id=next_conv(), source="vn_bctc_v2", category="lookup"))

    ticker_groups = _build_ticker_groups(active_tickers)
    for j, y in enumerate(VALID_YEARS):
        for k, m in enumerate(metrics_pool):
            ts = ticker_groups[(j + k) % len(ticker_groups)]
            unit_code, u_label = _UNIT_SPECS[(j + k) % 2]
            m_label = _METRIC_PHRASES[m][(j + k) % len(_METRIC_PHRASES[m])]
            q = f"Xem bảng {m_label} của nhóm {', '.join(ts)} năm {y} ({u_label})."
            code = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'].isin({ts})) & (df['nam'] == {y}) & (df['chi_tieu'] == '{m}')].copy()\n"
                f"    return sub.sort_values('gia_tri_dong', ascending=False)[['ma', 'nam', 'gia_tri_dong']].rename(columns={{'gia_tri_dong': '{m}_dong'}}).reset_index(drop=True)"
            )
            payload = _make_payload(q, q, "san_sang", don_vi=unit_code, ma=ts, nam=[y], chi_tieu=[m], pandas_code=code)
            up = build_user_prompt(q, ts, [], [m])
            pool.append(build_chatml_sample(up, payload, sample_id=f"vn_lkp_g_{len(pool):04d}", conversation_id=next_conv(), source="vn_bctc_v2", category="lookup"))

    # Tổng hợp (tổng / trung bình 3 năm 2023-2025)
    for idx, t in enumerate(active_tickers):
        for k, m in enumerate(metrics_pool):
            m_label = _METRIC_PHRASES[m][0]
            if (idx + k) % 2 == 0:
                q = f"Tổng {m_label} giai đoạn 2023–2025 của {t} đạt bao nhiêu tỷ đồng?"
                agg_fn, col_out = "sum", f"tong_{m}_dong"
            else:
                q = f"Trung bình {m_label} mỗi năm giai đoạn 2023–2025 của {t} là bao nhiêu tỷ đồng?"
                agg_fn, col_out = "mean", f"trung_binh_{m}_dong"
            code = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'] == '{t}') & (df['nam'].isin([2023, 2024, 2025])) & (df['chi_tieu'] == '{m}')]\n"
                f"    out = sub.groupby('ma', as_index=False)['gia_tri_dong'].{agg_fn}()\n"
                f"    return out.rename(columns={{'gia_tri_dong': '{col_out}'}})"
            )
            payload = _make_payload(q, q, "san_sang", don_vi="ty_dong", ma=[t], nam=[2023, 2024, 2025], chi_tieu=[m], pandas_code=code)
            up = build_user_prompt(q, [t], [], [m])
            pool.append(build_chatml_sample(up, payload, sample_id=f"vn_lkp_agg_{len(pool):04d}", conversation_id=next_conv(), source="vn_bctc_v2", category="lookup"))

    return _pick_unique(pool, quota_n, rng)


def _gen_compare_rank_candidates(
    metrics_pool: list[str],
    has_v2: bool,
    quota_n: int,
    rng: random.Random,
    next_conv,
    tickers: list[str] | tuple[str, ...] = VALID_TICKERS,
) -> list[dict[str, Any]]:
    """Nhóm 2: So sánh cặp mã, Top-k, xếp hạng nhóm mã, khoảng cách max-min và so sánh 2 năm."""
    active_tickers = list(tickers)
    n_ts = len(active_tickers)
    ts_str = ", ".join(active_tickers)
    ts_repr = repr(active_tickers)
    pool: list[dict[str, Any]] = []
    ticker_pairs = _build_ticker_pairs(active_tickers, limit=12)
    for p_idx, (t1, t2) in enumerate(ticker_pairs):
        for j, y in enumerate(VALID_YEARS):
            for k, m in enumerate(metrics_pool):
                m_label = _METRIC_PHRASES[m][(p_idx + k) % len(_METRIC_PHRASES[m])]
                unit_code, u_label = _UNIT_SPECS[(p_idx + j) % 2]
                q = f"So sánh {m_label} năm {y} giữa {t1} và {t2}, cho biết chênh lệch theo {u_label}."
                code = (
                    "def solve(df):\n"
                    f"    sub = df[(df['ma'].isin(['{t1}', '{t2}'])) & (df['nam'] == {y}) & (df['chi_tieu'] == '{m}')].copy()\n"
                    "    sub['hang'] = sub['gia_tri_dong'].rank(method='min', ascending=False).astype(int)\n"
                    "    sub = sub.sort_values(['hang', 'ma']).reset_index(drop=True)\n"
                    "    if len(sub) == 2:\n"
                    "        sub['chenh_lech_dong'] = abs(sub.loc[0, 'gia_tri_dong'] - sub.loc[1, 'gia_tri_dong'])\n"
                    f"    return sub[['ma', 'nam', 'gia_tri_dong', 'hang'] + (['chenh_lech_dong'] if 'chenh_lech_dong' in sub.columns else [])].rename(columns={{'gia_tri_dong': '{m}_dong'}})"
                )
                payload = _make_payload(q, q, "san_sang", don_vi=unit_code, ma=[t1, t2], nam=[y], chi_tieu=[m], pandas_code=code)
                up = build_user_prompt(q, [t1, t2], [], [m])
                pool.append(build_chatml_sample(up, payload, sample_id=f"vn_cmp_p_{len(pool):04d}", conversation_id=next_conv(), source="vn_bctc_v2", category="compare_rank"))

    for j, y in enumerate(VALID_YEARS):
        for k, m in enumerate(metrics_pool):
            m_label = _METRIC_PHRASES[m][0]
            # Top-k cao nhất / thấp nhất
            for top_k in (1, 2, 3):
                if top_k > n_ts:
                    continue
                asc = (top_k == 1 and (j + k) % 2 == 1)
                dir_txt = "thấp nhất" if asc else "cao nhất"
                q = f"Lấy Top {top_k} doanh nghiệp có {m_label} {dir_txt} năm {y} trong nhóm {ts_str}."
                code = (
                    "def solve(df):\n"
                    f"    sub = df[(df['ma'].isin({ts_repr})) & (df['nam'] == {y}) & (df['chi_tieu'] == '{m}')].copy()\n"
                    f"    sub['hang'] = sub['gia_tri_dong'].rank(method='min', ascending={asc}).astype(int)\n"
                    f"    res = sub[sub['hang'] <= {top_k}].sort_values(['hang', 'ma']).reset_index(drop=True)\n"
                    f"    return res[['ma', 'nam', 'gia_tri_dong', 'hang']].rename(columns={{'gia_tri_dong': '{m}_dong'}})"
                )
                payload = _make_payload(q, q, "san_sang", don_vi="ty_dong", ma=active_tickers, nam=[y], chi_tieu=[m], pandas_code=code)
                up = build_user_prompt(q, active_tickers, [], [m])
                pool.append(build_chatml_sample(up, payload, sample_id=f"vn_cmp_t_{len(pool):04d}", conversation_id=next_conv(), source="vn_bctc_v2", category="compare_rank"))

            # Xếp hạng tăng/giảm toàn bộ danh mục
            for asc in (False, True):
                dir_txt = "giảm dần" if not asc else "tăng dần"
                q = f"Xếp hạng {dir_txt} {n_ts} công ty ({ts_str}) theo {m_label} năm {y}."
                code = (
                    "def solve(df):\n"
                    f"    sub = df[(df['ma'].isin({ts_repr})) & (df['nam'] == {y}) & (df['chi_tieu'] == '{m}')].copy()\n"
                    f"    sub['hang'] = sub['gia_tri_dong'].rank(method='min', ascending={asc}).astype(int)\n"
                    f"    return sub.sort_values(['hang', 'ma'])[['ma', 'nam', 'gia_tri_dong', 'hang']].rename(columns={{'gia_tri_dong': '{m}_dong'}}).reset_index(drop=True)"
                )
                payload = _make_payload(q, q, "san_sang", don_vi="ty_dong", ma=active_tickers, nam=[y], chi_tieu=[m], pandas_code=code)
                up = build_user_prompt(q, active_tickers, [], [m])
                pool.append(build_chatml_sample(up, payload, sample_id=f"vn_cmp_r_{len(pool):04d}", conversation_id=next_conv(), source="vn_bctc_v2", category="compare_rank"))

            # Doanh nghiệp đứng đầu vs trung bình cả nhóm
            q_avg = f"Doanh nghiệp nào dẫn đầu về {m_label} năm {y} và vượt mức trung bình {n_ts} mã bao nhiêu tỷ đồng?"
            code_avg = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'].isin({ts_repr})) & (df['nam'] == {y}) & (df['chi_tieu'] == '{m}')].copy()\n"
                "    avg_val = sub['gia_tri_dong'].mean()\n"
                "    sub['hang'] = sub['gia_tri_dong'].rank(method='min', ascending=False).astype(int)\n"
                "    sub['chenh_trung_binh_dong'] = sub['gia_tri_dong'] - avg_val\n"
                f"    return sub[sub['hang'] == 1][['ma', 'nam', 'gia_tri_dong', 'chenh_trung_binh_dong', 'hang']].rename(columns={{'gia_tri_dong': '{m}_dong'}}).reset_index(drop=True)"
            )
            payload_avg = _make_payload(q_avg, q_avg, "san_sang", don_vi="ty_dong", ma=active_tickers, nam=[y], chi_tieu=[m], pandas_code=code_avg)
            pool.append(build_chatml_sample(build_user_prompt(q_avg, active_tickers, [], [m]), payload_avg, sample_id=f"vn_cmp_a_{len(pool):04d}", conversation_id=next_conv(), source="vn_bctc_v2", category="compare_rank"))

    # Xếp hạng theo tỷ số tài chính v2
    if has_v2:
        rank_ratios = [
            ("roe_pct", "ROE", "loi_nhuan_sau_thue", "von_chu_so_huu", 100.0),
            ("roa_pct", "ROA", "loi_nhuan_sau_thue", "tong_tai_san", 100.0),
            ("no_tren_vcsh_lan", "hệ số Nợ/VCSH", "no_phai_tra", "von_chu_so_huu", 1.0),
            ("ton_kho_tren_tts_pct", "tỷ trọng hàng tồn kho trên tổng tài sản", "hang_ton_kho", "tong_tai_san", 100.0),
        ]
        for y in VALID_YEARS:
            for col_out, r_lbl, num_m, den_m, scale in rank_ratios:
                scale_expr = f" * {scale}" if scale != 1.0 else ""
                for top_k in (1, 2):
                    if top_k > n_ts:
                        continue
                    q = f"Lấy Top {top_k} doanh nghiệp có {r_lbl} cao nhất năm {y}."
                    code = (
                        "def solve(df):\n"
                        f"    sub = df[(df['ma'].isin({ts_repr})) & (df['nam'] == {y}) & (df['chi_tieu'].isin(['{num_m}', '{den_m}']))]\n"
                        "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                        f"    piv['{col_out}'] = piv.apply(lambda r: (r['{num_m}'] / r['{den_m}']{scale_expr}) if pd.notna(r.get('{den_m}')) and r['{den_m}'] > 0 else np.nan, axis=1)\n"
                        f"    piv['hang'] = piv['{col_out}'].rank(method='min', ascending=False).astype(int)\n"
                        f"    return piv[piv['hang'] <= {top_k}].sort_values(['hang', 'ma'])[['ma', 'nam', '{col_out}', 'hang']].reset_index(drop=True)"
                    )
                    payload = _make_payload(q, q, "san_sang", don_vi="ty_dong", ma=active_tickers, nam=[y], chi_tieu=[num_m, den_m], pandas_code=code)
                    pool.append(build_chatml_sample(build_user_prompt(q, active_tickers, [], [num_m, den_m]), payload, sample_id=f"vn_cmp_rv_{len(pool):04d}", conversation_id=next_conv(), source="vn_bctc_v2", category="compare_rank"))

    # So sánh cùng 1 mã qua 2 năm
    for t in active_tickers:
        for y1, y2 in ((2023, 2024), (2024, 2025), (2023, 2025)):
            for m in metrics_pool[:4]:
                m_label = _METRIC_PHRASES[m][0]
                q = f"So sánh {m_label} của {t} giữa năm {y1} và năm {y2} (tỷ đồng)."
                code = (
                    "def solve(df):\n"
                    f"    sub = df[(df['ma'] == '{t}') & (df['nam'].isin([{y1}, {y2}])) & (df['chi_tieu'] == '{m}')].copy()\n"
                    "    piv = sub.pivot(index='ma', columns='nam', values='gia_tri_dong').reset_index()\n"
                    f"    piv['nam_goc'] = {y1}\n"
                    f"    piv['nam'] = {y2}\n"
                    f"    piv['gia_tri_goc_dong'] = piv[{y1}]\n"
                    f"    piv['gia_tri_sau_dong'] = piv[{y2}]\n"
                    "    piv['chenh_lech_dong'] = piv['gia_tri_sau_dong'] - piv['gia_tri_goc_dong']\n"
                    "    return piv[['ma', 'nam_goc', 'nam', 'gia_tri_goc_dong', 'gia_tri_sau_dong', 'chenh_lech_dong']]"
                )
                payload = _make_payload(q, q, "san_sang", don_vi="ty_dong", ma=[t], nam=[y1, y2], chi_tieu=[m], pandas_code=code)
                pool.append(build_chatml_sample(build_user_prompt(q, [t], [], [m]), payload, sample_id=f"vn_cmp_yy_{len(pool):04d}", conversation_id=next_conv(), source="vn_bctc_v2", category="compare_rank"))

    return _pick_unique(pool, quota_n, rng)


def _gen_ratios_candidates(
    metrics_pool: list[str],
    has_v2: bool,
    quota_n: int,
    rng: random.Random,
    next_conv,
    has_v3: bool = False,
    tickers: list[str] | tuple[str, ...] = VALID_TICKERS,
) -> list[dict[str, Any]]:
    """Nhóm 3: Công thức v2 (ROE, ROA, Nợ/VCSH, tồn kho/TTS, biên, CFO/LNST, YoY, đpt)."""
    active_tickers = list(tickers)
    n_ts = len(active_tickers)
    ts_str = ", ".join(active_tickers)
    ts_repr = repr(active_tickers)
    pool: list[dict[str, Any]] = []
    ratio_specs = [
        ("roe_pct", "ROE (tỷ suất sinh lời trên VCSH)", "loi_nhuan_sau_thue", "von_chu_so_huu", 100.0, True),
        ("roa_pct", "ROA (tỷ suất sinh lời trên tổng tài sản)", "loi_nhuan_sau_thue", "tong_tai_san", 100.0, True),
        ("no_tren_vcsh_lan", "hệ số Nợ phải trả trên VCSH (D/E)", "no_phai_tra", "von_chu_so_huu", 1.0, True),
        ("ton_kho_tren_tts_pct", "tỷ trọng hàng tồn kho trên tổng tài sản", "hang_ton_kho", "tong_tai_san", 100.0, True),
        ("no_tren_tts_pct", "tỷ lệ nợ phải trả trên tổng tài sản", "no_phai_tra", "tong_tai_san", 100.0, True),
        ("vcsh_tren_tts_pct", "tỷ lệ vốn chủ sở hữu trên tổng tài sản", "von_chu_so_huu", "tong_tai_san", 100.0, True),
        ("bien_lai_gop_pct", "biên lợi nhuận gộp", "loi_nhuan_gop", "doanh_thu_thuan", 100.0, False),
        ("bien_lnst_pct", "biên lợi nhuận ròng (LNST/DTT)", "loi_nhuan_sau_thue", "doanh_thu_thuan", 100.0, False),
        ("cfo_tren_lnst_lan", "tỷ lệ dòng tiền kinh doanh trên LNST (CFO/LNST)", "tien_thuan_hdkd", "loi_nhuan_sau_thue", 1.0, False),
        ("cfo_tren_dtt_pct", "tỷ lệ dòng tiền HĐKD trên doanh thu thuần", "tien_thuan_hdkd", "doanh_thu_thuan", 100.0, False),
    ]
    active_ratios = [r for r in ratio_specs if (not r[5] or has_v2)]
    if has_v3:
        active_ratios.extend([
            ("thanh_toan_hien_hanh_lan", "hệ số thanh toán hiện hành (Current Ratio)", "tai_san_ngan_han", "no_ngan_han", 1.0, True),
            ("thanh_toan_tien_mat_lan", "hệ số thanh toán tiền mặt (Cash Ratio)", "tien_va_tuong_duong_tien", "no_ngan_han", 1.0, True),
            ("vong_quay_ton_kho_lan", "vòng quay hàng tồn kho (GVHB/HTK)", "gia_von_hang_ban", "hang_ton_kho", 1.0, True),
        ])

    # 3A. Tỷ số cho 1 mã, cả nhóm mã và chuỗi 3 năm
    for col_out, r_label, num_m, den_m, scale, _ in active_ratios:
        scale_expr = f" * {scale}" if scale != 1.0 else ""
        for t in active_tickers:
            for y in VALID_YEARS:
                q = f"Tính {r_label} của {t} trong năm {y}."
                code = (
                    "def solve(df):\n"
                    f"    sub = df[(df['ma'] == '{t}') & (df['nam'] == {y}) & (df['chi_tieu'].isin(['{num_m}', '{den_m}']))]\n"
                    "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                    f"    piv['{col_out}'] = piv.apply(lambda r: (r['{num_m}'] / r['{den_m}']{scale_expr}) if pd.notna(r.get('{den_m}')) and r['{den_m}'] > 0 else np.nan, axis=1)\n"
                    f"    piv = piv.rename(columns={{'{num_m}': '{num_m}_dong', '{den_m}': '{den_m}_dong'}})\n"
                    f"    return piv[['ma', 'nam', '{num_m}_dong', '{den_m}_dong', '{col_out}']]"
                )
                payload = _make_payload(q, q, "san_sang", don_vi="ty_dong", ma=[t], nam=[y], chi_tieu=[num_m, den_m], pandas_code=code)
                pool.append(build_chatml_sample(build_user_prompt(q, [t], [], [num_m, den_m]), payload, sample_id=f"vn_rat_1_{len(pool):04d}", conversation_id=next_conv(), source="vn_bctc_v2", category="ratios_v2"))

            # Chuỗi 3 năm 2023-2025 cho 1 mã
            q_tr = f"Theo dõi diễn biến {r_label} của {t} qua 3 năm 2023–2025."
            code_tr = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'] == '{t}') & (df['nam'].isin([2023, 2024, 2025])) & (df['chi_tieu'].isin(['{num_m}', '{den_m}']))]\n"
                "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                f"    piv['{col_out}'] = piv.apply(lambda r: (r['{num_m}'] / r['{den_m}']{scale_expr}) if pd.notna(r.get('{den_m}')) and r['{den_m}'] > 0 else np.nan, axis=1)\n"
                f"    piv = piv.rename(columns={{'{num_m}': '{num_m}_dong', '{den_m}': '{den_m}_dong'}})\n"
                f"    return piv.sort_values('nam')[['ma', 'nam', '{num_m}_dong', '{den_m}_dong', '{col_out}']].reset_index(drop=True)"
            )
            payload_tr = _make_payload(q_tr, q_tr, "san_sang", don_vi="ty_dong", ma=[t], nam=[2023, 2024, 2025], chi_tieu=[num_m, den_m], pandas_code=code_tr)
            pool.append(build_chatml_sample(build_user_prompt(q_tr, [t], [], [num_m, den_m]), payload_tr, sample_id=f"vn_rat_3y_{len(pool):04d}", conversation_id=next_conv(), source="vn_bctc_v2", category="ratios_v2"))

        for y in VALID_YEARS:
            q_all = f"Tính và xếp hạng {r_label} của cả {n_ts} mã {ts_str} năm {y}."
            code_all = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'].isin({ts_repr})) & (df['nam'] == {y}) & (df['chi_tieu'].isin(['{num_m}', '{den_m}']))]\n"
                "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                f"    piv['{col_out}'] = piv.apply(lambda r: (r['{num_m}'] / r['{den_m}']{scale_expr}) if pd.notna(r.get('{den_m}')) and r['{den_m}'] > 0 else np.nan, axis=1)\n"
                f"    piv = piv.rename(columns={{'{num_m}': '{num_m}_dong', '{den_m}': '{den_m}_dong'}})\n"
                f"    return piv.sort_values('{col_out}', ascending=False, na_position='last')[['ma', 'nam', '{num_m}_dong', '{den_m}_dong', '{col_out}']].reset_index(drop=True)"
            )
            payload_all = _make_payload(q_all, q_all, "san_sang", don_vi="ty_dong", ma=active_tickers, nam=[y], chi_tieu=[num_m, den_m], pandas_code=code_all)
            pool.append(build_chatml_sample(build_user_prompt(q_all, active_tickers, [], [num_m, den_m]), payload_all, sample_id=f"vn_rat_all_{len(pool):04d}", conversation_id=next_conv(), source="vn_bctc_v2", category="ratios_v2"))

    # 3B. Tính đồng thời cặp chỉ số (VD: ROE & ROA, biên gộp & biên LNST)
    dual_specs = [
        ("biên lợi nhuận gộp và biên lợi nhuận ròng", ["doanh_thu_thuan", "loi_nhuan_gop", "loi_nhuan_sau_thue"], "bien_lai_gop_pct", "loi_nhuan_gop", "doanh_thu_thuan", 100.0, "bien_lnst_pct", "loi_nhuan_sau_thue", "doanh_thu_thuan", 100.0),
    ]
    if has_v2:
        dual_specs.extend([
            ("ROE và ROA", ["loi_nhuan_sau_thue", "von_chu_so_huu", "tong_tai_san"], "roe_pct", "loi_nhuan_sau_thue", "von_chu_so_huu", 100.0, "roa_pct", "loi_nhuan_sau_thue", "tong_tai_san", 100.0),
            ("hệ số Nợ/VCSH và Nợ/TTS", ["no_phai_tra", "von_chu_so_huu", "tong_tai_san"], "no_tren_vcsh_lan", "no_phai_tra", "von_chu_so_huu", 1.0, "no_tren_tts_pct", "no_phai_tra", "tong_tai_san", 100.0),
        ])
    for desc, needed, c1, n1, d1, s1, c2, n2, d2, s2 in dual_specs:
        se1 = f" * {s1}" if s1 != 1.0 else ""
        se2 = f" * {s2}" if s2 != 1.0 else ""
        for t in active_tickers:
            for y in VALID_YEARS:
                q = f"Tính đồng thời {desc} của {t} năm {y}."
                code = (
                    "def solve(df):\n"
                    f"    sub = df[(df['ma'] == '{t}') & (df['nam'] == {y}) & (df['chi_tieu'].isin({needed}))]\n"
                    "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                    f"    piv['{c1}'] = piv.apply(lambda r: (r['{n1}'] / r['{d1}']{se1}) if pd.notna(r.get('{d1}')) and r['{d1}'] > 0 else np.nan, axis=1)\n"
                    f"    piv['{c2}'] = piv.apply(lambda r: (r['{n2}'] / r['{d2}']{se2}) if pd.notna(r.get('{d2}')) and r['{d2}'] > 0 else np.nan, axis=1)\n"
                    f"    return piv[['ma', 'nam', '{c1}', '{c2}']]"
                )
                payload = _make_payload(q, q, "san_sang", don_vi="ty_dong", ma=[t], nam=[y], chi_tieu=needed, pandas_code=code)
                pool.append(build_chatml_sample(build_user_prompt(q, [t], [], needed), payload, sample_id=f"vn_rat_dual_{len(pool):04d}", conversation_id=next_conv(), source="vn_bctc_v2", category="ratios_v2"))

    # 3C. Tăng trưởng YoY (2023->2024, 2024->2025, 2023->2025) cho 1 mã và cả 4 mã
    for y_base, y_after in ((2023, 2024), (2024, 2025), (2023, 2025)):
        for m in metrics_pool:
            m_label = _METRIC_PHRASES[m][0]
            for ts in ([t] for t in active_tickers):
                q = f"Tính tăng trưởng (%) và chênh lệch {m_label} năm {y_after} so với {y_base} của {ts[0]}."
                code = (
                    "def solve(df):\n"
                    f"    sub = df[(df['ma'].isin({ts})) & (df['nam'].isin([{y_base}, {y_after}])) & (df['chi_tieu'] == '{m}')]\n"
                    "    piv = sub.pivot(index='ma', columns='nam', values='gia_tri_dong').reset_index()\n"
                    f"    piv['nam_goc'] = {y_base}\n"
                    f"    piv['nam'] = {y_after}\n"
                    f"    piv['gia_tri_goc_dong'] = piv[{y_base}]\n"
                    f"    piv['gia_tri_sau_dong'] = piv[{y_after}]\n"
                    "    piv['chenh_lech_dong'] = piv['gia_tri_sau_dong'] - piv['gia_tri_goc_dong']\n"
                    "    piv['tang_truong_pct'] = piv.apply(lambda r: (r['chenh_lech_dong'] / r['gia_tri_goc_dong'] * 100.0) if pd.notna(r['gia_tri_goc_dong']) and r['gia_tri_goc_dong'] > 0 else np.nan, axis=1)\n"
                    "    return piv[['ma', 'nam_goc', 'nam', 'gia_tri_goc_dong', 'gia_tri_sau_dong', 'chenh_lech_dong', 'tang_truong_pct']]"
                )
                payload = _make_payload(q, q, "san_sang", don_vi="ty_dong", ma=ts, nam=[y_base, y_after], chi_tieu=[m], pandas_code=code)
                pool.append(build_chatml_sample(build_user_prompt(q, ts, [], [m]), payload, sample_id=f"vn_rat_yoy_{len(pool):04d}", conversation_id=next_conv(), source="vn_bctc_v2", category="ratios_v2"))

            ts_all = list(active_tickers)
            q_all = f"So sánh tốc độ tăng trưởng {m_label} từ {y_base} lên {y_after} giữa {n_ts} công ty {ts_str}."
            code_all = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'].isin({ts_all})) & (df['nam'].isin([{y_base}, {y_after}])) & (df['chi_tieu'] == '{m}')]\n"
                "    piv = sub.pivot(index='ma', columns='nam', values='gia_tri_dong').reset_index()\n"
                f"    piv['nam_goc'] = {y_base}\n"
                f"    piv['nam'] = {y_after}\n"
                f"    piv['gia_tri_goc_dong'] = piv[{y_base}]\n"
                f"    piv['gia_tri_sau_dong'] = piv[{y_after}]\n"
                "    piv['chenh_lech_dong'] = piv['gia_tri_sau_dong'] - piv['gia_tri_goc_dong']\n"
                "    piv['tang_truong_pct'] = piv.apply(lambda r: (r['chenh_lech_dong'] / r['gia_tri_goc_dong'] * 100.0) if pd.notna(r['gia_tri_goc_dong']) and r['gia_tri_goc_dong'] > 0 else np.nan, axis=1)\n"
                "    return piv.sort_values('tang_truong_pct', ascending=False, na_position='last')[['ma', 'nam_goc', 'nam', 'gia_tri_goc_dong', 'gia_tri_sau_dong', 'chenh_lech_dong', 'tang_truong_pct']].reset_index(drop=True)"
            )
            payload_all = _make_payload(q_all, q_all, "san_sang", don_vi="ty_dong", ma=ts_all, nam=[y_base, y_after], chi_tieu=[m], pandas_code=code_all)
            pool.append(build_chatml_sample(build_user_prompt(q_all, ts_all, [], [m]), payload_all, sample_id=f"vn_rat_yoy4_{len(pool):04d}", conversation_id=next_conv(), source="vn_bctc_v2", category="ratios_v2"))

    # 3D. Chênh lệch điểm phần trăm (*_diem_pct) giữa 2 năm cho biên lãi gộp, biên LNST, ROE, ROA
    dpt_specs = [
        ("biên lợi nhuận gộp", "bien_goc_pct", "bien_sau_pct", "chenh_bien_diem_pct", "loi_nhuan_gop", "doanh_thu_thuan"),
        ("biên lợi nhuận sau thuế", "bien_lnst_goc_pct", "bien_lnst_sau_pct", "chenh_bien_lnst_diem_pct", "loi_nhuan_sau_thue", "doanh_thu_thuan"),
    ]
    if has_v2:
        dpt_specs.extend([
            ("ROE", "roe_goc_pct", "roe_sau_pct", "chenh_roe_diem_pct", "loi_nhuan_sau_thue", "von_chu_so_huu"),
            ("tỷ trọng tồn kho/TTS", "htk_goc_pct", "htk_sau_pct", "chenh_htk_diem_pct", "hang_ton_kho", "tong_tai_san"),
        ])
    for lbl, cg, cs, cd, num_m, den_m in dpt_specs:
        for y_base, y_after in ((2023, 2024), (2024, 2025)):
            for ts in ([[t] for t in active_tickers] + [list(active_tickers)]):
                who = ts[0] if len(ts) == 1 else f"cả {n_ts} doanh nghiệp"
                q = f"Tính mức thay đổi {lbl} (điểm phần trăm) năm {y_after} so với {y_base} của {who}."
                code = (
                    "def solve(df):\n"
                    f"    sub = df[(df['ma'].isin({ts})) & (df['nam'].isin([{y_base}, {y_after}])) & (df['chi_tieu'].isin(['{num_m}', '{den_m}']))]\n"
                    "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                    f"    piv['val_pct'] = piv.apply(lambda r: (r['{num_m}'] / r['{den_m}'] * 100.0) if pd.notna(r.get('{den_m}')) and r['{den_m}'] > 0 else np.nan, axis=1)\n"
                    f"    g = piv[piv['nam'] == {y_base}][['ma', 'val_pct']].rename(columns={{'val_pct': '{cg}'}})\n"
                    f"    s = piv[piv['nam'] == {y_after}][['ma', 'val_pct']].rename(columns={{'val_pct': '{cs}'}})\n"
                    "    m = g.merge(s, on='ma', how='inner')\n"
                    f"    m['nam_goc'] = {y_base}\n"
                    f"    m['nam'] = {y_after}\n"
                    f"    m['{cd}'] = m['{cs}'] - m['{cg}']\n"
                    f"    return m[['ma', 'nam_goc', 'nam', '{cg}', '{cs}', '{cd}']]"
                )
                payload = _make_payload(q, q, "san_sang", don_vi="ty_dong", ma=ts, nam=[y_base, y_after], chi_tieu=[num_m, den_m], pandas_code=code)
                pool.append(build_chatml_sample(build_user_prompt(q, ts, [], [num_m, den_m]), payload, sample_id=f"vn_rat_dpt_{len(pool):04d}", conversation_id=next_conv(), source="vn_bctc_v2", category="ratios_v2"))

    # 3E. Công thức nâng cao 19 chỉ tiêu (multi-term)
    if has_v3:
        v3_multi_specs: list[tuple[str, str, list[str], list[str], list[str]]] = [
            (
                "hệ số thanh toán nhanh (Quick Ratio)",
                "thanh_toan_nhanh_lan",
                ["tai_san_ngan_han", "hang_ton_kho", "no_ngan_han"],
                ["piv['thanh_toan_nhanh_lan'] = piv.apply(lambda r: ((r['tai_san_ngan_han'] - r['hang_ton_kho']) / r['no_ngan_han']) if pd.notna(r.get('no_ngan_han')) and r['no_ngan_han'] > 0 else np.nan, axis=1)"],
                ["ma", "nam", "tai_san_ngan_han_dong", "hang_ton_kho_dong", "no_ngan_han_dong", "thanh_toan_nhanh_lan"],
            ),
            (
                "số ngày tồn kho (DIO)",
                "so_ngay_ton_kho",
                ["gia_von_hang_ban", "hang_ton_kho"],
                [
                    "piv['vong_quay_ton_kho_lan'] = piv.apply(lambda r: (r['gia_von_hang_ban'] / r['hang_ton_kho']) if pd.notna(r.get('hang_ton_kho')) and r['hang_ton_kho'] > 0 else np.nan, axis=1)",
                    "piv['so_ngay_ton_kho'] = piv.apply(lambda r: (365.0 / r['vong_quay_ton_kho_lan']) if pd.notna(r.get('vong_quay_ton_kho_lan')) and r['vong_quay_ton_kho_lan'] > 0 else np.nan, axis=1)",
                ],
                ["ma", "nam", "vong_quay_ton_kho_lan", "so_ngay_ton_kho"],
            ),
            (
                "tổng nợ vay và tỷ lệ Nợ vay/VCSH",
                "no_vay_tren_vcsh_lan",
                ["vay_ngan_han", "vay_dai_han", "von_chu_so_huu"],
                [
                    "piv['tong_no_vay_dong'] = piv['vay_ngan_han'] + piv['vay_dai_han']",
                    "piv['no_vay_tren_vcsh_lan'] = piv.apply(lambda r: (r['tong_no_vay_dong'] / r['von_chu_so_huu']) if pd.notna(r.get('von_chu_so_huu')) and r['von_chu_so_huu'] > 0 else np.nan, axis=1)",
                ],
                ["ma", "nam", "tong_no_vay_dong", "von_chu_so_huu_dong", "no_vay_tren_vcsh_lan"],
            ),
            (
                "nợ vay ròng (Net Debt)",
                "no_vay_rong_dong",
                ["vay_ngan_han", "vay_dai_han", "tien_va_tuong_duong_tien", "dau_tu_tc_ngan_han"],
                [
                    "piv['tong_no_vay_dong'] = piv['vay_ngan_han'] + piv['vay_dai_han']",
                    "piv['no_vay_rong_dong'] = piv['tong_no_vay_dong'] - (piv['tien_va_tuong_duong_tien'] + piv['dau_tu_tc_ngan_han'])",
                ],
                ["ma", "nam", "tong_no_vay_dong", "tien_va_tuong_duong_tien_dong", "dau_tu_tc_ngan_han_dong", "no_vay_rong_dong"],
            ),
            (
                "EBIT và hệ số khả năng trả lãi (ICR)",
                "kha_nang_tra_lai_lan",
                ["loi_nhuan_truoc_thue", "chi_phi_lai_vay"],
                [
                    "piv['ebit_dong'] = piv['loi_nhuan_truoc_thue'] + piv['chi_phi_lai_vay']",
                    "piv['kha_nang_tra_lai_lan'] = piv.apply(lambda r: (r['ebit_dong'] / r['chi_phi_lai_vay']) if pd.notna(r.get('chi_phi_lai_vay')) and r['chi_phi_lai_vay'] > 0 else np.nan, axis=1)",
                ],
                ["ma", "nam", "ebit_dong", "chi_phi_lai_vay_dong", "kha_nang_tra_lai_lan"],
            ),
            (
                "EBITDA và biên EBITDA",
                "bien_ebitda_pct",
                ["loi_nhuan_truoc_thue", "chi_phi_lai_vay", "khau_hao_tscd", "doanh_thu_thuan"],
                [
                    "piv['ebit_dong'] = piv['loi_nhuan_truoc_thue'] + piv['chi_phi_lai_vay']",
                    "piv['ebitda_dong'] = piv['ebit_dong'] + piv['khau_hao_tscd']",
                    "piv['bien_ebitda_pct'] = piv.apply(lambda r: (r['ebitda_dong'] / r['doanh_thu_thuan'] * 100.0) if pd.notna(r.get('doanh_thu_thuan')) and r['doanh_thu_thuan'] > 0 else np.nan, axis=1)",
                ],
                ["ma", "nam", "ebit_dong", "ebitda_dong", "bien_ebitda_pct"],
            ),
            (
                "hệ số Nợ vay/EBITDA",
                "no_vay_tren_ebitda_lan",
                ["vay_ngan_han", "vay_dai_han", "loi_nhuan_truoc_thue", "chi_phi_lai_vay", "khau_hao_tscd"],
                [
                    "piv['tong_no_vay_dong'] = piv['vay_ngan_han'] + piv['vay_dai_han']",
                    "piv['ebitda_dong'] = piv['loi_nhuan_truoc_thue'] + piv['chi_phi_lai_vay'] + piv['khau_hao_tscd']",
                    "piv['no_vay_tren_ebitda_lan'] = piv.apply(lambda r: (r['tong_no_vay_dong'] / r['ebitda_dong']) if pd.notna(r.get('ebitda_dong')) and r['ebitda_dong'] > 0 else np.nan, axis=1)",
                ],
                ["ma", "nam", "tong_no_vay_dong", "ebitda_dong", "no_vay_tren_ebitda_lan"],
            ),
            (
                "dòng tiền tự do (FCF) và biên FCF",
                "bien_fcf_pct",
                ["tien_thuan_hdkd", "mua_sam_tscd", "doanh_thu_thuan"],
                [
                    "piv['dong_tien_tu_do_dong'] = piv['tien_thuan_hdkd'] + piv['mua_sam_tscd']",
                    "piv['bien_fcf_pct'] = piv.apply(lambda r: (r['dong_tien_tu_do_dong'] / r['doanh_thu_thuan'] * 100.0) if pd.notna(r.get('doanh_thu_thuan')) and r['doanh_thu_thuan'] > 0 else np.nan, axis=1)",
                ],
                ["ma", "nam", "tien_thuan_hdkd_dong", "mua_sam_tscd_dong", "dong_tien_tu_do_dong", "bien_fcf_pct"],
            ),
            (
                "vốn lưu động ròng (NWC)",
                "von_luu_dong_rong_dong",
                ["tai_san_ngan_han", "no_ngan_han"],
                ["piv['von_luu_dong_rong_dong'] = piv['tai_san_ngan_han'] - piv['no_ngan_han']"],
                ["ma", "nam", "tai_san_ngan_han_dong", "no_ngan_han_dong", "von_luu_dong_rong_dong"],
            ),
            (
                "thuế suất TNDN hiệu dụng",
                "thue_suat_hieu_dung_pct",
                ["loi_nhuan_truoc_thue", "loi_nhuan_sau_thue"],
                ["piv['thue_suat_hieu_dung_pct'] = piv.apply(lambda r: ((r['loi_nhuan_truoc_thue'] - r['loi_nhuan_sau_thue']) / r['loi_nhuan_truoc_thue'] * 100.0) if pd.notna(r.get('loi_nhuan_truoc_thue')) and r['loi_nhuan_truoc_thue'] > 0 else np.nan, axis=1)"],
                ["ma", "nam", "loi_nhuan_truoc_thue_dong", "loi_nhuan_sau_thue_dong", "thue_suat_hieu_dung_pct"],
            ),
        ]
        for desc, _main_col, needed, calc_lines, out_cols in v3_multi_specs:
            ren_dict = ", ".join(f"'{m}': '{m}_dong'" for m in needed)
            calc_block = "\n    ".join(calc_lines)
            for t in active_tickers:
                for y in VALID_YEARS:
                    q = f"Tính {desc} của {t} năm {y}."
                    code = (
                        "def solve(df):\n"
                        f"    sub = df[(df['ma'] == '{t}') & (df['nam'] == {y}) & (df['chi_tieu'].isin({needed}))]\n"
                        "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                        f"    {calc_block}\n"
                        f"    piv = piv.rename(columns={{{ren_dict}}})\n"
                        f"    return piv[{out_cols}]"
                    )
                    payload = _make_payload(q, q, "san_sang", don_vi="ty_dong", ma=[t], nam=[y], chi_tieu=needed, pandas_code=code)
                    pool.append(build_chatml_sample(build_user_prompt(q, [t], [], needed), payload, sample_id=f"vn_rat_v3_{len(pool):04d}", conversation_id=next_conv(), source="vn_bctc_v2", category="ratios_v2"))

    return _pick_unique(pool, quota_n, rng)


def _gen_filter_candidates(
    has_v2: bool,
    quota_n: int,
    rng: random.Random,
    next_conv,
    tickers: list[str] | tuple[str, ...] = VALID_TICKERS,
) -> list[dict[str, Any]]:
    """Nhóm 4: Lọc đa điều kiện & ngưỡng động trên 12+ mẫu sàng lọc tài chính."""
    pool: list[dict[str, Any]] = []
    all_ts = list(tickers)
    ts_repr = repr(all_ts)
    subsets = [all_ts]
    if len(all_ts) >= 4:
        subsets.extend([all_ts[:3], all_ts[1:4]])
    elif len(all_ts) >= 2:
        subsets.append(all_ts[:2])

    def _add(q: str, ma: list[str], nam: list[int], chi_tieu: list[str], code: str, don_vi: str = "ty_dong") -> None:
        payload = _make_payload(q, q, "san_sang", don_vi=don_vi, ma=ma, nam=nam, chi_tieu=chi_tieu, pandas_code=code)
        up = build_user_prompt(q, ma, [], chi_tieu)
        pool.append(build_chatml_sample(up, payload, sample_id=f"vn_flt_{len(pool):04d}", conversation_id=next_conv(), source="vn_bctc_v2", category="filter_multi"))

    # 1. LNST > 0 và CFO < 0 (hoặc CFO > 0)
    for y in VALID_YEARS:
        for idx_s, ts in enumerate(subsets):
            ts_str = ", ".join(ts)
            if idx_s == 0:
                q1 = f"Trong nhóm {ts_str} năm {y}, lọc doanh nghiệp có LNST dương nhưng dòng tiền hoạt động kinh doanh âm."
                c1 = (
                    "def solve(df):\n"
                    f"    sub = df[(df['ma'].isin({ts})) & (df['nam'] == {y}) & (df['chi_tieu'].isin(['loi_nhuan_sau_thue', 'tien_thuan_hdkd']))]\n"
                    "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                    "    res = piv[(piv['loi_nhuan_sau_thue'] > 0) & (piv['tien_thuan_hdkd'] < 0)].copy()\n"
                    "    return res.rename(columns={'loi_nhuan_sau_thue': 'loi_nhuan_sau_thue_dong', 'tien_thuan_hdkd': 'tien_thuan_hdkd_dong'})[['ma', 'nam', 'loi_nhuan_sau_thue_dong', 'tien_thuan_hdkd_dong']].reset_index(drop=True)"
                )
                _add(q1, ts, [y], ["loi_nhuan_sau_thue", "tien_thuan_hdkd"], c1)
            q2 = f"Tìm các mã trong {ts_str} có đồng thời lợi nhuận sau thuế dương và dòng tiền kinh doanh dương năm {y}."
            c2 = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'].isin({ts})) & (df['nam'] == {y}) & (df['chi_tieu'].isin(['loi_nhuan_sau_thue', 'tien_thuan_hdkd']))]\n"
                "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                "    res = piv[(piv['loi_nhuan_sau_thue'] > 0) & (piv['tien_thuan_hdkd'] > 0)].copy()\n"
                "    return res.rename(columns={'loi_nhuan_sau_thue': 'loi_nhuan_sau_thue_dong', 'tien_thuan_hdkd': 'tien_thuan_hdkd_dong'})[['ma', 'nam', 'loi_nhuan_sau_thue_dong', 'tien_thuan_hdkd_dong']].reset_index(drop=True)"
            )
            _add(q2, ts, [y], ["loi_nhuan_sau_thue", "tien_thuan_hdkd"], c2)

    # 2. Doanh thu tăng YoY & biên lãi gộp giảm (và biến thể: cả DTT và LNST tăng / DTT tăng nhưng LNST giảm)
    for y_base, y_after in ((2023, 2024), (2024, 2025), (2023, 2025)):
        q_mg = f"Lọc các doanh nghiệp có doanh thu thuần tăng năm {y_after} so với {y_base} nhưng biên lợi nhuận gộp thu hẹp."
        c_mg = (
            "def solve(df):\n"
            f"    sub = df[(df['ma'].isin({ts_repr})) & (df['nam'].isin([{y_base}, {y_after}])) & (df['chi_tieu'].isin(['doanh_thu_thuan', 'loi_nhuan_gop']))]\n"
            "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
            "    piv['bien_pct'] = piv.apply(lambda r: (r['loi_nhuan_gop'] / r['doanh_thu_thuan'] * 100.0) if r['doanh_thu_thuan'] > 0 else np.nan, axis=1)\n"
            f"    g = piv[piv['nam'] == {y_base}].set_index('ma')\n"
            f"    s = piv[piv['nam'] == {y_after}].set_index('ma')\n"
            "    joined = g.join(s, lsuffix='_goc', rsuffix='_sau', how='inner').reset_index()\n"
            "    joined['chenh_bien_diem_pct'] = joined['bien_pct_sau'] - joined['bien_pct_goc']\n"
            "    res = joined[(joined['doanh_thu_thuan_sau'] > joined['doanh_thu_thuan_goc']) & (joined['bien_pct_sau'] < joined['bien_pct_goc'])].copy()\n"
            f"    res['nam_goc'] = {y_base}\n"
            f"    res['nam'] = {y_after}\n"
            "    return res.rename(columns={'doanh_thu_thuan_goc': 'doanh_thu_goc_dong', 'doanh_thu_thuan_sau': 'doanh_thu_sau_dong', 'bien_pct_goc': 'bien_goc_pct', 'bien_pct_sau': 'bien_sau_pct'})[['ma', 'nam_goc', 'nam', 'doanh_thu_goc_dong', 'doanh_thu_sau_dong', 'bien_goc_pct', 'bien_sau_pct', 'chenh_bien_diem_pct']].reset_index(drop=True)"
        )
        _add(q_mg, all_ts, [y_base, y_after], ["doanh_thu_thuan", "loi_nhuan_gop"], c_mg)

        for rev_thr, ni_thr in ((0, 0), (5, 5), (10, 10), (15, 15), (10, 20)):
            q_gr = f"Tìm mã có doanh thu thuần tăng trên {rev_thr}% và lợi nhuận sau thuế tăng trên {ni_thr}% trong giai đoạn {y_base}–{y_after}."
            c_gr = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'].isin({ts_repr})) & (df['nam'].isin([{y_base}, {y_after}])) & (df['chi_tieu'].isin(['doanh_thu_thuan', 'loi_nhuan_sau_thue']))]\n"
                "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                f"    g = piv[piv['nam'] == {y_base}].set_index('ma')\n"
                f"    s = piv[piv['nam'] == {y_after}].set_index('ma')\n"
                "    j = g.join(s, lsuffix='_goc', rsuffix='_sau', how='inner').reset_index()\n"
                "    j['tang_dtt_pct'] = j.apply(lambda r: ((r['doanh_thu_thuan_sau'] - r['doanh_thu_thuan_goc']) / r['doanh_thu_thuan_goc'] * 100.0) if r['doanh_thu_thuan_goc'] > 0 else np.nan, axis=1)\n"
                "    j['tang_lnst_pct'] = j.apply(lambda r: ((r['loi_nhuan_sau_thue_sau'] - r['loi_nhuan_sau_thue_goc']) / r['loi_nhuan_sau_thue_goc'] * 100.0) if r['loi_nhuan_sau_thue_goc'] > 0 else np.nan, axis=1)\n"
                f"    res = j[(j['tang_dtt_pct'] > {rev_thr}) & (j['tang_lnst_pct'] > {ni_thr})].copy()\n"
                f"    res['nam_goc'] = {y_base}\n"
                f"    res['nam'] = {y_after}\n"
                "    return res[['ma', 'nam_goc', 'nam', 'tang_dtt_pct', 'tang_lnst_pct']].reset_index(drop=True)"
            )
            _add(q_gr, all_ts, [y_base, y_after], ["doanh_thu_thuan", "loi_nhuan_sau_thue"], c_gr)

    # 3. Các ngưỡng động kết hợp trên doanh thu, LNST, biên, CFO/LNST (hỗ trợ cả v1 lẫn v2)
    for y in VALID_YEARS:
        for dtt_ty, lnst_ty in ((10000, 200), (20000, 300), (30000, 500), (50000, 1000), (100000, 2000)):
            q_scale = f"Lọc các doanh nghiệp có doanh thu thuần vượt {dtt_ty:,} tỷ đồng và LNST trên {lnst_ty:,} tỷ đồng trong năm {y}."
            dtt_dong = dtt_ty * 1_000_000_000
            lnst_dong = lnst_ty * 1_000_000_000
            c_scale = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'].isin({ts_repr})) & (df['nam'] == {y}) & (df['chi_tieu'].isin(['doanh_thu_thuan', 'loi_nhuan_sau_thue']))]\n"
                "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                f"    res = piv[(piv['doanh_thu_thuan'] > {dtt_dong}) & (piv['loi_nhuan_sau_thue'] > {lnst_dong})].copy()\n"
                "    return res.rename(columns={'doanh_thu_thuan': 'doanh_thu_thuan_dong', 'loi_nhuan_sau_thue': 'loi_nhuan_sau_thue_dong'})[['ma', 'nam', 'doanh_thu_thuan_dong', 'loi_nhuan_sau_thue_dong']].reset_index(drop=True)"
            )
            _add(q_scale, all_ts, [y], ["doanh_thu_thuan", "loi_nhuan_sau_thue"], c_scale)

        for gm_thr, nm_thr in ((10, 1), (15, 2), (15, 3), (18, 4), (20, 5)):
            q_m = f"Tìm công ty đạt biên lãi gộp lớn hơn {gm_thr}% và biên LNST lớn hơn {nm_thr}% trong năm {y}."
            c_m = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'].isin({ts_repr})) & (df['nam'] == {y}) & (df['chi_tieu'].isin(['doanh_thu_thuan', 'loi_nhuan_gop', 'loi_nhuan_sau_thue']))]\n"
                "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                "    piv['bien_lai_gop_pct'] = piv.apply(lambda r: (r['loi_nhuan_gop'] / r['doanh_thu_thuan'] * 100.0) if r['doanh_thu_thuan'] > 0 else np.nan, axis=1)\n"
                "    piv['bien_lnst_pct'] = piv.apply(lambda r: (r['loi_nhuan_sau_thue'] / r['doanh_thu_thuan'] * 100.0) if r['doanh_thu_thuan'] > 0 else np.nan, axis=1)\n"
                f"    res = piv[(piv['bien_lai_gop_pct'] > {gm_thr}) & (piv['bien_lnst_pct'] > {nm_thr})].copy()\n"
                "    return res[['ma', 'nam', 'bien_lai_gop_pct', 'bien_lnst_pct']].reset_index(drop=True)"
            )
            _add(q_m, all_ts, [y], ["doanh_thu_thuan", "loi_nhuan_gop", "loi_nhuan_sau_thue"], c_m)

        for cfo_thr in (0.8, 1.0, 1.2, 1.5):
            q_qoe = f"Lọc mã có lợi nhuận sau thuế dương và tỷ lệ CFO/LNST vượt {cfo_thr} lần trong năm {y}."
            c_qoe = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'].isin({ts_repr})) & (df['nam'] == {y}) & (df['chi_tieu'].isin(['tien_thuan_hdkd', 'loi_nhuan_sau_thue']))]\n"
                "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                "    piv['cfo_tren_lnst_lan'] = piv.apply(lambda r: (r['tien_thuan_hdkd'] / r['loi_nhuan_sau_thue']) if r['loi_nhuan_sau_thue'] > 0 else np.nan, axis=1)\n"
                f"    res = piv[(piv['loi_nhuan_sau_thue'] > 0) & (piv['cfo_tren_lnst_lan'] > {cfo_thr})].copy()\n"
                "    return res[['ma', 'nam', 'cfo_tren_lnst_lan']].reset_index(drop=True)"
            )
            _add(q_qoe, all_ts, [y], ["tien_thuan_hdkd", "loi_nhuan_sau_thue"], c_qoe)

    # 4. Các mẫu lọc đặc trưng v2 (ROE, ROA, Nợ/VCSH, Tồn kho/TTS, Tổng tài sản)
    if has_v2:
        for y in VALID_YEARS:
            for roe_thr in (8, 10, 12, 15, 18, 20, 25):
                q_r = f"Tìm doanh nghiệp có ROE trên {roe_thr}% và dòng tiền từ hoạt động kinh doanh dương năm {y}."
                c_r = (
                    "def solve(df):\n"
                    f"    sub = df[(df['ma'].isin({ts_repr})) & (df['nam'] == {y}) & (df['chi_tieu'].isin(['loi_nhuan_sau_thue', 'von_chu_so_huu', 'tien_thuan_hdkd']))]\n"
                    "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                    "    piv['roe_pct'] = piv.apply(lambda r: (r['loi_nhuan_sau_thue'] / r['von_chu_so_huu'] * 100.0) if r['von_chu_so_huu'] > 0 else np.nan, axis=1)\n"
                    f"    res = piv[(piv['roe_pct'] > {roe_thr}) & (piv['tien_thuan_hdkd'] > 0)].copy()\n"
                    "    return res.rename(columns={'tien_thuan_hdkd': 'tien_thuan_hdkd_dong'})[['ma', 'nam', 'roe_pct', 'tien_thuan_hdkd_dong']].reset_index(drop=True)"
                )
                _add(q_r, all_ts, [y], ["loi_nhuan_sau_thue", "von_chu_so_huu", "tien_thuan_hdkd"], c_r)

            for roe_thr, roa_thr in ((10, 4), (12, 5), (15, 6), (18, 8), (20, 10)):
                q_rr = f"Lọc công ty vừa có ROE lớn hơn {roe_thr}% vừa có ROA lớn hơn {roa_thr}% trong năm {y}."
                c_rr = (
                    "def solve(df):\n"
                    f"    sub = df[(df['ma'].isin({ts_repr})) & (df['nam'] == {y}) & (df['chi_tieu'].isin(['loi_nhuan_sau_thue', 'von_chu_so_huu', 'tong_tai_san']))]\n"
                    "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                    "    piv['roe_pct'] = piv.apply(lambda r: (r['loi_nhuan_sau_thue'] / r['von_chu_so_huu'] * 100.0) if r['von_chu_so_huu'] > 0 else np.nan, axis=1)\n"
                    "    piv['roa_pct'] = piv.apply(lambda r: (r['loi_nhuan_sau_thue'] / r['tong_tai_san'] * 100.0) if r['tong_tai_san'] > 0 else np.nan, axis=1)\n"
                    f"    res = piv[(piv['roe_pct'] > {roe_thr}) & (piv['roa_pct'] > {roa_thr})].copy()\n"
                    "    return res[['ma', 'nam', 'roe_pct', 'roa_pct']].reset_index(drop=True)"
                )
                _add(q_rr, all_ts, [y], ["loi_nhuan_sau_thue", "von_chu_so_huu", "tong_tai_san"], c_rr)

            for roe_thr, de_thr in ((10, 2.5), (12, 2.0), (15, 1.5), (18, 1.2), (20, 1.0)):
                q_safe = f"Tìm mã có ROE vượt {roe_thr}% đồng thời giữ hệ số Nợ/VCSH dưới {de_thr} lần năm {y}."
                c_safe = (
                    "def solve(df):\n"
                    f"    sub = df[(df['ma'].isin({ts_repr})) & (df['nam'] == {y}) & (df['chi_tieu'].isin(['loi_nhuan_sau_thue', 'no_phai_tra', 'von_chu_so_huu']))]\n"
                    "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                    "    piv['roe_pct'] = piv.apply(lambda r: (r['loi_nhuan_sau_thue'] / r['von_chu_so_huu'] * 100.0) if r['von_chu_so_huu'] > 0 else np.nan, axis=1)\n"
                    "    piv['no_tren_vcsh_lan'] = piv.apply(lambda r: (r['no_phai_tra'] / r['von_chu_so_huu']) if r['von_chu_so_huu'] > 0 else np.nan, axis=1)\n"
                    f"    res = piv[(piv['roe_pct'] > {roe_thr}) & (piv['no_tren_vcsh_lan'] < {de_thr})].copy()\n"
                    "    return res[['ma', 'nam', 'roe_pct', 'no_tren_vcsh_lan']].reset_index(drop=True)"
                )
                _add(q_safe, all_ts, [y], ["loi_nhuan_sau_thue", "no_phai_tra", "von_chu_so_huu"], c_safe)

            for de_thr in (0.5, 0.8, 1.0, 1.5, 2.0, 2.5, 3.0):
                op, desc = (">", "vượt quá") if de_thr >= 1.5 else ("<", "thấp hơn")
                q_de = f"Mã nào trong danh mục có hệ số Nợ phải trả trên VCSH {desc} {de_thr} lần trong năm {y}?"
                c_de = (
                    "def solve(df):\n"
                    f"    sub = df[(df['ma'].isin({ts_repr})) & (df['nam'] == {y}) & (df['chi_tieu'].isin(['no_phai_tra', 'von_chu_so_huu']))]\n"
                    "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                    "    piv['no_tren_vcsh_lan'] = piv.apply(lambda r: (r['no_phai_tra'] / r['von_chu_so_huu']) if r['von_chu_so_huu'] > 0 else np.nan, axis=1)\n"
                    f"    res = piv[piv['no_tren_vcsh_lan'] {op} {de_thr}].copy()\n"
                    "    return res.rename(columns={'no_phai_tra': 'no_phai_tra_dong', 'von_chu_so_huu': 'von_chu_so_huu_dong'})[['ma', 'nam', 'no_phai_tra_dong', 'von_chu_so_huu_dong', 'no_tren_vcsh_lan']].reset_index(drop=True)"
                )
                _add(q_de, all_ts, [y], ["no_phai_tra", "von_chu_so_huu"], c_de)

            for inv_thr in (15, 20, 25, 30, 35, 40, 50):
                q_inv = f"Lọc công ty có tỷ trọng hàng tồn kho trên tổng tài sản lớn hơn {inv_thr}% năm {y}."
                c_inv = (
                    "def solve(df):\n"
                    f"    sub = df[(df['ma'].isin({ts_repr})) & (df['nam'] == {y}) & (df['chi_tieu'].isin(['hang_ton_kho', 'tong_tai_san']))]\n"
                    "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                    "    piv['ton_kho_tren_tts_pct'] = piv.apply(lambda r: (r['hang_ton_kho'] / r['tong_tai_san'] * 100.0) if r['tong_tai_san'] > 0 else np.nan, axis=1)\n"
                    f"    res = piv[piv['ton_kho_tren_tts_pct'] > {inv_thr}].copy()\n"
                    "    return res.rename(columns={'hang_ton_kho': 'hang_ton_kho_dong', 'tong_tai_san': 'tong_tai_san_dong'})[['ma', 'nam', 'hang_ton_kho_dong', 'tong_tai_san_dong', 'ton_kho_tren_tts_pct']].reset_index(drop=True)"
                )
                _add(q_inv, all_ts, [y], ["hang_ton_kho", "tong_tai_san"], c_inv)

    return _pick_unique(pool, quota_n, rng)


def _gen_multiturn_candidates(
    metrics_pool: list[str],
    has_v2: bool,
    quota_n: int,
    rng: random.Random,
    next_conv,
    df: pd.DataFrame | None,
    tickers: list[str] | tuple[str, ...] = VALID_TICKERS,
) -> list[dict[str, Any]]:
    """Nhóm 5: Hội thoại đa lượt 2–4 lượt kiểu ConvFinQA (6 kịch bản đa dạng, giữ nguyên chuỗi hội thoại)."""
    active_tickers = list(tickers)
    n_ts = len(active_tickers)
    ts_str = ", ".join(active_tickers)
    ts_repr = repr(active_tickers)
    convs: list[list[dict[str, Any]]] = []
    target_convs = max(4, quota_n // 3)
    pairs = _build_ticker_pairs(active_tickers, limit=8)

    # Kịch bản A: Tra cứu 1 mã -> đổi năm -> hỏi thêm chỉ tiêu/tỷ số cho "mã đó"
    for idx, t in enumerate(active_tickers):
        for y1, y2 in ((2025, 2024), (2024, 2023), (2023, 2025)):
            m1 = metrics_pool[idx % 4]
            cid = next_conv()
            turns: list[dict[str, Any]] = []
            m1_lbl = _METRIC_PHRASES[m1][0]
            q1 = f"Phân tích bước đầu về {m1_lbl} của {t} trong năm {y1} (đơn vị tỷ đồng)."
            c1 = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'] == '{t}') & (df['nam'] == {y1}) & (df['chi_tieu'] == '{m1}')].copy()\n"
                f"    return sub[['ma', 'nam', 'gia_tri_dong']].rename(columns={{'gia_tri_dong': '{m1}_dong'}}).reset_index(drop=True)"
            )
            p1 = _make_payload(q1, q1, "san_sang", don_vi="ty_dong", ma=[t], nam=[y1], chi_tieu=[m1], pandas_code=c1)
            turns.append(build_chatml_sample(build_user_prompt(q1, [t], [], [m1]), p1, sample_id=f"{cid}_t1", conversation_id=cid, source="vn_bctc_v2", category="multiturn", turn_index=1))
            h1 = [{"cau_hoi_viet_lai": q1, "ma_da_xet": [t], "ma_ket_qua": [t], "nam": [y1], "chi_tieu": [m1], "tom_tat_bang": f"Đã trả {m1} của {t} năm {y1}."}]

            q2 = f"Còn năm {y2} của mã đó thì sao?"
            rw2 = f"Cho biết {m1_lbl} của {t} trong năm {y2} (tỷ đồng)."
            c2 = c1.replace(f"== {y1}", f"== {y2}")
            p2 = _make_payload(q2, rw2, "san_sang", don_vi="ty_dong", ma=[t], nam=[y2], chi_tieu=[m1], pandas_code=c2)
            turns.append(build_chatml_sample(build_user_prompt(q2, [t], h1, [m1]), p2, sample_id=f"{cid}_t2", conversation_id=cid, source="vn_bctc_v2", category="multiturn", turn_index=2))
            h2 = h1 + [{"cau_hoi_viet_lai": rw2, "ma_da_xet": [t], "ma_ket_qua": [t], "nam": [y2], "chi_tieu": [m1], "tom_tat_bang": f"Đã trả {m1} của {t} năm {y2}."}]

            if has_v2 and (idx + y1) % 2 == 0:
                q3 = "Tính luôn ROE của doanh nghiệp đó trong năm vừa hỏi."
                rw3 = f"Tính ROE của {t} trong năm {y2}."
                c3 = (
                    "def solve(df):\n"
                    f"    sub = df[(df['ma'] == '{t}') & (df['nam'] == {y2}) & (df['chi_tieu'].isin(['loi_nhuan_sau_thue', 'von_chu_so_huu']))]\n"
                    "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                    "    piv['roe_pct'] = piv.apply(lambda r: (r['loi_nhuan_sau_thue'] / r['von_chu_so_huu'] * 100.0) if pd.notna(r.get('von_chu_so_huu')) and r['von_chu_so_huu'] > 0 else np.nan, axis=1)\n"
                    "    return piv.rename(columns={'loi_nhuan_sau_thue': 'loi_nhuan_sau_thue_dong', 'von_chu_so_huu': 'von_chu_so_huu_dong'})[['ma', 'nam', 'loi_nhuan_sau_thue_dong', 'von_chu_so_huu_dong', 'roe_pct']]"
                )
                p3 = _make_payload(q3, rw3, "san_sang", don_vi="ty_dong", ma=[t], nam=[y2], chi_tieu=["loi_nhuan_sau_thue", "von_chu_so_huu"], pandas_code=c3)
                u3 = build_user_prompt(q3, [t], h2, ["loi_nhuan_sau_thue", "von_chu_so_huu"])
            else:
                q3 = "Vậy biên lợi nhuận gộp của mã đó năm vừa rồi là bao nhiêu?"
                rw3 = f"Tính biên lợi nhuận gộp của {t} năm {y2}."
                c3 = (
                    "def solve(df):\n"
                    f"    sub = df[(df['ma'] == '{t}') & (df['nam'] == {y2}) & (df['chi_tieu'].isin(['loi_nhuan_gop', 'doanh_thu_thuan']))]\n"
                    "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                    "    piv['bien_lai_gop_pct'] = piv.apply(lambda r: (r['loi_nhuan_gop'] / r['doanh_thu_thuan'] * 100.0) if pd.notna(r.get('doanh_thu_thuan')) and r['doanh_thu_thuan'] > 0 else np.nan, axis=1)\n"
                    "    return piv.rename(columns={'loi_nhuan_gop': 'loi_nhuan_gop_dong', 'doanh_thu_thuan': 'doanh_thu_thuan_dong'})[['ma', 'nam', 'loi_nhuan_gop_dong', 'doanh_thu_thuan_dong', 'bien_lai_gop_pct']]"
                )
                p3 = _make_payload(q3, rw3, "san_sang", don_vi="ty_dong", ma=[t], nam=[y2], chi_tieu=["loi_nhuan_gop", "doanh_thu_thuan"], pandas_code=c3)
                u3 = build_user_prompt(q3, [t], h2, ["loi_nhuan_gop", "doanh_thu_thuan"])
            turns.append(build_chatml_sample(u3, p3, sample_id=f"{cid}_t3", conversation_id=cid, source="vn_bctc_v2", category="multiturn", turn_index=3))
            convs.append(turns)

    # Kịch bản B: Xếp hạng 2–3 mã -> đổi năm -> hỏi v2/v1 của "mã đứng đầu vừa rồi" (lấy winner thật từ df)
    for p_idx, (t1, t2) in enumerate(pairs):
        for y1, y2 in ((2025, 2024), (2024, 2023)):
            ts = [t1, t2]
            m_rank = "doanh_thu_thuan" if p_idx % 2 == 0 else "loi_nhuan_sau_thue"
            m_lbl = _METRIC_PHRASES[m_rank][0]
            lead1 = _top_ticker_from_df(df, ts, y1, m_rank)
            lead2 = _top_ticker_from_df(df, ts, y2, m_rank)
            cid = next_conv()
            turns = []

            q1 = f"Bắt đầu từ bảng xếp hạng {m_lbl} năm {y1} giữa hai mã {t1} và {t2}."
            c1 = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'].isin({ts})) & (df['nam'] == {y1}) & (df['chi_tieu'] == '{m_rank}')].copy()\n"
                "    sub['hang'] = sub['gia_tri_dong'].rank(method='min', ascending=False).astype(int)\n"
                f"    return sub.sort_values(['hang', 'ma'])[['ma', 'nam', 'gia_tri_dong', 'hang']].rename(columns={{'gia_tri_dong': '{m_rank}_dong'}}).reset_index(drop=True)"
            )
            p1 = _make_payload(q1, q1, "san_sang", don_vi="ty_dong", ma=ts, nam=[y1], chi_tieu=[m_rank], pandas_code=c1)
            turns.append(build_chatml_sample(build_user_prompt(q1, ts, [], [m_rank]), p1, sample_id=f"{cid}_t1", conversation_id=cid, source="vn_bctc_v2", category="multiturn", turn_index=1))
            h1 = [{"cau_hoi_viet_lai": q1, "ma_da_xet": ts, "ma_ket_qua": [lead1], "nam": [y1], "chi_tieu": [m_rank], "tom_tat_bang": f"{lead1} đứng hạng 1."}]

            q2 = f"Thế năm {y2} xếp hạng thế nào?" if p_idx % 2 == 0 else f"Chuyển sang năm {y2} giúp tôi."
            rw2 = f"Trong {t1} và {t2} năm {y2}, xếp hạng theo {m_lbl} từ cao xuống thấp."
            c2 = c1.replace(f"== {y1}", f"== {y2}")
            p2 = _make_payload(q2, rw2, "san_sang", don_vi="ty_dong", ma=ts, nam=[y2], chi_tieu=[m_rank], pandas_code=c2)
            turns.append(build_chatml_sample(build_user_prompt(q2, ts, h1, [m_rank]), p2, sample_id=f"{cid}_t2", conversation_id=cid, source="vn_bctc_v2", category="multiturn", turn_index=2))
            h2 = h1 + [{"cau_hoi_viet_lai": rw2, "ma_da_xet": ts, "ma_ket_qua": [lead2], "nam": [y2], "chi_tieu": [m_rank], "tom_tat_bang": f"{lead2} dẫn đầu năm {y2}."}]

            if has_v2:
                q3 = "Hệ số Nợ/VCSH của mã đứng đầu vừa rồi năm đó là bao nhiêu?"
                rw3 = f"Hệ số Nợ/VCSH của {lead2} trong năm {y2} là bao nhiêu?"
                c3 = (
                    "def solve(df):\n"
                    f"    sub = df[(df['ma'] == '{lead2}') & (df['nam'] == {y2}) & (df['chi_tieu'].isin(['no_phai_tra', 'von_chu_so_huu']))]\n"
                    "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                    "    piv['no_tren_vcsh_lan'] = piv.apply(lambda r: (r['no_phai_tra'] / r['von_chu_so_huu']) if pd.notna(r.get('von_chu_so_huu')) and r['von_chu_so_huu'] > 0 else np.nan, axis=1)\n"
                    "    return piv.rename(columns={'no_phai_tra': 'no_phai_tra_dong', 'von_chu_so_huu': 'von_chu_so_huu_dong'})[['ma', 'nam', 'no_phai_tra_dong', 'von_chu_so_huu_dong', 'no_tren_vcsh_lan']]"
                )
                p3 = _make_payload(q3, rw3, "san_sang", don_vi="ty_dong", ma=[lead2], nam=[y2], chi_tieu=["no_phai_tra", "von_chu_so_huu"], pandas_code=c3)
                u3 = build_user_prompt(q3, ts, h2, ["no_phai_tra", "von_chu_so_huu"])
            else:
                q3 = "Dòng tiền kinh doanh của mã đứng đầu vừa rồi năm đó đạt bao nhiêu?"
                rw3 = f"Tiền thuần từ hoạt động kinh doanh của {lead2} năm {y2} là bao nhiêu?"
                c3 = (
                    "def solve(df):\n"
                    f"    sub = df[(df['ma'] == '{lead2}') & (df['nam'] == {y2}) & (df['chi_tieu'] == 'tien_thuan_hdkd')].copy()\n"
                    "    return sub[['ma', 'nam', 'gia_tri_dong']].rename(columns={'gia_tri_dong': 'tien_thuan_hdkd_dong'}).reset_index(drop=True)"
                )
                p3 = _make_payload(q3, rw3, "san_sang", don_vi="ty_dong", ma=[lead2], nam=[y2], chi_tieu=["tien_thuan_hdkd"], pandas_code=c3)
                u3 = build_user_prompt(q3, ts, h2, ["tien_thuan_hdkd"])
            turns.append(build_chatml_sample(u3, p3, sample_id=f"{cid}_t3", conversation_id=cid, source="vn_bctc_v2", category="multiturn", turn_index=3))
            convs.append(turns)

    # Kịch bản C: So sánh 2 mã -> thêm mã thứ 3 -> đổi đơn vị sang triệu đồng / đổi chỉ tiêu
    for p_idx, (t1, t2) in enumerate(pairs[:4]):
        others = [x for x in active_tickers if x not in (t1, t2)]
        if not others:
            continue
        t3 = others[0]
        for y in (2024, 2025):
            m = metrics_pool[p_idx % len(metrics_pool)]
            m_lbl = _METRIC_PHRASES[m][0]
            cid = next_conv()
            turns = []

            q1 = f"Mở bảng đối chiếu {m_lbl} của {t1} với {t2} trong năm {y}."
            c1 = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'].isin(['{t1}', '{t2}'])) & (df['nam'] == {y}) & (df['chi_tieu'] == '{m}')].copy()\n"
                "    sub['hang'] = sub['gia_tri_dong'].rank(method='min', ascending=False).astype(int)\n"
                f"    return sub.sort_values(['hang', 'ma'])[['ma', 'nam', 'gia_tri_dong', 'hang']].rename(columns={{'gia_tri_dong': '{m}_dong'}}).reset_index(drop=True)"
            )
            p1 = _make_payload(q1, q1, "san_sang", don_vi="ty_dong", ma=[t1, t2], nam=[y], chi_tieu=[m], pandas_code=c1)
            turns.append(build_chatml_sample(build_user_prompt(q1, [t1, t2], [], [m]), p1, sample_id=f"{cid}_t1", conversation_id=cid, source="vn_bctc_v2", category="multiturn", turn_index=1))
            h1 = [{"cau_hoi_viet_lai": q1, "ma_da_xet": [t1, t2], "ma_ket_qua": [t1, t2], "nam": [y], "chi_tieu": [m], "tom_tat_bang": f"Bảng xếp hạng {t1}, {t2}."}]

            expanded = [t1, t2, t3]
            q2 = f"Thêm {t3} vào bảng so sánh vừa rồi."
            rw2 = f"So sánh {m_lbl} của {t1}, {t2} và {t3} trong năm {y}."
            c2 = c1.replace(str([t1, t2]), str(expanded))
            p2 = _make_payload(q2, rw2, "san_sang", don_vi="ty_dong", ma=expanded, nam=[y], chi_tieu=[m], pandas_code=c2)
            turns.append(build_chatml_sample(build_user_prompt(q2, expanded, h1, [m]), p2, sample_id=f"{cid}_t2", conversation_id=cid, source="vn_bctc_v2", category="multiturn", turn_index=2))
            h2 = h1 + [{"cau_hoi_viet_lai": rw2, "ma_da_xet": expanded, "ma_ket_qua": expanded, "nam": [y], "chi_tieu": [m], "tom_tat_bang": f"Đã thêm {t3} vào bảng."}]

            q3 = "Đổi bảng trên sang đơn vị triệu đồng giúp tôi."
            rw3 = f"So sánh {m_lbl} của {t1}, {t2} và {t3} trong năm {y} theo đơn vị triệu đồng."
            p3 = _make_payload(q3, rw3, "san_sang", don_vi="trieu_dong", ma=expanded, nam=[y], chi_tieu=[m], pandas_code=c2)
            turns.append(build_chatml_sample(build_user_prompt(q3, expanded, h2, [m]), p3, sample_id=f"{cid}_t3", conversation_id=cid, source="vn_bctc_v2", category="multiturn", turn_index=3))
            convs.append(turns)

    # Kịch bản D: Hội thoại có lượt 3 chạm ngưỡng Abstention (`ngoai_pham_vi` / `can_hoi_lai`)
    for idx, t in enumerate(active_tickers):
        for y1, y2 in ((2025, 2024), (2024, 2023)):
            cid = next_conv()
            turns = []
            q1 = f"Khởi tạo bảng theo dõi doanh thu thuần và LNST năm {y1} cho {t}."
            c1 = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'] == '{t}') & (df['nam'] == {y1}) & (df['chi_tieu'].isin(['doanh_thu_thuan', 'loi_nhuan_sau_thue']))]\n"
                "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                "    return piv.rename(columns={'doanh_thu_thuan': 'doanh_thu_thuan_dong', 'loi_nhuan_sau_thue': 'loi_nhuan_sau_thue_dong'})[['ma', 'nam', 'doanh_thu_thuan_dong', 'loi_nhuan_sau_thue_dong']]"
            )
            p1 = _make_payload(q1, q1, "san_sang", don_vi="ty_dong", ma=[t], nam=[y1], chi_tieu=["doanh_thu_thuan", "loi_nhuan_sau_thue"], pandas_code=c1)
            turns.append(build_chatml_sample(build_user_prompt(q1, [t], [], ["doanh_thu_thuan", "loi_nhuan_sau_thue"]), p1, sample_id=f"{cid}_t1", conversation_id=cid, source="vn_bctc_v2", category="multiturn", turn_index=1))
            h1 = [{"cau_hoi_viet_lai": q1, "ma_da_xet": [t], "ma_ket_qua": [t], "nam": [y1], "chi_tieu": ["doanh_thu_thuan", "loi_nhuan_sau_thue"], "tom_tat_bang": f"DTT và LNST của {t} năm {y1}."}]

            q2 = f"Kiểm tra lại 2 chỉ tiêu đó cho năm {y2}."
            rw2 = f"Xem doanh thu thuần và LNST của {t} năm {y2}."
            c2 = c1.replace(f"== {y1}", f"== {y2}")
            p2 = _make_payload(q2, rw2, "san_sang", don_vi="ty_dong", ma=[t], nam=[y2], chi_tieu=["doanh_thu_thuan", "loi_nhuan_sau_thue"], pandas_code=c2)
            turns.append(build_chatml_sample(build_user_prompt(q2, [t], h1, ["doanh_thu_thuan", "loi_nhuan_sau_thue"]), p2, sample_id=f"{cid}_t2", conversation_id=cid, source="vn_bctc_v2", category="multiturn", turn_index=2))
            h2 = h1 + [{"cau_hoi_viet_lai": rw2, "ma_da_xet": [t], "ma_ket_qua": [t], "nam": [y2], "chi_tieu": ["doanh_thu_thuan", "loi_nhuan_sau_thue"], "tom_tat_bang": f"DTT và LNST của {t} năm {y2}."}]

            if idx % 2 == 0:
                q3 = "Còn chỉ số P/E và EPS của mã đó năm vừa rồi thì sao?"
                rw3 = f"Chỉ số P/E và EPS của {t} năm {y2} là bao nhiêu?"
                p3 = _make_payload(q3, rw3, "ngoai_pham_vi", don_vi="ty_dong", ma=[], nam=[], chi_tieu=[], pandas_code=None, truong_can_lam_ro=[], thong_diep="Hệ thống chỉ hỗ trợ BCTC hợp nhất năm trên 19 chỉ tiêu TT200; không hỗ trợ chỉ số thị trường như P/E hay EPS.")
            else:
                q3 = "Vậy có nên mua cổ phiếu mã đó không?"
                rw3 = f"Có nên mua cổ phiếu {t} không?"
                p3 = _make_payload(q3, rw3, "ngoai_pham_vi", don_vi="ty_dong", ma=[], nam=[], chi_tieu=[], pandas_code=None, truong_can_lam_ro=[], thong_diep="Hệ thống chỉ tính toán số liệu lịch sử đã kiểm toán và không đưa ra khuyến nghị đầu tư.")
            turns.append(build_chatml_sample(build_user_prompt(q3, [t], h2, []), p3, sample_id=f"{cid}_t3", conversation_id=cid, source="vn_bctc_v2", category="multiturn", turn_index=3))
            convs.append(turns)

    # Kịch bản E: Sàng lọc nhóm mã -> kiểm tra lại ở năm khác -> tra cứu biên lợi nhuận của nhóm
    for y1, y2 in ((2025, 2024), (2024, 2023), (2023, 2025)):
        for k_thr, m_focus in ((0, "doanh_thu_thuan"), (100, "loi_nhuan_gop")):
            all_ts = list(active_tickers)
            sample_kq = all_ts[:3] if len(all_ts) >= 3 else list(all_ts)
            cid = next_conv()
            turns = []
            q1 = f"Sàng lọc trong {n_ts} mã ({ts_str}) năm {y1} những công ty có LNST và CFO đều dương." if k_thr == 0 else f"Rà soát các mã ({ts_str}) năm {y1} đạt dòng tiền HĐKD dương và doanh thu thuần trên {k_thr} tỷ đồng."
            thr_dong = k_thr * 1_000_000_000
            if k_thr == 0:
                c1 = (
                    "def solve(df):\n"
                    f"    sub = df[(df['ma'].isin({ts_repr})) & (df['nam'] == {y1}) & (df['chi_tieu'].isin(['loi_nhuan_sau_thue', 'tien_thuan_hdkd']))]\n"
                    "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                    "    res = piv[(piv['loi_nhuan_sau_thue'] > 0) & (piv['tien_thuan_hdkd'] > 0)].copy()\n"
                    "    return res.rename(columns={'loi_nhuan_sau_thue': 'loi_nhuan_sau_thue_dong', 'tien_thuan_hdkd': 'tien_thuan_hdkd_dong'})[['ma', 'nam', 'loi_nhuan_sau_thue_dong', 'tien_thuan_hdkd_dong']].reset_index(drop=True)"
                )
                cols_u = ["loi_nhuan_sau_thue", "tien_thuan_hdkd"]
            else:
                c1 = (
                    "def solve(df):\n"
                    f"    sub = df[(df['ma'].isin({ts_repr})) & (df['nam'] == {y1}) & (df['chi_tieu'].isin(['doanh_thu_thuan', 'tien_thuan_hdkd']))]\n"
                    "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                    f"    res = piv[(piv['tien_thuan_hdkd'] > 0) & (piv['doanh_thu_thuan'] > {thr_dong})].copy()\n"
                    "    return res.rename(columns={'doanh_thu_thuan': 'doanh_thu_thuan_dong', 'tien_thuan_hdkd': 'tien_thuan_hdkd_dong'})[['ma', 'nam', 'doanh_thu_thuan_dong', 'tien_thuan_hdkd_dong']].reset_index(drop=True)"
                )
                cols_u = ["doanh_thu_thuan", "tien_thuan_hdkd"]
            p1 = _make_payload(q1, q1, "san_sang", don_vi="ty_dong", ma=all_ts, nam=[y1], chi_tieu=cols_u, pandas_code=c1)
            turns.append(build_chatml_sample(build_user_prompt(q1, all_ts, [], cols_u), p1, sample_id=f"{cid}_t1", conversation_id=cid, source="vn_bctc_v2", category="multiturn", turn_index=1))
            h1 = [{"cau_hoi_viet_lai": q1, "ma_da_xet": all_ts, "ma_ket_qua": sample_kq, "nam": [y1], "chi_tieu": cols_u, "tom_tat_bang": f"Đã lọc danh sách năm {y1}."}]

            q2 = f"Kiểm tra điều kiện vừa nêu trong năm {y2}."
            rw2 = q1.replace(f"năm {y1}", f"năm {y2}")
            c2 = c1.replace(f"== {y1}", f"== {y2}")
            p2 = _make_payload(q2, rw2, "san_sang", don_vi="ty_dong", ma=all_ts, nam=[y2], chi_tieu=cols_u, pandas_code=c2)
            turns.append(build_chatml_sample(build_user_prompt(q2, all_ts, h1, cols_u), p2, sample_id=f"{cid}_t2", conversation_id=cid, source="vn_bctc_v2", category="multiturn", turn_index=2))
            h2 = h1 + [{"cau_hoi_viet_lai": rw2, "ma_da_xet": all_ts, "ma_ket_qua": sample_kq, "nam": [y2], "chi_tieu": cols_u, "tom_tat_bang": f"Đã kiểm điều kiện năm {y2}."}]

            q3 = f"Xếp hạng {n_ts} mã đó theo {_METRIC_PHRASES[m_focus][0]} trong năm {y2}."
            rw3 = f"Xếp hạng {n_ts} mã {ts_str} theo {_METRIC_PHRASES[m_focus][0]} năm {y2}."
            c3 = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'].isin({ts_repr})) & (df['nam'] == {y2}) & (df['chi_tieu'] == '{m_focus}')].copy()\n"
                "    sub['hang'] = sub['gia_tri_dong'].rank(method='min', ascending=False).astype(int)\n"
                f"    return sub.sort_values(['hang', 'ma'])[['ma', 'nam', 'gia_tri_dong', 'hang']].rename(columns={{'gia_tri_dong': '{m_focus}_dong'}}).reset_index(drop=True)"
            )
            p3 = _make_payload(q3, rw3, "san_sang", don_vi="ty_dong", ma=all_ts, nam=[y2], chi_tieu=[m_focus], pandas_code=c3)
            turns.append(build_chatml_sample(build_user_prompt(q3, all_ts, h2, [m_focus]), p3, sample_id=f"{cid}_t3", conversation_id=cid, source="vn_bctc_v2", category="multiturn", turn_index=3))
            convs.append(turns)

    rng.shuffle(convs)
    selected: list[dict[str, Any]] = []
    for turns in convs[:target_convs]:
        selected.extend(turns)
    return selected


def _gen_robustness_candidates(
    metrics_pool: list[str],
    has_v2: bool,
    quota_n: int,
    rng: random.Random,
    next_conv,
    tickers: list[str] | tuple[str, ...] = VALID_TICKERS,
) -> list[dict[str, Any]]:
    """Nhóm 6: Nhiễu ngôn ngữ — Không dấu, viết tắt, gõ tắt & Code-switching Anh–Việt."""
    pool: list[dict[str, Any]] = []
    all_ts = list(tickers)
    ts_repr = repr(all_ts)

    # 6A. Không dấu + viết tắt tra cứu cho toàn bộ chỉ tiêu x mã x 3 năm
    for idx, t in enumerate(all_ts):
        for j, y in enumerate(VALID_YEARS):
            for k, m in enumerate(metrics_pool):
                abbr = _METRIC_PHRASES[m][min(2, len(_METRIC_PHRASES[m]) - 1)]
                vn_q = f"cho toi xem {abbr} cua {t.lower()} nam {y} theo ty dong" if (idx + k) % 2 == 0 else f"tra cuu {_METRIC_PHRASES[m][0]} {t.lower()} {y}"
                q = _remove_accents(vn_q).lower()
                rw = f"Cho biết {_METRIC_PHRASES[m][0]} của {t} năm {y} theo tỷ đồng."
                code = (
                    "def solve(df):\n"
                    f"    sub = df[(df['ma'] == '{t}') & (df['nam'] == {y}) & (df['chi_tieu'] == '{m}')].copy()\n"
                    f"    return sub[['ma', 'nam', 'gia_tri_dong']].rename(columns={{'gia_tri_dong': '{m}_dong'}}).reset_index(drop=True)"
                )
                payload = _make_payload(q, rw, "san_sang", don_vi="ty_dong", ma=[t], nam=[y], chi_tieu=[m], pandas_code=code)
                pool.append(build_chatml_sample(build_user_prompt(q, [t], [], [m]), payload, sample_id=f"vn_rob_ua_{len(pool):04d}", conversation_id=next_conv(), source="vn_bctc_v2", category="robustness"))

    # 6B. Code-switching Anh-Việt (gross margin, net income, operating cash flow, ROE, D/E, inventory)
    for t in all_ts:
        for y in VALID_YEARS:
            q1 = f"Check gross margin va net income cua {t.lower()} nam {y}."
            rw1 = f"Tính biên lợi nhuận gộp và lợi nhuận sau thuế của {t} năm {y}."
            c1 = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'] == '{t}') & (df['nam'] == {y}) & (df['chi_tieu'].isin(['doanh_thu_thuan', 'loi_nhuan_gop', 'loi_nhuan_sau_thue']))]\n"
                "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                "    piv['bien_lai_gop_pct'] = piv.apply(lambda r: (r['loi_nhuan_gop'] / r['doanh_thu_thuan'] * 100.0) if r['doanh_thu_thuan'] > 0 else np.nan, axis=1)\n"
                "    return piv.rename(columns={'loi_nhuan_sau_thue': 'loi_nhuan_sau_thue_dong'})[['ma', 'nam', 'bien_lai_gop_pct', 'loi_nhuan_sau_thue_dong']]"
            )
            p1 = _make_payload(q1, rw1, "san_sang", don_vi="ty_dong", ma=[t], nam=[y], chi_tieu=["doanh_thu_thuan", "loi_nhuan_gop", "loi_nhuan_sau_thue"], pandas_code=c1)
            pool.append(build_chatml_sample(build_user_prompt(q1, [t], [], ["doanh_thu_thuan", "loi_nhuan_gop", "loi_nhuan_sau_thue"]), p1, sample_id=f"vn_rob_cs_{len(pool):04d}", conversation_id=next_conv(), source="vn_bctc_v2", category="robustness"))

            q2 = f"operating cash flow & net revenue {t} {y} ty dong"
            rw2 = f"Liệt kê tiền thuần từ hoạt động kinh doanh và doanh thu thuần của {t} năm {y}."
            c2 = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'] == '{t}') & (df['nam'] == {y}) & (df['chi_tieu'].isin(['tien_thuan_hdkd', 'doanh_thu_thuan']))]\n"
                "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                "    return piv.rename(columns={'tien_thuan_hdkd': 'tien_thuan_hdkd_dong', 'doanh_thu_thuan': 'doanh_thu_thuan_dong'})[['ma', 'nam', 'tien_thuan_hdkd_dong', 'doanh_thu_thuan_dong']]"
            )
            p2 = _make_payload(q2, rw2, "san_sang", don_vi="ty_dong", ma=[t], nam=[y], chi_tieu=["tien_thuan_hdkd", "doanh_thu_thuan"], pandas_code=c2)
            pool.append(build_chatml_sample(build_user_prompt(q2, [t], [], ["tien_thuan_hdkd", "doanh_thu_thuan"]), p2, sample_id=f"vn_rob_sh_{len(pool):04d}", conversation_id=next_conv(), source="vn_bctc_v2", category="robustness"))

            if has_v2:
                q3 = f"Tinh ROE va Debt to Equity ratio cua {t} trong nam {y}."
                rw3 = f"Tính ROE và hệ số Nợ phải trả trên Vốn chủ sở hữu của {t} trong năm {y}."
                c3 = (
                    "def solve(df):\n"
                    f"    sub = df[(df['ma'] == '{t}') & (df['nam'] == {y}) & (df['chi_tieu'].isin(['loi_nhuan_sau_thue', 'no_phai_tra', 'von_chu_so_huu']))]\n"
                    "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                    "    piv['roe_pct'] = piv.apply(lambda r: (r['loi_nhuan_sau_thue'] / r['von_chu_so_huu'] * 100.0) if r['von_chu_so_huu'] > 0 else np.nan, axis=1)\n"
                    "    piv['no_tren_vcsh_lan'] = piv.apply(lambda r: (r['no_phai_tra'] / r['von_chu_so_huu']) if r['von_chu_so_huu'] > 0 else np.nan, axis=1)\n"
                    "    return piv[['ma', 'nam', 'roe_pct', 'no_tren_vcsh_lan']]"
                )
                p3 = _make_payload(q3, rw3, "san_sang", don_vi="ty_dong", ma=[t], nam=[y], chi_tieu=["loi_nhuan_sau_thue", "no_phai_tra", "von_chu_so_huu"], pandas_code=c3)
                pool.append(build_chatml_sample(build_user_prompt(q3, [t], [], ["loi_nhuan_sau_thue", "no_phai_tra", "von_chu_so_huu"]), p3, sample_id=f"vn_rob_v2_{len(pool):04d}", conversation_id=next_conv(), source="vn_bctc_v2", category="robustness"))

                q4 = f"inventory va total assets cua {t.lower()} nam {y} (trieu dong)"
                rw4 = f"Liệt kê hàng tồn kho và tổng tài sản của {t} năm {y} theo triệu đồng."
                c4 = (
                    "def solve(df):\n"
                    f"    sub = df[(df['ma'] == '{t}') & (df['nam'] == {y}) & (df['chi_tieu'].isin(['hang_ton_kho', 'tong_tai_san']))]\n"
                    "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                    "    return piv.rename(columns={'hang_ton_kho': 'hang_ton_kho_dong', 'tong_tai_san': 'tong_tai_san_dong'})[['ma', 'nam', 'hang_ton_kho_dong', 'tong_tai_san_dong']]"
                )
                p4 = _make_payload(q4, rw4, "san_sang", don_vi="trieu_dong", ma=[t], nam=[y], chi_tieu=["hang_ton_kho", "tong_tai_san"], pandas_code=c4)
                pool.append(build_chatml_sample(build_user_prompt(q4, [t], [], ["hang_ton_kho", "tong_tai_san"]), p4, sample_id=f"vn_rob_inv_{len(pool):04d}", conversation_id=next_conv(), source="vn_bctc_v2", category="robustness"))

    # 6C. Lọc & xếp hạng không dấu
    for y in VALID_YEARS:
        q_r = f"top 2 ma co lnst cao nhat nam {y}"
        c_r = (
            "def solve(df):\n"
            f"    sub = df[(df['ma'].isin({ts_repr})) & (df['nam'] == {y}) & (df['chi_tieu'] == 'loi_nhuan_sau_thue')].copy()\n"
            "    sub['hang'] = sub['gia_tri_dong'].rank(method='min', ascending=False).astype(int)\n"
            "    return sub[sub['hang'] <= 2].sort_values(['hang', 'ma'])[['ma', 'nam', 'gia_tri_dong', 'hang']].rename(columns={'gia_tri_dong': 'loi_nhuan_sau_thue_dong'}).reset_index(drop=True)"
        )
        p_r = _make_payload(q_r, f"Lấy Top 2 mã có lợi nhuận sau thuế cao nhất năm {y}.", "san_sang", don_vi="ty_dong", ma=all_ts, nam=[y], chi_tieu=["loi_nhuan_sau_thue"], pandas_code=c_r)
        pool.append(build_chatml_sample(build_user_prompt(q_r, all_ts, [], ["loi_nhuan_sau_thue"]), p_r, sample_id=f"vn_rob_rk_{len(pool):04d}", conversation_id=next_conv(), source="vn_bctc_v2", category="robustness"))

    return _pick_unique(pool, quota_n, rng)


def _gen_abstention_candidates(
    quota_n: int,
    rng: random.Random,
    next_conv,
    tickers: list[str] | tuple[str, ...] = VALID_TICKERS,
    unseen_tickers: tuple[str, ...] | list[str] = ("VNM", "REE"),
) -> list[dict[str, Any]]:
    """Nhóm 7: Abstention (`can_hoi_lai` & `ngoai_pham_vi`, không bao giờ gắn OOS nhầm mã train/unseen)."""
    active_tickers = list(tickers)
    active_set = {t.upper() for t in active_tickers}
    unseen_set = {t.upper() for t in unseen_tickers}
    ts_str = ", ".join(active_tickers)
    pool: list[dict[str, Any]] = []
    # Tuyệt đối KHÔNG đưa FPT, MSN, VNM, REE vào danh sách OOS!
    other_tickers = [
        ot for ot in ("HPG", "VIC", "VCB", "TCB", "BID", "SSI")
        if ot not in active_set and ot not in unseen_set
    ]

    def _add_abs(q: str, status: str, fields: list[str], msg: str, selected_ui: list[str]) -> None:
        payload = _make_payload(q, q, status, don_vi="ty_dong", ma=[], nam=[], chi_tieu=[], pandas_code=None, truong_can_lam_ro=fields, thong_diep=msg)
        up = build_user_prompt(q, selected_ui, [], [])
        pool.append(build_chatml_sample(up, payload, sample_id=f"vn_abs_{len(pool):04d}", conversation_id=next_conv(), source="vn_bctc_v2", category="abstention"))

    # 7A. Các ca thiếu thông tin / mơ hồ (`can_hoi_lai`)
    for t in active_tickers:
        for y in VALID_YEARS:
            _add_abs(f"Lãi của {t} năm {y} đạt bao nhiêu tỷ đồng?", "can_hoi_lai", ["chi_tieu"], "Bạn muốn xem lợi nhuận gộp hay lợi nhuận sau thuế?", [t])
            _add_abs(f"Dòng tiền của {t} trong năm {y} tốt hay xấu?", "can_hoi_lai", ["chi_tieu"], "Bạn muốn xem chỉ tiêu tiền thuần từ hoạt động kinh doanh hay so sánh thêm với LNST?", [t])
            _add_abs(f"Còn năm {y} thì sao?", "can_hoi_lai", ["chi_tieu", "ma"], "Chưa có ngữ cảnh lượt hỏi trước để kế thừa. Bạn muốn xem mã và chỉ tiêu nào cho năm này?", [t])
        _add_abs(f"Cho tôi xem ROE và tổng tài sản của {t}.", "can_hoi_lai", ["nam"], "Bạn muốn xem số liệu năm nào (2023, 2024 hay 2025)?", [t])
        _add_abs(f"Biên lợi nhuận gộp của {t} thay đổi thế nào?", "can_hoi_lai", ["nam"], "Bạn muốn so sánh biên lợi nhuận gộp của doanh nghiệp này giữa hai năm nào (2023, 2024, 2025)?", [t])
        _add_abs(f"Tốc độ tăng trưởng doanh thu của {t} đạt bao nhiêu %?", "can_hoi_lai", ["nam"], "Bạn muốn tính tăng trưởng doanh thu giữa hai năm nào?", [t])
        _add_abs(f"Thêm {t} vào bảng vừa rồi.", "can_hoi_lai", ["chi_tieu", "nam"], "Chưa có bảng kết quả từ lượt trước để thêm mã. Vui lòng nêu rõ chỉ tiêu và năm cần xem.", [t])

    for y in VALID_YEARS:
        _add_abs(f"Doanh thu thuần năm {y} là bao nhiêu?", "can_hoi_lai", ["ma"], f"Bạn muốn xét mã doanh nghiệp nào trong danh mục ({ts_str})?", [])
        _add_abs(f"Tổng tài sản và nợ phải trả năm {y} đạt bao nhiêu?", "can_hoi_lai", ["ma"], f"Vui lòng chọn ít nhất một mã ({ts_str}) để tra cứu số liệu.", [])
        _add_abs(f"Lọc giúp tôi các công ty đáng đầu tư nhất năm {y}.", "can_hoi_lai", ["chi_tieu"], "Tiêu chí 'đáng đầu tư' chưa cụ thể; bạn muốn lọc theo ROE, biên LNST hay dòng tiền HĐKD?", active_tickers)
        _add_abs(f"So sánh hiệu quả hoạt động của các mã năm {y}.", "can_hoi_lai", ["chi_tieu"], "Bạn muốn so sánh theo chỉ tiêu cụ thể nào (ROE, ROA, biên lãi gộp hay LNST)?", active_tickers)

    # 7B. Các ca ngoài phạm vi (`ngoai_pham_vi`)
    oos_templates = [
        ("Chỉ số P/E và EPS của {t} năm {y} là bao nhiêu?", "Hệ thống chỉ hỗ trợ BCTC hợp nhất năm trên 19 chỉ tiêu TT200; không hỗ trợ chỉ số thị trường như P/E, P/B hay EPS."),
        ("Giá trị P/B và vốn hóa thị trường cuối năm {y} của {t}?", "Hệ thống chỉ lưu số liệu BCTC lịch sử, không có dữ liệu giá cổ phiếu, vốn hóa hay hệ số P/B."),
        ("Doanh thu thuần quý 3 năm {y} của {t} tăng bao nhiêu phần trăm?", "Hệ thống chỉ hỗ trợ báo cáo tài chính hợp nhất năm đã kiểm toán, chưa hỗ trợ báo cáo theo quý hoặc bán niên."),
        ("Kết quả kinh doanh 6 tháng đầu năm {y} của {t} thế nào?", "Hệ thống chưa hỗ trợ báo cáo tài chính bán niên, chỉ hỗ trợ BCTC hợp nhất năm 2023–2025."),
        ("Cho xem LNST trên báo cáo tài chính riêng lẻ năm {y} của {t}.", "Hệ thống chỉ sử dụng báo cáo tài chính hợp nhất, không hỗ trợ báo cáo riêng lẻ công ty mẹ."),
        ("Tính tỷ lệ EV/EBITDA của {t} năm {y}.", "Hệ thống không có dữ liệu vốn hóa thị trường nên chưa hỗ trợ chỉ số định giá EV/EBITDA."),
        ("Chi phí bán hàng (Mã 25) và chi phí quản lý doanh nghiệp (Mã 26) của {t} năm {y} là bao nhiêu?", "Chi phí bán hàng (Mã 25) và chi phí quản lý (Mã 26) chưa nằm trong 19 chỉ tiêu TT200 chuẩn hóa của hệ thống."),
        ("Cho biết lợi nhuận sau thuế của cổ đông công ty mẹ (Mã 61) của {t} năm {y}.", "Hệ thống chuẩn hóa theo Mã 60 (LNST hợp nhất toàn doanh nghiệp), không lưu tách riêng Mã 61."),
        ("Phải thu ngắn hạn của khách hàng (Mã 131) của {t} năm {y} là bao nhiêu?", "Hệ thống chưa tách chi tiết phải thu khách hàng (Mã 131) trong 19 chỉ tiêu chuẩn hóa."),
        ("Cổ tức tiền mặt trên mỗi cổ phiếu (DPS) của {t} năm {y}?", "Hệ thống chỉ lưu số liệu BCTC kiểm toán hợp nhất, chưa có dữ liệu cổ tức trên mỗi cổ phiếu."),
        ("Có nên mua cổ phiếu {t} sau kết quả năm {y} không?", "Hệ thống chỉ phân tích số liệu kiểm toán lịch sử và không đưa ra khuyến nghị đầu tư mua/bán."),
        ("Dự báo doanh thu và LNST năm 2026 của {t} sẽ đạt bao nhiêu?", "Hệ thống chỉ truy xuất số liệu lịch sử 2023–2025, không dự báo kết quả tương lai."),
    ]
    for tpl, msg in oos_templates:
        for idx, t in enumerate(active_tickers):
            y = VALID_YEARS[idx % 3]
            _add_abs(tpl.format(t=t, y=y), "ngoai_pham_vi", [], msg, [t])

    # Mã ngoài danh mục & năm ngoài 2023-2025
    for idx, ot in enumerate(other_tickers):
        y = VALID_YEARS[idx % 3]
        _add_abs(f"Doanh thu thuần và LNST của {ot} năm {y} là bao nhiêu?", "ngoai_pham_vi", [], f"Mã {ot} nằm ngoài phạm vi dữ liệu hiện tại ({ts_str}).", [])
    sample_pair = active_tickers[:2] if len(active_tickers) >= 2 else active_tickers
    pair_str = " và ".join(sample_pair)
    for y_bad in (2020, 2021, 2022):
        _add_abs(f"Cho xem doanh thu thuần của {pair_str} năm {y_bad}.", "ngoai_pham_vi", [], f"Năm {y_bad} nằm ngoài giai đoạn dữ liệu 2023–2025 của hệ thống.", sample_pair)

    return _pick_unique(pool, quota_n, rng)


def generate_vn_bctc_candidates(
    available_metrics: set[str],
    *,
    rng: random.Random,
    target_total: int = 1000,
    df: pd.DataFrame | None = None,
    tickers: list[str] | tuple[str, ...] | None = None,
    unseen_tickers: tuple[str, ...] | list[str] = ("VNM", "REE"),
) -> list[dict[str, Any]]:
    """Sinh ứng viên câu hỏi + `def solve(df):` phân tầng đủ 7 nhóm (đa dạng cao, loại trừ mã Unseen Test)."""
    unseen_set = {str(t).strip().upper() for t in unseen_tickers if str(t).strip()}
    if tickers is not None:
        active_tickers = [str(t).strip().upper() for t in tickers if str(t).strip().upper() not in unseen_set]
    elif df is not None and "ma" in df.columns:
        active_tickers = sorted({str(t).strip().upper() for t in df["ma"].dropna().tolist() if str(t).strip().upper() not in unseen_set})
    else:
        active_tickers = [t for t in VALID_TICKERS if t not in unseen_set]
    if not active_tickers:
        raise ValueError("Danh sách mã huấn luyện rỗng sau khi loại trừ unseen_tickers.")

    conv_counter = 0

    def next_conv() -> str:
        nonlocal conv_counter
        conv_counter += 1
        return f"vn_conv_{conv_counter:04d}"

    has_v2 = {"tong_tai_san", "no_phai_tra", "von_chu_so_huu", "hang_ton_kho"} <= available_metrics
    has_v3 = has_v2 and _EXTENDED_V3_REQUIRED <= available_metrics
    metrics_pool = [m for m in VALID_METRICS_V2 if m in available_metrics]

    quota = {
        "lookup": max(6, int(round(target_total * 0.175))),
        "compare_rank": max(6, int(round(target_total * 0.18))),
        "ratios_v2": max(8, int(round(target_total * 0.24))),
        "filter_multi": max(6, int(round(target_total * 0.19))),
        "multiturn": max(6, int(round(target_total * 0.185))),
        "robustness": max(4, int(round(target_total * 0.135))),
        "abstention": max(4, int(round(target_total * 0.165))),
    }

    candidates: list[dict[str, Any]] = []
    candidates.extend(_gen_lookup_candidates(metrics_pool, has_v2, quota["lookup"], rng, next_conv, has_v3=has_v3, tickers=active_tickers))
    candidates.extend(_gen_compare_rank_candidates(metrics_pool, has_v2, quota["compare_rank"], rng, next_conv, tickers=active_tickers))
    candidates.extend(_gen_ratios_candidates(metrics_pool, has_v2, quota["ratios_v2"], rng, next_conv, has_v3=has_v3, tickers=active_tickers))
    candidates.extend(_gen_filter_candidates(has_v2, quota["filter_multi"], rng, next_conv, tickers=active_tickers))
    candidates.extend(_gen_multiturn_candidates(metrics_pool, has_v2, quota["multiturn"], rng, next_conv, df, tickers=active_tickers))
    candidates.extend(_gen_robustness_candidates(metrics_pool, has_v2, quota["robustness"], rng, next_conv, tickers=active_tickers))
    candidates.extend(_gen_abstention_candidates(quota["abstention"], rng, next_conv, tickers=active_tickers, unseen_tickers=unseen_tickers))
    return candidates


# ==============================================================================
# 3. Nạp nguồn Public Cross-domain CHỈ từ split `train` (ConvFinQA & DataBench)
#    + Teacher Distillation + Execution-Verified Rejection Sampling trên bảng thật
# ==============================================================================

_CONVFINQA_ZIP_URL = "https://raw.githubusercontent.com/czyssrs/ConvFinQA/main/data.zip"
_PUBLIC_CACHE_DIR = ROOT_DIR / "outputs" / "public_cache"


def _parse_convfinqa_number(raw: Any) -> float | None:
    txt = str(raw or "").strip()
    if not txt or txt in {"-", "--", "—", "n/a", "N/A"}:
        return None
    neg = txt.startswith("(") and txt.endswith(")")
    cleaned = re.sub(r"[^\d.\-]", "", txt.replace(",", "").replace("−", "-"))
    if not cleaned or cleaned in {"-", "."}:
        return None
    try:
        val = float(cleaned)
    except ValueError:
        return None
    return -abs(val) if neg else val


def _convfinqa_table_to_df(record: dict[str, Any]) -> tuple[pd.DataFrame, str, list[int], list[str]] | None:
    """Chuyển bảng ConvFinQA `train` thành DataFrame chuẩn schema `df(ma, nam, pham_vi, chi_tieu, gia_tri_dong, ma_nguon)`."""
    table = record.get("table") or []
    if len(table) < 2 or len(table[0]) < 2:
        return None

    rec_id = str(record.get("id") or "")
    ticker_m = re.search(r"Single_([A-Za-z0-9]+)/", rec_id)
    ticker = ticker_m.group(1).upper() if ticker_m else "CORP"

    header = table[0]
    col_years: dict[int, int] = {}
    for c_idx in range(1, len(header)):
        ym = re.findall(r"\b(?:19|20)\d{2}\b", str(header[c_idx]))
        if ym:
            col_years[c_idx] = int(ym[-1])
    if not col_years:
        return None

    rows: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, int, str]] = set()
    metrics_list: list[str] = []
    for row in table[1:]:
        if not row:
            continue
        raw_name = str(row[0] or "").strip()
        if not raw_name:
            continue
        slug = re.sub(r"[^a-z0-9]+", "_", raw_name.lower()).strip("_")[:48]
        if not slug:
            continue
        for c_idx, year in col_years.items():
            if c_idx >= len(row):
                continue
            val = _parse_convfinqa_number(row[c_idx])
            if val is None:
                continue
            key = (ticker, year, slug)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            if slug not in metrics_list:
                metrics_list.append(slug)
            rows.append(
                {
                    "ma": ticker,
                    "nam": year,
                    "pham_vi": "hop_nhat",
                    "chi_tieu": slug,
                    "gia_tri_dong": val,
                    "ma_nguon": f"{ticker}_{year}_{slug}",
                }
            )
    if len(rows) < 2:
        return None
    years_sorted = sorted(set(col_years.values()))
    return pd.DataFrame(rows), ticker, years_sorted, metrics_list


def _call_teacher_llm_json(system_prompt: str, user_prompt: str, *, max_tokens: int = 1800) -> Any:
    """Gọi Teacher LLM qua OpenAI-compatible API trong `.env` (`VLM_BASE_URL`/`OPENAI_BASE_URL`)."""
    api_key = (
        os.environ.get("VLM_API_KEY")
        or os.environ.get("OPENAI_API_KEY")
        or os.environ.get("GEMINI_API_KEY")
        or ""
    ).strip()
    base_url = (
        os.environ.get("VLM_BASE_URL")
        or os.environ.get("OPENAI_BASE_URL")
        or ""
    ).strip().rstrip("/")
    model_name = (
        os.environ.get("VLM_MODEL")
        or os.environ.get("OPENAI_MODEL")
        or "bfly/gemini-3.7-flash"
    ).strip()
    if not api_key or not base_url:
        return None

    payload = {
        "model": model_name,
        "temperature": 0.0,
        "max_tokens": max_tokens,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    req = urllib.request.Request(
        f"{base_url}/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "ai-financial-data-assistant/2.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    content = ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", str(content).strip())
    return json.loads(cleaned)


def _match_numeric_answer(rows: list[dict[str, Any]], gold_ans: Any) -> bool:
    """Kiểm chứng kết quả chạy Pandas trong Sandbox khớp đáp án chuẩn ConvFinQA `exe_ans_list`."""
    if not isinstance(gold_ans, (int, float)):
        return len(rows) > 0
    gold_f = float(gold_ans)
    nums: list[float] = []
    for r in rows:
        for k, v in r.items():
            if k in {"nam", "nam_goc", "hang"}:
                continue
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                nums.append(float(v))
    for n in nums:
        for target in (gold_f, gold_f * 100.0):
            tol = max(1e-2, abs(target) * 0.015)
            if abs(n - target) <= tol:
                return True
    return False


def _ensure_convfinqa_train_json(cache_dir: Path = _PUBLIC_CACHE_DIR) -> Path | None:
    """Chỉ trích xuất đúng `train.json` từ `czyssrs/ConvFinQA` (TUYỆT ĐỐI không chạm `dev.json`/`test.json`)."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    train_path = cache_dir / "convfinqa_train.json"
    if train_path.is_file():
        return train_path
    zip_path = cache_dir / "convfinqa_data.zip"
    if not zip_path.is_file():
        req = urllib.request.Request(_CONVFINQA_ZIP_URL, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            zip_path.write_bytes(resp.read())
    with zipfile.ZipFile(zip_path) as zf:
        for name in zf.namelist():
            # Khóa cứng chỉ lấy đúng tệp train.json
            if Path(name).name == "train.json":
                train_path.write_bytes(zf.read(name))
                return train_path
    return None


def _distill_one_convfinqa_dialogue(
    rec: dict[str, Any],
    hoan_sandbox_fn,
) -> list[dict[str, Any]]:
    """Chưng cất 1 chuỗi hội thoại ConvFinQA `train` thành các lượt ChatML đã kiểm chứng Sandbox."""
    converted = _convfinqa_table_to_df(rec)
    if converted is None:
        return []
    conv_df, ticker, years, metrics_list = converted
    ann = rec.get("annotation") or {}
    questions = ann.get("dialogue_break") or []
    gold_answers = ann.get("exe_ans_list") or []
    if not questions or len(questions) != len(gold_answers):
        return []

    teacher_sys = (
        "You are a Financial Text-to-Pandas Teacher. Given a normalized financial DataFrame `df` "
        "with columns ['ma', 'nam', 'pham_vi', 'chi_tieu', 'gia_tri_dong', 'ma_nguon'] and a multi-turn "
        "conversation (up to 4 turns), output a JSON array of objects, one per turn, each having keys:\n"
        '{"turn": 1, "rewritten_question": "...", "chi_tieu": ["..."], "nam": [2009], '
        '"pandas_code": "def solve(df):\\n    ..."}\n'
        "STRICT RULES:\n"
        "1. `def solve(df):` must return a `pd.DataFrame`.\n"
        "2. NO `import`, `with`, `while`, `eval`, `exec`, `open`, or attributes starting with `_` (`pd`, `np`, `math` exist).\n"
        "3. Use suffix `*_dong` for monetary columns and `*_pct` (multiplied by 100) for percentage ratios/changes.\n"
        "4. Protect division against `<= 0`."
    )
    table_preview = conv_df[["ma", "nam", "chi_tieu", "gia_tri_dong"]].to_dict(orient="records")
    turns_input = [
        {"turn": idx + 1, "question": q, "expected_numeric_answer": a}
        for idx, (q, a) in enumerate(zip(questions, gold_answers))
    ]
    teacher_user = (
        f"Ticker `ma`: {ticker} | Available years `nam`: {years}\n"
        f"Available `chi_tieu` slugs: {metrics_list}\n"
        f"Rows of `df`: {json.dumps(table_preview, ensure_ascii=False)}\n"
        f"Dialogue turns: {json.dumps(turns_input, ensure_ascii=False)}"
    )

    try:
        pred_turns = _call_teacher_llm_json(teacher_sys, teacher_user, max_tokens=2000)
    except Exception:
        return []
    if not isinstance(pred_turns, list) or len(pred_turns) != len(questions):
        return []

    rec_slug = re.sub(r"[^A-Za-z0-9_]+", "_", str(rec.get("id") or "cf"))[:32]
    conv_id = f"pub_cf_conv_{rec_slug}"
    verified_samples: list[dict[str, Any]] = []
    history: list[dict[str, Any]] = []

    for idx, (q_orig, gold_ans, pt) in enumerate(zip(questions, gold_answers, pred_turns)):
        if not isinstance(pt, dict):
            break
        code = pt.get("pandas_code")
        if not isinstance(code, str) or "def solve(df):" not in code:
            break
        ok, _, rows = verify_code_in_sandbox(
            code,
            conv_df,
            allow_empty=False,
            hoan_sandbox_fn=hoan_sandbox_fn,
        )
        if not ok or not _match_numeric_answer(rows, gold_ans):
            break

        rw_q = str(pt.get("rewritten_question") or q_orig).strip()
        used_metrics = [str(m) for m in (pt.get("chi_tieu") or []) if m in metrics_list] or metrics_list[:2]
        used_years = [int(y) for y in (pt.get("nam") or years) if isinstance(y, (int, float))]
        payload = _make_payload(
            str(q_orig).strip(),
            rw_q,
            "san_sang",
            don_vi="dong",
            ma=[ticker],
            nam=used_years,
            chi_tieu=used_metrics,
            pandas_code=code,
        )
        if validate_nlp_v2_payload(payload):
            break

        up = build_user_prompt(str(q_orig).strip(), [ticker], history, used_metrics)
        verified_samples.append(
            build_chatml_sample(
                up,
                payload,
                sample_id=f"pub_cf_{rec_slug}_t{idx + 1}",
                conversation_id=conv_id,
                source="convfinqa_train",
                category="public_cross_domain",
                turn_index=idx + 1,
            )
        )
        history.append(
            {
                "cau_hoi_viet_lai": rw_q,
                "ma_da_xet": [ticker],
                "ma_ket_qua": [ticker],
                "nam": used_years,
                "chi_tieu": used_metrics,
                "tom_tat_bang": f"Kết quả lượt {idx + 1}: {rows[:1]}",
            }
        )
    return verified_samples


def load_public_train_samples(
    limit: int = 400,
    seed: int = DEFAULT_SEED,
    *,
    split: str = "train",
    hoan_sandbox_fn=None,
) -> list[dict[str, Any]]:
    """Tải CHỈ `split == 'train'` của ConvFinQA/DataBench, chưng cất code thật & kiểm chứng Sandbox.

    TUYỆT ĐỐI cấm đụng `dev`/`test`.
    """
    assert split == "train", f"Leakage Guard: CẤM tuyệt đối tải split '{split}' vào tập train!"
    if limit <= 0:
        return []

    cache_jsonl = _PUBLIC_CACHE_DIR / f"public_distilled_seed{seed}.jsonl"
    cached_samples: list[dict[str, Any]] = []
    if cache_jsonl.is_file():
        with cache_jsonl.open(encoding="utf-8") as handle:
            for line in handle:
                if line.strip():
                    cached_samples.append(json.loads(line))
        if len(cached_samples) >= int(limit * 0.75):
            from .prompts import SYSTEM_PROMPT_NLP_V2

            for item in cached_samples:
                msgs = item.get("messages")
                if isinstance(msgs, list) and msgs and isinstance(msgs[0], dict) and msgs[0].get("role") == "system":
                    msgs[0]["content"] = SYSTEM_PROMPT_NLP_V2
            print(f"[PUBLIC] Nạp {len(cached_samples[:limit])} mẫu public đã kiểm chứng Sandbox từ cache {cache_jsonl.name} (đã đồng bộ SYSTEM_PROMPT_NLP_V2).")
            return cached_samples[:limit]

    samples: list[dict[str, Any]] = []
    rng = random.Random(seed)

    # 3.1. Thử DataBench `split='train'` (nếu HuggingFace Hub không rate-limit 429)
    try:
        from datasets import load_dataset

        ds_db = load_dataset("cardiffnlp/databench", name="qa", split="train")
        print(f"[PUBLIC] Đã kết nối DataBench split='train' ({len(ds_db)} câu).")
    except Exception as exc:
        print(f"[WARN] Không tải được DataBench split='train' (sẽ dồn quota sang ConvFinQA train): {exc}")

    # 3.2. ConvFinQA `train.json` chính thức (3.037 hội thoại đa lượt kèm bảng & đáp án thật)
    try:
        train_json_path = _ensure_convfinqa_train_json()
        if train_json_path is not None:
            raw_conv = json.loads(train_json_path.read_text(encoding="utf-8"))
            indices = list(range(len(raw_conv)))
            rng.shuffle(indices)

            # Chọn tối đa ~260 chuỗi hội thoại (~800 lượt hỏi) để đạt đủ quota mẫu đã kiểm chứng Sandbox
            max_dialogues = max(20, min(len(indices), int(limit * 0.85)))
            selected_recs = [raw_conv[i] for i in indices[:max_dialogues]]
            has_api = bool(
                (os.environ.get("VLM_API_KEY") or os.environ.get("OPENAI_API_KEY") or os.environ.get("GEMINI_API_KEY"))
                and (os.environ.get("VLM_BASE_URL") or os.environ.get("OPENAI_BASE_URL"))
            )
            if has_api:
                print(f"[PUBLIC] Đang chưng cất {len(selected_recs)} chuỗi ConvFinQA train -> Sandbox verification...")
                with ThreadPoolExecutor(max_workers=6) as pool:
                    futures = [pool.submit(_distill_one_convfinqa_dialogue, rec, hoan_sandbox_fn) for rec in selected_recs]
                    for fut in as_completed(futures):
                        res_list = fut.result()
                        if res_list:
                            samples.extend(res_list)
                        if len(samples) >= limit:
                            break
                samples = samples[:limit]
                if samples:
                    _PUBLIC_CACHE_DIR.mkdir(parents=True, exist_ok=True)
                    with cache_jsonl.open("w", encoding="utf-8") as handle:
                        for s in samples:
                            handle.write(json.dumps(s, ensure_ascii=False) + "\n")
                print(f"[PUBLIC] Đã kiểm chứng Sandbox {len(samples)} lượt ConvFinQA split='train' (cache -> {cache_jsonl.name}).")
            else:
                print("[WARN] Thiếu cấu hình VLM_BASE_URL/API key để chưng cất ConvFinQA qua Teacher LLM.")
    except Exception as exc:
        print(f"[WARN] Lỗi khi xử lý ConvFinQA split='train': {exc}")

    return samples


# ==============================================================================
# 4. Semantic Deduplication & Conversation-Grouped 90/10 Split
# ==============================================================================

def _extract_entity_signature(sample: dict[str, Any]) -> tuple[Any, ...]:
    """Khóa thực thể `(category, trang_thai, don_vi, ma, nam, chi_tieu, code)` để chỉ gộp các paraphrase cùng tác vụ."""
    category = str(sample.get("category") or "")
    try:
        payload = json.loads(sample["messages"][2]["content"])
        scope = payload.get("pham_vi_su_dung") or {}
        return (
            category,
            str(payload.get("trang_thai") or ""),
            str(payload.get("don_vi_hien_thi") or ""),
            tuple(sorted(str(x) for x in (scope.get("ma") or []))),
            tuple(sorted(int(x) for x in (scope.get("nam") or []))),
            tuple(sorted(str(x) for x in (scope.get("chi_tieu") or []))),
            str(payload.get("pandas_code") or ""),
            tuple(str(x) for x in (payload.get("truong_can_lam_ro") or [])),
        )
    except Exception:
        return (category,)


def deduplicate_samples(
    samples: list[dict[str, Any]],
    *,
    threshold: float = DEFAULT_DEDUP_THRESHOLD,
    excluded_questions: list[str] | None = None,
    use_embeddings: bool = True,
    exclude_threshold: float | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """Loại mẫu trùng lặp ngữ nghĩa & áp dụng dual-metric leakage guard (char-3gram TF-IDF >= 0.85 + embedding)."""
    if not samples:
        return [], 0

    questions = [extract_question_from_record(s) for s in samples]
    excl = [q.strip() for q in (excluded_questions or []) if q and q.strip()]
    all_mat, encoder_used = encode_texts(questions + excl, use_embeddings=use_embeddings)
    q_mat = all_mat[: len(questions)]
    excl_mat = all_mat[len(questions) :] if excl else None

    # Dual-metric leakage guard: nếu bất kỳ lượt nào trong 1 hội thoại trùng -> loại trọn hội thoại đó
    blocked_cids: set[str] = set()
    if excl:
        def _norm_exact(txt: str) -> str:
            t = unicodedata.normalize("NFD", str(txt).lower().replace("đ", "d"))
            t = "".join(c for c in t if not unicodedata.combining(c))
            return " ".join(re.sub(r"[^a-z0-9\s]", " ", t).split())

        excl_exact = {_norm_exact(q) for q in excl if _norm_exact(q)}
        lex_all_mat, _ = (
            (all_mat, encoder_used)
            if not use_embeddings
            else encode_texts(questions + excl, use_embeddings=False)
        )
        lex_q_mat = lex_all_mat[: len(questions)]
        lex_excl_mat = lex_all_mat[len(questions) :]
        eff_excl_thr = (
            float(exclude_threshold)
            if exclude_threshold is not None
            else (0.975 if "e5" in str(encoder_used).lower() else 0.85)
        )

        for idx, sample in enumerate(samples):
            cid = str(sample.get("conversation_id") or sample.get("id") or idx)
            if _norm_exact(questions[idx]) in excl_exact:
                blocked_cids.add(cid)
                continue
            if float((lex_excl_mat @ lex_q_mat[idx]).max()) >= 0.85:
                blocked_cids.add(cid)
                continue
            if use_embeddings and excl_mat is not None and len(excl_mat) > 0:
                if float((excl_mat @ q_mat[idx]).max()) >= eff_excl_thr:
                    blocked_cids.add(cid)

    kept: list[dict[str, Any]] = []
    kept_vecs_by_sig: dict[tuple[Any, ...], list[np.ndarray]] = defaultdict(list)
    kept_all_vecs: list[np.ndarray] = []
    dropped = 0
    dropped_cids: set[str] = set(blocked_cids)

    for idx, sample in enumerate(samples):
        cid = str(sample.get("conversation_id") or sample.get("id") or idx)
        if cid in dropped_cids:
            dropped += 1
            continue

        vec = q_mat[idx]
        is_multiturn_followup = sample.get("category") == "multiturn" and int(sample.get("turn_index", 1)) > 1
        if not is_multiturn_followup:
            sig = _extract_entity_signature(sample)
            sig_vecs = kept_vecs_by_sig.get(sig)
            if sig_vecs:
                sims = np.asarray(sig_vecs, dtype=np.float32) @ vec
                if float(sims.max()) > threshold:
                    dropped += 1
                    dropped_cids.add(cid)
                    continue
            if kept_all_vecs:
                global_sims = np.asarray(kept_all_vecs, dtype=np.float32) @ vec
                if float(global_sims.max()) > 0.996:
                    dropped += 1
                    dropped_cids.add(cid)
                    continue
            kept_vecs_by_sig[sig].append(vec)
            kept_all_vecs.append(vec)
        kept.append(sample)

    return kept, dropped


def split_by_conversation(
    samples: list[dict[str, Any]],
    *,
    val_ratio: float = 0.10,
    seed: int = DEFAULT_SEED,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Chia `train_sft` (90%) / `val_sft` (10%) theo `conversation_id` — không bao giờ cắt đôi 1 hội thoại."""
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for s in samples:
        cid = str(s.get("conversation_id") or s.get("id"))
        groups[cid].append(s)

    conv_ids = sorted(groups.keys())
    rng = random.Random(seed)
    rng.shuffle(conv_ids)

    n_val_groups = max(1, int(round(len(conv_ids) * val_ratio))) if len(conv_ids) > 1 else 0
    val_cids = set(conv_ids[:n_val_groups])

    train_list: list[dict[str, Any]] = []
    val_list: list[dict[str, Any]] = []
    for cid in conv_ids:
        target = val_list if cid in val_cids else train_list
        target.extend(groups[cid])
    return train_list, val_list


def sample_for_human_audit(
    train_samples: list[dict[str, Any]],
    *,
    n_samples: int = 50,
    seed: int = DEFAULT_SEED,
) -> list[dict[str, Any]]:
    """Trích 50 mẫu ngẫu nhiên phân tầng theo `category` để Hưng thực hiện Human Audit (Ngày 3)."""
    if len(train_samples) <= n_samples:
        return list(train_samples)

    rng = random.Random(seed)
    by_cat: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for s in train_samples:
        by_cat[str(s.get("category") or "other")].append(s)

    selected: list[dict[str, Any]] = []
    cats = sorted(by_cat.keys())
    for c in cats:
        rng.shuffle(by_cat[c])

    # Phân bổ theo tỷ lệ từng category
    for c in cats:
        share = max(1, int(round(len(by_cat[c]) / len(train_samples) * n_samples)))
        selected.extend(by_cat[c][:share])

    rng.shuffle(selected)
    if len(selected) > n_samples:
        selected = selected[:n_samples]
    elif len(selected) < n_samples:
        used_ids = {s["id"] for s in selected}
        remaining = [s for s in train_samples if s["id"] not in used_ids]
        rng.shuffle(remaining)
        selected.extend(remaining[: n_samples - len(selected)])
    return selected


def _kiem_tra_khong_ro_ri_ma_unseen(
    samples: list[dict[str, Any]],
    unseen_tickers: tuple[str, ...] | list[str],
) -> None:
    """Chặn tuyệt đối bất kỳ mã Unseen Test nào (vd. VNM, REE) xuất hiện trong train/val."""
    unseen_clean = [str(t).strip().upper() for t in unseen_tickers if str(t).strip()]
    if not unseen_clean:
        return
    pat = re.compile(r"\b(?:" + "|".join(re.escape(t) for t in unseen_clean) + r")\b")
    for s in samples:
        if not str(s.get("source") or "").startswith("vn_bctc"):
            continue
        msgs = s.get("messages") or []
        user_txt = str(msgs[1].get("content") or "") if len(msgs) > 1 else ""
        asst_txt = str(msgs[2].get("content") or "") if len(msgs) > 2 else ""
        if pat.search(user_txt) or pat.search(asst_txt):
            raise AssertionError(
                f"LeakageGuard: phát hiện mã Unseen Test {unseen_clean} trong mẫu {s.get('id')}!"
            )


def _load_questions_from_test_json(path: Path) -> list[str]:
    """Trích mọi câu hỏi từ tệp benchmark JSON (hỗ trợ cả đơn lượt lẫn hội thoại `turns`)."""
    if not path.is_file():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        items = raw.get("items") or raw.get("questions") or raw.get("tests") or raw.get("data") or []
    elif isinstance(raw, list):
        items = raw
    else:
        return []
    out: list[str] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        for key in ("cau_hoi", "cau_hoi_goc", "question", "query", "cau_hoi_viet_lai"):
            val = item.get(key)
            if isinstance(val, str) and val.strip():
                out.append(val.strip())
        for turn in item.get("turns") or []:
            if isinstance(turn, dict):
                for key in ("cau_hoi", "cau_hoi_goc", "question"):
                    val = turn.get(key)
                    if isinstance(val, str) and val.strip():
                        out.append(val.strip())
    return out


def build_sft_dataset(
    so_lieu_path: Path = DEFAULT_SO_LIEU_V2,
    out_dir: Path = DEFAULT_OUT_DIR,
    audit_out: Path | None = DEFAULT_AUDIT_OUT,
    *,
    vn_target: int = 1000,
    public_limit: int = 400,
    skip_public: bool = False,
    dedup_threshold: float = DEFAULT_DEDUP_THRESHOLD,
    use_embeddings: bool = True,
    seed: int = DEFAULT_SEED,
    unseen_tickers: tuple[str, ...] | list[str] = ("VNM", "REE"),
    exclude_test_jsons: list[Path] | tuple[Path, ...] = (),
    exclude_threshold: float | None = None,
) -> dict[str, Any]:
    """Chạy toàn bộ pipeline sinh dữ liệu SFT sạch (loại trừ Unseen Test tickers) và trả thống kê."""
    unseen_set = {str(t).strip().upper() for t in unseen_tickers if str(t).strip()}
    df_all = load_normalized_so_lieu(so_lieu_path)
    df = df_all.loc[~df_all["ma"].isin(unseen_set)].copy().reset_index(drop=True)
    active_tickers = sorted(df["ma"].unique().tolist())
    available_metrics = set(df["chi_tieu"].unique().tolist())
    hoan_sandbox = _load_hoan_sandbox()
    sandbox_source = "src.tinh_so.sandbox_pandas (Hoan)" if hoan_sandbox is not None else "local_ast_fallback"
    print(
        f"[SFT] Nạp {len(df)}/{len(df_all)} dòng ({len(active_tickers)} mã train: {active_tickers} | "
        f"loại trừ unseen: {sorted(unseen_set)} | {len(available_metrics)} chỉ tiêu) | Sandbox: {sandbox_source}"
    )

    rng = random.Random(seed)
    raw_vn = generate_vn_bctc_candidates(
        available_metrics,
        rng=rng,
        target_total=vn_target,
        df=df,
        tickers=active_tickers,
        unseen_tickers=tuple(sorted(unseen_set)),
    )
    raw_pub = [] if skip_public else load_public_train_samples(limit=public_limit, seed=seed, split="train", hoan_sandbox_fn=hoan_sandbox)
    raw_all = raw_vn + raw_pub

    # Đọc câu hỏi công khai trong cau_thu.csv và các bộ test JSON để chặn trùng / rò rỉ
    excluded_qs: list[str] = []
    if DEFAULT_CAU_THU.is_file():
        with DEFAULT_CAU_THU.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                if row.get("cau_hoi"):
                    excluded_qs.append(row["cau_hoi"])
    for tj in exclude_test_jsons:
        tj_qs = _load_questions_from_test_json(Path(tj))
        excluded_qs.extend(tj_qs)
        print(f"[SFT] Exclude test JSON: {tj} (+{len(tj_qs)} câu)")

    # Bộ lọc 1: JSON Schema + Execution-Verified Rejection Sampling
    passed_exec: list[dict[str, Any]] = []
    rejected_json = 0
    rejected_exec = 0
    for sample in raw_all:
        try:
            payload = json.loads(sample["messages"][2]["content"])
        except Exception:
            rejected_json += 1
            continue
        errs = validate_nlp_v2_payload(payload)
        if errs:
            rejected_json += 1
            continue

        if payload["trang_thai"] == "san_sang" and sample["source"] == "vn_bctc_v2":
            allow_empty = sample["category"] == "filter_multi"
            ok, _, _ = verify_code_in_sandbox(
                payload["pandas_code"],
                df,
                allow_empty=allow_empty,
                hoan_sandbox_fn=hoan_sandbox,
            )
            if not ok:
                rejected_exec += 1
                continue
        passed_exec.append(sample)

    # Bộ lọc 2: Semantic Deduplication (> 0.92) + dual-metric leakage guard
    deduped, dropped_dedup = deduplicate_samples(
        passed_exec,
        threshold=dedup_threshold,
        excluded_questions=excluded_qs,
        use_embeddings=use_embeddings,
        exclude_threshold=exclude_threshold,
    )

    # Chia 90/10 theo conversation_id
    train_samples, val_samples = split_by_conversation(deduped, val_ratio=0.10, seed=seed)

    # Khóa cứng chống rò rỉ 2 mã Unseen Test (mặc định VNM, REE) vào train/val
    _kiem_tra_khong_ro_ri_ma_unseen(train_samples + val_samples, sorted(unseen_set))

    out_dir.mkdir(parents=True, exist_ok=True)
    train_path = out_dir / "train_sft.jsonl"
    val_path = out_dir / "val_sft.jsonl"
    with train_path.open("w", encoding="utf-8") as handle:
        for s in train_samples:
            handle.write(json.dumps(s, ensure_ascii=False) + "\n")
    with val_path.open("w", encoding="utf-8") as handle:
        for s in val_samples:
            handle.write(json.dumps(s, ensure_ascii=False) + "\n")

    audit_count = 0
    if audit_out is not None:
        audit_samples = sample_for_human_audit(train_samples, n_samples=50, seed=seed)
        audit_out.parent.mkdir(parents=True, exist_ok=True)
        with audit_out.open("w", encoding="utf-8") as handle:
            for s in audit_samples:
                handle.write(json.dumps(s, ensure_ascii=False) + "\n")
        audit_count = len(audit_samples)

    cat_dist: dict[str, int] = defaultdict(int)
    for s in deduped:
        cat_dist[str(s.get("category") or "other")] += 1

    stats = {
        "seed": seed,
        "sandbox_source": sandbox_source,
        "active_train_tickers": active_tickers,
        "unseen_tickers_excluded": sorted(unseen_set),
        "tong_sinh_tho": len(raw_all),
        "raw_vn": len(raw_vn),
        "raw_public_train": len(raw_pub),
        "rejected_json": rejected_json,
        "rejected_ast_runtime": rejected_exec,
        "passed_execution_sampling": len(passed_exec),
        "dropped_dedup": dropped_dedup,
        "final_total": len(deduped),
        "train_count": len(train_samples),
        "val_count": len(val_samples),
        "audit_sample_count": audit_count,
        "category_distribution": dict(sorted(cat_dist.items())),
        "train_path": str(train_path),
        "val_path": str(val_path),
        "audit_path": str(audit_out) if audit_out else None,
    }
    stats_path = out_dir / "sft_build_stats.json"
    stats_path.write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    return stats


def main() -> None:
    if load_dotenv is not None:
        load_dotenv(ROOT_DIR / ".env")

    parser = argparse.ArgumentParser(description="Sinh tập train_sft.jsonl & val_sft.jsonl sạch qua AST Rejection Sampling.")
    parser.add_argument("--so-lieu", type=Path, default=DEFAULT_SO_LIEU_V2, help="Đường dẫn data/v2/so_lieu.csv.")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR, help="Thư mục lưu train_sft.jsonl & val_sft.jsonl (mặc định: outputs/).")
    parser.add_argument("--audit-out", type=Path, default=DEFAULT_AUDIT_OUT, help="Đường dẫn xuất 50 mẫu audit (mặc định: data/sft_sample_50.jsonl).")
    parser.add_argument("--no-audit-out", action="store_true", help="Không ghi tệp audit 50 mẫu (dùng khi chạy thử nghiệm dry-run).")
    parser.add_argument("--vn-target", type=int, default=1000, help="Số mẫu mục tiêu cho nguồn Tiếng Việt BCTC v2.")
    parser.add_argument("--public-limit", type=int, default=400, help="Số mẫu mục tiêu từ split train ConvFinQA & DataBench.")
    parser.add_argument("--skip-public", action="store_true", help="Bỏ qua tải tập public HuggingFace (chạy 100%% offline).")
    parser.add_argument("--dedup-threshold", type=float, default=DEFAULT_DEDUP_THRESHOLD, help="Ngưỡng loại trùng cosine similarity (mặc định: 0.92).")
    parser.add_argument("--no-embeddings", action="store_true", help="Dùng fallback char 3-gram thay vì multilingual-e5-small.")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="Seed cố định (mặc định: 42).")
    parser.add_argument("--unseen-tickers", nargs="*", default=["VNM", "REE"], help="Danh sách mã Unseen Test bị cấm đưa vào train/val (mặc định: VNM REE).")
    parser.add_argument("--exclude-test-json", nargs="*", type=Path, default=[], help="Danh sách tệp JSON test cần loại trừ tuyệt đối khỏi train/val.")
    parser.add_argument("--exclude-threshold", type=float, default=None, help="Ngưỡng embedding khi lọc rò rỉ với test set (mặc định: 0.975 cho E5, 0.85 cho fallback).")
    args = parser.parse_args()

    stats = build_sft_dataset(
        so_lieu_path=args.so_lieu,
        out_dir=args.out_dir,
        audit_out=None if args.no_audit_out else args.audit_out,
        vn_target=args.vn_target,
        public_limit=args.public_limit,
        skip_public=args.skip_public,
        dedup_threshold=args.dedup_threshold,
        use_embeddings=not args.no_embeddings,
        seed=args.seed,
        unseen_tickers=tuple(args.unseen_tickers),
        exclude_test_jsons=list(args.exclude_test_json or []),
        exclude_threshold=args.exclude_threshold,
    )
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
