"""Biểu đồ SVG động tất định (100% offline, 0% NLG Hallucination — Upgrade E).

Dựng trực tiếp từ bảng kết quả đã kiểm chứng trong AST Sandbox (`ket_qua["bang"]`),
không gọi LLM, không dùng JS/CDN/matplotlib runtime, chống XSS tuyệt đối qua `html.escape`.

4 loại biểu đồ hỗ trợ:
1. `stacked_bar_100`: Cơ cấu nguồn vốn (Nợ phải trả vs Vốn chủ sở hữu, 100%).
2. `line_multi`: Xu hướng nhiều năm (`>= 2` năm khác nhau, `1..6` mã).
3. `scatter_quadrant`: Phân tán 4 góc phần tư (`>= 3` mã, 2 chỉ tiêu khác loại/thang đo).
4. `bar_grouped`: Cột nhóm so sánh đa mã hoặc trước/sau 2 năm (hỗ trợ giá trị âm).
"""

from __future__ import annotations

from html import escape
import math
import statistics
from typing import Any

from .loi_nhan_xet import DON_VI_CHIA, NHAN_COT_NHAN_XET, TEN_CHI_TIEU, dinh_dang_so, lay_don_vi_hien_thi


_PALETTE = (
    "#005B2E",  # FinSight Green
    "#1D4ED8",  # Cobalt Blue
    "#D97706",  # Amber
    "#0F766E",  # Teal
    "#7C3AED",  # Violet
    "#B91C1C",  # Crimson
)

_META_KEYS = frozenset({"ma", "ma_ck", "nam", "nam_goc", "hang", "chi_tieu", "pham_vi", "ma_nguon"})


def _e(val: Any) -> str:
    return escape(str(val), quote=True)


def _la_so_huu_han(val: Any) -> bool:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return False
    return math.isfinite(float(val))


def _chuan_cot_so(col: str) -> str:
    for suffix in ("_pct_dong", "_diem_pct_dong", "_lan_dong"):
        if col.endswith(suffix):
            return col[:-5]
    return col


def _nhom_don_vi_cot(col: str) -> str:
    ck = _chuan_cot_so(col)
    if ck.endswith("_diem_pct"):
        return "diem_pct"
    if ck.endswith("_pct"):
        return "pct"
    if ck.endswith("_lan"):
        return "lan"
    if ck.endswith("_dong") or ck in TEN_CHI_TIEU or ck == "gia_tri_dong":
        return "dong"
    return "so"


def _nhan_cot(col: str, don_vi_nhan: str) -> str:
    ck = _chuan_cot_so(col)
    if ck == "gia_tri_dong":
        return f"Giá trị ({don_vi_nhan})"
    if ck in NHAN_COT_NHAN_XET:
        base = NHAN_COT_NHAN_XET[ck]
    elif ck in TEN_CHI_TIEU:
        base = TEN_CHI_TIEU[ck]
    elif ck.endswith("_dong") and ck[:-5] in TEN_CHI_TIEU:
        base = TEN_CHI_TIEU[ck[:-5]]
    else:
        base = ck.replace("_", " ").capitalize()
    nhom = _nhom_don_vi_cot(ck)
    if nhom == "dong":
        return f"{base} ({don_vi_nhan})"
    if nhom == "pct":
        return f"{base} (%)"
    if nhom == "diem_pct":
        return f"{base} (đpt)"
    if nhom == "lan":
        return f"{base} (lần)"
    return base


def _quy_doi_gia_tri(col: str, val: float, don_vi: str) -> float:
    if _nhom_don_vi_cot(col) == "dong":
        he_so = float(DON_VI_CHIA.get(don_vi, DON_VI_CHIA["ty_dong"])[0])
        return float(val) / he_so
    return float(val)


def _don_vi_ngan(col: str, don_vi: str) -> str:
    nhom = _nhom_don_vi_cot(col)
    if nhom == "dong":
        return DON_VI_CHIA.get(don_vi, DON_VI_CHIA["ty_dong"])[1]
    if nhom == "pct":
        return "%"
    if nhom == "diem_pct":
        return "đpt"
    if nhom == "lan":
        return "lần"
    return ""


