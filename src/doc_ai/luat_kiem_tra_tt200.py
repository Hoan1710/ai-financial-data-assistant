"""Bộ luật kiểm định số học & đầu vào BCTC Việt Nam 5 tầng (chuẩn Thông tư 200 / 202).

Kiến trúc phân tầng rõ ràng:
- Tầng 0 (`input`): Kiểm tra báo cáo hợp nhất, đơn vị tính, tiêu đề cột năm, khớp mã ↔ tên dòng,
  chống trùng/thiếu mã neo, định dạng số (nhóm nghìn đủ 3 chữ số) & nhất quán dấu ngoặc.
- Ưu tiên 1 (`lien_nam`): Đối chiếu cột `nam_truoc` của năm N với `nam_nay` của năm N-1.
  Phân biệt rõ đọc nhầm cột (`CROSS_YEAR_COLUMN_SWAP` -> `HARD_FAIL`) với trình bày lại
  (`CROSS_YEAR_RESTATEMENT` -> `RESTATEMENT_REVIEW`, tuyệt đối không tự sửa).
- Ưu tiên 2 (`kqkd`, `lctt`, `lien_bao_cao`): Tự động nhận diện quy ước dấu EY (`chi_phi_am`)
  vs PwC/KPMG (`chi_phi_duong`), giữ nguyên dấu thật của Mã `51, 52`, kiểm toàn bộ đẳng thức
  KQKD (`10, 20, 30, 40, 50, 60 = 61 + 62`), LCTT gián tiếp (`08, 20, 50, 70`), và liên báo cáo
  (`LCTT 01 == KQKD 50`, `LCTT 70 == CĐKT 110 cuối năm`, `LCTT 60 == CĐKT 110 đầu năm`).
- Ưu tiên 3 (`cdkt`): Đẳng thức CĐKT chi tiết (`270=440`, `270=100+200`, `440=300+400`,
  `300=310+330`, `400=410+430`, `100=110+120+130+140+150`, `140=141+149`, `110=111+112`,
  `200=210+220+230+240+250+260`) và lazy drill-down VCSH (`421=421a+421b`,
  `410=sum(411..422, 429)` không cộng trùng mã con).
- Ưu tiên 4 (`canh_bao_mem`): Cảnh báo mềm `SOFT_WARN` (biến động YoY ≥ 10x / ≤ 0.1x,
  biên lãi gộp đổi ≥ 8 đpt, biến động HTK lệch xa `-LCTT_10`).

Toàn bộ module thuần Python, chạy 100% offline không cần mạng hay API key.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
import re
from typing import Any

from .tt200_schema import (
    CDKT_CURRENT_ASSET_CODES,
    CDKT_NON_CURRENT_ASSET_CODES,
    CDKT_VCSH_DETAIL_CODES,
    CORE_V2_MAPPING,
    CORE_V2_REVERSE,
    CROSS_YEAR_ANCHOR_CODES,
    KQKD_EXPENSE_CODES_FOR_SIGN_DETECT,
    LCTT_OPERATING_ADJ_CODES,
    LCTT_WC_CODES,
    POSITIVE_NORMALIZED_METRICS,
    get_line_spec,
    get_required_codes,
    normalize_text,
    normalize_tt200_code,
    normalize_unit,
    parse_accounting_number,
)

ALL_TIERS: tuple[str, ...] = (
    "input",
    "lien_nam",
    "kqkd",
    "lctt",
    "lien_bao_cao",
    "cdkt",
    "canh_bao_mem",
)

ALL_TABLES: tuple[str, ...] = ("cdkt", "kqkd", "lctt")

_DEFAULT_TABLE_TITLES: dict[str, str] = {
    "cdkt": "Bảng cân đối kế toán hợp nhất",
    "kqkd": "Báo cáo kết quả hoạt động kinh doanh hợp nhất",
    "lctt": "Báo cáo lưu chuyển tiền tệ hợp nhất",
}


@dataclass
class RuleIssue:
    rule_id: str
    tier: str
    severity: str  # "HARD_FAIL" | "RESTATEMENT_REVIEW" | "SOFT_WARN" | "PASS_ROUNDING"
    ma_ck: str
    nam: int
    bang: str
    cot: str  # "nam_nay" | "nam_truoc" | "ca_hai"
    ma_so_lien_quan: list[str]
    chi_tieu_bi_anh_huong: list[str]
    delta_dong: int | None
    thong_diep: str
    can_doc_sau_vcsh: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def tinh_sai_so_cho_phep(
    don_vi_goc: str,
    so_hang: int,
    strict_dong_tol: int = 0,
    soft_dong_round_tol: int = 2,
) -> tuple[int, int]:
    """Trả `(hard_tol_dong, rounding_note_tol_dong)` theo đơn vị in gốc và số hạng."""
    unit_name, mult = normalize_unit(don_vi_goc)
    if unit_name == "dong" or mult <= 1:
        hard_tol = max(0, int(strict_dong_tol))
        round_tol = max(hard_tol, int(soft_dong_round_tol))
        return hard_tol, round_tol
    unit_tol = max(1, math.ceil(max(1, int(so_hang)) / 2))
    tol_dong = unit_tol * mult
    return tol_dong, tol_dong


def _affected_v2(bang: str, codes: list[str]) -> list[str]:
    result: list[str] = []
    for code in codes:
        ct = CORE_V2_MAPPING.get((bang, code))
        if ct and ct not in result:
            result.append(ct)
    return result


def _eval_equation(
    *,
    issues: list[RuleIssue],
    rule_id: str,
    tier: str,
    ma_ck: str,
    nam: int,
    bang: str,
    cot: str,
    actual: int,
    expected: int,
    ma_so_lien_quan: list[str],
    don_vi_goc: str,
    so_hang: int,
    expr_desc: str,
    strict_dong_tol: int = 0,
    soft_dong_round_tol: int = 2,
    can_doc_sau_vcsh: bool = False,
    chi_tieu_override: list[str] | None = None,
) -> bool:
    """So sánh `actual` vs `expected`, tự động gắn `PASS_ROUNDING` hoặc `HARD_FAIL`.

    Trả `True` nếu khớp (trong ngưỡng hoặc làm tròn), `False` nếu `HARD_FAIL`.
    """
    delta = int(actual) - int(expected)
    abs_delta = abs(delta)
    if abs_delta == 0:
        return True

    hard_tol, round_tol = tinh_sai_so_cho_phep(
        don_vi_goc,
        so_hang=so_hang,
        strict_dong_tol=strict_dong_tol,
        soft_dong_round_tol=soft_dong_round_tol,
    )
    if abs_delta <= hard_tol:
        return True

    affected = chi_tieu_override if chi_tieu_override is not None else _affected_v2(bang, ma_so_lien_quan)
    if abs_delta <= round_tol:
        issues.append(
            RuleIssue(
                rule_id=rule_id,
                tier=tier,
                severity="PASS_ROUNDING",
                ma_ck=ma_ck,
                nam=nam,
                bang=bang,
                cot=cot,
                ma_so_lien_quan=list(ma_so_lien_quan),
                chi_tieu_bi_anh_huong=affected,
                delta_dong=delta,
                thong_diep=(
                    f"[{cot}] Chênh lệch làm tròn nhỏ tại {expr_desc}: "
                    f"thực tế {actual:,} vs kỳ vọng {expected:,} (delta = {delta:+,} đồng)."
                ),
                can_doc_sau_vcsh=False,
            )
        )
        return True

    issues.append(
        RuleIssue(
            rule_id=rule_id,
            tier=tier,
            severity="HARD_FAIL",
            ma_ck=ma_ck,
            nam=nam,
            bang=bang,
            cot=cot,
            ma_so_lien_quan=list(ma_so_lien_quan),
            chi_tieu_bi_anh_huong=affected,
            delta_dong=delta,
            thong_diep=(
                f"[{cot}] Vi phạm đẳng thức {expr_desc}: "
                f"thực tế {actual:,} != kỳ vọng {expected:,} (delta = {delta:+,} đồng)."
            ),
            can_doc_sau_vcsh=can_doc_sau_vcsh,
        )
    )
    return False


# ==============================================================================
# Chuẩn hóa cấu trúc dữ liệu đầu vào
# ==============================================================================

def _parse_single_col_value(
    raw_text: Any,
    raw_so: Any,
    don_vi: str,
) -> tuple[int | None, bool, str | None, bool]:
    """Parse 1 ô số và trả `(val_dong, co_ngoac_am, format_error, sign_inconsistent)`."""
    text = str(raw_text if raw_text is not None else "").strip()
    co_ngoac = text.startswith("(") and text.endswith(")") and text.count("(") == 1 and text.count(")") == 1
    sign_inconsistent = False
    if co_ngoac and raw_so is not None and str(raw_so).strip() != "":
        try:
            raw_num = float(raw_so)
            if raw_num > 0:
                sign_inconsistent = True
        except (TypeError, ValueError):
            pass

    val_dong, is_paren, fmt_err = parse_accounting_number(text if text else None, raw_so, don_vi=don_vi)
    # Kiểm tra raw_so lệch hẳn với text (sau khi cả 2 đều hợp lệ dấu)
    if fmt_err is None and text and raw_so is not None and str(raw_so).strip() != "" and not sign_inconsistent:
        try:
            _, mult = normalize_unit(don_vi)
            if mult > 0:
                raw_scaled = int(round(float(raw_so) * mult))
                if val_dong is not None and val_dong != raw_scaled and not is_paren:
                    # Cho phép trường hợp raw_so là số đã quy đổi sẵn về đồng còn text ở triệu đồng
                    if not (mult > 1 and int(round(float(raw_so))) == val_dong):
                        # Nếu ngược dấu (vd text dương, raw_so âm) -> gắn cờ nhất quán dấu
                        if (val_dong < 0) != (raw_scaled < 0):
                            sign_inconsistent = True
        except (TypeError, ValueError):
            pass
    return val_dong, is_paren, fmt_err, sign_inconsistent


def _merge_legacy_rows(rows: list[dict[str, Any]], bang: str) -> list[dict[str, Any]]:
    """Gộp các dòng kiểu legacy tách theo `cot` (`nam_nay` / `nam_truoc`) về schema chuẩn 2 cột."""
    has_legacy = any(
        ("gia_tri_text" in r or "gia_tri_so" in r or "gia_tri_dong" in r)
        and "nam_nay_text" not in r and "nam_nay_so" not in r
        for r in rows
    )
    if not has_legacy:
        return rows

    merged: dict[str, dict[str, Any]] = {}
    passthrough: list[dict[str, Any]] = []
    for row in rows:
        if "nam_nay_text" in row or "nam_nay_so" in row or "nam_truoc_text" in row or "nam_truoc_so" in row:
            passthrough.append(row)
            continue
        code = normalize_tt200_code(row.get("ma_so"), bang)
        if not code:
            continue
        cot_raw = normalize_text(row.get("cot") or row.get("cot_nam") or "nam_nay")
        is_prev = any(k in cot_raw for k in ("nam truoc", "dau nam", "prior", "previous", "prev", "nam_truoc"))
        target_col = "nam_truoc" if is_prev else "nam_nay"
        entry = merged.setdefault(
            code,
            {
                "ma_so": code,
                "ten_dong_goc": row.get("ten_dong_goc", ""),
                "don_vi": row.get("don_vi") or row.get("don_vi_goc") or "dong",
                "trang_pdf": row.get("trang_pdf"),
            },
        )
        text_val = row.get("gia_tri_text")
        so_val = row.get("gia_tri_so") if row.get("gia_tri_so") is not None else row.get("gia_tri_dong")
        entry[f"{target_col}_text"] = text_val
        entry[f"{target_col}_so"] = so_val
        if not entry.get("ten_dong_goc") and row.get("ten_dong_goc"):
            entry["ten_dong_goc"] = row.get("ten_dong_goc")
    return passthrough + list(merged.values())


def chuan_hoa_report_extraction(report: dict[str, Any]) -> dict[str, Any]:
    """Chuẩn hóa dict báo cáo về dạng nội bộ thống nhất với bảng giá trị `nam_nay` / `nam_truoc`."""
    ma_ck = str(report.get("ma_ck") or "").strip().upper()
    nam = int(report.get("nam") or 0)
    tables_in = report.get("tables") or {}

    tables_out: dict[str, dict[str, Any]] = {}
    for bang in ALL_TABLES:
        raw_table = tables_in.get(bang)
        if not isinstance(raw_table, dict):
            continue
        meta = dict(raw_table.get("metadata") or {})
        raw_unit = meta.get("don_vi_goc") or meta.get("don_vi") or meta.get("don_vi_tinh") or "dong"
        meta_unit_norm, _ = normalize_unit(raw_unit)
        rows = _merge_legacy_rows(list(raw_table.get("rows") or []), bang)

        col_values: dict[str, dict[str, int]] = {"nam_nay": {}, "nam_truoc": {}}
        row_meta: dict[str, dict[str, Any]] = {}
        duplicate_codes: list[tuple[str, bool]] = []  # (code, value_differs)
        row_unit_mismatches: list[tuple[str, str, str]] = []
        format_errors: list[tuple[str, str, str]] = []
        sign_errors: list[tuple[str, str, str]] = []
        ignored_no_code_count = 0

        for row in rows:
            if not isinstance(row, dict):
                continue
            code = normalize_tt200_code(row.get("ma_so"), bang)
            if not code:
                # Bỏ qua các dòng tổng phụ không có mã số (vd. PNJ 2023 p12)
                ignored_no_code_count += 1
                continue

            row_unit_raw = row.get("don_vi") or row.get("don_vi_goc") or raw_unit
            row_unit_norm, _ = normalize_unit(row_unit_raw)
            if row_unit_norm != "khong_xac_dinh" and meta_unit_norm != "khong_xac_dinh" and row_unit_norm != meta_unit_norm:
                row_unit_mismatches.append((code, meta_unit_norm, row_unit_norm))

            eff_unit = row_unit_raw if row_unit_norm != "khong_xac_dinh" else raw_unit
            parsed_pair: dict[str, int | None] = {}
            for cot in ("nam_nay", "nam_truoc"):
                t_key = f"{cot}_text"
                s_key = f"{cot}_so"
                has_t = t_key in row and row.get(t_key) is not None and str(row.get(t_key)).strip() != ""
                has_s = s_key in row and row.get(s_key) is not None and str(row.get(s_key)).strip() != ""
                if not has_t and not has_s:
                    parsed_pair[cot] = None
                    continue
                val_dong, _is_paren, fmt_err, sign_inc = _parse_single_col_value(
                    row.get(t_key),
                    row.get(s_key),
                    don_vi=eff_unit,
                )
                if fmt_err is not None:
                    format_errors.append((code, cot, fmt_err))
                if sign_inc:
                    sign_errors.append((code, cot, str(row.get(t_key) or "")))
                parsed_pair[cot] = val_dong

            if code in row_meta:
                existing = row_meta[code]
                differs = (
                    (parsed_pair["nam_nay"] is not None and existing.get("nam_nay_dong") is not None and parsed_pair["nam_nay"] != existing.get("nam_nay_dong"))
                    or (parsed_pair["nam_truoc"] is not None and existing.get("nam_truoc_dong") is not None and parsed_pair["nam_truoc"] != existing.get("nam_truoc_dong"))
                )
                duplicate_codes.append((code, differs))
                # Nếu trùng y hệt (lặp header qua trang), giữ bản cũ
                if not differs:
                    continue

            row_meta[code] = {
                "ma_so": code,
                "ten_dong_goc": str(row.get("ten_dong_goc") or ""),
                "nam_nay_text": str(row.get("nam_nay_text") if row.get("nam_nay_text") is not None else ""),
                "nam_nay_so_raw": row.get("nam_nay_so"),
                "nam_nay_dong": parsed_pair["nam_nay"],
                "nam_truoc_text": str(row.get("nam_truoc_text") if row.get("nam_truoc_text") is not None else ""),
                "nam_truoc_so_raw": row.get("nam_truoc_so"),
                "nam_truoc_dong": parsed_pair["nam_truoc"],
                "don_vi_goc": row_unit_norm if row_unit_norm != "khong_xac_dinh" else str(row_unit_raw),
                "trang_pdf": row.get("trang_pdf"),
            }
            if parsed_pair["nam_nay"] is not None:
                col_values["nam_nay"][code] = parsed_pair["nam_nay"]
            if parsed_pair["nam_truoc"] is not None:
                col_values["nam_truoc"][code] = parsed_pair["nam_truoc"]

        tables_out[bang] = {
            "metadata": meta,
            "don_vi_goc": meta_unit_norm if meta_unit_norm != "khong_xac_dinh" else str(raw_unit),
            "cols": col_values,
            "rows_by_code": row_meta,
            "duplicate_codes": duplicate_codes,
            "row_unit_mismatches": row_unit_mismatches,
            "format_errors": format_errors,
            "sign_errors": sign_errors,
            "ignored_no_code_count": ignored_no_code_count,
        }

    return {
        "ma_ck": ma_ck,
        "nam": nam,
        "tables": tables_out,
    }


def trich_core_v2_metrics(norm_report: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Trích đầy đủ 19 chỉ tiêu chuẩn hóa từ `norm_report`.

    - Giá trị nội bộ trong `norm_report["tables"]` giữ nguyên dấu gốc để kiểm đẳng thức EY/PwC.
    - Khi xuất ra metric dict, chuẩn hóa không âm (`abs`) cho `POSITIVE_NORMALIZED_METRICS`
      (`gia_von_hang_ban`, `chi_phi_lai_vay`, `khau_hao_tscd`); giữ nguyên dấu âm cho `mua_sam_tscd`.
    """
    ma_ck = norm_report["ma_ck"]
    nam = norm_report["nam"]
    out: dict[str, dict[str, Any]] = {}
    for (bang, code), ma_ct in CORE_V2_MAPPING.items():
        tbl = norm_report["tables"].get(bang)
        if not tbl:
            continue
        row = tbl["rows_by_code"].get(code)
        if not row or row.get("nam_nay_dong") is None:
            continue
        meta = tbl["metadata"]
        trang = row.get("trang_pdf")
        if not trang:
            pages = meta.get("trang_pdf")
            if isinstance(pages, (list, tuple)) and pages:
                trang = pages[0]
            elif isinstance(pages, int):
                trang = pages
            else:
                trang = 0
        raw_val = int(row["nam_nay_dong"])
        export_val = abs(raw_val) if ma_ct in POSITIVE_NORMALIZED_METRICS else raw_val
        out[ma_ct] = {
            "ma_chuan": ma_ct,
            "ma_so": code,
            "ten_dong_goc": row.get("ten_dong_goc") or ma_ct,
            "gia_tri_text": row.get("nam_nay_text") or str(raw_val),
            "gia_tri_so_raw": row.get("nam_nay_so_raw"),
            "gia_tri_dong": export_val,
            "don_vi_goc": tbl["don_vi_goc"],
            "cot_nam": str(meta.get("tieu_de_cot_nam_nay") or "Số cuối năm"),
            "ten_bang": str(meta.get("ten_bang") or _DEFAULT_TABLE_TITLES[bang]),
            "trang_pdf": int(trang or 0),
            "ma_ck": ma_ck,
            "nam": nam,
        }
    return out


