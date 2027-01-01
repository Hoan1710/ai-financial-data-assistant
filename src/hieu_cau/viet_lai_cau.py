"""ConvFinQA Multi-turn Query Rewriter (giải tham chiếu & tỉnh lược trên lịch sử tối đa 4 lượt)."""

from __future__ import annotations

import re
import time
from typing import Any, Callable
import unicodedata

from .doc_cau_hoi import CONG_TY_TEN_GOI_KHAC, MA_MAC_DINH, _chuan_hoa, tim_ma_cong_ty_dai_nhat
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
    "chi phi lai vay",
    "lai vay",
    "gia von",
    "gvhb",
    "khau hao",
    "khtscd",
    "mua sam tscd",
    "capex",
    "tai san ngan han",
    "tsnh",
    "no ngan han",
    "nnh",
    "vay ngan han",
    "vay dai han",
    "no vay",
    "loi nhuan truoc thue",
    "lntt",
    "ebit",
    "ebitda",
    "icr",
    "fcf",
    "dong tien tu do",
    "thanh toan hien hanh",
    "thanh toan nhanh",
    "thanh toan tien mat",
    "tien mat",
    "vong quay ton kho",
    "so ngay ton kho",
    "dio",
    "dau tu tc",
    "dau tu tai chinh",
    "net income",
    "revenue",
    "total assets",
    "equity",
    "inventory",
    "gross margin",
    "net margin",
    "current ratio",
    "quick ratio",
    "cash ratio",
)

_TEN_CHI_TIEU_GON: dict[str, str] = {
    "doanh_thu_thuan": "doanh thu thuần",
    "gia_von_hang_ban": "giá vốn hàng bán",
    "loi_nhuan_gop": "lợi nhuận gộp",
    "chi_phi_lai_vay": "chi phí lãi vay",
    "loi_nhuan_truoc_thue": "lợi nhuận trước thuế",
    "loi_nhuan_sau_thue": "lợi nhuận sau thuế",
    "khau_hao_tscd": "khấu hao TSCĐ",
    "tien_thuan_hdkd": "tiền thuần từ hoạt động kinh doanh",
    "mua_sam_tscd": "mua sắm TSCĐ",
    "tai_san_ngan_han": "tài sản ngắn hạn",
    "tien_va_tuong_duong_tien": "tiền và tương đương tiền",
    "dau_tu_tc_ngan_han": "đầu tư tài chính ngắn hạn",
    "hang_ton_kho": "hàng tồn kho",
    "tong_tai_san": "tổng tài sản",
    "no_phai_tra": "nợ phải trả",
    "no_ngan_han": "nợ ngắn hạn",
    "vay_ngan_han": "vay ngắn hạn",
    "vay_dai_han": "vay dài hạn",
    "von_chu_so_huu": "vốn chủ sở hữu",
}

_MAU_SO_SANH_HAI_MA_VUA_HOI_RE = re.compile(
    r"\bso\s+sanh\s+(?:hai|2|cac)\s+(?:ma|cong\s+ty|doanh\s+nghiep)\s+(?:vua\s+(?:hoi|xem|tra\s+cuu|roi)|gan\s+day)\b"
)
_MAU_QUAY_LAI_LUOT_RE = re.compile(
    r"\b(?:quay\s+lai|xem\s+lai|tro\s+lai)\s+luot\s+(?:thu\s+)?([1-4]|mot|hai|ba|bon|tu)\b"
)
_SO_CHU_MAP = {"1": 1, "mot": 1, "2": 2, "hai": 2, "3": 3, "ba": 3, "4": 4, "bon": 4, "tu": 4}
_MAU_NOI_TIEP_CHI_TIEU_RE = re.compile(r"^(?:con|the\s+con|vay\s+con|va\s+con|con\s+ve)\b|\bthi\s+sao\b")


def _co_cum(text: str, phrases: tuple[str, ...]) -> bool:
    return any(re.search(r"\b" + re.escape(p) + r"\b", text) for p in phrases)


