"""Kiểm thử Phiếu HTML v2: đồng bộ đơn vị, bảng động ROE/ROA, chống XSS & NLG Verifier."""

import unittest

from src.tinh_so import nap_du_lieu, tra_loi

from . import dinh_dang_tien, tao_html, tao_nhan_xet, verify_commentary_numbers


class TestPhieuV2(unittest.TestCase):
    def test_don_vi_hien_thi_va_lam_tron_2_chu_so(self):
        self.assertEqual(dinh_dang_tien(554_897_159_618, "ty_dong"), "554,90 tỷ đồng")
        self.assertEqual(dinh_dang_tien(554_897_159_618, "trieu_dong"), "554.897,16 triệu đồng")
        self.assertEqual(dinh_dang_tien(554_897_159_618, "dong"), "554.897.159.618 đồng")

        so, nguon = nap_du_lieu("data/v2")
        k = tra_loi(
            {
                "phep_tinh": "tra_cuu",
                "cac_ma": ["DGW"],
                "chi_tieu": "loi_nhuan_sau_thue",
                "nam": 2025,
                "don_vi_hien_thi": "trieu_dong",
            },
            so,
            nguon,
            "v2",
        )
        html = tao_html(k, "LNST DGW năm 2025 theo triệu đồng")
        self.assertIn("554.897,16 triệu đồng", html)
        self.assertIn("Đơn vị hiển thị: triệu đồng", html)

    def test_bang_dong_v2_roe_no_vcsh_va_xss_pandas_code(self):
        ket_qua_v2 = {
            "trang_thai": "tra_loi",
            "thong_bao": "Kết quả thực thi từ mã Pandas đã kiểm chứng nguồn.",
            "yeu_cau": {
                "phep_tinh": "text_to_pandas",
                "don_vi_hien_thi": "ty_dong",
                "pham_vi_su_dung": {
                    "ma": ["DGW"],
                    "nam": [2025],
                    "chi_tieu": ["loi_nhuan_sau_thue", "von_chu_so_huu", "no_phai_tra"],
                },
            },
            "ban_du_lieu": "v2",
            "thoi_diem_utc": "2026-12-23T00:00:00+00:00",
            "bang": [
                {
                    "ma": "DGW",
                    "nam": 2025,
                    "von_chu_so_huu_dong": 3_472_366_359_545,
                    "roe_pct": 15.9804,
                    "no_tren_vcsh_lan": 2.2426,
                    "chenh_bien_diem_pct": -0.6412,
                }
            ],
            "cac_ma_da_kiem": ["DGW"],
            "thieu_du_lieu": [],
            "khong_du_dieu_kien": [],
            "do_phu": {"du": 1, "tong": 1},
            "so_lieu_da_dung": [],
            "nguon": [],
            "buoc_tinh": [],
            "don_vi": {"tien": "VND", "ty_le": "phan_tram", "chenh_ty_le": "diem_phan_tram"},
            "che_do_nlp": "qlora_local",
            "cau_hoi_viet_lai": "ROE của DGW năm 2025? <b>test</b>",
            "pandas_code": "def solve(df):\n    # <script>alert(1)</script>\n    return df",
            "so_vong_sua": 1,
            "thoi_gian_ms": 142.56,
        }
        html = tao_html(ket_qua_v2, "ROE mã đó 2025?")
        self.assertIn("15,98%", html)
        self.assertIn("2,24 lần", html)
        self.assertIn("-0,64 đpt", html)
        self.assertIn("qlora_local", html)
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
        self.assertNotIn("<b>test</b>", html)

    def test_grounded_nlg_verifier_chan_so_bia(self):
        ket_qua = {
            "trang_thai": "tra_loi",
            "yeu_cau": {"phep_tinh": "tra_cuu", "cac_ma": ["DGW"], "nam": 2025, "chi_tieu": "loi_nhuan_sau_thue"},
            "bang": [{"ma": "DGW", "nam": 2025, "gia_tri_dong": 554_897_159_618}],
            "do_phu": {"du": 1, "tong": 1},
        }
        cac_cau_chuan = tao_nhan_xet(ket_qua)
        kq_ok = verify_commentary_numbers(cac_cau_chuan, ket_qua)
        self.assertTrue(kq_ok["hop_le"], kq_ok)
        self.assertEqual(kq_ok["so_khong_khop"], [])

        kq_bia = verify_commentary_numbers(["DGW năm 2025 đạt 999,99 tỷ đồng."], ket_qua)
        self.assertFalse(kq_bia["hop_le"])
        self.assertIn("999,99", kq_bia["so_khong_khop"])


if __name__ == "__main__":
    unittest.main()
