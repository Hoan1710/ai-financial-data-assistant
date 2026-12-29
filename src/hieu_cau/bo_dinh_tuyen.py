"""Hybrid Router thống nhất 5 chế độ suy luận (`rule`, `direct_cot`, `llm_api`, `qlora_local`, `hybrid`).

Tương thích trực tiếp với `_tai_bo_dinh_tuyen_mac_dinh()` trong `src/tinh_so/ket_noi.py`.
"""

from __future__ import annotations

import os
import re
import time
from typing import Any, Callable

from .doc_cau_hoi import MA_MAC_DINH, _chuan_hoa, doc_cau_hoi
from .prompts import PHIEN_BAN_NLP_V2
from .retriever import NAM_MAC_DINH, NGUONG_OOS_MAC_DINH, lay_retriever
from .sinh_pandas import (
    OLLAMA_HOST_MAC_DINH,
    OLLAMA_MODEL_MAC_DINH,
    _la_hybrid_chi_offline,
    kiem_tra_ollama_san_sang,
    sinh_direct_cot,
    sinh_pandas_llm_api,
    sinh_pandas_qlora_local,
)
from .viet_lai_cau import viet_lai_cau_hoi


CHE_DO_HOP_LE = ("rule", "direct_cot", "llm_api", "qlora_local", "hybrid")

_DAU_HIEU_V2_HOAC_PHUC_TAP = (
    "tong tai san",
    "tong cong tai san",
    "tts",
    "no phai tra",
    "tong no",
    "von chu so huu",
    "von chu",
    "vcsh",
    "hang ton kho",
    "ton kho",
    "htk",
    "roe",
    "roa",
    "bien rong",
    "bien lnst",
    "bien loi nhuan rong",
    "bien loi nhuan sau thue",
    "no tren vcsh",
    "no/vcsh",
    "d/e",
    "don bay",
    "cfo/lnst",
    "cfo tren lnst",
    "chat luong loi nhuan",
    "vong quay ton kho",
    "top",
    "cao nhat",
    "thap nhat",
    "lon nhat",
    "nho nhat",
    "trung binh",
    "tong cong",
    "net margin",
    "gross margin",
    "total assets",
    "total liabilities",
    "total equity",
    "inventory",
    "equity",
    "net income",
    "net revenue",
    "operating cash flow",
)


def _co_dau_hieu_v2_hoac_phuc_tap(cau_hoi: str) -> bool:
    text = _chuan_hoa(cau_hoi)
    if any(ch in cau_hoi for ch in (">", "<")):
        return True
    if re.search(r"\b(?:tren|duoi)\s+(?:\d|muc\b)", text):
        return True
    return any(
        re.search(r"(?<![a-z0-9])" + re.escape(kw) + r"(?![a-z0-9])", text)
        for kw in _DAU_HIEU_V2_HOAC_PHUC_TAP
    )


def _boc_phan_hoi_m0(
    cau_hoi_goc: str,
    cau_hoi_viet_lai: str,
    phan_hoi_v1: dict[str, Any],
) -> dict[str, Any]:
    yc = phan_hoi_v1.get("yeu_cau")
    pham_vi: dict[str, Any] | None = None
    don_vi: str | None = None
    if isinstance(yc, dict):
        cac_nam = [yc["nam"]]
        if yc.get("nam_goc") is not None:
            cac_nam.insert(0, yc["nam_goc"])
        pham_vi = {
            "ma": list(yc.get("ma") or []),
            "nam": cac_nam,
            "chi_tieu": list(yc.get("chi_tieu") or []),
        }
        don_vi = yc.get("don_vi_tien")
    return {
        "phien_ban_mau": PHIEN_BAN_NLP_V2,
        "che_do": "rule",
        "cau_hoi_goc": cau_hoi_goc,
        "cau_hoi_viet_lai": cau_hoi_viet_lai,
        "trang_thai": phan_hoi_v1.get("trang_thai"),
        "truong_can_lam_ro": list(phan_hoi_v1.get("truong_can_lam_ro") or []),
        "thong_diep": phan_hoi_v1.get("thong_diep"),
        "don_vi_hien_thi": don_vi,
        "pham_vi_su_dung": pham_vi,
        "pandas_code": None,
        "yeu_cau": yc,
    }


