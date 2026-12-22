"""Local web server for the interface. Standard library only, and only for this computer."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import traceback
from urllib.parse import unquote, urlsplit

from .model import ModelError

WEB = Path(__file__).with_name("web").resolve()
ACTIONS = (
    "state", "program", "summary", "coupon", "save_hardware", "delete_hardware",
    "import_library", "save_machine", "read_tool_table", "job", "save_job", "delete_job",
    "read_sheet", "sheet_doors", "export", "open_folder",
)
MAX_BODY = 90_000_000
TYPES = {".js": "text/javascript", ".css": "text/css", ".woff2": "font/woff2", ".svg": "image/svg+xml"}


def make_server(app, port):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def allowed(self):
            """Turn away other sites that point a name at this computer (DNS rebinding)."""
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
            return host in ("127.0.0.1", "localhost")

        def reply(self, status, body, kind="application/json"):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def answer(self, status, data):
            self.reply(status, json.dumps(data).encode())

        def do_GET(self):
            if not self.allowed():
                return self.answer(403, {"error": "Open the app at 127.0.0.1"})
            name = unquote(urlsplit(self.path).path).lstrip("/") or "index.html"
            path = (WEB / name).resolve()
            if WEB not in path.parents or not path.is_file():
                return self.answer(404, {"error": "Not found"})
            kind = TYPES.get(path.suffix) or mimetypes.guess_type(path.name)[0]
            self.reply(200, path.read_bytes(), kind or "application/octet-stream")

        do_HEAD = do_GET

        def do_POST(self):
            # Browsers cannot send this header across sites without a preflight, which has no
            # answer here. That keeps other web pages from writing files through the app.
            if not self.allowed() or self.headers.get("X-Door-Wizard") != "1":
                self.close_connection = True
                return self.answer(403, {"error": "Request refused"})
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = -1
            if not 0 <= length <= MAX_BODY:
                self.close_connection = True
                return self.answer(413, {"error": "That file is too large"})
            raw = self.rfile.read(length)
            action = self.path.removeprefix("/api/")
            if action not in ACTIONS:
                return self.answer(404, {"error": "Unknown request"})
            try:
                data = json.loads(raw or b"{}")
                if not isinstance(data, dict):
                    raise ModelError("Unexpected request")
                self.answer(200, getattr(app, action)(**data))
            except ModelError as exc:
                self.answer(400, {"error": str(exc)})
            except Exception as exc:
                traceback.print_exc()
                self.answer(500, {"error": f"Unexpected problem: {exc}. Details are in the console"})

    class Server(ThreadingHTTPServer):
        daemon_threads = True
        # Windows lets two programs share a port with this on, which hides a running copy.
        allow_reuse_address = os.name != "nt"

    return Server(("127.0.0.1", port), Handler)
