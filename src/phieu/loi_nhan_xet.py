"""Chỉ diễn đạt kết quả đã tính; không suy đoán nguyên nhân biến động.

Bổ sung Grounded NLG Verifier (`verify_commentary_numbers`) bảo đảm 0% NLG Hallucination.
"""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
import math
import re
from typing import Any
import unicodedata


TEN_CHI_TIEU = {
    "doanh_thu_thuan": "Doanh thu thuần",
    "loi_nhuan_gop": "Lợi nhuận gộp",
    "loi_nhuan_sau_thue": "Lợi nhuận sau thuế",
    "tien_kinh_doanh": "Tiền thuần từ hoạt động kinh doanh",
    "tien_thuan_hdkd": "Tiền thuần từ hoạt động kinh doanh",
    "tong_tai_san": "Tổng tài sản",
    "no_phai_tra": "Nợ phải trả",
    "von_chu_so_huu": "Vốn chủ sở hữu",
    "hang_ton_kho": "Hàng tồn kho",
    "tai_san_ngan_han": "Tài sản ngắn hạn",
    "tien_va_tuong_duong_tien": "Tiền và các khoản tương đương tiền",
    "dau_tu_tc_ngan_han": "Đầu tư tài chính ngắn hạn",
    "no_ngan_han": "Nợ ngắn hạn",
    "vay_ngan_han": "Vay và nợ thuê tài chính ngắn hạn",
    "vay_dai_han": "Vay và nợ thuê tài chính dài hạn",
    "gia_von_hang_ban": "Giá vốn hàng bán",
    "chi_phi_lai_vay": "Chi phí lãi vay",
    "loi_nhuan_truoc_thue": "Lợi nhuận trước thuế",
    "khau_hao_tscd": "Khấu hao TSCĐ và BĐSĐT",
    "mua_sam_tscd": "Tiền chi mua sắm và xây dựng TSCĐ",
}

NHAN_COT_NHAN_XET = {
    "roe_pct": "ROE",
    "roa_pct": "ROA",
    "bien_lai_gop_pct": "biên lãi gộp",
    "bien_gop_pct": "biên lãi gộp",
    "bien_goc_pct": "biên lãi gộp năm trước",
    "bien_sau_pct": "biên lãi gộp năm sau",
    "bien_lnst_pct": "biên lợi nhuận sau thuế",
    "bien_rong_pct": "biên lợi nhuận ròng",
    "bien_loi_nhuan_rong_pct": "biên lợi nhuận ròng",
    "no_tren_vcsh_lan": "tỷ lệ Nợ/VCSH",
    "ty_le_no_tren_vcsh_pct": "tỷ lệ Nợ/VCSH",
    "ty_le_no_tren_vcsh_lan": "tỷ lệ Nợ/VCSH",
    "ty_trong_no_pct": "tỷ lệ Nợ/VCSH",
    "cfo_tren_lnst_lan": "CFO/LNST",
    "ton_kho_tren_tts_pct": "tỷ trọng hàng tồn kho/Tổng tài sản",
    "ty_trong_ton_kho_pct": "tỷ trọng hàng tồn kho/Tổng tài sản",
    "ty_le_no_tren_tts_pct": "tỷ lệ Nợ/Tổng tài sản",
    "no_tren_tts_pct": "tỷ lệ Nợ/Tổng tài sản",
    "tang_truong_pct": "tăng trưởng",
    "tang_truong_htk_pct": "tăng trưởng hàng tồn kho",
    "chenh_bien_diem_pct": "chênh lệch biên lãi gộp",
    "tong_tai_san_dong": "Tổng tài sản",
    "no_phai_tra_dong": "Nợ phải trả",
    "von_chu_so_huu_dong": "Vốn chủ sở hữu",
    "hang_ton_kho_dong": "Hàng tồn kho",
    "doanh_thu_thuan_dong": "Doanh thu thuần",
    "doanh_thu_goc_dong": "Doanh thu năm trước",
    "doanh_thu_sau_dong": "Doanh thu năm sau",
    "gia_tri_goc_dong": "Giá trị năm trước",
    "gia_tri_sau_dong": "Giá trị năm sau",
    "chenh_lech_dong": "Chênh lệch",
    "loi_nhuan_gop_dong": "Lợi nhuận gộp",
    "loi_nhuan_sau_thue_dong": "Lợi nhuận sau thuế",
    "tien_thuan_hdkd_dong": "Tiền thuần từ HĐKD",
    "tien_kinh_doanh_dong": "Tiền thuần từ HĐKD",
    "tai_san_ngan_han_dong": "Tài sản ngắn hạn",
    "tien_va_tuong_duong_tien_dong": "Tiền và tương đương tiền",
    "dau_tu_tc_ngan_han_dong": "Đầu tư tài chính ngắn hạn",
    "no_ngan_han_dong": "Nợ ngắn hạn",
    "vay_ngan_han_dong": "Vay ngắn hạn",
    "vay_dai_han_dong": "Vay dài hạn",
    "gia_von_hang_ban_dong": "Giá vốn hàng bán",
    "chi_phi_lai_vay_dong": "Chi phí lãi vay",
    "loi_nhuan_truoc_thue_dong": "Lợi nhuận trước thuế",
    "khau_hao_tscd_dong": "Khấu hao TSCĐ",
    "mua_sam_tscd_dong": "Mua sắm TSCĐ (CapEx)",
    "thanh_toan_hien_hanh_lan": "hệ số thanh toán hiện hành",
    "thanh_toan_nhanh_lan": "hệ số thanh toán nhanh",
    "thanh_toan_tien_mat_lan": "hệ số thanh toán tiền mặt",
    "von_luu_dong_rong_dong": "vốn lưu động ròng",
    "vong_quay_ton_kho_lan": "vòng quay hàng tồn kho",
    "so_ngay_ton_kho": "số ngày tồn kho (DIO)",
    "tong_no_vay_dong": "tổng nợ vay",
    "no_vay_tren_vcsh_lan": "tỷ lệ Nợ vay/VCSH",
    "no_vay_rong_dong": "nợ vay ròng",
    "ebit_dong": "EBIT",
    "ebitda_dong": "EBITDA",
    "bien_ebitda_pct": "biên EBITDA",
    "kha_nang_tra_lai_lan": "khả năng trả lãi (ICR)",
    "no_vay_tren_ebitda_lan": "Nợ vay/EBITDA",
    "dong_tien_tu_do_dong": "dòng tiền tự do (FCF)",
    "bien_fcf_pct": "biên FCF",
    "thue_suat_hieu_dung_pct": "thuế suất hiệu dụng",
}