# ==============================================================================
# Tầng 0 — Kiểm tra đầu vào (Input Gatekeeper)
# ==============================================================================

def _is_separate_statement(ten_bang: str, mau_so_bieu: str) -> bool:
    ten_norm = normalize_text(ten_bang)
    mau_norm = normalize_text(mau_so_bieu).replace(" ", "")
    if any(k in ten_norm for k in ("hop nhat", "consolidated")):
        return False
    if "/hn" in mau_norm or "-hn" in mau_norm:
        return False
    if any(k in ten_norm for k in ("bao cao tai chinh rieng", "rieng le", "cong ty me", "separate financial")):
        return True
    # Mẫu B01-DN / B02-DN / B03-DN không kèm /HN
    if re.search(r"b\s*0[123]\s*[-–]?\s*dn\b", mau_norm) and "hn" not in mau_norm:
        return True
    return False


def _header_has_year(header: str, year: int) -> bool:
    if year <= 0:
        return False
    return bool(re.search(rf"(?<!\d){year}(?!\d)", header))


def _kiem_tra_tieu_de_cot(
    meta: dict[str, Any],
    bang: str,
    ma_ck: str,
    nam: int,
) -> list[RuleIssue]:
    issues: list[RuleIssue] = []
    hdr_curr = normalize_text(meta.get("tieu_de_cot_nam_nay") or "")
    hdr_prev = normalize_text(meta.get("tieu_de_cot_nam_truoc") or "")

    if hdr_curr:
        wrong_curr = (
            (_header_has_year(hdr_curr, nam - 1) and not _header_has_year(hdr_curr, nam))
            or any(k in hdr_curr for k in ("dau nam", "nam truoc", "prior year", "previous year", "opening balance"))
        )
        if wrong_curr:
            issues.append(
                RuleIssue(
                    rule_id="INPUT_WRONG_YEAR_COLUMN",
                    tier="input",
                    severity="HARD_FAIL",
                    ma_ck=ma_ck,
                    nam=nam,
                    bang=bang,
                    cot="nam_nay",
                    ma_so_lien_quan=[],
                    chi_tieu_bi_anh_huong=[],
                    delta_dong=None,
                    thong_diep=(
                        f"Tiêu đề cột năm nay của bảng '{bang}' không khớp năm {nam}: "
                        f"'{meta.get('tieu_de_cot_nam_nay')}'."
                    ),
                )
            )
    if hdr_prev:
        is_cdkt_opening_date = bang == "cdkt" and bool(
            re.search(rf"(?<!\d)0?1\s*[/\-]\s*0?1\s*[/\-]\s*{nam}(?!\d)", hdr_prev)
            or re.search(rf"(?<!\d)0?1\s*thang\s*0?1\s*nam\s*{nam}(?!\d)", hdr_prev)
            or re.search(rf"(?:0?1\s*jan(?:uary)?[\s,]*{nam}|jan(?:uary)?\s*0?1[\s,]*{nam})", hdr_prev)
        )
        wrong_prev = (
            (_header_has_year(hdr_prev, nam) and not _header_has_year(hdr_prev, nam - 1) and not is_cdkt_opening_date)
            or any(k in hdr_prev for k in ("cuoi nam", "nam nay", "current year", "closing balance"))
        )
        if wrong_prev:
            issues.append(
                RuleIssue(
                    rule_id="INPUT_WRONG_YEAR_COLUMN",
                    tier="input",
                    severity="HARD_FAIL",
                    ma_ck=ma_ck,
                    nam=nam,
                    bang=bang,
                    cot="nam_truoc",
                    ma_so_lien_quan=[],
                    chi_tieu_bi_anh_huong=[],
                    delta_dong=None,
                    thong_diep=(
                        f"Tiêu đề cột năm trước của bảng '{bang}' không khớp năm {nam - 1}: "
                        f"'{meta.get('tieu_de_cot_nam_truoc')}'."
                    ),
                )
            )
    return issues


def _check_label_matches_code(bang: str, code: str, ten_dong_goc: str) -> str | None:
    spec = get_line_spec(bang, code)
    if spec is None:
        return None
    norm = normalize_text(ten_dong_goc)
    if len(norm) < 4:
        return None
    for banned in spec.tu_khoa_cam:
        if banned in norm:
            return (
                f"Tên dòng '{ten_dong_goc}' chứa từ khóa bị cấm '{banned}' "
                f"cho mã {bang.upper()} {code} ({spec.ten_chuan})."
            )
    # Chuẩn hóa phụ để bỏ chú thích /(lỗ), (lỗ), ("TNDN"), (“TNDN”) của EY/PwC/KPMG
    norm_relaxed = re.sub(
        r"/\s*\(\s*lo\s*\)|\(\s*lo\s*\)|/\s*lo\b|\(\s*[\"“”']?tndn[\"“”']?\s*\)",
        " ",
        norm,
    )
    norm_relaxed = " ".join(norm_relaxed.split())
    if bang == "cdkt" and code == "110" and norm_relaxed == "tien":
        return None
    if not any(kw in norm or kw in norm_relaxed for kw in spec.tu_khoa_hop_le):
        return (
            f"Tên dòng '{ten_dong_goc}' không khớp với mã {bang.upper()} {code} "
            f"({spec.ten_chuan})."
        )
    return None


def kiem_tra_dau_vao(report: dict[str, Any]) -> list[RuleIssue]:
    """Tầng 0: Kiểm tra hợp nhất, đơn vị tính, cột năm, trùng/thiếu mã, khớp tên và định dạng số."""
    norm_report = report if "rows_by_code" in next(iter((report.get("tables") or {}).values()), {}) else chuan_hoa_report_extraction(report)
    ma_ck = norm_report["ma_ck"]
    nam = norm_report["nam"]
    issues: list[RuleIssue] = []

    units_seen: dict[str, str] = {}
    for bang, tbl in norm_report["tables"].items():
        meta = tbl["metadata"]
        ten_bang = str(meta.get("ten_bang") or "")
        mau_so = str(meta.get("mau_so_bieu") or "")

        # 1. Đúng báo cáo hợp nhất (chặn báo cáo riêng)
        if _is_separate_statement(ten_bang, mau_so):
            issues.append(
                RuleIssue(
                    rule_id="INPUT_NOT_CONSOLIDATED",
                    tier="input",
                    severity="HARD_FAIL",
                    ma_ck=ma_ck,
                    nam=nam,
                    bang=bang,
                    cot="ca_hai",
                    ma_so_lien_quan=[],
                    chi_tieu_bi_anh_huong=[],
                    delta_dong=None,
                    thong_diep=(
                        f"Bảng '{bang}' không phải báo cáo HỢP NHẤT "
                        f"(ten_bang='{ten_bang}', mau_so_bieu='{mau_so}')."
                    ),
                )
            )

        # 2. Đơn vị tính hợp lệ và đồng nhất giữa các dòng / bảng
        unit = tbl["don_vi_goc"]
        unit_norm, mult = normalize_unit(unit)
        if mult == 0:
            issues.append(
                RuleIssue(
                    rule_id="INPUT_UNIT_UNKNOWN",
                    tier="input",
                    severity="HARD_FAIL",
                    ma_ck=ma_ck,
                    nam=nam,
                    bang=bang,
                    cot="ca_hai",
                    ma_so_lien_quan=[],
                    chi_tieu_bi_anh_huong=[],
                    delta_dong=None,
                    thong_diep=f"Đơn vị tính không xác định ở bảng '{bang}': '{unit}'.",
                )
            )
        else:
            units_seen[bang] = unit_norm

        for code, meta_u, row_u in tbl["row_unit_mismatches"]:
            issues.append(
                RuleIssue(
                    rule_id="INPUT_UNIT_MISMATCH",
                    tier="input",
                    severity="HARD_FAIL",
                    ma_ck=ma_ck,
                    nam=nam,
                    bang=bang,
                    cot="ca_hai",
                    ma_so_lien_quan=[code],
                    chi_tieu_bi_anh_huong=_affected_v2(bang, [code]),
                    delta_dong=None,
                    thong_diep=f"Lệch đơn vị tại {bang.upper()} {code}: bảng ghi '{meta_u}' nhưng dòng ghi '{row_u}'.",
                )
            )

        # 3. Tiêu đề cột năm
        issues.extend(_kiem_tra_tieu_de_cot(meta, bang, ma_ck, nam))

        # 4. Trùng mã số khác giá trị
        for code, differs in tbl["duplicate_codes"]:
            if differs:
                issues.append(
                    RuleIssue(
                        rule_id="INPUT_DUPLICATE_CODE",
                        tier="input",
                        severity="HARD_FAIL",
                        ma_ck=ma_ck,
                        nam=nam,
                        bang=bang,
                        cot="ca_hai",
                        ma_so_lien_quan=[code],
                        chi_tieu_bi_anh_huong=_affected_v2(bang, [code]),
                        delta_dong=None,
                        thong_diep=f"Trùng mã số {bang.upper()} {code} với hai giá trị khác nhau.",
                    )
                )

        # 5. Khớp tên dòng ↔ mã số
        for code, row in tbl["rows_by_code"].items():
            label_err = _check_label_matches_code(bang, code, row.get("ten_dong_goc") or "")
            if label_err:
                issues.append(
                    RuleIssue(
                        rule_id="INPUT_CODE_LABEL_MISMATCH",
                        tier="input",
                        severity="HARD_FAIL",
                        ma_ck=ma_ck,
                        nam=nam,
                        bang=bang,
                        cot="ca_hai",
                        ma_so_lien_quan=[code],
                        chi_tieu_bi_anh_huong=_affected_v2(bang, [code]),
                        delta_dong=None,
                        thong_diep=label_err,
                    )
                )

        # 6. Thiếu mã neo bắt buộc ở cột năm nay
        curr_col = tbl["cols"]["nam_nay"]
        missing_req = [c for c in get_required_codes(bang) if c not in curr_col]
        if missing_req:
            issues.append(
                RuleIssue(
                    rule_id="INPUT_MISSING_REQUIRED_CODE",
                    tier="input",
                    severity="HARD_FAIL",
                    ma_ck=ma_ck,
                    nam=nam,
                    bang=bang,
                    cot="nam_nay",
                    ma_so_lien_quan=missing_req,
                    chi_tieu_bi_anh_huong=_affected_v2(bang, missing_req),
                    delta_dong=None,
                    thong_diep=f"Thiếu mã neo bắt buộc trên bảng {bang.upper()}: {', '.join(missing_req)}.",
                )
            )

        # 7. Định dạng số (nhóm nghìn đủ 3 chữ số, cấm thập phân ở `dong`)
        for code, cot, err_msg in tbl["format_errors"]:
            issues.append(
                RuleIssue(
                    rule_id="INPUT_NUMBER_FORMAT",
                    tier="input",
                    severity="HARD_FAIL",
                    ma_ck=ma_ck,
                    nam=nam,
                    bang=bang,
                    cot=cot,
                    ma_so_lien_quan=[code],
                    chi_tieu_bi_anh_huong=_affected_v2(bang, [code]),
                    delta_dong=None,
                    thong_diep=f"Lỗi định dạng số tại {bang.upper()} {code} [{cot}]: {err_msg}",
                )
            )

        # 8. Nhất quán dấu ngoặc `(...)` giữa text gốc và số thô
        for code, cot, text_raw in tbl["sign_errors"]:
            issues.append(
                RuleIssue(
                    rule_id="INPUT_SIGN_INCONSISTENT",
                    tier="input",
                    severity="HARD_FAIL",
                    ma_ck=ma_ck,
                    nam=nam,
                    bang=bang,
                    cot=cot,
                    ma_so_lien_quan=[code],
                    chi_tieu_bi_anh_huong=_affected_v2(bang, [code]),
                    delta_dong=None,
                    thong_diep=f"Không nhất quán dấu giữa gia_tri_text='{text_raw}' và gia_tri_so tại {bang.upper()} {code} [{cot}].",
                )
            )

    # Đơn vị phải đồng nhất giữa các bảng trong cùng 1 báo cáo
    if len(set(units_seen.values())) > 1:
        detail = ", ".join(f"{b}={u}" for b, u in sorted(units_seen.items()))
        issues.append(
            RuleIssue(
                rule_id="INPUT_UNIT_MISMATCH",
                tier="input",
                severity="HARD_FAIL",
                ma_ck=ma_ck,
                nam=nam,
                bang="lien_bao_cao",
                cot="ca_hai",
                ma_so_lien_quan=[],
                chi_tieu_bi_anh_huong=[],
                delta_dong=None,
                thong_diep=f"Các bảng trong cùng báo cáo {ma_ck} {nam} có đơn vị tính không đồng nhất: {detail}.",
            )
        )
    return issues


# ==============================================================================
# Ưu tiên 2A — KQKD (tự nhận diện quy ước dấu EY vs PwC/KPMG)
# ==============================================================================

