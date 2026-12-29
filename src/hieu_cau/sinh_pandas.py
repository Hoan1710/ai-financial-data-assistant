"""Bộ sinh mã Text-to-Pandas (M1, M3, M4), bộ trích xuất JSON & Self-Correction API.

Đồng bộ trực tiếp với:
- `src/training/prompts.py` (Đức): khớp nguyên văn `SYSTEM_PROMPT_QLORA` & `tao_user_prompt_qlora`.
- `src/tinh_so/ket_noi.py` (Hoan): chữ ký `sua_code_pandas(...)` và phản hồi `direct_cot`.
"""

from __future__ import annotations

import ast
import json
import math
import os
from pathlib import Path
import re
import time
from typing import Any, Callable
from urllib.parse import urlparse

import requests

from .prompts import (
    CHI_TIEU_V2,
    PHIEN_BAN_NLP_V2,
    SYSTEM_PROMPT_DIRECT_COT,
    SYSTEM_PROMPT_EXTERNAL_TABLE,
    SYSTEM_PROMPT_FIX_EXTERNAL_TABLE,
    SYSTEM_PROMPT_FIX_PANDAS,
    SYSTEM_PROMPT_QLORA,
    tao_user_prompt_qlora,
)


OLLAMA_HOST_MAC_DINH = "http://127.0.0.1:11434"
OLLAMA_MODEL_MAC_DINH = "vnfin-3b"
GEMINI_MODEL_MAC_DINH = "gemini-2.5-flash"

_CONG_THUC_GOI_Y_TEXT: dict[str, str] = {
    "roe": "ROE (%) = (loi_nhuan_sau_thue / von_chu_so_huu * 100) với von_chu_so_huu > 0 (dùng số dư cuối kỳ)",
    "roa": "ROA (%) = (loi_nhuan_sau_thue / tong_tai_san * 100) với tong_tai_san > 0 (dùng số dư cuối kỳ)",
    "bien_lai_gop": "Biên lãi gộp (%) = (loi_nhuan_gop / doanh_thu_thuan * 100) với doanh_thu_thuan > 0",
    "bien_rong": "Biên ròng (%) = (loi_nhuan_sau_thue / doanh_thu_thuan * 100) với doanh_thu_thuan > 0",
    "no_tren_vcsh": "Nợ/VCSH (lần) = (no_phai_tra / von_chu_so_huu) với von_chu_so_huu > 0",
    "ty_trong_ton_kho": "Tỷ trọng tồn kho (%) = (hang_ton_kho / tong_tai_san * 100) với tong_tai_san > 0",
    "cfo_tren_lnst": "CFO/LNST (lần) = (tien_thuan_hdkd / loi_nhuan_sau_thue) với loi_nhuan_sau_thue > 0",
    "no_tren_tai_san": "Nợ/TTS (%) = (no_phai_tra / tong_tai_san * 100) với tong_tai_san > 0",
    "vong_quay_ton_kho": "Vòng quay tồn kho (lần) = (doanh_thu_thuan / hang_ton_kho) với hang_ton_kho > 0",
}


def _la_hybrid_chi_offline() -> bool:
    return os.getenv("HYBRID_OFFLINE_ONLY", "").strip().lower() in {"1", "true", "yes", "on"}
OPENAI_MODEL_MAC_DINH = "gpt-4o-mini"

