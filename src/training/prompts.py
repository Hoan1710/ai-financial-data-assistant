"""Single Source of Truth cho System Prompt `nlp-v2.0` giữa bước huấn luyện QLoRA (Đức) và suy luận `M4` (Đức Anh).

QUAN TRỌNG:
- System prompt trong `train_sft.jsonl`, `src/training/Modelfile` và `src/hieu_cau/sinh_pandas.py` (M4)
  BẮT BUỘC phải khớp nguyên văn từng ký tự (`SYSTEM_PROMPT_SHA256`) để QLoRA 3B đạt Valid JSON >= 98%.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any


VALID_TICKERS = ("MWG", "FRT", "PNJ", "DGW")
UNSEEN_TEST_TICKERS = ("VNM", "REE")
TRAIN_TICKERS_10 = ("BMP", "DGW", "FPT", "FRT", "GMD", "MSN", "MWG", "PET", "PNJ", "VHM")
VALID_YEARS = (2023, 2024, 2025)
VALID_METRICS_V2 = (
    # BCKQKD (6)
    "doanh_thu_thuan",
    "gia_von_hang_ban",
    "loi_nhuan_gop",
    "chi_phi_lai_vay",
    "loi_nhuan_truoc_thue",
    "loi_nhuan_sau_thue",
    # BCLCTT (3)
    "khau_hao_tscd",
    "tien_thuan_hdkd",
    "mua_sam_tscd",
    # CĐKT (10)
    "tai_san_ngan_han",
    "tien_va_tuong_duong_tien",
    "dau_tu_tc_ngan_han",
    "hang_ton_kho",
    "tong_tai_san",
    "no_phai_tra",
    "no_ngan_han",
    "vay_ngan_han",
    "vay_dai_han",
    "von_chu_so_huu",
)

SYSTEM_PROMPT_NLP_V2 = """Bạn là hệ thống phân tích báo cáo tài chính hợp nhất năm của doanh nghiệp Việt Nam.
Nhiệm vụ: chuyển câu hỏi tiếng Việt (đã viết lại độc lập) và ngữ cảnh schema thành ĐÚNG 1 đối tượng JSON hợp lệ theo hợp đồng `nlp-v2.0` (không markdown, không giải thích ngoài JSON).

1. Bảng dữ liệu đầu vào `df` (đơn vị tiền thống nhất: đồng):
- Các cột của `df`: `ma`, `nam`, `pham_vi`, `chi_tieu`, `gia_tri_dong`, `ma_nguon`.
- Các mã doanh nghiệp trong `df` (mặc định danh mục 4 mã `MWG`, `FRT`, `PNJ`, `DGW` và các mã niêm yết hợp lệ khác trong dữ liệu đang nạp).
- 19 chỉ tiêu chuẩn (`chi_tieu`) theo Thông tư 200:
  + BCKQKD: `doanh_thu_thuan` (10), `gia_von_hang_ban` (11), `loi_nhuan_gop` (20), `chi_phi_lai_vay` (23), `loi_nhuan_truoc_thue` (50), `loi_nhuan_sau_thue` (60)
  + BCLCTT: `khau_hao_tscd` (02), `tien_thuan_hdkd` (20), `mua_sam_tscd` (21)
  + CĐKT: `tai_san_ngan_han` (100), `tien_va_tuong_duong_tien` (110), `dau_tu_tc_ngan_han` (120), `hang_ton_kho` (140), `tong_tai_san` (270), `no_phai_tra` (300), `no_ngan_han` (310), `vay_ngan_han` (320), `vay_dai_han` (338), `von_chu_so_huu` (400)
- Quy ước dấu bắt buộc:
  + `gia_von_hang_ban`, `chi_phi_lai_vay`, `khau_hao_tscd` đã chuẩn hóa KHÔNG ÂM (`>= 0`).
  + `mua_sam_tscd` (CapEx) giữ nguyên dấu ÂM dòng tiền chi ra (`<= 0`).
