"""SQLite for local development and PostgreSQL for serverless production.

Existing SQLite files are never altered by selecting PostgreSQL. Run the explicit
migration script to copy data into a configured DATABASE_URL.
"""
from __future__ import annotations

import os
import re
import sqlite3
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
USE_POSTGRES = bool(DATABASE_URL)

if USE_POSTGRES:
    import psycopg
    from psycopg.rows import dict_row
    from psycopg.errors import UniqueViolation
else:
    DATABASE_PATH = Path(os.environ.get("SQLITE_PATH", ROOT / "thunder_clap.db"))


class _Cursor:
    def __init__(self, cursor: Any, lastrowid: int | None = None):
        self._cursor = cursor
        self.lastrowid = lastrowid

    def fetchone(self):
        return self._cursor.fetchone()

    def fetchall(self):
        return self._cursor.fetchall()

    def __iter__(self):
        return iter(self._cursor)


class _PostgresConnection:
    """Small sqlite-like adapter used to preserve existing route SQL."""

    def __init__(self, connection):
        self.connection = connection

    def execute(self, query: str, params=()):
        # A sqlite-only sequence reset is intentionally a no-op on PostgreSQL.
        if query.strip().lower().startswith("delete from sqlite_sequence"):
            return _Cursor(self.connection.execute("SELECT 1 WHERE FALSE"))

        query = query.replace("username COLLATE NOCASE", "username")
        # Existing application statements use sqlite qmark placeholders.
        query = query.replace("?", "%s")
        returning_id = bool(re.match(r"\s*INSERT\s+INTO\s+users\b", query, re.I))
        if returning_id:
            query = query.rstrip().rstrip(";") + " RETURNING id"
        try:
            cursor = self.connection.execute(query, params)
        except UniqueViolation as error:
            raise sqlite3.IntegrityError(str(error)) from error
        lastrowid = None
        if returning_id:
            row = cursor.fetchone()
            lastrowid = row["id"] if row else None
        return _Cursor(cursor, lastrowid)

    def executescript(self, script: str):
        for statement in script.split(";"):
            if statement.strip():
                self.execute(statement)

    def __enter__(self):
        self.connection.__enter__()
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return self.connection.__exit__(exc_type, exc_value, traceback)


def connect():
    if USE_POSTGRES:
        return _PostgresConnection(psycopg.connect(DATABASE_URL, row_factory=dict_row))
    connection = sqlite3.connect(DATABASE_PATH, factory=_ClosingConnection)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


class _ClosingConnection(sqlite3.Connection):
    def __exit__(self, exc_type, exc_value, traceback):
        try:
            return super().__exit__(exc_type, exc_value, traceback)
        finally:
            self.close()


POSTGRES_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
 id BIGSERIAL PRIMARY KEY, username TEXT NOT NULL UNIQUE,
 display_name TEXT NOT NULL, password_hash TEXT NOT NULL,
 bio TEXT NOT NULL DEFAULT '', is_active INTEGER NOT NULL DEFAULT 1,
 is_boss INTEGER NOT NULL DEFAULT 0, created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS posts (
 id BIGSERIAL PRIMARY KEY, user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 image TEXT NOT NULL, caption TEXT NOT NULL DEFAULT '',
 created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
 media_type TEXT NOT NULL DEFAULT 'image', original_filename TEXT NOT NULL DEFAULT '',
 file_size BIGINT NOT NULL DEFAULT 0, link_url TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS likes (
 post_id BIGINT NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
 user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY (post_id,user_id)
);
CREATE TABLE IF NOT EXISTS comments (
 id BIGSERIAL PRIMARY KEY, post_id BIGINT NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
 user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE, body TEXT NOT NULL,
 created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS follows (
 follower_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 followed_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
 PRIMARY KEY (follower_id,followed_id), CHECK (follower_id != followed_id)
);
CREATE INDEX IF NOT EXISTS posts_by_user ON posts(user_id,created_at DESC);
CREATE INDEX IF NOT EXISTS comments_by_post ON comments(post_id,created_at);
CREATE INDEX IF NOT EXISTS follows_by_followed ON follows(followed_id);
"""


def init_db() -> None:
    if USE_POSTGRES:
        with psycopg.connect(DATABASE_URL) as connection:
            for statement in POSTGRES_SCHEMA.split(";"):
                if statement.strip():
                    connection.execute(statement)
        return

    with connect() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                display_name TEXT NOT NULL, password_hash TEXT NOT NULL, bio TEXT NOT NULL DEFAULT '',
                is_active INTEGER NOT NULL DEFAULT 1, is_boss INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS posts (
                id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                image TEXT NOT NULL, caption TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                media_type TEXT NOT NULL DEFAULT 'image', original_filename TEXT NOT NULL DEFAULT '',
                file_size INTEGER NOT NULL DEFAULT 0, link_url TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS likes (
                post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(post_id,user_id)
            );
            CREATE TABLE IF NOT EXISTS comments (
                id INTEGER PRIMARY KEY AUTOINCREMENT, post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, body TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS follows (
                follower_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                followed_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(follower_id,followed_id),
                CHECK(follower_id != followed_id)
            );
            CREATE INDEX IF NOT EXISTS posts_by_user ON posts(user_id,created_at DESC);
            CREATE INDEX IF NOT EXISTS comments_by_post ON comments(post_id,created_at);
            CREATE INDEX IF NOT EXISTS follows_by_followed ON follows(followed_id);
            """
        )
        for table, additions in {
            "posts": {
                "media_type": "TEXT NOT NULL DEFAULT 'image'",
                "original_filename": "TEXT NOT NULL DEFAULT ''",
                "file_size": "INTEGER NOT NULL DEFAULT 0",
                "link_url": "TEXT NOT NULL DEFAULT ''",
            },
            "users": {
                "is_active": "INTEGER NOT NULL DEFAULT 1",
                "is_boss": "INTEGER NOT NULL DEFAULT 0",
            },
        }.items():
            existing = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
            for column, definition in additions.items():
                if column not in existing:
                    db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def database_healthcheck() -> bool:
    with connect() as db:
        db.execute("SELECT 1").fetchone()
    return True
