"""Kiểm thử toàn diện pipeline Neuro-Symbolic NLP v2 (`src/hieu_cau/`)."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

import pandas as pd

from src.hieu_cau import (
    FEW_SHOT_M3,
    SYSTEM_PROMPT_EXTERNAL_TABLE,
    SYSTEM_PROMPT_FIX_EXTERNAL_TABLE,
    SYSTEM_PROMPT_QLORA,
    SYSTEM_PROMPT_QLORA_SHA256,
    SchemaRetriever,
    _trich_json,
    dinh_tuyen,
    doc_cau_hoi,
    kiem_tra_ollama_san_sang,
    sinh_direct_cot,
    sinh_pandas_bang_ngoai,
    sinh_pandas_llm_api,
    sinh_pandas_qlora_local,
    sua_code_pandas,
    tao_user_prompt_qlora,
    tinh_chinh_nguong_tau,
    tom_tat_bang_ngoai,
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

        # Lượt 4b: đại từ + đổi năm ("Còn năm 2024 của mã đó thì sao?") vẫn giữ chỉ tiêu/phép lượt trước
        t4_pron_year = viet_lai_cau_hoi("Còn năm 2024 của mã đó thì sao?", [], hist_rank)
        self.assertEqual(t4_pron_year["trang_thai"], "san_sang")
        self.assertIn("MWG", t4_pron_year["cau_hoi_viet_lai"])
        self.assertIn("2024", t4_pron_year["cau_hoi_viet_lai"])
        self.assertIn("doanh thu", t4_pron_year["cau_hoi_viet_lai"].lower())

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

        no_metric = self.retriever.truy_xuat("Xếp hạng các doanh nghiệp năm 2025.", ma_dang_chon=["MWG", "PNJ"])
        self.assertEqual(no_metric["trang_thai"], "can_hoi_lai")
        self.assertEqual(no_metric["truong_can_lam_ro"], ["chi_tieu"])

        all_caps = self.retriever.truy_xuat("CHO XEM DOANH THU MWG NAM 2025", ma_dang_chon=["MWG"])
        self.assertEqual(all_caps["trang_thai"], "san_sang")
        self.assertIn("doanh_thu_thuan", all_caps["chi_tieu_lien_quan"])

        unknown_vnm = self.retriever.truy_xuat("VNM năm 2025 doanh thu thuần bao nhiêu?")
        self.assertEqual(unknown_vnm["trang_thai"], "ngoai_pham_vi")

        synonym = self.retriever.truy_xuat("Doanh số bán hàng của FRT năm 2025?")
        self.assertEqual(synonym["trang_thai"], "san_sang")
        self.assertIn("doanh_thu_thuan", synonym["chi_tieu_lien_quan"])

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

    def test_19_indicators_retriever_oos_ambiguity_and_provenance(self):
        from src.tinh_so.ket_noi import truy_vet_nguon

        # Các tỷ số mới nạp đủ chỉ tiêu gốc & vòng quay tồn kho dùng gia_von_hang_ban
        checks = [
            ("Thanh toán hiện hành của MWG năm 2025?", ("tai_san_ngan_han", "no_ngan_han"), "thanh_toan_hien_hanh"),
            ("Tính quick ratio và cash ratio của FRT 2025?", ("tai_san_ngan_han", "hang_ton_kho", "tien_va_tuong_duong_tien", "no_ngan_han"), "thanh_toan_nhanh"),
            ("Vòng quay hàng tồn kho và DIO của PNJ năm 2025?", ("gia_von_hang_ban", "hang_ton_kho"), "vong_quay_ton_kho"),
            ("Nợ vay ròng và Nợ vay/VCSH của DGW năm 2025?", ("vay_ngan_han", "vay_dai_han", "tien_va_tuong_duong_tien", "dau_tu_tc_ngan_han", "von_chu_so_huu"), "no_vay_rong"),
            ("Khả năng trả lãi vay ICR của MWG năm 2025?", ("loi_nhuan_truoc_thue", "chi_phi_lai_vay"), "kha_nang_tra_lai"),
            ("Tính EBITDA và Nợ vay/EBITDA của MWG năm 2025?", ("loi_nhuan_truoc_thue", "chi_phi_lai_vay", "khau_hao_tscd", "vay_ngan_han", "vay_dai_han"), "no_vay_tren_ebitda"),
            ("Dòng tiền tự do FCF của PNJ năm 2025?", ("tien_thuan_hdkd", "mua_sam_tscd"), "dong_tien_tu_do"),
        ]
        for q, expected_metrics, expected_formula in checks:
            with self.subTest(q=q):
                res = self.retriever.truy_xuat(q)
                self.assertEqual(res["trang_thai"], "san_sang", res)
                self.assertIn(expected_formula, res["cong_thuc_goi_y"])
                for m in expected_metrics:
                    self.assertIn(m, res["chi_tieu_lien_quan"], f"Thiếu {m} cho '{q}'")

        # EBIT và EBITDA không còn bị chặn OOS; EV/EBITDA vẫn bị chặn
        self.assertEqual(self.retriever.truy_xuat("EBIT của MWG năm 2025?")["trang_thai"], "san_sang")
        self.assertEqual(self.retriever.truy_xuat("EBITDA của FRT năm 2025?")["trang_thai"], "san_sang")
        self.assertEqual(self.retriever.truy_xuat("EV/EBITDA của MWG năm 2025?")["trang_thai"], "ngoai_pham_vi")

        # 'chi phí lãi vay', 'khả năng trả lãi', 'lợi nhuận trước thuế' không bị bắt nhầm mơ hồ 'lãi'
        for q_ok in (
            "Chi phí lãi vay của MWG năm 2025 là bao nhiêu?",
            "Lợi nhuận trước thuế của PNJ năm 2025?",
            "Khả năng trả lãi của DGW năm 2025?",
        ):
            self.assertEqual(self.retriever.truy_xuat(q_ok)["trang_thai"], "san_sang", q_ok)

        # Kiểm chứng Provenance Auto-Tracker ánh xạ đúng các cột dẫn xuất mới
        df_so = pd.DataFrame([
            {"ma": "MWG", "nam": 2025, "pham_vi": "hop_nhat", "chi_tieu": ct, "gia_tri_dong": 100, "ma_nguon": f"MWG_2025_{ct}"}
            for ct in (
                "tai_san_ngan_han", "no_ngan_han", "vay_ngan_han", "vay_dai_han",
                "tien_va_tuong_duong_tien", "dau_tu_tc_ngan_han", "loi_nhuan_truoc_thue",
                "chi_phi_lai_vay", "khau_hao_tscd", "tien_thuan_hdkd", "mua_sam_tscd",
            )
        ])
        df_ng = pd.DataFrame([
            {"ma_nguon": f"MWG_2025_{ct}", "tai_lieu": "BCTC", "duong_dan": "https://example.com", "trang": 7, "dong": ct, "cot": "2025", "don_vi_goc": "dong"}
            for ct in df_so["chi_tieu"].tolist()
        ])
        prov = truy_vet_nguon(
            df_so,
            df_ng,
            pham_vi_su_dung={"ma": ["MWG"], "nam": [2025], "chi_tieu": []},
            bang=[{
                "ma": "MWG",
                "nam": 2025,
                "thanh_toan_hien_hanh_lan": 1.5,
                "no_vay_rong_dong": 50,
                "ebitda_dong": 120,
                "dong_tien_tu_do_dong": 40,
            }],
            pandas_code=None,
        )
        traced_metrics = {r["chi_tieu"] for r in prov["so_lieu_da_dung"]}
        for expected_ct in (
            "tai_san_ngan_han", "no_ngan_han", "vay_ngan_han", "vay_dai_han",
            "tien_va_tuong_duong_tien", "dau_tu_tc_ngan_han", "loi_nhuan_truoc_thue",
            "chi_phi_lai_vay", "khau_hao_tscd", "tien_thuan_hdkd", "mua_sam_tscd",
        ):
            self.assertIn(expected_ct, traced_metrics)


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

    def test_ollama_host_normalization_timeout_and_model_matching(self):
        import inspect
        from unittest import mock

        from src.hieu_cau.sinh_pandas import _chuan_hoa_ollama_host

        self.assertEqual(_chuan_hoa_ollama_host("127.0.0.1:11434"), "http://127.0.0.1:11434")
        self.assertEqual(_chuan_hoa_ollama_host("0.0.0.0:11434"), "http://127.0.0.1:11434")
        self.assertEqual(_chuan_hoa_ollama_host("http://localhost:11434/"), "http://localhost:11434")

        default_timeout = inspect.signature(kiem_tra_ollama_san_sang).parameters["timeout"].default
        self.assertGreaterEqual(default_timeout, 2.0)

        fake_resp = mock.MagicMock()
        fake_resp.status_code = 200
        fake_resp.json.return_value = {
            "models": [{"name": "vnfin-3b:latest", "model": "vnfin-3b:latest"}]
        }
        with mock.patch("requests.Session.get", return_value=fake_resp) as mock_get:
            self.assertTrue(kiem_tra_ollama_san_sang(host="127.0.0.1:11434", model="vnfin-3b"))
            self.assertFalse(kiem_tra_ollama_san_sang(host="127.0.0.1:11434", model="missing-model"))
            self.assertEqual(mock_get.call_count, 2)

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


class TestExternalTablePandas(unittest.TestCase):
    def test_tom_tat_bang_ngoai_dataframe_dict_str(self):
        long_note = "A" * 160
        df = pd.DataFrame({
            "department": ["Eng", "Sales", "Eng", "HR", "Ops", "Eng", "Sales"],
            "salary": [100.0, float("nan"), 140.0, float("inf"), 80.0, 120.0, 90.0],
            "note": [long_note, "ok", "ok", "ok", "ok", "ok", "ok"],
        })
        txt = tom_tat_bang_ngoai(df, so_dong_mau=5)
        parsed = json.loads(txt)
        self.assertEqual(parsed["shape"], [7, 3])
        self.assertEqual(parsed["columns"], ["department", "salary", "note"])
        self.assertEqual(len(parsed["sample_rows"]), 5)
        self.assertIsNone(parsed["sample_rows"][1]["salary"])
        self.assertIsNone(parsed["sample_rows"][3]["salary"])
        self.assertTrue(parsed["sample_rows"][0]["note"].endswith("..."))
        self.assertLessEqual(len(parsed["sample_rows"][0]["note"]), 120)

        dict_txt = tom_tat_bang_ngoai({"columns": ["year", "eps"], "rows": [[2020, 1.5]]})
        self.assertEqual(json.loads(dict_txt)["columns"], ["year", "eps"])
        self.assertEqual(tom_tat_bang_ngoai("  columns: a, b  "), "columns: a, b")

    def test_external_databench_bypasses_vn_oos_and_executes_in_sandbox(self):
        df_ext = pd.DataFrame({
            "department": ["Engineering", "Sales", "Engineering", "HR"],
            "salary": [100, 80, 140, 70],
            "eps_q1_2020": [1.2, 0.5, 1.8, 0.0],
        })
        captured: list[tuple[str, str]] = []

        def fake_llm(sys_p: str, usr_p: str) -> str:
            captured.append((sys_p, usr_p))
            if "EPS" in usr_p:
                code = "def solve(df):\n    return round(float(df['eps_q1_2020'].max()), 2)"
            else:
                code = (
                    "def solve(df):\n"
                    "    sub = df[df['department'] == 'Engineering']\n"
                    "    return float(sub['salary'].mean())"
                )
            return json.dumps({
                "trang_thai": "san_sang",
                "cau_hoi_viet_lai": "external",
                "pandas_code": code,
            })

        # Câu 1 chứa từ khóa OOS của VN-BCTC ("EPS", "Q1")
        r1 = sinh_pandas_bang_ngoai(
            "What was the maximum EPS in Q1 2020?",
            df_ext,
            che_do="llm_api",
            llm_fn=fake_llm,
        )
        self.assertEqual(r1["trang_thai"], "san_sang")
        self.assertEqual(r1["che_do"], "llm_api")
        self.assertIn("eps_q1_2020", captured[0][1])
        self.assertNotIn("gia_tri_dong", captured[0][0])
        self.assertEqual(captured[0][0], SYSTEM_PROMPT_EXTERNAL_TABLE)
        self.assertEqual(thuc_thi_sandbox(r1["pandas_code"], df_ext), [{"gia_tri": 1.8}])

        # Câu 2 tiếng Anh không có mã VN
        r2 = sinh_pandas_bang_ngoai(
            "What is the average salary in Engineering?",
            df_ext,
            che_do="llm_api",
            llm_fn=fake_llm,
        )
        self.assertEqual(r2["trang_thai"], "san_sang")
        self.assertEqual(thuc_thi_sandbox(r2["pandas_code"], df_ext), [{"gia_tri": 120.0}])

    def test_external_convfinqa_multiturn_history_and_qlora_local(self):
        df_fin = pd.DataFrame({
            "item": ["Revenue", "Net Income"],
            "2020": ["$1,000", "$100"],
            "2021": ["$1,250", "$150"],
        })
        history = [{"question": "What was the revenue in 2020?", "answer": 1000}]
        captured_msgs: list[list[dict[str, str]]] = []

        def fake_ollama(messages: list[dict[str, str]]) -> str:
            captured_msgs.append(messages)
            return json.dumps({
                "trang_thai": "san_sang",
                "cau_hoi_viet_lai": "What was the change in revenue from 2020 to 2021?",
                "pandas_code": (
                    "def solve(df):\n"
                    "    row = df[df['item'] == 'Revenue'].iloc[0]\n"
                    "    v0 = float(str(row['2020']).replace('$', '').replace(',', ''))\n"
                    "    v1 = float(str(row['2021']).replace('$', '').replace(',', ''))\n"
                    "    return v1 - v0"
                ),
            })

        res = sinh_pandas_bang_ngoai(
            "And what was the change in 2021?",
            df_fin,
            lich_su=history,
            ngu_canh="All dollar amounts are in millions.",
            che_do="qlora_local",
            ollama_fn=fake_ollama,
        )
        self.assertEqual(res["trang_thai"], "san_sang")
        self.assertEqual(res["che_do"], "qlora_local")
        self.assertEqual(captured_msgs[0][0]["content"], SYSTEM_PROMPT_EXTERNAL_TABLE)
        self.assertIn("What was the revenue in 2020?", captured_msgs[0][1]["content"])
        self.assertIn("All dollar amounts are in millions.", captured_msgs[0][1]["content"])
        self.assertEqual(thuc_thi_sandbox(res["pandas_code"], df_fin), [{"gia_tri": 250.0}])

    def test_external_hybrid_fallback_and_qlora_isolation(self):
        df_ext = pd.DataFrame({"a": [1, 2, 3]})

        with self.assertRaises(RuntimeError):
            sinh_pandas_bang_ngoai(
                "What is the sum of a?",
                df_ext,
                che_do="qlora_local",
                ollama_ready_fn=lambda: False,
            )

        res_hybrid = sinh_pandas_bang_ngoai(
            "What is the sum of a?",
            df_ext,
            che_do="hybrid",
            ollama_ready_fn=lambda: False,
            llm_fn=lambda s, u: json.dumps({
                "trang_thai": "san_sang",
                "pandas_code": "def solve(df):\n    return int(df['a'].sum())",
            }),
        )
        self.assertEqual(res_hybrid["trang_thai"], "san_sang")
        self.assertEqual(thuc_thi_sandbox(res_hybrid["pandas_code"], df_ext), [{"gia_tri": 6}])

        with self.assertRaises(ValueError):
            sinh_pandas_bang_ngoai("What is the sum of a?", df_ext, che_do="rule")

    def test_external_markdown_code_fallback(self):
        df_ext = pd.DataFrame({"score": [10, 20, 30]})
        res = sinh_pandas_bang_ngoai(
            "What is the mean score?",
            df_ext,
            che_do="llm_api",
            llm_fn=lambda s, u: "Here is the code:\n```python\ndef solve(df):\n    return float(df['score'].mean())\n```",
        )
        self.assertEqual(res["trang_thai"], "san_sang")
        self.assertEqual(thuc_thi_sandbox(res["pandas_code"], df_ext), [{"gia_tri": 20.0}])

    def test_sua_code_pandas_external_table(self):
        df_ext = pd.DataFrame({"revenue": [50, 75]})
        captured: list[tuple[str, str]] = []

        def fake_fix(sys_p: str, usr_p: str) -> str:
            captured.append((sys_p, usr_p))
            return json.dumps({
                "trang_thai": "san_sang",
                "pandas_code": "def solve(df):\n    return int(df['revenue'].sum())",
            })

        fixed = sua_code_pandas(
            "Total revenue?",
            "def solve(df):\n    return int(df['rev'].sum())",
            "KeyError: 'rev'",
            {"columns": ["revenue"], "dtypes": {"revenue": "int64"}},
            backend="llm_api",
            la_bang_ngoai=True,
            llm_fn=fake_fix,
        )
        self.assertEqual(captured[0][0], SYSTEM_PROMPT_FIX_EXTERNAL_TABLE)
        self.assertIn("revenue", captured[0][1])
        self.assertEqual(thuc_thi_sandbox(fixed["pandas_code"], df_ext), [{"gia_tri": 125}])


class TestUpgradesAAndBAndQwen35Fixes(unittest.TestCase):
    def test_trich_json_strips_qwen35_think_tags(self):
        raw = '<think>\nLet me analyze the schema carefully...\n{"ignore": 1}\n</think>\n{"trang_thai": "san_sang", "ok": true}'
        self.assertEqual(_trich_json(raw), {"trang_thai": "san_sang", "ok": True})
        raw_orphan = "</think>\n```json\n{\"a\": 2}\n```"
        self.assertEqual(_trich_json(raw_orphan), {"a": 2})

    def test_goi_ollama_chat_passes_think_false_and_optional_format(self):
        from unittest import mock
        from src.hieu_cau.sinh_pandas import goi_ollama_chat

        seen_payloads = []
        fake_resp = mock.MagicMock()
        fake_resp.status_code = 200
        fake_resp.json.return_value = {"message": {"content": "Câu viết lại"}}

        def fake_post(url, json=None, timeout=None):
            seen_payloads.append(json)
            return fake_resp

        with mock.patch("requests.Session.post", side_effect=fake_post):
            txt = goi_ollama_chat(
                [{"role": "user", "content": "hi"}],
                host="http://127.0.0.1:11434",
                response_format=None,
                think=False,
            )
            self.assertEqual(txt, "Câu viết lại")
            self.assertIs(seen_payloads[0]["think"], False)
            self.assertNotIn("format", seen_payloads[0])

            goi_ollama_chat(
                [{"role": "user", "content": "hi"}],
                host="http://127.0.0.1:11434",
            )
            self.assertIs(seen_payloads[1]["think"], False)
            self.assertEqual(seen_payloads[1]["format"], "json")

    def test_frt_vs_fpt_longest_phrase_masking(self):
        from src.hieu_cau.doc_cau_hoi import tim_ma_cong_ty_dai_nhat

        all_12 = ("BMP", "DGW", "FPT", "FRT", "GMD", "MSN", "MWG", "PET", "PNJ", "REE", "VHM", "VNM")
        self.assertEqual(tim_ma_cong_ty_dai_nhat("von chu so huu cua fpt retail nam 2025", all_12), ["FRT"])
        self.assertEqual(tim_ma_cong_ty_dai_nhat("so sanh fpt retail va tap doan fpt nam 2025", all_12), ["FRT", "FPT"])
        self.assertEqual(tim_ma_cong_ty_dai_nhat("doanh thu vinamilk va co dien lanh 2025", all_12), ["VNM", "REE"])

    def test_upgrade_b_metric_ellipsis_and_4turn_dst_lookback(self):
        from src.hieu_cau import xay_dung_dialogue_state

        hist = [
            {
                "cau_hoi_viet_lai": "Doanh thu thuần của MWG năm 2025 là bao nhiêu?",
                "ma_da_xet": ["MWG"],
                "ma_ket_qua": ["MWG"],
                "nam": [2025],
                "chi_tieu": ["doanh_thu_thuan"],
                "don_vi_hien_thi": "ty_dong",
            },
            {
                "cau_hoi_viet_lai": "Doanh thu thuần của PNJ năm 2025 là bao nhiêu?",
                "ma_da_xet": ["PNJ"],
                "ma_ket_qua": ["PNJ"],
                "nam": [2025],
                "chi_tieu": ["doanh_thu_thuan"],
                "don_vi_hien_thi": "ty_dong",
            },
        ]
        dst = xay_dung_dialogue_state(hist)
        self.assertEqual(dst["recent_tickers_history"], ["MWG", "PNJ"])
        self.assertEqual(dst["active_tickers"], ["PNJ"])

        # Tỉnh lược chỉ nêu chỉ tiêu mới
        ell = viet_lai_cau_hoi("Còn biên lãi gộp thì sao?", [], hist)
        self.assertEqual(ell["trang_thai"], "san_sang")
        self.assertTrue(ell["da_viet_lai"])
        self.assertIn("PNJ", ell["cau_hoi_viet_lai"])
        self.assertIn("2025", ell["cau_hoi_viet_lai"])
        self.assertIn("biên lãi gộp", ell["cau_hoi_viet_lai"].lower())

        # Empty history metric ellipsis must abstain (no hallucination)
        ell_empty = viet_lai_cau_hoi("Còn biên lãi gộp thì sao?", [], [])
        self.assertEqual(ell_empty["trang_thai"], "can_hoi_lai")

        # So sánh 2 mã vừa hỏi across turns
        cmp_res = viet_lai_cau_hoi("So sánh hai mã vừa hỏi", [], hist)
        self.assertEqual(cmp_res["trang_thai"], "san_sang")
        self.assertIn("MWG", cmp_res["cau_hoi_viet_lai"])
        self.assertIn("PNJ", cmp_res["cau_hoi_viet_lai"])
        self.assertIn("2025", cmp_res["cau_hoi_viet_lai"])

        # Quay lại lượt 1
        back = viet_lai_cau_hoi("Quay lại lượt 1", [], hist)
        self.assertEqual(back["trang_thai"], "san_sang")
        self.assertEqual(back["cau_hoi_viet_lai"], hist[0]["cau_hoi_viet_lai"])

    def test_upgrade_a_q1_q2_q3_q4_and_chart_intent(self):
        from src.hieu_cau import phan_tich_cau_phuc_tap, tach_yeu_cau_bieu_do

        # Explicit chart request stripping
        q_clean, has_chart = tach_yeu_cau_bieu_do("Vẽ biểu đồ so sánh doanh thu thuần của MWG và PNJ năm 2025")
        self.assertTrue(has_chart)
        self.assertIn("MWG", q_clean)
        self.assertIn("PNJ", q_clean)

        # Q1: Single-turn compound same-metric/same-year (FPT Retail -> FRT, pnj -> PNJ)
        so_v2, ng_v2 = nap_du_lieu(ROOT / "data" / "v2")
        q1 = "Vốn chủ sở hữu của FPT Retail năm 2025 đạt bao nhiêu tỷ, còn pnj thì sao?"
        p1 = phan_tich_cau_phuc_tap(q1)
        self.assertEqual(p1["loai"], "gop_cung_y")
        self.assertIn("FRT", p1["cau_chuan_hoa"])
        self.assertIn("PNJ", p1["cau_chuan_hoa"])

        def router_q1(**kw):
            def fake_ollama_q1(msgs):
                self.assertIn("FRT", msgs[-1]["content"])
                self.assertIn("PNJ", msgs[-1]["content"])
                return json.dumps({
                    "phien_ban_mau": "nlp-v2.0",
                    "che_do": "qlora_local",
                    "cau_hoi_goc": kw["cau_hoi"],
                    "cau_hoi_viet_lai": p1["cau_chuan_hoa"],
                    "trang_thai": "san_sang",
                    "truong_can_lam_ro": [],
                    "thong_diep": None,
                    "don_vi_hien_thi": "ty_dong",
                    "pham_vi_su_dung": {"ma": ["FRT", "PNJ"], "nam": [2025], "chi_tieu": ["von_chu_so_huu"]},
                    "pandas_code": (
                        "def solve(df):\n"
                        "    sub = df[(df['ma'].isin(['FRT','PNJ'])) & (df['nam']==2025) & (df['chi_tieu']=='von_chu_so_huu')]\n"
                        "    return sub[['ma','nam','gia_tri_dong']].rename(columns={'gia_tri_dong':'von_chu_so_huu_dong'})"
                    ),
                    "yeu_cau": None,
                }, ensure_ascii=False)
            return dinh_tuyen(**kw, use_embedding=False, ollama_ready_fn=lambda: True, ollama_fn=fake_ollama_q1)

        r1 = xu_ly_cau_hoi_v2(q1, so_v2, ng_v2, "v2", che_do="hybrid", bo_dinh_tuyen_fn=router_q1)
        kq1 = r1["ket_qua"]
        self.assertEqual(kq1["trang_thai"], "tra_loi")
        mas1 = {row["ma"] for row in kq1["bang"]}
        self.assertEqual(mas1, {"FRT", "PNJ"})

        # Q4: Cross-year pair (MWG 2025 vs DGW 2024) — NO Cartesian source leakage!
        q4 = "Hàng tồn kho của MWG năm 2025 là bao nhiêu, còn DGW năm 2024 thì sao?"
        p4 = phan_tich_cau_phuc_tap(q4)
        self.assertEqual(p4["loai"], "cap_cheo_nam")
        self.assertEqual(len(p4["cac_nhiem_vu"]), 2)

        def router_q4(**kw):
            cau = kw["cau_hoi"]
            def fake_ollama_q4(msgs):
                if "MWG" in cau and "2025" in cau:
                    ma_t, y_t = "MWG", 2025
                else:
                    ma_t, y_t = "DGW", 2024
                return json.dumps({
                    "phien_ban_mau": "nlp-v2.0",
                    "che_do": "qlora_local",
                    "cau_hoi_goc": cau,
                    "cau_hoi_viet_lai": cau,
                    "trang_thai": "san_sang",
                    "truong_can_lam_ro": [],
                    "thong_diep": None,
                    "don_vi_hien_thi": "ty_dong",
                    "pham_vi_su_dung": {"ma": [ma_t], "nam": [y_t], "chi_tieu": ["hang_ton_kho"]},
                    "pandas_code": (
                        f"def solve(df):\n"
                        f"    sub = df[(df['ma']=='{ma_t}') & (df['nam']=={y_t}) & (df['chi_tieu']=='hang_ton_kho')]\n"
                        f"    return sub[['ma','nam','gia_tri_dong']].rename(columns={{'gia_tri_dong':'hang_ton_kho_dong'}})"
                    ),
                    "yeu_cau": None,
                }, ensure_ascii=False)
            return dinh_tuyen(**kw, use_embedding=False, ollama_ready_fn=lambda: True, ollama_fn=fake_ollama_q4)

        r4 = xu_ly_cau_hoi_v2(q4, so_v2, ng_v2, "v2", che_do="hybrid", bo_dinh_tuyen_fn=router_q4)
        kq4 = r4["ket_qua"]
        self.assertEqual(kq4["trang_thai"], "tra_loi")
        pairs4 = {(row["ma"], row["nam"]) for row in kq4["bang"]}
        self.assertEqual(pairs4, {("MWG", 2025), ("DGW", 2024)})
        src_pairs4 = {(s["ma"], s["nam"]) for s in kq4["so_lieu_da_dung"]}
        self.assertEqual(src_pairs4, {("MWG", 2025), ("DGW", 2024)})

        # Q2: Multi-intent independent clauses (cả 2 ý đều chạy offline qua M0/hybrid)
        q2 = "So sánh doanh thu thuần của MWG và PNJ năm 2025; và kiểm tra mã nào có LNST dương nhưng tiền kinh doanh âm năm 2025"
        p2 = phan_tich_cau_phuc_tap(q2)
        self.assertEqual(p2["loai"], "da_y")
        self.assertEqual(len(p2["cac_nhiem_vu"]), 2)
        r2 = xu_ly_cau_hoi_v2(
            q2, so_v2, ng_v2, "v2",
            che_do="hybrid",
            bo_dinh_tuyen_fn=lambda **kw: dinh_tuyen(**kw, use_embedding=False, ollama_ready_fn=lambda: False),
        )
        kq2 = r2["ket_qua"]
        self.assertEqual(kq2["trang_thai"], "tra_loi")
        self.assertEqual(len(kq2.get("cac_bang_phu") or []), 2)

        # Q3: 2-step dependent chain (Step 1 winner injected into Step 2)
        q3 = "Trong MWG, FRT và PNJ năm 2025, mã nào có doanh thu thuần cao nhất, rồi cho biết hàng tồn kho của mã đó?"
        p3 = phan_tich_cau_phuc_tap(q3)
        self.assertEqual(p3["loai"], "chuoi_phu_thuoc")
        self.assertEqual(p3["cac_nhiem_vu"][1]["phu_thuoc"], 1)

        def mock_router_q3(**kw):
            cau = kw["cau_hoi"]
            if "cao nhất" in cau.lower():
                return {
                    "phien_ban_mau": "nlp-v2.0",
                    "che_do": "qlora_local",
                    "cau_hoi_goc": cau,
                    "cau_hoi_viet_lai": cau,
                    "trang_thai": "san_sang",
                    "truong_can_lam_ro": [],
                    "thong_diep": None,
                    "don_vi_hien_thi": "ty_dong",
                    "pham_vi_su_dung": {"ma": ["MWG", "FRT", "PNJ"], "nam": [2025], "chi_tieu": ["doanh_thu_thuan"]},
                    "pandas_code": (
                        "def solve(df):\n"
                        "    sub = df[(df['ma'].isin(['MWG','FRT','PNJ'])) & (df['nam']==2025) & (df['chi_tieu']=='doanh_thu_thuan')]\n"
                        "    return sub.sort_values('gia_tri_dong', ascending=False).head(1)[['ma','nam','gia_tri_dong']].rename(columns={'gia_tri_dong':'doanh_thu_thuan_dong'})"
                    ),
                    "yeu_cau": None,
                }
            rw = viet_lai_cau_hoi(cau, kw.get("ma_dang_chon"), kw.get("lich_su"))
            self.assertIn("MWG", rw["cau_hoi_viet_lai"])
            return {
                "phien_ban_mau": "nlp-v2.0",
                "che_do": "qlora_local",
                "cau_hoi_goc": cau,
                "cau_hoi_viet_lai": rw["cau_hoi_viet_lai"],
                "trang_thai": "san_sang",
                "truong_can_lam_ro": [],
                "thong_diep": None,
                "don_vi_hien_thi": "ty_dong",
                "pham_vi_su_dung": {"ma": ["MWG"], "nam": [2025], "chi_tieu": ["hang_ton_kho"]},
                "pandas_code": (
                    "def solve(df):\n"
                    "    sub = df[(df['ma']=='MWG') & (df['nam']==2025) & (df['chi_tieu']=='hang_ton_kho')]\n"
                    "    return sub[['ma','nam','gia_tri_dong']].rename(columns={'gia_tri_dong':'hang_ton_kho_dong'})"
                ),
                "yeu_cau": None,
            }

        def top_router(**kw):
            if kw.get("_cho_phep_phan_tach", True):
                return {
                    "phien_ban_mau": "nlp-v2.0",
                    "che_do": "hybrid",
                    "cau_hoi_goc": kw["cau_hoi"],
                    "cau_hoi_viet_lai": p3["cau_chuan_hoa"],
                    "trang_thai": "san_sang",
                    "truong_can_lam_ro": [],
                    "thong_diep": None,
                    "don_vi_hien_thi": "ty_dong",
                    "pham_vi_su_dung": {"ma": [], "nam": [], "chi_tieu": []},
                    "pandas_code": None,
                    "yeu_cau": None,
                    "ke_hoach_phan_tach": p3,
                }
            return mock_router_q3(**kw)

        r3 = xu_ly_cau_hoi_v2(q3, so_v2, ng_v2, "v2", che_do="hybrid", bo_dinh_tuyen_fn=top_router)
        kq3 = r3["ket_qua"]
        self.assertEqual(kq3["trang_thai"], "tra_loi")
        self.assertEqual(len(kq3.get("cac_bang_phu") or []), 2)
        self.assertEqual(kq3["bang"][0]["ma"], "MWG")
        self.assertIn("hang_ton_kho_dong", kq3["bang"][0])


if __name__ == "__main__":
    unittest.main()
