"""Nhận yêu cầu đã hiểu, tính trên Pandas và trả dữ liệu có thể xuất JSON."""

from copy import deepcopy
from datetime import datetime, timezone
import math
from numbers import Real

import pandas as pd

from .du_lieu import CHI_TIEU_MAC_DINH, nap_danh_muc_chi_tieu
from .phep_tinh import tang_truong, ty_le_lai_gop


CHI_TIEU = nap_danh_muc_chi_tieu()
COT_NGUON_TUY_CHON = ("tep_pdf_cuc_bo",)
PHEP_TINH = {
    "tra_cuu", "so_sanh", "xep_hang", "tang_truong",
    "lai_duong_tien_am", "doanh_thu_tang_bien_giam", "loc_dieu_kien",
}
DIEU_KIEN_CHI_TIEU = {
    "lnst_duong": ["loi_nhuan_sau_thue"],
    "tien_kinh_doanh_am": ["tien_thuan_hdkd"],
    "doanh_thu_tang": ["doanh_thu_thuan"],
    "ty_le_lai_gop_giam": ["doanh_thu_thuan", "loi_nhuan_gop"],
}
COT_SO = {
    "ma", "nam", "pham_vi", "chi_tieu", "gia_tri_dong", "ma_nguon",
}
COT_NGUON = {"ma_nguon", "tai_lieu", "duong_dan", "trang", "dong", "cot", "don_vi_goc"}


def _kiem_tra_yeu_cau(yeu_cau):
    if not isinstance(yeu_cau, dict):
        raise ValueError("Yêu cầu phải là một bảng thông tin dạng dict.")
    if yeu_cau.get("phep_tinh") not in PHEP_TINH:
        raise ValueError("Phép tính chưa được hỗ trợ.")
    cac_ma = yeu_cau.get("cac_ma")
    if not isinstance(cac_ma, list) or not cac_ma:
        raise ValueError("Cần danh sách mã công ty.")
    if any(not isinstance(ma, str) or not ma.strip() for ma in cac_ma):
        raise ValueError("Mỗi mã công ty phải là chữ có nội dung.")
    if len(set(cac_ma)) != len(cac_ma):
        raise ValueError("Danh sách mã đang bị trùng.")
    if any(ma != ma.strip().upper() for ma in cac_ma):
        raise ValueError("Mã công ty cần viết hoa và bỏ khoảng trắng ở hai đầu.")
    phep = yeu_cau["phep_tinh"]
    dieu_kien = yeu_cau.get("dieu_kien") or []
    if phep == "loc_dieu_kien":
        if (not isinstance(dieu_kien, list) or not dieu_kien
                or any(dk not in DIEU_KIEN_CHI_TIEU for dk in dieu_kien)):
            raise ValueError("Điều kiện lọc chưa hợp lệ.")
    can_hai_nam = (
        phep in {"tang_truong", "doanh_thu_tang_bien_giam"}
        or (phep == "loc_dieu_kien" and bool({"doanh_thu_tang", "ty_le_lai_gop_giam"} & set(dieu_kien)))
    )
    cac_truong_nam = ["nam_goc", "nam"] if can_hai_nam else ["nam"]
    for truong in cac_truong_nam:
        nam = yeu_cau.get(truong)
        if type(nam) is not int or not 1900 <= nam <= 2200:
            raise ValueError(f"Cần {truong} là số nguyên từ 1900 đến 2200.")
    if can_hai_nam and yeu_cau["nam_goc"] >= yeu_cau["nam"]:
        raise ValueError("Năm gốc phải nhỏ hơn năm được so sánh.")
    if phep in {"tra_cuu", "so_sanh", "xep_hang", "tang_truong"}:
        if yeu_cau.get("chi_tieu") not in nap_danh_muc_chi_tieu():
            raise ValueError("Cần một chỉ tiêu trong danh mục đã thống nhất.")
    if phep == "xep_hang":
        so_hang = yeu_cau.get("so_hang")
        if type(so_hang) is not int or so_hang < 1:
            raise ValueError("Số hạng cần lấy phải là số nguyên dương.")
    if phep == "so_sanh" and len(cac_ma) < 2:
        raise ValueError("Cần ít nhất hai mã để so sánh.")


