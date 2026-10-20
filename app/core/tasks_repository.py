"""Работа с банком заданий в таблице ``tasks`` SQLite-базы."""
from __future__ import annotations

import os
import sqlite3

from app.core.db_pool import close_connection, get_connection


TASKS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    image_path TEXT NOT NULL UNIQUE,
    answer TEXT NOT NULL DEFAULT '',
    level INTEGER NOT NULL DEFAULT 0,
    reference_level INTEGER NOT NULL DEFAULT 0
)
"""


def get_database_path(base_path):
    """Возвращает путь к database.db."""
    return os.path.join(base_path, "database.db")


def ensure_tasks_table(db_path):
    """Создаёт таблицу tasks, если её ещё нет."""
    try:
        conn = get_connection(db_path)
        conn.execute(TASKS_TABLE_SQL)
        existing_columns = {
            row[1] for row in conn.execute("PRAGMA table_info(tasks)").fetchall()
        }
        required_columns = {
            "image_path": "TEXT NOT NULL DEFAULT ''",
            "answer": "TEXT NOT NULL DEFAULT ''",
            "level": "INTEGER NOT NULL DEFAULT 0",
            "reference_level": "INTEGER NOT NULL DEFAULT 0",
        }
        for column_name, column_type in required_columns.items():
            if column_name not in existing_columns:
                conn.execute(f"ALTER TABLE tasks ADD COLUMN {column_name} {column_type}")
        try:
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_tasks_image_path ON tasks(image_path)"
            )
        except sqlite3.IntegrityError:
            pass
        conn.commit()
    except sqlite3.Error:
        close_connection(db_path)
        raise


def normalize_image_path(image_path):
    """Нормализует путь картинки для хранения в БД."""
    return str(image_path).strip().replace("\\", "/").lstrip("/")


def find_image_path(base_path, image_name):
    """Находит относительный путь картинки по имени файла."""
    image_name = normalize_image_path(image_name)
    if "/" in image_name:
        return image_name

    for task_number in range(1, 11):
        candidate = os.path.join(base_path, str(task_number), image_name)
        if os.path.isfile(candidate):
            return f"{task_number}/{image_name}"
    return image_name


def upsert_task(base_path, image_path, answer, level, reference_level=None):
    """Добавляет или обновляет задание в таблице tasks."""
    db_path = get_database_path(base_path)
    ensure_tasks_table(db_path)
    normalized_path = normalize_image_path(image_path)
    task_level = int(level)
    task_reference_level = int(reference_level if reference_level is not None else level)

    try:
        conn = get_connection(db_path)
        current_id = conn.execute(
            "SELECT id FROM tasks WHERE image_path = ? ORDER BY id LIMIT 1",
            (normalized_path,),
        ).fetchone()
        if current_id:
            conn.execute(
                """
                UPDATE tasks
                SET answer = ?, level = ?, reference_level = ?
                WHERE id = ?
                """,
                (str(answer), task_level, task_reference_level, current_id[0]),
            )
        else:
            conn.execute(
                """
                INSERT INTO tasks (image_path, answer, level, reference_level)
                VALUES (?, ?, ?, ?)
                """,
                (normalized_path, str(answer), task_level, task_reference_level),
            )
        conn.commit()
    except sqlite3.Error:
        close_connection(db_path)
        raise


def update_task_level(base_path, image_path, level):
    """Обновляет изменяемый уровень задания."""
    db_path = get_database_path(base_path)
    ensure_tasks_table(db_path)
    try:
        conn = get_connection(db_path)
        conn.execute(
            "UPDATE tasks SET level = ? WHERE image_path = ?",
            (int(level), normalize_image_path(image_path)),
        )
        conn.commit()
    except sqlite3.Error:
        close_connection(db_path)
        raise


def list_tasks_with_level_diff(base_path):
    """Возвращает задания, у которых текущий уровень отличается от эталонного.

    Каждый элемент содержит ``image_path``, ``answer``, ``level`` и
    ``reference_level``. Используется окном сброса уровней, чтобы показать
    пользователю предварительный список изменений до их применения.
    """
    return [
        task
        for task in list_tasks(base_path)
        if int(task["level"]) != int(task["reference_level"])
    ]


def reset_all_levels_to_reference(base_path):
    """Сбрасывает уровень всех заданий обратно к эталонному.

    Возвращает количество фактически изменённых строк (то есть тех заданий,
    у которых ``level`` действительно отличался от ``reference_level``).
    """
    db_path = get_database_path(base_path)
    ensure_tasks_table(db_path)
    try:
        conn = get_connection(db_path)
        cursor = conn.execute(
            "UPDATE tasks SET level = reference_level WHERE level != reference_level"
        )
        changed = cursor.rowcount if cursor.rowcount is not None else 0
        conn.commit()
    except sqlite3.Error:
        close_connection(db_path)
        raise
    return int(changed)


def list_tasks(base_path):
    """Возвращает все задания из таблицы tasks."""
    db_path = get_database_path(base_path)
    ensure_tasks_table(db_path)
    try:
        conn = get_connection(db_path)
        rows = conn.execute(
            """
            SELECT id, image_path, answer, level, reference_level
            FROM tasks
            ORDER BY id
            """
        ).fetchall()
    except sqlite3.Error:
        close_connection(db_path)
        raise
    return [
        {
            "id": int(task_id),
            "image_path": normalize_image_path(image_path),
            "answer": answer,
            "level": int(level),
            "reference_level": int(reference_level),
        }
        for task_id, image_path, answer, level, reference_level in rows
    ]


def count_tasks(base_path):
    """Считает задания в таблице tasks."""
    db_path = get_database_path(base_path)
    ensure_tasks_table(db_path)
    try:
        conn = get_connection(db_path)
        return int(conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0])
    except sqlite3.Error:
        close_connection(db_path)
        raise


def get_answer_map(base_path):
    """Возвращает ответы по полному пути и имени файла."""
    answers = {}
    for task in list_tasks(base_path):
        image_path = task["image_path"]
        answer = str(task["answer"]).lower()
        answers[image_path] = answer
        answers[os.path.basename(image_path)] = answer
    return answers


def get_task_filenames_by_level_and_task_number(base_path, level, task_number):
    """Возвращает имена файлов заданий заданного номера и уровня."""
    task_number_prefix = f"{int(task_number)}/"
    task_level = int(level)
    filenames = []
    for task in list_tasks(base_path):
        image_path = task["image_path"]
        if task["level"] == task_level and image_path.startswith(task_number_prefix):
            filenames.append(os.path.basename(image_path))
    return filenames


def format_tasks_text(base_path):
    """Формирует текстовое представление таблицы tasks для редактора."""
    lines = [
        f"{task['image_path']} {task['answer']} {task['level']} {task['reference_level']}"
        for task in list_tasks(base_path)
    ]
    return "\n".join(lines)


def parse_task_line(line):
    """Разбирает строку задания с ответом, который может содержать пробелы."""
    parts = line.strip().split()
    if len(parts) < 3:
        return None

    image_path = normalize_image_path(parts[0])
    if len(parts) >= 4:
        try:
            level = int(parts[-2])
            reference_level = int(parts[-1])
            answer = " ".join(parts[1:-2])
            return image_path, answer, level, reference_level
        except ValueError:
            pass

    try:
        level = int(parts[-1])
    except ValueError:
        return None

    answer = " ".join(parts[1:-1])
    return image_path, answer, level, level


def replace_tasks_from_text(base_path, tasks_text):
    """Перезаписывает таблицу tasks из строк редактора."""
    rows = []
    for line in tasks_text.splitlines():
        parsed = parse_task_line(line)
        if not parsed:
            continue
        rows.append(parsed)

    db_path = get_database_path(base_path)
    ensure_tasks_table(db_path)
    try:
        conn = get_connection(db_path)
        conn.execute("DELETE FROM tasks")
        conn.execute("DELETE FROM sqlite_sequence WHERE name = 'tasks'")
        conn.executemany(
            """
            INSERT OR REPLACE INTO tasks (image_path, answer, level, reference_level)
            VALUES (?, ?, ?, ?)
            """,
            rows,
        )
        conn.commit()
    except sqlite3.Error:
        close_connection(db_path)
        raise


def migrate_lines_to_tasks(base_path, lines):
    """Переносит строки старого формата Otvet.txt в таблицу tasks."""
    rows_by_image_path = {}
    for line in lines:
        parsed = parse_task_line(line)
        if not parsed:
            continue

        image_path, answer, level, _ = parsed
        task_path = find_image_path(base_path, image_path)
        rows_by_image_path[task_path] = (task_path, answer, level, level)
    rows = list(rows_by_image_path.values())

    db_path = get_database_path(base_path)
    ensure_tasks_table(db_path)
    try:
        conn = get_connection(db_path)
        conn.execute("DELETE FROM tasks")
        conn.execute("DELETE FROM sqlite_sequence WHERE name = 'tasks'")
        conn.executemany(
            """
            INSERT OR REPLACE INTO tasks (image_path, answer, level, reference_level)
            VALUES (?, ?, ?, ?)
            """,
            rows,
        )
        conn.commit()
        migrated_count = int(conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0])
    except sqlite3.Error:
        close_connection(db_path)
        raise
    return migrated_count