def _nhan_gia_tri_ngan(v: float, don_vi_ngan: str) -> str:
    if abs(v) >= 1000:
        s = dinh_dang_so(v, so_chu_so=0)
    elif abs(v) >= 100:
        s = dinh_dang_so(v, so_chu_so=1)
    else:
        s = dinh_dang_so(v, so_chu_so=2)
    return f"{s}{('%' if don_vi_ngan == '%' else (' ' + don_vi_ngan if don_vi_ngan else ''))}"


def _cac_cot_so(bang: list[dict[str, Any]]) -> list[str]:
    cols: list[str] = []
    for row in bang:
        if not isinstance(row, dict):
            continue
        for k, v in row.items():
            if k in _META_KEYS or k in cols:
                continue
            if _la_so_huu_han(v):
                cols.append(k)
    return cols


def _tim_cot_cap_no_vcsh(bang: list[dict[str, Any]]) -> tuple[str, str] | None:
    keys = set().union(*(r.keys() for r in bang if isinstance(r, dict)))
    no_col = next((c for c in ("no_phai_tra_dong", "no_phai_tra") if c in keys), None)
    vcsh_col = next((c for c in ("von_chu_so_huu_dong", "von_chu_so_huu") if c in keys), None)
    if not no_col or not vcsh_col:
        return None
    hop_le = 0
    for r in bang:
        if not isinstance(r, dict):
            continue
        a, b = r.get(no_col), r.get(vcsh_col)
        if _la_so_huu_han(a) and _la_so_huu_han(b) and float(a) >= 0 and float(b) >= 0 and (float(a) + float(b)) > 0:
            hop_le += 1
        else:
            return None
    return (no_col, vcsh_col) if hop_le >= 1 else None


