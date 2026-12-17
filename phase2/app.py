"""Offline FastAPI web server for PawConnect Phase 2 (Rule-Based AI Chatbot).

Run from PawConnect/phase2:
    uvicorn app:app --reload
Or:
    python app.py
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone
import logging
from pathlib import Path
import sqlite3
import sys
from time import monotonic
from uuid import UUID, uuid4

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

PHASE2_DIR = Path(__file__).resolve().parent
PARENT_DIR = PHASE2_DIR.parent
if str(PHASE2_DIR) not in sys.path:
    sys.path.insert(0, str(PHASE2_DIR))

from chatbot import PawConnectChatbot
from privacy import contains_personal_details
from storage import delete_session, init_db, read_messages, save_exchange

logger = logging.getLogger("uvicorn.error")
SESSION_SECONDS = 3600

bot = PawConnectChatbot()


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        init_db()
    except sqlite3.Error:
        logger.warning("Phase 2 chat storage could not be initialized.")
    yield


app = FastAPI(title="PawConnect Phase 2 Offline API", version="2.0.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=PHASE2_DIR / "static"), name="static")


@app.middleware("http")
async def protect_local_app(request: Request, call_next):
    origin = request.headers.get("origin", "").rstrip("/")
    if request.method not in ("GET", "HEAD", "OPTIONS") and origin and origin != str(request.base_url).rstrip("/"):
        return error_reply("Please use PawConnect from its own page.", 403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self'; "
        "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; "
        "base-uri 'self'; form-action 'self'"
    )
    if request.url.path.startswith("/api/") or request.url.path.startswith("/static/") or request.url.path == "/":
        response.headers["Cache-Control"] = "no-store"
    return response


class ChatInput(BaseModel):
    message: str = Field(max_length=2000)


def error_reply(message: str, status: int) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


def cookie_session(request: Request) -> str | None:
    value = request.cookies.get("pawconnect_p2_session", "")
    try:
        UUID(value)
        return value
    except (ValueError, TypeError):
        return None


@app.get("/")
def home():
    return FileResponse(PHASE2_DIR / "static" / "index.html")


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return FileResponse(PHASE2_DIR / "static" / "favicon.svg", media_type="image/svg+xml")


@app.get("/health")
def health_check():
    return {
        "status": "ok",
        "project": "PawConnect Phase 2",
        "mode": "offline_rule_based",
        "external_ai_api": False,
    }


@app.get("/api/persona")
def public_persona():
    return bot.kb.persona


@app.get("/guide", response_class=PlainTextResponse)
def guide():
    guide_path = PARENT_DIR / "knowledge.md"
    try:
        return guide_path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError):
        return error_reply("The shelter guide could not be loaded.", 503)


@app.get("/api/history")
def history(request: Request):
    session_id = cookie_session(request)
    if not session_id:
        return {"messages": []}
    try:
        rows = read_messages(session_id)
    except sqlite3.Error:
        return error_reply("Saved messages could not be loaded. You can still ask a question.", 503)
    return {
        "messages": [
            row for row in rows
            if not contains_personal_details(
                row["content"], allow_assistant_identity=row["role"] == "assistant"
            )
        ]
    }


@app.post("/api/reset")
def reset_chat(request: Request):
    session_id = cookie_session(request)
    if session_id:
        try:
            delete_session(session_id)
        except sqlite3.Error:
            return error_reply("Could not delete saved messages. Please try again.", 503)
        bot.dialogue.reset_session(session_id)
    response = JSONResponse({"cleared": True})
    response.delete_cookie("pawconnect_p2_session", httponly=True, samesite="strict")
    return response


@app.post("/api/chat")
def chat(payload: ChatInput, request: Request):
    question_created_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    message = payload.message.strip()
    if not message:
        return error_reply("Please type a question before sending.", 400)
    if contains_personal_details(message):
        return error_reply(
            "Please remove personal details such as names, addresses, IDs, email addresses or phone numbers, then try again.",
            400,
        )

    session_id = cookie_session(request) or str(uuid4())
    started = monotonic()
    result = bot.answer(session_id, message)
    elapsed = round((monotonic() - started) * 1000)

    log_saved = False
    try:
        log_saved = save_exchange(
            session_id=session_id,
            question=message,
            answer=result.reply,
            intent=result.trace.intent,
            latency_ms=elapsed,
            question_created_at=question_created_at,
        )
    except sqlite3.Error:
        logger.warning("A Phase 2 chat exchange could not be saved to local SQLite storage.")

    response = JSONResponse({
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
    })
    response.set_cookie(
        "pawconnect_p2_session",
        session_id,
        httponly=True,
        samesite="strict",
        max_age=SESSION_SECONDS,
        secure=request.url.scheme == "https",
    )
    return response


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
