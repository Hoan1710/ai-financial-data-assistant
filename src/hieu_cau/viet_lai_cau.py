"""ConvFinQA Multi-turn Query Rewriter (giải tham chiếu & tỉnh lược trên lịch sử tối đa 4 lượt)."""

from __future__ import annotations

import re
import time
from typing import Any, Callable
import unicodedata

from .doc_cau_hoi import CONG_TY_TEN_GOI_KHAC, MA_MAC_DINH, _chuan_hoa
from .prompts import SYSTEM_PROMPT_REWRITER


_MAU_DAI_TU_DUNG_DAU = (
    "cong ty dung dau vua roi",
    "ma dung dau vua roi",
    "doanh nghiep dung dau vua roi",
    "ben dung dau vua roi",
    "cong ty cao nhat vua roi",
    "ma cao nhat vua roi",
    "top 1 vua roi",
    "cong ty dung dau",
    "ma dung dau",
    "doanh nghiep dung dau",
    "ben dung dau",
)

_MAU_DAI_TU_KET_QUA_SO_NHIEU = (
    "cac ma do",
    "nhung ma do",
    "cac cong ty do",
    "nhung cong ty do",
    "cac doanh nghiep do",
    "nhung doanh nghiep do",
    "cac ma vua roi",
    "nhung ma vua roi",
    "cac ma nay",
    "cac cong ty nay",
)

_MAU_DAI_TU_KET_QUA_SO_IT = (
    "ma do",
    "cong ty do",
    "doanh nghiep do",
    "ma vua roi",
    "cong ty vua roi",
    "doanh nghiep vua roi",
    "ma ay",
    "cong ty ay",
    "doanh nghiep ay",
    "cua no",
    "ben do",
)

_MAU_THEM_MA = (
    "them",
    "bo sung",
    "cho ca",
)

_MAU_DOI_NAM = (
    "con nam",
    "the con",
    "vay con",
    "xet lai",
    "xem lai",
    "chuyen sang",
    "dieu kien do",
    "dieu kien ay",
    "danh sach nay",
    "danh sach vua xet",
    "tuong tu",
)

_MAU_CHI_TIEU_TU_KHOA = (
    "doanh thu",
    "dtt",
    "loi nhuan",
    "lai gop",
    "lng",
    "lai sau thue",
    "lai rong",
    "lnst",
    "tien thuan",
    "tien kinh doanh",
    "dong tien",
    "cfo",
    "hdkd",
    "tong tai san",
    "tts",
    "no phai tra",
    "tong no",
    "von chu so huu",
    "vcsh",
    "hang ton kho",
    "ton kho",
    "htk",
    "roe",
    "roa",
    "bien",
    "ty le",
    "no/vcsh",
    "d/e",
    "don bay",
    "net income",
    "revenue",
    "total assets",
    "equity",
    "inventory",
    "gross margin",
    "net margin",
)


def _co_cum(text: str, phrases: tuple[str, ...]) -> bool:
    return any(re.search(r"\b" + re.escape(p) + r"\b", text) for p in phrases)


def _tim_ma_trong_cau(cau_hoi: str, ma_hop_le: list[str] | tuple[str, ...] = MA_MAC_DINH) -> list[str]:
    text = _chuan_hoa(cau_hoi)
    valid = {m.upper() for m in ma_hop_le}
    hits: list[tuple[int, str]] = []
    for code in sorted(valid):
        phrases = (code.lower(),) + CONG_TY_TEN_GOI_KHAC.get(code, ())
        positions = [
            match.start()
            for phrase in phrases
            if (match := re.search(r"\b" + re.escape(phrase) + r"\b", text))
        ]
        if positions:
            hits.append((min(positions), code))
    return [code for _, code in sorted(hits)]


def _co_chi_tieu(text: str) -> bool:
    return _co_cum(text, _MAU_CHI_TIEU_TU_KHOA)


def _tim_nam(text: str) -> list[int]:
    return list(dict.fromkeys(int(y) for y in re.findall(r"\b(?:19|20)\d{2}\b", text)))