def detect_kqkd_sign_convention(kqkd_col: dict[str, int]) -> str:
    """Tự động nhận diện quy ước dấu bảng KQKD: `'chi_phi_am'` (EY) hoặc `'chi_phi_duong'` (PwC/KPMG)."""
    neg = 0
    pos = 0
    for code in KQKD_EXPENSE_CODES_FOR_SIGN_DETECT:
        val = kqkd_col.get(code)
        if val is None or val == 0:
            continue
        if val < 0:
            neg += 1
        else:
            pos += 1
    if neg == 0 and pos == 0:
        for code in ("02", "22", "32"):
            val = kqkd_col.get(code)
            if val is None or val == 0:
                continue
            if val < 0:
                neg += 1
            else:
                pos += 1
    return "chi_phi_am" if neg > pos else "chi_phi_duong"


def kiem_tra_kqkd(
    report: dict[str, Any],
    cot: str = "nam_nay",
    strict_dong_tol: int = 0,
    soft_dong_round_tol: int = 2,
) -> list[RuleIssue]:
    """Ưu tiên 2A: Kiểm toàn bộ đẳng thức BCKQKD (B02-DN/HN), giữ nguyên dấu `51, 52`."""
    norm_report = report if "rows_by_code" in next(iter((report.get("tables") or {}).values()), {}) else chuan_hoa_report_extraction(report)
    tbl = norm_report["tables"].get("kqkd")
    if not tbl:
        return []
    col = tbl["cols"].get(cot) or {}
    if not col:
        return []

    ma_ck = norm_report["ma_ck"]
    nam = norm_report["nam"]
    unit = tbl["don_vi_goc"]
    conv = detect_kqkd_sign_convention(col)
    sign = 1 if conv == "chi_phi_am" else -1
    issues: list[RuleIssue] = []

    # Cảnh báo pha trộn dấu trong 3 dòng chi phí lõi (11, 25, 26)
    core_signs = {c: col[c] for c in KQKD_EXPENSE_CODES_FOR_SIGN_DETECT if c in col and col[c] != 0}
    if any(v < 0 for v in core_signs.values()) and any(v > 0 for v in core_signs.values()):
        issues.append(
            RuleIssue(
                rule_id="KQKD_MIXED_COST_SIGN",
                tier="kqkd",
                severity="HARD_FAIL",
                ma_ck=ma_ck,
                nam=nam,
                bang="kqkd",
                cot=cot,
                ma_so_lien_quan=list(core_signs.keys()),
                chi_tieu_bi_anh_huong=[],
                delta_dong=None,
                thong_diep=(
                    f"[{cot}] Bảng KQKD bị pha trộn dấu chi phí (quy ước chính={conv}): "
                    f"{ {k: v for k, v in core_signs.items()} }. Kiểm tra lại dấu ngoặc đơn."
                ),
            )
        )

    # Chặn thô: doanh thu thuần >= 0
    if "10" in col and col["10"] < 0:
        issues.append(
            RuleIssue(
                rule_id="KQKD_DTT_NON_NEGATIVE",
                tier="kqkd",
                severity="HARD_FAIL",
                ma_ck=ma_ck,
                nam=nam,
                bang="kqkd",
                cot=cot,
                ma_so_lien_quan=["10"],
                chi_tieu_bi_anh_huong=["doanh_thu_thuan"],
                delta_dong=col["10"],
                thong_diep=f"[{cot}] Doanh thu thuần (Mã 10) phải >= 0 nhưng đọc được {col['10']:,}.",
            )
        )

    # 10 = 01 +/- 02
    if "10" in col and "01" in col:
        v01 = col["01"]
        v02 = col.get("02", 0)
        exp_10 = v01 + sign * v02
        op = "+" if sign == 1 else "-"
        _eval_equation(
            issues=issues,
            rule_id="KQKD_10_EQ_01_02",
            tier="kqkd",
            ma_ck=ma_ck,
            nam=nam,
            bang="kqkd",
            cot=cot,
            actual=col["10"],
            expected=exp_10,
            ma_so_lien_quan=["01", "02", "10"],
            don_vi_goc=unit,
            so_hang=2,
            expr_desc=f"KQKD 10 = 01 {op} 02 ({conv})",
            strict_dong_tol=strict_dong_tol,
            soft_dong_round_tol=soft_dong_round_tol,
        )

    # 20 = 10 +/- 11
    if "20" in col and "10" in col and "11" in col:
        exp_20 = col["10"] + sign * col["11"]
        op = "+" if sign == 1 else "-"
        _eval_equation(
            issues=issues,
            rule_id="KQKD_20_EQ_10_11",
            tier="kqkd",
            ma_ck=ma_ck,
            nam=nam,
            bang="kqkd",
            cot=cot,
            actual=col["20"],
            expected=exp_20,
            ma_so_lien_quan=["10", "11", "20"],
            don_vi_goc=unit,
            so_hang=2,
            expr_desc=f"KQKD 20 = 10 {op} 11 ({conv})",
            strict_dong_tol=strict_dong_tol,
            soft_dong_round_tol=soft_dong_round_tol,
        )

    # 30 = 20 + 21 (+/- 22) + 24 (+/- 25 +/- 26); tuyệt đối bỏ qua 23
    if "30" in col and "20" in col:
        v20 = col["20"]
        v21 = col.get("21", 0)
        v22 = col.get("22", 0)
        v24 = col.get("24", 0)
        v25 = col.get("25", 0)
        v26 = col.get("26", 0)
        exp_30 = v20 + v21 + sign * v22 + v24 + sign * (v25 + v26)
        expr = (
            "KQKD 30 = 20 + 21 + 22 + 24 + 25 + 26 (chi_phi_am)"
            if sign == 1
            else "KQKD 30 = 20 + (21 - 22) + 24 - (25 + 26) (chi_phi_duong)"
        )
        _eval_equation(
            issues=issues,
            rule_id="KQKD_30_OPERATING_PROFIT",
            tier="kqkd",
            ma_ck=ma_ck,
            nam=nam,
            bang="kqkd",
            cot=cot,
            actual=col["30"],
            expected=exp_30,
            ma_so_lien_quan=["20", "21", "22", "24", "25", "26", "30"],
            don_vi_goc=unit,
            so_hang=6,
            expr_desc=expr,
            strict_dong_tol=strict_dong_tol,
            soft_dong_round_tol=soft_dong_round_tol,
        )

    # 40 = 31 +/- 32
    if "40" in col and ("31" in col or "32" in col):
        exp_40 = col.get("31", 0) + sign * col.get("32", 0)
        op = "+" if sign == 1 else "-"
        _eval_equation(
            issues=issues,
            rule_id="KQKD_40_EQ_31_32",
            tier="kqkd",
            ma_ck=ma_ck,
            nam=nam,
            bang="kqkd",
            cot=cot,
            actual=col["40"],
            expected=exp_40,
            ma_so_lien_quan=["31", "32", "40"],
            don_vi_goc=unit,
            so_hang=2,
            expr_desc=f"KQKD 40 = 31 {op} 32 ({conv})",
            strict_dong_tol=strict_dong_tol,
            soft_dong_round_tol=soft_dong_round_tol,
        )

    # 50 = 30 + 40
    if "50" in col and "30" in col:
        exp_50 = col["30"] + col.get("40", 0)
        _eval_equation(
            issues=issues,
            rule_id="KQKD_50_EQ_30_PLUS_40",
            tier="kqkd",
            ma_ck=ma_ck,
            nam=nam,
            bang="kqkd",
            cot=cot,
            actual=col["50"],
            expected=exp_50,
            ma_so_lien_quan=["30", "40", "50"],
            don_vi_goc=unit,
            so_hang=2,
            expr_desc="KQKD 50 = 30 + 40",
            strict_dong_tol=strict_dong_tol,
            soft_dong_round_tol=soft_dong_round_tol,
        )

    # 60 = 50 + 51 + 52 (EY) hoặc 60 = 50 - 51 - 52 (PwC/KPMG) — GIỮ NGUYÊN DẤU 51, 52
    if "60" in col and "50" in col:
        v51 = col.get("51", 0)
        v52 = col.get("52", 0)
        exp_60 = col["50"] + sign * v51 + sign * v52
        expr = (
            "KQKD 60 = 50 + 51 + 52 (chi_phi_am, giữ dấu 51/52)"
            if sign == 1
            else "KQKD 60 = 50 - 51 - 52 (chi_phi_duong, giữ dấu 51/52)"
        )
        _eval_equation(
            issues=issues,
            rule_id="KQKD_60_EQ_50_51_52",
            tier="kqkd",
            ma_ck=ma_ck,
            nam=nam,
            bang="kqkd",
            cot=cot,
            actual=col["60"],
            expected=exp_60,
            ma_so_lien_quan=["50", "51", "52", "60"],
            don_vi_goc=unit,
            so_hang=3,
            expr_desc=expr,
            strict_dong_tol=strict_dong_tol,
            soft_dong_round_tol=soft_dong_round_tol,
        )

    # 60 = 61 + 62 (chống nhầm Mã 60 với Mã 61)
    if "60" in col and "61" in col:
        exp_60_alloc = col["61"] + col.get("62", 0)
        _eval_equation(
            issues=issues,
            rule_id="KQKD_60_EQ_61_PLUS_62",
            tier="kqkd",
            ma_ck=ma_ck,
            nam=nam,
            bang="kqkd",
            cot=cot,
            actual=col["60"],
            expected=exp_60_alloc,
            ma_so_lien_quan=["60", "61", "62"],
            don_vi_goc=unit,
            so_hang=2,
            expr_desc="KQKD 60 = 61 + 62",
            strict_dong_tol=strict_dong_tol,
            soft_dong_round_tol=soft_dong_round_tol,
        )

    # Kiểm biên chi phí lãi vay: |Mã 23| <= |Mã 22| (vì 23 là chi tiết trong 22, không cộng vào 30)
    if "23" in col and "22" in col:
        _, round_tol = tinh_sai_so_cho_phep(
            unit,
            so_hang=2,
            strict_dong_tol=strict_dong_tol,
            soft_dong_round_tol=soft_dong_round_tol,
        )
        if abs(col["23"]) > abs(col["22"]) + round_tol:
            issues.append(
                RuleIssue(
                    rule_id="KQKD_23_LE_22",
                    tier="kqkd",
                    severity="HARD_FAIL",
                    ma_ck=ma_ck,
                    nam=nam,
                    bang="kqkd",
                    cot=cot,
                    ma_so_lien_quan=["22", "23"],
                    chi_tieu_bi_anh_huong=["chi_phi_lai_vay"],
                    delta_dong=abs(col["23"]) - abs(col["22"]),
                    thong_diep=(
                        f"[{cot}] Chi phí lãi vay (Mã 23 = {col['23']:,}) vượt quá Chi phí tài chính "
                        f"(Mã 22 = {col['22']:,}). Kiểm tra lại trích xuất."
                    ),
                )
            )

    return issues


# ==============================================================================
# Ưu tiên 2B — LCTT gián tiếp (B03-DN/HN)
# ==============================================================================

def kiem_tra_lctt(
    report: dict[str, Any],
    cot: str = "nam_nay",
    strict_dong_tol: int = 0,
    soft_dong_round_tol: int = 2,
) -> list[RuleIssue]:
    """Ưu tiên 2B: Kiểm toàn bộ đẳng thức BCLCTT gián tiếp (mã tùy chọn vắng mặc định = 0)."""
    norm_report = report if "rows_by_code" in next(iter((report.get("tables") or {}).values()), {}) else chuan_hoa_report_extraction(report)
    tbl = norm_report["tables"].get("lctt")
    if not tbl:
        return []
    col = tbl["cols"].get(cot) or {}
    if not col:
        return []

    ma_ck = norm_report["ma_ck"]
    nam = norm_report["nam"]
    unit = tbl["don_vi_goc"]
    issues: list[RuleIssue] = []

    # 08 = sum(01..07)
    if "08" in col and "01" in col:
        exp_08 = sum(col.get(c, 0) for c in LCTT_OPERATING_ADJ_CODES)
        _eval_equation(
            issues=issues,
            rule_id="LCTT_08_EQ_SUM_01_07",
            tier="lctt",
            ma_ck=ma_ck,
            nam=nam,
            bang="lctt",
            cot=cot,
            actual=col["08"],
            expected=exp_08,
            ma_so_lien_quan=list(LCTT_OPERATING_ADJ_CODES) + ["08"],
            don_vi_goc=unit,
            so_hang=len(LCTT_OPERATING_ADJ_CODES),
            expr_desc="LCTT 08 = tổng 01→07",
            strict_dong_tol=strict_dong_tol,
            soft_dong_round_tol=soft_dong_round_tol,
        )

    # 20 = 08 + sum(09..17)
    if "20" in col and "08" in col:
        exp_20 = col["08"] + sum(col.get(c, 0) for c in LCTT_WC_CODES)
        _eval_equation(
            issues=issues,
            rule_id="LCTT_20_EQ_SUM_08_17",
            tier="lctt",
            ma_ck=ma_ck,
            nam=nam,
            bang="lctt",
            cot=cot,
            actual=col["20"],
            expected=exp_20,
            ma_so_lien_quan=["08"] + list(LCTT_WC_CODES) + ["20"],
            don_vi_goc=unit,
            so_hang=1 + len(LCTT_WC_CODES),
            expr_desc="LCTT 20 = 08 + tổng 09→17",
            strict_dong_tol=strict_dong_tol,
            soft_dong_round_tol=soft_dong_round_tol,
        )

    # 50 = 20 + 30 + 40
    if "50" in col and "20" in col:
        exp_50 = col["20"] + col.get("30", 0) + col.get("40", 0)
        _eval_equation(
            issues=issues,
            rule_id="LCTT_50_EQ_20_30_40",
            tier="lctt",
            ma_ck=ma_ck,
            nam=nam,
            bang="lctt",
            cot=cot,
            actual=col["50"],
            expected=exp_50,
            ma_so_lien_quan=["20", "30", "40", "50"],
            don_vi_goc=unit,
            so_hang=3,
            expr_desc="LCTT 50 = 20 + 30 + 40",
            strict_dong_tol=strict_dong_tol,
            soft_dong_round_tol=soft_dong_round_tol,
        )

    # 70 = 50 + 60 + 61
    if "70" in col and "50" in col and "60" in col:
        exp_70 = col["50"] + col["60"] + col.get("61", 0)
        _eval_equation(
            issues=issues,
            rule_id="LCTT_70_EQ_50_60_61",
            tier="lctt",
            ma_ck=ma_ck,
            nam=nam,
            bang="lctt",
            cot=cot,
            actual=col["70"],
            expected=exp_70,
            ma_so_lien_quan=["50", "60", "61", "70"],
            don_vi_goc=unit,
            so_hang=3,
            expr_desc="LCTT 70 = 50 + 60 + 61",
            strict_dong_tol=strict_dong_tol,
            soft_dong_round_tol=soft_dong_round_tol,
        )

    # Kiểm biên CapEx (LCTT 21 <= 0 vì là dòng tiền chi ra)
    if "21" in col and col["21"] > 0:
        issues.append(
            RuleIssue(
                rule_id="LCTT_21_NON_POSITIVE",
                tier="lctt",
                severity="HARD_FAIL",
                ma_ck=ma_ck,
                nam=nam,
                bang="lctt",
                cot=cot,
                ma_so_lien_quan=["21"],
                chi_tieu_bi_anh_huong=["mua_sam_tscd"],
                delta_dong=col["21"],
                thong_diep=(
                    f"[{cot}] Tiền chi mua sắm, xây dựng TSCĐ (LCTT Mã 21) phải <= 0 "
                    f"nhưng đọc được {col['21']:,}. Kiểm tra dấu ngoặc đơn (...)."
                ),
            )
        )

    # Cảnh báo mềm nếu khấu hao (LCTT 02) âm bất thường
    if "02" in col and col["02"] < 0:
        issues.append(
            RuleIssue(
                rule_id="LCTT_02_NON_NEGATIVE",
                tier="lctt",
                severity="SOFT_WARN",
                ma_ck=ma_ck,
                nam=nam,
                bang="lctt",
                cot=cot,
                ma_so_lien_quan=["02"],
                chi_tieu_bi_anh_huong=["khau_hao_tscd"],
                delta_dong=col["02"],
                thong_diep=(
                    f"[{cot}] Khấu hao TSCĐ (LCTT Mã 02) có giá trị âm {col['02']:,}; "
                    "cần rà soát lại ảnh scan."
                ),
            )
        )

    return issues


