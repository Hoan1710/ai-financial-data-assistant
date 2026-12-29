"""Bộ nạp, trích xuất (Digital PDF / Vision LLM / Offline OCR) và hỏi đáp trên tài liệu bất kỳ.

Cho phép người dùng tải lên bất kỳ tệp PDF (có text hoặc ảnh scan 0 ký tự), ảnh chụp bảng
tài chính (.png, .jpg, .jpeg, .webp, .bmp, .tif), hoặc bảng/văn bản (.csv, .txt, .md), sau đó:
1. Tự động trích xuất 8 chỉ tiêu BCTC chuẩn Thông tư 200 (nếu có) kèm kiểm chứng đẳng thức
   kế toán `tong_tai_san == no_phai_tra + von_chu_so_huu`, hòa nhập trực tiếp vào luồng
   Neuro-Symbolic Pandas AST Sandbox + Provenance PDF + Phiếu HTML ngoại tuyến.
2. Đồng thời lập chỉ mục toàn bộ dòng bảng và đoạn văn bản theo từng trang PDF để trả lời
   mọi câu hỏi tự nhiên trên tài liệu bất kỳ (kể cả tài liệu không phải BCTC chuẩn, thuyết minh,
   ý kiến kiểm toán, báo cáo tổng hợp...) với trích dẫn đúng số trang PDF gốc.
"""

from __future__ import annotations

import ast
import base64
from collections import Counter
import csv
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.parser import BytesParser
from email.policy import HTTP as EMAIL_HTTP_POLICY
import io
import json
import math
import os
from pathlib import Path
import re
import time
from typing import Any, Callable
import unicodedata
import uuid

import numpy as np
import pandas as pd

from src.doc_ai.extract_bctc import (
    ALL_V2_METRICS,
    CDKT_METRICS,
    METRIC_DISPLAY_INFO,
    _default_gemini_caller,
    _resolve_vlm_config,
    chuan_hoa_chi_tieu,
    chuan_hoa_gia_tri_va_dau,
    kiem_tra_rang_buoc_ke_toan,
    render_pdf_pages,
)
from src.hieu_cau.doc_cau_hoi import MA_MAC_DINH_GOC, _chuan_hoa
from src.hieu_cau.prompts import PHIEN_BAN_NLP_V2
from src.hieu_cau.sinh_pandas import (
    goi_llm_api,
    goi_ollama_chat,
    kiem_tra_ollama_san_sang,
)


ROOT = Path(__file__).resolve().parents[1]
UPLOAD_DIR = ROOT / "data" / "tmp_pages" / "uploads"
UPLOAD_RENDER_DIR = ROOT / "data" / "tmp_pages" / "upload_renders"

MAX_UPLOAD_BYTES = 35 * 1024 * 1024  # 35 MB
IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"})
TEXT_EXTENSIONS = frozenset({".txt", ".md"})
SUPPORTED_EXTENSIONS = frozenset({".pdf", ".csv"}) | IMAGE_EXTENSIONS | TEXT_EXTENSIONS

TEN_CHI_TIEU_HIEN_THI: dict[str, str] = {
    "doanh_thu_thuan": "Doanh thu thuần",
    "loi_nhuan_gop": "Lợi nhuận gộp",
    "loi_nhuan_sau_thue": "Lợi nhuận sau thuế",
    "tien_thuan_hdkd": "Tiền thuần từ hoạt động kinh doanh",
    "tong_tai_san": "Tổng tài sản",
    "no_phai_tra": "Nợ phải trả",
    "von_chu_so_huu": "Vốn chủ sở hữu",
    "hang_ton_kho": "Hàng tồn kho",
}

_ALIAS_TAI_LIEU_MOI = (
    "tài liệu vừa tải lên",
    "tài liệu vừa tải",
    "file vừa tải lên",
    "file vừa tải",
    "báo cáo vừa tải lên",
    "báo cáo vừa tải",
    "bản scan vừa tải",
    "tệp vừa tải",
    "tài liệu mới tải",
    "file mới tải",
    "tài liệu đã tải",
    "tài liệu này",
    "file pdf này",
    "file scan này",
    "bản scan này",
    "file này",
)

_TU_KHOA_HOI_NOI_DUNG_TAI_LIEU = (
    "tom tat",
    "noi dung chinh",
    "noi dung cua",
    "tai lieu nay noi ve",
    "file nay noi ve",
    "y kien kiem toan",
    "kiem toan vien",
    "thuyet minh",
    "trang ",
    "muc nao",
    "thong tin gi",
    "liet ke cac con so",
    "cac con so trong",
    "bang trong tai lieu",
)

_KNOWN_VN_TICKERS = frozenset({
    "MWG", "FRT", "PNJ", "DGW", "FPT", "VNM", "HPG", "VIC", "VHM", "VRE",
    "VCB", "BID", "CTG", "TCB", "MBB", "ACB", "VPB", "STB", "HDB", "TPB",
    "MSN", "SAB", "GAS", "PLX", "POW", "SSI", "VND", "HCM", "VCI", "GMD",
    "REE", "DGC", "DCM", "DPM", "KDH", "NLG", "NVL", "PDR", "VJC", "HVN",
})

_EASYOCR_SINGLETON: Any = None


def _bo_dau(text: str) -> str:
    s = unicodedata.normalize("NFD", str(text or "").lower().replace("đ", "d"))
    return " ".join("".join(c for c in s if not unicodedata.combining(c)).split())


def _lam_sach_ten_file(filename: str) -> str:
    raw = Path(filename or "tai_lieu.pdf").name
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(raw).stem).strip("._-") or "tai_lieu"
    ext = Path(raw).suffix.lower()
    return f"{stem[:48]}{ext}"


def phan_tich_multipart_upload(content_type: str, raw_body: bytes) -> dict[str, Any]:
    """Giải mã `multipart/form-data` bằng thư viện chuẩn Python 3.10–3.13 (`email.parser`)."""
    if not raw_body:
        raise ValueError("Không nhận được dữ liệu tệp tải lên.")
    header_bytes = (
        f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8")
        + raw_body
    )
    msg = BytesParser(policy=EMAIL_HTTP_POLICY).parsebytes(header_bytes)
    if not msg.is_multipart():
        raise ValueError("Yêu cầu tải lên không đúng định dạng multipart/form-data.")

    fields: dict[str, str] = {}
    file_bytes: bytes | None = None
    file_name: str = ""

    for part in msg.iter_parts():
        cd = part.get("Content-Disposition", "")
        if "form-data" not in cd:
            continue
        name = part.get_param("name", header="content-disposition") or ""
        filename = part.get_filename()
        payload = part.get_payload(decode=True) or b""
        if filename is not None or name == "file":
            file_bytes = payload
            file_name = filename or "tai_lieu_tai_len"
        elif name:
            fields[name] = payload.decode("utf-8", errors="replace").strip()

    if file_bytes is None or len(file_bytes) == 0:
        raise ValueError("Vui lòng chọn một tệp tài liệu (PDF, ảnh scan, CSV hoặc TXT) không rỗng.")

    return {
        "file_name": file_name,
        "file_bytes": file_bytes,
        "fields": fields,
    }


def phan_tich_trang_quet(chuoi_trang: str | None, tong_so_trang: int) -> list[int]:
    """Chuyển chuỗi phạm vi trang (vd. `'7-12'`, `'1, 7-10'`) thành danh sách trang 1-based."""
    if not chuoi_trang or not str(chuoi_trang).strip():
        return []
    ket_qua: list[int] = []
    for phan in re.split(r"[,;\s]+", str(chuoi_trang).strip()):
        if not phan:
            continue
        m_range = re.fullmatch(r"(\d+)\s*-\s*(\d+)", phan)
        if m_range:
            a, b = int(m_range.group(1)), int(m_range.group(2))
            if a > b:
                a, b = b, a
            for p in range(max(1, a), min(tong_so_trang, b) + 1):
                if p not in ket_qua:
                    ket_qua.append(p)
        elif phan.isdigit():
            p = int(phan)
            if 1 <= p <= tong_so_trang and p not in ket_qua:
                ket_qua.append(p)
    return sorted(ket_qua)


def _tao_pdf_dong_hanh_tu_anh(image_path: Path, pdf_out_path: Path) -> None:
    """Đóng gói tệp ảnh scan (.png/.jpg/.webp...) thành PDF 1 trang để mở trực tiếp trên trình duyệt."""
    import pymupdf

    img_doc = pymupdf.open(str(image_path))
    try:
        pdf_bytes = img_doc.convert_to_pdf()
    finally:
        img_doc.close()
    pdf_out_path.write_bytes(pdf_bytes)


def _tao_pdf_dong_hanh_tu_text(text_content: str, title: str, pdf_out_path: Path) -> int:
    """Tạo tệp PDF đọc offline từ văn bản/CSV (hỗ trợ đầy đủ tiếng Việt Unicode qua `insert_htmlbox`)."""
    import html as html_mod
    import pymupdf

    doc = pymupdf.open()
    lines = [f"Tài liệu: {title}", ""] + text_content.splitlines()
    lines_per_page = 42
    if not lines:
        lines = [title]
    for start in range(0, len(lines), lines_per_page):
        page = doc.new_page(width=595, height=842)
        chunk_lines = [ln[:110] for ln in lines[start : start + lines_per_page]]
        rect = pymupdf.Rect(36, 36, 559, 806)
        if hasattr(page, "insert_htmlbox"):
            html_body = (
                '<div style="font-family: sans-serif; font-size: 10pt; line-height: 1.35; white-space: pre-wrap;">'
                + html_mod.escape("\n".join(chunk_lines))
                + "</div>"
            )
            page.insert_htmlbox(rect, html_body)
        else:
            page.insert_textbox(rect, "\n".join(chunk_lines), fontsize=10, fontname="helv")
    so_trang = len(doc)
    doc.save(str(pdf_out_path))
    doc.close()
    return max(1, so_trang)