def co_tham_chieu_hoi_thoai(
    cau_hoi: str,
    ma_hop_le: list[str] | tuple[str, ...] = MA_MAC_DINH,
) -> dict[str, bool]:
    """Phát hiện các dấu hiệu đại từ tham chiếu và tỉnh lược hội thoại."""
    text = _chuan_hoa(cau_hoi)
    co_ct = _co_chi_tieu(text)
    co_ma = bool(_tim_ma_trong_cau(cau_hoi, ma_hop_le))
    co_nam = bool(_tim_nam(text))

    co_dai_tu_dung_dau = _co_cum(text, _MAU_DAI_TU_DUNG_DAU)
    co_dai_tu_so_nhieu = _co_cum(text, _MAU_DAI_TU_KET_QUA_SO_NHIEU)
    co_dai_tu_so_it = _co_cum(text, _MAU_DAI_TU_KET_QUA_SO_IT)
    co_dai_tu_ket_qua = co_dai_tu_dung_dau or co_dai_tu_so_nhieu or co_dai_tu_so_it

    co_them_ma = _co_cum(text, _MAU_THEM_MA) and not co_ct
    co_doi_ma = (not co_ct) and co_ma and (not co_them_ma) and _co_cum(text, ("con", "the con", "vay con"))
    co_con_nam = bool(re.search(r"\bcon\s+(?:nam\s+)?(?:19|20)\d{2}\b", text))
    co_doi_nam = (not co_ct) and (_co_cum(text, _MAU_DOI_NAM) or co_con_nam)
    co_tinh_luoc = (not co_ct and not co_ma and co_nam) and bool(
        re.search(r"^(?:con|the con|vay con|nam)\b", text)
    )

    can_ngu_canh = co_dai_tu_ket_qua or co_them_ma or co_doi_ma or co_doi_nam or co_tinh_luoc
    return {
        "co_dai_tu_dung_dau": co_dai_tu_dung_dau,
        "co_dai_tu_so_nhieu": co_dai_tu_so_nhieu,
        "co_dai_tu_so_it": co_dai_tu_so_it,
        "co_dai_tu_ket_qua": co_dai_tu_ket_qua,
        "co_them_ma": co_them_ma,
        "co_doi_ma": co_doi_ma,
        "co_doi_nam": co_doi_nam,
        "co_tinh_luoc": co_tinh_luoc,
        "can_ngu_canh": can_ngu_canh,
    }


def _thay_danh_sach_ma_trong_cau(cau_cu: str, ma_cu: list[str], ma_moi: list[str]) -> str:
    """Cập nhật danh sách mã trong câu hỏi lượt trước khi người dùng thêm mã mới."""
    if not ma_cu:
        return f"{cau_cu.rstrip('?.! ')} (xét thêm {', '.join(ma_moi)})?"
    pattern = re.compile(
        r"\b(?:" + "|".join(re.escape(m) for m in ma_cu) + r")\b"
        + r"(?:\s*(?:,|và|va|&)\s*\b(?:" + "|".join(re.escape(m) for m in ma_cu) + r")\b)*",
        flags=re.IGNORECASE,
    )
    chuoi_ma_moi = ", ".join(ma_moi)
    if pattern.search(cau_cu):
        return pattern.sub(chuoi_ma_moi, cau_cu, count=1)
    return f"Xét {', '.join(ma_moi)}: {cau_cu}"