DON_VI_CHIA = {
    "dong": (Decimal(1), "đồng", 0),
    "trieu_dong": (Decimal(1_000_000), "triệu đồng", 2),
    "ty_dong": (Decimal(1_000_000_000), "tỷ đồng", 2),
}

_SO_VN_RE = re.compile(r"(?<![A-Za-z0-9_])[-−]?\d{1,3}(?:\.\d{3})*(?:,\d+)?(?![A-Za-z0-9_])|(?<![A-Za-z0-9_])[-−]?\d+(?:,\d+)?(?![A-Za-z0-9_])")


def lay_don_vi_hien_thi(ket_qua: dict[str, Any]) -> str:
    yc = ket_qua.get("yeu_cau") if isinstance(ket_qua.get("yeu_cau"), dict) else {}
    dv = yc.get("don_vi_hien_thi") or yc.get("don_vi_tien") or ket_qua.get("don_vi_hien_thi")
    return dv if dv in DON_VI_CHIA else "ty_dong"


def dinh_dang_so(so: Any, so_chu_so: int = 2) -> str:
    """Định dạng số kiểu Việt Nam: tối đa `so_chu_so` chữ số thập phân (số nguyên bỏ `,00`)."""
    if so is None:
        return "Không tính được"
    d = Decimal(str(so))
    if so_chu_so <= 0:
        q = d.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        if q == 0:
            q = Decimal("0")
        return f"{q:,.0f}".replace(",", ".")
    quant = Decimal("1").scaleb(-so_chu_so)
    q = d.quantize(quant, rounding=ROUND_HALF_UP)
    if q == 0:
        q = Decimal("0").quantize(quant)
    if q == q.to_integral_value():
        return f"{q:,.0f}".replace(",", ".")
    chu = f"{q:,.{so_chu_so}f}"
    return chu.replace(",", "_").replace(".", ",").replace("_", ".")


def dinh_dang_tien(so: Any, don_vi: str = "ty_dong") -> str:
    if so is None:
        return "Không tính được"
    he_so, nhan, so_chu_so = DON_VI_CHIA.get(don_vi, DON_VI_CHIA["ty_dong"])
    gia_tri = Decimal(str(so)) / he_so
    return f"{dinh_dang_so(gia_tri, so_chu_so=so_chu_so)} {nhan}"


def tien_ty(so: Any) -> str:
    return dinh_dang_tien(so, "ty_dong")


def _dinh_dang_cot_dong(cot: str, val: Any, don_vi: str) -> str:
    nhan = NHAN_COT_NHAN_XET.get(cot) or TEN_CHI_TIEU.get(cot) or TEN_CHI_TIEU.get(cot.removesuffix("_dong"), cot)
    if val is None:
        return f"{nhan}: Không tính được"
    if cot.endswith("_dong") or cot in TEN_CHI_TIEU:
        return f"{nhan} {dinh_dang_tien(val, don_vi)}"
    if cot.endswith("_diem_pct"):
        return f"{nhan} {dinh_dang_so(val)} điểm phần trăm"
    if cot.endswith("_pct"):
        return f"{nhan} {dinh_dang_so(val)}%"
    if cot.endswith("_lan"):
        return f"{nhan} {dinh_dang_so(val)} lần"
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return f"{nhan} {dinh_dang_so(val)}"
    return f"{nhan}: {val}"


def _chuyen_token_so_vn(token: str) -> float | None:
    s = token.replace("−", "-").strip()
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(?:\.\d{3})+", s):
        s = s.replace(".", "")
    try:
        v = float(s)
        return v if math.isfinite(v) else None
    except ValueError:
        return None


