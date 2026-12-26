"""Bộ nạp dữ liệu và hàm tính thước đo đánh giá cho Ngày 2–5.

Hỗ trợ 3 tập đánh giá:
1. VN-BCTC (100 câu golden_test_100.json & 24 câu kín)
2. DataBench Lite (250 câu dev)
3. ConvFinQA dev (~200 lượt hội thoại)
"""

from __future__ import annotations

import ast
import csv
import json
import math
from pathlib import Path
import random
import statistics
from typing import Any
import zipfile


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


_BOOL_TRUE = {"true", "yes", "1"}
_BOOL_FALSE = {"false", "no", "0"}


def _chuan_hoa_bool(val: Any) -> bool | None:
    if isinstance(val, bool):
        return val
    s = str(val or "").strip().lower()
    if s in _BOOL_TRUE:
        return True
    if s in _BOOL_FALSE:
        return False
    return None


def _thu_parse_list(val: Any) -> list[Any] | None:
    if isinstance(val, list):
        return val
    if isinstance(val, str):
        s = val.strip()
        if s.startswith("[") and s.endswith("]"):
            try:
                parsed = ast.literal_eval(s)
                if isinstance(parsed, list):
                    return parsed
            except (SyntaxError, ValueError):
                return None
    return None


def khop_gia_tri(du_doan: Any, dap_an: Any, rel_tol: float = 1e-3, abs_tol: float = 1e-2) -> bool:
    """So sánh kết quả thực thi (Execution Accuracy) hỗ trợ số, bool (kể cả chuỗi), list và chuỗi."""
    if isinstance(dap_an, bool) or isinstance(du_doan, bool):
        ba = _chuan_hoa_bool(dap_an)
        bd = _chuan_hoa_bool(du_doan)
        if ba is not None and bd is not None:
            return bd is ba
        return bool(du_doan) is bool(dap_an)

    if isinstance(dap_an, str) and isinstance(du_doan, str):
        ba = _chuan_hoa_bool(dap_an)
        bd = _chuan_hoa_bool(du_doan)
        if ba is not None and bd is not None and dap_an.strip().lower() in (_BOOL_TRUE | _BOOL_FALSE):
            if dap_an.strip().lower() not in {"0", "1"}:
                return bd is ba

    so_dd = chuan_hoa_so(du_doan)
    so_da = chuan_hoa_so(dap_an)
    if so_dd is not None and so_da is not None:
        return math.isclose(so_dd, so_da, rel_tol=rel_tol, abs_tol=abs_tol)

    list_da = _thu_parse_list(dap_an)
    list_dd = _thu_parse_list(du_doan)
    if list_da is not None and list_dd is not None:
        if len(list_da) != len(list_dd):
            return False
        return all(khop_gia_tri(a, b, rel_tol=rel_tol, abs_tol=abs_tol) for a, b in zip(list_dd, list_da))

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
    data = json.loads(p.read_text(encoding="utf-8-sig"))
    if not isinstance(data, list):
        raise ValueError(f"Tệp {p} phải chứa danh sách câu hỏi JSON.")
    return data


def _parse_databench_answer(val: Any) -> Any:
    if not isinstance(val, str):
        return val
    s = val.strip()
    if s.lower() == "true":
        return True
    if s.lower() == "false":
        return False
    if s.startswith("[") and s.endswith("]"):
        try:
            return ast.literal_eval(s)
        except (SyntaxError, ValueError):
            return val
    try:
        return float(s) if "." in s else int(s)
    except ValueError:
        return val


