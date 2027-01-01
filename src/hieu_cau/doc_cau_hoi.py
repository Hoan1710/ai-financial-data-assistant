"""Bộ hiểu câu bằng quy tắc, theo mẫu đề xuất huong-de-xuat-0.1.

Không gọi AI, không đọc số tài chính và không tự cập nhật ngữ cảnh hội thoại.
"""

import argparse
from copy import deepcopy
import csv
import json
from pathlib import Path
import re
import sys
import unicodedata


PHIEN_BAN = "huong-de-xuat-0.1"
MA_MAC_DINH_GOC = ("MWG", "FRT", "PNJ", "DGW")
CONG_TY_TEN_GOI_KHAC_MAC_DINH = {
    "MWG": ("the gioi di dong", "tgdd", "mobile world", "bach hoa xanh", "dien may xanh"),
    "FRT": ("fpt retail", "long chau", "fpt shop", "ban le fpt"),
    "PNJ": ("phu nhuan jewelry", "vang bac da quy phu nhuan", "vang phu nhuan"),
    "DGW": ("digiworld", "the gioi so"),
    # 8 mã mở rộng (12 mã × 3 năm = 36 PDF; VNM & REE là tập Unseen Test)
    "BMP": ("nhua binh minh", "binh minh plastic", "binh minh plastics"),
    "FPT": ("tap doan fpt", "ctcp fpt", "fpt corp", "fpt corporation"),
    "GMD": ("gemadept", "dai ly lien hiep van chuyen"),
    "MSN": ("masan", "masan group", "tap doan masan"),
    "PET": ("petrosetco", "dich vu tong hop dau khi"),
    "REE": ("co dien lanh", "ree corp", "co dien lanh ree"),
    "VHM": ("vinhomes", "ctcp vinhomes"),
    "VNM": ("vinamilk", "sua viet nam", "ctcp sua viet nam"),
}
VIET_TAT_HOP_LE = {
    "LNST", "LNG", "DTT", "CFO", "VND", "TNDN", "HDKD", "TGDD",
    "BCTC", "HOSE", "HNX", "VCSH", "TTS", "HTK", "ROE", "ROA", "KPMG", "PWC", "EY",
    "TSNH", "NNH", "GVHB", "LNTT", "EBIT", "EBITDA", "ICR", "FCF", "CAPEX",
    "NWC", "DIO", "DTTC", "KHTSCD", "COGS", "EBT", "PBT",
}
CHI_TIEU_MAC_DINH = {
    "doanh_thu_thuan": (
        "doanh thu thuan ve ban hang va cung cap dich vu",
        "doanh thu ban hang va cung cap dich vu",
        "doanh thu thuan",
        "doanh thu",
        "dtt",
    ),
    "loi_nhuan_gop": (
        "loi nhuan gop ve ban hang va cung cap dich vu",
        "loi nhuan gop",
        "lai gop",
        "lng",
    ),
    "loi_nhuan_sau_thue": (
        "loi nhuan sau thue thu nhap doanh nghiep",
        "loi nhuan sau thue tndn",
        "tong loi nhuan sau thue",
        "loi nhuan sau thue",
        "lai sau thue",
        "lai rong",
        "lnst",
    ),
    "tien_thuan_hdkd": (
        "luu chuyen tien thuan su dung vao hoat dong kinh doanh",
        "luu chuyen tien thuan tu hoat dong kinh doanh",
        "tien thuan tu hoat dong kinh doanh",
        "tien tu hoat dong kinh doanh",
        "luu chuyen tien thuan tu hdkd",
        "tien thuan tu hdkd",
        "tien thuan hdkd",
        "dong tien kinh doanh",
        "tien kinh doanh",
        "cfo",
    ),
}
PHU_DINH_HOAC = (
    "hoac",
    "khong duong",
    "khong am",
    "khong tang",
    "khong giam",
    "khong co lai",
    "khong lai",
    "khong lo",
    "khong phai",
    "khong lon hon",
    "khong nho hon",
    "khong bang",
    "khong dat",
    "chua co",
    "chua du",
    "chua dat",
)
DAU_HIEU_LOC_XEP_HANG = (
    "top",
    "cao nhat",
    "thap nhat",
    "lon nhat",
    "nho nhat",
    "am",
    "duong",
    "lon hon",
    "nho hon",
    "vuot",
    "toi thieu",
    "toi da",
    "it nhat",
    "nhieu nhat",
)
PHEP = {"tra_cuu", "so_sanh", "tang_giam_tien", "tang_giam_phan_tram",
        "xep_hang_giam", "loc_dieu_kien"}