# ==============================================================================
# Ưu tiên 2C — Đẳng thức Liên báo cáo
# ==============================================================================

def kiem_tra_lien_bao_cao(
    report: dict[str, Any],
    cot: str = "nam_nay",
    strict_dong_tol: int = 0,
    soft_dong_round_tol: int = 2,
) -> list[RuleIssue]:
    """Ưu tiên 2C: LCTT 01 == KQKD 50; LCTT 70 == CĐKT 110 cuối năm; LCTT 60 == CĐKT 110 đầu năm."""
    norm_report = report if "rows_by_code" in next(iter((report.get("tables") or {}).values()), {}) else chuan_hoa_report_extraction(report)
    ma_ck = norm_report["ma_ck"]
    nam = norm_report["nam"]
    issues: list[RuleIssue] = []

    cdkt_tbl = norm_report["tables"].get("cdkt")
    kqkd_tbl = norm_report["tables"].get("kqkd")
    lctt_tbl = norm_report["tables"].get("lctt")
    if not lctt_tbl:
        return issues

    lctt_col = lctt_tbl["cols"].get(cot) or {}
    unit = lctt_tbl["don_vi_goc"]

    # LCTT 01 == KQKD 50 (trên cùng cột)
    if kqkd_tbl:
        kqkd_col = kqkd_tbl["cols"].get(cot) or {}
        if "01" in lctt_col and "50" in kqkd_col:
            _eval_equation(
                issues=issues,
                rule_id="CROSS_STMT_LCTT01_KQKD50",
                tier="lien_bao_cao",
                ma_ck=ma_ck,
                nam=nam,
                bang="lien_bao_cao",
                cot=cot,
                actual=lctt_col["01"],
                expected=kqkd_col["50"],
                ma_so_lien_quan=["lctt:01", "kqkd:50"],
                don_vi_goc=unit,
                so_hang=1,
                expr_desc="LCTT 01 == KQKD 50 (LN kế toán trước thuế)",
                strict_dong_tol=strict_dong_tol,
                soft_dong_round_tol=soft_dong_round_tol,
                chi_tieu_override=["loi_nhuan_sau_thue", "tien_thuan_hdkd"],
            )

    if cdkt_tbl:
        cdkt_curr = cdkt_tbl["cols"].get("nam_nay") or {}
        cdkt_prev = cdkt_tbl["cols"].get("nam_truoc") or {}

        if cot == "nam_nay":
            # LCTT 70 (nam_nay) == CĐKT 110 cuối năm
            if "70" in lctt_col and "110" in cdkt_curr:
                _eval_equation(
                    issues=issues,
                    rule_id="CROSS_STMT_LCTT70_CDKT110_END",
                    tier="lien_bao_cao",
                    ma_ck=ma_ck,
                    nam=nam,
                    bang="lien_bao_cao",
                    cot="nam_nay",
                    actual=lctt_col["70"],
                    expected=cdkt_curr["110"],
                    ma_so_lien_quan=["lctt:70", "cdkt:110"],
                    don_vi_goc=unit,
                    so_hang=1,
                    expr_desc="LCTT 70 == CĐKT 110 (Tiền cuối năm)",
                    strict_dong_tol=strict_dong_tol,
                    soft_dong_round_tol=soft_dong_round_tol,
                    chi_tieu_override=["tien_thuan_hdkd"],
                )
            # LCTT 60 (nam_nay) == CĐKT 110 đầu năm
            if "60" in lctt_col and "110" in cdkt_prev:
                _eval_equation(
                    issues=issues,
                    rule_id="CROSS_STMT_LCTT60_CDKT110_START",
                    tier="lien_bao_cao",
                    ma_ck=ma_ck,
                    nam=nam,
                    bang="lien_bao_cao",
                    cot="nam_nay",
                    actual=lctt_col["60"],
                    expected=cdkt_prev["110"],
                    ma_so_lien_quan=["lctt:60", "cdkt:110"],
                    don_vi_goc=unit,
                    so_hang=1,
                    expr_desc="LCTT 60 == CĐKT 110 đầu năm (Tiền đầu năm)",
                    strict_dong_tol=strict_dong_tol,
                    soft_dong_round_tol=soft_dong_round_tol,
                    chi_tieu_override=["tien_thuan_hdkd"],
                )
        elif cot == "nam_truoc":
            # LCTT 70 (nam_truoc) == CĐKT 110 đầu năm
            if "70" in lctt_col and "110" in cdkt_prev:
                _eval_equation(
                    issues=issues,
                    rule_id="CROSS_STMT_LCTT70_CDKT110_START_PREV",
                    tier="lien_bao_cao",
                    ma_ck=ma_ck,
                    nam=nam,
                    bang="lien_bao_cao",
                    cot="nam_truoc",
                    actual=lctt_col["70"],
                    expected=cdkt_prev["110"],
                    ma_so_lien_quan=["lctt:70", "cdkt:110"],
                    don_vi_goc=unit,
                    so_hang=1,
                    expr_desc="LCTT 70 năm trước == CĐKT 110 đầu năm",
                    strict_dong_tol=strict_dong_tol,
                    soft_dong_round_tol=soft_dong_round_tol,
                    chi_tieu_override=["tien_thuan_hdkd"],
                )

    return issues


# ==============================================================================
# Ưu tiên 3 — CĐKT chi tiết + Lazy drill-down VCSH
# ==============================================================================

def kiem_tra_cdkt_chi_tiet(
    report: dict[str, Any],
    cot: str = "nam_nay",
    strict_dong_tol: int = 0,
    soft_dong_round_tol: int = 2,
) -> list[RuleIssue]:
    """Ưu tiên 3: Kiểm toàn bộ đẳng thức CĐKT chi tiết & VCSH (nếu đã có mã con)."""
    norm_report = report if "rows_by_code" in next(iter((report.get("tables") or {}).values()), {}) else chuan_hoa_report_extraction(report)
    tbl = norm_report["tables"].get("cdkt")
    if not tbl:
        return []
    col = tbl["cols"].get(cot) or {}
    if not col:
        return []

    ma_ck = norm_report["ma_ck"]
    nam = norm_report["nam"]
    unit = tbl["don_vi_goc"]
    has_vcsh_detail = sum(1 for c in CDKT_VCSH_DETAIL_CODES if c in col) >= 2
    issues: list[RuleIssue] = []

    # Chặn thô
    if "270" in col and col["270"] <= 0:
        issues.append(
            RuleIssue(
                rule_id="CDKT_270_POSITIVE",
                tier="cdkt",
                severity="HARD_FAIL",
                ma_ck=ma_ck,
                nam=nam,
                bang="cdkt",
                cot=cot,
                ma_so_lien_quan=["270"],
                chi_tieu_bi_anh_huong=["tong_tai_san"],
                delta_dong=col["270"],
                thong_diep=f"[{cot}] Tổng tài sản (Mã 270) phải > 0 nhưng đọc được {col['270']:,}.",
            )
        )
    if "140" in col and col["140"] < 0:
        issues.append(
            RuleIssue(
                rule_id="CDKT_140_NON_NEGATIVE",
                tier="cdkt",
                severity="HARD_FAIL",
                ma_ck=ma_ck,
                nam=nam,
                bang="cdkt",
                cot=cot,
                ma_so_lien_quan=["140"],
                chi_tieu_bi_anh_huong=["hang_ton_kho"],
                delta_dong=col["140"],
                thong_diep=f"[{cot}] Hàng tồn kho (Mã 140) phải >= 0 nhưng đọc được {col['140']:,}.",
            )
        )

    # Kiểm tính không âm cho các chỉ tiêu CĐKT mở rộng (100, 110, 120, 310, 320, 338)
    for ext_code in ("100", "110", "120", "310", "320", "338"):
        if ext_code in col and col[ext_code] < 0:
            spec_ext = get_line_spec("cdkt", ext_code)
            ten_ext = spec_ext.ten_chuan if spec_ext else f"Mã {ext_code}"
            issues.append(
                RuleIssue(
                    rule_id="CDKT_NON_NEGATIVE_EXTENDED",
                    tier="cdkt",
                    severity="HARD_FAIL",
                    ma_ck=ma_ck,
                    nam=nam,
                    bang="cdkt",
                    cot=cot,
                    ma_so_lien_quan=[ext_code],
                    chi_tieu_bi_anh_huong=_affected_v2("cdkt", [ext_code]),
                    delta_dong=col[ext_code],
                    thong_diep=f"[{cot}] {ten_ext} (Mã {ext_code}) phải >= 0 nhưng đọc được {col[ext_code]:,}.",
                )
            )

    # Kiểm biên cơ cấu nợ vay: 320 <= 310 và 338 <= 330
    _, cdkt_round_tol = tinh_sai_so_cho_phep(
        unit,
        so_hang=2,
        strict_dong_tol=strict_dong_tol,
        soft_dong_round_tol=soft_dong_round_tol,
    )
    if "320" in col and "310" in col and col["320"] > col["310"] + cdkt_round_tol:
        issues.append(
            RuleIssue(
                rule_id="CDKT_320_LE_310",
                tier="cdkt",
                severity="HARD_FAIL",
                ma_ck=ma_ck,
                nam=nam,
                bang="cdkt",
                cot=cot,
                ma_so_lien_quan=["310", "320"],
                chi_tieu_bi_anh_huong=_affected_v2("cdkt", ["310", "320"]),
                delta_dong=col["320"] - col["310"],
                thong_diep=(
                    f"[{cot}] Vay ngắn hạn (Mã 320 = {col['320']:,}) vượt quá Nợ ngắn hạn "
                    f"(Mã 310 = {col['310']:,})."
                ),
            )
        )
    if "338" in col and "330" in col and col["338"] > col["330"] + cdkt_round_tol:
        issues.append(
            RuleIssue(
                rule_id="CDKT_338_LE_330",
                tier="cdkt",
                severity="HARD_FAIL",
                ma_ck=ma_ck,
                nam=nam,
                bang="cdkt",
                cot=cot,
                ma_so_lien_quan=["330", "338"],
                chi_tieu_bi_anh_huong=_affected_v2("cdkt", ["338"]),
                delta_dong=col["338"] - col["330"],
                thong_diep=(
                    f"[{cot}] Vay dài hạn (Mã 338 = {col['338']:,}) vượt quá Nợ dài hạn "
                    f"(Mã 330 = {col['330']:,})."
                ),
            )
        )

    # 270 = 440
    if "270" in col and "440" in col:
        _eval_equation(
            issues=issues,
            rule_id="CDKT_270_EQ_440",
            tier="cdkt",
            ma_ck=ma_ck,
            nam=nam,
            bang="cdkt",
            cot=cot,
            actual=col["270"],
            expected=col["440"],
            ma_so_lien_quan=["270", "440"],
            don_vi_goc=unit,
            so_hang=1,
            expr_desc="CĐKT 270 = 440",
            strict_dong_tol=strict_dong_tol,
            soft_dong_round_tol=soft_dong_round_tol,
            can_doc_sau_vcsh=not has_vcsh_detail,
        )

    # 270 = 100 + 200
    if "270" in col and "100" in col and "200" in col:
        _eval_equation(
            issues=issues,
            rule_id="CDKT_270_EQ_100_PLUS_200",
            tier="cdkt",
            ma_ck=ma_ck,
            nam=nam,
            bang="cdkt",
            cot=cot,
            actual=col["270"],
            expected=col["100"] + col["200"],
            ma_so_lien_quan=["100", "200", "270"],
            don_vi_goc=unit,
            so_hang=2,
            expr_desc="CĐKT 270 = 100 + 200",
            strict_dong_tol=strict_dong_tol,
            soft_dong_round_tol=soft_dong_round_tol,
        )

    # 440 = 300 + 400
    if "440" in col and "300" in col and "400" in col:
        _eval_equation(
            issues=issues,
            rule_id="CDKT_440_EQ_300_PLUS_400",
            tier="cdkt",
            ma_ck=ma_ck,
            nam=nam,
            bang="cdkt",
            cot=cot,
            actual=col["440"],
            expected=col["300"] + col["400"],
            ma_so_lien_quan=["300", "400", "440"],
            don_vi_goc=unit,
            so_hang=2,
            expr_desc="CĐKT 440 = 300 + 400",
            strict_dong_tol=strict_dong_tol,
            soft_dong_round_tol=soft_dong_round_tol,
            can_doc_sau_vcsh=not has_vcsh_detail,
        )

    # Bảo toàn bất biến gốc 270 = 300 + 400
    if "270" in col and "300" in col and "400" in col:
        _eval_equation(
            issues=issues,
            rule_id="CDKT_270_EQ_300_PLUS_400",
            tier="cdkt",
            ma_ck=ma_ck,
            nam=nam,
            bang="cdkt",
            cot=cot,
            actual=col["270"],
            expected=col["300"] + col["400"],
            ma_so_lien_quan=["270", "300", "400"],
            don_vi_goc=unit,
            so_hang=2,
            expr_desc="CĐKT 270 = 300 + 400",
            strict_dong_tol=strict_dong_tol,
            soft_dong_round_tol=soft_dong_round_tol,
            can_doc_sau_vcsh=not has_vcsh_detail,
        )

    # 300 = 310 + 330
    if "300" in col and "310" in col:
        _eval_equation(
            issues=issues,
            rule_id="CDKT_300_EQ_310_PLUS_330",
            tier="cdkt",
            ma_ck=ma_ck,
            nam=nam,
            bang="cdkt",
            cot=cot,
            actual=col["300"],
            expected=col["310"] + col.get("330", 0),
            ma_so_lien_quan=["300", "310", "330"],
            don_vi_goc=unit,
            so_hang=2,
            expr_desc="CĐKT 300 = 310 + 330",
            strict_dong_tol=strict_dong_tol,
            soft_dong_round_tol=soft_dong_round_tol,
        )

    # 400 = 410 + 430
    if "400" in col and "410" in col:
        _eval_equation(
            issues=issues,
            rule_id="CDKT_400_EQ_410_PLUS_430",
            tier="cdkt",
            ma_ck=ma_ck,
            nam=nam,
            bang="cdkt",
            cot=cot,
            actual=col["400"],
            expected=col["410"] + col.get("430", 0),
            ma_so_lien_quan=["400", "410", "430"],
            don_vi_goc=unit,
            so_hang=2,
            expr_desc="CĐKT 400 = 410 + 430",
            strict_dong_tol=strict_dong_tol,
            soft_dong_round_tol=soft_dong_round_tol,
            can_doc_sau_vcsh=not has_vcsh_detail,
        )

    # 100 = 110 + 120 + 130 + 140 + 150
    present_ca = [c for c in CDKT_CURRENT_ASSET_CODES if c in col]
    if "100" in col and len(present_ca) >= 2:
        exp_100 = sum(col.get(c, 0) for c in CDKT_CURRENT_ASSET_CODES)
        _eval_equation(
            issues=issues,
            rule_id="CDKT_100_EQ_SUM_CURRENT",
            tier="cdkt",
            ma_ck=ma_ck,
            nam=nam,
            bang="cdkt",
            cot=cot,
            actual=col["100"],
            expected=exp_100,
            ma_so_lien_quan=["100"] + list(CDKT_CURRENT_ASSET_CODES),
            don_vi_goc=unit,
            so_hang=len(CDKT_CURRENT_ASSET_CODES),
            expr_desc="CĐKT 100 = 110 + 120 + 130 + 140 + 150",
            strict_dong_tol=strict_dong_tol,
            soft_dong_round_tol=soft_dong_round_tol,
        )

    # 140 = 141 + 149 (149 <= 0)
    if "140" in col and "141" in col:
        v149 = col.get("149", 0)
        if "149" in col and v149 > 0:
            issues.append(
                RuleIssue(
                    rule_id="CDKT_149_NON_POSITIVE",
                    tier="cdkt",
                    severity="HARD_FAIL",
                    ma_ck=ma_ck,
                    nam=nam,
                    bang="cdkt",
                    cot=cot,
                    ma_so_lien_quan=["149", "140"],
                    chi_tieu_bi_anh_huong=["hang_ton_kho"],
                    delta_dong=v149,
                    thong_diep=f"[{cot}] Dự phòng giảm giá HTK (Mã 149) phải <= 0 nhưng đọc được {v149:,}.",
                )
            )
        _eval_equation(
            issues=issues,
            rule_id="CDKT_140_EQ_141_PLUS_149",
            tier="cdkt",
            ma_ck=ma_ck,
            nam=nam,
            bang="cdkt",
            cot=cot,
            actual=col["140"],
            expected=col["141"] + v149,
            ma_so_lien_quan=["140", "141", "149"],
            don_vi_goc=unit,
            so_hang=2,
            expr_desc="CĐKT 140 = 141 + 149",
            strict_dong_tol=strict_dong_tol,
            soft_dong_round_tol=soft_dong_round_tol,
        )

    # 110 = 111 + 112
    if "110" in col and "111" in col:
        _eval_equation(
            issues=issues,
            rule_id="CDKT_110_EQ_111_PLUS_112",
            tier="cdkt",
            ma_ck=ma_ck,
            nam=nam,
            bang="cdkt",
            cot=cot,
            actual=col["110"],
            expected=col["111"] + col.get("112", 0),
            ma_so_lien_quan=["110", "111", "112"],
            don_vi_goc=unit,
            so_hang=2,
            expr_desc="CĐKT 110 = 111 + 112",
            strict_dong_tol=strict_dong_tol,
            soft_dong_round_tol=soft_dong_round_tol,
        )

    # 200 = 210 + 220 + 230 + 240 + 250 + 260
    present_nca = [c for c in CDKT_NON_CURRENT_ASSET_CODES if c in col]
    if "200" in col and len(present_nca) >= 2:
        exp_200 = sum(col.get(c, 0) for c in CDKT_NON_CURRENT_ASSET_CODES)
        _eval_equation(
            issues=issues,
            rule_id="CDKT_200_EQ_SUM_NON_CURRENT",
            tier="cdkt",
            ma_ck=ma_ck,
            nam=nam,
            bang="cdkt",
            cot=cot,
            actual=col["200"],
            expected=exp_200,
            ma_so_lien_quan=["200"] + list(CDKT_NON_CURRENT_ASSET_CODES),
            don_vi_goc=unit,
            so_hang=len(CDKT_NON_CURRENT_ASSET_CODES),
            expr_desc="CĐKT 200 = 210 + 220 + 230 + 240 + 250 + 260",
            strict_dong_tol=strict_dong_tol,
            soft_dong_round_tol=soft_dong_round_tol,
        )

    # Khoanh vùng VCSH (chạy tự động khi input đã có các dòng con VCSH)
    if "421" in col and ("421a" in col or "421b" in col):
        _eval_equation(
            issues=issues,
            rule_id="CDKT_421_EQ_421A_PLUS_421B",
            tier="cdkt",
            ma_ck=ma_ck,
            nam=nam,
            bang="cdkt",
            cot=cot,
            actual=col["421"],
            expected=col.get("421a", 0) + col.get("421b", 0),
            ma_so_lien_quan=["421", "421a", "421b"],
            don_vi_goc=unit,
            so_hang=2,
            expr_desc="CĐKT 421 = 421a + 421b",
            strict_dong_tol=strict_dong_tol,
            soft_dong_round_tol=soft_dong_round_tol,
        )

    if "410" in col and has_vcsh_detail:
        # Tuyệt đối KHÔNG cộng 411a, 411b, 421a, 421b (chỉ dùng CDKT_VCSH_DETAIL_CODES)
        exp_410 = sum(col.get(c, 0) for c in CDKT_VCSH_DETAIL_CODES)
        _eval_equation(
            issues=issues,
            rule_id="CDKT_410_EQ_SUM_VCSH_DETAIL",
            tier="cdkt",
            ma_ck=ma_ck,
            nam=nam,
            bang="cdkt",
            cot=cot,
            actual=col["410"],
            expected=exp_410,
            ma_so_lien_quan=["410"] + list(CDKT_VCSH_DETAIL_CODES),
            don_vi_goc=unit,
            so_hang=len(CDKT_VCSH_DETAIL_CODES),
            expr_desc="CĐKT 410 = tổng 411..422 + 429 (không cộng 411a/411b/421a/421b)",
            strict_dong_tol=strict_dong_tol,
            soft_dong_round_tol=soft_dong_round_tol,
            chi_tieu_override=["von_chu_so_huu"],
        )

    return issues


