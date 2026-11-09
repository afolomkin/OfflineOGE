"""Виртуальные имена компьютеров.

В школе компьютеры называются ``WIN-HLH9J...``. Администратор может задать
понятное имя («Компьютер 9»), и оно используется в журнале, списке «Кто
онлайн» и окне удалённого просмотра. Настоящее имя при этом не меняется —
оно остаётся в ``app_log`` и в heartbeat-файлах, поэтому переименование
можно сделать в любой момент, в том числе задним числом.

Соответствия хранятся в таблице ``computer_names`` той же ``database.db``::

    computer_names (
        computer_name TEXT PRIMARY KEY,  -- настоящее имя (WIN-...)
        display_name  TEXT NOT NULL,     -- как показывать администратору
        updated_at    TEXT NOT NULL
    )

Таблица создаётся при первом переименовании. Чтение никогда не создаёт
таблицу и не мешает работе, если её ещё нет.
"""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime

TABLE_SQL = """
CREATE TABLE IF NOT EXISTS computer_names (
    computer_name TEXT PRIMARY KEY,
    display_name  TEXT NOT NULL,
    updated_at    TEXT NOT NULL
)
"""

MAX_DISPLAY_NAME = 60


def get_database_path(base_path: str) -> str:
    return os.path.join(base_path, "database.db")


def _read_connection(base_path: str) -> sqlite3.Connection | None:
    db_path = get_database_path(base_path)
    if not base_path or not os.path.exists(db_path):
        return None
    try:
        return sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=10)
    except sqlite3.Error:
        return None


def load_names(base_path: str) -> dict[str, str]:
    """Все виртуальные имена: ``{настоящее_имя: отображаемое}``."""
    conn = _read_connection(base_path)
    if conn is None:
        return {}
    try:
        if (
            conn.execute(
                "SELECT 1 FROM sqlite_master "
                "WHERE type = 'table' AND name = 'computer_names'"
            ).fetchone()
            is None
        ):
            return {}
        rows = conn.execute(
            "SELECT computer_name, display_name FROM computer_names"
        ).fetchall()
    except sqlite3.Error:
        return {}
    finally:
        conn.close()
    return {
        str(row[0]): str(row[1])
        for row in rows
        if str(row[0]).strip() and str(row[1]).strip()
    }


def display_name(base_path: str, computer_name: str) -> str:
    """Имя для показа: виртуальное, если задано, иначе настоящее."""
    real = str(computer_name or "").strip()
    if not real:
        return ""
    return load_names(base_path).get(real, real)


def raw_names_for(base_path: str, display: str) -> list[str]:
    """Настоящие имена компьютеров, которым назначено это отображаемое имя."""
    wanted = str(display or "").strip().casefold()
    if not wanted:
        return []
    return [
        real
        for real, shown in load_names(base_path).items()
        if shown.casefold() == wanted
    ]


def set_name(base_path: str, computer_name: str, display: str) -> bool:
    """Задаёт виртуальное имя. Пустое ``display`` сбрасывает переименование."""
    real = str(computer_name or "").strip()
    shown = str(display or "").strip()
    if not base_path or not real:
        return False
    if len(shown) > MAX_DISPLAY_NAME:
        shown = shown[:MAX_DISPLAY_NAME].strip()
    if not shown or shown == real:
        return clear_name(base_path, real)

    db_path = get_database_path(base_path)
    try:
        conn = sqlite3.connect(db_path, timeout=10)
        try:
            conn.execute(TABLE_SQL)
            conn.execute(
                "INSERT INTO computer_names "
                "(computer_name, display_name, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(computer_name) DO UPDATE SET "
                "display_name = excluded.display_name, "
                "updated_at = excluded.updated_at",
                (real, shown, datetime.now().isoformat(timespec="seconds")),
            )
            conn.commit()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        print(f"[computer_names] не удалось сохранить имя: {exc}")
        return False
    return True


def clear_name(base_path: str, computer_name: str) -> bool:
    """Убирает виртуальное имя — компьютер снова показывается как ``WIN-...``."""
    real = str(computer_name or "").strip()
    if not base_path or not real:
        return False
    db_path = get_database_path(base_path)
    try:
        conn = sqlite3.connect(db_path, timeout=10)
        try:
            conn.execute(TABLE_SQL)
            conn.execute(
                "DELETE FROM computer_names WHERE computer_name = ?", (real,)
            )
            conn.commit()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        print(f"[computer_names] не удалось сбросить имя: {exc}")
        return False
    return True


__all__ = [
    "MAX_DISPLAY_NAME",
    "TABLE_SQL",
    "clear_name",
    "display_name",
    "get_database_path",
    "load_names",
    "raw_names_for",
    "set_name",
]
