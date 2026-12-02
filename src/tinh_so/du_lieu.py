"""Nạp và chuẩn hóa bảng số liệu, nguồn từ thư mục dữ liệu của Đức."""

from pathlib import Path

import pandas as pd


_DOI_TEN_SO_LIEU = {"ma_ck": "ma"}
_DOI_TEN_NGUON = {
    "ten_tai_lieu": "tai_lieu",
    "trang_pdf": "trang",
    "ten_dong": "dong",
    "cot_nam": "cot",
}


def chuan_hoa_du_lieu(so_lieu, nguon):
    """Đưa cột từ bảng CSV của Đức về đúng tên cột mà `tra_loi` sử dụng."""
    so = so_lieu.copy()
    ng = nguon.copy()

    for nguon_cot, dich_cot in _DOI_TEN_SO_LIEU.items():
        if dich_cot not in so.columns and nguon_cot in so.columns:
            so = so.rename(columns={nguon_cot: dich_cot})
    if "trang_thai" in so.columns:
        so = so.loc[so["trang_thai"].eq("hop_le")].copy()

    for nguon_cot, dich_cot in _DOI_TEN_NGUON.items():
        if dich_cot not in ng.columns and nguon_cot in ng.columns:
            ng = ng.rename(columns={nguon_cot: dich_cot})

    return so, ng


def nap_du_lieu(thu_muc_ban):
    """Đọc `so_lieu.csv` và `nguon.csv` từ thư mục bản dữ liệu (vd `data/v1`)."""
    thu_muc = Path(thu_muc_ban)
    so_lieu = pd.read_csv(thu_muc / "so_lieu.csv", encoding="utf-8-sig")
    nguon = pd.read_csv(thu_muc / "nguon.csv", encoding="utf-8-sig")
    return chuan_hoa_du_lieu(so_lieu, nguon)


def nap_danh_muc_ma(duong_dan_danh_muc="data/danh_muc.csv"):
    """Đọc danh sách mã công ty hợp lệ từ `danh_muc.csv`."""
    bang = pd.read_csv(duong_dan_danh_muc, encoding="utf-8-sig")
    cong_ty = bang.loc[bang["loai"].eq("cong_ty"), "ma_chuan"]
    return [str(ma).strip().upper() for ma in cong_ty.tolist()]
