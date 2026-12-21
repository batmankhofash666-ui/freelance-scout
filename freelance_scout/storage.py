from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .models import Project


def _init_db(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS seen_projects (
            uid TEXT PRIMARY KEY,
            source TEXT NOT NULL,
            title TEXT NOT NULL,
            url TEXT NOT NULL,
            first_seen_at TEXT NOT NULL,
            last_seen_at TEXT NOT NULL,
            best_score INTEGER NOT NULL DEFAULT 0,
            budget_max INTEGER
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS seen_replies (
            uid TEXT PRIMARY KEY,
            platform TEXT NOT NULL,
            subject TEXT NOT NULL,
            seen_at TEXT NOT NULL
        )
        """
    )
    conn.commit()


def sync_seen_replies(db_path: Path, replies: list, save: bool = True) -> list:
    """Mark ``reply.is_new`` against SQLite and return only new replies."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    conn = sqlite3.connect(db_path)
    try:
        _init_db(conn)
        existing = {row[0] for row in conn.execute("SELECT uid FROM seen_replies").fetchall()}
        new_replies = []
        for r in replies:
            if r.uid in existing:
                r.is_new = False
            else:
                r.is_new = True
                new_replies.append(r)
        if save and new_replies:
            conn.executemany(
                """
                INSERT OR IGNORE INTO seen_replies (uid, platform, subject, seen_at)
                VALUES (?, ?, ?, ?)
                """,
                [(r.uid, r.platform, r.subject, now_iso) for r in new_replies],
            )
            conn.commit()
        return new_replies
    finally:
        conn.close()


def sync_seen_projects(
    db_path: Path, projects: list[Project], save: bool = True
) -> tuple[int, int]:
    """Mark each project's ``is_new`` flag against SQLite and optionally upsert.

    Returns ``(new_count, seen_count)``.
    """
    db_path.parent.mkdir(parents=True, exist_ok=True)
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    conn = sqlite3.connect(db_path)
    try:
        _init_db(conn)
        existing_uids = {
            row[0] for row in conn.execute("SELECT uid FROM seen_projects").fetchall()
        }

        new_count = 0
        seen_count = 0
        for p in projects:
            if p.uid in existing_uids:
                p.is_new = False
                seen_count += 1
            else:
                p.is_new = True
                new_count += 1

        if save and projects:
            conn.executemany(
                """
                INSERT INTO seen_projects
                    (uid, source, title, url, first_seen_at, last_seen_at, best_score, budget_max)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(uid) DO UPDATE SET
                    title = excluded.title,
                    url = excluded.url,
                    last_seen_at = excluded.last_seen_at,
                    best_score = MAX(seen_projects.best_score, excluded.best_score),
                    budget_max = COALESCE(excluded.budget_max, seen_projects.budget_max)
                """,
                [
                    (
                        p.uid,
                        p.source,
                        p.title,
                        p.url,
                        now_iso,
                        now_iso,
                        int(p.score),
                        p.budget_max,
                    )
                    for p in projects
                ],
            )
            conn.commit()

        return new_count, seen_count
    finally:
        conn.close()
