"""CLI thực nghiệm tái lập (seed=42, temperature=0.0) cho VN-BCTC, DataBench Lite & ConvFinQA.

Ví dụ chạy từ thư mục gốc dự án:
    python scripts/run_eval.py --suite vn_bctc --modes rule,direct_cot,llm_api,qlora_local,hybrid --seed 42 --out danh_gia/ket_qua_ablation.csv
    python scripts/run_eval.py --suite databench_lite --limit 250 --modes llm_api,qlora_local --seed 42 --out danh_gia/ket_qua_databench.csv
    python scripts/run_eval.py --suite convfinqa --limit 200 --modes llm_api,qlora_local --seed 42 --out danh_gia/ket_qua_convfinqa.csv
"""

from __future__ import annotations

import argparse
import ast
import csv
import importlib
import inspect
import json
import math
import os
from pathlib import Path
import random
import re
import sys
import time
from typing import Any
import unicodedata

import numpy as np
import pandas as pd

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


def _nap_env(env_path: Path = ROOT_DIR / ".env") -> None:
    if not env_path.is_file():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


_nap_env()

from src.hieu_cau.sinh_pandas import (
    sinh_pandas_bang_ngoai,
    sua_code_pandas,
    tom_tat_bang_ngoai,
)
from src.tinh_so.du_lieu import nap_danh_muc_ma, nap_du_lieu
from src.tinh_so.ket_noi import chuyen_yeu_cau, xu_ly_cau_hoi_v2
from src.tinh_so.sandbox_pandas import kiem_tra_ast, thuc_thi_sandbox
from src.tinh_so.tra_loi import tra_loi


VALID_SUITES = ("vn_bctc", "databench_lite", "convfinqa")
VALID_MODES = ("rule", "direct_cot", "llm_api", "qlora_local", "hybrid")


def _dat_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)


def _tai_external_eval() -> Any | None:
    try:
        return importlib.import_module("danh_gia.external_eval")
    except ImportError:
        return None


def _chon_thu_muc_du_lieu(data_dir: str | None) -> tuple[Path, str]:
    if data_dir:
        p = Path(data_dir)
        return p, p.name
    v2_dir = ROOT_DIR / "data" / "v2"
    if (v2_dir / "so_lieu.csv").is_file() and (v2_dir / "nguon.csv").is_file():
        return v2_dir, "v2"
    return ROOT_DIR / "data" / "v1", "v1"


def _nap_bo_de_vn_bctc(
    golden_path: Path,
    limit: int | None,
    seed: int,
    ext_mod: Any | None = None,
) -> list[dict[str, Any]]:
    """Nạp `golden_test_100.json` (qua `external_eval.nap_vn_bctc`) hoặc fallback `cau_thu.csv`."""
    if golden_path.is_file() and golden_path.suffix.lower() == ".json":
        if ext_mod is not None and callable(getattr(ext_mod, "nap_vn_bctc", None)):
            try:
                items = ext_mod.nap_vn_bctc(golden_path)
            except ValueError:
                raw = json.loads(golden_path.read_text(encoding="utf-8-sig"))
                items = raw["items"] if isinstance(raw, dict) and "items" in raw else raw
        else:
            raw = json.loads(golden_path.read_text(encoding="utf-8-sig"))
            items = raw["items"] if isinstance(raw, dict) and "items" in raw else raw
        records = []
        for idx, item in enumerate(items, start=1):
            records.append({
                "id": str(item.get("id") or f"VN{idx:03d}"),
                "cau_hoi": item["cau_hoi"],
                "ma_dang_chon": item.get("ma_dang_chon") or [],
                "lich_su": item.get("lich_su") or [],
                "yeu_cau_truoc": item.get("yeu_cau_truoc"),
                "bat_dau_lai": bool(item.get("bat_dau_lai", False)),
                "gold": item.get("gold") if "gold" in item else item.get("dap_an"),
                "gold_trang_thai": item.get("gold_trang_thai") or item.get("trang_thai_mong_doi"),
                "turn": int(item.get("turn", 1)),
                "nhom": item.get("nhom", ""),
                "nhom_ngon_ngu": item.get("nhom_ngon_ngu", "chuan_tv"),
            })
    else:
        csv_fallback = ROOT_DIR / "src" / "hieu_cau" / "cau_thu.csv"
        records = []
        with csv_fallback.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                expected = json.loads(row["phan_hoi_mong_doi"])
                tt = expected.get("trang_thai")
                gold_tt = (
                    "hoi_lai" if tt == "can_hoi_lai"
                    else "ngoai_pham_vi" if tt == "ngoai_pham_vi"
                    else "tra_loi"
                )
                records.append({
                    "id": row["ma_cau"],
                    "cau_hoi": row["cau_hoi"],
                    "ma_dang_chon": json.loads(row["ma_dang_chon"]),
                    "lich_su": [],
                    "yeu_cau_truoc": json.loads(row["yeu_cau_truoc"]),
                    "bat_dau_lai": row["bat_dau_lai"] == "true",
                    "gold": expected.get("yeu_cau"),
                    "gold_trang_thai": gold_tt,
                    "turn": 2 if row["nhom"] == "hoi_tiep" else 1,
                    "nhom_ngon_ngu": "chuan_tv",
                })

    if limit is not None and limit < len(records):
        rng = random.Random(seed)
        indices = sorted(rng.sample(range(len(records)), limit))
        records = [records[i] for i in indices]
    return records