def tu_dong_nhan_dien_ma_nam(
    file_name: str,
    sample_text: str,
    *,
    ma_chi_dinh: str | None = None,
    nam_chi_dinh: int | str | None = None,
    ma_da_co: set[str] | None = None,
) -> tuple[str, int]:
    """Nhận diện `(ma_ck, nam)` từ tham số người dùng, tên file hoặc trang đầu tài liệu."""
    # 1. Năm báo cáo
    nam: int | None = None
    if nam_chi_dinh is not None and str(nam_chi_dinh).strip().isdigit():
        val = int(str(nam_chi_dinh).strip())
        if 1990 <= val <= 2100:
            nam = val
    if nam is None:
        years_in_name = [int(y) for y in re.findall(r"(?<!\d)(20\d{2})(?!\d)", file_name)]
        if years_in_name:
            nam = max(y for y in years_in_name if 2000 <= y <= 2035) if any(2000 <= y <= 2035 for y in years_in_name) else years_in_name[0]
    if nam is None and sample_text:
        years_in_text = [int(y) for y in re.findall(r"\b(20[12]\d)\b", sample_text[:3000])]
        if years_in_text:
            counts = Counter(years_in_text)
            nam = sorted(counts.items(), key=lambda kv: (kv[1], kv[0]), reverse=True)[0][0]
    if nam is None:
        nam = 2025

    # 2. Mã tài liệu / Mã chứng khoán
    if ma_chi_dinh and str(ma_chi_dinh).strip():
        clean_ma = re.sub(r"[^A-Za-z0-9]", "", str(ma_chi_dinh).strip().upper())[:10]
        if clean_ma:
            return clean_ma, nam

    stem_upper = Path(file_name).stem.upper()
    tokens = re.findall(r"[A-Z0-9]{2,8}", stem_upper)
    for tok in tokens:
        if tok in _KNOWN_VN_TICKERS:
            return tok, nam

    # Tìm mã 3 chữ cái đứng đầu tên file (vd. ABC_2025_BCTC.pdf)
    m_prefix = re.match(r"^([A-Z]{3,5})(?:[_.\-\s]|$)", stem_upper)
    if m_prefix and m_prefix.group(1) not in {"BCTC", "FILE", "SCAN", "BAO", "NAM", "PDF", "IMG"}:
        return m_prefix.group(1), nam

    # Tìm trong sample_text ("Mã chứng khoán: XXX" hoặc mã niêm yết quen thuộc)
    if sample_text:
        m_code = re.search(r"(?:mã\s+chứng\s+khoán|mã\s+ck|ticker)\s*[:\-]?\s*([A-Z]{3,5})\b", sample_text, flags=re.IGNORECASE)
        if m_code:
            return m_code.group(1).upper(), nam
        upper_words = re.findall(r"\b([A-Z]{3})\b", sample_text[:2500])
        for w in upper_words:
            if w in _KNOWN_VN_TICKERS:
                return w, nam

    existing = {m.upper() for m in (ma_da_co or set())}
    for idx in range(1, 100):
        cand = f"DOC{idx}"
        if cand not in existing:
            return cand, nam
    return "DOC99", nam


def _lay_easyocr_reader() -> Any:
    """Khởi tạo lười (singleton) `easyocr.Reader(['vi', 'en'])` cho trích xuất scan offline."""
    global _EASYOCR_SINGLETON
    if _EASYOCR_SINGLETON is None:
        import easyocr  # type: ignore

        use_gpu = False
        try:
            import torch  # type: ignore

            use_gpu = bool(torch.cuda.is_available())
        except Exception:
            use_gpu = False
        _EASYOCR_SINGLETON = easyocr.Reader(["vi", "en"], gpu=use_gpu, verbose=False)
    return _EASYOCR_SINGLETON


def _ocr_anh_thanh_dong(img_path: Path) -> list[str]:
    """Chạy EasyOCR trên 1 ảnh trang và gom các hộp chữ theo tọa độ dòng ngang `y_center`."""
    reader = _lay_easyocr_reader()
    raw_results = reader.readtext(str(img_path), detail=1, paragraph=False)
    if not raw_results:
        return []

    items: list[tuple[float, float, float, str]] = []
    for bbox, text, conf in raw_results:
        txt = str(text or "").strip()
        if not txt or (isinstance(conf, (int, float)) and conf < 0.12):
            continue
        ys = [float(pt[1]) for pt in bbox]
        xs = [float(pt[0]) for pt in bbox]
        y_mid = (min(ys) + max(ys)) / 2.0
        h = max(8.0, max(ys) - min(ys))
        items.append((y_mid, min(xs), h, txt))

    items.sort(key=lambda t: (t[0], t[1]))
    rows: list[list[tuple[float, float, float, str]]] = []
    for item in items:
        if not rows:
            rows.append([item])
            continue
        prev_row = rows[-1]
        avg_y = sum(x[0] for x in prev_row) / len(prev_row)
        avg_h = sum(x[2] for x in prev_row) / len(prev_row)
        if abs(item[0] - avg_y) <= max(12.0, avg_h * 0.62):
            prev_row.append(item)
        else:
            rows.append([item])

    lines: list[str] = []
    for row in rows:
        row.sort(key=lambda t: t[1])
        lines.append("  ".join(t[3] for t in row))
    return lines


def _nhan_dien_don_vi_trang(page_text: str) -> str:
    """Phát hiện đơn vị tiền khai báo ở đầu trang bảng tài chính."""
    head = _bo_dau(page_text[:1200])
    if re.search(r"don\s*vi\s*(?:tinh|tien)?\s*[:\-]?\s*ty\s*(?:dong|vnd)", head):
        return "ty_dong"
    if re.search(r"don\s*vi\s*(?:tinh|tien)?\s*[:\-]?\s*trieu\s*(?:dong|vnd)", head):
        return "trieu_dong"
    if re.search(r"don\s*vi\s*(?:tinh|tien)?\s*[:\-]?\s*(?:nghin|ngan)\s*(?:dong|vnd)", head):
        return "nghin_dong"
    return "dong"


def _nhan_dien_loai_bang_trang(page_text: str) -> str:
    norm = _bo_dau(page_text[:1800])
    if any(k in norm for k in ("can doi ke toan", "tinh hinh tai chinh", "balance sheet", "tong cong tai san", "270", "300", "400")):
        # Đảm bảo không nhầm nếu trang có cả KQKD, ưu tiên tiêu đề rõ trước
        if any(k in norm for k in ("can doi ke toan", "tinh hinh tai chinh", "balance sheet")) or (
            "270" in norm and "300" in norm
        ):
            return "Bảng cân đối kế toán hợp nhất"
    if any(k in norm for k in ("luu chuyen tien te", "cash flow", "luu chuyen tien thuan", "chuyen tien")):
        return "Báo cáo lưu chuyển tiền tệ hợp nhất"
    if any(k in norm for k in ("ket qua hoat dong kinh doanh", "income statement", "doanh thu", "ban hang va cung cap")):
        return "Báo cáo kết quả hoạt động kinh doanh hợp nhất"
    return ""


_TOKEN_SO_BANG_RE = re.compile(
    r"\(\s*\d{1,3}(?:[.,\s]\d{3})+\s*\)"
    r"|\(\s*\d{4,18}\s*\)"
    r"|[-−]?\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?"
    r"|[-−]?\d{5,18}"
)


def _trich_cac_so_tren_dong(line: str, don_vi: str = "dong") -> list[tuple[str, int]]:
    """Trích danh sách `(chuoi_goc, gia_tri_dong)` của các cột số tiền trên một dòng bảng."""
    found: list[tuple[str, int]] = []
    # Chuẩn hóa nhẹ lỗi OCR có khoảng trắng bên trong dấu chấm phân tách nghìn: "70. 437. 775" -> "70.437.775"
    cleaned_line = re.sub(r"(\d)[.,]\s+(\d{3}\b)", r"\1.\2", line)
    for m in _TOKEN_SO_BANG_RE.finditer(cleaned_line):
        tok = m.group(0).strip()
        digits_only = re.sub(r"\D", "", tok)
        # Bỏ qua số 4 chữ số có dạng năm tài chính (2019..2035)
        if len(digits_only) == 4 and 1995 <= int(digits_only) <= 2035 and not tok.startswith("("):
            continue
        compact_tok = re.sub(r"\s+", "", tok)
        val_dong, _ = chuan_hoa_gia_tri_va_dau(compact_tok, None, don_vi=don_vi)
        if val_dong is not None:
            found.append((compact_tok, val_dong))
    return found


def _tim_ma_so_tt200_tren_dong(line: str) -> str | None:
    """Tìm mã số chỉ tiêu Thông tư 200 (`10`, `20`, `60`, `140`, `270`, `300`, `400`) trên dòng."""
    for m in re.finditer(r"(?<![.,\d])(10|20|60|61|62|140|141|149|270|300|400|440)(?![.,\d])", line):
        return m.group(1)
    return None


