"""Cầu nối chuyển đầu ra của `src.hieu_cau.doc_cau_hoi` sang `src.tinh_so.tra_loi`."""

from src.hieu_cau.doc_cau_hoi import MA_MAC_DINH, doc_cau_hoi

from .tra_loi import tra_loi


def chuyen_yeu_cau(phan_hoi_hieu_cau, so_hang=None):
    """Chuyển dict theo mẫu `huong-de-xuat-0.1` sang yêu cầu của `tra_loi`."""
    if not isinstance(phan_hoi_hieu_cau, dict):
        raise ValueError("Phản hồi hiểu câu phải là dict.")

    trang_thai = phan_hoi_hieu_cau.get("trang_thai")
    thong_diep = phan_hoi_hieu_cau.get("thong_diep")
    if trang_thai == "can_hoi_lai":
        return {
            "can_hoi_lai": True,
            "cau_hoi_lam_ro": thong_diep or "Bạn vui lòng làm rõ yêu cầu.",
        }
    if trang_thai == "ngoai_pham_vi":
        return {
            "ngoai_pham_vi": True,
            "thong_bao": thong_diep or "Yêu cầu nằm ngoài phạm vi hỗ trợ.",
        }
    if trang_thai != "san_sang" or not isinstance(phan_hoi_hieu_cau.get("yeu_cau"), dict):
        raise ValueError("Phản hồi hiểu câu chưa ở trạng thái sẵn sàng.")

    yc = phan_hoi_hieu_cau["yeu_cau"]
    phep = yc.get("phep")
    cac_ma = list(yc.get("ma") or [])
    chi_tieu_ds = yc.get("chi_tieu") or []
    nam = yc.get("nam")
    nam_goc = yc.get("nam_goc")
    don_vi_tien = yc.get("don_vi_tien")

    ket_qua = {"cac_ma": cac_ma, "nam": nam}
    if don_vi_tien is not None:
        ket_qua["don_vi_hien_thi"] = don_vi_tien

    if phep in {"tra_cuu", "so_sanh"}:
        ket_qua["phep_tinh"] = phep
        ket_qua["chi_tieu"] = chi_tieu_ds[0]
        return ket_qua

    if phep == "xep_hang_giam":
        ket_qua["phep_tinh"] = "xep_hang"
        ket_qua["chi_tieu"] = chi_tieu_ds[0]
        ket_qua["so_hang"] = so_hang if so_hang is not None else len(cac_ma)
        return ket_qua

    if phep in {"tang_giam_tien", "tang_giam_phan_tram"}:
        ket_qua["phep_tinh"] = "tang_truong"
        ket_qua["chi_tieu"] = chi_tieu_ds[0]
        ket_qua["nam_goc"] = nam_goc
        ket_qua["kieu_tang_giam"] = "tien" if phep == "tang_giam_tien" else "phan_tram"
        return ket_qua

    if phep == "loc_dieu_kien":
        ds_dk = list(yc.get("dieu_kien") or [])
        dieu_kien = set(ds_dk)
        if dieu_kien == {"lnst_duong", "tien_kinh_doanh_am"}:
            ket_qua["phep_tinh"] = "lai_duong_tien_am"
            return ket_qua
        if dieu_kien == {"doanh_thu_tang", "ty_le_lai_gop_giam"}:
            ket_qua["phep_tinh"] = "doanh_thu_tang_bien_giam"
            ket_qua["nam_goc"] = nam_goc
            return ket_qua
        if ds_dk:
            ket_qua["phep_tinh"] = "loc_dieu_kien"
            ket_qua["dieu_kien"] = ds_dk
            if nam_goc is not None:
                ket_qua["nam_goc"] = nam_goc
            return ket_qua
        return {
            "ngoai_pham_vi": True,
            "thong_bao": "Yêu cầu lọc chưa có điều kiện cụ thể.",
        }

    raise ValueError(f"Chưa hỗ trợ phép tính: {phep}")


def xu_ly_cau_hoi(
    cau_hoi,
    so_lieu,
    nguon,
    ban_du_lieu,
    *,
    ma_dang_chon=None,
    yeu_cau_truoc=None,
    bat_dau_lai=False,
    ma_hop_le=MA_MAC_DINH,
    so_hang=None,
):
    """Chạy trọn luồng từ câu hỏi tiếng Việt đến kết quả Pandas và nguồn."""
    phan_hoi = doc_cau_hoi(
        cau_hoi,
        ma_dang_chon=ma_dang_chon,
        yeu_cau_truoc=yeu_cau_truoc,
        bat_dau_lai=bat_dau_lai,
        ma_hop_le=ma_hop_le,
    )
    yeu_cau_tinh = chuyen_yeu_cau(phan_hoi, so_hang=so_hang)
    ket_qua = tra_loi(yeu_cau_tinh, so_lieu, nguon, ban_du_lieu)
    return {"hieu_cau": phan_hoi, "ket_qua": ket_qua}
