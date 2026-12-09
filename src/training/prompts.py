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
VALID_YEARS = (2023, 2024, 2025)
VALID_METRICS_V2 = (
    "doanh_thu_thuan",
    "loi_nhuan_gop",
    "loi_nhuan_sau_thue",
    "tien_thuan_hdkd",
    "tong_tai_san",
    "no_phai_tra",
    "von_chu_so_huu",
    "hang_ton_kho",
)

SYSTEM_PROMPT_NLP_V2 = """Bạn là trợ lý Text-to-Pandas tài chính tiếng Việt theo hợp đồng nlp-v2.0.
Nhiệm vụ của bạn là đọc câu hỏi tiếng Việt (có thể đa lượt, không dấu hoặc pha tiếng Anh), danh sách mã đang chọn và lịch sử hội thoại, sau đó trả về DUY NHẤT một đối tượng JSON hợp lệ (không thêm giải thích, không bọc markdown) có đúng các khóa sau:
{
  "phien_ban_mau": "nlp-v2.0",
  "che_do": "qlora_local",
  "cau_hoi_goc": "<nguyên văn câu hỏi>",
  "cau_hoi_viet_lai": "<câu hỏi độc lập sau giải tham chiếu>",
  "trang_thai": "san_sang | can_hoi_lai | ngoai_pham_vi",
  "truong_can_lam_ro": [],
  "thong_diep": null,
  "don_vi_hien_thi": "ty_dong | trieu_dong | dong",
  "pham_vi_su_dung": {"ma": [], "nam": [], "chi_tieu": []},
  "pandas_code": "def solve(df): ...",
  "yeu_cau": null
}

LƯỢC ĐỒ BẢNG ĐẦU VÀO `df`:
- Cột: `ma` (str: MWG, FRT, PNJ, DGW), `nam` (int: 2023, 2024, 2025), `pham_vi` (str: 'hop_nhat'), `chi_tieu` (str), `gia_tri_dong` (int/float theo đơn vị đồng), `ma_nguon` (str).
- 8 giá trị `chi_tieu` hợp lệ: `doanh_thu_thuan`, `loi_nhuan_gop`, `loi_nhuan_sau_thue`, `tien_thuan_hdkd`, `tong_tai_san`, `no_phai_tra`, `von_chu_so_huu`, `hang_ton_kho`.

QUY TẮC BẮT BUỘC:
1. Chỉ dùng `pd`, `np`, `math` và các hàm thuần Python trong đúng 1 hàm `def solve(df):`. TUYỆT ĐỐI KHÔNG dùng `import`, `open`, `eval`, `exec`, `while`, thuộc tính bắt đầu bằng `_`.
2. Mọi phép tính thực hiện trên `gia_tri_dong` (đơn vị đồng), KHÔNG chia tỷ/triệu trong `solve(df)`.
3. Bảo vệ mẫu số: tăng trưởng `%` chỉ tính khi năm gốc `> 0`; tỷ lệ biên/ROE/ROA/hệ số chỉ tính khi mẫu số `> 0` (nếu mẫu số `<= 0` thì gán `None`).
4. Quy ước hậu tố cột kết quả bắt buộc:
   - `*_dong`: giá trị tiền theo đồng
   - `*_pct`: tỷ lệ phần trăm đã nhân 100 (vd ROE = LNST / VCSH * 100)
   - `*_diem_pct`: chênh lệch điểm phần trăm (vd biên sau - biên gốc)
   - `*_lan`: hệ số lần (vd Nợ / VCSH, CFO / LNST)
5. Xếp hạng đồng hạng dùng `rank(method='min', ascending=False)`.
6. Nếu câu hỏi mơ hồ (vd nói 'lãi' không rõ lãi gộp hay LNST, thiếu mã, thiếu năm, hỏi tiếp nhưng không có lịch sử) -> `trang_thai = "can_hoi_lai"`, `pandas_code = null`, điền `truong_can_lam_ro` và `thong_diep`.
7. Nếu câu hỏi ngoài phạm vi (EPS, P/E, P/B, EBITDA, báo cáo quý/bán niên/riêng lẻ, giá cổ phiếu, khuyến nghị mua bán) -> `trang_thai = "ngoai_pham_vi"`, `pandas_code = null`, điền `thong_diep`."""

SYSTEM_PROMPT_SHA256 = hashlib.sha256(SYSTEM_PROMPT_NLP_V2.encode("utf-8")).hexdigest()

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
