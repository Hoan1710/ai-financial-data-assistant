"""Cầu nối v1 & v2: chuyển yêu cầu, Provenance Auto-Tracker và Self-Correction Loop."""

from __future__ import annotations

import ast
import importlib
import time
from typing import Any, Callable

import pandas as pd

from src.hieu_cau.doc_cau_hoi import MA_MAC_DINH, doc_cau_hoi

from .du_lieu import nap_danh_muc_chi_tieu
from .sandbox_pandas import SecurityError, chuan_hoa_ket_qua, thuc_thi_sandbox
from .tra_loi import (
    COT_NGUON,
    COT_NGUON_TUY_CHON,
    COT_SO,
    _kiem_tra_du_lieu,
    _tao_phan_hoi,
    tra_loi,
)


_ANH_XA_COT_CHI_TIEU = {
    "roe": ("loi_nhuan_sau_thue", "von_chu_so_huu"),
    "roe_pct": ("loi_nhuan_sau_thue", "von_chu_so_huu"),
    "roa": ("loi_nhuan_sau_thue", "tong_tai_san"),
    "roa_pct": ("loi_nhuan_sau_thue", "tong_tai_san"),
    "bien_lai_gop": ("doanh_thu_thuan", "loi_nhuan_gop"),
    "bien_lai_gop_pct": ("doanh_thu_thuan", "loi_nhuan_gop"),
    "bien_gop_pct": ("doanh_thu_thuan", "loi_nhuan_gop"),
    "bien_goc_pct": ("doanh_thu_thuan", "loi_nhuan_gop"),
    "bien_sau_pct": ("doanh_thu_thuan", "loi_nhuan_gop"),
    "chenh_bien_diem_pct": ("doanh_thu_thuan", "loi_nhuan_gop"),
    "bien_rong": ("doanh_thu_thuan", "loi_nhuan_sau_thue"),
    "bien_rong_pct": ("doanh_thu_thuan", "loi_nhuan_sau_thue"),
    "bien_loi_nhuan_rong_pct": ("doanh_thu_thuan", "loi_nhuan_sau_thue"),
    "no_tren_vcsh": ("no_phai_tra", "von_chu_so_huu"),
    "no_tren_vcsh_lan": ("no_phai_tra", "von_chu_so_huu"),
    "de_lan": ("no_phai_tra", "von_chu_so_huu"),
    "no_tren_tai_san_pct": ("no_phai_tra", "tong_tai_san"),
    "cfo_tren_lnst_lan": ("tien_thuan_hdkd", "loi_nhuan_sau_thue"),
    "vong_quay_ton_kho_lan": ("doanh_thu_thuan", "hang_ton_kho"),
}


def chuyen_yeu_cau(phan_hoi_hieu_cau, so_hang=None):
    """Chuyển dict theo mẫu `huong-de-xuat-0.1` sang yêu cầu của `tra_loi`."""
    if not isinstance(phan_hoi_hieu_cau, dict):
        raise ValueError("Phản hồi hiểu câu phải là dict.")

    trang_thai = phan_hoi_hieu_cau.get("trang_thai")
    thong_diep = phan_hoi_hieu_cau.get("thong_diep")
    if trang_thai == "can_hoi_lai":
        return {
            "can_hoi_lai": True,
            "cau_hoi_lam_ro": thong_diep or "Bạn vui lòng làm rõ yêu cầu.",
        }
    if trang_thai == "ngoai_pham_vi":
        return {
            "ngoai_pham_vi": True,
            "thong_bao": thong_diep or "Yêu cầu nằm ngoài phạm vi hỗ trợ.",
        }
    if trang_thai != "san_sang" or not isinstance(phan_hoi_hieu_cau.get("yeu_cau"), dict):
        raise ValueError("Phản hồi hiểu câu chưa ở trạng thái sẵn sàng.")

    yc = phan_hoi_hieu_cau["yeu_cau"]
    phep = yc.get("phep")
    cac_ma = list(yc.get("ma") or [])
    chi_tieu_ds = yc.get("chi_tieu") or []
    nam = yc.get("nam")
    nam_goc = yc.get("nam_goc")
    don_vi_tien = yc.get("don_vi_tien")

    ket_qua = {"cac_ma": cac_ma, "nam": nam}
    if don_vi_tien is not None:
        ket_qua["don_vi_hien_thi"] = don_vi_tien

    if phep in {"tra_cuu", "so_sanh"}:
        ket_qua["phep_tinh"] = phep
        ket_qua["chi_tieu"] = chi_tieu_ds[0]
        return ket_qua

    if phep == "xep_hang_giam":
        ket_qua["phep_tinh"] = "xep_hang"
        ket_qua["chi_tieu"] = chi_tieu_ds[0]
        ket_qua["so_hang"] = so_hang if so_hang is not None else len(cac_ma)
        return ket_qua

    if phep in {"tang_giam_tien", "tang_giam_phan_tram"}:
        ket_qua["phep_tinh"] = "tang_truong"
        ket_qua["chi_tieu"] = chi_tieu_ds[0]
        ket_qua["nam_goc"] = nam_goc
        ket_qua["kieu_tang_giam"] = "tien" if phep == "tang_giam_tien" else "phan_tram"
        return ket_qua

    if phep == "loc_dieu_kien":
        ds_dk = list(yc.get("dieu_kien") or [])
        dieu_kien = set(ds_dk)
        if dieu_kien == {"lnst_duong", "tien_kinh_doanh_am"}:
            ket_qua["phep_tinh"] = "lai_duong_tien_am"
            return ket_qua
        if dieu_kien == {"doanh_thu_tang", "ty_le_lai_gop_giam"}:
            ket_qua["phep_tinh"] = "doanh_thu_tang_bien_giam"
            ket_qua["nam_goc"] = nam_goc
            return ket_qua
        if ds_dk:
            ket_qua["phep_tinh"] = "loc_dieu_kien"
            ket_qua["dieu_kien"] = ds_dk
            if nam_goc is not None:
                ket_qua["nam_goc"] = nam_goc
            return ket_qua
        return {
            "ngoai_pham_vi": True,
            "thong_bao": "Yêu cầu lọc chưa có điều kiện cụ thể.",
        }

    raise ValueError(f"Chưa hỗ trợ phép tính: {phep}")