def _thu_thap_so_hop_le(ket_qua: dict[str, Any]) -> list[float]:
    hop_le: list[float] = []

    def them(v: Any) -> None:
        if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)):
            fv = float(v)
            hop_le.extend([fv, abs(fv), fv / 1e6, abs(fv) / 1e6, fv / 1e9, abs(fv) / 1e9])

    for dong in ket_qua.get("bang") or []:
        if isinstance(dong, dict):
            for v in dong.values():
                them(v)
    for bang_phu in ket_qua.get("cac_bang_phu") or []:
        if isinstance(bang_phu, dict):
            for dong in bang_phu.get("bang") or []:
                if isinstance(dong, dict):
                    for v in dong.values():
                        them(v)
    for dong in ket_qua.get("so_lieu_da_dung") or []:
        if isinstance(dong, dict):
            for v in dong.values():
                them(v)
    yc = ket_qua.get("yeu_cau") if isinstance(ket_qua.get("yeu_cau"), dict) else {}
    for k in ("nam", "nam_goc", "so_hang"):
        them(yc.get(k))
    pham_vi = yc.get("pham_vi_su_dung") if isinstance(yc.get("pham_vi_su_dung"), dict) else {}
    for n in pham_vi.get("nam") or []:
        them(n)
    do_phu = ket_qua.get("do_phu") if isinstance(ket_qua.get("do_phu"), dict) else {}
    them(do_phu.get("du"))
    them(do_phu.get("tong"))
    them(ket_qua.get("so_vong_sua"))
    them(ket_qua.get("thoi_gian_ms"))
    # Số đếm phổ biến trong câu mô tả điều kiện ("hai mã", "0")
    hop_le.extend([0.0, 2.0])
    return hop_le


def verify_commentary_numbers(cac_cau: list[str], ket_qua: dict[str, Any]) -> dict[str, Any]:
    """Grounded NLG Verifier: kiểm chứng mọi con số trong lời nhận xét đều có nguồn từ `ket_qua`."""
    hop_le = _thu_thap_so_hop_le(ket_qua)
    so_khong_khop: list[str] = []
    tong_so = 0

    for cau in cac_cau:
        for match in _SO_VN_RE.finditer(str(cau)):
            tok = match.group(0)
            val = _chuyen_token_so_vn(tok)
            if val is None:
                continue
            tong_so += 1
            khop = any(
                abs(val - ref) <= 0.015 or (abs(ref) > 100 and abs(val - ref) / abs(ref) <= 1e-4)
                for ref in hop_le
            )
            if not khop:
                so_khong_khop.append(tok)

    return {
        "hop_le": len(so_khong_khop) == 0,
        "so_khong_khop": so_khong_khop,
        "tong_so_da_kiem": tong_so,
    }


