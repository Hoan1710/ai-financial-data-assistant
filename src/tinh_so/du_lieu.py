"""Nạp và chuẩn hóa bảng số liệu, nguồn từ thư mục dữ liệu (v1 / v2)."""

from pathlib import Path

import pandas as pd


ROOT_DIR = Path(__file__).resolve().parents[2]
DANH_MUC_MAC_DINH = ROOT_DIR / "data" / "danh_muc.csv"

CHI_TIEU_MAC_DINH = frozenset({
    "doanh_thu_thuan",
    "loi_nhuan_gop",
    "loi_nhuan_sau_thue",
    "tien_thuan_hdkd",
})

_DOI_TEN_SO_LIEU = {"ma_ck": "ma"}
_DOI_TEN_NGUON = {
    "ten_tai_lieu": "tai_lieu",
    "trang_pdf": "trang",
    "ten_dong": "dong",
    "cot_nam": "cot",
}


def chuan_hoa_du_lieu(so_lieu, nguon):
    """Đưa cột từ bảng CSV về đúng tên cột chuẩn mà `tra_loi` và sandbox sử dụng.

    Giữ nguyên cột tùy chọn `tep_pdf_cuc_bo` trong `nguon` nếu tồn tại để
    UI và Phiếu HTML đọc trực tiếp.
    """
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
    if "tep_pdf_cuc_bo" in ng.columns:
        ng["tep_pdf_cuc_bo"] = ng["tep_pdf_cuc_bo"].fillna("").map(lambda x: str(x).strip())

    return so, ng


def nap_du_lieu(thu_muc_ban):
    """Đọc `so_lieu.csv` và `nguon.csv` từ thư mục bản dữ liệu (vd `data/v1`, `data/v2`)."""
    thu_muc = Path(thu_muc_ban)
    so_lieu = pd.read_csv(thu_muc / "so_lieu.csv", encoding="utf-8-sig")
    nguon = pd.read_csv(thu_muc / "nguon.csv", encoding="utf-8-sig")
    return chuan_hoa_du_lieu(so_lieu, nguon)


def nap_danh_muc_ma(duong_dan_danh_muc=None):
    """Đọc danh sách mã công ty hợp lệ từ `danh_muc.csv`."""
    duong_dan = Path(duong_dan_danh_muc) if duong_dan_danh_muc is not None else DANH_MUC_MAC_DINH
    bang = pd.read_csv(duong_dan, encoding="utf-8-sig")
    cong_ty = bang.loc[bang["loai"].eq("cong_ty"), "ma_chuan"]
    return [str(ma).strip().upper() for ma in cong_ty.tolist()]


def nap_danh_muc_chi_tieu(duong_dan_danh_muc=None):
    """Đọc động tập mã chỉ tiêu hợp lệ (`loai == 'chi_tieu'`) từ `danh_muc.csv`.

    Luôn hợp nhất với 4 chỉ tiêu mặc định của `v1` để bảo toàn tương thích ngược.
    """
    duong_dan = Path(duong_dan_danh_muc) if duong_dan_danh_muc is not None else DANH_MUC_MAC_DINH
    ket_qua = set(CHI_TIEU_MAC_DINH)
    if not duong_dan.is_file():
        return ket_qua
    bang = pd.read_csv(duong_dan, encoding="utf-8-sig")
    if "loai" in bang.columns and "ma_chuan" in bang.columns:
        chi_tieu = bang.loc[bang["loai"].eq("chi_tieu"), "ma_chuan"].dropna()
        ket_qua.update(str(ct).strip() for ct in chi_tieu.tolist() if str(ct).strip())
    return ket_qua