def phan_tich_van_ban_thanh_bctc_va_dong(
    pages_text: list[tuple[int, str]],
    *,
    nam_chinh: int,
) -> tuple[dict[tuple[int, str], dict[str, Any]], list[dict[str, Any]]]:
    """Trích đồng thời:
    1. `bctc_cells[(nam, ma_chuan)]` cho năm chính `nam_chinh` (và `nam_chinh - 1` nếu bảng có cột năm trước).
    2. `dong_chi_tiet`: mọi dòng có số liệu / tiêu đề quan trọng trên tất cả các trang để hỏi đáp tự do.
    """
    bctc_cells: dict[tuple[int, str], dict[str, Any]] = {}
    dong_chi_tiet: list[dict[str, Any]] = []

    for page_num, text in pages_text:
        if not text or not text.strip():
            continue
        don_vi_trang = _nhan_dien_don_vi_trang(text)
        ten_bang_trang = _nhan_dien_loai_bang_trang(text)

        raw_lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        # Ghép dòng nếu tiêu đề nằm ở dòng trên và dãy số tiền lớn nằm riêng ở dòng ngay dưới (thường gặp trong PyMuPDF)
        merged_lines: list[str] = []
        idx = 0
        while idx < len(raw_lines):
            cur = raw_lines[idx]
            cur_nums = _trich_cac_so_tren_dong(cur, don_vi=don_vi_trang)
            has_letters = any(ch.isalpha() for ch in cur)
            if has_letters and not cur_nums and idx + 1 < len(raw_lines):
                nxt = raw_lines[idx + 1]
                nxt_letters = sum(1 for ch in nxt if ch.isalpha())
                nxt_nums = _trich_cac_so_tren_dong(nxt, don_vi=don_vi_trang)
                if nxt_nums and nxt_letters <= 5:
                    merged_lines.append(f"{cur}  {nxt}")
                    idx += 2
                    continue
            merged_lines.append(cur)
            idx += 1

        for line in merged_lines:
            nums = _trich_cac_so_tren_dong(line, don_vi=don_vi_trang)
            # Trích phần nhãn chữ (bỏ các chuỗi số tiền dài)
            label_part = _TOKEN_SO_BANG_RE.sub(" ", line)
            label_part = " ".join(label_part.split()).strip(" .-:|")

            if nums and label_part and any(ch.isalpha() for ch in label_part):
                dong_chi_tiet.append({
                    "trang": page_num,
                    "ten_dong": label_part[:180],
                    "gia_tri_text": nums[0][0],
                    "gia_tri_dong": nums[0][1],
                    "gia_tri_nam_truoc_text": nums[1][0] if len(nums) >= 2 else None,
                    "gia_tri_nam_truoc_dong": nums[1][1] if len(nums) >= 2 else None,
                    "don_vi_goc": don_vi_trang,
                    "ten_bang": ten_bang_trang or "Bảng số liệu trong tài liệu",
                })

            if not nums or not label_part:
                continue

            ma_so = _tim_ma_so_tt200_tren_dong(label_part)
            # Các mã 10, 60, 61, 62, 140, 141, 149, 270, 300, 400 là duy nhất giữa 3 bảng TT200;
            # riêng mã 20 cần phân biệt KQKD (lợi nhuận gộp) với LCTT (lưu chuyển tiền thuần HĐKD).
            ten_bang_hieu_dung = ten_bang_trang
            if not ten_bang_hieu_dung and ma_so == "20":
                lbl_norm = _bo_dau(label_part)
                if any(k in lbl_norm for k in ("tien", "luu", "chuyen", "cash")):
                    ten_bang_hieu_dung = "Báo cáo lưu chuyển tiền tệ hợp nhất"
                elif any(k in lbl_norm for k in ("gop", "ban hang", "gross", "nhuan")):
                    ten_bang_hieu_dung = "Báo cáo kết quả hoạt động kinh doanh hợp nhất"
            ma_so_dung = ma_so if (ten_bang_hieu_dung or ma_so in {"10", "60", "61", "62", "140", "141", "149", "270", "300", "400"}) else None
            ma_chuan = chuan_hoa_chi_tieu(
                ma_so=ma_so_dung,
                ten_dong_goc=label_part,
                ten_bang=ten_bang_hieu_dung,
            )
            if not ma_chuan or ma_chuan not in ALL_V2_METRICS:
                continue

            # Cột 1 trên BCTC Việt Nam là Số cuối năm / Năm nay (`nam_chinh`), cột 2 là Số đầu năm / Năm trước (`nam_chinh - 1`)
            key_curr = (nam_chinh, ma_chuan)
            # Ưu tiên dòng có Mã số TT200 khớp chính xác
            expected_code = METRIC_DISPLAY_INFO[ma_chuan][2]
            priority = 2 if ma_so == expected_code else 1
            old_prio = bctc_cells.get(key_curr, {}).get("_priority", 0)
            if priority >= old_prio:
                bctc_cells[key_curr] = {
                    "ma_chuan": ma_chuan,
                    "nam": nam_chinh,
                    "ma_so": ma_so or expected_code,
                    "ten_dong_goc": label_part[:160],
                    "gia_tri_text": nums[0][0],
                    "gia_tri_dong": nums[0][1],
                    "don_vi_goc": don_vi_trang,
                    "cot_nam": f"Năm {nam_chinh} (Số cuối năm)",
                    "ten_bang": ten_bang_trang or METRIC_DISPLAY_INFO[ma_chuan][0],
                    "trang_pdf": page_num,
                    "_priority": priority,
                }
            if len(nums) >= 2:
                key_prev = (nam_chinh - 1, ma_chuan)
                old_prev_prio = bctc_cells.get(key_prev, {}).get("_priority", 0)
                if priority >= old_prev_prio:
                    bctc_cells[key_prev] = {
                        "ma_chuan": ma_chuan,
                        "nam": nam_chinh - 1,
                        "ma_so": ma_so or expected_code,
                        "ten_dong_goc": label_part[:160],
                        "gia_tri_text": nums[1][0],
                        "gia_tri_dong": nums[1][1],
                        "don_vi_goc": don_vi_trang,
                        "cot_nam": f"Năm {nam_chinh - 1} (Số đầu năm / Năm trước)",
                        "ten_bang": ten_bang_trang or METRIC_DISPLAY_INFO[ma_chuan][0],
                        "trang_pdf": page_num,
                        "_priority": priority,
                    }

    return bctc_cells, dong_chi_tiet


def _trich_vlm_cho_trang_scan(
    rendered_pages: list[tuple[int, Path]],
    *,
    ma_ck: str,
    nam_chinh: int,
    vlm_caller: Callable[..., list[dict[str, Any]]] | None = None,
) -> tuple[dict[tuple[int, str], dict[str, Any]], list[tuple[int, str]]]:
    """Trích xuất cả 8 chỉ tiêu BCTC (kèm vòng tự kiểm `TTS == Nợ + VCSH`) và nội dung tóm tắt trang scan qua VLM."""
    caller = vlm_caller or _default_gemini_caller
    prompt = (
        f"Tài liệu tải lên của mã/đơn vị: {ma_ck} | Kỳ báo cáo chính: {nam_chinh}.\n"
        "Hãy đọc các trang ảnh đính kèm:\n"
        "1) Nếu trang là bảng Báo cáo tài chính (Bảng cân đối kế toán, Kết quả kinh doanh, Lưu chuyển tiền tệ), "
        "hãy trích xuất tất cả các chỉ tiêu thuộc 8 chỉ tiêu chuẩn: "
        "Mã 10 Doanh thu thuần, Mã 20 Lợi nhuận gộp (BCKQKD), Mã 60 Lợi nhuận sau thuế TNDN hợp nhất (KHÔNG lấy Mã 61), "
        "Mã 20 Lưu chuyển tiền thuần từ HĐKD (BCLCTT), Mã 140 Hàng tồn kho, Mã 270 Tổng cộng tài sản, "
        "Mã 300 Nợ phải trả, Mã 400 Vốn chủ sở hữu tại cột năm hiện tại ('Số cuối năm'/'Năm nay').\n"
        "2) Ngoài ra, nếu trang có tiêu đề, ý kiến kiểm toán, hoặc mục số liệu/văn bản quan trọng khác, "
        "hãy thêm 1 đối tượng có `\"ma_so\": \"TEXT\"`, `\"ten_dong_goc\"` ghi tóm tắt chi tiết nội dung & các con số chính của trang đó, "
        "`\"gia_tri_text\": \"0\"`, `\"gia_tri_so\": 0`, `\"trang_pdf\"` bằng đúng số trang."
    )

    raw_items: list[dict[str, Any]] = []
    # Chia theo lô tối đa 4 trang/lần gọi để tránh vượt kích thước request và tăng độ chính xác
    batch_size = 4
    for start in range(0, len(rendered_pages), batch_size):
        batch = rendered_pages[start : start + batch_size]
        items = caller(batch, prompt)
        if isinstance(items, list):
            raw_items.extend(x for x in items if isinstance(x, dict))

    bctc_cells: dict[tuple[int, str], dict[str, Any]] = {}
    vlm_page_texts: dict[int, list[str]] = {}

    for item in raw_items:
        p_num = int(item.get("trang_pdf") or (rendered_pages[0][0] if rendered_pages else 1))
        ma_so_raw = str(item.get("ma_so") or "").strip().upper()
        ten_dong = str(item.get("ten_dong_goc") or "").strip()
        if ma_so_raw == "TEXT" and ten_dong:
            vlm_page_texts.setdefault(p_num, []).append(ten_dong)
            continue

        ma_ct = chuan_hoa_chi_tieu(
            ma_so=item.get("ma_so"),
            ten_dong_goc=ten_dong,
            ten_bang=item.get("ten_bang"),
        )
        gia_tri_dong, _ = chuan_hoa_gia_tri_va_dau(
            item.get("gia_tri_text"),
            item.get("gia_tri_so"),
            don_vi=str(item.get("don_vi") or "dong"),
        )
        if ten_dong:
            val_str = str(item.get("gia_tri_text") or item.get("gia_tri_so") or "")
            vlm_page_texts.setdefault(p_num, []).append(f"{ten_dong} ({ma_so_raw}): {val_str}".strip())

        if not ma_ct or ma_ct not in ALL_V2_METRICS or gia_tri_dong is None:
            continue

        bctc_cells[(nam_chinh, ma_ct)] = {
            "ma_chuan": ma_ct,
            "nam": nam_chinh,
            "ma_so": str(item.get("ma_so") or METRIC_DISPLAY_INFO[ma_ct][2]),
            "ten_dong_goc": ten_dong or METRIC_DISPLAY_INFO[ma_ct][1],
            "gia_tri_text": str(item.get("gia_tri_text") or str(gia_tri_dong)),
            "gia_tri_dong": gia_tri_dong,
            "don_vi_goc": str(item.get("don_vi") or "dong"),
            "cot_nam": str(item.get("cot_nam") or f"Năm {nam_chinh}"),
            "ten_bang": str(item.get("ten_bang") or METRIC_DISPLAY_INFO[ma_ct][0]),
            "trang_pdf": max(1, p_num),
        }

    # Accounting Constraint Re-prompt (1 vòng) nếu đã có các chỉ tiêu CĐKT nhưng lệch TTS != Nợ + VCSH
    cdkt_present = {m: bctc_cells[(nam_chinh, m)] for m in CDKT_METRICS if (nam_chinh, m) in bctc_cells}
    if len(cdkt_present) >= 2:
        check = kiem_tra_rang_buoc_ke_toan(cdkt_present)
        if not check["hop_le"] and rendered_pages:
            reprompt = (
                f"{prompt}\n\n[PHẢN HỒI KIỂM ĐỊNH KẾ TOÁN]: Kết quả vòng trước vi phạm ràng buộc: "
                f"{' '.join(check['loi'])}\n"
                "Hãy kiểm tra lại thật kỹ từng chữ số của Mã 140, Mã 270 (Tổng cộng tài sản), "
                "Mã 300 (Nợ phải trả) và Mã 400 (Vốn chủ sở hữu) sao cho Mã 270 == Mã 300 + Mã 400."
            )
            try:
                retry_items = caller(rendered_pages[:6], reprompt)
                for item in retry_items or []:
                    if not isinstance(item, dict):
                        continue
                    ma_ct = chuan_hoa_chi_tieu(
                        ma_so=item.get("ma_so"),
                        ten_dong_goc=item.get("ten_dong_goc"),
                        ten_bang=item.get("ten_bang"),
                    )
                    gia_tri_dong, _ = chuan_hoa_gia_tri_va_dau(
                        item.get("gia_tri_text"),
                        item.get("gia_tri_so"),
                        don_vi=str(item.get("don_vi") or "dong"),
                    )
                    if ma_ct in CDKT_METRICS and gia_tri_dong is not None:
                        p_num = max(1, int(item.get("trang_pdf") or rendered_pages[0][0]))
                        bctc_cells[(nam_chinh, ma_ct)] = {
                            "ma_chuan": ma_ct,
                            "nam": nam_chinh,
                            "ma_so": str(item.get("ma_so") or METRIC_DISPLAY_INFO[ma_ct][2]),
                            "ten_dong_goc": str(item.get("ten_dong_goc") or METRIC_DISPLAY_INFO[ma_ct][1]),
                            "gia_tri_text": str(item.get("gia_tri_text") or str(gia_tri_dong)),
                            "gia_tri_dong": gia_tri_dong,
                            "don_vi_goc": str(item.get("don_vi") or "dong"),
                            "cot_nam": str(item.get("cot_nam") or f"Năm {nam_chinh}"),
                            "ten_bang": str(item.get("ten_bang") or METRIC_DISPLAY_INFO[ma_ct][0]),
                            "trang_pdf": p_num,
                        }
            except Exception:
                pass

    page_summaries = [(p, "\n".join(lines)) for p, lines in sorted(vlm_page_texts.items())]
    return bctc_cells, page_summaries