# ==============================================================================
# Ưu tiên 1 — Luật Liên năm (Cross-Year Reconciliation)
# ==============================================================================

def kiem_tra_lien_nam(
    reports_by_year: dict[int, dict[str, Any]],
    ma_ck: str,
    internal_hard_fails_by_year_table: dict[tuple[int, str], int] | None = None,
    strict_dong_tol: int = 0,
    soft_dong_round_tol: int = 2,
) -> list[RuleIssue]:
    """Ưu tiên 1: Đối chiếu liên năm `Report(N).nam_truoc == Report(N-1).nam_nay`.

    - Phát hiện đọc nhầm cột (`CROSS_YEAR_COLUMN_SWAP` -> `HARD_FAIL`).
    - Nếu lệch liên năm nhưng mọi đẳng thức nội bộ của cả hai năm đều khớp:
      gắn `RESTATEMENT_REVIEW` (tuyệt đối KHÔNG tự sửa).
    """
    issues: list[RuleIssue] = []
    years = sorted(reports_by_year.keys())
    fail_map = internal_hard_fails_by_year_table or {}

    for idx in range(1, len(years)):
        y_prev = years[idx - 1]
        y_curr = years[idx]
        if y_curr - y_prev != 1:
            continue
        r_prev = reports_by_year[y_prev]
        r_curr = reports_by_year[y_curr]

        # 1. Phát hiện Column Swap theo từng bảng
        for bang in ALL_TABLES:
            t_prev = r_prev["tables"].get(bang)
            t_curr = r_curr["tables"].get(bang)
            if not t_curr:
                continue
            curr_now = t_curr["cols"].get("nam_nay") or {}
            curr_old = t_curr["cols"].get("nam_truoc") or {}
            prev_now = (t_prev["cols"].get("nam_nay") or {}) if t_prev else {}

            anchor_codes = [c for b, c in CROSS_YEAR_ANCHOR_CODES if b == bang]
            if not anchor_codes:
                anchor_codes = [c for c in ("10", "20", "60", "270", "300", "400") if c in curr_now]

            matched_prev_year = [
                c for c in anchor_codes
                if c in curr_now and c in prev_now and curr_now[c] != 0 and curr_now[c] == prev_now[c]
            ]
            matched_same_report_prev_col = [
                c for c in anchor_codes
                if c in curr_now and c in curr_old and abs(curr_now[c]) >= 1_000_000_000 and curr_now[c] == curr_old[c]
            ]
            if len(matched_prev_year) >= 2 or len(matched_same_report_prev_col) >= 2:
                suspect = sorted(set(matched_prev_year) | set(matched_same_report_prev_col))
                issues.append(
                    RuleIssue(
                        rule_id="CROSS_YEAR_COLUMN_SWAP",
                        tier="lien_nam",
                        severity="HARD_FAIL",
                        ma_ck=ma_ck,
                        nam=y_curr,
                        bang=bang,
                        cot="nam_nay",
                        ma_so_lien_quan=suspect,
                        chi_tieu_bi_anh_huong=_affected_v2(bang, suspect),
                        delta_dong=None,
                        thong_diep=(
                            f"Nghi VLM đọc nhầm cột năm trước ({y_prev}) vào cột năm nay ({y_curr}) "
                            f"trên bảng {bang.upper()}: trùng khớp bất thường tại mã {', '.join(suspect)}."
                        ),
                    )
                )

        # 2. Đối chiếu cột năm trước của BCTC năm N với cột năm nay của BCTC năm N-1
        for bang, code in CROSS_YEAR_ANCHOR_CODES:
            t_prev = r_prev["tables"].get(bang)
            t_curr = r_curr["tables"].get(bang)
            if not t_prev or not t_curr:
                continue
            val_prev_curr = (t_prev["cols"].get("nam_nay") or {}).get(code)
            val_curr_prev = (t_curr["cols"].get("nam_truoc") or {}).get(code)
            if val_prev_curr is None or val_curr_prev is None:
                continue

            delta = int(val_curr_prev) - int(val_prev_curr)
            abs_delta = abs(delta)
            if abs_delta == 0:
                continue
            hard_tol, round_tol = tinh_sai_so_cho_phep(
                t_curr["don_vi_goc"],
                so_hang=1,
                strict_dong_tol=strict_dong_tol,
                soft_dong_round_tol=soft_dong_round_tol,
            )
            if abs_delta <= hard_tol:
                continue

            if abs_delta <= round_tol:
                issues.append(
                    RuleIssue(
                        rule_id="CROSS_YEAR_ROUNDING",
                        tier="lien_nam",
                        severity="PASS_ROUNDING",
                        ma_ck=ma_ck,
                        nam=y_curr,
                        bang=bang,
                        cot="nam_truoc",
                        ma_so_lien_quan=[code],
                        chi_tieu_bi_anh_huong=_affected_v2(bang, [code]),
                        delta_dong=delta,
                        thong_diep=(
                            f"Lệch làm tròn nhỏ liên năm tại {bang.upper()} {code}: "
                            f"BCTC {y_curr} cột năm trước ({val_curr_prev:,}) vs BCTC {y_prev} cột năm nay ({val_prev_curr:,})."
                        ),
                    )
                )
                continue

            has_internal_err = (
                fail_map.get((y_curr, bang), 0) > 0
                or fail_map.get((y_prev, bang), 0) > 0
            )
            if has_internal_err:
                issues.append(
                    RuleIssue(
                        rule_id="CROSS_YEAR_MISMATCH_WITH_INTERNAL_ERR",
                        tier="lien_nam",
                        severity="HARD_FAIL",
                        ma_ck=ma_ck,
                        nam=y_curr,
                        bang=bang,
                        cot="nam_truoc",
                        ma_so_lien_quan=[code],
                        chi_tieu_bi_anh_huong=_affected_v2(bang, [code]),
                        delta_dong=delta,
                        thong_diep=(
                            f"Lệch liên năm kèm lỗi nội bộ tại {bang.upper()} {code}: "
                            f"BCTC {y_curr} cột năm trước ({val_curr_prev:,}) != BCTC {y_prev} cột năm nay ({val_prev_curr:,}); "
                            f"delta = {delta:+,} đồng."
                        ),
                    )
                )
            else:
                issues.append(
                    RuleIssue(
                        rule_id="CROSS_YEAR_RESTATEMENT",
                        tier="lien_nam",
                        severity="RESTATEMENT_REVIEW",
                        ma_ck=ma_ck,
                        nam=y_curr,
                        bang=bang,
                        cot="nam_truoc",
                        ma_so_lien_quan=[code],
                        chi_tieu_bi_anh_huong=_affected_v2(bang, [code]),
                        delta_dong=delta,
                        thong_diep=(
                            f"Cần kiểm tra trình bày lại số cũ (không tự sửa) tại {bang.upper()} {code}: "
                            f"BCTC {y_curr} cột năm trước ({val_curr_prev:,}) != BCTC {y_prev} cột năm nay ({val_prev_curr:,}); "
                            f"delta = {delta:+,} đồng. Mọi đẳng thức nội bộ của cả hai năm đều khớp."
                        ),
                    )
                )
    return issues


# ==============================================================================
# Ưu tiên 4 — Cảnh báo mềm (`SOFT_WARN` — chỉ gắn cờ cho người xem lại)
# ==============================================================================

def kiem_tra_canh_bao_mem(
    reports_by_year: dict[int, dict[str, Any]],
    ma_ck: str,
    yoy_spike_ratio: float = 10.0,
    gross_margin_jump_dpt: float = 8.0,
    inv_lctt_rel_threshold: float = 0.35,
    inv_lctt_min_share_of_inv: float = 0.05,
) -> list[RuleIssue]:
    """Ưu tiên 4: Chỉ gắn cờ `SOFT_WARN`, không bao giờ chặn `hop_le`."""
    issues: list[RuleIssue] = []
    years = sorted(reports_by_year.keys())

    # 1. Kiểm biên lãi gộp trong từng năm & biến động đột ngột
    gross_margins: dict[int, float] = {}
    for y in years:
        core = trich_core_v2_metrics(reports_by_year[y])
        dtt = (core.get("doanh_thu_thuan") or {}).get("gia_tri_dong")
        lng = (core.get("loi_nhuan_gop") or {}).get("gia_tri_dong")
        if dtt is not None and dtt > 0 and lng is not None:
            gm = lng / dtt * 100.0
            gross_margins[y] = gm
            if gm < 0.0 or gm > 100.0:
                issues.append(
                    RuleIssue(
                        rule_id="SOFT_GROSS_MARGIN_OUT_OF_RANGE",
                        tier="canh_bao_mem",
                        severity="SOFT_WARN",
                        ma_ck=ma_ck,
                        nam=y,
                        bang="kqkd",
                        cot="nam_nay",
                        ma_so_lien_quan=["10", "20"],
                        chi_tieu_bi_anh_huong=["doanh_thu_thuan", "loi_nhuan_gop"],
                        delta_dong=None,
                        thong_diep=f"Biên lãi gộp năm {y} bất thường ({gm:.2f}%), ngoài khoảng [0%, 100%].",
                    )
                )

    for idx in range(1, len(years)):
        y_prev = years[idx - 1]
        y_curr = years[idx]
        if y_curr - y_prev != 1:
            continue
        core_prev = trich_core_v2_metrics(reports_by_year[y_prev])
        core_curr = trich_core_v2_metrics(reports_by_year[y_curr])

        # 2. Chỉ tiêu tăng/giảm >= 10x hoặc <= 0.1x so với năm trước
        for ma_ct in sorted(set(core_prev.keys()) & set(core_curr.keys())):
            v_prev = core_prev[ma_ct]["gia_tri_dong"]
            v_curr = core_curr[ma_ct]["gia_tri_dong"]
            if v_prev == 0 or v_curr == 0:
                continue
            ratio = abs(v_curr) / abs(v_prev)
            if ratio >= yoy_spike_ratio or ratio <= (1.0 / yoy_spike_ratio):
                bang, code = CORE_V2_REVERSE[ma_ct]
                issues.append(
                    RuleIssue(
                        rule_id="SOFT_YOY_ANOMALY",
                        tier="canh_bao_mem",
                        severity="SOFT_WARN",
                        ma_ck=ma_ck,
                        nam=y_curr,
                        bang=bang,
                        cot="nam_nay",
                        ma_so_lien_quan=[code],
                        chi_tieu_bi_anh_huong=[ma_ct],
                        delta_dong=int(v_curr) - int(v_prev),
                        thong_diep=(
                            f"Biến động YoY bất thường tại {ma_ct} ({y_prev}→{y_curr}): "
                            f"{v_prev:,} → {v_curr:,} (tỷ lệ độ lớn {ratio:.2f}×)."
                        ),
                    )
                )

        # 3. Biên lãi gộp đổi đột ngột (>= 8.0 đpt)
        if y_prev in gross_margins and y_curr in gross_margins:
            diff_dpt = gross_margins[y_curr] - gross_margins[y_prev]
            if abs(diff_dpt) >= gross_margin_jump_dpt:
                issues.append(
                    RuleIssue(
                        rule_id="SOFT_GROSS_MARGIN_JUMP",
                        tier="canh_bao_mem",
                        severity="SOFT_WARN",
                        ma_ck=ma_ck,
                        nam=y_curr,
                        bang="kqkd",
                        cot="nam_nay",
                        ma_so_lien_quan=["10", "20"],
                        chi_tieu_bi_anh_huong=["doanh_thu_thuan", "loi_nhuan_gop"],
                        delta_dong=None,
                        thong_diep=(
                            f"Biên lãi gộp đổi đột ngột ({y_prev}→{y_curr}): "
                            f"{gross_margins[y_prev]:.2f}% → {gross_margins[y_curr]:.2f}% ({diff_dpt:+.2f} đpt)."
                        ),
                    )
                )

    # 4. Biến động HTK trên CĐKT lệch xa -LCTT_10
    for idx, y in enumerate(years):
        r = reports_by_year[y]
        cdkt_tbl = r["tables"].get("cdkt")
        lctt_tbl = r["tables"].get("lctt")
        if not cdkt_tbl or not lctt_tbl:
            continue
        htk_curr = (cdkt_tbl["cols"].get("nam_nay") or {}).get("140")
        htk_prev = (cdkt_tbl["cols"].get("nam_truoc") or {}).get("140")
        if htk_prev is None and idx > 0 and (y - years[idx - 1] == 1):
            prev_cdkt = reports_by_year[years[idx - 1]]["tables"].get("cdkt")
            if prev_cdkt:
                htk_prev = (prev_cdkt["cols"].get("nam_nay") or {}).get("140")
        lctt_10 = (lctt_tbl["cols"].get("nam_nay") or {}).get("10")
        if htk_curr is None or htk_prev is None or lctt_10 is None:
            continue

        delta_htk = int(htk_curr) - int(htk_prev)
        implied_delta_htk = -int(lctt_10)
        denom = max(abs(delta_htk), abs(implied_delta_htk))
        if denom == 0:
            continue
        gap = abs(delta_htk - implied_delta_htk)
        rel_gap = gap / denom
        if rel_gap > inv_lctt_rel_threshold and gap > inv_lctt_min_share_of_inv * max(abs(htk_curr), 1):
            issues.append(
                RuleIssue(
                    rule_id="SOFT_INVENTORY_LCTT_DIVERGENCE",
                    tier="canh_bao_mem",
                    severity="SOFT_WARN",
                    ma_ck=ma_ck,
                    nam=y,
                    bang="lien_bao_cao",
                    cot="nam_nay",
                    ma_so_lien_quan=["cdkt:140", "lctt:10"],
                    chi_tieu_bi_anh_huong=["hang_ton_kho"],
                    delta_dong=delta_htk - implied_delta_htk,
                    thong_diep=(
                        f"Biến động HTK trên CĐKT ({delta_htk:+,}) lệch xa -LCTT_10 ({implied_delta_htk:+,}) "
                        f"năm {y}: chênh {gap:,} đồng ({rel_gap * 100:.1f}%). Hai số không nhất thiết bằng nhau, cần người xem lại."
                    ),
                )
            )

    return issues


