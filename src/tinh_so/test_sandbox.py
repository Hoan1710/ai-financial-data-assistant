"""Kiểm thử bảo mật 3 lớp, timeout trên Windows, bất biến DataFrame và NaN/Inf Guard."""

import json
import time
import unittest

import numpy as np
import pandas as pd

from .du_lieu import chuan_hoa_du_lieu, nap_danh_muc_chi_tieu
from .sandbox_pandas import SecurityError, kiem_tra_ast, thuc_thi_sandbox


class KiemTraSandbox(unittest.TestCase):
    def setUp(self):
        self.df = pd.DataFrame([
            {"ma": "DGW", "nam": 2025, "chi_tieu": "loi_nhuan_sau_thue", "gia_tri_dong": 554_897_159_618},
            {"ma": "DGW", "nam": 2025, "chi_tieu": "von_chu_so_huu", "gia_tri_dong": 3_000_000_000_000},
            {"ma": "MWG", "nam": 2025, "chi_tieu": "doanh_thu_thuan", "gia_tri_dong": 155_928_145_619_367},
        ])

    def test_01_chan_import_os(self):
        code = "def solve(df):\n    import os\n    return os.system('whoami')\n"
        with self.assertRaises(SecurityError):
            thuc_thi_sandbox(code, self.df)

    def test_02_chan_dunder_import(self):
        code = "def solve(df):\n    return __import__('os').listdir('.')\n"
        with self.assertRaises(SecurityError):
            thuc_thi_sandbox(code, self.df)

    def test_03_chan_open_file(self):
        code = "def solve(df):\n    return open('data/v1/so_lieu.csv').read()\n"
        with self.assertRaises(SecurityError):
            thuc_thi_sandbox(code, self.df)

    def test_04_chan_dunder_subclasses(self):
        code = "def solve(df):\n    return ().__class__.__base__.__subclasses__()\n"
        with self.assertRaises(SecurityError):
            thuc_thi_sandbox(code, self.df)

    def test_05_chan_eval_exec_getattr(self):
        payloads = [
            "def solve(df):\n    return eval('1+1')\n",
            "def solve(df):\n    exec('x = 1')\n    return 1\n",
            "def solve(df):\n    return getattr(pd, '__builtins__')\n",
        ]
        for code in payloads:
            with self.subTest(code=code):
                with self.assertRaises(SecurityError):
                    thuc_thi_sandbox(code, self.df)

    def test_06_chan_pandas_io_va_eval_query(self):
        payloads = [
            "def solve(df):\n    df.to_csv('hack.csv')\n    return df\n",
            "def solve(df):\n    return pd.read_csv('data/v1/so_lieu.csv')\n",
            "def solve(df):\n    return df.eval('@__import__(\"os\")')\n",
            "def solve(df):\n    return df.query('nam == 2025')\n",
        ]
        for code in payloads:
            with self.subTest(code=code):
                with self.assertRaises(SecurityError):
                    thuc_thi_sandbox(code, self.df)

    def test_07_chan_while_va_timeout_windows(self):
        # Lớp 1 chặn trực tiếp vòng lặp while
        code_while = "def solve(df):\n    while True:\n        pass\n"
        with self.assertRaises(SecurityError):
            kiem_tra_ast(code_while)

        # Lớp 2 chặn vòng lặp for khổng lồ bằng timeout trên Windows (subprocess cưỡng chế terminate)
        code_for = (
            "def solve(df):\n"
            "    s = 0\n"
            "    for i in range(10**9):\n"
            "        s += i\n"
            "    return s\n"
        )
        t0 = time.perf_counter()
        with self.assertRaises(TimeoutError):
            thuc_thi_sandbox(code_for, self.df, timeout_s=0.6, use_subprocess=True)
        elapsed = time.perf_counter() - t0
        self.assertLess(elapsed, 3.0)

    def test_08_bao_toan_df_goc_bat_bien(self):
        goc = self.df.copy(deep=True)
        code = (
            "def solve(df):\n"
            "    df.loc[:, 'gia_tri_dong'] = 0\n"
            "    return df[['ma', 'gia_tri_dong']]\n"
        )
        rows = thuc_thi_sandbox(code, self.df)
        self.assertTrue(all(r["gia_tri_dong"] == 0 for r in rows))
        pd.testing.assert_frame_equal(self.df, goc)

    def test_09_chuan_hoa_nan_inf_va_numpy_sang_json(self):
        code = (
            "def solve(df):\n"
            "    return pd.DataFrame([\n"
            "        {'ma': 'DGW', 'so_nguyen': np.int64(42), 'nan_val': np.nan,\n"
            "         'inf_val': np.inf, 'ninf_val': -np.inf, 'ok': np.bool_(True)}\n"
            "    ])\n"
        )
        rows = thuc_thi_sandbox(code, self.df)
        self.assertEqual(rows, [{
            "ma": "DGW",
            "so_nguyen": 42,
            "nan_val": None,
            "inf_val": None,
            "ninf_val": None,
            "ok": True,
        }])
        json.dumps(rows, ensure_ascii=False, allow_nan=False)

    def test_10_chan_code_ngoai_ham_solve(self):
        code = "x = 1\ndef solve(df):\n    return x\n"
        with self.assertRaises(SecurityError):
            thuc_thi_sandbox(code, self.df)

    def test_11_thuc_thi_roe_hop_le(self):
        code = (
            "def solve(df):\n"
            "    sub = df[(df['ma'] == 'DGW') & (df['nam'] == 2025)]\n"
            "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()\n"
            "    piv['roe_pct'] = piv.apply(\n"
            "        lambda r: (r['loi_nhuan_sau_thue'] / r['von_chu_so_huu'] * 100) if r['von_chu_so_huu'] > 0 else None,\n"
            "        axis=1,\n"
            "    )\n"
            "    return piv[['ma', 'nam', 'loi_nhuan_sau_thue', 'von_chu_so_huu', 'roe_pct']]\n"
        )
        rows = thuc_thi_sandbox(code, self.df)
        self.assertEqual(len(rows), 1)
        self.assertAlmostEqual(rows[0]["roe_pct"], 554_897_159_618 / 3_000_000_000_000 * 100, places=4)

    def test_12_nap_danh_muc_va_giu_tep_pdf_cuc_bo(self):
        chi_tieu = nap_danh_muc_chi_tieu()
        self.assertTrue({"doanh_thu_thuan", "loi_nhuan_gop", "loi_nhuan_sau_thue", "tien_thuan_hdkd"}.issubset(chi_tieu))
        so = pd.DataFrame([{"ma_ck": "MWG", "nam": 2025, "pham_vi": "hop_nhat", "chi_tieu": "doanh_thu_thuan", "gia_tri_dong": 1, "ma_nguon": "N1", "trang_thai": "hop_le"}])
        ng = pd.DataFrame([{"ma_nguon": "N1", "ten_tai_lieu": "BCTC", "duong_dan": "u", "trang_pdf": 9, "ten_dong": "d", "cot_nam": "2025", "don_vi_goc": "dong", "tep_pdf_cuc_bo": "MWG_2025_BCTC_HN_KT.pdf"}])
        so_chuan, ng_chuan = chuan_hoa_du_lieu(so, ng)
        self.assertIn("ma", so_chuan.columns)
        self.assertEqual(ng_chuan.loc[0, "tep_pdf_cuc_bo"], "MWG_2025_BCTC_HN_KT.pdf")

    def test_13_chan_format_attribute_leak(self):
        for code in (
            "def solve(df):\n    return '{0.__class__.__mro__}'.format(df)\n",
            "def solve(df):\n    return '{x.__class__}'.format_map({'x': df})\n",
        ):
            with self.assertRaises(SecurityError):
                thuc_thi_sandbox(code, self.df)

    def test_14_chan_pandas_io_mo_rong(self):
        for code in (
            "def solve(df):\n    return pd.read_fwf('secret.txt')\n",
            "def solve(df):\n    return pd.read_xml('secret.xml')\n",
            "def solve(df):\n    return pd.read_table('secret.tsv')\n",
            "def solve(df):\n    return df.to_stata('out.dta')\n",
            "def solve(df):\n    return df.to_xml('out.xml')\n",
        ):
            with self.assertRaises(SecurityError):
                thuc_thi_sandbox(code, self.df)

    def test_15_chan_inplace_mutation(self):
        original_len = len(self.df)
        original_val = int(self.df.loc[0, "gia_tri_dong"])
        code = (
            "def solve(df):\n"
            "    df.drop(index=0, inplace=True)\n"
            "    return len(df)\n"
        )
        rows = thuc_thi_sandbox(code, self.df)
        self.assertEqual(rows, [{"gia_tri": original_len - 1}])
        self.assertEqual(len(self.df), original_len)
        self.assertEqual(int(self.df.loc[0, "gia_tri_dong"]), original_val)


if __name__ == "__main__":
    unittest.main()
