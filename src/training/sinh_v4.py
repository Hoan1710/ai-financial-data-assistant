"""SFT v4 — Pipeline sinh ~5.5k mẫu đa dạng, kiểm chứng thực thi 2 tầng, chống rò rỉ (A100 / Qwen3.5-4B).

Sở hữu: Trịnh Minh Đức (`src/training/`). Tái sử dụng sandbox của Hoan, System Prompt `nlp-v2.0` (SHA-256 không đổi).

Điểm nâng cấp so với v3 (`tao_du_lieu_sft.py` giữ nguyên để tái lập v3):
  1. Sinh theo *state* đủ 19 chỉ tiêu TT200 (lookup/rank/ratio/rank_ratio/growth/delta_pct/filter) với đa phong cách `def solve(df):`.
  2. Abstention có cấu trúc 10 loại (thiếu mã/năm/chỉ tiêu, mơ hồ, ngoài phạm vi, khuyến nghị, prompt-injection, lạc đề) + near-miss.
  3. Hội thoại DST 2–5 lượt (tỉnh lược, quay lại lượt 1, so sánh hai mã vừa hỏi, làm rõ rồi trả lời, abstention cuối chuỗi).
  4. ~200 câu ghép tự giải (kể cả cặp chéo mã/năm, đa chỉ tiêu, đa tỷ số; `phan_tach_cau.py` vẫn là đường chính).
  5. Paraphrase phân tầng bằng Gemini (tùy chọn) có kiểm tra bảo toàn mã/năm/số/đơn vị & chặn alias unseen.
  6. Mã giả tổng hợp (`ZAA..ZFT`, ≤ 8% tổng) chỉ sinh từ tập `train` → `val` có đúng 0 mẫu tổng hợp.
  7. Kiểm chứng 2 tầng: AST + exec nhanh trên toàn bộ ứng viên thô, rồi 100% mã duy nhất của tập cuối qua `sandbox_pandas.thuc_thi_sandbox`.
  8. Audit rò rỉ kép (`char3gram_tfidf` < 0.85 + `e5_embedding` < 0.975 + `char3gram_masked_entities`).

Chạy:
    python -u -m src.training.sinh_v4 --so-lieu data/v3/so_lieu.csv --out-dir outputs/sft_v4_qwen35 --audit-out data/sft_v4_sample_100.jsonl --target-total 5500 --use-gemini --para-n 1400 --para-variants 2 --synth-frac 0.06 --seed 42
"""

from __future__ import annotations

import os

os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import json
import math
from pathlib import Path
import random
import re
from typing import Any
import urllib.error
import urllib.request

import numpy as np
import pandas as pd

from . import tao_du_lieu_sft as base
from .kiem_tra_ro_ri import _normalize_for_lexical, encode_texts, extract_question_from_record, kiem_tra_ro_ri
from .prompts import SYSTEM_PROMPT_SHA256, validate_nlp_v2_payload
from .sinh_v4_core import (
    HOLDOUT_OPEN,
    METRIC_PHRASES,
    RATIOS,
    SYNTH_TICKERS,
    TICKER_ALIASES,
    UNSEEN_ALIASES,
)
from .sinh_v4_gen import OTHER_TICKERS, Ctx, gen_abstention, gen_compound, gen_filter, gen_multiturn, gen_nearmiss, gen_single

ROOT_DIR = base.ROOT_DIR
DEFAULT_SO_LIEU = ROOT_DIR / "data" / "v3" / "so_lieu.csv"
DEFAULT_OUT_DIR = ROOT_DIR / "outputs" / "sft_v4_qwen35"
DEFAULT_AUDIT_OUT = ROOT_DIR / "data" / "sft_v4_sample_100.jsonl"
DEFAULT_TEST_JSONS = [ROOT_DIR / "danh_gia" / "golden_test_100.json", ROOT_DIR / "danh_gia" / "test_deep_v3.json"]
SEED = 42

# Tỷ trọng trên phần tiếng Việt thật (không tính compound, public, synth).
CATEGORY_SHARE = {
    "lookup": 0.110,
    "compare_rank": 0.150,
    "ratios_v2": 0.205,
    "filter_multi": 0.080,
    "robustness": 0.140,
    "multiturn": 0.175,
    "abstention": 0.140,
}
COMPOUND_TARGET = 200
MASK_CAP = {"abstention": 12, "robustness": 5, "compound": 6, "filter_multi": 6}
DEFAULT_MASK_CAP = 7
CODE_CAP = 4

# Phân bổ câu nguồn khi gọi Gemini paraphrase (tỷ lệ cho 1.500 câu nguồn × 2 biến thể)
PARA_QUOTA_RATIOS = {
    "abstention": 360 / 1500,
    "ratios_v2": 340 / 1500,
    "compare_rank": 240 / 1500,
    "filter_multi": 200 / 1500,
    "lookup": 200 / 1500,
    "compound": 160 / 1500,
}


# ============================================================ Che thực thể → khuôn câu
_MASK_RE: dict[str, tuple[re.Pattern[str], re.Pattern[str]]] = {}


def _norm(t: str) -> str:
    return _normalize_for_lexical(t)


def _mask_patterns(codes: tuple[str, ...]) -> tuple[re.Pattern[str], re.Pattern[str]]:
    key = ",".join(codes)
    if key not in _MASK_RE:
        phrases: set[str] = set()
        for ph in METRIC_PHRASES.values():
            phrases.update(ph)
        for r in RATIOS.values():
            phrases.update(r["vi"] + r["abbr"] + r["en"])
        for al in TICKER_ALIASES.values():
            phrases.update(al)
        norm_phrases = sorted({_norm(p) for p in phrases if len(_norm(p)) >= 2}, key=len, reverse=True)
        pat_phrase = re.compile(r"\b(?:" + "|".join(re.escape(p) for p in norm_phrases) + r")\b")
        pat_code = re.compile(r"\b(?:" + "|".join(re.escape(c.lower()) for c in codes) + r")\b")
        _MASK_RE[key] = (pat_phrase, pat_code)
    return _MASK_RE[key]


def mask_question(q: str, codes: tuple[str, ...]) -> str:
    """Che mã, tên công ty, chỉ tiêu/tỷ số, năm và số → khuôn câu (đo đa dạng cấu trúc thật sự)."""
    pat_phrase, pat_code = _mask_patterns(codes)
    n = _norm(q)
    n = pat_phrase.sub("<x>", n)
    n = pat_code.sub("<t>", n)
    n = re.sub(r"\b(?:19|20)\d{2}\b", "<y>", n)
    n = re.sub(r"\b\d+\b", "<n>", n)
    return re.sub(r"\s+", " ", n).strip()


# ============================================================ Tiện ích mẫu
def payload_of(s: dict[str, Any]) -> dict[str, Any]:
    return json.loads(s["messages"][2]["content"])


def question_of(s: dict[str, Any]) -> str:
    return extract_question_from_record(s)


