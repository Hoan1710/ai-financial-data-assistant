"""Quản lý bản dữ liệu, phiên hỏi đáp nối tiếp và ánh xạ nguồn PDF cục bộ."""

from __future__ import annotations

from collections import OrderedDict
from copy import deepcopy
import csv
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import threading
from typing import Any
from urllib.parse import unquote

import pandas as pd

import src.tinh_so as tinh_so
from src.hieu_cau.bo_dinh_tuyen import dinh_tuyen as dinh_tuyen_mac_dinh
from src.phieu.loi_nhan_xet import tao_cau_chot
from src.tinh_so import nap_danh_muc_ma, nap_du_lieu, xu_ly_cau_hoi
from src.tinh_so.chay_thu import tao_du_lieu_mau

from .tai_lieu_tai_len import (
    UPLOAD_DIR,
    TaiLieuDaTai,
    cap_nhat_tai_lieu_da_tai,
    chuan_hoa_cau_hoi_tai_lieu,
    la_cau_hoi_noi_dung_tai_lieu,
    tao_bo_dinh_tuyen_ho_tro_tai_lieu,
    tra_loi_tren_tai_lieu_bat_ky,
    xu_ly_tai_lieu_tai_len,
)


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
PDF_DIR = DATA_DIR / "BCTC_raw_pdf"

TEN_CHI_TIEU = {
    "doanh_thu_thuan": "Doanh thu thuần",
    "loi_nhuan_gop": "Lợi nhuận gộp",
    "loi_nhuan_sau_thue": "Lợi nhuận sau thuế",
    "tien_thuan_hdkd": "Tiền thuần từ hoạt động kinh doanh",
    "tong_tai_san": "Tổng tài sản",
    "no_phai_tra": "Nợ phải trả",
    "von_chu_so_huu": "Vốn chủ sở hữu",
    "hang_ton_kho": "Hàng tồn kho",
}

TEN_PHEP_TINH = {
    "tra_cuu": "Tra cứu số liệu",
    "so_sanh": "So sánh doanh nghiệp",
    "xep_hang": "Xếp hạng trong danh sách đã chọn",
    "tang_truong": "Tăng / giảm qua hai năm",
    "lai_duong_tien_am": "Lãi sau thuế dương nhưng tiền HĐKD âm",
    "doanh_thu_tang_bien_giam": "Doanh thu tăng nhưng tỷ lệ lãi gộp giảm",
    "loc_dieu_kien": "Lọc doanh nghiệp theo điều kiện",
    "text_to_pandas": "Phân tích Pandas (Text-to-Pandas)",
    "direct_cot": "Direct CoT (Ablation)",
    "document_grounded_qa": "Đối chiếu trực tiếp tài liệu tải lên",
}

CAC_CHE_DO_NLP = [
    {
        "id": "hybrid",
        "nhan": "Hybrid",
        "nhan_ngan": "Hybrid · Tự động",
        "badge": "Mặc định",
        "mo_ta": "Tự động chọn Rule nhanh (<5ms) cho câu chuẩn, QLoRA 3B / LLM cho câu phức tạp & đa bước.",
    },
    {
        "id": "qlora_local",
        "nhan": "QLoRA 3B Local",
        "nhan_ngan": "QLoRA 3B · Offline",
        "badge": "Offline",
        "mo_ta": "Chạy 100% nội bộ qua Ollama (vnfin-3b), bảo mật dữ liệu doanh nghiệp.",
    },
    {
        "id": "llm_api",
        "nhan": "LLM Text-to-Pandas",
        "nhan_ngan": "LLM API · Pandas",
        "badge": "Cloud API",
        "mo_ta": "Sinh mã Pandas nâng cao qua Gemini / OpenAI API kết hợp AST Sandbox.",
    },
    {
        "id": "rule",
        "nhan": "Rule-based Baseline (M0)",
        "nhan_ngan": "Rule M0 · <5ms",
        "badge": "Baseline",
        "mo_ta": "Bộ phân tích từ khóa v1 siêu nhẹ, ổn định cho các mẫu câu tra cứu & lọc cơ bản.",
    },
]