@dataclass
class TaiLieuDaTai:
    """Hồ sơ đầy đủ của một tài liệu do người dùng tải lên trong phiên làm việc."""

    doc_id: str
    ten_file_goc: str
    tep_pdf_cuc_bo: str
    ma_ck: str
    ten_hien_thi: str
    nam_chinh: int
    tong_so_trang: int
    trang_da_quet: list[int]
    phuong_thuc_trich_xuat: str
    thoi_gian_tai_utc: str
    bctc_cells: dict[tuple[int, str], dict[str, Any]] = field(default_factory=dict)
    trang_van_ban: list[tuple[int, str]] = field(default_factory=list)
    dong_chi_tiet: list[dict[str, Any]] = field(default_factory=list)
    kiem_tra_ke_toan: dict[str, Any] = field(default_factory=dict)
    thoi_gian_xu_ly_ms: float = 0.0

    def danh_sach_nam(self) -> list[int]:
        years = sorted({nam for (nam, _) in self.bctc_cells.keys()})
        return years or [self.nam_chinh]

    def tao_bang_so_lieu_va_nguon(self, ban_du_lieu: str = "v2") -> tuple[pd.DataFrame, pd.DataFrame]:
        """Xuất `(so_lieu_df, nguon_df)` chuẩn hợp đồng `src/tinh_so/`."""
        so_rows: list[dict[str, Any]] = []
        ng_rows: list[dict[str, Any]] = []
        for (nam, ma_ct), rec in sorted(self.bctc_cells.items()):
            val = rec.get("gia_tri_dong")
            if val is None:
                continue
            ma_nguon = f"UP_{self.doc_id}_{self.ma_ck}_{nam}_{ma_ct}"
            trang = max(1, int(rec.get("trang_pdf") or 1))
            so_rows.append({
                "ma": self.ma_ck,
                "nam": int(nam),
                "pham_vi": "hop_nhat",
                "chi_tieu": ma_ct,
                "gia_tri_dong": int(val),
                "ma_nguon": ma_nguon,
            })
            ng_rows.append({
                "ma_nguon": ma_nguon,
                "tai_lieu": f"Tài liệu tải lên: {self.ten_file_goc} ({self.ten_hien_thi})",
                "duong_dan": f"/api/pdf/{self.tep_pdf_cuc_bo}",
                "tep_pdf_cuc_bo": self.tep_pdf_cuc_bo,
                "trang": trang,
                "dong": str(rec.get("ten_dong_goc") or METRIC_DISPLAY_INFO.get(ma_ct, ("", ma_ct, ""))[1]),
                "cot": str(rec.get("cot_nam") or f"Năm {nam}"),
                "don_vi_goc": str(rec.get("don_vi_goc") or "dong"),
            })

        so_cols = ["ma", "nam", "pham_vi", "chi_tieu", "gia_tri_dong", "ma_nguon"]
        ng_cols = ["ma_nguon", "tai_lieu", "duong_dan", "tep_pdf_cuc_bo", "trang", "dong", "cot", "don_vi_goc"]
        so_df = pd.DataFrame(so_rows, columns=so_cols) if so_rows else pd.DataFrame(columns=so_cols)
        ng_df = pd.DataFrame(ng_rows, columns=ng_cols) if ng_rows else pd.DataFrame(columns=ng_cols)
        return so_df, ng_df

    def tom_tat_json(self) -> dict[str, Any]:
        """Dữ liệu JSON gọn gửi về giao diện Web UI để hiển thị & chỉnh sửa Human-in-the-Loop."""
        cells_curr = []
        for ma_ct in ALL_V2_METRICS:
            rec = self.bctc_cells.get((self.nam_chinh, ma_ct))
            cells_curr.append({
                "chi_tieu": ma_ct,
                "ten_chi_tieu": TEN_CHI_TIEU_HIEN_THI.get(ma_ct, ma_ct),
                "ma_so": METRIC_DISPLAY_INFO[ma_ct][2],
                "gia_tri_dong": rec["gia_tri_dong"] if rec else None,
                "gia_tri_ty": round(rec["gia_tri_dong"] / 1e9, 4) if (rec and rec.get("gia_tri_dong") is not None) else None,
                "trang_pdf": rec["trang_pdf"] if rec else 1,
                "ten_dong_goc": rec["ten_dong_goc"] if rec else "",
            })
        so_ky_tu = sum(len(t) for _, t in self.trang_van_ban)
        preview_pages = [
            {"trang": p, "trich_doan": " ".join(t.split())[:260]}
            for p, t in self.trang_van_ban[:8]
            if t and t.strip()
        ]
        return {
            "doc_id": self.doc_id,
            "ten_file_goc": self.ten_file_goc,
            "tep_pdf_cuc_bo": self.tep_pdf_cuc_bo,
            "pdf_url": f"/api/pdf/{self.tep_pdf_cuc_bo}",
            "ma_ck": self.ma_ck,
            "ten_hien_thi": self.ten_hien_thi,
            "nam_chinh": self.nam_chinh,
            "cac_nam_trich_xuat": self.danh_sach_nam(),
            "tong_so_trang": self.tong_so_trang,
            "trang_da_quet": self.trang_da_quet,
            "phuong_thuc_trich_xuat": self.phuong_thuc_trich_xuat,
            "so_chi_tieu_bctc": len(self.bctc_cells),
            "so_chi_tieu_nam_chinh": sum(1 for c in cells_curr if c["gia_tri_dong"] is not None),
            "so_dong_bang_khac": len(self.dong_chi_tiet),
            "so_trang_co_chu": len([1 for _, t in self.trang_van_ban if t.strip()]),
            "tong_ky_tu": so_ky_tu,
            "kiem_tra_ke_toan": self.kiem_tra_ke_toan,
            "chi_tieu_nam_chinh": cells_curr,
            "xem_truoc_trang": preview_pages,
            "thoi_gian_xu_ly_ms": round(self.thoi_gian_xu_ly_ms, 1),
            "goi_y_cau_hoi": self.tao_goi_y_cau_hoi(),
        }

    def tao_goi_y_cau_hoi(self) -> list[str]:
        co_cdkt = all((self.nam_chinh, m) in self.bctc_cells for m in ("tong_tai_san", "no_phai_tra", "von_chu_so_huu"))
        co_lnst = (self.nam_chinh, "loi_nhuan_sau_thue") in self.bctc_cells
        co_dtt = (self.nam_chinh, "doanh_thu_thuan") in self.bctc_cells
        goi_y: list[str] = []
        if co_lnst and co_cdkt:
            goi_y.append(f"Tính ROE và tỷ lệ Nợ/VCSH của {self.ma_ck} năm {self.nam_chinh}.")
            goi_y.append(f"So sánh ROE năm {self.nam_chinh} của {self.ma_ck} với MWG và PNJ.")
        elif co_cdkt:
            goi_y.append(f"Xem tổng tài sản, nợ phải trả và vốn chủ sở hữu của {self.ma_ck} năm {self.nam_chinh}.")
        if co_dtt:
            if (self.nam_chinh - 1, "doanh_thu_thuan") in self.bctc_cells:
                goi_y.append(
                    f"Doanh thu thuần của {self.ma_ck} năm {self.nam_chinh} tăng bao nhiêu phần trăm so với {self.nam_chinh - 1}?"
                )
            else:
                goi_y.append(f"Doanh thu thuần của {self.ma_ck} năm {self.nam_chinh} là bao nhiêu?")
        goi_y.append(f"Tóm tắt nội dung và các con số chính trong tài liệu {self.ten_file_goc} vừa tải lên.")
        return goi_y[:4]


def _xu_ly_csv_tai_len(
    csv_bytes: bytes,
    *,
    doc_id: str,
    safe_name: str,
    pdf_name: str,
    ma_chi_dinh: str | None,
    ten_hien_thi: str | None,
    nam_chi_dinh: int | str | None,
    ma_da_co: set[str] | None,
    t0: float,
) -> TaiLieuDaTai:
    text = csv_bytes.decode("utf-8-sig", errors="replace")
    so_trang = _tao_pdf_dong_hanh_tu_text(text, safe_name, UPLOAD_DIR / pdf_name)
    df = pd.read_csv(io.StringIO(text))
    ma_ck, nam_chinh = tu_dong_nhan_dien_ma_nam(
        safe_name, text[:2000], ma_chi_dinh=ma_chi_dinh, nam_chi_dinh=nam_chi_dinh, ma_da_co=ma_da_co
    )

    bctc_cells: dict[tuple[int, str], dict[str, Any]] = {}
    dong_chi_tiet: list[dict[str, Any]] = []
    cols_lower = {str(c).strip().lower(): c for c in df.columns}

    # Trường hợp CSV theo định dạng chuẩn so_lieu.csv (chi_tieu, gia_tri_dong, [nam], [ma/ma_ck])
    if "chi_tieu" in cols_lower and ("gia_tri_dong" in cols_lower or "gia_tri" in cols_lower):
        c_ct = cols_lower["chi_tieu"]
        c_val = cols_lower.get("gia_tri_dong") or cols_lower["gia_tri"]
        c_nam = cols_lower.get("nam")
        c_ma = cols_lower.get("ma") or cols_lower.get("ma_ck")
        if c_ma and not ma_chi_dinh and len(df) > 0:
            first_ma = str(df[c_ma].dropna().iloc[0]).strip().upper()
            if first_ma:
                ma_ck = re.sub(r"[^A-Z0-9]", "", first_ma)[:10] or ma_ck
        for _, r in df.iterrows():
            ct_raw = str(r.get(c_ct) or "").strip()
            ct = ct_raw if ct_raw in ALL_V2_METRICS else chuan_hoa_chi_tieu(None, ct_raw, None)
            yr = int(r[c_nam]) if (c_nam and pd.notna(r.get(c_nam)) and str(r[c_nam]).strip().isdigit()) else nam_chinh
            val, _ = chuan_hoa_gia_tri_va_dau(str(r.get(c_val) or ""), r.get(c_val), "dong")
            if ct in ALL_V2_METRICS and val is not None:
                bctc_cells[(yr, ct)] = {
                    "ma_chuan": ct,
                    "nam": yr,
                    "ma_so": METRIC_DISPLAY_INFO[ct][2],
                    "ten_dong_goc": ct_raw,
                    "gia_tri_text": str(val),
                    "gia_tri_dong": val,
                    "don_vi_goc": "dong",
                    "cot_nam": f"Năm {yr}",
                    "ten_bang": "Bảng CSV tải lên",
                    "trang_pdf": 1,
                }
    else:
        bctc_cells, dong_chi_tiet = phan_tich_van_ban_thanh_bctc_va_dong([(1, text)], nam_chinh=nam_chinh)

    cdkt_curr = {m: bctc_cells[(nam_chinh, m)] for m in CDKT_METRICS if (nam_chinh, m) in bctc_cells}
    kt_ke_toan = kiem_tra_rang_buoc_ke_toan(cdkt_curr) if cdkt_curr else {"hop_le": False, "identity_ok": False, "delta_dong": None, "loi": []}
    return TaiLieuDaTai(
        doc_id=doc_id,
        ten_file_goc=safe_name,
        tep_pdf_cuc_bo=pdf_name,
        ma_ck=ma_ck,
        ten_hien_thi=(ten_hien_thi or "").strip() or f"{ma_ck} ({safe_name})",
        nam_chinh=nam_chinh,
        tong_so_trang=so_trang,
        trang_da_quet=list(range(1, so_trang + 1)),
        phuong_thuc_trich_xuat="Bảng CSV trực tiếp",
        thoi_gian_tai_utc=datetime.now(timezone.utc).isoformat(),
        bctc_cells=bctc_cells,
        trang_van_ban=[(1, text[:12000])],
        dong_chi_tiet=dong_chi_tiet,
        kiem_tra_ke_toan=kt_ke_toan,
        thoi_gian_xu_ly_ms=(time.perf_counter() - t0) * 1000.0,
    )


