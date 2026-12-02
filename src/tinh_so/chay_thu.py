"""Chạy từ gốc dự án bằng python -m src.tinh_so.chay_thu."""

import json

import pandas as pd

from .tra_loi import tra_loi


def tao_du_lieu_mau():
    """Số minh họa, nguồn chỉ vị trí trong bảng mô phỏng."""
    cac_dong = []
    cac_nguon = []
    chi_tieu = [
        "doanh_thu_thuan", "loi_nhuan_gop",
        "loi_nhuan_sau_thue", "tien_thuan_hdkd",
    ]
    cac_so = {
        2024: [100, 25, 8, 6],
        2025: [120, 24, 9, -3],
    }
    for nam, cac_gia_tri in cac_so.items():
        for ten, so in zip(chi_tieu, cac_gia_tri):
            ma_nguon = f"MINH_HOA_A_{nam}_{ten}"
            cac_dong.append({
                "ma": "A", "nam": nam, "pham_vi": "hop_nhat",
                "chi_tieu": ten, "gia_tri_dong": so * 1_000_000_000,
                "ma_nguon": ma_nguon,
            })
            cac_nguon.append({
                "ma_nguon": ma_nguon, "tai_lieu": "Bảng công ty A, số minh họa",
                "duong_dan": "AGENTS.md", "trang": 1,
                "dong": ten, "cot": str(nam), "don_vi_goc": "tỷ đồng",
            })
    return pd.DataFrame(cac_dong), pd.DataFrame(cac_nguon)


def main():
    so_lieu, nguon = tao_du_lieu_mau()
    cac_yeu_cau = [
        {"phep_tinh": "tang_truong", "cac_ma": ["A"], "chi_tieu": "doanh_thu_thuan",
         "nam_goc": 2024, "nam": 2025},
        {"phep_tinh": "doanh_thu_tang_bien_giam", "cac_ma": ["A"],
         "nam_goc": 2024, "nam": 2025},
        {"phep_tinh": "lai_duong_tien_am", "cac_ma": ["A"], "nam": 2025},
        {"phep_tinh": "tra_cuu", "cac_ma": ["A", "B"], "nam": 2025,
         "chi_tieu": "loi_nhuan_sau_thue"},
        {"can_hoi_lai": True,
         "cau_hoi_lam_ro": "Bạn muốn xem lợi nhuận gộp hay lợi nhuận sau thuế?"},
    ]
    for yeu_cau in cac_yeu_cau:
        ket_qua = tra_loi(yeu_cau, so_lieu, nguon, "MINH_HOA_v1")
        print(json.dumps(ket_qua, ensure_ascii=True, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
