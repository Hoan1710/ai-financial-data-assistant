"""SFT v4 — Lõi sinh câu hỏi + `def solve(df):` từ *trạng thái truy vấn* (state) có kiểm chứng.

Sở hữu: Trịnh Minh Đức (`src/training/`). Mọi câu hỏi và mã Pandas đều được sinh từ cùng một `state`,
nên nhãn (`pandas_code`, `pham_vi_su_dung`) luôn khớp câu hỏi và được kiểm lại bằng sandbox ở `sinh_v4.py`.

State = {
    "op": "lookup" | "rank" | "ratio" | "growth" | "rank_ratio" | "delta_pct",
    "ts": [mã...], "ys": [năm...], "ms": [chỉ tiêu...],   # `ms` dùng cho lookup/rank/growth
    "y0": None|int,                                         # năm gốc cho growth/delta_pct
    "ratio": khóa trong RATIOS (ratio/rank_ratio/delta_pct),
    "unit": dong|trieu_dong|ty_dong,
    "topk": None|int, "asc": bool,                          # chỉ dùng cho rank/rank_ratio
}
"""

from __future__ import annotations

import random
import re
from typing import Any

from . import tao_du_lieu_sft as base

METRIC_PHRASES = base._METRIC_PHRASES

# Tên gọi thông dụng của 10 mã huấn luyện (TUYỆT ĐỐI KHÔNG có mã Unseen Test VNM/Vinamilk/REE/Cơ Điện Lạnh).
TICKER_ALIASES: dict[str, list[str]] = {
    "BMP": ["Nhựa Bình Minh", "Bình Minh Plastics"],
    "DGW": ["Digiworld", "Digiworld Corp", "Thế Giới Số"],
    "FPT": ["FPT Corp", "Tập đoàn FPT"],
    "FRT": ["FPT Retail", "Công ty FPT Retail", "Bán lẻ FPT"],
    "GMD": ["Gemadept"],
    "MSN": ["Masan", "Masan Group", "Tập đoàn Masan"],
    "MWG": ["Thế Giới Di Động", "Thế giới di động", "Bán lẻ Thế Giới Di Động"],
    "PET": ["Petrosetco", "PSD Petrosetco"],
    "PNJ": ["Phú Nhuận Jewelry", "Vàng bạc đá quý Phú Nhuận"],
    "VHM": ["Vinhomes", "Công ty Vinhomes"],
}

# Tên gọi bị cấm để chặn rò rỉ Unseen Test
UNSEEN_ALIASES: tuple[str, ...] = (
    "vinamilk", "sữa việt nam", "sua viet nam",
    "cơ điện lạnh", "co dien lanh", "ree corp",
)

# Mã giả (tổng hợp) để học quy tắc thay vì nhớ tên mã. Tiền tố Z để không trùng mã niêm yết thật.
SYNTH_TICKERS = ("ZAA", "ZBK", "ZCM", "ZDN", "ZEP", "ZFT")


def _safe_div(num: float | None, den: float | None, mult: float = 1.0) -> float | None:
    if num is None or den is None or den <= 0:
        return None
    return (num / den) * mult


def _mk_simple_ratio(
    num: str,
    den: str,
    mult: float,
    col: str,
    unit_kind: str,
    vi: list[str],
    abbr: list[str],
    en: list[str],
) -> dict[str, Any]:
    mult_expr = "" if mult == 1.0 else f" * {mult}"
    return {
        "metrics": [num, den],
        "num": num,
        "den": den,
        "mult": mult,
        "col": col,
        "unit_kind": unit_kind,
        "out_cols": ["ma", "nam", f"{num}_dong", f"{den}_dong", col],
        "calc_apply": [
            f"piv['{col}'] = piv.apply(lambda r: (r['{num}'] / r['{den}']{mult_expr}) if pd.notna(r.get('{den}')) and r['{den}'] > 0 else np.nan, axis=1)"
        ],
        "calc_np": [
            f"piv['{col}'] = np.where((piv['{den}'].notna()) & (piv['{den}'] > 0), piv['{num}'] / piv['{den}']{mult_expr}, np.nan)"
        ],
        "vi": vi,
        "abbr": abbr,
        "en": en,
        "eval_fn": lambda d, _n=num, _d=den, _m=mult: _safe_div(d.get(_n), d.get(_d), _m),
    }


def _eval_dio(d: dict[str, float]) -> float | None:
    vq = _safe_div(d.get("gia_von_hang_ban"), d.get("hang_ton_kho"))
    return _safe_div(365.0, vq)


def _eval_ebitda(d: dict[str, float]) -> float | None:
    lntt, lv, kh, dtt = d.get("loi_nhuan_truoc_thue"), d.get("chi_phi_lai_vay"), d.get("khau_hao_tscd"), d.get("doanh_thu_thuan")
    if None in (lntt, lv, kh, dtt):
        return None
    ebitda = lntt + lv + kh
    return _safe_div(ebitda, dtt, 100.0)


def _eval_no_vay_ebitda(d: dict[str, float]) -> float | None:
    vnh, vdh, lntt, lv, kh = d.get("vay_ngan_han"), d.get("vay_dai_han"), d.get("loi_nhuan_truoc_thue"), d.get("chi_phi_lai_vay"), d.get("khau_hao_tscd")
    if None in (vnh, vdh, lntt, lv, kh):
        return None
    return _safe_div(vnh + vdh, lntt + lv + kh)


def _eval_fcf(d: dict[str, float]) -> float | None:
    cfo, capex = d.get("tien_thuan_hdkd"), d.get("mua_sam_tscd")
    if cfo is None or capex is None:
        return None
    return cfo + capex


def _eval_net_debt(d: dict[str, float]) -> float | None:
    vnh, vdh, tien, dttc = d.get("vay_ngan_han"), d.get("vay_dai_han"), d.get("tien_va_tuong_duong_tien"), d.get("dau_tu_tc_ngan_han")
    if None in (vnh, vdh, tien, dttc):
        return None
    return (vnh + vdh) - (tien + dttc)


def _eval_nwc(d: dict[str, float]) -> float | None:
    tsnh, nnh = d.get("tai_san_ngan_han"), d.get("no_ngan_han")
    if tsnh is None or nnh is None:
        return None
    return tsnh - nnh


def _eval_nhanh(d: dict[str, float]) -> float | None:
    tsnh, htk, nnh = d.get("tai_san_ngan_han"), d.get("hang_ton_kho"), d.get("no_ngan_han")
    if None in (tsnh, htk, nnh):
        return None
    return _safe_div(tsnh - htk, nnh)


def _eval_no_vay_vcsh(d: dict[str, float]) -> float | None:
    vnh, vdh, vcsh = d.get("vay_ngan_han"), d.get("vay_dai_han"), d.get("von_chu_so_huu")
    if None in (vnh, vdh, vcsh):
        return None
    return _safe_div(vnh + vdh, vcsh)


def _eval_icr(d: dict[str, float]) -> float | None:
    lntt, lv = d.get("loi_nhuan_truoc_thue"), d.get("chi_phi_lai_vay")
    if None in (lntt, lv):
        return None
    return _safe_div(lntt + lv, lv)


def _eval_thue_suat(d: dict[str, float]) -> float | None:
    lntt, lnst = d.get("loi_nhuan_truoc_thue"), d.get("loi_nhuan_sau_thue")
    if None in (lntt, lnst):
        return None
    return _safe_div(lntt - lnst, lntt, 100.0)


