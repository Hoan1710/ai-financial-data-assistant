"""Các ca ngăn lỗi số, nguồn và bản dữ liệu khi ghép với các phần khác."""

import json
import unittest

import pandas as pd

from .chay_thu import tao_du_lieu_mau
from .tra_loi import tra_loi


class KiemTraTinhSo(unittest.TestCase):
    def setUp(self):
        self.so, self.nguon = tao_du_lieu_mau()
        self.yeu_cau = {
            "phep_tinh": "tang_truong", "cac_ma": ["A"],
            "chi_tieu": "doanh_thu_thuan", "nam_goc": 2024, "nam": 2025,
        }

    def tinh(self, yeu_cau=None):
        return tra_loi(yeu_cau or self.yeu_cau, self.so, self.nguon, "MINH_HOA_v1")

    def test_tang_truong_va_nguon(self):
        ket_qua = self.tinh()
        self.assertEqual(ket_qua["bang"][0]["tang_truong_pct"], 20)
        self.assertEqual(ket_qua["bang"][0]["chenh_lech_dong"], 20_000_000_000)
        self.assertEqual(len(ket_qua["nguon"]), 2)
        self.assertEqual({x["nam"] for x in ket_qua["so_lieu_da_dung"]}, {2024, 2025})
        json.dumps(ket_qua, allow_nan=False)

    def test_thay_so_va_giu_phan_hoi_cu(self):
        truoc = self.tinh()
        self.so.loc[(self.so["nam"] == 2025) & self.so["chi_tieu"].eq("doanh_thu_thuan"),
                    "gia_tri_dong"] = 90_000_000_000
        sau = self.tinh()
        self.assertEqual(sau["bang"][0]["tang_truong_pct"], -10)
        self.assertEqual(truoc["bang"][0]["tang_truong_pct"], 20)
        self.assertEqual(self.tinh()["bang"], sau["bang"])

    def test_bien_giam_nam_diem(self):
        ket_qua = self.tinh({
            "phep_tinh": "doanh_thu_tang_bien_giam",
            "cac_ma": ["A"], "nam_goc": 2024, "nam": 2025,
        })
        self.assertEqual(ket_qua["bang"][0]["chenh_bien_diem_pct"], -5)
        self.assertEqual(len(ket_qua["nguon"]), 4)

    def test_lai_duong_tien_am_va_khong_co_ma_phu_hop(self):
        cau = {"phep_tinh": "lai_duong_tien_am", "cac_ma": ["A"], "nam": 2025}
        self.assertEqual(len(self.tinh(cau)["bang"]), 1)
        cau["nam"] = 2024
        ket_qua = self.tinh(cau)
        self.assertEqual(ket_qua["bang"], [])
        self.assertEqual(ket_qua["trang_thai"], "tra_loi")
        self.assertEqual(ket_qua["cac_ma_da_kiem"], ["A"])

    def test_thieu_ma_va_thieu_nam(self):
        self.yeu_cau["cac_ma"] = ["A", "B"]
        ket_qua = self.tinh()
        self.assertEqual(ket_qua["do_phu"], {"du": 1, "tong": 2})
        self.assertEqual(ket_qua["trang_thai"], "thieu_du_lieu")
        self.assertEqual(ket_qua["thieu_du_lieu"][0]["ma"], "B")
        self.so = self.so.loc[self.so["nam"].ne(2024)]
        ket_qua = self.tinh()
        self.assertEqual(ket_qua["bang"], [])
        self.assertEqual(ket_qua["thieu_du_lieu"][0]["cac_o"],
                         [{"nam": 2024, "chi_tieu": "doanh_thu_thuan"}])

    def test_nam_goc_khong_duong(self):
        for gia_tri in [0, -10_000_000_000]:
            with self.subTest(gia_tri=gia_tri):
                self.so.loc[(self.so["nam"] == 2024)
                            & self.so["chi_tieu"].eq("doanh_thu_thuan"),
                            "gia_tri_dong"] = gia_tri
                ket_qua = self.tinh()
                self.assertIsNone(ket_qua["bang"][0]["tang_truong_pct"])
                self.assertEqual(ket_qua["trang_thai"], "khong_du_dieu_kien")
                json.dumps(ket_qua, allow_nan=False)

    def test_bien_doanh_thu_khong_duong(self):
        self.so.loc[self.so["chi_tieu"].eq("doanh_thu_thuan"), "gia_tri_dong"] = 0
        ket_qua = self.tinh({
            "phep_tinh": "doanh_thu_tang_bien_giam",
            "cac_ma": ["A"], "nam_goc": 2024, "nam": 2025,
        })
        self.assertEqual(ket_qua["bang"], [])
        self.assertEqual(ket_qua["trang_thai"], "khong_du_dieu_kien")
        self.assertEqual(len(ket_qua["so_lieu_da_dung"]), 4)

    def test_dong_hang_va_thieu_ma(self):
        sao = self.so.copy()
        sao["ma"] = "B"
        self.so = pd.concat([self.so, sao], ignore_index=True)
        ket_qua = self.tinh({
            "phep_tinh": "xep_hang", "cac_ma": ["B", "A", "C"],
            "chi_tieu": "doanh_thu_thuan", "nam": 2025, "so_hang": 1,
        })
        self.assertEqual([x["ma"] for x in ket_qua["bang"]], ["A", "B"])
        self.assertEqual([x["hang"] for x in ket_qua["bang"]], [1, 1])
        self.assertEqual(ket_qua["do_phu"], {"du": 2, "tong": 3})
        json.dumps(ket_qua, allow_nan=False)

    def test_tra_cuu_so_sanh_va_khong_sua_dau_vao(self):
        sao = self.so.copy()
        sao["ma"] = "B"
        sao["gia_tri_dong"] *= 2
        self.so = pd.concat([self.so, sao], ignore_index=True)
        truoc = self.so.copy(deep=True)
        cau = {"phep_tinh": "so_sanh", "cac_ma": ["A", "B"],
               "nam": 2025, "chi_tieu": "doanh_thu_thuan"}
        ket_qua = self.tinh(cau)
        self.assertEqual([x["ma"] for x in ket_qua["bang"]], ["B", "A"])
        cau["phep_tinh"] = "tra_cuu"
        ket_qua = self.tinh(cau)
        self.assertEqual(ket_qua["bang"][0]["gia_tri_dong"], 120_000_000_000)
        cau["cac_ma"].append("C")
        self.assertEqual(ket_qua["yeu_cau"]["cac_ma"], ["A", "B"])
        pd.testing.assert_frame_equal(self.so, truoc)

    def test_chan_du_lieu_trung_va_nguon_hong(self):
        self.so = pd.concat([self.so, self.so.iloc[[0]]], ignore_index=True)
        self.assertEqual(self.tinh()["trang_thai"], "du_lieu_loi")
        self.so, self.nguon = tao_du_lieu_mau()
        self.nguon = self.nguon.iloc[1:]
        self.assertEqual(self.tinh()["trang_thai"], "du_lieu_loi")
        self.so, self.nguon = tao_du_lieu_mau()
        self.nguon = pd.concat([self.nguon, self.nguon.iloc[[0]]], ignore_index=True)
        self.assertEqual(self.tinh()["trang_thai"], "du_lieu_loi")

    def test_hoi_lai_va_yeu_cau_loi(self):
        ket_qua = self.tinh({"can_hoi_lai": True, "cau_hoi_lam_ro": "Bạn muốn xem năm nào?"})
        self.assertEqual(ket_qua["trang_thai"], "hoi_lai")
        for thay_doi in [{"nam": True}, {"cac_ma": ["A", "A"]},
                         {"nam_goc": 2026}, {"phep_tinh": "tuy_y"},
                         {"cac_ma": [" a "]}]:
            with self.subTest(thay_doi=thay_doi):
                self.assertEqual(self.tinh(self.yeu_cau | thay_doi)["trang_thai"], "yeu_cau_loi")


if __name__ == "__main__":
    unittest.main()
