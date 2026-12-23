"""CLI thực nghiệm tái lập (seed=42, temperature=0.0) cho VN-BCTC, DataBench Lite & ConvFinQA.

Ví dụ chạy từ thư mục gốc dự án:
    python scripts/run_eval.py --suite vn_bctc --modes rule,direct_cot,llm_api,qlora_local,hybrid --seed 42 --out danh_gia/ket_qua_ablation.csv
    python scripts/run_eval.py --suite databench_lite --limit 250 --modes llm_api,qlora_local --seed 42 --out danh_gia/ket_qua_databench.csv
    python scripts/run_eval.py --suite convfinqa --limit 200 --modes llm_api,qlora_local --seed 42 --out danh_gia/ket_qua_convfinqa.csv
"""

from __future__ import annotations

import argparse
import csv
import importlib
import json
import math
import os
from pathlib import Path
import random
import sys
import time
from typing import Any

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

from src.tinh_so.du_lieu import nap_danh_muc_ma, nap_du_lieu
from src.tinh_so.ket_noi import xu_ly_cau_hoi_v2
from src.tinh_so.sandbox_pandas import thuc_thi_sandbox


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


def _cham_mau_vn_bctc(
    item: dict[str, Any],
    ket_qua: dict[str, Any],
    ext_mod: Any | None,
) -> dict[str, Any]:
    """Chấm PA, EA, Hallucination và Abstention cho một mẫu VN-BCTC."""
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
        pred_ma = {row.get("ma") for row in bang if isinstance(row, dict) and "ma" in row}
        gold_ma = {
            (g.get("ma") if isinstance(g, dict) else g)
            for g in gold
        }
        ea_ok = pred_ma == gold_ma
    elif isinstance(gold, dict):
        # Fallback khi smoke-test với cau_thu.csv (gold là cấu trúc yeu_cau mong đợi)
        ea_ok = pred_tt == "tra_loi"
    else:
        ea_ok = pred_tt == "tra_loi"

    pa_ok = ea_ok and (ket_qua.get("che_do_nlp") != "direct_cot")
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

        with log_path.open(open_mode, encoding="utf-8") as log_f:
            for item in items:
                item_id = item["id"]
                if resume and item_id in da_chay:
                    ket_qua_mode.append(da_chay[item_id])
                    continue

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
                        lich_su=item.get("lich_su"),
                        yeu_cau_truoc=item.get("yeu_cau_truoc"),
                        bat_dau_lai=item.get("bat_dau_lai", False),
                        che_do=mode,
                        ma_hop_le=ma_hop_le,
                        timeout_s=timeout_s,
                        use_subprocess=use_subprocess,
                    )
                    ket_qua = res["ket_qua"]
                    diem = _cham_mau_vn_bctc(item, ket_qua, ext_mod)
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


def _bang_sang_dataframe(table_obj: Any) -> pd.DataFrame:
    """Chuyển bảng từ DataBench/ConvFinQA (list[list], list[dict], dict) sang DataFrame."""
    if isinstance(table_obj, pd.DataFrame):
        return table_obj.copy()
    if isinstance(table_obj, list) and table_obj:
        if isinstance(table_obj[0], dict):
            return pd.DataFrame(table_obj)
        if isinstance(table_obj[0], list) and len(table_obj) >= 2:
            headers = [str(h).strip() or f"col_{i}" for i, h in enumerate(table_obj[0])]
            return pd.DataFrame(table_obj[1:], columns=headers)
    if isinstance(table_obj, dict):
        return pd.DataFrame(table_obj)
    return pd.DataFrame()


def _trich_gia_tri_du_doan(bang: list[dict[str, Any]] | None) -> Any:
    if not bang:
        return None
    if len(bang) == 1 and isinstance(bang[0], dict):
        vals = list(bang[0].values())
        return vals[-1] if vals else None
    return bang