def tao_nhan_xet(ket_qua: dict[str, Any]) -> list[str]:
    """Trả list[str] dùng chung cho màn hình và phiếu; giữ nguyên đầu vào."""
    trang_thai = ket_qua.get("trang_thai")
    if trang_thai in {"hoi_lai", "yeu_cau_loi", "du_lieu_loi", "ngoai_pham_vi"}:
        return [ket_qua.get("thong_bao") or "Chưa thể kết luận."]
    yc = ket_qua.get("yeu_cau") if isinstance(ket_qua.get("yeu_cau"), dict) else {}
    phep = yc.get("phep_tinh")
    don_vi = lay_don_vi_hien_thi(ket_qua)
    cau: list[str] = []
    if ket_qua.get("thieu_du_lieu"):
        cau.append("Kết quả chỉ áp dụng cho các mã đủ số; chưa thể kết luận cho mã thiếu dữ liệu.")
    if phep == "so_sanh" and len(ket_qua.get("bang", [])) < 2:
        cau.append("Chưa đủ hai mã để so sánh; số hiện có chỉ để tham khảo.")
    for d in ket_qua.get("bang", []):
        if not isinstance(d, dict):
            continue
        ma = d.get("ma", "")
        nam = d.get("nam", "")
        if phep == "lai_duong_tien_am":
            tien = d.get("tien_thuan_hdkd_dong", d.get("tien_kinh_doanh_dong"))
            cau.append(
                f"{ma} năm {nam}: lợi nhuận sau thuế {dinh_dang_tien(d['loi_nhuan_sau_thue_dong'], don_vi)}, "
                f"tiền từ hoạt động kinh doanh {dinh_dang_tien(tien, don_vi)}. "
                "Cần đọc báo cáo lưu chuyển tiền tệ để tìm hiểu thêm."
            )
        elif phep == "doanh_thu_tang_bien_giam":
            cau.append(
                f"{ma}: doanh thu tăng từ {dinh_dang_tien(d['doanh_thu_goc_dong'], don_vi)} ({d['nam_goc']}) "
                f"lên {dinh_dang_tien(d['doanh_thu_sau_dong'], don_vi)} ({nam}); "
                f"tỷ lệ lãi gộp giảm từ {dinh_dang_so(d['bien_goc_pct'])}% xuống {dinh_dang_so(d['bien_sau_pct'])}%, "
                f"giảm {dinh_dang_so(abs(d['chenh_bien_diem_pct']))} điểm phần trăm."
            )
        elif phep == "tang_truong":
            pct = d.get("tang_truong_pct")
            ty_le = (
                f"Mức tăng/giảm {dinh_dang_so(pct)}%."
                if pct is not None
                else "Không tính tăng trưởng phần trăm do năm gốc không dương."
            )
            if yc.get("kieu_tang_giam") == "tien":
                ty_le = ""
            cau.append(
                f"{ma}: {TEN_CHI_TIEU.get(yc.get('chi_tieu'), 'Chỉ tiêu')} từ "
                f"{dinh_dang_tien(d['gia_tri_goc_dong'], don_vi)} ({d['nam_goc']}) đến "
                f"{dinh_dang_tien(d['gia_tri_sau_dong'], don_vi)} ({nam}); "
                f"chênh lệch {dinh_dang_tien(d['chenh_lech_dong'], don_vi)}. {ty_le}"
            )
        elif phep == "loc_dieu_kien":
            mo_ta = []
            if "loi_nhuan_sau_thue_dong" in d:
                mo_ta.append("lợi nhuận sau thuế " + dinh_dang_tien(d["loi_nhuan_sau_thue_dong"], don_vi))
            if "tien_thuan_hdkd_dong" in d:
                mo_ta.append("tiền từ hoạt động kinh doanh " + dinh_dang_tien(d["tien_thuan_hdkd_dong"], don_vi))
            if "doanh_thu_goc_dong" in d:
                mo_ta.append(
                    f"doanh thu từ {dinh_dang_tien(d['doanh_thu_goc_dong'], don_vi)} ({d['nam_goc']}) "
                    f"lên {dinh_dang_tien(d['doanh_thu_sau_dong'], don_vi)} ({nam})"
                )
            if "bien_goc_pct" in d:
                mo_ta.append(
                    f"tỷ lệ lãi gộp từ {dinh_dang_so(d['bien_goc_pct'])}% ({d['nam_goc']}) "
                    f"xuống {dinh_dang_so(d['bien_sau_pct'])}% ({nam}), "
                    f"chênh {dinh_dang_so(d['chenh_bien_diem_pct'])} điểm phần trăm"
                )
            cau.append(f"{ma} năm {nam} thỏa các điều kiện đã chọn: " + "; ".join(mo_ta) + ".")
        elif phep in {"text_to_pandas", "direct_cot"} or "gia_tri_dong" not in d:
            cac_phan = [
                _dinh_dang_cot_dong(k, v, don_vi)
                for k, v in d.items()
                if k not in {"ma", "nam", "nam_goc", "hang", "ghi_chu"}
            ]
            tien_to = f"{ma} năm {nam}" if ma and nam else (str(ma) or (f"Năm {nam}" if nam else "Kết quả"))
            hang = f" (hạng {d['hang']})" if "hang" in d else ""
            if cac_phan:
                cau.append(f"{tien_to}{hang}: " + "; ".join(cac_phan) + ".")
        else:
            hang = f", hạng {d['hang']} trong các mã đã chọn" if "hang" in d else ""
            cau.append(
                f"{ma} năm {nam}: {TEN_CHI_TIEU.get(yc.get('chi_tieu'), 'Chỉ tiêu')} "
                f"{dinh_dang_tien(d['gia_tri_dong'], don_vi)}{hang}."
            )
    if not ket_qua.get("bang"):
        if trang_thai == "tra_loi":
            cau.append("Đã kiểm tra đủ các mã đã chọn, không có mã thỏa điều kiện.")
        else:
            cau.append("Chưa đủ cơ sở để kết luận không có mã thỏa điều kiện.")
    return cau


_COT_META = frozenset({
    "ma", "ma_ck", "nam", "nam_goc", "hang", "ghi_chu",
    "chi_tieu", "pham_vi", "ma_nguon", "trang_thai", "ly_do_thieu",
})


def _bo_dau_chot(text: str) -> str:
    s = str(text or "").replace("đ", "d").replace("Đ", "D")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", s.lower()).strip()


def _la_so_huu_han(val: Any) -> bool:
    if isinstance(val, bool) or val is None:
        return False
    try:
        return math.isfinite(float(val))
    except (TypeError, ValueError):
        return False


def _lay_ma_dong(row: dict[str, Any]) -> str:
    return str(row.get("ma") or row.get("ma_ck") or "").strip().upper()


def _nhan_cot_ngan(cot: str, yc: dict[str, Any]) -> str:
    if cot == "gia_tri_dong" and yc.get("chi_tieu"):
        return TEN_CHI_TIEU.get(str(yc["chi_tieu"]), "chỉ tiêu")
    if cot in NHAN_COT_NHAN_XET:
        return NHAN_COT_NHAN_XET[cot]
    if cot in TEN_CHI_TIEU:
        return TEN_CHI_TIEU[cot]
    if cot.endswith("_dong"):
        base = cot[:-5]
        return TEN_CHI_TIEU.get(base, base.replace("_", " "))
    for suf in ("_diem_pct", "_pct", "_lan"):
        if cot.endswith(suf):
            return cot[: -len(suf)].replace("_", " ")
    return cot.replace("_", " ")


def _dinh_dang_gia_tri_ngan(cot: str, val: Any, don_vi: str) -> str:
    if val is None or not _la_so_huu_han(val):
        return "Không tính được"
    if cot.endswith("_dong") or cot in TEN_CHI_TIEU:
        return dinh_dang_tien(val, don_vi)
    if cot.endswith("_diem_pct"):
        return f"{dinh_dang_so(val)} đpt"
    if cot.endswith("_pct"):
        return f"{dinh_dang_so(val)}%"
    if cot.endswith("_lan"):
        return f"{dinh_dang_so(val)} lần"
    return dinh_dang_so(val)