# Toàn bộ 23 công thức tỷ số & đa thành phần chuẩn Thông tư 200 (v1 + v2 + v3 19 chỉ tiêu)
RATIOS: dict[str, dict[str, Any]] = {
    # --- 13 tỷ số 2 thành phần ---
    "roe": _mk_simple_ratio(
        "loi_nhuan_sau_thue", "von_chu_so_huu", 100.0, "roe_pct", "pct",
        ["ROE", "tỷ suất sinh lời trên vốn chủ sở hữu", "lợi nhuận trên vốn chủ sở hữu"],
        ["ROE"],
        ["return on equity", "ROE"],
    ),
    "roa": _mk_simple_ratio(
        "loi_nhuan_sau_thue", "tong_tai_san", 100.0, "roa_pct", "pct",
        ["ROA", "tỷ suất sinh lời trên tổng tài sản", "lợi nhuận trên tổng tài sản"],
        ["ROA"],
        ["return on assets", "ROA"],
    ),
    "bien_gop": _mk_simple_ratio(
        "loi_nhuan_gop", "doanh_thu_thuan", 100.0, "bien_lai_gop_pct", "pct",
        ["biên lợi nhuận gộp", "biên lãi gộp", "tỷ lệ lãi gộp"],
        ["biên LNG", "gross margin"],
        ["gross margin", "gross profit margin"],
    ),
    "bien_rong": _mk_simple_ratio(
        "loi_nhuan_sau_thue", "doanh_thu_thuan", 100.0, "bien_lnst_pct", "pct",
        ["biên lợi nhuận ròng", "biên lợi nhuận sau thuế", "tỷ suất lợi nhuận ròng"],
        ["biên LNST", "net margin"],
        ["net profit margin", "net margin"],
    ),
    "no_vcsh": _mk_simple_ratio(
        "no_phai_tra", "von_chu_so_huu", 1.0, "no_tren_vcsh_lan", "lan",
        ["hệ số Nợ/VCSH", "tỷ lệ nợ trên vốn chủ sở hữu", "đòn bẩy nợ phải trả trên VCSH"],
        ["Nợ/VCSH", "D/E"],
        ["debt to equity ratio", "D/E"],
    ),
    "no_tts": _mk_simple_ratio(
        "no_phai_tra", "tong_tai_san", 100.0, "no_tren_tts_pct", "pct",
        ["tỷ lệ nợ phải trả trên tổng tài sản", "tỷ lệ Nợ/TTS", "hệ số nợ trên tổng tài sản"],
        ["Nợ/TTS", "D/A"],
        ["debt to assets ratio", "D/A"],
    ),
    "vcsh_tts": _mk_simple_ratio(
        "von_chu_so_huu", "tong_tai_san", 100.0, "vcsh_tren_tts_pct", "pct",
        ["tỷ lệ vốn chủ sở hữu trên tổng tài sản", "tỷ trọng VCSH trên tổng tài sản", "hệ số tự tài trợ"],
        ["VCSH/TTS"],
        ["equity to assets ratio", "equity ratio"],
    ),
    "cfo_lnst": _mk_simple_ratio(
        "tien_thuan_hdkd", "loi_nhuan_sau_thue", 1.0, "cfo_tren_lnst_lan", "lan",
        ["tỷ lệ CFO/LNST", "hệ số dòng tiền kinh doanh trên LNST", "chất lượng lợi nhuận CFO/LNST"],
        ["CFO/LNST"],
        ["operating cash flow to net income", "CFO/NI"],
    ),
    "cfo_dtt": _mk_simple_ratio(
        "tien_thuan_hdkd", "doanh_thu_thuan", 100.0, "cfo_tren_dtt_pct", "pct",
        ["tỷ lệ dòng tiền HĐKD trên doanh thu thuần", "biên dòng tiền kinh doanh", "tỷ lệ CFO/DTT"],
        ["CFO/DTT"],
        ["operating cash flow margin", "CFO/Revenue"],
    ),
    "hien_hanh": _mk_simple_ratio(
        "tai_san_ngan_han", "no_ngan_han", 1.0, "thanh_toan_hien_hanh_lan", "lan",
        ["hệ số thanh toán hiện hành", "khả năng thanh toán hiện hành", "tỷ lệ thanh toán hiện hành"],
        ["TT hiện hành", "Current Ratio"],
        ["current ratio"],
    ),
    "tien_mat": _mk_simple_ratio(
        "tien_va_tuong_duong_tien", "no_ngan_han", 1.0, "thanh_toan_tien_mat_lan", "lan",
        ["hệ số thanh toán tiền mặt", "khả năng thanh toán bằng tiền mặt", "tỷ lệ thanh toán tiền mặt"],
        ["TT tiền mặt", "Cash Ratio"],
        ["cash ratio"],
    ),
    "ton_kho_tts": _mk_simple_ratio(
        "hang_ton_kho", "tong_tai_san", 100.0, "ton_kho_tren_tts_pct", "pct",
        ["tỷ trọng hàng tồn kho trên tổng tài sản", "tỷ lệ tồn kho trên tổng tài sản", "tồn kho/TTS"],
        ["tồn kho/TTS", "HTK/TTS"],
        ["inventory to total assets"],
    ),
    "vq_ton_kho": _mk_simple_ratio(
        "gia_von_hang_ban", "hang_ton_kho", 1.0, "vong_quay_ton_kho_lan", "lan",
        ["vòng quay hàng tồn kho", "hệ số vòng quay tồn kho", "tốc độ quay vòng hàng tồn kho"],
        ["GVHB/HTK", "Inventory Turnover"],
        ["inventory turnover", "inventory turnover ratio"],
    ),
    # --- 10 công thức đa thành phần 19 chỉ tiêu (v3) ---
    "nhanh": {
        "metrics": ["tai_san_ngan_han", "hang_ton_kho", "no_ngan_han"],
        "col": "thanh_toan_nhanh_lan",
        "unit_kind": "lan",
        "out_cols": ["ma", "nam", "tai_san_ngan_han_dong", "hang_ton_kho_dong", "no_ngan_han_dong", "thanh_toan_nhanh_lan"],
        "calc_apply": [
            "piv['thanh_toan_nhanh_lan'] = piv.apply(lambda r: ((r['tai_san_ngan_han'] - r['hang_ton_kho']) / r['no_ngan_han']) if pd.notna(r.get('no_ngan_han')) and r['no_ngan_han'] > 0 else np.nan, axis=1)"
        ],
        "calc_np": [
            "piv['thanh_toan_nhanh_lan'] = np.where((piv['no_ngan_han'].notna()) & (piv['no_ngan_han'] > 0), (piv['tai_san_ngan_han'] - piv['hang_ton_kho']) / piv['no_ngan_han'], np.nan)"
        ],
        "vi": ["hệ số thanh toán nhanh", "khả năng thanh toán nhanh", "hệ số thanh toán nhanh (Quick Ratio)"],
        "abbr": ["Quick Ratio", "TT nhanh"],
        "en": ["quick ratio", "acid-test ratio"],
        "eval_fn": _eval_nhanh,
    },
    "dio": {
        "metrics": ["gia_von_hang_ban", "hang_ton_kho"],
        "col": "so_ngay_ton_kho",
        "unit_kind": "ngay",
        "out_cols": ["ma", "nam", "vong_quay_ton_kho_lan", "so_ngay_ton_kho"],
        "calc_apply": [
            "piv['vong_quay_ton_kho_lan'] = piv.apply(lambda r: (r['gia_von_hang_ban'] / r['hang_ton_kho']) if pd.notna(r.get('hang_ton_kho')) and r['hang_ton_kho'] > 0 else np.nan, axis=1)",
            "piv['so_ngay_ton_kho'] = piv.apply(lambda r: (365.0 / r['vong_quay_ton_kho_lan']) if pd.notna(r.get('vong_quay_ton_kho_lan')) and r['vong_quay_ton_kho_lan'] > 0 else np.nan, axis=1)",
        ],
        "calc_np": [
            "piv['vong_quay_ton_kho_lan'] = np.where((piv['hang_ton_kho'].notna()) & (piv['hang_ton_kho'] > 0), piv['gia_von_hang_ban'] / piv['hang_ton_kho'], np.nan)",
            "piv['so_ngay_ton_kho'] = np.where((piv['vong_quay_ton_kho_lan'].notna()) & (piv['vong_quay_ton_kho_lan'] > 0), 365.0 / piv['vong_quay_ton_kho_lan'], np.nan)",
        ],
        "vi": ["số ngày tồn kho (DIO)", "số ngày lưu kho bình quân", "chu kỳ tồn kho (DIO)"],
        "abbr": ["DIO"],
        "en": ["days inventory outstanding", "DIO"],
        "eval_fn": _eval_dio,
    },
    "no_vay_vcsh": {
        "metrics": ["vay_ngan_han", "vay_dai_han", "von_chu_so_huu"],
        "col": "no_vay_tren_vcsh_lan",
        "unit_kind": "lan",
        "out_cols": ["ma", "nam", "tong_no_vay_dong", "von_chu_so_huu_dong", "no_vay_tren_vcsh_lan"],
        "calc_apply": [
            "piv['tong_no_vay_dong'] = piv['vay_ngan_han'] + piv['vay_dai_han']",
            "piv['no_vay_tren_vcsh_lan'] = piv.apply(lambda r: (r['tong_no_vay_dong'] / r['von_chu_so_huu']) if pd.notna(r.get('von_chu_so_huu')) and r['von_chu_so_huu'] > 0 else np.nan, axis=1)",
        ],
        "calc_np": [
            "piv['tong_no_vay_dong'] = piv['vay_ngan_han'] + piv['vay_dai_han']",
            "piv['no_vay_tren_vcsh_lan'] = np.where((piv['von_chu_so_huu'].notna()) & (piv['von_chu_so_huu'] > 0), piv['tong_no_vay_dong'] / piv['von_chu_so_huu'], np.nan)",
        ],
        "vi": ["tổng nợ vay và tỷ lệ Nợ vay/VCSH", "hệ số Nợ vay tài chính trên VCSH", "tỷ lệ nợ vay trên vốn chủ sở hữu"],
        "abbr": ["Nợ vay/VCSH"],
        "en": ["total debt to equity", "debt/equity ratio"],
        "eval_fn": _eval_no_vay_vcsh,
    },
    "net_debt": {
        "metrics": ["vay_ngan_han", "vay_dai_han", "tien_va_tuong_duong_tien", "dau_tu_tc_ngan_han"],
        "col": "no_vay_rong_dong",
        "unit_kind": "dong",
        "out_cols": ["ma", "nam", "tong_no_vay_dong", "tien_va_tuong_duong_tien_dong", "dau_tu_tc_ngan_han_dong", "no_vay_rong_dong"],
        "calc_apply": [
            "piv['tong_no_vay_dong'] = piv['vay_ngan_han'] + piv['vay_dai_han']",
            "piv['no_vay_rong_dong'] = piv['tong_no_vay_dong'] - (piv['tien_va_tuong_duong_tien'] + piv['dau_tu_tc_ngan_han'])",
        ],
        "calc_np": [
            "piv['tong_no_vay_dong'] = piv['vay_ngan_han'] + piv['vay_dai_han']",
            "piv['no_vay_rong_dong'] = piv['tong_no_vay_dong'] - piv['tien_va_tuong_duong_tien'] - piv['dau_tu_tc_ngan_han']",
        ],
        "vi": ["nợ vay ròng (Net Debt)", "nợ ròng (Net Debt)", "giá trị nợ vay ròng"],
        "abbr": ["Net Debt", "nợ ròng"],
        "en": ["net debt"],
        "eval_fn": _eval_net_debt,
    },
    "icr": {
        "metrics": ["loi_nhuan_truoc_thue", "chi_phi_lai_vay"],
        "col": "kha_nang_tra_lai_lan",
        "unit_kind": "lan",
        "out_cols": ["ma", "nam", "ebit_dong", "chi_phi_lai_vay_dong", "kha_nang_tra_lai_lan"],
        "calc_apply": [
            "piv['ebit_dong'] = piv['loi_nhuan_truoc_thue'] + piv['chi_phi_lai_vay']",
            "piv['kha_nang_tra_lai_lan'] = piv.apply(lambda r: (r['ebit_dong'] / r['chi_phi_lai_vay']) if pd.notna(r.get('chi_phi_lai_vay')) and r['chi_phi_lai_vay'] > 0 else np.nan, axis=1)",
        ],
        "calc_np": [
            "piv['ebit_dong'] = piv['loi_nhuan_truoc_thue'] + piv['chi_phi_lai_vay']",
            "piv['kha_nang_tra_lai_lan'] = np.where((piv['chi_phi_lai_vay'].notna()) & (piv['chi_phi_lai_vay'] > 0), piv['ebit_dong'] / piv['chi_phi_lai_vay'], np.nan)",
        ],
        "vi": ["hệ số khả năng trả lãi (ICR)", "EBIT và hệ số khả năng trả lãi", "khả năng thanh toán lãi vay (ICR)"],
        "abbr": ["ICR"],
        "en": ["interest coverage ratio", "ICR"],
        "eval_fn": _eval_icr,
    },
    "ebitda": {
        "metrics": ["loi_nhuan_truoc_thue", "chi_phi_lai_vay", "khau_hao_tscd", "doanh_thu_thuan"],
        "col": "bien_ebitda_pct",
        "unit_kind": "pct",
        "out_cols": ["ma", "nam", "ebit_dong", "ebitda_dong", "bien_ebitda_pct"],
        "calc_apply": [
            "piv['ebit_dong'] = piv['loi_nhuan_truoc_thue'] + piv['chi_phi_lai_vay']",
            "piv['ebitda_dong'] = piv['ebit_dong'] + piv['khau_hao_tscd']",
            "piv['bien_ebitda_pct'] = piv.apply(lambda r: (r['ebitda_dong'] / r['doanh_thu_thuan'] * 100.0) if pd.notna(r.get('doanh_thu_thuan')) and r['doanh_thu_thuan'] > 0 else np.nan, axis=1)",
        ],
        "calc_np": [
            "piv['ebit_dong'] = piv['loi_nhuan_truoc_thue'] + piv['chi_phi_lai_vay']",
            "piv['ebitda_dong'] = piv['ebit_dong'] + piv['khau_hao_tscd']",
            "piv['bien_ebitda_pct'] = np.where((piv['doanh_thu_thuan'].notna()) & (piv['doanh_thu_thuan'] > 0), piv['ebitda_dong'] / piv['doanh_thu_thuan'] * 100.0, np.nan)",
        ],
        "vi": ["EBITDA và biên EBITDA", "biên EBITDA", "lợi nhuận trước thuế, lãi vay và khấu hao (EBITDA) kèm biên"],
        "abbr": ["EBITDA margin", "biên EBITDA"],
        "en": ["EBITDA margin", "EBITDA and margin"],
        "eval_fn": _eval_ebitda,
    },
    "no_vay_ebitda": {
        "metrics": ["vay_ngan_han", "vay_dai_han", "loi_nhuan_truoc_thue", "chi_phi_lai_vay", "khau_hao_tscd"],
        "col": "no_vay_tren_ebitda_lan",
        "unit_kind": "lan",
        "out_cols": ["ma", "nam", "tong_no_vay_dong", "ebitda_dong", "no_vay_tren_ebitda_lan"],
        "calc_apply": [
            "piv['tong_no_vay_dong'] = piv['vay_ngan_han'] + piv['vay_dai_han']",
            "piv['ebitda_dong'] = piv['loi_nhuan_truoc_thue'] + piv['chi_phi_lai_vay'] + piv['khau_hao_tscd']",
            "piv['no_vay_tren_ebitda_lan'] = piv.apply(lambda r: (r['tong_no_vay_dong'] / r['ebitda_dong']) if pd.notna(r.get('ebitda_dong')) and r['ebitda_dong'] > 0 else np.nan, axis=1)",
        ],
        "calc_np": [
            "piv['tong_no_vay_dong'] = piv['vay_ngan_han'] + piv['vay_dai_han']",
            "piv['ebitda_dong'] = piv['loi_nhuan_truoc_thue'] + piv['chi_phi_lai_vay'] + piv['khau_hao_tscd']",
            "piv['no_vay_tren_ebitda_lan'] = np.where((piv['ebitda_dong'].notna()) & (piv['ebitda_dong'] > 0), piv['tong_no_vay_dong'] / piv['ebitda_dong'], np.nan)",
        ],
        "vi": ["hệ số Nợ vay/EBITDA", "tỷ lệ tổng nợ vay trên EBITDA", "đòn bẩy Nợ vay/EBITDA"],
        "abbr": ["Nợ vay/EBITDA", "Debt/EBITDA"],
        "en": ["debt to EBITDA", "total debt/EBITDA"],
        "eval_fn": _eval_no_vay_ebitda,
    },
    "fcf": {
        "metrics": ["tien_thuan_hdkd", "mua_sam_tscd", "doanh_thu_thuan"],
        "col": "dong_tien_tu_do_dong",
        "unit_kind": "dong",
        "out_cols": ["ma", "nam", "tien_thuan_hdkd_dong", "mua_sam_tscd_dong", "dong_tien_tu_do_dong", "bien_fcf_pct"],
        "calc_apply": [
            "piv['dong_tien_tu_do_dong'] = piv['tien_thuan_hdkd'] + piv['mua_sam_tscd']",
            "piv['bien_fcf_pct'] = piv.apply(lambda r: (r['dong_tien_tu_do_dong'] / r['doanh_thu_thuan'] * 100.0) if pd.notna(r.get('doanh_thu_thuan')) and r['doanh_thu_thuan'] > 0 else np.nan, axis=1)",
        ],
        "calc_np": [
            "piv['dong_tien_tu_do_dong'] = piv['tien_thuan_hdkd'] + piv['mua_sam_tscd']",
            "piv['bien_fcf_pct'] = np.where((piv['doanh_thu_thuan'].notna()) & (piv['doanh_thu_thuan'] > 0), piv['dong_tien_tu_do_dong'] / piv['doanh_thu_thuan'] * 100.0, np.nan)",
        ],
        "vi": ["dòng tiền tự do (FCF) và biên FCF", "dòng tiền tự do (FCF)", "Free Cash Flow (FCF)"],
        "abbr": ["FCF", "FCF margin"],
        "en": ["free cash flow", "FCF and FCF margin"],
        "eval_fn": _eval_fcf,
    },
    "nwc": {
        "metrics": ["tai_san_ngan_han", "no_ngan_han"],
        "col": "von_luu_dong_rong_dong",
        "unit_kind": "dong",
        "out_cols": ["ma", "nam", "tai_san_ngan_han_dong", "no_ngan_han_dong", "von_luu_dong_rong_dong"],
        "calc_apply": [
            "piv['von_luu_dong_rong_dong'] = piv['tai_san_ngan_han'] - piv['no_ngan_han']",
        ],
        "calc_np": [
            "piv['von_luu_dong_rong_dong'] = piv['tai_san_ngan_han'] - piv['no_ngan_han']",
        ],
        "vi": ["vốn lưu động ròng (NWC)", "vốn lưu động thuần (NWC)", "chênh lệch tài sản ngắn hạn và nợ ngắn hạn (NWC)"],
        "abbr": ["NWC"],
        "en": ["net working capital", "NWC"],
        "eval_fn": _eval_nwc,
    },
    "thue_suat": {
        "metrics": ["loi_nhuan_truoc_thue", "loi_nhuan_sau_thue"],
        "col": "thue_suat_hieu_dung_pct",
        "unit_kind": "pct",
        "out_cols": ["ma", "nam", "loi_nhuan_truoc_thue_dong", "loi_nhuan_sau_thue_dong", "thue_suat_hieu_dung_pct"],
        "calc_apply": [
            "piv['thue_suat_hieu_dung_pct'] = piv.apply(lambda r: ((r['loi_nhuan_truoc_thue'] - r['loi_nhuan_sau_thue']) / r['loi_nhuan_truoc_thue'] * 100.0) if pd.notna(r.get('loi_nhuan_truoc_thue')) and r['loi_nhuan_truoc_thue'] > 0 else np.nan, axis=1)",
        ],
        "calc_np": [
            "piv['thue_suat_hieu_dung_pct'] = np.where((piv['loi_nhuan_truoc_thue'].notna()) & (piv['loi_nhuan_truoc_thue'] > 0), (piv['loi_nhuan_truoc_thue'] - piv['loi_nhuan_sau_thue']) / piv['loi_nhuan_truoc_thue'] * 100.0, np.nan)",
        ],
        "vi": ["thuế suất TNDN hiệu dụng", "tỷ lệ thuế thu nhập doanh nghiệp thực tế", "thuế suất hiệu dụng"],
        "abbr": ["ETR", "thuế suất TNDN"],
        "en": ["effective tax rate", "ETR"],
        "eval_fn": _eval_thue_suat,
    },
}

