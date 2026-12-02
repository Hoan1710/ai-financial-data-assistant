"""Xuất phiếu từ CSV thật: python -m src.phieu.xuat_du_lieu_that."""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
from html import escape
import json
from pathlib import Path

from src.tinh_so import nap_danh_muc_ma, nap_du_lieu, xu_ly_cau_hoi
from . import xuat_phieu

ROOT = Path(__file__).resolve().parents[2]
CAU_MAU = [
    ("so_sanh", "So sánh doanh thu thuần của MWG và FRT năm 2025?"),
    ("lai_duong_tien_am", "Trong MWG, FRT, PNJ, DGW năm 2025, mã nào vẫn có LNST dương mà tiền kinh doanh lại âm?"),
    ("bien_giam", "Trong MWG, FRT, PNJ, DGW, mã nào năm 2024 có doanh thu thuần tăng so với 2023 nhưng tỷ lệ lãi gộp giảm?"),
    ("khong_khop", "Trong MWG, FRT, PNJ, DGW năm 2023, mã nào vẫn có LNST dương mà tiền kinh doanh lại âm?"),
]


def xuat_bo_phieu(thu_muc_ban, thu_muc_xuat, *, cau_hoi=None, cac_ma=None):
    """Không chỉnh CSV; danh mục mỗi lượt lưu cả câu hỏi, kết quả và hash CSV."""
    thu_muc_ban = Path(thu_muc_ban).resolve()
    so, nguon = nap_du_lieu(thu_muc_ban)
    danh_muc = thu_muc_ban.parent / "danh_muc.csv"
    ma_hop_le = nap_danh_muc_ma(danh_muc) if danh_muc.exists() else sorted(so.ma.unique())
    cac_ma = cac_ma or ma_hop_le
    ban = thu_muc_ban.name
    if "ban_du_lieu" in so.columns and set(so.ban_du_lieu) != {ban}:
        raise ValueError("Tên bản trong CSV khác tên thư mục dữ liệu.")
    noi = Path(thu_muc_xuat)
    noi.mkdir(parents=True, exist_ok=True)
    luc = datetime.now(timezone.utc)
    ds = []
    truoc = None
    cau_chay = [("cau_rieng", cau_hoi)] if cau_hoi else CAU_MAU + [("hoi_tiep", "Còn năm 2024 thì sao?")]
    # Câu hỏi tiếp nối điều kiện ở câu khong_khop, đổi từ 2023 sang 2024.
    for loai, cau in cau_chay:
        phan_hoi = xu_ly_cau_hoi(cau, so, nguon, ban, ma_dang_chon=cac_ma,
                                 ma_hop_le=ma_hop_le, yeu_cau_truoc=truoc if loai == "hoi_tiep" else None)
        k = phan_hoi["ket_qua"]
        if not cau_hoi and k["trang_thai"] != "tra_loi":
            raise ValueError(f"Câu mẫu {loai} chưa trả kết quả: {k['thong_bao']}")
        tep = xuat_phieu(k, noi, cau, luc_xuat=luc)
        ds.append({"loai": loai, "cau_hoi": cau, "tep": tep.name, "ket_qua": k})
        truoc = phan_hoi["hieu_cau"].get("yeu_cau")
    thong_tin = {
        "ban_du_lieu": ban, "thoi_diem_xuat_utc": luc.isoformat(),
        "so_o_hop_le": len(so), "so_nguon": len(nguon),
        "cac_ma": sorted(so.ma.unique()), "cac_nam": sorted(int(n) for n in so.nam.unique()),
        "sha256_csv": {ten: sha256((thu_muc_ban / ten).read_bytes()).hexdigest() for ten in ["so_lieu.csv", "nguon.csv"]},
        "cac_phieu": ds,
    }
    # Tên riêng cho cả danh mục/index, lần chạy sau không ghi đè bộ đã bàn giao.
    nhan = tep.stem.rsplit("_", 1)[-1]
    ten_bo = f"{luc:%Y%m%dT%H%M%S}_{nhan}"
    manifest = noi / f"danh_muc_{ten_bo}.json"
    manifest.write_text(json.dumps(thong_tin, ensure_ascii=False, allow_nan=False, indent=2), encoding="utf-8")
    links = "".join(f'<li><a href="{escape(d["tep"], quote=True)}">{escape(d["cau_hoi"])}</a> — đủ số {d["ket_qua"]["do_phu"]["du"]}/{d["ket_qua"]["do_phu"]["tong"]} mã</li>' for d in ds)
    index = noi / f"index_{ten_bo}.html"
    index.write_text('<!doctype html><html lang="vi"><meta charset="utf-8"><title>Phiếu dữ liệu thật</title>'
                     '<style>body{font:18px/1.65 Arial;max-width:1000px;margin:48px auto;padding:20px;color:#173b46}li{margin:18px 0}a{color:#155b65}</style>'
                     f'<h1>Phiếu từ dữ liệu thật — {escape(ban)}</h1><p>{len(so)} ô số hợp lệ, {len(nguon)} nguồn trong CSV của Đức. Các phiếu giữ số và nguồn tại lần xuất.</p>'
                     '<p>Số hiển thị theo tỷ đồng, làm tròn tối đa 4 chữ số thập phân. Vị trí nguồn và số đồng nằm trong từng phiếu.</p>'
                     f'<ol>{links}</ol><p><a href="{manifest.name}">Bản kết quả và mã kiểm tra CSV</a></p></html>', encoding="utf-8")
    return index, manifest


def main():
    parser = argparse.ArgumentParser(description="Xuất phiếu HTML từ CSV thật của Đức.")
    parser.add_argument("--du-lieu", default=str(ROOT / "data/v1"))
    parser.add_argument("--thu-muc", default=str(ROOT / "ban_nop/phieu_that"))
    parser.add_argument("--cau-hoi", help="Chỉ xuất một câu hỏi; bỏ trống để chạy bộ năm phiếu.")
    parser.add_argument("--ma", nargs="+", help="Mã đang chọn khi câu hỏi không nêu mã.")
    args = parser.parse_args()
    index, manifest = xuat_bo_phieu(args.du_lieu, args.thu_muc, cau_hoi=args.cau_hoi, cac_ma=args.ma)
    print("Da xuat phieu that. Mo: " + str(index))
    print("Danh muc: " + str(manifest))


if __name__ == "__main__":
    main()