def chay_external_suite(
    suite: str,
    modes: list[str],
    *,
    seed: int,
    limit: int | None,
    input_file: str | None,
    log_dir: Path,
    resume: bool,
    timeout_s: float,
    use_subprocess: bool,
) -> list[dict[str, Any]]:
    """Nạp đề và chấm chuẩn qua `danh_gia/external_eval.py` của Hưởng."""
    _dat_seed(seed)
    ext_mod = _tai_external_eval()
    if ext_mod is None:
        raise RuntimeError(
            f"Chưa tìm thấy `danh_gia/external_eval.py` để chạy suite `{suite}`."
        )

    if suite == "databench_lite":
        gioi_han = limit if limit is not None else 250
        items = ext_mod.nap_databench_lite(input_file, gioi_han=gioi_han, seed=seed)
    elif suite == "convfinqa":
        if not input_file:
            default_cfq = ROOT_DIR / "danh_gia" / "convfinqa_dev.json"
            if not default_cfq.is_file():
                raise RuntimeError(
                    "Cần truyền `--input-file <đường_dẫn_convfinqa_dev.json>` "
                    "hoặc đặt tệp tại `danh_gia/convfinqa_dev.json`."
                )
            input_file = str(default_cfq)
        gioi_han = limit if limit is not None else 200
        items = ext_mod.nap_convfinqa_dev(input_file, gioi_han_luot=gioi_han, seed=seed)
    else:
        raise ValueError(f"External suite không hợp lệ: {suite}")

    from src.hieu_cau.bo_dinh_tuyen import dinh_tuyen

    khop_fn = ext_mod.khop_gia_tri
    log_dir.mkdir(parents=True, exist_ok=True)
    bang_tong_hop: list[dict[str, Any]] = []

    for mode in modes:
        log_path = log_dir / f"{suite}_{mode}_preds.jsonl"
        da_chay = _doc_jsonl_da_chay(log_path) if resume else {}
        open_mode = "a" if resume and log_path.is_file() else "w"
        ket_qua_mode: list[dict[str, Any]] = []

        with log_path.open(open_mode, encoding="utf-8") as log_f:
            for idx, item in enumerate(items, start=1):
                item_id = str(item.get("id") or f"{suite}_{item.get('doc_id', idx)}_{item.get('turn', idx)}")
                if resume and item_id in da_chay:
                    ket_qua_mode.append(da_chay[item_id])
                    continue

                question = str(item.get("question") or item.get("cau_hoi") or "")
                gold = item.get("answer") if "answer" in item else item.get("gold")
                history = item.get("history") or []
                df_item = _bang_sang_dataframe(item.get("table"))

                t0 = time.perf_counter()
                loi_str: str | None = None
                pred_val: Any = None
                pandas_code: str | None = None
                cau_hoi_viet_lai = question
                ea_ok = False
                pa_ok = False
                hallucinated = False

                try:
                    phan_hoi = dinh_tuyen(
                        cau_hoi=question,
                        lich_su=history,
                        che_do=mode,
                    )
                    cau_hoi_viet_lai = str(phan_hoi.get("cau_hoi_viet_lai") or question)
                    pandas_code = phan_hoi.get("pandas_code")
                    if mode == "direct_cot":
                        pred_val = phan_hoi.get("dap_an") or _trich_gia_tri_du_doan(phan_hoi.get("bang"))
                    elif isinstance(pandas_code, str) and pandas_code.strip():
                        bang = thuc_thi_sandbox(
                            pandas_code,
                            df_item,
                            timeout_s=timeout_s,
                            use_subprocess=use_subprocess,
                        )
                        pred_val = _trich_gia_tri_du_doan(bang)
                    ea_ok = bool(khop_fn(pred_val, gold))
                    pa_ok = ea_ok and (mode != "direct_cot")
                    hallucinated = (mode == "direct_cot") and not ea_ok
                except Exception as exc:  # noqa: BLE001 — mọi lỗi tính 0 điểm trong mẫu số
                    loi_str = f"{type(exc).__name__}: {exc}"[:500]

                latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                rec = {
                    "id": item_id,
                    "suite": suite,
                    "mode": mode,
                    "cau_hoi": question,
                    "cau_hoi_viet_lai": cau_hoi_viet_lai,
                    "pandas_code": pandas_code,
                    "so_vong_sua": 0,
                    "pred": pred_val,
                    "gold": gold,
                    "pa_ok": pa_ok,
                    "ea_ok": ea_ok,
                    "hallucinated": hallucinated,
                    "abstention_pred": False,
                    "abstention_gold": False,
                    "turn": int(item.get("turn", 1)),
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
    parser.add_argument("--input-file", default=None, help="Tệp JSON/JSONL cục bộ cho databench_lite / convfinqa")
    parser.add_argument("--log-dir", default=str(ROOT_DIR / "danh_gia" / "logs"))
    parser.add_argument("--out", required=True)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--timeout", type=float, default=3.0)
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
            input_file=args.input_file,
            log_dir=log_dir,
            resume=args.resume,
            timeout_s=args.timeout,
            use_subprocess=args.use_subprocess,
        )

    out_path = Path(args.out)
    ghi_csv_tong_hop(out_path, rows)
    print(json.dumps(rows, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