def goi_y_bieu_do(ket_qua: dict[str, Any], cau_hoi: str = "") -> dict[str, Any] | None:
    """Chọn loại biểu đồ tối ưu tất định từ `ket_qua['bang']`, trả `None` nếu không nên vẽ."""
    if not isinstance(ket_qua, dict):
        return None
    if ket_qua.get("trang_thai") not in {"tra_loi", "thieu_du_lieu"}:
        return None
    bang = [r for r in (ket_qua.get("bang") or []) if isinstance(r, dict)]
    if not bang:
        return None

    don_vi = lay_don_vi_hien_thi(ket_qua)
    don_vi_nhan = DON_VI_CHIA.get(don_vi, DON_VI_CHIA["ty_dong"])[1]
    q_low = (cau_hoi or "").lower()
    muon_scatter = any(kw in q_low for kw in ("tương quan", "tuong quan", "phân tán", "phan tan", "scatter"))

    num_cols = _cac_cot_so(bang)
    if not num_cols:
        return None

    cac_ma = list(dict.fromkeys(
        str(r.get("ma") or r.get("ma_ck")).strip().upper()
        for r in bang
        if (r.get("ma") or r.get("ma_ck"))
    ))
    cac_nam = sorted({
        int(r["nam"])
        for r in bang
        if isinstance(r.get("nam"), int) and not isinstance(r.get("nam"), bool)
    })

    # 1. Cơ cấu nguồn vốn 100% (Nợ phải trả + VCSH)
    cap_no_vcsh = _tim_cot_cap_no_vcsh(bang)
    if cap_no_vcsh and len(cac_nam) <= 1 and len(bang) >= 1 and not muon_scatter:
        no_col, vcsh_col = cap_no_vcsh
        nam_txt = f" ({cac_nam[0]})" if len(cac_nam) == 1 else ""
        return {
            "loai": "stacked_bar_100",
            "tieu_de": f"Cơ cấu nguồn vốn: Nợ phải trả & Vốn chủ sở hữu{nam_txt}",
            "don_vi": don_vi,
            "don_vi_nhan": "%",
            "cot_no": no_col,
            "cot_vcsh": vcsh_col,
            "rows": bang,
        }

    # 2. Xu hướng nhiều năm (multi-series line chart)
    if len(cac_nam) >= 2 and 1 <= max(len(cac_ma), 1) <= 6 and not any(r.get("nam_goc") is not None for r in bang):
        primary_col = num_cols[0]
        # Bỏ các cột phụ kiểu chenh_lech/hang nếu còn cột chỉ tiêu chính
        for c in num_cols:
            if c not in {"chenh_lech_dong", "chenh_trung_binh_dong"}:
                primary_col = c
                break
        if len(bang) >= 2:
            return {
                "loai": "line_multi",
                "tieu_de": f"Diễn biến {_nhan_cot(primary_col, don_vi_nhan)} ({cac_nam[0]}–{cac_nam[-1]})",
                "don_vi": don_vi,
                "don_vi_nhan": _don_vi_ngan(primary_col, don_vi),
                "cot_gia_tri": primary_col,
                "cac_nam": cac_nam,
                "cac_ma": cac_ma or ["Doanh nghiệp"],
                "rows": bang,
            }

    # 3. Phân tán 4 góc phần tư (2D scatter)
    if len(bang) >= 3 and len(cac_ma) >= 3 and len(num_cols) >= 2:
        c_x, c_y = num_cols[0], num_cols[1]
        khac_nhom = _nhom_don_vi_cot(c_x) != _nhom_don_vi_cot(c_y)
        cap_dinh_tinh = {
            "loi_nhuan_sau_thue_dong", "tien_thuan_hdkd_dong",
            "roe_pct", "no_tren_vcsh_lan", "roa_pct",
            "bien_lai_gop_pct", "doanh_thu_thuan_dong",
        }
        la_cap_tuong_quan = ({_chuan_cot_so(c_x), _chuan_cot_so(c_y)} <= cap_dinh_tinh) and (
            muon_scatter or khac_nhom or {"loi_nhuan_sau_thue_dong", "tien_thuan_hdkd_dong"} == {_chuan_cot_so(c_x), _chuan_cot_so(c_y)}
        )
        if la_cap_tuong_quan:
            nam_txt = f" ({cac_nam[0]})" if len(cac_nam) == 1 else ""
            return {
                "loai": "scatter_quadrant",
                "tieu_de": f"{_nhan_cot(c_x, don_vi_nhan)} vs {_nhan_cot(c_y, don_vi_nhan)}{nam_txt}",
                "don_vi": don_vi,
                "don_vi_nhan": f"{_don_vi_ngan(c_x, don_vi)} / {_don_vi_ngan(c_y, don_vi)}",
                "cot_x": c_x,
                "cot_y": c_y,
                "rows": bang,
            }

    # 4a. Trước / sau 2 năm trên cùng 1 hàng (tang_truong, doanh_thu_tang_bien_giam)
    keys_all = set().union(*(r.keys() for r in bang))
    if "gia_tri_goc_dong" in keys_all and "gia_tri_sau_dong" in keys_all:
        nam_goc = bang[0].get("nam_goc", "Gốc")
        nam_sau = bang[0].get("nam", "Sau")
        return {
            "loai": "bar_grouped",
            "tieu_de": f"So sánh kỳ {nam_goc} và {nam_sau} ({don_vi_nhan})",
            "don_vi": don_vi,
            "don_vi_nhan": don_vi_nhan,
            "series": [
                {"col": "gia_tri_goc_dong", "label": f"Năm {nam_goc}"},
                {"col": "gia_tri_sau_dong", "label": f"Năm {nam_sau}"},
            ],
            "rows": bang,
            "mode_pair": True,
        }
    if "bien_goc_pct" in keys_all and "bien_sau_pct" in keys_all:
        nam_goc = bang[0].get("nam_goc", "Gốc")
        nam_sau = bang[0].get("nam", "Sau")
        return {
            "loai": "bar_grouped",
            "tieu_de": f"Biên lãi gộp kỳ {nam_goc} và {nam_sau} (%)",
            "don_vi": don_vi,
            "don_vi_nhan": "%",
            "series": [
                {"col": "bien_goc_pct", "label": f"Năm {nam_goc}"},
                {"col": "bien_sau_pct", "label": f"Năm {nam_sau}"},
            ],
            "rows": bang,
            "mode_pair": True,
        }

    # 4b. Cột nhóm cho >= 2 dòng (đa mã cùng năm hoặc cặp chéo mã/năm Q4)
    if len(bang) >= 2:
        # Ưu tiên tối đa 3 cột cùng thang đo (bỏ chenh_lech_dong đơn lẻ lặp lại)
        cand = [c for c in num_cols if c not in {"chenh_lech_dong", "chenh_trung_binh_dong"}] or num_cols[:1]
        nhom_chinh = _nhom_don_vi_cot(cand[0])
        cung_nhom = [c for c in cand if _nhom_don_vi_cot(c) == nhom_chinh][:3]
        if not cung_nhom:
            cung_nhom = cand[:1]
        nam_txt = f" ({cac_nam[0]})" if len(cac_nam) == 1 else ""
        tieu_de = (
            f"{_nhan_cot(cung_nhom[0], don_vi_nhan)}{nam_txt}"
            if len(cung_nhom) == 1
            else f"So sánh {' · '.join(_nhan_cot(c, don_vi_nhan) for c in cung_nhom)}{nam_txt}"
        )
        return {
            "loai": "bar_grouped",
            "tieu_de": tieu_de,
            "don_vi": don_vi,
            "don_vi_nhan": _don_vi_ngan(cung_nhom[0], don_vi),
            "series": [{"col": c, "label": _nhan_cot(c, don_vi_nhan)} for c in cung_nhom],
            "rows": bang,
            "mode_pair": False,
        }

    # Tra cứu 1 giá trị đơn lẻ -> không vẽ biểu đồ thừa
    return None


