"""Máy chủ web cục bộ dùng Python `http.server` cho giao diện người dùng.

Chạy từ thư mục gốc dự án:
    python -m app.man_hinh
"""

from __future__ import annotations

import argparse
import base64
from collections import OrderedDict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import mimetypes
import os
from pathlib import Path
import threading
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse
import webbrowser

from .phien_lam_viec import PDF_DIR, PhienLamViec
from .phieu_adapter import sinh_phieu_html
from .tai_lieu_tai_len import MAX_UPLOAD_BYTES, UPLOAD_DIR, phan_tich_multipart_upload

try:
    from src.hieu_cau.sinh_pandas import lam_nong_ollama
except Exception:  # pragma: no cover
    lam_nong_ollama = None  # type: ignore[assignment]


def _nap_env() -> None:
    env_path = Path(__file__).resolve().parents[1] / ".env"
    if not env_path.is_file():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


_nap_env()


STATIC_DIR = Path(__file__).resolve().parent / "static"


def _lam_sach_json(obj: Any) -> Any:
    """Chuyển giá trị numpy/NaN về kiểu Python thuần hợp lệ với JSON."""
    if isinstance(obj, dict):
        return {str(k): _lam_sach_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_lam_sach_json(v) for v in obj]
    if hasattr(obj, "item") and callable(obj.item):
        obj = obj.item()
    if isinstance(obj, float) and not math.isfinite(obj):
        return None
    return obj


