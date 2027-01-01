"""Kiểm thử Phiếu HTML v2: đồng bộ đơn vị, bảng động ROE/ROA, chống XSS & NLG Verifier."""

import unittest

from src.tinh_so import nap_du_lieu, tra_loi

from . import dinh_dang_tien, tao_html, tao_nhan_xet, verify_commentary_numbers
from .loi_nhan_xet import tao_cau_chot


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


class TestCauChotGroundedNLG(unittest.TestCase):
    def _assert_grounded(self, cau: str | None, kq: dict) -> str:
        self.assertIsNotNone(cau)
        assert cau is not None
        check = verify_commentary_numbers([cau], kq)
        self.assertTrue(check["hop_le"], f"Unverified numbers in '{cau}': {check}")
        return cau

    def test_extrema_ignores_unsorted_row_order_and_picks_pnj(self):
        # Đảo ngược bảng: FRT ở dòng 0, PNJ ở dòng cuối -> vẫn phải chốt PNJ thấp nhất!
        kq = {
            "trang_thai": "tra_loi",
            "yeu_cau": {"phep_tinh": "text_to_pandas", "don_vi_hien_thi": "ty_dong"},
            "bang": [
                {"ma": "FRT", "nam": 2024, "ty_trong_no_pct": 646.89},
                {"ma": "DGW", "nam": 2024, "ty_trong_no_pct": 182.18},
                {"ma": "PNJ", "nam": 2024, "ty_trong_no_pct": 52.89},
            ],
        }
        q = "Trong CTCP Vàng bạc Đá quý Phú Nhuận, Thế Giới Số và FPT Retail năm 2024, doanh nghiệp nào có tỷ lệ nợ phải trả trên vốn chủ sở hữu thấp nhất?"
        cau = self._assert_grounded(tao_cau_chot(kq, q), kq)
        self.assertIn("PNJ", cau)
        self.assertIn("thấp nhất", cau)
        self.assertIn("52,89%", cau)
        self.assertIn("2024", cau)

    def test_extrema_tie_lists_all_winners(self):
        kq = {
            "trang_thai": "tra_loi",
            "yeu_cau": {"phep_tinh": "text_to_pandas"},
            "bang": [
                {"ma": "MWG", "nam": 2025, "roe_pct": 21.32},
                {"ma": "PNJ", "nam": 2025, "roe_pct": 21.32},
                {"ma": "DGW", "nam": 2025, "roe_pct": 15.98},
            ],
        }
        cau = self._assert_grounded(tao_cau_chot(kq, "Mã nào có ROE cao nhất năm 2025?"), kq)
        self.assertIn("đồng hạng", cau)
        self.assertIn("MWG", cau)
        self.assertIn("PNJ", cau)

    def test_compare_two_tickers_and_same_ticker_two_years(self):
        kq_2m = {
            "trang_thai": "tra_loi",
            "yeu_cau": {"phep_tinh": "so_sanh", "chi_tieu": "loi_nhuan_sau_thue", "don_vi_hien_thi": "ty_dong"},
            "bang": [
                {"ma": "PNJ", "nam": 2025, "gia_tri_dong": 2_828_497_462_890},
                {"ma": "MWG", "nam": 2025, "gia_tri_dong": 7_072_622_885_875},
            ],
        }
        c1 = self._assert_grounded(tao_cau_chot(kq_2m, "So sánh LNST năm 2025 của MWG và PNJ"), kq_2m)
        self.assertIn("MWG cao hơn PNJ", c1)

        kq_2y = {
            "trang_thai": "tra_loi",
            "yeu_cau": {"phep_tinh": "text_to_pandas", "don_vi_hien_thi": "ty_dong"},
            "bang": [
                {"ma": "FRT", "nam": 2023, "doanh_thu_thuan_dong": 31_849_649_616_720},
                {"ma": "FRT", "nam": 2025, "doanh_thu_thuan_dong": 51_082_868_444_768},
            ],
        }
        c2 = self._assert_grounded(tao_cau_chot(kq_2y, "So sánh doanh thu thuần FRT năm 2023 và 2025 (năm nào cao hơn)"), kq_2y)
        self.assertIn("Năm 2025", c2)
        self.assertIn("cao hơn", c2)

    def test_ranking_filter_growth_and_zero_matches(self):
        kq_rank = {
            "trang_thai": "tra_loi",
            "yeu_cau": {"phep_tinh": "xep_hang", "chi_tieu": "doanh_thu_thuan", "don_vi_hien_thi": "ty_dong"},
            "bang": [
                {"hang": 2, "ma": "FRT", "nam": 2024, "gia_tri_dong": 40_104_492_531_184},
                {"hang": 1, "ma": "MWG", "nam": 2024, "gia_tri_dong": 134_341_152_848_802},
                {"hang": 3, "ma": "PNJ", "nam": 2024, "gia_tri_dong": 37_822_837_171_385},
            ],
        }
        cr = self._assert_grounded(tao_cau_chot(kq_rank, "Xếp hạng MWG, FRT, PNJ theo doanh thu năm 2024"), kq_rank)
        self.assertLess(cr.index("MWG"), cr.index("FRT"))
        self.assertLess(cr.index("FRT"), cr.index("PNJ"))

        kq_zero = {"trang_thai": "tra_loi", "yeu_cau": {"phep_tinh": "text_to_pandas"}, "bang": []}
        cz = self._assert_grounded(tao_cau_chot(kq_zero, "Mã nào lỗ năm 2025?"), kq_zero)
        self.assertIn("không có doanh nghiệp nào", cz)

        kq_filter_1 = {
            "trang_thai": "tra_loi",
            "yeu_cau": {"phep_tinh": "lai_duong_tien_am", "don_vi_hien_thi": "ty_dong"},
            "bang": [{"ma": "DGW", "nam": 2025, "loi_nhuan_sau_thue_dong": 554_897_159_618, "tien_thuan_hdkd_dong": -42_391_000_000}],
        }
        cf = self._assert_grounded(tao_cau_chot(kq_filter_1, "Mã nào lãi dương tiền âm năm 2025?"), kq_filter_1)
        self.assertIn("DGW", cf)

        kq_neg_growth = {
            "trang_thai": "tra_loi",
            "yeu_cau": {"phep_tinh": "tang_truong", "chi_tieu": "doanh_thu_thuan", "don_vi_hien_thi": "ty_dong"},
            "bang": [{"ma": "PNJ", "nam_goc": 2024, "nam": 2025, "gia_tri_goc_dong": 37_822_837_171_385, "gia_tri_sau_dong": 34_976_042_929_392, "tang_truong_pct": -7.53}],
        }
        cg = self._assert_grounded(tao_cau_chot(kq_neg_growth, "DTT PNJ 2025 tăng bao nhiêu % so với 2024?"), kq_neg_growth)
        self.assertIn("giảm 7,53%", cg)

        kq_neg_base = {
            "trang_thai": "tra_loi",
            "yeu_cau": {"phep_tinh": "tang_truong", "chi_tieu": "loi_nhuan_sau_thue", "don_vi_hien_thi": "ty_dong"},
            "bang": [{"ma": "FRT", "nam_goc": 2023, "nam": 2024, "gia_tri_goc_dong": -329_196_524_512, "gia_tri_sau_dong": 408_413_632_278, "tang_truong_pct": None}],
        }
        cb = self._assert_grounded(tao_cau_chot(kq_neg_base, "LNST FRT 2024 tăng bao nhiêu % so với 2023?"), kq_neg_base)
        self.assertIn("Không tính %", cb)

    def test_lookup_units_multyear_and_abstention_returns_none(self):
        kq_tr = {
            "trang_thai": "tra_loi",
            "yeu_cau": {"phep_tinh": "tra_cuu", "chi_tieu": "loi_nhuan_sau_thue", "don_vi_hien_thi": "trieu_dong"},
            "bang": [{"ma": "DGW", "nam": 2025, "gia_tri_dong": 554_897_159_618}],
        }
        ct = self._assert_grounded(tao_cau_chot(kq_tr, "LNST DGW 2025 triệu đồng"), kq_tr)
        self.assertIn("554.897,16 triệu đồng", ct)

        kq_3y = {
            "trang_thai": "tra_loi",
            "yeu_cau": {"phep_tinh": "text_to_pandas"},
            "bang": [
                {"ma": "PNJ", "nam": 2023, "roa_pct": 13.66},
                {"ma": "PNJ", "nam": 2024, "roa_pct": 12.28},
                {"ma": "PNJ", "nam": 2025, "roa_pct": 14.03},
            ],
        }
        c3 = self._assert_grounded(tao_cau_chot(kq_3y, "ROA của PNJ 2023-2025"), kq_3y)
        self.assertIn("2023: 13,66%", c3)
        self.assertIn("2025: 14,03%", c3)

        for st in ("hoi_lai", "ngoai_pham_vi", "yeu_cau_loi", "du_lieu_loi"):
            self.assertIsNone(tao_cau_chot({"trang_thai": st, "bang": []}, "test"))

    def test_html_sheet_includes_ket_luan_ngan(self):
        kq = {
            "trang_thai": "tra_loi",
            "thong_bao": "Kết quả thực thi từ mã Pandas đã kiểm chứng nguồn.",
            "yeu_cau": {"phep_tinh": "text_to_pandas", "don_vi_hien_thi": "ty_dong"},
            "ban_du_lieu": "v2",
            "thoi_diem_utc": "2026-12-27T00:00:00+00:00",
            "bang": [
                {"ma": "FRT", "nam": 2024, "ty_trong_no_pct": 646.89},
                {"ma": "PNJ", "nam": 2024, "ty_trong_no_pct": 52.89},
            ],
            "cac_ma_da_kiem": ["FRT", "PNJ"],
            "thieu_du_lieu": [],
            "khong_du_dieu_kien": [],
            "do_phu": {"du": 2, "tong": 2},
            "so_lieu_da_dung": [],
            "nguon": [],
            "buoc_tinh": [],
            "don_vi": {"tien": "VND", "ty_le": "phan_tram", "chenh_ty_le": "diem_phan_tram"},
        }
        html = tao_html(kq, "Trong FRT và PNJ năm 2024, mã nào có tỷ lệ nợ trên VCSH thấp nhất?")
        self.assertIn("Kết luận: PNJ", html)
        self.assertIn("52,89%", html)


