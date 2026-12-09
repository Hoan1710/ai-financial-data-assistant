"""Bộ nạp dữ liệu và hàm tính thước đo đánh giá cho Ngày 2–5.

Hỗ trợ 3 tập đánh giá:
1. VN-BCTC (100 câu golden_test_100.json & 24 câu kín)
2. DataBench Lite (250 câu dev)
3. ConvFinQA dev (~200 lượt hội thoại)
"""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path
import random
import statistics
from typing import Any


SEED_MAC_DINH = 42
ABSTAIN_STATES = {"can_hoi_lai", "ngoai_pham_vi", "hoi_lai"}


def chuan_hoa_so(val: Any) -> float | None:
    """Chuyển giá trị số/chuỗi số về float; trả None nếu không phải số."""
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val) if math.isfinite(float(val)) else None
    s = str(val).strip().replace(" ", "")
    if not s:
        return None
    # Hỗ trợ định dạng Việt Nam (1.234,56) và chuẩn quốc tế (1,234.56)
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    s = s.rstrip("%")
    try:
        num = float(s)
        return num if math.isfinite(num) else None
    except ValueError:
        return None


def khop_gia_tri(du_doan: Any, dap_an: Any, rel_tol: float = 1e-3, abs_tol: float = 1e-2) -> bool:
    """So sánh kết quả thực thi (Execution Accuracy) hỗ trợ số, bool, list và chuỗi."""
    if isinstance(dap_an, bool) or isinstance(du_doan, bool):
        return bool(du_doan) is bool(dap_an)

    so_dd = chuan_hoa_so(du_doan)
    so_da = chuan_hoa_so(dap_an)
    if so_dd is not None and so_da is not None:
        return math.isclose(so_dd, so_da, rel_tol=rel_tol, abs_tol=abs_tol)

    if isinstance(dap_an, list) and isinstance(du_doan, list):
        if len(dap_an) != len(du_doan):
            return False
        return all(khop_gia_tri(a, b, rel_tol=rel_tol, abs_tol=abs_tol) for a, b in zip(du_doan, dap_an))

    return str(du_doan or "").strip().lower() == str(dap_an or "").strip().lower()


def tinh_execution_accuracy(ket_qua_ds: list[dict[str, Any]]) -> float:
    """Tính Execution Accuracy (EA) trên toàn bộ mẫu số (lỗi/timeout tính 0)."""
    if not ket_qua_ds:
        return 0.0
    dung = sum(
        1
        for item in ket_qua_ds
        if not item.get("loi") and khop_gia_tri(item.get("du_doan"), item.get("dap_an"))
    )
    return round(dung / len(ket_qua_ds) * 100.0, 2)


def tinh_program_accuracy(ket_qua_ds: list[dict[str, Any]]) -> float:
    """Tính Program Accuracy (PA): kiểm tra đúng hàm/công thức hoặc đúng chỉ tiêu & phép."""
    if not ket_qua_ds:
        return 0.0
    dung = 0
    for item in ket_qua_ds:
        if item.get("loi"):
            continue
        if "program_dung" in item:
            if item["program_dung"]:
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
        pred_abstain = str(item.get("trang_thai_du_doan") or "") in ABSTAIN_STATES
        gold_abstain = str(item.get("trang_thai_mong_doi") or "") in ABSTAIN_STATES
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
    ao_giac = sum(1 for item in ket_qua_ds if bool(item.get("ao_giac")))
    return round(ao_giac / len(ket_qua_ds) * 100.0, 2)


def tong_hop_chi_so(ket_qua_ds: list[dict[str, Any]]) -> dict[str, Any]:
    """Tổng hợp toàn bộ thước đo chuẩn cho bảng Ablation."""
    latencies = [
        float(item["thoi_gian_ms"])
        for item in ket_qua_ds
        if item.get("thoi_gian_ms") is not None
    ]
    abstain = tinh_abstention_f1(ket_qua_ds)
    return {
        "tong_mau": len(ket_qua_ds),
        "execution_accuracy_pct": tinh_execution_accuracy(ket_qua_ds),
        "program_accuracy_pct": tinh_program_accuracy(ket_qua_ds),
        "hallucination_rate_pct": tinh_hallucination_rate(ket_qua_ds),
        "abstention_f1_pct": abstain["f1"],
        "latency_mean_ms": round(statistics.mean(latencies), 2) if latencies else 0.0,
        "latency_median_ms": round(statistics.median(latencies), 2) if latencies else 0.0,
    }


def nap_vn_bctc(duong_dan: str | Path) -> list[dict[str, Any]]:
    """Nạp bộ câu hỏi VN-BCTC từ tệp JSON (ví dụ `golden_test_100.json`)."""
    p = Path(duong_dan)
    data = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError(f"Tệp {p} phải chứa danh sách câu hỏi JSON.")
    return data


def nap_databench_lite(
    duong_dan: str | Path | None = None,
    *,
    gioi_han: int = 250,
    seed: int = SEED_MAC_DINH,
) -> list[dict[str, Any]]:
    """Nạp DataBench Lite (tối đa 250 câu dev) từ JSON/JSONL cục bộ hoặc HuggingFace."""
    records: list[dict[str, Any]] = []
    if duong_dan is not None:
        p = Path(duong_dan)
        if p.suffix.lower() == ".jsonl":
            records = [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]
        else:
            records = json.loads(p.read_text(encoding="utf-8"))
    else:
        try:
            from datasets import load_dataset  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "Chưa có tệp cục bộ và chưa cài thư viện `datasets` để tải DataBench Lite."
            ) from exc
        ds = load_dataset("cardiffnlp/databench", name="lite", split="dev")
        records = [dict(row) for row in ds]

    rng = random.Random(seed)
    if len(records) > gioi_han:
        records = rng.sample(records, gioi_han)
    return records


def nap_convfinqa_dev(
    duong_dan: str | Path,
    *,
    gioi_han_luot: int = 200,
    seed: int = SEED_MAC_DINH,
) -> list[dict[str, Any]]:
    """Nạp ConvFinQA `dev.json` và trải phẳng thành từng lượt kèm lịch sử hội thoại."""
    p = Path(duong_dan)
    raw = json.loads(p.read_text(encoding="utf-8"))
    turns: list[dict[str, Any]] = []
    for doc in raw:
        qa_list = doc.get("qa") or []
        if not qa_list and isinstance(doc.get("annotation"), dict):
            ann = doc["annotation"]
            qs = ann.get("cur_dial") or []
            ans = ann.get("cur_ans") or []
            qa_list = [{"question": q, "answer": a} for q, a in zip(qs, ans)]
        lich_su: list[dict[str, str]] = []
        for idx, qa in enumerate(qa_list, start=1):
            turns.append({
                "doc_id": doc.get("id", ""),
                "turn": idx,
                "question": qa.get("question", ""),
                "answer": qa.get("answer"),
                "history": list(lich_su),
                "table": doc.get("table"),
            })
            lich_su.append({"question": str(qa.get("question", "")), "answer": str(qa.get("answer", ""))})

    rng = random.Random(seed)
    if len(turns) > gioi_han_luot:
        turns = rng.sample(turns, gioi_han_luot)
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