GOI_Y_THEO_BAN = {
    "that": [
        "Trong MWG, FRT, PNJ, DGW năm 2025, mã nào vẫn có LNST dương mà tiền kinh doanh lại âm?",
        "Tính ROE và tỷ lệ Nợ/VCSH của MWG, FRT, PNJ, DGW năm 2025.",
        "So LNST năm 2025 của MWG với PNJ: bên nào cao hơn và cách nhau mấy tỷ?",
        "Giữa PNJ và MWG, mã nào năm 2024 bán được nhiều doanh thu thuần hơn năm 2023 nhưng tỷ lệ lãi gộp trên doanh thu thuần lại thấp đi?",
    ],
    "minh_hoa": [
        "Trong A năm 2025, công ty nào có LNST dương nhưng tiền kinh doanh âm?",
        "Doanh thu thuần của A năm 2025 tăng bao nhiêu phần trăm so với 2024?",
        "Trong A năm 2025, công ty nào doanh thu thuần tăng so với 2024 nhưng tỷ lệ lãi gộp giảm?",
        "A năm 2025 có lãi sau thuế bao nhiêu?",
    ],
}


def doc_danh_muc_day_du(duong_dan: Path | None = None) -> dict[str, Any]:
    """Đọc tên hiển thị công ty và chỉ tiêu từ `data/danh_muc.csv`."""
    tep = duong_dan or (DATA_DIR / "danh_muc.csv")
    cong_ty: list[dict[str, str]] = []
    chi_tieu: list[dict[str, str]] = []
    if not tep.exists():
        return {"cong_ty": cong_ty, "chi_tieu": chi_tieu}

    with tep.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            loai = (row.get("loai") or "").strip()
            item = {
                "ma": (row.get("ma_chuan") or "").strip(),
                "ten": (row.get("ten_hien_thi") or "").strip(),
                "ghi_chu": (row.get("ghi_chu") or "").strip(),
            }
            if loai == "cong_ty" and item["ma"]:
                cong_ty.append(item)
            elif loai == "chi_tieu" and item["ma"]:
                chi_tieu.append(item)
    return {"cong_ty": cong_ty, "chi_tieu": chi_tieu}


def liet_ke_ban_du_lieu() -> list[dict[str, Any]]:
    """Tự phát hiện các bản dữ liệu thật `data/v*` (ưu tiên bản mới nhất) và `MINH_HOA_v1`."""
    cac_ban: list[dict[str, Any]] = []
    if DATA_DIR.exists():
        thu_muc_v = sorted(
            [
                p for p in DATA_DIR.iterdir()
                if p.is_dir()
                and p.name.startswith("v")
                and (p / "so_lieu.csv").exists()
                and (p / "nguon.csv").exists()
            ],
            key=lambda p: (int(p.name[1:]) if p.name[1:].isdigit() else -1, p.name),
            reverse=True,
        )
        for p in thu_muc_v:
            cac_ban.append({
                "id": p.name,
                "nhan": f"{p.name} · Dữ liệu BCTC thật",
                "loai": "that",
                "thu_muc": str(p),
            })

    cac_ban.append({
        "id": "MINH_HOA_v1",
        "nhan": "MINH_HOA_v1 · Công ty A (mẫu AGENTS.md)",
        "loai": "minh_hoa",
        "thu_muc": "",
    })
    return cac_ban


def tim_pdf_cuc_bo(duong_dan: str, ma_nguon: str = "", tep_pdf_cuc_bo: str = "") -> str | None:
    """Tìm tệp PDF tương ứng trong `data/BCTC_raw_pdf/` hoặc `data/tmp_pages/uploads/` để mở offline."""
    ten_chi_dinh = unquote(Path(tep_pdf_cuc_bo.strip()).name) if tep_pdf_cuc_bo.strip() else ""
    for thu_muc in (UPLOAD_DIR, PDF_DIR):
        if not thu_muc.exists():
            continue
        if ten_chi_dinh and (thu_muc / ten_chi_dinh).is_file():
            return ten_chi_dinh
        ten_goc = unquote(Path(duong_dan.split("?")[0]).name)
        for ten in (ten_goc, f"{ten_goc}.pdf"):
            if ten and (thu_muc / ten).is_file():
                return ten

    if not PDF_DIR.exists():
        return None

    # Dự phòng cho các tệp DGW đặt tên tiếng Việt theo năm trong thư mục raw.
    if ma_nguon.startswith("DGW_"):
        parts = ma_nguon.split("_")
        if len(parts) >= 2 and parts[1].isdigit():
            nam = parts[1]
            for f in PDF_DIR.iterdir():
                if f.is_file() and nam in f.name and "báo-cáo-tài-chính" in f.name.lower():
                    return f.name
    return None


