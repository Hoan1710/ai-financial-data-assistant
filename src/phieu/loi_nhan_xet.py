"""Chỉ diễn đạt kết quả đã tính; không suy đoán nguyên nhân biến động."""

from decimal import Decimal

TEN_CHI_TIEU = {
    "doanh_thu_thuan": "Doanh thu thuần",
    "loi_nhuan_gop": "Lợi nhuận gộp",
    "loi_nhuan_sau_thue": "Lợi nhuận sau thuế",
    "tien_kinh_doanh": "Tiền thuần từ hoạt động kinh doanh",
    "tien_thuan_hdkd": "Tiền thuần từ hoạt động kinh doanh",
}


def dinh_dang_so(so):
    if so is None:
        return "Không tính được"
    chu = f"{Decimal(str(so)):,.4f}".rstrip("0").rstrip(".")
    return chu.replace(",", "_").replace(".", ",").replace("_", ".")


def tien_ty(so):
    return dinh_dang_so(Decimal(str(so)) / Decimal(1_000_000_000)) + " tỷ đồng"


def tao_nhan_xet(ket_qua):
    """Trả list[str] dùng chung cho màn hình và phiếu; giữ nguyên đầu vào."""
    trang_thai = ket_qua.get("trang_thai")
    if trang_thai in {"hoi_lai", "yeu_cau_loi", "du_lieu_loi", "ngoai_pham_vi"}:
        return [ket_qua.get("thong_bao") or "Chưa thể kết luận."]
    yc = ket_qua.get("yeu_cau", {})
    phep = yc.get("phep_tinh")
    cau = []
    if ket_qua.get("thieu_du_lieu"):
        cau.append("Kết quả chỉ áp dụng cho các mã đủ số; chưa thể kết luận cho mã thiếu dữ liệu.")
    if phep == "so_sanh" and len(ket_qua.get("bang", [])) < 2:
        cau.append("Chưa đủ hai mã để so sánh; số hiện có chỉ để tham khảo.")
    for d in ket_qua.get("bang", []):
        ma, nam = d["ma"], d["nam"]
        if phep == "lai_duong_tien_am":
            # Giữ khả năng đọc kết quả cũ trước khi hợp đồng đổi tên trường.
            tien = d.get("tien_thuan_hdkd_dong", d.get("tien_kinh_doanh_dong"))
            cau.append(f"{ma} năm {nam}: lợi nhuận sau thuế {tien_ty(d['loi_nhuan_sau_thue_dong'])}, tiền từ hoạt động kinh doanh {tien_ty(tien)}. Cần đọc báo cáo lưu chuyển tiền tệ để tìm hiểu thêm.")
        elif phep == "doanh_thu_tang_bien_giam":
            cau.append(f"{ma}: doanh thu tăng từ {tien_ty(d['doanh_thu_goc_dong'])} ({d['nam_goc']}) lên {tien_ty(d['doanh_thu_sau_dong'])} ({nam}); tỷ lệ lãi gộp giảm từ {dinh_dang_so(d['bien_goc_pct'])}% xuống {dinh_dang_so(d['bien_sau_pct'])}%, giảm {dinh_dang_so(abs(d['chenh_bien_diem_pct']))} điểm phần trăm.")
        elif phep == "tang_truong":
            pct = d.get("tang_truong_pct")
            ty_le = (f"Mức tăng/giảm {dinh_dang_so(pct)}%." if pct is not None
                     else "Không tính tăng trưởng phần trăm do năm gốc không dương.")
            if yc.get("kieu_tang_giam") == "tien":
                ty_le = ""
            cau.append(f"{ma}: {TEN_CHI_TIEU.get(yc.get('chi_tieu'), 'Chỉ tiêu')} từ {tien_ty(d['gia_tri_goc_dong'])} ({d['nam_goc']}) đến {tien_ty(d['gia_tri_sau_dong'])} ({nam}); chênh lệch {tien_ty(d['chenh_lech_dong'])}. {ty_le}")
        elif phep == "loc_dieu_kien":
            mo_ta = []
            if "loi_nhuan_sau_thue_dong" in d:
                mo_ta.append("lợi nhuận sau thuế " + tien_ty(d["loi_nhuan_sau_thue_dong"]))
            if "tien_thuan_hdkd_dong" in d:
                mo_ta.append("tiền từ hoạt động kinh doanh " + tien_ty(d["tien_thuan_hdkd_dong"]))
            if "doanh_thu_goc_dong" in d:
                mo_ta.append(f"doanh thu từ {tien_ty(d['doanh_thu_goc_dong'])} ({d['nam_goc']}) lên {tien_ty(d['doanh_thu_sau_dong'])} ({nam})")
            if "bien_goc_pct" in d:
                mo_ta.append(f"tỷ lệ lãi gộp từ {dinh_dang_so(d['bien_goc_pct'])}% ({d['nam_goc']}) xuống {dinh_dang_so(d['bien_sau_pct'])}% ({nam}), chênh {dinh_dang_so(d['chenh_bien_diem_pct'])} điểm phần trăm")
            cau.append(f"{ma} năm {nam} thỏa các điều kiện đã chọn: " + "; ".join(mo_ta) + ".")
        else:
            hang = f", hạng {d['hang']} trong các mã đã chọn" if "hang" in d else ""
            cau.append(f"{ma} năm {nam}: {TEN_CHI_TIEU.get(yc.get('chi_tieu'), 'Chỉ tiêu')} {tien_ty(d['gia_tri_dong'])}{hang}.")
    if not ket_qua.get("bang"):
        if trang_thai == "tra_loi":
            cau.append("Đã kiểm tra đủ các mã đã chọn, không có mã thỏa điều kiện.")
        else:
            cau.append("Chưa đủ cơ sở để kết luận không có mã thỏa điều kiện.")
    return cau
