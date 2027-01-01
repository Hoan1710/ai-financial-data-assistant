"""Unit tests toàn diện cho hệ thống luật kiểm định BCTC TT200 5 tầng (`src/doc_ai/`)."""

from __future__ import annotations

import copy
import unittest

from src.doc_ai.luat_kiem_tra_tt200 import (
    _make_clean_2year_synthetic_reports,
    chay_kiem_thu_tiem_loi,
    detect_kqkd_sign_convention,
    kiem_dinh_bo_bctc,
    kiem_dinh_mot_bao_cao,
    kiem_tra_canh_bao_mem,
    kiem_tra_cdkt_chi_tiet,
    kiem_tra_dau_vao,
    kiem_tra_kqkd,
    kiem_tra_lctt,
    kiem_tra_lien_bao_cao,
    kiem_tra_lien_nam,
    chuan_hoa_report_extraction,
)
from src.doc_ai.tt200_schema import (
    normalize_tt200_code,
    normalize_unit,
    parse_accounting_number,
    validate_number_format,
)


def _find_row(report: dict, bang: str, ma_so: str) -> dict:
    for row in report["tables"][bang]["rows"]:
        if row["ma_so"] == ma_so:
            return row
    raise KeyError(f"{bang}:{ma_so}")


class TestTT200Schema(unittest.TestCase):
    def test_normalize_code_and_unit(self) -> None:
        self.assertEqual(normalize_tt200_code("1", "kqkd"), "01")
        self.assertEqual(normalize_tt200_code("8", "lctt"), "08")
        self.assertEqual(normalize_tt200_code("421a", "cdkt"), "421a")
        self.assertEqual(normalize_tt200_code("421B ", "cdkt"), "421b")
        self.assertEqual(normalize_unit("VND"), ("dong", 1))
        self.assertEqual(normalize_unit("triệu đồng"), ("trieu_dong", 1_000_000))
        self.assertEqual(normalize_unit("nghìn đồng"), ("nghin_dong", 1_000))
        self.assertEqual(normalize_unit("abc xyz"), ("khong_xac_dinh", 0))

    def test_validate_number_format_and_parse(self) -> None:
        self.assertEqual(validate_number_format("70.427.849.123.456", "dong"), (True, None))
        self.assertEqual(validate_number_format("(42.388.528.779)", "dong"), (True, None))
        self.assertEqual(validate_number_format("-", "dong"), (True, None))
        # Nhóm nghìn không đủ 3 chữ số
        ok, err = validate_number_format("70.427.84.123.456", "dong")
        self.assertFalse(ok)
        self.assertIsNotNone(err)
        ok2, _ = validate_number_format("12.34.567", "dong")
        self.assertFalse(ok2)
        # Đơn vị đồng không được có phần thập phân
        ok3, _ = validate_number_format("123.456,78", "dong")
        self.assertFalse(ok3)
        # Triệu đồng được phép có thập phân
        self.assertEqual(validate_number_format("1.234,56", "trieu_dong"), (True, None))
        # Ngoặc đơn không cân đối
        ok4, _ = validate_number_format("(123.456", "dong")
        self.assertFalse(ok4)
        # Dấu '-' -> 0
        self.assertEqual(parse_accounting_number("-", 0, "dong"), (0, False, None))
        # Dấu ngoặc âm
        self.assertEqual(parse_accounting_number("(1.500)", None, "trieu_dong"), (-1_500_000_000, True, None))


class TestInputGatekeeper(unittest.TestCase):
    def test_reject_separate_financial_statement(self) -> None:
        _, r25 = _make_clean_2year_synthetic_reports()
        r25["tables"]["cdkt"]["metadata"]["ten_bang"] = "BẢNG CÂN ĐỐI KẾ TOÁN RIÊNG"
        r25["tables"]["cdkt"]["metadata"]["mau_so_bieu"] = "B01-DN"
        issues = kiem_tra_dau_vao(r25)
        ids = {i.rule_id for i in issues}
        self.assertIn("INPUT_NOT_CONSOLIDATED", ids)

    def test_reject_unit_mismatch_across_tables_and_rows(self) -> None:
        _, r25 = _make_clean_2year_synthetic_reports()
        r25["tables"]["kqkd"]["metadata"]["don_vi_goc"] = "trieu_dong"
        _find_row(r25, "cdkt", "140")["don_vi"] = "nghin_dong"
        issues = kiem_tra_dau_vao(r25)
        ids = {i.rule_id for i in issues}
        self.assertIn("INPUT_UNIT_MISMATCH", ids)

    def test_reject_wrong_year_column_header(self) -> None:
        _, r25 = _make_clean_2year_synthetic_reports()
        r25["tables"]["cdkt"]["metadata"]["tieu_de_cot_nam_nay"] = "Số đầu năm 2024"
        issues = kiem_tra_dau_vao(r25)
        ids = {i.rule_id for i in issues}
        self.assertIn("INPUT_WRONG_YEAR_COLUMN", ids)

    def test_reject_bad_thousands_group_and_decimal_in_dong(self) -> None:
        _, r25 = _make_clean_2year_synthetic_reports()
        _find_row(r25, "cdkt", "270")["nam_nay_text"] = "1.200.00.000.000"
        _find_row(r25, "cdkt", "140")["nam_nay_text"] = "350.000,50"
        issues = kiem_tra_dau_vao(r25)
        fmt_codes = {i.ma_so_lien_quan[0] for i in issues if i.rule_id == "INPUT_NUMBER_FORMAT"}
        self.assertEqual(fmt_codes, {"270", "140"})

    def test_reject_duplicate_code_and_label_mismatch(self) -> None:
        _, r25 = _make_clean_2year_synthetic_reports()
        # Trùng mã 140 với giá trị khác
        r25["tables"]["cdkt"]["rows"].append(
            {
                "ma_so": "140",
                "ten_dong_goc": "Hàng tồn kho",
                "nam_nay_text": "355.000.000.000",
                "nam_nay_so": 355_000_000_000,
            }
        )
        # Mã 60 nhưng nhãn của Mã 61 (chứa từ khóa cấm)
        _find_row(r25, "kqkd", "60")["ten_dong_goc"] = "Lợi nhuận sau thuế của cổ đông công ty mẹ"
        issues = kiem_tra_dau_vao(r25)
        ids = {i.rule_id for i in issues}
        self.assertIn("INPUT_DUPLICATE_CODE", ids)
        self.assertIn("INPUT_CODE_LABEL_MISMATCH", ids)

    def test_ignore_uncoded_subtotal_row_and_dash_zero(self) -> None:
        _, r25 = _make_clean_2year_synthetic_reports()
        # Dòng tổng phụ không có mã số như PNJ 2023 p12
        r25["tables"]["lctt"]["rows"].append(
            {
                "ma_so": "",
                "ten_dong_goc": "",
                "nam_nay_text": "999.999.999",
                "nam_nay_so": 999_999_999,
            }
        )
        # Thêm mã 17 với dấu '-'
        r25["tables"]["lctt"]["rows"].append(
            {
                "ma_so": "17",
                "ten_dong_goc": "Tiền chi khác cho hoạt động kinh doanh",
                "nam_nay_text": "-",
                "nam_nay_so": 0,
            }
        )
        audit = kiem_dinh_mot_bao_cao(r25, kiem_tra_cot_nam_truoc=False)
        self.assertTrue(audit["hop_le"], audit["hard_fails"])