class TestAutoChartSVGUpgradeE(unittest.TestCase):
    def test_four_chart_types_scalar_none_and_xss_escape(self):
        from .tao_bieu_do_dong import ve_bieu_do_svg

        # 1. Scalar lookup -> None
        scalar = {
            "trang_thai": "tra_loi",
            "yeu_cau": {"don_vi_hien_thi": "ty_dong"},
            "bang": [{"ma": "DGW", "nam": 2025, "gia_tri_dong": 554_897_159_618}],
        }
        self.assertIsNone(ve_bieu_do_svg(scalar))

        # 2. Stacked Bar 100% (Nợ phải trả + VCSH)
        stacked = {
            "trang_thai": "tra_loi",
            "yeu_cau": {"don_vi_hien_thi": "ty_dong"},
            "bang": [
                {"ma": "MWG", "nam": 2025, "no_phai_tra_dong": 40_000_000_000_000, "von_chu_so_huu_dong": 30_000_000_000_000},
                {"ma": "PNJ", "nam": 2025, "no_phai_tra_dong": 7_000_000_000_000, "von_chu_so_huu_dong": 13_000_000_000_000},
            ],
        }
        c_stk = ve_bieu_do_svg(stacked)
        self.assertIsNotNone(c_stk)
        self.assertEqual(c_stk["loai"], "stacked_bar_100")
        self.assertIn("<svg", c_stk["svg"])

        # 3. Line Multi (nhiều năm)
        line = {
            "trang_thai": "tra_loi",
            "yeu_cau": {"don_vi_hien_thi": "ty_dong"},
            "bang": [
                {"ma": "MWG", "nam": 2023, "doanh_thu_thuan_dong": 118_000_000_000_000},
                {"ma": "MWG", "nam": 2024, "doanh_thu_thuan_dong": 134_000_000_000_000},
                {"ma": "MWG", "nam": 2025, "doanh_thu_thuan_dong": 156_000_000_000_000},
            ],
        }
        c_ln = ve_bieu_do_svg(line)
        self.assertIsNotNone(c_ln)
        self.assertEqual(c_ln["loai"], "line_multi")
        self.assertIn("<path", c_ln["svg"])

        # 4. Scatter Quadrant (>= 3 mã, 2 cột khác thang đo)
        scatter = {
            "trang_thai": "tra_loi",
            "yeu_cau": {"don_vi_hien_thi": "ty_dong"},
            "bang": [
                {"ma": "MWG", "nam": 2025, "roe_pct": 21.0, "no_tren_vcsh_lan": 1.2},
                {"ma": "FRT", "nam": 2025, "roe_pct": 18.0, "no_tren_vcsh_lan": 5.5},
                {"ma": "PNJ", "nam": 2025, "roe_pct": 22.0, "no_tren_vcsh_lan": 0.5},
            ],
        }
        c_sc = ve_bieu_do_svg(scatter)
        self.assertIsNotNone(c_sc)
        self.assertEqual(c_sc["loai"], "scatter_quadrant")
        self.assertIn("<circle", c_sc["svg"])

        # 5. Grouped Bar + XSS escaping + negative value
        bar = {
            "trang_thai": "tra_loi",
            "yeu_cau": {"don_vi_hien_thi": "ty_dong"},
            "bang": [
                {"ma": "<script>", "nam": 2025, "tien_thuan_hdkd_dong": -42_000_000_000},
                {"ma": "MWG", "nam": 2025, "tien_thuan_hdkd_dong": 8_000_000_000_000},
            ],
        }
        c_bar = ve_bieu_do_svg(bar)
        self.assertIsNotNone(c_bar)
        self.assertEqual(c_bar["loai"], "bar_grouped")
        self.assertNotIn("<script>", c_bar["svg"].lower())
        self.assertIn("&lt;SCRIPT&gt;", c_bar["svg"])

    def test_html_sheet_embeds_svg_and_verifier_accepts_subtables(self):
        kq = {
            "trang_thai": "tra_loi",
            "thong_bao": "Đã thực thi 2 ý phân tích.",
            "yeu_cau": {"phep_tinh": "da_y", "don_vi_hien_thi": "ty_dong"},
            "ban_du_lieu": "v2",
            "thoi_diem_utc": "2026-12-31T00:00:00+00:00",
            "bang": [
                {"ma": "MWG", "nam": 2025, "doanh_thu_thuan_dong": 156_000_000_000_000},
                {"ma": "PNJ", "nam": 2025, "doanh_thu_thuan_dong": 35_000_000_000_000},
            ],
            "cac_bang_phu": [
                {"tieu_de": "Ý 1", "cau_hoi": "Q1", "bang": [{"ma": "MWG", "nam": 2025, "doanh_thu_thuan_dong": 156_000_000_000_000}]},
                {"tieu_de": "Ý 2", "cau_hoi": "Q2", "bang": [{"ma": "DGW", "nam": 2025, "loi_nhuan_sau_thue_dong": 554_897_159_618}]},
            ],
            "cac_ma_da_kiem": ["MWG", "PNJ", "DGW"],
            "thieu_du_lieu": [],
            "khong_du_dieu_kien": [],
            "do_phu": {"du": 3, "tong": 3},
            "so_lieu_da_dung": [],
            "nguon": [],
            "buoc_tinh": [],
            "don_vi": {"tien": "VND", "ty_le": "phan_tram", "chenh_ty_le": "diem_phan_tram"},
        }
        html = tao_html(kq, "Phân tích đa ý MWG, PNJ và DGW")
        self.assertIn("<svg", html)
        self.assertIn("bieu-do-box", html)
        self.assertIn("bang-phu-box", html)
        check = verify_commentary_numbers(["DGW đạt 554,90 tỷ đồng."], kq)
        self.assertTrue(check["hop_le"], check)


if __name__ == "__main__":
    unittest.main()