DIEU_KIEN = {
    "lnst_duong": {"loi_nhuan_sau_thue"},
    "tien_kinh_doanh_am": {"tien_thuan_hdkd"},
    "doanh_thu_tang": {"doanh_thu_thuan"},
    "ty_le_lai_gop_giam": {"doanh_thu_thuan", "loi_nhuan_gop"},
}


def _chuan_hoa(text):
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return " ".join("".join(c for c in text if not unicodedata.combining(c)).split())


def nap_danh_muc_tu_csv(duong_dan=None):
    """Đọc động danh sách mã, công ty và chỉ tiêu từ `data/danh_muc.csv`."""
    tep = Path(duong_dan) if duong_dan else Path(__file__).resolve().parents[2] / "data" / "danh_muc.csv"
    ma_ds = list(MA_MAC_DINH_GOC)
    cong_ty = {k: list(v) for k, v in CONG_TY_TEN_GOI_KHAC_MAC_DINH.items()}
    chi_tieu = {k: list(v) for k, v in CHI_TIEU_MAC_DINH.items()}
    if tep.exists():
        ma_csv = []
        with tep.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                loai = (row.get("loai") or "").strip()
                ma = (row.get("ma_chuan") or "").strip()
                if not ma:
                    continue
                ten_hien_thi = _chuan_hoa(row.get("ten_hien_thi") or "")
                cac_ten = [ten_hien_thi] if ten_hien_thi else []
                for muc in (row.get("ten_goi_khac") or "").split(";"):
                    chuan = _chuan_hoa(muc)
                    if chuan:
                        cac_ten.append(chuan)
                if loai == "cong_ty":
                    ma_upper = ma.upper()
                    if ma_upper not in ma_csv:
                        ma_csv.append(ma_upper)
                    ds_cu = cong_ty.setdefault(ma_upper, [])
                    for ten in cac_ten:
                        if ten != ma_upper.lower() and ten not in ds_cu:
                            ds_cu.append(ten)
                elif loai == "chi_tieu":
                    ds_cu = chi_tieu.setdefault(ma, [])
                    for ten in cac_ten:
                        if ten not in ds_cu:
                            ds_cu.append(ten)
        if ma_csv:
            ma_ds = ma_csv
    cong_ty_chuan = {
        k: tuple(sorted(dict.fromkeys(v), key=len, reverse=True))
        for k, v in cong_ty.items()
    }
    chi_tieu_chuan = {
        k: tuple(sorted(dict.fromkeys(v), key=len, reverse=True))
        for k, v in chi_tieu.items()
    }
    return tuple(ma_ds), cong_ty_chuan, chi_tieu_chuan


MA_MAC_DINH, CONG_TY_TEN_GOI_KHAC, CHI_TIEU = nap_danh_muc_tu_csv()


def _co(text, phrases):
    return any(re.search(r"\b" + re.escape(p) + r"\b", text) for p in phrases)


def tim_ma_cong_ty_dai_nhat(text_norm, ma_hop_le, *, giu_vi_tri=False):
    """Khớp longest-phrase-first kèm che vùng đã khớp để tránh `FPT Retail` bị bắt nhầm thành `FPT`."""
    valid = {str(m).strip().upper() for m in ma_hop_le if str(m).strip()}
    ung_vien = []
    for code in sorted(valid):
        for phrase in (code.lower(),) + tuple(CONG_TY_TEN_GOI_KHAC.get(code, ())):
            if phrase:
                ung_vien.append((phrase, code))
    ung_vien.sort(key=lambda item: (-len(item[0]), item[1]))

    working = text_norm
    hits_by_code = {}
    matched_alias_words = set()
    for phrase, code in ung_vien:
        pat = re.compile(r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])")
        for match in list(pat.finditer(working)):
            pos = match.start()
            if code not in hits_by_code or pos < hits_by_code[code]:
                hits_by_code[code] = pos
            if phrase != code.lower():
                matched_alias_words.update(re.findall(r"[a-z0-9]+", phrase))
            # Che đúng vùng đã khớp để cụm ngắn hơn (vd. `fpt`) không bắt đè lên `fpt retail`
            span = match.end() - match.start()
            working = working[:match.start()] + (" " * span) + working[match.end():]
    ordered = [code for code, _ in sorted(hits_by_code.items(), key=lambda item: item[1])]
    if giu_vi_tri:
        return ordered, matched_alias_words
    return ordered