# 5 ví dụ Few-shot hoàn toàn mới cho M3 (không trùng với src/hieu_cau/cau_thu.csv hay các tập test).
FEW_SHOT_M3: tuple[dict[str, str], ...] = (
    # 1. Tra cứu đa chỉ tiêu
    {
        "user": (
            "Câu hỏi: Xem tổng tài sản và vốn chủ sở hữu của MWG trong năm 2024 theo tỷ đồng.\n"
            "Mã đang chọn trên giao diện: [\"MWG\"]\n"
            "Chỉ tiêu gợi ý liên quan: [\"tong_tai_san\", \"von_chu_so_huu\"]\n"
            "Lịch sử hội thoại gần nhất (tối đa 4 lượt): []"
        ),
        "assistant": json.dumps({
            "phien_ban_mau": "nlp-v2.0",
            "che_do": "llm_api",
            "cau_hoi_goc": "Xem tổng tài sản và vốn chủ sở hữu của MWG trong năm 2024 theo tỷ đồng.",
            "cau_hoi_viet_lai": "Xem tổng tài sản và vốn chủ sở hữu của MWG trong năm 2024 theo tỷ đồng.",
            "trang_thai": "san_sang",
            "truong_can_lam_ro": [],
            "thong_diep": None,
            "don_vi_hien_thi": "ty_dong",
            "pham_vi_su_dung": {
                "ma": ["MWG"],
                "nam": [2024],
                "chi_tieu": ["tong_tai_san", "von_chu_so_huu"],
            },
            "pandas_code": (
                "def solve(df):\n"
                "    sub = df[(df['ma'] == 'MWG') & (df['nam'] == 2024) & (df['chi_tieu'].isin(['tong_tai_san', 'von_chu_so_huu']))]\n"
                "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                "    return piv.rename(columns={'tong_tai_san': 'tong_tai_san_dong', 'von_chu_so_huu': 'von_chu_so_huu_dong'})"
            ),
            "yeu_cau": None,
        }, ensure_ascii=False),
    },
    # 2. Công thức v2 (ROE) có bảo vệ mẫu số > 0
    {
        "user": (
            "Câu hỏi: Tính ROE của DGW năm 2025.\n"
            "Mã đang chọn trên giao diện: [\"DGW\"]\n"
            "Chỉ tiêu gợi ý liên quan: [\"loi_nhuan_sau_thue\", \"von_chu_so_huu\"]\n"
            "Lịch sử hội thoại gần nhất (tối đa 4 lượt): []"
        ),
        "assistant": json.dumps({
            "phien_ban_mau": "nlp-v2.0",
            "che_do": "llm_api",
            "cau_hoi_goc": "Tính ROE của DGW năm 2025.",
            "cau_hoi_viet_lai": "Tính ROE của DGW năm 2025.",
            "trang_thai": "san_sang",
            "truong_can_lam_ro": [],
            "thong_diep": None,
            "don_vi_hien_thi": "ty_dong",
            "pham_vi_su_dung": {
                "ma": ["DGW"],
                "nam": [2025],
                "chi_tieu": ["loi_nhuan_sau_thue", "von_chu_so_huu"],
            },
            "pandas_code": (
                "def solve(df):\n"
                "    sub = df[(df['ma'] == 'DGW') & (df['nam'] == 2025) & (df['chi_tieu'].isin(['loi_nhuan_sau_thue', 'von_chu_so_huu']))]\n"
                "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                "    piv['roe_pct'] = piv.apply(lambda r: (r['loi_nhuan_sau_thue'] / r['von_chu_so_huu'] * 100) if r['von_chu_so_huu'] > 0 else None, axis=1)\n"
                "    return piv[['ma', 'nam', 'loi_nhuan_sau_thue', 'von_chu_so_huu', 'roe_pct']].rename(columns={'loi_nhuan_sau_thue': 'loi_nhuan_sau_thue_dong', 'von_chu_so_huu': 'von_chu_so_huu_dong'})"
            ),
            "yeu_cau": None,
        }, ensure_ascii=False),
    },
    # 3. Lọc đa điều kiện đồng thời
    {
        "user": (
            "Câu hỏi: Trong MWG, FRT, PNJ, DGW năm 2024, doanh nghiệp nào có hàng tồn kho chiếm trên 30% tổng tài sản và nợ phải trả lớn hơn vốn chủ sở hữu?\n"
            "Mã đang chọn trên giao diện: [\"MWG\", \"FRT\", \"PNJ\", \"DGW\"]\n"
            "Chỉ tiêu gợi ý liên quan: [\"hang_ton_kho\", \"tong_tai_san\", \"no_phai_tra\", \"von_chu_so_huu\"]\n"
            "Lịch sử hội thoại gần nhất (tối đa 4 lượt): []"
        ),
        "assistant": json.dumps({
            "phien_ban_mau": "nlp-v2.0",
            "che_do": "llm_api",
            "cau_hoi_goc": "Trong MWG, FRT, PNJ, DGW năm 2024, doanh nghiệp nào có hàng tồn kho chiếm trên 30% tổng tài sản và nợ phải trả lớn hơn vốn chủ sở hữu?",
            "cau_hoi_viet_lai": "Trong MWG, FRT, PNJ, DGW năm 2024, doanh nghiệp nào có hàng tồn kho chiếm trên 30% tổng tài sản và nợ phải trả lớn hơn vốn chủ sở hữu?",
            "trang_thai": "san_sang",
            "truong_can_lam_ro": [],
            "thong_diep": None,
            "don_vi_hien_thi": "ty_dong",
            "pham_vi_su_dung": {
                "ma": ["MWG", "FRT", "PNJ", "DGW"],
                "nam": [2024],
                "chi_tieu": ["hang_ton_kho", "tong_tai_san", "no_phai_tra", "von_chu_so_huu"],
            },
            "pandas_code": (
                "def solve(df):\n"
                "    sub = df[(df['ma'].isin(['MWG', 'FRT', 'PNJ', 'DGW'])) & (df['nam'] == 2024)]\n"
                "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                "    piv['ty_trong_ton_kho_pct'] = piv.apply(lambda r: (r['hang_ton_kho'] / r['tong_tai_san'] * 100) if r['tong_tai_san'] > 0 else None, axis=1)\n"
                "    piv['no_tren_vcsh_lan'] = piv.apply(lambda r: (r['no_phai_tra'] / r['von_chu_so_huu']) if r['von_chu_so_huu'] > 0 else None, axis=1)\n"
                "    out = piv[(piv['ty_trong_ton_kho_pct'] > 30) & (piv['no_phai_tra'] > piv['von_chu_so_huu'])]\n"
                "    return out[['ma', 'nam', 'hang_ton_kho', 'tong_tai_san', 'ty_trong_ton_kho_pct', 'no_phai_tra', 'von_chu_so_huu', 'no_tren_vcsh_lan']].rename(columns={'hang_ton_kho': 'hang_ton_kho_dong', 'tong_tai_san': 'tong_tai_san_dong', 'no_phai_tra': 'no_phai_tra_dong', 'von_chu_so_huu': 'von_chu_so_huu_dong'})"
            ),
            "yeu_cau": None,
        }, ensure_ascii=False),
    },
    # 4. Xếp hạng đồng hạng bằng rank(method='min', ascending=False)
    {
        "user": (
            "Câu hỏi: Xếp hạng MWG, FRT, PNJ, DGW theo biên lợi nhuận ròng năm 2025 từ cao xuống thấp.\n"
            "Mã đang chọn trên giao diện: [\"MWG\", \"FRT\", \"PNJ\", \"DGW\"]\n"
            "Chỉ tiêu gợi ý liên quan: [\"loi_nhuan_sau_thue\", \"doanh_thu_thuan\"]\n"
            "Lịch sử hội thoại gần nhất (tối đa 4 lượt): []"
        ),
        "assistant": json.dumps({
            "phien_ban_mau": "nlp-v2.0",
            "che_do": "llm_api",
            "cau_hoi_goc": "Xếp hạng MWG, FRT, PNJ, DGW theo biên lợi nhuận ròng năm 2025 từ cao xuống thấp.",
            "cau_hoi_viet_lai": "Xếp hạng MWG, FRT, PNJ, DGW theo biên lợi nhuận ròng năm 2025 từ cao xuống thấp.",
            "trang_thai": "san_sang",
            "truong_can_lam_ro": [],
            "thong_diep": None,
            "don_vi_hien_thi": "ty_dong",
            "pham_vi_su_dung": {
                "ma": ["MWG", "FRT", "PNJ", "DGW"],
                "nam": [2025],
                "chi_tieu": ["loi_nhuan_sau_thue", "doanh_thu_thuan"],
            },
            "pandas_code": (
                "def solve(df):\n"
                "    sub = df[(df['ma'].isin(['MWG', 'FRT', 'PNJ', 'DGW'])) & (df['nam'] == 2025)]\n"
                "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
                "    piv['bien_rong_pct'] = piv.apply(lambda r: (r['loi_nhuan_sau_thue'] / r['doanh_thu_thuan'] * 100) if r['doanh_thu_thuan'] > 0 else None, axis=1)\n"
                "    piv['hang'] = piv['bien_rong_pct'].rank(method='min', ascending=False)\n"
                "    piv = piv.sort_values(['hang', 'ma'])\n"
                "    return piv[['hang', 'ma', 'nam', 'loi_nhuan_sau_thue', 'doanh_thu_thuan', 'bien_rong_pct']].rename(columns={'loi_nhuan_sau_thue': 'loi_nhuan_sau_thue_dong', 'doanh_thu_thuan': 'doanh_thu_thuan_dong'})"
            ),
            "yeu_cau": None,
        }, ensure_ascii=False),
    },
    # 5. Ví dụ từ chối ngoài phạm vi (Abstention)
    {
        "user": (
            "Câu hỏi: Hệ số P/E của MWG hiện tại là bao nhiêu?\n"
            "Mã đang chọn trên giao diện: [\"MWG\"]\n"
            "Chỉ tiêu gợi ý liên quan: []\n"
            "Lịch sử hội thoại gần nhất (tối đa 4 lượt): []"
        ),
        "assistant": json.dumps({
            "phien_ban_mau": "nlp-v2.0",
            "che_do": "llm_api",
            "cau_hoi_goc": "Hệ số P/E của MWG hiện tại là bao nhiêu?",
            "cau_hoi_viet_lai": "Hệ số P/E của MWG hiện tại là bao nhiêu?",
            "trang_thai": "ngoai_pham_vi",
            "truong_can_lam_ro": [],
            "thong_diep": "Hệ thống không có dữ liệu giá cổ phiếu nên chưa hỗ trợ tính hệ số P/E.",
            "don_vi_hien_thi": "ty_dong",
            "pham_vi_su_dung": {"ma": ["MWG"], "nam": [], "chi_tieu": []},
            "pandas_code": None,
            "yeu_cau": None,
        }, ensure_ascii=False),
    },
)


