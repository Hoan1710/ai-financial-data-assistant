"""Cầu nối xuất phiếu HTML offline từ kết quả của `src.tinh_so`.

Khi module `src.phieu` của Đỗ Duy Hưng có hàm xuất phiếu, adapter sẽ ưu tiên gọi
hàm đó; nếu chưa sẵn sàng thì dùng trình xuất phiếu HTML tự chứa chuẩn AGENTS.md.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import html
import importlib
import re
from typing import Any


VN_TZ = timezone(timedelta(hours=7))

TEN_CHI_TIEU = {
    "doanh_thu_thuan": "Doanh thu thuần",
    "loi_nhuan_gop": "Lợi nhuận gộp",
    "loi_nhuan_sau_thue": "Lợi nhuận sau thuế",
    "tien_thuan_hdkd": "Tiền thuần từ HĐKD",
    "tong_tai_san": "Tổng tài sản",
    "no_phai_tra": "Nợ phải trả",
    "von_chu_so_huu": "Vốn chủ sở hữu",
    "hang_ton_kho": "Hàng tồn kho",
}

TEN_PHEP = {
    "tra_cuu": "Tra cứu số liệu",
    "so_sanh": "So sánh hai mã",
    "xep_hang": "Xếp hạng trong danh sách đã chọn",
    "tang_truong": "Tăng / giảm qua hai năm",
    "lai_duong_tien_am": "Lãi sau thuế dương nhưng tiền HĐKD âm",
    "doanh_thu_tang_bien_giam": "Doanh thu tăng nhưng tỷ lệ lãi gộp giảm",
    "loc_dieu_kien": "Lọc theo điều kiện",
    "text_to_pandas": "Suy luận Text-to-Pandas (NLP v2)",
    "direct_cot": "Suy luận trực tiếp (Ablation M1)",
}


def _dinh_dang_gio_vn(iso_utc: str | None) -> str:
    try:
        dt = datetime.fromisoformat(iso_utc) if iso_utc else datetime.now(timezone.utc)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(VN_TZ).strftime("%d/%m/%Y %H:%M:%S (GMT+7)")
    except ValueError:
        return datetime.now(VN_TZ).strftime("%d/%m/%Y %H:%M:%S (GMT+7)")


def _fmt_ty(gia_tri_dong: float | int | None) -> str:
    if gia_tri_dong is None:
        return "—"
    ty = float(gia_tri_dong) / 1_000_000_000
    chuoi = f"{abs(ty):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    if ty < 0:
        return f"−{chuoi}"
    return chuoi


def _fmt_pct(val: float | int | None, signed: bool = False) -> str:
    if val is None:
        return "—"
    num = float(val)
    chuoi = f"{abs(num):.2f}".replace(".", ",")
    if num < 0:
        return f"−{chuoi}%"
    if signed and num > 0:
        return f"+{chuoi}%"
    return f"{chuoi}%"


def _tao_ten_file(ban_ghi: dict[str, Any]) -> str:
    ket_qua = ban_ghi["ket_qua"]
    yc = ket_qua.get("yeu_cau") or {}
    pv = yc.get("pham_vi_su_dung") or (ban_ghi.get("hieu_cau") or {}).get("pham_vi_su_dung") or {}
    cac_ma_ds = yc.get("cac_ma") or pv.get("ma") or ["chung"]
    cac_ma = "_".join(str(m) for m in cac_ma_ds)
    cac_ma_sach = re.sub(r"[^A-Za-z0-9_-]", "", cac_ma)[:28] or "chung"
    nam_val = yc.get("nam")
    if nam_val is None and isinstance(pv.get("nam"), list) and pv["nam"]:
        nam_val = "_".join(str(n) for n in pv["nam"])
    nam = re.sub(r"[^A-Za-z0-9_-]", "", str(nam_val or "ky")) or "ky"
    ban = re.sub(r"[^A-Za-z0-9_-]", "", str(ban_ghi.get("ban_du_lieu") or "v2"))
    luot_id = ban_ghi.get("luot_id", 1)
    return f"phieu_{ban}_{cac_ma_sach}_{nam}_luot{luot_id}.html"


def _thu_goi_module_hung(ban_ghi: dict[str, Any]) -> str | None:
    """Ưu tiên dùng bộ sinh phiếu trong `src.phieu` nếu đã được triển khai."""
    for mod_name in ("src.phieu", "src.phieu.mau_phieu", "src.phieu.xuat_phieu"):
        try:
            mod = importlib.import_module(mod_name)
        except ImportError:
            continue
        for fn_name in ("tao_phieu_html", "xuat_phieu_html", "render_phieu"):
            fn = getattr(mod, fn_name, None)
            if callable(fn):
                try:
                    out = fn(ban_ghi["ket_qua"], cau_hoi=ban_ghi.get("cau_hoi", ""))
                except TypeError:
                    out = fn(ban_ghi["ket_qua"])
                if isinstance(out, str) and "<html" in out.lower():
                    return out
    return None


def _tao_nhan_xet_ngan(ket_qua: dict[str, Any]) -> str:
    bang = ket_qua.get("bang") or []
    yc = ket_qua.get("yeu_cau") or {}
    phep = yc.get("phep_tinh") or ""
    do_phu = ket_qua.get("do_phu") or {}
    du, tong = do_phu.get("du", 0), do_phu.get("tong", 0)

    if not bang and ket_qua.get("trang_thai") == "tra_loi":
        return (
            f"Đã kiểm tra đủ {du}/{tong} mã trong danh sách đã chọn; "
            "không có doanh nghiệp nào thỏa mãn điều kiện đang xét."
        )
    if phep == "lai_duong_tien_am" and bang:
        mo_ta = "; ".join(
            f"{d['ma']} lãi sau thuế {_fmt_ty(d.get('loi_nhuan_sau_thue_dong'))} tỷ đồng "
            f"nhưng tiền thuần HĐKD là {_fmt_ty(d.get('tien_thuan_hdkd_dong'))} tỷ đồng"
            for d in bang
        )
        return f"Phát hiện {len(bang)}/{du} mã đủ dữ liệu cần đọc kỹ lưu chuyển tiền tệ: {mo_ta}."
    if phep == "doanh_thu_tang_bien_giam" and bang:
        mo_ta = "; ".join(
            f"{d['ma']} có biên lãi gộp giảm từ {_fmt_pct(d.get('bien_goc_pct'))} "
            f"xuống {_fmt_pct(d.get('bien_sau_pct'))} ({_fmt_pct(d.get('chenh_bien_diem_pct'), signed=True).replace('%', ' đpt')})"
            for d in bang
        )
        return f"Có {len(bang)}/{du} mã đủ dữ liệu ghi nhận doanh thu tăng nhưng tỷ lệ lãi gộp giảm: {mo_ta}."
    if phep == "tang_truong" and bang:
        d = bang[0]
        chi_tieu = TEN_CHI_TIEU.get(yc.get("chi_tieu", ""), yc.get("chi_tieu", ""))
        return (
            f"{d['ma']} ({chi_tieu}): từ {_fmt_ty(d.get('gia_tri_goc_dong'))} tỷ đồng "
            f"({d.get('nam_goc')}) sang {_fmt_ty(d.get('gia_tri_sau_dong'))} tỷ đồng ({d.get('nam')}), "
            f"chênh lệch {_fmt_ty(d.get('chenh_lech_dong'))} tỷ đồng "
            f"({_fmt_pct(d.get('tang_truong_pct'), signed=True)})."
        )
    return str(ket_qua.get("thong_bao") or "Kết quả đối chiếu từ bảng số liệu đã kiểm chứng.")


def _tao_bang_html(ket_qua: dict[str, Any]) -> str:
    bang = ket_qua.get("bang") or []
    yc = ket_qua.get("yeu_cau") or {}
    phep = yc.get("phep_tinh") or ""
    if not bang:
        return '<p class="empty-note">Bảng kết quả không có dòng nào phù hợp với điều kiện lọc.</p>'

    if phep in {"tra_cuu", "so_sanh", "xep_hang"}:
        co_hang = phep in {"so_sanh", "xep_hang"}
        head = "<tr>" + ("<th>Hạng</th>" if co_hang else "") + "<th>Mã</th><th>Năm</th><th>Chỉ tiêu</th><th class='num'>Giá trị (tỷ đồng)</th></tr>"
        ten_ct = html.escape(TEN_CHI_TIEU.get(yc.get("chi_tieu", ""), yc.get("chi_tieu", "")))
        rows = "".join(
            "<tr>"
            + (f"<td>#{d.get('hang', '')}</td>" if co_hang else "")
            + f"<td><strong>{html.escape(str(d['ma']))}</strong></td><td>{d['nam']}</td><td>{ten_ct}</td>"
            + f"<td class='num {'neg' if (d.get('gia_tri_dong') or 0) < 0 else ''}'>{_fmt_ty(d.get('gia_tri_dong'))}</td></tr>"
            for d in bang
        )
        return f"<table><thead>{head}</thead><tbody>{rows}</tbody></table>"

    if phep == "tang_truong":
        head = "<tr><th>Mã</th><th>Kỳ so sánh</th><th class='num'>Năm gốc (tỷ)</th><th class='num'>Năm sau (tỷ)</th><th class='num'>Chênh lệch (tỷ)</th><th class='num'>Tăng trưởng</th></tr>"
        rows = "".join(
            f"<tr><td><strong>{html.escape(str(d['ma']))}</strong></td><td>{d['nam_goc']} → {d['nam']}</td>"
            f"<td class='num'>{_fmt_ty(d.get('gia_tri_goc_dong'))}</td><td class='num'>{_fmt_ty(d.get('gia_tri_sau_dong'))}</td>"
            f"<td class='num {'neg' if (d.get('chenh_lech_dong') or 0) < 0 else ''}'>{_fmt_ty(d.get('chenh_lech_dong'))}</td>"
            f"<td class='num'>{_fmt_pct(d.get('tang_truong_pct'), signed=True)}</td></tr>"
            for d in bang
        )
        return f"<table><thead>{head}</thead><tbody>{rows}</tbody></table>"

    if phep == "lai_duong_tien_am":
        head = "<tr><th>Mã</th><th>Năm</th><th class='num'>Lãi sau thuế (tỷ)</th><th class='num'>Tiền thuần HĐKD (tỷ)</th></tr>"
        rows = "".join(
            f"<tr><td><strong>{html.escape(str(d['ma']))}</strong></td><td>{d['nam']}</td>"
            f"<td class='num'>{_fmt_ty(d.get('loi_nhuan_sau_thue_dong'))}</td>"
            f"<td class='num neg'>{_fmt_ty(d.get('tien_thuan_hdkd_dong'))}</td></tr>"
            for d in bang
        )
        return f"<table><thead>{head}</thead><tbody>{rows}</tbody></table>"

    if phep == "doanh_thu_tang_bien_giam":
        head = "<tr><th>Mã</th><th>Kỳ</th><th class='num'>DT gốc (tỷ)</th><th class='num'>DT sau (tỷ)</th><th class='num'>Biên gốc</th><th class='num'>Biên sau</th><th class='num'>Chênh biên</th></tr>"
        rows = "".join(
            f"<tr><td><strong>{html.escape(str(d['ma']))}</strong></td><td>{d['nam_goc']} → {d['nam']}</td>"
            f"<td class='num'>{_fmt_ty(d.get('doanh_thu_goc_dong'))}</td><td class='num'>{_fmt_ty(d.get('doanh_thu_sau_dong'))}</td>"
            f"<td class='num'>{_fmt_pct(d.get('bien_goc_pct'))}</td><td class='num'>{_fmt_pct(d.get('bien_sau_pct'))}</td>"
            f"<td class='num neg'>{_fmt_pct(d.get('chenh_bien_diem_pct'), signed=True).replace('%', ' đpt')}</td></tr>"
            for d in bang
        )
        return f"<table><thead>{head}</thead><tbody>{rows}</tbody></table>"

    # Dự phòng cho `loc_dieu_kien` tổng quát.
    keys = list(bang[0].keys())
    head = "<tr>" + "".join(f"<th>{html.escape(k)}</th>" for k in keys) + "</tr>"
    rows = "".join(
        "<tr>" + "".join(
            f"<td class='{'num' if k.endswith('_dong') else ''}'>{_fmt_ty(d[k]) if k.endswith('_dong') else html.escape(str(d[k]))}</td>"
            for k in keys
        ) + "</tr>"
        for d in bang
    )
    return f"<table><thead>{head}</thead><tbody>{rows}</tbody></table>"


def sinh_phieu_html(ban_ghi: dict[str, Any]) -> tuple[str, str]:
    """Trả về `(ten_file, noi_dung_html)` tự chứa hoàn toàn để đọc offline."""
    ten_file = _tao_ten_file(ban_ghi)
    tu_hung = _thu_goi_module_hung(ban_ghi)
    if tu_hung is not None:
        return ten_file, tu_hung

    ket_qua = ban_ghi["ket_qua"]
    cau_hoi = str(ban_ghi.get("cau_hoi") or "")
    yc = ket_qua.get("yeu_cau") or {}
    phep_nhan = TEN_PHEP.get(yc.get("phep_tinh", ""), str(yc.get("phep_tinh") or "Tra cứu"))
    cac_ma_str = ", ".join(yc.get("cac_ma") or []) or "—"
    ky_str = f"{yc['nam_goc']} → {yc['nam']}" if yc.get("nam_goc") else str(yc.get("nam") or "—")
    do_phu = ket_qua.get("do_phu") or {"du": 0, "tong": 0}
    ngay_xuat = _dinh_dang_gio_vn(ket_qua.get("thoi_diem_utc"))
    ban_du_lieu = str(ket_qua.get("ban_du_lieu") or ban_ghi.get("ban_du_lieu") or "v1")
    nhan_xet = _tao_nhan_xet_ngan(ket_qua)
    bang_html = _tao_bang_html(ket_qua)

    thieu = ket_qua.get("thieu_du_lieu") or []
    thieu_html = ""
    if thieu:
        items = "".join(
            f"<li><strong>{html.escape(str(m['ma']))}:</strong> "
            + ", ".join(f"{TEN_CHI_TIEU.get(o['chi_tieu'], o['chi_tieu'])} ({o['nam']})" for o in m.get("cac_o") or [])
            + "</li>"
            for m in thieu
        )
        thieu_html = f'<div class="warn-box"><strong>Mã còn thiếu số liệu (chưa đủ cơ sở kết luận):</strong><ul>{items}</ul></div>'

    nguon = ket_qua.get("nguon") or []
    nguon_rows = "".join(
        f"<tr><td><code>{html.escape(str(n['ma_nguon']))}</code></td>"
        f"<td>{html.escape(str(n['tai_lieu']))}</td>"
        f"<td class='num'>Trang {n['trang']}</td>"
        f"<td>{html.escape(str(n['dong']))}</td>"
        f"<td>{html.escape(str(n['cot']))}</td>"
        f"<td>{html.escape(str(n['don_vi_goc']))}</td>"
        f"<td><a href='{html.escape(str(n['duong_dan']))}#page={n['trang']}' target='_blank' rel='noopener'>Mở PDF</a></td></tr>"
        for n in nguon
    ) or "<tr><td colspan='7'>Không có dòng nguồn kèm theo.</td></tr>"

    html_doc = f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Phiếu so sánh — {html.escape(cac_ma_str)} ({html.escape(ky_str)})</title>
  <style>
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0; padding: 28px 20px;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: #F8FAF4; color: #191C19; line-height: 1.5;
    }}
    .sheet {{
      max-width: 980px; margin: 0 auto; background: #FFFFFF;
      border: 1px solid #C0C9BE; border-radius: 10px; padding: 28px 32px;
    }}
    .head {{
      display: flex; justify-content: space-between; align-items: flex-start; gap: 16px;
      border-bottom: 2px solid #003B1B; padding-bottom: 14px; margin-bottom: 18px;
    }}
    .kicker {{ font-size: 11px; font-weight: 700; letter-spacing: 0.06em; text-transform: uppercase; color: #14532D; }}
    h1 {{ font-size: 21px; margin: 4px 0 6px; color: #003B1B; }}
    .meta {{ text-align: right; font-size: 12px; color: #404941; white-space: nowrap; }}
    .scope {{
      display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 14px; font-size: 12.5px;
    }}
    .pill {{
      background: #DCE5DA; color: #161D17; padding: 4px 10px; border-radius: 999px; font-weight: 600;
    }}
    .note {{
      background: #F2F4EE; border-left: 4px solid #003B1B; padding: 12px 16px;
      border-radius: 6px; margin-bottom: 18px; font-size: 14px;
    }}
    .warn-box {{
      background: #FEF3C7; border: 1px solid #F59E0B; color: #78350F;
      padding: 12px 16px; border-radius: 6px; margin-top: 14px; font-size: 13px;
    }}
    .warn-box ul {{ margin: 6px 0 0 18px; padding: 0; }}
    h2 {{ font-size: 15px; margin: 20px 0 8px; color: #003B1B; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 13px; margin-bottom: 8px; }}
    th, td {{ border-bottom: 1px solid #DCE5DA; padding: 8px 10px; text-align: left; vertical-align: top; }}
    th {{ background: #ECEFE9; font-size: 12px; color: #404941; }}
    td.num, th.num {{ text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }}
    .neg {{ color: #B91C1C; font-weight: 700; }}
    .foot {{
      margin-top: 20px; padding-top: 10px; border-top: 1px solid #C0C9BE;
      font-size: 11.5px; color: #404941; display: flex; justify-content: space-between; flex-wrap: wrap; gap: 8px;
    }}
    a {{ color: #003B1B; font-weight: 600; }}
    @media print {{ body {{ background: #fff; padding: 0; }} .sheet {{ border: none; padding: 12px; }} }}
  </style>
</head>
<body>
  <article class="sheet">
    <header class="head">
      <div>
        <div class="kicker">AI Financial Data Assistant · Phiếu đối chiếu ngoại tuyến</div>
        <h1>{html.escape(cau_hoi or phep_nhan)}</h1>
      </div>
      <div class="meta">
        <div>Ngày xuất: <strong>{html.escape(ngay_xuat)}</strong></div>
        <div>Bản dữ liệu: <strong>{html.escape(ban_du_lieu)}</strong></div>
        <div>Lượt xuất: <strong>#{ban_ghi.get('luot_id', 1)}</strong></div>
      </div>
    </header>

    <div class="scope">
      <span class="pill">Mã đang xét: {html.escape(cac_ma_str)}</span>
      <span class="pill">Kỳ: {html.escape(ky_str)}</span>
      <span class="pill">Phép tính: {html.escape(phep_nhan)}</span>
      <span class="pill">Đủ dữ liệu: {do_phu.get('du', 0)}/{do_phu.get('tong', 0)} mã</span>
    </div>

    <div class="note"><strong>Nhận xét ngắn:</strong> {html.escape(nhan_xet)}</div>

    <h2>Bảng kết quả (đơn vị quy đổi hiển thị: tỷ đồng)</h2>
    {bang_html}
    {thieu_html}

    <h2>Nguồn gốc số liệu để kiểm tra lại</h2>
    <table>
      <thead>
        <tr><th>Mã nguồn</th><th>Tài liệu</th><th class="num">Trang</th><th>Dòng</th><th>Cột</th><th>Đơn vị gốc</th><th>Liên kết</th></tr>
      </thead>
      <tbody>{nguon_rows}</tbody>
    </table>

    <footer class="foot">
      <span>Tệp tự chứa — mở trực tiếp bằng trình duyệt khi ngắt mạng; liên kết báo cáo dùng khi có mạng.</span>
      <span>Tệp: {html.escape(ten_file)}</span>
    </footer>
  </article>
</body>
</html>
"""
    return ten_file, html_doc
