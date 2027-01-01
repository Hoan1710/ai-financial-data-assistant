"""Phân tách câu hỏi phức tạp, lồng nhiều ý & chuẩn hóa alias doanh nghiệp (Upgrade A).

Hỗ trợ mô hình Decompose-and-Execute tất định (< 2ms, 0% ảo giác):
1. `gop_cung_y` (Q1): gộp cùng chỉ tiêu & năm (vd. "VCSH của FPT Retail năm 2025, còn pnj thì sao?" -> FRT & PNJ).
2. `cap_cheo_nam` (Q4): cặp chéo mã/năm (vd. "HTK của MWG 2025, còn DGW 2024 thì sao?") -> 2 truy vấn độc lập.
3. `da_y` (Q2): câu đa ý độc lập nối bằng `;`, `, đồng thời`, `, ngoài ra`, `và cho biết/lọc/kiểm tra/xếp hạng/so sánh`.
4. `chuoi_phu_thuoc` (Q3): chuỗi 2 bước phụ thuộc (Bước 1 xếp hạng/lọc -> tiêm mã dẫn đầu vào Bước 2).
5. Tách yêu cầu trực quan hóa biểu đồ (`tach_yeu_cau_bieu_do`) phục vụ Upgrade E.
"""

from __future__ import annotations

import re
from typing import Any
import unicodedata

from .doc_cau_hoi import (
    CONG_TY_TEN_GOI_KHAC,
    MA_MAC_DINH,
    _chuan_hoa,
    _don_vi,
    tim_ma_cong_ty_dai_nhat,
)
from .viet_lai_cau import _co_chi_tieu, _ghep_ds_ma, _tim_nam


_CHART_INTENT_RE = re.compile(
    r"\b(?:ve\s+bieu\s+do|tao\s+bieu\s+do|hien\s+thi\s+bieu\s+do|cho\s+(?:xem|minh|toi)\s+bieu\s+do|"
    r"bieu\s+do|do\s+thi|truc\s+quan\s+hoa|chart|plot)\b"
)
_CHART_PREFIX_STRIP_RE = re.compile(
    r"^\s*(?:hãy\s+|vui\s+lòng\s+|giúp\s+(?:tôi|mình)\s+)?(?:vẽ|tạo|hiển\s+thị|xuất|cho\s+(?:xem|tôi|mình))?\s*"
    r"(?:biểu\s+đồ|đồ\s+thị|chart|plot)\s*(?:so\s+sánh|về|của|cho|thể\s+hiện)?\s*",
    flags=re.IGNORECASE,
)

_COMPOUND_CON_SPLIT_RE = re.compile(
    r"[,;]\s*(?:thế\s+còn|vậy\s+còn|còn)\s+(.+)$",
    flags=re.IGNORECASE,
)
_DEPENDENT_SPLIT_RE = re.compile(
    r"(?:[,;]\s*(?:rồi\s+sau\s+đó|sau\s+đó|rồi|và\s+rồi|và\s+tiếp\s+theo|tiếp\s+theo)|;\s*và|,\s*và)\s+(.+)$",
    flags=re.IGNORECASE,
)
_MULTI_INTENT_SPLIT_RE = re.compile(
    r"(?:;\s+|[,;]\s*(?:đồng\s+thời|ngoài\s+ra|bên\s+cạnh\s+đó)\s+|"
    r",?\s+và\s+(?=(?:cho\s+biết|cho\s+xem|kiểm\s+tra|lọc|tìm\s+mã|xếp\s+hạng|so\s+sánh|tính)\b))",
    flags=re.IGNORECASE,
)

_RANK_OR_FILTER_CUES = (
    "cao nhat", "thap nhat", "lon nhat", "nho nhat",
    "dung dau", "dan dau", "ma nao", "cong ty nao",
    "doanh nghiep nao", "top 1", "top1",
)
_RESULT_BACKREF_CUES = (
    "ma do", "cong ty do", "doanh nghiep do",
    "ma dan dau", "ma dung dau", "cong ty dan dau",
    "cong ty dung dau", "doanh nghiep dan dau",
    "ben do", "cua no", "no co",
)

