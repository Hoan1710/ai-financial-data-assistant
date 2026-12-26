"""Data Leakage Guard: Kiểm tra chống rò rỉ dữ liệu giữa `train_sft.jsonl` và các tập test (`golden_test_100.json`, `cau_thu.csv`).

Sở hữu độc quyền: Trịnh Minh Đức (24022298) — nhánh `duc/docai-qlora`.
Tham chiếu: `docs/trinh-minh-duc.md` & `docs/ke_hoach_cong_viec_7_ngay_chi_tiet.md` (Mục 4.2).

Ngưỡng bắt buộc: `max_sim < 0.85` theo cosine similarity trên Bi-Encoder đa ngữ `intfloat/multilingual-e5-small`.

Cách chạy từ thư mục gốc:
    python -m src.training.kiem_tra_ro_ri --train outputs/train_sft.jsonl --test danh_gia/golden_test_100.json --threshold 0.85
    # Tự động lọc bỏ các nhóm conversation vi phạm (nếu phát hiện):
    python -m src.training.kiem_tra_ro_ri --train outputs/train_sft.jsonl --test danh_gia/golden_test_100.json --clean-out outputs/train_sft_clean.jsonl
"""

from __future__ import annotations

import argparse
from collections import Counter
import csv
import json
import math
from pathlib import Path
import re
import sys
from typing import Any
import unicodedata

import numpy as np


EMBEDDING_MODEL_NAME = "intfloat/multilingual-e5-small"
DEFAULT_LEAKAGE_THRESHOLD = 0.85


def _normalize_for_lexical(text: str) -> str:
    text = unicodedata.normalize("NFD", str(text).lower().replace("đ", "d"))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", text)).strip()


def extract_question_from_record(rec: dict[str, Any]) -> str:
    """Trích chuỗi câu hỏi gốc từ nhiều định dạng dữ liệu (ChatML JSONL, Golden JSON, CSV)."""
    for key in ("cau_hoi", "cau_hoi_goc", "question", "query"):
        val = rec.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()

    # Định dạng ChatML (`messages`)
    messages = rec.get("messages")
    if isinstance(messages, list):
        for msg in messages:
            if msg.get("role") == "assistant" and isinstance(msg.get("content"), str):
                try:
                    parsed = json.loads(msg["content"])
                    if isinstance(parsed, dict) and parsed.get("cau_hoi_goc"):
                        return str(parsed["cau_hoi_goc"]).strip()
                except json.JSONDecodeError:
                    pass
        for msg in messages:
            if msg.get("role") == "user" and isinstance(msg.get("content"), str):
                first_line = msg["content"].splitlines()[0].strip()
                return re.sub(r"^Câu hỏi:\s*", "", first_line).strip()
    return ""


def load_records(path: Path) -> list[dict[str, Any]]:
    """Nạp danh sách bản ghi từ `.jsonl`, `.json`, hoặc `.csv`."""
    suffix = path.suffix.lower()
    if suffix == ".jsonl":
        records: list[dict[str, Any]] = []
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if line:
                    records.append(json.loads(line))
        return records
    if suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(data, list):
            return [x for x in data if isinstance(x, dict)]
        if isinstance(data, dict):
            for key in ("items", "data", "questions", "cases", "samples"):
                if isinstance(data.get(key), list):
                    return [x for x in data[key] if isinstance(x, dict)]
        return []
    if suffix == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as handle:
            return list(csv.DictReader(handle))
    raise ValueError(f"Không hỗ trợ định dạng tệp: {path}")


