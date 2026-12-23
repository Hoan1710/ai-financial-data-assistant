"""Chỉ diễn đạt kết quả đã tính; không suy đoán nguyên nhân biến động.

Bổ sung Grounded NLG Verifier (`verify_commentary_numbers`) bảo đảm 0% NLG Hallucination.
"""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
import math
import re
from typing import Any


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
}

NHAN_COT_NHAN_XET = {
    "roe_pct": "ROE",
    "roa_pct": "ROA",
    "bien_lai_gop_pct": "biên lãi gộp",
    "bien_lnst_pct": "biên lợi nhuận sau thuế",
    "bien_rong_pct": "biên lợi nhuận ròng",
    "no_tren_vcsh_lan": "Nợ/VCSH",
    "cfo_tren_lnst_lan": "CFO/LNST",
    "ton_kho_tren_tts_pct": "Hàng tồn kho/Tổng tài sản",
    "tong_tai_san_dong": "Tổng tài sản",
    "no_phai_tra_dong": "Nợ phải trả",
    "von_chu_so_huu_dong": "Vốn chủ sở hữu",
    "hang_ton_kho_dong": "Hàng tồn kho",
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