DELTA_PCT_RATIOS: tuple[str, ...] = ("roe", "roa", "bien_gop", "bien_rong", "ton_kho_tts", "ebitda")
_DELTA_PCT_MAP: dict[str, tuple[str, str, str, str]] = {
    "roe": ("roe", "roe_goc_pct", "roe_sau_pct", "chenh_roe_diem_pct"),
    "roa": ("roa", "roa_goc_pct", "roa_sau_pct", "chenh_roa_diem_pct"),
    "bien_gop": ("bien_gop", "bien_goc_pct", "bien_sau_pct", "chenh_bien_diem_pct"),
    "bien_rong": ("bien_rong", "bien_lnst_goc_pct", "bien_lnst_sau_pct", "chenh_bien_lnst_diem_pct"),
    "ton_kho_tts": ("ton_kho_tts", "htk_goc_pct", "htk_sau_pct", "chenh_htk_diem_pct"),
    "ebitda": ("ebitda", "ebitda_goc_pct", "ebitda_sau_pct", "chenh_ebitda_diem_pct"),
}

UNIT_WORDS = {"ty_dong": ["tỷ đồng", "tỷ"], "trieu_dong": ["triệu đồng", "triệu"], "dong": ["đồng", "VNĐ"]}
UNIT_CANON = {"ty_dong": "tỷ đồng", "trieu_dong": "triệu đồng", "dong": "đồng"}

