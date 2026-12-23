"""Document-AI Pipeline: Trích xuất BCTC PDF ảnh scan (0 ký tự text) bằng VLM + Accounting Constraint Re-prompting.

Sở hữu độc quyền: Trịnh Minh Đức (24022298) — nhánh `duc/docai-qlora`.
Tham chiếu thiết kế: `docs/trinh-minh-duc.md` & `docs/ke_hoach_cong_viec_7_ngay_chi_tiet.md` (Mục 4.1).

Chức năng chính:
1. Render các trang bảng tài chính (CĐKT trang 6–8, tùy chọn BCKQKD/BCLCTT) ở `dpi=200` sang PNG (`data/tmp_pages/`).
2. Gọi `google.genai` (`gemini-2.5-flash`, `temperature=0.0`, `response_mime_type="application/json"`) trích bảng có cấu trúc.
3. Chuẩn hóa tên dòng kế toán (EY / PwC / KPMG) về 8 `ma_chuan` qua Mã số Thông tư 200 + cosine similarity (`intfloat/multilingual-e5-small`).
4. Vòng kiểm chứng ràng buộc kế toán (tối đa 1 vòng re-prompt):
   - `tong_tai_san == no_phai_tra + von_chu_so_huu` (chính xác từng đồng)
   - `doanh_thu_thuan >= 0` và `tong_tai_san > 0`
   - `gia_tri_text` có ngoặc đơn `(...)` => `gia_tri_so < 0`
5. Xuất bản nháp `data/v2/so_lieu_draft.csv`, `data/v2/nguon_draft.csv` giao Hưng đối chiếu tay 100%.
6. Đánh giá Ablation VLM Zero-shot vs VLM + Constraint Re-prompt ghi ra `data/vlm_extraction_eval.csv`.

Cách chạy từ thư mục gốc dự án:
    # Bước 1 (chạy được ngay không cần API key): Render 12 bộ PNG trang CĐKT vào data/tmp_pages/
    python -m src.doc_ai.extract_bctc --render-only

    # Bước 2 (cần GEMINI_API_KEY trong .env hoặc môi trường): Chạy VLM trích xuất & xuất *_draft.csv
    python -m src.doc_ai.extract_bctc --extract

    # Bước 3 (sau khi Hưng chốt data/v2/so_lieu.csv ở Ngày 2): Chấm Ablation xuất data/vlm_extraction_eval.csv
    python -m src.doc_ai.extract_bctc --eval-ablation
"""

from __future__ import annotations

import argparse
import base64
import csv
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import time
from typing import Any, Callable
import unicodedata
import urllib.error
import urllib.request

import numpy as np
import pandas as pd

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None


ROOT_DIR = Path(__file__).resolve().parents[2]
DEFAULT_PDF_DIR = ROOT_DIR / "data" / "BCTC_raw_pdf"
DEFAULT_TMP_PAGES_DIR = ROOT_DIR / "data" / "tmp_pages"
DEFAULT_DANH_MUC = ROOT_DIR / "data" / "danh_muc.csv"
DEFAULT_V1_DIR = ROOT_DIR / "data" / "v1"
DEFAULT_V2_DIR = ROOT_DIR / "data" / "v2"
DEFAULT_RUNS_LOG = DEFAULT_TMP_PAGES_DIR / "vlm_extraction_runs.json"
DEFAULT_EVAL_CSV = ROOT_DIR / "data" / "vlm_extraction_eval.csv"

DEFAULT_VLM_MODEL = "gemini-2.5-flash"
EMBEDDING_MODEL_NAME = "intfloat/multilingual-e5-small"

CDKT_METRICS = ("tong_tai_san", "no_phai_tra", "von_chu_so_huu", "hang_ton_kho")
V1_METRICS = ("doanh_thu_thuan", "loi_nhuan_gop", "loi_nhuan_sau_thue", "tien_thuan_hdkd")
ALL_V2_METRICS = V1_METRICS + CDKT_METRICS

# Ánh xạ mã số Thông tư 200 theo loại báo cáo
TT200_CDKT_CODES: dict[str, str] = {
    "270": "tong_tai_san",
    "300": "no_phai_tra",
    "400": "von_chu_so_huu",
    "140": "hang_ton_kho",
}
TT200_KQKD_CODES: dict[str, str] = {
    "10": "doanh_thu_thuan",
    "20": "loi_nhuan_gop",
    "60": "loi_nhuan_sau_thue",
}
TT200_LCTT_CODES: dict[str, str] = {
    "20": "tien_thuan_hdkd",
}

METRIC_DISPLAY_INFO: dict[str, tuple[str, str, str]] = {
    # ma_chuan: (ten_bang, ten_dong_chuan, ma_so)
    "tong_tai_san": ("Bảng cân đối kế toán hợp nhất", "Tổng cộng tài sản (Mã 270)", "270"),
    "no_phai_tra": ("Bảng cân đối kế toán hợp nhất", "Nợ phải trả (Mã 300)", "300"),
    "von_chu_so_huu": ("Bảng cân đối kế toán hợp nhất", "Vốn chủ sở hữu (Mã 400)", "400"),
    "hang_ton_kho": ("Bảng cân đối kế toán hợp nhất", "Hàng tồn kho (Mã 140)", "140"),
    "doanh_thu_thuan": (
        "Báo cáo kết quả hoạt động kinh doanh hợp nhất",
        "Doanh thu thuần về bán hàng và cung cấp dịch vụ (Mã 10)",
        "10",
    ),
    "loi_nhuan_gop": (
        "Báo cáo kết quả hoạt động kinh doanh hợp nhất",
        "Lợi nhuận gộp về bán hàng và cung cấp dịch vụ (Mã 20)",
        "20",
    ),
    "loi_nhuan_sau_thue": (
        "Báo cáo kết quả hoạt động kinh doanh hợp nhất",
        "Lợi nhuận/(lỗ) sau thuế TNDN (Mã 60, toàn doanh nghiệp)",
        "60",
    ),
    "tien_thuan_hdkd": (
        "Báo cáo lưu chuyển tiền tệ hợp nhất",
        "Lưu chuyển tiền thuần từ/(sử dụng vào) hoạt động kinh doanh (Mã 20)",
        "20",
    ),
}

# Ánh xạ 12 BCTC kiểm toán 2023-2025: tương thích CẢ tên tệp chuẩn mới lẫn tên gốc hiện tại trong data/BCTC_raw_pdf/
@dataclass(frozen=True)
class ReportSpec:
    ma_ck: str
    nam: int
    standard_pdf_name: str
    legacy_pdf_name: str
    cdkt_pages: tuple[int, ...]  # số trang PDF 1-indexed chứa CĐKT hợp nhất
    kqkd_pages: tuple[int, ...]
    lctt_pages: tuple[int, ...]


