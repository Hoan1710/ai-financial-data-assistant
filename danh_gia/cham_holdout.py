"""Chấm kết quả trên VN-BCTC Holdout Hưng v1.

Input JSONL mỗi dòng:
{"id":"H001","trang_thai":"tra_loi","ket_qua":{"ma":"MWG", ...}}

`ket_qua` dùng các trường chuẩn được mô tả trong answer key. Scorer không đọc
answer key vào prompt/model; nó chỉ dùng answer key ở bước chấm offline.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import sys
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_QUESTIONS = ROOT / "danh_gia" / "holdout_hung_v1_questions.json"
DEFAULT_KEY = ROOT / "danh_gia" / "holdout_hung_v1_answer_key.json"
DEFAULT_OUT = ROOT / "danh_gia" / "ket_qua_holdout_hung_v1"
REASON_KEYS = {"ly_do_mong_doi", "ghi_chu"}
STATUS_KEY = "trang_thai"


def _load_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise ValueError(f"Tệp phải chứa JSON object: {path}")
    return value


def _load_predictions(path: Path) -> tuple[dict[str, dict[str, Any]], list[str]]:
    records: dict[str, dict[str, Any]] = {}
    warnings: list[str] = []
    with path.open(encoding="utf-8-sig") as handle:
        for line_no, raw in enumerate(handle, start=1):
            if not raw.strip():
                continue
            try:
                record = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise ValueError(f"JSONL lỗi dòng {line_no}: {exc}") from exc
            if not isinstance(record, dict) or not record.get("id"):
                raise ValueError(f"Dòng {line_no} cần là object có trường id.")
            item_id = str(record["id"])
            if item_id in records:
                raise ValueError(f"ID dự đoán bị lặp: {item_id}")
            records[item_id] = record
    return records, warnings


def _verify_source_hash(metadata: dict[str, Any]) -> str:
    expected = metadata.get("sha256_nguon")
    source_rel = metadata.get("nguon_du_lieu")
    if not expected or not source_rel:
        raise ValueError("Metadata benchmark thiếu hash hoặc đường dẫn dữ liệu nguồn.")
    source_path = ROOT / source_rel
    if not source_path.is_file():
        raise ValueError(f"Không thấy dữ liệu nguồn benchmark: {source_path}")
    actual = hashlib.sha256(source_path.read_bytes()).hexdigest()
    if actual != expected:
        raise ValueError(
            "Hash data nguồn khác bản benchmark đã khóa. Không chấm trên snapshot khác; "
            f"expected={expected}, actual={actual}."
        )
    return actual


def _close(gold: Any, pred: Any, key: str, abs_tol: float, rel_tol: float) -> bool:
    if isinstance(gold, bool) or isinstance(pred, bool):
        return type(gold) is type(pred) and gold == pred
    if isinstance(gold, (int, float)) and isinstance(pred, (int, float)):
        if not math.isfinite(float(pred)):
            return False
        if key.endswith("_dong") or key == "gia_tri_dong":
            return math.isclose(float(gold), float(pred), rel_tol=0.0, abs_tol=0.5)
        return math.isclose(float(gold), float(pred), rel_tol=rel_tol, abs_tol=abs_tol)
    if isinstance(gold, str) and isinstance(pred, str):
        return gold.strip().casefold() == pred.strip().casefold()
    return gold == pred


def _compare(expected: Any, actual: Any, *, abs_tol: float, rel_tol: float, path: str = "") -> tuple[int, int, list[str], bool]:
    """Return expected leaf count, correct leaf count, errors, and full match."""
    if isinstance(expected, dict):
        total = correct = 0
        errors: list[str] = []
        full = isinstance(actual, dict)
        if not isinstance(actual, dict):
            return _count_leaves(expected), 0, [path or "ket_qua"], False
        for key, value in expected.items():
            if key in REASON_KEYS or key == STATUS_KEY:
                continue
            child = f"{path}.{key}" if path else key
            if key not in actual:
                n = _count_leaves(value)
                total += n
                errors.append(child)
                full = False
                continue
            t, c, e, matched = _compare(value, actual[key], abs_tol=abs_tol, rel_tol=rel_tol, path=child)
            total += t
            correct += c
            errors.extend(e)
            full = full and matched
        return total, correct, errors, full
    if isinstance(expected, list):
        if not isinstance(actual, list):
            return _count_leaves(expected), 0, [path], False
        total = correct = 0
        errors: list[str] = []
        full = len(expected) == len(actual)
        for index, value in enumerate(expected):
            child = f"{path}[{index}]"
            if index >= len(actual):
                total += _count_leaves(value)
                errors.append(child)
                full = False
                continue
            t, c, e, matched = _compare(value, actual[index], abs_tol=abs_tol, rel_tol=rel_tol, path=child)
            total += t
            correct += c
            errors.extend(e)
            full = full and matched
        if len(actual) > len(expected):
            errors.append(f"{path}[extra]")
        return total, correct, errors, full
    if expected is None:
        return 1, int(actual is None), ([] if actual is None else [path]), actual is None
    matched = _close(expected, actual, path.rsplit(".", 1)[-1], abs_tol, rel_tol)
    return 1, int(matched), ([] if matched else [path]), matched


def _count_leaves(value: Any) -> int:
    if isinstance(value, dict):
        return sum(_count_leaves(v) for k, v in value.items() if k not in REASON_KEYS and k != STATUS_KEY)
    if isinstance(value, list):
        return sum(_count_leaves(v) for v in value)
    return 1


def _expected_status(answer: dict[str, Any]) -> str:
    result = answer.get("ket_qua_chuan") or {}
    return str(result.get(STATUS_KEY) or answer.get("trang_thai_mong_doi") or "tra_loi")


def score(
    questions: list[dict[str, Any]],
    answers: dict[str, dict[str, Any]],
    predictions: dict[str, dict[str, Any]],
    *,
    abs_tol: float = 1e-4,
    rel_tol: float = 1e-6,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    details: list[dict[str, Any]] = []
    for question in questions:
        item_id = str(question["id"])
        answer = answers[item_id]
        pred_record = predictions.get(item_id, {})
        actual = pred_record.get("ket_qua", pred_record.get("answer"))
        expected = answer.get("ket_qua_chuan") or {}
        expected_status = _expected_status(answer)
        actual_status = pred_record.get(STATUS_KEY)
        if actual_status is None and isinstance(actual, dict):
            actual_status = actual.get(STATUS_KEY)
        status_ok = str(actual_status or "").casefold() == expected_status.casefold()
        if actual is None:
            leaf_total, leaf_correct, wrong_fields, result_exact = _count_leaves(expected), 0, ["ket_qua"], False
        else:
            leaf_total, leaf_correct, wrong_fields, result_exact = _compare(
                expected, actual, abs_tol=abs_tol, rel_tol=rel_tol
            )
        exact = status_ok and result_exact
        details.append({
            "id": item_id,
            "do_kho": question.get("do_kho", "khong_ro"),
            "nhom_cong_thuc": question.get("nhom_cong_thuc", "khong_ro"),
            "conversation_id": question.get("conversation_id"),
            "turn": question.get("turn", 1),
            "trang_thai_gold": expected_status,
            "trang_thai_pred": actual_status,
            "trang_thai_dung": status_ok,
            "so_truong_dung": leaf_correct,
            "tong_truong": leaf_total,
            "do_chinh_xac_truong": (leaf_correct / leaf_total) if leaf_total else float(result_exact),
            "ket_qua_dung_het": exact,
            "truong_sai": wrong_fields,
        })

    def summarize(records: list[dict[str, Any]]) -> dict[str, Any]:
        n = len(records)
        total_fields = sum(r["tong_truong"] for r in records)
        correct_fields = sum(r["so_truong_dung"] for r in records)
        exact_n = sum(r["ket_qua_dung_het"] for r in records)
        status_n = sum(r["trang_thai_dung"] for r in records)

        def wilson(successes: int, count: int) -> list[float] | None:
            if not count:
                return None
            z = 1.959963984540054
            p = successes / count
            den = 1 + z * z / count
            center = (p + z * z / (2 * count)) / den
            half = z * math.sqrt((p * (1 - p) + z * z / (4 * count)) / count) / den
            return [round(max(0.0, center - half) * 100, 2), round(min(1.0, center + half) * 100, 2)]

        return {
            "so_cau": n,
            "exact_match_pct": round(100 * exact_n / n, 2) if n else 0.0,
            "exact_match_wilson95_pct": wilson(exact_n, n),
            "status_accuracy_pct": round(100 * status_n / n, 2) if n else 0.0,
            "status_accuracy_wilson95_pct": wilson(status_n, n),
            "field_accuracy_pct": round(100 * correct_fields / total_fields, 2) if total_fields else 0.0,
            "truong_dung": correct_fields,
            "tong_truong": total_fields,
        }

    expected_by_id = {str(x["id"]): _expected_status(answers[str(x["id"])]) for x in questions}
    answerable = [r for r in details if expected_by_id[r["id"]] == "tra_loi"]
    gold_abstain = [r for r in details if expected_by_id[r["id"]] != "tra_loi"]
    abstention_labels = {"can_hoi_lai", "ngoai_pham_vi"}
    tp = sum(r["trang_thai_pred"] in abstention_labels for r in gold_abstain)
    fp = sum(r["trang_thai_pred"] in abstention_labels for r in answerable)
    fn = sum(r["trang_thai_pred"] not in abstention_labels for r in gold_abstain)
    abstention_precision = tp / (tp + fp) if tp + fp else 0.0
    abstention_recall = tp / (tp + fn) if tp + fn else 0.0
    abstention_f1 = (
        2 * abstention_precision * abstention_recall / (abstention_precision + abstention_recall)
        if abstention_precision + abstention_recall else 0.0
    )
    answered_answerable = [r for r in answerable if r["trang_thai_pred"] == "tra_loi"]
    latencies = [float(predictions[r["id"]]["latency_ms"]) for r in details
                 if r["id"] in predictions and isinstance(predictions[r["id"]].get("latency_ms"), (int, float))]
    overall = summarize(details)
    overall.update({
        "so_cau_co_the_tra_loi": len(answerable),
        "coverage_pct": round(100 * len(answered_answerable) / len(answerable), 2) if answerable else 0.0,
        "exact_tren_cau_da_tra_loi_pct": round(
            100 * sum(r["ket_qua_dung_het"] for r in answered_answerable) / len(answered_answerable), 2
        ) if answered_answerable else 0.0,
        "abstention_precision": round(abstention_precision, 4),
        "abstention_recall": round(abstention_recall, 4),
        "abstention_f1": round(abstention_f1, 4),
        "latency_ms_p50": round(statistics.median(latencies), 2) if latencies else None,
        "latency_ms_p95": round(sorted(latencies)[max(0, math.ceil(0.95*len(latencies))-1)], 2) if latencies else None,
    })

    groups: dict[str, dict[str, Any]] = {}
    for dimension in ("do_kho", "nhom_cong_thuc", "conversation_id", "turn"):
        buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in details:
            value = row.get(dimension)
            if dimension == "conversation_id" and value is None:
                value = "don_luot"
            buckets[str(value)].append(row)
        groups[dimension] = {key: summarize(rows) for key, rows in sorted(buckets.items())}

    threads: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in details:
        if row["conversation_id"]:
            threads[str(row["conversation_id"])].append(row)
    conversation_scores = {
        thread: {
            "so_luot": len(items),
            "hoan_thanh_dung_het": all(x["ket_qua_dung_het"] for x in items),
            "exact_match_pct": round(100 * sum(x["ket_qua_dung_het"] for x in items) / len(items), 2),
        }
        for thread, items in sorted(threads.items())
    }
    summary = {
        "benchmark": "VN-BCTC Holdout Hưng v1",
        "tong_quan": overall,
        "theo_nhom": groups,
        "hoi_thoai_da_luot": conversation_scores,
        "so_cau_thieu_du_doan": sum(1 for item_id in answers if item_id not in predictions),
    }
    return details, summary


def write_outputs(details: list[dict[str, Any]], summary: dict[str, Any], out_prefix: Path) -> None:
    out_prefix.parent.mkdir(parents=True, exist_ok=True)
    json_path = out_prefix.with_suffix(".json")
    csv_path = out_prefix.with_suffix(".csv")
    with json_path.open("w", encoding="utf-8") as handle:
        json.dump({"summary": summary, "details": details}, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        fields = ["id", "do_kho", "nhom_cong_thuc", "conversation_id", "turn", "trang_thai_gold", "trang_thai_pred", "trang_thai_dung", "so_truong_dung", "tong_truong", "do_chinh_xac_truong", "ket_qua_dung_het", "truong_sai"]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in details:
            writer.writerow({**row, "truong_sai": ";".join(row["truong_sai"])})


def write_template(questions_path: Path, output_path: Path) -> None:
    suite = _load_json(questions_path)
    with output_path.open("w", encoding="utf-8") as handle:
        for item in suite["questions"]:
            row = {"id": item["id"], "trang_thai": "", "ket_qua": {}}
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--predictions", help="Tệp JSONL dự đoán chuẩn hóa, một object cho mỗi ID")
    parser.add_argument("--questions", default=str(DEFAULT_QUESTIONS))
    parser.add_argument("--answer-key", default=str(DEFAULT_KEY))
    parser.add_argument("--out-prefix", default=str(DEFAULT_OUT))
    parser.add_argument("--template-out", help="Chỉ tạo JSONL khung để điền dự đoán rồi thoát")
    parser.add_argument("--abs-tol", type=float, default=1e-4, help="Dung sai tuyệt đối cho tỷ lệ / số thập phân")
    parser.add_argument("--rel-tol", type=float, default=1e-6, help="Dung sai tương đối cho tỷ lệ / số thập phân")
    args = parser.parse_args(argv)
    questions_path = Path(args.questions)
    if args.template_out:
        write_template(questions_path, Path(args.template_out))
        print(f"Đã tạo mẫu dự đoán: {args.template_out}")
        return 0
    if not args.predictions:
        parser.error("Cần --predictions, hoặc dùng --template-out để tạo tệp mẫu.")
    try:
        suite = _load_json(questions_path)
        key_suite = _load_json(Path(args.answer_key))
        source_hash = _verify_source_hash(suite.get("metadata") or {})
        if source_hash != (key_suite.get("metadata") or {}).get("sha256_nguon"):
            raise ValueError("Questions và answer key không cùng snapshot dữ liệu nguồn.")
        questions = suite["questions"]
        answers = {str(item["id"]): item for item in key_suite["answers"]}
        if set(str(q["id"]) for q in questions) != set(answers):
            raise ValueError("ID trong questions và answer key không khớp.")
        predictions, _ = _load_predictions(Path(args.predictions))
        unknown = sorted(set(predictions) - set(answers))
        details, summary = score(questions, answers, predictions, abs_tol=args.abs_tol, rel_tol=args.rel_tol)
        summary["prediction_ids_khong_biet"] = unknown
        out_prefix = Path(args.out_prefix)
        write_outputs(details, summary, out_prefix)
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        print(f"Lỗi benchmark: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"Đã ghi: {out_prefix.with_suffix('.json')} và {out_prefix.with_suffix('.csv')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