def nap_databench_lite(
    duong_dan: str | Path | None = None,
    *,
    gioi_han: int = 250,
    seed: int = SEED_MAC_DINH,
    load_tables: bool = True,
) -> list[dict[str, Any]]:
    """Nạp DataBench Lite (`cardiffnlp/databench`, config `semeval`, split `dev`), lấy mẫu phân tầng kèm bảng parquet."""
    rng = random.Random(seed)
    records: list[dict[str, Any]] = []
    from_hf = False

    if duong_dan is not None:
        p = Path(duong_dan)
        if p.suffix.lower() == ".jsonl":
            records = [json.loads(line) for line in p.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
        else:
            records = json.loads(p.read_text(encoding="utf-8-sig"))
    else:
        try:
            from datasets import load_dataset  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "Chưa có tệp cục bộ và chưa cài thư viện `datasets` để tải DataBench Lite."
            ) from exc
        ds = load_dataset("cardiffnlp/databench", name="semeval", split="dev")
        records = [dict(row) for row in ds]
        from_hf = True

    # Lấy mẫu phân tầng theo `type` (boolean, number, category, list[category], list[number])
    if len(records) > gioi_han:
        by_type: dict[str, list[dict[str, Any]]] = {}
        for rec in records:
            by_type.setdefault(str(rec.get("type") or "unknown"), []).append(rec)
        sampled: list[dict[str, Any]] = []
        types_sorted = sorted(by_type.keys())
        for t in types_sorted:
            rng.shuffle(by_type[t])
        quota_rem = gioi_han
        total_avail = len(records)
        leftovers: list[dict[str, Any]] = []
        for idx, t in enumerate(types_sorted):
            bucket = by_type[t]
            if idx == len(types_sorted) - 1:
                take = min(len(bucket), quota_rem)
            else:
                take = min(len(bucket), max(1, round(len(bucket) / total_avail * gioi_han)))
                take = min(take, quota_rem)
            sampled.extend(bucket[:take])
            leftovers.extend(bucket[take:])
            quota_rem -= take
        if quota_rem > 0 and leftovers:
            rng.shuffle(leftovers)
            sampled.extend(leftovers[:quota_rem])
        records = sampled

    if from_hf and load_tables:
        import pandas as pd
        from huggingface_hub import hf_hub_download

        table_cache: dict[str, pd.DataFrame] = {}
        for rec in records:
            ds_id = str(rec.get("dataset") or "").strip()
            if not ds_id:
                continue
            if ds_id not in table_cache:
                parquet_path = hf_hub_download(
                    "cardiffnlp/databench",
                    f"data/{ds_id}/sample.parquet",
                    repo_type="dataset",
                )
                table_cache[ds_id] = pd.read_parquet(parquet_path)
            rec["df"] = table_cache[ds_id]
            raw_ans = rec.get("sample_answer") if rec.get("sample_answer") is not None else rec.get("answer")
            rec["answer"] = _parse_databench_answer(raw_ans)

    return records


def nap_convfinqa_dev(
    duong_dan: str | Path,
    *,
    gioi_han_luot: int = 200,
    seed: int = SEED_MAC_DINH,
    max_context_chars: int = 1200,
) -> list[dict[str, Any]]:
    """Nạp ConvFinQA `dev.json` (hoặc `.zip` chứa `data/dev.json`), giữ nguyên chuỗi hội thoại & context."""
    p = Path(duong_dan)
    if p.suffix.lower() == ".zip":
        with zipfile.ZipFile(p) as zf:
            candidates = [n for n in zf.namelist() if n.endswith("/dev.json") or n == "dev.json"]
            if not candidates:
                raise FileNotFoundError(f"Không tìm thấy `dev.json` bên trong tệp zip: {p}")
            raw = json.loads(zf.read(candidates[0]).decode("utf-8-sig"))
    else:
        raw = json.loads(p.read_text(encoding="utf-8-sig"))

    # Lấy mẫu theo nhóm hội thoại (conversation-grouped) để bảo toàn chuỗi Turn 1..N
    docs = list(raw)
    rng = random.Random(seed)
    rng.shuffle(docs)

    turns: list[dict[str, Any]] = []
    for doc in docs:
        if len(turns) >= gioi_han_luot:
            break
        qa_list: list[dict[str, Any]] = []
        ann = doc.get("annotation") if isinstance(doc.get("annotation"), dict) else {}
        if isinstance(ann.get("dialogue_break"), list) and ann["dialogue_break"]:
            qs = ann["dialogue_break"]
            ans = ann.get("exe_ans_list") or ann.get("answer_list") or []
            qa_list = [
                {"question": str(q), "answer": ans[i] if i < len(ans) else None}
                for i, q in enumerate(qs)
            ]
        elif isinstance(doc.get("qa"), list) and doc["qa"]:
            qa_list = [q for q in doc["qa"] if isinstance(q, dict)]
        elif isinstance(ann.get("cur_dial"), list) and ann["cur_dial"]:
            qs = ann["cur_dial"]
            ans = ann.get("cur_ans") or []
            qa_list = [
                {"question": str(q), "answer": ans[i] if i < len(ans) else None}
                for i, q in enumerate(qs)
            ]
        elif isinstance(doc.get("qa"), dict):
            qa_list = [doc["qa"]]
        else:
            for k in ("qa_0", "qa_1"):
                if isinstance(doc.get(k), dict):
                    qa_list.append(doc[k])
        if not qa_list:
            continue

        pre_text = doc.get("pre_text") or []
        post_text = doc.get("post_text") or []
        ctx_parts = [str(s).strip() for s in list(pre_text) + list(post_text) if str(s).strip()]
        context = "\n".join(ctx_parts)
        if len(context) > max_context_chars:
            context = context[:max_context_chars] + "..."

        lich_su: list[dict[str, str]] = []
        for idx, qa in enumerate(qa_list, start=1):
            if len(turns) >= gioi_han_luot:
                break
            turns.append({
                "doc_id": doc.get("id", ""),
                "turn": idx,
                "question": qa.get("question", ""),
                "answer": qa.get("answer"),
                "history": list(lich_su),
                "context": context,
                "table": doc.get("table"),
            })
            lich_su.append({"question": str(qa.get("question", "")), "answer": str(qa.get("answer", ""))})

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