BCTC_REPORTS: tuple[ReportSpec, ...] = (
    ReportSpec("MWG", 2023, "MWG_2023_BCTC_HN_KT.pdf", "20240320---mwg---bctc-hop-nhat-kiem-toan-nam-2023.pdf.pdf", (7, 8), (9,), (10,)),
    ReportSpec("MWG", 2024, "MWG_2024_BCTC_HN_KT.pdf", "821b68c3835c8f3045f95798fa4df401.pdf.pdf", (7, 8), (9,), (10,)),
    ReportSpec("MWG", 2025, "MWG_2025_BCTC_HN_KT.pdf", "8d2c28cb4822955f98e31dcfe587f1d7.pdf.pdf", (7, 8), (9,), (10,)),
    ReportSpec("FRT", 2023, "FRT_2023_BCTC_HN_KT.pdf", "20240307_FRT_Bao_cao_tai_chinh_Hop_nhat_kiem_toan_nam_2023_signed_91738a5612.pdf.pdf", (9, 10), (11,), (12,)),
    ReportSpec("FRT", 2024, "FRT_2024_BCTC_HN_KT.pdf", "20250307_FRT_BCTC_kiem_toan_hop_nhat_nam_2024_signed_82d4abdc52.pdf.pdf", (9, 10), (11,), (12,)),
    ReportSpec("FRT", 2025, "FRT_2025_BCTC_HN_KT.pdf", "20260326_FRT_BCTC_Hop_nhat_da_kiem_toan_nam_2025_signed_1a099dc8af.pdf.pdf", (9, 10), (11,), (12,)),
    ReportSpec("PNJ", 2023, "PNJ_2023_BCTC_HN_KT.pdf", "14b-20240326-PNJ-BCTC-nam-2023-da-duoc-kiem-toan-Hop-nhat.pdf.pdf", (7, 8, 9), (10,), (12,)),
    ReportSpec("PNJ", 2024, "PNJ_2024_BCTC_HN_KT.pdf", "16b-20250328-PNJ-BCTC-nam-2024-da-duoc-kiem-toan-boi-PwC-Hop-nhat_Signed.pdf.pdf", (7, 8, 9), (10,), (11,)),
    ReportSpec("PNJ", 2025, "PNJ_2025_BCTC_HN_KT.pdf", "21b-20260319-PNJ-BCTC-kiem-toan-nam-2025-Hop-nhat-VN-EN.pdf.pdf", (7, 8, 9), (10,), (11,)),
    ReportSpec("DGW", 2023, "DGW_2023_BCTC_HN_KT.pdf", "báo-cáo-tài-chính-hợp-nhất-năm-2023-sau-kiểm-toán.pdf", (7, 8, 9), (10,), (12,)),
    ReportSpec("DGW", 2024, "DGW_2024_BCTC_HN_KT.pdf", "báo-cáo-tài-chính-hợp-nhất-năm-2024-sau-kiểm-toán.pdf", (7, 8, 9), (10,), (12,)),
    ReportSpec("DGW", 2025, "DGW_2025_BCTC_HN_KT.pdf", "báo-cáo-tài-chính-hợp-nhất-năm-2025-sau-kiểm-toán.pdf", (7, 8, 9), (10,), (12,)),
)

VLM_SYSTEM_PROMPT = """Bạn là chuyên gia kiểm toán Việt Nam đọc bảng Báo cáo Tài chính hợp nhất theo Thông tư 200 (EY, PwC, KPMG) từ ảnh scan.
Hãy trích xuất chính xác các chỉ tiêu được yêu cầu và trả về DUY NHẤT một mảng JSON (JSON array) gồm các đối tượng có cấu trúc:
[
  {
    "ma_so": "270",
    "ten_dong_goc": "TỔNG CỘNG TÀI SẢN",
    "gia_tri_text": "70.427.849.123.456",
    "gia_tri_so": 70427849123456,
    "don_vi": "dong",
    "cot_nam": "Số cuối năm",
    "ten_bang": "Bảng cân đối kế toán hợp nhất",
    "trang_pdf": 7
  }
]

QUY TẮC BẮT BUỘC:
1. Số đặt trong ngoặc đơn như "(42.388.528.779)" BẮT BUỘC là số âm: "gia_tri_so": -42388528779.
2. Phân biệt tuyệt đối Mã 60 (Lợi nhuận sau thuế thu nhập doanh nghiệp — toàn doanh nghiệp hợp nhất) với Mã 61 (Lợi nhuận sau thuế của cổ đông công ty mẹ). KHÔNG lấy Mã 61.
3. Với Bảng Cân đối Kế toán hợp nhất, đọc đúng cột "Số cuối năm" / "31/12/{NAM}" (KHÔNG đọc nhầm cột "Số đầu năm") cho 4 chỉ tiêu bắt buộc:
   - Mã 140: Hàng tồn kho (tổng mục IV. Hàng tồn kho, KHÔNG lấy mục con 141 hay 149).
   - Mã 270: TỔNG CỘNG TÀI SẢN (bằng Mã 100 + Mã 200).
   - Mã 300: NỢ PHẢI TRẢ (bằng Mã 310 + Mã 330).
   - Mã 400: VỐN CHỦ SỞ HỮU (bằng Mã 410 + Mã 430).
   - Lưu ý kiểm tra nhanh trên bảng: Mã 270 (Tổng cộng tài sản) PHẢI BẰNG Mã 440 (Tổng cộng nguồn vốn) = Mã 300 + Mã 400.
4. Đọc đúng đơn vị ghi ở góc trên bên phải bảng ("VND" / "đồng" -> "dong"; "triệu đồng" -> "trieu_dong").
5. Nếu trang ảnh không chứa chỉ tiêu nào trong danh sách yêu cầu, trả về mảng rỗng [].
6. Không tự bịa số liệu, không làm tròn, chép chính xác từng chữ số."""


def _normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFD", str(text).lower().replace("đ", "d"))
    return " ".join("".join(c for c in text if not unicodedata.combining(c)).split())


def resolve_pdf_path(spec: ReportSpec, pdf_dir: Path = DEFAULT_PDF_DIR) -> Path:
    """Tìm đường dẫn PDF thật trong `data/BCTC_raw_pdf/`, hỗ trợ cả tên chuẩn v2 và tên gốc v1."""
    candidates = [
        pdf_dir / spec.standard_pdf_name,
        pdf_dir / spec.legacy_pdf_name,
    ]
    for path in candidates:
        if path.is_file():
            return path
    # Dự phòng: tìm theo mã và năm trong tên file
    for path in sorted(pdf_dir.glob("*.pdf")):
        name_low = path.name.lower()
        if spec.ma_ck.lower() in name_low and str(spec.nam) in name_low:
            return path
    raise FileNotFoundError(
        f"Không tìm thấy PDF cho {spec.ma_ck} {spec.nam} trong {pdf_dir} "
        f"(đã thử {spec.standard_pdf_name} và {spec.legacy_pdf_name})."
    )


def render_pdf_pages(
    pdf_path: Path,
    pages_1based: tuple[int, ...] | list[int],
    out_dir: Path,
    prefix: str,
    dpi: int = 200,
) -> list[tuple[int, Path]]:
    """Render các trang PDF (1-indexed) sang ảnh PNG ở `dpi` cho trước bằng PyMuPDF."""
    import pymupdf

    out_dir.mkdir(parents=True, exist_ok=True)
    rendered: list[tuple[int, Path]] = []
    doc = pymupdf.open(pdf_path)
    try:
        zoom = dpi / 72.0
        matrix = pymupdf.Matrix(zoom, zoom)
        for page_num in pages_1based:
            idx = page_num - 1
            if idx < 0 or idx >= len(doc):
                continue
            pix = doc[idx].get_pixmap(matrix=matrix, alpha=False)
            out_path = out_dir / f"{prefix}_p{page_num:02d}.png"
            pix.save(str(out_path))
            rendered.append((page_num, out_path))
    finally:
        doc.close()
    return rendered