def _trich_json(raw_text: str) -> dict[str, Any]:
    """Dọn thẻ markdown và trích xuất đối tượng JSON đầu tiên cân bằng ngoặc."""
    if not isinstance(raw_text, str) or not raw_text.strip():
        raise ValueError("Đầu ra mô hình rỗng, không có JSON để phân tích.")

    text = raw_text.strip()
    # Thử parse trực tiếp trước khi dò ngoặc.
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    # Gỡ khối markdown ```json ... ``` nếu có.
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, flags=re.IGNORECASE)
    if fence:
        candidate = fence.group(1).strip()
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            text = candidate

    # Quét cân bằng ngoặc `{...}` tôn trọng chuỗi JSON và ký tự escape.
    start = text.find("{")
    while start != -1:
        depth = 0
        in_str = False
        escaped = False
        for idx in range(start, len(text)):
            ch = text[idx]
            if in_str:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == '"':
                    in_str = False
            else:
                if ch == '"':
                    in_str = True
                elif ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        chunk = text[start : idx + 1]
                        try:
                            parsed = json.loads(chunk)
                            if isinstance(parsed, dict):
                                return parsed
                        except json.JSONDecodeError:
                            break
        start = text.find("{", start + 1)

    raise ValueError(f"Không tìm thấy đối tượng JSON hợp lệ trong đầu ra: {raw_text[:200]}")


def chuan_hoa_phan_hoi_nlp_v2(
    raw_obj: dict[str, Any],
    *,
    che_do: str,
    cau_hoi_goc: str,
    cau_hoi_viet_lai: str,
) -> dict[str, Any]:
    """Chuẩn hóa đối tượng dict về đúng hợp đồng 11 khóa `nlp-v2.0`."""
    if not isinstance(raw_obj, dict):
        raise ValueError("Phản hồi NLP phải là đối tượng JSON.")

    trang_thai = str(raw_obj.get("trang_thai") or "san_sang").strip()
    if trang_thai not in {"san_sang", "can_hoi_lai", "ngoai_pham_vi"}:
        trang_thai = "can_hoi_lai"

    truong = raw_obj.get("truong_can_lam_ro")
    if not isinstance(truong, list):
        truong = []
    truong = [str(x) for x in truong]

    don_vi = raw_obj.get("don_vi_hien_thi")
    if don_vi not in {"dong", "trieu_dong", "ty_dong"}:
        don_vi = "ty_dong"

    scope = raw_obj.get("pham_vi_su_dung")
    if not isinstance(scope, dict):
        scope = {}
    scope_clean = {
        "ma": [str(x).strip().upper() for x in (scope.get("ma") or []) if str(x).strip()],
        "nam": [int(x) for x in (scope.get("nam") or []) if str(x).isdigit()],
        "chi_tieu": [str(x).strip() for x in (scope.get("chi_tieu") or []) if str(x).strip()],
    }

    thong_diep = raw_obj.get("thong_diep")
    pandas_code = raw_obj.get("pandas_code")
    if trang_thai in {"can_hoi_lai", "ngoai_pham_vi"}:
        pandas_code = None
        if not thong_diep:
            thong_diep = "Bạn vui lòng làm rõ yêu cầu cần tra cứu."
    else:
        if isinstance(pandas_code, str):
            pandas_code = pandas_code.strip() or None
        else:
            pandas_code = None

    result: dict[str, Any] = {
        "phien_ban_mau": PHIEN_BAN_NLP_V2,
        "che_do": che_do,
        "cau_hoi_goc": cau_hoi_goc,
        "cau_hoi_viet_lai": str(raw_obj.get("cau_hoi_viet_lai") or cau_hoi_viet_lai),
        "trang_thai": trang_thai,
        "truong_can_lam_ro": truong,
        "thong_diep": thong_diep if thong_diep is None else str(thong_diep),
        "don_vi_hien_thi": don_vi,
        "pham_vi_su_dung": scope_clean,
        "pandas_code": pandas_code,
        "yeu_cau": None,
    }
    return result


def _chuan_hoa_ollama_host(host: str | None = None) -> str:
    """Chuẩn hóa `OLLAMA_HOST` về URL hợp lệ (thêm `http://` và đổi `0.0.0.0` thành `127.0.0.1`)."""
    raw = (host or os.getenv("OLLAMA_HOST") or OLLAMA_HOST_MAC_DINH).strip()
    if "://" not in raw:
        raw = f"http://{raw}"
    parsed = urlparse(raw)
    if parsed.hostname == "0.0.0.0":
        port = f":{parsed.port}" if parsed.port is not None else ""
        path = parsed.path or ""
        raw = f"{parsed.scheme}://127.0.0.1{port}{path}"
    return raw.rstrip("/")


def _la_loopback(url: str) -> bool:
    """Kiểm tra URL đích có phải loopback cục bộ để tránh đi qua proxy hệ thống."""
    return urlparse(url).hostname in {"127.0.0.1", "localhost", "::1"}


def kiem_tra_ollama_san_sang(
    host: str | None = None,
    timeout: float = 3.0,
    model: str | None = None,
) -> bool:
    """Kiểm tra nhanh máy chủ Ollama cục bộ có phản hồi tại `/api/tags` (và tùy chọn kiểm tra model)."""
    base = _chuan_hoa_ollama_host(host)
    try:
        with requests.Session() as sess:
            if _la_loopback(base):
                sess.trust_env = False
            resp = sess.get(f"{base}/api/tags", timeout=timeout)
        if resp.status_code != 200:
            return False
        target = (
            os.getenv("VNFIN_OLLAMA_MODEL") or OLLAMA_MODEL_MAC_DINH
            if model is None
            else model
        ).strip()
        if not target:
            return True
        data = resp.json() or {}
        if not isinstance(data, dict) or not isinstance(data.get("models"), list):
            return True
        models = data["models"]
        for entry in models:
            if not isinstance(entry, dict):
                continue
            for key in ("name", "model"):
                name = str(entry.get(key) or "").strip()
                if not name:
                    continue
                if name == target:
                    return True
                if ":" not in target and (
                    name == f"{target}:latest" or name.split(":", 1)[0] == target
                ):
                    return True
        return False
    except Exception:
        return False


