"""Per-thread SQLite connection pool."""
from __future__ import annotations

import os
import sqlite3
import threading
from dataclasses import dataclass


@dataclass
class _ConnectionEntry:
    filepath: str
    connection: sqlite3.Connection


_connections: dict[int, _ConnectionEntry] = {}
_lock = threading.Lock()


def _normalize_path(filepath: str) -> str:
    return os.path.abspath(filepath)


def _close_entry(thread_id: int, entry: _ConnectionEntry) -> None:
    try:
        if entry.connection.in_transaction:
            entry.connection.rollback()
    except sqlite3.Error:
        pass
    try:
        entry.connection.close()
    except sqlite3.Error:
        pass
    _connections.pop(thread_id, None)


def get_connection(filepath: str) -> sqlite3.Connection:
    db_path = _normalize_path(filepath)
    thread_id = threading.get_ident()
    with _lock:
        entry = _connections.get(thread_id)
        if entry is not None and entry.filepath == db_path:
            return entry.connection
        if entry is not None:
            _close_entry(thread_id, entry)
        connection = sqlite3.connect(db_path, timeout=15)
        _connections[thread_id] = _ConnectionEntry(db_path, connection)
        return connection


def close_connection(filepath: str | None = None) -> None:
    thread_id = threading.get_ident()
    db_path = _normalize_path(filepath) if filepath else None
    with _lock:
        entry = _connections.get(thread_id)
        if entry is None:
            return
        if db_path is not None and entry.filepath != db_path:
            return
        _close_entry(thread_id, entry)
