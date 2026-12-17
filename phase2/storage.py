"""Offline SQLite conversation storage for PawConnect Phase 2."""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3

from privacy import contains_personal_details

DB_PATH = Path(__file__).resolve().parent / "pawconnect_phase2.db"


def init_db(db_path: Path | str = DB_PATH) -> None:
    """Create Phase 2 SQLite tables if missing."""
    with closing(sqlite3.connect(db_path)) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY NOT NULL,
                created_at TEXT NOT NULL
                    DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
            );

            CREATE TABLE IF NOT EXISTS messages (
                message_id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                content TEXT NOT NULL,
                intent TEXT,
                latency_ms INTEGER CHECK (latency_ms >= 0),
                created_at TEXT NOT NULL
                    DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                FOREIGN KEY (session_id) REFERENCES sessions(session_id)
                    ON DELETE CASCADE
            );
        """)


def save_exchange(
    session_id: str,
    question: str,
    answer: str,
    intent: str,
    latency_ms: int,
    question_created_at: str,
    db_path: Path | str = DB_PATH,
) -> bool:
    """Save a user/assistant exchange atomically after privacy screening."""
    if contains_personal_details(question) or contains_personal_details(answer, allow_assistant_identity=True):
        return False
    answer_created_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    with closing(sqlite3.connect(db_path, timeout=2)) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        with connection:
            connection.execute(
                "INSERT OR IGNORE INTO sessions(session_id, created_at) VALUES (?, ?)",
                (session_id, question_created_at),
            )
            connection.executemany(
                """INSERT INTO messages
                   (session_id, role, content, intent, latency_ms, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                [
                    (session_id, "user", question, intent, None, question_created_at),
                    (session_id, "assistant", answer, intent, latency_ms, answer_created_at),
                ],
            )
    return True


def read_messages(session_id: str, limit: int = 40, db_path: Path | str = DB_PATH) -> list[dict]:
    """Read recent messages for one session."""
    with closing(sqlite3.connect(db_path, timeout=2)) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            "SELECT role, content, intent, created_at, latency_ms FROM messages "
            "WHERE session_id=? ORDER BY message_id DESC LIMIT ?",
            (session_id, limit),
        ).fetchall()
    return [dict(row) for row in reversed(rows)]


def delete_session(session_id: str, db_path: Path | str = DB_PATH) -> None:
    """Delete one session and its messages."""
    with closing(sqlite3.connect(db_path, timeout=2)) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        with connection:
            connection.execute("DELETE FROM sessions WHERE session_id=?", (session_id,))