def chuan_hoa_gia_tri_va_dau(
    gia_tri_text: str | None,
    gia_tri_so: int | float | str | None,
    don_vi: str = "dong",
) -> tuple[int | None, bool]:
    """Chuẩn hóa giá trị số sang nguyên `dong` và xác định xem chuỗi gốc có dấu âm ngoặc đơn hay không.

    Trả `(gia_tri_dong, co_ngoac_am)`.
    """
    text = str(gia_tri_text or "").strip()
    co_ngoac_am = bool(re.search(r"^\(.*\)$", text) or (text.startswith("(") and text.endswith(")")))
    co_dau_tru = text.startswith("-") or text.startswith("−")

    parsed: float | None = None
    if text:
        cleaned = re.sub(r"[^\d,.\-−]", "", text.replace("−", "-"))
        if cleaned and cleaned not in {"-", ".", ","}:
            # Phân tích dấu phân tách hàng nghìn của BCTC Việt Nam (123.456.789 hoặc 123,456,789)
            if cleaned.count(".") >= 2 and "," not in cleaned:
                cleaned = cleaned.replace(".", "")
            elif cleaned.count(",") >= 2 and "." not in cleaned:
                cleaned = cleaned.replace(",", "")
            elif "." in cleaned and "," in cleaned:
                if cleaned.rfind(".") > cleaned.rfind(","):
                    cleaned = cleaned.replace(",", "")
                else:
                    cleaned = cleaned.replace(".", "").replace(",", ".")
            elif "." in cleaned:
                # Nếu đúng 3 chữ số sau dấu chấm duy nhất -> dấu nghìn (vd. 123.456)
                parts = cleaned.split(".")
                if len(parts) == 2 and len(parts[1]) == 3 and parts[1].isdigit():
                    cleaned = "".join(parts)
            elif "," in cleaned:
                parts = cleaned.split(",")
                if len(parts) == 2 and len(parts[1]) == 3 and parts[1].isdigit():
                    cleaned = "".join(parts)
                else:
                    cleaned = cleaned.replace(",", ".")
            try:
                parsed = float(cleaned)
            except ValueError:
                parsed = None

    if parsed is None and gia_tri_so is not None and str(gia_tri_so).strip() != "":
        try:
            parsed = float(gia_tri_so)
        except (TypeError, ValueError):
            return None, co_ngoac_am

    if parsed is None:
        return None, co_ngoac_am

    if co_ngoac_am or co_dau_tru:
        parsed = -abs(parsed)

    unit_norm = _normalize_text(don_vi)
    multiplier = 1
    if "ty" in unit_norm:
        multiplier = 1_000_000_000
    elif "trieu" in unit_norm:
        multiplier = 1_000_000
    elif "nghin" in unit_norm or "ngan" in unit_norm:
        multiplier = 1_000

    return int(round(parsed * multiplier)), co_ngoac_am


class _SemanticAliasMatcher:
    """Bộ đối chiếu ngữ nghĩa dùng `intfloat/multilingual-e5-small` với fallback từ vựng."""

    def __init__(self, danh_muc_path: Path = DEFAULT_DANH_MUC, use_embeddings: bool = True) -> None:
        self.aliases: dict[str, list[str]] = {
            "doanh_thu_thuan": ["doanh thu thuan", "doanh thu thuan ve ban hang va cung cap dich vu"],
            "loi_nhuan_gop": ["loi nhuan gop", "loi nhuan gop ve ban hang va cung cap dich vu", "lai gop"],
            "loi_nhuan_sau_thue": [
                "loi nhuan sau thue thu nhap doanh nghiep",
                "loi nhuan sau thue tndn",
                "tong loi nhuan sau thue",
            ],
            "tien_thuan_hdkd": [
                "luu chuyen tien thuan tu hoat dong kinh doanh",
                "luu chuyen tien thuan su dung vao hoat dong kinh doanh",
                "tien thuan tu hoat dong kinh doanh",
            ],
            "tong_tai_san": ["tong cong tai san", "tong tai san", "total assets", "tts"],
            "no_phai_tra": ["no phai tra", "tong no", "total liabilities"],
            "von_chu_so_huu": ["von chu so huu", "vcsh", "total equity", "equity"],
            "hang_ton_kho": ["hang ton kho", "ton kho", "hang ton kho thuan", "inventory"],
        }
        if danh_muc_path.is_file():
            with danh_muc_path.open(encoding="utf-8-sig", newline="") as handle:
                for row in csv.DictReader(handle):
                    if (row.get("loai") or "").strip() != "chi_tieu":
                        continue
                    ma = (row.get("ma_chuan") or "").strip()
                    if not ma:
                        continue
                    phrases = self.aliases.setdefault(ma, [])
                    ten = (row.get("ten_hien_thi") or "").strip()
                    if ten:
                        phrases.append(_normalize_text(ten))
                    for alias in (row.get("ten_goi_khac") or "").split(";"):
                        a = _normalize_text(alias)
                        if a and a not in phrases:
                            phrases.append(a)

        self._model = None
        self._metric_order: list[str] = []
        self._metric_matrix: np.ndarray | None = None
        if use_embeddings:
            self._init_embeddings()

    def _init_embeddings(self) -> None:
        try:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(EMBEDDING_MODEL_NAME)
            passages: list[str] = []
            self._metric_order = []
            for ma, phrases in self.aliases.items():
                self._metric_order.append(ma)
                passages.append("passage: " + "; ".join(dict.fromkeys(phrases)))
            emb = self._model.encode(passages, normalize_embeddings=True)
            self._metric_matrix = np.asarray(emb, dtype=np.float32)
        except Exception:
            self._model = None
            self._metric_matrix = None

    def match(self, ten_dong_goc: str, allowed_metrics: tuple[str, ...] | None = None, min_score: float = 0.78) -> str | None:
        norm = _normalize_text(ten_dong_goc)
        if not norm:
            return None
        # Chặn tuyệt đối Mã 61 (lợi nhuận sau thuế của cổ đông công ty mẹ / cổ đông không kiểm soát)
        if "co dong cong ty me" in norm or "co dong khong kiem soat" in norm or "loi ich co dong" in norm:
            return None

        # Khớp từ khóa chính xác trước
        allowed_set = set(allowed_metrics) if allowed_metrics else set(self.aliases.keys())
        for ma in allowed_set:
            for phrase in self.aliases.get(ma, []):
                if phrase == norm or (len(phrase) >= 8 and phrase in norm):
                    return ma

        # Fallback sang cosine similarity với multilingual-e5-small
        if self._model is not None and self._metric_matrix is not None:
            q = np.asarray(self._model.encode(["query: " + norm], normalize_embeddings=True)[0], dtype=np.float32)
            scores = self._metric_matrix @ q
            best_ma: str | None = None
            best_score = -1.0
            for idx, ma in enumerate(self._metric_order):
                if ma not in allowed_set:
                    continue
                if float(scores[idx]) > best_score:
                    best_score = float(scores[idx])
                    best_ma = ma
            if best_ma is not None and best_score >= min_score:
                return best_ma
        return None


def chuan_hoa_chi_tieu(
    ma_so: str | None,
    ten_dong_goc: str | None,
    ten_bang: str | None = None,
    matcher: _SemanticAliasMatcher | None = None,
) -> str | None:
    """Chuẩn hóa dòng kế toán EY/PwC/KPMG về 1 trong 8 `ma_chuan` chuẩn Thông tư 200."""
    code = re.sub(r"[^\d]", "", str(ma_so or ""))
    bang_norm = _normalize_text(ten_bang or "")
    dong_norm = _normalize_text(ten_dong_goc or "")

    # Chặn tuyệt đối Mã 61 (LNST cổ đông công ty mẹ) hoặc mã con hàng tồn kho 141/149
    if code in {"61", "62", "141", "149"}:
        return None
    if "co dong cong ty me" in dong_norm or "khong kiem soat" in dong_norm or "du phong giam gia" in dong_norm:
        return None

    is_cdkt = any(k in bang_norm for k in ("can doi ke toan", "balance sheet", "tinh hinh tai chinh"))
    is_kqkd = any(k in bang_norm for k in ("ket qua", "income statement", "hoat dong kinh doanh"))
    is_lctt = any(k in bang_norm for k in ("luu chuyen tien te", "cash flow"))

    # Tầng 1: Đối chiếu cứng theo Mã số TT200 + loại báo cáo
    if code in TT200_CDKT_CODES and (is_cdkt or not (is_kqkd or is_lctt)):
        return TT200_CDKT_CODES[code]
    if code == "20":
        if is_lctt or "tien" in dong_norm or "luu chuyen" in dong_norm:
            return "tien_thuan_hdkd"
        if is_kqkd or "loi nhuan gop" in dong_norm or "lai gop" in dong_norm:
            return "loi_nhuan_gop"
    if code in TT200_KQKD_CODES and (is_kqkd or not is_lctt):
        return TT200_KQKD_CODES[code]

    # Tầng 2: Đối chiếu tên dòng + embedding similarity
    local_matcher = matcher or _SemanticAliasMatcher(use_embeddings=False)
    allowed: tuple[str, ...] | None = None
    if is_cdkt:
        allowed = CDKT_METRICS
    elif is_kqkd:
        allowed = ("doanh_thu_thuan", "loi_nhuan_gop", "loi_nhuan_sau_thue")
    elif is_lctt:
        allowed = ("tien_thuan_hdkd",)
    return local_matcher.match(ten_dong_goc or "", allowed_metrics=allowed)