def xu_ly_cau_hoi(
    cau_hoi,
    so_lieu,
    nguon,
    ban_du_lieu,
    *,
    ma_dang_chon=None,
    yeu_cau_truoc=None,
    bat_dau_lai=False,
    ma_hop_le=MA_MAC_DINH,
    so_hang=None,
):
    """Chạy trọn luồng v1 (`M0`) từ câu hỏi tiếng Việt đến kết quả Pandas và nguồn."""
    phan_hoi = doc_cau_hoi(
        cau_hoi,
        ma_dang_chon=ma_dang_chon,
        yeu_cau_truoc=yeu_cau_truoc,
        bat_dau_lai=bat_dau_lai,
        ma_hop_le=ma_hop_le,
    )
    yeu_cau_tinh = chuyen_yeu_cau(phan_hoi, so_hang=so_hang)
    ket_qua = tra_loi(yeu_cau_tinh, so_lieu, nguon, ban_du_lieu)
    return {"hieu_cau": phan_hoi, "ket_qua": ket_qua}


def _them_khong_trung(danh_sach: list[Any], gia_tri: Any) -> None:
    if gia_tri not in danh_sach:
        danh_sach.append(gia_tri)


def truy_vet_nguon(
    so_lieu: pd.DataFrame,
    nguon: pd.DataFrame,
    pham_vi_su_dung: dict[str, Any] | None,
    bang: list[dict[str, Any]],
    pandas_code: str | None,
) -> dict[str, Any]:
    """Provenance Auto-Tracker: tự động truy vết nguồn PDF và độ phủ cho mã Pandas tự do.

    Kết hợp 3 nguồn độc lập:
    1. `pham_vi_su_dung` do `src/hieu_cau/` trả về.
    2. Giá trị `ma`, `nam`, `nam_goc` và tên cột xuất hiện trong `bang`.
    3. Hằng số trong cây AST của `pandas_code` khớp danh mục hợp lệ.
    """
    ma_trong_bang = {str(x).strip().upper() for x in so_lieu["ma"].dropna().tolist()}
    nam_trong_bang = {int(x) for x in so_lieu["nam"].dropna().tolist()}
    chi_tieu_hop_le = set(nap_danh_muc_chi_tieu()) | {
        str(x).strip() for x in so_lieu["chi_tieu"].dropna().tolist()
    }

    cac_ma: list[str] = []
    cac_nam: list[int] = []
    cac_chi_tieu: list[str] = []

    # Nguồn 1: pham_vi_su_dung từ tầng NLP
    if isinstance(pham_vi_su_dung, dict):
        for ma in pham_vi_su_dung.get("ma") or []:
            if isinstance(ma, str) and ma.strip():
                _them_khong_trung(cac_ma, ma.strip().upper())
        for nam in pham_vi_su_dung.get("nam") or []:
            if isinstance(nam, int) and not isinstance(nam, bool) and 1900 <= nam <= 2200:
                _them_khong_trung(cac_nam, nam)
        for ct in pham_vi_su_dung.get("chi_tieu") or []:
            if isinstance(ct, str) and ct.strip() in chi_tieu_hop_le:
                _them_khong_trung(cac_chi_tieu, ct.strip())

    # Nguồn 2: giá trị và tên cột trong bảng kết quả
    for dong in bang or []:
        if not isinstance(dong, dict):
            continue
        for khoa_ma in ("ma", "ma_ck"):
            val = dong.get(khoa_ma)
            if isinstance(val, str) and val.strip():
                _them_khong_trung(cac_ma, val.strip().upper())
        for khoa_nam in ("nam", "nam_goc"):
            val = dong.get(khoa_nam)
            if isinstance(val, int) and not isinstance(val, bool) and 1900 <= val <= 2200:
                _them_khong_trung(cac_nam, val)
        for cot in dong.keys():
            cot_chuan = str(cot).strip()
            if cot_chuan in chi_tieu_hop_le:
                _them_khong_trung(cac_chi_tieu, cot_chuan)
            elif cot_chuan.endswith("_dong") and cot_chuan[:-5] in chi_tieu_hop_le:
                _them_khong_trung(cac_chi_tieu, cot_chuan[:-5])
            elif cot_chuan.lower() in _ANH_XA_COT_CHI_TIEU:
                for ct_goc in _ANH_XA_COT_CHI_TIEU[cot_chuan.lower()]:
                    if ct_goc in chi_tieu_hop_le:
                        _them_khong_trung(cac_chi_tieu, ct_goc)

    # Nguồn 3: hằng số trong cây AST của pandas_code
    if isinstance(pandas_code, str) and pandas_code.strip():
        try:
            tree = ast.parse(pandas_code)
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant):
                    if isinstance(node.value, str):
                        val = node.value.strip()
                        if val.upper() in ma_trong_bang:
                            _them_khong_trung(cac_ma, val.upper())
                        if val in chi_tieu_hop_le:
                            _them_khong_trung(cac_chi_tieu, val)
                    elif isinstance(node.value, int) and not isinstance(node.value, bool):
                        if node.value in nam_trong_bang:
                            _them_khong_trung(cac_nam, node.value)
        except SyntaxError:
            pass

    if not cac_ma:
        cac_ma = sorted(ma_trong_bang)
    if not cac_nam:
        cac_nam = sorted(nam_trong_bang)
    if not cac_chi_tieu:
        cac_chi_tieu = sorted(chi_tieu_hop_le & set(so_lieu["chi_tieu"].dropna().tolist()))

    loc = (
        so_lieu["ma"].isin(cac_ma)
        & so_lieu["nam"].isin(cac_nam)
        & so_lieu["chi_tieu"].isin(cac_chi_tieu)
    )
    if "pham_vi" in so_lieu.columns:
        loc = loc & so_lieu["pham_vi"].eq("hop_nhat")
    duoc_chon = so_lieu.loc[loc].copy()

    so_lieu_da_dung = duoc_chon[sorted(COT_SO)].to_dict("records")
    cot_nguon_xuat = sorted(COT_NGUON) + [
        c for c in COT_NGUON_TUY_CHON if c in nguon.columns
    ]
    nguon_chon = nguon.loc[nguon["ma_nguon"].isin(duoc_chon["ma_nguon"]), cot_nguon_xuat].copy()
    for c in COT_NGUON_TUY_CHON:
        if c in nguon_chon.columns:
            nguon_chon[c] = nguon_chon[c].fillna("")
    nguon_da_dung = nguon_chon.to_dict("records")

    co_san = set(zip(duoc_chon["ma"], duoc_chon["nam"], duoc_chon["chi_tieu"]))
    cac_ma_da_kiem: list[str] = []
    thieu_du_lieu: list[dict[str, Any]] = []
    for ma in cac_ma:
        thieu = [
            {"nam": ky, "chi_tieu": ct}
            for ky in cac_nam
            for ct in cac_chi_tieu
            if (ma, ky, ct) not in co_san
        ]
        if thieu:
            thieu_du_lieu.append({"ma": ma, "cac_o": thieu})
        else:
            cac_ma_da_kiem.append(ma)

    return {
        "so_lieu_da_dung": so_lieu_da_dung,
        "nguon": nguon_da_dung,
        "cac_ma_da_kiem": cac_ma_da_kiem,
        "do_phu": {"du": len(cac_ma_da_kiem), "tong": len(cac_ma)},
        "thieu_du_lieu": thieu_du_lieu,
    }