def tao_bo_xu_ly(phien_mac_dinh: PhienLamViec | None = None) -> type[BaseHTTPRequestHandler]:
    """Tạo lớp Handler hỗ trợ đa phiên (thread-safe, LRU tối đa 64 phiên)."""
    sessions: OrderedDict[str, PhienLamViec] = OrderedDict()
    sessions_lock = threading.Lock()
    max_sessions = 64

    def _lay_phien(session_id: str | None) -> PhienLamViec:
        sid = (session_id or "").strip()
        if not sid:
            if phien_mac_dinh is not None:
                return phien_mac_dinh
            sid = "__default__"
        with sessions_lock:
            if sid in sessions:
                sessions.move_to_end(sid)
                return sessions[sid]
            phien_moi = PhienLamViec()
            sessions[sid] = phien_moi
            while len(sessions) > max_sessions:
                sessions.popitem(last=False)
            return phien_moi

    class ManHinhHandler(BaseHTTPRequestHandler):
        def _lay_session_id(self, query: dict[str, list[str]]) -> str | None:
            sid = self.headers.get("X-Session-Id")
            if sid and sid.strip():
                return sid.strip()
            vals = query.get("session_id")
            if vals and vals[0].strip():
                return vals[0].strip()
            return None
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _gui_json(self, payload: Any, status: int = HTTPStatus.OK) -> None:
            body = json.dumps(
                _lam_sach_json(payload),
                ensure_ascii=False,
                allow_nan=False,
            ).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _gui_tep(self, path: Path, content_type: str | None = None, tai_xuong: str | None = None) -> None:
            data = path.read_bytes()
            ctype = content_type or mimetypes.guess_type(str(path))[0] or "application/octet-stream"
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            if tai_xuong:
                self.send_header("Content-Disposition", f'attachment; filename="{tai_xuong}"')
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            path = parsed.path

            if path == "/favicon.ico":
                self.send_response(HTTPStatus.NO_CONTENT)
                self.end_headers()
                return

            if path == "/" or path == "/index.html":
                self._gui_tep(STATIC_DIR / "index.html", "text/html; charset=utf-8")
                return

            if path.startswith("/static/"):
                rel = path[len("/static/"):]
                tep = (STATIC_DIR / rel).resolve()
                if STATIC_DIR.resolve() not in tep.parents or not tep.is_file():
                    self._gui_json({"loi": "Không tìm thấy tệp tĩnh"}, HTTPStatus.NOT_FOUND)
                    return
                ctype = "text/css; charset=utf-8" if tep.suffix == ".css" else (
                    "application/javascript; charset=utf-8" if tep.suffix == ".js" else None
                )
                self._gui_tep(tep, ctype)
                return

            if path == "/api/init":
                qs = parse_qs(parsed.query)
                phien = _lay_phien(self._lay_session_id(qs))
                ban = (qs.get("ban") or [None])[0]
                try:
                    self._gui_json(phien.thong_tin_khoi_tao(ban))
                except ValueError as err:
                    self._gui_json({"loi": str(err)}, HTTPStatus.BAD_REQUEST)
                return

            if path == "/api/xuat-phieu":
                qs = parse_qs(parsed.query)
                phien = _lay_phien(self._lay_session_id(qs))
                try:
                    luot_id = int((qs.get("luot_id") or ["0"])[0])
                except ValueError:
                    self._gui_json({"loi": "Mã lượt không hợp lệ"}, HTTPStatus.BAD_REQUEST)
                    return
                ban_ghi = phien.lay_luot(luot_id)
                if not ban_ghi:
                    self._gui_json({"loi": "Không tìm thấy lượt kết quả để xuất phiếu"}, HTTPStatus.NOT_FOUND)
                    return
                ten_file, noi_dung = sinh_phieu_html(ban_ghi)
                body = noi_dung.encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Disposition", f'attachment; filename="{ten_file}"')
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return

            if path == "/api/tai-lieu":
                qs = parse_qs(parsed.query)
                phien = _lay_phien(self._lay_session_id(qs))
                self._gui_json({"tai_lieu_da_tai": phien.danh_sach_tai_lieu()})
                return

            if path.startswith("/api/pdf/"):
                ten_file = Path(unquote(path[len("/api/pdf/"):])).name
                tep_tim_thay: Path | None = None
                for thu_muc_pdf in (UPLOAD_DIR, PDF_DIR):
                    if not thu_muc_pdf.exists():
                        continue
                    ung_vien = (thu_muc_pdf / ten_file).resolve()
                    if thu_muc_pdf.resolve() in ung_vien.parents and ung_vien.is_file():
                        tep_tim_thay = ung_vien
                        break
                if tep_tim_thay is None:
                    self._gui_json({"loi": "Không tìm thấy báo cáo PDF cục bộ"}, HTTPStatus.NOT_FOUND)
                    return
                self._gui_tep(tep_tim_thay, "application/pdf")
                return

            self._gui_json({"loi": "Đường dẫn không tồn tại"}, HTTPStatus.NOT_FOUND)

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            length = int(self.headers.get("Content-Length") or "0")
            if length > MAX_UPLOAD_BYTES + 2 * 1024 * 1024:
                self._gui_json({"loi": "Dữ liệu tải lên vượt quá dung lượng cho phép (35 MB)."}, HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
                return

            content_type = self.headers.get("Content-Type") or ""
            raw = self.rfile.read(length) if length > 0 else b""

            if parsed.path == "/api/tai-tai-lieu":
                qs = parse_qs(parsed.query)
                phien = _lay_phien(self._lay_session_id(qs))
                try:
                    if "multipart/form-data" in content_type.lower():
                        mp = phan_tich_multipart_upload(content_type, raw)
                        fields = mp["fields"]
                        ket_qua_tai = phien.tai_len_tai_lieu(
                            mp["file_name"],
                            mp["file_bytes"],
                            ma_ck=fields.get("ma_ck"),
                            ten_hien_thi=fields.get("ten_hien_thi"),
                            nam=fields.get("nam"),
                            trang_quet=fields.get("trang_quet"),
                            uu_tien_phuong_thuc=fields.get("uu_tien_phuong_thuc") or "auto",
                        )
                    else:
                        payload = json.loads(raw.decode("utf-8")) if raw else {}
                        b64_str = str(payload.get("file_base64") or "")
                        if "," in b64_str and b64_str.strip().startswith("data:"):
                            b64_str = b64_str.split(",", 1)[1]
                        file_bytes = base64.b64decode(b64_str) if b64_str else b""
                        ket_qua_tai = phien.tai_len_tai_lieu(
                            str(payload.get("file_name") or "tai_lieu.pdf"),
                            file_bytes,
                            ma_ck=payload.get("ma_ck"),
                            ten_hien_thi=payload.get("ten_hien_thi"),
                            nam=payload.get("nam"),
                            trang_quet=payload.get("trang_quet"),
                            uu_tien_phuong_thuc=str(payload.get("uu_tien_phuong_thuc") or "auto"),
                        )
                    self._gui_json(ket_qua_tai)
                except ValueError as err:
                    self._gui_json({"loi": str(err)}, HTTPStatus.BAD_REQUEST)
                except Exception as err:  # noqa: BLE001
                    self._gui_json({"loi": f"Lỗi trích xuất tài liệu: {err}"}, HTTPStatus.INTERNAL_SERVER_ERROR)
                return

            try:
                data = json.loads(raw.decode("utf-8")) if raw else {}
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._gui_json({"loi": "Dữ liệu gửi lên không phải JSON hợp lệ."}, HTTPStatus.BAD_REQUEST)
                return

            if parsed.path == "/api/cap-nhat-tai-lieu":
                qs = parse_qs(parsed.query)
                phien = _lay_phien(self._lay_session_id(qs))
                try:
                    res = phien.cap_nhat_tai_lieu(
                        str(data.get("doc_id") or ""),
                        ma_ck=data.get("ma_ck"),
                        ten_hien_thi=data.get("ten_hien_thi"),
                        nam_chinh=data.get("nam_chinh"),
                        chi_tieu=data.get("chi_tieu"),
                        don_vi_nhap=str(data.get("don_vi_nhap") or "dong"),
                    )
                    self._gui_json(res)
                except ValueError as err:
                    self._gui_json({"loi": str(err)}, HTTPStatus.BAD_REQUEST)
                return

            if parsed.path == "/api/xoa-tai-lieu":
                qs = parse_qs(parsed.query)
                phien = _lay_phien(self._lay_session_id(qs))
                try:
                    res = phien.xoa_tai_lieu(str(data.get("doc_id") or ""))
                    self._gui_json(res)
                except ValueError as err:
                    self._gui_json({"loi": str(err)}, HTTPStatus.BAD_REQUEST)
                return

            if parsed.path == "/api/bat-dau-lai":
                qs = parse_qs(parsed.query)
                phien = _lay_phien(self._lay_session_id(qs))
                self._gui_json(phien.bat_dau_lai())
                return

            if parsed.path == "/api/khoi-phuc-phien":
                qs = parse_qs(parsed.query)
                phien = _lay_phien(self._lay_session_id(qs))
                try:
                    res = phien.khoi_phuc_ngu_canh(
                        ban_du_lieu=data.get("ban_du_lieu"),
                        lich_su_hoi_thoai=data.get("lich_su_hoi_thoai"),
                        yeu_cau_truoc=data.get("yeu_cau_truoc"),
                    )
                    self._gui_json(res)
                except ValueError as err:
                    self._gui_json({"loi": str(err)}, HTTPStatus.BAD_REQUEST)
                return

            if parsed.path == "/api/xuat-phieu":
                if not isinstance(data, dict) or not isinstance(data.get("ket_qua"), dict):
                    self._gui_json({"loi": "Thiếu dữ liệu lượt kết quả hợp lệ để xuất phiếu."}, HTTPStatus.BAD_REQUEST)
                    return
                ten_file, noi_dung = sinh_phieu_html(data)
                body = noi_dung.encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Disposition", f'attachment; filename="{ten_file}"')
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return

            if parsed.path == "/api/hoi":
                qs = parse_qs(parsed.query)
                phien = _lay_phien(self._lay_session_id(qs))
                cau_hoi = data.get("cau_hoi", "")
                if not isinstance(cau_hoi, str):
                    self._gui_json({"loi": "Câu hỏi phải là chuỗi văn bản."}, HTTPStatus.BAD_REQUEST)
                    return
                try:
                    ket_qua = phien.hoi(
                        cau_hoi,
                        ma_dang_chon=data.get("ma_dang_chon"),
                        ban_du_lieu=data.get("ban_du_lieu"),
                        bat_dau_lai=bool(data.get("bat_dau_lai", False)),
                        che_do=str(data.get("che_do") or "hybrid"),
                    )
                    self._gui_json(ket_qua)
                except ValueError as err:
                    self._gui_json({"loi": str(err)}, HTTPStatus.BAD_REQUEST)
                except Exception as err:  # noqa: BLE001
                    chi_tiet = str(err).strip() or err.__class__.__name__
                    low = chi_tiet.lower()
                    if any(k in low for k in ("ollama", "11434", "connection", "refused", "vnfin")):
                        thong_bao = (
                            f"Không kết nối được mô hình cục bộ Ollama hoặc thiếu model: {chi_tiet.rstrip('.')}. "
                            "Hãy bật Ollama / kiểm tra model (ollama list) hoặc chuyển sang chế độ khác."
                        )
                        status = HTTPStatus.SERVICE_UNAVAILABLE
                    else:
                        thong_bao = f"Lỗi xử lý câu hỏi: {chi_tiet}"
                        status = HTTPStatus.INTERNAL_SERVER_ERROR
                    self._gui_json({"loi": thong_bao}, status)
                return

            self._gui_json({"loi": "API không tồn tại"}, HTTPStatus.NOT_FOUND)

    return ManHinhHandler


def khoi_chay_server(host: str = "127.0.0.1", port: int = 8000, mo_trinh_duyet: bool = True) -> None:
    if (
        callable(lam_nong_ollama)
        and os.getenv("VNFIN_OLLAMA_WARMUP", "1").strip().lower() not in {"0", "false", "no", "off"}
    ):
        threading.Thread(target=lam_nong_ollama, name="ollama-warmup", daemon=True).start()
    server = ThreadingHTTPServer((host, port), tao_bo_xu_ly())
    actual_port = server.server_address[1]
    url = f"http://{host}:{actual_port}"
    print(f"Đang chạy AI Financial Data Assistant tại {url}")
    print("Nhấn Ctrl+C để dừng ứng dụng.")
    if mo_trinh_duyet:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nĐã dừng ứng dụng.")
    finally:
        server.server_close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Chạy giao diện Trợ lý Số liệu Tài chính")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-open", action="store_true", help="Không tự mở trình duyệt")
    args = parser.parse_args()
    khoi_chay_server(host=args.host, port=args.port, mo_trinh_duyet=not args.no_open)


if __name__ == "__main__":
    main()
