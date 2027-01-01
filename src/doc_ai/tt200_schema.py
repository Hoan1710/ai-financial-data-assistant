"""Lược đồ chuẩn Thông tư 200/2014/TT-BTC & 202/2014/TT-BTC cho BCTC hợp nhất Việt Nam.

Phục vụ tầng kiểm định số học 5 tầng (`src/doc_ai/luat_kiem_tra_tt200.py`) và pipeline
Document-AI (`src/doc_ai/extract_bctc.py`).

Nguyên tắc thiết kế:
- Giữ nguyên hợp đồng đầu ra `data/v2/` đúng 96 ô (4 mã × 3 năm × 8 chỉ tiêu).
- Các dòng thành phần TT200 và cột `nam_truoc` chỉ phục vụ tầng kiểm định/audit trung gian.
- Đánh dấu tường minh các mã chi tiết con (`23`, `411a`, `411b`, `421a`, `421b`) để
  tuyệt đối không cộng trùng vào tổng cha.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata


@dataclass(frozen=True)
class TT200LineSpec:
    bang: str  # "cdkt" | "kqkd" | "lctt"
    ma_so: str
    ten_chuan: str
    tu_khoa_hop_le: tuple[str, ...]
    tu_khoa_cam: tuple[str, ...] = ()
    bat_buoc: bool = False
    la_ma_con_chi_tiet: bool = False
    ma_chuan_v2: str | None = None


# ==============================================================================
# Hằng số nhóm mã TT200 dùng chung cho Rule Engine & Prompt Builder
# ==============================================================================

CDKT_CURRENT_ASSET_CODES: tuple[str, ...] = ("110", "120", "130", "140", "150")
CDKT_NON_CURRENT_ASSET_CODES: tuple[str, ...] = ("210", "220", "230", "240", "250", "260")

# Tuyệt đối KHÔNG chứa 411a, 411b, 421a, 421b để tránh cộng trùng vào Mã 410
CDKT_VCSH_DETAIL_CODES: tuple[str, ...] = (
    "411", "412", "413", "414", "415", "416", "417", "418", "419", "420", "421", "422", "429",
)
CDKT_VCSH_SUB_DETAIL_CODES: tuple[str, ...] = ("411a", "411b", "421a", "421b")
CDKT_VCSH_ALL_DRILLDOWN_CODES: tuple[str, ...] = (
    "411", "411a", "411b", "412", "413", "414", "415", "416", "417", "418", "419", "420",
    "421", "421a", "421b", "422", "429",
)

KQKD_EXPENSE_CODES_FOR_SIGN_DETECT: tuple[str, ...] = ("11", "25", "26")
KQKD_ALL_COST_CODES: tuple[str, ...] = ("02", "11", "22", "25", "26", "32")

LCTT_OPERATING_ADJ_CODES: tuple[str, ...] = ("01", "02", "03", "04", "05", "06", "07")
LCTT_WC_CODES: tuple[str, ...] = ("09", "10", "11", "12", "13", "14", "15", "16", "17")

# Ánh xạ 8 chỉ tiêu gốc v2 (giữ để tham chiếu tương thích ngược)
LEGACY_V2_8_MAPPING: dict[tuple[str, str], str] = {
    ("cdkt", "270"): "tong_tai_san",
    ("cdkt", "300"): "no_phai_tra",
    ("cdkt", "400"): "von_chu_so_huu",
    ("cdkt", "140"): "hang_ton_kho",
    ("kqkd", "10"): "doanh_thu_thuan",
    ("kqkd", "20"): "loi_nhuan_gop",
    ("kqkd", "60"): "loi_nhuan_sau_thue",
    ("lctt", "20"): "tien_thuan_hdkd",
}

# Ánh xạ đầy đủ 19 chỉ tiêu chuẩn hóa (8 gốc + 11 mở rộng)
CORE_V2_MAPPING: dict[tuple[str, str], str] = {
    # CĐKT (10 chỉ tiêu)
    ("cdkt", "100"): "tai_san_ngan_han",
    ("cdkt", "110"): "tien_va_tuong_duong_tien",
    ("cdkt", "120"): "dau_tu_tc_ngan_han",
    ("cdkt", "140"): "hang_ton_kho",
    ("cdkt", "270"): "tong_tai_san",
    ("cdkt", "300"): "no_phai_tra",
    ("cdkt", "310"): "no_ngan_han",
    ("cdkt", "320"): "vay_ngan_han",
    ("cdkt", "338"): "vay_dai_han",
    ("cdkt", "400"): "von_chu_so_huu",
    # KQKD (6 chỉ tiêu)
    ("kqkd", "10"): "doanh_thu_thuan",
    ("kqkd", "11"): "gia_von_hang_ban",
    ("kqkd", "20"): "loi_nhuan_gop",
    ("kqkd", "23"): "chi_phi_lai_vay",
    ("kqkd", "50"): "loi_nhuan_truoc_thue",
    ("kqkd", "60"): "loi_nhuan_sau_thue",
    # LCTT (3 chỉ tiêu)
    ("lctt", "02"): "khau_hao_tscd",
    ("lctt", "20"): "tien_thuan_hdkd",
    ("lctt", "21"): "mua_sam_tscd",
}
CORE_V2_REVERSE: dict[str, tuple[str, str]] = {v: k for k, v in CORE_V2_MAPPING.items()}

# Quy ước chuẩn hóa dấu khi xuất bảng số liệu đầu ra
POSITIVE_NORMALIZED_METRICS: frozenset[str] = frozenset({
    "gia_von_hang_ban",
    "chi_phi_lai_vay",
    "khau_hao_tscd",
})
CASH_OUTFLOW_METRICS: frozenset[str] = frozenset({
    "mua_sam_tscd",
})

# Các mã neo ưu tiên khi đối chiếu liên năm (19 chỉ tiêu cốt lõi + 2 mã neo cấu trúc 200, 440)
CROSS_YEAR_ANCHOR_CODES: tuple[tuple[str, str], ...] = (
    ("cdkt", "100"),
    ("cdkt", "110"),
    ("cdkt", "120"),
    ("cdkt", "140"),
    ("cdkt", "200"),
    ("cdkt", "270"),
    ("cdkt", "300"),
    ("cdkt", "310"),
    ("cdkt", "320"),
    ("cdkt", "338"),
    ("cdkt", "400"),
    ("cdkt", "440"),
    ("kqkd", "10"),
    ("kqkd", "11"),
    ("kqkd", "20"),
    ("kqkd", "23"),
    ("kqkd", "50"),
    ("kqkd", "60"),
    ("lctt", "02"),
    ("lctt", "20"),
    ("lctt", "21"),
)

# Danh mục mã không cần trích ở vòng 0 (chỉ lazy drill-down khi lỗi ở 400 / 440 / 270)
CDKT_LAZY_VCSH_CODES_SET: frozenset[str] = frozenset(CDKT_VCSH_ALL_DRILLDOWN_CODES)

# Mã TT200 vòng 0 cho từng bảng (tối ưu token nhưng đủ kiểm toàn bộ đẳng thức chính & 19 chỉ tiêu)
CDKT_ROUND0_CODES: tuple[str, ...] = (
    "100", "110", "111", "112", "120", "130", "140", "141", "149", "150",
    "200", "210", "220", "230", "240", "250", "260",
    "270", "300", "310", "320", "330", "338", "400", "410", "430", "440",
)
KQKD_ROUND0_CODES: tuple[str, ...] = (
    "01", "02", "10", "11", "20", "21", "22", "23", "24", "25", "26",
    "30", "31", "32", "40", "50", "51", "52", "60", "61", "62",
)
LCTT_ROUND0_CODES: tuple[str, ...] = (
    "01", "02", "03", "04", "05", "06", "07", "08",
    "09", "10", "11", "12", "13", "14", "15", "16", "17", "20", "21",
    "30", "40", "50", "60", "61", "70",
)

# ==============================================================================
# Toàn bộ danh mục TT200_SCHEMA
# ==============================================================================

_SPECS: tuple[TT200LineSpec, ...] = (
    # --- CĐKT (B01-DN/HN) ---
    TT200LineSpec("cdkt", "100", "Tài sản ngắn hạn", ("tai san ngan han", "current assets"), bat_buoc=True, ma_chuan_v2="tai_san_ngan_han"),
    TT200LineSpec("cdkt", "110", "Tiền và các khoản tương đương tiền", ("tien va cac khoan tuong duong tien", "tien va tuong duong tien", "cash and cash equivalents"), bat_buoc=True, ma_chuan_v2="tien_va_tuong_duong_tien"),
    TT200LineSpec("cdkt", "111", "Tiền", ("tien", "cash"), tu_khoa_cam=("tuong duong tien",)),
    TT200LineSpec("cdkt", "112", "Các khoản tương đương tiền", ("tuong duong tien", "cash equivalents")),
    TT200LineSpec("cdkt", "120", "Đầu tư tài chính ngắn hạn", ("dau tu tai chinh ngan han", "short-term financial investments", "short term financial investments"), ma_chuan_v2="dau_tu_tc_ngan_han"),
    TT200LineSpec("cdkt", "130", "Các khoản phải thu ngắn hạn", ("phai thu ngan han", "short-term receivables", "short term receivables")),
    TT200LineSpec("cdkt", "140", "Hàng tồn kho", ("hang ton kho", "ton kho", "inventories", "inventory"), tu_khoa_cam=("du phong giam gia",), bat_buoc=True, ma_chuan_v2="hang_ton_kho"),
    TT200LineSpec("cdkt", "141", "Hàng tồn kho (giá gốc)", ("hang ton kho", "ton kho", "inventories", "inventory"), tu_khoa_cam=("du phong giam gia",)),
    TT200LineSpec("cdkt", "149", "Dự phòng giảm giá hàng tồn kho", ("du phong giam gia", "provision for decline")),
    TT200LineSpec("cdkt", "150", "Tài sản ngắn hạn khác", ("tai san ngan han khac", "other current assets")),
    TT200LineSpec("cdkt", "200", "Tài sản dài hạn", ("tai san dai han", "non-current assets", "long-term assets", "long term assets"), bat_buoc=True),
    TT200LineSpec("cdkt", "210", "Các khoản phải thu dài hạn", ("phai thu dai han", "long-term receivables", "non-current receivables")),
    TT200LineSpec("cdkt", "220", "Tài sản cố định", ("tai san co dinh", "fixed assets")),
    TT200LineSpec("cdkt", "230", "Bất động sản đầu tư", ("bat dong san dau tu", "investment properties", "investment property")),
    TT200LineSpec("cdkt", "240", "Tài sản dở dang dài hạn", ("tai san do dang dai han", "long-term assets in progress")),
    TT200LineSpec("cdkt", "250", "Đầu tư tài chính dài hạn", ("dau tu tai chinh dai han", "long-term financial investments", "long-term investments")),
    TT200LineSpec("cdkt", "260", "Tài sản dài hạn khác", ("tai san dai han khac", "other non-current assets", "other long-term assets")),
    TT200LineSpec("cdkt", "270", "Tổng cộng tài sản", ("tong cong tai san", "tong tai san", "total assets"), bat_buoc=True, ma_chuan_v2="tong_tai_san"),
    TT200LineSpec("cdkt", "300", "Nợ phải trả", ("no phai tra", "tong no", "total liabilities", "liabilities"), bat_buoc=True, ma_chuan_v2="no_phai_tra"),
    TT200LineSpec("cdkt", "310", "Nợ ngắn hạn", ("no ngan han", "current liabilities", "short-term liabilities"), bat_buoc=True, ma_chuan_v2="no_ngan_han"),
    TT200LineSpec("cdkt", "320", "Vay và nợ thuê tài chính ngắn hạn", ("vay va no thue tai chinh ngan han", "no thue tai chinh ngan han", "vay ngan han", "short-term loans", "short-term borrowings", "short term borrowings", "short-term debt"), la_ma_con_chi_tiet=True, ma_chuan_v2="vay_ngan_han"),
    TT200LineSpec("cdkt", "330", "Nợ dài hạn", ("no dai han", "non-current liabilities", "long-term liabilities")),
    TT200LineSpec("cdkt", "338", "Vay và nợ thuê tài chính dài hạn", ("vay va no thue tai chinh dai han", "no thue tai chinh dai han", "vay dai han", "long-term loans", "long-term borrowings", "long term borrowings", "long-term debt"), la_ma_con_chi_tiet=True, ma_chuan_v2="vay_dai_han"),
    TT200LineSpec("cdkt", "400", "Vốn chủ sở hữu", ("von chu so huu", "owners' equity", "owners equity", "total equity", "equity"), bat_buoc=True, ma_chuan_v2="von_chu_so_huu"),
    TT200LineSpec("cdkt", "410", "Vốn chủ sở hữu (nhóm I)", ("von chu so huu", "owners' equity", "owners equity", "equity"), bat_buoc=True),
    TT200LineSpec("cdkt", "411", "Vốn góp của chủ sở hữu", ("von gop cua chu so huu", "von co phan", "share capital", "contributed capital")),
    TT200LineSpec("cdkt", "411a", "Cổ phiếu phổ thông có quyền biểu quyết", ("co phieu pho thong", "ordinary shares"), la_ma_con_chi_tiet=True),
    TT200LineSpec("cdkt", "411b", "Cổ phiếu ưu đãi", ("co phieu uu dai", "preference shares"), la_ma_con_chi_tiet=True),
    TT200LineSpec("cdkt", "412", "Thặng dư vốn cổ phần", ("thang du von co phan", "share premium")),
    TT200LineSpec("cdkt", "413", "Quyền chọn chuyển đổi trái phiếu", ("quyen chon chuyen doi", "conversion options")),
    TT200LineSpec("cdkt", "414", "Vốn khác của chủ sở hữu", ("von khac cua chu so huu", "other capital")),
    TT200LineSpec("cdkt", "415", "Cổ phiếu quỹ", ("co phieu quy", "treasury shares")),
    TT200LineSpec("cdkt", "416", "Chênh lệch đánh giá lại tài sản", ("chenh lech danh gia lai", "revaluation reserve")),
    TT200LineSpec("cdkt", "417", "Chênh lệch tỷ giá hối đoái", ("chenh lech ty gia", "foreign exchange differences")),
    TT200LineSpec("cdkt", "418", "Quỹ đầu tư phát triển", ("quy dau tu phat trien", "investment and development fund")),
    TT200LineSpec("cdkt", "419", "Quỹ hỗ trợ sắp xếp doanh nghiệp", ("quy ho tro sap xep", "enterprise reorganisation")),
    TT200LineSpec("cdkt", "420", "Quỹ khác thuộc vốn chủ sở hữu", ("quy khac thuoc von chu so huu", "other equity funds")),
    TT200LineSpec("cdkt", "421", "Lợi nhuận sau thuế chưa phân phối", ("loi nhuan sau thue chua phan phoi", "undistributed earnings", "retained earnings")),
    TT200LineSpec("cdkt", "421a", "LNST chưa phân phối lũy kế đến cuối kỳ trước", ("den cuoi nam truoc", "den cuoi ky truoc", "prior year", "prior period", "accumulated"), la_ma_con_chi_tiet=True),
    TT200LineSpec("cdkt", "421b", "LNST chưa phân phối kỳ này", ("chua phan phoi nam nay", "chua phan phoi ky nay", "current year", "current period"), la_ma_con_chi_tiet=True),
    TT200LineSpec("cdkt", "422", "Nguồn vốn đầu tư XDCB", ("nguon von dau tu xdcb", "xay dung co ban", "capital expenditure fund")),
    TT200LineSpec("cdkt", "429", "Lợi ích cổ đông không kiểm soát", ("co dong khong kiem soat", "non-controlling interests", "non controlling interests")),
    TT200LineSpec("cdkt", "430", "Nguồn kinh phí và quỹ khác", ("nguon kinh phi va quy khac", "nguon kinh phi", "other sources and funds")),
    TT200LineSpec("cdkt", "440", "Tổng cộng nguồn vốn", ("tong cong nguon von", "tong nguon von", "total resources", "total liabilities and equity"), bat_buoc=True),

    # --- KQKD (B02-DN/HN) ---
    TT200LineSpec("kqkd", "01", "Doanh thu bán hàng và cung cấp dịch vụ", ("doanh thu ban hang", "tong doanh thu", "gross revenue", "total revenue", "revenue from sales"), bat_buoc=True),
    TT200LineSpec("kqkd", "02", "Các khoản giảm trừ doanh thu", ("giam tru doanh thu", "revenue deductions", "sales deductions")),
    TT200LineSpec("kqkd", "10", "Doanh thu thuần về bán hàng và cung cấp dịch vụ", ("doanh thu thuan", "net revenue", "net sales"), bat_buoc=True, ma_chuan_v2="doanh_thu_thuan"),
    TT200LineSpec("kqkd", "11", "Giá vốn hàng bán và dịch vụ cung cấp", ("gia von", "cost of goods sold", "cost of sales"), bat_buoc=True, ma_chuan_v2="gia_von_hang_ban"),
    TT200LineSpec("kqkd", "20", "Lợi nhuận gộp về bán hàng và cung cấp dịch vụ", ("loi nhuan gop", "lai gop", "gross profit"), bat_buoc=True, ma_chuan_v2="loi_nhuan_gop"),
    TT200LineSpec("kqkd", "21", "Doanh thu hoạt động tài chính", ("doanh thu hoat dong tai chinh", "financial income", "finance income")),
    TT200LineSpec("kqkd", "22", "Chi phí tài chính", ("chi phi tai chinh", "financial expenses", "finance expenses")),
    TT200LineSpec("kqkd", "23", "Trong đó: Chi phí lãi vay", ("chi phi lai vay", "interest expenses", "interest expense"), la_ma_con_chi_tiet=True, ma_chuan_v2="chi_phi_lai_vay"),
    TT200LineSpec("kqkd", "24", "Phần lãi/(lỗ) trong công ty liên doanh, liên kết", ("lien doanh", "lien ket", "associates", "joint ventures")),
    TT200LineSpec("kqkd", "25", "Chi phí bán hàng", ("chi phi ban hang", "selling expenses")),
    TT200LineSpec("kqkd", "26", "Chi phí quản lý doanh nghiệp", ("chi phi quan ly", "general and administration", "administrative expenses")),
    TT200LineSpec("kqkd", "30", "Lợi nhuận thuần từ hoạt động kinh doanh", ("loi nhuan thuan tu hoat dong kinh doanh", "operating profit", "net operating profit"), bat_buoc=True),
    TT200LineSpec("kqkd", "31", "Thu nhập khác", ("thu nhap khac", "other income")),
    TT200LineSpec("kqkd", "32", "Chi phí khác", ("chi phi khac", "other expenses")),
    TT200LineSpec("kqkd", "40", "Lợi nhuận/(lỗ) khác", ("loi nhuan khac", "lo khac", "ket qua tu cac hoat dong khac", "ket qua cua cac hoat dong khac", "hoat dong khac", "other profit", "other loss"),),
    TT200LineSpec("kqkd", "50", "Tổng lợi nhuận kế toán trước thuế", ("loi nhuan ke toan truoc thue", "lo ke toan truoc thue", "tong loi nhuan truoc thue", "loi nhuan truoc thue", "lo truoc thue", "profit before tax", "accounting profit before tax"), bat_buoc=True, ma_chuan_v2="loi_nhuan_truoc_thue"),
    TT200LineSpec("kqkd", "51", "Chi phí thuế TNDN hiện hành", ("thue tndn hien hanh", "thue thu nhap doanh nghiep hien hanh", "thue thu nhap hien hanh", "current tax", "current income tax", "current corporate income tax")),
    TT200LineSpec("kqkd", "52", "Chi phí/(thu nhập) thuế TNDN hoãn lại", ("thue tndn hoan lai", "thue thu nhap doanh nghiep hoan lai", "thue thu nhap hoan lai", "deferred tax", "deferred income tax")),
    TT200LineSpec("kqkd", "60", "Lợi nhuận sau thuế TNDN", ("loi nhuan sau thue", "lo sau thue", "loi nhuan thuan sau thue", "profit after tax", "net profit", "net income"), tu_khoa_cam=("co dong cong ty me", "co dong cua cong ty me", "cua cong ty me", "co dong khong kiem soat", "loi ich co dong", "khong kiem soat"), bat_buoc=True, ma_chuan_v2="loi_nhuan_sau_thue"),
    TT200LineSpec("kqkd", "61", "LNST của cổ đông công ty mẹ", ("co dong cong ty me", "co dong cua cong ty me", "cua cong ty me", "cong ty me", "chu so huu cua cong ty", "owners of the parent", "equity holders of the parent", "shareholders of the parent", "attributable to parent")),
    TT200LineSpec("kqkd", "62", "LNST của cổ đông không kiểm soát", ("co dong khong kiem soat", "loi ich khong kiem soat", "khong kiem soat", "non-controlling interests", "non controlling interests")),

    # --- LCTT gián tiếp (B03-DN/HN) ---
    TT200LineSpec("lctt", "01", "Lợi nhuận kế toán trước thuế", ("loi nhuan ke toan truoc thue", "lo ke toan truoc thue", "loi nhuan truoc thue", "lo truoc thue", "profit before tax"), bat_buoc=True),
    TT200LineSpec("lctt", "02", "Khấu hao TSCĐ và BĐSĐT", ("khau hao", "depreciation", "amortisation", "amortization"), ma_chuan_v2="khau_hao_tscd"),
    TT200LineSpec("lctt", "03", "Các khoản dự phòng", ("du phong", "provisions", "provision")),
    TT200LineSpec("lctt", "04", "Lãi/lỗ chênh lệch tỷ giá đánh giá lại", ("chenh lech ty gia", "foreign exchange")),
    TT200LineSpec("lctt", "05", "Lãi/lỗ từ hoạt động đầu tư", ("hoat dong dau tu", "investing activities")),
    TT200LineSpec("lctt", "06", "Chi phí lãi vay", ("chi phi lai vay", "interest expense")),
    TT200LineSpec("lctt", "07", "Các khoản điều chỉnh khác", ("dieu chinh khac", "other adjustments")),
    TT200LineSpec("lctt", "08", "Lợi nhuận từ HĐKD trước thay đổi vốn lưu động", ("truoc thay doi von luu dong", "truoc nhung thay doi von luu dong", "before changes in working capital"), bat_buoc=True),
    TT200LineSpec("lctt", "09", "Tăng/giảm các khoản phải thu", ("phai thu", "receivables")),
    TT200LineSpec("lctt", "10", "Tăng/giảm hàng tồn kho", ("hang ton kho", "ton kho", "inventories", "inventory")),
    TT200LineSpec("lctt", "11", "Tăng/giảm các khoản phải trả", ("phai tra", "payables")),
    TT200LineSpec("lctt", "12", "Tăng/giảm chi phí trả trước", ("chi phi tra truoc", "cac khoan tra truoc", "prepaid expenses")),
    TT200LineSpec("lctt", "13", "Tăng/giảm chứng khoán kinh doanh", ("chung khoan kinh doanh", "trading securities")),
    TT200LineSpec("lctt", "14", "Tiền lãi vay đã trả", ("lai vay da tra", "tien lai vay va chi phi tai chinh", "interest paid")),
    TT200LineSpec("lctt", "15", "Thuế thu nhập doanh nghiệp đã nộp", ("thue thu nhap doanh nghiep da nop", "thue tndn da nop", "income tax paid", "corporate income tax paid")),
    TT200LineSpec("lctt", "16", "Tiền thu khác từ hoạt động kinh doanh", ("tien thu khac", "other receipts")),
    TT200LineSpec("lctt", "17", "Tiền chi khác cho hoạt động kinh doanh", ("tien chi khac", "other payments")),
    TT200LineSpec("lctt", "20", "Lưu chuyển tiền thuần từ hoạt động kinh doanh", ("hoat dong kinh doanh", "operating activities"), bat_buoc=True, ma_chuan_v2="tien_thuan_hdkd"),
    TT200LineSpec("lctt", "21", "Tiền chi để mua sắm, xây dựng TSCĐ và các TSDH khác", ("mua sam", "tien chi mua tai san co dinh", "mua tai san co dinh", "tien chi mua tscd", "xay dung tai san co dinh", "xay dung tscd", "purchase of fixed assets", "purchases of fixed assets", "capital expenditure", "acquisitions of fixed assets"), la_ma_con_chi_tiet=True, ma_chuan_v2="mua_sam_tscd"),
    TT200LineSpec("lctt", "30", "Lưu chuyển tiền thuần từ hoạt động đầu tư", ("hoat dong dau tu", "investing activities")),
    TT200LineSpec("lctt", "40", "Lưu chuyển tiền thuần từ hoạt động tài chính", ("hoat dong tai chinh", "financing activities")),
    TT200LineSpec("lctt", "50", "Lưu chuyển tiền thuần trong năm", ("luu chuyen tien thuan trong nam", "luu chuyen tien thuan trong ky", "luu chuyen tien va tuong duong tien thuan", "tien thuan trong nam", "tien thuan trong ky", "net cash flows", "net increase", "net decrease"), bat_buoc=True),
    TT200LineSpec("lctt", "60", "Tiền và tương đương tiền đầu năm", ("dau nam", "dau ky", "beginning of the year", "beginning of year"), bat_buoc=True),
    TT200LineSpec("lctt", "61", "Ảnh hưởng của thay đổi tỷ giá quy đổi ngoại tệ", ("ty gia hoi doai", "quy doi ngoai te", "effect of exchange rate")),
    TT200LineSpec("lctt", "70", "Tiền và tương đương tiền cuối năm", ("cuoi nam", "cuoi ky", "end of the year", "end of year"), bat_buoc=True),
)

TT200_SCHEMA: dict[tuple[str, str], TT200LineSpec] = {
    (spec.bang, spec.ma_so): spec for spec in _SPECS
}

_ZERO_DASH_TOKENS: frozenset[str] = frozenset({"-", "–", "—", "―", "−"})


# ==============================================================================
# Hàm chuẩn hóa chuỗi, mã số, đơn vị & kiểm tra định dạng số
# ==============================================================================

def normalize_text(text: str | None) -> str:
    """Chuyển chuỗi về chữ thường không dấu, thay `đ -> d`, gộp khoảng trắng."""
    raw = str(text or "").lower().replace("đ", "d")
    decomposed = unicodedata.normalize("NFD", raw)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return " ".join(stripped.split())


def normalize_tt200_code(ma_so: str | int | None, bang: str | None = None) -> str:
    """Chuẩn hóa mã số TT200: giữ hậu tố chữ (`411a`, `421a`, `421b`), pad 2 chữ số cho KQKD/LCTT."""
    raw = str(ma_so or "").strip()
    if not raw:
        return ""
    cleaned = re.sub(r"\s+", "", raw).lower()
    # Chỉ nhận chuỗi bắt đầu bằng chữ số + tối đa 1 chữ cái hậu tố (vd. "01", "270", "421a")
    match = re.fullmatch(r"(\d+)([a-z]?)", cleaned)
    if not match:
        return ""
    digits, suffix = match.group(1), match.group(2)
    bang_norm = str(bang or "").strip().lower()
    if bang_norm in {"kqkd", "lctt"} and len(digits) == 1 and not suffix:
        digits = digits.zfill(2)
    return f"{digits}{suffix}"


def normalize_unit(don_vi: str | None) -> tuple[str, int]:
    """Chuẩn hóa đơn vị tính về `(ten_don_vi_chuan, he_so_nhan_sang_dong)`."""
    if don_vi is None or str(don_vi).strip() == "":
        return "khong_xac_dinh", 0
    norm = normalize_text(don_vi).replace("_", " ")
    # Bỏ ký tự phụ không phải chữ
    compact = re.sub(r"[^a-z\s]", " ", norm)
    compact = " ".join(compact.split())
    if compact in {"dong", "vnd", "vn dong", "viet nam dong", "vietnam dong", "d"}:
        return "dong", 1
    if "ty" in compact and ("dong" in compact or "vnd" in compact or compact == "ty"):
        return "ty_dong", 1_000_000_000
    if "trieu" in compact and ("dong" in compact or "vnd" in compact or compact == "trieu"):
        return "trieu_dong", 1_000_000
    if ("nghin" in compact or "ngan" in compact) and ("dong" in compact or "vnd" in compact or compact in {"nghin", "ngan"}):
        return "nghin_dong", 1_000
    if compact in {"trieu dong", "trieu vnd", "million vnd"}:
        return "trieu_dong", 1_000_000
    if compact in {"nghin dong", "ngan dong", "thousand vnd"}:
        return "nghin_dong", 1_000
    if compact in {"ty dong", "billion vnd"}:
        return "ty_dong", 1_000_000_000
    return "khong_xac_dinh", 0


def get_line_spec(bang: str, ma_so: str) -> TT200LineSpec | None:
    bang_norm = str(bang or "").strip().lower()
    code_norm = normalize_tt200_code(ma_so, bang_norm)
    return TT200_SCHEMA.get((bang_norm, code_norm))


def get_required_codes(bang: str) -> list[str]:
    bang_norm = str(bang or "").strip().lower()
    return [
        spec.ma_so for spec in _SPECS
        if spec.bang == bang_norm and spec.bat_buoc
    ]


def validate_number_format(gia_tri_text: str | None, don_vi: str = "dong") -> tuple[bool, str | None]:
    """Kiểm tra nghiêm ngặt định dạng chuỗi số BCTC Việt Nam.

    - Chấp nhận `-` / `–` / `—` / `0` / `(0)`.
    - Chặn ngoặc đơn không cân đối (`(123`, `123)`).
    - Chặn nhóm nghìn không đủ 3 chữ số (`70.427.84.123.456`, `12.34.567`).
    - Cấm phần thập phân khi `don_vi` quy chuẩn là `dong`.
    """
    text = str(gia_tri_text if gia_tri_text is not None else "").strip()
    if not text:
        return True, None
    if text in _ZERO_DASH_TOKENS:
        return True, None

    # Kiểm tra ngoặc cân đối
    open_cnt = text.count("(")
    close_cnt = text.count(")")
    if open_cnt != close_cnt or open_cnt > 1:
        return False, f"Ngoặc đơn không cân đối trong '{text}'."
    inner = text
    if open_cnt == 1:
        if not (inner.startswith("(") and inner.endswith(")")):
            return False, f"Ngoặc đơn không bao trọn giá trị trong '{text}'."
        inner = inner[1:-1].strip()

    if not inner:
        return False, f"Giá trị rỗng trong ngoặc '{text}'."
    if inner in _ZERO_DASH_TOKENS:
        return True, None

    # Cho phép tối đa 1 dấu trừ ở đầu
    inner = inner.replace("−", "-")
    if inner.startswith("-"):
        inner = inner[1:].strip()
    if not inner:
        return False, f"Chỉ có dấu âm không có chữ số trong '{text}'."

    # Bỏ khoảng trắng phân tách nghìn? Chỉ chấp nhận nếu không lẫn dấu chấm/phẩy
    if re.search(r"[^\d.,]", inner):
        return False, f"Chứa ký tự lạ ngoài chữ số và dấu phân tách trong '{text}'."

    unit_name, _ = normalize_unit(don_vi)
    is_dong = unit_name == "dong"

    if "." not in inner and "," not in inner:
        if re.fullmatch(r"\d+", inner):
            return True, None
        return False, f"Định dạng số nguyên không hợp lệ: '{text}'."

    has_dot = "." in inner
    has_comma = "," in inner

    if has_dot and has_comma:
        # Cả chấm lẫn phẩy -> dấu cuối cùng là dấu thập phân
        if is_dong:
            return False, f"Đơn vị 'dong' không được có phần thập phân trong '{text}'."
        if inner.rfind(",") > inner.rfind("."):
            ok = bool(re.fullmatch(r"\d{1,3}(?:\.\d{3})+,\d{1,2}", inner))
        else:
            ok = bool(re.fullmatch(r"\d{1,3}(?:,\d{3})+\.\d{1,2}", inner))
        if not ok:
            return False, f"Nhóm nghìn hoặc phần thập phân sai quy chuẩn trong '{text}'."
        return True, None

    if has_dot:
        # Trường hợp 1: nhóm nghìn Việt Nam bằng dấu chấm (mọi nhóm sau phải đúng 3 chữ số)
        if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", inner):
            return True, None
        # Trường hợp 2: số thập phân đơn vị != dong (chỉ 1 dấu chấm, không quá 2 số lẻ)
        if not is_dong and re.fullmatch(r"\d+\.\d{1,2}", inner):
            return True, None
        if is_dong and re.fullmatch(r"\d+\.\d{1,2}", inner):
            return False, f"Đơn vị 'dong' không được có phần thập phân trong '{text}'."
        return False, f"Nhóm nghìn không đủ 3 chữ số trong '{text}'."

    # Chỉ có dấu phẩy
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+", inner):
        return True, None
    if not is_dong and re.fullmatch(r"\d+,\d{1,2}", inner):
        return True, None
    if is_dong and re.fullmatch(r"\d+,\d{1,2}", inner):
        return False, f"Đơn vị 'dong' không được có phần thập phân trong '{text}'."
    return False, f"Nhóm nghìn không đủ 3 chữ số trong '{text}'."


def parse_accounting_number(
    gia_tri_text: str | None,
    gia_tri_so: int | float | str | None = None,
    don_vi: str = "dong",
) -> tuple[int | None, bool, str | None]:
    """Chuẩn hóa giá trị kế toán về `(gia_tri_dong, co_ngoac_am, format_error)`.

    - Dấu gạch ngang `-` / `–` / `—` trả `(0, False, None)`.
    - Số đặt trong ngoặc đơn `(...)` hoặc dấu trừ đầu bắt buộc âm.
    - Kiểm tra định dạng nhóm nghìn bằng `validate_number_format` trước khi parse.
    """
    text = str(gia_tri_text if gia_tri_text is not None else "").strip()
    co_ngoac_am = text.startswith("(") and text.endswith(")") and text.count("(") == 1 and text.count(")") == 1
    co_dau_tru = text.startswith("-") or text.startswith("−")

    unit_name, multiplier = normalize_unit(don_vi)
    if multiplier == 0:
        return None, co_ngoac_am, f"Đơn vị không xác định: '{don_vi}'."

    if text:
        if text in _ZERO_DASH_TOKENS:
            return 0, False, None
        fmt_ok, fmt_err = validate_number_format(text, unit_name)
        if not fmt_ok:
            return None, co_ngoac_am, fmt_err

        cleaned = text
        if co_ngoac_am:
            cleaned = cleaned[1:-1].strip()
        if cleaned in _ZERO_DASH_TOKENS:
            return 0, False, None
        cleaned = cleaned.replace("−", "-")
        if cleaned.startswith("-"):
            co_dau_tru = True
            cleaned = cleaned[1:].strip()

        if "." in cleaned and "," in cleaned:
            if cleaned.rfind(".") > cleaned.rfind(","):
                cleaned = cleaned.replace(",", "")
            else:
                cleaned = cleaned.replace(".", "").replace(",", ".")
        elif "." in cleaned:
            if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", cleaned):
                cleaned = cleaned.replace(".", "")
        elif "," in cleaned:
            if re.fullmatch(r"\d{1,3}(?:,\d{3})+", cleaned):
                cleaned = cleaned.replace(",", "")
            else:
                cleaned = cleaned.replace(",", ".")

        try:
            parsed = float(cleaned)
        except ValueError:
            return None, co_ngoac_am, f"Không parse được chuỗi số '{text}'."

        if (co_ngoac_am or co_dau_tru) and parsed != 0:
            parsed = -abs(parsed)
        return int(round(parsed * multiplier)), co_ngoac_am, None

    if gia_tri_so is not None and str(gia_tri_so).strip() != "":
        try:
            parsed = float(gia_tri_so)
        except (TypeError, ValueError):
            return None, co_ngoac_am, f"Không parse được gia_tri_so='{gia_tri_so}'."
        return int(round(parsed * multiplier)), co_ngoac_am, None

    return None, co_ngoac_am, None
