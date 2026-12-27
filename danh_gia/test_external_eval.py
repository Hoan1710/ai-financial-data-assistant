"""Kiểm thử đơn vị & tích hợp cho `danh_gia/external_eval.py` (Mục 7.2)."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from danh_gia import external_eval as ev


class TestRelaxedEA(unittest.TestCase):
    def test_boolean_normalization(self) -> None:
        self.assertTrue(ev.khop_gia_tri("yes", True))
        self.assertTrue(ev.khop_gia_tri("No", False))
        self.assertTrue(ev.khop_gia_tri("TRUE", "yes"))
        self.assertTrue(ev.khop_gia_tri("0", False))
        self.assertTrue(ev.khop_gia_tri(1, True))
        self.assertTrue(ev.khop_gia_tri("có", "yes"))
        self.assertFalse(ev.khop_gia_tri("no", True))
        self.assertFalse(ev.khop_gia_tri("maybe", True))

    def test_number_relaxed_rel_tol_001_and_zero(self) -> None:
        # 1% sai số tương đối (SemEval-2025 Task 8)
        self.assertTrue(ev.khop_gia_tri(100.9, 100.0))
        self.assertTrue(ev.khop_gia_tri("1,234.50", 1234.5))
        self.assertTrue(ev.khop_gia_tri("1.234,50", 1234.5))
        self.assertTrue(ev.khop_gia_tri("(42.39)", -42.39))
        self.assertTrue(ev.khop_gia_tri("19,88%", 19.88))
        self.assertFalse(ev.khop_gia_tri(102.0, 100.0))
        # Gold == 0 -> kiểm theo abs_tol = 1e-4
        self.assertTrue(ev.khop_gia_tri(0.00005, 0.0))
        self.assertFalse(ev.khop_gia_tri(0.01, 0.0))
        # Tương thích phần trăm 100x ConvFinQA (0.25 <-> "25%") nhưng không trộn số thường
        self.assertTrue(ev.khop_gia_tri(0.25, "25%"))
        self.assertTrue(ev.khop_gia_tri("25%", 0.25))
        self.assertTrue(ev.khop_gia_tri(-0.125, "-12.5%"))
        self.assertFalse(ev.khop_gia_tri(0.25, 25.0))

    def test_category_and_lists(self) -> None:
        self.assertTrue(ev.khop_gia_tri('  "MWG" ', "mwg"))
        # Không yêu cầu xếp hạng -> list không phân biệt thứ tự
        self.assertTrue(ev.khop_gia_tri(["DGW", "MWG"], ["mwg", "dgw"]))
        self.assertTrue(ev.khop_gia_tri('["DGW", "MWG"]', "['MWG', 'DGW']"))
        self.assertTrue(ev.khop_gia_tri([20.1, 10.05], [10.0, 20.0]))
        self.assertFalse(ev.khop_gia_tri(["MWG"], ["MWG", "DGW"]))
        # Khi yêu cầu xếp hạng -> phân biệt thứ tự
        self.assertFalse(
            ev.cham_relaxed_ea_databench(
                ["DGW", "MWG"],
                ["MWG", "DGW"],
                kieu_dap_an="list[category]",
                cau_hoi="Top 2 companies ranked from highest to lowest revenue?",
            )
        )
        self.assertTrue(
            ev.cham_relaxed_ea_databench(
                ["MWG", "DGW"],
                ["MWG", "DGW"],
                kieu_dap_an="list[category]",
                cau_hoi="Top 2 companies ranked from highest to lowest revenue?",
            )
        )


class TestDataBenchStratifiedLoader(unittest.TestCase):
    def test_stratified_250_even_across_5_types_and_reproducible(self) -> None:
        records = []
        sample_vals = {
            "boolean": True,
            "number": 42.5,
            "category": "Tech",
            "list[category]": ["A", "B"],
            "list[number]": [1.0, 2.0],
        }
        for kieu, val in sample_vals.items():
            for i in range(80):
                records.append({
                    "id": f"{kieu}_{i:03d}",
                    "dataset": "001_Test",
                    "question": f"Q {kieu} {i}",
                    "answer": "FULL_IGNORED_IN_LITE",
                    "sample_answer": val,
                    "type": kieu,
                })

        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "databench_dev.jsonl"
            manifest = Path(tmp) / "manifest.json"
            src.write_text("\n".join(json.dumps(r) for r in records), encoding="utf-8")

            s1 = ev.nap_databench_lite(src, gioi_han=250, seed=42, manifest_path=manifest)
            s2 = ev.nap_databench_lite(src, gioi_han=250, seed=42)

            self.assertEqual(len(s1), 250)
            self.assertEqual([r["id"] for r in s1], [r["id"] for r in s2])
            counts = {k: sum(1 for r in s1 if r["answer_type"] == k) for k in ev.KIEU_DAP_AN_DATABENCH}
            self.assertEqual(counts, {k: 50 for k in ev.KIEU_DAP_AN_DATABENCH})
            # Đảm bảo DataBench Lite dùng sample_answer thay vì full answer
            self.assertTrue(all(r["answer"] != "FULL_IGNORED_IN_LITE" for r in s1))
            self.assertTrue(manifest.is_file())

    def test_hf_config_defaults_to_semeval_dev_and_blocks_train(self) -> None:
        with self.assertRaises(ValueError):
            ev.nap_databench_lite(None, split="train")

        fake_rows = [
            {"dataset": "001_Forbes", "question": "Is age > 50?", "answer": False, "sample_answer": True, "type": "boolean"},
            {"dataset": "001_Forbes", "question": "Max age?", "answer": 99, "sample_answer": 80, "type": "number"},
        ]
        called_args: list[tuple[str, str | None, str | None]] = []

        def fake_load_dataset(path: str, name: str | None = None, split: str | None = None):
            called_args.append((path, name, split))
            return fake_rows

        with patch.dict("sys.modules", {"datasets": type("M", (), {"load_dataset": staticmethod(fake_load_dataset)})()}):
            out = ev.nap_databench_lite(None, gioi_han=2, seed=42, tai_bang_lite=False)

        self.assertEqual(called_args, [("cardiffnlp/databench", "semeval", "dev")])
        self.assertEqual(len(out), 2)


class TestConvFinQAIntactDialoguesAndTurns(unittest.TestCase):
    def test_intact_60_dialogues_no_fragmentation_and_turn_stats(self) -> None:
        # Tạo 80 hội thoại đa lượt (2..4 lượt) theo chuẩn annotation.dialogue_break / exe_ans_list
        docs = []
        for i in range(80):
            n_turns = [2, 3, 4, 4][i % 4]
            docs.append({
                "id": f"doc_{i:03d}",
                "pre_text": [f"Values in USD millions for doc {i}."],
                "post_text": ["Audited annual figures."],
                "table": [["Metric", "2024", "2025"], ["Revenue", "100", "120"]],
                "annotation": {
                    "dialogue_break": [f"Turn {t} question for doc {i}" for t in range(1, n_turns + 1)],
                    "exe_ans_list": [100 + t for t in range(1, n_turns + 1)],
                },
            })

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "convfinqa_dev.json"
            manifest = Path(tmp) / "cfq_manifest.json"
            p.write_text(json.dumps(docs), encoding="utf-8")

            turns = ev.nap_convfinqa_dev(p, so_hoi_thoai=60, gioi_han_luot=200, seed=42, manifest_path=manifest)
            self.assertGreater(len(turns), 180)
            self.assertLessEqual(len(turns), 200)

            # Kiểm tra 100% hội thoại được giữ nguyên vẹn từ lượt 1 đến total_turns (không cắt ngang)
            by_doc: dict[str, list[dict]] = {}
            for t in turns:
                by_doc.setdefault(t["doc_id"], []).append(t)
            self.assertLessEqual(len(by_doc), 60)
            for doc_id, doc_turns in by_doc.items():
                expected_n = doc_turns[0]["total_turns"]
                self.assertEqual([x["turn"] for x in doc_turns], list(range(1, expected_n + 1)), doc_id)
                for idx, x in enumerate(doc_turns):
                    self.assertEqual(len(x["history"]), idx)

            # Kiểm tra khóa `context` (ghép pre_text + post_text) & cờ `giu_lich_su=False` cho Ablation
            self.assertIn("Values in USD millions", turns[0]["context"])
            self.assertIn("Audited annual figures.", turns[0]["context"])
            turns_no_hist = ev.nap_convfinqa_dev(p, so_hoi_thoai=60, gioi_han_luot=200, seed=42, giu_lich_su=False)
            self.assertEqual([t["id"] for t in turns_no_hist], [t["id"] for t in turns])
            self.assertTrue(all(t["history"] == [] for t in turns_no_hist))

            # Kiểm tra khi gioi_han_luot=None chọn đúng 60 hội thoại nguyên vẹn
            turns_60 = ev.nap_convfinqa_dev(p, so_hoi_thoai=60, gioi_han_luot=None, seed=42)
            self.assertEqual(len({t["doc_id"] for t in turns_60}), 60)

            # Kiểm tra hàm thống kê EA theo lượt & so sánh Có vs Không Có Rewriter
            co_rw = [
                {"turn": 1, "ea_ok": True},
                {"turn": 2, "ea_ok": True},
                {"turn": 3, "ea_ok": True},
                {"turn": 4, "ea_ok": False},
                {"turn": 5, "ea_ok": True},  # gom vào Turn 4+
            ]
            khong_rw = [
                {"turn": 1, "ea_ok": True},
                {"turn": 2, "ea_ok": False},
                {"turn": 3, "ea_ok": False},
                {"turn": 4, "ea_ok": False},
                {"turn": 5, "ea_ok": False},
            ]
            stats = ev.thong_ke_ea_theo_luot(co_rw)
            self.assertEqual(stats["theo_luot"]["Turn 1"]["ea_pct"], 100.0)
            self.assertEqual(stats["theo_luot"]["Turn 4+"]["so_luot"], 2)
            self.assertEqual(stats["theo_luot"]["Turn 4+"]["ea_pct"], 50.0)
            self.assertEqual(stats["tong"]["ea_pct"], 80.0)

            cmp_rows = ev.so_sanh_rewriter_theo_luot(co_rw, khong_rw)
            by_turn = {r["luot"]: r for r in cmp_rows}
            self.assertEqual(by_turn["Turn 1"]["chenh_lech_diem_pct"], 0.0)
            self.assertEqual(by_turn["Turn 2"]["chenh_lech_diem_pct"], 100.0)
            self.assertEqual(by_turn["Turn 4+"]["chenh_lech_diem_pct"], 50.0)
            self.assertEqual(by_turn["Tong"]["chenh_lech_diem_pct"], 60.0)


class TestRunEvalIntegrationAndUserStudyFiles(unittest.TestCase):
    def test_run_eval_chay_external_suite_databench_and_convfinqa(self) -> None:
        import scripts.run_eval as reval

        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            db_file = tmp_p / "db_dev.jsonl"
            db_rows = [
                {"id": "db1", "dataset": "t1", "question": "Is revenue > 100?", "sample_answer": True, "type": "boolean", "table": [{"rev": 120}]},
                {"id": "db2", "dataset": "t1", "question": "What is revenue?", "sample_answer": 120.0, "type": "number", "table": [{"rev": 120}]},
                {"id": "db3", "dataset": "t1", "question": "Top category?", "sample_answer": "Retail", "type": "category", "table": [{"cat": "Retail"}]},
                {"id": "db4", "dataset": "t1", "question": "List tickers?", "sample_answer": ["MWG", "PNJ"], "type": "list[category]", "table": [{"ma": "MWG"}, {"ma": "PNJ"}]},
                {"id": "db5", "dataset": "t1", "question": "List values?", "sample_answer": [10, 20], "type": "list[number]", "table": [{"v": 10}, {"v": 20}]},
            ]
            db_file.write_text("\n".join(json.dumps(r) for r in db_rows), encoding="utf-8")

            cfq_file = tmp_p / "cfq_dev.json"
            cfq_docs = [
                {
                    "id": "cfq_01",
                    "table": [["Metric", "2024", "2025"], ["Revenue", "100", "120"]],
                    "annotation": {
                        "dialogue_break": ["What is revenue in 2024?", "What about 2025?", "What is the growth pct?"],
                        "exe_ans_list": [100, 120, 20.0],
                    },
                }
            ]
            cfq_file.write_text(json.dumps(cfq_docs), encoding="utf-8")

            def fake_dinh_tuyen(cau_hoi: str = "", lich_su=None, che_do: str = "llm_api", **kwargs):
                q = cau_hoi.lower()
                if "2024" in q:
                    code = "def solve(df):\n    return {'ans': 100}"
                elif "2025" in q:
                    code = "def solve(df):\n    return {'ans': 120}"
                elif "what is revenue" in q:
                    code = "def solve(df):\n    return {'ans': 120.5}"
                elif "is revenue" in q:
                    code = "def solve(df):\n    return {'ans': bool((df['rev'] > 100).any())}"
                elif "top category" in q:
                    code = "def solve(df):\n    return {'ans': '  retail  '}"
                elif "list tickers" in q:
                    # Trả thẳng list để sandbox bọc thành [{'gia_tri': ...}, ...]
                    code = "def solve(df):\n    return ['pnj', 'mwg']"
                elif "list values" in q:
                    code = "def solve(df):\n    return [20.1, 10.05]"
                else:
                    code = "def solve(df):\n    return {'ans': 20.0}"
                return {"cau_hoi_viet_lai": cau_hoi, "pandas_code": code}

            with patch("scripts.run_eval.sinh_pandas_bang_ngoai", side_effect=fake_dinh_tuyen):
                res_db = reval.chay_external_suite(
                    "databench_lite",
                    ["llm_api"],
                    seed=42,
                    limit=5,
                    input_file=str(db_file),
                    log_dir=tmp_p / "logs",
                    resume=False,
                    timeout_s=3.0,
                    use_subprocess=False,
                )
                db_logs = (tmp_p / "logs" / "databench_lite_llm_api_preds.jsonl").read_text(encoding="utf-8")
                self.assertEqual(res_db[0]["ea_pct"], 100.0, db_logs)
                self.assertEqual(res_db[0]["tong_cau"], 5)

                res_cfq = reval.chay_external_suite(
                    "convfinqa",
                    ["llm_api"],
                    seed=42,
                    limit=10,
                    input_file=str(cfq_file),
                    log_dir=tmp_p / "logs",
                    resume=False,
                    timeout_s=3.0,
                    use_subprocess=False,
                )
                cfq_logs = (tmp_p / "logs" / "convfinqa_llm_api_preds.jsonl").read_text(encoding="utf-8")
                self.assertEqual(res_cfq[0]["ea_pct"], 100.0, cfq_logs)
                self.assertEqual(res_cfq[0]["tong_cau"], 3)

    def test_user_study_csv_schema_and_no_fabricated_numbers(self) -> None:
        import csv

        csv_path = Path(__file__).resolve().parent / "dung_thu_nguoi_dung.csv"
        self.assertTrue(csv_path.is_file())
        with csv_path.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 4)
        self.assertEqual(
            list(rows[0].keys()),
            [
                "nguoi_dung",
                "bai",
                "phuong_phap",
                "thu_tu",
                "thoi_gian_giay",
                "do_dung",
                "so_lan_nho_tro_giup",
                "diem_lung_tung",
                "nhan_xet",
            ],
        )
        for r in rows:
            for col in ("thoi_gian_giay", "do_dung", "so_lan_nho_tro_giup", "diem_lung_tung", "nhan_xet"):
                self.assertEqual(r[col], "")

    def test_de_bai_a_b_numbers_match_v2_data(self) -> None:
        import pandas as pd

        df = pd.read_csv(Path(__file__).resolve().parents[1] / "data" / "v2" / "so_lieu.csv")

        def val(ma: str, nam: int, ct: str) -> int:
            return int(df[(df["ma_ck"] == ma) & (df["nam"] == nam) & (df["chi_tieu"] == ct)]["gia_tri_dong"].iloc[0])

        # Bài A (2025): MWG vs PNJ
        self.assertEqual(round(val("MWG", 2025, "loi_nhuan_sau_thue") / val("MWG", 2025, "von_chu_so_huu") * 100, 2), 21.32)
        self.assertEqual(round(val("MWG", 2025, "no_phai_tra") / val("MWG", 2025, "von_chu_so_huu"), 2), 1.53)
        self.assertEqual(round(val("PNJ", 2025, "loi_nhuan_sau_thue") / val("PNJ", 2025, "von_chu_so_huu") * 100, 2), 21.31)
        self.assertEqual(round(val("PNJ", 2025, "no_phai_tra") / val("PNJ", 2025, "von_chu_so_huu"), 2), 0.52)

        # Bài B (2024): FRT vs DGW
        self.assertEqual(round(val("FRT", 2024, "loi_nhuan_sau_thue") / val("FRT", 2024, "von_chu_so_huu") * 100, 2), 19.27)
        self.assertEqual(round(val("FRT", 2024, "no_phai_tra") / val("FRT", 2024, "von_chu_so_huu"), 2), 6.47)
        self.assertEqual(round(val("DGW", 2024, "loi_nhuan_sau_thue") / val("DGW", 2024, "von_chu_so_huu") * 100, 2), 14.89)
        self.assertEqual(round(val("DGW", 2024, "no_phai_tra") / val("DGW", 2024, "von_chu_so_huu"), 2), 1.82)


if __name__ == "__main__":
    unittest.main()