def _row_label(row: dict[str, Any], multi_year: bool = False) -> str:
    ma = str(row.get("ma") or row.get("ma_ck") or "").strip().upper()
    nam = row.get("nam")
    if ma and multi_year and nam is not None:
        return f"{ma} ({nam})"
    if ma:
        return ma
    if nam is not None:
        return str(nam)
    return "Mục"


def _svg_shell(w: int, h: int, title: str, body: str) -> str:
    caption = "Dựng tự động 100% từ bảng kết quả AST Sandbox (0% NLG Hallucination)"
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" '
        f'width="100%" role="img" aria-label="{_e(title)}" '
        f'style="font-family: Arial, Helvetica, sans-serif; background:#ffffff; border-radius:8px;">'
        f'<title>{_e(title)}</title>'
        f'<rect x="0" y="0" width="{w}" height="{h}" fill="#ffffff"/>'
        f'<text x="20" y="28" font-size="14" font-weight="700" fill="#172b3a">{_e(title)}</text>'
        f'{body}'
        f'<text x="{w - 20}" y="{h - 10}" font-size="10" fill="#64748b" text-anchor="end">{_e(caption)}</text>'
        f'</svg>'
    )


def _render_stacked_100(spec: dict[str, Any]) -> tuple[str, int]:
    w, h = 740, 350
    ml, mr, mt, mb = 64, 24, 62, 66
    pw, ph = w - ml - mr, h - mt - mb
    rows = spec["rows"]
    no_col, vcsh_col = spec["cot_no"], spec["cot_vcsh"]
    multi_y = len({r.get("nam") for r in rows if r.get("nam") is not None}) > 1
    parts: list[str] = []

    # Legend
    parts.append(f'<rect x="{ml}" y="40" width="12" height="12" rx="2" fill="{_PALETTE[1]}"/>')
    parts.append(f'<text x="{ml + 17}" y="50" font-size="11" fill="#334155">Nợ phải trả (%)</text>')
    parts.append(f'<rect x="{ml + 128}" y="40" width="12" height="12" rx="2" fill="{_PALETTE[0]}"/>')
    parts.append(f'<text x="{ml + 145}" y="50" font-size="11" fill="#334155">Vốn chủ sở hữu (%)</text>')

    for pct in (0, 25, 50, 75, 100):
        y = mt + ph - (pct / 100.0) * ph
        parts.append(f'<line x1="{ml}" y1="{y:.1f}" x2="{ml + pw}" y2="{y:.1f}" stroke="#e2e8f0" stroke-width="1"/>')
        parts.append(f'<text x="{ml - 8}" y="{y + 4:.1f}" font-size="10.5" fill="#64748b" text-anchor="end">{pct}%</text>')

    n = len(rows)
    slot = pw / max(n, 1)
    bw = min(68.0, slot * 0.56)
    for i, r in enumerate(rows):
        no_v = float(r[no_col])
        vcsh_v = float(r[vcsh_col])
        tong = no_v + vcsh_v
        no_pct = (no_v / tong) * 100.0
        vcsh_pct = (vcsh_v / tong) * 100.0
        cx = ml + i * slot + slot / 2.0
        x = cx - bw / 2.0
        h_vcsh = (vcsh_pct / 100.0) * ph
        h_no = (no_pct / 100.0) * ph
        y_vcsh = mt + ph - h_vcsh
        y_no = y_vcsh - h_no

        parts.append(f'<rect x="{x:.1f}" y="{y_vcsh:.1f}" width="{bw:.1f}" height="{h_vcsh:.1f}" fill="{_PALETTE[0]}"/>')
        parts.append(f'<rect x="{x:.1f}" y="{y_no:.1f}" width="{bw:.1f}" height="{h_no:.1f}" fill="{_PALETTE[1]}"/>')
        if h_vcsh >= 18:
            parts.append(f'<text x="{cx:.1f}" y="{y_vcsh + h_vcsh / 2 + 4:.1f}" font-size="10.5" font-weight="600" fill="#ffffff" text-anchor="middle">{_e(dinh_dang_so(vcsh_pct, 1))}%</text>')
        if h_no >= 18:
            parts.append(f'<text x="{cx:.1f}" y="{y_no + h_no / 2 + 4:.1f}" font-size="10.5" font-weight="600" fill="#ffffff" text-anchor="middle">{_e(dinh_dang_so(no_pct, 1))}%</text>')
        parts.append(f'<text x="{cx:.1f}" y="{mt + ph + 20}" font-size="11.5" font-weight="600" fill="#1e293b" text-anchor="middle">{_e(_row_label(r, multi_y))}</text>')

    return _svg_shell(w, h, spec["tieu_de"], "".join(parts)), n * 2