# Khuôn mở đầu. Các khuôn HOLDOUT chỉ dùng để sinh bộ đánh giá tổng quát hóa cấu trúc (không đưa vào train).
LOOKUP_OPEN = [
    "Cho biết", "Cho tôi xem", "Tra cứu", "Xem giúp mình", "Báo giúp", "Liệt kê", "Nhờ bạn cho biết",
    "Mình muốn biết", "Em cần số liệu", "Hiển thị", "Lấy giúp", "Tìm", "Check", "Cần xem", "Anh muốn xem",
    "Cung cấp giúp", "Cho em hỏi", "Kiểm tra giúp", "Rà lại", "Lấy số liệu",
]
HOLDOUT_OPEN = ["Trích xuất", "Gửi mình", "Bạn ơi cho hỏi", "Làm ơn tra giúp"]
TAILS = ["", "", "", " nhé", " giúp mình", " với", " ạ", " nha", " giúp tôi"]

_ABBR_RE = re.compile(r"^[A-ZĐ][A-Za-zĐ&/]{1,9}$")


# ------------------------------------------------------------------ văn bản tiện ích
def join_vi(items: list[str]) -> str:
    items = [str(x) for x in items]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " và " + items[-1]


def remove_accents(text: str) -> str:
    return base._remove_accents(text)


def metric_label(m: str, mode: str, rng: random.Random) -> str:
    ph = METRIC_PHRASES[m]
    eng = ph[-1]
    abbr = [p for p in ph if _ABBR_RE.match(p) and p != eng]
    formal = [p for p in ph if p not in abbr and p != eng]
    if mode == "abbr" and abbr:
        return rng.choice(abbr)
    if mode == "english":
        return eng
    return rng.choice(formal or ph)