def _so_khop_so(pred_val: Any, gold_val: Any, tol_rel: float = 1e-4) -> bool:
    try:
        p = float(pred_val)
        g = float(gold_val)
    except (TypeError, ValueError):
        return False
    if not (math.isfinite(p) and math.isfinite(g)):
        return False
    if g == 0:
        return abs(p) <= 1e-4
    return abs(p - g) / max(abs(g), 1e-9) <= tol_rel


def _bo_dau_eval(text: str) -> str:
    s = unicodedata.normalize("NFD", str(text).lower().replace("đ", "d"))
    return "".join(c for c in s if not unicodedata.combining(c))


_RANKING_RE = re.compile(
    r"\b(?:top\s*\d+|xep\s*hang|cao\s*nhat|thap\s*nhat|lon\s*nhat|nho\s*nhat|dung\s*dau)\b"
)


def _la_cau_xep_hang(item: dict[str, Any]) -> bool:
    if item.get("nhom") in {"xep_hang_v2", "public_so_sanh_xep_hang"}:
        return True
    return bool(_RANKING_RE.search(_bo_dau_eval(item.get("cau_hoi", ""))))


def _giai_gold_tu_yeu_cau(
    gold_dict: dict[str, Any],
    so_lieu: pd.DataFrame,
    nguon: pd.DataFrame,
    ban_du_lieu: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    yeu_cau_tinh = chuyen_yeu_cau({"trang_thai": "san_sang", "yeu_cau": gold_dict})
    ref_res = tra_loi(yeu_cau_tinh, so_lieu, nguon, ban_du_lieu)
    return yeu_cau_tinh, ref_res


def _kiem_tra_so_khop_danh_sach(
    bang: list[dict[str, Any]],
    gold_nums: list[Any],
    khop_fn: Any | None = None,
) -> bool:
    pred_vals: list[float] = []
    for row in bang:
        if not isinstance(row, dict):
            continue
        for v in row.values():
            if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)):
                pred_vals.append(float(v))
    used: set[int] = set()
    for g in gold_nums:
        matched_idx: int | None = None
        for idx, p in enumerate(pred_vals):
            if idx in used:
                continue
            ok = bool(khop_fn(p, g)) if callable(khop_fn) else _so_khop_so(p, g)
            if ok:
                matched_idx = idx
                break
        if matched_idx is None:
            return False
        used.add(matched_idx)
    return True


def _kiem_tra_program_accuracy(
    item: dict[str, Any],
    ket_qua: dict[str, Any],
    ea_ok: bool,
) -> bool:
    """Đánh giá Program Accuracy (PA) độc lập bằng phân tích AST / cấu trúc `yeu_cau`."""
    if not ea_ok:
        return False

    che_do = str(ket_qua.get("che_do_nlp") or "")
    if che_do == "direct_cot":
        return False

    gold = item.get("gold")
    if che_do == "rule":
        yc = ket_qua.get("yeu_cau")
        if not isinstance(yc, dict) or not yc.get("phep_tinh"):
            return False
        if isinstance(gold, dict):
            gold_nam = gold.get("nam")
            if gold_nam is not None and yc.get("nam") is not None and int(yc["nam"]) != int(gold_nam):
                return False
            gold_ct = set(gold.get("chi_tieu") or [])
            yc_ct = yc.get("chi_tieu")
            if isinstance(yc_ct, str) and yc_ct and gold_ct and yc_ct not in gold_ct:
                return False
        return True

    # Chế độ Text-to-Pandas (llm_api, qlora_local, hybrid)
    pandas_code = ket_qua.get("pandas_code")
    if not isinstance(pandas_code, str) or not pandas_code.strip():
        return False
    try:
        tree = kiem_tra_ast(pandas_code)
    except Exception:
        return False

    fn_node = tree.body[0]
    if not isinstance(fn_node, ast.FunctionDef) or not fn_node.args.args:
        return False
    arg_name = fn_node.args.args[0].arg

    uses_df = False
    str_consts: set[str] = set()
    attr_names: set[str] = set()
    call_names: set[str] = set()
    has_div = False

    for node in ast.walk(fn_node):
        if isinstance(node, ast.Name) and node.id == arg_name and isinstance(node.ctx, ast.Load):
            uses_df = True
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            str_consts.add(node.value.strip())
        elif isinstance(node, ast.Attribute):
            attr_names.add(node.attr)
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                call_names.add(node.func.id)
            elif isinstance(node.func, ast.Attribute):
                call_names.add(node.func.attr)
        elif isinstance(node, ast.Div):
            has_div = True

    if not uses_df:
        return False

    nhom = str(item.get("nhom") or "")
    ratio_reqs: dict[str, set[str]] = {
        "ty_so_roe": {"loi_nhuan_sau_thue", "von_chu_so_huu"},
        "ty_so_roa": {"loi_nhuan_sau_thue", "tong_tai_san"},
        "ty_so_no_vcsh": {"no_phai_tra", "von_chu_so_huu"},
        "ty_so_htk_tts": {"hang_ton_kho", "tong_tai_san"},
    }
    if nhom in ratio_reqs:
        if not (ratio_reqs[nhom] <= str_consts and has_div):
            return False
    if nhom == "xep_hang_v2":
        rank_ops = {"sort_values", "nlargest", "nsmallest", "idxmax", "idxmin", "max", "min", "rank"}
        if not ((attr_names | call_names) & rank_ops):
            return False
    if isinstance(gold, dict):
        gold_cts = {str(ct).strip() for ct in (gold.get("chi_tieu") or []) if str(ct).strip()}
        if gold_cts and not (gold_cts <= str_consts):
            return False

    return True