def _render_bar_grouped(spec: dict[str, Any]) -> tuple[str, int]:
    w, h = 740, 360
    ml, mr, mt, mb = 74, 24, 62, 72
    pw, ph = w - ml - mr, h - mt - mb
    rows = spec["rows"]
    series = spec["series"]
    don_vi = spec["don_vi"]
    don_vi_ngan = spec["don_vi_nhan"]
    multi_y = len({r.get("nam") for r in rows if r.get("nam") is not None}) > 1

    vals: list[float] = []
    for r in rows:
        for s in series:
            raw = r.get(s["col"])
            if _la_so_huu_han(raw):
                vals.append(_quy_doi_gia_tri(s["col"], float(raw), don_vi))
    if not vals:
        vals = [0.0]

    v_min = min(0.0, min(vals))
    v_max = max(0.0, max(vals))
    if v_max == v_min:
        v_max = v_min + 1.0
    pad_top = (v_max - v_min) * 0.16
    pad_bot = (v_max - v_min) * (0.14 if v_min < 0 else 0.0)
    y_lo = v_min - pad_bot
    y_hi = v_max + pad_top
    span = y_hi - y_lo

    def y_of(val: float) -> float:
        return mt + ph - ((val - y_lo) / span) * ph

    parts: list[str] = []
    if len(series) > 1:
        lx = ml
        for s_idx, s in enumerate(series):
            color = _PALETTE[s_idx % len(_PALETTE)]
            parts.append(f'<rect x="{lx}" y="40" width="11" height="11" rx="2" fill="{color}"/>')
            parts.append(f'<text x="{lx + 16}" y="49" font-size="11" fill="#334155">{_e(s["label"][:32])}</text>')
            lx += min(210, max(110, len(s["label"]) * 6 + 34))

    for step in range(5):
        val_tick = y_lo + (span * step / 4.0)
        yy = y_of(val_tick)
        parts.append(f'<line x1="{ml}" y1="{yy:.1f}" x2="{ml + pw}" y2="{yy:.1f}" stroke="#e2e8f0" stroke-width="1"/>')
        parts.append(f'<text x="{ml - 8}" y="{yy + 4:.1f}" font-size="10" fill="#64748b" text-anchor="end">{_e(_nhan_gia_tri_ngan(val_tick, ""))}</text>')

    y_zero = y_of(0.0)
    parts.append(f'<line x1="{ml}" y1="{y_zero:.1f}" x2="{ml + pw}" y2="{y_zero:.1f}" stroke="#64748b" stroke-width="1.2"/>')

    n_rows = len(rows)
    n_ser = len(series)
    slot = pw / max(n_rows, 1)
    grp_w = min(slot * 0.72, 120.0)
    bw = min(56.0, max(12.0, (grp_w - (n_ser - 1) * 4.0) / max(n_ser, 1)))
    pts = 0
    for i, r in enumerate(rows):
        cx = ml + i * slot + slot / 2.0
        total_w = n_ser * bw + (n_ser - 1) * 4.0
        x0 = cx - total_w / 2.0
        for s_idx, s in enumerate(series):
            raw = r.get(s["col"])
            if not _la_so_huu_han(raw):
                continue
            val = _quy_doi_gia_tri(s["col"], float(raw), don_vi)
            pts += 1
            x = x0 + s_idx * (bw + 4.0)
            y_val = y_of(val)
            top = min(y_val, y_zero)
            bh = max(1.5, abs(y_val - y_zero))
            color = "#B91C1C" if (n_ser == 1 and val < 0) else _PALETTE[s_idx % len(_PALETTE)]
            parts.append(f'<rect x="{x:.1f}" y="{top:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="2" fill="{color}"/>')
            lbl = _nhan_gia_tri_ngan(val, don_vi_ngan if n_rows <= 4 and n_ser <= 2 else "")
            ty = (top - 5.0) if val >= 0 else (top + bh + 12.0)
            parts.append(f'<text x="{x + bw / 2:.1f}" y="{ty:.1f}" font-size="9.5" font-weight="600" fill="#1e293b" text-anchor="middle">{_e(lbl)}</text>')
        cat_lbl = _row_label(r, multi_y and not spec.get("mode_pair"))
        parts.append(f'<text x="{cx:.1f}" y="{mt + ph + 20}" font-size="11" font-weight="600" fill="#1e293b" text-anchor="middle">{_e(cat_lbl)}</text>')

    return _svg_shell(w, h, spec["tieu_de"], "".join(parts)), pts


