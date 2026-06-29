import sqlite3
from datetime import datetime
from pathlib import Path

DB_PATH = Path("wiki.db")


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    with get_conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS wiki (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                parent_id  INTEGER REFERENCES wiki(id),
                title      TEXT NOT NULL,
                summary    TEXT,
                topics     TEXT,
                key_facts  TEXT,
                source     TEXT,
                updated_at TEXT,
                is_stale   INTEGER DEFAULT 0,
                is_deleted INTEGER DEFAULT 0
            )
        """)


def insert_wiki(
    title: str,
    summary: str,
    topics: str,
    key_facts: str,
    source: str,
    parent_id: int | None = None,
) -> int:
    now = datetime.now().strftime("%Y-%m-%d")
    with get_conn() as conn:
        cur = conn.execute(
            """INSERT INTO wiki (parent_id, title, summary, topics, key_facts, source, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (parent_id, title, summary, topics, key_facts, source, now),
        )
        return cur.lastrowid


def get_wiki(wiki_id: int) -> dict | None:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM wiki WHERE id = ? AND is_deleted = 0", (wiki_id,)
        ).fetchone()
        return dict(row) if row else None


def get_top_level() -> list[dict]:
    """Return all non-deleted top-level nodes (no parent)."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM wiki WHERE parent_id IS NULL AND is_deleted = 0 ORDER BY id"
        ).fetchall()
        return [dict(r) for r in rows]


def get_children(parent_id: int) -> list[dict]:
    """Return all non-deleted direct children of a node."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM wiki WHERE parent_id = ? AND is_deleted = 0 ORDER BY id",
            (parent_id,),
        ).fetchall()
        return [dict(r) for r in rows]


def get_parent_id(wiki_id: int) -> int | None:
    """Return the parent_id of a node (works even on deleted nodes)."""
    with get_conn() as conn:
        row = conn.execute(
            "SELECT parent_id FROM wiki WHERE id = ?", (wiki_id,)
        ).fetchone()
        return row["parent_id"] if row else None


def update_wiki(wiki_id: int, **kwargs):
    """Update arbitrary fields on a wiki row."""
    kwargs["updated_at"] = datetime.now().strftime("%Y-%m-%d")
    fields = ", ".join(f"{k} = ?" for k in kwargs)
    values = list(kwargs.values()) + [wiki_id]
    with get_conn() as conn:
        conn.execute(f"UPDATE wiki SET {fields} WHERE id = ?", values)


def set_parent(wiki_id: int, parent_id: int):
    with get_conn() as conn:
        conn.execute("UPDATE wiki SET parent_id = ? WHERE id = ?", (parent_id, wiki_id))


def mark_stale(wiki_id: int):
    with get_conn() as conn:
        conn.execute("UPDATE wiki SET is_stale = 1 WHERE id = ?", (wiki_id,))


def mark_deleted(wiki_id: int):
    with get_conn() as conn:
        conn.execute("UPDATE wiki SET is_deleted = 1 WHERE id = ?", (wiki_id,))


def has_live_children(parent_id: int) -> bool:
    """True if the node has at least one non-deleted child."""
    with get_conn() as conn:
        count = conn.execute(
            "SELECT COUNT(*) FROM wiki WHERE parent_id = ? AND is_deleted = 0",
            (parent_id,),
        ).fetchone()[0]
        return count > 0


def get_all() -> list[dict]:
    """Return all non-deleted wiki nodes ordered by id."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM wiki WHERE is_deleted = 0 ORDER BY id"
        ).fetchall()
        return [dict(r) for r in rows]