def kiem_tra_rang_buoc_ke_toan(
    records_by_metric: dict[str, dict[str, Any]],
    require_v1_checks: bool = False,
) -> dict[str, Any]:
    """Kiểm chứng 3 bất biến kế toán cho một cặp `(ma_ck, nam)`.

    Trả về dict:
      - `hop_le`: bool
      - `identity_ok`: bool (`tong_tai_san == no_phai_tra + von_chu_so_huu`)
      - `delta_dong`: int | None (`tong_tai_san - (no_phai_tra + von_chu_so_huu)`)
      - `sign_ok`: bool
      - `loi`: list[str]
    """
    errors: list[str] = []
    identity_ok = False
    delta_dong: int | None = None
    sign_ok = True

    # Kiểm tra thiếu 4 chỉ tiêu CĐKT bắt buộc
    missing_cdkt = [m for m in CDKT_METRICS if m not in records_by_metric or records_by_metric[m].get("gia_tri_dong") is None]
    if missing_cdkt:
        errors.append(f"Thiếu chỉ tiêu CĐKT bắt buộc: {', '.join(missing_cdkt)}.")

    # (a) Bất biến kế toán: tong_tai_san == no_phai_tra + von_chu_so_huu
    tts = records_by_metric.get("tong_tai_san", {}).get("gia_tri_dong")
    no = records_by_metric.get("no_phai_tra", {}).get("gia_tri_dong")
    vcsh = records_by_metric.get("von_chu_so_huu", {}).get("gia_tri_dong")
    if tts is not None and no is not None and vcsh is not None:
        delta_dong = int(tts) - (int(no) + int(vcsh))
        if delta_dong == 0:
            identity_ok = True
        else:
            errors.append(
                f"Vi phạm bất biến kế toán: tong_tai_san ({tts:,}) != no_phai_tra ({no:,}) + "
                f"von_chu_so_huu ({vcsh:,}); lệch delta = {delta_dong:+,} đồng."
            )

    # (b) tong_tai_san > 0 và doanh_thu_thuan >= 0
    if tts is not None and tts <= 0:
        errors.append(f"tong_tai_san phải > 0 nhưng đọc được {tts}.")
    dtt = records_by_metric.get("doanh_thu_thuan", {}).get("gia_tri_dong")
    if dtt is not None and dtt < 0:
        errors.append(f"doanh_thu_thuan phải >= 0 nhưng đọc được {dtt}.")
    elif require_v1_checks and dtt is None:
        errors.append("Thiếu doanh_thu_thuan khi bật require_v1_checks.")

    # (c) Nhất quán dấu âm ngoặc đơn (...)
    for ma_ct, rec in records_by_metric.items():
        text = str(rec.get("gia_tri_text") or "").strip()
        val = rec.get("gia_tri_dong")
        has_paren = text.startswith("(") and text.endswith(")")
        if has_paren and (val is None or val >= 0):
            sign_ok = False
            errors.append(
                f"Vi phạm dấu âm tại {ma_ct}: gia_tri_text='{text}' có ngoặc đơn nhưng gia_tri_dong={val}."
            )

    return {
        "hop_le": len(errors) == 0,
        "identity_ok": identity_ok,
        "delta_dong": delta_dong,
        "sign_ok": sign_ok,
        "loi": errors,
    }


def _strip_json_fences(raw_text: str) -> str:
    text = raw_text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _parse_vlm_json_array(raw_text: str) -> list[dict[str, Any]]:
    cleaned = _strip_json_fences(raw_text)
    data = json.loads(cleaned)
    if isinstance(data, dict):
        # Đề phòng model bọc trong {"items": [...]} hoặc {"rows": [...]}
        for val in data.values():
            if isinstance(val, list):
                return [x for x in val if isinstance(x, dict)]
        return [data]
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    return []


def _resolve_vlm_config(
    model_name: str | None = None,
    base_url: str | None = None,
) -> tuple[str, str, str]:
    """Lấy `(api_key, base_url, model_name)` từ tham số hoặc biến môi trường (ưu tiên OpenAI-compatible nếu có base URL)."""
    api_key = (
        os.environ.get("VLM_API_KEY")
        or os.environ.get("OPENAI_API_KEY")
        or os.environ.get("GEMINI_API_KEY")
        or ""
    ).strip()
    resolved_base_url = (
        (base_url if base_url is not None else "")
        or os.environ.get("VLM_BASE_URL")
        or os.environ.get("OPENAI_BASE_URL")
        or ""
    ).strip().rstrip("/")
    resolved_model = (
        (model_name or "").strip()
        or os.environ.get("VLM_MODEL")
        or os.environ.get("OPENAI_MODEL")
        or DEFAULT_VLM_MODEL
    )
    return api_key, resolved_base_url, resolved_model


def _extract_message_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text") or ""))
            elif isinstance(item, str):
                parts.append(item)
        return "\n".join(parts)
    return str(content or "")


_USAGE_TOTALS: dict[str, int] = {
    "requests": 0,
    "prompt_tokens": 0,
    "completion_tokens": 0,
    "total_tokens": 0,
}


def reset_usage_totals() -> None:
    for k in _USAGE_TOTALS:
        _USAGE_TOTALS[k] = 0


def get_usage_totals() -> dict[str, int]:
    return dict(_USAGE_TOTALS)


def _post_openai_chat_completions(
    *,
    api_key: str,
    base_url: str,
    payload: dict[str, Any],
    timeout_s: int = 120,
    max_retries: int = 3,
) -> dict[str, Any]:
    """Gửi POST `{base_url}/chat/completions` kèm retry exponential backoff."""
    url = f"{base_url.rstrip('/')}/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "User-Agent": "ai-financial-data-assistant/2.0",
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    last_err: Exception | None = None
    for attempt in range(max_retries):
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                usage = data.get("usage") or {}
                _USAGE_TOTALS["requests"] += 1
                _USAGE_TOTALS["prompt_tokens"] += int(usage.get("prompt_tokens") or 0)
                _USAGE_TOTALS["completion_tokens"] += int(usage.get("completion_tokens") or 0)
                _USAGE_TOTALS["total_tokens"] += int(usage.get("total_tokens") or 0)
                return data
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")[:400]
            last_err = RuntimeError(f"HTTP {exc.code}: {err_body}")
            if exc.code in {400, 401, 403, 404}:
                break
        except Exception as exc:  # pragma: no cover - phụ thuộc mạng ngoài
            last_err = exc
        if attempt < max_retries - 1:
            time.sleep(2.0 * (2**attempt))
    raise RuntimeError(f"Gọi OpenAI-compatible VLM thất bại sau {max_retries} lần thử: {last_err}")