def encode_texts(
    texts: list[str],
    *,
    use_embeddings: bool = True,
    model_name: str = EMBEDDING_MODEL_NAME,
    batch_size: int = 64,
) -> tuple[np.ndarray, str]:
    """Mã hóa danh sách câu hỏi thành ma trận vector chuẩn hóa L2 (E5 hoặc char-ngram fallback)."""
    if not texts:
        return np.zeros((0, 1), dtype=np.float32), "empty"

    if use_embeddings:
        try:
            from sentence_transformers import SentenceTransformer

            model = None
            used_name = model_name
            # Ưu tiên nạp từ cache cục bộ (tránh bị HuggingFace 429 treo hàng phút)
            for candidate in (
                model_name,
                "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
            ):
                try:
                    model = SentenceTransformer(candidate, local_files_only=True)
                    used_name = candidate
                    break
                except Exception:
                    continue
            if model is None:
                model = SentenceTransformer(model_name)
                used_name = model_name

            prefixed = [f"query: {t}" for t in texts] if "e5" in used_name.lower() else list(texts)
            emb = model.encode(prefixed, batch_size=batch_size, normalize_embeddings=True, show_progress_bar=False)
            return np.asarray(emb, dtype=np.float32), used_name
        except Exception:
            pass

    # Fallback thuần NumPy (TF-IDF 3-gram ký tự chuẩn hóa L2) khi chạy unit test offline không tải model
    vocab: dict[str, int] = {}
    docs_grams: list[Counter[str]] = []
    for t in texts:
        norm = f" {_normalize_for_lexical(t)} "
        grams = Counter(norm[i : i + 3] for i in range(max(0, len(norm) - 2)))
        docs_grams.append(grams)
        for g in grams:
            if g not in vocab:
                vocab[g] = len(vocab)

    n_docs = len(texts)
    n_vocab = max(1, len(vocab))
    df_counts = np.zeros(n_vocab, dtype=np.float32)
    for grams in docs_grams:
        for g in grams:
            df_counts[vocab[g]] += 1.0
    idf = np.log((n_docs + 1.0) / (df_counts + 1.0)) + 1.0

    mat = np.zeros((n_docs, n_vocab), dtype=np.float32)
    for row_idx, grams in enumerate(docs_grams):
        for g, cnt in grams.items():
            col = vocab[g]
            mat[row_idx, col] = (1.0 + math.log(cnt)) * idf[col]
        norm_val = float(np.linalg.norm(mat[row_idx]))
        if norm_val > 0:
            mat[row_idx] /= norm_val
    return mat, "char3gram_tfidf_fallback"


def kiem_tra_ro_ri(
    train_records: list[dict[str, Any]],
    test_records: list[dict[str, Any]],
    *,
    threshold: float = DEFAULT_LEAKAGE_THRESHOLD,
    use_embeddings: bool = True,
    top_k: int = 10,
) -> dict[str, Any]:
    """So sánh ma trận cosine similarity giữa toàn bộ câu hỏi train và câu hỏi test."""
    train_qs = [extract_question_from_record(r) for r in train_records]
    test_qs = [extract_question_from_record(r) for r in test_records]
    if not train_qs or not test_qs:
        return {
            "passed": True,
            "encoder": "empty",
            "threshold": threshold,
            "num_train": len(train_qs),
            "num_test": len(test_qs),
            "max_sim": 0.0,
            "num_violations": 0,
            "violating_train_indices": [],
            "top_pairs": [],
        }

    all_mat, encoder_used = encode_texts(train_qs + test_qs, use_embeddings=use_embeddings)
    train_mat = all_mat[: len(train_qs)]
    test_mat = all_mat[len(train_qs) :]

    # Cosine similarity = tích vô hướng do đã chuẩn hóa L2
    sim_matrix = train_mat @ test_mat.T
    max_per_train = sim_matrix.max(axis=1)
    best_test_for_train = sim_matrix.argmax(axis=1)

    max_sim = float(max_per_train.max())
    violating_indices = [int(i) for i, s in enumerate(max_per_train) if float(s) >= threshold]

    # Top-k cặp giống nhất để kiểm tra thủ công
    ranked_indices = np.argsort(-max_per_train)[: min(top_k, len(train_qs))]
    top_pairs = [
        {
            "train_idx": int(i),
            "train_id": train_records[int(i)].get("id", f"train_{int(i)}"),
            "conversation_id": train_records[int(i)].get("conversation_id", ""),
            "test_idx": int(best_test_for_train[int(i)]),
            "cosine_sim": round(float(max_per_train[int(i)]), 4),
            "train_question": train_qs[int(i)],
            "test_question": test_qs[int(best_test_for_train[int(i)])],
        }
        for i in ranked_indices
    ]

    return {
        "passed": max_sim < threshold,
        "encoder": encoder_used,
        "threshold": threshold,
        "num_train": len(train_qs),
        "num_test": len(test_qs),
        "max_sim": round(max_sim, 4),
        "num_violations": len(violating_indices),
        "violating_train_indices": violating_indices,
        "top_pairs": top_pairs,
    }


