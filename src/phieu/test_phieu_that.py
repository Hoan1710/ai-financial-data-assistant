"""Kiểm đường nối CSV thật → câu hỏi → adapter/nút tải → phiếu giữ nguyên."""

from copy import deepcopy
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.request import Request, urlopen

from app.man_hinh import tao_bo_xu_ly
from app.phien_lam_viec import PhienLamViec
from app.phieu_adapter import sinh_phieu_html
from http.server import ThreadingHTTPServer
from src.tinh_so import nap_du_lieu, tra_loi
from . import tao_html, tao_nhan_xet
from .xuat_du_lieu_that import ROOT, xuat_bo_phieu


def snapshot(html):
    return json.loads(re.search(r'<script id="ket-qua-goc" type="application/json">(.*?)</script>', html, re.S)[1])


class TestPhieuThat(unittest.TestCase):
    def test_adapter_dung_phieu_hung_va_so_dgw(self):
        phien = PhienLamViec()
        record = phien.hoi("Trong PNJ và DGW, mã nào năm 2025 vẫn có LNST dương mà tiền kinh doanh lại âm?")
        before = deepcopy(record)
        _, html = sinh_phieu_html(record)
        self.assertEqual(record, before)
        self.assertEqual(snapshot(html), record["ket_qua"])
        self.assertIn("554,8972 tỷ đồng", html)
        self.assertIn("-42,3885 tỷ đồng", html)
        self.assertIn("DGW_2025_tien_thuan_hdkd", html)
        self.assertNotIn("SỐ MINH HỌA", html)

    def test_dieu_kien_le_va_ngoai_pham_vi(self):
        so, nguon = nap_du_lieu(ROOT / "data/v1")
        for dk in ["lnst_duong", "tien_kinh_doanh_am", "doanh_thu_tang", "ty_le_lai_gop_giam"]:
            with self.subTest(dieu_kien=dk):
                k = tra_loi({"phep_tinh": "loc_dieu_kien", "cac_ma": ["MWG", "FRT", "PNJ", "DGW"],
                              "nam": 2025, "nam_goc": 2024, "dieu_kien": [dk]}, so, nguon, "v1")
                self.assertEqual(k["trang_thai"], "tra_loi")
                h = tao_html(k)
                for dong in k["bang"]:
                    self.assertIn(dong["ma"], h)
        k = tra_loi({"ngoai_pham_vi": True, "thong_bao": "Không hỗ trợ dự báo."}, so, nguon, "v1")
        self.assertEqual(tao_nhan_xet(k), ["Không hỗ trợ dự báo."])

    def test_bo_phieu_giu_csv_va_hoi_tiep(self):
        tep_so = ROOT / "data/v1/so_lieu.csv"
        before = tep_so.read_bytes()
        with TemporaryDirectory() as tmp:
            index, manifest = xuat_bo_phieu(ROOT / "data/v1", tmp)
            ds = json.loads(manifest.read_text(encoding="utf-8"))
            self.assertEqual(ds["so_o_hop_le"], 48)
            self.assertEqual(len(ds["cac_phieu"]), 5)
            self.assertTrue(index.is_file())
            for d in ds["cac_phieu"]:
                html = (Path(tmp) / d["tep"]).read_text(encoding="utf-8")
                self.assertEqual(snapshot(html), d["ket_qua"])
            rong = next(d for d in ds["cac_phieu"] if d["loai"] == "khong_khop")["ket_qua"]
            self.assertEqual(rong["bang"], [])
            self.assertEqual(rong["do_phu"], {"du": 4, "tong": 4})
            tiep = ds["cac_phieu"][-1]["ket_qua"]
            self.assertEqual(tiep["yeu_cau"]["nam"], 2024)
            self.assertEqual(tiep["yeu_cau"]["cac_ma"], rong["yeu_cau"]["cac_ma"])
            self.assertEqual(tiep["bang"][0]["ma"], "DGW")
        self.assertEqual(tep_so.read_bytes(), before)

    def test_endpoint_tai_dung_luot_cu(self):
        phien = PhienLamViec()
        dau = phien.hoi("Doanh thu thuần MWG năm 2025?")
        phien.hoi("Còn năm 2024 thì sao?")
        server = ThreadingHTTPServer(("127.0.0.1", 0), tao_bo_xu_ly(phien))
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}/api/xuat-phieu?luot_id={dau['luot_id']}"
            with urlopen(Request(url), timeout=10) as r:
                self.assertIn("text/html", r.headers["Content-Type"])
                self.assertIn("attachment", r.headers["Content-Disposition"])
                k = snapshot(r.read().decode("utf-8"))
                self.assertEqual(k, dau["ket_qua"])
                self.assertEqual(k["yeu_cau"]["nam"], 2025)
        finally:
            server.shutdown()
            server.server_close()
            worker.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
