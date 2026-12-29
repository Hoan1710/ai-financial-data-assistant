"""Kiểm thử đầu-cuối tính năng tải tài liệu (PDF văn bản, PDF/Ảnh Scan, tài liệu tự do) & hỏi đáp."""

from __future__ import annotations

from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from threading import Thread
import unittest
import urllib.request

import pymupdf

from app.man_hinh import tao_bo_xu_ly
from app.phien_lam_viec import PhienLamViec
from app.phieu_adapter import sinh_phieu_html


def _ghi_trang_unicode(doc: pymupdf.Document, text: str) -> None:
    import html as html_mod

    page = doc.new_page(width=595, height=842)
    rect = pymupdf.Rect(36, 36, 560, 800)
    if hasattr(page, "insert_htmlbox"):
        page.insert_htmlbox(
            rect,
            '<div style="font-family: sans-serif; font-size: 10pt; line-height: 1.4; white-space: pre-wrap;">'
            + html_mod.escape(text)
            + "</div>",
        )
    else:
        page.insert_textbox(rect, text, fontsize=10)


def _tao_pdf_bctc_mau_bytes() -> bytes:
    """Sinh PDF 3 trang Unicode tiếng Việt có CĐKT, BCKQKD & BCLCTT hợp nhất của VNM (2024–2025)."""
    doc = pymupdf.open()
    _ghi_trang_unicode(
        doc,
        (
            "CÔNG TY CỔ PHẦN SỮA VIỆT NAM (Mã chứng khoán: VNM)\n"
            "BẢNG CÂN ĐỐI KẾ TOÁN HỢP NHẤT\n"
            "Tại ngày 31 tháng 12 năm 2025\n"
            "Đơn vị tính: đồng\n\n"
            "Chỉ tiêu | Mã số | Số cuối năm | Số đầu năm\n"
            "IV. Hàng tồn kho  140  6.100.000.000.000  5.800.000.000.000\n"
            "TỔNG CỘNG TÀI SẢN  270  55.000.000.000.000  52.000.000.000.000\n"
            "C. NỢ PHẢI TRẢ  300  20.000.000.000.000  18.000.000.000.000\n"
            "D. VỐN CHỦ SỞ HỮU  400  35.000.000.000.000  34.000.000.000.000\n"
        ),
    )
    _ghi_trang_unicode(
        doc,
        (
            "BÁO CÁO KẾT QUẢ HOẠT ĐỘNG KINH DOANH HỢP NHẤT NĂM 2025\n"
            "Đơn vị tính: đồng\n\n"
            "Doanh thu thuần về bán hàng và cung cấp dịch vụ  10  62.000.000.000.000  60.000.000.000.000\n"
            "Lợi nhuận gộp về bán hàng và cung cấp dịch vụ  20  25.000.000.000.000  24.000.000.000.000\n"
            "Lợi nhuận sau thuế thu nhập doanh nghiệp  60  9.450.000.000.000  8.900.000.000.000\n"
            "Lợi nhuận sau thuế của cổ đông công ty mẹ  61  9.300.000.000.000  8.800.000.000.000\n"
        ),
    )
    _ghi_trang_unicode(
        doc,
        (
            "BÁO CÁO LƯU CHUYỂN TIỀN TỆ HỢP NHẤT NĂM 2025\n"
            "Đơn vị tính: đồng\n\n"
            "Lưu chuyển tiền thuần từ hoạt động kinh doanh  20  10.200.000.000.000  9.100.000.000.000\n"
        ),
    )
    out = doc.tobytes()
    doc.close()
    return out


def _tao_anh_scan_png_bytes() -> bytes:
    """Sinh ảnh PNG giả lập bản scan (0 ký tự PDF text) để kiểm thử nhánh OCR / VLM."""
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=400)
    page.insert_textbox(
        pymupdf.Rect(30, 30, 560, 360),
        "BẢN SCAN BẢNG CÂN ĐỐI KẾ TOÁN FPT 2025",
        fontsize=14,
    )
    pix = page.get_pixmap(dpi=120)
    png_bytes = pix.tobytes("png")
    doc.close()
    return png_bytes


