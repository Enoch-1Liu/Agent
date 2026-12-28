from __future__ import annotations

from datetime import datetime, timedelta, timezone
import os
import sqlite3
from typing import Any
from pathlib import Path

def get_db_path() -> str:
    return os.getenv("AGENT_DB_PATH", "agent.db")

def get_connection() -> sqlite3.Connection:
    db_path = Path(get_db_path())
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS processed_emails (
                uid TEXT PRIMARY KEY,
                source TEXT NOT NULL,
                sender TEXT NOT NULL,
                subject TEXT NOT NULL,
                received_at TEXT,
                category TEXT NOT NULL,
                summary TEXT NOT NULL,
                processed_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS deadlines (
                uid TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                course TEXT,
                due_at TEXT NOT NULL,
                description TEXT,
                source TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS pending_drafts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email_uid TEXT NOT NULL,
                sender TEXT NOT NULL,
                subject TEXT NOT NULL,
                draft_body TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS briefings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def is_email_processed(uid: str) -> bool:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT 1 FROM processed_emails WHERE uid = ?", (uid,)
        ).fetchone()
        return row is not None


def save_processed_email(
    uid: str,
    source: str,
    sender: str,
    subject: str,
    received_at: str,
    category: str,
    summary: str,
) -> None:
    with get_connection() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO processed_emails
            (uid, source, sender, subject, received_at, category, summary, processed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (uid, source, sender, subject, received_at, category, summary, _utc_now_iso()),
        )


def get_recent_emails(hours: int = 24, categories: list[str] | None = None) -> list[dict[str, Any]]:
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
    with get_connection() as conn:
        if categories:
            placeholders = ",".join("?" for _ in categories)
            rows = conn.execute(
                f"""
                SELECT * FROM processed_emails
                WHERE processed_at >= ? AND category IN ({placeholders})
                ORDER BY processed_at DESC
                """,
                [cutoff, *categories],
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM processed_emails
                WHERE processed_at >= ?
                ORDER BY processed_at DESC
                """,
                (cutoff,),
            ).fetchall()
        return [dict(row) for row in rows]


def upsert_deadline(
    uid: str,
    title: str,
    due_at: str,
    source: str = "canvas",
    course: str = "",
    description: str = "",
) -> None:
    with get_connection() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO deadlines
            (uid, title, course, due_at, description, source, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (uid, title, course, due_at, description, source, _utc_now_iso()),
        )


def get_upcoming_deadlines(days: int = 7) -> list[dict[str, Any]]:
    now = datetime.now(timezone.utc)
    start = (now - timedelta(hours=6)).isoformat()
    end = (now + timedelta(days=days)).isoformat()
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM deadlines
            WHERE due_at >= ? AND due_at <= ?
            ORDER BY due_at ASC
            """,
            (start, end),
        ).fetchall()
        return [dict(row) for row in rows]


def save_draft(email_uid: str, sender: str, subject: str, draft_body: str) -> int:
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO pending_drafts
            (email_uid, sender, subject, draft_body, status, created_at)
            VALUES (?, ?, ?, ?, 'pending', ?)
            """,
            (email_uid, sender, subject, draft_body, _utc_now_iso()),
        )
        return int(cur.lastrowid)


def get_pending_drafts() -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM pending_drafts
            WHERE status = 'pending'
            ORDER BY created_at DESC
            """
        ).fetchall()
        return [dict(row) for row in rows]


def update_draft_status(draft_id: int, status: str) -> bool:
    with get_connection() as conn:
        cur = conn.execute(
            "UPDATE pending_drafts SET status = ? WHERE id = ?",
            (status, draft_id),
        )
        return cur.rowcount > 0


def save_briefing(content: str) -> int:
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO briefings (content, created_at) VALUES (?, ?)",
            (content, _utc_now_iso()),
        )
        return int(cur.lastrowid)


def get_latest_briefing() -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM briefings ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return dict(row) if row else None


if __name__ == "__main__":
    init_db()
    print(f"Database initialized at: {get_db_path()}")