def _cham_mau_vn_bctc(
    item: dict[str, Any],
    ket_qua: dict[str, Any],
    ext_mod: Any | None,
    *,
    so_lieu: pd.DataFrame | None = None,
    nguon: pd.DataFrame | None = None,
    ban_du_lieu: str = "v2",
) -> dict[str, Any]:
    """Chấm PA (AST/program độc lập), EA (đối chiếu số & thứ tự xếp hạng), Hallucination và Abstention."""
    if ext_mod is not None:
        fn = getattr(ext_mod, "cham_mau_vn_bctc", None) or getattr(ext_mod, "evaluate_vn_bctc_item", None)
        if callable(fn):
            return fn(item, ket_qua)

    gold_tt = item.get("gold_trang_thai") or "tra_loi"
    pred_tt = ket_qua.get("trang_thai")
    abstention_gold = gold_tt in {"hoi_lai", "ngoai_pham_vi"}
    abstention_pred = pred_tt in {"hoi_lai", "ngoai_pham_vi"}

    if abstention_gold:
        ok = pred_tt == gold_tt
        return {
            "pa_ok": ok,
            "ea_ok": ok,
            "hallucinated": bool(ket_qua.get("bang")),
            "abstention_pred": abstention_pred,
            "abstention_gold": True,
        }

    if pred_tt in {"yeu_cau_loi", "du_lieu_loi", "hoi_lai", "ngoai_pham_vi"}:
        return {
            "pa_ok": False,
            "ea_ok": False,
            "hallucinated": False,
            "abstention_pred": abstention_pred,
            "abstention_gold": False,
        }

    bang = ket_qua.get("bang") or []
    gold = item.get("gold")
    khop_fn = getattr(ext_mod, "khop_gia_tri", None) if ext_mod is not None else None
    ea_ok = False
    if isinstance(gold, (int, float)) and not isinstance(gold, bool):
        ea_ok = any(
            (khop_fn(v, gold) if callable(khop_fn) else _so_khop_so(v, gold))
            for row in bang if isinstance(row, dict)
            for v in row.values()
        )
    elif isinstance(gold, list):
        if len(gold) == 0:
            ea_ok = (pred_tt == "tra_loi" and len(bang) == 0)
        elif all(isinstance(g, (int, float)) and not isinstance(g, bool) for g in gold):
            ea_ok = _kiem_tra_so_khop_danh_sach(bang, gold, khop_fn)
        else:
            pred_ma_list = [
                str(row.get("ma")).strip().upper()
                for row in bang if isinstance(row, dict) and row.get("ma")
            ]
            gold_ma_list = [
                str(g.get("ma") if isinstance(g, dict) else g).strip().upper()
                for g in gold
            ]
            if _la_cau_xep_hang(item):
                ea_ok = (pred_ma_list == gold_ma_list)
            else:
                ea_ok = (set(pred_ma_list) == set(gold_ma_list))
    elif isinstance(gold, dict):
        if so_lieu is not None and nguon is not None:
            yeu_cau_tinh, ref_res = _giai_gold_tu_yeu_cau(gold, so_lieu, nguon, ban_du_lieu)
            ref_bang = ref_res.get("bang") or []
            phep = yeu_cau_tinh.get("phep_tinh")
            if len(ref_bang) == 0:
                ea_ok = (pred_tt == "tra_loi" and len(bang) == 0)
            elif phep in {"lai_duong_tien_am", "loc_dieu_kien", "doanh_thu_tang_bien_giam"}:
                pred_ma = {str(r.get("ma")).strip().upper() for r in bang if isinstance(r, dict) and r.get("ma")}
                ref_ma = {str(r.get("ma")).strip().upper() for r in ref_bang if isinstance(r, dict) and r.get("ma")}
                ea_ok = (pred_ma == ref_ma)
            elif phep == "xep_hang":
                pred_ma_list = [str(r.get("ma")).strip().upper() for r in bang if isinstance(r, dict) and r.get("ma")]
                ref_ma_list = [str(r.get("ma")).strip().upper() for r in ref_bang if isinstance(r, dict) and r.get("ma")]
                ea_ok = (pred_ma_list == ref_ma_list)
            elif phep == "tang_truong":
                target_key = "tang_truong_pct" if yeu_cau_tinh.get("kieu_tang_giam") == "phan_tram" else "chenh_lech_dong"
                ref_vals = [r.get(target_key) for r in ref_bang if isinstance(r, dict) and r.get(target_key) is not None]
                ea_ok = bool(ref_vals) and _kiem_tra_so_khop_danh_sach(bang, ref_vals, khop_fn)
            else:  # tra_cuu, so_sanh
                ref_vals = [r.get("gia_tri_dong") for r in ref_bang if isinstance(r, dict) and r.get("gia_tri_dong") is not None]
                vals_ok = bool(ref_vals) and _kiem_tra_so_khop_danh_sach(bang, ref_vals, khop_fn)
                if len(ref_bang) > 1:
                    pred_ma = {str(r.get("ma")).strip().upper() for r in bang if isinstance(r, dict) and r.get("ma")}
                    ref_ma = {str(r.get("ma")).strip().upper() for r in ref_bang if isinstance(r, dict) and r.get("ma")}
                    ea_ok = vals_ok and (ref_ma <= pred_ma)
                else:
                    ea_ok = vals_ok
        else:
            ea_ok = (pred_tt == "tra_loi")
    else:
        ea_ok = pred_tt == "tra_loi"

    pa_ok = _kiem_tra_program_accuracy(item, ket_qua, ea_ok)
    hallucinated = (ket_qua.get("che_do_nlp") == "direct_cot") and not ea_ok
    return {
        "pa_ok": pa_ok,
        "ea_ok": ea_ok,
        "hallucinated": hallucinated,
        "abstention_pred": abstention_pred,
        "abstention_gold": False,
    }