def xu_ly_tai_lieu_tai_len(
    file_name: str,
    file_bytes: bytes,
    *,
    ma_chi_dinh: str | None = None,
    ten_hien_thi: str | None = None,
    nam_chi_dinh: int | str | None = None,
    trang_quet: str | None = None,
    uu_tien_phuong_thuc: str = "auto",
    ma_da_co: set[str] | None = None,
    vlm_caller: Callable[..., list[dict[str, Any]]] | None = None,
    ocr_fn: Callable[[Path], list[str]] | None = None,
) -> TaiLieuDaTai:
    """Nạp tệp PDF / Ảnh Scan / CSV / TXT, tự động trích xuất số liệu BCTC + văn bản theo trang."""
    t0 = time.perf_counter()
    if not file_bytes:
        raise ValueError("Tệp tải lên đang rỗng.")
    if len(file_bytes) > MAX_UPLOAD_BYTES:
        raise ValueError(f"Dung lượng tệp vượt giới hạn {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.")

    ext = Path(file_name or "").suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Định dạng '{ext or 'không rõ'}' chưa được hỗ trợ. "
            "Vui lòng tải lên PDF (.pdf), ảnh scan (.png, .jpg, .jpeg, .webp, .tif), .csv hoặc .txt."
        )

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    UPLOAD_RENDER_DIR.mkdir(parents=True, exist_ok=True)

    doc_id = uuid.uuid4().hex[:8]
    safe_name = _lam_sach_ten_file(file_name)
    stem = Path(safe_name).stem
    pdf_name = f"{doc_id}_{stem}.pdf"
    pdf_path = UPLOAD_DIR / pdf_name

    # 1. Xử lý nhánh CSV hoặc TXT
    if ext == ".csv":
        return _xu_ly_csv_tai_len(
            file_bytes,
            doc_id=doc_id,
            safe_name=safe_name,
            pdf_name=pdf_name,
            ma_chi_dinh=ma_chi_dinh,
            ten_hien_thi=ten_hien_thi,
            nam_chi_dinh=nam_chi_dinh,
            ma_da_co=ma_da_co,
            t0=t0,
        )

    if ext in TEXT_EXTENSIONS:
        txt = file_bytes.decode("utf-8-sig", errors="replace")
        so_trang = _tao_pdf_dong_hanh_tu_text(txt, safe_name, pdf_path)
        ma_ck, nam_chinh = tu_dong_nhan_dien_ma_nam(
            safe_name, txt[:2500], ma_chi_dinh=ma_chi_dinh, nam_chi_dinh=nam_chi_dinh, ma_da_co=ma_da_co
        )
        bctc_cells, dong_chi_tiet = phan_tich_van_ban_thanh_bctc_va_dong([(1, txt)], nam_chinh=nam_chinh)
        cdkt_curr = {m: bctc_cells[(nam_chinh, m)] for m in CDKT_METRICS if (nam_chinh, m) in bctc_cells}
        kt_ke_toan = kiem_tra_rang_buoc_ke_toan(cdkt_curr) if cdkt_curr else {"hop_le": False, "identity_ok": False, "delta_dong": None, "loi": []}
        return TaiLieuDaTai(
            doc_id=doc_id,
            ten_file_goc=safe_name,
            tep_pdf_cuc_bo=pdf_name,
            ma_ck=ma_ck,
            ten_hien_thi=(ten_hien_thi or "").strip() or f"{ma_ck} ({safe_name})",
            nam_chinh=nam_chinh,
            tong_so_trang=so_trang,
            trang_da_quet=list(range(1, so_trang + 1)),
            phuong_thuc_trich_xuat="Văn bản trực tiếp",
            thoi_gian_tai_utc=datetime.now(timezone.utc).isoformat(),
            bctc_cells=bctc_cells,
            trang_van_ban=[(1, txt[:15000])],
            dong_chi_tiet=dong_chi_tiet,
            kiem_tra_ke_toan=kt_ke_toan,
            thoi_gian_xu_ly_ms=(time.perf_counter() - t0) * 1000.0,
        )

    # 2. Lưu PDF hoặc chuyển ảnh scan sang PDF đồng hành 1 trang
    if ext in IMAGE_EXTENSIONS:
        raw_img_path = UPLOAD_DIR / f"{doc_id}_{safe_name}"
        raw_img_path.write_bytes(file_bytes)
        _tao_pdf_dong_hanh_tu_anh(raw_img_path, pdf_path)
    else:
        pdf_path.write_bytes(file_bytes)

    import pymupdf

    doc = pymupdf.open(str(pdf_path))
    try:
        tong_so_trang = len(doc)
        if tong_so_trang == 0:
            raise ValueError("Tệp PDF không có trang nào.")

        user_pages = phan_tich_trang_quet(trang_quet, tong_so_trang)
        digital_pages: dict[int, str] = {}
        scanned_candidates: list[int] = []

        max_digital_read = min(tong_so_trang, 80)
        for p in range(1, max_digital_read + 1):
            if user_pages and p not in user_pages:
                continue
            txt = doc[p - 1].get_text("text").strip()
            if len(txt) >= 60:
                digital_pages[p] = txt
            else:
                scanned_candidates.append(p)
    finally:
        doc.close()

    sample_digital = "\n".join(t for _, t in sorted(digital_pages.items())[:3])
    ma_ck, nam_chinh = tu_dong_nhan_dien_ma_nam(
        safe_name,
        sample_digital,
        ma_chi_dinh=ma_chi_dinh,
        nam_chi_dinh=nam_chi_dinh,
        ma_da_co=ma_da_co,
    )

    # Chọn tập trang scan cần xử lý VLM / OCR thông minh để vừa đủ bảng tài chính vừa nhanh khi demo
    api_key, _, _ = _resolve_vlm_config()
    co_vlm = bool(vlm_caller is not None or (api_key and uu_tien_phuong_thuc != "ocr"))

    if user_pages:
        pages_to_scan = [p for p in user_pages if p not in digital_pages]
    else:
        if not scanned_candidates:
            pages_to_scan = []
        elif tong_so_trang <= 8:
            pages_to_scan = scanned_candidates
        elif not digital_pages and tong_so_trang >= 12:
            # BCTC kiểm toán Việt Nam (30-80 trang scan): trang 7-12 luôn chứa CĐKT, BCKQKD, BCLCTT
            limit_end = 13 if co_vlm else 12
            pages_to_scan = [p for p in range(7, min(tong_so_trang, limit_end) + 1) if p in scanned_candidates]
        else:
            max_scan = 10 if co_vlm else 6
            pages_to_scan = scanned_candidates[:max_scan]

    phuong_thuc_parts: list[str] = []
    if digital_pages:
        phuong_thuc_parts.append(f"PDF Text ({len(digital_pages)} trang)")

    vlm_cells: dict[tuple[int, str], dict[str, Any]] = {}
    ocr_or_vlm_texts: dict[int, str] = {}

    if pages_to_scan:
        dpi_render = 200 if co_vlm else 145
        rendered = render_pdf_pages(
            pdf_path,
            pages_to_scan,
            UPLOAD_RENDER_DIR,
            prefix=f"up_{doc_id}",
            dpi=dpi_render,
        )
        da_chay_vlm = False
        if co_vlm and rendered:
            try:
                vlm_cells, vlm_texts = _trich_vlm_cho_trang_scan(
                    rendered,
                    ma_ck=ma_ck,
                    nam_chinh=nam_chinh,
                    vlm_caller=vlm_caller,
                )
                for p_num, p_txt in vlm_texts:
                    ocr_or_vlm_texts[p_num] = p_txt
                phuong_thuc_parts.append(f"Vision LLM + Kiểm định kế toán ({len(rendered)} trang)")
                da_chay_vlm = True
            except Exception:
                da_chay_vlm = False

        if not da_chay_vlm and rendered:
            ocr_runner = ocr_fn or _ocr_anh_thanh_dong
            for p_num, img_p in rendered:
                try:
                    lines = ocr_runner(img_p)
                    ocr_or_vlm_texts[p_num] = "\n".join(lines)
                except Exception as exc:
                    ocr_or_vlm_texts[p_num] = f"[Không thể OCR trang {p_num}: {exc}]"
            phuong_thuc_parts.append(f"Offline OCR ({len(rendered)} trang scan)")

    all_pages_map: dict[int, str] = {}
    for p, t in digital_pages.items():
        all_pages_map[p] = t
    for p, t in ocr_or_vlm_texts.items():
        if p in all_pages_map and t:
            all_pages_map[p] = f"{all_pages_map[p]}\n{t}"
        elif t:
            all_pages_map[p] = t

    ordered_pages = sorted(all_pages_map.items())
    # Nếu tên file chưa có mã/năm rõ ràng mà OCR vừa đọc được văn bản trang đầu, thử cập nhật lại
    if not ma_chi_dinh and ma_ck.startswith("DOC") and ordered_pages:
        joined_sample = "\n".join(t for _, t in ordered_pages[:3])
        ma_auto, nam_auto = tu_dong_nhan_dien_ma_nam(
            safe_name, joined_sample, ma_chi_dinh=None, nam_chi_dinh=nam_chi_dinh, ma_da_co=ma_da_co
        )
        if not ma_auto.startswith("DOC"):
            ma_ck = ma_auto
        if nam_chi_dinh is None:
            nam_chinh = nam_auto

    text_cells, dong_chi_tiet = phan_tich_van_ban_thanh_bctc_va_dong(
        ordered_pages,
        nam_chinh=nam_chinh,
    )

    merged_cells = dict(text_cells)
    # VLM (nếu chạy) có độ chính xác cao hơn trên bảng scan phức tạp nên được ưu tiên ghi đè
    merged_cells.update(vlm_cells)
    for rec in merged_cells.values():
        rec.pop("_priority", None)

    cdkt_curr = {m: merged_cells[(nam_chinh, m)] for m in CDKT_METRICS if (nam_chinh, m) in merged_cells}
    if cdkt_curr:
        kt_ke_toan = kiem_tra_rang_buoc_ke_toan(cdkt_curr)
    else:
        kt_ke_toan = {
            "hop_le": False,
            "identity_ok": False,
            "delta_dong": None,
            "sign_ok": True,
            "loi": [],
        }

    trang_da_xu_ly = sorted(set(digital_pages.keys()) | set(pages_to_scan))
    return TaiLieuDaTai(
        doc_id=doc_id,
        ten_file_goc=safe_name,
        tep_pdf_cuc_bo=pdf_name,
        ma_ck=ma_ck,
        ten_hien_thi=(ten_hien_thi or "").strip() or f"{ma_ck} ({safe_name})",
        nam_chinh=nam_chinh,
        tong_so_trang=tong_so_trang,
        trang_da_quet=trang_da_xu_ly,
        phuong_thuc_trich_xuat=" + ".join(phuong_thuc_parts) or "PDF trực tiếp",
        thoi_gian_tai_utc=datetime.now(timezone.utc).isoformat(),
        bctc_cells=merged_cells,
        trang_van_ban=ordered_pages,
        dong_chi_tiet=dong_chi_tiet,
        kiem_tra_ke_toan=kt_ke_toan,
        thoi_gian_xu_ly_ms=(time.perf_counter() - t0) * 1000.0,
    )