def _thay_cum_khong_dau(cau_goc: str, mau_khong_dau: tuple[str, ...], thay_the: str) -> tuple[str, bool]:
    """Thay thế cụm từ tiếng Việt theo khớp không dấu nhưng giữ nguyên dấu phần còn lại."""
    norm_chars: list[str] = []
    orig_spans: list[tuple[int, int]] = []

    for idx, ch in enumerate(cau_goc):
        low = ch.lower().replace("đ", "d")
        decomposed = unicodedata.normalize("NFD", low)
        stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
        for s_ch in stripped:
            norm_chars.append(s_ch)
            orig_spans.append((idx, idx + 1))

    norm_str = "".join(norm_chars)
    # Chuẩn hóa khoảng trắng liên tiếp sang 1 dấu cách nhưng vẫn giữ chỉ số gốc.
    compact_chars: list[str] = []
    compact_spans: list[tuple[int, int]] = []
    prev_space = True
    for ch, sp in zip(norm_str, orig_spans):
        if ch.isspace():
            if not prev_space:
                compact_chars.append(" ")
                compact_spans.append(sp)
            prev_space = True
        else:
            compact_chars.append(ch)
            compact_spans.append(sp)
            prev_space = False
    if compact_chars and compact_chars[-1] == " ":
        compact_chars.pop()
        compact_spans.pop()
    compact_str = "".join(compact_chars)

    for phrase in sorted(mau_khong_dau, key=len, reverse=True):
        m = re.search(r"\b" + re.escape(phrase) + r"\b", compact_str)
        if m:
            start_orig = compact_spans[m.start()][0]
            end_orig = compact_spans[m.end() - 1][1]
            # Mở rộng nếu ngay sau end_orig còn combining mark trong chuỗi gốc.
            while end_orig < len(cau_goc) and unicodedata.combining(cau_goc[end_orig]):
                end_orig += 1
            return cau_goc[:start_orig] + thay_the + cau_goc[end_orig:], True
    return cau_goc, False