def _encode_image_data_url(img_path: Path) -> str:
    """Mã hóa ảnh sang `data:image/...;base64,...`; nén JPEG chất lượng cao (`quality=95`) nếu > 1.2 MB để tránh HTTP 413."""
    raw_bytes = img_path.read_bytes()
    if len(raw_bytes) > 1_200_000:
        try:
            import pymupdf

            pix = pymupdf.Pixmap(str(img_path))
            jpg_bytes = pix.tobytes("jpeg", jpg_quality=95)
            b64 = base64.b64encode(jpg_bytes).decode("ascii")
            return f"data:image/jpeg;base64,{b64}"
        except Exception:
            pass
    b64 = base64.b64encode(raw_bytes).decode("ascii")
    mime = "image/jpeg" if img_path.suffix.lower() in {".jpg", ".jpeg"} else "image/png"
    return f"data:{mime};base64,{b64}"


def _call_openai_compatible_vlm(
    image_paths: list[tuple[int, Path]],
    user_prompt: str,
    *,
    api_key: str,
    base_url: str,
    model_name: str,
    max_retries: int = 3,
) -> list[dict[str, Any]]:
    """Gọi Vision LLM qua endpoint OpenAI-compatible (`/chat/completions`)."""
    user_content: list[dict[str, Any]] = [{"type": "text", "text": user_prompt}]
    for page_num, img_path in image_paths:
        user_content.append({"type": "text", "text": f"[Ảnh trang PDF số {page_num}]"})
        user_content.append(
            {"type": "image_url", "image_url": {"url": _encode_image_data_url(img_path)}}
        )

    payload = {
        "model": model_name,
        "temperature": 0.0,
        "messages": [
            {"role": "system", "content": VLM_SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
    }
    data = _post_openai_chat_completions(
        api_key=api_key,
        base_url=base_url,
        payload=payload,
        timeout_s=120,
        max_retries=max_retries,
    )
    choices = data.get("choices") or []
    if not choices:
        return []
    raw_text = _extract_message_text((choices[0].get("message") or {}).get("content"))
    return _parse_vlm_json_array(raw_text or "[]")


def _default_gemini_caller(
    image_paths: list[tuple[int, Path]],
    user_prompt: str,
    model_name: str | None = None,
    max_retries: int = 3,
    base_url: str | None = None,
) -> list[dict[str, Any]]:
    """Gọi VLM qua OpenAI-compatible API (nếu có `VLM_BASE_URL`/`OPENAI_BASE_URL`) hoặc fallback `google.genai`."""
    api_key, resolved_base_url, resolved_model = _resolve_vlm_config(model_name, base_url)
    if not api_key:
        raise RuntimeError(
            "Thiếu biến môi trường API key (VLM_API_KEY / OPENAI_API_KEY / GEMINI_API_KEY). "
            "Hãy cấu hình trong tệp .env trước khi chạy --extract."
        )

    if resolved_base_url:
        return _call_openai_compatible_vlm(
            image_paths,
            user_prompt,
            api_key=api_key,
            base_url=resolved_base_url,
            model_name=resolved_model,
            max_retries=max_retries,
        )

    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    contents: list[Any] = [user_prompt]
    for page_num, img_path in image_paths:
        contents.append(f"[Ảnh trang PDF số {page_num}]")
        contents.append(types.Part.from_bytes(data=img_path.read_bytes(), mime_type="image/png"))

    config = types.GenerateContentConfig(
        system_instruction=VLM_SYSTEM_PROMPT,
        temperature=0.0,
        response_mime_type="application/json",
    )

    last_err: Exception | None = None
    for attempt in range(max_retries):
        try:
            resp = client.models.generate_content(
                model=resolved_model,
                contents=contents,
                config=config,
            )
            return _parse_vlm_json_array(resp.text or "[]")
        except Exception as exc:  # pragma: no cover - phụ thuộc API ngoài
            last_err = exc
            if attempt < max_retries - 1:
                time.sleep(2.0 * (2**attempt))
    raise RuntimeError(f"Gọi Gemini VLM thất bại sau {max_retries} lần thử: {last_err}")


def _aggregate_extracted_items(
    raw_items: list[dict[str, Any]],
    matcher: _SemanticAliasMatcher,
    target_metrics: tuple[str, ...],
) -> dict[str, dict[str, Any]]:
    """Chuyển danh sách item JSON từ VLM thành dict theo `ma_chuan` chuẩn hóa."""
    by_metric: dict[str, dict[str, Any]] = {}
    for item in raw_items:
        ma_ct = chuan_hoa_chi_tieu(
            ma_so=item.get("ma_so"),
            ten_dong_goc=item.get("ten_dong_goc"),
            ten_bang=item.get("ten_bang"),
            matcher=matcher,
        )
        if not ma_ct or ma_ct not in target_metrics:
            continue
        gia_tri_dong, _ = chuan_hoa_gia_tri_va_dau(
            item.get("gia_tri_text"),
            item.get("gia_tri_so"),
            don_vi=str(item.get("don_vi") or "dong"),
        )
        if gia_tri_dong is None:
            continue
        by_metric[ma_ct] = {
            "ma_chuan": ma_ct,
            "ma_so": str(item.get("ma_so") or METRIC_DISPLAY_INFO[ma_ct][2]),
            "ten_dong_goc": str(item.get("ten_dong_goc") or METRIC_DISPLAY_INFO[ma_ct][1]),
            "gia_tri_text": str(item.get("gia_tri_text") or str(gia_tri_dong)),
            "gia_tri_so_raw": item.get("gia_tri_so"),
            "gia_tri_dong": gia_tri_dong,
            "don_vi_goc": "dong" if "dong" in _normalize_text(item.get("don_vi") or "dong") else str(item.get("don_vi") or "dong"),
            "cot_nam": str(item.get("cot_nam") or "Số cuối năm"),
            "ten_bang": str(item.get("ten_bang") or METRIC_DISPLAY_INFO[ma_ct][0]),
            "trang_pdf": int(item.get("trang_pdf") or 0),
        }
    return by_metric


def extract_single_report(
    spec: ReportSpec,
    rendered_pages: list[tuple[int, Path]],
    matcher: _SemanticAliasMatcher,
    vlm_caller: Callable[..., list[dict[str, Any]]] = _default_gemini_caller,
    include_v1: bool = False,
    model_name: str | None = None,
    base_url: str | None = None,
) -> dict[str, Any]:
    """Chạy trích xuất Zero-shot (vòng 0) và Accounting Constraint Re-prompt (tối đa 1 vòng) cho 1 BCTC."""
    target_metrics = ALL_V2_METRICS if include_v1 else CDKT_METRICS
    metrics_desc = (
        "4 chỉ tiêu Bảng Cân đối Kế toán hợp nhất (Mã 140 Hàng tồn kho, Mã 270 Tổng cộng tài sản, "
        "Mã 300 Nợ phải trả, Mã 400 Vốn chủ sở hữu)"
    )
    if include_v1:
        metrics_desc += (
            " VÀ 4 chỉ tiêu BCKQKD/BCLCTT (Mã 10 Doanh thu thuần, Mã 20 Lợi nhuận gộp, "
            "Mã 60 LNST toàn doanh nghiệp hợp nhất, Mã 20 Lưu chuyển tiền thuần từ HĐKD)"
        )

    prompt_round0 = (
        f"Công ty: {spec.ma_ck} | Năm tài chính: {spec.nam}.\n"
        f"Hãy trích xuất chính xác {metrics_desc} tại cột năm {spec.nam} ('Số cuối năm' / 'Năm nay' / '31/12/{spec.nam}').\n"
        f"Ghi rõ `trang_pdf` theo đúng số trang trong thẻ [Ảnh trang PDF số X]."
    )

    caller_kwargs: dict[str, Any] = {"model_name": model_name or DEFAULT_VLM_MODEL}
    if base_url is not None or vlm_caller is _default_gemini_caller:
        caller_kwargs["base_url"] = base_url

    if len(rendered_pages) > 1 and vlm_caller is _default_gemini_caller:
        raw_r0: list[dict[str, Any]] = []
        for page_num, img_path in rendered_pages:
            if page_num in spec.cdkt_pages:
                page_hint = (
                    "Bảng Cân đối Kế toán hợp nhất (chỉ lấy cột 'Số cuối năm' / '31/12/{0}' cho "
                    "Mã 140 Hàng tồn kho, Mã 270 Tổng cộng tài sản, Mã 300 Nợ phải trả, Mã 400 Vốn chủ sở hữu)."
                ).format(spec.nam)
            elif page_num in spec.kqkd_pages:
                page_hint = (
                    "Báo cáo Kết quả Hoạt động Kinh doanh hợp nhất (chỉ lấy cột 'Năm nay' / '{0}' cho "
                    "Mã 10 Doanh thu thuần, Mã 20 Lợi nhuận gộp, Mã 60 LNST toàn doanh nghiệp — KHÔNG lấy Mã 61)."
                ).format(spec.nam)
            else:
                page_hint = (
                    "Báo cáo Lưu chuyển Tiền tệ hợp nhất (chỉ lấy cột 'Năm nay' / '{0}' cho "
                    "Mã 20 Lưu chuyển tiền thuần từ hoạt động kinh doanh; chú ý số trong ngoặc đơn là số âm)."
                ).format(spec.nam)

            page_prompt = (
                f"Công ty: {spec.ma_ck} | Năm tài chính: {spec.nam} | Trang PDF số {page_num}.\n"
                f"Loại bảng dự kiến trên trang này: {page_hint}\n"
                f"Đọc thật cẩn thận từng chữ số không bỏ sót chữ số nào, ghi `trang_pdf`: {page_num}."
            )
            page_items = vlm_caller([(page_num, img_path)], page_prompt, **caller_kwargs)
            raw_r0.extend(page_items)
    else:
        raw_r0 = vlm_caller(rendered_pages, prompt_round0, **caller_kwargs)

    zero_shot = _aggregate_extracted_items(raw_r0, matcher=matcher, target_metrics=target_metrics)
    check_r0 = kiem_tra_rang_buoc_ke_toan(zero_shot, require_v1_checks=include_v1)

    final_records = dict(zero_shot)
    check_final = check_r0
    reprompted = False

    if not check_r0["hop_le"]:
        reprompted = True
        feedback = "\n".join(f"- {msg}" for msg in check_r0["loi"])
        need_v1_reprompt = include_v1 and any(m not in zero_shot for m in V1_METRICS)
        reprompt_pages = (
            rendered_pages
            if (need_v1_reprompt or not rendered_pages)
            else [p for p in rendered_pages if p[0] in spec.cdkt_pages] or rendered_pages
        )
        prompt_round1 = (
            f"CẢNH BÁO KIỂM ĐỊNH KẾ TOÁN — {spec.ma_ck} năm {spec.nam}:\n"
            f"Kết quả trích xuất vòng trước bị sai lệch:\n{feedback}\n\n"
            f"Giá trị vòng trước bạn đã đọc:\n{json.dumps(zero_shot, ensure_ascii=False, indent=2)}\n\n"
            f"Hãy nhìn thật kỹ lại các ảnh trang PDF trên, kiểm tra đúng cột cuối năm {spec.nam}, "
            f"đọc lại chính xác từng chữ số cho Mã 140 (Hàng tồn kho), Mã 270 (Tổng cộng tài sản), "
            f"Mã 300 (Nợ phải trả) và Mã 400 (Vốn chủ sở hữu) sao cho Mã 270 == Mã 300 + Mã 400, "
            f"và đảm bảo số trong ngoặc đơn (...) mang dấu âm. Trả lại mảng JSON đầy đủ."
        )
        raw_r1 = vlm_caller(reprompt_pages, prompt_round1, **caller_kwargs)
        reprompt_items = _aggregate_extracted_items(raw_r1, matcher=matcher, target_metrics=target_metrics)
        # Chỉ ghi đè các chỉ tiêu đọc được ở vòng 1
        final_records.update(reprompt_items)
        check_final = kiem_tra_rang_buoc_ke_toan(final_records, require_v1_checks=include_v1)

    return {
        "ma_ck": spec.ma_ck,
        "nam": spec.nam,
        "standard_pdf_name": spec.standard_pdf_name,
        "reprompted": reprompted,
        "zero_shot": zero_shot,
        "zero_shot_check": check_r0,
        "final": final_records,
        "final_check": check_final,
    }


def _load_v1_report_metadata(v1_nguon_path: Path) -> dict[tuple[str, int], dict[str, str]]:
    """Đọc siêu dữ liệu `ten_tai_lieu`, `duong_dan`, `ngay_cong_bo` từ `data/v1/nguon.csv` (chỉ đọc)."""
    meta: dict[tuple[str, int], dict[str, str]] = {}
    if not v1_nguon_path.is_file():
        return meta
    with v1_nguon_path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            key = (row["ma_ck"].strip().upper(), int(row["nam"]))
            if key not in meta:
                meta[key] = {
                    "ten_tai_lieu": row.get("ten_tai_lieu", ""),
                    "duong_dan": row.get("duong_dan", ""),
                    "ngay_cong_bo": row.get("ngay_cong_bo", ""),
                }
    return meta


def xuat_ban_nhap_v2(
    extraction_results: list[dict[str, Any]],
    v1_dir: Path = DEFAULT_V1_DIR,
    v2_dir: Path = DEFAULT_V2_DIR,
) -> tuple[Path, Path]:
    """Ghép 48 ô v1 (chỉ đọc) + 48 ô CĐKT nháp mới xuất `data/v2/so_lieu_draft.csv` và `nguon_draft.csv`."""
    v2_dir.mkdir(parents=True, exist_ok=True)
    so_lieu_draft = v2_dir / "so_lieu_draft.csv"
    nguon_draft = v2_dir / "nguon_draft.csv"

    v1_so_path = v1_dir / "so_lieu.csv"
    v1_ng_path = v1_dir / "nguon.csv"
    report_meta = _load_v1_report_metadata(v1_ng_path)
    pdf_name_map = {(r.ma_ck, r.nam): r.standard_pdf_name for r in BCTC_REPORTS}

    so_rows: list[dict[str, Any]] = []
    ng_rows: list[dict[str, Any]] = []

    # 1. Kế thừa nguyên vẹn 48 ô v1 (chỉ đọc từ data/v1/)
    if v1_so_path.is_file():
        with v1_so_path.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                row_copy = dict(row)
                row_copy["ban_du_lieu"] = "v2_draft"
                so_rows.append(row_copy)

    if v1_ng_path.is_file():
        with v1_ng_path.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                row_copy = dict(row)
                key = (row_copy["ma_ck"].strip().upper(), int(row_copy["nam"]))
                row_copy["tep_pdf_cuc_bo"] = pdf_name_map.get(key, f"{key[0]}_{key[1]}_BCTC_HN_KT.pdf")
                ng_rows.append(row_copy)

    # 2. Bổ sung 48 ô CĐKT nháp từ VLM
    for res in extraction_results:
        ma_ck = res["ma_ck"]
        nam = int(res["nam"])
        meta = report_meta.get((ma_ck, nam), {})
        std_pdf = res.get("standard_pdf_name") or pdf_name_map.get((ma_ck, nam), f"{ma_ck}_{nam}_BCTC_HN_KT.pdf")
        final_map = res.get("final") or {}
        check = res.get("final_check") or {}

        for ma_ct in CDKT_METRICS:
            ma_nguon = f"{ma_ck}_{nam}_{ma_ct}"
            rec = final_map.get(ma_ct)
            if rec and rec.get("gia_tri_dong") is not None:
                val = int(rec["gia_tri_dong"])
                trang_thai = "hop_le" if check.get("hop_le") else "can_kiem_tay"
                ly_do = "" if check.get("hop_le") else "; ".join(check.get("loi") or [])
                so_rows.append(
                    {
                        "ma_ck": ma_ck,
                        "nam": nam,
                        "pham_vi": "hop_nhat",
                        "chi_tieu": ma_ct,
                        "gia_tri_goc": val,
                        "don_vi_goc": "dong",
                        "gia_tri_dong": val,
                        "trang_thai": trang_thai,
                        "ly_do_thieu": ly_do,
                        "ma_nguon": ma_nguon,
                        "ban_du_lieu": "v2_draft",
                    }
                )
                ng_rows.append(
                    {
                        "ma_nguon": ma_nguon,
                        "ma_ck": ma_ck,
                        "nam": nam,
                        "chi_tieu": ma_ct,
                        "ten_tai_lieu": meta.get("ten_tai_lieu", f"BCTC hợp nhất kiểm toán {nam} - {ma_ck}"),
                        "duong_dan": meta.get("duong_dan", ""),
                        "tep_pdf_cuc_bo": std_pdf,
                        "trang_pdf": rec.get("trang_pdf") or "",
                        "ten_bang": rec.get("ten_bang") or METRIC_DISPLAY_INFO[ma_ct][0],
                        "ten_dong": rec.get("ten_dong_goc") or METRIC_DISPLAY_INFO[ma_ct][1],
                        "cot_nam": rec.get("cot_nam") or "Số cuối năm",
                        "don_vi_goc": "dong",
                        "ngay_cong_bo": meta.get("ngay_cong_bo", ""),
                    }
                )
            else:
                so_rows.append(
                    {
                        "ma_ck": ma_ck,
                        "nam": nam,
                        "pham_vi": "hop_nhat",
                        "chi_tieu": ma_ct,
                        "gia_tri_goc": "",
                        "don_vi_goc": "dong",
                        "gia_tri_dong": "",
                        "trang_thai": "thieu_vlm",
                        "ly_do_thieu": "VLM chưa đọc được, cần Hưng đối chiếu từ PNG CĐKT",
                        "ma_nguon": ma_nguon,
                        "ban_du_lieu": "v2_draft",
                    }
                )
                ng_rows.append(
                    {
                        "ma_nguon": ma_nguon,
                        "ma_ck": ma_ck,
                        "nam": nam,
                        "chi_tieu": ma_ct,
                        "ten_tai_lieu": meta.get("ten_tai_lieu", f"BCTC hợp nhất kiểm toán {nam} - {ma_ck}"),
                        "duong_dan": meta.get("duong_dan", ""),
                        "tep_pdf_cuc_bo": std_pdf,
                        "trang_pdf": "",
                        "ten_bang": METRIC_DISPLAY_INFO[ma_ct][0],
                        "ten_dong": METRIC_DISPLAY_INFO[ma_ct][1],
                        "cot_nam": "Số cuối năm",
                        "don_vi_goc": "dong",
                        "ngay_cong_bo": meta.get("ngay_cong_bo", ""),
                    }
                )

    so_fields = [
        "ma_ck", "nam", "pham_vi", "chi_tieu", "gia_tri_goc", "don_vi_goc",
        "gia_tri_dong", "trang_thai", "ly_do_thieu", "ma_nguon", "ban_du_lieu",
    ]
    ng_fields = [
        "ma_nguon", "ma_ck", "nam", "chi_tieu", "ten_tai_lieu", "duong_dan",
        "tep_pdf_cuc_bo", "trang_pdf", "ten_bang", "ten_dong", "cot_nam",
        "don_vi_goc", "ngay_cong_bo",
    ]

    with so_lieu_draft.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=so_fields)
        writer.writeheader()
        writer.writerows(so_rows)

    with nguon_draft.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=ng_fields)
        writer.writeheader()
        writer.writerows(ng_rows)

    return so_lieu_draft, nguon_draft