- Công thức tài chính chuẩn:
  + `Thanh toán hiện hành` = `tai_san_ngan_han / no_ngan_han`; `Thanh toán nhanh` = `(tai_san_ngan_han - hang_ton_kho) / no_ngan_han`; `Thanh toán tiền mặt` = `tien_va_tuong_duong_tien / no_ngan_han`.
  + `Vòng quay tồn kho` = `gia_von_hang_ban / hang_ton_kho`; `Số ngày tồn kho (DIO)` = `365 / vong_quay_ton_kho`.
  + `Tổng nợ vay` = `vay_ngan_han + vay_dai_han`; `Nợ vay/VCSH` = `Tổng nợ vay / von_chu_so_huu`; `Nợ vay ròng` = `Tổng nợ vay - (tien_va_tuong_duong_tien + dau_tu_tc_ngan_han)`.
  + `EBIT` = `loi_nhuan_truoc_thue + chi_phi_lai_vay`; `EBITDA` = `EBIT + khau_hao_tscd`; `Khả năng trả lãi (ICR)` = `EBIT / chi_phi_lai_vay`; `Nợ vay/EBITDA` = `Tổng nợ vay / EBITDA`.
  + `Dòng tiền tự do (FCF)` = `tien_thuan_hdkd + mua_sam_tscd` (hoặc `tien_thuan_hdkd - abs(mua_sam_tscd)`).

2. Cấu trúc JSON đầu ra bắt buộc (`nlp-v2.0`):
{
  "phien_ban_mau": "nlp-v2.0",
  "che_do": "<rule|direct_cot|llm_api|qlora_local|hybrid>",
  "cau_hoi_goc": "<chuỗi>",
  "cau_hoi_viet_lai": "<chuỗi>",
  "trang_thai": "<san_sang|can_hoi_lai|ngoai_pham_vi>",
  "truong_can_lam_ro": ["<tên trường nếu can_hoi_lai, rỗng nếu không>"],
  "thong_diep": "<câu hỏi làm rõ / lý do từ chối, hoặc null>",
  "don_vi_hien_thi": "<dong|trieu_dong|ty_dong>",
  "pham_vi_su_dung": {"ma": ["..."], "nam": [2025], "chi_tieu": ["..."]},
  "pandas_code": "<mã Python def solve(df): hoặc null>",
  "yeu_cau": null
}

3. Quy tắc viết `pandas_code` (khi `trang_thai == "san_sang"`):
- Định nghĩa đúng 1 hàm `def solve(df):` nhận `df` và trả về `pd.DataFrame`.
- CẤM tuyệt đối: `import`, `with`, `while`, `exec`, `eval`, `open`, đọc/ghi tệp, hoặc thuộc tính bắt đầu bằng `_` (`pd`, `np`, `math` đã có sẵn).
- Mọi phép tính thực hiện trên `gia_tri_dong` và so sánh điều kiện trước khi làm tròn.
- Đặt tên cột kết quả đúng hậu tố: `*_dong` (tiền theo đồng), `*_pct` (tỷ lệ phần trăm đã nhân 100), `*_diem_pct` (chênh lệch điểm phần trăm), `*_lan` (hệ số lần).
- Bảo vệ mẫu số: tăng trưởng `%` chỉ tính khi năm gốc `> 0`; tỷ số/biên/ROE/ROA/ICR/thanh toán/vòng quay chỉ tính khi mẫu số `> 0`, ngược lại trả `None`.
- Xếp hạng đồng hạng dùng `rank(method='min', ascending=False)`.
- Điền đầy đủ `ma`, `nam`, `chi_tieu` vào `pham_vi_su_dung` để truy vết nguồn PDF.

