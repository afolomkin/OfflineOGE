"""Полная схема ``database.db`` и безопасные миграции колонок.

Существующие базы проходят только через ``CREATE ... IF NOT EXISTS`` и
добавление недостающих колонок — данные не пересоздаются. Новые базы
получают все таблицы, которые использует приложение.
"""

from __future__ import annotations

import os
import sqlite3

SCHEMA_VERSION = 1

_MAIN_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS students (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        lname TEXT NOT NULL,
        fname TEXT NOT NULL,
        och TEXT,
        avg REAL DEFAULT 0.0,
        level INTEGER DEFAULT 0,
        skills TEXT DEFAULT '{}',
        klass TEXT NOT NULL DEFAULT '',
        academic_year TEXT NOT NULL DEFAULT '',
        school TEXT NOT NULL DEFAULT '',
        plant_stage INTEGER NOT NULL DEFAULT 0,
        is_exam INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS skills (
        skill_id INTEGER PRIMARY KEY AUTOINCREMENT,
        task_type INTEGER NOT NULL,
        skill_name TEXT UNIQUE NOT NULL,
        priority TEXT DEFAULT 'средний',
        reference_priority TEXT DEFAULT 'средний'
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS task_skills (
        task_id TEXT NOT NULL,
        skill_id INTEGER NOT NULL,
        weight REAL NOT NULL,
        PRIMARY KEY (task_id, skill_id),
        FOREIGN KEY (skill_id) REFERENCES skills (skill_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS messages (
        message_id INTEGER PRIMARY KEY AUTOINCREMENT,
        sender_type TEXT NOT NULL,
        sender_id INTEGER,
        student_id INTEGER NOT NULL,
        message_text TEXT NOT NULL,
        timestamp TEXT NOT NULL,
        is_read INTEGER DEFAULT 0,
        task_image TEXT,
        reply_to_message_id INTEGER
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY,
        value TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS tasks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        image_path TEXT NOT NULL UNIQUE,
        answer TEXT NOT NULL DEFAULT '',
        level INTEGER NOT NULL DEFAULT 0,
        reference_level INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS app_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TEXT NOT NULL,
        action TEXT NOT NULL,
        computer_name TEXT,
        hostname TEXT,
        ip_address TEXT,
        username TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS task_mistakes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TEXT NOT NULL,
        task_path TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS computer_names (
        computer_name TEXT PRIMARY KEY,
        display_name  TEXT NOT NULL,
        updated_at    TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS test_history (
        id INTEGER PRIMARY KEY,
        student_id INTEGER NOT NULL,
        test_date TEXT NOT NULL,
        duration TEXT,
        total_score INTEGER DEFAULT 0,
        grade INTEGER DEFAULT 0,
        theory_total INTEGER DEFAULT 0,
        computer_name TEXT,
        tasks TEXT NOT NULL DEFAULT '{}',
        academic_year TEXT NOT NULL DEFAULT '',
        blocked INTEGER NOT NULL DEFAULT 0,
        anti_cheat TEXT NOT NULL DEFAULT '',
        FOREIGN KEY (student_id) REFERENCES students(id)
    )
    """,
)

_INDEXES = (
    "CREATE INDEX IF NOT EXISTS idx_messages_student ON messages(student_id)",
    "CREATE INDEX IF NOT EXISTS idx_messages_unread ON messages(student_id, is_read)",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_tasks_image_path ON tasks(image_path)",
    "CREATE INDEX IF NOT EXISTS idx_task_mistakes_task_path ON task_mistakes(task_path)",
    "CREATE INDEX IF NOT EXISTS idx_test_history_student ON test_history(student_id)",
    "CREATE INDEX IF NOT EXISTS idx_test_history_date ON test_history(test_date)",
)

_STUDENTS_COLUMNS = {
    "klass": "TEXT NOT NULL DEFAULT ''",
    "academic_year": "TEXT NOT NULL DEFAULT ''",
    "school": "TEXT NOT NULL DEFAULT ''",
    "plant_stage": "INTEGER NOT NULL DEFAULT 0",
    "is_exam": "INTEGER NOT NULL DEFAULT 0",
    "skills": "TEXT DEFAULT '{}'",
}

_TEST_HISTORY_COLUMNS = {
    "duration": "TEXT",
    "total_score": "INTEGER DEFAULT 0",
    "grade": "INTEGER DEFAULT 0",
    "theory_total": "INTEGER DEFAULT 0",
    "computer_name": "TEXT",
    "tasks": "TEXT NOT NULL DEFAULT '{}'",
    "academic_year": "TEXT NOT NULL DEFAULT ''",
    "blocked": "INTEGER NOT NULL DEFAULT 0",
    "anti_cheat": "TEXT NOT NULL DEFAULT ''",
}

_TASKS_COLUMNS = {
    "answer": "TEXT NOT NULL DEFAULT ''",
    "level": "INTEGER NOT NULL DEFAULT 0",
    "reference_level": "INTEGER NOT NULL DEFAULT 0",
}


def database_path(base_path: str) -> str:
    return os.path.join(base_path, "database.db")


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _add_columns(
    conn: sqlite3.Connection, table: str, required: dict[str, str]
) -> set[str]:
    """Добавляет недостающие колонки и возвращает их имена."""
    existing = _columns(conn, table)
    added: set[str] = set()
    for name, definition in required.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")
            added.add(name)
    return added


def ensure_full_schema(base_path: str) -> str:
    """Создаёт/дополняет ``database.db`` и возвращает путь к ней."""
    os.makedirs(base_path, exist_ok=True)
    db_path = database_path(base_path)
    # Быстрый путь для сетевой папки: если схема уже актуальна, не выполняем
    # ни CREATE, ни ALTER, ни PRAGMA-запись — только читаем user_version.
    if os.path.exists(db_path):
        try:
            probe = sqlite3.connect(db_path, timeout=15)
            try:
                version = probe.execute("PRAGMA user_version").fetchone()[0]
            finally:
                probe.close()
            if int(version) >= SCHEMA_VERSION:
                return db_path
        except (sqlite3.Error, TypeError, ValueError):
            pass
    conn = sqlite3.connect(db_path, timeout=15)
    try:
        for statement in _MAIN_SCHEMA:
            conn.execute(statement)

        students_added = _add_columns(conn, "students", _STUDENTS_COLUMNS)
        if "plant_stage" in students_added:
            conn.execute(
                """
                UPDATE students SET plant_stage = (
                    SELECT CASE WHEN COUNT(*) > 7 THEN 7 ELSE COUNT(*) END
                    FROM test_history
                    WHERE test_history.student_id = students.id
                    AND test_history.grade > 2
                )
                """
            )

        history_added = _add_columns(conn, "test_history", _TEST_HISTORY_COLUMNS)
        if "academic_year" in history_added:
            conn.execute(
                """
                UPDATE test_history
                SET academic_year = COALESCE(
                    (SELECT students.academic_year FROM students
                     WHERE students.id = test_history.student_id),
                    ''
                )
                WHERE academic_year = '' OR academic_year IS NULL
                """
            )

        _add_columns(conn, "tasks", _TASKS_COLUMNS)
        _add_columns(
            conn,
            "messages",
            {
                "task_image": "TEXT",
                "reply_to_message_id": "INTEGER",
            },
        )

        for statement in _INDEXES:
            try:
                conn.execute(statement)
            except sqlite3.IntegrityError:
                pass

        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        conn.commit()
    finally:
        conn.close()
    return db_path


def schema_version(base_path: str) -> int:
    """Версия схемы из ``PRAGMA user_version`` (0 для старых баз)."""
    db_path = database_path(base_path)
    if not os.path.isfile(db_path):
        return 0
    conn = sqlite3.connect(db_path, timeout=15)
    try:
        return int(conn.execute("PRAGMA user_version").fetchone()[0])
    finally:
        conn.close()
