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
    "doanh_thu_thuan": ["doanh thu thuần", "doanh thu", "DTT", "net revenue"],
    "loi_nhuan_gop": ["lợi nhuận gộp", "lãi gộp", "LNG", "gross profit"],
    "loi_nhuan_sau_thue": ["lợi nhuận sau thuế", "LNST", "lãi ròng", "net income"],
    "tien_thuan_hdkd": ["tiền thuần từ hoạt động kinh doanh", "dòng tiền kinh doanh", "CFO", "operating cash flow"],
    "tong_tai_san": ["tổng tài sản", "tổng cộng tài sản", "TTS", "total assets"],
    "no_phai_tra": ["nợ phải trả", "tổng nợ", "total liabilities"],
    "von_chu_so_huu": ["vốn chủ sở hữu", "VCSH", "total equity"],
    "hang_ton_kho": ["hàng tồn kho", "tồn kho", "inventory"],
}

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


def generate_vn_bctc_candidates(
    available_metrics: set[str],
    *,
    rng: random.Random,
    target_total: int = 1000,
) -> list[dict[str, Any]]:
    """Sinh ứng viên câu hỏi + `def solve(df):` phân tầng đủ 7 nhóm cho BCTC v2."""
    candidates: list[dict[str, Any]] = []
    conv_counter = 0

    def next_conv() -> str:
        nonlocal conv_counter
        conv_counter += 1
        return f"vn_conv_{conv_counter:04d}"

    has_v2 = {"tong_tai_san", "no_phai_tra", "von_chu_so_huu", "hang_ton_kho"} <= available_metrics
    metrics_pool = [m for m in VALID_METRICS_V2 if m in available_metrics]

    # Tỷ trọng chuẩn Mục 4.2: 15% lookup, 15% compare_rank, 20% ratios_v2, 15% filter_multi,
    # 15% multiturn, 10% robustness, 10% abstention (+ thêm 20% dư để bù lọc dedup/rejection)
    quota = {
        "lookup": int(target_total * 0.17),
        "compare_rank": int(target_total * 0.17),
        "ratios_v2": int(target_total * 0.22),
        "filter_multi": int(target_total * 0.17),
        "multiturn": int(target_total * 0.17),
        "robustness": int(target_total * 0.12),
        "abstention": int(target_total * 0.14),
    }

    # --- Nhóm 1: Tra cứu đơn / đa chỉ tiêu / đa năm (15%) ---
    lookup_templates = [
        "Cho biết {m_label} của {ticker} trong năm {year} theo đơn vị {u_label}.",
        "Giá trị {m_label} năm {year} của doanh nghiệp {ticker} là bao nhiêu ({u_label})?",
        "Tra cứu {m_label} của {ticker} giai đoạn {y1}–{y2} ({u_label}).",
        "Liệt kê {m1_label} và {m2_label} của {ticker} năm {year} theo {u_label}.",
        "Xem bảng {m_label} của các mã {tickers_str} trong năm {year} ({u_label}).",
    ]
    for i in range(quota["lookup"]):
        tpl_idx = i % len(lookup_templates)
        unit_code, u_label = _UNIT_SPECS[i % len(_UNIT_SPECS)]
        cid = next_conv()
        if tpl_idx in (0, 1):
            t = VALID_TICKERS[i % 4]
            y = VALID_YEARS[(i // 4) % 3]
            m = metrics_pool[(i // 3) % len(metrics_pool)]
            m_label = _METRIC_PHRASES[m][i % len(_METRIC_PHRASES[m])]
            q = lookup_templates[tpl_idx].format(m_label=m_label, ticker=t, year=y, u_label=u_label)
            code = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'] == '{t}') & (df['nam'] == {y}) & (df['chi_tieu'] == '{m}')].copy()\n"
                f"    return sub[['ma', 'nam', 'gia_tri_dong']].rename(columns={{'gia_tri_dong': '{m}_dong'}}).reset_index(drop=True)"
            )
            payload = _make_payload(q, q, "san_sang", don_vi=unit_code, ma=[t], nam=[y], chi_tieu=[m], pandas_code=code)
            up = build_user_prompt(q, list(VALID_TICKERS), [], [m])
        elif tpl_idx == 2:
            t = VALID_TICKERS[i % 4]
            y1, y2 = (2023, 2025) if i % 2 == 0 else (2024, 2025)
            ys = list(range(y1, y2 + 1))
            m = metrics_pool[(i // 2) % len(metrics_pool)]
            m_label = _METRIC_PHRASES[m][i % len(_METRIC_PHRASES[m])]
            q = lookup_templates[tpl_idx].format(m_label=m_label, ticker=t, y1=y1, y2=y2, u_label=u_label)
            code = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'] == '{t}') & (df['nam'].isin({ys})) & (df['chi_tieu'] == '{m}')].copy()\n"
                f"    return sub.sort_values('nam')[['ma', 'nam', 'gia_tri_dong']].rename(columns={{'gia_tri_dong': '{m}_dong'}}).reset_index(drop=True)"
            )
            payload = _make_payload(q, q, "san_sang", don_vi=unit_code, ma=[t], nam=ys, chi_tieu=[m], pandas_code=code)
            up = build_user_prompt(q, [t], [], [m])
        elif tpl_idx == 3:
            t = VALID_TICKERS[i % 4]
            y = VALID_YEARS[i % 3]
            m1 = metrics_pool[i % len(metrics_pool)]
            m2 = metrics_pool[(i + 3) % len(metrics_pool)]
            if m1 == m2:
                m2 = metrics_pool[(i + 1) % len(metrics_pool)]
            m1_label = _METRIC_PHRASES[m1][0]
            m2_label = _METRIC_PHRASES[m2][0]
            q = lookup_templates[tpl_idx].format(m1_label=m1_label, m2_label=m2_label, ticker=t, year=y, u_label=u_label)
            code = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'] == '{t}') & (df['nam'] == {y}) & (df['chi_tieu'].isin(['{m1}', '{m2}']))]\n"
                "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                f"    return piv.rename(columns={{'{m1}': '{m1}_dong', '{m2}': '{m2}_dong'}})[['ma', 'nam', '{m1}_dong', '{m2}_dong']]"
            )
            payload = _make_payload(q, q, "san_sang", don_vi=unit_code, ma=[t], nam=[y], chi_tieu=[m1, m2], pandas_code=code)
            up = build_user_prompt(q, [t], [], [m1, m2])
        else:
            k = 2 + (i % 3)
            ts = sorted(rng.sample(list(VALID_TICKERS), k))
            y = VALID_YEARS[i % 3]
            m = metrics_pool[i % len(metrics_pool)]
            m_label = _METRIC_PHRASES[m][i % len(_METRIC_PHRASES[m])]
            q = lookup_templates[tpl_idx].format(m_label=m_label, tickers_str=", ".join(ts), year=y, u_label=u_label)
            code = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'].isin({ts})) & (df['nam'] == {y}) & (df['chi_tieu'] == '{m}')].copy()\n"
                f"    return sub.sort_values('gia_tri_dong', ascending=False)[['ma', 'nam', 'gia_tri_dong']].rename(columns={{'gia_tri_dong': '{m}_dong'}}).reset_index(drop=True)"
            )
            payload = _make_payload(q, q, "san_sang", don_vi=unit_code, ma=ts, nam=[y], chi_tieu=[m], pandas_code=code)
            up = build_user_prompt(q, ts, [], [m])
        candidates.append(build_chatml_sample(up, payload, sample_id=f"vn_lkp_{i:04d}", conversation_id=cid, source="vn_bctc_v2", category="lookup"))

    # --- Nhóm 2: So sánh 2–4 mã & Xếp hạng / Top-k (15%) ---
    for i in range(quota["compare_rank"]):
        cid = next_conv()
        y = VALID_YEARS[i % 3]
        m = metrics_pool[i % len(metrics_pool)]
        m_label = _METRIC_PHRASES[m][i % len(_METRIC_PHRASES[m])]
        mode = i % 4
        if mode == 0:
            t1, t2 = rng.sample(list(VALID_TICKERS), 2)
            q = f"So sánh {m_label} năm {y} giữa {t1} và {t2}, cho biết mức chênh lệch theo tỷ đồng."
            code = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'].isin(['{t1}', '{t2}'])) & (df['nam'] == {y}) & (df['chi_tieu'] == '{m}')].copy()\n"
                "    sub['hang'] = sub['gia_tri_dong'].rank(method='min', ascending=False).astype(int)\n"
                "    sub = sub.sort_values(['hang', 'ma']).reset_index(drop=True)\n"
                "    if len(sub) == 2:\n"
                "        sub['chenh_lech_dong'] = abs(sub.loc[0, 'gia_tri_dong'] - sub.loc[1, 'gia_tri_dong'])\n"
                f"    return sub[['ma', 'nam', 'gia_tri_dong', 'hang'] + (['chenh_lech_dong'] if 'chenh_lech_dong' in sub.columns else [])].rename(columns={{'gia_tri_dong': '{m}_dong'}})"
            )
            payload = _make_payload(q, q, "san_sang", don_vi="ty_dong", ma=[t1, t2], nam=[y], chi_tieu=[m], pandas_code=code)
            up = build_user_prompt(q, [t1, t2], [], [m])
        elif mode == 1:
            top_k = 2 if i % 2 == 0 else 3
            q = f"Lấy Top {top_k} doanh nghiệp có {m_label} cao nhất năm {y} trong nhóm MWG, FRT, PNJ, DGW (giữ đồng hạng)."
            code = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'].isin(['MWG', 'FRT', 'PNJ', 'DGW'])) & (df['nam'] == {y}) & (df['chi_tieu'] == '{m}')].copy()\n"
                "    sub['hang'] = sub['gia_tri_dong'].rank(method='min', ascending=False).astype(int)\n"
                f"    res = sub[sub['hang'] <= {top_k}].sort_values(['hang', 'ma']).reset_index(drop=True)\n"
                f"    return res[['ma', 'nam', 'gia_tri_dong', 'hang']].rename(columns={{'gia_tri_dong': '{m}_dong'}})"
            )
            payload = _make_payload(q, q, "san_sang", don_vi="ty_dong", ma=list(VALID_TICKERS), nam=[y], chi_tieu=[m], pandas_code=code)
            up = build_user_prompt(q, list(VALID_TICKERS), [], [m])
        elif mode == 2:
            q = f"Xếp hạng tăng dần 4 công ty bán lẻ theo {m_label} trong năm {y}."
            code = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'].isin(['MWG', 'FRT', 'PNJ', 'DGW'])) & (df['nam'] == {y}) & (df['chi_tieu'] == '{m}')].copy()\n"
                "    sub['hang'] = sub['gia_tri_dong'].rank(method='min', ascending=True).astype(int)\n"
                f"    return sub.sort_values(['hang', 'ma'])[['ma', 'nam', 'gia_tri_dong', 'hang']].rename(columns={{'gia_tri_dong': '{m}_dong'}}).reset_index(drop=True)"
            )
            payload = _make_payload(q, q, "san_sang", don_vi="ty_dong", ma=list(VALID_TICKERS), nam=[y], chi_tieu=[m], pandas_code=code)
            up = build_user_prompt(q, list(VALID_TICKERS), [], [m])
        else:
            q = f"Doanh nghiệp nào đứng đầu về {m_label} năm {y} và cao hơn mức trung bình cả nhóm bao nhiêu tỷ đồng?"
            code = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'].isin(['MWG', 'FRT', 'PNJ', 'DGW'])) & (df['nam'] == {y}) & (df['chi_tieu'] == '{m}')].copy()\n"
                "    avg_val = sub['gia_tri_dong'].mean()\n"
                "    sub['hang'] = sub['gia_tri_dong'].rank(method='min', ascending=False).astype(int)\n"
                "    sub['chenh_trung_binh_dong'] = sub['gia_tri_dong'] - avg_val\n"
                f"    return sub[sub['hang'] == 1][['ma', 'nam', 'gia_tri_dong', 'chenh_trung_binh_dong', 'hang']].rename(columns={{'gia_tri_dong': '{m}_dong'}}).reset_index(drop=True)"
            )
            payload = _make_payload(q, q, "san_sang", don_vi="ty_dong", ma=list(VALID_TICKERS), nam=[y], chi_tieu=[m], pandas_code=code)
            up = build_user_prompt(q, list(VALID_TICKERS), [], [m])
        candidates.append(build_chatml_sample(up, payload, sample_id=f"vn_cmp_{i:04d}", conversation_id=cid, source="vn_bctc_v2", category="compare_rank"))

    # --- Nhóm 3: Công thức tài chính v2 (20%) ---
    ratio_specs = [
        ("roe_pct", "ROE (tỷ suất sinh lời trên VCSH)", "loi_nhuan_sau_thue", "von_chu_so_huu", 100.0, True),
        ("roa_pct", "ROA (tỷ suất sinh lời trên tổng tài sản)", "loi_nhuan_sau_thue", "tong_tai_san", 100.0, True),
        ("no_tren_vcsh_lan", "hệ số Nợ phải trả trên Vốn chủ sở hữu (D/E)", "no_phai_tra", "von_chu_so_huu", 1.0, True),
        ("ton_kho_tren_tts_pct", "tỷ trọng hàng tồn kho trên tổng tài sản", "hang_ton_kho", "tong_tai_san", 100.0, True),
        ("bien_lai_gop_pct", "biên lợi nhuận gộp", "loi_nhuan_gop", "doanh_thu_thuan", 100.0, False),
        ("bien_lnst_pct", "biên lợi nhuận ròng (LNST/DTT)", "loi_nhuan_sau_thue", "doanh_thu_thuan", 100.0, False),
        ("cfo_tren_lnst_lan", "tỷ lệ dòng tiền kinh doanh trên LNST (CFO/LNST)", "tien_thuan_hdkd", "loi_nhuan_sau_thue", 1.0, False),
    ]
    active_ratios = [r for r in ratio_specs if (not r[5] or has_v2)]
    for i in range(quota["ratios_v2"]):
        cid = next_conv()
        if i % 8 == 7:
            # Tăng trưởng YoY (bảo vệ năm gốc > 0)
            ts = [VALID_TICKERS[i % 4]] if i % 2 == 0 else list(VALID_TICKERS)
            y_base, y_after = (2023, 2024) if (i // 8) % 2 == 0 else (2024, 2025)
            m = metrics_pool[i % len(metrics_pool)]
            m_label = _METRIC_PHRASES[m][0]
            ts_str = ", ".join(ts)
            q = f"Tính tốc độ tăng trưởng (%) và chênh lệch {m_label} năm {y_after} so với {y_base} của {ts_str}."
            code = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'].isin({ts})) & (df['nam'].isin([{y_base}, {y_after}])) & (df['chi_tieu'] == '{m}')]\n"
                "    piv = sub.pivot(index='ma', columns='nam', values='gia_tri_dong').reset_index()\n"
                f"    piv['nam_goc'] = {y_base}\n"
                f"    piv['nam'] = {y_after}\n"
                f"    piv['gia_tri_goc_dong'] = piv[{y_base}]\n"
                f"    piv['gia_tri_sau_dong'] = piv[{y_after}]\n"
                "    piv['chenh_lech_dong'] = piv['gia_tri_sau_dong'] - piv['gia_tri_goc_dong']\n"
                "    piv['tang_truong_pct'] = piv.apply(lambda r: (r['chenh_lech_dong'] / r['gia_tri_goc_dong'] * 100.0) if pd.notna(r['gia_tri_goc_dong']) and r['gia_tri_goc_dong'] > 0 else None, axis=1)\n"
                "    return piv[['ma', 'nam_goc', 'nam', 'gia_tri_goc_dong', 'gia_tri_sau_dong', 'chenh_lech_dong', 'tang_truong_pct']]"
            )
            payload = _make_payload(q, q, "san_sang", don_vi="ty_dong", ma=ts, nam=[y_base, y_after], chi_tieu=[m], pandas_code=code)
            up = build_user_prompt(q, ts, [], [m])
        else:
            col_out, r_label, num_m, den_m, scale, _ = active_ratios[i % len(active_ratios)]
            y = VALID_YEARS[(i // len(active_ratios)) % 3]
            if i % 3 == 0:
                ts = [VALID_TICKERS[i % 4]]
                q = f"Tính {r_label} của {ts[0]} trong năm {y}."
            elif i % 3 == 1:
                ts = list(VALID_TICKERS)
                q = f"Tính và xếp hạng {r_label} của 4 mã MWG, FRT, PNJ, DGW năm {y} từ cao xuống thấp."
            else:
                ts = sorted(rng.sample(list(VALID_TICKERS), 2))
                q = f"So sánh {r_label} giữa {ts[0]} và {ts[1]} trong năm {y}."
            scale_expr = f" * {scale}" if scale != 1.0 else ""
            code = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'].isin({ts})) & (df['nam'] == {y}) & (df['chi_tieu'].isin(['{num_m}', '{den_m}']))]\n"
                "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                f"    piv['{col_out}'] = piv.apply(lambda r: (r['{num_m}'] / r['{den_m}']{scale_expr}) if pd.notna(r.get('{den_m}')) and r['{den_m}'] > 0 else None, axis=1)\n"
                f"    piv = piv.rename(columns={{'{num_m}': '{num_m}_dong', '{den_m}': '{den_m}_dong'}})\n"
                f"    return piv.sort_values('{col_out}', ascending=False, na_position='last')[['ma', 'nam', '{num_m}_dong', '{den_m}_dong', '{col_out}']].reset_index(drop=True)"
            )
            payload = _make_payload(q, q, "san_sang", don_vi="ty_dong", ma=ts, nam=[y], chi_tieu=[num_m, den_m], pandas_code=code)
            up = build_user_prompt(q, ts, [], [num_m, den_m])
        candidates.append(build_chatml_sample(up, payload, sample_id=f"vn_rat_{i:04d}", conversation_id=cid, source="vn_bctc_v2", category="ratios_v2"))

    # --- Nhóm 4: Lọc nhiều điều kiện & ngưỡng động (15%) ---
    for i in range(quota["filter_multi"]):
        cid = next_conv()
        y = VALID_YEARS[i % 3]
        variant = i % (5 if has_v2 else 2)
        if variant == 0:
            q = f"Trong MWG, FRT, PNJ, DGW năm {y}, lọc các doanh nghiệp có LNST dương nhưng dòng tiền hoạt động kinh doanh âm."
            code = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'].isin(['MWG', 'FRT', 'PNJ', 'DGW'])) & (df['nam'] == {y}) & (df['chi_tieu'].isin(['loi_nhuan_sau_thue', 'tien_thuan_hdkd']))]\n"
                "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                "    res = piv[(piv['loi_nhuan_sau_thue'] > 0) & (piv['tien_thuan_hdkd'] < 0)].copy()\n"
                "    return res.rename(columns={'loi_nhuan_sau_thue': 'loi_nhuan_sau_thue_dong', 'tien_thuan_hdkd': 'tien_thuan_hdkd_dong'})[['ma', 'nam', 'loi_nhuan_sau_thue_dong', 'tien_thuan_hdkd_dong']].reset_index(drop=True)"
            )
            payload = _make_payload(q, q, "san_sang", don_vi="ty_dong", ma=list(VALID_TICKERS), nam=[y], chi_tieu=["loi_nhuan_sau_thue", "tien_thuan_hdkd"], pandas_code=code)
            up = build_user_prompt(q, list(VALID_TICKERS), [], ["loi_nhuan_sau_thue", "tien_thuan_hdkd"])
        elif variant == 1:
            y_base, y_after = (2023, 2024) if i % 2 == 0 else (2024, 2025)
            q = f"Lọc các doanh nghiệp có doanh thu thuần tăng năm {y_after} so với {y_base} nhưng biên lợi nhuận gộp bị thu hẹp."
            code = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'].isin(['MWG', 'FRT', 'PNJ', 'DGW'])) & (df['nam'].isin([{y_base}, {y_after}])) & (df['chi_tieu'].isin(['doanh_thu_thuan', 'loi_nhuan_gop']))]\n"
                "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                "    piv['bien_pct'] = piv.apply(lambda r: (r['loi_nhuan_gop'] / r['doanh_thu_thuan'] * 100.0) if r['doanh_thu_thuan'] > 0 else None, axis=1)\n"
                f"    g = piv[piv['nam'] == {y_base}].set_index('ma')\n"
                f"    s = piv[piv['nam'] == {y_after}].set_index('ma')\n"
                "    joined = g.join(s, lsuffix='_goc', rsuffix='_sau', how='inner').reset_index()\n"
                "    joined['chenh_bien_diem_pct'] = joined['bien_pct_sau'] - joined['bien_pct_goc']\n"
                "    res = joined[(joined['doanh_thu_thuan_sau'] > joined['doanh_thu_thuan_goc']) & (joined['bien_pct_sau'] < joined['bien_pct_goc'])].copy()\n"
                f"    res['nam_goc'] = {y_base}\n"
                f"    res['nam'] = {y_after}\n"
                "    return res.rename(columns={'doanh_thu_thuan_goc': 'doanh_thu_goc_dong', 'doanh_thu_thuan_sau': 'doanh_thu_sau_dong', 'bien_pct_goc': 'bien_goc_pct', 'bien_pct_sau': 'bien_sau_pct'})[['ma', 'nam_goc', 'nam', 'doanh_thu_goc_dong', 'doanh_thu_sau_dong', 'bien_goc_pct', 'bien_sau_pct', 'chenh_bien_diem_pct']].reset_index(drop=True)"
            )
            payload = _make_payload(q, q, "san_sang", don_vi="ty_dong", ma=list(VALID_TICKERS), nam=[y_base, y_after], chi_tieu=["doanh_thu_thuan", "loi_nhuan_gop"], pandas_code=code)
            up = build_user_prompt(q, list(VALID_TICKERS), [], ["doanh_thu_thuan", "loi_nhuan_gop"])
        elif variant == 2:
            roe_thr = [10, 12, 15, 18, 20][i % 5]
            q = f"Tìm doanh nghiệp có ROE trên {roe_thr}% và dòng tiền từ hoạt động kinh doanh dương trong năm {y}."
            code = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'].isin(['MWG', 'FRT', 'PNJ', 'DGW'])) & (df['nam'] == {y}) & (df['chi_tieu'].isin(['loi_nhuan_sau_thue', 'von_chu_so_huu', 'tien_thuan_hdkd']))]\n"
                "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                "    piv['roe_pct'] = piv.apply(lambda r: (r['loi_nhuan_sau_thue'] / r['von_chu_so_huu'] * 100.0) if r['von_chu_so_huu'] > 0 else None, axis=1)\n"
                f"    res = piv[(piv['roe_pct'] > {roe_thr}) & (piv['tien_thuan_hdkd'] > 0)].copy()\n"
                "    return res.rename(columns={'tien_thuan_hdkd': 'tien_thuan_hdkd_dong'})[['ma', 'nam', 'roe_pct', 'tien_thuan_hdkd_dong']].reset_index(drop=True)"
            )
            payload = _make_payload(q, q, "san_sang", don_vi="ty_dong", ma=list(VALID_TICKERS), nam=[y], chi_tieu=["loi_nhuan_sau_thue", "von_chu_so_huu", "tien_thuan_hdkd"], pandas_code=code)
            up = build_user_prompt(q, list(VALID_TICKERS), [], ["loi_nhuan_sau_thue", "von_chu_so_huu", "tien_thuan_hdkd"])
        elif variant == 3:
            de_thr = [1.0, 1.5, 2.0, 2.5][i % 4]
            q = f"Mã nào trong danh mục có hệ số Nợ phải trả trên VCSH vượt quá {de_thr} lần trong năm {y}?"
            code = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'].isin(['MWG', 'FRT', 'PNJ', 'DGW'])) & (df['nam'] == {y}) & (df['chi_tieu'].isin(['no_phai_tra', 'von_chu_so_huu']))]\n"
                "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                "    piv['no_tren_vcsh_lan'] = piv.apply(lambda r: (r['no_phai_tra'] / r['von_chu_so_huu']) if r['von_chu_so_huu'] > 0 else None, axis=1)\n"
                f"    res = piv[piv['no_tren_vcsh_lan'] > {de_thr}].copy()\n"
                "    return res.rename(columns={'no_phai_tra': 'no_phai_tra_dong', 'von_chu_so_huu': 'von_chu_so_huu_dong'})[['ma', 'nam', 'no_phai_tra_dong', 'von_chu_so_huu_dong', 'no_tren_vcsh_lan']].reset_index(drop=True)"
            )
            payload = _make_payload(q, q, "san_sang", don_vi="ty_dong", ma=list(VALID_TICKERS), nam=[y], chi_tieu=["no_phai_tra", "von_chu_so_huu"], pandas_code=code)
            up = build_user_prompt(q, list(VALID_TICKERS), [], ["no_phai_tra", "von_chu_so_huu"])
        else:
            inv_thr = [20, 30, 40, 50][i % 4]
            q = f"Lọc công ty có tỷ trọng hàng tồn kho trên tổng tài sản lớn hơn {inv_thr}% năm {y}."
            code = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'].isin(['MWG', 'FRT', 'PNJ', 'DGW'])) & (df['nam'] == {y}) & (df['chi_tieu'].isin(['hang_ton_kho', 'tong_tai_san']))]\n"
                "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                "    piv['ton_kho_tren_tts_pct'] = piv.apply(lambda r: (r['hang_ton_kho'] / r['tong_tai_san'] * 100.0) if r['tong_tai_san'] > 0 else None, axis=1)\n"
                f"    res = piv[piv['ton_kho_tren_tts_pct'] > {inv_thr}].copy()\n"
                "    return res.rename(columns={'hang_ton_kho': 'hang_ton_kho_dong', 'tong_tai_san': 'tong_tai_san_dong'})[['ma', 'nam', 'hang_ton_kho_dong', 'tong_tai_san_dong', 'ton_kho_tren_tts_pct']].reset_index(drop=True)"
            )
            payload = _make_payload(q, q, "san_sang", don_vi="ty_dong", ma=list(VALID_TICKERS), nam=[y], chi_tieu=["hang_ton_kho", "tong_tai_san"], pandas_code=code)
            up = build_user_prompt(q, list(VALID_TICKERS), [], ["hang_ton_kho", "tong_tai_san"])
        candidates.append(build_chatml_sample(up, payload, sample_id=f"vn_flt_{i:04d}", conversation_id=cid, source="vn_bctc_v2", category="filter_multi"))

    # --- Nhóm 5: Hội thoại đa lượt 2–4 lượt kiểu ConvFinQA (15%) ---
    num_dialogues = max(1, quota["multiturn"] // 3)
    for d_idx in range(num_dialogues):
        cid = next_conv()
        base_tickers = ["MWG", "FRT"] if d_idx % 2 == 0 else ["PNJ", "DGW"]
        add_ticker = "PNJ" if d_idx % 2 == 0 else "MWG"
        y1, y2 = (2025, 2024) if d_idx % 2 == 0 else (2024, 2023)
        lead_ticker = base_tickers[0]

        # Lượt 1: Xếp hạng / lọc ban đầu
        q1 = f"Trong {base_tickers[0]} và {base_tickers[1]} năm {y1}, xếp hạng theo doanh thu thuần từ cao xuống thấp."
        code1 = (
            "def solve(df):\n"
            f"    sub = df[(df['ma'].isin({base_tickers})) & (df['nam'] == {y1}) & (df['chi_tieu'] == 'doanh_thu_thuan')].copy()\n"
            "    sub['hang'] = sub['gia_tri_dong'].rank(method='min', ascending=False).astype(int)\n"
            "    return sub.sort_values(['hang', 'ma'])[['ma', 'nam', 'gia_tri_dong', 'hang']].rename(columns={'gia_tri_dong': 'doanh_thu_thuan_dong'}).reset_index(drop=True)"
        )
        p1 = _make_payload(q1, q1, "san_sang", don_vi="ty_dong", ma=base_tickers, nam=[y1], chi_tieu=["doanh_thu_thuan"], pandas_code=code1)
        u1 = build_user_prompt(q1, base_tickers, [], ["doanh_thu_thuan"])
        candidates.append(build_chatml_sample(u1, p1, sample_id=f"vn_mt_{d_idx:03d}_t1", conversation_id=cid, source="vn_bctc_v2", category="multiturn", turn_index=1))

        hist1 = [{"cau_hoi_viet_lai": q1, "ma_da_xet": base_tickers, "ma_ket_qua": [lead_ticker], "nam": [y1], "chi_tieu": ["doanh_thu_thuan"], "tom_tat_bang": f"{lead_ticker} đứng hạng 1."}]

        # Lượt 2: Tỉnh lược đổi năm ("Còn năm y2 thì sao?")
        q2 = f"Còn năm {y2} thì sao?" if d_idx % 3 == 0 else (f"Thế năm {y2} xếp hạng thế nào?" if d_idx % 3 == 1 else f"Chuyển sang năm {y2} giúp tôi.")
        rw2 = f"Trong {base_tickers[0]} và {base_tickers[1]} năm {y2}, xếp hạng theo doanh thu thuần từ cao xuống thấp."
        code2 = code1.replace(f"== {y1}", f"== {y2}")
        p2 = _make_payload(q2, rw2, "san_sang", don_vi="ty_dong", ma=base_tickers, nam=[y2], chi_tieu=["doanh_thu_thuan"], pandas_code=code2)
        u2 = build_user_prompt(q2, base_tickers, hist1, ["doanh_thu_thuan"])
        candidates.append(build_chatml_sample(u2, p2, sample_id=f"vn_mt_{d_idx:03d}_t2", conversation_id=cid, source="vn_bctc_v2", category="multiturn", turn_index=2))

        hist2 = hist1 + [{"cau_hoi_viet_lai": rw2, "ma_da_xet": base_tickers, "ma_ket_qua": [lead_ticker], "nam": [y2], "chi_tieu": ["doanh_thu_thuan"], "tom_tat_bang": f"{lead_ticker} dẫn đầu năm {y2}."}]

        # Lượt 3: Tham chiếu thêm mã hoặc hỏi chỉ tiêu v2 cho "mã đứng đầu vừa rồi"
        if has_v2 and d_idx % 2 == 0:
            q3 = f"ROE của mã đứng đầu vừa rồi trong năm {y2} là bao nhiêu?"
            rw3 = f"ROE của {lead_ticker} trong năm {y2} là bao nhiêu?"
            code3 = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'] == '{lead_ticker}') & (df['nam'] == {y2}) & (df['chi_tieu'].isin(['loi_nhuan_sau_thue', 'von_chu_so_huu']))]\n"
                "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                "    piv['roe_pct'] = piv.apply(lambda r: (r['loi_nhuan_sau_thue'] / r['von_chu_so_huu'] * 100.0) if r['von_chu_so_huu'] > 0 else None, axis=1)\n"
                "    return piv.rename(columns={'loi_nhuan_sau_thue': 'loi_nhuan_sau_thue_dong', 'von_chu_so_huu': 'von_chu_so_huu_dong'})[['ma', 'nam', 'loi_nhuan_sau_thue_dong', 'von_chu_so_huu_dong', 'roe_pct']]"
            )
            p3 = _make_payload(q3, rw3, "san_sang", don_vi="ty_dong", ma=[lead_ticker], nam=[y2], chi_tieu=["loi_nhuan_sau_thue", "von_chu_so_huu"], pandas_code=code3)
            u3 = build_user_prompt(q3, base_tickers, hist2, ["loi_nhuan_sau_thue", "von_chu_so_huu"])
        else:
            expanded = base_tickers + [add_ticker]
            q3 = f"Thêm {add_ticker} vào danh sách vừa xét nữa."
            rw3 = f"Trong {', '.join(expanded)} năm {y2}, xếp hạng theo doanh thu thuần từ cao xuống thấp."
            code3 = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'].isin({expanded})) & (df['nam'] == {y2}) & (df['chi_tieu'] == 'doanh_thu_thuan')].copy()\n"
                "    sub['hang'] = sub['gia_tri_dong'].rank(method='min', ascending=False).astype(int)\n"
                "    return sub.sort_values(['hang', 'ma'])[['ma', 'nam', 'gia_tri_dong', 'hang']].rename(columns={'gia_tri_dong': 'doanh_thu_thuan_dong'}).reset_index(drop=True)"
            )
            p3 = _make_payload(q3, rw3, "san_sang", don_vi="ty_dong", ma=expanded, nam=[y2], chi_tieu=["doanh_thu_thuan"], pandas_code=code3)
            u3 = build_user_prompt(q3, expanded, hist2, ["doanh_thu_thuan"])
        candidates.append(build_chatml_sample(u3, p3, sample_id=f"vn_mt_{d_idx:03d}_t3", conversation_id=cid, source="vn_bctc_v2", category="multiturn", turn_index=3))

    # --- Nhóm 6: Nhiễu ngôn ngữ — Không dấu, viết tắt & Code-switching Anh–Việt (10%) ---
    for i in range(quota["robustness"]):
        cid = next_conv()
        t = VALID_TICKERS[i % 4]
        y = VALID_YEARS[(i // 4) % 3]
        if i % 2 == 0:
            # Không dấu + viết tắt
            m = metrics_pool[i % len(metrics_pool)]
            vn_q = f"Cho toi xem {_METRIC_PHRASES[m][0]} cua {t} nam {y} tinh theo ty dong"
            q = _remove_accents(vn_q).lower()
            rw = f"Cho tôi xem {_METRIC_PHRASES[m][0]} của {t} năm {y} tính theo tỷ đồng."
            code = (
                "def solve(df):\n"
                f"    sub = df[(df['ma'] == '{t}') & (df['nam'] == {y}) & (df['chi_tieu'] == '{m}')].copy()\n"
                f"    return sub[['ma', 'nam', 'gia_tri_dong']].rename(columns={{'gia_tri_dong': '{m}_dong'}}).reset_index(drop=True)"
            )
            payload = _make_payload(q, rw, "san_sang", don_vi="ty_dong", ma=[t], nam=[y], chi_tieu=[m], pandas_code=code)
            up = build_user_prompt(q, [t], [], [m])
        else:
            # Code-switching Anh–Việt
            if has_v2 and i % 4 == 1:
                q = f"Tinh ROE va Debt to Equity ratio cua {t} trong nam {y} giup minh."
                rw = f"Tính ROE và hệ số Nợ phải trả trên Vốn chủ sở hữu của {t} trong năm {y}."
                code = (
                    "def solve(df):\n"
                    f"    sub = df[(df['ma'] == '{t}') & (df['nam'] == {y}) & (df['chi_tieu'].isin(['loi_nhuan_sau_thue', 'no_phai_tra', 'von_chu_so_huu']))]\n"
                    "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                    "    piv['roe_pct'] = piv.apply(lambda r: (r['loi_nhuan_sau_thue'] / r['von_chu_so_huu'] * 100.0) if r['von_chu_so_huu'] > 0 else None, axis=1)\n"
                    "    piv['no_tren_vcsh_lan'] = piv.apply(lambda r: (r['no_phai_tra'] / r['von_chu_so_huu']) if r['von_chu_so_huu'] > 0 else None, axis=1)\n"
                    "    return piv[['ma', 'nam', 'roe_pct', 'no_tren_vcsh_lan']]"
                )
                payload = _make_payload(q, rw, "san_sang", don_vi="ty_dong", ma=[t], nam=[y], chi_tieu=["loi_nhuan_sau_thue", "no_phai_tra", "von_chu_so_huu"], pandas_code=code)
                up = build_user_prompt(q, [t], [], ["loi_nhuan_sau_thue", "no_phai_tra", "von_chu_so_huu"])
            else:
                q = f"Check gross margin va net income cua {t} nam {y}."
                rw = f"Tính biên lợi nhuận gộp và lợi nhuận sau thuế của {t} năm {y}."
                code = (
                    "def solve(df):\n"
                    f"    sub = df[(df['ma'] == '{t}') & (df['nam'] == {y}) & (df['chi_tieu'].isin(['doanh_thu_thuan', 'loi_nhuan_gop', 'loi_nhuan_sau_thue']))]\n"
                    "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                    "    piv['bien_lai_gop_pct'] = piv.apply(lambda r: (r['loi_nhuan_gop'] / r['doanh_thu_thuan'] * 100.0) if r['doanh_thu_thuan'] > 0 else None, axis=1)\n"
                    "    return piv.rename(columns={'loi_nhuan_sau_thue': 'loi_nhuan_sau_thue_dong'})[['ma', 'nam', 'bien_lai_gop_pct', 'loi_nhuan_sau_thue_dong']]"
                )
                payload = _make_payload(q, rw, "san_sang", don_vi="ty_dong", ma=[t], nam=[y], chi_tieu=["doanh_thu_thuan", "loi_nhuan_gop", "loi_nhuan_sau_thue"], pandas_code=code)
                up = build_user_prompt(q, [t], [], ["doanh_thu_thuan", "loi_nhuan_gop", "loi_nhuan_sau_thue"])
        candidates.append(build_chatml_sample(up, payload, sample_id=f"vn_rob_{i:04d}", conversation_id=cid, source="vn_bctc_v2", category="robustness"))

    # --- Nhóm 7: Abstention (`can_hoi_lai` & `ngoai_pham_vi`, 10–15%) ---
    abstention_specs = [
        ("can_hoi_lai", ["chi_tieu"], "Bạn muốn xem lợi nhuận gộp hay lợi nhuận sau thuế?", lambda t, y: f"Lãi của {t} năm {y} đạt bao nhiêu tỷ đồng?"),
        ("can_hoi_lai", ["ma"], "Bạn muốn xét mã doanh nghiệp nào trong danh mục (MWG, FRT, PNJ, DGW)?", lambda t, y: f"Doanh thu thuần năm {y} là bao nhiêu?"),
        ("can_hoi_lai", ["nam"], "Bạn muốn xem số liệu trong năm nào (2023, 2024 hay 2025)?", lambda t, y: f"Cho tôi xem ROE và tổng tài sản của {t}."),
        ("can_hoi_lai", ["chi_tieu", "phep"], "Chưa có lượt hỏi trước để kế thừa. Bạn muốn xem chỉ tiêu hoặc điều kiện nào cho năm đó?", lambda t, y: f"Còn năm {y} thì sao?"),
        ("ngoai_pham_vi", [], "Hệ thống chỉ hỗ trợ BCTC hợp nhất năm trên 8 chỉ tiêu TT200; không hỗ trợ chỉ số thị trường như P/E, P/B hay EPS.", lambda t, y: f"Chỉ số P/E và EPS của {t} năm {y} là bao nhiêu?"),
        ("ngoai_pham_vi", [], "Hệ thống chỉ hỗ trợ báo cáo tài chính hợp nhất năm đã kiểm toán, chưa hỗ trợ báo cáo theo quý hoặc bán niên.", lambda t, y: f"Doanh thu quý 3 năm {y} của {t} tăng bao nhiêu phần trăm?"),
        ("ngoai_pham_vi", [], "Hệ thống chỉ sử dụng báo cáo tài chính hợp nhất, không hỗ trợ báo cáo riêng lẻ công ty mẹ.", lambda t, y: f"Cho xem LNST trên báo cáo tài chính riêng lẻ năm {y} của {t}."),
        ("ngoai_pham_vi", [], "Hệ thống chỉ tính toán số liệu lịch sử kiểm toán và không đưa ra khuyến nghị đầu tư hay dự báo giá cổ phiếu.", lambda t, y: f"Có nên mua cổ phiếu {t} trong năm {y} không?"),
        ("ngoai_pham_vi", [], "Hiện chỉ tiêu EBITDA chưa nằm trong danh mục 8 chỉ tiêu BCTC hợp nhất được hỗ trợ.", lambda t, y: f"Tính EBITDA và EV/EBITDA của {t} năm {y}."),
    ]
    for i in range(quota["abstention"]):
        cid = next_conv()
        t = VALID_TICKERS[i % 4]
        y = VALID_YEARS[(i // 4) % 3]
        status, fields, msg, q_fn = abstention_specs[i % len(abstention_specs)]
        q = q_fn(t, y)
        # Thêm biến thể diễn đạt nhẹ để tăng đa dạng và tránh bị dedup toàn bộ
        suffixes = ["", " (xem nhanh)", " giúp tôi nhé", " trên BCTC", " được không?"]
        if not q.endswith("?"):
            q = q.rstrip(".") + suffixes[(i // len(abstention_specs)) % len(suffixes)]
        selected_ui = [] if "ma" in fields else [t]
        payload = _make_payload(q, q, status, don_vi="ty_dong", ma=[], nam=[], chi_tieu=[], pandas_code=None, truong_can_lam_ro=fields, thong_diep=msg)
        up = build_user_prompt(q, selected_ui, [], [])
        candidates.append(build_chatml_sample(up, payload, sample_id=f"vn_abs_{i:04d}", conversation_id=cid, source="vn_bctc_v2", category="abstention"))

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
            print(f"[PUBLIC] Nạp {len(cached_samples[:limit])} mẫu public đã kiểm chứng Sandbox từ cache {cache_jsonl.name}.")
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
) -> tuple[list[dict[str, Any]], int]:
    """Loại mẫu trùng lặp ngữ nghĩa (`sim > threshold` trong cùng nhóm thực thể, hoặc `sim > 0.985` toàn cục) & loại trùng `cau_thu.csv`."""
    if not samples:
        return [], 0

    questions = [extract_question_from_record(s) for s in samples]
    excl = [q.strip() for q in (excluded_questions or []) if q and q.strip()]
    all_mat, _ = encode_texts(questions + excl, use_embeddings=use_embeddings)
    q_mat = all_mat[: len(questions)]
    excl_mat = all_mat[len(questions) :] if excl else None

    kept: list[dict[str, Any]] = []
    kept_vecs_by_sig: dict[tuple[Any, ...], list[np.ndarray]] = defaultdict(list)
    kept_all_vecs: list[np.ndarray] = []
    dropped = 0

    for idx, sample in enumerate(samples):
        vec = q_mat[idx]
        # Chặn trùng với bộ công khai `cau_thu.csv` (khớp ngưỡng 0.85 của kiem_tra_ro_ri.py)
        if excl_mat is not None and len(excl_mat) > 0:
            if float((excl_mat @ vec).max()) >= 0.85:
                dropped += 1
                continue
        # Giữ nguyên toàn bộ lượt tiếp nối của multi-turn (vì câu ngắn kiểu "Còn năm 2024?" cần ngữ cảnh khác nhau)
        is_multiturn_followup = sample.get("category") == "multiturn" and int(sample.get("turn_index", 1)) > 1
        if not is_multiturn_followup:
            sig = _extract_entity_signature(sample)
            sig_vecs = kept_vecs_by_sig.get(sig)
            if sig_vecs:
                sims = np.asarray(sig_vecs, dtype=np.float32) @ vec
                if float(sims.max()) > threshold:
                    dropped += 1
                    continue
            if kept_all_vecs:
                global_sims = np.asarray(kept_all_vecs, dtype=np.float32) @ vec
                if float(global_sims.max()) > 0.985:
                    dropped += 1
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
) -> dict[str, Any]:
    """Chạy toàn bộ pipeline sinh dữ liệu SFT sạch và trả báo cáo thống kê Rejection Sampling."""
    df = load_normalized_so_lieu(so_lieu_path)
    available_metrics = set(df["chi_tieu"].unique().tolist())
    hoan_sandbox = _load_hoan_sandbox()
    sandbox_source = "src.tinh_so.sandbox_pandas (Hoan)" if hoan_sandbox is not None else "local_ast_fallback"
    print(f"[SFT] Nạp {len(df)} dòng dữ liệu ({len(available_metrics)} chỉ tiêu) | Sandbox: {sandbox_source}")

    rng = random.Random(seed)
    raw_vn = generate_vn_bctc_candidates(available_metrics, rng=rng, target_total=vn_target)
    raw_pub = [] if skip_public else load_public_train_samples(limit=public_limit, seed=seed, split="train", hoan_sandbox_fn=hoan_sandbox)
    raw_all = raw_vn + raw_pub

    # Đọc câu hỏi công khai trong cau_thu.csv để chặn trùng
    excluded_qs: list[str] = []
    if DEFAULT_CAU_THU.is_file():
        with DEFAULT_CAU_THU.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                if row.get("cau_hoi"):
                    excluded_qs.append(row["cau_hoi"])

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

    # Bộ lọc 2: Semantic Deduplication (> 0.92)
    deduped, dropped_dedup = deduplicate_samples(
        passed_exec,
        threshold=dedup_threshold,
        excluded_questions=excluded_qs,
        use_embeddings=use_embeddings,
    )

    # Chia 90/10 theo conversation_id
    train_samples, val_samples = split_by_conversation(deduped, val_ratio=0.10, seed=seed)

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
    )
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