def loc_mau_ro_ri(
    train_records: list[dict[str, Any]],
    violating_train_indices: list[int],
) -> list[dict[str, Any]]:
    """Loại bỏ toàn bộ các mẫu vi phạm CÙNG TOÀN BỘ nhóm `conversation_id` chứa chúng."""
    bad_idx = set(violating_train_indices)
    bad_convs = {
        str(train_records[i].get("conversation_id"))
        for i in bad_idx
        if train_records[i].get("conversation_id")
    }
    cleaned: list[dict[str, Any]] = []
    for idx, rec in enumerate(train_records):
        conv_id = str(rec.get("conversation_id") or "")
        if idx in bad_idx or (conv_id and conv_id in bad_convs):
            continue
        cleaned.append(rec)
    return cleaned


def main() -> None:
    parser = argparse.ArgumentParser(description="Kiểm tra Data Leakage (max_sim < 0.85) giữa tập train SFT và tập test.")
    parser.add_argument("--train", required=True, type=Path, help="Đường dẫn train_sft.jsonl.")
    parser.add_argument("--test", required=True, type=Path, help="Đường dẫn golden_test_100.json hoặc cau_thu.csv.")
    parser.add_argument("--threshold", type=float, default=DEFAULT_LEAKAGE_THRESHOLD, help="Ngưỡng cosine similarity (mặc định: 0.85).")
    parser.add_argument("--report-out", type=Path, help="Tùy chọn lưu báo cáo JSON chi tiết.")
    parser.add_argument("--clean-out", type=Path, help="Tùy chọn xuất train_sft đã loại sạch mẫu vi phạm (theo nhóm hội thoại).")
    parser.add_argument("--no-embeddings", action="store_true", help="Dùng fallback char 3-gram (chỉ cho kiểm thử nhanh offline).")
    args = parser.parse_args()

    train_recs = load_records(args.train)
    test_recs = load_records(args.test)
    report = kiem_tra_ro_ri(
        train_recs,
        test_recs,
        threshold=args.threshold,
        use_embeddings=not args.no_embeddings,
    )

    print(
        f"[Leakage Guard] encoder={report['encoder']} | train={report['num_train']} | test={report['num_test']} "
        f"| max_sim={report['max_sim']} | threshold={report['threshold']} | violations={report['num_violations']}"
    )
    print("Top cặp câu hỏi gần nhau nhất:")
    for pair in report["top_pairs"][:5]:
        print(f"  sim={pair['cosine_sim']:.4f} | TRAIN: {pair['train_question']}  <->  TEST: {pair['test_question']}")

    if args.report_out:
        args.report_out.parent.mkdir(parents=True, exist_ok=True)
        args.report_out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.clean_out:
        cleaned = loc_mau_ro_ri(train_recs, report["violating_train_indices"])
        args.clean_out.parent.mkdir(parents=True, exist_ok=True)
        with args.clean_out.open("w", encoding="utf-8") as handle:
            for rec in cleaned:
                handle.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print(f"[CLEAN] Đã lưu tập sạch ({len(cleaned)}/{len(train_recs)} mẫu) tại {args.clean_out}")

    if not report["passed"]:
        print("[FAIL] Phát hiện câu hỏi có độ tương đồng >= ngưỡng! Cần lọc sạch trước khi train/chốt model.")
        sys.exit(1)
    print("[PASS] Xác nhận 0% Data Leakage (max_sim < threshold).")


if __name__ == "__main__":
    main()