def _doc_jsonl_da_chay(log_path: Path) -> dict[str, dict[str, Any]]:
    da_chay: dict[str, dict[str, Any]] = {}
    if not log_path.is_file():
        return da_chay
    with log_path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
                if "id" in rec:
                    da_chay[str(rec["id"])] = rec
            except json.JSONDecodeError:
                continue
    return da_chay


def _tong_hop_chi_so(suite: str, mode: str, seed: int, records: list[dict[str, Any]]) -> dict[str, Any]:
    tong = len(records)
    if tong == 0:
        return {
            "suite": suite,
            "mode": mode,
            "seed": seed,
            "tong_cau": 0,
            "pa_pct": 0.0,
            "ea_pct": 0.0,
            "hallucination_rate_pct": 0.0,
            "abstention_f1": 0.0,
            "self_correction_rate_pct": 0.0,
            "p50_latency_ms": 0.0,
            "p95_latency_ms": 0.0,
            "so_loi_runtime": 0,
        }

    pa = sum(1 for r in records if r.get("pa_ok")) / tong * 100.0
    ea = sum(1 for r in records if r.get("ea_ok")) / tong * 100.0
    hall = sum(1 for r in records if r.get("hallucinated")) / tong * 100.0

    tp = sum(1 for r in records if r.get("abstention_pred") and r.get("abstention_gold"))
    fp = sum(1 for r in records if r.get("abstention_pred") and not r.get("abstention_gold"))
    fn = sum(1 for r in records if not r.get("abstention_pred") and r.get("abstention_gold"))
    prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0

    sua_duoc = sum(1 for r in records if int(r.get("so_vong_sua") or 0) > 0 and r.get("ea_ok"))
    co_sua = sum(1 for r in records if int(r.get("so_vong_sua") or 0) > 0)
    sc_rate = (sua_duoc / co_sua * 100.0) if co_sua > 0 else 0.0

    latencies = [float(r.get("latency_ms") or 0.0) for r in records]
    p50 = float(np.percentile(latencies, 50))
    p95 = float(np.percentile(latencies, 95))
    so_loi = sum(1 for r in records if r.get("loi"))

    return {
        "suite": suite,
        "mode": mode,
        "seed": seed,
        "tong_cau": tong,
        "pa_pct": round(pa, 2),
        "ea_pct": round(ea, 2),
        "hallucination_rate_pct": round(hall, 2),
        "abstention_f1": round(f1, 4),
        "self_correction_rate_pct": round(sc_rate, 2),
        "p50_latency_ms": round(p50, 2),
        "p95_latency_ms": round(p95, 2),
        "so_loi_runtime": so_loi,
    }


