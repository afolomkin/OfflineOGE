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

Рядом с базой лежит копия соответствий ``computer_names.json``. Она нужна,
чтобы имена не «сбрасывались» на сетевые, если базу в этот момент не
удалось прочитать (её занял другой компьютер, оборвалась связь).
"""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime

from app.core import db_pool

TABLE_SQL = """
CREATE TABLE IF NOT EXISTS computer_names (
    computer_name TEXT PRIMARY KEY,
    display_name  TEXT NOT NULL,
    updated_at    TEXT NOT NULL
)
"""

MAX_DISPLAY_NAME = 60
CACHE_FILENAME = "computer_names.json"


def get_database_path(base_path: str) -> str:
    return os.path.join(base_path, "database.db")


def cache_path(base_path: str) -> str:
    return os.path.join(base_path, CACHE_FILENAME)


def normalize_name(value: str) -> str:
    """Сравнение имён без учёта регистра и лишних пробелов."""
    return " ".join(str(value or "").split()).casefold()


def _read_connection(base_path: str) -> sqlite3.Connection | None:
    """Соединение для чтения имён — из общего пула.

    Раньше на каждый вызов открывалось своё соединение, и в журнале действий
    на чтение имён уходила почти вся пачка открытий базы. Соединение пула не
    закрываем: владелец — пул, он же откатывает незавершённые транзакции.
    """
    db_path = get_database_path(base_path)
    if not base_path or not os.path.exists(db_path):
        return None
    try:
        # timeout=10 — тот же, что был у прежнего sqlite3.connect в модуле.
        return db_pool.get_connection(db_path, timeout=10)
    except sqlite3.Error:
        return None


def _rollback(conn: sqlite3.Connection) -> None:
    """Снимает незавершённую запись, не закрывая соединение пула."""
    try:
        if conn.in_transaction:
            conn.rollback()
    except sqlite3.Error:
        pass


def _load_from_db(base_path: str) -> dict[str, str] | None:
    """Имена из базы; ``None`` — базу не удалось прочитать."""
    db_path = get_database_path(base_path)
    if not base_path or not os.path.exists(db_path):
        return None
    try:
        with db_pool.read_connection(db_path, timeout=10) as conn:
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
        return None
    return {
        str(row[0]).strip(): str(row[1]).strip()
        for row in rows
        if str(row[0]).strip() and str(row[1]).strip()
    }


def _read_cache(base_path: str) -> dict[str, str]:
    try:
        with open(cache_path(base_path), "r", encoding="utf-8") as stream:
            data = json.load(stream)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {
        str(raw).strip(): str(shown).strip()
        for raw, shown in data.items()
        if str(raw).strip() and str(shown).strip()
    }


def _write_cache(base_path: str, names: dict[str, str]) -> None:
    if not base_path:
        return
    path = cache_path(base_path)
    try:
        if os.path.exists(path) and _read_cache(base_path) == names:
            return
        temporary = path + ".tmp"
        with open(temporary, "w", encoding="utf-8") as stream:
            json.dump(names, stream, ensure_ascii=False, indent=1, sort_keys=True)
            stream.flush()
            try:
                os.fsync(stream.fileno())
            except OSError:
                pass
        os.replace(temporary, path)
    except OSError:
        pass


def _restore_cache(base_path: str, names: dict[str, str]) -> bool:
    """Возвращает имена в базу, если они оттуда пропали."""
    conn = None
    try:
        conn = db_pool.get_connection(get_database_path(base_path), timeout=10)
        conn.execute(TABLE_SQL)
        now = datetime.now().isoformat(timespec="seconds")
        conn.executemany(
            "INSERT INTO computer_names "
            "(computer_name, display_name, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(computer_name) DO UPDATE SET "
            "display_name = excluded.display_name, "
            "updated_at = excluded.updated_at",
            [(raw, shown, now) for raw, shown in names.items()],
        )
        conn.commit()
    except sqlite3.Error as exc:
        print(f"[computer_names] не удалось вернуть имена в базу: {exc}")
        if conn is not None:
            _rollback(conn)
        return False
    return True


def load_names(base_path: str) -> dict[str, str]:
    """Все виртуальные имена: ``{настоящее_имя: отображаемое}``."""
    names = _load_from_db(base_path)
    if names is None:
        # База занята или недоступна — берём последнюю сохранённую копию.
        return _read_cache(base_path)
    if not names:
        cached = _read_cache(base_path)
        if cached:
            # В базе переименований нет, а в копии есть: возвращаем их,
            # чтобы имена не пропадали после перезапуска.
            if _restore_cache(base_path, cached):
                return cached
    _write_cache(base_path, names)
    return names


def cached_names(base_path: str) -> dict[str, str]:
    """Сохранённые имена компьютеров без обращения к базе.

    Нужна экранам, которые должны оставаться отзывчивыми при занятой базе:
    ``computer_names.json`` лежит рядом с ней и обновляется при каждом
    чтении имён.
    """
    return _read_cache(base_path)


def lookup(names: dict[str, str], computer_name: str) -> str:
    """Имя для показа по готовой карте переименований."""
    real = str(computer_name or "").strip()
    if not real:
        return ""
    shown = names.get(real)
    if shown:
        return shown
    wanted = normalize_name(real)
    for raw, value in names.items():
        if normalize_name(raw) == wanted:
            return value
    return real


def display_name(base_path: str, computer_name: str) -> str:
    """Имя для показа: виртуальное, если задано, иначе настоящее."""
    real = str(computer_name or "").strip()
    if not real:
        return ""
    return lookup(load_names(base_path), real)


def raw_names_for(base_path: str, display: str) -> list[str]:
    """Настоящие имена компьютеров, которым назначено это отображаемое имя."""
    wanted = normalize_name(display)
    if not wanted:
        return []
    return [
        real
        for real, shown in load_names(base_path).items()
        if normalize_name(shown) == wanted
    ]


def set_name(base_path: str, computer_name: str, display: str) -> bool:
    """Задаёт виртуальное имя. Пустое ``display`` сбрасывает переименование."""
    real = str(computer_name or "").strip()
    shown = str(display or "").strip()
    if not base_path or not real:
        return False
    if len(shown) > MAX_DISPLAY_NAME:
        shown = shown[:MAX_DISPLAY_NAME].strip()
    if not shown or normalize_name(shown) == normalize_name(real):
        return clear_name(base_path, real)

    db_path = get_database_path(base_path)
    conn = None
    try:
        conn = db_pool.get_connection(db_path, timeout=10)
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
    except sqlite3.Error as exc:
        print(f"[computer_names] не удалось сохранить имя: {exc}")
        if conn is not None:
            _rollback(conn)
        return False
    saved = _load_from_db(base_path)
    if saved is not None and normalize_name(saved.get(real, "")) != normalize_name(shown):
        # Запись не легла в базу — не делаем вид, что переименование удалось.
        print("[computer_names] имя не сохранилось в базе")
        return False
    cached = _read_cache(base_path)
    cached[real] = shown
    _write_cache(base_path, cached)
    return True


def clear_name(base_path: str, computer_name: str) -> bool:
    """Убирает виртуальное имя — компьютер снова показывается как ``WIN-...``."""
    real = str(computer_name or "").strip()
    if not base_path or not real:
        return False
    db_path = get_database_path(base_path)
    conn = None
    try:
        conn = db_pool.get_connection(db_path, timeout=10)
        conn.execute(TABLE_SQL)
        conn.execute(
            "DELETE FROM computer_names WHERE computer_name = ?", (real,)
        )
        conn.commit()
    except sqlite3.Error as exc:
        print(f"[computer_names] не удалось сбросить имя: {exc}")
        if conn is not None:
            _rollback(conn)
        return False
    cached = _read_cache(base_path)
    if cached.pop(real, None) is not None:
        _write_cache(base_path, cached)
    return True


__all__ = [
    "CACHE_FILENAME",
    "MAX_DISPLAY_NAME",
    "TABLE_SQL",
    "cache_path",
    "cached_names",
    "clear_name",
    "display_name",
    "get_database_path",
    "load_names",
    "lookup",
    "normalize_name",
    "raw_names_for",
    "set_name",
]
