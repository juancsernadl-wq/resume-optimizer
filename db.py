"""SQLite persistence for resume analysis history."""

import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "history.db"


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """Create the analyses table if it doesn't already exist."""
    with _connect() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS analyses (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                resume_filename TEXT NOT NULL,
                job_title       TEXT NOT NULL,
                match_score     INTEGER NOT NULL,
                ats_score       INTEGER NOT NULL,
                auth_warning    TEXT
            )
        """)
        conn.commit()


def save_analysis(
    resume_filename: str,
    job_title: str,
    match_score: int,
    ats_score: int,
    auth_warning: str | None,
) -> int:
    """Insert a new analysis record and return its auto-assigned id."""
    with _connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO analyses
                (resume_filename, job_title, match_score, ats_score, auth_warning)
            VALUES (?, ?, ?, ?, ?)
            """,
            (resume_filename, job_title, match_score, ats_score, auth_warning),
        )
        conn.commit()
        return cur.lastrowid


def get_history() -> list[dict]:
    """Return all analyses ordered newest-first."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM analyses ORDER BY created_at DESC"
        ).fetchall()
        return [dict(row) for row in rows]


def delete_analysis(entry_id: int) -> bool:
    """Delete an analysis by id. Returns True if a row was removed."""
    with _connect() as conn:
        cur = conn.execute("DELETE FROM analyses WHERE id = ?", (entry_id,))
        conn.commit()
        return cur.rowcount > 0