def chay_suite_vn_bctc(
    modes: list[str],
    *,
    seed: int,
    limit: int | None,
    data_dir: str | None,
    golden_file: str | None,
    log_dir: Path,
    resume: bool,
    timeout_s: float,
    use_subprocess: bool,
) -> list[dict[str, Any]]:
    _dat_seed(seed)
    thu_muc_dl, ten_ban = _chon_thu_muc_du_lieu(data_dir)
    so_lieu, nguon = nap_du_lieu(thu_muc_dl)
    ma_hop_le = nap_danh_muc_ma(ROOT_DIR / "data" / "danh_muc.csv")
    golden_path = Path(golden_file) if golden_file else (ROOT_DIR / "danh_gia" / "golden_test_100.json")
    ext_mod = _tai_external_eval()
    items = _nap_bo_de_vn_bctc(golden_path, limit=limit, seed=seed, ext_mod=ext_mod)

    log_dir.mkdir(parents=True, exist_ok=True)
    bang_tong_hop: list[dict[str, Any]] = []

    for mode in modes:
        log_path = log_dir / f"vn_bctc_{mode}_preds.jsonl"
        da_chay = _doc_jsonl_da_chay(log_path) if resume else {}
        open_mode = "a" if resume and log_path.is_file() else "w"
        ket_qua_mode: list[dict[str, Any]] = []
        conv_history_by_id: dict[str, list[dict[str, Any]]] = {}

        with log_path.open(open_mode, encoding="utf-8") as log_f:
            for item in items:
                item_id = item["id"]
                if resume and item_id in da_chay:
                    ket_qua_mode.append(da_chay[item_id])
                    continue

                conv_id = str(item.get("conversation_id") or "").strip()
                raw_lich_su = item.get("lich_su")
                has_structured_ls = isinstance(raw_lich_su, list) and any(
                    isinstance(t, dict)
                    and any(k in t for k in ("cau_hoi_viet_lai", "ma_ket_qua", "ma_da_xet"))
                    for t in raw_lich_su
                )
                eff_lich_su = raw_lich_su
                if (
                    conv_id
                    and int(item.get("turn") or 1) > 1
                    and not has_structured_ls
                    and conv_history_by_id.get(conv_id)
                ):
                    eff_lich_su = conv_history_by_id[conv_id][-4:]

                t0 = time.perf_counter()
                loi_str: str | None = None
                ket_qua: dict[str, Any] = {}
                try:
                    res = xu_ly_cau_hoi_v2(
                        item["cau_hoi"],
                        so_lieu,
                        nguon,
                        ten_ban,
                        ma_dang_chon=item.get("ma_dang_chon"),
                        lich_su=eff_lich_su,
                        yeu_cau_truoc=item.get("yeu_cau_truoc"),
                        bat_dau_lai=item.get("bat_dau_lai", False),
                        che_do=mode,
                        ma_hop_le=ma_hop_le,
                        timeout_s=timeout_s,
                        use_subprocess=use_subprocess,
                    )
                    ket_qua = res["ket_qua"]
                    if (
                        conv_id
                        and ket_qua.get("trang_thai") in {"tra_loi", "thieu_du_lieu", "khong_du_dieu_kien"}
                    ):
                        hieu_c = res.get("hieu_cau") or {}
                        pv = hieu_c.get("pham_vi_su_dung") if isinstance(hieu_c.get("pham_vi_su_dung"), dict) else {}
                        yc_r = hieu_c.get("yeu_cau") if isinstance(hieu_c.get("yeu_cau"), dict) else {}
                        bang_r = ket_qua.get("bang") or []
                        sl_dung = ket_qua.get("so_lieu_da_dung") or []
                        ma_kq = list(dict.fromkeys(
                            str(r.get("ma")).strip().upper()
                            for r in bang_r
                            if isinstance(r, dict) and r.get("ma")
                        ))
                        ma_dx = list(yc_r.get("ma") or pv.get("ma") or [])
                        if not ma_dx:
                            ma_dx = list(dict.fromkeys(
                                [str(r.get("ma")).strip().upper() for r in sl_dung if isinstance(r, dict) and r.get("ma")]
                                or ma_kq
                                or [str(m).strip().upper() for m in (item.get("ma_dang_chon") or []) if str(m).strip()]
                            ))
                        nam_dx = (
                            [n for n in (yc_r.get("nam_goc"), yc_r.get("nam")) if n is not None]
                            if yc_r
                            else list(pv.get("nam") or [])
                        )
                        if not nam_dx:
                            nam_dx = list(dict.fromkeys(
                                int(r["nam"]) for r in sl_dung if isinstance(r, dict) and str(r.get("nam", "")).isdigit()
                            ))
                        ct_dx = list(yc_r.get("chi_tieu") or pv.get("chi_tieu") or [])
                        if not ct_dx:
                            ct_dx = list(dict.fromkeys(
                                str(r["chi_tieu"]) for r in sl_dung if isinstance(r, dict) and r.get("chi_tieu")
                            ))
                        conv_history_by_id.setdefault(conv_id, []).append({
                            "cau_hoi_viet_lai": str(ket_qua.get("cau_hoi_viet_lai") or hieu_c.get("cau_hoi_viet_lai") or item["cau_hoi"]),
                            "ma_da_xet": ma_dx,
                            "ma_ket_qua": ma_kq,
                            "nam": nam_dx,
                            "chi_tieu": ct_dx,
                        })
                        conv_history_by_id[conv_id] = conv_history_by_id[conv_id][-4:]
                    diem = _cham_mau_vn_bctc(
                        item,
                        ket_qua,
                        ext_mod,
                        so_lieu=so_lieu,
                        nguon=nguon,
                        ban_du_lieu=ten_ban,
                    )
                except Exception as exc:  # noqa: BLE001 — mọi lỗi tính 0 điểm trong mẫu số
                    loi_str = f"{type(exc).__name__}: {exc}"[:500]
                    diem = {
                        "pa_ok": False,
                        "ea_ok": False,
                        "hallucinated": False,
                        "abstention_pred": False,
                        "abstention_gold": item.get("gold_trang_thai") in {"hoi_lai", "ngoai_pham_vi"},
                    }

                latency_ms = round(
                    float(ket_qua.get("thoi_gian_ms") or ((time.perf_counter() - t0) * 1000.0)),
                    2,
                )
                rec = {
                    "id": item_id,
                    "suite": "vn_bctc",
                    "mode": mode,
                    "cau_hoi": item["cau_hoi"],
                    "cau_hoi_viet_lai": ket_qua.get("cau_hoi_viet_lai", item["cau_hoi"]),
                    "pandas_code": ket_qua.get("pandas_code"),
                    "so_vong_sua": int(ket_qua.get("so_vong_sua") or 0),
                    "trang_thai": ket_qua.get("trang_thai", "yeu_cau_loi"),
                    "pred": ket_qua.get("bang"),
                    "gold": item.get("gold"),
                    "pa_ok": bool(diem.get("pa_ok")),
                    "ea_ok": bool(diem.get("ea_ok")),
                    "hallucinated": bool(diem.get("hallucinated")),
                    "abstention_pred": bool(diem.get("abstention_pred")),
                    "abstention_gold": bool(diem.get("abstention_gold")),
                    "turn": item.get("turn", 1),
                    "nhom_ngon_ngu": item.get("nhom_ngon_ngu", "chuan_tv"),
                    "latency_ms": latency_ms,
                    "loi": loi_str,
                }
                log_f.write(json.dumps(rec, ensure_ascii=False, allow_nan=False) + "\n")
                log_f.flush()
                ket_qua_mode.append(rec)

        bang_tong_hop.append(_tong_hop_chi_so("vn_bctc", mode, seed, ket_qua_mode))

    return bang_tong_hop


def _chuan_hoa_ten_cot(raw_headers: list[Any]) -> list[str]:
    """Chuẩn hóa danh sách tên cột bảng list-of-lists (xử lý cột trống hoặc trùng tên)."""
    headers: list[str] = []
    seen: dict[str, int] = {}
    for idx, col in enumerate(raw_headers):
        name = str(col).strip() if col is not None else ""
        if not name:
            name = f"col_{idx}"
        if name in seen:
            seen[name] += 1
            headers.append(f"{name}_{seen[name]}")
        else:
            seen[name] = 1
            headers.append(name)
    return headers