def ratio_label(key: str, mode: str, rng: random.Random) -> str:
    r = RATIOS[key]
    if mode == "abbr":
        return rng.choice(r["abbr"])
    if mode == "english":
        return rng.choice(r["en"])
    return rng.choice(r["vi"])


def year_phrase(ys: list[int], rng: random.Random) -> str:
    ys = sorted(ys)
    if len(ys) == 1:
        y = ys[0]
        return rng.choice([f"năm {y}", f"trong năm {y}", f"năm {y}", f"{y}", f"FY{y}", f"năm tài chính {y}", f"kỳ báo cáo năm {y}", f"cuối năm {y}"])
    j = join_vi([str(y) for y in ys])
    return rng.choice([f"các năm {j}", f"giai đoạn {j}", f"năm {j}", f"trong {len(ys)} năm {j}", f"qua {len(ys)} năm {j}"])


def unit_phrase(unit: str, rng: random.Random) -> str:
    u = rng.choice(UNIT_WORDS[unit])
    return rng.choice([f" (đơn vị {u})", f" theo {u}", f" tính bằng {u}", f" ({u})", f" đơn vị {u}", f" quy ra {u}"])


def ent_phrase(ts: list[str], rng: random.Random, alias_ok: bool = True) -> tuple[str, bool]:
    """Trả `(cụm thực thể, tất_cả_là_tên_gọi)`. Tên gọi giúp model học ánh xạ tên công ty → mã."""
    parts: list[str] = []
    n_alias = 0
    for t in ts:
        if alias_ok and t in TICKER_ALIASES and rng.random() < 0.24:
            parts.append(rng.choice(TICKER_ALIASES[t]))
            n_alias += 1
        else:
            parts.append(t)
    prefix = ""
    r = rng.random()
    if n_alias == 0:
        if len(ts) == 1 and r < 0.3:
            prefix = rng.choice(["mã ", "cổ phiếu ", "công ty ", "doanh nghiệp "])
        elif len(ts) > 1 and r < 0.25:
            prefix = rng.choice(["các mã ", "nhóm mã ", "nhóm "])
    return prefix + join_vi(parts), (n_alias == len(ts) and n_alias > 0)


def finish(q: str, rng: random.Random, question: bool = False) -> str:
    q = q.strip()
    if q.endswith(("?", ".")):
        return q
    if question:
        return q + "?"
    return q + rng.choice([".", "", ""])


# ------------------------------------------------------------------ state & phạm vi
def _pair_years(st: dict[str, Any]) -> tuple[int, int]:
    y1 = int(st["ys"][0])
    y0 = int(st["y0"]) if st.get("y0") is not None else (y1 - 1)
    return y0, y1


def scope_of(st: dict[str, Any]) -> tuple[list[str], list[int], list[str]]:
    op = st["op"]
    if op in ("ratio", "rank_ratio", "delta_pct"):
        ms = list(RATIOS[st["ratio"]]["metrics"])
    else:
        ms = list(st["ms"])
    if op in ("growth", "delta_pct"):
        y0, y1 = _pair_years(st)
        ys = [y0, y1]
    else:
        ys = list(st["ys"])
    return list(st["ts"]), ys, ms


def state_valid(st: dict[str, Any]) -> bool:
    op, ts, ys = st["op"], st["ts"], st["ys"]
    if not ts or len(set(ts)) != len(ts) or not ys:
        return False
    if op == "rank":
        return len(ts) >= 2 and len(ys) == 1 and len(st["ms"]) == 1 and (st.get("topk") is None or 1 <= st["topk"] < len(ts))
    if op == "rank_ratio":
        return len(ts) >= 2 and len(ys) == 1 and st.get("ratio") in RATIOS and (st.get("topk") is None or 1 <= st["topk"] < len(ts))
    if op == "growth":
        if len(ys) != 1 or len(st["ms"]) != 1:
            return False
        y0, y1 = _pair_years(st)
        return 2023 <= y0 < y1 <= 2025
    if op == "delta_pct":
        if len(ys) != 1 or st.get("ratio") not in _DELTA_PCT_MAP:
            return False
        y0, y1 = _pair_years(st)
        return 2023 <= y0 < y1 <= 2025
    if op == "ratio":
        return st.get("ratio") in RATIOS
    return op == "lookup" and bool(st["ms"])


def base_state(**kw: Any) -> dict[str, Any]:
    st = {"op": "lookup", "ts": [], "ys": [], "y0": None, "ms": [], "ratio": None, "unit": "ty_dong", "topk": None, "asc": False}
    st.update(kw)
    return st


# ------------------------------------------------------------------ sinh mã Pandas (đa phong cách tương đương)
def _ren_cols(ms: list[str]) -> tuple[dict[str, str], list[str]]:
    return {m: f"{m}_dong" for m in ms}, [f"{m}_dong" for m in ms]


def code_lookup(ts: list[str], ys: list[int], ms: list[str], style: int = 0) -> str:
    ren, cols = _ren_cols(ms)
    if style == 1 and len(ts) == 1 and len(ys) == 1 and len(ms) == 1:
        return (
            "def solve(df):\n"
            f"    sub = df[(df['ma'] == '{ts[0]}') & (df['nam'] == {ys[0]}) & (df['chi_tieu'] == '{ms[0]}')].copy()\n"
            f"    return sub[['ma', 'nam', 'gia_tri_dong']].rename(columns={{'gia_tri_dong': '{ms[0]}_dong'}}).reset_index(drop=True)"
        )
    if style == 2:
        return (
            "def solve(df):\n"
            f"    sub = df[(df['ma'].isin({list(ts)!r})) & (df['nam'].isin({list(ys)!r})) & (df['chi_tieu'].isin({list(ms)!r}))]\n"
            "    piv = sub.groupby(['ma', 'nam', 'chi_tieu'])['gia_tri_dong'].first().unstack().reset_index()\n"
            f"    return piv.rename(columns={ren!r})[{['ma', 'nam'] + cols!r}].sort_values(['ma', 'nam']).reset_index(drop=True)"
        )
    return (
        "def solve(df):\n"
        f"    sub = df[(df['ma'].isin({list(ts)!r})) & (df['nam'].isin({list(ys)!r})) & (df['chi_tieu'].isin({list(ms)!r}))]\n"
        "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
        f"    return piv.rename(columns={ren!r})[{['ma', 'nam'] + cols!r}].sort_values(['ma', 'nam']).reset_index(drop=True)"
    )


def code_rank(ts: list[str], y: int, m: str, topk: int | None = None, asc: bool = False) -> str:
    lines = [
        "def solve(df):",
        f"    sub = df[(df['ma'].isin({list(ts)!r})) & (df['nam'] == {y}) & (df['chi_tieu'] == '{m}')].copy()",
        f"    sub['hang'] = sub['gia_tri_dong'].rank(method='min', ascending={asc}).astype(int)",
    ]
    if topk is not None:
        lines.append(f"    sub = sub[sub['hang'] <= {topk}]")
    lines.append(
        f"    return sub.sort_values(['hang', 'ma'])[['ma', 'nam', 'gia_tri_dong', 'hang']].rename(columns={{'gia_tri_dong': '{m}_dong'}}).reset_index(drop=True)"
    )
    return "\n".join(lines)


def _ratio_calc_lines(key: str, style: int = 0) -> list[str]:
    r = RATIOS[key]
    return list(r["calc_np"] if style == 1 else r["calc_apply"])