def _tao_phan_hoi_dung_som(
    *,
    che_do: str,
    cau_hoi_goc: str,
    cau_hoi_viet_lai: str,
    trang_thai: str,
    truong_can_lam_ro: list[str],
    thong_diep: str | None,
) -> dict[str, Any]:
    return {
        "phien_ban_mau": PHIEN_BAN_NLP_V2,
        "che_do": che_do,
        "cau_hoi_goc": cau_hoi_goc,
        "cau_hoi_viet_lai": cau_hoi_viet_lai,
        "trang_thai": trang_thai,
        "truong_can_lam_ro": truong_can_lam_ro,
        "thong_diep": thong_diep,
        "don_vi_hien_thi": "ty_dong",
        "pham_vi_su_dung": {"ma": [], "nam": [], "chi_tieu": []},
        "pandas_code": None,
        "yeu_cau": None,
    }


def _tong_hop_lich_su(
    lich_su: list[dict[str, Any]] | None,
    yeu_cau_truoc: dict[str, Any] | None,
    bat_dau_lai: bool,
) -> list[dict[str, Any]]:
    if bat_dau_lai:
        return []
    if lich_su:
        return [t for t in lich_su if isinstance(t, dict)][-4:]
    if isinstance(yeu_cau_truoc, dict):
        cac_nam = []
        if yeu_cau_truoc.get("nam_goc") is not None:
            cac_nam.append(yeu_cau_truoc["nam_goc"])
        if yeu_cau_truoc.get("nam") is not None:
            cac_nam.append(yeu_cau_truoc["nam"])
        return [{
            "cau_hoi_viet_lai": "",
            "ma_da_xet": list(yeu_cau_truoc.get("ma") or []),
            "ma_ket_qua": list(yeu_cau_truoc.get("ma") or []),
            "nam": cac_nam,
            "chi_tieu": list(yeu_cau_truoc.get("chi_tieu") or []),
            "tom_tat_bang": "",
        }]
    return []


