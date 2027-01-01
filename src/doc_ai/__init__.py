"""Phân hệ Document-AI: trích xuất 12 BCTC PDF ảnh scan bằng VLM + Kiểm định TT200 5 tầng."""

from __future__ import annotations

__all__ = [
    "ALL_12_TICKERS",
    "BCTC_REPORTS",
    "TT200_CDKT_CODES",
    "TT200_KQKD_CODES",
    "TT200_LCTT_CODES",
    "UNSEEN_TEST_TICKERS",
    "cham_ablation_vlm",
    "chay_kiem_thu_tiem_loi",
    "chuan_hoa_chi_tieu",
    "chuan_hoa_gia_tri_va_dau",
    "discover_all_pdf_reports",
    "extract_batch_tt200",
    "extract_single_report_tt200",
    "kiem_dinh_bo_bctc",
    "kiem_dinh_mot_bao_cao",
    "kiem_tra_rang_buoc_ke_toan",
    "render_pdf_pages",
    "resolve_pdf_path",
    "xuat_ban_nhap_v2",
    "xuat_bao_cao_co_kiem_dinh",
]


def __getattr__(name: str):
    if name in {
        "chay_kiem_thu_tiem_loi",
        "kiem_dinh_bo_bctc",
        "kiem_dinh_mot_bao_cao",
    }:
        from . import luat_kiem_tra_tt200

        return getattr(luat_kiem_tra_tt200, name)
    if name in __all__:
        from . import extract_bctc

        return getattr(extract_bctc, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
