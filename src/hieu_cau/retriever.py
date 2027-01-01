"""FinQA Semantic Schema Retriever & Abstention Filter.

Dùng Bi-Encoder đa ngữ `intfloat/multilingual-e5-small` (~118 MB, CPU < 30ms)
kèm fallback lexical TF-IDF word + char n-gram không dấu khi chưa cài `sentence-transformers`.
"""

from __future__ import annotations

from collections import Counter
import csv
import json
import math
from pathlib import Path
import re
import time
from typing import Any

import numpy as np

from .doc_cau_hoi import (
    CONG_TY_TEN_GOI_KHAC,
    MA_MAC_DINH,
    VIET_TAT_HOP_LE,
    _chuan_hoa,
    tim_ma_cong_ty_dai_nhat,
)

_EXTRA_ALLOWED_UPPER = frozenset({
    "CTCP", "TNHH", "USD", "EUR", "TOP", "MAX", "MIN", "SUM", "AVG",
    "YOY", "CEO", "CTO", "PDF", "CSV", "HTML", "JSON", "API", "LLM",
    "NLP", "SQL", "UPCOM", "VND", "DTT", "LNG", "LNST", "VCSH", "TTS",
    "HTK", "ROE", "ROA", "CFO", "HDKD", "TNDN", "TGDD", "KPMG", "PWC",
    "TSNH", "NNH", "GVHB", "LNTT", "EBIT", "EBITDA", "ICR", "FCF",
    "CAPEX", "NWC", "DIO", "DTTC", "KHTSCD", "COGS", "EBT", "PBT",
})


MODEL_EMBEDDING_MAC_DINH = "intfloat/multilingual-e5-small"
NGUONG_OOS_MAC_DINH = 0.86

