"""Ручной перенос старого файла ответов в таблицу tasks файла database.db."""
from __future__ import annotations

import argparse
import os
import sqlite3
from pathlib import Path

from cryptography.fernet import Fernet


REPO_ROOT = Path(__file__).resolve().parents[2]

TASKS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    image_path TEXT NOT NULL UNIQUE,
    answer TEXT NOT NULL DEFAULT '',
    level INTEGER NOT NULL DEFAULT 0,
    reference_level INTEGER NOT NULL DEFAULT 0
)
"""


def resolve_base_path(cli_path):
    """Определяет папку данных приложения."""
    if cli_path:
        return os.path.abspath(cli_path)

    set_path = REPO_ROOT / "set.txt"
    if os.path.exists(set_path):
        configured_path = open(set_path, encoding="utf-8").read().strip()
        if configured_path:
            return os.path.abspath(configured_path)

    return str(REPO_ROOT / "fle")


def resolve_otvet_path(base_path, cli_path):
    """Определяет путь к старому файлу ответов."""
    if cli_path:
        return os.path.abspath(cli_path)
    return os.path.join(base_path, "otvety", "Otvet.txt")


def resolve_key_path(base_path, cli_path):
    """Определяет путь к ключу старого файла ответов."""
    if cli_path:
        return os.path.abspath(cli_path)
    return os.path.join(base_path, "key.key")


def load_otvet_lines(key_path, otvet_path):
    """Расшифровывает старый файл ответов."""
    key = open(key_path, "rb").read()
    encrypted_data = open(otvet_path, "rb").read()
    decrypted_text = Fernet(key).decrypt(encrypted_data).decode("cp1251")
    return decrypted_text.splitlines()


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


def parse_task_line(line):
    """Разбирает строку задания с ответом, который может содержать пробелы."""
    parts = line.strip().split()
    if len(parts) < 3:
        return None

    try:
        level = int(parts[-1])
    except ValueError:
        return None

    image_path = normalize_image_path(parts[0])
    answer = " ".join(parts[1:-1])
    return image_path, answer, level


def ensure_tasks_table(conn):
    """Создаёт таблицу tasks, если её ещё нет."""
    conn.execute(TASKS_TABLE_SQL)
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_tasks_image_path ON tasks(image_path)"
    )


def migrate_lines_to_tasks(base_path, lines):
    """Переносит строки старого формата в таблицу tasks."""
    rows_by_image_path = {}
    for line in lines:
        parsed = parse_task_line(line)
        if not parsed:
            continue
        image_path, answer, level = parsed
        task_path = find_image_path(base_path, image_path)
        rows_by_image_path[task_path] = (task_path, answer, level, level)
    rows = list(rows_by_image_path.values())

    db_path = os.path.join(base_path, "database.db")
    conn = sqlite3.connect(db_path)
    try:
        ensure_tasks_table(conn)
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
        return int(conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0])
    finally:
        conn.close()


def main():
    """Точка входа скрипта."""
    parser = argparse.ArgumentParser(
        description="Перенос otvety/Otvet.txt в database.db таблицу tasks"
    )
    parser.add_argument(
        "--base-path",
        help="Папка данных приложения с database.db. По умолчанию берётся set.txt или fle рядом с репозиторием.",
    )
    parser.add_argument(
        "--otvet-path",
        help="Путь к старому зашифрованному файлу ответов. По умолчанию: <base-path>/otvety/Otvet.txt.",
    )
    parser.add_argument(
        "--key-path",
        help="Путь к ключу старого файла ответов. По умолчанию: <base-path>/key.key.",
    )
    args = parser.parse_args()

    base_path = resolve_base_path(args.base_path)
    otvet_path = resolve_otvet_path(base_path, args.otvet_path)
    key_path = resolve_key_path(base_path, args.key_path)

    lines = load_otvet_lines(key_path, otvet_path)
    migrated_count = migrate_lines_to_tasks(base_path, lines)

    print(f"Перенесено заданий в tasks: {migrated_count}")
    print(f"База данных: {os.path.join(base_path, 'database.db')}")


if __name__ == "__main__":
    main()