def _don_vi(text):
    # “Tỷ lệ”, “tỷ suất”, “tỷ trọng”, “công ty”, “dòng tiền”, “Thế Giới Di Động”, “hoạt động”, “cổ đông” không phải đơn vị tiền.
    text = re.sub(
        r'\b(?:ty le|ty suat|ty trong|cong ty|dong tien|the gioi di dong|hoat dong|co dong)\b',
        '',
        text,
    )
    for words, code in ((('ty', 'ti dong'), 'ty_dong'),
                        (('trieu',), 'trieu_dong'), (('dong',), 'dong')):
        if _co(text, words):
            return code
    return None


def _nghu_canh_hop_le(req, valid_codes):
    if not isinstance(req, dict):
        return False
    fields = {"ma", "pham_vi_bao_cao", "chi_tieu", "nam", "nam_goc",
              "phep", "dieu_kien", "don_vi_tien"}
    if set(req) != fields:
        return False
    for field, allowed in (("ma", valid_codes), ("chi_tieu", CHI_TIEU),
                           ("dieu_kien", DIEU_KIEN)):
        values = req[field]
        if not isinstance(values, list) or any(not isinstance(v, str) for v in values):
            return False
        if len(values) != len(set(values)) or not set(values) <= set(allowed):
            return False
    if not req['ma'] or not req['chi_tieu']:
        return False
    if (req['pham_vi_bao_cao'] != 'hop_nhat_nam'
            or not isinstance(req['phep'], str) or req['phep'] not in PHEP
            or type(req['nam']) is not int or not 1900 <= req['nam'] <= 2099
            or req['don_vi_tien'] not in (None, 'dong', 'trieu_dong', 'ty_dong')):
        return False
    base = req['nam_goc']
    if base is not None and (type(base) is not int or not 1900 <= base < req['nam']):
        return False
    temporal = req['phep'].startswith('tang_giam') or bool(
        {'doanh_thu_tang', 'ty_le_lai_gop_giam'} & set(req['dieu_kien']))
    if temporal != (base is not None):
        return False
    if req['phep'] == 'loc_dieu_kien':
        return bool(req['dieu_kien']) and all(
            DIEU_KIEN[c] <= set(req['chi_tieu']) for c in req['dieu_kien'])
    return (not req['dieu_kien'] and len(req['chi_tieu']) == 1
            and (req['phep'] != 'so_sanh' or len(req['ma']) == 2))


