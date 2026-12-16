"""Unit test offline cho phân hệ Document-AI (`src/doc_ai/extract_bctc.py`)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import pandas as pd

from src.doc_ai.extract_bctc import (
    BCTC_REPORTS,
    _SemanticAliasMatcher,
    _call_openai_compatible_vlm,
    _resolve_vlm_config,
    cham_ablation_vlm,
    chuan_hoa_chi_tieu,
    chuan_hoa_gia_tri_va_dau,
    extract_single_report,
    kiem_tra_rang_buoc_ke_toan,
    render_pdf_pages,
    resolve_pdf_path,
    xuat_ban_nhap_v2,
)


class TestDocAI(unittest.TestCase):
    def test_resolve_all_12_pdfs(self) -> None:
        self.assertEqual(len(BCTC_REPORTS), 12)
        for spec in BCTC_REPORTS:
            path = resolve_pdf_path(spec)
            self.assertTrue(path.is_file(), f"Thiếu PDF cho {spec.ma_ck} {spec.nam}")

    def test_render_one_real_pdf_page(self) -> None:
        spec = BCTC_REPORTS[0]
        pdf_path = resolve_pdf_path(spec)
        with tempfile.TemporaryDirectory() as tmp:
            rendered = render_pdf_pages(pdf_path, [spec.cdkt_pages[0]], Path(tmp), "MWG_2023", dpi=100)
            self.assertEqual(len(rendered), 1)
            page_num, img_path = rendered[0]
            self.assertEqual(page_num, spec.cdkt_pages[0])
            self.assertTrue(img_path.is_file())
            self.assertGreater(img_path.stat().st_size, 1000)

    def test_sign_and_unit_normalization(self) -> None:
        val, is_paren = chuan_hoa_gia_tri_va_dau("(42.388.528.779)", 42388528779, "dong")
        self.assertEqual(val, -42388528779)
        self.assertTrue(is_paren)

        val2, is_paren2 = chuan_hoa_gia_tri_va_dau("70.427.849.123.456", None, "VND")
        self.assertEqual(val2, 70427849123456)
        self.assertFalse(is_paren2)

        val3, _ = chuan_hoa_gia_tri_va_dau("120,5", 120.5, "ty_dong")
        self.assertEqual(val3, 120_500_000_000)

    def test_tt200_mapping_and_reject_ma_61(self) -> None:
        matcher = _SemanticAliasMatcher(use_embeddings=False)
        self.assertEqual(chuan_hoa_chi_tieu("270", "TỔNG CỘNG TÀI SẢN", "Bảng cân đối kế toán hợp nhất", matcher), "tong_tai_san")
        self.assertEqual(chuan_hoa_chi_tieu("300", "NỢ PHẢI TRẢ", "Bảng cân đối kế toán hợp nhất", matcher), "no_phai_tra")
        self.assertEqual(chuan_hoa_chi_tieu("400", "VỐN CHỦ SỞ HỮU", "Bảng cân đối kế toán hợp nhất", matcher), "von_chu_so_huu")
        self.assertEqual(chuan_hoa_chi_tieu("140", "Hàng tồn kho", "Bảng cân đối kế toán hợp nhất", matcher), "hang_ton_kho")
        self.assertEqual(chuan_hoa_chi_tieu("60", "Lợi nhuận sau thuế TNDN", "Báo cáo kết quả hoạt động kinh doanh", matcher), "loi_nhuan_sau_thue")
        self.assertIsNone(chuan_hoa_chi_tieu("61", "Lợi nhuận sau thuế của cổ đông công ty mẹ", "Báo cáo kết quả hoạt động kinh doanh", matcher))
        self.assertIsNone(chuan_hoa_chi_tieu("141", "Hàng tồn kho", "Bảng cân đối kế toán hợp nhất", matcher))

    def test_accounting_constraint_and_reprompt_flow(self) -> None:
        matcher = _SemanticAliasMatcher(use_embeddings=False)
        calls = {"count": 0}

        def fake_vlm(rendered_pages, user_prompt, model_name="mock"):
            calls["count"] += 1
            if calls["count"] == 1:
                # Vòng 0 cố ý đọc sai Nợ phải trả làm lệch TTS != Nợ + VCSH
                return [
                    {"ma_so": "270", "ten_dong_goc": "Tổng cộng tài sản", "gia_tri_text": "100.000", "gia_tri_so": 100000, "don_vi": "dong", "trang_pdf": 6, "ten_bang": "Bảng cân đối kế toán hợp nhất"},
                    {"ma_so": "300", "ten_dong_goc": "Nợ phải trả", "gia_tri_text": "55.000", "gia_tri_so": 55000, "don_vi": "dong", "trang_pdf": 7, "ten_bang": "Bảng cân đối kế toán hợp nhất"},
                    {"ma_so": "400", "ten_dong_goc": "Vốn chủ sở hữu", "gia_tri_text": "40.000", "gia_tri_so": 40000, "don_vi": "dong", "trang_pdf": 7, "ten_bang": "Bảng cân đối kế toán hợp nhất"},
                    {"ma_so": "140", "ten_dong_goc": "Hàng tồn kho", "gia_tri_text": "20.000", "gia_tri_so": 20000, "don_vi": "dong", "trang_pdf": 6, "ten_bang": "Bảng cân đối kế toán hợp nhất"},
                ]
            # Vòng 1 sửa lại đúng Nợ = 60.000 -> 60.000 + 40.000 == 100.000
            return [
                {"ma_so": "270", "ten_dong_goc": "Tổng cộng tài sản", "gia_tri_text": "100.000", "gia_tri_so": 100000, "don_vi": "dong", "trang_pdf": 6, "ten_bang": "Bảng cân đối kế toán hợp nhất"},
                {"ma_so": "300", "ten_dong_goc": "Nợ phải trả", "gia_tri_text": "60.000", "gia_tri_so": 60000, "don_vi": "dong", "trang_pdf": 7, "ten_bang": "Bảng cân đối kế toán hợp nhất"},
                {"ma_so": "400", "ten_dong_goc": "Vốn chủ sở hữu", "gia_tri_text": "40.000", "gia_tri_so": 40000, "don_vi": "dong", "trang_pdf": 7, "ten_bang": "Bảng cân đối kế toán hợp nhất"},
                {"ma_so": "140", "ten_dong_goc": "Hàng tồn kho", "gia_tri_text": "20.000", "gia_tri_so": 20000, "don_vi": "dong", "trang_pdf": 6, "ten_bang": "Bảng cân đối kế toán hợp nhất"},
            ]

        res = extract_single_report(BCTC_REPORTS[0], [], matcher=matcher, vlm_caller=fake_vlm)
        self.assertTrue(res["reprompted"])
        self.assertEqual(calls["count"], 2)
        self.assertFalse(res["zero_shot_check"]["identity_ok"])
        self.assertEqual(res["zero_shot_check"]["delta_dong"], 5000)
        self.assertTrue(res["final_check"]["hop_le"])
        self.assertTrue(res["final_check"]["identity_ok"])

        # Kiểm thử xuất draft CSV và chấm Ablation trong thư mục tạm
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            so_draft, ng_draft = xuat_ban_nhap_v2([res], v2_dir=tmp_dir)
            self.assertTrue(so_draft.is_file())
            self.assertTrue(ng_draft.is_file())
            df_so = pd.read_csv(so_draft, encoding="utf-8-sig")
            # 48 dòng v1 + 4 dòng CĐKT mới của 1 báo cáo
            self.assertEqual(len(df_so), 52)

            runs_path = tmp_dir / "runs.json"
            runs_path.write_text(json.dumps([res], ensure_ascii=False), encoding="utf-8")
            gold_path = tmp_dir / "gold.csv"
            pd.DataFrame(
                [
                    {"ma_ck": "MWG", "nam": 2023, "chi_tieu": "tong_tai_san", "gia_tri_dong": 100000, "trang_thai": "hop_le"},
                    {"ma_ck": "MWG", "nam": 2023, "chi_tieu": "no_phai_tra", "gia_tri_dong": 60000, "trang_thai": "hop_le"},
                    {"ma_ck": "MWG", "nam": 2023, "chi_tieu": "von_chu_so_huu", "gia_tri_dong": 40000, "trang_thai": "hop_le"},
                    {"ma_ck": "MWG", "nam": 2023, "chi_tieu": "hang_ton_kho", "gia_tri_dong": 20000, "trang_thai": "hop_le"},
                ]
            ).to_csv(gold_path, index=False, encoding="utf-8-sig")

            out_eval = tmp_dir / "eval.csv"
            df_eval = cham_ablation_vlm(runs_path, gold_path, out_eval)
            self.assertEqual(float(df_eval.loc[0, "cell_exact_match_pct"]), 75.0)
            self.assertEqual(float(df_eval.loc[0, "accounting_identity_pass_rate_pct"]), 0.0)
            self.assertEqual(float(df_eval.loc[1, "cell_exact_match_pct"]), 100.0)
            self.assertEqual(float(df_eval.loc[1, "accounting_identity_pass_rate_pct"]), 100.0)

    def test_sign_violation_detected(self) -> None:
        check = kiem_tra_rang_buoc_ke_toan(
            {
                "tong_tai_san": {"gia_tri_dong": 100, "gia_tri_text": "100"},
                "no_phai_tra": {"gia_tri_dong": 60, "gia_tri_text": "60"},
                "von_chu_so_huu": {"gia_tri_dong": 40, "gia_tri_text": "40"},
                "hang_ton_kho": {"gia_tri_dong": 10, "gia_tri_text": "(10)"},
            }
        )
        self.assertFalse(check["sign_ok"])
        self.assertFalse(check["hop_le"])

    def test_resolve_vlm_config_and_openai_compatible_vlm_mock(self) -> None:
        env = {
            "GEMINI_API_KEY": "sk-test-dummy-key",
            "VLM_BASE_URL": "https://api.vilao.ai/v1/",
            "VLM_MODEL": "bfly/gemini-3.7-flash",
        }
        with patch.dict(os.environ, env, clear=True):
            api_key, base_url, model = _resolve_vlm_config()
            self.assertEqual(api_key, "sk-test-dummy-key")
            self.assertEqual(base_url, "https://api.vilao.ai/v1")
            self.assertEqual(model, "bfly/gemini-3.7-flash")

        with tempfile.TemporaryDirectory() as tmp:
            img_path = Path(tmp) / "page7.png"
            img_path.write_bytes(b"\x89PNG\r\n\x1a\nfake")

            captured: dict[str, object] = {}

            class _FakeResp:
                def __enter__(self):
                    return self

                def __exit__(self, exc_type, exc, tb):
                    return False

                def read(self) -> bytes:
                    payload = {
                        "choices": [
                            {
                                "message": {
                                    "content": '```json\n[{"ma_so":"270","gia_tri_so":100}]\n```'
                                }
                            }
                        ]
                    }
                    return json.dumps(payload).encode("utf-8")

            def _fake_urlopen(req, timeout=0):
                captured["url"] = req.full_url
                captured["auth"] = req.get_header("Authorization")
                captured["body"] = json.loads(req.data.decode("utf-8"))
                captured["timeout"] = timeout
                return _FakeResp()

            with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
                items = _call_openai_compatible_vlm(
                    [(7, img_path)],
                    "Trích bảng",
                    api_key="sk-test-dummy-key",
                    base_url="https://api.vilao.ai/v1",
                    model_name="bfly/gemini-3.7-flash",
                    max_retries=1,
                )

            self.assertEqual(captured["url"], "https://api.vilao.ai/v1/chat/completions")
            self.assertEqual(captured["auth"], "Bearer sk-test-dummy-key")
            body = captured["body"]
            assert isinstance(body, dict)
            self.assertEqual(body["model"], "bfly/gemini-3.7-flash")
            self.assertEqual(body["temperature"], 0.0)
            user_parts = body["messages"][1]["content"]
            self.assertEqual(user_parts[2]["type"], "image_url")
            self.assertTrue(user_parts[2]["image_url"]["url"].startswith("data:image/png;base64,"))
            self.assertEqual(items, [{"ma_so": "270", "gia_tri_so": 100}])


if __name__ == "__main__":
    unittest.main()
