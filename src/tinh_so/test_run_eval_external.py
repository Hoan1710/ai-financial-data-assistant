"""Kiểm thử tích hợp luồng đánh giá bảng ngoài trong `scripts/run_eval.py`."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

import pandas as pd

from scripts.run_eval import (
    _chuyen_bang_sang_df,
    chay_external_suite,
)
from src.hieu_cau.prompts import SYSTEM_PROMPT_EXTERNAL_TABLE, SYSTEM_PROMPT_FIX_EXTERNAL_TABLE


class TestRunEvalExternal(unittest.TestCase):
    def test_chuyen_bang_sang_df_variants(self):
        # 1. DataFrame trực tiếp
        df_src = pd.DataFrame({"a": [1, 2], "b": ["x", "y"]})
        df1 = _chuyen_bang_sang_df({"df": df_src})
        self.assertEqual(list(df1.columns), ["a", "b"])
        self.assertEqual(len(df1), 2)

        # 2. Dict cột -> list
        df2 = _chuyen_bang_sang_df({"table": {"col_x": [10, 20], "col_y": [30, 40]}})
        self.assertEqual(list(df2.columns), ["col_x", "col_y"])
        self.assertEqual(df2["col_x"].tolist(), [10, 20])

        # 3. list[dict]
        df3 = _chuyen_bang_sang_df({"data": [{"k": "v1"}, {"k": "v2"}]})
        self.assertEqual(df3["k"].tolist(), ["v1", "v2"])

        # 4. ConvFinQA list-of-lists có header trống và trùng tên
        raw_conv = [
            ["", "2020", "2020", "Note"],
            ["Revenue", "$100", "$120"],
            ["Profit", "$10", "$15", "ok"],
        ]
        df4 = _chuyen_bang_sang_df({"table": raw_conv})
        self.assertEqual(list(df4.columns), ["col_0", "2020", "2020_2", "Note"])
        self.assertEqual(df4.iloc[0]["col_0"], "Revenue")
        self.assertTrue(pd.isna(df4.iloc[0]["Note"]))

    def test_databench_five_answer_types_end_to_end(self):
        df_db = pd.DataFrame({
            "company": ["Alpha", "Beta", "Gamma", "Delta"],
            "sector": ["Tech", "Retail", "Tech", "Health"],
            "eps_q1_2020": [1.5, 0.8, 2.2, 1.1],
            "profitable": [True, False, True, True],
        })
        items = [
            {"id": "DB1", "question": "Are there any unprofitable companies?", "answer": True, "df": df_db},
            {"id": "DB2", "question": "What is the max EPS in Q1 2020?", "answer": 2.2, "df": df_db},
            {"id": "DB3", "question": "Which company has the highest EPS?", "answer": "Gamma", "df": df_db},
            {"id": "DB4", "question": "List companies in Tech sector.", "answer": ["Alpha", "Gamma"], "df": df_db},
            {"id": "DB5", "question": "Top 2 EPS values descending.", "answer": [2.2, 1.5], "df": df_db},
        ]
        code_map = {
            "unprofitable": "def solve(df):\n    return bool((~df['profitable']).any())",
            "max EPS": "def solve(df):\n    return float(df['eps_q1_2020'].max())",
            "highest EPS": "def solve(df):\n    return str(df.loc[df['eps_q1_2020'].idxmax(), 'company'])",
            "Tech sector": "def solve(df):\n    return df[df['sector'] == 'Tech']['company'].tolist()",
            "Top 2 EPS": "def solve(df):\n    return df['eps_q1_2020'].nlargest(2).tolist()",
        }
        seen_prompts: list[tuple[str, str]] = []

        def fake_llm(sys_p: str, usr_p: str) -> str:
            seen_prompts.append((sys_p, usr_p))
            for key, code in code_map.items():
                if key in usr_p:
                    return json.dumps({"trang_thai": "san_sang", "pandas_code": code})
            raise AssertionError(f"Unexpected prompt: {usr_p}")

        with tempfile.TemporaryDirectory() as tmp:
            rows = chay_external_suite(
                "databench_lite",
                ["llm_api"],
                seed=42,
                limit=None,
                log_dir=Path(tmp),
                resume=False,
                items=items,
                llm_fn=fake_llm,
            )
            self.assertEqual(len(rows), 1)
            r = rows[0]
            self.assertEqual(r["tong_cau"], 5)
            self.assertEqual(r["ea_pct"], 100.0)
            self.assertEqual(r["pa_pct"], 100.0)
            self.assertEqual(r["so_loi_runtime"], 0)
            self.assertEqual(seen_prompts[0][0], SYSTEM_PROMPT_EXTERNAL_TABLE)
            self.assertIn("eps_q1_2020", seen_prompts[1][1])

    def test_convfinqa_multiturn_qlora_local_and_percent(self):
        table = [
            ["Metric", "2020", "2021"],
            ["Revenue", "$1,000", "$1,250"],
        ]
        items = [{
            "doc_id": "CONV1",
            "turn": 2,
            "question": "What was the percentage growth from 2020 to 2021?",
            "answer": "25%",
            "history": [{"question": "What was Revenue in 2020?", "answer": 1000}],
            "context": "Values in USD millions.",
            "table": table,
        }]
        captured_msgs: list[list[dict[str, str]]] = []

        def fake_ollama(messages: list[dict[str, str]]) -> str:
            captured_msgs.append(messages)
            code = (
                "def solve(df):\n"
                "    row = df[df['Metric'] == 'Revenue'].iloc[0]\n"
                "    v0 = float(str(row['2020']).replace('$', '').replace(',', ''))\n"
                "    v1 = float(str(row['2021']).replace('$', '').replace(',', ''))\n"
                "    return (v1 - v0) / v0"
            )
            return json.dumps({
                "trang_thai": "san_sang",
                "cau_hoi_viet_lai": "Revenue percentage growth from 2020 to 2021?",
                "pandas_code": code,
            })

        with tempfile.TemporaryDirectory() as tmp:
            rows = chay_external_suite(
                "convfinqa",
                ["qlora_local"],
                seed=42,
                limit=None,
                log_dir=Path(tmp),
                resume=False,
                items=items,
                ollama_fn=fake_ollama,
                ollama_ready_fn=lambda: True,
            )
            self.assertEqual(rows[0]["ea_pct"], 100.0)
            self.assertEqual(rows[0]["pa_pct"], 100.0)
            self.assertEqual(rows[0]["so_loi_runtime"], 0)
            self.assertEqual(captured_msgs[0][0]["content"], SYSTEM_PROMPT_EXTERNAL_TABLE)
            self.assertIn("What was Revenue in 2020?", captured_msgs[0][1]["content"])
            self.assertIn("Values in USD millions.", captured_msgs[0][1]["content"])

    def test_external_self_correction_loop(self):
        items = [{
            "id": "SC1",
            "question": "Total revenue?",
            "answer": 125,
            "df": pd.DataFrame({"revenue": [50, 75]}),
        }]
        calls: list[str] = []

        def fake_llm(sys_p: str, usr_p: str) -> str:
            calls.append(sys_p)
            if sys_p == SYSTEM_PROMPT_EXTERNAL_TABLE:
                return json.dumps({
                    "trang_thai": "san_sang",
                    "pandas_code": "def solve(df):\n    return int(df['wrong_col'].sum())",
                })
            self.assertEqual(sys_p, SYSTEM_PROMPT_FIX_EXTERNAL_TABLE)
            return json.dumps({
                "trang_thai": "san_sang",
                "pandas_code": "def solve(df):\n    return int(df['revenue'].sum())",
            })

        with tempfile.TemporaryDirectory() as tmp:
            rows = chay_external_suite(
                "databench_lite",
                ["llm_api"],
                seed=42,
                limit=None,
                log_dir=Path(tmp),
                resume=False,
                max_vong_sua=2,
                items=items,
                llm_fn=fake_llm,
            )
            self.assertEqual(rows[0]["ea_pct"], 100.0)
            self.assertEqual(rows[0]["self_correction_rate_pct"], 100.0)
            self.assertEqual(rows[0]["so_loi_runtime"], 0)
            log_line = (Path(tmp) / "databench_lite_llm_api_preds.jsonl").read_text(encoding="utf-8").strip()
            rec = json.loads(log_line)
            self.assertEqual(rec["so_vong_sua"], 1)
            self.assertEqual(len(calls), 2)

    def test_resume_jsonl_and_error_counted_in_denominator(self):
        items = [
            {"id": "R1", "question": "Sum x?", "answer": 3, "df": pd.DataFrame({"x": [1, 2]})},
            {"id": "R2", "question": "Sum y?", "answer": 7, "df": pd.DataFrame({"y": [3, 4]})},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            log_dir = Path(tmp)
            # Lỗi chế độ không hợp lệ vẫn tính đủ trong mẫu số (không crash)
            rows_err = chay_external_suite(
                "databench_lite",
                ["rule"],
                seed=42,
                limit=None,
                log_dir=log_dir,
                resume=False,
                items=items,
            )
            self.assertEqual(rows_err[0]["tong_cau"], 2)
            self.assertEqual(rows_err[0]["ea_pct"], 0.0)
            self.assertEqual(rows_err[0]["so_loi_runtime"], 2)

            # Kiểm tra --resume bỏ qua mẫu đã ghi sẵn
            log_path = log_dir / "databench_lite_llm_api_preds.jsonl"
            pre_rec = {
                "id": "R1",
                "suite": "databench_lite",
                "mode": "llm_api",
                "cau_hoi": "Sum x?",
                "cau_hoi_viet_lai": "Sum x?",
                "pandas_code": "def solve(df):\n    return int(df['x'].sum())",
                "so_vong_sua": 0,
                "trang_thai": "tra_loi",
                "pred": 3,
                "gold": 3,
                "pa_ok": True,
                "ea_ok": True,
                "hallucinated": False,
                "abstention_pred": False,
                "abstention_gold": False,
                "turn": 1,
                "latency_ms": 1.0,
                "loi": None,
            }
            log_path.write_text(json.dumps(pre_rec) + "\n", encoding="utf-8")

            called_questions: list[str] = []

            def fake_llm(sys_p: str, usr_p: str) -> str:
                called_questions.append(usr_p)
                return json.dumps({
                    "trang_thai": "san_sang",
                    "pandas_code": "def solve(df):\n    return int(df['y'].sum())",
                })

            rows_resume = chay_external_suite(
                "databench_lite",
                ["llm_api"],
                seed=42,
                limit=None,
                log_dir=log_dir,
                resume=True,
                items=items,
                llm_fn=fake_llm,
            )
            self.assertEqual(len(called_questions), 1)
            self.assertIn("Sum y?", called_questions[0])
            self.assertEqual(rows_resume[0]["tong_cau"], 2)
            self.assertEqual(rows_resume[0]["ea_pct"], 100.0)


if __name__ == "__main__":
    unittest.main()