_UNIT_LABELS = {
    "dong": "đồng",
    "trieu_dong": "triệu đồng",
    "ty_dong": "tỷ đồng",
}


def _build_norm_index_map(cau_goc: str) -> tuple[str, list[tuple[int, int]]]:
    """Chuẩn hóa bỏ dấu + gộp khoảng trắng nhưng vẫn giữ bản đồ vị trí ký tự gốc."""
    norm_chars: list[str] = []
    orig_spans: list[tuple[int, int]] = []
    for idx, ch in enumerate(cau_goc):
        low = ch.lower().replace("đ", "d")
        decomposed = unicodedata.normalize("NFD", low)
        stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
        for s_ch in stripped:
            norm_chars.append(s_ch)
            orig_spans.append((idx, idx + 1))

    compact_chars: list[str] = []
    compact_spans: list[tuple[int, int]] = []
    prev_space = True
    for ch, sp in zip(norm_chars, orig_spans):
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
    return "".join(compact_chars), compact_spans


def _expand_orig_end(cau_goc: str, end_pos: int) -> int:
    while end_pos < len(cau_goc) and unicodedata.combining(cau_goc[end_pos]):
        end_pos += 1
    return end_pos


def tach_yeu_cau_bieu_do(cau_hoi: str) -> tuple[str, bool]:
    """Phát hiện ý định vẽ biểu đồ và bỏ cụm mở đầu yêu cầu vẽ mà vẫn giữ nguyên nội dung phân tích."""
    cau_sach = " ".join(str(cau_hoi or "").split())
    if not cau_sach:
        return "", False
    norm = _chuan_hoa(cau_sach)
    co_bieu_do = bool(_CHART_INTENT_RE.search(norm))
    if not co_bieu_do:
        return cau_sach, False

    m = _CHART_PREFIX_STRIP_RE.match(cau_sach)
    if m and m.end() > 0:
        phan_con_lai = cau_sach[m.end():].strip(" :,-")
        if phan_con_lai and _co_chi_tieu(_chuan_hoa(phan_con_lai)):
            if re.match(r"^(?:doanh thu|loi nhuan|von chu|tong tai san|no phai tra|hang ton kho|roe|roa|bien)\b", _chuan_hoa(phan_con_lai)):
                phan_con_lai = "So sánh " + phan_con_lai
            else:
                phan_con_lai = phan_con_lai[0].upper() + phan_con_lai[1:]
            return phan_con_lai, True
    # Bỏ cụm đuôi ", vẽ biểu đồ" / "kèm biểu đồ"
    trimmed = re.sub(
        r"(?:,?\s*(?:và\s+|kèm\s+|rồi\s+)?(?:vẽ|tạo|hiển\s+thị|xuất)?\s*(?:biểu\s+đồ|đồ\s+thị|chart|plot)[^?.!]*)",
        "",
        cau_sach,
        flags=re.IGNORECASE,
    ).strip(" ,;:")
    if trimmed and _co_chi_tieu(_chuan_hoa(trimmed)):
        return trimmed, True
    return cau_sach, True


def chuan_hoa_ten_cong_ty(
    cau_hoi: str,
    ma_hop_le: list[str] | tuple[str, ...] = MA_MAC_DINH,
) -> str:
    """Thay alias/mã viết thường sang mã chuẩn viết hoa theo longest-phrase-first."""
    if not cau_hoi:
        return cau_hoi
    valid = {str(m).strip().upper() for m in ma_hop_le if str(m).strip()}
    phrases: list[tuple[str, str]] = []
    for code in sorted(valid):
        phrases.append((code.lower(), code))
        for alias in CONG_TY_TEN_GOI_KHAC.get(code, ()):
            if alias:
                phrases.append((alias, code))
    phrases.sort(key=lambda item: (-len(item[0]), item[1]))

    compact, spans = _build_norm_index_map(cau_hoi)
    working = compact
    replacements: list[tuple[int, int, str]] = []

    for phrase, code in phrases:
        pat = re.compile(r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])")
        for match in list(pat.finditer(working)):
            s_orig = spans[match.start()][0]
            e_orig = _expand_orig_end(cau_hoi, spans[match.end() - 1][1])
            replacements.append((s_orig, e_orig, code))
            span_len = match.end() - match.start()
            working = working[:match.start()] + (" " * span_len) + working[match.end():]

    if not replacements:
        return cau_hoi
    out = cau_hoi
    for s_orig, e_orig, code in sorted(replacements, key=lambda x: x[0], reverse=True):
        out = out[:s_orig] + code + out[e_orig:]
    return out