def code_ratio(ts: list[str], ys: list[int], key: str, style: int = 0) -> str:
    r = RATIOS[key]
    need = r["metrics"]
    ren = {m: f"{m}_dong" for m in need}
    calc = "\n    ".join(_ratio_calc_lines(key, style))
    return (
        "def solve(df):\n"
        f"    sub = df[(df['ma'].isin({list(ts)!r})) & (df['nam'].isin({list(ys)!r})) & (df['chi_tieu'].isin({list(need)!r}))]\n"
        "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
        f"    {calc}\n"
        f"    return piv.rename(columns={ren!r})[{list(r['out_cols'])!r}].sort_values(['ma', 'nam']).reset_index(drop=True)"
    )


def code_rank_ratio(ts: list[str], y: int, key: str, topk: int | None, asc: bool, style: int = 0) -> str:
    r = RATIOS[key]
    need = r["metrics"]
    ren = {m: f"{m}_dong" for m in need}
    col = r["col"]
    out_cols = list(r["out_cols"]) + ["hang"]
    lines = [
        "def solve(df):",
        f"    sub = df[(df['ma'].isin({list(ts)!r})) & (df['nam'] == {y}) & (df['chi_tieu'].isin({list(need)!r}))]",
        "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()",
    ]
    for cl in _ratio_calc_lines(key, style):
        lines.append(f"    {cl}")
    lines.extend([
        f"    piv = piv[piv['{col}'].notna()].copy()",
        f"    piv['hang'] = piv['{col}'].rank(method='min', ascending={asc}).astype(int)",
    ])
    if topk is not None:
        lines.append(f"    piv = piv[piv['hang'] <= {topk}]")
    lines.append(f"    return piv.rename(columns={ren!r})[{out_cols!r}].sort_values(['hang', 'ma']).reset_index(drop=True)")
    return "\n".join(lines)


def code_growth(ts: list[str], y1: int, m: str, y0: int | None = None, style: int = 0) -> str:
    yb = y0 if y0 is not None else (y1 - 1)
    if style == 1:
        return (
            "def solve(df):\n"
            f"    sub = df[(df['ma'].isin({list(ts)!r})) & (df['nam'].isin([{yb}, {y1}])) & (df['chi_tieu'] == '{m}')]\n"
            f"    g = sub[sub['nam'] == {yb}][['ma', 'gia_tri_dong']].rename(columns={{'gia_tri_dong': 'gia_tri_goc_dong'}})\n"
            f"    s = sub[sub['nam'] == {y1}][['ma', 'gia_tri_dong']].rename(columns={{'gia_tri_dong': 'gia_tri_sau_dong'}})\n"
            "    mrg = g.merge(s, on='ma', how='inner')\n"
            f"    mrg['nam_goc'] = {yb}\n"
            f"    mrg['nam'] = {y1}\n"
            "    mrg['chenh_lech_dong'] = mrg['gia_tri_sau_dong'] - mrg['gia_tri_goc_dong']\n"
            "    mrg['tang_truong_pct'] = np.where((mrg['gia_tri_goc_dong'].notna()) & (mrg['gia_tri_goc_dong'] > 0), mrg['chenh_lech_dong'] / mrg['gia_tri_goc_dong'] * 100.0, np.nan)\n"
            "    return mrg[['ma', 'nam_goc', 'nam', 'gia_tri_goc_dong', 'gia_tri_sau_dong', 'chenh_lech_dong', 'tang_truong_pct']].sort_values(['ma']).reset_index(drop=True)"
        )
    return (
        "def solve(df):\n"
        f"    sub = df[(df['ma'].isin({list(ts)!r})) & (df['nam'].isin([{yb}, {y1}])) & (df['chi_tieu'] == '{m}')]\n"
        "    piv = sub.pivot(index='ma', columns='nam', values='gia_tri_dong').reset_index()\n"
        f"    piv['nam_goc'] = {yb}\n"
        f"    piv['nam'] = {y1}\n"
        f"    piv['gia_tri_goc_dong'] = piv[{yb}]\n"
        f"    piv['gia_tri_sau_dong'] = piv[{y1}]\n"
        "    piv['chenh_lech_dong'] = piv['gia_tri_sau_dong'] - piv['gia_tri_goc_dong']\n"
        "    piv['tang_truong_pct'] = piv.apply(lambda r: (r['chenh_lech_dong'] / r['gia_tri_goc_dong'] * 100.0) if pd.notna(r['gia_tri_goc_dong']) and r['gia_tri_goc_dong'] > 0 else np.nan, axis=1)\n"
        "    return piv[['ma', 'nam_goc', 'nam', 'gia_tri_goc_dong', 'gia_tri_sau_dong', 'chenh_lech_dong', 'tang_truong_pct']].sort_values(['ma']).reset_index(drop=True)"
    )


def code_delta_pct(ts: list[str], y0: int, y1: int, key: str, style: int = 0) -> str:
    r_key, cg, cs, cd = _DELTA_PCT_MAP[key]
    r = RATIOS[r_key]
    need = r["metrics"]
    col = r["col"]
    lines = [
        "def solve(df):",
        f"    sub = df[(df['ma'].isin({list(ts)!r})) & (df['nam'].isin([{y0}, {y1}])) & (df['chi_tieu'].isin({list(need)!r}))]",
        "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()",
    ]
    for cl in _ratio_calc_lines(r_key, style):
        lines.append(f"    {cl}")
    lines.extend([
        f"    g = piv[piv['nam'] == {y0}][['ma', '{col}']].rename(columns={{'{col}': '{cg}'}})",
        f"    s = piv[piv['nam'] == {y1}][['ma', '{col}']].rename(columns={{'{col}': '{cs}'}})",
        "    m = g.merge(s, on='ma', how='inner')",
        f"    m['nam_goc'] = {y0}",
        f"    m['nam'] = {y1}",
        f"    m['{cd}'] = m['{cs}'] - m['{cg}']",
        f"    return m[['ma', 'nam_goc', 'nam', '{cg}', '{cs}', '{cd}']].sort_values(['ma']).reset_index(drop=True)",
    ])
    return "\n".join(lines)


def code_lookup_plus_ratio(ts: list[str], ys: list[int], ms: list[str], key: str, style: int = 0) -> str:
    """Câu ghép: tra cứu chỉ tiêu + 1 tỷ số trong CÙNG một bảng kết quả."""
    r = RATIOS[key]
    need = list(dict.fromkeys(list(ms) + list(r["metrics"])))
    ren = {m: f"{m}_dong" for m in need}
    extra_calc_cols = [c for c in r["out_cols"] if c not in ("ma", "nam") and not c.endswith("_dong") or c in ("ebit_dong", "ebitda_dong", "tong_no_vay_dong", "no_vay_rong_dong", "dong_tien_tu_do_dong", "von_luu_dong_rong_dong")]
    cols = ["ma", "nam"] + [f"{m}_dong" for m in ms] + [c for c in extra_calc_cols if c not in [f"{m}_dong" for m in ms]]
    calc = "\n    ".join(_ratio_calc_lines(key, style))
    return (
        "def solve(df):\n"
        f"    sub = df[(df['ma'].isin({list(ts)!r})) & (df['nam'].isin({list(ys)!r})) & (df['chi_tieu'].isin({need!r}))]\n"
        "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
        f"    {calc}\n"
        f"    return piv.rename(columns={ren!r})[{cols!r}].sort_values(['ma', 'nam']).reset_index(drop=True)"
    )


def code_dual_ratios(ts: list[str], ys: list[int], key1: str, key2: str, style: int = 0) -> str:
    """Câu ghép: tính đồng thời 2 tỷ số trong CÙNG một bảng."""
    r1, r2 = RATIOS[key1], RATIOS[key2]
    need = list(dict.fromkeys(list(r1["metrics"]) + list(r2["metrics"])))
    lines = [
        "def solve(df):",
        f"    sub = df[(df['ma'].isin({list(ts)!r})) & (df['nam'].isin({list(ys)!r})) & (df['chi_tieu'].isin({need!r}))]",
        "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()",
    ]
    seen_assign: set[str] = set()
    for cl in _ratio_calc_lines(key1, style) + _ratio_calc_lines(key2, style):
        lhs = cl.split("=", 1)[0].strip()
        if lhs not in seen_assign:
            seen_assign.add(lhs)
            lines.append(f"    {cl}")
    out_cols = list(dict.fromkeys(["ma", "nam", r1["col"], r2["col"]]))
    lines.append(f"    return piv[{out_cols!r}].sort_values(['ma', 'nam']).reset_index(drop=True)")
    return "\n".join(lines)