def _tim_ma_trong_cau(cau_hoi: str, ma_hop_le: list[str] | tuple[str, ...] = MA_MAC_DINH) -> list[str]:
    return tim_ma_cong_ty_dai_nhat(_chuan_hoa(cau_hoi), ma_hop_le)


def _co_chi_tieu(text: str) -> bool:
    return _co_cum(text, _MAU_CHI_TIEU_TU_KHOA)


def _tim_nam(text: str) -> list[int]:
    return list(dict.fromkeys(int(y) for y in re.findall(r"\b(?:19|20)\d{2}\b", text)))


def _ghep_ds_ma(cac_ma: list[str]) -> str:
    if not cac_ma:
        return ""
    if len(cac_ma) == 1:
        return cac_ma[0]
    if len(cac_ma) == 2:
        return f"{cac_ma[0]} và {cac_ma[1]}"
    return ", ".join(cac_ma[:-1]) + f" và {cac_ma[-1]}"


def _la_cau_doi_chi_tieu(text_norm: str, co_ma: bool, co_nam: bool, co_ct: bool) -> bool:
    """Bắt câu tỉnh lược chỉ nêu chỉ tiêu mới (vd. 'Còn biên lãi gộp thì sao?', 'Thế còn ROE?')."""
    if not co_ct or co_ma or co_nam:
        return False
    if _MAU_NOI_TIEP_CHI_TIEU_RE.search(text_norm):
        return True
    return len(text_norm.split()) <= 5 and bool(re.match(r"^(?:con|them|the)\b", text_norm))