def cham_ablation_vlm(
    runs_json_path: Path = DEFAULT_RUNS_LOG,
    gold_so_lieu_path: Path = DEFAULT_V2_DIR / "so_lieu.csv",
    out_csv_path: Path = DEFAULT_EVAL_CSV,
    eval_metrics: tuple[str, ...] = CDKT_METRICS,
) -> pd.DataFrame:
    """Chấm Ablation VLM Zero-shot vs VLM + Constraint Re-prompt trên bản chuẩn `data/v2/so_lieu.csv` của Hưng."""
    if not runs_json_path.is_file():
        raise FileNotFoundError(f"Chưa có log chạy VLM tại {runs_json_path}. Hãy chạy --extract trước.")
    if not gold_so_lieu_path.is_file():
        raise FileNotFoundError(
            f"Chưa có bản chuẩn {gold_so_lieu_path}. Hãy đợi Hưng kiểm tay 48 ô mới và chốt data/v2/so_lieu.csv (Ngày 2)."
        )

    runs = json.loads(runs_json_path.read_text(encoding="utf-8"))
    gold_df = pd.read_csv(gold_so_lieu_path, encoding="utf-8-sig")
    if "trang_thai" in gold_df.columns:
        gold_df = gold_df.loc[gold_df["trang_thai"] == "hop_le"]

    gold_map: dict[tuple[str, int, str], int] = {}
    for _, row in gold_df.iterrows():
        ma_ct = str(row["chi_tieu"]).strip()
        if ma_ct in eval_metrics:
            gold_map[(str(row["ma_ck"]).strip().upper(), int(row["nam"]), ma_ct)] = int(round(float(row["gia_tri_dong"])))

    summary_rows: list[dict[str, Any]] = []
    for method_key, method_label in (
        ("zero_shot", "VLM Zero-shot"),
        ("final", "VLM + Accounting Constraint Re-prompt"),
    ):
        total_cells = 0
        exact_cells = 0
        sign_ok_cells = 0
        total_pairs = 0
        identity_pass_pairs = 0

        for res in runs:
            ma_ck = str(res["ma_ck"]).strip().upper()
            nam = int(res["nam"])
            preds = res.get(method_key) or {}

            pair_has_gold = any((ma_ck, nam, m) in gold_map for m in eval_metrics)
            if not pair_has_gold:
                continue
            total_pairs += 1
            check = kiem_tra_rang_buoc_ke_toan(preds)
            if check["identity_ok"]:
                identity_pass_pairs += 1

            for ma_ct in eval_metrics:
                key = (ma_ck, nam, ma_ct)
                if key not in gold_map:
                    continue
                total_cells += 1
                gold_val = gold_map[key]
                pred_val = (preds.get(ma_ct) or {}).get("gia_tri_dong")
                if pred_val is not None:
                    if int(pred_val) == gold_val:
                        exact_cells += 1
                    if (int(pred_val) < 0) == (gold_val < 0) and (int(pred_val) == 0) == (gold_val == 0):
                        sign_ok_cells += 1

        summary_rows.append(
            {
                "phuong_phap": method_label,
                "tong_o_danh_gia": total_cells,
                "so_o_khop_chinh_xac": exact_cells,
                "cell_exact_match_pct": round(exact_cells / total_cells * 100, 2) if total_cells else 0.0,
                "so_o_dung_dau": sign_ok_cells,
                "sign_accuracy_pct": round(sign_ok_cells / total_cells * 100, 2) if total_cells else 0.0,
                "tong_cap_ma_nam": total_pairs,
                "so_cap_dat_dang_thuc": identity_pass_pairs,
                "accounting_identity_pass_rate_pct": round(identity_pass_pairs / total_pairs * 100, 2) if total_pairs else 0.0,
            }
        )

    df_out = pd.DataFrame(summary_rows)
    out_csv_path.parent.mkdir(parents=True, exist_ok=True)
    df_out.to_csv(out_csv_path, index=False, encoding="utf-8-sig")
    return df_out