def goi_ollama_chat(
    messages: list[dict[str, str]],
    *,
    model: str | None = None,
    host: str | None = None,
    timeout: float = 120.0,
) -> str:
    """Gọi Ollama HTTP API với `temperature=0`, `seed=42`, `format='json'`."""
    base = _chuan_hoa_ollama_host(host)
    model_name = model or os.getenv("VNFIN_OLLAMA_MODEL") or OLLAMA_MODEL_MAC_DINH
    payload = {
        "model": model_name,
        "stream": False,
        "format": "json",
        "keep_alive": os.getenv("OLLAMA_KEEP_ALIVE", "30m"),
        "options": {"temperature": 0, "seed": 42, "top_p": 1},
        "messages": messages,
    }
    with requests.Session() as sess:
        if _la_loopback(base):
            sess.trust_env = False
        resp = sess.post(f"{base}/api/chat", json=payload, timeout=timeout)
    resp.raise_for_status()
    data = resp.json()
    return str(((data.get("message") or {}).get("content")) or "")


def lam_nong_ollama(
    *,
    model: str | None = None,
    host: str | None = None,
    timeout: float = 30.0,
) -> bool:
    """Nạp sẵn model Ollama vào RAM/VRAM để giảm độ trễ cold-start ở lượt hỏi đầu."""
    try:
        base = _chuan_hoa_ollama_host(host)
        model_name = model or os.getenv("VNFIN_OLLAMA_MODEL") or OLLAMA_MODEL_MAC_DINH
        if not kiem_tra_ollama_san_sang(host=base, model=model_name):
            return False
        payload = {
            "model": model_name,
            "messages": [],
            "keep_alive": os.getenv("OLLAMA_KEEP_ALIVE", "30m"),
        }
        with requests.Session() as sess:
            if _la_loopback(base):
                sess.trust_env = False
            resp = sess.post(f"{base}/api/chat", json=payload, timeout=timeout)
        return resp.status_code == 200
    except Exception:
        return False


def _goi_gemini(
    system_prompt: str,
    user_prompt: str,
    *,
    api_key: str,
    model: str,
    temperature: float = 0.0,
    timeout: float = 60.0,
) -> str:
    """Gọi Gemini API (ưu tiên `google.genai`, fallback REST v1beta qua `requests`)."""
    try:
        from google import genai  # type: ignore
        from google.genai import types  # type: ignore

        client = genai.Client(api_key=api_key)
        last_sdk_err: Exception | None = None
        for attempt in range(3):
            try:
                response = client.models.generate_content(
                    model=model,
                    contents=user_prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=system_prompt,
                        temperature=temperature,
                        response_mime_type="application/json",
                    ),
                )
                return str(response.text or "")
            except Exception as exc:
                last_sdk_err = exc
                if attempt < 2 and any(code in str(exc) for code in ("429", "503", "UNAVAILABLE", "RESOURCE_EXHAUSTED")):
                    time.sleep(1.5 * (attempt + 1))
                    continue
                raise
        raise RuntimeError(f"Lỗi gọi Gemini SDK: {last_sdk_err}")
    except ImportError:
        pass

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {
            "temperature": temperature,
            "responseMimeType": "application/json",
        },
    }
    last_err: Exception | None = None
    for attempt in range(3):
        try:
            resp = requests.post(url, json=payload, timeout=timeout)
            if resp.status_code in (429, 503) and attempt < 2:
                time.sleep(1.5 * (attempt + 1))
                continue
            resp.raise_for_status()
            data = resp.json()
            candidates = data.get("candidates") or []
            if not candidates:
                raise RuntimeError(f"Gemini không trả về candidate: {data}")
            parts = ((candidates[0].get("content") or {}).get("parts")) or []
            return "".join(str(p.get("text") or "") for p in parts)
        except Exception as exc:
            last_err = exc
            if attempt < 2:
                time.sleep(1.0 * (attempt + 1))
    raise RuntimeError(f"Lỗi gọi Gemini API: {last_err}")


def _goi_openai_compatible(
    system_prompt: str,
    user_prompt: str,
    *,
    api_key: str,
    base_url: str,
    model: str,
    temperature: float = 0.0,
    timeout: float = 60.0,
) -> str:
    url = f"{base_url.rstrip('/')}/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "temperature": temperature,
        "seed": 42,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    last_err: Exception | None = None
    for attempt in range(3):
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
            if resp.status_code in (429, 503) and attempt < 2:
                time.sleep(1.5 * (attempt + 1))
                continue
            resp.raise_for_status()
            data = resp.json()
            choices = data.get("choices") or []
            if not choices:
                raise RuntimeError(f"OpenAI-compatible API không trả về choices: {data}")
            return str(((choices[0].get("message") or {}).get("content")) or "")
        except Exception as exc:
            last_err = exc
            if attempt < 2:
                time.sleep(1.0 * (attempt + 1))
    raise RuntimeError(f"Lỗi gọi OpenAI-compatible API: {last_err}")


def goi_llm_api(
    system_prompt: str,
    user_prompt: str,
    *,
    temperature: float = 0.0,
    timeout: float = 60.0,
) -> str:
    """Gọi Cloud LLM API từ biến môi trường (`GEMINI_API_KEY` hoặc `OPENAI_API_KEY`)."""
    gemini_key = os.getenv("GEMINI_API_KEY")
    if gemini_key:
        model = os.getenv("GEMINI_MODEL", GEMINI_MODEL_MAC_DINH)
        return _goi_gemini(
            system_prompt, user_prompt,
            api_key=gemini_key, model=model,
            temperature=temperature, timeout=timeout,
        )

    openai_key = os.getenv("OPENAI_API_KEY")
    if openai_key:
        base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
        model = os.getenv("OPENAI_MODEL", OPENAI_MODEL_MAC_DINH)
        return _goi_openai_compatible(
            system_prompt, user_prompt,
            api_key=openai_key, base_url=base_url, model=model,
            temperature=temperature, timeout=timeout,
        )

    raise RuntimeError(
        "Chưa cấu hình GEMINI_API_KEY hoặc OPENAI_API_KEY để chạy chế độ `llm_api`."
    )


def _doc_csv_mac_dinh() -> str:
    root = Path(__file__).resolve().parents[2]
    for sub in ("v2", "v1"):
        p = root / "data" / sub / "so_lieu.csv"
        if p.is_file():
            return p.read_text(encoding="utf-8-sig")
    return ""