def _render_line_multi(spec: dict[str, Any]) -> tuple[str, int]:
    w, h = 740, 360
    ml, mr, mt, mb = 76, 36, 62, 66
    pw, ph = w - ml - mr, h - mt - mb
    col = spec["cot_gia_tri"]
    don_vi = spec["don_vi"]
    don_vi_ngan = spec["don_vi_nhan"]
    cac_nam = spec["cac_nam"]
    cac_ma = spec["cac_ma"]

    by_ticker: dict[str, list[tuple[int, float]]] = {m: [] for m in cac_ma}
    all_vals: list[float] = []
    for r in spec["rows"]:
        ma = str(r.get("ma") or r.get("ma_ck") or cac_ma[0]).strip().upper()
        nam = r.get("nam")
        raw = r.get(col)
        if isinstance(nam, int) and _la_so_huu_han(raw):
            val = _quy_doi_gia_tri(col, float(raw), don_vi)
            by_ticker.setdefault(ma, []).append((nam, val))
            all_vals.append(val)
    if not all_vals:
        all_vals = [0.0]

    v_min, v_max = min(all_vals), max(all_vals)
    if v_max == v_min:
        v_max = v_min + max(1.0, abs(v_min) * 0.1)
    pad = (v_max - v_min) * 0.18
    y_lo, y_hi = v_min - pad, v_max + pad
    span = y_hi - y_lo

    x_map = {
        yr: ml + (idx * pw / max(len(cac_nam) - 1, 1))
        for idx, yr in enumerate(cac_nam)
    }

    def y_of(val: float) -> float:
        return mt + ph - ((val - y_lo) / span) * ph

    parts: list[str] = []
    lx = ml
    for idx, ma in enumerate(cac_ma):
        color = _PALETTE[idx % len(_PALETTE)]
        parts.append(f'<line x1="{lx}" y1="45" x2="{lx + 18}" y2="45" stroke="{color}" stroke-width="2.5"/>')
        parts.append(f'<circle cx="{lx + 9}" cy="45" r="3" fill="{color}"/>')
        parts.append(f'<text x="{lx + 23}" y="49" font-size="11" font-weight="600" fill="#334155">{_e(ma)}</text>')
        lx += 78

    for step in range(5):
        vt = y_lo + (span * step / 4.0)
        yy = y_of(vt)
        parts.append(f'<line x1="{ml}" y1="{yy:.1f}" x2="{ml + pw}" y2="{yy:.1f}" stroke="#e2e8f0" stroke-width="1"/>')
        parts.append(f'<text x="{ml - 8}" y="{yy + 4:.1f}" font-size="10" fill="#64748b" text-anchor="end">{_e(_nhan_gia_tri_ngan(vt, ""))}</text>')

    for yr, xx in x_map.items():
        parts.append(f'<text x="{xx:.1f}" y="{mt + ph + 20}" font-size="11.5" font-weight="600" fill="#1e293b" text-anchor="middle">{yr}</text>')

    pts = 0
    for idx, ma in enumerate(cac_ma):
        series_pts = sorted(by_ticker.get(ma) or [], key=lambda p: p[0])
        if not series_pts:
            continue
        color = _PALETTE[idx % len(_PALETTE)]
        coords = [(x_map[yr], y_of(v), v) for yr, v in series_pts if yr in x_map]
        if len(coords) >= 2:
            d = " ".join(f"{'M' if k == 0 else 'L'} {cx:.1f} {cy:.1f}" for k, (cx, cy, _) in enumerate(coords))
            parts.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2.5" stroke-linejoin="round"/>')
        for cx, cy, v in coords:
            pts += 1
            parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="4.2" fill="#ffffff" stroke="{color}" stroke-width="2.2"/>')
            parts.append(f'<text x="{cx:.1f}" y="{cy - 9:.1f}" font-size="10" font-weight="600" fill="{color}" text-anchor="middle">{_e(_nhan_gia_tri_ngan(v, don_vi_ngan))}</text>')

    return _svg_shell(w, h, spec["tieu_de"], "".join(parts)), pts