def _tom_tat_bang_ngan(ket_qua: dict[str, Any]) -> str:
    """Sinh tóm tắt 1-2 dòng ngắn gọn cho ConvFinQA Rewriter."""
    bang = ket_qua.get("bang") or []
    thong_bao = str(ket_qua.get("thong_bao") or "").strip()
    if not bang:
        return thong_bao or str(ket_qua.get("trang_thai") or "")
    ma_list = [str(r.get("ma")) for r in bang[:6] if isinstance(r, dict) and r.get("ma")]
    if ma_list:
        return f"{thong_bao} (Mã: {', '.join(ma_list)})".strip()
    return thong_bao


class PhienLamViec:
    """Lưu trạng thái hỏi nối tiếp và snapshot từng lượt trả lời."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.ban_mac_dinh = liet_ke_ban_du_lieu()[0]["id"]
        self.ban_hien_tai = self.ban_mac_dinh
        self.yeu_cau_truoc: dict[str, Any] | None = None
        self.lich_su_hoi_thoai: list[dict[str, Any]] = []
        self.luot_tiep_theo = 1
        self.lich_su_luot: dict[int, dict[str, Any]] = {}
        self._bo_dem_ban: dict[str, tuple[Any, Any, list[str]]] = {}
        self.tai_lieu_da_tai: OrderedDict[str, TaiLieuDaTai] = OrderedDict()
        self._cache_ket_qua: dict[tuple[Any, ...], dict[str, Any]] = {}

    def _nap_ban_goc(self, ban_du_lieu: str) -> tuple[Any, Any, list[str]]:
        if ban_du_lieu in self._bo_dem_ban:
            return self._bo_dem_ban[ban_du_lieu]

        if ban_du_lieu == "MINH_HOA_v1":
            so_lieu, nguon = tao_du_lieu_mau()
            ma_hop_le = ["A"]
        else:
            thu_muc = DATA_DIR / ban_du_lieu
            if not (thu_muc / "so_lieu.csv").exists():
                raise ValueError(f"Không tìm thấy bản dữ liệu '{ban_du_lieu}'.")
            so_lieu, nguon = nap_du_lieu(thu_muc)
            danh_muc_path = DATA_DIR / "danh_muc.csv"
            if danh_muc_path.exists():
                ma_hop_le = nap_danh_muc_ma(danh_muc_path)
            else:
                ma_hop_le = sorted(so_lieu["ma"].unique().tolist())

        self._bo_dem_ban[ban_du_lieu] = (so_lieu, nguon, ma_hop_le)
        return so_lieu, nguon, ma_hop_le

    def _nap_ban(self, ban_du_lieu: str) -> tuple[Any, Any, list[str]]:
        docs = list(self.tai_lieu_da_tai.values())
        if ban_du_lieu == "TAI_LIEU_RIENG":
            if not docs:
                return self._nap_ban_goc(self.ban_mac_dinh)
            so_parts: list[pd.DataFrame] = []
            ng_parts: list[pd.DataFrame] = []
            ma_hop_le: list[str] = []
            for doc in docs:
                if doc.ma_ck not in ma_hop_le:
                    ma_hop_le.append(doc.ma_ck)
                s_df, n_df = doc.tao_bang_so_lieu_va_nguon("TAI_LIEU_RIENG")
                if not s_df.empty:
                    so_parts.append(s_df)
                    ng_parts.append(n_df)
            so_cols = ["ma", "nam", "pham_vi", "chi_tieu", "gia_tri_dong", "ma_nguon"]
            ng_cols = ["ma_nguon", "tai_lieu", "duong_dan", "tep_pdf_cuc_bo", "trang", "dong", "cot", "don_vi_goc"]
            so_gop = pd.concat(so_parts, ignore_index=True) if so_parts else pd.DataFrame(columns=so_cols)
            ng_gop = pd.concat(ng_parts, ignore_index=True) if ng_parts else pd.DataFrame(columns=ng_cols)
            if not so_gop.empty:
                so_gop = so_gop.drop_duplicates(subset=["ma", "nam", "pham_vi", "chi_tieu"], keep="last").reset_index(drop=True)
                ng_gop = ng_gop[ng_gop["ma_nguon"].isin(so_gop["ma_nguon"])].drop_duplicates(subset=["ma_nguon"], keep="last").reset_index(drop=True)
            return so_gop, ng_gop, ma_hop_le

        so_goc, ng_goc, ma_goc = self._nap_ban_goc(ban_du_lieu)
        if not docs or ban_du_lieu == "MINH_HOA_v1":
            return so_goc, ng_goc, list(ma_goc)

        so_parts = [so_goc.copy()]
        ng_parts = [ng_goc.copy()]
        ma_hop_le = list(ma_goc)
        for doc in docs:
            if doc.ma_ck not in ma_hop_le:
                ma_hop_le.append(doc.ma_ck)
            s_df, n_df = doc.tao_bang_so_lieu_va_nguon(ban_du_lieu)
            if not s_df.empty:
                so_parts.append(s_df)
                ng_parts.append(n_df)

        so_gop = pd.concat(so_parts, ignore_index=True)
        so_gop = so_gop.drop_duplicates(subset=["ma", "nam", "pham_vi", "chi_tieu"], keep="last").reset_index(drop=True)
        ng_gop = pd.concat(ng_parts, ignore_index=True)
        ng_gop = ng_gop.drop_duplicates(subset=["ma_nguon"], keep="last")
        ng_gop = ng_gop[ng_gop["ma_nguon"].isin(so_gop["ma_nguon"])].reset_index(drop=True)
        return so_gop, ng_gop, ma_hop_le

    def thong_tin_khoi_tao(self, ban_du_lieu: str | None = None) -> dict[str, Any]:
        """Trả cấu hình ban đầu cho màn hình theo bản dữ liệu được chọn (kèm các tài liệu đã tải lên)."""
        with self._lock:
            cac_ban = liet_ke_ban_du_lieu()
            docs = list(self.tai_lieu_da_tai.values())
            if docs:
                cac_ban = [
                    {
                        "id": "TAI_LIEU_RIENG",
                        "nhan": f"Tài liệu tải lên ({len(docs)} tệp riêng)",
                        "loai": "tai_lieu",
                        "thu_muc": str(UPLOAD_DIR),
                    },
                    *cac_ban,
                ]
            id_hop_le = {b["id"] for b in cac_ban}
            if self.ban_hien_tai not in id_hop_le:
                self.ban_hien_tai = self.ban_mac_dinh
            ban_chon = ban_du_lieu if ban_du_lieu in id_hop_le else self.ban_hien_tai
            if ban_chon != self.ban_hien_tai:
                self.ban_hien_tai = ban_chon
                self.yeu_cau_truoc = None
                self.lich_su_hoi_thoai.clear()
                self._cache_ket_qua.clear()

            so_lieu, _, ma_hop_le = self._nap_ban(ban_chon)
            co_ngu_canh = self.yeu_cau_truoc is not None or bool(self.lich_su_hoi_thoai)
            so_luot_ngu_canh = len(self.lich_su_hoi_thoai) or (1 if self.yeu_cau_truoc is not None else 0)

        danh_muc = doc_danh_muc_day_du()
        ten_theo_ma = {c["ma"]: c["ten"] for c in danh_muc["cong_ty"]}
        ma_tai_len_map: dict[str, TaiLieuDaTai] = {}
        for d in docs:
            ten_theo_ma[d.ma_ck] = d.ten_hien_thi
            ma_tai_len_map[d.ma_ck] = d

        ten_chi_tieu = dict(TEN_CHI_TIEU)
        for ct in danh_muc["chi_tieu"]:
            if ct["ma"] and ct["ten"]:
                ten_chi_tieu[ct["ma"]] = ct["ten"]
        if ban_chon == "MINH_HOA_v1":
            ten_theo_ma["A"] = "Công ty A (Ví dụ minh họa AGENTS.md)"

        cac_ma_info = [
            {
                "ma": ma,
                "ten": ten_theo_ma.get(ma, ma),
                "la_tai_lieu_tai_len": ma in ma_tai_len_map,
                "doc_id": ma_tai_len_map[ma].doc_id if ma in ma_tai_len_map else None,
            }
            for ma in ma_hop_le
        ]
        loai_ban = "minh_hoa" if ban_chon == "MINH_HOA_v1" else "that"
        goi_y = list(GOI_Y_THEO_BAN[loai_ban])
        if docs and ban_chon != "MINH_HOA_v1":
            goi_y_doc = docs[-1].tao_goi_y_cau_hoi()
            goi_y = list(dict.fromkeys(goi_y_doc + goi_y))[:4]

        return {
            "cac_ban_du_lieu": cac_ban,
            "ban_dang_chon": ban_chon,
            "so_dong_du_lieu": int(len(so_lieu)),
            "cac_ma": cac_ma_info,
            "cac_che_do": CAC_CHE_DO_NLP,
            "ten_chi_tieu": ten_chi_tieu,
            "ten_phep_tinh": TEN_PHEP_TINH,
            "goi_y_cau_hoi": goi_y,
            "co_ngu_canh_truoc": co_ngu_canh,
            "so_luot_ngu_canh": so_luot_ngu_canh,
            "tai_lieu_da_tai": [d.tom_tat_json() for d in docs],
        }

    def tai_len_tai_lieu(
        self,
        file_name: str,
        file_bytes: bytes,
        *,
        ma_ck: str | None = None,
        ten_hien_thi: str | None = None,
        nam: int | str | None = None,
        trang_quet: str | None = None,
        uu_tien_phuong_thuc: str = "auto",
        vlm_caller: Any = None,
        ocr_fn: Any = None,
    ) -> dict[str, Any]:
        """Nạp tài liệu PDF/Scan/Ảnh/CSV vào phiên làm việc hiện tại."""
        with self._lock:
            _, _, ma_goc = self._nap_ban_goc(self.ban_mac_dinh)
            ma_da_co = set(ma_goc) | {d.ma_ck for d in self.tai_lieu_da_tai.values()}

        doc = xu_ly_tai_lieu_tai_len(
            file_name,
            file_bytes,
            ma_chi_dinh=ma_ck,
            ten_hien_thi=ten_hien_thi,
            nam_chi_dinh=nam,
            trang_quet=trang_quet,
            uu_tien_phuong_thuc=uu_tien_phuong_thuc,
            ma_da_co=ma_da_co,
            vlm_caller=vlm_caller,
            ocr_fn=ocr_fn,
        )
        with self._lock:
            self.tai_lieu_da_tai[doc.doc_id] = doc
            self._cache_ket_qua.clear()
            if self.ban_hien_tai == "MINH_HOA_v1":
                self.ban_hien_tai = self.ban_mac_dinh
        return {
            "ok": True,
            "tai_lieu": doc.tom_tat_json(),
            "khoi_tao": self.thong_tin_khoi_tao(),
        }

    def cap_nhat_tai_lieu(
        self,
        doc_id: str,
        *,
        ma_ck: str | None = None,
        ten_hien_thi: str | None = None,
        nam_chinh: int | str | None = None,
        chi_tieu: dict[str, Any] | None = None,
        don_vi_nhap: str = "dong",
    ) -> dict[str, Any]:
        """Cập nhật Mã, Năm hoặc giá trị 8 chỉ tiêu BCTC của tài liệu đã tải lên."""
        with self._lock:
            doc = self.tai_lieu_da_tai.get(str(doc_id or "").strip())
            if doc is None:
                raise ValueError(f"Không tìm thấy tài liệu mã '{doc_id}' trong phiên hiện tại.")
            cap_nhat_tai_lieu_da_tai(
                doc,
                ma_ck_moi=ma_ck,
                ten_hien_thi_moi=ten_hien_thi,
                nam_chinh_moi=nam_chinh,
                chi_tieu_cap_nhat=chi_tieu,
                don_vi_nhap=don_vi_nhap,
            )
            self._cache_ket_qua.clear()
            tom_tat = doc.tom_tat_json()
        return {
            "ok": True,
            "tai_lieu": tom_tat,
            "khoi_tao": self.thong_tin_khoi_tao(),
        }

    def xoa_tai_lieu(self, doc_id: str) -> dict[str, Any]:
        """Xóa một tài liệu đã tải khỏi phiên làm việc."""
        with self._lock:
            key = str(doc_id or "").strip()
            if key not in self.tai_lieu_da_tai:
                raise ValueError(f"Không tìm thấy tài liệu '{doc_id}'.")
            del self.tai_lieu_da_tai[key]
            self._cache_ket_qua.clear()
            if not self.tai_lieu_da_tai and self.ban_hien_tai == "TAI_LIEU_RIENG":
                self.ban_hien_tai = self.ban_mac_dinh
        return {
            "ok": True,
            "khoi_tao": self.thong_tin_khoi_tao(),
        }

    def danh_sach_tai_lieu(self) -> list[dict[str, Any]]:
        with self._lock:
            return [d.tom_tat_json() for d in self.tai_lieu_da_tai.values()]

    def bat_dau_lai(self) -> dict[str, Any]:
        """Xóa ngữ cảnh lượt trước để bắt đầu lượt tra cứu độc lập."""
        with self._lock:
            self.yeu_cau_truoc = None
            self.lich_su_hoi_thoai.clear()
            self._cache_ket_qua.clear()
            return {"ok": True, "co_ngu_canh_truoc": False, "so_luot_ngu_canh": 0}

    def khoi_phuc_ngu_canh(
        self,
        *,
        ban_du_lieu: str | None = None,
        lich_su_hoi_thoai: list[dict[str, Any]] | None = None,
        yeu_cau_truoc: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Khôi phục ngữ cảnh đa lượt khi người dùng mở lại luồng chat đã lưu sau khi khởi động lại server."""
        with self._lock:
            if ban_du_lieu:
                self.ban_hien_tai = ban_du_lieu
            if isinstance(lich_su_hoi_thoai, list):
                self.lich_su_hoi_thoai = [
                    t for t in lich_su_hoi_thoai if isinstance(t, dict)
                ][-4:]
            if isinstance(yeu_cau_truoc, dict) or yeu_cau_truoc is None:
                self.yeu_cau_truoc = deepcopy(yeu_cau_truoc)
            co_ngu_canh = self.yeu_cau_truoc is not None or bool(self.lich_su_hoi_thoai)
            return {
                "ok": True,
                "ban_dang_chon": self.ban_hien_tai,
                "co_ngu_canh_truoc": co_ngu_canh,
                "so_luot_ngu_canh": len(self.lich_su_hoi_thoai),
            }

    def hoi(
        self,
        cau_hoi: str,
        *,
        ma_dang_chon: list[str] | None = None,
        ban_du_lieu: str | None = None,
        bat_dau_lai: bool = False,
        che_do: str = "hybrid",
    ) -> dict[str, Any]:
        """Thực thi một câu hỏi qua `xu_ly_cau_hoi_v2` và lưu snapshot kết quả."""
        with self._lock:
            ban_dung = ban_du_lieu or self.ban_hien_tai
            if ban_dung != self.ban_hien_tai:
                self.ban_hien_tai = ban_dung
                self.yeu_cau_truoc = None
                self.lich_su_hoi_thoai.clear()
                self._cache_ket_qua.clear()

            so_lieu, nguon, ma_hop_le = self._nap_ban(ban_dung)
            cac_ma_hop_le_set = set(ma_hop_le)
            ds_ma_chon = [
                str(m).strip().upper()
                for m in (ma_dang_chon or [])
                if str(m).strip().upper() in cac_ma_hop_le_set
            ]

            if bat_dau_lai:
                self.yeu_cau_truoc = None
                self.lich_su_hoi_thoai.clear()
                self._cache_ket_qua.clear()

            yeu_cau_truoc_snap = deepcopy(self.yeu_cau_truoc)
            lich_su_snap = deepcopy(self.lich_su_hoi_thoai)
            docs_snap = list(self.tai_lieu_da_tai.values())

            dung_cache = (
                not bat_dau_lai
                and os.getenv("VNFIN_UI_CACHE", "1").strip().lower() not in {"0", "false", "no", "off"}
            )
            docs_sig = tuple(
                (d.doc_id, d.ma_ck, len(d.bctc_cells), getattr(d, "nam_chinh", None))
                for d in docs_snap
            )
            cache_key = (
                ban_dung,
                che_do,
                " ".join(cau_hoi.split()).lower(),
                tuple(ds_ma_chon),
                docs_sig,
                json.dumps(lich_su_snap, ensure_ascii=False, sort_keys=True),
                json.dumps(yeu_cau_truoc_snap, ensure_ascii=False, sort_keys=True),
            )
            cached = deepcopy(self._cache_ket_qua.get(cache_key)) if dung_cache else None

        if cached is not None:
            phan_hoi = cached
        else:
            cau_hoi_xu_ly, doc_lien_quan, nhac_tai_lieu = chuan_hoa_cau_hoi_tai_lieu(cau_hoi, docs_snap)
            docs_theo_pham_vi = [
                d for d in docs_snap
                if not ds_ma_chon or d.ma_ck in ds_ma_chon or (doc_lien_quan and d.doc_id == doc_lien_quan.doc_id)
            ] or docs_snap

            phan_hoi = None

            # Nhánh A: Tài liệu tổng quát (không phải BCTC 8 chỉ tiêu) hoặc câu hỏi trực tiếp về văn bản/tóm tắt/ý kiến kiểm toán
            if docs_snap and ban_dung != "MINH_HOA_v1":
                if (
                    so_lieu.empty
                    or (doc_lien_quan is not None and not doc_lien_quan.bctc_cells)
                    or la_cau_hoi_noi_dung_tai_lieu(cau_hoi)
                ):
                    target_docs = [doc_lien_quan] if doc_lien_quan is not None else docs_theo_pham_vi
                    phan_hoi = tra_loi_tren_tai_lieu_bat_ky(
                        cau_hoi,
                        target_docs,
                        ban_du_lieu=ban_dung,
                        lich_su=lich_su_snap,
                    )

            # Nhánh B: Luồng Neuro-Symbolic Pandas AST Sandbox chuẩn (hỗ trợ cả mã mới tải lên, năm động & offline fallback)
            if phan_hoi is None:
                xu_ly_v2 = getattr(tinh_so, "xu_ly_cau_hoi_v2", None)
                if callable(xu_ly_v2):
                    nam_hop_le = sorted({int(x) for x in so_lieu["nam"].dropna().tolist()}) if not so_lieu.empty else [2025]
                    router_ho_tro = tao_bo_dinh_tuyen_ho_tro_tai_lieu(
                        dinh_tuyen_mac_dinh,
                        nam_hop_le=nam_hop_le,
                    )
                    phan_hoi = xu_ly_v2(
                        cau_hoi_xu_ly,
                        so_lieu,
                        nguon,
                        ban_dung,
                        ma_dang_chon=ds_ma_chon,
                        lich_su=lich_su_snap,
                        yeu_cau_truoc=yeu_cau_truoc_snap,
                        bat_dau_lai=bat_dau_lai,
                        ma_hop_le=ma_hop_le,
                        che_do=che_do,
                        bo_dinh_tuyen_fn=router_ho_tro,
                    )
                else:
                    phan_hoi = xu_ly_cau_hoi(
                        cau_hoi_xu_ly,
                        so_lieu,
                        nguon,
                        ban_dung,
                        ma_dang_chon=ds_ma_chon,
                        yeu_cau_truoc=yeu_cau_truoc_snap,
                        bat_dau_lai=bat_dau_lai,
                        ma_hop_le=ma_hop_le,
                    )

                # Nhánh C: Nếu người dùng đang hỏi về chỉ tiêu/thông tin ngoài 8 chỉ tiêu cố định nhưng có thật trong tài liệu đã tải lên
                if (
                    docs_snap
                    and ban_dung != "MINH_HOA_v1"
                    and phan_hoi["ket_qua"].get("trang_thai") in {"ngoai_pham_vi", "hoi_lai"}
                    and (nhac_tai_lieu or doc_lien_quan is not None or ban_dung == "TAI_LIEU_RIENG")
                ):
                    target_docs = [doc_lien_quan] if doc_lien_quan is not None else docs_theo_pham_vi
                    phan_hoi_doc = tra_loi_tren_tai_lieu_bat_ky(
                        cau_hoi,
                        target_docs,
                        ban_du_lieu=ban_dung,
                        lich_su=lich_su_snap,
                    )
                    if phan_hoi_doc is not None:
                        phan_hoi = phan_hoi_doc

            if dung_cache and (phan_hoi.get("ket_qua") or {}).get("trang_thai") in {
                "tra_loi", "thieu_du_lieu", "khong_du_dieu_kien", "hoi_lai", "ngoai_pham_vi",
            }:
                with self._lock:
                    if len(self._cache_ket_qua) >= 32:
                        self._cache_ket_qua.pop(next(iter(self._cache_ket_qua)))
                    self._cache_ket_qua[cache_key] = deepcopy(phan_hoi)

        hieu_cau = phan_hoi["hieu_cau"]
        ket_qua = phan_hoi["ket_qua"]

        if hieu_cau.get("don_vi_hien_thi") and not ket_qua.get("don_vi_hien_thi"):
            ket_qua["don_vi_hien_thi"] = hieu_cau["don_vi_hien_thi"]
        cau_chot = tao_cau_chot(
            ket_qua,
            str(ket_qua.get("cau_hoi_viet_lai") or hieu_cau.get("cau_hoi_viet_lai") or cau_hoi),
        )
        if cau_chot:
            ket_qua["ket_luan_ngan"] = cau_chot

        nguon_pdf_cuc_bo: dict[str, str] = {}
        for ng in ket_qua.get("nguon") or []:
            ma_ng = str(ng.get("ma_nguon") or "")
            ten_pdf = tim_pdf_cuc_bo(
                str(ng.get("duong_dan") or ""),
                ma_ng,
                str(ng.get("tep_pdf_cuc_bo") or ""),
            )
            if ten_pdf:
                nguon_pdf_cuc_bo[ma_ng] = ten_pdf

        with self._lock:
            # Lưu ngữ cảnh đa lượt cho cả M0 (`yeu_cau`) lẫn v2 (`pham_vi_su_dung`).
            if (
                hieu_cau.get("trang_thai") == "san_sang"
                and ket_qua.get("trang_thai") in {"tra_loi", "thieu_du_lieu", "khong_du_dieu_kien"}
            ):
                yc = hieu_cau.get("yeu_cau") if isinstance(hieu_cau.get("yeu_cau"), dict) else None
                pham_vi = hieu_cau.get("pham_vi_su_dung") if isinstance(hieu_cau.get("pham_vi_su_dung"), dict) else None
                if yc is not None:
                    self.yeu_cau_truoc = deepcopy(yc)
                    ma_da_xet = list(yc.get("ma") or [])
                    nam_ds = [n for n in (yc.get("nam_goc"), yc.get("nam")) if n is not None]
                    chi_tieu_ds = list(yc.get("chi_tieu") or [])
                elif pham_vi is not None:
                    self.yeu_cau_truoc = None
                    ma_da_xet = list(pham_vi.get("ma") or [])
                    nam_ds = list(pham_vi.get("nam") or [])
                    chi_tieu_ds = list(pham_vi.get("chi_tieu") or [])
                else:
                    ma_da_xet, nam_ds, chi_tieu_ds = [], [], []

                if yc is not None or pham_vi is not None:
                    bang = ket_qua.get("bang") or []
                    ma_kq = list(dict.fromkeys(
                        str(r.get("ma")).strip().upper()
                        for r in bang
                        if isinstance(r, dict) and r.get("ma")
                    ))
                    so_lieu_da_dung = ket_qua.get("so_lieu_da_dung") or []
                    if not ma_da_xet:
                        ma_da_xet = list(dict.fromkeys(
                            [str(r.get("ma")).strip().upper() for r in so_lieu_da_dung if isinstance(r, dict) and r.get("ma")]
                            or ma_kq
                            or ds_ma_chon
                        ))
                    if not nam_ds:
                        nam_ds = list(dict.fromkeys(
                            int(r["nam"]) for r in so_lieu_da_dung if isinstance(r, dict) and str(r.get("nam", "")).isdigit()
                        ))
                    if not chi_tieu_ds:
                        chi_tieu_ds = list(dict.fromkeys(
                            str(r["chi_tieu"]) for r in so_lieu_da_dung if isinstance(r, dict) and r.get("chi_tieu")
                        ))
                    self.lich_su_hoi_thoai.append({
                        "cau_hoi_viet_lai": str(
                            ket_qua.get("cau_hoi_viet_lai")
                            or hieu_cau.get("cau_hoi_viet_lai")
                            or cau_hoi
                        ),
                        "ma_da_xet": ma_da_xet,
                        "ma_ket_qua": ma_kq,
                        "nam": nam_ds,
                        "chi_tieu": chi_tieu_ds,
                        "tom_tat_bang": _tom_tat_bang_ngan(ket_qua),
                    })
                    if len(self.lich_su_hoi_thoai) > 4:
                        self.lich_su_hoi_thoai = self.lich_su_hoi_thoai[-4:]

            luot_id = self.luot_tiep_theo
            self.luot_tiep_theo += 1

            ban_ghi = {
                "luot_id": luot_id,
                "thoi_gian_tao": datetime.now(timezone.utc).isoformat(),
                "cau_hoi": cau_hoi,
                "ban_du_lieu": ban_dung,
                "hieu_cau": deepcopy(hieu_cau),
                "ket_qua": deepcopy(ket_qua),
                "nguon_pdf_cuc_bo": nguon_pdf_cuc_bo,
                "co_ngu_canh_truoc": self.yeu_cau_truoc is not None or bool(self.lich_su_hoi_thoai),
                "so_luot_ngu_canh": len(self.lich_su_hoi_thoai) or (1 if self.yeu_cau_truoc is not None else 0),
                "lich_su_ngu_canh": deepcopy(self.lich_su_hoi_thoai),
            }
            self.lich_su_luot[luot_id] = ban_ghi
            return ban_ghi

    def lay_luot(self, luot_id: int) -> dict[str, Any] | None:
        with self._lock:
            return self.lich_su_luot.get(luot_id)
