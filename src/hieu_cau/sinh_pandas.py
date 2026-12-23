"""Bộ sinh mã Text-to-Pandas (M1, M3, M4), bộ trích xuất JSON & Self-Correction API.

Đồng bộ trực tiếp với:
- `src/training/prompts.py` (Đức): khớp nguyên văn `SYSTEM_PROMPT_QLORA` & `tao_user_prompt_qlora`.
- `src/tinh_so/ket_noi.py` (Hoan): chữ ký `sua_code_pandas(...)` và phản hồi `direct_cot`.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import time
from typing import Any, Callable

import requests

from .prompts import (
    PHIEN_BAN_NLP_V2,
    SYSTEM_PROMPT_DIRECT_COT,
    SYSTEM_PROMPT_FIX_PANDAS,
    SYSTEM_PROMPT_QLORA,
    tao_user_prompt_qlora,
)


OLLAMA_HOST_MAC_DINH = "http://127.0.0.1:11434"
OLLAMA_MODEL_MAC_DINH = "vnfin-3b"
GEMINI_MODEL_MAC_DINH = "gemini-2.5-flash"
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


def kiem_tra_ollama_san_sang(host: str | None = None, timeout: float = 0.5) -> bool:
    """Kiểm tra nhanh máy chủ Ollama cục bộ có phản hồi tại `/api/tags` hay không."""
    base = (host or os.getenv("OLLAMA_HOST") or OLLAMA_HOST_MAC_DINH).rstrip("/")
    try:
        resp = requests.get(f"{base}/api/tags", timeout=timeout)
        return resp.status_code == 200
    except Exception:
        return False


def goi_ollama_chat(
    messages: list[dict[str, str]],
    *,
    model: str | None = None,
    host: str | None = None,
    timeout: float = 60.0,
) -> str:
    """Gọi Ollama HTTP API với `temperature=0`, `seed=42`, `format='json'`."""
    base = (host or os.getenv("OLLAMA_HOST") or OLLAMA_HOST_MAC_DINH).rstrip("/")
    model_name = model or os.getenv("VNFIN_OLLAMA_MODEL") or OLLAMA_MODEL_MAC_DINH
    payload = {
        "model": model_name,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0, "seed": 42, "top_p": 1},
        "messages": messages,
    }
    resp = requests.post(f"{base}/api/chat", json=payload, timeout=timeout)
    resp.raise_for_status()
    data = resp.json()
    return str(((data.get("message") or {}).get("content")) or "")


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


def sua_code_pandas(
    cau_hoi: str,
    code_cu: str,
    thong_bao_loi: str,
    schema_info: dict[str, Any],
    backend: str = "qlora_local",
    *,
    llm_fn: Callable[..., str] | None = None,
) -> dict[str, Any]:
    """Vòng Self-Correction: sửa `def solve(df):` theo traceback & schema hợp lệ.

    Chữ ký tương thích trực tiếp với lời gọi trong `src/tinh_so/ket_noi.py`.
    """
    user_prompt = (
        f"Câu hỏi: {cau_hoi}\n"
        f"Thông báo lỗi: {thong_bao_loi}\n"
        f"Schema hợp lệ: {json.dumps(schema_info, ensure_ascii=False)}\n"
        f"Mã Python bị lỗi:\n```python\n{code_cu}\n```\n"
        "Hãy sửa lại hàm `def solve(df):` và trả về ĐÚNG 1 đối tượng JSON `nlp-v2.0` hợp lệ."
    )
    if callable(llm_fn):
        raw = llm_fn(SYSTEM_PROMPT_FIX_PANDAS, user_prompt)
    elif backend == "qlora_local":
        if not kiem_tra_ollama_san_sang():
            host = os.getenv("OLLAMA_HOST", OLLAMA_HOST_MAC_DINH)
            model = os.getenv("VNFIN_OLLAMA_MODEL", OLLAMA_MODEL_MAC_DINH)
            raise RuntimeError(
                f"Ollama chưa sẵn sàng tại {host} (model '{model}') để tự sửa mã ở chế độ `qlora_local`."
            )
        raw = goi_ollama_chat([
            {"role": "system", "content": SYSTEM_PROMPT_FIX_PANDAS},
            {"role": "user", "content": user_prompt},
        ])
    elif backend == "hybrid":
        if kiem_tra_ollama_san_sang():
            raw = goi_ollama_chat([
                {"role": "system", "content": SYSTEM_PROMPT_FIX_PANDAS},
                {"role": "user", "content": user_prompt},
            ])
        else:
            raw = goi_llm_api(SYSTEM_PROMPT_FIX_PANDAS, user_prompt, temperature=0.0)
    else:
        raw = goi_llm_api(SYSTEM_PROMPT_FIX_PANDAS, user_prompt, temperature=0.0)

    parsed = _trich_json(raw)
    return chuan_hoa_phan_hoi_nlp_v2(
        parsed,
        che_do=backend if backend in {"llm_api", "qlora_local", "hybrid"} else "qlora_local",
        cau_hoi_goc=cau_hoi,
        cau_hoi_viet_lai=cau_hoi,
    )
