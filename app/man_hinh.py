"""Máy chủ web cục bộ dùng Python `http.server` cho giao diện người dùng.

Chạy từ thư mục gốc dự án:
    python -m app.man_hinh
"""

from __future__ import annotations

import argparse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import mimetypes
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse
import webbrowser

from .phien_lam_viec import PDF_DIR, PhienLamViec
from .phieu_adapter import sinh_phieu_html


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


def tao_bo_xu_ly(phien: PhienLamViec) -> type[BaseHTTPRequestHandler]:
    """Tạo lớp Handler gắn liền với một phiên làm việc cục bộ."""

    class ManHinhHandler(BaseHTTPRequestHandler):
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

            if path == "/" or path == "/index.html":
                self._gui_tep(STATIC_DIR / "index.html", "text/html; charset=utf-8")
                return

            if path.startswith("/static/"):
                rel = path[len("/static/"):]
                tep = (STATIC_DIR / rel).resolve()
                if STATIC_DIR.resolve() not in tep.parents or not tep.is_file():
                    self.send_error(HTTPStatus.NOT_FOUND, "Không tìm thấy tệp tĩnh")
                    return
                ctype = "text/css; charset=utf-8" if tep.suffix == ".css" else (
                    "application/javascript; charset=utf-8" if tep.suffix == ".js" else None
                )
                self._gui_tep(tep, ctype)
                return

            if path == "/api/init":
                qs = parse_qs(parsed.query)
                ban = (qs.get("ban") or [None])[0]
                try:
                    self._gui_json(phien.thong_tin_khoi_tao(ban))
                except ValueError as err:
                    self._gui_json({"loi": str(err)}, HTTPStatus.BAD_REQUEST)
                return

            if path == "/api/xuat-phieu":
                qs = parse_qs(parsed.query)
                try:
                    luot_id = int((qs.get("luot_id") or ["0"])[0])
                except ValueError:
                    self.send_error(HTTPStatus.BAD_REQUEST, "Mã lượt không hợp lệ")
                    return
                ban_ghi = phien.lay_luot(luot_id)
                if not ban_ghi:
                    self.send_error(HTTPStatus.NOT_FOUND, "Không tìm thấy lượt kết quả để xuất phiếu")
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

            if path.startswith("/api/pdf/"):
                ten_file = unquote(path[len("/api/pdf/"):])
                tep = (PDF_DIR / ten_file).resolve()
                if PDF_DIR.resolve() not in tep.parents or not tep.is_file():
                    self.send_error(HTTPStatus.NOT_FOUND, "Không tìm thấy báo cáo PDF cục bộ")
                    return
                self._gui_tep(tep, "application/pdf")
                return

            self.send_error(HTTPStatus.NOT_FOUND, "Đường dẫn không tồn tại")

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            length = int(self.headers.get("Content-Length") or "0")
            raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                data = json.loads(raw.decode("utf-8")) if raw else {}
            except json.JSONDecodeError:
                self._gui_json({"loi": "Dữ liệu gửi lên không phải JSON hợp lệ."}, HTTPStatus.BAD_REQUEST)
                return

            if parsed.path == "/api/bat-dau-lai":
                self._gui_json(phien.bat_dau_lai())
                return

            if parsed.path == "/api/hoi":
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
                    )
                    self._gui_json(ket_qua)
                except ValueError as err:
                    self._gui_json({"loi": str(err)}, HTTPStatus.BAD_REQUEST)
                return

            self.send_error(HTTPStatus.NOT_FOUND, "API không tồn tại")

    return ManHinhHandler


def khoi_chay_server(host: str = "127.0.0.1", port: int = 8000, mo_trinh_duyet: bool = True) -> None:
    phien = PhienLamViec()
    server = ThreadingHTTPServer((host, port), tao_bo_xu_ly(phien))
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
