"""Small SQLite persistence for managed API keys and user playlists."""
from __future__ import annotations

import hashlib
import os
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Generator

from .config import settings


def _connect() -> sqlite3.Connection:
    path = Path(settings.database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    os.close(descriptor)
    os.chmod(path, 0o600)
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    connection.execute("PRAGMA journal_mode=WAL")
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS api_keys (
            key_hash TEXT PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            key_prefix TEXT NOT NULL,
            rate_limit INTEGER NOT NULL,
            created_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS playlists (
            id TEXT PRIMARY KEY,
            owner_hash TEXT NOT NULL,
            name TEXT NOT NULL,
            created_at REAL NOT NULL,
            UNIQUE(owner_hash, name)
        );
        CREATE TABLE IF NOT EXISTS playlist_items (
            playlist_id TEXT NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
            video_id TEXT NOT NULL,
            slug TEXT,
            title TEXT NOT NULL,
            page_url TEXT NOT NULL,
            thumbnail TEXT,
            added_at REAL NOT NULL,
            PRIMARY KEY(playlist_id, video_id)
        );
        """
    )
    return connection


@contextmanager
def _database() -> Generator[sqlite3.Connection, None, None]:
    db = _connect()
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def key_digest(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def create_managed_key(name: str, secret: str, rate_limit: int) -> dict[str, Any]:
    now = time.time()
    with _database() as db:
        db.execute(
            "INSERT INTO api_keys(key_hash, name, key_prefix, rate_limit, created_at) VALUES (?, ?, ?, ?, ?)",
            (key_digest(secret), name, secret[:8], rate_limit, now),
        )
    return {"name": name, "key_prefix": secret[:8], "rate_limit": rate_limit, "created_at": now}


def get_managed_key(secret: str) -> dict[str, Any] | None:
    with _database() as db:
        row = db.execute(
            "SELECT name, key_prefix, rate_limit, created_at FROM api_keys WHERE key_hash = ?",
            (key_digest(secret),),
        ).fetchone()
    return dict(row) if row else None


def list_managed_keys() -> list[dict[str, Any]]:
    with _database() as db:
        rows = db.execute(
            "SELECT name, key_prefix, rate_limit, created_at FROM api_keys ORDER BY created_at"
        ).fetchall()
    return [dict(row) for row in rows]


def delete_managed_key(name: str) -> bool:
    with _database() as db:
        cursor = db.execute("DELETE FROM api_keys WHERE name = ?", (name,))
    return cursor.rowcount > 0


def managed_key_count() -> int:
    with _database() as db:
        return int(db.execute("SELECT COUNT(*) FROM api_keys").fetchone()[0])


def create_playlist(owner_hash: str, name: str) -> dict[str, Any]:
    playlist_id = uuid.uuid4().hex
    now = time.time()
    with _database() as db:
        db.execute(
            "INSERT INTO playlists(id, owner_hash, name, created_at) VALUES (?, ?, ?, ?)",
            (playlist_id, owner_hash, name, now),
        )
    return {"id": playlist_id, "name": name, "created_at": now}


def get_or_create_favorites(owner_hash: str) -> dict[str, Any]:
    with _database() as db:
        playlist_id = uuid.uuid4().hex
        now = time.time()
        db.execute(
            """
            INSERT INTO playlists(id, owner_hash, name, created_at)
            VALUES (?, ?, 'Favorites', ?)
            ON CONFLICT(owner_hash, name) DO NOTHING
            """,
            (playlist_id, owner_hash, now),
        )
        row = db.execute(
            "SELECT id, name, created_at FROM playlists WHERE owner_hash = ? AND name = 'Favorites'",
            (owner_hash,),
        ).fetchone()
    if row is None:
        raise RuntimeError("could not initialize the Favorites playlist")
    return dict(row)


def list_playlists(owner_hash: str) -> list[dict[str, Any]]:
    with _database() as db:
        rows = db.execute(
            """
            SELECT p.id, p.name, p.created_at, COUNT(i.video_id) AS item_count
            FROM playlists AS p LEFT JOIN playlist_items AS i ON i.playlist_id = p.id
            WHERE p.owner_hash = ? GROUP BY p.id ORDER BY p.created_at, p.name
            """,
            (owner_hash,),
        ).fetchall()
    return [dict(row) for row in rows]


def playlist(owner_hash: str, playlist_id: str) -> dict[str, Any] | None:
    with _database() as db:
        row = db.execute(
            "SELECT id, name, created_at FROM playlists WHERE owner_hash = ? AND id = ?",
            (owner_hash, playlist_id),
        ).fetchone()
        if not row:
            return None
        items = db.execute(
            """
            SELECT video_id, slug, title, page_url, thumbnail, added_at
            FROM playlist_items
            WHERE playlist_id = ? AND EXISTS (
                SELECT 1 FROM playlists
                WHERE playlists.id = playlist_items.playlist_id
                  AND playlists.owner_hash = ?
            )
            ORDER BY added_at DESC
            """,
            (playlist_id, owner_hash),
        ).fetchall()
    return {**dict(row), "items": [dict(item) for item in items]}


def add_playlist_item(owner_hash: str, playlist_id: str, item: dict[str, Any]) -> bool:
    with _database() as db:
        exists = db.execute(
            "SELECT 1 FROM playlists WHERE owner_hash = ? AND id = ?",
            (owner_hash, playlist_id),
        ).fetchone()
        if not exists:
            return False
        db.execute(
            """
            INSERT INTO playlist_items(playlist_id, video_id, slug, title, page_url, thumbnail, added_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(playlist_id, video_id) DO UPDATE SET
                slug=excluded.slug, title=excluded.title, page_url=excluded.page_url,
                thumbnail=excluded.thumbnail, added_at=excluded.added_at
            """,
            (
                playlist_id,
                str(item["id"]),
                item.get("slug"),
                str(item["title"]),
                str(item["page_url"]),
                item.get("thumbnail"),
                time.time(),
            ),
        )
    return True


def remove_playlist_item(owner_hash: str, playlist_id: str, video_id: str) -> bool:
    with _database() as db:
        exists = db.execute(
            "SELECT 1 FROM playlists WHERE owner_hash = ? AND id = ?",
            (owner_hash, playlist_id),
        ).fetchone()
        if not exists:
            return False
        db.execute(
            "DELETE FROM playlist_items WHERE playlist_id = ? AND video_id = ?",
            (playlist_id, video_id),
        )
    return True


def delete_playlist(owner_hash: str, playlist_id: str) -> bool:
    with _database() as db:
        cursor = db.execute(
            "DELETE FROM playlists WHERE owner_hash = ? AND id = ? AND name != 'Favorites'",
            (owner_hash, playlist_id),
        )
    return cursor.rowcount > 0