# Mô tả giàu ngữ nghĩa cho đủ 8 chỉ tiêu v2 (fallback an toàn nếu data/danh_muc.csv chưa cập nhật).
CHI_TIEU_V2_MO_TA: dict[str, dict[str, Any]] = {
    "doanh_thu_thuan": {
        "ten_hien_thi": "Doanh thu thuần",
        "tu_khoa": (
            "doanh thu thuan", "doanh thu", "doanh so ban hang", "doanh so", "dtt", "net revenue", "revenue",
            "sales", "net sales", "ban hang va cung cap dich vu", "ma 10",
        ),
        "mo_ta": "Doanh thu thuần về bán hàng và cung cấp dịch vụ (BCKQKD Mã 10, net revenue, sales, DTT).",
    },
    "loi_nhuan_gop": {
        "ten_hien_thi": "Lợi nhuận gộp",
        "tu_khoa": (
            "loi nhuan gop", "lai gop", "lng", "gross profit", "ma 20 bckqkd",
        ),
        "mo_ta": "Lợi nhuận gộp về bán hàng và cung cấp dịch vụ (BCKQKD Mã 20, lãi gộp, LNG, gross profit).",
    },
    "loi_nhuan_sau_thue": {
        "ten_hien_thi": "Lợi nhuận sau thuế",
        "tu_khoa": (
            "loi nhuan sau thue", "lai sau thue", "lai rong", "lnst", "net income",
            "net profit", "profit after tax", "loi nhuan rong", "earnings", "ma 60",
        ),
        "mo_ta": "Lợi nhuận sau thuế thu nhập doanh nghiệp toàn doanh nghiệp hợp nhất (BCKQKD Mã 60, LNST, lãi ròng, net income, net profit).",
    },
    "tien_thuan_hdkd": {
        "ten_hien_thi": "Tiền thuần từ hoạt động kinh doanh",
        "tu_khoa": (
            "tien thuan tu hoat dong kinh doanh", "tien tu hoat dong kinh doanh",
            "tien thuan tu hdkd", "tien thuan hdkd", "dong tien kinh doanh",
            "tien kinh doanh", "luu chuyen tien thuan tu hdkd",
            "luu chuyen tien thuan tu hoat dong kinh doanh",
            "luu chuyen tien thuan su dung vao hoat dong kinh doanh",
            "cfo", "operating cash flow", "cash flow from operations", "cash flow",
        ),
        "mo_ta": "Lưu chuyển tiền thuần từ hoặc sử dụng vào hoạt động kinh doanh (BCLCTT Mã 20, CFO, dòng tiền kinh doanh, operating cash flow).",
    },
    "tong_tai_san": {
        "ten_hien_thi": "Tổng tài sản",
        "tu_khoa": (
            "tong tai san", "tong cong tai san", "tai san", "tts",
            "total assets", "assets", "ma 270",
        ),
        "mo_ta": "Tổng cộng tài sản trên Bảng cân đối kế toán hợp nhất (CĐKT Mã 270, TTS, total assets).",
    },
    "no_phai_tra": {
        "ten_hien_thi": "Nợ phải trả",
        "tu_khoa": (
            "no phai tra", "tong no", "total liabilities", "liabilities",
            "debt", "ma 300",
        ),
        "mo_ta": "Tổng nợ phải trả trên Bảng cân đối kế toán hợp nhất (CĐKT Mã 300, total liabilities, tổng nợ).",
    },
    "von_chu_so_huu": {
        "ten_hien_thi": "Vốn chủ sở hữu",
        "tu_khoa": (
            "von chu so huu", "von chu", "vcsh", "total equity",
            "equity", "shareholders equity", "ma 400",
        ),
        "mo_ta": "Vốn chủ sở hữu trên Bảng cân đối kế toán hợp nhất (CĐKT Mã 400, VCSH, vốn chủ, total equity).",
    },
    "hang_ton_kho": {
        "ten_hien_thi": "Hàng tồn kho",
        "tu_khoa": (
            "hang ton kho", "ton kho", "hang luu kho", "htk", "inventory",
            "inventories", "ma 140",
        ),
        "mo_ta": "Hàng tồn kho thuần trên Bảng cân đối kế toán hợp nhất (CĐKT Mã 140, HTK, tồn kho, inventory).",
    },
    "tai_san_ngan_han": {
        "ten_hien_thi": "Tài sản ngắn hạn",
        "tu_khoa": (
            "tai san ngan han", "tsnh", "tai san luu dong",
            "current assets", "short-term assets", "short term assets", "ma 100",
        ),
        "mo_ta": "Tài sản ngắn hạn trên Bảng cân đối kế toán hợp nhất (CĐKT Mã 100, TSNH, current assets).",
    },
    "tien_va_tuong_duong_tien": {
        "ten_hien_thi": "Tiền và các khoản tương đương tiền",
        "tu_khoa": (
            "tien va cac khoan tuong duong tien", "tien va tuong duong tien",
            "tien mat va tuong duong tien", "tuong duong tien", "tien mat",
            "cash and cash equivalents", "cash equivalents", "cash", "ma 110",
        ),
        "mo_ta": "Tiền và các khoản tương đương tiền trên Bảng cân đối kế toán hợp nhất (CĐKT Mã 110, cash and cash equivalents).",
    },
    "dau_tu_tc_ngan_han": {
        "ten_hien_thi": "Đầu tư tài chính ngắn hạn",
        "tu_khoa": (
            "dau tu tai chinh ngan han", "dttc ngan han", "dau tu ngan han",
            "tien gui co ky han", "tien gui ngan han", "short-term financial investments",
            "short-term investments", "short term investments", "ma 120",
        ),
        "mo_ta": "Đầu tư tài chính ngắn hạn (gồm tiền gửi ngân hàng có kỳ hạn 3–12 tháng) trên CĐKT hợp nhất (Mã 120).",
    },
    "no_ngan_han": {
        "ten_hien_thi": "Nợ ngắn hạn",
        "tu_khoa": (
            "no ngan han", "nnh", "no phai tra ngan han",
            "current liabilities", "short-term liabilities", "short term liabilities", "ma 310",
        ),
        "mo_ta": "Nợ ngắn hạn trên Bảng cân đối kế toán hợp nhất (CĐKT Mã 310, NNH, current liabilities).",
    },
    "vay_ngan_han": {
        "ten_hien_thi": "Vay và nợ thuê tài chính ngắn hạn",
        "tu_khoa": (
            "vay va no thue tai chinh ngan han", "vay ngan han", "no vay ngan han",
            "vay no ngan han", "short-term debt", "short-term borrowings",
            "short term debt", "ma 320",
        ),
        "mo_ta": "Vay và nợ thuê tài chính ngắn hạn trên Bảng cân đối kế toán hợp nhất (CĐKT Mã 320, short-term debt).",
    },
    "vay_dai_han": {
        "ten_hien_thi": "Vay và nợ thuê tài chính dài hạn",
        "tu_khoa": (
            "vay va no thue tai chinh dai han", "vay dai han", "no vay dai han",
            "vay no dai han", "long-term debt", "long-term borrowings",
            "long term debt", "ma 338",
        ),
        "mo_ta": "Vay và nợ thuê tài chính dài hạn trên Bảng cân đối kế toán hợp nhất (CĐKT Mã 338, long-term debt).",
    },
    "gia_von_hang_ban": {
        "ten_hien_thi": "Giá vốn hàng bán",
        "tu_khoa": (
            "gia von hang ban va dich vu cung cap", "gia von hang ban",
            "gia von", "gvhb", "cogs", "cost of goods sold", "cost of sales", "ma 11",
        ),
        "mo_ta": "Giá vốn hàng bán trên BCKQKD hợp nhất (Mã 11, GVHB, COGS, cost of goods sold, chuẩn hóa >= 0).",
    },
    "chi_phi_lai_vay": {
        "ten_hien_thi": "Chi phí lãi vay",
        "tu_khoa": (
            "chi phi lai vay", "lai vay", "tien lai vay",
            "interest expense", "interest expenses", "ma 23",
        ),
        "mo_ta": "Chi phí lãi vay trên BCKQKD hợp nhất (Mã 23, chi tiết trong Mã 22, chuẩn hóa >= 0).",
    },
    "loi_nhuan_truoc_thue": {
        "ten_hien_thi": "Lợi nhuận trước thuế",
        "tu_khoa": (
            "tong loi nhuan ke toan truoc thue", "loi nhuan ke toan truoc thue",
            "loi nhuan truoc thue", "lai truoc thue", "lntt", "ebt", "pbt",
            "profit before tax", "ma 50",
        ),
        "mo_ta": "Tổng lợi nhuận kế toán trước thuế trên BCKQKD hợp nhất (Mã 50, LNTT, EBT, PBT).",
    },
    "khau_hao_tscd": {
        "ten_hien_thi": "Khấu hao TSCĐ và BĐSĐT",
        "tu_khoa": (
            "khau hao tscd va bdsdt", "khau hao tscd", "khau hao tai san co dinh",
            "khau hao", "khtscd", "d&a", "depreciation and amortization",
            "depreciation", "amortization", "amortisation", "ma 02 lctt",
        ),
        "mo_ta": "Khấu hao TSCĐ và BĐSĐT trên BCLCTT hợp nhất (Mã 02, D&A, chuẩn hóa >= 0).",
    },
    "mua_sam_tscd": {
        "ten_hien_thi": "Tiền chi mua sắm và xây dựng TSCĐ",
        "tu_khoa": (
            "tien chi mua sam va xay dung tscd", "mua sam xay dung tscd",
            "mua sam tscd", "chi mua sam tscd", "chi dau tu tscd",
            "capex", "capital expenditure", "capital expenditures",
            "purchase of fixed assets", "ma 21 lctt",
        ),
        "mo_ta": "Tiền chi để mua sắm, xây dựng TSCĐ trên BCLCTT hợp nhất (Mã 21, CapEx, giữ nguyên dấu âm <= 0).",
    },
}