def _kiem_tra_du_lieu(so_lieu, nguon, ban_du_lieu):
    if not isinstance(ban_du_lieu, str) or not ban_du_lieu.strip():
        raise ValueError("Cần tên bản dữ liệu.")
    if not isinstance(so_lieu, pd.DataFrame) or not isinstance(nguon, pd.DataFrame):
        raise ValueError("Số liệu và nguồn phải là hai bảng Pandas.")
    if so_lieu.columns.duplicated().any() or nguon.columns.duplicated().any():
        raise ValueError("Bảng có tên cột trùng nhau.")
    if not COT_SO.issubset(so_lieu.columns) or not COT_NGUON.issubset(nguon.columns):
        raise ValueError("Bảng đang thiếu cột. Xem mau_ban_giao.md.")
    if so_lieu[list(COT_SO)].isna().any().any() or nguon[list(COT_NGUON)].isna().any().any():
        raise ValueError("Dòng đã có số cần đủ thông tin. Bỏ dòng thiếu số và ghi lý do ở bảng theo dõi.")
    for cot in COT_SO - {"nam", "gia_tri_dong"}:
        if not so_lieu[cot].map(lambda x: isinstance(x, str) and bool(x.strip())).all():
            raise ValueError(f"Cột {cot} cần là chữ có nội dung.")
    for cot in COT_NGUON - {"trang"}:
        if not nguon[cot].map(lambda x: isinstance(x, str) and bool(x.strip())).all():
            raise ValueError(f"Cột nguồn {cot} cần là chữ có nội dung.")
    if not so_lieu["ma"].map(lambda x: x == x.strip().upper()).all():
        raise ValueError("Mã trong bảng cần viết hoa và bỏ khoảng trắng ở hai đầu.")
    if not so_lieu["pham_vi"].eq("hop_nhat").all():
        raise ValueError("Bản hiện tại dùng số hợp nhất cả năm.")
    if not so_lieu["chi_tieu"].isin(nap_danh_muc_chi_tieu()).all():
        raise ValueError("Bảng có chỉ tiêu ngoài danh mục.")
    for cot in ["nam", "gia_tri_dong"]:
        hop_le = so_lieu[cot].map(
            lambda x: isinstance(x, Real) and not isinstance(x, bool) and math.isfinite(x)
        )
        if not hop_le.all():
            raise ValueError(f"Cột {cot} cần số hữu hạn.")
    if not so_lieu["nam"].map(lambda x: x == int(x) and 1900 <= x <= 2200).all():
        raise ValueError("Năm trong bảng phải là số nguyên hợp lệ.")
    if not nguon["trang"].map(
        lambda x: isinstance(x, Real) and not isinstance(x, bool)
        and math.isfinite(x) and x >= 1 and x == int(x)
    ).all():
        raise ValueError("Trang nguồn phải là số nguyên dương, tính từ 1.")
    if so_lieu.duplicated(["ma", "nam", "pham_vi", "chi_tieu"]).any():
        raise ValueError("Trùng mã–năm–phạm vi–chỉ tiêu. Cần chọn một số đã đối chiếu.")
    if nguon["ma_nguon"].duplicated().any():
        raise ValueError("Mã nguồn phải duy nhất.")
    if not so_lieu["ma_nguon"].isin(nguon["ma_nguon"]).all():
        raise ValueError("Có số đang trỏ tới mã nguồn không tồn tại.")


def _tao_phan_hoi(yeu_cau, ban_du_lieu):
    return {
        "trang_thai": "tra_loi",
        "thong_bao": "",
        "yeu_cau": deepcopy(yeu_cau),
        "ban_du_lieu": ban_du_lieu,
        "thoi_diem_utc": datetime.now(timezone.utc).isoformat(),
        "bang": [],
        "cac_ma_da_kiem": [],
        "thieu_du_lieu": [],
        "khong_du_dieu_kien": [],
        "do_phu": {"du": 0, "tong": 0},
        "so_lieu_da_dung": [],
        "nguon": [],
        "buoc_tinh": [],
        "don_vi": {"tien": "VND", "ty_le": "phan_tram", "chenh_ty_le": "diem_phan_tram"},
    }


