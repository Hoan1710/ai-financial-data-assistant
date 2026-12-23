"""Unit test offline cho phân hệ `src/training/` (Prompts, Rejection Sampling, Leakage Guard, Split)."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

import pandas as pd

from src.training.kiem_tra_ro_ri import kiem_tra_ro_ri, loc_mau_ro_ri
from src.training.prompts import (
    SYSTEM_PROMPT_NLP_V2,
    SYSTEM_PROMPT_QLORA,
    SYSTEM_PROMPT_QLORA_SHA256,
    SYSTEM_PROMPT_SHA256,
    build_chatml_sample,
    build_user_prompt,
    validate_nlp_v2_payload,
)
from src.training.tao_du_lieu_sft import (
    ROOT_DIR,
    _convfinqa_table_to_df,
    _match_numeric_answer,
    build_sft_dataset,
    deduplicate_samples,
    generate_vn_bctc_candidates,
    split_by_conversation,
    verify_code_in_sandbox,
)


class TestTrainingPipeline(unittest.TestCase):
    def test_modelfile_contains_exact_system_prompt(self) -> None:
        modelfile = (ROOT_DIR / "src" / "training" / "Modelfile").read_text(encoding="utf-8")
        self.assertIn(SYSTEM_PROMPT_NLP_V2, modelfile)
        self.assertEqual(SYSTEM_PROMPT_NLP_V2, SYSTEM_PROMPT_QLORA)
        self.assertEqual(SYSTEM_PROMPT_SHA256, SYSTEM_PROMPT_QLORA_SHA256)
        self.assertEqual(len(SYSTEM_PROMPT_SHA256), 64)

    def test_no_df_head_stub_in_sft_generator_and_convfinqa_conversion(self) -> None:
        src_text = (ROOT_DIR / "src" / "training" / "tao_du_lieu_sft.py").read_text(encoding="utf-8")
        self.assertNotIn("return df.head(5)", src_text)

        sample_rec = {
            "id": "Single_AAPL/2002/page_23.pdf-1",
            "table": [
                ["", "2002", "2001"],
                ["net sales", "$ 5742", "$ 5363"],
                ["cost of sales", "4139", "4128"],
            ],
        }
        converted = _convfinqa_table_to_df(sample_rec)
        self.assertIsNotNone(converted)
        conv_df, ticker, years, metrics_list = converted
        self.assertEqual(ticker, "AAPL")
        self.assertEqual(years, [2001, 2002])
        self.assertEqual(metrics_list, ["net_sales", "cost_of_sales"])
        self.assertEqual(len(conv_df), 4)
        self.assertTrue(_match_numeric_answer([{"pct": 14.136}], 0.14136))

    def test_validate_nlp_v2_payload(self) -> None:
        valid = {
            "phien_ban_mau": "nlp-v2.0",
            "che_do": "qlora_local",
            "cau_hoi_goc": "ROE của DGW năm 2025?",
            "cau_hoi_viet_lai": "ROE của DGW năm 2025?",
            "trang_thai": "san_sang",
            "truong_can_lam_ro": [],
            "thong_diep": None,
            "don_vi_hien_thi": "ty_dong",
            "pham_vi_su_dung": {"ma": ["DGW"], "nam": [2025], "chi_tieu": ["loi_nhuan_sau_thue", "von_chu_so_huu"]},
            "pandas_code": "def solve(df):\n    return df.head(1)",
            "yeu_cau": None,
        }
        self.assertEqual(validate_nlp_v2_payload(valid), [])

        bad_abstain = dict(valid, trang_thai="can_hoi_lai", thong_diep=None)
        self.assertTrue(len(validate_nlp_v2_payload(bad_abstain)) >= 2)

    def test_rejection_sampling_blocks_unsafe_code(self) -> None:
        df = pd.DataFrame(
            [{"ma": "DGW", "nam": 2025, "pham_vi": "hop_nhat", "chi_tieu": "loi_nhuan_sau_thue", "gia_tri_dong": 554897159618, "ma_nguon": "DGW_2025_lnst"}]
        )
        ok, _, rows = verify_code_in_sandbox("def solve(df):\n    return df[['ma', 'nam', 'gia_tri_dong']]", df)
        self.assertTrue(ok)
        self.assertEqual(len(rows), 1)

        # Chặn import, open, dunder, while
        for malicious in (
            "import os\ndef solve(df):\n    return df",
            "def solve(df):\n    open('a.txt')\n    return df",
            "def solve(df):\n    x = ().__class__\n    return df",
            "def solve(df):\n    while True:\n        pass\n    return df",
        ):
            ok_bad, msg, _ = verify_code_in_sandbox(malicious, df)
            self.assertFalse(ok_bad, f"Phải chặn mã độc: {malicious}")
            self.assertIn("ASTError", msg)

    def test_conversation_grouped_split_has_zero_overlap(self) -> None:
        samples = []
        for c in range(20):
            for t in (1, 2, 3):
                samples.append({"id": f"s_{c}_{t}", "conversation_id": f"conv_{c}", "turn_index": t})
        train, val = split_by_conversation(samples, val_ratio=0.2, seed=42)
        train_cids = {s["conversation_id"] for s in train}
        val_cids = {s["conversation_id"] for s in val}
        self.assertEqual(len(train_cids & val_cids), 0)
        self.assertEqual(len(train) + len(val), len(samples))

    def test_leakage_guard_catches_overlap_and_cleans_conversation(self) -> None:
        up1 = build_user_prompt("Tính ROE của DGW năm 2025 là bao nhiêu?", ["DGW"])
        up2 = build_user_prompt("Còn năm 2024 thì sao?", ["DGW"])
        up3 = build_user_prompt("So sánh hàng tồn kho của MWG và FRT năm 2023.", ["MWG", "FRT"])
        payload_stub = {
            "phien_ban_mau": "nlp-v2.0",
            "che_do": "qlora_local",
            "cau_hoi_goc": "Tính ROE của DGW năm 2025 là bao nhiêu?",
            "cau_hoi_viet_lai": "Tính ROE của DGW năm 2025 là bao nhiêu?",
            "trang_thai": "can_hoi_lai",
            "truong_can_lam_ro": ["nam"],
            "thong_diep": "Hỏi lại",
            "don_vi_hien_thi": "ty_dong",
            "pham_vi_su_dung": {"ma": [], "nam": [], "chi_tieu": []},
            "pandas_code": None,
            "yeu_cau": None,
        }
        train_recs = [
            build_chatml_sample(up1, payload_stub, sample_id="t1", conversation_id="c_leak", source="vn", category="ratios_v2", turn_index=1),
            build_chatml_sample(up2, dict(payload_stub, cau_hoi_goc="Còn năm 2024 thì sao?"), sample_id="t2", conversation_id="c_leak", source="vn", category="multiturn", turn_index=2),
            build_chatml_sample(up3, dict(payload_stub, cau_hoi_goc="So sánh hàng tồn kho của MWG và FRT năm 2023."), sample_id="t3", conversation_id="c_clean", source="vn", category="compare_rank", turn_index=1),
        ]
        test_recs = [{"cau_hoi": "Tính ROE của DGW năm 2025 là bao nhiêu?"}]
        report = kiem_tra_ro_ri(train_recs, test_recs, threshold=0.85, use_embeddings=False)
        self.assertFalse(report["passed"])
        self.assertEqual(report["num_violations"], 1)

        cleaned = loc_mau_ro_ri(train_recs, report["violating_train_indices"])
        # Cả 2 lượt thuộc c_leak phải bị loại, chỉ còn c_clean
        self.assertEqual(len(cleaned), 1)
        self.assertEqual(cleaned[0]["conversation_id"], "c_clean")

    def test_mini_end_to_end_sft_build_on_v1_data(self) -> None:
        v1_so_lieu = ROOT_DIR / "data" / "v1" / "so_lieu.csv"
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            audit_path = tmp_dir / "audit_50.jsonl"
            stats = build_sft_dataset(
                so_lieu_path=v1_so_lieu,
                out_dir=tmp_dir,
                audit_out=audit_path,
                vn_target=120,
                skip_public=True,
                use_embeddings=False,
                seed=42,
            )
            self.assertEqual(stats["rejected_json"], 0)
            self.assertEqual(stats["rejected_ast_runtime"], 0)
            self.assertGreater(stats["train_count"], 30)
            self.assertGreater(stats["val_count"], 0)
            self.assertTrue((tmp_dir / "train_sft.jsonl").is_file())
            self.assertTrue((tmp_dir / "val_sft.jsonl").is_file())
            self.assertTrue(audit_path.is_file())

    def test_v2_candidate_diversity_and_orphan_multiturn_protection(self) -> None:
        import random
        from src.training.prompts import VALID_METRICS_V2

        rng = random.Random(42)
        cands = generate_vn_bctc_candidates(set(VALID_METRICS_V2), rng=rng, target_total=1000)
        cats = {}
        for item in cands:
            cats[item["category"]] = cats.get(item["category"], 0) + 1
        expected = {"lookup", "compare_rank", "ratios_v2", "filter_multi", "multiturn", "robustness", "abstention"}
        self.assertEqual(set(cats.keys()), expected)
        for cat, cnt in cats.items():
            self.assertGreaterEqual(cnt, 80, f"Nhóm {cat} quá ít mẫu: {cnt}")

        # Kiểm tra deduplicate_samples không để lại lượt > 1 mồ côi khi lượt 1 bị loại
        p_stub = {
            "phien_ban_mau": "nlp-v2.0",
            "che_do": "qlora_local",
            "cau_hoi_goc": "q",
            "cau_hoi_viet_lai": "q",
            "trang_thai": "can_hoi_lai",
            "truong_can_lam_ro": ["nam"],
            "thong_diep": "Hỏi lại",
            "don_vi_hien_thi": "ty_dong",
            "pham_vi_su_dung": {"ma": ["MWG"], "nam": [], "chi_tieu": []},
            "pandas_code": None,
            "yeu_cau": None,
        }
        s1_t1 = build_chatml_sample(build_user_prompt("Tính ROE của DGW năm 2025?", ["DGW"]), dict(p_stub, cau_hoi_goc="Tính ROE của DGW năm 2025?"), sample_id="a1", conversation_id="conv_block", source="vn", category="multiturn", turn_index=1)
        s1_t2 = build_chatml_sample(build_user_prompt("Còn năm 2024?", ["DGW"]), dict(p_stub, cau_hoi_goc="Còn năm 2024?"), sample_id="a2", conversation_id="conv_block", source="vn", category="multiturn", turn_index=2)
        s2_t1 = build_chatml_sample(build_user_prompt("So sánh hàng tồn kho của MWG và FRT năm 2023.", ["MWG", "FRT"]), dict(p_stub, cau_hoi_goc="So sánh hàng tồn kho của MWG và FRT năm 2023."), sample_id="b1", conversation_id="conv_keep", source="vn", category="multiturn", turn_index=1)
        s2_t2 = build_chatml_sample(build_user_prompt("Còn năm 2024?", ["MWG", "FRT"]), dict(p_stub, cau_hoi_goc="Còn năm 2024?"), sample_id="b2", conversation_id="conv_keep", source="vn", category="multiturn", turn_index=2)
        kept, dropped = deduplicate_samples(
            [s1_t1, s1_t2, s2_t1, s2_t2],
            excluded_questions=["Tính ROE của DGW năm 2025?"],
            use_embeddings=False,
        )
        self.assertEqual(dropped, 2)
        self.assertEqual([x["conversation_id"] for x in kept], ["conv_keep", "conv_keep"])


if __name__ == "__main__":
    unittest.main()
