"""Phiếu độc lập từ kết quả tính số của Hoan (v1 & v2 + Grounded NLG Verifier)."""

from .loi_nhan_xet import (
    dinh_dang_so,
    dinh_dang_tien,
    tao_nhan_xet,
    verify_commentary_numbers,
)
from .xuat_phieu import tao_html, tao_ten_tep, xuat_phieu

# Tên hàm mà app.phieu_adapter dò tìm khi tải phiếu.
tao_phieu_html = tao_html

__all__ = [
    "dinh_dang_so",
    "dinh_dang_tien",
    "tao_nhan_xet",
    "tao_html",
    "tao_phieu_html",
    "tao_ten_tep",
    "verify_commentary_numbers",
    "xuat_phieu",
]
