"""Zero-dependency offline server for PawConnect Phase 2.

Runs the same chatbot, web page and API as app.py, but uses only Python's
standard library (http.server), so it works on a laptop with no internet and
nothing installed with pip:

    python serve_offline.py            # then open http://127.0.0.1:8000/
    python serve_offline.py --port 8080

app.py (FastAPI + Uvicorn) remains the main server; this file is a fallback for
demonstrations where pip packages cannot be installed.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
import sqlite3
import sys
from time import monotonic
from urllib.parse import urlsplit
from uuid import UUID, uuid4

PHASE2_DIR = Path(__file__).resolve().parent
STATIC_DIR = PHASE2_DIR / "static"
if str(PHASE2_DIR) not in sys.path:
    sys.path.insert(0, str(PHASE2_DIR))

from chatbot import PawConnectChatbot
from privacy import contains_personal_details
from storage import delete_session, init_db, read_messages, save_exchange

COOKIE = "pawconnect_p2_session"
SESSION_SECONDS = 3600
MAX_BODY_BYTES = 16_000
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
        "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    ),
    "Cache-Control": "no-store",
}

bot = PawConnectChatbot()


class Handler(BaseHTTPRequestHandler):
    server_version = "PawConnectOffline/2.0"

    # ---------------- helpers ----------------
    def _send(self, status: int, body: bytes, content_type: str, extra: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for key, value in {**SECURITY_HEADERS, **(extra or {})}.items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status: int, data: object, extra: dict[str, str] | None = None) -> None:
        self._send(status, json.dumps(data).encode("utf-8"), "application/json", extra)

    def _error(self, message: str, status: int) -> None:
        self._json(status, {"error": message})

    def _session(self) -> str | None:
        cookie = SimpleCookie(self.headers.get("Cookie", ""))
        value = cookie[COOKIE].value if COOKIE in cookie else ""
        try:
            UUID(value)
            return value
        except ValueError:
            return None

    def _same_origin(self) -> bool:
        origin = self.headers.get("Origin", "").rstrip("/")
        host = self.headers.get("Host", "")
        return not origin or origin == f"http://{host}"

    def log_message(self, fmt: str, *args: object) -> None:  # quieter console
        sys.stderr.write(f"  {self.command} {self.path} -> {args[1] if len(args) > 1 else ''}\n")

    # ---------------- GET ----------------
    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path == "/":
            return self._file(STATIC_DIR / "index.html")
        if path == "/favicon.ico":
            return self._file(STATIC_DIR / "favicon.svg")
        if path.startswith("/static/"):
            target = (STATIC_DIR / path[len("/static/"):]).resolve()
            if STATIC_DIR.resolve() not in target.parents:
                return self._error("Not found.", 404)
            return self._file(target)
        if path == "/health":
            return self._json(200, {"status": "ok", "project": "PawConnect Phase 2",
                                    "mode": "offline_rule_based", "external_ai_api": False,
                                    "server": "standard-library"})
        if path == "/api/persona":
            return self._json(200, bot.kb.persona)
        if path == "/guide":
            try:
                text = (PHASE2_DIR.parent / "knowledge.md").read_text(encoding="utf-8-sig")
            except (OSError, UnicodeError):
                return self._error("The shelter guide could not be loaded.", 503)
            return self._send(200, text.encode("utf-8"), "text/plain; charset=utf-8")
        if path == "/api/history":
            session_id = self._session()
            if not session_id:
                return self._json(200, {"messages": []})
            try:
                rows = read_messages(session_id)
            except sqlite3.Error:
                return self._error("Saved messages could not be loaded. You can still ask a question.", 503)
            return self._json(200, {"messages": [
                row for row in rows
                if not contains_personal_details(row["content"], allow_assistant_identity=row["role"] == "assistant")
            ]})
        self._error("Not found.", 404)

    def _file(self, file_path: Path) -> None:
        if not file_path.is_file():
            return self._error("Not found.", 404)
        content_type = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
        if file_path.suffix == ".svg":
            content_type = "image/svg+xml"
        if content_type.startswith("text/") or content_type == "application/javascript":
            content_type += "; charset=utf-8"
        self._send(200, file_path.read_bytes(), content_type)

    # ---------------- POST ----------------
    def do_POST(self) -> None:
        path = urlsplit(self.path).path
        if not self._same_origin():
            return self._error("Please use PawConnect from its own page.", 403)
        if path == "/api/reset":
            return self._reset()
        if path == "/api/chat":
            return self._chat()
        self._error("Not found.", 404)

    def _reset(self) -> None:
        session_id = self._session()
        if session_id:
            try:
                delete_session(session_id)
            except sqlite3.Error:
                return self._error("Could not delete saved messages. Please try again.", 503)
            bot.dialogue.reset_session(session_id)
        expire = f"{COOKIE}=; Max-Age=0; Path=/; HttpOnly; SameSite=Strict"
        self._json(200, {"cleared": True}, {"Set-Cookie": expire})

    def _chat(self) -> None:
        question_created_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length <= 0 or length > MAX_BODY_BYTES:
            return self._error("Please keep your question under 2,000 characters.", 400)
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            message = str(payload.get("message", ""))
        except (ValueError, AttributeError, UnicodeDecodeError):
            return self._error("The request could not be read.", 400)
        if len(message) > 2000:
            return self._error("Please keep your question under 2,000 characters.", 400)
        message = message.strip()
        if not message:
            return self._error("Please type a question before sending.", 400)
        if contains_personal_details(message):
            return self._error(
                "Please remove personal details such as names, addresses, IDs, email addresses or phone numbers, then try again.",
                400,
            )

        session_id = self._session() or str(uuid4())
        started = monotonic()
        result = bot.answer(session_id, message)
        elapsed = round((monotonic() - started) * 1000)
        log_saved = False
        try:
            log_saved = save_exchange(
                session_id=session_id, question=message, answer=result.reply, intent=result.trace.intent,
                latency_ms=elapsed, question_created_at=question_created_at,
            )
        except sqlite3.Error:
            sys.stderr.write("  A chat exchange could not be saved to local SQLite storage.\n")

        cookie = f"{COOKIE}={session_id}; Max-Age={SESSION_SECONDS}; Path=/; HttpOnly; SameSite=Strict"
        self._json(200, {
            "reply": result.reply,
            "response_time_ms": elapsed,
            "latency_ms": elapsed,
            "offline": True,
            "log_saved": log_saved,
            "intent": result.trace.intent,
            "confidence": result.trace.confidence,
            "awaiting_followup": result.awaiting_followup,
            "quick_replies": result.quick_replies,
            "reasoning_trace": result.trace.to_dict(),
        }, {"Set-Cookie": cookie})


def main() -> None:
    parser = argparse.ArgumentParser(description="Run PawConnect Phase 2 with no third-party packages.")
    parser.add_argument("--host", default="127.0.0.1", help="Address to listen on (default: this laptop only)")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    try:
        init_db()
    except sqlite3.Error:
        print("Warning: chat storage could not be initialized; chatting still works.")
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"PawConnect Phase 2 (offline, standard library) running at http://{args.host}:{args.port}/")
    print("Press Ctrl + C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
