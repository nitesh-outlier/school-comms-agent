"""SQLite storage for School Comms Agent."""
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "school_comms.db"


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_conn() as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                raw_text TEXT,
                created_at TEXT DEFAULT (datetime('now'))
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                message_id INTEGER,
                type TEXT,
                title TEXT,
                date TEXT,
                time TEXT,
                amount_inr REAL,
                action_needed TEXT,
                confidence REAL,
                source_quote TEXT,
                proposed_action TEXT,
                status TEXT DEFAULT 'approved',
                created_at TEXT DEFAULT (datetime('now'))
            )"""
        )


def save_message(raw_text: str) -> int:
    with get_conn() as conn:
        cur = conn.execute("INSERT INTO messages (raw_text) VALUES (?)", (raw_text,))
        return cur.lastrowid


def save_item(message_id, item: dict):
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO items
               (message_id, type, title, date, time, amount_inr, action_needed,
                confidence, source_quote, proposed_action, status)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'approved')""",
            (
                message_id,
                item.get("type"),
                item.get("title"),
                item.get("date"),
                item.get("time"),
                item.get("amount_inr"),
                item.get("action_needed"),
                item.get("confidence"),
                item.get("source_quote"),
                item.get("proposed_action"),
            ),
        )


def get_items_next_days(days: int = 7) -> list:
    """Approved items dated today through today+days (undated items excluded)."""
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT * FROM items
               WHERE status = 'approved'
                 AND date IS NOT NULL
                 AND date >= date('now', 'localtime')
                 AND date <= date('now', 'localtime', ?)
               ORDER BY date, time""",
            (f"+{days} days",),
        ).fetchall()
        return [dict(r) for r in rows]


def get_all_approved() -> list:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM items WHERE status = 'approved' ORDER BY date"
        ).fetchall()
        return [dict(r) for r in rows]


init_db()
