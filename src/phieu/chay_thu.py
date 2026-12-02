"""python -m src.phieu.chay_thu --thu-muc ban_nop/phieu_mau"""

import argparse
import json
from pathlib import Path

from src.tinh_so.chay_thu import tao_du_lieu_mau
from src.tinh_so import tra_loi
from .xuat_phieu import xuat_phieu


def main():
    parser = argparse.ArgumentParser(description="Xuất các phiếu MINH HỌA từ bộ tính của Hoan.")
    parser.add_argument("--thu-muc", default="ban_nop/phieu_mau")
    args = parser.parse_args()
    so, nguon = tao_du_lieu_mau()
    vi_du = [
        ("du_so", {"phep_tinh": "lai_duong_tien_am", "cac_ma": ["A"], "nam": 2025}, "Năm 2025, mã nào có lãi nhưng tiền kinh doanh âm?"),
        ("thieu_so", {"phep_tinh": "lai_duong_tien_am", "cac_ma": ["A", "B"], "nam": 2025}, "Trong A và B năm 2025, mã nào có lãi nhưng tiền kinh doanh âm?"),
        ("khong_khop", {"phep_tinh": "lai_duong_tien_am", "cac_ma": ["A"], "nam": 2024}, "Năm 2024, mã nào có lãi nhưng tiền kinh doanh âm?"),
        ("bien_giam", {"phep_tinh": "doanh_thu_tang_bien_giam", "cac_ma": ["A"], "nam_goc": 2024, "nam": 2025}, "Mã nào có doanh thu tăng nhưng tỷ lệ lãi gộp giảm từ 2024 đến 2025?"),
    ]
    ds = []
    for ten, yc, cau in vi_du:
        k = tra_loi(yc, so, nguon, "MINH_HOA_v1")
        p = xuat_phieu(k, args.thu_muc, cau)
        ds.append({"loai": ten, "tep": p.name})
    moi = so.copy()
    moi.loc[(moi.nam == 2025) & (moi.chi_tieu == "loi_nhuan_sau_thue"), "gia_tri_dong"] = 10_000_000_000
    k = tra_loi(vi_du[0][1], moi, nguon, "MINH_HOA_v2")
    p = xuat_phieu(k, args.thu_muc, vi_du[0][2])
    ds.append({"loai": "ban_moi", "tep": p.name})
    Path(args.thu_muc, "danh_muc.json").write_text(json.dumps(ds, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Da xuat 5 phieu minh hoa. Xem danh_muc.json trong " + args.thu_muc)


if __name__ == "__main__":
    main()
