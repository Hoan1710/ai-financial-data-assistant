"""Xuất HTML tự chứa, không gọi mạng, không sửa hoặc tính lại kết quả."""

from datetime import datetime, timedelta, timezone
from html import escape
import json
from pathlib import Path
import re
from string import Template
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

from .loi_nhan_xet import TEN_CHI_TIEU, dinh_dang_so, tao_nhan_xet, tien_ty

NHAN = {
    "ma": "Mã", "nam": "Năm", "nam_goc": "Năm gốc", "hang": "Hạng",
    "gia_tri_dong": "Giá trị (tỷ đồng)", "gia_tri_goc_dong": "Năm gốc (tỷ đồng)",
    "gia_tri_sau_dong": "Năm sau (tỷ đồng)", "chenh_lech_dong": "Chênh lệch (tỷ đồng)",
    "loi_nhuan_sau_thue_dong": "Lãi sau thuế (tỷ đồng)", "tien_kinh_doanh_dong": "Tiền kinh doanh (tỷ đồng)",
    "tien_thuan_hdkd_dong": "Tiền kinh doanh (tỷ đồng)",
    "doanh_thu_goc_dong": "Doanh thu gốc (tỷ đồng)", "doanh_thu_sau_dong": "Doanh thu sau (tỷ đồng)",
    "bien_goc_pct": "Tỷ lệ lãi gộp gốc (%)", "bien_sau_pct": "Tỷ lệ lãi gộp sau (%)",
    "chenh_bien_diem_pct": "Chênh tỷ lệ (điểm phần trăm)", "tang_truong_pct": "Tăng/giảm (%)", "ghi_chu": "Ghi chú",
}


def _e(x):
    return escape(str(x), quote=True)


def _danh_sach(cac_cau):
    return "<ul>" + "".join(f"<li>{_e(c)}</li>" for c in cac_cau) + "</ul>"


def _bang(cot, dong):
    if not dong:
        return "<p>Không có dòng kết quả.</p>"
    return ('<div class="bang"><table><thead><tr>' + "".join(f"<th>{_e(c)}</th>" for c in cot)
            + "</tr></thead><tbody>" + "".join("<tr>" + "".join(f"<td>{o}</td>" for o in d) + "</tr>" for d in dong)
            + "</tbody></table></div>")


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
    chu = "_".join(map(str, ["phieu", "-".join(yc.get("cac_ma", [])) or "chua-chon-ma",
                              yc.get("nam_goc", ""), yc.get("nam", ""), ket_qua.get("ban_du_lieu", "")]))
    chu = re.sub(r"[^A-Za-z0-9_-]+", "-", chu)[:140]
    return f"{chu}_{_gio(luc_xuat):%Y%m%dT%H%M%S%f}_{uuid4().hex[:8]}.html"


