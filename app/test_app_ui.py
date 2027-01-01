"""Kiểm thử backend giao diện web v2: đa phiên, lịch sử đa lượt, chế độ NLP và xuất phiếu."""

from __future__ import annotations

from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from threading import Thread
import unittest
from urllib.request import Request, urlopen

from app.man_hinh import STATIC_DIR, tao_bo_xu_ly
from app.phien_lam_viec import TEN_CHI_TIEU, PhienLamViec


class TestAppWebV2(unittest.TestCase):
    def test_init_has_v2_default_and_8_metrics(self):
        phien = PhienLamViec()
        info = phien.thong_tin_khoi_tao()
        self.assertEqual(info["ban_dang_chon"], "v2")
        self.assertEqual(info["so_dong_du_lieu"], 96)
        self.assertEqual(len(info["cac_che_do"]), 4)
        for key in (
            "doanh_thu_thuan",
            "loi_nhuan_gop",
            "loi_nhuan_sau_thue",
            "tien_thuan_hdkd",
            "tong_tai_san",
            "no_phai_tra",
            "von_chu_so_huu",
            "hang_ton_kho",
        ):
            self.assertIn(key, TEN_CHI_TIEU)

    def test_multi_turn_and_restore_context(self):
        phien = PhienLamViec()
        r1 = phien.hoi("Doanh thu thuần MWG năm 2025?", che_do="rule")
        self.assertTrue(r1["co_ngu_canh_truoc"])
        self.assertEqual(len(r1["lich_su_ngu_canh"]), 1)

        r2 = phien.hoi("Còn năm 2024 thì sao?", che_do="rule")
        self.assertEqual(r2["ket_qua"]["yeu_cau"]["nam"], 2024)
        self.assertEqual(len(r2["lich_su_ngu_canh"]), 2)

        phien_moi = PhienLamViec()
        restored = phien_moi.khoi_phuc_ngu_canh(
            ban_du_lieu="v2",
            lich_su_hoi_thoai=r2["lich_su_ngu_canh"],
            yeu_cau_truoc=r2["hieu_cau"]["yeu_cau"],
        )
        self.assertTrue(restored["co_ngu_canh_truoc"])
        self.assertEqual(restored["so_luot_ngu_canh"], 2)

    def test_http_endpoints_and_post_export(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), tao_bo_xu_ly())
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            with urlopen(Request(f"{base}/"), timeout=5) as r:
                html = r.read().decode("utf-8")
                self.assertIn("FinSight VN", html)
                self.assertNotIn("Bước 1", html)
                self.assertNotIn("Bước 2", html)

            req_hoi = Request(
                f"{base}/api/hoi",
                data=json.dumps({
                    "cau_hoi": "Doanh thu thuần MWG năm 2025?",
                    "ma_dang_chon": ["MWG", "FRT", "PNJ", "DGW"],
                    "ban_du_lieu": "v2",
                    "che_do": "rule",
                }).encode("utf-8"),
                headers={"Content-Type": "application/json", "X-Session-Id": "chat-test-1"},
                method="POST",
            )
            with urlopen(req_hoi, timeout=10) as r:
                turn = json.loads(r.read().decode("utf-8"))
                self.assertEqual(turn["ket_qua"]["trang_thai"], "tra_loi")

            req_export = Request(
                f"{base}/api/xuat-phieu",
                data=json.dumps(turn).encode("utf-8"),
                headers={"Content-Type": "application/json", "X-Session-Id": "chat-test-1"},
                method="POST",
            )
            with urlopen(req_export, timeout=10) as r:
                self.assertIn("text/html", r.headers["Content-Type"])
                phieu_html = r.read().decode("utf-8")
                self.assertIn("MWG", phieu_html)
        finally:
            server.shutdown()
            server.server_close()
            worker.join(timeout=5)

    def test_static_assets_exist(self):
        for name in ("index.html", "styles.css", "app.js"):
            self.assertTrue((STATIC_DIR / name).is_file())

    def test_q1_compound_and_svg_chart_in_api_and_export(self):
        phien = PhienLamViec()
        turn = phien.hoi(
            "Doanh thu thuần của FPT Retail năm 2025 đạt bao nhiêu tỷ, còn pnj thì sao?",
            ma_dang_chon=["MWG", "FRT", "PNJ", "DGW"],
            ban_du_lieu="v2",
            che_do="hybrid",
        )
        self.assertEqual(turn["ket_qua"]["trang_thai"], "tra_loi")
        mas = {r["ma"] for r in turn["ket_qua"]["bang"]}
        self.assertEqual(mas, {"FRT", "PNJ"})
        self.assertIsNotNone(turn.get("bieu_do"))
        self.assertIn("<svg", turn["bieu_do"]["svg"])

        from app.phieu_adapter import sinh_phieu_html

        _, html = sinh_phieu_html(turn)
        self.assertIn("<svg", html)
        self.assertIn("bieu-do-box", html)


if __name__ == "__main__":
    unittest.main()
