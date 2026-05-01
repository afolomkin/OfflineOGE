"""Переносит otvety/Otvet.txt в таблицу tasks файла database.db."""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from cryptography.fernet import Fernet


REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from app.core.tasks_repository import migrate_lines_to_tasks  # noqa: E402


def resolve_base_path(cli_path):
    """Определяет папку данных приложения."""
    if cli_path:
        return os.path.abspath(cli_path)

    set_path = REPO_ROOT / "set.txt"
    if set_path.exists():
        configured_path = set_path.read_text(encoding="utf-8").strip()
        if configured_path:
            return os.path.abspath(configured_path)

    return str(REPO_ROOT / "fle")


def load_otvet_lines(base_path):
    """Расшифровывает старый файл ответов."""
    key_path = os.path.join(base_path, "key.key")
    otvet_path = os.path.join(base_path, "otvety", "Otvet.txt")

    key = open(key_path, "rb").read()
    encrypted_data = open(otvet_path, "rb").read()
    decrypted_text = Fernet(key).decrypt(encrypted_data).decode("cp1251")
    return decrypted_text.splitlines()


def main():
    """Точка входа скрипта."""
    parser = argparse.ArgumentParser(
        description="Перенос otvety/Otvet.txt в database.db таблицу tasks"
    )
    parser.add_argument(
        "--base-path",
        help="Папка данных приложения. По умолчанию берётся set.txt или ./fle.",
    )
    args = parser.parse_args()

    base_path = resolve_base_path(args.base_path)
    lines = load_otvet_lines(base_path)
    migrated_count = migrate_lines_to_tasks(base_path, lines)

    print(f"Перенесено заданий в tasks: {migrated_count}")
    print(f"База данных: {os.path.join(base_path, 'database.db')}")


if __name__ == "__main__":
    main()