def code_cross_ticker_year(A: str, y1: int, B: str, y2: int, m: str) -> str:
    """Câu ghép cặp chéo mã/năm (vd: 'HTK của MWG 2025, còn DGW 2024 thì sao?')."""
    return (
        "def solve(df):\n"
        f"    mask_a = (df['ma'] == '{A}') & (df['nam'] == {y1})\n"
        f"    mask_b = (df['ma'] == '{B}') & (df['nam'] == {y2})\n"
        f"    sub = df[(mask_a | mask_b) & (df['chi_tieu'] == '{m}')].copy()\n"
        f"    return sub[['ma', 'nam', 'gia_tri_dong']].rename(columns={{'gia_tri_dong': '{m}_dong'}}).sort_values(['ma', 'nam']).reset_index(drop=True)"
    )


def state_code(st: dict[str, Any], style: int = 0) -> str:
    op = st["op"]
    if op == "lookup":
        return code_lookup(st["ts"], st["ys"], st["ms"], style % 3)
    if op == "rank":
        return code_rank(st["ts"], st["ys"][0], st["ms"][0], st.get("topk"), bool(st.get("asc")))
    if op == "ratio":
        return code_ratio(st["ts"], st["ys"], st["ratio"], style % 2)
    if op == "rank_ratio":
        return code_rank_ratio(st["ts"], st["ys"][0], st["ratio"], st.get("topk"), bool(st.get("asc")), style % 2)
    if op == "growth":
        y0, y1 = _pair_years(st)
        return code_growth(st["ts"], y1, st["ms"][0], y0, style % 2)
    if op == "delta_pct":
        y0, y1 = _pair_years(st)
        return code_delta_pct(st["ts"], y0, y1, st["ratio"], style % 2)
    raise ValueError(f"op không hỗ trợ: {op}")


# ------------------------------------------------------------------ câu hỏi chuẩn hóa (rewrite) — tất định
def canon(st: dict[str, Any]) -> str:
    op, ts, ys = st["op"], st["ts"], sorted(st["ys"])
    unit = UNIT_CANON[st["unit"]]
    e = join_vi(ts)
    yrs = join_vi([str(y) for y in ys])
    hi = "thấp nhất" if st.get("asc") else "cao nhất"
    order = "từ thấp lên cao" if st.get("asc") else "từ cao xuống thấp"
    if op == "lookup":
        return f"Cho biết {join_vi([METRIC_PHRASES[m][0] for m in st['ms']])} của {e} trong năm {yrs} (theo {unit})."
    if op == "rank":
        lbl = METRIC_PHRASES[st["ms"][0]][0]
        if st.get("topk"):
            return f"Lấy {st['topk']} mã có {lbl} {hi} trong {e} năm {ys[0]} (theo {unit})."
        return f"Xếp hạng {e} theo {lbl} năm {ys[0]} {order} (theo {unit})."
    if op == "ratio":
        return f"Tính {RATIOS[st['ratio']]['vi'][0]} của {e} trong năm {yrs}."
    if op == "rank_ratio":
        lbl = RATIOS[st["ratio"]]["vi"][0]
        if st.get("topk"):
            return f"Lấy {st['topk']} mã có {lbl} {hi} trong {e} năm {ys[0]}."
        return f"Xếp hạng {e} theo {lbl} năm {ys[0]} {order}."
    if op == "growth":
        y0, y1 = _pair_years(st)
        lbl = METRIC_PHRASES[st["ms"][0]][0]
        return f"Tính tăng trưởng {lbl} của {e} năm {y1} so với năm {y0} (theo {unit})."
    if op == "delta_pct":
        y0, y1 = _pair_years(st)
        lbl = RATIOS[st["ratio"]]["vi"][0]
        return f"Tính mức thay đổi {lbl} (điểm phần trăm) của {e} năm {y1} so với năm {y0}."
    raise ValueError(op)


# ------------------------------------------------------------------ câu hỏi tự nhiên lượt đầu
def render_question(
    st: dict[str, Any],
    rng: random.Random,
    *,
    label_mode: str = "formal",
    alias_ok: bool = True,
    holdout: bool = False,
    mention_unit: float = 0.3,
) -> tuple[str, list[str]]:
    """Sinh câu hỏi tự nhiên từ state. Trả `(câu_hỏi, mã_đang_chọn_trên_UI)`."""
    op = st["op"]
    opener_pool = HOLDOUT_OPEN if holdout else LOOKUP_OPEN
    o = rng.choice(opener_pool)
    t = rng.choice(TAILS)
    E, all_alias = ent_phrase(st["ts"], rng, alias_ok)
    Y = year_phrase(st["ys"], rng)
    need_unit = st["unit"] != "ty_dong" or rng.random() < mention_unit
    U = unit_phrase(st["unit"], rng) if need_unit and op in ("lookup", "rank", "growth") else ""
    hi = "thấp nhất" if st.get("asc") else "cao nhất"
    topk = st.get("topk")

    if op == "lookup":
        M = join_vi([metric_label(m, label_mode, rng) for m in st["ms"]])
        p = rng.randrange(6)
        if p == 0:
            q = f"{o} {M} của {E} {Y}{U}{t}"
        elif p == 1:
            q = f"{E} {Y}: {M}{U}{t}"
        elif p == 2:
            q = f"{M} {E} {Y}{U}{t}"
        elif p == 3:
            q = finish(f"{M} của {E} {Y} là bao nhiêu{U}", rng, True)
        elif p == 4:
            q = finish(f"{E} {Y} đạt {M} bao nhiêu{U}", rng, True)
        else:
            q = f"Số liệu {M} của {E} {Y}{U}{t}"
    elif op == "rank":
        M = metric_label(st["ms"][0], label_mode, rng)
        order = "tăng dần" if st.get("asc") else "giảm dần"
        if topk == 1:
            q = rng.choice([f"Mã nào có {M} {hi} trong {E} {Y}?", f"Trong {E}, {Y} ai có {M} {hi}?", f"{o} mã có {M} {hi} giữa {E} {Y}"])
        elif topk:
            q = rng.choice([
                f"Top {topk} mã có {M} {hi} {Y} trong {E}{U}",
                f"Lấy {topk} mã có {M} {hi} trong {E} {Y}{U}",
                f"{o} {topk} mã dẫn đầu về {M} {Y} ({E})" if not st.get("asc") else f"{o} {topk} mã thấp nhất về {M} {Y} ({E})",
            ])
        else:
            q = rng.choice([f"Xếp hạng {E} theo {M} {Y}{U}{t}", f"Sắp xếp {E} theo {M} {order} {Y}{U}", f"{o} bảng xếp hạng {M} {Y} của {E}{U}"])
    elif op == "ratio":
        L = ratio_label(st["ratio"], label_mode, rng)
        p = rng.randrange(5)
        if p == 0:
            q = f"Tính {L} của {E} {Y}{t}"
        elif p == 1:
            q = finish(f"{L} của {E} {Y} là bao nhiêu", rng, True)
        elif p == 2:
            q = f"{o} {L} {E} {Y}{t}"
        elif p == 3:
            q = finish(f"{E} {Y}: {L} bao nhiêu", rng, True)
        else:
            q = finish(f"Chỉ số {L} của {E} {Y} đạt mức nào", rng, True)
    elif op == "rank_ratio":
        L = ratio_label(st["ratio"], label_mode, rng)
        if topk == 1:
            q = rng.choice([f"Mã nào có {L} {hi} trong {E} {Y}?", f"{o} mã có {L} {hi} giữa {E} {Y}", f"Giữa {E} năm {st['ys'][0]}, bên nào có {L} {hi}?"])
        elif topk:
            q = rng.choice([f"Top {topk} mã có {L} {hi} {Y} trong {E}", f"Lấy {topk} doanh nghiệp {L} {hi} {Y} ({E})"])
        else:
            q = rng.choice([f"Xếp hạng {E} theo {L} {Y}{t}", f"Sắp xếp {E} theo {L} {'tăng dần' if st.get('asc') else 'giảm dần'} {Y}"])
    elif op == "growth":
        M = metric_label(st["ms"][0], label_mode, rng)
        y0, y1 = _pair_years(st)
        p = rng.randrange(5)
        if p == 0:
            q = f"Tính tăng trưởng {M} của {E} {y1} so với {y0}{U}{t}"
        elif p == 1:
            q = finish(f"{M} của {E} tăng hay giảm bao nhiêu % trong {y1} so với {y0}", rng, True)
        elif p == 2:
            q = f"Tốc độ tăng trưởng {M} {E} từ {y0} đến {y1}{U}{t}"
        elif p == 3:
            q = finish(f"So với năm {y0}, {M} của {E} năm {y1} thay đổi bao nhiêu phần trăm", rng, True)
        else:
            q = finish(f"Mức biến động {M} của {E} giữa năm {y0} và năm {y1}{U}", rng, False)
    elif op == "delta_pct":
        L = ratio_label(st["ratio"], label_mode, rng)
        y0, y1 = _pair_years(st)
        p = rng.randrange(3)
        if p == 0:
            q = f"Tính mức thay đổi {L} (điểm phần trăm) của {E} năm {y1} so với {y0}{t}"
        elif p == 1:
            q = finish(f"{L} của {E} tăng hay giảm bao nhiêu đpt từ {y0} lên {y1}", rng, True)
        else:
            q = finish(f"So sánh chênh lệch điểm phần trăm của {L} ({E}) giữa {y0} và {y1}", rng, True)
    else:
        raise ValueError(op)

    q = re.sub(r"\s+", " ", q).strip()
    selected = [] if (all_alias and rng.random() < 0.5) else list(st["ts"])
    return q, selected