def cap_nhat_tai_lieu_da_tai(
    tai_lieu: TaiLieuDaTai,
    *,
    ma_ck_moi: str | None = None,
    ten_hien_thi_moi: str | None = None,
    nam_chinh_moi: int | str | None = None,
    chi_tieu_cap_nhat: dict[str, Any] | None = None,
    don_vi_nhap: str = "dong",
) -> TaiLieuDaTai:
    """Cho phép người dùng chỉnh sửa/xác nhận lại Mã, Năm và 8 chỉ tiêu BCTC sau khi trích xuất."""
    old_nam = tai_lieu.nam_chinh
    if ma_ck_moi and str(ma_ck_moi).strip():
        clean_ma = re.sub(r"[^A-Za-z0-9]", "", str(ma_ck_moi).strip().upper())[:10]
        if clean_ma:
            tai_lieu.ma_ck = clean_ma
    if ten_hien_thi_moi and str(ten_hien_thi_moi).strip():
        tai_lieu.ten_hien_thi = str(ten_hien_thi_moi).strip()
    if nam_chinh_moi is not None and str(nam_chinh_moi).strip().isdigit():
        yr = int(str(nam_chinh_moi).strip())
        if 1990 <= yr <= 2100 and yr != old_nam:
            new_cells: dict[tuple[int, str], dict[str, Any]] = {}
            for (y, ct), rec in tai_lieu.bctc_cells.items():
                ny = yr if y == old_nam else y
                rec["nam"] = ny
                new_cells[(ny, ct)] = rec
            tai_lieu.bctc_cells = new_cells
            tai_lieu.nam_chinh = yr

    if isinstance(chi_tieu_cap_nhat, dict):
        for ct, raw_val in chi_tieu_cap_nhat.items():
            if ct not in ALL_V2_METRICS:
                continue
            if raw_val is None or str(raw_val).strip() == "":
                tai_lieu.bctc_cells.pop((tai_lieu.nam_chinh, ct), None)
                continue
            trang_cu = tai_lieu.bctc_cells.get((tai_lieu.nam_chinh, ct), {}).get("trang_pdf", 1)
            if isinstance(raw_val, dict):
                val_in = raw_val.get("gia_tri")
                trang_cu = int(raw_val.get("trang_pdf") or trang_cu or 1)
                dv = str(raw_val.get("don_vi") or don_vi_nhap)
            else:
                val_in = raw_val
                dv = don_vi_nhap
            val_dong, _ = chuan_hoa_gia_tri_va_dau(str(val_in), val_in, don_vi=dv)
            if val_dong is None:
                continue
            tai_lieu.bctc_cells[(tai_lieu.nam_chinh, ct)] = {
                "ma_chuan": ct,
                "nam": tai_lieu.nam_chinh,
                "ma_so": METRIC_DISPLAY_INFO[ct][2],
                "ten_dong_goc": tai_lieu.bctc_cells.get((tai_lieu.nam_chinh, ct), {}).get(
                    "ten_dong_goc", METRIC_DISPLAY_INFO[ct][1]
                ),
                "gia_tri_text": str(val_in),
                "gia_tri_dong": val_dong,
                "don_vi_goc": "dong",
                "cot_nam": f"Năm {tai_lieu.nam_chinh} (Đã xác nhận)",
                "ten_bang": METRIC_DISPLAY_INFO[ct][0],
                "trang_pdf": max(1, trang_cu),
            }

    cdkt_curr = {
        m: tai_lieu.bctc_cells[(tai_lieu.nam_chinh, m)]
        for m in CDKT_METRICS
        if (tai_lieu.nam_chinh, m) in tai_lieu.bctc_cells
    }
    tai_lieu.kiem_tra_ke_toan = (
        kiem_tra_rang_buoc_ke_toan(cdkt_curr)
        if cdkt_curr
        else {"hop_le": False, "identity_ok": False, "delta_dong": None, "sign_ok": True, "loi": []}
    )
    return tai_lieu


# ==============================================================================
# CẦU NỐI HỎI ĐÁP THỐNG NHẤT CHO TÀI LIỆU TẢI LÊN (BCTC + TÀI LIỆU BẤT KỲ)
# ==============================================================================


def chuan_hoa_cau_hoi_tai_lieu(
    cau_hoi: str,
    tai_lieu_list: list[TaiLieuDaTai],
) -> tuple[str, TaiLieuDaTai | None, bool]:
    """Ánh xạ các cụm như `'tài liệu vừa tải'`, `'file này'` hoặc tên riêng của tài liệu về đúng `ma_ck`.

    Trả về `(cau_hoi_da_anh_xa, tai_lieu_lien_quan, co_nhac_truc_tiep_tai_lieu)`.
    """
    if not tai_lieu_list:
        return cau_hoi, None, False

    doc_moi_nhat = tai_lieu_list[-1]
    q_out = cau_hoi
    nhac_tai_lieu = False

    for cum in sorted(_ALIAS_TAI_LIEU_MOI, key=len, reverse=True):
        pat = re.compile(re.escape(cum), flags=re.IGNORECASE)
        if pat.search(q_out):
            q_out = pat.sub(doc_moi_nhat.ma_ck, q_out)
            nhac_tai_lieu = True

    target_doc: TaiLieuDaTai | None = doc_moi_nhat if nhac_tai_lieu else None
    for doc in reversed(tai_lieu_list):
        if re.search(r"\b" + re.escape(doc.ma_ck) + r"\b", q_out, flags=re.IGNORECASE):
            target_doc = doc
            break
        # Khớp tên file gốc hoặc tên hiển thị tùy chỉnh
        ten_sach = re.sub(r"\s*\([^)]*\)\s*$", "", doc.ten_hien_thi).strip()
        for alias in (doc.ten_file_goc, Path(doc.ten_file_goc).stem, ten_sach):
            if alias and len(alias) >= 4 and alias.upper() != doc.ma_ck:
                pat_a = re.compile(re.escape(alias), flags=re.IGNORECASE)
                if pat_a.search(q_out):
                    q_out = pat_a.sub(doc.ma_ck, q_out)
                    target_doc = doc
                    nhac_tai_lieu = True

    # Nếu người dùng hỏi trực tiếp về tài liệu tải lên mà không ghi năm và tài liệu có 1 năm chính -> bổ sung năm
    if (nhac_tai_lieu or (target_doc and len(tai_lieu_list) == 1)) and target_doc is not None:
        if not re.search(r"\b(?:19|20)\d{2}\b", q_out) and target_doc.bctc_cells:
            q_out = f"{q_out.rstrip('?.! ')} năm {target_doc.nam_chinh}?"

    return q_out, target_doc, nhac_tai_lieu


def _thay_ma_trong_ast_code(pandas_code: str, placeholder_map: dict[str, str]) -> str:
    """Đổi mã placeholder (vd. `DGW` -> `VNM`) an toàn trên hằng chuỗi trong mã Pandas."""
    out = pandas_code
    for ph, real_ma in placeholder_map.items():
        out = re.sub(rf"(['\"]){re.escape(ph)}\1", rf"\g<1>{real_ma}\g<1>", out)
    return out