def _gan_truong_v2(
    ket_qua: dict[str, Any],
    *,
    che_do_nlp: str,
    cau_hoi_viet_lai: str,
    pandas_code: str | None,
    so_vong_sua: int,
    t0: float,
) -> dict[str, Any]:
    ket_qua["che_do_nlp"] = che_do_nlp
    ket_qua["cau_hoi_viet_lai"] = cau_hoi_viet_lai
    ket_qua["pandas_code"] = pandas_code
    ket_qua["so_vong_sua"] = so_vong_sua
    ket_qua["thoi_gian_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
    return ket_qua


def _tai_bo_dinh_tuyen_mac_dinh() -> Callable[..., dict[str, Any]] | None:
    try:
        mod = importlib.import_module("src.hieu_cau.bo_dinh_tuyen")
    except ImportError:
        return None
    for ten_ham in ("dinh_tuyen", "xu_ly_hieu_cau_v2", "doc_cau_hoi_v2"):
        fn = getattr(mod, ten_ham, None)
        if callable(fn):
            return fn
    return None


def _tai_sua_code_mac_dinh() -> Callable[..., Any] | None:
    try:
        mod = importlib.import_module("src.hieu_cau.sinh_pandas")
    except ImportError:
        return None
    fn = getattr(mod, "sua_code_pandas", None)
    return fn if callable(fn) else None


def _boc_ket_qua_m0(cau_hoi: str, phan_hoi_v1: dict[str, Any]) -> dict[str, Any]:
    yc = phan_hoi_v1.get("yeu_cau")
    pham_vi = None
    don_vi = None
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
        "phien_ban_mau": "nlp-v2.0",
        "che_do": "rule",
        "cau_hoi_goc": cau_hoi,
        "cau_hoi_viet_lai": cau_hoi,
        "trang_thai": phan_hoi_v1.get("trang_thai"),
        "truong_can_lam_ro": list(phan_hoi_v1.get("truong_can_lam_ro") or []),
        "thong_diep": phan_hoi_v1.get("thong_diep"),
        "don_vi_hien_thi": don_vi,
        "pham_vi_su_dung": pham_vi,
        "pandas_code": None,
        "yeu_cau": yc,
    }


