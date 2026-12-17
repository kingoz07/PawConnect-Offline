"""Create the local database and save successful question/answer exchanges."""
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3

from privacy import contains_personal_details

DB_PATH = Path(__file__).resolve().parent / "pawconnect.db"


def init_db(db_path=DB_PATH):
    """Create the tables if missing, preserving any existing tables and records."""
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
                latency_ms INTEGER CHECK (latency_ms >= 0),
                tokens_used INTEGER CHECK (tokens_used >= 0),
                created_at TEXT NOT NULL
                    DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                FOREIGN KEY (session_id) REFERENCES sessions(session_id)
                    ON DELETE CASCADE
            );
        """)


def save_exchange(session_id, question, answer, latency_ms, tokens_used,
                  question_created_at, db_path=DB_PATH):
    """Save both messages in one transaction; never save detected personal details."""
    if contains_personal_details(question) or contains_personal_details(answer, allow_assistant_identity=True):
        return False
    answer_created_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    with closing(sqlite3.connect(db_path, timeout=2)) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        # Commit both messages together, or roll everything back on an error.
        with connection:
            connection.execute(
                "INSERT OR IGNORE INTO sessions(session_id, created_at) VALUES (?, ?)",
                (session_id, question_created_at),
            )
            connection.executemany(
                """INSERT INTO messages
                   (session_id, role, content, latency_ms, tokens_used, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                [
                    (session_id, "user", question, None, None, question_created_at),
                    (session_id, "assistant", answer, latency_ms, tokens_used, answer_created_at),
                ],
            )
    return True


def read_messages(session_id, limit=40, db_path=DB_PATH):
    """Read a bounded session history; clients never choose another session ID."""
    with closing(sqlite3.connect(db_path, timeout=2)) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            "SELECT role, content, created_at, latency_ms, tokens_used FROM messages "
            "WHERE session_id=? ORDER BY message_id DESC LIMIT ?",
            (session_id, limit),
        ).fetchall()
    return [dict(row) for row in reversed(rows)]


def delete_session(session_id, db_path=DB_PATH):
    """Delete one session and its messages atomically through the foreign key."""
    with closing(sqlite3.connect(db_path, timeout=2)) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        with connection:
            connection.execute("DELETE FROM sessions WHERE session_id=?", (session_id,))
