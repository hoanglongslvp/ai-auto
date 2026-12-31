import sqlite3
import json
from datetime import datetime
from typing import Any, Optional
from config import DB_PATH


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS videos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_id TEXT UNIQUE NOT NULL,
                source_url TEXT NOT NULL,
                topic TEXT DEFAULT '',
                original_title TEXT DEFAULT '',
                author TEXT DEFAULT '',
                likes INTEGER DEFAULT 0,
                status TEXT DEFAULT 'discovered',
                raw_video_path TEXT DEFAULT '',
                output_video_path TEXT DEFAULT '',
                zh_segments_json TEXT DEFAULT '[]',
                vi_segments_json TEXT DEFAULT '[]',
                vi_title TEXT DEFAULT '',
                vi_caption TEXT DEFAULT '',
                vi_hashtags TEXT DEFAULT '',
                fb_post_id TEXT DEFAULT '',
                tiktok_post_id TEXT DEFAULT '',
                error_message TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )


def upsert_video(
    source_id: str,
    source_url: str,
    topic: str = "",
    original_title: str = "",
    author: str = "",
    likes: int = 0,
) -> int:
    now = datetime.now().isoformat(timespec="seconds")
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id FROM videos WHERE source_id = ?", (source_id,)
        ).fetchone()
        if row:
            return int(row["id"])
        cur = conn.execute(
            """
            INSERT INTO videos (
                source_id, source_url, topic, original_title, author, likes,
                status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'discovered', ?, ?)
            """,
            (source_id, source_url, topic, original_title, author, likes, now, now),
        )
        return int(cur.lastrowid)


def update_video(video_id: int, **fields: Any) -> None:
    if not fields:
        return
    fields["updated_at"] = datetime.now().isoformat(timespec="seconds")
    cols = ", ".join(f"{k} = ?" for k in fields.keys())
    vals = list(fields.values()) + [video_id]
    with get_conn() as conn:
        conn.execute(f"UPDATE videos SET {cols} WHERE id = ?", vals)


def get_video(video_id: int) -> Optional[dict]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM videos WHERE id = ?", (video_id,)).fetchone()
        return dict(row) if row else None


def list_videos(limit: int = 50) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM videos ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]


def count_processed_today() -> int:
    today = datetime.now().strftime("%Y-%m-%d")
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT COUNT(*) AS cnt FROM videos
            WHERE created_at LIKE ? AND status IN ('ready', 'published', 'processing')
            """,
            (f"{today}%",),
        ).fetchone()
        return int(row["cnt"]) if row else 0


def video_exists(source_id: str) -> bool:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT 1 FROM videos WHERE source_id = ?", (source_id,)
        ).fetchone()
        return row is not None