# Ánh xạ công thức tài chính dẫn xuất -> bộ chỉ tiêu gốc bắt buộc phải nạp.
CONG_THUC_DAN_XUAT: dict[str, dict[str, Any]] = {
    "roe": {
        "tu_khoa": ("roe", "return on equity", "ty suat sinh loi tren von chu", "loi nhuan tren vcsh"),
        "chi_tieu": ("loi_nhuan_sau_thue", "von_chu_so_huu"),
    },
    "roa": {
        "tu_khoa": ("roa", "return on assets", "ty suat sinh loi tren tai san", "loi nhuan tren tong tai san"),
        "chi_tieu": ("loi_nhuan_sau_thue", "tong_tai_san"),
    },
    "bien_lai_gop": {
        "tu_khoa": ("bien lai gop", "bien loi nhuan gop", "ty le lai gop", "gross margin", "gross profit margin"),
        "chi_tieu": ("loi_nhuan_gop", "doanh_thu_thuan"),
    },
    "bien_rong": {
        "tu_khoa": ("bien rong", "bien lnst", "bien loi nhuan rong", "bien loi nhuan sau thue", "net margin", "net profit margin"),
        "chi_tieu": ("loi_nhuan_sau_thue", "doanh_thu_thuan"),
    },
    "no_tren_vcsh": {
        "tu_khoa": ("no/vcsh", "no tren vcsh", "no tren von chu", "d/e", "debt to equity", "debt/equity", "don bay tai chinh", "don bay", "he so no tren von"),
        "chi_tieu": ("no_phai_tra", "von_chu_so_huu"),
    },
    "ty_trong_ton_kho": {
        "tu_khoa": ("ty trong ton kho", "ton kho/tts", "ton kho tren tong tai san", "hang ton kho tren tong tai san", "inventory ratio", "inventory to assets"),
        "chi_tieu": ("hang_ton_kho", "tong_tai_san"),
    },
    "cfo_tren_lnst": {
        "tu_khoa": ("cfo/lnst", "cfo tren lnst", "chat luong loi nhuan", "cash conversion", "dong tien tren loi nhuan"),
        "chi_tieu": ("tien_thuan_hdkd", "loi_nhuan_sau_thue"),
    },
    "no_tren_tai_san": {
        "tu_khoa": ("no/tts", "no tren tong tai san", "no tren tai san", "ty le no tren tai san", "debt to assets", "debt ratio"),
        "chi_tieu": ("no_phai_tra", "tong_tai_san"),
    },
    "vong_quay_ton_kho": {
        "tu_khoa": ("vong quay ton kho", "vong quay hang ton kho", "inventory turnover"),
        "chi_tieu": ("gia_von_hang_ban", "hang_ton_kho"),
    },
    "so_ngay_ton_kho": {
        "tu_khoa": ("so ngay ton kho", "ngay ton kho", "dio", "days inventory outstanding"),
        "chi_tieu": ("gia_von_hang_ban", "hang_ton_kho"),
    },
    "thanh_toan_hien_hanh": {
        "tu_khoa": ("thanh toan hien hanh", "he so thanh toan hien hanh", "current ratio"),
        "chi_tieu": ("tai_san_ngan_han", "no_ngan_han"),
    },
    "thanh_toan_nhanh": {
        "tu_khoa": ("thanh toan nhanh", "he so thanh toan nhanh", "quick ratio", "acid test"),
        "chi_tieu": ("tai_san_ngan_han", "hang_ton_kho", "no_ngan_han"),
    },
    "thanh_toan_tien_mat": {
        "tu_khoa": ("thanh toan tien mat", "he so thanh toan tien mat", "thanh toan tuc thoi", "cash ratio"),
        "chi_tieu": ("tien_va_tuong_duong_tien", "no_ngan_han"),
    },
    "von_luu_dong_rong": {
        "tu_khoa": ("von luu dong rong", "von luu dong", "net working capital", "working capital", "nwc"),
        "chi_tieu": ("tai_san_ngan_han", "no_ngan_han"),
    },
    "tong_no_vay": {
        "tu_khoa": ("tong no vay", "no vay tai chinh", "tong vay", "total debt", "total borrowings"),
        "chi_tieu": ("vay_ngan_han", "vay_dai_han"),
    },
    "no_vay_tren_vcsh": {
        "tu_khoa": ("no vay/vcsh", "no vay tren vcsh", "no vay tren von chu", "vay/vcsh", "financial debt to equity"),
        "chi_tieu": ("vay_ngan_han", "vay_dai_han", "von_chu_so_huu"),
    },
    "no_vay_rong": {
        "tu_khoa": ("no vay rong", "no rong", "net debt"),
        "chi_tieu": ("vay_ngan_han", "vay_dai_han", "tien_va_tuong_duong_tien", "dau_tu_tc_ngan_han"),
    },
    "ebit": {
        "tu_khoa": ("ebit", "loi nhuan truoc lai vay va thue"),
        "chi_tieu": ("loi_nhuan_truoc_thue", "chi_phi_lai_vay"),
    },
    "ebitda": {
        "tu_khoa": ("ebitda",),
        "chi_tieu": ("loi_nhuan_truoc_thue", "chi_phi_lai_vay", "khau_hao_tscd"),
    },
    "bien_ebitda": {
        "tu_khoa": ("bien ebitda", "ebitda margin"),
        "chi_tieu": ("loi_nhuan_truoc_thue", "chi_phi_lai_vay", "khau_hao_tscd", "doanh_thu_thuan"),
    },
    "kha_nang_tra_lai": {
        "tu_khoa": ("kha nang tra lai", "he so thanh toan lai vay", "tra lai vay", "icr", "interest coverage", "interest coverage ratio"),
        "chi_tieu": ("loi_nhuan_truoc_thue", "chi_phi_lai_vay"),
    },
    "no_vay_tren_ebitda": {
        "tu_khoa": ("no vay/ebitda", "no vay tren ebitda", "debt/ebitda", "debt to ebitda", "net debt/ebitda"),
        "chi_tieu": ("vay_ngan_han", "vay_dai_han", "loi_nhuan_truoc_thue", "chi_phi_lai_vay", "khau_hao_tscd"),
    },
    "dong_tien_tu_do": {
        "tu_khoa": ("dong tien tu do", "fcf", "free cash flow"),
        "chi_tieu": ("tien_thuan_hdkd", "mua_sam_tscd"),
    },
    "bien_fcf": {
        "tu_khoa": ("bien fcf", "fcf margin", "ty le dong tien tu do"),
        "chi_tieu": ("tien_thuan_hdkd", "mua_sam_tscd", "doanh_thu_thuan"),
    },
    "thue_suat_hieu_dung": {
        "tu_khoa": ("thue suat hieu dung", "thue suat thuc te", "effective tax rate"),
        "chi_tieu": ("loi_nhuan_truoc_thue", "loi_nhuan_sau_thue"),
    },
}

