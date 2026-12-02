"""Kiểm hợp đồng bộ tính, trạng thái rỗng, snapshot và nội dung không tin cậy."""

from copy import deepcopy
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest

from src.tinh_so import tra_loi
from src.tinh_so.chay_thu import tao_du_lieu_mau
from . import tao_html, tao_nhan_xet, xuat_phieu


class TestPhieu(unittest.TestCase):
    def setUp(self):
        self.so, self.nguon = tao_du_lieu_mau()

    def ket_qua(self, phep="lai_duong_tien_am", **kw):
        yc = {"phep_tinh": phep, "cac_ma": ["A"], "nam": 2025, **kw}
        return tra_loi(yc, self.so, self.nguon, "MINH_HOA_v1")

    def test_bien_va_nguon(self):
        k = self.ket_qua("doanh_thu_tang_bien_giam", nam_goc=2024)
        h = tao_html(k)
        self.assertIn("25% xuống 20%, giảm 5 điểm phần trăm", h)
        self.assertEqual(len(k["so_lieu_da_dung"]), 4)
        for s in k["nguon"]:
            self.assertIn(s["ma_nguon"], h)
            self.assertIn(s["dong"], h)

    def test_thieu_va_khong_khop_khac_nhau(self):
        thieu = self.ket_qua(cac_ma=["B"])
        rong = self.ket_qua(nam=2024)
        self.assertIn("Chưa đủ cơ sở", " ".join(tao_nhan_xet(thieu)))
        self.assertIn("Đã kiểm tra đủ", " ".join(tao_nhan_xet(rong)))
        self.assertIn("thiếu Lợi nhuận sau thuế năm 2025", tao_html(thieu))
        self.assertIn("0/1", tao_html(thieu))

    def test_goc_khong_duong_va_doanh_thu_khong_duong(self):
        self.so.loc[(self.so.nam == 2024) & (self.so.chi_tieu == "doanh_thu_thuan"), "gia_tri_dong"] = 0
        k = self.ket_qua("tang_truong", chi_tieu="doanh_thu_thuan", nam_goc=2024)
        self.assertIn("Không tính tăng trưởng phần trăm", tao_html(k))
        k = self.ket_qua("doanh_thu_tang_bien_giam", nam_goc=2024)
        self.assertIn("bằng 0 hoặc âm", tao_html(k))
        self.assertIn("Chưa đủ cơ sở", tao_html(k))

    def test_hoi_lai_va_yeu_cau_loi(self):
        for yc in [{"can_hoi_lai": True, "cau_hoi_lam_ro": "Bạn muốn năm nào?"}, None]:
            k = tra_loi(yc, None, None, "v1")
            self.assertIn(k["thong_bao"], tao_html(k))

    def test_snapshot_khong_doi_va_ten_khong_trung(self):
        k = self.ket_qua()
        goc = deepcopy(k)
        with TemporaryDirectory() as tmp:
            p = xuat_phieu(k, tmp)
            html_cu = p.read_bytes()
            self.assertEqual(k, goc)
            q = xuat_phieu(k, tmp)
            self.assertNotEqual(p, q)
            k["bang"][0]["loi_nhuan_sau_thue_dong"] = 10_000_000_000
            k["ban_du_lieu"] = "MINH_HOA_v2"
            xuat_phieu(k, tmp)
            self.assertEqual(p.read_bytes(), html_cu)
            raw = re.search(r'<script id="ket-qua-goc" type="application/json">(.*?)</script>', html_cu.decode(), re.S)[1]
            self.assertEqual(json.loads(raw), goc)
            self.assertFalse(re.search(r'<(?:link|img|script)[^>]+(?:src|href)=', html_cu.decode()))

    def test_html_va_url_khong_tin_cay(self):
        k = self.ket_qua()
        k["nguon"][0]["duong_dan"] = "javascript:alert(1)"
        k["nguon"][0]["tai_lieu"] = '</script><img src=x onerror="alert(1)">'
        k["ban_du_lieu"] = "../../v1"
        h = tao_html(k, "<script>alert(2)</script>")
        self.assertNotIn('<img src=x', h)
        self.assertNotIn('href="javascript:', h)
        self.assertNotIn('<script>alert(2)', h)
        with TemporaryDirectory() as tmp:
            p = xuat_phieu(k, tmp)
            self.assertEqual(p.parent, Path(tmp))

    def test_cac_phep_con_lai_va_dong_hang(self):
        them = self.so.copy()
        them["ma"] = "B"
        import pandas as pd
        self.so = pd.concat([self.so, them], ignore_index=True)
        for phep in ["tra_cuu", "so_sanh", "xep_hang", "tang_truong"]:
            k = self.ket_qua(phep, cac_ma=["A", "B"], chi_tieu="doanh_thu_thuan", nam_goc=2024, so_hang=1)
            h = tao_html(k)
            self.assertEqual(len(k["bang"]), 2)
            self.assertIn("120", h)
            if phep == "tang_truong":
                self.assertIn("20%", h)


if __name__ == "__main__":
    unittest.main()