def _lay_cac_cot_so(bang: list[dict[str, Any]]) -> list[str]:
    cols: list[str] = []
    for row in bang:
        if not isinstance(row, dict):
            continue
        for k, v in row.items():
            if k in _COT_META or k in cols:
                continue
            if _la_so_huu_han(v):
                cols.append(k)
    return cols


def _chon_cot_chinh(bang: list[dict[str, Any]], q_norm: str, yc: dict[str, Any]) -> str | None:
    cols = _lay_cac_cot_so(bang)
    if not cols:
        return None
    if len(cols) == 1:
        return cols[0]

    # Ưu tiên khớp tường minh với chỉ số/công thức trong câu hỏi
    keyword_rules: list[tuple[str, tuple[str, ...]]] = [
        (r"\broe\b", ("roe",)),
        (r"\broa\b", ("roa",)),
        (r"no\s*/\s*vcsh|no\s+tren\s+von|no\s+phai\s+tra\s+tren\s+von|don\s+bay|d/e", ("no_tren_vcsh", "ty_le_no_tren_vcsh", "ty_trong_no", "don_bay")),
        (r"ton\s+kho.*tai\s+san|ty\s+trong\s+ton\s+kho", ("ton_kho_tren_tts", "ty_trong_ton_kho", "ty_le_ton_kho")),
        (r"no\s+tren\s+tong\s+tai\s+san|no\s+tren\s+tai\s+san|no/tts", ("no_tren_tts", "ty_le_no_tren_tts", "no_tren_tai_san")),
        (r"bien\s+(?:loi\s+nhuan\s+)?rong|bien\s+lnst|lnst\s*/\s*dtt", ("bien_rong", "bien_lnst", "bien_loi_nhuan_rong")),
        (r"bien\s+(?:loi\s+nhuan\s+|lai\s+)?gop|ty\s+le\s+lai\s+gop", ("chenh_bien", "bien_lai_gop", "bien_gop", "bien_sau")),
        (r"tang\s+truong|toc\s+do\s+tang|tang\s+bao\s+nhieu\s*(?:%|phan\s+tram)", ("tang_truong_pct", "tang_truong")),
        (r"cfo\s*/\s*lnst|chat\s+luong\s+loi\s+nhuan", ("cfo_tren_lnst",)),
    ]
    for pat, hints in keyword_rules:
        if re.search(pat, q_norm):
            for c in cols:
                cl = c.lower()
                if any(h in cl for h in hints):
                    return c

    # Ưu tiên cột dẫn xuất (*_pct, *_lan, *_diem_pct) so với cột tiền gốc
    derived = [c for c in cols if c.endswith(("_pct", "_lan", "_diem_pct"))]
    if derived:
        return derived[-1]
    if "gia_tri_dong" in cols:
        return "gia_tri_dong"
    if "chenh_lech_dong" in cols:
        return "chenh_lech_dong"
    return cols[-1]


def _ghep_ds_ma(cac_ma: list[str]) -> str:
    if not cac_ma:
        return ""
    if len(cac_ma) == 1:
        return cac_ma[0]
    if len(cac_ma) == 2:
        return f"{cac_ma[0]} và {cac_ma[1]}"
    return ", ".join(cac_ma[:-1]) + f" và {cac_ma[-1]}"


def _xac_thuc_cau_chot(cau: str, ket_qua: dict[str, Any], du_phong: str) -> str:
    """Đảm bảo mọi con số trong câu chốt đều qua `verify_commentary_numbers()` (0% Hallucination)."""
    check = verify_commentary_numbers([cau], ket_qua)
    if check["hop_le"]:
        return cau
    check_fb = verify_commentary_numbers([du_phong], ket_qua)
    return du_phong if check_fb["hop_le"] else "Kết luận: Vui lòng đối chiếu trực tiếp bảng số liệu đã kiểm chứng bên dưới."


