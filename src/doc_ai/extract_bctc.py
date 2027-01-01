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
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import re
import threading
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


from .luat_kiem_tra_tt200 import (
    ALL_TABLES,
    chay_kiem_thu_tiem_loi,
    kiem_dinh_bo_bctc,
    kiem_dinh_mot_bao_cao,
)
from .tt200_schema import (
    CDKT_ROUND0_CODES,
    CDKT_VCSH_ALL_DRILLDOWN_CODES,
    KQKD_ROUND0_CODES,
    LCTT_ROUND0_CODES,
    POSITIVE_NORMALIZED_METRICS,
    normalize_tt200_code,
)

ROOT_DIR = Path(__file__).resolve().parents[2]
DEFAULT_PDF_DIR = ROOT_DIR / "data" / "BCTC_raw_pdf"
DEFAULT_TMP_PAGES_DIR = ROOT_DIR / "data" / "tmp_pages"
DEFAULT_DANH_MUC = ROOT_DIR / "data" / "danh_muc.csv"
DEFAULT_V1_DIR = ROOT_DIR / "data" / "v1"
DEFAULT_V2_DIR = ROOT_DIR / "data" / "v2"
DEFAULT_V3_DIR = ROOT_DIR / "data" / "v3"
DEFAULT_TT200_CACHE_DIR = DEFAULT_TMP_PAGES_DIR / "tt200_cache"
DEFAULT_RUNS_LOG = DEFAULT_TMP_PAGES_DIR / "vlm_extraction_runs.json"
DEFAULT_FULL_EXTRACTED_JSON = DEFAULT_TMP_PAGES_DIR / "bctc_full_extracted.json"
DEFAULT_AUDIT_FLAGS_CSV = DEFAULT_V2_DIR / "audit_flags_draft.csv"
DEFAULT_EVAL_CSV = ROOT_DIR / "data" / "vlm_extraction_eval.csv"

DEFAULT_VLM_MODEL = "gemini-2.5-flash"
EMBEDDING_MODEL_NAME = "intfloat/multilingual-e5-small"

CDKT_METRICS = ("tong_tai_san", "no_phai_tra", "von_chu_so_huu", "hang_ton_kho")
V1_METRICS = ("doanh_thu_thuan", "loi_nhuan_gop", "loi_nhuan_sau_thue", "tien_thuan_hdkd")
CDKT_EXTENDED_METRICS = (
    "tai_san_ngan_han",
    "tien_va_tuong_duong_tien",
    "dau_tu_tc_ngan_han",
    "hang_ton_kho",
    "tong_tai_san",
    "no_phai_tra",
    "no_ngan_han",
    "vay_ngan_han",
    "vay_dai_han",
    "von_chu_so_huu",
)
KQKD_EXTENDED_METRICS = (
    "doanh_thu_thuan",
    "gia_von_hang_ban",
    "loi_nhuan_gop",
    "chi_phi_lai_vay",
    "loi_nhuan_truoc_thue",
    "loi_nhuan_sau_thue",
)
LCTT_EXTENDED_METRICS = (
    "khau_hao_tscd",
    "tien_thuan_hdkd",
    "mua_sam_tscd",
)
EXTENDED_METRICS_19 = CDKT_EXTENDED_METRICS + KQKD_EXTENDED_METRICS + LCTT_EXTENDED_METRICS
ALL_V2_METRICS = EXTENDED_METRICS_19

# Ánh xạ mã số Thông tư 200 theo đúng loại báo cáo (tránh đụng độ mã 10, 11, 20, 21, 23, 50 giữa KQKD & LCTT)
TT200_CDKT_CODES: dict[str, str] = {
    "100": "tai_san_ngan_han",
    "110": "tien_va_tuong_duong_tien",
    "120": "dau_tu_tc_ngan_han",
    "140": "hang_ton_kho",
    "270": "tong_tai_san",
    "300": "no_phai_tra",
    "310": "no_ngan_han",
    "320": "vay_ngan_han",
    "338": "vay_dai_han",
    "400": "von_chu_so_huu",
}
TT200_KQKD_CODES: dict[str, str] = {
    "10": "doanh_thu_thuan",
    "11": "gia_von_hang_ban",
    "20": "loi_nhuan_gop",
    "23": "chi_phi_lai_vay",
    "50": "loi_nhuan_truoc_thue",
    "60": "loi_nhuan_sau_thue",
}
TT200_LCTT_CODES: dict[str, str] = {
    "02": "khau_hao_tscd",
    "20": "tien_thuan_hdkd",
    "21": "mua_sam_tscd",
}

