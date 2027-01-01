"""Kiểm thử tính toàn vẹn của Evaluator, Sandbox, NLG Verifier, External Loader & Data v2."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import tempfile
import unittest

import pandas as pd

from danh_gia.external_eval import khop_gia_tri, nap_convfinqa_dev
from scripts.run_eval import _cham_mau_vn_bctc, chay_external_suite
from src.hieu_cau.prompts import SYSTEM_PROMPT_EXTERNAL_TABLE, SYSTEM_PROMPT_FIX_EXTERNAL_TABLE
from src.phieu.loi_nhan_xet import verify_commentary_numbers
from src.tinh_so.du_lieu import nap_du_lieu


ROOT_DIR = Path(__file__).resolve().parents[2]


class TestEvalAndDataIntegrity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.so_lieu, cls.nguon = nap_du_lieu(ROOT_DIR / "data" / "v2")
        cls.golden_items = json.loads(
            (ROOT_DIR / "danh_gia" / "golden_test_100.json").read_text(encoding="utf-8-sig")
        )
        cls.by_id = {x["id"]: x for x in cls.golden_items}

    def test_dict_gold_rejects_wrong_numeric_answer(self):
        gt001 = self.by_id["GT001"]  # PNJ loi_nhuan_gop 2023 = 6058590947194
        wrong_res = {
            "trang_thai": "tra_loi",
            "che_do_nlp": "qlora_local",
            "pandas_code": (
                "def solve(df):\n"
                "    return df[(df['ma'] == 'PNJ') & (df['nam'] == 2023) & (df['chi_tieu'] == 'loi_nhuan_gop')][['ma', 'nam', 'gia_tri_dong']]"
            ),
            "bang": [{"ma": "PNJ", "nam": 2023, "gia_tri_dong": 123456789}],
        }
        s_wrong = _cham_mau_vn_bctc(
            gt001, wrong_res, None, so_lieu=self.so_lieu, nguon=self.nguon, ban_du_lieu="v2"
        )
        self.assertFalse(s_wrong["ea_ok"])
        self.assertFalse(s_wrong["pa_ok"])

        right_res = dict(wrong_res, bang=[{"ma": "PNJ", "nam": 2023, "gia_tri_dong": 6058590947194}])
        s_right = _cham_mau_vn_bctc(
            gt001, right_res, None, so_lieu=self.so_lieu, nguon=self.nguon, ban_du_lieu="v2"
        )
        self.assertTrue(s_right["ea_ok"])
        self.assertTrue(s_right["pa_ok"])

    def test_ranking_order_sensitive_vs_filter_unordered(self):
        gt042 = self.by_id["GT042"]  # xep_hang_v2: ['MWG', 'PNJ']
        reversed_rank = {
            "trang_thai": "tra_loi",
            "che_do_nlp": "qlora_local",
            "pandas_code": (
                "def solve(df):\n"
                "    sub = df[(df['nam'] == 2025) & (df['chi_tieu'].isin(['loi_nhuan_sau_thue', 'von_chu_so_huu']))]\n"
                "    return sub.sort_values('gia_tri_dong', ascending=False).head(2)"
            ),
            "bang": [{"ma": "PNJ"}, {"ma": "MWG"}],
        }
        self.assertFalse(
            _cham_mau_vn_bctc(gt042, reversed_rank, None, so_lieu=self.so_lieu, nguon=self.nguon)["ea_ok"]
        )
        correct_rank = dict(reversed_rank, bang=[{"ma": "MWG"}, {"ma": "PNJ"}])
        res_ok = _cham_mau_vn_bctc(gt042, correct_rank, None, so_lieu=self.so_lieu, nguon=self.nguon)
        self.assertTrue(res_ok["ea_ok"])
        self.assertTrue(res_ok["pa_ok"])

        gt045 = self.by_id["GT045"]  # loc_nguong: ['MWG', 'FRT', 'PNJ']
        unordered_filter = {
            "trang_thai": "tra_loi",
            "che_do_nlp": "qlora_local",
            "pandas_code": "def solve(df):\n    return df[(df['nam'] == 2025) & (df['chi_tieu'] == 'tong_tai_san') & (df['gia_tri_dong'] > 20_000 * 1_000_000_000)]",
            "bang": [{"ma": "PNJ"}, {"ma": "FRT"}, {"ma": "MWG"}],
        }
        self.assertTrue(
            _cham_mau_vn_bctc(gt045, unordered_filter, None, so_lieu=self.so_lieu, nguon=self.nguon)["ea_ok"]
        )

    def test_numeric_list_gold_gt058(self):
        gt058 = self.by_id["GT058"]  # [20163630247041, 23714236170376]
        ok_res = {
            "trang_thai": "tra_loi",
            "che_do_nlp": "qlora_local",
            "pandas_code": "def solve(df):\n    return df[(df['ma'].isin(['PNJ', 'FRT'])) & (df['nam'] == 2025) & (df['chi_tieu'] == 'tong_tai_san')]",
            "bang": [
                {"ma": "FRT", "tong_tai_san_dong": 23714236170376},
                {"ma": "PNJ", "tong_tai_san_dong": 20163630247041},
            ],
        }
        self.assertTrue(_cham_mau_vn_bctc(gt058, ok_res, None)["ea_ok"])

        bad_res = dict(ok_res, bang=[
            {"ma": "FRT", "tong_tai_san_dong": 23714236170376},
            {"ma": "PNJ", "tong_tai_san_dong": 999999999999},
        ])
        self.assertFalse(_cham_mau_vn_bctc(gt058, bad_res, None)["ea_ok"])

    def test_program_accuracy_rejects_hardcoded_constant(self):
        gt086 = self.by_id["GT086"]  # ROE MWG 2025
        hardcoded_val = float(gt086["gold"])
        cheat_res = {
            "trang_thai": "tra_loi",
            "che_do_nlp": "qlora_local",
            "pandas_code": f"def solve(df):\n    return [{{'ma': 'MWG', 'roe_pct': {hardcoded_val}}}]",
            "bang": [{"ma": "MWG", "roe_pct": hardcoded_val}],
        }
        score_cheat = _cham_mau_vn_bctc(gt086, cheat_res, None)
        self.assertTrue(score_cheat["ea_ok"])
        self.assertFalse(score_cheat["pa_ok"])

        real_res = dict(
            cheat_res,
            pandas_code=(
                "def solve(df):\n"
                "    sub = df[(df['ma'] == 'MWG') & (df['nam'] == 2025) & (df['chi_tieu'].isin(['loi_nhuan_sau_thue', 'von_chu_so_huu']))]\n"
                "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong')\n"
                "    return (piv['loi_nhuan_sau_thue'] / piv['von_chu_so_huu'] * 100)"
            ),
        )
        score_real = _cham_mau_vn_bctc(gt086, real_res, None)
        self.assertTrue(score_real["ea_ok"])
        self.assertTrue(score_real["pa_ok"])

    def test_external_self_correction_with_qlora_ollama_fn(self):
        items = [{
            "id": "OL_SC1",
            "question": "Total revenue?",
            "answer": 150,
            "df": pd.DataFrame({"rev": [60, 90]}),
        }]
        seen_sys: list[str] = []

        def fake_ollama(messages: list[dict[str, str]]) -> str:
            sys_p = messages[0]["content"]
            seen_sys.append(sys_p)
            if sys_p == SYSTEM_PROMPT_EXTERNAL_TABLE:
                return json.dumps({
                    "trang_thai": "san_sang",
                    "pandas_code": "def solve(df):\n    return int(df['missing_col'].sum())",
                })
            self.assertEqual(sys_p, SYSTEM_PROMPT_FIX_EXTERNAL_TABLE)
            return json.dumps({
                "trang_thai": "san_sang",
                "pandas_code": "def solve(df):\n    return int(df['rev'].sum())",
            })

        with tempfile.TemporaryDirectory() as tmp:
            rows = chay_external_suite(
                "databench_lite",
                ["qlora_local"],
                seed=42,
                limit=None,
                log_dir=Path(tmp),
                resume=False,
                max_vong_sua=2,
                items=items,
                ollama_fn=fake_ollama,
                ollama_ready_fn=lambda: True,
            )
            self.assertEqual(rows[0]["ea_pct"], 100.0)
            self.assertEqual(rows[0]["self_correction_rate_pct"], 100.0)
            self.assertEqual(len(seen_sys), 2)

    def test_data_v2_integrity_and_sha256(self):
        so_path = ROOT_DIR / "data" / "v2" / "so_lieu.csv"
        ng_path = ROOT_DIR / "data" / "v2" / "nguon.csv"
        df = pd.read_csv(so_path, encoding="utf-8-sig")
        self.assertEqual(len(df), 96)
        self.assertTrue((df["trang_thai"] == "hop_le").all())

        col_ma = "ma_ck" if "ma_ck" in df.columns else "ma"
        piv = df.pivot(index=[col_ma, "nam"], columns="chi_tieu", values="gia_tri_dong")
        self.assertEqual(len(piv), 12)
        diff = (piv["tong_tai_san"] - (piv["no_phai_tra"] + piv["von_chu_so_huu"])).abs()
        self.assertEqual(int(diff.max()), 0)

        pdf_dir = ROOT_DIR / "data" / "BCTC_raw_pdf"
        pdfs = sorted(pdf_dir.glob("*.pdf"))
        self.assertGreaterEqual(len(pdfs), 12)
        self.assertFalse(any(p.name.lower().endswith(".pdf.pdf") for p in pdfs))
        pdf_pattern = re.compile(r"^[A-Z0-9]{2,5}_\d{4}_BCTC_HN_KT\.pdf$")
        for p in pdfs:
            self.assertRegex(p.name, pdf_pattern, f"Tên tệp PDF chưa chuẩn hóa: {p.name}")
        pdf_names = {p.name for p in pdfs}
        for core_ma in ("MWG", "FRT", "PNJ", "DGW"):
            for core_nam in (2023, 2024, 2025):
                expected = f"{core_ma}_{core_nam}_BCTC_HN_KT.pdf"
                self.assertIn(expected, pdf_names, f"Thiếu PDF cốt lõi v2: {expected}")

        log_text = (ROOT_DIR / "data" / "lich_su_cap_nhat.md").read_text(encoding="utf-8")
        for rel in (
            "data/danh_muc.csv",
            "data/v1/so_lieu.csv",
            "data/v1/nguon.csv",
            "data/v2/so_lieu.csv",
            "data/v2/nguon.csv",
        ):
            digest = hashlib.sha256((ROOT_DIR / rel).read_bytes()).hexdigest()
            m = re.search(re.escape(rel) + r"`\s*\|\s*`([0-9a-f]{64})`", log_text)
            self.assertIsNotNone(m, f"Thiếu SHA-256 cho {rel} trong lich_su_cap_nhat.md")
            self.assertEqual(digest, m.group(1), f"Lệch SHA-256 ở {rel}")

    def test_grounded_nlg_verifier_edge_cases(self):
        ket_qua = {
            "bang": [{
                "ma": "DGW",
                "nam": 2025,
                "tien_thuan_hdkd_dong": -42_388_528_779,
                "loi_nhuan_sau_thue_dong": 554_897_159_618,
                "roe_pct": 15.98037,
            }],
            "do_phu": {"du": 1, "tong": 1},
        }
        ok = verify_commentary_numbers(
            ["DGW năm 2025: tiền thuần HĐKD −42,39 tỷ đồng, LNST 554.897,16 triệu đồng, ROE 15,98%."],
            ket_qua,
        )
        self.assertTrue(ok["hop_le"], f"Bị báo sai không mong muốn: {ok}")

        bad = verify_commentary_numbers(
            ["DGW năm 2025 tăng trưởng đột biến 88,5% nhờ mở rộng cửa hàng."],
            ket_qua,
        )
        self.assertFalse(bad["hop_le"])
        self.assertIn("88,5", bad["so_khong_khop"])

    def test_convfinqa_zip_and_khop_gia_tri_variants(self):
        self.assertTrue(khop_gia_tri("True", True))
        self.assertTrue(khop_gia_tri("yes", True))
        self.assertTrue(khop_gia_tri("['Alpha', 'Beta']", ["Alpha", "Beta"]))
        self.assertFalse(khop_gia_tri("['Alpha']", ["Alpha", "Beta"]))

        zip_path = ROOT_DIR / "outputs" / "public_cache" / "convfinqa_data.zip"
        if not zip_path.is_file():
            self.skipTest("Không có cache convfinqa_data.zip cục bộ.")
        turns = nap_convfinqa_dev(zip_path, gioi_han_luot=12, seed=42)
        self.assertEqual(len(turns), 12)
        self.assertIn("table", turns[0])
        self.assertIn("context", turns[0])
        self.assertTrue(any(t["turn"] >= 2 and len(t["history"]) >= 1 for t in turns))


if __name__ == "__main__":
    unittest.main()