def _thay_danh_sach_ma_trong_menh_de(clause: str, ma_cu: list[str], ma_moi: list[str]) -> str:
    if not ma_cu:
        return f"{clause.rstrip('?.! ')} của {_ghep_ds_ma(ma_moi)}?"
    alt = "|".join(re.escape(m) for m in sorted(ma_cu, key=len, reverse=True))
    pat = re.compile(
        rf"\b(?:{alt})\b(?:\s*(?:,|và|va|&)\s*\b(?:{alt})\b)*",
        flags=re.IGNORECASE,
    )
    moi_str = _ghep_ds_ma(ma_moi)
    if pat.search(clause):
        return pat.sub(moi_str, clause, count=1)
    return f"{clause.rstrip('?.! ')} của {moi_str}?"


def _don_duoi_con_thi_sao(clause: str) -> str:
    s = clause.strip().rstrip("?.! ")
    s = re.sub(r"\s+(?:thì\s+sao|như\s+thế\s+nào|thế\s+nào|ra\s+sao|nhỉ|nhé|ạ)$", "", s, flags=re.IGNORECASE)
    return s.strip()


def _gan_don_vi_neu_thieu(clause: str, unit_code: str | None) -> str:
    if not unit_code or _don_vi(_chuan_hoa(clause)):
        return clause
    nhan = _UNIT_LABELS.get(unit_code)
    if not nhan:
        return clause
    return f"{clause.rstrip('?.! ')} (theo {nhan})?"