def kiem_tra_ket_noi_api(
    model_name: str | None = None,
    base_url: str | None = None,
) -> dict[str, Any]:
    """Kiểm tra nhanh kết nối & xác thực API key (không in key)."""
    api_key, resolved_base_url, resolved_model = _resolve_vlm_config(model_name, base_url)
    if not api_key:
        raise RuntimeError("Thiếu API key trong môi trường hoặc tệp .env.")

    if resolved_base_url:
        payload = {
            "model": resolved_model,
            "temperature": 0.0,
            "max_tokens": 32,
            "messages": [{"role": "user", "content": 'Trả về JSON: {"ok": true}'}],
        }
        data = _post_openai_chat_completions(
            api_key=api_key,
            base_url=resolved_base_url,
            payload=payload,
            timeout_s=30,
            max_retries=1,
        )
        content = _extract_message_text(((data.get("choices") or [{}])[0].get("message") or {}).get("content"))
        return {
            "ok": True,
            "backend": "openai_compatible",
            "base_url": resolved_base_url,
            "model_requested": resolved_model,
            "model_returned": data.get("model"),
            "response_preview": content.strip(),
            "usage": data.get("usage"),
        }

    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    resp = client.models.generate_content(
        model=resolved_model,
        contents='Trả về JSON: {"ok": true}',
        config=types.GenerateContentConfig(temperature=0.0, response_mime_type="application/json"),
    )
    return {
        "ok": True,
        "backend": "google_genai",
        "base_url": "https://generativelanguage.googleapis.com",
        "model_requested": resolved_model,
        "model_returned": resolved_model,
        "response_preview": (resp.text or "").strip(),
        "usage": None,
    }