def xu_ly_cau_hoi_v2(
    cau_hoi: str,
    so_lieu: pd.DataFrame,
    nguon: pd.DataFrame,
    ban_du_lieu: str,
    *,
    ma_dang_chon: list[str] | None = None,
    lich_su: list[dict[str, Any]] | None = None,
    yeu_cau_truoc: dict[str, Any] | None = None,
    bat_dau_lai: bool = False,
    che_do: str = "hybrid",
    ma_hop_le: list[str] | tuple[str, ...] = MA_MAC_DINH,
    so_hang: int | None = None,
    timeout_s: float = 3.0,
    use_subprocess: bool = False,
    max_vong_sua: int = 2,
    bo_dinh_tuyen_fn: Callable[..., dict[str, Any]] | None = None,
    sua_code_fn: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Luồng Neuro-Symbolic v2 đầy đủ: Router → Sandbox + Self-Correction (2 vòng) → Provenance."""
    t0 = time.perf_counter()

    router_fn = bo_dinh_tuyen_fn or _tai_bo_dinh_tuyen_mac_dinh()
    if che_do == "rule" or router_fn is None:
        phan_hoi_v1 = doc_cau_hoi(
            cau_hoi,
            ma_dang_chon=ma_dang_chon,
            yeu_cau_truoc=yeu_cau_truoc,
            bat_dau_lai=bat_dau_lai,
            ma_hop_le=ma_hop_le,
        )
        phan_hoi_nlp = _boc_ket_qua_m0(cau_hoi, phan_hoi_v1)
    else:
        phan_hoi_nlp = router_fn(
            cau_hoi=cau_hoi,
            ma_dang_chon=ma_dang_chon,
            lich_su=lich_su,
            yeu_cau_truoc=yeu_cau_truoc,
            bat_dau_lai=bat_dau_lai,
            che_do=che_do,
            ma_hop_le=ma_hop_le,
        )

    che_do_thuc_te = str(phan_hoi_nlp.get("che_do") or che_do)
    cau_hoi_viet_lai = str(phan_hoi_nlp.get("cau_hoi_viet_lai") or cau_hoi)
    trang_thai_nlp = phan_hoi_nlp.get("trang_thai")
    thong_diep = phan_hoi_nlp.get("thong_diep")
    pandas_code = phan_hoi_nlp.get("pandas_code")
    pham_vi = phan_hoi_nlp.get("pham_vi_su_dung")

    # 1. Hỏi lại hoặc Ngoài phạm vi
    if trang_thai_nlp in {"can_hoi_lai", "ngoai_pham_vi"}:
        yeu_cau_tinh = chuyen_yeu_cau(phan_hoi_nlp, so_hang=so_hang)
        ket_qua = tra_loi(yeu_cau_tinh, so_lieu, nguon, ban_du_lieu)
        _gan_truong_v2(
            ket_qua,
            che_do_nlp=che_do_thuc_te,
            cau_hoi_viet_lai=cau_hoi_viet_lai,
            pandas_code=None,
            so_vong_sua=0,
            t0=t0,
        )
        return {"hieu_cau": phan_hoi_nlp, "ket_qua": ket_qua}

    # 2. Chế độ M0 (rule) — bảo toàn 100% luồng v1
    if che_do_thuc_te == "rule" or (not pandas_code and isinstance(phan_hoi_nlp.get("yeu_cau"), dict)):
        yeu_cau_tinh = chuyen_yeu_cau(phan_hoi_nlp, so_hang=so_hang)
        ket_qua = tra_loi(yeu_cau_tinh, so_lieu, nguon, ban_du_lieu)
        _gan_truong_v2(
            ket_qua,
            che_do_nlp="rule",
            cau_hoi_viet_lai=cau_hoi_viet_lai,
            pandas_code=None,
            so_vong_sua=0,
            t0=t0,
        )
        return {"hieu_cau": phan_hoi_nlp, "ket_qua": ket_qua}

    # 3. Kiểm tra hợp lệ dữ liệu đầu vào trước khi chạy M1 / M3 / M4
    yeu_cau_tom_tat = {
        "phep_tinh": "direct_cot" if che_do_thuc_te == "direct_cot" else "text_to_pandas",
        "cau_hoi_viet_lai": cau_hoi_viet_lai,
        "pham_vi_su_dung": pham_vi,
        "don_vi_hien_thi": phan_hoi_nlp.get("don_vi_hien_thi"),
    }
    ket_qua = _tao_phan_hoi(yeu_cau_tom_tat, ban_du_lieu)
    try:
        _kiem_tra_du_lieu(so_lieu, nguon, ban_du_lieu)
    except ValueError as err:
        ket_qua.update(trang_thai="du_lieu_loi", thong_bao=str(err))
        _gan_truong_v2(
            ket_qua,
            che_do_nlp=che_do_thuc_te,
            cau_hoi_viet_lai=cau_hoi_viet_lai,
            pandas_code=pandas_code,
            so_vong_sua=0,
            t0=t0,
        )
        return {"hieu_cau": phan_hoi_nlp, "ket_qua": ket_qua}

    # 4. Chế độ M1 (Direct CoT — chỉ phục vụ Ablation đo Hallucination)
    if che_do_thuc_te == "direct_cot":
        raw_bang = phan_hoi_nlp.get("bang")
        if raw_bang is None and "dap_an" in phan_hoi_nlp:
            raw_bang = phan_hoi_nlp["dap_an"]
        ket_qua["bang"] = chuan_hoa_ket_qua(raw_bang) if raw_bang is not None else []
        ket_qua["thong_bao"] = thong_diep or "Kết quả sinh trực tiếp từ chế độ direct_cot (Ablation)."
        if isinstance(pham_vi, dict):
            ket_qua.update(truy_vet_nguon(so_lieu, nguon, pham_vi, ket_qua["bang"], None))
        _gan_truong_v2(
            ket_qua,
            che_do_nlp="direct_cot",
            cau_hoi_viet_lai=cau_hoi_viet_lai,
            pandas_code=None,
            so_vong_sua=0,
            t0=t0,
        )
        return {"hieu_cau": phan_hoi_nlp, "ket_qua": ket_qua}

    # 5. Chế độ Text-to-Pandas (M3 / M4 / Hybrid) + Self-Correction tối đa `max_vong_sua` vòng
    if not isinstance(pandas_code, str) or not pandas_code.strip():
        ket_qua.update(
            trang_thai="yeu_cau_loi",
            thong_bao="Bộ sinh mã không trả về `pandas_code` hợp lệ.",
        )
        _gan_truong_v2(
            ket_qua,
            che_do_nlp=che_do_thuc_te,
            cau_hoi_viet_lai=cau_hoi_viet_lai,
            pandas_code=None,
            so_vong_sua=0,
            t0=t0,
        )
        return {"hieu_cau": phan_hoi_nlp, "ket_qua": ket_qua}

    sua_fn = sua_code_fn or _tai_sua_code_mac_dinh()
    code_hien_tai = pandas_code
    pham_vi_hien_tai = pham_vi
    so_vong_sua = 0
    loi_cuoi: str | None = None
    bang_ket_qua: list[dict[str, Any]] | None = None

    schema_info = {
        "cot_hop_le": list(so_lieu.columns),
        "chi_tieu_hop_le": sorted(nap_danh_muc_chi_tieu()),
        "ma_hop_le": sorted({str(x).strip().upper() for x in so_lieu["ma"].dropna().tolist()}),
        "nam_hop_le": sorted({int(x) for x in so_lieu["nam"].dropna().tolist()}),
    }

    for vong in range(max_vong_sua + 1):
        try:
            bang_ket_qua = thuc_thi_sandbox(
                code_hien_tai,
                so_lieu,
                timeout_s=timeout_s,
                use_subprocess=use_subprocess,
            )
            loi_cuoi = None
            break
        except (
            SecurityError,
            SyntaxError,
            KeyError,
            TypeError,
            ValueError,
            ZeroDivisionError,
            TimeoutError,
            RuntimeError,
            Exception,
        ) as err:
            loi_cuoi = f"{type(err).__name__}: {err}"[:500]
            if vong < max_vong_sua and sua_fn is not None:
                ket_qua_sua = sua_fn(
                    cau_hoi_viet_lai,
                    code_hien_tai,
                    loi_cuoi,
                    schema_info,
                    backend=che_do_thuc_te,
                )
                so_vong_sua += 1
                if isinstance(ket_qua_sua, dict) and ket_qua_sua.get("pandas_code"):
                    code_hien_tai = ket_qua_sua["pandas_code"]
                    if isinstance(ket_qua_sua.get("pham_vi_su_dung"), dict):
                        pham_vi_hien_tai = ket_qua_sua["pham_vi_su_dung"]
                elif isinstance(ket_qua_sua, str) and ket_qua_sua.strip():
                    code_hien_tai = ket_qua_sua
                else:
                    break
            else:
                break

    if loi_cuoi is not None or bang_ket_qua is None:
        ket_qua.update(
            trang_thai="yeu_cau_loi",
            thong_bao=f"Không thể thực thi mã Pandas sau {so_vong_sua} vòng tự sửa: {loi_cuoi}",
        )
        _gan_truong_v2(
            ket_qua,
            che_do_nlp=che_do_thuc_te,
            cau_hoi_viet_lai=cau_hoi_viet_lai,
            pandas_code=code_hien_tai,
            so_vong_sua=so_vong_sua,
            t0=t0,
        )
        return {"hieu_cau": phan_hoi_nlp, "ket_qua": ket_qua}

    truy_vet = truy_vet_nguon(so_lieu, nguon, pham_vi_hien_tai, bang_ket_qua, code_hien_tai)
    ket_qua["bang"] = bang_ket_qua
    ket_qua.update(truy_vet)
    ket_qua["buoc_tinh"].append({
        "phep_tinh": "text_to_pandas",
        "pandas": code_hien_tai,
        "so_vong_sua": so_vong_sua,
    })
    if ket_qua["thieu_du_lieu"]:
        ket_qua["trang_thai"] = "thieu_du_lieu"
        ket_qua["thong_bao"] = "Kết quả chỉ xét các mã có đủ số. Xem danh sách ô thiếu."
    elif not ket_qua["bang"]:
        ket_qua["thong_bao"] = "Đã kiểm tra đủ các mã đã chọn, không có mã thỏa điều kiện."
    else:
        ket_qua["thong_bao"] = "Kết quả thực thi từ mã Pandas đã kiểm chứng nguồn."

    _gan_truong_v2(
        ket_qua,
        che_do_nlp=che_do_thuc_te,
        cau_hoi_viet_lai=cau_hoi_viet_lai,
        pandas_code=code_hien_tai,
        so_vong_sua=so_vong_sua,
        t0=t0,
    )
    return {"hieu_cau": phan_hoi_nlp, "ket_qua": ket_qua}