class TestRealScannedStatements(unittest.TestCase):
    def test_mwg_2025_kqkd_ey_chi_phi_am(self) -> None:
        """Số liệu thật từ MWG_2025_p09.png (EY, chi phí âm, Mã 51 âm, Mã 52 dương)."""
        report = {
            "ma_ck": "MWG",
            "nam": 2025,
            "tables": {
                "kqkd": {
                    "metadata": {
                        "ten_bang": "BÁO CÁO KẾT QUẢ HOẠT ĐỘNG KINH DOANH HỢP NHẤT",
                        "mau_so_bieu": "B02-DN/HN",
                        "don_vi_goc": "dong",
                        "tieu_de_cot_nam_nay": "Năm nay",
                        "tieu_de_cot_nam_truoc": "Năm trước",
                    },
                    "rows": [
                        {"ma_so": "01", "ten_dong_goc": "Doanh thu bán hàng và cung cấp dịch vụ", "nam_nay_text": "156.836.115.054.975", "nam_nay_so": 156_836_115_054_975},
                        {"ma_so": "02", "ten_dong_goc": "Các khoản giảm trừ doanh thu", "nam_nay_text": "(907.969.435.608)", "nam_nay_so": -907_969_435_608},
                        {"ma_so": "10", "ten_dong_goc": "Doanh thu thuần về bán hàng và cung cấp dịch vụ", "nam_nay_text": "155.928.145.619.367", "nam_nay_so": 155_928_145_619_367},
                        {"ma_so": "11", "ten_dong_goc": "Giá vốn hàng bán và dịch vụ cung cấp", "nam_nay_text": "(124.926.268.219.546)", "nam_nay_so": -124_926_268_219_546},
                        {"ma_so": "20", "ten_dong_goc": "Lợi nhuận gộp về bán hàng và cung cấp dịch vụ", "nam_nay_text": "31.001.877.399.821", "nam_nay_so": 31_001_877_399_821},
                        {"ma_so": "21", "ten_dong_goc": "Doanh thu hoạt động tài chính", "nam_nay_text": "3.107.348.733.939", "nam_nay_so": 3_107_348_733_939},
                        {"ma_so": "22", "ten_dong_goc": "Chi phí tài chính", "nam_nay_text": "(1.542.518.673.463)", "nam_nay_so": -1_542_518_673_463},
                        {"ma_so": "23", "ten_dong_goc": "Chi phí lãi vay", "nam_nay_text": "(1.470.675.593.604)", "nam_nay_so": -1_470_675_593_604},
                        {"ma_so": "24", "ten_dong_goc": "Phần lãi (lỗ) trong công ty liên doanh", "nam_nay_text": "24.351.079.187", "nam_nay_so": 24_351_079_187},
                        {"ma_so": "25", "ten_dong_goc": "Chi phí bán hàng", "nam_nay_text": "(19.330.903.536.858)", "nam_nay_so": -19_330_903_536_858},
                        {"ma_so": "26", "ten_dong_goc": "Chi phí quản lý doanh nghiệp", "nam_nay_text": "(4.596.074.513.172)", "nam_nay_so": -4_596_074_513_172},
                        {"ma_so": "30", "ten_dong_goc": "Lợi nhuận thuần từ hoạt động kinh doanh", "nam_nay_text": "8.664.080.489.454", "nam_nay_so": 8_664_080_489_454},
                        {"ma_so": "31", "ten_dong_goc": "Thu nhập khác", "nam_nay_text": "52.777.770.887", "nam_nay_so": 52_777_770_887},
                        {"ma_so": "32", "ten_dong_goc": "Chi phí khác", "nam_nay_text": "(83.790.676.915)", "nam_nay_so": -83_790_676_915},
                        {"ma_so": "40", "ten_dong_goc": "Lỗ khác", "nam_nay_text": "(31.012.906.028)", "nam_nay_so": -31_012_906_028},
                        {"ma_so": "50", "ten_dong_goc": "Tổng lợi nhuận trước thuế", "nam_nay_text": "8.633.067.583.426", "nam_nay_so": 8_633_067_583_426},
                        {"ma_so": "51", "ten_dong_goc": "Chi phí thuế TNDN hiện hành", "nam_nay_text": "(1.721.559.523.168)", "nam_nay_so": -1_721_559_523_168},
                        {"ma_so": "52", "ten_dong_goc": "Thu nhập thuế TNDN hoãn lại", "nam_nay_text": "161.114.825.617", "nam_nay_so": 161_114_825_617},
                        {"ma_so": "60", "ten_dong_goc": "Lợi nhuận sau thuế TNDN", "nam_nay_text": "7.072.622.885.875", "nam_nay_so": 7_072_622_885_875},
                        {"ma_so": "61", "ten_dong_goc": "Lợi nhuận sau thuế của cổ đông công ty mẹ", "nam_nay_text": "7.033.730.770.169", "nam_nay_so": 7_033_730_770_169},
                        {"ma_so": "62", "ten_dong_goc": "Lợi nhuận sau thuế của cổ đông không kiểm soát", "nam_nay_text": "38.892.115.706", "nam_nay_so": 38_892_115_706},
                    ],
                }
            },
        }
        norm = chuan_hoa_report_extraction(report)
        self.assertEqual(detect_kqkd_sign_convention(norm["tables"]["kqkd"]["cols"]["nam_nay"]), "chi_phi_am")
        issues = kiem_tra_kqkd(norm, cot="nam_nay")
        self.assertEqual(issues, [], [i.to_dict() for i in issues])

    def test_pnj_2025_kqkd_pwc_chi_phi_duong_and_neg_52(self) -> None:
        """Số liệu thật từ PNJ_2025_p10.png (PwC, chi phí dương, Mã 52 âm trong ngoặc, không có 62)."""
        report = {
            "ma_ck": "PNJ",
            "nam": 2025,
            "tables": {
                "kqkd": {
                    "metadata": {
                        "ten_bang": "BÁO CÁO KẾT QUẢ HOẠT ĐỘNG KINH DOANH HỢP NHẤT",
                        "mau_so_bieu": "Mẫu số B 02 - DN/HN",
                        "don_vi_goc": "dong",
                        "tieu_de_cot_nam_nay": "2025",
                        "tieu_de_cot_nam_truoc": "2024",
                    },
                    "rows": [
                        {"ma_so": "01", "ten_dong_goc": "Doanh thu bán hàng và cung cấp dịch vụ", "nam_nay_text": "35.410.589.612.616", "nam_nay_so": 35_410_589_612_616},
                        {"ma_so": "02", "ten_dong_goc": "Khoản giảm trừ doanh thu", "nam_nay_text": "434.546.683.224", "nam_nay_so": 434_546_683_224},
                        {"ma_so": "10", "ten_dong_goc": "Doanh thu thuần về bán hàng và cung cấp dịch vụ", "nam_nay_text": "34.976.042.929.392", "nam_nay_so": 34_976_042_929_392},
                        {"ma_so": "11", "ten_dong_goc": "Giá vốn hàng bán và dịch vụ cung cấp", "nam_nay_text": "27.292.194.621.378", "nam_nay_so": 27_292_194_621_378},
                        {"ma_so": "20", "ten_dong_goc": "Lợi nhuận gộp về bán hàng và cung cấp dịch vụ", "nam_nay_text": "7.683.848.308.014", "nam_nay_so": 7_683_848_308_014},
                        {"ma_so": "21", "ten_dong_goc": "Doanh thu hoạt động tài chính", "nam_nay_text": "136.303.226.388", "nam_nay_so": 136_303_226_388},
                        {"ma_so": "22", "ten_dong_goc": "Chi phí tài chính", "nam_nay_text": "153.168.770.819", "nam_nay_so": 153_168_770_819},
                        {"ma_so": "23", "ten_dong_goc": "Chi phí lãi vay", "nam_nay_text": "119.082.599.327", "nam_nay_so": 119_082_599_327},
                        {"ma_so": "25", "ten_dong_goc": "Chi phí bán hàng", "nam_nay_text": "3.322.701.974.507", "nam_nay_so": 3_322_701_974_507},
                        {"ma_so": "26", "ten_dong_goc": "Chi phí quản lý doanh nghiệp", "nam_nay_text": "824.395.851.865", "nam_nay_so": 824_395_851_865},
                        {"ma_so": "30", "ten_dong_goc": "Lợi nhuận thuần từ hoạt động kinh doanh", "nam_nay_text": "3.519.884.937.211", "nam_nay_so": 3_519_884_937_211},
                        {"ma_so": "31", "ten_dong_goc": "Thu nhập khác", "nam_nay_text": "41.188.910.080", "nam_nay_so": 41_188_910_080},
                        {"ma_so": "32", "ten_dong_goc": "Chi phí khác", "nam_nay_text": "13.234.356.500", "nam_nay_so": 13_234_356_500},
                        {"ma_so": "40", "ten_dong_goc": "Lợi nhuận khác", "nam_nay_text": "27.954.553.580", "nam_nay_so": 27_954_553_580},
                        {"ma_so": "50", "ten_dong_goc": "Tổng lợi nhuận kế toán trước thuế", "nam_nay_text": "3.547.839.490.791", "nam_nay_so": 3_547_839_490_791},
                        {"ma_so": "51", "ten_dong_goc": "Chi phí thuế TNDN hiện hành", "nam_nay_text": "849.656.975.908", "nam_nay_so": 849_656_975_908},
                        {"ma_so": "52", "ten_dong_goc": "Thu nhập thuế TNDN hoãn lại", "nam_nay_text": "(130.314.948.007)", "nam_nay_so": -130_314_948_007},
                        {"ma_so": "60", "ten_dong_goc": "Lợi nhuận sau thuế TNDN", "nam_nay_text": "2.828.497.462.890", "nam_nay_so": 2_828_497_462_890},
                        {"ma_so": "61", "ten_dong_goc": "Lợi nhuận sau thuế của cổ đông công ty mẹ", "nam_nay_text": "2.828.497.462.890", "nam_nay_so": 2_828_497_462_890},
                    ],
                }
            },
        }
        norm = chuan_hoa_report_extraction(report)
        self.assertEqual(detect_kqkd_sign_convention(norm["tables"]["kqkd"]["cols"]["nam_nay"]), "chi_phi_duong")
        self.assertEqual(kiem_tra_kqkd(norm, cot="nam_nay"), [])

        # Bỏ ngoặc âm Mã 52 -> bắt buộc báo lỗi KQKD_60_EQ_50_51_52
        bad = copy.deepcopy(report)
        _find_row(bad, "kqkd", "52")["nam_nay_text"] = "130.314.948.007"
        _find_row(bad, "kqkd", "52")["nam_nay_so"] = 130_314_948_007
        bad_issues = kiem_tra_kqkd(bad, cot="nam_nay")
        self.assertIn("KQKD_60_EQ_50_51_52", {i.rule_id for i in bad_issues})

    def test_frt_2025_lctt_with_dash_zero(self) -> None:
        """Số liệu thật từ FRT_2025_p12.png (PwC, Mã 17 dấu '-' = 0)."""
        report = {
            "ma_ck": "FRT",
            "nam": 2025,
            "tables": {
                "lctt": {
                    "metadata": {
                        "ten_bang": "BÁO CÁO LƯU CHUYỂN TIỀN TỆ HỢP NHẤT",
                        "mau_so_bieu": "Mẫu số B 03 - DN/HN",
                        "don_vi_goc": "dong",
                        "tieu_de_cot_nam_nay": "2025",
                    },
                    "rows": [
                        {"ma_so": "01", "ten_dong_goc": "Lợi nhuận kế toán trước thuế", "nam_nay_text": "1.219.117.502.673", "nam_nay_so": 1_219_117_502_673},
                        {"ma_so": "02", "ten_dong_goc": "Khấu hao TSCĐ", "nam_nay_text": "402.557.018.224", "nam_nay_so": 402_557_018_224},
                        {"ma_so": "03", "ten_dong_goc": "Các khoản dự phòng", "nam_nay_text": "32.010.999.772", "nam_nay_so": 32_010_999_772},
                        {"ma_so": "04", "ten_dong_goc": "Lãi chênh lệch tỷ giá hối đoái", "nam_nay_text": "(20.360.895)", "nam_nay_so": -20_360_895},
                        {"ma_so": "05", "ten_dong_goc": "Lãi từ hoạt động đầu tư", "nam_nay_text": "(267.669.594.473)", "nam_nay_so": -267_669_594_473},
                        {"ma_so": "06", "ten_dong_goc": "Chi phí lãi vay", "nam_nay_text": "388.595.922.369", "nam_nay_so": 388_595_922_369},
                        {"ma_so": "08", "ten_dong_goc": "Lợi nhuận từ HĐKD trước những thay đổi vốn lưu động", "nam_nay_text": "1.774.591.487.670", "nam_nay_so": 1_774_591_487_670},
                        {"ma_so": "09", "ten_dong_goc": "(Tăng)/giảm các khoản phải thu", "nam_nay_text": "(289.450.397.420)", "nam_nay_so": -289_450_397_420},
                        {"ma_so": "10", "ten_dong_goc": "Tăng hàng tồn kho", "nam_nay_text": "(1.721.131.354.627)", "nam_nay_so": -1_721_131_354_627},
                        {"ma_so": "11", "ten_dong_goc": "Tăng các khoản phải trả", "nam_nay_text": "3.488.987.404.115", "nam_nay_so": 3_488_987_404_115},
                        {"ma_so": "12", "ten_dong_goc": "Giảm chi phí trả trước", "nam_nay_text": "1.680.342.037", "nam_nay_so": 1_680_342_037},
                        {"ma_so": "14", "ten_dong_goc": "Tiền lãi vay đã trả", "nam_nay_text": "(393.209.707.585)", "nam_nay_so": -393_209_707_585},
                        {"ma_so": "15", "ten_dong_goc": "Thuế TNDN đã nộp", "nam_nay_text": "(114.141.221.156)", "nam_nay_so": -114_141_221_156},
                        {"ma_so": "17", "ten_dong_goc": "Tiền chi khác từ hoạt động kinh doanh", "nam_nay_text": "-", "nam_nay_so": 0},
                        {"ma_so": "20", "ten_dong_goc": "Lưu chuyển tiền thuần từ hoạt động kinh doanh", "nam_nay_text": "2.747.326.553.034", "nam_nay_so": 2_747_326_553_034},
                        {"ma_so": "30", "ten_dong_goc": "Lưu chuyển tiền thuần từ hoạt động đầu tư", "nam_nay_text": "(5.263.902.409.530)", "nam_nay_so": -5_263_902_409_530},
                        {"ma_so": "40", "ten_dong_goc": "Lưu chuyển tiền thuần từ hoạt động tài chính", "nam_nay_text": "3.288.620.018.242", "nam_nay_so": 3_288_620_018_242},
                        {"ma_so": "50", "ten_dong_goc": "Lưu chuyển tiền thuần trong năm", "nam_nay_text": "772.044.161.746", "nam_nay_so": 772_044_161_746},
                        {"ma_so": "60", "ten_dong_goc": "Tiền và tương đương tiền đầu năm", "nam_nay_text": "2.097.787.236.988", "nam_nay_so": 2_097_787_236_988},
                        {"ma_so": "61", "ten_dong_goc": "Ảnh hưởng của thay đổi tỷ giá hối đoái quy đổi ngoại tệ", "nam_nay_text": "20.360.895", "nam_nay_so": 20_360_895},
                        {"ma_so": "70", "ten_dong_goc": "Tiền và tương đương tiền cuối năm", "nam_nay_text": "2.869.851.759.629", "nam_nay_so": 2_869_851_759_629},
                    ],
                }
            },
        }
        issues = kiem_tra_lctt(report, cot="nam_nay")
        self.assertEqual(issues, [], [i.to_dict() for i in issues])

    def test_mwg_2025_cdkt_full_and_vcsh_no_double_count(self) -> None:
        """Số liệu thật MWG_2025_p07.png & p08.png gồm cả chi tiết VCSH (411a, 421a, 421b không bị cộng trùng)."""
        report = {
            "ma_ck": "MWG",
            "nam": 2025,
            "tables": {
                "cdkt": {
                    "metadata": {
                        "ten_bang": "BẢNG CÂN ĐỐI KẾ TOÁN HỢP NHẤT",
                        "mau_so_bieu": "B01-DN/HN",
                        "don_vi_goc": "dong",
                        "tieu_de_cot_nam_nay": "Số cuối năm",
                    },
                    "rows": [
                        {"ma_so": "100", "ten_dong_goc": "Tài sản ngắn hạn", "nam_nay_text": "77.201.650.782.966", "nam_nay_so": 77_201_650_782_966},
                        {"ma_so": "110", "ten_dong_goc": "Tiền và các khoản tương đương tiền", "nam_nay_text": "4.999.925.717.187", "nam_nay_so": 4_999_925_717_187},
                        {"ma_so": "111", "ten_dong_goc": "Tiền", "nam_nay_text": "4.960.375.717.187", "nam_nay_so": 4_960_375_717_187},
                        {"ma_so": "112", "ten_dong_goc": "Các khoản tương đương tiền", "nam_nay_text": "39.550.000.000", "nam_nay_so": 39_550_000_000},
                        {"ma_so": "120", "ten_dong_goc": "Đầu tư tài chính ngắn hạn", "nam_nay_text": "33.874.270.102.700", "nam_nay_so": 33_874_270_102_700},
                        {"ma_so": "130", "ten_dong_goc": "Các khoản phải thu ngắn hạn", "nam_nay_text": "10.182.835.978.469", "nam_nay_so": 10_182_835_978_469},
                        {"ma_so": "140", "ten_dong_goc": "Hàng tồn kho", "nam_nay_text": "27.266.851.974.258", "nam_nay_so": 27_266_851_974_258},
                        {"ma_so": "141", "ten_dong_goc": "Hàng tồn kho", "nam_nay_text": "27.876.446.129.267", "nam_nay_so": 27_876_446_129_267},
                        {"ma_so": "149", "ten_dong_goc": "Dự phòng giảm giá hàng tồn kho", "nam_nay_text": "(609.594.155.009)", "nam_nay_so": -609_594_155_009},
                        {"ma_so": "150", "ten_dong_goc": "Tài sản ngắn hạn khác", "nam_nay_text": "877.767.010.352", "nam_nay_so": 877_767_010_352},
                        {"ma_so": "200", "ten_dong_goc": "Tài sản dài hạn", "nam_nay_text": "6.743.968.829.068", "nam_nay_so": 6_743_968_829_068},
                        {"ma_so": "210", "ten_dong_goc": "Phải thu dài hạn", "nam_nay_text": "403.823.784.845", "nam_nay_so": 403_823_784_845},
                        {"ma_so": "220", "ten_dong_goc": "Tài sản cố định", "nam_nay_text": "2.598.189.217.583", "nam_nay_so": 2_598_189_217_583},
                        {"ma_so": "240", "ten_dong_goc": "Tài sản dở dang dài hạn", "nam_nay_text": "90.899.467.872", "nam_nay_so": 90_899_467_872},
                        {"ma_so": "250", "ten_dong_goc": "Đầu tư tài chính dài hạn", "nam_nay_text": "3.136.315.564.517", "nam_nay_so": 3_136_315_564_517},
                        {"ma_so": "260", "ten_dong_goc": "Tài sản dài hạn khác", "nam_nay_text": "514.740.794.251", "nam_nay_so": 514_740_794_251},
                        {"ma_so": "270", "ten_dong_goc": "TỔNG CỘNG TÀI SẢN", "nam_nay_text": "83.945.619.612.034", "nam_nay_so": 83_945_619_612_034},
                        {"ma_so": "300", "ten_dong_goc": "NỢ PHẢI TRẢ", "nam_nay_text": "50.769.502.237.457", "nam_nay_so": 50_769_502_237_457},
                        {"ma_so": "310", "ten_dong_goc": "Nợ ngắn hạn", "nam_nay_text": "50.769.502.237.457", "nam_nay_so": 50_769_502_237_457},
                        {"ma_so": "400", "ten_dong_goc": "VỐN CHỦ SỞ HỮU", "nam_nay_text": "33.176.117.374.577", "nam_nay_so": 33_176_117_374_577},
                        {"ma_so": "410", "ten_dong_goc": "Vốn chủ sở hữu", "nam_nay_text": "33.176.117.374.577", "nam_nay_so": 33_176_117_374_577},
                        {"ma_so": "411", "ten_dong_goc": "Vốn cổ phần", "nam_nay_text": "14.696.931.770.000", "nam_nay_so": 14_696_931_770_000},
                        {"ma_so": "411a", "ten_dong_goc": "Cổ phiếu phổ thông có quyền biểu quyết", "nam_nay_text": "14.696.931.770.000", "nam_nay_so": 14_696_931_770_000},
                        {"ma_so": "412", "ten_dong_goc": "Thặng dư vốn cổ phần", "nam_nay_text": "(152.995.820.060)", "nam_nay_so": -152_995_820_060},
                        {"ma_so": "415", "ten_dong_goc": "Cổ phiếu quỹ", "nam_nay_text": "(12.364.140.000)", "nam_nay_so": -12_364_140_000},
                        {"ma_so": "417", "ten_dong_goc": "Chênh lệch tỷ giá hối đoái", "nam_nay_text": "-", "nam_nay_so": 0},
                        {"ma_so": "421", "ten_dong_goc": "Lợi nhuận sau thuế chưa phân phối", "nam_nay_text": "18.068.194.576.159", "nam_nay_so": 18_068_194_576_159},
                        {"ma_so": "421a", "ten_dong_goc": "Lợi nhuận sau thuế chưa phân phối đến cuối năm trước", "nam_nay_text": "11.034.463.805.990", "nam_nay_so": 11_034_463_805_990},
                        {"ma_so": "421b", "ten_dong_goc": "Lợi nhuận sau thuế chưa phân phối năm nay", "nam_nay_text": "7.033.730.770.169", "nam_nay_so": 7_033_730_770_169},
                        {"ma_so": "429", "ten_dong_goc": "Lợi ích cổ đông không kiểm soát", "nam_nay_text": "576.350.988.478", "nam_nay_so": 576_350_988_478},
                        {"ma_so": "440", "ten_dong_goc": "TỔNG CỘNG NGUỒN VỐN", "nam_nay_text": "83.945.619.612.034", "nam_nay_so": 83_945_619_612_034},
                    ],
                }
            },
        }
        issues = kiem_tra_cdkt_chi_tiet(report, cot="nam_nay")
        self.assertEqual(issues, [], [i.to_dict() for i in issues])