def _phan_tich_menh_de_con(clause1: str, clause2: str, ma_hop_le: tuple[str, ...]) -> dict[str, Any] | None:
    c1_norm_ma = chuan_hoa_ten_cong_ty(clause1, ma_hop_le).strip().rstrip("?.!,; ")
    c2_raw = _don_duoi_con_thi_sao(clause2)
    c2_norm_ma = chuan_hoa_ten_cong_ty(c2_raw, ma_hop_le).strip().rstrip("?.!,; ")

    n1, n2 = _chuan_hoa(c1_norm_ma), _chuan_hoa(c2_norm_ma)
    m1 = tim_ma_cong_ty_dai_nhat(n1, ma_hop_le)
    m2 = tim_ma_cong_ty_dai_nhat(n2, ma_hop_le)
    y1 = _tim_nam(n1)
    y2 = _tim_nam(n2)
    ct1 = _co_chi_tieu(n1)
    ct2 = _co_chi_tieu(n2)
    u1 = _don_vi(n1)

    if not ct1:
        return None

    # Q1: Cùng chỉ tiêu, cùng năm (hoặc vế 2 không nêu năm), vế 2 thêm mã mới
    if m1 and m2 and not ct2 and (not y2 or y2 == y1):
        tat_ca_ma = list(dict.fromkeys(m1 + m2))
        merged = _thay_danh_sach_ma_trong_menh_de(c1_norm_ma, m1, tat_ca_ma).rstrip("?.! ") + "?"
        return {
            "loai": "gop_cung_y",
            "cau_chuan_hoa": merged,
            "cac_nhiem_vu": [],
        }

    # Q4: Cùng chỉ tiêu, khác cặp (mã, năm)
    if m1 and m2 and not ct2 and y1 and y2 and y2 != y1:
        t1_q = f"{c1_norm_ma}?"
        t2_q = _thay_danh_sach_ma_trong_menh_de(c1_norm_ma, m1, m2)
        t2_q = re.sub(r"\b(?:19|20)\d{2}\b", str(y2[0]), t2_q, count=1).rstrip("?.! ") + "?"
        t2_q = _gan_don_vi_neu_thieu(t2_q, u1)
        return {
            "loai": "cap_cheo_nam",
            "cau_chuan_hoa": f"{t1_q} {t2_q}",
            "cac_nhiem_vu": [
                {"id": 1, "cau_hoi": t1_q, "phu_thuoc": None, "tieu_de": f"Cặp 1 ({_ghep_ds_ma(m1)} · {y1[0]})"},
                {"id": 2, "cau_hoi": t2_q, "phu_thuoc": None, "tieu_de": f"Cặp 2 ({_ghep_ds_ma(m2)} · {y2[0]})"},
            ],
        }

    # Cùng mã, vế 2 chỉ đổi năm ("Doanh thu MWG 2025, còn năm 2024 thì sao?")
    if m1 and not m2 and not ct2 and len(y1) == 1 and len(y2) == 1 and y2[0] != y1[0]:
        t1_q = f"{c1_norm_ma}?"
        t2_q = re.sub(r"\b(?:19|20)\d{2}\b", str(y2[0]), c1_norm_ma, count=1).rstrip("?.! ") + "?"
        t2_q = _gan_don_vi_neu_thieu(t2_q, u1)
        return {
            "loai": "cap_cheo_nam",
            "cau_chuan_hoa": f"{t1_q} {t2_q}",
            "cac_nhiem_vu": [
                {"id": 1, "cau_hoi": t1_q, "phu_thuoc": None, "tieu_de": f"Năm {y1[0]}"},
                {"id": 2, "cau_hoi": t2_q, "phu_thuoc": None, "tieu_de": f"Năm {y2[0]}"},
            ],
        }

    # Cùng mã & năm, vế 2 hỏi thêm chỉ tiêu khác ("ROE MWG 2025, còn biên lãi gộp thì sao?")
    if m1 and not m2 and ct2 and not y2 and y1:
        t1_q = f"{c1_norm_ma}?"
        nam_str = ", ".join(str(y) for y in y1)
        t2_q = f"{c2_norm_ma[0].upper() + c2_norm_ma[1:]} của {_ghep_ds_ma(m1)} năm {nam_str} là bao nhiêu?"
        return {
            "loai": "da_y",
            "cau_chuan_hoa": f"{t1_q} {t2_q}",
            "cac_nhiem_vu": [
                {"id": 1, "cau_hoi": t1_q, "phu_thuoc": None, "tieu_de": "Ý 1"},
                {"id": 2, "cau_hoi": t2_q, "phu_thuoc": None, "tieu_de": "Ý 2"},
            ],
        }

    return None


def _co_cum(text: str, phrases: tuple[str, ...]) -> bool:
    return any(re.search(r"(?<![a-z0-9])" + re.escape(p) + r"(?![a-z0-9])", text) for p in phrases)


