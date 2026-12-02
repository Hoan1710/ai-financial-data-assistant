"""Kiểm tra nạp dữ liệu thật của Đức và nối luồng từ `src.hieu_cau` sang `src.tinh_so`."""

import csv
import json
from pathlib import Path
import unittest

from src.hieu_cau.doc_cau_hoi import doc_cau_hoi

from .du_lieu import nap_danh_muc_ma, nap_du_lieu
from .ket_noi import chuyen_yeu_cau, xu_ly_cau_hoi


ROOT = Path(__file__).resolve().parents[2]


class KiemTraKetNoi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.so, cls.nguon = nap_du_lieu(ROOT / "data" / "v1")
        cls.ma_hop_le = nap_danh_muc_ma(ROOT / "data" / "danh_muc.csv")

    def test_nap_du_lieu_that_du_48_vi_tri(self):
        self.assertEqual(len(self.so), 48)
        self.assertEqual(len(self.nguon), 48)
        self.assertEqual(set(self.ma_hop_le), {"MWG", "FRT", "PNJ", "DGW"})

    def test_chay_20_cau_cong_khai_tren_du_lieu_that(self):
        csv_path = ROOT / "src" / "hieu_cau" / "cau_thu.csv"
        with csv_path.open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(len(rows), 20)
        for row in rows:
            with self.subTest(ma_cau=row["ma_cau"]):
                kq = xu_ly_cau_hoi(
                    row["cau_hoi"],
                    self.so,
                    self.nguon,
                    "v1",
                    ma_dang_chon=json.loads(row["ma_dang_chon"]),
                    yeu_cau_truoc=json.loads(row["yeu_cau_truoc"]),
                    bat_dau_lai=(row["bat_dau_lai"] == "true"),
                    ma_hop_le=self.ma_hop_le,
                )
                hieu = kq["hieu_cau"]
                tinh = kq["ket_qua"]
                json.dumps(tinh, allow_nan=False)
                if hieu["trang_thai"] == "can_hoi_lai":
                    self.assertEqual(tinh["trang_thai"], "hoi_lai")
                elif hieu["trang_thai"] == "ngoai_pham_vi":
                    self.assertEqual(tinh["trang_thai"], "ngoai_pham_vi")
                else:
                    self.assertEqual(tinh["trang_thai"], "tra_loi")
                    self.assertEqual(tinh["do_phu"]["du"], tinh["do_phu"]["tong"])

    def test_so_that_mwg_va_loc_dieu_kien(self):
        kq_tra_cuu = xu_ly_cau_hoi(
            "Doanh thu thuần MWG năm 2025?",
            self.so,
            self.nguon,
            "v1",
            ma_hop_le=self.ma_hop_le,
        )["ket_qua"]
        self.assertEqual(kq_tra_cuu["bang"][0]["gia_tri_dong"], 155928145619367)
        self.assertEqual(len(kq_tra_cuu["nguon"]), 1)

        kq_loc = xu_ly_cau_hoi(
            "Trong MWG, FRT, PNJ, DGW năm 2025, công ty nào có lãi sau thuế dương nhưng tiền thuần từ hoạt động kinh doanh âm?",
            self.so,
            self.nguon,
            "v1",
            ma_hop_le=self.ma_hop_le,
        )["ket_qua"]
        self.assertEqual(kq_loc["trang_thai"], "tra_loi")
        self.assertEqual(kq_loc["do_phu"], {"du": 4, "tong": 4})

    def test_dieu_kien_don_le_hoat_dong(self):
        hieu = doc_cau_hoi("Lọc MWG năm 2024 có dòng tiền kinh doanh âm")
        yeu_cau = chuyen_yeu_cau(hieu)
        self.assertEqual(yeu_cau["phep_tinh"], "loc_dieu_kien")
        self.assertEqual(yeu_cau["dieu_kien"], ["tien_kinh_doanh_am"])


if __name__ == "__main__":
    unittest.main()
