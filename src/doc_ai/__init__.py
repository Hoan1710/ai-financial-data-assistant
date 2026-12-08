"""Phân hệ Document-AI: trích xuất 12 BCTC PDF ảnh scan bằng VLM + Accounting Constraint Re-prompting."""

from __future__ import annotations

__all__ = [
    "BCTC_REPORTS",
    "TT200_CDKT_CODES",
    "TT200_KQKD_CODES",
    "TT200_LCTT_CODES",
    "cham_ablation_vlm",
    "chuan_hoa_chi_tieu",
    "chuan_hoa_gia_tri_va_dau",
    "kiem_tra_rang_buoc_ke_toan",
    "render_pdf_pages",
    "resolve_pdf_path",
    "xuat_ban_nhap_v2",
]


def __getattr__(name: str):
    if name in __all__:
        from . import extract_bctc

        return getattr(extract_bctc, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