# ==============================================================================
# Hàm điều phối tổng hợp cho 1 báo cáo & toàn bộ batch nhiều năm
# ==============================================================================

def _build_audit_response(
    issues: list[RuleIssue],
    core_metrics: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    hard_fails = [i.to_dict() for i in issues if i.severity == "HARD_FAIL"]
    restatement_flags = [i.to_dict() for i in issues if i.severity == "RESTATEMENT_REVIEW"]
    soft_warnings = [i.to_dict() for i in issues if i.severity == "SOFT_WARN"]
    rounding_notes = [i.to_dict() for i in issues if i.severity == "PASS_ROUNDING"]

    can_doc_sau_vcsh = any(i.severity == "HARD_FAIL" and i.can_doc_sau_vcsh for i in issues)

    # Xác định đúng các bảng cần Targeted Re-prompt
    reprompt_tables: set[str] = set()
    for i in issues:
        if i.severity != "HARD_FAIL":
            continue
        if i.bang in ALL_TABLES:
            reprompt_tables.add(i.bang)
        elif i.bang == "lien_bao_cao":
            for code in i.ma_so_lien_quan:
                if ":" in code:
                    b = code.split(":", 1)[0]
                    if b in ALL_TABLES:
                        reprompt_tables.add(b)
            if not i.ma_so_lien_quan:
                reprompt_tables.update(ALL_TABLES)
        elif i.bang == "lien_nam":
            reprompt_tables.update(ALL_TABLES)

    summary_by_tier: dict[str, dict[str, int]] = {}
    for tier in ALL_TIERS:
        tier_issues = [i for i in issues if i.tier == tier]
        summary_by_tier[tier] = {
            "hard_fail": sum(1 for i in tier_issues if i.severity == "HARD_FAIL"),
            "restatement_review": sum(1 for i in tier_issues if i.severity == "RESTATEMENT_REVIEW"),
            "soft_warn": sum(1 for i in tier_issues if i.severity == "SOFT_WARN"),
            "pass_rounding": sum(1 for i in tier_issues if i.severity == "PASS_ROUNDING"),
        }

    return {
        "hop_le": len(hard_fails) == 0,
        "can_duyet_tay": bool(hard_fails or restatement_flags or soft_warnings),
        "hard_fails": hard_fails,
        "restatement_flags": restatement_flags,
        "soft_warnings": soft_warnings,
        "rounding_notes": rounding_notes,
        "can_doc_sau_vcsh": can_doc_sau_vcsh,
        "bang_can_reprompt": sorted(reprompt_tables),
        "summary_by_tier": summary_by_tier,
        "core_metrics": core_metrics,
        "all_issues": [i.to_dict() for i in issues],
    }


def kiem_dinh_mot_bao_cao(
    report: dict[str, Any],
    *,
    kiem_tra_cot_nam_truoc: bool = True,
    strict_dong_tol: int = 0,
    soft_dong_round_tol: int = 2,
) -> dict[str, Any]:
    """Chạy kiểm định Tầng 0 + Ưu tiên 2 (KQKD, LCTT, Liên báo cáo) + Ưu tiên 3 (CĐKT chi tiết)."""
    norm_report = chuan_hoa_report_extraction(report)
    issues: list[RuleIssue] = []
    issues.extend(kiem_tra_dau_vao(norm_report))

    cots = ("nam_nay", "nam_truoc") if kiem_tra_cot_nam_truoc else ("nam_nay",)
    for cot in cots:
        issues.extend(
            kiem_tra_kqkd(
                norm_report,
                cot=cot,
                strict_dong_tol=strict_dong_tol,
                soft_dong_round_tol=soft_dong_round_tol,
            )
        )
        issues.extend(
            kiem_tra_lctt(
                norm_report,
                cot=cot,
                strict_dong_tol=strict_dong_tol,
                soft_dong_round_tol=soft_dong_round_tol,
            )
        )
        issues.extend(
            kiem_tra_lien_bao_cao(
                norm_report,
                cot=cot,
                strict_dong_tol=strict_dong_tol,
                soft_dong_round_tol=soft_dong_round_tol,
            )
        )
        issues.extend(
            kiem_tra_cdkt_chi_tiet(
                norm_report,
                cot=cot,
                strict_dong_tol=strict_dong_tol,
                soft_dong_round_tol=soft_dong_round_tol,
            )
        )

    core = trich_core_v2_metrics(norm_report)
    return _build_audit_response(issues, core)


def kiem_dinh_bo_bctc(
    reports: list[dict[str, Any]],
    *,
    kiem_tra_cot_nam_truoc: bool = True,
    strict_dong_tol: int = 0,
    soft_dong_round_tol: int = 2,
) -> dict[str, Any]:
    """Chạy đủ 5 tầng kiểm định (gồm cả Liên năm & Cảnh báo mềm) cho nhiều mã / nhiều năm."""
    by_ticker_year: dict[str, dict[int, dict[str, Any]]] = {}
    all_issues: list[RuleIssue] = []
    per_report: dict[str, dict[str, Any]] = {}
    fail_map: dict[tuple[str, int, str], int] = {}

    for raw in reports:
        norm = chuan_hoa_report_extraction(raw)
        ma_ck = norm["ma_ck"]
        nam = norm["nam"]
        by_ticker_year.setdefault(ma_ck, {})[nam] = norm

        single = kiem_dinh_mot_bao_cao(
            raw,
            kiem_tra_cot_nam_truoc=kiem_tra_cot_nam_truoc,
            strict_dong_tol=strict_dong_tol,
            soft_dong_round_tol=soft_dong_round_tol,
        )
        key = f"{ma_ck}_{nam}"
        per_report[key] = single
        for d in single["all_issues"]:
            issue = RuleIssue(**d)
            all_issues.append(issue)
            if issue.severity == "HARD_FAIL" and issue.bang in ALL_TABLES:
                fail_map[(ma_ck, nam, issue.bang)] = fail_map.get((ma_ck, nam, issue.bang), 0) + 1

    # Chạy Ưu tiên 1 (Liên năm) và Ưu tiên 4 (Cảnh báo mềm) theo từng mã chứng khoán
    for ma_ck, year_map in sorted(by_ticker_year.items()):
        ticker_fail_map = {
            (y, b): cnt for (mk, y, b), cnt in fail_map.items() if mk == ma_ck
        }
        cross_year_issues = kiem_tra_lien_nam(
            year_map,
            ma_ck=ma_ck,
            internal_hard_fails_by_year_table=ticker_fail_map,
            strict_dong_tol=strict_dong_tol,
            soft_dong_round_tol=soft_dong_round_tol,
        )
        soft_issues = kiem_tra_canh_bao_mem(year_map, ma_ck=ma_ck)
        all_issues.extend(cross_year_issues)
        all_issues.extend(soft_issues)

    # Cập nhật tổng thể
    agg = _build_audit_response(all_issues, {})
    agg["per_report"] = per_report
    return agg


# ==============================================================================
# Thí nghiệm Tiêm lỗi Có kiểm soát (Synthetic Fault Injection — Offline Benchmark)
# ==============================================================================

def _make_clean_2year_synthetic_reports() -> tuple[dict[str, Any], dict[str, Any]]:
    """Tạo cặp BCTC 2024–2025 chuẩn EY hoàn chỉnh (khớp 100% cả 5 tầng)."""
    r2024 = {
        "ma_ck": "DEMO",
        "nam": 2024,
        "tables": {
            "cdkt": {
                "metadata": {
                    "ten_bang": "BẢNG CÂN ĐỐI KẾ TOÁN HỢP NHẤT",
                    "mau_so_bieu": "B01-DN/HN",
                    "don_vi_goc": "dong",
                    "tieu_de_cot_nam_nay": "Số cuối năm",
                    "tieu_de_cot_nam_truoc": "Số đầu năm",
                    "trang_pdf": [7, 8],
                },
                "rows": [
                    {"ma_so": "100", "ten_dong_goc": "Tài sản ngắn hạn", "nam_nay_text": "800.000.000.000", "nam_nay_so": 800_000_000_000, "nam_truoc_text": "700.000.000.000", "nam_truoc_so": 700_000_000_000},
                    {"ma_so": "110", "ten_dong_goc": "Tiền và các khoản tương đương tiền", "nam_nay_text": "100.000.000.000", "nam_nay_so": 100_000_000_000, "nam_truoc_text": "80.000.000.000", "nam_truoc_so": 80_000_000_000},
                    {"ma_so": "111", "ten_dong_goc": "Tiền", "nam_nay_text": "60.000.000.000", "nam_nay_so": 60_000_000_000, "nam_truoc_text": "50.000.000.000", "nam_truoc_so": 50_000_000_000},
                    {"ma_so": "112", "ten_dong_goc": "Các khoản tương đương tiền", "nam_nay_text": "40.000.000.000", "nam_nay_so": 40_000_000_000, "nam_truoc_text": "30.000.000.000", "nam_truoc_so": 30_000_000_000},
                    {"ma_so": "120", "ten_dong_goc": "Đầu tư tài chính ngắn hạn", "nam_nay_text": "150.000.000.000", "nam_nay_so": 150_000_000_000, "nam_truoc_text": "120.000.000.000", "nam_truoc_so": 120_000_000_000},
                    {"ma_so": "130", "ten_dong_goc": "Các khoản phải thu ngắn hạn", "nam_nay_text": "200.000.000.000", "nam_nay_so": 200_000_000_000, "nam_truoc_text": "180.000.000.000", "nam_truoc_so": 180_000_000_000},
                    {"ma_so": "140", "ten_dong_goc": "Hàng tồn kho", "nam_nay_text": "300.000.000.000", "nam_nay_so": 300_000_000_000, "nam_truoc_text": "270.000.000.000", "nam_truoc_so": 270_000_000_000},
                    {"ma_so": "141", "ten_dong_goc": "Hàng tồn kho", "nam_nay_text": "310.000.000.000", "nam_nay_so": 310_000_000_000, "nam_truoc_text": "280.000.000.000", "nam_truoc_so": 280_000_000_000},
                    {"ma_so": "149", "ten_dong_goc": "Dự phòng giảm giá hàng tồn kho", "nam_nay_text": "(10.000.000.000)", "nam_nay_so": -10_000_000_000, "nam_truoc_text": "(10.000.000.000)", "nam_truoc_so": -10_000_000_000},
                    {"ma_so": "150", "ten_dong_goc": "Tài sản ngắn hạn khác", "nam_nay_text": "50.000.000.000", "nam_nay_so": 50_000_000_000, "nam_truoc_text": "50.000.000.000", "nam_truoc_so": 50_000_000_000},
                    {"ma_so": "200", "ten_dong_goc": "Tài sản dài hạn", "nam_nay_text": "200.000.000.000", "nam_nay_so": 200_000_000_000, "nam_truoc_text": "200.000.000.000", "nam_truoc_so": 200_000_000_000},
                    {"ma_so": "210", "ten_dong_goc": "Phải thu dài hạn", "nam_nay_text": "20.000.000.000", "nam_nay_so": 20_000_000_000, "nam_truoc_text": "20.000.000.000", "nam_truoc_so": 20_000_000_000},
                    {"ma_so": "220", "ten_dong_goc": "Tài sản cố định", "nam_nay_text": "180.000.000.000", "nam_nay_so": 180_000_000_000, "nam_truoc_text": "180.000.000.000", "nam_truoc_so": 180_000_000_000},
                    {"ma_so": "270", "ten_dong_goc": "TỔNG CỘNG TÀI SẢN", "nam_nay_text": "1.000.000.000.000", "nam_nay_so": 1_000_000_000_000, "nam_truoc_text": "900.000.000.000", "nam_truoc_so": 900_000_000_000},
                    {"ma_so": "300", "ten_dong_goc": "NỢ PHẢI TRẢ", "nam_nay_text": "600.000.000.000", "nam_nay_so": 600_000_000_000, "nam_truoc_text": "550.000.000.000", "nam_truoc_so": 550_000_000_000},
                    {"ma_so": "310", "ten_dong_goc": "Nợ ngắn hạn", "nam_nay_text": "500.000.000.000", "nam_nay_so": 500_000_000_000, "nam_truoc_text": "450.000.000.000", "nam_truoc_so": 450_000_000_000},
                    {"ma_so": "320", "ten_dong_goc": "Vay và nợ thuê tài chính ngắn hạn", "nam_nay_text": "200.000.000.000", "nam_nay_so": 200_000_000_000, "nam_truoc_text": "180.000.000.000", "nam_truoc_so": 180_000_000_000},
                    {"ma_so": "330", "ten_dong_goc": "Nợ dài hạn", "nam_nay_text": "100.000.000.000", "nam_nay_so": 100_000_000_000, "nam_truoc_text": "100.000.000.000", "nam_truoc_so": 100_000_000_000},
                    {"ma_so": "338", "ten_dong_goc": "Vay và nợ thuê tài chính dài hạn", "nam_nay_text": "50.000.000.000", "nam_nay_so": 50_000_000_000, "nam_truoc_text": "50.000.000.000", "nam_truoc_so": 50_000_000_000},
                    {"ma_so": "400", "ten_dong_goc": "VỐN CHỦ SỞ HỮU", "nam_nay_text": "400.000.000.000", "nam_nay_so": 400_000_000_000, "nam_truoc_text": "350.000.000.000", "nam_truoc_so": 350_000_000_000},
                    {"ma_so": "410", "ten_dong_goc": "Vốn chủ sở hữu", "nam_nay_text": "400.000.000.000", "nam_nay_so": 400_000_000_000, "nam_truoc_text": "350.000.000.000", "nam_truoc_so": 350_000_000_000},
                    {"ma_so": "440", "ten_dong_goc": "TỔNG CỘNG NGUỒN VỐN", "nam_nay_text": "1.000.000.000.000", "nam_nay_so": 1_000_000_000_000, "nam_truoc_text": "900.000.000.000", "nam_truoc_so": 900_000_000_000},
                ],
            },
            "kqkd": {
                "metadata": {
                    "ten_bang": "BÁO CÁO KẾT QUẢ HOẠT ĐỘNG KINH DOANH HỢP NHẤT",
                    "mau_so_bieu": "B02-DN/HN",
                    "don_vi_goc": "dong",
                    "tieu_de_cot_nam_nay": "Năm nay",
                    "tieu_de_cot_nam_truoc": "Năm trước",
                    "trang_pdf": [9],
                },
                "rows": [
                    {"ma_so": "01", "ten_dong_goc": "Doanh thu bán hàng và cung cấp dịch vụ", "nam_nay_text": "2.050.000.000.000", "nam_nay_so": 2_050_000_000_000},
                    {"ma_so": "02", "ten_dong_goc": "Các khoản giảm trừ doanh thu", "nam_nay_text": "(50.000.000.000)", "nam_nay_so": -50_000_000_000},
                    {"ma_so": "10", "ten_dong_goc": "Doanh thu thuần về bán hàng và cung cấp dịch vụ", "nam_nay_text": "2.000.000.000.000", "nam_nay_so": 2_000_000_000_000},
                    {"ma_so": "11", "ten_dong_goc": "Giá vốn hàng bán và dịch vụ cung cấp", "nam_nay_text": "(1.600.000.000.000)", "nam_nay_so": -1_600_000_000_000},
                    {"ma_so": "20", "ten_dong_goc": "Lợi nhuận gộp về bán hàng và cung cấp dịch vụ", "nam_nay_text": "400.000.000.000", "nam_nay_so": 400_000_000_000},
                    {"ma_so": "21", "ten_dong_goc": "Doanh thu hoạt động tài chính", "nam_nay_text": "20.000.000.000", "nam_nay_so": 20_000_000_000},
                    {"ma_so": "22", "ten_dong_goc": "Chi phí tài chính", "nam_nay_text": "(10.000.000.000)", "nam_nay_so": -10_000_000_000},
                    {"ma_so": "23", "ten_dong_goc": "Trong đó: Chi phí lãi vay", "nam_nay_text": "(8.000.000.000)", "nam_nay_so": -8_000_000_000},
                    {"ma_so": "25", "ten_dong_goc": "Chi phí bán hàng", "nam_nay_text": "(200.000.000.000)", "nam_nay_so": -200_000_000_000},
                    {"ma_so": "26", "ten_dong_goc": "Chi phí quản lý doanh nghiệp", "nam_nay_text": "(60.000.000.000)", "nam_nay_so": -60_000_000_000},
                    {"ma_so": "30", "ten_dong_goc": "Lợi nhuận thuần từ hoạt động kinh doanh", "nam_nay_text": "150.000.000.000", "nam_nay_so": 150_000_000_000},
                    {"ma_so": "50", "ten_dong_goc": "Tổng lợi nhuận kế toán trước thuế", "nam_nay_text": "150.000.000.000", "nam_nay_so": 150_000_000_000},
                    {"ma_so": "51", "ten_dong_goc": "Chi phí thuế TNDN hiện hành", "nam_nay_text": "(30.000.000.000)", "nam_nay_so": -30_000_000_000},
                    {"ma_so": "52", "ten_dong_goc": "Thu nhập thuế TNDN hoãn lại", "nam_nay_text": "5.000.000.000", "nam_nay_so": 5_000_000_000},
                    {"ma_so": "60", "ten_dong_goc": "Lợi nhuận sau thuế TNDN", "nam_nay_text": "125.000.000.000", "nam_nay_so": 125_000_000_000},
                    {"ma_so": "61", "ten_dong_goc": "Lợi nhuận sau thuế của cổ đông công ty mẹ", "nam_nay_text": "120.000.000.000", "nam_nay_so": 120_000_000_000},
                    {"ma_so": "62", "ten_dong_goc": "Lợi nhuận sau thuế của cổ đông không kiểm soát", "nam_nay_text": "5.000.000.000", "nam_nay_so": 5_000_000_000},
                ],
            },
            "lctt": {
                "metadata": {
                    "ten_bang": "BÁO CÁO LƯU CHUYỂN TIỀN TỆ HỢP NHẤT",
                    "mau_so_bieu": "B03-DN/HN",
                    "don_vi_goc": "dong",
                    "tieu_de_cot_nam_nay": "Năm nay",
                    "tieu_de_cot_nam_truoc": "Năm trước",
                    "trang_pdf": [10, 11],
                },
                "rows": [
                    {"ma_so": "01", "ten_dong_goc": "Lợi nhuận kế toán trước thuế", "nam_nay_text": "150.000.000.000", "nam_nay_so": 150_000_000_000},
                    {"ma_so": "02", "ten_dong_goc": "Khấu hao TSCĐ", "nam_nay_text": "20.000.000.000", "nam_nay_so": 20_000_000_000},
                    {"ma_so": "08", "ten_dong_goc": "Lợi nhuận từ HĐKD trước thay đổi vốn lưu động", "nam_nay_text": "170.000.000.000", "nam_nay_so": 170_000_000_000},
                    {"ma_so": "10", "ten_dong_goc": "Tăng hàng tồn kho", "nam_nay_text": "(30.000.000.000)", "nam_nay_so": -30_000_000_000},
                    {"ma_so": "20", "ten_dong_goc": "Lưu chuyển tiền thuần từ hoạt động kinh doanh", "nam_nay_text": "140.000.000.000", "nam_nay_so": 140_000_000_000},
                    {"ma_so": "21", "ten_dong_goc": "Tiền chi để mua sắm, xây dựng TSCĐ", "nam_nay_text": "(50.000.000.000)", "nam_nay_so": -50_000_000_000},
                    {"ma_so": "30", "ten_dong_goc": "Lưu chuyển tiền thuần sử dụng vào hoạt động đầu tư", "nam_nay_text": "(80.000.000.000)", "nam_nay_so": -80_000_000_000},
                    {"ma_so": "40", "ten_dong_goc": "Lưu chuyển tiền thuần từ hoạt động tài chính", "nam_nay_text": "(40.000.000.000)", "nam_nay_so": -40_000_000_000},
                    {"ma_so": "50", "ten_dong_goc": "Lưu chuyển tiền thuần trong năm", "nam_nay_text": "20.000.000.000", "nam_nay_so": 20_000_000_000},
                    {"ma_so": "60", "ten_dong_goc": "Tiền và tương đương tiền đầu năm", "nam_nay_text": "80.000.000.000", "nam_nay_so": 80_000_000_000},
                    {"ma_so": "70", "ten_dong_goc": "Tiền và tương đương tiền cuối năm", "nam_nay_text": "100.000.000.000", "nam_nay_so": 100_000_000_000},
                ],
            },
        },
    }

    r2025 = {
        "ma_ck": "DEMO",
        "nam": 2025,
        "tables": {
            "cdkt": {
                "metadata": {
                    "ten_bang": "BẢNG CÂN ĐỐI KẾ TOÁN HỢP NHẤT",
                    "mau_so_bieu": "B01-DN/HN",
                    "don_vi_goc": "dong",
                    "tieu_de_cot_nam_nay": "Số cuối năm",
                    "tieu_de_cot_nam_truoc": "Số đầu năm",
                    "trang_pdf": [7, 8],
                },
                "rows": [
                    {"ma_so": "100", "ten_dong_goc": "Tài sản ngắn hạn", "nam_nay_text": "920.000.000.000", "nam_nay_so": 920_000_000_000, "nam_truoc_text": "800.000.000.000", "nam_truoc_so": 800_000_000_000},
                    {"ma_so": "110", "ten_dong_goc": "Tiền và các khoản tương đương tiền", "nam_nay_text": "150.000.000.000", "nam_nay_so": 150_000_000_000, "nam_truoc_text": "100.000.000.000", "nam_truoc_so": 100_000_000_000},
                    {"ma_so": "111", "ten_dong_goc": "Tiền", "nam_nay_text": "90.000.000.000", "nam_nay_so": 90_000_000_000, "nam_truoc_text": "60.000.000.000", "nam_truoc_so": 60_000_000_000},
                    {"ma_so": "112", "ten_dong_goc": "Các khoản tương đương tiền", "nam_nay_text": "60.000.000.000", "nam_nay_so": 60_000_000_000, "nam_truoc_text": "40.000.000.000", "nam_truoc_so": 40_000_000_000},
                    {"ma_so": "120", "ten_dong_goc": "Đầu tư tài chính ngắn hạn", "nam_nay_text": "170.000.000.000", "nam_nay_so": 170_000_000_000, "nam_truoc_text": "150.000.000.000", "nam_truoc_so": 150_000_000_000},
                    {"ma_so": "130", "ten_dong_goc": "Các khoản phải thu ngắn hạn", "nam_nay_text": "200.000.000.000", "nam_nay_so": 200_000_000_000, "nam_truoc_text": "200.000.000.000", "nam_truoc_so": 200_000_000_000},
                    {"ma_so": "140", "ten_dong_goc": "Hàng tồn kho", "nam_nay_text": "350.000.000.000", "nam_nay_so": 350_000_000_000, "nam_truoc_text": "300.000.000.000", "nam_truoc_so": 300_000_000_000},
                    {"ma_so": "141", "ten_dong_goc": "Hàng tồn kho", "nam_nay_text": "362.000.000.000", "nam_nay_so": 362_000_000_000, "nam_truoc_text": "310.000.000.000", "nam_truoc_so": 310_000_000_000},
                    {"ma_so": "149", "ten_dong_goc": "Dự phòng giảm giá hàng tồn kho", "nam_nay_text": "(12.000.000.000)", "nam_nay_so": -12_000_000_000, "nam_truoc_text": "(10.000.000.000)", "nam_truoc_so": -10_000_000_000},
                    {"ma_so": "150", "ten_dong_goc": "Tài sản ngắn hạn khác", "nam_nay_text": "50.000.000.000", "nam_nay_so": 50_000_000_000, "nam_truoc_text": "50.000.000.000", "nam_truoc_so": 50_000_000_000},
                    {"ma_so": "200", "ten_dong_goc": "Tài sản dài hạn", "nam_nay_text": "280.000.000.000", "nam_nay_so": 280_000_000_000, "nam_truoc_text": "200.000.000.000", "nam_truoc_so": 200_000_000_000},
                    {"ma_so": "210", "ten_dong_goc": "Phải thu dài hạn", "nam_nay_text": "30.000.000.000", "nam_nay_so": 30_000_000_000, "nam_truoc_text": "20.000.000.000", "nam_truoc_so": 20_000_000_000},
                    {"ma_so": "220", "ten_dong_goc": "Tài sản cố định", "nam_nay_text": "250.000.000.000", "nam_nay_so": 250_000_000_000, "nam_truoc_text": "180.000.000.000", "nam_truoc_so": 180_000_000_000},
                    {"ma_so": "270", "ten_dong_goc": "TỔNG CỘNG TÀI SẢN", "nam_nay_text": "1.200.000.000.000", "nam_nay_so": 1_200_000_000_000, "nam_truoc_text": "1.000.000.000.000", "nam_truoc_so": 1_000_000_000_000},
                    {"ma_so": "300", "ten_dong_goc": "NỢ PHẢI TRẢ", "nam_nay_text": "700.000.000.000", "nam_nay_so": 700_000_000_000, "nam_truoc_text": "600.000.000.000", "nam_truoc_so": 600_000_000_000},
                    {"ma_so": "310", "ten_dong_goc": "Nợ ngắn hạn", "nam_nay_text": "580.000.000.000", "nam_nay_so": 580_000_000_000, "nam_truoc_text": "500.000.000.000", "nam_truoc_so": 500_000_000_000},
                    {"ma_so": "320", "ten_dong_goc": "Vay và nợ thuê tài chính ngắn hạn", "nam_nay_text": "240.000.000.000", "nam_nay_so": 240_000_000_000, "nam_truoc_text": "200.000.000.000", "nam_truoc_so": 200_000_000_000},
                    {"ma_so": "330", "ten_dong_goc": "Nợ dài hạn", "nam_nay_text": "120.000.000.000", "nam_nay_so": 120_000_000_000, "nam_truoc_text": "100.000.000.000", "nam_truoc_so": 100_000_000_000},
                    {"ma_so": "338", "ten_dong_goc": "Vay và nợ thuê tài chính dài hạn", "nam_nay_text": "60.000.000.000", "nam_nay_so": 60_000_000_000, "nam_truoc_text": "50.000.000.000", "nam_truoc_so": 50_000_000_000},
                    {"ma_so": "400", "ten_dong_goc": "VỐN CHỦ SỞ HỮU", "nam_nay_text": "500.000.000.000", "nam_nay_so": 500_000_000_000, "nam_truoc_text": "400.000.000.000", "nam_truoc_so": 400_000_000_000},
                    {"ma_so": "410", "ten_dong_goc": "Vốn chủ sở hữu", "nam_nay_text": "500.000.000.000", "nam_nay_so": 500_000_000_000, "nam_truoc_text": "400.000.000.000", "nam_truoc_so": 400_000_000_000},
                    {"ma_so": "440", "ten_dong_goc": "TỔNG CỘNG NGUỒN VỐN", "nam_nay_text": "1.200.000.000.000", "nam_nay_so": 1_200_000_000_000, "nam_truoc_text": "1.000.000.000.000", "nam_truoc_so": 1_000_000_000_000},
                ],
            },
            "kqkd": {
                "metadata": {
                    "ten_bang": "BÁO CÁO KẾT QUẢ HOẠT ĐỘNG KINH DOANH HỢP NHẤT",
                    "mau_so_bieu": "B02-DN/HN",
                    "don_vi_goc": "dong",
                    "tieu_de_cot_nam_nay": "Năm nay",
                    "tieu_de_cot_nam_truoc": "Năm trước",
                    "trang_pdf": [9],
                },
                "rows": [
                    {"ma_so": "01", "ten_dong_goc": "Doanh thu bán hàng và cung cấp dịch vụ", "nam_nay_text": "2.460.000.000.000", "nam_nay_so": 2_460_000_000_000, "nam_truoc_text": "2.050.000.000.000", "nam_truoc_so": 2_050_000_000_000},
                    {"ma_so": "02", "ten_dong_goc": "Các khoản giảm trừ doanh thu", "nam_nay_text": "(60.000.000.000)", "nam_nay_so": -60_000_000_000, "nam_truoc_text": "(50.000.000.000)", "nam_truoc_so": -50_000_000_000},
                    {"ma_so": "10", "ten_dong_goc": "Doanh thu thuần về bán hàng và cung cấp dịch vụ", "nam_nay_text": "2.400.000.000.000", "nam_nay_so": 2_400_000_000_000, "nam_truoc_text": "2.000.000.000.000", "nam_truoc_so": 2_000_000_000_000},
                    {"ma_so": "11", "ten_dong_goc": "Giá vốn hàng bán và dịch vụ cung cấp", "nam_nay_text": "(1.900.000.000.000)", "nam_nay_so": -1_900_000_000_000, "nam_truoc_text": "(1.600.000.000.000)", "nam_truoc_so": -1_600_000_000_000},
                    {"ma_so": "20", "ten_dong_goc": "Lợi nhuận gộp về bán hàng và cung cấp dịch vụ", "nam_nay_text": "500.000.000.000", "nam_nay_so": 500_000_000_000, "nam_truoc_text": "400.000.000.000", "nam_truoc_so": 400_000_000_000},
                    {"ma_so": "21", "ten_dong_goc": "Doanh thu hoạt động tài chính", "nam_nay_text": "30.000.000.000", "nam_nay_so": 30_000_000_000, "nam_truoc_text": "20.000.000.000", "nam_truoc_so": 20_000_000_000},
                    {"ma_so": "22", "ten_dong_goc": "Chi phí tài chính", "nam_nay_text": "(15.000.000.000)", "nam_nay_so": -15_000_000_000, "nam_truoc_text": "(10.000.000.000)", "nam_truoc_so": -10_000_000_000},
                    {"ma_so": "23", "ten_dong_goc": "Trong đó: Chi phí lãi vay", "nam_nay_text": "(12.000.000.000)", "nam_nay_so": -12_000_000_000, "nam_truoc_text": "(8.000.000.000)", "nam_truoc_so": -8_000_000_000},
                    {"ma_so": "25", "ten_dong_goc": "Chi phí bán hàng", "nam_nay_text": "(235.000.000.000)", "nam_nay_so": -235_000_000_000, "nam_truoc_text": "(200.000.000.000)", "nam_truoc_so": -200_000_000_000},
                    {"ma_so": "26", "ten_dong_goc": "Chi phí quản lý doanh nghiệp", "nam_nay_text": "(80.000.000.000)", "nam_nay_so": -80_000_000_000, "nam_truoc_text": "(60.000.000.000)", "nam_truoc_so": -60_000_000_000},
                    {"ma_so": "30", "ten_dong_goc": "Lợi nhuận thuần từ hoạt động kinh doanh", "nam_nay_text": "200.000.000.000", "nam_nay_so": 200_000_000_000, "nam_truoc_text": "150.000.000.000", "nam_truoc_so": 150_000_000_000},
                    {"ma_so": "50", "ten_dong_goc": "Tổng lợi nhuận kế toán trước thuế", "nam_nay_text": "200.000.000.000", "nam_nay_so": 200_000_000_000, "nam_truoc_text": "150.000.000.000", "nam_truoc_so": 150_000_000_000},
                    {"ma_so": "51", "ten_dong_goc": "Chi phí thuế TNDN hiện hành", "nam_nay_text": "(40.000.000.000)", "nam_nay_so": -40_000_000_000, "nam_truoc_text": "(30.000.000.000)", "nam_truoc_so": -30_000_000_000},
                    {"ma_so": "52", "ten_dong_goc": "Thu nhập thuế TNDN hoãn lại", "nam_nay_text": "10.000.000.000", "nam_nay_so": 10_000_000_000, "nam_truoc_text": "5.000.000.000", "nam_truoc_so": 5_000_000_000},
                    {"ma_so": "60", "ten_dong_goc": "Lợi nhuận sau thuế TNDN", "nam_nay_text": "170.000.000.000", "nam_nay_so": 170_000_000_000, "nam_truoc_text": "125.000.000.000", "nam_truoc_so": 125_000_000_000},
                    {"ma_so": "61", "ten_dong_goc": "Lợi nhuận sau thuế của cổ đông công ty mẹ", "nam_nay_text": "162.000.000.000", "nam_nay_so": 162_000_000_000, "nam_truoc_text": "120.000.000.000", "nam_truoc_so": 120_000_000_000},
                    {"ma_so": "62", "ten_dong_goc": "Lợi nhuận sau thuế của cổ đông không kiểm soát", "nam_nay_text": "8.000.000.000", "nam_nay_so": 8_000_000_000, "nam_truoc_text": "5.000.000.000", "nam_truoc_so": 5_000_000_000},
                ],
            },
            "lctt": {
                "metadata": {
                    "ten_bang": "BÁO CÁO LƯU CHUYỂN TIỀN TỆ HỢP NHẤT",
                    "mau_so_bieu": "B03-DN/HN",
                    "don_vi_goc": "dong",
                    "tieu_de_cot_nam_nay": "Năm nay",
                    "tieu_de_cot_nam_truoc": "Năm trước",
                    "trang_pdf": [10, 11],
                },
                "rows": [
                    {"ma_so": "01", "ten_dong_goc": "Lợi nhuận kế toán trước thuế", "nam_nay_text": "200.000.000.000", "nam_nay_so": 200_000_000_000, "nam_truoc_text": "150.000.000.000", "nam_truoc_so": 150_000_000_000},
                    {"ma_so": "02", "ten_dong_goc": "Khấu hao TSCĐ", "nam_nay_text": "25.000.000.000", "nam_nay_so": 25_000_000_000, "nam_truoc_text": "20.000.000.000", "nam_truoc_so": 20_000_000_000},
                    {"ma_so": "08", "ten_dong_goc": "Lợi nhuận từ HĐKD trước thay đổi vốn lưu động", "nam_nay_text": "225.000.000.000", "nam_nay_so": 225_000_000_000, "nam_truoc_text": "170.000.000.000", "nam_truoc_so": 170_000_000_000},
                    {"ma_so": "10", "ten_dong_goc": "Tăng hàng tồn kho", "nam_nay_text": "(50.000.000.000)", "nam_nay_so": -50_000_000_000, "nam_truoc_text": "(30.000.000.000)", "nam_truoc_so": -30_000_000_000},
                    {"ma_so": "20", "ten_dong_goc": "Lưu chuyển tiền thuần từ hoạt động kinh doanh", "nam_nay_text": "175.000.000.000", "nam_nay_so": 175_000_000_000, "nam_truoc_text": "140.000.000.000", "nam_truoc_so": 140_000_000_000},
                    {"ma_so": "21", "ten_dong_goc": "Tiền chi để mua sắm, xây dựng TSCĐ", "nam_nay_text": "(65.000.000.000)", "nam_nay_so": -65_000_000_000, "nam_truoc_text": "(50.000.000.000)", "nam_truoc_so": -50_000_000_000},
                    {"ma_so": "30", "ten_dong_goc": "Lưu chuyển tiền thuần sử dụng vào hoạt động đầu tư", "nam_nay_text": "(100.000.000.000)", "nam_nay_so": -100_000_000_000, "nam_truoc_text": "(80.000.000.000)", "nam_truoc_so": -80_000_000_000},
                    {"ma_so": "40", "ten_dong_goc": "Lưu chuyển tiền thuần từ hoạt động tài chính", "nam_nay_text": "(25.000.000.000)", "nam_nay_so": -25_000_000_000, "nam_truoc_text": "(40.000.000.000)", "nam_truoc_so": -40_000_000_000},
                    {"ma_so": "50", "ten_dong_goc": "Lưu chuyển tiền thuần trong năm", "nam_nay_text": "50.000.000.000", "nam_nay_so": 50_000_000_000, "nam_truoc_text": "20.000.000.000", "nam_truoc_so": 20_000_000_000},
                    {"ma_so": "60", "ten_dong_goc": "Tiền và tương đương tiền đầu năm", "nam_nay_text": "100.000.000.000", "nam_nay_so": 100_000_000_000, "nam_truoc_text": "80.000.000.000", "nam_truoc_so": 80_000_000_000},
                    {"ma_so": "70", "ten_dong_goc": "Tiền và tương đương tiền cuối năm", "nam_nay_text": "150.000.000.000", "nam_nay_so": 150_000_000_000, "nam_truoc_text": "100.000.000.000", "nam_truoc_so": 100_000_000_000},
                ],
            },
        },
    }
    return r2024, r2025


def _legacy_parse_value(text: str | None, so: Any) -> int | None:
    """Mô phỏng đúng cách parse lỏng của bộ 3 luật cũ (bỏ dấu chấm không kiểm nhóm 3 chữ số)."""
    s = str(text or "").strip()
    is_paren = s.startswith("(") and s.endswith(")")
    is_neg = s.startswith("-") or s.startswith("−") or is_paren
    cleaned = re.sub(r"[^\d]", "", s)
    if cleaned:
        val = int(cleaned)
        return -val if is_neg else val
    if so is not None and str(so).strip() != "":
        try:
            return int(round(float(so)))
        except (TypeError, ValueError):
            return None
    return None


def _legacy_3rules_detect(report_2025: dict[str, Any]) -> bool:
    """Mô phỏng chính xác 3 luật cũ trong `extract_bctc.py` để benchmark khách quan."""
    core_map = {
        ("cdkt", "270"): "tong_tai_san",
        ("cdkt", "300"): "no_phai_tra",
        ("cdkt", "400"): "von_chu_so_huu",
        ("cdkt", "140"): "hang_ton_kho",
        ("kqkd", "10"): "doanh_thu_thuan",
        ("kqkd", "20"): "loi_nhuan_gop",
        ("kqkd", "60"): "loi_nhuan_sau_thue",
        ("lctt", "20"): "tien_thuan_hdkd",
    }
    parsed: dict[str, tuple[int | None, str]] = {}
    for bang, tbl in (report_2025.get("tables") or {}).items():
        for row in tbl.get("rows") or []:
            code = normalize_tt200_code(row.get("ma_so"), bang)
            ma_ct = core_map.get((bang, code))
            if not ma_ct:
                continue
            txt = str(row.get("nam_nay_text") or "")
            val = _legacy_parse_value(txt, row.get("nam_nay_so"))
            parsed[ma_ct] = (val, txt)

    tts = parsed.get("tong_tai_san", (None, ""))[0]
    no = parsed.get("no_phai_tra", (None, ""))[0]
    vcsh = parsed.get("von_chu_so_huu", (None, ""))[0]
    dtt = parsed.get("doanh_thu_thuan", (None, ""))[0]
    if tts is None or no is None or vcsh is None:
        return True
    if tts != no + vcsh:
        return True
    if tts <= 0:
        return True
    if dtt is not None and dtt < 0:
        return True
    for val, txt in parsed.values():
        t = txt.strip()
        if t.startswith("(") and t.endswith(")") and (val is None or val >= 0):
            return True
    return False


def _find_row(report: dict[str, Any], bang: str, ma_so: str) -> dict[str, Any]:
    for row in report["tables"][bang]["rows"]:
        if row["ma_so"] == ma_so:
            return row
    raise KeyError(f"Không tìm thấy {bang}:{ma_so}")


def chay_kiem_thu_tiem_loi() -> dict[str, Any]:
    """Chạy thí nghiệm tiêm 10 lỗi VLM thực tế so sánh *3 luật cũ* vs *Bộ luật TT200 5 tầng*."""
    scenarios: list[dict[str, Any]] = []

    def add_case(case_id: str, name: str, mutate_fn) -> None:
        r24, r25 = _make_clean_2year_synthetic_reports()
        mutate_fn(r24, r25)
        legacy_caught = _legacy_3rules_detect(r25)
        audit = kiem_dinh_bo_bctc([r24, r25])
        tt200_caught = not audit["hop_le"]
        rule_ids = sorted({f["rule_id"] for f in audit["hard_fails"]})
        scenarios.append(
            {
                "id": case_id,
                "kich_ban_loi": name,
                "bo_3_luat_cu_bat": legacy_caught,
                "tt200_5_tang_bat": tt200_caught,
                "rule_ids_phat_hien": rule_ids,
            }
        )

    def m1(_r24, r25):
        # 1. Đọc nhầm cả cột năm trước (2024 vào 2025) trên CĐKT (mọi đẳng thức nội bộ vẫn khớp!)
        for row in r25["tables"]["cdkt"]["rows"]:
            row["nam_nay_text"] = row["nam_truoc_text"]
            row["nam_nay_so"] = row["nam_truoc_so"]

    def m2(_r24, r25):
        # 2. Rớt dấu ngoặc âm trên tien_thuan_hdkd (LCTT Mã 20)
        row = _find_row(r25, "lctt", "20")
        row["nam_nay_text"] = "175.000.000.000"
        row["nam_nay_so"] = 175_000_000_000
        # Mô phỏng trường hợp thực tế LCTT 20 âm bị đọc dương:
        r25_lctt = r25["tables"]["lctt"]["rows"]
        for r in r25_lctt:
            if r["ma_so"] == "10":
                r["nam_nay_text"] = "(250.000.000.000)"
                r["nam_nay_so"] = -250_000_000_000
            if r["ma_so"] == "20":
                # Giá trị đúng phải là -25 tỷ nhưng VLM làm mất ngoặc -> +25 tỷ
                r["nam_nay_text"] = "25.000.000.000"
                r["nam_nay_so"] = 25_000_000_000

    def m3(_r24, r25):
        # 3. Đọc sai 1 chữ số hàng tồn kho (CĐKT Mã 140)
        row = _find_row(r25, "cdkt", "140")
        row["nam_nay_text"] = "350.000.000.009"
        row["nam_nay_so"] = 350_000_000_009

    def m4(_r24, r25):
        # 4. Đọc sai 1 chữ số doanh thu thuần (KQKD Mã 10)
        row = _find_row(r25, "kqkd", "10")
        row["nam_nay_text"] = "2.400.000.000.009"
        row["nam_nay_so"] = 2_400_000_000_009

    def m5(_r24, r25):
        # 5. Đọc sai lợi nhuận gộp (KQKD Mã 20)
        row = _find_row(r25, "kqkd", "20")
        row["nam_nay_text"] = "500.000.000.123"
        row["nam_nay_so"] = 500_000_000_123

    def m6(_r24, r25):
        # 6. Đọc nhầm Mã 61 vào Mã 60 (LNST)
        r60 = _find_row(r25, "kqkd", "60")
        r60["nam_nay_text"] = "162.000.000.000"
        r60["nam_nay_so"] = 162_000_000_000

    def m7(_r24, r25):
        # 7. Đảo dấu Mã 52 (thu nhập thuế TNDN hoãn lại bị đọc thành âm)
        r52 = _find_row(r25, "kqkd", "52")
        r52["nam_nay_text"] = "(10.000.000.000)"
        r52["nam_nay_so"] = -10_000_000_000

    def m8(_r24, r25):
        # 8. Con dấu đỏ làm đọc sai LCTT 70 (lệch CĐKT 110)
        r70 = _find_row(r25, "lctt", "70")
        r70["nam_nay_text"] = "158.000.000.000"
        r70["nam_nay_so"] = 158_000_000_000

    def m9(_r24, r25):
        # 9. Rớt 1 chữ số làm hỏng nhóm nghìn ("1.200.00.000.000")
        r270 = _find_row(r25, "cdkt", "270")
        r270["nam_nay_text"] = "1.200.00.000.000"
        r270["nam_nay_so"] = 1_200_000_000_000

    def m10(_r24, r25):
        # 10. Nhầm BCTC riêng (B01-DN) thay vì hợp nhất (B01-DN/HN)
        r25["tables"]["cdkt"]["metadata"]["ten_bang"] = "BẢNG CÂN ĐỐI KẾ TOÁN RIÊNG"
        r25["tables"]["cdkt"]["metadata"]["mau_so_bieu"] = "B01-DN"

    add_case("F01", "Đọc nhầm cả cột năm trước (2024→2025) trên CĐKT", m1)
    add_case("F02", "Rớt dấu ngoặc âm trên tien_thuan_hdkd (LCTT 20)", m2)
    add_case("F03", "Đọc sai 1 chữ số hang_ton_kho (CĐKT 140)", m3)
    add_case("F04", "Đọc sai 1 chữ số doanh_thu_thuan (KQKD 10)", m4)
    add_case("F05", "Đọc sai loi_nhuan_gop (KQKD 20)", m5)
    add_case("F06", "Đọc nhầm Mã 61 vào Mã 60 (loi_nhuan_sau_thue)", m6)
    add_case("F07", "Đảo dấu Mã 52 (thuế TNDN hoãn lại)", m7)
    add_case("F08", "Con dấu đỏ làm đọc sai LCTT 70 (lệch CĐKT 110)", m8)
    add_case("F09", "Rớt chữ số làm hỏng nhóm nghìn ('1.200.00.000.000')", m9)
    add_case("F10", "Nhầm BCTC riêng (B01-DN) thay vì hợp nhất (B01-DN/HN)", m10)

    total = len(scenarios)
    legacy_cnt = sum(1 for s in scenarios if s["bo_3_luat_cu_bat"])
    tt200_cnt = sum(1 for s in scenarios if s["tt200_5_tang_bat"])
    return {
        "tong_kich_ban": total,
        "bo_3_luat_cu_bat": legacy_cnt,
        "bo_3_luat_cu_pct": round(legacy_cnt / total * 100.0, 2) if total else 0.0,
        "tt200_5_tang_bat": tt200_cnt,
        "tt200_5_tang_pct": round(tt200_cnt / total * 100.0, 2) if total else 0.0,
        "chi_tiet": scenarios,
    }
