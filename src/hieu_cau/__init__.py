"""Phân hệ hiểu câu hỏi tiếng Việt (Baseline M0 và chuẩn hợp đồng NLP v2)."""

from .doc_cau_hoi import (
    CHI_TIEU,
    CONG_TY_TEN_GOI_KHAC,
    MA_MAC_DINH,
    PHIEN_BAN,
    VIET_TAT_HOP_LE,
    doc_cau_hoi,
    kiem_tra_csv,
    nap_danh_muc_tu_csv,
)
from .prompts import (
    CHI_TIEU_V2,
    MA_MAC_DINH_V2,
    PHIEN_BAN_NLP_V2,
    SYSTEM_PROMPT_DIRECT_COT,
    SYSTEM_PROMPT_FIX_PANDAS,
    SYSTEM_PROMPT_QLORA,
    SYSTEM_PROMPT_QLORA_SHA256,
    SYSTEM_PROMPT_REWRITER,
    lay_hash_system_prompt,
)

__all__ = [
    "CHI_TIEU",
    "CHI_TIEU_V2",
    "CONG_TY_TEN_GOI_KHAC",
    "MA_MAC_DINH",
    "MA_MAC_DINH_V2",
    "PHIEN_BAN",
    "PHIEN_BAN_NLP_V2",
    "SYSTEM_PROMPT_DIRECT_COT",
    "SYSTEM_PROMPT_FIX_PANDAS",
    "SYSTEM_PROMPT_QLORA",
    "SYSTEM_PROMPT_QLORA_SHA256",
    "SYSTEM_PROMPT_REWRITER",
    "VIET_TAT_HOP_LE",
    "doc_cau_hoi",
    "kiem_tra_csv",
    "lay_hash_system_prompt",
    "nap_danh_muc_tu_csv",
]