def _group_and_filter_multiturn(samples: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """Giữ chỉ các hội thoại `multiturn` có dãy `turn_index` liên tiếp `[1, 2, ..., k]` với `k >= 2`."""
    mt_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    non_mt: list[dict[str, Any]] = []
    for s in samples:
        if s.get("category") == "multiturn":
            mt_groups[str(s["conversation_id"])].append(s)
        else:
            non_mt.append(s)

    kept_mt: list[dict[str, Any]] = []
    dropped_orphan = 0
    for cid in sorted(mt_groups):
        turns = sorted(mt_groups[cid], key=lambda x: int(x.get("turn_index", 1)))
        idxs = [int(x.get("turn_index", 1)) for x in turns]
        if len(turns) >= 2 and idxs == list(range(1, len(turns) + 1)):
            kept_mt.extend(turns)
        else:
            dropped_orphan += len(turns)
    return non_mt + kept_mt, dropped_orphan


# ============================================================ Kiểm chứng 2 tầng (Fast AST+exec -> Hoan Sandbox)
def _load_hoan_ast_fn():
    try:
        from src.tinh_so.sandbox_pandas import kiem_tra_ast

        return kiem_tra_ast
    except Exception:
        return None


def _fast_exec_check(code: str, df: pd.DataFrame, *, allow_empty: bool, hoan_ast_fn) -> tuple[bool, str]:
    try:
        if hoan_ast_fn is not None:
            hoan_ast_fn(code)
        else:
            base._check_ast_strict(code)
    except Exception as exc:
        return False, f"ASTError: {exc}"

    try:
        safe_globals = {"__builtins__": base._SAFE_BUILTINS, "pd": pd, "np": np, "math": math}
        local_ns: dict[str, Any] = {}
        exec(compile(code, "<sft_v4_fast>", "exec"), safe_globals, local_ns)  # noqa: S102
        result = local_ns["solve"](df.copy(deep=True))
        rows = base._sanitize_output(result)
    except Exception as exc:
        return False, f"RuntimeError: {type(exc).__name__}: {exc}"

    if not allow_empty and len(rows) == 0:
        return False, "EmptyResultError: trả bảng rỗng bất thường"
    return True, "OK"


class Verifier:
    def __init__(self, df: pd.DataFrame, sandbox_fn: Any, df_aug: pd.DataFrame | None = None) -> None:
        self.df = df
        self.df_aug = df_aug
        self.sandbox = sandbox_fn
        self.hoan_ast_fn = _load_hoan_ast_fn()
        self.fast_cache: dict[tuple[str, bool, bool], tuple[bool, str]] = {}
        self.hoan_cache: dict[tuple[str, bool, bool], tuple[bool, str]] = {}
        self.reasons: Counter[str] = Counter()

    def ok_fast(self, s: dict[str, Any], *, aug: bool = False) -> bool:
        try:
            p = payload_of(s)
        except Exception:
            self.reasons["json_parse"] += 1
            return False
        errs = validate_nlp_v2_payload(p)
        if errs:
            self.reasons["schema:" + errs[0][:60]] += 1
            return False
        if p["trang_thai"] != "san_sang":
            return True
        allow_empty = s.get("category") == "filter_multi"
        key = (p["pandas_code"], allow_empty, aug)
        if key not in self.fast_cache:
            data = self.df_aug if (aug and self.df_aug is not None) else self.df
            self.fast_cache[key] = _fast_exec_check(p["pandas_code"], data, allow_empty=allow_empty, hoan_ast_fn=self.hoan_ast_fn)
        ok, msg = self.fast_cache[key]
        if not ok:
            self.reasons[msg[:90]] += 1
        return ok

    def ok_hoan(self, s: dict[str, Any], *, aug: bool = False) -> bool:
        try:
            p = payload_of(s)
        except Exception:
            self.reasons["hoan_json_parse"] += 1
            return False
        if p["trang_thai"] != "san_sang":
            return True
        allow_empty = s.get("category") == "filter_multi"
        key = (p["pandas_code"], allow_empty, aug)
        if key not in self.hoan_cache:
            data = self.df_aug if (aug and self.df_aug is not None) else self.df
            ok, msg, _ = base.verify_code_in_sandbox(
                p["pandas_code"], data, allow_empty=allow_empty, hoan_sandbox_fn=self.sandbox,
            )
            self.hoan_cache[key] = (ok, msg)
        ok, msg = self.hoan_cache[key]
        if not ok:
            self.reasons["hoan:" + msg[:85]] += 1
        return ok


# ============================================================ Gemini paraphrase (bảo toàn mã/năm/số/đơn vị)
_YEAR_NUM_RE = re.compile(r"\b\d+(?:[.,]\d+)?\b")
_PARA_SYS = (
    "Bạn viết lại câu hỏi tiếng Việt về báo cáo tài chính doanh nghiệp. Với MỖI câu đầu vào, tạo đúng {n} biến thể có cách diễn đạt KHÁC HẲN "
    "(giọng nhà đầu tư, văn nói, trang trọng, ngắn gọn, đảo trật tự) nhưng GIỮ NGUYÊN: mã cổ phiếu (chữ hoa), năm, mọi con số, đơn vị tiền (tỷ/triệu/đồng), "
    "chỉ tiêu/tỷ số và ý định của câu (nếu câu mơ hồ/ngoài phạm vi/khuyến nghị/tấn công prompt thì biến thể vẫn giữ nguyên ý định đó). "
    "KHÔNG nhắc tới Vinamilk, VNM, REE, Cơ Điện Lạnh. KHÔNG thêm thông tin mới, KHÔNG giải thích. "
    "Chỉ trả JSON: {{\"results\": [{{\"id\": 0, \"variants\": [\"...\"]}}]}}"
)


def _unit_marker(q: str) -> str | None:
    low = _norm(q)
    if re.search(r"\btrieu\s*(?:dong|vnd)?\b", low):
        return "trieu"
    if re.search(r"\bty\s*(?:dong|vnd)?\b", low):
        return "ty"
    if re.search(r"\b(?:dong|vnd)\b", low):
        return "dong"
    return None


def _extract_known_tickers(q: str, known_codes: set[str]) -> frozenset[str]:
    return frozenset(tok for tok in re.findall(r"\b[A-Z]{3}\b", q) if tok in known_codes)


def accept_paraphrase(orig: str, var: str, unseen: set[str], known_codes: set[str]) -> bool:
    var = var.strip()
    if not (6 <= len(var) <= 320) or _norm(var) == _norm(orig) or "def " in var or "```" in var:
        return False
    # Chặn tuyệt đối mã và tên tiếng Việt của Unseen Test
    var_low = var.lower()
    var_norm = _norm(var)
    if any(re.search(rf"\b{re.escape(u)}\b", var, flags=re.IGNORECASE) for u in unseen):
        return False
    if any(alias in var_low or _norm(alias) in var_norm for alias in UNSEEN_ALIASES):
        return False

    # Chống làm biến dạng "FPT Retail" (FRT) thành "FPT" (khác công ty!)
    if "fpt retail" in orig.lower() and "fpt retail" not in var_low:
        if re.search(r"\bFPT\b", var) and not re.search(r"\bFRT\b", var):
            return False

    # Bảo toàn chính xác mã cổ phiếu đã biết (không chặn nhầm viết tắt tài chính như DTT, LNG, TTS, FCF, ICR, DIO)
    if _extract_known_tickers(orig, known_codes) != _extract_known_tickers(var, known_codes):
        return False

    # Bảo toàn toàn bộ năm và ngưỡng số
    if frozenset(_YEAR_NUM_RE.findall(orig)) != frozenset(_YEAR_NUM_RE.findall(var)):
        return False

    # Chống đảo đơn vị tiền (triệu ↔ tỷ ↔ đồng)
    u0 = _unit_marker(orig)
    u1 = _unit_marker(var)
    if u0 is not None and u1 is not None and u0 != u1:
        return False
    if u0 in ("trieu", "dong") and u1 is None:
        return False
    return True


def _call_gemini_para_json(
    system_prompt: str,
    user_prompt: str,
    *,
    gemini_model: str | None = None,
    max_tokens: int = 4096,
    temperature: float = 0.7,
    timeout: int = 75,
) -> Any:
    """Gọi trực tiếp OPENAI_MODEL (`gem/gemini-3.6-flash`) ưu tiên trước VLM_MODEL, có retry JSON/timeout."""
    api_key = (
        os.environ.get("GEMINI_API_KEY")
        or os.environ.get("OPENAI_API_KEY")
        or os.environ.get("VLM_API_KEY")
        or ""
    ).strip()
    base_url = (
        os.environ.get("OPENAI_BASE_URL")
        or os.environ.get("VLM_BASE_URL")
        or ""
    ).strip().rstrip("/")
    model_name = (
        (gemini_model or "").strip()
        or os.environ.get("OPENAI_MODEL")
        or os.environ.get("VLM_MODEL")
        or "gem/gemini-3.6-flash"
    ).strip()
    if not api_key or not base_url:
        raise RuntimeError("Thiếu GEMINI_API_KEY / OPENAI_BASE_URL trong .env.")

    payload = {
        "model": model_name,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    raw_body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    last_exc: Exception | None = None
    for attempt in range(2):
        req = urllib.request.Request(
            f"{base_url}/chat/completions",
            data=raw_body,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "User-Agent": "ai-financial-data-assistant/2.0",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            content = ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
            cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", str(content).strip()).strip()
            try:
                return json.loads(cleaned)
            except json.JSONDecodeError:
                m = re.search(r"\{[\s\S]*\}", cleaned)
                if m:
                    return json.loads(m.group(0))
                raise
        except urllib.error.HTTPError as exc:
            # Không retry các lỗi xác thực / hạn mức (401/402/403)
            if exc.code in (401, 402, 403):
                raise
            last_exc = exc
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
    if last_exc is not None:
        raise last_exc
    return None


def gemini_paraphrase(
    questions: list[str],
    *,
    n_variants: int,
    cache_path: Path,
    unseen: set[str],
    known_codes: set[str],
    gemini_model: str | None = None,
    workers: int = 6,
    batch: int = 12,
) -> dict[str, list[str]]:
    cache: dict[str, list[str]] = {}
    if cache_path.is_file():
        for line in cache_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                cache[rec["q"]] = [
                    v for v in (rec.get("variants") or [])
                    if isinstance(v, str) and accept_paraphrase(rec["q"], v, unseen, known_codes)
                ]
    todo = [q for q in dict.fromkeys(questions) if q not in cache]
    batches = [todo[i : i + batch] for i in range(0, len(todo), batch)]

    def run_with_status(chunk: list[str]) -> tuple[list[tuple[str, list[str]]], bool]:
        user = json.dumps([{"id": i, "q": q} for i, q in enumerate(chunk)], ensure_ascii=False)
        try:
            res = _call_gemini_para_json(
                _PARA_SYS.format(n=n_variants),
                user,
                gemini_model=gemini_model,
                max_tokens=4096,
                temperature=0.7,
                timeout=75,
            )
        except Exception as exc:  # noqa: BLE001
            msg = str(exc)
            print(f"[GEMINI] lỗi batch: {type(exc).__name__}: {msg[:120]}")
            is_auth_or_quota = any(code in msg for code in ("401", "402", "403", "Payment Required", "Forbidden", "Unauthorized"))
            return [], is_auth_or_quota
        if not isinstance(res, dict):
            return [], False
        out: list[tuple[str, list[str]]] = []
        for item in res.get("results") or []:
            try:
                q = chunk[int(item["id"])]
            except Exception:
                continue
            vs = [v for v in (item.get("variants") or []) if isinstance(v, str) and accept_paraphrase(q, v, unseen, known_codes)]
            out.append((q, list(dict.fromkeys(vs))))
        return out, False

    if batches:
        active_model = gemini_model or os.environ.get("OPENAI_MODEL") or os.environ.get("VLM_MODEL") or "gem/gemini-3.6-flash"
        print(f"[GEMINI] model={active_model} | paraphrase {len(todo)} câu ({len(batches)} batch, batch={batch}, workers={workers}, cache_có_sẵn={len(cache)})...")
        done_batches = 0
        ok_batches = 0
        consec_fatal = 0
        stop_api = False
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        with cache_path.open("a", encoding="utf-8") as fh:
            for i in range(0, len(batches), workers):
                if stop_api:
                    break
                wave = batches[i : i + workers]
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    for chunk_res, had_fatal in pool.map(run_with_status, wave):
                        done_batches += 1
                        if chunk_res:
                            ok_batches += 1
                            consec_fatal = 0
                        elif had_fatal:
                            consec_fatal += 1
                        for q, vs in chunk_res:
                            cache[q] = vs
                            fh.write(json.dumps({"q": q, "variants": vs}, ensure_ascii=False) + "\n")
                        fh.flush()
                        if consec_fatal >= 3:
                            print("[GEMINI] Dừng gọi API sớm do gặp HTTP 401/402/403 liên tiếp; giữ nguyên các biến thể đã cache.")
                            stop_api = True
                            break
                if done_batches % 12 == 0 or done_batches == len(batches) or stop_api:
                    print(f"[GEMINI] tiến độ: {done_batches}/{len(batches)} batch (thành công: {ok_batches}, tổng cache: {len(cache)})")
    return cache


def clone_with_question(s: dict[str, Any], new_q: str, ctx: Ctx) -> dict[str, Any]:
    c = json.loads(json.dumps(s))
    p = payload_of(c)
    old_q = p["cau_hoi_goc"]
    p["cau_hoi_goc"] = new_q
    if p["trang_thai"] != "san_sang" or p["cau_hoi_viet_lai"] == old_q:
        p["cau_hoi_viet_lai"] = new_q
    c["messages"][2]["content"] = json.dumps(p, ensure_ascii=False)
    c["messages"][1]["content"] = c["messages"][1]["content"].replace(f"Câu hỏi: {old_q}", f"Câu hỏi: {new_q}", 1)
    c["id"] = ctx.sid("para")
    c["split_group"] = s.get("split_group") or s["conversation_id"]
    c["conversation_id"] = ctx.conv()
    c["origin"] = "gemini_para"
    return c


# ============================================================ Mã giả tổng hợp (chỉ sinh từ `train`, ≤ 8% tổng)
def make_df_aug(df: pd.DataFrame) -> pd.DataFrame:
    tickers = sorted(df["ma"].unique().tolist())
    parts = [df]
    for i, z in enumerate(SYNTH_TICKERS):
        donor = df[df["ma"] == tickers[i % len(tickers)]].copy()
        donor["ma"] = z
        parts.append(donor)
    return pd.concat(parts, ignore_index=True)


def synth_group(group: list[dict[str, Any]], real_codes: list[str], rng: random.Random, ctx: Ctx) -> list[dict[str, Any]] | None:
    text = " ".join(m["content"] for s in group for m in s["messages"][1:])
    present = [t for t in real_codes if re.search(rf"\b{t}\b", text)]
    if not present or len(present) > len(SYNTH_TICKERS):
        return None
    alias_words = [a for t in present for a in TICKER_ALIASES.get(t, [])]
    if any(a.lower() in text.lower() for a in alias_words):
        return None
    fakes = rng.sample(list(SYNTH_TICKERS), len(present))
    mapping = dict(zip(present, fakes))
    pat = re.compile(r"\b(" + "|".join(present) + r")\b")
    new_cid = ctx.conv()
    out: list[dict[str, Any]] = []
    for s in group:
        c = json.loads(json.dumps(s))
        for i in (1, 2):
            c["messages"][i]["content"] = pat.sub(lambda m: mapping[m.group(1)], c["messages"][i]["content"])
        c["id"] = ctx.sid("syn")
        c["split_group"] = s.get("split_group") or s["conversation_id"]
        c["conversation_id"] = new_cid
        c["source"] = "vn_bctc_v2_synth"
        c["origin"] = "synthetic_ticker"
        out.append(c)
    return out


# ============================================================ Chọn mẫu có giới hạn khuôn câu
def select_pool(
    pool: list[dict[str, Any]],
    quota: int,
    rng: random.Random,
    codes: tuple[str, ...],
    *,
    mask_cap: int,
    code_cap: int = CODE_CAP,
) -> list[dict[str, Any]]:
    items = list(pool)
    rng.shuffle(items)
    # Ưu tiên biến thể Gemini paraphrase & hard-negative near-miss lên đầu
    items.sort(key=lambda s: 0 if s.get("origin") in {"gemini_para", "nearmiss_v4"} else (1 if s.get("origin") in {"compositional_v4", "compound_v4", "abstain_v4"} else 2))
    cm: Counter[str] = Counter()
    cc: Counter[str] = Counter()
    seen: set[tuple[str, str]] = set()
    out: list[dict[str, Any]] = []
    leftover: list[dict[str, Any]] = []
    for s in items:
        q = question_of(s)
        p = payload_of(s)
        sig = (_norm(q), p.get("pandas_code") or p.get("thong_diep") or "")
        if sig in seen:
            continue
        m = mask_question(q, codes)
        code_key = p.get("pandas_code")
        if cm[m] >= mask_cap or (code_key and cc[code_key] >= code_cap):
            leftover.append(s)
            continue
        seen.add(sig)
        cm[m] += 1
        if code_key:
            cc[code_key] += 1
        out.append(s)
        if len(out) >= quota:
            break
    # Nếu chưa đủ quota (do mask_cap chặt), nới nhẹ trên phần đã khác nội dung (`sig`)
    if len(out) < quota and leftover:
        for s in leftover:
            q = question_of(s)
            p = payload_of(s)
            sig = (_norm(q), p.get("pandas_code") or p.get("thong_diep") or "")
            if sig in seen:
                continue
            m = mask_question(q, codes)
            if cm[m] >= mask_cap * 2:
                continue
            seen.add(sig)
            cm[m] += 1
            out.append(s)
            if len(out) >= quota:
                break
    return out


def select_convs(pool: list[dict[str, Any]], quota_turns: int, rng: random.Random, codes: tuple[str, ...]) -> list[dict[str, Any]]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for s in pool:
        groups[s["conversation_id"]].append(s)
    cids = sorted(groups)
    rng.shuffle(cids)
    seen_fp: set[str] = set()
    first_mask: Counter[str] = Counter()
    out: list[dict[str, Any]] = []
    leftover: list[list[dict[str, Any]]] = []
    for cid in cids:
        turns = sorted(groups[cid], key=lambda x: int(x.get("turn_index", 1)))
        if len(turns) < 2 or [int(t.get("turn_index", 1)) for t in turns] != list(range(1, len(turns) + 1)):
            continue
        fp = "|".join(mask_question(question_of(t), codes) for t in turns)
        fm = mask_question(question_of(turns[0]), codes)
        if fp in seen_fp:
            continue
        if first_mask[fm] >= 6:
            leftover.append(turns)
            continue
        seen_fp.add(fp)
        first_mask[fm] += 1
        out.extend(turns)
        if len(out) >= quota_turns:
            break
    if len(out) < quota_turns:
        for turns in leftover:
            out.extend(turns)
            if len(out) >= quota_turns:
                break
    return out


def trim_to_quota(samples: list[dict[str, Any]], quotas: dict[str, int]) -> list[dict[str, Any]]:
    by_cat: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for s in samples:
        by_cat[s["category"]].append(s)
    out: list[dict[str, Any]] = []
    for cat, items in by_cat.items():
        q = quotas.get(cat)
        if q is None:
            out.extend(items)
        elif cat == "multiturn":
            groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for s in items:
                groups[s["conversation_id"]].append(s)
            n = 0
            for _, g in groups.items():
                if n >= q:
                    break
                g_sorted = sorted(g, key=lambda x: int(x.get("turn_index", 1)))
                out.extend(g_sorted)
                n += len(g_sorted)
        else:
            out.extend(items[:q])
    return out


# ============================================================ Chia tập & audit
def split_v4(samples: list[dict[str, Any]], seed: int, val_ratio: float = 0.10) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for s in samples:
        groups[str(s.get("split_group") or s["conversation_id"])].append(s)
    keys = sorted(groups)
    random.Random(seed).shuffle(keys)
    by_cat: dict[str, list[str]] = defaultdict(list)
    for k in keys:
        by_cat[groups[k][0]["category"]].append(k)
    val_keys: set[str] = set()
    for _, ks in by_cat.items():
        val_keys.update(ks[: max(1, int(round(len(ks) * val_ratio)))])
    train: list[dict[str, Any]] = []
    val: list[dict[str, Any]] = []
    for k in keys:
        target = val if k in val_keys else train
        target.extend(groups[k])
    return train, val


def audit_sample(train: list[dict[str, Any]], n: int, seed: int) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    want = {
        "gemini_para": 0.20,
        "nearmiss_v4": 0.05,
        "abstention": 0.20,
        "multiturn": 0.20,
        "compound": 0.07,
        "synthetic": 0.06,
    }
    by: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for s in train:
        if s.get("origin") == "synthetic_ticker":
            key = "synthetic"
        elif s.get("origin") == "gemini_para":
            key = "gemini_para"
        elif s.get("origin") == "nearmiss_v4":
            key = "nearmiss_v4"
        else:
            key = s["category"]
        by[key].append(s)
    out: list[dict[str, Any]] = []
    for cat, frac in want.items():
        items = list(by.get(cat, []))
        rng.shuffle(items)
        out.extend(items[: int(round(n * frac))])
    used_ids = {s["id"] for s in out}
    rest = [s for v in by.values() for s in v if s["id"] not in used_ids]
    rng.shuffle(rest)
    out.extend(rest[: max(0, n - len(out))])
    return out[:n]


def _max_sim_pair(train_q: list[str], test_q: list[str], *, use_embeddings: bool = False) -> dict[str, Any]:
    if not train_q or not test_q:
        return {"max_sim": 0.0, "encoder": "empty"}
    mat, enc = encode_texts(train_q + test_q, use_embeddings=use_embeddings)
    tr, te = mat[: len(train_q)], mat[len(train_q) :]
    sims = te @ tr.T
    idx = np.unravel_index(int(np.argmax(sims)), sims.shape)
    return {
        "encoder": enc,
        "max_sim": round(float(sims[idx]), 4),
        "top_train": train_q[idx[1]],
        "top_test": test_q[idx[0]],
    }


def _count_unseen_hits(samples: list[dict[str, Any]], unseen: set[str]) -> int:
    hits = 0
    pat = re.compile(r"\b(?:" + "|".join(sorted(unseen)) + r")\b") if unseen else None
    for s in samples:
        if not str(s.get("source") or "").startswith("vn_bctc"):
            continue
        txt = f"{s['messages'][1]['content']}\n{s['messages'][2]['content']}"
        if pat and pat.search(txt):
            hits += 1
            continue
        low = txt.lower()
        norm = _norm(txt)
        if any(al in low or _norm(al) in norm for al in UNSEEN_ALIASES):
            hits += 1
    return hits


def _matrix_top_pair(tr: np.ndarray, te: np.ndarray, train_q: list[str], test_q: list[str], enc: str) -> dict[str, Any]:
    if not train_q or not test_q:
        return {"max_sim": 0.0, "encoder": "empty"}
    sims = te @ tr.T
    idx = np.unravel_index(int(np.argmax(sims)), sims.shape)
    return {
        "encoder": enc,
        "max_sim": round(float(sims[idx]), 4),
        "top_train": train_q[idx[1]],
        "top_test": test_q[idx[0]],
    }


def _drop_lexical_leaks_post_trim(
    samples: list[dict[str, Any]],
    tests: dict[str, list[str]],
    *,
    threshold: float = 0.84,
    use_embeddings: bool = False,
    e5_threshold: float = 0.974,
) -> tuple[list[dict[str, Any]], int]:
    """Lọc hậu kỳ kép: `char3gram_raw < 0.84` VÀ (nếu bật E5) `e5_embedding < 0.974` trên từng bộ test."""
    vn_idx = [i for i, s in enumerate(samples) if str(s.get("source") or "").startswith("vn_bctc")]
    if not vn_idx:
        return samples, 0
    vn_recs = [samples[i] for i in vn_idx]
    vn_qs = [question_of(r) for r in vn_recs]
    valid_tests = [q for qs in tests.values() for q in qs if q]
    if not valid_tests:
        return samples, 0

    bad_groups: set[str] = set()

    def _mark_group(rec: dict[str, Any]) -> None:
        bad_groups.add(str(rec.get("conversation_id") or rec.get("id")))
        if rec.get("split_group"):
            bad_groups.add(str(rec["split_group"]))

    # 1. Lexical char 3-gram TF-IDF guard theo từng bộ test
    for _, qs in tests.items():
        test_recs = [{"cau_hoi": q} for q in qs if q]
        if not test_recs:
            continue
        rpt = kiem_tra_ro_ri(vn_recs, test_recs, threshold=threshold, use_embeddings=False)
        for v_i in rpt.get("violating_train_indices") or []:
            _mark_group(vn_recs[v_i])

    # 2. E5 semantic guard (single-pass)
    if use_embeddings:
        mat, enc = encode_texts(vn_qs + valid_tests, use_embeddings=True)
        if "e5" in str(enc).lower():
            n_tr = len(vn_qs)
            max_e5 = (mat[:n_tr] @ mat[n_tr:].T).max(axis=1)
            for v_i, sim_val in enumerate(max_e5):
                if float(sim_val) >= e5_threshold:
                    _mark_group(vn_recs[v_i])

    if not bad_groups:
        return samples, 0
    kept = [
        s for s in samples
        if str(s.get("conversation_id") or s.get("id")) not in bad_groups
        and str(s.get("split_group") or "") not in bad_groups
    ]
    return kept, len(samples) - len(kept)


def audit_leakage(
    train: list[dict[str, Any]],
    val: list[dict[str, Any]],
    tests: dict[str, list[str]],
    unseen: set[str],
    codes: tuple[str, ...],
    *,
    use_embeddings: bool = True,
) -> dict[str, Any]:
    allq = train + val
    tq_raw = [question_of(s) for s in allq if str(s["source"]).startswith("vn_bctc")]
    tq_mask = [mask_question(q, codes) for q in tq_raw]
    unseen_hits = _count_unseen_hits(allq, unseen)
    train_cids = {s["conversation_id"] for s in train}
    val_cids = {s["conversation_id"] for s in val}
    train_g = {str(s.get("split_group") or s["conversation_id"]) for s in train}
    val_g = {str(s.get("split_group") or s["conversation_id"]) for s in val}
    val_synth = sum(1 for s in val if s.get("source") == "vn_bctc_v2_synth")
    norm_train = {_norm(q) for q in tq_raw}
    rep: dict[str, Any] = {
        "total": len(allq),
        "train": len(train),
        "val": len(val),
        "val_synthetic_count": val_synth,
        "unseen_ticker_hits": unseen_hits,
        "conversation_id_overlap": len(train_cids & val_cids),
        "split_group_overlap": len(train_g & val_g),
        "expected_prompt_sha256": SYSTEM_PROMPT_SHA256,
        "prompt_sha256_mismatches": sum(
            1 for s in allq
            if hashlib.sha256(s["messages"][0]["content"].encode("utf-8")).hexdigest() != SYSTEM_PROMPT_SHA256
        ),
        "leakage_by_test_set": {},
    }
    valid_tests = {name: [q for q in qs if q] for name, qs in tests.items() if any(qs)}
    # Mã hóa 1 lần duy nhất cho toàn bộ train + tất cả test sets (tăng tốc ~3x trên CPU)
    all_test_qs: list[str] = []
    all_test_masks: list[str] = []
    offsets: dict[str, tuple[int, int]] = {}
    for name, qs in valid_tests.items():
        st = len(all_test_qs)
        all_test_qs.extend(qs)
        all_test_masks.extend([mask_question(q, codes) for q in qs])
        offsets[name] = (st, st + len(qs))

    n_tr = len(tq_raw)
    lex_mat, lex_enc = encode_texts(tq_raw + all_test_qs, use_embeddings=False)
    mask_mat, mask_enc = encode_texts(tq_mask + all_test_masks, use_embeddings=False)
    e5_mat, e5_enc = encode_texts(tq_raw + all_test_qs, use_embeddings=True) if use_embeddings else (None, "")

    for name, qs in valid_tests.items():
        st, ed = offsets[name]
        raw_lex = _matrix_top_pair(lex_mat[:n_tr], lex_mat[n_tr + st : n_tr + ed], tq_raw, qs, lex_enc)
        masked_lex = _matrix_top_pair(mask_mat[:n_tr], mask_mat[n_tr + st : n_tr + ed], tq_mask, all_test_masks[st:ed], mask_enc)
        entry: dict[str, Any] = {
            "num_test_questions": len(qs),
            "exact_normalized_matches": sum(1 for q in qs if _norm(q) in norm_train),
            "char3gram_raw": {**raw_lex, "threshold": 0.85, "passed": raw_lex["max_sim"] < 0.85},
            "char3gram_masked_entities": masked_lex,
        }
        if e5_mat is not None:
            e5_res = _matrix_top_pair(e5_mat[:n_tr], e5_mat[n_tr + st : n_tr + ed], tq_raw, qs, e5_enc)
            entry["e5_embedding"] = {**e5_res, "threshold": 0.975, "passed": e5_res["max_sim"] < 0.975}
        rep["leakage_by_test_set"][name] = entry
    return rep


def load_test_questions(paths: list[Path]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for p in paths:
        if p.is_file():
            out[p.stem] = base._load_questions_from_test_json(p)
    if base.DEFAULT_CAU_THU.is_file():
        with base.DEFAULT_CAU_THU.open(encoding="utf-8-sig", newline="") as fh:
            out["cau_thu"] = [r["cau_hoi"] for r in csv.DictReader(fh) if r.get("cau_hoi")]
    return out


# ============================================================ Pipeline chính
def build_v4(
    so_lieu: Path = DEFAULT_SO_LIEU,
    out_dir: Path = DEFAULT_OUT_DIR,
    audit_out: Path | None = DEFAULT_AUDIT_OUT,
    *,
    target_total: int = 5500,
    legacy_target: int = 600,
    oversample: float = 2.0,
    use_gemini: bool = False,
    gemini_model: str | None = None,
    reuse_para_cache: bool = True,
    para_n: int = 1500,
    para_variants: int = 2,
    synth_frac: float = 0.06,
    skip_public: bool = False,
    use_embeddings: bool = True,
    seed: int = SEED,
    unseen_tickers: tuple[str, ...] = ("VNM", "REE"),
    exclude_test_jsons: list[Path] | None = None,
    exclude_threshold: float | None = None,
    dedup_threshold: float = base.DEFAULT_DEDUP_THRESHOLD,
) -> dict[str, Any]:
    assert 0.0 <= synth_frac <= 0.08, "Mã giả tổng hợp phải nằm trong [0, 0.08]."
    unseen = {t.upper() for t in unseen_tickers}
    df_all = base.load_normalized_so_lieu(so_lieu)
    df = df_all.loc[~df_all["ma"].isin(unseen)].copy().reset_index(drop=True)
    sandbox = base._load_hoan_sandbox()
    rng = random.Random(seed)
    ctx = Ctx(df, rng, tag="v4")
    known_codes = set(ctx.tickers) | unseen | set(OTHER_TICKERS) | set(SYNTH_TICKERS)
    codes = tuple(sorted(known_codes))
    ver = Verifier(df, sandbox, make_df_aug(df))
    print(
        f"[V4] {len(df)} dòng | {len(ctx.tickers)} mã train {ctx.tickers} | "
        f"{len(ctx.metrics)} chỉ tiêu | {len(ctx.ratio_keys)} công thức | "
        f"sandbox={'Hoan' if sandbox else 'fallback'}"
    )

    # ---- Public (chỉ split='train', đã chưng cất & cache)
    pub: list[dict[str, Any]] = [] if skip_public else base.load_public_train_samples(limit=400, seed=seed, split="train", hoan_sandbox_fn=sandbox)
    for s in pub:
        s.setdefault("origin", "public_train")

    # Tính quota phần tiếng Việt thật để sau khi cộng public + compound + train-only synth ≈ target_total
    synth_est = int(round(target_total * synth_frac))
    n_vn_real = max(200, target_total - len(pub) - synth_est - COMPOUND_TARGET)
    if target_total < 800:
        comp_target = max(10, int(round(target_total * 0.04)))
        n_vn_real = max(150, target_total - len(pub) - synth_est - comp_target)
    else:
        comp_target = COMPOUND_TARGET

    quotas = {c: max(10, int(round(n_vn_real * f))) for c, f in CATEGORY_SHARE.items()}
    quotas["compound"] = comp_target
    print(f"[V4] target_total={target_total} | quotas={quotas} | public={len(pub)} | synth_target≈{synth_est}")

    # ---- Sinh ứng viên
    def ov(c: str) -> int:
        return max(12, int(quotas[c] * oversample))

    cand: list[dict[str, Any]] = []
    if legacy_target > 0:
        legacy = base.generate_vn_bctc_candidates(
            set(ctx.metrics),
            rng=random.Random(seed),
            target_total=legacy_target,
            df=df,
            tickers=ctx.tickers,
            unseen_tickers=tuple(sorted(unseen)),
        )
        for s in legacy:
            s["origin"] = "rule_v3"
            s["conversation_id"] = "v3" + s["conversation_id"]
            s["id"] = "v3" + s["id"]
        cand += legacy
    else:
        legacy = []

    cand += gen_single(ctx, ov("lookup"), [("lookup", 1.0)])
    cand += gen_single(ctx, ov("compare_rank"), [("rank", 0.58), ("rank_ratio", 0.42)])
    cand += gen_single(ctx, ov("ratios_v2"), [("ratio", 0.62), ("growth", 0.24), ("delta_pct", 0.14)])
    cand += gen_single(ctx, ov("robustness"), [("lookup", 0.36), ("ratio", 0.34), ("rank", 0.15), ("growth", 0.10), ("delta_pct", 0.05)], noisy=True)
    cand += gen_filter(ctx, ov("filter_multi"))
    cand += gen_compound(ctx, max(20, int(quotas["compound"] * 2.0)))
    abst, near = gen_abstention(ctx, max(20, int(quotas["abstention"] * 2.5)))
    nm_extra = gen_nearmiss(ctx, 80 if target_total >= 800 else 12)
    near.extend(nm_extra)
    cand += abst + near
    cand += gen_multiturn(ctx, max(6, int(quotas["multiturn"] / 3.0 * oversample)))
    print(f"[V4] ứng viên thô: {len(cand)} (legacy v3={len(legacy)}, near_miss={len(near)})")

    # ---- Stage 1: Kiểm chứng AST + exec nhanh trên toàn bộ ứng viên thô
    verified = [s for s in cand if ver.ok_fast(s)]
    print(f"[V4] Stage 1 (AST+exec nhanh): {len(verified)}/{len(cand)} | loại: {dict(ver.reasons.most_common(6))}")

    # ---- Gemini paraphrase phân tầng hoặc tái sử dụng paraphrase_cache.jsonl đã kiểm chứng
    para_added = 0
    cache_path = out_dir / "paraphrase_cache.jsonl"
    if use_gemini and para_n > 0:
        by_orig_cat: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for s in verified:
            if s["category"] in PARA_QUOTA_RATIOS and s.get("origin") in {"compositional_v4", "compound_v4", "abstain_v4", "rule_v3", "nearmiss_v4"}:
                by_orig_cat[s["category"]].append(s)
        elig: list[dict[str, Any]] = []
        for cat, frac in PARA_QUOTA_RATIOS.items():
            pool = list(by_orig_cat.get(cat, []))
            rng.shuffle(pool)
            take = max(1, int(round(para_n * frac)))
            elig.extend(pool[:take])
        elig = elig[:para_n]
        cache = gemini_paraphrase(
            [question_of(s) for s in elig],
            n_variants=para_variants,
            cache_path=cache_path,
            unseen=unseen,
            known_codes=known_codes,
            gemini_model=gemini_model,
        )
        for s in elig:
            for v in cache.get(question_of(s), [])[:para_variants]:
                verified.append(clone_with_question(s, v, ctx))
                para_added += 1
        print(f"[V4] Gemini paraphrase: +{para_added} biến thể (đạt kiểm tra bảo toàn thực thể/đơn vị)")
    elif reuse_para_cache and cache_path.is_file():
        cache_map: dict[str, list[str]] = {}
        for line in cache_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                valid_vs = [
                    v for v in (rec.get("variants") or [])
                    if isinstance(v, str) and accept_paraphrase(rec["q"], v, unseen, known_codes)
                ]
                if valid_vs:
                    cache_map[rec["q"]] = list(dict.fromkeys(valid_vs))
        seen_cache_q: set[str] = set()
        for s in list(verified):
            q_s = question_of(s)
            if q_s in cache_map and q_s not in seen_cache_q and s["category"] in PARA_QUOTA_RATIOS:
                seen_cache_q.add(q_s)
                for v in cache_map[q_s][:para_variants]:
                    verified.append(clone_with_question(s, v, ctx))
                    para_added += 1
        print(f"[V4] Tái sử dụng paraphrase_cache.jsonl: +{para_added} biến thể đã kiểm chứng ({len(seen_cache_q)} câu gốc khớp cache)")

    # ---- Chọn theo khuôn câu (masked cap) ở 1.35× quota
    by_cat: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for s in verified:
        by_cat[s["category"]].append(s)
    selected_single: list[dict[str, Any]] = []
    selected_mt: list[dict[str, Any]] = []
    for cat, q in quotas.items():
        pool = by_cat.get(cat, [])
        want = int(math.ceil(q * 1.35))
        if cat == "multiturn":
            selected_mt += select_convs(pool, want, rng, codes)
        else:
            selected_single += select_pool(pool, want, rng, codes, mask_cap=MASK_CAP.get(cat, DEFAULT_MASK_CAP))

    # Tuyệt đối KHÔNG shuffle từng lượt đơn lẻ của hội thoại multiturn!
    rng.shuffle(selected_single)
    mt_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for s in selected_mt:
        mt_groups[str(s["conversation_id"])].append(s)
    mt_cids = list(mt_groups.keys())
    rng.shuffle(mt_cids)
    selected_mt_ordered: list[dict[str, Any]] = []
    for cid in mt_cids:
        selected_mt_ordered.extend(sorted(mt_groups[cid], key=lambda x: int(x.get("turn_index", 1))))

    selected_vn = selected_single + selected_mt_ordered

    # ---- Deduplication + Leakage Guard kép CHỈ trên mẫu tiếng Việt (giữ trọn vẹn 360 lượt ConvFinQA đa lượt tiếng Anh)
    # Với `abstention`, `pham_vi_su_dung` rỗng nên E5 anisotropy (>0.92) sẽ gộp nhầm các câu khác mã/chỉ tiêu/năm.
    # Vì vậy dùng lexical dedup (0.92) cho `abstention` (kèm mask_cap đã áp ở select_pool) và E5 dedup cho phần còn lại,
    # sau đó vẫn kiểm tra dual-metric leakage guard (char3gram < 0.84 + E5 < 0.975) trên TOÀN BỘ mẫu tiếng Việt.
    excl_tests = load_test_questions(list(exclude_test_jsons if exclude_test_jsons is not None else DEFAULT_TEST_JSONS))
    excluded = [q for qs in excl_tests.values() for q in qs]
    selected_abs = [s for s in selected_vn if s.get("category") == "abstention"]
    selected_non_abs = [s for s in selected_vn if s.get("category") != "abstention"]
    deduped_abs, dropped_abs = base.deduplicate_samples(
        selected_abs,
        threshold=0.92,
        excluded_questions=excluded,
        use_embeddings=False,
        exclude_threshold=0.84,
    )
    deduped_non_abs, dropped_non_abs = base.deduplicate_samples(
        selected_non_abs,
        threshold=dedup_threshold,
        excluded_questions=excluded,
        use_embeddings=use_embeddings,
        exclude_threshold=exclude_threshold,
    )
    deduped_vn = deduped_non_abs + deduped_abs
    dropped = dropped_abs + dropped_non_abs
    deduped_vn, dropped_orphan = _group_and_filter_multiturn(deduped_vn)
    print(
        f"[V4] dedup/rò rỉ (VN): -{dropped} (abs=-{dropped_abs}, other=-{dropped_non_abs}) | "
        f"loại multiturn mồ côi: -{dropped_orphan} → {len(deduped_vn)} (+{len(pub)} public nguyên vẹn)"
    )

    final_vn = trim_to_quota(deduped_vn, quotas)
    # Hậu kiểm kép lexical `char3gram < 0.84` + E5 `< 0.974` (tránh lệch IDF / biến thể paraphrase gần test)
    final_vn, dropped_post_leak = _drop_lexical_leaks_post_trim(
        final_vn,
        excl_tests,
        threshold=0.84,
        use_embeddings=use_embeddings,
        e5_threshold=0.974,
    )
    final_vn, d_orph2 = _group_and_filter_multiturn(final_vn)
    dropped_orphan += d_orph2
    if dropped_post_leak:
        print(f"[V4] Hậu kiểm kép (lexical<0.84, E5<0.974): -{dropped_post_leak} mẫu gần test")

    final_real = final_vn + pub

    # ---- Chia train/val TRƯỚC khi tạo mã giả (đảm bảo `val` có 0 mẫu tổng hợp!)
    train_real, val = split_v4(final_real, seed, val_ratio=0.10)

    # ---- Mã giả tổng hợp (`ZAA..ZFT`) chỉ sinh từ `train_real` & chỉ thêm vào `train` (≤ 8% tổng)
    synth: list[dict[str, Any]] = []
    if synth_frac > 0:
        n_synth_max = int(math.floor(len(final_real) * synth_frac / (1.0 - synth_frac)))
        # Giới hạn cứng ≤ 8% tổng tập sau khi cộng synth
        hard_cap = int(math.floor(len(final_real) * 0.08 / 0.92))
        n_synth_max = min(n_synth_max, hard_cap)
        groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for s in train_real:
            if s["category"] in {"lookup", "compare_rank", "ratios_v2", "filter_multi", "multiturn", "compound"} and s["source"] == "vn_bctc_v2":
                groups[str(s["conversation_id"])].append(s)
        gkeys = sorted(groups)
        rng.shuffle(gkeys)
        for k in gkeys:
            if len(synth) >= n_synth_max:
                break
            g = sorted(groups[k], key=lambda x: int(x.get("turn_index", 1)))
            cl = synth_group(g, ctx.tickers, rng, ctx)
            if cl and all(ver.ok_fast(c, aug=True) for c in cl) and len(synth) + len(cl) <= n_synth_max:
                synth.extend(cl)

    train = train_real + synth

    # ---- Stage 2: Kiểm chứng 100% mã duy nhất của tập VN-BCTC cuối qua Hoan Sandbox thật
    # (Bỏ qua `convfinqa_train` vì đã được kiểm chứng trên chính bảng ConvFinQA gốc khi chưng cất vào cache.)
    if sandbox is not None:
        train = [
            s for s in train
            if not str(s.get("source") or "").startswith("vn_bctc")
            or ver.ok_hoan(s, aug=(s.get("source") == "vn_bctc_v2_synth"))
        ]
        val = [
            s for s in val
            if not str(s.get("source") or "").startswith("vn_bctc")
            or ver.ok_hoan(s, aug=False)
        ]
        # Phòng vệ nếu Stage 2 loại 1 lượt multiturn
        train, d_tr = _group_and_filter_multiturn(train)
        val, d_va = _group_and_filter_multiturn(val)
        dropped_orphan += d_tr + d_va
        print(f"[V4] Stage 2 (Hoan Sandbox 100%): unique_verified={len(ver.hoan_cache)} | train={len(train)} | val={len(val)}")

    final = train + val
    assert len(synth) <= 0.08 * len(final) + 1e-9, f"Vượt trần 8% mã giả: {len(synth)}/{len(final)}"
    assert sum(1 for s in val if s.get("source") == "vn_bctc_v2_synth") == 0, "Rò rỉ mã giả vào val!"
    assert _count_unseen_hits(final, unseen) == 0, f"Phát hiện mã/tên Unseen Test {sorted(unseen)} trong tập SFT!"

    out_dir.mkdir(parents=True, exist_ok=True)
    for name, data in (("train_sft.jsonl", train), ("val_sft.jsonl", val)):
        with (out_dir / name).open("w", encoding="utf-8") as fh:
            for s in data:
                fh.write(json.dumps(s, ensure_ascii=False) + "\n")

    audit_n = 0
    if audit_out is not None:
        aud = audit_sample(train, 100, seed)
        audit_out.parent.mkdir(parents=True, exist_ok=True)
        with audit_out.open("w", encoding="utf-8") as fh:
            for s in aud:
                fh.write(json.dumps(s, ensure_ascii=False) + "\n")
        audit_n = len(aud)

    report = audit_leakage(train, val, excl_tests, unseen, codes, use_embeddings=use_embeddings)
    (out_dir / "leakage_audit_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    hold = build_holdout(ctx, ver, 80)
    (out_dir / "holdout_families_eval.json").write_text(json.dumps(hold, ensure_ascii=False, indent=2), encoding="utf-8")

    cat = Counter(s["category"] for s in final)
    turns = Counter(max(int(t.get("turn_index", 1)) for t in g) for g in _group_convs(final, "multiturn"))
    synth_final = sum(1 for s in final if s.get("source") == "vn_bctc_v2_synth")
    stats = {
        "seed": seed,
        "sandbox_source": "src.tinh_so.sandbox_pandas (Hoan)" if sandbox else "local_ast_fallback",
        "hoan_sandbox_verified_count": len(ver.hoan_cache),
        "data_file": str(so_lieu),
        "active_train_tickers": ctx.tickers,
        "unseen_tickers_excluded": sorted(unseen),
        "raw_candidates": len(cand),
        "verified_stage1": len(verified),
        "gemini_paraphrases_added": para_added,
        "reject_reasons": dict(ver.reasons.most_common(10)),
        "dropped_dedup_leak": dropped,
        "dropped_post_trim_leak": dropped_post_leak,
        "dropped_orphan_multiturn": dropped_orphan,
        "final_total": len(final),
        "train_count": len(train),
        "val_count": len(val),
        "val_synthetic_count": sum(1 for s in val if s.get("source") == "vn_bctc_v2_synth"),
        "audit_sample_count": audit_n,
        "synthetic_ticker_count": synth_final,
        "synthetic_ratio": round(synth_final / max(1, len(final)), 4),
        "quotas": quotas,
        "category_distribution": dict(sorted(cat.items())),
        "origin_distribution": dict(Counter(s.get("origin", "?") for s in final)),
        "source_distribution": dict(Counter(s["source"] for s in final)),
        "abstention_subtypes": dict(Counter(s.get("subtype", "-") for s in final if s["category"] == "abstention")),
        "abstention_ratio": round(sum(1 for s in final if payload_of(s)["trang_thai"] != "san_sang") / max(1, len(final)), 4),
        "multiturn_conversations_by_length": dict(sorted(turns.items())),
        "ticker_frequency": dict(
            Counter(
                t
                for s in final
                if s["source"] == "vn_bctc_v2"
                for t in re.findall(r"\b(" + "|".join(ctx.tickers) + r")\b", s["messages"][1]["content"])
            )
        ),
        "system_prompt_sha256": SYSTEM_PROMPT_SHA256,
        "leakage_summary": {
            k: {
                "raw": v["char3gram_raw"]["max_sim"],
                "raw_passed": v["char3gram_raw"]["passed"],
                "masked": v["char3gram_masked_entities"]["max_sim"],
                "exact": v["exact_normalized_matches"],
                **({"e5": v["e5_embedding"]["max_sim"], "e5_passed": v["e5_embedding"]["passed"]} if "e5_embedding" in v else {}),
            }
            for k, v in report["leakage_by_test_set"].items()
        },
    }
    (out_dir / "sft_build_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    return stats


def _group_convs(samples: list[dict[str, Any]], category: str) -> list[list[dict[str, Any]]]:
    g: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for s in samples:
        if s["category"] == category:
            g[str(s["conversation_id"])].append(s)
    return list(g.values())


def build_holdout(ctx: Ctx, ver: Verifier, n: int) -> list[dict[str, Any]]:
    """Bộ đánh giá *họ khuôn câu chưa từng thấy* (mở đầu HOLDOUT_OPEN) — KHÔNG dùng để train."""
    res: list[dict[str, Any]] = []
    tries = 0
    while len(res) < n and tries < 20:
        tries += 1
        for s in gen_single(ctx, n * 3, [("lookup", 0.45), ("ratio", 0.35), ("rank", 0.20)], holdout=True):
            q = question_of(s)
            if any(o.lower() in q.lower() for o in HOLDOUT_OPEN) and ver.ok_fast(s):
                p = payload_of(s)
                res.append({
                    "cau_hoi": q,
                    "pham_vi_su_dung": p["pham_vi_su_dung"],
                    "don_vi_hien_thi": p["don_vi_hien_thi"],
                    "pandas_code": p["pandas_code"],
                })
            if len(res) >= n:
                break
    return res


def main() -> None:
    if base.load_dotenv is not None:
        base.load_dotenv(ROOT_DIR / ".env", override=True)
    ap = argparse.ArgumentParser(description="Sinh SFT v4 (~5.5k mẫu) cho Qwen3.5-4B / A100.")
    ap.add_argument("--so-lieu", type=Path, default=DEFAULT_SO_LIEU)
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    ap.add_argument("--audit-out", type=Path, default=DEFAULT_AUDIT_OUT)
    ap.add_argument("--no-audit-out", action="store_true")
    ap.add_argument("--target-total", type=int, default=5500)
    ap.add_argument("--legacy-target", type=int, default=600, help="Số mẫu nền từ generator v3 (0 để tắt).")
    ap.add_argument("--oversample", type=float, default=2.0)
    ap.add_argument("--use-gemini", action="store_true", help="Paraphrase bằng Gemini (ưu tiên OPENAI_MODEL / GEMINI_API_KEY).")
    ap.add_argument("--gemini-model", type=str, default=None, help="Ghi đè model paraphrase (mặc định: OPENAI_MODEL trong .env).")
    ap.add_argument("--no-para-cache", action="store_true", help="Không tái sử dụng paraphrase_cache.jsonl có sẵn.")
    ap.add_argument("--para-n", type=int, default=1500)
    ap.add_argument("--para-variants", type=int, default=2)
    ap.add_argument("--synth-frac", type=float, default=0.06)
    ap.add_argument("--skip-public", action="store_true")
    ap.add_argument("--no-embeddings", action="store_true")
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--unseen-tickers", nargs="*", default=["VNM", "REE"])
    ap.add_argument("--exclude-test-json", nargs="*", type=Path, default=None)
    ap.add_argument("--exclude-threshold", type=float, default=None)
    a = ap.parse_args()
    stats = build_v4(
        a.so_lieu,
        a.out_dir,
        None if a.no_audit_out else a.audit_out,
        target_total=a.target_total,
        legacy_target=a.legacy_target,
        oversample=a.oversample,
        use_gemini=a.use_gemini,
        gemini_model=a.gemini_model,
        reuse_para_cache=not a.no_para_cache,
        para_n=a.para_n,
        para_variants=a.para_variants,
        synth_frac=a.synth_frac,
        skip_public=a.skip_public,
        use_embeddings=not a.no_embeddings,
        seed=a.seed,
        unseen_tickers=tuple(a.unseen_tickers),
        exclude_test_jsons=a.exclude_test_json,
        exclude_threshold=a.exclude_threshold,
    )
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
