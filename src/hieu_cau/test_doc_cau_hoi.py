"""Kiểm tra công khai và các lỗi dễ làm đổi phạm vi/yêu cầu."""

from copy import deepcopy
from pathlib import Path
import unittest

from src.hieu_cau.doc_cau_hoi import doc_cau_hoi, kiem_tra_csv


class TestDocCauHoi(unittest.TestCase):
    def prior(self):
        return doc_cau_hoi(
            'Trong MWG và FRT năm 2025, công ty nào có lãi sau thuế nhưng tiền từ hoạt động kinh doanh âm?'
        )['yeu_cau']

    def test_public_cases(self):
        rows = kiem_tra_csv(Path(__file__).with_name('cau_thu.csv'))
        self.assertEqual(len(rows), 20)
        for row in rows:
            with self.subTest(case=row['ma_cau']):
                self.assertTrue(row['dat_cau_truc'], row)

    def test_followup_preserves_full_scope_and_does_not_mutate(self):
        prior = self.prior()
        original = deepcopy(prior)
        result = doc_cau_hoi('Còn năm 2024 thì sao?', ['PNJ'], prior)['yeu_cau']
        self.assertEqual(result['ma'], ['MWG', 'FRT'])
        self.assertEqual(result['nam'], 2024)
        self.assertEqual(result['dieu_kien'], original['dieu_kien'])
        self.assertEqual(prior, original)

    def test_add_duplicate_and_then_change_year(self):
        prior = self.prior()
        added = doc_cau_hoi('Thêm PNJ vào nữa', [], prior)['yeu_cau']
        again = doc_cau_hoi('Thêm PNJ vào nữa', [], added)['yeu_cau']
        result = doc_cau_hoi('Còn năm 2023?', [], again)['yeu_cau']
        self.assertEqual(result['ma'], ['MWG', 'FRT', 'PNJ'])
        self.assertEqual(result['nam'], 2023)

    def test_reset_keeps_only_current_ui_selection(self):
        result = doc_cau_hoi('LNST năm 2024 bao nhiêu?', ['DGW'], self.prior(), True)
        self.assertEqual(result['yeu_cau']['ma'], ['DGW'])
        self.assertEqual(result['yeu_cau']['dieu_kien'], [])

    def test_independent_query_does_not_inherit_conditions(self):
        result = doc_cau_hoi('Doanh thu thuần PNJ năm 2023 bao nhiêu?', [], self.prior())
        self.assertEqual(result['yeu_cau']['phep'], 'tra_cuu')
        self.assertEqual(result['yeu_cau']['dieu_kien'], [])

    def test_ambiguous_two_year_followup(self):
        prior = doc_cau_hoi('Doanh thu thuần MWG năm 2025 tăng bao nhiêu tỷ so với 2024?')['yeu_cau']
        result = doc_cau_hoi('Còn năm 2023?', [], prior)
        self.assertEqual(result['trang_thai'], 'can_hoi_lai')
        self.assertIn('nam_goc', result['truong_can_lam_ro'])

    def test_cash_flow_does_not_imply_currency_or_profit(self):
        result = doc_cau_hoi('Lọc MWG năm 2024 có dòng tiền kinh doanh âm')['yeu_cau']
        self.assertEqual(result['dieu_kien'], ['tien_kinh_doanh_am'])
        self.assertIsNone(result['don_vi_tien'])

    def test_so_and_so_with_accent_are_distinct(self):
        self.assertEqual(doc_cau_hoi('Số LNST của PNJ năm 2025?')['yeu_cau']['phep'], 'tra_cuu')
        self.assertEqual(doc_cau_hoi('So LNST MWG và FRT năm 2025')['yeu_cau']['phep'], 'so_sanh')

    def test_unknown_code_and_custom_catalog(self):
        result = doc_cau_hoi('LNST MWG và VCB năm 2024?')
        self.assertEqual(result['trang_thai'], 'can_hoi_lai')
        result = doc_cau_hoi('LNST VCB năm 2024?', ma_hop_le=['VCB'])
        self.assertEqual(result['yeu_cau']['ma'], ['VCB'])

    def test_empty_and_invalid_context(self):
        self.assertEqual(doc_cau_hoi('')['trang_thai'], 'can_hoi_lai')
        self.assertEqual(doc_cau_hoi('Còn năm 2024?', [], {'ma': ['MWG']})['trang_thai'], 'can_hoi_lai')
        with self.assertRaises(TypeError):
            doc_cau_hoi('LNST MWG 2024', bat_dau_lai='false')

    def test_negation_and_or_do_not_become_positive_and(self):
        for question in (
            'Lọc MWG năm 2024 có LNST không dương mà tiền kinh doanh âm',
            'Lọc MWG năm 2024 có LNST dương hoặc tiền kinh doanh âm',
        ):
            self.assertEqual(doc_cau_hoi(question)['trang_thai'], 'can_hoi_lai')

    def test_outside_scope(self):
        for question in ('LNST riêng lẻ MWG năm 2024?', 'EPS MWG năm 2024?',
                         'Doanh thu thuần quý 1 MWG năm 2024?'):
            self.assertEqual(doc_cau_hoi(question)['trang_thai'], 'ngoai_pham_vi')

    def test_reverse_years_and_unspecified_growth_unit(self):
        for question in ('Doanh thu thuần MWG từ 2025 đến 2024 tăng bao nhiêu tỷ?',
                         'LNST MWG năm 2025 tăng bao nhiêu so với 2024?'):
            self.assertEqual(doc_cau_hoi(question)['trang_thai'], 'can_hoi_lai')

    def test_duc_catalog_aliases(self):
        self.assertEqual(
            doc_cau_hoi('DTT của Thế Giới Di Động năm 2024 là bao nhiêu?')['yeu_cau'],
            {
                'ma': ['MWG'],
                'pham_vi_bao_cao': 'hop_nhat_nam',
                'chi_tieu': ['doanh_thu_thuan'],
                'nam': 2024,
                'nam_goc': None,
                'phep': 'tra_cuu',
                'dieu_kien': [],
                'don_vi_tien': None,
            },
        )
        self.assertEqual(
            doc_cau_hoi('So LNG năm 2024 của FPT Retail với Digiworld?')['yeu_cau']['ma'],
            ['FRT', 'DGW'],
        )
        self.assertEqual(
            doc_cau_hoi('Lãi ròng của Vàng Phú Nhuận năm 2024?')['yeu_cau']['chi_tieu'],
            ['loi_nhuan_sau_thue'],
        )
        cfo = doc_cau_hoi('Lọc TGDĐ năm 2025 có CFO âm')['yeu_cau']
        self.assertEqual(cfo['ma'], ['MWG'])
        self.assertEqual(cfo['chi_tieu'], ['tien_thuan_hdkd'])
        self.assertEqual(cfo['dieu_kien'], ['tien_kinh_doanh_am'])


if __name__ == '__main__':
    unittest.main()
