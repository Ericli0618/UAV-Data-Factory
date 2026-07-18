from __future__ import annotations

import json
import mimetypes
import os
import sys
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from .comfy import ComfyClient, ComfyError
from .pipeline import JOBS_ROOT, JobManager


APP_ROOT = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
BUNDLE_ROOT = Path(getattr(sys, "_MEIPASS", APP_ROOT))
STATIC = BUNDLE_ROOT / "static"
MANAGER = JobManager()


class Handler(BaseHTTPRequestHandler):
    server_version = "UAVDataFactory/0.1"

    def log_message(self, fmt: str, *args: object) -> None:
        print(f"[{self.log_date_time_string()}] {fmt % args}")

    def _send_json(self, value: object, status: int = 200) -> None:
        raw = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def do_GET(self) -> None:
        path = unquote(urlparse(self.path).path)
        if path == "/api/jobs":
            self._send_json(MANAGER.list_jobs())
            return
        if path.startswith("/api/jobs/"):
            job = MANAGER.get(path.split("/")[3])
            self._send_json(job or {"error": "not found"}, 200 if job else 404)
            return
        if path.startswith("/data/"):
            self._serve_file(APP_ROOT / path.lstrip("/"), APP_ROOT / "data")
            return
        target = STATIC / ("index.html" if path == "/" else path.lstrip("/"))
        self._serve_file(target, STATIC)

    def do_POST(self) -> None:
        try:
            if self.path == "/api/jobs":
                self._send_json(MANAGER.create(self._body()), HTTPStatus.ACCEPTED)
                return
            if self.path == "/api/comfy/health":
                payload = self._body()
                self._send_json({"ok": True, "stats": ComfyClient(payload["url"], 10).health()})
                return
            self._send_json({"error": "not found"}, 404)
        except (ValueError, KeyError, json.JSONDecodeError) as exc:
            self._send_json({"error": str(exc)}, 400)
        except ComfyError as exc:
            self._send_json({"error": str(exc)}, 502)
        except Exception as exc:
            self._send_json({"error": str(exc)}, 500)

    def _serve_file(self, target: Path, allowed_root: Path) -> None:
        try:
            resolved = target.resolve()
            resolved.relative_to(allowed_root.resolve())
        except (ValueError, OSError):
            self.send_error(HTTPStatus.FORBIDDEN)
            return
        if not resolved.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        raw = resolved.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(resolved.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


def main() -> None:
    address = ("127.0.0.1", int(os.environ.get("UAV_FACTORY_PORT", "8765")))
    print(f"UAV Synthetic Data Factory: http://{address[0]}:{address[1]}")
    server = ThreadingHTTPServer(address, Handler)
    if os.environ.get("UAV_FACTORY_NO_BROWSER") != "1":
        threading.Timer(0.8, lambda: webbrowser.open(f"http://{address[0]}:{address[1]}")).start()
    server.serve_forever()


if __name__ == "__main__":
    main()