def _tao_pdf_van_ban_bat_ky_bytes() -> bytes:
    """Sinh PDF văn bản tổng quát (không phải BCTC 8 chỉ tiêu) để kiểm thử hỏi đáp tài liệu bất kỳ."""
    doc = pymupdf.open()
    _ghi_trang_unicode(
        doc,
        (
            "BIÊN BẢN ĐÁNH GIÁ KIỂM TOÁN ĐỘC LẬP NĂM 2025\n\n"
            "Ý kiến của kiểm toán viên: Báo cáo tài chính hợp nhất đã phản ánh trung thực và hợp lý "
            "trên các khía cạnh trọng yếu tình hình tài chính của doanh nghiệp theo Chuẩn mực Kế toán Việt Nam.\n\n"
            "Chi phí nghiên cứu phát triển công nghệ AI trong năm đạt 485.000.000.000 đồng."
        ),
    )
    out = doc.tobytes()
    doc.close()
    return out


class TestTaiLieuTaiLen(unittest.TestCase):
    def test_1_pdf_bctc_trich_xuat_du_8_chi_tieu_chan_ma_61_va_hoi_dap_da_luot(self):
        phien = PhienLamViec()
        pdf_bytes = _tao_pdf_bctc_mau_bytes()
        res = phien.tai_len_tai_lieu("VNM_2025_BCTC.pdf", pdf_bytes)

        self.assertTrue(res["ok"])
        info = res["tai_lieu"]
        self.assertEqual(info["ma_ck"], "VNM")
        self.assertEqual(info["nam_chinh"], 2025)
        self.assertEqual(info["so_chi_tieu_nam_chinh"], 8)
        self.assertTrue(info["kiem_tra_ke_toan"]["identity_ok"])
        self.assertEqual(info["kiem_tra_ke_toan"]["delta_dong"], 0)

        # Phải lấy Mã 60 (9.450 tỷ), tuyệt đối KHÔNG lấy Mã 61 (9.300 tỷ)
        lnst_cell = next(c for c in info["chi_tieu_nam_chinh"] if c["chi_tieu"] == "loi_nhuan_sau_thue")
        self.assertEqual(lnst_cell["gia_tri_dong"], 9_450_000_000_000)

        # Hỏi bằng cụm tự nhiên "tài liệu vừa tải" (Rule M0)
        luot1 = phien.hoi(
            "Doanh thu thuần của tài liệu vừa tải là bao nhiêu?",
            ma_dang_chon=["MWG", "FRT", "PNJ", "DGW", "VNM"],
            che_do="rule",
        )
        self.assertEqual(luot1["ket_qua"]["trang_thai"], "tra_loi")
        self.assertEqual(luot1["ket_qua"]["bang"][0]["ma"], "VNM")
        self.assertEqual(luot1["ket_qua"]["bang"][0]["gia_tri_dong"], 62_000_000_000_000)
        self.assertTrue(luot1["nguon_pdf_cuc_bo"])

        # Hỏi nối tiếp đa lượt sang năm 2024 (cột Số đầu năm vừa trích tự động!)
        luot2 = phien.hoi(
            "Còn năm 2024 thì sao?",
            ma_dang_chon=["MWG", "FRT", "PNJ", "DGW", "VNM"],
            che_do="rule",
        )
        self.assertEqual(luot2["ket_qua"]["trang_thai"], "tra_loi")
        self.assertEqual(luot2["ket_qua"]["bang"][0]["gia_tri_dong"], 60_000_000_000_000)

        # Hỏi chỉ số v2 phức tạp (ROE & Nợ/VCSH) so sánh chéo VNM với MWG và PNJ ở chế độ hybrid
        luot3 = phien.hoi(
            "Tính ROE và tỷ lệ Nợ/VCSH của VNM, MWG, PNJ năm 2025.",
            ma_dang_chon=["MWG", "PNJ", "VNM"],
            bat_dau_lai=True,
            che_do="hybrid",
        )
        self.assertEqual(luot3["ket_qua"]["trang_thai"], "tra_loi")
        by_ma = {r["ma"]: r for r in luot3["ket_qua"]["bang"]}
        self.assertIn("VNM", by_ma)
        self.assertIn("MWG", by_ma)
        # ROE VNM = 9.450 / 35.000 * 100 = 27.0%
        self.assertAlmostEqual(by_ma["VNM"]["roe_pct"], 27.0, places=2)

        # Xuất phiếu HTML ngoại tuyến không ảo giác
        _, html = sinh_phieu_html(luot3)
        self.assertIn("VNM", html)
        self.assertIn("27%", html.replace(",00%", "%"))

    def test_2_anh_scan_png_voi_ocr_mock_va_chinh_sua_human_in_the_loop(self):
        phien = PhienLamViec()
        png_bytes = _tao_anh_scan_png_bytes()
        fake_ocr_lines = [
            "BẢNG CÂN ĐỐI KẾ TOÁN HỢP NHẤT NĂM 2025",
            "Đơn vị tính: đồng",
            "Hàng tồn kho  140  2.500.000.000.000",
            "TỔNG CỘNG TÀI SẢN  270  40.000.000.000.000",
            "NỢ PHẢI TRẢ  300  15.000.000.000.000",
            "VỐN CHỦ SỞ HỮU  400  24.000.000.000.000",  # Cố tình lệch 1.000 tỷ do mờ scan
        ]
        res = phien.tai_len_tai_lieu(
            "FPT_2025_scan.png",
            png_bytes,
            uu_tien_phuong_thuc="ocr",
            ocr_fn=lambda _p: fake_ocr_lines,
        )
        doc_info = res["tai_lieu"]
        self.assertEqual(doc_info["ma_ck"], "FPT")
        self.assertFalse(doc_info["kiem_tra_ke_toan"]["identity_ok"])
        self.assertEqual(doc_info["kiem_tra_ke_toan"]["delta_dong"], 1_000_000_000_000)

        # Người dùng sửa lại VCSH = 25.000 tỷ trên modal kiểm định -> đẳng thức kế toán đạt ngay!
        updated = phien.cap_nhat_tai_lieu(
            doc_info["doc_id"],
            chi_tieu={"von_chu_so_huu": {"gia_tri": "25000000000000", "trang_pdf": 1, "don_vi": "dong"}},
        )
        self.assertTrue(updated["tai_lieu"]["kiem_tra_ke_toan"]["identity_ok"])
        self.assertEqual(updated["tai_lieu"]["kiem_tra_ke_toan"]["delta_dong"], 0)

    def test_3_tai_lieu_pdf_van_ban_bat_ky_va_endpoint_multipart_http(self):
        phien = PhienLamViec()
        pdf_doc = _tao_pdf_van_ban_bat_ky_bytes()

        server = ThreadingHTTPServer(("127.0.0.1", 0), tao_bo_xu_ly(phien))
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        base_url = f"http://127.0.0.1:{server.server_port}"
        try:
            boundary = "----FinSightBoundaryTest99"
            body = (
                f"--{boundary}\r\n"
                'Content-Disposition: form-data; name="ma_ck"\r\n\r\n'
                "BCKT\r\n"
                f"--{boundary}\r\n"
                'Content-Disposition: form-data; name="file"; filename="bien_ban_kiem_toan_2025.pdf"\r\n'
                "Content-Type: application/pdf\r\n\r\n"
            ).encode("utf-8") + pdf_doc + f"\r\n--{boundary}--\r\n".encode("utf-8")

            req_up = urllib.request.Request(
                f"{base_url}/api/tai-tai-lieu",
                data=body,
                method="POST",
                headers={
                    "Content-Type": f"multipart/form-data; boundary={boundary}",
                    "X-Session-Id": "sess_upload_test",
                },
            )
            with opener.open(req_up, timeout=15) as resp:
                up_json = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(up_json["ok"])
            pdf_rel_url = up_json["tai_lieu"]["pdf_url"]

            # Kiểm tra mở được PDF cục bộ đã tải lên qua /api/pdf/...
            with opener.open(f"{base_url}{pdf_rel_url}", timeout=10) as pdf_resp:
                self.assertEqual(pdf_resp.headers["Content-Type"], "application/pdf")
                self.assertTrue(pdf_resp.read().startswith(b"%PDF"))

            # Hỏi câu hỏi tự nhiên về nội dung văn bản & con số ngoài 8 chỉ tiêu TT200
            ask_payload = json.dumps({
                "cau_hoi": "Ý kiến của kiểm toán viên và chi phí nghiên cứu AI trong tài liệu vừa tải là gì?",
                "ma_dang_chon": ["MWG", "BCKT"],
                "che_do": "hybrid",
            }).encode("utf-8")
            req_ask = urllib.request.Request(
                f"{base_url}/api/hoi",
                data=ask_payload,
                method="POST",
                headers={
                    "Content-Type": "application/json",
                    "X-Session-Id": "sess_upload_test",
                },
            )
            with opener.open(req_ask, timeout=15) as ask_resp:
                ans = json.loads(ask_resp.read().decode("utf-8"))
            self.assertEqual(ans["ket_qua"]["trang_thai"], "tra_loi")
            self.assertTrue(ans["ket_qua"]["nguon"])
            self.assertEqual(ans["ket_qua"]["nguon"][0]["trang"], 1)
            self.assertTrue(ans["nguon_pdf_cuc_bo"])
        finally:
            server.shutdown()
            server.server_close()
            worker.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