def _rut_cum_chi_tieu_tu_cau_noi_tiep(cau_sach: str) -> str:
    s = cau_sach.strip().rstrip("?.! ")
    s = re.sub(r"^(?:thế\s+còn|vậy\s+còn|và\s+còn|còn\s+về|còn|thế|vậy)\s+", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\s+(?:thì\s+sao|như\s+thế\s+nào|thế\s+nào|ra\s+sao|bao\s+nhiêu|nhỉ|nhé|ạ)$", "", s, flags=re.IGNORECASE)
    return s.strip()


def xay_dung_dialogue_state(
    lich_su: list[dict[str, Any]] | None,
    ma_dang_chon: list[str] | None = None,
) -> dict[str, Any]:
    """Xây dựng Structured Dialogue State (DST) từ tối đa 4 lượt hội thoại gần nhất."""
    turns = [t for t in (lich_su or []) if isinstance(t, dict)][-4:]
    snapshots: list[dict[str, Any]] = []
    recent_tickers_history: list[str] = []

    for idx, t in enumerate(turns, 1):
        q_rw = str(t.get("cau_hoi_viet_lai") or t.get("cau_hoi") or "").strip()
        ma_xet = [str(m).strip().upper() for m in (t.get("ma_da_xet") or []) if str(m).strip()]
        ma_kq = [str(m).strip().upper() for m in (t.get("ma_ket_qua") or []) if str(m).strip()]
        nam_ds = [int(y) for y in (t.get("nam") or []) if str(y).isdigit()]
        if not nam_ds and q_rw:
            nam_ds = _tim_nam(_chuan_hoa(q_rw))
        ct_ds = [str(c).strip() for c in (t.get("chi_tieu") or []) if str(c).strip()]
        don_vi = str(t.get("don_vi_hien_thi") or "").strip() or None
        snapshots.append({
            "turn_index": idx,
            "cau_hoi_viet_lai": q_rw,
            "ma_da_xet": ma_xet,
            "ma_ket_qua": ma_kq,
            "nam": nam_ds,
            "chi_tieu": ct_ds,
            "don_vi_hien_thi": don_vi,
        })
        for m in (ma_xet or ma_kq):
            if m not in recent_tickers_history:
                recent_tickers_history.append(m)

    active_tickers: list[str] = []
    last_result_tickers: list[str] = []
    active_years: list[int] = []
    active_metrics: list[str] = []
    active_unit: str | None = None

    if snapshots:
        last_result_tickers = list(snapshots[-1]["ma_ket_qua"])
        for snap in reversed(snapshots):
            if not active_tickers and (snap["ma_da_xet"] or snap["ma_ket_qua"]):
                active_tickers = list(snap["ma_da_xet"] or snap["ma_ket_qua"])
            if not active_years and snap["nam"]:
                active_years = list(snap["nam"])
            if not active_metrics and snap["chi_tieu"]:
                active_metrics = list(snap["chi_tieu"])
            if active_unit is None and snap["don_vi_hien_thi"]:
                active_unit = snap["don_vi_hien_thi"]

    if not active_tickers and ma_dang_chon:
        active_tickers = [str(m).strip().upper() for m in ma_dang_chon if str(m).strip()]

    return {
        "active_tickers": active_tickers,
        "last_result_tickers": last_result_tickers,
        "recent_tickers_history": recent_tickers_history,
        "active_years": active_years,
        "active_metrics": active_metrics,
        "active_unit": active_unit,
        "turn_snapshots": snapshots,
    }


def co_tham_chieu_hoi_thoai(
    cau_hoi: str,
    ma_hop_le: list[str] | tuple[str, ...] = MA_MAC_DINH,
) -> dict[str, bool]:
    """Phát hiện các dấu hiệu đại từ tham chiếu và tỉnh lược hội thoại."""
    text = _chuan_hoa(cau_sach := cau_hoi)
    co_ct = _co_chi_tieu(text)
    co_ma = bool(_tim_ma_trong_cau(cau_sach, ma_hop_le))
    co_nam = bool(_tim_nam(text))

    co_dai_tu_dung_dau = _co_cum(text, _MAU_DAI_TU_DUNG_DAU)
    co_dai_tu_so_nhieu = _co_cum(text, _MAU_DAI_TU_KET_QUA_SO_NHIEU)
    co_dai_tu_so_it = _co_cum(text, _MAU_DAI_TU_KET_QUA_SO_IT)
    co_dai_tu_ket_qua = co_dai_tu_dung_dau or co_dai_tu_so_nhieu or co_dai_tu_so_it

    co_so_sanh_lich_su = bool(_MAU_SO_SANH_HAI_MA_VUA_HOI_RE.search(text))
    co_quay_lai_luot = bool(_MAU_QUAY_LAI_LUOT_RE.search(text))
    co_doi_chi_tieu = _la_cau_doi_chi_tieu(text, co_ma, co_nam, co_ct) and not co_dai_tu_ket_qua

    co_them_ma = _co_cum(text, _MAU_THEM_MA) and not co_ct
    co_doi_ma = (not co_ct) and co_ma and (not co_them_ma) and _co_cum(text, ("con", "the con", "vay con"))
    co_con_nam = bool(re.search(r"\bcon\s+(?:nam\s+)?(?:19|20)\d{2}\b", text))
    co_doi_nam = (not co_ct) and (_co_cum(text, _MAU_DOI_NAM) or co_con_nam)
    co_tinh_luoc = (not co_ct and not co_ma and co_nam) and bool(
        re.search(r"^(?:con|the con|vay con|nam)\b", text)
    )

    can_ngu_canh = (
        co_dai_tu_ket_qua
        or co_so_sanh_lich_su
        or co_quay_lai_luot
        or co_doi_chi_tieu
        or co_them_ma
        or co_doi_ma
        or co_doi_nam
        or co_tinh_luoc
    )
    return {
        "co_dai_tu_dung_dau": co_dai_tu_dung_dau,
        "co_dai_tu_so_nhieu": co_dai_tu_so_nhieu,
        "co_dai_tu_so_it": co_dai_tu_so_it,
        "co_dai_tu_ket_qua": co_dai_tu_ket_qua,
        "co_so_sanh_lich_su": co_so_sanh_lich_su,
        "co_quay_lai_luot": co_quay_lai_luot,
        "co_doi_chi_tieu": co_doi_chi_tieu,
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
    dialogue_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    out = {
        "trang_thai": trang_thai,
        "cau_hoi_viet_lai": cau_hoi_viet_lai,
        "da_viet_lai": da_viet_lai,
        "thong_diep": thong_diep,
        "truong_can_lam_ro": truong_can_lam_ro,
        "thoi_gian_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }
    if dialogue_state is not None:
        out["dialogue_state"] = dialogue_state
    return out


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

    history_eff = [] if bat_dau_lai else [
        turn for turn in (lich_su or []) if isinstance(turn, dict)
    ][-4:]
    dst = xay_dung_dialogue_state(history_eff, ma_dang_chon=ma_dang_chon)

    flags = co_tham_chieu_hoi_thoai(cau_sach, ma_hop_le=ma_hop_le)
    text_norm = _chuan_hoa(cau_sach)
    mentioned = _tim_ma_trong_cau(cau_sach, ma_hop_le=ma_hop_le)
    years = _tim_nam(text_norm)

    # 1. Fast-path (< 1ms): câu độc lập, không có dấu hiệu tham chiếu/tỉnh lược.
    if not flags["can_ngu_canh"]:
        return _ket_qua_rewriter("san_sang", cau_sach, False, None, [], t0, dst)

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
        elif _co_chi_tieu(text_norm) and flags["co_doi_chi_tieu"]:
            msg = "Chưa có ngữ cảnh lượt trước để kế thừa mã và năm. Bạn muốn xem chỉ tiêu này cho mã nào và năm nào?"
        else:
            msg = "Chưa có ngữ cảnh lượt trước để giải tham chiếu. Bạn vui lòng nêu rõ mã, chỉ tiêu và năm cần xem."
        return _ket_qua_rewriter("can_hoi_lai", cau_sach, False, msg, missing, t0, dst)

    last_turn = history_eff[-1]
    last_question = str(last_turn.get("cau_hoi_viet_lai") or last_turn.get("cau_hoi") or "").strip()
    ma_da_xet = [str(m).strip().upper() for m in (last_turn.get("ma_da_xet") or []) if str(m).strip()]
    ma_ket_qua = [str(m).strip().upper() for m in (last_turn.get("ma_ket_qua") or []) if str(m).strip()]
    last_years = [int(y) for y in (last_turn.get("nam") or []) if str(y).isdigit()]
    if not last_years and last_question:
        last_years = _tim_nam(_chuan_hoa(last_question))

    # 3.0. Lookback DST đa lượt: "Quay lại lượt 1" / "Xem lại lượt 2"
    if flags["co_quay_lai_luot"]:
        m_luot = _MAU_QUAY_LAI_LUOT_RE.search(text_norm)
        turn_idx = _SO_CHU_MAP.get(m_luot.group(1)) if m_luot else None
        snaps = dst["turn_snapshots"]
        if turn_idx is not None and 1 <= turn_idx <= len(snaps):
            target_q = snaps[turn_idx - 1]["cau_hoi_viet_lai"]
            if target_q:
                if len(years) == 1:
                    if re.search(r"\b(?:19|20)\d{2}\b", target_q):
                        target_q = re.sub(r"\b(?:19|20)\d{2}\b", str(years[0]), target_q, count=1)
                    else:
                        target_q = f"{target_q.rstrip('?.! ')} năm {years[0]}?"
                return _ket_qua_rewriter("san_sang", target_q, True, None, [], t0, dst)
        return _ket_qua_rewriter(
            "can_hoi_lai",
            cau_sach,
            False,
            f"Hiện chỉ lưu {len(snaps)} lượt ngữ cảnh gần nhất. Bạn muốn xem lại lượt nào?",
            ["luot"],
            t0,
            dst,
        )

    # 3.0b. Lookback DST đa lượt: "So sánh hai mã vừa hỏi" / "So sánh các mã vừa xem"
    if flags["co_so_sanh_lich_su"]:
        recent = dst["recent_tickers_history"]
        if len(recent) < 2:
            return _ket_qua_rewriter(
                "can_hoi_lai",
                cau_sach,
                False,
                "Trong lịch sử hội thoại gần nhất chưa đủ 2 mã khác nhau để so sánh. Bạn muốn so sánh mã nào với mã nào?",
                ["ma"],
                t0,
                dst,
            )
        pick_codes = recent if ("cac" in text_norm and len(recent) <= 4) else recent[-2:]
        nam_dung = years[0] if years else (dst["active_years"][0] if dst["active_years"] else None)
        ct_dung = (
            _rut_cum_chi_tieu_tu_cau_noi_tiep(cau_sach)
            if _co_chi_tieu(text_norm)
            else None
        )
        if not ct_dung or not _co_chi_tieu(_chuan_hoa(ct_dung)):
            ct_slugs = dst["active_metrics"]
            ct_dung = " và ".join(_TEN_CHI_TIEU_GON.get(c, c) for c in ct_slugs[:2]) if ct_slugs else ""
        if not ct_dung:
            return _ket_qua_rewriter(
                "can_hoi_lai",
                cau_sach,
                False,
                f"Bạn muốn so sánh {_ghep_ds_ma(pick_codes)} theo chỉ tiêu nào và năm nào?",
                ["chi_tieu"],
                t0,
                dst,
            )
        cau_moi = f"So sánh {ct_dung} của {_ghep_ds_ma(pick_codes)}"
        if nam_dung is not None:
            cau_moi += f" năm {nam_dung}"
        cau_moi += "?"
        return _ket_qua_rewriter("san_sang", cau_moi, True, None, [], t0, dst)

    # 3.0c. Tỉnh lược chỉ nêu chỉ tiêu mới ("Còn biên lãi gộp thì sao?", "Thế còn ROE?")
    if flags["co_doi_chi_tieu"]:
        ma_ke_thua = dst["active_tickers"]
        nam_ke_thua = dst["active_years"]
        cum_ct = _rut_cum_chi_tieu_tu_cau_noi_tiep(cau_sach)
        if ma_ke_thua and nam_ke_thua and cum_ct:
            if len(nam_ke_thua) == 1:
                cau_moi = f"{cum_ct[0].upper() + cum_ct[1:]} của {_ghep_ds_ma(ma_ke_thua)} năm {nam_ke_thua[0]} là bao nhiêu?"
            else:
                nam_str = ", ".join(str(y) for y in nam_ke_thua)
                cau_moi = f"{cum_ct[0].upper() + cum_ct[1:]} của {_ghep_ds_ma(ma_ke_thua)} các năm {nam_str} là bao nhiêu?"
            return _ket_qua_rewriter("san_sang", cau_moi, True, None, [], t0, dst)
        return _ket_qua_rewriter(
            "can_hoi_lai",
            cau_sach,
            False,
            f"Bạn muốn xem '{cum_ct}' cho mã doanh nghiệp nào và năm nào?",
            ["ma", "nam"],
            t0,
            dst,
        )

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
                ], timeout=20.0, response_format=None, think=False)
            elif backend == "llm_api" and (os.getenv("GEMINI_API_KEY") or os.getenv("OPENAI_API_KEY")):
                raw = goi_llm_api(SYSTEM_PROMPT_REWRITER, user_payload, temperature=0.0, timeout=20.0)
    except Exception:
        raw = None

    if isinstance(raw, str) and raw.strip():
        from .sinh_pandas import _xoa_khoi_think

        cleaned_raw = _xoa_khoi_think(raw)
        rewritten = " ".join(cleaned_raw.strip().strip('"').strip("'").split())
        if rewritten and rewritten.upper() != "CAN_HOI_LAI":
            return _ket_qua_rewriter("san_sang", rewritten, True, None, [], t0, dst)

    return _ket_qua_rewriter(
        "can_hoi_lai",
        cau_sach,
        False,
        "Bạn vui lòng nêu rõ mã, chỉ tiêu và năm cần xét để hệ thống hiểu chính xác câu hỏi tiếp theo.",
        ["ma", "chi_tieu", "nam"],
        t0,
        dst,
    )