def tao_html(ket_qua, cau_hoi="", *, luc_xuat=None):
    """Nhận dict theo mau_ban_giao.md, trả str UTF-8 dùng cho nút tải."""
    # JSON hóa ngay để chụp độc lập và từ chối NaN/vô hạn.
    raw = json.dumps(ket_qua, ensure_ascii=False, allow_nan=False, indent=2)
    k = json.loads(raw)
    yc = k.get("yeu_cau") if isinstance(k.get("yeu_cau"), dict) else {}
    nhan = []
    for d in k.get("bang", []):
        for cot in d:
            if cot not in nhan:
                nhan.append(cot)
    dong = []
    for d in k.get("bang", []):
        o = []
        for cot in nhan:
            val = d.get(cot)
            if cot.endswith("_dong") and val is not None:
                val = tien_ty(val).removesuffix(" tỷ đồng")
            elif cot.endswith("_pct"):
                val = dinh_dang_so(val)
            chu = _e("—" if val is None else val)
            if isinstance(d.get(cot), (int, float)):
                chu = '<span style="white-space:nowrap">' + chu + '</span>'
            o.append(chu)
        dong.append(o)
    thieu = [f"{d['ma']}: thiếu " + "; ".join(f"{TEN_CHI_TIEU.get(o['chi_tieu'], o['chi_tieu'])} năm {o['nam']}" for o in d['cac_o']) for d in k.get("thieu_du_lieu", [])]
    thieu += [f"{d['ma']}: {d['ly_do']}" for d in k.get("khong_du_dieu_kien", [])]
    so_goc = _bang(["Mã", "Năm", "Chỉ tiêu", "Tỷ đồng", "Số đồng", "Mã nguồn"], [
        [_e(d['ma']), _e(d['nam']), _e(TEN_CHI_TIEU.get(d['chi_tieu'], d['chi_tieu'])),
         _e(tien_ty(d['gia_tri_dong'])), _e(d['gia_tri_dong']), _e(d['ma_nguon'])]
        for d in k.get("so_lieu_da_dung", [])])
    nguon = _bang(["Mã nguồn", "Tài liệu / đường dẫn", "Trang PDF (từ 1)", "Dòng", "Cột", "Đơn vị gốc"], [
        [_e(d['ma_nguon']), _e(d['tai_lieu']) + "<br>" + _lien_ket(d['duong_dan'], d['trang']),
         _e(d['trang']), _e(d['dong']), _e(d['cot']), _e(d['don_vi_goc'])] for d in k.get("nguon", [])])
    phu = k.get("do_phu", {})
    mau = Template(Path(__file__).with_name("mau_phieu.html").read_text(encoding="utf-8"))
    return mau.substitute(
        tieu_de=_e(cau_hoi or yc.get("phep_tinh", "Câu hỏi cần làm rõ")),
        pham_vi=_e(f"Mã đã chọn: {', '.join(yc.get('cac_ma', [])) or 'Chưa xác định'} | Năm: "
                   + (f"{yc['nam_goc']} → {yc.get('nam', '')}" if yc.get('nam_goc') else str(yc.get('nam', 'Chưa xác định')))
                   + f" | Báo cáo hợp nhất năm | Bản dữ liệu: {k.get('ban_du_lieu', '')}"),
        thoi_gian=_e(f"Xuất: {_gio(luc_xuat):%d/%m/%Y %H:%M:%S} (UTC+07:00) | Tính lúc (UTC): {k.get('thoi_diem_utc', '')}"),
        minh_hoa='<p class="luu-y">SỐ MINH HỌA - dùng thử phần mềm, không phải số liệu doanh nghiệp thực.</p>' if str(k.get('ban_du_lieu', '')).startswith('MINH_HOA') else '',
        do_phu=_e(f"Đủ số để kiểm tra: {phu.get('du', 0)}/{phu.get('tong', 0)} mã đã chọn."),
        thong_bao=_e(k.get("thong_bao", "")), nhan_xet=_danh_sach(tao_nhan_xet(k)),
        bang=_bang([NHAN.get(c, c) for c in nhan], dong),
        thieu=_danh_sach(thieu) if thieu else '<p>Không ghi nhận ô thiếu hoặc giới hạn tính toán trong kết quả nhận được.</p>',
        so_goc=so_goc, nguon=nguon,
        buoc_tinh=_danh_sach([b["cong_thuc"] for b in k.get("buoc_tinh", []) if b.get("cong_thuc")])
        + "<p>Chi tiết lọc dữ liệu và bước Pandas được giữ trong bản chụp JSON đầy đủ bên dưới.</p>",
        json_hien=_e(raw), json_goc=raw.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))


def xuat_phieu(ket_qua, thu_muc, cau_hoi="", *, luc_xuat=None):
    """Ghi tệp mới, trả pathlib.Path; không ghi đè phiếu đã xuất."""
    html = tao_html(ket_qua, cau_hoi, luc_xuat=luc_xuat)
    noi = Path(thu_muc)
    noi.mkdir(parents=True, exist_ok=True)
    tep = noi / tao_ten_tep(ket_qua, luc_xuat=luc_xuat)
    with tep.open("x", encoding="utf-8") as f:
        f.write(html)
    return tep
