"""HTTP API + web chat UI (standard library ``http.server`` only).

    python -m loan_assistant.server                 # http://127.0.0.1:8000
    python -m loan_assistant.server --port 8080 --fail submit_application:1

Endpoints
    GET  /                     chat UI (loan_assistant/web/index.html)
    GET  /api/health           {"status": "ok"}
    GET  /api/tools            tool schemas (function-calling style)
    GET  /api/session/<id>     current conversation state
    POST /api/chat             {"session_id": "...", "message": "..."} -> reply, stage, state, tool_calls ...
    POST /api/reset            {"session_id": "..."}

Design: all routing and validation lives in ``Router.handle(method, path, body)``, a pure function from request
bytes to ``(status, content_type, body)``; ``Handler`` only moves bytes between the socket and the router. That
keeps the logic testable without opening a port. ``ThreadingHTTPServer`` is fine for a demo; a production
deployment would sit behind an ASGI/WSGI server (Phase II).
"""
from __future__ import annotations

import argparse
import json
import re
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .assistant import LoanAssistant
from .config import Settings, parse_faults, settings_from_env

WEB_DIR = Path(__file__).resolve().parent / "web"
MAX_BODY_BYTES = 16 * 1024
SESSION_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
JSON_TYPE = "application/json; charset=utf-8"

Response = Tuple[int, str, bytes]


def _json(code: int, payload: Dict[str, Any]) -> Response:
    return code, JSON_TYPE, json.dumps(payload, ensure_ascii=False).encode("utf-8")


class Router:
    """Transport-independent request handling."""

    def __init__(self, assistant: LoanAssistant) -> None:
        self.assistant = assistant

    def handle(self, method: str, path: str, body: bytes = b"") -> Response:
        path = path.split("?")[0]
        if method == "GET":
            return self._get(path)
        if method == "POST":
            return self._post(path, body)
        return _json(405, {"error": "method not allowed"})

    # ------------------------------------------------------------------ GET
    def _get(self, path: str) -> Response:
        if path in ("/", "/index.html"):
            return 200, "text/html; charset=utf-8", (WEB_DIR / "index.html").read_bytes()
        if path == "/api/health":
            return _json(200, {"status": "ok"})
        if path == "/api/tools":
            return _json(200, {"tools": self.assistant.tools.schemas()})
        if path.startswith("/api/session/"):
            sid = path.rsplit("/", 1)[-1]
            if not SESSION_RE.match(sid):
                return _json(400, {"error": "invalid session id"})
            return _json(200, self.assistant.state(sid))
        return _json(404, {"error": "not found"})

    # ------------------------------------------------------------------ POST
    def _post(self, path: str, body: bytes) -> Response:
        if path not in ("/api/chat", "/api/reset"):
            return _json(404, {"error": "not found"})
        if len(body) > MAX_BODY_BYTES:
            return _json(413, {"error": "request body too large"})
        try:
            data = json.loads(body.decode("utf-8") or "{}")
        except (UnicodeDecodeError, json.JSONDecodeError):
            return _json(400, {"error": "body must be valid JSON"})
        if not isinstance(data, dict):
            return _json(400, {"error": "body must be a JSON object"})
        sid = data.get("session_id") or uuid.uuid4().hex[:12]
        if not isinstance(sid, str) or not SESSION_RE.match(sid):
            return _json(400, {"error": "session_id must be 1-64 letters, digits, '-' or '_'"})
        if path == "/api/reset":
            self.assistant.reset(sid)
            return _json(200, {"session_id": sid, "status": "reset"})
        message = data.get("message")
        if not isinstance(message, str):
            return _json(400, {"error": "'message' (string) is required"})
        payload = self.assistant.respond(sid, message).to_dict()
        payload["session_id"] = sid
        return _json(200, payload)


def make_handler(router: Router):
    class Handler(BaseHTTPRequestHandler):
        server_version = "LoanAssistant/1.0"

        def _serve(self, method: str) -> None:
            body = b""
            if method == "POST":
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    length = -1
                if length < 0:
                    code, ctype, out = _json(400, {"error": "invalid Content-Length"})
                    return self._write(code, ctype, out)
                if length > MAX_BODY_BYTES:
                    code, ctype, out = _json(413, {"error": "request body too large"})
                    return self._write(code, ctype, out)
                body = self.rfile.read(length)
            self._write(*router.handle(method, self.path, body))

        def _write(self, code: int, content_type: str, body: bytes) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802 (http.server naming)
            self._serve("GET")

        def do_POST(self) -> None:  # noqa: N802
            self._serve("POST")

        def log_message(self, fmt: str, *args: Any) -> None:  # keep the console quiet during demos
            return

    return Handler


def make_server(assistant: LoanAssistant, host: str = "127.0.0.1", port: int = 8000) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), make_handler(Router(assistant)))


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(prog="python -m loan_assistant.server", description="HTTP API + web chat UI")
    p.add_argument("--host", help="bind address (default 127.0.0.1)")
    p.add_argument("--port", type=int, help="port (default 8000)")
    p.add_argument("--db", help="SQLite file for the mock application store (default: in-memory)")
    p.add_argument("--sessions-dir", help="directory for JSON session snapshots")
    p.add_argument("--fail", help="simulate outages, e.g. submit_application:1")
    args = p.parse_args(argv)

    settings: Settings = settings_from_env()
    if args.host:
        settings.host = args.host
    if args.port:
        settings.port = args.port
    if args.db:
        settings.db_path = args.db
    if args.sessions_dir:
        settings.sessions_dir = args.sessions_dir
    if args.fail:
        settings.faults = parse_faults(args.fail)

    assistant = LoanAssistant(settings)
    server = make_server(assistant, settings.host, settings.port)
    print(f"Loan assistant running at http://{settings.host}:{server.server_address[1]}  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nstopping")
    finally:
        server.server_close()
        assistant.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
