"""Хранилище логов и ошибок ученика в SQLite.

Заменяет два текстовых файла:

* ``log.txt`` → таблица ``app_log`` (append-only журнал действий, который
  раньше писал ``Utils.filelog``).
* ``oshibki.txt`` → таблица ``task_mistakes`` (накопитель неправильно
  решённых заданий, к которому обращается редактор ответов).

Обе таблицы создаются автоматически при первом обращении
(``CREATE TABLE IF NOT EXISTS``). Скрипт первичного переноса данных из
старых .txt — ``.any_files/add_scripts/migrate_txt_to_db.py``.

Структуры таблиц::

    app_log (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at    TEXT NOT NULL,        -- ISO datetime
        action        TEXT NOT NULL,
        computer_name TEXT,
        hostname      TEXT,
        ip_address    TEXT,
        username      TEXT
    )

    task_mistakes (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at  TEXT NOT NULL,          -- ISO datetime
        task_path   TEXT NOT NULL           -- "/N/img_name.jpg" — формат, как раньше в oshibki.txt
    )
"""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime


APP_LOG_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS app_log (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at    TEXT NOT NULL,
    action        TEXT NOT NULL,
    computer_name TEXT,
    hostname      TEXT,
    ip_address    TEXT,
    username      TEXT
)
"""

TASK_MISTAKES_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS task_mistakes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    task_path  TEXT NOT NULL
)
"""


def get_database_path(base_path: str) -> str:
    """Возвращает путь к ``database.db`` в каталоге ``base_path``."""
    return os.path.join(base_path, "database.db")


def _app_log_ready(conn: sqlite3.Connection) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'app_log'"
    ).fetchone() is not None


def _task_mistakes_ready(conn: sqlite3.Connection) -> bool:
    table = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'task_mistakes'"
    ).fetchone()
    if table is None:
        return False
    index = conn.execute(
        "SELECT 1 FROM sqlite_master "
        "WHERE type = 'index' AND name = 'idx_task_mistakes_task_path'"
    ).fetchone()
    return index is not None


def _ensure_app_log_table(conn: sqlite3.Connection) -> None:
    if not _app_log_ready(conn):
        conn.execute(APP_LOG_TABLE_SQL)


def _ensure_task_mistakes_table(conn: sqlite3.Connection) -> None:
    if _task_mistakes_ready(conn):
        return
    conn.execute(TASK_MISTAKES_TABLE_SQL)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_task_mistakes_task_path "
        "ON task_mistakes(task_path)"
    )


def ensure_log_tables(db_path: str) -> None:
    """Создаёт обе таблицы (``app_log`` и ``task_mistakes``), если их нет."""
    conn = sqlite3.connect(db_path)
    try:
        _ensure_app_log_table(conn)
        _ensure_task_mistakes_table(conn)
        conn.commit()
    finally:
        conn.close()


def append_log(
    base_path: str,
    action: str,
    *,
    computer_name: str = "",
    hostname: str = "",
    ip_address: str = "",
    username: str = "",
) -> None:
    """Дописывает запись в таблицу ``app_log``.

    Сбой БД глушится — журналирование не должно валить приложение.
    """
    db_path = get_database_path(base_path)
    try:
        conn = sqlite3.connect(db_path)
        try:
            _ensure_app_log_table(conn)
            conn.execute(
                "INSERT INTO app_log "
                "(created_at, action, computer_name, hostname, ip_address, username) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    datetime.now().isoformat(timespec="seconds"),
                    action,
                    computer_name,
                    hostname,
                    ip_address,
                    username,
                ),
            )
            conn.commit()
        finally:
            conn.close()
    except sqlite3.Error:
        pass


def append_mistake(base_path: str, task_path: str) -> None:
    """Регистрирует одну ошибку ученика — одна строка в ``task_mistakes``.

    ``task_path`` сохраняется в том же виде, в котором он попадал в
    ``oshibki.txt``: например ``"/3/3019_3.jpg"``.
    """
    db_path = get_database_path(base_path)
    conn = sqlite3.connect(db_path)
    try:
        _ensure_task_mistakes_table(conn)
        conn.execute(
            "INSERT INTO task_mistakes (created_at, task_path) VALUES (?, ?)",
            (datetime.now().isoformat(timespec="seconds"), task_path),
        )
        conn.commit()
    finally:
        conn.close()


def append_mistakes(base_path: str, task_paths) -> None:
    """Записывает несколько ошибок одной транзакцией.

    На сетевой папке это заметно быстрее, чем отдельный commit на каждую
    ошибку: при сдаче работы их может быть до десяти.
    """
    paths = [str(path) for path in task_paths if path]
    if not paths:
        return
    db_path = get_database_path(base_path)
    conn = sqlite3.connect(db_path)
    try:
        _ensure_task_mistakes_table(conn)
        now = datetime.now().isoformat(timespec="seconds")
        conn.executemany(
            "INSERT INTO task_mistakes (created_at, task_path) VALUES (?, ?)",
            [(now, path) for path in paths],
        )
        conn.commit()
    finally:
        conn.close()


def count_mistakes_per_task(base_path: str) -> list[tuple[str, int]]:
    """Возвращает список ``(task_path, count)`` по всем зарегистрированным ошибкам.

    Сортировка — по убыванию количества (как в исходном дереве редактора
    ответов). Если таблицы нет — возвращается пустой список.
    """
    db_path = get_database_path(base_path)
    if not os.path.exists(db_path):
        return []
    conn = sqlite3.connect(db_path)
    try:
        _ensure_task_mistakes_table(conn)
        rows = conn.execute(
            "SELECT task_path, COUNT(*) AS cnt "
            "FROM task_mistakes "
            "GROUP BY task_path "
            "ORDER BY cnt DESC, task_path ASC"
        ).fetchall()
    finally:
        conn.close()
    return [(str(row[0]), int(row[1])) for row in rows]


def delete_mistakes_by_path(base_path: str, task_path: str) -> int:
    """Удаляет все записи об ошибках конкретного задания. Возвращает число удалённых строк."""
    db_path = get_database_path(base_path)
    conn = sqlite3.connect(db_path)
    try:
        _ensure_task_mistakes_table(conn)
        cur = conn.execute(
            "DELETE FROM task_mistakes WHERE task_path = ?", (task_path,)
        )
        conn.commit()
        return cur.rowcount or 0
    finally:
        conn.close()


def delete_all_mistakes(base_path: str) -> int:
    """Очищает таблицу ``task_mistakes``. Возвращает число удалённых строк."""
    db_path = get_database_path(base_path)
    conn = sqlite3.connect(db_path)
    try:
        _ensure_task_mistakes_table(conn)
        cur = conn.execute("DELETE FROM task_mistakes")
        conn.commit()
        return cur.rowcount or 0
    finally:
        conn.close()