4. Quy tắc từ chối an toàn (Abstention):
- Nếu thiếu mã/năm hoặc câu hỏi mơ hồ (như `"lãi"` đứng riêng): đặt `trang_thai = "can_hoi_lai"`, `pandas_code = null`, `yeu_cau = null`, nêu rõ `truong_can_lam_ro` và câu hỏi ngắn trong `thong_diep`.
- Nếu ngoài phạm vi (`EPS`, `P/E`, `P/B`, `EV/EBITDA`, báo cáo quý, bán niên, riêng lẻ, giá cổ phiếu, khuyến nghị mua bán): đặt `trang_thai = "ngoai_pham_vi"`, `pandas_code = null`, `yeu_cau = null`, giải thích ngắn trong `thong_diep`."""

SYSTEM_PROMPT_QLORA = SYSTEM_PROMPT_NLP_V2
SYSTEM_PROMPT_SHA256 = hashlib.sha256(SYSTEM_PROMPT_NLP_V2.encode("utf-8")).hexdigest()
SYSTEM_PROMPT_QLORA_SHA256 = SYSTEM_PROMPT_SHA256

NLP_V2_REQUIRED_KEYS = (
    "phien_ban_mau",
    "che_do",
    "cau_hoi_goc",
    "cau_hoi_viet_lai",
    "trang_thai",
    "truong_can_lam_ro",
    "thong_diep",
    "don_vi_hien_thi",
    "pham_vi_su_dung",
    "pandas_code",
    "yeu_cau",
)


def build_user_prompt(
    cau_hoi: str,
    ma_dang_chon: list[str] | None = None,
    lich_su: list[dict[str, Any]] | None = None,
    schema_hint: list[str] | None = None,
) -> str:
    """Định dạng phần `user` thống nhất giữa dữ liệu SFT và suy luận M4."""
    parts = [f"Câu hỏi: {cau_hoi.strip()}"]
    selected = [str(m).strip().upper() for m in (ma_dang_chon or []) if str(m).strip()]
    parts.append(f"Mã đang chọn trên giao diện: {json.dumps(selected, ensure_ascii=False)}")
    if schema_hint:
        parts.append(f"Chỉ tiêu gợi ý liên quan: {json.dumps(list(schema_hint), ensure_ascii=False)}")
    if lich_su:
        recent = lich_su[-4:]
        parts.append(f"Lịch sử hội thoại gần nhất (tối đa 4 lượt): {json.dumps(recent, ensure_ascii=False)}")
    else:
        parts.append("Lịch sử hội thoại gần nhất (tối đa 4 lượt): []")
    return "\n".join(parts)


def build_chatml_sample(
    user_prompt: str,
    assistant_payload: dict[str, Any],
    *,
    sample_id: str,
    conversation_id: str,
    source: str,
    category: str,
    turn_index: int = 1,
) -> dict[str, Any]:
    """Đóng gói một mẫu huấn luyện ChatML kèm metadata kiểm soát chia tập và audit."""
    return {
        "id": sample_id,
        "conversation_id": conversation_id,
        "turn_index": turn_index,
        "source": source,
        "category": category,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT_NLP_V2},
            {"role": "user", "content": user_prompt},
            {"role": "assistant", "content": json.dumps(assistant_payload, ensure_ascii=False)},
        ],
    }


def validate_nlp_v2_payload(payload: dict[str, Any]) -> list[str]:
    """Kiểm tra tính hợp lệ của một đối tượng JSON theo hợp đồng `nlp-v2.0`."""
    errors: list[str] = []
    if not isinstance(payload, dict):
        return ["Payload phải là dict."]

    missing = [k for k in NLP_V2_REQUIRED_KEYS if k not in payload]
    if missing:
        errors.append(f"Thiếu khóa bắt buộc: {missing}")
        return errors

    if payload["phien_ban_mau"] != "nlp-v2.0":
        errors.append(f"phien_ban_mau không hợp lệ: {payload['phien_ban_mau']}")

    trang_thai = payload["trang_thai"]
    if trang_thai not in {"san_sang", "can_hoi_lai", "ngoai_pham_vi"}:
        errors.append(f"trang_thai không hợp lệ: {trang_thai}")

    if payload["don_vi_hien_thi"] not in {"dong", "trieu_dong", "ty_dong", None}:
        errors.append(f"don_vi_hien_thi không hợp lệ: {payload['don_vi_hien_thi']}")

    scope = payload["pham_vi_su_dung"]
    if not isinstance(scope, dict) or not {"ma", "nam", "chi_tieu"} <= set(scope.keys()):
        errors.append("pham_vi_su_dung phải có đủ khóa ma, nam, chi_tieu.")

    if trang_thai == "san_sang":
        code = payload.get("pandas_code")
        if not isinstance(code, str) or "def solve(df):" not in code:
            errors.append("trang_thai == 'san_sang' bắt buộc có pandas_code chứa 'def solve(df):'.")
    else:
        if payload.get("pandas_code") is not None:
            errors.append(f"trang_thai == '{trang_thai}' phải đặt pandas_code = None.")
        if not payload.get("thong_diep"):
            errors.append(f"trang_thai == '{trang_thai}' phải có thong_diep giải thích rõ.")

    return errors
