"""Copy an existing Thunder Clap SQLite database into configured PostgreSQL.

This is opt-in and does not modify or delete the source SQLite file. Usage:
  DATABASE_URL='postgresql://...' python scripts/migrate_sqlite_to_postgres.py [path/to/thunder_clap.db]
"""
from __future__ import annotations

import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import psycopg
from database import POSTGRES_SCHEMA

TABLES = ("users", "posts", "likes", "comments", "follows")


def main() -> None:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise SystemExit("DATABASE_URL is required; source SQLite file is unchanged.")
    source_path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "thunder_clap.db"
    if not source_path.is_file():
        raise SystemExit(f"SQLite database not found: {source_path}")

    source = sqlite3.connect(f"file:{source_path.resolve()}?mode=ro", uri=True)
    source.row_factory = sqlite3.Row
    with psycopg.connect(url) as target:
        for statement in POSTGRES_SCHEMA.split(";"):
            if statement.strip():
                target.execute(statement)
        for table in TABLES:
            rows = source.execute(f"SELECT * FROM {table}").fetchall()
            if not rows:
                continue
            columns = rows[0].keys()
            names = ",".join('"' + name + '"' for name in columns)
            placeholders = ",".join("%s" for _ in columns)
            sql = f"INSERT INTO {table} ({names}) VALUES ({placeholders}) ON CONFLICT DO NOTHING"
            target.executemany(sql, [tuple(row[name] for name in columns) for row in rows])
        for table in ("users", "posts", "comments"):
            target.execute(
                "SELECT setval(pg_get_serial_sequence(%s, 'id'), COALESCE((SELECT MAX(id) FROM " + table + "), 1), true)",
                (table,),
            )
    source.close()
    print(f"Migration completed from {source_path}; source data was preserved.")


if __name__ == "__main__":
    main()