METRIC_DISPLAY_INFO: dict[str, tuple[str, str, str]] = {
    # ma_chuan: (ten_bang, ten_dong_chuan, ma_so)
    "tai_san_ngan_han": ("Bảng cân đối kế toán hợp nhất", "Tài sản ngắn hạn (Mã 100)", "100"),
    "tien_va_tuong_duong_tien": ("Bảng cân đối kế toán hợp nhất", "Tiền và các khoản tương đương tiền (Mã 110)", "110"),
    "dau_tu_tc_ngan_han": ("Bảng cân đối kế toán hợp nhất", "Đầu tư tài chính ngắn hạn (Mã 120)", "120"),
    "hang_ton_kho": ("Bảng cân đối kế toán hợp nhất", "Hàng tồn kho (Mã 140)", "140"),
    "tong_tai_san": ("Bảng cân đối kế toán hợp nhất", "Tổng cộng tài sản (Mã 270)", "270"),
    "no_phai_tra": ("Bảng cân đối kế toán hợp nhất", "Nợ phải trả (Mã 300)", "300"),
    "no_ngan_han": ("Bảng cân đối kế toán hợp nhất", "Nợ ngắn hạn (Mã 310)", "310"),
    "vay_ngan_han": ("Bảng cân đối kế toán hợp nhất", "Vay và nợ thuê tài chính ngắn hạn (Mã 320)", "320"),
    "vay_dai_han": ("Bảng cân đối kế toán hợp nhất", "Vay và nợ thuê tài chính dài hạn (Mã 338)", "338"),
    "von_chu_so_huu": ("Bảng cân đối kế toán hợp nhất", "Vốn chủ sở hữu (Mã 400)", "400"),
    "doanh_thu_thuan": (
        "Báo cáo kết quả hoạt động kinh doanh hợp nhất",
        "Doanh thu thuần về bán hàng và cung cấp dịch vụ (Mã 10)",
        "10",
    ),
    "gia_von_hang_ban": (
        "Báo cáo kết quả hoạt động kinh doanh hợp nhất",
        "Giá vốn hàng bán và dịch vụ cung cấp (Mã 11)",
        "11",
    ),
    "loi_nhuan_gop": (
        "Báo cáo kết quả hoạt động kinh doanh hợp nhất",
        "Lợi nhuận gộp về bán hàng và cung cấp dịch vụ (Mã 20)",
        "20",
    ),
    "chi_phi_lai_vay": (
        "Báo cáo kết quả hoạt động kinh doanh hợp nhất",
        "Trong đó: Chi phí lãi vay (Mã 23)",
        "23",
    ),
    "loi_nhuan_truoc_thue": (
        "Báo cáo kết quả hoạt động kinh doanh hợp nhất",
        "Tổng lợi nhuận kế toán trước thuế (Mã 50)",
        "50",
    ),
    "loi_nhuan_sau_thue": (
        "Báo cáo kết quả hoạt động kinh doanh hợp nhất",
        "Lợi nhuận/(lỗ) sau thuế TNDN (Mã 60, toàn doanh nghiệp)",
        "60",
    ),
    "khau_hao_tscd": (
        "Báo cáo lưu chuyển tiền tệ hợp nhất",
        "Khấu hao TSCĐ và BĐSĐT (Mã 02)",
        "02",
    ),
    "tien_thuan_hdkd": (
        "Báo cáo lưu chuyển tiền tệ hợp nhất",
        "Lưu chuyển tiền thuần từ/(sử dụng vào) hoạt động kinh doanh (Mã 20)",
        "20",
    ),
    "mua_sam_tscd": (
        "Báo cáo lưu chuyển tiền tệ hợp nhất",
        "Tiền chi để mua sắm, xây dựng TSCĐ (Mã 21)",
        "21",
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
    ReportSpec("MWG", 2023, "MWG_2023_BCTC_HN_KT.pdf", "20240320---mwg---bctc-hop-nhat-kiem-toan-nam-2023.pdf.pdf", (7, 8), (9,), (10, 11)),
    ReportSpec("MWG", 2024, "MWG_2024_BCTC_HN_KT.pdf", "821b68c3835c8f3045f95798fa4df401.pdf.pdf", (7, 8), (9,), (10, 11)),
    ReportSpec("MWG", 2025, "MWG_2025_BCTC_HN_KT.pdf", "8d2c28cb4822955f98e31dcfe587f1d7.pdf.pdf", (7, 8), (9,), (10, 11)),
    ReportSpec("FRT", 2023, "FRT_2023_BCTC_HN_KT.pdf", "20240307_FRT_Bao_cao_tai_chinh_Hop_nhat_kiem_toan_nam_2023_signed_91738a5612.pdf.pdf", (9, 10), (11,), (12,)),
    ReportSpec("FRT", 2024, "FRT_2024_BCTC_HN_KT.pdf", "20250307_FRT_BCTC_kiem_toan_hop_nhat_nam_2024_signed_82d4abdc52.pdf.pdf", (9, 10), (11,), (12,)),
    ReportSpec("FRT", 2025, "FRT_2025_BCTC_HN_KT.pdf", "20260326_FRT_BCTC_Hop_nhat_da_kiem_toan_nam_2025_signed_1a099dc8af.pdf.pdf", (9, 10), (11,), (12,)),
    ReportSpec("PNJ", 2023, "PNJ_2023_BCTC_HN_KT.pdf", "14b-20240326-PNJ-BCTC-nam-2023-da-duoc-kiem-toan-Hop-nhat.pdf.pdf", (7, 8, 9), (10, 11), (12, 13)),
    ReportSpec("PNJ", 2024, "PNJ_2024_BCTC_HN_KT.pdf", "16b-20250328-PNJ-BCTC-nam-2024-da-duoc-kiem-toan-boi-PwC-Hop-nhat_Signed.pdf.pdf", (7, 8, 9), (10,), (11,)),
    ReportSpec("PNJ", 2025, "PNJ_2025_BCTC_HN_KT.pdf", "21b-20260319-PNJ-BCTC-kiem-toan-nam-2025-Hop-nhat-VN-EN.pdf.pdf", (7, 8, 9), (10,), (11,)),
    ReportSpec("DGW", 2023, "DGW_2023_BCTC_HN_KT.pdf", "báo-cáo-tài-chính-hợp-nhất-năm-2023-sau-kiểm-toán.pdf", (7, 8, 9), (10, 11), (12, 13)),
    ReportSpec("DGW", 2024, "DGW_2024_BCTC_HN_KT.pdf", "báo-cáo-tài-chính-hợp-nhất-năm-2024-sau-kiểm-toán.pdf", (7, 8, 9), (10, 11), (12, 13)),
    ReportSpec("DGW", 2025, "DGW_2025_BCTC_HN_KT.pdf", "báo-cáo-tài-chính-hợp-nhất-năm-2025-sau-kiểm-toán.pdf", (7, 8, 9), (10, 11), (12, 13)),
)

# 23 BCTC hợp nhất mở rộng (kiểm định trực quan header từng trang PDF 1-indexed)
# LƯU Ý: FPT_2024_BCTC_HN_KT.pdf là BCTC RIÊNG (B01-DN, 47 trang) -> bỏ qua và suy xuất từ cột năm trước của FPT_2025!
EXTENDED_BCTC_REPORTS: tuple[ReportSpec, ...] = (
    ReportSpec("BMP", 2023, "BMP_2023_BCTC_HN_KT.pdf", "BMP_2023_BCTC_HN_KT.pdf", (7, 8, 9, 10), (11,), (12, 13)),
    ReportSpec("BMP", 2024, "BMP_2024_BCTC_HN_KT.pdf", "BMP_2024_BCTC_HN_KT.pdf", (7, 8, 9, 10), (11,), (12, 13)),
    ReportSpec("BMP", 2025, "BMP_2025_BCTC_HN_KT.pdf", "BMP_2025_BCTC_HN_KT.pdf", (7, 8, 9, 10), (11,), (12, 13)),
    ReportSpec("FPT", 2023, "FPT_2023_BCTC_HN_KT.pdf", "FPT_2023_BCTC_HN_KT.pdf", (9, 10, 11, 12), (13,), (14, 15)),
    ReportSpec("FPT", 2025, "FPT_2025_BCTC_HN_KT.pdf", "FPT_2025_BCTC_HN_KT.pdf", (8, 9, 10, 11), (12,), (13, 14)),
    ReportSpec("GMD", 2023, "GMD_2023_BCTC_HN_KT.pdf", "GMD_2023_BCTC_HN_KT.pdf", (6, 7, 8, 9), (10,), (11, 12)),
    ReportSpec("GMD", 2024, "GMD_2024_BCTC_HN_KT.pdf", "GMD_2024_BCTC_HN_KT.pdf", (6, 7, 8, 9), (10,), (11, 12)),
    ReportSpec("GMD", 2025, "GMD_2025_BCTC_HN_KT.pdf", "GMD_2025_BCTC_HN_KT.pdf", (6, 7, 8, 9), (10,), (11, 12)),
    ReportSpec("MSN", 2023, "MSN_2023_BCTC_HN_KT.pdf", "MSN_2023_BCTC_HN_KT.pdf", (7, 8, 9, 10), (11, 12), (13, 14)),
    ReportSpec("MSN", 2024, "MSN_2024_BCTC_HN_KT.pdf", "MSN_2024_BCTC_HN_KT.pdf", (7, 8, 9, 10), (11, 12), (13, 14)),
    ReportSpec("MSN", 2025, "MSN_2025_BCTC_HN_KT.pdf", "MSN_2025_BCTC_HN_KT.pdf", (7, 8, 9, 10), (11, 12), (13, 14)),
    ReportSpec("PET", 2023, "PET_2023_BCTC_HN_KT.pdf", "PET_2023_BCTC_HN_KT.pdf", (7, 8, 9), (10,), (11,)),
    ReportSpec("PET", 2024, "PET_2024_BCTC_HN_KT.pdf", "PET_2024_BCTC_HN_KT.pdf", (7, 8, 9), (10,), (11,)),
    ReportSpec("PET", 2025, "PET_2025_BCTC_HN_KT.pdf", "PET_2025_BCTC_HN_KT.pdf", (8, 9, 10), (11,), (12,)),
    ReportSpec("REE", 2023, "REE_2023_BCTC_HN_KT.pdf", "REE_2023_BCTC_HN_KT.pdf", (11, 12, 13), (14, 15), (16, 17)),
    ReportSpec("REE", 2024, "REE_2024_BCTC_HN_KT.pdf", "REE_2024_BCTC_HN_KT.pdf", (9, 10, 11), (12, 13), (14, 15)),
    ReportSpec("REE", 2025, "REE_2025_BCTC_HN_KT.pdf", "REE_2025_BCTC_HN_KT.pdf", (9, 10, 11), (12, 13), (14, 15)),
    ReportSpec("VHM", 2023, "VHM_2023_BCTC_HN_KT.pdf", "VHM_2023_BCTC_HN_KT.pdf", (9, 10, 11, 12), (13, 14), (15, 16, 17)),
    ReportSpec("VHM", 2024, "VHM_2024_BCTC_HN_KT.pdf", "VHM_2024_BCTC_HN_KT.pdf", (12, 13, 14, 15), (16, 17), (18, 19, 20)),
    ReportSpec("VHM", 2025, "VHM_2025_BCTC_HN_KT.pdf", "VHM_2025_BCTC_HN_KT.pdf", (9, 10, 11, 12), (13, 14), (15, 16, 17)),
    ReportSpec("VNM", 2023, "VNM_2023_BCTC_HN_KT.pdf", "VNM_2023_BCTC_HN_KT.pdf", (7, 8, 9), (10, 11), (12, 13, 14)),
    ReportSpec("VNM", 2024, "VNM_2024_BCTC_HN_KT.pdf", "VNM_2024_BCTC_HN_KT.pdf", (7, 8, 9), (10, 11), (12, 13, 14)),
    ReportSpec("VNM", 2025, "VNM_2025_BCTC_HN_KT.pdf", "VNM_2025_BCTC_HN_KT.pdf", (7, 8, 9), (10, 11), (12, 13, 14)),
)

SKIPPED_SEPARATE_REPORTS: dict[tuple[str, int], str] = {
    ("FPT", 2024): "BCTC Riêng (B01-DN, 47 trang), tổng hợp số hợp nhất 2024 từ cột so sánh năm trước của FPT_2025_BCTC_HN_KT.pdf",
}

ALL_TICKER_METADATA: dict[str, tuple[str, str, str]] = {
    "BMP": ("CTCP Nhựa Bình Minh", "Nhựa Bình Minh; BMP; Binh Minh Plastics", "Sàn HOSE; BCTC kiểm toán hợp nhất 2023-2025"),
    "DGW": ("CTCP Thế Giới Số", "Digiworld; DGW; Thế Giới Số", "Sàn HOSE; BCTC kiểm toán hợp nhất 2023-2025"),
    "FPT": ("CTCP FPT", "FPT; Tập đoàn FPT; FPT Corp; FPT Corporation", "Sàn HOSE; BCTC kiểm toán hợp nhất 2023-2025 (2024 trích từ cột so sánh FPT 2025)"),
    "FRT": ("CTCP Bán lẻ Kỹ thuật số FPT", "FPT Retail; Long Châu; FRT; FPT Shop; Bán lẻ FPT", "Sàn HOSE; BCTC kiểm toán hợp nhất 2023-2025"),
    "GMD": ("CTCP Gemadept", "Gemadept; GMD; Cảng Gemadept", "Sàn HOSE; BCTC kiểm toán hợp nhất 2023-2025"),
    "MSN": ("CTCP Tập đoàn Masan", "Masan; MSN; Masan Group; Tập đoàn Masan", "Sàn HOSE; BCTC kiểm toán hợp nhất 2023-2025"),
    "MWG": ("CTCP Đầu tư Thế Giới Di Động", "Thế Giới Di Động; TGDĐ; MWG; Mobile World; Bách Hóa Xanh; Điện Máy Xanh", "Sàn HOSE; BCTC kiểm toán hợp nhất 2023-2025"),
    "PET": ("Tổng Công ty Cổ phần Dịch vụ Tổng hợp Dầu khí", "Petrosetco; PET; Dịch vụ Tổng hợp Dầu khí", "Sàn HOSE; BCTC kiểm toán hợp nhất 2023-2025"),
    "PNJ": ("CTCP Vàng bạc Đá quý Phú Nhuận", "Phú Nhuận Jewelry; PNJ; Vàng bạc Đá quý Phú Nhuận; Vàng Phú Nhuận", "Sàn HOSE; BCTC kiểm toán hợp nhất 2023-2025"),
    "REE": ("CTCP Cơ Điện Lạnh", "REE; Cơ Điện Lạnh; REE Corp", "Sàn HOSE; BCTC kiểm toán hợp nhất 2023-2025 (Unseen Test)"),
    "VHM": ("CTCP Vinhomes", "Vinhomes; VHM; CTCP Vinhomes", "Sàn HOSE; BCTC kiểm toán hợp nhất 2023-2025"),
    "VNM": ("CTCP Sữa Việt Nam", "Vinamilk; VNM; Sữa Việt Nam", "Sàn HOSE; BCTC kiểm toán hợp nhất 2023-2025 (Unseen Test)"),
}

UNSEEN_TEST_TICKERS: tuple[str, ...] = ("VNM", "REE")
ALL_12_TICKERS: tuple[str, ...] = (
    "BMP", "DGW", "FPT", "FRT", "GMD", "MSN", "MWG", "PET", "PNJ", "REE", "VHM", "VNM",
)
_STANDARD_PDF_NAME_RE = re.compile(r"^([A-Z0-9]{2,5})_(\d{4})_BCTC_HN_KT\.pdf$")


def discover_all_pdf_reports(pdf_dir: Path = DEFAULT_PDF_DIR) -> list[ReportSpec]:
    """Tự động phát hiện các PDF hợp nhất chuẩn `{MA}_{NAM}_BCTC_HN_KT.pdf` (bỏ qua BCTC riêng trong `SKIPPED_SEPARATE_REPORTS`)."""
    known_by_key = {
        (spec.ma_ck.upper(), int(spec.nam)): spec
        for spec in (*BCTC_REPORTS, *EXTENDED_BCTC_REPORTS)
    }
    discovered: list[ReportSpec] = []
    if not pdf_dir.is_dir():
        return sorted(known_by_key.values(), key=lambda s: (s.ma_ck, s.nam))
    for path in sorted(pdf_dir.glob("*.pdf")):
        match = _STANDARD_PDF_NAME_RE.match(path.name)
        if not match:
            continue
        ma_ck = match.group(1).upper()
        nam = int(match.group(2))
        if (ma_ck, nam) in SKIPPED_SEPARATE_REPORTS:
            continue
        if (ma_ck, nam) in known_by_key:
            discovered.append(known_by_key[(ma_ck, nam)])
        else:
            discovered.append(
                ReportSpec(
                    ma_ck=ma_ck,
                    nam=nam,
                    standard_pdf_name=path.name,
                    legacy_pdf_name=path.name,
                    cdkt_pages=(5, 6, 7, 8, 9, 10),
                    kqkd_pages=(8, 9, 10, 11),
                    lctt_pages=(9, 10, 11, 12, 13),
                )
            )
    return sorted(discovered, key=lambda s: (s.ma_ck, s.nam))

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


VLM_TT200_SYSTEM_PROMPT = """Bạn là chuyên gia kiểm toán Việt Nam đọc BCTC HỢP NHẤT chuẩn Thông tư 200/202 (EY, PwC, KPMG) từ ảnh scan.
Trả về DUY NHẤT một đối tượng JSON theo đúng cấu trúc:
{
  "metadata": {
    "ten_bang": "BẢNG CÂN ĐỐI KẾ TOÁN HỢP NHẤT",
    "mau_so_bieu": "B01-DN/HN",
    "don_vi_goc": "dong",
    "tieu_de_cot_nam_nay": "Số cuối năm",
    "tieu_de_cot_nam_truoc": "Số đầu năm",
    "trang_pdf": [7, 8]
  },
  "rows": [
    {
      "ma_so": "270",
      "ten_dong_goc": "TỔNG CỘNG TÀI SẢN",
      "nam_nay_text": "83.945.619.612.034",
      "nam_nay_so": 83945619612034,
      "nam_truoc_text": "70.437.775.721.604",
      "nam_truoc_so": 70437775721604,
      "don_vi": "dong",
      "trang_pdf": 7
    }
  ]
}

QUY TẮC BẮT BUỘC:
1. Đọc ĐỒNG THỜI CẢ HAI CỘT: `nam_nay` (cột Số cuối năm / Năm nay / 31/12/N) và `nam_truoc` (cột Số đầu năm / Năm trước / 31/12/N-1). Chép đúng tiêu đề cột vào `metadata`.
2. Đọc chính xác tên bảng đầy đủ và mẫu số biểu (`B01-DN/HN`, `B02-DN/HN`, `B03-DN/HN`) ở góc phải trên cùng. Nếu là báo cáo riêng không phải hợp nhất vẫn phải chép đúng nguyên văn (KHÔNG tự thêm `/HN`).
3. Giữ nguyên dấu ngoặc đơn `(...)` trong `*_text` và đặt số âm trong `*_so`, ví dụ `"(42.388.528.779)"` -> `-42388528779`. Tuyệt đối KHÔNG tự bỏ dấu ngoặc của chi phí hay Mã 51, 52.
4. Nếu ô in dấu gạch ngang `-`, `–`, `—` (không phát sinh): ghi `*_text: "-"` và `*_so: 0`.
5. Bỏ qua các dòng tổng phụ KHÔNG có `ma_so` (không gộp/đoán mã cho dòng không có mã số).
6. Chép chính xác từng chữ số, không bỏ sót chữ số, kiểm tra mỗi nhóm nghìn đủ đúng 3 chữ số.
7. Đơn vị ở góc phải bảng: "VND"/"đồng" -> `"dong"`; "triệu đồng" -> `"trieu_dong"`; "nghìn đồng" -> `"nghin_dong"`.
8. Phân biệt tuyệt đối Mã 60 (LNST toàn doanh nghiệp hợp nhất) với Mã 61 (cổ đông công ty mẹ) và Mã 62 (không kiểm soát).
9. Nếu trên Bảng CĐKT không có mục Nợ dài hạn (Mã 300 == Mã 310), hoặc không có dòng Mã 120 / Mã 320 / Mã 338, KHÔNG bỏ trống mà ghi rõ nếu thực sự không có phát sinh (vd. `nam_nay_text: "-"`, `nam_nay_so: 0`)."""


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
    """Chuẩn hóa dòng kế toán EY/PwC/KPMG về 1 trong 19 `ma_chuan` chuẩn Thông tư 200.

    Bắt buộc phân biệt nghiêm ngặt theo `(loại báo cáo, ma_so)` vì các mã
    `10, 11, 20, 21, 23, 50` trùng số giữa BCKQKD và BCLCTT.
    """
    raw_code = re.sub(r"[^\d]", "", str(ma_so or ""))
    bang_norm = _normalize_text(ten_bang or "")
    dong_norm = _normalize_text(ten_dong_goc or "")

    # Chặn tuyệt đối Mã 61/62 (LNST cổ đông công ty mẹ / không kiểm soát) và mã con hàng tồn kho 141/149
    if raw_code in {"61", "62", "141", "149"}:
        return None
    if "co dong cong ty me" in dong_norm or "khong kiem soat" in dong_norm or "du phong giam gia" in dong_norm:
        return None

    is_cdkt = any(k in bang_norm for k in ("can doi ke toan", "balance sheet", "tinh hinh tai chinh"))
    is_kqkd = any(k in bang_norm for k in ("ket qua", "income statement", "hoat dong kinh doanh"))
    is_lctt = any(k in bang_norm for k in ("luu chuyen tien te", "cash flow"))

    # Pad 2 chữ số cho mã 1 chữ số của KQKD/LCTT (vd. "2" -> "02")
    code = raw_code.zfill(2) if (len(raw_code) == 1 and (is_kqkd or is_lctt)) else raw_code

    # Tầng 1: Đối chiếu cứng theo cặp (loại bảng, Mã số TT200)
    if is_cdkt:
        return TT200_CDKT_CODES.get(code)
    if is_kqkd and not is_lctt:
        return TT200_KQKD_CODES.get(code)
    if is_lctt and not is_kqkd:
        return TT200_LCTT_CODES.get(code)

    # Khi thiếu ten_bang: phân biệt an toàn các mã không trùng và kiểm nhãn chặt với mã trùng (11, 20, 21, 23, 50, 10)
    if code in TT200_CDKT_CODES:
        return TT200_CDKT_CODES[code]
    if code == "60":
        return "loi_nhuan_sau_thue" if ("loi nhuan" in dong_norm or "profit" in dong_norm or not dong_norm) else None
    if code == "02":
        return "khau_hao_tscd" if ("khau hao" in dong_norm or "depreciation" in dong_norm or "amort" in dong_norm) else None
    if code == "10":
        return "doanh_thu_thuan" if ("doanh thu" in dong_norm or "revenue" in dong_norm or "sales" in dong_norm) else None
    if code == "11":
        return "gia_von_hang_ban" if ("gia von" in dong_norm or "cost of goods" in dong_norm or "cost of sales" in dong_norm) else None
    if code == "20":
        if "tien" in dong_norm or "luu chuyen" in dong_norm or "operating cash" in dong_norm or "operating activities" in dong_norm:
            return "tien_thuan_hdkd"
        if "loi nhuan gop" in dong_norm or "lai gop" in dong_norm or "gross profit" in dong_norm:
            return "loi_nhuan_gop"
        return None
    if code == "21":
        if "mua sam" in dong_norm or "tscd" in dong_norm or "tai san co dinh" in dong_norm or "fixed assets" in dong_norm or "capex" in dong_norm:
            return "mua_sam_tscd"
        return None
    if code == "23":
        if "lai vay" in dong_norm or "interest expense" in dong_norm:
            return "chi_phi_lai_vay"
        return None
    if code == "50":
        if "truoc thue" in dong_norm or "profit before tax" in dong_norm:
            return "loi_nhuan_truoc_thue"
        return None

    # Tầng 2: Đối chiếu tên dòng + embedding similarity (chỉ khi không có mã trùng)
    local_matcher = matcher or _SemanticAliasMatcher(use_embeddings=False)
    allowed: tuple[str, ...] | None = None
    if is_cdkt:
        allowed = CDKT_EXTENDED_METRICS
    elif is_kqkd:
        allowed = KQKD_EXTENDED_METRICS
    elif is_lctt:
        allowed = LCTT_EXTENDED_METRICS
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


def _parse_vlm_json_any(raw_text: str) -> Any:
    cleaned = _strip_json_fences(raw_text)
    return json.loads(cleaned)


def _parse_vlm_json_array(raw_text: str) -> list[dict[str, Any]]:
    data = _parse_vlm_json_any(raw_text)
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


_USAGE_LOCK = threading.Lock()
_USAGE_TOTALS: dict[str, int] = {
    "requests": 0,
    "prompt_tokens": 0,
    "completion_tokens": 0,
    "total_tokens": 0,
}


def reset_usage_totals() -> None:
    with _USAGE_LOCK:
        for k in _USAGE_TOTALS:
            _USAGE_TOTALS[k] = 0


def get_usage_totals() -> dict[str, int]:
    with _USAGE_LOCK:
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
                with _USAGE_LOCK:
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
    """Mã hóa ảnh sang `data:image/...;base64,...`; nén JPEG `quality=90` nếu > 600 KB để tối ưu băng thông & tránh HTTP 413."""
    raw_bytes = img_path.read_bytes()
    if len(raw_bytes) > 600_000:
        try:
            import pymupdf

            pix = pymupdf.Pixmap(str(img_path))
            jpg_bytes = pix.tobytes("jpeg", jpg_quality=90)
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
    system_prompt: str | None = None,
    parse_as_array: bool = True,
    reasoning_effort: str | None = "low",
    max_tokens: int = 8192,
    timeout_s: int = 180,
) -> Any:
    """Gọi Vision LLM qua endpoint OpenAI-compatible (`/chat/completions`)."""
    user_content: list[dict[str, Any]] = [{"type": "text", "text": user_prompt}]
    for page_num, img_path in image_paths:
        user_content.append({"type": "text", "text": f"[Ảnh trang PDF số {page_num}]"})
        user_content.append(
            {"type": "image_url", "image_url": {"url": _encode_image_data_url(img_path)}}
        )

    payload: dict[str, Any] = {
        "model": model_name,
        "temperature": 0.0,
        "max_tokens": max_tokens,
        "messages": [
            {"role": "system", "content": system_prompt or VLM_SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
    }
    if reasoning_effort:
        payload["reasoning_effort"] = reasoning_effort
    data = _post_openai_chat_completions(
        api_key=api_key,
        base_url=base_url,
        payload=payload,
        timeout_s=timeout_s,
        max_retries=max_retries,
    )
    choices = data.get("choices") or []
    if not choices:
        return [] if parse_as_array else {}
    raw_text = _extract_message_text((choices[0].get("message") or {}).get("content"))
    if parse_as_array:
        return _parse_vlm_json_array(raw_text or "[]")
    return _parse_vlm_json_any(raw_text or "{}")


def _default_gemini_caller(
    image_paths: list[tuple[int, Path]],
    user_prompt: str,
    model_name: str | None = None,
    max_retries: int = 3,
    base_url: str | None = None,
    system_prompt: str | None = None,
    parse_as_array: bool = True,
    reasoning_effort: str | None = "low",
    max_tokens: int = 8192,
    timeout_s: int = 180,
) -> Any:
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
            system_prompt=system_prompt,
            parse_as_array=parse_as_array,
            reasoning_effort=reasoning_effort,
            max_tokens=max_tokens,
            timeout_s=timeout_s,
        )

    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    contents: list[Any] = [user_prompt]
    for page_num, img_path in image_paths:
        contents.append(f"[Ảnh trang PDF số {page_num}]")
        contents.append(types.Part.from_bytes(data=img_path.read_bytes(), mime_type="image/png"))

    config = types.GenerateContentConfig(
        system_instruction=system_prompt or VLM_SYSTEM_PROMPT,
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
            if parse_as_array:
                return _parse_vlm_json_array(resp.text or "[]")
            return _parse_vlm_json_any(resp.text or "{}")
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
        if ma_ct in POSITIVE_NORMALIZED_METRICS:
            gia_tri_dong = abs(gia_tri_dong)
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


# ==============================================================================
# Pipeline TT200 5 tầng: Đọc đủ 2 cột + Dòng thành phần + Targeted Re-prompt + Lazy VCSH
# ==============================================================================

_TABLE_PAGE_ATTR: dict[str, str] = {
    "cdkt": "cdkt_pages",
    "kqkd": "kqkd_pages",
    "lctt": "lctt_pages",
}
_TABLE_ROUND0_CODES: dict[str, tuple[str, ...]] = {
    "cdkt": CDKT_ROUND0_CODES,
    "kqkd": KQKD_ROUND0_CODES,
    "lctt": LCTT_ROUND0_CODES,
}
_TABLE_DISPLAY_NAMES: dict[str, str] = {
    "cdkt": "Bảng Cân đối Kế toán hợp nhất (B01-DN/HN)",
    "kqkd": "Báo cáo Kết quả Hoạt động Kinh doanh hợp nhất (B02-DN/HN)",
    "lctt": "Báo cáo Lưu chuyển Tiền tệ hợp nhất - gián tiếp (B03-DN/HN)",
}


def _pages_for_table(
    spec: ReportSpec,
    rendered_pages: list[tuple[int, Path]],
    bang: str,
) -> list[tuple[int, Path]]:
    target_nums = set(getattr(spec, _TABLE_PAGE_ATTR[bang]))
    return [(p, path) for p, path in rendered_pages if p in target_nums]


def _build_tt200_table_prompt(
    spec: ReportSpec,
    bang: str,
    *,
    vcsh_drilldown: bool = False,
    feedback_issues: list[dict[str, Any]] | None = None,
) -> str:
    codes = list(_TABLE_ROUND0_CODES[bang])
    if bang == "cdkt" and vcsh_drilldown:
        codes = list(dict.fromkeys(codes + list(CDKT_VCSH_ALL_DRILLDOWN_CODES)))

    header = (
        f"Công ty: {spec.ma_ck} | Năm tài chính: {spec.nam} | Bảng: {_TABLE_DISPLAY_NAMES[bang]}.\n"
        f"Các mã số TT200 cần trích xuất (cả 2 cột `nam_nay` và `nam_truoc`): {', '.join(codes)}.\n"
    )
    if bang == "cdkt" and not vcsh_drilldown:
        header += (
            "LƯU Ý: Vòng này CHƯA cần trích chi tiết các dòng con VCSH (411..422, 429, 411a, 421a, 421b); "
            "chỉ cần đọc 400, 410, 430.\n"
        )
    elif bang == "cdkt" and vcsh_drilldown:
        header += (
            "KÍCH HOẠT KHOANH VÙNG VCSH: Hãy đọc bổ sung ĐẦY ĐỦ các dòng con VCSH "
            f"({', '.join(CDKT_VCSH_ALL_DRILLDOWN_CODES)}) để kiểm 421 = 421a + 421b và 410 = tổng 411..422 + 429.\n"
        )
    elif bang == "kqkd":
        header += "LƯU Ý: Tuyệt đối KHÔNG cộng dòng 23 (Chi phí lãi vay); giữ nguyên dấu ngoặc của chi phí và Mã 51, 52.\n"
    elif bang == "lctt":
        header += "LƯU Ý: Bỏ qua các dòng tổng phụ KHÔNG có mã số; ô dấu '-' ghi `*_text: \"-\"`, `*_so: 0`.\n"

    if feedback_issues:
        lines = [f"- [{it.get('rule_id')}] {it.get('thong_diep')}" for it in feedback_issues]
        header += (
            "\nCẢNH BÁO KIỂM ĐỊNH CẦN ĐỌC LẠI CHÍNH XÁC:\n"
            + "\n".join(lines)
            + "\nHãy kiểm tra lại đúng cột năm nay vs năm trước, từng chữ số, dấu ngoặc đơn và trả về lại JSON đầy đủ của bảng này.\n"
        )
    return header


def _parse_vlm_tt200_payload(
    raw_payload: Any,
    bang: str,
    default_pages: tuple[int, ...],
) -> dict[str, Any]:
    if isinstance(raw_payload, dict):
        if "tables" in raw_payload and isinstance(raw_payload["tables"], dict) and bang in raw_payload["tables"]:
            tbl = raw_payload["tables"][bang]
            meta = dict(tbl.get("metadata") or {})
            rows = list(tbl.get("rows") or [])
        else:
            meta = dict(raw_payload.get("metadata") or {})
            rows = list(raw_payload.get("rows") or [])
    elif isinstance(raw_payload, list):
        meta = {}
        rows = list(raw_payload)
    else:
        meta = {}
        rows = []

    if not meta.get("trang_pdf"):
        meta["trang_pdf"] = list(default_pages)
    return {"metadata": meta, "rows": rows}


def _merge_tt200_table(
    existing_table: dict[str, Any],
    new_table: dict[str, Any],
    bang: str,
) -> dict[str, Any]:
    merged_meta = dict(existing_table.get("metadata") or {})
    for k, v in (new_table.get("metadata") or {}).items():
        if v not in (None, "", []):
            merged_meta[k] = v

    rows_by_code: dict[str, dict[str, Any]] = {}
    uncoded: list[dict[str, Any]] = []
    for row in existing_table.get("rows") or []:
        code = normalize_tt200_code(row.get("ma_so"), bang)
        if not code:
            uncoded.append(row)
        else:
            rows_by_code[code] = dict(row)

    for row in new_table.get("rows") or []:
        code = normalize_tt200_code(row.get("ma_so"), bang)
        if not code:
            uncoded.append(row)
        else:
            rows_by_code[code] = dict(row)

    return {"metadata": merged_meta, "rows": list(rows_by_code.values()) + uncoded}


def _audit_to_legacy_check(audit: dict[str, Any]) -> dict[str, Any]:
    hard_fails = audit.get("hard_fails") or []
    id_err = next(
        (f for f in hard_fails if f.get("rule_id") in {"CDKT_270_EQ_300_PLUS_400", "CDKT_440_EQ_300_PLUS_400", "CDKT_270_EQ_440"}),
        None,
    )
    sign_ok = not any(
        f.get("rule_id") in {"INPUT_SIGN_INCONSISTENT", "KQKD_MIXED_COST_SIGN"}
        for f in hard_fails
    )
    return {
        "hop_le": bool(audit.get("hop_le")),
        "identity_ok": id_err is None and bool(audit.get("core_metrics", {}).get("tong_tai_san")),
        "delta_dong": id_err.get("delta_dong") if id_err else 0,
        "sign_ok": sign_ok,
        "loi": [f["thong_diep"] for f in hard_fails],
    }


def _invoke_tt200_caller(
    vlm_caller: Callable[..., Any],
    pages: list[tuple[int, Path]],
    prompt: str,
    model_name: str | None,
    base_url: str | None,
    reasoning_effort: str | None = "low",
) -> Any:
    caller_kwargs: dict[str, Any] = {"model_name": model_name or DEFAULT_VLM_MODEL}
    if vlm_caller is _default_gemini_caller:
        caller_kwargs["base_url"] = base_url
        caller_kwargs["system_prompt"] = VLM_TT200_SYSTEM_PROMPT
        caller_kwargs["parse_as_array"] = False
        caller_kwargs["reasoning_effort"] = reasoning_effort
    return vlm_caller(pages, prompt, **caller_kwargs)


def _save_report_cache(cache_dir: Path, key: tuple[str, int], res: dict[str, Any]) -> Path:
    cache_dir.mkdir(parents=True, exist_ok=True)
    target = cache_dir / f"{key[0]}_{key[1]}.json"
    tmp = cache_dir / f"{key[0]}_{key[1]}.json.tmp"
    tmp.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, target)
    return target


def _load_report_cache(
    cache_dir: Path,
    key: tuple[str, int],
    *,
    strict_dong_tol: int = 0,
    soft_dong_round_tol: int = 2,
) -> dict[str, Any] | None:
    path = cache_dir / f"{key[0]}_{key[1]}.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("report"), dict):
        return None
    # Tái chạy kiểm định offline để đồng bộ quy tắc mới nhất (0 API call)
    data["audit"] = kiem_dinh_mot_bao_cao(
        data["report"],
        strict_dong_tol=strict_dong_tol,
        soft_dong_round_tol=soft_dong_round_tol,
    )
    data["final"] = data["audit"]["core_metrics"]
    data["final_check"] = _audit_to_legacy_check(data["audit"])
    return data


def _derive_year_from_next_year_comparative(
    next_year_res: dict[str, Any],
    *,
    target_year: int = 2024,
    strict_dong_tol: int = 0,
    soft_dong_round_tol: int = 2,
) -> dict[str, Any]:
    """Tạo kết quả BCTC hợp nhất cho `target_year` (vd. FPT 2024) từ cột so sánh `nam_truoc` của năm N+1."""
    src_report = next_year_res["report"]
    ma_ck = str(src_report["ma_ck"]).strip().upper()
    src_year = int(src_report["nam"])
    src_pdf = str(next_year_res.get("standard_pdf_name") or f"{ma_ck}_{src_year}_BCTC_HN_KT.pdf")

    derived_tables: dict[str, dict[str, Any]] = {}
    for bang in ALL_TABLES:
        src_tbl = (src_report.get("tables") or {}).get(bang)
        if not isinstance(src_tbl, dict):
            continue
        src_meta = dict(src_tbl.get("metadata") or {})
        src_prev_hdr = str(src_meta.get("tieu_de_cot_nam_truoc") or f"Năm {target_year}")
        derived_meta = dict(src_meta)
        derived_meta["tieu_de_cot_nam_nay"] = f"{target_year} (cột so sánh BCTC hợp nhất {src_year}: {src_prev_hdr})"
        derived_meta["tieu_de_cot_nam_truoc"] = ""

        derived_rows: list[dict[str, Any]] = []
        for row in src_tbl.get("rows") or []:
            if not isinstance(row, dict):
                continue
            prev_text = row.get("nam_truoc_text")
            prev_so = row.get("nam_truoc_so")
            if prev_text in (None, "") and prev_so is None:
                continue
            derived_rows.append(
                {
                    "ma_so": row.get("ma_so"),
                    "ten_dong_goc": row.get("ten_dong_goc", ""),
                    "nam_nay_text": prev_text if prev_text is not None else str(prev_so),
                    "nam_nay_so": prev_so,
                    "nam_truoc_text": "",
                    "nam_truoc_so": None,
                    "don_vi": row.get("don_vi") or src_meta.get("don_vi_goc") or "dong",
                    "trang_pdf": row.get("trang_pdf"),
                }
            )
        derived_tables[bang] = {"metadata": derived_meta, "rows": derived_rows}

    derived_report = {
        "ma_ck": ma_ck,
        "nam": target_year,
        "tables": derived_tables,
    }
    derived_audit = kiem_dinh_mot_bao_cao(
        derived_report,
        kiem_tra_cot_nam_truoc=False,
        strict_dong_tol=strict_dong_tol,
        soft_dong_round_tol=soft_dong_round_tol,
    )
    # Ghi rõ metadata nguồn so sánh trên từng chỉ tiêu
    for rec in (derived_audit.get("core_metrics") or {}).values():
        rec["cot_nam"] = f"{target_year} (cột so sánh BCTC hợp nhất {src_year})"

    return {
        "ma_ck": ma_ck,
        "nam": target_year,
        "standard_pdf_name": src_pdf,
        "derived_from_report": f"{ma_ck}_{src_year}",
        "derived_note": (
            f"Trích từ cột so sánh năm trước của {src_pdf} vì "
            f"{ma_ck}_{target_year}_BCTC_HN_KT.pdf là BCTC riêng (B01-DN)."
        ),
        "reprompted": False,
        "reprompt_rounds": 0,
        "reprompt_history": [],
        "zero_shot_report": derived_report,
        "zero_shot_audit": derived_audit,
        "report": derived_report,
        "audit": derived_audit,
        "zero_shot": derived_audit["core_metrics"],
        "zero_shot_check": _audit_to_legacy_check(derived_audit),
        "final": derived_audit["core_metrics"],
        "final_check": _audit_to_legacy_check(derived_audit),
    }


def extract_single_report_tt200(
    spec: ReportSpec,
    rendered_pages: list[tuple[int, Path]],
    vlm_caller: Callable[..., Any] = _default_gemini_caller,
    max_reprompt_rounds: int = 2,
    model_name: str | None = None,
    base_url: str | None = None,
    strict_dong_tol: int = 0,
    soft_dong_round_tol: int = 2,
) -> dict[str, Any]:
    """Trích xuất BCTC đầy đủ 3 bảng TT200 + Targeted Re-prompt + Lazy drill-down VCSH."""
    import copy

    tables_r0: dict[str, dict[str, Any]] = {}
    for bang in ALL_TABLES:
        bang_pages = _pages_for_table(spec, rendered_pages, bang)
        prompt = _build_tt200_table_prompt(spec, bang, vcsh_drilldown=False)
        raw_payload = _invoke_tt200_caller(
            vlm_caller, bang_pages, prompt, model_name, base_url, reasoning_effort="low"
        )
        tables_r0[bang] = _parse_vlm_tt200_payload(
            raw_payload,
            bang,
            getattr(spec, _TABLE_PAGE_ATTR[bang]),
        )

    zero_shot_report = {"ma_ck": spec.ma_ck, "nam": spec.nam, "tables": tables_r0}
    zero_shot_audit = kiem_dinh_mot_bao_cao(
        zero_shot_report,
        strict_dong_tol=strict_dong_tol,
        soft_dong_round_tol=soft_dong_round_tol,
    )

    current_report = copy.deepcopy(zero_shot_report)
    current_audit = zero_shot_audit
    reprompt_history: list[dict[str, Any]] = []

    round_idx = 0
    while not current_audit["hop_le"] and round_idx < max_reprompt_rounds:
        round_idx += 1
        target_tables = current_audit["bang_can_reprompt"] or list(ALL_TABLES)
        vcsh_drill = bool(current_audit["can_doc_sau_vcsh"])

        for bang in target_tables:
            bang_issues = [
                f for f in current_audit["hard_fails"]
                if f.get("bang") == bang
                or (
                    f.get("bang") == "lien_bao_cao"
                    and any(str(c).startswith(f"{bang}:") for c in f.get("ma_so_lien_quan") or [])
                )
            ]
            if not bang_issues:
                bang_issues = list(current_audit["hard_fails"])

            bang_pages = _pages_for_table(spec, rendered_pages, bang)
            use_vcsh = bang == "cdkt" and vcsh_drill
            prompt = _build_tt200_table_prompt(
                spec,
                bang,
                vcsh_drilldown=use_vcsh,
                feedback_issues=bang_issues,
            )
            reprompt_history.append(
                {
                    "round": round_idx,
                    "bang": bang,
                    "pages": [p for p, _ in bang_pages],
                    "vcsh_drilldown": use_vcsh,
                    "hard_fails_before": [f["rule_id"] for f in bang_issues],
                }
            )
            raw_payload = _invoke_tt200_caller(
                vlm_caller, bang_pages, prompt, model_name, base_url, reasoning_effort="medium"
            )
            new_table = _parse_vlm_tt200_payload(
                raw_payload,
                bang,
                getattr(spec, _TABLE_PAGE_ATTR[bang]),
            )
            current_report["tables"][bang] = _merge_tt200_table(
                current_report["tables"][bang],
                new_table,
                bang,
            )

        current_audit = kiem_dinh_mot_bao_cao(
            current_report,
            strict_dong_tol=strict_dong_tol,
            soft_dong_round_tol=soft_dong_round_tol,
        )

    return {
        "ma_ck": spec.ma_ck,
        "nam": spec.nam,
        "standard_pdf_name": spec.standard_pdf_name,
        "reprompted": len(reprompt_history) > 0,
        "reprompt_rounds": round_idx,
        "reprompt_history": reprompt_history,
        "zero_shot_report": zero_shot_report,
        "zero_shot_audit": zero_shot_audit,
        "report": current_report,
        "audit": current_audit,
        # Tương thích trực tiếp với xuat_ban_nhap_v2() và cham_ablation_vlm()
        "zero_shot": zero_shot_audit["core_metrics"],
        "zero_shot_check": _audit_to_legacy_check(zero_shot_audit),
        "final": current_audit["core_metrics"],
        "final_check": _audit_to_legacy_check(current_audit),
    }


def extract_batch_tt200(
    specs: list[ReportSpec] | tuple[ReportSpec, ...],
    pages_by_key: dict[tuple[str, int], list[tuple[int, Path]]],
    vlm_caller: Callable[..., Any] = _default_gemini_caller,
    max_reprompt_rounds: int = 2,
    model_name: str | None = None,
    base_url: str | None = None,
    strict_dong_tol: int = 0,
    soft_dong_round_tol: int = 2,
    cache_dir: Path | None = None,
    max_workers: int = 1,
    on_report_done: Callable[[dict[str, Any], bool], None] | None = None,
) -> dict[str, Any]:
    """Chạy `extract_single_report_tt200` (hỗ trợ cache resume + chạy song song), sau đó kiểm định liên năm & re-prompt lỗi swap cột."""
    results_by_key: dict[tuple[str, int], dict[str, Any]] = {}
    spec_by_key: dict[tuple[str, int], ReportSpec] = {}
    pending_specs: list[ReportSpec] = []

    for spec in specs:
        key = (spec.ma_ck, spec.nam)
        spec_by_key[key] = spec
        if cache_dir is not None:
            cached = _load_report_cache(
                cache_dir,
                key,
                strict_dong_tol=strict_dong_tol,
                soft_dong_round_tol=soft_dong_round_tol,
            )
            if cached is not None:
                results_by_key[key] = cached
                if on_report_done is not None:
                    on_report_done(cached, True)
                continue
        pending_specs.append(spec)

    def _run_one(spec: ReportSpec) -> tuple[tuple[str, int], dict[str, Any]]:
        key = (spec.ma_ck, spec.nam)
        rendered = pages_by_key.get(key, [])
        res = extract_single_report_tt200(
            spec=spec,
            rendered_pages=rendered,
            vlm_caller=vlm_caller,
            max_reprompt_rounds=max_reprompt_rounds,
            model_name=model_name,
            base_url=base_url,
            strict_dong_tol=strict_dong_tol,
            soft_dong_round_tol=soft_dong_round_tol,
        )
        if cache_dir is not None:
            _save_report_cache(cache_dir, key, res)
        return key, res

    if max_workers > 1 and len(pending_specs) > 1:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futs = [pool.submit(_run_one, spec) for spec in pending_specs]
            for fut in as_completed(futs):
                key, res = fut.result()
                results_by_key[key] = res
                if on_report_done is not None:
                    on_report_done(res, False)
    else:
        for spec in pending_specs:
            key, res = _run_one(spec)
            results_by_key[key] = res
            if on_report_done is not None:
                on_report_done(res, False)

    # Sắp xếp ổn định theo (ma_ck, nam)
    ordered_keys = sorted(results_by_key.keys())
    batch_audit = kiem_dinh_bo_bctc(
        [results_by_key[k]["report"] for k in ordered_keys],
        strict_dong_tol=strict_dong_tol,
        soft_dong_round_tol=soft_dong_round_tol,
    )

    # Nếu phát hiện lỗi liên năm HARD_FAIL (như CROSS_YEAR_COLUMN_SWAP) -> targeted re-prompt tối đa 1 vòng
    cross_year_hard = [
        f for f in batch_audit["hard_fails"]
        if f.get("tier") == "lien_nam" and f.get("severity") == "HARD_FAIL"
    ]
    if cross_year_hard:
        targets: dict[tuple[str, int, str], list[dict[str, Any]]] = {}
        for f in cross_year_hard:
            bang = str(f.get("bang") or "")
            if bang in ALL_TABLES:
                tkey = (str(f["ma_ck"]), int(f["nam"]), bang)
                targets.setdefault(tkey, []).append(f)

        updated_keys: set[tuple[str, int]] = set()
        for (ma_ck, nam, bang), issues in targets.items():
            key = (ma_ck, nam)
            if key not in results_by_key or key not in spec_by_key:
                continue
            spec = spec_by_key[key]
            res = results_by_key[key]
            bang_pages = _pages_for_table(spec, pages_by_key.get(key, []), bang)
            prompt = _build_tt200_table_prompt(
                spec,
                bang,
                vcsh_drilldown=False,
                feedback_issues=issues,
            )
            res["reprompted"] = True
            res["reprompt_history"].append(
                {
                    "round": res["reprompt_rounds"] + 1,
                    "bang": bang,
                    "pages": [p for p, _ in bang_pages],
                    "vcsh_drilldown": False,
                    "hard_fails_before": [i["rule_id"] for i in issues],
                }
            )
            raw_payload = _invoke_tt200_caller(
                vlm_caller, bang_pages, prompt, model_name, base_url, reasoning_effort="medium"
            )
            new_table = _parse_vlm_tt200_payload(
                raw_payload,
                bang,
                getattr(spec, _TABLE_PAGE_ATTR[bang]),
            )
            res["report"]["tables"][bang] = _merge_tt200_table(
                res["report"]["tables"][bang],
                new_table,
                bang,
            )
            res["audit"] = kiem_dinh_mot_bao_cao(
                res["report"],
                strict_dong_tol=strict_dong_tol,
                soft_dong_round_tol=soft_dong_round_tol,
            )
            res["final"] = res["audit"]["core_metrics"]
            res["final_check"] = _audit_to_legacy_check(res["audit"])
            updated_keys.add(key)

        if cache_dir is not None:
            for key in updated_keys:
                _save_report_cache(cache_dir, key, results_by_key[key])

        batch_audit = kiem_dinh_bo_bctc(
            [results_by_key[k]["report"] for k in ordered_keys],
            strict_dong_tol=strict_dong_tol,
            soft_dong_round_tol=soft_dong_round_tol,
        )

    return {
        "results": [results_by_key[k] for k in ordered_keys],
        "batch_audit": batch_audit,
    }


def xuat_bao_cao_co_kiem_dinh(
    batch_audit: dict[str, Any],
    out_csv_path: Path = DEFAULT_AUDIT_FLAGS_CSV,
) -> Path:
    """Xuất tệp cờ kiểm định (`data/v2/audit_flags_draft.csv`) để người QA rà đúng điểm cần xem."""
    out_csv_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "ma_ck",
        "nam",
        "tier",
        "severity",
        "rule_id",
        "bang",
        "cot",
        "ma_so_lien_quan",
        "chi_tieu_bi_anh_huong",
        "delta_dong",
        "thong_diep",
    ]
    rows: list[dict[str, Any]] = []
    for issue in batch_audit.get("all_issues") or []:
        rows.append(
            {
                "ma_ck": issue.get("ma_ck", ""),
                "nam": issue.get("nam", ""),
                "tier": issue.get("tier", ""),
                "severity": issue.get("severity", ""),
                "rule_id": issue.get("rule_id", ""),
                "bang": issue.get("bang", ""),
                "cot": issue.get("cot", ""),
                "ma_so_lien_quan": ";".join(str(x) for x in issue.get("ma_so_lien_quan") or []),
                "chi_tieu_bi_anh_huong": ";".join(str(x) for x in issue.get("chi_tieu_bi_anh_huong") or []),
                "delta_dong": "" if issue.get("delta_dong") is None else issue.get("delta_dong"),
                "thong_diep": issue.get("thong_diep", ""),
            }
        )

    with out_csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    return out_csv_path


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
    metrics: tuple[str, ...] | None = None,
) -> tuple[Path, Path]:
    """Ghép 48 ô v1 (chỉ đọc) + các ô mới xuất `data/v2/so_lieu_draft.csv` và `nguon_draft.csv`.

    - Mặc định `metrics=None` xuất 4 chỉ tiêu CĐKT gốc (`CDKT_METRICS`) để bảo toàn tương thích `v2` (96 ô).
    - Khi truyền `metrics=EXTENDED_METRICS_19`, xuất trọn bộ 19 chỉ tiêu TT200 (ưu tiên số liệu mới nhất,
      fallback `v1` cho các ô `v1` nếu kết quả VLM chưa có).
    """
    v2_dir.mkdir(parents=True, exist_ok=True)
    so_lieu_draft = v2_dir / "so_lieu_draft.csv"
    nguon_draft = v2_dir / "nguon_draft.csv"

    target_metrics = tuple(metrics) if metrics is not None else CDKT_METRICS
    v1_so_path = v1_dir / "so_lieu.csv"
    v1_ng_path = v1_dir / "nguon.csv"
    report_meta = _load_v1_report_metadata(v1_ng_path)
    pdf_name_map = {(r.ma_ck, r.nam): r.standard_pdf_name for r in BCTC_REPORTS}

    so_rows: list[dict[str, Any]] = []
    ng_rows: list[dict[str, Any]] = []
    existing_keys: set[tuple[str, int, str]] = set()

    # 1. Kế thừa nguyên vẹn 48 ô v1 (chỉ đọc từ data/v1/)
    if v1_so_path.is_file():
        with v1_so_path.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                row_copy = dict(row)
                row_copy["ban_du_lieu"] = "v2_draft"
                so_rows.append(row_copy)
                existing_keys.add(
                    (
                        str(row_copy["ma_ck"]).strip().upper(),
                        int(row_copy["nam"]),
                        str(row_copy["chi_tieu"]).strip(),
                    )
                )

    if v1_ng_path.is_file():
        with v1_ng_path.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                row_copy = dict(row)
                key = (row_copy["ma_ck"].strip().upper(), int(row_copy["nam"]))
                row_copy["tep_pdf_cuc_bo"] = pdf_name_map.get(key, f"{key[0]}_{key[1]}_BCTC_HN_KT.pdf")
                ng_rows.append(row_copy)

    # 2. Bổ sung các chỉ tiêu mới từ VLM (không trùng ô v1 đã kế thừa)
    for res in extraction_results:
        ma_ck = res["ma_ck"]
        nam = int(res["nam"])
        meta = report_meta.get((ma_ck, nam), {})
        std_pdf = res.get("standard_pdf_name") or pdf_name_map.get((ma_ck, nam), f"{ma_ck}_{nam}_BCTC_HN_KT.pdf")
        final_map = res.get("final") or {}
        check = res.get("final_check") or {}

        for ma_ct in target_metrics:
            if (ma_ck.strip().upper(), nam, ma_ct) in existing_keys:
                continue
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