def sinh_direct_cot(
    cau_hoi_goc: str,
    cau_hoi_viet_lai: str | None = None,
    *,
    ma_dang_chon: list[str] | None = None,
    so_lieu_csv: str | None = None,
    llm_fn: Callable[[str, str], str] | None = None,
) -> dict[str, Any]:
    """Chế độ M1 (`direct_cot` — chỉ dùng cho Ablation đo Hallucination Rate)."""
    q_eff = cau_hoi_viet_lai or cau_hoi_goc
    csv_text = so_lieu_csv if so_lieu_csv is not None else _doc_csv_mac_dinh()
    user_prompt = (
        f"Bảng số liệu CSV (đơn vị: đồng):\n{csv_text}\n\n"
        f"Câu hỏi: {q_eff}\n"
        f"Mã đang chọn: {json.dumps(ma_dang_chon or [], ensure_ascii=False)}\n"
        "Hãy tự tính toán từng bước và trả về ĐÚNG 1 JSON có các khóa: "
        "`trang_thai` (`san_sang`|`can_hoi_lai`|`ngoai_pham_vi`), `pham_vi_su_dung`, "
        "`bang` (list[dict] chứa đáp án đã tính), `thong_diep`."
    )
    raw = llm_fn(SYSTEM_PROMPT_DIRECT_COT, user_prompt) if callable(llm_fn) else goi_llm_api(
        SYSTEM_PROMPT_DIRECT_COT, user_prompt, temperature=0.0
    )
    parsed = _trich_json(raw)
    result = chuan_hoa_phan_hoi_nlp_v2(
        parsed,
        che_do="direct_cot",
        cau_hoi_goc=cau_hoi_goc,
        cau_hoi_viet_lai=q_eff,
    )
    result["pandas_code"] = None
    # Giữ trường `bang` / `dap_an` để khớp trực tiếp với nhánh 4 trong src/tinh_so/ket_noi.py.
    if "bang" in parsed:
        result["bang"] = parsed["bang"]
    elif "dap_an" in parsed:
        result["dap_an"] = parsed["dap_an"]
    else:
        result["bang"] = []
    return result


def sinh_pandas_llm_api(
    cau_hoi_goc: str,
    cau_hoi_viet_lai: str | None = None,
    *,
    ma_dang_chon: list[str] | None = None,
    lich_su: list[dict[str, Any]] | None = None,
    schema_hint: list[str] | None = None,
    cong_thuc_goi_y: list[str] | None = None,
    llm_fn: Callable[[str, str], str] | None = None,
) -> dict[str, Any]:
    """Chế độ M3 (`llm_api` — Few-shot Text-to-Pandas qua Gemini / OpenAI-compatible API)."""
    q_eff = cau_hoi_viet_lai or cau_hoi_goc
    few_shot_block = "\n\n".join(
        f"### Ví dụ {idx}\nUser:\n{ex['user']}\nAssistant:\n{ex['assistant']}"
        for idx, ex in enumerate(FEW_SHOT_M3, start=1)
    )
    user_target = tao_user_prompt_qlora(
        q_eff,
        ma_dang_chon=ma_dang_chon,
        lich_su=lich_su,
        schema_hint=schema_hint,
    )
    formula_lines = [
        f"- {_CONG_THUC_GOI_Y_TEXT[f]}"
        for f in (cong_thuc_goi_y or [])
        if f in _CONG_THUC_GOI_Y_TEXT
    ]
    if formula_lines:
        user_target = f"{user_target}\nGợi ý công thức dẫn xuất:\n" + "\n".join(formula_lines)
    user_prompt = f"{few_shot_block}\n\n### Yêu cầu thực tế\nUser:\n{user_target}\nAssistant:"
    raw = llm_fn(SYSTEM_PROMPT_QLORA, user_prompt) if callable(llm_fn) else goi_llm_api(
        SYSTEM_PROMPT_QLORA, user_prompt, temperature=0.0
    )
    parsed = _trich_json(raw)
    return chuan_hoa_phan_hoi_nlp_v2(
        parsed,
        che_do="llm_api",
        cau_hoi_goc=cau_hoi_goc,
        cau_hoi_viet_lai=q_eff,
    )


_CO_NAM_RE = re.compile(r"\b(?:2023|2024|2025)\b")
_CO_MA_HOAC_TAP_RE = re.compile(
    r"\b(?:mwg|frt|pnj|dgw|the gioi di dong|fpt retail|digiworld|top\s*\d|4 ma|cac ma|ma nao|cong ty nao|doanh nghiep nao|nhung ma nao)\b",
    re.IGNORECASE,
)


def _du_thong_tin_chong_hoi_lai_nham(
    cau_hoi: str,
    ma_dang_chon: list[str] | None,
    schema_hint: list[str] | None,
) -> bool:
    if not schema_hint:
        return False
    if not _CO_NAM_RE.search(cau_hoi):
        return False
    if ma_dang_chon:
        return True
    # Chuan hoa bo dau nhe de bat ca "cong ty nao", "4 ma"
    import unicodedata
    norm = "".join(
        c for c in unicodedata.normalize("NFD", cau_hoi.lower().replace("đ", "d"))
        if not unicodedata.combining(c)
    )
    return bool(_CO_MA_HOAC_TAP_RE.search(norm))