OOS_PROTOTYPES: tuple[tuple[str, str], ...] = (
    ("chi_so_dinh_gia", "EPS lãi cơ bản trên cổ phiếu P/E P/B EV/EBITDA hệ số định giá cổ phiếu"),
    ("bao_cao_quy", "báo cáo tài chính theo quý Q1 Q2 Q3 Q4 bán niên 6 tháng đầu năm"),
    ("bao_cao_rieng_le", "báo cáo tài chính riêng lẻ của công ty mẹ chưa hợp nhất"),
    ("gia_co_phieu", "giá cổ phiếu hôm nay thị giá vốn hóa thị trường khối lượng giao dịch VNIndex"),
    ("khuyen_nghi", "có nên mua bán cổ phiếu khuyến nghị đầu tư dự báo giá năm tới mục tiêu giá"),
)

_OOS_HARD_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"\b(?:eps|p\s*/\s*e|p\s*/\s*b|ev\s*/\s*ebitda)\b",
     "Hệ thống chưa hỗ trợ các chỉ số định giá/thị trường ngoài 19 chỉ tiêu BCTC hợp nhất (EPS, P/E, P/B, EV/EBITDA)."),
    (r"\b(?:q[1-4]|theo\s+quy|bao\s+cao\s+quy|quy\s*(?:[1-4]|i{1,3}|iv|mot|hai|ba|bon|tu))\b",
     "Hệ thống chỉ hỗ trợ báo cáo hợp nhất theo năm; chưa hỗ trợ số liệu theo quý."),
    (r"\b(?:ban\s+nien|6\s*thang|nua\s+nam|soat\s+xet)\b",
     "Hệ thống chỉ hỗ trợ báo cáo hợp nhất năm đã kiểm toán; chưa hỗ trợ báo cáo bán niên."),
    (r"\b(?:rieng\s+le|bctc\s+rieng|cong\s+ty\s+me\s+rieng|bao\s+cao\s+me)\b",
     "Hệ thống chỉ hỗ trợ báo cáo tài chính hợp nhất; chưa hỗ trợ báo cáo riêng lẻ."),
    (r"\b(?:gia\s+co\s+phieu|thi\s+gia|von\s+hoa|vnindex|vn-index|co\s+tuc|thanh\s+khoan\s+san|klgd)\b",
     "Hệ thống chỉ tra cứu số liệu báo cáo tài chính kiểm toán, không cung cấp dữ liệu thị trường chứng khoán/giá cổ phiếu."),
    (r"\b(?:nen\s+mua|nen\s+ban|co\s+nen\s+dau\s+tu|khuyen\s+nghi|mua\s+hay\s+ban|du\s+bao|muc\s+tieu\s+gia|target\s+price)\b",
     "Hệ thống không đưa ra dự báo giá hay khuyến nghị mua/bán cổ phiếu."),
)

_QUALIFIERS_LAI = (
    "gop", "sau thue", "rong", "lnst", "lng", "bien", "roe", "roa",
    "gross", "net", "operating", "tndn", "truoc thue", "ty suat",
    "tren von", "tren tai san", "chat luong", "cfo/lnst",
    "lai vay", "tra lai", "lntt", "ebit", "ebitda", "ebt", "pbt",
    "ke toan truoc thue", "chi phi lai", "icr", "interest coverage",
)

_ALL_TICKERS_PHRASES = (
    "tat ca", "toan bo", "ca 4 ma", "bon ma", "4 ma",
    "cac cong ty", "cac doanh nghiep", "cac ma", "danh muc",
)


def _co_cum(text: str, phrases: tuple[str, ...]) -> bool:
    return any(re.search(r"(?<![a-z0-9])" + re.escape(p) + r"(?![a-z0-9])", text) for p in phrases)


