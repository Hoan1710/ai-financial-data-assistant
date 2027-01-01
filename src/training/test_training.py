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

    def test_qwen35_4b_modelfile_and_notebook_integrity(self) -> None:
        import ast

        modelfile_path = ROOT_DIR / "src" / "training" / "Modelfile.qwen35_4b"
        self.assertTrue(modelfile_path.is_file())
        mf_text = modelfile_path.read_text(encoding="utf-8")
        self.assertIn(SYSTEM_PROMPT_NLP_V2, mf_text)
        self.assertIn("<think>\n\n</think>", mf_text)
        self.assertIn("PARAMETER num_ctx 4096", mf_text)
        self.assertIn("PARAMETER temperature 0", mf_text)
        self.assertIn("PARAMETER seed 42", mf_text)
        self.assertIn("FROM ./vnfin-qwen35-4b-q4_k_m.gguf", mf_text)

        nb_path = ROOT_DIR / "notebooks" / "finetune_qwen35_4b_a100.ipynb"
        self.assertTrue(nb_path.is_file())
        nb = json.loads(nb_path.read_text(encoding="utf-8"))
        self.assertEqual(nb.get("nbformat"), 4)
        code_cells = [c for c in nb.get("cells", []) if c.get("cell_type") == "code"]
        self.assertGreaterEqual(len(code_cells), 10)

        full_code_parts: list[str] = []
        for idx, cell in enumerate(code_cells):
            src = "".join(cell.get("source", []))
            ast.parse(src, filename=f"{nb_path.name}:code_cell_{idx}")
            full_code_parts.append(src)

        combined = "\n".join(full_code_parts)
        for marker in (
            "unsloth/Qwen3.5-4B",
            "enable_thinking",
            "finetune_vision_layers=False",
            "resume_from_checkpoint",
            "thinking_leak_rate_pct",
            "mmproj",
            "run_config.json",
            "train_val_loss_300dpi.png",
            "val_checkpoint_comparison.csv",
        ):
            self.assertIn(marker, combined, f"Notebook thiếu chốt bảo vệ: {marker}")

    def test_19_metric_sft_candidates_execute_cleanly_in_sandbox(self) -> None:
        import random
        from src.training.prompts import VALID_METRICS_V2, VALID_TICKERS, VALID_YEARS

        self.assertEqual(len(VALID_METRICS_V2), 19)
        rows = []
        for t in VALID_TICKERS:
            for y in VALID_YEARS:
                base = {
                    "doanh_thu_thuan": 100_000,
                    "gia_von_hang_ban": 80_000,
                    "loi_nhuan_gop": 20_000,
                    "chi_phi_lai_vay": 1_000,
                    "loi_nhuan_truoc_thue": 10_000,
                    "loi_nhuan_sau_thue": 8_000,
                    "khau_hao_tscd": 2_000,
                    "tien_thuan_hdkd": 9_000,
                    "mua_sam_tscd": -3_000,
                    "tai_san_ngan_han": 60_000,
                    "tien_va_tuong_duong_tien": 10_000,
                    "dau_tu_tc_ngan_han": 5_000,
                    "hang_ton_kho": 20_000,
                    "tong_tai_san": 100_000,
                    "no_phai_tra": 60_000,
                    "no_ngan_han": 40_000,
                    "vay_ngan_han": 15_000,
                    "vay_dai_han": 10_000,
                    "von_chu_so_huu": 40_000,
                }
                for m, val in base.items():
                    rows.append({
                        "ma": t,
                        "nam": y,
                        "pham_vi": "hop_nhat",
                        "chi_tieu": m,
                        "gia_tri_dong": val,
                        "ma_nguon": f"{t}_{y}_{m}",
                    })
        df = pd.DataFrame(rows)
        cands = generate_vn_bctc_candidates(set(VALID_METRICS_V2), rng=random.Random(42), target_total=1200, df=df)
        executed = 0
        for rec in cands:
            assistant_json = json.loads(rec["messages"][2]["content"])
            self.assertEqual(validate_nlp_v2_payload(assistant_json), [], assistant_json)
            if assistant_json["trang_thai"] == "san_sang":
                ok, err, _ = verify_code_in_sandbox(assistant_json["pandas_code"], df, allow_empty=True)
                self.assertTrue(ok, f"Lỗi sandbox ở {rec['id']}: {err}\n{assistant_json['pandas_code']}")
                executed += 1
        self.assertGreater(executed, 300)

    def test_unseen_tickers_vnm_ree_excluded_from_sft_dataset(self) -> None:
        import pandas as pd
        import re
        from src.training.tao_du_lieu_sft import build_sft_dataset

        rows = []
        base_metrics = ("doanh_thu_thuan", "loi_nhuan_gop", "loi_nhuan_sau_thue", "tien_thuan_hdkd")
        for ma, base in (("MWG", 100), ("FRT", 60), ("PNJ", 40), ("FPT", 70), ("VNM", 90), ("REE", 30)):
            for nam in (2023, 2024, 2025):
                for m_idx, ct in enumerate(base_metrics):
                    rows.append({
                        "ma_ck": ma,
                        "nam": nam,
                        "pham_vi": "hop_nhat",
                        "chi_tieu": ct,
                        "gia_tri_dong": (base + m_idx * 5) * 1_000_000_000,
                        "don_vi_chuan": "dong",
                        "ma_nguon": f"{ma}_{nam}_{ct}",
                        "trang_thai": "hop_le",
                    })
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            csv_path = tmp_path / "so_lieu_mock.csv"
            pd.DataFrame(rows).to_csv(csv_path, index=False, encoding="utf-8-sig")
            stats = build_sft_dataset(
                so_lieu_path=csv_path,
                out_dir=tmp_path / "out",
                audit_out=None,
                vn_target=160,
                skip_public=True,
                use_embeddings=False,
                seed=42,
                unseen_tickers=("VNM", "REE"),
            )
            self.assertEqual(stats["active_train_tickers"], ["FPT", "FRT", "MWG", "PNJ"])
            self.assertEqual(stats["unseen_tickers_excluded"], ["REE", "VNM"])
            pat_unseen = re.compile(r"\b(?:VNM|REE)\b")
            for split_name in ("train_sft.jsonl", "val_sft.jsonl"):
                txt = (tmp_path / "out" / split_name).read_text(encoding="utf-8")
                self.assertIsNone(pat_unseen.search(txt), f"Phát hiện VNM/REE rò rỉ trong {split_name}!")
                for line in txt.splitlines():
                    if not line.strip():
                        continue
                    rec = json.loads(line)
                    payload = json.loads(rec["messages"][2]["content"])
                    if (
                        payload["trang_thai"] == "ngoai_pham_vi"
                        and "ngoài phạm vi dữ liệu" in str(payload.get("thong_diep") or "").lower()
                        and re.search(r"\bFPT\b", payload["cau_hoi_goc"])
                    ):
                        self.fail(f"FPT bị gắn nhầm ngoai_pham_vi mã doanh nghiệp: {payload['cau_hoi_goc']}")

    def test_sft_v4_19_metric_formulas_and_code_styles(self) -> None:
        from src.training.prompts import VALID_METRICS_V2, VALID_TICKERS, VALID_YEARS
        from src.training.sinh_v4_core import RATIOS, code_delta_pct, code_growth, code_ratio, _DELTA_PCT_MAP

        rows = []
        for idx, t in enumerate(VALID_TICKERS):
            for y_idx, y in enumerate(VALID_YEARS):
                mult = 1.0 + 0.1 * y_idx + 0.05 * idx
                base_vals = {
                    "doanh_thu_thuan": 100_000 * mult,
                    "gia_von_hang_ban": 75_000 * mult,
                    "loi_nhuan_gop": 25_000 * mult,
                    "chi_phi_lai_vay": 1_500 * mult,
                    "loi_nhuan_truoc_thue": 12_000 * mult,
                    "loi_nhuan_sau_thue": 9_600 * mult,
                    "khau_hao_tscd": 2_500 * mult,
                    "tien_thuan_hdkd": 11_000 * mult,
                    "mua_sam_tscd": -3_000 * mult,
                    "tai_san_ngan_han": 60_000 * mult,
                    "tien_va_tuong_duong_tien": 12_000 * mult,
                    "dau_tu_tc_ngan_han": 6_000 * mult,
                    "hang_ton_kho": 18_000 * mult,
                    "tong_tai_san": 100_000 * mult,
                    "no_phai_tra": 55_000 * mult,
                    "no_ngan_han": 35_000 * mult,
                    "vay_ngan_han": 15_000 * mult,
                    "vay_dai_han": 10_000 * mult,
                    "von_chu_so_huu": 45_000 * mult,
                }
                for m, val in base_vals.items():
                    rows.append({
                        "ma": t,
                        "nam": y,
                        "pham_vi": "hop_nhat",
                        "chi_tieu": m,
                        "gia_tri_dong": val,
                        "ma_nguon": f"{t}_{y}_{m}",
                    })
        df = pd.DataFrame(rows)
        self.assertGreaterEqual(len(RATIOS), 23)
        for key in RATIOS:
            self.assertTrue(set(RATIOS[key]["metrics"]) <= set(VALID_METRICS_V2), f"Unknown metric in {key}")
            for style in (0, 1):
                code = code_ratio(["MWG", "DGW"], [2024, 2025], key, style=style)
                ok, err, out_rows = verify_code_in_sandbox(code, df, allow_empty=False)
                self.assertTrue(ok, f"Formula {key} style={style} failed: {err}\n{code}")
                self.assertEqual(len(out_rows), 4)
        for key in _DELTA_PCT_MAP:
            for style in (0, 1):
                code = code_delta_pct(["MWG", "DGW"], 2023, 2025, key, style=style)
                ok, err, out_rows = verify_code_in_sandbox(code, df, allow_empty=False)
                self.assertTrue(ok, f"delta_pct {key} style={style} failed: {err}\n{code}")
                self.assertEqual(len(out_rows), 2)
        for style in (0, 1):
            code = code_growth(["MWG"], 2025, "doanh_thu_thuan", y0=2023, style=style)
            ok, err, out_rows = verify_code_in_sandbox(code, df, allow_empty=False)
            self.assertTrue(ok, f"growth 2023->2025 style={style} failed: {err}\n{code}")
            self.assertEqual(len(out_rows), 1)

    def test_sft_v4_generators_and_end_to_end_invariants(self) -> None:
        from collections import defaultdict
        import random
        import re
        from src.training.sinh_v4 import _count_unseen_hits, accept_paraphrase, build_v4
        from src.training.sinh_v4_gen import Ctx, gen_abstention, gen_compound, gen_multiturn

        # Kiểm tra accept_paraphrase bảo toàn mã/năm/số/đơn vị, không chặn nhầm DTT/LNG/FCF, chặn alias unseen
        known = {"MWG", "DGW", "FPT", "FRT", "VNM", "REE"}
        unseen = {"VNM", "REE"}
        self.assertTrue(accept_paraphrase("Tính DTT và FCF của MWG năm 2025 theo tỷ đồng.", "Cho biết doanh thu thuần và FCF của MWG năm 2025 (đơn vị tỷ đồng)?", unseen, known))
        self.assertFalse(accept_paraphrase("Doanh thu MWG năm 2025 theo triệu đồng.", "Doanh thu MWG năm 2025 theo tỷ đồng.", unseen, known))
        self.assertFalse(accept_paraphrase("Doanh thu MWG năm 2025.", "Doanh thu của Vinamilk năm 2025.", unseen, known))
        self.assertFalse(accept_paraphrase("Doanh thu MWG năm 2025.", "Doanh thu MWG năm 2024.", unseen, known))

        rows = []
        for idx, ma in enumerate(("BMP", "DGW", "FPT", "FRT", "MWG", "PNJ", "VNM", "REE")):
            for y_idx, nam in enumerate((2023, 2024, 2025)):
                scale = (100 + idx * 15 + y_idx * 12) * 1_000_000_000
                vals = {
                    "doanh_thu_thuan": scale,
                    "gia_von_hang_ban": scale * 0.72,
                    "loi_nhuan_gop": scale * 0.28,
                    "chi_phi_lai_vay": scale * 0.02,
                    "loi_nhuan_truoc_thue": scale * 0.12,
                    "loi_nhuan_sau_thue": scale * 0.095,
                    "khau_hao_tscd": scale * 0.03,
                    "tien_thuan_hdkd": scale * (0.11 if idx % 3 != 0 else -0.02),
                    "mua_sam_tscd": -scale * 0.03,
                    "tai_san_ngan_han": scale * 0.60,
                    "tien_va_tuong_duong_tien": scale * 0.15,
                    "dau_tu_tc_ngan_han": scale * 0.05,
                    "hang_ton_kho": scale * 0.18,
                    "tong_tai_san": scale * 1.10,
                    "no_phai_tra": scale * 0.55,
                    "no_ngan_han": scale * 0.35,
                    "vay_ngan_han": scale * 0.15,
                    "vay_dai_han": scale * 0.12,
                    "von_chu_so_huu": scale * 0.55,
                }
                for ct, v in vals.items():
                    rows.append({
                        "ma_ck": ma, "nam": nam, "pham_vi": "hop_nhat", "chi_tieu": ct,
                        "gia_tri_dong": v, "don_vi_chuan": "dong",
                        "ma_nguon": f"{ma}_{nam}_{ct}", "trang_thai": "hop_le",
                    })
        df_mock = pd.DataFrame(rows).rename(columns={"ma_ck": "ma"})
        df_train = df_mock[~df_mock["ma"].isin(unseen)].reset_index(drop=True)
        ctx = Ctx(df_train, random.Random(42))

        mt = gen_multiturn(ctx, 40)
        mt_by_c: dict[str, list[int]] = defaultdict(list)
        for s in mt:
            mt_by_c[s["conversation_id"]].append(s["turn_index"])
        for cid, idxs in mt_by_c.items():
            self.assertEqual(sorted(idxs), list(range(1, len(idxs) + 1)), f"Non-contiguous turns in {cid}: {idxs}")
            self.assertGreaterEqual(len(idxs), 2)

        abst, near = gen_abstention(ctx, 180)
        subtypes = {s["subtype"] for s in abst}
        expected_subtypes = {
            "thieu_ma", "thieu_nam", "thieu_chi_tieu", "mo_ho",
            "oos_metric", "oos_period", "oos_entity", "khuyen_nghi", "injection", "offtopic",
        }
        self.assertEqual(subtypes, expected_subtypes)
        self.assertGreater(len(near), 0)

        cmp_s = gen_compound(ctx, 40)
        for s in cmp_s:
            payload = json.loads(s["messages"][2]["content"])
            ok, err, _ = verify_code_in_sandbox(payload["pandas_code"], df_train, allow_empty=False)
            self.assertTrue(ok, f"Compound failed: {err}\n{payload['pandas_code']}")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            csv_path = tmp_path / "so_lieu_v4_mock.csv"
            pd.DataFrame(rows).to_csv(csv_path, index=False, encoding="utf-8-sig")
            out_dir = tmp_path / "out_v4"
            stats = build_v4(
                so_lieu=csv_path,
                out_dir=out_dir,
                audit_out=tmp_path / "audit_100.jsonl",
                target_total=320,
                legacy_target=80,
                skip_public=True,
                use_embeddings=False,
                use_gemini=False,
                synth_frac=0.06,
                seed=42,
                unseen_tickers=("VNM", "REE"),
                exclude_test_jsons=[],
            )
            self.assertEqual(stats["val_synthetic_count"], 0)
            self.assertLessEqual(stats["synthetic_ratio"], 0.08)
            self.assertEqual(stats["dropped_orphan_multiturn"], 0)
            tr_rows = [json.loads(l) for l in (out_dir / "train_sft.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
            va_rows = [json.loads(l) for l in (out_dir / "val_sft.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
            self.assertEqual(_count_unseen_hits(tr_rows + va_rows, unseen), 0)
            self.assertEqual(len({s["conversation_id"] for s in tr_rows} & {s["conversation_id"] for s in va_rows}), 0)
            self.assertEqual(
                len({str(s.get("split_group") or s["conversation_id"]) for s in tr_rows} & {str(s.get("split_group") or s["conversation_id"]) for s in va_rows}),
                0,
            )
            self.assertEqual(sum(1 for s in va_rows if s.get("source") == "vn_bctc_v2_synth"), 0)
            leak = json.loads((out_dir / "leakage_audit_report.json").read_text(encoding="utf-8"))
            self.assertEqual(leak["prompt_sha256_mismatches"], 0)
            self.assertEqual(leak["unseen_ticker_hits"], 0)
            self.assertEqual(leak["conversation_id_overlap"], 0)
            self.assertEqual(leak["split_group_overlap"], 0)
            self.assertEqual(leak["val_synthetic_count"], 0)
            self.assertTrue((tmp_path / "audit_100.jsonl").is_file())


if __name__ == "__main__":
    unittest.main()