def _render_scatter_quadrant(spec: dict[str, Any]) -> tuple[str, int]:
    w, h = 740, 380
    ml, mr, mt, mb = 80, 34, 54, 70
    pw, ph = w - ml - mr, h - mt - mb
    c_x, c_y = spec["cot_x"], spec["cot_y"]
    don_vi = spec["don_vi"]
    don_vi_nhan = DON_VI_CHIA.get(don_vi, DON_VI_CHIA["ty_dong"])[1]

    points: list[tuple[str, float, float]] = []
    for r in spec["rows"]:
        rx, ry = r.get(c_x), r.get(c_y)
        if _la_so_huu_han(rx) and _la_so_huu_han(ry):
            xv = _quy_doi_gia_tri(c_x, float(rx), don_vi)
            yv = _quy_doi_gia_tri(c_y, float(ry), don_vi)
            points.append((_row_label(r), xv, yv))
    if not points:
        return _svg_shell(w, h, spec["tieu_de"], ""), 0

    xs = [p[1] for p in points]
    ys = [p[2] for p in points]
    x_min, x_max = min(xs), max(xs)
    y_min, y_max = min(ys), max(ys)
    x_pad = max((x_max - x_min) * 0.18, 1.0)
    y_pad = max((y_max - y_min) * 0.20, 1.0)
    x_lo, x_hi = x_min - x_pad, x_max + x_pad
    y_lo, y_hi = y_min - y_pad, y_max + y_pad

    def x_of(v: float) -> float:
        return ml + ((v - x_lo) / (x_hi - x_lo)) * pw

    def y_of(v: float) -> float:
        return mt + ph - ((v - y_lo) / (y_hi - y_lo)) * ph

    ref_x = 0.0 if (x_lo < 0 < x_hi) else statistics.median(xs)
    ref_y = 0.0 if (y_lo < 0 < y_hi) else statistics.median(ys)
    rx_px, ry_px = x_of(ref_x), y_of(ref_y)

    parts: list[str] = [
        f'<rect x="{ml}" y="{mt}" width="{pw}" height="{ph}" fill="#f8fafc" stroke="#cbd5e1" stroke-width="1"/>',
        f'<line x1="{rx_px:.1f}" y1="{mt}" x2="{rx_px:.1f}" y2="{mt + ph}" stroke="#94a3b8" stroke-dasharray="4,4" stroke-width="1.2"/>',
        f'<line x1="{ml}" y1="{ry_px:.1f}" x2="{ml + pw}" y2="{ry_px:.1f}" stroke="#94a3b8" stroke-dasharray="4,4" stroke-width="1.2"/>',
        f'<text x="{ml + pw / 2:.1f}" y="{mt + ph + 34}" font-size="11.5" font-weight="600" fill="#334155" text-anchor="middle">{_e(_nhan_cot(c_x, don_vi_nhan))}</text>',
        f'<text x="20" y="{mt + ph / 2:.1f}" font-size="11" font-weight="600" fill="#334155" text-anchor="middle" transform="rotate(-90 20 {mt + ph / 2:.1f})">{_e(_nhan_cot(c_y, don_vi_nhan))}</text>',
    ]
    for idx, (lbl, xv, yv) in enumerate(points):
        px, py = x_of(xv), y_of(yv)
        color = _PALETTE[idx % len(_PALETTE)]
        parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="6.5" fill="{color}" fill-opacity="0.88" stroke="#ffffff" stroke-width="1.5"/>')
        parts.append(f'<text x="{px + 9:.1f}" y="{py + 4:.1f}" font-size="11" font-weight="700" fill="#1e293b">{_e(lbl)}</text>')

    return _svg_shell(w, h, spec["tieu_de"], "".join(parts)), len(points)


def ve_bieu_do_svg(ket_qua: dict[str, Any], cau_hoi: str = "") -> dict[str, Any] | None:
    """Trả `{'loai', 'tieu_de', 'don_vi_nhan', 'svg', 'so_diem_du_lieu'}` hoặc `None`."""
    spec = goi_y_bieu_do(ket_qua, cau_hoi)
    if spec is None:
        return None
    loai = spec["loai"]
    if loai == "stacked_bar_100":
        svg, n_pts = _render_stacked_100(spec)
    elif loai == "line_multi":
        svg, n_pts = _render_line_multi(spec)
    elif loai == "scatter_quadrant":
        svg, n_pts = _render_scatter_quadrant(spec)
    else:
        svg, n_pts = _render_bar_grouped(spec)
    return {
        "loai": loai,
        "tieu_de": spec["tieu_de"],
        "don_vi_nhan": spec["don_vi_nhan"],
        "svg": svg,
        "so_diem_du_lieu": n_pts,
    }