def xuat_bo_du_lieu_v3(
    extraction_results: list[dict[str, Any]],
    batch_audit: dict[str, Any],
    *,
    out_dir: Path = DEFAULT_V3_DIR,
    v2_dir: Path = DEFAULT_V2_DIR,
    danh_muc_path: Path = DEFAULT_DANH_MUC,
    metrics: tuple[str, ...] = EXTENDED_METRICS_19,
) -> dict[str, Any]:
    """Xuất trọn bộ dữ liệu `data/v3/` (12 mã × 3 năm × 19 chỉ tiêu = 684 ô) kèm đối chiếu vàng `data/v2/so_lieu.csv`."""
    out_dir.mkdir(parents=True, exist_ok=True)
    so_path = out_dir / "so_lieu.csv"
    ng_path = out_dir / "nguon.csv"
    dm_path = out_dir / "danh_muc.csv"
    flags_path = out_dir / "audit_flags.csv"
    summary_path = out_dir / "vlm_extraction_summary.json"

    # Đọc metadata từ data/v2/nguon.csv (chỉ đọc)
    v2_meta = _load_v1_report_metadata(v2_dir / "nguon.csv")
    # Đọc giá trị vàng data/v2/so_lieu.csv để đối chiếu chéo 96 ô lõi
    v2_gold: dict[tuple[str, int, str], int] = {}
    v2_so_path = v2_dir / "so_lieu.csv"
    if v2_so_path.is_file():
        with v2_so_path.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                if str(row.get("trang_thai") or "").strip() == "hop_le" and str(row.get("gia_tri_dong") or "").strip() != "":
                    v2_gold[(str(row["ma_ck"]).strip().upper(), int(row["nam"]), str(row["chi_tieu"]).strip())] = int(
                        round(float(row["gia_tri_dong"]))
                    )

    # Gom hard_fails theo (ma_ck, nam) từ batch_audit (gồm cả liên năm)
    hard_fails_by_report: dict[tuple[str, int], list[dict[str, Any]]] = {}
    for f in batch_audit.get("hard_fails") or []:
        key = (str(f.get("ma_ck") or "").strip().upper(), int(f.get("nam") or 0))
        hard_fails_by_report.setdefault(key, []).append(f)

    so_rows: list[dict[str, Any]] = []
    ng_rows: list[dict[str, Any]] = []
    v2_matches = 0
    v2_mismatches: list[dict[str, Any]] = []
    populated_cells = 0
    hop_le_cells = 0
    missing_cells: list[str] = []
    derived_reports: list[str] = []

    ordered_results = sorted(extraction_results, key=lambda r: (str(r["ma_ck"]).upper(), int(r["nam"])))
    for res in ordered_results:
        ma_ck = str(res["ma_ck"]).strip().upper()
        nam = int(res["nam"])
        key = (ma_ck, nam)
        meta = v2_meta.get(key, {})
        std_pdf = str(res.get("standard_pdf_name") or f"{ma_ck}_{nam}_BCTC_HN_KT.pdf")
        final_map = res.get("final") or {}
        rep_hard_fails = hard_fails_by_report.get(key, [])
        derived_note = str(res.get("derived_note") or "")
        if res.get("derived_from_report"):
            derived_reports.append(f"{ma_ck}_{nam}")

        ten_tai_lieu = meta.get("ten_tai_lieu") or f"BCTC hợp nhất kiểm toán {nam} - {ma_ck}"
        if res.get("derived_from_report"):
            ten_tai_lieu = f"BCTC hợp nhất kiểm toán {nam} - {ma_ck} (cột so sánh từ {res['derived_from_report']})"

        for ma_ct in metrics:
            ma_nguon = f"{ma_ck}_{nam}_{ma_ct}"
            rec = final_map.get(ma_ct)
            if rec and rec.get("gia_tri_dong") is not None:
                val = int(rec["gia_tri_dong"])
                populated_cells += 1
                is_clean = len(rep_hard_fails) == 0
                if is_clean:
                    hop_le_cells += 1
                trang_thai = "hop_le" if is_clean else "can_kiem_tay"
                ly_do = "" if is_clean else "; ".join(
                    f"[{f.get('rule_id')}] {f.get('thong_diep')}" for f in rep_hard_fails[:5]
                )
                if derived_note and is_clean:
                    ly_do = ""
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
                        "ban_du_lieu": "v3",
                    }
                )
                ng_rows.append(
                    {
                        "ma_nguon": ma_nguon,
                        "ma_ck": ma_ck,
                        "nam": nam,
                        "chi_tieu": ma_ct,
                        "ten_tai_lieu": ten_tai_lieu,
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
                gold_key = (ma_ck, nam, ma_ct)
                if gold_key in v2_gold:
                    gold_val = v2_gold[gold_key]
                    if val == gold_val:
                        v2_matches += 1
                    else:
                        v2_mismatches.append(
                            {
                                "ma_ck": ma_ck,
                                "nam": nam,
                                "chi_tieu": ma_ct,
                                "v3_dong": val,
                                "v2_gold_dong": gold_val,
                                "delta_dong": val - gold_val,
                            }
                        )
            else:
                missing_cells.append(ma_nguon)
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
                        "ly_do_thieu": "VLM chưa đọc được chỉ tiêu này, cần kiểm tra trực tiếp trên PNG",
                        "ma_nguon": ma_nguon,
                        "ban_du_lieu": "v3",
                    }
                )
                ng_rows.append(
                    {
                        "ma_nguon": ma_nguon,
                        "ma_ck": ma_ck,
                        "nam": nam,
                        "chi_tieu": ma_ct,
                        "ten_tai_lieu": ten_tai_lieu,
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
    with so_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=so_fields)
        writer.writeheader()
        writer.writerows(so_rows)

    with ng_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=ng_fields)
        writer.writeheader()
        writer.writerows(ng_rows)

    # Xuất data/v3/danh_muc.csv (12 mã + 19 chỉ tiêu từ data/danh_muc.csv)
    dm_fields = ["loai", "ma_chuan", "ten_hien_thi", "ten_goi_khac", "don_vi_chuan", "ghi_chu"]
    dm_rows: list[dict[str, str]] = []
    for ticker in ALL_12_TICKERS:
        ten_ht, alias, ghi_chu = ALL_TICKER_METADATA[ticker]
        dm_rows.append(
            {
                "loai": "cong_ty",
                "ma_chuan": ticker,
                "ten_hien_thi": ten_ht,
                "ten_goi_khac": alias,
                "don_vi_chuan": "dong",
                "ghi_chu": ghi_chu,
            }
        )
    if danh_muc_path.is_file():
        with danh_muc_path.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                if str(row.get("loai") or "").strip() == "chi_tieu":
                    dm_rows.append({k: str(row.get(k) or "") for k in dm_fields})
    with dm_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=dm_fields)
        writer.writeheader()
        writer.writerows(dm_rows)

    xuat_bao_cao_co_kiem_dinh(batch_audit, flags_path)

    # Thống kê đối chiếu v2 gold (chỉ đếm các cặp có trong batch này)
    present_keys = {(str(r["ma_ck"]).upper(), int(r["nam"])) for r in ordered_results}
    v2_gold_checked = sum(1 for (m, y, c) in v2_gold if (m, y) in present_keys and c in metrics)
    summary = {
        "total_reports": len(ordered_results),
        "derived_reports": derived_reports,
        "skipped_separate_reports": {f"{m}_{y}": msg for (m, y), msg in SKIPPED_SEPARATE_REPORTS.items()},
        "expected_cells": len(ordered_results) * len(metrics),
        "populated_cells": populated_cells,
        "hop_le_cells": hop_le_cells,
        "missing_cells_count": len(missing_cells),
        "missing_cells": missing_cells[:50],
        "hard_fails_count": len(batch_audit.get("hard_fails") or []),
        "restatement_flags_count": len(batch_audit.get("restatement_flags") or []),
        "soft_warnings_count": len(batch_audit.get("soft_warnings") or []),
        "rounding_notes_count": len(batch_audit.get("rounding_notes") or []),
        "v2_gold_checked": v2_gold_checked,
        "v2_gold_exact_matches": v2_matches,
        "v2_gold_mismatches_count": len(v2_mismatches),
        "v2_gold_mismatches": v2_mismatches,
        "usage_totals": get_usage_totals(),
    }
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "so_lieu_path": so_path,
        "nguon_path": ng_path,
        "danh_muc_path": dm_path,
        "flags_path": flags_path,
        "summary_path": summary_path,
        "summary": summary,
    }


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
    parser.add_argument("--full-tt200", action="store_true", help="Chạy pipeline kiểm định TT200 5 tầng (đọc cả 2 cột + targeted re-prompt + lazy VCSH).")
    parser.add_argument("--benchmark-rules", action="store_true", help="Chạy thí nghiệm tiêm 10 lỗi VLM offline so sánh 3 luật cũ vs TT200 5 tầng.")
    parser.add_argument("--include-v1", action="store_true", help="Trích thêm cả 4 chỉ tiêu BCKQKD/BCLCTT (tổng 96 ô) để đối chiếu.")
    parser.add_argument("--dpi", type=int, default=200, help="Độ phân giải render PNG (mặc định: 200).")
    parser.add_argument("--model", default=default_model, help=f"Tên model VLM (mặc định: {default_model}).")
    parser.add_argument("--base-url", default=default_base_url, help="Base URL OpenAI-compatible (bỏ trống để dùng Google Gemini SDK).")
    parser.add_argument("--tickers", nargs="*", help="Lọc chạy thử theo mã (vd: --tickers MWG DGW).")
    parser.add_argument("--all-pdfs", action="store_true", help="Dùng toàn bộ 35 PDF hợp nhất (12 mã trong BCTC_REPORTS + EXTENDED_BCTC_REPORTS; bỏ qua BCTC riêng).")
    parser.add_argument("--out-v3", action="store_true", help="Xuất trọn bộ data/v3/ (so_lieu.csv, nguon.csv, danh_muc.csv, audit_flags.csv, vlm_extraction_summary.json).")
    parser.add_argument("--resume", action="store_true", help="Bật cache theo từng báo cáo tại data/tmp_pages/tt200_cache/ để không gọi lại API cho PDF đã trích.")
    parser.add_argument("--workers", type=int, default=1, help="Số luồng gọi VLM song song (mặc định: 1).")
    parser.add_argument("--no-embeddings", action="store_true", help="Tắt multilingual-e5-small khi đối chiếu tên dòng.")
    args = parser.parse_args()

    if args.benchmark_rules:
        bench = chay_kiem_thu_tiem_loi()
        print(
            f"=== SO SANH PHAT HIEN LOI (SYNTHETIC FAULT INJECTION, {bench['tong_kich_ban']} KICH BAN) ==="
        )
        print(f"Bo 3 luat cu     : {bench['bo_3_luat_cu_bat']}/{bench['tong_kich_ban']} ({bench['bo_3_luat_cu_pct']:.2f}%)")
        print(f"Bo TT200 5 tang  : {bench['tt200_5_tang_bat']}/{bench['tong_kich_ban']} ({bench['tt200_5_tang_pct']:.2f}%)")
        print("-" * 100)
        for s in bench["chi_tiet"]:
            old_tag = "BAT " if s["bo_3_luat_cu_bat"] else "LOT "
            new_tag = "BAT " if s["tt200_5_tang_bat"] else "LOT "
            rules = ", ".join(s["rule_ids_phat_hien"])
            print(f"[{s['id']}] cu={old_tag} | tt200={new_tag} | {s['kich_ban_loi']} -> {rules}")
        return

    if args.check_api:
        info = kiem_tra_ket_noi_api(model_name=args.model, base_url=args.base_url or None)
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return

    report_pool = discover_all_pdf_reports() if (args.all_pdfs or args.out_v3) else list(BCTC_REPORTS)
    selected_reports = [
        r for r in report_pool
        if not args.tickers or r.ma_ck in {t.upper() for t in args.tickers}
    ]

    if args.render_only:
        total_pngs = 0
        for spec in selected_reports:
            pdf_path = resolve_pdf_path(spec)
            pages = list(spec.cdkt_pages) + (list(spec.kqkd_pages) + list(spec.lctt_pages) if (args.include_v1 or args.full_tt200) else [])
            rendered = render_pdf_pages(pdf_path, pages, DEFAULT_TMP_PAGES_DIR, f"{spec.ma_ck}_{spec.nam}", dpi=args.dpi)
            total_pngs += len(rendered)
            print(f"[OK] {spec.ma_ck} {spec.nam}: rendered {len(rendered)} trang -> {DEFAULT_TMP_PAGES_DIR}")
        print(f"Hoàn tất render {total_pngs} ảnh PNG.")
        return

    if args.full_tt200:
        reset_usage_totals()
        cache_dir = DEFAULT_TT200_CACHE_DIR if args.resume else None
        pages_by_key: dict[tuple[str, int], list[tuple[int, Path]]] = {}
        for spec in selected_reports:
            key = (spec.ma_ck, spec.nam)
            # Bỏ qua render nếu báo cáo đã có trong cache và không cần render ngay
            if cache_dir is not None and (cache_dir / f"{spec.ma_ck}_{spec.nam}.json").is_file():
                existing_pngs = [
                    (p, DEFAULT_TMP_PAGES_DIR / f"{spec.ma_ck}_{spec.nam}_p{p:02d}.png")
                    for p in (*spec.cdkt_pages, *spec.kqkd_pages, *spec.lctt_pages)
                ]
                pages_by_key[key] = [(p, path) for p, path in existing_pngs if path.is_file()]
                continue
            pdf_path = resolve_pdf_path(spec)
            pages = list(spec.cdkt_pages) + list(spec.kqkd_pages) + list(spec.lctt_pages)
            pages_by_key[key] = render_pdf_pages(
                pdf_path, pages, DEFAULT_TMP_PAGES_DIR, f"{spec.ma_ck}_{spec.nam}", dpi=args.dpi
            )

        print_lock = threading.Lock()

        def _log_done(res: dict[str, Any], from_cache: bool) -> None:
            tag = "CACHE" if from_cache else "LIVE "
            aud = res.get("audit") or {}
            hf = len(aud.get("hard_fails") or [])
            cm = len(res.get("final") or {})
            with print_lock:
                print(
                    f"[{tag}] {res['ma_ck']} {res['nam']}: metrics={cm}/19 | "
                    f"hard_fails={hf} | reprompts={res.get('reprompt_rounds', 0)} | "
                    f"usage={get_usage_totals()}",
                    flush=True,
                )

        batch_out = extract_batch_tt200(
            specs=selected_reports,
            pages_by_key=pages_by_key,
            model_name=args.model,
            base_url=args.base_url or None,
            cache_dir=cache_dir,
            max_workers=max(1, int(args.workers)),
            on_report_done=_log_done,
        )

        # Tự động tổng hợp FPT 2024 từ cột so sánh năm trước của FPT 2025 (vì FPT_2024 PDF là BCTC riêng)
        results_by_key = {(str(r["ma_ck"]).upper(), int(r["nam"])): r for r in batch_out["results"]}
        if ("FPT", 2025) in results_by_key and ("FPT", 2024) not in results_by_key:
            fpt_2024_res = _derive_year_from_next_year_comparative(results_by_key[("FPT", 2025)], target_year=2024)
            results_by_key[("FPT", 2024)] = fpt_2024_res
            ordered_reports = [results_by_key[k]["report"] for k in sorted(results_by_key.keys())]
            batch_out["results"] = [results_by_key[k] for k in sorted(results_by_key.keys())]
            batch_out["batch_audit"] = kiem_dinh_bo_bctc(ordered_reports)
            print(
                f"[DERIV] FPT 2024 từ FPT 2025 comparative: metrics={len(fpt_2024_res['final'])}/19 | "
                f"hard_fails={len(fpt_2024_res['audit']['hard_fails'])}",
                flush=True,
            )

        DEFAULT_FULL_EXTRACTED_JSON.parent.mkdir(parents=True, exist_ok=True)
        DEFAULT_FULL_EXTRACTED_JSON.write_text(
            json.dumps(batch_out, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"[DONE] Đã lưu kết quả TT200 tại {DEFAULT_FULL_EXTRACTED_JSON}")
        print(f"[USAGE] {json.dumps(get_usage_totals(), ensure_ascii=False)}")
        if args.out_v3:
            v3_out = xuat_bo_du_lieu_v3(batch_out["results"], batch_out["batch_audit"])
            print(f"[DONE] Đã xuất data/v3/ tại {v3_out['so_lieu_path']}")
            print(f"[V3 SUMMARY] {json.dumps(v3_out['summary'], ensure_ascii=False)}")
        else:
            flags_path = xuat_bao_cao_co_kiem_dinh(batch_out["batch_audit"])
            print(f"[DONE] Đã xuất cờ kiểm định tại {flags_path}")
            if not args.skip_draft_csv:
                so_path, ng_path = xuat_ban_nhap_v2(batch_out["results"])
                print(f"[DONE] Đã xuất bản nháp giao Hưng: {so_path} và {ng_path}")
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