def doc_cau_hoi(cau_hoi, ma_dang_chon=None, yeu_cau_truoc=None,
                bat_dau_lai=False, *, ma_hop_le=MA_MAC_DINH):
    """Trả dict yêu cầu đầy đủ hoặc câu hỏi làm rõ; không sửa đầu vào.

    ma_hop_le cho phép thay danh sách dự kiến bằng danh mục Đức chốt.
    yeu_cau_truoc là đối tượng yêu cầu của lượt đã trả lời, không phải phản hồi.
    Caller chỉ lưu yêu cầu mới sau khi phần tính đã xử lý và trả lời thành công.
    """
    if not isinstance(cau_hoi, str) or type(bat_dau_lai) is not bool:
        raise TypeError('cau_hoi phải là chuỗi, bat_dau_lai phải là boolean')
    if not isinstance(ma_hop_le, (list, tuple)) or not all(
            isinstance(code, str) for code in ma_hop_le):
        raise TypeError('ma_hop_le phải là danh sách mã')
    if ma_dang_chon is None:
        ma_dang_chon = []
    if not isinstance(ma_dang_chon, (list, tuple)) or not all(
            isinstance(code, str) for code in ma_dang_chon):
        raise TypeError('ma_dang_chon phải là danh sách mã')
    valid = {code.upper() for code in ma_hop_le}
    text = _chuan_hoa(cau_hoi)

    def reply(status, request=None, fields=(), message=None):
        return dict(phien_ban_mau=PHIEN_BAN, cau_hoi_goc=cau_hoi,
                    trang_thai=status, yeu_cau=request,
                    truong_can_lam_ro=list(fields), thong_diep=message)

    def ask(fields, message):
        return reply('can_hoi_lai', fields=fields, message=message)

    def outside(message):
        return reply('ngoai_pham_vi', message=message)

    if not text:
        return ask(['cau_hoi'], 'Bạn muốn tra cứu hoặc so sánh thông tin gì?')
    ngoai_pham_vi_tu_khoa = ['quy', 'ban nien', 'rieng le', 'eps', 'roe', 'roa', 'ebitda', 'p/e', 'p/b']
    if 'tong_tai_san' not in CHI_TIEU:
        ngoai_pham_vi_tu_khoa.append('tong tai san')
    if _co(text, ngoai_pham_vi_tu_khoa):
        return outside('Hiện chỉ hỗ trợ báo cáo hợp nhất theo năm và các chỉ tiêu trong danh mục đã định nghĩa.')
    if _co(text, PHU_DINH_HOAC):
        return ask(['phep'], 'Bạn vui lòng viết rõ phép hoặc từng điều kiện cần xét; cách diễn đạt này chưa được hỗ trợ bằng quy tắc.')

    mentioned, matched_alias_words = tim_ma_cong_ty_dai_nhat(text, valid, giu_vi_tri=True)
    alpha_chars = [ch for ch in cau_hoi if ch.isalpha()]
    is_all_caps = bool(alpha_chars) and all(ch.isupper() for ch in alpha_chars)
    unknown = [] if is_all_caps else [
        code for code in re.findall(r'\b[A-Z]{3,5}\b', cau_hoi)
        if code not in valid and code not in VIET_TAT_HOP_LE
        and code.lower() not in matched_alias_words
    ]
    selected = list(dict.fromkeys(code.upper() for code in ma_dang_chon))
    if unknown or (not mentioned and not set(selected) <= valid):
        return ask(['ma'], 'Bạn muốn xét mã nào trong danh mục được hỗ trợ?')
    codes = mentioned or selected
    years = list(dict.fromkeys(int(y) for y in re.findall(r'\b(?:19|20)\d{2}\b', text)))
    metrics = [key for key, names in CHI_TIEU.items() if _co(text, names)]
    unit = _don_vi(text)
    add = _co(text, ('them', 'bo sung', 'cho ca')) and not metrics
    follow = add or (not metrics and _co(text, (
        'con', 'xet lai', 'xem lai', 'chuyen sang', 'danh sach nay', 'dieu kien do', 'dieu kien ay')))
    if follow:
        prior = None if bat_dau_lai else yeu_cau_truoc
        if not _nghu_canh_hop_le(prior, valid):
            missing = ([] if codes else ['ma']) + ([] if years else ['nam']) + ['chi_tieu', 'phep']
            return ask(missing, 'Bạn muốn xét mã nào, chỉ tiêu hoặc điều kiện nào và trong năm nào?')
        request = deepcopy(prior)
        if add:
            if not mentioned:
                return ask(['ma'], 'Bạn muốn thêm mã nào?')
            request['ma'] = list(dict.fromkeys(request['ma'] + mentioned))
        if years:
            if len(years) != 1 or request['nam_goc'] is not None:
                return ask(['nam', 'nam_goc'], 'Bạn muốn so năm nào với năm gốc nào?')
            request['nam'] = years[0]
        elif not add:
            return ask(['nam'], 'Bạn muốn chuyển sang năm nào?')
        if unit is not None:
            request['don_vi_tien'] = unit
        return reply('san_sang', request)

    missing = ([] if codes else ['ma']) + ([] if years else ['nam'])
    if not metrics:
        missing.append('chi_tieu')
    if missing:
        labels = {'ma': 'mã doanh nghiệp', 'nam': 'năm cần xem', 'chi_tieu': 'chỉ tiêu cần xem'}
        message = ('Bạn muốn xem lãi gộp hay lợi nhuận sau thuế?' if
                   missing == ['chi_tieu'] and _co(text, ('lai', 'loi nhuan')) else
                   'Bạn vui lòng cho biết ' + ', '.join(labels[k] for k in missing) + '?')
        return ask(missing, message)
    if len(years) > 2:
        return ask(['nam', 'nam_goc'], 'Bạn muốn xem năm nào hoặc so sánh hai năm nào?')

    ratio = _co(text, ('ty le', 'bien lai gop', 'bien loi nhuan gop'))
    filter_intent = _co(text, ('ma nao', 'cong ty nao', 'doanh nghiep nao', 'loc'))
    conditions = []
    if filter_intent:
        if re.search(r'(?:lnst|lai sau thue|lai rong|loi nhuan sau thue(?:\s+(?:tndn|thu nhap doanh nghiep))?)\s+duong', text) or _co(text, ('co lai sau thue', 'co lai rong')):
            conditions.append('lnst_duong')
        if re.search(r'(?:tien kinh doanh|tien thuan tu hoat dong kinh doanh|tien tu hoat dong kinh doanh|dong tien kinh doanh|luu chuyen tien thuan tu hdkd|luu chuyen tien thuan tu hoat dong kinh doanh|tien thuan tu hdkd|tien thuan hdkd|cfo)(?: lai)?\s+am', text):
            conditions.append('tien_kinh_doanh_am')
        if ratio and _co(text, ('giam', 'thap di')) and 'loi_nhuan_gop' in metrics:
            if _co(text, CHI_TIEU['doanh_thu_thuan']) and _co(text, ('tang', 'nhieu doanh thu thuan hon', 'nhieu doanh thu hon')):
                conditions.extend(['doanh_thu_tang', 'ty_le_lai_gop_giam'])
        required = set().union(*(DIEU_KIEN[c] for c in conditions)) if conditions else set()
        if not conditions or required != set(metrics):
            return ask(['dieu_kien'], 'Bạn muốn lọc theo điều kiện cụ thể nào của các chỉ tiêu đã nêu?')
    if ratio and not conditions:
        return outside('Bản quy tắc hiện hỗ trợ tỷ lệ lãi gộp trong điều kiện doanh thu tăng nhưng tỷ lệ lãi gộp giảm.')
    if conditions:
        operation = 'loc_dieu_kien'
    elif len(metrics) != 1:
        return ask(['chi_tieu', 'phep'], 'Bạn muốn thực hiện phép nào cho từng chỉ tiêu?')
    elif _co(text, ('xep', 'xep hang')):
        if _co(text, ('thap den cao', 'nho den lon', 'tang dan')):
            return outside('Bản quy tắc hiện hỗ trợ xếp hạng từ cao xuống thấp.')
        operation = 'xep_hang_giam'
    elif _co(text, ('tang', 'giam', 'doi bao nhieu')):
        if not _co(text, ('phan tram', 'ty', 'trieu', 'dong', 'ti dong')) and '%' not in text:
            return ask(['phep'], 'Bạn muốn tính chênh lệch bằng tiền hay phần trăm?')
        operation = 'tang_giam_phan_tram' if _co(text, ('phan tram',)) or '%' in text else 'tang_giam_tien'
    elif (_co(text, ('so sanh', 'chenh', 'chenh nhau', 'cach nhau', 'cao hon'))
          or re.search(r'\bso\b', cau_hoi.lower())):
        operation = 'so_sanh'
    else:
        if (
            _co(text, DAU_HIEU_LOC_XEP_HANG)
            or re.search(r'\b(?:tren|duoi)\s+(?:\d|muc\b)', text)
            or any(ch in cau_hoi for ch in ('>', '<'))
        ):
            return ask(
                ['phep'],
                'Bạn vui lòng viết rõ phép lọc, xếp hạng hoặc ngưỡng cần xét; câu hỏi này chưa khớp quy tắc mặc định.',
            )
        operation = 'tra_cuu'
    temporal = operation.startswith('tang_giam') or bool(
        {'doanh_thu_tang', 'ty_le_lai_gop_giam'} & set(conditions))
    base = None
    if temporal:
        if len(years) != 2:
            return ask(['nam_goc'], 'Bạn muốn so với năm gốc nào?')
        match = re.search(r'so voi\s+(?:nam\s+)?((?:19|20)\d{2})', text)
        direction = re.search(r'tu\s+(?:nam\s+)?((?:19|20)\d{2})\s+den\s+(?:nam\s+)?((?:19|20)\d{2})', text)
        base = (int(match.group(1)) if match else
                int(direction.group(1)) if direction else min(years))
        year = next(y for y in years if y != base)
        if base >= year:
            return ask(['nam', 'nam_goc'], 'Bạn muốn tính thay đổi từ năm gốc nào đến năm sau nào?')
    else:
        if len(years) != 1:
            return ask(['nam'], 'Bạn muốn xem một năm nào?')
        year = years[0]
    if operation == 'so_sanh' and len(codes) != 2:
        return ask(['ma'], 'Bạn muốn so sánh đúng hai mã nào?')
    request = dict(ma=codes, pham_vi_bao_cao='hop_nhat_nam', chi_tieu=metrics,
                   nam=year, nam_goc=base, phep=operation,
                   dieu_kien=conditions, don_vi_tien=unit)
    return reply('san_sang', request)