def _chuyen_bang_sang_df(item: dict[str, Any]) -> pd.DataFrame:
    """Chuyển dữ liệu bảng từ một mẫu DataBench/ConvFinQA về `pd.DataFrame`."""
    df_direct = item.get("df")
    if isinstance(df_direct, pd.DataFrame):
        return df_direct.copy(deep=True)

    raw = item.get("table")
    if raw is None:
        raw = item.get("df_dict")
    if raw is None:
        raw = item.get("data")

    if isinstance(raw, pd.DataFrame):
        return raw.copy(deep=True)
    if isinstance(raw, dict):
        return pd.DataFrame(raw)
    if isinstance(raw, list) and raw:
        if isinstance(raw[0], dict):
            return pd.DataFrame(raw)
        if isinstance(raw[0], (list, tuple)):
            headers = _chuan_hoa_ten_cot(list(raw[0]))
            body = [list(r) for r in raw[1:]]
            n_cols = len(headers)
            aligned = [
                (r + [None] * (n_cols - len(r)))[:n_cols]
                for r in body
            ]
            return pd.DataFrame(aligned, columns=headers)
    return pd.DataFrame()


def _trich_gia_tri_du_doan_ngoai(rows: list[dict[str, Any]], dap_an_mau: Any = None) -> Any:
    """Rút gọn đầu ra `list[dict]` của Sandbox về dạng scalar / list khớp đáp án bảng ngoài."""
    if not rows:
        return [] if isinstance(dap_an_mau, list) else None
    if len(rows) == 1 and isinstance(rows[0], dict) and len(rows[0]) == 1:
        val = next(iter(rows[0].values()))
        if isinstance(dap_an_mau, list) and not isinstance(val, list):
            return [val]
        return val
    if all(isinstance(r, dict) and len(r) == 1 for r in rows):
        return [next(iter(r.values())) for r in rows]
    return rows


def _an_toan_json(val: Any) -> Any:
    """Đảm bảo giá trị ghi log JSONL không chứa `NaN`/`Inf` hay scalar numpy."""
    if val is None or isinstance(val, (bool, str, int)):
        return val
    if hasattr(val, "item") and callable(val.item):
        try:
            val = val.item()
        except Exception:  # noqa: BLE001
            pass
    if isinstance(val, float):
        return val if math.isfinite(val) else None
    if isinstance(val, list):
        return [_an_toan_json(x) for x in val]
    if isinstance(val, tuple):
        return [_an_toan_json(x) for x in val]
    if isinstance(val, dict):
        return {str(k): _an_toan_json(v) for k, v in val.items()}
    return val if isinstance(val, (bool, str, int)) else str(val)


def _chuyen_so_thuc(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val) if math.isfinite(float(val)) else None
    s = str(val).strip().replace(" ", "").replace(",", "").replace("$", "").rstrip("%")
    try:
        num = float(s)
        return num if math.isfinite(num) else None
    except ValueError:
        return None


def _cham_mau_ngoai(pred_val: Any, gold_val: Any, ext_mod: Any | None) -> bool:
    """Chấm Execution Accuracy cho DataBench Lite / ConvFinQA (hỗ trợ quy đổi `%`)."""
    khop_fn = getattr(ext_mod, "khop_gia_tri", None) if ext_mod is not None else None

    def _match(a: Any, b: Any) -> bool:
        if callable(khop_fn):
            return bool(khop_fn(a, b))
        if isinstance(b, bool) or isinstance(a, bool):
            return bool(a) is bool(b)
        sa, sb = _chuyen_so_thuc(a), _chuyen_so_thuc(b)
        if sa is not None and sb is not None:
            return math.isclose(sa, sb, rel_tol=1e-3, abs_tol=1e-2)
        if isinstance(b, list) and isinstance(a, list):
            return len(a) == len(b) and all(_match(x, y) for x, y in zip(a, b))
        return str(a or "").strip().lower() == str(b or "").strip().lower()

    if _match(pred_val, gold_val):
        return True

    # Hỗ trợ lệch tỷ lệ 100x giữa số thập phân (0.25) và phần trăm ("25%") ở ConvFinQA
    if isinstance(gold_val, str) and "%" in gold_val:
        p_num = _chuyen_so_thuc(pred_val)
        if p_num is not None and _match(p_num * 100.0, gold_val):
            return True
    if isinstance(pred_val, str) and "%" in pred_val:
        g_num = _chuyen_so_thuc(gold_val)
        p_num = _chuyen_so_thuc(pred_val)
        if g_num is not None and p_num is not None and _match(p_num / 100.0, g_num):
            return True
    return False


def _tai_mau_ngoai(
    suite: str,
    ext_mod: Any,
    *,
    seed: int,
    limit: int | None,
    external_file: str | None,
) -> list[dict[str, Any]]:
    """Nạp dữ liệu DataBench Lite / ConvFinQA tương thích linh hoạt chữ ký `external_eval.py`."""
    fn_name = "nap_databench_lite" if suite == "databench_lite" else "nap_convfinqa_dev"
    loader = getattr(ext_mod, fn_name, None)
    if not callable(loader):
        raise RuntimeError(f"`danh_gia/external_eval.py` chưa có hàm `{fn_name}`.")

    sig = inspect.signature(loader)
    params = sig.parameters
    kwargs: dict[str, Any] = {}

    if "seed" in params:
        kwargs["seed"] = seed

    if limit is not None:
        if "gioi_han" in params:
            kwargs["gioi_han"] = limit
        elif "gioi_han_luot" in params:
            kwargs["gioi_han_luot"] = limit
        elif "limit" in params:
            kwargs["limit"] = limit

    resolved_file = external_file
    if suite == "convfinqa" and not resolved_file:
        path_param = params.get("duong_dan")
        if path_param is not None and path_param.default is inspect.Parameter.empty:
            for candidate in (
                ROOT_DIR / "danh_gia" / "convfinqa_dev.json",
                ROOT_DIR / "data" / "convfinqa_dev.json",
            ):
                if candidate.is_file():
                    resolved_file = str(candidate)
                    break
            if not resolved_file:
                raise RuntimeError(
                    "Chưa tìm thấy tệp ConvFinQA dev. Vui lòng truyền `--external-file <path/to/dev.json>`."
                )

    if resolved_file:
        if "duong_dan" in params:
            kwargs["duong_dan"] = resolved_file
        elif "path" in params:
            kwargs["path"] = resolved_file

    return list(loader(**kwargs))