def sinh_pandas_qlora_local(
    cau_hoi_goc: str,
    cau_hoi_viet_lai: str | None = None,
    *,
    ma_dang_chon: list[str] | None = None,
    lich_su: list[dict[str, Any]] | None = None,
    schema_hint: list[str] | None = None,
    model: str | None = None,
    host: str | None = None,
    use_few_shot: bool = True,
    llm_fn: Callable[[list[dict[str, str]]], str] | None = None,
) -> dict[str, Any]:
    """Chế độ M4 (`qlora_local` — Ollama `vnfin-3b`, khớp byte-for-byte system prompt train).

    Hỗ trợ ChatML few-shot (`use_few_shot=True`) và 1 vòng chống over-abstention khi
    Retriever đã xác định đầy đủ mã, năm và chỉ tiêu.
    """
    q_eff = cau_hoi_viet_lai or cau_hoi_goc
    user_prompt = tao_user_prompt_qlora(
        q_eff,
        ma_dang_chon=ma_dang_chon,
        lich_su=lich_su,
        schema_hint=schema_hint,
    )
    messages: list[dict[str, str]] = [
        {"role": "system", "content": SYSTEM_PROMPT_QLORA},
    ]
    if use_few_shot:
        for ex in FEW_SHOT_M3[:4]:
            messages.append({"role": "user", "content": ex["user"]})
            messages.append({"role": "assistant", "content": ex["assistant"]})
    messages.append({"role": "user", "content": user_prompt})

    call_fn = llm_fn if callable(llm_fn) else (lambda msgs: goi_ollama_chat(msgs, model=model, host=host))
    raw = call_fn(messages)
    parsed = _trich_json(raw)
    result = chuan_hoa_phan_hoi_nlp_v2(
        parsed,
        che_do="qlora_local",
        cau_hoi_goc=cau_hoi_goc,
        cau_hoi_viet_lai=q_eff,
    )

    # Chống over-abstention: khi Retriever đã xác định đủ mã + năm + chỉ tiêu nhưng 3B lại trả `can_hoi_lai`
    if (
        result["trang_thai"] == "can_hoi_lai"
        and _du_thong_tin_chong_hoi_lai_nham(q_eff, ma_dang_chon, schema_hint)
    ):
        retry_messages = list(messages) + [
            {"role": "assistant", "content": raw},
            {
                "role": "user",
                "content": (
                    "Câu hỏi đã có đầy đủ mã doanh nghiệp, năm và chỉ tiêu hợp lệ trong `df` "
                    f"(chỉ tiêu liên quan: {json.dumps(list(schema_hint or []), ensure_ascii=False)}). "
                    'Không hỏi lại; hãy đặt "trang_thai": "san_sang" và viết hàm `def solve(df):` hợp lệ '
                    "theo đúng JSON `nlp-v2.0`."
                ),
            },
        ]
        try:
            raw_retry = call_fn(retry_messages)
            parsed_retry = _trich_json(raw_retry)
            result_retry = chuan_hoa_phan_hoi_nlp_v2(
                parsed_retry,
                che_do="qlora_local",
                cau_hoi_goc=cau_hoi_goc,
                cau_hoi_viet_lai=q_eff,
            )
            if result_retry["trang_thai"] == "san_sang" and result_retry.get("pandas_code"):
                return result_retry
        except Exception:
            pass

    return result


def _lam_sach_o_mau(val: Any, *, max_cell_chars: int = 120) -> Any:
    """Chuyển ô mẫu của DataFrame về kiểu Python/JSON an toàn (không NaN/Inf, cắt chuỗi dài)."""
    if val is None:
        return None
    try:
        import pandas as pd  # type: ignore

        if val is pd.NA or val is pd.NaT:
            return None
        if isinstance(val, pd.Timestamp):
            return val.isoformat()
    except ImportError:
        pass

    if isinstance(val, bool):
        return val
    if hasattr(val, "item") and callable(val.item):
        try:
            val = val.item()
        except Exception:
            pass
    if isinstance(val, bool):
        return val
    if isinstance(val, int):
        return val
    if isinstance(val, float):
        return val if math.isfinite(val) else None
    try:
        if val != val:  # kiểm tra NaN tổng quát cho float/numpy scalar
            return None
    except Exception:
        pass
    text = str(val)
    if len(text) > max_cell_chars:
        return text[: max_cell_chars - 3] + "..."
    return text


def tom_tat_bang_ngoai(
    df_hoac_schema: Any,
    *,
    so_dong_mau: int = 5,
    max_cell_chars: int = 120,
) -> str:
    """Tóm tắt schema (kích thước, cột + dtype, tối đa `so_dong_mau` dòng mẫu) của bảng ngoài.

    Hỗ trợ linh hoạt 3 dạng đầu vào: `pd.DataFrame`, `dict`, hoặc `str`.
    """
    if isinstance(df_hoac_schema, str):
        return df_hoac_schema.strip()

    if isinstance(df_hoac_schema, dict):
        return json.dumps(df_hoac_schema, ensure_ascii=False, default=str)

    if (
        hasattr(df_hoac_schema, "columns")
        and hasattr(df_hoac_schema, "head")
        and hasattr(df_hoac_schema, "dtypes")
    ):
        cols = [str(c) for c in df_hoac_schema.columns]
        dtypes = {str(k): str(v) for k, v in df_hoac_schema.dtypes.items()}
        n_rows, n_cols = getattr(df_hoac_schema, "shape", (len(df_hoac_schema), len(cols)))
        sample_df = df_hoac_schema.head(max(0, int(so_dong_mau)))
        sample_rows = [
            {str(k): _lam_sach_o_mau(v, max_cell_chars=max_cell_chars) for k, v in row.items()}
            for row in sample_df.to_dict(orient="records")
        ]
        summary = {
            "shape": [int(n_rows), int(n_cols)],
            "columns": cols,
            "dtypes": dtypes,
            "sample_rows": sample_rows,
        }
        return json.dumps(summary, ensure_ascii=False, allow_nan=False)

    return str(df_hoac_schema).strip()


def _chuan_hoa_lich_su_ngoai(lich_su: list[dict[str, Any]] | None) -> list[dict[str, str]]:
    """Chuẩn hóa lịch sử hội thoại bảng ngoài (ConvFinQA hoặc nội bộ), tối đa 6 lượt gần nhất."""
    if not lich_su:
        return []
    out: list[dict[str, str]] = []
    for item in list(lich_su)[-6:]:
        if not isinstance(item, dict):
            continue
        q = item.get("question") or item.get("cau_hoi") or item.get("cau_hoi_viet_lai") or ""
        a = item.get("answer")
        if a is None:
            a = item.get("tra_loi") if item.get("tra_loi") is not None else item.get("tom_tat_bang")
        out.append({"question": str(q), "answer": "" if a is None else str(a)})
    return out


def _trich_code_du_phong(raw_text: str) -> str | None:
    """Trích hàm `def solve(df):` từ khối markdown hoặc văn bản thuần khi LLM không bọc JSON."""
    text = str(raw_text or "").strip()
    if not text:
        return None
    fence = re.search(r"```(?:python|py)?\s*([\s\S]*?)```", text, flags=re.IGNORECASE)
    candidate = fence.group(1).strip() if fence else text
    match = re.search(r"(^def\s+solve\s*\([^\n]*\):[\s\S]*)", candidate, flags=re.MULTILINE)
    if not match:
        return None
    code = match.group(1).strip()
    # Loại bỏ dòng giải thích ngoài khối hàm (dòng không rỗng và không thụt lề sau dòng `def`).
    lines = code.splitlines()
    kept = [lines[0]]
    for line in lines[1:]:
        if not line.strip() or line.startswith((" ", "\t")):
            kept.append(line)
        else:
            break
    cleaned = "\n".join(kept).rstrip()
    return cleaned if cleaned.startswith("def solve(") else None


def _tao_user_prompt_bang_ngoai(
    cau_hoi: str,
    schema_text: str,
    *,
    lich_su: list[dict[str, str]] | None = None,
    ngu_canh: str | None = None,
) -> str:
    parts = [f"Table schema & sample rows:\n{schema_text}"]
    if ngu_canh and str(ngu_canh).strip():
        parts.append(f"Additional text context:\n{str(ngu_canh).strip()}")
    if lich_su:
        parts.append(f"Conversation history (most recent turns):\n{json.dumps(lich_su, ensure_ascii=False)}")
    else:
        parts.append("Conversation history: []")
    parts.append(f"Question: {cau_hoi.strip()}")
    return "\n\n".join(parts)