class TestCrossYearAndCrossStatementAndSoftWarnings(unittest.TestCase):
    def test_clean_2year_passes_all_5_tiers(self) -> None:
        r24, r25 = _make_clean_2year_synthetic_reports()
        audit = kiem_dinh_bo_bctc([r24, r25])
        self.assertTrue(audit["hop_le"], audit["hard_fails"])
        self.assertEqual(audit["restatement_flags"], [])
        self.assertEqual(audit["soft_warnings"], [])

    def test_cross_year_column_swap_is_hard_fail(self) -> None:
        r24, r25 = _make_clean_2year_synthetic_reports()
        # Toàn bộ CĐKT 2025 đọc nhầm cột 2024 (mọi đẳng thức nội bộ vẫn đúng!)
        for row in r25["tables"]["cdkt"]["rows"]:
            row["nam_nay_text"] = row["nam_truoc_text"]
            row["nam_nay_so"] = row["nam_truoc_so"]
        audit_internal_only = kiem_dinh_mot_bao_cao(r25)
        # Chỉ xét CĐKT nội bộ vẫn pass -> phải nhờ liên năm + liên báo cáo mới bắt được
        cdkt_fails = [f for f in audit_internal_only["hard_fails"] if f["bang"] == "cdkt"]
        self.assertEqual(cdkt_fails, [])

        audit_batch = kiem_dinh_bo_bctc([r24, r25])
        self.assertFalse(audit_batch["hop_le"])
        ids = {f["rule_id"] for f in audit_batch["hard_fails"]}
        self.assertIn("CROSS_YEAR_COLUMN_SWAP", ids)

    def test_cross_year_restatement_flags_without_hard_fail_or_mutation(self) -> None:
        r24, r25 = _make_clean_2year_synthetic_reports()
        # Cả hai năm đều khớp nội bộ, nhưng năm 2025 trình bày lại cột năm trước (2024) tăng +10 tỷ ở cả 100,140,270,300,400,440
        delta = 10_000_000_000
        for code in ("100", "140", "141", "270", "300", "310", "440"):
            row = _find_row(r25, "cdkt", code)
            new_val = int(row["nam_truoc_so"]) + delta
            row["nam_truoc_so"] = new_val
            row["nam_truoc_text"] = f"{new_val:,}".replace(",", ".")
        # Bù 440 đúng delta nhưng giữ 400 = 400 tỷ -> để 440 = 300 + 400 khớp nội bộ
        original_2024_tts = _find_row(r24, "cdkt", "270")["nam_nay_so"]
        audit = kiem_dinh_bo_bctc([r24, r25])
        self.assertTrue(audit["hop_le"], audit["hard_fails"])
        self.assertTrue(audit["can_duyet_tay"])
        flag_ids = {f["rule_id"] for f in audit["restatement_flags"]}
        self.assertIn("CROSS_YEAR_RESTATEMENT", flag_ids)
        # Tuyệt đối không tự sửa dữ liệu gốc
        self.assertEqual(_find_row(r24, "cdkt", "270")["nam_nay_so"], original_2024_tts)

    def test_cross_statement_rules_catch_errors(self) -> None:
        _, r25 = _make_clean_2year_synthetic_reports()
        _find_row(r25, "lctt", "01")["nam_nay_so"] = 199_000_000_000
        _find_row(r25, "lctt", "01")["nam_nay_text"] = "199.000.000.000"
        _find_row(r25, "lctt", "70")["nam_nay_so"] = 155_000_000_000
        _find_row(r25, "lctt", "70")["nam_nay_text"] = "155.000.000.000"
        _find_row(r25, "lctt", "60")["nam_nay_so"] = 99_000_000_000
        _find_row(r25, "lctt", "60")["nam_nay_text"] = "99.000.000.000"
        ids = {i.rule_id for i in kiem_tra_lien_bao_cao(r25, cot="nam_nay")}
        self.assertIn("CROSS_STMT_LCTT01_KQKD50", ids)
        self.assertIn("CROSS_STMT_LCTT70_CDKT110_END", ids)
        self.assertIn("CROSS_STMT_LCTT60_CDKT110_START", ids)

    def test_lazy_vcsh_flag_triggered_on_equity_mismatch(self) -> None:
        _, r25 = _make_clean_2year_synthetic_reports()
        _find_row(r25, "cdkt", "400")["nam_nay_so"] = 490_000_000_000
        _find_row(r25, "cdkt", "400")["nam_nay_text"] = "490.000.000.000"
        audit = kiem_dinh_mot_bao_cao(r25, kiem_tra_cot_nam_truoc=False)
        self.assertFalse(audit["hop_le"])
        self.assertTrue(audit["can_doc_sau_vcsh"])
        self.assertEqual(audit["bang_can_reprompt"], ["cdkt"])

    def test_tolerance_dong_vs_trieu_dong(self) -> None:
        # 1. Đơn vị dong: lệch 1 đồng -> PASS_ROUNDING (hop_le vẫn True); lệch 5 đồng -> HARD_FAIL
        _, r25 = _make_clean_2year_synthetic_reports()
        _find_row(r25, "cdkt", "270")["nam_nay_so"] += 1
        _find_row(r25, "cdkt", "270")["nam_nay_text"] = f"{_find_row(r25, 'cdkt', '270')['nam_nay_so']:,}".replace(",", ".")
        audit_r1 = kiem_dinh_mot_bao_cao(r25, kiem_tra_cot_nam_truoc=False, strict_dong_tol=0, soft_dong_round_tol=2)
        self.assertTrue(audit_r1["hop_le"])
        self.assertGreater(len(audit_r1["rounding_notes"]), 0)

        _, r25_bad = _make_clean_2year_synthetic_reports()
        _find_row(r25_bad, "cdkt", "270")["nam_nay_so"] += 5
        _find_row(r25_bad, "cdkt", "270")["nam_nay_text"] = f"{_find_row(r25_bad, 'cdkt', '270')['nam_nay_so']:,}".replace(",", ".")
        audit_r5 = kiem_dinh_mot_bao_cao(r25_bad, kiem_tra_cot_nam_truoc=False, strict_dong_tol=0, soft_dong_round_tol=2)
        self.assertFalse(audit_r5["hop_le"])

        # 2. Đơn vị trieu_dong: tổng 6 số hạng (KQKD 30) cho phép lệch ceil(6/2) = 3 triệu
        report_tr = {
            "ma_ck": "TR",
            "nam": 2025,
            "tables": {
                "kqkd": {
                    "metadata": {
                        "ten_bang": "BÁO CÁO KẾT QUẢ HOẠT ĐỘNG KINH DOANH HỢP NHẤT",
                        "mau_so_bieu": "B02-DN/HN",
                        "don_vi_goc": "trieu_dong",
                    },
                    "rows": [
                        {"ma_so": "01", "ten_dong_goc": "Doanh thu bán hàng", "nam_nay_text": "1.000", "nam_nay_so": 1000},
                        {"ma_so": "10", "ten_dong_goc": "Doanh thu thuần", "nam_nay_text": "1.000", "nam_nay_so": 1000},
                        {"ma_so": "11", "ten_dong_goc": "Giá vốn", "nam_nay_text": "700", "nam_nay_so": 700},
                        {"ma_so": "20", "ten_dong_goc": "Lợi nhuận gộp", "nam_nay_text": "300", "nam_nay_so": 300},
                        {"ma_so": "21", "ten_dong_goc": "Doanh thu hoạt động tài chính", "nam_nay_text": "10", "nam_nay_so": 10},
                        {"ma_so": "22", "ten_dong_goc": "Chi phí tài chính", "nam_nay_text": "5", "nam_nay_so": 5},
                        {"ma_so": "24", "ten_dong_goc": "Phần lãi liên doanh", "nam_nay_text": "2", "nam_nay_so": 2},
                        {"ma_so": "25", "ten_dong_goc": "Chi phí bán hàng", "nam_nay_text": "100", "nam_nay_so": 100},
                        {"ma_so": "26", "ten_dong_goc": "Chi phí quản lý", "nam_nay_text": "50", "nam_nay_so": 50},
                        # Kỳ vọng = 300+10-5+2-100-50 = 157; lệch +2 triệu (<=3) -> PASS
                        {"ma_so": "30", "ten_dong_goc": "Lợi nhuận thuần từ hoạt động kinh doanh", "nam_nay_text": "159", "nam_nay_so": 159},
                        {"ma_so": "50", "ten_dong_goc": "Tổng lợi nhuận kế toán trước thuế", "nam_nay_text": "159", "nam_nay_so": 159},
                        {"ma_so": "60", "ten_dong_goc": "Lợi nhuận sau thuế", "nam_nay_text": "159", "nam_nay_so": 159},
                    ],
                }
            },
        }
        self.assertEqual(kiem_tra_kqkd(report_tr), [])
        _find_row(report_tr, "kqkd", "30")["nam_nay_text"] = "162"
        _find_row(report_tr, "kqkd", "30")["nam_nay_so"] = 162  # lệch +5 (>3) -> FAIL
        self.assertIn("KQKD_30_OPERATING_PROFIT", {i.rule_id for i in kiem_tra_kqkd(report_tr)})

    def test_soft_warnings_never_hard_fail(self) -> None:
        r24, r25 = _make_clean_2year_synthetic_reports()
        # Tăng LNST > 10x, đổi biên lãi gộp > 8 đpt, và làm biến động HTK lệch xa -LCTT_10
        _find_row(r25, "kqkd", "60")["nam_nay_so"] = 1_500_000_000_000
        _find_row(r25, "kqkd", "60")["nam_nay_text"] = "1.500.000.000.000"
        _find_row(r25, "kqkd", "20")["nam_nay_so"] = 900_000_000_000  # 900/2400 = 37.5% vs 20% (+17.5 đpt)
        _find_row(r25, "kqkd", "20")["nam_nay_text"] = "900.000.000.000"
        _find_row(r25, "lctt", "10")["nam_nay_so"] = -5_000_000_000  # -LCTT_10 = 5 tỷ vs delta_HTK = +50 tỷ
        _find_row(r25, "lctt", "10")["nam_nay_text"] = "(5.000.000.000)"

        year_map = {2024: chuan_hoa_report_extraction(r24), 2025: chuan_hoa_report_extraction(r25)}
        warnings = kiem_tra_canh_bao_mem(year_map, ma_ck="DEMO")
        ids = {w.rule_id for w in warnings}
        self.assertTrue(all(w.severity == "SOFT_WARN" for w in warnings))
        self.assertIn("SOFT_YOY_ANOMALY", ids)
        self.assertIn("SOFT_GROSS_MARGIN_JUMP", ids)
        self.assertIn("SOFT_INVENTORY_LCTT_DIVERGENCE", ids)

    def test_mixed_cost_sign_detected_in_kqkd(self) -> None:
        _, r25 = _make_clean_2year_synthetic_reports()
        # EY nhưng làm rơi ngoặc đơn ở Mã 25 (Chi phí bán hàng)
        _find_row(r25, "kqkd", "25")["nam_nay_text"] = "235.000.000.000"
        _find_row(r25, "kqkd", "25")["nam_nay_so"] = 235_000_000_000
        ids = {i.rule_id for i in kiem_tra_kqkd(r25, cot="nam_nay")}
        self.assertIn("KQKD_MIXED_COST_SIGN", ids)
        self.assertIn("KQKD_30_OPERATING_PROFIT", ids)

    def test_synthetic_fault_injection_benchmark_10_of_10(self) -> None:
        bench = chay_kiem_thu_tiem_loi()
        self.assertEqual(bench["tong_kich_ban"], 10)
        self.assertEqual(bench["tt200_5_tang_bat"], 10, bench["chi_tiet"])
        # Bộ 3 luật cũ phải bỏ lọt phần lớn các kịch bản lỗi
        self.assertLess(bench["bo_3_luat_cu_bat"], bench["tt200_5_tang_bat"])

    def test_extended_19_indicator_rules_and_sign_normalization(self) -> None:
        from src.doc_ai.luat_kiem_tra_tt200 import trich_core_v2_metrics

        _, r25 = _make_clean_2year_synthetic_reports()
        norm = chuan_hoa_report_extraction(r25)
        metrics = trich_core_v2_metrics(norm)
        self.assertEqual(len(metrics), 19)
        self.assertGreater(metrics["gia_von_hang_ban"]["gia_tri_dong"], 0)
        self.assertGreater(metrics["chi_phi_lai_vay"]["gia_tri_dong"], 0)
        self.assertGreater(metrics["khau_hao_tscd"]["gia_tri_dong"], 0)
        self.assertLessEqual(metrics["mua_sam_tscd"]["gia_tri_dong"], 0)

        # CDKT_320_LE_310 & CDKT_338_LE_330
        bad_debt = copy.deepcopy(r25)
        _find_row(bad_debt, "cdkt", "320")["nam_nay_text"] = "600.000.000.000"
        _find_row(bad_debt, "cdkt", "320")["nam_nay_so"] = 600_000_000_000
        _find_row(bad_debt, "cdkt", "338")["nam_nay_text"] = "200.000.000.000"
        _find_row(bad_debt, "cdkt", "338")["nam_nay_so"] = 200_000_000_000
        cdkt_ids = {i.rule_id for i in kiem_tra_cdkt_chi_tiet(bad_debt, cot="nam_nay")}
        self.assertIn("CDKT_320_LE_310", cdkt_ids)
        self.assertIn("CDKT_338_LE_330", cdkt_ids)

        # KQKD_23_LE_22
        bad_kqkd = copy.deepcopy(r25)
        _find_row(bad_kqkd, "kqkd", "23")["nam_nay_text"] = "(20.000.000.000)"
        _find_row(bad_kqkd, "kqkd", "23")["nam_nay_so"] = -20_000_000_000
        self.assertIn("KQKD_23_LE_22", {i.rule_id for i in kiem_tra_kqkd(bad_kqkd, cot="nam_nay")})

        # LCTT_21_NON_POSITIVE
        bad_lctt = copy.deepcopy(r25)
        _find_row(bad_lctt, "lctt", "21")["nam_nay_text"] = "65.000.000.000"
        _find_row(bad_lctt, "lctt", "21")["nam_nay_so"] = 65_000_000_000
        self.assertIn("LCTT_21_NON_POSITIVE", {i.rule_id for i in kiem_tra_lctt(bad_lctt, cot="nam_nay")})


if __name__ == "__main__":
    unittest.main()
