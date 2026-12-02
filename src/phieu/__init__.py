"""Phiếu độc lập từ kết quả tính số của Hoan."""

from .loi_nhan_xet import tao_nhan_xet
from .xuat_phieu import tao_html, tao_ten_tep, xuat_phieu

# Tên hàm mà app.phieu_adapter dò tìm khi tải phiếu.
tao_phieu_html = tao_html

__all__ = ["tao_nhan_xet", "tao_html", "tao_phieu_html", "tao_ten_tep", "xuat_phieu"]