def _tach_token_lexical(text: str) -> list[str]:
    norm = _chuan_hoa(text)
    words = re.findall(r"[a-z0-9]+", norm)
    tokens: list[str] = list(words)
    compact = " ".join(words)
    for n in (3, 4, 5):
        if len(compact) >= n:
            for i in range(len(compact) - n + 1):
                tokens.append(f"c{n}:{compact[i:i + n]}")
    return tokens


def _xay_vector_tfidf(docs: list[str]) -> tuple[dict[str, float], np.ndarray]:
    counters = [Counter(_tach_token_lexical(doc)) for doc in docs]
    n_docs = len(docs)
    df_counts: Counter[str] = Counter()
    for cnt in counters:
        for tok in cnt:
            df_counts[tok] += 1
    vocab_idf: dict[str, float] = {
        tok: math.log((n_docs + 1.0) / (df + 1.0)) + 1.0
        for tok, df in df_counts.items()
    }
    vocab_idx = {tok: idx for idx, tok in enumerate(vocab_idf)}
    mat = np.zeros((n_docs, len(vocab_idx)), dtype=np.float32)
    for row_i, cnt in enumerate(counters):
        for tok, tf in cnt.items():
            mat[row_i, vocab_idx[tok]] = (1.0 + math.log(tf)) * vocab_idf[tok]
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    norms = np.where(norms == 0.0, 1.0, norms)
    return vocab_idf, mat / norms


def _ma_hoa_query_tfidf(query: str, vocab_idf: dict[str, float]) -> np.ndarray:
    cnt = Counter(_tach_token_lexical(query))
    vec = np.zeros(len(vocab_idf), dtype=np.float32)
    for idx, (tok, idf) in enumerate(vocab_idf.items()):
        tf = cnt.get(tok, 0)
        if tf:
            vec[idx] = (1.0 + math.log(tf)) * idf
    norm = float(np.linalg.norm(vec))
    return vec / norm if norm > 0 else vec


def _nap_mo_ta_chi_tieu(danh_muc_path: Path | None = None) -> dict[str, dict[str, Any]]:
    """Đọc `data/danh_muc.csv` và gộp với từ điển 8 chỉ tiêu `v2` mặc định."""
    catalog: dict[str, dict[str, Any]] = {
        k: {
            "ten_hien_thi": v["ten_hien_thi"],
            "tu_khoa": list(v["tu_khoa"]),
            "mo_ta": v["mo_ta"],
        }
        for k, v in CHI_TIEU_V2_MO_TA.items()
    }
    tep = danh_muc_path or (Path(__file__).resolve().parents[2] / "data" / "danh_muc.csv")
    if tep.exists():
        with tep.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                if (row.get("loai") or "").strip() != "chi_tieu":
                    continue
                ma = (row.get("ma_chuan") or "").strip()
                if not ma:
                    continue
                ten = (row.get("ten_hien_thi") or "").strip()
                aliases = [
                    _chuan_hoa(a) for a in (row.get("ten_goi_khac") or "").split(";")
                    if _chuan_hoa(a)
                ]
                if ma not in catalog:
                    catalog[ma] = {
                        "ten_hien_thi": ten or ma,
                        "tu_khoa": aliases + ([_chuan_hoa(ten)] if ten else []),
                        "mo_ta": f"{ten}. Từ gọi khác: {', '.join(aliases)}.",
                    }
                else:
                    existing = set(catalog[ma]["tu_khoa"])
                    for a in aliases:
                        if a not in existing:
                            catalog[ma]["tu_khoa"].append(a)
                            existing.add(a)
                    if ten and aliases:
                        catalog[ma]["mo_ta"] = f"{catalog[ma]['mo_ta']} {ten}; {'; '.join(aliases)}."
    return catalog


def _tim_ma_cong_ty(text_norm: str, ma_hop_le: list[str] | tuple[str, ...]) -> list[str]:
    return tim_ma_cong_ty_dai_nhat(text_norm, ma_hop_le)


def _phat_hien_cong_thuc(text_norm: str) -> tuple[list[str], list[str]]:
    cong_thuc: list[str] = []
    chi_tieu_mo_rong: list[str] = []
    for ten_ct, info in CONG_THUC_DAN_XUAT.items():
        if _co_cum(text_norm, info["tu_khoa"]):
            cong_thuc.append(ten_ct)
            for ct in info["chi_tieu"]:
                if ct not in chi_tieu_mo_rong:
                    chi_tieu_mo_rong.append(ct)
    return cong_thuc, chi_tieu_mo_rong