def sinh_pandas_bang_ngoai(
    cau_hoi: str,
    df_hoac_schema: Any,
    *,
    lich_su: list[dict[str, Any]] | None = None,
    che_do: str = "llm_api",
    ngu_canh: str | None = None,
    so_dong_mau: int = 5,
    model: str | None = None,
    host: str | None = None,
    llm_fn: Callable[[str, str], str] | None = None,
    ollama_fn: Callable[[list[dict[str, str]]], str] | None = None,
    ollama_ready_fn: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """Sinh mã `def solve(df):` cho bảng tùy ý (DataBench Lite / ConvFinQA).

    Bỏ qua hoàn toàn `dinh_tuyen()` và `SchemaRetriever` để không bị bộ lọc
    Out-of-Scope hoặc yêu cầu mã doanh nghiệp VN-BCTC chặn câu hỏi tiếng Anh.
    """
    che_do_hop_le = {"llm_api", "qlora_local", "hybrid", "direct_cot"}
    if che_do not in che_do_hop_le:
        raise ValueError(
            f"Chế độ `{che_do}` không được hỗ trợ cho bảng ngoài. Hợp lệ: {sorted(che_do_hop_le)}"
        )

    t0 = time.perf_counter()
    schema_text = tom_tat_bang_ngoai(df_hoac_schema, so_dong_mau=so_dong_mau)
    lich_su_clean = _chuan_hoa_lich_su_ngoai(lich_su)
    user_prompt = _tao_user_prompt_bang_ngoai(
        cau_hoi, schema_text, lich_su=lich_su_clean, ngu_canh=ngu_canh
    )
    check_ollama = ollama_ready_fn or (lambda: kiem_tra_ollama_san_sang(host=host))

    if che_do == "direct_cot":
        cot_user_prompt = (
            f"{user_prompt}\n\n"
            "Compute the final answer directly (no Python code) and return EXACTLY ONE JSON object "
            'with keys: `trang_thai` ("san_sang"), `dap_an` (scalar/list answer), and `bang` (list[dict]).'
        )
        raw = (
            llm_fn(SYSTEM_PROMPT_DIRECT_COT, cot_user_prompt)
            if callable(llm_fn)
            else goi_llm_api(SYSTEM_PROMPT_DIRECT_COT, cot_user_prompt, temperature=0.0)
        )
        parsed = _trich_json(raw)
        result = chuan_hoa_phan_hoi_nlp_v2(
            parsed,
            che_do="direct_cot",
            cau_hoi_goc=cau_hoi,
            cau_hoi_viet_lai=str(parsed.get("cau_hoi_viet_lai") or cau_hoi),
        )
        result["pandas_code"] = None
        if "bang" in parsed:
            result["bang"] = parsed["bang"]
        if "dap_an" in parsed:
            result["dap_an"] = parsed["dap_an"]
        elif "bang" not in parsed:
            result["bang"] = []
        result["thoi_gian_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
        return result

    def _call_ollama() -> str:
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT_EXTERNAL_TABLE},
            {"role": "user", "content": user_prompt},
        ]
        if callable(ollama_fn):
            return ollama_fn(messages)
        return goi_ollama_chat(messages, model=model, host=host)

    def _call_cloud() -> str:
        if callable(llm_fn):
            return llm_fn(SYSTEM_PROMPT_EXTERNAL_TABLE, user_prompt)
        return goi_llm_api(SYSTEM_PROMPT_EXTERNAL_TABLE, user_prompt, temperature=0.0)

    if che_do == "llm_api":
        raw = _call_cloud()
    elif che_do == "qlora_local":
        if ollama_fn is None and not check_ollama():
            base = host or os.getenv("OLLAMA_HOST", OLLAMA_HOST_MAC_DINH)
            model_name = model or os.getenv("VNFIN_OLLAMA_MODEL", OLLAMA_MODEL_MAC_DINH)
            raise RuntimeError(
                f"Ollama chưa sẵn sàng tại {base} (model '{model_name}') "
                "để chạy chế độ `qlora_local` trên bảng ngoài."
            )
        raw = _call_ollama()
    else:  # hybrid
        if ollama_fn is not None or check_ollama():
            raw = _call_ollama()
        else:
            raw = _call_cloud()

    try:
        parsed = _trich_json(raw)
    except ValueError:
        code_fb = _trich_code_du_phong(raw)
        if not code_fb:
            raise
        parsed = {
            "trang_thai": "san_sang",
            "cau_hoi_viet_lai": cau_hoi,
            "pandas_code": code_fb,
        }

    result = chuan_hoa_phan_hoi_nlp_v2(
        parsed,
        che_do=che_do,
        cau_hoi_goc=cau_hoi,
        cau_hoi_viet_lai=str(parsed.get("cau_hoi_viet_lai") or cau_hoi),
    )
    result["thoi_gian_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
    return result


def _goi_y_sua_syntax(code_cu: str, thong_bao_loi: str, *, tieng_anh: bool = False) -> str:
    """Tạo gợi ý cụ thể cho lỗi cú pháp và lỗi pivot/KeyError phổ biến."""
    err = str(thong_bao_loi or "")
    if not tieng_anh:
        err_low = err.lower()
        if "duplicate entries" in err_low:
            return (
                "\nGợi ý sửa lỗi pivot: `df` chứa nhiều dòng theo `chi_tieu`. "
                "Hãy lọc `df['chi_tieu'] == '<ten_chi_tieu>'` trước khi `pivot(index='ma', columns='nam', values='gia_tri_dong')`, "
                "hoặc dùng `pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong')`."
            )
        if "keyerror" in err_low:
            for metric in CHI_TIEU_V2:
                if metric in err and "pivot(" in code_cu:
                    return (
                        f"\nGợi ý sửa lỗi KeyError `{metric}`: `df` ở dạng dọc gồm các cột `['ma', 'nam', 'chi_tieu', 'gia_tri_dong']`. "
                        f"KHÔNG truyền `values='{metric}'` vào `pivot()`. "
                        f"Hãy lọc `df['chi_tieu'] == '{metric}'` rồi dùng `pivot(index='ma', columns='nam', values='gia_tri_dong')`."
                    )
            m_yr = re.search(r"['\"](202[345])['\"]", err)
            if m_yr:
                yr = m_yr.group(1)
                return (
                    f"\nGợi ý sửa lỗi KeyError năm `'{yr}'`: cột `nam` có kiểu số nguyên `int`. "
                    f"Hãy truy cập `piv[{yr}]` thay vì `piv['{yr}']`."
                )
    if "SyntaxError" not in err:
        return ""
    m = re.search(r"line\s+(\d+)", err)
    offending = ""
    if m:
        line_no = int(m.group(1))
        lines = code_cu.splitlines()
        if 1 <= line_no <= len(lines):
            offending = lines[line_no - 1].strip()
    if tieng_anh:
        detail = f"Offending line: `{offending}`. " if offending else ""
        return f"\nHint: {detail}Check all quotes (' or \") and brackets ((), [], {{}}) are properly closed."
    detail = f"Dòng lỗi: `{offending}`. " if offending else ""
    if "unterminated string" in err.lower():
        return (
            f"\nGợi ý sửa lỗi cú pháp: {detail}"
            "Kiểm tra chuỗi bị thiếu dấu nháy đóng (`'` hoặc `\"`), đặc biệt ở cuối danh sách tên cột `[[...]]`."
        )
    return (
        f"\nGợi ý sửa lỗi cú pháp: {detail}"
        "Kiểm tra cân bằng dấu ngoặc `()`, `[]`, `{}` và dấu nháy `'`/`\"`."
    )


def _co_loi_cu_phap(code_str: str | None) -> bool:
    if not isinstance(code_str, str) or not code_str.strip():
        return True
    try:
        ast.parse(code_str, mode="exec")
        return False
    except SyntaxError:
        return True


def sua_code_pandas(
    cau_hoi: str,
    code_cu: str,
    thong_bao_loi: str,
    schema_info: dict[str, Any],
    backend: str = "qlora_local",
    *,
    la_bang_ngoai: bool = False,
    llm_fn: Callable[..., str] | None = None,
    ollama_fn: Callable[[list[dict[str, str]]], str] | None = None,
    ollama_ready_fn: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """Vòng Self-Correction: sửa `def solve(df):` theo traceback & schema hợp lệ.

    Chữ ký tương thích trực tiếp với lời gọi trong `src/tinh_so/ket_noi.py`.
    Khi `la_bang_ngoai=True`, dùng prompt sửa lỗi bảng ngoài (không ép hậu tố `*_dong`).
    """
    sys_prompt = SYSTEM_PROMPT_FIX_EXTERNAL_TABLE if la_bang_ngoai else SYSTEM_PROMPT_FIX_PANDAS
    hint = _goi_y_sua_syntax(code_cu, thong_bao_loi, tieng_anh=la_bang_ngoai)
    if la_bang_ngoai:
        user_prompt = (
            f"Question: {cau_hoi}\n"
            f"Error message: {thong_bao_loi}{hint}\n"
            f"Table schema: {json.dumps(schema_info, ensure_ascii=False, default=str)}\n"
            f"Failing Python code:\n```python\n{code_cu}\n```\n"
            "Fix `def solve(df):` and return EXACTLY ONE valid JSON object."
        )
    else:
        user_prompt = (
            f"Câu hỏi: {cau_hoi}\n"
            f"Thông báo lỗi: {thong_bao_loi}{hint}\n"
            f"Schema hợp lệ: {json.dumps(schema_info, ensure_ascii=False)}\n"
            f"Mã Python bị lỗi:\n```python\n{code_cu}\n```\n"
            "Hãy sửa lại hàm `def solve(df):` và trả về ĐÚNG 1 đối tượng JSON `nlp-v2.0` hợp lệ."
        )
    check_ollama = ollama_ready_fn or kiem_tra_ollama_san_sang
    has_cloud = (not _la_hybrid_chi_offline()) and bool(
        os.getenv("GEMINI_API_KEY") or os.getenv("OPENAI_API_KEY")
    )
    chat_msgs = [
        {"role": "system", "content": sys_prompt},
        {"role": "user", "content": user_prompt},
    ]
    used_backend = backend if backend in {"llm_api", "qlora_local", "hybrid"} else "qlora_local"

    def _parse_raw(raw_text: str) -> dict[str, Any]:
        try:
            return _trich_json(raw_text)
        except ValueError:
            if not la_bang_ngoai:
                raise
            code_fb = _trich_code_du_phong(raw_text)
            if not code_fb:
                raise
            return {
                "trang_thai": "san_sang",
                "cau_hoi_viet_lai": cau_hoi,
                "pandas_code": code_fb,
            }

    if backend == "qlora_local":
        if callable(ollama_fn):
            raw = ollama_fn(chat_msgs)
        elif callable(llm_fn):
            raw = llm_fn(sys_prompt, user_prompt)
        else:
            if not check_ollama():
                host = os.getenv("OLLAMA_HOST", OLLAMA_HOST_MAC_DINH)
                model = os.getenv("VNFIN_OLLAMA_MODEL", OLLAMA_MODEL_MAC_DINH)
                raise RuntimeError(
                    f"Ollama chưa sẵn sàng tại {host} (model '{model}') để tự sửa mã ở chế độ `qlora_local`."
                )
            raw = goi_ollama_chat(chat_msgs)
        parsed = _parse_raw(raw)
    elif backend == "hybrid":
        if callable(ollama_fn):
            raw = ollama_fn(chat_msgs)
            parsed = _parse_raw(raw)
        elif callable(llm_fn):
            raw = llm_fn(sys_prompt, user_prompt)
            parsed = _parse_raw(raw)
        elif check_ollama():
            try:
                raw = goi_ollama_chat(chat_msgs)
                parsed = _parse_raw(raw)
                cand_code = parsed.get("pandas_code")
                if has_cloud and (
                    _co_loi_cu_phap(cand_code)
                    or (isinstance(cand_code, str) and cand_code.strip() == code_cu.strip())
                ):
                    raw_cloud = goi_llm_api(sys_prompt, user_prompt, temperature=0.0)
                    parsed = _parse_raw(raw_cloud)
                    used_backend = "llm_api"
            except Exception:
                if has_cloud:
                    raw_cloud = goi_llm_api(sys_prompt, user_prompt, temperature=0.0)
                    parsed = _parse_raw(raw_cloud)
                    used_backend = "llm_api"
                else:
                    raise
        else:
            raw = goi_llm_api(sys_prompt, user_prompt, temperature=0.0)
            parsed = _parse_raw(raw)
            used_backend = "llm_api"
    elif callable(llm_fn):
        raw = llm_fn(sys_prompt, user_prompt)
        parsed = _parse_raw(raw)
    else:
        raw = goi_llm_api(sys_prompt, user_prompt, temperature=0.0)
        parsed = _parse_raw(raw)

    return chuan_hoa_phan_hoi_nlp_v2(
        parsed,
        che_do=used_backend,
        cau_hoi_goc=cau_hoi,
        cau_hoi_viet_lai=cau_hoi,
    )