def phan_tich_cau_phuc_tap(
    cau_hoi: str,
    *,
    ma_hop_le: list[str] | tuple[str, ...] = MA_MAC_DINH,
    ma_dang_chon: list[str] | None = None,
) -> dict[str, Any]:
    """Phân tích câu hỏi đơn lượt phức tạp thành kế hoạch thực thi chuẩn hóa / Decompose-and-Execute."""
    cau_goc_sach, yeu_cau_bieu_do = tach_yeu_cau_bieu_do(cau_hoi)
    valid_tuple = tuple(str(m).strip().upper() for m in ma_hop_le if str(m).strip())

    mac_dinh = {
        "loai": "don",
        "cau_chuan_hoa": cau_goc_sach,
        "cac_nhiem_vu": [],
        "yeu_cau_bieu_do": yeu_cau_bieu_do,
    }
    if not cau_goc_sach:
        return mac_dinh

    # 1. Dạng ghép ", còn ... thì sao?" / "; còn ...?" (Q1, Q4, đổi năm, đổi chỉ tiêu cùng 1 lượt)
    m_con = _COMPOUND_CON_SPLIT_RE.search(cau_goc_sach)
    if m_con:
        v1 = cau_goc_sach[:m_con.start()].strip(" ,;")
        v2 = m_con.group(1).strip(" ,;")
        if v1 and v2:
            parsed = _phan_tich_menh_de_con(v1, v2, valid_tuple)
            if parsed is not None:
                parsed["yeu_cau_bieu_do"] = yeu_cau_bieu_do
                return parsed

    # 2. Dạng chuỗi 2 bước phụ thuộc (Q3): Bước 1 xếp hạng/lọc -> Bước 2 dùng "mã đó" / "công ty đó"
    m_dep = _DEPENDENT_SPLIT_RE.search(cau_goc_sach)
    if m_dep:
        v1 = cau_goc_sach[:m_dep.start()].strip(" ,;?.")
        v2 = m_dep.group(1).strip(" ,;?.")
        if v1 and v2:
            v1_norm_ma = chuan_hoa_ten_cong_ty(v1, valid_tuple)
            v2_norm_ma = chuan_hoa_ten_cong_ty(v2, valid_tuple)
            n1, n2 = _chuan_hoa(v1_norm_ma), _chuan_hoa(v2_norm_ma)
            if _co_cum(n1, _RANK_OR_FILTER_CUES) and _co_cum(n2, _RESULT_BACKREF_CUES) and _co_chi_tieu(n1) and _co_chi_tieu(n2):
                y1 = _tim_nam(n1)
                y2 = _tim_nam(n2)
                t1_q = f"{v1_norm_ma}?"
                t2_q = f"{v2_norm_ma[0].upper() + v2_norm_ma[1:]}?"
                if not y2 and len(y1) == 1:
                    t2_q = f"{t2_q.rstrip('?')} năm {y1[0]}?"
                return {
                    "loai": "chuoi_phu_thuoc",
                    "cau_chuan_hoa": f"{t1_q} -> {t2_q}",
                    "cac_nhiem_vu": [
                        {"id": 1, "cau_hoi": t1_q, "phu_thuoc": None, "tieu_de": "Bước 1 — Xác định doanh nghiệp mục tiêu"},
                        {"id": 2, "cau_hoi": t2_q, "phu_thuoc": 1, "tieu_de": "Bước 2 — Phân tích tiếp trên kết quả Bước 1"},
                    ],
                    "yeu_cau_bieu_do": yeu_cau_bieu_do,
                }

    # 3. Dạng câu đa ý độc lập (Q2)
    parts = [p.strip(" ,;?.") for p in _MULTI_INTENT_SPLIT_RE.split(cau_goc_sach) if p.strip(" ,;?.")]
    if len(parts) == 2:
        p1, p2 = parts
        p1_ma = chuan_hoa_ten_cong_ty(p1, valid_tuple)
        p2_ma = chuan_hoa_ten_cong_ty(p2, valid_tuple)
        n1, n2 = _chuan_hoa(p1_ma), _chuan_hoa(p2_ma)
        if _co_chi_tieu(n1) and _co_chi_tieu(n2):
            m1 = tim_ma_cong_ty_dai_nhat(n1, valid_tuple)
            m2 = tim_ma_cong_ty_dai_nhat(n2, valid_tuple)
            y1 = _tim_nam(n1)
            y2 = _tim_nam(n2)
            # Đảm bảo mỗi ý thực sự đủ rõ ràng để chạy độc lập (không tách nhầm điều kiện ghép)
            if not _co_cum(n2, _RESULT_BACKREF_CUES):
                t1_q = f"{p1_ma}?"
                t2_q = f"{p2_ma[0].upper() + p2_ma[1:]}?"
                if not y2 and len(y1) == 1:
                    t2_q = f"{t2_q.rstrip('?')} năm {y1[0]}?"
                if not m2 and m1 and not _co_cum(n2, ("ma nao", "cong ty nao", "doanh nghiep nao", "tat ca", "cac ma")):
                    t2_q = f"{t2_q.rstrip('?')} của {_ghep_ds_ma(m1)}?"
                return {
                    "loai": "da_y",
                    "cau_chuan_hoa": f"{t1_q} | {t2_q}",
                    "cac_nhiem_vu": [
                        {"id": 1, "cau_hoi": t1_q, "phu_thuoc": None, "tieu_de": "Ý 1"},
                        {"id": 2, "cau_hoi": t2_q, "phu_thuoc": None, "tieu_de": "Ý 2"},
                    ],
                    "yeu_cau_bieu_do": yeu_cau_bieu_do,
                }

    return mac_dinh
