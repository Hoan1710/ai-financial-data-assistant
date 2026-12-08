"""Kiểm tra nạp dữ liệu thật của Đức và nối luồng từ `src.hieu_cau` sang `src.tinh_so`."""

import csv
import json
from pathlib import Path
import unittest

from src.hieu_cau.doc_cau_hoi import doc_cau_hoi

from .du_lieu import nap_danh_muc_ma, nap_du_lieu
from .ket_noi import chuyen_yeu_cau, truy_vet_nguon, xu_ly_cau_hoi, xu_ly_cau_hoi_v2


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

    def test_v2_che_do_rule_co_du_5_truong_moi(self):
        kq = xu_ly_cau_hoi_v2(
            "Doanh thu thuần MWG năm 2025?",
            self.so,
            self.nguon,
            "v1",
            che_do="rule",
            ma_hop_le=self.ma_hop_le,
        )["ket_qua"]
        self.assertEqual(kq["trang_thai"], "tra_loi")
        self.assertEqual(kq["che_do_nlp"], "rule")
        self.assertEqual(kq["cau_hoi_viet_lai"], "Doanh thu thuần MWG năm 2025?")
        self.assertIsNone(kq["pandas_code"])
        self.assertEqual(kq["so_vong_sua"], 0)
        self.assertGreaterEqual(kq["thoi_gian_ms"], 0.0)
        json.dumps(kq, ensure_ascii=False, allow_nan=False)

    def test_v2_truy_vet_nguon_tu_ast_va_thieu_du_lieu(self):
        code = (
            "def solve(df):\n"
            "    sub = df[(df['ma'].isin(['DGW', 'ABC'])) & (df['nam'] == 2025) & (df['chi_tieu'] == 'loi_nhuan_sau_thue')]\n"
            "    return sub[['ma', 'nam', 'gia_tri_dong']]\n"
        )
        tv = truy_vet_nguon(
            self.so,
            self.nguon,
            {"ma": ["DGW", "ABC"], "nam": [2025], "chi_tieu": ["loi_nhuan_sau_thue"]},
            [{"ma": "DGW", "nam": 2025, "gia_tri_dong": 554897159618}],
            code,
        )
        self.assertEqual(tv["cac_ma_da_kiem"], ["DGW"])
        self.assertEqual(tv["do_phu"], {"du": 1, "tong": 2})
        self.assertEqual(tv["thieu_du_lieu"][0]["ma"], "ABC")
        self.assertEqual(len(tv["nguon"]), 1)
        self.assertEqual(tv["nguon"][0]["ma_nguon"], "DGW_2025_loi_nhuan_sau_thue")

    def test_v2_self_correction_vong_1_va_vong_2(self):
        code_loi = "def solve(df):\n    return df[['cot_khong_ton_tai']]\n"
        code_dung = (
            "def solve(df):\n"
            "    sub = df[(df['ma'] == 'MWG') & (df['nam'] == 2025) & (df['chi_tieu'] == 'doanh_thu_thuan')]\n"
            "    return sub[['ma', 'nam', 'gia_tri_dong']]\n"
        )

        def router_mock(**kwargs):
            return {
                "phien_ban_mau": "nlp-v2.0",
                "che_do": "qlora_local",
                "cau_hoi_goc": kwargs["cau_hoi"],
                "cau_hoi_viet_lai": "Doanh thu thuần MWG năm 2025?",
                "trang_thai": "san_sang",
                "truong_can_lam_ro": [],
                "thong_diep": None,
                "don_vi_hien_thi": "ty_dong",
                "pham_vi_su_dung": {"ma": ["MWG"], "nam": [2025], "chi_tieu": ["doanh_thu_thuan"]},
                "pandas_code": code_loi,
                "yeu_cau": None,
            }

        # Sửa thành công ở vòng 1
        so_lan_goi = {"n": 0}

        def sua_vong_1(cau_hoi, code_cu, loi, schema_info, backend="qlora_local"):
            so_lan_goi["n"] += 1
            self.assertIn("cot_hop_le", schema_info)
            return {"pandas_code": code_dung}

        kq1 = xu_ly_cau_hoi_v2(
            "Doanh thu mã đó 2025?",
            self.so,
            self.nguon,
            "v1",
            che_do="qlora_local",
            bo_dinh_tuyen_fn=router_mock,
            sua_code_fn=sua_vong_1,
        )["ket_qua"]
        self.assertEqual(kq1["trang_thai"], "tra_loi")
        self.assertEqual(kq1["so_vong_sua"], 1)
        self.assertEqual(kq1["bang"][0]["gia_tri_dong"], 155928145619367)
        self.assertEqual(len(kq1["nguon"]), 1)
        json.dumps(kq1, ensure_ascii=False, allow_nan=False)

        # Thất bại sau 2 vòng sửa → trả yeu_cau_loi, không bịa số
        def sua_van_loi(cau_hoi, code_cu, loi, schema_info, backend="qlora_local"):
            return {"pandas_code": code_loi}

        kq_fail = xu_ly_cau_hoi_v2(
            "Doanh thu mã đó 2025?",
            self.so,
            self.nguon,
            "v1",
            che_do="qlora_local",
            bo_dinh_tuyen_fn=router_mock,
            sua_code_fn=sua_van_loi,
        )["ket_qua"]
        self.assertEqual(kq_fail["trang_thai"], "yeu_cau_loi")
        self.assertEqual(kq_fail["so_vong_sua"], 2)
        self.assertEqual(kq_fail["bang"], [])

    def test_v2_direct_cot_va_hoi_lai(self):
        def router_cot(**kwargs):
            return {
                "phien_ban_mau": "nlp-v2.0",
                "che_do": "direct_cot",
                "cau_hoi_goc": kwargs["cau_hoi"],
                "cau_hoi_viet_lai": kwargs["cau_hoi"],
                "trang_thai": "san_sang",
                "truong_can_lam_ro": [],
                "thong_diep": None,
                "don_vi_hien_thi": "ty_dong",
                "pham_vi_su_dung": {"ma": ["MWG"], "nam": [2025], "chi_tieu": ["doanh_thu_thuan"]},
                "pandas_code": None,
                "yeu_cau": None,
                "bang": [{"ma": "MWG", "nam": 2025, "gia_tri_dong": 155928145619367}],
            }

        kq = xu_ly_cau_hoi_v2(
            "Doanh thu MWG 2025?",
            self.so,
            self.nguon,
            "v1",
            che_do="direct_cot",
            bo_dinh_tuyen_fn=router_cot,
        )["ket_qua"]
        self.assertEqual(kq["che_do_nlp"], "direct_cot")
        self.assertIsNone(kq["pandas_code"])
        self.assertEqual(len(kq["bang"]), 1)

        def router_ask(**kwargs):
            return {
                "phien_ban_mau": "nlp-v2.0",
                "che_do": "hybrid",
                "cau_hoi_goc": kwargs["cau_hoi"],
                "cau_hoi_viet_lai": kwargs["cau_hoi"],
                "trang_thai": "can_hoi_lai",
                "truong_can_lam_ro": ["chi_tieu"],
                "thong_diep": "Bạn muốn xem lãi gộp hay lãi sau thuế?",
                "don_vi_hien_thi": None,
                "pham_vi_su_dung": None,
                "pandas_code": None,
                "yeu_cau": None,
            }

        kq_ask = xu_ly_cau_hoi_v2(
            "MWG 2025 lãi bao nhiêu?",
            self.so,
            self.nguon,
            "v1",
            che_do="hybrid",
            bo_dinh_tuyen_fn=router_ask,
        )["ket_qua"]
        self.assertEqual(kq_ask["trang_thai"], "hoi_lai")
        self.assertEqual(kq_ask["so_vong_sua"], 0)
        self.assertEqual(kq_ask["bang"], [])


if __name__ == "__main__":
    unittest.main()
