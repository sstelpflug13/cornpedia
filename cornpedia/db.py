"""SQLite helpers."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Optional

from cornpedia.config import DB_PATH, SQL


def connect(path: Optional[Path] = None) -> sqlite3.Connection:
    db = Path(path or DB_PATH)
    db.parent.mkdir(parents=True, exist_ok=True)
    # check_same_thread=False: Streamlit runs script + cache_resource on different threads.
    # timeout/busy_timeout: concurrent ingest jobs wait instead of raising "database is locked".
    conn = sqlite3.connect(str(db), check_same_thread=False, timeout=60)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 60000")
    return conn


def connect_read_only(path: Optional[Path] = None) -> sqlite3.Connection:
    """For pages, which only read. The file may be replaced by a newer one at any time.

    "immutable" makes SQLite leave its -wal and -shm files alone. One left behind by an old
    database makes the new one read as malformed. Changes that a running ingest has not yet
    checkpointed into the file are not seen.
    """
    uri = Path(path or DB_PATH).resolve().as_uri() + "?mode=ro&immutable=1"
    conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    sql = (SQL / "schema.sql").read_text()
    conn.executescript(sql)
    ensure_columns(conn)
    conn.commit()


def ensure_columns(conn: sqlite3.Connection) -> None:
    """Add columns introduced after the first build so live DBs stay compatible."""
    existing = {
        r[1] for r in conn.execute("PRAGMA table_info(inbreds)").fetchall()
    }
    for col, decl in (
        ("ss_frac", "REAL"),
        ("nss_frac", "REAL"),
        ("admixture", "REAL"),
        ("pool", "TEXT"),
        ("g2f_typed", "INTEGER NOT NULL DEFAULT 0"),
        ("g2f_context", "INTEGER NOT NULL DEFAULT 0"),
        ("n_patented_hybrids", "INTEGER NOT NULL DEFAULT 0"),
        ("maturity_basis", "TEXT"),
        ("maturity_est", "REAL"),
        ("maturity_est_from", "TEXT"),
        ("maturity_est_n", "INTEGER"),
        ("maturity_est_low", "REAL"),
        ("maturity_est_high", "REAL"),
    ):
        if col not in existing:
            conn.execute("ALTER TABLE inbreds ADD COLUMN {} {}".format(col, decl))
    if "terminal_disclaimer" not in {r[1] for r in conn.execute("PRAGMA table_info(protection)")}:
        conn.execute("ALTER TABLE protection ADD COLUMN terminal_disclaimer INTEGER NOT NULL DEFAULT 0")


def upsert_source(conn: sqlite3.Connection, code: str, name: str, url: str = None,
                  retrieved_at: str = None, notes: str = None) -> int:
    conn.execute(
        """
        INSERT INTO sources (code, name, url, retrieved_at, notes)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(code) DO UPDATE SET
            name=excluded.name,
            url=COALESCE(excluded.url, sources.url),
            retrieved_at=COALESCE(excluded.retrieved_at, sources.retrieved_at),
            notes=COALESCE(excluded.notes, sources.notes)
        """,
        (code, name, url, retrieved_at, notes),
    )
    row = conn.execute("SELECT id FROM sources WHERE code = ?", (code,)).fetchone()
    return int(row["id"])


def set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )


def rebuild_fts(conn: sqlite3.Connection) -> None:
    """No-op. Catalog search is SQL LIKE over ~5k rows."""
    return


def table_count(conn: sqlite3.Connection, table: str) -> int:
    return int(conn.execute("SELECT COUNT(*) FROM {}".format(table)).fetchone()[0])