class SchemaRetriever:
    """Bộ truy xuất schema ngữ nghĩa + lọc từ chối (Abstention Filter)."""

    def __init__(
        self,
        *,
        danh_muc_path: Path | None = None,
        model_name: str = MODEL_EMBEDDING_MAC_DINH,
        tau_oos: float = NGUONG_OOS_MAC_DINH,
        use_embedding: bool | None = None,
    ) -> None:
        self.catalog = _nap_mo_ta_chi_tieu(danh_muc_path)
        self.metric_keys = list(self.catalog.keys())
        self.metric_docs = [self.catalog[k]["mo_ta"] for k in self.metric_keys]
        self.oos_labels = [label for label, _ in OOS_PROTOTYPES]
        self.oos_docs = [desc for _, desc in OOS_PROTOTYPES]
        self.tau_oos = float(tau_oos)
        self.model_name = model_name
        self._model = None
        self.backend_embedding = "lexical"

        if use_embedding is not False:
            try:
                from sentence_transformers import SentenceTransformer  # type: ignore

                self._model = SentenceTransformer(model_name, device="cpu")
                self._metric_emb = self._encode_e5(self.metric_docs, is_query=False)
                self._oos_emb = self._encode_e5(self.oos_docs, is_query=False)
                self.backend_embedding = "e5"
            except Exception:
                if use_embedding is True:
                    raise
                self._model = None
                self.backend_embedding = "lexical"

        if self._model is None:
            all_docs = self.metric_docs + self.oos_docs
            self._vocab_idf, all_mat = _xay_vector_tfidf(all_docs)
            self._metric_emb = all_mat[: len(self.metric_docs)]
            self._oos_emb = all_mat[len(self.metric_docs) :]

    def _encode_e5(self, texts: list[str], *, is_query: bool) -> np.ndarray:
        prefix = "query: " if is_query else "passage: "
        emb = self._model.encode(
            [prefix + t for t in texts],
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return np.asarray(emb, dtype=np.float32)

    def _encode_query(self, query: str) -> np.ndarray:
        if self._model is not None:
            return self._encode_e5([query], is_query=True)[0]
        return _ma_hoa_query_tfidf(query, self._vocab_idf)

    def kiem_tra_ngoai_pham_vi(
        self,
        cau_hoi: str,
        *,
        q_vec: np.ndarray | None = None,
        co_khop_noi_bo: bool = False,
    ) -> tuple[bool, str | None, float]:
        """Trả `(is_oos, ly_do, max_oos_score)`."""
        text_norm = _chuan_hoa(cau_hoi)
        # Tránh nhầm "Vàng bạc Đá quý Phú Nhuận" thành báo cáo theo quý.
        text_sach_oos = re.sub(r"\bda\s+quy\b", " ", text_norm)
        for pattern, message in _OOS_HARD_PATTERNS:
            if re.search(pattern, text_sach_oos):
                return True, message, 1.0

        vec = q_vec if q_vec is not None else self._encode_query(cau_hoi)
        oos_scores = self._oos_emb @ vec
        max_score = float(np.max(oos_scores)) if len(oos_scores) else 0.0
        # Chỉ áp dụng prototype threshold khi Bi-Encoder e5 hoạt động và không có chỉ tiêu nội bộ khớp mạnh.
        if self.backend_embedding == "e5" and not co_khop_noi_bo and max_score >= self.tau_oos:
            idx = int(np.argmax(oos_scores))
            label = self.oos_labels[idx]
            return (
                True,
                f"Câu hỏi thuộc nhóm ngoài phạm vi hỗ trợ ({label}). Hệ thống chỉ trả lời trên {len(self.catalog)} chỉ tiêu BCTC hợp nhất năm.",
                max_score,
            )
        return False, None, max_score

    def truy_xuat(
        self,
        cau_hoi: str,
        ma_dang_chon: list[str] | None = None,
        top_k: int = 4,
        ma_hop_le: list[str] | tuple[str, ...] = MA_MAC_DINH,
        *,
        chi_tieu_ngu_canh: list[str] | None = None,
    ) -> dict[str, Any]:
        """Truy xuất Top-k chỉ tiêu liên quan kèm kiểm tra Abstention."""
        t0 = time.perf_counter()
        text_norm = _chuan_hoa(cau_hoi)
        if not text_norm:
            return {
                "trang_thai": "can_hoi_lai",
                "truong_can_lam_ro": ["cau_hoi"],
                "thong_diep": "Bạn muốn tra cứu hoặc so sánh thông tin gì?",
                "chi_tieu_lien_quan": [],
                "diem_chi_tieu": {},
                "cong_thuc_goi_y": [],
                "oos_score": 0.0,
                "backend_embedding": self.backend_embedding,
                "thoi_gian_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            }

        # 1. Tính điểm khớp công thức & từ khóa trực tiếp
        cong_thuc, mo_rong_cong_thuc = _phat_hien_cong_thuc(text_norm)
        khop_tu_khoa: dict[str, float] = {}
        for k, info in self.catalog.items():
            kws = tuple(info["tu_khoa"])
            if _co_cum(text_norm, kws):
                khop_tu_khoa[k] = 1.0
        co_khop_noi_bo = bool(cong_thuc or khop_tu_khoa)

        # 2. Vector similarity
        q_vec = self._encode_query(cau_hoi)
        sim_scores = self._metric_emb @ q_vec

        # 3. Kiểm tra Out-of-Scope
        is_oos, oos_msg, oos_score = self.kiem_tra_ngoai_pham_vi(
            cau_hoi, q_vec=q_vec, co_khop_noi_bo=co_khop_noi_bo
        )
        if is_oos:
            return {
                "trang_thai": "ngoai_pham_vi",
                "truong_can_lam_ro": [],
                "thong_diep": oos_msg,
                "chi_tieu_lien_quan": [],
                "diem_chi_tieu": {},
                "cong_thuc_goi_y": [],
                "oos_score": round(oos_score, 4),
                "backend_embedding": self.backend_embedding,
                "thoi_gian_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            }

        # 3b. Kiểm tra mã chứng khoán viết hoa ngoài danh mục hỗ trợ (vd. VNM, VIC, HPG)
        valid_set = {m.upper() for m in ma_hop_le}
        ma_trong_cau = _tim_ma_cong_ty(text_norm, ma_hop_le)
        matched_alias_words: set[str] = set()
        for code in ma_trong_cau:
            for phrase in CONG_TY_TEN_GOI_KHAC.get(code, ()):
                matched_alias_words.update(re.findall(r"[a-z0-9]+", phrase))
        allowed_upper = valid_set | VIET_TAT_HOP_LE | _EXTRA_ALLOWED_UPPER
        alpha_chars = [ch for ch in cau_hoi if ch.isalpha()]
        is_all_caps = bool(alpha_chars) and all(ch.isupper() for ch in alpha_chars)
        unknown_tickers = [] if is_all_caps else list(dict.fromkeys(
            tok for tok in re.findall(r"\b[A-Z]{3,5}\b", cau_hoi)
            if tok not in allowed_upper and tok.lower() not in matched_alias_words
        ))
        if unknown_tickers:
            return {
                "trang_thai": "ngoai_pham_vi",
                "truong_can_lam_ro": [],
                "thong_diep": (
                    f"Mã doanh nghiệp {', '.join(unknown_tickers)} nằm ngoài danh mục hỗ trợ "
                    f"({', '.join(sorted(valid_set))})."
                ),
                "chi_tieu_lien_quan": [],
                "diem_chi_tieu": {},
                "cong_thuc_goi_y": [],
                "ma_nhan_dien": [],
                "oos_score": round(oos_score, 4),
                "backend_embedding": self.backend_embedding,
                "thoi_gian_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            }

        # 4. Kiểm tra mơ hồ ("lãi"/"lợi nhuận" đứng riêng; phân biệt rõ "lãi" với "lại"!)
        co_dau_tv = any(ord(ch) > 127 for ch in cau_hoi)
        if co_dau_tv:
            co_lai_chung = bool(re.search(r"\b(?:lãi|lợi nhuận)\b", cau_hoi.lower()))
        else:
            text_sach_lai = re.sub(
                r"\b(?:xet lai|xem lai|quay lai|con lai|lai am|lai duong|lai tang|lai giam|lai thap|lai cao)\b",
                " ",
                text_norm,
            )
            co_lai_chung = bool(re.search(r"\b(?:lai|loi nhuan)\b", text_sach_lai))
        co_bo_nghia_lai = _co_cum(text_norm, _QUALIFIERS_LAI)
        if co_lai_chung and not co_bo_nghia_lai and not cong_thuc:
            return {
                "trang_thai": "can_hoi_lai",
                "truong_can_lam_ro": ["chi_tieu"],
                "thong_diep": "Bạn muốn xem lãi gộp hay lợi nhuận sau thuế?",
                "chi_tieu_lien_quan": ["loi_nhuan_gop", "loi_nhuan_sau_thue"],
                "diem_chi_tieu": {},
                "cong_thuc_goi_y": [],
                "oos_score": round(oos_score, 4),
                "backend_embedding": self.backend_embedding,
                "thoi_gian_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            }

        # 5. Xếp hạng Top-k + bảo đảm nạp đủ thành phần công thức dẫn xuất
        diem_tong: dict[str, float] = {}
        for idx, k in enumerate(self.metric_keys):
            score = float(sim_scores[idx])
            if k in khop_tu_khoa:
                score += 0.55
            if k in mo_rong_cong_thuc:
                score += 0.65
            diem_tong[k] = round(score, 4)

        ranked = sorted(self.metric_keys, key=lambda k: diem_tong[k], reverse=True)
        top_metrics: list[str] = []
        for k in mo_rong_cong_thuc:
            if k not in top_metrics:
                top_metrics.append(k)
        for k in ranked:
            if k not in top_metrics and len(top_metrics) < max(top_k, len(mo_rong_cong_thuc)):
                top_metrics.append(k)

        # 5b. Chặn câu hỏi không nêu bất kỳ chỉ tiêu hoặc công thức nào (vd. "Xếp hạng các doanh nghiệp năm 2025.")
        chi_tieu_ctx = [c for c in (chi_tieu_ngu_canh or []) if c in self.catalog]
        if not co_khop_noi_bo and not chi_tieu_ctx:
            return {
                "trang_thai": "can_hoi_lai",
                "truong_can_lam_ro": ["chi_tieu"],
                "thong_diep": (
                    "Bạn muốn xem hoặc xếp hạng theo chỉ tiêu nào "
                    "(doanh thu thuần, giá vốn, lợi nhuận gộp, LNTT, LNST, chi phí lãi vay, "
                    "tiền HĐKD, khấu hao, mua sắm TSCĐ, tài sản ngắn hạn, tiền & tương đương tiền, "
                    "đầu tư TC ngắn hạn, hàng tồn kho, tổng tài sản, nợ phải trả, nợ ngắn hạn, "
                    "vay ngắn/dài hạn, VCSH, ROE, ROA, thanh toán hiện hành, nợ vay ròng, ICR, EBIT, EBITDA, FCF...)?"
                ),
                "chi_tieu_lien_quan": [],
                "diem_chi_tieu": {},
                "cong_thuc_goi_y": [],
                "ma_nhan_dien": ma_trong_cau,
                "oos_score": round(oos_score, 4),
                "backend_embedding": self.backend_embedding,
                "thoi_gian_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            }
        if not co_khop_noi_bo and chi_tieu_ctx:
            for k in reversed(chi_tieu_ctx):
                if k in top_metrics:
                    top_metrics.remove(k)
                top_metrics.insert(0, k)
            top_metrics = top_metrics[: max(top_k, len(chi_tieu_ctx))]

        # 6. Kiểm tra thiếu mã doanh nghiệp (nếu không có trong câu, không chọn trên UI và không nói toàn bộ)
        ma_ui = [str(m).strip().upper() for m in (ma_dang_chon or []) if str(m).strip()]
        co_toan_danh_muc = _co_cum(text_norm, _ALL_TICKERS_PHRASES)
        if not ma_trong_cau and not ma_ui and not co_toan_danh_muc:
            ds_hop_le = sorted(valid_set)
            if len(ds_hop_le) >= 2:
                goi_y_ma = f"{', '.join(ds_hop_le[:-1])} hoặc {ds_hop_le[-1]}"
            else:
                goi_y_ma = ", ".join(ds_hop_le)
            return {
                "trang_thai": "can_hoi_lai",
                "truong_can_lam_ro": ["ma"],
                "thong_diep": f"Bạn muốn xét mã doanh nghiệp nào ({goi_y_ma})?",
                "chi_tieu_lien_quan": top_metrics,
                "diem_chi_tieu": {k: diem_tong[k] for k in top_metrics},
                "cong_thuc_goi_y": cong_thuc,
                "ma_nhan_dien": [],
                "oos_score": round(oos_score, 4),
                "backend_embedding": self.backend_embedding,
                "thoi_gian_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            }

        return {
            "trang_thai": "san_sang",
            "truong_can_lam_ro": [],
            "thong_diep": None,
            "chi_tieu_lien_quan": top_metrics,
            "diem_chi_tieu": {k: diem_tong[k] for k in top_metrics},
            "cong_thuc_goi_y": cong_thuc,
            "ma_nhan_dien": ma_trong_cau,
            "oos_score": round(oos_score, 4),
            "backend_embedding": self.backend_embedding,
            "thoi_gian_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }


_SINGLETON_CACHE: dict[tuple[bool | None, float], SchemaRetriever] = {}


def lay_retriever(
    *,
    use_embedding: bool | None = None,
    tau_oos: float = NGUONG_OOS_MAC_DINH,
) -> SchemaRetriever:
    """Trả singleton `SchemaRetriever` để tránh nạp lại model embedding mỗi lượt hỏi."""
    key = (use_embedding, float(tau_oos))
    if key not in _SINGLETON_CACHE:
        _SINGLETON_CACHE[key] = SchemaRetriever(use_embedding=use_embedding, tau_oos=tau_oos)
    return _SINGLETON_CACHE[key]


def truy_xuat_schema(
    cau_hoi: str,
    ma_dang_chon: list[str] | None = None,
    top_k: int = 4,
    ma_hop_le: list[str] | tuple[str, ...] = MA_MAC_DINH,
    *,
    use_embedding: bool | None = None,
    tau_oos: float = NGUONG_OOS_MAC_DINH,
) -> dict[str, Any]:
    """Hàm tiện ích gọi singleton retriever."""
    return lay_retriever(use_embedding=use_embedding, tau_oos=tau_oos).truy_xuat(
        cau_hoi,
        ma_dang_chon=ma_dang_chon,
        top_k=top_k,
        ma_hop_le=ma_hop_le,
    )


def tinh_chinh_nguong_tau(
    val_jsonl_path: str | Path,
    candidates: tuple[float, ...] = (0.78, 0.82, 0.85, 0.86, 0.88, 0.90, 0.92),
    *,
    use_embedding: bool | None = None,
) -> dict[str, Any]:
    """Tinh chỉnh ngưỡng `tau_oos` trên `val_sft.jsonl` (tuyệt đối KHÔNG dùng tập test)."""
    path = Path(val_jsonl_path)
    samples: list[tuple[str, bool]] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            cau_hoi = ""
            is_oos = False
            for msg in rec.get("messages") or []:
                if msg.get("role") == "assistant":
                    try:
                        payload = json.loads(msg.get("content") or "{}")
                        cau_hoi = str(payload.get("cau_hoi_viet_lai") or payload.get("cau_hoi_goc") or "")
                        is_oos = payload.get("trang_thai") == "ngoai_pham_vi"
                    except json.JSONDecodeError:
                        pass
            if cau_hoi:
                samples.append((cau_hoi, is_oos))

    if not samples:
        return {"tau_tot_nhat": NGUONG_OOS_MAC_DINH, "f1_tot_nhat": 0.0, "chi_tiet": []}

    best_tau = NGUONG_OOS_MAC_DINH
    best_f1 = -1.0
    chi_tiet: list[dict[str, Any]] = []
    # Nạp model và mã hóa tập Val một lần duy nhất trước vòng quét ngưỡng.
    ret = SchemaRetriever(use_embedding=use_embedding, tau_oos=NGUONG_OOS_MAC_DINH)
    precomputed: list[tuple[str, bool, np.ndarray, bool]] = []
    for q, gold_oos in samples:
        q_norm = _chuan_hoa(q)
        ct_hits, _ = _phat_hien_cong_thuc(q_norm)
        kw_hit = any(_co_cum(q_norm, tuple(info["tu_khoa"])) for info in ret.catalog.values())
        precomputed.append((q, gold_oos, ret._encode_query(q), bool(ct_hits or kw_hit)))

    for tau in candidates:
        ret.tau_oos = tau
        tp = fp = fn = 0
        for q, gold_oos, q_vec, co_khop in precomputed:
            pred_oos = ret.kiem_tra_ngoai_pham_vi(q, q_vec=q_vec, co_khop_noi_bo=co_khop)[0]
            if pred_oos and gold_oos:
                tp += 1
            elif pred_oos and not gold_oos:
                fp += 1
            elif not pred_oos and gold_oos:
                fn += 1
        prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
        chi_tiet.append({"tau": tau, "precision": round(prec, 4), "recall": round(rec, 4), "f1": round(f1, 4)})
        if f1 > best_f1:
            best_f1 = f1
            best_tau = tau

    return {
        "tau_tot_nhat": best_tau,
        "f1_tot_nhat": round(best_f1, 4),
        "so_mau_val": len(samples),
        "chi_tiet": chi_tiet,
    }