def tra_loi(yeu_cau, so_lieu, nguon, ban_du_lieu):
    """Không sửa bảng đầu vào. Dữ liệu lỗi trả phản hồi, không tính trên bản lỗi."""
    ket_qua = _tao_phan_hoi(yeu_cau, ban_du_lieu)
    if isinstance(yeu_cau, dict) and yeu_cau.get("can_hoi_lai"):
        cau_hoi = yeu_cau.get("cau_hoi_lam_ro")
        if isinstance(cau_hoi, str) and cau_hoi.strip():
            ket_qua.update(trang_thai="hoi_lai", thong_bao=cau_hoi.strip())
        else:
            ket_qua.update(trang_thai="yeu_cau_loi", thong_bao="Cần câu hỏi làm rõ.")
        return ket_qua
    if isinstance(yeu_cau, dict) and yeu_cau.get("ngoai_pham_vi"):
        thong_bao = yeu_cau.get("thong_bao")
        if isinstance(thong_bao, str) and thong_bao.strip():
            ket_qua.update(trang_thai="ngoai_pham_vi", thong_bao=thong_bao.strip())
        else:
            ket_qua.update(trang_thai="ngoai_pham_vi", thong_bao="Yêu cầu nằm ngoài phạm vi hỗ trợ.")
        return ket_qua
    try:
        _kiem_tra_yeu_cau(yeu_cau)
    except ValueError as loi:
        ket_qua.update(trang_thai="yeu_cau_loi", thong_bao=str(loi))
        return ket_qua
    try:
        _kiem_tra_du_lieu(so_lieu, nguon, ban_du_lieu)
    except ValueError as loi:
        ket_qua.update(trang_thai="du_lieu_loi", thong_bao=str(loi))
        return ket_qua

    phep = yeu_cau["phep_tinh"]
    cac_ma = yeu_cau["cac_ma"]
    nam = yeu_cau["nam"]
    nam_goc = yeu_cau.get("nam_goc")
    cac_nam = [nam]
    cac_chi_tieu = [yeu_cau.get("chi_tieu")]
    if phep == "lai_duong_tien_am":
        cac_chi_tieu = ["loi_nhuan_sau_thue", "tien_thuan_hdkd"]
    if phep == "doanh_thu_tang_bien_giam":
        cac_chi_tieu = ["doanh_thu_thuan", "loi_nhuan_gop"]
    if phep == "loc_dieu_kien":
        cac_chi_tieu = sorted({
            ct for dk in yeu_cau["dieu_kien"] for ct in DIEU_KIEN_CHI_TIEU[dk]
        })
    if (phep in {"tang_truong", "doanh_thu_tang_bien_giam"}
            or (phep == "loc_dieu_kien" and nam_goc is not None)):
        cac_nam = [nam_goc, nam]

    # Các bước được ghi bằng đúng phép lọc và thứ tự xử lý ở đây.
    duoc_chon = so_lieu.loc[
        so_lieu["ma"].isin(cac_ma)
        & so_lieu["nam"].isin(cac_nam)
        & so_lieu["chi_tieu"].isin(cac_chi_tieu)
        & so_lieu["pham_vi"].eq("hop_nhat")
    ].copy()
    ket_qua["buoc_tinh"].append({
        "pandas": "so_lieu.loc[so_lieu['ma'].isin(cac_ma) & so_lieu['nam'].isin(cac_nam) & so_lieu['chi_tieu'].isin(cac_chi_tieu) & so_lieu['pham_vi'].eq('hop_nhat')]",
        "tham_so": {"cac_ma": cac_ma, "cac_nam": cac_nam, "cac_chi_tieu": cac_chi_tieu},
    })
    ket_qua["so_lieu_da_dung"] = duoc_chon[list(sorted(COT_SO))].to_dict("records")
    cot_nguon_xuat = sorted(COT_NGUON) + [
        c for c in COT_NGUON_TUY_CHON if c in nguon.columns
    ]
    nguon_chon = nguon.loc[nguon["ma_nguon"].isin(duoc_chon["ma_nguon"]), cot_nguon_xuat].copy()
    for c in COT_NGUON_TUY_CHON:
        if c in nguon_chon.columns:
            nguon_chon[c] = nguon_chon[c].fillna("")
    ket_qua["nguon"] = nguon_chon.to_dict("records")
    theo_khoa = duoc_chon.set_index(["ma", "nam", "chi_tieu"])
    cac_gia_tri = theo_khoa["gia_tri_dong"].to_dict()
    ket_qua["do_phu"]["tong"] = len(cac_ma)
    for ma in cac_ma:
        thieu = [
            {"nam": ky, "chi_tieu": chi_tieu}
            for ky in cac_nam for chi_tieu in cac_chi_tieu
            if (ma, ky, chi_tieu) not in theo_khoa.index
        ]
        if thieu:
            ket_qua["thieu_du_lieu"].append({"ma": ma, "cac_o": thieu})
            continue
        ket_qua["cac_ma_da_kiem"].append(ma)
        ket_qua["do_phu"]["du"] += 1
        gia_tri = {
            (ky, chi_tieu): cac_gia_tri[(ma, ky, chi_tieu)]
            for ky in cac_nam for chi_tieu in cac_chi_tieu
        }
        dong = {"ma": ma, "nam": nam}
        if phep in {"tra_cuu", "so_sanh", "xep_hang"}:
            dong["gia_tri_dong"] = gia_tri[(nam, cac_chi_tieu[0])]
        elif phep == "tang_truong":
            goc = gia_tri[(nam_goc, cac_chi_tieu[0])]
            sau = gia_tri[(nam, cac_chi_tieu[0])]
            chenh, ty_le, ghi_chu = tang_truong(goc, sau)
            dong.update(nam_goc=nam_goc, gia_tri_goc_dong=goc, gia_tri_sau_dong=sau,
                        chenh_lech_dong=chenh, tang_truong_pct=ty_le, ghi_chu=ghi_chu)
            if ty_le is None:
                ket_qua["khong_du_dieu_kien"].append({"ma": ma, "ly_do": ghi_chu})
        elif phep == "lai_duong_tien_am":
            lai = gia_tri[(nam, "loi_nhuan_sau_thue")]
            tien = gia_tri[(nam, "tien_thuan_hdkd")]
            if not (lai > 0 and tien < 0):
                continue
            dong.update(loi_nhuan_sau_thue_dong=lai, tien_thuan_hdkd_dong=tien)
        elif phep == "loc_dieu_kien":
            ds_dk = set(yeu_cau["dieu_kien"])
            hop_le = True
            if "lnst_duong" in ds_dk:
                lai = gia_tri[(nam, "loi_nhuan_sau_thue")]
                dong["loi_nhuan_sau_thue_dong"] = lai
                hop_le = hop_le and lai > 0
            if "tien_kinh_doanh_am" in ds_dk:
                tien = gia_tri[(nam, "tien_thuan_hdkd")]
                dong["tien_thuan_hdkd_dong"] = tien
                hop_le = hop_le and tien < 0
            if "doanh_thu_tang" in ds_dk:
                dt_goc = gia_tri[(nam_goc, "doanh_thu_thuan")]
                dt_sau = gia_tri[(nam, "doanh_thu_thuan")]
                dong.update(nam_goc=nam_goc, doanh_thu_goc_dong=dt_goc, doanh_thu_sau_dong=dt_sau)
                hop_le = hop_le and dt_sau > dt_goc
            if "ty_le_lai_gop_giam" in ds_dk:
                dt_goc = gia_tri[(nam_goc, "doanh_thu_thuan")]
                dt_sau = gia_tri[(nam, "doanh_thu_thuan")]
                bien_goc = ty_le_lai_gop(dt_goc, gia_tri[(nam_goc, "loi_nhuan_gop")])
                bien_sau = ty_le_lai_gop(dt_sau, gia_tri[(nam, "loi_nhuan_gop")])
                if bien_goc is None or bien_sau is None:
                    ket_qua["khong_du_dieu_kien"].append({
                        "ma": ma, "ly_do": "Doanh thu của ít nhất một năm bằng 0 hoặc âm."
                    })
                    continue
                dong.update(nam_goc=nam_goc, bien_goc_pct=bien_goc,
                            bien_sau_pct=bien_sau, chenh_bien_diem_pct=bien_sau - bien_goc)
                hop_le = hop_le and bien_sau < bien_goc
            if not hop_le:
                continue
        else:
            doanh_thu_goc = gia_tri[(nam_goc, "doanh_thu_thuan")]
            doanh_thu_sau = gia_tri[(nam, "doanh_thu_thuan")]
            bien_goc = ty_le_lai_gop(doanh_thu_goc, gia_tri[(nam_goc, "loi_nhuan_gop")])
            bien_sau = ty_le_lai_gop(doanh_thu_sau, gia_tri[(nam, "loi_nhuan_gop")])
            if bien_goc is None or bien_sau is None:
                ket_qua["khong_du_dieu_kien"].append({
                    "ma": ma, "ly_do": "Doanh thu của ít nhất một năm bằng 0 hoặc âm."
                })
                continue
            if not (doanh_thu_sau > doanh_thu_goc and bien_sau < bien_goc):
                continue
            dong.update(nam_goc=nam_goc, doanh_thu_goc_dong=doanh_thu_goc,
                        doanh_thu_sau_dong=doanh_thu_sau, bien_goc_pct=bien_goc,
                        bien_sau_pct=bien_sau, chenh_bien_diem_pct=bien_sau - bien_goc)
        ket_qua["bang"].append(dong)

    if phep in {"so_sanh", "xep_hang"} and ket_qua["bang"]:
        bang = pd.DataFrame(ket_qua["bang"]).sort_values(
            ["gia_tri_dong", "ma"], ascending=[False, True], kind="stable"
        )
        bang["hang"] = bang["gia_tri_dong"].rank(method="min", ascending=False).astype(int)
        if phep == "xep_hang":
            vi_tri_cuoi = min(yeu_cau["so_hang"], len(bang)) - 1
            nguong = bang.iloc[vi_tri_cuoi]["gia_tri_dong"]
            bang = bang.loc[bang["gia_tri_dong"].ge(nguong)]
        ket_qua["bang"] = bang.to_dict("records")
        ket_qua["buoc_tinh"].append({
            "pandas": "bang.sort_values(['gia_tri_dong', 'ma'], ascending=[False, True]); bang['gia_tri_dong'].rank(method='min', ascending=False)",
            "tham_so": {"so_hang": yeu_cau.get("so_hang"), "giu_dong_hang": True},
        })
    ket_qua["buoc_tinh"].append({
        "phep_tinh": phep,
        "cong_thuc": {
            "tra_cuu": "Lấy giá trị tại mã, năm và chỉ tiêu đã chọn.",
            "so_sanh": "Xếp giảm dần theo giá trị, các mã bằng nhau có cùng hạng.",
            "xep_hang": "Lấy các vị trí đầu, giữ tất cả mã bằng giá trị ở vị trí cuối.",
            "tang_truong": "(sau - gốc) / gốc * 100 khi gốc > 0; chênh tiền = sau - gốc.",
            "lai_duong_tien_am": "loi_nhuan_sau_thue > 0 và tien_thuan_hdkd < 0.",
            "doanh_thu_tang_bien_giam": "Doanh thu hai năm > 0; doanh thu sau > trước; (lãi gộp / doanh thu * 100) sau < trước.",
            "loc_dieu_kien": "Lọc các mã thỏa mãn tất cả điều kiện đã chọn.",
        }[phep],
    })
    if ket_qua["thieu_du_lieu"]:
        ket_qua["trang_thai"] = "thieu_du_lieu"
        ket_qua["thong_bao"] = "Kết quả chỉ xét các mã có đủ số. Xem danh sách ô thiếu."
    elif ket_qua["khong_du_dieu_kien"]:
        ket_qua["trang_thai"] = "khong_du_dieu_kien"
        ket_qua["thong_bao"] = "Có mã chưa thể tính tỷ lệ. Xem số gốc và lý do."
    elif not ket_qua["bang"]:
        ket_qua["thong_bao"] = "Đã kiểm tra đủ các mã đã chọn, không có mã thỏa điều kiện."
    else:
        ket_qua["thong_bao"] = "Kết quả trong các mã đã chọn."
    return ket_qua
