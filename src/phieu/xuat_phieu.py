"""Xuất HTML tự chứa (v2), không gọi mạng, không sửa hoặc tính lại kết quả."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from html import escape
import json
from pathlib import Path
import re
from string import Template
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

from .loi_nhan_xet import (
    DON_VI_CHIA,
    TEN_CHI_TIEU,
    dinh_dang_so,
    dinh_dang_tien,
    lay_don_vi_hien_thi,
    tao_cau_chot,
    tao_nhan_xet,
    verify_commentary_numbers,
)
from .tao_bieu_do_dong import ve_bieu_do_svg


NHAN_CO_BAN = {
    "ma": "Mã",
    "nam": "Năm",
    "nam_goc": "Năm gốc",
    "hang": "Hạng",
    "gia_tri_dong": "Giá trị",
    "gia_tri_goc_dong": "Năm gốc",
    "gia_tri_sau_dong": "Năm sau",
    "chenh_lech_dong": "Chênh lệch",
    "loi_nhuan_sau_thue_dong": "Lãi sau thuế",
    "tien_kinh_doanh_dong": "Tiền kinh doanh",
    "tien_thuan_hdkd_dong": "Tiền kinh doanh",
    "doanh_thu_goc_dong": "Doanh thu gốc",
    "doanh_thu_sau_dong": "Doanh thu sau",
    "tong_tai_san_dong": "Tổng tài sản",
    "no_phai_tra_dong": "Nợ phải trả",
    "von_chu_so_huu_dong": "Vốn chủ sở hữu",
    "hang_ton_kho_dong": "Hàng tồn kho",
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
    "von_luu_dong_rong_dong": "Vốn lưu động ròng",
    "tong_no_vay_dong": "Tổng nợ vay",
    "no_vay_rong_dong": "Nợ vay ròng",
    "ebit_dong": "EBIT",
    "ebitda_dong": "EBITDA",
    "dong_tien_tu_do_dong": "Dòng tiền tự do (FCF)",
    "bien_goc_pct": "Tỷ lệ lãi gộp gốc (%)",
    "bien_sau_pct": "Tỷ lệ lãi gộp sau (%)",
    "chenh_bien_diem_pct": "Chênh tỷ lệ (đpt)",
    "tang_truong_pct": "Tăng/giảm (%)",
    "roe_pct": "ROE (%)",
    "roa_pct": "ROA (%)",
    "bien_lai_gop_pct": "Biên lãi gộp (%)",
    "bien_lnst_pct": "Biên LNST (%)",
    "bien_rong_pct": "Biên lợi nhuận ròng (%)",
    "bien_ebitda_pct": "Biên EBITDA (%)",
    "bien_fcf_pct": "Biên FCF (%)",
    "thue_suat_hieu_dung_pct": "Thuế suất hiệu dụng (%)",
    "no_tren_vcsh_lan": "Nợ / VCSH (lần)",
    "no_vay_tren_vcsh_lan": "Nợ vay / VCSH (lần)",
    "thanh_toan_hien_hanh_lan": "Thanh toán hiện hành (lần)",
    "thanh_toan_nhanh_lan": "Thanh toán nhanh (lần)",
    "thanh_toan_tien_mat_lan": "Thanh toán tiền mặt (lần)",
    "vong_quay_ton_kho_lan": "Vòng quay HTK (lần)",
    "so_ngay_ton_kho": "Số ngày tồn kho (ngày)",
    "kha_nang_tra_lai_lan": "Khả năng trả lãi ICR (lần)",
    "no_vay_tren_ebitda_lan": "Nợ vay / EBITDA (lần)",
    "cfo_tren_lnst_lan": "CFO / LNST (lần)",
    "ton_kho_tren_tts_pct": "Hàng tồn kho / Tổng tài sản (%)",
    "ghi_chu": "Ghi chú",
}


def _nhan_cot(cot: str, don_vi: str) -> str:
    _, ten_dv, _ = DON_VI_CHIA.get(don_vi, DON_VI_CHIA["ty_dong"])
    if cot in NHAN_CO_BAN:
        goc = NHAN_CO_BAN[cot]
        if cot.endswith("_dong"):
            return f"{goc} ({ten_dv})"
        return goc
    if cot in TEN_CHI_TIEU:
        return f"{TEN_CHI_TIEU[cot]} ({ten_dv})"
    if cot.endswith("_dong"):
        ten = TEN_CHI_TIEU.get(cot[:-5], cot[:-5].replace("_", " ").capitalize())
        return f"{ten} ({ten_dv})"
    if cot.endswith("_diem_pct"):
        return f"{cot[:-9].replace('_', ' ').capitalize()} (đpt)"
    if cot.endswith("_pct"):
        return f"{cot[:-4].replace('_', ' ').capitalize()} (%)"
    if cot.endswith("_lan"):
        return f"{cot[:-4].replace('_', ' ').capitalize()} (lần)"
    return cot


def _e(x):
    return escape(str(x), quote=True)


def _danh_sach(cac_cau):
    return "<ul>" + "".join(f"<li>{_e(c)}</li>" for c in cac_cau) + "</ul>"


def _bang(cot, dong):
    if not dong:
        return "<p>Không có dòng kết quả.</p>"
    return (
        '<div class="bang"><table><thead><tr>'
        + "".join(f"<th>{_e(c)}</th>" for c in cot)
        + "</tr></thead><tbody>"
        + "".join("<tr>" + "".join(f"<td>{o}</td>" for o in d) + "</tr>" for d in dong)
        + "</tbody></table></div>"
    )


def _lien_ket(duong_dan, trang=None):
    """Chỉ URL HTTP(S) tuyệt đối được mở; đường dẫn repo vẫn in đầy đủ."""
    chu = str(duong_dan)
    try:
        url = urlsplit(chu)
    except ValueError:
        return _e(chu)
    if url.scheme.lower() in {"http", "https"} and url.netloc:
        dich = urlunsplit(url._replace(fragment=f"page={int(trang)}")) if trang else chu
        return f'<a href="{_e(dich)}" rel="noopener noreferrer">{_e(chu)}</a>'
    return _e(chu)


def _gio(luc=None):
    luc = luc or datetime.now(timezone.utc)
    if luc.tzinfo is None:
        raise ValueError("Thời điểm xuất cần có múi giờ.")
    return luc.astimezone(timezone(timedelta(hours=7)))


def tao_ten_tep(ket_qua, *, luc_xuat=None):
    yc = ket_qua.get("yeu_cau") or {}
    cac_ma = yc.get("cac_ma") or (yc.get("pham_vi_su_dung") or {}).get("ma") or []
    chu = "_".join(
        map(
            str,
            [
                "phieu",
                "-".join(cac_ma) or "chua-chon-ma",
                yc.get("nam_goc", ""),
                yc.get("nam", ""),
                ket_qua.get("ban_du_lieu", ""),
            ],
        )
    )
    chu = re.sub(r"[^A-Za-z0-9_-]+", "-", chu)[:140]
    return f"{chu}_{_gio(luc_xuat):%Y%m%dT%H%M%S%f}_{uuid4().hex[:8]}.html"


def _dinh_dang_o_bang(cot: str, val, don_vi: str):
    if val is None:
        return "—"
    _, ten_dv, _ = DON_VI_CHIA.get(don_vi, DON_VI_CHIA["ty_dong"])
    if cot.endswith("_dong") or cot in TEN_CHI_TIEU:
        return dinh_dang_tien(val, don_vi).removesuffix(f" {ten_dv}")
    if cot.endswith("_diem_pct"):
        return f"{dinh_dang_so(val)} đpt"
    if cot.endswith("_pct"):
        return f"{dinh_dang_so(val)}%"
    if cot.endswith("_lan"):
        return f"{dinh_dang_so(val)} lần"
    if isinstance(val, float):
        return dinh_dang_so(val)
    return val


def tao_html(ket_qua, cau_hoi="", *, luc_xuat=None):
    """Nhận dict theo mau_ban_giao.md (v1 & v2), trả str UTF-8 dùng cho nút tải."""
    raw = json.dumps(ket_qua, ensure_ascii=False, allow_nan=False, indent=2)
    k = json.loads(raw)
    yc = k.get("yeu_cau") if isinstance(k.get("yeu_cau"), dict) else {}
    don_vi = lay_don_vi_hien_thi(k)
    _, ten_dv, _ = DON_VI_CHIA[don_vi]

    nhan = []
    for d in k.get("bang", []):
        if isinstance(d, dict):
            for cot in d:
                if cot not in nhan:
                    nhan.append(cot)
    dong = []
    for d in k.get("bang", []):
        if not isinstance(d, dict):
            continue
        o = []
        for cot in nhan:
            raw_val = d.get(cot)
            val = _dinh_dang_o_bang(cot, raw_val, don_vi)
            chu = _e(val)
            if isinstance(raw_val, (int, float)):
                chu = '<span style="white-space:nowrap">' + chu + "</span>"
            o.append(chu)
        dong.append(o)

    thieu = [
        f"{d['ma']}: thiếu "
        + "; ".join(f"{TEN_CHI_TIEU.get(o['chi_tieu'], o['chi_tieu'])} năm {o['nam']}" for o in d["cac_o"])
        for d in k.get("thieu_du_lieu", [])
    ]
    thieu += [f"{d['ma']}: {d['ly_do']}" for d in k.get("khong_du_dieu_kien", [])]

    so_goc = _bang(
        ["Mã", "Năm", "Chỉ tiêu", f"Quy đổi ({ten_dv})", "Số đồng", "Mã nguồn"],
        [
            [
                _e(d["ma"]),
                _e(d["nam"]),
                _e(TEN_CHI_TIEU.get(d["chi_tieu"], d["chi_tieu"])),
                _e(dinh_dang_tien(d["gia_tri_dong"], don_vi)),
                _e(d["gia_tri_dong"]),
                _e(d["ma_nguon"]),
            ]
            for d in k.get("so_lieu_da_dung", [])
        ],
    )

    nguon = _bang(
        ["Mã nguồn", "Tài liệu / đường dẫn", "Trang PDF (từ 1)", "Dòng", "Cột", "Đơn vị gốc"],
        [
            [
                _e(d["ma_nguon"]),
                _e(d["tai_lieu"])
                + "<br>"
                + _lien_ket(d["duong_dan"], d["trang"])
                + (f"<br><small>PDF cục bộ: {_e(d['tep_pdf_cuc_bo'])}</small>" if d.get("tep_pdf_cuc_bo") else ""),
                _e(d["trang"]),
                _e(d["dong"]),
                _e(d["cot"]),
                _e(d["don_vi_goc"]),
            ]
            for d in k.get("nguon", [])
        ],
    )

    # Siêu dữ liệu Neuro-Symbolic v2 (chống XSS qua _e)
    chi_tiet_v2 = []
    if k.get("che_do_nlp"):
        chi_tiet_v2.append(
            f'<p class="meta-v2"><strong>Chế độ NLP:</strong> {_e(k["che_do_nlp"])}'
            + (f" · <strong>Tự sửa:</strong> {_e(k.get('so_vong_sua', 0))} vòng" if k.get("so_vong_sua") is not None else "")
            + (f" · <strong>Thời gian:</strong> {_e(dinh_dang_so(k.get('thoi_gian_ms')))} ms" if k.get("thoi_gian_ms") is not None else "")
            + "</p>"
        )
    if k.get("cau_hoi_viet_lai") and k.get("cau_hoi_viet_lai") != cau_hoi:
        chi_tiet_v2.append(
            f'<p class="meta-v2"><strong>Câu hỏi hệ thống hiểu độc lập:</strong> {_e(k["cau_hoi_viet_lai"])}</p>'
        )
    if k.get("pandas_code"):
        chi_tiet_v2.append(
            f'<details><summary>Mã Pandas đã thực thi trong AST Sandbox</summary><pre><code>{_e(k["pandas_code"])}</code></pre></details>'
        )

    cac_cau_nx = tao_nhan_xet(k)
    cau_chot = k.get("ket_luan_ngan") or tao_cau_chot(k, cau_hoi)
    if cau_chot and cau_chot not in cac_cau_nx:
        cac_cau_nx = [cau_chot, *cac_cau_nx]
    kiem_nx = verify_commentary_numbers(cac_cau_nx, k)
    if not kiem_nx["hop_le"]:
        cac_cau_nx = [
            "Cảnh báo kiểm chứng NLG: phát hiện con số chưa đối khớp, vui lòng đọc trực tiếp bảng kết quả bên dưới."
        ]

    cac_ma_yc = yc.get("cac_ma") or (yc.get("pham_vi_su_dung") or {}).get("ma") or []
    nam_hien = (
        f"{yc['nam_goc']} → {yc.get('nam', '')}"
        if yc.get("nam_goc")
        else (
            str(yc.get("nam"))
            if yc.get("nam")
            else ", ".join(map(str, (yc.get("pham_vi_su_dung") or {}).get("nam") or [])) or "Chưa xác định"
        )
    )
    phu = k.get("do_phu", {})
    mau = Template(Path(__file__).with_name("mau_phieu.html").read_text(encoding="utf-8"))
    bang_chinh_html = _bang([_nhan_cot(c, don_vi) for c in nhan], dong)
    cac_bang_phu = k.get("cac_bang_phu") or []
    if cac_bang_phu:
        phu_html_parts = []
        for bp in cac_bang_phu:
            if not isinstance(bp, dict):
                continue
            bp_rows = [r for r in (bp.get("bang") or []) if isinstance(r, dict)]
            bp_title = _e(bp.get("tieu_de") or "Bảng phụ")
            bp_q = _e(bp.get("cau_hoi_viet_lai") or bp.get("cau_hoi") or "")
            if bp_rows:
                bp_cols = list(bp_rows[0].keys())
                bp_body = [
                    [
                        ('<span style="white-space:nowrap">' + _e(_dinh_dang_o_bang(c, r.get(c), don_vi)) + "</span>")
                        if isinstance(r.get(c), (int, float))
                        else _e(_dinh_dang_o_bang(c, r.get(c), don_vi))
                        for c in bp_cols
                    ]
                    for r in bp_rows
                ]
                bp_tbl = _bang([_nhan_cot(c, don_vi) for c in bp_cols], bp_body)
            else:
                bp_tbl = f"<p>{_e(bp.get('thong_bao') or 'Không có dữ liệu thỏa điều kiện.')}</p>"
            phu_html_parts.append(
                f'<section class="bang-phu-box"><h3>{bp_title}</h3>'
                + (f"<p><small>{bp_q}</small></p>" if bp_q else "")
                + bp_tbl
                + "</section>"
            )
        bang_chinh_html = "".join(phu_html_parts)

    bieu_do_info = ve_bieu_do_svg(k, cau_hoi)
    bieu_do_html = (
        f'<div class="bieu-do-box">{bieu_do_info["svg"]}</div>'
        if bieu_do_info and bieu_do_info.get("svg")
        else ""
    )

    return mau.substitute(
        tieu_de=_e(cau_hoi or yc.get("phep_tinh", "Câu hỏi cần làm rõ")),
        pham_vi=_e(
            f"Mã đã chọn: {', '.join(cac_ma_yc) or 'Chưa xác định'} | Năm: {nam_hien}"
            f" | Báo cáo hợp nhất năm | Bản dữ liệu: {k.get('ban_du_lieu', '')} | Đơn vị hiển thị: {ten_dv}"
        ),
        thoi_gian=_e(f"Xuất: {_gio(luc_xuat):%d/%m/%Y %H:%M:%S} (UTC+07:00) | Tính lúc (UTC): {k.get('thoi_diem_utc', '')}"),
        minh_hoa=(
            '<p class="luu-y">SỐ MINH HỌA - dùng thử phần mềm, không phải số liệu doanh nghiệp thực.</p>'
            if str(k.get("ban_du_lieu", "")).startswith("MINH_HOA")
            else ""
        ),
        meta_v2="".join(chi_tiet_v2),
        do_phu=_e(f"Đủ số để kiểm tra: {phu.get('du', 0)}/{phu.get('tong', 0)} mã đã chọn."),
        thong_bao=_e(k.get("thong_bao", "")),
        nhan_xet=_danh_sach(cac_cau_nx),
        bang=bang_chinh_html,
        bieu_do=bieu_do_html,
        thieu=_danh_sach(thieu) if thieu else "<p>Không ghi nhận ô thiếu hoặc giới hạn tính toán trong kết quả nhận được.</p>",
        chu_thich_don_vi=_e(
            f"Tiền hiển thị theo {ten_dv}, làm tròn 2 chữ số thập phân (riêng đồng là số nguyên). "
            "Cột số đồng giữ nguyên để kiểm tra. Tỷ lệ là %, chênh tỷ lệ là đpt, hệ số là lần."
        ),
        so_goc=so_goc,
        nguon=nguon,
        buoc_tinh=_danh_sach([b["cong_thuc"] for b in k.get("buoc_tinh", []) if b.get("cong_thuc")])
        + "<p>Chi tiết lọc dữ liệu và bước Pandas được giữ trong bản chụp JSON đầy đủ bên dưới.</p>",
        json_hien=_e(raw),
        json_goc=raw.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"),
    )


def xuat_phieu(ket_qua, thu_muc, cau_hoi="", *, luc_xuat=None):
    """Ghi tệp mới, trả pathlib.Path; không ghi đè phiếu đã xuất."""
    html = tao_html(ket_qua, cau_hoi, luc_xuat=luc_xuat)
    noi = Path(thu_muc)
    noi.mkdir(parents=True, exist_ok=True)
    tep = noi / tao_ten_tep(ket_qua, luc_xuat=luc_xuat)
    with tep.open("x", encoding="utf-8") as f:
        f.write(html)
    return tep