def _ket_qua_rewriter(
    trang_thai: str,
    cau_hoi_viet_lai: str,
    da_viet_lai: bool,
    thong_diep: str | None,
    truong_can_lam_ro: list[str],
    t0: float,
) -> dict[str, Any]:
    return {
        "trang_thai": trang_thai,
        "cau_hoi_viet_lai": cau_hoi_viet_lai,
        "da_viet_lai": da_viet_lai,
        "thong_diep": thong_diep,
        "truong_can_lam_ro": truong_can_lam_ro,
        "thoi_gian_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


def _chuan_hoa_lich_su_dau_vao(
    lich_su: list[dict[str, Any]] | None,
    ma_hop_le: list[str] | tuple[str, ...] = MA_MAC_DINH,
) -> list[dict[str, Any]]:
    """Chấp nhận cả lịch sử cấu trúc (`ma_da_xet`, `ma_ket_qua`, `nam`) lẫn lịch sử ChatML (`role`/`content`)."""
    raw = [turn for turn in (lich_su or []) if isinstance(turn, dict)]
    if not raw:
        return []
    # Nếu đã có ít nhất một lượt cấu trúc, giữ nguyên định dạng gốc.
    has_structured = any(
        any(k in t for k in ("cau_hoi_viet_lai", "ma_da_xet", "ma_ket_qua", "nam", "chi_tieu"))
        for t in raw
    )
    if has_structured:
        return raw[-4:]

    # Chuyển đổi cặp ChatML user/assistant -> dict cấu trúc.
    structured: list[dict[str, Any]] = []
    pending_user: str | None = None
    for msg in raw:
        role = str(msg.get("role") or "").strip().lower()
        content = str(msg.get("content") or "").strip()
        if not content:
            continue
        if role == "user":
            if pending_user is not None:
                u_norm = _chuan_hoa(pending_user)
                structured.append({
                    "cau_hoi_viet_lai": pending_user,
                    "ma_da_xet": _tim_ma_trong_cau(pending_user, ma_hop_le),
                    "ma_ket_qua": [],
                    "nam": _tim_nam(u_norm),
                    "chi_tieu": [],
                })
            pending_user = content
        elif role == "assistant":
            u_text = pending_user or ""
            pending_user = None
            u_ma = _tim_ma_trong_cau(u_text, ma_hop_le) if u_text else []
            a_ma = _tim_ma_trong_cau(content, ma_hop_le)
            u_nam = _tim_nam(_chuan_hoa(u_text)) if u_text else []
            a_nam = _tim_nam(_chuan_hoa(content))
            structured.append({
                "cau_hoi_viet_lai": u_text or content,
                "ma_da_xet": u_ma or a_ma,
                "ma_ket_qua": a_ma,
                "nam": u_nam or a_nam,
                "chi_tieu": [],
                "tom_tat_bang": content[:180],
            })
    if pending_user is not None:
        u_norm = _chuan_hoa(pending_user)
        structured.append({
            "cau_hoi_viet_lai": pending_user,
            "ma_da_xet": _tim_ma_trong_cau(pending_user, ma_hop_le),
            "ma_ket_qua": [],
            "nam": _tim_nam(u_norm),
            "chi_tieu": [],
        })
    return structured[-4:]


def viet_lai_cau_hoi(
    cau_hoi: str,
    ma_dang_chon: list[str] | None = None,
    lich_su: list[dict[str, Any]] | None = None,
    bat_dau_lai: bool = False,
    backend: str = "qlora_local",
    llm_fn: Callable[[str, str], str] | None = None,
    ma_hop_le: list[str] | tuple[str, ...] = MA_MAC_DINH,
) -> dict[str, Any]:
    """Viết lại câu hỏi đa lượt thành 1 câu tiếng Việt độc lập (tối đa 4 lượt lịch sử)."""
    t0 = time.perf_counter()
    if not isinstance(cau_hoi, str):
        raise TypeError("cau_hoi phải là chuỗi văn bản.")

    cau_sach = " ".join(cau_hoi.split())
    if not cau_sach:
        return _ket_qua_rewriter(
            "can_hoi_lai", "", False,
            "Bạn muốn tra cứu hoặc so sánh thông tin gì?",
            ["cau_hoi"], t0,
        )

    history_eff = [] if bat_dau_lai else _chuan_hoa_lich_su_dau_vao(lich_su, ma_hop_le=ma_hop_le)

    flags = co_tham_chieu_hoi_thoai(cau_sach, ma_hop_le=ma_hop_le)
    text_norm = _chuan_hoa(cau_sach)
    mentioned = _tim_ma_trong_cau(cau_sach, ma_hop_le=ma_hop_le)
    years = _tim_nam(text_norm)

    # 1. Fast-path (< 1ms): câu độc lập, không có dấu hiệu tham chiếu/tỉnh lược.
    if not flags["can_ngu_canh"]:
        return _ket_qua_rewriter("san_sang", cau_sach, False, None, [], t0)

    # 2. Chặn bịa ngữ cảnh khi lịch sử rỗng hoặc đã bấm bắt đầu lại.
    if not history_eff:
        missing: list[str] = []
        if not mentioned and not (ma_dang_chon or []):
            missing.append("ma")
        if not years:
            missing.append("nam")
        if not _co_chi_tieu(text_norm):
            missing.extend(["chi_tieu", "phep"])
        if not missing:
            missing = ["ma", "chi_tieu"]
        if years and not _co_chi_tieu(text_norm):
            msg = f"Bạn muốn xét mã nào và chỉ tiêu hoặc điều kiện nào trong năm {years[0]}?"
        elif mentioned and not _co_chi_tieu(text_norm):
            msg = f"Bạn muốn xem chỉ tiêu hoặc điều kiện nào của {', '.join(mentioned)} và trong năm nào?"
        else:
            msg = "Chưa có ngữ cảnh lượt trước để giải tham chiếu. Bạn vui lòng nêu rõ mã, chỉ tiêu và năm cần xem."
        return _ket_qua_rewriter("can_hoi_lai", cau_sach, False, msg, missing, t0)

    last_turn = history_eff[-1]
    last_question = str(last_turn.get("cau_hoi_viet_lai") or last_turn.get("cau_hoi") or "").strip()
    ma_da_xet = [str(m).strip().upper() for m in (last_turn.get("ma_da_xet") or []) if str(m).strip()]
    ma_ket_qua = [str(m).strip().upper() for m in (last_turn.get("ma_ket_qua") or []) if str(m).strip()]
    last_years = [int(y) for y in (last_turn.get("nam") or []) if str(y).isdigit()]
    if not last_years and last_question:
        last_years = _tim_nam(_chuan_hoa(last_question))

    # 3A. Giải đại từ tham chiếu tới kết quả vừa trả (`ma_ket_qua`).
    if flags["co_dai_tu_ket_qua"]:
        if not ma_ket_qua:
            return _ket_qua_rewriter(
                "can_hoi_lai",
                cau_sach,
                False,
                "Lượt trước không có mã nào thỏa điều kiện/kết quả để tham chiếu. Bạn muốn hỏi về mã nào?",
                ["ma"],
                t0,
            )
        if flags["co_dai_tu_dung_dau"] or (flags["co_dai_tu_so_it"] and not flags["co_dai_tu_so_nhieu"]):
            thay_ma = ma_ket_qua[0]
        else:
            thay_ma = ", ".join(ma_ket_qua)

        da_thay = False
        cau_moi = cau_sach
        for group in (_MAU_DAI_TU_DUNG_DAU, _MAU_DAI_TU_KET_QUA_SO_NHIEU, _MAU_DAI_TU_KET_QUA_SO_IT):
            for phrase in sorted(group, key=len, reverse=True):
                replacement = f"của {thay_ma}" if phrase == "cua no" else thay_ma
                cau_moi, ok = _thay_cum_khong_dau(cau_moi, (phrase,), replacement)
                if ok:
                    da_thay = True
                    break
            if da_thay:
                break
        if da_thay:
            # Nếu câu có đại từ nhưng không lặp lại chỉ tiêu/điều kiện (vd. "Còn năm 2024 của mã đó thì sao?"),
            # kế thừa câu hỏi lượt trước với mã vừa giải tham chiếu và năm mới (nếu có).
            if not _co_chi_tieu(_chuan_hoa(cau_moi)) and last_question:
                if len(years) == 1 and len(last_years) >= 2:
                    return _ket_qua_rewriter(
                        "can_hoi_lai",
                        cau_sach,
                        False,
                        f"Lượt trước so sánh hai năm ({last_years[0]} và {last_years[-1]}). Bạn muốn so năm {years[0]} với năm gốc nào?",
                        ["nam", "nam_goc"],
                        t0,
                    )
                ma_thay_ds = (
                    [thay_ma]
                    if (flags["co_dai_tu_dung_dau"] or (flags["co_dai_tu_so_it"] and not flags["co_dai_tu_so_nhieu"]))
                    else ma_ket_qua
                )
                cau_ke_thua = (
                    _thay_danh_sach_ma_trong_cau(last_question, ma_da_xet, ma_thay_ds)
                    if ma_da_xet
                    else f"Xét {thay_ma}: {last_question}"
                )
                if len(years) == 1:
                    if re.search(r"\b(?:19|20)\d{2}\b", cau_ke_thua):
                        cau_ke_thua = re.sub(r"\b(?:19|20)\d{2}\b", str(years[0]), cau_ke_thua, count=1)
                    else:
                        cau_ke_thua = f"{cau_ke_thua.rstrip('?.! ')} năm {years[0]}?"
                return _ket_qua_rewriter("san_sang", cau_ke_thua, True, None, [], t0)
            # Kế thừa năm từ lượt trước nếu câu hỏi tiếp không nêu năm.
            if not years and len(last_years) == 1:
                cau_moi = f"{cau_moi.rstrip('?.! ')} năm {last_years[0]}?"
            return _ket_qua_rewriter("san_sang", cau_moi, True, None, [], t0)

    # 3B. Thêm mã vào phạm vi đang xét (`ma_da_xet`).
    if flags["co_them_ma"]:
        if not mentioned:
            return _ket_qua_rewriter(
                "can_hoi_lai",
                cau_sach,
                False,
                "Bạn muốn thêm mã doanh nghiệp nào vào danh sách đang xét?",
                ["ma"],
                t0,
            )
        ma_moi = list(dict.fromkeys(ma_da_xet + mentioned))
        if last_question:
            cau_moi = _thay_danh_sach_ma_trong_cau(last_question, ma_da_xet, ma_moi)
            if len(years) == 1 and len(last_years) == 1 and years[0] != last_years[0]:
                cau_moi = re.sub(r"\b(?:19|20)\d{2}\b", str(years[0]), cau_moi, count=1)
            return _ket_qua_rewriter("san_sang", cau_moi, True, None, [], t0)

    # 3B-2. Đổi sang mã khác ("Còn FRT thì sao?", "Thế còn PNJ?").
    if flags["co_doi_ma"] and last_question and mentioned:
        if len(years) == 1 and len(last_years) >= 2:
            return _ket_qua_rewriter(
                "can_hoi_lai",
                cau_sach,
                False,
                f"Lượt trước so sánh hai năm ({last_years[0]} và {last_years[-1]}). Bạn muốn so năm {years[0]} với năm gốc nào?",
                ["nam", "nam_goc"],
                t0,
            )
        cau_moi = _thay_danh_sach_ma_trong_cau(last_question, ma_da_xet, mentioned)
        if len(years) == 1 and len(last_years) == 1 and years[0] != last_years[0]:
            cau_moi = re.sub(r"\b(?:19|20)\d{2}\b", str(years[0]), cau_moi, count=1)
        return _ket_qua_rewriter("san_sang", cau_moi, True, None, [], t0)

    # 3C. Đổi năm / xem lại điều kiện trên toàn bộ `ma_da_xet`.
    if flags["co_doi_nam"] or flags["co_tinh_luoc"]:
        if len(years) == 1:
            if len(last_years) >= 2:
                return _ket_qua_rewriter(
                    "can_hoi_lai",
                    cau_sach,
                    False,
                    f"Lượt trước so sánh hai năm ({last_years[0]} và {last_years[-1]}). Bạn muốn so năm {years[0]} với năm gốc nào?",
                    ["nam", "nam_goc"],
                    t0,
                )
            if last_question:
                if re.search(r"\b(?:19|20)\d{2}\b", last_question):
                    cau_moi = re.sub(r"\b(?:19|20)\d{2}\b", str(years[0]), last_question, count=1)
                else:
                    cau_moi = f"{last_question.rstrip('?.! ')} năm {years[0]}?"
                # Đảm bảo câu viết lại vẫn tự chứa mã nếu lượt trước dựa vào mã chọn trên UI.
                if ma_da_xet and not any(
                    re.search(r"\b" + re.escape(m) + r"\b", cau_moi, flags=re.IGNORECASE)
                    for m in ma_da_xet
                ):
                    cau_moi = f"Xét {', '.join(ma_da_xet)}: {cau_moi}"
                return _ket_qua_rewriter("san_sang", cau_moi, True, None, [], t0)
        elif not years and not mentioned and not callable(llm_fn):
            return _ket_qua_rewriter(
                "can_hoi_lai",
                cau_sach,
                False,
                "Bạn muốn chuyển sang xét năm nào?",
                ["nam"],
                t0,
            )

    # 4. Fallback LLM cho các câu đa lượt tự do phức tạp ngoài mẫu xác định.
    user_payload = (
        f"Câu hỏi hiện tại: {cau_sach}\n"
        f"Mã đang chọn: {ma_dang_chon or []}\n"
        f"Lịch sử (tối đa 4 lượt): {history_eff}\n"
        "Chỉ trả về đúng 1 câu tiếng Việt độc lập hoàn chỉnh, không giải thích."
    )
    raw: str | None = None
    try:
        if callable(llm_fn):
            raw = llm_fn(SYSTEM_PROMPT_REWRITER, user_payload)
        else:
            import os
            from .sinh_pandas import goi_llm_api, goi_ollama_chat, kiem_tra_ollama_san_sang

            if backend == "qlora_local" and kiem_tra_ollama_san_sang(timeout=3.0):
                raw = goi_ollama_chat([
                    {"role": "system", "content": SYSTEM_PROMPT_REWRITER},
                    {"role": "user", "content": user_payload},
                ], timeout=20.0)
            elif backend == "llm_api" and (os.getenv("GEMINI_API_KEY") or os.getenv("OPENAI_API_KEY")):
                raw = goi_llm_api(SYSTEM_PROMPT_REWRITER, user_payload, temperature=0.0, timeout=20.0)
    except Exception:
        raw = None

    if isinstance(raw, str) and raw.strip():
        rewritten = " ".join(raw.strip().strip('"').strip("'").split())
        if rewritten and rewritten.upper() != "CAN_HOI_LAI":
            return _ket_qua_rewriter("san_sang", rewritten, True, None, [], t0)

    return _ket_qua_rewriter(
        "can_hoi_lai",
        cau_sach,
        False,
        "Bạn vui lòng nêu rõ mã, chỉ tiêu và năm cần xét để hệ thống hiểu chính xác câu hỏi tiếp theo.",
        ["ma", "chi_tieu", "nam"],
        t0,
    )