def _chuan_hoa_item_ngoai(item: dict[str, Any], suite: str, idx: int) -> dict[str, Any]:
    doc_id = str(item.get("doc_id") or item.get("id") or f"{suite}_{idx:03d}")
    turn = int(item.get("turn", 1))
    item_id = str(item.get("id") or (f"{doc_id}_t{turn}" if suite == "convfinqa" else doc_id))
    cau_hoi = str(item.get("question") or item.get("cau_hoi") or "")
    gold = item.get("answer") if "answer" in item else item.get("gold")
    lich_su = item.get("history") if item.get("history") is not None else item.get("lich_su")
    ngu_canh = item.get("context") if item.get("context") is not None else item.get("ngu_canh")
    return {
        "id": item_id,
        "cau_hoi": cau_hoi,
        "gold": gold,
        "lich_su": lich_su,
        "ngu_canh": ngu_canh,
        "turn": turn,
        "df_item": _chuyen_bang_sang_df(item),
    }


def chay_external_suite(
    suite: str,
    modes: list[str],
    *,
    seed: int,
    limit: int | None,
    log_dir: Path,
    resume: bool,
    timeout_s: float = 3.0,
    use_subprocess: bool = False,
    max_vong_sua: int = 2,
    external_file: str | None = None,
    input_file: str | None = None,
    items: list[dict[str, Any]] | None = None,
    llm_fn: Any | None = None,
    ollama_fn: Any | None = None,
    ollama_ready_fn: Any | None = None,
) -> list[dict[str, Any]]:
    """Chạy đánh giá bảng ngoài (DataBench Lite / ConvFinQA) trực tiếp qua `sinh_pandas_bang_ngoai()`."""
    _dat_seed(seed)
    ext_mod = _tai_external_eval()
    resolved_external_file = external_file if external_file is not None else input_file
    if items is None:
        if ext_mod is None:
            raise RuntimeError(
                f"Chưa tìm thấy `danh_gia/external_eval.py` để chạy suite `{suite}`. "
                "Cần đồng bộ nhánh của Hưởng hoặc truyền `items` trực tiếp."
            )
        raw_items = _tai_mau_ngoai(
            suite, ext_mod, seed=seed, limit=limit, external_file=resolved_external_file
        )
    else:
        raw_items = list(items)
        if limit is not None and limit < len(raw_items):
            raw_items = raw_items[:limit]

    chuan_items = [_chuan_hoa_item_ngoai(it, suite, idx) for idx, it in enumerate(raw_items, start=1)]
    log_dir.mkdir(parents=True, exist_ok=True)
    bang_tong_hop: list[dict[str, Any]] = []

    for mode in modes:
        log_path = log_dir / f"{suite}_{mode}_preds.jsonl"
        da_chay = _doc_jsonl_da_chay(log_path) if resume else {}
        open_mode = "a" if resume and log_path.is_file() else "w"
        ket_qua_mode: list[dict[str, Any]] = []

        with log_path.open(open_mode, encoding="utf-8") as log_f:
            for item in chuan_items:
                item_id = item["id"]
                if resume and item_id in da_chay:
                    ket_qua_mode.append(da_chay[item_id])
                    continue

                t0 = time.perf_counter()
                loi_str: str | None = None
                pandas_code: str | None = None
                cau_hoi_viet_lai = item["cau_hoi"]
                so_vong_sua = 0
                trang_thai = "yeu_cau_loi"
                pred_val: Any = None
                ea_ok = False
                pa_ok = False
                hallucinated = False
                df_item: pd.DataFrame = item["df_item"]

                try:
                    nlp_res = sinh_pandas_bang_ngoai(
                        cau_hoi=item["cau_hoi"],
                        df_hoac_schema=df_item,
                        lich_su=item["lich_su"],
                        ngu_canh=item["ngu_canh"],
                        che_do=mode,
                        so_dong_mau=5,
                        llm_fn=llm_fn,
                        ollama_fn=ollama_fn,
                        ollama_ready_fn=ollama_ready_fn,
                    )
                    cau_hoi_viet_lai = str(nlp_res.get("cau_hoi_viet_lai") or item["cau_hoi"])

                    if mode == "direct_cot":
                        trang_thai = "tra_loi"
                        if "dap_an" in nlp_res:
                            pred_val = nlp_res["dap_an"]
                        else:
                            pred_val = _trich_gia_tri_du_doan_ngoai(
                                list(nlp_res.get("bang") or []), item["gold"]
                            )
                        ea_ok = _cham_mau_ngoai(pred_val, item["gold"], ext_mod)
                        pa_ok = False
                        hallucinated = not ea_ok
                    else:
                        pandas_code = nlp_res.get("pandas_code")
                        if not pandas_code:
                            raise ValueError("LLM không trả về `pandas_code` hợp lệ cho bảng ngoài.")

                        last_exec_err: Exception | None = None
                        rows: list[dict[str, Any]] | None = None
                        schema_summary = {"table_summary": tom_tat_bang_ngoai(df_item, so_dong_mau=5)}

                        for attempt in range(max_vong_sua + 1):
                            try:
                                rows = thuc_thi_sandbox(
                                    pandas_code,
                                    df_item,
                                    timeout_s=timeout_s,
                                    use_subprocess=use_subprocess,
                                )
                                last_exec_err = None
                                break
                            except Exception as exec_exc:  # noqa: BLE001
                                last_exec_err = exec_exc
                                if attempt >= max_vong_sua:
                                    break
                                so_vong_sua += 1
                                fix_res = sua_code_pandas(
                                    cau_hoi=cau_hoi_viet_lai,
                                    code_cu=pandas_code,
                                    thong_bao_loi=f"{type(exec_exc).__name__}: {exec_exc}",
                                    schema_info=schema_summary,
                                    backend=mode,
                                    la_bang_ngoai=True,
                                    llm_fn=llm_fn,
                                    ollama_fn=ollama_fn,
                                    ollama_ready_fn=ollama_ready_fn,
                                )
                                new_code = fix_res.get("pandas_code")
                                if not new_code:
                                    raise ValueError("Self-Correction không trả về `pandas_code` hợp lệ.") from exec_exc
                                pandas_code = new_code

                        if last_exec_err is not None or rows is None:
                            raise RuntimeError(
                                f"{type(last_exec_err).__name__}: {last_exec_err}"
                            ) from last_exec_err

                        trang_thai = "tra_loi"
                        pred_val = _trich_gia_tri_du_doan_ngoai(rows, item["gold"])
                        ea_ok = _cham_mau_ngoai(pred_val, item["gold"], ext_mod)
                        pa_ok = ea_ok
                except Exception as exc:  # noqa: BLE001 — mọi lỗi tính 0 điểm trong mẫu số
                    loi_str = f"{type(exc).__name__}: {exc}"[:500]
                    trang_thai = "yeu_cau_loi"
                    ea_ok = False
                    pa_ok = False

                latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                rec = {
                    "id": item_id,
                    "suite": suite,
                    "mode": mode,
                    "cau_hoi": item["cau_hoi"],
                    "cau_hoi_viet_lai": cau_hoi_viet_lai,
                    "pandas_code": pandas_code,
                    "so_vong_sua": so_vong_sua,
                    "trang_thai": trang_thai,
                    "pred": _an_toan_json(pred_val),
                    "gold": _an_toan_json(item["gold"]),
                    "pa_ok": bool(pa_ok),
                    "ea_ok": bool(ea_ok),
                    "hallucinated": bool(hallucinated),
                    "abstention_pred": False,
                    "abstention_gold": False,
                    "turn": item["turn"],
                    "latency_ms": latency_ms,
                    "loi": loi_str,
                }
                log_f.write(json.dumps(rec, ensure_ascii=False, allow_nan=False) + "\n")
                log_f.flush()
                ket_qua_mode.append(rec)

        bang_tong_hop.append(_tong_hop_chi_so(suite, mode, seed, ket_qua_mode))

    return bang_tong_hop