def _gan_thoi_gian(
    payload: dict[str, Any],
    *,
    rewriter_ms: float,
    retriever_ms: float,
    generator_ms: float,
    t0: float,
) -> dict[str, Any]:
    payload["chi_tiet_thoi_gian_ms"] = {
        "rewriter_ms": round(rewriter_ms, 2),
        "retriever_ms": round(retriever_ms, 2),
        "generator_ms": round(generator_ms, 2),
        "tong_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }
    return payload


def dinh_tuyen(
    cau_hoi: str,
    ma_dang_chon: list[str] | None = None,
    lich_su: list[dict[str, Any]] | None = None,
    yeu_cau_truoc: dict[str, Any] | None = None,
    bat_dau_lai: bool = False,
    che_do: str = "hybrid",
    ma_hop_le: list[str] | tuple[str, ...] = MA_MAC_DINH,
    *,
    nam_hop_le: list[int] | tuple[int, ...] = NAM_MAC_DINH,
    use_embedding: bool | None = None,
    tau_oos: float = NGUONG_OOS_MAC_DINH,
    so_lieu_csv: str | None = None,
    llm_fn: Callable[[str, str], str] | None = None,
    ollama_fn: Callable[[list[dict[str, str]]], str] | None = None,
    rewriter_llm_fn: Callable[[str, str], str] | None = None,
    ollama_ready_fn: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """Định tuyến câu hỏi tiếng Việt qua 5 chế độ và trả JSON chuẩn `nlp-v2.0`."""
    t0 = time.perf_counter()
    if che_do not in CHE_DO_HOP_LE:
        raise ValueError(f"Chế độ '{che_do}' không hợp lệ. Hợp lệ: {CHE_DO_HOP_LE}")

    ma_chon = list(ma_dang_chon or [])
    ma_hop_le_tuple = tuple(ma_hop_le)
    rewriter_ms = 0.0
    retriever_ms = 0.0
    generator_ms = 0.0

    # --- Chế độ M0 (`rule`) ---
    if che_do == "rule":
        t_gen = time.perf_counter()
        v1_res = doc_cau_hoi(
            cau_hoi,
            ma_dang_chon=ma_chon,
            yeu_cau_truoc=yeu_cau_truoc,
            bat_dau_lai=bat_dau_lai,
            ma_hop_le=ma_hop_le_tuple,
        )
        generator_ms = (time.perf_counter() - t_gen) * 1000.0
        out = _boc_phan_hoi_m0(cau_hoi, cau_hoi, v1_res)
        return _gan_thoi_gian(
            out, rewriter_ms=0.0, retriever_ms=0.0, generator_ms=generator_ms, t0=t0
        )

    # Nhánh nhanh tương thích `yeu_cau_truoc` kiểu cũ v1 trong chế độ `hybrid`
    if (
        che_do == "hybrid"
        and not lich_su
        and isinstance(yeu_cau_truoc, dict)
        and not _co_dau_hieu_v2_hoac_phuc_tap(cau_hoi)
    ):
        t_gen = time.perf_counter()
        v1_res = doc_cau_hoi(
            cau_hoi,
            ma_dang_chon=ma_chon,
            yeu_cau_truoc=yeu_cau_truoc,
            bat_dau_lai=bat_dau_lai,
            ma_hop_le=ma_hop_le_tuple,
        )
        generator_ms = (time.perf_counter() - t_gen) * 1000.0
        if v1_res.get("trang_thai") == "san_sang" or (
            bat_dau_lai and v1_res.get("trang_thai") == "can_hoi_lai"
        ):
            out = _boc_phan_hoi_m0(cau_hoi, cau_hoi, v1_res)
            return _gan_thoi_gian(
                out, rewriter_ms=0.0, retriever_ms=0.0, generator_ms=generator_ms, t0=t0
            )

    # --- Bước 1: ConvFinQA Multi-turn Query Rewriter ---
    history_eff = _tong_hop_lich_su(lich_su, yeu_cau_truoc, bat_dau_lai)
    rw_res = viet_lai_cau_hoi(
        cau_hoi,
        ma_dang_chon=ma_chon,
        lich_su=history_eff,
        bat_dau_lai=bat_dau_lai,
        backend="llm_api" if che_do == "llm_api" else "qlora_local",
        llm_fn=rewriter_llm_fn,
        ma_hop_le=ma_hop_le_tuple,
    )
    rewriter_ms = float(rw_res.get("thoi_gian_ms") or 0.0)
    cau_viet_lai = str(rw_res.get("cau_hoi_viet_lai") or cau_hoi)

    if rw_res["trang_thai"] == "can_hoi_lai":
        out = _tao_phan_hoi_dung_som(
            che_do=che_do,
            cau_hoi_goc=cau_hoi,
            cau_hoi_viet_lai=cau_viet_lai,
            trang_thai="can_hoi_lai",
            truong_can_lam_ro=list(rw_res.get("truong_can_lam_ro") or []),
            thong_diep=rw_res.get("thong_diep"),
        )
        return _gan_thoi_gian(
            out, rewriter_ms=rewriter_ms, retriever_ms=0.0, generator_ms=0.0, t0=t0
        )

    # --- Chế độ M1 (`direct_cot` — chỉ dùng cho Ablation đo Hallucination) ---
    if che_do == "direct_cot":
        t_gen = time.perf_counter()
        out = sinh_direct_cot(
            cau_hoi,
            cau_viet_lai,
            ma_dang_chon=ma_chon,
            so_lieu_csv=so_lieu_csv,
            llm_fn=llm_fn,
        )
        generator_ms = (time.perf_counter() - t_gen) * 1000.0
        return _gan_thoi_gian(
            out, rewriter_ms=rewriter_ms, retriever_ms=0.0, generator_ms=generator_ms, t0=t0
        )

    # --- Bước 2: FinQA Semantic Schema Retriever & Abstention Filter ---
    retriever = lay_retriever(use_embedding=use_embedding, tau_oos=tau_oos)
    chi_tieu_ctx = (
        list(history_eff[-1].get("chi_tieu") or [])
        if rw_res.get("da_viet_lai") and history_eff
        else None
    )
    co_nam_ctx = bool(
        rw_res.get("da_viet_lai")
        and history_eff
        and (
            history_eff[-1].get("nam")
            or re.search(r"\b20\d{2}\b", str(history_eff[-1].get("content") or ""))
        )
    )
    ret_res = retriever.truy_xuat(
        cau_viet_lai,
        ma_dang_chon=ma_chon,
        top_k=4,
        ma_hop_le=ma_hop_le_tuple,
        chi_tieu_ngu_canh=chi_tieu_ctx,
        nam_hop_le=tuple(int(y) for y in nam_hop_le) if nam_hop_le else (),
        co_nam_ngu_canh=co_nam_ctx,
    )
    retriever_ms = float(ret_res.get("thoi_gian_ms") or 0.0)
    if ret_res["trang_thai"] in {"can_hoi_lai", "ngoai_pham_vi"}:
        out = _tao_phan_hoi_dung_som(
            che_do=che_do,
            cau_hoi_goc=cau_hoi,
            cau_hoi_viet_lai=cau_viet_lai,
            trang_thai=ret_res["trang_thai"],
            truong_can_lam_ro=list(ret_res.get("truong_can_lam_ro") or []),
            thong_diep=ret_res.get("thong_diep"),
        )
        return _gan_thoi_gian(
            out, rewriter_ms=rewriter_ms, retriever_ms=retriever_ms, generator_ms=0.0, t0=t0
        )

    schema_hint = list(ret_res.get("chi_tieu_lien_quan") or [])
    cong_thuc_hint = list(ret_res.get("cong_thuc_goi_y") or [])
    ma_cho_llm = list(ret_res.get("ma_nhan_dien") or []) or ma_chon
    cac_nam_trong_cau = set(re.findall(r"\b20\d{2}\b", cau_viet_lai))

    # --- Bước 3 (riêng `hybrid`): thử nhánh nhanh M0 (< 5ms) cho câu v1 đơn giản ---
    if che_do == "hybrid" and not _co_dau_hieu_v2_hoac_phuc_tap(cau_viet_lai):
        t_fast = time.perf_counter()
        v1_res = doc_cau_hoi(
            cau_viet_lai,
            ma_dang_chon=ma_chon,
            yeu_cau_truoc=yeu_cau_truoc if not lich_su else None,
            bat_dau_lai=bat_dau_lai,
            ma_hop_le=ma_hop_le_tuple,
        )
        fast_ms = (time.perf_counter() - t_fast) * 1000.0
        can_lam_ro = set(v1_res.get("truong_can_lam_ro") or [])
        la_hoi_lai_m0_hop_le = (
            v1_res.get("trang_thai") == "can_hoi_lai"
            and bool(can_lam_ro)
            and can_lam_ro <= {"ma", "nam", "nam_goc"}
            and not (len(cac_nam_trong_cau) >= 2 and can_lam_ro <= {"nam", "nam_goc"})
        )
        if v1_res.get("trang_thai") == "san_sang" or la_hoi_lai_m0_hop_le:
            out = _boc_phan_hoi_m0(cau_hoi, cau_viet_lai, v1_res)
            return _gan_thoi_gian(
                out, rewriter_ms=rewriter_ms, retriever_ms=retriever_ms, generator_ms=fast_ms, t0=t0
            )

    # --- Bước 4: Text-to-Pandas (`M3 llm_api` hoặc `M4 qlora_local`) ---
    check_ollama = ollama_ready_fn or kiem_tra_ollama_san_sang

    if che_do == "llm_api":
        t_gen = time.perf_counter()
        out = sinh_pandas_llm_api(
            cau_hoi,
            cau_viet_lai,
            ma_dang_chon=ma_cho_llm,
            lich_su=history_eff,
            schema_hint=schema_hint,
            cong_thuc_goi_y=cong_thuc_hint,
            llm_fn=llm_fn,
        )
        generator_ms = (time.perf_counter() - t_gen) * 1000.0
        return _gan_thoi_gian(
            out, rewriter_ms=rewriter_ms, retriever_ms=retriever_ms, generator_ms=generator_ms, t0=t0
        )

    if che_do == "qlora_local":
        if ollama_fn is None and not check_ollama():
            host = os.getenv("OLLAMA_HOST", OLLAMA_HOST_MAC_DINH)
            model = os.getenv("VNFIN_OLLAMA_MODEL", OLLAMA_MODEL_MAC_DINH)
            raise RuntimeError(
                f"Ollama chưa sẵn sàng tại {host} (model '{model}'). "
                "Vui lòng chạy `ollama serve` và tạo model `vnfin-3b` trước khi dùng chế độ `qlora_local`."
            )
        t_gen = time.perf_counter()
        out = sinh_pandas_qlora_local(
            cau_hoi,
            cau_viet_lai,
            ma_dang_chon=ma_cho_llm,
            lich_su=history_eff,
            schema_hint=schema_hint,
            llm_fn=ollama_fn,
        )
        generator_ms = (time.perf_counter() - t_gen) * 1000.0
        return _gan_thoi_gian(
            out, rewriter_ms=rewriter_ms, retriever_ms=retriever_ms, generator_ms=generator_ms, t0=t0
        )

    # `hybrid`: ưu tiên M4 (`qlora_local`), tự động fallback sang M3 (`llm_api`) nếu được phép (không bật HYBRID_OFFLINE_ONLY).
    chi_offline = _la_hybrid_chi_offline()
    t_gen = time.perf_counter()
    if ollama_fn is not None or check_ollama():
        try:
            out = sinh_pandas_qlora_local(
                cau_hoi,
                cau_viet_lai,
                ma_dang_chon=ma_cho_llm,
                lich_su=history_eff,
                schema_hint=schema_hint,
                llm_fn=ollama_fn,
            )
        except Exception:
            if (not chi_offline) and (
                llm_fn is not None or os.getenv("GEMINI_API_KEY") or os.getenv("OPENAI_API_KEY")
            ):
                out = sinh_pandas_llm_api(
                    cau_hoi,
                    cau_viet_lai,
                    ma_dang_chon=ma_cho_llm,
                    lich_su=history_eff,
                    schema_hint=schema_hint,
                    cong_thuc_goi_y=cong_thuc_hint,
                    llm_fn=llm_fn,
                )
            else:
                raise
    elif chi_offline:
        host = os.getenv("OLLAMA_HOST", OLLAMA_HOST_MAC_DINH)
        model = os.getenv("VNFIN_OLLAMA_MODEL", OLLAMA_MODEL_MAC_DINH)
        raise RuntimeError(
            f"HYBRID_OFFLINE_ONLY=1 đang bật nhưng Ollama chưa sẵn sàng tại {host} (model '{model}'). "
            "Không chuyển sang Cloud API."
        )
    else:
        out = sinh_pandas_llm_api(
            cau_hoi,
            cau_viet_lai,
            ma_dang_chon=ma_cho_llm,
            lich_su=history_eff,
            schema_hint=schema_hint,
            cong_thuc_goi_y=cong_thuc_hint,
            llm_fn=llm_fn,
        )
    generator_ms = (time.perf_counter() - t_gen) * 1000.0
    return _gan_thoi_gian(
        out, rewriter_ms=rewriter_ms, retriever_ms=retriever_ms, generator_ms=generator_ms, t0=t0
    )


# Alias phục vụ `src/tinh_so/ket_noi.py`.
xu_ly_hieu_cau_v2 = dinh_tuyen