def sinh_pandas_du_phong_offline(
    cau_hoi_goc: str,
    cau_hoi_viet_lai: str,
    *,
    ma_chon: list[str],
    nam_hop_le: list[int],
) -> dict[str, Any] | None:
    """Bộ tổng hợp `def solve(df):` xác định (offline fallback) khi máy demo không bật cả Ollama lẫn Cloud API.

    Thực thi 100% qua `thuc_thi_sandbox` 3 lớp của `src/tinh_so/sandbox_pandas.py`.
    """
    q_norm = _bo_dau(cau_hoi_viet_lai)
    years = [int(y) for y in dict.fromkeys(re.findall(r"\b(20\d{2})\b", q_norm))]
    if not years and nam_hop_le:
        years = [max(nam_hop_le)]
    if not ma_chon or not years:
        return None

    don_vi = "ty_dong"
    if re.search(r"\btrieu\s*(?:dong|vnd)?\b", q_norm):
        don_vi = "trieu_dong"
    elif re.search(r"\btheo\s+dong\b|\bdon\s+vi\s+dong\b", q_norm):
        don_vi = "dong"

    # Phát hiện các tỷ số tài chính v2 và chỉ tiêu gốc được yêu cầu
    derived_specs: list[tuple[str, str, str, float, str]] = []
    # (col_out, tu_so, mau_so, factor, trigger)
    ratio_defs = [
        ("roe_pct", "loi_nhuan_sau_thue", "von_chu_so_huu", 100.0, r"\broe\b|sinh loi tren von chu"),
        ("roa_pct", "loi_nhuan_sau_thue", "tong_tai_san", 100.0, r"\broa\b|sinh loi tren tai san"),
        ("no_tren_vcsh_lan", "no_phai_tra", "von_chu_so_huu", 1.0, r"no\s*/\s*vcsh|no tren vcsh|no tren von chu|\bd/e\b|don bay"),
        ("no_tren_tai_san_pct", "no_phai_tra", "tong_tai_san", 100.0, r"no\s*/\s*tts|no tren tong tai san|no tren tai san"),
        ("bien_lai_gop_pct", "loi_nhuan_gop", "doanh_thu_thuan", 100.0, r"bien lai gop|bien loi nhuan gop|ty le lai gop|gross margin"),
        ("bien_rong_pct", "loi_nhuan_sau_thue", "doanh_thu_thuan", 100.0, r"bien rong|bien lnst|bien loi nhuan rong|bien loi nhuan sau thue|net margin"),
        ("ty_trong_ton_kho_pct", "hang_ton_kho", "tong_tai_san", 100.0, r"ty trong ton kho|ton kho\s*/\s*tts|ton kho tren tong tai san|hang ton kho chiếm"),
        ("vong_quay_ton_kho_lan", "doanh_thu_thuan", "hang_ton_kho", 1.0, r"vong quay ton kho|vong quay hang ton kho"),
        ("cfo_tren_lnst_lan", "tien_thuan_hdkd", "loi_nhuan_sau_thue", 1.0, r"cfo\s*/\s*lnst|cfo tren lnst|chat luong loi nhuan"),
    ]
    needed_metrics: list[str] = []
    for col_out, num_m, den_m, factor, pat in ratio_defs:
        if re.search(pat, q_norm):
            derived_specs.append((col_out, num_m, den_m, factor, pat))
            for m in (num_m, den_m):
                if m not in needed_metrics:
                    needed_metrics.append(m)

    metric_patterns = [
        ("doanh_thu_thuan", r"doanh thu|dtt|net revenue"),
        ("loi_nhuan_gop", r"loi nhuan gop|lai gop|\blng\b|gross profit"),
        ("loi_nhuan_sau_thue", r"loi nhuan sau thue|lai sau thue|lai rong|\blnst\b|net income"),
        ("tien_thuan_hdkd", r"tien thuan|tien kinh doanh|dong tien|hdkd|\bcfo\b|cash flow"),
        ("tong_tai_san", r"tong tai san|tong cong tai san|\btts\b|total assets"),
        ("no_phai_tra", r"no phai tra|tong no|liabilities"),
        ("von_chu_so_huu", r"von chu so huu|von chu|\bvcsh\b|equity"),
        ("hang_ton_kho", r"hang ton kho|ton kho|\bhtk\b|inventory"),
    ]
    raw_requested: list[str] = []
    for m_key, pat in metric_patterns:
        if re.search(pat, q_norm):
            if m_key not in needed_metrics:
                needed_metrics.append(m_key)
            if not derived_specs:
                raw_requested.append(m_key)

    if not needed_metrics:
        return None

    ma_lit = repr(list(ma_chon))
    nam_lit = repr(list(years))
    ct_lit = repr(list(needed_metrics))

    lines = [
        "def solve(df):",
        f"    sub = df[(df['ma'].isin({ma_lit})) & (df['nam'].isin({nam_lit})) & (df['chi_tieu'].isin({ct_lit}))]",
        "    if sub.empty:",
        "        return pd.DataFrame()",
        "    piv = sub.pivot(index=['ma', 'nam'], columns='chi_tieu', values='gia_tri_dong').reset_index()",
    ]
    out_cols = ["ma", "nam"]
    rename_map: dict[str, str] = {}
    for m in (raw_requested or needed_metrics):
        lines.append(f"    if {m!r} not in piv.columns:")
        lines.append(f"        piv[{m!r}] = np.nan")
        rename_map[m] = f"{m}_dong"
        out_cols.append(f"{m}_dong")

    for col_out, num_m, den_m, factor, _ in derived_specs:
        lines.append(
            f"    piv[{col_out!r}] = piv.apply(lambda r: (r[{num_m!r}] / r[{den_m!r}] * {factor}) "
            f"if pd.notna(r.get({num_m!r})) and pd.notna(r.get({den_m!r})) and r[{den_m!r}] > 0 else None, axis=1)"
        )
        out_cols.append(col_out)

    lines.append(f"    piv = piv.rename(columns={rename_map!r})")

    sort_col = derived_specs[0][0] if derived_specs else f"{(raw_requested or needed_metrics)[0]}_dong"
    asc = bool(re.search(r"thap nhat|nho nhat|tang dan|thap den cao", q_norm))
    top_m = re.search(r"\btop\s*(\d+)\b", q_norm)
    want_rank = bool(top_m or re.search(r"xep hang|xep theo|cao nhat|thap nhat|lon nhat|nho nhat", q_norm))

    if want_rank and len(ma_chon) >= 2:
        lines.append(f"    piv = piv.dropna(subset=[{sort_col!r}]).copy()")
        lines.append(f"    if not piv.empty:")
        lines.append(f"        piv['hang'] = piv[{sort_col!r}].rank(method='min', ascending={asc}).astype(int)")
        lines.append("        piv = piv.sort_values(['hang', 'ma']).reset_index(drop=True)")
        if top_m:
            k = max(1, int(top_m.group(1)))
            lines.append(f"        piv = piv[piv['hang'] <= {k}].reset_index(drop=True)")
        out_cols = ["hang"] + out_cols
    else:
        lines.append("    piv = piv.sort_values(['ma', 'nam']).reset_index(drop=True)")

    lines.append(f"    cols = [c for c in {out_cols!r} if c in piv.columns]")
    lines.append("    return piv[cols]")

    return {
        "phien_ban_mau": PHIEN_BAN_NLP_V2,
        "che_do": "hybrid",
        "cau_hoi_goc": cau_hoi_goc,
        "cau_hoi_viet_lai": cau_hoi_viet_lai,
        "trang_thai": "san_sang",
        "truong_can_lam_ro": [],
        "thong_diep": None,
        "don_vi_hien_thi": don_vi,
        "pham_vi_su_dung": {
            "ma": list(ma_chon),
            "nam": list(years),
            "chi_tieu": list(needed_metrics),
        },
        "pandas_code": "\n".join(lines),
        "yeu_cau": None,
    }


def tao_bo_dinh_tuyen_ho_tro_tai_lieu(
    base_router_fn: Callable[..., dict[str, Any]],
    *,
    nam_hop_le: list[int],
) -> Callable[..., dict[str, Any]]:
    """Bọc `dinh_tuyen` để:
    1. Tương thích `qlora_local` (`vnfin-3b`) với các mã mới tải lên ngoài 4 mã huấn luyện (`MWG, FRT, PNJ, DGW`).
    2. Tự động fallback sang bộ tổng hợp Pandas AST an toàn khi máy demo chạy offline không có cả Ollama lẫn API key.
    """
    canonical_4 = list(MA_MAC_DINH_GOC)

    def _wrapped(
        cau_hoi: str,
        ma_dang_chon: list[str] | None = None,
        lich_su: list[dict[str, Any]] | None = None,
        yeu_cau_truoc: dict[str, Any] | None = None,
        bat_dau_lai: bool = False,
        che_do: str = "hybrid",
        ma_hop_le: list[str] | tuple[str, ...] = MA_MAC_DINH_GOC,
    ) -> dict[str, Any]:
        ma_chon = [str(m).strip().upper() for m in (ma_dang_chon or []) if str(m).strip()]
        custom_tickers = [
            m for m in ma_hop_le
            if m.upper() not in canonical_4
            and re.search(r"\b" + re.escape(m) + r"\b", cau_hoi, flags=re.IGNORECASE)
        ]

        # Ánh xạ mã mới sang mã canonical còn trống khi gọi QLoRA 3B để tránh 3B từ chối nhầm mã ngoài tập train
        placeholder_to_real: dict[str, str] = {}
        q_router = cau_hoi
        ma_chon_router = list(ma_chon)
        used_canonical = {
            c for c in canonical_4
            if re.search(r"\b" + re.escape(c) + r"\b", cau_hoi, flags=re.IGNORECASE) or c in ma_chon
        }
        free_canonical = [c for c in reversed(canonical_4) if c not in used_canonical]

        if custom_tickers and che_do in {"qlora_local", "hybrid"} and len(custom_tickers) <= len(free_canonical):
            for real_ma, ph_ma in zip(custom_tickers, free_canonical):
                placeholder_to_real[ph_ma] = real_ma
                q_router = re.sub(r"\b" + re.escape(real_ma) + r"\b", ph_ma, q_router, flags=re.IGNORECASE)
                ma_chon_router = [ph_ma if x == real_ma else x for x in ma_chon_router]

        try:
            extra_kw: dict[str, Any] = {}
            import inspect
            sig_params = inspect.signature(base_router_fn).parameters
            if "nam_hop_le" in sig_params and nam_hop_le:
                extra_kw["nam_hop_le"] = tuple(int(y) for y in nam_hop_le)
            res = base_router_fn(
                cau_hoi=q_router,
                ma_dang_chon=ma_chon_router,
                lich_su=lich_su,
                yeu_cau_truoc=yeu_cau_truoc,
                bat_dau_lai=bat_dau_lai,
                che_do=che_do,
                ma_hop_le=tuple(dict.fromkeys(list(ma_hop_le) + canonical_4)),
                **extra_kw,
            )
        except RuntimeError as err:
            # Khi chế độ `hybrid` chạy trên máy chưa bật Ollama và chưa điền GEMINI_API_KEY/OPENAI_API_KEY
            if che_do == "hybrid":
                mentioned = [
                    m.upper() for m in ma_hop_le
                    if re.search(r"\b" + re.escape(m) + r"\b", cau_hoi, flags=re.IGNORECASE)
                ]
                fb = sinh_pandas_du_phong_offline(
                    cau_hoi,
                    cau_hoi,
                    ma_chon=mentioned or ma_chon or list(ma_hop_le),
                    nam_hop_le=nam_hop_le,
                )
                if fb is not None:
                    return fb
            raise err

        if placeholder_to_real:
            res["cau_hoi_goc"] = cau_hoi
            viet_lai = str(res.get("cau_hoi_viet_lai") or cau_hoi)
            for ph_ma, real_ma in placeholder_to_real.items():
                viet_lai = re.sub(r"\b" + re.escape(ph_ma) + r"\b", real_ma, viet_lai)
            res["cau_hoi_viet_lai"] = viet_lai
            if isinstance(res.get("pandas_code"), str):
                res["pandas_code"] = _thay_ma_trong_ast_code(res["pandas_code"], placeholder_to_real)
            if isinstance(res.get("pham_vi_su_dung"), dict):
                res["pham_vi_su_dung"]["ma"] = [
                    placeholder_to_real.get(m, m) for m in (res["pham_vi_su_dung"].get("ma") or [])
                ]
            if isinstance(res.get("yeu_cau"), dict) and isinstance(res["yeu_cau"].get("ma"), list):
                res["yeu_cau"]["ma"] = [
                    placeholder_to_real.get(m, m) for m in res["yeu_cau"]["ma"]
                ]
        return res

    return _wrapped


def la_cau_hoi_noi_dung_tai_lieu(cau_hoi: str) -> bool:
    norm = _bo_dau(cau_hoi)
    return any(k in norm for k in _TU_KHOA_HOI_NOI_DUNG_TAI_LIEU)


def _diem_khop_doan_van(cau_hoi: str, doan_van: str) -> float:
    q_tokens = [t for t in re.findall(r"[a-z0-9]+", _bo_dau(cau_hoi)) if len(t) >= 2]
    if not q_tokens:
        return 0.0
    d_norm = _bo_dau(doan_van)
    d_tokens = set(re.findall(r"[a-z0-9]+", d_norm))
    stop = {"cua", "nam", "trong", "cho", "xem", "bao", "nhieu", "la", "gi", "nao", "tai", "lieu", "file", "vua"}
    q_core = [t for t in q_tokens if t not in stop] or q_tokens
    hits = sum(1.0 for t in q_core if t in d_tokens)
    phrase_bonus = 0.5 if " ".join(q_core[:3]) in d_norm and len(q_core) >= 2 else 0.0
    return (hits / len(q_core)) + phrase_bonus