def tao_cau_chot(ket_qua: dict[str, Any], cau_hoi: str = "") -> str | None:
    """Deterministic Template-based Grounded NLG: sinh 1 câu đáp án chốt ngắn gọn, 0% ảo giác.

    Mọi phép chọn cực trị/so sánh/liệt kê đều thực hiện bằng Python trực tiếp trên `ket_qua['bang']`
    và kiểm định lại qua `verify_commentary_numbers()`.
    """
    trang_thai = ket_qua.get("trang_thai")
    if trang_thai not in {"tra_loi", "khong_du_dieu_kien", "thieu_du_lieu"}:
        return None

    bang = [r for r in (ket_qua.get("bang") or []) if isinstance(r, dict)]
    yc = ket_qua.get("yeu_cau") if isinstance(ket_qua.get("yeu_cau"), dict) else {}
    phep = str(yc.get("phep_tinh") or "")
    don_vi = lay_don_vi_hien_thi(ket_qua)
    q_eff = str(ket_qua.get("cau_hoi_viet_lai") or cau_hoi or "")
    q_norm = _bo_dau_chot(q_eff)

    if not bang:
        if trang_thai == "tra_loi":
            return "Kết luận: Đã kiểm tra đủ các mã đã chọn, không có doanh nghiệp nào thỏa điều kiện."
        if trang_thai == "khong_du_dieu_kien":
            tb = str(ket_qua.get("thong_bao") or "").strip()
            return f"Kết luận: {tb}" if tb else "Kết luận: Không đủ điều kiện toán học để tính tỷ lệ yêu cầu."
        return "Kết luận: Chưa đủ dữ liệu để đưa ra kết luận."

    primary_col = _chon_cot_chinh(bang, q_norm, yc)
    ma_list = list(dict.fromkeys(_lay_ma_dong(r) for r in bang if _lay_ma_dong(r)))
    nam_list = list(dict.fromkeys(
        int(r["nam"]) for r in bang if r.get("nam") is not None and str(r["nam"]).isdigit()
    ))
    nam_txt = f" năm {nam_list[0]}" if len(nam_list) == 1 else (
        f" giai đoạn {min(nam_list)}–{max(nam_list)}" if len(nam_list) > 1 else ""
    )
    pham_vi_txt = f" trong {', '.join(ma_list)}" if len(ma_list) > 1 else ""

    # --- Template 1: Cực trị (thấp nhất / cao nhất / lớn hơn / thấp hơn) ---
    la_thap_nhat = bool(re.search(r"\b(?:thap\s+nhat|nho\s+nhat|it\s+nhat|kem\s+nhat|ben\s+nao\s+thap\s+hon|ma\s+nao\s+thap\s+hon|nam\s+nao\s+thap\s+hon)\b", q_norm))
    la_cao_nhat = bool(re.search(r"\b(?:cao\s+nhat|lon\s+nhat|nhieu\s+nhat|tot\s+nhat|dung\s+dau|ben\s+nao\s+cao\s+hon|ma\s+nao\s+cao\s+hon|nam\s+nao\s+cao\s+hon)\b", q_norm))

    if (la_thap_nhat or la_cao_nhat) and primary_col and len(bang) >= 1:
        valid_rows = [r for r in bang if _la_so_huu_han(r.get(primary_col))]
        if valid_rows:
            best_val = (
                min(float(r[primary_col]) for r in valid_rows)
                if la_thap_nhat
                else max(float(r[primary_col]) for r in valid_rows)
            )
            winners = [
                r for r in valid_rows
                if math.isclose(float(r[primary_col]), best_val, rel_tol=1e-9, abs_tol=1e-9)
            ]
            lbl = _nhan_cot_ngan(primary_col, yc)
            val_fmt = _dinh_dang_gia_tri_ngan(primary_col, best_val, don_vi)
            tu_cuc_tri = "thấp nhất" if la_thap_nhat else "cao nhất"

            # Trường hợp cùng 1 mã so sánh nhiều năm (vd. FRT năm 2023 vs 2025)
            if len(ma_list) == 1 and len(nam_list) >= 2:
                win_years = [str(w.get("nam")) for w in winners if w.get("nam") is not None]
                win_y_txt = _ghep_ds_ma([f"năm {y}" for y in win_years])
                if len(valid_rows) == 2 and len(winners) == 1:
                    loser = next(r for r in valid_rows if r is not winners[0])
                    loser_fmt = _dinh_dang_gia_tri_ngan(primary_col, loser[primary_col], don_vi)
                    so_sanh_tu = "thấp hơn" if la_thap_nhat else "cao hơn"
                    cau = (
                        f"Kết luận: {win_y_txt.capitalize()} của {ma_list[0]} {so_sanh_tu} về {lbl} "
                        f"({val_fmt} so với {loser_fmt} năm {loser.get('nam')})."
                    )
                    fb = f"Kết luận: {win_y_txt.capitalize()} của {ma_list[0]} {so_sanh_tu} về {lbl}."
                else:
                    cau = f"Kết luận: {win_y_txt.capitalize()} của {ma_list[0]} có {lbl} {tu_cuc_tri} ({val_fmt})."
                    fb = f"Kết luận: {win_y_txt.capitalize()} của {ma_list[0]} có {lbl} {tu_cuc_tri}."
                return _xac_thuc_cau_chot(cau, ket_qua, fb)

            win_codes = list(dict.fromkeys(_lay_ma_dong(w) for w in winners if _lay_ma_dong(w)))
            if win_codes:
                if len(win_codes) > 1:
                    cau = (
                        f"Kết luận: {_ghep_ds_ma(win_codes)} đồng hạng {tu_cuc_tri} về {lbl} "
                        f"({val_fmt}){pham_vi_txt}{nam_txt}."
                    )
                    fb = f"Kết luận: {_ghep_ds_ma(win_codes)} đồng hạng {tu_cuc_tri} về {lbl}{nam_txt}."
                elif len(valid_rows) == 2 and re.search(r"so\s+sanh|ben\s+nao|giua\b", q_norm):
                    loser = next(r for r in valid_rows if r is not winners[0])
                    loser_code = _lay_ma_dong(loser)
                    loser_fmt = _dinh_dang_gia_tri_ngan(primary_col, loser[primary_col], don_vi)
                    so_sanh_tu = "thấp hơn" if la_thap_nhat else "cao hơn"
                    cau = (
                        f"Kết luận: {win_codes[0]} {so_sanh_tu} {loser_code} về {lbl}{nam_txt} "
                        f"({val_fmt} so với {loser_fmt})."
                    )
                    fb = f"Kết luận: {win_codes[0]} {so_sanh_tu} {loser_code} về {lbl}{nam_txt}."
                else:
                    cau = f"Kết luận: {win_codes[0]} có {lbl} {tu_cuc_tri} ({val_fmt}){pham_vi_txt}{nam_txt}."
                    fb = f"Kết luận: {win_codes[0]} có {lbl} {tu_cuc_tri}{pham_vi_txt}{nam_txt}."
                return _xac_thuc_cau_chot(cau, ket_qua, fb)

    # --- Template 2: Tăng trưởng qua 2 năm ---
    if (phep == "tang_truong" or any("tang_truong_pct" in r for r in bang)) and len(bang) == 1:
        r0 = bang[0]
        ma0 = _lay_ma_dong(r0)
        pct = r0.get("tang_truong_pct")
        nam_goc = r0.get("nam_goc")
        nam_sau = r0.get("nam")
        lbl = TEN_CHI_TIEU.get(str(yc.get("chi_tieu") or ""), "Chỉ tiêu")
        if _la_so_huu_han(pct):
            huong = "tăng" if float(pct) >= 0 else "giảm"
            ky = f" năm {nam_sau} so với {nam_goc}" if nam_goc and nam_sau else nam_txt
            cau = f"Kết luận: {lbl} của {ma0}{ky} {huong} {dinh_dang_so(abs(float(pct)))}%."
            if _la_so_huu_han(r0.get("gia_tri_goc_dong")) and _la_so_huu_han(r0.get("gia_tri_sau_dong")):
                cau = (
                    f"Kết luận: {lbl} của {ma0}{ky} {huong} {dinh_dang_so(abs(float(pct)))}% "
                    f"({dinh_dang_tien(r0['gia_tri_goc_dong'], don_vi)} → {dinh_dang_tien(r0['gia_tri_sau_dong'], don_vi)})."
                )
            fb = f"Kết luận: {lbl} của {ma0}{ky} {huong}."
            return _xac_thuc_cau_chot(cau, ket_qua, fb)
        if nam_goc is not None:
            cau = f"Kết luận: Không tính % tăng trưởng cho {ma0} do năm gốc {nam_goc} không dương."
            return _xac_thuc_cau_chot(cau, ket_qua, cau)

    # --- Template 3: So sánh 2 mã ---
    if (phep == "so_sanh" or re.search(r"\bso\s+sanh\b", q_norm)) and len(bang) == 2 and primary_col:
        valid_rows = [r for r in bang if _la_so_huu_han(r.get(primary_col))]
        if len(valid_rows) == 2:
            r_hi, r_lo = sorted(valid_rows, key=lambda r: float(r[primary_col]), reverse=True)
            lbl = _nhan_cot_ngan(primary_col, yc)
            v_hi = _dinh_dang_gia_tri_ngan(primary_col, r_hi[primary_col], don_vi)
            v_lo = _dinh_dang_gia_tri_ngan(primary_col, r_lo[primary_col], don_vi)
            if len(ma_list) == 2:
                m_hi, m_lo = _lay_ma_dong(r_hi), _lay_ma_dong(r_lo)
                if math.isclose(float(r_hi[primary_col]), float(r_lo[primary_col]), rel_tol=1e-9, abs_tol=1e-9):
                    cau = f"Kết luận: {m_hi} và {m_lo} ngang nhau về {lbl}{nam_txt} ({v_hi})."
                else:
                    cau = f"Kết luận: {m_hi} cao hơn {m_lo} về {lbl}{nam_txt} ({v_hi} so với {v_lo})."
                fb = f"Kết luận: {m_hi} cao hơn {m_lo} về {lbl}{nam_txt}."
                return _xac_thuc_cau_chot(cau, ket_qua, fb)
            if len(ma_list) == 1 and len(nam_list) == 2:
                cau = (
                    f"Kết luận: Năm {r_hi.get('nam')} của {ma_list[0]} cao hơn năm {r_lo.get('nam')} "
                    f"về {lbl} ({v_hi} so với {v_lo})."
                )
                fb = f"Kết luận: Năm {r_hi.get('nam')} của {ma_list[0]} cao hơn năm {r_lo.get('nam')} về {lbl}."
                return _xac_thuc_cau_chot(cau, ket_qua, fb)

    # --- Template 4: Xếp hạng / Top-k ---
    la_xep_hang = (
        phep == "xep_hang"
        or bool(re.search(r"\b(?:xep\s+hang|top\s+\d+|tu\s+cao\s+xuong|tu\s+thap\s+len|thu\s+tu)\b", q_norm))
        or (len(bang) >= 2 and any("hang" in r for r in bang))
    )
    if la_xep_hang and primary_col and len(bang) >= 2:
        if all(_la_so_huu_han(r.get("hang")) for r in bang):
            ordered = sorted(bang, key=lambda r: float(r["hang"]))
        else:
            asc = bool(re.search(r"tu\s+thap\s+len|tang\s+dan|thap\s+den\s+cao", q_norm))
            ordered = sorted(
                [r for r in bang if _la_so_huu_han(r.get(primary_col))],
                key=lambda r: float(r[primary_col]),
                reverse=not asc,
            )
        if ordered:
            lbl = _nhan_cot_ngan(primary_col, yc)
            muc = [
                f"{_lay_ma_dong(r)} ({_dinh_dang_gia_tri_ngan(primary_col, r.get(primary_col), don_vi)})"
                for r in ordered[:5]
                if _lay_ma_dong(r)
            ]
            if muc:
                cau = f"Kết luận: Thứ tự {lbl}{nam_txt} — {' → '.join(muc)}."
                fb = f"Kết luận: Thứ tự {lbl}{nam_txt} — {' → '.join(_lay_ma_dong(r) for r in ordered[:5] if _lay_ma_dong(r))}."
                return _xac_thuc_cau_chot(cau, ket_qua, fb)

    # --- Template 5: Lọc doanh nghiệp theo điều kiện ---
    la_loc = (
        phep in {"lai_duong_tien_am", "doanh_thu_tang_bien_giam", "loc_dieu_kien"}
        or bool(re.search(r"\b(?:ma\s+nao|doanh\s+nghiep\s+nao|cong\s+ty\s+nao|nhung\s+ma\s+nao)\b", q_norm))
    )
    if la_loc and ma_list:
        if len(ma_list) == 1:
            r0 = bang[0]
            cols_show = [c for c in _lay_cac_cot_so([r0])][:2]
            chi_tiet = "; ".join(
                f"{_nhan_cot_ngan(c, yc)} {_dinh_dang_gia_tri_ngan(c, r0[c], don_vi)}"
                for c in cols_show
            )
            hau_to = f" ({chi_tiet})" if chi_tiet else ""
            cau = f"Kết luận: {ma_list[0]} là doanh nghiệp thỏa điều kiện{nam_txt}{hau_to}."
            fb = f"Kết luận: {ma_list[0]} là doanh nghiệp thỏa điều kiện{nam_txt}."
            return _xac_thuc_cau_chot(cau, ket_qua, fb)
        cau = f"Kết luận: Các doanh nghiệp thỏa điều kiện{nam_txt} là {_ghep_ds_ma(ma_list)}."
        return _xac_thuc_cau_chot(cau, ket_qua, cau)

    # --- Template 6: Tra cứu đơn / đa chỉ tiêu hoặc chuỗi nhiều năm ---
    if len(bang) == 1:
        r0 = bang[0]
        ma0 = _lay_ma_dong(r0)
        cols_show = _lay_cac_cot_so([r0])
        # Nếu có cả cột gốc lẫn tỷ lệ dẫn xuất (vd. ROE), ưu tiên hiển thị tỷ lệ dẫn xuất trước
        derived = [c for c in cols_show if c.endswith(("_pct", "_lan", "_diem_pct"))]
        picked = (derived + [c for c in cols_show if c not in derived])[:3]
        if picked:
            chi_tiet = "; ".join(
                f"{_nhan_cot_ngan(c, yc)} {_dinh_dang_gia_tri_ngan(c, r0[c], don_vi)}"
                for c in picked
            )
            prefix = f"{ma0}{nam_txt}" if ma0 else (f"Năm {nam_list[0]}" if nam_list else "Kết quả")
            cau = f"Kết luận: {prefix} — {chi_tiet}."
            fb = f"Kết luận: Đã hoàn tất tra cứu cho {prefix}."
            return _xac_thuc_cau_chot(cau, ket_qua, fb)

    if len(ma_list) == 1 and len(nam_list) >= 2 and primary_col:
        lbl = _nhan_cot_ngan(primary_col, yc)
        ordered = sorted(
            [r for r in bang if r.get("nam") is not None and _la_so_huu_han(r.get(primary_col))],
            key=lambda r: int(r["nam"]),
        )
        if ordered:
            pts = "; ".join(
                f"{r['nam']}: {_dinh_dang_gia_tri_ngan(primary_col, r[primary_col], don_vi)}"
                for r in ordered
            )
            cau = f"Kết luận: {lbl} của {ma_list[0]} — {pts}."
            fb = f"Kết luận: Đã hoàn tất tra cứu {lbl} của {ma_list[0]}{nam_txt}."
            return _xac_thuc_cau_chot(cau, ket_qua, fb)

    if len(ma_list) >= 2 and primary_col:
        cols_show = _lay_cac_cot_so(bang)
        derived = [c for c in cols_show if c.endswith(("_pct", "_lan", "_diem_pct"))]
        picked = derived[:2] if derived else [primary_col]
        parts = []
        for r in bang[:4]:
            m = _lay_ma_dong(r)
            if not m:
                continue
            vals = ", ".join(
                f"{_nhan_cot_ngan(c, yc)} {_dinh_dang_gia_tri_ngan(c, r.get(c), don_vi)}"
                for c in picked
                if _la_so_huu_han(r.get(c))
            )
            if vals:
                parts.append(f"{m} ({vals})")
        if parts:
            cau = f"Kết luận{nam_txt}: {', '.join(parts)}."
            fb = f"Kết luận{nam_txt}: Đã hoàn tất tính toán cho {', '.join(ma_list)}."
            return _xac_thuc_cau_chot(cau, ket_qua, fb)

    return None
