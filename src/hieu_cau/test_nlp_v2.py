"""Kiểm thử toàn diện pipeline Neuro-Symbolic NLP v2 (`src/hieu_cau/`)."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from src.hieu_cau import (
    FEW_SHOT_M3,
    SYSTEM_PROMPT_QLORA,
    SYSTEM_PROMPT_QLORA_SHA256,
    SchemaRetriever,
    _trich_json,
    dinh_tuyen,
    doc_cau_hoi,
    kiem_tra_ollama_san_sang,
    sinh_direct_cot,
    sinh_pandas_llm_api,
    sinh_pandas_qlora_local,
    sua_code_pandas,
    tao_user_prompt_qlora,
    tinh_chinh_nguong_tau,
    viet_lai_cau_hoi,
)
from src.tinh_so.du_lieu import nap_du_lieu
from src.tinh_so.ket_noi import xu_ly_cau_hoi_v2
from src.tinh_so.sandbox_pandas import kiem_tra_ast, thuc_thi_sandbox
from src.training.prompts import (
    SYSTEM_PROMPT_SHA256,
    build_user_prompt,
    validate_nlp_v2_payload,
)


ROOT = Path(__file__).resolve().parents[2]


class TestQueryRewriter(unittest.TestCase):
    def setUp(self):
        self.lich_su_loc = [{
            "cau_hoi_viet_lai": "Trong MWG, FRT, PNJ và DGW năm 2025, mã nào có LNST dương nhưng tiền kinh doanh âm?",
            "ma_da_xet": ["MWG", "FRT", "PNJ", "DGW"],
            "ma_ket_qua": ["DGW"],
            "nam": [2025],
            "chi_tieu": ["loi_nhuan_sau_thue", "tien_thuan_hdkd"],
            "tom_tat_bang": "DGW",
        }]

    def test_independent_query_fast_path(self):
        res = viet_lai_cau_hoi("ROE của MWG năm 2025 là bao nhiêu?")
        self.assertEqual(res["trang_thai"], "san_sang")
        self.assertFalse(res["da_viet_lai"])
        self.assertEqual(res["cau_hoi_viet_lai"], "ROE của MWG năm 2025 là bao nhiêu?")
        self.assertLess(res["thoi_gian_ms"], 50.0)

    def test_empty_history_and_reset_block_hallucination(self):
        for q in ("Còn năm 2024 thì sao?", "ROE của mã đó năm 2025?", "Thêm PNJ vào nữa"):
            with self.subTest(q=q):
                res = viet_lai_cau_hoi(q, [], [])
                self.assertEqual(res["trang_thai"], "can_hoi_lai")
                self.assertFalse(res["da_viet_lai"])

        res_reset = viet_lai_cau_hoi("Còn năm 2024 thì sao?", [], self.lich_su_loc, bat_dau_lai=True)
        self.assertEqual(res_reset["trang_thai"], "can_hoi_lai")

    def test_four_turn_chain_distinguishes_examined_vs_result_scope(self):
        # Lượt 2: đổi năm -> phải giữ đủ 4 mã `ma_da_xet`
        t2 = viet_lai_cau_hoi("Còn năm 2024 thì sao?", [], self.lich_su_loc)
        self.assertEqual(t2["trang_thai"], "san_sang")
        self.assertTrue(t2["da_viet_lai"])
        self.assertIn("2024", t2["cau_hoi_viet_lai"])
        for ticker in ("MWG", "FRT", "PNJ", "DGW"):
            self.assertIn(ticker, t2["cau_hoi_viet_lai"])

        # Lượt 3: hỏi tiếp theo đại từ kết quả -> chỉ trỏ về `ma_ket_qua` (DGW)
        t3 = viet_lai_cau_hoi("ROE của mã đó năm 2025 là bao nhiêu?", [], self.lich_su_loc)
        self.assertEqual(t3["trang_thai"], "san_sang")
        self.assertIn("DGW", t3["cau_hoi_viet_lai"])
        self.assertNotIn("mã đó", t3["cau_hoi_viet_lai"].lower())

        # Lượt 4: hỏi theo `công ty đứng đầu vừa rồi` -> lấy mã đầu tiên trong `ma_ket_qua`
        hist_rank = [{
            "cau_hoi_viet_lai": "Xếp hạng MWG và PNJ theo doanh thu thuần năm 2025",
            "ma_da_xet": ["MWG", "PNJ"],
            "ma_ket_qua": ["MWG", "PNJ"],
            "nam": [2025],
            "chi_tieu": ["doanh_thu_thuan"],
            "tom_tat_bang": "MWG > PNJ",
        }]
        t4 = viet_lai_cau_hoi("Công ty đứng đầu vừa rồi có tồn kho bao nhiêu?", [], hist_rank)
        self.assertEqual(t4["trang_thai"], "san_sang")
        self.assertEqual(t4["cau_hoi_viet_lai"], "MWG có tồn kho bao nhiêu năm 2025?")

    def test_add_ticker_preserves_previous_conditions(self):
        hist_small = [{
            "cau_hoi_viet_lai": "Trong PNJ và DGW năm 2024, mã nào có tiền kinh doanh âm?",
            "ma_da_xet": ["PNJ", "DGW"],
            "ma_ket_qua": ["DGW"],
            "nam": [2024],
            "chi_tieu": ["tien_thuan_hdkd"],
            "tom_tat_bang": "DGW",
        }]
        res = viet_lai_cau_hoi("Thêm MWG vào nữa", [], hist_small)
        self.assertEqual(res["trang_thai"], "san_sang")
        for ticker in ("PNJ", "DGW", "MWG"):
            self.assertIn(ticker, res["cau_hoi_viet_lai"])
        self.assertIn("2024", res["cau_hoi_viet_lai"])

    def test_empty_result_pronoun_and_ambiguous_two_year_followup(self):
        hist_empty = [{**self.lich_su_loc[0], "ma_ket_qua": []}]
        res_empty = viet_lai_cau_hoi("ROE của mã đó năm 2025?", [], hist_empty)
        self.assertEqual(res_empty["trang_thai"], "can_hoi_lai")

        hist_2y = [{
            "cau_hoi_viet_lai": "Doanh thu thuần MWG năm 2025 tăng bao nhiêu so với 2024?",
            "ma_da_xet": ["MWG"],
            "ma_ket_qua": ["MWG"],
            "nam": [2024, 2025],
            "chi_tieu": ["doanh_thu_thuan"],
            "tom_tat_bang": "",
        }]
        res_2y = viet_lai_cau_hoi("Còn năm 2023?", [], hist_2y)
        self.assertEqual(res_2y["trang_thai"], "can_hoi_lai")
        self.assertIn("nam_goc", res_2y["truong_can_lam_ro"])

    def test_llm_fallback_for_complex_multiturn(self):
        res = viet_lai_cau_hoi(
            "Xét lại trường hợp tương tự cho quý trước? Không, ý tôi là so với mã kia",
            [],
            self.lich_su_loc,
            llm_fn=lambda sys_p, usr_p: "So sánh doanh thu thuần DGW và MWG năm 2025",
        )
        self.assertEqual(res["trang_thai"], "san_sang")
        self.assertTrue(res["da_viet_lai"])
        self.assertIn("MWG", res["cau_hoi_viet_lai"])

    def test_ticker_switch_and_ui_ticker_carryover(self):
        hist_single = [{
            "cau_hoi_viet_lai": "Doanh thu thuần của MWG năm 2025 là bao nhiêu?",
            "ma_da_xet": ["MWG"],
            "ma_ket_qua": ["MWG"],
            "nam": [2025],
            "chi_tieu": ["doanh_thu_thuan"],
        }]
        sw = viet_lai_cau_hoi("Còn FRT thì sao?", [], hist_single)
        self.assertEqual(sw["trang_thai"], "san_sang")
        self.assertIn("FRT", sw["cau_hoi_viet_lai"])
        self.assertNotIn("MWG", sw["cau_hoi_viet_lai"])

        hist_ui = [{
            "cau_hoi_viet_lai": "Cho xem tiền thuần từ hoạt động kinh doanh năm 2025",
            "ma_da_xet": ["MWG", "PNJ"],
            "ma_ket_qua": ["MWG", "PNJ"],
            "nam": [2025],
            "chi_tieu": ["tien_thuan_hdkd"],
        }]
        carry = viet_lai_cau_hoi("Còn năm 2024 thì sao?", [], hist_ui)
        self.assertEqual(carry["trang_thai"], "san_sang")
        self.assertIn("MWG", carry["cau_hoi_viet_lai"])
        self.assertIn("PNJ", carry["cau_hoi_viet_lai"])
        self.assertIn("2024", carry["cau_hoi_viet_lai"])


class TestRetrieverAndAbstention(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.retriever = SchemaRetriever(use_embedding=False)

    def test_formula_expansion_accented(self):
        res = self.retriever.truy_xuat("ROE và Nợ/VCSH của MWG năm 2025 là bao nhiêu?")
        self.assertEqual(res["trang_thai"], "san_sang")
        for m in ("loi_nhuan_sau_thue", "von_chu_so_huu", "no_phai_tra"):
            self.assertIn(m, res["chi_tieu_lien_quan"])
        self.assertIn("roe", res["cong_thuc_goi_y"])
        self.assertIn("no_tren_vcsh", res["cong_thuc_goi_y"])
        self.assertLess(res["thoi_gian_ms"], 30.0)

    def test_unaccented_and_code_switching(self):
        unaccent = self.retriever.truy_xuat("doanh thu thuan va hang ton kho cua pnj 2024")
        self.assertEqual(unaccent["trang_thai"], "san_sang")
        self.assertIn("doanh_thu_thuan", unaccent["chi_tieu_lien_quan"])
        self.assertIn("hang_ton_kho", unaccent["chi_tieu_lien_quan"])

        cs = self.retriever.truy_xuat("Net income va total assets cua FRT nam 2025")
        self.assertEqual(cs["trang_thai"], "san_sang")
        self.assertIn("loi_nhuan_sau_thue", cs["chi_tieu_lien_quan"])
        self.assertIn("tong_tai_san", cs["chi_tieu_lien_quan"])

    def test_pnj_da_quy_not_flagged_as_quarterly(self):
        res = self.retriever.truy_xuat("Vàng bạc Đá quý Phú Nhuận doanh thu thuần năm 2025?")
        self.assertEqual(res["trang_thai"], "san_sang")

    def test_lai_adverb_and_cong_ty_unit_not_misclassified(self):
        res = self.retriever.truy_xuat(
            "Trong PNJ và DGW, mã nào năm 2025 vẫn có LNST dương mà tiền kinh doanh lại âm?"
        )
        self.assertEqual(res["trang_thai"], "san_sang")
        unaccent = self.retriever.truy_xuat("trong pnj va dgw ma nao nam 2025 tien kinh doanh lai am?")
        self.assertEqual(unaccent["trang_thai"], "san_sang")
        m0 = doc_cau_hoi("Cổ đông công ty MWG xem doanh thu thuần năm 2025?")
        self.assertEqual(m0["trang_thai"], "san_sang")
        self.assertIsNone(m0["yeu_cau"]["don_vi_tien"])

    def test_out_of_scope_blocked(self):
        for q in (
            "P/E của MWG năm 2025 là bao nhiêu?",
            "EPS của DGW năm 2024?",
            "Doanh thu quý 2 năm 2025 của FRT?",
            "Báo cáo tài chính riêng lẻ MWG năm 2024?",
            "Có nên mua cổ phiếu PNJ không?",
        ):
            with self.subTest(q=q):
                res = self.retriever.truy_xuat(q)
                self.assertEqual(res["trang_thai"], "ngoai_pham_vi")

    def test_ambiguity_bare_lai_and_missing_ticker(self):
        lai = self.retriever.truy_xuat("PNJ năm 2024 có lãi bao nhiêu?")
        self.assertEqual(lai["trang_thai"], "can_hoi_lai")
        self.assertEqual(lai["truong_can_lam_ro"], ["chi_tieu"])

        no_ticker = self.retriever.truy_xuat("Doanh thu thuần năm 2025 là bao nhiêu tỷ?")
        self.assertEqual(no_ticker["trang_thai"], "can_hoi_lai")
        self.assertEqual(no_ticker["truong_can_lam_ro"], ["ma"])

    def test_tau_tuning_helper_on_mock_val(self):
        rows = [
            {"messages": [{"role": "assistant", "content": json.dumps({"cau_hoi_goc": "P/E của MWG?", "trang_thai": "ngoai_pham_vi"})}]},
            {"messages": [{"role": "assistant", "content": json.dumps({"cau_hoi_goc": "Doanh thu MWG 2025?", "trang_thai": "san_sang"})}]},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "val.jsonl"
            p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")
            tuned = tinh_chinh_nguong_tau(p, candidates=(0.85, 0.90), use_embedding=False)
            self.assertEqual(tuned["so_mau_val"], 2)
            self.assertEqual(tuned["f1_tot_nhat"], 1.0)


class TestSinhPandas(unittest.TestCase):
    def test_prompt_hash_and_user_prompt_match_training(self):
        self.assertEqual(SYSTEM_PROMPT_QLORA_SHA256, SYSTEM_PROMPT_SHA256)
        self.assertEqual(
            tao_user_prompt_qlora("ROE DGW 2025?", ["dgw"], [{"a": 1}], ["loi_nhuan_sau_thue"]),
            build_user_prompt("ROE DGW 2025?", ["dgw"], [{"a": 1}], ["loi_nhuan_sau_thue"]),
        )

    def test_trich_json_variants(self):
        self.assertEqual(_trich_json('{"x": 1}'), {"x": 1})
        self.assertEqual(_trich_json('Text\n```json\n{"k": "v {1}"}\n```\nEnd'), {"k": "v {1}"})
        self.assertEqual(_trich_json('Here: {"a": {"b": [1, 2]}} done'), {"a": {"b": [1, 2]}})
        with self.assertRaises(ValueError):
            _trich_json("no json here at all")

    def test_few_shot_m3_passes_contract_and_ast_sandbox(self):
        import pandas as pd

        self.assertEqual(len(FEW_SHOT_M3), 5)
        df_v2_path = ROOT / "data" / "v2" / "so_lieu_draft.csv"
        df_v2 = None
        if df_v2_path.is_file():
            df_v2 = pd.read_csv(df_v2_path, encoding="utf-8-sig")
            df_v2 = df_v2[df_v2["trang_thai"] == "hop_le"].rename(columns={"ma_ck": "ma"}).copy()
        for ex in FEW_SHOT_M3:
            obj = json.loads(ex["assistant"])
            self.assertEqual(validate_nlp_v2_payload(obj), [])
            if obj["pandas_code"]:
                kiem_tra_ast(obj["pandas_code"])
                if df_v2 is not None:
                    rows = thuc_thi_sandbox(obj["pandas_code"], df_v2)
                    self.assertIsInstance(rows, list)
                    json.dumps(rows, ensure_ascii=False, allow_nan=False)

    def test_generators_m1_m3_m4_and_sua_code(self):
        m1 = sinh_direct_cot(
            "Doanh thu MWG 2025?",
            so_lieu_csv="ma,nam,chi_tieu,gia_tri_dong\nMWG,2025,doanh_thu_thuan,100",
            llm_fn=lambda s, u: json.dumps({
                "trang_thai": "san_sang",
                "pham_vi_su_dung": {"ma": ["MWG"], "nam": [2025], "chi_tieu": ["doanh_thu_thuan"]},
                "bang": [{"ma": "MWG", "doanh_thu_thuan_dong": 100}],
                "thong_diep": "ok",
            }),
        )
        self.assertEqual(m1["che_do"], "direct_cot")
        self.assertIsNone(m1["pandas_code"])

        m3 = sinh_pandas_llm_api(
            "ROE của DGW năm 2025?",
            ma_dang_chon=["DGW"],
            llm_fn=lambda s, u: FEW_SHOT_M3[1]["assistant"],
        )
        self.assertEqual(validate_nlp_v2_payload(m3), [])
        self.assertEqual(m3["che_do"], "llm_api")

        seen = {}
        m4 = sinh_pandas_qlora_local(
            "ROE của DGW năm 2025?",
            ma_dang_chon=["DGW"],
            llm_fn=lambda msgs: (seen.update({"msgs": msgs}) or FEW_SHOT_M3[1]["assistant"]),
        )
        self.assertEqual(seen["msgs"][0]["content"], SYSTEM_PROMPT_QLORA)
        self.assertEqual(validate_nlp_v2_payload(m4), [])
        self.assertEqual(m4["che_do"], "qlora_local")

        fixed = sua_code_pandas(
            "ROE của DGW năm 2025?",
            "def solve(df):\n    import os\n    return df",
            "SecurityError: Import",
            {"cot_hop_le": ["ma", "nam", "chi_tieu", "gia_tri_dong"]},
            backend="qlora_local",
            llm_fn=lambda s, u: FEW_SHOT_M3[1]["assistant"],
        )
        self.assertEqual(validate_nlp_v2_payload(fixed), [])
        kiem_tra_ast(fixed["pandas_code"])

    def test_ollama_health_check_offline(self):
        self.assertFalse(kiem_tra_ollama_san_sang(host="http://127.0.0.1:19999", timeout=0.2))

    def test_sua_code_pandas_qlora_does_not_hit_cloud_when_offline(self):
        import os
        from unittest import mock

        with mock.patch.dict(os.environ, {"OLLAMA_HOST": "http://127.0.0.1:19999"}, clear=False):
            os.environ.pop("GEMINI_API_KEY", None)
            os.environ.pop("OPENAI_API_KEY", None)
            with self.assertRaises(RuntimeError) as ctx:
                sua_code_pandas("ROE?", "def solve(df): return df", "Err", {}, backend="qlora_local")
            self.assertIn("Ollama", str(ctx.exception))


class TestHybridRouterAndEndToEnd(unittest.TestCase):
    def test_rule_mode_and_hybrid_fast_path_m0(self):
        r_rule = dinh_tuyen("Doanh thu thuần MWG năm 2025?", che_do="rule", use_embedding=False)
        self.assertEqual(r_rule["che_do"], "rule")
        self.assertEqual(r_rule["trang_thai"], "san_sang")
        self.assertIn("chi_tiet_thoi_gian_ms", r_rule)

        r_hyb = dinh_tuyen(
            "Doanh thu thuần MWG năm 2025?",
            che_do="hybrid",
            use_embedding=False,
            ollama_ready_fn=lambda: False,
        )
        self.assertEqual(r_hyb["che_do"], "rule")
        self.assertEqual(r_hyb["trang_thai"], "san_sang")

    def test_hybrid_routes_v2_to_m4_and_falls_back_to_m3(self):
        r_m4 = dinh_tuyen(
            "Tính tổng tài sản và vốn chủ sở hữu của MWG năm 2024?",
            che_do="hybrid",
            use_embedding=False,
            ollama_ready_fn=lambda: True,
            ollama_fn=lambda msgs: FEW_SHOT_M3[0]["assistant"],
        )
        self.assertEqual(r_m4["che_do"], "qlora_local")
        self.assertEqual(r_m4["trang_thai"], "san_sang")

        r_m3 = dinh_tuyen(
            "Tính tổng tài sản và vốn chủ sở hữu của MWG năm 2024?",
            che_do="hybrid",
            use_embedding=False,
            ollama_ready_fn=lambda: False,
            llm_fn=lambda s, u: FEW_SHOT_M3[0]["assistant"],
        )
        self.assertEqual(r_m3["che_do"], "llm_api")
        self.assertEqual(r_m3["trang_thai"], "san_sang")

    def test_qlora_local_raises_when_ollama_offline(self):
        with self.assertRaises(RuntimeError):
            dinh_tuyen(
                "Doanh thu thuần MWG năm 2025?",
                che_do="qlora_local",
                use_embedding=False,
                ollama_ready_fn=lambda: False,
            )

    def test_hybrid_abstains_early_on_oos_and_ambiguous(self):
        oos = dinh_tuyen("P/E của MWG năm 2025?", che_do="hybrid", use_embedding=False)
        self.assertEqual(oos["trang_thai"], "ngoai_pham_vi")

        amb = dinh_tuyen("PNJ năm 2024 có lãi bao nhiêu?", che_do="hybrid", use_embedding=False)
        self.assertEqual(amb["trang_thai"], "can_hoi_lai")

    def test_end_to_end_with_hoan_xu_ly_cau_hoi_v2_and_self_correction(self):
        so_lieu, nguon = nap_du_lieu(ROOT / "data" / "v1")
        bad_payload = json.dumps({
            "phien_ban_mau": "nlp-v2.0",
            "che_do": "qlora_local",
            "cau_hoi_goc": "Doanh thu thuần MWG năm 2025?",
            "cau_hoi_viet_lai": "Doanh thu thuần MWG năm 2025?",
            "trang_thai": "san_sang",
            "truong_can_lam_ro": [],
            "thong_diep": None,
            "don_vi_hien_thi": "ty_dong",
            "pham_vi_su_dung": {"ma": ["MWG"], "nam": [2025], "chi_tieu": ["doanh_thu_thuan"]},
            "pandas_code": "def solve(df):\n    import os\n    return df",
            "yeu_cau": None,
        }, ensure_ascii=False)
        good_code = (
            "def solve(df):\n"
            "    sub = df[(df['ma'] == 'MWG') & (df['nam'] == 2025) & (df['chi_tieu'] == 'doanh_thu_thuan')]\n"
            "    return sub[['ma', 'nam', 'gia_tri_dong']].rename(columns={'gia_tri_dong': 'doanh_thu_thuan_dong'})"
        )
        good_payload = json.dumps({
            "phien_ban_mau": "nlp-v2.0",
            "che_do": "qlora_local",
            "cau_hoi_goc": "Doanh thu thuần MWG năm 2025?",
            "cau_hoi_viet_lai": "Doanh thu thuần MWG năm 2025?",
            "trang_thai": "san_sang",
            "truong_can_lam_ro": [],
            "thong_diep": None,
            "don_vi_hien_thi": "ty_dong",
            "pham_vi_su_dung": {"ma": ["MWG"], "nam": [2025], "chi_tieu": ["doanh_thu_thuan"]},
            "pandas_code": good_code,
            "yeu_cau": None,
        }, ensure_ascii=False)

        res = xu_ly_cau_hoi_v2(
            "Doanh thu thuần MWG năm 2025?",
            so_lieu,
            nguon,
            "v1",
            che_do="qlora_local",
            bo_dinh_tuyen_fn=lambda **kw: dinh_tuyen(
                **kw,
                use_embedding=False,
                ollama_ready_fn=lambda: True,
                ollama_fn=lambda msgs: bad_payload,
            ),
            sua_code_fn=lambda q, code, err, schema, backend="qlora_local": sua_code_pandas(
                q, code, err, schema, backend=backend, llm_fn=lambda s, u: good_payload
            ),
        )
        kq = res["ket_qua"]
        self.assertEqual(kq["trang_thai"], "tra_loi")
        self.assertEqual(kq["che_do_nlp"], "qlora_local")
        self.assertEqual(kq["so_vong_sua"], 1)
        self.assertEqual(kq["bang"][0]["doanh_thu_thuan_dong"], 155928145619367)
        self.assertEqual(len(kq["nguon"]), 1)
        self.assertEqual(kq["nguon"][0]["trang"], 9)

    def test_two_round_self_correction_loop(self):
        so_lieu, nguon = nap_du_lieu(ROOT / "data" / "v1")
        base = {
            "phien_ban_mau": "nlp-v2.0",
            "che_do": "qlora_local",
            "cau_hoi_goc": "Doanh thu thuần MWG năm 2025?",
            "cau_hoi_viet_lai": "Doanh thu thuần MWG năm 2025?",
            "trang_thai": "san_sang",
            "truong_can_lam_ro": [],
            "thong_diep": None,
            "don_vi_hien_thi": "ty_dong",
            "pham_vi_su_dung": {"ma": ["MWG"], "nam": [2025], "chi_tieu": ["doanh_thu_thuan"]},
            "yeu_cau": None,
        }
        bad1 = json.dumps({**base, "pandas_code": "def solve(df):\n    import os\n    return df"})
        bad2 = json.dumps({**base, "pandas_code": "def solve(df):\n    return df['cot_khong_ton_tai']"})
        good = json.dumps({
            **base,
            "pandas_code": (
                "def solve(df):\n"
                "    sub = df[(df['ma'] == 'MWG') & (df['nam'] == 2025) & (df['chi_tieu'] == 'doanh_thu_thuan')]\n"
                "    return sub[['ma', 'nam', 'gia_tri_dong']].rename(columns={'gia_tri_dong': 'doanh_thu_thuan_dong'})"
            ),
        })
        fixes = [bad2, good]
        kq = xu_ly_cau_hoi_v2(
            "Doanh thu thuần MWG năm 2025?",
            so_lieu,
            nguon,
            "v1",
            che_do="qlora_local",
            max_vong_sua=2,
            bo_dinh_tuyen_fn=lambda **kw: dinh_tuyen(
                **kw, use_embedding=False, ollama_ready_fn=lambda: True, ollama_fn=lambda msgs: bad1
            ),
            sua_code_fn=lambda q, c, e, s, backend="qlora_local": sua_code_pandas(
                q, c, e, s, backend=backend, llm_fn=lambda sp, up: fixes.pop(0)
            ),
        )["ket_qua"]
        self.assertEqual(kq["trang_thai"], "tra_loi")
        self.assertEqual(kq["so_vong_sua"], 2)


if __name__ == "__main__":
    unittest.main()