def main() -> None:
    if load_dotenv is not None:
        load_dotenv(ROOT_DIR / ".env", override=False)

    default_model = os.environ.get("VLM_MODEL") or os.environ.get("OPENAI_MODEL") or DEFAULT_VLM_MODEL
    default_base_url = os.environ.get("VLM_BASE_URL") or os.environ.get("OPENAI_BASE_URL") or ""

    parser = argparse.ArgumentParser(
        description="Document-AI: Render 12 BCTC PDF scan, trích xuất VLM + Constraint Re-prompt & chấm Ablation."
    )
    parser.add_argument("--check-api", action="store_true", help="Kiểm tra nhanh kết nối API key và model VLM.")
    parser.add_argument("--render-only", action="store_true", help="Chỉ render ảnh PNG trang CĐKT vào data/tmp_pages/ (không gọi VLM).")
    parser.add_argument("--extract", action="store_true", help="Render PNG + gọi VLM trích xuất & xuất log + data/v2/*_draft.csv.")
    parser.add_argument("--skip-draft-csv", action="store_true", help="Khi chạy --extract, chỉ ghi log runs JSON để chấm Ablation mà không ghi đè data/v2/*_draft.csv.")
    parser.add_argument("--eval-ablation", action="store_true", help="Chấm Ablation Zero-shot vs Constraint Re-prompt xuất data/vlm_extraction_eval.csv.")
    parser.add_argument("--include-v1", action="store_true", help="Trích thêm cả 4 chỉ tiêu BCKQKD/BCLCTT (tổng 96 ô) để đối chiếu.")
    parser.add_argument("--dpi", type=int, default=200, help="Độ phân giải render PNG (mặc định: 200).")
    parser.add_argument("--model", default=default_model, help=f"Tên model VLM (mặc định: {default_model}).")
    parser.add_argument("--base-url", default=default_base_url, help="Base URL OpenAI-compatible (bỏ trống để dùng Google Gemini SDK).")
    parser.add_argument("--tickers", nargs="*", help="Lọc chạy thử theo mã (vd: --tickers MWG DGW).")
    parser.add_argument("--no-embeddings", action="store_true", help="Tắt multilingual-e5-small khi đối chiếu tên dòng.")
    args = parser.parse_args()

    if args.check_api:
        info = kiem_tra_ket_noi_api(model_name=args.model, base_url=args.base_url or None)
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return

    selected_reports = [
        r for r in BCTC_REPORTS
        if not args.tickers or r.ma_ck in {t.upper() for t in args.tickers}
    ]

    if args.render_only:
        total_pngs = 0
        for spec in selected_reports:
            pdf_path = resolve_pdf_path(spec)
            pages = list(spec.cdkt_pages) + (list(spec.kqkd_pages) + list(spec.lctt_pages) if args.include_v1 else [])
            rendered = render_pdf_pages(pdf_path, pages, DEFAULT_TMP_PAGES_DIR, f"{spec.ma_ck}_{spec.nam}", dpi=args.dpi)
            total_pngs += len(rendered)
            print(f"[OK] {spec.ma_ck} {spec.nam}: rendered {len(rendered)} trang -> {DEFAULT_TMP_PAGES_DIR}")
        print(f"Hoàn tất render {total_pngs} ảnh PNG.")
        return

    if args.extract:
        reset_usage_totals()
        matcher = _SemanticAliasMatcher(use_embeddings=not args.no_embeddings)
        all_results: list[dict[str, Any]] = []
        for spec in selected_reports:
            pdf_path = resolve_pdf_path(spec)
            pages = list(spec.cdkt_pages) + (list(spec.kqkd_pages) + list(spec.lctt_pages) if args.include_v1 else [])
            rendered = render_pdf_pages(pdf_path, pages, DEFAULT_TMP_PAGES_DIR, f"{spec.ma_ck}_{spec.nam}", dpi=args.dpi)
            print(f"[VLM] Đang trích {spec.ma_ck} {spec.nam} ({len(rendered)} trang | model={args.model})...")
            res = extract_single_report(
                spec=spec,
                rendered_pages=rendered,
                matcher=matcher,
                include_v1=args.include_v1,
                model_name=args.model,
                base_url=args.base_url or None,
            )
            all_results.append(res)
            status = "PASS" if res["final_check"]["hop_le"] else f"CHECK_FAILED ({res['final_check']['loi']})"
            print(f"  -> {spec.ma_ck} {spec.nam}: reprompted={res['reprompted']} | {status}")

        DEFAULT_RUNS_LOG.parent.mkdir(parents=True, exist_ok=True)
        DEFAULT_RUNS_LOG.write_text(json.dumps(all_results, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[DONE] Đã lưu log VLM tại {DEFAULT_RUNS_LOG}")
        print(f"[USAGE] {json.dumps(get_usage_totals(), ensure_ascii=False)}")
        if not args.skip_draft_csv:
            so_path, ng_path = xuat_ban_nhap_v2(all_results)
            print(f"[DONE] Đã xuất bản nháp giao Hưng: {so_path} và {ng_path}")
        return

    if args.eval_ablation:
        metrics = ALL_V2_METRICS if args.include_v1 else CDKT_METRICS
        df_eval = cham_ablation_vlm(eval_metrics=metrics)
        print(df_eval.to_string(index=False))
        print(f"[DONE] Đã ghi bảng Ablation tại {DEFAULT_EVAL_CSV}")
        return

    parser.print_help()


if __name__ == "__main__":
    main()