def tra_loi_tren_tai_lieu_bat_ky(
    cau_hoi: str,
    tai_lieu_list: list[TaiLieuDaTai],
    *,
    ban_du_lieu: str,
    lich_su: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """Hỏi đáp có căn cứ (Grounded Document QA) cho tài liệu PDF/Scan bất kỳ kèm truy vết trang PDF."""
    t0 = time.perf_counter()
    if not tai_lieu_list:
        return None

    # Thu thập các đoạn bằng chứng (dòng bảng + đoạn trang) từ các tài liệu đang xét
    ung_vien: list[dict[str, Any]] = []
    m_trang = re.search(r"\btrang\s*(\d+)\b", _bo_dau(cau_hoi))
    trang_hoi_cu_the = int(m_trang.group(1)) if m_trang else None

    for doc in tai_lieu_list:
        for dong in doc.dong_chi_tiet:
            score = _diem_khop_doan_van(cau_hoi, dong["ten_dong"])
            if trang_hoi_cu_the and dong["trang"] == trang_hoi_cu_the:
                score += 1.5
            ung_vien.append({
                "loai": "dong_so",
                "score": score,
                "doc": doc,
                "trang": dong["trang"],
                "muc": dong["ten_dong"],
                "gia_tri_text": dong["gia_tri_text"],
                "gia_tri_dong": dong["gia_tri_dong"],
                "ten_bang": dong["ten_bang"],
            })
        for p_num, p_text in doc.trang_van_ban:
            if not p_text.strip():
                continue
            # Tách đoạn 350 ký tự
            paragraphs = [seg.strip() for seg in re.split(r"\n{2,}", p_text) if seg.strip()]
            if not paragraphs:
                paragraphs = [p_text.strip()]
            for seg in paragraphs[:25]:
                snippet = " ".join(seg.split())[:360]
                score = _diem_khop_doan_van(cau_hoi, snippet)
                if trang_hoi_cu_the and p_num == trang_hoi_cu_the:
                    score += 1.5
                ung_vien.append({
                    "loai": "doan_van",
                    "score": score,
                    "doc": doc,
                    "trang": p_num,
                    "muc": snippet,
                    "gia_tri_text": "Văn bản trích xuất",
                    "gia_tri_dong": 0,
                    "ten_bang": f"Nội dung trang {p_num}",
                })

    if not ung_vien:
        return None

    ung_vien.sort(key=lambda x: (x["score"], x["loai"] == "dong_so"), reverse=True)
    la_tom_tat = any(k in _bo_dau(cau_hoi) for k in ("tom tat", "noi dung chinh", "noi ve", "thong tin gi", "liet ke"))
    if ung_vien[0]["score"] < 0.20 and not la_tom_tat and trang_hoi_cu_the is None:
        # Nếu là tài liệu tổng quát (không phải BCTC 8 chỉ tiêu), vẫn lấy top đoạn đầu để tóm tắt có căn cứ
        if any(len(d.bctc_cells) >= 3 for d in tai_lieu_list):
            return None

    top_items = ung_vien[:6]
    bang: list[dict[str, Any]] = []
    so_lieu_da_dung: list[dict[str, Any]] = []
    nguon: list[dict[str, Any]] = []
    seen_nguon: set[str] = set()

    context_lines: list[str] = []
    for idx, item in enumerate(top_items, start=1):
        doc: TaiLieuDaTai = item["doc"]
        trang = int(item["trang"])
        ma_nguon = f"DOCQA_{doc.doc_id}_P{trang}_{idx}"
        context_lines.append(
            f"[{doc.ma_ck} - {doc.ten_file_goc} - Trang {trang}] {item['muc']} "
            + (f"| Giá trị: {item['gia_tri_text']}" if item["loai"] == "dong_so" else "")
        )
        row_bang: dict[str, Any] = {
            "ma": doc.ma_ck,
            "trang_pdf": f"Trang {trang}",
            "noi_dung_trich_xuat": item["muc"][:180],
        }
        if item["loai"] == "dong_so":
            row_bang["gia_tri_goc"] = item["gia_tri_text"]
            row_bang["gia_tri_dong"] = item["gia_tri_dong"]
        else:
            row_bang["gia_tri_goc"] = f"Đoạn văn trang {trang}"
        bang.append(row_bang)

        if ma_nguon not in seen_nguon:
            seen_nguon.add(ma_nguon)
            so_lieu_da_dung.append({
                "ma": doc.ma_ck,
                "nam": doc.nam_chinh,
                "pham_vi": "hop_nhat",
                "chi_tieu": item["muc"][:64],
                "gia_tri_dong": int(item["gia_tri_dong"] or 0),
                "ma_nguon": ma_nguon,
            })
            nguon.append({
                "ma_nguon": ma_nguon,
                "tai_lieu": f"Tài liệu tải lên: {doc.ten_file_goc}",
                "duong_dan": f"/api/pdf/{doc.tep_pdf_cuc_bo}",
                "tep_pdf_cuc_bo": doc.tep_pdf_cuc_bo,
                "trang": trang,
                "dong": item["muc"][:140],
                "cot": item["gia_tri_text"][:60],
                "don_vi_goc": "dong",
            })

    # Tổng hợp câu kết luận có căn cứ (ưu tiên LLM/Ollama với temperature=0.0 nếu sẵn sàng, fallback trích xuất thuần)
    ket_luan = ""
    che_do_thuc_te = "doc_grounded_extractive"
    sys_prompt = (
        "Bạn là trợ lý phân tích tài liệu tiếng Việt trung thực tuyệt đối (0% Hallucination).\n"
        "CHỈ dựa vào các đoạn trích xuất từ tài liệu dưới đây để trả lời ngắn gọn, rõ ràng (2-4 câu) bằng tiếng Việt, "
        "luôn ghi rõ `(Trang X)` sau thông tin trích dẫn. Tuyệt đối không bịa thêm số liệu ngoài ngữ cảnh."
    )
    usr_prompt = (
        f"Câu hỏi: {cau_hoi}\n"
        f"Lịch sử gần nhất: {json.dumps((lich_su or [])[-2:], ensure_ascii=False)}\n\n"
        "Đoạn trích từ tài liệu đã tải lên:\n" + "\n".join(context_lines)
    )
    try:
        if os.getenv("GEMINI_API_KEY") or os.getenv("OPENAI_API_KEY"):
            raw_ans = goi_llm_api(sys_prompt, usr_prompt, temperature=0.0, timeout=25.0)
            try:
                parsed = json.loads(raw_ans)
                if isinstance(parsed, dict):
                    raw_ans = str(parsed.get("tra_loi") or parsed.get("ket_luan") or parsed.get("answer") or next(iter(parsed.values()), ""))
            except Exception:
                pass
            ket_luan = " ".join(str(raw_ans).strip().split())
            if ket_luan:
                che_do_thuc_te = "llm_api"
        elif kiem_tra_ollama_san_sang(timeout=1.5):
            raw_ans = goi_ollama_chat(
                [{"role": "system", "content": sys_prompt}, {"role": "user", "content": usr_prompt}],
                timeout=25.0,
            )
            try:
                parsed = json.loads(raw_ans)
                if isinstance(parsed, dict):
                    raw_ans = str(parsed.get("tra_loi") or parsed.get("ket_luan") or parsed.get("thong_diep") or "")
            except Exception:
                pass
            ket_luan = " ".join(str(raw_ans).strip().split())
            if ket_luan:
                che_do_thuc_te = "qlora_local"
    except Exception:
        ket_luan = ""

    if not ket_luan:
        top0 = top_items[0]
        doc0: TaiLieuDaTai = top0["doc"]
        if top0["loai"] == "dong_so":
            ket_luan = (
                f"Kết luận từ tài liệu {doc0.ten_file_goc} (Trang {top0['trang']}): "
                f"{top0['muc']} ghi nhận giá trị {top0['gia_tri_text']}."
            )
        else:
            ket_luan = (
                f"Kết luận từ tài liệu {doc0.ten_file_goc} (Trang {top0['trang']}): "
                f"{top0['muc'][:240]}"
            )
    elif not ket_luan.lower().startswith("kết luận"):
        ket_luan = f"Kết luận: {ket_luan}"

    cac_ma_doc = list(dict.fromkeys(d.ma_ck for d in tai_lieu_list))
    cac_nam_doc = list(dict.fromkeys(d.nam_chinh for d in tai_lieu_list))
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    hieu_cau = {
        "phien_ban_mau": PHIEN_BAN_NLP_V2,
        "che_do": che_do_thuc_te,
        "cau_hoi_goc": cau_hoi,
        "cau_hoi_viet_lai": cau_hoi,
        "trang_thai": "san_sang",
        "truong_can_lam_ro": [],
        "thong_diep": None,
        "don_vi_hien_thi": "ty_dong",
        "pham_vi_su_dung": {"ma": cac_ma_doc, "nam": cac_nam_doc, "chi_tieu": []},
        "pandas_code": None,
        "yeu_cau": None,
    }
    ket_qua = {
        "trang_thai": "tra_loi",
        "thong_bao": "Đối chiếu trực tiếp từ nội dung & trang gốc của tài liệu đã tải lên.",
        "ket_luan_ngan": ket_luan,
        "yeu_cau": {
            "phep_tinh": "text_to_pandas",
            "cac_ma": cac_ma_doc,
            "nam": cac_nam_doc[0] if cac_nam_doc else None,
            "don_vi_hien_thi": "ty_dong",
            "pham_vi_su_dung": {"ma": cac_ma_doc, "nam": cac_nam_doc, "chi_tieu": []},
        },
        "ban_du_lieu": ban_du_lieu,
        "thoi_diem_utc": datetime.now(timezone.utc).isoformat(),
        "bang": bang,
        "cac_ma_da_kiem": cac_ma_doc,
        "thieu_du_lieu": [],
        "khong_du_dieu_kien": [],
        "do_phu": {"du": len(cac_ma_doc), "tong": len(cac_ma_doc)},
        "so_lieu_da_dung": so_lieu_da_dung,
        "nguon": nguon,
        "buoc_tinh": [
            {
                "phep_tinh": "document_grounded_qa",
                "cong_thuc": "Truy xuất đoạn văn & dòng bảng theo điểm khớp ngữ cảnh kèm đối chiếu trang PDF gốc.",
            }
        ],
        "don_vi": {"tien": "VND", "ty_le": "phan_tram", "chenh_ty_le": "diem_phan_tram"},
        "che_do_nlp": che_do_thuc_te,
        "cau_hoi_viet_lai": cau_hoi,
        "pandas_code": None,
        "so_vong_sua": 0,
        "thoi_gian_ms": elapsed_ms,
    }
    return {"hieu_cau": hieu_cau, "ket_qua": ket_qua}