def ghi_csv_tong_hop(out_path: Path, rows: list[dict[str, Any]]) -> None:
    ext_mod = _tai_external_eval()
    if ext_mod is not None and callable(getattr(ext_mod, "xuat_bao_cao_csv", None)):
        ext_mod.xuat_bao_cao_csv(rows, out_path)
        return
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        return
    fieldnames = list(rows[0].keys())
    with out_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", required=True, choices=VALID_SUITES)
    parser.add_argument("--modes", default="rule", help="Danh sách chế độ cách nhau bởi dấu phẩy")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--data-dir", default=None)
    parser.add_argument("--golden-file", default=None)
    parser.add_argument(
        "--external-file",
        "--input-file",
        dest="external_file",
        default=None,
        help="Tệp JSON/JSONL/ZIP cục bộ cho databench_lite / convfinqa",
    )
    parser.add_argument("--log-dir", default=str(ROOT_DIR / "danh_gia" / "logs"))
    parser.add_argument("--out", required=True)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--timeout", type=float, default=3.0)
    parser.add_argument("--max-vong-sua", type=int, default=2)
    parser.add_argument("--use-subprocess", action="store_true")
    args = parser.parse_args(argv)

    modes = [m.strip() for m in args.modes.split(",") if m.strip()]
    invalid = [m for m in modes if m not in VALID_MODES]
    if invalid:
        parser.error(f"Chế độ không hợp lệ: {invalid}. Hợp lệ: {VALID_MODES}")

    log_dir = Path(args.log_dir)
    if args.suite == "vn_bctc":
        rows = chay_suite_vn_bctc(
            modes,
            seed=args.seed,
            limit=args.limit,
            data_dir=args.data_dir,
            golden_file=args.golden_file,
            log_dir=log_dir,
            resume=args.resume,
            timeout_s=args.timeout,
            use_subprocess=args.use_subprocess,
        )
    else:
        rows = chay_external_suite(
            args.suite,
            modes,
            seed=args.seed,
            limit=args.limit,
            log_dir=log_dir,
            resume=args.resume,
            timeout_s=args.timeout,
            use_subprocess=args.use_subprocess,
            max_vong_sua=args.max_vong_sua,
            external_file=args.external_file,
        )

    out_path = Path(args.out)
    ghi_csv_tong_hop(out_path, rows)
    print(json.dumps(rows, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