# ------------------------------------------------------------------ nhiễu ngôn ngữ (robustness)
def _swap_typo(word: str, rng: random.Random) -> str:
    if len(word) < 5:
        return word
    i = rng.randrange(1, len(word) - 2)
    return word[:i] + word[i + 1] + word[i] + word[i + 2:]


def add_noise(q: str, rng: random.Random, mode: str, protected: set[str]) -> str:
    """`mode` ∈ no_accent | lower | typo | telegram. `protected`: mã/năm/số không được làm hỏng."""
    if mode == "no_accent":
        return remove_accents(q).lower()
    if mode == "lower":
        return q.lower()
    if mode == "typo":
        words = q.split()
        cand = [i for i, w in enumerate(words) if len(w) >= 5 and w.strip(".,?:()") not in protected and not any(c.isdigit() for c in w)]
        if not cand:
            return q
        i = rng.choice(cand)
        words[i] = _swap_typo(words[i], rng)
        return " ".join(words)
    if mode == "telegram":
        return re.sub(r"[.,?:()]", " ", remove_accents(q).lower()).replace("  ", " ").strip()
    return q


# ------------------------------------------------------------------ khởi tạo state ngẫu nhiên
def _weighted(rng: random.Random, pairs: list[tuple[Any, float]]) -> Any:
    tot = sum(w for _, w in pairs)
    r = rng.random() * tot
    acc = 0.0
    for v, w in pairs:
        acc += w
        if r <= acc:
            return v
    return pairs[-1][0]


def random_unit(rng: random.Random) -> str:
    return _weighted(rng, [("ty_dong", 0.78), ("trieu_dong", 0.14), ("dong", 0.08)])


def random_state(
    rng: random.Random,
    tickers: list[str],
    metrics: list[str],
    ratio_keys: list[str],
    *,
    ops: list[tuple[str, float]] | None = None,
) -> dict[str, Any]:
    ops = ops or [("lookup", 0.34), ("rank", 0.18), ("ratio", 0.24), ("growth", 0.10), ("delta_pct", 0.06), ("rank_ratio", 0.08)]
    delta_keys = [k for k in _DELTA_PCT_MAP if k in ratio_keys]
    for _ in range(80):
        op = _weighted(rng, ops)
        unit = random_unit(rng)
        if op == "lookup":
            k = _weighted(rng, [(1, 0.52), (2, 0.26), (3, 0.12), (4, 0.10)])
            ny = _weighted(rng, [(1, 0.58), (2, 0.20), (3, 0.22)])
            nm = _weighted(rng, [(1, 0.56), (2, 0.30), (3, 0.14)])
            st = base_state(op="lookup", ts=rng.sample(tickers, k), ys=sorted(rng.sample([2023, 2024, 2025], ny)), ms=rng.sample(metrics, nm), unit=unit)
        elif op == "rank":
            k = rng.randint(2, min(len(tickers), 10))
            if k > 6 and rng.random() < 0.5:
                k = len(tickers)
            topk = _weighted(rng, [(None, 0.48), (1, 0.20), (2, 0.16), (3, 0.16)])
            if topk is not None and topk >= k:
                topk = None
            st = base_state(op="rank", ts=rng.sample(tickers, k), ys=[rng.choice([2023, 2024, 2025])], ms=[rng.choice(metrics)], unit=unit, topk=topk, asc=rng.random() < 0.25)
        elif op == "ratio":
            k = _weighted(rng, [(1, 0.50), (2, 0.24), (3, 0.14), (4, 0.12)])
            ny = _weighted(rng, [(1, 0.62), (2, 0.20), (3, 0.18)])
            st = base_state(op="ratio", ts=rng.sample(tickers, k), ys=sorted(rng.sample([2023, 2024, 2025], ny)), ratio=rng.choice(ratio_keys), unit=unit)
        elif op == "growth":
            k = _weighted(rng, [(1, 0.55), (2, 0.25), (3, 0.10), (4, 0.10)])
            y0, y1 = _weighted(rng, [((2023, 2024), 0.35), ((2024, 2025), 0.40), ((2023, 2025), 0.25)])
            st = base_state(op="growth", ts=rng.sample(tickers, k), ys=[y1], y0=y0, ms=[rng.choice(metrics)], unit=unit)
        elif op == "delta_pct":
            if not delta_keys:
                continue
            k = _weighted(rng, [(1, 0.55), (2, 0.25), (4, 0.20)])
            y0, y1 = _weighted(rng, [((2023, 2024), 0.35), ((2024, 2025), 0.45), ((2023, 2025), 0.20)])
            st = base_state(op="delta_pct", ts=rng.sample(tickers, k), ys=[y1], y0=y0, ratio=rng.choice(delta_keys), unit=unit)
        else:
            k = rng.randint(2, min(len(tickers), 10))
            if k > 6 and rng.random() < 0.5:
                k = len(tickers)
            topk = _weighted(rng, [(None, 0.52), (1, 0.22), (2, 0.12), (3, 0.14)])
            if topk is not None and topk >= k:
                topk = None
            st = base_state(op="rank_ratio", ts=rng.sample(tickers, k), ys=[rng.choice([2023, 2024, 2025])], ratio=rng.choice(ratio_keys), unit=unit, topk=topk, asc=rng.random() < 0.25)
        if state_valid(st):
            return st
    raise RuntimeError("Không sinh được state hợp lệ.")


def ratio_value(df, t: str, y: int, key: str) -> float | None:
    r = RATIOS[key]
    sub = df[(df["ma"] == t) & (df["nam"] == y) & (df["chi_tieu"].isin(r["metrics"]))]
    d = {row.chi_tieu: float(row.gia_tri_dong) for row in sub.itertuples()}
    return r["eval_fn"](d)