def kiem_tra_csv(path):
    """Chạy bộ công khai; trả từng kết quả, không sửa đáp án CSV."""
    results = []
    with Path(path).open(encoding='utf-8-sig', newline='') as handle:
        for row in csv.DictReader(handle):
            if row['bat_dau_lai'] not in ('true', 'false'):
                raise ValueError('bat_dau_lai phải là true hoặc false')
            actual = doc_cau_hoi(row['cau_hoi'], json.loads(row['ma_dang_chon']),
                                json.loads(row['yeu_cau_truoc']), row['bat_dau_lai'] == 'true')
            expected = json.loads(row['phan_hoi_mong_doi'])
            errors = []
            for key in ('phien_ban_mau', 'cau_hoi_goc', 'trang_thai'):
                if actual[key] != expected[key]:
                    errors.append(key)
            a, e = deepcopy(actual['yeu_cau']), deepcopy(expected['yeu_cau'])
            if a and e:
                for key in ('chi_tieu', 'dieu_kien'):
                    a[key], e[key] = sorted(a[key]), sorted(e[key])
                if e['phep'] != 'so_sanh':
                    a['ma'], e['ma'] = sorted(a['ma']), sorted(e['ma'])
            if a != e:
                errors.append('yeu_cau')
            if set(actual['truong_can_lam_ro']) != set(expected['truong_can_lam_ro']):
                errors.append('truong_can_lam_ro')
            # Lời hỏi kiểm thủ công về ý nghĩa, không so trùng nguyên văn.
            if expected['thong_diep'] is not None and not actual['thong_diep']:
                errors.append('thong_diep')
            results.append(dict(ma_cau=row['ma_cau'], dat_cau_truc=not errors,
                                truong_sai=errors, phan_hoi=actual))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cau_hoi', nargs='?')
    parser.add_argument('--ma', nargs='*', default=[])
    parser.add_argument('--kiem-tra', action='store_true')
    args = parser.parse_args()
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    if args.kiem_tra:
        results = kiem_tra_csv(Path(__file__).with_name('cau_thu.csv'))
        print(json.dumps(results, ensure_ascii=False, indent=2))
        print(f"Đạt cấu trúc: {sum(r['dat_cau_truc'] for r in results)}/{len(results)}; lời hỏi cần xem xét về ý nghĩa.")
        return int(any(not r['dat_cau_truc'] for r in results))
    if args.cau_hoi is None:
        parser.error('Cần câu hỏi hoặc --kiem-tra')
    print(json.dumps(doc_cau_hoi(args.cau_hoi, args.ma), ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
