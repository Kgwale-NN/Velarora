"""
backend/db/_core.py
───────────────
Thread-local SQLite connection pool and low-level schema helpers.

Imported by every other db sub-module — nothing in this file imports
from any other backend.db.* module.
"""
from __future__ import annotations

import os
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

DB_PATH = Path("data/monitor.db")
_tls    = threading.local()


def open_sqlite(path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA busy_timeout = 10000")
    conn.execute("PRAGMA cache_size = -8192")
    conn.execute("PRAGMA temp_store = MEMORY")
    return conn


def _conn():
    """
    Return a per-thread SQLite connection, reopening it when DB_PATH changes
    (important for test isolation where each fixture swaps the path).
    """
    address = os.getenv("VELARORA_DATA_ADDRESS")
    db_path = str(DB_PATH) if not address else None
    conn = getattr(_tls, "conn", None)
    if (conn is None or getattr(_tls, "db_path", None) != db_path
            or getattr(_tls, "remote_address", None) != address or getattr(conn, "closed", False)):
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
        if address:
            from backend.db.remote import RemoteConnection

            conn = RemoteConnection.from_environment(address)
        else:
            conn = open_sqlite(DB_PATH)
        _tls.conn = conn
        _tls.db_path = db_path
        _tls.remote_address = address
    return conn


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
